import { describe, expect, test, tier } from 'claude-code/testing'
import type { AgentInfo, EngineInterface, On, ToolInfo } from 'claude-code'

import {
  AGENT_REGISTRY_TOOL,
  LIST_AGENTS_TOOL,
  LIST_ENV_TOOL,
  MESSAGE_AGENT_TOOL,
  SEARCH_THREADS_TOOL,
  SEND_MESSAGE_AGENT_TOOL,
  SPAWN_THREAD_TOOL,
  STOP_THREAD_TOOL,
  TOOLS_MARK,
  formatSearchResult,
  hasQualifier,
  hasUnquotedWhitespace,
  parseSubagentAddress,
  withSminosTools,
} from '../../hooks/mods/tools-schema'
import { registerTools, runAgentRegistry, runListEnv, runMessageAgent, runSearchThreads, runSpawnThread, runStopThread, sendMessageRefusal } from '../../hooks/mods/tools'
import { messageView } from '../../hooks/mods/message-row'
import { LIFTED, STILL_STOPPED, isHeldByStop, registerStopped, resetStopped } from '../../hooks/mods/stopped'

tier('user')

const SESSION = '1a000001-0000-4000-8000-000000000001'

type ProcAnswer = { exitCode: number; stdout?: string; stderr?: string } | Error
type CallAnswer = { result?: unknown; text?: string; deny?: string; isError?: boolean }

function mockEngine(options: {
  session?: string
  mode?: string
  agents?: AgentInfo[]
  /** `$.state` as an earlier module left it: whether the person has written since their Stop. */
  written?: boolean
  proc?: ProcAnswer[] | ((argv: string[], opts?: { stdin?: string; env?: Record<string, string> }) => ProcAnswer)
  agentCall?: CallAnswer[] | ((args: { tool: string; input: Record<string, unknown>; agentId?: string }) => CallAnswer)
} = {}) {
  const runs: Array<{ argv: string[]; stdin?: string; env?: Record<string, string> }> = []
  const calls: Array<{ tool: string; input: Record<string, unknown>; agentId?: string }> = []
  const procQueue = Array.isArray(options.proc) ? [...options.proc] : null
  const callQueue = Array.isArray(options.agentCall) ? [...options.agentCall] : null
  const toasts: Array<string | undefined> = []

  const $ = {
    ui: { toast: (text: string | undefined) => void toasts.push(text) },
    plugin: { root: '/plugin' },
    session: { id: async () => options.session ?? SESSION },
    state: {
      get: async (ref: { plugin: string; key: string }) => {
        if (ref.plugin === 'engine' && ref.key === 'mode') {
          return { value: options.mode ?? 'default', version: 1 }
        }
        return { value: ref.key === 'writtenSinceStop' ? options.written : undefined, version: 0 }
      },
      set: async () => ({ isSet: true, version: 1 }),
    },
    agent: {
      list: async () => options.agents ?? [],
      call: async (args: { tool: string; input: Record<string, unknown>; agentId?: string }) => {
        calls.push(args)
        const ans = typeof options.agentCall === 'function' ? options.agentCall(args) : (callQueue?.shift() ?? { text: `Sent to ${args.input.to}` })
        return ans
      },
    },
    process: {
      run: async (argv: string[], opts?: { stdin?: string; env?: Record<string, string> }) => {
        runs.push({ argv, stdin: opts?.stdin, env: opts?.env })
        const ans = typeof options.proc === 'function' ? options.proc(argv, opts) : (procQueue?.shift() ?? { exitCode: 0, stdout: '', stderr: '' })
        if (ans instanceof Error) {
          throw ans
        }
        return {
          exitCode: ans.exitCode,
          stdout: ans.stdout ?? '',
          stderr: ans.stderr ?? '',
          isStdoutTruncated: false,
          isStderrTruncated: false,
        }
      },
    },
  }
  return { $: $ as unknown as EngineInterface, runs, toasts, calls }
}

function makeAgent(id: string, extra: Partial<AgentInfo> = {}): AgentInfo {
  return {
    id,
    description: extra.description ?? 'worker',
    type: extra.type ?? 'general-purpose',
    status: extra.status ?? 'running',
    kind: extra.kind ?? 'local_agent',
    taskStatus: extra.taskStatus ?? 'running',
    label: extra.label ?? 'working',
    startTime: extra.startTime ?? 0,
    ...extra,
  } as AgentInfo
}

function okOf(r: { result?: string; deny?: string }): string {
  expect('result' in r).toBe(true)
  return r.result ?? ''
}
function denyOf(r: { result?: string; deny?: string }): string {
  expect('deny' in r).toBe(true)
  return r.deny ?? ''
}

describe('tools-schema helpers', () => {
  // Past any of these the engine leaves the tool out of every session, and says so in the debug log alone (2.1.358).
  test('every tool entry keeps the engine\'s limits on its texts', () => {
    const limits = { searchHint: 256, whenToUse: 400, title: 64 } as const
    const over = withSminosTools([]).flatMap((tool) =>
      (Object.keys(limits) as (keyof typeof limits)[]).flatMap((key) => {
        const text = tool[key] ?? ''
        return text.length > limits[key] || /[\p{Cc}\p{Cf}]/u.test(text) ? [`${tool.name}.${key}: ${text.length}`] : []
      }),
    )
    expect(over).toEqual([])
  })

  test('withSminosTools removes ListAgents and adds all six tools without duplicates', () => {
    const base: ToolInfo[] = [
      { name: 'Bash', description: 'Run bash', mcp: false },
      { name: LIST_AGENTS_TOOL, description: 'Built-in ListAgents', mcp: false },
    ]
    const first = withSminosTools(base)
    const second = withSminosTools(first)
    expect(second.map((t) => t.name)).toEqual([
      'Bash',
      SPAWN_THREAD_TOOL,
      MESSAGE_AGENT_TOOL,
      AGENT_REGISTRY_TOOL,
      LIST_ENV_TOOL,
      SEARCH_THREADS_TOOL,
      STOP_THREAD_TOOL,
    ])
    expect(first.find((t) => t.name === SPAWN_THREAD_TOOL)?.isDeferred).toBe(true)
    expect(first.find((t) => t.name === MESSAGE_AGENT_TOOL)?.isDeferred).toBe(false)
    expect(first.find((t) => t.name === AGENT_REGISTRY_TOOL)?.isDeferred).toBe(false)
    expect(first.find((t) => t.name === AGENT_REGISTRY_TOOL)?.isReadOnly).toBe(true)
    expect(first.find((t) => t.name === LIST_ENV_TOOL)?.isDeferred).toBe(true)
    expect(first.find((t) => t.name === SEARCH_THREADS_TOOL)?.isDeferred).toBe(true)
    expect(first.find((t) => t.name === STOP_THREAD_TOOL)?.isDeferred).toBe(true)
    expect(first.find((t) => t.name === STOP_THREAD_TOOL)?.isDestructive).toBe(true)
  })

  test('hasUnquotedWhitespace, hasQualifier, and parseSubagentAddress', () => {
    expect(hasUnquotedWhitespace('@a @b')).toBe(true)
    expect(hasUnquotedWhitespace('@"my session"')).toBe(false)
    expect(hasQualifier('@proj/peer')).toBe(true)
    expect(hasQualifier('@peer')).toBe(false)
    const id = `${SESSION}.sub_1`
    for (const address of [`@proj/${id}`, `@${id}`, `@"proj/${id}"`, `@"${id}"`, `@proj/"${id}"`]) {
      expect(parseSubagentAddress(address)).toEqual({ session: SESSION, agent: 'sub_1' })
    }
    expect(parseSubagentAddress(`@proj/"${id}`)).toBeNull()
    expect(parseSubagentAddress('@proj/peer')).toBeNull()
  })

  test('formatSearchResult shows member summaries and only offers MessageAgent for reachable rows', () => {
    const project = { project_id: 'p1', project: 'alpha', machine: 'mac' }
    const formatted = formatSearchResult({
      matches: [
        {
          ...project, alias: 'auth-fix', short: '12345678', state: 'idle', charge: 'old assignment',
          summary: { doing: 'fixing login', made: 'added tests', next: 'verify redirects' },
        },
        { ...project, alias: 'archive', short: '87654321', state: 'retired', charge: 'prior auth work', summary: null },
      ],
    })
    expect(formatted).toContain('doing: fixing login')
    expect(formatted).toContain('made: added tests')
    expect(formatted).toContain('next: verify redirects')
    expect(formatted).not.toContain('old assignment')
    expect(formatted).toContain('charge: prior auth work')
    expect(formatted).toContain('reach: MessageAgent({ to: "@p1/12345678"')
    expect(formatted).toContain('status: ended/unreachable (retired)')
    expect(formatted).not.toContain('MessageAgent({ to: "@p1/87654321"')
  })

  test('formatSearchResult uses the verified address, otherwise the full session instead of a colliding short', () => {
    const row = { project: 'p1', session: SESSION, short: '1a000001', alias: 'lead', state: 'idle' }
    const verified = formatSearchResult({ matches: [{ ...row, address: ' @p1/lead ' }] })
    const quoted = formatSearchResult({ matches: [{ ...row, address: '@"p1/build lead"' }] })
    expect(quoted).toContain('reach: MessageAgent({ to: "@\\"p1/build lead\\""')
    expect(verified).toContain('reach: MessageAgent({ to: "@p1/lead"')
    for (const match of [row, { ...row, address: ' ' }, { ...row, project_id: 'p1', project: 'Alpha' }]) {
      const fallback = formatSearchResult({ matches: [match] })
      expect(fallback).toContain(`reach: MessageAgent({ to: "@p1/${SESSION}"`)
      expect(fallback).not.toContain('@p1/1a000001"')
    }
    expect(formatSearchResult({ matches: [{ ...row, project: undefined }] })).toContain(`reach: MessageAgent({ to: "@${SESSION}"`)
  })

  test('formatSearchResult checks end independently of state, keeping stopped threads wakeable', () => {
    const row = { project_id: 'p1', short: '12345678', state: 'stopped' }
    expect(formatSearchResult({ matches: [row] })).toContain('reach: MessageAgent(')
    for (const ended of [{ ...row, end: 'ended' }, { ...row, state: 'gone' }, { ...row, state: 'vacant' }]) {
      expect(formatSearchResult({ matches: [ended] })).not.toContain('reach: MessageAgent(')
    }
  })

  test('formatSearchResult formats matches and empty note cleanly', () => {
    expect(formatSearchResult({ matches: [], note: 'only checked local' })).toContain('No matching sessions found: only checked local')
    const formatted = formatSearchResult({
      matches: [{ project_id: 'p1', project: 'alpha', alias: 'auth-fix', short: '12345678', machine: 'mac', state: 'idle', why: 'touched oauth' }],
      dropped: 1,
    })
    expect(formatted).toContain('@p1/12345678')
    expect(formatted).toContain('touched oauth')
    expect(formatted).toContain('MessageAgent({ to: "@p1/12345678"')
    expect(formatted).toContain('dropped 1 unlisted reference')
  })
})

describe('registerTools hooks', () => {
  test('registers classic.SessionStart TOOLS_MARK, tool.offer lists SendMessage to main alone & hides Explore/Plan Spawn/Stop, tool.describe names MessageAgent', async () => {
    type HookRec = { event: string; matcher?: Record<string, unknown>; fn: (...args: unknown[]) => unknown; onCatch?: (...args: unknown[]) => unknown }
    const hooks: HookRec[] = []
    const on = ((event: string, a: unknown, b?: unknown) => {
      const rec: HookRec = typeof a === 'function'
        ? { event, fn: a as (...args: unknown[]) => unknown }
        : { event, matcher: a as Record<string, unknown>, fn: b as (...args: unknown[]) => unknown }
      hooks.push(rec)
      return {
        catch: (handler: (...args: unknown[]) => unknown) => {
          rec.onCatch = handler
        },
      }
    }) as unknown as On
    registerTools(on)

    const { $ } = mockEngine()

    // classic.SessionStart attaches sminos_tools: true
    const ss = hooks.find((h) => h.event === 'classic.SessionStart')!
    let passed: Record<string, unknown> = {}
    await ss.fn($, { session_id: SESSION }, async (e: Record<string, unknown>) => {
      passed = e
      return {}
    })
    expect(passed[TOOLS_MARK]).toBe(true)

    // tool.offer lists SendMessage to the main conversation alone, and runs a call any model makes of it anyway
    const offerSend = hooks.find((h) => h.event === 'tool.offer' && h.matcher?.tool === SEND_MESSAGE_AGENT_TOOL)!
    expect(await offerSend.fn($, { tool: SEND_MESSAGE_AGENT_TOOL, for: 'list' }, async () => ({ isOffered: true }))).toEqual({ isOffered: true })
    expect(await offerSend.fn($, { tool: SEND_MESSAGE_AGENT_TOOL, for: 'list', agentId: 'a1' }, async () => ({ isOffered: true }))).toEqual({ isOffered: false })
    expect(await offerSend.fn($, { tool: SEND_MESSAGE_AGENT_TOOL, for: 'call', agentId: 'a1' }, async () => ({ isOffered: true }))).toEqual({ isOffered: true })

    // tool.offer hides SpawnThread and StopThread for Explore/Plan, passes through for main/general-purpose
    const offerWrite = hooks.find((h) => h.event === 'tool.offer' && h.matcher?.tool instanceof RegExp)!
    expect(await offerWrite.fn($, { tool: SPAWN_THREAD_TOOL, subagentType: 'Explore' }, async () => ({ isOffered: true }))).toEqual({ isOffered: false })
    expect(await offerWrite.fn($, { tool: STOP_THREAD_TOOL, subagentType: 'Plan' }, async () => ({ isOffered: true }))).toEqual({ isOffered: false })
    expect(await offerWrite.fn($, { tool: SPAWN_THREAD_TOOL, subagentType: 'general-purpose' }, async () => ({ isOffered: true }))).toEqual({ isOffered: true })

    // tool.describe leaves Agent's text as it is unless it names SendMessage
    const descAgent = hooks.find((h) => h.event === 'tool.describe' && h.matcher?.tool === 'Agent')!
    const d1 = (await descAgent.fn($, { tool: 'Agent' }, async () => ({ description: 'Spawn subagent.' }))) as { description: string }
    expect(d1.description).toBe('Spawn subagent.')
    // the engine's own text names the SendMessage no list shows; an agent type's "(or SendMessage)" goes
    const engine = 'Use SendMessage with the agent\'s ID or name to continue it.\n- doperpowers:advisor: Use MessageAgent (or SendMessage) to follow up.'
    const d3 = (await descAgent.fn($, { tool: 'Agent' }, async () => ({ description: engine }))) as { description: string }
    expect(d3.description).toContain("Use MessageAgent with the agent's ID or name to continue it.")
    expect(d3.description).toContain('Use MessageAgent to follow up.')
    expect(d3.description).not.toContain('SendMessage')

    // every tool.run hook carries a fail-closed .catch
    const runHooks = hooks.filter((h) => h.event === 'tool.run')
    expect(runHooks.length).toBe(6)
    for (const rh of runHooks) {
      expect(typeof rh.onCatch).toBe('function')
      const denied = rh.onCatch!($, {}, { error: { message: 'boom' } }) as { deny?: string }
      expect(denied.deny).toContain('boom')
    }
  })
})

describe('SpawnThread', () => {
  test('a lost remote answer without an id points to the caller’s operations, not a retry by name', async () => {
    const { $ } = mockEngine({ proc: [{ exitCode: 1, stdout: '' }] })
    expect(denyOf(await runSpawnThread($, { prompt: 'Work', host: 'mini' }))).toContain('sminos peer-result')
  })

  test('fast-return started sends thread-ack and returns formatted address', async () => {
    const { $, runs } = mockEngine({
      proc: [
        {
          exitCode: 0,
          stdout: JSON.stringify({
            outcome: 'started',
            request: '0123456789abcdef',
            alias: 'worker-x',
            address: '@worker-x',
            session: '2b000002-0000-4000-8000-000000000002',
            short: '2b000002',
            worktree: 'worker-x',
            channels: ['ops'],
          }) + '\n',
        },
        { exitCode: 0, stdout: '' },
      ],
    })
    const res = await runSpawnThread($, {
      prompt: 'Fix tests',
      name: 'worker-x',
      channel: ['ops'],
      model: 'opus',
      effort: 'high',
    })
    expect(okOf(res)).toContain('@worker-x')
    expect(okOf(res)).toContain('StopThread')
    expect(runs.length).toBe(2)
    expect(runs[0]!.argv).toContain('--channel')
    expect(runs[0]!.argv).toContain('ops')
    expect(runs[0]!.argv).toContain('--model')
    expect(runs[0]!.argv).toContain('opus')
    expect(runs[0]!.argv).toContain('--effort')
    expect(runs[0]!.argv).toContain('high')
    expect(runs[0]!.stdin).toBe('Fix tests')
    expect(runs[1]!.argv).toEqual(['/plugin/skills/sminos/scripts/sminos', 'thread-ack', '0123456789abcdef'])
  })

  test('aborted signal skips thread-ack so worker/duty delivers fallback once', async () => {
    const controller = new AbortController()
    controller.abort()
    const { $, runs } = mockEngine({
      proc: [
        {
          exitCode: 0,
          stdout: JSON.stringify({
            outcome: 'started',
            request: '0123456789abcdef',
            alias: 'worker-y',
            address: '@worker-y',
            short: '2b000002',
          }) + '\n',
        },
      ],
    })
    const res = await runSpawnThread($, { prompt: 'Work' }, controller.signal)
    expect('deny' in res).toBe(true)
    expect(runs.length).toBe(1) // no thread-ack called!
  })

  test('refuses explicit blank or malformed launch options before invoking the CLI', async () => {
    const { $, runs } = mockEngine()
    for (const key of ['name', 'host', 'cwd', 'model', 'effort']) {
      for (const value of ['  ', 42]) {
        expect(denyOf(await runSpawnThread($, { prompt: 'Work', [key]: value }))).toContain(key)
      }
    }
    for (const channel of [' ', true, false, 42, ['ops', '  '], ['ops', 42]]) {
      expect(denyOf(await runSpawnThread($, { prompt: 'Work', channel }))).toContain('channel')
    }
    expect(runs).toHaveLength(0)
  })

  test('maps channel: [] to --no-channel and explicit channels to --channel', async () => {
    const accepted = { exitCode: 0, stdout: JSON.stringify({ outcome: 'accepted', request: 'req1', alias: 'w' }) + '\n' }
    const engNone = mockEngine({ proc: [accepted] })
    okOf(await runSpawnThread(engNone.$, { prompt: 'hi', channel: [] }))
    expect(engNone.runs[0]!.argv).toContain('--no-channel')
    expect(engNone.runs[0]!.argv).not.toContain('--channel')

    const engSome = mockEngine({ proc: [accepted] })
    okOf(await runSpawnThread(engSome.$, { prompt: 'hi', channel: ['ops', 'rel'] }))
    expect(engSome.runs[0]!.argv).not.toContain('--no-channel')
    expect(engSome.runs[0]!.argv.filter((a) => a === '--channel')).toHaveLength(2)
  })

  test('refuses plan mode, unaddressable subagent, and host: "new"', async () => {
    const planEng = mockEngine({ mode: 'plan' })
    expect(denyOf(await runSpawnThread(planEng.$, { prompt: 'hi' }))).toContain('plan mode')

    const unaddr = mockEngine({ agents: [makeAgent('other')] })
    expect(denyOf(await runSpawnThread(unaddr.$, { prompt: 'hi', agentId: 'ghost' }))).toContain('unaddressable')

    const normal = mockEngine()
    expect(denyOf(await runSpawnThread(normal.$, { prompt: 'hi', host: 'new' }))).toContain('devcloud vm up --enroll')
  })
})

describe('MessageAgent', () => {
  test('routes depth-1 and depth-2 parent/main and deduplicates local + own cross-session subagent address', async () => {
    const agents = [
      makeAgent('parent1', { name: 'lead' }),
      makeAgent('child2', { parentId: 'parent1', name: 'helper' }),
    ]
    // Depth-2 subagent messaging "parent" reaches parent1 (not main) with agentId: 'child2'
    const eng1 = mockEngine({ agents })
    const r1 = await runMessageAgent(eng1.$, { to: 'parent', message: 'done', agentId: 'child2' })
    expect('result' in r1).toBe(true)
    expect(eng1.calls).toEqual([{ tool: 'SendMessage', input: { to: 'parent1', message: 'done' }, agentId: 'child2' }])

    // Depth-1 subagent messaging "parent" reaches "main"
    const eng2 = mockEngine({ agents })
    await runMessageAgent(eng2.$, { to: ['parent', 'main'], message: 'all set', agentId: 'parent1' })
    expect(eng2.calls.length).toBe(1) // deduplicated!
    expect(eng2.calls[0]).toEqual({ tool: 'SendMessage', input: { to: 'main', message: 'all set' }, agentId: 'parent1' })

    // Main loop messaging "parent" or "main" is refused
    const engMain = mockEngine({ agents })
    expect(denyOf(await runMessageAgent(engMain.$, { to: 'parent', message: 'hi' }))).toContain('main session')
    expect(denyOf(await runMessageAgent(engMain.$, { to: 'main', message: 'hi' }))).toContain('main session')

    // Mixed batch naming same local subagent by name, id, and @proj/<own-session>.<agentId> deduplicates cleanly
    const engMix = mockEngine({
      agents,
      proc: [{ exitCode: 0, stdout: 'sent to @peer\n' }],
    })
    const rMix = await runMessageAgent(engMix.$, {
      to: ['lead', 'parent1', `@proj/${SESSION}.parent1`, '@peer'],
      message: 'sync up',
    })
    expect('result' in rMix).toBe(true)
    expect(engMix.calls.length).toBe(1) // only once locally!
    expect(engMix.runs.length).toBe(1)
    expect(engMix.runs[0]!.argv).toContain('--to')
    expect(engMix.runs[0]!.argv).toContain('@peer')
    expect(engMix.runs[0]!.argv).not.toContain(`@proj/${SESSION}.parent1`)
  })

  test('an engine answer that it could not deliver is a failure, not a delivery', async () => {
    const notResumed = { text: '{"success":false,"message":"Agent \\"lead\\" was not resumed: this session has no room for it."}' }
    const alone = mockEngine({ agents: [makeAgent('a1', { name: 'lead' })], agentCall: [notResumed] })
    expect(denyOf(await runMessageAgent(alone.$, { to: 'lead', message: 'hi' }))).toBe('lead: Agent "lead" was not resumed: this session has no room for it.')
    const mixed = mockEngine({ agents: [makeAgent('a1', { name: 'lead' })], agentCall: [notResumed], proc: [{ exitCode: 0, stdout: 'peer: sent\n' }] })
    expect(okOf(await runMessageAgent(mixed.$, { to: ['lead', '@peer'], message: 'hi' }))).toBe('peer: sent\nfailed: lead: Agent "lead" was not resumed: this session has no room for it.')
  })

  describe('after the person stopped the session', () => {
    const NOT_RESUMED = 'Agent "a1" was not resumed: the session was stopped and nobody has sent input since.'
    const NOT_MESSAGED = 'The main conversation was not messaged: the session was stopped and nobody has sent input since.'
    const refusing = (args: { input: Record<string, unknown> }) => {
      if (args.input.to === 'live') return { text: '{"success":true,"message":"Message queued for delivery to live at its next tool round."}' }
      return { text: JSON.stringify({ success: false, message: args.input.to === 'main' ? NOT_MESSAGED : NOT_RESUMED }) }
    }
    const agents = [makeAgent('a1', { description: 'ended one' }), makeAgent('a2', { description: 'asker' }), makeAgent('live')]
    const orderOf = (run: { argv: string[]; stdin?: string } | undefined) => {
      expect(run?.argv.slice(1)).toEqual(['bridge-work', '--session', SESSION])
      return JSON.parse(run?.stdin ?? '{}') as { op: string; text: string; sender: string }
    }

    test('until they have written, every refused message says to wait and nothing else is tried', async () => {
      for (const written of [undefined, false]) {
        for (const agentId of [undefined, 'a2']) {
          resetStopped()
          const { $, runs } = mockEngine({ agents, agentCall: refusing, ...(written !== undefined && { written }) })
          const said = denyOf(await runMessageAgent($, { to: agentId === undefined ? 'a1' : ['main', 'a1'], message: 'go on', ...(agentId !== undefined && { agentId }) }))
          expect(said).toBe(`${agentId === undefined ? 'a1' : 'main, a1'}: ${STILL_STOPPED}`)
          expect(runs).toEqual([])
        }
      }
    })

    test('once they have written, the main conversation is told once to use its own SendMessage, and a live subagent has the message', async () => {
      resetStopped()
      const { $, runs } = mockEngine({ agents, agentCall: refusing, written: true })
      const said = okOf(await runMessageAgent($, { to: ['a1', 'live', 'a2'], message: 'go on' }))
      expect(said).toContain('Message queued for delivery to live')
      expect(said.match(/Your own SendMessage is not refused: send the same message with it to a1, a2\./g)).toHaveLength(1)
      expect(runs).toEqual([])
    })

    test("a subagent's message to main goes through the inbox, and one to a stopped subagent is handed to main", async () => {
      resetStopped()
      const { $, runs } = mockEngine({ agents, agentCall: refusing, written: true, proc: () => ({ exitCode: 0 }) })
      const said = okOf(await runMessageAgent($, { to: ['main', 'a1'], message: 'the finding', agentId: 'a2' }))
      expect(said).toContain("main: put in the main conversation's inbox. Its arrival is not confirmed")
      expect(said).toContain("a1: put in the main conversation's inbox to be sent on")
      const [toMain, relay] = runs.map(orderOf)
      expect(toMain).toMatchObject({ op: 'inbox', sender: 'subagent' })
      expect(toMain!.text).toBe('[MessageAgent] From this session\'s own subagent a2 ("asker"):\nthe finding\n[To reply, use MessageAgent with to: "a2"]')
      expect(relay!.text).toContain('is sending the message below to a1')
      expect(relay!.text.endsWith('From subagent a2 ("asker"):\nthe finding')).toBe(true)
    })

    test('until they have written, a live subagent beside a stopped one has the message, and the refusal names the stopped one alone', async () => {
      resetStopped()
      const { $ } = mockEngine({ agents, agentCall: refusing, written: false })
      const said = okOf(await runMessageAgent($, { to: ['live', 'a1'], message: 'go on' }))
      expect(said).toContain('Message queued for delivery to live')
      expect(said).toContain(`failed: a1: ${STILL_STOPPED}`)
      expect(STILL_STOPPED).toContain('to those named here alone')
    })

    const hooksOf = (register: (on: On) => void, tool?: string) => {
      const hooks = new Map<string, (...args: unknown[]) => unknown>()
      register(((event: string, a: unknown, b?: unknown) => {
        if (tool === undefined || event !== 'tool.call' || (a as { tool?: unknown })?.tool === tool) {
          hooks.set(event, (typeof a === 'function' ? a : b) as (...args: unknown[]) => unknown)
        }
        return { catch: () => undefined }
      }) as unknown as On)
      return hooks
    }
    const echo = async (e: unknown) => e

    test('a held message shows the person how to lift the hold, and the prompt that lifts it tells the model once', async () => {
      resetStopped()
      const hooks = hooksOf(registerStopped)
      const { $, toasts } = mockEngine({ agents, agentCall: refusing, written: true })
      const submit = async (origin: string, turnId?: string) =>
        ((await hooks.get('prompt.submit')!($, { text: 'go on', origin: { kind: origin }, ...(turnId && { turnId }) }, echo)) as { context?: string[] }).context
      expect(await submit('composer')).toBeUndefined()
      expect(toasts).toEqual([])
      await runMessageAgent($, { to: 'a1', message: 'go on' })
      expect(toasts).toHaveLength(1)
      expect(toasts[0]).toContain('ctrl+x ctrl+s')
      expect(await submit('peer')).toBeUndefined()
      expect(toasts).toHaveLength(1)
      // Typed into a running turn: the line has been read; whether the hold is lifted is not known.
      expect(await submit('composer', 't1')).toBeUndefined()
      expect(toasts.slice(1)).toEqual([undefined])
      // A prompt another hook drops never reached the model: the next one tells it.
      await hooks.get('prompt.submit')!($, { text: 'x', origin: { kind: 'composer' } }, async () => ({ drop: 'no' }))
      expect(await submit('composer')).toEqual([LIFTED])
      expect(await submit('composer')).toBeUndefined()
      expect(toasts).toHaveLength(2)
      // A subagent's message to main alone sends nobody to SendMessage; one relayed to an ended subagent does.
      const sub = mockEngine({ agents, agentCall: refusing, written: true, proc: () => ({ exitCode: 0 }) }).$
      await runMessageAgent(sub, { to: 'main', message: 'x', agentId: 'a2' })
      expect(await submit('composer')).toBeUndefined()
      await runMessageAgent(sub, { to: 'a1', message: 'x', agentId: 'a2' })
      expect(await submit('composer')).toEqual([LIFTED])
    })

    test('a Stop while the first inbox message is sent holds the second', async () => {
      resetStopped()
      const hooks = hooksOf(registerStopped)
      const eng = mockEngine({ agents, agentCall: refusing, written: true, proc: () => {
        void hooks.get('session.stop')!(eng.$, { isTurnRunning: true, source: 'user' }, echo)
        return { exitCode: 0 }
      } })
      const said = okOf(await runMessageAgent(eng.$, { to: ['main', 'a1'], message: 'x', agentId: 'a2' }))
      expect(eng.runs).toHaveLength(1)
      expect(said).toContain("main: put in the main conversation's inbox")
      expect(said).toContain(`failed: a1: ${STILL_STOPPED}`)
    })

    test("a model's own SendMessage wakes nothing while the Stop holds; MessageAgent's delivery, a live subagent and a session never stopped pass", async () => {
      const own = hooksOf(registerTools, SEND_MESSAGE_AGENT_TOOL).get('tool.call')!
      const call = async (written: boolean | undefined, to: string, plugin = 'engine') => {
        resetStopped()
        const { $ } = mockEngine({ agents: [makeAgent('a1', { status: 'completed' }), makeAgent('live')], ...(written !== undefined && { written }) })
        return (await own($, { tool: SEND_MESSAGE_AGENT_TOOL, to, message: 'go on' }, Object.assign(async () => ({ text: 'passed' }), { origin: { plugin } }))) as { deny?: string; text?: string }
      }
      for (const to of ['a1', 'a1 [246073]', 'main', 'unknown']) expect((await call(false, to)).deny).toBe(`${to}: ${STILL_STOPPED}`)
      expect((await call(false, 'live')).text).toBe('passed')
      expect((await call(true, 'a1')).text).toBe('passed')
      expect((await call(undefined, 'a1')).text).toBe('passed')
      expect((await call(false, 'a1', 'sminos')).text).toBe('passed')
      resetStopped()
    })

    test('an inbox that did not take it is a failure; one that may have is uncertain', async () => {
      resetStopped()
      const none = mockEngine({ agents, agentCall: refusing, written: true, proc: [{ exitCode: 1, stderr: 'sminos bridge: the wake did not go: refused' }] })
      expect(denyOf(await runMessageAgent(none.$, { to: 'main', message: 'x', agentId: 'a2' }))).toContain('not sent: sminos bridge: the wake did not go')
      const maybe = mockEngine({ agents, agentCall: refusing, written: true, proc: [{ exitCode: 1, stderr: 'sminos bridge: the wake may not have arrived: reset' }] })
      expect(okOf(await runMessageAgent(maybe.$, { to: 'main', message: 'x', agentId: 'a2' }))).toContain('failed or uncertain: main: sminos bridge: the wake may not have arrived')
    })

    test('a Stop forgets what was written before it; only the person\'s own words count', async () => {
      resetStopped()
      const hooks = new Map<string, (...args: unknown[]) => unknown>()
      registerStopped(((event: string, a: unknown, b?: unknown) => {
        hooks.set(event, (typeof a === 'function' ? a : b) as (...args: unknown[]) => unknown)
        return { catch: () => undefined }
      }) as unknown as On)
      const { $ } = mockEngine({ agents, agentCall: refusing })
      const next = async (e: unknown) => e
      const submit = (origin: Record<string, unknown>) => hooks.get('prompt.submit')!($, { text: 'go on', origin, turnId: 't1' }, next)
      const answer = async () => denyOf(await runMessageAgent($, { to: 'a1', message: 'go on' }))
      await submit({ kind: 'composer' })
      await hooks.get('session.stop')!($, { isTurnRunning: true, source: 'user' }, next)
      expect(await answer()).toContain(STILL_STOPPED)
      for (const origin of [{ kind: 'peer' }, { kind: 'task-notification' }, { kind: 'plugin', name: 'x', asUser: true }]) await submit(origin)
      expect(await answer()).toContain(STILL_STOPPED)
      await submit({ kind: 'bridge' })
      expect(await answer()).toContain('Your own SendMessage is not refused')
      // Another conversation in the process was never stopped, and nothing was written in it.
      await hooks.get('session.stop')!($, { isTurnRunning: true, source: 'user' }, next)
      for (const [source, held] of [['compact', true], ['resume', false]] as const) {
        await hooks.get('classic.SessionStart')!($, { session_id: SESSION, source }, next)
        expect(await isHeldByStop($)).toBe(held)
      }
      resetStopped()
    })
  })

  describe('a subagent left behind by a background move', () => {
    const LOST = 'a3da128d52fa3bd6a'
    const said = `Agent "${LOST}" could not be resumed: No transcript found for agent ID: ${LOST}. If you read this id in a message …`
    const lost = { text: JSON.stringify({ success: false, message: said }) }
    const resumed = { text: '{"success":true,"message":"Resuming agent"}' }
    const linked = (answer: object) => ({ exitCode: 0, stdout: `${JSON.stringify(answer)}\n` })

    test('is linked and sent the same message once more, whichever loop sends it', async () => {
      for (const agentId of [undefined, 'ae5abd98d9e549d75']) {
        const eng = mockEngine({ agentCall: [lost, resumed], proc: [linked({ linked: true, why: '' })] })
        expect(okOf(await runMessageAgent(eng.$, { to: LOST, message: 'go on', agentId }))).toBe(resumed.text)
        expect(eng.runs.map((r) => [r.argv.slice(1), r.env])).toEqual([[['left-behind', 'link', LOST], { CLAUDE_CODE_SESSION_ID: SESSION }]])
        expect(eng.calls.length).toBe(2)
        expect(eng.calls[1]).toEqual(eng.calls[0])
      }
    })

    test('the engine reports it as an error or a denial too', async () => {
      for (const answer of [{ isError: true, text: said }, { deny: said }]) {
        const eng = mockEngine({ agentCall: [answer, resumed], proc: [linked({ linked: true, why: '' })] })
        expect(okOf(await runMessageAgent(eng.$, { to: LOST, message: 'go on' }))).toBe(resumed.text)
      }
    })

    test('with nothing to link the engine\'s own answer stands, and a reason sminos has is added', async () => {
      for (const proc of [linked({ linked: false, why: '' }), { exitCode: 1, stdout: '', stderr: 'no' }, new Error('timed out')]) {
        const eng = mockEngine({ agentCall: [lost], proc: [proc] })
        expect(denyOf(await runMessageAgent(eng.$, { to: LOST, message: 'go on' }))).toBe(`${LOST}: ${said}`)
        expect(eng.calls.length).toBe(1)
      }
      const busy = mockEngine({ agentCall: [lost], proc: [linked({ linked: false, why: 'it runs elsewhere' })] })
      expect(denyOf(await runMessageAgent(busy.$, { to: LOST, message: 'go on' }))).toBe(`${LOST}: ${said} (sminos: it runs elsewhere)`)
    })

    test('it is sent again once at most, and the second answer is the one told', async () => {
      const eng = mockEngine({ agentCall: [lost, lost], proc: [linked({ linked: true, why: '' })] })
      expect(denyOf(await runMessageAgent(eng.$, { to: LOST, message: 'go on' }))).toBe(`${LOST}: ${said}`)
      expect([eng.calls.length, eng.runs.length]).toEqual([2, 1])
    })

    test('another failure, or another name, links nothing', async () => {
      const stopped = mockEngine({ agentCall: [{ text: '{"success":false,"message":"was not resumed"}' }] })
      await runMessageAgent(stopped.$, { to: LOST, message: 'go on' })
      const named = mockEngine({ agentCall: [lost] })
      await runMessageAgent(named.$, { to: '../agent-x', message: 'go on' })
      expect([stopped.runs.length, named.runs.length]).toEqual([0, 0])
    })
  })

  test('the call\'s row names a local subagent by its own name and task, as the call resolved it', async () => {
    type Hook = { event: string; matcher?: Record<string, unknown>; fn: (...args: unknown[]) => unknown }
    const hooks: Hook[] = []
    const on = ((event: string, a: unknown, b?: unknown) => {
      hooks.push(typeof a === 'function' ? { event, fn: a as Hook['fn'] } : { event, matcher: a as Record<string, unknown>, fn: b as Hook['fn'] })
      return { catch: () => {} }
    }) as unknown as On
    registerTools(on)
    const output = '{"success":true,"message":"Message queued for delivery to a5d804ff68753fdeb at its next tool round."}'
    const eng = mockEngine({
      agents: [makeAgent('a5d804ff68753fdeb', { name: 'reviewer', type: 'doperpowers:reviewer-high', description: 'Review the diff' })],
      agentCall: [{ text: output }],
    })
    // The name and the agent's id spell one recipient: one delivery, drawn as one.
    const input = { to: ['reviewer', 'a5d804ff68753fdeb'], message: 'look at L42' }
    const run = hooks.find((h) => h.event === 'tool.run' && String(h.matcher?.tool) === String(new RegExp(`^${MESSAGE_AGENT_TOOL}$`)))!
    await run.fn(eng.$, { tool: MESSAGE_AGENT_TOOL, ...input, tool_use_id: 'toolu_seen' }, async () => ({}))
    const draw = hooks.find((h) => h.event === 'ui.render' && h.matcher?.component === 'ToolUse')!
    const $ = { ...(eng.$ as object), ui: { resolve: () => ({ Box: 'Box', Text: 'Text' }) } }
    const props = { tool_use_id: 'toolu_seen', tool: MESSAGE_AGENT_TOOL, input, isRunning: false, isErrored: false, isInterrupted: false, output }
    const drawn = JSON.stringify(await draw.fn($, { component: 'ToolUse', surface: 'terminal', props }, async () => null))
    expect(eng.calls.length).toBe(1)
    expect(drawn).toContain('" → reviewer"')
    expect(drawn).toContain('" (doperpowers:reviewer-high · \\"Review the diff\\")"')
    expect(drawn).toContain('"queued for its next tool round"')

    // A subagent spawned without a name goes by its task, its kind beside it; main's answer in a person's words.
    const unnamed = mockEngine({
      agents: [makeAgent('ada0a29f5443c52d9', { type: 'general-purpose', description: 'Palladion C3 authoring owner' }), makeAgent('caller1', { name: 'caller' })],
      agentCall: [{ text: '{"success":true,"message":"Resuming agent ada0a29"}' }, { text: '{"success":true,"message":"Message queued for the main conversation\'s next turn."}' }],
    })
    const both = { to: ['ada0a29f5443c52d9', 'main'], message: 'pause C3' }
    await run.fn(unnamed.$, { tool: MESSAGE_AGENT_TOOL, ...both, tool_use_id: 'toolu_unnamed', agentId: 'caller1' }, async () => ({}))
    const $u = { ...(unnamed.$ as object), ui: { resolve: () => ({ Box: 'Box', Text: 'Text' }) } }
    const shown = JSON.stringify(await draw.fn($u, { component: 'ToolUse', surface: 'terminal', props: { ...props, tool_use_id: 'toolu_unnamed', input: both } }, async () => null))
    expect(shown).toContain('"Palladion C3 authoring owner"')
    expect(shown).toContain('" (general-purpose)"')
    expect(shown).not.toContain('ada0a29f5443c52d9')
    expect(shown).toContain('"main session"')
    expect(shown).toContain('" — queued for its next turn"')

    // A row with no record of its call (a reload, a resume) names a subagent this process still knows the same way,
    // and one it does not know as written.
    const reloaded = { to: ['ada0a29f5443c52d9', 'agone0000000000000'], message: 'pause C3' }
    const unrecorded = JSON.stringify(
      await draw.fn($u, { component: 'ToolUse', surface: 'terminal', props: { ...props, tool_use_id: 'toolu_unrecorded', input: reloaded, output: '' } }, async () => null),
    )
    expect(unrecorded).toContain('"Palladion C3 authoring owner"')
    expect(unrecorded).toContain('" (general-purpose)"')
    expect(unrecorded).not.toContain('ada0a29f5443c52d9')
    expect(unrecorded).toContain('"agone0000000000000"')
  })

  test('the @ addresses go to sminos with --json, and each takes its own entry of the report however it was spelled', async () => {
    const report = {
      recipients: [
        { to: '@b36e17bf', project: { id: 'p1', name: 'Palladion' }, alias: 'palladion-architecture-design', session: 'b36e17bf-0000-4000-8000-000000000000', status: 'sent', failed: false },
        { to: '@579e3dc2-2ebb-5c18-9615-ee9b3a81b717/e810b5c8', project: { id: 'p1', name: 'Palladion' }, alias: 'palladion-e4', session: 'e810b5c8-0000-4000-8000-000000000000', status: 'held: stopped, not woken', failed: false },
        { to: '@nobody', status: null, failed: true, reason: 'no member @nobody in project Palladion' },
      ],
      recorded: [{ ref: 'b2291158:12', in: 'Palladion' }],
      copies: [],
      notes: [],
      nothing_sent: false,
    }
    const { $, runs } = mockEngine({ proc: [{ exitCode: 5, stdout: JSON.stringify(report) + '\n' }] })
    const targets = report.recipients.map((r) => r.to)
    const out = okOf(await runMessageAgent($, { to: targets, message: 'hi', tool_use_id: 'toolu_json' }))
    expect(runs[0]!.argv).toContain('--json')
    expect(out).toBe(
      'recorded b2291158:12 in Palladion\n@b36e17bf → palladion-architecture-design: sent\n' +
        '@579e3dc2-2ebb-5c18-9615-ee9b3a81b717/e810b5c8 → palladion-e4: held: stopped, not woken\n' +
        '@nobody: not sent: no member @nobody in project Palladion',
    )
    // Read back from that text alone (a row with no record), each line still finds its address by the tag it opens with.
    const read = messageView({ input: { to: targets, message: 'hi' }, output: out, isRunning: false, isErrored: false })
    expect(read.recipients.map((r) => r.status)).toEqual(['sent', 'held: stopped, not woken', undefined])
    // Nothing sent: refused, in the report's words.
    const none = mockEngine({ proc: [{ exitCode: 4, stdout: JSON.stringify({ ...report, recipients: [report.recipients[2]], recorded: [], nothing_sent: true }) + '\n' }] })
    expect(denyOf(await runMessageAgent(none.$, { to: '@nobody', message: 'hi' }))).toBe('@nobody: not sent: no member @nobody in project Palladion\nnothing was sent')
  })

  test('deduplicates pinned and bare IDs even after the agent leaves the list', async () => {
    const { $, calls, runs } = mockEngine()
    const id = 'a1234567890abcdef'
    const pinned = `${id} [246073]`
    okOf(await runMessageAgent($, { to: [pinned, id], message: 'hi' }))
    expect(calls).toEqual([{ tool: 'SendMessage', input: { to: pinned, message: 'hi' } }])
    expect(runs.length).toBe(0)
  })

  for (const pin of ['', ' [123456]']) {
    test(`deduplicates ended agent${pin} and its own-session address without a second delivery via sminos`, async () => {
      const { $, calls, runs } = mockEngine({ agents: [] })
      const id = 'a1234567890abcdef'
      const local = id + pin
      okOf(await runMessageAgent($, { to: [local, `@p1/${SESSION}.${id}`], message: 'hi' }))
      expect(calls).toEqual([{ tool: 'SendMessage', input: { to: local, message: 'hi' } }])
      expect(runs).toHaveLength(0)
    })
  }

  for (const address of ['parent1', `@p1/${SESSION}.parent1`]) {
    test(`deduplicates pinned lead and ${address} while preserving the pin on SendMessage`, async () => {
      const { $, calls, runs } = mockEngine({ agents: [makeAgent('parent1', { name: 'lead' })] })
      okOf(await runMessageAgent($, { to: ['lead [246073]', address], message: 'hi' }))
      expect(calls).toEqual([{ tool: 'SendMessage', input: { to: 'lead [246073]', message: 'hi' } }])
      expect(runs.length).toBe(0)
    })
  }

  for (const address of [`@p1/"${SESSION}.parent1"`, `@"p1/${SESSION}.parent1"`]) {
    test(`deduplicates local lead and ${address} without a second delivery via sminos`, async () => {
      const { $, calls, runs } = mockEngine({ agents: [makeAgent('parent1', { name: 'lead' })] })
      okOf(await runMessageAgent($, { to: ['lead', address], message: 'hi' }))
      expect(calls.length).toBe(1)
      expect(calls[0]!.tool).toBe('SendMessage')
      expect(runs.length).toBe(0)
    })
  }

  test('appends sminos @name hint when native SendMessage refuses unknown bare name matching a sminos member or scope', async () => {
    const eng = mockEngine({
      agentCall: [{ deny: "No agent named 'ops-peer' is reachable" }],
      proc: [{ exitCode: 0, stdout: '@ops-peer ...\n' }],
    })
    const r = await runMessageAgent(eng.$, { to: 'ops-peer', message: 'ping' })
    expect(denyOf(r)).toContain('to: "@ops-peer"')

    const engScope = mockEngine({
      agentCall: [{ deny: "No agent named 'all' is reachable" }, { deny: "No agent named 'log' is reachable" }],
    })
    expect(denyOf(await runMessageAgent(engScope.$, { to: 'all', message: 'hi' }))).toContain('to: "@all"')
    expect(denyOf(await runMessageAgent(engScope.$, { to: 'log', message: 'hi' }))).not.toContain('@log')
    expect(engScope.runs.length).toBe(0)
  })

  test('validates every @recipient before any local delivery in a mixed batch', async () => {
    const { $, calls, runs } = mockEngine()
    for (const target of [
      '@', '@proj/', '@"unterminated', '@/foo', '@""', '@a"b', '@"a"b"', '@proj/""', '@proj/"open',
      '@proj/a/b', '@./a', '@../a', '@bad#/peer', '@proj/pe"er', '@a @b', '@org', '@here', '@all', '@log',
      '@proj/all', '@ops/log', '@東京/log', `@${'p'.repeat(65)}/log`, '@"all"', '@proj/"all"', '@"proj/all"', '@project:foo', '@a@b', '@"my\\"session"',
    ]) {
      denyOf(await runMessageAgent($, { to: ['lead', target], message: 'hi' }))
    }
    expect(calls.length).toBe(0)
    expect(runs.length).toBe(0)
  })

  test('passes single quoted names, qualified reserved aliases with #short, quoted #short pins, long project names, and encodes qualified quoted names', async () => {
    const { $, runs } = mockEngine()
    const longProj = 'p'.repeat(65)
    okOf(await runMessageAgent($, {
      to: [
        '@"my session"',
        '@proj/"two words"',
        '@proj/"two words"#12345678',
        '@"My Team/log"#11111111',
        '@"My Team/all"#11111111',
        `@${longProj}/alice`,
        '@peer#a123',
        '@proj/log#12345678',
        '@"log"',
        '@proj/here',
        '@proj/org',
      ],
      message: 'hi',
    }))
    expect(runs[0]!.argv).toContain('@"my session"')
    expect(runs[0]!.argv).toContain('@"proj/two words"')
    expect(runs[0]!.argv).toContain('@"proj/two words"#12345678')
    expect(runs[0]!.argv).toContain('@"My Team/log"#11111111')
    expect(runs[0]!.argv).toContain('@"My Team/all"#11111111')
    expect(runs[0]!.argv).toContain(`@${longProj}/alice`)
    expect(runs[0]!.argv).toContain('@peer#a123')
    expect(runs[0]!.argv).toContain('@proj/log#12345678')
    expect(runs[0]!.argv).toContain('@"log"')
    expect(runs[0]!.argv).toContain('@proj/here')
    expect(runs[0]!.argv).toContain('@proj/org')
  })

  test('preserves prior local delivery when another local send throws', async () => {
    const { $ } = mockEngine({
      agentCall: ({ input }) => {
        if (input.to === 'helper') throw new Error('engine timeout')
        return { text: 'lead acknowledged' }
      },
    })
    const result = okOf(await runMessageAgent($, { to: ['lead', 'helper'], message: 'hi' }))
    expect(result).toContain('lead acknowledged')
    expect(result).toContain('helper: engine timeout')
  })

  test('preserves local delivery when the sminos batch throws', async () => {
    const { $ } = mockEngine({ proc: [new Error('process timeout')] })
    const result = okOf(await runMessageAgent($, { to: ['lead', '@peer'], message: 'hi' }))
    expect(result).toContain('Sent to lead')
    expect(result).toContain('sminos: process timeout')
  })

  test('a thrown send alone is uncertain, not a zero-write denial', async () => {
    const { $ } = mockEngine({ agentCall: () => { throw 'interrupted' }, proc: [new Error('timed out')] })
    expect(okOf(await runMessageAgent($, { to: 'lead', message: 'hi' }))).toContain('lead: interrupted')
    expect(okOf(await runMessageAgent($, { to: '@peer', message: 'hi' }))).toContain('sminos: timed out')
  })

  test('a thrown @all warns of possible delivery before retrying instead of denying', async () => {
    const { $, runs } = mockEngine({ proc: [new Error('timed out')] })
    const response = await runMessageAgent($, { to: '@all', message: 'heads up' })
    expect(runs.length).toBe(1)
    expect('deny' in response).toBe(false)
    const result = okOf(response)
    expect(result).toMatch(/may already have been delivered/)
    expect(result).toMatch(/may arrive twice/)
  })

  test('refuses @log and @<channel>/log, alone or among recipients: no session reads a log', async () => {
    const { $, runs, calls } = mockEngine()
    for (const to of ['@log', '@LOG', '@ops/log', '@.release/log', ['@log'], ['lead', '@ops/log']]) {
      expect(denyOf(await runMessageAgent($, { to, message: 'note' }))).toContain('reaches no one')
    }
    expect(runs.length).toBe(0)
    expect(calls.length).toBe(0)
    // Nor is a call sent from one refusal to the other.
    expect(denyOf(await runMessageAgent($, { to: 'ops/log', message: 'note' }))).toContain('reaches no one')
    for (const to of ['@log', '@ops/log', ['@log'], '["@lead", "@ops/log"]']) {
      expect(sendMessageRefusal(to)).toContain('reaches no one')
    }
    expect(sendMessageRefusal('@ops/all')).toContain('Call MessageAgent')
  })

  test('routes @all, @<channel-or-project>/all, @here and @org through `to` and handles partial vs zero-write exits', async () => {
    const cases: Array<[string, string[]]> = [
      ['@all', ['say', '--require-session', '--broadcast', '--', '-']],
      ['@here', ['say', '--require-session', '--broadcast', '--here', '--', '-']],
      ['@org', ['say', '--require-session', '--broadcast', '--org', '--', '-']],
      ['@ops/all', ['say', '--require-session', '--broadcast', '--broadcast-in=ops', '--', '-']],
      ['@_ops/all', ['say', '--require-session', '--broadcast', '--broadcast-in=_ops', '--', '-']],
      ['@.release/all', ['say', '--require-session', '--broadcast', '--broadcast-in=.release', '--', '-']],
      ['@-ops/all', ['say', '--require-session', '--broadcast', '--broadcast-in=-ops', '--', '-']],
    ]
    for (const [to, expectedArgs] of cases) {
      const eng = mockEngine({ proc: [{ exitCode: 0, stdout: 'ok\n' }] })
      okOf(await runMessageAgent(eng.$, { to, message: '@literal body' }))
      expect(eng.runs[0]!.argv.slice(1)).toEqual(expectedArgs)
      expect(eng.runs[0]!.stdin).toBe('@literal body')
    }

    // Subagent caller forwards --from-agent on broadcasts
    const engSub = mockEngine({ proc: [{ exitCode: 0, stdout: 'ok\n' }] })
    okOf(await runMessageAgent(engSub.$, { to: '@ops/all', message: 'note', agentId: 'sub1' }))
    expect(engSub.runs[0]!.argv.slice(1)).toEqual(['say', '--require-session', '--broadcast', '--from-agent', 'sub1', '--broadcast-in=ops', '--', '-'])

    // Singleton arrays with special destinations are refused (never silently broadcast)
    const engArr = mockEngine()
    for (const special of ['@all', '@here', '@org', '@ops/all', '@.release/all']) {
      expect(denyOf(await runMessageAgent(engArr.$, { to: [special], message: 'x' }))).toContain('single')
    }
    expect(engArr.runs.length).toBe(0)

    // Whitespace / dot-segment qualifiers / missing to refused before spawning CLI
    const engBad = mockEngine()
    expect(denyOf(await runMessageAgent(engBad.$, { to: '@a @b', message: 'x' }))).toContain('array')
    expect(denyOf(await runMessageAgent(engBad.$, { message: 'x' }))).toContain('`to`')
    expect(denyOf(await runMessageAgent(engBad.$, { to: '@"all"', message: 'x' }))).toContain('broadcast')
    expect(denyOf(await runMessageAgent(engBad.$, { to: '@./all', message: 'x' }))).toContain('invalid')
    expect(denyOf(await runMessageAgent(engBad.$, { to: '@../log', message: 'x' }))).toContain('invalid')
    expect(denyOf(await runMessageAgent(engBad.$, { to: '@東京/log', message: 'x' }))).toContain('/log')
    expect(denyOf(await runMessageAgent(engBad.$, { to: `@${'p'.repeat(65)}/log`, message: 'x' }))).toContain('/log')
    expect(engBad.runs.length).toBe(0)

    // Partial failure (exit 5, no "nothing was sent") returns non-denying result; "nothing was sent" returns deny
    const engPart = mockEngine({
      proc: [
        { exitCode: 5, stdout: 'sent to @a\nfailed: @b not found\n' },
        { exitCode: 4, stdout: 'nothing was sent\n', stderr: 'sminos: unknown @ghost\n' },
      ],
    })
    const partial = await runMessageAgent(engPart.$, { to: ['@a', '@b'], message: 'hi' })
    expect(okOf(partial)).toContain('sent to @a')

    const denied = await runMessageAgent(engPart.$, { to: '@ghost', message: 'hi' })
    expect(denyOf(denied)).toContain('nothing was sent')
  })
})

describe('a send has a moment to answer by', () => {
  test('sminos is given it before the limit on its process, and its own answer is what the call says', async () => {
    const report = { recipients: [{ to: '@a', status: null, failed: true, reason: 'nothing was recorded for it: send it again' }], recorded: [], copies: [], notes: [], nothing_sent: true }
    const { $, runs } = mockEngine({ proc: [{ exitCode: 4, stdout: JSON.stringify(report) }] })
    const before = Date.now() / 1000
    const res = await runMessageAgent($, { to: '@a', message: 'x' })
    const left = Number(runs[0]!.env?.SMINOS_SAY_BY) - before
    expect(left > 90 && left < 115).toBe(true)
    expect((res as { deny: string }).deny).toContain('send it again')
  })
})

describe('a recipient list or address in the wrong spelling', () => {
  const report = (tos: string[]) =>
    JSON.stringify({ recipients: tos.map((to) => ({ to, alias: to.slice(1), status: 'sent', failed: false })), recorded: [], copies: [], notes: [], nothing_sent: false }) + '\n'
  const A = '@579e3dc2-2ebb-5c18-9615-ee9b3a81b717/b36e17bf'
  const B = '@09e88d10-a2d5-4fd0-bcf1-32dedd9579c0/a45b97a3'

  test('MessageAgent takes a JSON array string as the array it spells', async () => {
    const { $, runs, calls } = mockEngine({ proc: [{ exitCode: 0, stdout: report([A, B]) }] })
    const out = okOf(await runMessageAgent($, { to: JSON.stringify([A, B]), message: 'e4 START' }))
    expect(calls).toEqual([])
    const argv = runs[0]!.argv
    expect(argv.filter((a, i) => argv[i - 1] === '--to')).toEqual([A, B])
    expect(out).toContain(`${A} → `)
  })

  test('a local recipient that is an address without its @ is refused with the form to use, and nothing is sent', async () => {
    const { $, runs, calls } = mockEngine({ agents: [makeAgent('a1', { name: 'lead' })] })
    const msg = denyOf(await runMessageAgent($, { to: ['lead', A.slice(1)], message: 'hi' }))
    expect(msg).toBe(`MessageAgent: "${A.slice(1)}" is no local agent; a session or channel address starts with @ (to: "${A}").`)
    expect(calls).toEqual([])
    expect(runs).toEqual([])
    // A local agent whose name has a slash is still that agent.
    const named = mockEngine({ agents: [makeAgent('a2', { name: 'ops/lead' })] })
    okOf(await runMessageAgent(named.$, { to: 'ops/lead', message: 'hi' }))
    expect(named.calls.length).toBe(1)
  })

  test("the engine's bare-name refusal is said in MessageAgent's terms", async () => {
    const { $ } = mockEngine({ agentCall: [{ isError: true, text: 'to must be a bare teammate name — there is only one team per session' }] })
    expect(denyOf(await runMessageAgent($, { to: 'x y', message: 'hi' }))).toBe(
      'x y: "x y" is not a local agent name. Give a session or channel with @ (to: "@<alias>" or "@<project>/<short>"), and several recipients as an array, not a string.',
    )
  })

  test('a SendMessage to an @ address or several is refused with the MessageAgent call to make; a bare name goes to the engine', async () => {
    type Hook = (...args: unknown[]) => unknown
    let hook: Hook | undefined
    const on = ((event: string, a: unknown, b?: unknown) => {
      if (event === 'tool.call' && (a as { tool?: unknown })?.tool === SEND_MESSAGE_AGENT_TOOL) hook = b as Hook
      return { catch: () => undefined }
    }) as unknown as On
    registerTools(on)
    expect(hook).toBeDefined()
    const passed: unknown[] = []
    const next = Object.assign(async (e: unknown) => (passed.push(e), { result: { success: true, message: 'engine' } }), { origin: { plugin: 'engine' } })
    const { $, runs, calls } = mockEngine()
    const call = async (to: unknown) => (await hook!($, { tool: SEND_MESSAGE_AGENT_TOOL, to, message: 'hi' }, next)) as { deny?: string }

    expect((await call('@853a698e-9bd7-53d1-aac7-485721e01382/db51de23')).deny).toBe(
      'SendMessage reaches local agents only. Call MessageAgent with { to: "@853a698e-9bd7-53d1-aac7-485721e01382/db51de23", message: <the same message> } instead.',
    )
    expect((await call(JSON.stringify([A, B]))).deny).toBe(
      `SendMessage reaches local agents only. Call MessageAgent with { to: ["${A}","${B}"], message: <the same message> } instead.`,
    )
    expect((await call([A, 'lead'])).deny).toContain(`{ to: ["${A}","lead"], message`)
    expect(passed).toEqual([])

    await call('lead')
    expect(passed.length).toBe(1)
    expect(runs).toEqual([])
    expect(calls).toEqual([])
  })
})

describe('AgentRegistry, ListEnv, SearchThreads, StopThread', () => {
  test('AgentRegistry pipes filtered JSON args to sminos registry - and denies on error', async () => {
    const eng = mockEngine({
      proc: [
        { exitCode: 0, stdout: '@alpha/lead  busy  on mac\n' },
        { exitCode: 2, stderr: 'sminos registry: unknown key\n' },
      ],
    })
    const ok = await runAgentRegistry(eng.$, {
      tool: AGENT_REGISTRY_TOOL,
      tool_use_id: 'tu_1',
      scope: 'channels',
      include: 'all',
    })
    expect(okOf(ok)).toContain('@alpha/lead')
    expect(eng.runs[0]!.argv).toEqual(['/plugin/skills/sminos/scripts/sminos', 'registry', '-'])
    expect(JSON.parse(eng.runs[0]!.stdin ?? '')).toEqual({ scope: 'channels', include: 'all' })

    const bad = await runAgentRegistry(eng.$, { bogus: true })
    expect(denyOf(bad)).toContain('unknown key')
  })

  test('ListEnv passes --include-retired when requested', async () => {
    const eng = mockEngine({ proc: [{ exitCode: 0, stdout: 'Environment: machine: mac\n' }] })
    const r = await runListEnv(eng.$, { include_retired: true })
    expect('result' in r).toBe(true)
    expect(eng.runs[0]!.argv).toContain('--include-retired')
  })

  test('SearchThreads invokes find in read-only mode before the query separator', async () => {
    const { $, runs } = mockEngine({ proc: [{ exitCode: 0, stdout: '{"matches":[]}' }] })
    okOf(await runSearchThreads($, { query: 'auth' }))
    expect(runs[0]!.argv.slice(1)).toEqual(['find', '--json', '--read-only', '--', 'auth'])
  })

  test('SearchThreads refuses malformed scope, host, or all filters before invoking find', async () => {
    const { $, runs } = mockEngine({ proc: () => ({ exitCode: 0, stdout: '{"matches":[]}' }) })
    for (const filter of [
      ...['', ' ', [], [''], ['a', ' '], ['org', 'p1'], null, 12].map(value => ({ scope: value })),
      ...['', ' ', [], [''], ',', 'a,', ',b', 'a, ,b', ['local', 'a,'], null, 12].map(value => ({ host: value })),
      ...['true', 1, null].map(value => ({ all: value })),
    ]) {
      denyOf(await runSearchThreads($, { query: 'auth', ...filter }))
    }
    expect(runs.length).toBe(0)
  })

  test('SearchThreads maps scope, host (including local), and all to find flags', async () => {
    const { $, runs } = mockEngine({ proc: () => ({ exitCode: 0, stdout: '{"matches":[]}' }) })
    okOf(await runSearchThreads($, { query: 'auth', scope: 'org', host: 'local', all: true }))
    expect(runs[0]!.argv.slice(4)).toEqual(['--org', '--here', '--all', '--', 'auth'])

    okOf(await runSearchThreads($, { query: 'auth', scope: ['alpha', 'beta'], host: ['local', 'mini, devbox'] }))
    expect(runs[1]!.argv.slice(4)).toEqual(['--scope=alpha', '--scope=beta', '--here', '--machine', 'mini,devbox', '--', 'auth'])
  })

  test('SearchThreads distinguishes exit-4 empty JSON matches from exit-4 invalid scope errors', async () => {
    const eng = mockEngine({
      proc: [
        { exitCode: 4, stdout: JSON.stringify({ question: 'auth', matches: [], note: 'none', dropped: 0 }) },
        { exitCode: 4, stdout: '', stderr: "sminos: no project or channel 'bogus' is known on this machine\n" },
      ],
    })
    const empty = await runSearchThreads(eng.$, { query: 'auth' })
    expect(okOf(empty)).toContain('No matching sessions found')

    const badScope = await runSearchThreads(eng.$, { query: 'auth', scope: 'bogus' })
    expect(denyOf(badScope)).toContain("no project or channel 'bogus'")
  })

  test('a lost StopThread answer without an id reads as unknown to MAWS and points to recovery', async () => {
    const { $ } = mockEngine({ proc: [{ exitCode: 1 }] })
    const text = denyOf(await runStopThread($, { target: '@w1' }))
    expect(text).toContain('outcome unknown for')
    expect(text).toContain('sminos peer-result')
  })

  test('StopThread rejects flags for the wrong mode even when set to false', async () => {
    const { $, runs } = mockEngine()
    expect(denyOf(await runStopThread($, { target: '@a', mode: 'halt', purge: false }))).toContain('purge')
    expect(denyOf(await runStopThread($, { target: '@a', mode: 'retire', force: false }))).toContain('force')
    expect(runs.length).toBe(0)
  })

  test('StopThread rejects bare and qualified broadcast/log destinations while allowing pinned individual addresses', async () => {
    const { $, runs } = mockEngine({ proc: () => ({ exitCode: 0, stdout: 'halted\n' }) })
    for (const bad of ['@all', '@org', '@here', '@log', '@ops/all', '@ops/ALL', '@ops/log', '@ops/LOG', '@_ops/all', '@.release/log', '@ops/log,', '@ops/ALL:', '@org;']) {
      denyOf(await runStopThread($, { target: bad }))
    }
    expect(runs.length).toBe(0)
    okOf(await runStopThread($, { target: '@ops/all#12345678' }))
    okOf(await runStopThread($, { target: '@"ops/log"' }))
    expect(runs.length).toBe(2)
  })

  test('StopThread defaults mode to halt, forwards --from-agent, and enforces safety validations', async () => {
    const eng = mockEngine({ proc: [{ exitCode: 0, stdout: 'halted alpha/w1\n' }] })
    const ok = await runStopThread(eng.$, { target: '@w1', force: true, agentId: 'sub1' })
    expect('result' in ok).toBe(true)
    expect(eng.runs[0]!.argv).toEqual([
      '/plugin/skills/sminos/scripts/sminos',
      'stop-thread',
      '--mode',
      'halt',
      '--force',
      '--from-agent',
      'sub1',
      '--',
      '@w1',
    ])

    expect(denyOf(await runStopThread(eng.$, { target: 'self', agentId: 'sub1' }))).toContain('subagent')
    expect(denyOf(await runStopThread(eng.$, { target: '@w1', mode: 'halt', purge: true }))).toContain('purge')
    expect(denyOf(await runStopThread(eng.$, { target: '@w1', mode: 'retire', force: true }))).toContain('force')
    expect(denyOf(await runStopThread(eng.$, { target: `@proj/${SESSION}.sub1` }))).toContain('TaskStop')
    expect(denyOf(await runStopThread(eng.$, { target: '@all' }))).toContain('scope')
  })
})
