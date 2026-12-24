import createClient from 'openapi-fetch'
import type { components, paths } from './generated/schema'
import { publicOperations } from './generated/public-operations'
import { readAnswerEvents } from './answer-stream'
import { ApiError, isProblem, responseError } from './problem'
import type { RefreshTokenStore } from '../mobile/secure-storage'

type Credentials = Omit<components['schemas']['LoginRequest'], 'client'>
type Reset = Omit<components['schemas']['ResetPasswordRequest'], 'client'>
type Activation = Omit<components['schemas']['ActivateRequest'], 'client'>
type RequestFetch = (request: Request) => Promise<Response>
type Options = {
  baseUrl?: string
  fetch?: RequestFetch
  onSessionExpired?: () => void
  client?: 'web' | 'mobile'
  refreshTokenStore?: RefreshTokenStore
  onLogoutCleanup?: () => Promise<void> | void
}

function abortError() { return new DOMException('Session changed or request cancelled', 'AbortError') }

function waitFor<T>(promise: Promise<T>, signal: AbortSignal): Promise<T> {
  signal.throwIfAborted()
  return new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason)
    signal.addEventListener('abort', abort, { once: true })
    promise.then(resolve, reject).finally(() => signal.removeEventListener('abort', abort))
  })
}

/** One instance per application. Access tokens live only in this closure. */
export function createWebApi(options: Options = {}) {
  const base = new URL(options.baseUrl ?? window.location.origin)
  if (base.pathname !== '/' || base.search || base.hash || base.username || base.password) {
    throw new Error('API baseUrl must be an origin without a path or credentials')
  }
  const clientMode = options.client ?? 'web'
  const isMobile = clientMode === 'mobile'
  const refreshTokenStore = options.refreshTokenStore
  if (isMobile && !refreshTokenStore) {
    throw new Error('Mobile API mode requires a refreshTokenStore')
  }
  const credentialsMode: RequestCredentials = isMobile ? 'omit' : 'include'
  const fetchRequest: RequestFetch = options.fetch ?? (request => globalThis.fetch(request))
  let accessToken: string | undefined
  let epoch = 0
  let loggedOut = false
  let automaticRefresh = true
  let refreshFlight: Promise<boolean> | undefined
  let authenticationFlight: Promise<unknown> | undefined
  let signingOut = false
  let pendingLogoutToken: string | undefined

  // Bypass the retry transport for auth operations, so a failed refresh cannot recurse.
  const auth = createClient<paths>({ baseUrl: base.origin, credentials: credentialsMode, redirect: 'error', fetch: fetchRequest })

  async function refresh() {
    if (loggedOut || authenticationFlight) return false
    if (refreshFlight) return refreshFlight
    const started = epoch
    const pending = (async () => {
      try {
        let result
        if (isMobile) {
          const stored = await refreshTokenStore!.read()
          if (epoch !== started || loggedOut) return false
          if (!stored) return false
          result = await auth.POST('/api/v1/auth/refresh', { body: { refresh_token: stored } })
        } else {
          result = await auth.POST('/api/v1/auth/refresh')
        }
        if (epoch !== started || loggedOut) {
          if (isMobile && result.data?.refresh_token) pendingLogoutToken = result.data.refresh_token
          return false
        }
        if (result.response.status === 401) {
          accessToken = undefined
          if (isMobile) await refreshTokenStore!.clear()
          return false
        }
        if (!result.response.ok) throw new ApiError(result.response.status, isProblem(result.error) ? result.error : undefined)
        const nextAccess = result.data?.access_token
        const nextRefresh = result.data?.refresh_token
        if (isMobile) {
          if (!nextRefresh) {
            accessToken = undefined
            await refreshTokenStore!.clear()
            return false
          }
          await refreshTokenStore!.write(nextRefresh)
          if (epoch !== started || loggedOut) {
            pendingLogoutToken = nextRefresh
            await refreshTokenStore!.clear()
            return false
          }
        }
        accessToken = nextAccess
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
      return fetchRequest(new Request(request, { headers, credentials: credentialsMode, redirect: 'error' }))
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
  const client = createClient<paths>({ baseUrl: base.origin, credentials: credentialsMode, fetch: transport })

  async function performAuthentication(credentials: Credentials | Activation | Reset, signal?: AbortSignal) {
    const started = ++epoch
    accessToken = undefined
    // A rejected sign-in must not silently reuse a previous session. Keep explicit restore
    // available after a service outage unless the user actually logged out.
    automaticRefresh = false
    // Finish a prior refresh rotation before replacing the session with a login.
    if (refreshFlight) await waitFor(refreshFlight.catch(() => false), signal ?? new AbortController().signal)
    if (epoch !== started) throw abortError()
    const result = 'reset_code' in credentials
      ? await auth.POST('/api/v1/auth/reset-password', { body: { ...credentials, client: clientMode }, signal })
      : 'activation_code' in credentials
      ? await auth.POST('/api/v1/auth/activate', { body: { ...credentials, client: clientMode }, signal })
      : await auth.POST('/api/v1/auth/login', { body: { ...credentials, client: clientMode }, signal })
    if (epoch !== started) {
      if (isMobile && result.data?.refresh_token) pendingLogoutToken = result.data.refresh_token
      throw abortError()
    }
    if (result.data) {
      if (isMobile) {
        if (!result.data.refresh_token) throw new Error('Mobile authentication response did not include a refresh token')
        await refreshTokenStore!.write(result.data.refresh_token)
        if (epoch !== started) {
          pendingLogoutToken = result.data.refresh_token
          await refreshTokenStore!.clear()
          throw abortError()
        }
      }
      pendingLogoutToken = undefined
      accessToken = result.data.access_token
      loggedOut = false
      automaticRefresh = true
    }
    return result
  }

  async function authenticate(credentials: Credentials | Activation | Reset, signal?: AbortSignal) {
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
    // Revoke the active or rotated token after any in-flight auth finishes. Never restore local access.
    try {
      let storedBeforeWait: string | undefined
      let beforeReadFailure: { error: unknown } | undefined
      let afterReadFailure: { error: unknown } | undefined
      let storageClearFailure: { error: unknown } | undefined
      let cleanupFailure: { error: unknown } | undefined
      if (isMobile) {
        try { storedBeforeWait = await refreshTokenStore!.read() } catch (error) { beforeReadFailure = { error } }
        if (!beforeReadFailure) {
          try { await refreshTokenStore!.clear() } catch (error) { storageClearFailure = { error } }
        }
      }
      try { await Promise.resolve(options.onLogoutCleanup?.()) } catch (error) { cleanupFailure = { error } }
      if (authenticationFlight) await authenticationFlight.catch(() => undefined)
      if (refreshFlight) await refreshFlight.catch(() => false)
      if (isMobile) {
        let storedAfterWait: string | undefined
        try { storedAfterWait = await refreshTokenStore!.read() } catch (error) { afterReadFailure = { error } }
        const tokenToRevoke = pendingLogoutToken ?? storedAfterWait ?? storedBeforeWait
        if (tokenToRevoke || !afterReadFailure) {
          try {
            await refreshTokenStore!.clear()
            storageClearFailure = undefined
          } catch (error) { storageClearFailure = { error } }
        }
        if (tokenToRevoke) {
          pendingLogoutToken = tokenToRevoke
          const result = await auth.POST('/api/v1/auth/logout', { body: { refresh_token: tokenToRevoke } })
          if (result.response.ok) pendingLogoutToken = undefined
          if (!result.response.ok) return result
          if (storageClearFailure) throw storageClearFailure.error ?? new Error('Secure storage clear failed')
          if (cleanupFailure) throw cleanupFailure.error ?? new Error('Logout cleanup failed')
          return result
        }
        if (storageClearFailure) throw storageClearFailure.error ?? new Error('Secure storage clear failed')
        if (afterReadFailure) throw afterReadFailure.error ?? new Error('Secure storage read failed')
        if (cleanupFailure) throw cleanupFailure.error ?? new Error('Logout cleanup failed')
        return { data: undefined, error: undefined, response: new Response(null, { status: 204 }) }
      }
      const result = await auth.POST('/api/v1/auth/logout')
      if (!result.response.ok) return result
      if (cleanupFailure) throw cleanupFailure.error ?? new Error('Logout cleanup failed')
      return result
    } finally { signingOut = false }
  }

  return {
    client, refresh, logout,
    login: (credentials: Credentials, signal?: AbortSignal) => authenticate(credentials, signal),
    resetPassword: (credentials: Reset, signal?: AbortSignal) => authenticate(credentials, signal),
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
