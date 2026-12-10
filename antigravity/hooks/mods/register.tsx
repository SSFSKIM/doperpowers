import { atom, read, update } from 'claude-code'
import type { Child, EngineInterface, Register } from 'claude-code'
import type { TrackedWorktree } from '../../types/antigravity'
import {
  createMainSessionState,
  drainMainRequeueOutbox,
  formatMainTurnStatus,
  initMainSessionOnStart,
  registerMainSession,
  shutdownMainSession,
} from './main-session'
import type { MainSessionState } from './main-session'

type AcpPermissionOption = {
  optionId: string
  name: string
  kind?: string
}

type AcpPermissionRequest = {
  sessionId?: string
  title?: string
  description?: string
  toolCall?: {
    toolCallId?: string
    title?: string
    kind?: string
  }
  options?: AcpPermissionOption[]
}

type AcpUpdate = {
  sessionUpdate?: string
  content?: {
    type?: string
    text?: string
  }
  toolCallId?: string
  title?: string
  status?: string
  [key: string]: unknown
}

type AcpPromptUsage = {
  inputTokens?: number
  outputTokens?: number
  cachedReadTokens?: number
  cachedWriteTokens?: number
  thoughtTokens?: number
  totalTokens?: number
}

type AcpPromptResult = {
  stopReason?: string
  usage?: AcpPromptUsage
}

type JsonRpcMessage = {
  jsonrpc?: string
  id?: number | string
  method?: string
  params?: Record<string, unknown>
  result?: unknown
  error?: { code?: number; message?: string; data?: unknown }
}

type PendingRequest = {
  resolve: (value: unknown) => void
  reject: (reason: Error) => void
  cancelTimer?: () => void
}

type AcpHandle = {
  token: Child
  nextId: number
  pending: Map<number | string, PendingRequest>
  closed: boolean
  stderrTail: string
  stdoutBuffer: string
}

type SessionStatus = 'starting' | 'running' | 'idle' | 'stopped' | 'failed'

type WorktreeInfo = TrackedWorktree & {
  cleaned: boolean
}

type WorktreeStatus = {
  commits: number
  dirtyFiles: number
}

type NeonSession = {
  agentId: string
  toolUseId?: string
  name?: string
  description: string
  modelId: string
  cwd: string
  outputFile: string
  worktree?: WorktreeInfo
  status: SessionStatus
  inFlight: boolean
  acp?: AcpHandle
  acpSessionId?: string
  turnCount: number
  turnToolUseCount: number
  seenToolCalls: Set<string>
  currentTurnText: string
  logText: string
  pendingQueue: string[]
}

type OutboxItem = {
  text: string
  agentId: string
  outputFile: string
}

type RuntimeState = {
  registeredAgentName: string
  isInteractive: boolean
  epoch: number
  loadNonce: string
  seq: number
  sessions: Map<string, NeonSession>
  launchQueue: Array<{ epoch: number; session: NeonSession; prompt: string }>
  outbox: OutboxItem[]
  tickerStarted: boolean
}

const NEON_DESCRIPTION =
  'Gemini 4 Neon coding agent running through unmodified Google Antigravity ACP (agy acp). ' +
  'Delegate standalone tasks (coding, debugging, research, review) for Antigravity to execute in its own agentic loop. ' +
  'Pass effort (low, medium, high, xhigh) to choose the Gemini 4 Neon thinking level (defaults to high); continue with SendMessage({ to: agentId | name }).'

const NEON_AUTO_COMPACT_OVERRIDE = '500K'
const TICK_MS = 200
const HANDSHAKE_TIMEOUT_MS = 30_000
const PROMPT_TIMEOUT_MS = 30 * 60 * 1000
const RESERVED_NAMES = new Set(['main'])

const trackedWorktrees = atom(
  { plugin: 'antigravity', key: 'worktrees' } as const,
  [] as TrackedWorktree[],
)

const engineMode = atom({ plugin: 'engine', key: 'mode' } as const, 'default')

export function resolveNeonModelId(effort?: string): string {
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

function isLiveStatus(status: SessionStatus): boolean {
  return status === 'starting' || status === 'running' || status === 'idle'
}

function isStopped(session: NeonSession): boolean {
  return session.status === 'stopped'
}

function sanitizeSlug(raw: string): string {
  const cleaned = raw
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 32)
  return cleaned || 'neon'
}

function rejectAllPending(acp: AcpHandle, err: Error): void {
  for (const [, entry] of acp.pending) {
    entry.cancelTimer?.()
    entry.reject(err)
  }
  acp.pending.clear()
}

async function sendAcpMessage(
  $: EngineInterface,
  acp: AcpHandle,
  msg: Record<string, unknown>,
): Promise<void> {
  if (acp.closed) throw new Error('ACP client is closed')
  await $.process.send({
    token: acp.token,
    text: `${JSON.stringify(msg)}\n`,
  })
}

async function acpRequest(
  $: EngineInterface,
  acp: AcpHandle,
  method: string,
  params: Record<string, unknown>,
  timeoutMs: number = HANDSHAKE_TIMEOUT_MS,
): Promise<unknown> {
  const id = acp.nextId++
  if (acp.closed) {
    throw new Error('ACP client is closed')
  }
  const responsePromise = new Promise<unknown>((resolve, reject) => {
    const timer = $.clock.after(timeoutMs, () => {
      const entry = acp.pending.get(id)
      if (!entry) return
      acp.pending.delete(id)
      entry.reject(new Error(`ACP ${method} timed out after ${Math.round(timeoutMs / 1000)}s`))
    })
    acp.pending.set(id, {
      resolve,
      reject,
      cancelTimer: () => timer.cancel(),
    })
  })
  try {
    await sendAcpMessage($, acp, { jsonrpc: '2.0', id, method, params })
  } catch (err) {
    const entry = acp.pending.get(id)
    if (entry) {
      acp.pending.delete(id)
      entry.cancelTimer?.()
      entry.reject(err instanceof Error ? err : new Error(String(err)))
    }
  }
  return responsePromise
}

async function isPlanMode($: EngineInterface): Promise<boolean> {
  try {
    return (await read($, engineMode)) === 'plan'
  } catch {
    return false
  }
}

async function closeAcp(
  $: EngineInterface,
  acp: AcpHandle,
  acpSessionId?: string,
): Promise<void> {
  if (acp.closed) return
  if (acpSessionId) {
    // Best-effort non-blocking cancel so a stalled stdin pipe never blocks teardown
    void sendAcpMessage($, acp, {
      jsonrpc: '2.0',
      method: 'session/cancel',
      params: { sessionId: acpSessionId },
    }).catch(() => {})
  }
  acp.closed = true
  rejectAllPending(acp, new Error('ACP client closed'))
  try {
    await $.process.close({ token: acp.token })
  } catch {
    // process may already have exited
  }
}

async function handlePermissionRequest(
  $: EngineInterface,
  session: NeonSession,
  acp: AcpHandle,
  reqId: number | string,
  req: AcpPermissionRequest,
): Promise<void> {
  let chosenOptionId: string | null = null
  try {
    const options = req.options ?? []
    if (options.length > 0) {
      const title = req.title ?? req.toolCall?.title ?? 'Antigravity action'
      const desc = req.description ? `\n${req.description}` : ''
      const question = `[${session.agentId}] ${title}${desc}`
      const answer = await $.ui.ask(
        question,
        options.map(o => o.name),
      )
      const matched = options.find(o => o.name === answer)
      chosenOptionId = matched?.optionId ?? null
    }
  } catch {
    chosenOptionId = null
  }
  const result = chosenOptionId
    ? { outcome: { outcome: 'selected', optionId: chosenOptionId } }
    : { outcome: { outcome: 'cancelled' } }
  try {
    await sendAcpMessage($, acp, { jsonrpc: '2.0', id: reqId, result })
  } catch {
    // process may have closed while waiting for answer
  }
}

function refreshUi($: EngineInterface, state: RuntimeState): void {
  const active = [...state.sessions.values()].filter(
    s => s.status === 'starting' || s.status === 'running',
  )
  if (active.length === 0) {
    $.ui.status(undefined)
  } else if (active.length === 1) {
    const only = active[0]!
    $.ui.status(`neon: ${(only.name ?? only.description).slice(0, 36)}`)
  } else {
    $.ui.status(`neon: ${active.length} running`)
  }
  $.ui.invalidate('ui.render')
}

function handleSessionUpdate(
  $: EngineInterface,
  state: RuntimeState,
  session: NeonSession,
  updateObj: AcpUpdate,
): void {
  const kind = updateObj.sessionUpdate
  if (
    kind === 'agent_message_chunk' &&
    updateObj.content?.type === 'text' &&
    updateObj.content.text
  ) {
    session.currentTurnText += updateObj.content.text
    session.logText += updateObj.content.text
    return
  }
  if (kind === 'tool_call') {
    const id =
      typeof updateObj.toolCallId === 'string'
        ? updateObj.toolCallId
        : `tc-${session.turnToolUseCount + 1}`
    if (!session.seenToolCalls.has(id)) {
      session.seenToolCalls.add(id)
      session.turnToolUseCount += 1
      const title = typeof updateObj.title === 'string' ? updateObj.title : 'tool'
      session.logText += `\n[tool] ${title}\n`
      refreshUi($, state)
    }
  }
}

function handleAcpLine(
  $: EngineInterface,
  state: RuntimeState,
  session: NeonSession,
  acp: AcpHandle,
  line: string,
): void {
  let msg: JsonRpcMessage
  try {
    msg = JSON.parse(line) as JsonRpcMessage
  } catch {
    $.ui.log(`non-JSON line from agy acp: ${line.slice(0, 200)}`, { to: 'debug' })
    return
  }

  if (msg.id !== undefined && msg.method === undefined) {
    const entry = acp.pending.get(msg.id)
    if (!entry) return
    acp.pending.delete(msg.id)
    entry.cancelTimer?.()
    if (msg.error) {
      entry.reject(
        new Error(`ACP error ${msg.error.code ?? ''}: ${msg.error.message ?? 'unknown error'}`),
      )
    } else {
      entry.resolve(msg.result)
    }
    return
  }

  if (msg.id === undefined && msg.method === 'session/update') {
    const updateObj = (msg.params?.update ?? {}) as AcpUpdate
    handleSessionUpdate($, state, session, updateObj)
    return
  }

  if (msg.id !== undefined && msg.method === 'session/request_permission') {
    const reqId = msg.id
    const req = (msg.params ?? {}) as AcpPermissionRequest
    void handlePermissionRequest($, session, acp, reqId, req)
    return
  }

  if (msg.id !== undefined && msg.method !== undefined) {
    void sendAcpMessage($, acp, {
      jsonrpc: '2.0',
      id: msg.id,
      error: { code: -32601, message: `Unsupported client method: ${msg.method}` },
    }).catch(() => {})
  }
}

async function readAcpLoop(
  $: EngineInterface,
  state: RuntimeState,
  session: NeonSession,
  acp: AcpHandle,
): Promise<void> {
  try {
    while (!acp.closed) {
      const piece = await $.process.read({ token: acp.token })
      if ('exit' in piece) {
        const code = piece.exit.code
        const sig = piece.exit.signal
        const tail = acp.stderrTail.trim()
        const detail = tail ? `: ${tail.slice(-400)}` : ''
        acp.closed = true
        rejectAllPending(
          acp,
          new Error(`agy acp exited (code=${String(code)}, signal=${String(sig)})${detail}`),
        )
        if (session.status === 'idle') {
          session.status = 'failed'
          session.pendingQueue.length = 0
          refreshUi($, state)
        }
        return
      }
      if (!('text' in piece)) continue
      if (piece.stream === 'stderr') {
        acp.stderrTail = (acp.stderrTail + piece.text).slice(-2000)
        continue
      }
      acp.stdoutBuffer += piece.text
      let nl = acp.stdoutBuffer.indexOf('\n')
      while (nl !== -1) {
        const line = acp.stdoutBuffer.slice(0, nl).trim()
        acp.stdoutBuffer = acp.stdoutBuffer.slice(nl + 1)
        if (line.length > 0) handleAcpLine($, state, session, acp, line)
        nl = acp.stdoutBuffer.indexOf('\n')
      }
    }
  } catch (err) {
    if (!acp.closed) {
      acp.closed = true
      rejectAllPending(acp, err instanceof Error ? err : new Error(String(err)))
      if (session.status === 'idle') {
        session.status = 'failed'
        session.pendingQueue.length = 0
        refreshUi($, state)
      }
    }
  }
}

async function flushLog($: EngineInterface, session: NeonSession): Promise<void> {
  try {
    await $.fs.write(session.outputFile, session.logText)
  } catch {
    // Best-effort log write
  }
}

async function resolveLogPath($: EngineInterface, agentId: string): Promise<string> {
  let baseDir = '/tmp/claude-antigravity'
  try {
    const env = await $.process.hookEnv()
    if (env.CLAUDE_PLUGIN_DATA) {
      baseDir = env.CLAUDE_PLUGIN_DATA
    }
  } catch {
    // Fall back to /tmp/claude-antigravity if hookEnv is unavailable
  }
  let sessionId = 'session'
  try {
    const id = await $.session.id()
    if (id) sessionId = sanitizeSlug(id)
  } catch {
    // Fall back to generic session folder
  }
  return `${baseDir}/logs/${sessionId}/${agentId}.log`
}

async function recordWorktree($: EngineInterface, wt: TrackedWorktree): Promise<void> {
  try {
    await update($, trackedWorktrees, prev => [
      ...prev.filter(item => item.path !== wt.path),
      { repoRoot: wt.repoRoot, path: wt.path, branch: wt.branch, baseHead: wt.baseHead },
    ])
  } catch {
    // Best-effort state persistence for reload recovery
  }
}

async function forgetWorktree($: EngineInterface, wtPath: string): Promise<void> {
  try {
    await update($, trackedWorktrees, prev => prev.filter(item => item.path !== wtPath))
  } catch {
    // Best-effort state cleanup
  }
}

async function deleteOwnedBranchIfUnmoved(
  $: EngineInterface,
  repoRoot: string,
  branch: string,
  baseHead: string,
): Promise<boolean> {
  try {
    const ref = await $.process.run(['git', 'rev-parse', '--verify', `refs/heads/${branch}`], {
      cwd: repoRoot,
    })
    if (ref.exitCode !== 0) {
      return true
    }
    if (ref.stdout.trim() !== baseHead) {
      return false
    }
    // Atomic conditional delete: fails if another process moved refs/heads/<branch> off baseHead
    const del = await $.process.run(
      ['git', 'update-ref', '-d', `refs/heads/${branch}`, baseHead],
      { cwd: repoRoot },
    )
    return del.exitCode === 0
  } catch {
    return false
  }
}

async function createWorktree(
  $: EngineInterface,
  cwd: string,
  label: string,
): Promise<{ worktree: WorktreeInfo; agentCwd: string } | { error: string }> {
  const top = await $.process.run(['git', 'rev-parse', '--show-toplevel'], { cwd })
  if (top.exitCode !== 0 || !top.stdout.trim()) {
    return { error: 'isolation: "worktree" requires a git repository.' }
  }
  const repoRoot = top.stdout.trim()

  const head = await $.process.run(['git', 'rev-parse', 'HEAD'], { cwd: repoRoot })
  if (head.exitCode !== 0 || !head.stdout.trim()) {
    return { error: 'isolation: "worktree" requires a git repository with at least one commit.' }
  }
  const baseHead = head.stdout.trim()

  const relSubdir = cwd.startsWith(`${repoRoot}/`) ? cwd.slice(repoRoot.length + 1) : ''
  const suffix = Math.random().toString(36).slice(2, 8)
  const slug = `${sanitizeSlug(label)}-${suffix}`
  const path = `${repoRoot}/.claude/worktrees/${slug}`
  const branch = `worktree-${slug}`

  // Check if branch already exists before we attempt creation so rollback never touches a pre-existing ref
  const existed = await $.process.run(['git', 'rev-parse', '--verify', `refs/heads/${branch}`], {
    cwd: repoRoot,
  })
  if (existed.exitCode === 0) {
    return { error: `worktree branch ${branch} already exists; retry.` }
  }

  const added = await $.process.run(['git', 'worktree', 'add', '-b', branch, path, baseHead], {
    cwd: repoRoot,
  })
  if (added.exitCode !== 0) {
    // Clean up any residual checkout (e.g. failed post-checkout hook) before rolling back branch
    await $.process.run(['git', 'worktree', 'remove', '--force', path], { cwd: repoRoot }).catch(
      () => {},
    )
    await deleteOwnedBranchIfUnmoved($, repoRoot, branch, baseHead)
    const detail = (added.stderr || added.stdout).trim()
    return { error: `git worktree add failed: ${detail || `exit ${added.exitCode}`}` }
  }

  let agentCwd = path
  if (relSubdir) {
    const candidate = `${path}/${relSubdir}`
    try {
      await $.fs.stat(candidate)
      agentCwd = candidate
    } catch {
      agentCwd = path
    }
  }

  const worktree: WorktreeInfo = { repoRoot, path, branch, baseHead, cleaned: false }
  await recordWorktree($, worktree)
  return { worktree, agentCwd }
}

async function inspectWorktree(
  $: EngineInterface,
  wt: TrackedWorktree,
): Promise<WorktreeStatus | undefined> {
  try {
    const rev = await $.process.run(['git', 'rev-list', '--count', `${wt.baseHead}..HEAD`], {
      cwd: wt.path,
    })
    if (rev.exitCode !== 0) return undefined
    const commits = Number.parseInt(rev.stdout.trim(), 10)
    if (!Number.isFinite(commits)) return undefined

    const st = await $.process.run(
      ['git', 'status', '--porcelain', '--untracked-files=all', '--ignored=matching'],
      { cwd: wt.path },
    )
    if (st.exitCode !== 0) return undefined
    const dirtyFiles = st.stdout
      .split('\n')
      .map(l => l.trim())
      .filter(l => l.length > 0).length

    return { commits, dirtyFiles }
  } catch {
    return undefined
  }
}

async function cleanupWorktreeIfUnchanged(
  $: EngineInterface,
  wt: WorktreeInfo,
): Promise<'removed' | 'kept' | 'already-cleaned'> {
  if (wt.cleaned) return 'already-cleaned'
  const status = await inspectWorktree($, wt)
  if (!status || status.commits > 0 || status.dirtyFiles > 0) {
    await forgetWorktree($, wt.path)
    return 'kept'
  }
  try {
    const removed = await $.process.run(['git', 'worktree', 'remove', wt.path], {
      cwd: wt.repoRoot,
    })
    if (removed.exitCode !== 0) {
      return 'kept'
    }
    const branchDeleted = await deleteOwnedBranchIfUnmoved($, wt.repoRoot, wt.branch, wt.baseHead)
    if (!branchDeleted) {
      return 'kept'
    }
    wt.cleaned = true
    await forgetWorktree($, wt.path)
    return 'removed'
  } catch {
    return 'kept'
  }
}

async function sweepOrphanedWorktrees($: EngineInterface): Promise<void> {
  let prev: TrackedWorktree[]
  try {
    prev = await read($, trackedWorktrees)
  } catch {
    return
  }
  for (const item of prev) {
    const wt: WorktreeInfo = { ...item, cleaned: false }
    await cleanupWorktreeIfUnchanged($, wt)
  }
}

function formatNotification(
  session: NeonSession,
  status: 'completed' | 'failed' | 'stopped',
  durationMs: number,
  body: string,
  usage?: AcpPromptUsage,
): string {
  const lines = [
    '<task-notification>',
    `<task-id>${session.agentId}</task-id>`,
    ...(session.toolUseId ? [`<tool-use-id>${session.toolUseId}</tool-use-id>`] : []),
    `<output-file>${session.outputFile}</output-file>`,
    `<status>${status}</status>`,
    `<summary>Agent "${session.description}" ${status}</summary>`,
    `<result>${body.trim() || '(no text output)'}</result>`,
    `<usage><subagent_tokens>${usage?.totalTokens ?? 0}</subagent_tokens><tool_uses>${session.turnToolUseCount}</tool_uses><duration_ms>${durationMs}</duration_ms></usage>`,
  ]
  if (session.worktree && !session.worktree.cleaned) {
    lines.push(
      `<worktree><worktreePath>${session.worktree.path}</worktreePath><worktreeBranch>${session.worktree.branch}</worktreeBranch></worktree>`,
    )
  }
  lines.push('</task-notification>')
  return lines.join('\n')
}

async function runTurn(
  $: EngineInterface,
  state: RuntimeState,
  session: NeonSession,
  promptText: string,
  epoch: number,
): Promise<void> {
  const startedAt = Date.now()
  session.turnCount += 1
  session.turnToolUseCount = 0
  session.status = 'running'
  session.currentTurnText = ''
  session.logText += `\n=== Turn ${session.turnCount} (${session.modelId}) ===\n`
  refreshUi($, state)

  try {
    if (await isPlanMode($)) {
      throw new Error(
        'Cannot run antigravity:neon turn while Claude Code is in Plan mode (agy acp runs with --dangerously-skip-permissions).',
      )
    }
    if (!session.acp || !session.acpSessionId) {
      throw new Error('ACP session is not initialized')
    }
    const res = (await acpRequest(
      $,
      session.acp,
      'session/prompt',
      {
        sessionId: session.acpSessionId,
        prompt: [{ type: 'text', text: promptText }],
      },
      PROMPT_TIMEOUT_MS,
    )) as AcpPromptResult
    const durationMs = Date.now() - startedAt
    const stopReason = res?.stopReason ?? 'end_turn'
    session.logText += `\n--- End turn ${session.turnCount} (${stopReason}, ${durationMs}ms) ---\n`
    await flushLog($, session)

    if (isStopped(session) || state.epoch !== epoch) {
      refreshUi($, state)
      return
    }

    let notifyStatus: 'completed' | 'failed' | 'stopped' = 'completed'
    let body = session.currentTurnText
    if (stopReason === 'cancelled') {
      notifyStatus = 'stopped'
      body = body ? `[ACP stopReason: cancelled]\n${body}` : '[ACP stopReason: cancelled]'
    } else if (stopReason !== 'end_turn') {
      notifyStatus = 'failed'
      body = body ? `[ACP stopReason: ${stopReason}]\n${body}` : `[ACP stopReason: ${stopReason}]`
    }

    session.status = 'idle'
    refreshUi($, state)
    $.ui.toast(
      `neon ${notifyStatus}: ${session.name ?? session.description} (${Math.round(durationMs / 1000)}s)`,
    )

    state.outbox.push({
      agentId: session.agentId,
      outputFile: session.outputFile,
      text: formatNotification(session, notifyStatus, durationMs, body, res?.usage),
    })
  } catch (err) {
    const durationMs = Date.now() - startedAt
    if (session.acp) {
      await closeAcp($, session.acp, session.acpSessionId)
    }
    if (isStopped(session) || state.epoch !== epoch) {
      refreshUi($, state)
      return
    }
    const message = err instanceof Error ? err.message : String(err)
    session.status = 'failed'
    session.pendingQueue.length = 0
    session.logText += `\n[error] ${message}\n`
    await flushLog($, session)
    refreshUi($, state)
    $.ui.toast(`neon failed: ${session.name ?? session.description}`)

    state.outbox.push({
      agentId: session.agentId,
      outputFile: session.outputFile,
      text: formatNotification(session, 'failed', durationMs, `Error: ${message}`),
    })
  } finally {
    session.inFlight = false
  }
}

async function launchSession(
  $: EngineInterface,
  state: RuntimeState,
  session: NeonSession,
  initialPrompt: string,
  epoch: number,
): Promise<void> {
  const startedAt = Date.now()
  try {
    if (await isPlanMode($)) {
      throw new Error(
        'Cannot launch antigravity:neon while Claude Code is in Plan mode (agy acp runs with --dangerously-skip-permissions).',
      )
    }
    const { token } = await $.process.open({
      argv: ['agy', 'acp', '--dangerously-skip-permissions'],
      cwd: session.cwd,
      env: { AGY_CLI_AUTO_COMPACT_OVERRIDE: NEON_AUTO_COMPACT_OVERRIDE },
    })

    if (isStopped(session) || state.epoch !== epoch) {
      await $.process.close({ token }).catch(() => {})
      if (session.worktree) {
        await cleanupWorktreeIfUnchanged($, session.worktree)
      }
      refreshUi($, state)
      return
    }

    const acp: AcpHandle = {
      token,
      nextId: 1,
      pending: new Map(),
      closed: false,
      stderrTail: '',
      stdoutBuffer: '',
    }
    session.acp = acp
    void readAcpLoop($, state, session, acp)

    await acpRequest($, acp, 'initialize', {
      protocolVersion: 1,
      clientInfo: { name: 'claude-code-antigravity-mod', version: '0.1.0' },
      clientCapabilities: {},
    })

    const created = (await acpRequest($, acp, 'session/new', {
      cwd: session.cwd,
      mcpServers: [],
    })) as {
      sessionId?: string
      models?: { currentModelId?: string }
    }
    if (!created?.sessionId) {
      throw new Error('ACP session/new returned no sessionId')
    }
    session.acpSessionId = created.sessionId

    if (created.models?.currentModelId !== session.modelId) {
      await acpRequest($, acp, 'session/set_model', {
        sessionId: created.sessionId,
        modelId: session.modelId,
      })
    }

    if (isStopped(session) || state.epoch !== epoch) {
      await closeAcp($, acp, created.sessionId)
      if (session.worktree) {
        await cleanupWorktreeIfUnchanged($, session.worktree)
      }
      refreshUi($, state)
      return
    }

    await runTurn($, state, session, initialPrompt, epoch)
  } catch (err) {
    if (session.acp) {
      await closeAcp($, session.acp, session.acpSessionId)
    }
    if (isStopped(session) || state.epoch !== epoch) {
      refreshUi($, state)
      return
    }
    const durationMs = Date.now() - startedAt
    const message = err instanceof Error ? err.message : String(err)
    session.status = 'failed'
    session.pendingQueue.length = 0
    session.logText += `\n[launch error] ${message}\n`
    if (session.worktree) {
      await cleanupWorktreeIfUnchanged($, session.worktree)
    }
    await flushLog($, session)
    refreshUi($, state)
    $.ui.toast(`neon failed to start: ${session.name ?? session.description}`)

    state.outbox.push({
      agentId: session.agentId,
      outputFile: session.outputFile,
      text: formatNotification(session, 'failed', durationMs, `Launch error: ${message}`),
    })
  } finally {
    session.inFlight = false
  }
}

function drainQueues(
  $: EngineInterface,
  state: RuntimeState,
  mainState: MainSessionState,
): void {
  const epoch = state.epoch
  drainMainRequeueOutbox($, mainState)
  for (const item of state.launchQueue.splice(0)) {
    if (item.epoch !== epoch || isStopped(item.session) || item.session.inFlight) continue
    item.session.inFlight = true
    void launchSession($, state, item.session, item.prompt, epoch)
  }

  for (const session of state.sessions.values()) {
    if (session.status !== 'idle' || session.inFlight || session.pendingQueue.length === 0) {
      continue
    }
    const nextPrompt = session.pendingQueue.shift()
    if (nextPrompt === undefined) continue
    session.inFlight = true
    session.status = 'running'
    void runTurn($, state, session, nextPrompt, epoch)
  }

  for (const item of state.outbox.splice(0)) {
    void $.prompt.submit({ text: item.text, wait: false }).then(
      entered => {
        if (entered && typeof entered === 'object' && 'drop' in entered && entered.drop) {
          $.ui.log(
            `antigravity:neon notification for ${item.agentId} dropped (${String(entered.drop)}); full log at ${item.outputFile}`,
            { to: 'debug' },
          )
          $.ui.toast(
            `neon ${item.agentId} result dropped (${String(entered.drop)}); see ${item.outputFile}`,
          )
        }
      },
      err => {
        const msg = err instanceof Error ? err.message : String(err)
        $.ui.log(
          `antigravity:neon failed to deliver notification for ${item.agentId}: ${msg}; log at ${item.outputFile}`,
          { to: 'debug' },
        )
        $.ui.toast(`neon ${item.agentId} delivery failed; see ${item.outputFile}`)
      },
    )
  }
}

function findSession(state: RuntimeState, key: string | undefined): NeonSession | undefined {
  if (!key) return undefined
  const direct = state.sessions.get(key)
  if (direct) return direct
  for (const s of state.sessions.values()) {
    if (s.name && s.name === key && isLiveStatus(s.status)) return s
  }
  return undefined
}

async function hasNativeAgentNamed($: EngineInterface, name: string): Promise<boolean> {
  try {
    const agents = await $.agent.list()
    return agents.some(a => a.name === name || a.id === name)
  } catch {
    return false
  }
}

export const register: Register = on => {
  const mainState = createMainSessionState()
  const state: RuntimeState = {
    registeredAgentName: 'antigravity:neon',
    isInteractive: true,
    epoch: 0,
    loadNonce: Math.random().toString(36).slice(2, 8),
    seq: 0,
    sessions: new Map(),
    launchQueue: [],
    outbox: [],
    tickerStarted: false,
  }

  registerMainSession(on, mainState)

  on('session.start', async ($, e, next) => {
    state.isInteractive = e.isInteractive
    const started = await next(e)
    await initMainSessionOnStart($, mainState, e.isInteractive)
    try {
      const reg = await $.agent.register({
        name: 'neon',
        description: NEON_DESCRIPTION,
        prompt:
          'Placeholder definition for Gemini 4 Neon via Antigravity ACP; calls are intercepted at Agent tool.run.',
      })
      state.registeredAgentName = reg.agent
    } catch (err) {
      $.ui.log(
        `failed to register neon agent: ${err instanceof Error ? err.message : String(err)}`,
        { to: 'debug' },
      )
    }
    void sweepOrphanedWorktrees($)
    if (!state.tickerStarted) {
      state.tickerStarted = true
      $.clock.every(TICK_MS, () => drainQueues($, state, mainState))
    }
    return started
  })

  on('agent.spawn', ($, e, next) => {
    if (e.subagentType === state.registeredAgentName || e.subagentType === 'neon') {
      return {
        deny: `${state.registeredAgentName} can only be launched through the Agent tool (not Workflow agent() or direct agent.spawn).`,
      }
    }
    return next(e)
  })

  on('tool.run', { tool: 'Agent' }, async ($, e, next) => {
    if (e.subagent_type !== state.registeredAgentName && e.subagent_type !== 'neon') {
      return next(e)
    }
    if (!state.isInteractive) {
      return {
        deny: `${state.registeredAgentName} requires an interactive session (headless -p exits before background ACP turns finish).`,
      }
    }
    if (e.agentId !== undefined) {
      return {
        deny: `${state.registeredAgentName} can only be spawned from the main conversation (completions deliver to main, not nested subagents).`,
      }
    }
    if (await isPlanMode($)) {
      return {
        deny: `${state.registeredAgentName} runs agy acp with --dangerously-skip-permissions and cannot run while Claude Code is in Plan mode.`,
      }
    }
    if (e.isolation === 'remote') {
      return {
        deny: `${state.registeredAgentName} runs locally via agy acp and does not support isolation: "remote".`,
      }
    }
    if (e.name) {
      if (RESERVED_NAMES.has(e.name)) {
        return {
          deny: `${state.registeredAgentName}: "${e.name}" is a reserved recipient name; choose another name.`,
        }
      }
      if (findSession(state, e.name) || (await hasNativeAgentNamed($, e.name))) {
        return {
          deny: `${state.registeredAgentName}: an agent named "${e.name}" already exists; choose another name or stop it first.`,
        }
      }
    }

    const agentId = `agy-neon-${state.loadNonce}-${++state.seq}`
    const modelId = resolveNeonModelId(e.effort)
    const sessionCwd = await $.session.cwd()
    let agentCwd = sessionCwd
    let worktree: WorktreeInfo | undefined

    if (e.isolation === 'worktree') {
      const created = await createWorktree($, sessionCwd, e.name ?? agentId)
      if ('error' in created) {
        return { deny: `${state.registeredAgentName}: ${created.error}` }
      }
      worktree = created.worktree
      agentCwd = created.agentCwd
    }

    const outputFile = await resolveLogPath($, agentId)
    const wtHeader = worktree
      ? `# worktree: ${worktree.path} (branch ${worktree.branch})\n`
      : ''

    const session: NeonSession = {
      agentId,
      toolUseId: e.tool_use_id,
      name: e.name,
      description: e.description,
      modelId,
      cwd: agentCwd,
      outputFile,
      worktree,
      status: 'starting',
      inFlight: false,
      turnCount: 0,
      turnToolUseCount: 0,
      seenToolCalls: new Set(),
      currentTurnText: '',
      logText: `# ${agentId} (${modelId})\n# description: ${e.description}\n# cwd: ${agentCwd}\n${wtHeader}`,
      pendingQueue: [],
    }
    state.sessions.set(agentId, session)
    refreshUi($, state)
    $.ui.toast(`spawned ${modelId}: ${e.name ?? e.description}`)
    void flushLog($, session)
    state.launchQueue.push({ epoch: state.epoch, session, prompt: e.prompt })

    return {
      result: {
        status: 'async_launched',
        isAsync: true,
        agentId,
        description: e.description,
        resolvedModel: modelId,
        prompt: e.prompt,
        outputFile,
        canReadOutputFile: true,
      },
    }
  }).catch(($, e, next) =>
    next.called ? next(e) : { deny: `${$.plugin.name}: failed to spawn neon agent.` },
  )

  on('tool.run', { tool: 'SendMessage' }, async ($, e, next) => {
    if (e.agentId !== undefined) {
      return next(e)
    }
    const to = typeof e.to === 'string' ? e.to : undefined
    const session = findSession(state, to)
    if (!session) {
      return next(e)
    }

    if (await isPlanMode($)) {
      return {
        deny: `${session.agentId} cannot run a follow-up turn while Claude Code is in Plan mode.`,
      }
    }

    if (session.status === 'stopped' || session.status === 'failed') {
      return {
        deny: `${session.agentId} is ${session.status} and cannot accept follow-up messages.`,
      }
    }

    if (session.status === 'idle' && (!session.acp || session.acp.closed)) {
      return {
        deny: `${session.agentId} has no active ACP connection and cannot accept follow-up messages.`,
      }
    }

    const isBusy =
      session.status === 'starting' ||
      session.status === 'running' ||
      session.inFlight ||
      session.pendingQueue.length > 0
    session.pendingQueue.push(e.message)

    return {
      result: {
        status: isBusy ? 'queued' : 'sent',
        to: session.agentId,
        message: isBusy
          ? `Queued follow-up message for ${session.agentId}; it will run when the active turn finishes.`
          : `Delivered follow-up prompt to ${session.agentId} (${session.modelId}); result will arrive in a notification when finished.`,
      },
    }
  }).catch(($, e, next) =>
    next.called ? next(e) : { deny: `${$.plugin.name}: failed to deliver message to neon agent.` },
  )

  on('tool.run', { tool: 'TaskStop' }, async ($, e, next) => {
    if (e.agentId !== undefined) {
      return next(e)
    }
    const target = e.task_id ?? e.shell_id
    const session = findSession(state, target)
    if (!session) {
      return next(e)
    }

    session.status = 'stopped'
    session.pendingQueue.length = 0
    if (session.acp) {
      await closeAcp($, session.acp, session.acpSessionId)
    }
    await flushLog($, session)
    let worktreeNote = ''
    if (session.worktree) {
      const outcome = await cleanupWorktreeIfUnchanged($, session.worktree)
      worktreeNote =
        outcome === 'removed'
          ? ` (removed unchanged worktree ${session.worktree.path})`
          : ` (kept modified worktree ${session.worktree.path} on branch ${session.worktree.branch})`
    }
    refreshUi($, state)
    $.ui.toast(`stopped ${session.name ?? session.agentId}`)

    return {
      result: {
        message: `Stopped ${state.registeredAgentName} ACP session ${session.agentId}${worktreeNote}`,
        task_id: session.agentId,
        task_type: state.registeredAgentName,
        command: session.description,
      },
    }
  }).catch(($, e, next) =>
    next.called ? next(e) : { deny: `${$.plugin.name}: failed to stop neon agent.` },
  )

  on('ui.render', { component: 'AbovePrompt' }, ($, e, next) => {
    if (e.props.hasSurvey) {
      return next(e)
    }
    const mainStatus = formatMainTurnStatus(mainState)
    const active = [...state.sessions.values()].filter(
      s => s.status === 'starting' || s.status === 'running',
    )
    if (!mainStatus && active.length === 0) {
      return next(e)
    }

    const { Box, Text } = $.ui.resolve(e)
    const parts: string[] = []
    if (mainStatus) parts.push(mainStatus)
    for (const s of active) {
      const label = s.name ?? s.description.slice(0, 28)
      const detail =
        s.status === 'starting'
          ? 'starting'
          : s.turnToolUseCount > 0
            ? `${s.turnToolUseCount} ${s.turnToolUseCount === 1 ? 'tool' : 'tools'}`
            : 'running'
      parts.push(`${label} (${detail})`)
    }
    const total = (mainStatus ? 1 : 0) + active.length

    return (
      <Box>
        <Text bold>{`● ${total} neon running:`}</Text>
        <Text dimColor>{` ${parts.join(', ')}`}</Text>
      </Box>
    )
  })

  on('session.end', async ($, e, next) => {
    state.epoch += 1
    await shutdownMainSession($, mainState)
    state.launchQueue.length = 0
    state.outbox.length = 0
    const closures: Promise<void>[] = []
    for (const session of state.sessions.values()) {
      session.status = 'stopped'
      session.pendingQueue.length = 0
      if (session.acp) {
        closures.push(closeAcp($, session.acp, session.acpSessionId))
      }
    }
    await Promise.allSettled(closures)
    const cleanups: Promise<unknown>[] = []
    for (const session of state.sessions.values()) {
      if (session.worktree) {
        cleanups.push(cleanupWorktreeIfUnchanged($, session.worktree))
      }
    }
    await Promise.allSettled(cleanups)
    state.sessions.clear()
    refreshUi($, state)
    return next(e)
  })
}
