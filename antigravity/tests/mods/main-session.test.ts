import { describe, expect, test } from 'claude-code/testing'
import type { EngineInterface, On, ToolInfo, TurnStepChunk, TurnStepResult } from 'claude-code'
import { register } from '../../hooks/mods/register'
import {
  MAIN_NEON_MODEL_ID,
  MAIN_NEON_MODEL_NAME,
  CODE_MODE_TOOL,
  boundMcpContentForIpc,
  callableTools,
  boundPromptBlocksForIpc,
  buildHarnessCatalog,
  buildSystemPromptAppend,
  classifySystemReminder,
  extractLatestUserPromptBlocks,
  extractToolResultsFromMessages,
  extractTrailingUserSteerBlocks,
  isMainNeonModel,
  mapEngineModeToAcpMode,
  mapMcpCallToClaudeTool,
  resolveMainNeonModelId,
  toTurnUsage,
  utf8ByteLength,
  NEON_COMPACT_SUMMARY_PREAMBLE,
  AUTO_COMPACT_CONTINUATION_PROMPT,
  buildHandoffBlocks,
  buildNeonCompactPrompt,
  resolveSyncedMsgCount,
  SYNCED_THROUGH_SUMMARY,
  parseNeonEngineRequest,
  isPromptSuggestionRequest,
  progressLabelFor,
  buildAnthropicTextResponse,
  toHarnessMcpToolName,
  formatNeonToolHistoryForClaude,
  extractLatestCompactionSummary,
  findRewindCheckpoint,
  extractAdditionalDirectories,
  extractNestedMemoryPathsFromText,
  isInstructionFileInContext,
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
  failSendOnType?: string
  hookEnv?: Record<string, string>
  composedSections?: Array<{ id: string; text: string; scope: 'shared' | 'session' }>
  /** What `$.prompt.compose` answers, by its argument (default: `composedSections`). */
  compose?: (args?: { tools?: readonly string[] }) => Array<{ id: string; text: string; scope: 'shared' | 'session' }>
  agentCall?: (args: { tool: string; input: Record<string, unknown> }) => Record<string, unknown>
  modelReplies?: Array<{ isAnswered: boolean; text?: string; reason?: string }>
  httpFetch?: (url: string, init: Record<string, unknown>) => Promise<{ status: number; ok: boolean; headers: Record<string, string>; text: string }>
  ancestors?: (req: { names: readonly string[]; of?: string; below?: string }) => Array<{
    dir: string
    name: string
    content: string
    parts: Array<{ path: string; content: string }>
  }>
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

  const opened: Array<{ argv: readonly string[]; cwd?: string; env?: Record<string, string> }> = []
  const sentToDriver: Record<string, unknown>[] = []
  const appendedRows: Record<string, unknown>[] = []
  const agentCalls: Array<{ tool: string; input: Record<string, unknown> }> = []
  const abortedTurns: string[] = []
  const askCalls: Array<{ question: string; options?: unknown }> = []
  const logs: string[] = []
  const requeuedPrompts: string[] = []
  let tickFn: (() => void) | undefined
  let closedCount = 0
  let invalidations = 0
  const currentMessages = [...(opts.apiMessages ?? [])]
  const modelCalls: Record<string, unknown>[] = []
  const ancestorCalls: Array<{ names: readonly string[]; of?: string; below?: string }> = []
  const modelReplies = [...(opts.modelReplies ?? [])]
  let lastTurnStepNextArg: Record<string, unknown> | undefined
  let sessionIdNow = opts.sessionId ?? 'claude-sess-1'
  let cwdNow = opts.cwd ?? '/repo'
  let nextOriginPlugin = 'engine'
  const httpCalls: Array<{ url: string; init: Record<string, unknown> }> = []
  const sessionTools: ToolInfo[] = opts.tools ?? [
    { name: 'Read', description: 'Read file', mcp: false },
    { name: 'Bash', description: 'Run bash', mcp: false },
    { name: 'Agent', description: 'Spawn subagent', mcp: false },
    { name: 'SendMessage', description: 'Message agent', mcp: false },
    { name: 'TaskStop', description: 'Stop task', mcp: false },
    { name: 'Skill', description: 'Invoke skill', mcp: false },
    { name: 'mcp__sminos__AskUserQuestion', description: 'Ask user a question', mcp: true },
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
    model: {
      complete: async (req: Record<string, unknown>) => {
        modelCalls.push(req)
        return modelReplies.shift() ?? { isAnswered: true, text: 'agent summary' }
      },
    },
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
      call: async (args: { tool: string; input: Record<string, unknown> }) => {
        agentCalls.push(args)
        return opts.agentCall?.(args) ?? { result: 'ok', text: 'ok' }
      },
    },
    turn: {
      abort: async (args: { turnId: string }) => {
        abortedTurns.push(args.turnId)
      },
    },
    tool: {
      list: async () => sessionTools,
    },
    fs: {
      ancestors: async (req: { names: readonly string[]; of?: string; below?: string }) => {
        ancestorCalls.push(req)
        return opts.ancestors?.(req) ?? []
      },
    },
    session: {
      cwd: async () => cwdNow,
      id: async () => sessionIdNow,
      model: async () => opts.initialModel ?? 'claude-opus-5-5',
      messages: async (args?: Record<string, unknown>) => {
        if (args && typeof args.name === 'string') {
          const wanted = args.name
          return appendedRows
            .map((r, i) => ({ rec: r.message as Record<string, unknown>, uuid: `row-${i + 1}` }))
            .filter(x => x.rec && x.rec.name === wanted)
            .map(x => ({
              role: 'user' as const,
              text: Array.isArray(x.rec.content)
                ? (x.rec.content as Array<{ text?: string }>).map(b => b.text ?? '').join('\n')
                : '',
              toolUses: [],
              uuid: x.uuid,
              name: wanted,
              data: x.rec.data,
            }))
        }
        if (args && args.as === 'api') return currentMessages
        return currentMessages.map(m => ({
          role: m.role,
          text: m.content
            .filter(b => b.type === 'text' && typeof b.text === 'string')
            .map(b => String(b.text))
            .join('\n'),
          toolUses: m.content
            .filter(b => b.type === 'tool_use' && typeof b.name === 'string')
            .map(b => ({ tool: String(b.name), tool_use_id: String(b.id ?? ''), input: (b.input ?? {}) as Record<string, unknown> })),
        }))
      },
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
      delete: async (key: string) => {
        storeMap.delete(key)
      },
    },
    http: {
      fetch: async (url: string, init: Record<string, unknown>) => {
        httpCalls.push({ url, init })
        if (!opts.httpFetch) throw new Error('no http')
        return opts.httpFetch(url, init)
      },
    },
    clock: {
      every: (_ms: number, fn: () => void) => {
        tickFn = fn
        return () => undefined
      },
      after: () => () => undefined,
    },
    prompt: {
      submit: async (args: { text: string }) => {
        requeuedPrompts.push(args.text)
        return { text: args.text }
      },
      compose: async (args?: { tools?: readonly string[] }) => ({
        sections: opts.compose?.(args) ?? opts.composedSections ?? [],
      }),
    },
    process: {
      open: async (args: { argv: readonly string[]; cwd?: string; env?: Record<string, string> }) => {
        opened.push(args)
        return { token: 'driver-token' as never, pid: 777 }
      },
      send: async (args: { text: string }) => {
        for (const line of args.text.split('\n')) {
          if (!line.trim()) continue
          const cmd = JSON.parse(line) as Record<string, unknown>
          if (opts.failSendOnType && cmd.type === opts.failSendOnType) {
            throw new Error(`simulated IPC send failure for ${cmd.type}`)
          }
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
      hookEnv: async () => opts.hookEnv ?? {},
      run: async () => ({ exitCode: 0, stdout: '', stderr: '' }),
    },
    ui: {
      log: (text: string) => {
        logs.push(text)
      },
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
    signal?: AbortSignal,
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
      { signal: signal ?? new AbortController().signal, origin: { plugin: nextOriginPlugin } },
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
      async function* (arg: Record<string, unknown>) {
        passedThrough = true
        lastTurnStepNextArg = arg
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
    agentCalls,
    abortedTurns,
    askCalls,
    logs,
    requeuedPrompts,
    currentMessages,
    modelCalls,
    ancestorCalls,
    get lastTurnStepNextArg() {
      return lastTurnStepNextArg
    },
    tick() {
      tickFn?.()
    },
    get closedCount() {
      return closedCount
    },
    get invalidations() {
      return invalidations
    },
    httpCalls,
    setSessionId(id: string) {
      sessionIdNow = id
    },
    setCwd(next: string) {
      cwdNow = next
    },
    setNextOrigin(plugin: string) {
      nextOriginPlugin = plugin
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
  test('pure helpers: model matching, effort/mode mapping, catalog schemas (dialog vs question sheet), handoff with to-human reports, scoped binary tool_results, IPC bounding', () => {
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

    // Dialog AskUserQuestion schema
    const dialogCatalog = buildHarnessCatalog([
      { name: 'Read', description: 'Read file', mcp: false },
      { name: 'Bash', description: 'Run shell', mcp: false },
      { name: 'Agent', description: 'Spawn subagent', mcp: false },
      { name: 'mcp__to-human__message', description: 'Send message', mcp: true },
      { name: 'mcp__sminos__AskUserQuestion', description: 'Ask user in dialog', mcp: true },
      { name: 'mcp__antigravity__internal', description: 'Own tool', mcp: true },
      { name: 'mcp__plugin_exa_exa__web_search_exa', description: 'Exa search', mcp: true },
    ])
    expect(dialogCatalog.askToolMode).toBe('dialog')
    const dialogAsk = dialogCatalog.tools.find(t => t.name === 'claude_ask_user')
    expect((dialogAsk?.inputSchema.properties as Record<string, unknown>).questions).toBeDefined()
    expect(dialogCatalog.tools.map(t => t.name)).not.toContain('Read')
    expect(dialogCatalog.tools.map(t => t.name)).not.toContain('Bash')
    expect(dialogCatalog.tools.map(t => t.name)).toContain('claude_bash')
    expect(dialogCatalog.allowedMcpTools.has('mcp__antigravity__internal')).toBe(false)

    // Question sheet AskUserQuestion schema (ask / withdraw)
    const sheetCatalog = buildHarnessCatalog([
      {
        name: 'mcp__sminos__AskUserQuestion',
        description: "Put questions for the human on this session's question sheet.",
        mcp: true,
      },
    ])
    expect(sheetCatalog.askToolMode).toBe('sheet')
    const sheetAsk = sheetCatalog.tools.find(t => t.name === 'claude_ask_user')
    const sheetProps = sheetAsk?.inputSchema.properties as Record<string, unknown>
    expect(sheetProps.ask).toBeDefined()
    expect(sheetProps.withdraw).toBeDefined()
    expect(sheetProps.questions).toBeUndefined()

    // Handoff preserves delivered to-human report text and omits failed to-human calls
    const blocks = extractLatestUserPromptBlocks(
      [
        { role: 'user', content: [{ type: 'text', text: 'Analyze perf' }] },
        {
          role: 'assistant',
          content: [
            {
              type: 'tool_use',
              id: 'tu_msg_ok',
              name: 'mcp__to-human__message',
              input: { text: 'Root cause is O(n^2) loop in parser.ts', final: true },
            },
            {
              type: 'tool_use',
              id: 'tu_msg_fail',
              name: 'mcp__to-human__message',
              input: { text: 'Rejected draft', final: true },
            },
            { type: 'text', text: 'Message sent to the human.' },
          ],
        },
        {
          role: 'user',
          content: [
            { type: 'tool_result', tool_use_id: 'tu_msg_ok', content: 'sent', is_error: false },
            { type: 'tool_result', tool_use_id: 'tu_msg_fail', content: 'denied', is_error: true },
          ],
        },
        {
          role: 'user',
          content: [
            { type: 'text', text: '<system-reminder>\nnoise\n</system-reminder>' },
            { type: 'text', text: 'Now Neon optimize it' },
            { type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'QUJD' } },
          ],
        },
      ],
      0,
      true,
    )
    expect(blocks.length).toBe(3)
    const handoffText = (blocks[0] as { text: string }).text
    expect(handoffText).toContain('Root cause is O(n^2) loop in parser.ts')
    expect(handoffText).not.toContain('Rejected draft')
    expect(handoffText).not.toContain('Message sent to the human.')
    expect(blocks[1]).toEqual({ type: 'text', text: 'Now Neon optimize it' })
    expect(blocks[2]).toEqual({ type: 'image', data: 'QUJD', mimeType: 'image/png' })

    // Scoped tool_result lookup preserves images & non-text markers and ignores older turns
    const scoped = extractToolResultsFromMessages(
      [
        { role: 'assistant', content: [{ type: 'tool_use', id: 'tu_old', name: 'Agent', input: {} }] },
        { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'tu_old', content: 'STALE', is_error: false }] },
        { role: 'assistant', content: [{ type: 'tool_use', id: 'tu_cur', name: 'AskUserQuestion', input: {} }] },
        {
          role: 'user',
          content: [
            {
              type: 'tool_result',
              tool_use_id: 'tu_cur',
              content: [
                { type: 'text', text: 'See screenshot' },
                { type: 'image', source: { type: 'base64', media_type: 'image/jpeg', data: 'AA==' } },
                { type: 'document', source: {} },
              ],
              is_error: false,
            },
          ],
        },
      ],
      new Set(['tu_cur']),
    )
    expect(scoped.get('tu_cur')).toEqual({
      content: [
        { type: 'text', text: 'See screenshot' },
        { type: 'image', data: 'AA==', mimeType: 'image/jpeg' },
        { type: 'text', text: '[non-text tool result block: document]' },
      ],
      isError: false,
    })

    // Missing result in current turn does NOT fall back to older turn with same ID
    const noStale = extractToolResultsFromMessages(
      [
        { role: 'assistant', content: [{ type: 'tool_use', id: 'tu_dup', name: 'Agent', input: {} }] },
        { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'tu_dup', content: 'OLD', is_error: false }] },
        { role: 'assistant', content: [{ type: 'tool_use', id: 'tu_dup', name: 'Agent', input: {} }] },
      ],
      new Set(['tu_dup']),
    )
    expect(noStale.size).toBe(0)

    // Trailing steer extraction
    const steer = extractTrailingUserSteerBlocks([
      { role: 'assistant', content: [{ type: 'tool_use', id: 'tu_1', name: 'Agent', input: {} }] },
      {
        role: 'user',
        content: [
          { type: 'tool_result', tool_use_id: 'tu_1', content: 'done' },
          { type: 'text', text: '<system-reminder>\nstanding\n</system-reminder>' },
          { type: 'text', text: 'Also check edge case B' },
        ],
      },
    ])
    expect(steer).toEqual([{ type: 'text', text: 'Also check edge case B' }])

    // IPC payload bounding drops oversized base64 image with explicit marker
    const huge = 'A'.repeat(3_500_000)
    const bounded = boundPromptBlocksForIpc([
      { type: 'text', text: 'hello' },
      { type: 'image', data: huge, mimeType: 'image/png' },
    ])
    expect(bounded[1]?.type).toBe('text')
    expect((bounded[1] as { text: string }).text).toContain('image omitted')

    const boundedRes = boundMcpContentForIpc([{ type: 'image', data: huge, mimeType: 'image/png' }])
    expect(boundedRes[0]?.type).toBe('text')
    expect((boundedRes[0] as { text: string }).text).toContain('omitted')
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

  test('passes non-Neon models straight through and redirects subagent steps that inherit Neon', async () => {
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
    // A fork inheriting Neon cannot send the Neon id to Anthropic: it runs on a Claude model.
    expect(h.lastTurnStepNextArg?.model).toBe('opus')

    const r3 = await h.runTurnStep({
      turnId: 't3',
      index: 0,
      model: 'claude-sonnet-5-5',
      agentId: 'subagent-2',
      messageCount: 1,
    })
    expect(r3.passedThrough).toBe(true)
    expect(h.lastTurnStepNextArg?.model).toBe('claude-sonnet-5-5')

    const hSub = makeMainHarness({ initialEnv: { CLAUDE_CODE_SUBAGENT_MODEL: 'sonnet' } })
    await hSub.fire('session.start', { isInteractive: true })
    await hSub.runTurnStep({ turnId: 't4', index: 0, model: MAIN_NEON_MODEL_ID, agentId: 'fork-9', messageCount: 1 })
    expect(hSub.lastTurnStepNextArg?.model).toBe('sonnet')
  })

  test('starts Neon on e.index > 0 when an outer hook handled step 0, persists syncedMsgCount, and replays unsynced turns on resume', async () => {
    // Pre-seed a stored resumed ACP session whose last synced count was 2, while transcript now has 5 messages (Claude ran turns 2..3!)
    const h = makeMainHarness({
      storedSessions: {
        'mainAcpSession:claude-sess-1': {
          acpSessionId: 'acp-resumed-1',
          cwd: '/repo',
          syncedMsgCount: 2,
          updatedAt: Date.now(),
        },
      },
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: 'Turn 0 (already in ACP)' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'Reply 0 (already in ACP)' }] },
        { role: 'user', content: [{ type: 'text', text: 'Turn 1 on Claude' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'Claude reply after reload' }] },
        { role: 'user', content: [{ type: 'text', text: 'Back to Neon after synthetic Read' }] },
      ],
    })
    await h.fire('session.start', { isInteractive: true })

    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-resumed-1', resumed: true })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'Resumed and saw Claude context.' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })

    // First step Antigravity sees is index: 1 (outer hook answered index: 0)
    const res = await h.runTurnStep({
      turnId: 't-step1-start',
      index: 1,
      model: MAIN_NEON_MODEL_ID,
      messageCount: 5,
    })
    expect(res.result.answer).toBe('Resumed and saw Claude context.')
    const promptCmd = h.sentToDriver.find(c => c.type === 'prompt')
    const promptBlocks = promptCmd?.prompt as Array<{ type: string; text?: string }>
    expect(promptBlocks.length).toBe(2)
    expect(promptBlocks[0]?.text).toContain('Claude reply after reload')
    expect(promptBlocks[0]?.text).not.toContain('already in ACP')
    expect(promptBlocks[1]?.text).toBe('Back to Neon after synthetic Read')

    await h.fire('turn.complete', { turnId: 't-step1-start', reason: 'answer' })
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({
      acpSessionId: 'acp-resumed-1',
      syncedMsgCount: 5,
    })
  })

  test('MCP bridge pause/resume forwards steering text, ignores stale turn.complete, and handles send failure without falling through', async () => {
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
            { callId: 'mcp_bad', name: 'claude_mcp_call', arguments: { tool: 'Bash', input: { command: 'ls' } } },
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

    const step0 = await h.runTurnStep({
      turnId: 't-mcp-1',
      index: 0,
      model: MAIN_NEON_MODEL_ID,
      messageCount: 1,
    })
    expect(step0.result.stopReason).toBe('tool_use')
    const toolChunk = step0.chunks.find(c => c.kind === 'tool')
    const toolUseId = toolChunk && toolChunk.kind === 'tool' ? toolChunk.id : ''
    expect(toolUseId).toMatch(/^toolu_agy_[a-z0-9]+_1_mcp_good$/)

    // Stale turn.complete from an OLD turnId must NOT cancel or clear activeTurn 't-mcp-1'!
    await h.fire('turn.complete', { turnId: 't-old-other', reason: 'aborted' })
    expect(h.sentToDriver.some(c => c.type === 'cancel')).toBe(false)

    // Append matching assistant tool_use + user tool_result AND a mid-turn user steer
    h.currentMessages.push({
      role: 'assistant',
      content: [{ type: 'tool_use', id: toolUseId, name: 'Agent', input: {} }],
    })
    h.currentMessages.push({
      role: 'user',
      content: [
        { type: 'tool_result', tool_use_id: toolUseId, content: 'agent launched: a123', is_error: false },
        { type: 'text', text: 'Please focus on memory usage too' },
      ],
    })

    const step1 = await h.runTurnStep({
      turnId: 't-mcp-1',
      index: 1,
      model: MAIN_NEON_MODEL_ID,
      messageCount: 3,
    })
    const goodRes = h.sentToDriver.find(c => c.type === 'mcp_tool_result' && c.callId === 'mcp_good')
    const sentContent = goodRes?.content as Array<{ type: string; text?: string }>
    expect(sentContent.some(c => c.text === 'agent launched: a123')).toBe(true)
    expect(sentContent.some(c => c.text === 'Please focus on memory usage too')).toBe(true)
    expect(step1.result.stopReason).toBe('end_turn')
    expect(step1.result.answer).toBe('Delegated cleanly!')

    // IPC $.process.send failure must return a clean Neon error end_turn (never fall through to Claude!)
    const hFail = makeMainHarness({
      failSendOnType: 'prompt',
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'trigger send fail' }] }],
    })
    await hFail.fire('session.start', { isInteractive: true })
    hFail.setDriverHandler(cmd => {
      if (cmd.type === 'init') hFail.pushDriverEvent({ type: 'ready', sessionId: 's-fail', resumed: false })
    })
    const failRes = await hFail.runTurnStep({
      turnId: 't-fail',
      index: 0,
      model: MAIN_NEON_MODEL_ID,
      messageCount: 1,
    })
    expect(failRes.passedThrough).toBe(false)
    expect(failRes.result.stopReason).toBe('end_turn')
    expect(failRes.result.answer).toContain('failed to send prompt')
    expect(hFail.closedCount).toBe(1)
  })

  test('to-human: failed claude_message(final: true) still allows fallback delivery, and aborted turn.complete reports error truthfully', async () => {
    // Case 1: claude_message(final: true) is rejected by host -> Neon recovers with plain text -> auto-bridge still delivers!
    const h1 = makeMainHarness({
      tools: [{ name: 'mcp__to-human__message', description: 'Send message', mcp: true }],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Report' }] }],
    })
    await h1.fire('session.start', { isInteractive: true })
    h1.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h1.pushDriverEvent({ type: 'ready', sessionId: 'acp-th-recover', resumed: false })
      } else if (cmd.type === 'prompt') {
        h1.pushDriverEvent({
          type: 'mcp_tool_calls',
          turnSeq: 1,
          calls: [{ callId: 'mcp_empty', name: 'claude_message', arguments: { text: '', final: true } }],
        })
      } else if (cmd.type === 'mcp_tool_result' && cmd.callId === 'mcp_empty') {
        h1.pushDriverEvent({ type: 'text', turnSeq: 1, text: 'Recovered final answer.' })
        h1.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })
    const s0 = await h1.runTurnStep({ turnId: 'th-rec', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    const msgToolId = s0.chunks.find(c => c.kind === 'tool')
    const id = msgToolId && msgToolId.kind === 'tool' ? msgToolId.id : ''
    h1.currentMessages.push({
      role: 'assistant',
      content: [{ type: 'tool_use', id, name: 'mcp__to-human__message', input: { text: '', final: true } }],
    })
    h1.currentMessages.push({
      role: 'user',
      content: [{ type: 'tool_result', tool_use_id: id, content: 'text cannot be empty', is_error: true }],
    })
    const s1 = await h1.runTurnStep({ turnId: 'th-rec', index: 1, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    expect(s1.result.stopReason).toBe('tool_use')
    expect(s1.result.toolUses).toEqual([
      { name: 'mcp__to-human__message', input: { text: 'Recovered final answer.', final: true } },
    ])

    // Case 2: Aborted turn with pending claude_message(final: true) reports isError: true, NOT fabricated 'sent'
    const h2 = makeMainHarness({
      tools: [{ name: 'mcp__to-human__message', description: 'Send message', mcp: true }],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Abort me' }] }],
    })
    await h2.fire('session.start', { isInteractive: true })
    h2.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h2.pushDriverEvent({ type: 'ready', sessionId: 'acp-th-abort', resumed: false })
      } else if (cmd.type === 'prompt') {
        h2.pushDriverEvent({
          type: 'mcp_tool_calls',
          turnSeq: 1,
          calls: [{ callId: 'mcp_aborted', name: 'claude_message', arguments: { text: 'Hi', final: true } }],
        })
      }
    })
    await h2.runTurnStep({ turnId: 'th-ab', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    await h2.fire('turn.complete', { turnId: 'th-ab', reason: 'aborted' })
    const abortRes = h2.sentToDriver.find(c => c.type === 'mcp_tool_result' && c.callId === 'mcp_aborted')
    expect(abortRes?.isError).toBe(true)
  })

  test('permission_request: bypassPermissions/auto auto-allow, default escalates via $.ui.ask, plan denies, long commands log full text and omit allow_always', async () => {
    const longCmd = `echo ${'x'.repeat(1300)}`
    const permEvent = {
      type: 'permission_request',
      turnSeq: 1,
      reqId: 9,
      title: 'Run shell command',
      kind: 'execute',
      command: longCmd,
      options: [
        { optionId: 'opt_allow', name: 'Allow once', kind: 'allow_once' },
        { optionId: 'opt_always', name: 'Allow always', kind: 'allow_always' },
        { optionId: 'opt_deny', name: 'Reject', kind: 'reject_once' },
      ],
    }

    // bypassPermissions -> auto-approves without asking
    const hBypass = makeMainHarness({
      engineMode: 'bypassPermissions',
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'run' }] }],
    })
    await hBypass.fire('session.start', { isInteractive: true })
    hBypass.setDriverHandler(cmd => {
      if (cmd.type === 'init') hBypass.pushDriverEvent({ type: 'ready', sessionId: 's0', resumed: false })
      else if (cmd.type === 'prompt') hBypass.pushDriverEvent(permEvent)
      else if (cmd.type === 'permission_response') {
        hBypass.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })
    await hBypass.runTurnStep({ turnId: 'p0', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(hBypass.askCalls.length).toBe(0)
    expect(hBypass.sentToDriver.find(c => c.type === 'permission_response')?.optionId).toBe('opt_allow')

    // auto mode -> auto-approves without prompting so agy does not raise dialogs in auto mode
    const hAuto = makeMainHarness({
      engineMode: 'auto',
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'run' }] }],
    })
    await hAuto.fire('session.start', { isInteractive: true })
    hAuto.setDriverHandler(cmd => {
      if (cmd.type === 'init') hAuto.pushDriverEvent({ type: 'ready', sessionId: 's1a', resumed: false })
      else if (cmd.type === 'prompt') hAuto.pushDriverEvent(permEvent)
      else if (cmd.type === 'permission_response') {
        hAuto.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })
    await hAuto.runTurnStep({ turnId: 'p1a', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(hAuto.askCalls.length).toBe(0)
    expect(hAuto.sentToDriver.find(c => c.type === 'permission_response')?.optionId).toBe('opt_allow')

    // default mode -> escalates via $.ui.ask (and for >1000-char cmd, logs full command & strips allow_always)
    const hDef = makeMainHarness({
      engineMode: 'default',
      askReply: 'Allow once',
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'run' }] }],
    })
    await hDef.fire('session.start', { isInteractive: true })
    hDef.setDriverHandler(cmd => {
      if (cmd.type === 'init') hDef.pushDriverEvent({ type: 'ready', sessionId: 's1', resumed: false })
      else if (cmd.type === 'prompt') hDef.pushDriverEvent(permEvent)
      else if (cmd.type === 'permission_response') {
        hDef.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })
    await hDef.runTurnStep({ turnId: 'p1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(hDef.askCalls.length).toBe(1)
    expect(hDef.askCalls[0]?.question).toContain('[truncated; full command logged above]')
    expect((hDef.askCalls[0]?.options as { options: string[] }).options).toEqual(['Allow once', 'Reject'])
    expect(hDef.logs.some(l => l.includes(longCmd))).toBe(true)
    expect(hDef.sentToDriver.find(c => c.type === 'permission_response')?.optionId).toBe('opt_allow')

    // plan mode -> auto-denies without asking
    const hPlan = makeMainHarness({
      engineMode: 'plan',
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'run' }] }],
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
  })

  test('session.compact ignores precompute and resets ACP session on real SessionCompacted { messages }, session.end shuts down driver', async () => {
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

    // Precompute must NOT reset ACP session
    await h.fire('session.compact', { trigger: 'precompute', messages: [] }, undefined, {
      messages: [{ role: 'user', text: 'summary' }],
    })
    expect(h.sentToDriver.some(c => c.type === 'reset_session')).toBe(false)

    // Real committed manual compaction returns { messages: [...] } -> resets ACP session!
    await h.fire('session.compact', { trigger: 'manual', messages: [] }, undefined, {
      messages: [{ role: 'user', text: 'summary' }],
    })
    expect(h.sentToDriver.some(c => c.type === 'reset_session')).toBe(true)
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({
      acpSessionId: 'acp-c2',
      syncedMsgCount: 0,
    })

    await h.fire('session.end', { reason: 'clear' })
    expect(h.sentToDriver.some(c => c.type === 'shutdown')).toBe(true)
    expect(h.closedCount).toBe(1)
  })

  test('synthetic Read tool_result on first observed step forwards original user prompt and base64 image attachment', async () => {
    const h = makeMainHarness({
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: 'Prior Claude turn' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'Prior Claude reply' }] },
        { role: 'user', content: [{ type: 'text', text: 'Describe this screenshot' }] },
        {
          role: 'assistant',
          content: [{ type: 'tool_use', id: 'toolu_media_1', name: 'Read', input: { file_path: '/tmp/shot.png' } }],
        },
        {
          role: 'user',
          content: [
            {
              type: 'tool_result',
              tool_use_id: 'toolu_media_1',
              content: [
                { type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'iVBORw0K' } },
                { type: 'text', text: 'Read image /tmp/shot.png' },
              ],
            },
          ],
        },
      ],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-media-1', resumed: false })
      else if (cmd.type === 'prompt') {
        h.pushDriverEvent({ type: 'text', turnSeq: 1, text: 'Looks like a chart.' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })

    // Outer sminos hook handled step 0; Neon first sees index 1
    const res = await h.runTurnStep({ turnId: 't-media-1', index: 1, model: MAIN_NEON_MODEL_ID, messageCount: 5 })
    expect(res.result.answer).toBe('Looks like a chart.')

    const promptCmd = h.sentToDriver.find(c => c.type === 'prompt')
    const blocks = (promptCmd?.prompt ?? []) as Array<{ type: string; text?: string; data?: string; mimeType?: string }>
    // Handoff contains only the truly prior turn, not the current prompt
    expect(blocks[0]?.text).toContain('<claude-session-context>')
    expect(blocks[0]?.text).toContain('Prior Claude reply')
    expect(blocks[0]?.text).not.toContain('Describe this screenshot')
    // Active prompt carries both original user text AND synthetic Read image + text
    expect(blocks.some(b => b.type === 'text' && b.text === 'Describe this screenshot')).toBe(true)
    expect(blocks.some(b => b.type === 'image' && b.data === 'iVBORw0K' && b.mimeType === 'image/png')).toBe(true)
    expect(blocks.some(b => b.type === 'text' && b.text === 'Read image /tmp/shot.png')).toBe(true)
  })

  test('IPC limiter strictly bounds multibyte CJK and escape-heavy serialized commands in UTF-8 bytes', () => {
    const budget = 4096
    // 3-byte UTF-8 CJK + JSON-escaped quotes/newlines
    const cjkAndEscapes = '한글테스트\"\\\n'.repeat(600)
    const promptEnvelope = { type: 'prompt', turnSeq: 7, modelId: 'gemini-4-neon-xhigh', mode: 'accept-edits' }
    const boundedPrompt = boundPromptBlocksForIpc(
      [{ type: 'text', text: cjkAndEscapes }],
      budget,
      promptEnvelope,
    )
    const promptBytes = utf8ByteLength(`${JSON.stringify({ ...promptEnvelope, prompt: boundedPrompt })}\n`)
    expect(promptBytes).toBeLessThanOrEqual(budget)
    expect((boundedPrompt[0] as { text: string }).text).toContain('truncated: exceeded IPC payload limit')

    const resultEnvelope = { type: 'mcp_tool_result', callId: 'mcp_99', isError: false }
    const boundedRes = boundMcpContentForIpc(
      [{ type: 'text', text: cjkAndEscapes }],
      budget,
      resultEnvelope,
    )
    const resBytes = utf8ByteLength(`${JSON.stringify({ ...resultEnvelope, content: boundedRes })}\n`)
    expect(resBytes).toBeLessThanOrEqual(budget)
    expect((boundedRes[0] as { text: string }).text).toContain('truncated: exceeded IPC payload limit')
  })

  test('immediate turn_error (e.g. failed session/set_mode) does not advance syncedMsgCount checkpoint', async () => {
    const h = makeMainHarness({
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: 'first succeeded' }] },
      ],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-ckpt', resumed: false })
      else if (cmd.type === 'prompt' && cmd.turnSeq === 1) {
        h.pushDriverEvent({ type: 'text', turnSeq: 1, text: 'ok' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      } else if (cmd.type === 'prompt' && cmd.turnSeq === 2) {
        h.pushDriverEvent({ type: 'turn_error', turnSeq: 2, message: 'session/set_mode rejected' })
      }
    })

    // Turn 1 succeeds -> checkpoint advances to 2
    await h.runTurnStep({ turnId: 'ckpt-1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'ok' }] })
    await h.fire('turn.complete', { turnId: 'ckpt-1', reason: 'answer' })
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({ syncedMsgCount: 2 })

    // Turn 2 fails immediately on set_mode -> checkpoint MUST stay at 2!
    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'second failed' }] })
    await h.runTurnStep({ turnId: 'ckpt-2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'Antigravity ACP turn failed' }] })
    await h.fire('turn.complete', { turnId: 'ckpt-2', reason: 'answer' })
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({ syncedMsgCount: 2 })
  })

  test('driverless session.compact invalidates durable $.store ACP session checkpoint', async () => {
    const h = makeMainHarness({
      storedSessions: {
        'mainAcpSession:claude-sess-1': { acpSessionId: 'acp-old', cwd: '/repo', syncedMsgCount: 10, updatedAt: 1 },
      },
    })
    await h.fire('session.start', { isInteractive: true })
    expect(h.storeMap.has('mainAcpSession:claude-sess-1')).toBe(true)

    // Real compaction occurs before any Neon turn launched a driver
    await h.fire('session.compact', { trigger: 'manual', messages: [] }, undefined, {
      messages: [{ role: 'user', text: 'compacted' }],
    })
    expect(h.storeMap.has('mainAcpSession:claude-sess-1')).toBe(false)
  })

  test('final-message delivery is confirmed strictly from recorded tool_result (no fabricated sent on answer, keeps sent on post-delivery abort)', async () => {
    // Subcase A: answer completion with NO recorded tool_result must NOT fabricate 'sent'
    const hMissing = makeMainHarness({
      tools: [{ name: 'mcp__to-human__message', description: 'Send message', mcp: true }],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Report' }] }],
    })
    await hMissing.fire('session.start', { isInteractive: true })
    hMissing.setDriverHandler(cmd => {
      if (cmd.type === 'init') hMissing.pushDriverEvent({ type: 'ready', sessionId: 'acp-m1', resumed: false })
      else if (cmd.type === 'prompt') {
        hMissing.pushDriverEvent({
          type: 'mcp_tool_calls',
          turnSeq: 1,
          calls: [{ callId: 'mcp_miss', name: 'claude_message', arguments: { text: 'Hello', final: true } }],
        })
      }
    })
    await hMissing.runTurnStep({ turnId: 'tm-1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    // Transcript has no tool_result for the message call; turn.complete fires with reason='answer'
    await hMissing.fire('turn.complete', { turnId: 'tm-1', reason: 'answer' })
    const missRes = hMissing.sentToDriver.find(c => c.type === 'mcp_tool_result' && c.callId === 'mcp_miss')
    expect(missRes).toBeDefined()
    expect(missRes?.isError).toBe(true)

    // Subcase B: abort AFTER 'sent' was already recorded reports isError: false truthfully
    const hSentThenAbort = makeMainHarness({
      tools: [{ name: 'mcp__to-human__message', description: 'Send message', mcp: true }],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Report' }] }],
    })
    await hSentThenAbort.fire('session.start', { isInteractive: true })
    hSentThenAbort.setDriverHandler(cmd => {
      if (cmd.type === 'init') hSentThenAbort.pushDriverEvent({ type: 'ready', sessionId: 'acp-m2', resumed: false })
      else if (cmd.type === 'prompt') {
        hSentThenAbort.pushDriverEvent({
          type: 'mcp_tool_calls',
          turnSeq: 1,
          calls: [{ callId: 'mcp_sent', name: 'claude_message', arguments: { text: 'Delivered!', final: true } }],
        })
      }
    })
    const step = await hSentThenAbort.runTurnStep({ turnId: 'tm-2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    const toolChunk = step.chunks.find(c => c.kind === 'tool')
    const toolUseId = toolChunk && toolChunk.kind === 'tool' ? toolChunk.id : ''
    hSentThenAbort.currentMessages.push({
      role: 'assistant',
      content: [{ type: 'tool_use', id: toolUseId, name: 'mcp__to-human__message', input: { text: 'Delivered!', final: true } }],
    })
    hSentThenAbort.currentMessages.push({
      role: 'user',
      content: [{ type: 'tool_result', tool_use_id: toolUseId, content: 'sent', is_error: false }],
    })
    await hSentThenAbort.fire('turn.complete', { turnId: 'tm-2', reason: 'aborted' })
    const sentRes = hSentThenAbort.sentToDriver.find(c => c.type === 'mcp_tool_result' && c.callId === 'mcp_sent')
    expect(sentRes).toMatchObject({
      type: 'mcp_tool_result',
      callId: 'mcp_sent',
      isError: false,
      content: [{ type: 'text', text: 'sent' }],
    })
  })


  test('buildHarnessCatalog and mapMcpCallToClaudeTool cover all Claude-host extensions and exclude Antigravity built-ins', () => {
    const catalog = buildHarnessCatalog([
      { name: 'Read', description: 'Read file', mcp: false },
      { name: 'Edit', description: 'Edit file', mcp: false },
      { name: 'Write', description: 'Write file', mcp: false },
      { name: 'Bash', description: 'Run shell', mcp: false },
      { name: 'Grep', description: 'Search', mcp: false },
      { name: 'Glob', description: 'Find', mcp: false },
      { name: 'WebFetch', description: 'Fetch', mcp: false },
      { name: 'WebSearch', description: 'Search web', mcp: false },
      { name: 'ListAgents', description: 'List agents', mcp: false },
      { name: 'Workflow', description: 'Run workflow', mcp: false },
      { name: 'Monitor', description: 'Watch events', mcp: false },
      { name: 'CronCreate', description: 'Create cron', mcp: false },
      { name: 'CronDelete', description: 'Delete cron', mcp: false },
      { name: 'CronList', description: 'List cron', mcp: false },
      { name: 'EnterWorktree', description: 'Enter wt', mcp: false },
      { name: 'ExitWorktree', description: 'Exit wt', mcp: false },
      { name: 'EnterPlanMode', description: 'Enter plan', mcp: false },
      { name: 'ExitPlanMode', description: 'Exit plan', mcp: false },
      { name: 'ListMcpResourcesTool', description: 'List res', mcp: false },
      { name: 'ReadMcpResourceTool', description: 'Read res', mcp: false },
    ])
    const names = catalog.tools.map(t => t.name)
    for (const expected of [
      'claude_list_agents',
      'claude_workflow',
      'claude_monitor',
      'claude_cron_create',
      'claude_cron_delete',
      'claude_cron_list',
      'claude_enter_plan_mode',
      'claude_exit_plan_mode',
      'claude_list_mcp_resources',
      'claude_read_mcp_resource',
    ]) {
      expect(names).toContain(expected)
    }
    // Built-in file tools AND mid-turn worktree switches are withheld; shell is Claude's Bash
    expect(names).toContain('claude_bash')
    for (const forbidden of [
      'Read',
      'Edit',
      'Write',
      'Bash',
      'Grep',
      'Glob',
      'WebFetch',
      'WebSearch',
      'claude_enter_worktree',
      'claude_exit_worktree',
    ]) {
      expect(names).not.toContain(forbidden)
    }

    expect(
      mapMcpCallToClaudeTool({ callId: '1', name: 'claude_workflow', arguments: { name: 'doperpowers:code-review' } }, catalog),
    ).toEqual({ toolName: 'Workflow', input: { name: 'doperpowers:code-review' }, isFinalToHumanMessage: false })
    expect(
      mapMcpCallToClaudeTool({ callId: '2', name: 'claude_monitor', arguments: { description: 'watch', timeout_ms: 5000, command: 'echo hi' } }, catalog),
    ).toEqual({ toolName: 'Monitor', input: { description: 'watch', timeout_ms: 5000, command: 'echo hi' }, isFinalToHumanMessage: false })
    const wtRejected = mapMcpCallToClaudeTool({ callId: '3', name: 'claude_enter_worktree', arguments: { name: 'feat' } }, catalog)
    expect('error' in wtRejected).toBe(true)
    // Disabled tool (Agent not in sessionTools above) returns clean error
    const missing = mapMcpCallToClaudeTool({ callId: '4', name: 'claude_agent', arguments: { description: 'x', prompt: 'y' } }, catalog)
    expect('error' in missing).toBe(true)
  })

  test('without sminos, Neon advertises and routes native agent messaging and discovery', () => {
    const catalog = buildHarnessCatalog([
      { name: 'SendMessage', description: 'Message an agent', mcp: false },
      { name: 'ListAgents', description: 'List agents', mcp: false },
    ])
    const prompt = buildSystemPromptAppend({ catalog }).text
    const names = catalog.tools.map(t => t.name)
    for (const [name, toolName, input] of [
      ['claude_send_message', 'SendMessage', { to: 'worker', message: 'hi' }],
      ['claude_list_agents', 'ListAgents', {}],
    ] as const) {
      expect(names).toContain(name)
      expect(prompt).toContain(`${toolName} -> ${name}`)
      expect(mapMcpCallToClaudeTool({ callId: name, name, arguments: input }, catalog))
        .toEqual({ toolName, input, isFinalToHumanMessage: false })
    }
    expect(names).not.toContain('claude_message_agent')
    expect(prompt).not.toContain('claude_agent_registry')
  })

  test('Neon advertises and routes sminos tools separately from the to-human message tool', () => {
    const mappings = [
      ['claude_message_agent', 'MessageAgent', { to: ['worker', '@peer'], message: 'hi' }, ['to', 'message']],
      ['claude_spawn_thread', 'SpawnThread', { prompt: 'work', name: 'w', channel: ['ops'] }, ['prompt']],
      ['claude_agent_registry', 'AgentRegistry', { scope: 'org', host: 'local', include: 'stopped', filter: 'auth' }, undefined],
      ['claude_list_env', 'ListEnv', { include_retired: true }, undefined],
      ['claude_search_threads', 'SearchThreads', { query: 'auth', scope: 'p1', host: 'local', all: true }, ['query']],
      ['claude_stop_thread', 'StopThread', { target: '@peer', mode: 'retire', purge: true }, ['target']],
    ] as const
    const catalog = buildHarnessCatalog([
      ...mappings.map(([, name]) => ({ name, description: `Host description for ${name}`, mcp: false })),
      { name: 'mcp__to-human__message', description: 'Report to the human', mcp: true },
    ])
    const prompt = buildSystemPromptAppend({ catalog }).text
    for (const [name, toolName, input, required] of mappings) {
      const tool = catalog.tools.find(t => t.name === name)
      expect(tool?.description).toBe(`Host description for ${toolName}`)
      expect(tool!.inputSchema.required).toEqual(required)
      const properties = tool!.inputSchema.properties as Record<string, unknown>
      for (const key of Object.keys(input)) expect(properties[key]).toBeDefined()
      expect(tool!._meta?.['antigravity/alwaysLoad'] === true).toBe(toolName === 'MessageAgent' || toolName === 'SpawnThread')
      expect(prompt).toContain(`${toolName} -> ${name}`)
      expect(mapMcpCallToClaudeTool({ callId: name, name, arguments: input }, catalog))
        .toEqual({ toolName, input, isFinalToHumanMessage: false })
    }
    expect(catalog.tools.map(t => t.name)).toContain('claude_message')
    const report = { text: 'done', final: true }
    expect(mapMcpCallToClaudeTool({ callId: 'report', name: 'claude_message', arguments: report }, catalog))
      .toEqual({ toolName: 'mcp__to-human__message', input: report, isFinalToHumanMessage: true })
    for (const name of ['claude_send_message', 'claude_list_agents']) {
      expect(catalog.tools.map(t => t.name)).not.toContain(name)
      expect(prompt).not.toContain(name)
      expect('error' in mapMcpCallToClaudeTool({ callId: name, name, arguments: {} }, catalog)).toBe(true)
    }
  })

  test('the pool can still contain SendMessage when sminos hides it at tool.offer', () => {
    const catalog = buildHarnessCatalog([
      { name: 'SendMessage', description: 'Native agent messaging', mcp: false },
      { name: 'MessageAgent', description: 'Message peers', mcp: false },
    ])
    expect(catalog.tools.map(t => t.name)).toEqual(['claude_message_agent'])
    expect('error' in mapMcpCallToClaudeTool({ callId: 'native', name: 'claude_send_message', arguments: {} }, catalog)).toBe(true)
    const prompt = buildSystemPromptAppend({ catalog }).text
    expect(prompt).toContain('MessageAgent -> claude_message_agent')
    expect(prompt).not.toContain('claude_send_message')
    expect(prompt).not.toContain('claude_spawn_thread')
  })

  describe('code mode (the code-mode plugin hides every tool but its REPL and the kept few)', () => {
    const POOL: ToolInfo[] = [
      ...['Bash', 'Agent', 'ListEnv', 'Monitor', 'TaskStop', 'Skill', 'Workflow'].map(name => ({ name, description: name, mcp: false })),
      { name: 'mcp__web__fetch', description: 'Fetch a page', mcp: true },
      { name: 'mcp__to-human__message', description: 'Message the human', mcp: true },
      { name: CODE_MODE_TOOL, description: 'Run a script', mcp: true },
    ]

    /** A Neon turn whose first event is `calls`; later steps answer with text. */
    function codeModeHarness(calls: Array<{ callId: string; name: string; arguments: Record<string, unknown> }>, opts: MainHarnessOpts = {}) {
      const h = makeMainHarness({
        initialModel: MAIN_NEON_MODEL_ID,
        tools: POOL,
        apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'go' }] }],
        // As code mode answers it: its own prompt while its tool is among the tools composed for.
        compose: args =>
          args?.tools && !args.tools.includes(CODE_MODE_TOOL)
            ? [{ id: 'other-plugin:note', text: 'NATIVE SECTION', scope: 'session' }]
            : [{ id: 'code-mode:repl', text: 'Your one tool is REPL', scope: 'session' }],
        ...opts,
      })
      h.setDriverHandler(cmd => {
        if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-cm', resumed: false })
        if (cmd.type === 'prompt') {
          h.pushDriverEvent({ type: 'prompt_active', turnSeq: cmd.turnSeq })
          h.pushDriverEvent({ type: 'mcp_tool_calls', turnSeq: cmd.turnSeq, calls })
        }
      })
      return h
    }
    const step = (index: number) => ({ turnId: 't1', index, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    const toolIds = (chunks: TurnStepChunk[]) => chunks.flatMap(c => (c.kind === 'tool' ? [c.id] : []))
    const isReplCall = (m: Record<string, unknown>) => m.tool === CODE_MODE_TOOL

    test('Neon is shown only what it can call, and none of code mode\'s instructions', async () => {
      const h = codeModeHarness([{ callId: 'b1', name: 'claude_bash', arguments: { command: 'echo hi' } }])
      await h.runTurnStep(step(0))
      const init = h.sentToDriver.find(c => c.type === 'init')!
      const shown = (init.tools as Array<{ name: string }>).map(t => t.name)
      for (const name of ['claude_bash', 'claude_agent', 'claude_list_env', 'claude_monitor', 'claude_task_stop', 'claude_skill', 'claude_message', 'mcp__web__fetch']) {
        expect(shown).toContain(name)
      }
      expect(shown).not.toContain('claude_workflow')
      expect(shown).not.toContain(CODE_MODE_TOOL)
      const prompt = String(init.systemPromptAppend)
      expect(prompt).toContain('NATIVE SECTION')
      expect(prompt).not.toContain('REPL')
      expect(prompt).not.toContain('claude_workflow')
    })

    test('a hidden tool is emitted under the REPL and answered with the tool\'s own result, as the main conversation\'s call', async () => {
      const input = { command: 'echo hi', description: 'Say hi' }
      const h = codeModeHarness(
        [
          { callId: 'b1', name: 'claude_bash', arguments: input },
          { callId: 'm1', name: 'claude_message', arguments: { text: 'note' } },
        ],
        { agentCall: () => ({ result: { stdout: 'hi' }, text: 'hi', context: ['from a hook'] }) },
      )
      const s0 = await h.runTurnStep(step(0))
      expect(s0.result.toolUses).toEqual([
        { name: CODE_MODE_TOOL, input: { code: `await tools["Bash"](${JSON.stringify(input)})`, description: 'Bash: Say hi' } },
        { name: 'mcp__to-human__message', input: { text: 'note' } },
      ])
      const [bashId] = toolIds(s0.chunks)
      const served = await h.fire('tool.call', { tool: CODE_MODE_TOOL, tool_use_id: bashId }, isReplCall)
      expect(served).toEqual({ result: { result: 'hi', context: ['from a hook'] }, passedThrough: false })
      expect(h.agentCalls).toEqual([{ tool: 'Bash', input }])
    })

    test('a failed tool, a refusal and a plain No reach Neon as errors, and the No ends the turn', async () => {
      const no = "The user doesn't want to proceed with this tool use. STOP what you are doing and wait for the user to tell you how to proceed."
      const answers: Record<string, unknown>[] = [
        { result: 'x', text: '<tool_use_error>No task found</tool_use_error>', isError: true, context: ['PostToolUseFailure says: check the id'] },
        { deny: 'Permission to use Bash has been denied.' },
        { deny: no },
      ]
      const h = codeModeHarness(
        ['a', 'b', 'c'].map(callId => ({ callId, name: 'claude_bash', arguments: { command: 'x' } })),
        { agentCall: () => answers.shift()! },
      )
      const s0 = await h.runTurnStep(step(0))
      const got: unknown[] = []
      for (const id of toolIds(s0.chunks)) {
        expect(h.abortedTurns).toEqual([])
        got.push((await h.fire('tool.call', { tool: CODE_MODE_TOOL, tool_use_id: id }, isReplCall)).result)
      }
      expect(got).toEqual([{ deny: 'No task found\n\nPostToolUseFailure says: check the id' }, { deny: 'Permission to use Bash has been denied.' }, { deny: no }])
      expect(h.abortedTurns).toEqual(['t1'])
    })

    test('a Claude model\'s own REPL call passes through untouched', async () => {
      const h = codeModeHarness([])
      const { passedThrough } = await h.fire('tool.call', { tool: CODE_MODE_TOOL, tool_use_id: 'toolu_01', code: '1' }, isReplCall)
      expect(passedThrough).toBe(true)
      expect(h.agentCalls).toEqual([])
    })

    test('a message tool code mode does not keep offered is carried once the engine has refused it', async () => {
      const message = { callId: 'm1', name: 'claude_message', arguments: { text: 'note' } }
      const h = codeModeHarness([message])
      const s0 = await h.runTurnStep(step(0))
      const [id] = toolIds(s0.chunks)
      h.currentMessages.push(
        { role: 'assistant', content: [{ type: 'tool_use', id, name: 'mcp__to-human__message', input: { text: 'note' } }] },
        {
          role: 'user',
          content: [{ type: 'tool_result', tool_use_id: id, is_error: true, content: '<tool_use_error>Error: No such tool available: mcp__to-human__message</tool_use_error>' }],
        },
      )
      h.setDriverHandler(cmd => {
        if (cmd.type === 'mcp_tool_result') h.pushDriverEvent({ type: 'mcp_tool_calls', turnSeq: 1, calls: [{ ...message, callId: 'm2' }] })
      })
      const s1 = await h.runTurnStep(step(1))
      expect(s1.result.toolUses.map(u => u.name)).toEqual([CODE_MODE_TOOL])
    })

    test('subagents keep native calls and are not shown the REPL, which code mode refuses them', () => {
      const { tools, carried } = callableTools(POOL, new Set(['Monitor']), true)
      expect(carried.size).toBe(0)
      expect(tools.map(t => t.name)).toEqual(POOL.map(t => t.name).filter(n => n !== 'Monitor' && n !== CODE_MODE_TOOL))
    })
  })

  test('synchronizes ACP permission mode via set_mode/mode_set before resuming after EnterPlanMode, and fails cleanly if mode sync fails', async () => {
    const h = makeMainHarness({
      engineMode: 'acceptEdits',
      tools: [
        { name: 'EnterPlanMode', description: 'Enter plan mode', mcp: false },
        { name: 'ExitPlanMode', description: 'Exit plan mode', mcp: false },
      ],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'enter plan' }] }],
    })
    await h.fire('session.start', { isInteractive: true })

    const cmdOrder: string[] = []
    let failModeSync = false
    h.setDriverHandler(cmd => {
      cmdOrder.push(String(cmd.type))
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-plan-sync', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        h.pushDriverEvent({
          type: 'mcp_tool_calls',
          turnSeq,
          calls: [{ callId: 'mcp_plan', name: 'claude_enter_plan_mode', arguments: {} }],
        })
      } else if (cmd.type === 'set_mode') {
        if (failModeSync) {
          h.pushDriverEvent({ type: 'mode_set', reqId: cmd.reqId, ok: false, message: 'plan rejected' })
        } else {
          h.pushDriverEvent({ type: 'mode_set', reqId: cmd.reqId, ok: true })
        }
      } else if (cmd.type === 'mcp_tool_result') {
        h.pushDriverEvent({ type: 'text', turnSeq: 1, text: 'In plan mode now.' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })

    const step0 = await h.runTurnStep({ turnId: 't-plan', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(step0.result.stopReason).toBe('tool_use')
    const toolChunk = step0.chunks.find(c => c.kind === 'tool')
    const toolUseId = toolChunk && toolChunk.kind === 'tool' ? toolChunk.id : ''

    // Simulate Claude Code running EnterPlanMode -> engine.mode is now 'plan'
    h.stateMap.set('engine:mode', 'plan')
    h.currentMessages.push({
      role: 'assistant',
      content: [{ type: 'tool_use', id: toolUseId, name: 'EnterPlanMode', input: {} }],
    })
    h.currentMessages.push({
      role: 'user',
      content: [{ type: 'tool_result', tool_use_id: toolUseId, content: 'Entered plan mode', is_error: false }],
    })

    const step1 = await h.runTurnStep({ turnId: 't-plan', index: 1, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    expect(step1.result.answer).toBe('In plan mode now.')
    // set_mode MUST arrive BEFORE mcp_tool_result!
    const setModeIdx = cmdOrder.indexOf('set_mode')
    const resultIdx = cmdOrder.indexOf('mcp_tool_result')
    expect(setModeIdx).toBeGreaterThan(-1)
    expect(resultIdx).toBeGreaterThan(setModeIdx)
    expect(h.sentToDriver.find(c => c.type === 'set_mode')?.mode).toBe('plan')
    await h.fire('turn.complete', { turnId: 't-plan', reason: 'answer' })

    // Failure case: mode_set ok: false fails turn cleanly and does NOT send mcp_tool_result
    failModeSync = true
    const sentBefore = h.sentToDriver.length
    const step0b = await h.runTurnStep({ turnId: 't-plan-fail', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    const toolChunkB = step0b.chunks.find(c => c.kind === 'tool')
    const toolUseIdB = toolChunkB && toolChunkB.kind === 'tool' ? toolChunkB.id : ''
    h.stateMap.set('engine:mode', 'acceptEdits')
    h.currentMessages.push({
      role: 'assistant',
      content: [{ type: 'tool_use', id: toolUseIdB, name: 'EnterPlanMode', input: {} }],
    })
    h.currentMessages.push({
      role: 'user',
      content: [{ type: 'tool_result', tool_use_id: toolUseIdB, content: 'ok', is_error: false }],
    })
    const step1b = await h.runTurnStep({ turnId: 't-plan-fail', index: 1, model: MAIN_NEON_MODEL_ID, messageCount: 5 })
    expect(step1b.result.stopReason).toBe('end_turn')
    expect(step1b.result.answer).toContain('failed to synchronize permission mode')
    const sentAfter = h.sentToDriver.slice(sentBefore)
    expect(sentAfter.some(c => c.type === 'mcp_tool_result')).toBe(false)
  })

  test('steers only after prompt_active, preserves hook context/pending final report, records accepted steers, and requeues rejected steers', async () => {
    const h = makeMainHarness({
      tools: [{ name: 'mcp__to-human__message', description: 'Send message', mcp: true }],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'long task' }] }],
    })
    await h.fire('session.start', { isInteractive: true })

    let markPromptSent: (() => void) | undefined
    const promptSent = new Promise<void>(resolve => {
      markPromptSent = resolve
    })
    const steerCmds: Array<{ steerId: string; text: string }> = []
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-steer', resumed: false })
      } else if (cmd.type === 'prompt') {
        markPromptSent?.()
      } else if (cmd.type === 'steer') {
        const steerId = String(cmd.steerId)
        const text = String((cmd.prompt as Array<{ text: string }>)[0]?.text ?? '')
        steerCmds.push({ steerId, text })
        if (text.includes('REJECT_ME')) {
          h.pushDriverEvent({ type: 'steer_rejected', turnSeq: cmd.turnSeq, steerId, reason: 'ended' })
        } else {
          h.pushDriverEvent({ type: 'steer_accepted', turnSeq: cmd.turnSeq, steerId })
        }
      }
    })

    const turnPromise = h.runTurnStep({ turnId: 't-steer-1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    await promptSent

    // 0. BEFORE prompt_active arrives, steering MUST pass through to host queue (never drop during setup!)
    const preActive = await h.fire('prompt.submit', {
      turnId: 't-steer-1',
      text: 'During setup',
      wait: false,
      origin: { kind: 'composer' },
    })
    expect(preActive.passedThrough).toBe(true)

    // Driver signals prompt_active
    h.pushDriverEvent({ type: 'prompt_active', turnSeq: 1 })
    for (let i = 0; i < 10; i++) await Promise.resolve()

    // 1. session.receive consumes and steers
    const rx = await h.fire('session.receive', {
      origin: { kind: 'peer' },
      text: '<cross-session-message from="peer">Check CI</cross-session-message>',
    })
    expect(rx.passedThrough).toBe(false)
    expect(rx.result).toEqual({ consumed: 'steered into active Neon ACP turn' })

    // 2. prompt.submit with hook context (e.g. sminos sheet answer) MUST pass through to next(e)
    const psWithCtx = await h.fire('prompt.submit', {
      turnId: 't-steer-1',
      text: 'Answer',
      context: ['<sheet-answer>yes</sheet-answer>'],
      wait: false,
      origin: { kind: 'composer' },
    })
    expect(psWithCtx.passedThrough).toBe(true)

    // 3. prompt.submit with wait: false (no context/attachments/command) steers
    const psSteer = await h.fire('prompt.submit', {
      turnId: 't-steer-1',
      text: 'Also check edge case X',
      wait: false,
      origin: { kind: 'composer' },
    })
    expect(psSteer.passedThrough).toBe(false)
    expect(psSteer.result).toEqual({ text: 'Also check edge case X' })

    // 4. Steer rejected by driver gets requeued into requeueOutbox
    const psRej = await h.fire('prompt.submit', {
      turnId: 't-steer-1',
      text: 'REJECT_ME please retry',
      wait: false,
      origin: { kind: 'composer' },
    })
    expect(psRej.passedThrough).toBe(false)

    // 5. prompt.submit with wait: true, command, or attachments passes through
    expect(
      (await h.fire('prompt.submit', { turnId: 't-steer-1', text: 'Later', wait: true, origin: { kind: 'composer' } }))
        .passedThrough,
    ).toBe(true)
    expect(
      (await h.fire('prompt.submit', { turnId: 't-steer-1', text: '/compact', command: { name: 'compact' }, wait: false, origin: { kind: 'composer' } }))
        .passedThrough,
    ).toBe(true)
    expect(
      (await h.fire('prompt.submit', { turnId: 't-steer-1', text: 'img', attachments: [{ kind: 'image' }], wait: false, origin: { kind: 'composer' } }))
        .passedThrough,
    ).toBe(true)

    // 6. When driver pauses for claude_message(final: true), steering MUST pass through to host queue
    h.pushDriverEvent({
      type: 'mcp_tool_calls',
      turnSeq: 1,
      calls: [{ callId: 'mcp_f1', name: 'claude_message', arguments: { text: 'Final report', final: true } }],
    })
    const step0 = await turnPromise
    expect(step0.result.stopReason).toBe('tool_use')

    const duringFinal = await h.fire('prompt.submit', {
      turnId: 't-steer-1',
      text: 'Wait one more thing',
      wait: false,
      origin: { kind: 'composer' },
    })
    expect(duringFinal.passedThrough).toBe(true)

    // Accepted steers were persisted as antigravity.steer rows
    const steerRows = h.appendedRows.filter(
      r => (r.message as { name?: string })?.name === 'antigravity.steer',
    )
    expect(steerRows.length).toBe(2)

    // Render hook for antigravity.steer draws a dim preview
    const renderedSteer = await h.fire(
      'ui.render',
      { plugin: 'antigravity', component: 'steer', surface: 'terminal', props: { text: 'Also check edge case X' } },
      m => m.plugin === 'antigravity' && m.component === 'steer',
    )
    expect(renderedSteer.passedThrough).toBe(false)

    // Complete turn and tick -> rejected steer is requeued via $.prompt.submit!
    await h.fire('turn.complete', { turnId: 't-steer-1', reason: 'answer' })
    h.tick()
    expect(h.requeuedPrompts).toEqual(['REJECT_ME please retry'])
  })

  test('forwards Claude CLAUDE.md, prompt.compose session sections, and host reminders without duplicating hoisted blocks', async () => {
    expect(classifySystemReminder('Codebase and user instructions are shown below.\n# CLAUDE.md')).toBe('bootstrap')
    expect(classifySystemReminder('# Output Style: doperpowers:to-human\nUse message tool')).toBe('bootstrap')
    expect(classifySystemReminder('SessionStart:startup hook success: sminos: you are seat-1')).toBe('bootstrap')
    expect(classifySystemReminder('Contents of /repo/sub/CLAUDE.md:\nSubdir rule')).toBe('per_turn')
    expect(classifySystemReminder('<task-notification>subagent done</task-notification>')).toBe('per_turn')
    expect(classifySystemReminder('You are powered by the model claude-opus-5-5.')).toBe('drop')
    expect(classifySystemReminder('The following deferred tools are now available via ToolSearch.')).toBe('drop')
    expect(classifySystemReminder('doperpowers:to-human output style is active. Remember to follow...')).toBe('drop')
    expect(classifySystemReminder('While bypass permissions mode is active:\n\nDo your work through the Bash tool')).toBe('drop')

    // Unit check: buildSystemPromptAppend deduplicates CLAUDE.md from prompt.context vs messages[0]
    const built = buildSystemPromptAppend({
      catalog: buildHarnessCatalog([{ name: 'mcp__to-human__message', description: 'Report to the human', mcp: true }]),
      promptContextBlocks: [
        { name: 'claudeMd', text: 'Codebase and user instructions are shown below.\n# Repo Rule: Golden Rule' },
        { name: 'currentDate', text: 'Today\'s date is 2026-12-10.' },
      ],
      composedSections: [
        { id: 'lean_body', scope: 'shared', text: 'CLAUDE_CORE_SHARED_DO_NOT_INCLUDE' },
        { id: 'cua:secrets', scope: 'session', text: 'Secrets: MY_API_KEY' },
        { id: 'pronouns', scope: 'session', text: 'Use they/them when unstated.' },
      ],
      messages: [
        {
          role: 'user',
          content: [
            { type: 'text', text: '<system-reminder>\nCodebase and user instructions are shown below.\n# Repo Rule: Golden Rule\n</system-reminder>' },
            { type: 'text', text: '<system-reminder>\n# Output Style: doperpowers:to-human\nSend reports via message tool.\n</system-reminder>' },
            { type: 'text', text: '<system-reminder>\nSessionStart:startup hook success: sminos: you are test-seat\n</system-reminder>' },
            { type: 'text', text: '<system-reminder>\nToday\'s date is 2026-12-10.\n</system-reminder>' },
            { type: 'text', text: '<system-reminder>\nThe following deferred tools are now available via ToolSearch.\n</system-reminder>' },
            { type: 'text', text: 'Hello Neon' },
          ],
        },
      ],
    })
    expect(built.text).toContain('# Repo Rule: Golden Rule')
    expect(built.text.indexOf('# Repo Rule: Golden Rule')).toBe(built.text.lastIndexOf('# Repo Rule: Golden Rule'))
    expect(built.text).toContain('Secrets: MY_API_KEY')
    expect(built.text).toContain('Use they/them when unstated.')
    expect(built.text).toContain('# Output Style: doperpowers:to-human')
    expect(built.text).toContain('sminos: you are test-seat')
    expect(built.text).not.toContain('CLAUDE_CORE_SHARED_DO_NOT_INCLUDE')
    expect(built.text).not.toContain('ToolSearch')

    // End-to-end through prompt.context + turn.step:
    const h = makeMainHarness({
      composedSections: [
        { id: 'lean_body', scope: 'shared', text: 'SKIP_SHARED' },
        { id: 'devcloud:secrets', scope: 'session', text: 'Secret handle contract' },
      ],
      apiMessages: [
        {
          role: 'user',
          content: [
            { type: 'text', text: '<system-reminder>\nCodebase and user instructions are shown below.\n# Repo CLAUDE.md\n</system-reminder>' },
            { type: 'text', text: '<system-reminder>\nSessionStart:startup hook success: sminos: you are main-seat\n</system-reminder>' },
            { type: 'text', text: '<system-reminder>\nYou are powered by the model claude-opus-5-5.\n</system-reminder>' },
            { type: 'text', text: 'First question' },
          ],
        },
      ],
    })

    // Fire prompt.context before first turn (just like Claude Code does)
    const ctxRes = await h.fire('prompt.context', {
      blocks: [{ name: 'claudeMd', text: 'Codebase and user instructions are shown below.\n# Repo CLAUDE.md' }],
    })
    expect(ctxRes.passedThrough).toBe(true)

    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-ctx-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        h.pushDriverEvent({ type: 'text', turnSeq: cmd.turnSeq, text: 'OK' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq: cmd.turnSeq, stopReason: 'end_turn', usage: null })
      }
    })

    await h.runTurnStep({ turnId: 't-ctx-1', index: 0, model: MAIN_NEON_MODEL_ID, effort: 'high', messageCount: 1 })
    const initCmd = h.sentToDriver.find(c => c.type === 'init') as { systemPromptAppend?: string }
    expect(initCmd.systemPromptAppend).toContain('# Repo CLAUDE.md')
    expect(initCmd.systemPromptAppend).toContain('Secret handle contract')
    expect(initCmd.systemPromptAppend).toContain('sminos: you are main-seat')
    expect(initCmd.systemPromptAppend).not.toContain('SKIP_SHARED')

    // First prompt must NOT duplicate already-hoisted CLAUDE.md / SessionStart reminders
    const prompt1 = h.sentToDriver.find(c => c.type === 'prompt') as { prompt: Array<{ type: string; text?: string }> }
    expect(prompt1.prompt).toEqual([{ type: 'text', text: 'First question' }])

    // Turn 2: nested CLAUDE.md reminder + post-compaction SessionStart:compact reminder MUST be forwarded
    await h.fire('turn.complete', { turnId: 't-ctx-1', reason: 'answer' })
    h.currentMessages.push(
      { role: 'assistant', content: [{ type: 'text', text: 'OK' }] },
      {
        role: 'user',
        content: [
          { type: 'text', text: '<system-reminder>\nContents of /repo/sub/CLAUDE.md:\nNested invariant\n</system-reminder>' },
          { type: 'text', text: '<system-reminder>\nSessionStart:compact hook success: sminos: resumed after compact\n</system-reminder>' },
          { type: 'text', text: 'Second question' },
        ],
      },
    )
    await h.runTurnStep({ turnId: 't-ctx-2', index: 0, model: MAIN_NEON_MODEL_ID, effort: 'high', messageCount: 3 })
    const prompts = h.sentToDriver.filter(c => c.type === 'prompt') as Array<{ prompt: Array<{ type: string; text?: string }> }>
    const prompt2Texts = prompts[1]!.prompt.map(b => b.text ?? '')
    expect(prompt2Texts.some(t => t.includes('Nested invariant'))).toBe(true)
    expect(prompt2Texts.some(t => t.includes('resumed after compact'))).toBe(true)
    expect(prompt2Texts.some(t => t === 'Second question')).toBe(true)
  })

  test('session/resume delivers fresh post-resume SessionStart:resume reminder to Neon', async () => {
    const h = makeMainHarness({
      storedSessions: {
        'mainAcpSession:claude-sess-1': {
          acpSessionId: 'acp-prev',
          cwd: '/repo',
          syncedMsgCount: 2,
          updatedAt: Date.now(),
        },
      },
      apiMessages: [
        {
          role: 'user',
          content: [
            { type: 'text', text: '<system-reminder>\nSessionStart:startup hook success: old startup\n</system-reminder>' },
            { type: 'text', text: 'Earlier prompt' },
          ],
        },
        { role: 'assistant', content: [{ type: 'text', text: 'Earlier reply' }] },
        {
          role: 'user',
          content: [
            { type: 'text', text: '<system-reminder>\nSessionStart:resume hook success: fresh resume notice\n</system-reminder>' },
            { type: 'text', text: 'Continue work' },
          ],
        },
      ],
    })

    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-prev', resumed: true })
      } else if (cmd.type === 'prompt') {
        h.pushDriverEvent({ type: 'text', turnSeq: cmd.turnSeq, text: 'Resumed!' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq: cmd.turnSeq, stopReason: 'end_turn', usage: null })
      }
    })

    await h.runTurnStep({ turnId: 't-res-1', index: 0, model: MAIN_NEON_MODEL_ID, effort: 'high', messageCount: 3 })
    const promptCmd = h.sentToDriver.find(c => c.type === 'prompt') as { prompt: Array<{ type: string; text?: string }> }
    const texts = promptCmd.prompt.map(b => b.text ?? '')
    expect(texts.some(t => t.includes('fresh resume notice'))).toBe(true)
    expect(texts.some(t => t === 'Continue work')).toBe(true)
    expect(texts.some(t => t.includes('old startup'))).toBe(false)
  })

  test('toTurnUsage reports the real ACP context fill instead of the turn-summed prompt usage', () => {
    const summed = { inputTokens: 98_000, outputTokens: 500, cachedReadTokens: 90_000, cachedWriteTokens: 0 }
    expect(toTurnUsage(summed, 'antigravity/gemini-4-neon', 12_000)).toEqual({
      input_tokens: 11_500,
      output_tokens: 500,
      cache_read_input_tokens: 0,
      cache_creation_input_tokens: 0,
      model: 'antigravity/gemini-4-neon',
    })
    // Without a context report, the old mapping stands.
    expect(toTurnUsage(summed, 'm', null)?.cache_read_input_tokens).toBe(90_000)
    expect(toTurnUsage(null, 'm', 4_000)?.input_tokens).toBe(4_000)
  })

  test('a Neon turn reports the last context_usage on tool_use and end_turn stops', async () => {
    const h = makeMainHarness({
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'go' }] }],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-u1', resumed: false })
      else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'context_usage', turnSeq, used: 15_000, size: 1_048_576 })
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'done' })
        h.pushDriverEvent({ type: 'context_usage', turnSeq, used: 16_200, size: 1_048_576 })
        h.pushDriverEvent({
          type: 'turn_done',
          turnSeq,
          stopReason: 'end_turn',
          usage: { inputTokens: 140_000, outputTokens: 200, cachedReadTokens: 120_000 },
        })
      }
    })
    const r = await h.runTurnStep({ turnId: 'u1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(r.result.usage).toMatchObject({ input_tokens: 16_000, output_tokens: 200, cache_read_input_tokens: 0 })
  })

  test('Neon main-session compaction is written by a forked ACP session and reseeds Neon with the summary', async () => {
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: 'Remember ZEBRA-41' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'OK' }] },
      ],
    })
    await h.fire('session.start', { isInteractive: true })
    let resetPrompt = ''
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-main-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'context_usage', turnSeq, used: 42_000, size: 1_048_576 })
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'OK' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      } else if (cmd.type === 'compact') {
        h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: true, text: 'Summary: codeword ZEBRA-41.' })
      } else if (cmd.type === 'reset_session') {
        resetPrompt = String(cmd.systemPromptAppend)
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-main-2', resumed: false })
      }
    })
    await h.runTurnStep({ turnId: 'k1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    await h.fire('turn.complete', { turnId: 'k1', reason: 'answer' })

    // precompute never reaches core's summarizer (which would call Anthropic with the Neon id)
    const pre = await h.fire('session.compact', { trigger: 'precompute', messages: [] })
    expect(pre.passedThrough).toBe(false)
    expect(pre.result).toMatchObject({ skip: expect.any(String) })

    const res = await h.fire('session.compact', { trigger: 'manual', messages: [], instructions: 'Keep the codeword.' })
    expect(res.passedThrough).toBe(false)
    const compactCmd = h.sentToDriver.find(c => c.type === 'compact')
    const compactText = (compactCmd?.prompt as Array<{ text: string }>)[0]!.text
    expect(compactText).toContain('Keep the codeword.')
    expect(compactText).not.toContain('<claude-session-context>')
    const result = res.result as { messages: Array<{ role: string; text: string }>; tokensBefore?: number }
    expect(result.messages.length).toBe(1)
    expect(result.messages[0]!.text.startsWith(NEON_COMPACT_SUMMARY_PREAMBLE)).toBe(true)
    expect(result.messages[0]!.text).toContain('ZEBRA-41')
    expect(result.tokensBefore).toBe(42_000)
    expect(resetPrompt).toContain('Summary: codeword ZEBRA-41.')
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({ acpSessionId: 'acp-main-2' })

    // The next turn hands over nothing already in the seeded system prompt.
    h.currentMessages.splice(0, h.currentMessages.length,
      { role: 'user', content: [{ type: 'text', text: result.messages[0]!.text }] },
      { role: 'user', content: [{ type: 'text', text: 'What was the codeword?' }] },
    )
    await h.runTurnStep({ turnId: 'k2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 2 })
    const prompts = h.sentToDriver.filter(c => c.type === 'prompt')
    const lastPrompt = prompts[prompts.length - 1]!.prompt as Array<{ text: string }>
    expect(lastPrompt.map(b => b.text)).toEqual(['What was the codeword?'])
  })

  test('Neon compaction skips cleanly while a turn runs or when the fork fails, and never falls to core', async () => {
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'hi' }] }],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-f1', resumed: false })
      else if (cmd.type === 'compact') {
        h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: false, message: 'fork refused' })
      }
    })
    const res = await h.fire('session.compact', { trigger: 'auto', messages: [] })
    expect(res.passedThrough).toBe(false)
    expect((res.result as { skip: string }).skip).toContain('fork refused')
    expect(h.sentToDriver.some(c => c.type === 'reset_session')).toBe(false)
  })

  test('a redirected fork compacts with its Claude model over its own conversation', async () => {
    const h = makeMainHarness({ initialModel: MAIN_NEON_MODEL_ID })
    await h.fire('session.start', { isInteractive: true })
    await h.runTurnStep({ turnId: 'f1', index: 0, model: MAIN_NEON_MODEL_ID, agentId: 'fork-1', messageCount: 1 })

    const res = await h.fire('session.compact', { trigger: 'auto', agentId: 'fork-1', messages: [] })
    expect(res.passedThrough).toBe(false)
    expect(h.modelCalls[0]).toMatchObject({ model: 'opus', from: { agentId: 'fork-1' } })
    const msgs = (res.result as { messages: Array<{ text: string }> }).messages
    expect(msgs[0]!.text).toContain('agent summary')

    // An agent that never inherited Neon compacts as core does.
    const other = await h.fire('session.compact', { trigger: 'auto', agentId: 'claude-agent', messages: [] })
    expect(other.passedThrough).toBe(true)
  })

  test('commit-attribution reminders reach Neon once per distinct text', () => {
    const attr = (line: string) =>
      `Attribution for git commits and pull requests you create from here on (this replaces Claude Code's own earlier attribution guidance):\n- End git commit messages with:\n${line}`
    expect(classifySystemReminder(attr('Sminos-Session: a#1'))).toBe('bootstrap')
    const built = buildSystemPromptAppend({
      catalog: buildHarnessCatalog([]),
      messages: [{ role: 'user', content: [{ type: 'text', text: `<system-reminder>\n${attr('Sminos-Session: a#1')}\n</system-reminder>` }] }],
    })
    expect(built.text).toContain('Sminos-Session: a#1')
    const injected = { texts: built.injectedBootstrapTexts, hasClaudeMd: false, hasDate: false }
    const blocks = extractLatestUserPromptBlocks(
      [{
        role: 'user',
        content: [
          { type: 'text', text: `<system-reminder>\n${attr('Sminos-Session: a#1')}\n</system-reminder>` },
          { type: 'text', text: `<system-reminder>\n${attr('Sminos-Session: b#2')}\n</system-reminder>` },
          { type: 'text', text: 'commit it' },
        ],
      }],
      0,
      true,
      injected,
    )
    expect(blocks.map(b => (b.type === 'text' ? b.text : ''))).toEqual([
      `<system-reminder>\n${attr('Sminos-Session: b#2')}\n</system-reminder>`,
      'commit it',
    ])
  })

  test('a compaction summary is handed to a fresh Neon session even with no assistant turn after it', () => {
    const blocks = buildHandoffBlocks(
      [
        { role: 'user', content: [{ type: 'text', text: 'This session is being continued from a previous conversation that ran out of context. Summary: ZEBRA-41.' }] },
        { role: 'user', content: [{ type: 'text', text: 'next' }] },
      ],
      0,
      1,
      16_000,
    )
    expect(blocks.length).toBe(1)
    expect((blocks[0] as { text: string }).text).toContain('<conversation-summary>')
    expect((blocks[0] as { text: string }).text).toContain('ZEBRA-41')
    expect(buildNeonCompactPrompt('extra', 'User: hi')).toContain('<claude-session-context>')
  })
  test('shell is Claude Code\'s Bash: claude_bash forwards its arguments whole to a real Bash call and the preamble says so', () => {
    const catalog = buildHarnessCatalog([
      { name: 'Bash', description: 'Executes a given bash command and returns its output.', mcp: false },
      { name: 'Monitor', description: 'Watch', mcp: false },
      { name: 'TaskStop', description: 'Stop', mcp: false },
    ])
    const bash = catalog.tools.find(t => t.name === 'claude_bash')
    expect(bash).toBeDefined()
    expect(bash!.description).toContain('Executes a given bash command')
    const props = bash!.inputSchema.properties as Record<string, unknown>
    for (const key of ['command', 'description', 'timeout', 'run_in_background', 'dangerouslyDisableSandbox']) {
      expect(props[key]).toBeDefined()
    }
    expect(bash!.inputSchema.required).toEqual(['command'])
    const input = { command: 'sleep 1; echo done', run_in_background: true, description: 'Wait then print', someFutureField: 1 }
    expect(mapMcpCallToClaudeTool({ callId: 'b1', name: 'claude_bash', arguments: input }, catalog)).toEqual({
      toolName: 'Bash',
      input,
      isFinalToHumanMessage: false,
    })
    // A session without Bash (e.g. --tools restricted) offers no shell and refuses the call.
    const noBash = buildHarnessCatalog([{ name: 'Monitor', description: 'Watch', mcp: false }])
    expect(noBash.tools.map(t => t.name)).not.toContain('claude_bash')
    expect('error' in mapMcpCallToClaudeTool({ callId: 'b2', name: 'claude_bash', arguments: { command: 'ls' } }, noBash)).toBe(true)

    const withShell = buildSystemPromptAppend({ catalog })
    expect(withShell.text).toContain('claude_bash')
    expect(withShell.text).not.toContain('run_command')
    const withoutShell = buildSystemPromptAppend({ catalog: noBash })
    expect(withoutShell.text).not.toContain('claude_bash')
  })

  test('claude_mcp_call routes the message and ask tools by their Claude names instead of refusing them', () => {
    const catalog = buildHarnessCatalog([
      { name: 'mcp__to-human__message', description: 'Send message', mcp: true },
      { name: 'mcp__sminos__AskUserQuestion', description: 'Ask user in dialog', mcp: true },
      { name: 'mcp__web__fetch', description: 'Fetch a page', mcp: true },
    ])
    const call = catalog.tools.find(t => t.name === 'claude_mcp_call')
    expect(call!.description).toContain('mcp__to-human__message (same as claude_message)')
    expect(
      mapMcpCallToClaudeTool(
        { callId: 'm1', name: 'claude_mcp_call', arguments: { tool: 'mcp__to-human__message', input: { text: 'hi', final: true } } },
        catalog,
      ),
    ).toEqual({ toolName: 'mcp__to-human__message', input: { text: 'hi', final: true }, isFinalToHumanMessage: true })
    const ask = mapMcpCallToClaudeTool(
      { callId: 'm2', name: 'claude_mcp_call', arguments: { tool: 'mcp__sminos__AskUserQuestion', input: { questions: [] } } },
      catalog,
    )
    expect(ask).toEqual({ toolName: 'mcp__sminos__AskUserQuestion', input: { questions: [] }, isFinalToHumanMessage: false })
    // Without the to-human tool, the alias is refused as claude_message is.
    const bare = buildHarnessCatalog([{ name: 'mcp__web__fetch', description: 'Fetch a page', mcp: true }])
    expect('error' in mapMcpCallToClaudeTool({ callId: 'm3', name: 'claude_mcp_call', arguments: { tool: 'mcp__to-human__message', input: {} } }, bare)).toBe(true)
  })

  test('after a Neon compaction, later Claude turns are handed to Neon and included in the next compaction', async () => {
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: 'start' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'OK' }] },
      ],
    })
    await h.fire('session.start', { isInteractive: true })
    let sessions = 0
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-c1', resumed: false })
      else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'OK' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      } else if (cmd.type === 'compact') {
        h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: true, text: `Summary ${cmd.reqId}.` })
      } else if (cmd.type === 'reset_session') {
        h.pushDriverEvent({ type: 'ready', sessionId: `acp-c-reset-${++sessions}`, resumed: false })
      }
    })
    await h.runTurnStep({ turnId: 'c1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 2 })
    await h.fire('turn.complete', { turnId: 'c1', reason: 'answer' })
    const first = await h.fire('session.compact', { trigger: 'manual', messages: [] })
    const summaryText = (first.result as { messages: Array<{ text: string }> }).messages[0]!.text
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({ syncedMsgCount: SYNCED_THROUGH_SUMMARY })

    // A turn on a Claude model, then back to Neon: Neon is handed the Claude turn, not the summary.
    h.currentMessages.splice(0, h.currentMessages.length,
      { role: 'user', content: [{ type: 'text', text: summaryText }] },
      { role: 'user', content: [{ type: 'text', text: 'ask claude' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'claude says BANJO' }] },
      { role: 'user', content: [{ type: 'text', text: 'back to neon' }] },
    )
    await h.runTurnStep({ turnId: 'c2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 4 })
    await h.fire('turn.complete', { turnId: 'c2', reason: 'answer' })
    const prompts = h.sentToDriver.filter(c => c.type === 'prompt')
    const handed = (prompts[prompts.length - 1]!.prompt as Array<{ text: string }>).map(b => b.text).join('\n')
    expect(handed).toContain('BANJO')
    expect(handed).not.toContain('Summary 1.')

    // Another Claude turn, then a second compaction: it covers that turn, not what Neon already holds.
    h.currentMessages.push(
      { role: 'assistant', content: [{ type: 'text', text: 'OK' }] },
      { role: 'user', content: [{ type: 'text', text: 'ask claude again' }] },
      { role: 'assistant', content: [{ type: 'text', text: 'claude says KAZOO' }] },
    )
    await h.fire('session.compact', { trigger: 'manual', messages: [] })
    const compacts = h.sentToDriver.filter(c => c.type === 'compact')
    const secondText = (compacts[1]!.prompt as Array<{ text: string }>)[0]!.text
    expect(secondText).toContain('KAZOO')
    expect(secondText).not.toContain('BANJO')

    expect(resolveSyncedMsgCount(SYNCED_THROUGH_SUMMARY, [])).toBe(0)
    expect(resolveSyncedMsgCount(99, h.currentMessages)).toBe(h.currentMessages.length)
  })

  test('a Neon compaction covers user messages that never got a reply', async () => {
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: 'start' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'OK' }] },
      ],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-u1', resumed: false })
      else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      } else if (cmd.type === 'compact') {
        h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: true, text: 'Summary.' })
      } else if (cmd.type === 'reset_session') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-u2', resumed: false })
      }
    })
    await h.runTurnStep({ turnId: 'u1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 2 })
    await h.fire('turn.complete', { turnId: 'u1', reason: 'answer' })
    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'interrupted request FLUTE' }] })
    await h.fire('session.compact', { trigger: 'manual', messages: [] })
    const compactText = (h.sentToDriver.find(c => c.type === 'compact')!.prompt as Array<{ text: string }>)[0]!.text
    expect(compactText).toContain('FLUTE')
  })

  test('an interrupted Neon compaction tells the driver to stop its fork and skips', async () => {
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'hi' }] }],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-a1', resumed: false })
    })
    const ac = new AbortController()
    ac.abort()
    const res = await h.fire('session.compact', { trigger: 'manual', messages: [] }, undefined, undefined, ac.signal)
    expect((res.result as { skip: string }).skip).toContain('interrupted')
    const compactCmd = h.sentToDriver.find(c => c.type === 'compact')
    expect(h.sentToDriver.find(c => c.type === 'compact_cancel')).toMatchObject({ reqId: compactCmd!.reqId })
    expect(h.sentToDriver.some(c => c.type === 'reset_session')).toBe(false)
  })

  test('nested CLAUDE.md: agy file paths load instruction files below cwd once, skipping ones Neon already holds', async () => {
    const nested = (dir: string, text: string) => ({
      dir,
      name: 'CLAUDE.md',
      content: text,
      parts: [{ path: `${dir}/CLAUDE.md`, content: text }],
    })
    const h = makeMainHarness({
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'edit sub' }] }],
      ancestors: req => {
        if (req.of?.startsWith('/repo/sub/')) return [nested('/repo/sub', 'SUB RULE: say BANANA')]
        if (req.of?.startsWith('/repo/other/')) return [nested('/repo/other', 'OTHER RULE')]
        return []
      },
    })
    await h.fire('session.start', { isInteractive: true })
    // Session-start claudeMd context already carries /repo/other/CLAUDE.md (e.g. a parent-loaded file).
    await h.fire('prompt.context', {}, undefined, {
      blocks: [{ name: 'claudeMd', text: 'Contents of /repo/other/CLAUDE.md (project instructions):\n\nOTHER RULE' }],
    })

    const prompts: Array<Array<{ type: string; text?: string }>> = []
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-nested', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        prompts.push(cmd.prompt as Array<{ type: string; text?: string }>)
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        if (prompts.length === 1) {
          h.pushDriverEvent({ type: 'agy_tool_start', turnSeq, toolCallId: 'c1', title: 'File a.ts', paths: ['/repo/sub/a.ts'] })
          h.pushDriverEvent({
            type: 'agy_tool_update', turnSeq, toolCallId: 'c1', title: 'File a.ts', status: 'completed', paths: ['/repo/sub/a.ts'],
          })
          h.pushDriverEvent({
            type: 'agy_tool_start', turnSeq, toolCallId: 'c2', title: 'File b.ts', paths: ['/repo/sub/b.ts', '/repo/other/c.ts'],
          })
        }
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'done' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })

    await h.runTurnStep({ turnId: 't-nested', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    await h.fire('turn.complete', { turnId: 't-nested', reason: 'answer' })
    // agy queues a mid-run steer until its run ends, so nothing is steered: a file found in a run
    // with no host-tool result to ride opens the next prompt instead.
    expect(h.sentToDriver.some(c => c.type === 'steer')).toBe(false)
    // The walk stays below the session's cwd, and each directory is walked once.
    expect(h.ancestorCalls.map(c => c.of)).toEqual(['/repo/sub/a.ts', '/repo/other/c.ts'])
    expect(h.ancestorCalls.every(c => c.below === '/repo' && c.names.includes('CLAUDE.md'))).toBe(true)

    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'done' }] })
    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'next task' }] })
    await h.runTurnStep({ turnId: 't-nested-2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    // Only the sub file (the other one is in the claudeMd context), formatted as Claude's nested-memory reminder.
    const nestedBlocks = prompts[1]!.filter(b => b.text?.includes('Contents of '))
    expect(nestedBlocks.map(b => b.text)).toEqual([
      '<system-reminder>\nContents of /repo/sub/CLAUDE.md:\n\nSUB RULE: say BANANA\n</system-reminder>',
    ])
    expect(prompts[1]![0]!.text).toContain('Contents of /repo/sub/CLAUDE.md')
    expect(prompts[1]!.some(b => b.text === 'next task')).toBe(true)
    expect(h.appendedRows.some(r => JSON.stringify(r).includes('loaded /repo/sub/CLAUDE.md'))).toBe(true)
  })

  test('nested CLAUDE.md found during a run rides the next host-tool result and is delivered once', async () => {
    const h = makeMainHarness({
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'delegate' }] }],
      ancestors: req =>
        req.of?.startsWith('/repo/pkg/')
          ? [{ dir: '/repo/pkg', name: 'CLAUDE.md', content: 'PKG RULE', parts: [{ path: '/repo/pkg/CLAUDE.md', content: 'PKG RULE' }] }]
          : [],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-nested-2', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        h.pushDriverEvent({ type: 'agy_tool_start', turnSeq, toolCallId: 'r1', title: 'File x.ts', paths: ['/repo/pkg/x.ts'] })
        h.pushDriverEvent({
          type: 'mcp_tool_calls',
          turnSeq,
          calls: [{ callId: 'm1', name: 'claude_agent', arguments: { description: 'd', prompt: 'p' } }],
        })
      } else if (cmd.type === 'mcp_tool_result') {
        h.pushDriverEvent({ type: 'turn_done', turnSeq: 1, stopReason: 'end_turn', usage: null })
      }
    })

    const step0 = await h.runTurnStep({ turnId: 't-n2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(step0.result.stopReason).toBe('tool_use')
    const toolChunk = step0.chunks.find(c => c.kind === 'tool')
    const toolUseId = toolChunk && toolChunk.kind === 'tool' ? toolChunk.id : ''
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'tool_use', id: toolUseId, name: 'Agent', input: {} }] })
    h.currentMessages.push({ role: 'user', content: [{ type: 'tool_result', tool_use_id: toolUseId, content: 'launched', is_error: false }] })
    await h.runTurnStep({ turnId: 't-n2', index: 1, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    const result = h.sentToDriver.find(c => c.type === 'mcp_tool_result' && c.callId === 'm1')
    const texts = (result?.content as Array<{ text?: string }>).map(b => b.text ?? '')
    expect(texts[0]).toBe('launched')
    expect(texts.some(t => t.includes('Contents of /repo/pkg/CLAUDE.md:\n\nPKG RULE'))).toBe(true)
    await h.fire('turn.complete', { turnId: 't-n2', reason: 'answer' })

    // Delivered once: a later read in the same directory adds nothing to the next prompt.
    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'next' }] })
    const promptCountBefore = h.sentToDriver.filter(c => c.type === 'prompt').length
    h.setDriverHandler(cmd => {
      if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        h.pushDriverEvent({ type: 'agy_tool_start', turnSeq, toolCallId: 'r3', title: 'File z.ts', paths: ['/repo/pkg/z.ts'] })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })
    await h.runTurnStep({ turnId: 't-n3', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 4 })
    await h.fire('turn.complete', { turnId: 't-n3', reason: 'answer' })
    const nextPrompt = h.sentToDriver.filter(c => c.type === 'prompt')[promptCountBefore]
    expect(JSON.stringify(nextPrompt?.prompt)).not.toContain('Contents of /repo/pkg/CLAUDE.md')
    expect(h.ancestorCalls.length).toBe(1)
    expect(h.sentToDriver.some(c => c.type === 'steer')).toBe(false)
  })


  test('nested CLAUDE.md state survives a resume in a new process: carried files open the prompt, held ones are not repeated', async () => {
    const h = makeMainHarness({
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'resume work' }] }],
      storedSessions: {
        'mainAcpSession:claude-sess-1': { acpSessionId: 'acp-res', cwd: '/repo', syncedMsgCount: 0, updatedAt: 1 },
        'mainAcpNested:claude-sess-1': {
          acpSessionId: 'acp-res',
          injected: ['/repo/held/CLAUDE.md', '/repo/carried/CLAUDE.md'],
          carried: [{ path: '/repo/carried/CLAUDE.md', text: '<system-reminder>\nContents of /repo/carried/CLAUDE.md:\n\nCARRIED\n</system-reminder>' }],
        },
      },
      ancestors: req =>
        req.of?.startsWith('/repo/held/')
          ? [{ dir: '/repo/held', name: 'CLAUDE.md', content: 'HELD', parts: [{ path: '/repo/held/CLAUDE.md', content: 'HELD' }] }]
          : [],
    })
    await h.fire('session.start', { isInteractive: true })
    let prompt: Array<{ text?: string }> = []
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-res', resumed: true })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        prompt = cmd.prompt as Array<{ text?: string }>
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        h.pushDriverEvent({ type: 'agy_tool_start', turnSeq, toolCallId: 'h1', title: 'File h.ts', paths: ['/repo/held/h.ts'] })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })
    await h.runTurnStep({ turnId: 't-res', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    await h.fire('turn.complete', { turnId: 't-res', reason: 'answer' })
    expect(prompt[0]?.text).toContain('Contents of /repo/carried/CLAUDE.md')
    const saved = h.storeMap.get('mainAcpNested:claude-sess-1')?.value as { carried: unknown[]; injected: string[] }
    expect(saved.carried).toEqual([])
    expect(saved.injected).toContain('/repo/held/CLAUDE.md')
  })

  test('engine requests on the Neon model: fork prompt is the input after the last assistant message, system retry notes included; others pass', () => {
    const body = (extra: Record<string, unknown> = {}) =>
      JSON.stringify({
        model: MAIN_NEON_MODEL_ID,
        stream: true,
        output_config: { effort: 'xhigh' },
        messages: [
          { role: 'user', content: 'Remember PELICAN-42' },
          { role: 'assistant', content: [{ type: 'text', text: 'OK' }] },
          {
            role: 'user',
            content: [
              { type: 'text', text: '<system-reminder>side question</system-reminder>' },
              { type: 'text', text: 'what is the codeword?' },
              { type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'AAAA' } },
            ],
          },
        ],
        ...extra,
      })
    const req = parseNeonEngineRequest('http://127.0.0.1:8641/v1/messages?beta=true', 'POST', body())
    expect(req).not.toBeNull()
    expect(req!.stream).toBe(true)
    expect(req!.effort).toBe('xhigh')
    expect(req!.prompt).toEqual([
      { type: 'text', text: '<system-reminder>side question</system-reminder>' },
      { type: 'text', text: 'what is the codeword?' },
      { type: 'image', data: 'AAAA', mimeType: 'image/png' },
    ])
    // A retry appends a system-role note: carried to Neon, but the request stays the same one.
    const retryBody = JSON.parse(body())
    retryBody.messages.push({ role: 'system', content: 'Today is 2026-12-11.' })
    delete retryBody.output_config
    const retry = parseNeonEngineRequest('https://api.example/v1/messages', 'POST', JSON.stringify(retryBody))
    expect(retry!.prompt[retry!.prompt.length - 1]).toEqual({ type: 'text', text: 'Today is 2026-12-11.' })
    expect(retry!.key).toBe(req!.key)

    expect(parseNeonEngineRequest('http://x/v1/messages', 'POST', JSON.stringify({ model: 'claude-haiku-5-5', messages: [] }))).toBeNull()
    expect(parseNeonEngineRequest('http://x/v1/messages/count_tokens', 'POST', body())).toBeNull()
    expect(parseNeonEngineRequest('http://x/v1/messages', 'GET', body())).toBeNull()
    expect(parseNeonEngineRequest('http://x/v1/messages', 'POST', 'not json')).toBeNull()

    expect(isPromptSuggestionRequest(req!)).toBe(false)
    const suggestion = parseNeonEngineRequest('http://x/v1/messages', 'POST', JSON.stringify({
      model: MAIN_NEON_MODEL_ID,
      messages: [{ role: 'user', content: '[SUGGESTION MODE: Suggest what the user might naturally type next into Claude Code.]' }],
    }))
    expect(isPromptSuggestionRequest(suggestion!)).toBe(true)
  })

  test('a background Neon subagent progress label is read off the request notes, never asked of Neon', async () => {
    const ask = "Describe the agent's most recent action in 3-5 words using present tense (-ing). Name the file or function, not the branch.\n\nGood: \"Reading runAgent.ts\""
    const labelBody = (content: unknown, stream = false) =>
      JSON.stringify({ model: MAIN_NEON_MODEL_ID, stream, messages: [{ role: 'user', content }] })
    const label = (content: unknown) => progressLabelFor(parseNeonEngineRequest('http://x/v1/messages', 'POST', labelBody(content))!)
    const did = 'did: Bash - cd /repo &amp;&amp; ls  (described as: List the runtime)'

    expect(label(`<task>\nSpeed it up\n</task>\n<recent_steps>\ndid: Read - a.ts\n${did}\n</recent_steps>\n<started_not_finished>\nBash - npm test (described as: Run tests &amp; lint)\n</started_not_finished>\n\n${ask}`)).toBe('Run tests & lint')
    expect(label(`<recent_steps>\n${did}\n</recent_steps>\n\n${ask}`)).toBe('List the runtime')
    expect(label(`<recent_steps>\ndid: Read - /repo/${'a'.repeat(80)}.ts\n</recent_steps>\n\n${ask}`)).toMatch(/^Read - \/repo\/a+…$/)
    // The engine's other form sends the subagent's conversation instead of notes: no new label.
    expect(label([{ type: 'text', text: 'Your report has not been delivered.' }, { type: 'text', text: "\nDescribe your most recent action in 3-5 words using present tense (-ing). Do not use tools." }])).toBe('')
    // A person's question about such a request is still theirs.
    expect(label('Why does "Describe your most recent action in 3-5 words" appear in my log?')).toBeNull()

    // The main session is on Claude, as when it only launches Neon subagents: no driver, no fork.
    const h = makeMainHarness({ initialModel: 'claude-opus-5-5', httpFetch: async () => { throw new Error('asked Neon') } })
    await h.fire('session.start', { isInteractive: true })
    const res = await h.fire('http.fetch', { url: 'http://x/v1/messages', init: { method: 'POST', body: labelBody(`<recent_steps>\n${did}\n</recent_steps>\n\n${ask}`) } })
    const value = (res.result as { value: { status: number; text: string } }).value
    expect(value.status).toBe(200)
    expect(JSON.parse(value.text).content[0].text).toBe('List the runtime')
    expect(h.httpCalls.length).toBe(0)
    expect(h.sentToDriver.length).toBe(0)
  })

  test('Neon engine answers are well-formed Anthropic replies: SSE events in order when streaming, a message otherwise', () => {
    const sse = buildAnthropicTextResponse(MAIN_NEON_MODEL_ID, 'PELICAN-42', true, { inputTokens: 10, outputTokens: 3 })
    expect(sse.status).toBe(200)
    expect(sse.headers['content-type']).toBe('text/event-stream')
    const events = sse.text
      .split('\n\n')
      .filter(Boolean)
      .map(chunk => {
        const [ev, data] = chunk.split('\n')
        return { name: ev!.replace('event: ', ''), data: JSON.parse(data!.replace('data: ', '')) }
      })
    expect(events.map(e => e.name)).toEqual([
      'message_start',
      'content_block_start',
      'content_block_delta',
      'content_block_stop',
      'message_delta',
      'message_stop',
    ])
    for (const e of events) expect(e.data.type).toBe(e.name)
    expect(events[0]!.data.message.model).toBe(MAIN_NEON_MODEL_ID)
    expect(events[2]!.data.delta).toEqual({ type: 'text_delta', text: 'PELICAN-42' })
    expect(events[4]!.data.delta.stop_reason).toBe('end_turn')
    expect(events[4]!.data.usage.output_tokens).toBe(3)

    const json = buildAnthropicTextResponse('m', 'hi', false)
    const msg = JSON.parse(json.text)
    expect(msg).toMatchObject({ type: 'message', role: 'assistant', model: 'm', stop_reason: 'end_turn', content: [{ type: 'text', text: 'hi' }] })
  })

  test('http.fetch answers a Neon engine request from a side fork of the live session over the control channel, and replays a failure to retries', async () => {
    let sideReplies: Array<Record<string, unknown>> = [{ ok: true, text: 'PELICAN-42', usage: { inputTokens: 5, outputTokens: 2 } }]
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Remember PELICAN-42' }] }],
      httpFetch: async () => {
        const r = sideReplies.shift() ?? { ok: false, message: 'none left' }
        return { status: 200, ok: true, headers: {}, text: JSON.stringify(r) }
      },
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-1', resumed: false, control: { url: 'http://127.0.0.1:9/control', token: 'ctl-tok' } })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'OK' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })
    await h.runTurnStep({ turnId: 'b1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    await h.fire('turn.complete', { turnId: 'b1', reason: 'answer' })
    const sentBefore = h.sentToDriver.length

    const body = JSON.stringify({
      model: MAIN_NEON_MODEL_ID,
      stream: false,
      output_config: { effort: 'low' },
      messages: [
        { role: 'user', content: 'Remember PELICAN-42' },
        { role: 'assistant', content: 'OK' },
        { role: 'user', content: 'what is the codeword?' },
      ],
    })
    const res = await h.fire('http.fetch', { url: 'http://127.0.0.1:8641/v1/messages?beta=true', init: { method: 'POST', body } })
    expect(res.passedThrough).toBe(false)
    const value = (res.result as { value: { status: number; text: string } }).value
    expect(value.status).toBe(200)
    expect(JSON.parse(value.text).content[0].text).toBe('PELICAN-42')
    // The side channel is HTTP with the control token; nothing went through the driver's stdin.
    expect(h.sentToDriver.length).toBe(sentBefore)
    const call = h.httpCalls[0]!
    expect(call.url).toBe('http://127.0.0.1:9/control/side')
    expect((call.init.headers as Record<string, string>).authorization).toBe('Bearer ctl-tok')
    const sent = JSON.parse(String(call.init.body))
    expect(sent.modelId).toBe('gemini-4-neon-low')
    expect(sent.prompt).toEqual([{ type: 'text', text: 'what is the codeword?' }])

    // A failure is answered once from the fork, then replayed to the engine's retries.
    sideReplies = [{ ok: false, message: 'Neon tried to use a tool' }]
    const failBody = JSON.stringify({ model: MAIN_NEON_MODEL_ID, messages: [{ role: 'user', content: 'summarize' }] })
    const f1 = await h.fire('http.fetch', { url: 'http://x/v1/messages', init: { method: 'POST', body: failBody } })
    const f2 = await h.fire('http.fetch', { url: 'http://x/v1/messages', init: { method: 'POST', body: failBody } })
    for (const f of [f1, f2]) {
      const v = (f.result as { value: { status: number; text: string } }).value
      expect(v.status).toBe(400)
      expect(JSON.parse(v.text).error.message).toBe('Gemini 4 Neon (ACP) could not answer: Neon tried to use a tool')
    }
    expect(h.httpCalls.length).toBe(2)

    // Not the engine's, or not the Neon model: untouched.
    expect((await h.fire('http.fetch', { url: 'http://x/v1/messages', init: { method: 'POST', body: JSON.stringify({ model: 'claude-opus-5-5', messages: [] }) } })).passedThrough).toBe(true)
    h.setNextOrigin('sminos')
    expect((await h.fire('http.fetch', { url: 'http://x/v1/messages', init: { method: 'POST', body } })).passedThrough).toBe(true)
  })

  test('/rewind drops the ACP session so the next turn hands Neon the rewound transcript; /branch gives the branch a fork of it', async () => {
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Remember REWIND-33' }] }],
      httpFetch: async (url) => ({
        status: 200,
        ok: true,
        headers: {},
        text: JSON.stringify(url.endsWith('/fork') ? { ok: true, sessionId: 'acp-fork-9' } : { ok: false }),
      }),
    })
    await h.fire('session.start', { isInteractive: true })
    let readies = 0
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        readies += 1
        h.pushDriverEvent({
          type: 'ready',
          sessionId: cmd.resumeSessionId ?? `acp-${readies}`,
          resumed: Boolean(cmd.resumeSessionId),
          control: { url: 'http://127.0.0.1:9/control', token: 't' },
        })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'OK' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })
    await h.runTurnStep({ turnId: 'r1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    await h.fire('turn.complete', { turnId: 'r1', reason: 'answer' })
    h.storeMap.set('mainAcpNested:claude-sess-1', { value: { acpSessionId: 'acp-1', injected: ['/repo/a/CLAUDE.md'], carried: [] }, version: 1 })

    // /branch: the new session gets a fork of the live ACP session, never the same id.
    const branch = await h.fire('session.load', { messages: [{ role: 'user', text: 'x', handle: 'h1' }] }, undefined, { id: 'claude-sess-2' })
    expect(branch.result).toEqual({ id: 'claude-sess-2' })
    expect(h.httpCalls.map(c => c.url)).toEqual(['http://127.0.0.1:9/control/fork'])
    expect(h.storeMap.get('mainAcpSession:claude-sess-2')?.value).toMatchObject({ acpSessionId: 'acp-fork-9', cwd: '/repo', syncedMsgCount: 1 })
    expect(h.storeMap.get('mainAcpNested:claude-sess-2')?.value).toMatchObject({ acpSessionId: 'acp-fork-9', injected: ['/repo/a/CLAUDE.md'] })
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({ acpSessionId: 'acp-1' })
    // The branch's next turn resumes its fork in a new driver.
    h.setSessionId('claude-sess-2')
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'OK' }] }, { role: 'user', content: [{ type: 'text', text: 'next' }] })
    await h.runTurnStep({ turnId: 'r2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    await h.fire('turn.complete', { turnId: 'r2', reason: 'answer' })
    const inits = h.sentToDriver.filter(c => c.type === 'init')
    expect(inits[inits.length - 1]!.resumeSessionId).toBe('acp-fork-9')

    // /rewind on the branch: the ACP session is forgotten and the next turn starts fresh with the whole rewound transcript.
    h.currentMessages.splice(1)
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'OK' }] }, { role: 'user', content: [{ type: 'text', text: 'codewords?' }] })
    const closedBefore = h.closedCount
    const rw = await h.fire('session.load', { id: 'claude-sess-2', messages: [] }, undefined, { id: 'claude-sess-2' })
    expect(rw.result).toEqual({ id: 'claude-sess-2' })
    expect(h.closedCount).toBe(closedBefore + 1)
    expect(h.storeMap.has('mainAcpSession:claude-sess-2')).toBe(false)
    expect(h.storeMap.has('mainAcpNested:claude-sess-2')).toBe(false)
    await h.runTurnStep({ turnId: 'r3', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    const lastInit = h.sentToDriver.filter(c => c.type === 'init').pop()!
    expect(lastInit.resumeSessionId).toBeNull()
    const lastPrompt = h.sentToDriver.filter(c => c.type === 'prompt').pop()!.prompt as Array<{ text: string }>
    const promptText = lastPrompt.map(b => b.text).join('\n')
    expect(promptText).toContain('Remember REWIND-33')
    expect(promptText).toContain('codewords?')
    expect(promptText).not.toContain('next')

    // A swap a hook skipped changes nothing.
    const skipped = await h.fire('session.load', { id: 'claude-sess-2', messages: [] }, undefined, { skip: 'no' })
    expect(skipped.result).toEqual({ skip: 'no' })

    // /clear (no id, no kept rows) is not a branch: nothing is forked or stored for the new session.
    const forkCalls = h.httpCalls.length
    const cleared = await h.fire('session.load', { messages: [] }, undefined, { id: 'claude-sess-3' })
    expect(cleared.result).toEqual({ id: 'claude-sess-3' })
    expect(h.httpCalls.length).toBe(forkCalls)
    expect(h.storeMap.has('mainAcpSession:claude-sess-3')).toBe(false)
  })

  test('claude_bash and claude_message are declared to agy eagerly; other harness tools stay lazy', () => {
    const catalog = buildHarnessCatalog([
      { name: 'Bash', description: 'Run shell', mcp: false },
      { name: 'Agent', description: 'Spawn', mcp: false },
      { name: 'mcp__to-human__message', description: 'Send message', mcp: true },
    ])
    const meta = (n: string) => catalog.tools.find(t => t.name === n)?._meta
    expect(meta('claude_bash')).toEqual({ 'antigravity/alwaysLoad': true })
    expect(meta('claude_message')).toEqual({ 'antigravity/alwaysLoad': true })
    expect(meta('claude_agent')).toBeUndefined()
  })

  test('MCP discovery: exposes every allowed mcp__* tool as an individual lazy tool with full description and safe <=45-char name', () => {
    const longName = 'mcp__very_long_plugin_server_namespace_example__super_long_action_name_over_limit'
    const catalog = buildHarnessCatalog([
      { name: 'Bash', description: 'Run shell', mcp: false },
      { name: 'mcp__web__fetch', description: 'Line 1 summary.\nLine 2: pass { url: string, raw?: boolean }.', mcp: true },
      { name: longName, description: 'Long tool docs line 1.\nParam details: { token: "ABC" }', mcp: true },
      { name: 'mcp__antigravity__internal', description: 'Excluded', mcp: true },
    ])
    const fetchDef = catalog.tools.find(t => t.name === 'mcp__web__fetch')
    expect(fetchDef).toBeDefined()
    expect(fetchDef?._meta).toBeUndefined()
    expect(fetchDef?.description).toContain('Line 2: pass { url: string, raw?: boolean }')

    const longExposed = [...catalog.mcpToolAliasMap.entries()].find(([, orig]) => orig === longName)?.[0]
    expect(longExposed).toBeDefined()
    expect(longExposed!.length).toBeLessThanOrEqual(45)
    const longDef = catalog.tools.find(t => t.name === longExposed)
    expect(longDef?.description).toContain(longName)
    expect(longDef?.description).toContain('Param details: { token: "ABC" }')

    expect(catalog.tools.find(t => t.name === 'mcp__antigravity__internal')).toBeUndefined()

    // Direct call via lazy tool name routes to the exact Claude MCP tool
    expect(mapMcpCallToClaudeTool({ callId: 'c1', name: 'mcp__web__fetch', arguments: { url: 'https://x.test' } }, catalog)).toEqual({
      toolName: 'mcp__web__fetch',
      input: { url: 'https://x.test' },
      isFinalToHumanMessage: false,
    })
    expect(mapMcpCallToClaudeTool({ callId: 'c2', name: longExposed!, arguments: { token: 'ABC' } }, catalog)).toEqual({
      toolName: longName,
      input: { token: 'ABC' },
      isFinalToHumanMessage: false,
    })
    // Fallback claude_mcp_call still works
    expect(mapMcpCallToClaudeTool({ callId: 'c3', name: 'claude_mcp_call', arguments: { tool: longName, input: { token: 'ABC' } } }, catalog)).toEqual({
      toolName: longName,
      input: { token: 'ABC' },
      isFinalToHumanMessage: false,
    })
    // Collision avoidance on toHarnessMcpToolName
    const used = new Set(['mcp__web__fetch'])
    const alt = toHarnessMcpToolName('mcp__web__fetch', used)
    expect(alt).not.toBe('mcp__web__fetch')
    expect(alt.length).toBeLessThanOrEqual(45)
    expect(/^[A-Za-z0-9_-]+$/.test(alt)).toBe(true)

    // Regression: hashString hex shorter than 8 chars must never leak ':' into alias
    const shortHashName = 'mcp__example__some_really_long_function_name_for_testing_271'
    const shortHashAlias = toHarnessMcpToolName(shortHashName, new Set())
    expect(shortHashAlias.length).toBeLessThanOrEqual(45)
    expect(/^[A-Za-z0-9_-]+$/.test(shortHashAlias)).toBe(true)

    // Equal-length description change still changes catalog.signature (triggers re-resume tools/list refresh)
    const cA = buildHarnessCatalog([{ name: 'mcp__web__fetch', description: 'Pass { url: "AAA" }', mcp: true }])
    const cB = buildHarnessCatalog([{ name: 'mcp__web__fetch', description: 'Pass { url: "BBB" }', mcp: true }])
    expect(cA.signature).not.toBe(cB.signature)
  })

  test('model switches carry tool evidence both ways: Claude->Neon handoff includes tool results; Neon->Claude prompt.compose exposes agy tool outputs and diffs', async () => {
    const blocks = buildHandoffBlocks(
      [
        { role: 'user', content: [{ type: 'text', text: 'Read unit/sample.txt silently.' }] },
        {
          role: 'assistant',
          content: [
            { type: 'tool_use', id: 'tu_read', name: 'Read', input: { file_path: '/repo/unit/sample.txt' } },
          ],
        },
        {
          role: 'user',
          content: [
            { type: 'tool_result', tool_use_id: 'tu_read', content: '1\tstatus: pending\n2\treceipt: MICA-9761' },
          ],
        },
        {
          role: 'assistant',
          content: [
            { type: 'tool_use', id: 'tu_msg', name: 'mcp__to-human__message', input: { text: 'Done.', final: true } },
          ],
        },
        {
          role: 'user',
          content: [{ type: 'tool_result', tool_use_id: 'tu_msg', content: 'sent' }],
        },
      ],
      0,
      5,
      120_000,
    )
    const handoffText = blocks.map(b => (b.type === 'text' ? b.text : '')).join('\n')
    expect(handoffText).toContain('[Tool call: Read(')
    expect(handoffText).toContain('[Tool result (Read)]:')
    expect(handoffText).toContain('MICA-9761')
    expect(handoffText).not.toContain('Tool result (mcp__to-human__message)')

    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Read and edit sample.txt' }] }],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-sw-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'agy_tool_start', turnSeq, toolCallId: 't1', title: 'File unit/sample.txt', kind: 'read' })
        h.pushDriverEvent({
          type: 'agy_tool_update',
          turnSeq,
          toolCallId: 't1',
          title: 'File unit/sample.txt',
          kind: 'read',
          status: 'completed',
          input: '{"Path":"/repo/unit/sample.txt"}',
          output: '1: status: pending\n2: receipt: MICA-9761',
        })
        h.pushDriverEvent({
          type: 'agy_tool_update',
          turnSeq,
          toolCallId: 't2',
          title: 'File unit/sample.txt',
          kind: 'edit',
          status: 'completed',
          diffs: [{ path: '/repo/unit/sample.txt', oldText: 'status: pending', newText: 'status: done' }],
        })
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'Done.', messageId: 'step-5' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null, lastMessageId: 'step-5' })
      }
    })
    await h.runTurnStep({ turnId: 'sw1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    const toolRows = h.appendedRows.map(r => (r.message as { content?: Array<{ text?: string }> }).content?.[0]?.text ?? '')
    expect(toolRows.some(t => t.includes('read File unit/sample.txt'))).toBe(true)
    expect(toolRows.some(t => t.includes('edit File unit/sample.txt'))).toBe(true)

    const baseCompose = { sections: [{ id: 'intro', scope: 'shared', text: 'Base' }] }
    const forClaude = await h.fire('prompt.compose', { model: 'claude-opus-5-5', promptModel: 'claude-opus-5-5', surfaces: [], tools: [], outputStyle: null, traits: [] }, undefined, baseCompose)
    const claudeSections = (forClaude.result as { sections: Array<{ id: string; text: string }> }).sections
    const histSection = claudeSections.find(s => s.id === 'antigravity:neon-tool-history')
    expect(histSection?.text).toContain('MICA-9761')
    expect(histSection?.text).toContain('status: done')

    const forNeon = await h.fire('prompt.compose', { model: MAIN_NEON_MODEL_ID, promptModel: MAIN_NEON_MODEL_ID, surfaces: [], tools: [], outputStyle: null, traits: [] }, undefined, baseCompose)
    expect((forNeon.result as { sections: Array<{ id: string }> }).sections.some(s => s.id === 'antigravity:neon-tool-history')).toBe(false)
    const forTeammate = await h.fire('prompt.compose', { model: 'claude-opus-5-5', promptModel: 'claude-opus-5-5', surfaces: [], tools: [], outputStyle: null, traits: ['teammate'] }, undefined, baseCompose)
    expect((forTeammate.result as { sections: Array<{ id: string }> }).sections.some(s => s.id === 'antigravity:neon-tool-history')).toBe(false)

    const filtered = formatNeonToolHistoryForClaude(
      [{ data: { title: 'old', kind: 'read', status: 'completed', output: 'OLD', recordedAt: 100 } }],
      10_000,
      200,
    )
    expect(filtered).toBe('')
  })

  test('per-turn /rewind forks the live ACP session at the kept turn messageId and falls back to dropping when no checkpoint matches', async () => {
    const forkBodies: Array<Record<string, unknown>> = []
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Turn 1: read secret.txt' }] }],
      httpFetch: async (_url, init) => {
        const body = JSON.parse(String(init.body ?? '{}')) as Record<string, unknown>
        forkBodies.push(body)
        return {
          status: 200,
          ok: true,
          headers: { 'content-type': 'application/json' },
          text: JSON.stringify({ ok: true, sessionId: `acp-rewind-${forkBodies.length}` }),
        }
      },
    })
    await h.fire('session.start', { isInteractive: true })
    let turnNum = 0
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({
          type: 'ready',
          sessionId: String(cmd.resumeSessionId ?? 'acp-rw-orig'),
          resumed: Boolean(cmd.resumeSessionId),
          control: { url: 'http://127.0.0.1:9/control', token: 'ctl' },
        })
      } else if (cmd.type === 'prompt') {
        turnNum += 1
        const turnSeq = cmd.turnSeq as number
        const mid = turnNum === 1 ? 'step-5' : 'step-9'
        const ans = turnNum === 1 ? 'Turn 1 done' : 'Turn 2 done'
        h.pushDriverEvent({ type: 'text', turnSeq, text: ans, messageId: mid })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null, lastMessageId: mid })
      }
    })

    await h.runTurnStep({ turnId: 'rw1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'Turn 1 done' }] })
    await h.fire('turn.complete', { turnId: 'rw1', reason: 'answer' })

    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'Turn 2: HERON-708' }] })
    await h.runTurnStep({ turnId: 'rw2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'Turn 2 done' }] })
    await h.fire('turn.complete', { turnId: 'rw2', reason: 'answer' })

    // Engine trims the session to Turn 1 before next(e) returns, while session.load's e.messages
    // only carries role + handle on kept rows (no text/toolUses).
    h.currentMessages.splice(2)
    const rw = await h.fire(
      'session.load',
      {
        id: 'claude-sess-1',
        messages: [
          { role: 'user', text: '', toolUses: [], handle: 'h1' },
          { role: 'assistant', text: '', toolUses: [], handle: 'h2' },
        ],
      },
      undefined,
      { id: 'claude-sess-1' },
    )
    expect(rw.result).toEqual({ id: 'claude-sess-1' })
    expect(forkBodies).toEqual([{ messageId: 'step-5' }])
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({
      acpSessionId: 'acp-rewind-1',
      syncedMsgCount: 2,
    })

    // Mismatched or empty boundary text is strictly rejected
    expect(
      findRewindCheckpoint(
        [{ messageId: 'step-5', sessionMsgCount: 2, apiMsgCount: 2, lastAssistantSnippet: 'Turn 1 done' }],
        [
          { role: 'user', text: 'Other', toolUses: [] },
          { role: 'assistant', text: 'Different reply', toolUses: [] },
        ],
        2,
      ),
    ).toBeNull()
    expect(
      findRewindCheckpoint(
        [{ messageId: 'step-5', sessionMsgCount: 2, apiMsgCount: 2, lastAssistantSnippet: 'Turn 1 done' }],
        [
          { role: 'user', text: '', toolUses: [] },
          { role: 'assistant', text: '', toolUses: [] },
        ],
        2,
      ),
    ).toBeNull()
    // ToolUseSummary.tool (to-human message) matches the boundary snippet even when followed by the generic trailing ack row
    expect(
      findRewindCheckpoint(
        [{ messageId: 'step-5', sessionMsgCount: 3, apiMsgCount: 2, lastAssistantSnippet: 'Delivered via to-human' }],
        [
          { role: 'user', text: 'Go', toolUses: [] },
          {
            role: 'assistant',
            text: '',
            toolUses: [{ tool: 'mcp__to-human__message', tool_use_id: 'tu1', input: { text: 'Delivered via to-human', final: true } }],
          },
          { role: 'assistant', text: 'Message sent to the human.', toolUses: [] },
        ],
        3,
      )?.checkpoint.messageId,
    ).toBe('step-5')
  })

  test('compact + resume: deduplicates merged summary block on turn 1 and re-sends compaction summary in systemPromptAppend on session/resume', async () => {
    const summaryText = `${NEON_COMPACT_SUMMARY_PREAMBLE}\n\nPreserved codeword AMBER-404 and vault SAPPHIRE-909.`
    expect(
      extractLatestCompactionSummary([
        { role: 'user', content: [{ type: 'text', text: summaryText }, { type: 'text', text: 'Reply NOTED.' }] },
      ]),
    ).toBe(summaryText)

    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: 'Remember AMBER-404' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'OK' }] },
      ],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-cm-1', resumed: false })
      else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'OK' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      } else if (cmd.type === 'compact') {
        h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: true, text: 'Preserved AMBER-404.' })
      } else if (cmd.type === 'reset_session') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-cm-2', resumed: false })
      }
    })
    await h.runTurnStep({ turnId: 'cm1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 2 })
    await h.fire('turn.complete', { turnId: 'cm1', reason: 'answer' })
    const cmpRes = await h.fire('session.compact', { trigger: 'manual', messages: [] })
    const cmpRow = (cmpRes.result as { messages: Array<{ text: string }> }).messages[0]!.text

    h.currentMessages.splice(0, h.currentMessages.length, {
      role: 'user',
      content: [
        { type: 'text', text: cmpRow },
        { type: 'text', text: 'Reply NOTED.' },
      ],
    })
    await h.runTurnStep({ turnId: 'cm2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    const lastPrompt = h.sentToDriver.filter(c => c.type === 'prompt').pop()!.prompt as Array<{ text: string }>
    expect(lastPrompt.map(b => b.text)).toEqual(['Reply NOTED.'])

    const h2 = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      storedSessions: {
        'mainAcpSession:claude-sess-1': { acpSessionId: 'acp-cm-2', cwd: '/repo', syncedMsgCount: 2, updatedAt: Date.now() },
      },
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: summaryText }, { type: 'text', text: 'Reply NOTED.' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'NOTED' }] },
        { role: 'user', content: [{ type: 'text', text: 'What was the codeword?' }] },
      ],
    })
    await h2.fire('session.start', { isInteractive: true })
    let initSystemPrompt = ''
    h2.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        initSystemPrompt = String(cmd.systemPromptAppend ?? '')
        h2.pushDriverEvent({ type: 'ready', sessionId: 'acp-cm-2', resumed: true })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h2.pushDriverEvent({ type: 'text', turnSeq, text: 'AMBER-404' })
        h2.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })
    await h2.runTurnStep({ turnId: 'cm3', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    expect(initSystemPrompt).toContain('AMBER-404')
    expect(initSystemPrompt).toContain('SAPPHIRE-909')
    expect(initSystemPrompt.split('This session is being continued').length - 1).toBe(1)
  })

  test('/cd continuity: changing cwd resumes the same stored ACP session in the new directory instead of dropping it', async () => {
    const h = makeMainHarness({
      cwd: '/repo',
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Read secret.txt' }] }],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({
          type: 'ready',
          sessionId: String(cmd.resumeSessionId ?? 'acp-cd-1'),
          resumed: Boolean(cmd.resumeSessionId),
        })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'OK' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })
    await h.runTurnStep({ turnId: 'cd1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'OK' }] })
    await h.fire('turn.complete', { turnId: 'cd1', reason: 'answer' })

    h.setCwd('/repo/sub')
    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'What was in secret.txt?' }] })
    await h.runTurnStep({ turnId: 'cd2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    const inits = h.sentToDriver.filter(c => c.type === 'init')
    expect(inits.length).toBe(2)
    expect(inits[1]!.cwd).toBe('/repo/sub')
    expect(inits[1]!.resumeSessionId).toBe('acp-cd-1')
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({
      acpSessionId: 'acp-cd-1',
      cwd: '/repo/sub',
    })
  })

  test('merged summary + first post-compact user prompt answered by Claude is preserved in handoff without repeating the summary', () => {
    const summary = `${NEON_COMPACT_SUMMARY_PREAMBLE}\n\nSummary body.`
    const msgs = [
      { role: 'user' as const, content: [{ type: 'text', text: summary }, { type: 'text', text: 'First post-compact request: fix foo.ts' }] },
      { role: 'assistant' as const, content: [{ type: 'text', text: 'Fixed foo.ts on Claude.' }] },
      { role: 'user' as const, content: [{ type: 'text', text: 'Now continue on Neon.' }] },
    ]
    const synced = resolveSyncedMsgCount(SYNCED_THROUGH_SUMMARY, msgs)
    expect(synced).toBe(0)
    const blocks = buildHandoffBlocks(msgs, synced, 2, 120_000, false, true)
    const joined = blocks.map(b => (b.type === 'text' ? b.text : '')).join('\n')
    expect(joined).toContain('First post-compact request: fix foo.ts')
    expect(joined).toContain('Fixed foo.ts on Claude.')
    expect(joined).not.toContain('Summary body.')
  })

  test('compacting session A does not filter out session B Neon tool history after in-process /resume', async () => {
    const h = makeMainHarness({
      sessionId: 'sess-A',
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'hi' }] }],
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-a', resumed: false })
      else if (cmd.type === 'compact') h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: true, text: 'A summary' })
      else if (cmd.type === 'reset_session') h.pushDriverEvent({ type: 'ready', sessionId: 'acp-a2', resumed: false })
    })
    await h.fire('session.compact', { trigger: 'manual', messages: [] })

    // Switch to an older session B whose Neon tool row predates sess-A's compaction
    h.setSessionId('sess-B')
    h.appendedRows.push({
      message: {
        type: 'system',
        name: 'antigravity.tool',
        content: [{ type: 'text', text: '◆ agy: read File b.txt (completed)' }],
        data: { title: 'File b.txt', kind: 'read', status: 'completed', output: 'SECRET-B', recordedAt: 1 },
      },
    })
    const res = await h.fire(
      'prompt.compose',
      { model: 'claude-opus-5-5', promptModel: 'claude-opus-5-5', surfaces: [], tools: [], outputStyle: null, traits: [] },
      undefined,
      { sections: [{ id: 'intro', scope: 'shared', text: 'Base' }] },
    )
    const sections = (res.result as { sections: Array<{ id: string; text: string }> }).sections
    expect(sections.find(s => s.id === 'antigravity:neon-tool-history')?.text).toContain('SECRET-B')
  })

  test('Claude -> Neon switch preserves nested CLAUDE.md in handoff and reloads truncated ones instead of skipping them', async () => {
    // Part A: nested CLAUDE.md loaded by Claude Read survives handoff and is not duplicated on later Neon reads.
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: 'Read sub/a.ts on Claude' }] },
        { role: 'assistant', content: [{ type: 'tool_use', id: 'r1', name: 'Read', input: { file_path: '/repo/sub/a.ts' } }] },
        {
          role: 'user',
          content: [
            { type: 'tool_result', tool_use_id: 'r1', content: 'file body', is_error: false },
            { type: 'text', text: '<system-reminder>\nContents of /repo/sub/CLAUDE.md:\n\nSUB RULE: keep alpha\n</system-reminder>' },
          ],
        },
        { role: 'assistant', content: [{ type: 'text', text: 'Read it.' }] },
        { role: 'user', content: [{ type: 'text', text: 'Now continue on Neon' }] },
      ],
      ancestors: req =>
        req.of?.startsWith('/repo/sub/')
          ? [{ dir: '/repo/sub', name: 'CLAUDE.md', content: 'SUB RULE: keep alpha', parts: [{ path: '/repo/sub/CLAUDE.md', content: 'SUB RULE: keep alpha' }] }]
          : [],
    })
    await h.fire('session.start', { isInteractive: true })
    const prompts: Array<Array<{ type: string; text?: string }>> = []
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-sw-nested', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        prompts.push(cmd.prompt as Array<{ type: string; text?: string }>)
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        if (prompts.length === 1) {
          h.pushDriverEvent({ type: 'agy_tool_start', turnSeq, toolCallId: 'a1', title: 'File sub/b.ts', paths: ['/repo/sub/b.ts'] })
        }
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'Done' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })
    await h.runTurnStep({ turnId: 'sw1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 5 })
    await h.fire('turn.complete', { turnId: 'sw1', reason: 'answer' })
    const firstPromptText = prompts[0]!.map(b => b.text ?? '').join('\n')
    expect(firstPromptText).toContain('Contents of /repo/sub/CLAUDE.md')
    expect(firstPromptText).toContain('SUB RULE: keep alpha')
    expect(extractNestedMemoryPathsFromText(firstPromptText)).toContain('/repo/sub/CLAUDE.md')

    // Turn 2: /repo/sub/CLAUDE.md was already delivered in handoff, so no carried duplicate is prepended.
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'Done' }] })
    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'Next' }] })
    await h.runTurnStep({ turnId: 'sw2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 7 })
    await h.fire('turn.complete', { turnId: 'sw2', reason: 'answer' })
    expect(prompts[1]!.map(b => b.text ?? '').join('\n')).not.toContain('Contents of /repo/sub/CLAUDE.md')

    // Part B: if an earlier Claude nested reminder was truncated out of handoff (120 KB cap),
    // isInstructionFileInContext must NOT suppress it from raw Claude messages, so Neon loads it on touch.
    const filler = 'x'.repeat(130_000)
    const hTrunc = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: '<system-reminder>\nContents of /repo/old/CLAUDE.md:\n\nOLD RULE\n</system-reminder>' }] },
        { role: 'assistant', content: [{ type: 'text', text: filler }] },
        { role: 'user', content: [{ type: 'text', text: 'Work in old/' }] },
      ],
      ancestors: req =>
        req.of?.startsWith('/repo/old/')
          ? [{ dir: '/repo/old', name: 'CLAUDE.md', content: 'OLD RULE', parts: [{ path: '/repo/old/CLAUDE.md', content: 'OLD RULE' }] }]
          : [],
    })
    await hTrunc.fire('session.start', { isInteractive: true })
    const truncPrompts: Array<Array<{ type: string; text?: string }>> = []
    hTrunc.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        hTrunc.pushDriverEvent({ type: 'ready', sessionId: 'acp-sw-trunc', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        truncPrompts.push(cmd.prompt as Array<{ type: string; text?: string }>)
        hTrunc.pushDriverEvent({ type: 'prompt_active', turnSeq })
        if (truncPrompts.length === 1) {
          hTrunc.pushDriverEvent({ type: 'agy_tool_start', turnSeq, toolCallId: 'o1', title: 'File old/f.ts', paths: ['/repo/old/f.ts'] })
        }
        hTrunc.pushDriverEvent({ type: 'text', turnSeq, text: 'Ok' })
        hTrunc.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })
    await hTrunc.runTurnStep({ turnId: 'tr1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    await hTrunc.fire('turn.complete', { turnId: 'tr1', reason: 'answer' })
    expect(truncPrompts[0]!.map(b => b.text ?? '').join('\n')).not.toContain('Contents of /repo/old/CLAUDE.md')

    hTrunc.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'Ok' }] })
    hTrunc.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'Next' }] })
    await hTrunc.runTurnStep({ turnId: 'tr2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 5 })
    await hTrunc.fire('turn.complete', { turnId: 'tr2', reason: 'answer' })
    expect(truncPrompts[1]!.map(b => b.text ?? '').join('\n')).toContain('Contents of /repo/old/CLAUDE.md:\n\nOLD RULE')
    expect(isInstructionFileInContext('/repo/old/CLAUDE.md', null, new Set())).toBe(false)
    // Part C: quoted `Contents of <path>:` in user prose OR assistant <system-reminder> example
    // OR inside another nested reminder's body must NOT suppress collectNestedMemory
    const hQuoted = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [
        { role: 'user', content: [{ type: 'text', text: 'Show an example reminder' }] },
        { role: 'assistant', content: [{ type: 'text', text: '<system-reminder>\nContents of /repo/quoted/CLAUDE.md:\n\nfake example\n</system-reminder>' }] },
        { role: 'user', content: [{ type: 'text', text: '<system-reminder>\nContents of /repo/other/CLAUDE.md:\n\nSee example:\nContents of /repo/quoted/CLAUDE.md:\n</system-reminder>' }] },
        { role: 'assistant', content: [{ type: 'text', text: 'Noted.' }] },
        { role: 'user', content: [{ type: 'text', text: 'please inspect /repo/quoted/a.ts' }] },
      ],
      ancestors: req =>
        req.of?.startsWith('/repo/quoted/')
          ? [{ dir: '/repo/quoted', name: 'CLAUDE.md', content: 'QUOTED RULE', parts: [{ path: '/repo/quoted/CLAUDE.md', content: 'QUOTED RULE' }] }]
          : [],
    })
    await hQuoted.fire('session.start', { isInteractive: true })
    const quotedPrompts: Array<Array<{ type: string; text?: string }>> = []
    hQuoted.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        hQuoted.pushDriverEvent({ type: 'ready', sessionId: 'acp-sw-quoted', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        quotedPrompts.push(cmd.prompt as Array<{ type: string; text?: string }>)
        hQuoted.pushDriverEvent({ type: 'prompt_active', turnSeq })
        if (quotedPrompts.length === 1) {
          hQuoted.pushDriverEvent({ type: 'agy_tool_start', turnSeq, toolCallId: 'q1', title: 'File quoted/a.ts', paths: ['/repo/quoted/a.ts'] })
        }
        hQuoted.pushDriverEvent({ type: 'text', turnSeq, text: 'Ok' })
        hQuoted.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })
    await hQuoted.runTurnStep({ turnId: 'q1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 5 })
    await hQuoted.fire('turn.complete', { turnId: 'q1', reason: 'answer' })
    hQuoted.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'Ok' }] })
    hQuoted.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'Next' }] })
    await hQuoted.runTurnStep({ turnId: 'q2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 7 })
    await hQuoted.fire('turn.complete', { turnId: 'q2', reason: 'answer' })
    expect(quotedPrompts[1]!.map(b => b.text ?? '').join('\n')).toContain('Contents of /repo/quoted/CLAUDE.md:\n\nQUOTED RULE')
  })

  test('to-human claude_message(final: true) settles ACP to record a /rewind checkpoint and falls back on failed settle', async () => {
    const forkBodies: Array<Record<string, unknown>> = []
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      tools: [{ name: 'mcp__to-human__message', description: 'Send message', mcp: true }],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Turn 1 task' }] }],
      httpFetch: async (_url, init) => {
        forkBodies.push(JSON.parse(String(init.body ?? '{}')) as Record<string, unknown>)
        return {
          status: 200,
          ok: true,
          headers: { 'content-type': 'application/json' },
          text: JSON.stringify({ ok: true, sessionId: `acp-tohuman-rw-${forkBodies.length}` }),
        }
      },
    })
    await h.fire('session.start', { isInteractive: true })
    let turnNum = 0
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({
          type: 'ready',
          sessionId: 'acp-th-1',
          resumed: false,
          control: { url: 'http://127.0.0.1:9/control', token: 'ctl' },
        })
      } else if (cmd.type === 'prompt') {
        turnNum += 1
        const turnSeq = cmd.turnSeq as number
        if (turnNum === 1) {
          // Batch an interim claude_message alongside the final one to verify BOTH are answered
          // and only the last result carries closingFinal: true.
          h.pushDriverEvent({
            type: 'mcp_tool_calls',
            turnSeq,
            calls: [
              { callId: 'm_interim_1', name: 'claude_message', arguments: { text: 'Interim update' } },
              { callId: 'm_final_1', name: 'claude_message', arguments: { text: 'Turn 1 delivered', final: true } },
            ],
          })
        } else {
          h.pushDriverEvent({
            type: 'mcp_tool_calls',
            turnSeq,
            calls: [{ callId: 'm_final_2', name: 'claude_message', arguments: { text: 'Turn 2 delivered', final: true } }],
          })
        }
      } else if (cmd.type === 'mcp_tool_result' && cmd.closingFinal === true) {
        if (cmd.callId === 'm_final_1') {
          h.pushDriverEvent({ type: 'final_settled', turnSeq: cmd.turnSeq as number, ok: true, lastMessageId: 'step-th-1' })
        } else {
          // Simulate failed settle on turn 2: should cancel without recording a checkpoint for turn 2
          h.pushDriverEvent({ type: 'final_settled', turnSeq: cmd.turnSeq as number, ok: false })
        }
      }
    })

    // Turn 1: Neon calls interim + final claude_message in one batch; to-human short-circuits and fires turn.complete.
    const s1 = await h.runTurnStep({ turnId: 'th1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    const toolChunks1 = s1.chunks.filter((c): c is Extract<TurnStepChunk, { kind: 'tool' }> => c.kind === 'tool')
    expect(toolChunks1.length).toBe(2)
    const idInterim = toolChunks1[0]!.id
    const id1 = toolChunks1[1]!.id
    h.currentMessages.push({
      role: 'assistant',
      content: [
        { type: 'tool_use', id: idInterim, name: 'mcp__to-human__message', input: { text: 'Interim update' } },
        { type: 'tool_use', id: id1, name: 'mcp__to-human__message', input: { text: 'Turn 1 delivered', final: true } },
      ],
    })
    h.currentMessages.push({
      role: 'user',
      content: [
        { type: 'tool_result', tool_use_id: idInterim, content: 'sent', is_error: false },
        { type: 'tool_result', tool_use_id: id1, content: 'sent', is_error: false },
      ],
    })
    await h.fire('turn.complete', { turnId: 'th1', reason: 'answer' })

    const resInterim = h.sentToDriver.find(c => c.type === 'mcp_tool_result' && c.callId === 'm_interim_1')
    const res1 = h.sentToDriver.find(c => c.type === 'mcp_tool_result' && c.callId === 'm_final_1')
    expect(resInterim).toMatchObject({ callId: 'm_interim_1', isError: false })
    expect(resInterim?.closingFinal).toBeUndefined()
    expect(res1).toMatchObject({ closingFinal: true, turnSeq: 1, isError: false })
    expect(h.sentToDriver.some(c => c.type === 'cancel')).toBe(false)

    // Turn 2: failed settle sends cancel and does not record a turn 2 checkpoint.
    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'Turn 2 task' }] })
    const s2 = await h.runTurnStep({ turnId: 'th2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 4 })
    const tc2 = s2.chunks.find(c => c.kind === 'tool')
    const id2 = tc2 && tc2.kind === 'tool' ? tc2.id : ''
    h.currentMessages.push({
      role: 'assistant',
      content: [{ type: 'tool_use', id: id2, name: 'mcp__to-human__message', input: { text: 'Turn 2 delivered', final: true } }],
    })
    h.currentMessages.push({
      role: 'user',
      content: [{ type: 'tool_result', tool_use_id: id2, content: 'sent', is_error: false }],
    })
    await h.fire('turn.complete', { turnId: 'th2', reason: 'answer' })
    expect(h.sentToDriver.some(c => c.type === 'cancel')).toBe(true)

    // Rewind back to Turn 1: should fork at step-th-1 instead of dropping ACP!
    h.currentMessages.splice(3)
    const rw = await h.fire(
      'session.load',
      {
        id: 'claude-sess-1',
        messages: [
          { role: 'user', text: '', toolUses: [], handle: 'h1' },
          { role: 'assistant', text: '', toolUses: [], handle: 'h2' },
          { role: 'user', text: '', toolUses: [], handle: 'h3' },
        ],
      },
      undefined,
      { id: 'claude-sess-1' },
    )
    expect(rw.result).toEqual({ id: 'claude-sess-1' })
    expect(forkBodies).toEqual([{ messageId: 'step-th-1' }])
    expect(h.storeMap.get('mainAcpSession:claude-sess-1')?.value).toMatchObject({
      acpSessionId: 'acp-tohuman-rw-1',
    })
  })

  test('forwards --add-dir and runtime /add-dir (classic.DirectoryAdded) as ACP additionalDirectories and walks nested CLAUDE.md inside them', async () => {
    // Only env_info_simple is read from composedSections (plugin sections quoting examples are ignored),
    // and historical # Environment reminders are not unioned when env_info_simple is present.
    const parsed = extractAdditionalDirectories(
      [
        {
          id: 'env_info_simple',
          scope: 'session',
          text: '# Environment\n - Primary working directory: /repo\n - Additional working directories:\n  - /extra/b/\n  - /extra/a\n  - /repo\n - Platform: darwin',
        },
        {
          id: 'some-plugin:docs',
          scope: 'session',
          text: 'Example:\n - Additional working directories:\n  - /fake/quoted',
        },
      ],
      [
        {
          role: 'user',
          content: [
            {
              type: 'text',
              text: '<system-reminder>\n# Environment\n - Additional working directories:\n  - /stale/from-history\n</system-reminder>',
            },
          ],
        },
      ],
      '/repo',
      new Set(['/extra/d/']),
    )
    expect(parsed).toEqual(['/extra/a', '/extra/b', '/extra/d'])

    // Fallback when env_info_simple is absent uses ONLY the latest # Environment reminder.
    const fallbackParsed = extractAdditionalDirectories(
      null,
      [
        {
          role: 'user',
          content: [
            { type: 'text', text: '<system-reminder>\n# Environment\n - Additional working directories:\n  - /stale/old\n</system-reminder>' },
          ],
        },
        {
          role: 'user',
          content: [
            { type: 'text', text: '<system-reminder>\n# Environment\n - Additional working directories:\n  - /current/one\n</system-reminder>' },
          ],
        },
      ],
      '/repo',
    )
    expect(fallbackParsed).toEqual(['/current/one'])

    const h = makeMainHarness({
      cwd: '/repo',
      initialModel: MAIN_NEON_MODEL_ID,
      composedSections: [
        {
          id: 'env_info_simple',
          scope: 'session',
          text: '# Environment\n - Additional working directories:\n  - /repo/packages/app\n  - /extra/two\n  - /extra/two/sub\n - Platform: darwin',
        },
      ],
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Start' }] }],
      ancestors: req =>
        req.of?.startsWith('/extra/two/sub/')
          ? [{ dir: '/extra/two/sub', name: 'CLAUDE.md', content: 'EXTRA TWO RULE', parts: [{ path: '/extra/two/sub/CLAUDE.md', content: 'EXTRA TWO RULE' }] }]
          : [],
    })
    await h.fire('session.start', { isInteractive: true })
    let turnCount = 0
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: String(cmd.resumeSessionId ?? 'acp-adddir-1'), resumed: Boolean(cmd.resumeSessionId) })
      } else if (cmd.type === 'prompt') {
        turnCount += 1
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        if (turnCount === 2) {
          h.pushDriverEvent({
            type: 'agy_tool_start',
            turnSeq,
            toolCallId: 'e1',
            title: 'File x.ts',
            paths: ['/repo/packages/app/src/a.ts', '/extra/two/sub/x.ts'],
          })
        }
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'OK' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      }
    })

    await h.runTurnStep({ turnId: 'ad1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    await h.fire('turn.complete', { turnId: 'ad1', reason: 'answer' })

    // Runtime /add-dir triggers classic.DirectoryAdded, which restarts driver + resumes the same ACP session
    await h.fire('classic.DirectoryAdded', { directory: '/extra/three/', source: 'slash_command' })
    h.currentMessages.push({ role: 'assistant', content: [{ type: 'text', text: 'OK' }] })
    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'Inspect overlapping roots' }] })
    await h.runTurnStep({ turnId: 'ad2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    await h.fire('turn.complete', { turnId: 'ad2', reason: 'answer' })

    const inits = h.sentToDriver.filter(c => c.type === 'init')
    expect(inits.length).toBe(2)
    expect(inits[0]!.additionalDirectories).toEqual(['/extra/two', '/extra/two/sub', '/repo/packages/app'])
    expect(inits[1]!.additionalDirectories).toEqual(['/extra/three', '/extra/two', '/extra/two/sub', '/repo/packages/app'])
    expect(inits[1]!.resumeSessionId).toBe('acp-adddir-1')
    // Overlapping root inside cwd keeps cwd boundary; overlapping additional roots keep outermost boundary
    expect(h.ancestorCalls.some(c => c.of === '/repo/packages/app/src/a.ts' && c.below === '/repo')).toBe(true)
    expect(h.ancestorCalls.some(c => c.of === '/extra/two/sub/x.ts' && c.below === '/extra/two')).toBe(true)
  })

  test('passes active effort into Neon /compact fork, reset_session, and side forks without output_config.effort', async () => {
    const sideBodies: Array<Record<string, unknown>> = []
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Do deep work' }] }],
      httpFetch: async (_url, init) => {
        sideBodies.push(JSON.parse(String(init.body ?? '{}')) as Record<string, unknown>)
        return {
          status: 200,
          ok: true,
          headers: { 'content-type': 'application/json' },
          text: JSON.stringify({ ok: true, text: 'Side answer' }),
        }
      },
    })
    await h.fire('session.start', { isInteractive: true })
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({
          type: 'ready',
          sessionId: 'acp-eff-1',
          resumed: false,
          control: { url: 'http://127.0.0.1:9/control', token: 'ctl' },
        })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'text', turnSeq, text: 'Done' })
        h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
      } else if (cmd.type === 'compact') {
        h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: true, text: 'Summary at xhigh' })
      } else if (cmd.type === 'reset_session') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-eff-2', resumed: false })
      }
    })
    await h.runTurnStep({ turnId: 'ef1', index: 0, model: MAIN_NEON_MODEL_ID, effort: 'xhigh', messageCount: 1 })
    await h.fire('turn.complete', { turnId: 'ef1', reason: 'answer' })

    // Engine side request with NO output_config.effort must still pass active modelId (gemini-4-neon-xhigh)
    await h.fire('http.fetch', {
      url: 'https://api.anthropic.com/v1/messages',
      init: {
        method: 'POST',
        body: JSON.stringify({
          model: MAIN_NEON_MODEL_ID,
          messages: [{ role: 'user', content: 'Quick /btw question' }],
        }),
      },
    })
    expect(sideBodies[0]?.modelId).toBe('gemini-4-neon-xhigh')

    await h.fire('session.compact', { trigger: 'manual', messages: [] })

    const compactCmd = h.sentToDriver.find(c => c.type === 'compact')
    const resetCmd = h.sentToDriver.find(c => c.type === 'reset_session')
    expect(compactCmd?.modelId).toBe('gemini-4-neon-xhigh')
    expect(resetCmd?.modelId).toBe('gemini-4-neon-xhigh')

    // Fallback to CLAUDE_CODE_EFFORT_LEVEL when compacting before any Neon turn ran in this process
    const hEnv = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      initialEnv: { CLAUDE_CODE_EFFORT_LEVEL: 'low' },
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Pre-compact' }] }],
    })
    await hEnv.fire('session.start', { isInteractive: true })
    hEnv.setDriverHandler(cmd => {
      if (cmd.type === 'init') hEnv.pushDriverEvent({ type: 'ready', sessionId: 'acp-env-1', resumed: false })
      else if (cmd.type === 'compact') hEnv.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: true, text: 'Summary at low' })
      else if (cmd.type === 'reset_session') hEnv.pushDriverEvent({ type: 'ready', sessionId: 'acp-env-2', resumed: false })
    })
    await hEnv.fire('session.compact', { trigger: 'manual', messages: [] })
    expect(hEnv.sentToDriver.find(c => c.type === 'compact')?.modelId).toBe('gemini-4-neon-low')
    expect(hEnv.sentToDriver.find(c => c.type === 'reset_session')?.modelId).toBe('gemini-4-neon-low')
  })

  test('bridges ScheduleWakeup, PushNotification, and ReportFindings in catalog and tool mapper', () => {
    const catalog = buildHarnessCatalog([
      { name: 'ScheduleWakeup', description: 'Schedule wake-up', mcp: false },
      { name: 'PushNotification', description: 'Send push notification', mcp: false },
      { name: 'ReportFindings', description: 'Report review findings', mcp: false },
    ])
    const names = catalog.tools.map(t => t.name)
    expect(names).toContain('claude_schedule_wakeup')
    expect(names).toContain('claude_push_notification')
    expect(names).toContain('claude_report_findings')

    expect(
      mapMcpCallToClaudeTool(
        { callId: 'c1', name: 'claude_schedule_wakeup', arguments: { delaySeconds: 120, reason: 'poll', prompt: '/loop', noop: true } },
        catalog,
      ),
    ).toEqual({
      toolName: 'ScheduleWakeup',
      input: { delaySeconds: 120, reason: 'poll', prompt: '/loop', noop: true },
      isFinalToHumanMessage: false,
    })
    expect(
      mapMcpCallToClaudeTool(
        { callId: 'c2', name: 'claude_push_notification', arguments: { message: 'Build green' } },
        catalog,
      ),
    ).toEqual({
      toolName: 'PushNotification',
      input: { message: 'Build green' },
      isFinalToHumanMessage: false,
    })
    expect(
      mapMcpCallToClaudeTool(
        { callId: 'c3', name: 'claude_report_findings', arguments: { level: 'high', findings: [] } },
        catalog,
      ),
    ).toEqual({
      toolName: 'ReportFindings',
      input: { level: 'high', findings: [] },
      isFinalToHumanMessage: false,
    })
  })

  test('mid-turn auto-compact succeeds while paused between tool_use steps and continues cleanly on the next step without duplicating the summary', async () => {
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Run tests and finish refactor' }] }],
    })
    await h.fire('session.start', { isInteractive: true })

    let promptCount = 0
    let resetSystemPrompt = ''
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-auto-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        promptCount += 1
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        if (promptCount === 1) {
          h.pushDriverEvent({ type: 'context_usage', turnSeq, used: 481_527, size: 512_000 })
          h.pushDriverEvent({
            type: 'mcp_tool_calls',
            turnSeq,
            calls: [{ callId: 'b1', name: 'claude_bash', arguments: { command: 'npm test' } }],
          })
        } else {
          h.pushDriverEvent({ type: 'context_usage', turnSeq, used: 18_000, size: 512_000 })
          h.pushDriverEvent({ type: 'text', turnSeq, text: 'Refactor completed after auto-compact.' })
          h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
        }
      } else if (cmd.type === 'compact') {
        h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: true, text: 'Summary: tests passed (TOKEN-8812), finish refactor.' })
      } else if (cmd.type === 'reset_session') {
        resetSystemPrompt = String(cmd.systemPromptAppend ?? '')
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-auto-2', resumed: false })
      }
    })

    // Step 0 pauses on Bash with context fill over Claude's auto-compact threshold
    const s0 = await h.runTurnStep({ turnId: 'auto-t1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(s0.result.stopReason).toBe('tool_use')
    expect(s0.result.usage?.input_tokens).toBe(481_527)
    const toolChunk = s0.chunks.find(c => c.kind === 'tool')
    const toolUseId = toolChunk && toolChunk.kind === 'tool' ? toolChunk.id : ''

    // Claude executes Bash and appends tool_result, then fires mid-turn session.compact({ trigger: 'auto' })
    h.currentMessages.push(
      { role: 'assistant', content: [{ type: 'tool_use', id: toolUseId, name: 'Bash', input: { command: 'npm test' } }] },
      { role: 'user', content: [{ type: 'tool_result', tool_use_id: toolUseId, content: 'TOKEN-8812 ALL TESTS PASSED', is_error: false }] },
    )
    const compactRes = await h.fire('session.compact', { trigger: 'auto', messages: [] })
    expect(compactRes.passedThrough).toBe(false)
    const compacted = compactRes.result as { messages?: Array<{ text: string }>; skip?: string; tokensBefore?: number }
    expect(compacted.skip).toBeUndefined()
    expect(compacted.tokensBefore).toBe(481_527)
    expect(compacted.messages?.[0]?.text).toContain('TOKEN-8812')
    expect(compacted.messages?.[0]?.text).toContain('continue the conversation from where we left off')

    // Compaction prompt carried the just-completed Bash tool_result that agy had not yet received
    const compactCmd = h.sentToDriver.find(c => c.type === 'compact')
    const compactPromptText = (compactCmd?.prompt as Array<{ text: string }>)[0]!.text
    expect(compactPromptText).toContain('TOKEN-8812 ALL TESTS PASSED')
    expect(resetSystemPrompt).toContain('Summary: tests passed (TOKEN-8812), finish refactor.')

    // Claude replaces transcript with the compaction summary and immediately invokes step 1 of the SAME turnId
    h.currentMessages.splice(0, h.currentMessages.length, {
      role: 'user',
      content: [{ type: 'text', text: compacted.messages![0]!.text }],
    })
    const s1 = await h.runTurnStep({ turnId: 'auto-t1', index: 1, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(s1.result.stopReason).toBe('end_turn')
    expect(s1.result.answer).toBe('Refactor completed after auto-compact.')
    expect(h.sentToDriver.some(c => c.type === 'mcp_tool_result')).toBe(false)

    // Step 1 sent a crisp continuation prompt without duplicating the compaction summary already in systemPromptAppend
    const prompts = h.sentToDriver.filter(c => c.type === 'prompt')
    expect(prompts.length).toBe(2)
    const secondPromptBlocks = prompts[1]!.prompt as Array<{ text: string }>
    expect(secondPromptBlocks.map(b => b.text)).toEqual([AUTO_COMPACT_CONTINUATION_PROMPT])
  })

  test('session.compact still skips while a turn.step is actively streaming (inStep === true)', async () => {
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Long streaming step' }] }],
    })
    await h.fire('session.start', { isInteractive: true })

    let releaseTurn: (() => void) | null = null
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-stream-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        releaseTurn = () => {
          h.pushDriverEvent({ type: 'text', turnSeq, text: 'Streamed done.' })
          h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
        }
      }
    })

    const stepPromise = h.runTurnStep({ turnId: 'st-1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    for (let i = 0; i < 40 && !releaseTurn; i++) {
      await Promise.resolve()
    }
    expect(releaseTurn).not.toBeNull()

    const compactRes = await h.fire('session.compact', { trigger: 'auto', messages: [] })
    expect((compactRes.result as { skip?: string }).skip).toContain('currently streaming')
    expect(h.sentToDriver.some(c => c.type === 'compact')).toBe(false)

    releaseTurn!()
    const s0 = await stepPromise
    expect(s0.result.answer).toBe('Streamed done.')
  })

  test('failed or interrupted mid-turn auto-compact recovers completed tool results on the next step without replaying the original prompt', async () => {
    const h = makeMainHarness({
      initialModel: MAIN_NEON_MODEL_ID,
      apiMessages: [{ role: 'user', content: [{ type: 'text', text: 'Deploy database migration ONCE' }] }],
    })
    await h.fire('session.start', { isInteractive: true })

    let promptCount = 0
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-rec-1', resumed: false })
      } else if (cmd.type === 'prompt') {
        promptCount += 1
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        if (promptCount === 1) {
          h.pushDriverEvent({ type: 'context_usage', turnSeq, used: 470_000, size: 512_000 })
          h.pushDriverEvent({
            type: 'mcp_tool_calls',
            turnSeq,
            calls: [{ callId: 'b1', name: 'claude_bash', arguments: { command: 'migrate up' } }],
          })
        } else {
          h.pushDriverEvent({ type: 'text', turnSeq, text: 'Verified migration output.' })
          h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
        }
      } else if (cmd.type === 'compact') {
        h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: false, message: 'fork failed transiently' })
      }
    })

    const s0 = await h.runTurnStep({ turnId: 'rec-t1', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 1 })
    expect(s0.result.stopReason).toBe('tool_use')
    const toolChunk = s0.chunks.find(c => c.kind === 'tool')
    const toolUseId = toolChunk && toolChunk.kind === 'tool' ? toolChunk.id : ''

    h.currentMessages.push(
      { role: 'assistant', content: [{ type: 'tool_use', id: toolUseId, name: 'Bash', input: { command: 'migrate up' } }] },
      {
        role: 'user',
        content: [
          { type: 'tool_result', tool_use_id: toolUseId, content: 'MIGRATION_APPLIED_V42', is_error: false },
          { type: 'text', text: 'Also check the row count right after.' },
        ],
      },
    )

    // Mid-turn auto-compact fails after cancelling the paused prompt
    const compactRes = await h.fire('session.compact', { trigger: 'auto', messages: [] })
    expect((compactRes.result as { skip?: string }).skip).toContain('fork failed transiently')

    // Next step continues directly with MIGRATION_APPLIED_V42 + trailing user steering and does NOT replay "Deploy database migration ONCE"
    const s1 = await h.runTurnStep({ turnId: 'rec-t1', index: 1, model: MAIN_NEON_MODEL_ID, messageCount: 3 })
    expect(s1.result.answer).toBe('Verified migration output.')
    const prompts = h.sentToDriver.filter(c => c.type === 'prompt')
    expect(prompts.length).toBe(2)
    const secondPromptText = JSON.stringify(prompts[1]!.prompt)
    expect(secondPromptText).toContain('MIGRATION_APPLIED_V42')
    expect(secondPromptText).toContain('Also check the row count right after.')
    expect(secondPromptText).not.toContain('Deploy database migration ONCE')

    // A different turnId must NOT inherit a stale failed-compaction recovery batch from an earlier aborted turn
    h.setDriverHandler(cmd => {
      if (cmd.type === 'init') {
        h.pushDriverEvent({ type: 'ready', sessionId: 'acp-rec-2', resumed: false })
      } else if (cmd.type === 'prompt') {
        const turnSeq = cmd.turnSeq as number
        h.pushDriverEvent({ type: 'prompt_active', turnSeq })
        if (JSON.stringify(cmd.prompt).includes('Second tool call')) {
          h.pushDriverEvent({
            type: 'mcp_tool_calls',
            turnSeq,
            calls: [{ callId: 'b2', name: 'claude_bash', arguments: { command: 'echo stale' } }],
          })
        } else {
          h.pushDriverEvent({ type: 'text', turnSeq, text: 'Fresh turn handled.' })
          h.pushDriverEvent({ type: 'turn_done', turnSeq, stopReason: 'end_turn', usage: null })
        }
      } else if (cmd.type === 'compact') {
        h.pushDriverEvent({ type: 'compact_done', reqId: cmd.reqId, ok: false, message: 'aborted' })
      }
    })
    h.currentMessages.push(
      { role: 'assistant', content: [{ type: 'text', text: 'Verified migration output.' }] },
      { role: 'user', content: [{ type: 'text', text: 'Second tool call' }] },
    )
    await h.fire('turn.complete', { turnId: 'rec-t1', reason: 'answer' })
    await h.runTurnStep({ turnId: 'rec-t2', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 5 })
    await h.fire('session.compact', { trigger: 'auto', messages: [] })
    // New turn rec-t3 starts before rec-t2's turn.complete: must send rec-t3's prompt, NOT rec-t2's recovery
    h.currentMessages.push({ role: 'user', content: [{ type: 'text', text: 'Unrelated brand new request' }] })
    const s3 = await h.runTurnStep({ turnId: 'rec-t3', index: 0, model: MAIN_NEON_MODEL_ID, messageCount: 6 })
    expect(s3.result.answer).toBe('Fresh turn handled.')
    const lastPrompt = h.sentToDriver.filter(c => c.type === 'prompt').pop()!
    expect(JSON.stringify(lastPrompt.prompt)).toContain('Unrelated brand new request')
    expect(JSON.stringify(lastPrompt.prompt)).not.toContain('auto-compaction did not complete')
  })
})
