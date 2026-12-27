import type { EngineInterface } from 'claude-code'

import { MAIN, anotherSession, errorText, given, homeOf, loopOf, moving, owners, readList, schedules, wakeAll, wakeLoop, writeList, writeWhole } from './move-state'
import type { Loop, Scheduled } from './move-state'
import { NOT_REPORTED, NO_REPORT, owe } from './move-rest'
import { runCli } from './run'

/**
 * A session started again by a move, at its new machine or at the old one after a move that was undone: it comes up
 * gated, and once the gate opens its agents go on (the session-move spec, D9). And the guard: a session started on a
 * machine whose marker says it lives elsewhere does nothing (D8).
 *
 * The mover writes `$SMINOS_HOME/gate/<session>/` before it starts the process (sminos_move_gate.py): `gate.json`, the
 * plan below, and `closed`, a file whose being there is the gate. While it is there no model request goes, no tool runs,
 * nothing is delivered and no agent is started; the mover opens the gate by removing it, and says so over the bridge,
 * which only makes the module look at once. A marker or a gate that is there and cannot be read holds, as a closed gate
 * does; where not even that can be told, a session is after READ_TRIES tries one that never moved, which nearly every one is.
 *
 * Opened, the tree comes first (`revive`): the engine restarts only main's direct children, and only some, and a message
 * to a nested agent makes its report go to main. So its own restarts are refused, and every agent that was at work is
 * started here, siblings side by side, each by a message from its own parent, which must be alive then: its report goes to that
 * parent. Alive is in a turn, and no more: with a person's plugins on a busy machine it is a minute and longer until a turn
 * comes to its first request, and one agent's way there holds up no other. All are held at that request. Each command still
 * running on the other machine gets a stand-in, a background Bash of the agent that owns it (sminos_move_follow.py). Main goes on
 * as soon as every agent's turn has begun and its own stand-ins run. Then each agent that had only been waiting has its
 * turn ended without a request, which leaves it waiting on its child or its stand-in as before, and each that was working is
 * let go once those above it wait so. After the last of them `live` is written, and messages may flow. What became of each is
 * told by its own responses, in `revival.json`, which the mover reads.
 *
 * A parent whose type has no SendMessage cannot be the sender (the engine: "that agent has no tool named"): its child goes
 * on under main, its report is taken on the way (`agent.report`) and reaches the parent through a stand-in that waits
 * for it.
 */

export type PlanAgent = {
  id: string
  parent: string | null
  depth: number
  /** `work`: it was in the middle of a turn. `wait`: its turn was over, and it waits for a child or a command. */
  role: 'work' | 'wait'
  /** What it reads first here. */
  text: string
  description?: string
  /** The command of the stand-in its parent waits on where the parent cannot be told of it by the engine. */
  reportWait: string
}
export type PlanCommand = { task: string; loop: string; description: string; run: string }
export type Plan = {
  v: 1
  op: string
  session: string
  main: { go: boolean; text: string }
  agents: PlanAgent[]
  commands: PlanCommand[]
  /** The agents that were finished before the move: told of it once, when somebody starts one again. */
  finished: { ids: string[]; text: string }
  /** What was meant for the session and reached the engine at the old place while it was held: given once main goes on. */
  caught: { text: string; origin: string }[]
  /** The prompts the session had scheduled as it was stopped, each with its next run. */
  scheduled?: Scheduled[]
}

/** `isSpoken`: somebody wrote to it while it was started again, which it has to answer; `said`: of that, what no row of it holds yet. */
export type AgentFate = { state: 'starting' | 'held' | 'parked' | 'released' | 'on' | 'waiting' | 'missing'; tries: number; why?: string; detour?: string; hasReported?: boolean; isNamed?: boolean; isSpoken?: boolean; said?: string[] }
export type Revival = {
  op: string
  /** The tree is live: every agent is started under its parent, the stand-ins run. Messages may flow. */
  tree: boolean
  /** Every agent has shown that it goes on, or is named missing, and main has its word to go on, or `failed` to take it in. */
  done: boolean
  agents: Record<string, AgentFate>
  /** Each command's stand-in: the engine's id for it, or why there is none. */
  commands: Record<string, { loop: string; id?: string; why?: string }>
  /** `prompting`: its word to go on is submitted, and no turn of it has begun yet. `failed`: it was not taken in; it is given again for some minutes yet. */
  main: 'held' | 'prompting' | 'prompted' | 'noted' | 'failed'
  told: string[]
  /** The turn of its word to go on is over: a process that ends later cut nothing of it. */
  isMainOver?: boolean
  /** The engine process whose word this is: what one before it wrote says nothing of what runs now (sminos_move_gate.revival). */
  pid?: number
  /** The agents and commands whose report, or end, the one that waited for it has read: the next process gives it none of these again. */
  read?: string[]
  /** The scheduled prompts whose time passed up to this moment, while no process of the session ran, are among what was caught. */
  dueThrough?: number
  /** Those the engine ran itself since. */
  ran?: string[]
  /** How many of what was caught, the plan's first, then the gate's, are given. */
  caughtGiven?: number
}

type Gate =
  | { kind: 'none'; session: string }
  | { kind: 'away'; session: string; words: string }
  | { kind: 'gated'; session: string; dir: string; phase: 'closed' | 'reviving' | 'live'; plan?: Plan; revival: Revival; why?: string }

type GateState = {
  gate?: Gate
  /** The session whose gate is read, or was. */
  session?: string
  reading?: Promise<void>
  /** The agents this revival starts, once it is known which. */
  due?: Set<string>
  /** The loops let go on while the rest of the tree is still brought back, main among them. */
  on: Set<string>
  /** The agents somebody wrote to since they were started: that message is theirs to answer, so none is parked. */
  spoken: Set<string>
  /** How many messages to an agent are on their way now: whether they arrive decides whether it may be parked. */
  sending: Map<string, number>
  /** Main has its word of the move, or did not take it in three times: what others say comes after it. */
  isMainTold: boolean
  /** That word, as it is submitted. */
  word?: string
  /** The agents parked now: their requests are answered by the module, with no model. */
  parked: Set<string>
  /** Those parked in this revival: what is said as their turn ends for it is nobody's to read. */
  wereParked: Set<string>
  /** The agents this process started again. */
  revived: Set<string>
  /** The Bash commands this module runs as an agent: allowed without a dialog, being its own. */
  own: Set<string>
  /** The stand-ins, by the engine's id: which command, or which agent's report. */
  standIns: Map<string, { task: string }>
  /** Agents whose report goes to a parent the engine cannot name: by id, the parent. */
  detours: Map<string, string>
  /** The reports being sent on to a parent as messages, by their text: owed to it already (takeReport). */
  rerouted: Set<string>
  isReviving: boolean
  /** What reached the engine while the gate was closed, by this process or one before it: `caught.json` beside the gate. */
  caught?: { text: string; origin: string }[]
  isGiving: boolean
  /** The engine's own pid, once it is known. */
  pid?: number
  failures: number
}
const fresh = (): GateState => ({ on: new Set(), spoken: new Set(), sending: new Map(), isMainTold: false, parked: new Set(), wereParked: new Set(), revived: new Set(), own: new Set(), standIns: new Map(), detours: new Map(), rerouted: new Set(), isReviving: false, isGiving: false, failures: 0 })
export let gating: GateState = fresh()
export function resetGate() {
  gating = fresh()
}

/** What stands in an agent's transcript for the turn that was ended for it. */
export const PARKED = 'Still waiting, as before the move.'
export const GATED = 'the session is being moved here and is held until the move is decided'
/** How long an agent sent the word to go on may take to begin a turn, and one in a turn to come to its first request: only what is dead takes that. */
export const START_WAIT_MS = 180_000
export const PARK_WAIT_MS = 900_000
/** How long main waits for its agents to have begun. */
export const MAIN_WAIT_MS = 30_000
const LOOKED_MS = 3_000
const NOTE_WAIT_MS = 5_000
/** How often main is given its word to go on: the first three at once, then twice a minute. */
export const GO_TRIES = 20
/** How long an agent let go may show nothing, with no request of its own out, before it is started once more, then named missing. */
export const QUIET_MS = 60_000

/** What the gate says of a loop's request now. */
export type Stand = { kind: 'go' } | { kind: 'wait' } | { kind: 'end'; text: string }

/** Whether a loop is let go on before the tree is live: it was let go, or it is no agent of the move's at all, but one started since. */
const isOn = (id: string) => gating.on.has(id) || (gating.due !== undefined && id !== MAIN && !gating.due.has(id))

export function gateStand(id: string): Stand {
  const gate = gating.gate
  if (gate === undefined) {
    return { kind: 'wait' }
  }
  if (gate.kind === 'none' || (gate.kind === 'gated' && (gate.phase === 'live' || (gate.phase === 'reviving' && isOn(id))))) {
    return { kind: 'go' }
  }
  if (gate.kind === 'away') {
    return { kind: 'end', text: gate.words }
  }
  return gate.phase === 'reviving' && gating.parked.has(id) && !gating.spoken.has(id) && !gating.sending.has(id) ? { kind: 'end', text: PARKED } : { kind: 'wait' }
}

/** Whether nothing may reach the session: gated, its tree not live yet, or living elsewhere. */
export const isShut = () => gating.gate === undefined || gating.gate.kind === 'away' || (gating.gate.kind === 'gated' && gating.gate.phase !== 'live')
export const gateNow = () => gating.gate
/** Whether nothing of the session, or of one loop of it, is to act now: held for its move, or shut. */
export const isHeld = (loop?: string) => moving.rest !== undefined || (isShut() && !(loop !== undefined && gateStand(loop).kind === 'go'))
/** What keeps a session from acting, in a few words, or undefined where nothing does; of one `loop`, which may be let go before the rest. */
export function shutReason(loop?: string): string | undefined {
  const gate = gating.gate
  return gate === undefined || (loop !== undefined && gateStand(loop).kind === 'go') || gate.kind === 'none' || (gate.kind === 'gated' && gate.phase === 'live') ? undefined : gate.kind === 'away' ? gate.words : GATED
}

/**
 * What keeps others' words from main: what keeps it from acting, and, let go, that it has not read its word of the move yet, or is
 * being given what came before them. The person's own stand in the box and go in as soon as main may act.
 */
export function mainShut(origin: string, text: string): string | undefined {
  const why = shutReason(MAIN)
  if (why !== undefined || gating.gate?.kind !== 'gated' || (origin === 'plugin' && text === gating.word)) {
    return why
  }
  if (gating.gate.phase === 'reviving' && !gating.isMainTold) {
    return GATED
  }
  return gating.isGiving && origin !== 'plugin' && origin !== 'composer' ? 'it is given after what came before it' : undefined
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

export function awayWords(marker: unknown): string {
  const m = isRecord(marker) ? marker : {}
  const to = isRecord(m.machine) && typeof m.machine.name === 'string' ? m.machine.name : 'another machine'
  const when = new Date(typeof m.at === 'string' ? m.at : NaN)
  const two = (n: number) => String(n).padStart(2, '0')
  const at = Number.isNaN(when.getTime()) ? '' : ` (moved ${when.getFullYear()}-${two(when.getMonth() + 1)}-${two(when.getDate())} ${two(when.getHours())}:${two(when.getMinutes())})`
  // By its names, where the marker has them; its ids are of no use to a person.
  const how = typeof m.address === 'string' && m.address !== '' ? ` Other sessions reach it as before, as @${m.address}.` : ''
  return `This session lives on ${to} now${at}. Nothing is done with it here: open it there.${how}`
}

const emptyRevival = (op: string): Revival => ({ op, tree: false, done: false, agents: {}, commands: {}, main: 'held', told: [] })

/** A file's text; undefined where there is none. One that is there and cannot be read throws. */
async function textAt($: EngineInterface, path: string): Promise<string | undefined> {
  return (await $.fs.exists(path)) ? $.fs.read(path) : undefined
}

/**
 * What this machine says of the session, read once for a session id. Throws while not even that can be told, whether a move
 * of it left anything here: the caller holds and asks again. Where something is here and the rest cannot be read, the gate
 * is a closed one, read again until it can.
 */
async function readGate($: EngineInterface): Promise<Gate> {
  const mine = gating
  const session = await $.session.id()
  mine.session ??= session
  const home = await homeOf($)
  const markerPath = `${home}/moved/${session}.json`
  const dir = `${home}/gate/${session}`
  const closed = (why: string): Gate => ({ kind: 'gated', session, dir, phase: 'closed', revival: emptyRevival(''), why })
  let marker: { state?: unknown; cut?: unknown; op?: unknown } | undefined
  const isMarked = await $.fs.exists(markerPath).catch(async (error: unknown) => {
    // The gate may say what the marker cannot.
    if (await $.fs.exists(`${dir}/closed`).catch(() => false)) {
      return undefined
    }
    throw error
  })
  if (isMarked === undefined) {
    return closed('where this session lives cannot be looked up')
  }
  if (isMarked) {
    try {
      marker = JSON.parse(await $.fs.read(markerPath)) as typeof marker
    } catch (error) {
      return closed(`where this session lives cannot be read: ${errorText(error)}`)
    }
  }
  if (marker?.state === 'away') {
    return { kind: 'away', session, words: awayWords(marker) }
  }
  // Until the move is decided, only the process the mover brings to rest and the one it starts behind its gate are the
  // session's: one somebody started meanwhile is held until the marker says that it lives here.
  const isGuest = marker?.state === 'gated' || (marker?.state === 'moving' && (marker.cut !== undefined || !(await wasLive($, session))))
  let isMoved = marker !== undefined
  try {
    if (!(await $.fs.exists(dir))) {
      return isGuest ? closed(UNGATED) : { kind: 'none', session }
    }
    isMoved = true
    const isClosed = await $.fs.exists(`${dir}/closed`)
    const plan = parsed<Plan>(await textAt($, `${dir}/gate.json`))
    if (plan === undefined) {
      // A gate with no plan stays closed; a directory with neither is no gate.
      return isClosed || isGuest ? closed('its plan cannot be read') : { kind: 'none', session }
    }
    if (isGuest && marker?.op !== undefined && marker.op !== plan.op) {
      // What an earlier move of it left, open since.
      return closed(UNGATED)
    }
    const text = await textAt($, `${dir}/revival.json`)
    const kept = parsed<Revival>(text)
    if (!isClosed && text !== undefined && kept === undefined) {
      // Half written as the machine went down, after the gate was opened: nothing is done, or given, a second time.
      $.ui.log(`sminos: what became of this session's agents after its move cannot be read: ${dir}/revival.json`)
      return { kind: 'none', session }
    }
    const revival = kept?.op === plan.op ? kept : emptyRevival(plan.op)
    // Done is the word of the process that said it. Until the mover has heard it (`settled`, sminos_move_gate.settle), a process that
    // takes the session over has yet to bring back what ended with that one; after, it is the session's next process, as any.
    const isSettled = !isClosed && revival.done && (await $.fs.exists(`${dir}/settled`))
    const pid = isClosed || !revival.done || isSettled ? undefined : await enginePid($)
    if (!isClosed && revival.done && !isSettled && pid === undefined) {
      return closed('which process this is cannot be told')
    }
    const isDone = isSettled || (pid !== undefined && revival.pid === pid)
    return { kind: 'gated', session, dir, phase: isClosed ? 'closed' : isDone ? 'live' : 'reviving', plan, revival }
  } catch (error) {
    if (isMoved) {
      return closed(`its gate cannot be read: ${errorText(error)}`)
    }
    throw error
  }
}

function parsed<T>(text: string | undefined): T | undefined {
  try {
    return text === undefined ? undefined : (JSON.parse(text) as T)
  } catch {
    return undefined
  }
}

const UNGATED = 'a move of it is under way and wrote no gate for this process'
/** The session this process was last found to be free to act for: a reload of the module in the middle of its move finds it so again, a process started then does not. */
const LIVE = { plugin: 'sminos', key: 'moveLive' } as const
function wasLive($: EngineInterface, session: string): Promise<boolean> {
  return $.state.get(LIVE).then((r) => r.value === session, () => false)
}

export const READ_TRIES = 10

/** The gate, known before anything passes: read by the first hook that needs it, tried again while it cannot be. */
export async function knowGate($: EngineInterface): Promise<void> {
  if (gating.gate !== undefined) {
    return
  }
  const mine = gating
  mine.reading ??= readGate($)
    .then(async (gate) => {
      if (isFree(gate)) {
        await $.state.set(LIVE, gate.session).catch(() => undefined)
      }
      mine.gate = gate
    })
    .catch(async (error: unknown) => {
      if (++mine.failures < READ_TRIES) {
        $.ui.log(`move: whether this session is gated was not read: ${errorText(error)}`, { to: 'debug' })
        return
      }
      $.ui.log(`sminos could not read whether this session is being moved, and takes it that it is not: ${errorText(error)}`)
      mine.gate = { kind: 'none', session: await $.session.id() }
    })
    .finally(() => (mine.reading = undefined))
  await mine.reading.catch(() => undefined)
}

const isFree = (gate: Gate) => gate.kind === 'none' || (gate.kind === 'gated' && gate.phase !== 'closed')

/**
 * The process went to another session (a /clear, a /resume in it): what this machine says of that one is read. True where it
 * did. What was caught for the last one is not this one's, and stays in its file.
 */
export function sessionIs($: EngineInterface, session: string): boolean {
  // The one asked about before this may still be being read: that answer is the old one's.
  if (gating.session === undefined || gating.session === session) {
    gating.session = session
    return false
  }
  if (moving.rest !== undefined) {
    $.state.set({ plugin: 'sminos', key: 'move' }, null).catch(() => undefined)
  }
  resetGate()
  gating.session = session
  anotherSession()
  return true
}

/** Looks whether the gate is open by now, and starts the revival once it is. */
export async function lookAtGate($: EngineInterface): Promise<void> {
  await knowGate($)
  const gate = gating.gate
  if (gate?.kind !== 'gated' || gate.phase === 'live') {
    return
  }
  if (gate.phase === 'closed') {
    const read = await readGate($)
    if (gating.gate !== gate) {
      return
    }
    gating.gate = read
    if (read.kind === 'gated' && read.phase === 'closed') {
      return
    }
    if (isFree(read)) {
      await $.state.set(LIVE, read.session).catch(() => undefined)
    }
    if (read.kind !== 'gated') {
      // No plan was ever this process's: the move was given up, or decided without it.
      wakeAll()
      if (read.kind === 'away') {
        $.ui.toast(read.words)
      } else {
        await giveCaught($, read.session)
      }
      return
    }
    if (read.phase === 'live') {
      // Taken up before, by a process that ended: only the reading of it had failed.
      wakeAll()
      await giveLeft($)
      return
    }
  }
  const open = gating.gate
  if (open?.kind === 'gated' && open.phase === 'reviving' && !gating.isReviving) {
    const mine = gating
    mine.isReviving = true
    await revive($, open).finally(() => (mine.isReviving = false))
  }
}

/** What an earlier process of the session was to be given after its move, and ended before it was; and that this one is its process now. */
export async function giveLeft($: EngineInterface): Promise<void> {
  const gate = gating.gate
  if (gate?.kind !== 'gated' || gate.phase !== 'live' || gate.plan === undefined) {
    return
  }
  if ((await enginePid($)) !== gate.revival.pid) {
    await keep($, gate)
  }
  if (gating.gate === gate && (await goMain($, gate, gate.plan, gate.revival)) && gating.gate === gate) {
    await giveCaught($, gate.session, gate)
  }
}

/** The engine's own pid, as a child of it sees it. */
async function enginePid($: EngineInterface): Promise<number | undefined> {
  const mine = gating
  if (mine.pid === undefined) {
    const pid = await $.process.run(['/bin/sh', '-c', 'echo $PPID'], { cwd: '/', timeoutMs: 10_000 }).then((r) => Number(r.stdout.trim()), () => NaN)
    mine.pid = Number.isInteger(pid) && pid > 1 ? pid : undefined
  }
  return mine.pid
}

/** A turn of main's is over: the one of its word to go on, once that is in. */
export async function mainOver($: EngineInterface): Promise<void> {
  const gate = gating.gate
  if (gate?.kind === 'gated' && gate.revival.main === 'prompted' && gate.revival.isMainOver !== true) {
    gate.revival.isMainOver = true
    await keep($, gate)
  }
}

type Gated = Extract<Gate, { kind: 'gated' }>

let keeping: Promise<void> = Promise.resolve()
/** The gate whose record the last write did not bring to disk, while it is tried again. */
let unkept: Gated | undefined
/**
 * `revival.json`, whole or not at all: the mover reads it while this writes. One write after the other, each of what stands by
 * then. The mover waits for what it says, so one that fails is made again until one lands.
 */
function keep($: EngineInterface, gate: Gated): Promise<void> {
  keeping = keeping.then(async () => {
    try {
      const pid = await enginePid($)
      if (pid === undefined) {
        throw new Error('which process this is cannot be told')
      }
      gate.revival.pid = pid
      await writeWhole($, `${gate.dir}/revival.json`, JSON.stringify(gate.revival, null, 1))
      unkept = unkept === gate ? undefined : unkept
    } catch (error) {
      $.ui.log(`move: what became of the agents was not written: ${errorText(error)}`, { to: 'debug' })
      if (unkept !== gate) {
        unkept = gate
        void keepAgain($, gate).catch(() => undefined)
      }
    }
  })
  return keeping
}

async function keepAgain($: EngineInterface, gate: Gated) {
  for (let tries = 0; unkept === gate && gating.gate === gate; tries++) {
    await $.clock.sleep(Math.min(30_000, 1_000 * 2 ** tries))
    if (unkept === gate && gating.gate === gate) {
      await keep($, gate)
    }
  }
}

async function until($: EngineInterface, isSo: () => boolean, ms: number): Promise<boolean> {
  const end = (await $.clock.now()) + ms
  while (!isSo()) {
    if ((await $.clock.now()) > end) {
      return false
    }
    await $.clock.sleep(100)
  }
  return true
}

/** The engine's look at an agent whose turn ended, over: it no longer lists it as running. */
async function looked($: EngineInterface, id: string): Promise<void> {
  const end = (await $.clock.now()) + LOOKED_MS
  while ((await $.agent.list().catch(() => [])).some((a) => a.id === id && a.status === 'running') && (await $.clock.now()) < end) {
    await $.clock.sleep(50)
  }
}

const isLive = (id: string) => loopOf(id).phase !== 'idle'

/** A call made as an agent: the engine refuses one before the agent's loop has started, which a busy machine may take long to. */
async function callAs($: EngineInterface, args: Parameters<EngineInterface['agent']['call']>[0], isWanted: () => boolean) {
  const end = (await $.clock.now()) + START_WAIT_MS
  for (;;) {
    const r = await $.agent.call(args).catch((error: unknown) => ({ deny: errorText(error) }))
    if (typeof r.deny !== 'string' || !NOT_YET.test(r.deny) || !isWanted() || (await $.clock.now()) > end) {
      return r
    }
    await $.clock.sleep(200)
  }
}
/** The engine's word for it (2.1.358). */
const NOT_YET = /\bnot yet\b/

/** One agent started again, by its parent where that can be: whether its turn has begun, which is held at its first request. */
async function start($: EngineInterface, gate: Gated, agent: PlanAgent): Promise<boolean> {
  const plan = gate.plan as Plan
  const fate = (gate.revival.agents[agent.id] ??= { state: 'starting', tries: 0 })
  fate.tries++
  if (!isLive(agent.id)) {
    const parent = agent.parent !== null && plan.agents.some((a) => a.id === agent.parent) && isLive(agent.parent) ? agent.parent : undefined
    let isSent = false
    if (gating.gate !== gate) {
      return false
    }
    if (parent !== undefined) {
      const r = await callAs($, { tool: 'SendMessage', agentId: parent, input: { to: agent.id, summary: 'the session was moved', message: agent.text } }, () => gating.gate === gate)
      if (r.deny === undefined && (r as { isError?: boolean }).isError !== true) {
        isSent = true
      } else {
        fate.detour = parent
        fate.why = `its parent could not send to it (${String(r.deny ?? (r as { text?: string }).text)})`
        gating.detours.set(agent.id, parent)
      }
    } else if (agent.parent !== null) {
      // Its parent had finished, or is missing: the report is sent to it when it comes, as the engine would have.
      fate.detour = agent.parent
      gating.detours.set(agent.id, agent.parent)
    }
    if (gating.gate !== gate) {
      return false
    }
    if (!isSent) {
      const r = await $.session.send({ to: { agentId: agent.id }, text: agent.text }).catch((error: unknown) => ({ isDelivered: false as const, reason: errorText(error) }))
      if (!r.isDelivered) {
        fate.why = r.reason
        return false
      }
    }
  }
  if (!(await until($, () => isLive(agent.id) || gating.gate !== gate, START_WAIT_MS))) {
    fate.why = 'it was sent the word to go on and started no turn'
    return false
  }
  fate.state = 'held'
  return true
}

/** A background Bash of the loop's own: the engine's id for it, or why there is none. */
async function standIn($: EngineInterface, loop: string, command: string, description: string): Promise<{ id: string } | { why: string }> {
  gating.own.add(command)
  const input = { command, description, run_in_background: true }
  const r = await (loop === MAIN ? $.tool.call({ tool: 'Bash', ...input }) : callAs($, { tool: 'Bash', agentId: loop, input }, () => gating.gate?.kind === 'gated')).catch((error: unknown) => ({ deny: errorText(error) }))
  const text = (r as { text?: string }).text
  const id = (r as { result?: { backgroundTaskId?: unknown } }).result?.backgroundTaskId ?? /running in background with ID: ([A-Za-z0-9_-]+)/.exec(text ?? '')?.[1]
  if (typeof id === 'string') {
    owners.set(id, loop)
  }
  return typeof id === 'string' ? { id } : { why: r.deny ?? text ?? 'the command did not start' }
}

/** Every agent of the plan goes on; see the module's header for the order. */
export async function revive($: EngineInterface, gate: Gated): Promise<void> {
  const plan = gate.plan as Plan
  const { revival } = gate
  // Taken up again: by the module loaded anew in the same process, where what goes on goes on, or by a second process, the
  // first having died in the middle of this with every loop, and everything they waited on, in it. Then only what had reported
  // is over, and what was reported or ended and not read is given again. The loops above one that is due are due with it.
  for (let tries = 0; gating.gate === gate && (await enginePid($)) === undefined; tries++) {
    await $.clock.sleep(Math.min(30_000, 200 * 2 ** tries))
  }
  if (gating.gate !== gate) {
    return
  }
  const isSame = gating.pid !== undefined && revival.pid === gating.pid
  const filed = new Map<string, Report>()
  if (!isSame) {
    // One whose report is filed has reported, though the process ended before it could say so.
    for (const a of plan.agents) {
      const report = await reportOf($, gate, a.id)
      if (report !== undefined && report.isLost !== true) {
        filed.set(a.id, report)
        revival.agents[a.id] = { ...(revival.agents[a.id] ?? { state: 'on', tries: 0 }), hasReported: true }
      }
    }
    if (gating.gate !== gate) {
      return
    }
  }
  const isOver = (f: AgentFate | undefined) => f !== undefined && (f.hasReported === true || (isSame && (f.state === 'on' || f.state === 'waiting')))
  const isDue = (a: PlanAgent): boolean => !isOver(revival.agents[a.id]) || plan.agents.some((b) => b.parent === a.id && isDue(b))
  const agents = [...plan.agents].sort((a, b) => a.depth - b.depth).filter(isDue)
  const isStarted = (id: string) => agents.some((a) => a.id === id)
  gating.due = new Set(agents.map((a) => a.id))
  const stood = isSame ? Object.fromEntries(Object.entries(revival.commands).filter(([, c]) => c.id !== undefined)) : {}
  const isRead = (id: string) => revival.read?.includes(id) === true
  const told: PlanAgent[] = []
  const sentOn: PlanAgent[] = []
  for (const a of isSame ? [] : plan.agents) {
    if (isStarted(a.id)) {
      // What was said of it before, that it did not go on perhaps, is not its report to come.
      revival.read = revival.read?.filter((id) => id !== a.id)
      await $.fs.remove(`${gate.dir}/reports/${a.id}.json`).catch(() => undefined)
    } else if (!isRead(a.id) && filed.has(a.id)) {
      // To a parent that is over it goes as a message, which starts it, as it did or would have before.
      ;(a.parent === null || isStarted(a.parent) ? told : sentOn).push(a)
    }
  }
  if (!isSame) {
    // The stand-ins of this process say nothing before its own tree stands.
    await $.fs.remove(`${gate.dir}/live`).catch(() => undefined)
  }
  revival.tree = false
  revival.done = false
  revival.commands = stood
  for (const a of agents) {
    const { isSpoken, said = [] } = revival.agents[a.id] ?? {}
    if (isSpoken === true) {
      a.role = 'work'
      // What it had not read ended with the process that took it in.
      a.text = [a.text, ...said].join('\n\n')
    }
    delete revival.agents[a.id]
    gating.revived.add(a.id)
  }
  if (!isSame && revival.main === 'prompted' && revival.isMainOver !== true) {
    // Cut in the turn of its word to go on: it is given again.
    revival.main = 'held'
  }
  await keep($, gate)
  // The process may go to another session in the middle of this (sessionIs): that one's gate is not this one.
  const isOurs = () => gating.gate === gate
  if (revival.main === 'prompted' || revival.main === 'noted') {
    gating.on.add(MAIN)
    wakeLoop(loopOf(undefined))
  }
  const ups = new Map<string, Promise<void>>()
  for (const agent of agents) {
    ups.set(agent.id, (async () => {
      await ups.get(agent.parent ?? '')
      if (isOurs() && !(await start($, gate, agent)) && isOurs() && !(await start($, gate, agent))) {
        const fate = revival.agents[agent.id] as AgentFate
        fate.state = 'missing'
        delete fate.detour
        gating.detours.delete(agent.id)
      }
      await keep($, gate)
    })())
  }
  const areUp = Promise.all(ups.values())

  type Stand = PlanCommand
  /** A command's stand-in, made for its loop, or why there is none. */
  const follow = async (c: Stand) => {
    const at = stood[c.task]?.id
    if (at !== undefined) {
      owners.set(at, c.loop)
      gating.own.add(c.run)
      return
    }
    let made = await standIn($, c.loop, c.run, c.description)
    if (!('id' in made) && isOurs()) {
      made = await standIn($, c.loop, c.run, c.description)
    }
    revival.commands[c.task] = { loop: c.loop, ...made }
    if ('id' in made) {
      gating.standIns.set(made.id, { task: c.task })
    }
  }
  const reportOfOne = (a: PlanAgent, loop: string): Stand => ({ task: `report-${a.id}`, loop, description: `the report of agent ${a.description ?? a.id}`, run: a.reportWait })
  // A command of an agent that has reported since is nobody's to wait for.
  const all: Stand[] = [
    ...plan.commands.filter((c) => stood[c.task] !== undefined || (!isRead(c.task) && (c.loop === MAIN || isStarted(c.loop)))),
    ...told.map((a) => reportOfOne(a, a.parent ?? MAIN)),
  ]
  const isUnfollowed = (c: Stand) => revival.commands[c.task]?.why !== undefined
  const mains = all.filter((c) => c.loop === MAIN)
  // Main goes on once the others have begun, so that whoever it writes to is there, and what it waits for is followed.
  let said: Promise<boolean> = Promise.resolve(true)
  const mainOn = (async () => {
    await Promise.all([Promise.race([areUp, $.clock.sleep(MAIN_WAIT_MS)]), startWords($, gate), keepMissed($, gate), ...mains.map(follow)])
    if (!isOurs()) {
      return
    }
    tellUnfollowed($, plan, revival, mains.filter(isUnfollowed))
    gating.on.add(MAIN)
    said = goMain($, gate, plan, revival).then((isTold) => {
      if (isTold && isOurs()) {
        // After its word to go on, which says what happened to it, and before anything new.
        void giveCaught($, gate.session, gate).catch(() => undefined)
        gating.isMainTold = true
      }
      return isTold
    })
    // A note is taken in by main's next request, whenever that is.
    await (plan.main.go ? until($, () => gating.isMainTold || revival.main === 'failed' || !isOurs(), START_WAIT_MS) : Promise.race([said, $.clock.sleep(NOTE_WAIT_MS)]))
    if (isOurs()) {
      gating.isMainTold = true
      wakeLoop(loopOf(undefined))
    }
  })()
  // Waited for below, before the tree is live.
  mainOn.catch(() => undefined)

  await areUp
  if (!isOurs()) {
    return
  }
  const isUp = (id: string) => revival.agents[id] !== undefined && revival.agents[id].state !== 'missing'
  // An agent that waits on a command alone is nothing alive to its own parent: the engine asks that one for its report at
  // once (2.1.358), and what the child reports later goes to main. So the parent gets a stand-in of its own, from the
  // bottom up, that ends with the child's report, as one that could not be the sender does.
  const hasOwn = (id: string) => plan.commands.some((c) => c.loop === id) || agents.some((a) => a.parent === id && isUp(a.id))
  const works = (id: string): boolean => agents.some((a) => a.parent === id && isUp(a.id) && !gating.detours.has(a.id) && (a.role === 'work' || !hasOwn(a.id) || works(a.id)))
  for (const a of [...agents].reverse()) {
    const parent = agents.find((b) => b.id === a.parent)
    if (a.role === 'wait' && isUp(a.id) && hasOwn(a.id) && !works(a.id) && parent?.role === 'wait' && isUp(parent.id) && !gating.detours.has(a.id)) {
      gating.detours.set(a.id, parent.id)
      ;(revival.agents[a.id] as AgentFate).detour = parent.id
    }
  }
  const theirs = [
    ...all.filter((c) => c.loop !== MAIN),
    ...agents.flatMap((a) => (isUp(a.id) && isUp(gating.detours.get(a.id) ?? '') ? [reportOfOne(a, gating.detours.get(a.id) as string)] : [])),
  ]
  for (const c of theirs.filter((x) => stood[x.task]?.id === undefined && !isUp(x.loop))) {
    revival.commands[c.task] = { loop: c.loop, why: 'its agent did not go on' }
  }
  await Promise.all(theirs.filter((c) => !isUnfollowed(c)).map(follow))
  await keep($, gate)

  // Those that only waited, from the top down: a parent's turn ends while its child stands at its first request, so it waits
  // on it. One with nothing alive to wait on would be asked for its report at once: it goes on as one that worked. The
  // engine looks at what an agent waits on a moment after its turn, so each is looked at before the one beneath it.
  const hasWait = (id: string) =>
    agents.some((a) => a.parent === id && isUp(a.id) && !gating.detours.has(a.id)) || Object.values(revival.commands).some((c) => c.loop === id && c.id !== undefined)
  const parked = new Set(agents.filter((a) => a.role === 'wait' && isUp(a.id) && hasWait(a.id)).map((a) => a.id))
  const settling = new Map<string, Promise<void>>()
  for (const agent of agents.filter((a) => isUp(a.id))) {
    settling.set(agent.id, (async () => {
      await settling.get(agent.parent ?? '')
      if (!isOurs()) {
        return
      }
      const loop = loopOf(agent.id)
      const fate = revival.agents[agent.id] as AgentFate
      if (parked.has(agent.id)) {
        gating.parked.add(agent.id)
        gating.wereParked.add(agent.id)
        wakeLoop(loop)
        await until($, () => loop.phase === 'idle' || gating.spoken.has(agent.id) || !isOurs(), PARK_WAIT_MS)
        await looked($, agent.id)
        gating.parked.delete(agent.id)
        fate.state = gating.spoken.has(agent.id) ? 'released' : 'parked'
      } else {
        fate.state = 'released'
      }
      // What counts is what comes from here on: the turn ended for one that waits left a response row of its own.
      loop.responses = 0
      gating.on.add(agent.id)
      wakeLoop(loop)
      await keep($, gate)
    })())
  }
  await Promise.all(settling.values())
  // No message reaches main before its word of the move and what follows its commands.
  await mainOn

  if (!isOurs()) {
    return
  }
  // What the stand-ins wait for before they say anything: without it they would follow for ever and end for nobody, so the tree
  // is not live before it is there.
  for (let tries = 0; !(await $.fs.write(`${gate.dir}/live`, '').then(() => true, () => false)); tries++) {
    if (tries === 5) {
      $.ui.log(`sminos: this session's agents wait for ${gate.dir}/live, which cannot be written; it is tried again until it can.`)
    }
    await $.clock.sleep(Math.min(30_000, 200 * 2 ** tries))
    if (!isOurs()) {
      return
    }
  }
  gate.phase = 'live'
  revival.tree = true
  tellUnfollowed($, plan, revival, theirs.filter((c) => isUnfollowed(c) && isUp(c.loop)))
  wakeAll()
  await keep($, gate)
  for (const a of sentOn) {
    void sendOn($, a.parent as string, a.id, filed.get(a.id) as Report)
  }
  void watch($, gate, agents, said)
}

/** A command nothing follows here would leave its loop waiting for ever, against what its notice says: told, with what follows it. */
function tellUnfollowed($: EngineInterface, plan: Plan, revival: Revival, commands: PlanCommand[]) {
  for (const c of commands) {
    const text = `sminos: ${c.description} is not followed here, against what the word of the move says: ${revival.commands[c.task]?.why ?? 'no reason known'}. Nothing will tell you of its end. To follow it, run this with run_in_background: ${c.run}`
    if (c.loop === MAIN && (revival.main === 'prompted' || revival.main === 'noted')) {
      void $.prompt.submit({ text, wait: false }).catch((error: unknown) => $.ui.log(`move: main was not told that nothing follows its command: ${errorText(error)}`, { to: 'debug' }))
    } else if (c.loop === MAIN) {
      plan.main = { go: true, text: [plan.main.text, text].filter((t) => t !== '').join('\n\n') }
    } else {
      void $.session.send({ to: { agentId: c.loop }, text }).catch((error: unknown) => $.ui.log(`move: ${c.loop} was not told that nothing follows its command: ${errorText(error)}`, { to: 'debug' }))
    }
  }
}

/** What the session's start hooks would have said and written (hooks/smns-*.sh keep the start's payload while the gate is closed). */
async function startWords($: EngineInterface, gate: Gated) {
  const payload = await $.fs.read(`${gate.dir}/start.json`).catch(() => undefined)
  if (payload === undefined) {
    return
  }
  await $.fs.remove(`${gate.dir}/start.json`).catch(() => undefined)
  const said = await Promise.all(['smns-record.sh', 'smns-guide.sh', 'smns-tasks.sh'].map(async (hook) => {
    const r = await runCli($, [`${$.plugin.root}/hooks/${hook}`], { stdin: payload, timeoutMs: 30_000, env: { CLAUDE_PLUGIN_ROOT: $.plugin.root } }).catch((error: unknown) => {
      $.ui.log(`move: ${hook} did not run once the session went on: ${errorText(error)}`, { to: 'debug' })
      return undefined
    })
    return r?.exitCode === 0 ? r.stdout.trim() : ''
  }))
  if (said.some((t) => t !== '')) {
    const plan = gate.plan as Plan
    plan.main.text = [plan.main.text, ...said].filter((t) => t !== '').join('\n\n')
  }
}

/**
 * Main told: a prompt where it has something to go on with, else a note its next request carries. Whether it took it in:
 * `failed` stands while it did not, for the mover to say, and it is tried again for some minutes.
 */
async function goMain($: EngineInterface, gate: Gated, plan: Plan, revival: Revival): Promise<boolean> {
  if (revival.main === 'prompted' || revival.main === 'noted' || plan.main.text === '') {
    return true
  }
  for (let tries = 1; gating.gate === gate; tries++) {
    if (tries <= 3) {
      revival.main = plan.main.go ? 'prompting' : 'held'
    }
    gating.word = plan.main.text
    // A prompt's answer comes once its turn starts.
    const why = await (plan.main.go
      ? $.prompt.submit({ text: plan.main.text, wait: false }).then((r) => r.drop)
      : $.session.append({ message: { type: 'user', content: [{ type: 'text', text: plan.main.text }] } }).then((r) => r.deny)
    ).catch((error: unknown) => errorText(error))
    if (why === undefined) {
      revival.main = plan.main.go ? 'prompted' : 'noted'
      await keep($, gate)
      return true
    }
    if (tries === 3) {
      revival.main = 'failed'
      $.ui.log(`sminos: this session goes on after its move, but its word to do so was not taken in: ${why}`)
      await keep($, gate)
    }
    if (tries >= GO_TRIES) {
      return false
    }
    await $.clock.sleep(tries < 3 ? 2_000 : 30_000)
  }
  return false
}

async function gateCaught($: EngineInterface, session: string): Promise<string> {
  return `${await homeOf($)}/gate/${session}/caught.json`
}

/** What reached the engine here while the gate was closed, kept for when it opens, in this process or the next. */
async function caughtHere($: EngineInterface, session: string): Promise<{ text: string; origin: string }[]> {
  if (gating.caught === undefined) {
    const mine = gating
    const kept = await readList<{ text: string; origin: string }>($, await gateCaught($, session))
    mine.caught ??= kept
    return mine.caught
  }
  return gating.caught
}

/** How late the engine's scheduler may run a prompt that is due and be no less sure to. */
const FIRE_SLACK_MS = 5_000

/**
 * The scheduled prompts whose time came while no process of the session ran: the engine starts such a schedule again from its
 * next run, and a prompt that was to run once it drops, saying nothing (2.1.358). Each is kept once with what came behind the gate,
 * and given with it; not one the engine ran at either end meanwhile, which was caught, nor one it still has before it. Looked
 * for while the gate still holds, so that whatever this process ran is caught too.
 */
async function keepMissed($: EngineInterface, gate: Gated) {
  const { revival } = gate
  const plan = gate.plan as Plan
  const now = (await $.clock.now()) - FIRE_SLACK_MS
  const from = revival.dueThrough ?? -Infinity
  // `<<autonomous-loop>>` and its like stand for words the engine puts in as it runs them, and recur.
  const past = (plan.scheduled ?? []).filter((s) => s.at >= from && s.at < now && !s.prompt.startsWith('<<autonomous-loop'))
  if (past.length > 0) {
    const ahead = new Set((await schedules($)).filter((s) => !s.isRecurring).map((s) => s.id))
    const list = await caughtHere($, gate.session)
    for (const s of past) {
      const hasRun = revival.ran?.includes(s.prompt) === true || [...plan.caught, ...list].some((c) => c.origin === SCHEDULED && c.text === s.prompt)
      if (!ahead.has(s.id) && !hasRun) {
        await keepCaught($, { text: s.prompt, origin: SCHEDULED })
      }
    }
  }
  revival.dueThrough = now
}
/** A scheduled prompt the engine runs here itself: written down first, so that the process after this one does not take it for missed. */
export async function noteRan($: EngineInterface, text: string) {
  const gate = gating.gate
  if (gate?.kind === 'gated' && !gate.revival.done && gate.plan?.scheduled?.some((s) => s.prompt === text) === true) {
    gate.revival.ran = [...(gate.revival.ran ?? []), text]
    await keep($, gate)
  }
}
/** The origin of a prompt the engine's scheduler runs. */
export const SCHEDULED = 'scheduled-trigger'

export async function keepCaught($: EngineInterface, item: { text: string; origin: string }) {
  if (gating.gate?.kind !== 'gated') {
    return
  }
  const mine = gating
  const { session } = gating.gate
  const list = await caughtHere($, session)
  list.push(item)
  await writeList($, await gateCaught($, session), list).catch((error: unknown) => $.ui.log(`move: what came behind the gate is kept in memory alone: ${errorText(error)}`, { to: 'debug' }))
  // Opened meanwhile, and what was caught given already: this too. Else it goes with the rest, after main's word.
  const { gate } = mine
  if (gating === mine && !isHeld(MAIN) && (gate?.kind !== 'gated' || gate.revival.main === 'prompted' || gate.revival.main === 'noted' || gate.plan?.main.text === '')) {
    void giveCaught($, session, gate?.kind === 'gated' ? gate : undefined).catch(() => undefined)
  }
}

/**
 * What was meant for the session while it could not take it in, each as a prompt of its own, after main's word to go on; each
 * noted as it is taken in, so that a process that ends meanwhile leaves the rest to the next. One that is not taken in stays,
 * and what came after it: the next process of the session gives them.
 */
async function giveCaught($: EngineInterface, session: string, gate?: Gated) {
  const mine = gating
  const isStill = () => gating === mine
  if (mine.isGiving) {
    return
  }
  mine.isGiving = true
  try {
    const here = await caughtHere($, session)
    if (gate === undefined) {
      const path = await gateCaught($, session)
      while (here.length > 0) {
        if (!(await given($, MAIN, (here[0] as { text: string }).text, isStill))) {
          return
        }
        here.shift()
        await (here.length > 0 ? writeList($, path, here) : $.fs.remove(path)).catch(() => undefined)
      }
      return
    }
    const before = gate.plan?.caught ?? []
    // `here` may grow while these are given.
    for (let i = gate.revival.caughtGiven ?? 0; i < before.length + here.length; i++) {
      if (!(await given($, MAIN, ((before[i] ?? here[i - before.length]) as { text: string }).text, isStill))) {
        return
      }
      gate.revival.caughtGiven = i + 1
      await keep($, gate)
    }
  } finally {
    mine.isGiving = false
  }
}

/** Follows the agents until each has shown that it goes on: a response of its own, or, for one that waits, the engine's word that it waits on something alive. */
async function watch($: EngineInterface, gate: Gated, agents: PlanAgent[], said: Promise<boolean>) {
  const plan = gate.plan as Plan
  const quiet = new Map<string, number>()
  for (;;) {
    await $.clock.sleep(1_000)
    if (gating.gate !== gate) {
      return
    }
    const now = await $.clock.now()
    const listed = await $.agent.list().catch(() => [])
    // The engine's word, or a child that goes on: once a child waits on a command alone, the engine calls its parent done
    // until the child's report starts it again (2.1.358).
    const isWaiting = (agent: PlanAgent): boolean =>
      listed.some((a) => a.id === agent.id && a.status === 'waiting') ||
      agents.some((b) => b.parent === agent.id && ['on', 'waiting'].includes(gate.revival.agents[b.id]?.state ?? ''))
    let isChanged = false
    for (const agent of agents) {
      const fate = gate.revival.agents[agent.id] as AgentFate
      if (fate.state !== 'released' && fate.state !== 'parked') {
        continue
      }
      const loop = loopOf(agent.id)
      if (loop.responses > 0) {
        fate.state = 'on'
        isChanged = true
        continue
      }
      if (fate.state === 'parked' && isWaiting(agent)) {
        fate.state = 'waiting'
        isChanged = true
        continue
      }
      if (loop.phase !== 'idle') {
        quiet.delete(agent.id)
        continue
      }
      const since = quiet.get(agent.id) ?? now
      quiet.set(agent.id, since)
      if (now - since < QUIET_MS) {
        continue
      }
      quiet.delete(agent.id)
      isChanged = true
      if (gating.gate !== gate) {
        return
      }
      if (fate.tries < 3 && (await again($, gate, agent, fate))) {
        continue
      }
      fate.why ??= 'it was started again and showed no response'
      if (await endWait($, gate, agent, fate)) {
        fate.state = 'missing'
      }
    }
    const open = agents.filter((a) => ['released', 'parked'].includes((gate.revival.agents[a.id] as AgentFate).state))
    if (open.length === 0) {
      await keep($, gate)
      if (gating.gate !== gate) {
        return
      }
      await nameMissing($, plan, gate.revival)
      // Where main never took its word in, `main` says so, and the session's next process gives it again.
      await said
      if (gating.gate === gate) {
        gate.revival.done = true
        await keep($, gate)
      }
      return
    }
    if (isChanged) {
      await keep($, gate)
    }
  }
}

/** The stand-in a parent waits on for the report of one that did not go on, ended with that word; true where that is so or none waits. */
async function endWait($: EngineInterface, gate: Gated, agent: PlanAgent, fate: AgentFate): Promise<boolean> {
  if (gate.revival.commands[`report-${agent.id}`]?.id !== undefined) {
    const name = agent.description ?? agent.id
    const report = { isLost: true, status: 'failed', task: agent.id, summary: `Agent "${name}" did not go on after this session's move`, result: `${fate.why}. MessageAgent to ${agent.id} may still bring it back with its context.` }
    if (!(await writeWhole($, `${gate.dir}/reports/${agent.id}.json`, JSON.stringify(report)).then(() => true, () => false))) {
      return false
    }
    fate.isNamed = true
  }
  delete fate.detour
  gating.detours.delete(agent.id)
  return true
}

/** An agent that shows nothing, sent the word once more: by main, since the gate is open and it may be any loop's. */
async function again($: EngineInterface, gate: Gated, agent: PlanAgent, fate: AgentFate): Promise<boolean> {
  fate.tries = 3
  fate.state = 'released'
  const parent = agent.parent !== null && isLive(agent.parent) ? agent.parent : undefined
  const text = agent.text
  if (parent === undefined && agent.parent !== null && gate.revival.agents[agent.parent] !== undefined) {
    // Sent by main while its parent waits with its turn over: the report is taken to the parent as it comes (takeReport).
    fate.detour = agent.parent
    gating.detours.set(agent.id, agent.parent)
  }
  const r = parent !== undefined && !gating.detours.has(agent.id)
    ? await $.agent.call({ tool: 'SendMessage', agentId: parent, input: { to: agent.id, summary: 'the session was moved', message: text } }).then((x) => x.deny === undefined, () => false)
    : await $.session.send({ to: { agentId: agent.id }, text }).then((x) => x.isDelivered, () => false)
  return r
}

/** Each agent that did not go on, named to the loop that started it. */
async function nameMissing($: EngineInterface, plan: Plan, revival: Revival) {
  const lost = new Map<string, string[]>()
  for (const a of plan.agents) {
    if (revival.agents[a.id]?.state === 'missing') {
      const to = a.parent !== null && revival.agents[a.parent] !== undefined && revival.agents[a.parent]?.state !== 'missing' ? a.parent : MAIN
      if (revival.agents[a.id]?.isNamed === true && to !== MAIN) {
        continue
      }
      lost.set(to, [...(lost.get(to) ?? []), `- ${a.id}${a.description === undefined ? '' : ` "${a.description}"`}: ${revival.agents[a.id]?.why ?? 'no reason known'}`])
    }
  }
  for (const [to, lines] of lost) {
    const text = `sminos: after this session's move, ${lines.length === 1 ? 'a subagent of yours that was at work did' : `${lines.length} subagents of yours that were at work did`} not go on:\n${lines.join('\n')}\nMessageAgent to an id may still bring it back with its context; what is no longer wanted can be left.`
    const given = to === MAIN ? $.prompt.submit({ text }) : $.session.send({ to: { agentId: to }, text })
    await Promise.resolve(given).catch((error: unknown) => $.ui.log(`move: ${to} was not told which agents are missing: ${errorText(error)}`, { to: 'debug' }))
  }
}

// ------------------------------------------------------------------ what the hooks ask

/** An agent is being sent something while its session is brought back, by another than the revival: true where that is so, and `sendOver` is owed. */
export function sendBegins(agentId: string, text: string): boolean {
  const gate = gating.gate
  const own = gate?.kind === 'gated' && !gate.revival.done && gate.revival.agents[agentId] !== undefined ? gate.plan?.agents.find((a) => a.id === agentId)?.text : undefined
  if (own === undefined || text.includes(own) || gating.rerouted.has(text)) {
    return false
  }
  gating.sending.set(agentId, (gating.sending.get(agentId) ?? 0) + 1)
  return true
}
export function sendOver(agentId: string) {
  const left = (gating.sending.get(agentId) ?? 1) - 1
  if (left > 0) {
    gating.sending.set(agentId, left)
  } else {
    gating.sending.delete(agentId)
    wakeLoop(loopOf(agentId))
  }
}
/** It arrived: the agent has it to answer, and its sender hears so once that is on disk, for the process after this one. */
export async function spokenTo($: EngineInterface, agentId: string, text: string) {
  const gate = gating.gate
  const fate = gate?.kind === 'gated' ? gate.revival.agents[agentId] : undefined
  if (fate !== undefined) {
    gating.spoken.add(agentId)
    fate.isSpoken = true
    fate.said = [...(fate.said ?? []), text]
    await keep($, gate as Gated)
  }
}
/** A row brought a loop something it was owed: what it was sent and still is without. */
export async function hasRead($: EngineInterface, loop: Loop) {
  const gate = gating.gate
  const fate = gate?.kind === 'gated' ? gate.revival.agents[loop.id] : undefined
  if (fate?.said !== undefined && fate.said.length > 0) {
    fate.said = fate.said.filter((text) => loop.owed.some((o) => o.text === text))
    await keep($, gate as Gated)
  }
}

/** Whether an agent is still to be started here, with the word of the move, by the one that waits for it: nobody else's message starts it before. */
export function isToCome(agentId: string, text: string): boolean {
  const gate = gating.gate
  const agent = gate?.kind === 'gated' && gate.phase === 'reviving' && gating.due?.has(agentId) === true ? gate.plan?.agents.find((a) => a.id === agentId) : undefined
  return agent !== undefined && !isLive(agentId) && !text.includes(agent.text) && ['starting', undefined].includes((gate as Gated).revival.agents[agentId]?.state)
}

/** A loop's request goes to the model: what it says from now on is its own, a word that it waits too. */
export const goesOn = (agentId: string) => void gating.wereParked.delete(agentId)

/** How the engine says that what a notice is about ended with a process before this one (2.1.358). */
export const ORPHAN = /previous session|previous Claude Code process/

/**
 * The engine's word to main about an agent that ended with the process before, as it is true here where this process starts it
 * again, or is about to; undefined for any other notice, one of a later end of the same agent among them.
 */
export function rewordOrphan(text: string): string | undefined {
  const gate = gating.gate
  if (gate?.kind !== 'gated' || gate.plan === undefined || !text.includes('<task-notification>') || !ORPHAN.test(text)) {
    return undefined
  }
  const agent = gate.plan.agents.find((a) => text.includes(`<task-id>${a.id}</task-id>`))
  const fate = agent === undefined ? undefined : gate.revival.agents[agent.id]
  const isRevived = agent !== undefined && fate?.state !== 'missing' && fate?.hasReported !== true && (gating.revived.has(agent.id) || gate.phase !== 'live')
  return agent === undefined || !isRevived
    ? undefined
    : `<task-notification>\n<task-id>${agent.id}</task-id>\n<status>running</status>\n<summary>Agent "${agent.description ?? agent.id}" goes on with its work after this session's move. Its report will come; nothing is to be done.</summary>\n</task-notification>`
}

/**
 * Whether what an agent hands over only says that it waits, as it did before, or that its turn ended with no report: said
 * when its turn is ended for it, it would start a turn of its parent, which waits too, or tell main that it is done.
 */
export const isWaitWord = (agentId: string, text: string) =>
  gating.gate?.kind === 'gated' && gating.gate.phase === 'reviving' && gating.wereParked.has(agentId) && (text.startsWith(NOT_REPORTED) || text.startsWith(NO_REPORT))

/** The end of a stand-in, as the end of what it stood for: what sminos_move_follow.py left for it, in the engine's notification. */
export async function rewordEnd($: EngineInterface, text: string): Promise<string | undefined> {
  const gate = gating.gate
  if (gate?.kind !== 'gated' || !text.includes('<task-notification>')) {
    return undefined
  }
  const id = /<task-id>([^<]+)<\/task-id>/.exec(text)?.[1]
  const made = Object.entries(gate.revival.commands).find(([, c]) => c.id === id && id !== undefined)?.[0]
  if (made === undefined) {
    return undefined
  }
  const end = await $.fs.read(`${gate.dir}/ends/${made}.json`).then((t) => JSON.parse(t) as { summary?: unknown; result?: unknown; task?: unknown; status?: unknown }, () => undefined)
  if (typeof end?.summary !== 'string') {
    return undefined
  }
  const status = typeof end.status === 'string' ? end.status : 'completed'
  let said = text.replace(/<summary>[\s\S]*?<\/summary>/, () => `<summary>${end.summary as string}</summary>${typeof end.result === 'string' && end.result !== '' ? `\n<result>\n${end.result}\n</result>` : ''}`).replace(/<status>[^<]*<\/status>/, `<status>${status}</status>`)
  if (typeof end.task === 'string') {
    said = said.replace(`<task-id>${id}</task-id>`, `<task-id>${end.task}</task-id>`)
  }
  return said === text ? undefined : said
}

/**
 * The report of an agent that goes on under main for a parent the engine could not name: written where its stand-in waits
 * for it. And the first report since the move of any agent the engine would bring to main (`to` undefined) though another
 * waited for it: sent to that one.
 */
export async function takeReport($: EngineInterface, agentId: string, to: string | undefined, status: string, text: string): Promise<boolean> {
  const gate = gating.gate
  if (gate?.kind !== 'gated' || text.startsWith(NOT_REPORTED)) {
    return false
  }
  const about = gate.plan?.agents.find((a) => a.id === agentId)
  const fate = gate.revival.agents[agentId]
  const isFirst = fate !== undefined && fate.hasReported !== true
  // Nobody waits any more for one that was named missing: brought back, it reports to whoever did.
  const waits = isFirst && fate.state !== 'missing' && to === undefined ? (about?.parent ?? undefined) : undefined
  const parent = fate?.detour ?? gating.detours.get(agentId) ?? waits
  const report: Report = { status, task: agentId, summary: `Agent "${about?.description ?? agentId}" ${status === 'completed' ? 'finished' : status}`, result: text }
  const isFollowed = parent !== undefined && gate.revival.commands[`report-${agentId}`]?.id !== undefined
  let isFiled = false
  if (isFirst || isFollowed) {
    // Before it counts as reported, however it goes to its parent: that one may end with the process before it has read it.
    for (const pause of [300, 1_000, 2_000, 0]) {
      isFiled = await writeWhole($, `${gate.dir}/reports/${agentId}.json`, JSON.stringify(report)).then(() => true, () => false)
      if (isFiled || pause === 0) {
        break
      }
      await $.clock.sleep(pause)
    }
  }
  if (isFirst) {
    fate.hasReported = true
    gate.revival.read = gate.revival.read?.filter((id) => id !== agentId)
    await keep($, gate)
  }
  if (parent === undefined) {
    return false
  }
  // What its stand-in waits for could not be written: the report itself is sent, then.
  if (!(isFollowed && isFiled) && !(await sendOn($, parent, agentId, report))) {
    return false
  }
  // Its next report, should somebody start it again, is main's or whoever's asked for it.
  if (fate !== undefined) {
    delete fate.detour
  }
  gating.detours.delete(agentId)
  await keep($, gate)
  return true
}

/** What an agent handed over, as it is filed for the stand-in that waits for it; `isLost`: the word that it did not go on instead. */
type Report = { status: string; task: string; summary: string; result: string; isLost?: boolean }

/** The report filed for an agent; one that is there and cannot be read is asked for again before it is given up, and is a report still. */
async function reportOf($: EngineInterface, gate: Gated, id: string): Promise<Report | undefined> {
  const path = `${gate.dir}/reports/${id}.json`
  for (let tries = 0; ; tries++) {
    try {
      const text = await textAt($, path)
      return text === undefined ? undefined : (JSON.parse(text) as Report)
    } catch (error) {
      if (tries === 6 || gating.gate !== gate) {
        return { status: 'completed', task: id, summary: `Agent "${id}" finished`, result: `Its report cannot be read (${errorText(error)}): ${path}` }
      }
      await $.clock.sleep(200 * 2 ** tries)
    }
  }
}

/** A report sent to a parent as a message: whether it was delivered, which is not read: that is told by the row of the parent's that brings it (rowShows, tookIn). */
async function sendOn($: EngineInterface, parent: string, agentId: string, report: Report): Promise<boolean> {
  const lead = `${report.summary}. Its report:`
  const words = `${lead}\n${report.result}`
  const loop = loopOf(parent)
  gating.rerouted.add(words)
  owe(loop, { kind: 'message', mark: lead, text: words, from: agentId })
  const r = await $.session.send({ to: { agentId: parent }, text: words }).catch(() => ({ isDelivered: false }))
  gating.rerouted.delete(words)
  if (!r.isDelivered) {
    loop.owed = loop.owed.filter((o) => o.text !== words)
  }
  return r.isDelivered
}

/** A loop has read these, by the engine's ids: an agent's report, or the end of a stand-in. Of use to a process that takes the revival up. */
export async function tookIn($: EngineInterface, ids: string[]): Promise<void> {
  const gate = gating.gate
  if (ids.length === 0 || gate?.kind !== 'gated') {
    return
  }
  const { revival } = gate
  const known = (id: string) => (revival.agents[id] !== undefined ? id : Object.entries(revival.commands).find(([, c]) => c.id === id)?.[0].replace(/^report-/, ''))
  const read = ids.map(known).filter((id): id is string => id !== undefined && revival.read?.includes(id) !== true)
  if (read.length > 0) {
    revival.read = [...(revival.read ?? []), ...read]
    await keep($, gate)
  }
}

/** An agent finished before the move is started again by somebody: it reads of the move once, in its first request. */
export async function tellFinished($: EngineInterface, agentId: string): Promise<void> {
  const gate = gating.gate
  if (gate?.kind !== 'gated' || gate.plan === undefined || gate.plan.finished.text === '' || !gate.plan.finished.ids.includes(agentId) || gate.revival.told.includes(agentId)) {
    return
  }
  gate.revival.told.push(agentId)
  const r = await $.session.append({ message: { type: 'user', content: [{ type: 'text', text: gate.plan.finished.text }] }, agentId }).catch((error: unknown) => ({ deny: errorText(error) }))
  if (r.deny !== undefined) {
    gate.revival.told = gate.revival.told.filter((id) => id !== agentId)
    return
  }
  await keep($, gate)
}

