import type { EngineInterface } from 'claude-code'

import { MAIN, errorText, homeOf, loopOf, moving, wakeAll, wakeLoop } from './move-state'
import { NOT_REPORTED } from './move-rest'
import { runCli } from './run'

/**
 * A session started again by a move, at its new machine or at the old one after a move that was undone: it comes up
 * gated, and once the gate opens its agents go on (the session-move spec, D9). And the guard: a session started on a
 * machine whose marker says it lives elsewhere does nothing (D8).
 *
 * The mover writes `$SMINOS_HOME/gate/<session>/` before it starts the process (sminos_move_gate.py): `gate.json`, the
 * plan below, and `closed`, a file whose being there is the gate. While it is there no model request goes, no tool runs,
 * nothing is delivered and no agent is started; the mover opens the gate by removing it, and says so over the bridge,
 * which only makes the module look at once. A directory that cannot be read holds, as a closed gate does.
 *
 * Opened, the tree comes first (`revive`): the engine restarts only main's direct children, and only some, and a message
 * to a nested agent makes its report go to main. So its own restarts are refused, and every agent that was at work is
 * started here, from the top down, each by a message from its own parent, which must be alive then: its report goes to that
 * parent. All are held at their first request meanwhile. Each command still running on the other machine gets a stand-in,
 * a background Bash of the agent that owns it (sminos_move_follow.py). Then each agent that had only been waiting has its
 * turn ended without a request, which leaves it waiting on its child or its stand-in as before; then `live` is written,
 * and those that were working are let go, main last. What became of each is told by its own responses, in
 * `revival.json`, which the mover reads.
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
}

export type AgentFate = { state: 'starting' | 'held' | 'parked' | 'released' | 'on' | 'waiting' | 'missing'; tries: number; why?: string; detour?: string }
export type Revival = {
  op: string
  /** The tree is live: every agent is started under its parent, the stand-ins run. Messages may flow. */
  tree: boolean
  /** Every agent has shown that it goes on, or is named missing. */
  done: boolean
  agents: Record<string, AgentFate>
  /** Each command's stand-in: the engine's id for it, or why there is none. */
  commands: Record<string, { loop: string; id?: string; why?: string }>
  main: 'held' | 'prompted' | 'noted' | 'failed'
  told: string[]
  /** What was caught is given. */
  isCaughtGiven?: boolean
}

type Gate =
  | { kind: 'none'; session: string }
  | { kind: 'away'; session: string; words: string }
  | { kind: 'gated'; session: string; dir: string; phase: 'closed' | 'reviving' | 'live'; plan?: Plan; revival: Revival; why?: string }

type GateState = {
  gate?: Gate
  reading?: Promise<void>
  /** The agents parked now: their requests are answered by the module, with no model. */
  parked: Set<string>
  /** The Bash commands this module runs as an agent: allowed without a dialog, being its own. */
  own: Set<string>
  /** The stand-ins, by the engine's id: which command, or which agent's report. */
  standIns: Map<string, { task: string }>
  /** Agents whose report goes to a parent the engine cannot name: by id, the parent. */
  detours: Map<string, string>
  isReviving: boolean
  /** What reached the engine while the gate was closed. */
  caught: { text: string; origin: string }[]
}
const fresh = (): GateState => ({ parked: new Set(), own: new Set(), standIns: new Map(), detours: new Map(), isReviving: false, caught: [] })
export let gating: GateState = fresh()
export function resetGate() {
  gating = fresh()
}

/** What stands in an agent's transcript for the turn that was ended for it. */
export const PARKED = 'Still waiting, as before the move.'
export const GATED = 'the session is being moved here and is held until the move is decided'
export const START_WAIT_MS = 30_000
export const PARK_WAIT_MS = 10_000
/** How long an agent let go may show nothing, with no request of its own out, before it is started once more, then named missing. */
export const QUIET_MS = 60_000

/** What the gate says of a loop's request now. */
export type Stand = { kind: 'go' } | { kind: 'wait' } | { kind: 'end'; text: string }

export function gateStand(id: string): Stand {
  const gate = gating.gate
  if (gate === undefined) {
    return { kind: 'wait' }
  }
  if (gate.kind === 'none' || (gate.kind === 'gated' && gate.phase === 'live')) {
    return { kind: 'go' }
  }
  if (gate.kind === 'away') {
    return { kind: 'end', text: gate.words }
  }
  return gate.phase === 'reviving' && gating.parked.has(id) ? { kind: 'end', text: PARKED } : { kind: 'wait' }
}

/** Whether nothing may reach the session: gated, its tree not live yet, or living elsewhere. */
export const isShut = () => gating.gate === undefined || gating.gate.kind === 'away' || (gating.gate.kind === 'gated' && gating.gate.phase !== 'live')
export const gateNow = () => gating.gate
/** Whether nothing of the session is to act now: held for its move, or shut. */
export const isHeld = () => moving.rest !== undefined || isShut()
/** What keeps a session from acting, in a few words, or undefined where nothing does. */
export function shutReason(): string | undefined {
  const gate = gating.gate
  return gate === undefined || gate.kind === 'none' || (gate.kind === 'gated' && gate.phase === 'live') ? undefined : gate.kind === 'away' ? gate.words : GATED
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

export function awayWords(marker: unknown): string {
  const m = isRecord(marker) ? marker : {}
  const to = isRecord(m.machine) && typeof m.machine.name === 'string' ? m.machine.name : 'another machine'
  const at = typeof m.at === 'string' ? ` (moved ${m.at})` : ''
  const how = typeof m.thread === 'string' && typeof m.project === 'string' ? ` Other sessions reach it as before, as @${m.project}/${m.thread}.` : ''
  return `sminos: this session lives on ${to} now${at}. Nothing is done with it here: open it there.${how}`
}

const emptyRevival = (op: string): Revival => ({ op, tree: false, done: false, agents: {}, commands: {}, main: 'held', told: [] })

/**
 * What this machine says of the session, read once for a session id. Throws while it cannot be read: the caller holds and
 * asks again.
 */
async function readGate($: EngineInterface): Promise<Gate> {
  const session = await $.session.id()
  const home = await homeOf($)
  const markerPath = `${home}/moved/${session}.json`
  // Written whole by sminos (sminos_marker.py): one that is there and cannot be read holds, as a throw here does.
  const marker = (await $.fs.exists(markerPath)) ? (JSON.parse(await $.fs.read(markerPath)) as { state?: unknown; cut?: unknown }) : undefined
  if (marker?.state === 'away') {
    return { kind: 'away', session, words: awayWords(marker) }
  }
  // Its home is elsewhere until the move is decided: a process started without a gate of the mover's is held all the same.
  const isGuest = marker?.state === 'gated' || (marker?.state === 'moving' && marker.cut !== undefined)
  const dir = `${home}/gate/${session}`
  if (!(await $.fs.exists(dir))) {
    return isGuest ? { kind: 'gated', session, dir, phase: 'closed', revival: emptyRevival(''), why: 'a move of it is under way and wrote no gate' } : { kind: 'none', session }
  }
  const isClosed = await $.fs.exists(`${dir}/closed`)
  const plan = await $.fs.read(`${dir}/gate.json`).then((t) => JSON.parse(t) as Plan, () => undefined)
  if (plan === undefined) {
    // A gate with no plan stays closed; a directory with neither is no gate.
    return isClosed || isGuest ? { kind: 'gated', session, dir, phase: 'closed', revival: emptyRevival(''), why: 'its plan cannot be read' } : { kind: 'none', session }
  }
  const kept = await $.fs.read(`${dir}/revival.json`).then((t) => JSON.parse(t) as Revival, () => undefined)
  const revival = kept?.op === plan.op ? kept : emptyRevival(plan.op)
  if (isClosed) {
    return { kind: 'gated', session, dir, phase: 'closed', plan, revival }
  }
  return { kind: 'gated', session, dir, phase: revival.done ? 'live' : 'reviving', plan, revival }
}

/** The gate, known before anything passes: read by the first hook that needs it, tried again while it cannot be. */
export async function knowGate($: EngineInterface): Promise<void> {
  if (gating.gate !== undefined) {
    return
  }
  const mine = gating
  mine.reading ??= readGate($)
    .then((gate) => {
      mine.gate = gate
    })
    .finally(() => (mine.reading = undefined))
  await mine.reading.catch((error: unknown) => $.ui.log(`move: whether this session is gated was not read: ${errorText(error)}`, { to: 'debug' }))
}

/** The process went to another session (a /clear, a /resume in it): what this machine says of that one is read. */
export function sessionIs(session: string) {
  if (gating.gate !== undefined && gating.gate.session !== session) {
    resetGate()
  }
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
    if (read.kind !== 'gated' || read.phase === 'closed' || gating.gate !== gate) {
      return
    }
    gating.gate = read
  }
  const open = gating.gate
  if (open?.kind === 'gated' && open.phase === 'reviving' && !gating.isReviving) {
    gating.isReviving = true
    await revive($, open).finally(() => (gating.isReviving = false))
  }
}

type Gated = Extract<Gate, { kind: 'gated' }>

/** `revival.json`, whole or not at all: the mover reads it while this writes. */
async function keep($: EngineInterface, gate: Gated) {
  const tmp = `${gate.dir}/.revival.tmp`
  try {
    await $.fs.write(tmp, JSON.stringify(gate.revival, null, 1))
    await $.fs.rename(tmp, `${gate.dir}/revival.json`)
  } catch (error) {
    $.ui.log(`move: what became of the agents was not written: ${errorText(error)}`, { to: 'debug' })
  }
}

async function until($: EngineInterface, isSo: () => boolean, ms: number): Promise<boolean> {
  const end = (await $.clock.now()) + ms
  while (!isSo()) {
    if ((await $.clock.now()) > end) {
      return false
    }
    await $.clock.sleep(50)
  }
  return true
}

const isLive = (id: string) => loopOf(id).phase !== 'idle'

/** One agent started again, by its parent where that can be, and held at its first request. */
async function start($: EngineInterface, gate: Gated, agent: PlanAgent): Promise<boolean> {
  const plan = gate.plan as Plan
  const fate = (gate.revival.agents[agent.id] ??= { state: 'starting', tries: 0 })
  fate.tries++
  if (!isLive(agent.id)) {
    const parent = agent.parent !== null && plan.agents.some((a) => a.id === agent.parent) && isLive(agent.parent) ? agent.parent : undefined
    let isSent = false
    if (parent !== undefined) {
      const r = await $.agent.call({ tool: 'SendMessage', agentId: parent, input: { to: agent.id, summary: 'the session was moved', message: agent.text } }).catch((error: unknown) => ({ deny: errorText(error) }))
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
    if (!isSent) {
      const r = await $.session.send({ to: { agentId: agent.id }, text: agent.text }).catch((error: unknown) => ({ isDelivered: false as const, reason: errorText(error) }))
      if (!r.isDelivered) {
        fate.why = r.reason
        return false
      }
    }
  }
  if (!(await until($, () => loopOf(agent.id).phase === 'held', START_WAIT_MS))) {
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
  const r = await (loop === MAIN ? $.tool.call({ tool: 'Bash', ...input }) : $.agent.call({ tool: 'Bash', agentId: loop, input })).catch((error: unknown) => ({ deny: errorText(error) }))
  const text = (r as { text?: string }).text
  const id = (r as { result?: { backgroundTaskId?: unknown } }).result?.backgroundTaskId ?? /running in background with ID: ([A-Za-z0-9_-]+)/.exec(text ?? '')?.[1]
  return typeof id === 'string' ? { id } : { why: r.deny ?? text ?? 'the command did not start' }
}

/** Every agent of the plan goes on; see the module's header for the order. */
export async function revive($: EngineInterface, gate: Gated): Promise<void> {
  const plan = gate.plan as Plan
  const { revival } = gate
  // Taken up by a second process (the first died in the middle of this): those that had not shown they go on, with the
  // loops above them, which died with it too.
  const isDue = (a: PlanAgent): boolean => revival.agents[a.id]?.state !== 'on' || plan.agents.some((b) => b.parent === a.id && isDue(b))
  const agents = [...plan.agents].sort((a, b) => a.depth - b.depth).filter(isDue)
  revival.tree = false
  revival.commands = {}
  for (const a of agents) {
    delete revival.agents[a.id]
  }
  for (const agent of agents) {
    if (!(await start($, gate, agent)) && !(await start($, gate, agent))) {
      ;(revival.agents[agent.id] as AgentFate).state = 'missing'
    }
    await keep($, gate)
  }
  const isUp = (id: string) => revival.agents[id] !== undefined && revival.agents[id].state !== 'missing'
  const commands = [
    ...plan.commands,
    ...agents.flatMap((a) => (gating.detours.has(a.id) && isUp(a.id) ? [{ task: `report-${a.id}`, loop: gating.detours.get(a.id) as string, description: `the report of agent ${a.description ?? a.id}`, run: a.reportWait }] : [])),
  ]
  for (const c of commands) {
    if (c.loop !== MAIN && !isUp(c.loop)) {
      revival.commands[c.task] = { loop: c.loop, why: 'its agent did not go on' }
      continue
    }
    const made = await standIn($, c.loop, c.run, c.description)
    revival.commands[c.task] = { loop: c.loop, ...made }
    if ('id' in made) {
      gating.standIns.set(made.id, { task: c.task })
    }
  }
  await keep($, gate)

  // Those that only waited, from the top down: a parent's turn ends while its child stands at its first request, so it waits
  // on it. One with nothing alive to wait on would be asked for its report at once (2.1.358): it goes on as one that worked.
  const hasWait = (id: string) =>
    agents.some((a) => a.parent === id && isUp(a.id) && !gating.detours.has(a.id)) || Object.values(revival.commands).some((c) => c.loop === id && c.id !== undefined)
  const parked = agents.filter((a) => a.role === 'wait' && isUp(a.id) && hasWait(a.id))
  for (const agent of parked) {
    gating.parked.add(agent.id)
    wakeLoop(loopOf(agent.id))
    await until($, () => loopOf(agent.id).phase === 'idle', PARK_WAIT_MS)
    ;(revival.agents[agent.id] as AgentFate).state = 'parked'
  }

  await $.fs.write(`${gate.dir}/live`, '').catch((error: unknown) => $.ui.log(`move: the stand-ins were not told that the tree is live: ${errorText(error)}`, { to: 'debug' }))
  for (const agent of agents) {
    const fate = revival.agents[agent.id] as AgentFate
    if (fate.state === 'held') {
      fate.state = 'released'
    }
    // What counts is what comes from here on: the turn ended for one that waits left a response row of its own.
    loopOf(agent.id).responses = 0
  }
  gating.parked.clear()
  gate.phase = 'live'
  revival.tree = true
  await startWords($, gate)
  await goMain($, plan, revival)
  wakeAll()
  giveCaught($, plan, revival)
  await keep($, gate)
  void watch($, gate, agents)
}

/** What the session's start hooks would have said and written (hooks/smns-*.sh keep the start's payload while the gate is closed). */
async function startWords($: EngineInterface, gate: Gated) {
  const payload = await $.fs.read(`${gate.dir}/start.json`).catch(() => undefined)
  if (payload === undefined) {
    return
  }
  await $.fs.remove(`${gate.dir}/start.json`).catch(() => undefined)
  const said: string[] = []
  for (const hook of ['smns-record.sh', 'smns-guide.sh', 'smns-tasks.sh']) {
    const r = await runCli($, [`${$.plugin.root}/hooks/${hook}`], { stdin: payload, timeoutMs: 30_000, env: { CLAUDE_PLUGIN_ROOT: $.plugin.root } }).catch((error: unknown) => {
      $.ui.log(`move: ${hook} did not run once the session went on: ${errorText(error)}`, { to: 'debug' })
      return undefined
    })
    if (r?.exitCode === 0 && r.stdout.trim() !== '') {
      said.push(r.stdout.trim())
    }
  }
  if (said.length > 0) {
    const plan = gate.plan as Plan
    plan.main.text = [plan.main.text, ...said].filter((t) => t !== '').join('\n\n')
  }
}

/** Main told: a prompt where it has something to go on with, else a note its next request carries. */
async function goMain($: EngineInterface, plan: Plan, revival: Revival) {
  if (revival.main === 'prompted' || revival.main === 'noted' || plan.main.text === '') {
    return
  }
  try {
    if (plan.main.go) {
      revival.main = 'prompted'
      // Resolves once the turn starts: not waited for.
      void $.prompt.submit({ text: plan.main.text, wait: false }).then(
        (r) => (r.drop === undefined ? undefined : $.ui.log(`move: main's word to go on was dropped: ${r.drop}`, { to: 'debug' })),
        (error: unknown) => {
          revival.main = 'failed'
          $.ui.log(`move: main was not told to go on: ${errorText(error)}`, { to: 'debug' })
        },
      )
    } else {
      const r = await $.session.append({ message: { type: 'user', content: [{ type: 'text', text: plan.main.text }] } })
      revival.main = r.deny === undefined ? 'noted' : 'failed'
    }
  } catch (error) {
    revival.main = 'failed'
    $.ui.log(`move: main was not told of the move: ${errorText(error)}`, { to: 'debug' })
  }
}

/** What was meant for the session while it could not take it in, each as a prompt of its own, after main's word to go on. */
function giveCaught($: EngineInterface, plan: Plan, revival: Revival) {
  const due = [...(revival.isCaughtGiven === true ? [] : (plan.caught ?? [])), ...gating.caught.splice(0)]
  revival.isCaughtGiven = true
  for (const c of due) {
    void $.prompt.submit({ text: c.text }).catch((error: unknown) => $.ui.log(`move: what came during the move was not given: ${errorText(error)}`, { to: 'debug' }))
  }
}

/** Follows the agents until each has shown that it goes on: a response of its own, or, for one that waits, the engine's word that it waits on something alive. */
async function watch($: EngineInterface, gate: Gated, agents: PlanAgent[]) {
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
      agents.some((b) => b.parent === agent.id && !gating.detours.has(b.id) && ['on', 'waiting'].includes(gate.revival.agents[b.id]?.state ?? ''))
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
      if (fate.tries < 3 && (await again($, agent, fate))) {
        continue
      }
      fate.state = 'missing'
      fate.why ??= 'it was started again and showed no response'
    }
    const open = agents.filter((a) => ['released', 'parked'].includes((gate.revival.agents[a.id] as AgentFate).state))
    if (open.length === 0) {
      gate.revival.done = true
      await nameMissing($, plan, gate.revival)
      await keep($, gate)
      return
    }
    if (isChanged) {
      await keep($, gate)
    }
  }
}

/** An agent that shows nothing, sent the word once more: by main, since the gate is open and it may be any loop's. */
async function again($: EngineInterface, agent: PlanAgent, fate: AgentFate): Promise<boolean> {
  fate.tries = 3
  fate.state = 'released'
  const parent = agent.parent !== null && isLive(agent.parent) ? agent.parent : undefined
  const text = agent.text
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

/** The engine's row to main about an agent of the plan that it did not restart, as it is true here; undefined for any other row. */
export function rewordOrphan(text: string): string | undefined {
  const gate = gating.gate
  if (gate?.kind !== 'gated' || gate.plan === undefined || !text.includes('<task-notification>') || !/previous session|previous Claude Code process/.test(text)) {
    return undefined
  }
  const agent = gate.plan.agents.find((a) => text.includes(`<task-id>${a.id}</task-id>`))
  return agent === undefined
    ? undefined
    : `<task-notification>\n<task-id>${agent.id}</task-id>\n<status>running</status>\n<summary>Agent "${agent.description ?? agent.id}" goes on with its work after this session's move. Its report will come; nothing is to be done.</summary>\n</task-notification>`
}

/**
 * Whether what an agent hands over only says that it waits, as it did before: said when its turn is ended for it, it would
 * start a turn of its parent, which waits too.
 */
export const isWaitWord = (agentId: string, text: string) => gating.gate?.kind === 'gated' && gating.gate.phase === 'reviving' && gating.parked.has(agentId) && text.startsWith(NOT_REPORTED)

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

/** The report of an agent that goes on under main for a parent the engine could not name: written where its stand-in waits for it. */
export async function takeReport($: EngineInterface, agentId: string, status: string, text: string): Promise<boolean> {
  const gate = gating.gate
  const parent = gate?.kind === 'gated' ? (gate.revival.agents[agentId]?.detour ?? gating.detours.get(agentId)) : undefined
  if (gate?.kind !== 'gated' || parent === undefined || text.startsWith(NOT_REPORTED)) {
    return false
  }
  const about = gate.plan?.agents.find((a) => a.id === agentId)
  const report = { status, task: agentId, summary: `Agent "${about?.description ?? agentId}" ${status === 'completed' ? 'finished' : status}`, result: text }
  if (gate.revival.commands[`report-${agentId}`]?.id !== undefined) {
    await $.fs.write(`${gate.dir}/reports/${agentId}.json`, JSON.stringify(report))
  } else {
    const r = await $.session.send({ to: { agentId: parent }, text: `${report.summary}. Its report:\n${text}` })
    if (!r.isDelivered) {
      return false
    }
  }
  // Its next report, should somebody start it again, is main's or whoever's asked for it.
  const fate = gate.revival.agents[agentId]
  if (fate !== undefined) {
    delete fate.detour
  }
  gating.detours.delete(agentId)
  await keep($, gate)
  return true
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

