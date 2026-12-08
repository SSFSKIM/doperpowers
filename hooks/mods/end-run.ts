import type { On } from 'claude-code'

import { INTERIM_NOTE } from './interim'

/**
 * `mcp__doperpowers__end_run`: a subagent whose work is done retires itself.
 * When the turn it called the tool in ends, the plugin stops the agent with
 * TaskStop on its own id, which ends it and everything it started: its
 * background shells, its monitors, its child agents.
 *
 * Why the agent has to say so: an agent whose turn ends while something it
 * started still runs is held `waiting`, and every time that work ends or
 * reports it runs again. A server or a watch never ends, so neither does the
 * agent. The turn's end alone does not say the agent is done: of 5,711
 * hand-backs read on 2026-12-07, 109 were followed by a wake from the agent's
 * own background work, and about 30% of those carried a result the agent then
 * reported (a CI verdict, a child's finding). The other 70% were a waiter
 * left behind after the work was reported done, whose wake reached no one or
 * resent the same report. Only the agent knows which it is.
 *
 * Why at the turn's end, not inside the call (2.1.339, live-checked): an agent
 * stopped mid-call reads the stop as the user rejecting the call, its report
 * is not delivered, and its child agents keep running; one stopped as its turn
 * ends has delivered its report, and its shells and child agents end with it.
 * The parent can still resume it with a message, under the same id and with
 * its context.
 *
 * The parent's notification of that turn was written before the stop, so it
 * says the agent waits on its own work and may resume; the `prompt.submit`
 * hook below replaces that note, where the notification reaches the main
 * session, with one saying the agent retired. A parent that is itself a
 * subagent reads the engine's note.
 */

export const DESCRIPTION = 'Retires you when this turn ends: you and everything you started (background shells, monitors, agents) are stopped. Call it once your work is done and reported and nothing you started is still producing a result you or your caller need. Your caller can still resume you with a message. With nothing you started still running, skip it.'

export const RETIRED_NOTE = 'This agent retired itself when this turn ended: it and everything it started have stopped, and it will not resume on its own. A message to it resumes it.'

/** Agents that called the tool, until the turn they called it in ends. */
const retiring = new Set<string>()

/** Agents stopped by the tool whose interim notification has not yet been rewritten. */
const retired = new Set<string>()

const NOTE = /<note>([^<]*)<\/note>/
const TASK_ID = /^\s*<task-notification>\n<task-id>([^<\n]*)<\/task-id>/

/**
 * The notification with its interim note replaced by RETIRED_NOTE, when it is
 * one of a retired agent's; otherwise undefined.
 */
export function retiredNotice(text: string, isRetired: (id: string) => boolean): string | undefined {
  const id = TASK_ID.exec(text)?.[1]
  const note = NOTE.exec(text)?.[1]
  if (id === undefined || note === undefined || !note.startsWith(INTERIM_NOTE) || !isRetired(id)) {
    return undefined
  }
  return text.replace(NOTE, `<note>${RETIRED_NOTE}</note>`)
}

export function resetEndRun() {
  retiring.clear()
  retired.clear()
}

export function registerEndRun(on: On) {
  on('session.start', { isInteractive: [true, false] }, async ($, e, next) => {
    await $.tool.register({ name: 'end_run', description: DESCRIPTION, inputSchema: { type: 'object', properties: {} }, isDeferred: false })
    return next(e)
  })

  on('tool.call', { tool: 'mcp__doperpowers__end_run' }, async (_, e) => {
    if (e.agentId === undefined) {
      return { deny: 'end_run is for subagents; the main conversation stops its own background work with TaskStop.' }
    }
    retiring.add(e.agentId)
    return { result: 'You retire when this turn ends. Finish the turn as you would: deliver your report if it is not delivered yet.' }
  })

  on('turn.complete', { agentId: /./ }, async ($, e, next) => {
    const done = await next(e)
    const id = e.agentId
    if (id !== undefined && retiring.delete(id)) {
      // Only a `waiting` agent has anything left to stop; one already ended needs nothing, and a
      // running one is a turn a message started since, which the stop would abort.
      const agent = (await $.agent.list()).find((listed) => listed.id === id)
      if (agent?.status === 'waiting') {
        try {
          const stop = await $.tool.call({ tool: 'TaskStop', task_id: id })
          if (stop.deny === undefined && stop.isError !== true) retired.add(id)
          else $.ui.log(`end_run: TaskStop of ${id} did not stop it: ${stop.deny ?? stop.text}`, { to: 'debug' })
        } catch (error) {
          $.ui.log(`end_run: TaskStop of ${id} failed: ${String(error)}`, { to: 'debug' })
        }
      }
    }
    return done
  })

  on('prompt.submit', { origin: { kind: 'task-notification' }, text: /<task-notification>/ }, async (_, e, next) => {
    const text = retiredNotice(e.text, (id) => retired.has(id))
    if (text === undefined) return next(e)
    retired.delete(TASK_ID.exec(e.text)?.[1] ?? '')
    return next({ ...e, text })
  })
}
