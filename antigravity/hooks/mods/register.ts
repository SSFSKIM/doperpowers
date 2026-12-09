import type { Child, EngineInterface, Register } from 'claude-code'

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

type WorktreeInfo = {
  repoRoot: string
  path: string
  branch: string
  baseHead: string
  cleaned: boolean
}

type WorktreeStatus = {
  commits: number
  dirtyFiles: number
}

type NeonSession = {
  agentId: string
  name?: string
  description: string
  modelId: string
  cwd: string
  outputFile: string
  worktree?: WorktreeInfo
  status: SessionStatus
  acp?: AcpHandle
  acpSessionId?: string
  turnCount: number
  toolUseCount: number
  seenToolCalls: Set<string>
  currentTurnText: string
  logText: string
  pendingQueue: string[]
}

type WorkItem =
  | { kind: 'launch'; session: NeonSession; prompt: string }
  | { kind: 'turn'; session: NeonSession; prompt: string }

type RuntimeState = {
  registeredAgentName: string
  seq: number
  sessions: Map<string, NeonSession>
  workQueue: WorkItem[]
  outbox: string[]
  tickerStarted: boolean
}

const NEON_DESCRIPTION =
  'Gemini 4 Neon coding agent running through unmodified Google Antigravity ACP (agy acp). ' +
  'Delegate standalone tasks (coding, debugging, research, review) for Antigravity to execute in its own agentic loop. ' +
  'Pass effort (low, medium, high, xhigh) to choose the Gemini 4 Neon thinking level; continue with SendMessage({ to: agentId | name }).'

const TICK_MS = 200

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

function rejectAllPending(acp: AcpHandle, err: Error): void {
  for (const [, entry] of acp.pending) {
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
): Promise<unknown> {
  const id = acp.nextId++
  if (acp.closed) {
    throw new Error('ACP client is closed')
  }
  const responsePromise = new Promise<unknown>((resolve, reject) => {
    acp.pending.set(id, { resolve, reject })
  })
  try {
    await sendAcpMessage($, acp, { jsonrpc: '2.0', id, method, params })
  } catch (err) {
    const entry = acp.pending.get(id)
    if (entry) {
      acp.pending.delete(id)
      entry.reject(err instanceof Error ? err : new Error(String(err)))
    }
  }
  return responsePromise
}

async function closeAcp(
  $: EngineInterface,
  acp: AcpHandle,
  acpSessionId?: string,
): Promise<void> {
  if (acp.closed) return
  if (acpSessionId) {
    try {
      await sendAcpMessage($, acp, {
        jsonrpc: '2.0',
        method: 'session/cancel',
        params: { sessionId: acpSessionId },
      })
    } catch {
      // best-effort cancel before closing
    }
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

function handleSessionUpdate(session: NeonSession, update: AcpUpdate): void {
  const kind = update.sessionUpdate
  if (kind === 'agent_message_chunk' && update.content?.type === 'text' && update.content.text) {
    session.currentTurnText += update.content.text
    session.logText += update.content.text
    return
  }
  if (kind === 'tool_call') {
    const id =
      typeof update.toolCallId === 'string'
        ? update.toolCallId
        : `tc-${session.toolUseCount + 1}`
    if (!session.seenToolCalls.has(id)) {
      session.seenToolCalls.add(id)
      session.toolUseCount += 1
      const title = typeof update.title === 'string' ? update.title : 'tool'
      session.logText += `\n[tool] ${title}\n`
    }
  }
}

function handleAcpLine(
  $: EngineInterface,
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
    const update = (msg.params?.update ?? {}) as AcpUpdate
    handleSessionUpdate(session, update)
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
        if (line.length > 0) handleAcpLine($, session, acp, line)
        nl = acp.stdoutBuffer.indexOf('\n')
      }
    }
  } catch (err) {
    if (!acp.closed) {
      acp.closed = true
      rejectAllPending(acp, err instanceof Error ? err : new Error(String(err)))
    }
  }
}

function updateStatusBar($: EngineInterface, state: RuntimeState): void {
  const active = [...state.sessions.values()].filter(
    s => s.status === 'starting' || s.status === 'running',
  )
  if (active.length === 0) {
    $.ui.status(undefined)
    return
  }
  if (active.length === 1) {
    $.ui.status(`neon: ${active[0]!.description.slice(0, 36)}`)
    return
  }
  $.ui.status(`neon: ${active.length} running`)
}

async function flushLog($: EngineInterface, session: NeonSession): Promise<void> {
  try {
    await $.fs.write(session.outputFile, session.logText)
  } catch {
    // Best-effort log write
  }
}

function sanitizeSlug(raw: string): string {
  const cleaned = raw
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 32)
  return cleaned || 'neon'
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

  const added = await $.process.run(['git', 'worktree', 'add', '-b', branch, path, 'HEAD'], {
    cwd: repoRoot,
  })
  if (added.exitCode !== 0) {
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

  return {
    worktree: { repoRoot, path, branch, baseHead, cleaned: false },
    agentCwd,
  }
}

async function inspectWorktree(
  $: EngineInterface,
  wt: WorktreeInfo,
): Promise<WorktreeStatus | undefined> {
  if (wt.cleaned) return undefined
  const rev = await $.process.run(['git', 'rev-list', '--count', `${wt.baseHead}..HEAD`], {
    cwd: wt.path,
  })
  if (rev.exitCode !== 0) return undefined
  const commits = Number.parseInt(rev.stdout.trim(), 10)
  if (!Number.isFinite(commits)) return undefined

  const st = await $.process.run(['git', 'status', '--porcelain'], { cwd: wt.path })
  if (st.exitCode !== 0) return undefined
  const dirtyFiles = st.stdout
    .split('\n')
    .map(l => l.trim())
    .filter(l => l.length > 0).length

  return { commits, dirtyFiles }
}

async function cleanupWorktreeIfUnchanged(
  $: EngineInterface,
  wt: WorktreeInfo,
): Promise<'removed' | 'kept' | 'already-cleaned'> {
  if (wt.cleaned) return 'already-cleaned'
  const status = await inspectWorktree($, wt)
  if (!status || status.commits > 0 || status.dirtyFiles > 0) {
    return 'kept'
  }
  const removed = await $.process.run(['git', 'worktree', 'remove', wt.path], {
    cwd: wt.repoRoot,
  })
  if (removed.exitCode !== 0) {
    return 'kept'
  }
  await $.process.run(['git', 'branch', '-d', wt.branch], { cwd: wt.repoRoot }).catch(() => {})
  wt.cleaned = true
  return 'removed'
}

function formatNotification(
  state: RuntimeState,
  session: NeonSession,
  status: 'completed' | 'failed' | 'stopped',
  durationMs: number,
  body: string,
  usage?: AcpPromptUsage,
  worktreeStatus?: WorktreeStatus,
): string {
  const worktreeLines: string[] = []
  if (session.worktree) {
    worktreeLines.push(`worktree_path: ${session.worktree.path}`)
    worktreeLines.push(`worktree_branch: ${session.worktree.branch}`)
    if (session.worktree.cleaned) {
      worktreeLines.push('worktree_status: removed (unchanged)')
    } else if (worktreeStatus) {
      const summary =
        worktreeStatus.commits === 0 && worktreeStatus.dirtyFiles === 0
          ? 'clean (kept while session is live; auto-removed on TaskStop/session.end if unchanged)'
          : `${worktreeStatus.commits} commits, ${worktreeStatus.dirtyFiles} uncommitted changes`
      worktreeLines.push(`worktree_status: ${summary}`)
    }
  }
  const lines = [
    '<neon-agent-notification>',
    `agent_id: ${session.agentId}`,
    ...(session.name ? [`name: ${session.name}`] : []),
    `subagent_type: ${state.registeredAgentName}`,
    `model: ${session.modelId}`,
    `description: ${session.description}`,
    `turn: ${session.turnCount}`,
    `status: ${status}`,
    `duration_ms: ${durationMs}`,
    `tool_uses: ${session.toolUseCount}`,
    ...(usage?.totalTokens !== undefined ? [`total_tokens: ${usage.totalTokens}`] : []),
    ...worktreeLines,
    `output_file: ${session.outputFile}`,
    '',
    body.trim() || '(no text output)',
    '</neon-agent-notification>',
  ]
  return lines.join('\n')
}

function isStopped(session: NeonSession): boolean {
  return session.status === 'stopped'
}

async function runTurn(
  $: EngineInterface,
  state: RuntimeState,
  session: NeonSession,
  promptText: string,
): Promise<void> {
  const startedAt = Date.now()
  session.turnCount += 1
  session.status = 'running'
  session.currentTurnText = ''
  session.logText += `\n=== Turn ${session.turnCount} (${session.modelId}) ===\n`
  updateStatusBar($, state)

  try {
    if (!session.acp || !session.acpSessionId) {
      throw new Error('ACP session is not initialized')
    }
    const res = (await acpRequest($, session.acp, 'session/prompt', {
      sessionId: session.acpSessionId,
      prompt: [{ type: 'text', text: promptText }],
    })) as AcpPromptResult
    const durationMs = Date.now() - startedAt
    session.logText += `\n--- End turn ${session.turnCount} (${res?.stopReason ?? 'end_turn'}, ${durationMs}ms) ---\n`
    await flushLog($, session)

    if (isStopped(session)) {
      updateStatusBar($, state)
      return
    }

    session.status = 'idle'
    updateStatusBar($, state)
    $.ui.toast(`neon finished: ${session.description} (${Math.round(durationMs / 1000)}s)`)

    const wtStatus = session.worktree ? await inspectWorktree($, session.worktree) : undefined

    state.outbox.push(
      formatNotification(
        state,
        session,
        'completed',
        durationMs,
        session.currentTurnText,
        res?.usage,
        wtStatus,
      ),
    )

    const nextQueued = session.pendingQueue.shift()
    if (nextQueued !== undefined && !isStopped(session)) {
      state.workQueue.push({ kind: 'turn', session, prompt: nextQueued })
    }
  } catch (err) {
    const durationMs = Date.now() - startedAt
    if (isStopped(session)) {
      updateStatusBar($, state)
      return
    }
    const message = err instanceof Error ? err.message : String(err)
    session.status = 'failed'
    session.logText += `\n[error] ${message}\n`
    await flushLog($, session)
    updateStatusBar($, state)
    $.ui.toast(`neon failed: ${session.description}`)

    const wtStatus = session.worktree ? await inspectWorktree($, session.worktree) : undefined

    state.outbox.push(
      formatNotification(
        state,
        session,
        'failed',
        durationMs,
        `Error: ${message}`,
        undefined,
        wtStatus,
      ),
    )
  }
}

async function launchSession(
  $: EngineInterface,
  state: RuntimeState,
  session: NeonSession,
  initialPrompt: string,
): Promise<void> {
  const startedAt = Date.now()
  try {
    const { token } = await $.process.open({
      argv: ['agy', 'acp', '--dangerously-skip-permissions'],
      cwd: session.cwd,
    })
    const acp: AcpHandle = {
      token,
      nextId: 1,
      pending: new Map(),
      closed: false,
      stderrTail: '',
      stdoutBuffer: '',
    }
    session.acp = acp
    void readAcpLoop($, session, acp)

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

    if (isStopped(session)) {
      await closeAcp($, acp, created.sessionId)
      if (session.worktree) {
        await cleanupWorktreeIfUnchanged($, session.worktree)
      }
      updateStatusBar($, state)
      return
    }

    await runTurn($, state, session, initialPrompt)
  } catch (err) {
    if (isStopped(session)) {
      updateStatusBar($, state)
      return
    }
    const durationMs = Date.now() - startedAt
    const message = err instanceof Error ? err.message : String(err)
    session.status = 'failed'
    session.logText += `\n[launch error] ${message}\n`
    if (session.worktree) {
      await cleanupWorktreeIfUnchanged($, session.worktree)
    }
    await flushLog($, session)
    updateStatusBar($, state)
    $.ui.toast(`neon failed to start: ${session.description}`)

    state.outbox.push(
      formatNotification(state, session, 'failed', durationMs, `Launch error: ${message}`),
    )
  }
}

function drainQueues($: EngineInterface, state: RuntimeState): void {
  for (const item of state.workQueue.splice(0)) {
    if (item.session.status === 'stopped') continue
    if (item.kind === 'launch') {
      void launchSession($, state, item.session, item.prompt)
    } else {
      void runTurn($, state, item.session, item.prompt)
    }
  }
  for (const text of state.outbox.splice(0)) {
    void $.prompt.submit({ text, wait: false }).catch(err => {
      $.ui.log(
        `antigravity:neon failed to deliver notification: ${err instanceof Error ? err.message : String(err)}`,
        { to: 'debug' },
      )
    })
  }
}

function findSession(state: RuntimeState, key: string | undefined): NeonSession | undefined {
  if (!key) return undefined
  const direct = state.sessions.get(key)
  if (direct) return direct
  for (const s of state.sessions.values()) {
    if (s.name && s.name === key) return s
  }
  return undefined
}

export const register: Register = on => {
  const state: RuntimeState = {
    registeredAgentName: 'antigravity:neon',
    seq: 0,
    sessions: new Map(),
    workQueue: [],
    outbox: [],
    tickerStarted: false,
  }

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    try {
      const reg = await $.agent.register({
        name: 'neon',
        description: NEON_DESCRIPTION,
        prompt:
          'Placeholder definition for Gemini 4 Neon via Antigravity ACP; calls are intercepted at Agent tool.call.',
      })
      state.registeredAgentName = reg.agent
    } catch (err) {
      $.ui.log(
        `failed to register neon agent: ${err instanceof Error ? err.message : String(err)}`,
        { to: 'debug' },
      )
    }
    if (!state.tickerStarted) {
      state.tickerStarted = true
      $.clock.every(TICK_MS, () => drainQueues($, state))
    }
    return started
  })

  on('tool.call', { tool: 'Agent' }, async ($, e, next) => {
    if (e.subagent_type !== state.registeredAgentName && e.subagent_type !== 'neon') {
      return next(e)
    }
    if (e.isolation === 'remote') {
      return {
        deny: `${state.registeredAgentName} runs locally via agy acp and does not support isolation: "remote".`,
      }
    }

    const agentId = `agy-neon-${++state.seq}`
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

    const outputFile = `/tmp/claude-neon-acp-${agentId}.log`
    const wtHeader = worktree
      ? `# worktree: ${worktree.path} (branch ${worktree.branch})\n`
      : ''

    const session: NeonSession = {
      agentId,
      name: e.name,
      description: e.description,
      modelId,
      cwd: agentCwd,
      outputFile,
      worktree,
      status: 'starting',
      turnCount: 0,
      toolUseCount: 0,
      seenToolCalls: new Set(),
      currentTurnText: '',
      logText: `# ${agentId} (${modelId})\n# description: ${e.description}\n# cwd: ${agentCwd}\n${wtHeader}`,
      pendingQueue: [],
    }
    state.sessions.set(agentId, session)
    updateStatusBar($, state)
    $.ui.toast(`spawned ${modelId}: ${e.description}`)
    void flushLog($, session)
    state.workQueue.push({ kind: 'launch', session, prompt: e.prompt })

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
  })

  on('tool.call', { tool: 'SendMessage' }, async ($, e, next) => {
    const to = typeof e.to === 'string' ? e.to : undefined
    const session = findSession(state, to)
    if (!session) {
      return next(e)
    }

    if (session.status === 'stopped' || session.status === 'failed') {
      return {
        deny: `${session.agentId} is ${session.status} and cannot accept follow-up messages.`,
      }
    }

    if (session.status === 'starting' || session.status === 'running') {
      session.pendingQueue.push(e.message)
      return {
        result: {
          status: 'queued',
          to: session.agentId,
          message: `Queued follow-up message for ${session.agentId}; it will run when the active turn finishes.`,
        },
      }
    }

    if (!session.acp) {
      return {
        deny: `${session.agentId} has no active ACP connection and cannot accept follow-up messages.`,
      }
    }

    state.workQueue.push({ kind: 'turn', session, prompt: e.message })
    return {
      result: {
        status: 'sent',
        to: session.agentId,
        message: `Delivered follow-up prompt to ${session.agentId} (${session.modelId}); result will arrive in a notification when finished.`,
      },
    }
  })

  on('tool.call', { tool: 'TaskStop' }, async ($, e, next) => {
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
    let worktreeNote = ''
    if (session.worktree) {
      const outcome = await cleanupWorktreeIfUnchanged($, session.worktree)
      worktreeNote =
        outcome === 'removed'
          ? ` (removed unchanged worktree ${session.worktree.path})`
          : ` (kept modified worktree ${session.worktree.path} on branch ${session.worktree.branch})`
    }
    updateStatusBar($, state)
    $.ui.toast(`stopped ${session.agentId}`)

    return {
      result: {
        message: `Stopped ${state.registeredAgentName} ACP session ${session.agentId}${worktreeNote}`,
        task_id: session.agentId,
        task_type: state.registeredAgentName,
        command: session.description,
      },
    }
  })

  on('session.end', async ($, e, next) => {
    const closures: Promise<void>[] = []
    for (const session of state.sessions.values()) {
      session.status = 'stopped'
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
    return next(e)
  })
}
