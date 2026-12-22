// @vitest-environment node
import { expect, test, vi } from 'vitest'
import { createWebApi } from '../../frontend/src/api/client'
import type { components } from '../../frontend/src/api/generated/schema'

const origin = 'https://chiron.example'
const token = (value = 'fresh') => Response.json({ access_token: value, token_type: 'bearer', expires_in: 900 })
const problem = (status = 401) => Response.json({ type: 'about:blank', title: 'Request failed', status, code: status === 401 ? 'unauthorized' : 'forbidden', detail: 'Erişim reddedildi.' }, { status, headers: { 'Content-Type': 'application/problem+json' } })

function setup(handler: (request: Request) => Response | Promise<Response>) {
  const fetch = vi.fn(async (request: Request) => handler(request))
  return { api: createWebApi({ baseUrl: origin, fetch }), fetch }
}

test('web login sends client:web, keeps the token in memory and attaches it only to protected requests', async () => {
  const { api, fetch } = setup(async request => {
    if (request.url.endsWith('/login')) {
      expect(await request.json()).toEqual({ portal_id: 'OGR-1001', password: 'mock-password', client: 'web' })
      return token()
    }
    return request.url.endsWith('/health') ? Response.json({ status: 'ok' }) : Response.json([])
  })
  await api.login({ portal_id: 'OGR-1001', password: 'mock-password' })
  await api.client.GET('/api/v1/courses')
  await api.client.GET('/health')
  expect(fetch.mock.calls.map(([r]) => r.headers.get('Authorization'))).toEqual([null, 'Bearer fresh', null])
  expect(fetch.mock.calls.every(([r]) => r.credentials === 'include')).toBe(true)
})

test('a protected 401 refreshes with the cookie and retries the original JSON body once', async () => {
  let requests = 0
  const { api, fetch } = setup(async request => {
    if (request.url.endsWith('/refresh')) {
      expect(request.method).toBe('POST')
      expect(await request.text()).toBe('')
      expect(request.credentials).toBe('include')
      expect(request.headers.has('Authorization')).toBe(false)
      return token()
    }
    expect(await request.json()).toEqual({ source_ids: ['source-1'], style: 'detailed' })
    requests++
    const summary: components['schemas']['Summary'] = { id: 'summary-1', course_id: 'course-1', source_ids: ['source-1'], created_at: '2026-11-26T00:00:00Z', job: { id: 'job-1', type: 'summary', status: 'waiting', created_at: '2026-11-26T00:00:00Z', updated_at: '2026-11-26T00:00:00Z' } }
    return requests === 1 ? problem() : Response.json(summary, { status: 202 })
  })
  const result = await api.client.POST('/api/v1/courses/{course_id}/summaries', { params: { path: { course_id: 'course-1' } }, body: { source_ids: ['source-1'], style: 'detailed' } })
  expect(result.data?.job.status).toBe('waiting')
  expect(fetch).toHaveBeenCalledTimes(3)
  expect(fetch.mock.calls[2][0].headers.get('Authorization')).toBe('Bearer fresh')
})

test('a second 401 is returned without a refresh loop', async () => {
  const { api, fetch } = setup(request => request.url.endsWith('/refresh') ? token() : problem())
  const result = await api.client.GET('/api/v1/courses')
  expect(result.response.status).toBe(401)
  expect(result.error?.code).toBe('unauthorized')
  expect(fetch).toHaveBeenCalledTimes(3)
})

test('a failed refresh returns the original problem without retrying the protected request', async () => {
  const { api, fetch } = setup(() => problem())
  expect((await api.client.GET('/api/v1/courses')).error?.code).toBe('unauthorized')
  expect(fetch).toHaveBeenCalledTimes(2)
})

test('login failures and forbidden responses never refresh', async () => {
  const { api, fetch } = setup(request => problem(request.url.endsWith('/login') ? 401 : 403))
  expect((await api.login({ portal_id: 'unknown', password: 'mock-password' })).error?.code).toBe('unauthorized')
  const result = await api.client.GET('/api/v1/courses')
  expect(result.error?.detail).toBe('Erişim reddedildi.')
  expect(fetch).toHaveBeenCalledTimes(2)
})

test('concurrent expired requests share one refresh, including a late 401', async () => {
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  let stale = 0
  const { api, fetch } = setup(async request => {
    if (request.url.endsWith('/refresh')) return token()
    if (request.headers.has('Authorization')) return Response.json([])
    if (++stale === 2) await gate
    return problem()
  })
  const first = api.client.GET('/api/v1/courses')
  const second = api.client.GET('/api/v1/courses')
  await first
  release()
  await second
  expect(fetch.mock.calls.filter(([r]) => r.url.endsWith('/refresh'))).toHaveLength(1)
})

test('logout waits for pending rotation, clears memory and prevents stale retry', async () => {
  let release!: (r: Response) => void
  const pending = new Promise<Response>(resolve => { release = resolve })
  const { api, fetch } = setup(request => {
    if (request.url.endsWith('/refresh')) return pending
    if (request.url.endsWith('/logout')) return new Response(null, { status: 204 })
    return problem()
  })
  const request = api.client.GET('/api/v1/courses')
  const rejected = expect(request).rejects.toMatchObject({ name: 'AbortError' })
  await vi.waitFor(() => expect(fetch.mock.calls.some(([r]) => r.url.endsWith('/refresh'))).toBe(true))
  const logout = api.logout()
  release(token('must-not-restore'))
  await Promise.all([rejected, logout])
  await api.client.GET('/api/v1/courses')
  expect(fetch.mock.calls.filter(([r]) => r.url.endsWith('/refresh'))).toHaveLength(1)
  expect(fetch.mock.calls.at(-1)?.[0].headers.has('Authorization')).toBe(false)
})

test('aborted requests stop waiting for shared refresh and do not replay', async () => {
  let release!: (r: Response) => void
  const pending = new Promise<Response>(resolve => { release = resolve })
  const { api, fetch } = setup(r => r.url.endsWith('/refresh') ? pending : problem())
  const controller = new AbortController()
  const result = api.client.GET('/api/v1/courses', { signal: controller.signal })
  const rejected = expect(result).rejects.toMatchObject({ name: 'AbortError' })
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
  controller.abort()
  await rejected
  release(token())
  expect(fetch).toHaveBeenCalledTimes(2)
})

test('network failures propagate without automatic retries', async () => {
  const { api, fetch } = setup(() => { throw new TypeError('Network unavailable') })
  await expect(api.client.GET('/api/v1/courses')).rejects.toThrow('Network unavailable')
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('cancelling one waiter does not cancel another request sharing the refresh', async () => {
  let release!: (response: Response) => void
  const pending = new Promise<Response>(resolve => { release = resolve })
  const { api, fetch } = setup(request => {
    if (request.url.endsWith('/refresh')) return pending
    return request.headers.has('Authorization') ? Response.json([]) : problem()
  })
  const controller = new AbortController()
  const cancelled = api.client.GET('/api/v1/courses', { signal: controller.signal })
  const rejected = expect(cancelled).rejects.toMatchObject({ name: 'AbortError' })
  const remaining = api.client.GET('/api/v1/courses')
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(3))
  controller.abort()
  await rejected
  release(token())
  expect((await remaining).data).toEqual([])
  expect(fetch.mock.calls.filter(([r]) => r.url.endsWith('/refresh'))).toHaveLength(1)
  expect(fetch).toHaveBeenCalledTimes(4)
})

test('a question refreshes before streaming and never repeats a failed generation', async () => {
  const body = { source_ids: ['source-1'], question: 'Mol nedir?' }
  let questions = 0
  const { api, fetch } = setup(async request => {
    if (request.url.endsWith('/refresh')) return token()
    expect(await request.json()).toEqual(body)
    if (++questions === 1) return problem()
    expect(request.headers.get('Authorization')).toBe('Bearer fresh')
    return new Response('event: answer.delta\ndata: {"text":"Mol"}\n\nevent: error\ndata: {"type":"about:blank","title":"Generation failed","status":500,"code":"generation_failed"}\n\n', { headers: { 'Content-Type': 'text/event-stream' } })
  })
  const stream = api.askQuestion('course-1', body)
  expect((await stream.next()).value).toEqual({ event: 'answer.delta', data: { text: 'Mol' } })
  await expect(stream.next()).rejects.toMatchObject({ problem: { code: 'generation_failed' } })
  expect(questions).toBe(2)
  expect(fetch).toHaveBeenCalledTimes(3)
})

test('the transport refuses an overridden external origin', async () => {
  const { api, fetch } = setup(() => Response.json([]))
  await expect(api.client.GET('/api/v1/courses', { baseUrl: 'https://other.example' })).rejects.toThrow('origin')
  expect(fetch).not.toHaveBeenCalled()
})

test('uploads use multipart boundaries and preserve the file on retry', async () => {
  let uploads = 0
  const { api } = setup(async request => {
    if (request.url.endsWith('/refresh')) return token()
    expect(request.headers.get('Content-Type')).toContain('multipart/form-data; boundary=')
    const file = (await request.formData()).get('file') as File
    expect(file.name).toBe('source.pdf')
    expect(await file.text()).toBe('%PDF-mock')
    const source: components['schemas']['Source'] = { id: 'source-1', course_id: 'course-1', file_name: 'source.pdf', format: 'pdf', size_bytes: 9, status: 'processing', created_at: '2026-11-26T00:00:00Z' }
    return ++uploads === 1 ? problem() : Response.json(source, { status: 202 })
  })
  expect((await api.uploadSource('course-1', new File(['%PDF-mock'], 'source.pdf', { type: 'application/pdf' }))).response.status).toBe(202)
  expect(uploads).toBe(2)
})

test('both download helpers return blobs and preserve JSON problems on errors', async () => {
  const { api } = setup(request => request.url.includes('/summaries/') ? new Response('%PDF-mock', { headers: { 'Content-Type': 'application/pdf' } }) : problem(403))
  const pdf = await api.downloadSummary('summary-1')
  expect(pdf.data).toBeInstanceOf(Blob)
  expect(await pdf.data?.text()).toBe('%PDF-mock')
  expect((await api.downloadSource('source-1')).error?.code).toBe('forbidden')
})

test('question streams use POST, the shared auth transport, and a native stream reader', async () => {
  const { api, fetch } = setup(async request => {
    expect(request.method).toBe('POST')
    expect(request.headers.get('Accept')).toBe('text/event-stream')
    expect(await request.json()).toEqual({ source_ids: ['source-1'], question: 'Mol nedir?' })
    return new Response('event: answer.delta\ndata: {"text":"Mol"}\n\nevent: answer.done\ndata: {"id":"q1","question":"Mol nedir?","has_answer":true,"answer":"Mol","citations":[],"source_ids":["source-1"],"created_at":"2026-11-26T00:00:00Z"}\n\n', { headers: { 'Content-Type': 'text/event-stream' } })
  })
  const events = []
  for await (const event of api.askQuestion('course-1', { source_ids: ['source-1'], question: 'Mol nedir?' })) events.push(event)
  expect(events.map(e => e.event)).toEqual(['answer.delta', 'answer.done'])
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('logout waits for a pending login before revoking its cookie', async () => {
  let release!: (r: Response) => void
  const pending = new Promise<Response>(resolve => { release = resolve })
  const { api, fetch } = setup(r => r.url.endsWith('/login') ? pending : new Response(null, { status: 204 }))
  const login = api.login({ portal_id: 'OGR-1001', password: 'mock-password' })
  const rejected = expect(login).rejects.toMatchObject({ name: 'AbortError' })
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(1))
  const logout = api.logout()
  await Promise.resolve()
  expect(fetch).toHaveBeenCalledTimes(1)
  release(token())
  await Promise.all([rejected, logout])
  expect(fetch.mock.calls[1][0].url).toBe(`${origin}/api/v1/auth/logout`)
})

test('activation uses the web contract and 429 keeps Retry-After without retry', async () => {
  const { api, fetch } = setup(async r => {
    expect((await r.json()).client).toBe('web')
    return Response.json({ type: 'about:blank', title: 'Rate limited', status: 429, code: 'too_many_attempts' }, { status: 429, headers: { 'Content-Type': 'application/problem+json', 'Retry-After': '60' } })
  })
  const result = await api.activate({ portal_id: 'OGR-1001', activation_code: 'ABCD-2345', password: 'mock-password' })
  expect(result.error?.code).toBe('too_many_attempts')
  expect(result.response.headers.get('Retry-After')).toBe('60')
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('refresh service failures stay retryable instead of looking like an anonymous session', async () => {
  const { api } = setup(() => Response.json({ type: 'about:blank', status: 503, code: 'unavailable', title: 'Unavailable' }, { status: 503 }))
  await expect(api.refresh()).rejects.toMatchObject({ status: 503, problem: { code: 'unavailable' } })
})

test('terminal protected 401 notifies the session owner, but login failure does not', async () => {
  const onSessionExpired = vi.fn()
  const api = createWebApi({ baseUrl: origin, fetch: async () => problem(), onSessionExpired })
  await api.login({ portal_id: 'test', password: 'test-password' })
  expect(onSessionExpired).not.toHaveBeenCalled()
  // A failed login blocks automatic cookie recovery on protected requests.
  await api.client.GET('/api/v1/me')
  expect(onSessionExpired).not.toHaveBeenCalled()
  const active = createWebApi({ baseUrl: origin, fetch: async () => problem(), onSessionExpired })
  await active.client.GET('/api/v1/me')
  expect(onSessionExpired).toHaveBeenCalledTimes(1)
})

test('a failed sign-in after explicit logout cannot restore the previous session', async () => {
  const { api, fetch } = setup(r => {
    if (r.url.endsWith('/logout')) return new Response(null, { status: 204 })
    if (r.url.endsWith('/refresh')) return token('previous-session')
    return problem()
  })
  await api.logout()
  await api.login({ portal_id: 'OGR-1001', password: 'wrong-password' })
  expect(await api.refresh()).toBe(false)
  expect(fetch.mock.calls.some(([r]) => r.url.endsWith('/refresh'))).toBe(false)
})
