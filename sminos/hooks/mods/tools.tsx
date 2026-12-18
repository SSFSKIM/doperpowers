import type { AgentInfo, EngineInterface, On } from 'claude-code'
import { atom, read } from 'claude-code'

import {
  AGENT_POINTER,
  AGENT_REGISTRY_TOOL,
  LIST_ENV_TOOL,
  MESSAGE_TOOL,
  SCOPE_TOKENS,
  SEARCH_SESSIONS_TOOL,
  SEND_MESSAGE_TOOL,
  SPAWN_THREAD_TOOL,
  STOP_THREAD_TOOL,
  TOOLS_MARK,
  formatSearchResult,
  hasQualifier,
  parseSubagentAddress,
  validateSminosTarget,
  withSminosTools,
} from './tools-schema'

/**
 * Dedicated sminos mod tools (docs/doperpowers/specs/2026-12-18-sminos-mod-tools-design.md):
 *   Eager:    SpawnThread, Message (native SendMessage hidden via tool.offer)
 *   Deferred: AgentRegistry (replaces ListAgents), ListEnv, SearchSessions, StopThread
 *
 * Registration & engine-verified behaviors (Claude Code 2.1.352):
 * - One `tool.list` hook atomically removes `ListAgents` and adds all six tools.
 * - `tool.offer` hides `SendMessage` across all loops while preserving internal
 *   `$.agent.call({ tool: 'SendMessage', input, agentId })` for local delivery
 *   (keeping exact `<agent-message from="...">` attribution, ended-subagent revival,
 *   and `resume-agent.ts` alias handling).
 * - `tool.offer` hides `SpawnThread` and `StopThread` from built-in `Explore` / `Plan` loops.
 * - `tool.describe` appends `AGENT_POINTER` to native `Agent`.
 * - `classic.SessionStart` attaches `sminos_tools: true` so `sminos guide` teaches these tools.
 * - Every `tool.run` hook carries a `.catch` handler that fails closed with `{ deny }`.
 */

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
const THREAD_WITHIN_S = 5
const THREAD_TIMEOUT_MS = 120_000
const ACK_TIMEOUT_MS = 10_000
const SAY_TIMEOUT_MS = 120_000
const REGISTRY_TIMEOUT_MS = 120_000
const ENV_TIMEOUT_MS = 90_000
const SEARCH_TIMEOUT_MS = 150_000
const STOP_TIMEOUT_MS = 120_000

const engineMode = atom({ plugin: 'engine', key: 'mode' } as const, 'default')

const cli = ($: EngineInterface) => `${$.plugin.root}/skills/sminos/scripts/sminos`

const argumentsOf = (e: object) =>
  Object.fromEntries(Object.entries(e).filter(([key]) => !['tool', 'tool_use_id', 'agentId', 'consent'].includes(key)))

async function validSessionId($: EngineInterface): Promise<string> {
  const sid = await $.session.id()
  return typeof sid === 'string' && UUID_RE.test(sid) ? sid : ''
}

function combinedOutput(r: { exitCode: number; stdout: string; stderr: string }, fallback: string): string {
  const text = [r.stdout.trimEnd(), r.stderr.trim()].filter((s) => s !== '').join('\n')
  return text || fallback
}

// ------------------------------------------------------------------ SpawnThread (C4)

type SpawnThreadInput = {
  prompt?: unknown
  name?: unknown
  brief?: unknown
  host?: unknown
  cwd?: unknown
  worktree?: unknown
  channel?: unknown
  no_channel?: unknown
  model?: unknown
  effort?: unknown
  agent?: unknown
  agentId?: string
}

type SpawnOutcome = {
  outcome?: string
  request?: string
  alias?: string
  address?: string
  session?: string
  short?: string
  project?: string
  cwd?: string
  worktree?: string
  machine?: string
  channels?: string[]
  note?: string
  unreachable?: string
  reason?: string
  where?: string
}

export function formatSpawnOutcome(o: SpawnOutcome): { result: string } | { deny: string } {
  if (o.outcome === 'started') {
    const on = o.machine ? ` on ${o.machine}` : ''
    const parts: string[] = [
      `Started thread ${o.alias ?? ''} (session ${o.short ?? ''}${on}): a persistent background Claude session with its own permissions.`,
    ]
    if (o.worktree) {
      parts.push(`Worktree: .claude/worktrees/${o.worktree}.`)
    }
    if (Array.isArray(o.channels) && o.channels.length > 0) {
      parts.push(`Channels: ${o.channels.map((c) => `@${c}`).join(', ')}.`)
    }
    if (o.address) {
      parts.push(`Address: ${o.address} — reach it with Message({ to: "${o.address}", message: "..." }). It reports back by message; no automatic completion notice will arrive.`)
    } else {
      parts.push(`No cross-machine address is available: ${o.unreachable ?? 'its machine does not carry its project'}.`)
    }
    if (o.note) {
      parts.push(`Note: ${o.note}.`)
    }
    if (o.machine) {
      parts.push(
        `StopThread reaches local threads only. On ${o.machine}, halt with \`devcloud vm ssh ${o.machine} -- sminos halt @${o.session}\` or retire with \`devcloud vm ssh ${o.machine} -- sminos retire ${o.session}\`.`,
      )
    } else if (o.address) {
      parts.push(`Use StopThread({ target: "${o.address}", mode: "halt" | "retire" }) to halt or retire it.`)
    }
    return { result: parts.join(' ') }
  }
  if (o.outcome === 'accepted') {
    return {
      result:
        `Accepted thread spawn request ${o.request ?? ''} for "${o.alias ?? ''}" (launch still in progress; @${o.alias ?? ''} is not yet confirmed). ` +
        'The settled outcome — @address, refusal, or unknown status — will arrive as a message. Do not spawn it again before that message arrives.',
    }
  }
  if (o.outcome === 'unknown') {
    return {
      result: `Outcome unknown for thread "${o.alias ?? ''}": ${o.reason ?? 'interrupted'}. ${o.where ?? 'Check AgentRegistry before retrying.'}`,
    }
  }
  return { deny: `SpawnThread refused: ${o.reason ?? 'launch was not started'}` }
}

export async function runSpawnThread($: EngineInterface, e: SpawnThreadInput, signal?: AbortSignal) {
  if ((await read($, engineMode)) === 'plan') {
    return { deny: 'SpawnThread is disabled in plan mode.' }
  }
  const session = await validSessionId($)
  if (!session) {
    return { deny: 'SpawnThread requires a valid sminos session UUID.' }
  }
  if (e.agentId !== undefined) {
    const agents = await $.agent.list()
    if (!agents.some((a) => a.id === e.agentId)) {
      return { deny: 'SpawnThread cannot run from an unaddressable loop (no route back for spawn outcomes or replies).' }
    }
  }
  if (typeof e.prompt !== 'string' || e.prompt.trim() === '') {
    return { deny: 'SpawnThread requires a non-empty prompt.' }
  }
  const hasChannel =
    (typeof e.channel === 'string' && e.channel.trim() !== '') ||
    (Array.isArray(e.channel) && e.channel.some((c) => typeof c === 'string' && c.trim() !== ''))
  if (e.no_channel === true && hasChannel) {
    return { deny: 'SpawnThread: channel and no_channel cannot be combined.' }
  }
  const host = typeof e.host === 'string' ? e.host.trim() : ''
  if (host.toLowerCase() === 'new') {
    return { deny: 'SpawnThread does not create VMs: run `devcloud vm up --enroll` in Bash, then pass the new VM name as `host`.' }
  }

  const argv: string[] = [cli($), 'spawn', '--thread', '--within', String(THREAD_WITHIN_S)]
  if (typeof e.name === 'string' && e.name.trim() !== '') {
    argv.push('--alias', e.name.trim())
  }
  if (typeof e.brief === 'string' && e.brief.trim() !== '') {
    argv.push('--brief', e.brief.trim())
  }
  if (host !== '') {
    argv.push('--host', host)
  }
  if (typeof e.cwd === 'string' && e.cwd.trim() !== '') {
    argv.push('--cwd', e.cwd.trim())
  }
  if (e.worktree === true) {
    argv.push('--worktree-auto')
  } else if (typeof e.worktree === 'string' && e.worktree.trim() !== '') {
    argv.push('--worktree', e.worktree.trim())
  }
  if (typeof e.channel === 'string' && e.channel.trim() !== '') {
    argv.push('--channel', e.channel.trim())
  } else if (Array.isArray(e.channel)) {
    for (const c of e.channel) {
      if (typeof c !== 'string' || c.trim() === '') {
        return { deny: 'SpawnThread: channel array entries must be non-empty strings.' }
      }
      argv.push('--channel', c.trim())
    }
  }
  if (e.no_channel === true) {
    argv.push('--no-channel')
  }
  if (typeof e.model === 'string' && e.model.trim() !== '') {
    argv.push('--model', e.model.trim())
  }
  if (typeof e.effort === 'string' && e.effort.trim() !== '') {
    argv.push('--effort', e.effort.trim())
  }
  if (typeof e.agent === 'string' && e.agent.trim() !== '') {
    argv.push('--agent', e.agent.trim())
  }
  if (e.agentId !== undefined) {
    argv.push('--subagent', e.agentId)
  }
  argv.push('--', '-')

  const r = await $.process.run(argv, {
    stdin: e.prompt,
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: THREAD_TIMEOUT_MS,
  })
  const line = r.stdout.trimEnd().split('\n').at(-1) ?? ''
  let outcome: SpawnOutcome
  try {
    outcome = JSON.parse(line) as SpawnOutcome
  } catch {
    const said = combinedOutput(r, `exit ${r.exitCode}`)
    return { deny: `SpawnThread: outcome could not be parsed (${said}). Check AgentRegistry before retrying.` }
  }

  // Two-phase fast-return ack: only confirm synchronous delivery if this hook has not been aborted.
  // If aborted before thread-ack completes, worker/duty() falls back to delivering once via SPAWN_MARK.
  if ((outcome.outcome === 'started' || outcome.outcome === 'unknown') && typeof outcome.request === 'string') {
    if (signal?.aborted) {
      return { deny: 'SpawnThread aborted before returning outcome; outcome will arrive by message.' }
    }
    try {
      await $.process.run([cli($), 'thread-ack', outcome.request], { timeoutMs: ACK_TIMEOUT_MS })
    } catch {
      // Do not fail the already-settled result; worst case SPAWN_MARK fallback delivers once.
    }
  }
  return formatSpawnOutcome(outcome)
}

// ------------------------------------------------------------------ Message (C2)

type MessageInput = {
  message?: unknown
  to?: unknown
  broadcast?: unknown
  log?: unknown
  channel?: unknown
  scope?: unknown
  project?: unknown
  machine?: unknown
  summary?: unknown
  agentId?: string
}

function validSelector(raw: unknown): raw is string {
  return typeof raw === 'string' && raw.split(',').every((part) => part.trim() !== '')
}

function resolveLocalEndpoint(raw: string, agents: AgentInfo[], callerAgentId: string | undefined): { to: string; key: string } | { error: string } {
  if (raw === 'parent') {
    if (callerAgentId === undefined) {
      return { error: 'Cannot message "parent" from the main session (there is no parent loop).' }
    }
    const self = agents.find((a) => a.id === callerAgentId)
    const target = self?.parentId ?? 'main'
    return { to: target, key: target === 'main' ? 'local:main' : `local:agent:${target}` }
  }
  if (raw === 'main') {
    if (callerAgentId === undefined) {
      return { error: 'Cannot message "main" from the main session.' }
    }
    return { to: 'main', key: 'local:main' }
  }
  // Match resume-agent's pin suffix for identity only. SendMessage needs the original spelling.
  const base = raw.replace(/\s+\[[a-z0-9]+\]$/i, '').trim()
  for (const address of base === raw ? [raw] : [raw, base]) {
    const agent = agents.find((a) => a.id === address) ?? agents.find((a) => a.teammateId === address)
    if (agent) {
      return { to: raw, key: `local:agent:${agent.id}` }
    }
    const byName = agents.filter((a) => a.name === address)
    if (byName.length === 1) {
      return { to: raw, key: `local:agent:${byName[0]!.id}` }
    }
  }
  return { to: raw, key: `local:raw:${base}` }
}

async function sminosHintForBareName($: EngineInterface, session: string, bareName: string): Promise<string> {
  if (!session || bareName.includes(' ') || bareName.startsWith('@')) {
    return ''
  }
  try {
    const r = await $.process.run([cli($), 'who', `@${bareName}`], {
      env: { CLAUDE_CODE_SESSION_ID: session },
      timeoutMs: 5_000,
    })
    if (r.exitCode === 0) {
      return ` (sminos has a thread matching "@${bareName}" — retry Message with to: "@${bareName}")`
    }
  } catch {
    // Advisory hint only.
  }
  return ''
}

function sayResult(r: { exitCode: number; stdout: string; stderr: string }): { kind: 'ok' | 'partial' | 'deny'; text: string } {
  const out = r.stdout.trimEnd()
  const err = r.stderr.trim()
  const text = [out, err].filter((s) => s !== '').join('\n')
  if (r.exitCode === 0) {
    return { kind: 'ok', text: text || 'sent' }
  }
  const lastOut = out.split('\n').at(-1)?.trim() ?? ''
  if (lastOut === 'nothing was sent' || r.exitCode === 2) {
    return { kind: 'deny', text: text || `sminos say failed (exit ${r.exitCode})` }
  }
  // Exit 5 (EXIT_PARTIAL) or non-zero without "nothing was sent": some deliveries may have occurred.
  return { kind: 'partial', text: text || `sminos say ended with uncertain status (exit ${r.exitCode})` }
}

export async function runMessage($: EngineInterface, e: MessageInput) {
  if (typeof e.message !== 'string' || e.message.trim() === '') {
    return { deny: 'Message requires a non-empty message body.' }
  }
  const body = e.message
  const hasTo = e.to !== undefined
  const isBroadcast = e.broadcast === true
  const isLog = e.log === true
  if (e.broadcast !== undefined && typeof e.broadcast !== 'boolean') {
    return { deny: 'Message: broadcast must be a boolean.' }
  }
  if (e.log !== undefined && typeof e.log !== 'boolean') {
    return { deny: 'Message: log must be a boolean.' }
  }
  const modeCount = (hasTo ? 1 : 0) + (isBroadcast ? 1 : 0) + (isLog ? 1 : 0)
  if (modeCount === 0) {
    return { deny: 'Message requires one delivery target: pass `to`, `broadcast: true`, or `log: true`.' }
  }
  if (modeCount > 1) {
    return { deny: 'Message accepts only one delivery mode at a time: pass one of `to`, `broadcast: true`, or `log: true`.' }
  }

  const channelRaw = typeof e.channel === 'string' ? e.channel.trim().replace(/^@/, '') : ''
  if (e.channel !== undefined && (typeof e.channel !== 'string' || channelRaw === '' || /\s/.test(channelRaw))) {
    return { deny: 'Message: channel must be a single non-empty declared channel name or id.' }
  }
  const hasSelector = e.scope !== undefined || e.project !== undefined || e.machine !== undefined
  const summary = typeof e.summary === 'string' && e.summary.trim() !== '' ? e.summary.trim() : undefined

  if (hasSelector && !isBroadcast) {
    return { deny: 'Message: scope, project, and machine modifiers are valid only with broadcast: true.' }
  }
  if (hasSelector && e.channel !== undefined) {
    return { deny: 'Message: channel cannot be combined with scope, project, or machine.' }
  }

  async function sendBroadcastOrLog(argv: string[], session: string) {
    argv.push('--', '-')
    try {
      const r = await $.process.run(argv, {
        stdin: body,
        env: { CLAUDE_CODE_SESSION_ID: session },
        timeoutMs: SAY_TIMEOUT_MS,
      })
      const res = sayResult(r)
      return res.kind === 'deny' ? { deny: res.text } : { result: res.text }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err)
      const effect = isBroadcast ? 'The broadcast may already have been delivered' : 'The note may already have been recorded'
      return { result: `Outcome uncertain: ${msg}. ${effect}. Inspect the log before retrying.` }
    }
  }

  if (isBroadcast) {
    const scope = e.scope
    if (scope !== undefined && scope !== 'project' && scope !== 'here' && scope !== 'org') {
      return { deny: 'Message: scope must be one of "project", "here", or "org".' }
    }
    if (e.project !== undefined && !validSelector(e.project)) {
      return { deny: 'Message: project must contain one or more non-empty comma-separated project names or ids.' }
    }
    if (e.machine !== undefined && !validSelector(e.machine)) {
      return { deny: 'Message: machine must contain one or more non-empty comma-separated machine names.' }
    }
    const project = e.project?.trim() ?? ''
    const machine = e.machine?.trim() ?? ''
    if (scope === 'here' && machine !== '') {
      return { deny: 'Message: scope "here" cannot be combined with machine (drop machine, or use scope "org" or "project").' }
    }
    if (scope === 'org' && project !== '') {
      return { deny: 'Message: scope "org" cannot be combined with project (drop scope or use scope "project").' }
    }
    const session = await validSessionId($)
    if (!session) {
      return { deny: 'Message broadcast requires a valid sminos session UUID.' }
    }
    const argv = [cli($), 'say', '--require-session', '--broadcast']
    if (e.agentId !== undefined) {
      argv.push('--from-agent', e.agentId)
    }
    if (channelRaw !== '') {
      argv.push('--in', channelRaw)
    } else if (scope === 'org') {
      argv.push('--org')
      if (machine !== '') {
        argv.push('--machine', machine)
      }
    } else if (scope === 'here') {
      argv.push('--here')
      if (project !== '') {
        argv.push('--project', project)
      }
    } else if (project !== '') {
      argv.push('--project', project)
      if (machine !== '') {
        argv.push('--machine', machine)
      }
    } else {
      // scope === 'project' or omitted: pin caller's project when machine is passed so it never widens to org!
      if (machine !== '') {
        argv.push('--this-project', '--machine', machine)
      }
    }
    return sendBroadcastOrLog(argv, session)
  }

  if (isLog) {
    const session = await validSessionId($)
    if (!session) {
      return { deny: 'Message log requires a valid sminos session UUID.' }
    }
    const argv = [cli($), 'say', '--require-session', '--log']
    if (e.agentId !== undefined) {
      argv.push('--from-agent', e.agentId)
    }
    if (channelRaw !== '') {
      argv.push('--in', channelRaw)
    }
    return sendBroadcastOrLog(argv, session)
  }

  // `to` mode: normalize & validate ALL recipients up front before any delivery runs.
  const rawList = typeof e.to === 'string' ? [e.to] : Array.isArray(e.to) ? e.to : null
  if (rawList === null || rawList.length === 0) {
    return { deny: 'Message: `to` must be a non-empty string or array of recipient strings.' }
  }
  const normalized: string[] = []
  for (const item of rawList) {
    if (typeof item !== 'string' || item.trim() === '') {
      return { deny: 'Message: every recipient in `to` must be a non-empty string.' }
    }
    normalized.push(item.trim())
  }

  const localRaw: string[] = []
  const sminosRaw: string[] = []
  for (const r of normalized) {
    if (r.startsWith('@')) {
      const error = validateSminosTarget(r)
      if (error) {
        return { deny: error }
      }
      if (channelRaw !== '' && hasQualifier(r)) {
        return { deny: `Message: recipient "${r}" already includes a qualifier and cannot be combined with channel: "${channelRaw}".` }
      }
      // TAG_RE quotes the whole tag, not just the qualified alias, and has no literal quote escape.
      if (r.slice(0, -1).includes('\\"')) {
        return { deny: 'Message: sminos cannot address names containing a literal double quote.' }
      }
      sminosRaw.push(r.replace(/^@([A-Za-z0-9_.-]+\/)"/, '@"$1'))
    } else {
      if (channelRaw !== '') {
        return { deny: `Message: channel "${channelRaw}" applies only to sminos @ targets, not local recipient "${r}".` }
      }
      localRaw.push(r)
    }
  }

  const session = sminosRaw.length > 0 || localRaw.length > 0 ? await validSessionId($) : ''
  if (sminosRaw.length > 0 && !session) {
    return { deny: 'Message to sminos @ addresses requires a valid sminos session UUID.' }
  }

  // Resolve and deduplicate local recipients up front.
  const agents = localRaw.length > 0 ? await $.agent.list() : []
  const localPlan: Array<{ raw: string; to: string; key: string }> = []
  const seenLocalKeys = new Set<string>()
  const localAgentIds = new Set<string>()
  for (const raw of localRaw) {
    const resolved = resolveLocalEndpoint(raw, agents, e.agentId)
    if ('error' in resolved) {
      return { deny: resolved.error }
    }
    if (!seenLocalKeys.has(resolved.key)) {
      seenLocalKeys.add(resolved.key)
      localPlan.push({ raw, to: resolved.to, key: resolved.key })
      if (resolved.key.startsWith('local:agent:')) {
        localAgentIds.add(resolved.key.slice('local:agent:'.length))
      }
    }
  }

  // Deduplicate sminos targets, and skip any `@.../<own-session>.<agentId>` already targeted locally!
  const sminosTargets: string[] = []
  const seenSminos = new Set<string>()
  for (const raw of sminosRaw) {
    const parsedSub = parseSubagentAddress(raw)
    if (parsedSub && session && parsedSub.session === session && localAgentIds.has(parsedSub.agent)) {
      continue
    }
    if (!seenSminos.has(raw)) {
      seenSminos.add(raw)
      sminosTargets.push(raw)
    }
  }

  // Execute deliveries.
  const okLines: string[] = []
  const errLines: string[] = []
  let uncertain = false

  for (const item of localPlan) {
    const input: Record<string, unknown> = { to: item.to, message: body }
    if (summary !== undefined) {
      input.summary = summary
    }
    let call
    try {
      call = await $.agent.call({
        tool: SEND_MESSAGE_TOOL,
        input,
        ...(e.agentId !== undefined ? { agentId: e.agentId } : {}),
      })
    } catch (err) {
      uncertain = true
      const msg = err instanceof Error ? err.message : String(err)
      errLines.push(`${item.raw}: ${msg}`)
      continue
    }
    if (call.deny !== undefined) {
      let msg = call.deny
      if (item.raw !== 'parent' && item.raw !== 'main' && /No agent named/i.test(msg)) {
        msg += await sminosHintForBareName($, session, item.raw)
      }
      errLines.push(`${item.raw}: ${msg}`)
    } else if (call.isError) {
      const rawErr = call.text ?? (typeof call.result === 'string' ? call.result : JSON.stringify(call.result))
      let msg = rawErr || 'SendMessage failed'
      if (item.raw !== 'parent' && item.raw !== 'main' && /No agent named/i.test(msg)) {
        msg += await sminosHintForBareName($, session, item.raw)
      }
      errLines.push(`${item.raw}: ${msg}`)
    } else {
      const text = call.text ?? (typeof call.result === 'string' ? call.result : `Sent to ${item.raw}`)
      okLines.push(text)
    }
  }

  if (sminosTargets.length > 0) {
    const argv = [cli($), 'say', '--require-session']
    if (e.agentId !== undefined) {
      argv.push('--from-agent', e.agentId)
    }
    if (channelRaw !== '') {
      argv.push('--channel-only', channelRaw)
    }
    for (const t of sminosTargets) {
      argv.push('--to', t)
    }
    argv.push('--', '-')
    try {
      const r = await $.process.run(argv, {
        stdin: body,
        env: { CLAUDE_CODE_SESSION_ID: session },
        timeoutMs: SAY_TIMEOUT_MS,
      })
      const res = sayResult(r)
      if (res.kind === 'deny') {
        errLines.push(res.text)
      } else {
        uncertain ||= res.kind === 'partial'
        okLines.push(res.text)
      }
    } catch (err) {
      uncertain = true
      const msg = err instanceof Error ? err.message : String(err)
      errLines.push(`sminos: ${msg}`)
    }
  }

  if (okLines.length === 0 && !uncertain) {
    return { deny: errLines.join('\n') || 'Message failed: nothing was sent.' }
  }
  const label = uncertain ? 'failed or uncertain' : 'failed'
  const all = [...okLines, ...errLines.map((l) => `${label}: ${l}`)]
  return { result: all.join('\n') }
}

// ------------------------------------------------------------------ AgentRegistry (C5)

export async function runAgentRegistry($: EngineInterface, e: object) {
  const session = await validSessionId($)
  if (!session) {
    return { deny: 'AgentRegistry requires a valid sminos session UUID.' }
  }
  const r = await $.process.run([cli($), 'registry', '-'], {
    stdin: JSON.stringify(argumentsOf(e)),
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: REGISTRY_TIMEOUT_MS,
  })
  if (r.exitCode === 0) {
    return { result: combinedOutput(r, '(nothing listed)') }
  }
  return { deny: combinedOutput(r, `AgentRegistry failed (exit ${r.exitCode})`) }
}

// ------------------------------------------------------------------ ListEnv (C6)

export async function runListEnv($: EngineInterface, e: { include_retired?: unknown }) {
  const session = await validSessionId($)
  if (!session) {
    return { deny: 'ListEnv requires a valid sminos session UUID.' }
  }
  const argv = [cli($), 'env']
  if (e.include_retired === true) {
    argv.push('--include-retired')
  }
  const r = await $.process.run(argv, {
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: ENV_TIMEOUT_MS,
  })
  if (r.exitCode === 0) {
    return { result: combinedOutput(r, '(no environments listed)') }
  }
  return { deny: combinedOutput(r, `ListEnv failed (exit ${r.exitCode})`) }
}

// ------------------------------------------------------------------ SearchSessions (C7)

type SearchSessionsInput = {
  query?: unknown
  org?: unknown
  here?: unknown
  project?: unknown
  machine?: unknown
  state?: unknown
  channel?: unknown
  all?: unknown
}

export async function runSearchSessions($: EngineInterface, e: SearchSessionsInput) {
  const session = await validSessionId($)
  if (!session) {
    return { deny: 'SearchSessions requires a valid sminos session UUID.' }
  }
  if (typeof e.query !== 'string' || e.query.trim() === '') {
    return { deny: 'SearchSessions requires a non-empty query.' }
  }
  const argv = [cli($), 'find', '--json', '--read-only']
  if (e.org === true) {
    argv.push('--org')
  }
  if (e.here === true) {
    argv.push('--here')
  }
  for (const key of ['project', 'machine', 'state', 'channel'] as const) {
    const value = e[key]
    if (value === undefined) continue
    if (typeof value !== 'string' || !value.trim()) {
      return { deny: `SearchSessions: ${key} must be a non-empty string.` }
    }
    if ((key === 'project' || key === 'machine') && !validSelector(value)) {
      return { deny: `SearchSessions: ${key} cannot contain empty comma-separated items.` }
    }
    argv.push(`--${key}`, value.trim())
  }
  if (e.all === true) {
    argv.push('--all')
  }
  argv.push('--', e.query.trim())

  const r = await $.process.run(argv, {
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: SEARCH_TIMEOUT_MS,
  })
  if (r.exitCode === 0 || r.exitCode === 4) {
    try {
      const parsed = JSON.parse(r.stdout) as Record<string, unknown>
      if (parsed && typeof parsed === 'object' && Array.isArray(parsed.matches)) {
        return { result: formatSearchResult(parsed) }
      }
    } catch {
      // Exit 4 without a valid find JSON payload means an invalid scope (e.g. unknown --project / --channel): deny!
    }
  }
  return { deny: combinedOutput(r, `SearchSessions failed (exit ${r.exitCode})`) }
}

// ------------------------------------------------------------------ StopThread (C8)

type StopThreadInput = {
  target?: unknown
  mode?: unknown
  force?: unknown
  purge?: unknown
  agentId?: string
}

export async function runStopThread($: EngineInterface, e: StopThreadInput) {
  const session = await validSessionId($)
  if (!session) {
    return { deny: 'StopThread requires a valid sminos session UUID.' }
  }
  if (typeof e.target !== 'string' || e.target.trim() === '') {
    return { deny: 'StopThread requires a non-empty target.' }
  }
  const target = e.target.trim()
  const mode = e.mode === undefined ? 'halt' : e.mode
  if (mode !== 'halt' && mode !== 'retire') {
    return { deny: 'StopThread: mode must be "halt" or "retire".' }
  }
  if (mode === 'halt' && e.purge !== undefined) {
    return { deny: 'StopThread: purge is only valid with mode: "retire".' }
  }
  if (mode === 'retire' && e.force !== undefined) {
    return { deny: 'StopThread: force is only valid with mode: "halt".' }
  }
  if (e.agentId !== undefined && target.toLowerCase() === 'self') {
    return { deny: 'StopThread from a subagent cannot stop or retire its parent main session; finish your turn or call mcp__doperpowers__end_run.' }
  }
  if (/\s/.test(target)) {
    return { deny: 'StopThread takes one thread target at a time (no spaces).' }
  }
  if (SCOPE_TOKENS.has(target.toLowerCase()) || ['org', 'here', 'all', 'log'].includes(target.toLowerCase())) {
    return { deny: `StopThread stops one thread, not a scope (${target}).` }
  }
  if (parseSubagentAddress(target) !== null) {
    return { deny: `StopThread stops threads, not subagents (${target}); use TaskStop for local subagents.` }
  }

  const argv = [cli($), 'stop-thread', '--mode', mode]
  if (e.force === true) {
    argv.push('--force')
  }
  if (e.purge === true) {
    argv.push('--purge')
  }
  if (e.agentId !== undefined) {
    argv.push('--from-agent', e.agentId)
  }
  argv.push('--', target)

  const r = await $.process.run(argv, {
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: STOP_TIMEOUT_MS,
  })
  if (r.exitCode === 0) {
    return { result: combinedOutput(r, `${mode} completed`) }
  }
  return { deny: combinedOutput(r, `StopThread failed (exit ${r.exitCode})`) }
}

// ------------------------------------------------------------------ registration

function failClosedResult(name: string, error: { kind?: string; message?: string }) {
  return {
    deny: `${name} failed: ${error.message ?? (error.kind === 'timeout' ? 'timed out' : 'unexpected hook error')}`,
  }
}

export function registerTools(on: On) {
  // Tell smns-guide.sh -> `sminos guide` that these mod tools are active.
  on('classic.SessionStart', { session_id: /^/ }, (_$, e, next) => next({ ...e, [TOOLS_MARK]: true } as typeof e))

  // Add top-level sminos tools into the tool pool.
  on('tool.list', async (_$, e, next) => {
    const listed = await next(e)
    return listed.value === undefined ? listed : { value: withSminosTools(listed.value) }
  })

  // Hide native SendMessage across all loops while keeping internal $.agent.call({ tool: 'SendMessage' }) alive.
  on('tool.offer', { tool: SEND_MESSAGE_TOOL }, () => ({ isOffered: false }))

  // Hide SpawnThread and StopThread from built-in read-only Explore / Plan loops.
  on('tool.offer', { tool: new RegExp(`^(?:${SPAWN_THREAD_TOOL}|${STOP_THREAD_TOOL})$`) }, (_$, e, next) =>
    e.subagentType === 'Explore' || e.subagentType === 'Plan' ? { isOffered: false } : next(e),
  )

  // One-sentence pointer from native Agent to SpawnThread.
  on('tool.describe', { tool: 'Agent' }, async (_$, e, next) => {
    const d = await next(e)
    if (d.description.includes(SPAWN_THREAD_TOOL)) {
      return d
    }
    return { ...d, description: `${d.description.trimEnd()}\n\n${AGENT_POINTER}` }
  })

  // Tool runners (each fails closed on error/timeout with a function literal `.catch` handler).
  on('tool.run', { tool: new RegExp(`^${SPAWN_THREAD_TOOL}$`) }, ($, e, next) => runSpawnThread($, e as SpawnThreadInput, next.signal)).catch(
    (_$, _e, next) => failClosedResult(SPAWN_THREAD_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${MESSAGE_TOOL}$`) }, ($, e) => runMessage($, e as MessageInput)).catch((_$, _e, next) =>
    failClosedResult(MESSAGE_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${AGENT_REGISTRY_TOOL}$`) }, ($, e) => runAgentRegistry($, e)).catch((_$, _e, next) =>
    failClosedResult(AGENT_REGISTRY_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${LIST_ENV_TOOL}$`) }, ($, e) => runListEnv($, e as { include_retired?: unknown })).catch((_$, _e, next) =>
    failClosedResult(LIST_ENV_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${SEARCH_SESSIONS_TOOL}$`) }, ($, e) => runSearchSessions($, e as SearchSessionsInput)).catch((_$, _e, next) =>
    failClosedResult(SEARCH_SESSIONS_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${STOP_THREAD_TOOL}$`) }, ($, e) => runStopThread($, e as StopThreadInput)).catch((_$, _e, next) =>
    failClosedResult(STOP_THREAD_TOOL, next.error),
  )
}
