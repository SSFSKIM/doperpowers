import type { EngineInterface, On } from 'claude-code'

/**
 * `mcp__doperpowers__workflow`: a subagent's Workflow call, run by the main
 * conversation.
 *
 * The engine gives no subagent the Workflow tool, and refuses Workflow from a
 * plugin's `$.tool.call` and `$.agent.call` (2.1.339), so only the main
 * conversation's model can start a run. This tool, offered to subagents
 * alone, carries Workflow's own schema and description. A call is kept as a
 * pending request, and the main conversation is told, by a prompt that enters
 * its running turn or starts the next, to call Workflow with
 * `{ description: "relay:<id>" }` (`description` is a parameter Workflow
 * ignores). This module's `tool.call` hook on that main-conversation call puts
 * the subagent's own arguments in its place, so the run is exactly what the
 * subagent asked for, whatever else the main model wrote. The launch's
 * answer goes back to main with a note that the run is the subagent's; the
 * run's completion notification, known by its task id, is taken from main's
 * queue and becomes the subagent's tool result.
 *
 * The run is main's: its agents work under main's permission mode and in
 * main's directory, which is why the read-only agent definitions withhold the
 * tool. The subagent's call waits for the run to end; a call that is cut
 * withdraws a request main has not started and stops a run it has. The wait
 * is spent in short `$.process.run` sleeps (waitOut): a hook's own time is
 * bounded by the engine's 10 s budget, and only `next` and `$` calls stop
 * that clock, so a hook awaiting a plain promise is dropped at 10 s. The
 * record lives in this module: a reload while a request is open forgets it,
 * and that run's notification then reaches main as any other.
 */

export const TOOL = 'mcp__doperpowers__workflow'

const RELAY = /^relay:(?<id>[a-z0-9]+-\d+)$/

/** Workflow's input schema (2.1.339), with its parameter descriptions. */
export const INPUT_SCHEMA = {
  type: 'object',
  properties: {
    script: { type: 'string', description: 'Self-contained workflow script. Must begin with `export const meta = { name, description, phases }` (pure literal, no computed values) followed by the script body using agent()/parallel()/pipeline()/phase().' },
    name: { type: 'string', description: 'Name of a predefined workflow (built-in or from .claude/workflows/). Resolves to a self-contained script.' },
    description: { type: 'string', description: "Ignored — set the workflow description in the script's `meta` block." },
    title: { type: 'string', description: "Ignored — set the workflow title in the script's `meta` block." },
    args: { description: 'Optional input value exposed to the script as the global `args`, verbatim. Pass arrays/objects as actual JSON values, NOT as a JSON-encoded string — a stringified list breaks `args.filter`/`args.map` in the script. Use for parameterized named workflows (e.g. a research question).' },
    scriptPath: { type: 'string', description: 'Path to a workflow script file on disk. Every Workflow invocation persists its script under the session directory and returns the path in the tool result. To iterate, edit that file with Write/Edit and re-invoke Workflow with the same `scriptPath` instead of re-sending the full script. Takes precedence over `script` and `name`.' },
    resumeFromRunId: { type: 'string', description: 'Run ID of a prior Workflow invocation to resume from. The cache is positional: agent() calls replay from cache up to the first call that failed, no longer matches the earlier run (edited, added, removed or reordered) or never started in it; that call and every call after it run again, even when their own (prompt, opts) are unchanged. A call a usage limit refused, or one still running when the run stopped, usually runs again without ending reuse: finished calls after it still come from cache. Same-session only. Stop the prior run first (TaskStop) before resuming.' },
  },
} as const

const KEYS = Object.keys(INPUT_SCHEMA.properties)

/** What a subagent reads after Workflow's own description: what differs for it. */
export const RELAY_NOTE = '\n\nAs a subagent you start the run through the main conversation, which runs it under its own permission mode and in its own working directory: pass absolute paths (a named workflow\'s `repo` argument, say) for work in yours. This call returns when the run ends, with its result; no notification follows.'

/** The prompt that asks the main conversation to start one subagent's run. */
export function mainPrompt(id: string, agent: string): string {
  return `A subagent (${agent}) asked for a Workflow run, which only you can start. Call Workflow (load it with ToolSearch first if it is deferred) with exactly {"description": "relay:${id}"}: this plugin puts the subagent's own arguments in its place and hands the run's result back to that subagent. Nothing else is asked of you.`
}

/** The subagent's own Workflow arguments: the schema's keys alone. */
export function workflowArgs(e: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(KEYS.filter((k) => e[k] !== undefined).map((k) => [k, e[k]]))
}

/** The task id of a task notification, if the text is one. */
export function notificationTaskId(text: string): string | undefined {
  return /^\s*<task-notification>\s*<task-id>([^<\n]+)<\/task-id>/.exec(text)?.[1]
}

type Outcome = { result: string } | { deny: string }

type Request = {
  args: Record<string, unknown>
  settle: (outcome: Outcome) => void
  /** Main's Workflow call has taken it: a second call with its marker is refused. */
  claimed?: true
  /** The subagent's call ended while main's launch was under way: the run is stopped as it starts. */
  cancelled?: true
  taskId?: string
}

const requests = new Map<string, Request>()
const byTask = new Map<string, string>()
/** Each agent spawned since the module loaded: whether it runs in the background, and its parent agent. */
const spawned = new Map<string, { background: boolean; parent?: string }>()
/**
 * The prompts for main waiting to be submitted. The host refuses
 * `$.prompt.submit` from a tool.call hook, a timer the hook starts included
 * (it could wait on the turn the hook holds), so a timer started at
 * session.start submits them.
 */
const outbox: { id: string; agent: string }[] = []
const OUTBOX_MS = 500
/** The length of each sleep a waiting call spends, in seconds: how late at most its result is handed over. */
export const NAP_S = 2
/** How long main has to take a request before the subagent is told it did not. */
export const CLAIM_MS = 15 * 60 * 1000
/** This load's own spelling of request ids, so a prompt from before a reload claims nothing new. */
const nonce = Math.random().toString(36).slice(2, 8)
let counter = 0

/** Forgets every request, ending each waiting call; for tests, which share this module. */
export function resetWorkflowRelay() {
  for (const request of requests.values()) request.settle({ deny: 'The relay was reset.' })
  requests.clear()
  byTask.clear()
  spawned.clear()
  outbox.length = 0
  counter = 0
}

/**
 * Whether main waits on this agent: it and every agent above it run in the
 * foreground, so main's turn is inside their Agent calls and cannot start the
 * run until this call returns. An agent spawned before the module loaded is
 * taken to be in the background.
 */
export function blocksMain(agentId: string): boolean {
  for (let at: string | undefined = agentId; at !== undefined; at = spawned.get(at)?.parent) {
    const agent = spawned.get(at)
    if (agent === undefined || agent.background) return false
  }
  return true
}

function forget(id: string) {
  const request = requests.get(id)
  if (request?.taskId !== undefined) byTask.delete(request.taskId)
  requests.delete(id)
}

export function registerWorkflowRelay(on: On) {
  on('session.start', { isInteractive: [true, false] }, async ($, e, next) => {
    const workflow = (await $.tool.list()).find((t) => t.name === 'Workflow' && !t.mcp)
    if (workflow !== undefined) {
      await $.tool.register({
        name: 'workflow',
        description: workflow.description + RELAY_NOTE,
        inputSchema: INPUT_SCHEMA,
        isDeferred: true,
        searchHint: 'Workflow: run a workflow script or named workflow of agents',
      })
      $.clock.every(OUTBOX_MS, () => {
        for (const { id, agent } of outbox.splice(0)) {
          if (!requests.has(id)) continue
          const unasked = (why: string) => requests.get(id)?.settle({ deny: `The main conversation could not be asked to start the run: ${why}` })
          $.prompt.submit({ text: mainPrompt(id, agent), wait: false }).then(
            (entered) => void (entered.drop !== undefined && unasked(entered.drop)),
            (error: unknown) => void unasked(error instanceof Error ? error.message : String(error)),
          )
        }
      })
    }
    return next(e)
  })

  on('agent.spawn', async ($, e, next) => {
    const spawn = await next(e)
    if (spawn.agentId !== undefined && e.workflow === undefined) {
      spawned.set(spawn.agentId, { background: e.background, ...(e.parentAgentId !== undefined && { parent: e.parentAgentId }) })
    }
    return spawn
  })

  on('tool.offer', { tool: TOOL }, ($, e) => ({ isOffered: e.agentId !== undefined }))

  on('tool.call', { tool: TOOL }, async ($, e, next) => {
    if (e.agentId === undefined) {
      return { deny: 'This tool is for subagents; the main conversation calls Workflow itself.' }
    }
    if (blocksMain(e.agentId)) {
      return { deny: 'You run in the foreground, so the main conversation waits on you and cannot start the run until you return. Only an agent with a background agent somewhere above it, or that is one, can use this tool; hand the run up to whoever dispatched you.' }
    }
    const id = `${nonce}-${++counter}`
    const agent = e.agentId
    // A settled request is forgotten at once, so main cannot claim one whose caller has been answered.
    const outcome = new Promise<Outcome>((resolve) => {
      requests.set(id, { args: workflowArgs(e as Record<string, unknown>), settle: (o) => (forget(id), resolve(o)) })
    })
    const signal = next.signal
    const cut = () => void withdraw($, id)
    signal.addEventListener('abort', cut, { once: true })
    const unclaimed = $.clock.after(CLAIM_MS, () => {
      const request = requests.get(id)
      if (request !== undefined && request.claimed === undefined) {
        request.settle({ deny: `The main conversation did not start the run within ${CLAIM_MS / 60000} minutes.` })
      }
    })
    try {
      outbox.push({ id, agent })
      return await waitOut($, id, outcome)
    } finally {
      signal.removeEventListener('abort', cut)
      unclaimed.cancel()
      forget(id)
    }
  })

  on('tool.call', { tool: 'Workflow' }, async ($, e, next) => {
    const id = e.agentId === undefined ? RELAY.exec(String((e as { description?: unknown }).description ?? ''))?.groups?.id : undefined
    if (id === undefined) {
      return next(e)
    }
    const request = requests.get(id)
    if (request === undefined) {
      return { deny: `No open request ${id}: the subagent's call has ended. Nothing to do.` }
    }
    if (request.claimed !== undefined) {
      return { deny: `Request ${id} has already been started. Nothing to do.` }
    }
    request.claimed = true
    const answered = await next({ tool: 'Workflow', tool_use_id: e.tool_use_id, ...request.args } as typeof e)
    const taskId = (answered.result as { taskId?: unknown } | undefined)?.taskId
    if (request.cancelled !== undefined) {
      if (answered.deny !== undefined || typeof taskId !== 'string') {
        return answered
      }
      const stopped = await $.tool.call({ tool: 'TaskStop', task_id: taskId }).then(
        (r) => (r.deny !== undefined ? r.deny : r.isError === true ? (r.text ?? 'TaskStop failed') : undefined),
        (error: unknown) => (error instanceof Error ? error.message : String(error)),
      )
      return {
        ...answered,
        context: [stopped === undefined
          ? 'The subagent that asked for this run stopped waiting before it started, so the run was stopped. Nothing to do.'
          : `The subagent that asked for this run stopped waiting before it started, and stopping the run (task ${taskId}) failed: ${stopped}. Stop it with TaskStop.`],
      }
    }
    if (answered.deny !== undefined || answered.isError === true) {
      const reason = `The run did not start: ${answered.deny ?? answered.text}`
      request.settle({ deny: reason })
      return { deny: `${reason}\nThe subagent that asked for it has been told. Nothing to do.` }
    }
    if (typeof taskId !== 'string') {
      request.settle({ result: answered.text ?? 'Workflow answered without a task id.' })
      return answered
    }
    request.taskId = taskId
    byTask.set(taskId, id)
    return { ...answered, context: ["This run is a subagent's: its result goes to that subagent, and no notification of it comes to you. Nothing to do."] }
  })

  on('prompt.submit', { origin: { kind: 'task-notification' } }, async ($, e, next) => {
    const taskId = notificationTaskId(e.text)
    const id = taskId === undefined ? undefined : byTask.get(taskId)
    if (id === undefined) {
      return next(e)
    }
    requests.get(id)?.settle({ result: e.text.trim() })
    forget(id)
    return { drop: "a subagent's workflow run: its result went to that subagent" }
  })
}

/**
 * Awaits the outcome without spending the hook's budget: in `$.process.run`
 * sleeps, during which the engine's clock for the hook stands still, checking
 * between them. A sleep that fails ends the wait as a cut call does (the
 * request withdrawn, a started run stopped), since the hook could not outlive
 * the budget without it.
 */
async function waitOut($: EngineInterface, id: string, outcome: Promise<Outcome>): Promise<Outcome> {
  let settled: Outcome | undefined
  void outcome.then((o) => (settled = o))
  await Promise.resolve()
  while (settled === undefined) {
    let failure: string | undefined
    try {
      const slept = await $.process.run(['sleep', String(NAP_S)], { timeoutMs: (NAP_S + 10) * 1000 })
      if (slept.exitCode !== 0) failure = `sleep exited ${slept.exitCode}`
    } catch (error) {
      failure = error instanceof Error ? error.message : String(error)
    }
    if (failure !== undefined && settled === undefined) {
      const reason = `The relay could not wait for the run: ${failure}`
      void withdraw($, id, reason)
      return { deny: reason }
    }
  }
  return settled
}

/** A cut call: a request main has not started is withdrawn; a started run is stopped. */
async function withdraw($: EngineInterface, id: string, reason = 'The call was cut.') {
  const request = requests.get(id)
  if (request === undefined) return
  request.settle({ deny: reason })
  request.cancelled = true
  const { taskId } = request
  forget(id)
  if (taskId !== undefined) {
    await $.tool.call({ tool: 'TaskStop', task_id: taskId }).catch(() => undefined)
  }
}
