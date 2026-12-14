import type { EngineInterface, On } from 'claude-code'
import { atom, read } from 'claude-code'

/**
 * Threads through the Agent tool, and TaskStop on a thread (the sminos agent
 * tools spec, docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md,
 * B1, B5 and B6).
 *
 * A placeholder agent type, registered at the session's start, lists as
 * `sminos:thread`; an Agent call naming it is claimed at `tool.run`, after the
 * permission check, the classifier and PreToolUse, and becomes one `sminos spawn
 * <alias> - --thread` (sminos_agent_threads.py), the task on stdin, as this
 * session (CLAUDE_CODE_SESSION_ID, its whole id; a subagent's call names its own
 * id as `--subagent`). The CLI answers one JSON line: the thread's address, an
 * accepted request whose outcome comes by message, a refusal, or "not known"
 * with where to look. Every other Agent call goes to `next` untouched.
 *
 * `name` is the alias when the call gives one, else the CLI makes it from
 * `description`. The engine lists `name` in the schema it shows the model only
 * under CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS, yet validates and carries it
 * without (measured on 2.1.346), so the listing says to pass it.
 *
 * The host rides as a type suffix, `sminos:thread@<machine>`: an unlisted type
 * reaches `tool.call` as sent and, rewritten there to `sminos:thread`, is claimed
 * at `tool.run`; the engine refuses an unknown type only at its native run
 * (measured on 2.1.346, with and without agent teams). The host is remembered
 * by the call's `tool_use_id`. The CLI decides what a host means (B10: this
 * machine's own name is here, a live devcloud VM goes through `spawn --on`,
 * anything else is refused with its reason), and `isolation: "remote"` is a
 * new VM. A `name` holding an `@` is refused with where the host goes (the
 * engine's validation would refuse it after `tool.call`).
 *
 * The result is the Agent tool's `completed` shape, its `content` the text the
 * model reads (U3, measured on 2.1.346: the engine takes a hook's result of
 * that shape, shows `content` alone and expects no notification after it; an
 * `async_launched` is taken too, but the transcript's readers count it as an
 * agent still running, forever). A thread is no subagent: no notice follows.
 *
 * Refused: in plan mode; from a workflow's agent (a loop `$.agent.list()`
 * names none of, so no message could reach it back); a plugin's `agent.spawn`
 * of the type and a workflow's `agent()` (`agent.spawn`).
 *
 * TaskStop with an `@` task_id is claimed at `tool.call`: the engine's
 * validation looks the task up before `tool.run`, so no carrier passes. The
 * engine's own decision is asked first (`$.tool.check`: rules, mode, hooks);
 * the classifier cannot be (no `$.tool.judge` at run time on 2.1.346, and a
 * native TaskStop never reaches it), so the CLI is run with `--own`: only a
 * thread this session or one of its subagents started is stopped, every other
 * one refused with the CLI's form, which the classifier judges in Bash.
 *
 * Once claimed, a failure refuses the call with the reason, never falls through
 * to the native tool (B1, failing closed).
 */

/** The type's short name; the engine names it `sminos:thread`. */
export const THREAD_NAME = 'thread'
export const THREAD_TYPE = 'sminos:thread'
/** How long the call waits for the launch before it answers with an accepted request (`--within`). */
export const THREAD_WITHIN_S = 5
/** Bounded well above the wait, so the CLI's own answer, never this, ends the call. */
export const THREAD_TIMEOUT_MS = 120_000
export const HALT_TIMEOUT_MS = 120_000
/** How many hosts split at tool.call and not yet claimed are remembered (the oldest forgotten past it). */
export const REMEMBERED_MAX = 256

/** The listing line: when to pick a thread over a subagent, and what comes back. */
export const THREAD_LISTING =
  'A thread: a persistent background Claude session (sminos) in place of a subagent. Pick it when the work will need back-and-forth with the human, or must outlive this task; the human can open it from the desk and talk with it directly. ' +
  'The call answers at once with its address (or an accepted request, whose outcome comes to you by message), and no completion notice ever follows: it reports to you by message, and you reach it with SendMessage to its address. ' +
  '`description` is its standing line; pass `name` (letters, digits, - and _) for its alias, else one is made from `description`. `subagent_type: "sminos:thread@<machine>"` names the machine it runs on: this one when left out, or a live devcloud VM of the org (another Mac is refused in this version; ListSessions with view "machines" lists where a thread can start). `isolation: "remote"` opens it on a new devcloud VM instead, which costs money and is kept until devcloud vm down; its outcome comes by message, minutes later. `isolation: "worktree"` gives it .claude/worktrees/<alias>. It runs with its own permissions. On this machine, TaskStop on its address stops its process (its seat stays, and its next message wakes it); a thread on a VM is stopped there, as its result says.'

const PLACEHOLDER = 'Placeholder definition for a sminos thread; an Agent call of this type is answered by the sminos mod at tool.run, never run as a subagent.'

const engineMode = atom({ plugin: 'engine', key: 'mode' } as const, 'default')

type ThreadState = { type: string; hosts: Map<string, string> }
const state: ThreadState = { type: THREAD_TYPE, hosts: new Map() }

/** Forgets every remembered host and the registered name (tests). */
export function resetThread() {
  state.type = THREAD_TYPE
  state.hosts.clear()
}

export const isThreadType = (t: unknown): boolean => t === state.type || t === THREAD_TYPE

/** The host a thread type names (`sminos:thread@<machine>`): {host} ("" for none), {error}, or null for a call of another type. */
export function splitType(type: string): { host: string } | { error: string } | null {
  for (const base of new Set([state.type, THREAD_TYPE])) {
    if (type === base) {
      return { host: '' }
    }
    if (type.startsWith(`${base}@`)) {
      const host = type.slice(base.length + 1)
      if (host === '' || host.includes('@')) {
        return { error: `"${type}" is no ${THREAD_TYPE}@<machine>: one @, then one machine` }
      }
      return { host }
    }
  }
  return null
}

type AgentInput = {
  description?: string
  prompt?: string
  subagent_type?: string
  model?: string
  effort?: string
  name?: string
  isolation?: string
  tool_use_id?: string
  agentId?: string
}

/** The spawn's argv after the CLI's path: Agent's fields mapped onto `spawn --thread` (B5). */
export function threadArgv(e: AgentInput, host: string): string[] {
  const alias = e.name ?? ''
  return [
    'spawn', alias, '-', '--thread', '--within', String(THREAD_WITHIN_S),
    ...(e.description ? ['--brief', e.description] : []),
    ...(e.model ? ['--model', e.model] : []),
    ...(e.effort ? ['--effort', e.effort] : []),
    ...(e.isolation === 'worktree' || e.isolation === 'remote' ? ['--isolation', e.isolation] : []),
    ...(host ? ['--host', host] : []),
    ...(e.agentId !== undefined ? ['--subagent', e.agentId] : []),
  ]
}

type Outcome = { outcome?: string; alias?: string; address?: string; session?: string; short?: string; request?: string; reason?: string; where?: string; worktree?: string; note?: string; machine?: string; unreachable?: string }

/** The Agent tool's `completed` shape, holding `text` as what the model reads. */
function completed(text: string, id: string, prompt: string) {
  return {
    result: {
      status: 'completed' as const,
      agentId: id,
      prompt,
      content: [{ type: 'text' as const, text }],
      totalToolUseCount: 0,
      totalDurationMs: 0,
      totalTokens: 0,
      usage: { input_tokens: 0, output_tokens: 0, cache_creation_input_tokens: null, cache_read_input_tokens: null, server_tool_use: null, service_tier: null, cache_creation: null },
      canContinueAgent: false,
    },
    content: [{ type: 'text' as const, text }],
  }
}

/** What the model reads of the CLI's answer, or the call's refusal. */
export function threadResult(r: { exitCode: number; stdout: string; stderr: string }, prompt: string): { deny: string } | ReturnType<typeof completed> {
  const line = r.stdout.trimEnd().split('\n').at(-1) ?? ''
  let o: Outcome
  try {
    o = JSON.parse(line) as Outcome
  } catch {
    const said = [r.stdout.trim(), r.stderr.trim()].filter((t) => t !== '').join('\n')
    return { deny: `sminos: whether a thread started is not known (the spawn answered no outcome${said ? `: ${said}` : ''}); look with sminos list before trying again` }
  }
  if (o.outcome === 'started') {
    const where = (o.worktree ? ` It works in .claude/worktrees/${o.worktree}.` : '') + (o.note ? ` Note: ${o.note}.` : '')
    const on = o.machine ? ` on ${o.machine}` : ''
    // A thread on a VM is stopped and retired there: TaskStop stops only a thread of this machine.
    const stop = o.machine
      ? `TaskStop does not reach a thread on ${o.machine}. To stop its process (its seat stays, and its next message wakes it): devcloud vm ssh ${o.machine} -- sminos halt @${o.session}. To end it for good: devcloud vm ssh ${o.machine} -- sminos retire ${o.session}.`
      : `TaskStop with task_id "${o.address}" stops its process (its seat stays, and its next message wakes it).`
    const reach = o.address
      ? `Its address is ${o.address}: reach it with SendMessage to "${o.address}". It reports to you by message; no completion notice will come, and its turns ending tells you nothing. `
      : `It has no address that reaches it from here: ${o.unreachable ?? 'its machine does not carry its project'}. `
    return completed(
      `Started thread ${o.alias}: a persistent Claude session (sminos, session ${o.short}${on}), running in the background with its own permissions.${where} ` +
        reach +
        `Your human partner can open it from the desk. ${stop}`,
      `sminos-thread-${o.short ?? o.alias}`,
      prompt,
    )
  }
  if (o.outcome === 'accepted') {
    return completed(
      `Accepted thread request ${o.request} for "${o.alias}": its launch is not confirmed yet, so @${o.alias} is not yet an address to use. ` +
        'Its outcome — the address, a refusal with its reason, or "not known" with where to look — comes to you as a message. Do not start it again before that message.',
      `sminos-thread-request-${o.request}`,
      prompt,
    )
  }
  if (o.outcome === 'unknown') {
    return completed(`Not known whether thread ${o.alias ?? ''} started: ${o.reason}. ${o.where}.`, 'sminos-thread-unknown', prompt)
  }
  return { deny: `sminos: the thread was not started: ${o.reason ?? 'refused'}` }
}

const cli = ($: EngineInterface) => `${$.plugin.root}/skills/sminos/scripts/sminos`
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

async function sessionId($: EngineInterface): Promise<string> {
  const session = await $.session.id()
  return typeof session === 'string' && UUID_RE.test(session) ? session : ''
}

async function inPlanMode($: EngineInterface): Promise<boolean> {
  return (await read($, engineMode)) === 'plan'
}

/** Whether the loop is one a message can reach back: the main loop, or an agent `$.agent.list()` names. */
async function addressable($: EngineInterface, agentId: string | undefined): Promise<boolean> {
  if (agentId === undefined) {
    return true
  }
  return (await $.agent.list()).some((a) => a.id === agentId)
}

function remember(id: string, host: string) {
  state.hosts.set(id, host)
  while (state.hosts.size > REMEMBERED_MAX) {
    state.hosts.delete(state.hosts.keys().next().value!)
  }
}

/** The claimed Agent call: `spawn --thread` as this session. */
export async function spawnThread($: EngineInterface, e: AgentInput) {
  if (await inPlanMode($)) {
    return { deny: 'sminos: a thread acts with its own permissions, which plan mode exists to hold back: no thread is started in plan mode' }
  }
  if (!(await addressable($, e.agentId))) {
    return { deny: "sminos: a workflow's agent cannot start a thread: nothing could reach it back with the thread's messages" }
  }
  const session = await sessionId($)
  if (session === '') {
    return { deny: 'sminos: this session has no id to start a thread as, so none was started (a spawn is never the operator\'s)' }
  }
  const host = (e.tool_use_id !== undefined ? state.hosts.get(e.tool_use_id) : undefined) ?? ''
  if (e.tool_use_id !== undefined) {
    state.hosts.delete(e.tool_use_id)
  }
  const r = await $.process.run([cli($), ...threadArgv(e, host)], {
    stdin: e.prompt ?? '',
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: THREAD_TIMEOUT_MS,
  })
  return threadResult(r, e.prompt ?? '')
}

/** The claimed TaskStop: the engine's decision first, then `halt --own` as this session. */
export async function haltThread($: EngineInterface, e: { task_id?: string; agentId?: string }) {
  const task = String(e.task_id)
  const verdict = await $.tool.check({ tool: 'TaskStop', input: { task_id: task } })
  if (verdict.decision !== 'allow') {
    return { deny: `sminos: ${task} was not stopped: the permission check answered ${verdict.decision}${verdict.reason ? ` (${verdict.reason})` : ''}` }
  }
  const session = await sessionId($)
  if (session === '') {
    return { deny: `sminos: this session has no id to stop ${task} as, so nothing was stopped` }
  }
  const r = await $.process.run([cli($), 'halt', task, '--own'], { env: { CLAUDE_CODE_SESSION_ID: session }, timeoutMs: HALT_TIMEOUT_MS })
  const said = [r.stdout.trim(), r.stderr.trim()].filter((t) => t !== '').join('\n')
  if (r.exitCode !== 0) {
    return { deny: said || `sminos halt ${task} exited ${r.exitCode}` }
  }
  return { result: { message: said, task_id: task, task_type: 'sminos_thread' } }
}

export function registerThread(on: On) {
  // A matcher of its own: the validator refuses a second matcherless session.start in one module (name.tsx has one).
  on('session.start', { cwd: /^/ }, async ($, e, next) => {
    const started = await next(e)
    try {
      const reg = await $.agent.register({ name: THREAD_NAME, description: THREAD_LISTING, prompt: PLACEHOLDER })
      state.type = reg.agent
    } catch (err) {
      $.ui.log(`sminos: the thread agent type could not be registered: ${err instanceof Error ? err.message : String(err)}`, { to: 'debug' })
    }
    return started
  })

  on('agent.spawn', (_$, e, next) =>
    isThreadType(e.subagentType)
      ? { deny: `${THREAD_TYPE} starts through the Agent tool alone (not a workflow's agent() or a plugin's agent.spawn): nothing else could be answered back` }
      : next(e),
  )

  on('tool.call', { tool: 'Agent' }, (_$, e, next) => {
    const x = e as AgentInput
    const split = typeof x.subagent_type === 'string' ? splitType(x.subagent_type) : null
    if (split === null) {
      return next(e)
    }
    if ('error' in split) {
      return { deny: `sminos: ${split.error}; no thread was started` }
    }
    if (typeof x.name === 'string' && x.name.includes('@')) {
      return { deny: `sminos: a thread's machine goes in subagent_type ("${THREAD_TYPE}@<machine>"), and name is its alias alone; no thread was started` }
    }
    if (split.host === '') {
      return next(e)
    }
    if (x.tool_use_id === undefined) {
      return { deny: 'sminos: this Agent call has no id to carry its host by; no thread was started' }
    }
    remember(x.tool_use_id, split.host)
    return next({ ...e, subagent_type: state.type } as typeof e)
  }).catch((_$, e, next) => (next.called ? next(e) : { deny: `sminos: the thread's host could not be read (${next.error.message ?? 'the hook failed'}); no thread was started` }))

  on('tool.run', { tool: 'Agent' }, ($, e, next) => (isThreadType((e as AgentInput).subagent_type) ? spawnThread($, e as AgentInput) : next(e))).catch(($, e, next) =>
    isThreadType((e as AgentInput).subagent_type)
      ? { deny: `sminos: starting the thread failed (${next.error.message ?? (next.error.kind === 'timeout' ? 'it ran out of time' : 'it failed')}): whether it started is not known; look with sminos list before trying again` }
      : next(e),
  )

  on('tool.call', { tool: 'TaskStop' }, ($, e, next) => {
    const task = (e as { task_id?: unknown }).task_id
    return typeof task === 'string' && task.startsWith('@') ? haltThread($, e as { task_id?: string }) : next(e)
  }).catch(($, e, next) => {
    const task = (e as { task_id?: unknown }).task_id
    return typeof task === 'string' && task.startsWith('@') && !next.called
      ? { deny: `sminos: stopping ${task} failed (${next.error.message ?? 'the hook failed'}): whether it stopped is not known; sminos list shows it` }
      : next(e)
  })
}
