import { atom, read } from 'claude-code'
import type {
  Child,
  EngineInterface,
  Register,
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
const HANDOFF_MAX_CHARS = 16_000
const STORE_PREFIX = 'mainAcpSession:'

/** Tools that belong to Antigravity's own built-in agent loop (ToS Section 6: never proxy these). */
const ANTIGRAVITY_OWN_TOOLS = new Set([
  'Read',
  'Edit',
  'Write',
  'MultiEdit',
  'NotebookEdit',
  'Bash',
  'Grep',
  'Glob',
  'WebFetch',
  'WebSearch',
])

type McpToolDef = {
  name: string
  description: string
  inputSchema: Record<string, unknown>
}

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
  | { type: 'ready'; sessionId: string; resumed: boolean }
  | { type: 'thought'; turnSeq?: number; text: string }
  | { type: 'text'; turnSeq?: number; text: string }
  | { type: 'agy_tool_start'; turnSeq?: number; toolCallId: string; title: string; kind?: string }
  | { type: 'agy_tool_update'; turnSeq?: number; toolCallId: string; title?: string; status?: string }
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
  | { type: 'turn_done'; turnSeq?: number; stopReason: string; usage: DriverUsage | null }
  | { type: 'turn_error'; turnSeq?: number; message: string }
  | { type: 'error'; message: string }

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
  startedAt: number
  currentTool: string | null
  agyToolCount: number
  seenAgyToolIds: Set<string>
  agyToolTitles: Map<string, string>
  reportedCompletedTools: Set<string>
  accumulatedText: string
  dispatchedCalls: DispatchedMcpCall[]
  pendingFinalMessageCallId: string | null
  finalMessageSent: boolean
  synthesizedFinalMessage: boolean
  done: boolean
  aborted: boolean
}

type StoredMainSession = {
  acpSessionId: string
  cwd: string
  updatedAt: number
}

type HarnessCatalog = {
  tools: McpToolDef[]
  hasToHumanMessage: boolean
  askToolName: string | null
  allowedMcpTools: Set<string>
  signature: string
}

export type MainSessionState = {
  isInteractive: boolean
  driverToken: Child | null
  driverBuffer: string
  driverCwd: string | null
  acpSessionId: string | null
  resumedOnInit: boolean
  turnSeq: number
  lastSyncedMsgCount: number
  lastCatalogSignature: string
  catalog: HarnessCatalog | null
  activeTurn: ActiveMainTurn | null
  isNeonModelSelected: boolean
  toolUseSeq: number
}

export function createMainSessionState(): MainSessionState {
  return {
    isInteractive: true,
    driverToken: null,
    driverBuffer: '',
    driverCwd: null,
    acpSessionId: null,
    resumedOnInit: false,
    turnSeq: 0,
    lastSyncedMsgCount: 0,
    lastCatalogSignature: '',
    catalog: null,
    activeTurn: null,
    isNeonModelSelected: false,
    toolUseSeq: 0,
  }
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
  return `main (${parts.join(' · ')})`
}

function buildSystemPromptAppend(hasToHumanMessage: boolean, hasHarnessTools: boolean): string {
  const lines = [
    'You are running inside Claude Code via Agent Client Protocol (ACP).',
    'Use your own built-in tools for reading/editing files, searching code, and running shell commands.',
  ]
  if (hasHarnessTools) {
    lines.push(
      'The claude_harness MCP server exposes Claude Code host extensions (subagent delegation via claude_agent/claude_send_message/claude_task_stop, Claude skills via claude_skill, interactive user prompts via claude_ask_user, and session MCP tools via claude_mcp_call).',
    )
  }
  if (hasToHumanMessage) {
    lines.push(
      'This session uses the to-human report view: call claude_message({ text, final: true }) to deliver your final report to the human (or reply with plain text at the end of your turn and the bridge will deliver it).',
    )
  }
  return lines.join('\n')
}

export function buildHarnessCatalog(sessionTools: readonly ToolInfo[]): HarnessCatalog {
  const byName = new Map<string, ToolInfo>()
  for (const t of sessionTools) {
    byName.set(t.name, t)
  }

  const tools: McpToolDef[] = []
  const hasToHumanMessage = byName.has('mcp__to-human__message')
  const askToolName = byName.has('mcp__sminos__AskUserQuestion')
    ? 'mcp__sminos__AskUserQuestion'
    : byName.has('AskUserQuestion')
      ? 'AskUserQuestion'
      : null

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
          name: { type: 'string', description: 'Optional subagent name for SendMessage' },
        },
        required: ['description', 'prompt'],
      },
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

  if (askToolName) {
    tools.push({
      name: 'claude_ask_user',
      description:
        'Ask the human user a structured multiple-choice question in Claude Code. Use only when blocked on a genuine user decision.',
      inputSchema: {
        type: 'object',
        properties: {
          async: { type: 'boolean', description: 'If false, wait for answer before returning' },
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
      },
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
    })
  }

  const allowedMcpTools = new Set<string>()
  const mcpSummaries: string[] = []
  for (const t of sessionTools) {
    if (!t.name.startsWith('mcp__')) continue
    if (
      t.name === 'mcp__to-human__message' ||
      t.name === 'mcp__sminos__AskUserQuestion' ||
      t.name.startsWith('mcp__antigravity__')
    ) {
      continue
    }
    allowedMcpTools.add(t.name)
    const firstLine = (t.description || '').split('\n')[0]?.trim().slice(0, 90) ?? ''
    mcpSummaries.push(firstLine ? `- ${t.name}: ${firstLine}` : `- ${t.name}`)
  }

  if (allowedMcpTools.size > 0) {
    const listed = mcpSummaries.slice(0, 30).join('\n')
    tools.push({
      name: 'claude_mcp_call',
      description:
        `Call one of the Claude Code session's configured MCP tools (mcp__* only; never built-in file/shell tools).\nAvailable tools:\n${listed}`,
      inputSchema: {
        type: 'object',
        properties: {
          tool: { type: 'string', description: 'Exact mcp__* tool name from the list above' },
          input: { type: 'object', description: 'JSON object arguments for the MCP tool' },
        },
        required: ['tool'],
      },
    })
  }

  const signature = tools.map(t => `${t.name}:${t.description.length}`).join('|')
  return { tools, hasToHumanMessage, askToolName, allowedMcpTools, signature }
}

function mapMcpCallToClaudeTool(
  call: DriverMcpCall,
  catalog: HarnessCatalog,
): { toolName: string; input: Record<string, unknown>; isFinalToHumanMessage: boolean } | { error: string } {
  const args = call.arguments
  switch (call.name) {
    case 'claude_agent':
      return { toolName: 'Agent', input: args, isFinalToHumanMessage: false }
    case 'claude_send_message':
      return { toolName: 'SendMessage', input: args, isFinalToHumanMessage: false }
    case 'claude_task_stop':
      return { toolName: 'TaskStop', input: args, isFinalToHumanMessage: false }
    case 'claude_skill':
      return { toolName: 'Skill', input: args, isFinalToHumanMessage: false }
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
      if (
        !target ||
        !target.startsWith('mcp__') ||
        ANTIGRAVITY_OWN_TOOLS.has(target) ||
        !catalog.allowedMcpTools.has(target)
      ) {
        return {
          error: `Tool "${target}" is not allowed via claude_mcp_call. Use your own built-in tools for files/shell, or a listed mcp__* tool.`,
        }
      }
      const input =
        args.input && typeof args.input === 'object' && !Array.isArray(args.input)
          ? (args.input as Record<string, unknown>)
          : {}
      return { toolName: target, input, isFinalToHumanMessage: false }
    }
    default:
      return { error: `Unknown claude_harness tool: ${call.name}` }
  }
}

function isPureSystemReminder(text: string): boolean {
  const trimmed = text.trim()
  if (!trimmed.startsWith('<system-reminder>') || !trimmed.endsWith('</system-reminder>')) {
    return false
  }
  // Keep task-notification blocks (subagent completions) and cross-session messages!
  if (trimmed.includes('<task-notification>') || trimmed.includes('<cross-session-message')) {
    return false
  }
  return true
}

type AcpPromptBlock =
  | { type: 'text'; text: string }
  | { type: 'image'; data: string; mimeType: string }

function extractBlockText(content: unknown): string {
  if (typeof content === 'string') return content
  if (!Array.isArray(content)) return ''
  const parts: string[] = []
  for (const raw of content) {
    if (!raw || typeof raw !== 'object') continue
    const block = raw as Record<string, unknown>
    if (block.type === 'text' && typeof block.text === 'string') {
      if (!isPureSystemReminder(block.text)) {
        parts.push(block.text)
      }
    }
  }
  return parts.join('\n').trim()
}

export function extractLatestUserPromptBlocks(
  messages: readonly { role: 'user' | 'assistant'; content: readonly Record<string, unknown>[] }[],
  lastSyncedMsgCount: number,
  includeHandoff: boolean,
): AcpPromptBlock[] {
  let lastUserIdx = -1
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i]?.role === 'user') {
      lastUserIdx = i
      break
    }
  }
  if (lastUserIdx < 0) return []

  const blocks: AcpPromptBlock[] = []

  // If Claude ran turns since Neon's last turn (or before switching to Neon mid-session),
  // prepend a compact handoff transcript so Neon has continuity.
  if (includeHandoff && lastUserIdx > lastSyncedMsgCount) {
    const slice = messages.slice(lastSyncedMsgCount, lastUserIdx)
    const hasAssistant = slice.some(m => m.role === 'assistant')
    if (hasAssistant) {
      const lines: string[] = []
      for (const msg of slice) {
        const text = extractBlockText(msg.content)
        if (!text) continue
        const label = msg.role === 'user' ? 'User' : 'Assistant'
        lines.push(`${label}: ${text}`)
      }
      if (lines.length > 0) {
        let joined = lines.join('\n\n')
        if (joined.length > HANDOFF_MAX_CHARS) {
          joined = `…[earlier turns truncated]\n\n${joined.slice(-HANDOFF_MAX_CHARS)}`
        }
        blocks.push({
          type: 'text',
          text: `<claude-session-context>\nPrior conversation context from Claude Code before switching to Gemini 4 Neon:\n\n${joined}\n</claude-session-context>`,
        })
      }
    }
  }

  const lastMsg = messages[lastUserIdx]
  if (lastMsg) {
    for (const block of lastMsg.content) {
      if (block.type === 'text' && typeof block.text === 'string') {
        if (!isPureSystemReminder(block.text) && block.text.trim()) {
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
): Map<string, { content: Array<{ type: 'text'; text: string }>; isError: boolean }> {
  const results = new Map<string, { content: Array<{ type: 'text'; text: string }>; isError: boolean }>()
  for (let i = messages.length - 1; i >= 0 && results.size < toolUseIds.size; i--) {
    const msg = messages[i]
    if (!msg || msg.role !== 'user') continue
    for (const block of msg.content) {
      if (block.type !== 'tool_result' || typeof block.tool_use_id !== 'string') continue
      if (!toolUseIds.has(block.tool_use_id) || results.has(block.tool_use_id)) continue
      const isError = block.is_error === true
      const rawContent = block.content
      let text = ''
      if (typeof rawContent === 'string') {
        text = rawContent
      } else if (Array.isArray(rawContent)) {
        const parts: string[] = []
        for (const item of rawContent) {
          if (item && typeof item === 'object') {
            const rec = item as Record<string, unknown>
            if (rec.type === 'text' && typeof rec.text === 'string') {
              parts.push(rec.text)
            }
          }
        }
        text = parts.join('\n')
      }
      results.set(block.tool_use_id, {
        content: [{ type: 'text', text: text || (isError ? 'Tool call failed' : 'ok') }],
        isError,
      })
    }
  }
  return results
}

function toTurnUsage(usage: DriverUsage | null, modelId: string): TurnUsage | null {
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
  state.acpSessionId = null
  state.lastCatalogSignature = ''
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
  await closeMainDriver($, state)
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
      try {
        return JSON.parse(line) as DriverEvent
      } catch {
        continue
      }
    }
    if (!state.driverToken) {
      return { type: 'driver_exit', detail: 'driver closed' }
    }
    const piece = await $.process.read({ token: state.driverToken })
    if ('exit' in piece) {
      state.driverToken = null
      state.acpSessionId = null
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

async function loadStoredMainSession(
  $: EngineInterface,
  cwd: string,
): Promise<string | null> {
  try {
    const claudeSessionId = await $.session.id()
    if (!claudeSessionId) return null
    const entry = await $.store.get(`${STORE_PREFIX}${claudeSessionId}`)
    const val = entry && typeof entry === 'object' && 'value' in entry ? entry.value : entry
    if (val && typeof val === 'object') {
      const rec = val as Partial<StoredMainSession>
      if (typeof rec.acpSessionId === 'string' && rec.cwd === cwd) {
        return rec.acpSessionId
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
): Promise<void> {
  try {
    const claudeSessionId = await $.session.id()
    if (!claudeSessionId) return
    await $.store.set(`${STORE_PREFIX}${claudeSessionId}`, {
      acpSessionId,
      cwd,
      updatedAt: Date.now(),
    })
  } catch {
    // ignore store write failure
  }
}

async function ensureMainDriverReady(
  $: EngineInterface,
  state: MainSessionState,
  modelId: string,
  acpMode: string,
  catalog: HarnessCatalog,
): Promise<void> {
  const cwd = await $.session.cwd()
  if (state.driverToken && state.acpSessionId && state.driverCwd === cwd) {
    if (catalog.signature !== state.lastCatalogSignature) {
      await sendDriverCommand($, state, { type: 'set_tools', tools: catalog.tools })
      state.lastCatalogSignature = catalog.signature
    }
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

  const resumeSessionId = await loadStoredMainSession($, cwd)
  const systemPromptAppend = buildSystemPromptAppend(
    catalog.hasToHumanMessage,
    catalog.tools.length > 0,
  )

  await sendDriverCommand($, state, {
    type: 'init',
    cwd,
    resumeSessionId,
    modelId,
    mode: acpMode,
    systemPromptAppend,
    tools: catalog.tools,
  })
  state.lastCatalogSignature = catalog.signature

  while (true) {
    const ev = await readNextDriverEvent($, state)
    if (ev.type === 'ready') {
      state.acpSessionId = ev.sessionId
      state.resumedOnInit = ev.resumed
      await saveStoredMainSession($, ev.sessionId, cwd)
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

  if (mode === 'bypassPermissions' || mode === 'auto') {
    chosenOptionId = pickPermissionOption(ev.options, true)
  } else if (mode === 'plan' || mode === 'dontAsk' || !state.isInteractive) {
    chosenOptionId = pickPermissionOption(ev.options, false)
  } else {
    const labels = ev.options.map(o => o.name).slice(0, 4)
    if (labels.length >= 2) {
      const detail = ev.command ? `${ev.title}: ${ev.command.slice(0, 140)}` : ev.title
      try {
        const picked = await $.ui.ask(`Allow Antigravity (Neon) to run "${detail}"?`, {
          header: 'Neon ACP',
          options: labels,
        })
        const match = ev.options.find(o => o.name === picked)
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

async function appendAgyToolAuditRow(
  $: EngineInterface,
  title: string,
  status: string,
): Promise<void> {
  const cleanTitle = title.replace(/\s+/g, ' ').trim().slice(0, 140)
  const text = `◆ agy: ${cleanTitle} (${status})`
  try {
    await $.session.append({
      message: {
        type: 'system',
        name: 'antigravity.tool',
        content: [{ type: 'text', text }],
        data: { title: cleanTitle, status },
      },
    })
  } catch {
    // best-effort audit row
  }
}

async function handleMainTurnComplete(
  $: EngineInterface,
  state: MainSessionState,
  reason: string,
): Promise<void> {
  const turn = state.activeTurn
  if (!turn) return

  // If to-human short-circuited the turn after claude_message(final: true),
  // unblock agy's waiting HTTP MCP call and cancel any trailing generation.
  if (turn.pendingFinalMessageCallId && state.driverToken) {
    const callId = turn.pendingFinalMessageCallId
    turn.pendingFinalMessageCallId = null
    try {
      await sendDriverCommand($, state, {
        type: 'mcp_tool_result',
        callId,
        content: [{ type: 'text', text: 'sent' }],
        isError: false,
      })
    } catch {
      // ignore
    }
    await sendDriverCancel($, state)
  } else if (reason === 'aborted' || !turn.done) {
    await sendDriverCancel($, state)
  }

  try {
    const msgs = await $.session.messages({ as: 'api' })
    if (Array.isArray(msgs)) {
      state.lastSyncedMsgCount = msgs.length
    }
  } catch {
    // ignore
  }

  state.activeTurn = null
  $.ui.invalidate('ui.render')
}

async function handleMainSessionCompact(
  $: EngineInterface,
  state: MainSessionState,
): Promise<void> {
  state.lastSyncedMsgCount = 0
  if (!state.driverToken || !state.driverCwd) {
    state.acpSessionId = null
    return
  }
  try {
    const tools = await $.tool.list()
    const catalog = buildHarnessCatalog(tools)
    state.catalog = catalog
    const mode = mapEngineModeToAcpMode(await getEngineMode($))
    await sendDriverCommand($, state, {
      type: 'reset_session',
      cwd: state.driverCwd,
      modelId: 'gemini-4-neon-high',
      mode,
      systemPromptAppend: buildSystemPromptAppend(
        catalog.hasToHumanMessage,
        catalog.tools.length > 0,
      ),
    })
    while (true) {
      const ev = await readNextDriverEvent($, state)
      if (ev.type === 'ready') {
        state.acpSessionId = ev.sessionId
        state.resumedOnInit = false
        await saveStoredMainSession($, ev.sessionId, state.driverCwd)
        break
      }
      if (ev.type === 'error' || ev.type === 'driver_exit') {
        await closeMainDriver($, state)
        break
      }
    }
  } catch {
    await closeMainDriver($, state)
  }
}

async function* runMainNeonTurnStep(
  $: EngineInterface,
  state: MainSessionState,
  e: TurnStepInput,
  signal: AbortSignal,
): AsyncGenerator<TurnStepChunk, TurnStepResult> {
  const modelId = resolveMainNeonModelId(e.effort)
  const engineMode = await getEngineMode($)
  const acpMode = mapEngineModeToAcpMode(engineMode)

  const sessionTools = await $.tool.list()
  const catalog = buildHarnessCatalog(sessionTools)
  state.catalog = catalog

  const apiMsgs = await $.session.messages({ as: 'api' })
  const messages = Array.isArray(apiMsgs) ? apiMsgs : []

  if (e.index === 0) {
    try {
      await ensureMainDriverReady($, state, modelId, acpMode, catalog)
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

    const includeHandoff = !state.resumedOnInit || state.lastSyncedMsgCount > 0
    const promptBlocks = extractLatestUserPromptBlocks(
      messages,
      state.lastSyncedMsgCount,
      includeHandoff,
    )
    state.resumedOnInit = false

    const turnSeq = ++state.turnSeq
    state.activeTurn = {
      turnId: e.turnId,
      turnSeq,
      modelId,
      startedAt: Date.now(),
      currentTool: null,
      agyToolCount: 0,
      seenAgyToolIds: new Set(),
      agyToolTitles: new Map(),
      reportedCompletedTools: new Set(),
      accumulatedText: '',
      dispatchedCalls: [],
      pendingFinalMessageCallId: null,
      finalMessageSent: false,
      synthesizedFinalMessage: false,
      done: false,
      aborted: false,
    }
    $.ui.invalidate('ui.render')

    await sendDriverCommand($, state, {
      type: 'prompt',
      turnSeq,
      prompt: promptBlocks.length > 0 ? promptBlocks : [{ type: 'text', text: '' }],
      modelId,
      mode: acpMode,
    })
  } else {
    const turn = state.activeTurn
    if (!turn || turn.done || turn.turnId !== e.turnId) {
      // Turn already finished (e.g. after synthesized to-human final message).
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

    const dispatched = turn.dispatchedCalls.splice(0)
    turn.pendingFinalMessageCallId = null
    if (dispatched.length > 0) {
      const idSet = new Set(dispatched.map(d => d.toolUseId))
      const found = extractToolResultsFromMessages(messages, idSet)
      for (const item of dispatched) {
        const res = found.get(item.toolUseId) ?? {
          content: [{ type: 'text' as const, text: 'Tool executed (no text result recorded)' }],
          isError: false,
        }
        await sendDriverCommand($, state, {
          type: 'mcp_tool_result',
          callId: item.callId,
          content: res.content,
          isError: res.isError,
        })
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

      if (ev.type === 'thought') {
        if (thinkingBlockIndex === null) {
          thinkingBlockIndex = nextBlockIndex++
        }
        yield { kind: 'thinking', index: thinkingBlockIndex, text: ev.text }
        continue
      }

      if (ev.type === 'text') {
        if (textBlockIndex === null) {
          textBlockIndex = nextBlockIndex++
        }
        stepAnswer += ev.text
        turn.accumulatedText += ev.text
        yield { kind: 'text', index: textBlockIndex, text: ev.text }
        continue
      }

      if (ev.type === 'agy_tool_start') {
        if (ev.toolCallId && !turn.seenAgyToolIds.has(ev.toolCallId)) {
          turn.seenAgyToolIds.add(ev.toolCallId)
          turn.agyToolCount += 1
        }
        if (ev.toolCallId) {
          turn.agyToolTitles.set(ev.toolCallId, ev.title)
        }
        turn.currentTool = ev.title
        $.ui.invalidate('ui.render')
        continue
      }

      if (ev.type === 'agy_tool_update') {
        const title = ev.title || (ev.toolCallId ? turn.agyToolTitles.get(ev.toolCallId) : '') || 'tool'
        if (ev.status === 'completed' || ev.status === 'failed') {
          if (turn.currentTool === title) {
            turn.currentTool = null
          }
          if (!ev.toolCallId || !turn.reportedCompletedTools.has(ev.toolCallId)) {
            if (ev.toolCallId) turn.reportedCompletedTools.add(ev.toolCallId)
            void appendAgyToolAuditRow($, title, ev.status)
          }
          $.ui.invalidate('ui.render')
        } else if (ev.title) {
          turn.currentTool = ev.title
          $.ui.invalidate('ui.render')
        }
        continue
      }

      if (ev.type === 'permission_request') {
        await handlePermissionRequest($, state, ev)
        continue
      }

      if (ev.type === 'mcp_tool_calls') {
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
          const toolUseId = `toolu_agy_${++state.toolUseSeq}_${call.callId}`
          const blockIdx = nextBlockIndex++
          yield { kind: 'tool', index: blockIdx, id: toolUseId, name: mapped.toolName }
          yield { kind: 'input', index: blockIdx, json: JSON.stringify(mapped.input) }
          toolUses.push({ name: mapped.toolName, input: mapped.input })
          dispatched.push({
            callId: call.callId,
            toolUseId,
            mcpName: call.name,
            claudeToolName: mapped.toolName,
            isFinalToHumanMessage: mapped.isFinalToHumanMessage,
          })
          if (mapped.isFinalToHumanMessage) {
            turn.finalMessageSent = true
            turn.pendingFinalMessageCallId = call.callId
          }
        }

        if (toolUses.length > 0) {
          turn.dispatchedCalls = dispatched
          yield { kind: 'stop', stopReason: 'tool_use', usage: null }
          return {
            turnId: e.turnId,
            index: e.index,
            answer: stepAnswer,
            toolUses,
            stopReason: 'tool_use',
            usage: null,
          }
        }
        continue
      }

      if (ev.type === 'turn_error') {
        turn.done = true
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
        turn.done = true
        const usage = toTurnUsage(ev.usage, modelId)
        const finalText = turn.accumulatedText.trim()

        // If doperpowers:to-human is active and Neon answered in plain text without calling
        // claude_message(final: true), emit a single synthetic mcp__to-human__message so the
        // report view and MAWS display Neon's reply cleanly and to-human closes the turn.
        if (
          catalog.hasToHumanMessage &&
          finalText.length > 0 &&
          !turn.finalMessageSent &&
          !turn.synthesizedFinalMessage
        ) {
          turn.synthesizedFinalMessage = true
          const toolUseId = `toolu_agy_msg_${++state.toolUseSeq}`
          const input = { text: finalText, final: true }
          const blockIdx = nextBlockIndex++
          yield { kind: 'tool', index: blockIdx, id: toolUseId, name: 'mcp__to-human__message' }
          yield { kind: 'input', index: blockIdx, json: JSON.stringify(input) }
          yield { kind: 'stop', stopReason: 'tool_use', usage }
          return {
            turnId: e.turnId,
            index: e.index,
            answer: stepAnswer,
            toolUses: [{ name: 'mcp__to-human__message', input }],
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
    } else {
      turn.done = true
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
  }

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

export function registerMainSession(
  on: Parameters<Register>[0],
  mainState: MainSessionState,
): void {
  on('turn.step', { turnId: /^/ }, async function* ($, e, next) {
    if (e.agentId !== undefined) {
      return yield* next(e)
    }
    const isNeon = isMainNeonModel(e.model)
    if (mainState.isNeonModelSelected !== isNeon) {
      mainState.isNeonModelSelected = isNeon
      $.ui.invalidate('ui.render')
    }
    if (!isNeon) {
      return yield* next(e)
    }
    return yield* runMainNeonTurnStep($, mainState, e, next.signal)
  })

  on('turn.complete', async ($, e, next) => {
    const res = await next(e)
    if (e.agentId === undefined && mainState.activeTurn) {
      await handleMainTurnComplete($, mainState, e.reason)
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

  on('session.compact', async ($, e, next) => {
    const res = await next(e)
    if (e.agentId === undefined && res && 'summary' in res) {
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
}
