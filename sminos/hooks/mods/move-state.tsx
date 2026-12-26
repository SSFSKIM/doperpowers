import type { EngineInterface } from 'claude-code'

/**
 * What the session's move to another machine rests on (docs/doperpowers/specs/2026-12-26-session-move-design.md, D3 and
 * D9), for its two halves, move-rest.tsx (the session comes to rest before it is stopped) and move-gate.tsx (it is
 * started again, held, and its agents go on): one table of the session's loops, kept from the hooks move.tsx registers
 * in every session, so that a session asked to rest knows what each loop is doing. Takes no `$` but for `homeOf`.
 *
 * A loop older than the module is known once it reaches a hook: until then the engine's list says whether it runs, and
 * one that runs is not at rest.
 */

export const MAIN = 'main'

/** A tool call between its `tool.call` and its result. `begun`: the engine ran it (`tool.run`), so ending it leaves something half done. */
export type MoveCall = {
  id: string
  tool: string
  what: string
  begun: boolean
  /** When it began, the engine's clock's ms. */
  since?: number
  /** Answers the call in place of what runs beneath, once. */
  cut: (deny: string) => void
  wasCut?: 'not-run' | 'ended'
}

/**
 * Something the engine was given for a loop and no row of that loop shows yet: a child's report, a message to an agent, the
 * end of a command. `mark` is what its row will hold. A held request was made up before it came, so the loop needs one more.
 */
export type Owed = { kind: 'report' | 'message' | 'notice' | 'prompt'; mark: string; text: string; from?: string; steps: number }

export type Loop = {
  id: string
  /** `turn`: in a turn, between its steps; `request`: a model request is out; `held`: its next request waits here. */
  phase: 'idle' | 'turn' | 'request' | 'held'
  turnId?: string
  calls: Set<MoveCall>
  compacting: number
  /** The last row of its conversation this module saw kept, which must be on disk before the process is stopped. */
  lastRow?: string
  heldAt?: number
  wake?: () => void
  owed: Owed[]
  parent?: string
  type?: string
  description?: string
  /** A workflow's run, whose agents the engine lists nowhere. */
  workflow?: string
  /** The rows of model responses kept since the agents were let go after a move (move-gate.tsx). */
  responses: number
}

/** A session coming to rest, or at rest, for the move `op`. Times are the engine's clock's, in ms. */
export type Rest = {
  op: string
  to: string
  /** The lease: a hold nobody renews past this lets go. */
  until: number
  leaseMs: number
  /** When a call that has begun is ended. */
  limitAt: number
  /** Until when the hold stands whatever the lease says: a stop is under way (D3). */
  sealedUntil: number
  since: number
  caught: Caught[]
}

/** What reached the engine for the session while it was being moved: kept, and given once it goes on. */
export type Caught = { to: string; text: string; origin: string; at: number }

export type MoveState = {
  loops: Map<string, Loop>
  rest?: Rest
  timer?: { cancel: () => void }
  /** The effort of main's last model request, null for one that named none (or gave a number, which no flag takes); undefined before the first. */
  effort?: string | null
  /** The keys of the notices queued already, so that the engine's record of one leaving the queue is no second. */
  noticed: Set<string>
}

const fresh = (): MoveState => ({ loops: new Map(), noticed: new Set() })

export let moving: MoveState = fresh()

/** Forgets everything (tests, which share this module). */
export function resetMoving() {
  moving.timer?.cancel()
  moving = fresh()
}

export const loopName = (agentId: string | undefined | null) => agentId ?? MAIN

export function loopOf(agentId: string | undefined | null): Loop {
  const id = loopName(agentId)
  let loop = moving.loops.get(id)
  if (loop === undefined) {
    loop = { id, phase: 'idle', calls: new Set(), compacting: 0, owed: [], responses: 0 }
    moving.loops.set(id, loop)
  }
  return loop
}

/** Lets a loop look again at whether its request may go. */
export function wakeLoop(loop: Loop) {
  const wake = loop.wake
  loop.wake = undefined
  wake?.()
}

export function wakeAll() {
  for (const loop of moving.loops.values()) {
    wakeLoop(loop)
  }
}

export const errorText = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** The sminos home as the CLI's root() resolves it: SMINOS_HOME, else DAEMON_HOME, else ~/.claude/sminos. */
export async function homeOf($: EngineInterface): Promise<string> {
  const own = (await $.env.get('SMINOS_HOME')) || (await $.env.get('DAEMON_HOME'))
  return own || `${(await $.env.get('HOME')) ?? ''}/.claude/sminos`
}

/** Where what is caught while the session is held is kept beside the module's memory. */
export const caughtFile = (home: string, op: string) => `${home}/moves/${op}/rest/caught.json`

/**
 * Waits, for 20 seconds at most, until something may have changed for the loop. A hook's own time stands still only while
 * one of its `$` calls is in flight (HookBudget), a clock wait excepted, and a hook out of time is skipped, which would let
 * the request go: so the wait is on a process that sleeps, which needs nothing else to be alive (not the bridge's child,
 * which may be starting again), and the loop is woken beside it.
 */
export async function waitForWord($: EngineInterface, loop: Loop, signal: AbortSignal | undefined): Promise<void> {
  const woken = new Promise<void>((resolve) => {
    loop.wake = resolve
    signal?.addEventListener('abort', () => resolve(), { once: true })
  })
  const slept = $.process.run(['/bin/sleep', '20'], { cwd: '/', timeoutMs: 60_000 }).then(
    () => undefined,
    () => $.clock.sleep(500),
  )
  await Promise.race([woken, slept])
  loop.wake = undefined
}

/** The text blocks of a row or a result, joined. */
export function textOf(content: unknown): string {
  if (typeof content === 'string') {
    return content
  }
  return Array.isArray(content)
    ? content.flatMap((b: { type?: unknown; text?: unknown }) => (b?.type === 'text' && typeof b.text === 'string' ? [b.text] : [])).join('\n')
    : ''
}
