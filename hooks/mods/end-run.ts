import type { EngineInterface, On } from 'claude-code'

/**
 * `mcp__doperpowers__end_run`: a subagent stops the background shells and
 * monitors it started, so that it ends when it reports.
 *
 * A background subagent that hands back its report while a shell or monitor
 * it started still runs is not over: the engine holds it `waiting` until that
 * work ends, then runs it again and notifies its parent once more. A server
 * or a watch never ends, so neither does the agent (2.1.336: a hand-back left
 * beside `sleep 240` kept the agent 244 s and one more turn; the same agent
 * that stopped its shell first ended in 6 s with one notification).
 *
 * The hand-back alone does not say the agent is done with that work: of
 * 1,260 hand-backs read on 2026-12-03, 166 were followed by a wake from the
 * agent's own background work (a shell, a monitor, an agent it started), 146
 * of them by more work. So the agent says so itself, with this tool; nothing
 * is stopped unasked.
 *
 * The tasks are known from the agent's own calls: a Bash call whose record
 * carries `backgroundTaskId` (asked for, Ctrl+B, or moved there by a timeout
 * or the subagent cap) and a Monitor call's `taskId`, kept per agent as the
 * calls answer. The tool stops each with TaskStop; one that already ended
 * answers an error and is dropped, and one whose stop was refused or failed
 * is named to the agent and kept for its next call. A plugin's TaskStop runs as the main
 * session's, and the engine tells a task's owner when another stops it, so
 * the agent reads a notice of each stop; the result says it needs nothing.
 *
 * The engine gives every loop the same tools, so the main conversation sees
 * this one too, and a call from it is refused. The record lives in this
 * module: a reload of the plugin while an agent runs forgets what that agent
 * started before it.
 */

/** A background task one agent started: its id and how to name it to the agent. */
export type Task = { id: string; label: string }

export const DESCRIPTION = 'For a subagent done with the background shells or monitors it started: stops them, since they otherwise keep you running after your final report. Call it just before you hand back; with none running, skip it.'

const owned = new Map<string, Map<string, string>>()

const LABEL_MAX = 80

const clip = (text: string) => {
  const line = text.trim().split('\n')[0] ?? ''
  return line.length > LABEL_MAX ? `${line.slice(0, LABEL_MAX - 1)}…` : line
}

/** The background task a Bash or Monitor call's record started, if any. */
export function startedTask(tool: string, input: Record<string, unknown>, result: unknown): Task | undefined {
  const record = (result ?? {}) as Record<string, unknown>
  if (tool === 'Bash' && typeof record.backgroundTaskId === 'string' && record.backgroundTaskId !== '') {
    return { id: record.backgroundTaskId, label: `\`${clip(String(input.command ?? ''))}\`` }
  }
  if (tool === 'Monitor' && typeof record.taskId === 'string' && record.taskId !== '') {
    return { id: record.taskId, label: `monitor "${clip(String(input.description ?? input.command ?? ''))}"` }
  }
  return undefined
}

/** A task TaskStop did not stop for a reason other than its having ended, with that reason. */
export type Unstopped = Task & { reason: string }

const named = (tasks: readonly Task[]) => tasks.map((t) => `${t.label} (${t.id})`).join('; ')

/** What the agent reads back: what was stopped, what could not be, or that nothing ran. */
export function resultText(stopped: readonly Task[], unstopped: readonly Unstopped[] = []): string {
  const parts = [
    ...(stopped.length > 0 ? [`Stopped ${named(stopped)}. A notice of each stop may follow; it needs nothing from you.`] : []),
    ...unstopped.map((t) => `Could not stop ${t.label} (${t.id}): ${t.reason}`),
  ]
  return parts.length > 0 ? parts.join('\n') : 'Nothing you started is running in the background.'
}

export function resetEndRun() {
  owned.clear()
}

export function registerEndRun(on: On) {
  on('session.start', { isInteractive: [true, false] }, async ($, e, next) => {
    await $.tool.register({ name: 'end_run', description: DESCRIPTION, inputSchema: { type: 'object', properties: {} }, isDeferred: false })
    return next(e)
  })

  on('tool.call', { tool: ['Bash', 'Monitor'] }, async (_, e, next) => {
    const answered = await next(e)
    if (e.agentId === undefined || answered.deny !== undefined || answered.isError === true) {
      return answered
    }
    const task = startedTask(e.tool, e as Record<string, unknown>, answered.result)
    if (task !== undefined) {
      const tasks = owned.get(e.agentId) ?? new Map<string, string>()
      tasks.set(task.id, task.label)
      owned.set(e.agentId, tasks)
    }
    return answered
  })

  on('tool.call', { tool: 'mcp__doperpowers__end_run' }, async ($, e) => {
    if (e.agentId === undefined) {
      return { deny: 'end_run is for subagents; the main conversation stops its own background work with TaskStop.' }
    }
    const tasks = owned.get(e.agentId) ?? new Map<string, string>()
    const asked = [...tasks].map(([id, label]) => ({ id, label }))
    const { stopped, unstopped } = await stopAll($, asked)
    // A task stays recorded only while it may still run: refused or failed, not stopped or ended.
    for (const { id } of asked) {
      if (!unstopped.some((t) => t.id === id)) tasks.delete(id)
    }
    if (tasks.size === 0) owned.delete(e.agentId)
    return { result: resultText(stopped, unstopped) }
  })
}

/**
 * Each task stopped with TaskStop: those it stopped, and those a refusal or a
 * failure left possibly running. An error result is a task that already
 * ended (TaskStop's answer for an id it does not hold) and is neither.
 */
async function stopAll($: EngineInterface, tasks: readonly Task[]): Promise<{ stopped: Task[]; unstopped: Unstopped[] }> {
  const stopped: Task[] = []
  const unstopped: Unstopped[] = []
  await Promise.all(tasks.map(async (task) => {
    try {
      const r = await $.tool.call({ tool: 'TaskStop', task_id: task.id })
      if (r.deny !== undefined) unstopped.push({ ...task, reason: r.deny })
      else if (r.isError !== true) stopped.push(task)
    } catch (error) {
      unstopped.push({ ...task, reason: String(error) })
    }
  }))
  return { stopped, unstopped }
}
