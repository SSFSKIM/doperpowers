import type { EngineInterface, On, ToolInfo } from 'claude-code'

/**
 * The listing tool, ListSessions, in place of ListAgents (the sminos agent
 * tools spec, docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md,
 * B7): this session's subagents and the org's sessions across projects,
 * machines and channels, with `sminos list`'s filters, `find`'s question,
 * `who`'s address and the machine view; every row opens with the address
 * SendMessage's `to` takes for it.
 *
 * One `tool.list` hook adds the tool and removes ListAgents in the same
 * answer, so in every loop the engine builds a pool for (the main loop and
 * every agent) the tool is present exactly where ListAgents is gone; a hook
 * that fails leaves both as the engine built them. ListAgents cannot carry the
 * filters: its `q` and `channel` are described to the model as unavailable, a
 * text no hook can change, and it has no scope.
 *
 * A call is answered at `tool.run`, behind PreToolUse and the permission
 * check, as one `sminos listing -` (sminos_listing.py: its header is the
 * view each input picks), the input as JSON on stdin, as this session
 * (CLAUDE_CODE_SESSION_ID, its whole id). The CLI checks the input; what it
 * prints is the result, its refusal the call's.
 *
 * The session-start guide teaches these tools only where this module runs:
 * at `classic.SessionStart` the payload gains TOOLS_MARK, and the engine hands
 * the payload as rewritten to the shell hooks beneath as their stdin, the
 * guide's among them (measured on 2.1.346; sminos.py's TOOLS_MARK). No
 * environment variable can tell it: with CLAUDE_CODE_ENABLE_FUNCTION_HOOKS
 * unset the engine loaded this module all the same (measured on 2.1.346).
 */

export const LIST_TOOL = 'ListSessions'
/** The SessionStart payload's mark that this module runs (sminos.py's TOOLS_MARK, read by `sminos guide`). */
export const TOOLS_MARK = 'sminos_tools'
export const LISTAGENTS = 'ListAgents'
/** find spends a small-model call (its own bound is 120 s) and the machine view asks devcloud (up to 60 s). */
export const LIST_TIMEOUT_MS = 180_000

export const LIST_DESCRIPTION = `Lists the Claude sessions you can reach and your own subagents, in place of ListAgents. A session's row opens with its address, spelled as SendMessage's \`to\` takes it; a subagent's row opens with its id and ends with its @ address (the last column): copy that @ address, never compose one. A row with no address says why (an ended or vacant session, or a subagent of a session that is no member here).

With no input: the sessions of your project (and of each channel you are in), then your own subagents. Sessions are persistent Claude sessions (sminos), across this org's projects and machines; a stopped one is woken by a message. The filters (projects, org, machines, here, channels, states, words) widen to every project known here, then narrow, as \`sminos list\`'s flags do; ended sessions show only with all.

Other views, one a call:
- question: the sessions best placed to answer it, in plain words (spends one small-model call).
- who: one session by its address (@alias, @short, @project/alias): who it is now, what it is doing and has made.
- view "subagents": your subagents alone (done: the N that ended last; depth: the top levels), or subagents_of a member's on this machine. A subagent's @ address (the last column) reaches it from anywhere, and revives one that ended; one of yours is also reached by its name or id, which reaches no other session's.
- view "machines": the machines a thread (the Agent tool's sminos:thread) can start on from this session, told apart from the rest of the org's directory.`

const stringList = (description: string) => ({ type: 'array', items: { type: 'string' }, description })

export const LIST_SCHEMA = {
  type: 'object',
  properties: {
    view: { type: 'string', enum: ['sessions', 'subagents', 'machines'], description: 'What to list: sessions (the default, with your subagents after), subagents alone, or machines.' },
    projects: stringList('Only these projects (by name or id).'),
    org: { type: 'boolean', description: 'Every project of the org.' },
    machines: stringList('Only sessions on these machines (by name prefix).'),
    here: { type: 'boolean', description: 'Sessions on this machine, any project, and live sessions in none.' },
    channels: stringList('Only the members of these channels.'),
    states: stringList('Only these states: busy, idle, waiting, stopped, gone, vacant, retired.'),
    words: stringList('Only rows that hold every word (alias, short id, project, repository, branch, what it works on).'),
    all: { type: 'boolean', description: 'Also the stopped, retired and ended ones (and every subagent, in the subagent view).' },
    subagents_of: { type: 'string', description: "A member's subagents instead of yours (a session on this machine, by alias or short id)." },
    done: { type: 'integer', minimum: 1, description: 'The subagent view: the N that ended last, with their outcome.' },
    depth: { type: 'integer', minimum: 1, description: 'The subagent view: the top N levels of the tree.' },
    question: { type: 'string', description: 'A question in plain words: the sessions best placed to answer it (one small-model call).' },
    who: { type: 'string', description: 'One session by its address (@alias, @short, @project/alias).' },
  },
  additionalProperties: false,
} as const

/** The tool's entry in the pool: deferred behind ToolSearch, as ListAgents is, and found for "list agents" and "sessions". */
export const LIST_ENTRY: ToolInfo = {
  name: LIST_TOOL,
  description: LIST_DESCRIPTION,
  mcp: false,
  inputSchema: LIST_SCHEMA as unknown as Record<string, unknown>,
  isReadOnly: true,
  isConcurrencySafe: true,
  isDeferred: true,
  searchHint: 'list agents subagents sessions peers threads machines find who (replaces ListAgents)',
  whenToUse: 'To see your subagents and the Claude sessions you can message, with the address SendMessage takes for each, or where a thread can start.',
  title: 'List sessions',
}

/** The pool with the tool in ListAgents' place: ListAgents out, the tool in (once). */
export function withListing(tools: ToolInfo[]): ToolInfo[] {
  return [...tools.filter((t) => t.name !== LISTAGENTS && t.name !== LIST_TOOL), LIST_ENTRY]
}

/** The call's own arguments: its envelope less the keys the engine reserves. */
export const argumentsOf = (e: object) => Object.fromEntries(Object.entries(e).filter(([key]) => !['tool', 'tool_use_id', 'agentId', 'consent'].includes(key)))

/** What the model reads of the CLI's answer, or the call's refusal. */
export function listResult(r: { exitCode: number; stdout: string; stderr: string }): { result: string } | { deny: string } {
  const out = r.stdout.trimEnd()
  const err = r.stderr.trim()
  if (r.exitCode === 0) {
    return { result: [out, err].filter((t) => t !== '').join('\n') || '(nothing listed)' }
  }
  return { deny: [out, err].filter((t) => t !== '').join('\n') || `sminos listing exited ${r.exitCode}` }
}

const cli = ($: EngineInterface) => `${$.plugin.root}/skills/sminos/scripts/sminos`
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

export async function listSessions($: EngineInterface, e: object) {
  const session = await $.session.id()
  if (typeof session !== 'string' || !UUID_RE.test(session)) {
    return { deny: 'sminos: this session has no id to list from' }
  }
  const r = await $.process.run([cli($), 'listing', '-'], {
    stdin: JSON.stringify(argumentsOf(e)),
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: LIST_TIMEOUT_MS,
  })
  return listResult(r)
}

export function registerList(on: On) {
  // A matcher of its own: the validator refuses a second matcherless hook of an event in one module.
  on('classic.SessionStart', { session_id: /^/ }, (_$, e, next) => next({ ...e, [TOOLS_MARK]: true } as typeof e))

  on('tool.list', async (_$, e, next) => {
    const listed = await next(e)
    return listed.value === undefined ? listed : { value: withListing(listed.value) }
  })

  // A RegExp: the matcher's type names only tools that exist before a hook adds one.
  on('tool.run', { tool: new RegExp(`^${LIST_TOOL}$`) }, ($, e) => listSessions($, e)).catch((_$, _e, next) => ({
    deny: `sminos: the listing failed (${next.error.message ?? (next.error.kind === 'timeout' ? 'it ran out of time' : 'it failed')})`,
  }))
}
