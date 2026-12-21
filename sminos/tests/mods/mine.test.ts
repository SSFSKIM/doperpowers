import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { registerMine, resetMine } from '../../hooks/mods/mine'
import { NUDGE, everyOf, runsTaskMine } from '../../hooks/mods/mine-model'

tier('user')

// Every id and path here is invented.
const S1 = '5eed0000-0000-4000-8000-0000000000b1'
const S2 = '5eed0000-0000-4000-8000-0000000000b2'
const HOME = '/home/sm'

type Handler = ($: EngineInterface, e: Record<string, unknown>, next: unknown) => unknown
type Answer = string | Error | { exitCode: number }
const status = (over: { settled?: boolean; open?: number; cli?: boolean } = {}) =>
  JSON.stringify({ v: 1, settled: true, open: 0, cli: true, ...over })

/**
 * The mod's hooks on an engine of plain records: `$.state` is a Map a reload
 * keeps (pass `store`), the checklists directory exists while `world.checklists`,
 * and each status read answers `world.answer` (an Error for one that fails to start).
 */
function harness(options: { env?: Record<string, string>; store?: Map<string, unknown>; checklists?: boolean; answer?: Answer; gate?: Promise<void> } = {}) {
  resetMine()
  const hooks: { event: string; matcher: Record<string, unknown>; handler: Handler }[] = []
  const on = ((event: string, matcher: Record<string, unknown>, handler: Handler) => {
    hooks.push({ event, matcher, handler })
    return { catch: () => undefined }
  }) as unknown as On
  registerMine(on)
  const store = options.store ?? new Map<string, unknown>()
  const world = { session: S1, checklists: options.checklists ?? true, answer: options.answer ?? status({ open: 2 }) as Answer }
  const runs: { argv: string[]; timeoutMs?: number }[] = []
  const $ = {
    plugin: { root: '/plug' },
    env: { get: async (name: string) => ({ SMINOS_HOME: HOME, ...options.env })[name] },
    session: { id: async () => world.session, cwd: async () => '/w', root: async () => '/w' },
    fs: {
      exists: async (path: string) => path === `${HOME}/checklists` && world.checklists,
    },
    process: {
      run: async (argv: string[], init?: { timeoutMs?: number }) => {
        runs.push({ argv, timeoutMs: init?.timeoutMs })
        await options.gate
        const a = world.answer
        if (a instanceof Error) throw a
        return typeof a === 'string' ? { exitCode: 0, stdout: a, stderr: '' } : { exitCode: a.exitCode, stdout: '', stderr: 'refused' }
      },
    },
    state: {
      get: async (ref: { plugin: string; key: string }) => {
        expect(ref).toEqual({ plugin: 'sminos', key: 'mine' })
        return { value: store.get(ref.key), version: 1 }
      },
      set: async (ref: { plugin: string; key: string }, value: unknown) => {
        store.set(ref.key, value)
        return { version: 2 }
      },
    },
    ui: { log: () => undefined },
  } as unknown as EngineInterface
  const settle = async () => {
    for (let i = 0; i < 20; i++) await Promise.resolve()
  }
  /** One tool call through the mod's tool.call hook; what the model's loop would receive. */
  const order: string[] = []
  const call = async (c: { tool?: string; command?: string; agentId?: string; plugin?: string; deny?: boolean; throws?: boolean; aborted?: boolean; signal?: { aborted: boolean } } = {}) => {
    const hook = hooks.find((h) => h.event === 'tool.call')!
    const e: Record<string, unknown> = { tool: c.tool ?? (c.command === undefined ? 'Read' : 'Bash'), ...(c.command !== undefined && { command: c.command }), ...(c.agentId !== undefined && { agentId: c.agentId }) }
    const next = Object.assign(async () => {
      order.push('call')
      if (c.throws) throw new Error('dispatch failed')
      return c.deny ? { deny: 'refused' } : { result: 'ok' }
    }, {
      origin: { plugin: c.plugin ?? 'engine' },
      signal: c.signal ?? { aborted: c.aborted === true },
    })
    const result = (await hook.handler($, e, next)) as { context?: string[]; deny?: string }
    await settle()
    return result
  }
  const nudged = (r: { context?: string[] }) => (r.context ?? []).filter((x) => x === NUDGE).length
  /** `n` main calls; how many of them carried the nudge. */
  const calls = async (n: number, c: Parameters<typeof call>[0] = {}) => {
    let carried = 0
    for (let i = 0; i < n; i++) carried += nudged(await call(c))
    return carried
  }
  const compact = async (e: Record<string, unknown> = {}) => {
    const hook = hooks.find((h) => h.event === 'classic.SessionStart')!
    await hook.handler($, { hook_event_name: 'SessionStart', source: 'compact', session_id: world.session, ...e }, async (passed: unknown) => passed)
    await settle()
  }
  return { hooks, world, runs, store, order, call, calls, nudged, compact }
}

describe('mine: the nudge (thread checklist spec, D4; acceptance 5)', () => {
  test('registers tool.call under a matcher every call meets, and the compaction under its source', () => {
    const h = harness()
    const toolCall = h.hooks.find((x) => x.event === 'tool.call')!
    expect(toolCall.matcher.tool instanceof RegExp && (toolCall.matcher.tool as RegExp).test('')).toBe(true)
    expect(h.hooks.find((x) => x.event === 'classic.SessionStart')!.matcher).toEqual({ source: 'compact' })
  })

  test('with open items, the 40th call carries the wording once, and the count starts over', async () => {
    const h = harness()
    expect(await h.calls(39)).toBe(0)
    expect(h.runs).toHaveLength(0)
    expect(h.nudged(await h.call())).toBe(1)
    expect(h.runs).toHaveLength(1)
    expect(h.runs[0]!.argv).toEqual(['/plug/skills/sminos/scripts/sminos', 'mine', 'status', '--session', S1, '--json'])
    expect(h.runs[0]!.timeoutMs! <= 5_000).toBe(true)
    expect(await h.calls(39)).toBe(0)
    expect(await h.calls(1)).toBe(1)
  })

  test('the read runs beside the call: the call is not held for it', async () => {
    let open = () => undefined as void
    const h = harness({ gate: new Promise<void>((resolve) => (open = resolve)) })
    await h.calls(39)
    const pending = h.call()
    for (let i = 0; i < 20; i++) await Promise.resolve()
    expect(h.runs).toHaveLength(1)
    expect(h.order).toHaveLength(40)
    open()
    expect(h.nudged(await pending)).toBe(1)
  })

  test('a task mine call resets the count', async () => {
    const h = harness()
    await h.calls(30)
    expect(h.nudged(await h.call({ command: 'cd /w && task mine start 1' }))).toBe(0)
    expect(await h.calls(39)).toBe(0)
    expect(await h.calls(1)).toBe(1)
  })

  test('task mine as a command word, not inside another word', () => {
    for (const c of ['task mine list', '  task mine add "x"', 'a; task mine done 1', 'a && task mine', 'a | task mine list', '(task mine list)', 'a\ntask mine list', '/usr/local/bin/task mine list', '$(task mine list)']) {
      expect([c, runsTaskMine(c)]).toEqual([c, true])
    }
    for (const c of ['task list', 'echo task mine', 'mytask mine', 'task minecraft', 'grep "task mine" f', 'subtask mine']) {
      expect([c, runsTaskMine(c)]).toEqual([c, false])
    }
  })

  test('no items and no compaction: 500 calls carry no nudge and start no process', async () => {
    const h = harness({ checklists: false })
    expect(await h.calls(500)).toBe(0)
    expect(h.runs).toHaveLength(0)
  })

  test('a list that answers nothing to nudge is read again only after N more calls', async () => {
    const h = harness({ answer: status({ open: 0 }) })
    expect(await h.calls(120)).toBe(0)
    expect(h.runs).toHaveLength(3)
  })

  test('no items after a compaction: exactly one nudge in that segment, and the next segment gets one again', async () => {
    const h = harness({ checklists: false, answer: status({ open: 0 }) })
    await h.calls(10)
    await h.compact()
    expect(await h.calls(200)).toBe(1)
    await h.compact()
    expect(await h.calls(39)).toBe(0)
    expect(await h.calls(1)).toBe(1)
    expect(await h.calls(200)).toBe(0)
  })

  test('a subagent compaction credits nothing', async () => {
    const h = harness({ checklists: false, answer: status({ open: 0 }) })
    await h.compact({ agent_id: 'a1' })
    expect(await h.calls(100)).toBe(0)
    expect(h.runs).toHaveLength(0)
  })

  test('after a /clear or /resume that follows a compaction, the new conversation gets none', async () => {
    const h = harness({ checklists: false, answer: status({ open: 0 }) })
    await h.compact()
    await h.calls(20)
    h.world.session = S2
    expect(await h.calls(300)).toBe(0)
    expect(h.runs).toHaveLength(0)
  })

  test('a new conversation starts its count from zero', async () => {
    const h = harness()
    await h.calls(39)
    h.world.session = S2
    expect(await h.calls(39)).toBe(0)
    expect(await h.calls(1)).toBe(1)
  })

  test("subagents' and plugins' calls neither count nor carry", async () => {
    const h = harness()
    await h.calls(39)
    expect(await h.calls(20, { agentId: 'a1' })).toBe(0)
    expect(await h.calls(5, { plugin: 'sminos' })).toBe(0)
    expect(h.runs).toHaveLength(0)
    expect(await h.calls(1)).toBe(1)
  })

  test('an interrupted call or a deny at the threshold neither carries nor spends it; the next main call does', async () => {
    const h = harness()
    await h.calls(39)
    expect(h.nudged(await h.call({ aborted: true }))).toBe(0)
    expect(h.nudged(await h.call({ deny: true }))).toBe(0)
    expect(await h.calls(1, { agentId: 'a1' })).toBe(0)
    expect(await h.calls(1)).toBe(1)
    expect(await h.calls(39)).toBe(0)
  })

  test('a dispatch that throws at the threshold leaves no claim: the next main call reads and carries it', async () => {
    const h = harness()
    await h.calls(39)
    await expect(h.call({ throws: true })).rejects.toThrow('dispatch failed')
    expect(await h.calls(1)).toBe(1)
  })

  test('parallel main calls past N start one read and carry at most one nudge', async () => {
    let open = () => undefined as void
    const h = harness({ gate: new Promise<void>((resolve) => (open = resolve)) })
    await h.calls(39)
    const batch = [h.call(), h.call(), h.call()]
    for (let i = 0; i < 20; i++) await Promise.resolve()
    expect(h.runs).toHaveLength(1)
    open()
    expect((await Promise.all(batch)).map(h.nudged).reduce((a, b) => a + b)).toBe(1)
    expect(await h.calls(39)).toBe(0)
    expect(await h.calls(1)).toBe(1)
    expect(h.runs).toHaveLength(2)
  })

  test('an answer that comes after a task mine reset or a compaction neither nudges nor touches the count', async () => {
    for (const between of ['task mine', 'compaction'] as const) {
      let open = () => undefined as void
      const h = harness({ gate: new Promise<void>((resolve) => (open = resolve)) })
      await h.calls(39)
      const pending = h.call()
      for (let i = 0; i < 20; i++) await Promise.resolve()
      if (between === 'task mine') await h.call({ command: 'task mine list' })
      else await h.compact()
      await h.calls(5)
      open()
      expect([between, h.nudged(await pending)]).toEqual([between, 0])
      // The count runs on from the reset: five calls already, 34 more to N.
      expect([between, await h.calls(34)]).toEqual([between, 0])
      expect([between, await h.calls(1)]).toEqual([between, 1])
    }
  })

  test('an interrupt during the read neither carries nor spends it; the next main call does', async () => {
    let open = () => undefined as void
    const h = harness({ gate: new Promise<void>((resolve) => (open = resolve)) })
    await h.calls(39)
    const signal = { aborted: false }
    const pending = h.call({ signal })
    for (let i = 0; i < 20; i++) await Promise.resolve()
    signal.aborted = true
    open()
    expect(h.nudged(await pending)).toBe(0)
    expect(await h.calls(1)).toBe(1)
    expect(await h.calls(39)).toBe(0)
  })

  test('an interrupt during the read does not spend the segment\'s nudge', async () => {
    let open = () => undefined as void
    const h = harness({ checklists: false, answer: status({ open: 0 }), gate: new Promise<void>((resolve) => (open = resolve)) })
    await h.compact()
    await h.calls(39)
    const signal = { aborted: false }
    const pending = h.call({ signal })
    for (let i = 0; i < 20; i++) await Promise.resolve()
    signal.aborted = true
    open()
    expect(h.nudged(await pending)).toBe(0)
    expect(await h.calls(1)).toBe(1)
    expect(await h.calls(100)).toBe(0)
  })

  test('the once-per-segment nudge is not spent by an interrupted call', async () => {
    const h = harness({ checklists: false, answer: status({ open: 0 }) })
    await h.compact()
    await h.calls(39)
    expect(h.nudged(await h.call({ aborted: true }))).toBe(0)
    expect(await h.calls(1)).toBe(1)
    expect(await h.calls(100)).toBe(0)
  })

  test('no task CLI with mine, or no settled thread: no nudge even after a compaction', async () => {
    for (const answer of [status({ open: 3, cli: false }), status({ open: 0, cli: false }), status({ settled: false, open: 0 })]) {
      const h = harness({ answer })
      await h.compact()
      expect([answer, await h.calls(200)]).toEqual([answer, 0])
    }
  })

  test('a failed or timed-out read, or another shape, is silent and is not taken as an empty list', async () => {
    for (const answer of [new Error('timed out'), { exitCode: 2 }, '{"v": 2}', 'not json']) {
      const h = harness({ checklists: false, answer })
      await h.compact()
      expect(await h.calls(100)).toBe(0)
      // The segment's nudge was not spent: an answer that comes later is given.
      h.world.answer = status({ open: 0 })
      expect(await h.calls(40)).toBe(1)
    }
  })

  test('SMINOS_MINE_NUDGE_EVERY overrides N; a value that is not a positive integer keeps 40', async () => {
    const h = harness({ env: { SMINOS_MINE_NUDGE_EVERY: '5' } })
    expect(await h.calls(4)).toBe(0)
    expect(await h.calls(1)).toBe(1)
    for (const raw of [undefined, '', '0', '-3', '2.5', 'x']) expect([raw, everyOf(raw)]).toEqual([raw, 40])
    expect(everyOf('12')).toBe(12)
  })

  test('a session marked SMNS_INTERNAL is never counted or nudged', async () => {
    const h = harness({ env: { SMNS_INTERNAL: '1' } })
    await h.compact()
    expect(await h.calls(200)).toBe(0)
    expect(h.runs).toHaveLength(0)
  })

  test('an in-process reload keeps the count and the segment', async () => {
    const store = new Map<string, unknown>()
    const first = harness({ store })
    await first.calls(39)
    const second = harness({ store })
    expect(await second.calls(1)).toBe(1)

    const after = new Map<string, unknown>()
    const a = harness({ store: after, checklists: false, answer: status({ open: 0 }) })
    await a.compact()
    await a.calls(40)
    const b = harness({ store: after, checklists: false, answer: status({ open: 0 }) })
    expect(await b.calls(200)).toBe(0)
  })
})
