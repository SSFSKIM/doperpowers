import type { EngineInterface, On } from 'claude-code'

import type { MineKept } from '../../types/sminos'
import { NUDGE, everyOf, freshKept, keptOf, runsTaskMine, segmentOpen, statusOf, wantsNudge } from './mine-model'
import type { MineStatus } from './mine-model'
import { runCli } from './run'

/**
 * The thread checklist's nudge (docs/doperpowers/specs/2026-12-21-thread-checklist-design.md,
 * D4): one line appended to a tool result's context, naming `task mine`, for a
 * long-horizon thread only. A convenience: every failure leaves it silent, and
 * it never blocks or changes a call.
 *
 * **What it counts.** The main loop's own tool calls (engine origin, no
 * `agentId`), keyed by the session id the main loop runs: another id (a
 * `/clear`, an in-session `/resume`) starts from zero, no compaction credited.
 * A Bash call that runs `task mine` (mine-model's `runsTaskMine`) sets the
 * count to zero. A compaction of the main conversation (`classic.SessionStart`,
 * source `compact`, no `agent_id`: it fires once the compaction stands, where
 * `session.compact` also fires for a `precompute` and a skipped one) credits
 * the conversation, starts a segment and sets the count to zero. A session
 * marked `SMNS_INTERNAL` is never counted.
 *
 * **At N calls** (40, or `SMINOS_MINE_NUDGE_EVERY`): where `<sminos home>/checklists`
 * does not exist and the segment's empty-list nudge is not available, nothing
 * on the machine has items and nothing is read: the count starts over, no
 * process started. Else `sminos mine status --session <id> --json` is read
 * (bounded, READ_TIMEOUT_MS), started beside the call so it does not wait the
 * whole read. The nudge rides the result when the thread is settled, a `task`
 * CLI with `mine` is there, and it has open items or the segment's nudge is
 * unspent (case 2, once per segment).
 *
 * **One read at a time.** The engine runs a batch's calls concurrently, so the
 * call that starts the read holds a claim (module memory, not kept): another
 * main call past N meanwhile counts and starts none. A `task mine` reset, a
 * compaction or another session id drops the claim, and an answer whose claim
 * was dropped is discarded: it neither nudges nor touches the count.
 *
 * **Spent only when seen.** A deny or a call the interrupt cut (`next.signal.aborted`,
 * checked again once the read answers, since it may take seconds after a quick
 * call) releases the claim and leaves the count at N, so the next main call
 * reads again and carries it (ask.tsx's delivery rule). On a result the model sees, any other outcome —
 * nothing to nudge, a failed or timed-out read, another shape — starts the count
 * over, so the read comes at most once per N calls; a failure never spends the
 * segment's nudge.
 *
 * The small state is kept in `$.state` (`mine`, types/sminos.d.ts), so a reload
 * of the module goes on counting; a cold restart forgets it.
 */

/** The status read's bound: well inside the engine's 10 s hook budget. */
export const READ_TIMEOUT_MS = 5_000

const KEPT = { plugin: 'sminos', key: 'mine' } as const

type Mine = {
  /** Taken up from `$.state` once per module instance (a reload's included). */
  loading?: Promise<void>
  kept?: MineKept
  internal?: boolean
  every?: number
  home?: string
  /** The threshold read in flight, by identity; dropped (undefined) by whatever invalidates its answer. */
  claim?: object
}

let mine: Mine = {}

/** Forgets the module's own variables (tests; a reload does the same). */
export function resetMine() {
  mine = {}
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** The sminos home as the command resolves it (tasks.tsx's `sminosHome`). */
async function sminosHome($: EngineInterface): Promise<string> {
  const own = (await $.env.get('SMINOS_HOME')) || (await $.env.get('DAEMON_HOME'))
  return own || `${(await $.env.get('HOME')) ?? ''}/.claude/sminos`
}

/** The module's start, once: the marker, N, the home, and what a module before this one kept. */
async function load($: EngineInterface) {
  mine.loading ??= (async () => {
    mine.internal = (await $.env.get('SMNS_INTERNAL')) !== undefined
    mine.every = everyOf(await $.env.get('SMINOS_MINE_NUDGE_EVERY'))
    mine.home = await sminosHome($)
    try {
      mine.kept ??= keptOf((await $.state.get(KEPT)).value)
    } catch {
      // Nothing kept to take up: count from zero.
    }
  })()
  await mine.loading
}

/** The state for the conversation the main loop runs now: started over when its id is not the kept one. */
async function current($: EngineInterface): Promise<MineKept> {
  const session = await $.session.id()
  if (mine.kept === undefined || mine.kept.session !== session) {
    mine.kept = freshKept(session)
    mine.claim = undefined
  }
  return mine.kept
}

function save($: EngineInterface) {
  const kept = mine.kept
  if (kept === undefined) return
  void $.state.set(KEPT, { ...kept }).catch((error: unknown) => $.ui.log(`mine: the count is not kept for a reload: ${message(error)}`, { to: 'debug' }))
}

/** One status read: undefined for any failure (never "no items"). */
async function readStatus($: EngineInterface, session: string): Promise<MineStatus | undefined> {
  try {
    const out = await runCli($, [`${$.plugin.root}/skills/sminos/scripts/sminos`, 'mine', 'status', '--session', session, '--json'], { timeoutMs: READ_TIMEOUT_MS })
    return out.exitCode === 0 ? statusOf(out.stdout.trim()) : undefined
  } catch {
    return undefined
  }
}

type Claimed = { read: Promise<MineStatus | undefined>; claim: object; kept: MineKept }

/** Before the call: count it, and at N claim and start the read (none when nothing is to be read or a read is claimed; boxed, so awaiting this does not wait for it). */
async function before($: EngineInterface, e: { tool?: unknown; command?: unknown }): Promise<Claimed | undefined> {
  await load($)
  if (mine.internal) return undefined
  const kept = await current($)
  if (e.tool === 'Bash' && typeof e.command === 'string' && runsTaskMine(e.command)) {
    kept.count = 0
    mine.claim = undefined
    save($)
    return undefined
  }
  kept.count += 1
  if (kept.count < (mine.every ?? 40) || mine.claim !== undefined) {
    save($)
    return undefined
  }
  // Claimed before the check below awaits, so a concurrent call sees it.
  const claim = {}
  mine.claim = claim
  if (!segmentOpen(kept) && !(await $.fs.exists(`${mine.home}/checklists`).catch(() => true))) {
    if (mine.claim === claim) {
      mine.claim = undefined
      kept.count = 0
      save($)
    }
    return undefined
  }
  if (mine.claim !== claim) return undefined
  save($)
  return { read: readStatus($, kept.session), claim, kept }
}

/** The nudge (above): counts every main-loop call, carries the line on a result the model sees. */
export function registerMine(on: On) {
  // A matcher every call meets: the module's one unmatched tool.call is the ask's.
  on('tool.call', { tool: /^/ }, async ($, e, next) => {
    if (next.origin.plugin !== 'engine' || e.agentId !== undefined) return next(e)
    let claimed: Claimed | undefined
    try {
      claimed = await before($, e as { tool?: unknown; command?: unknown })
    } catch (error) {
      $.ui.log(`mine: the call was not counted: ${message(error)}`, { to: 'debug' })
    }
    let result: Awaited<ReturnType<typeof next>>
    try {
      result = await next(e)
    } catch (error) {
      // A dispatch that throws leaves no claim behind: the next main call reads again.
      if (claimed !== undefined && mine.claim === claimed.claim) mine.claim = undefined
      throw error
    }
    if (claimed === undefined) return result
    const { claim, kept } = claimed
    // Not seen: the claim goes, the count stays at N for the next main call.
    if (result.deny !== undefined || next.signal.aborted) {
      if (mine.claim === claim) mine.claim = undefined
      return result
    }
    const status = await claimed.read
    if (mine.claim !== claim) return result
    mine.claim = undefined
    // The read may answer seconds after a quick call: an interrupt meanwhile is not seen either.
    if (next.signal.aborted) return result
    if (status !== undefined && wantsNudge(status, kept)) {
      kept.count = 0
      if (status.open === 0) kept.nudged = true
      save($)
      return { ...result, context: [...(result.context ?? []), NUDGE] }
    }
    kept.count = 0
    save($)
    return result
  })

  // The main conversation's compaction credits it: a new segment, the count from zero.
  on('classic.SessionStart', { source: 'compact' }, async ($, e, next) => {
    if (e.agent_id === undefined) {
      try {
        await load($)
        if (!mine.internal) {
          const kept = await current($)
          kept.compacted = true
          kept.nudged = false
          kept.count = 0
          mine.claim = undefined
          save($)
        }
      } catch (error) {
        $.ui.log(`mine: the compaction was not credited: ${message(error)}`, { to: 'debug' })
      }
    }
    return next(e)
  })
}
