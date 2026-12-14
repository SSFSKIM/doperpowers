import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { registerThread, resetThread, splitType, THREAD_LISTING, THREAD_TYPE, threadArgv, threadResult } from '../../hooks/mods/thread'

tier('user')

const SESSION = '1a000001-0000-4000-8000-000000000001'
type Run = { argv: string[]; stdin?: string; env?: Record<string, string> }
type Handler = (...args: unknown[]) => Promise<unknown> | unknown

const STARTED = JSON.stringify({ outcome: 'started', alias: 't1', address: '@t1', session: 'f'.repeat(36), short: 'ffffffff', project: 'p', cwd: '/w', worktree: '' })

/** The thread's hooks as registered, over an engine of plain records. */
function harness(options: { session?: string; answer?: { exitCode: number; stdout: string; stderr?: string }; mode?: string; agents?: string[]; check?: string } = {}) {
  const runs: Run[] = []
  const nexts: unknown[] = []
  const registered: unknown[] = []
  const $ = {
    plugin: { root: '/plugin' },
    session: { id: async () => options.session ?? SESSION },
    agent: {
      register: async (spec: unknown) => (registered.push(spec), { agent: THREAD_TYPE, dispose: async () => {} }),
      list: async () => (options.agents ?? []).map((id) => ({ id })),
    },
    tool: { check: async () => ({ decision: options.check ?? 'allow' }) },
    state: { get: async () => ({ value: options.mode ?? 'default' }) },
    ui: { log: () => {} },
    process: {
      run: async (argv: string[], init: { stdin?: string; env?: Record<string, string> } = {}) => {
        runs.push({ argv, stdin: init.stdin, env: init.env })
        const a = options.answer ?? { exitCode: 0, stdout: `${STARTED}\n` }
        return { exitCode: a.exitCode, stdout: a.stdout, stderr: a.stderr ?? '', isStdoutTruncated: false, isStderrTruncated: false }
      },
    },
  }
  const hooks: Record<string, { handler: Handler; caught?: Handler }> = {}
  const on = ((event: string, matcher: unknown, handler?: Handler) => {
    const h = (handler ?? matcher) as Handler
    const tool = handler ? (matcher as { tool?: string }).tool : undefined
    const entry: { handler: Handler; caught?: Handler } = { handler: h }
    hooks[tool ? `${event} ${tool}` : event] = entry
    return { catch: (c: Handler) => (entry.caught = c) }
  }) as unknown as On
  resetThread()
  registerThread(on)
  const engine = $ as unknown as EngineInterface
  const next = async (e: unknown) => (nexts.push(e), { result: 'native' })
  const agent = async (e: Record<string, unknown>) => {
    const base = { tool: 'Agent', tool_use_id: 'toolu_1', description: 'helper', prompt: 'do it', subagent_type: THREAD_TYPE, ...e }
    const called = (await hooks['tool.call Agent']!.handler(engine, base, async (x: unknown) => x)) as Record<string, unknown>
    if ('deny' in called && called.deny !== undefined) {
      return called
    }
    return hooks['tool.run Agent']!.handler(engine, called, next)
  }
  const stop = async (e: Record<string, unknown>) => hooks['tool.call TaskStop']!.handler(engine, { tool: 'TaskStop', tool_use_id: 'toolu_2', ...e }, next)
  return { runs, nexts, registered, hooks, engine, agent, stop, next }
}

describe('the thread type', () => {
  test('registered with the listing that says when to pick it and what comes back', async () => {
    const h = harness()
    await h.hooks['session.start']!.handler(h.engine, {}, async () => ({}))
    expect(h.registered).toEqual([expect.objectContaining({ name: 'thread', description: THREAD_LISTING })])
    for (const words of ['back-and-forth with the human', 'outlive this task', 'no completion notice', 'SendMessage', 'sminos:thread@<machine>', 'pass `name`', 'made from', 'a live devcloud VM', 'another Mac is refused', 'isolation: "remote"', 'costs money', 'On this machine, TaskStop', 'a thread on a VM is stopped there']) {
      expect(THREAD_LISTING).toContain(words)
    }
  })

  test("a plugin's agent.spawn of the type and a workflow's agent() are refused; another type passes", async () => {
    const h = harness()
    const spawn = h.hooks['agent.spawn']!.handler
    expect(((await spawn(h.engine, { subagentType: THREAD_TYPE }, h.next)) as { deny?: string }).deny).toContain('Agent tool alone')
    await spawn(h.engine, { subagentType: 'general-purpose' }, h.next)
    expect(h.nexts).toHaveLength(1)
  })
})

describe('Agent', () => {
  test('another type goes to the engine untouched, at both hooks', async () => {
    const h = harness()
    const e = { subagent_type: 'general-purpose', name: 'x' }
    expect(await h.agent(e)).toEqual({ result: 'native' })
    expect(h.runs).toEqual([])
  })

  test('the fields map onto spawn --thread, the task on stdin, as this session', async () => {
    const h = harness()
    const r = (await h.agent({ name: 't1', model: 'sonnet', effort: 'high', isolation: 'worktree' })) as { result: { status: string; content: { text: string }[] } }
    expect(h.runs).toHaveLength(1)
    expect(h.runs[0]!.argv).toEqual(['/plugin/skills/sminos/scripts/sminos', 'spawn', 't1', '-', '--thread', '--within', '5', '--brief', 'helper', '--model', 'sonnet', '--effort', 'high', '--isolation', 'worktree'])
    expect(h.runs[0]!.stdin).toBe('do it')
    expect(h.runs[0]!.env).toEqual({ CLAUDE_CODE_SESSION_ID: SESSION })
    expect(r.result.status).toBe('completed')
    expect(r.result.content[0]!.text).toContain('SendMessage to "@t1"')
    expect(r.result.content[0]!.text).toContain('no completion notice')
  })

  test("a subagent's call names its own id as the spawner", async () => {
    const h = harness({ agents: ['abc123'] })
    await h.agent({ name: 't1', agentId: 'abc123' })
    expect(h.runs[0]!.argv.slice(-2)).toEqual(['--subagent', 'abc123'])
  })

  test('sminos:thread@machine is split at tool.call, the type passed on and the host given to spawn at tool.run', async () => {
    const h = harness()
    const seen: unknown[] = []
    const called = await h.hooks['tool.call Agent']!.handler(h.engine, { tool: 'Agent', tool_use_id: 'toolu_9', subagent_type: `${THREAD_TYPE}@vm-1`, name: 't3', description: 'd', prompt: 'p' }, async (x: unknown) => (seen.push(x), x))
    expect((seen[0] as { subagent_type: string; name: string })).toEqual(expect.objectContaining({ subagent_type: THREAD_TYPE, name: 't3' }))
    await h.hooks['tool.run Agent']!.handler(h.engine, called, h.next)
    expect(h.runs[0]!.argv).toEqual(expect.arrayContaining(['--host', 'vm-1']))
    expect(h.runs[0]!.argv[2]).toBe('t3')
    expect(splitType(THREAD_TYPE)).toEqual({ host: '' })
    expect(splitType(`${THREAD_TYPE}@`)).toHaveProperty('error')
    expect(splitType(`${THREAD_TYPE}@a@b`)).toHaveProperty('error')
    expect(splitType('general-purpose')).toBeNull()
    expect(splitType('sminos:threads@x')).toBeNull()
    const bad = harness()
    expect(((await bad.agent({ subagent_type: `${THREAD_TYPE}@a@b` })) as { deny?: string }).deny).toContain('one @, then one machine')
    expect(((await bad.agent({ name: 't1@mini' })) as { deny?: string }).deny).toContain('goes in subagent_type')
    expect(bad.runs).toEqual([])
  })

  test('refused in plan mode and from a workflow agent, before anything runs', async () => {
    const plan = harness({ mode: 'plan' })
    expect(((await plan.agent({ name: 't1' })) as { deny?: string }).deny).toContain('plan mode')
    const wf = harness({ agents: [] })
    expect(((await wf.agent({ name: 't1', agentId: 'wf-agent' })) as { deny?: string }).deny).toContain("workflow's agent")
    expect([...plan.runs, ...wf.runs]).toEqual([])
  })

  test('a call with no session to name is refused', async () => {
    const h = harness({ session: 'nope' })
    expect(((await h.agent({ name: 't1' })) as { deny?: string }).deny).toContain('no id')
    expect(h.runs).toEqual([])
  })

  test('each outcome as the model reads it', () => {
    const accepted = threadResult({ exitCode: 0, stdout: '{"outcome":"accepted","request":"0123456789abcdef","alias":"t1"}\n', stderr: '' }, 'p') as { result: { content: { text: string }[] } }
    expect(accepted.result.content[0]!.text).toContain('Accepted thread request 0123456789abcdef')
    expect(accepted.result.content[0]!.text).toContain('comes to you as a message')
    const unknown = threadResult({ exitCode: 0, stdout: '{"outcome":"unknown","alias":"t1","reason":"cut short","where":"before trying again, look: sminos list"}\n', stderr: '' }, 'p') as { result: { content: { text: string }[] } }
    expect(unknown.result.content[0]!.text).toContain('Not known whether thread t1 started: cut short')
    // A worktree the engine made (a WorktreeCreate hook) carries its wake limit to the model.
    const hooked = JSON.stringify({ ...JSON.parse(STARTED), worktree: 'w1', note: 'a WorktreeCreate hook is configured (#89)' })
    const started = threadResult({ exitCode: 0, stdout: hooked + '\n', stderr: '' }, 'p') as { result: { content: { text: string }[] } }
    expect(started.result.content[0]!.text).toContain('It works in .claude/worktrees/w1. Note: a WorktreeCreate hook is configured (#89).')
    // On a VM: the machine named, the VM's note, and the stop that reaches it there (TaskStop does not).
    const onVm = JSON.stringify({ ...JSON.parse(STARTED), machine: 'vm1', session: 'eeee2222-0000-4000-8000-0000000000aa', note: 'the VM vm1 was made for it, is kept' })
    const remote = (threadResult({ exitCode: 0, stdout: onVm + '\n', stderr: '' }, 'p') as { result: { content: { text: string }[] } }).result.content[0]!.text
    expect(remote).toContain(' on vm1), running in the background')
    expect(remote).toContain('Note: the VM vm1 was made for it, is kept.')
    expect(remote).toContain('TaskStop does not reach a thread on vm1. To stop its process (its seat stays, and its next message wakes it): devcloud vm ssh vm1 -- sminos halt @eeee2222-0000-4000-8000-0000000000aa.')
    expect(remote).toContain('To end it for good: devcloud vm ssh vm1 -- sminos retire eeee2222-0000-4000-8000-0000000000aa.')
    // The driver's definite word that nothing reaches it: no address promised.
    const cut = JSON.stringify({ ...JSON.parse(STARTED), machine: 'vm1', address: '', unreachable: 'vm1 filed it in its project repo, which vm1\'s enrollment does not carry' })
    const cutText = (threadResult({ exitCode: 0, stdout: cut + '\n', stderr: '' }, 'p') as { result: { content: { text: string }[] } }).result.content[0]!.text
    expect(cutText).toContain('It has no address that reaches it from here: vm1 filed it in its project repo')
    expect(cutText).not.toContain('SendMessage')
    expect(threadResult({ exitCode: 4, stdout: '{"outcome":"refused","reason":"seat is filled"}\n', stderr: '' }, 'p')).toEqual({ deny: 'sminos: the thread was not started: seat is filled' })
    // No outcome line: nothing proves nothing was launched.
    expect((threadResult({ exitCode: 1, stdout: '', stderr: 'Traceback' }, 'p') as { deny: string }).deny).toContain('not known')
  })

  test('a claimed call whose hook fails is refused, never run natively', async () => {
    const h = harness()
    const n = Object.assign(h.next, { error: { kind: 'throw', message: 'boom' }, called: false })
    const r = (await h.hooks['tool.run Agent']!.caught!(h.engine, { subagent_type: THREAD_TYPE }, n)) as { deny?: string }
    expect(r.deny).toContain('not known')
    expect(h.nexts).toEqual([])
  })

  test('isolation and host flags', () => {
    expect(threadArgv({ isolation: 'remote' }, '')).toContain('remote')
    expect(threadArgv({}, 'mini')).toEqual(expect.arrayContaining(['--host', 'mini']))
  })
})

describe('TaskStop', () => {
  test('a native task_id goes to the engine untouched', async () => {
    const h = harness()
    expect(await h.stop({ task_id: 'bme6i60mh' })).toEqual({ result: 'native' })
    expect(h.runs).toEqual([])
  })

  test('an @ task_id is claimed: the engine is asked, then halt --own as this session', async () => {
    const h = harness({ answer: { exitCode: 0, stdout: 'stopped t1 (session ffffffff): its process is down\n' } })
    const r = (await h.stop({ task_id: '@t1' })) as { result: { message: string; task_id: string } }
    expect(h.runs[0]!.argv).toEqual(['/plugin/skills/sminos/scripts/sminos', 'halt', '@t1', '--own'])
    expect(h.runs[0]!.env).toEqual({ CLAUDE_CODE_SESSION_ID: SESSION })
    expect(r.result.task_id).toBe('@t1')
    expect(r.result.message).toContain('stopped t1')
    expect(h.nexts).toEqual([])
  })

  test("the engine's deny, and the CLI's refusal, refuse the call", async () => {
    const denied = harness({ check: 'deny' })
    expect(((await denied.stop({ task_id: '@t1' })) as { deny?: string }).deny).toContain('answered deny')
    expect(denied.runs).toEqual([])
    const refused = harness({ answer: { exitCode: 4, stdout: '', stderr: 'sminos: TaskStop stops a thread this session started' } })
    expect(((await refused.stop({ task_id: '@t1' })) as { deny?: string }).deny).toContain('this session started')
  })
})
