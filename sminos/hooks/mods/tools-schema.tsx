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

/** One-sentence pointer appended to native `Agent` description via `tool.describe`. */
export const AGENT_POINTER =
  'For a persistent cross-session thread that survives this task, can be woken later by message, and lets your human partner converse with it directly in MAWS, use SpawnThread instead.'

export const SPAWN_THREAD_SCHEMA = {
  type: 'object',
  properties: {
    prompt: { type: 'string', description: 'Initial task prompt for the new persistent thread.' },
    name: { type: 'string', description: 'Optional alias (letters, digits, - and _). Omitted: derived from brief or opaque thread-<hex>.' },
    brief: { type: 'string', description: 'Optional short human-readable summary / in-charge line.' },
    host: { type: 'string', description: 'Optional target machine name (omitted or local machine -> local; live enrolled devcloud VM -> remote). Use ListEnv to inspect available hosts.' },
    cwd: { type: 'string', description: 'Optional working directory (for remote hosts, an absolute path or ~/... on that host).' },
    worktree: {
      anyOf: [{ type: 'boolean' }, { type: 'string' }],
      description: 'true creates a sminos-managed git worktree named after the thread alias; a string names the worktree explicitly.',
    },
    channel: {
      anyOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
      description: 'Optional explicit declared channel(s) to place the new thread in. Mutually exclusive with no_channel.',
    },
    no_channel: { type: 'boolean', description: 'Opt out of inheriting your single active channel. Mutually exclusive with channel.' },
    model: { type: 'string', description: 'Optional Claude model id or alias.' },
    effort: { type: 'string', description: 'Optional reasoning effort level (low, medium, high, xhigh, max).' },
    agent: { type: 'string', description: 'Optional registered agent definition name (e.g. doperpowers:plan-executor).' },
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
        'Recipient(s) or broadcast/log destination. ' +
        'Local (no "@"): "parent", "main", or a local subagent name/id or teammate name. ' +
        'Cross-session ("@"): @alias, @project/alias, @channel/alias, @short, or @project/<uuid>.<agentId> (array for multiple recipients). ' +
        'Broadcast (single string, wakes live peers excluding self): "@all" (this project), "@<channel-or-project>/all", "@here" (this machine), "@org" (entire org). ' +
        'Passive log note (single string, wakes no one): "@log" (this project) or "@<channel>/log".',
    },
    message: { type: 'string', description: 'Opaque message body (never scanned for @tags; safe for markdown, code, or leading @mentions).' },
  },
  required: ['to', 'message'],
  additionalProperties: false,
} as const

const stringList = (description: string) => ({ type: 'array', items: { type: 'string' }, description })

export const AGENT_REGISTRY_SCHEMA = {
  type: 'object',
  properties: {
    view: { type: 'string', enum: ['all', 'threads', 'subagents', 'channels'], description: 'What to list: all (default: project/channel threads plus your own subagents), threads, subagents, or channels.' },
    org: { type: 'boolean', description: 'Include every project in the org.' },
    here: { type: 'boolean', description: 'Sessions on this machine across all projects.' },
    projects: stringList('Filter to these projects (name or id).'),
    machines: stringList('Filter to sessions on these machines (name prefix).'),
    channels: stringList('Filter to members of these declared channels.'),
    states: stringList('Filter to these states (busy, idle, waiting, stopped, gone, vacant, retired).'),
    words: stringList('Filter to rows containing every word.'),
    all: { type: 'boolean', description: 'Include stopped, retired, and ended rows (or retired channels).' },
    subagents_of: { type: 'string', description: "Inspect another local thread's subagents (by alias or short id)." },
    done: { type: 'integer', minimum: 1, description: 'Include the N most recently finished subagents.' },
    depth: { type: 'integer', minimum: 1, description: 'Limit subagent tree depth.' },
    who: { type: 'string', description: '"self" for your own identity/address/channels, or "@<tag>" / "<commit|PR>" for sminos who.' },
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
    org: { type: 'boolean', description: 'Search across the entire org (default when no scope narrows it).' },
    here: { type: 'boolean', description: 'Restrict to sessions on this machine.' },
    project: { type: 'string', description: 'Restrict to one project (name or id).' },
    machine: { type: 'string', description: 'Restrict to one machine (name prefix).' },
    state: { type: 'string', description: 'Restrict to one state (e.g. busy, idle, stopped).' },
    channel: { type: 'string', description: 'Restrict to members of one declared channel.' },
    all: { type: 'boolean', description: 'Include ended/retired sessions.' },
  },
  required: ['query'],
  additionalProperties: false,
} as const

export const STOP_THREAD_SCHEMA = {
  type: 'object',
  properties: {
    target: { type: 'string', description: 'Target local thread (@address, alias, short id, or "self" from the main loop).' },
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
      'Spawn a persistent background Claude session (sminos thread) rather than a short-lived subagent. ' +
      'Use when work should outlive this turn, needs ongoing interaction with your human partner in MAWS or peers, or should stay wakeable by message after its turn ends; use Agent for bounded tasks that report back to you, and the repository backlog for deferred work rather than an idle thread. ' +
      'Pass `worktree: true` (or a name) for parallel code threads editing the same repository so they do not clobber each other (sminos owns `.claude/worktrees/<name>` on `worktree-<name>` and removes it cleanly on retire, keeping the branch). ' +
      'Returns an @address (or an accepted request id whose outcome arrives as a message); if an outcome is `unknown`, inspect with the commands it names before retrying so you do not start a duplicate thread. Reach the thread with MessageAgent({ to: "<@address>" }), and stop or retire local threads with StopThread.',
    mcp: false,
    inputSchema: SPAWN_THREAD_SCHEMA as unknown as Record<string, unknown>,
    isConcurrencySafe: true,
    isDeferred: false,
    title: 'Spawn thread',
  },
  {
    name: MESSAGE_AGENT_TOOL,
    description:
      'Send an opaque message to local subagents/teammates, cross-session sminos threads/subagents, broadcasts, or passive logs (replaces SendMessage). ' +
      'Local targets have no leading "@": "parent" (your immediate parent subagent, or "main" from depth 1), "main", or a local subagent name/id or teammate name. ' +
      'Cross-session targets start with "@": @alias, @project/alias, @channel/alias, @short, or @project/<uuid>.<agentId> (use AgentRegistry for exact addresses; pass an array for multiple recipients). ' +
      'Single-string special destinations: "@all" / "@<channel-or-project>/all" / "@here" / "@org" broadcast to live peers excluding self; "@log" / "@<channel>/log" record a passive note waking no one.',
    mcp: false,
    inputSchema: MESSAGE_AGENT_SCHEMA as unknown as Record<string, unknown>,
    isConcurrencySafe: true,
    isDeferred: false,
    title: 'Message agent',
  },
  {
    name: AGENT_REGISTRY_TOOL,
    description:
      'List persistent sminos threads, your own subagents, declared channels, or inspect an identity (replaces ListAgents). ' +
      'Every reachable thread row opens with the exact @address MessageAgent takes; every subagent row ends with its @<log>/<uuid>.<agentId> cross-session address. ' +
      'Use `who: "self"` for your own identity/channels, `who: "@<tag>"` or `who: "<commit|PR>"` for provenance, or `view: "channels"` for declared channels.',
    mcp: false,
    inputSchema: AGENT_REGISTRY_SCHEMA as unknown as Record<string, unknown>,
    isReadOnly: true,
    isConcurrencySafe: true,
    isDeferred: true,
    searchHint: 'list agents subagents threads sessions peers channels who self registry (replaces ListAgents)',
    whenToUse: 'List reachable sminos threads, your subagents, declared channels, or look up who/self addresses for MessageAgent and StopThread.',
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
      'Semantic natural-language search across sminos session summaries and work (backed by `sminos find --json`), with optional project/machine/here/channel/state/all scope filters.',
    mcp: false,
    inputSchema: SEARCH_THREADS_SCHEMA as unknown as Record<string, unknown>,
    isReadOnly: true,
    isConcurrencySafe: true,
    isDeferred: true,
    searchHint: 'find search sessions threads semantic query who worked on',
    whenToUse: 'Find which persistent sminos session knows about or worked on a topic when you do not know its alias.',
    title: 'Search sessions',
  },
  {
    name: STOP_THREAD_TOOL,
    description:
      'Halt or permanently retire a local sminos thread. ' +
      '`mode: "halt"` (default) stops the running process while keeping the thread wakeable by its next message. ' +
      '`mode: "retire"` permanently ends the thread (add `purge: true` to delete its registry record). ' +
      'For local subagents use TaskStop instead; subagents cannot halt or retire their own parent session.',
    mcp: false,
    inputSchema: STOP_THREAD_SCHEMA as unknown as Record<string, unknown>,
    isDestructive: true,
    isDeferred: true,
    searchHint: 'stop halt retire purge kill thread session sminos',
    whenToUse: 'Halt a running local sminos thread (leaving it wakeable) or permanently retire a finished thread.',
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

const QUALIFIER_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/

export type SpecialDestination =
  | { kind: 'broadcast'; mode: 'project' | 'here' | 'org' }
  | { kind: 'broadcast'; mode: 'named'; target: string }
  | { kind: 'log'; channel: string }

/** Parse a single-string broadcast or passive-log destination in `to` (unquoted, without #short). */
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
    if (QUALIFIER_RE.test(qual)) {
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

/** Validate one atomic --to recipient before any local member of a mixed batch gets the message. */
export function validateSminosTarget(raw: string): string | null {
  const invalid = `MessageAgent: invalid recipient "${raw}"; expected @alias, @short, @project/alias, or @channel/alias.`
  if (!raw.startsWith('@') || raw.length === 1) {
    return invalid
  }
  if (hasUnquotedWhitespace(raw)) {
    return `MessageAgent: "${raw}" contains whitespace; pass multiple recipients as an array, e.g. to: ["@a", "@b"].`
  }
  if (parseSpecialDestination(raw) !== null) {
    return `MessageAgent: broadcast/log destination "${raw}" must be passed alone as a single \`to\` string, not combined with other recipients.`
  }
  let name = raw.slice(1)
  if (hasQualifier(raw)) {
    const slash = name.indexOf('/')
    if (!QUALIFIER_RE.test(name.slice(0, slash))) {
      return invalid
    }
    name = name.slice(slash + 1)
  }
  if (name.startsWith('"')) {
    if (!/^"(?:[^"\\\n]|\\[^\n])+"$/.test(name)) {
      return invalid
    }
    name = name.slice(1, -1)
  } else if (!/^[\p{L}\p{N}_.-]+(?:#[0-9a-f]{1,8})?$/u.test(name)) {
    // TAG_RE uses Python's Unicode \w and an optional #short suffix.
    return invalid
  }
  const lowerName = name.toLowerCase()
  if (lowerName === 'all' || lowerName.endsWith('/all')) {
    return `MessageAgent: "${raw}" is a broadcast target; pass to: "@all" or "@<channel-or-project>/all" alone.`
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
