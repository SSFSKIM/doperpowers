import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { mainPrompt, NAP_S, notificationTaskId, registerWorkflowRelay, resetWorkflowRelay, TOOL, workflowArgs } from '../../hooks/mods/workflow-relay'

tier('user')

declare function setTimeout(fn: (value?: unknown) => void, ms: number): unknown

type Next = ((e: Record<string, unknown>) => Promise<unknown>) & { signal: AbortSignal }
type Handler = ($: unknown, e: Record<string, unknown>, next: Next) => Promise<unknown> | unknown
type Registration = { event: string; matcher: Record<string, unknown>; handler: Handler }

const NOTICE = (taskId: string) => `<task-notification>\n<task-id>${taskId}</task-id>\n<tool-use-id>toolu_1</tool-use-id>\n<status>completed</status>\n<summary>Dynamic workflow "x" completed</summary>\n<result>{"verdict":"correct"}</result>\n</task-notification>`

const tick = async () => {
  for (let i = 0; i < 10; i += 1) await Promise.resolve()
}

/**
 * The relay's hooks over a fake engine: main's prompts are collected, and
 * Workflow's core launches a task `w<n>` for whatever arguments reach it.
 */
function harness(core: (e: Record<string, unknown>) => unknown = () => ({ result: { status: 'async_launched', taskId: 'w1' }, text: 'launched' }), submitted: unknown = { text: '' }, stop: unknown = { result: {}, text: 'stopped' }) {
  resetWorkflowRelay()
  const registered: Registration[] = []
  const on = ((event: string, matcher: Record<string, unknown> | Handler, handler?: Handler) => {
    registered.push(typeof matcher === 'function' ? { event, matcher: {}, handler: matcher } : { event, matcher, handler: handler! })
  }) as unknown as On
  registerWorkflowRelay(on)
  const prompts: string[] = []
  const launched: Record<string, unknown>[] = []
  const stops: string[] = []
  let drain = () => undefined as void
  const naps: unknown[][] = []
  let napsFail: false | 'throw' | 'exit' = false
  let expire = () => undefined as void
  const $ = {
    process: {
      run: async (...a: unknown[]) => {
        naps.push(a)
        if (napsFail === 'throw') throw new Error('no sleep')
        await new Promise((r) => setTimeout(r, 0))
        return { exitCode: napsFail === 'exit' ? 1 : 0, stdout: '', stderr: '' }
      },
    },
    prompt: { submit: async (p: { text: string }) => (prompts.push(p.text), submitted) },
    tool: {
      call: async (c: { task_id: string }) => (stops.push(c.task_id), stop),
      list: async () => [{ name: 'Workflow', description: 'Runs a workflow.', mcp: false }],
      register: async () => ({ tool: TOOL, dispose: async () => undefined }),
    },
    clock: {
      every: (_: number, fn: () => void) => ((drain = fn), () => undefined),
      after: (_: number, fn: () => void) => ((expire = fn), { cancel: () => undefined }),
    },
  } as unknown as EngineInterface
  const hook = (event: string, tool?: string) => registered.find((r) => r.event === event && (tool === undefined || r.matcher.tool === tool))!
  const next = (fn: (e: Record<string, unknown>) => Promise<unknown>, signal = new AbortController().signal) => Object.assign(fn, { signal }) as Next
  void hook('session.start').handler($, {}, next(async () => undefined))
  const flush = async () => {
    await tick()
    drain()
    await tick()
  }
  const subagentCall = (input: Record<string, unknown>, signal?: AbortSignal) =>
    hook('tool.call', TOOL).handler($, { tool: TOOL, tool_use_id: 's1', agentId: 'a1', ...input }, next(async () => ({ deny: 'core' }), signal))
  const mainCall = (input: Record<string, unknown>) =>
    hook('tool.call', 'Workflow').handler($, { tool: 'Workflow', tool_use_id: 'm1', ...input }, next(async (e) => (launched.push(e), core(e)))) as Promise<Record<string, unknown>>
  const notify = (text: string) =>
    hook('prompt.submit').handler($, { text, origin: { kind: 'task-notification' } }, next(async () => 'passed')) as Promise<unknown>
  const offered = (agentId?: string) => hook('tool.offer').handler($, { tool: TOOL, for: 'list', ...(agentId && { agentId }) }, next(async () => ({ isOffered: true })))
  const spawn = (agentId: string, background: boolean, parentAgentId?: string) =>
    hook('agent.spawn').handler($, { background, ...(parentAgentId && { parentAgentId }) }, next(async () => ({ agentId, model: 'm' })))
  const marker = (i: number) => `relay:${/relay:([^"]+)/.exec(prompts[i] ?? '')?.[1]}`
  const failNaps = (how: 'throw' | 'exit' = 'throw') => void (napsFail = how)
  return { naps, failNaps, expire: () => expire(), prompts, launched, stops, subagentCall, mainCall, notify, offered, spawn, flush, marker }
}

describe('workflow relay', () => {
  test('a subagent\'s run starts from main with its own arguments and its result comes back to it', async () => {
    const h = harness()
    const call = h.subagentCall({ name: 'doperpowers:code-review', args: { level: 'xhigh' } })
    await h.flush()
    expect(h.prompts).toEqual([mainPrompt(h.marker(0).slice(6), 'a1')])
    const launch = await h.mainCall({ description: h.marker(0), name: 'something-else', script: 'junk' })
    expect(h.launched).toEqual([{ tool: 'Workflow', tool_use_id: 'm1', name: 'doperpowers:code-review', args: { level: 'xhigh' } }])
    expect(String(launch.context)).toContain('no notification of it comes to you')
    expect(await h.notify(NOTICE('w1'))).toEqual({ drop: expect.any(String) })
    expect(await call).toEqual({ result: NOTICE('w1') })
  })

  test('other notifications and main\'s own Workflow calls pass untouched', async () => {
    const h = harness()
    expect(await h.notify(NOTICE('w9'))).toBe('passed')
    await h.mainCall({ name: 'mine' })
    expect(h.launched).toEqual([{ tool: 'Workflow', tool_use_id: 'm1', name: 'mine' }])
  })

  test('a launch that fails reaches the subagent as a refusal', async () => {
    const h = harness(() => ({ deny: 'permission denied' }))
    const call = h.subagentCall({ script: 'export const meta = {}' })
    await h.flush()
    await h.mainCall({ description: h.marker(0) })
    expect(await call).toEqual({ deny: 'The run did not start: permission denied' })
  })

  test('a cut call withdraws an unstarted request and stops a started run', async () => {
    const h = harness()
    const early = new AbortController()
    const first = h.subagentCall({ name: 'a' }, early.signal)
    await tick()
    early.abort()
    expect(await first).toEqual({ deny: 'The call was cut.' })
    await h.flush()
    expect(h.prompts).toEqual([])
    expect(await h.mainCall({ description: 'relay:old000-1' })).toEqual({ deny: expect.stringContaining('No open request') })

    const late = new AbortController()
    const second = h.subagentCall({ name: 'b' }, late.signal)
    await h.flush()
    await h.mainCall({ description: h.marker(0) })
    late.abort()
    expect(await second).toEqual({ deny: 'The call was cut.' })
    await tick()
    expect(h.stops).toEqual(['w1'])
    expect(await h.notify(NOTICE('w1'))).toBe('passed')
  })

  test('main is neither offered the tool nor served by it', async () => {
    const h = harness()
    expect(await h.offered()).toEqual({ isOffered: false })
    expect(await h.offered('a1')).toEqual({ isOffered: true })
  })
})

describe('the lifecycle\'s edges', () => {
  test('a call cut while main\'s launch is under way stops the run as it starts, and its notice reaches main', async () => {
    let launch = (_: unknown) => undefined as void
    const h = harness(() => new Promise((resolve) => (launch = resolve)))
    const cut = new AbortController()
    const call = h.subagentCall({ name: 'a' }, cut.signal)
    await h.flush()
    const started = h.mainCall({ description: h.marker(0) })
    await tick()
    cut.abort()
    expect(await call).toEqual({ deny: 'The call was cut.' })
    launch({ result: { status: 'async_launched', taskId: 'w5' }, text: 'launched' })
    expect(String((await started).context)).toContain('the run was stopped')
    expect(h.stops).toEqual(['w5'])
    expect(await h.notify(NOTICE('w5'))).toBe('passed')
  })

  test('a marker starts one run: a second call with it is refused', async () => {
    const h = harness()
    const call = h.subagentCall({ name: 'a' })
    await h.flush()
    await h.mainCall({ description: h.marker(0) })
    expect(await h.mainCall({ description: h.marker(0) })).toEqual({ deny: expect.stringContaining('already been started') })
    expect(h.launched).toHaveLength(1)
    resetWorkflowRelay()
    await call
  })

  test('a prompt that does not enter main ends the subagent\'s wait', async () => {
    const h = harness(undefined, { drop: 'a Stop stands' })
    const call = h.subagentCall({ name: 'a' })
    await h.flush()
    expect(await call).toEqual({ deny: 'The main conversation could not be asked to start the run: a Stop stands' })
  })
})

describe('the wait', () => {
  test('a call waits in sleeps, which the hook budget does not count, and stops sleeping once settled', async () => {
    const h = harness()
    const call = h.subagentCall({ name: 'a' })
    await h.flush()
    await h.mainCall({ description: h.marker(0) })
    await new Promise((r) => setTimeout(r, 5))
    const slept = h.naps.length
    expect(slept).toBeGreaterThan(0)
    expect(h.naps[0]).toEqual([['sleep', String(NAP_S)], expect.any(Object)])
    await h.notify(NOTICE('w1'))
    expect(await call).toEqual({ result: NOTICE('w1') })
    const after = h.naps.length
    await new Promise((r) => setTimeout(r, 5))
    expect(h.naps.length).toBe(after)
  })

  test('a sleep that cannot run, or exits non-zero, ends the wait with its reason', async () => {
    const h = harness()
    const call = h.subagentCall({ name: 'a' })
    h.failNaps()
    expect(await call).toEqual({ deny: expect.stringContaining('could not wait for the run: no sleep') })
    const h2 = harness()
    const call2 = h2.subagentCall({ name: 'a' })
    h2.failNaps('exit')
    expect(await call2).toEqual({ deny: expect.stringContaining('could not wait for the run: sleep exited 1') })
    expect(h2.naps).toHaveLength(1)
  })

  test('a wait that fails while main\'s launch is under way stops the run as it starts', async () => {
    let launch = (_: unknown) => undefined as void
    const h = harness(() => new Promise((resolve) => (launch = resolve)))
    const call = h.subagentCall({ name: 'a' })
    await h.flush()
    const started = h.mainCall({ description: h.marker(0) })
    await tick()
    h.failNaps()
    expect(await call).toEqual({ deny: expect.stringContaining('could not wait for the run') })
    launch({ result: { status: 'async_launched', taskId: 'w6' }, text: 'launched' })
    expect(String((await started).context)).toContain('the run was stopped')
    expect(h.stops).toEqual(['w6'])
    expect(await h.notify(NOTICE('w6'))).toBe('passed')
  })

  test('a stop that is refused is said to main, with the task to stop', async () => {
    let launch = (_: unknown) => undefined as void
    const h = harness(() => new Promise((resolve) => (launch = resolve)), undefined, { deny: 'TaskStop is not allowed' })
    const cut = new AbortController()
    const call = h.subagentCall({ name: 'a' }, cut.signal)
    await h.flush()
    const started = h.mainCall({ description: h.marker(0) })
    await tick()
    cut.abort()
    await call
    launch({ result: { status: 'async_launched', taskId: 'w7' }, text: 'launched' })
    expect(String((await started).context)).toContain('stopping the run (task w7) failed: TaskStop is not allowed')
  })

  test('a request main did not take in time cannot be taken once its caller is told so', async () => {
    const h = harness()
    const call = h.subagentCall({ name: 'a' })
    await h.flush()
    h.expire()
    expect(await h.mainCall({ description: h.marker(0) })).toEqual({ deny: expect.stringContaining('No open request') })
    expect(await call).toEqual({ deny: expect.stringContaining('did not start the run within') })
    expect(h.launched).toEqual([])
  })
})

describe('foreground agents', () => {
  test('an agent main waits on is refused; one with a background agent above it is served', async () => {
    const h = harness()
    await h.spawn('a1', false)
    expect(await h.subagentCall({ name: 'x' })).toEqual({ deny: expect.stringContaining('You run in the foreground') })
    expect(h.prompts).toEqual([])
    h.spawn('bg', true)
    await h.spawn('a1', false, 'bg')
    const call = h.subagentCall({ name: 'x' })
    await h.flush()
    expect(h.prompts).toHaveLength(1)
    resetWorkflowRelay()
    await call
  })
})

describe('helpers', () => {
  test('workflowArgs keeps Workflow\'s keys alone', () => {
    expect(workflowArgs({ tool: TOOL, tool_use_id: 'x', agentId: 'a', name: 'n', args: [1], bogus: 2 })).toEqual({ name: 'n', args: [1] })
  })
  test('notificationTaskId reads the envelope\'s task id', () => {
    expect(notificationTaskId(NOTICE('w7'))).toBe('w7')
    expect(notificationTaskId('hello')).toBeUndefined()
  })
})
