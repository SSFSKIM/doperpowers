import type {
  EngineInterface,
  TurnCompleteInput,
  TurnStepInput,
  TurnStepResult,
  TurnStepChunk,
  TurnUsage,
} from 'claude-code'
import { effort, inputs, instructions, messages } from './context'
import { buildCatalog, followUp, resolveCall, toolReply } from './tools'
import { close, open, receive, send, StaleThread, usage, type Pipe } from './transport'

const MESSAGE = 'mcp__to-human__message'
type Pending = { hostId: string; id: string; final: boolean; index: number }
type Cursor = { threadId: string; turnId: string }
type Checkpoint = Cursor & { anchor: string; first: string; signature: string }
type Turn = {
  id: string
  key: string
  version: number
  signature: string
  model: string
  catalog: ReturnType<typeof buildCatalog>
  pending?: Pending
  done?: Cursor
  delivered?: boolean
  synthetic?: string
}
export type Loop = {
  hidden?: Set<string>
  pipe?: Pipe
  threadId?: string
  lastModel?: string
  turn?: Turn
  failed?: string
}
export const loopKey = (agent?: string) => agent ?? 'main'

export async function retire($: EngineInterface, loop: Loop) {
  const { pipe, turn } = loop
  loop.pipe = undefined
  loop.turn = undefined
  loop.threadId = undefined
  if (pipe) await close($, pipe)
  if (turn) await $.store.delete(turn.key, { ifVersion: turn.version }).catch(() => {})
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
  let resume: Cursor | undefined
  if (cp?.signature === signature && cp.threadId && cp.turnId && cp.anchor && cp.first) {
    // A row kept through compaction still anchors messages({after}), hiding
    // the replacement summary. Match both ends of the retained prefix.
    const rows = await $.session.messages({ agentId, last: 4096 })
    if (Array.isArray(rows) && rows[0]?.uuid === cp.first) {
      const anchor = rows.findIndex((r) => r.uuid === cp.anchor)
      if (anchor >= 0 && !rows.slice(anchor + 1).some((r) => r.role === 'assistant')) resume = cp
    }
  }
  const claim = await $.store.set(key, null, { ifVersion: held.version })
  if (!claim.isSet) throw Error('Another Claude process is advancing this conversation.')
  return { version: claim.version, resume }
}

async function begin(
  $: EngineInterface,
  loop: Loop,
  e: TurnStepInput,
  model: string,
  prompt: string,
  rules: string,
  signal: AbortSignal,
) {
  const child = e.agentId !== undefined
  const cwd = await $.session.cwd()
  const catalog = buildCatalog(
    (await $.tool.list()).filter((t) => !loop.hidden?.has(t.name)),
    child,
  )
  const key = `thread:${await $.session.id()}:${loopKey(e.agentId)}`
  // Dynamic tool specs belong to thread/start, not turn/start. A change in
  // offered names or schemas requires a new thread; descriptions can vary by turn.
  const signature = await fingerprint([rules, catalog.tools.map((t) => [t.name, t.inputSchema])])
  const { version, resume } = await claim($, key, signature, e.agentId)
  if (!resume || resume.threadId !== loop.threadId) await retire($, loop)
  const turn: Turn = { key, version, id: e.turnId, signature, catalog, model }
  loop.turn = turn
  const rows = await messages($, e.agentId)
  const sections = child ? [] : (await $.prompt.compose()).sections
  const command = {
    type: 'turn',
    model,
    effort: effort(e.effort),
    cwd,
    ephemeral: false,
    tools: catalog.tools,
    instructions: [instructions(child, catalog.hasMessage, sections), rules].filter(Boolean).join('\n\n'),
  }
  // A stale response is safe to recover only during the initial resume
  // handshake, before the driver has sent any new input to the model.
  let cursor = resume
  for (;;) {
    const input = inputs(rows, prompt, !!cursor, !loop.pipe || loop.lastModel !== model)
    if (signal.aborted || loop.turn !== turn) throw Error('Interrupted.')
    const pipe = loop.pipe ?? (await open($, cwd))
    if (signal.aborted || loop.turn !== turn) {
      await close($, pipe)
      throw Error('Interrupted.')
    }
    loop.pipe = pipe
    await send($, pipe, { ...command, threadId: cursor?.threadId, expectedTurnId: cursor?.turnId, input })
    try {
      const first = await receive($, pipe, signal)
      return { turn, first }
    } catch (err) {
      if (!cursor || !(err instanceof StaleThread)) throw err
      await close($, pipe)
      loop.pipe = undefined
      cursor = undefined
    }
  }
}

async function reply($: EngineInterface, pipe: Pipe, turn: Turn, agentId?: string) {
  const pending = turn.pending!
  const rows = await messages($, agentId)
  const result = toolReply(rows, pending.hostId)
  if (!result) throw Error('Claude tool result missing. The action will not be retried.')
  await send($, pipe, { type: 'result', id: pending.id, ...result })
  // A standalone final ends the turn above this hook. If the receipt came
  // with new input it went to Codex in the callback and needs a fresh answer.
  if (pending.final && result.success) turn.delivered = !followUp(rows, pending.hostId).length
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
          turn.done = { threadId: ev.threadId, turnId: ev.turnId }
          break
        }
      }
    }
    if (!turn.done || loop.turn !== turn) return
    const rows = await $.session.messages({ agentId: e.agentId, last: 4096 })
    if (!Array.isArray(rows) || loop.turn !== turn) return
    const first = rows[0]?.uuid,
      anchor = rows.at(-1)?.uuid
    if (!anchor || !first || rows.at(-1)?.role !== 'assistant') return
    const saved = await $.store.set(
      turn.key,
      { first, anchor, signature: turn.signature, ...turn.done },
      { ifVersion: turn.version },
    )
    if (loop.turn !== turn) {
      if (saved.isSet) await $.store.delete(turn.key, { ifVersion: saved.version })
      return
    }
    reusable = saved.isSet && !e.agentId
    loop.threadId = turn.done.threadId
    loop.lastModel = turn.model
  } finally {
    if (loop.turn === turn) {
      if (!reusable) await retire($, loop)
      else loop.turn = undefined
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
    let first: Awaited<ReturnType<typeof receive>> | undefined
    if (!turn) {
      const start = await begin($, loop, e, model, prompt, rules, signal)
      turn = start.turn
      first = start.first
    } else if (turn.id !== e.turnId || turn.model !== model) {
      throw Error('Codex turn changed while tools were running.')
    } else if (turn.synthetic) {
      const rows = await messages($, e.agentId)
      const result = toolReply(rows, turn.synthetic)
      if (!result?.success || !turn.done) throw Error('Final message delivery was not confirmed.')
      const feedback = followUp(rows, turn.synthetic)
      if (feedback.length) {
        // The preceding Codex turn is over. Feed only the new blocks into
        // the same thread; repeating turn.start here would replay work.
        turn.synthetic = undefined
        await send($, loop.pipe!, {
          type: 'turn',
          model,
          cwd: await $.session.cwd(),
          effort: effort(e.effort),
          threadId: turn.done.threadId,
          expectedTurnId: turn.done.turnId,
          tools: turn.catalog.tools,
          ephemeral: false,
          input: inputs([{ role: 'user', content: feedback }], '', false),
        })
        turn.done = undefined
      }
    } else if (turn.pending && turn.pending.index < e.index) {
      await reply($, loop.pipe!, turn, e.agentId)
    } else throw Error('Unexpected Codex continuation; no pending tool.')
    while (!turn.done) {
      const ev = first ?? (await receive($, loop.pipe!, signal))
      first = undefined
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
        turn.done = { threadId: ev.threadId, turnId: ev.turnId }
        cost = usage(e.model, ev)
        const final = (ev.finalText ?? answer).trim()
        if (turn.catalog.hasMessage && !turn.delivered && final) {
          turn.synthetic = hostId
          call = { name: MESSAGE, input: { text: final, final: true } }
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
