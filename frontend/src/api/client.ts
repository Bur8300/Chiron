import createClient from 'openapi-fetch'
import type { components, paths } from './generated/schema'
import { publicOperations } from './generated/public-operations'
import { readAnswerEvents } from './answer-stream'
import { ApiError, isProblem, responseError } from './problem'

type Credentials = Omit<components['schemas']['LoginRequest'], 'client'>
type Activation = Omit<components['schemas']['ActivateRequest'], 'client'>
type RequestFetch = (request: Request) => Promise<Response>
type Options = { baseUrl?: string; fetch?: RequestFetch; onSessionExpired?: () => void }

function abortError() { return new DOMException('Session changed or request cancelled', 'AbortError') }

function waitFor<T>(promise: Promise<T>, signal: AbortSignal): Promise<T> {
  signal.throwIfAborted()
  return new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason)
    signal.addEventListener('abort', abort, { once: true })
    promise.then(resolve, reject).finally(() => signal.removeEventListener('abort', abort))
  })
}

/** One instance per browser application. Tokens live only in this closure. */
export function createWebApi(options: Options = {}) {
  const base = new URL(options.baseUrl ?? window.location.origin)
  if (base.pathname !== '/' || base.search || base.hash || base.username || base.password) {
    throw new Error('API baseUrl must be an origin without a path or credentials')
  }
  const fetchRequest: RequestFetch = options.fetch ?? (request => globalThis.fetch(request))
  let accessToken: string | undefined
  let epoch = 0
  let loggedOut = false
  let automaticRefresh = true
  let refreshFlight: Promise<boolean> | undefined
  let authenticationFlight: Promise<unknown> | undefined
  let signingOut = false

  // Bypass the retry transport for auth operations, so a failed refresh cannot recurse.
  const auth = createClient<paths>({ baseUrl: base.origin, credentials: 'include', redirect: 'error', fetch: fetchRequest })

  async function refresh() {
    if (loggedOut || authenticationFlight) return false
    if (refreshFlight) return refreshFlight
    const started = epoch
    const pending = (async () => {
      try {
        const result = await auth.POST('/api/v1/auth/refresh')
        if (epoch !== started || loggedOut) return false
        if (!result.response.ok && result.response.status !== 401) throw new ApiError(result.response.status, isProblem(result.error) ? result.error : undefined)
        accessToken = result.data?.access_token
        const restored = typeof accessToken === 'string' && accessToken.length > 0
        if (restored) automaticRefresh = true
        return restored
      } catch (error) {
        if (epoch === started) accessToken = undefined
        throw error
      }
    })()
    refreshFlight = pending
    try { return await pending } finally { if (refreshFlight === pending) refreshFlight = undefined }
  }

  // Shared by the generated JSON client and the native POST/SSE reader.
  const transport: RequestFetch = async original => {
    const url = new URL(original.url)
    if (url.origin !== base.origin) throw new Error('Request must use the configured API origin')
    const protectedOperation = !publicOperations.includes(`${original.method} ${url.pathname}`)
    const started = epoch
    const sentToken = accessToken
    const send = (request: Request, token?: string) => {
      request.signal.throwIfAborted()
      const headers = new Headers(request.headers)
      headers.delete('Authorization')
      if (protectedOperation && token) headers.set('Authorization', `Bearer ${token}`)
      return fetchRequest(new Request(request, { headers, credentials: 'include', redirect: 'error' }))
    }
    // Keep the original body unconsumed for the single authorized retry.
    const response = await send(original.clone(), sentToken)
    if (!protectedOperation) return response
    if (epoch !== started) { await response.body?.cancel(); throw abortError() }
    if (response.status !== 401 || loggedOut || !automaticRefresh) return response
    original.signal.throwIfAborted()
    const refreshed = accessToken !== sentToken && accessToken !== undefined
      ? true : await waitFor(refresh(), original.signal)
    if (epoch !== started) { await response.body?.cancel(); throw abortError() }
    original.signal.throwIfAborted()
    if (!refreshed) { options.onSessionExpired?.(); return response }
    await response.body?.cancel()
    const retryToken = accessToken
    const retried = await send(original, retryToken)
    if (epoch !== started) { await retried.body?.cancel(); throw abortError() }
    if (retried.status === 401 && accessToken === retryToken) { accessToken = undefined; options.onSessionExpired?.() }
    return retried
  }
  const client = createClient<paths>({ baseUrl: base.origin, credentials: 'include', fetch: transport })

  async function performAuthentication(credentials: Credentials | Activation, signal?: AbortSignal) {
    const started = ++epoch
    accessToken = undefined
    // A rejected sign-in must not silently reuse a cookie. Keep explicit restore
    // available after a service outage unless the user actually logged out.
    automaticRefresh = false
    // Finish a prior cookie rotation before replacing the session with a login.
    if (refreshFlight) await waitFor(refreshFlight.catch(() => false), signal ?? new AbortController().signal)
    if (epoch !== started) throw abortError()
    const result = 'activation_code' in credentials
      ? await auth.POST('/api/v1/auth/activate', { body: { ...credentials, client: 'web' }, signal })
      : await auth.POST('/api/v1/auth/login', { body: { ...credentials, client: 'web' }, signal })
    if (epoch !== started) throw abortError()
    if (result.data) { accessToken = result.data.access_token; loggedOut = false; automaticRefresh = true }
    return result
  }

  async function authenticate(credentials: Credentials | Activation, signal?: AbortSignal) {
    if (authenticationFlight || signingOut) throw new Error('A session change is already in progress')
    const pending = performAuthentication(credentials, signal)
    authenticationFlight = pending
    try { return await pending } finally { authenticationFlight = undefined }
  }

  async function logout() {
    if (signingOut) throw new Error('Logout is already in progress')
    signingOut = true
    ++epoch
    loggedOut = true
    accessToken = undefined
    // Revoke the rotated cookie after any refresh finishes. Never restore local access.
    try {
      if (authenticationFlight) await authenticationFlight.catch(() => undefined)
      if (refreshFlight) await refreshFlight.catch(() => false)
      return await auth.POST('/api/v1/auth/logout')
    } finally { signingOut = false }
  }

  return {
    client, refresh, logout,
    login: (credentials: Credentials, signal?: AbortSignal) => authenticate(credentials, signal),
    activate: (credentials: Activation, signal?: AbortSignal) => authenticate(credentials, signal),
    uploadSource(courseId: string, file: File, signal?: AbortSignal) {
      return client.POST('/api/v1/courses/{course_id}/sources', {
        params: { path: { course_id: courseId } }, body: { file }, signal,
        bodySerializer(body) { const form = new FormData(); form.append('file', body.file); return form },
      })
    },
    uploadTeacherSource(
      courseId: string,
      file: File,
      target: { class_id?: string; student_ids?: string[] },
      signal?: AbortSignal,
    ) {
      return client.POST('/api/v1/teacher/courses/{course_id}/sources', {
        params: { path: { course_id: courseId } },
        body: { file, ...target },
        signal,
        bodySerializer() {
          const form = new FormData()
          form.append('file', file)
          if (target.class_id) form.append('class_id', target.class_id)
          else if (target.student_ids) {
            for (const id of target.student_ids) form.append('student_ids', id)
          }
          return form
        },
      })
    },
    downloadSummary(summaryId: string, signal?: AbortSignal) {
      return client.GET('/api/v1/summaries/{summary_id}/pdf', { params: { path: { summary_id: summaryId } }, parseAs: 'blob', signal })
    },
    downloadTeacherSummary(summaryId: string, signal?: AbortSignal) {
      return client.GET('/api/v1/teacher/summaries/{summary_id}/pdf', { params: { path: { summary_id: summaryId } }, parseAs: 'blob', signal })
    },
    downloadSource(sourceId: string, signal?: AbortSignal) {
      return client.GET('/api/v1/sources/{source_id}/file', { params: { path: { source_id: sourceId } }, parseAs: 'blob', signal })
    },
    async *askQuestion(courseId: string, question: components['schemas']['QuestionRequest'], signal?: AbortSignal) {
      const path: keyof paths = '/api/v1/courses/{course_id}/questions'
      const response = await transport(new Request(new URL(path.replace('{course_id}', encodeURIComponent(courseId)), base), {
        method: 'POST', body: JSON.stringify(question), signal,
        headers: { Accept: 'text/event-stream', 'Content-Type': 'application/json' },
      }))
      if (!response.ok) throw await responseError(response)
      yield* readAnswerEvents(response)
    },
  }
}
