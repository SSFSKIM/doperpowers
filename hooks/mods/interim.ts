import type { AgentInfo, EngineInterface, On, SessionMessage } from 'claude-code'

/**
 * The note the engine writes into an agent's completion notification when the
 * agent ended its turn with background work of its own still running (a
 * shell, monitor or workflow). The same task-id notifies again when that work
 * wakes it.
 */
export const INTERIM_NOTE = 'This agent stopped with background work of its own still running.'

/**
 * The result the engine writes in place of the agent's own words while the
 * report waits on that work and will come through SubagentHandback: written
 * only for a run under the hand-back contract (auto mode), and only for a run
 * that ended with its own background work still running, so it is the mark of
 * an interim report wherever it is read, `agent.report` included.
 */
export const WAITING = 'This agent has not reported yet: it is waiting on its own background work and will deliver its report through SubagentHandback when that finishes.'

const INTERIM_NOTE_IN_FULL = `${INTERIM_NOTE} It may resume on its own when that work completes or reports, and the same task-id notifies again if it does; the result below may be interim.`

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const line = (tag: string) => `(?:\\n<${tag}>[^<\\n]*</${tag}>)`

/**
 * The whole of an interim notification as the engine builds it, and nothing
 * else: its header lines, the interim note alone, one result, and the usage
 * and worktree lines. The result is the agent's text, so it may hold any
 * character but its own closing tag; every other value the engine escapes or
 * writes itself holds no `<`, so a second notification, an extra element (a
 * review's warning), a clause appended to the note, or text before or after
 * the envelope makes the text something else.
 */
const ENVELOPE = new RegExp([
  '^<task-notification>',
  '\\n<task-id>(?<taskId>[^<\\n]*)</task-id>',
  `${line('tool-use-id')}?`,
  `${line('task-type')}?`,
  '(?:\\n<output-file>(?<outputFile>[^<\\n]*)</output-file>)?',
  '\\n<status>completed</status>',
  '(?:\\n<summary>(?<summary>[^<\\n]*)</summary>)?',
  `\\n<note>${escape(INTERIM_NOTE_IN_FULL)}</note>`,
  '\\n<result>(?<result>(?:(?!</result>)[\\s\\S])*)</result>',
  '(?:\\n<usage><subagent_tokens>\\d+</subagent_tokens><tool_uses>\\d+</tool_uses><duration_ms>\\d+</duration_ms></usage>)?',
  '(?:\\n(?<worktree><worktree><worktreePath>[^<\\n]*</worktreePath>(?:<worktreeBranch>[^<\\n]*</worktreeBranch>)?</worktree>))?',
  '\\n</task-notification>$',
].join(''))

export type Interim = {
  taskId: string
  /** The engine's summary line (`Agent "<description>" is waiting ...`). */
  summary?: string
  /** What the agent wrote, or the engine's placeholder; trimmed. */
  result: string
  /** The `<worktree>` element as written: where an isolated agent's work lives. */
  worktree?: string
  /** The agent's `.output`, a link to its transcript, where a clipped text is whole. */
  outputFile?: string
}

/** Reads an interim notification; anything else, the final one among them, is not one. */
export function readInterim(text: string): Interim | undefined {
  const groups = ENVELOPE.exec(text.trim())?.groups
  if (groups?.taskId === undefined || groups.result === undefined) {
    return undefined
  }
  return {
    taskId: groups.taskId,
    ...(groups.summary !== undefined && { summary: groups.summary }),
    result: groups.result.trim(),
    ...(groups.worktree !== undefined && { worktree: groups.worktree }),
    ...(groups.outputFile !== undefined && { outputFile: groups.outputFile }),
  }
}

/** Whether a report or result says nothing an agent wrote: the placeholder, or nothing at all. */
export const isEmpty = (text: string) => text.trim() === WAITING || text.trim() === ''

/** A parked agent the main session was not woken for: where its work lives, read beside the next prompt. */
export type Parked = { label: string; worktree?: string; outputFile?: string }

/** The context block the main session reads beside its next prompt: each parked agent and where its work lives. */
export function parkedContext(entries: ReadonlyMap<string, Parked>): string {
  return [
    'Not woken for these agents: each parked on its own background work without a report yet, and reports when that work ends.',
    ...[...entries].map(([id, { label, worktree, outputFile }]) =>
      `- ${label} (${id})${worktree !== undefined ? `, working in ${worktree}` : ''}${outputFile !== undefined ? `, transcript ${outputFile}` : ''}`),
  ].join('\n')
}

/** Parked agents whose worktree the main session has not been told of yet. */
const parked = new Map<string, Parked>()

/**
 * A parked text the main conversation rested on: whose, a fingerprint of the
 * text to find its row by, and how many times that text rested under this
 * obligation (absent: once), so a compaction can find the first of its rows.
 */
export type UnreadPark = { taskId: string; label: string; print: string; copies?: number }

/** What the main conversation owes itself a read of: since when (moved on by each nudge), and whose parked texts. */
export type Unread = { since: number; parks: UnreadPark[] }

declare module 'claude-code' {
  interface PluginState {
    doperpowers: { interimUnread: Unread | null }
  }
}

const UNREAD = { plugin: 'doperpowers', key: 'interimUnread' } as const

/** How long a parked text may wait unread in the main conversation before a prompt wakes it. */
export const NUDGE_AFTER_MS = 10 * 60_000

const NUDGE_TICK_MS = 60_000

/** How long after its report an agent is not counted as running: its status flips 100 to 300 ms after the hook. */
const REPORTED_MS = 2_000

/** How many of main's newest rows are read back to its last answer. */
const TAIL = 40

const PARKS_KEPT = 32

/** A sminos delivery's receipt (sminos/hooks/mods/bridge-receipts.tsx): the bridge counts it admitted once a request carries it. */
const RECEIPT = /\[sminos receipt [0-9a-f]{24}\.[0-9a-f]{16} attempt [1-9]/

const NUDGE_LEAD = 'Reports of agents parked on their own background work have waited unread above'

/** A short fingerprint of a parked text, to find its row again; not the text. */
export function fingerprint(text: string): string {
  let hash = 0x811c9dc5
  for (let i = 0; i < text.length; i++) {
    hash = Math.imul(hash ^ text.charCodeAt(i), 0x01000193) >>> 0
  }
  return `${text.length}:${hash.toString(16)}`
}

const labelOf = (interim: Interim) => /^Agent ("[^"]*")/.exec(interim.summary ?? '')?.[1] ?? 'An agent'

/**
 * Whether an agent of the session, other than `except` and any whose report
 * was seen in the last `REPORTED_MS`, still runs: a turn under way or one
 * still to start. Teammates and agents a plugin spawned (a sminos manager
 * fork, whose answer never enters main) do not count.
 */
export function hasRunner(agents: readonly AgentInfo[], except: string, reported: ReadonlyMap<string, number>, now: number): boolean {
  return agents.some((agent) => agent.kind === 'local_agent' && agent.spawnedBy === undefined && agent.id !== except
    && (agent.status === 'running' || agent.status === 'pending') && !(now - (reported.get(agent.id) ?? -Infinity) < REPORTED_MS))
}

/** The rows after the newest answer among `rows`; undefined when there is none in reach or they could not be read. */
export function sinceAnswer(rows: unknown): SessionMessage[] | undefined {
  if (!Array.isArray(rows)) {
    return undefined
  }
  const read = rows as SessionMessage[]
  for (let i = read.length - 1; i >= 0; i--) {
    if (read[i]?.role === 'assistant') {
      return read.slice(i + 1)
    }
  }
  return undefined
}

/** The prompt that wakes the main conversation for parked texts it has not read for `waitedMs`. */
export function nudgeText(parks: readonly UnreadPark[], waitedMs = NUDGE_AFTER_MS): string {
  const named = [...new Set(parks.map((park) => `${park.label} (${park.taskId})`))]
  return `${NUDGE_LEAD} for ${Math.max(1, Math.round(waitedMs / 60_000))} minutes or more: ${named.join(', ')}. You were not woken for them while other agents still ran; each of these agents is still running, and its text may be its report.`
}

/** The main turn begun by one parked text, from its `turn.start` to its first request. */
let wake: { turnId: string; interim: Interim } | undefined

/** Agents whose report passed this module's `agent.report` hook, and when. */
const reported = new Map<string, number>()

/** Whether main may rest: an interactive session, or the live check's headless one. */
let isResting = false
let nudgeAfterMs = NUDGE_AFTER_MS
let isNudging = false

export function resetInterim() {
  parked.clear()
  reported.clear()
  wake = undefined
  isResting = false
  nudgeAfterMs = NUDGE_AFTER_MS
  isNudging = false
}

/**
 * A compaction's messages with the rows main has not read put back whole, by
 * the engine's handle, in transcript order: every row from the first unread
 * one on (a rested notification and whatever rode its turn in, a sminos ask's
 * answer among them). The unread rows begin after the last answer before the
 * earliest owed notification, not after the last answer: a row reads as an
 * answer when a plugin built it with no model read (sminos's Read of an
 * attachment), and a read clears the obligation, so none came after an owed
 * notification. An owed notification is found by counting its copies back
 * from the end, as many as rested, so an older one with the same words, read
 * long ago, does not pull the span back. A tool result in the span keeps its
 * call: the span reaches back to the answer row that made it. `owed` is undefined when it could not be read: the span is then what follows
 * the last answer. A row core kept stays where core put it; a missing one goes
 * before the first kept row that came after it.
 */
export function keepUnread(before: readonly SessionMessage[], after: readonly SessionMessage[], owed: Unread | undefined): SessionMessage[] {
  const at = new Map<string, number>()
  before.forEach((row, i) => row.handle !== undefined && at.set(row.handle, i))
  let first = before.length
  for (const park of owed?.parks ?? []) {
    const copies: number[] = []
    before.forEach((row, i) => {
      const interim = row.role === 'user' ? readInterim(row.text) : undefined
      if (interim !== undefined && interim.taskId === park.taskId && fingerprint(interim.result) === park.print) copies.push(i)
    })
    const i = copies[Math.max(0, copies.length - (park.copies ?? 1))]
    first = i === undefined ? first : Math.min(first, i)
  }
  let start = before.slice(0, first).findLastIndex((row) => row.role === 'assistant') + 1
  for (;;) {
    const answered = new Set(before.slice(start).flatMap((row) => (row.toolResults ?? []).map((result) => result.tool_use_id)))
    const caller = before.findIndex((row, i) => i < start && row.toolUses.some((use) => answered.has(use.tool_use_id)))
    if (caller < 0) break
    start = caller
  }
  const kept = new Set(after.map((row) => row.handle))
  const missing = before.filter((row, i) => row.handle !== undefined && !kept.has(row.handle) && i >= start)
  const merged = [...after]
  for (const row of missing) {
    const from = at.get(row.handle as string) as number
    const place = merged.findIndex((other) => other.handle !== undefined && (at.get(other.handle) ?? -1) > from)
    merged.splice(place < 0 ? merged.length : place, 0, row)
  }
  return merged
}

const errorText = (error: unknown) => (error instanceof Error ? error.message : String(error))

function log($: EngineInterface, text: string) {
  $.ui.log(`interim: ${text}`, { to: 'debug' })
}

/**
 * Whether the placeholder of `reporter` may be absorbed: another agent runs,
 * or main owes no read. From a notification (`isNotice`), whose text alone
 * cannot say who wrote it, the reporter must also be listed and no fork: a
 * fork's own words may equal the placeholder.
 */
async function mayAbsorb($: EngineInterface, reporter: string, isNotice = false) {
  try {
    const agents = await $.agent.list()
    if (isNotice && !agents.some((agent) => agent.id === reporter && agent.type !== 'fork')) {
      return false
    }
    if (hasRunner(agents, reporter, reported, Date.now())) {
      return true
    }
    return ((await $.state.get(UNREAD)).value ?? null) === null
  } catch (error) {
    log($, `whether to absorb a placeholder could not be read, so it passes: ${errorText(error)}`)
    return false
  }
}

/** Whether main's turn begun by `interim` may rest; when it may, the read it owes is recorded first. */
async function mayRest($: EngineInterface, interim: Interim) {
  if (!isResting) {
    return false
  }
  try {
    const rows = sinceAnswer(await $.session.messages({ last: TAIL }))
    if (rows === undefined || rows.some((row) => RECEIPT.test(row.text))) {
      return false
    }
    if (!hasRunner(await $.agent.list(), interim.taskId, reported, Date.now())) {
      return false
    }
    const held = await $.state.get(UNREAD)
    const park = { taskId: interim.taskId, label: labelOf(interim), print: fingerprint(interim.result) }
    const same = (held.value?.parks ?? []).find((p) => p.taskId === park.taskId && p.print === park.print)
    const parks = [...(held.value?.parks ?? []).filter((p) => p !== same), same === undefined ? park : { ...park, copies: (same.copies ?? 1) + 1 }]
    // Full: this request reads the whole backlog rather than one record being dropped.
    if (parks.length > PARKS_KEPT) {
      return false
    }
    const written = await $.state.set(UNREAD, { since: held.value?.since ?? Date.now(), parks }, { ifVersion: held.version, lasts: 'transcript' })
    return written.isSet
  } catch (error) {
    log($, `the rest could not be decided, so the model runs: ${errorText(error)}`)
    return false
  }
}

async function tick($: EngineInterface) {
  if (isNudging) {
    return
  }
  const held = await $.state.get(UNREAD)
  const owed = held.value ?? null
  const now = Date.now()
  if (owed === null || now - owed.since < nudgeAfterMs) {
    return
  }
  // Moved on first: a nudge that leads to no read is repeated a whole wait later, never every tick.
  if (!(await $.state.set(UNREAD, { ...owed, since: now }, { ifVersion: held.version, lasts: 'transcript' })).isSet) {
    return
  }
  isNudging = true
  try {
    const entered = await $.prompt.submit({ text: nudgeText(owed.parks, nudgeAfterMs) })
    if (entered.drop !== undefined) {
      log($, `the nudge did not enter: ${entered.drop}`)
    }
  } finally {
    isNudging = false
  }
}

/**
 * Keeps interim reports (an agent ended its turn while its own background
 * work still runs) from costing the main session model calls, without ever
 * taking or holding what an agent wrote. Design:
 * docs/doperpowers/specs/2026-12-14-interim-rest-design.md; engine facts and
 * limits: hooks/mods/README.md, interim.
 *
 * - `agent.report`, every loop's: the engine's placeholder, which carries
 *   nothing an agent wrote, is consumed, unless main owes itself a read
 *   (`interimUnread`) and no other agent runs: then it passes and wakes main.
 * - `turn.start`, `turn.step`, the main loop of an interactive session: a turn
 *   whose prompt is one interim notification with the agent's text rests (its
 *   first request answered empty, no model call) while another agent runs,
 *   once the read it owes is recorded. The text stays in main's conversation.
 *   A request the model answers meets what was owed when it began.
 * - A tick from `session.start`: what has been owed `NUDGE_AFTER_MS` wakes
 *   main with a prompt naming the parked agents.
 * - `session.compact`, main: the owed notifications are kept whole.
 * - `prompt.submit`, main: a placeholder notification the first hook missed
 *   is dropped by the same rule, its worktree read beside the next prompt; a
 *   nudge that finds nothing owed any more is dropped.
 *
 * Every failure falls back to the model running, as with no filter.
 */
export function registerInterim(on: On) {
  on('session.start', { isInteractive: [true, false] }, async ($, e, next) => {
    const started = await next(e)
    // The live check's knob (tests/mods/live-interim-check.py), in milliseconds: the wait
    // before a nudge, and rests in a headless run too, whose keepalive the check provides.
    const knob = Number((await $.env.get('DOPERPOWERS_INTERIM_TEST').catch(() => undefined)) ?? '')
    nudgeAfterMs = knob > 0 ? knob : NUDGE_AFTER_MS
    isResting = e.isInteractive || knob > 0
    if (isResting) {
      // At once too: a reload stops the old copy's interval, and a read may already be overdue.
      const due = () => void tick($).catch((error: unknown) => log($, `the nudge tick failed: ${errorText(error)}`))
      due()
      $.clock.every(Math.max(1_000, Math.min(NUDGE_TICK_MS, nudgeAfterMs / 4)), due)
    }
    return started
  })

  on('turn.start', { text: /<task-notification>/ }, async (_, e, next) => {
    if (e.agentId === undefined) {
      const interim = readInterim(e.text)
      wake = interim !== undefined && !isEmpty(interim.result) ? { turnId: e.turnId, interim } : undefined
    }
    return next(e)
  })

  on('turn.step', { turnId: /^/ }, async function* ($, e, next) {
    if (e.agentId !== undefined) {
      return yield* next(e)
    }
    const woken = wake?.turnId === e.turnId ? wake.interim : undefined
    if (woken !== undefined) {
      wake = undefined
      if (e.index === 0 && (await mayRest($, woken))) {
        return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn' as const, usage: null }
      }
    }
    // A request the model answers carries every row stored before it: what was owed when it began is read.
    const owed = await $.state.get(UNREAD).catch(() => undefined)
    const answered = yield* next(e)
    if (owed?.value != null && answered.usage !== null) {
      await $.state.set(UNREAD, null, { ifVersion: owed.version, lasts: 'transcript' })
        .catch((error: unknown) => log($, `the read was not recorded: ${errorText(error)}`))
    }
    return answered
  })

  on('session.compact', { trigger: /./ }, async ($, e, next) => {
    if (e.agentId !== undefined) {
      return next(e)
    }
    // Read before core compacts; a read that fails keeps every row after the last answer.
    let owed: Unread | null | undefined
    try {
      owed = (await $.state.get(UNREAD)).value ?? null
    } catch (error) {
      log($, `whether a read is owed could not be read, so the compaction keeps every unread row: ${errorText(error)}`)
    }
    const compacted = await next(e)
    return owed === null || compacted.skip !== undefined ? compacted : { ...compacted, messages: keepUnread(e.messages, compacted.messages, owed) }
  })

  // A fork never hands back, so a fork's text, even one equal to the placeholder, is its own words.
  on('agent.report', { status: ['completed'] }, async ($, e, next) => {
    const now = Date.now()
    for (const [id, at] of reported) if (now - at >= REPORTED_MS) reported.delete(id)
    reported.set(e.agentId, now)
    return e.subagentType !== 'fork' && e.text.trim() === WAITING && (await mayAbsorb($, e.agentId))
      ? { consumed: 'interim report: the agent is parked on its own background work' }
      : next(e)
  })

  on('prompt.submit', { text: /^/ }, async ($, e, next) => {
    if (e.origin.kind === 'task-notification' && e.turnId === undefined) {
      const interim = readInterim(e.text)
      if (interim !== undefined && isEmpty(interim.result) && (await mayAbsorb($, interim.taskId, true))) {
        if (interim.worktree !== undefined) {
          parked.set(interim.taskId, { label: labelOf(interim), worktree: interim.worktree, ...(interim.outputFile !== undefined && { outputFile: interim.outputFile }) })
        }
        return { drop: 'interim agent notification held: its work still runs' }
      }
    }
    if (e.origin.kind === 'plugin' && e.origin.name === 'doperpowers' && e.text.startsWith(NUDGE_LEAD)) {
      const owed = await $.state.get(UNREAD).catch(() => undefined)
      if (owed !== undefined && (owed.value ?? null) === null) {
        return { drop: 'interim nudge: the parked reports were read meanwhile' }
      }
    }
    const taken = [...parked]
    if (taken.length === 0 || e.command !== undefined) {
      return next(e)
    }
    for (const [id] of taken) parked.delete(id)
    const putBack = () => {
      for (const [id, entry] of taken) if (!parked.has(id)) parked.set(id, entry)
    }
    try {
      const entered = await next({ ...e, context: [...(e.context ?? []), parkedContext(new Map(taken))] })
      if (entered.drop !== undefined) putBack()
      return entered
    } catch (error) {
      putBack()
      throw error
    }
  })
}
