import type { ToolInfo } from 'claude-code'

/**
 * Pure schemas, descriptions, pool transform, and formatters for the sminos
 * mod tools (docs/doperpowers/specs/2026-12-18-sminos-mod-tools-design.md).
 * No `$` references here so unit tests import directly.
 */

export const SPAWN_THREAD_TOOL = 'SpawnThread'
export const MESSAGE_AGENT_TOOL = 'MessageAgent'
export const AGENT_REGISTRY_TOOL = 'AgentRegistry'
export const LIST_ENV_TOOL = 'ListEnv'
export const SEARCH_THREADS_TOOL = 'SearchThreads'
export const STOP_THREAD_TOOL = 'StopThread'
export const LIST_AGENTS_TOOL = 'ListAgents'
export const SEND_MESSAGE_AGENT_TOOL = 'SendMessage'

/** SessionStart payload mark telling `sminos guide` that these mod tools are active. */
export const TOOLS_MARK = 'sminos_tools'

/**
 * When SpawnThread fits, as its `whenToUse`: the engine shows it after a deferred tool's name where a session lists
 * those lines. Most list bare names (2.1.346-356), so `sminos guide`'s SpawnThread line, read at every session start,
 * says the same: change both. The description says what the tool does, and nothing of when to use it.
 */
export const SPAWN_THREAD_USE =
  'For an independent task that needs no report back to you, only occasional coordination; work that should go on after ' +
  'your task ends, run on another enrolled machine, or carry on directly with your human partner; or long-horizon work ' +
  'that outgrows what one agent and its subagents can manage — organize a team (in a sminos channel when spanning ' +
  'projects or scoping a roster) and coordinate with ' +
  'peers each owning long-term responsibilities for their subsystems, briefed with clear ownership and the root objective. ' +
  'Use subagents instead for bounded tasks with clear boundaries and contracts.'

export const SPAWN_THREAD_SCHEMA = {
  type: 'object',
  properties: {
    prompt: { type: 'string', description: 'Initial task prompt for the new persistent thread.' },
    name: { type: 'string', description: 'Optional short alias (letters, digits, - and _), e.g. "auth-fix". Omitted: opaque thread-<hex>.' },
    host: { type: 'string', description: 'Optional target machine name (omitted or current machine -> local; another live enrolled machine -> remote). Use ListEnv to inspect available hosts.' },
    cwd: { type: 'string', description: 'Optional working directory. Omitted: uses your current directory locally, or auto-derives the matching repo checkout on a remote host. Pass only to target a different repo or path (for remote hosts, an absolute path or ~/... on that host; a folder in no project there takes the thread into your project).' },
    channel: {
      anyOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
      description: 'Optional declared channel(s) to place the new thread in. Omitted: inherits your single active channel. Pass [] to opt out of inheriting.',
    },
    model: { type: 'string', description: 'Optional Claude model id or alias.' },
    effort: { type: 'string', description: 'Optional reasoning effort level (low, medium, high, xhigh, max).' },
  },
  required: ['prompt'],
  additionalProperties: false,
} as const

export const MESSAGE_AGENT_SCHEMA = {
  type: 'object',
  properties: {
    to: {
      anyOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
      description:
        'Recipient(s) or broadcast destination. ' +
        'Local (no "@"): "parent", "main", or a local subagent name/id or teammate name. ' +
        'Cross-session ("@"): @alias, @project/alias, @channel/alias, @short, or @project/<uuid>.<agentId> (array for multiple recipients). ' +
        'Broadcast (single string, wakes live peers excluding self): "@all" (this project), "@<channel-or-project>/all", "@here" (this machine), "@org" (entire org).',
    },
    message: { type: 'string', description: 'Opaque message body (never scanned for @tags; safe for markdown, code, or leading @mentions).' },
  },
  required: ['to', 'message'],
  additionalProperties: false,
} as const

const stringOrList = (description: string) => ({
  anyOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
  description,
})

export const AGENT_REGISTRY_SCHEMA = {
  type: 'object',
  properties: {
    scope: stringOrList(
      'What to list or inspect. Omitted: this project, active channels, and your subagents (or all projects when narrowed by host/filter). ' +
      'Keywords: "org" (all projects), "channels" (declared channels & rosters), "subagents" (your subagents), "self" (your identity & address). ' +
      'Thread inspection: "@<tag>" (e.g. "@alice", "@project/alias", "@channel/alias", "@short") shows status, summary, reachability, plus subagents if local. ' +
      'Otherwise: project or channel name/id (string or array).',
    ),
    host: stringOrList('Filter to machine(s): "local" (this machine) or machine name/prefix (string or array).'),
    include: {
      type: 'string',
      enum: ['stopped', 'all'],
      description: 'Include hidden rows: "stopped" adds wakeable stopped threads; "all" adds retired/ended threads, retired channels, or all finished subagents.',
    },
    filter: {
      type: 'string',
      description: 'Case-insensitive whitespace-separated keyword filter (rows holding every word, else any) over alias, short id, repo, branch, and work (for subagents: id, name, type, model, and task).',
    },
  },
  additionalProperties: false,
} as const

export const LIST_ENV_SCHEMA = {
  type: 'object',
  properties: {
    include_retired: { type: 'boolean', description: 'Include retired machines from the org directory (default false).' },
  },
  additionalProperties: false,
} as const

export const SEARCH_THREADS_SCHEMA = {
  type: 'object',
  properties: {
    query: { type: 'string', description: 'Natural-language search query over session summaries and work.' },
    scope: stringOrList('Restrict to "org" (default), or project/channel name(s) or id(s) (string or array).'),
    host: stringOrList('Restrict to machine(s): "local" (this machine) or machine name/prefix (string or array).'),
    all: { type: 'boolean', description: 'Include retired/ended threads (default already searches live and wakeable stopped threads).' },
  },
  required: ['query'],
  additionalProperties: false,
} as const

export const STOP_THREAD_SCHEMA = {
  type: 'object',
  properties: {
    target: { type: 'string', description: 'Target local thread or remote spawned thread (@address, alias, short id, or "self" from the main loop).' },
    mode: { type: 'string', enum: ['halt', 'retire'], description: '"halt" (default): stop process, keep thread wakeable by message. "retire": permanently end thread.' },
    force: { type: 'boolean', description: 'Valid only with mode: "halt". Stop even if wake eligibility cannot be confirmed.' },
    purge: { type: 'boolean', description: 'Valid only with mode: "retire". Delete the retired thread record from the registry.' },
  },
  required: ['target'],
  additionalProperties: false,
} as const

export const SMINOS_TOOL_ENTRIES: ToolInfo[] = [
  {
    name: SPAWN_THREAD_TOOL,
    description:
      'Spawn a persistent agent thread on the machine of your choice. ' +
      'Returns its @address, or an accepted request id whose outcome arrives later by message.',
    mcp: false,
    inputSchema: SPAWN_THREAD_SCHEMA as unknown as Record<string, unknown>,
    isConcurrencySafe: true,
    isDeferred: true,
    searchHint: 'spawn start new persistent thread session peer teammate another machine host remote',
    whenToUse: SPAWN_THREAD_USE,
    title: 'Spawn thread',
  },
  {
    name: MESSAGE_AGENT_TOOL,
    description:
      'Send an opaque message to local subagents/teammates, peer sessions, or broadcasts (replaces SendMessage; body is never scanned for @tags).',
    mcp: false,
    inputSchema: MESSAGE_AGENT_SCHEMA as unknown as Record<string, unknown>,
    isConcurrencySafe: true,
    isDeferred: false,
    title: 'Message agent',
  },
  {
    name: AGENT_REGISTRY_TOOL,
    description:
      'List persistent threads, your subagents, or declared channels, or inspect `self` / `@<tag>` (replaces ListAgents). ' +
      'Every reachable thread row opens with the exact @address MessageAgent takes; every subagent row ends with its @<log>/<uuid>.<agentId> cross-session address.',
    mcp: false,
    inputSchema: AGENT_REGISTRY_SCHEMA as unknown as Record<string, unknown>,
    isReadOnly: true,
    isConcurrencySafe: true,
    isDeferred: false,
    searchHint: 'list agents subagents threads sessions peers channels who self registry (replaces ListAgents)',
    whenToUse: 'List reachable threads, your subagents, declared channels, or inspect @<tag>/self addresses for MessageAgent and StopThread.',
    title: 'Agent registry',
  },
  {
    name: LIST_ENV_TOOL,
    description:
      'Inspect your current environment (machine, org enrollment, project, active channels) and list available machines/VMs where SpawnThread can start threads, with availability and refusal reasons.',
    mcp: false,
    inputSchema: LIST_ENV_SCHEMA as unknown as Record<string, unknown>,
    isReadOnly: true,
    isConcurrencySafe: true,
    isDeferred: true,
    searchHint: 'list hosts machines environments devcloud vm spawnable remote',
    whenToUse: 'Check which local/remote hosts SpawnThread can target, or inspect your machine, org, project, and channels.',
    title: 'List environments',
  },
  {
    name: SEARCH_THREADS_TOOL,
    description:
      'Semantic natural-language search across session summaries and work, with optional scope, host, and ended-thread filters.',
    mcp: false,
    inputSchema: SEARCH_THREADS_SCHEMA as unknown as Record<string, unknown>,
    isReadOnly: true,
    isConcurrencySafe: true,
    isDeferred: true,
    searchHint: 'find search sessions threads semantic query who worked on',
    whenToUse: 'Find which persistent sminos session knows about or worked on a topic when you do not know its alias.',
    title: 'Search threads',
  },
  {
    name: STOP_THREAD_TOOL,
    description:
      'Halt or permanently retire a local thread or a spawned thread on another enrolled machine. ' +
      '`mode: "halt"` (default) stops the running process while keeping the thread wakeable by its next message. ' +
      '`mode: "retire"` permanently ends the thread (add `purge: true` to delete its registry record). ' +
      'For local subagents use TaskStop instead; subagents cannot halt or retire their own parent session.',
    mcp: false,
    inputSchema: STOP_THREAD_SCHEMA as unknown as Record<string, unknown>,
    isDestructive: true,
    isDeferred: true,
    searchHint: 'stop halt retire purge kill thread session sminos remote',
    whenToUse: 'Halt a running local or remote sminos thread (leaving it wakeable) or permanently retire a finished thread.',
    title: 'Stop thread',
  },
]

const MANAGED_NAMES = new Set<string>([LIST_AGENTS_TOOL, ...SMINOS_TOOL_ENTRIES.map((t) => t.name)])

/** Atomic pool rewrite: remove ListAgents and existing copies, append all six sminos tools. */
export function withSminosTools(tools: ToolInfo[]): ToolInfo[] {
  return [...tools.filter((t) => !MANAGED_NAMES.has(t.name)), ...SMINOS_TOOL_ENTRIES]
}

/** Check whether an @-prefixed target contains unquoted whitespace (e.g. `"@a @b"`). */
export function hasUnquotedWhitespace(raw: string): boolean {
  let inQuote = false
  for (let i = 0; i < raw.length; i++) {
    const ch = raw[i]!
    if (ch === '"' && raw[i - 1] !== '\\') {
      inQuote = !inQuote
    } else if (!inQuote && /\s/.test(ch)) {
      return true
    }
  }
  return false
}

export const SCOPE_TOKENS = new Set(['@org', '@here', '@all', '@log'])

const QUALIFIER_RE = /^[A-Za-z0-9_.-]{1,64}$/

function isValidQualifier(s: string): boolean {
  return s !== '.' && s !== '..' && QUALIFIER_RE.test(s)
}

export type SpecialDestination =
  | { kind: 'broadcast'; mode: 'project' | 'here' | 'org' }
  | { kind: 'broadcast'; mode: 'named'; target: string }
  | { kind: 'log'; channel: string }

/**
 * What a call to `@log` or `@<channel>/log` is refused with. These took a note into a log until 2026-12-22; no session
 * reads a log, so it was a message to nobody. `parseSpecialDestination` knows them still, for the refusal and for old rows.
 */
export const logRefusal = (raw: string) =>
  `MessageAgent: "${raw}" reaches no one, since no session reads a log. Message the sessions that need this, or write it in a document they read.`

/** Parse a single-string broadcast destination in `to`, or one of the former log destinations (unquoted, without #short). */
export function parseSpecialDestination(raw: string): SpecialDestination | null {
  if (!raw.startsWith('@') || raw.includes('"') || raw.includes('#')) {
    return null
  }
  const lower = raw.toLowerCase()
  if (lower === '@all') {
    return { kind: 'broadcast', mode: 'project' }
  }
  if (lower === '@here') {
    return { kind: 'broadcast', mode: 'here' }
  }
  if (lower === '@org') {
    return { kind: 'broadcast', mode: 'org' }
  }
  if (lower === '@log') {
    return { kind: 'log', channel: '' }
  }
  const body = raw.slice(1)
  const slash = body.indexOf('/')
  if (slash > 0 && body.indexOf('/', slash + 1) === -1) {
    const qual = body.slice(0, slash)
    const tail = body.slice(slash + 1).toLowerCase()
    if (isValidQualifier(qual)) {
      if (tail === 'all') {
        return { kind: 'broadcast', mode: 'named', target: qual }
      }
      if (tail === 'log') {
        return { kind: 'log', channel: qual }
      }
    }
  }
  return null
}

/** Whether `raw` is one of the former log destinations. */
export const isLogDestination = (raw: string) => parseSpecialDestination(raw)?.kind === 'log'

/** Validate one atomic --to recipient before any local member of a mixed batch gets the message. */
export function validateSminosTarget(raw: string): string | null {
  const invalid = `MessageAgent: invalid recipient "${raw}"; expected @alias, @short, @project/alias, or @channel/alias.`
  if (!raw.startsWith('@') || raw.length === 1) {
    return invalid
  }
  if (hasUnquotedWhitespace(raw)) {
    return `MessageAgent: "${raw}" contains whitespace; pass multiple recipients as an array, e.g. to: ["@a", "@b"].`
  }
  const special = parseSpecialDestination(raw)
  if (special?.kind === 'log') {
    return logRefusal(raw)
  }
  if (special !== null) {
    return `MessageAgent: broadcast destination "${raw}" must be passed as a single \`to\` string, not inside a recipient array.`
  }
  let name = raw.slice(1)
  const qualified = hasQualifier(raw)
  if (qualified) {
    const slash = name.indexOf('/')
    const qual = name.slice(0, slash)
    if (qual === '.' || qual === '..' || !/^[\p{L}\p{N}_.-]+$/u.test(qual)) {
      return invalid
    }
    name = name.slice(slash + 1)
  }
  const isQuoted = name.startsWith('"')
  let hasShortPin = false
  if (isQuoted) {
    const quoted = /^"((?:[^"\\\n]|\\[^\n])+)"(?:#([0-9a-f]{1,8}))?$/.exec(name)
    if (!quoted) {
      return invalid
    }
    name = quoted[1]!
    hasShortPin = quoted[2] !== undefined
  } else if (!/^[\p{L}\p{N}_.-]+(?:#[0-9a-f]{1,8})?$/u.test(name)) {
    // TAG_RE uses Python's Unicode \w and an optional #short suffix.
    return invalid
  } else {
    hasShortPin = name.includes('#')
  }
  const lowerName = name.toLowerCase()
  if (!hasShortPin && (lowerName === 'all' || lowerName.endsWith('/all'))) {
    return `MessageAgent: "${raw}" is a broadcast target; pass to: "@all" or "@<channel-or-project>/all" alone.`
  }
  if (qualified && !isQuoted && !hasShortPin && lowerName === 'log') {
    return `MessageAgent: "${raw}" uses reserved /log; pin an individual recipient of that name with #short or quotes.`
  }
  return null
}

/** Check whether an @-prefixed target already carries a project/channel qualifier (`@proj/name`). */
export function hasQualifier(raw: string): boolean {
  if (!raw.startsWith('@')) {
    return false
  }
  const rest = raw.slice(1)
  if (rest.startsWith('"')) {
    return false
  }
  return rest.includes('/')
}

/** Parse `@<log>/<uuid>.<agentId>` or `@<uuid>.<agentId>` into `{ session, agent }` if it matches. */
const SUBAGENT_TARGET_RE = /^@(?:[^/\s"]+\/)?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.([A-Za-z0-9_-]{1,64})$/

export function parseSubagentAddress(raw: string): { session: string; agent: string } | null {
  // Quotes can enclose the whole tag or only the name after a qualifier.
  const canonical = raw.replace(/^@([^/\s"]+\/)?"([^"]+)"$/, '@$1$2')
  const m = SUBAGENT_TARGET_RE.exec(canonical)
  return m ? { session: m[1]!, agent: m[2]! } : null
}

type FindMatch = Record<string, unknown> & { address?: string; session?: string }

/** Format `sminos find --json` output into model-readable matches with copyable @addresses. */
export function formatSearchResult(parsed: Record<string, unknown>): string {
  const matches = Array.isArray(parsed.matches) ? parsed.matches : []
  const note = typeof parsed.note === 'string' ? parsed.note.trim() : ''
  const dropped = typeof parsed.dropped === 'number' ? parsed.dropped : 0
  if (matches.length === 0) {
    return note ? `No matching sessions found: ${note}` : 'No matching sessions found.'
  }
  const lines: string[] = []
  for (const item of matches) {
    if (typeof item !== 'object' || item === null) {
      continue
    }
    const m = item as FindMatch
    const projId = typeof m.project_id === 'string' ? m.project_id : ''
    const projName = typeof m.project === 'string' ? m.project : projId
    const alias = typeof m.alias === 'string' ? m.alias : ''
    const short = typeof m.short === 'string' ? m.short : ''
    const verified = typeof m.address === 'string' ? m.address.trim() : ''
    const session = typeof m.session === 'string' ? m.session.trim() : ''
    // Older CLIs don't verify short addresses. Prefer the project ID and the full session UUID.
    const project = projId || projName
    const qualified = project && (session || short) ? `@${project}/${session || short}` : ''
    const bare = session || alias || short
    const addr = verified || qualified || (bare ? `@${bare}` : '(unknown)')
    const machine = typeof m.machine === 'string' ? m.machine : ''
    const state = typeof m.state === 'string' ? m.state : ''
    const why = typeof m.why === 'string' ? m.why : ''
    lines.push(`${addr}  ${alias || short}  (${projName}${machine ? ` on ${machine}` : ''}, ${state})`)
    if (why) {
      lines.push(`  why: ${why}`)
    }
    const summary = typeof m.summary === 'object' && m.summary !== null ? (m.summary as Record<string, unknown>) : null
    if (typeof summary?.doing === 'string' && summary.doing) {
      lines.push(`  doing: ${summary.doing}`)
    } else if (typeof m.charge === 'string' && m.charge) {
      lines.push(`  charge: ${m.charge}`)
    }
    for (const key of ['made', 'next']) {
      const text = summary?.[key]
      if (typeof text === 'string' && text) {
        lines.push(`  ${key}: ${text}`)
      }
    }
    if (m.end || ['retired', 'gone', 'vacant'].includes(state)) {
      lines.push(`  status: ended/unreachable (${state || 'ended'})`)
    } else {
      lines.push(`  reach: MessageAgent({ to: ${JSON.stringify(addr)}, message: "..." })`)
    }
  }
  if (note) {
    lines.push(`note: ${note}`)
  }
  if (dropped > 0) {
    lines.push(`(dropped ${dropped} unlisted ${dropped === 1 ? 'reference' : 'references'})`)
  }
  return lines.join('\n')
}
