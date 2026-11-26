// @vitest-environment node
import { expect, test } from 'vitest'
import { readAnswerEvents } from '../../frontend/src/api/answer-stream'

const done = { id: 'q1', question: 'Test?', has_answer: false, answer: '', citations: [], source_ids: ['s1'], created_at: '2026-11-26T00:00:00Z' }
async function collect(response: Response) {
  const events = []
  for await (const event of readAnswerEvents(response)) events.push(event)
  return events
}
function stream(text: string) {
  const bytes = new TextEncoder().encode(text)
  return new Response(new ReadableStream({ start(controller) { for (const byte of bytes) controller.enqueue(new Uint8Array([byte])); controller.close() } }), { headers: { 'Content-Type': 'text/event-stream' } })
}
test('decodes split UTF-8, CRLF, comments and multi-line data', async () => {
  const events = await collect(stream(`: keepalive\r\nevent: answer.delta\r\ndata: {\r\ndata: "text":"öğrenci"}\r\n\r\nevent: answer.citations\ndata: {"citations":[]}\n\nevent: answer.done\ndata: ${JSON.stringify(done)}\n\n`))
  expect(events[0]).toEqual({ event: 'answer.delta', data: { text: 'öğrenci' } })
  expect(events.at(-1)).toEqual({ event: 'answer.done', data: done })
})
test('reports server problem events and incomplete or invalid streams', async () => {
  await expect(collect(stream('event: error\ndata: {"type":"about:blank","title":"Error","status":429,"code":"token_limit_reached","detail":"Limit doldu."}\n\n'))).rejects.toMatchObject({ problem: { code: 'token_limit_reached' } })
  await expect(collect(stream('event: answer.delta\ndata: {"text":"partial"}\n\n'))).rejects.toThrow('ended before answer.done')
  await expect(collect(stream('event: answer.delta\ndata: broken\n\n'))).rejects.toThrow()
  await expect(collect(new Response('<html>fallback</html>'))).rejects.toThrow('text/event-stream')
})
test('closing the iterator cancels the body and releases the reader', async () => {
  let cancelled = false
  const response = new Response(new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode('event: answer.delta\ndata: {"text":"partial"}\n\n')) }, cancel() { cancelled = true } }), { headers: { 'Content-Type': 'text/event-stream' } })
  const iterator = readAnswerEvents(response)
  await iterator.next()
  await iterator.return(undefined)
  expect(cancelled).toBe(true)
  expect(response.body?.locked).toBe(false)
})
