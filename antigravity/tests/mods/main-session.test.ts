import { describe, expect, test } from 'claude-code/testing'
import type { EngineInterface, On, ToolInfo, TurnStepChunk, TurnStepResult } from 'claude-code'
import { register } from '../../hooks/mods/register'
import {
  MAIN_NEON_MODEL_ID,
  MAIN_NEON_MODEL_NAME,
  buildHarnessCatalog,
  extractLatestUserPromptBlocks,
  extractToolResultsFromMessages,
  isMainNeonModel,
  mapEngineModeToAcpMode,
  resolveMainNeonModelId,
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

type MainHarnessOpts = {
  cwd?: string
  sessionId?: string
  isInteractive?: boolean
  initialModel?: string
  engineMode?: string
  initialEnv?: Record<string, string>
  tools?: ToolInfo[]
  apiMessages?: Array<{ role: 'user' | 'assistant'; content: Record<string, unknown>[] }>
  askReply?: string
  storedSessions?: Record<string, unknown>
}

function makeMainHarness(opts: MainHarnessOpts = {}) {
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
  const stateMap = new Map<string, unknown>()
  stateMap.set('engine:mode', opts.engineMode ?? 'default')
  const storeMap = new Map<string, { value: unknown; version: number }>()
  for (const [k, v] of Object.entries(opts.storedSessions ?? {})) {
    storeMap.set(k, { value: v, version: 1 })
  }

  const opened: Array<{ argv: readonly string[]; cwd?: string }> = []
  const sentToDriver: Record<string, unknown>[] = []
  const appendedRows: Record<string, unknown>[] = []
  const askCalls: Array<{ question: string; options?: unknown }> = []
  let closedCount = 0
  let invalidations = 0
  const currentMessages = [...(opts.apiMessages ?? [])]
  const sessionTools: ToolInfo[] = opts.tools ?? [
    { name: 'Read', description: 'Read file', mcp: false },
    { name: 'Bash', description: 'Run bash', mcp: false },
    { name: 'Agent', description: 'Spawn subagent', mcp: false },
    { name: 'SendMessage', description: 'Message agent', mcp: false },
    { name: 'TaskStop', description: 'Stop task', mcp: false },
    { name: 'Skill', description: 'Invoke skill', mcp: false },
    { name: 'mcp__sminos__AskUserQuestion', description: 'Ask user', mcp: true },
    { name: 'mcp__plugin_exa_exa__web_search_exa', description: 'Search web via Exa', mcp: true },
  ]

  const queue: MockPiece[] = []
  const waiters: Array<(p: MockPiece) => void> = []

  function pushDriverEvent(obj: Record<string, unknown>) {
    const piece: MockPiece = { stream: 'stdout', text: `${JSON.stringify(obj)}\n` }
    const w = waiters.shift()
    if (w) w(piece)
    else queue.push(piece)
  }

  function pushDriverExit(code = 0) {
    const piece: MockPiece = { exit: { code, signal: null } }
    const w = waiters.shift()
    if (w) w(piece)
    else queue.push(piece)
  }

  let onDriverCmd: ((cmd: Record<string, unknown>) => void) | undefined

  const $ = {
    plugin: { name: 'antigravity', root: '/plugins/antigravity' },
    env: {
      get: async (name: string) => envMap.get(name),
      set: async (name: string, value: string | undefined) => {
        if (value === undefined) envMap.delete(name)
        else envMap.set(name, value)
        return { isSet: true }
      },
    },
    agent: {
      register: async (spec: { name: string }) => ({ agent: `antigravity:${spec.name}` }),
      list: async () => [],
    },
    tool: {
      list: async () => sessionTools,
    },
    session: {
      cwd: async () => opts.cwd ?? '/repo',
      id: async () => opts.sessionId ?? 'claude-sess-1',
      model: async () => opts.initialModel ?? 'claude-opus-5-5',
      messages: async () => currentMessages,
      append: async (args: Record<string, unknown>) => {
        appendedRows.push(args)
        return { message: args.message, uuid: `row-${appendedRows.length}` }
      },
    },
    state: {
      get: async (ref: { plugin: string; key: string }) => {
        const k = `${ref.plugin}:${ref.key}`
        if (!stateMap.has(k)) return { isSet: false, version: 0 }
        return { isSet: true, value: stateMap.get(k), version: 1 }
      },
      set: async (ref: { plugin: string; key: string }, value: unknown) => {
        stateMap.set(`${ref.plugin}:${ref.key}`, value)
        return { isSet: true, version: 2 }
      },
    },
    store: {
      get: async (key: string) => storeMap.get(key),
      set: async (key: string, value: unknown) => {
        const prev = storeMap.get(key)?.version ?? 0
        storeMap.set(key, { value, version: prev + 1 })
      },
    },
    clock: {
      every: () => () => undefined,
      after: () => () => undefined,
    },
    process: {
      open: async (args: { argv: readonly string[]; cwd?: string }) => {
        opened.push(args)
        return { token: 'driver-token' as never, pid: 777 }
      },
      send: async (args: { text: string }) => {
        for (const line of args.text.split('\n')) {
          if (!line.trim()) continue
          const cmd = JSON.parse(line) as Record<string, unknown>
          sentToDriver.push(cmd)
          onDriverCmd?.(cmd)
        }
      },
      read: async () => {
        if (queue.length > 0) return queue.shift()!
        return new Promise<MockPiece>(resolve => waiters.push(resolve))
      },
      close: async () => {
        closedCount += 1
      },
      hookEnv: async () => ({}),
      run: async () => ({ exitCode: 0, stdout: '', stderr: '' }),
    },
    ui: {
      log: () => undefined,
      toast: () => undefined,
      status: () => undefined,
      invalidate: () => {
        invalidations += 1
      },
      ask: async (question: string, options?: unknown) => {
        askCalls.push({ question, options })
        return opts.askReply ?? 'Allow once'
      },
      resolve: () => ({
        Box: (props: Record<string, unknown>) => ({ type: 'Box', props }),
        Text: (props: Record<string, unknown>) => ({ type: 'Text', props }),
      }),
    },
  } as unknown as EngineInterface

  async function fire(
    event: string,
    e: Record<string, unknown>,
    matcherFilter?: (m: Record<string, unknown>) => boolean,
    nextReturn?: Record<string, unknown>,
  ): Promise<{ result: unknown; passedThrough: boolean }> {
    let passedThrough = false
    const match = registrations.find(
      r => r.event === event && (matcherFilter ? matcherFilter(r.matcher) : true),
    )
    if (!match) return { result: undefined, passedThrough: true }
    const next = Object.assign(
      async (arg: Record<string, unknown>) => {
        passedThrough = true
        return nextReturn ?? { forwarded: true, arg }
      },
      { signal: new AbortController().signal },
    )
    const result = await match.handler($, e, next)
    return { result, passedThrough }
  }

  async function runTurnStep(
    e: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<{ chunks: TurnStepChunk[]; result: TurnStepResult; passedThrough: boolean }> {
    let passedThrough = false
    const match = registrations.find(r => r.event === 'turn.step')
    if (!match) throw new Error('no turn.step hook registered')
    const next = Object.assign(
      async function* () {
        passedThrough = true
        return {
          turnId: String(e.turnId ?? 't1'),
          index: Number(e.index ?? 0),
          answer: 'claude-native',
          toolUses: [],
          stopReason: 'end_turn',
          usage: null,
        }
      },
      { signal: signal ?? new AbortController().signal },
    )
    const gen = match.handler($, e, next) as AsyncGenerator<TurnStepChunk, TurnStepResult>
    const chunks: TurnStepChunk[] = []
    while (true) {
      const step = await gen.next()
      if (step.done) {
        return { chunks, result: step.value, passedThrough }
      }
      chunks.push(step.value)
    }
  }

  return {
    $,
    envMap,
    stateMap,
    storeMap,
    opened,
    sentToDriver,
    appendedRows,
    askCalls,
    currentMessages,
    get closedCount() {
      return closedCount
    },
    get invalidations() {
      return invalidations
    },
    setDriverHandler(fn: (cmd: Record<string, unknown>) => void) {
      onDriverCmd = fn
    },
    pushDriverEvent,
    pushDriverExit,
    fire,
    runTurnStep,
  }
}

describe('antigravity main-session Neon ACP', () => {
  test('pure helpers: model matching, effort/mode mapping, catalog filtering, prompt handoff', () => {
    expect(isMainNeonModel(MAIN_NEON_MODEL_ID)).toBe(true)
    expect(isMainNeonModel('  ANTIGRAVITY/GEMINI-4-NEON ')).toBe(true)
    expect(isMainNeonModel('claude-opus-5-5')).toBe(false)

    expect(resolveMainNeonModelId(undefined)).toBe('gemini-4-neon-high')
    expect(resolveMainNeonModelId('low')).toBe('gemini-4-neon-low')
    expect(resolveMainNeonModelId('medium')).toBe('gemini-4-neon-medium')
    expect(resolveMainNeonModelId('xhigh')).toBe('gemini-4-neon-xhigh')
    expect(resolveMainNeonModelId('max')).toBe('gemini-4-neon-xhigh')

    expect(mapEngineModeToAcpMode('plan')).toBe('plan')
    expect(mapEngineModeToAcpMode('acceptEdits')).toBe('accept-edits')
    expect(mapEngineModeToAcpMode('auto')).toBe('auto')
    expect(mapEngineModeToAcpMode('bypassPermissions')).toBe('auto')
    expect(mapEngineModeToAcpMode('default')).toBe('default')

    const catalog = buildHarnessCatalog([
      { name: 'Read', description: 'Read file', mcp: false },
      { name: 'Edit', description: 'Edit file', mcp: false },
      { name: 'Bash', description: 'Run shell', mcp: false },
      { name: 'Agent', description: 'Spawn subagent', mcp: false },
      { name: 'mcp__to-human__message', description: 'Send message', mcp: true },
      { name: 'mcp__sminos__AskUserQuestion', description: 'Ask user', mcp: true },
      { name: 'mcp__antigravity__internal', description: 'Own tool', mcp: true },
      { name: 'mcp__plugin_exa_exa__web_search_exa', description: 'Exa search', mcp: true },
    ])
    const names = catalog.tools.map(t => t.name)
    expect(names).toContain('claude_agent')
    expect(names).toContain('claude_message')
    expect(names).toContain('claude_ask_user')
    expect(names).toContain('claude_mcp_call')
    expect(names).not.toContain('Read')
    expect(names).not.toContain('Bash')
    expect(catalog.allowedMcpTools.has('mcp__plugin_exa_exa__web_search_exa')).toBe(true)
    expect(catalog.allowedMcpTools.has('mcp__antigravity__internal')).toBe(false)

    const blocks = extractLatestUserPromptBlocks(
      [
        { role: 'user', content: [{ type: 'text', text: 'First Claude question' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'First Claude answer' }] },
        {
          role: 'user',
          content: [
            { type: 'text', text: '<system-reminder>\nnoise\n</system-reminder>' },
            { type: 'text', text: 'Now Neon take over' },
            { type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'QUJD' } },
          ],
        },
      ],
      0,
      true,
    )
    expect(blocks.length).toBe(3)
    expect(blocks[0]?.type).toBe('text')
    expect((blocks[0] as { text: string }).text).toContain('<claude-session-context>')
    expect((blocks[0] as { text: string }).text).toContain('First Claude answer')
    expect(blocks[1]).toEqual({ type: 'text', text: 'Now Neon take over' })
    expect(blocks[2]).toEqual({ type: 'image', data: 'QUJD', mimeType: 'image/png' })

    const results = extractToolResultsFromMessages(
      [
        {
          role: 'user',
          content: [
            { type: 'tool_result', tool_use_id: 'tu_1', content: 'hello result', is_error: false },
            {
              type: 'tool_result',
              tool_use_id: 'tu_2',
              content: [{ type: 'text', text: 'boom' }],
              is_error: true,
            },
          ],
        },
      ],
      new Set(['tu_1', 'tu_2']),
    )
    expect(results.get('tu_1')).toEqual({ content: [{ type: 'text', text: 'hello result' }], isError: false })
    expect(results.get('tu_2')).toEqual({ content: [{ type: 'text', text: 'boom' }], isError: true })
  })

  test('session.start registers /model option when unset and preserves existing custom model option', async () => {
    const h1 = makeMainHarness()
    await h1.fire('session.start', { isInteractive: true })
    expect(h1.envMap.get('ANTHROPIC_CUSTOM_MODEL_OPTION')).toBe(MAIN_NEON_MODEL_ID)
    expect(h1.envMap.get('ANTHROPIC_CUSTOM_MODEL_OPTION_NAME')).toBe(MAIN_NEON_MODEL_NAME)

    const h2 = makeMainHarness({
      initialEnv: { ANTHROPIC_CUSTOM_MODEL_OPTION: 'my-gateway/custom-opus' },
    })
    await h2.fire('session.start', { isInteractive: true })
    expect(h2.envMap.get('ANTHROPIC_CUSTOM_MODEL_OPTION')).toBe('my-gateway/custom-opus')
  })

  test('passes non-Neon models and subagent turn.steps straight through', async () => {
    const h = makeMainHarness()
    await h.fire('session.start', { isInteractive: true })

    const r1 = await h.runTurnStep({
      turnId: 't1',
      index: 0,
      model: 'claude-opus-5-5',
      messageCount: 1,
    })
    expect(r1.passedThrough).toBe(true)
    expect(h.opened.length).toBe(0)

    const r2 = await h.runTurnStep({
      turnId: 't2',
      index: 0,
      model: MAIN_NEON_MODEL_ID,
      agentId: 'subagent-1',
      messageCount: 1,
    })
    expect(r2.passedThrough).toBe(true)
    expect(h.opened.length).toBe(0)
  })

  test('streams thought, text, usage, tool audit rows, AbovePrompt, SessionMode, and persists ACP session', async () => {
    const h = makeMainHarness({
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Explain main.ts' }] }],
    })
    await h.fire('session.start', { isInteractive: true })

    let sawAbovePromptDuringTurn = false
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-main-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'thought', turnSeq, text: 'Checking files...' })
        h.pushDriverEvent({ type: 'agy_tool_start', turnSeq, toolCallId: 'tc1', title: 'Read main.ts', kind: 'read' })
        h.pushDriverEvent({ type: 'agy_tool_update', turnSeq, toolCallId: 'tc1', title: 'Read main.ts', status: 'completed' })
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'Here is the explanation.' })
        h.pushDriverEvent({
          type: 'turn_done',
          turnSeq,
          stopReason: 'end_turn',
          usage: { inputTokens: 1000, cachedReadTokens: 400, cachedWriteTokens: 0, outputTokens: 50 },
        })
      }
    })

    const stepRes = await h.runTurnStep({
      turnId: 't-main-1',
      index: 0,
      model: MAIN_NEON_MODEL_ID,
      effort: 'xhigh',
      messageCount: 1,
    })

    expect(stepRes.passedThrough).toBe(false)
    expect(h.opened.length).toBe(1)
    expect(h.opened[0]?.argv).toEqual(['node', '/plugins/antigravity/scripts/agy-main-driver.mjs'])
    expect(stepRes.chunks.some(c => c.kind === 'thinking' && c.text === 'Checking files...')).toBe(true)
    expect(stepRes.chunks.some(c => c.kind === 'text' && c.text === 'Here is the explanation.')).toBe(true)
    expect(stepRes.result.stopReason).toBe('end_turn')
    expect(stepRes.result.usage).toEqual({
      input_tokens: 600,
      output_tokens: 50,
      cache_read_input_tokens: 400,
      cache_creation_input_tokens: 0,
      model: 'gemini-4-neon-xhigh',
    })

    // Stored ACP sessionId in $.store for /resume
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({
      acpSessionId: 'acp-main-1',
      cwd: '/repo',
    })

    // Audited agy built-in tool call row
    expect(h.appendedRows.length).toBe(1)
    expect(h.appendedRows[0]?.message).toMatchObject({
      type: 'system',
      name: 'antigravity.tool',
    })

    // SessionMode adds 'neon acp' while selected and drops after switching back to Opus
    const sm1 = await h.fire(
      'ui.render',
      { component: 'SessionMode', surface: 'terminal', props: { modes: ['focus'] } },
      m => m.component === 'SessionMode',
    )
    expect(((sm1.result as { arg: { props: { modes: string[] } } }).arg.props.modes)).toEqual([
      'focus',
      'neon acp',
    ])

    await h.fire('classic.PostModelSwitch', { from_model: MAIN_NEON_MODEL_ID, to_model: 'claude-opus-5-5' })
    const sm2 = await h.fire(
      'ui.render',
      { component: 'SessionMode', surface: 'terminal', props: { modes: ['focus'] } },
      m => m.component === 'SessionMode',
    )
    expect(((sm2.result as { arg: { props: { modes: string[] } } }).arg.props.modes)).toEqual(['focus'])

    // Render hook for antigravity.tool named row
    const toolRow = await h.fire(
      'ui.render',
      { plugin: 'antigravity', component: 'tool', surface: 'terminal', props: { text: '◆ agy: Read main.ts (completed)' } },
      m => m.plugin === 'antigravity' && m.component === 'tool',
    )
    expect(toolRow.passedThrough).toBe(false)

    await h.fire('turn.complete', { turnId: 't-main-1', reason: 'answer' })
    const ap = await h.fire(
      'ui.render',
      { component: 'AbovePrompt', surface: 'terminal', props: {} },
      m => m.component === 'AbovePrompt',
    )
    expect(ap.passedThrough).toBe(true)
    void sawAbovePromptDuringTurn
  })

  test('MCP bridge pause/resume executes Claude harness tool natively and rejects non-MCP built-in proxy attempts', async () => {
    const h = makeMainHarness({
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Delegate to Opus' }] }],
    })
    await h.fire('session.start', { isInteractive: true })

    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-mcp-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({
          type: 'mcp_tool_calls',
          turnSeq,
          calls: [
            // Invalid attempt to proxy built-in Bash via claude_mcp_call — must be rejected immediately!
            { callId: 'mcp_bad', name: 'claude_mcp_call', arguments: { tool: 'Bash', input: { command: 'ls' } } },
            // Valid Claude-host extension call -> paused for native Claude execution!
            {
              callId: 'mcp_good',
              name: 'claude_agent',
              arguments: { description: 'Review diff', prompt: 'Review carefully', model: 'opus' },
            },
          ],
        })
      } else if (cmd.type === 'mcp_tool_result' && cmd.callId === 'mcp_good') {
        h.pushDriverEvent({ type: 'text', turnSeq: 1, text: 'Delegated cleanly!' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })

    // Step 0 yields native Agent tool_use and immediately rejects the invalid Bash proxy attempt
    const step0 = await h.runTurnStep({
      turnId: 't-mcp-1',
      index: 0,
      model: MAIN_NEON_MODEL_ID,
      messageCount: 1,
    })
    expect(step0.result.stopReason).toBe('tool_use')
    const toolChunk = step0.chunks.find(c => c.kind === 'tool')
    expect(toolChunk).toBeDefined()
    expect(toolChunk && toolChunk.kind === 'tool' ? toolChunk.name : '').toBe('Agent')
    const toolUseId = toolChunk && toolChunk.kind === 'tool' ? toolChunk.id : ''

    // Rejected Bash attempt was sent back to driver with isError: true
    const badRes = h.sentToDriver.find(c => c.type === 'mcp_tool_result' && c.callId === 'mcp_bad')
    expect(badRes).toBeDefined()
    expect(badRes?.isError).toBe(true)

    // AbovePrompt shows main neon active while paused for tool execution
    const apActive = await h.fire(
      'ui.render',
      { component: 'AbovePrompt', surface: 'terminal', props: {} },
      m => m.component === 'AbovePrompt',
    )
    expect(apActive.passedThrough).toBe(false)

    // Simulate Claude Code executing Agent and appending tool_result
    h.currentMessages.push({
      role: 'user',
      content: [{ type: 'tool_result', tool_use_id: toolUseId, content: 'agent launched: a123', is_error: false }],
    })

    // Step 1 forwards tool_result back to driver and streams Neon's final answer
    const step1 = await h.runTurnStep({
      turnId: 't-mcp-1',
      index: 1,
      model: MAIN_NEON_MODEL_ID,
      messageCount: 3,
    })
    const goodRes = h.sentToDriver.find(c => c.type === 'mcp_tool_result' && c.callId === 'mcp_good')
    expect(goodRes).toMatchObject({
      type: 'mcp_tool_result',
      callId: 'mcp_good',
      isError: false,
      content: [{ type: 'text', text: 'agent launched: a123' }],
    })
    expect(step1.result.stopReason).toBe('end_turn')
    expect(step1.result.answer).toBe('Delegated cleanly!')
  })

  test('to-human integration: auto-bridges plain text reply and unblocks direct claude_message(final: true) on turn.complete', async () => {
    // Case A: Neon replies in plain text while mcp__to-human__message is active -> synthesized final message
    const h1 = makeMainHarness({
      tools: [
        { name: 'Agent', description: 'Spawn', mcp: false },
        { name: 'mcp__to-human__message', description: 'Send message', mcp: true },
      ],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Summarize status' }] }],
    })
    await h1.fire('session.start', { isInteractive: true })
    h1.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h1.pushDriverEvent({ type: 'ready', sessionId: 'acp-th-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        h1.pushDriverEvent({ type: 'text', turnSeq: 1, text: 'All tests pass.' })
        h1.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })
    const r1 = await h1.runTurnStep({ turnId: 'th-1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(r1.result.stopReason).toBe('tool_use')
    expect(r1.result.toolUses).toEqual([
      { name: 'mcp__to-human__message', input: { text: 'All tests pass.', final: true } },
    ])

    // Case B: Neon explicitly calls claude_message(final: true), to-human short-circuits step 1 -> turn.complete unblocks MCP call
    const h2 = makeMainHarness({
      tools: [{ name: 'mcp__to-human__message', description: 'Send message', mcp: true }],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Send report' }] }],
    })
    await h2.fire('session.start', { isInteractive: true })
    h2.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h2.pushDriverEvent({ type: 'ready', sessionId: 'acp-th-2', resumed: false })
      } else if (cmd.type === 'prompt') {
        h2.pushDriverEvent({
          type: 'mcp_tool_calls',
          turnSeq: 1,
          calls: [{ callId: 'mcp_final', name: 'claude_message', arguments: { text: 'Done!', final: true } }],
        })
      }
    })
    const r2 = await h2.runTurnStep({ turnId: 'th-2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(r2.result.stopReason).toBe('tool_use')
    expect(r2.result.toolUses[0]?.name).toBe('mcp__to-human__message')

    // Simulate to-human short-circuiting step 1 and firing turn.complete directly
    await h2.fire('turn.complete', { turnId: 'th-2', reason: 'answer' })
    expect(h2.sentToDriver.some(c => c.type === 'mcp_tool_result' && c.callId === 'mcp_final')).toBe(true)
    expect(h2.sentToDriver.some(c => c.type === 'cancel')).toBe(true)
  })

  test('permission_request respects engine.mode (auto allows, plan denies, default asks via $.ui.ask)', async () => {
    const permEvent = {
      type: 'permission_request',
      turnSeq: 1,
      reqId: 9,
      title: 'Run shell command',
      kind: 'execute',
      command: 'npm test',
      options: [
        { optionId: 'opt_allow', name: 'Allow once', kind: 'allow_once' },
        { optionId: 'opt_deny', name: 'Reject', kind: 'reject_once' },
      ],
    }

    // auto mode -> auto-approves without asking
    const hAuto = makeMainHarness({
      engineMode: 'auto',
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'run tests' }] }],
    })
    await hAuto.fire('session.start', { isInteractive: true })
    hAuto.setDriverHandler(cmd => {
      if (cmd.type === 'init') hAuto.pushDriverEvent({ type: 'ready', sessionId: 's1', resumed: false })
      else if (cmd.type === 'prompt') hAuto.pushDriverEvent(permEvent)
      else if (cmd.type === 'permission_response') {
        hAuto.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })
    await hAuto.runTurnStep({ turnId: 'p1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(hAuto.askCalls.length).toBe(0)
    expect(hAuto.sentToDriver.find(c => c.type === 'permission_response')?.optionId).toBe('opt_allow')

    // plan mode -> auto-denies without asking
    const hPlan = makeMainHarness({
      engineMode: 'plan',
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'run tests' }] }],
    })
    await hPlan.fire('session.start', { isInteractive: true })
    hPlan.setDriverHandler(cmd => {
      if (cmd.type === 'init') hPlan.pushDriverEvent({ type: 'ready', sessionId: 's2', resumed: false })
      else if (cmd.type === 'prompt') hPlan.pushDriverEvent(permEvent)
      else if (cmd.type === 'permission_response') {
        hPlan.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })
    await hPlan.runTurnStep({ turnId: 'p2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(hPlan.askCalls.length).toBe(0)
    expect(hPlan.sentToDriver.find(c => c.type === 'permission_response')?.optionId).toBe('opt_deny')

    // default mode -> prompts via $.ui.ask
    const hDef = makeMainHarness({
      engineMode: 'default',
      askReply: 'Allow once',
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'run tests' }] }],
    })
    await hDef.fire('session.start', { isInteractive: true })
    hDef.setDriverHandler(cmd => {
      if (cmd.type === 'init') hDef.pushDriverEvent({ type: 'ready', sessionId: 's3', resumed: false })
      else if (cmd.type === 'prompt') hDef.pushDriverEvent(permEvent)
      else if (cmd.type === 'permission_response') {
        hDef.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })
    await hDef.runTurnStep({ turnId: 'p3', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(hDef.askCalls.length).toBe(1)
    expect(hDef.sentToDriver.find(c => c.type === 'permission_response')?.optionId).toBe('opt_allow')
  })

  test('session.compact resets ACP session and session.end shuts down driver cleanly', async () => {
    const h = makeMainHarness({
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'hi' }] }],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-c1', resumed: false })
      else if (cmd.type === 'prompt') {
        h.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      } else if (cmd.type === 'reset_session') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-c2', resumed: false })
      }
    })
    await h.runTurnStep({ turnId: 'c1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })

    await h.fire('session.compact', { trigger: 'manual', messages: [] }, undefined, {
      summary: 'compacted summary',
    })
    expect(h.sentToDriver.some(c => c.type === 'reset_session')).toBe(true)
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({
      acpSessionId: 'acp-c2',
    })

    await h.fire('session.end', { reason: 'clear' })
    expect(h.sentToDriver.some(c => c.type === 'shutdown')).toBe(true)
    expect(h.closedCount).toBe(1)
  })
})
