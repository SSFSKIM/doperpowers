import type { Child, EngineInterface, TurnUsage } from 'claude-code'
import { textInput } from './context'

export type Pipe = { token: Child; buffer: string; closed: boolean }
type Completion = {
  type: 'done'
  threadId: string
  turnId: string
  finalText?: string
  inputTokens: number
  outputTokens: number
  cachedTokens: number
}
type Event =
  Completion | { type: 'text'; text: string } | { type: 'tool'; id: string; name: string; input: unknown }

export function usage(model: string, ev: Completion): TurnUsage {
  return {
    model,
    input_tokens: Math.max(0, ev.inputTokens - ev.cachedTokens),
    output_tokens: ev.outputTokens,
    cache_read_input_tokens: ev.cachedTokens,
    cache_creation_input_tokens: 0,
  }
}
export async function open($: EngineInterface, cwd: string): Promise<Pipe> {
  const { token } = await $.process.open({ argv: ['node', `${$.plugin.root}/scripts/driver.mjs`], cwd })
  return { token, buffer: '', closed: false }
}
export async function send($: EngineInterface, pipe: Pipe, command: object) {
  if (pipe.closed) throw Error('Session closed.')
  const text = JSON.stringify(command) + '\n'
  if (new TextEncoder().encode(text).length > 4 * 1024 * 1024)
    throw Error('Input exceeds the Claude mod 4 MiB pipe limit. Reduce attachments or compact.')
  await $.process.send({ token: pipe.token, text })
}
export async function close($: EngineInterface, pipe: Pipe) {
  if (pipe.closed) return
  pipe.closed = true
  try {
    await $.process.send({ token: pipe.token, text: '{"type":"cancel"}\n' })
  } catch {
    /* exited */
  }
  try {
    await $.process.close({ token: pipe.token })
  } catch {
    /* exited */
  }
}
// The driver can reject a stale checkpoint only before starting a model turn.
export class StaleThread extends Error {}

export async function receive($: EngineInterface, pipe: Pipe, signal: AbortSignal): Promise<Event> {
  while (!pipe.closed && !signal.aborted) {
    const end = pipe.buffer.indexOf('\n')
    if (end !== -1) {
      const event = JSON.parse(pipe.buffer.slice(0, end))
      pipe.buffer = pipe.buffer.slice(end + 1)
      if (event.type === 'stale') throw new StaleThread('Stale Codex checkpoint.')
      if (event.type === 'error') throw Error(event.message)
      if (event.type === 'done' || event.type === 'tool' || event.type === 'text') return event
      throw Error('Unrecognized app-server driver event.')
    }
    const part = await $.process.read({ token: pipe.token })
    if ('exit' in part)
      throw Error(
        `Codex driver exited (${part.exit.code ?? part.exit.signal}). Check Node and the plugin runtime.`,
      )
    if ('text' in part && part.stream === 'stdout') pipe.buffer += part.text
  }
  throw Error('Codex turn interrupted.')
}

/** Side requests must never issue tools, see pending callbacks, or append to the live thread. */
export async function oneShot($: EngineInterface, model: string, prompt: string, signal: AbortSignal) {
  const cwd = await $.session.cwd()
  const pipe = await open($, cwd)
  try {
    await send($, pipe, {
      type: 'turn',
      model,
      effort: 'medium',
      cwd,
      ephemeral: true,
      tools: [],
      instructions: 'Answer the supplied request from the provided text only. No tools or workspace actions.',
      input: [textInput(prompt)],
    })
    let answer = ''
    for (;;) {
      const ev = await receive($, pipe, signal)
      if (ev.type === 'tool') throw Error('Unexpected tool request during a tool-free turn.')
      if (ev.type === 'text') answer += ev.text
      if (ev.type === 'done') {
        answer = ev.finalText ?? answer
        if (!answer.trim()) throw Error('No Codex answer.')
        return answer.trim()
      }
    }
  } finally {
    await close($, pipe)
  }
}
