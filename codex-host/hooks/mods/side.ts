import type { HttpResponse, On } from 'claude-code'
import { target, transcript, type Message } from './context'
import { oneShot } from './transport'

/** An Anthropic Messages reply carrying `text`: an SSE stream when the request streamed, else JSON. */
function buildAnthropicTextResponse(
  model: string,
  text: string,
  stream: boolean,
  usage?: { inputTokens?: number; outputTokens?: number } | null,
): HttpResponse {
  const id = `msg_codex_${Math.random().toString(36).slice(2, 14)}`
  const inputTokens = typeof usage?.inputTokens === 'number' ? usage.inputTokens : 0
  const outputTokens =
    typeof usage?.outputTokens === 'number' ? usage.outputTokens : Math.ceil(text.length / 4)
  if (!stream) {
    return {
      status: 200,
      ok: true,
      headers: { 'content-type': 'application/json' },
      text: JSON.stringify({
        id,
        type: 'message',
        role: 'assistant',
        model,
        content: [{ type: 'text', text }],
        stop_reason: 'end_turn',
        stop_sequence: null,
        usage: { input_tokens: inputTokens, output_tokens: outputTokens },
      }),
    }
  }
  const ev = (name: string, data: Record<string, unknown>) =>
    `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`
  const body =
    ev('message_start', {
      type: 'message_start',
      message: {
        id,
        type: 'message',
        role: 'assistant',
        model,
        content: [],
        stop_reason: null,
        stop_sequence: null,
        usage: { input_tokens: inputTokens, output_tokens: 0 },
      },
    }) +
    ev('content_block_start', {
      type: 'content_block_start',
      index: 0,
      content_block: { type: 'text', text: '' },
    }) +
    ev('content_block_delta', {
      type: 'content_block_delta',
      index: 0,
      delta: { type: 'text_delta', text },
    }) +
    ev('content_block_stop', { type: 'content_block_stop', index: 0 }) +
    ev('message_delta', {
      type: 'message_delta',
      delta: { stop_reason: 'end_turn', stop_sequence: null },
      usage: { output_tokens: outputTokens },
    }) +
    ev('message_stop', { type: 'message_stop' })
  return {
    status: 200,
    ok: true,
    headers: { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' },
    text: body,
  }
}

/** An Anthropic error reply: the engine shows `message` where it would show an API error. */
function buildAnthropicErrorResponse(message: string): HttpResponse {
  return {
    status: 400,
    ok: false,
    headers: { 'content-type': 'application/json' },
    text: JSON.stringify({ type: 'error', error: { type: 'invalid_request_error', message } }),
  }
}

type Request = {
  model: string
  stream?: boolean
  max_tokens?: number
  system?: unknown
  messages?: { role: string; content: unknown }[]
}

function intercepted(body: unknown): Request | null {
  if (typeof body !== 'string') return null
  try {
    const parsed = JSON.parse(body)
    return target(parsed?.model) ? parsed : null
  } catch {
    return null
  }
}

function sidePrompt(req: Request) {
  const rows = [{ role: 'system', content: req.system }, ...(req.messages ?? [])].map(
    ({ role, content }) => ({
      role,
      content: Array.isArray(content) ? content : [{ type: 'text', text: content }],
    }),
  )
  return transcript(rows as Message[], 360000)
}

/** The model validator and side features do not enter turn.step. Only claim
 * engine requests for our two exact ids; never forward them on failure. */
export function registerSide(on: On) {
  on('http.fetch', async ($, e, next) => {
    if (next.origin.plugin !== 'engine') return next(e)
    const req = intercepted(e.init?.body)
    if (!req) return next(e)
    try {
      if (!/\/messages\/?(?:\?|$)/.test(e.url))
        return { value: buildAnthropicErrorResponse('Unsupported Codex side request.') }
      const prompt = sidePrompt(req)
      const text =
        req.max_tokens === 1
          ? 'OK'
          : prompt.includes('[SUGGESTION MODE:')
            ? ''
            : await oneShot($, target(req.model)!, prompt, next.signal)
      return { value: buildAnthropicTextResponse(req.model, text, req.stream === true) }
    } catch (err) {
      return { value: buildAnthropicErrorResponse(String(err)) }
    }
  })
}
