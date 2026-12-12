import type {
  EngineInterface,
  TurnCompleteInput,
  TurnStepInput,
  TurnStepResult,
  TurnStepChunk,
  TurnUsage,
} from 'claude-code'
import { effort, inputs, instructions, messages } from './context'
import { buildCatalog, resolveCall, toolReply } from './tools'
import { close, open, receive, send, usage, type Pipe } from './transport'

const MESSAGE = 'mcp__to-human__message'
type Pending = { hostId: string; id: string; final: boolean; index: number }
type Checkpoint = { threadId: string; anchor: string; signature: string }
type Turn = {
  id: string
  key: string
  version: number
  signature: string
  model: string
  catalog: ReturnType<typeof buildCatalog>
  pending?: Pending
  done?: string
  delivered?: boolean
  synthetic?: string
}
export type Loop = { pipe?: Pipe; threadId?: string; lastModel?: string; turn?: Turn; failed?: string }
export const loopKey = (agent?: string) => agent ?? 'main'

export async function retire($: EngineInterface, loop: Loop) {
  const pipe = loop.pipe
  loop.pipe = undefined
  loop.turn = undefined
  loop.threadId = undefined
  if (pipe) await close($, pipe)
}

async function fingerprint(value: unknown) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(value)))
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('')
}

/** Claim before writing to Codex. Crashes, interrupted tool calls, and a second
 * Claude process resuming the same session must not replay a partially written thread. */
async function claim($: EngineInterface, key: string, signature: string, agentId?: string) {
  const held = await $.store.get(key, { isVersioned: true })
  const cp = held.value as Checkpoint | undefined
  const claim = await $.store.set(key, null, { ifVersion: held.version })
  if (!claim.isSet) throw Error('Another Claude process is advancing this conversation.')
  if (cp?.signature === signature && cp.threadId && cp.anchor) {
    const since = await $.session.messages({ agentId, after: cp.anchor })
    // No anchor after rewind/compact, or a reply by a different model: rebuild
    // from the retained Claude history, including all intervening tool results.
    if (Array.isArray(since) && !since.some((m) => m.role === 'assistant'))
      return { version: claim.version, threadId: cp.threadId }
  }
  return { version: claim.version, threadId: undefined }
}

async function begin(
  $: EngineInterface,
  loop: Loop,
  e: TurnStepInput,
  model: string,
  prompt: string,
  rules: string,
) {
  const child = e.agentId !== undefined
  const cwd = await $.session.cwd()
  const catalog = buildCatalog(await $.tool.list(), child)
  const key = `thread:${await $.session.id()}:${loopKey(e.agentId)}`
  // Dynamic tool specs belong to thread/start, not turn/start. A change in
  // offered names or schemas requires a new thread; descriptions can vary by turn.
  const signature = await fingerprint([rules, catalog.tools.map((t) => [t.name, t.inputSchema])])
  const { version, threadId } = await claim($, key, signature, e.agentId)
  if (!threadId || threadId !== loop.threadId) await retire($, loop)
  const input = inputs(
    await messages($, e.agentId),
    prompt,
    !!threadId,
    !loop.pipe || loop.lastModel !== model,
  )
  const sections = child ? [] : (await $.prompt.compose()).sections
  const turn: Turn = { key, version, id: e.turnId, signature, catalog, model }
  loop.turn = turn
  loop.pipe ??= await open($, cwd)
  await send($, loop.pipe, {
    type: 'turn',
    model,
    threadId,
    effort: effort(e.effort),
    cwd,
    ephemeral: false,
    tools: catalog.tools,
    instructions: [instructions(child, catalog.hasMessage, sections), rules].filter(Boolean).join('\n\n'),
    input,
  })
  return turn
}

async function reply($: EngineInterface, pipe: Pipe, turn: Turn, agentId?: string) {
  const pending = turn.pending!
  const result = toolReply(await messages($, agentId), pending.hostId)
  if (!result) throw Error('Claude tool result missing. The action will not be retried.')
  await send($, pipe, { type: 'result', id: pending.id, ...result })
  if (pending.final && result.success) turn.delivered = true
  turn.pending = undefined
}

/** to-human can close a turn above our turn.step. Acknowledge that callback
 * from the recorded result; never run another tool once Claude has finished. */
export async function complete($: EngineInterface, loop: Loop, e: TurnCompleteInput, signal: AbortSignal) {
  const { turn, pipe } = loop
  if (!turn || !pipe || turn.id !== e.turnId) return
  let reusable = false
  try {
    if (e.reason !== 'answer') return
    if (turn.pending?.final) {
      await reply($, pipe, turn, e.agentId)
      if (!turn.delivered) return
      for (;;) {
        const ev = await receive($, pipe, signal)
        if (ev.type === 'tool') return
        if (ev.type === 'done') {
          turn.done = ev.threadId
          break
        }
      }
    }
    if (!turn.done) return
    const rows = await $.session.messages({ agentId: e.agentId, last: 1 })
    const anchor = Array.isArray(rows) ? rows[0]?.uuid : undefined
    if (!anchor) return
    const saved = await $.store.set(
      turn.key,
      { anchor, signature: turn.signature, threadId: turn.done },
      { ifVersion: turn.version },
    )
    reusable = saved.isSet && !e.agentId
    loop.threadId = turn.done
    loop.lastModel = turn.model
  } finally {
    if (loop.turn === turn) {
      loop.turn = undefined
      if (!reusable) await retire($, loop)
    }
  }
}

export async function* step(
  $: EngineInterface,
  loop: Loop,
  e: TurnStepInput,
  model: string,
  prompt: string,
  rules: string,
  signal: AbortSignal,
): AsyncGenerator<TurnStepChunk, TurnStepResult> {
  if (loop.failed === e.turnId) {
    yield { kind: 'stop', stopReason: 'end_turn', usage: null }
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null }
  }
  let answer = '',
    cost: TurnUsage | null = null
  let call: { name: string; input: Record<string, unknown> } | null = null
  const hostId = `toolu_codex_${crypto.randomUUID().replace(/-/g, '')}`
  try {
    let turn = loop.turn
    if (!turn) {
      turn = await begin($, loop, e, model, prompt, rules)
    } else if (turn.id !== e.turnId || turn.model !== model) {
      throw Error('Codex turn changed while tools were running.')
    } else if (turn.synthetic) {
      const result = toolReply(await messages($, e.agentId), turn.synthetic)
      if (!result?.success) throw Error('Final message delivery was not confirmed.')
    } else if (turn.pending && turn.pending.index < e.index) {
      await reply($, loop.pipe!, turn, e.agentId)
    } else throw Error('Unexpected Codex continuation; no pending tool.')
    while (!turn.done) {
      const ev = await receive($, loop.pipe!, signal)
      if (loop.turn !== turn || signal.aborted) throw Error('Interrupted.')
      if (ev.type === 'text') {
        if (!ev.text) continue
        yield { kind: 'text', index: 0, text: ev.text }
        answer += ev.text
      } else if (ev.type === 'tool') {
        call = resolveCall(turn.catalog, ev.name, ev.input)
        if (!call) {
          await send($, loop.pipe!, {
            type: 'result',
            id: ev.id,
            success: false,
            contentItems: [{ type: 'inputText', text: 'Not an available Claude tool or invalid input.' }],
          })
          continue
        }
        turn.pending = {
          hostId,
          id: ev.id,
          index: e.index,
          final: call.name === MESSAGE && call.input.final === true,
        }
        break
      } else {
        turn.done = ev.threadId
        cost = usage(e.model, ev)
        if (turn.catalog.hasMessage && !turn.delivered && answer.trim()) {
          turn.synthetic = hostId
          call = { name: MESSAGE, input: { text: answer.trim(), final: true } }
        }
      }
    }
  } catch (err) {
    const notify =
      !e.agentId &&
      !loop.turn?.synthetic &&
      !loop.turn?.delivered &&
      (loop.turn?.catalog.hasMessage ?? (await $.tool.list()).some((t) => t.name === MESSAGE))
    await retire($, loop)
    loop.failed = e.turnId
    if (!signal.aborted) {
      const text = `${answer ? '\n' : ''}Codex: ${err instanceof Error ? err.message : String(err)}`
      if (notify) call = { name: MESSAGE, input: { text, final: true } }
      answer += text
      yield { kind: 'text', index: 0, text }
    }
  }
  if (call) {
    const index = answer ? 1 : 0
    yield { kind: 'tool', index, id: hostId, name: call.name }
    yield { kind: 'input', index, json: JSON.stringify(call.input) }
  }
  const stopReason = call ? 'tool_use' : 'end_turn'
  yield { kind: 'stop', stopReason, usage: cost }
  return { turnId: e.turnId, index: e.index, answer, toolUses: call ? [call] : [], stopReason, usage: cost }
}
