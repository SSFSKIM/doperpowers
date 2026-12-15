import { describe, expect, test, tier } from 'claude-code/testing'
import type { On } from 'claude-code'

import { INTERIM_NOTE, NUDGE_AFTER_MS, WAITING, fingerprint, keepUnread, nudgeText, readInterim, registerInterim, resetInterim } from '../../hooks/mods/interim'
import type { Unread } from '../../hooks/mods/interim'

tier('user')

// The two notes the engine writes into an agent's completion notification
// (2.1.292 to 2.1.346), the interim one first.
const TASK = 'a6f9399af416f127b'
const output = (task: string) => `/tmp/claude-501/p/s/tasks/${task}.output`
const notification = (note: string, result = WAITING, status = 'completed', task = TASK) => `<task-notification>
<task-id>${task}</task-id>
<output-file>${output(task)}</output-file>
<status>${status}</status>
<summary>Agent "Execute C10 sessions plan" is waiting on its own background work</summary>
<note>${note}</note>
<result>${result}
</result>
<usage><subagent_tokens>19155</subagent_tokens><tool_uses>1</tool_uses><duration_ms>1928</duration_ms></usage>
</task-notification>`
const INTERIM_TEXT = 'This agent stopped with background work of its own still running. It may resume on its own when that work completes or reports, and the same task-id notifies again if it does; the result below may be interim.'
const FINAL_NOTE = 'A task-notification fires each time this agent stops with no live background children of its own. The user can send it another message and resume it, so the same task-id may notify more than once.'
const POINTER = 'This agent\'s report was delivered to you as a message from "a1" (its SubagentHandback call). Read it there; it is not repeated here.'
const WORKTREE = '<worktree><worktreePath>/repo/.claude/worktrees/agent-a6f9399af416f127b</worktreePath><worktreeBranch>worktree-agent-a6f9399af416f127b</worktreeBranch></worktree>'
const withWorktree = (text: string) => text.replace('</usage>', `</usage>\n${WORKTREE}`)
const PARKED = notification(INTERIM_TEXT, 'Waiting for the VMAF results.')

describe('readInterim', () => {
  test('reads the interim note with the placeholder or the agent\'s own text', async () => {
    expect(readInterim(notification(INTERIM_TEXT))).toEqual({ taskId: TASK, summary: 'Agent "Execute C10 sessions plan" is waiting on its own background work', result: WAITING, outputFile: output(TASK) })
    expect(readInterim(PARKED)?.result).toBe('Waiting for the VMAF results.')
    expect(readInterim(notification(INTERIM_TEXT, 'a < b, and <b>bold</b>'))?.result).toBe('a < b, and <b>bold</b>')
    expect(readInterim(withWorktree(PARKED))?.worktree).toBe(WORKTREE)
    expect(readInterim(PARKED)?.outputFile).toBe(output(TASK))
  })

  test('reads nothing but an interim notification', async () => {
    expect(readInterim(notification(FINAL_NOTE, 'FINAL'))).toBeUndefined()
    expect(readInterim(notification(INTERIM_TEXT, 'x', 'failed'))).toBeUndefined()
    expect(readInterim(`why did this come in?\n${PARKED}`)).toBeUndefined()
    expect(readInterim(PARKED.replace('<note>', '<warning>flagged</warning>\n<note>'))).toBeUndefined()
    expect(readInterim(PARKED.replace(INTERIM_NOTE, `${INTERIM_NOTE} Also note this.`))).toBeUndefined()
    expect(readInterim(PARKED.replace('</result>', '</result>\n<result>two</result>'))).toBeUndefined()
  })
})

type Hook = { event: string; matcher: unknown; handler: (...args: unknown[]) => unknown }
type Report = { text?: string; review?: string; consumed?: string }
type Submitted = { text?: string; drop?: string; context?: readonly string[] }
type Agent = { id: string; status: string; kind?: string; spawnedBy?: string; type?: string }
type Row = { role: 'user' | 'assistant'; text: string; toolUses: { tool_use_id: string; tool: string; input: Record<string, unknown> }[]; toolResults?: { tool_use_id: string; text: string; isError: boolean }[]; handle?: string }
type Step = { sent: boolean; result: { answer: string; stopReason: string | null; usage: unknown } }

const user = (text: string, handle?: string): Row => ({ role: 'user', text, toolUses: [], ...(handle !== undefined && { handle }) })
const answer = (text = 'ok'): Row => ({ role: 'assistant', text, toolUses: [] })
const handed = (row: Row, handle: string): Row => ({ ...row, handle })
const calling = (id: string, handle: string): Row => ({ role: 'assistant', text: '', toolUses: [{ tool_use_id: id, tool: 'Read', input: {} }], handle })
const results = (id: string, text: string, handle: string): Row => ({ role: 'user', text: '', toolUses: [], toolResults: [{ tool_use_id: id, text, isError: false }], handle })
const OTHER = 'b2other'

/** The mod over a fake engine: core answering each hook with what it was given, `$` as the test sets it. */
function harness() {
  resetInterim()
  const hooks: Hook[] = []
  registerInterim(((event: string, matcher: unknown, handler: Hook['handler']) => {
    hooks.push({ event, matcher, handler })
  }) as unknown as On)
  const of = (event: string) => hooks.find((hook) => hook.event === event)!.handler
  const world = {
    agents: [] as Agent[] | Error,
    rows: [answer()] as Row[] | { deny: string },
    owed: null as Unread | null,
    version: 0,
    isStateBroken: false,
    knob: undefined as string | undefined,
    ticks: [] as (() => void)[],
    submitted: [] as string[],
  }
  const $ = {
    agent: { list: async () => { if (world.agents instanceof Error) throw world.agents; return world.agents.map((a) => ({ kind: 'local_agent', ...a })) } },
    session: { messages: async () => world.rows },
    state: {
      get: async () => { if (world.isStateBroken) throw new Error('state down'); return { value: world.owed ?? undefined, version: world.version } },
      set: async (_: unknown, value: Unread | null, options?: { ifVersion?: number }) => {
        if (world.isStateBroken) throw new Error('state down')
        if (options?.ifVersion !== undefined && options.ifVersion !== world.version) return { isSet: false, version: world.version }
        world.owed = value
        world.version += 1
        return { isSet: true, version: world.version }
      },
    },
    env: { get: async () => world.knob },
    clock: { every: (_: number, fn: () => void) => void world.ticks.push(fn) },
    prompt: { submit: async ({ text }: { text: string }) => (world.submitted.push(text), {}) },
    ui: { log: () => {} },
  }
  const entered: Submitted[] = []
  const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve() }
  return {
    world,
    entered,
    start: (isInteractive = true) => of('session.start')($, { isInteractive, cwd: '/' }, async () => ({})) as Promise<unknown>,
    report: (e: { agentId: string; parentAgentId?: string; text: string; subagentType?: string }) =>
      of('agent.report')($, { status: 'completed', subagentType: 'general-purpose', provider: { plugin: 'engine', tier: 'core' }, ...e }, async (r: { text: string }): Promise<Report> => ({ text: r.text, review: 'off' })) as Promise<Report>,
    submit: (text: string, extra: Record<string, unknown> = {}, beneath = async (e: Submitted): Promise<Submitted> => (entered.push(e), { text: e.text, ...(e.context && { context: e.context }) })) =>
      of('prompt.submit')($, { text, wait: false, origin: { kind: 'task-notification' }, ...extra }, beneath) as Promise<Submitted>,
    /** A main turn begun by `text`, through its first request (or `index`); `usage` is what the model's answer carries. */
    turn: async (text: string, { agentId, index = 0, usage = { input_tokens: 1 } as unknown }: { agentId?: string; index?: number; usage?: unknown } = {}): Promise<Step> => {
      const turnId = `t${Math.random()}`
      await of('turn.start')($, { text, turnId, ...(agentId !== undefined && { agentId }) }, async () => ({ turnId }))
      let sent = false
      const next = (async function* () {
        sent = true
        yield { kind: 'text', index: 0, text: 'hi', ref: 1 }
        return { turnId, index, answer: 'hi', toolUses: [], stopReason: 'end_turn', usage }
      }) as unknown as () => AsyncGenerator<unknown, Step['result']>
      const generator = of('turn.step')($, { turnId, index, model: 'm', messageCount: 3, ...(agentId !== undefined && { agentId }) }, next) as AsyncGenerator<unknown, Step['result']>
      for (;;) {
        const item = await generator.next()
        if (item.done === true) return { sent, result: item.value }
      }
    },
    compact: (e: Record<string, unknown>, kept: Row[] | { skip: string }) =>
      of('session.compact')($, { trigger: 'auto', ...e }, async () => (Array.isArray(kept) ? { messages: kept } : kept)) as Promise<{ messages?: Row[]; skip?: string }>,
    tick: async () => { for (const fn of world.ticks) fn(); await flush() },
    flush,
  }
}

const isDrop = (s: Submitted) => typeof s.drop === 'string' && s.text === undefined
const owedOf = (taskId = TASK, result = 'Waiting for the VMAF results.'): Unread => ({ since: Date.now(), parks: [{ taskId, label: '"Execute C10 sessions plan"', print: fingerprint(result) }] })

describe('agent.report', () => {
  test('takes the placeholder from any parent while another agent runs, or while main owes no read', async () => {
    const h = harness()
    h.world.agents = [{ id: OTHER, status: 'running' }]
    for (const parentAgentId of [undefined, 'a0']) {
      expect(typeof (await h.report({ agentId: 'b1', text: `${WAITING}\n`, ...(parentAgentId && { parentAgentId }) })).consumed).toBe('string')
    }
    h.world.agents = []
    expect(typeof (await h.report({ agentId: 'b3', text: WAITING })).consumed).toBe('string')
  })

  test('the last runner\'s placeholder wakes main while it owes a read: no other agent runs, by any count', async () => {
    const h = harness()
    h.world.owed = owedOf()
    // The reporter itself still reads running; a plugin's agent, a teammate and an agent that just reported do not count.
    h.world.agents = [{ id: 'b1', status: 'running' }, { id: 'f1', status: 'running', spawnedBy: 'sminos' }, { id: 't1', status: 'running', kind: 'in_process_teammate' }, { id: 'c1', status: 'running' }, { id: 'w1', status: 'waiting' }]
    expect(typeof (await h.report({ agentId: 'c1', text: WAITING })).consumed).toBe('string')
    expect(await h.report({ agentId: 'b1', text: WAITING })).toEqual({ text: WAITING, review: 'off' })
  })

  test('the placeholder passes when what it rests on cannot be read', async () => {
    const h = harness()
    h.world.agents = new Error('list down')
    expect(await h.report({ agentId: 'b1', text: WAITING })).toEqual({ text: WAITING, review: 'off' })
    h.world.agents = []
    h.world.isStateBroken = true
    expect(await h.report({ agentId: 'b1', text: WAITING })).toEqual({ text: WAITING, review: 'off' })
  })

  test('passes an agent\'s own text to any parent, a fork\'s too: it can be the agent\'s report', async () => {
    const h = harness()
    for (const e of [{ agentId: 'b1', text: 'Waiting.' }, { agentId: 'b1', parentAgentId: 'a0', text: 'Status: DONE.' }, { agentId: 'b2', parentAgentId: 'a0', subagentType: 'fork', text: 'Waiting.' }, { agentId: 'b3', subagentType: 'fork', text: WAITING }]) {
      expect(await h.report(e)).toEqual({ text: e.text, review: 'off' })
    }
  })
})

describe('rest', () => {
  test('an interactive main turn begun by one parked text rests while another agent runs, the read it owes recorded first', async () => {
    const h = harness()
    await h.start()
    h.world.agents = [{ id: TASK, status: 'running' }, { id: OTHER, status: 'running' }]
    h.world.rows = [answer(), user(PARKED)]
    const step = await h.turn(PARKED)
    expect(step.sent).toBe(false)
    expect(step.result).toMatchObject({ answer: '', stopReason: 'end_turn', usage: null })
    expect(h.world.owed?.parks).toEqual([{ taskId: TASK, label: '"Execute C10 sessions plan"', print: fingerprint('Waiting for the VMAF results.') }])
    // A second park keeps the first's time and adds itself.
    const since = h.world.owed!.since
    const other = notification(INTERIM_TEXT, 'Build half done.', 'completed', 'a2second')
    h.world.rows = [answer(), user(PARKED), user(other)]
    expect((await h.turn(other)).sent).toBe(false)
    expect(h.world.owed?.since).toBe(since)
    expect(h.world.owed?.parks.map((p) => p.taskId)).toEqual([TASK, 'a2second'])
    // The first one's same words rest again: counted, so a compaction finds the first of them.
    h.world.rows = [answer(), user(PARKED), user(other), user(PARKED)]
    expect((await h.turn(PARKED)).sent).toBe(false)
    expect(h.world.owed?.parks.map((p) => [p.taskId, p.copies ?? 1])).toEqual([['a2second', 1], [TASK, 2]])
  })

  test('the model runs: a headless run, no other agent running, the reporter alone, or a state write that misses', async () => {
    const h = harness()
    await h.start(false)
    h.world.agents = [{ id: OTHER, status: 'running' }]
    h.world.rows = [answer(), user(PARKED)]
    expect((await h.turn(PARKED)).sent).toBe(true)
    const i = harness()
    await i.start()
    i.world.rows = [answer(), user(PARKED)]
    for (const agents of [[], [{ id: TASK, status: 'running' }], [{ id: OTHER, status: 'waiting' }], [{ id: OTHER, status: 'running', spawnedBy: 'sminos' }]]) {
      i.world.agents = agents
      expect((await i.turn(PARKED)).sent).toBe(true)
    }
    i.world.agents = [{ id: OTHER, status: 'running' }]
    const set = i.world.version
    i.world.isStateBroken = true
    expect((await i.turn(PARKED)).sent).toBe(true)
    i.world.isStateBroken = false
    expect(i.world.version).toBe(set)
  })

  test('a full record makes the model read the backlog rather than drop a park', async () => {
    const h = harness()
    await h.start()
    h.world.agents = [{ id: OTHER, status: 'running' }]
    h.world.rows = [answer(), user(PARKED)]
    h.world.owed = { since: Date.now(), parks: Array.from({ length: 32 }, (_, i) => ({ taskId: `p${i}`, label: 'An agent', print: '1:1' })) }
    expect((await h.turn(PARKED)).sent).toBe(true)
    expect(h.world.owed).toBeNull()
  })

  test('the live check\'s knob lets a headless run rest', async () => {
    const h = harness()
    h.world.knob = '30000'
    await h.start(false)
    h.world.agents = [{ id: OTHER, status: 'running' }]
    h.world.rows = [answer(), user(PARKED)]
    expect((await h.turn(PARKED)).sent).toBe(false)
  })

  test('only a parked text\'s turn rests: not the placeholder, a final, a subagent\'s turn, a later request, or two notifications', async () => {
    const h = harness()
    await h.start()
    h.world.agents = [{ id: OTHER, status: 'running' }]
    h.world.rows = [answer(), user(PARKED)]
    for (const text of [notification(INTERIM_TEXT), notification(FINAL_NOTE, 'FINAL'), `${PARKED}\n${PARKED}`, `hello ${PARKED}`]) {
      expect((await h.turn(text)).sent).toBe(true)
    }
    expect((await h.turn(PARKED, { agentId: 'a0' })).sent).toBe(true)
    expect((await h.turn(PARKED, { index: 1 })).sent).toBe(true)
    expect(h.world.owed).toBeNull()
  })

  test('the model runs where what rode in cannot be vouched for: a sminos receipt, no answer in reach, rows denied', async () => {
    const h = harness()
    await h.start()
    h.world.agents = [{ id: OTHER, status: 'running' }]
    for (const rows of [[answer(), user('From peer [sminos receipt 0123456789abcdef01234567.0123456789abcdef attempt 1]'), user(PARKED)], [user(PARKED)], { deny: 'no' }]) {
      h.world.rows = rows
      expect((await h.turn(PARKED)).sent).toBe(true)
    }
  })

  test('a request the model answers meets what was owed when it began; a synthetic answer beneath does not', async () => {
    const h = harness()
    await h.start()
    h.world.owed = owedOf()
    expect((await h.turn('hello', { usage: null })).sent).toBe(true)
    expect(h.world.owed).not.toBeNull()
    await h.turn('hello')
    expect(h.world.owed).toBeNull()
  })
})

describe('nudge', () => {
  test('what has been owed for the wait wakes main once, its time moved on; nothing sooner, nothing when nothing is owed', async () => {
    const h = harness()
    await h.start()
    await h.tick()
    expect(h.world.submitted).toEqual([])
    h.world.owed = { ...owedOf(), since: Date.now() - NUDGE_AFTER_MS + 60_000 }
    await h.tick()
    expect(h.world.submitted).toEqual([])
    h.world.owed = { ...owedOf(), since: Date.now() - NUDGE_AFTER_MS }
    await h.tick()
    expect(h.world.submitted).toEqual([nudgeText(owedOf().parks)])
    expect(Date.now() - h.world.owed.since).toBeLessThan(5_000)
    await h.tick()
    expect(h.world.submitted).toHaveLength(1)
  })

  test('a read already overdue when the module starts (a reload) is nudged at once, not a tick later', async () => {
    const h = harness()
    h.world.owed = { ...owedOf(), since: Date.now() - NUDGE_AFTER_MS }
    await h.start()
    await h.flush()
    expect(h.world.submitted[0]).toBe(nudgeText(owedOf().parks))
  })

  test('a headless run has no tick', async () => {
    const h = harness()
    await h.start(false)
    expect(h.world.ticks).toEqual([])
  })

  test('a nudge entering after the read is dropped; one still owed passes', async () => {
    const h = harness()
    const nudge = nudgeText(owedOf().parks)
    const plugin = { origin: { kind: 'plugin', name: 'doperpowers' } }
    expect(isDrop(await h.submit(nudge, plugin))).toBe(true)
    h.world.owed = owedOf()
    expect(await h.submit(nudge, plugin)).toEqual({ text: nudge })
  })
})

describe('session.compact', () => {
  const parked = user(PARKED, 'h2')
  const ridden = user('<system-reminder>An answer the human gave: yes.</system-reminder>', 'h3')
  const older = user(notification(INTERIM_TEXT, 'Older status.', 'completed', 'a3older'), 'h0')
  const summary = user('Summary.')
  const messages = [older, answer(), parked, ridden]

  test('keeps every row main has not read whole, in transcript order, once each', async () => {
    expect(keepUnread(messages, [summary], owedOf())).toEqual([summary, parked, ridden])
    expect(keepUnread(messages, [summary, ridden], owedOf())).toEqual([summary, parked, ridden])
    expect(keepUnread(messages, [summary, parked, ridden], owedOf())).toEqual([summary, parked, ridden])
  })

  test('an answer after an owed notification was built, not read: the span runs from the notification, the answer and its tool results in it', async () => {
    const before = user('<system-reminder>An answer the human gave first.</system-reminder>', 'h1b')
    const built = calling('t1', 'h4')
    const read = results('t1', 'An image the human attached.', 'h5')
    const rows = [older, handed(answer(), 'h1'), before, parked, ridden, built, read]
    expect(keepUnread(rows, [summary], owedOf())).toEqual([summary, before, parked, ridden, built, read])
    const owed: Unread = { since: Date.now(), parks: [...owedOf().parks, { taskId: 'a3older', label: 'An agent', print: fingerprint('Older status.') }] }
    expect(keepUnread(rows, [summary, ridden], owed)).toEqual([summary, older, rows[1], before, parked, ridden, built, read])
  })

  test('an older copy of an owed notification, read long ago, does not pull the span back', async () => {
    const copy = user(PARKED, 'h0')
    expect(keepUnread([copy, handed(answer(), 'h1'), parked, ridden], [summary], owedOf())).toEqual([summary, parked, ridden])
  })

  test('the same text rested twice: the span opens at its first unread copy, not an older read one', async () => {
    const copy = user(PARKED, 'h0')
    const again = user(PARKED, 'h6')
    const rows = [copy, handed(answer(), 'h1'), parked, ridden, calling('t1', 'h4'), results('t1', 'An image.', 'h5'), again]
    const twice: Unread = { ...owedOf(), parks: [{ ...owedOf().parks[0]!, copies: 2 }] }
    expect(keepUnread(rows, [summary], twice)).toEqual([summary, ...rows.slice(2)])
  })

  test('a tool result in the span keeps its call, across a row a plugin added while the tool ran', async () => {
    const calls = [calling('t1', 'h1'), calling('t2', 'h2')]
    const rows = [user('Go.', 'h0'), ...calls, results('t1', 'one', 'h3'), results('t2', 'two', 'h4')]
    expect(keepUnread(rows, [summary], undefined)).toEqual([summary, ...rows.slice(1)])
    const steered = [user('Go.', 'h0'), calling('t1', 'h1'), user('<system-reminder>A steer.</system-reminder>', 'h1s'), results('t1', 'one', 'h3'), parked]
    expect(keepUnread(steered, [summary], owedOf())).toEqual([summary, ...steered.slice(1)])
  })

  test('main\'s compaction keeps them while a read is owed or cannot be read; not otherwise, nor a subagent\'s or a skipped one', async () => {
    const h = harness()
    expect((await h.compact({ messages }, [summary])).messages).toEqual([summary])
    h.world.owed = owedOf()
    expect((await h.compact({ messages }, [summary])).messages).toEqual([summary, parked, ridden])
    expect((await h.compact({ messages, agentId: 'a0' }, [summary])).messages).toEqual([summary])
    expect(await h.compact({ messages }, { skip: 'no' })).toEqual({ skip: 'no' })
    h.world.isStateBroken = true
    expect((await h.compact({ messages }, [summary])).messages).toEqual([summary, parked, ridden])
  })
})

describe('prompt.submit', () => {
  test('holds a placeholder notification that would start a turn, and the next prompt carries its worktree', async () => {
    const h = harness()
    h.world.agents = [{ id: TASK, status: 'waiting' }]
    expect(isDrop(await h.submit(withWorktree(notification(INTERIM_TEXT))))).toBe(true)
    expect(h.entered).toEqual([])
    const final = notification(FINAL_NOTE, 'FINAL')
    const entered = await h.submit(final)
    expect(entered.text).toBe(final)
    expect(entered.context?.[0]).toContain(`- "Execute C10 sessions plan" (${TASK}), working in ${WORKTREE}, transcript ${output(TASK)}`)
    expect((await h.submit('next', { origin: { kind: 'composer' } })).context).toBeUndefined()
  })

  test('the placeholder passes while main owes a read and no other agent runs', async () => {
    const h = harness()
    h.world.agents = [{ id: TASK, status: 'waiting' }]
    h.world.owed = owedOf()
    const text = notification(INTERIM_TEXT)
    expect(await h.submit(text)).toEqual({ text })
  })

  test('a fork\'s words equal to the placeholder pass both hooks, as does a notification whose agent is no longer listed', async () => {
    const h = harness()
    h.world.agents = [{ id: TASK, status: 'waiting', type: 'fork' }]
    const reported = await h.report({ agentId: TASK, subagentType: 'fork', text: WAITING })
    expect(reported.text).toBe(WAITING)
    const text = notification(INTERIM_TEXT, reported.text)
    expect(await h.submit(text)).toEqual({ text })
    h.world.agents = []
    expect(await h.submit(text)).toEqual({ text })
  })

  test('the placeholder without a worktree is held with nothing to carry; the agent\'s text, a mid-turn delivery, the pointer and the final pass', async () => {
    const h = harness()
    h.world.agents = [{ id: TASK, status: 'waiting' }]
    expect(isDrop(await h.submit(notification(INTERIM_TEXT)))).toBe(true)
    expect((await h.submit('hello', { origin: { kind: 'composer' } })).context).toBeUndefined()
    for (const [text, extra] of [[PARKED, {}], [withWorktree(PARKED), {}], [notification(INTERIM_TEXT), { turnId: 't1' }], [notification(INTERIM_TEXT, POINTER), {}], [notification(FINAL_NOTE, 'FINAL'), {}]] as const) {
      expect(await h.submit(text, extra)).toEqual({ text })
    }
  })

  test('what a prompt dropped beneath carried waits for the next one; a slash command carries none', async () => {
    const h = harness()
    h.world.agents = [{ id: TASK, status: 'waiting' }]
    await h.submit(withWorktree(notification(INTERIM_TEXT)))
    expect(await h.submit('/compact', { origin: { kind: 'composer' }, command: { name: 'compact' } })).toEqual({ text: '/compact' })
    expect(await h.submit('refused', { origin: { kind: 'composer' } }, async () => ({ drop: 'no' }))).toEqual({ drop: 'no' })
    expect((await h.submit('hello', { origin: { kind: 'composer' } })).context?.[0]).toContain(WORKTREE)
  })
})
