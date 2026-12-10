import { describe, expect, test } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'
import { register, resolveNeonModelId } from '../../hooks/mods/register'
import type { TrackedWorktree } from '../../types/antigravity'

type MockPiece =
  | { stream: 'stdout' | 'stderr'; text: string }
  | { exit: { code: number | null; signal: null } }

type Handler = (
  $: EngineInterface,
  e: Record<string, unknown>,
  next: (e: Record<string, unknown>) => Promise<unknown>,
) => Promise<unknown> | unknown

type Registration = { event: string; matcher: Record<string, unknown>; handler: Handler }

type HarnessOpts = {
  cwd?: string
  isInteractive?: boolean
  isGitRepo?: boolean
  worktreeAddFails?: boolean
  branchExistsAfterFailedAdd?: boolean
  worktreeCommits?: number
  worktreeDirty?: string
  branchRefSha?: string
  statExists?: boolean
  sessionNewError?: string
  stopReason?: string
  deferOpen?: boolean
  deferPrompt?: boolean
  promptSubmitResult?: Record<string, unknown>
  initialTrackedWorktrees?: TrackedWorktree[]
  engineMode?: string
  nativeAgents?: Array<{ id: string; name?: string }>
  pluginDataDir?: string
  sessionId?: string
}

async function settle(): Promise<void> {
  for (let i = 0; i < 25; i += 1) await Promise.resolve()
}

function makeHarness(opts: HarnessOpts = {}) {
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

  const opened: Array<{ argv: readonly string[]; cwd?: string; env?: Record<string, string> }> = []
  const gitCalls: Array<{ argv: readonly string[]; cwd?: string }> = []
  const sent: Record<string, unknown>[] = []
  const submitted: string[] = []
  const toasts: string[] = []
  const queue: MockPiece[] = []
  const waiters: Array<(piece: MockPiece) => void> = []
  const stateStore = new Map<string, unknown>()
  if (opts.initialTrackedWorktrees) {
    stateStore.set('antigravity:worktrees', opts.initialTrackedWorktrees)
  }
  if (opts.engineMode) {
    stateStore.set('engine:mode', opts.engineMode)
  }

  let closedCount = 0
  let promptCalls = 0
  let activePromptCount = 0
  let maxConcurrentPrompts = 0
  let pendingPromptResolvers: Array<() => void> = []
  let openResolver: ((val: { token: never; pid: number }) => void) | undefined
  let tickFn: (() => void) | undefined
  let invalidations = 0
  let worktreeBranchCreated = false

  const isGitRepo = opts.isGitRepo ?? true
  const sessionCwd = opts.cwd ?? '/repo'
  const baseHead = 'abc1234'
  const worktreeCommits = opts.worktreeCommits ?? 0
  const worktreeDirty = opts.worktreeDirty ?? ''

  function push(piece: MockPiece) {
    const w = waiters.shift()
    if (w) w(piece)
    else queue.push(piece)
  }

  function sendJson(obj: Record<string, unknown>) {
    push({ stream: 'stdout', text: `${JSON.stringify(obj)}\n` })
  }

  const $ = {
    plugin: { name: 'antigravity' },
    agent: {
      register: async (spec: { name: string }) => ({
        agent: `antigravity:${spec.name}`,
        dispose: async () => undefined,
      }),
      list: async () => opts.nativeAgents ?? [],
    },
    clock: {
      every: (_ms: number, fn: () => void) => {
        tickFn = fn
        return { cancel: () => undefined }
      },
      after: (_ms: number, _fn: () => void) => ({ cancel: () => undefined }),
    },
    state: {
      get: async (ref: { plugin: string; key: string }) => {
        const k = `${ref.plugin}:${ref.key}`
        if (!stateStore.has(k)) return { isSet: false, version: 0 }
        return { isSet: true, value: stateStore.get(k), version: 1 }
      },
      set: async (ref: { plugin: string; key: string }, value: unknown) => {
        stateStore.set(`${ref.plugin}:${ref.key}`, value)
        return { isSet: true, version: 2 }
      },
    },
    session: {
      cwd: async () => sessionCwd,
      id: async () => opts.sessionId ?? 'sess-abc',
    },
    fs: {
      write: async () => undefined,
      stat: async () => {
        if (opts.statExists === false) throw new Error('ENOENT')
        return { size: 0 }
      },
    },
    ui: {
      status: () => undefined,
      toast: (msg: string | undefined) => {
        if (msg) toasts.push(msg)
      },
      log: () => undefined,
      invalidate: () => {
        invalidations += 1
      },
      ask: async () => '',
      resolve: () => ({
        Box: (props: Record<string, unknown>) => ({ type: 'Box', ...props }),
        Text: (props: Record<string, unknown>) => ({ type: 'Text', ...props }),
      }),
    },
    prompt: {
      submit: async (args: { text: string }) => {
        submitted.push(args.text)
        return opts.promptSubmitResult ?? { text: args.text }
      },
    },
    process: {
      hookEnv: async () => ({
        CLAUDE_PLUGIN_DATA: opts.pluginDataDir ?? '/private/plugin-data/antigravity',
      }),
      run: async (argv: readonly string[], init?: { cwd?: string }) => {
        gitCalls.push({ argv, cwd: init?.cwd })
        if (argv[0] !== 'git') {
          return { exitCode: 1, stdout: '', stderr: 'unexpected command' }
        }
        if (argv[1] === 'rev-parse' && argv[2] === '--show-toplevel') {
          return isGitRepo
            ? { exitCode: 0, stdout: '/repo\n', stderr: '' }
            : { exitCode: 128, stdout: '', stderr: 'fatal: not a git repository\n' }
        }
        if (argv[1] === 'rev-parse' && argv[2] === 'HEAD') {
          return { exitCode: 0, stdout: `${baseHead}\n`, stderr: '' }
        }
        if (argv[1] === 'rev-parse' && argv[2] === '--verify') {
          if (opts.initialTrackedWorktrees && opts.initialTrackedWorktrees.length > 0) {
            return { exitCode: 0, stdout: `${opts.branchRefSha ?? baseHead}\n`, stderr: '' }
          }
          if (worktreeBranchCreated) {
            return { exitCode: 0, stdout: `${opts.branchRefSha ?? baseHead}\n`, stderr: '' }
          }
          return { exitCode: 128, stdout: '', stderr: 'fatal: Needed a single revision\n' }
        }
        if (argv[1] === 'worktree' && argv[2] === 'add') {
          if (opts.worktreeAddFails) {
            if (opts.branchExistsAfterFailedAdd) worktreeBranchCreated = true
            return { exitCode: 128, stdout: '', stderr: 'smudge filter failed\n' }
          }
          worktreeBranchCreated = true
          return { exitCode: 0, stdout: '', stderr: '' }
        }
        if (argv[1] === 'worktree' && argv[2] === 'remove') {
          return { exitCode: 0, stdout: '', stderr: '' }
        }
        if (argv[1] === 'branch' && (argv[2] === '-d' || argv[2] === '-D')) {
          worktreeBranchCreated = false
          return { exitCode: 0, stdout: '', stderr: '' }
        }
        if (argv[1] === 'update-ref' && argv[2] === '-d') {
          worktreeBranchCreated = false
          return { exitCode: 0, stdout: '', stderr: '' }
        }
        if (argv[1] === 'rev-list' && argv[2] === '--count') {
          return { exitCode: 0, stdout: `${worktreeCommits}\n`, stderr: '' }
        }
        if (argv[1] === 'status' && argv[2] === '--porcelain') {
          return { exitCode: 0, stdout: worktreeDirty, stderr: '' }
        }
        return { exitCode: 1, stdout: '', stderr: `unmocked git ${argv.join(' ')}` }
      },
      open: async (req: { argv: readonly string[]; cwd?: string; env?: Record<string, string> }) => {
        opened.push(req)
        if (opts.deferOpen) {
          return new Promise<{ token: never; pid: number }>(resolve => {
            openResolver = resolve
          })
        }
        return { token: `child-${opened.length}` as never, pid: 1234 + opened.length }
      },
      read: async () => {
        const item = queue.shift()
        if (item) return item
        return new Promise<MockPiece>(resolve => {
          waiters.push(resolve)
        })
      },
      send: async (args: { text: string }) => {
        const msg = JSON.parse(args.text.trim()) as {
          id?: number
          method?: string
          params?: Record<string, unknown>
        }
        sent.push(msg)
        if (msg.method === 'initialize') {
          sendJson({ jsonrpc: '2.0', id: msg.id, result: { protocolVersion: 1 } })
        } else if (msg.method === 'session/new') {
          if (opts.sessionNewError) {
            sendJson({
              jsonrpc: '2.0',
              id: msg.id,
              error: { code: -32000, message: opts.sessionNewError },
            })
          } else {
            sendJson({
              jsonrpc: '2.0',
              id: msg.id,
              result: { sessionId: 'acp-sid-1', models: { currentModelId: 'gemini-4-neon-high' } },
            })
          }
        } else if (msg.method === 'session/set_model') {
          sendJson({ jsonrpc: '2.0', id: msg.id, result: {} })
        } else if (msg.method === 'session/prompt') {
          promptCalls += 1
          const callNum = promptCalls
          activePromptCount += 1
          if (activePromptCount > maxConcurrentPrompts) {
            maxConcurrentPrompts = activePromptCount
          }
          const finish = () => {
            activePromptCount -= 1
            sendJson({
              jsonrpc: '2.0',
              method: 'session/update',
              params: {
                sessionId: 'acp-sid-1',
                update: {
                  sessionUpdate: 'tool_call',
                  toolCallId: `tc-${callNum}`,
                  title: 'read_file',
                },
              },
            })
            sendJson({
              jsonrpc: '2.0',
              method: 'session/update',
              params: {
                sessionId: 'acp-sid-1',
                update: {
                  sessionUpdate: 'agent_message_chunk',
                  content: { type: 'text', text: `PONG-${callNum}` },
                },
              },
            })
            sendJson({
              jsonrpc: '2.0',
              id: msg.id,
              result: { stopReason: opts.stopReason ?? 'end_turn', usage: { totalTokens: 42 } },
            })
          }
          if (opts.deferPrompt) {
            pendingPromptResolvers.push(finish)
          } else {
            finish()
          }
        }
      },
      close: async () => {
        closedCount += 1
        push({ exit: { code: 0, signal: null } })
      },
    },
  } as unknown as EngineInterface

  function hook(event: string, matchKey?: string): Registration {
    const found = registrations.find(
      r =>
        r.event === event &&
        (matchKey === undefined || r.matcher.tool === matchKey || r.matcher.component === matchKey),
    )
    if (!found) throw new Error(`Missing hook for ${event} ${matchKey ?? ''}`)
    return found
  }

  async function startSession() {
    await hook('session.start').handler(
      $,
      { cwd: sessionCwd, surface: 'terminal', isInteractive: opts.isInteractive ?? true },
      async e => ({ cwd: e.cwd }),
    )
  }

  async function flush() {
    for (let round = 0; round < 6; round += 1) {
      await settle()
      tickFn?.()
      await settle()
    }
  }

  return {
    $,
    hook,
    startSession,
    flush,
    opened,
    gitCalls,
    sent,
    submitted,
    toasts,
    stateStore,
    resolveDeferredOpen: () => openResolver?.({ token: 'child-late' as never, pid: 9999 }),
    releaseNextPrompt: () => pendingPromptResolvers.shift()?.(),
    pushExit: (code = 1) => push({ exit: { code, signal: null } }),
    get closedCount() {
      return closedCount
    },
    get maxConcurrentPrompts() {
      return maxConcurrentPrompts
    },
    get invalidations() {
      return invalidations
    },
  }
}

describe('antigravity:neon mod', () => {
  test('maps effort levels to Gemini 4 Neon model ids', () => {
    expect(resolveNeonModelId('low')).toBe('gemini-4-neon-low')
    expect(resolveNeonModelId('medium')).toBe('gemini-4-neon-medium')
    expect(resolveNeonModelId('high')).toBe('gemini-4-neon-high')
    expect(resolveNeonModelId('xhigh')).toBe('gemini-4-neon-xhigh')
    expect(resolveNeonModelId('max')).toBe('gemini-4-neon-xhigh')
    expect(resolveNeonModelId(undefined)).toBe('gemini-4-neon-high')
  })

  test('passes non-neon Agent calls straight through at tool.run', async () => {
    const h = makeHarness()
    await h.startSession()

    let coreCalled = false
    const res = await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'explore repo',
        prompt: 'find files',
        subagent_type: 'Explore',
      },
      async () => {
        coreCalled = true
        return { result: { status: 'completed' } }
      },
    )

    expect(coreCalled).toBe(true)
    expect(res).toEqual({ result: { status: 'completed' } })
  })

  test('spawns agy acp with 500K env, private log path, native task-notification, SendMessage, TaskStop', async () => {
    const h = makeHarness()
    await h.startSession()

    const spawned = (await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        tool_use_id: 'toolu_neon_1',
        description: 'ping neon',
        prompt: 'say pong',
        subagent_type: 'antigravity:neon',
        effort: 'low',
        name: 'neon-pinger',
      },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { status: string; agentId: string; resolvedModel: string; outputFile: string } }

    expect(spawned.result.status).toBe('async_launched')
    expect(spawned.result.resolvedModel).toBe('gemini-4-neon-low')
    expect(spawned.result.outputFile).toBe(
      `/private/plugin-data/antigravity/logs/sess-abc/${spawned.result.agentId}.log`,
    )

    await h.flush()

    expect(h.opened).toEqual([
      {
        argv: ['agy', 'acp', '--dangerously-skip-permissions'],
        cwd: '/repo',
        env: { AGY_CLI_AUTO_COMPACT_OVERRIDE: '500K' },
      },
    ])
    expect(h.submitted.length).toBe(1)
    expect(h.submitted[0]).toContain('<task-notification>')
    expect(h.submitted[0]).toContain(`<task-id>${spawned.result.agentId}</task-id>`)
    expect(h.submitted[0]).toContain('<tool-use-id>toolu_neon_1</tool-use-id>')
    expect(h.submitted[0]).toContain('<status>completed</status>')
    expect(h.submitted[0]).toContain('<summary>Agent "ping neon" completed</summary>')
    expect(h.submitted[0]).toContain('<result>PONG-1</result>')
    expect(h.submitted[0]).toContain('<subagent_tokens>42</subagent_tokens>')
    expect(h.submitted[0]).toContain('<tool_uses>1</tool_uses>')

    const followUp = (await h.hook('tool.run', 'SendMessage').handler(
      h.$,
      { tool: 'SendMessage', to: 'neon-pinger', message: 'say pong again' },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { status: string } }
    expect(followUp.result.status).toBe('sent')

    await h.flush()
    expect(h.submitted.length).toBe(2)
    expect(h.submitted[1]).toContain('<result>PONG-2</result>')

    const stopped = (await h.hook('tool.run', 'TaskStop').handler(
      h.$,
      { tool: 'TaskStop', task_id: spawned.result.agentId },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { task_id: string } }
    expect(stopped.result.task_id).toBe(spawned.result.agentId)
    expect(h.closedCount).toBe(1)
  })

  test('serializes two back-to-back SendMessage calls to an idle session', async () => {
    const h = makeHarness({ deferPrompt: true })
    await h.startSession()

    await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'serial test',
        prompt: 'first',
        subagent_type: 'antigravity:neon',
        name: 'serial-agent',
      },
      async () => ({}),
    )

    await h.flush()
    h.releaseNextPrompt()
    await h.flush()
    expect(h.submitted.length).toBe(1)

    const m1 = (await h.hook('tool.run', 'SendMessage').handler(
      h.$,
      { tool: 'SendMessage', to: 'serial-agent', message: 'second' },
      async () => ({}),
    )) as { result: { status: string } }
    const m2 = (await h.hook('tool.run', 'SendMessage').handler(
      h.$,
      { tool: 'SendMessage', to: 'serial-agent', message: 'third' },
      async () => ({}),
    )) as { result: { status: string } }

    expect(m1.result.status).toBe('sent')
    expect(m2.result.status).toBe('queued')

    await h.flush()
    expect(h.maxConcurrentPrompts).toBe(1)
    h.releaseNextPrompt()
    await h.flush()
    expect(h.submitted.length).toBe(2)
    expect(h.maxConcurrentPrompts).toBe(1)
    h.releaseNextPrompt()
    await h.flush()
    expect(h.submitted.length).toBe(3)
    expect(h.maxConcurrentPrompts).toBe(1)
  })

  test('isolation: worktree creates from baseHead, checks untracked files, removes unchanged on TaskStop', async () => {
    const h = makeHarness({ cwd: '/repo/packages/app' })
    await h.startSession()

    const spawned = (await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'isolated check',
        prompt: 'check files',
        subagent_type: 'antigravity:neon',
        isolation: 'worktree',
        name: 'wt-check',
      },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { agentId: string } }

    await h.flush()

    const addCall = h.gitCalls.find(c => c.argv[1] === 'worktree' && c.argv[2] === 'add')
    expect(addCall).toBeDefined()
    expect(addCall!.argv[6]).toBe('abc1234')
    const wtPath = addCall!.argv[5]!
    const wtBranch = addCall!.argv[4]!
    expect(wtPath.startsWith('/repo/.claude/worktrees/wt-check-')).toBe(true)
    expect(h.opened[0]!.cwd).toBe(`${wtPath}/packages/app`)
    expect(h.submitted[0]).toContain(
      `<worktree><worktreePath>${wtPath}</worktreePath><worktreeBranch>${wtBranch}</worktreeBranch></worktree>`,
    )

    const stopped = (await h.hook('tool.run', 'TaskStop').handler(
      h.$,
      { tool: 'TaskStop', task_id: spawned.result.agentId },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { message: string } }

    expect(stopped.result.message).toContain('removed unchanged worktree')
    const statusCall = h.gitCalls.find(c => c.argv[1] === 'status')
    expect(statusCall?.argv).toContain('--untracked-files=all')
    expect(statusCall?.argv).toContain('--ignored=matching')
    expect(h.gitCalls.some(c => c.argv[1] === 'worktree' && c.argv[2] === 'remove')).toBe(true)
    expect(h.gitCalls.some(c => c.argv[1] === 'update-ref' && c.argv[2] === '-d')).toBe(true)
  })

  test('isolation: worktree keeps modified worktree and rolls back branch on failed add', async () => {
    const hFail = makeHarness({ worktreeAddFails: true, branchExistsAfterFailedAdd: true })
    await hFail.startSession()
    const failed = (await hFail.hook('tool.run', 'Agent').handler(
      hFail.$,
      {
        tool: 'Agent',
        description: 'bad wt',
        prompt: 'x',
        subagent_type: 'antigravity:neon',
        isolation: 'worktree',
      },
      async () => ({}),
    )) as { deny?: string }
    expect(failed.deny).toContain('git worktree add failed')
    expect(hFail.gitCalls.some(c => c.argv[1] === 'update-ref' && c.argv[2] === '-d')).toBe(true)

    const hDirty = makeHarness({ worktreeCommits: 0, worktreeDirty: '?? new-file.ts\n' })
    await hDirty.startSession()
    const spawned = (await hDirty.hook('tool.run', 'Agent').handler(
      hDirty.$,
      {
        tool: 'Agent',
        description: 'dirty wt',
        prompt: 'create file',
        subagent_type: 'antigravity:neon',
        isolation: 'worktree',
      },
      async () => ({}),
    )) as { result: { agentId: string } }
    await hDirty.flush()
    const stopped = (await hDirty.hook('tool.run', 'TaskStop').handler(
      hDirty.$,
      { tool: 'TaskStop', task_id: spawned.result.agentId },
      async () => ({}),
    )) as { result: { message: string } }
    expect(stopped.result.message).toContain('kept modified worktree')
    expect(hDirty.gitCalls.some(c => c.argv[1] === 'worktree' && c.argv[2] === 'remove')).toBe(false)
  })

  test('sweeps orphaned unchanged worktrees from $.state on reload/session.start', async () => {
    const h = makeHarness({
      initialTrackedWorktrees: [
        {
          repoRoot: '/repo',
          path: '/repo/.claude/worktrees/orphan-1',
          branch: 'worktree-orphan-1',
          baseHead: 'abc1234',
        },
      ],
    })
    await h.startSession()
    await settle()

    expect(
      h.gitCalls.some(
        c =>
          c.argv[1] === 'worktree' &&
          c.argv[2] === 'remove' &&
          c.argv[3] === '/repo/.claude/worktrees/orphan-1',
      ),
    ).toBe(true)
    expect(h.stateStore.get('antigravity:worktrees')).toEqual([])
  })

  test('refuses headless, nested subagent, and duplicate live names; allows reusing stopped name', async () => {
    const hHeadless = makeHarness({ isInteractive: false })
    await hHeadless.startSession()
    const headlessRes = (await hHeadless.hook('tool.run', 'Agent').handler(
      hHeadless.$,
      { tool: 'Agent', description: 'x', prompt: 'y', subagent_type: 'antigravity:neon' },
      async () => ({}),
    )) as { deny?: string }
    expect(headlessRes.deny).toContain('interactive session')

    const h = makeHarness()
    await h.startSession()
    const nestedRes = (await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        agentId: 'sub-1',
        description: 'x',
        prompt: 'y',
        subagent_type: 'antigravity:neon',
      },
      async () => ({}),
    )) as { deny?: string }
    expect(nestedRes.deny).toContain('main conversation')

    const first = (await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'first',
        prompt: 'a',
        subagent_type: 'antigravity:neon',
        name: 'worker',
      },
      async () => ({}),
    )) as { result: { agentId: string } }

    const dup = (await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'second',
        prompt: 'b',
        subagent_type: 'antigravity:neon',
        name: 'worker',
      },
      async () => ({}),
    )) as { deny?: string }
    expect(dup.deny).toContain('already exists')

    await h.flush()
    await h.hook('tool.run', 'TaskStop').handler(
      h.$,
      { tool: 'TaskStop', task_id: first.result.agentId },
      async () => ({}),
    )

    const replacement = (await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'replacement',
        prompt: 'c',
        subagent_type: 'antigravity:neon',
        name: 'worker',
      },
      async () => ({}),
    )) as { result?: { agentId: string }; deny?: string }
    expect(replacement.deny).toBeUndefined()
    expect(replacement.result?.agentId).not.toBe(first.result.agentId)
  })

  test('closes ACP child on session/new failure and on TaskStop during process.open', async () => {
    const hErr = makeHarness({ sessionNewError: 'auth required' })
    await hErr.startSession()
    await hErr.hook('tool.run', 'Agent').handler(
      hErr.$,
      { tool: 'Agent', description: 'auth fail', prompt: 'hi', subagent_type: 'antigravity:neon' },
      async () => ({}),
    )
    await hErr.flush()
    expect(hErr.closedCount).toBe(1)
    expect(hErr.submitted[0]).toContain('<status>failed</status>')
    expect(hErr.submitted[0]).toContain('auth required')

    const hStop = makeHarness({ deferOpen: true })
    await hStop.startSession()
    const launched = (await hStop.hook('tool.run', 'Agent').handler(
      hStop.$,
      { tool: 'Agent', description: 'early stop', prompt: 'hi', subagent_type: 'antigravity:neon' },
      async () => ({}),
    )) as { result: { agentId: string } }
    await hStop.flush()
    await hStop.hook('tool.run', 'TaskStop').handler(
      hStop.$,
      { tool: 'TaskStop', task_id: launched.result.agentId },
      async () => ({}),
    )
    hStop.resolveDeferredOpen()
    await settle()
    expect(hStop.closedCount).toBe(1)
    expect(hStop.sent.length).toBe(0)
  })

  test('reports non-end_turn stopReason as failed and surfaces dropped notifications', async () => {
    const h = makeHarness({
      stopReason: 'max_tokens',
      promptSubmitResult: { drop: 'Stop hook active' },
    })
    await h.startSession()
    await h.hook('tool.run', 'Agent').handler(
      h.$,
      { tool: 'Agent', description: 'truncated', prompt: 'write lots', subagent_type: 'antigravity:neon' },
      async () => ({}),
    )
    await h.flush()
    expect(h.submitted[0]).toContain('<status>failed</status>')
    expect(h.submitted[0]).toContain('[ACP stopReason: max_tokens]')
    expect(h.toasts.some(t => t.includes('dropped'))).toBe(true)
  })

  test('AbovePrompt UI renders running neon agents and passes through when idle', async () => {
    const h = makeHarness({ deferPrompt: true })
    await h.startSession()

    const renderHook = h.hook('ui.render', 'AbovePrompt')
    let passedThrough = false
    await renderHook.handler(
      h.$,
      { surface: 'terminal', component: 'AbovePrompt', props: { hasSurvey: false } },
      async () => {
        passedThrough = true
        return { type: 'engine' }
      },
    )
    expect(passedThrough).toBe(true)

    await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'refactor parser',
        prompt: 'do it',
        subagent_type: 'antigravity:neon',
        name: 'parser-bot',
      },
      async () => ({}),
    )

    const tree = await renderHook.handler(
      h.$,
      { surface: 'terminal', component: 'AbovePrompt', props: { hasSurvey: false } },
      async () => ({ type: 'engine' }),
    )
    const rendered = JSON.stringify(tree)
    expect(rendered).toContain('1 neon running:')
    expect(rendered).toContain('parser-bot (starting)')

    await h.flush()
    h.releaseNextPrompt()
    await h.flush()

    let idlePass = false
    await renderHook.handler(
      h.$,
      { surface: 'terminal', component: 'AbovePrompt', props: { hasSurvey: false } },
      async () => {
        idlePass = true
        return { type: 'engine' }
      },
    )
    expect(idlePass).toBe(true)
  })

  test('refuses Plan mode, reserved/native names, direct agent.spawn, and passes subagent SendMessage through', async () => {
    const hPlan = makeHarness({ engineMode: 'plan' })
    await hPlan.startSession()
    const planRes = (await hPlan.hook('tool.run', 'Agent').handler(
      hPlan.$,
      { tool: 'Agent', description: 'x', prompt: 'y', subagent_type: 'antigravity:neon' },
      async () => ({}),
    )) as { deny?: string }
    expect(planRes.deny).toContain('Plan mode')

    const h = makeHarness({ nativeAgents: [{ id: 'native-1', name: 'researcher' }] })
    await h.startSession()

    const mainName = (await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'bad',
        prompt: 'y',
        subagent_type: 'antigravity:neon',
        name: 'main',
      },
      async () => ({}),
    )) as { deny?: string }
    expect(mainName.deny).toContain('reserved')

    const nativeCollide = (await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'bad',
        prompt: 'y',
        subagent_type: 'antigravity:neon',
        name: 'researcher',
      },
      async () => ({}),
    )) as { deny?: string }
    expect(nativeCollide.deny).toContain('already exists')

    const directSpawn = (await h.hook('agent.spawn').handler(
      h.$,
      { subagentType: 'antigravity:neon', prompt: 'hi' },
      async () => ({ model: 'claude' }),
    )) as { deny?: string }
    expect(directSpawn.deny).toContain('Agent tool')

    await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'ok',
        prompt: 'hi',
        subagent_type: 'antigravity:neon',
        name: 'alpha',
      },
      async () => ({}),
    )
    let nativePassed = false
    await h.hook('tool.run', 'SendMessage').handler(
      h.$,
      { tool: 'SendMessage', agentId: 'native-sub', to: 'alpha', message: 'hello' },
      async () => {
        nativePassed = true
        return { result: 'ok' }
      },
    )
    expect(nativePassed).toBe(true)
  })

  test('fails idle session when ACP child exits and discards outbox on session.end', async () => {
    const h = makeHarness()
    await h.startSession()
    const launched = (await h.hook('tool.run', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'exit test',
        prompt: 'hi',
        subagent_type: 'antigravity:neon',
        name: 'ephemeral',
      },
      async () => ({}),
    )) as { result: { agentId: string } }
    await h.flush()
    expect(h.submitted.length).toBe(1)

    h.pushExit(1)
    await settle()

    const msgAfterExit = (await h.hook('tool.run', 'SendMessage').handler(
      h.$,
      { tool: 'SendMessage', to: launched.result.agentId, message: 'still there?' },
      async () => ({}),
    )) as { deny?: string }
    expect(msgAfterExit.deny).toContain('failed')

    // session.end clears queued launch so nothing is submitted after /clear
    await h.hook('tool.run', 'Agent').handler(
      h.$,
      { tool: 'Agent', description: 'before clear', prompt: 'hi', subagent_type: 'antigravity:neon' },
      async () => ({}),
    )
    await h.hook('session.end').handler(h.$, {}, async () => ({}))
    await h.flush()
    expect(h.submitted.length).toBe(1)
  })
})
