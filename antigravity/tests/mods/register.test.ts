import { describe, expect, test } from 'claude-code/testing'
import type { EngineInterface, On, ToolInfo, TurnStepChunk, TurnStepResult } from 'claude-code'
import { register, resolveNeonModelId } from '../../hooks/mods/register'
import {
  MAIN_NEON_MODEL_ID,
  buildHarnessCatalog,
  buildSystemPromptAppend,
  isNeonSubagentType,
  mapMcpCallToClaudeTool,
} from '../../hooks/mods/main-session'

type MockPiece =
  | { stream: 'stdout' | 'stderr'; text: string }
  | { exit: { code: number | null; signal: null } }

type Handler = (
  $: EngineInterface,
  e: Record<string, unknown>,
  next: ((e: Record<string, unknown>) => unknown) & { signal?: AbortSignal },
) => unknown

type Registration = { event: string; matcher: Record<string, unknown>; handler: Handler }

type MockAgent = {
  id: string
  type: string
  name?: string
  description?: string
}

type DriverPipe = {
  token: string
  cwd: string
  queue: MockPiece[]
  waiters: Array<(p: MockPiece) => void>
  sent: Record<string, unknown>[]
  closed: boolean
}

type HarnessOpts = {
  cwd?: string
  sessionId?: string
  engineMode?: string
  isInteractive?: boolean
  initialEnv?: Record<string, string>
  tools?: ToolInfo[]
  agents?: MockAgent[]
  messagesByAgent?: Record<string, Array<{ role: 'user' | 'assistant'; content: Record<string, unknown>[] }>>
  storedSessions?: Record<string, unknown>
  ancestors?: (req: { of: string; below?: string; names: readonly string[] }) => Array<{
    dir: string
    name: string
    content: string
    parts: Array<{ path: string; content: string }>
  }>
}

function makeUnifiedHarness(opts: HarnessOpts = {}) {
  const registrations: Registration[] = []
  const on = ((
    event: string,
    matcherOrHandler: Record<string, unknown> | Handler,
    maybeHandler?: Handler,
  ) => {
    const registration: Registration =
      typeof matcherOrHandler === 'function'
        ? { event, matcher: {}, handler: matcherOrHandler }
        : { event, matcher: matcherOrHandler, handler: maybeHandler! }
    registrations.push(registration)
    return { catch: () => undefined }
  }) as unknown as On

  register(on, {})

  const envMap = new Map<string, string>(Object.entries(opts.initialEnv ?? {}))
  const storeMap = new Map<string, { value: unknown }>(
    Object.entries(opts.storedSessions ?? {}).map(([k, v]) => [k, { value: v }]),
  )
  const registeredAgents: Array<Record<string, unknown>> = []
  const appendedRows: unknown[] = []
  const ancestorCalls: Array<{ of: string; below?: string; names: readonly string[] }> = []
  const pipes = new Map<string, DriverPipe>()
  const openedPipes: DriverPipe[] = []
  const modelCompletes: Array<Record<string, unknown>> = []

  let pipeSeq = 0
  let currentCwd = opts.cwd ?? '/repo'
  let currentEngineMode = opts.engineMode ?? 'auto'
  const sessionId = opts.sessionId ?? 'claude-sess-sub-1'
  const agents: MockAgent[] = [...(opts.agents ?? [])]
  const messagesByAgent = new Map<string, Array<{ role: 'user' | 'assistant'; content: Record<string, unknown>[] }>>(
    Object.entries(opts.messagesByAgent ?? { main: [] }),
  )
  let onPipeCommand: ((pipe: DriverPipe, cmd: Record<string, unknown>) => void) | null = null

  function pushEvent(pipe: DriverPipe, ev: Record<string, unknown>): void {
    const piece: MockPiece = { stream: 'stdout', text: `${JSON.stringify(ev)}\n` }
    const waiter = pipe.waiters.shift()
    if (waiter) waiter(piece)
    else pipe.queue.push(piece)
  }

  function closePipe(pipe: DriverPipe): void {
    if (pipe.closed) return
    pipe.closed = true
    const exitPiece: MockPiece = { exit: { code: 0, signal: null } }
    while (pipe.waiters.length > 0) {
      pipe.waiters.shift()!(exitPiece)
    }
    pipe.queue.push(exitPiece)
  }

  const tools: ToolInfo[] = opts.tools ?? [
    { name: 'Bash', description: 'Run shell commands', mcp: false },
    { name: 'Read', description: 'Read file', mcp: false },
    { name: 'Edit', description: 'Edit file', mcp: false },
    { name: 'Skill', description: 'Invoke skill', mcp: false },
    { name: 'Monitor', description: 'Watch output', mcp: false },
    { name: 'EnterPlanMode', description: 'Enter plan mode', mcp: false },
    { name: 'CronCreate', description: 'Create cron', mcp: false },
    { name: 'mcp__to-human__message', description: 'Send message to human', mcp: true },
    { name: 'mcp__sminos__AskUserQuestion', description: 'Ask human question', mcp: true },
    { name: 'mcp__doperpowers__compact', description: 'Compact session', mcp: true },
    { name: 'mcp__web__fetch', description: 'Fetch web page', mcp: true },
  ]

  const $ = {
    plugin: { name: 'antigravity', root: '/plugin/antigravity' },
    env: {
      get: async (k: string) => envMap.get(k),
      set: async (k: string, v: string) => {
        envMap.set(k, v)
      },
    },
    agent: {
      register: async (spec: Record<string, unknown>) => {
        registeredAgents.push(spec)
        return { agent: `antigravity:${String(spec.name)}`, dispose: async () => undefined }
      },
      list: async () => agents,
    },
    clock: {
      every: () => ({ cancel: () => undefined }),
      after: () => ({ cancel: () => undefined }),
    },
    state: {
      get: async (ref: { plugin: string; key: string }) => {
        if (ref.plugin === 'engine' && ref.key === 'mode') {
          return { isSet: true, value: currentEngineMode, version: 1 }
        }
        return { isSet: false, version: 0 }
      },
      set: async () => undefined,
    },
    store: {
      get: async (k: string) => storeMap.get(k) ?? { value: undefined },
      set: async (k: string, v: unknown) => {
        storeMap.set(k, { value: v })
        return { isSet: true, version: 1 }
      },
      delete: async (k: string) => {
        storeMap.delete(k)
      },
      keys: async () => [...storeMap.keys()],
    },
    tool: {
      list: async () => tools,
    },
    prompt: {
      compose: async () => ({ sections: [] }),
      submit: async () => ({}),
    },
    session: {
      id: async () => sessionId,
      cwd: async () => currentCwd,
      model: async () => 'claude-opus-5-5',
      messages: async (args?: { as?: string; agentId?: string }) => {
        const key = args?.agentId ?? 'main'
        return messagesByAgent.get(key) ?? []
      },
      append: async (row: unknown) => {
        appendedRows.push(row)
        return { appended: true }
      },
    },
    fs: {
      ancestors: async (req: { of: string; below?: string; names: readonly string[] }) => {
        ancestorCalls.push(req)
        return opts.ancestors ? opts.ancestors(req) : []
      },
    },
    model: {
      complete: async (req: Record<string, unknown>) => {
        modelCompletes.push(req)
        return { isAnswered: true, text: 'Claude summary' }
      },
    },
    process: {
      open: async (args: { argv: readonly string[]; cwd?: string }) => {
        const token = `pipe-${++pipeSeq}`
        const pipe: DriverPipe = {
          token,
          cwd: args.cwd ?? currentCwd,
          queue: [],
          waiters: [],
          sent: [],
          closed: false,
        }
        pipes.set(token, pipe)
        openedPipes.push(pipe)
        return { token, pid: 1000 + pipeSeq }
      },
      send: async (args: { token: string; text: string }) => {
        const pipe = pipes.get(args.token)
        if (!pipe || pipe.closed) throw new Error('pipe closed')
        for (const line of args.text.split('\n').filter(Boolean)) {
          const cmd = JSON.parse(line) as Record<string, unknown>
          pipe.sent.push(cmd)
          onPipeCommand?.(pipe, cmd)
        }
      },
      read: async (args: { token: string }) => {
        const pipe = pipes.get(args.token)
        if (!pipe) return { exit: { code: 0, signal: null } }
        if (pipe.queue.length > 0) return pipe.queue.shift()!
        return new Promise<MockPiece>(resolve => {
          pipe.waiters.push(resolve)
        })
      },
      close: async (args: { token: string }) => {
        const pipe = pipes.get(args.token)
        if (pipe) closePipe(pipe)
      },
    },
    ui: {
      invalidate: () => undefined,
      log: () => undefined,
      status: () => undefined,
      toast: () => undefined,
      resolve: () => ({
        Box: (p: Record<string, unknown>) => ({ type: 'Box', props: p }),
        Text: (p: Record<string, unknown>) => ({ type: 'Text', props: p }),
      }),
    },
  } as unknown as EngineInterface

  async function fire(
    event: string,
    payload: Record<string, unknown>,
    matcherFilter?: (m: Record<string, unknown>) => boolean,
    nextResult: unknown = undefined,
  ) {
    const matched = registrations.filter(r => r.event === event && (!matcherFilter || matcherFilter(r.matcher)))
    let passedThrough = false
    const next = Object.assign(
      async (e: Record<string, unknown>) => {
        passedThrough = true
        return nextResult ?? e
      },
      { signal: new AbortController().signal },
    )
    let result: unknown
    for (const r of matched) {
      result = await r.handler($, payload, next)
    }
    return { result, passedThrough }
  }

  async function runTurnStep(e: {
    turnId: string
    index: number
    model: string
    effort?: string
    messageCount: number
    agentId?: string
  }): Promise<{ chunks: TurnStepChunk[]; result: TurnStepResult; redirectedModel?: string }> {
    const reg = registrations.find(r => r.event === 'turn.step')!
    let redirectedModel: string | undefined
    const next = Object.assign(
      async function* (forwarded: Record<string, unknown>): AsyncGenerator<TurnStepChunk, TurnStepResult> {
        redirectedModel = String(forwarded.model)
        yield { kind: 'stop', stopReason: 'end_turn', usage: null }
        return {
          turnId: String(forwarded.turnId),
          index: Number(forwarded.index),
          answer: `claude:${redirectedModel}`,
          toolUses: [],
          stopReason: 'end_turn',
          usage: null,
        }
      },
      { signal: new AbortController().signal },
    )
    const gen = reg.handler($, e as Record<string, unknown>, next) as AsyncGenerator<TurnStepChunk, TurnStepResult>
    const chunks: TurnStepChunk[] = []
    while (true) {
      const step = await gen.next()
      if (step.done) return { chunks, result: step.value, redirectedModel }
      chunks.push(step.value)
    }
  }

  return {
    registeredAgents,
    appendedRows,
    ancestorCalls,
    openedPipes,
    storeMap,
    agents,
    messagesByAgent,
    modelCompletes,
    setCwd: (c: string) => {
      currentCwd = c
    },
    setEngineMode: (m: string) => {
      currentEngineMode = m
    },
    setPipeHandler: (fn: (pipe: DriverPipe, cmd: Record<string, unknown>) => void) => {
      onPipeCommand = fn
    },
    pushEvent,
    fire,
    runTurnStep,
  }
}

describe('antigravity:neon unified bridged subagent', () => {
  test('maps effort levels to Gemini 4 Neon model ids and identifies neon agent types', () => {
    expect(resolveNeonModelId('low')).toBe('gemini-4-neon-low')
    expect(resolveNeonModelId('medium')).toBe('gemini-4-neon-medium')
    expect(resolveNeonModelId('high')).toBe('gemini-4-neon-high')
    expect(resolveNeonModelId('xhigh')).toBe('gemini-4-neon-xhigh')
    expect(resolveNeonModelId('max')).toBe('gemini-4-neon-xhigh')
    expect(resolveNeonModelId(undefined)).toBe('gemini-4-neon-high')
    expect(isNeonSubagentType('antigravity:neon')).toBe(true)
    expect(isNeonSubagentType('neon')).toBe(true)
    expect(isNeonSubagentType('general-purpose')).toBe(false)
    expect(isNeonSubagentType(undefined)).toBe(false)
  })

  test('session.start registers antigravity:neon natively with model, effort, and disallowedTools, and prunes stale child store keys', async () => {
    const stored: Record<string, unknown> = { 'mainAcpSession:keep-main': { acpSessionId: 'main-1' } }
    for (let i = 0; i < 2060; i++) {
      stored[`mainAcpSession:old:agent:a-${i}`] = { acpSessionId: `old-${i}` }
    }
    const h = makeUnifiedHarness({ storedSessions: stored })
    await h.fire('session.start', { isInteractive: false })
    await Promise.resolve()
    await Promise.resolve()

    expect(h.registeredAgents.length).toBe(1)
    expect(h.registeredAgents[0]).toMatchObject({
      name: 'neon',
      model: MAIN_NEON_MODEL_ID,
      effort: 'high',
      disallowedTools: [
        'mcp__to-human__message',
        'mcp__sminos__AskUserQuestion',
        'mcp__doperpowers__AskUserQuestion',
        'mcp__doperpowers__compact',
      ],
    })
    // Main-session record is never pruned; oldest child records are trimmed
    expect(h.storeMap.has('mainAcpSession:keep-main')).toBe(true)
    expect(h.storeMap.size).toBeLessThan(2061)
  })

  test('buildHarnessCatalog(tools, true) withholds session-only tools from subagents while keeping claude_bash and allowed MCPs', () => {
    const cat = buildHarnessCatalog(
      [
        { name: 'Bash', description: 'Run shell', mcp: false },
        { name: 'Skill', description: 'Run skill', mcp: false },
        { name: 'EnterPlanMode', description: 'Enter plan', mcp: false },
        { name: 'CronCreate', description: 'Create cron', mcp: false },
        { name: 'ScheduleWakeup', description: 'Wake up', mcp: false },
        { name: 'PushNotification', description: 'Push', mcp: false },
        { name: 'mcp__to-human__message', description: 'Message human', mcp: true },
        { name: 'mcp__sminos__AskUserQuestion', description: 'Ask human', mcp: true },
        { name: 'mcp__doperpowers__compact', description: 'Compact', mcp: true },
        { name: 'mcp__web__fetch', description: 'Fetch web', mcp: true },
      ],
      true,
    )
    const names = cat.tools.map(t => t.name)
    expect(cat.hasToHumanMessage).toBe(false)
    expect(cat.askToolName).toBeNull()
    expect(names).toContain('claude_bash')
    expect(names).toContain('claude_skill')
    expect(names).toContain('mcp__web__fetch')
    for (const forbidden of [
      'claude_message',
      'claude_ask_user',
      'claude_enter_plan_mode',
      'claude_cron_create',
      'claude_schedule_wakeup',
      'claude_push_notification',
      'mcp__doperpowers__compact',
    ]) {
      expect(names).not.toContain(forbidden)
    }
  })

  test('antigravity:neon subagent runs through unified ACP bridge with claude_bash, CLAUDE.md, turn.start.text, tool.offer filtering, and retires driver on turn.complete', async () => {
    const h = makeUnifiedHarness({
      cwd: '/repo/.claude/worktrees/sub-1',
      agents: [{ id: 'agent-1', type: 'antigravity:neon', name: 'worker-1', description: 'Fix parser' }],
      messagesByAgent: { 'agent-1': [] },
    })
    await h.fire('session.start', { isInteractive: false })
    await h.fire('prompt.context', {}, undefined, {
      blocks: [{ name: 'claudeMd', text: 'Contents of /repo/CLAUDE.md:\n\nPROJECT INVARIANT: X' }],
    })
    // tool.offer withholds Monitor for this child only
    await h.fire('tool.offer', { tool: 'Monitor', for: 'list', agentId: 'agent-1' }, undefined, { isOffered: false })

    h.setPipeHandler((pipe, cmd) => {
      if (cmd.type === 'init') {
        h.pushEvent(pipe, { type: 'ready', sessionId: 'acp-child-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushEvent(pipe, { type: 'prompt_active', turnSeq })
        h.pushEvent(pipe, { type: 'agy_tool_start', turnSeq, toolCallId: 'r1', title: 'File parser.ts', paths: ['/repo/.claude/worktrees/sub-1/parser.ts'] })
        h.pushEvent(pipe, { type: 'agy_tool_update', turnSeq, toolCallId: 'r1', title: 'File parser.ts', status: 'completed', output: 'raw' })
        h.pushEvent(pipe, {
          type: 'mcp_tool_calls',
          turnSeq,
          calls: [{ callId: 'b1', name: 'claude_bash', arguments: { command: 'echo CHILD_OK' } }],
        })
      } else if (cmd.type === 'mcp_tool_result') {
        h.pushEvent(pipe, { type: 'text', turnSeq: 1, text: 'Parser fixed.' })
        h.pushEvent(pipe, { type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })

    // Step 0: child assignment arrives via turn.start.text while api messages are still empty
    await h.fire('turn.start', { turnId: 'ct1', agentId: 'agent-1', text: 'Fix the parser bug in parser.ts' })
    const s0 = await h.runTurnStep({
      turnId: 'ct1',
      index: 0,
      model: MAIN_NEON_MODEL_ID,
      effort: 'xhigh',
      messageCount: 1,
      agentId: 'agent-1',
    })
    expect(s0.result.stopReason).toBe('tool_use')
    expect(s0.result.toolUses).toEqual([{ name: 'Bash', input: { command: 'echo CHILD_OK' } }])

    const pipe = h.openedPipes[0]!
    expect(pipe.cwd).toBe('/repo/.claude/worktrees/sub-1')
    const initCmd = pipe.sent.find(c => c.type === 'init')!
    expect(initCmd.modelId).toBe('gemini-4-neon-xhigh')
    expect(String(initCmd.systemPromptAppend)).toContain('Claude Code subagent (antigravity:neon)')
    expect(String(initCmd.systemPromptAppend)).toContain('PROJECT INVARIANT: X')
    const offeredNames = (initCmd.tools as Array<{ name: string }>).map(t => t.name)
    expect(offeredNames).toContain('claude_bash')
    expect(offeredNames).toContain('mcp__web__fetch')
    expect(offeredNames).not.toContain('claude_monitor')
    expect(offeredNames).not.toContain('claude_message')
    expect(offeredNames).not.toContain('claude_ask_user')

    const promptCmd = pipe.sent.find(c => c.type === 'prompt')!
    expect(JSON.stringify(promptCmd.prompt)).toContain('Fix the parser bug in parser.ts')

    // Step 1: Claude runs Bash and feeds tool_result back
    const toolChunk = s0.chunks.find(c => c.kind === 'tool')
    const toolUseId = toolChunk && toolChunk.kind === 'tool' ? toolChunk.id : ''
    h.messagesByAgent.set('agent-1', [
      { role: 'user', content: [{ type: 'text', text: 'Fix the parser bug in parser.ts' }] },
      { role: 'assistant', content: [{ type: 'tool_use', id: toolUseId, name: 'Bash', input: { command: 'echo CHILD_OK' } }] },
      { role: 'user', content: [{ type: 'tool_result', tool_use_id: toolUseId, content: 'CHILD_OK', is_error: false }] },
    ])
    const s1 = await h.runTurnStep({
      turnId: 'ct1',
      index: 1,
      model: MAIN_NEON_MODEL_ID,
      effort: 'xhigh',
      messageCount: 3,
      agentId: 'agent-1',
    })
    // Subagent returns plain text directly to caller — NEVER synthesizes mcp__to-human__message
    expect(s1.result.stopReason).toBe('end_turn')
    expect(s1.result.answer).toBe('Parser fixed.')
    expect(s1.result.toolUses).toEqual([])
    // Subagent file calls must NOT pollute the main conversation transcript
    expect(h.appendedRows).toEqual([])

    h.messagesByAgent.get('agent-1')!.push({ role: 'assistant', content: [{ type: 'text', text: 'Parser fixed.' }] })
    await h.fire('turn.complete', { turnId: 'ct1', agentId: 'agent-1', reason: 'answer' })

    // Idle child driver is retired and its ACP session is persisted under the child's store key
    expect(pipe.closed).toBe(true)
    expect(h.storeMap.get('mainAcpSession:claude-sess-sub-1:agent:agent-1')?.value).toMatchObject({
      acpSessionId: 'acp-child-1',
      cwd: '/repo/.claude/worktrees/sub-1',
      syncedMsgCount: 4,
    })
  })

  test('SendMessage follow-up resumes the child ACP session with updated effort, and queued turn before turn.complete detaches old loop', async () => {
    const h = makeUnifiedHarness({
      agents: [{ id: 'agent-2', type: 'antigravity:neon', name: 'worker-2', description: 'Research' }],
      messagesByAgent: { 'agent-2': [{ role: 'user', content: [{ type: 'text', text: 'Step 1' }] }] },
    })
    await h.fire('session.start', { isInteractive: true })
    h.setPipeHandler((pipe, cmd) => {
      if (cmd.type === 'init') {
        h.pushEvent(pipe, {
          type: 'ready',
          sessionId: String(cmd.resumeSessionId ?? 'acp-child-2'),
          resumed: Boolean(cmd.resumeSessionId),
        })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushEvent(pipe, { type: 'text', turnSeq, text: 'OK' })
        h.pushEvent(pipe, { type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })

    // Turn 1 at medium effort
    await h.fire('turn.start', { turnId: 't1', agentId: 'agent-2', text: 'Step 1' })
    await h.runTurnStep({ turnId: 't1', index: 0, model: MAIN_NEON_MODEL_ID, effort: 'medium', messageCount: 1, agentId: 'agent-2' })
    h.messagesByAgent.get('agent-2')!.push({ role: 'assistant', content: [{ type: 'text', text: 'OK' }] })
    await h.fire('turn.complete', { turnId: 't1', agentId: 'agent-2', reason: 'answer' })

    // Turn 2 (SendMessage follow-up) at low effort resumes acp-child-2
    await h.fire('turn.start', { turnId: 't2', agentId: 'agent-2', text: 'Follow-up step 2' })
    await h.runTurnStep({ turnId: 't2', index: 0, model: MAIN_NEON_MODEL_ID, effort: 'low', messageCount: 3, agentId: 'agent-2' })
    const pipe2 = h.openedPipes[1]!
    const init2 = pipe2.sent.find(c => c.type === 'init')!
    expect(init2.resumeSessionId).toBe('acp-child-2')
    expect(init2.modelId).toBe('gemini-4-neon-low')
    const prompt2 = pipe2.sent.find(c => c.type === 'prompt')!
    expect(JSON.stringify(prompt2.prompt)).toContain('Follow-up step 2')

    // Simulate a queued Turn 3 starting BEFORE Turn 2's turn.complete fires (with Turn 2 still paused)
    h.setPipeHandler((pipe, cmd) => {
      if (cmd.type === 'init') {
        h.pushEvent(pipe, { type: 'ready', sessionId: 'acp-child-2', resumed: true })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        if (pipe === pipe2) {
          h.pushEvent(pipe, { type: 'mcp_tool_calls', turnSeq, calls: [{ callId: 'm1', name: 'claude_bash', arguments: { command: 'sleep 1' } }] })
        } else {
          h.pushEvent(pipe, { type: 'text', turnSeq, text: 'Turn 3 ok' })
          h.pushEvent(pipe, { type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
        }
      }
    })
    await h.fire('turn.complete', { turnId: 't2', agentId: 'agent-2', reason: 'answer' })
    // Start a paused Turn 2b, then start Turn 3 before Turn 2b's turn.complete arrives
    await h.fire('turn.start', { turnId: 't2b', agentId: 'agent-2', text: 'Run cmd' })
    const pipe2bIdx = h.openedPipes.length
    h.setPipeHandler((pipe, cmd) => {
      if (cmd.type === 'init') h.pushEvent(pipe, { type: 'ready', sessionId: 'acp-child-2', resumed: true })
      else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        if (h.openedPipes[pipe2bIdx] === pipe) {
          h.pushEvent(pipe, { type: 'mcp_tool_calls', turnSeq, calls: [{ callId: 'hold', name: 'claude_bash', arguments: { command: 'true' } }] })
        } else {
          h.pushEvent(pipe, { type: 'text', turnSeq, text: 'Queued turn 3 done' })
          h.pushEvent(pipe, { type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
        }
      }
    })
    await h.runTurnStep({ turnId: 't2b', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 4, agentId: 'agent-2' })
    const pipe2b = h.openedPipes[pipe2bIdx]!

    await h.fire('turn.start', { turnId: 't3', agentId: 'agent-2', text: 'Queued turn 3' })
    const r3 = await h.runTurnStep({ turnId: 't3', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 5, agentId: 'agent-2' })
    expect(r3.result.answer).toBe('Queued turn 3 done')
    expect(pipe2b.closed).toBe(true)
    const pipe3 = h.openedPipes[pipe2bIdx + 1]!
    // Late turn.complete for t2b must NOT close pipe3
    await h.fire('turn.complete', { turnId: 't2b', agentId: 'agent-2', reason: 'aborted' })
    expect(pipe3.closed).toBe(false)
    await h.fire('turn.complete', { turnId: 't3', agentId: 'agent-2', reason: 'answer' })
    expect(pipe3.closed).toBe(true)
  })

  test('compacts an idle antigravity:neon child via ACP fork at its last effort while redirecting non-Neon inherited agents to Claude', async () => {
    const h = makeUnifiedHarness({
      initialEnv: { CLAUDE_CODE_SUBAGENT_MODEL: 'sonnet' },
      agents: [
        { id: 'neon-child', type: 'antigravity:neon', name: 'neon-w' },
        { id: 'other-child', type: 'general-purpose', name: 'gp-w' },
      ],
      messagesByAgent: {
        'neon-child': [{ role: 'user', content: [{ type: 'text', text: 'Analyze logs' }] }],
        'other-child': [{ role: 'user', content: [{ type: 'text', text: 'Explore repo' }] }],
      },
    })
    await h.fire('session.start', { isInteractive: true })
    h.setPipeHandler((pipe, cmd) => {
      if (cmd.type === 'init') {
        h.pushEvent(pipe, { type: 'ready', sessionId: String(cmd.resumeSessionId ?? 'acp-nc-1'), resumed: Boolean(cmd.resumeSessionId) })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushEvent(pipe, { type: 'text', turnSeq, text: 'Done' })
        h.pushEvent(pipe, { type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      } else if (cmd.type === 'compact') {
        h.pushEvent(pipe, { type: 'compact_done', reqId: cmd.reqId, ok: true, text: 'Child compacted summary' })
      } else if (cmd.type === 'reset_session') {
        h.pushEvent(pipe, { type: 'ready', sessionId: 'acp-nc-2', resumed: false })
      }
    })

    // Non-Neon agent inheriting antigravity/gemini-4-neon still redirects to CLAUDE_CODE_SUBAGENT_MODEL (sonnet)
    const redirected = await h.runTurnStep({
      turnId: 'oth-1',
      index: 0,
      model: MAIN_NEON_MODEL_ID,
      messageCount: 1,
      agentId: 'other-child',
    })
    expect(redirected.redirectedModel).toBe('sonnet')

    // Neon child runs at xhigh, finishes (driver retires), then compacts while idle
    await h.runTurnStep({ turnId: 'nc-1', index: 0, model: MAIN_NEON_MODEL_ID, effort: 'xhigh', messageCount: 1, agentId: 'neon-child' })
    await h.fire('turn.complete', { turnId: 'nc-1', agentId: 'neon-child', reason: 'answer' })

    const compactRes = await h.fire('session.compact', { trigger: 'manual', agentId: 'neon-child', messages: [] })
    const summaryMsgs = (compactRes.result as { messages: Array<{ text: string }> }).messages
    expect(summaryMsgs[0]!.text).toContain('Child compacted summary')
    const compactPipe = h.openedPipes[1]!
    expect(compactPipe.sent.find(c => c.type === 'compact')?.modelId).toBe('gemini-4-neon-xhigh')
    expect(compactPipe.sent.find(c => c.type === 'reset_session')?.modelId).toBe('gemini-4-neon-xhigh')
    expect(compactPipe.closed).toBe(true)
    expect(h.storeMap.get('mainAcpSession:claude-sess-sub-1:agent:neon-child')?.value).toMatchObject({
      acpSessionId: 'acp-nc-2',
    })

    // Redirected non-Neon child compacts via $.model.complete (sonnet)
    await h.fire('session.compact', { trigger: 'manual', agentId: 'other-child', messages: [] })
    expect(h.modelCompletes[0]?.model).toBe('sonnet')
  })

  test('Plan mode mirrors via session/set_mode, AbovePrompt renders active child turns, and session.end closes all drivers', async () => {
    const h = makeUnifiedHarness({
      engineMode: 'plan',
      agents: [{ id: 'plan-child', type: 'antigravity:neon', name: 'planner' }],
      messagesByAgent: { 'plan-child': [{ role: 'user', content: [{ type: 'text', text: 'Plan refactor' }] }] },
    })
    await h.fire('session.start', { isInteractive: true })
    h.setPipeHandler((pipe, cmd) => {
      if (cmd.type === 'init') {
        h.pushEvent(pipe, { type: 'ready', sessionId: 'acp-plan-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushEvent(pipe, { type: 'prompt_active', turnSeq })
        h.pushEvent(pipe, { type: 'agy_tool_start', turnSeq, toolCallId: 't1', title: 'Read src/app.ts' })
        h.pushEvent(pipe, {
          type: 'mcp_tool_calls',
          turnSeq,
          calls: [{ callId: 'b1', name: 'claude_bash', arguments: { command: 'git status' } }],
        })
      }
    })

    await h.runTurnStep({ turnId: 'pl-1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1, agentId: 'plan-child' })
    const pipe = h.openedPipes[0]!
    expect(pipe.sent.find(c => c.type === 'init')?.mode).toBe('plan')

    // AbovePrompt renders active Neon child status while paused/running
    const ui = await h.fire('ui.render', { component: 'AbovePrompt', props: { hasSurvey: false } }, m => m.component === 'AbovePrompt')
    expect(JSON.stringify(ui.result)).toContain('1 neon running:')
    expect(JSON.stringify(ui.result)).toContain('planner (Read src/app.ts · 1 tool)')

    // session.end shuts down the active child driver cleanly
    await h.fire('session.end', {})
    expect(pipe.closed).toBe(true)
  })

  test('distinct tool_use_id namespaces across main and concurrent/resumed children, preserves hidden tool offers, refuses workflow Neon spawns, and protects follow-ups/overrides/post-compact cleanup', async () => {
    const h = makeUnifiedHarness({
      agents: [
        { id: 'c1', type: 'antigravity:neon', name: 'worker-a' },
        { id: 'c2', type: 'antigravity:neon', name: 'worker-b' },
        { id: 'c-claude', type: 'antigravity:neon', name: 'override-sonnet' },
      ],
      messagesByAgent: {
        main: [{ role: 'user', content: [{ type: 'text', text: 'Main task' }] }],
        c1: [{ role: 'user', content: [{ type: 'text', text: 'Child 1 task' }] }],
        c2: [{ role: 'user', content: [{ type: 'text', text: 'Child 2 task' }] }],
        'c-claude': [{ role: 'user', content: [{ type: 'text', text: 'Sonnet task' }] }],
      },
    })
    await h.fire('session.start', { isInteractive: true })

    // 1. Workflow agent() targeting antigravity:neon is refused explicitly, while non-Neon / Claude override pass through
    const wfNeon = await h.fire('agent.spawn', {
      subagentType: 'antigravity:neon',
      workflow: { runId: 'wf_123' },
      prompt: 'Review',
    })
    expect((wfNeon.result as { deny?: string }).deny).toContain('Workflow agent()')
    const wfOverride = await h.fire('agent.spawn', {
      subagentType: 'antigravity:neon',
      model: 'sonnet',
      workflow: { runId: 'wf_123' },
      prompt: 'Review',
    })
    expect(wfOverride.passedThrough).toBe(true)

    // 2. Withhold Monitor for c1; must persist across SendMessage resume AND idle compaction
    await h.fire('tool.offer', { tool: 'Monitor', for: 'list', agentId: 'c1' }, undefined, { isOffered: false })

    let pipeIdx = 0
    h.setPipeHandler((pipe, cmd) => {
      if (cmd.type === 'init') {
        pipeIdx += 1
        h.pushEvent(pipe, {
          type: 'ready',
          sessionId: String(cmd.resumeSessionId ?? `acp-ns-${pipeIdx}`),
          resumed: Boolean(cmd.resumeSessionId),
        })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushEvent(pipe, { type: 'prompt_active', turnSeq })
        if (JSON.stringify(cmd.prompt).includes('Emit tool')) {
          h.pushEvent(pipe, {
            type: 'mcp_tool_calls',
            turnSeq,
            calls: [{ callId: 'mcp_1', name: 'claude_bash', arguments: { command: 'echo ok' } }],
          })
        } else {
          h.pushEvent(pipe, { type: 'text', turnSeq, text: 'Done' })
          h.pushEvent(pipe, { type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
        }
      } else if (cmd.type === 'compact') {
        h.pushEvent(pipe, { type: 'compact_done', reqId: cmd.reqId, ok: true, text: 'Idle child summary' })
      } else if (cmd.type === 'reset_session') {
        h.pushEvent(pipe, { type: 'ready', sessionId: 'acp-c1-post-compact', resumed: false })
      }
    })

    // 3. Concurrent main + c1 + c2 emit tool_use with the same driver callId ("mcp_1"): tool_use_ids must all be distinct
    h.messagesByAgent.set('main', [{ role: 'user', content: [{ type: 'text', text: 'Emit tool main' }] }])
    h.messagesByAgent.set('c1', [{ role: 'user', content: [{ type: 'text', text: 'Emit tool c1' }] }])
    h.messagesByAgent.set('c2', [{ role: 'user', content: [{ type: 'text', text: 'Emit tool c2' }] }])
    const mStep = await h.runTurnStep({ turnId: 'm1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    const c1Step = await h.runTurnStep({ turnId: 'c1-t1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1, agentId: 'c1' })
    const c2Step = await h.runTurnStep({ turnId: 'c2-t1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1, agentId: 'c2' })
    const idOf = (chunks: TurnStepChunk[]) => {
      const c = chunks.find(x => x.kind === 'tool')
      return c && c.kind === 'tool' ? c.id : ''
    }
    const ids = new Set([idOf(mStep.chunks), idOf(c1Step.chunks), idOf(c2Step.chunks)])
    expect(ids.size).toBe(3)

    // 4. Child c1 compacts mid-turn (clearing activeTurn), then stops before next step: turn.complete still retires driver
    const c1Pipe = h.openedPipes[1]!
    const midCompact = await h.fire('session.compact', { trigger: 'auto', agentId: 'c1', messages: [] })
    expect((midCompact.result as { skip?: string }).skip).toBeUndefined()
    expect(c1Pipe.closed).toBe(false)
    await h.fire('turn.complete', { turnId: 'c1-t1', agentId: 'c1', reason: 'aborted' })
    expect(c1Pipe.closed).toBe(true)

    // 5. After idle/post-compact retirement, a new SendMessage turn arrives via turn.start.text while
    //    transcript still holds only the compaction summary: must deliver the new text (NOT AUTO_COMPACT_CONTINUATION_PROMPT)
    //    AND keep Monitor withheld from tool.offer
    h.messagesByAgent.set('c1', [
      { role: 'user', content: [{ type: 'text', text: (midCompact.result as { messages: Array<{ text: string }> }).messages[0]!.text }] },
    ])
    await h.fire('turn.start', { turnId: 'c1-t2', agentId: 'c1', text: 'Brand new follow-up request' })
    const c1Resume = await h.runTurnStep({ turnId: 'c1-t2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1, agentId: 'c1' })
    expect(c1Resume.result.answer).toBe('Done')
    const c1ResumePipe = h.openedPipes[h.openedPipes.length - 1]!
    const resumedInit = c1ResumePipe.sent.find(c => c.type === 'init')!
    expect((resumedInit.tools as Array<{ name: string }>).map(t => t.name)).not.toContain('claude_monitor')
    const resumedPrompt = c1ResumePipe.sent.find(c => c.type === 'prompt')!
    expect(JSON.stringify(resumedPrompt.prompt)).toContain('Brand new follow-up request')

    // 6. Late turn.complete for completed-answer turn c1-t2 after follow-up c1-t3 has started must NOT close c1-t3's driver
    h.messagesByAgent.set('c1', [
      { role: 'user', content: [{ type: 'text', text: 'Brand new follow-up request' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'Done' }] },
      { role: 'user', content: [{ type: 'text', text: 'Emit tool follow-up' }] },
    ])
    const c1Follow = await h.runTurnStep({ turnId: 'c1-t3', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3, agentId: 'c1' })
    expect(c1Follow.result.stopReason).toBe('tool_use')
    await h.fire('turn.complete', { turnId: 'c1-t2', agentId: 'c1', reason: 'answer' })
    expect(c1ResumePipe.closed).toBe(false)

    // 7. An antigravity:neon child explicitly overridden to Sonnet passes compaction through to Claude (never starts ACP)
    const pipesBeforeOverride = h.openedPipes.length
    const sonStep = await h.runTurnStep({ turnId: 'son-1', index: 0, model: 'claude-sonnet-5-5', messageCount: 1, agentId: 'c-claude' })
    expect(sonStep.redirectedModel).toBe('claude-sonnet-5-5')
    const sonCompact = await h.fire('session.compact', { trigger: 'manual', agentId: 'c-claude', messages: [] })
    expect(sonCompact.passedThrough).toBe(true)
    expect(h.openedPipes.length).toBe(pipesBeforeOverride)
  })

  describe('the final report of a background subagent', () => {
    const NUDGE = '[handback-send-enforce] Your report has not been delivered. Call SubagentHandback({message: <your full report>}) now; the call ends your run.'
    type Row = { role: 'user' | 'assistant'; content: Record<string, unknown>[] }
    const user = (...texts: string[]): Row => ({ role: 'user', content: texts.map(text => ({ type: 'text', text })) })
    const neon = (text: string): Row => ({ role: 'assistant', content: [{ type: 'text', text }] })

    async function stoppedChild(messages: Row[], events?: Record<string, unknown>[]) {
      const reply = 'The report, written late.'
      const h = makeUnifiedHarness({
        agents: [{ id: 'agent-h', type: 'antigravity:neon', name: 'listener' }],
        messagesByAgent: { 'agent-h': messages },
      })
      await h.fire('session.start', { isInteractive: false })
      h.setPipeHandler((pipe, cmd) => {
        if (cmd.type === 'init') h.pushEvent(pipe, { type: 'ready', sessionId: 'acp-h', resumed: Boolean(cmd.resumeSessionId) })
        else if (cmd.type === 'prompt') {
          for (const ev of events ?? [{ type: 'text', text: reply }]) h.pushEvent(pipe, { ...ev, turnSeq: cmd.turnSeq })
          h.pushEvent(pipe, { type: 'turn_done', turnSeq: cmd.turnSeq, stopReason: 'end_turn', usage: null })
        }
      })
      const step = (turnId: string, index = 0) =>
        h.runTurnStep({ turnId, index, model: MAIN_NEON_MODEL_ID, messageCount: messages.length, agentId: 'agent-h' })
      const prompts = () =>
        h.openedPipes.flatMap(p => p.sent).filter(c => c.type === 'prompt').map(c => JSON.stringify(c.prompt))
      return { h, step, prompts }
    }

    test('is handed back in answer to the nudge, as Neon wrote it and without asking Neon again', async () => {
      const { h, step } = await stoppedChild([user('Listen to a.mp3'), neon('Two sparks, then silence.'), user(NUDGE)])
      const r = await step('n1')
      expect(r.result.stopReason).toBe('tool_use')
      expect(r.result.toolUses).toEqual([{ name: 'SubagentHandback', input: { message: 'Two sparks, then silence.' } }])
      const use = r.chunks.find(c => c.kind === 'tool')
      expect(use && use.kind === 'tool' ? use.name : '').toBe('SubagentHandback')
      expect(h.openedPipes.length).toBe(0)
    })

    test('is handed back when the nudge is so far only the text of the turn', async () => {
      const { h, step } = await stoppedChild([user('Listen to a.mp3'), neon('Two sparks.')])
      await h.fire('turn.start', { turnId: 'n2', agentId: 'agent-h', text: NUDGE })
      const r = await step('n2')
      expect(r.result.toolUses).toEqual([{ name: 'SubagentHandback', input: { message: 'Two sparks.' } }])
      expect(h.openedPipes.length).toBe(0)
    })

    test('is asked of Neon, in words that name no tool it lacks, when it stopped without one or something else arrived', async () => {
      const silent = await stoppedChild([user('Listen to a.mp3'), neon(' '), user(NUDGE)])
      const r = await silent.step('n3')
      expect(r.result).toMatchObject({ stopReason: 'end_turn', answer: 'The report, written late.' })
      expect(silent.prompts().length).toBe(1)
      expect(silent.prompts()[0]).toContain('without a report')
      expect(silent.prompts()[0]).not.toContain('SubagentHandback')

      const talkedTo = await stoppedChild([user('Listen to a.mp3'), neon('Two sparks.'), user(NUDGE, 'And b.mp3?')])
      expect((await talkedTo.step('n4')).result.stopReason).toBe('end_turn')
      expect(talkedTo.prompts()[0]).toContain('And b.mp3?')
      expect(talkedTo.prompts()[0]).not.toContain('SubagentHandback')
    })

    test('is asked of Neon when it stopped on a tool call: what it said before that is no report', async () => {
      const messages = [user('Read a.txt')]
      const { step, prompts } = await stoppedChild(messages, [
        { type: 'text', text: 'Let me read that.' },
        { type: 'agy_tool_start', toolCallId: 'r', title: 'Read a.txt' },
        { type: 'agy_tool_update', toolCallId: 'r', title: 'Read a.txt', status: 'completed' },
      ])
      await step('n8')
      messages.push(neon('Let me read that.'), user(NUDGE))
      expect((await step('n8', 1)).result.toolUses).toEqual([])
      expect(prompts()[1]).toContain('without a report')
    })

    test('goes to Neon with the reason when the hand-back was refused, in the same process or a new one', async () => {
      const refuse = (messages: Row[], r: { chunks: TurnStepChunk[] }) => {
        const use = r.chunks.find(c => c.kind === 'tool')
        const id = use && use.kind === 'tool' ? use.id : ''
        messages.push(
          { role: 'assistant', content: [{ type: 'tool_use', id, name: 'SubagentHandback', input: { message: 'x' } }] },
          { role: 'user', content: [{ type: 'tool_result', tool_use_id: id, content: 'Refused: it quotes a password.', is_error: true }] },
        )
      }
      const messages = [user('Listen to a.mp3')]
      const live = await stoppedChild(messages)
      await live.step('n5')
      messages.push(neon('The report, written late.'), user(NUDGE))
      refuse(messages, await live.step('n5', 1))
      expect((await live.step('n5', 2)).result.answer).toBe('The report, written late.')
      expect(live.prompts().length).toBe(2)
      expect(live.prompts()[1]).toContain('Your report was not delivered: Refused: it quotes a password.')

      const left = [user('Listen to a.mp3'), neon('Two sparks.'), user(NUDGE)]
      const resumed = await stoppedChild(left)
      refuse(left, await resumed.step('n7'))
      expect((await resumed.step('n7', 1)).result.answer).toBe('The report, written late.')
      expect(resumed.prompts()[0]).toContain('Refused: it quotes a password.')
    })

    test('is not told to Neon again when a message wakes it, wherever that message is', async () => {
      const wake = 'Now b.mp3, please.'
      const accepted = { type: 'tool_result', tool_use_id: 'hb', content: [{ type: 'text', text: '{"success":true,"message":"Report delivered to your caller."}' }] }
      const upToHandback: Row[] = [
        user('Listen to a.mp3'),
        neon('Two sparks.'),
        user(NUDGE),
        { role: 'assistant', content: [{ type: 'tool_use', id: 'hb', name: 'SubagentHandback', input: { message: 'Two sparks.' } }] },
      ]
      const ways: Row[][] = [
        [{ role: 'user', content: [accepted] }, user(wake)],
        [{ role: 'user', content: [accepted, { type: 'text', text: wake }] }],
        [{ role: 'user', content: [accepted] }], // only in turn.start so far
      ]
      for (const syncedMsgCount of [2, 5]) {
        for (const way of ways) {
          const { h, step, prompts } = await stoppedChild([...upToHandback, ...way])
          h.storeMap.set('mainAcpSession:claude-sess-sub-1:agent:agent-h', {
            value: { acpSessionId: 'acp-h', cwd: '/repo', syncedMsgCount },
          })
          await h.fire('turn.start', { turnId: 'n6', agentId: 'agent-h', text: wake })
          await step('n6')
          expect(prompts()).toEqual([JSON.stringify([{ type: 'text', text: wake }])])
        }
      }
    })

    test('needs no tool on claude_harness: the prompt says so, and so does a call of it', () => {
      const catalog = buildHarnessCatalog([{ name: 'Bash', description: 'Run shell', mcp: false }], true)
      const { text } = buildSystemPromptAppend({ catalog, isSubagent: true })
      expect(text).toMatch(/last message is your report/)
      const call = mapMcpCallToClaudeTool({ callId: 'c', name: 'SubagentHandback', arguments: { message: 'x' } }, catalog)
      expect('error' in call ? call.error : '').toMatch(/last message/)
    })
  })
})
