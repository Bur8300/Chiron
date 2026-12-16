import type { components } from './generated/schema'
import { ApiError, isProblem, responseError } from './problem'

export type AnswerEvent =
  | { event: 'answer.delta'; data: { text: string } }
  | { event: 'answer.citations'; data: { citations: components['schemas']['Citation'][] } }
  | { event: 'answer.done'; data: components['schemas']['QuestionAnswer'] }

function decodeEvent(event: string, text: string): AnswerEvent {
  const data = JSON.parse(text)
  if (event === 'error' && isProblem(data)) throw new ApiError(data.status, data)
  if (event === 'answer.delta' && typeof data?.text === 'string') return { event, data }
  if (event === 'answer.citations' && Array.isArray(data?.citations)) return { event, data }
  if (event === 'answer.done' && typeof data?.id === 'string' && typeof data?.question === 'string'
    && typeof data?.has_answer === 'boolean' && typeof data?.answer === 'string'
    && Array.isArray(data?.citations) && Array.isArray(data?.source_ids) && typeof data?.created_at === 'string') {
    return { event, data }
  }
  throw new Error(`Invalid answer event: ${event}`)
}

/** Parse the POST answer stream. Never reconnect or repeat a generation after it starts. */
export async function* readAnswerEvents(response: Response): AsyncGenerator<AnswerEvent> {
  if (!response.ok) throw await responseError(response)
  if (response.headers.get('Content-Type')?.split(';')[0].trim() !== 'text/event-stream' || !response.body) {
    await response.body?.cancel()
    throw new Error('Expected text/event-stream')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let event = ''
  let data: string[] = []
  try {
    while (true) {
      const chunk = await reader.read()
      buffer += decoder.decode(chunk.value, { stream: !chunk.done })
      // Wait for a possible LF after a CR at a chunk boundary.
      let end: number
      while ((end = buffer.search(/[\r\n]/)) !== -1) {
        if (!chunk.done && buffer[end] === '\r' && end === buffer.length - 1) break
        const line = buffer.slice(0, end)
        const width = buffer[end] === '\r' && buffer[end + 1] === '\n' ? 2 : 1
        buffer = buffer.slice(end + width)
        if (!line) {
          if (data.length) {
            const result = decodeEvent(event, data.join('\n'))
            yield result
            if (result.event === 'answer.done') return
          }
          event = ''
          data = []
        } else if (!line.startsWith(':')) {
          const colon = line.indexOf(':')
          const field = colon < 0 ? line : line.slice(0, colon)
          const value = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
          if (field === 'event') event = value
          if (field === 'data') data.push(value)
        }
      }
      if (chunk.done) throw new Error('Answer stream ended before answer.done')
    }
  } finally {
    try { await reader.cancel() } finally { reader.releaseLock() }
  }
}
