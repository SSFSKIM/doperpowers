import type { EngineInterface, On } from 'claude-code'

import { startedTask } from './end-run'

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

/**
 * Results that pass as they came. The pointer: a report handed back while the
 * agent's work still runs went to its parent as a message, and when that
 * parent has ended the engine moves the notification to the main session but
 * not the report, so the pointer can be the session's only sign of it. The
 * turn limit: the agent was cut off, which its parent may need to act on.
 */
const PASSING = ['This agent\'s report was delivered to you as a message', 'NOTE: this agent stopped at its']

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

/** Whether a report or result passes as it came (PASSING). */
export const passes = (text: string) => PASSING.some((head) => text.trimStart().startsWith(head))

/** Whether a report or result says nothing an agent wrote: the placeholder, or nothing at all. */
export const isEmpty = (text: string) => text.trim() === WAITING || text.trim() === ''

/**
 * Each held text's bound: outside the contract a held text can be the agent's
 * real report, so it is kept nearly whole (the engine reads 100,000
 * characters of context before it cuts to a head and a path), and a clipped
 * one names where the rest is when that is known.
 */
const TEXT_MAX = 20_000
const TEXTS_KEPT = 3

/** What one agent wrote while parked, held back: the newest last, repeats collapsed, clipped. */
export type Held = { label: string; texts: string[]; worktree?: string; outputFile?: string }

/**
 * Adds a text to an agent's held entry, keeping the newest few distinct ones.
 * `max` bounds a text bound for the main session's context; a text bound for
 * a subagent parent's report, or a final report, is held whole (Infinity).
 */
export function hold(store: Map<string, Held>, agentId: string, label: string, text: string, worktree?: string, outputFile?: string, max = TEXT_MAX) {
  const entry = store.get(agentId) ?? { label, texts: [] }
  entry.label = label
  if (worktree !== undefined) entry.worktree = worktree
  if (outputFile !== undefined) entry.outputFile = outputFile
  const whole = text.trim()
  const clipped = whole.length > max
    ? `${whole.slice(0, max)}… [clipped at ${max} of ${whole.length} characters${outputFile !== undefined ? `; the whole text is in the agent's transcript, ${outputFile}` : ''}]`
    : whole
  if (clipped !== '') {
    entry.texts = [...entry.texts.filter((t) => t !== clipped), clipped].slice(-TEXTS_KEPT)
  }
  store.set(agentId, entry)
}

const quoted = (texts: readonly string[]) => texts.map((t) => `"${t}"`).join('\n')

/** The context block the main session reads beside its next prompt: each held agent, its newest text first. */
export function heldContext(entries: ReadonlyMap<string, Held>): string {
  const lines = [...entries].map(([id, { label, texts, worktree, outputFile }]) => {
    const [latest, ...earlier] = [...texts].reverse()
    return [
      `- ${label} (${id})${worktree !== undefined ? `, working in ${worktree}` : ''}${outputFile !== undefined ? `, transcript ${outputFile}` : ''}: ${latest === undefined ? 'parked' : `"${latest}"`}`,
      ...(earlier.length > 0 ? [`  earlier: ${earlier.map((t) => `"${t}"`).join(' ')}`] : []),
    ].join('\n')
  })
  return [
    'Held back so they would not wake you: what these agents wrote when they parked on their own background work. Each reports again when that work ends.',
    ...lines,
  ].join('\n')
}

/** What heads an agent's next report to its parent when texts of its were held. */
export function heldPrefix(entry: Held | undefined): string {
  return entry === undefined || entry.texts.length === 0
    ? ''
    : `[While parked on its own background work, this agent also wrote (held back so it would not wake you):]\n${quoted(entry.texts)}\n\n`
}

const NOTICE = /<task-notification>[\s\S]*?<\/task-notification>/g
// Only a task that ended carries a status (completed, failed, killed, stopped by TaskStop); a monitor's events carry none.
const ENDED = /<status>[^<\n]+<\/status>/

const texts = (content: unknown): string[] => typeof content === 'string'
  ? [content]
  : Array.isArray(content)
    ? content.flatMap((block) => block?.type === 'text' && typeof block.text === 'string'
      ? [block.text as string]
      : block?.type === 'tool_result'
        ? texts(block.content)
        : [])
    : []

/**
 * The background tasks a conversation was told have ended: every task id of a
 * notification with a terminal status, in a user message's text or folded
 * into a tool result. A monitor's events carry no status and end nothing.
 */
export function endedTasks(messages: readonly { role: string; content: unknown }[]): Set<string> {
  const ended = new Set<string>()
  for (const { role, content } of messages) {
    if (role !== 'user') continue
    for (const text of texts(content)) {
      for (const [notice] of text.matchAll(NOTICE)) {
        const id = /<task-id>([^<\n]*)<\/task-id>/.exec(notice)?.[1]
        if (id !== undefined && ENDED.test(notice)) ended.add(id)
      }
    }
  }
  return ended
}

/** Background shells and monitors each subagent started, while they may still run. */
const live = new Map<string, Set<string>>()
/** Texts held from the main session, delivered as context with its next prompt. */
const heldMain = new Map<string, Held>()
/** Texts held from a subagent parent, prepended to the agent's next report. */
const heldReport = new Map<string, Held>()
/** Turns each agent started, so a check can tell an agent that ran again since its report. */
const turns = new Map<string, number>()

/** `isDelivering` while settle's send is in flight, which a report passing meanwhile leaves alone; `attempts`, failed deliveries. */
type Pending = { agentId: string; parent: string; label: string; type: string; text: string; at: number; turns: number; isDelivering?: boolean; attempts?: number }
/** Reports consumed while their agent's state settles: interim if it waits, final if it ended. */
const pending: Pending[] = []

const SETTLE_MS = 1500
const CHECK_MS = 500
const UNSETTLED_MS = 30_000
/** Deliveries tried before a report is given up, each a tick apart. */
const DELIVERY_TRIES = 20
const ENDED_STATUSES = ['completed', 'failed', 'killed']

export function resetInterim() {
  live.clear()
  heldMain.clear()
  heldReport.clear()
  turns.clear()
  pending.splice(0)
  isChecking = false
  isSettling = false
}

let isChecking = false
/** A settle in flight: ticks do not wait on it, so the next one skips. */
let isSettling = false

/** Takes a report out of pending if it is still there; false when something else took it. */
function unpend(report: Pending): boolean {
  const at = pending.indexOf(report)
  if (at < 0) return false
  pending.splice(at, 1)
  return true
}

/**
 * Whether the agent's own background work still runs, as far as its calls
 * and its conversation tell: a shell or monitor it started whose end it was
 * not told of. A conversation that cannot be read leaves the record as is.
 */
async function isParked($: EngineInterface, agentId: string): Promise<boolean> {
  const tasks = live.get(agentId)
  if (tasks === undefined || tasks.size === 0) return false
  const messages = await $.session.messages({ agentId, as: 'api' })
  if (Array.isArray(messages)) {
    for (const id of endedTasks(messages)) tasks.delete(id)
  }
  return tasks.size > 0
}

/**
 * Whether an agent's text can be interim, which is the case outside the
 * hand-back contract: any agent's where the mode runs no review (`off`), and
 * a fork's in auto mode too, since a fork never hands back and parks with its
 * own words. Under the contract (auto mode, any other agent) an interim is the
 * placeholder, so a text is the agent's report. A fork's text the review
 * flagged or could not judge passes, since its warning goes only with a text
 * the engine delivers.
 */
export const isOutsideContract = (subagentType: string, review: string | undefined) =>
  review === 'off' || (subagentType === 'fork' && (review === 'cleared' || review === 'none'))

/**
 * Whether a parent has work to wait on besides the reporting agent: another
 * agent of its own still live, or a shell or monitor it started. A consume
 * that leaves a parent waiting on nothing ends it (the engine's remarks on
 * `agent.report`), so a final report taken by mistake (isParked misread a
 * shell as live) would cut the parent's run short. A fork is taken only when
 * this holds; other agents outside the contract carry that exposure from
 * before (docs/doperpowers/TECH-DEBT.md).
 */
async function hasOtherWork($: EngineInterface, parent: string, agentId: string, agents: readonly { id: string; status: string; parentId?: string }[]): Promise<boolean> {
  return agents.some((a) => a.parentId === parent && a.id !== agentId && !ENDED_STATUSES.includes(a.status)) || await isParked($, parent)
}

/** The text a report taken by mistake is delivered with, once its agent turned out to have ended. */
export function finalText(report: Pick<Pending, 'agentId' | 'label' | 'type' | 'text'>, prefix: string): string {
  return [
    `[The report of agent ${report.label} (${report.agentId}, ${report.type}), which has ended. The interim filter held it for a moment to see whether the agent was parked on its own background work.]`,
    '',
    `${prefix}${report.text || '(no output)'}`,
  ].join('\n')
}

/**
 * A report that passes, headed by what its agent wrote while parked: what is
 * held for it, and what is still settling, which this report shows was
 * interim (the agent ran again).
 */
function prefixed<R extends { text?: string; consumed?: string }>(agentId: string, reviewed: R): R {
  if (reviewed.consumed !== undefined || reviewed.text === undefined) return reviewed
  for (const report of pending.filter((p) => p.agentId === agentId && p.isDelivering !== true)) {
    if (unpend(report)) hold(heldReport, agentId, report.label, report.text, undefined, undefined, Infinity)
  }
  const prefix = heldPrefix(heldReport.get(agentId))
  heldReport.delete(agentId)
  return prefix === '' ? reviewed : { ...reviewed, text: `${prefix}${reviewed.text}` }
}

/**
 * Settles each consumed report once its agent's state shows what it was:
 * `waiting`, or running again since, is a parked agent, whose text is held for
 * its next report; ended (with no later report having carried the text), or
 * still unsettled past UNSETTLED_MS, is delivered to its parent while that
 * lives, else to the main session.
 */
async function settle($: EngineInterface) {
  if (pending.length === 0 || isSettling) return
  isSettling = true
  try {
    const now = await $.clock.now()
    const agents = await $.agent.list()
    for (const report of [...pending]) {
      if (now - report.at < SETTLE_MS || !pending.includes(report)) continue
      const status = agents.find((a) => a.id === report.agentId)?.status
      // Ended with the text still here: no later report of the agent carried it (prefixed), so it goes now.
      const isFinal = status === undefined || ENDED_STATUSES.includes(status)
      const isParkedNow = !isFinal && (status === 'waiting' || (turns.get(report.agentId) ?? 0) > report.turns)
      if (!isParkedNow && !isFinal && now - report.at <= UNSETTLED_MS) continue
      if (isParkedNow) {
        if (unpend(report)) hold(heldReport, report.agentId, report.label, report.text, undefined, undefined, Infinity)
        continue
      }
      await deliver($, report, agents)
    }
  } finally {
    isSettling = false
  }
}

/**
 * Delivers a report its agent turned out to have ended with: to its parent
 * while that lives, else to the main session. The report leaves pending, and
 * what was held for its agent goes with it, only once a delivery took; a
 * failed one leaves both for the next tick, up to DELIVERY_TRIES.
 */
async function deliver($: EngineInterface, report: Pending, agents: readonly { id: string; status: string }[]) {
  const held = heldReport.get(report.agentId)
  heldReport.delete(report.agentId)
  report.isDelivering = true
  let why: string | undefined
  let isToMain = false
  const text = finalText(report, heldPrefix(held))
  try {
    const parent = agents.find((a) => a.id === report.parent)
    const sent = parent !== undefined && !ENDED_STATUSES.includes(parent.status)
      ? await $.session.send({ to: { agentId: report.parent }, text })
      : { isDelivered: false as const, reason: 'its parent has ended' }
    if (!sent.isDelivered) {
      isToMain = true
      const entered = await $.prompt.submit({ text, wait: false })
      if (entered.drop !== undefined) why = `${sent.reason}; the main session refused it: ${entered.drop}`
    }
  } catch (error) {
    why = String(error)
  } finally {
    report.isDelivering = false
  }
  if (why === undefined) {
    unpend(report)
    live.delete(report.agentId)
    return
  }
  // Put back what was held, ahead of anything held for the agent since.
  if (held !== undefined) {
    for (const text of [...held.texts].reverse()) {
      const now = heldReport.get(report.agentId)
      if (now === undefined) heldReport.set(report.agentId, { ...held, texts: [text] })
      else if (!now.texts.includes(text)) now.texts.unshift(text)
    }
  }
  report.attempts = (report.attempts ?? 0) + 1
  $.ui.log(`interim: delivering ${report.agentId}'s report failed (${why}); attempt ${report.attempts} of ${DELIVERY_TRIES}`, { to: 'debug' })
  if (report.attempts < DELIVERY_TRIES || !unpend(report)) return
  heldReport.delete(report.agentId)
  if (isToMain) {
    // The main session refuses prompts while a Stop stands, until the person types: the report rides in with that prompt.
    hold(heldMain, report.agentId, report.label, text, undefined, undefined, Infinity)
    return
  }
  $.ui.log(`interim: could not deliver the report of agent ${report.label} (${report.agentId}) to its parent (${why}). It read:\n${text}`, { to: 'transcript' })
}

/**
 * Keeps an agent's interim report from waking the loop it reports to, and
 * keeps what the agent wrote for later.
 *
 * At `agent.report`, every loop's: the engine's placeholder is taken, since
 * it marks an interim report and carries nothing. Outside the hand-back
 * contract (isOutsideContract), an agent's own text going to a subagent
 * parent, from an agent whose shell or monitor still runs, is taken too and
 * settled once the agent's state shows what it was (settle).
 * In the main session, at `prompt.submit`: an interim notification that would
 * start a turn is held, its text read beside the next prompt that enters.
 * Whatever an agent wrote while parked reaches its parent at the latest at
 * the head of the agent's next report. Every check that errs lets the report
 * through as it came.
 */
export function registerInterim(on: On) {
  on('session.start', { isInteractive: [true, false] }, async ($, e, next) => {
    if (!isChecking) {
      isChecking = true
      $.clock.every(CHECK_MS, () => {
        settle($).catch((error: unknown) => $.ui.log(`interim: settling held reports failed (${String(error)})`, { to: 'debug' }))
      })
    }
    return next(e)
  })

  on('turn.start', { turnId: /./ }, (_, e, next) => {
    if (e.agentId !== undefined) turns.set(e.agentId, (turns.get(e.agentId) ?? 0) + 1)
    return next(e)
  })

  on('tool.call', { tool: ['Bash', 'Monitor'] }, async (_, e, next) => {
    const answered = await next(e)
    if (e.agentId === undefined || answered.deny !== undefined || answered.isError === true) {
      return answered
    }
    const task = startedTask(e.tool, e as Record<string, unknown>, answered.result)
    if (task !== undefined) {
      live.set(e.agentId, (live.get(e.agentId) ?? new Set<string>()).add(task.id))
    }
    return answered
  })

  on('agent.report', { status: ['completed', 'failed', 'stopped'] }, async ($, e, next) => {
    if (e.status !== 'completed') {
      return prefixed(e.agentId, await next(e))
    }
    if (e.text.trim() === WAITING) {
      return { consumed: 'interim report: the agent is parked on its own background work' }
    }
    let isTaking = false
    let label = e.agentId
    try {
      // Only while settle runs (it starts at session.start, which a reload into a running session misses): a taken report it never settles would be lost.
      if (isChecking && e.parentAgentId !== undefined && (e.copiedTo ?? []).length === 0 && !passes(e.text) && e.text.trim() !== '') {
        const agents = await $.agent.list()
        const parent = agents.find((a) => a.id === e.parentAgentId)
        label = agents.find((a) => a.id === e.agentId)?.description ?? label
        isTaking = parent !== undefined && !ENDED_STATUSES.includes(parent.status) && await isParked($, e.agentId)
          && (e.subagentType !== 'fork' || await hasOtherWork($, parent.id, e.agentId, agents))
      }
    } catch (error) {
      $.ui.log(`interim: a check failed (${String(error)}); the report passes`, { to: 'debug' })
    }
    const reviewed = await next(e)
    if (reviewed.consumed !== undefined) {
      return reviewed
    }
    if (isTaking && isOutsideContract(e.subagentType, reviewed.review)) {
      pending.push({
        agentId: e.agentId,
        parent: e.parentAgentId as string,
        label: `"${label}"`,
        type: e.subagentType,
        text: reviewed.text,
        at: await $.clock.now(),
        turns: turns.get(e.agentId) ?? 0,
      })
      return { consumed: 'interim report held: the agent\'s own background work may still run' }
    }
    return prefixed(e.agentId, reviewed)
  })

  on('prompt.submit', { text: /^/ }, async ($, e, next) => {
    if (e.origin.kind === 'task-notification' && e.turnId === undefined) {
      const interim = readInterim(e.text)
      if (interim !== undefined && !passes(interim.result)) {
        const label = /^Agent ("[^"]*")/.exec(interim.summary ?? '')?.[1] ?? 'An agent'
        if (!isEmpty(interim.result) || interim.worktree !== undefined) {
          hold(heldMain, interim.taskId, label, isEmpty(interim.result) ? '' : interim.result, interim.worktree, interim.outputFile)
        }
        return { drop: 'interim agent notification held: its work still runs' }
      }
    }
    const taken = [...heldMain]
    if (taken.length === 0 || e.command !== undefined) {
      return next(e)
    }
    for (const [id] of taken) heldMain.delete(id)
    const putBack = () => {
      for (const [id, entry] of taken) if (!heldMain.has(id)) heldMain.set(id, entry)
    }
    try {
      const entered = await next({ ...e, context: [...(e.context ?? []), heldContext(new Map(taken))] })
      if (entered.drop !== undefined) putBack()
      return entered
    } catch (error) {
      putBack()
      throw error
    }
  })
}
