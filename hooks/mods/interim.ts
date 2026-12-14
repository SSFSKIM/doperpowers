import type { On } from 'claude-code'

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

export function resetInterim() {
  parked.clear()
}

/**
 * Keeps the engine's placeholder, an interim report that carries nothing an
 * agent wrote, from waking the loop it reports to. An agent's own text, which
 * can be its real report, always passes as it came: holding it would make
 * this module the text's only keeper across reloads, `/clear` and deliveries
 * it cannot see land (hooks/mods/README.md, interim).
 *
 * At `agent.report`, every loop's: the placeholder is taken. In the main
 * session, at `prompt.submit`: an interim notification that would start a
 * turn and carries only the placeholder is held, its worktree read beside the
 * next prompt that enters.
 */
export function registerInterim(on: On) {
  // A fork never hands back, so a fork's text, even one equal to the placeholder, is its own words.
  on('agent.report', { status: ['completed'] }, async (_, e, next) => e.subagentType !== 'fork' && e.text.trim() === WAITING
    ? { consumed: 'interim report: the agent is parked on its own background work' }
    : next(e))

  on('prompt.submit', { text: /^/ }, async (_, e, next) => {
    if (e.origin.kind === 'task-notification' && e.turnId === undefined) {
      const interim = readInterim(e.text)
      if (interim !== undefined && isEmpty(interim.result)) {
        if (interim.worktree !== undefined) {
          const label = /^Agent ("[^"]*")/.exec(interim.summary ?? '')?.[1] ?? 'An agent'
          parked.set(interim.taskId, { label, worktree: interim.worktree, ...(interim.outputFile !== undefined && { outputFile: interim.outputFile }) })
        }
        return { drop: 'interim agent notification held: its work still runs' }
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
