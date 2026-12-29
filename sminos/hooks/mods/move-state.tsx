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

/**
 * A tool call between its `tool.call` and its result. `begun`: it may have done something, so ending it leaves that half
 * done. The engine's own tools begin at `tool.run`; one a plugin registered (`mcp__…`) may be answered by a hook that never
 * gets there, and counts as begun from the start. What is put to a person or the classifier has not begun (`tool.check`).
 */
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
 * end of a command. `mark` is what its row will hold: the engine takes it out of its queue well before that row, so only the row
 * says that the loop has it.
 */
export type Owed = { kind: 'report' | 'message' | 'notice' | 'event' | 'prompt'; mark: string; text: string; from?: string }

export type Loop = {
  id: string
  /** `turn`: in a turn, between its steps; `request`: a model request is out; `held`: its next request waits here. */
  phase: 'idle' | 'turn' | 'request' | 'held'
  turnId?: string
  calls: Set<MoveCall>
  /** The calls of its last response whose results no row holds yet, by id. */
  open: Set<string>
  /** In a turn, with nothing out: what its next request answers is all in rows, and the engine makes that request up (viewLoops). */
  isReady: boolean
  /** Its turn ends with the results of this response: it handed its report over. */
  isEnding: boolean
  /** An agent whose turn is over: `due` until the engine takes its report up, `sent` until that is with whoever it is for. */
  report?: 'due' | 'sent'
  compacting: number
  /** The last row of its conversation this module saw kept, which must be on disk before the process is stopped. */
  lastRow?: string
  heldAt?: number
  wake?: () => void
  owed: Owed[]
  /** The scripts of its calls that are not over, by their cells' ids (move-rest.tsx, `scriptStands`). */
  scripts: Set<string>
  /** The requests it made in this hold for the rest of those. */
  asked: number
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
  /** When a call that has begun is ended, as the mover asked; earlier where a held subagent would be ended as stalled (limitOf). */
  limitAt: number
  /** How long the engine lets a subagent stand still. */
  stallMs: number
  /** Until when the hold stands whatever the lease says, and no request goes, not even one that reads: a stop is under way (D3). 0: not sealed. */
  sealedUntil: number
  since: number
  caught: Caught[]
  /** The file of what was caught before a reload of the module could not be read: it is not written over. */
  isUnfiled?: boolean
}

/** A prompt the session has scheduled: `at`, its next run (epoch ms), the engine's offset of the job included. */
export type Scheduled = { id: string; prompt: string; isRecurring: boolean; at: number }

/** The session's own schedules, as the engine lists them. A durable one is the project's file's, whose missed runs the engine tells of itself. */
export async function schedules($: EngineInterface): Promise<Scheduled[]> {
  type Job = { id: string; prompt: string; recurring?: boolean; durable?: boolean; nextFireAt?: number }
  const r = await Promise.race([$.tool.call({ tool: 'CronList' }), $.clock.sleep(LIST_WAIT_MS)]).catch(() => undefined)
  const jobs = (r as { result?: { jobs?: Job[] } } | undefined)?.result?.jobs
  return (Array.isArray(jobs) ? jobs : []).flatMap((j) => (j.durable === true || typeof j.nextFireAt !== 'number' ? [] : [{ id: j.id, prompt: j.prompt, isRecurring: j.recurring === true, at: j.nextFireAt }]))
}
const LIST_WAIT_MS = 3_000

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
  /** What was caught in a hold that was let go, and is not given yet. */
  due: Caught[]
  /** The giving of those, over once it settles. */
  giving?: Promise<void>
}

const fresh = (): MoveState => ({ loops: new Map(), noticed: new Set(), due: [] })

export let moving: MoveState = fresh()

/**
 * The process goes on with another session (a /clear, a /resume in it): what was known of the last one's conversation is
 * not this one's. A subagent still in a turn keeps its place, so that no session comes to rest over it.
 */
export function anotherSession() {
  const old = moving
  old.timer?.cancel()
  moving = fresh()
  for (const loop of old.loops.values()) {
    if (loop.id !== MAIN && loop.phase !== 'idle') {
      moving.loops.set(loop.id, loop)
    }
  }
  for (const loop of old.loops.values()) {
    wakeLoop(loop)
  }
}

/** Forgets everything (tests, which share this module). */
export function resetMoving() {
  moving.timer?.cancel()
  moving = fresh()
}

/**
 * The loop whose call started a background task, by the task's id: noted from the call's result, and for the stand-ins of a
 * move as they are made. One started before the module loaded is not here; the mover's look at the transcript finds what is
 * unread of those (sminos_move_rest.py).
 */
export const owners = new Map<string, string>()
const OWNERS = { plugin: 'sminos', key: 'moveOwners' } as const
const OWNERS_MAX = 300

/**
 * Whose a task is, noted, and kept for a module loaded after this one: of a command that a script of Astra's code tool started no
 * Bash call stands in the transcript, so nothing else would tell whose end the engine queues.
 */
export function owns($: EngineInterface, id: string, loop: string) {
  owners.delete(id)
  owners.set(id, loop)
  void $.state.set(OWNERS, ownersNow()).catch(() => undefined)
}

/** Whose each of the latest tasks is. */
export const ownersNow = (): Record<string, string> => Object.fromEntries([...owners].slice(-OWNERS_MAX))

/** What a module before this one had noted. */
export async function ownersKept($: EngineInterface) {
  const kept = await $.state.get(OWNERS).then((r) => r.value, () => null)
  for (const [id, loop] of Object.entries(kept ?? {})) {
    if (!owners.has(id)) {
      owners.set(id, loop)
    }
  }
}

export const loopName = (agentId: string | undefined | null) => agentId ?? MAIN

export function loopOf(agentId: string | undefined | null): Loop {
  const id = loopName(agentId)
  let loop = moving.loops.get(id)
  if (loop === undefined) {
    loop = { id, phase: 'idle', calls: new Set(), open: new Set(), isReady: false, isEnding: false, compacting: 0, owed: [], scripts: new Set(), asked: 0, responses: 0 }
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

let written = 0
/** A file written whole or not at all: another process reads it at any moment. */
export async function writeWhole($: EngineInterface, path: string, text: string) {
  const tmp = `${path}.${++written}.tmp`
  await $.fs.write(tmp, text)
  await $.fs.rename(tmp, path)
}

const writing = new Map<string, Promise<void>>()
/** A list kept in a file: one writer of a file at a time, each writing what the list holds as its turn comes, so that no older one lands last. */
export function writeList($: EngineInterface, path: string, list: readonly unknown[]): Promise<void> {
  const mine = (writing.get(path) ?? Promise.resolve()).catch(() => undefined).then(() => writeWhole($, path, JSON.stringify(list)))
  writing.set(path, mine)
  return mine.finally(() => {
    if (writing.get(path) === mine) {
      writing.delete(path)
    }
  })
}

/** A list writeList kept; empty where there is none. One that is there and cannot be read throws: it is not to be written over. */
export async function readList<T>($: EngineInterface, path: string): Promise<T[]> {
  const kept = (await $.fs.exists(path)) ? (JSON.parse(await $.fs.read(path)) as unknown) : []
  return Array.isArray(kept) ? (kept as T[]) : []
}

/** Where what is caught while the session is held is kept beside the module's memory. */
export const caughtFile = (home: string, op: string) => `${home}/moves/${op}/rest/caught.json`

/**
 * Waits, for 20 seconds at most, until something may have changed for the loop. A hook's own time stands still only while
 * one of its `$` calls is in flight (HookBudget), a clock wait excepted, and a hook out of time is skipped, which would let
 * the request go: so the wait is on a process that sleeps, which needs nothing else to be alive (not the bridge's child,
 * which may be starting again), and the loop is woken beside it. False where no process can be started: the caller has
 * only the hook's own time left (10 s), and must decide rather than wait on.
 */
export async function waitForWord($: EngineInterface, loop: Loop, signal: AbortSignal | undefined, seconds = 20): Promise<boolean> {
  const woken = new Promise<void>((resolve) => {
    loop.wake = resolve
    signal?.addEventListener('abort', () => resolve(), { once: true })
  })
  const slept = $.process.run(['/bin/sleep', String(seconds)], { cwd: '/', timeoutMs: 60_000 }).then(
    () => true,
    () => false,
  )
  const isSo = await Promise.race([woken.then(() => true), slept])
  loop.wake = undefined
  return isSo
}

/** How often words that were not taken in are given again, two seconds after the first time, then each time twice as long after, 30 at most. */
export const GIVE_TRIES = 8

/** The origin of a prompt the engine's scheduler runs. */
export const SCHEDULED = 'scheduled-trigger'

/** What was kept for the session while it could not take it in. */
export type Kept = { text: string; origin: string }

/**
 * What was kept, as it is given: the engine shows it as the plugin's words, so whose they are is said before them. An auto-mode
 * session was denied the command of its own schedule where that was not. Others' messages say themselves who sent them.
 */
export function wordsOf({ text, origin }: Kept): string {
  const from =
    origin === SCHEDULED
      ? "a prompt this session had scheduled, whose time came while the session was being moved. It runs now"
      : origin === 'composer' || origin === 'bridge'
        ? 'your human partner sent this to the session while it was being moved'
        : undefined
  return from === undefined ? text : `sminos: ${from}:\n\n${text}`
}

/** Words given to a loop as a prompt, or a message, until it takes them in, while `isStill` holds: whether it did. */
export async function given($: EngineInterface, to: string, text: string, isStill: () => boolean): Promise<boolean> {
  for (let tries = 0; ; tries++) {
    if (!isStill()) {
      return false
    }
    const why = await (to === MAIN
      ? $.prompt.submit({ text, wait: false }).then((r) => r.drop)
      : $.session.send({ to: { agentId: to }, text }).then((r) => (r.isDelivered ? undefined : r.reason))
    ).catch((error: unknown) => errorText(error))
    if (why === undefined) {
      return true
    }
    if (tries === GIVE_TRIES) {
      $.ui.log(`sminos: what came for this session during its move was not taken in (${why}): ${text}`)
      return false
    }
    await $.clock.sleep(Math.min(30_000, 2_000 * 2 ** tries))
  }
}

/** The text blocks of a row, joined; `isDeep`, those inside its tool results too. */
export function textOf(content: unknown, isDeep = false): string {
  if (typeof content === 'string') {
    return content
  }
  return Array.isArray(content)
    ? content
        .flatMap((b: { type?: unknown; text?: unknown; content?: unknown }) => (b?.type === 'text' && typeof b.text === 'string' ? [b.text] : isDeep && b?.type === 'tool_result' ? [textOf(b.content)] : []))
        .join('\n')
    : ''
}
