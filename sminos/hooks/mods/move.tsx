import type { AgentReportInput, AgentReportResult, EngineInterface, On, TurnStepInput } from 'claude-code'

import type { MoveKept } from '../../types/sminos'
import { PLUGIN } from './ask'
import { state } from './bridge-state'
import type { Answer, Command } from './bridge-state'
import { MAIN, caughtFile, errorText, homeOf, loopName, loopOf, moving, owners, ownersKept, ownersNow, owns, readList, schedules, textOf, waitForWord, wakeAll } from './move-state'
import type { Caught, MoveCall, Rest } from './move-state'
import { NOTIFICATION, NOT_REPORTED, STALL_MS, answered, clearCalls, cutWaiting, fileCaught, firstHeld, hold, inTurn, isEvent, isHand, isRest, letGo, limitOf, mayFinish, notRun, owe, rowReadies, rowShows, scriptStands, viewLoops } from './move-rest'
import { GATED, ORPHAN, gateNow, gateStand, giveLeft, gating, goesOn, isHeld, isShut, isToCome, isWaitWord, keepCaught, knowGate, lookAtGate, mainOver, mainShut, rewordEnd, rewordOrphan, sessionIs, shutReason, takeReport, tellFinished, tookIn } from './move-gate'

/**
 * The session's move to another machine, on this side of the engine (docs/doperpowers/specs/2026-12-26-session-move-design.md,
 * D3, D8, D9 and X3): the hooks and the bridge's ops. move-state.tsx holds the table of the loops, move-rest.tsx the hold
 * before the stop, move-gate.tsx the gate, the guard and the revival after the start.
 *
 * Every session runs these hooks, and in every session but one that moves they pass each event on, having noted what the
 * table needs. The bridge's `turn.step` hook asks `beforeRequest` before anything else of its own: one hook in a response's
 * stream rather than two. Every other event has a hook of its own here, registered outside the bridge's (`registerMove`),
 * but for the calls (`registerMoveCalls`), which sit just inside it, so that the bridge shows a refused call as the session
 * saw it, and outside every other mod and plugin, so that what holds a call beneath (a dialog, an ask) is answered over.
 */

/** Where a hold is kept for a reload of the module: the next instance holds before its first request passes. */
const KEPT = { plugin: 'sminos', key: 'move' } as const
export const MOVE_OPS: ReadonlySet<string> = new Set(['move-rest', 'move-state', 'move-release', 'move-who', 'move-open'])
/** The ops that look and change nothing, which a held session goes on answering; `sheet` too, a press on the question sheet being recorded for the session wherever it lives. */
const LOOKS: ReadonlySet<string> = new Set(['ping', 'read', 'sheet'])
const LEASE_MAX_MS = 10 * 60_000
/** How often a closed gate is looked at besides the word over the bridge, whose child may be starting again. */
export const GATE_LOOK_MS = 5_000

let isAdopted = false

/** Forgets that the kept hold was looked for (tests). */
export function resetMoveHooks() {
  isAdopted = false
  looking = undefined
}

/** Everything a hook rests on, known: the gate, and a hold the module before this one had. */
async function known($: EngineInterface) {
  if (gating.gate === undefined) {
    await knowGate($)
  }
  if (!isAdopted) {
    const kept = await $.state.get(KEPT).then((r) => r.value, () => null)
    await ownersKept($)
    if (!isAdopted) {
      isAdopted = true
      if (kept !== null && kept !== undefined && moving.rest === undefined) {
        const now = await $.clock.now()
        const rest = hold($, now, { op: kept.op, to: kept.to, leaseMs: kept.leaseMs, limitMs: Math.max(0, kept.limitAt - now), stallMs: await stallOf($) })
        rest.sealedUntil = kept.sealedUntil
        await readList<Caught>($, caughtFile(await homeOf($), kept.op)).then(
          (before) => rest.caught.unshift(...before),
          () => (rest.isUnfiled = true),
        )
      }
    }
  }
}

/** `known`, waited for where the first look failed: whether the session may act is then settled one way or the other (knowGate). */
async function settled($: EngineInterface) {
  await known($)
  while (gating.gate === undefined && (await $.process.run(['/bin/sleep', '1'], { cwd: '/', timeoutMs: 10_000 }).then(() => true, () => false))) {
    await known($)
  }
}

let looking: { cancel: () => void } | undefined
/** What the session is to do once its gate says so: looked at until it is live, or lives elsewhere. */
function follow($: EngineInterface) {
  looking?.cancel()
  looking = undefined
  const gate = gateNow()
  if (gate?.kind === 'away') {
    $.ui.log(gate.words)
    $.ui.toast(gate.words)
  } else if (gate === undefined || (gate.kind === 'gated' && gate.phase !== 'live')) {
    const look = () => {
      const now = gateNow()
      if (now !== undefined && (now.kind !== 'gated' || now.phase === 'live')) {
        looking?.cancel()
        looking = undefined
        return
      }
      void lookAtGate($).catch((error: unknown) => $.ui.log(`move: the agents were not started again: ${errorText(error)}`, { to: 'debug' }))
    }
    looking = $.clock.every(GATE_LOOK_MS, look)
    $.clock.after(0, look)
  } else if (gate.kind === 'gated') {
    $.clock.after(0, () => void giveLeft($).catch((error: unknown) => $.ui.log(`move: what came during it was not given: ${errorText(error)}`, { to: 'debug' })))
  }
}

/** Why nothing is taken in now, or undefined: the bridge answers a delivery with it, code `moving`. */
export function movingRefusal(op: string): Answer | undefined {
  if (MOVE_OPS.has(op) || (LOOKS.has(op) && (op !== 'sheet' || !isShut()))) {
    return undefined
  }
  if (moving.rest !== undefined) {
    return { ok: false, code: 'moving', error: `the session is being moved to ${moving.rest.to}: nothing is given to it here now` }
  }
  const why = shutReason()
  return why === undefined ? undefined : { ok: false, code: 'moving', error: why }
}

// ------------------------------------------------------------------ requests

/**
 * Whether a loop's model request may go, once it may: `go`; `end`, answered here with a text and no request; `gone`, its
 * turn was cancelled while it waited.
 */
export async function beforeRequest($: EngineInterface, e: Pick<TurnStepInput, 'agentId' | 'turnId'>, signal: AbortSignal | undefined): Promise<{ kind: 'go' } | { kind: 'gone' } | { kind: 'end'; text: string }> {
  const loop = inTurn(e.agentId, e.turnId)
  for (;;) {
    await known($)
    if (signal?.aborted === true) {
      loop.phase = 'turn'
      return { kind: 'gone' }
    }
    const stand = gateStand(loop.id)
    if (stand.kind === 'end') {
      loop.phase = 'turn'
      return stand
    }
    if (stand.kind === 'go' && (moving.rest === undefined || mayFinish(loop))) {
      loop.asked++
      goesOn(loop.id)
      loop.phase = 'request'
      clearCalls(loop)
      loop.heldAt = undefined
      return stand
    }
    loop.phase = 'held'
    loop.heldAt ??= await $.clock.now()
    // Changed while the clock was read: looked at again, not slept over.
    if (gateStand(loop.id).kind === stand.kind && (stand.kind === 'wait' || moving.rest !== undefined)) {
      if ((await waitForWord($, loop, signal, gating.gate === undefined ? 1 : 20)) || gating.gate === undefined) {
        continue
      }
      // Nothing to wait on: past the hook's own time the engine would let the request go, whatever was said of it.
      if (stand.kind === 'wait') {
        loop.phase = 'turn'
        return { kind: 'end', text: `Nothing was done here: ${shutReason() ?? GATE_UNREAD}, and this process cannot wait for it.` }
      }
      // A stop may be under way: the turn ends rather than ask. The mover sees the row, and the stop does not come about.
      if (moving.rest !== undefined && moving.rest.sealedUntil !== 0) {
        loop.phase = 'turn'
        return { kind: 'end', text: `Nothing more was done here: this session is being moved to ${moving.rest.to}, and this process cannot wait for it.` }
      }
      $.ui.log('move: no process can be started to wait on: the hold is let go', { to: 'debug' })
      letGo($)
    }
  }
}

/** A request over, whatever became of it. */
export function requestOver(agentId: string | undefined) {
  const loop = loopOf(agentId)
  if (loop.phase === 'request') {
    loop.phase = 'turn'
  }
}

// ------------------------------------------------------------------ calls

const WHAT_MAX = 200
function whatOf(e: Record<string, unknown>): string {
  const v = e.command ?? e.description ?? e.file_path ?? e.prompt ?? e.pattern ?? e.url ?? e.to
  return typeof v === 'string' ? v.slice(0, WHAT_MAX) : ''
}

/**
 * Whether a call is one this module or another of the plugin's makes itself: what a move is made of (a stand-in, the word to an
 * agent), or an op's. The origin alone does not say so: every call the model makes in an agent the plugin started by a
 * message, as the revival and MessageAgent do, has the plugin for its origin too. A plugin's own call has an id of the engine's
 * making (`toolu_plugin_…`, 2.1.358).
 */
const isOwn = (e: { tool: string; tool_use_id?: string }, origin: { plugin?: string } | undefined) =>
  origin?.plugin === PLUGIN && e.tool !== 'AskUserQuestion' && (e.tool_use_id === undefined || e.tool_use_id.startsWith('toolu_plugin_'))

export function registerMoveCalls(on: On) {
  // `/^/` misses Code Mode's own tool, which a matcher must spell (EngineEventOf, 'tool.call').
  for (const tool of [/^/, 'REPL' as never]) {
    on('tool.call', { tool }, async ($, e, next) => {
      if (isOwn(e, next.origin)) {
        return next(e)
      }
      await known($)
      if (!isHand(e.tool)) {
        if (moving.rest !== undefined && !isRest(loopOf(e.agentId), e.tool)) {
          return { deny: notRun(moving.rest.to) }
        }
        const why = shutReason(loopName(e.agentId))
        if (why !== undefined) {
          return { deny: `[sminos] This call was not run: ${why}. Make it again later.` }
        }
      }
      const loop = loopOf(e.agentId)
      let cut: (deny: string) => void = () => undefined
      const isCut = new Promise<string>((resolve) => (cut = resolve))
      const isHooks = e.tool.startsWith('mcp__')
      const call: MoveCall = { id: e.tool_use_id ?? '', tool: e.tool, what: whatOf(e as Record<string, unknown>), begun: isHooks, cut, ...(isHooks && { since: Date.now() }) }
      loop.calls.add(call)
      const run = next(e)
      const over = () => void answered.delete(call.id)
      void run.then(over, over)
      try {
        const first = await Promise.race([run.then((result) => ({ result })), isCut.then((deny) => ({ deny }))])
        if ('deny' in first) {
          return { deny: first.deny }
        }
        taskStarted($, e.agentId, first.result)
        scriptStands(loop, e as { tool: string; cell_id?: unknown }, first.result)
        return first.result
      } finally {
        loop.calls.delete(call)
      }
    }).catch((_, e, next) => (next.called || !isHeld(loopName(e.agentId)) ? next(e) : { deny: '[sminos] This call was not run: the session is being moved. Make it again.' }))

    on('tool.run', { tool }, async (_$, e, next) => {
      if (isOwn(e, next.origin)) {
        return next(e)
      }
      const said = e.tool_use_id === undefined ? undefined : answered.get(e.tool_use_id)
      if (said !== undefined || (moving.rest !== undefined && !isHand(e.tool) && !isRest(loopOf(e.agentId), e.tool))) {
        return { deny: said ?? notRun((moving.rest as Rest).to) }
      }
      for (const call of loopOf(e.agentId).calls) {
        if (call.id === e.tool_use_id) {
          call.begun = true
          call.since = Date.now()
        }
      }
      const result = await next(e)
      if ('isEnd' in result && result.isEnd === true) {
        loopOf(e.agentId).isEnding = true
      }
      return result
    }).catch((_, e, next) => next(e))
  }

  on('tool.check', { tool: /^/ }, async (_$, e, next) => {
    const verdict = await next(e)
    if (verdict.decision !== 'ask') {
      return verdict
    }
    // A stand-in's command is this plugin's own, made by the mover: no dialog, no classifier. A rule that refuses it still does.
    const command = (e.input as { command?: unknown } | undefined)?.command
    if (e.tool === 'Bash' && next.origin?.plugin === PLUGIN && typeof command === 'string' && gating.own.has(command)) {
      return { decision: 'allow' }
    }
    for (const call of loopOf(e.agentId).calls) {
      if (e.tool_use_id !== undefined && call.id === e.tool_use_id) {
        call.begun = false
        cutWaiting(call)
      }
    }
    return verdict
  }).catch((_, e, next) => next(e))
}

// ------------------------------------------------------------------ the other hooks

/**
 * Words kept for later: who they are for, and where they came from. Kept in the same step in which the hold was found, so
 * that a release in between gives them (letGo) rather than loses them. On disk too before their sender is answered: the stop
 * may freeze the process at any moment after the last look, and reads them there (sminos_move_rest.py).
 */
function caught($: EngineInterface, rest: Rest, to: string, text: string, origin: string): Promise<void> {
  rest.caught.push({ to, text, origin, at: Date.now() })
  return fileCaught($, rest).catch((error: unknown) => $.ui.log(`move: what came during the hold is kept in memory alone: ${errorText(error)}`, { to: 'debug' }))
}

/** The origins whose words the engine or the person's box keeps by itself, so they are not caught; nor is a plugin's, which reads the drop. */
const KEPT_BY_SENDER: ReadonlySet<string> = new Set(['composer', 'task-notification'])

export function registerMove(on: On) {
  on('session.start', { surface: /^/ }, async ($, e, next) => {
    // Before what is beneath starts: the sheet's start and the bridge's go by it.
    await known($)
    const started = await next(e)
    follow($)
    return started
  })

  on('classic.SessionStart', { hook_event_name: 'SessionStart' }, async ($, e, next) => {
    if (e.agent_id === undefined && typeof e.session_id === 'string') {
      const isAnother = sessionIs($, e.session_id)
      await known($)
      if (isAnother) {
        follow($)
      }
    }
    return next(e)
  }).catch((_, e, next) => next(e))

  on('agent.spawn', { description: /^/ }, async ($, e, next) => {
    // The engine asks once: refused only because the gate was not read yet, its agent would never be started again.
    await settled($)
    const resumed = e.resume?.agentId
    // The engine's own restart, which alone carries no message: under a gate every agent is started by the revival. While
    // the gate cannot be read, nothing starts either.
    const gate = gateNow()
    if (resumed !== undefined && e.prompt === '' && (gate === undefined || gate.kind === 'away' || (gate.kind === 'gated' && (gate.phase !== 'live' || !gate.revival.done)))) {
      return { deny: shutReason() ?? 'sminos starts this agent again itself' }
    }
    if (resumed !== undefined && isToCome(resumed, e.prompt)) {
      return { deny: COMING }
    }
    const starter = loopName(e.parentAgentId)
    if (resumed === undefined && isHeld(starter)) {
      return { deny: moving.rest !== undefined ? notRun(moving.rest.to) : (shutReason(starter) ?? GATE_UNREAD) }
    }
    const result = await next(e)
    const id = resumed ?? result.agentId
    if (id !== undefined) {
      const loop = loopOf(id)
      loop.type = e.subagentType
      loop.description = e.description
      if (e.parentAgentId !== undefined) {
        loop.parent = e.parentAgentId
      }
      if (e.workflow !== undefined) {
        loop.workflow = e.workflow.runId
      }
    }
    return result
  }).catch((_, e, next) => (next.called || !isHeld(loopName(e.parentAgentId)) ? next(e) : { deny: GATE_UNREAD }))

  on('turn.start', { turnId: /./ }, async ($, e, next) => {
    const loop = inTurn(e.agentId, e.turnId)
    if (loop.phase === 'idle') {
      loop.phase = 'turn'
      loop.report = undefined
      clearCalls(loop)
    }
    if (e.agentId !== undefined) {
      await tellFinished($, e.agentId)
    }
    return next(e)
  })

  on('turn.complete', { turnId: /./ }, async ($, e, next) => {
    try {
      return await next(e)
    } finally {
      const loop = loopOf(e.agentId)
      // The code tool ends its scripts with an agent's run, and with a turn of main's that was cut short.
      if (e.agentId !== undefined || e.isAborted) {
        loop.scripts.clear()
      }
      if (loop.turnId === e.turnId) {
        loop.phase = 'idle'
        loop.heldAt = undefined
        if (e.agentId !== undefined && loop.workflow === undefined) {
          loop.report = 'due'
          // Some runs report to nobody. A later turn of it has a wait of its own.
          $.clock.after(REPORT_DUE_MS, () => (loop.report === 'due' && loop.turnId === e.turnId ? (loop.report = undefined) : undefined))
        }
      }
      if (e.agentId === undefined) {
        void mainOver($)
      }
    }
  })

  on('session.compact', { trigger: /^/ }, async ($, e, next) => {
    await known($)
    if (isHeld(loopName(e.agentId))) {
      return { skip: moving.rest !== undefined ? `the session is being moved to ${moving.rest.to}` : (shutReason(loopName(e.agentId)) ?? GATE_UNREAD) }
    }
    const loop = loopOf(e.agentId)
    loop.compacting++
    try {
      return await next(e)
    } finally {
      loop.compacting--
      // Its summary may not be on disk yet: only its next request says that the loop stands.
      loop.open.add('compaction')
      loop.isReady = false
    }
  }).catch((_, e, next) => next(e))

  // What reaches the engine for the session without sminos: dropped with words the person reads, and kept, to be given once
  // the session goes on. The engine's own notices pass: they are owed to their loop, and named with what it has not read.
  on('prompt.submit', { text: /^/ }, async ($, e, next) => {
    await known($)
    const origin = e.origin.kind
    if (origin === 'task-notification') {
      return next(e)
    }
    const { rest } = moving
    if (rest !== undefined) {
      if (!KEPT_BY_SENDER.has(origin) && origin !== 'plugin' && e.command === undefined) {
        await caught($, rest, MAIN, e.text, origin)
      }
      return { drop: `This session is being moved to ${rest.to}. What you sent did not reach it here.` }
    }
    const why = mainShut(origin, e.text)
    if (why !== undefined) {
      if (gateNow()?.kind === 'gated' && !KEPT_BY_SENDER.has(origin) && origin !== 'plugin' && e.command === undefined) {
        await keepCaught($, { text: e.text, origin })
      }
      return { drop: why }
    }
    // A prompt that waits its turn is owed to main until its row is in.
    if (e.command === undefined) {
      const owed = { kind: 'prompt' as const, mark: e.text.slice(0, 400), text: e.text, from: origin }
      const main = loopOf(undefined)
      owe(main, owed)
      const item = main.owed[main.owed.length - 1]
      const entered = await next(e)
      if (entered.drop !== undefined) {
        main.owed = main.owed.filter((o) => o !== item)
      }
      return entered
    }
    return next(e)
  }).catch((_, e, next) => (next.called || !isHeld(MAIN) ? next(e) : { drop: 'This session is being moved.' }))

  on('session.receive', { text: /^/ }, async ($, e, next) => {
    await known($)
    // One agent's words to another of this session are owed to that one. Whether the session may act not being known yet keeps
    // the request back, not the words.
    if (e.agentId !== undefined || (moving.rest === undefined && mainShut(e.origin.kind, e.text) === undefined)) {
      return next(e)
    }
    const { rest } = moving
    if (rest !== undefined) {
      // A subagent's hand-back is owed to main already, and named with what it has not read.
      if (loopOf(undefined).owed.some((o) => o.kind === 'report' && e.text.includes(`from="${o.mark}"`))) {
        return next(e)
      }
      await caught($, rest, MAIN, e.text, e.origin.kind)
    } else {
      await keepCaught($, { text: e.text, origin: e.origin.kind })
      // A hand-back is filed for the process after this one too: it is given from here alone.
      const main = loopOf(undefined)
      const reports = main.owed.filter((o) => o.kind === 'report' && e.text.includes(`from="${o.mark}"`))
      main.owed = main.owed.filter((o) => !reports.includes(o))
      await tookIn($, reports.map((o) => o.mark))
    }
    return { consumed: 'the session is being moved' }
  }).catch((_, e, next) => next(e))

  on('session.send', { text: /^/ }, async ($, e, next) => {
    if (isToCome(e.to, e.text)) {
      return { isDelivered: false as const, reason: COMING }
    }
    const sent = await next(e)
    if (sent.isDelivered && !gating.rerouted.has(e.text) && /^a[0-9a-f]{16}$/.test(e.to)) {
      owe(loopOf(e.to), { kind: 'message', mark: markOf(e.text), text: e.text, ...(e.agentId !== undefined && { from: e.agentId }) })
    }
    return sent
  }).catch((_, e, next) => next(e))

  on('agent.report', { agentId: /./ }, async ($, e, next) => {
    const loop = loopOf(e.agentId)
    loop.report = 'sent'
    try {
      return await passReport($, e, next)
    } finally {
      loop.report = undefined
    }
  }).catch((_, e, next) => next(e))

  on('session.append', { door: /^/ }, async ($, e, next) => {
    const text = textOf(e.message.content)
    if (e.door === 'queue') {
      for (const one of text.match(NOTIFICATION) ?? []) {
        // The end of a stand-in is said, and kept should the session move again, as the end of what it stands for.
        noteQueued(one, gateNow()?.kind === 'gated' ? await rewordEnd($, one) : undefined)
      }
      return next(e)
    }
    let input = e
    if (text.includes('<task-notification>') && gateNow()?.kind === 'gated') {
      const { content } = e.message
      const said = typeof content === 'string' ? await rewordEach($, content) : await Promise.all(content.map(async (b) => (b.type === 'text' && typeof b.text === 'string' ? { ...b, text: await rewordEach($, b.text) } : b)))
      input = { ...e, message: { ...e.message, content: said } } as typeof e
    }
    const stored = await next(input)
    if (stored.deny === undefined) {
      const loop = loopOf(e.agentId)
      if (e.door === 'prompt' || e.door === 'response' || e.door === 'tool-result' || e.door === 'delivery') {
        loop.lastRow = stored.uuid
      }
      if (e.door === 'response') {
        loop.responses++
      }
      rowReadies(loop, e.door, e.message.content)
      const owed = loop.owed.length
      const shown = rowShows(loop, e.door, text, e.door === 'tool-result' && loop.owed.length > 0 ? textOf(e.message.content, true) : '')
      if (loop.owed.length < owed) {
        // Whatever it came by, it is read only once it is on disk.
        loop.lastRow = stored.uuid
      }
      if (e.door !== 'response') {
        const ends = (text.match(NOTIFICATION) ?? []).filter((n) => !ORPHAN.test(n))
        await tookIn($, [...shown, ...ends.flatMap((n) => /<task-id>([^<]+)<\/task-id>/.exec(n)?.[1] ?? [])])
      }
    }
    return stored
  }).catch((_, e, next) => next(e))

  // An update installed meanwhile: a module loaded now would know none of the loops, and the move would wait for nothing.
  on('command.run', { command: 'reload-plugins' }, (_, e, next) => (moving.rest === undefined ? (gating.gate?.kind === 'gated' && isShut() ? { text: `The plugins are not reloaded now: ${GATED}, or its agents are only just being started again.` } : next(e)) : { text: `The plugins are not reloaded now: the session is being moved to ${moving.rest.to}.` }))
}

/** An agent's report, given to whoever waits for it, and owed to that one until a row brings it. */
async function passReport($: EngineInterface, e: AgentReportInput, next: (e: AgentReportInput) => Promise<AgentReportResult>): Promise<AgentReportResult> {
  const result = await next(e)
  if (result.consumed !== undefined) {
    return result
  }
  if (isWaitWord(e.agentId, result.text)) {
    return { consumed: 'that agent waits, as before the move' }
  }
  if (await takeReport($, e.agentId, e.parentAgentId, e.status, result.text).catch(() => false)) {
    return { consumed: 'given to the agent that waits for it' }
  }
  if (!result.text.startsWith(NOT_REPORTED)) {
    // The row names the agent, as a notification's task or a hand-back's sender.
    owe(loopOf(e.parentAgentId), { kind: 'report', mark: e.agentId, text: result.text, from: e.agentId })
  }
  return result
}

/** How long the engine may take from the end of an agent's turn to its report. */
const REPORT_DUE_MS = 60_000
const COMING = 'that agent is being started again after this session was moved, and nothing was sent to it: send it once more in a minute'
const GATE_UNREAD = 'whether this session may act here is not known yet'
const markOf = (text: string) => (text.trim().split('\n')[0] ?? '').slice(0, 200)

/** A row's text with each task's notice in it as it is true here (move-gate.tsx), the rest as it was. */
async function rewordEach($: EngineInterface, text: string): Promise<string> {
  let said = ''
  let from = 0
  for (const one of text.matchAll(NOTIFICATION)) {
    said += text.slice(from, one.index) + (rewordOrphan(one[0]) ?? (await rewordEnd($, one[0])) ?? one[0])
    from = one.index + one[0].length
  }
  return said + text.slice(from)
}

/** The engine's record of a notice it queued: the end of a command, owed to the loop that started it until a row shows it. An agent's end is owed as its report is. */
function noteQueued(text: string, said = text) {
  const id = /<task-id>([^<]+)<\/task-id>/.exec(text)?.[1]
  const owner = id === undefined ? undefined : owners.get(id)
  if (id === undefined || owner === undefined || moving.noticed.has(text)) {
    return
  }
  moving.noticed.add(text)
  if (moving.noticed.size > 500) {
    moving.noticed.delete(moving.noticed.values().next().value as string)
  }
  owe(loopOf(owner === MAIN ? undefined : owner), { kind: isEvent(text) ? 'event' : 'notice', mark: `<task-id>${id}</task-id>`, text: said, from: id })
}

function taskStarted($: EngineInterface, agentId: string | undefined, result: { result?: unknown }) {
  const r = result.result as { backgroundTaskId?: unknown; taskId?: unknown } | null | undefined
  const id = typeof r === 'object' && r !== null ? (r.backgroundTaskId ?? r.taskId) : undefined
  if (typeof id === 'string') {
    owns($, id, loopName(agentId))
  }
}

// ------------------------------------------------------------------ the ops

const isText = (v: unknown): v is string => typeof v === 'string' && v !== ''
const ms = (v: unknown, or: number) => (typeof v === 'number' && Number.isFinite(v) && v >= 0 ? v : or)

/** How often each move was told to let the session go. */
const releases = new Map<unknown, number>()

/** The bridge's `move-…` commands (X3). */
export async function moveAnswer($: EngineInterface, command: Command): Promise<Answer> {
  if (command.op === 'move-release') {
    releases.set(command.move, (releases.get(command.move) ?? 0) + 1)
  }
  const released = releases.get(command.move)
  await known($)
  // Main's turn is over by its own record (sminos_move_rest._asked). It counts for this one look, where nothing is known here.
  const isMainOver = command.mainOver === true
  switch (command.op) {
    case 'move-rest': {
      if (!isText(command.move) || !isText(command.to)) {
        return { ok: false, error: 'move-rest needs the move, and where the session goes' }
      }
      const why = shutReason()
      if (why !== undefined || gating.gate === undefined) {
        return { ok: false, code: 'moving', error: why ?? GATE_UNREAD }
      }
      if (moving.rest !== undefined && moving.rest.op !== command.move) {
        return { ok: false, code: 'moving', error: `the session is held for another move (${moving.rest.op})` }
      }
      const isNew = moving.rest === undefined
      const stallMs = await stallOf($)
      const now = await $.clock.now()
      if (releases.get(command.move) !== released) {
        // A renewal its mover gave up waiting for, on a busy machine: nobody would let go what it held.
        return { ok: false, code: 'not-held', error: 'the session was let go meanwhile' }
      }
      const rest = hold($, now, {
        op: command.move,
        to: command.to,
        leaseMs: Math.min(LEASE_MAX_MS, ms(command.leaseMs, 60_000)),
        limitMs: ms(command.limitMs, 600_000),
        stallMs,
      })
      if (isNew) {
        await keepRest($)
      }
      return { ok: true, result: await restNow($, now) }
    }
    case 'move-state': {
      const rest = moving.rest
      if (rest === undefined || rest.op !== command.move) {
        return { ok: false, code: 'not-held', error: 'the session is not held for this move' }
      }
      const now = await $.clock.now()
      if (command.leaseMs !== undefined) {
        rest.leaseMs = Math.min(LEASE_MAX_MS, ms(command.leaseMs, rest.leaseMs))
      }
      rest.until = now + rest.leaseMs
      if (command.unwritten === true) {
        // The engine writes main's last rows as it draws the conversation's next one, and a held session draws none (2.1.358):
        // a line of the log is one.
        $.ui.log(`sminos: this session is being moved to ${rest.to}, and is held until then.`)
      }
      if (command.sealMs === undefined) {
        return { ok: true, result: await restNow($, now, isMainOver) }
      }
      // Before the look: one that fires in between is caught.
      const scheduled = await schedules($)
      // Sealed before it is looked at, so that no request goes between the look and its answer.
      rest.sealedUntil = (await $.clock.now()) + Math.min(LEASE_MAX_MS, ms(command.sealMs, 0))
      const answer = await restNow($, now, isMainOver)
      if (!answer.isAtRest) {
        rest.sealedUntil = 0
        wakeAll()
        return { ok: true, result: answer }
      }
      await keepRest($)
      return { ok: true, result: { ...answer, sealedUntil: rest.sealedUntil, scheduled } }
    }
    case 'move-release': {
      if (moving.rest === undefined || (command.move !== undefined && moving.rest.op !== command.move)) {
        return { ok: true, result: { released: false } }
      }
      letGo($)
      return { ok: true, result: { released: true } }
    }
    case 'move-open':
      void lookAtGate($).catch((error: unknown) => $.ui.log(`move: the agents were not started again: ${errorText(error)}`, { to: 'debug' }))
      return { ok: true, result: { gate: gateView() } }
    case 'move-who': {
      const [session, info, model, cwd, mode] = await Promise.all([
        $.session.id(),
        $.session.info(),
        $.session.model(),
        $.session.cwd(),
        // The engine's own word: the bridge knows a mode only once a switch or a prompt reported it, and a gated session has had neither.
        $.state.get({ plugin: 'engine', key: 'mode' }).then(
          (read) => (typeof read.value === 'string' ? read.value : undefined),
          () => undefined,
        ),
      ])
      return {
        ok: true,
        result: {
          session,
          transcript: info.transcriptPath,
          // What the desk chose for the requests from now on comes before what the session was started with.
          model: state.override?.model ?? model,
          cwd,
          launch: state.launch ?? null,
          permissionMode: mode ?? state.permissionMode?.mode ?? null,
          override: state.override ?? null,
          effort: state.override?.effort ?? moving.effort ?? null,
          gate: gateView(),
          held: [...moving.loops.values()].filter((l) => l.phase === 'held').map((l) => l.id),
          loops: viewLoops(await $.agent.list(), state.isTurnUnknown === false || isMainOver),
        },
      }
    }
    default:
      return { ok: false, error: `unknown op: ${command.op}` }
  }
}

function gateView() {
  const gate = gateNow()
  return gate === undefined
    ? { kind: 'unread' }
    : gate.kind === 'gated'
      ? { kind: gate.kind, phase: gate.phase, op: gate.plan?.op ?? null, isHolding: gate.phase !== 'live', ...(gate.why !== undefined && { why: gate.why }) }
      : { kind: gate.kind }
}

async function stallOf($: EngineInterface): Promise<number> {
  const stall = Number(await $.env.get('CLAUDE_ASYNC_AGENT_STALL_TIMEOUT_MS'))
  return Number.isFinite(stall) && stall > 0 ? stall : STALL_MS
}

async function keepRest($: EngineInterface) {
  const rest = moving.rest
  if (rest !== undefined) {
    const kept: MoveKept = { op: rest.op, to: rest.to, leaseMs: rest.leaseMs, limitAt: rest.limitAt, sealedUntil: rest.sealedUntil }
    await $.state.set(KEPT, kept).catch((error: unknown) => $.ui.log(`move: the hold is not kept for a reload: ${errorText(error)}`, { to: 'debug' }))
  }
}

/** Where the session stands on its way to rest. */
async function restNow($: EngineInterface, now: number, isMainOver = false): Promise<Record<string, unknown> & { isAtRest: boolean }> {
  const rest = moving.rest
  const isUnknown = (await state.isTurnStillUnknown?.()) ?? state.isTurnUnknown
  const loops = viewLoops(await $.agent.list(), !isUnknown || isMainOver)
  const isAtRest = rest !== undefined && loops.every((l) => l.isAtRest)
  const held = firstHeld()
  return {
    op: rest?.op ?? null,
    now,
    since: rest?.since ?? null,
    limitAt: rest === undefined ? null : limitOf(rest),
    isAtRest,
    waitsFor: loops.filter((l) => !l.isAtRest).map((l) => ({ id: l.id, state: l.state, ...(l.description !== undefined && { description: l.description }), calls: l.calls })),
    // A subagent held longer than this is ended by the engine as stalled.
    stallAt: held === undefined || rest === undefined ? null : held + rest.stallMs,
    loops,
    // Whose each task is, where this module saw it start: a transcript may not name it yet, or another's may first.
    owners: ownersNow(),
    unread: loops.flatMap((l) => l.unread.map((u) => ({ loop: l.id, ...u }))),
    caught: rest?.caught ?? [],
  }
}

