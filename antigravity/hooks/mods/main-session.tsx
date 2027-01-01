import { atom, read } from 'claude-code'
import type {
  Child,
  EngineInterface,
  HttpResponse,
  PromptComposeSection,
  PromptContextBlock,
  Register,
  SessionCompactInput,
  SessionCompactResult,
  SessionMessage,
  ToolCallResult,
  ToolInfo,
  TurnStepChunk,
  TurnStepInput,
  TurnStepResult,
  TurnStepToolUse,
  TurnUsage,
} from 'claude-code'

export const MAIN_NEON_MODEL_ID = 'antigravity/gemini-4-neon'
export const MAIN_NEON_MODEL_NAME = 'Gemini 4 Neon (ACP)'
export const MAIN_NEON_MODEL_DESC = 'Runs main turns via local agy acp (high effort by default)'

const ENGINE_MODE_ATOM = atom({ plugin: 'engine', key: 'mode' }, 'default')
const HANDOFF_MAX_CHARS = 120_000
const HANDOFF_TOOL_INPUT_MAX_CHARS = 2_000
const HANDOFF_TOOL_RESULT_MAX_CHARS = 12_000
const NEON_TOOL_HISTORY_MAX_CHARS = 60_000
const HARNESS_MCP_TOOL_NAME_MAX = 45
const HARNESS_MCP_DESC_MAX_CHARS = 4_096
const MAX_TURN_CHECKPOINTS = 64
const STORE_PREFIX = 'mainAcpSession:'
const NESTED_STORE_PREFIX = 'mainAcpNested:'
/** Stay comfortably below Claude Code's 4 MiB $.process.send limit. */
const IPC_MAX_BYTES = 3_000_000
/** Generous UTF-8 cap for Claude Code host context appended to agy acp systemPrompt. */
const SYSTEM_PROMPT_APPEND_MAX_BYTES = 500_000
const PERMISSION_PROMPT_MAX_CHARS = 1_000
/** Cap on a compaction summary forwarded to a fresh ACP session as its own handoff block. */
const SUMMARY_HANDOFF_MAX_CHARS = 200_000
/** Cap on the Claude-side transcript text a compaction prompt carries (turns Neon never saw). */
const COMPACT_TRANSCRIPT_MAX_CHARS = 400_000
/**
 * `lastSyncedMsgCount` after a Neon compaction reseeded ACP: Neon holds everything up to and
 * including the compaction summary row (the summary sits in its system prompt), and nothing after
 * it. The real count is only known once the compacted transcript is read: `resolveSyncedMsgCount`
 * turns this into the index just past the latest summary row, so turns added after it (a Claude
 * turn before switching back to Neon, say) are still handed over and still compacted.
 */
export const SYNCED_THROUGH_SUMMARY = -1
/** Opening of a compaction summary message, core's and ours alike. */
const COMPACTION_SUMMARY_RE = /^This session is being continued from a previous conversation\b/
export const NEON_COMPACT_SUMMARY_PREAMBLE =
  'This session is being continued from a previous conversation that ran out of context. Gemini 4 Neon (Antigravity ACP) wrote the summary below from its full working context.'
export const AUTO_COMPACT_CONTINUATION_PROMPT =
  'Context was automatically compacted mid-turn. The full conversation summary is in your system prompt under "# Conversation so far (compacted)". Continue the task directly from where you left off without asking the user any further questions.'

/**
 * Instruction files Claude Code loads for a directory its Read/Edit/Write touch below the
 * working directory (the nested loader); `$.fs.ancestors` walks them for agy's file tools.
 */
const NESTED_MEMORY_NAMES: readonly string[] = ['CLAUDE.md', '.claude/CLAUDE.md', 'CLAUDE.local.md']
const KEEP_SESSION_COMPOSE_IDS = new Set([
  'pronouns',
  'action_caution',
  'user_privacy',
  'env_info_simple',
])

/**
 * Claude tools whose work Antigravity's own built-in tools do (read_file, edit_file, write_file,
 * search_web): never proxied. Shell is the exception, by the owner's decision: the managed agent
 * has no run_command, and Claude Code's Bash is exposed as `claude_bash`.
 */
export const ANTIGRAVITY_OWN_TOOLS: ReadonlySet<string> = new Set([
  'Read',
  'Edit',
  'Write',
  'MultiEdit',
  'NotebookEdit',
  'Grep',
  'Glob',
  'WebFetch',
  'WebSearch',
])

/**
 * Built-in Claude Code CLI tools intentionally NOT proxied over `claude_harness` (with reasons):
 * - `EnterWorktree` / `ExitWorktree`: cannot switch git checkouts mid-turn while an ACP prompt is
 *   rooted in an existing workspace (use `Agent` with `isolation: "worktree"` instead).
 * - `ToolSearch`: Claude-native deferred tool loader; agy discovers lazy MCP tools natively via
 *   `call_mcp_tool` and `_meta["antigravity/alwaysLoad"]`.
 */
export const INTENTIONALLY_UNBRIDGED_CLAUDE_TOOLS: Readonly<Record<string, string>> = {
  EnterWorktree: 'Mid-turn checkout switch cannot safely move an active ACP session cwd.',
  ExitWorktree: 'Mid-turn checkout switch cannot safely move an active ACP session cwd.',
  ToolSearch: 'Claude-native deferred tool loader; agy uses lazy MCP discovery natively.',
}

/**
 * Optional or deprecated Claude Code built-in tool parameters intentionally omitted from the
 * `claude_harness` MCP input schemas (verified against Claude Code's `BuiltinToolInputs`).
 */
export const INTENTIONALLY_OMITTED_TOOL_PARAMS: Readonly<Record<string, readonly string[]>> = {
  Agent: ['team_name', 'mode'],
  TaskStop: ['shell_id'],
  ListAgents: ['channel', 'q'],
  ExitPlanMode: ['allowedPrompts'],
  AskUserQuestion: ['answers', 'annotations', 'metadata'],
}

/**
 * Optional Claude Code built-in parameters intentionally marked required on `claude_harness`
 * (e.g. `TaskStop.task_id` because its deprecated `shell_id` alias is omitted).
 */
export const INTENTIONALLY_REQUIRED_TOOL_PARAMS: Readonly<Record<string, readonly string[]>> = {
  TaskStop: ['task_id'],
}

/**
 * Code mode's script tool (the code-mode plugin). While it is in the pool, the main conversation is
 * offered it and little else, and the engine refuses a native call to any tool it left out. That
 * plugin's `tool.offer` hook answers without `next`, so ours hears nothing of what it hides: the
 * pool is the signal.
 */
export const CODE_MODE_TOOL = 'mcp__code-mode__REPL'

/** Tools whose meaning is being the model's own call: made natively in code mode unless known to be hidden. */
const OWN_CALL_TOOLS: ReadonlySet<string> = new Set([
  'Skill',
  'AskUserQuestion',
  'mcp__sminos__AskUserQuestion',
  'mcp__to-human__message',
])

/** What `$.agent.call` cannot stand in for: it refuses Workflow and drops an inline skill's instructions. */
const UNCARRIABLE_TOOLS: ReadonlySet<string> = new Set(['Skill', 'Workflow'])

const TO_HUMAN_TOOLS = new Set(['mcp__to-human__message', 'mcp__maws__message'])

/**
 * Session-only host tools withheld from bridged `antigravity:neon` subagents even if still listed
 * by `$.tool.list()` — subagents return their answer directly to the parent loop and cannot prompt
 * the human, compact the main session, or switch main Plan mode.
 */
export const SUBAGENT_EXCLUDED_TOOLS: ReadonlySet<string> = new Set([
  'mcp__to-human__message',
  'mcp__maws__message',
  'mcp__sminos__AskUserQuestion',
  'mcp__doperpowers__AskUserQuestion',
  'AskUserQuestion',
  'mcp__doperpowers__compact',
  'EnterPlanMode',
  'ExitPlanMode',
  'CronCreate',
  'CronDelete',
  'CronList',
  'ScheduleWakeup',
  'PushNotification',
])

/**
 * How a background subagent's report reaches its caller: Claude Code counts only this call, offers
 * it in no list a mod can read (`$.tool.list()`, `tool.offer`), and nudges a subagent that stopped
 * without it once nothing of its own still runs. So the bridge makes the call at the nudge, with
 * what Neon wrote last, and Neon is never told of the tool.
 */
const HANDBACK_TOOL = 'SubagentHandback'
const HANDBACK_NUDGE_RE = /^\[handback-send-enforce\]/
/** The nudge as Neon reads it, when there is no report to hand back yet. */
const HANDBACK_NUDGE_FOR_NEON =
  'You stopped without a report for your caller. Write it in full as your next message and stop: that message is delivered to them.'

const MAX_STORE_KEYS = 2048
const PRUNE_CHILD_STORE_BATCH = 128
const MAX_TURN_START_TEXTS = 128
const MAX_TRACKED_LOOPS = 2048

type McpToolDef = {
  name: string
  description: string
  inputSchema: Record<string, unknown>
  _meta?: Record<string, unknown>
}

/**
 * agy loads a client's MCP tools lazily behind `call_mcp_tool` unless a tool opts in (its
 * changelog: per-tool `_meta["antigravity/alwaysLoad"]`). The tools Neon calls on most turns are
 * declared to it directly.
 */
const ALWAYS_LOAD_META = { 'antigravity/alwaysLoad': true } as const

export type McpContentBlock =
  | { type: 'text'; text: string }
  | { type: 'image'; data: string; mimeType: string }

type DriverMcpCall = {
  callId: string
  name: string
  arguments: Record<string, unknown>
}

type DriverPermissionOption = {
  optionId: string
  name: string
  kind?: string
}

type DriverUsage = {
  inputTokens?: number
  outputTokens?: number
  cachedReadTokens?: number
  cachedWriteTokens?: number
  thoughtTokens?: number
  totalTokens?: number
}

type DriverEvent =
  | { type: 'ready'; sessionId: string; resumed: boolean; control?: DriverControl | null }
  | { type: 'prompt_active'; turnSeq?: number }
  | { type: 'steer_accepted'; turnSeq?: number; steerId: string }
  | { type: 'steer_rejected'; turnSeq?: number; steerId: string; reason?: string }
  | { type: 'mode_set'; reqId: number; ok: boolean; message?: string }
  | { type: 'thought'; turnSeq?: number; text: string; messageId?: string }
  | { type: 'text'; turnSeq?: number; text: string; messageId?: string }
  | { type: 'agy_tool_start'; turnSeq?: number; toolCallId: string; title: string; kind?: string; paths?: string[] }
  | {
      type: 'agy_tool_update'
      turnSeq?: number
      toolCallId: string
      title?: string
      kind?: string
      status?: string
      paths?: string[]
      input?: string
      output?: string
      diffs?: AgyToolDiff[]
    }
  | {
      type: 'permission_request'
      turnSeq?: number
      reqId: number
      title: string
      kind?: string
      command?: string
      options: DriverPermissionOption[]
    }
  | { type: 'mcp_tool_calls'; turnSeq?: number; calls: DriverMcpCall[] }
  | { type: 'turn_done'; turnSeq?: number; stopReason: string; usage: DriverUsage | null; lastMessageId?: string }
  | { type: 'final_settled'; turnSeq?: number; ok: boolean; lastMessageId?: string }
  | { type: 'turn_error'; turnSeq?: number; message: string }
  | { type: 'context_usage'; turnSeq?: number; used: number; size: number | null }
  | {
      type: 'compact_done'
      reqId: number
      ok: boolean
      text?: string
      message?: string
      usage?: DriverUsage | null
      forkUsed?: number | null
    }
  | { type: 'error'; message: string }

/** The driver's side channel for the hooks module: its `/control/*` base URL and bearer token. */
type DriverControl = { url: string; token: string }

/** How every tool_use_id this module mints begins. */
const TOOL_USE_ID_PREFIX = 'toolu_agy_'

/** A Claude Code tool call emitted under code mode's tool, by its tool_use_id (`serveCarriedCall`). */
type CarriedCall = { tool: string; input: Record<string, unknown> }

type DispatchedMcpCall = {
  callId: string
  toolUseId: string
  mcpName: string
  claudeToolName: string
  isFinalToHumanMessage: boolean
}

type ActiveMainTurn = {
  turnId: string
  turnSeq: number
  modelId: string
  currentAcpMode: string
  startedAt: number
  currentTool: string | null
  agyToolCount: number
  seenAgyToolIds: Set<string>
  agyToolTitles: Map<string, string>
  agyToolKinds: Map<string, string>
  reportedCompletedTools: Set<string>
  lastMessageId: string | null
  accumulatedText: string
  dispatchedCalls: DispatchedMcpCall[]
  pendingFinalMessage: { callId: string; toolUseId: string } | null
  pendingSteers: Map<string, string>
  /** Nested instruction files found for this turn's agy file calls, not yet delivered to Neon. */
  pendingNestedMemory: NestedMemoryItem[]
  promptActive: boolean
  cancelling: boolean
  finalMessageSent: boolean
  synthesizedFinalMessage: boolean
  /** Neon's prompt ended on a tool call: what it wrote before that is no report. */
  endedWithoutText: boolean
  acpAccepted: boolean
  /** True only while a `turn.step` generator is actively running (between steps this is false). */
  inStep: boolean
  done: boolean
  aborted: boolean
}

export type NestedMemoryItem = { path: string; text: string }

export type AgyToolDiff = {
  path?: string
  oldText: string
  newText: string
}

export type AcpTurnCheckpoint = {
  messageId: string
  sessionMsgCount: number
  apiMsgCount: number
  lastAssistantSnippet: string
}

type StoredMainSession = {
  acpSessionId: string
  cwd: string
  syncedMsgCount: number
  updatedAt: number
  turnCheckpoints?: AcpTurnCheckpoint[]
}

type HarnessCatalog = {
  tools: McpToolDef[]
  hasToHumanMessage: boolean
  askToolName: string | null
  askToolMode: 'sheet' | 'dialog' | null
  enabledHostTools: Set<string>
  /** Host tools the engine accepts from this loop only under code mode's tool. */
  carriedTools: ReadonlySet<string>
  /** Whether this loop is in code mode (`CODE_MODE_TOOL`). */
  isCodeMode: boolean
  allowedMcpTools: Set<string>
  mcpToolAliasMap: Map<string, string>
  signature: string
}

export type ApiMessage = {
  role: 'user' | 'assistant'
  content: readonly Record<string, unknown>[]
}

export type InjectedBootstrapState = {
  texts: ReadonlySet<string>
  hasClaudeMd: boolean
  hasDate: boolean
}

export type MainSessionState = {
  /** Subagent id when this state drives an `antigravity:neon` child loop; undefined for main. */
  agentId?: string
  /** Display label for AbovePrompt when driving an `antigravity:neon` child loop. */
  agentLabel?: string
  isInteractive: boolean
  loadNonce: string
  driverToken: Child | null
  driverBuffer: string
  driverCwd: string | null
  driverAdditionalDirs: string[]
  driverAdditionalDirsKey: string
  /** Directories added at runtime via /add-dir (classic.DirectoryAdded). */
  addedDirectories: Set<string>
  /** Cached session prompt.compose sections from the latest driver init/reset. */
  lastComposedSections: readonly PromptComposeSection[] | null
  /** Latest effort seen on a Neon turn.step, reused by /compact and cold side forks. */
  lastSeenEffort: unknown
  acpSessionId: string | null
  resumedOnInit: boolean
  turnSeq: number
  lastSyncedMsgCount: number
  lastCatalogSignature: string
  catalog: HarnessCatalog | null
  capturedPromptContext: readonly PromptContextBlock[] | null
  injectedBootstrapTexts: Set<string>
  injectedClaudeMdFromContext: boolean
  injectedDateFromContext: boolean
  /** Nested instruction files already given to the live ACP session (by path); reset with its context. */
  injectedNestedMemory: Set<string>
  /** Directories whose nested instruction files were already looked up for the live ACP session. */
  nestedCheckedDirs: Set<string>
  /** Nested instruction files a turn found but could not deliver; they open the next prompt. */
  carriedNestedMemory: NestedMemoryItem[]
  activeTurn: ActiveMainTurn | null
  requeueOutbox: string[]
  isNeonModelSelected: boolean
  toolUseSeq: number
  steerSeq: number
  modeReqSeq: number
  compactReqSeq: number
  /** Real ACP context fill (`usage_update.used`) of the live session, as agy last reported it. */
  lastContextUsed: number | null
  /** Subagents/forks whose inherited Neon model `turn.step` redirected to a Claude model, by agentId. */
  redirectedAgentModels: Map<string, string>
  /** Confirmed `antigravity:neon` child agentIds that run on the unified ACP bridge. */
  neonChildAgents: Set<string>
  /** Live per-child bridge states keyed by agentId (closed when idle, resumed on SendMessage). */
  childStates: Map<string, MainSessionState>
  /** Human-readable labels for `antigravity:neon` children (name or description) for AbovePrompt. */
  childLabels: Map<string, string>
  /** Latest effort seen per `antigravity:neon` child, preserved across idle driver retirement. */
  childEfforts: Map<string, unknown>
  /** Latest effective model observed on each child loop's `turn.step` (Neon or Claude override). */
  childObservedModels: Map<string, string>
  /** Turn ID currently owning this loop (set before awaits; protects follow-ups and post-compact cleanup). */
  owningTurnId: string | null
  /** Turn ID whose paused ACP prompt was just compacted mid-turn, awaiting its next-step continuation. */
  compactedMidTurnId: string | null
  /** Pending tool calls from a paused turn whose mid-turn compaction failed, scoped to its turnId and ACP sessionId. */
  failedMidTurnDispatchedCalls: {
    turnId: string
    acpSessionId: string | null
    calls: DispatchedMcpCall[]
  } | null
  /** Registered subagent name (`antigravity:neon`). */
  registeredAgentName: string
  /** Prompt text captured at `turn.start`, keyed by turnId (fallback when child step 0 lacks messages). */
  turnStartTexts: Map<string, string>
  /** Tools withheld by `tool.offer` (`for: 'list'`), keyed by `agentId ?? 'main'`. */
  hiddenToolsByLoop: Map<string, Set<string>>
  /** Main-loop calls in flight under code mode's tool, by tool_use_id. */
  carriedCalls: Map<string, CarriedCall>
  /** The live driver's control channel, from its `ready` event. */
  driverControl: DriverControl | null
  /** Recent failures of Neon-answered engine requests, by request key, so the engine's retries don't fork again. */
  engineRequestFailures: Map<string, { message: string; at: number }>
  /** Per-turn ACP messageId checkpoints for the live ACP session, used to rewind without wiping kept file context. */
  turnCheckpoints: AcpTurnCheckpoint[]
  /** Whether the live ACP session's appended system prompt currently carries the latest compaction summary. */
  hasCompactionSummaryInSystemPrompt: boolean
  /** Timestamps of compactions in this process, keyed by Claude session ID, so session A's compaction never hides session B's Neon tool rows. */
  compactedAtBySession: Map<string, number>
}

export function createMainSessionState(): MainSessionState {
  return {
    isInteractive: true,
    loadNonce: Math.random().toString(36).slice(2, 10),
    driverToken: null,
    driverBuffer: '',
    driverCwd: null,
    driverAdditionalDirs: [],
    driverAdditionalDirsKey: '',
    addedDirectories: new Set(),
    lastComposedSections: null,
    lastSeenEffort: undefined,
    acpSessionId: null,
    resumedOnInit: false,
    turnSeq: 0,
    lastSyncedMsgCount: 0,
    lastCatalogSignature: '',
    catalog: null,
    capturedPromptContext: null,
    injectedBootstrapTexts: new Set(),
    injectedClaudeMdFromContext: false,
    injectedDateFromContext: false,
    injectedNestedMemory: new Set(),
    nestedCheckedDirs: new Set(),
    carriedNestedMemory: [],
    activeTurn: null,
    requeueOutbox: [],
    isNeonModelSelected: false,
    toolUseSeq: 0,
    steerSeq: 0,
    modeReqSeq: 0,
    compactReqSeq: 0,
    lastContextUsed: null,
    redirectedAgentModels: new Map(),
    neonChildAgents: new Set(),
    childStates: new Map(),
    childLabels: new Map(),
    childEfforts: new Map(),
    childObservedModels: new Map(),
    owningTurnId: null,
    compactedMidTurnId: null,
    failedMidTurnDispatchedCalls: null,
    registeredAgentName: 'antigravity:neon',
    turnStartTexts: new Map(),
    hiddenToolsByLoop: new Map(),
    carriedCalls: new Map(),
    driverControl: null,
    engineRequestFailures: new Map(),
    turnCheckpoints: [],
    hasCompactionSummaryInSystemPrompt: false,
    compactedAtBySession: new Map(),
  }
}

function createChildLoopState(
  mainState: MainSessionState,
  agentId: string,
  label: string,
): MainSessionState {
  const child = createMainSessionState()
  child.agentId = agentId
  child.agentLabel = label
  child.isInteractive = mainState.isInteractive
  child.capturedPromptContext = mainState.capturedPromptContext
  child.addedDirectories = mainState.addedDirectories
  child.lastComposedSections = mainState.lastComposedSections
  return child
}

function loopKey(agentId?: string): string {
  return agentId ?? 'main'
}

export function isNeonSubagentType(
  agentType: string | undefined,
  registeredName = 'antigravity:neon',
): boolean {
  if (!agentType) return false
  return agentType === registeredName || agentType === 'antigravity:neon' || agentType === 'neon'
}

export function isMainNeonModel(model: string | undefined): boolean {
  if (!model) return false
  return model.trim().toLowerCase() === MAIN_NEON_MODEL_ID
}

export function resolveMainNeonModelId(effort: unknown): string {
  switch (effort) {
    case 'low':
      return 'gemini-4-neon-low'
    case 'medium':
      return 'gemini-4-neon-medium'
    case 'xhigh':
    case 'max':
      return 'gemini-4-neon-xhigh'
    case 'high':
    default:
      return 'gemini-4-neon-high'
  }
}

export function mapEngineModeToAcpMode(mode: string): string {
  switch (mode) {
    case 'plan':
      return 'plan'
    case 'acceptEdits':
      return 'accept-edits'
    case 'auto':
    case 'bypassPermissions':
      return 'auto'
    default:
      return 'default'
  }
}

export function formatMainTurnStatus(state: MainSessionState): string | null {
  const turn = state.activeTurn
  if (!turn || turn.done) return null
  const parts: string[] = []
  if (turn.currentTool) {
    parts.push(turn.currentTool.slice(0, 48))
  } else {
    parts.push('thinking')
  }
  if (turn.agyToolCount > 0) {
    parts.push(`${turn.agyToolCount} ${turn.agyToolCount === 1 ? 'tool' : 'tools'}`)
  }
  const label = state.agentLabel ? state.agentLabel.slice(0, 28) : 'main'
  return `${label} (${parts.join(' · ')})`
}

export function formatActiveNeonTurns(mainState: MainSessionState): string[] {
  const parts: string[] = []
  const mainStatus = formatMainTurnStatus(mainState)
  if (mainStatus) parts.push(mainStatus)
  for (const child of mainState.childStates.values()) {
    const childStatus = formatMainTurnStatus(child)
    if (childStatus) parts.push(childStatus)
  }
  return parts
}

export function unwrapSingleSystemReminder(text: string): string | null {
  const trimmed = text.trim()
  const openTag = '<system-reminder>'
  const closeTag = '</system-reminder>'
  if (!trimmed.startsWith(openTag) || !trimmed.endsWith(closeTag)) {
    return null
  }
  // Ensure there is only one outer <system-reminder>...</system-reminder> block.
  const firstClose = trimmed.indexOf(closeTag)
  if (firstClose !== trimmed.length - closeTag.length) {
    return null
  }
  return trimmed.slice(openTag.length, -closeTag.length).trim()
}

function isClaudeMdReminderInner(inner: string): boolean {
  return /^Codebase and user instructions are shown below\b/i.test(inner)
}

function isCurrentDateReminderInner(inner: string): boolean {
  return /^Today's date is \d{4}-\d{2}-\d{2}\./i.test(inner)
}

function isNestedMemoryReminderInner(inner: string): boolean {
  return /^Contents of /i.test(inner)
}

/**
 * Extracts file paths from Claude Code's `Contents of <path>:` / `Contents of <path> (…):`
 * instruction blocks so `injectedNestedMemory` tracks only files actually delivered to Neon.
 */
export function extractNestedMemoryPathsFromText(text: string): string[] {
  const out: string[] = []
  const re = /^Contents of ([^\n:]+?)(?: \([^)\n]+\))?:/gm
  let m: RegExpExecArray | null
  while ((m = re.exec(text)) !== null) {
    const p = m[1]?.trim()
    if (p && !out.includes(p)) out.push(p)
  }
  return out
}

function normalizeDirPath(dir: string): string {
  const trimmed = dir.trim()
  if (trimmed.length > 1) return trimmed.replace(/[\\/]+$/, '')
  return trimmed
}

function parseAdditionalDirsFromText(text: string): string[] {
  const out: string[] = []
  const lines = text.split('\n')
  let headerIndent: number | null = null
  for (const line of lines) {
    const header = line.match(/^(\s*)-\s+Additional working directories:\s*$/i)
    if (header) {
      headerIndent = header[1]!.length
      continue
    }
    if (headerIndent !== null) {
      if (!line.trim()) {
        headerIndent = null
        continue
      }
      const item = line.match(/^(\s*)-\s+(.+?)\s*$/)
      if (item && item[1]!.length > headerIndent) {
        const candidate = normalizeDirPath(item[2]!)
        if (candidate && (candidate.startsWith('/') || /^[a-zA-Z]:[\\/]/.test(candidate))) {
          out.push(candidate)
        }
      } else {
        headerIndent = null
      }
    }
  }
  return out
}

/**
 * Collects Claude Code's additional working directories (`--add-dir` / `/add-dir`) from the
 * engine's `env_info_simple` section (falling back to only the latest `# Environment` bootstrap
 * reminder when `env_info_simple` is absent), plus runtime `DirectoryAdded` hooks. Excludes
 * `cwd`, deduplicates, and sorts deterministically.
 */
export function extractAdditionalDirectories(
  composedSections: readonly PromptComposeSection[] | null | undefined,
  messages: readonly ApiMessage[],
  cwd: string,
  extraDirs?: ReadonlySet<string>,
): string[] {
  const normCwd = normalizeDirPath(cwd)
  const found = new Set<string>()
  const add = (dir: string): void => {
    const norm = normalizeDirPath(dir)
    if (norm && norm !== normCwd) found.add(norm)
  }
  let sawEnvSection = false
  for (const s of composedSections ?? []) {
    if (!s || s.id !== 'env_info_simple' || typeof s.text !== 'string') continue
    sawEnvSection = true
    for (const d of parseAdditionalDirsFromText(s.text)) add(d)
  }
  if (!sawEnvSection) {
    // Fallback when prompt.compose did not supply env_info_simple: use ONLY the latest
    // # Environment bootstrap reminder so historical reminders from resumed turns never leak.
    let latestEnvInner: string | null = null
    for (let i = messages.length - 1; i >= 0 && latestEnvInner === null; i--) {
      const msg = messages[i]
      if (!msg || msg.role !== 'user') continue
      for (let j = msg.content.length - 1; j >= 0; j--) {
        const block = msg.content[j]
        if (!block || block.type !== 'text' || typeof block.text !== 'string') continue
        const inner = unwrapSingleSystemReminder(block.text)
        if (inner && /^# Environment\b/i.test(inner)) {
          latestEnvInner = inner
          break
        }
      }
    }
    if (latestEnvInner) {
      for (const d of parseAdditionalDirsFromText(latestEnvInner)) add(d)
    }
  }
  for (const d of extraDirs ?? []) add(d)
  return [...found].sort()
}

export function classifySystemReminder(inner: string): 'bootstrap' | 'per_turn' | 'drop' {
  if (!inner) return 'drop'
  // Explicit drops: wrong-harness boilerplate or noisy per-turn repeats
  if (
    /^You are powered by the model\b/i.test(inner) ||
    /^The following deferred tools are (?:now )?available via ToolSearch\b/i.test(inner) ||
    /^The following tools were loaded earlier in this conversation\b/i.test(inner) ||
    /^doperpowers:to-human output style is active\./i.test(inner) ||
    /^While bypass permissions mode is active:[\s\S]*Do your work through the Bash tool\b/i.test(inner)
  ) {
    return 'drop'
  }
  // Session-level Claude Code context hoisted once into systemPromptAppend
  if (
    isClaudeMdReminderInner(inner) ||
    isCurrentDateReminderInner(inner) ||
    /^# Output Style:/i.test(inner) ||
    /^# Environment\b/i.test(inner) ||
    /^Available agent types for the Agent tool:/i.test(inner) ||
    /^# MCP Server Instructions\b/i.test(inner) ||
    /^The following skills are available for use with the Skill tool:/i.test(inner) ||
    /^SessionStart:/i.test(inner) ||
    // Commit/PR trailer lines (sminos `Sminos-Session:` etc.). Claude reads them from its Bash
    // description and this reminder; Neon has only the reminder. A changed copy is new text,
    // so it is forwarded once more, superseding the earlier one as its own wording says.
    /^Attribution for git commits and pull requests\b/i.test(inner) ||
    /^As you answer the user's questions, you can use the following context:\s*\n# gitStatus\b/i.test(inner)
  ) {
    return 'bootstrap'
  }
  // Explicit per-turn dynamic reminders worth delivering to Neon
  if (
    inner.includes('<task-notification>') ||
    inner.includes('<cross-session-message') ||
    /^Contents of /i.test(inner) ||
    /^The date has changed\./i.test(inner) ||
    /^The following agent types are (?:no longer|now) available:/i.test(inner) ||
    /^While auto mode is active:/i.test(inner) ||
    /^UserPromptSubmit\b/i.test(inner) ||
    /^Note: the file /i.test(inner)
  ) {
    return 'per_turn'
  }
  return 'drop'
}

function collectComposedHostSections(
  sections: readonly PromptComposeSection[] | null | undefined,
): string[] {
  if (!sections || sections.length === 0) return []
  const out: string[] = []
  for (const s of sections) {
    if (!s || s.scope !== 'session') continue
    const text = typeof s.text === 'string' ? s.text.trim() : ''
    if (!text) continue
    if (s.id.includes(':') || KEEP_SESSION_COMPOSE_IDS.has(s.id)) {
      out.push(text)
    }
  }
  return out
}

function collectBootstrapRemindersFromMessages(messages: readonly ApiMessage[]): string[] {
  const seen = new Set<string>()
  const out: string[] = []
  for (const msg of messages) {
    if (msg.role !== 'user') continue
    for (const block of msg.content) {
      if (block.type !== 'text' || typeof block.text !== 'string') continue
      const inner = unwrapSingleSystemReminder(block.text)
      if (!inner || classifySystemReminder(inner) !== 'bootstrap') continue
      if (seen.has(inner)) continue
      seen.add(inner)
      out.push(inner)
    }
  }
  return out
}

export function buildSystemPromptAppend(opts: {
  catalog: HarnessCatalog
  /** True when driving a delegated `antigravity:neon` subagent instead of the main session. */
  isSubagent?: boolean
  promptContextBlocks?: readonly PromptContextBlock[] | null
  composedSections?: readonly PromptComposeSection[] | null
  messages?: readonly ApiMessage[]
  /** A compaction summary seeding a reset ACP session; placed right after the preamble. */
  conversationSummary?: string
  maxBytes?: number
}): {
  text: string
  injectedBootstrapTexts: Set<string>
  includedClaudeMdFromContext: boolean
  includedDateFromContext: boolean
} {
  const maxBytes = opts.maxBytes ?? SYSTEM_PROMPT_APPEND_MAX_BYTES
  const preambleLines = opts.isSubagent
    ? [
        'You are running as a Claude Code subagent (antigravity:neon) via Agent Client Protocol (ACP). Complete your delegated task and return your final result directly to the caller.',
        'Your last message is your report, delivered to the caller when you stop: write it after your last tool call, with everything they need in it. No tool is needed for that.',
        'Follow the Claude Code user/project instructions (CLAUDE.md) and session context appended below, using this tool mapping:',
        '- Built-in file/web operations (Read, Edit, Write, WebSearch mentioned in instructions): use your own built-in Antigravity tools (read_file, edit_file, write_file, search_web).',
      ]
    : [
        'You are running inside Claude Code via Agent Client Protocol (ACP).',
        'Follow the Claude Code user/project instructions (CLAUDE.md), output style, and session context appended below, using this tool mapping:',
        '- Built-in file/web operations (Read, Edit, Write, WebSearch mentioned in instructions): use your own built-in Antigravity tools (read_file, edit_file, write_file, search_web).',
      ]
  if (opts.catalog.enabledHostTools.has('Bash')) {
    preambleLines.push(
      '- Shell (Bash, and Grep/Glob via rg/find): call claude_bash on claude_harness; you have no shell of your own. It is Claude Code\'s Bash, so Claude\'s permission rules and hooks apply and secrets come back as [secret:KEY] handles (write a handle where its value belongs and Bash restores it). run_in_background: true starts a background shell whose completion arrives as a <task-notification>; watch one with claude_monitor, stop one with claude_task_stop.',
    )
  }
  if (opts.catalog.tools.length > 0) {
    const has = (host: string) => opts.catalog.enabledHostTools.has(host)
    const cron = ['Create', 'Delete', 'List'].filter(verb => has(`Cron${verb}`))
    const planMode = ['EnterPlanMode', 'ExitPlanMode'].filter(has)
    const resources = ['ListMcpResourcesTool', 'ReadMcpResourceTool'].filter(has)
    const mappings = [
      ...(has('Agent') ? ['Agent -> claude_agent (supports model opus/fable/sonnet/haiku and subagent_type antigravity:neon or fork)'] : []),
      ...Object.entries(COORDINATION_TOOL_MAP).filter(([, host]) => has(host)).map(([alias, host]) => `${host} -> ${alias}`),
      ...['TaskStop', 'Skill', 'Workflow', 'Monitor'].filter(has).map(host => `${host} -> ${HOST_ALIASES[host]}`),
      ...(cron.length > 0 ? [`Cron${cron.join('/')} -> claude_cron_${cron.join('/').toLowerCase()}`] : []),
      ...['ScheduleWakeup', 'PushNotification', 'ReportFindings'].filter(has).map(host => `${host} -> ${HOST_ALIASES[host]}`),
      ...(planMode.length > 0 ? [`${planMode.join('/')} -> ${planMode.map(host => HOST_ALIASES[host]).join('/')}`] : []),
      ...(opts.catalog.askToolName ? ['AskUserQuestion / mcp__sminos__AskUserQuestion -> claude_ask_user'] : []),
      ...(opts.catalog.allowedMcpTools.size > 0
        ? ['other mcp__* tools (each exposed as its own lazy tool on claude_harness with its full description, or via claude_mcp_call({ tool, input }))']
        : []),
      ...(resources.length > 0 ? [`MCP resources -> ${resources.map(host => HOST_ALIASES[host]).join(' / ')}`] : []),
    ]
    // Only what the catalog holds: a mapping to a tool this loop lacks sends Neon to a call that fails.
    if (mappings.length > 0) {
      preambleLines.push(
        `- Claude Code host extensions (invoke directly or via call_mcp_tool with ServerName="claude_harness"): ${mappings.join(', ')}.`,
      )
    }
  }
  if (opts.catalog.hasToHumanMessage) {
    preambleLines.push(
      '- Output Style / to-human report view: call claude_message({ text, final: true }) (directly or via call_mcp_tool on ServerName="claude_harness") wherever instructions refer to mcp__to-human__message, or reply with plain text at the end of your turn and the bridge will deliver it.',
    )
  }

  const parts: string[] = [preambleLines.join('\n')]
  let usedBytes = utf8ByteLength(parts[0]!)
  const separatorBytes = 2 // two newlines

  const tryAppend = (chunk: string): boolean => {
    const trimmed = chunk.trim()
    if (!trimmed) return false
    const bytes = separatorBytes + utf8ByteLength(trimmed)
    if (usedBytes + bytes > maxBytes) return false
    parts.push(trimmed)
    usedBytes += bytes
    return true
  }

  let includedClaudeMdFromContext = false
  let includedDateFromContext = false

  if (opts.conversationSummary && opts.conversationSummary.trim()) {
    const trimmed = opts.conversationSummary.trim()
    const body = COMPACTION_SUMMARY_RE.test(trimmed)
      ? trimmed
      : `${NEON_COMPACT_SUMMARY_PREAMBLE}\n\n${trimmed}`
    tryAppend(`# Conversation so far (compacted)\n\n${body}`)
  }

  if (opts.promptContextBlocks && opts.promptContextBlocks.length > 0) {
    for (const block of opts.promptContextBlocks) {
      if (!block || typeof block.text !== 'string') continue
      const text = block.text.trim()
      if (!text) continue
      if (tryAppend(text)) {
        if (block.name === 'claudeMd') includedClaudeMdFromContext = true
        if (block.name === 'currentDate') includedDateFromContext = true
      }
    }
  }

  for (const sectionText of collectComposedHostSections(opts.composedSections)) {
    tryAppend(sectionText)
  }

  const injectedBootstrapTexts = new Set<string>()
  const bootstrapReminders = collectBootstrapRemindersFromMessages(opts.messages ?? [])
  for (const inner of bootstrapReminders) {
    if (includedClaudeMdFromContext && isClaudeMdReminderInner(inner)) {
      injectedBootstrapTexts.add(inner)
      continue
    }
    if (includedDateFromContext && isCurrentDateReminderInner(inner)) {
      injectedBootstrapTexts.add(inner)
      continue
    }
    if (tryAppend(inner)) {
      injectedBootstrapTexts.add(inner)
    }
  }

  return {
    text: parts.join('\n\n'),
    injectedBootstrapTexts,
    includedClaudeMdFromContext,
    includedDateFromContext,
  }
}

function dialogAskUserSchema(allowAsync: boolean): Record<string, unknown> {
  return {
    type: 'object',
    properties: {
      ...(allowAsync ? { async: { type: 'boolean', description: 'If false, wait for answer before returning' } } : {}),
      questions: {
        type: 'array',
        minItems: 1,
        maxItems: 4,
        items: {
          type: 'object',
          properties: {
            question: { type: 'string' },
            header: { type: 'string' },
            multiSelect: { type: 'boolean' },
            options: {
              type: 'array',
              minItems: 2,
              maxItems: 4,
              items: {
                type: 'object',
                properties: {
                  label: { type: 'string' },
                  description: { type: 'string' },
                },
                required: ['label', 'description'],
              },
            },
          },
          required: ['question', 'header', 'multiSelect', 'options'],
        },
      },
    },
    required: ['questions'],
  }
}

function sheetAskUserSchema(): Record<string, unknown> {
  return {
    type: 'object',
    additionalProperties: false,
    properties: {
      ask: {
        type: 'array',
        minItems: 1,
        maxItems: 20,
        description: 'Questions to add or revise by id on the session question sheet.',
        items: {
          type: 'object',
          additionalProperties: false,
          required: ['question'],
          properties: {
            id: { type: 'string', pattern: '^q[1-9][0-9]{0,8}$' },
            question: { type: 'string', minLength: 1, maxLength: 2000 },
            header: { type: 'string', maxLength: 60 },
            multiSelect: { type: 'boolean' },
            context: { type: 'string', maxLength: 8000 },
            options: {
              type: 'array',
              maxItems: 12,
              items: {
                type: 'object',
                additionalProperties: false,
                required: ['label'],
                properties: {
                  label: { type: 'string', minLength: 1, maxLength: 200 },
                  description: { type: 'string', maxLength: 500 },
                  preview: { type: 'string', maxLength: 20000 },
                  previewFormat: { type: 'string', enum: ['markdown', 'html'] },
                  recommended: { type: 'boolean' },
                },
              },
            },
            references: {
              type: 'array',
              maxItems: 8,
              items: {
                type: 'object',
                additionalProperties: false,
                required: ['path'],
                properties: {
                  path: { type: 'string', minLength: 1 },
                  lines: { type: 'array', minItems: 2, maxItems: 2, items: { type: 'integer' } },
                },
              },
            },
          },
        },
      },
      withdraw: {
        type: 'array',
        minItems: 1,
        description: 'Ids of open questions to withdraw from the session question sheet.',
        items: { type: 'string', pattern: '^q[1-9][0-9]{0,8}$' },
      },
    },
  }
}

/**
 * Claude Code's Bash input, as this build declares it. The engine lists a session tool's
 * description but never its schema, so the shape is restated here; a field a later build adds
 * still reaches Bash, since `claude_bash` forwards its arguments whole.
 */
const BASH_INPUT_SCHEMA: Record<string, unknown> = {
  type: 'object',
  properties: {
    command: { type: 'string', description: 'The command to execute' },
    description: {
      type: 'string',
      description: 'Clear, concise description of what this command does in active voice (5-10 words for simple commands).',
    },
    timeout: { type: 'number', description: 'Optional timeout in milliseconds (max 600000 for a foreground command)' },
    run_in_background: {
      type: 'boolean',
      description: 'Run the command in the background; its completion arrives later as a task notification.',
    },
    dangerouslyDisableSandbox: {
      type: 'boolean',
      description: 'Override sandbox mode and run the command without sandboxing.',
    },
  },
  required: ['command'],
  additionalProperties: true,
}

const BASH_DESCRIPTION_MAX_CHARS = 8000

function bashToolDescription(claudeDescription: string | undefined): string {
  const head =
    "Run a shell command through Claude Code's Bash tool (your only shell). Claude Code's permission rules, hooks and secret handling apply; output is returned when the command ends, or at once with a task id when run_in_background is true."
  const body = (claudeDescription || '').trim()
  if (!body) return head
  const clipped = body.length > BASH_DESCRIPTION_MAX_CHARS ? `${body.slice(0, BASH_DESCRIPTION_MAX_CHARS)}\n[truncated]` : body
  return `${head}\n\nClaude Code's own description of Bash:\n${clipped}`
}

// Standalone plugins cannot import each other. Mirror sminos/hooks/mods/tools-schema.tsx
// when the engine lists the host tool without its inputSchema.
const SMINOS_TOOLS: Record<string, McpToolDef> = {
  MessageAgent: {
    name: 'claude_message_agent',
    description: 'Send an opaque message to local subagents/teammates, peer sessions, broadcasts, or passive logs (replaces SendMessage; body is never scanned for @tags).',
    inputSchema: {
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
      additionalProperties: true,
    },
    _meta: { ...ALWAYS_LOAD_META },
  },
  SpawnThread: {
    name: 'claude_spawn_thread',
    description: 'Spawn a persistent agent thread on the machine of your choice. Returns its @address, or an accepted request id whose outcome arrives later by message.',
    inputSchema: {
      type: 'object',
      properties: {
        prompt: { type: 'string', description: 'Initial task prompt for the new persistent thread.' },
        name: { type: 'string', description: 'Optional short alias (letters, digits, - and _), e.g. "auth-fix". Omitted: opaque thread-<hex>.' },
        host: { type: 'string', description: 'Optional target machine name (omitted or current machine -> local; another live enrolled machine -> remote). Use ListEnv to inspect available hosts.' },
        cwd: { type: 'string', description: 'Optional working directory. Omitted: uses your current directory locally, or auto-derives the matching repo checkout on a remote host. Pass only to target a different repo or path (for remote hosts, an absolute path or ~/... on that host).' },
        channel: {
          anyOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
          description: 'Optional declared channel(s) to place the new thread in. Omitted: inherits your single active channel. Pass [] to opt out of inheriting.',
        },
        model: { type: 'string', description: 'Optional Claude model id or alias.' },
        effort: { type: 'string', description: 'Optional reasoning effort level (low, medium, high, xhigh, max).' },
      },
      required: ['prompt'],
      additionalProperties: true,
    },
    _meta: { ...ALWAYS_LOAD_META },
  },
  AgentRegistry: {
    name: 'claude_agent_registry',
    description: 'List persistent threads, subagents, or channels, or inspect self / @<tag> for MessageAgent.',
    inputSchema: {
      type: 'object',
      properties: {
        scope: {
          anyOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
          description:
            'What to list or inspect. Omitted: this project, active channels, and your subagents (or all projects when narrowed by host/filter). ' +
            'Keywords: "org", "channels", "subagents", "self". Thread inspection: "@<tag>" (status, summary, reachability, plus subagents if local). ' +
            'Otherwise: project or channel name/id (string or array).',
        },
        host: {
          anyOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
          description: 'Filter to machine(s): "local" (this machine) or machine name/prefix (string or array).',
        },
        include: {
          type: 'string',
          enum: ['stopped', 'all'],
          description: 'Include hidden rows: "stopped" adds wakeable stopped threads; "all" adds retired/ended threads, retired channels, or all finished subagents.',
        },
        filter: {
          type: 'string',
          description: 'Case-insensitive whitespace-separated keyword filter over alias, short id, repo, branch, and work.',
        },
      },
      additionalProperties: true,
    },
  },
  ListEnv: {
    name: 'claude_list_env',
    description: 'Inspect the current environment and hosts available to SpawnThread.',
    inputSchema: {
      type: 'object',
      properties: {
        include_retired: { type: 'boolean', description: 'Include retired machines from the org directory (default false).' },
      },
      additionalProperties: true,
    },
  },
  SearchThreads: {
    name: 'claude_search_threads',
    description: 'Search session summaries and work.',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string', description: 'Natural-language search query over session summaries and work.' },
        scope: {
          anyOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
          description: 'Restrict to "org" (default), or project/channel name(s) or id(s) (string or array).',
        },
        host: {
          anyOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
          description: 'Restrict to machine(s): "local" (this machine) or machine name/prefix (string or array).',
        },
        all: { type: 'boolean', description: 'Include retired/ended threads (default already searches live and wakeable stopped threads).' },
      },
      required: ['query'],
      additionalProperties: true,
    },
  },
  StopThread: {
    name: 'claude_stop_thread',
    description: 'Halt a local sminos thread or permanently retire it.',
    inputSchema: {
      type: 'object',
      properties: {
        target: { type: 'string', description: 'Target local thread (@address, alias, short id, or "self" from the main loop).' },
        mode: { type: 'string', enum: ['halt', 'retire'], description: '"halt" (default): stop process, keep thread wakeable by message. "retire": permanently end thread.' },
        force: { type: 'boolean', description: 'Valid only with mode: "halt". Stop even if wake eligibility cannot be confirmed.' },
        purge: { type: 'boolean', description: 'Valid only with mode: "retire". Delete the retired thread record from the registry.' },
      },
      required: ['target'],
      additionalProperties: true,
    },
  },
}

const SMINOS_TOOL_MAP: Readonly<Record<string, string>> = Object.fromEntries(
  Object.entries(SMINOS_TOOLS).map(([host, tool]) => [tool.name, host]),
)

const COORDINATION_TOOL_MAP: Readonly<Record<string, string>> = {
  claude_send_message: 'SendMessage',
  claude_list_agents: 'ListAgents',
  ...SMINOS_TOOL_MAP,
}

/**
 * The pool's tools this loop can call, and which of them only reach the engine under code mode's
 * tool. `hidden` is what `tool.offer` (or a refused call) showed to be withheld from the loop.
 */
export function callableTools(
  pool: readonly ToolInfo[],
  hidden: ReadonlySet<string> | undefined,
  isSubagent: boolean,
): { tools: ToolInfo[]; carried: Set<string>; isCodeMode: boolean } {
  const carried = new Set<string>()
  const isCodeMode = !isSubagent && pool.some(t => t.name === CODE_MODE_TOOL)
  const tools = pool.filter(t => {
    if (t.name === CODE_MODE_TOOL) return false
    const isHidden = hidden?.has(t.name) ?? false
    if (!isCodeMode) return !isHidden
    if (OWN_CALL_TOOLS.has(t.name) && !isHidden) return true
    if (UNCARRIABLE_TOOLS.has(t.name)) return false
    carried.add(t.name)
    return true
  })
  return { tools, carried, isCodeMode }
}

/** The catalog of what this loop can call now. */
async function currentCatalog(
  $: EngineInterface,
  state: MainSessionState,
  hidden: ReadonlySet<string> | undefined,
): Promise<HarnessCatalog> {
  const isSubagent = state.agentId !== undefined
  const { tools, carried, isCodeMode } = callableTools(await $.tool.list(), hidden, isSubagent)
  state.catalog = { ...buildHarnessCatalog(tools, isSubagent), carriedTools: carried, isCodeMode }
  return state.catalog
}

/**
 * The tool_use block a host call is emitted as: the call itself, or in code mode the script that
 * makes it, under the one tool the engine lets the main conversation call. `serveCarriedCall`
 * answers that block with the tool's own result; the script is what the transcript shows (and what
 * code mode would run if this module lost the call to a reload).
 */
export function hostToolUse(
  toolName: string,
  input: Record<string, unknown>,
  carriedTools: ReadonlySet<string>,
): { name: string; input: Record<string, unknown>; carried?: CarriedCall } {
  if (!carriedTools.has(toolName)) return { name: toolName, input }
  const detail = [input.description, input.command, input.message].find(v => typeof v === 'string' && v.trim() !== '')
  const label = typeof detail === 'string' ? `${toolName}: ${detail.trim().split('\n')[0]!.slice(0, 80)}` : toolName
  return {
    name: CODE_MODE_TOOL,
    input: { code: `await tools[${JSON.stringify(toolName)}](${JSON.stringify(input)})`, description: label },
    carried: { tool: toolName, input },
  }
}

/** The refusal Claude Code writes when the person answers a prompt with No and no words. */
const PLAIN_NO_RE = /STOP what you are doing and wait for the user/

/**
 * Answers a carried call at `tool.call`, so whichever order the plugins load in it comes before
 * code mode's own `tool.run`. `$.agent.call` makes the real call as the main conversation's:
 * its rules, hooks, dialog and auto mode's classifier decide it, under its own name and input.
 */
async function serveCarriedCall(
  $: EngineInterface,
  state: MainSessionState,
  call: CarriedCall,
  signal: AbortSignal,
): Promise<ToolCallResult> {
  const ran = await $.agent.call({ tool: call.tool, input: call.input }, { signal })
  if (ran.deny !== undefined) {
    const turnId = state.activeTurn?.turnId
    // A plain No to the model's own call ends the turn; to this one it only refuses the call.
    if (turnId !== undefined && !signal.aborted && PLAIN_NO_RE.test(ran.deny) && !ran.deny.includes('the user said:')) {
      void $.turn.abort({ turnId }).catch(() => undefined)
    }
    return { deny: ran.deny || 'Permission denied' }
  }
  const text = (ran.text ?? '').replace(/^<tool_use_error>([\s\S]*)<\/tool_use_error>$/, '$1')
  // An error result takes no context, so what hooks left for the model goes on its text.
  if (ran.isError) return { deny: [text || `${call.tool} failed`, ...(ran.context ?? [])].join('\n\n') }
  const blocks: unknown = ran.result
  const hasImage = Array.isArray(blocks) && blocks.some(b => b?.type === 'image')
  return { result: hasImage ? blocks : text, ...(ran.context ? { context: ran.context } : {}) }
}

export function buildHarnessCatalog(
  sessionTools: readonly ToolInfo[],
  isSubagent = false,
): HarnessCatalog {
  const filteredTools = isSubagent
    ? sessionTools.filter(t => !SUBAGENT_EXCLUDED_TOOLS.has(t.name))
    : sessionTools
  const byName = new Map<string, ToolInfo>()
  for (const t of filteredTools) {
    byName.set(t.name, t)
  }

  // sminos hides SendMessage at tool.offer, not tool.list: the pool can still
  // include it for internal deliveries. Only advertise and route the replacement.
  if (byName.has('MessageAgent')) byName.delete('SendMessage')
  if (byName.has('AgentRegistry')) byName.delete('ListAgents')

  const tools: McpToolDef[] = []
  const hasToHumanMessage = !isSubagent && byName.has('mcp__to-human__message')
  const askToolInfo = isSubagent
    ? undefined
    : (byName.get('mcp__sminos__AskUserQuestion') ?? byName.get('AskUserQuestion'))
  const askToolName = askToolInfo?.name ?? null
  const askToolMode: 'sheet' | 'dialog' | null = askToolInfo
    ? /question sheet/i.test(askToolInfo.description || '')
      ? 'sheet'
      : 'dialog'
    : null

  const bashInfo = byName.get('Bash')
  if (bashInfo) {
    tools.push({
      name: 'claude_bash',
      description: bashToolDescription(bashInfo.description),
      inputSchema: BASH_INPUT_SCHEMA,
      _meta: { ...ALWAYS_LOAD_META },
    })
  }

  if (byName.has('Agent')) {
    tools.push({
      name: 'claude_agent',
      description:
        'Spawn a Claude Code subagent (e.g., general-purpose, Explore, doperpowers:reviewer-medium, antigravity:neon). Runs inside Claude Code with full subagent isolation and permissions.',
      inputSchema: {
        type: 'object',
        properties: {
          description: { type: 'string', description: 'Short 3-5 word summary of the task' },
          prompt: { type: 'string', description: 'Complete instructions for the subagent' },
          subagent_type: { type: 'string', description: 'Optional registered subagent type' },
          model: { type: 'string', description: 'Optional Claude model (opus, fable, sonnet, haiku)' },
          effort: {
            type: 'string',
            enum: ['low', 'medium', 'high', 'xhigh', 'max'],
            description: 'Optional reasoning effort level',
          },
          isolation: { type: 'string', enum: ['worktree', 'remote'] },
          run_in_background: {
            type: 'boolean',
            description: 'Run the agent in the background (default true); set false only when your next action depends on its result.',
          },
          name: { type: 'string', description: byName.has('MessageAgent') ? 'Optional subagent name for MessageAgent' : 'Optional subagent name for SendMessage' },
        },
        required: ['description', 'prompt'],
      },
    })
  }

  for (const [host, fallback] of Object.entries(SMINOS_TOOLS)) {
    const info = byName.get(host)
    if (!info) continue
    tools.push({
      ...fallback,
      description: info.description?.trim() || fallback.description,
      inputSchema: info.inputSchema ?? fallback.inputSchema,
    })
  }

  if (byName.has('SendMessage')) {
    tools.push({
      name: 'claude_send_message',
      description: 'Send a follow-up message to a running Claude Code subagent or peer session.',
      inputSchema: {
        type: 'object',
        properties: {
          to: { type: 'string', description: 'Agent ID or name' },
          message: { type: 'string', description: 'Message content' },
          summary: { type: 'string', description: 'Short 5-10 word summary' },
          notify_when_idle: { type: 'boolean' },
        },
        required: ['to', 'message'],
      },
    })
  }

  if (byName.has('TaskStop')) {
    tools.push({
      name: 'claude_task_stop',
      description: 'Stop a running Claude Code background task or subagent by ID or name.',
      inputSchema: {
        type: 'object',
        properties: {
          task_id: { type: 'string', description: 'Background task ID or subagent name' },
        },
        required: ['task_id'],
      },
    })
  }

  if (byName.has('Skill')) {
    tools.push({
      name: 'claude_skill',
      description: 'Invoke a Claude Code skill by exact name (without leading slash).',
      inputSchema: {
        type: 'object',
        properties: {
          skill: { type: 'string', description: 'Exact skill name' },
          args: { type: 'string', description: 'Optional skill arguments' },
        },
        required: ['skill'],
      },
    })
  }

  if (askToolName && askToolMode) {
    tools.push({
      name: 'claude_ask_user',
      description:
        askToolMode === 'sheet'
          ? 'Put or revise questions on this session question sheet (ask/withdraw schema). Returns immediately.'
          : 'Ask the human user a structured multiple-choice question in Claude Code. Use only when blocked on a genuine user decision.',
      inputSchema:
        askToolMode === 'sheet'
          ? sheetAskUserSchema()
          : dialogAskUserSchema(askToolName === 'mcp__sminos__AskUserQuestion'),
    })
  }

  if (hasToHumanMessage) {
    tools.push({
      name: 'claude_message',
      description:
        'Send a Markdown message directly to the human in the to-human report view. Set final: true when ending your turn.',
      inputSchema: {
        type: 'object',
        properties: {
          text: { type: 'string', description: 'Markdown message text' },
          final: { type: 'boolean', description: 'Set true when this message finishes your turn' },
        },
        required: ['text'],
      },
      _meta: { ...ALWAYS_LOAD_META },
    })
  }

  if (byName.has('ListAgents')) {
    tools.push({
      name: 'claude_list_agents',
      description: 'List active Claude Code subagents and peer sessions addressable via claude_send_message.',
      inputSchema: {
        type: 'object',
        properties: {
          cursor: { type: 'string', description: 'Optional pagination cursor from previous listing' },
        },
      },
    })
  }

  if (byName.has('Workflow')) {
    tools.push({
      name: 'claude_workflow',
      description:
        'Run a Claude Code Workflow (named workflow like doperpowers:code-review, inline script, or scriptPath).',
      inputSchema: {
        type: 'object',
        properties: {
          name: { type: 'string', description: 'Predefined workflow name (e.g. doperpowers:code-review)' },
          script: { type: 'string', description: 'Self-contained workflow script' },
          scriptPath: { type: 'string', description: 'Path to a persisted workflow script file' },
          description: { type: 'string', description: 'Short description of what the workflow does' },
          title: { type: 'string', description: 'Optional display title for the workflow run' },
          args: { description: 'JSON input value exposed as global args in the workflow' },
          resumeFromRunId: { type: 'string', description: 'Prior workflow run ID to resume from' },
        },
      },
    })
  }

  if (byName.has('Monitor')) {
    tools.push({
      name: 'claude_monitor',
      description:
        'Watch a background shell command or WebSocket stream and deliver each output line as a session notification.',
      inputSchema: {
        type: 'object',
        properties: {
          description: { type: 'string', description: 'Short description shown in notifications' },
          timeout_ms: { type: 'number', description: 'Deadline in milliseconds (max 600000)' },
          command: { type: 'string', description: 'Shell command whose stdout lines become events' },
          ws: {
            type: 'object',
            properties: {
              url: { type: 'string' },
              protocols: { type: 'array', items: { type: 'string' } },
            },
            required: ['url'],
          },
        },
        required: ['description', 'timeout_ms'],
      },
    })
  }

  if (byName.has('CronCreate')) {
    tools.push({
      name: 'claude_cron_create',
      description: 'Schedule a session-scoped recurring or one-shot prompt using a 5-field local cron expression.',
      inputSchema: {
        type: 'object',
        properties: {
          cron: { type: 'string', description: '5-field local cron expression ("M H DoM Mon DoW")' },
          prompt: { type: 'string', description: 'Prompt to enqueue when the cron fires' },
          recurring: { type: 'boolean', description: 'true (default) for recurring, false for one-shot' },
          durable: { type: 'boolean' },
        },
        required: ['cron', 'prompt'],
      },
    })
  }

  if (byName.has('CronDelete')) {
    tools.push({
      name: 'claude_cron_delete',
      description: 'Delete a scheduled Claude Code cron job by its ID.',
      inputSchema: {
        type: 'object',
        properties: {
          id: { type: 'string', description: 'Cron job ID returned by claude_cron_create' },
        },
        required: ['id'],
      },
    })
  }

  if (byName.has('CronList')) {
    tools.push({
      name: 'claude_cron_list',
      description: 'List active session-scoped Claude Code cron jobs.',
      inputSchema: { type: 'object', properties: {} },
    })
  }

  if (byName.has('ScheduleWakeup')) {
    tools.push({
      name: 'claude_schedule_wakeup',
      description: 'Schedule a dynamic /loop wake-up after a delay in seconds, or stop the loop.',
      inputSchema: {
        type: 'object',
        properties: {
          delaySeconds: { type: 'number', description: 'Seconds from now to wake up (clamped to [60, 3600]). Required unless stop is true.' },
          reason: { type: 'string', description: 'Short sentence explaining the chosen delay. Required unless stop is true.' },
          prompt: { type: 'string', description: 'The /loop input to fire on wake-up. Required unless stop is true.' },
          stop: { type: 'boolean', description: 'Set to true to end the dynamic loop immediately.' },
          noop: { type: 'boolean', description: 'true if nothing changed on this tick; false otherwise. Required unless stop is true.' },
        },
      },
    })
  }

  if (byName.has('PushNotification')) {
    tools.push({
      name: 'claude_push_notification',
      description: 'Send a short push notification (under 200 characters) to the user.',
      inputSchema: {
        type: 'object',
        properties: {
          message: { type: 'string', description: 'Notification body (keep under 200 characters).' },
          status: { type: 'string', enum: ['proactive'] },
        },
        required: ['message'],
      },
    })
  }

  if (byName.has('ReportFindings')) {
    tools.push({
      name: 'claude_report_findings',
      description: 'Report verified code-review findings in structured form.',
      inputSchema: {
        type: 'object',
        properties: {
          level: { type: 'string', enum: ['low', 'medium', 'high', 'xhigh', 'max'] },
          findings: {
            type: 'array',
            items: {
              type: 'object',
              properties: {
                file: { type: 'string' },
                line: { type: 'number' },
                summary: { type: 'string' },
                short_summary: { type: 'string' },
                failure_scenario: { type: 'string' },
                category: { type: 'string' },
                severity: { type: 'string', enum: ['important', 'pre_existing', 'nit'] },
                verdict: { type: 'string', enum: ['CONFIRMED', 'PLAUSIBLE'] },
                outcome: { type: 'string', enum: ['fixed', 'skipped', 'no_change_needed'] },
              },
              required: ['file', 'summary', 'failure_scenario'],
            },
          },
        },
        required: ['findings'],
      },
    })
  }

  if (byName.has('EnterPlanMode')) {
    tools.push({
      name: 'claude_enter_plan_mode',
      description: 'Switch Claude Code into Plan mode for read-only exploration and design before editing.',
      inputSchema: { type: 'object', properties: {} },
    })
  }

  if (byName.has('ExitPlanMode')) {
    tools.push({
      name: 'claude_exit_plan_mode',
      description: 'Request user approval to exit Plan mode and begin implementation.',
      inputSchema: { type: 'object', properties: {} },
    })
  }

  if (byName.has('ListMcpResourcesTool')) {
    tools.push({
      name: 'claude_list_mcp_resources',
      description: 'List resources exposed by Claude Code session MCP servers.',
      inputSchema: {
        type: 'object',
        properties: {
          server: { type: 'string', description: 'Optional MCP server name filter' },
        },
      },
    })
  }

  if (byName.has('ReadMcpResourceTool')) {
    tools.push({
      name: 'claude_read_mcp_resource',
      description: 'Read a specific resource URI from a Claude Code session MCP server.',
      inputSchema: {
        type: 'object',
        properties: {
          server: { type: 'string', description: 'MCP server name' },
          uri: { type: 'string', description: 'Resource URI to read' },
        },
        required: ['server', 'uri'],
      },
    })
  }

  if (byName.has('ReadMcpResourceDirTool')) {
    tools.push({
      name: 'claude_read_mcp_resource_dir',
      description: 'List entries under a directory resource URI from a Claude Code session MCP server.',
      inputSchema: {
        type: 'object',
        properties: {
          server: { type: 'string', description: 'MCP server name' },
          uri: { type: 'string', description: 'Directory resource URI to list' },
        },
        required: ['server', 'uri'],
      },
    })
  }

  const enabledHostTools = new Set<string>()
  for (const t of byName.values()) {
    if (!ANTIGRAVITY_OWN_TOOLS.has(t.name)) {
      enabledHostTools.add(t.name)
    }
  }

  const allowedMcpTools = new Set<string>()
  const mcpToolAliasMap = new Map<string, string>()
  const usedNames = new Set(tools.map(t => t.name))
  usedNames.add('claude_mcp_call')
  const mcpSummaries: string[] = []
  for (const t of filteredTools) {
    if (!t.name.startsWith('mcp__')) continue
    if (
      t.name === 'mcp__to-human__message' ||
      t.name === 'mcp__sminos__AskUserQuestion' ||
      t.name.startsWith('mcp__antigravity__')
    ) {
      continue
    }
    allowedMcpTools.add(t.name)
    const exposedName = toHarnessMcpToolName(t.name, usedNames)
    usedNames.add(exposedName)
    mcpToolAliasMap.set(exposedName, t.name)
    const fullDesc = (t.description || '').trim()
    const boundedDesc =
      fullDesc.length > HARNESS_MCP_DESC_MAX_CHARS
        ? `${fullDesc.slice(0, HARNESS_MCP_DESC_MAX_CHARS)}\n…[truncated]`
        : fullDesc
    const header = exposedName === t.name ? '' : `Claude Code MCP tool: ${t.name}\n`
    const descBody = boundedDesc || `Invoke Claude Code MCP tool ${t.name}.`
    // Expose each MCP tool lazily on claude_harness (no alwaysLoad) so agy lists it under
    // claude_harness Lazy and writes its full description to its MCP schema file on demand.
    tools.push({
      name: exposedName,
      description: `${header}${descBody}`,
      inputSchema: {
        type: 'object',
        additionalProperties: true,
      },
    })
    const firstLine = fullDesc.split('\n')[0]?.trim().slice(0, 90) ?? ''
    const suffix = exposedName === t.name ? '' : ` (lazy tool: ${exposedName})`
    mcpSummaries.push(firstLine ? `- ${t.name}${suffix}: ${firstLine}` : `- ${t.name}${suffix}`)
  }

  if (allowedMcpTools.size > 0) {
    const listed = mcpSummaries.slice(0, 60).join('\n')
    const overflowNote =
      mcpSummaries.length > 60
        ? `\n…and ${mcpSummaries.length - 60} more (all exposed individually as lazy tools on claude_harness).`
        : ''
    const aliasNames = [
      ...(hasToHumanMessage ? ['mcp__to-human__message (same as claude_message)'] : []),
      ...(askToolName ? [`${askToolName} (same as claude_ask_user)`] : []),
    ]
    const aliasNote = aliasNames.length > 0 ? `\nAlso accepted: ${aliasNames.join(', ')}.` : ''
    tools.push({
      name: 'claude_mcp_call',
      description:
        `Call one of the Claude Code session's configured MCP tools (mcp__* only; never built-in file tools; shell is claude_bash). Each mcp__* tool is also exposed individually as a lazy tool on claude_harness with its full description.${aliasNote}\nAvailable tools:\n${listed}${overflowNote}`,
      inputSchema: {
        type: 'object',
        properties: {
          tool: { type: 'string', description: 'Exact mcp__* tool name' },
          input: { type: 'object', description: 'JSON object arguments for the MCP tool' },
        },
        required: ['tool'],
      },
    })
  }

  const signature = `${askToolMode ?? 'none'}|${tools.map(t => `${t.name}:${hashString(t.description)}`).join('|')}`
  return { tools, hasToHumanMessage, askToolName, askToolMode, enabledHostTools, allowedMcpTools, mcpToolAliasMap, carriedTools: new Set(), isCodeMode: false, signature }
}

/**
 * Picks a valid, collision-free tool name on `claude_harness` for a Claude `mcp__*` tool.
 * agy prefixes `mcp_claude_harness_` (19 chars) under Gemini's 64-char function-name limit,
 * so names up to 45 chars keep the exact Claude spelling and longer ones get a deterministic hash.
 */
export function toHarnessMcpToolName(claudeName: string, usedNames: ReadonlySet<string>): string {
  const sanitized = claudeName.replace(/[^A-Za-z0-9_-]/g, '_')
  if (sanitized.length <= HARNESS_MCP_TOOL_NAME_MAX && !usedNames.has(sanitized)) {
    return sanitized
  }
  let suffix = hashHex8(claudeName)
  const prefixLen = HARNESS_MCP_TOOL_NAME_MAX - 1 - suffix.length
  let candidate = `${sanitized.slice(0, prefixLen)}_${suffix}`
  let attempt = 1
  while (usedNames.has(candidate)) {
    suffix = hashHex8(`${claudeName}#${attempt++}`)
    candidate = `${sanitized.slice(0, HARNESS_MCP_TOOL_NAME_MAX - 1 - suffix.length)}_${suffix}`
  }
  return candidate
}

export const HOST_TOOL_MAP: Readonly<Record<string, string>> = {
  claude_bash: 'Bash',
  claude_agent: 'Agent',
  claude_send_message: 'SendMessage',
  claude_list_agents: 'ListAgents',
  claude_task_stop: 'TaskStop',
  claude_skill: 'Skill',
  claude_workflow: 'Workflow',
  claude_monitor: 'Monitor',
  claude_cron_create: 'CronCreate',
  claude_cron_delete: 'CronDelete',
  claude_cron_list: 'CronList',
  claude_schedule_wakeup: 'ScheduleWakeup',
  claude_push_notification: 'PushNotification',
  claude_report_findings: 'ReportFindings',
  claude_enter_plan_mode: 'EnterPlanMode',
  claude_exit_plan_mode: 'ExitPlanMode',
  claude_list_mcp_resources: 'ListMcpResourcesTool',
  claude_read_mcp_resource: 'ReadMcpResourceTool',
  claude_read_mcp_resource_dir: 'ReadMcpResourceDirTool',
}

/** The `claude_harness` name of each host tool. */
const HOST_ALIASES: Readonly<Record<string, string>> = Object.fromEntries(
  Object.entries(HOST_TOOL_MAP).map(([alias, host]) => [host, alias]),
)

export function mapMcpCallToClaudeTool(
  call: DriverMcpCall,
  catalog: HarnessCatalog,
): { toolName: string; input: Record<string, unknown>; isFinalToHumanMessage: boolean } | { error: string } {
  const args = call.arguments
  const directMcp = catalog.mcpToolAliasMap.get(call.name)
  if (directMcp && catalog.allowedMcpTools.has(directMcp)) {
    return { toolName: directMcp, input: args, isFinalToHumanMessage: false }
  }
  const mappedHost = HOST_TOOL_MAP[call.name] ?? SMINOS_TOOL_MAP[call.name]
  if (mappedHost) {
    if (!catalog.enabledHostTools.has(mappedHost)) {
      return { error: `${mappedHost} tool is not available in this session.` }
    }
    return { toolName: mappedHost, input: args, isFinalToHumanMessage: false }
  }
  switch (call.name) {
    case 'claude_ask_user':
      if (!catalog.askToolName) {
        return { error: 'AskUserQuestion tool is not available in this session.' }
      }
      return { toolName: catalog.askToolName, input: args, isFinalToHumanMessage: false }
    case 'claude_message':
      if (!catalog.hasToHumanMessage) {
        return { error: 'mcp__to-human__message is not active in this session.' }
      }
      return {
        toolName: 'mcp__to-human__message',
        input: args,
        isFinalToHumanMessage: args.final === true,
      }
    case 'claude_mcp_call': {
      const target = typeof args.tool === 'string' ? args.tool.trim() : ''
      const aliasInput =
        args.input && typeof args.input === 'object' && !Array.isArray(args.input)
          ? (args.input as Record<string, unknown>)
          : {}
      // Instructions name the message and ask tools by their Claude names; they have dedicated
      // harness tools, so route those names there instead of refusing them.
      if (target === 'mcp__to-human__message') {
        return mapMcpCallToClaudeTool({ ...call, name: 'claude_message', arguments: aliasInput }, catalog)
      }
      if (target === 'mcp__sminos__AskUserQuestion' || (catalog.askToolName !== null && target === catalog.askToolName)) {
        return mapMcpCallToClaudeTool({ ...call, name: 'claude_ask_user', arguments: aliasInput }, catalog)
      }
      if (
        !target ||
        !target.startsWith('mcp__') ||
        ANTIGRAVITY_OWN_TOOLS.has(target) ||
        !catalog.allowedMcpTools.has(target)
      ) {
        return {
          error: `Tool "${target}" is not allowed via claude_mcp_call. Use your own built-in tools for files, claude_bash for shell, or a listed mcp__* tool.`,
        }
      }
      const input =
        args.input && typeof args.input === 'object' && !Array.isArray(args.input)
          ? (args.input as Record<string, unknown>)
          : {}
      return { toolName: target, input, isFinalToHumanMessage: false }
    }
    case HANDBACK_TOOL:
      return { error: 'No tool is needed to hand in your report: write it as your last message and stop. That message is delivered to your caller.' }
    default:
      return { error: `Unknown claude_harness tool: ${call.name}` }
  }
}

function isPureSystemReminder(text: string): boolean {
  const inner = unwrapSingleSystemReminder(text)
  if (inner === null) return false
  // Keep task-notification blocks (subagent completions) and cross-session messages in handoff transcripts.
  if (inner.includes('<task-notification>') || inner.includes('<cross-session-message')) {
    return false
  }
  return true
}

function shouldKeepTextBlockInPrompt(
  text: string,
  injectedBootstrap?: InjectedBootstrapState,
  forwardedBootstrapOut?: Set<string>,
): boolean {
  if (!text.trim()) return false
  const inner = unwrapSingleSystemReminder(text)
  if (inner === null) return true
  const kind = classifySystemReminder(inner)
  if (kind === 'drop') return false
  if (kind === 'per_turn') return true
  // kind === 'bootstrap': skip if already injected into systemPromptAppend; otherwise deliver once.
  if (injectedBootstrap) {
    if (injectedBootstrap.texts.has(inner)) return false
    if (injectedBootstrap.hasClaudeMd && isClaudeMdReminderInner(inner)) return false
    if (injectedBootstrap.hasDate && isCurrentDateReminderInner(inner)) return false
  }
  forwardedBootstrapOut?.add(inner)
  return true
}

export type AcpPromptBlock =
  | { type: 'text'; text: string }
  | { type: 'image'; data: string; mimeType: string }

function collectSucceededToolUseIds(
  messages: readonly { role: 'user' | 'assistant'; content: readonly Record<string, unknown>[] }[],
): Set<string> {
  const succeeded = new Set<string>()
  for (const msg of messages) {
    if (msg.role !== 'user') continue
    for (const block of msg.content) {
      if (
        block.type === 'tool_result' &&
        typeof block.tool_use_id === 'string' &&
        block.is_error !== true
      ) {
        succeeded.add(block.tool_use_id)
      }
    }
  }
  return succeeded
}

function truncateHeadTail(text: string, maxChars: number): string {
  if (text.length <= maxChars) return text
  const omitted = text.length - maxChars
  const head = Math.floor(maxChars * 0.6)
  const tail = Math.max(0, maxChars - head)
  return `${text.slice(0, head)}\n…[truncated ${omitted} chars]…\n${text.slice(text.length - tail)}`
}

function extractToolResultTextForHandoff(raw: unknown): string {
  if (typeof raw === 'string') return raw.trim()
  if (!Array.isArray(raw)) return ''
  const parts: string[] = []
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue
    const rec = item as Record<string, unknown>
    if (rec.type === 'text' && typeof rec.text === 'string' && rec.text.trim()) {
      parts.push(rec.text.trim())
    } else if (rec.type === 'image') {
      parts.push('[image]')
    } else if (typeof rec.type === 'string') {
      parts.push(`[${rec.type}]`)
    }
  }
  return parts.join('\n').trim()
}

function recordNestedReminderCandidate(
  text: string,
  candidates?: Map<string, string>,
): void {
  if (!candidates) return
  const inner = unwrapSingleSystemReminder(text)
  if (!inner || !isNestedMemoryReminderInner(inner)) return
  // Match ONLY the opening instruction header so quoted `Contents of ...` lines in the body
  // are never mistaken for a second delivered instruction file.
  const m = inner.match(/^Contents of ([^\n:]+?)(?: \([^)\n]+\))?:/)
  const p = m?.[1]?.trim()
  const full = text.trim()
  if (p && full) {
    candidates.set(p, full)
  }
}

function extractHandoffMessageText(
  msg: { role: 'user' | 'assistant'; content: readonly Record<string, unknown>[] },
  succeededToolIds: ReadonlySet<string>,
  toolNameById?: ReadonlyMap<string, string>,
  skipCompactionSummary = false,
  nestedCandidatesOut?: Map<string, string>,
): string {
  const parts: string[] = []
  let hasDeliveredReport = false

  for (const block of msg.content) {
    if (
      msg.role === 'assistant' &&
      block.type === 'tool_use' &&
      typeof block.name === 'string' &&
      typeof block.id === 'string'
    ) {
      if (TO_HUMAN_TOOLS.has(block.name)) {
        if (succeededToolIds.has(block.id) && block.input && typeof block.input === 'object') {
          const rec = block.input as Record<string, unknown>
          if (typeof rec.text === 'string' && rec.text.trim()) {
            parts.push(rec.text.trim())
            hasDeliveredReport = true
          }
        }
      } else {
        let inputStr = ''
        if (block.input !== undefined) {
          try {
            inputStr = truncateHeadTail(JSON.stringify(block.input), HANDOFF_TOOL_INPUT_MAX_CHARS)
          } catch {
            inputStr = ''
          }
        }
        parts.push(inputStr ? `[Tool call: ${block.name}(${inputStr})]` : `[Tool call: ${block.name}]`)
      }
    }
  }

  for (const block of msg.content) {
    if (block.type === 'text' && typeof block.text === 'string') {
      const reminderInner = unwrapSingleSystemReminder(block.text)
      // Keep task notifications, cross-session messages, and nested CLAUDE.md reminders
      // loaded by Claude's Read calls so switching Claude -> Neon preserves per-directory rules.
      if (
        reminderInner !== null &&
        !reminderInner.includes('<task-notification>') &&
        !reminderInner.includes('<cross-session-message') &&
        !isNestedMemoryReminderInner(reminderInner)
      ) {
        continue
      }
      if (msg.role === 'user' && reminderInner !== null && isNestedMemoryReminderInner(reminderInner)) {
        recordNestedReminderCandidate(block.text, nestedCandidatesOut)
      }
      const trimmed = block.text.trim()
      if (!trimmed) continue
      if (skipCompactionSummary && COMPACTION_SUMMARY_RE.test(trimmed)) continue
      if (hasDeliveredReport && trimmed === 'Message sent to the human.') continue
      parts.push(trimmed)
    } else if (msg.role === 'user' && block.type === 'tool_result' && typeof block.tool_use_id === 'string') {
      const toolName = toolNameById?.get(block.tool_use_id)
      if (toolName && TO_HUMAN_TOOLS.has(toolName)) continue
      const resultText = extractToolResultTextForHandoff(block.content)
      if (!resultText) continue
      const label = block.is_error === true ? 'Tool error' : 'Tool result'
      const tag = toolName ? `${label} (${toolName})` : label
      parts.push(`[${tag}]:\n${truncateHeadTail(resultText, HANDOFF_TOOL_RESULT_MAX_CHARS)}`)
    }
  }

  return parts.join('\n').trim()
}

function appendContentBlockToPrompt(
  block: Record<string, unknown>,
  out: AcpPromptBlock[],
  injectedBootstrap?: InjectedBootstrapState,
  forwardedBootstrapOut?: Set<string>,
  nestedCandidatesOut?: Map<string, string>,
): void {
  if (block.type === 'text' && typeof block.text === 'string') {
    if (shouldKeepTextBlockInPrompt(block.text, injectedBootstrap, forwardedBootstrapOut)) {
      recordNestedReminderCandidate(block.text, nestedCandidatesOut)
      out.push({ type: 'text', text: block.text })
    }
    return
  }
  if (block.type === 'image' && block.source && typeof block.source === 'object') {
    const src = block.source as Record<string, unknown>
    if (
      src.type === 'base64' &&
      typeof src.data === 'string' &&
      typeof src.media_type === 'string'
    ) {
      out.push({ type: 'image', data: src.data, mimeType: src.media_type })
    } else {
      out.push({ type: 'text', text: '[image block: non-base64 source unsupported]' })
    }
  }
}

function appendToolResultToPrompt(
  block: Record<string, unknown>,
  out: AcpPromptBlock[],
  injectedBootstrap?: InjectedBootstrapState,
  forwardedBootstrapOut?: Set<string>,
  nestedCandidatesOut?: Map<string, string>,
): void {
  const raw = block.content
  if (typeof raw === 'string') {
    if (shouldKeepTextBlockInPrompt(raw, injectedBootstrap, forwardedBootstrapOut)) {
      recordNestedReminderCandidate(raw, nestedCandidatesOut)
      out.push({ type: 'text', text: raw })
    }
    return
  }
  if (!Array.isArray(raw)) return
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue
    const rec = item as Record<string, unknown>
    if (rec.type === 'text' || rec.type === 'image') {
      appendContentBlockToPrompt(rec, out, injectedBootstrap, forwardedBootstrapOut, nestedCandidatesOut)
    } else if (typeof rec.type === 'string') {
      out.push({ type: 'text', text: `[attached non-text block: ${rec.type}]` })
    }
  }
}

function isPureSyntheticToolUseAssistant(
  msg: { role: 'user' | 'assistant'; content: readonly Record<string, unknown>[] } | undefined,
): boolean {
  if (!msg || msg.role !== 'assistant') return false
  let hasToolUse = false
  for (const b of msg.content) {
    if (b.type === 'tool_use') {
      if (typeof b.name === 'string' && TO_HUMAN_TOOLS.has(b.name)) return false
      hasToolUse = true
    } else if (b.type === 'text' && typeof b.text === 'string' && b.text.trim()) {
      return false
    }
  }
  return hasToolUse
}

function isCompactionSummaryMessage(msg: ApiMessage | undefined): boolean {
  if (!msg || msg.role !== 'user') return false
  return msg.content.some(
    b => b.type === 'text' && typeof b.text === 'string' && COMPACTION_SUMMARY_RE.test(b.text.trim()),
  )
}

/** `lastSyncedMsgCount` as an index into `messages`, `SYNCED_THROUGH_SUMMARY` resolved. */
function hasNonSummaryUserContent(msg: ApiMessage | undefined): boolean {
  if (!msg || msg.role !== 'user') return false
  return msg.content.some(
    b =>
      b.type !== 'text' ||
      (typeof b.text === 'string' &&
        b.text.trim().length > 0 &&
        !isPureSystemReminder(b.text) &&
        !COMPACTION_SUMMARY_RE.test(b.text.trim())),
  )
}

export function resolveSyncedMsgCount(count: number, messages: readonly ApiMessage[]): number {
  if (count === SYNCED_THROUGH_SUMMARY) {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (isCompactionSummaryMessage(messages[i])) {
        // When Claude merges the summary row with the first post-compact user prompt into one
        // ApiMessage, keep that message in range so handoff still forwards the user prompt
        // (while skipping the summary block itself).
        return hasNonSummaryUserContent(messages[i]) ? i : i + 1
      }
    }
    return 0
  }
  return Math.max(0, Math.min(count, messages.length))
}

function compactionSummaryText(msg: ApiMessage): string {
  const parts: string[] = []
  for (const b of msg.content) {
    if (b.type === 'text' && typeof b.text === 'string' && !isPureSystemReminder(b.text)) {
      const t = b.text.trim()
      if (t) parts.push(t)
    }
  }
  return parts.join('\n\n')
}

/**
 * Extracts the latest compaction summary text from Claude's API messages, if any.
 * Used when resuming or re-initializing an ACP session so `systemPromptAppend` still carries
 * the compaction summary across process restarts (agy does not persist `systemPrompt.append`).
 */
export function extractLatestCompactionSummary(messages: readonly ApiMessage[]): string | undefined {
  for (let i = messages.length - 1; i >= 0; i--) {
    const msg = messages[i]
    if (!isCompactionSummaryMessage(msg)) continue
    for (const b of msg!.content) {
      if (b.type === 'text' && typeof b.text === 'string' && COMPACTION_SUMMARY_RE.test(b.text.trim())) {
        const summary = b.text.trim()
        if (summary.length > SUMMARY_HANDOFF_MAX_CHARS) {
          return `${summary.slice(0, SUMMARY_HANDOFF_MAX_CHARS)}\n…[summary truncated]`
        }
        return summary
      }
    }
  }
  return undefined
}

/**
 * Prompt blocks carrying `messages[startIdx, endIdx)` to Neon: a compaction summary (core's or a
 * Neon one) as its own block, then Claude-side turns as a compact transcript (`maxChars`, tail kept).
 * Turns with no assistant reply carry nothing worth handing over and yield no transcript, unless
 * `includeUserOnly` (a compaction, whose summary replaces those user messages, must see them).
 */
export function buildHandoffBlocks(
  messages: readonly ApiMessage[],
  startIdx: number,
  endIdx: number,
  maxChars: number,
  includeUserOnly = false,
  skipCompactionSummary = false,
  nestedCandidatesOut?: Map<string, string>,
): AcpPromptBlock[] {
  const blocks: AcpPromptBlock[] = []
  let from = startIdx
  let stripSummaryInSlice = skipCompactionSummary
  for (let i = startIdx; i < endIdx; i++) {
    const msg = messages[i]
    if (!isCompactionSummaryMessage(msg)) continue
    blocks.length = 0
    if (!skipCompactionSummary) {
      let summary = compactionSummaryText(msg!)
      if (summary.length > SUMMARY_HANDOFF_MAX_CHARS) {
        summary = `${summary.slice(0, SUMMARY_HANDOFF_MAX_CHARS)}\n…[summary truncated]`
      }
      blocks.push({ type: 'text', text: `<conversation-summary>\n${summary}\n</conversation-summary>` })
    }
    if (hasNonSummaryUserContent(msg)) {
      from = i
      stripSummaryInSlice = true
    } else {
      from = i + 1
    }
  }
  const slice = messages.slice(from, endIdx)
  if (!includeUserOnly && !slice.some(m => m.role === 'assistant')) return blocks
  const succeededToolIds = collectSucceededToolUseIds(messages.slice(from))
  const toolNameById = new Map<string, string>()
  for (const msg of slice) {
    if (msg.role !== 'assistant') continue
    for (const block of msg.content) {
      if (block.type === 'tool_use' && typeof block.id === 'string' && typeof block.name === 'string') {
        toolNameById.set(block.id, block.name)
      }
    }
  }
  const lines: string[] = []
  for (const msg of slice) {
    const text = extractHandoffMessageText(msg, succeededToolIds, toolNameById, stripSummaryInSlice, nestedCandidatesOut)
    if (!text) continue
    const label = msg.role === 'user' ? 'User' : 'Assistant'
    lines.push(`${label}: ${text}`)
  }
  if (lines.length === 0) return blocks
  let joined = lines.join('\n\n')
  if (joined.length > maxChars) {
    joined = `…[earlier turns truncated]\n\n${joined.slice(-maxChars)}`
  }
  blocks.push({
    type: 'text',
    text: `<claude-session-context>\nPrior conversation context from Claude Code before switching to Gemini 4 Neon:\n\n${joined}\n</claude-session-context>`,
  })
  return blocks
}

export function extractLatestUserPromptBlocks(
  messages: readonly ApiMessage[],
  lastSyncedMsgCount: number,
  includeHandoff: boolean,
  injectedBootstrap?: InjectedBootstrapState,
  forwardedBootstrapOut?: Set<string>,
  skipCompactionSummaryInPrompt = false,
  nestedCandidatesOut?: Map<string, string>,
): AcpPromptBlock[] {
  let lastUserIdx = -1
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i]?.role === 'user') {
      lastUserIdx = i
      break
    }
  }
  if (lastUserIdx < 0) return []

  // When an outer hook (such as sminos bridge-media) handles step 0 with a synthetic Read,
  // messages[lastUserIdx] holds that Read's tool_result while the original user prompt sits
  // immediately before the synthetic assistant tool_use message(s). Walk back so the original
  // user request stays the active prompt (not demoted to prior handoff) and its Read attachments
  // are forwarded alongside it.
  let promptUserIdx = lastUserIdx
  const syntheticResultIndices: number[] = []
  while (promptUserIdx >= 2) {
    const cur = messages[promptUserIdx]
    const prevAssistant = messages[promptUserIdx - 1]
    const prevUser = messages[promptUserIdx - 2]
    const hasToolResult = Boolean(cur?.content.some(b => b.type === 'tool_result'))
    if (hasToolResult && isPureSyntheticToolUseAssistant(prevAssistant) && prevUser?.role === 'user') {
      syntheticResultIndices.unshift(promptUserIdx)
      promptUserIdx -= 2
    } else {
      break
    }
  }

  const blocks: AcpPromptBlock[] = []

  // If Claude ran turns since Neon's last turn (or before switching to Neon mid-session), or a
  // compaction summary stands in for earlier turns, prepend them so Neon has continuity.
  const startIdx = Math.max(0, Math.min(lastSyncedMsgCount, promptUserIdx))
  if (includeHandoff && promptUserIdx > startIdx) {
    blocks.push(
      ...buildHandoffBlocks(
        messages,
        startIdx,
        promptUserIdx,
        HANDOFF_MAX_CHARS,
        false,
        skipCompactionSummaryInPrompt,
        nestedCandidatesOut,
      ),
    )
  }

  const promptMsg = messages[promptUserIdx]
  if (promptMsg) {
    // When Claude merges the post-compact summary row with the first user prompt into one
    // ApiMessage, skip the duplicate summary text block if Neon already holds it in systemPromptAppend.
    const isSummaryPromptMsg = skipCompactionSummaryInPrompt && isCompactionSummaryMessage(promptMsg)
    const hasNonSummaryBlock =
      isSummaryPromptMsg &&
      promptMsg.content.some(
        b =>
          b.type !== 'text' ||
          (typeof b.text === 'string' &&
            b.text.trim().length > 0 &&
            !isPureSystemReminder(b.text) &&
            !COMPACTION_SUMMARY_RE.test(b.text.trim())),
      )
    let emittedContinuation = false
    for (const block of promptMsg.content) {
      if (
        isSummaryPromptMsg &&
        block.type === 'text' &&
        typeof block.text === 'string' &&
        COMPACTION_SUMMARY_RE.test(block.text.trim())
      ) {
        if (!hasNonSummaryBlock && !emittedContinuation) {
          // Mid-turn auto-compact continuation: Neon already holds the summary in systemPromptAppend,
          // so replace the duplicate summary body with a crisp continuation prompt.
          blocks.push({ type: 'text', text: AUTO_COMPACT_CONTINUATION_PROMPT })
          emittedContinuation = true
        }
        continue
      }
      if (block.type === 'tool_result') {
        appendToolResultToPrompt(block, blocks, injectedBootstrap, forwardedBootstrapOut, nestedCandidatesOut)
      } else {
        appendContentBlockToPrompt(block, blocks, injectedBootstrap, forwardedBootstrapOut, nestedCandidatesOut)
      }
    }
  }

  for (const idx of syntheticResultIndices) {
    const resMsg = messages[idx]
    if (!resMsg) continue
    for (const block of resMsg.content) {
      if (block.type === 'tool_result') {
        appendToolResultToPrompt(block, blocks, injectedBootstrap, forwardedBootstrapOut, nestedCandidatesOut)
      } else {
        appendContentBlockToPrompt(block, blocks, injectedBootstrap, forwardedBootstrapOut, nestedCandidatesOut)
      }
    }
  }

  return blocks
}

/**
 * The report to hand back for a subagent that Claude Code nudged for it: the text of its last
 * message. Null when there is no nudge, no such text, or more to read than the nudge, all of which
 * are Neon's to answer. `startText` is the turn's own text, which the messages may not hold yet.
 * The message goes whole, with what Neon said between agy's own tools: a few words too many cost the
 * caller nothing, a report left out because a small tool call came after it would.
 */
export function reportToHandBack(messages: readonly ApiMessage[], startText = ''): string | null {
  let lastAssistantIdx = messages.length - 1
  while (lastAssistantIdx >= 0 && messages[lastAssistantIdx]!.role !== 'assistant') lastAssistantIdx--
  if (lastAssistantIdx < 0) return null
  const arrived = messages.slice(lastAssistantIdx + 1).flatMap(m => m.content)
  const texts = arrived
    .filter(b => b.type === 'text' && typeof b.text === 'string' && b.text.trim() !== '' && !isPureSystemReminder(b.text))
    .map(b => String(b.text).trim())
  if (texts.length === 0) texts.push(startText.trim())
  if (arrived.some(b => b.type !== 'text') || texts.length !== 1 || !HANDBACK_NUDGE_RE.test(texts[0]!)) return null
  const report = messages[lastAssistantIdx]!.content
    .filter(b => b.type === 'text' && typeof b.text === 'string')
    .map(b => String(b.text))
    .join('\n\n')
    .trim()
  return report || null
}

/**
 * A subagent's messages as Neon is to read them, in the same rows: without the hand-back calls made
 * for it, whose report is its own last message, or the nudges they answered. A hand-back that was
 * refused and a nudge still open say so in words that name no tool.
 */
export function withoutHandbacks(messages: readonly ApiMessage[]): ApiMessage[] {
  const handbackIds = new Set<unknown>()
  const lastAssistantIdx = messages.map(m => m.role).lastIndexOf('assistant')
  return messages.map((msg, i) => ({
    ...msg,
    content: msg.content.flatMap((b): Record<string, unknown>[] => {
      if (b.type === 'tool_use' && b.name === HANDBACK_TOOL) {
        handbackIds.add(b.id)
        return []
      }
      if (b.type === 'tool_result' && handbackIds.has(b.tool_use_id)) {
        const answer = extractToolResultTextForHandoff(b.content)
        const isRefused = b.is_error === true || /"success":\s*false/.test(answer)
        return isRefused ? [{ type: 'text', text: `Your report was not delivered: ${answer}` }] : []
      }
      if (b.type === 'text' && typeof b.text === 'string' && HANDBACK_NUDGE_RE.test(b.text.trim())) {
        return i > lastAssistantIdx ? [{ type: 'text', text: HANDBACK_NUDGE_FOR_NEON }] : []
      }
      return [b]
    }),
  }))
}

export function extractTrailingUserSteerBlocks(
  messages: readonly ApiMessage[],
  injectedBootstrap?: InjectedBootstrapState,
  forwardedBootstrapOut?: Set<string>,
  nestedCandidatesOut?: Map<string, string>,
): AcpPromptBlock[] {
  let lastAssistantIdx = -1
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i]?.role === 'assistant') {
      lastAssistantIdx = i
      break
    }
  }
  const trailing = lastAssistantIdx >= 0 ? messages.slice(lastAssistantIdx + 1) : messages
  const blocks: AcpPromptBlock[] = []
  for (const msg of trailing) {
    if (msg.role !== 'user') continue
    for (const block of msg.content) {
      if (block.type === 'text' && typeof block.text === 'string') {
        if (shouldKeepTextBlockInPrompt(block.text, injectedBootstrap, forwardedBootstrapOut)) {
          recordNestedReminderCandidate(block.text, nestedCandidatesOut)
          blocks.push({ type: 'text', text: block.text })
        }
      } else if (block.type === 'image' && block.source && typeof block.source === 'object') {
        const src = block.source as Record<string, unknown>
        if (
          src.type === 'base64' &&
          typeof src.data === 'string' &&
          typeof src.media_type === 'string'
        ) {
          blocks.push({ type: 'image', data: src.data, mimeType: src.media_type })
        }
      }
    }
  }
  return blocks
}

export function extractToolResultsFromMessages(
  messages: readonly { role: 'user' | 'assistant'; content: readonly Record<string, unknown>[] }[],
  toolUseIds: ReadonlySet<string>,
): Map<string, { content: McpContentBlock[]; isError: boolean }> {
  const results = new Map<string, { content: McpContentBlock[]; isError: boolean }>()
  if (toolUseIds.size === 0) return results

  // Scope scan strictly to user messages AFTER the assistant message that emitted this batch,
  // so an earlier turn's tool_result can never be picked up by mistake.
  let scanStart = 0
  let sawAnyAssistant = false
  let matchedAssistant = -1
  for (let i = messages.length - 1; i >= 0; i--) {
    const msg = messages[i]
    if (!msg || msg.role !== 'assistant') continue
    sawAnyAssistant = true
    const hasBatchToolUse = msg.content.some(
      b => b.type === 'tool_use' && typeof b.id === 'string' && toolUseIds.has(b.id),
    )
    if (hasBatchToolUse) {
      matchedAssistant = i
      break
    }
  }
  if (matchedAssistant >= 0) {
    scanStart = matchedAssistant + 1
  } else if (sawAnyAssistant) {
    // Assistant messages exist in transcript, but none carried this batch's tool_use IDs.
    return results
  }

  for (let i = messages.length - 1; i >= scanStart && results.size < toolUseIds.size; i--) {
    const msg = messages[i]
    if (!msg || msg.role !== 'user') continue
    for (const block of msg.content) {
      if (block.type !== 'tool_result' || typeof block.tool_use_id !== 'string') continue
      if (!toolUseIds.has(block.tool_use_id) || results.has(block.tool_use_id)) continue
      const isError = block.is_error === true
      const rawContent = block.content
      const content: McpContentBlock[] = []

      if (typeof rawContent === 'string') {
        if (rawContent) content.push({ type: 'text', text: rawContent })
      } else if (Array.isArray(rawContent)) {
        for (const item of rawContent) {
          if (!item || typeof item !== 'object') continue
          const rec = item as Record<string, unknown>
          if (rec.type === 'text' && typeof rec.text === 'string') {
            if (rec.text) content.push({ type: 'text', text: rec.text })
          } else if (rec.type === 'image' && rec.source && typeof rec.source === 'object') {
            const src = rec.source as Record<string, unknown>
            if (
              src.type === 'base64' &&
              typeof src.data === 'string' &&
              typeof src.media_type === 'string'
            ) {
              content.push({ type: 'image', data: src.data, mimeType: src.media_type })
            } else {
              content.push({ type: 'text', text: '[image tool result block: non-base64 source unsupported]' })
            }
          } else if (typeof rec.type === 'string') {
            content.push({ type: 'text', text: `[non-text tool result block: ${rec.type}]` })
          }
        }
      }

      results.set(block.tool_use_id, {
        content: content.length > 0 ? content : [{ type: 'text', text: isError ? 'Tool call failed' : 'ok' }],
        isError,
      })
    }
  }
  return results
}

const UTF8_ENCODER = new TextEncoder()
const TRUNCATION_SUFFIX = '\n...[truncated: exceeded IPC payload limit]'

export function utf8ByteLength(str: string): number {
  return UTF8_ENCODER.encode(str).byteLength
}

function serializedCommandBytes(cmd: Record<string, unknown>): number {
  return utf8ByteLength(`${JSON.stringify(cmd)}\n`)
}

function truncateTextToFitCommand(
  text: string,
  maxBytes: number,
  buildWithText: (candidate: string) => Record<string, unknown>,
): string | null {
  if (serializedCommandBytes(buildWithText(TRUNCATION_SUFFIX)) > maxBytes) {
    return null
  }
  let lo = 0
  let hi = text.length
  while (lo < hi) {
    let mid = Math.ceil((lo + hi) / 2)
    // Avoid splitting a UTF-16 surrogate pair
    if (mid > 0 && mid < text.length) {
      const code = text.charCodeAt(mid - 1)
      if (code >= 0xd800 && code <= 0xdbff) {
        mid -= 1
      }
    }
    if (mid <= lo) break
    const candidate = `${text.slice(0, mid)}${TRUNCATION_SUFFIX}`
    if (serializedCommandBytes(buildWithText(candidate)) <= maxBytes) {
      lo = mid
    } else {
      hi = mid - 1
    }
  }
  return `${text.slice(0, lo)}${TRUNCATION_SUFFIX}`
}

function boundBlocksForSerializedCommand<T extends AcpPromptBlock>(
  blocks: readonly T[],
  buildCmd: (items: T[]) => Record<string, unknown>,
  maxBytes: number,
  imageOmitLabel: (mimeType: string) => string,
  emptyFallback: T[] | null,
): T[] {
  const working: T[] = [...blocks]
  if (serializedCommandBytes(buildCmd(working)) <= maxBytes) {
    return working
  }

  // Pass 1: drop oversized image blocks from back to front with an explicit omission marker.
  for (let i = working.length - 1; i >= 0 && serializedCommandBytes(buildCmd(working)) > maxBytes; i--) {
    const item = working[i]
    if (item && item.type === 'image') {
      working[i] = { type: 'text', text: imageOmitLabel(item.mimeType) } as T
    }
  }
  if (serializedCommandBytes(buildCmd(working)) <= maxBytes) {
    return working
  }

  // Pass 2: build output sequentially, truncating or dropping text blocks strictly by final UTF-8 JSON bytes.
  const out: T[] = []
  for (const item of working) {
    const withItem = [...out, item]
    if (serializedCommandBytes(buildCmd(withItem)) <= maxBytes) {
      out.push(item)
      continue
    }
    if (item.type === 'text') {
      const fitted = truncateTextToFitCommand(item.text, maxBytes, candidate =>
        buildCmd([...out, { type: 'text', text: candidate } as T]),
      )
      if (fitted !== null) {
        out.push({ type: 'text', text: fitted } as T)
      }
      break
    }
  }

  if (out.length === 0 && emptyFallback) {
    return emptyFallback
  }
  return out
}

export function boundPromptBlocksForIpc(
  blocks: readonly AcpPromptBlock[],
  maxBytes: number = IPC_MAX_BYTES,
  envelope: Record<string, unknown> = {
    type: 'prompt',
    turnSeq: 0,
    modelId: 'gemini-4-neon-xhigh',
    mode: 'accept-edits',
  },
): AcpPromptBlock[] {
  return boundBlocksForSerializedCommand(
    blocks,
    items => ({ ...envelope, prompt: items }),
    maxBytes,
    mime => `[image omitted (${mime}): payload exceeds ${Math.floor(maxBytes / (1024 * 1024))} MiB IPC limit]`,
    null,
  )
}

export function boundMcpContentForIpc(
  content: readonly McpContentBlock[],
  maxBytes: number = IPC_MAX_BYTES,
  envelope: Record<string, unknown> = {
    type: 'mcp_tool_result',
    callId: 'mcp_0',
    isError: false,
  },
): McpContentBlock[] {
  return boundBlocksForSerializedCommand(
    content,
    items => ({ ...envelope, content: items }),
    maxBytes,
    mime => `[image tool result omitted (${mime}): exceeds ${Math.floor(maxBytes / (1024 * 1024))} MiB IPC limit]`,
    [{ type: 'text', text: '[tool result omitted: exceeded IPC payload limit]' }],
  )
}

function isRecordedMessageDelivered(
  recorded: { content: McpContentBlock[]; isError: boolean } | undefined,
): boolean {
  if (!recorded || recorded.isError) return false
  return recorded.content.some(b => b.type === 'text' && b.text.trim().length > 0)
}

/**
 * The step's usage as Claude Code reads it. ACP's prompt result sums every model call in the
 * turn, which overstates the context many times over on a tool-heavy turn and trips Claude's
 * auto-compaction early; agy's `usage_update.used` is the real context fill, so when known it is
 * the input side (less the output it already includes) and the summed figures are not used.
 */
export function toTurnUsage(
  usage: DriverUsage | null,
  modelId: string,
  contextUsed: number | null = null,
): TurnUsage | null {
  if (typeof contextUsed === 'number' && Number.isFinite(contextUsed) && contextUsed >= 0) {
    const output = usage && typeof usage.outputTokens === 'number' ? usage.outputTokens : 0
    return {
      input_tokens: Math.max(0, contextUsed - output),
      output_tokens: output,
      cache_read_input_tokens: 0,
      cache_creation_input_tokens: 0,
      model: modelId,
    }
  }
  if (!usage) return null
  const input = typeof usage.inputTokens === 'number' ? usage.inputTokens : 0
  const output = typeof usage.outputTokens === 'number' ? usage.outputTokens : 0
  const cacheRead = typeof usage.cachedReadTokens === 'number' ? usage.cachedReadTokens : 0
  const cacheWrite = typeof usage.cachedWriteTokens === 'number' ? usage.cachedWriteTokens : 0
  return {
    input_tokens: Math.max(0, input - cacheRead),
    output_tokens: output,
    cache_read_input_tokens: cacheRead,
    cache_creation_input_tokens: cacheWrite,
    model: modelId,
  }
}

function pickPermissionOption(
  options: readonly DriverPermissionOption[],
  wantAllow: boolean,
): string | null {
  const allowKinds = wantAllow ? ['allow_once', 'allow_always'] : ['reject_once', 'reject_always']
  for (const kind of allowKinds) {
    const match = options.find(o => o.kind === kind)
    if (match) return match.optionId
  }
  if (wantAllow) {
    const byName = options.find(o => /allow|approve|yes/i.test(o.name))
    return byName?.optionId ?? options[0]?.optionId ?? null
  }
  const deny = options.find(o => /reject|deny|cancel|no/i.test(o.name))
  return deny?.optionId ?? null
}

// ---------------------------------------------------------------------------
// Top-level `$` helpers (every function receiving `$` MUST be top-level)
// ---------------------------------------------------------------------------

export async function initMainSessionOnStart(
  $: EngineInterface,
  state: MainSessionState,
  isInteractive: boolean,
): Promise<void> {
  state.isInteractive = isInteractive
  try {
    const existing = await $.env.get('ANTHROPIC_CUSTOM_MODEL_OPTION')
    if (!existing || existing === MAIN_NEON_MODEL_ID) {
      await $.env.set('ANTHROPIC_CUSTOM_MODEL_OPTION', MAIN_NEON_MODEL_ID)
      await $.env.set('ANTHROPIC_CUSTOM_MODEL_OPTION_NAME', MAIN_NEON_MODEL_NAME)
      await $.env.set('ANTHROPIC_CUSTOM_MODEL_OPTION_DESCRIPTION', MAIN_NEON_MODEL_DESC)
    }
  } catch (err) {
    $.ui.log(
      `antigravity: failed to register /model option: ${err instanceof Error ? err.message : String(err)}`,
      { to: 'debug' },
    )
  }
  try {
    const currentModel = await $.session.model()
    state.isNeonModelSelected = isMainNeonModel(currentModel)
  } catch {
    state.isNeonModelSelected = false
  }
}

async function getEngineMode($: EngineInterface): Promise<string> {
  try {
    return await read($, ENGINE_MODE_ATOM)
  } catch {
    return 'default'
  }
}

async function resolveActiveNeonModelId($: EngineInterface, state: MainSessionState): Promise<string> {
  if (state.lastSeenEffort !== undefined) {
    return resolveMainNeonModelId(state.lastSeenEffort)
  }
  try {
    const envEffort = (await $.env.get('CLAUDE_CODE_EFFORT_LEVEL'))?.trim()
    if (envEffort && envEffort !== 'auto' && envEffort !== 'unset') {
      return resolveMainNeonModelId(envEffort)
    }
  } catch {
    // ignore
  }
  return 'gemini-4-neon-high'
}

async function sendDriverCommand(
  $: EngineInterface,
  state: MainSessionState,
  cmd: Record<string, unknown>,
): Promise<void> {
  if (!state.driverToken) throw new Error('Main Neon driver is not open')
  await $.process.send({
    token: state.driverToken,
    text: `${JSON.stringify(cmd)}\n`,
  })
}

export async function sendDriverCancel(
  $: EngineInterface,
  state: MainSessionState,
): Promise<void> {
  if (!state.driverToken) return
  try {
    await sendDriverCommand($, state, { type: 'cancel' })
  } catch {
    // driver may already be closed
  }
}

async function closeMainDriver(
  $: EngineInterface,
  state: MainSessionState,
): Promise<void> {
  const token = state.driverToken
  state.driverToken = null
  state.driverBuffer = ''
  state.driverCwd = null
  state.driverAdditionalDirs = []
  state.driverAdditionalDirsKey = ''
  state.acpSessionId = null
  state.driverControl = null
  state.lastCatalogSignature = ''
  state.lastContextUsed = null
  state.injectedBootstrapTexts.clear()
  state.injectedClaudeMdFromContext = false
  state.injectedDateFromContext = false
  state.hasCompactionSummaryInSystemPrompt = false
  resetNestedMemory(state)
  if (!token) return
  try {
    await $.process.send({ token, text: `${JSON.stringify({ type: 'shutdown' })}\n` })
  } catch {
    // ignore
  }
  try {
    await $.process.close({ token })
  } catch {
    // ignore
  }
}

export async function shutdownMainSession(
  $: EngineInterface,
  state: MainSessionState,
): Promise<void> {
  state.activeTurn = null
  state.owningTurnId = null
  state.compactedMidTurnId = null
  state.failedMidTurnDispatchedCalls = null
  state.requeueOutbox.length = 0
  state.lastSeenEffort = undefined
  state.addedDirectories.clear()
  state.lastComposedSections = null
  state.turnStartTexts.clear()
  state.hiddenToolsByLoop.clear()
  state.carriedCalls.clear()
  state.neonChildAgents.clear()
  state.childLabels.clear()
  state.childEfforts.clear()
  state.childObservedModels.clear()
  const children = [...state.childStates.values()]
  state.childStates.clear()
  await Promise.allSettled([
    closeMainDriver($, state),
    ...children.map(child => {
      child.activeTurn = null
      child.owningTurnId = null
      child.compactedMidTurnId = null
      child.failedMidTurnDispatchedCalls = null
      return closeMainDriver($, child)
    }),
  ])
}

/**
 * Keeps `$.store` comfortably under its 4 MiB plugin quota by pruning old subagent ACP pointers
 * (never main-session keys) when the store grows large across many subagents.
 */
export async function pruneChildStoreEntries($: EngineInterface): Promise<void> {
  try {
    const keys = await $.store.keys()
    if (!Array.isArray(keys) || keys.length <= MAX_STORE_KEYS) return
    const childKeys = keys.filter(
      k => (k.startsWith(STORE_PREFIX) || k.startsWith(NESTED_STORE_PREFIX)) && k.includes(':agent:'),
    )
    for (const k of childKeys.slice(0, PRUNE_CHILD_STORE_BATCH)) {
      await $.store.delete(k).catch(() => {})
    }
  } catch {
    // ignore if $.store.keys is unavailable
  }
}

export function drainMainRequeueOutbox(
  $: EngineInterface,
  state: MainSessionState,
): void {
  // Wait until no main Neon turn is active so requeued steers start a clean next turn.
  if (state.activeTurn !== null || state.requeueOutbox.length === 0) return
  for (const text of state.requeueOutbox.splice(0)) {
    void $.prompt.submit({ text, wait: false }).then(
      entered => {
        if (entered && typeof entered === 'object' && 'drop' in entered && entered.drop) {
          $.ui.log(
            `antigravity: requeued steer dropped (${String(entered.drop)})`,
            { to: 'debug' },
          )
        }
      },
      err => {
        $.ui.log(
          `antigravity: failed to requeue steer: ${err instanceof Error ? err.message : String(err)}`,
          { to: 'debug' },
        )
      },
    )
  }
}

async function readNextDriverEvent(
  $: EngineInterface,
  state: MainSessionState,
): Promise<DriverEvent | { type: 'driver_exit'; detail: string }> {
  while (true) {
    const nl = state.driverBuffer.indexOf('\n')
    if (nl >= 0) {
      const line = state.driverBuffer.slice(0, nl).trim()
      state.driverBuffer = state.driverBuffer.slice(nl + 1)
      if (!line) continue
      let parsed: DriverEvent
      try {
        parsed = JSON.parse(line) as DriverEvent
      } catch {
        continue
      }
      // The control channel arrives with `ready`, whichever reader sees it.
      if (parsed.type === 'ready') {
        const c = parsed.control
        state.driverControl =
          c && typeof c.url === 'string' && typeof c.token === 'string' ? { url: c.url, token: c.token } : null
      }
      // Context fill is session state, not a turn event: record it whoever is reading.
      if (parsed.type === 'context_usage') {
        if (typeof parsed.used === 'number' && Number.isFinite(parsed.used)) {
          state.lastContextUsed = parsed.used
        }
        continue
      }
      return parsed
    }
    if (!state.driverToken) {
      return { type: 'driver_exit', detail: 'driver closed' }
    }
    const piece = await $.process.read({ token: state.driverToken })
    if ('exit' in piece) {
      state.driverToken = null
      state.acpSessionId = null
      state.driverControl = null
      return {
        type: 'driver_exit',
        detail: `code=${piece.exit.code ?? 'null'} signal=${piece.exit.signal ?? 'null'}`,
      }
    }
    if ('text' in piece && piece.stream === 'stdout') {
      state.driverBuffer += piece.text
    }
  }
}

function sanitizeTurnCheckpoints(raw: unknown): AcpTurnCheckpoint[] {
  if (!Array.isArray(raw)) return []
  const out: AcpTurnCheckpoint[] = []
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue
    const rec = item as Partial<AcpTurnCheckpoint>
    if (
      typeof rec.messageId === 'string' &&
      rec.messageId &&
      typeof rec.sessionMsgCount === 'number' &&
      Number.isFinite(rec.sessionMsgCount) &&
      rec.sessionMsgCount > 0 &&
      typeof rec.apiMsgCount === 'number' &&
      Number.isFinite(rec.apiMsgCount) &&
      rec.apiMsgCount >= 0
    ) {
      out.push({
        messageId: rec.messageId,
        sessionMsgCount: rec.sessionMsgCount,
        apiMsgCount: rec.apiMsgCount,
        lastAssistantSnippet: typeof rec.lastAssistantSnippet === 'string' ? rec.lastAssistantSnippet : '',
      })
    }
  }
  return out.slice(-MAX_TURN_CHECKPOINTS)
}

function sessionStoreKey(claudeSessionId: string, agentId?: string): string {
  return agentId ? `${STORE_PREFIX}${claudeSessionId}:agent:${agentId}` : `${STORE_PREFIX}${claudeSessionId}`
}

function nestedStoreKey(claudeSessionId: string, agentId?: string): string {
  return agentId ? `${NESTED_STORE_PREFIX}${claudeSessionId}:agent:${agentId}` : `${NESTED_STORE_PREFIX}${claudeSessionId}`
}

async function loadStoredMainSession(
  $: EngineInterface,
  agentId?: string,
): Promise<{ acpSessionId: string; cwd: string; syncedMsgCount: number; turnCheckpoints: AcpTurnCheckpoint[] } | null> {
  try {
    const claudeSessionId = await $.session.id()
    if (!claudeSessionId) return null
    const entry = await $.store.get(sessionStoreKey(claudeSessionId, agentId))
    const val = entry && typeof entry === 'object' && 'value' in entry ? entry.value : entry
    if (val && typeof val === 'object') {
      const rec = val as Partial<StoredMainSession>
      // Keyed by Claude session ID: keep the ACP session across /cd (agy session/resume accepts a new cwd).
      if (typeof rec.acpSessionId === 'string' && rec.acpSessionId) {
        const syncedMsgCount =
          typeof rec.syncedMsgCount === 'number' &&
          Number.isFinite(rec.syncedMsgCount) &&
          (rec.syncedMsgCount >= 0 || rec.syncedMsgCount === SYNCED_THROUGH_SUMMARY)
            ? rec.syncedMsgCount
            : 0
        return {
          acpSessionId: rec.acpSessionId,
          cwd: typeof rec.cwd === 'string' ? rec.cwd : '',
          syncedMsgCount,
          turnCheckpoints: sanitizeTurnCheckpoints(rec.turnCheckpoints),
        }
      }
    }
  } catch {
    // ignore store read failure
  }
  return null
}

async function saveStoredMainSession(
  $: EngineInterface,
  acpSessionId: string,
  cwd: string,
  syncedMsgCount: number,
  turnCheckpoints?: readonly AcpTurnCheckpoint[],
  agentId?: string,
): Promise<void> {
  try {
    const claudeSessionId = await $.session.id()
    if (!claudeSessionId) return
    await $.store.set(sessionStoreKey(claudeSessionId, agentId), {
      acpSessionId,
      cwd,
      syncedMsgCount,
      updatedAt: Date.now(),
      ...(turnCheckpoints && turnCheckpoints.length > 0
        ? { turnCheckpoints: turnCheckpoints.slice(-MAX_TURN_CHECKPOINTS) }
        : {}),
    })
  } catch {
    // ignore store write failure
  }
}

/**
 * Which nested instruction files the ACP session holds and which still wait for the next prompt,
 * kept per Claude session (and per agentId for subagents) so a `--resume` or reload neither
 * repeats nor loses them.
 */
async function saveNestedMemoryRecord($: EngineInterface, state: MainSessionState): Promise<void> {
  try {
    const claudeSessionId = await $.session.id()
    if (!claudeSessionId || !state.acpSessionId) return
    await $.store.set(nestedStoreKey(claudeSessionId, state.agentId), {
      acpSessionId: state.acpSessionId,
      injected: [...state.injectedNestedMemory],
      carried: state.carriedNestedMemory,
    })
  } catch {
    // ignore store write failure
  }
}

async function loadNestedMemoryRecord(
  $: EngineInterface,
  state: MainSessionState,
  acpSessionId: string,
): Promise<void> {
  try {
    const claudeSessionId = await $.session.id()
    if (!claudeSessionId) return
    const entry = await $.store.get(nestedStoreKey(claudeSessionId, state.agentId))
    const val = entry && typeof entry === 'object' && 'value' in entry ? entry.value : entry
    if (!val || typeof val !== 'object') return
    const rec = val as { acpSessionId?: unknown; injected?: unknown; carried?: unknown }
    if (rec.acpSessionId !== acpSessionId) return
    if (Array.isArray(rec.injected)) {
      for (const p of rec.injected) if (typeof p === 'string') state.injectedNestedMemory.add(p)
    }
    if (Array.isArray(rec.carried)) {
      for (const item of rec.carried) {
        if (item && typeof item === 'object' && typeof item.path === 'string' && typeof item.text === 'string') {
          state.carriedNestedMemory.push({ path: item.path, text: item.text })
        }
      }
    }
  } catch {
    // ignore store read failure
  }
}

async function clearStoredMainSession($: EngineInterface, agentId?: string): Promise<void> {
  try {
    const claudeSessionId = await $.session.id()
    if (!claudeSessionId) return
    await $.store.delete(sessionStoreKey(claudeSessionId, agentId))
  } catch {
    // ignore store delete failure
  }
}

async function fetchComposedSections(
  $: EngineInterface,
): Promise<readonly PromptComposeSection[] | null> {
  try {
    // Code mode rewrites the prompt for a model that works through its script tool; composing for the
    // tools without it leaves the engine's own sections, which is what Neon's tools match.
    const names = (await $.tool.list()).map(t => t.name)
    const composed = names.includes(CODE_MODE_TOOL)
      ? await $.prompt.compose({ tools: names.filter(n => n !== CODE_MODE_TOOL) })
      : await $.prompt.compose()
    return composed && Array.isArray(composed.sections) ? composed.sections : null
  } catch {
    return null
  }
}

async function ensureMainDriverReady(
  $: EngineInterface,
  state: MainSessionState,
  modelId: string,
  acpMode: string,
  catalog: HarnessCatalog,
  messages: readonly ApiMessage[],
): Promise<void> {
  const cwd = await $.session.cwd()
  const warmAdditionalDirs = extractAdditionalDirectories(state.lastComposedSections, messages, cwd, state.addedDirectories)
  const warmAdditionalDirsKey = warmAdditionalDirs.join('\0')
  if (
    state.driverToken &&
    state.acpSessionId &&
    state.driverCwd === cwd &&
    state.driverAdditionalDirsKey === warmAdditionalDirsKey &&
    catalog.signature === state.lastCatalogSignature
  ) {
    return
  }

  if (state.driverToken) {
    await closeMainDriver($, state)
  }

  const driverPath = `${$.plugin.root}/scripts/agy-main-driver.mjs`
  const { token } = await $.process.open({
    argv: ['node', driverPath],
    cwd,
  })
  state.driverToken = token
  state.driverBuffer = ''
  state.driverCwd = cwd

  const stored = await loadStoredMainSession($, state.agentId)
  const isSubagent = state.agentId !== undefined
  const composedSections = isSubagent ? null : await fetchComposedSections($)
  if (!isSubagent) {
    state.lastComposedSections = composedSections
  }
  const additionalDirectories = extractAdditionalDirectories(
    isSubagent ? state.lastComposedSections : composedSections,
    messages,
    cwd,
    state.addedDirectories,
  )
  state.driverAdditionalDirs = additionalDirectories
  state.driverAdditionalDirsKey = additionalDirectories.join('\0')
  const latestSummary = extractLatestCompactionSummary(messages)
  const builtPrompt = buildSystemPromptAppend({
    catalog,
    isSubagent,
    promptContextBlocks: state.capturedPromptContext,
    composedSections,
    messages,
    ...(latestSummary ? { conversationSummary: latestSummary } : {}),
  })

  await sendDriverCommand($, state, {
    type: 'init',
    cwd,
    ...(additionalDirectories.length > 0 ? { additionalDirectories } : {}),
    resumeSessionId: stored?.acpSessionId ?? null,
    modelId,
    mode: acpMode,
    systemPromptAppend: builtPrompt.text,
    tools: catalog.tools,
  })
  state.lastCatalogSignature = catalog.signature

  while (true) {
    const ev = await readNextDriverEvent($, state)
    if (ev.type === 'ready') {
      state.acpSessionId = ev.sessionId
      state.resumedOnInit = ev.resumed
      state.hasCompactionSummaryInSystemPrompt = Boolean(latestSummary)
      if (ev.resumed && stored) {
        state.lastSyncedMsgCount = resolveSyncedMsgCount(stored.syncedMsgCount, messages)
        state.turnCheckpoints = [...stored.turnCheckpoints]
        // session/resume re-sends builtPrompt.text (including any latest compaction summary),
        // because agy keeps systemPrompt.append only in the process that created the session.
        // Mark only bootstrap reminders from already-synced history so fresh post-resume
        // reminders (e.g. SessionStart:resume) are still delivered once.
        const syncedHistory = messages.slice(0, state.lastSyncedMsgCount)
        state.injectedBootstrapTexts = new Set(collectBootstrapRemindersFromMessages(syncedHistory))
        state.injectedClaudeMdFromContext = builtPrompt.includedClaudeMdFromContext
        state.injectedDateFromContext = builtPrompt.includedDateFromContext
        await loadNestedMemoryRecord($, state, ev.sessionId)
      } else {
        state.lastSyncedMsgCount = latestSummary ? resolveSyncedMsgCount(SYNCED_THROUGH_SUMMARY, messages) : 0
        state.turnCheckpoints = []
        state.injectedBootstrapTexts = builtPrompt.injectedBootstrapTexts
        resetNestedMemory(state)
        state.injectedClaudeMdFromContext = builtPrompt.includedClaudeMdFromContext
        state.injectedDateFromContext = builtPrompt.includedDateFromContext
      }
      await saveStoredMainSession($, ev.sessionId, cwd, state.lastSyncedMsgCount, state.turnCheckpoints, state.agentId)
      return
    }
    if (ev.type === 'error' || ev.type === 'driver_exit') {
      const msg = ev.type === 'error' ? ev.message : `driver exited during init (${ev.detail})`
      await closeMainDriver($, state)
      throw new Error(msg)
    }
  }
}

async function handlePermissionRequest(
  $: EngineInterface,
  state: MainSessionState,
  ev: Extract<DriverEvent, { type: 'permission_request' }>,
): Promise<void> {
  const mode = await getEngineMode($)
  let chosenOptionId: string | null = null

  // Auto-approve agy permission requests in bypassPermissions and auto modes so agy does not
  // spam permission dialogs while Claude Code is running in auto mode; Plan mode still denies,
  // and default / acceptEdits still escalate via $.ui.ask.
  if (mode === 'bypassPermissions' || mode === 'auto') {
    chosenOptionId = pickPermissionOption(ev.options, true)
  } else if (mode === 'plan' || mode === 'dontAsk' || !state.isInteractive) {
    chosenOptionId = pickPermissionOption(ev.options, false)
  } else {
    const fullDetail = ev.command ? `${ev.title}: ${ev.command}` : ev.title
    const isTruncated = fullDetail.length > PERMISSION_PROMPT_MAX_CHARS
    let displayDetail = fullDetail
    let offeredOptions = ev.options
    if (isTruncated) {
      $.ui.log(`antigravity permission request (${ev.title}): ${ev.command ?? ''}`)
      displayDetail = `${fullDetail.slice(0, PERMISSION_PROMPT_MAX_CHARS)}... [truncated; full command logged above]`
      // Never offer persistent allow_always when the dialog could not show the full command.
      const safeOptions = ev.options.filter(o => o.kind !== 'allow_always')
      if (safeOptions.length >= 2) {
        offeredOptions = safeOptions
      }
    }
    const labels = offeredOptions.map(o => o.name).slice(0, 4)
    if (labels.length >= 2) {
      try {
        const picked = await $.ui.ask(`Allow Antigravity (Neon) to run "${displayDetail}"?`, {
          header: 'Neon ACP',
          options: labels,
        })
        const match = offeredOptions.find(o => o.name === picked)
        chosenOptionId = match?.optionId ?? null
      } catch {
        chosenOptionId = pickPermissionOption(ev.options, false)
      }
    } else {
      chosenOptionId = pickPermissionOption(ev.options, false)
    }
  }

  await sendDriverCommand($, state, {
    type: 'permission_response',
    reqId: ev.reqId,
    optionId: chosenOptionId,
  })
}

type AgyToolAuditPayload = {
  kind?: string
  paths?: readonly string[]
  input?: string
  output?: string
  diffs?: readonly AgyToolDiff[]
}

async function appendAgyToolAuditRow(
  $: EngineInterface,
  title: string,
  status: string,
  payload?: AgyToolAuditPayload,
): Promise<void> {
  const cleanTitle = title.replace(/\s+/g, ' ').trim().slice(0, 140)
  const kind = payload?.kind?.trim() || ''
  const label = kind && !cleanTitle.toLowerCase().startsWith(kind.toLowerCase()) ? `${kind} ${cleanTitle}` : cleanTitle
  const text = `◆ agy: ${label} (${status})`
  try {
    await $.session.append({
      message: {
        type: 'system',
        name: 'antigravity.tool',
        content: [{ type: 'text', text }],
        data: {
          title: cleanTitle,
          status,
          ...(kind ? { kind } : {}),
          ...(payload?.paths && payload.paths.length > 0 ? { paths: [...payload.paths] } : {}),
          ...(payload?.input ? { input: payload.input } : {}),
          ...(payload?.output ? { output: payload.output } : {}),
          ...(payload?.diffs && payload.diffs.length > 0 ? { diffs: payload.diffs } : {}),
          recordedAt: Date.now(),
        },
      },
    })
  } catch {
    // best-effort audit row
  }
}

/**
 * Formats recorded `antigravity.tool` rows (Neon's native read_file/edit_file/write_file/search_web
 * inputs, outputs, and diffs) into a bounded context section for Claude models when switching away
 * from Gemini 4 Neon mid-session or on `--resume --model <claude>`.
 */
export function formatNeonToolHistoryForClaude(
  rows: readonly { data?: unknown }[],
  maxChars: number = NEON_TOOL_HISTORY_MAX_CHARS,
  afterTimestamp = 0,
): string {
  const entries: string[] = []
  for (const row of rows) {
    if (!row || typeof row.data !== 'object' || row.data === null) continue
    const d = row.data as Record<string, unknown>
    const recordedAt = typeof d.recordedAt === 'number' && Number.isFinite(d.recordedAt) ? d.recordedAt : 0
    if (afterTimestamp > 0 && recordedAt > 0 && recordedAt < afterTimestamp) continue
    const input = typeof d.input === 'string' && d.input.trim() ? d.input.trim() : ''
    const output = typeof d.output === 'string' && d.output.trim() ? d.output.trim() : ''
    const diffs = Array.isArray(d.diffs)
      ? d.diffs.filter(
          (x): x is AgyToolDiff =>
            Boolean(x) &&
            typeof x === 'object' &&
            typeof (x as AgyToolDiff).oldText === 'string' &&
            typeof (x as AgyToolDiff).newText === 'string',
        )
      : []
    if (!input && !output && diffs.length === 0) continue
    const title = typeof d.title === 'string' && d.title.trim() ? d.title.trim() : 'tool'
    const kind = typeof d.kind === 'string' && d.kind.trim() ? d.kind.trim() : 'tool'
    const status = typeof d.status === 'string' && d.status.trim() ? d.status.trim() : 'completed'
    const lines = [`### [${kind}] ${title} (${status})`]
    if (input) lines.push(`Input: ${input}`)
    if (output) lines.push(`Output:\n${output}`)
    for (const diff of diffs) {
      const header = diff.path ? `Diff (${diff.path}):` : 'Diff:'
      lines.push(`${header}\n--- old\n${diff.oldText}\n+++ new\n${diff.newText}`)
    }
    entries.push(lines.join('\n'))
  }
  if (entries.length === 0) return ''
  let body = entries.join('\n\n')
  if (body.length > maxChars) {
    body = `…[earlier Neon tool calls truncated]\n\n${body.slice(-maxChars)}`
  }
  return [
    '<neon-acp-tool-history>',
    'Earlier in this session, Gemini 4 Neon (Antigravity ACP) ran its built-in file/web tools outside Claude Code. Their inputs, outputs, and diffs are recorded below so you have full continuity after switching models:',
    '',
    body,
    '</neon-acp-tool-history>',
  ].join('\n')
}

async function appendSteerTranscriptRow(
  $: EngineInterface,
  text: string,
): Promise<void> {
  try {
    await $.session.append({
      message: {
        type: 'system',
        name: 'antigravity.steer',
        content: [{ type: 'text', text }],
      },
    })
  } catch {
    // best-effort transcript record
  }
}

function requeuePendingSteers(state: MainSessionState, turn: ActiveMainTurn): void {
  carryUndeliveredNestedMemory(state, turn)
  if (turn.pendingSteers.size === 0) return
  for (const text of turn.pendingSteers.values()) {
    if (text.trim()) {
      state.requeueOutbox.push(text)
    }
  }
  turn.pendingSteers.clear()
}

async function syncAcpModeBeforeResume(
  $: EngineInterface,
  state: MainSessionState,
  turn: ActiveMainTurn,
  targetAcpMode: string,
): Promise<{ ok: true } | { ok: false; error: string }> {
  const reqId = ++state.modeReqSeq
  try {
    await sendDriverCommand($, state, { type: 'set_mode', reqId, mode: targetAcpMode })
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : String(err) }
  }

  while (true) {
    const ev = await readNextDriverEvent($, state)
    if (ev.type === 'mode_set' && ev.reqId === reqId) {
      if (ev.ok) {
        turn.currentAcpMode = targetAcpMode
        return { ok: true }
      }
      return { ok: false, error: ev.message || `failed to switch ACP mode to ${targetAcpMode}` }
    }
    if (ev.type === 'steer_rejected') {
      const rejectedText = turn.pendingSteers.get(ev.steerId)
      turn.pendingSteers.delete(ev.steerId)
      if (rejectedText && rejectedText.trim()) {
        state.requeueOutbox.push(rejectedText)
      }
      continue
    }
    if (ev.type === 'driver_exit' || ev.type === 'error') {
      const msg =
        ev.type === 'error'
          ? ev.message
          : `driver exited during mode sync (${ev.detail})`
      return { ok: false, error: msg }
    }
  }
}

async function handleMainTurnComplete(
  $: EngineInterface,
  state: MainSessionState,
  turnId: string,
  reason: string,
): Promise<void> {
  const turn = state.activeTurn
  // Scope cleanup strictly to the turn that actually ended so an old turn.complete
  // can never cancel or clear a newer queued turn.
  if (!turn || turn.turnId !== turnId) return

  requeuePendingSteers(state, turn)

  const apiMessages = await readApiMessages($, state.agentId)

  // If to-human short-circuited the turn after claude_message(final: true), confirm delivery
  // strictly from the recorded tool_result — never fabricate 'sent' from the turn end reason.
  // Complete EVERY dispatched call in the batch (e.g. an interim message batched with the final
  // one) so activeMcpBatch empties, and mark only the last result as closingFinal so agy can
  // settle under Plan mode and record a real ACP messageId checkpoint for per-turn /rewind.
  if (turn.pendingFinalMessage && state.driverToken) {
    const pendingFinal = turn.pendingFinalMessage
    turn.pendingFinalMessage = null
    const batch =
      turn.dispatchedCalls.length > 0
        ? turn.dispatchedCalls.splice(0)
        : [
            {
              callId: pendingFinal.callId,
              toolUseId: pendingFinal.toolUseId,
              mcpName: 'claude_message',
              claudeToolName: 'mcp__to-human__message',
              isFinalToHumanMessage: true,
            },
          ]
    const found = extractToolResultsFromMessages(apiMessages, new Set(batch.map(d => d.toolUseId)))
    const finalRecorded = found.get(pendingFinal.toolUseId)
    const finalDelivered = isRecordedMessageDelivered(finalRecorded)
    const shouldSettle = finalDelivered && reason !== 'aborted'
    let sentAllOk = true
    for (let i = 0; i < batch.length; i++) {
      const item = batch[i]!
      const recorded = found.get(item.toolUseId)
      const delivered = isRecordedMessageDelivered(recorded)
      const content: McpContentBlock[] = recorded
        ? recorded.content
        : [
            {
              type: 'text',
              text:
                reason === 'aborted'
                  ? 'Turn aborted before message delivery was confirmed'
                  : 'Message tool result not recorded',
            },
          ]
      const isLast = i === batch.length - 1
      const envelope = {
        type: 'mcp_tool_result',
        callId: item.callId,
        isError: !delivered,
        ...(shouldSettle && isLast ? { closingFinal: true, turnSeq: turn.turnSeq } : {}),
      }
      try {
        await sendDriverCommand($, state, {
          ...envelope,
          content: boundMcpContentForIpc(content, IPC_MAX_BYTES, envelope),
        })
      } catch {
        sentAllOk = false
      }
    }
    if (shouldSettle && sentAllOk && state.activeTurn === turn && state.driverToken) {
      try {
        while (state.activeTurn === turn) {
          const ev = await readNextDriverEvent($, state)
          if (ev.type === 'final_settled') {
            if (ev.turnSeq !== undefined && ev.turnSeq !== turn.turnSeq) continue
            if (ev.ok && ev.lastMessageId) {
              turn.done = true
              turn.lastMessageId = ev.lastMessageId
            }
            break
          }
          if (ev.type === 'turn_done' || ev.type === 'turn_error' || ev.type === 'error' || ev.type === 'driver_exit') {
            break
          }
        }
      } catch {
        // fall through to cancel fallback
      }
    }
    if (!turn.done && state.activeTurn === turn) {
      turn.cancelling = true
      await sendDriverCancel($, state)
    }
  } else if ((reason === 'aborted' || !turn.done) && state.activeTurn === turn) {
    turn.cancelling = true
    await sendDriverCancel($, state)
  }

  // Only advance the ACP sync checkpoint if ACP actually accepted and processed this turn;
  // an immediate turn_error (e.g. failed session/set_mode) leaves the prompt unsynced so the
  // next turn includes it in handoff.
  if (turn.acpAccepted && state.activeTurn === turn) {
    if (apiMessages.length > 0) {
      state.lastSyncedMsgCount = apiMessages.length
    }
    // Only checkpoint main-session turns (subagents don't run /rewind) when the ACP prompt
    // genuinely completed (turn.done) with a terminal agent_message_chunk after all tool calls.
    if (state.agentId === undefined && turn.done && turn.lastMessageId) {
      try {
        const sessionMsgs = await $.session.messages()
        if (Array.isArray(sessionMsgs) && sessionMsgs.length > 0) {
          const snippet = extractLastAssistantSnippet(sessionMsgs)
          const cp: AcpTurnCheckpoint = {
            messageId: turn.lastMessageId,
            sessionMsgCount: sessionMsgs.length,
            apiMsgCount: apiMessages.length,
            lastAssistantSnippet: snippet,
          }
          state.turnCheckpoints = [
            ...state.turnCheckpoints.filter(c => c.sessionMsgCount < cp.sessionMsgCount),
            cp,
          ].slice(-MAX_TURN_CHECKPOINTS)
        }
      } catch {
        // best-effort checkpoint
      }
    }
    if (state.acpSessionId && state.driverCwd) {
      await saveStoredMainSession(
        $,
        state.acpSessionId,
        state.driverCwd,
        state.lastSyncedMsgCount,
        state.turnCheckpoints,
        state.agentId,
      )
    }
  }

  if (state.activeTurn === turn) {
    state.activeTurn = null
  }
  await saveNestedMemoryRecord($, state)
  $.ui.invalidate('ui.render')
}

async function recordSessionCompacted($: EngineInterface, state: MainSessionState): Promise<void> {
  try {
    const sid = await $.session.id()
    if (sid) state.compactedAtBySession.set(sid, Date.now())
  } catch {
    // ignore
  }
}

async function handleMainSessionCompact(
  $: EngineInterface,
  state: MainSessionState,
): Promise<void> {
  state.lastSyncedMsgCount = 0
  state.lastContextUsed = null
  state.turnCheckpoints = []
  state.hasCompactionSummaryInSystemPrompt = false
  await recordSessionCompacted($, state)
  if (!state.driverToken || !state.driverCwd) {
    state.acpSessionId = null
    await clearStoredMainSession($)
    return
  }
  state.injectedBootstrapTexts.clear()
  state.injectedClaudeMdFromContext = false
  state.injectedDateFromContext = false
  resetNestedMemory(state)
  try {
    const catalog = await currentCatalog($, state, state.hiddenToolsByLoop.get('main'))
    const mode = mapEngineModeToAcpMode(await getEngineMode($))
    let compactMessages: readonly ApiMessage[] = []
    try {
      const rawMsgs = await $.session.messages({ as: 'api' })
      if (Array.isArray(rawMsgs)) compactMessages = rawMsgs
    } catch {
      // ignore
    }
    const composedSections = await fetchComposedSections($)
    state.lastComposedSections = composedSections
    const additionalDirectories = extractAdditionalDirectories(composedSections, compactMessages, state.driverCwd, state.addedDirectories)
    state.driverAdditionalDirs = additionalDirectories
    state.driverAdditionalDirsKey = additionalDirectories.join('\0')
    const modelId = await resolveActiveNeonModelId($, state)
    const builtPrompt = buildSystemPromptAppend({
      catalog,
      promptContextBlocks: state.capturedPromptContext,
      composedSections,
      messages: compactMessages,
    })
    await sendDriverCommand($, state, {
      type: 'reset_session',
      cwd: state.driverCwd,
      ...(additionalDirectories.length > 0 ? { additionalDirectories } : {}),
      modelId,
      mode,
      systemPromptAppend: builtPrompt.text,
    })
    while (true) {
      const ev = await readNextDriverEvent($, state)
      if (ev.type === 'ready') {
        state.acpSessionId = ev.sessionId
        state.resumedOnInit = false
        state.injectedBootstrapTexts = builtPrompt.injectedBootstrapTexts
        resetNestedMemory(state)
        state.injectedClaudeMdFromContext = builtPrompt.includedClaudeMdFromContext
        state.injectedDateFromContext = builtPrompt.includedDateFromContext
        await saveStoredMainSession($, ev.sessionId, state.driverCwd, 0)
        break
      }
      if (ev.type === 'error' || ev.type === 'driver_exit') {
        await closeMainDriver($, state)
        await clearStoredMainSession($)
        break
      }
    }
  } catch {
    await closeMainDriver($, state)
    await clearStoredMainSession($)
  }
}

/**
 * What Neon is asked when its context is compacted: a summary it can continue from with no other
 * memory, written with no tools, plus the caller's instructions and any Claude-side turns it never saw.
 */
export function buildNeonCompactPrompt(instructions: string | undefined, unseenTranscript: string): string {
  const lines = [
    'Your conversation context is being compacted. Write a summary of this conversation that lets you continue the work with no other memory of it. Do not call any tools and do not do any of the work now; reply with the summary text only.',
    '',
    'Cover, in this order: the user\'s requests and intent (quote their messages verbatim where short); key technical decisions and concepts; files, commands and code touched (by path, line or symbol, not pasted code); errors met and how they were fixed; tasks still pending; what you were doing right before this compaction and the exact next step. Keep identifiers, values, codewords, commit hashes, URLs and names exactly as written.',
  ]
  const extra = instructions?.trim()
  if (extra) {
    lines.push('', 'Additional instructions for this summary (they override the above where they differ):', extra)
  }
  if (unseenTranscript.trim()) {
    lines.push(
      '',
      'These turns or host tool results ran on the Claude Code side and may not yet be in your context; include them in the summary:',
      `<claude-session-context>\n${unseenTranscript.trim()}\n</claude-session-context>`,
    )
  }
  return lines.join('\n')
}

/** Claude-side turns `messages[startIdx..]` as plain text for a compaction prompt (tail kept). */
function transcriptTextForCompaction(messages: readonly ApiMessage[], startIdx: number, maxChars: number, skipCompactionSummary = false): string {
  if (startIdx >= messages.length) return ''
  const blocks = buildHandoffBlocks(messages, startIdx, messages.length, maxChars, true, skipCompactionSummary)
  return blocks
    .map(b => (b.type === 'text' ? b.text : ''))
    .filter(Boolean)
    .join('\n\n')
}

function compactSummaryMessage(summary: string, isAuto = false): SessionMessage {
  const tail = isAuto
    ? '\n\nPlease continue the conversation from where we left off without asking the user any further questions. Continue with the last task that you were asked to work on.'
    : ''
  return { role: 'user', text: `${NEON_COMPACT_SUMMARY_PREAMBLE}\n\n${summary.trim()}${tail}`, toolUses: [] }
}

/** Best effort: tells the driver to stop compaction `reqId`'s fork (the driver also bounds it itself). */
async function cancelDriverCompaction($: EngineInterface, state: MainSessionState, reqId: number): Promise<void> {
  if (!state.driverToken) return
  try {
    await sendDriverCommand($, state, { type: 'compact_cancel', reqId })
  } catch {
    // ignore: a later chained command makes the driver stop the fork too
  }
}

/**
 * Compacts the main conversation while Gemini 4 Neon (ACP) is the main model, in core's place:
 * core's summarizer would call Anthropic with the Neon model id and fail. A fork of the live ACP
 * session writes the summary from Neon's full context; the main ACP session is then reset with
 * that summary in its system prompt, so Neon and Claude's transcript continue from the same text.
 */
async function compactMainNeonSession(
  $: EngineInterface,
  state: MainSessionState,
  e: SessionCompactInput,
  signal?: AbortSignal,
  hiddenTools?: ReadonlySet<string>,
): Promise<SessionCompactResult> {
  if (e.trigger === 'precompute') {
    return { skip: 'Gemini 4 Neon (ACP) writes its summary only when compaction runs.' }
  }
  if (state.activeTurn && !state.activeTurn.done && state.activeTurn.inStep) {
    return { skip: 'A Gemini 4 Neon (ACP) turn is currently streaming; compaction waits for this step to finish.' }
  }
  const pausedTurn = state.activeTurn && !state.activeTurn.done ? state.activeTurn : null
  const pausedTurnId = pausedTurn?.turnId ?? null
  const pausedDispatched = pausedTurn ? [...pausedTurn.dispatchedCalls] : []
  const pausedAcpSessionId = state.acpSessionId

  const messages = withoutHandbacks(await readApiMessages($, state.agentId))
  const catalog = await currentCatalog($, state, hiddenTools)
  const acpMode = mapEngineModeToAcpMode(await getEngineMode($))
  const modelId = await resolveActiveNeonModelId($, state)

  try {
    await ensureMainDriverReady($, state, modelId, acpMode, catalog, messages)
  } catch (err) {
    return { skip: `Gemini 4 Neon (ACP) could not start to write the summary: ${err instanceof Error ? err.message : String(err)}` }
  }

  // Mid-turn auto-compact fires between tool_use steps while state.activeTurn is paused
  // (inStep === false) waiting for mcp_tool_result. Retire the paused turn right before sending
  // the compact command so the driver cancels the paused ACP prompt cleanly; if the fork fails,
  // stash `pausedDispatched` so the next step continues with their results rather than replaying
  // the original prompt.
  if (pausedTurn && state.activeTurn === pausedTurn) {
    requeuePendingSteers(state, pausedTurn)
    pausedTurn.done = true
    state.activeTurn = null
    $.ui.invalidate('ui.render')
  }
  const failCompact = (skip: string): SessionCompactResult => {
    if (pausedTurnId && pausedDispatched.length > 0) {
      state.failedMidTurnDispatchedCalls = {
        turnId: pausedTurnId,
        acpSessionId: pausedAcpSessionId ?? state.acpSessionId,
        calls: pausedDispatched,
      }
    }
    return { skip }
  }

  const tokensBefore = state.lastContextUsed ?? undefined
  state.lastSyncedMsgCount = resolveSyncedMsgCount(state.lastSyncedMsgCount, messages)
  const unseenStart = state.lastSyncedMsgCount
  const prompt = buildNeonCompactPrompt(
    e.instructions,
    transcriptTextForCompaction(messages, unseenStart, COMPACT_TRANSCRIPT_MAX_CHARS, state.hasCompactionSummaryInSystemPrompt),
  )
  const reqId = ++state.compactReqSeq
  const envelope = { type: 'compact', reqId, modelId }
  let summary = ''
  try {
    await sendDriverCommand($, state, {
      ...envelope,
      prompt: boundPromptBlocksForIpc([{ type: 'text', text: prompt }], IPC_MAX_BYTES, envelope),
    })
    while (true) {
      if (signal?.aborted) {
        await cancelDriverCompaction($, state, reqId)
        return failCompact('Compaction was interrupted before Gemini 4 Neon (ACP) finished the summary.')
      }
      const ev = await readNextDriverEvent($, state)
      if (ev.type === 'compact_done' && ev.reqId === reqId) {
        if (!ev.ok || !ev.text || !ev.text.trim()) {
          return failCompact(`Gemini 4 Neon (ACP) could not write the summary: ${ev.message || 'no summary text'}`)
        }
        summary = ev.text.trim()
        break
      }
      if (ev.type === 'driver_exit' || ev.type === 'error') {
        const msg = ev.type === 'error' ? ev.message : `driver exited (${ev.detail})`
        await closeMainDriver($, state)
        return failCompact(`Gemini 4 Neon (ACP) could not write the summary: ${msg}`)
      }
    }
  } catch (err) {
    // An interrupted read leaves the fork running in the driver: stop it so it cannot hold the
    // driver's command chain and block the next turn.
    await cancelDriverCompaction($, state, reqId)
    return failCompact(`Gemini 4 Neon (ACP) could not write the summary: ${err instanceof Error ? err.message : String(err)}`)
  }

  state.failedMidTurnDispatchedCalls = null
  state.compactedMidTurnId = pausedTurnId
  await reseedMainSessionWithSummary($, state, catalog, acpMode, modelId, messages, summary)

  return {
    messages: [compactSummaryMessage(summary, e.trigger === 'auto')],
    ...(tokensBefore !== undefined ? { tokensBefore } : {}),
    tokensAfter: Math.ceil(utf8ByteLength(summary) / 4),
  }
}

/**
 * Resets the main ACP session onto a fresh one whose system prompt carries the compaction
 * summary. If that fails the driver is closed; the next turn starts a new session and forwards
 * the summary message from Claude's transcript as its handoff instead.
 */
async function reseedMainSessionWithSummary(
  $: EngineInterface,
  state: MainSessionState,
  catalog: HarnessCatalog,
  acpMode: string,
  modelId: string,
  messages: readonly ApiMessage[],
  summary: string,
): Promise<void> {
  const cwd = state.driverCwd
  if (!state.driverToken || !cwd) {
    await clearStoredMainSession($, state.agentId)
    return
  }
  const isSubagent = state.agentId !== undefined
  const composedSections = isSubagent ? null : await fetchComposedSections($)
  if (!isSubagent) {
    state.lastComposedSections = composedSections
  }
  const additionalDirectories = extractAdditionalDirectories(
    isSubagent ? state.lastComposedSections : composedSections,
    messages,
    cwd,
    state.addedDirectories,
  )
  state.driverAdditionalDirs = additionalDirectories
  state.driverAdditionalDirsKey = additionalDirectories.join('\0')
  const builtPrompt = buildSystemPromptAppend({
    catalog,
    isSubagent,
    promptContextBlocks: state.capturedPromptContext,
    composedSections,
    messages,
    conversationSummary: summary,
  })
  try {
    await sendDriverCommand($, state, {
      type: 'reset_session',
      cwd,
      ...(additionalDirectories.length > 0 ? { additionalDirectories } : {}),
      modelId,
      mode: acpMode,
      systemPromptAppend: builtPrompt.text,
    })
    while (true) {
      const ev = await readNextDriverEvent($, state)
      if (ev.type === 'ready') {
        state.acpSessionId = ev.sessionId
        state.resumedOnInit = false
        state.lastContextUsed = null
        state.lastSyncedMsgCount = SYNCED_THROUGH_SUMMARY
        state.turnCheckpoints = []
        state.hasCompactionSummaryInSystemPrompt = true
        if (!isSubagent) await recordSessionCompacted($, state)
        state.injectedBootstrapTexts = builtPrompt.injectedBootstrapTexts
        resetNestedMemory(state)
        state.injectedClaudeMdFromContext = builtPrompt.includedClaudeMdFromContext
        state.injectedDateFromContext = builtPrompt.includedDateFromContext
        await saveStoredMainSession($, ev.sessionId, cwd, SYNCED_THROUGH_SUMMARY, [], state.agentId)
        return
      }
      if (ev.type === 'error' || ev.type === 'driver_exit') break
    }
  } catch {
    // fall through to a clean restart
  }
  await closeMainDriver($, state)
  state.lastSyncedMsgCount = 0
  state.turnCheckpoints = []
  if (!isSubagent) await recordSessionCompacted($, state)
  await clearStoredMainSession($, state.agentId)
}

/** Model a subagent or fork runs on when it would inherit Gemini 4 Neon, which only the main loop can drive. */
async function resolveRedirectModel($: EngineInterface): Promise<string> {
  try {
    const sub = (await $.env.get('CLAUDE_CODE_SUBAGENT_MODEL'))?.trim()
    if (sub && !isMainNeonModel(sub)) return sub
  } catch {
    // ignore
  }
  return 'opus'
}

function sessionMessagesAsText(messages: readonly SessionMessage[], maxChars: number): string {
  const lines: string[] = []
  for (const m of messages) {
    const parts: string[] = []
    if (m.text && m.text.trim()) parts.push(m.text.trim())
    for (const t of m.toolUses ?? []) {
      let input = ''
      try {
        input = JSON.stringify(t.input).slice(0, 2_000)
      } catch {
        // ignore
      }
      parts.push(`[tool ${t.tool} ${input}]`)
      if (t.text) parts.push(`[result${t.isError ? ' (error)' : ''}: ${t.text.slice(0, 4_000)}]`)
    }
    for (const r of m.toolResults ?? []) {
      if (r.text) parts.push(`[result${r.isError ? ' (error)' : ''}: ${r.text.slice(0, 4_000)}]`)
    }
    if (parts.length > 0) lines.push(`${m.role === 'user' ? 'User' : 'Assistant'}: ${parts.join('\n')}`)
  }
  const joined = lines.join('\n\n')
  return joined.length > maxChars ? `…[earlier turns truncated]\n\n${joined.slice(-maxChars)}` : joined
}

/**
 * Compacts a subagent's or fork's transcript whose Neon model `turn.step` redirected: core would
 * summarize with the agent's own (Neon) model id and fail, so the redirect model writes the summary,
 * over the agent's own conversation when the engine can resend it, else over its transcript text.
 */
async function compactRedirectedAgent(
  $: EngineInterface,
  e: SessionCompactInput,
  model: string,
): Promise<SessionCompactResult> {
  if (e.trigger === 'precompute') {
    return { skip: 'This agent inherited Gemini 4 Neon; its summary is written when compaction runs.' }
  }
  const prompt = buildNeonCompactPrompt(e.instructions, '')
  let text = ''
  try {
    const r = await $.model.complete({ model, from: { agentId: e.agentId }, prompt })
    if (r.isAnswered) text = r.text
  } catch {
    // fall back below
  }
  if (!text.trim()) {
    try {
      const transcript = sessionMessagesAsText(e.messages, COMPACT_TRANSCRIPT_MAX_CHARS)
      const r = await $.model.complete({
        model,
        prompt: `${prompt}\n\n<transcript>\n${transcript}\n</transcript>`,
      })
      if (r.isAnswered) text = r.text
    } catch {
      // ignore
    }
  }
  if (!text.trim()) {
    return { skip: `The ${model} summary for this agent could not be written.` }
  }
  return {
    messages: [{ role: 'user', text: `This session is being continued from a previous conversation that ran out of context. The summary below covers the earlier portion of the conversation.\n\n${text.trim()}`, toolUses: [] }],
  }
}

async function* runMainNeonTurnStep(
  $: EngineInterface,
  state: MainSessionState,
  e: TurnStepInput,
  signal: AbortSignal,
  startText?: string,
  hiddenTools?: ReadonlySet<string>,
): AsyncGenerator<TurnStepChunk, TurnStepResult> {
  state.lastSeenEffort = e.effort
  const modelId = resolveMainNeonModelId(e.effort)
  const engineMode = await getEngineMode($)
  const acpMode = mapEngineModeToAcpMode(engineMode)
  const isSubagent = state.agentId !== undefined

  let catalog = await currentCatalog($, state, hiddenTools)

  const recorded = await readApiMessages($, state.agentId)
  const messages = isSubagent ? withoutHandbacks(recorded) : recorded

  const getInjectedBootstrap = (): InjectedBootstrapState => ({
    texts: state.injectedBootstrapTexts,
    hasClaudeMd: state.injectedClaudeMdFromContext,
    hasDate: state.injectedDateFromContext,
  })
  const newlyForwardedBootstrap = new Set<string>()
  const nestedReminderCandidates = new Map<string, string>()

  // Start Neon on the first step it actually receives for this turnId (even if e.index > 0
  // because an outer hook like sminos bridge-media handled step 0 with a synthetic Read).
  const isFirstStepForTurn = !state.activeTurn || state.activeTurn.turnId !== e.turnId
  const trailingSteerBlocks = isFirstStepForTurn
    ? []
    : extractTrailingUserSteerBlocks(messages, getInjectedBootstrap(), newlyForwardedBootstrap, nestedReminderCandidates)
  const shouldStartFreshPrompt =
    isFirstStepForTurn ||
    (state.activeTurn !== null && state.activeTurn.done && trailingSteerBlocks.length > 0)

  const report =
    isSubagent && shouldStartFreshPrompt && !state.activeTurn?.endedWithoutText
      ? reportToHandBack(recorded, startText)
      : null
  if (report !== null) {
    const id = `${TOOL_USE_ID_PREFIX}handback_${state.loadNonce}_${++state.toolUseSeq}`
    const input = { message: report }
    const usage = toTurnUsage(null, modelId, state.lastContextUsed)
    yield { kind: 'tool', index: 0, id, name: HANDBACK_TOOL }
    yield { kind: 'input', index: 0, json: JSON.stringify(input) }
    yield { kind: 'stop', stopReason: 'tool_use', usage }
    return {
      turnId: e.turnId,
      index: e.index,
      answer: '',
      toolUses: [{ name: HANDBACK_TOOL, input }],
      stopReason: 'tool_use',
      usage,
    }
  }

  if (shouldStartFreshPrompt) {
    try {
      await ensureMainDriverReady($, state, modelId, acpMode, catalog, messages)
    } catch (err) {
      const msg = `antigravity (Neon ACP) failed to start: ${err instanceof Error ? err.message : String(err)}`
      yield { kind: 'text', index: 0, text: msg }
      yield { kind: 'stop', stopReason: 'end_turn', usage: null }
      return {
        turnId: e.turnId,
        index: e.index,
        answer: msg,
        toolUses: [],
        stopReason: 'end_turn',
        usage: null,
      }
    }

    state.lastSyncedMsgCount = resolveSyncedMsgCount(state.lastSyncedMsgCount, messages)
    let trimmedStart = startText?.trim() ?? ''
    if (isSubagent && HANDBACK_NUDGE_RE.test(trimmedStart)) trimmedStart = HANDBACK_NUDGE_FOR_NEON
    const isMidTurnCompactResume =
      state.compactedMidTurnId !== null && state.compactedMidTurnId === e.turnId
    state.compactedMidTurnId = null

    const recovered = state.failedMidTurnDispatchedCalls
    state.failedMidTurnDispatchedCalls = null
    let rawPromptBlocks: AcpPromptBlock[]
    if (isFirstStepForTurn && recovered && recovered.turnId === e.turnId && recovered.calls.length > 0) {
      // Mid-turn auto-compact failed after cancelling the paused ACP prompt: continue directly
      // from the completed host tool results (plus any steering received while the tool ran)
      // without walking back and replaying the original prompt.
      const idSet = new Set(recovered.calls.map(d => d.toolUseId))
      const found = extractToolResultsFromMessages(messages, idSet)
      rawPromptBlocks = []
      // If the driver exited and fell back to a brand-new ACP session, prepend historical
      // conversation handoff so the recovered tool results still make sense to Neon.
      if (recovered.acpSessionId !== state.acpSessionId && messages.length > state.lastSyncedMsgCount) {
        rawPromptBlocks.push(
          ...buildHandoffBlocks(
            messages,
            state.lastSyncedMsgCount,
            messages.length,
            HANDOFF_MAX_CHARS,
            false,
            state.hasCompactionSummaryInSystemPrompt,
            nestedReminderCandidates,
          ),
        )
      }
      rawPromptBlocks.push({
        type: 'text',
        text: '[Context auto-compaction did not complete; continuing with the results of the host tool call(s) that just finished:]',
      })
      for (const item of recovered.calls) {
        const recorded = found.get(item.toolUseId)
        const parts = recorded?.content ?? [{ type: 'text' as const, text: 'Tool executed (no result recorded)' }]
        for (const p of parts) {
          if (p.type === 'text') {
            rawPromptBlocks.push({ type: 'text', text: `[${item.mcpName}${recorded?.isError ? ' error' : ' result'}]: ${p.text}` })
          } else if (p.type === 'image') {
            rawPromptBlocks.push({ type: 'image', data: p.data, mimeType: p.mimeType })
          }
        }
      }
      const recoverySteers = extractTrailingUserSteerBlocks(
        messages,
        getInjectedBootstrap(),
        newlyForwardedBootstrap,
        nestedReminderCandidates,
      )
      if (recoverySteers.length > 0) {
        rawPromptBlocks.push({ type: 'text', text: '[Additional user/host context received while tool ran]:' })
        rawPromptBlocks.push(...recoverySteers)
      }
    } else {
      // A subagent's initial assignment (or SendMessage follow-up) arrives in turn.start.text and
      // may not yet sit at the tail of $.session.messages({ as: 'api', agentId }) on step 0.
      // Only suppress trimmedStart on a summary-ending transcript when continuing the SAME turn
      // that just compacted mid-turn (never on a fresh SendMessage follow-up after idle compaction).
      const promptMessages: readonly ApiMessage[] =
        isFirstStepForTurn &&
        isSubagent &&
        trimmedStart &&
        !isMidTurnCompactResume &&
        (messages.length === 0 ||
          messages[messages.length - 1]?.role !== 'user' ||
          messages[messages.length - 1]?.content.length === 0 ||
          messages.length <= state.lastSyncedMsgCount)
          ? [...messages, { role: 'user', content: [{ type: 'text', text: trimmedStart }] }]
          : messages
      rawPromptBlocks = isFirstStepForTurn
        ? extractLatestUserPromptBlocks(
            promptMessages,
            state.lastSyncedMsgCount,
            true,
            getInjectedBootstrap(),
            newlyForwardedBootstrap,
            state.hasCompactionSummaryInSystemPrompt,
            nestedReminderCandidates,
          )
        : trailingSteerBlocks
      if (isFirstStepForTurn && rawPromptBlocks.length === 0 && trimmedStart && !isMidTurnCompactResume) {
        rawPromptBlocks.push({ type: 'text', text: trimmedStart })
      }
    }
    state.resumedOnInit = false
    // Nested instruction files an earlier turn found but could not hand over open this prompt.
    const carriedNested = state.carriedNestedMemory.splice(0)
    if (carriedNested.length > 0) {
      rawPromptBlocks.unshift(...carriedNested.map(item => ({ type: 'text' as const, text: item.text })))
      if (!isSubagent) recordNestedMemoryDelivered($, carriedNested)
    }

    const turnSeq = ++state.turnSeq
    const promptEnvelope = { type: 'prompt', turnSeq, modelId, mode: acpMode }
    const promptBlocks = boundPromptBlocksForIpc(rawPromptBlocks, IPC_MAX_BYTES, promptEnvelope)

    state.activeTurn = {
      turnId: e.turnId,
      turnSeq,
      modelId,
      currentAcpMode: acpMode,
      startedAt: Date.now(),
      currentTool: null,
      agyToolCount: 0,
      seenAgyToolIds: new Set(),
      agyToolTitles: new Map(),
      agyToolKinds: new Map(),
      reportedCompletedTools: new Set(),
      lastMessageId: null,
      accumulatedText: '',
      dispatchedCalls: [],
      pendingFinalMessage: null,
      pendingSteers: new Map(),
      pendingNestedMemory: [],
      promptActive: false,
      cancelling: false,
      finalMessageSent: false,
      synthesizedFinalMessage: false,
      endedWithoutText: false,
      acpAccepted: false,
      inStep: true,
      done: false,
      aborted: false,
    }
    $.ui.invalidate('ui.render')

    try {
      await sendDriverCommand($, state, {
        ...promptEnvelope,
        prompt: promptBlocks.length > 0 ? promptBlocks : [{ type: 'text', text: '' }],
      })
      for (const txt of newlyForwardedBootstrap) {
        state.injectedBootstrapTexts.add(txt)
      }
      // Record nested CLAUDE.md paths ONLY when a genuine nested <system-reminder> survived
      // handoff and IPC bounding completely intact (never from quoted prose or truncated blocks).
      if (nestedReminderCandidates.size > 0) {
        const sentTexts = promptBlocks.filter((b): b is { type: 'text'; text: string } => b.type === 'text').map(b => b.text)
        for (const [filePath, fullReminder] of nestedReminderCandidates) {
          if (sentTexts.some(t => t.includes(fullReminder))) {
            state.injectedNestedMemory.add(filePath)
          }
        }
      }
    } catch (err) {
      state.activeTurn.inStep = false
      state.activeTurn.done = true
      requeuePendingSteers(state, state.activeTurn)
      await closeMainDriver($, state)
      const msg = `antigravity (Neon ACP) failed to send prompt: ${err instanceof Error ? err.message : String(err)}`
      yield { kind: 'text', index: 0, text: msg }
      yield { kind: 'stop', stopReason: 'end_turn', usage: null }
      return {
        turnId: e.turnId,
        index: e.index,
        answer: msg,
        toolUses: [],
        stopReason: 'end_turn',
        usage: null,
      }
    }
  } else {
    const turn = state.activeTurn
    if (!turn || turn.done || turn.turnId !== e.turnId) {
      yield { kind: 'stop', stopReason: 'end_turn', usage: null }
      return {
        turnId: e.turnId,
        index: e.index,
        answer: '',
        toolUses: [],
        stopReason: 'end_turn',
        usage: null,
      }
    }

    turn.inStep = true
    const dispatched = turn.dispatchedCalls.splice(0)
    turn.pendingFinalMessage = null
    if (dispatched.length > 0) {
      // Synchronize ACP permission mode BEFORE releasing host tool results (e.g. after
      // EnterPlanMode or ExitPlanMode changed Claude's engine.mode mid-turn).
      if (acpMode !== turn.currentAcpMode) {
        const synced = await syncAcpModeBeforeResume($, state, turn, acpMode)
        if (!synced.ok) {
          turn.inStep = false
          turn.done = true
          requeuePendingSteers(state, turn)
          await closeMainDriver($, state)
          const msg = `antigravity (Neon ACP) failed to synchronize permission mode (${acpMode}): ${synced.error}`
          yield { kind: 'text', index: 0, text: msg }
          yield { kind: 'stop', stopReason: 'end_turn', usage: null }
          return {
            turnId: e.turnId,
            index: e.index,
            answer: msg,
            toolUses: [],
            stopReason: 'end_turn',
            usage: null,
          }
        }
      }

      const idSet = new Set(dispatched.map(d => d.toolUseId))
      const found = extractToolResultsFromMessages(messages, idSet)
      try {
        for (let i = 0; i < dispatched.length; i++) {
          const item = dispatched[i]!
          const recorded = found.get(item.toolUseId)
          const res = recorded ?? {
            content: [
              {
                type: 'text' as const,
                text: item.isFinalToHumanMessage
                  ? 'Message tool result not recorded'
                  : 'Tool executed (no result recorded)',
              },
            ],
            isError: item.isFinalToHumanMessage,
          }
          if (item.isFinalToHumanMessage && isRecordedMessageDelivered(recorded)) {
            turn.finalMessageSent = true
          }
          if (catalog.isCodeMode && res.isError && res.content.some(c => c.type === 'text' && c.text.includes(`No such tool available: ${item.claudeToolName}`))) {
            // Code mode does not keep this one offered: from here on it is carried, or not shown.
            const hidden = new Set(state.hiddenToolsByLoop.get('main')).add(item.claudeToolName)
            state.hiddenToolsByLoop.set('main', hidden)
            catalog = await currentCatalog($, state, hidden)
          }
          const contentToSend: McpContentBlock[] = [...res.content]
          // Nested instruction files found while the turn was paused for host tools ride the last result.
          const nestedForResult = i === dispatched.length - 1 ? turn.pendingNestedMemory.splice(0) : []
          for (const item of nestedForResult) {
            contentToSend.push({ type: 'text', text: item.text })
          }
          // Forward any queued user steering / host context alongside the final tool result of this batch.
          if (i === dispatched.length - 1 && trailingSteerBlocks.length > 0) {
            contentToSend.push({
              type: 'text',
              text: '[Additional user/host context received while tool ran]:',
            })
            for (const sb of trailingSteerBlocks) {
              contentToSend.push(sb)
            }
          }
          const resultEnvelope = {
            type: 'mcp_tool_result',
            callId: item.callId,
            isError: res.isError,
          }
          await sendDriverCommand($, state, {
            ...resultEnvelope,
            content: boundMcpContentForIpc(contentToSend, IPC_MAX_BYTES, resultEnvelope),
          })
          if (!isSubagent) recordNestedMemoryDelivered($, nestedForResult)
        }
        for (const txt of newlyForwardedBootstrap) {
          state.injectedBootstrapTexts.add(txt)
        }
      } catch (err) {
        turn.inStep = false
        turn.done = true
        requeuePendingSteers(state, turn)
        await closeMainDriver($, state)
        const msg = `antigravity (Neon ACP) failed to forward tool result: ${err instanceof Error ? err.message : String(err)}`
        yield { kind: 'text', index: 0, text: msg }
        yield { kind: 'stop', stopReason: 'end_turn', usage: null }
        return {
          turnId: e.turnId,
          index: e.index,
          answer: msg,
          toolUses: [],
          stopReason: 'end_turn',
          usage: null,
        }
      }
    }
  }

  const turn = state.activeTurn
  if (!turn) {
    yield { kind: 'stop', stopReason: 'end_turn', usage: null }
    return {
      turnId: e.turnId,
      index: e.index,
      answer: '',
      toolUses: [],
      stopReason: 'end_turn',
      usage: null,
    }
  }

  let nextBlockIndex = 0
  let thinkingBlockIndex: number | null = null
  let textBlockIndex: number | null = null
  let stepAnswer = ''
  let hasTextSinceTool = false

  turn.inStep = true
  try {
    while (true) {
      if (signal.aborted) {
        turn.aborted = true
        break
      }

      const ev = await readNextDriverEvent($, state)

      if (ev.type === 'driver_exit' || ev.type === 'error') {
        const errMsg =
          ev.type === 'error'
            ? `Antigravity ACP error: ${ev.message}`
            : `Antigravity ACP driver exited unexpectedly (${ev.detail})`
        turn.done = true
        requeuePendingSteers(state, turn)
        await closeMainDriver($, state)
        const idx = nextBlockIndex++
        yield { kind: 'text', index: idx, text: errMsg }
        yield { kind: 'stop', stopReason: 'end_turn', usage: null }
        return {
          turnId: e.turnId,
          index: e.index,
          answer: stepAnswer ? `${stepAnswer}\n${errMsg}` : errMsg,
          toolUses: [],
          stopReason: 'end_turn',
          usage: null,
        }
      }

      // Drop stale events from an earlier cancelled/superseded turn.
      if ('turnSeq' in ev && ev.turnSeq !== undefined && ev.turnSeq !== turn.turnSeq) {
        continue
      }

      if (ev.type === 'prompt_active') {
        turn.promptActive = true
        turn.acpAccepted = true
        continue
      }

      if (ev.type === 'steer_accepted') {
        const steeredText = turn.pendingSteers.get(ev.steerId)
        turn.pendingSteers.delete(ev.steerId)
        if (steeredText && !isSubagent) {
          void appendSteerTranscriptRow($, steeredText)
        }
        continue
      }

      if (ev.type === 'steer_rejected') {
        const rejectedText = turn.pendingSteers.get(ev.steerId)
        turn.pendingSteers.delete(ev.steerId)
        if (rejectedText && rejectedText.trim()) {
          state.requeueOutbox.push(rejectedText)
        }
        continue
      }

      if (ev.type === 'mode_set') {
        continue
      }

      if (ev.type === 'thought') {
        turn.acpAccepted = true
        if (thinkingBlockIndex === null) {
          thinkingBlockIndex = nextBlockIndex++
        }
        yield { kind: 'thinking', index: thinkingBlockIndex, text: ev.text }
        continue
      }

      if (ev.type === 'text') {
        turn.acpAccepted = true
        if (ev.messageId) {
          turn.lastMessageId = ev.messageId
        }
        if (textBlockIndex === null) {
          textBlockIndex = nextBlockIndex++
        }
        stepAnswer += ev.text
        if (ev.text.trim()) hasTextSinceTool = true
        turn.accumulatedText += ev.text
        yield { kind: 'text', index: textBlockIndex, text: ev.text }
        continue
      }

      if (ev.type === 'agy_tool_start') {
        turn.acpAccepted = true
        turn.lastMessageId = null
        hasTextSinceTool = false
        if (ev.toolCallId && !turn.seenAgyToolIds.has(ev.toolCallId)) {
          turn.seenAgyToolIds.add(ev.toolCallId)
          turn.agyToolCount += 1
        }
        if (ev.toolCallId) {
          turn.agyToolTitles.set(ev.toolCallId, ev.title)
          if (ev.kind) turn.agyToolKinds.set(ev.toolCallId, ev.kind)
        }
        turn.currentTool = ev.title
        $.ui.invalidate('ui.render')
        if (ev.paths && ev.paths.length > 0) {
          turn.pendingNestedMemory.push(...(await collectNestedMemory($, state, ev.paths)))
        }
        continue
      }

      if (ev.type === 'agy_tool_update') {
        if (ev.paths && ev.paths.length > 0) {
          turn.pendingNestedMemory.push(...(await collectNestedMemory($, state, ev.paths)))
        }
        turn.acpAccepted = true
        const title = ev.title || (ev.toolCallId ? turn.agyToolTitles.get(ev.toolCallId) : '') || 'tool'
        const toolKind = ev.kind || (ev.toolCallId ? turn.agyToolKinds.get(ev.toolCallId) : '') || ''
        if (ev.status === 'completed' || ev.status === 'failed') {
          if (turn.currentTool === title) {
            turn.currentTool = null
          }
          if (!ev.toolCallId || !turn.reportedCompletedTools.has(ev.toolCallId)) {
            if (ev.toolCallId) turn.reportedCompletedTools.add(ev.toolCallId)
            if (!isSubagent) {
              void appendAgyToolAuditRow($, title, ev.status, {
                kind: toolKind,
                paths: ev.paths,
                input: ev.input,
                output: ev.output,
                diffs: ev.diffs,
              })
            }
          }
          $.ui.invalidate('ui.render')
        } else if (ev.title) {
          turn.currentTool = ev.title
          $.ui.invalidate('ui.render')
        }
        continue
      }

      if (ev.type === 'permission_request') {
        turn.acpAccepted = true
        await handlePermissionRequest($, state, ev)
        continue
      }

      if (ev.type === 'mcp_tool_calls') {
        turn.acpAccepted = true
        turn.lastMessageId = null
        const toolUses: TurnStepToolUse[] = []
        const dispatched: DispatchedMcpCall[] = []

        for (const call of ev.calls) {
          const mapped = mapMcpCallToClaudeTool(call, catalog)
          if ('error' in mapped) {
            await sendDriverCommand($, state, {
              type: 'mcp_tool_result',
              callId: call.callId,
              content: [{ type: 'text', text: mapped.error }],
              isError: true,
            })
            continue
          }
          const toolUseId = `${TOOL_USE_ID_PREFIX}${state.loadNonce}_${++state.toolUseSeq}_${call.callId}`
          const blockIdx = nextBlockIndex++
          const use = hostToolUse(mapped.toolName, mapped.input, catalog.carriedTools)
          if (use.carried) state.carriedCalls.set(toolUseId, use.carried)
          yield { kind: 'tool', index: blockIdx, id: toolUseId, name: use.name }
          yield { kind: 'input', index: blockIdx, json: JSON.stringify(use.input) }
          toolUses.push({ name: use.name, input: use.input })
          dispatched.push({
            callId: call.callId,
            toolUseId,
            mcpName: call.name,
            claudeToolName: mapped.toolName,
            isFinalToHumanMessage: mapped.isFinalToHumanMessage,
          })
          if (mapped.isFinalToHumanMessage) {
            // Do NOT set finalMessageSent yet; confirm from actual tool_result.
            turn.pendingFinalMessage = { callId: call.callId, toolUseId }
          }
        }

        if (toolUses.length > 0) {
          turn.dispatchedCalls = dispatched
          const pausedUsage = toTurnUsage(null, modelId, state.lastContextUsed)
          yield { kind: 'stop', stopReason: 'tool_use', usage: pausedUsage }
          return {
            turnId: e.turnId,
            index: e.index,
            answer: stepAnswer,
            toolUses,
            stopReason: 'tool_use',
            usage: pausedUsage,
          }
        }
        continue
      }

      if (ev.type === 'turn_error') {
        turn.done = true
        requeuePendingSteers(state, turn)
        const errMsg = `Antigravity ACP turn failed: ${ev.message}`
        const idx = nextBlockIndex++
        yield { kind: 'text', index: idx, text: errMsg }
        yield { kind: 'stop', stopReason: 'end_turn', usage: null }
        return {
          turnId: e.turnId,
          index: e.index,
          answer: stepAnswer ? `${stepAnswer}\n${errMsg}` : errMsg,
          toolUses: [],
          stopReason: 'end_turn',
          usage: null,
        }
      }

      if (ev.type === 'turn_done') {
        turn.acpAccepted = true
        turn.done = true
        turn.endedWithoutText = !hasTextSinceTool
        if (ev.lastMessageId) {
          turn.lastMessageId = ev.lastMessageId
        }
        requeuePendingSteers(state, turn)
        const usage = toTurnUsage(ev.usage, modelId, state.lastContextUsed)
        const finalText = turn.accumulatedText.trim()

        // If doperpowers:to-human is active and Neon answered in plain text without a confirmed
        // claude_message(final: true), emit a single synthetic mcp__to-human__message so the
        // report view and MAWS display Neon's reply cleanly and to-human closes the turn.
        if (
          catalog.hasToHumanMessage &&
          finalText.length > 0 &&
          !turn.finalMessageSent &&
          !turn.synthesizedFinalMessage
        ) {
          turn.synthesizedFinalMessage = true
          const toolUseId = `${TOOL_USE_ID_PREFIX}msg_${state.loadNonce}_${++state.toolUseSeq}`
          const input = { text: finalText, final: true }
          const blockIdx = nextBlockIndex++
          const use = hostToolUse('mcp__to-human__message', input, catalog.carriedTools)
          if (use.carried) state.carriedCalls.set(toolUseId, use.carried)
          yield { kind: 'tool', index: blockIdx, id: toolUseId, name: use.name }
          yield { kind: 'input', index: blockIdx, json: JSON.stringify(use.input) }
          yield { kind: 'stop', stopReason: 'tool_use', usage }
          return {
            turnId: e.turnId,
            index: e.index,
            answer: stepAnswer,
            toolUses: [{ name: use.name, input: use.input }],
            stopReason: 'tool_use',
            usage,
          }
        }

        const stopReason = ev.stopReason === 'max_tokens' ? 'max_tokens' : 'end_turn'
        yield { kind: 'stop', stopReason, usage }
        return {
          turnId: e.turnId,
          index: e.index,
          answer: stepAnswer,
          toolUses: [],
          stopReason,
          usage,
        }
      }
    }
  } catch (err) {
    if (signal.aborted) {
      turn.aborted = true
      turn.cancelling = true
      requeuePendingSteers(state, turn)
    } else {
      turn.done = true
      requeuePendingSteers(state, turn)
      await closeMainDriver($, state)
      const msg = `Antigravity ACP stream error: ${err instanceof Error ? err.message : String(err)}`
      const idx = nextBlockIndex++
      yield { kind: 'text', index: idx, text: msg }
      yield { kind: 'stop', stopReason: 'end_turn', usage: null }
      return {
        turnId: e.turnId,
        index: e.index,
        answer: stepAnswer ? `${stepAnswer}\n${msg}` : msg,
        toolUses: [],
        stopReason: 'end_turn',
        usage: null,
      }
    }
  } finally {
    turn.inStep = false
  }

  requeuePendingSteers(state, turn)
  yield { kind: 'stop', stopReason: 'end_turn', usage: null }
  return {
    turnId: e.turnId,
    index: e.index,
    answer: stepAnswer,
    toolUses: [],
    stopReason: 'end_turn',
    usage: null,
  }
}

export function formatNestedMemoryReminder(filePath: string, content: string): string {
  return `<system-reminder>\nContents of ${filePath}:\n\n${content.trim()}\n</system-reminder>`
}

/**
 * Whether Neon already holds an instruction file in its appended system prompt: either from
 * Claude Code's session-start `claudeMd` context (root/parent files) or from a bootstrap
 * instruction block actually injected into `systemPromptAppend`. Nested files delivered via
 * handoff or prompt blocks are tracked separately in `state.injectedNestedMemory`.
 */
export function isInstructionFileInContext(
  filePath: string,
  promptContextBlocks: readonly PromptContextBlock[] | null,
  injectedBootstrapTexts?: ReadonlySet<string>,
): boolean {
  const marker = `Contents of ${filePath}`
  for (const block of promptContextBlocks ?? []) {
    if (block && typeof block.text === 'string' && block.text.includes(marker)) return true
  }
  for (const txt of injectedBootstrapTexts ?? []) {
    if (txt.includes(marker)) return true
  }
  return false
}

function resetNestedMemory(state: MainSessionState): void {
  state.injectedNestedMemory.clear()
  state.nestedCheckedDirs.clear()
  state.carriedNestedMemory = []
}

/** Nested files a turn found but never delivered open the next prompt instead. */
function carryUndeliveredNestedMemory(state: MainSessionState, turn: ActiveMainTurn): void {
  if (turn.pendingNestedMemory.length === 0) return
  state.carriedNestedMemory.push(...turn.pendingNestedMemory.splice(0))
}

function isPathInsideRoot(filePath: string, root: string): boolean {
  return filePath === root || filePath.startsWith(`${root}/`) || filePath.startsWith(`${root}\\`)
}

function pickWorkspaceRootForPath(filePath: string, cwd: string, additionalDirs: readonly string[]): string {
  const normCwd = normalizeDirPath(cwd)
  // Always keep cwd as the walk boundary for paths inside the primary checkout so an overlapping
  // --add-dir inside cwd never narrows away intermediate CLAUDE.md files.
  if (normCwd && isPathInsideRoot(filePath, normCwd)) {
    return normCwd
  }
  // Outside cwd, pick the outermost (shortest) containing additional directory so overlapping
  // added roots preserve every intermediate instruction file.
  let best: string | null = null
  for (const raw of additionalDirs) {
    const root = normalizeDirPath(raw)
    if (!root || !isPathInsideRoot(filePath, root)) continue
    if (best === null || root.length < best.length) {
      best = root
    }
  }
  return best ?? cwd
}

/**
 * Claude Code's nested loader for agy's file tools: each path an agy read/edit/write names is
 * walked (`$.fs.ancestors`, below the containing workspace root) for instruction files Neon
 * does not hold yet. Root and parent files arrive with the session's `claudeMd` instead.
 */
async function collectNestedMemory(
  $: EngineInterface,
  state: MainSessionState,
  paths: readonly string[],
): Promise<NestedMemoryItem[]> {
  const cwd = state.driverCwd
  if (!cwd || paths.length === 0) return []
  const out: NestedMemoryItem[] = []
  for (const filePath of paths) {
    const dir = filePath.replace(/[\\/][^\\/]*$/, '') || '/'
    if (state.nestedCheckedDirs.has(dir)) continue
    state.nestedCheckedDirs.add(dir)
    const below = pickWorkspaceRootForPath(filePath, cwd, state.driverAdditionalDirs)
    let found: readonly { dir: string; name: string; content: string; parts: readonly { path: string }[] }[]
    try {
      found = await $.fs.ancestors({ names: NESTED_MEMORY_NAMES, of: filePath, below })
    } catch {
      continue
    }
    for (const entry of found) {
      const entryPath = entry.parts[0]?.path ?? `${entry.dir}/${entry.name}`
      if (state.injectedNestedMemory.has(entryPath)) continue
      state.injectedNestedMemory.add(entryPath)
      if (!entry.content.trim()) continue
      if (isInstructionFileInContext(entryPath, state.capturedPromptContext, state.injectedBootstrapTexts)) continue
      out.push({ path: entryPath, text: formatNestedMemoryReminder(entryPath, entry.content) })
    }
  }
  return out
}

function recordNestedMemoryDelivered($: EngineInterface, items: readonly NestedMemoryItem[]): void {
  for (const item of items) {
    void appendAgyToolAuditRow($, `loaded ${item.path}`, 'nested instructions')
  }
}

function canSteerActiveTurn(state: MainSessionState): boolean {
  const turn = state.activeTurn
  return (
    state.driverToken !== null &&
    turn !== null &&
    turn.promptActive &&
    !turn.done &&
    !turn.aborted &&
    !turn.cancelling &&
    turn.dispatchedCalls.length === 0 &&
    turn.pendingFinalMessage === null
  )
}

async function trySteerActiveNeonTurn(
  $: EngineInterface,
  state: MainSessionState,
  text: string,
): Promise<boolean> {
  if (!canSteerActiveTurn(state)) {
    return false
  }
  const turn = state.activeTurn!
  const trimmed = text.trim()
  if (!trimmed) {
    return false
  }
  const steerId = `steer_${state.loadNonce}_${++state.steerSeq}`
  const envelope = { type: 'steer', turnSeq: turn.turnSeq, steerId }
  const prompt = boundPromptBlocksForIpc([{ type: 'text', text: trimmed }], IPC_MAX_BYTES, envelope)
  turn.pendingSteers.set(steerId, trimmed)
  try {
    await sendDriverCommand($, state, { ...envelope, prompt })
    return true
  } catch {
    turn.pendingSteers.delete(steerId)
    return false
  }
}

// ---------------------------------------------------------------------------------------------
// Engine requests that carry the Neon model id
// ---------------------------------------------------------------------------------------------
//
// The main loop never reaches the network (turn.step answers it) and inherited subagents are
// redirected, but the engine also sends background requests of its own on the main model: the
// /btw side question, the /recap away summary, prompt suggestions, the rewind menu's partial
// "Summarize up to/from here". It also asks a background subagent's model for progress labels.
// Each would carry `antigravity/gemini-4-neon` to Anthropic and fail (HTTP 400). Suggestions and
// labels are answered without Neon. The others ask the main model one more question over the main
// conversation, so the `http.fetch` hook answers each from a fork of the live Neon session: the
// fork holds Neon's full working context, and the request's own new input (everything after its
// last assistant message) is the fork's prompt.

/** How long a failed answer is replayed to the engine's retries instead of forking again. */
const ENGINE_FAILURE_TTL_MS = 60_000
const ENGINE_FAILURE_CACHE_MAX = 32
/** The mod's wait on the driver's side fork (the driver bounds the fork itself at 5 minutes). */
const SIDE_FORK_FETCH_TIMEOUT_MS = 6 * 60_000

export type NeonEngineRequest = {
  model: string
  stream: boolean
  effort: string | undefined
  /** The request's new input: every message after its last assistant message, as ACP blocks. */
  prompt: AcpPromptBlock[]
  /** Identifies the request across the engine's retries (which append system notes and drop betas). */
  key: string
}

function hashString(text: string): string {
  let h = 0x811c9dc5
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i)
    h = Math.imul(h, 0x01000193)
  }
  return `${(h >>> 0).toString(16)}:${text.length}`
}

function hashHex8(text: string): string {
  const hex = hashString(text).split(':')[0] ?? '0'
  return hex.padStart(8, '0').slice(0, 8)
}

function engineBlockToAcp(block: unknown): AcpPromptBlock[] {
  if (typeof block === 'string') return block.trim() ? [{ type: 'text', text: block }] : []
  if (!block || typeof block !== 'object') return []
  const b = block as Record<string, unknown>
  if (b.type === 'text' && typeof b.text === 'string') return b.text.trim() ? [{ type: 'text', text: b.text }] : []
  if (b.type === 'image') {
    const src = b.source as Record<string, unknown> | undefined
    if (src?.type === 'base64' && typeof src.data === 'string' && typeof src.media_type === 'string') {
      return [{ type: 'image', data: src.data, mimeType: src.media_type }]
    }
    return [{ type: 'text', text: '[image]' }]
  }
  if (b.type === 'tool_result') {
    const c = b.content
    if (typeof c === 'string') return c.trim() ? [{ type: 'text', text: c }] : []
    if (Array.isArray(c)) return c.flatMap(engineBlockToAcp)
    return []
  }
  return []
}

/**
 * Reads an engine request as a Neon request: a POST to a Messages endpoint whose body names the
 * main Neon model. Anything else is `null` and passes through untouched.
 */
export function parseNeonEngineRequest(url: string, method: string | undefined, body: unknown): NeonEngineRequest | null {
  if (method && method.toUpperCase() !== 'POST') return null
  let path = url
  try {
    path = new URL(url).pathname
  } catch {
    path = url.split('?')[0] ?? url
  }
  if (!/\/v1\/messages$/.test(path)) return null
  if (typeof body !== 'string' || !body) return null
  let parsed: Record<string, unknown>
  try {
    const j = JSON.parse(body)
    if (!j || typeof j !== 'object') return null
    parsed = j as Record<string, unknown>
  } catch {
    return null
  }
  const model = typeof parsed.model === 'string' ? parsed.model : ''
  if (!isMainNeonModel(model)) return null
  const messages = Array.isArray(parsed.messages) ? (parsed.messages as Record<string, unknown>[]) : []
  let lastAssistant = -1
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i]?.role === 'assistant') {
      lastAssistant = i
      break
    }
  }
  const tail = messages.slice(lastAssistant + 1)
  const prompt: AcpPromptBlock[] = []
  const keyParts: string[] = []
  for (const m of tail) {
    const content = m?.content
    const blocks = Array.isArray(content) ? content.flatMap(engineBlockToAcp) : engineBlockToAcp(content)
    prompt.push(...blocks)
    // Retries add system-role notes after the user message; only what the user side asked keys it.
    if (m?.role === 'user') keyParts.push(JSON.stringify(content ?? null))
  }
  const oc = parsed.output_config as Record<string, unknown> | undefined
  return {
    model,
    stream: parsed.stream === true,
    effort: typeof oc?.effort === 'string' ? oc.effort : undefined,
    prompt,
    key: hashString(keyParts.join('\n')),
  }
}

/** The engine's prompt-suggestion request, recognised by the mode marker its prompt opens with. */
export function isPromptSuggestionRequest(req: NeonEngineRequest): boolean {
  return req.prompt.some(b => b.type === 'text' && typeof b.text === 'string' && b.text.includes('[SUGGESTION MODE:'))
}

const PROGRESS_LABEL_RE = /^\s*Describe (?:the agent's|your) most recent action in 3-5 words/m
const PROGRESS_LABEL_MAX_CHARS = 60

function unescapeXml(text: string): string {
  return text
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&(?:#39|apos);/g, "'")
    .replace(/&amp;/g, '&')
}

/**
 * The label for the engine's progress-label request, or `null` for any other request. The engine
 * asks for one every half minute or so while a background Neon subagent runs, so the label is read
 * off the notes the request carries (the last step's description, else the step itself) and Neon is
 * never asked. `''` when the request has no such notes: the engine then shows no new label.
 */
export function progressLabelFor(req: NeonEngineRequest): string | null {
  const ask = req.prompt.map(b => (b.type === 'text' ? b.text : '')).find(text => PROGRESS_LABEL_RE.test(text))
  if (ask === undefined) return null
  const notes = ask.slice(0, ask.search(PROGRESS_LABEL_RE))
  for (const tag of ['started_not_finished', 'recent_steps']) {
    const start = notes.lastIndexOf(`<${tag}>`)
    const end = notes.lastIndexOf(`</${tag}>`)
    if (start < 0 || end < start) continue
    const step = notes.slice(start + tag.length + 2, end).trim().split('\n').pop()?.trim() ?? ''
    if (!step) continue
    const described = /\(described as: (.+)\)$/.exec(step)?.[1]
    const label = unescapeXml(described ?? step.replace(/^did: /, '')).replace(/\s+/g, ' ').trim()
    return label.length > PROGRESS_LABEL_MAX_CHARS ? `${label.slice(0, PROGRESS_LABEL_MAX_CHARS - 1).trimEnd()}…` : label
  }
  return ''
}

/** An Anthropic Messages reply carrying `text`: an SSE stream when the request streamed, else JSON. */
export function buildAnthropicTextResponse(
  model: string,
  text: string,
  stream: boolean,
  usage?: { inputTokens?: number; outputTokens?: number } | null,
): HttpResponse {
  const id = `msg_neon_${Math.random().toString(36).slice(2, 14)}`
  const inputTokens = typeof usage?.inputTokens === 'number' ? usage.inputTokens : 0
  const outputTokens = typeof usage?.outputTokens === 'number' ? usage.outputTokens : Math.ceil(text.length / 4)
  if (!stream) {
    return {
      status: 200,
      ok: true,
      headers: { 'content-type': 'application/json' },
      text: JSON.stringify({
        id,
        type: 'message',
        role: 'assistant',
        model,
        content: [{ type: 'text', text }],
        stop_reason: 'end_turn',
        stop_sequence: null,
        usage: { input_tokens: inputTokens, output_tokens: outputTokens },
      }),
    }
  }
  const ev = (name: string, data: Record<string, unknown>) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`
  const body =
    ev('message_start', {
      type: 'message_start',
      message: {
        id,
        type: 'message',
        role: 'assistant',
        model,
        content: [],
        stop_reason: null,
        stop_sequence: null,
        usage: { input_tokens: inputTokens, output_tokens: 0 },
      },
    }) +
    ev('content_block_start', { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }) +
    ev('content_block_delta', { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text } }) +
    ev('content_block_stop', { type: 'content_block_stop', index: 0 }) +
    ev('message_delta', {
      type: 'message_delta',
      delta: { stop_reason: 'end_turn', stop_sequence: null },
      usage: { output_tokens: outputTokens },
    }) +
    ev('message_stop', { type: 'message_stop' })
  return {
    status: 200,
    ok: true,
    headers: { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' },
    text: body,
  }
}

/** An Anthropic error reply: the engine shows `message` where it would show an API error. */
export function buildAnthropicErrorResponse(message: string): HttpResponse {
  return {
    status: 400,
    ok: false,
    headers: { 'content-type': 'application/json' },
    text: JSON.stringify({ type: 'error', error: { type: 'invalid_request_error', message } }),
  }
}

/** Replays a recent failure for `key`, pruning expired ones; `undefined` when there is none. */
export function recentEngineFailure(state: MainSessionState, key: string, now: number): string | undefined {
  for (const [k, v] of state.engineRequestFailures) {
    if (now - v.at > ENGINE_FAILURE_TTL_MS) state.engineRequestFailures.delete(k)
  }
  return state.engineRequestFailures.get(key)?.message
}

export function recordEngineFailure(state: MainSessionState, key: string, message: string, now: number): void {
  state.engineRequestFailures.set(key, { message, at: now })
  while (state.engineRequestFailures.size > ENGINE_FAILURE_CACHE_MAX) {
    const oldest = state.engineRequestFailures.keys().next().value
    if (oldest === undefined) break
    state.engineRequestFailures.delete(oldest)
  }
}

async function readApiMessages($: EngineInterface, agentId?: string): Promise<readonly ApiMessage[]> {
  try {
    const raw = agentId
      ? await $.session.messages({ as: 'api', agentId })
      : await $.session.messages({ as: 'api' })
    return Array.isArray(raw) ? (raw as readonly ApiMessage[]) : []
  } catch {
    return []
  }
}

async function resolveNeonChildInfo(
  $: EngineInterface,
  mainState: MainSessionState,
  agentId: string,
): Promise<{ isNeonChild: boolean; label: string }> {
  if (mainState.neonChildAgents.has(agentId)) {
    return { isNeonChild: true, label: mainState.childLabels.get(agentId) ?? agentId }
  }
  if (mainState.redirectedAgentModels.has(agentId)) {
    return { isNeonChild: false, label: agentId }
  }
  try {
    const agents = await $.agent.list()
    if (Array.isArray(agents)) {
      const info = agents.find(a => a.id === agentId)
      if (info && isNeonSubagentType(info.type, mainState.registeredAgentName)) {
        const label = info.name || info.description || agentId
        mainState.neonChildAgents.add(agentId)
        mainState.childLabels.set(agentId, label)
        return { isNeonChild: true, label }
      }
    }
  } catch {
    // fall back to Claude redirect when agent.list is unavailable
  }
  return { isNeonChild: false, label: agentId }
}

/** Asks the driver's control channel; resolves to its JSON reply (`ok: false` on any failure). */
async function callDriverControl(
  $: EngineInterface,
  control: DriverControl,
  route: 'side' | 'fork',
  body: Record<string, unknown>,
  timeoutMs: number,
): Promise<Record<string, unknown>> {
  const res = await $.http.fetch(`${control.url}/${route}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${control.token}` },
    body: JSON.stringify(body),
    timeoutMs,
  })
  try {
    const parsed = JSON.parse(res.text) as Record<string, unknown>
    return parsed && typeof parsed === 'object' ? parsed : { ok: false, message: `driver answered ${res.status}` }
  } catch {
    return { ok: false, message: `driver answered ${res.status}` }
  }
}

/**
 * Answers an engine request on the Neon model from a fork of the live main ACP session. Never
 * throws: a failure becomes an API error reply, remembered so the engine's retries replay it.
 */
async function answerNeonEngineRequest(
  $: EngineInterface,
  state: MainSessionState,
  req: NeonEngineRequest,
): Promise<HttpResponse> {
  const failed = recentEngineFailure(state, req.key, Date.now())
  if (failed !== undefined) return buildAnthropicErrorResponse(failed)
  const fail = (reason: string): HttpResponse => {
    const message = `Gemini 4 Neon (ACP) could not answer: ${reason}`
    recordEngineFailure(state, req.key, message, Date.now())
    return buildAnthropicErrorResponse(message)
  }
  if (req.prompt.length === 0) return fail('the request carried no new input')
  try {
    let prefix: AcpPromptBlock[] = []
    const turnRunning = state.activeTurn !== null && !state.activeTurn.done
    const activeModelId = req.effort ? resolveMainNeonModelId(req.effort) : await resolveActiveNeonModelId($, state)
    if (!turnRunning) {
      const messages = await readApiMessages($)
      if (!state.driverToken || !state.driverControl || !state.acpSessionId) {
        const catalog = await currentCatalog($, state, state.hiddenToolsByLoop.get('main'))
        const acpMode = mapEngineModeToAcpMode(await getEngineMode($))
        await ensureMainDriverReady($, state, activeModelId, acpMode, catalog, messages)
      }
      // Claude-side turns Neon has not seen yet (a fresh ACP session, turns from another model)
      // ride ahead of the request, as the next prompt would carry them.
      const synced = resolveSyncedMsgCount(state.lastSyncedMsgCount, messages)
      prefix = buildHandoffBlocks(messages, synced, messages.length, HANDOFF_MAX_CHARS, false, state.hasCompactionSummaryInSystemPrompt)
    }
    const control = state.driverControl
    if (!state.driverToken || !control) return fail('no live Gemini 4 Neon session to answer from')
    const envelope = { prompt: [] as AcpPromptBlock[] }
    const prompt = boundPromptBlocksForIpc([...prefix, ...req.prompt], IPC_MAX_BYTES, envelope)
    const reply = await callDriverControl(
      $,
      control,
      'side',
      { prompt, modelId: activeModelId },
      SIDE_FORK_FETCH_TIMEOUT_MS,
    )
    if (reply.ok !== true || typeof reply.text !== 'string' || !reply.text.trim()) {
      return fail(typeof reply.message === 'string' && reply.message ? reply.message : 'no answer text')
    }
    const usage = reply.usage && typeof reply.usage === 'object' ? (reply.usage as DriverUsage) : null
    return buildAnthropicTextResponse(req.model, reply.text.trim(), req.stream, usage)
  } catch (err) {
    return fail(err instanceof Error ? err.message : String(err))
  }
}

// ---------------------------------------------------------------------------------------------
// Conversation swaps: /rewind and /branch
// ---------------------------------------------------------------------------------------------

async function readStoreValue($: EngineInterface, key: string): Promise<unknown> {
  try {
    const entry = await $.store.get(key)
    return entry && typeof entry === 'object' && 'value' in entry ? (entry as { value: unknown }).value : entry
  } catch {
    return undefined
  }
}

/**
 * After a /rewind: Claude's transcript lost its later turns but the ACP session still holds them.
 * Drop the ACP session so the next Neon turn opens a fresh one, handed the rewound transcript.
 */
function normalizeSnippet(text: string): string {
  return text.replace(/\s+/g, ' ').trim().slice(0, 120)
}

function extractAssistantRowSnippet(
  msg: { role?: string; text?: string; toolUses?: readonly { tool?: string; name?: string; input?: unknown }[] } | undefined,
): string {
  if (!msg || msg.role !== 'assistant') return ''
  if (Array.isArray(msg.toolUses)) {
    for (const tu of msg.toolUses) {
      const toolName = typeof tu?.tool === 'string' ? tu.tool : typeof tu?.name === 'string' ? tu.name : ''
      if (toolName && TO_HUMAN_TOOLS.has(toolName) && tu.input && typeof tu.input === 'object') {
        const text = (tu.input as Record<string, unknown>).text
        if (typeof text === 'string' && text.trim()) return normalizeSnippet(text)
      }
    }
  }
  const text = typeof msg.text === 'string' ? normalizeSnippet(msg.text) : ''
  return text === 'Message sent to the human.' ? '' : text
}

function extractLastAssistantSnippet(
  messages: readonly { role?: string; text?: string; toolUses?: readonly { tool?: string; name?: string; input?: unknown }[] }[],
): string {
  for (let i = messages.length - 1; i >= 0; i--) {
    const s = extractAssistantRowSnippet(messages[i])
    if (s) return s
  }
  return ''
}

/**
 * Matches actual retained transcript rows (from `$.session.messages()` after `/rewind`) against
 * recorded ACP turn checkpoints. Requires a verified assistant-text match at the checkpoint
 * boundary so stale or truncated transcripts fall back safely to dropping the ACP session.
 */
export function findRewindCheckpoint(
  checkpoints: readonly AcpTurnCheckpoint[],
  retainedRows: readonly SessionMessage[],
  expectedKeptCount?: number,
): { checkpoint: AcpTurnCheckpoint; keptCheckpoints: AcpTurnCheckpoint[] } | null {
  if (retainedRows.length === 0 || checkpoints.length === 0) return null
  if (expectedKeptCount !== undefined && (expectedKeptCount <= 0 || retainedRows.length < expectedKeptCount)) {
    return null
  }
  const bound = expectedKeptCount !== undefined ? Math.min(retainedRows.length, expectedKeptCount) : retainedRows.length
  let best: AcpTurnCheckpoint | null = null
  for (const cp of checkpoints) {
    if (cp.sessionMsgCount <= bound) {
      if (!best || cp.sessionMsgCount > best.sessionMsgCount) {
        best = cp
      }
    }
  }
  if (!best) return null
  // Require a non-empty, matching assistant snippet at the checkpoint boundary.
  if (!best.lastAssistantSnippet) return null
  const boundarySnippet = extractLastAssistantSnippet(retainedRows.slice(0, best.sessionMsgCount))
  if (!boundarySnippet || boundarySnippet !== best.lastAssistantSnippet) {
    return null
  }
  return {
    checkpoint: best,
    keptCheckpoints: checkpoints.filter(c => c.sessionMsgCount <= best!.sessionMsgCount),
  }
}

async function forgetMainAcpSession($: EngineInterface, state: MainSessionState, claudeSessionId: string): Promise<void> {
  await closeMainDriver($, state)
  state.lastSyncedMsgCount = 0
  state.turnCheckpoints = []
  state.compactedAtBySession.delete(claudeSessionId)
  try {
    await $.store.delete(`${STORE_PREFIX}${claudeSessionId}`)
    await $.store.delete(`${NESTED_STORE_PREFIX}${claudeSessionId}`)
  } catch {
    // ignore store failure: a stale record is overwritten by the next session/new
  }
}

/**
 * Forks the live ACP session at a specific `messageId` after a `/rewind`, keeping Neon's file
 * context from retained turns while discarding rewound turns. Reads the actual retained rows from
 * `$.session.messages()` (since `session.load`'s `e.messages` carries only `role`/`handle`) and
 * returns false to fall back to `forgetMainAcpSession` whenever the boundary cannot be verified.
 */
async function rewindMainAcpViaFork(
  $: EngineInterface,
  state: MainSessionState,
  claudeSessionId: string,
  eventMessages: readonly SessionMessage[],
): Promise<boolean> {
  const control = state.driverControl
  if (!state.driverToken || !control || !state.acpSessionId || !state.driverCwd) return false
  if (state.activeTurn && !state.activeTurn.done) return false
  const expectedKeptCount = eventMessages.filter(m => typeof m.handle === 'string' && m.handle !== '').length
  if (expectedKeptCount <= 0) return false
  let retainedRows: readonly SessionMessage[]
  try {
    const raw = await $.session.messages()
    if (!Array.isArray(raw)) return false
    retainedRows = raw
  } catch {
    return false
  }
  const match = findRewindCheckpoint(state.turnCheckpoints, retainedRows, expectedKeptCount)
  if (!match) return false
  try {
    const reply = await callDriverControl($, control, 'fork', { messageId: match.checkpoint.messageId }, 30_000)
    if (reply.ok !== true || typeof reply.sessionId !== 'string' || !reply.sessionId) return false
    if (reply.sessionId === state.acpSessionId) return false
    const cwd = state.driverCwd
    await $.store.set(`${STORE_PREFIX}${claudeSessionId}`, {
      acpSessionId: reply.sessionId,
      cwd,
      syncedMsgCount: match.checkpoint.apiMsgCount,
      updatedAt: Date.now(),
      turnCheckpoints: match.keptCheckpoints,
    })
    try {
      await $.store.delete(`${NESTED_STORE_PREFIX}${claudeSessionId}`)
    } catch {
      // best-effort: rewound directories will reload nested CLAUDE.md if touched again
    }
    await closeMainDriver($, state)
    state.lastSyncedMsgCount = match.checkpoint.apiMsgCount
    state.turnCheckpoints = match.keptCheckpoints
    return true
  } catch {
    return false
  }
}

/**
 * Before a /branch: fork the live ACP session, so the branch keeps Neon's working context (file
 * contents, tool results) where a fresh session would get only Claude's transcript. `null` when
 * there is no live session or the fork failed: the branch then starts fresh, as before.
 */
async function forkMainAcpForBranch(
  $: EngineInterface,
  state: MainSessionState,
): Promise<{ acpSessionId: string; cwd: string; syncedMsgCount: number; turnCheckpoints: AcpTurnCheckpoint[] } | null> {
  const control = state.driverControl
  if (!state.driverToken || !control || !state.acpSessionId || !state.driverCwd) return null
  if (state.activeTurn && !state.activeTurn.done) return null
  try {
    const reply = await callDriverControl($, control, 'fork', {}, 30_000)
    if (reply.ok !== true || typeof reply.sessionId !== 'string' || !reply.sessionId) return null
    if (reply.sessionId === state.acpSessionId) return null
    return {
      acpSessionId: reply.sessionId,
      cwd: state.driverCwd,
      syncedMsgCount: state.lastSyncedMsgCount,
      turnCheckpoints: [...state.turnCheckpoints],
    }
  } catch {
    return null
  }
}

/** Gives the new branch session its forked ACP session and the nested files it already holds. */
async function adoptBranchAcpSession(
  $: EngineInterface,
  fromClaudeSessionId: string,
  toClaudeSessionId: string,
  fork: { acpSessionId: string; cwd: string; syncedMsgCount: number; turnCheckpoints: AcpTurnCheckpoint[] },
): Promise<void> {
  try {
    await $.store.set(`${STORE_PREFIX}${toClaudeSessionId}`, {
      acpSessionId: fork.acpSessionId,
      cwd: fork.cwd,
      syncedMsgCount: fork.syncedMsgCount,
      updatedAt: Date.now(),
      ...(fork.turnCheckpoints.length > 0 ? { turnCheckpoints: fork.turnCheckpoints } : {}),
    })
    const nested = await readStoreValue($, `${NESTED_STORE_PREFIX}${fromClaudeSessionId}`)
    if (nested && typeof nested === 'object') {
      await $.store.set(`${NESTED_STORE_PREFIX}${toClaudeSessionId}`, {
        ...(nested as Record<string, unknown>),
        acpSessionId: fork.acpSessionId,
      })
    }
  } catch {
    // the branch starts a fresh session instead
  }
}

async function hasStoredMainSession($: EngineInterface, claudeSessionId: string): Promise<boolean> {
  const val = await readStoreValue($, `${STORE_PREFIX}${claudeSessionId}`)
  return Boolean(val && typeof val === 'object' && typeof (val as { acpSessionId?: unknown }).acpSessionId === 'string')
}

export function registerMainSession(
  on: Parameters<Register>[0],
  mainState: MainSessionState,
): void {
  on('prompt.compose', async ($, e, next) => {
    const res = await next(e)
    if (
      isMainNeonModel(e.model) ||
      e.traits.includes('teammate') ||
      e.traits.includes('bare') ||
      !res ||
      !Array.isArray(res.sections)
    ) {
      return res
    }
    try {
      const rows = await $.session.messages({ name: 'antigravity.tool' })
      if (!Array.isArray(rows) || rows.length === 0) return res
      let compactedAt = 0
      try {
        const sid = await $.session.id()
        if (sid) compactedAt = mainState.compactedAtBySession.get(sid) ?? 0
      } catch {
        // ignore
      }
      const text = formatNeonToolHistoryForClaude(rows, NEON_TOOL_HISTORY_MAX_CHARS, compactedAt)
      if (!text) return res
      const sections = res.sections.filter(s => s.id !== 'antigravity:neon-tool-history')
      sections.push({ id: 'antigravity:neon-tool-history', scope: 'session', text })
      return { sections }
    } catch {
      return res
    }
  }).catch(($, e, next) => next(e))

  on('prompt.context', async ($, e, next) => {
    const res = await next(e)
    if (res && Array.isArray(res.blocks)) {
      mainState.capturedPromptContext = res.blocks
      for (const child of mainState.childStates.values()) {
        child.capturedPromptContext = res.blocks
      }
    }
    return res
  })

  on('tool.offer', { tool: /^/ }, async ($, e, next) => {
    const res = await next(e)
    if (e.for === 'list' && res && typeof res === 'object' && 'isOffered' in res) {
      const key = loopKey(e.agentId)
      if (res.isOffered && !mainState.hiddenToolsByLoop.has(key)) return res
      const hidden = mainState.hiddenToolsByLoop.get(key) ?? new Set<string>()
      if (res.isOffered) hidden.delete(e.tool)
      else hidden.add(e.tool)
      mainState.hiddenToolsByLoop.set(key, hidden)
      if (mainState.hiddenToolsByLoop.size > MAX_TRACKED_LOOPS) {
        for (const candidate of mainState.hiddenToolsByLoop.keys()) {
          if (mainState.hiddenToolsByLoop.size <= MAX_TRACKED_LOOPS) break
          if (candidate === 'main' || mainState.childStates.has(candidate)) continue
          mainState.hiddenToolsByLoop.delete(candidate)
        }
      }
    }
    return res
  }).catch(($, e, next) => next(e))

  on('tool.call', { tool: CODE_MODE_TOOL }, async ($, e, next) => {
    const call = mainState.carriedCalls.get(e.tool_use_id)
    if (!call) return next(e)
    try {
      return await serveCarriedCall($, mainState, call, next.signal)
    } finally {
      mainState.carriedCalls.delete(e.tool_use_id)
    }
  }).catch((_$, e, next) =>
    // Passing a carried call on could make it twice: its script would run.
    e.tool_use_id.startsWith(TOOL_USE_ID_PREFIX)
      ? { deny: `The call failed: ${next.error instanceof Error ? next.error.message : String(next.error)}` }
      : next(e),
  )

  on('agent.spawn', ($, e, next) => {
    // Claude Code does not include workflow agents in $.agent.list() or allow
    // $.session.messages({ agentId }) to read their transcripts, so a workflow agent()
    // targeting antigravity:neon cannot use the ACP bridge. Refuse explicitly instead of
    // silently redirecting it to a Claude model.
    if (e.workflow && isNeonSubagentType(e.subagentType, mainState.registeredAgentName) && (!e.model || isMainNeonModel(e.model))) {
      return {
        deny: 'antigravity:neon cannot run inside a Workflow agent() call because Claude Code does not expose workflow agent transcripts to function hooks; spawn antigravity:neon with the Agent tool instead.',
      }
    }
    return next(e)
  }).catch(($, e, next) => next(e))

  on('turn.start', ($, e, next) => {
    if (typeof e.turnId === 'string' && typeof e.text === 'string') {
      mainState.turnStartTexts.set(e.turnId, e.text)
      while (mainState.turnStartTexts.size > MAX_TURN_START_TEXTS) {
        const oldest = mainState.turnStartTexts.keys().next().value
        if (oldest === undefined) break
        mainState.turnStartTexts.delete(oldest)
      }
    }
    return next(e)
  })

  on('turn.step', { turnId: /^/ }, async function* ($, e, next) {
    if (e.agentId !== undefined) {
      mainState.childObservedModels.set(e.agentId, e.model)
      if (mainState.childObservedModels.size > MAX_TRACKED_LOOPS) {
        for (const candidate of mainState.childObservedModels.keys()) {
          if (mainState.childObservedModels.size <= MAX_TRACKED_LOOPS) break
          if (mainState.childStates.has(candidate) || mainState.neonChildAgents.has(candidate)) continue
          mainState.childObservedModels.delete(candidate)
        }
      }
      if (!isMainNeonModel(e.model)) {
        return yield* next(e)
      }
      // Reserve turn ownership synchronously on any existing child state before awaiting
      // resolveNeonChildInfo so a late turn.complete for a prior turn cannot close or delete it.
      const preExisting = mainState.childStates.get(e.agentId)
      if (preExisting && (!preExisting.activeTurn || preExisting.activeTurn.done || preExisting.activeTurn.turnId === e.turnId)) {
        preExisting.owningTurnId = e.turnId
      }
      const { isNeonChild, label } = await resolveNeonChildInfo($, mainState, e.agentId)
      if (!isNeonChild) {
        // A fork or non-Neon custom agent inheriting the main Neon model cannot have its custom
        // system prompt reconstructed here; redirect it to the session's Claude subagent model.
        const model = mainState.redirectedAgentModels.get(e.agentId) ?? (await resolveRedirectModel($))
        mainState.redirectedAgentModels.set(e.agentId, model)
        return yield* next({ ...e, model })
      }
      const existing = mainState.childStates.get(e.agentId)
      let childState: MainSessionState
      if (existing && existing.activeTurn && existing.activeTurn.turnId !== e.turnId && !existing.activeTurn.done) {
        // Claude started a queued follow-up turn before the prior turn.complete ran: detach the
        // old loop first so its late cleanup cannot close the new turn's driver.
        childState = createChildLoopState(mainState, e.agentId, label)
        childState.owningTurnId = e.turnId
        mainState.childStates.set(e.agentId, childState)
        await closeMainDriver($, existing)
      } else {
        childState = existing ?? createChildLoopState(mainState, e.agentId, label)
        childState.owningTurnId = e.turnId
        childState.capturedPromptContext = mainState.capturedPromptContext
        childState.lastComposedSections = mainState.lastComposedSections
        mainState.childStates.set(e.agentId, childState)
      }
      if (e.effort !== undefined) {
        mainState.childEfforts.set(e.agentId, e.effort)
      } else {
        mainState.childEfforts.delete(e.agentId)
      }
      return yield* runMainNeonTurnStep(
        $,
        childState,
        e,
        next.signal,
        mainState.turnStartTexts.get(e.turnId),
        mainState.hiddenToolsByLoop.get(loopKey(e.agentId)),
      )
    }
    const isNeon = isMainNeonModel(e.model)
    if (mainState.isNeonModelSelected !== isNeon) {
      mainState.isNeonModelSelected = isNeon
      $.ui.invalidate('ui.render')
    }
    if (!isNeon) {
      return yield* next(e)
    }
    return yield* runMainNeonTurnStep(
      $,
      mainState,
      e,
      next.signal,
      mainState.turnStartTexts.get(e.turnId),
      mainState.hiddenToolsByLoop.get('main'),
    )
  })

  on('turn.complete', async ($, e, next) => {
    const res = await next(e)
    mainState.turnStartTexts.delete(e.turnId)
    if (e.agentId === undefined) {
      if (mainState.compactedMidTurnId === e.turnId) mainState.compactedMidTurnId = null
      if (mainState.failedMidTurnDispatchedCalls?.turnId === e.turnId) {
        mainState.failedMidTurnDispatchedCalls = null
      }
      if (mainState.activeTurn) {
        await handleMainTurnComplete($, mainState, e.turnId, e.reason)
      }
    } else {
      const childState = mainState.childStates.get(e.agentId)
      if (childState && (childState.activeTurn?.turnId === e.turnId || childState.owningTurnId === e.turnId)) {
        if (childState.compactedMidTurnId === e.turnId) childState.compactedMidTurnId = null
        if (childState.failedMidTurnDispatchedCalls?.turnId === e.turnId) {
          childState.failedMidTurnDispatchedCalls = null
        }
        if (childState.activeTurn?.turnId === e.turnId) {
          await handleMainTurnComplete($, childState, e.turnId, e.reason)
        }
        // Retire idle child driver once its turn finishes (including when mid-turn compaction
        // cleared activeTurn before the child was stopped); keep hiddenToolsByLoop because Claude
        // caches tool.offer decisions across SendMessage resumes.
        if (
          mainState.childStates.get(e.agentId) === childState &&
          childState.activeTurn === null &&
          childState.owningTurnId === e.turnId
        ) {
          childState.owningTurnId = null
          mainState.childStates.delete(e.agentId)
          await closeMainDriver($, childState)
          $.ui.invalidate('ui.render')
        }
      }
    }
    return res
  })

  on('classic.PostModelSwitch', ($, e, next) => {
    const isNeon = isMainNeonModel(e.to_model)
    if (mainState.isNeonModelSelected !== isNeon) {
      mainState.isNeonModelSelected = isNeon
      $.ui.invalidate('ui.render')
    }
    return next(e)
  })

  on('classic.DirectoryAdded', ($, e, next) => {
    if (typeof e.directory === 'string' && e.directory.trim()) {
      mainState.addedDirectories.add(normalizeDirPath(e.directory))
    }
    return next(e)
  })

  on('session.compact', async ($, e, next) => {
    if (e.agentId !== undefined) {
      const observedModel = mainState.childObservedModels.get(e.agentId)
      const redirected = mainState.redirectedAgentModels.get(e.agentId)
      if (observedModel !== undefined && !isMainNeonModel(observedModel)) {
        return redirected ? compactRedirectedAgent($, e, redirected) : next(e)
      }
      const { isNeonChild, label } = await resolveNeonChildInfo($, mainState, e.agentId)
      if (isNeonChild) {
        const existing = mainState.childStates.get(e.agentId)
        const childState = existing ?? createChildLoopState(mainState, e.agentId, label)
        if (!existing && mainState.childEfforts.has(e.agentId)) {
          childState.lastSeenEffort = mainState.childEfforts.get(e.agentId)
        }
        childState.capturedPromptContext = mainState.capturedPromptContext
        childState.lastComposedSections = mainState.lastComposedSections
        const res = await compactMainNeonSession(
          $,
          childState,
          e,
          next.signal,
          mainState.hiddenToolsByLoop.get(loopKey(e.agentId)),
        )
        // Close temporary driver if the child was idle when compaction ran, or if turn.complete
        // retired it while the compaction fork was in flight.
        if (
          childState.activeTurn === null &&
          (!existing || mainState.childStates.get(e.agentId) !== childState)
        ) {
          await closeMainDriver($, childState)
        }
        return res
      }
      return redirected ? compactRedirectedAgent($, e, redirected) : next(e)
    }
    let mainModel: string | undefined
    try {
      mainModel = await $.session.model()
    } catch {
      mainModel = undefined
    }
    if (mainModel !== undefined ? isMainNeonModel(mainModel) : mainState.isNeonModelSelected) {
      return compactMainNeonSession(
        $,
        mainState,
        e,
        next.signal,
        mainState.hiddenToolsByLoop.get('main'),
      )
    }
    const res = await next(e)
    if (
      e.agentId === undefined &&
      e.trigger !== 'precompute' &&
      res &&
      typeof res === 'object' &&
      'messages' in res &&
      !('skip' in res && res.skip)
    ) {
      await handleMainSessionCompact($, mainState)
    }
    return res
  })

  on('ui.render', { component: 'SessionMode' }, ($, e, next) => {
    if (!mainState.isNeonModelSelected) {
      return next(e)
    }
    if (e.props.modes.includes('neon acp')) {
      return next(e)
    }
    return next({ ...e, props: { ...e.props, modes: [...e.props.modes, 'neon acp'] } })
  })

  on('session.receive', async ($, e, next) => {
    if (
      e.agentId === undefined &&
      canSteerActiveTurn(mainState) &&
      e.text.trim().length > 0
    ) {
      const steered = await trySteerActiveNeonTurn($, mainState, e.text)
      if (steered) {
        return { consumed: 'steered into active Neon ACP turn' }
      }
    }
    return next(e)
  }).catch(($, e, next) => next(e))

  on('prompt.submit', async ($, e, next) => {
    if (
      e.turnId !== undefined &&
      mainState.activeTurn?.turnId === e.turnId &&
      canSteerActiveTurn(mainState) &&
      !e.wait &&
      !e.command &&
      (!e.attachments || e.attachments.length === 0) &&
      (!e.context || e.context.length === 0) &&
      e.text.trim().length > 0
    ) {
      const steered = await trySteerActiveNeonTurn($, mainState, e.text)
      if (steered) {
        return { text: e.text }
      }
    }
    return next(e)
  }).catch(($, e, next) => next(e))

  on('http.fetch', async ($, e, next) => {
    if (next.origin.plugin !== 'engine') return next(e)
    const req = parseNeonEngineRequest(e.url, e.init?.method, e.init?.body)
    if (!req) return next(e)
    // A prompt suggestion would fork Neon's whole context, uncached, after every turn: decline it
    // ("Or nothing" is a valid suggestion) rather than spend that on a dim placeholder.
    if (isPromptSuggestionRequest(req)) {
      return { value: buildAnthropicTextResponse(req.model, '', req.stream) }
    }
    // A fork for a Neon subagent's progress label would send Neon the whole main conversation,
    // over and over for as long as the subagent runs.
    const label = progressLabelFor(req)
    if (label !== null) return { value: buildAnthropicTextResponse(req.model, label, req.stream) }
    return { value: await answerNeonEngineRequest($, mainState, req) }
  }).catch(($, e, next) => next(e))

  on('session.load', async ($, e, next) => {
    const before = await $.session.id()
    const messages = Array.isArray(e.messages) ? e.messages : undefined
    const isRewind = messages !== undefined && e.id !== undefined && e.id === before
    // A branch keeps the conversation's rows; `/clear` and a clear-context swap keep none (only
    // handle-less notes), and must start Neon fresh rather than resume a fork of what was cleared.
    const isBranch = messages !== undefined && e.id === undefined && messages.some(m => typeof m.handle === 'string' && m.handle !== '')
    const branchFork = isBranch ? await forkMainAcpForBranch($, mainState) : null
    const res = await next(e)
    if (!res || typeof res !== 'object' || 'skip' in res && res.skip !== undefined || typeof res.id !== 'string') {
      return res
    }
    try {
      if (isRewind && res.id === before) {
        if (mainState.driverToken || mainState.acpSessionId || (await hasStoredMainSession($, before))) {
          const rewoundViaFork = await rewindMainAcpViaFork($, mainState, before, messages)
          if (!rewoundViaFork) {
            await forgetMainAcpSession($, mainState, before)
          }
        }
      } else if (isBranch && res.id !== before) {
        if (branchFork) await adoptBranchAcpSession($, before, res.id, branchFork)
        // The branch's next turn must resume its fork (or start fresh), never reuse the old
        // session's live driver and with it the old ACP session.
        if (mainState.driverToken) await closeMainDriver($, mainState)
      }
    } catch {
      // the next turn hands Claude's transcript over instead
    }
    return res
  }).catch(($, e, next) => next(e))

  on('ui.render', { plugin: 'antigravity', component: 'tool' }, ($, e, next) => {
    const text = e.props.text
    if (!text) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    return (
      <Box>
        <Text dimColor>{`  ${text}`}</Text>
      </Box>
    )
  })

  on('ui.render', { plugin: 'antigravity', component: 'steer' }, ($, e, next) => {
    const text = e.props.text
    if (typeof text !== 'string' || !text) return next(e)
    const preview = text.replace(/\s+/g, ' ').trim().slice(0, 120)
    const { Box, Text } = $.ui.resolve(e)
    return (
      <Box>
        <Text dimColor>{`  ◆ steered into Neon: ${preview}`}</Text>
      </Box>
    )
  })
}
