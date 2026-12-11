import type { AgentInfo, AgentReportInput, AgentReportResult, EngineInterface, FsEntry, On } from 'claude-code'

/**
 * `/resume-agent`: resumes a subagent that was accidentally stopped by the user.
 *
 * When a user stops a subagent from the UI (`x` in the agent bar), Claude Code
 * leaves its transcript (`subagents/agent-<id>.jsonl`) intact and structurally
 * closed, but sets two independent guards against resumption:
 *   1. On disk: `"stoppedByUser": true` in `agent-<id>.meta.json`.
 *   2. In memory: a stopped flag on the live process's task entry.
 *
 * Because of the in-memory guard, stripping `stoppedByUser` in place only
 * unblocks resumption once the task has left memory (after `/resume` or
 * restart). Inside the same live session, stripping `meta.json` still fails
 * with `Agent "<id>" was stopped and was not resumed`, and forking via
 * `$.agent.spawn({ subagentType: 'fork', parentAgentId })` hits the same guard.
 *
 * This mod handles both paths transparently, strictly on explicit human action
 * (`/resume-agent`) so Claude Code's built-in guard against unwanted model
 * revival stays intact for intentional stops:
 *   - First it strips `stoppedByUser` from `meta.json` and tries
 *     `$.session.send({ to: { agentId } })` in place (zero copy, same ID).
 *   - If the live process refuses from its in-memory guard, it restores the
 *     original `meta.json`, stream-clones `agent-<old>.jsonl` + cleaned
 *     `meta.json` to a fresh `newId` via `python3` (bypassing `$.fs.read`'s
 *     4 MiB cap on long transcripts), wakes `newId` via `$.session.send`, and
 *     persists the alias `oldId -> newId` in `$.store`.
 *   - Once resumed, `session.send` rewrites future sends addressed to `oldId`
 *     to `newId`, `agent.report` reroutes reports from surviving children whose
 *     `parentAgentId` points at `oldId` to `newId`, and children that were
 *     already stopped when the parent was resumed can be revived either
 *     eagerly (`--tree`) or lazily when the resumed parent messages them.
 */

export const COMMAND = 'resume-agent'
export const COMMAND_DESCRIPTION = 'List or resume subagents that were stopped by the user'
export const COMMAND_ARG_HINT = '[id|last] [--tree] [message]'

const STORE_PREFIX = 'resume-agent:'
const MAX_STORED_SESSIONS = 32
const PRUNE_THRESHOLD = 48
const INLINE_REWRITE_MAX_BYTES = 3_500_000
const FAST_META_SCAN_THRESHOLD = 32
const META_READ_CONCURRENCY = 16
const TOAST_DELAY_MS = 120
const MAX_ALIAS_HOPS = 16

export type AgentMeta = {
  agentType?: string
  description?: string
  name?: string
  model?: string
  effort?: string | number
  parentAgentId?: string
  worktreePath?: string
  finished?: boolean
  stoppedByUser?: boolean
  revivedAt?: number
  [key: string]: unknown
}

export type StoppedAgent = {
  id: string
  description: string
  agentType: string
  name?: string
  model?: string
  parentId?: string
  cwd?: string
  worktreePath?: string
  stoppedByUser: boolean
  killedInMemory: boolean
  mtimeMs: number
  jsonlBytes: number
  meta: AgentMeta
}

export type SessionRecord = {
  transcriptPath?: string
  /** oldId -> resumed replacement id (flattened on chained resumes). */
  aliases: Record<string, string>
  /**
   * Snapshot of stopped descendant IDs that existed at the moment the human
   * explicitly resumed their ancestor: maps `stoppedChildId -> originalParentId`.
   * Only these children may be lazily revived when their resumed parent
   * messages them — a child stopped *after* the parent resumed is never
   * auto-revived without explicit human `/resume-agent`.
   */
  authorizedChildren: Record<string, string>
  updatedAt: number
}

export type ParsedArgs =
  | { kind: 'list' }
  | { kind: 'resume'; target: string; tree: boolean; message?: string }

export type ResumeOutcome =
  | { ok: true; mode: 'in-place' | 'cloned'; oldId: string; resumedId: string; description: string; warnings: string[] }
  | { ok: false; oldId: string; error: string }

const sessions = new Map<string, SessionRecord>()
const internalSends = new Map<string, number>()
const toastedStops = new Set<string>()
const pendingToasts = new Set<string>()
let interactiveSession = true

/** Resets in-memory state (for unit tests). */
export function resetResumeAgent() {
  sessions.clear()
  internalSends.clear()
  toastedStops.clear()
  pendingToasts.clear()
  interactiveSession = true
}

/** Encodes a directory path the same way Claude Code builds `~/.claude/projects/<slug>`. */
export function encodeProjectSlug(dirPath: string): string {
  return dirPath.replace(/[^a-zA-Z0-9]/g, '-')
}

/** Strips a SendMessage pin suffix (`a1234567890abcdef [246073]` -> `a1234567890abcdef`). */
export function stripPinRef(address: string): string {
  return address.replace(/\s+\[[a-z0-9]+\]$/i, '').trim()
}

/** Follows an alias chain `oldId -> newId -> ...` with cycle protection. */
export function resolveAlias(aliases: Readonly<Record<string, string>>, id: string): string {
  let cur = id
  for (let hop = 0; hop < MAX_ALIAS_HOPS; hop++) {
    const next = aliases[cur]
    if (next === undefined || next === cur) return cur
    cur = next
  }
  return cur
}

/** Records `oldId -> newId` and collapses any prior aliases that pointed to `oldId`. */
export function recordAlias(record: SessionRecord, oldId: string, newId: string) {
  if (oldId === newId) return
  for (const [k, v] of Object.entries(record.aliases)) {
    if (v === oldId) record.aliases[k] = newId
  }
  record.aliases[oldId] = newId
}

/** Snapshots all currently stopped descendants of `rootId` for lazy child revival. */
export function snapshotStoppedDescendants(record: SessionRecord, rootId: string, stopped: readonly StoppedAgent[]) {
  const queue = [rootId]
  const visited = new Set<string>([rootId])
  while (queue.length > 0) {
    const parentId = queue.shift()!
    for (const agent of stopped) {
      if (agent.parentId === parentId && !visited.has(agent.id)) {
        visited.add(agent.id)
        record.authorizedChildren[agent.id] = parentId
        queue.push(agent.id)
      }
    }
  }
}

/** Whether a `SendMessage` / `$.session.send` refusal came from Claude Code's stopped-agent guard. */
export function isStoppedRefusal(reason: string | undefined): boolean {
  if (typeof reason !== 'string') return false
  return /was stopped and (?:was not|won't be) resumed/i.test(reason)
}

/** Parses `/resume-agent` arguments: `[id|last] [--tree] [message]`. */
export function parseResumeArgs(raw: string): ParsedArgs {
  const trimmed = raw.trim()
  if (trimmed === '' || /^list$/i.test(trimmed)) {
    return { kind: 'list' }
  }
  let tree = false
  let target: string | undefined
  let message = ''
  let cursor = 0

  const consumeToken = (): string | undefined => {
    while (cursor < trimmed.length && /\s/.test(trimmed[cursor]!)) cursor++
    if (cursor >= trimmed.length) return undefined
    const start = cursor
    while (cursor < trimmed.length && !/\s/.test(trimmed[cursor]!)) cursor++
    return trimmed.slice(start, cursor)
  }

  while (cursor < trimmed.length) {
    const tok = consumeToken()
    if (tok === undefined) break
    if (tok === '--tree' || tok === '-t') {
      tree = true
      continue
    }
    if (target === undefined) {
      target = tok
      let look = cursor
      while (look < trimmed.length && /\s/.test(trimmed[look]!)) look++
      if (/^(?:--tree|-t)(?:\s|$)/.test(trimmed.slice(look))) {
        consumeToken()
        tree = true
      }
      message = trimmed.slice(cursor).trim()
      break
    }
  }

  if (target === undefined) {
    return { kind: 'list' }
  }
  return { kind: 'resume', target, tree, ...(message !== '' ? { message } : {}) }
}

/** Builds the wake message delivered to a resumed subagent. */
export function buildWakePrompt(userMessage?: string, warnings: readonly string[] = []): string {
  const caveat =
    'Note: You were accidentally stopped by the user and have now been resumed with your prior conversation intact. Any background shell commands or monitors you had running before the stop were terminated — verify their state or restart them if still needed.'
  const warnBlock = warnings.length > 0 ? `\n${warnings.map((w) => `Warning: ${w}`).join('\n')}` : ''
  if (userMessage !== undefined && userMessage.trim() !== '') {
    return `[Resumed after accidental stop]\n${caveat}${warnBlock}\n\n${userMessage.trim()}`
  }
  return `[Resumed after accidental stop]\n${caveat}${warnBlock}\n\nContinue where you left off.`
}

/** Formats a surviving child's `agent.report` when forwarding it to a cloned parent. */
export function formatForwardedReport(report: AgentReportInput, result: AgentReportResult): string {
  const header = `[Child agent ${report.agentId} (${report.subagentType}) ${report.status}]`
  const warning = result.warning ? `\n${result.warning}` : ''
  const body = result.text ?? report.text
  return `${header}${warning}\n\n${body || '(no output)'}`
}

/** Formats the relative age of a timestamp for display in `/resume-agent`. */
export function formatAge(mtimeMs: number, nowMs: number): string {
  if (mtimeMs <= 0 || nowMs < mtimeMs) return 'just now'
  const sec = Math.floor((nowMs - mtimeMs) / 1000)
  if (sec < 60) return `${sec}s ago`
  const min = Math.floor(sec / 60)
  if (min < 60) return `${min}m ago`
  const hr = Math.floor(min / 60)
  if (hr < 24) return `${hr}h ${min % 60}m ago`
  return `${Math.floor(hr / 24)}d ago`
}

/** Formats the `/resume-agent` listing with stopped children nested under their stopped parents. */
export function formatStoppedList(stopped: readonly StoppedAgent[], nowMs: number): string {
  if (stopped.length === 0) {
    return 'No stopped subagents found in this session.'
  }
  const byId = new Map(stopped.map((a) => [a.id, a]))
  const childrenOf = new Map<string, StoppedAgent[]>()
  const roots: StoppedAgent[] = []

  for (const agent of stopped) {
    if (agent.parentId !== undefined && byId.has(agent.parentId)) {
      const kids = childrenOf.get(agent.parentId) ?? []
      kids.push(agent)
      childrenOf.set(agent.parentId, kids)
    } else {
      roots.push(agent)
    }
  }

  const lines: string[] = ['Stopped subagents (newest first):']
  const render = (agent: StoppedAgent, depth: number) => {
    const prefix = depth === 0 ? '  ' : `${'  '.repeat(depth)}└─ `
    const shortId = agent.id.slice(0, 9)
    const tag = agent.stoppedByUser ? 'stopped by user' : 'killed'
    const meta = [agent.agentType, agent.model].filter(Boolean).join(', ')
    const namePart = agent.name ? ` [${agent.name}]` : ''
    const age = formatAge(agent.mtimeMs, nowMs)
    const kids = childrenOf.get(agent.id) ?? []
    const kidNote = kids.length > 0 ? ` · ${kids.length} stopped child${kids.length === 1 ? '' : 'ren'}` : ''
    lines.push(`${prefix}${shortId}  ${agent.description}${namePart} (${meta}) — ${tag}, ${age}${kidNote}`)
    for (const kid of kids) {
      render(kid, depth + 1)
    }
  }

  for (const root of roots) {
    render(root, 0)
  }
  lines.push('')
  lines.push('Resume one: /resume-agent <id|last> [--tree] [message]')
  return lines.join('\n')
}

/**
 * Pure TypeScript JSONL rewriter (used when transcript <= 3.5 MiB or when
 * `python3` is unavailable): rewrites `agentId` from `oldId` to `newId` and
 * closes any dangling trailing assistant `tool_use` with a synthetic error
 * `tool_result` so the Messages API accepts the resumed conversation.
 */
export function rewriteJsonlText(content: string, oldId: string, newId: string): string {
  const rawLines = content.split('\n')
  const out: string[] = []
  let lastApiRole: string | undefined
  let lastAssistantToolUseIds: string[] = []
  let lastAssistantRow: Record<string, unknown> | undefined

  for (const line of rawLines) {
    if (line.trim() === '') continue
    try {
      const obj = JSON.parse(line) as Record<string, unknown>
      if (obj.agentId === oldId) {
        obj.agentId = newId
      }
      const type = obj.type
      if (type === 'assistant' || type === 'user') {
        const msg = obj.message as { role?: unknown; content?: unknown } | undefined
        const role = typeof msg?.role === 'string' ? msg.role : String(type)
        if (role === 'assistant') {
          const blocks = Array.isArray(msg?.content) ? (msg.content as Array<Record<string, unknown>>) : []
          const toolIds = blocks
            .filter((b) => b?.type === 'tool_use' && typeof b.id === 'string')
            .map((b) => b.id as string)
          if (lastApiRole === 'assistant' && toolIds.length > 0) {
            lastAssistantToolUseIds = [...lastAssistantToolUseIds, ...toolIds]
            lastAssistantRow = obj
          } else {
            lastApiRole = 'assistant'
            lastAssistantToolUseIds = toolIds
            lastAssistantRow = obj
          }
        } else if (role === 'user') {
          const blocks = Array.isArray(msg?.content) ? (msg.content as Array<Record<string, unknown>>) : []
          const answered = new Set(
            blocks.filter((b) => b?.type === 'tool_result' && typeof b.tool_use_id === 'string').map((b) => b.tool_use_id as string),
          )
          if (answered.size > 0 && lastAssistantToolUseIds.length > 0) {
            lastAssistantToolUseIds = lastAssistantToolUseIds.filter((id) => !answered.has(id))
          }
          if (lastAssistantToolUseIds.length === 0) {
            lastApiRole = 'user'
            lastAssistantRow = undefined
          }
        }
      }
      out.push(JSON.stringify(obj))
    } catch {
      out.push(line)
    }
  }

  if (lastApiRole === 'assistant' && lastAssistantToolUseIds.length > 0 && lastAssistantRow !== undefined) {
    const synthetic: Record<string, unknown> = {
      parentUuid: lastAssistantRow.uuid ?? null,
      isSidechain: true,
      agentId: newId,
      type: 'user',
      message: {
        role: 'user',
        content: lastAssistantToolUseIds.map((id) => ({
          type: 'tool_result',
          tool_use_id: id,
          is_error: true,
          content: 'Interrupted when subagent was stopped by user.',
        })),
      },
      uuid: randomUuid(),
      timestamp: new Date().toISOString(),
      ...(typeof lastAssistantRow.cwd === 'string' && { cwd: lastAssistantRow.cwd }),
      ...(typeof lastAssistantRow.sessionId === 'string' && { sessionId: lastAssistantRow.sessionId }),
      ...(typeof lastAssistantRow.version === 'string' && { version: lastAssistantRow.version }),
    }
    out.push(JSON.stringify(synthetic))
  }

  return `${out.join('\n')}\n`
}

/** Generates a Claude-Code-style subagent ID (`a` + 16 hex chars). */
export function generateAgentId(existing: ReadonlySet<string>): string {
  for (let attempt = 0; attempt < 32; attempt++) {
    let hex = ''
    for (let i = 0; i < 16; i++) {
      hex += Math.floor(Math.random() * 16).toString(16)
    }
    const candidate = `a${hex}`
    if (!existing.has(candidate)) return candidate
  }
  return `a${Date.now().toString(16).padStart(16, '0').slice(-16)}`
}

function randomUuid(): string {
  const hex = (n: number) => {
    let s = ''
    for (let i = 0; i < n; i++) s += Math.floor(Math.random() * 16).toString(16)
    return s
  }
  return `${hex(8)}-${hex(4)}-4${hex(3)}-${(8 + Math.floor(Math.random() * 4)).toString(16)}${hex(3)}-${hex(12)}`
}

/**
 * Streaming Python 3 transcript cloner: rewrites top-level/object `"agentId"`
 * values in raw UTF-8 bytes with constant memory (so 100+ MiB transcripts clone
 * in ~0.15s and lone-surrogate JSON escapes like `\ud83d` survive verbatim),
 * then parses only the trailing assistant/user lines to close any dangling
 * `tool_use` blocks. Writes to a temporary file and atomically renames it into
 * place so a failed clone never leaves a partial `.jsonl` behind.
 */
export const PYTHON_CLONE_SCRIPT = `
import datetime, json, os, sys, uuid

src, dst, old_id, new_id = sys.argv[1:5]
tmp = dst + '.tmp'
old_b = old_id.encode('utf-8')
new_b = new_id.encode('utf-8')
# An unescaped '"agentId":"<id>"' (with unescaped quotes flanking ':') cannot
# appear inside a valid JSON string literal, where quotes are escaped as '\\"'.
# Replacing count=1 updates the top-level agentId field (which Claude Code emits
# near the start of each JSONL row) without touching any nested toolUseResult.
compact_old = b'"agentId":"' + old_b + b'"'
spaced_old = b'"agentId": "' + old_b + b'"'
compact_new = b'"agentId":"' + new_b + b'"'
line_offsets = []

try:
    with open(src, 'rb', buffering=1024 * 1024) as fin, open(tmp, 'wb', buffering=1024 * 1024) as fout:
        offset = 0
        for line in fin:
            line_len = len(line)
            if not line.strip():
                offset += line_len
                continue
            line_offsets.append(offset)
            offset += line_len
            if compact_old in line:
                rewritten = line.replace(compact_old, compact_new, 1)
            elif spaced_old in line:
                rewritten = line.replace(spaced_old, compact_new, 1)
            else:
                rewritten = line
            if not rewritten.endswith(b'\\n'):
                rewritten += b'\\n'
            fout.write(rewritten)

        # Walk backwards from EOF with no fixed tail cap so arbitrarily many
        # trailing progress rows (including agent_progress carrying nested
        # "type":"user"/"assistant") never evict a dangling assistant tool_use.
        answered_ids = set()
        collected_tool_ids = []
        last_assistant_row = None
        saw_assistant = False

        for off in reversed(line_offsets):
            fin.seek(off)
            raw = fin.readline()
            head = raw[:300]
            if (
                (b'"type":"progress"' in head or b'"type": "progress"' in head)
                and b'"type":"assistant"' not in head
                and b'"type":"user"' not in head
                and b'"type": "assistant"' not in head
                and b'"type": "user"' not in head
            ):
                continue
            try:
                obj = json.loads(raw.decode('utf-8', errors='replace'))
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            t = obj.get('type')
            if t not in ('assistant', 'user'):
                continue
            msg = obj.get('message') or {}
            if not isinstance(msg, dict):
                msg = {}
            role = msg.get('role') if isinstance(msg.get('role'), str) else t
            content = msg.get('content')
            blocks = content if isinstance(content, list) else []
            if role == 'user':
                if saw_assistant:
                    break
                tids = [
                    b['tool_use_id']
                    for b in blocks
                    if isinstance(b, dict) and b.get('type') == 'tool_result' and isinstance(b.get('tool_use_id'), str)
                ]
                if not tids:
                    break
                answered_ids.update(tids)
            elif role == 'assistant':
                saw_assistant = True
                if last_assistant_row is None:
                    last_assistant_row = obj
                tids = [
                    b['id']
                    for b in blocks
                    if isinstance(b, dict) and b.get('type') == 'tool_use' and isinstance(b.get('id'), str)
                ]
                if tids:
                    collected_tool_ids = tids + collected_tool_ids

        dangling_tool_ids = [tid for tid in collected_tool_ids if tid not in answered_ids]
        if dangling_tool_ids and last_assistant_row is not None:
            syn = {
                'parentUuid': last_assistant_row.get('uuid'),
                'isSidechain': True,
                'agentId': new_id,
                'type': 'user',
                'message': {
                    'role': 'user',
                    'content': [
                        {
                            'type': 'tool_result',
                            'tool_use_id': tid,
                            'is_error': True,
                            'content': 'Interrupted when subagent was stopped by user.',
                        }
                        for tid in dangling_tool_ids
                    ],
                },
                'uuid': str(uuid.uuid4()),
                'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z'),
            }
            for k in ('cwd', 'sessionId', 'version'):
                if isinstance(last_assistant_row.get(k), str):
                    syn[k] = last_assistant_row[k]
            fout.write((json.dumps(syn, ensure_ascii=True) + '\\n').encode('utf-8'))

    os.replace(tmp, dst)
except BaseException:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
`

/**
 * Fast Python 3 scanner for large `subagents/` directories (hundreds to
 * thousands of subagents): reads `agent-*.meta.json` files locally and prints
 * a JSON object mapping `agentId -> meta` for entries marked `stoppedByUser`
 * or listed in `killed_ids`, avoiding hundreds of individual `$.fs.read` RPCs.
 */
export const PYTHON_SCAN_META_SCRIPT = `
import json, os, sys

sub_dir = sys.argv[1]
killed = set(sys.argv[2:])
out = {}
try:
    names = os.listdir(sub_dir)
except OSError:
    names = []

for name in names:
    if not (name.startswith('agent-') and name.endswith('.meta.json')):
        continue
    aid = name[len('agent-'):-len('.meta.json')]
    if not aid or '.' in aid:
        continue
    path = os.path.join(sub_dir, name)
    try:
        with open(path, 'rb') as f:
            raw = f.read()
    except OSError:
        continue
    if aid not in killed and b'stoppedByUser' not in raw:
        continue
    try:
        meta = json.loads(raw.decode('utf-8', errors='replace'))
    except Exception:
        continue
    if isinstance(meta, dict) and (meta.get('stoppedByUser') is True or aid in killed):
        out[aid] = meta

sys.stdout.write(json.dumps(out, ensure_ascii=True))
`

function storeKey(sessionId: string): string {
  return `${STORE_PREFIX}${sessionId}`
}

function getOrCreateRecord(sessionId: string): SessionRecord {
  let rec = sessions.get(sessionId)
  if (rec === undefined) {
    rec = { aliases: {}, authorizedChildren: {}, updatedAt: Date.now() }
    sessions.set(sessionId, rec)
  }
  return rec
}

async function hydrateSession($: EngineInterface, sessionId: string): Promise<SessionRecord> {
  const existing = sessions.get(sessionId)
  if (existing !== undefined) return existing
  const rec = getOrCreateRecord(sessionId)
  try {
    const saved = (await $.store.get(storeKey(sessionId))) as Partial<SessionRecord> | undefined
    if (saved !== undefined && typeof saved === 'object') {
      if (typeof saved.transcriptPath === 'string') rec.transcriptPath = saved.transcriptPath
      if (saved.aliases && typeof saved.aliases === 'object') {
        Object.assign(rec.aliases, saved.aliases)
      }
      if (saved.authorizedChildren && typeof saved.authorizedChildren === 'object') {
        Object.assign(rec.authorizedChildren, saved.authorizedChildren)
      }
      if (typeof saved.updatedAt === 'number') rec.updatedAt = saved.updatedAt
    }
  } catch {
    // Store unavailable or unreadable — keep in-memory state.
  }
  return rec
}

async function persistSession($: EngineInterface, sessionId: string): Promise<void> {
  const rec = sessions.get(sessionId)
  if (rec === undefined) return
  rec.updatedAt = await $.clock.now().catch(() => Date.now())
  try {
    await $.store.set(storeKey(sessionId), rec)
  } catch {
    // Never fail a resume if the shared store lock is contended.
  }
}

async function pruneOldSessions($: EngineInterface, keepSessionId: string): Promise<void> {
  try {
    const keys = (await $.store.keys()).filter((k) => k.startsWith(STORE_PREFIX))
    if (keys.length <= PRUNE_THRESHOLD) return
    const items = await Promise.all(
      keys.map(async (k) => {
        const val = (await $.store.get(k).catch(() => undefined)) as { updatedAt?: number } | undefined
        return { key: k, updatedAt: typeof val?.updatedAt === 'number' ? val.updatedAt : 0 }
      }),
    )
    items.sort((a, b) => b.updatedAt - a.updatedAt)
    const keepKey = storeKey(keepSessionId)
    for (const stale of items.slice(MAX_STORED_SESSIONS)) {
      if (stale.key !== keepKey) {
        await $.store.delete(stale.key).catch(() => undefined)
      }
    }
  } catch {
    // Best-effort housekeeping only.
  }
}

async function resolveSubagentsDir($: EngineInterface, sessionId: string, rec: SessionRecord): Promise<string | undefined> {
  if (typeof rec.transcriptPath === 'string' && rec.transcriptPath.endsWith('.jsonl')) {
    return `${rec.transcriptPath.slice(0, -'.jsonl'.length)}/subagents`
  }
  const configDir = (await $.env.get('CLAUDE_CONFIG_DIR')) || `${(await $.env.get('HOME')) ?? ''}/.claude`
  const candidates: string[] = []
  const addCwd = (p: string | undefined) => {
    if (!p) return
    candidates.push(`${configDir}/projects/${encodeProjectSlug(p)}/${sessionId}/subagents`)
    if (p.startsWith('/tmp/') || p === '/tmp' || p.startsWith('/var/') || p === '/var') {
      candidates.push(`${configDir}/projects/${encodeProjectSlug(`/private${p}`)}/${sessionId}/subagents`)
    }
  }
  addCwd(await $.session.root().catch(() => undefined))
  addCwd(await $.session.cwd().catch(() => undefined))

  const seen = new Set<string>()
  for (const dir of candidates) {
    if (seen.has(dir)) continue
    seen.add(dir)
    if (await $.fs.exists(dir).catch(() => false)) {
      rec.transcriptPath = `${dir.slice(0, -'/subagents'.length)}.jsonl`
      return dir
    }
  }
  return candidates[0]
}

async function readMeta($: EngineInterface, path: string): Promise<AgentMeta | undefined> {
  try {
    const text = await $.fs.read(path)
    const parsed = JSON.parse(text) as unknown
    return parsed !== null && typeof parsed === 'object' ? (parsed as AgentMeta) : undefined
  } catch {
    return undefined
  }
}

async function listStoppedSubagents(
  $: EngineInterface,
  sessionId: string,
  rec: SessionRecord,
): Promise<{ subDir: string | undefined; stopped: StoppedAgent[]; allDiskIds: Set<string>; liveById: Map<string, AgentInfo> }> {
  const [liveList, subDir] = await Promise.all([
    $.agent.list().catch(() => [] as AgentInfo[]),
    resolveSubagentsDir($, sessionId, rec),
  ])
  const liveById = new Map(liveList.map((a) => [a.id, a]))
  const allDiskIds = new Set<string>()
  if (subDir === undefined) {
    return { subDir: undefined, stopped: [], allDiskIds, liveById }
  }

  const entries: FsEntry[] = await $.fs.list(subDir).catch(() => [])
  const jsonlById = new Map<string, FsEntry>()
  const metaFiles: { id: string; entry: FsEntry }[] = []

  for (const entry of entries) {
    if (entry.kind !== 'file') continue
    const jm = /^agent-([^.]+)\.jsonl$/.exec(entry.name)
    if (jm?.[1]) {
      allDiskIds.add(jm[1])
      jsonlById.set(jm[1], entry)
      continue
    }
    const mm = /^agent-([^.]+)\.meta\.json$/.exec(entry.name)
    if (mm?.[1]) {
      allDiskIds.add(mm[1])
      metaFiles.push({ id: mm[1], entry })
    }
  }

  const killedInMemoryIds: string[] = []
  for (const [id, live] of liveById.entries()) {
    if (live.status === 'killed' || live.taskStatus === 'killed') {
      killedInMemoryIds.push(id)
    }
  }

  // For large sessions (hundreds of subagents), scan meta files in one python3
  // call instead of issuing hundreds of $.fs.read RPCs across the hook bridge.
  let scannedMetas: Record<string, AgentMeta> | undefined
  if (metaFiles.length > FAST_META_SCAN_THRESHOLD) {
    const py = await $.process
      .run(['python3', '-c', PYTHON_SCAN_META_SCRIPT, subDir, ...killedInMemoryIds], { timeoutMs: 10_000 })
      .catch(() => undefined)
    if (py !== undefined && py.exitCode === 0 && py.stdout.trim() !== '') {
      try {
        const parsed = JSON.parse(py.stdout) as unknown
        if (parsed !== null && typeof parsed === 'object') {
          scannedMetas = parsed as Record<string, AgentMeta>
        }
      } catch {
        // Fall through to bounded $.fs.read scan.
      }
    }
  }

  const candidateMetaFiles =
    scannedMetas !== undefined ? metaFiles.filter(({ id }) => Object.prototype.hasOwnProperty.call(scannedMetas, id)) : metaFiles

  const stopped: StoppedAgent[] = []
  for (let i = 0; i < candidateMetaFiles.length; i += META_READ_CONCURRENCY) {
    const batch = candidateMetaFiles.slice(i, i + META_READ_CONCURRENCY)
    await Promise.all(
      batch.map(async ({ id, entry }) => {
        const jsonl = jsonlById.get(id)
        if (jsonl === undefined) return
        const live = liveById.get(id)
        // Skip an old ID that has already been cloned to a replacement on disk;
        // if the replacement itself is later stopped, that replacement is listed instead.
        const aliasedTo = rec.aliases[id]
        if (aliasedTo !== undefined && aliasedTo !== id && jsonlById.has(resolveAlias(rec.aliases, id))) {
          return
        }

        const meta = scannedMetas !== undefined ? scannedMetas[id] : await readMeta($, `${subDir}/${entry.name}`)
        if (meta === undefined) return

        const revivedAfterStop = typeof meta.revivedAt === 'number' && jsonl.mtimeMs >= meta.revivedAt
        const stoppedByUser = meta.stoppedByUser === true && !revivedAfterStop
        const killedInMemory = live !== undefined && (live.status === 'killed' || live.taskStatus === 'killed')
        if (!stoppedByUser && !killedInMemory) return

        const rawParentId = live?.parentId || meta.parentAgentId
        const parentId = rawParentId !== undefined ? resolveAlias(rec.aliases, rawParentId) : undefined

        stopped.push({
          id,
          description: live?.description || meta.description || '(unnamed subagent)',
          agentType: live?.type || meta.agentType || 'subagent',
          name: live?.name || meta.name,
          model: live?.model || meta.model,
          parentId,
          cwd: live?.cwd,
          worktreePath: typeof meta.worktreePath === 'string' ? meta.worktreePath : undefined,
          stoppedByUser,
          killedInMemory,
          mtimeMs: Math.max(jsonl.mtimeMs, entry.mtimeMs),
          jsonlBytes: jsonl.size,
          meta,
        })
      }),
    )
  }

  stopped.sort((a, b) => b.mtimeMs - a.mtimeMs)
  return { subDir, stopped, allDiskIds, liveById }
}

async function sendInternal($: EngineInterface, agentId: string, text: string) {
  internalSends.set(agentId, (internalSends.get(agentId) ?? 0) + 1)
  try {
    return await $.session.send({ to: { agentId }, text })
  } finally {
    const remaining = (internalSends.get(agentId) ?? 1) - 1
    if (remaining <= 0) internalSends.delete(agentId)
    else internalSends.set(agentId, remaining)
  }
}

async function cloneTranscriptFile($: EngineInterface, srcJsonl: string, dstJsonl: string, oldId: string, newId: string, sizeBytes: number): Promise<void> {
  // Prefer streaming Python 3 for large transcripts (and whenever available),
  // falling back to in-memory JS rewrite when under the 4 MiB $.fs cap.
  const py = await $.process
    .run(['python3', '-c', PYTHON_CLONE_SCRIPT, srcJsonl, dstJsonl, oldId, newId], { timeoutMs: 30_000 })
    .catch(() => undefined)
  if (py !== undefined && py.exitCode === 0) {
    return
  }
  await $.fs.remove(dstJsonl).catch(() => undefined)
  if (sizeBytes > INLINE_REWRITE_MAX_BYTES) {
    throw new Error(`Transcript is ${(sizeBytes / (1024 * 1024)).toFixed(1)} MiB (over $.fs 4 MiB limit) and python3 clone failed: ${py?.stderr?.trim() || 'python3 unavailable'}`)
  }
  const content = await $.fs.read(srcJsonl)
  await $.fs.write(dstJsonl, rewriteJsonlText(content, oldId, newId))
}

async function resumeOneAgent(
  $: EngineInterface,
  sessionId: string,
  rec: SessionRecord,
  subDir: string,
  agent: StoppedAgent,
  allDiskIds: Set<string>,
  wakePrompt: string,
  overrideParentId?: string,
): Promise<ResumeOutcome> {
  const warnings: string[] = []
  const checkDir = agent.worktreePath ?? agent.cwd
  if (checkDir !== undefined && !(await $.fs.exists(checkDir).catch(() => true))) {
    warnings.push(`Working directory ${checkDir} no longer exists on disk (its worktree may have been cleaned up on stop).`)
  }
  const finalPrompt = buildWakePrompt(wakePrompt, warnings)

  const srcJsonl = `${subDir}/agent-${agent.id}.jsonl`
  const srcMetaPath = `${subDir}/agent-${agent.id}.meta.json`
  const originalMetaRaw = await $.fs.read(srcMetaPath).catch(() => undefined)
  if (originalMetaRaw === undefined) {
    return { ok: false, oldId: agent.id, error: `Missing metadata file ${srcMetaPath}` }
  }

  const effectiveParent =
    overrideParentId ?? (agent.meta.parentAgentId !== undefined ? resolveAlias(rec.aliases, agent.meta.parentAgentId) : undefined)

  // Step A: Try in-place resume first (same agentId, zero copy). Succeeds after
  // `/resume`/restart or when the task was stopped via TaskStop rather than UI.
  const cleanedMeta: AgentMeta = { ...agent.meta, finished: true }
  delete cleanedMeta.stoppedByUser
  if (effectiveParent !== undefined) cleanedMeta.parentAgentId = effectiveParent

  let deliveredInPlace = false
  let inPlace: { isDelivered: boolean; reason?: string } | undefined
  let sendError: unknown
  let restoreError: unknown
  await $.fs.write(srcMetaPath, JSON.stringify(cleanedMeta))
  try {
    inPlace = await sendInternal($, agent.id, finalPrompt)
    deliveredInPlace = inPlace.isDelivered
  } catch (error) {
    sendError = error
  } finally {
    if (!deliveredInPlace) {
      try {
        await $.fs.write(srcMetaPath, originalMetaRaw)
      } catch (error) {
        restoreError = error
      }
    }
  }

  if (deliveredInPlace) {
    delete rec.authorizedChildren[agent.id]
    toastedStops.delete(agent.id)
    await persistSession($, sessionId)
    return { ok: true, mode: 'in-place', oldId: agent.id, resumedId: agent.id, description: agent.description, warnings }
  }

  if (restoreError !== undefined) {
    const sendDetail = sendError !== undefined ? `${sendError instanceof Error ? sendError.message : String(sendError)}; ` : ''
    return {
      ok: false,
      oldId: agent.id,
      error: `${sendDetail}failed to restore original metadata guard: ${restoreError instanceof Error ? restoreError.message : String(restoreError)}`,
    }
  }
  if (sendError !== undefined) {
    return { ok: false, oldId: agent.id, error: sendError instanceof Error ? sendError.message : String(sendError) }
  }
  if (!isStoppedRefusal(inPlace?.reason)) {
    return { ok: false, oldId: agent.id, error: inPlace?.reason ?? 'SendMessage refused without a reason' }
  }

  // Step B: Live process still holds an in-memory stopped flag for `agent.id`.
  // Clone transcript + cleaned metadata to a fresh ID so disk resume runs cleanly.
  const newId = generateAgentId(allDiskIds)
  allDiskIds.add(newId)
  const dstJsonl = `${subDir}/agent-${newId}.jsonl`
  const dstMetaPath = `${subDir}/agent-${newId}.meta.json`
  const cleanupClone = async () => {
    await $.fs.remove(dstMetaPath).catch(() => undefined)
    await $.fs.remove(dstJsonl).catch(() => undefined)
  }

  try {
    await cloneTranscriptFile($, srcJsonl, dstJsonl, agent.id, newId, agent.jsonlBytes)
    const cloneMeta: AgentMeta = { ...cleanedMeta }
    delete cloneMeta.revivedAt
    await $.fs.write(dstMetaPath, JSON.stringify(cloneMeta))
  } catch (error) {
    await cleanupClone()
    return { ok: false, oldId: agent.id, error: `Failed to clone transcript: ${error instanceof Error ? error.message : String(error)}` }
  }

  let clonedSend: { isDelivered: boolean; reason?: string }
  try {
    clonedSend = await sendInternal($, newId, finalPrompt)
  } catch (error) {
    await cleanupClone()
    return { ok: false, oldId: agent.id, error: `Failed to wake cloned subagent: ${error instanceof Error ? error.message : String(error)}` }
  }
  if (!clonedSend.isDelivered) {
    await cleanupClone()
    return { ok: false, oldId: agent.id, error: clonedSend.reason ?? 'Failed to wake cloned subagent' }
  }

  recordAlias(rec, agent.id, newId)
  delete rec.authorizedChildren[agent.id]
  toastedStops.delete(agent.id)
  await persistSession($, sessionId)
  return { ok: true, mode: 'cloned', oldId: agent.id, resumedId: newId, description: agent.description, warnings }
}

function findTarget(stopped: readonly StoppedAgent[], target: string, aliases: Readonly<Record<string, string>>): { agent: StoppedAgent } | { error: string } {
  if (target.toLowerCase() === 'last') {
    const byUser = stopped.find((a) => a.stoppedByUser) ?? stopped[0]
    return byUser ? { agent: byUser } : { error: 'No stopped subagents found to resume.' }
  }
  const resolved = resolveAlias(aliases, target)
  const exact = stopped.find((a) => a.id === target) ?? (resolved !== target ? stopped.find((a) => a.id === resolved) : undefined)
  if (exact !== undefined) return { agent: exact }

  const byPrefix = stopped.filter((a) => a.id.startsWith(target))
  if (byPrefix.length === 1) return { agent: byPrefix[0]! }
  if (byPrefix.length > 1) {
    return { error: `Ambiguous prefix "${target}" matches ${byPrefix.length} stopped agents: ${byPrefix.map((a) => a.id.slice(0, 12)).join(', ')}` }
  }

  const byName = stopped.filter((a) => a.name === target)
  if (byName.length === 1) return { agent: byName[0]! }
  if (byName.length > 1) {
    return { error: `Multiple stopped agents are named "${target}" (${byName.map((a) => a.id.slice(0, 12)).join(', ')}): pass an id prefix instead.` }
  }

  return { error: `No stopped subagent matches "${target}". Run /resume-agent to list stopped subagents.` }
}

async function handleResumeCommand($: EngineInterface, rawArgs: string): Promise<string> {
  const sessionId = await $.session.id()
  const rec = await hydrateSession($, sessionId)
  const parsed = parseResumeArgs(rawArgs)
  const { subDir, stopped, allDiskIds } = await listStoppedSubagents($, sessionId, rec)

  if (parsed.kind === 'list') {
    return formatStoppedList(stopped, await $.clock.now().catch(() => Date.now()))
  }
  if (subDir === undefined) {
    return "Could not locate this session's subagents directory."
  }

  const match = findTarget(stopped, parsed.target, rec.aliases)
  if ('error' in match) {
    return match.error
  }

  // Snapshot stopped descendants before resuming so lazy revival only covers
  // children already stopped at this moment (never a later intentional stop).
  snapshotStoppedDescendants(rec, match.agent.id, stopped)

  const rootOutcome = await resumeOneAgent($, sessionId, rec, subDir, match.agent, allDiskIds, parsed.message ?? '')
  if (!rootOutcome.ok) {
    return `Could not resume ${match.agent.id}: ${rootOutcome.error}`
  }

  const lines: string[] = []
  if (rootOutcome.mode === 'in-place') {
    lines.push(`Resumed "${rootOutcome.description}" (${rootOutcome.resumedId}) in place with its full transcript intact.`)
  } else {
    lines.push(
      `Resumed "${rootOutcome.description}" (${rootOutcome.oldId} -> ${rootOutcome.resumedId}, cloned from intact transcript). Future SendMessage calls to ${rootOutcome.oldId} and child reports will route to ${rootOutcome.resumedId} automatically.`,
    )
  }
  for (const w of rootOutcome.warnings) {
    lines.push(`  Warning: ${w}`)
  }

  if (parsed.tree) {
    const parentMap = new Map<string, string>([[match.agent.id, rootOutcome.resumedId]])
    const queue = [match.agent.id]
    const visited = new Set<string>([match.agent.id])
    while (queue.length > 0) {
      const parentOldId = queue.shift()!
      const parentNewId = parentMap.get(parentOldId)!
      const kids = stopped.filter((a) => a.parentId === parentOldId && !visited.has(a.id))
      const outcomes = await Promise.all(
        kids.map(async (kid) => {
          visited.add(kid.id)
          // Only the root target receives the human's custom message; descendants
          // get the default continuation prompt so parent-specific instructions are
          // not broadcast to children.
          const outcome = await resumeOneAgent($, sessionId, rec, subDir, kid, allDiskIds, '', parentNewId)
          return { kid, outcome }
        }),
      )
      for (const { kid, outcome } of outcomes) {
        if (outcome.ok) {
          parentMap.set(kid.id, outcome.resumedId)
          queue.push(kid.id)
          const idText = outcome.mode === 'in-place' ? outcome.resumedId : `${outcome.oldId} -> ${outcome.resumedId}`
          lines.push(`  └─ Resumed child "${outcome.description}" (${idText})`)
        } else {
          lines.push(`  └─ Could not resume child ${kid.id}: ${outcome.error}`)
        }
      }
    }
  } else {
    const stoppedKids = stopped.filter((a) => a.parentId === match.agent.id)
    if (stoppedKids.length > 0) {
      const kidIds = stoppedKids.slice(0, 3).map((k) => k.id.slice(0, 9)).join(', ')
      const more = stoppedKids.length > 3 ? ` (+${stoppedKids.length - 3} more)` : ''
      lines.push(
        `  ${stoppedKids.length} stopped child subagent${stoppedKids.length === 1 ? '' : 's'} (${kidIds}${more}) will revive automatically if the resumed agent messages them, or wake one now with /resume-agent <child-id>.`,
      )
    }
  }

  return lines.join('\n')
}

async function maybeToastUserStop($: EngineInterface, agentId: string): Promise<void> {
  try {
    if (!interactiveSession || toastedStops.has(agentId)) return
    const sessionId = await $.session.id().catch(() => undefined)
    if (sessionId === undefined) return
    const rec = await hydrateSession($, sessionId)
    const subDir = await resolveSubagentsDir($, sessionId, rec)
    if (subDir === undefined) return
    const meta = await readMeta($, `${subDir}/agent-${agentId}.meta.json`)
    if (meta?.stoppedByUser !== true) return
    toastedStops.add(agentId)
    const desc = meta.description ? `"${meta.description}"` : agentId.slice(0, 9)
    $.ui.toast(`Stopped ${desc} — /resume-agent ${agentId.slice(0, 9)} to undo`)
  } finally {
    pendingToasts.delete(agentId)
  }
}

function scheduleStopToast($: EngineInterface, agentId: string) {
  if (!interactiveSession || toastedStops.has(agentId) || pendingToasts.has(agentId)) return
  pendingToasts.add(agentId)
  $.clock.after(TOAST_DELAY_MS, () => {
    void maybeToastUserStop($, agentId)
  })
}

export function registerResumeAgent(on: On) {
  on('session.start', { isInteractive: [true, false] }, async ($, e, next) => {
    interactiveSession = e.isInteractive
    const sessionId = await $.session.id().catch(() => undefined)
    if (sessionId !== undefined) {
      await hydrateSession($, sessionId)
      void pruneOldSessions($, sessionId)
    }
    await $.command
      .register({
        name: COMMAND,
        description: COMMAND_DESCRIPTION,
        argumentHint: COMMAND_ARG_HINT,
        immediate: true,
      })
      .catch((err) => {
        $.ui.log(`resume-agent: could not register /${COMMAND}: ${err instanceof Error ? err.message : String(err)}`, { to: 'debug' })
      })
    return next(e)
  })

  on('classic.SessionStart', { hook_event_name: 'SessionStart' }, async ($, e, next) => {
    if (typeof e.session_id === 'string' && typeof e.transcript_path === 'string' && e.transcript_path !== '') {
      const rec = await hydrateSession($, e.session_id)
      rec.transcriptPath = e.transcript_path
      await persistSession($, e.session_id)
    }
    return next(e)
  })

  on('classic.SubagentStop', { hook_event_name: 'SubagentStop' }, async ($, e, next) => {
    if (typeof e.session_id === 'string' && typeof e.transcript_path === 'string' && e.transcript_path !== '') {
      const rec = await hydrateSession($, e.session_id)
      if (rec.transcriptPath === undefined) {
        rec.transcriptPath = e.transcript_path
        await persistSession($, e.session_id)
      }
    }
    return next(e)
  })

  on('command.run', { command: COMMAND }, async ($, e) => {
    try {
      return { text: await handleResumeCommand($, e.args) }
    } catch (error) {
      return { text: `Could not run /${COMMAND}: ${error instanceof Error ? error.message : String(error)}` }
    }
  })

  // Toast an undo hint shortly after an agent turn aborts, if meta.json marks it stoppedByUser.
  on('turn.complete', { reason: 'aborted' }, ($, e, next) => {
    if (e.agentId !== undefined && interactiveSession) {
      scheduleStopToast($, e.agentId)
    }
    return next(e)
  })

  // Route SendMessage calls addressed to an old stopped ID to its resumed replacement,
  // and lazily revive pre-stopped children when their explicitly resumed parent messages them.
  on('session.send', { to: /^/ }, async ($, e, next) => {
    const cleanTo = stripPinRef(e.to)
    if ((internalSends.get(cleanTo) ?? 0) > 0) {
      return next(e)
    }
    const sessionId = await $.session.id().catch(() => undefined)
    if (sessionId === undefined) return next(e)
    const rec = await hydrateSession($, sessionId)

    const aliased = resolveAlias(rec.aliases, cleanTo)
    if (aliased !== cleanTo) {
      return next({ ...e, to: aliased })
    }

    const res = await next(e)
    if (res.isDelivered || !isStoppedRefusal(res.reason) || e.agentId === undefined) {
      return res
    }

    // Only lazily revive children that were already stopped when their ancestor was explicitly resumed.
    const authorizedParentOldId = rec.authorizedChildren[cleanTo]
    if (authorizedParentOldId === undefined) {
      return res
    }
    const resolvedParent = resolveAlias(rec.aliases, authorizedParentOldId)
    if (resolvedParent !== e.agentId) {
      return res
    }

    const { subDir, stopped, allDiskIds } = await listStoppedSubagents($, sessionId, rec)
    if (subDir === undefined) return res
    const child = stopped.find((a) => a.id === cleanTo)
    if (child === undefined) return res

    const outcome = await resumeOneAgent($, sessionId, rec, subDir, child, allDiskIds, e.text, e.agentId)
    if (outcome.ok) {
      return { isDelivered: true }
    }
    return res
  })

  // Reroute completion/failure/stop reports from surviving children whose parent was cloned to a new ID.
  on('agent.report', { status: ['completed', 'failed', 'stopped'] }, async ($, e, next) => {
    if (e.status === 'stopped' && interactiveSession) {
      scheduleStopToast($, e.agentId)
    }
    if (e.parentAgentId === undefined) {
      return next(e)
    }
    const sessionId = await $.session.id().catch(() => undefined)
    if (sessionId === undefined) return next(e)
    const rec = await hydrateSession($, sessionId)
    const targetParent = resolveAlias(rec.aliases, e.parentAgentId)
    if (targetParent === e.parentAgentId) {
      return next(e)
    }
    const reviewed = await next(e)
    if (reviewed.consumed !== undefined) {
      return reviewed
    }
    const reportText = formatForwardedReport(e, reviewed)
    const forwarded = await sendInternal($, targetParent, reportText)
    if (forwarded.isDelivered) {
      if (Array.isArray(e.copiedTo) && e.copiedTo.length > 0) {
        const delivered = new Set<string>([targetParent])
        for (const copyId of e.copiedTo) {
          const copyTarget = resolveAlias(rec.aliases, copyId)
          if (delivered.has(copyTarget)) continue
          delivered.add(copyTarget)
          await sendInternal($, copyTarget, reportText).catch(() => undefined)
        }
      }
      return { consumed: `rerouted report of ${e.agentId} from stopped ${e.parentAgentId} to resumed ${targetParent}` }
    }
    return reviewed
  })
}
