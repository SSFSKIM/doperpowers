import { describe, expect, test } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'
import { register, resolveNeonModelId } from '../../hooks/mods/register'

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
  isGitRepo?: boolean
  worktreeCommits?: number
  worktreeDirty?: string
  statExists?: boolean
}

async function settle(): Promise<void> {
  for (let i = 0; i < 20; i += 1) await Promise.resolve()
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

  const opened: Array<{ argv: readonly string[]; cwd?: string }> = []
  const gitCalls: Array<{ argv: readonly string[]; cwd?: string }> = []
  const sent: Record<string, unknown>[] = []
  const submitted: string[] = []
  const queue: MockPiece[] = []
  const waiters: Array<(piece: MockPiece) => void> = []
  let closed = false
  let promptCalls = 0
  let tickFn: (() => void) | undefined

  const isGitRepo = opts.isGitRepo ?? true
  const sessionCwd = opts.cwd ?? '/repo'
  let worktreeCommits = opts.worktreeCommits ?? 0
  let worktreeDirty = opts.worktreeDirty ?? ''

  function push(piece: MockPiece) {
    const w = waiters.shift()
    if (w) w(piece)
    else queue.push(piece)
  }

  function sendJson(obj: Record<string, unknown>) {
    push({ stream: 'stdout', text: `${JSON.stringify(obj)}\n` })
  }

  const $ = {
    agent: {
      register: async (spec: { name: string }) => ({
        agent: `antigravity:${spec.name}`,
        dispose: async () => undefined,
      }),
    },
    clock: {
      every: (_ms: number, fn: () => void) => {
        tickFn = fn
        return { cancel: () => undefined }
      },
    },
    session: {
      cwd: async () => sessionCwd,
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
      toast: () => undefined,
      log: () => undefined,
      ask: async () => '',
    },
    prompt: {
      submit: async (args: { text: string }) => {
        submitted.push(args.text)
        return { text: args.text }
      },
    },
    process: {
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
          return { exitCode: 0, stdout: 'abc1234\n', stderr: '' }
        }
        if (argv[1] === 'worktree' && argv[2] === 'add') {
          return { exitCode: 0, stdout: '', stderr: '' }
        }
        if (argv[1] === 'worktree' && argv[2] === 'remove') {
          return { exitCode: 0, stdout: '', stderr: '' }
        }
        if (argv[1] === 'branch' && argv[2] === '-d') {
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
      open: async (req: { argv: readonly string[]; cwd?: string }) => {
        opened.push(req)
        return { token: 'child-1' as never, pid: 1234 }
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
          sendJson({
            jsonrpc: '2.0',
            id: msg.id,
            result: { sessionId: 'acp-sid-1', models: { currentModelId: 'gemini-4-neon-high' } },
          })
        } else if (msg.method === 'session/set_model') {
          sendJson({ jsonrpc: '2.0', id: msg.id, result: {} })
        } else if (msg.method === 'session/prompt') {
          promptCalls += 1
          const reply = promptCalls === 1 ? 'PONG-1' : 'PONG-2'
          sendJson({
            jsonrpc: '2.0',
            method: 'session/update',
            params: {
              sessionId: 'acp-sid-1',
              update: {
                sessionUpdate: 'agent_message_chunk',
                content: { type: 'text', text: reply },
              },
            },
          })
          sendJson({
            jsonrpc: '2.0',
            id: msg.id,
            result: { stopReason: 'end_turn', usage: { totalTokens: 42 } },
          })
        }
      },
      close: async () => {
        closed = true
        push({ exit: { code: 0, signal: null } })
      },
    },
  } as unknown as EngineInterface

  function hook(event: string, tool?: string): Registration {
    const found = registrations.find(
      r => r.event === event && (tool === undefined || r.matcher.tool === tool),
    )
    if (!found) throw new Error(`Missing hook for ${event} ${tool ?? ''}`)
    return found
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
    flush,
    opened,
    gitCalls,
    sent,
    submitted,
    setWorktreeChanges(commits: number, dirty: string) {
      worktreeCommits = commits
      worktreeDirty = dirty
    },
    get closed() {
      return closed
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

  test('passes non-neon Agent calls straight through to core', async () => {
    const h = makeHarness()
    await h.hook('session.start').handler(h.$, { cwd: '/repo' }, async e => ({ cwd: e.cwd }))

    let coreCalled = false
    const res = await h.hook('tool.call', 'Agent').handler(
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

  test('spawns agy acp --dangerously-skip-permissions, handles SendMessage and TaskStop', async () => {
    const h = makeHarness()
    await h.hook('session.start').handler(h.$, { cwd: '/repo' }, async e => ({ cwd: e.cwd }))

    const spawned = (await h.hook('tool.call', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'ping neon',
        prompt: 'say pong',
        subagent_type: 'antigravity:neon',
        effort: 'low',
        name: 'neon-pinger',
      },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { status: string; agentId: string; resolvedModel: string } }

    expect(spawned.result.status).toBe('async_launched')
    expect(spawned.result.resolvedModel).toBe('gemini-4-neon-low')

    await h.flush()

    expect(h.opened).toEqual([
      { argv: ['agy', 'acp', '--dangerously-skip-permissions'], cwd: '/repo' },
    ])
    expect(h.submitted.length).toBe(1)
    expect(h.submitted[0]).toContain('PONG-1')
    expect(h.submitted[0]).toContain('model: gemini-4-neon-low')

    const followUp = (await h.hook('tool.call', 'SendMessage').handler(
      h.$,
      { tool: 'SendMessage', to: 'neon-pinger', message: 'say pong again' },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { status: string } }
    expect(followUp.result.status).toBe('sent')

    await h.flush()
    expect(h.submitted.length).toBe(2)
    expect(h.submitted[1]).toContain('PONG-2')

    const stopped = (await h.hook('tool.call', 'TaskStop').handler(
      h.$,
      { tool: 'TaskStop', task_id: spawned.result.agentId },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { task_id: string } }
    expect(stopped.result.task_id).toBe(spawned.result.agentId)
    expect(h.closed).toBe(true)
  })

  test('isolation: worktree creates worktree, preserves subdir, and auto-removes when unchanged', async () => {
    const h = makeHarness({ cwd: '/repo/packages/app' })
    await h.hook('session.start').handler(h.$, { cwd: '/repo/packages/app' }, async e => ({
      cwd: e.cwd,
    }))

    const spawned = (await h.hook('tool.call', 'Agent').handler(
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
    const wtPath = addCall!.argv[5]!
    const wtBranch = addCall!.argv[4]!
    expect(wtPath.startsWith('/repo/.claude/worktrees/wt-check-')).toBe(true)
    expect(wtBranch.startsWith('worktree-wt-check-')).toBe(true)
    expect(h.opened[0]!.cwd).toBe(`${wtPath}/packages/app`)

    expect(h.submitted.length).toBe(1)
    expect(h.submitted[0]).toContain(`worktree_path: ${wtPath}`)
    expect(h.submitted[0]).toContain(`worktree_branch: ${wtBranch}`)
    expect(h.submitted[0]).toContain('clean')

    const stopped = (await h.hook('tool.call', 'TaskStop').handler(
      h.$,
      { tool: 'TaskStop', task_id: spawned.result.agentId },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { message: string } }

    expect(stopped.result.message).toContain('removed unchanged worktree')
    expect(h.gitCalls.some(c => c.argv[1] === 'worktree' && c.argv[2] === 'remove')).toBe(true)
    expect(h.gitCalls.some(c => c.argv[1] === 'branch' && c.argv[2] === '-d')).toBe(true)
  })

  test('isolation: worktree keeps modified worktree and branch on TaskStop', async () => {
    const h = makeHarness({ cwd: '/repo', worktreeCommits: 1, worktreeDirty: ' M src/a.ts\n' })
    await h.hook('session.start').handler(h.$, { cwd: '/repo' }, async e => ({ cwd: e.cwd }))

    const spawned = (await h.hook('tool.call', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'isolated edit',
        prompt: 'edit a.ts',
        subagent_type: 'antigravity:neon',
        isolation: 'worktree',
      },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { agentId: string } }

    await h.flush()
    expect(h.submitted[0]).toContain('1 commits, 1 uncommitted changes')

    const stopped = (await h.hook('tool.call', 'TaskStop').handler(
      h.$,
      { tool: 'TaskStop', task_id: spawned.result.agentId },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { message: string } }

    expect(stopped.result.message).toContain('kept modified worktree')
    expect(h.gitCalls.some(c => c.argv[1] === 'worktree' && c.argv[2] === 'remove')).toBe(false)
    expect(h.gitCalls.some(c => c.argv[1] === 'branch' && c.argv[2] === '-d')).toBe(false)
  })

  test('isolation: worktree denies cleanly outside a git repo', async () => {
    const h = makeHarness({ cwd: '/tmp/not-a-repo', isGitRepo: false })
    await h.hook('session.start').handler(h.$, { cwd: '/tmp/not-a-repo' }, async e => ({
      cwd: e.cwd,
    }))

    const res = (await h.hook('tool.call', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'isolated fail',
        prompt: 'do something',
        subagent_type: 'antigravity:neon',
        isolation: 'worktree',
      },
      async () => ({ deny: 'core should not run' }),
    )) as { deny?: string }

    expect(res.deny).toContain('requires a git repository')
    expect(h.opened.length).toBe(0)
  })

  test('queues SendMessage while agent is still starting and runs it after turn 1', async () => {
    const h = makeHarness()
    await h.hook('session.start').handler(h.$, { cwd: '/repo' }, async e => ({ cwd: e.cwd }))

    const spawned = (await h.hook('tool.call', 'Agent').handler(
      h.$,
      {
        tool: 'Agent',
        description: 'queue check',
        prompt: 'first',
        subagent_type: 'antigravity:neon',
        name: 'queuer',
      },
      async () => ({ deny: 'core should not run' }),
    )) as { result: { agentId: string } }

    // SendMessage immediately before tickFn launches ACP
    const queued = (await h.hook('tool.call', 'SendMessage').handler(
      h.$,
      { tool: 'SendMessage', to: 'queuer', message: 'second' },
      async () => ({ deny: 'core should not run' }),
    )) as { result?: { status: string }; deny?: string }

    expect(queued.deny).toBeUndefined()
    expect(queued.result?.status).toBe('queued')

    await h.flush()
    expect(h.submitted.length).toBe(2)
    expect(h.submitted[0]).toContain('PONG-1')
    expect(h.submitted[1]).toContain('PONG-2')

    await h.hook('tool.call', 'TaskStop').handler(
      h.$,
      { tool: 'TaskStop', task_id: spawned.result.agentId },
      async () => ({}),
    )
  })
})
