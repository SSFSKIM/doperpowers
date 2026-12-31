import type { AgentInfo, EngineInterface, On } from 'claude-code'
import { atom, read } from 'claude-code'

import {
  AGENT_REGISTRY_TOOL,
  LIST_ENV_TOOL,
  MESSAGE_AGENT_TOOL,
  SCOPE_TOKENS,
  SEARCH_THREADS_TOOL,
  SEND_MESSAGE_AGENT_TOOL,
  SPAWN_THREAD_TOOL,
  STOP_THREAD_TOOL,
  TOOLS_MARK,
  formatSearchResult,
  isLogDestination,
  logRefusal,
  parseSpecialDestination,
  parseSubagentAddress,
  validateSminosTarget,
  withSminosTools,
} from './tools-schema'
import type { Delivery, Recipient, SayReport, SayVerdict } from './message-row'
import { addressed, cut, localOutcome, messageRow, messageView, plain, reportOutcomes, reportText, sayOutcomes, sayReport } from './message-row'
import { runCli } from './run'
import { spawnRow, spawnView } from './spawn-row'
import {
  RELAY_SAID,
  STILL_STOPPED,
  TO_MAIN_SAID,
  hasWrittenSinceStop,
  isHeldByStop,
  isStopRefusal,
  noteToldOwnSend,
  registerStopped,
  relayText,
  sendToOwnInbox,
  showHeld,
  toMainText,
  useOwnSend,
} from './stopped'

/**
 * Dedicated sminos mod tools (docs/doperpowers/specs/2026-12-18-sminos-mod-tools-design.md):
 *   Eager:    MessageAgent (native SendMessage in no subagent's list via tool.offer), AgentRegistry (replaces ListAgents)
 *   Deferred: SpawnThread, ListEnv, SearchThreads, StopThread
 *
 * Registration & engine-verified behaviors (Claude Code 2.1.352):
 * - One `tool.list` hook atomically removes `ListAgents` and adds all six tools.
 * - `tool.offer` lists `SendMessage` to the main conversation alone (a model's call of it still runs) while preserving internal
 *   `$.agent.call({ tool: 'SendMessage', input, agentId })` for local delivery
 *   (keeping exact `<agent-message from="...">` attribution, ended-subagent revival,
 *   and `resume-agent.ts` alias handling).
 * - `tool.offer` hides `SpawnThread` and `StopThread` from built-in `Explore` / `Plan` loops.
 * - `tool.describe` names `MessageAgent` where native `Agent`'s text names `SendMessage`.
 * - A model's own `SendMessage` to an @ address or several recipients (engines that still let it call SendMessage) is
 *   refused at `tool.call` with the MessageAgent call to make instead, and SendMessage's text points sminos sends at
 *   MessageAgent (`tool.describe`).
 * - `classic.SessionStart` attaches `sminos_tools: true` so `sminos guide` teaches these tools.
 * - Every `tool.run` hook carries a `.catch` handler that fails closed with `{ deny }`.
 */

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
const THREAD_WITHIN_S = 5
const THREAD_TIMEOUT_MS = 120_000
const ACK_TIMEOUT_MS = 10_000
const SAY_TIMEOUT_MS = 120_000
/** When a `say --to --json` answers by, itself, with what was recorded and what never will be (sminos.py's SAY_BY). */
const SAY_BY_MS = 100_000
const REGISTRY_TIMEOUT_MS = 120_000
const ENV_TIMEOUT_MS = 90_000
const SEARCH_TIMEOUT_MS = 150_000
const STOP_TIMEOUT_MS = 120_000
const LINK_TIMEOUT_MS = 30_000
const PEER_RESULTS = 'For a remote operation, `sminos peer-result` lists this session’s requests.'

/** The engine's words for a subagent it has no transcript of, and an id of the form it gives one. */
const NO_TRANSCRIPT = /No transcript found for agent ID/
const LEFT_BEHIND_ID = /^a[0-9a-f]{16}$/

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
  host?: unknown
  cwd?: unknown
  channel?: unknown
  model?: unknown
  effort?: unknown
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
  machineRef?: string
  channels?: string[]
  note?: string
  unreachable?: string
  reason?: string
  where?: string
}

/** What the model reads of a spawn; its row reads the outcome back from each one's opening words (`OUTCOMES`, spawn-row.tsx). */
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
      parts.push(`Address: ${o.address} — reach it with MessageAgent({ to: "${o.address}", message: "..." }). It reports back by message; no automatic completion notice will arrive.`)
    } else {
      parts.push(`No cross-machine address is available: ${o.unreachable ?? 'its machine does not carry its project'}.`)
    }
    if (o.note) {
      parts.push(`Note: ${o.note}.`)
    }
    if (o.address) {
      parts.push(`Use StopThread({ target: "${o.address}", mode: "halt" | "retire" }) to halt or retire it.`)
    }
    // A hint for MAWS to join to its own authorized listing, never lookup by alias or short id.
    const hint = o.address && o.machineRef && o.session ? `\n[sminos: started ${o.machineRef}/${o.session}]` : ''
    return { result: parts.join(' ') + hint }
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
  const argv: string[] = [cli($), 'spawn', '--thread', '--within', String(THREAD_WITHIN_S)]
  for (const key of ['name', 'host', 'cwd', 'model', 'effort'] as const) {
    const value = e[key]
    if (value === undefined) continue
    if (typeof value !== 'string' || !value.trim()) {
      return { deny: `SpawnThread: ${key} cannot be blank.` }
    }
    if (key === 'host' && value.trim().toLowerCase() === 'new') {
      return { deny: 'SpawnThread does not create VMs: run `devcloud vm up --enroll` in Bash, then pass the new VM name as `host`.' }
    }
    argv.push(key === 'name' ? '--alias' : `--${key}`, value.trim())
  }
  if (e.channel !== undefined) {
    if (Array.isArray(e.channel)) {
      if (e.channel.length === 0) {
        argv.push('--no-channel')
      } else {
        for (const channel of e.channel) {
          if (typeof channel !== 'string' || !channel.trim()) {
            return { deny: 'SpawnThread: channel entries must be non-empty strings.' }
          }
          argv.push('--channel', channel.trim())
        }
      }
    } else if (typeof e.channel === 'string') {
      if (!e.channel.trim()) {
        return { deny: 'SpawnThread: channel cannot be blank (pass [] to opt out of inheriting).' }
      }
      argv.push('--channel', e.channel.trim())
    } else {
      return { deny: 'SpawnThread: channel must be a non-empty string, an array of channel names, or [] to opt out of inheriting.' }
    }
  }
  if (e.agentId !== undefined) {
    argv.push('--subagent', e.agentId)
  }
  argv.push('--', '-')

  // An omitted or relative cwd (`~/…` included: nothing expands it locally) is the caller's directory, and a remote
  // one is derived from its checkout: the spawn is never started again elsewhere.
  const placed = typeof e.cwd === 'string' && e.cwd.trim().startsWith('/')
  const r = await runCli(
    $,
    argv,
    {
      stdin: e.prompt,
      env: { CLAUDE_CODE_SESSION_ID: session },
      timeoutMs: THREAD_TIMEOUT_MS,
    },
    { stays: !placed || e.host !== undefined },
  )
  const line = r.stdout.trimEnd().split('\n').at(-1) ?? ''
  let outcome: SpawnOutcome
  try {
    outcome = JSON.parse(line) as SpawnOutcome
  } catch {
    const said = combinedOutput(r, `exit ${r.exitCode}`)
    const next = e.host ? PEER_RESULTS : 'Check AgentRegistry before retrying.'
    return { deny: `SpawnThread: outcome could not be parsed (${said}). ${next}` }
  }

  // Two-phase fast-return ack: only confirm synchronous delivery if this hook has not been aborted.
  // If aborted before thread-ack completes, worker/duty() falls back to delivering once via SPAWN_MARK.
  if ((outcome.outcome === 'started' || outcome.outcome === 'unknown') && typeof outcome.request === 'string') {
    if (signal?.aborted) {
      return { deny: 'SpawnThread aborted before returning outcome; outcome will arrive by message.' }
    }
    try {
      await runCli($, [cli($), 'thread-ack', outcome.request], { timeoutMs: ACK_TIMEOUT_MS })
    } catch {
      // Do not fail the already-settled result; worst case SPAWN_MARK fallback delivers once.
    }
  }
  return formatSpawnOutcome(outcome)
}

// ------------------------------------------------------------------ MessageAgent (C2)

type MessageAgentInput = {
  message?: unknown
  to?: unknown
  agentId?: string
  tool_use_id?: string
}

/**
 * What each MessageAgent call recorded of its recipients as it ran, by its
 * call's id, for the call's row (`message-row.tsx`): who each is and what
 * became of the message for it. Kept for this process only: a row drawn
 * after a reload or a resume reads the result text instead.
 */
const deliveries = new Map<string, Delivery>()
const DELIVERIES_KEPT = 500

/** Two spellings of one recipient (a name and its id) draw as one line. */
function noteDelivery(id: string | undefined, recipients: Recipient[], isPartial = false) {
  if (id === undefined || recipients.length === 0) return
  const seen = new Set<string>()
  const once = recipients.filter((r) => {
    const key = JSON.stringify([r.name, r.detail, r.status])
    return seen.has(key) ? false : (seen.add(key), true)
  })
  deliveries.set(id, { recipients: once, ...(isPartial && { isPartial: true as const }) })
  if (deliveries.size > DELIVERIES_KEPT) deliveries.delete(deliveries.keys().next().value as string)
}

/** A local recipient as the row names it: its own name and task, from the agents' list as the call ran. */
function localRecipient(raw: string, agentId: string | null, agents: AgentInfo[]): Recipient {
  if (agentId === null) return { name: raw === 'main' ? 'main session' : raw, ...(raw === 'parent' && { detail: 'main session' }) }
  const agent = agents.find((a) => a.id === agentId)
  if (agent === undefined) return { name: raw }
  const task = agent.description.trim() === '' ? undefined : cut(agent.description, 60)
  if (raw === 'parent') {
    const kind = agent.name ?? agent.type
    return { name: 'parent', detail: task === undefined ? kind : `${kind} · "${task}"` }
  }
  // A subagent spawned without a name is known by its task, as its own row shows it; its id says nothing to a person.
  if (agent.name === undefined) return task === undefined ? { name: raw, detail: agent.type } : { name: task, detail: agent.type }
  return { name: agent.name, detail: task === undefined ? agent.type : `${agent.type} · "${task}"` }
}

/**
 * A local recipient of a row with no record, named from the agents this
 * process knows now: by id, teammate address or a name one agent holds, as
 * the call would have resolved it. `parent` needs the calling loop, which
 * the row does not carry.
 */
export function knownLocal(agents: AgentInfo[]): (raw: string) => Recipient {
  return (raw) => {
    if (raw === 'main') return localRecipient(raw, null, agents)
    if (raw === 'parent') return plain(raw)
    // resolveLocalEndpoint's order: the spelling as written, then without a resume pin.
    const base = raw.replace(/\s+\[[a-z0-9]+\]$/i, '').trim()
    for (const address of base === raw ? [raw] : [raw, base]) {
      const byName = agents.filter((a) => a.name === address)
      const agent = agents.find((a) => a.id === address) ?? agents.find((a) => a.teammateId === address) ?? (byName.length === 1 ? byName[0] : undefined)
      if (agent !== undefined) return localRecipient(raw, agent.id, agents)
    }
    return plain(raw)
  }
}

/** The engine's SendMessage answer when it says the message was not delivered (`{"success":false,"message":…}`). */
function refusedAnswer(text: string): string | undefined {
  try {
    const parsed = JSON.parse(text) as { success?: unknown; message?: unknown }
    return parsed?.success === false ? (typeof parsed.message === 'string' && parsed.message !== '' ? parsed.message : 'not delivered') : undefined
  } catch {
    return undefined
  }
}

function validSelector(raw: unknown): raw is string {
  return typeof raw === 'string' && raw.split(',').every((part) => part.trim() !== '')
}

function resolveLocalEndpoint(raw: string, agents: AgentInfo[], callerAgentId: string | undefined): { to: string; agentId: string | null } | { error: string } {
  if (raw === 'parent') {
    if (callerAgentId === undefined) {
      return { error: 'Cannot message "parent" from the main session (there is no parent loop).' }
    }
    const self = agents.find((a) => a.id === callerAgentId)
    const target = self?.parentId ?? 'main'
    return { to: target, agentId: target === 'main' ? null : target }
  }
  if (raw === 'main') {
    if (callerAgentId === undefined) {
      return { error: 'Cannot message "main" from the main session.' }
    }
    return { to: 'main', agentId: null }
  }
  // Match resume-agent's pin suffix for identity only. SendMessage needs the original spelling.
  const base = raw.replace(/\s+\[[a-z0-9]+\]$/i, '').trim()
  for (const address of base === raw ? [raw] : [raw, base]) {
    const agent = agents.find((a) => a.id === address) ?? agents.find((a) => a.teammateId === address)
    if (agent) {
      return { to: raw, agentId: agent.id }
    }
    const byName = agents.filter((a) => a.name === address)
    if (byName.length === 1) {
      return { to: raw, agentId: byName[0]!.id }
    }
  }
  // An ended agent may be absent from the list but still revivable by ID from disk.
  return { to: raw, agentId: base }
}

async function sminosHintForBareName($: EngineInterface, session: string, bareName: string): Promise<string> {
  if (bareName.includes(' ') || bareName.startsWith('@')) {
    return ''
  }
  const lower = bareName.toLowerCase()
  if (lower === 'all' || lower === 'here' || lower === 'org') {
    return ` (for a sminos broadcast, retry MessageAgent with to: "@${lower}")`
  }
  if (!session || lower === 'log') {
    return ''
  }
  try {
    const r = await runCli($, [cli($), 'who', `@${bareName}`], {
      env: { CLAUDE_CODE_SESSION_ID: session },
      timeoutMs: 5_000,
    })
    if (r.exitCode === 0) {
      return ` (sminos has a thread matching "@${bareName}" — retry MessageAgent with to: "@${bareName}")`
    }
  } catch {
    // Advisory hint only.
  }
  return ''
}

/** sminos' run read from its `--json` report: refused where nothing was sent, partial where it exited otherwise but 0. */
function reportResult(r: { exitCode: number; stderr: string }, report: SayReport): { kind: 'ok' | 'partial' | 'deny'; text: string } {
  const text = reportText(report, r.stderr)
  return { kind: r.exitCode === 0 ? 'ok' : report.nothing_sent ? 'deny' : 'partial', text }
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

const SEND_MESSAGE_NOTE =
  'Use MessageAgent instead, for subagents too; this one is for the case where MessageAgent says a stopped subagent needs your own SendMessage. It refuses sminos @ addresses (a thread, a channel, a `[sminos chat …]` frame\'s reply tag) and broadcasts.'
/**
 * The refusal of a model's SendMessage to sminos recipients, naming the MessageAgent call to make instead: the engine's
 * SendMessage takes one local name. The recipients are given as MessageAgent takes them (a list as an array). A former log
 * destination among them, which MessageAgent refuses too, is answered with that refusal.
 */
export function sendMessageRefusal(to: unknown): string {
  const parsed = jsonList(to) ?? (Array.isArray(to) ? to : undefined)
  // A lone recipient is given as a string: MessageAgent takes a broadcast only so.
  const listed = parsed?.length === 1 ? String(parsed[0]).trim() : parsed
  const log = (parsed ?? [to]).map((t) => String(t).trim()).find(isLogDestination)
  if (log !== undefined) return logRefusal(log)
  const shown = JSON.stringify(listed ?? (typeof to === 'string' ? to.trim() : to))
  return `SendMessage reaches local agents only. Call MessageAgent with { to: ${shown}, message: <the same message> } instead.`
}

/** Whether a SendMessage `to` names more than one local agent's bare name: an @ address, an array, or a JSON array string. */
export function peerBound(to: unknown): boolean {
  if (Array.isArray(to) || jsonList(to) !== undefined) return true
  return typeof to === 'string' && to.trim().startsWith('@')
}

/** A string that is a JSON array of strings, as that array; anything else, undefined. */
export function jsonList(to: unknown): string[] | undefined {
  if (typeof to !== 'string' || !/^\s*\[/.test(to)) return undefined
  try {
    const parsed: unknown = JSON.parse(to)
    return Array.isArray(parsed) && parsed.length > 0 && parsed.every((t) => typeof t === 'string') ? parsed : undefined
  } catch {
    return undefined
  }
}

/** A local recipient spelled as a cross-session address without its `@` (`<project>/<short>`), when no local agent has that name. */
function unmarkedAddress(raw: string, agents: AgentInfo[]): string | undefined {
  if (!raw.includes('/')) return undefined
  const base = raw.replace(/\s+\[[a-z0-9]+\]$/i, '').trim()
  if (agents.some((a) => [a.id, a.teammateId, a.name].some((n) => n === raw || n === base))) return undefined
  if (isLogDestination(`@${raw}`)) return logRefusal(`@${raw}`)
  return `MessageAgent: "${raw}" is no local agent; a session or channel address starts with @ (to: "@${raw}").`
}

/** The engine's refusal of a recipient that is not one local name, said in MessageAgent's terms. */
function explainBareName(msg: string, raw: string): string {
  if (!/bare teammate name/i.test(msg)) return msg
  return `"${raw}" is not a local agent name. Give a session or channel with @ (to: "@<alias>" or "@<project>/<short>"), and several recipients as an array, not a string.`
}

type LocalSend = { to: string; message: string; agentId?: string }

/** Whether a SendMessage's local recipient is at work: a message to it wakes nothing. */
async function isAtWork($: EngineInterface, to: string): Promise<boolean> {
  const base = to.replace(/\s+\[[a-z0-9]+\]$/i, '').trim()
  return (await $.agent.list()).some(
    (a) => [a.id, a.teammateId, a.name].some((n) => n === to || n === base) && ['running', 'pending', 'waiting'].includes(a.status),
  )
}

/** One local delivery through the engine's SendMessage: its answer, and `failure`, what it said when nothing was delivered. */
async function sendLocal($: EngineInterface, { to, message, agentId }: LocalSend): Promise<{ text: string; failure?: string }> {
  const call = await $.agent.call({
    tool: SEND_MESSAGE_AGENT_TOOL,
    input: { to, message },
    ...(agentId !== undefined ? { agentId } : {}),
  })
  if (call.deny !== undefined) return { text: '', failure: call.deny }
  if (call.isError) {
    const said = call.text ?? (typeof call.result === 'string' ? call.result : JSON.stringify(call.result))
    return { text: '', failure: said || 'SendMessage failed' }
  }
  const text = call.text ?? (typeof call.result === 'string' ? call.result : `Sent to ${to}`)
  // The engine answers without an error when it could not deliver (a stopped session's agent not resumed).
  const failure = refusedAnswer(text)
  return failure === undefined ? { text } : { text, failure }
}

/**
 * sendLocal, and once more for a subagent this session left behind when it was moved to the background: the engine
 * finds no transcript for one it did not carry over, and `sminos left-behind link` puts the transcript within reach
 * where the session it was moved from holds it and nothing runs it (sminos_left_behind.py). Any loop's message
 * does so: the subagent that started it is the likeliest to call it back. With nothing to link, the engine's answer
 * stands, with the reason where sminos has one.
 */
async function sendLocalCarrying($: EngineInterface, session: string, send: LocalSend, agent: string | null) {
  const first = await sendLocal($, send)
  if (first.failure === undefined || agent === null || !session || !LEFT_BEHIND_ID.test(agent) || !NO_TRANSCRIPT.test(first.failure)) {
    return first
  }
  let answer: { linked?: unknown; why?: unknown }
  try {
    const r = await runCli($, [cli($), 'left-behind', 'link', agent], {
      env: { CLAUDE_CODE_SESSION_ID: session },
      timeoutMs: LINK_TIMEOUT_MS,
    })
    answer = JSON.parse(r.stdout) as typeof answer
  } catch {
    return first
  }
  if (answer.linked === true) return sendLocal($, send)
  return typeof answer.why === 'string' && answer.why !== '' ? { ...first, failure: `${first.failure} (sminos: ${answer.why})` } : first
}

export async function runMessageAgent($: EngineInterface, e: MessageAgentInput) {
  if (typeof e.message !== 'string' || e.message.trim() === '') {
    return { deny: 'MessageAgent requires a non-empty message body.' }
  }
  const body = e.message

  // A model that encodes the list as a JSON string (`"[\"@a\", \"@b\"]"`) means the list.
  const to = jsonList(e.to) ?? e.to
  const rawList = typeof to === 'string' ? [to] : Array.isArray(to) ? to : null
  if (rawList === null || rawList.length === 0) {
    return { deny: 'MessageAgent: `to` must be a non-empty string or array of recipient strings.' }
  }
  const normalized: string[] = []
  for (const item of rawList) {
    if (typeof item !== 'string' || item.trim() === '') {
      return { deny: 'MessageAgent: every recipient in `to` must be a non-empty string.' }
    }
    normalized.push(item.trim())
  }

  // Single-string broadcast destinations (`@all`, `@<ch-or-proj>/all`, `@here`, `@org`); `@log` and `@<ch>/log` are refused.
  if (typeof to === 'string') {
    const special = parseSpecialDestination(normalized[0]!)
    if (special?.kind === 'log') {
      return { deny: logRefusal(normalized[0]!) }
    }
    if (special !== null) {
      const session = await validSessionId($)
      if (!session) {
        return { deny: 'MessageAgent broadcast requires a valid sminos session UUID.' }
      }
      const argv = [cli($), 'say', '--require-session', '--broadcast']
      if (e.agentId !== undefined) {
        argv.push('--from-agent', e.agentId)
      }
      if (special.mode === 'org') {
        argv.push('--org')
      } else if (special.mode === 'here') {
        argv.push('--here')
      } else if (special.mode === 'named') {
        argv.push(`--broadcast-in=${special.target}`)
      }
      argv.push('--', '-')
      try {
        const r = await runCli($, argv, {
          stdin: body,
          env: { CLAUDE_CODE_SESSION_ID: session },
          timeoutMs: SAY_TIMEOUT_MS,
        })
        const res = sayResult(r)
        noteDelivery(e.tool_use_id, sayOutcomes([normalized[0]!], res.text, res.kind), res.kind === 'partial')
        return res.kind === 'deny' ? { deny: res.text } : { result: res.text }
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err)
        noteDelivery(e.tool_use_id, sayOutcomes([normalized[0]!], msg, 'thrown'), true)
        return { result: `Outcome uncertain: ${msg}. The broadcast may already have been delivered: sent again, it may arrive twice.` }
      }
    }
  }

  // Individual recipient mode: validate ALL recipients up front before any delivery runs.
  const localRaw: string[] = []
  const sminosRaw: string[] = []
  const targetOf = new Map<string, string>() // each @ recipient as written -> the address sminos is given
  for (const r of normalized) {
    if (r.startsWith('@')) {
      const error = validateSminosTarget(r)
      if (error) {
        return { deny: error }
      }
      // TAG_RE quotes the whole tag, not just the qualified alias, and has no literal quote escape.
      if (r.slice(0, -1).includes('\\"')) {
        return { deny: 'MessageAgent: sminos cannot address names containing a literal double quote.' }
      }
      const target = r.replace(/^@([\p{L}\p{N}_.-]+\/)"/u, '@"$1')
      sminosRaw.push(target)
      targetOf.set(r, target)
    } else {
      localRaw.push(r)
    }
  }

  const session = sminosRaw.length > 0 || localRaw.length > 0 ? await validSessionId($) : ''
  if (sminosRaw.length > 0 && !session) {
    return { deny: 'MessageAgent to sminos @ addresses requires a valid sminos session UUID.' }
  }

  // Resolve and deduplicate local recipients up front.
  const agents = localRaw.length > 0 ? await $.agent.list() : []
  const localPlan: Array<{ raw: string; to: string; agentId: string | null }> = []
  const localAgentIds = new Set<string | null>() // null is the main loop
  const agentOf = new Map<string, string | null>() // each local recipient as written -> the loop it reaches
  for (const raw of localRaw) {
    const unmarked = unmarkedAddress(raw, agents)
    if (unmarked !== undefined) {
      return { deny: unmarked }
    }
    const resolved = resolveLocalEndpoint(raw, agents, e.agentId)
    if ('error' in resolved) {
      return { deny: resolved.error }
    }
    agentOf.set(raw, resolved.agentId)
    if (!localAgentIds.has(resolved.agentId)) {
      localAgentIds.add(resolved.agentId)
      localPlan.push({ raw, to: resolved.to, agentId: resolved.agentId })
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
  // Each delivery's outcome as the row draws it (message-row.tsx): a local one's by the loop it reached, the @ addresses'
  // by sminos' line for each and its run's verdict.
  const localOutcomes = new Map<string | null, Pick<Recipient, 'status' | 'isFailed'>>()
  let sminosOutcomes: Recipient[] = []
  // The local recipients the engine refused because the person stopped the session (stopped.tsx).
  const stopped: typeof localPlan = []

  for (const item of localPlan) {
    let sent
    try {
      sent = await sendLocalCarrying($, session, { to: item.to, message: body, agentId: e.agentId }, item.agentId)
    } catch (err) {
      uncertain = true
      const msg = err instanceof Error ? err.message : String(err)
      errLines.push(`${item.raw}: ${msg}`)
      localOutcomes.set(item.agentId, { status: cut(`outcome uncertain: ${msg}`), isFailed: true })
      continue
    }
    if (sent.failure === undefined) {
      okLines.push(sent.text)
      localOutcomes.set(item.agentId, localOutcome(sent.text))
      continue
    }
    if (isStopRefusal(sent.failure)) {
      stopped.push(item)
      continue
    }
    let msg = explainBareName(sent.failure, item.raw)
    if (item.raw !== 'parent' && item.raw !== 'main' && /No agent named/i.test(msg)) {
      msg += await sminosHintForBareName($, session, item.raw)
    }
    errLines.push(`${item.raw}: ${msg}`)
    localOutcomes.set(item.agentId, { status: cut(msg), isFailed: true })
  }

  if (stopped.length > 0) {
    const failed = (items: typeof stopped, msg: string, status: string) => {
      if (items.length === 0) return
      errLines.push(`${items.map((item) => item.raw).join(', ')}: ${msg}`)
      for (const item of items) localOutcomes.set(item.agentId, { status, isFailed: true })
    }
    const toMain = stopped.filter((item) => item.agentId === null)
    const toAgents = stopped.filter((item) => item.agentId !== null)
    const ids = toAgents.map((item) => item.agentId ?? item.to)
    const isWritten = await hasWrittenSinceStop($)
    if (isWritten && toAgents.length > 0) showHeld($)
    if (!isWritten) {
      failed(stopped, STILL_STOPPED, 'not sent: the session was stopped')
    } else if (e.agentId === undefined) {
      if (toAgents.length > 0) noteToldOwnSend()
      failed(toAgents, useOwnSend(ids), 'not sent: needs SendMessage after the stop')
    } else {
      const description = agents.find((a) => a.id === e.agentId)?.description
      const from = { id: e.agentId, ...(description !== undefined && { description }) }
      const inbox = async (items: typeof stopped, text: string, said: string, status: string) => {
        if (items.length === 0) return
        // Asked again before each: the person may have stopped the session while the one before was sent.
        if (!(await hasWrittenSinceStop($))) return failed(items, STILL_STOPPED, 'not sent: the session was stopped')
        try {
          const why = await sendToOwnInbox($, cli($), session, text)
          if (why !== undefined) return failed(items, `not sent: ${why}`, cut(`not sent: ${why}`))
          if (items === toAgents) noteToldOwnSend()
          okLines.push(`${items.map((item) => item.raw).join(', ')}: ${said}`)
          for (const item of items) localOutcomes.set(item.agentId, { status })
        } catch (err) {
          uncertain = true
          const msg = err instanceof Error ? err.message : String(err)
          failed(items, msg, cut(`outcome uncertain: ${msg}`))
        }
      }
      await inbox(toMain, toMainText(from, body), TO_MAIN_SAID, 'put in its inbox (arrival not confirmed)')
      await inbox(
        toAgents,
        relayText(from, ids, body),
        RELAY_SAID,
        'put in the main session\'s inbox to send on (arrival not confirmed)',
      )
    }
  }

  if (sminosTargets.length > 0) {
    // `--json`: one entry each target, in order, so each @ address has its own outcome however it was spelled.
    const argv = [cli($), 'say', '--require-session', '--json']
    if (e.agentId !== undefined) {
      argv.push('--from-agent', e.agentId)
    }
    for (const t of sminosTargets) {
      argv.push('--to', t)
    }
    argv.push('--', '-')
    try {
      const r = await runCli($, argv, {
        stdin: body,
        env: { CLAUDE_CODE_SESSION_ID: session, SMINOS_SAY_BY: String((Date.now() + SAY_BY_MS) / 1000) },
        timeoutMs: SAY_TIMEOUT_MS,
      })
      const report = sayReport(r.stdout)
      const res = report === undefined ? sayResult(r) : reportResult(r, report)
      sminosOutcomes = (report !== undefined ? reportOutcomes(sminosTargets, report) : undefined) ?? sayOutcomes(sminosTargets, res.text, res.kind)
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
      sminosOutcomes = sayOutcomes(sminosTargets, msg, 'thrown' satisfies SayVerdict)
    }
  }

  // Each recipient as written, in order: one a local delivery already served (a second spelling, or this session's own
  // subagent by its @ address) takes that delivery's outcome.
  noteDelivery(
    e.tool_use_id,
    normalized.map((raw): Recipient => {
      if (!raw.startsWith('@')) {
        const agentId = agentOf.get(raw) ?? null
        return { ...localRecipient(raw, agentId, agents), ...localOutcomes.get(agentId) }
      }
      const target = targetOf.get(raw) ?? raw
      const at = sminosTargets.indexOf(target)
      if (at >= 0) return sminosOutcomes[at] ?? { name: addressed(raw).name }
      const sub = parseSubagentAddress(target)
      const { match: _match, special: _special, ...named } = addressed(raw)
      return { ...named, ...(sub !== null ? localOutcomes.get(sub.agent) : undefined) }
    }),
    uncertain || errLines.length > 0,
  )

  if (okLines.length === 0 && !uncertain) {
    return { deny: errLines.join('\n') || 'MessageAgent failed: nothing was sent.' }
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
  const r = await runCli($, [cli($), 'registry', '-'], {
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
  const r = await runCli($, argv, {
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: ENV_TIMEOUT_MS,
  })
  if (r.exitCode === 0) {
    return { result: combinedOutput(r, '(no environments listed)') }
  }
  return { deny: combinedOutput(r, `ListEnv failed (exit ${r.exitCode})`) }
}

// ------------------------------------------------------------------ SearchThreads (C7)

type SearchThreadsInput = {
  query?: unknown
  scope?: unknown
  host?: unknown
  all?: unknown
}

function parseStringOrList(raw: unknown, label: string): { items: string[] } | { error: string } {
  if (typeof raw === 'string') {
    const s = raw.trim()
    if (!s) return { error: `${label} must be a non-empty string or array of non-empty strings.` }
    return { items: [s] }
  }
  if (Array.isArray(raw) && raw.length > 0) {
    const items: string[] = []
    for (const entry of raw) {
      if (typeof entry !== 'string' || !entry.trim()) {
        return { error: `${label} must be a non-empty string or array of non-empty strings.` }
      }
      items.push(entry.trim())
    }
    return { items }
  }
  return { error: `${label} must be a non-empty string or array of non-empty strings.` }
}

export async function runSearchThreads($: EngineInterface, e: SearchThreadsInput) {
  const session = await validSessionId($)
  if (!session) {
    return { deny: 'SearchThreads requires a valid sminos session UUID.' }
  }
  if (typeof e.query !== 'string' || e.query.trim() === '') {
    return { deny: 'SearchThreads requires a non-empty query.' }
  }
  const argv = [cli($), 'find', '--json', '--read-only']
  if (e.scope !== undefined) {
    const parsed = parseStringOrList(e.scope, 'SearchThreads: scope')
    if ('error' in parsed) {
      return { deny: parsed.error }
    }
    if (parsed.items.some((s) => s.toLowerCase() === 'org')) {
      if (parsed.items.length > 1) {
        return { deny: 'SearchThreads: scope "org" must be passed alone.' }
      }
      argv.push('--org')
    } else {
      for (const item of parsed.items) {
        argv.push(`--scope=${item}`)
      }
    }
  }
  if (e.host !== undefined) {
    const parsed = parseStringOrList(e.host, 'SearchThreads: host')
    if ('error' in parsed) {
      return { deny: parsed.error }
    }
    let here = false
    const machines: string[] = []
    for (const raw of parsed.items) {
      if (!validSelector(raw)) {
        return { deny: 'SearchThreads: host cannot contain empty comma-separated items.' }
      }
      for (const part of raw.split(',').map((s) => s.trim())) {
        if (part.toLowerCase() === 'local') {
          here = true
        } else if (!machines.includes(part)) {
          machines.push(part)
        }
      }
    }
    if (here) {
      argv.push('--here')
    }
    if (machines.length > 0) {
      argv.push('--machine', machines.join(','))
    }
  }
  if (e.all !== undefined) {
    if (typeof e.all !== 'boolean') {
      return { deny: 'SearchThreads: all must be a boolean.' }
    }
    if (e.all) {
      argv.push('--all')
    }
  }
  argv.push('--', e.query.trim())

  const r = await runCli($, argv, {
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
  return { deny: combinedOutput(r, `SearchThreads failed (exit ${r.exitCode})`) }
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
  if (/[,:;]$/.test(target)) {
    return { deny: `StopThread: target cannot end with punctuation (${target}).` }
  }
  if (
    SCOPE_TOKENS.has(target.toLowerCase()) ||
    ['org', 'here', 'all', 'log'].includes(target.toLowerCase()) ||
    parseSpecialDestination(target) !== null
  ) {
    return { deny: `StopThread stops one thread, not a scope or broadcast destination (${target}).` }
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

  const r = await runCli($, argv, {
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: STOP_TIMEOUT_MS,
  })
  if (r.exitCode === 0) {
    return { result: combinedOutput(r, `${mode} completed`) }
  }
  return { deny: combinedOutput(r, `StopThread: outcome unknown for ${target} (exit ${r.exitCode}). ${PEER_RESULTS}`) }
}

// ------------------------------------------------------------------ registration

function failClosedResult(name: string, error: { kind?: string; message?: string }) {
  const hint = name === SPAWN_THREAD_TOOL || name === STOP_THREAD_TOOL ? ` ${PEER_RESULTS}` : ''
  return {
    deny: `${name} failed: ${error.message ?? (error.kind === 'timeout' ? 'timed out' : 'unexpected hook error')}${hint}`,
  }
}

/** The Agent tool's text with MessageAgent where it names SendMessage. */
export function agentDescription(text: string): string {
  return text.replace(/ \(or SendMessage\)/g, '').replace(/\bSendMessage\b/g, MESSAGE_AGENT_TOOL)
}

export function registerTools(on: On) {
  // Tell smns-guide.sh -> `sminos guide` that these mod tools are active.
  on('classic.SessionStart', { session_id: /^/ }, (_$, e, next) => next({ ...e, [TOOLS_MARK]: true } as typeof e))

  // Add top-level sminos tools into the tool pool.
  on('tool.list', async (_$, e, next) => {
    const listed = await next(e)
    return listed.value === undefined ? listed : { value: withSminosTools(listed.value) }
  })

  // Native SendMessage is in no subagent's list (MessageAgent delivers through it, $.agent.call), but a model that calls it
  // still runs it: a loop whose list predates that still lists it, the engine's own text names it, and refusing the
  // call left such a loop with no way to send (a nested subagent's search found SendMessage, never MessageAgent). The
  // main conversation's list keeps it, a deferred name ToolSearch loads: after a person's Stop its own SendMessage alone
  // wakes a subagent (stopped.tsx), and a tool withheld from a loop's list can be neither found nor called there.
  on('tool.offer', { tool: SEND_MESSAGE_AGENT_TOOL }, (_$, e) => ({ isOffered: e.for === 'call' || e.agentId === undefined }))

  // A SendMessage to an @ address, or to several, is refused with the MessageAgent call to make: the engine's SendMessage
  // takes one local name, and Claude Code's own frame around a peer's message says to reply with SendMessage. A bare
  // name goes on to the engine, MessageAgent's own local delivery included; but while the person's Stop holds, a model's
  // own send wakes nothing (stopped.tsx): the engine would let it.
  on('tool.call', { tool: SEND_MESSAGE_AGENT_TOOL }, async ($, e, next) => {
    const { to } = e as unknown as MessageAgentInput
    if (peerBound(to)) return { deny: sendMessageRefusal(to) }
    // A plugin's call, MessageAgent's among them, is the engine's to refuse.
    if (typeof to === 'string' && next.origin.plugin === 'engine' && (await isHeldByStop($)) && !(await isAtWork($, to))) {
      return { deny: `${to}: ${STILL_STOPPED}` }
    }
    return next(e)
  })

  // Hide SpawnThread and StopThread from built-in read-only Explore / Plan loops.
  on('tool.offer', { tool: new RegExp(`^(?:${SPAWN_THREAD_TOOL}|${STOP_THREAD_TOOL})$`) }, (_$, e, next) =>
    e.subagentType === 'Explore' || e.subagentType === 'Plan' ? { isOffered: false } : next(e),
  )

  // Native Agent names MessageAgent where the engine's text names the SendMessage no list shows.
  on('tool.describe', { tool: 'Agent' }, async (_$, e, next) => {
    const d = await next(e)
    const description = agentDescription(d.description)
    return description === d.description ? d : { ...d, description }
  })

  // SendMessage's own text teaches cross-session sends by name and by a frame's `from`; sminos's go through MessageAgent.
  on('tool.describe', { tool: SEND_MESSAGE_AGENT_TOOL }, async (_$, e, next) => {
    const d = await next(e)
    return d.description.includes(SEND_MESSAGE_NOTE) ? d : { ...d, description: `${d.description}\n\n${SEND_MESSAGE_NOTE}` }
  })

  // MessageAgent's row names who the message went to and what became of it for each (message-row.tsx), SpawnThread's the
  // thread, its model and effort and its machine (spawn-row.tsx); neither's result row draws anything beside it. ctrl+o
  // (`isExpanded`) shows the call as the engine draws it.
  on('ui.render', { component: 'ToolUse' }, async ($, e, next) => {
    if (e.props.tool === SPAWN_THREAD_TOOL && e.props.isExpanded !== true) {
      return spawnRow($, e, spawnView(e.props))
    }
    if (e.props.tool !== MESSAGE_AGENT_TOOL || e.props.isExpanded === true) {
      return next(e)
    }
    const delivery = deliveries.get(e.props.tool_use_id)
    const input = e.props.input as { to?: unknown } | null
    const listed = jsonList(input?.to)
    const tos = listed ?? (typeof input?.to === 'string' ? [input.to] : Array.isArray(input?.to) ? input.to : [])
    const hasLocal = tos.some((t) => typeof t === 'string' && !t.trim().startsWith('@') && t.trim() !== 'main')
    const named = delivery === undefined && hasLocal ? knownLocal(await $.agent.list()) : undefined
    return messageRow($, e, messageView(e.props, delivery, named))
  })
  on('ui.render', { component: 'ToolResult' }, async ($, e, next) => {
    if ((e.props.tool !== MESSAGE_AGENT_TOOL && e.props.tool !== SPAWN_THREAD_TOOL) || e.props.isExpanded === true) {
      return next(e)
    }
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  // Tool runners (each fails closed on error/timeout with a function literal `.catch` handler).
  on('tool.run', { tool: new RegExp(`^${SPAWN_THREAD_TOOL}$`) }, ($, e, next) => runSpawnThread($, e as SpawnThreadInput, next.signal)).catch(
    (_$, _e, next) => failClosedResult(SPAWN_THREAD_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${MESSAGE_AGENT_TOOL}$`) }, ($, e) => runMessageAgent($, e as MessageAgentInput)).catch((_$, _e, next) =>
    failClosedResult(MESSAGE_AGENT_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${AGENT_REGISTRY_TOOL}$`) }, ($, e) => runAgentRegistry($, e)).catch((_$, _e, next) =>
    failClosedResult(AGENT_REGISTRY_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${LIST_ENV_TOOL}$`) }, ($, e) => runListEnv($, e as { include_retired?: unknown })).catch((_$, _e, next) =>
    failClosedResult(LIST_ENV_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${SEARCH_THREADS_TOOL}$`) }, ($, e) => runSearchThreads($, e as SearchThreadsInput)).catch((_$, _e, next) =>
    failClosedResult(SEARCH_THREADS_TOOL, next.error),
  )
  on('tool.run', { tool: new RegExp(`^${STOP_THREAD_TOOL}$`) }, ($, e) => runStopThread($, e as StopThreadInput)).catch((_$, _e, next) =>
    failClosedResult(STOP_THREAD_TOOL, next.error),
  )

  registerStopped(on)
}
