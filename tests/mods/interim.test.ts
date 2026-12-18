import { describe, expect, test, tier } from 'claude-code/testing'
import type { On } from 'claude-code'

import { FRAME, INTERIM_NOTE, NUDGE_AFTER_MS, WAITING, fingerprint, keepUnread, mainReadsText, nudgeText, readInterim, registerInterim, resetInterim, shellEnded } from '../../hooks/mods/interim'
import type { AgentUnread, Unread } from '../../hooks/mods/interim'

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
type Agent = { id: string; status: string; kind?: string; spawnedBy?: string; type?: string; description?: string }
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
  const viaHooks = { run: async (_: string): Promise<Submitted> => ({}) }
  const world = {
    agents: [] as Agent[] | Error,
    rows: [answer()] as Row[] | { deny: string },
    owed: null as Unread | null,
    version: 0,
    owedAgents: null as Record<string, AgentUnread> | null,
    agentsVersion: 0,
    agentRows: {} as Record<string, Row[]>,
    sent: [] as { to: { agentId: string }; text: string }[],
    isSendRefused: false,
    submitDrop: undefined as string | undefined,
    /** What a submission waits on after its hooks: a busy main, by its text. */
    submitGate: undefined as ((text: string) => Promise<void> | undefined) | undefined,
    /** What happens while a submission is on its way, before its hooks. */
    onSubmit: undefined as (() => void) | undefined,
    onList: undefined as (() => void) | undefined,
    waits: [] as (boolean | undefined)[],
    isStateBroken: false,
    knob: undefined as string | undefined,
    ticks: [] as (() => void)[],
    submitted: [] as string[],
  }
  const $ = {
    agent: { list: async () => { world.onList?.(); if (world.agents instanceof Error) throw world.agents; return world.agents.map((a) => ({ kind: 'local_agent', ...a })) } },
    session: {
      messages: async (args?: { agentId?: string }) => (args?.agentId !== undefined ? world.agentRows[args.agentId] ?? { deny: 'no such agent' } : world.rows),
      send: async (input: { to: { agentId: string }; text: string }) => {
        if (world.isSendRefused) return { isDelivered: false, reason: 'gone' }
        world.sent.push(input)
        return { isDelivered: true }
      },
    },
    state: {
      get: async (ref: { key: string }) => {
        if (world.isStateBroken) throw new Error('state down')
        return ref.key === 'interimUnreadAgents' ? { value: world.owedAgents ?? undefined, version: world.agentsVersion } : { value: world.owed ?? undefined, version: world.version }
      },
      set: async (ref: { key: string }, value: unknown, options?: { ifVersion?: number }) => {
        if (world.isStateBroken) throw new Error('state down')
        if (ref.key === 'interimUnreadAgents') {
          if (options?.ifVersion !== undefined && options.ifVersion !== world.agentsVersion) return { isSet: false, version: world.agentsVersion }
          world.owedAgents = value as Record<string, AgentUnread> | null
          world.agentsVersion += 1
          return { isSet: true, version: world.agentsVersion }
        }
        if (options?.ifVersion !== undefined && options.ifVersion !== world.version) return { isSet: false, version: world.version }
        world.owed = value as Unread | null
        world.version += 1
        return { isSet: true, version: world.version }
      },
    },
    env: { get: async () => world.knob },
    clock: { every: (_: number, fn: () => void) => void world.ticks.push(fn) },
    // As the engine's: the plugin's prompt passes the hooks, this mod's among them, then may wait to enter.
    prompt: {
      submit: async ({ text, wait }: { text: string; wait?: boolean }) => {
        world.submitted.push(text)
        world.waits.push(wait)
        world.onSubmit?.()
        const entered = await viaHooks.run(text)
        await world.submitGate?.(text)
        return entered.drop !== undefined ? { drop: entered.drop } : {}
      },
    },
    ui: { log: () => {} },
  }
  viaHooks.run = (text) => of('prompt.submit')($, { text, origin: { kind: 'plugin', name: 'doperpowers' } },
    async (e: Submitted): Promise<Submitted> => (world.submitDrop !== undefined ? { drop: world.submitDrop } : { text: e.text })) as Promise<Submitted>
  const entered: Submitted[] = []
  // The tick's jobs run detached: enough microtask turns for each to settle, no timer.
  const flush = async () => { for (let i = 0; i < 200; i++) await Promise.resolve() }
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
    /** A Bash call of `agentId`'s, answered with a record that names a background shell when `shell` is given. */
    bash: (agentId: string | undefined, shell?: string) =>
      of('tool.call')($, { tool: 'Bash', command: 'sleep 300', ...(agentId !== undefined && { agentId }) }, async () => ({ result: { stdout: '', ...(shell !== undefined && { backgroundTaskId: shell }) } })),
    flush,
  }
}

const isDrop = (s: Submitted) => typeof s.drop === 'string' && s.text === undefined
const owedOf = (taskId = TASK, result = 'Waiting for the VMAF results.'): Unread => ({ since: Date.now(), parks: [{ taskId, label: '"Execute C10 sessions plan"', print: fingerprint(result), outputFile: output(taskId) }] })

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
    expect(h.world.owed?.parks).toEqual([{ taskId: TASK, label: '"Execute C10 sessions plan"', print: fingerprint('Waiting for the VMAF results.'), outputFile: output(TASK) }])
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

describe('subagent rest', () => {
  const S = 'a5sub'
  const SHELL = 'bsh1'
  const framed = (text: string) => FRAME + text
  const ended = (task: string) => user(framed(`<task-notification>\n<task-id>${task}</task-id>\n<status>completed</status>\n<summary>Background command "sleep 300" completed (exit code 0)</summary>\n</task-notification>`))
  const restable = async (isInteractive = true) => {
    const h = harness()
    await h.start(isInteractive)
    await h.bash(S, SHELL)
    h.world.agentRows[S] = [answer(), user(framed(PARKED))]
    return h
  }

  test('a subagent\'s turn is read under its loop\'s exact frame only, main\'s bare only, and a row read back either way', () => {
    expect(readInterim(framed(PARKED), 'required')).toEqual(readInterim(PARKED))
    expect(readInterim(framed(PARKED).replace('NOT USER INPUT', 'not user input'), 'required')).toBeUndefined()
    expect(readInterim(PARKED, 'required')).toBeUndefined()
    expect(readInterim(framed(PARKED))).toBeUndefined()
    expect(readInterim(framed(PARKED), 'optional')).toEqual(readInterim(PARKED))
    expect(readInterim(PARKED, 'optional')).toEqual(readInterim(PARKED))
  })

  test('a subagent\'s turn begun by one parked text rests while a shell of its own runs, what it owes kept apart from main\'s', async () => {
    const h = await restable()
    const step = await h.turn(framed(PARKED), { agentId: S })
    expect(step.sent).toBe(false)
    expect(step.result).toMatchObject({ answer: '', stopReason: 'end_turn', usage: null })
    expect(h.world.owedAgents?.[S]?.parks).toEqual([{ taskId: TASK, label: '"Execute C10 sessions plan"', print: fingerprint('Waiting for the VMAF results.'), outputFile: output(TASK) }])
    expect(h.world.owed).toBeNull()
    // A second park of the same words keeps the first one's time and counts the copy.
    const since = h.world.owedAgents![S]!.since
    expect((await h.turn(framed(PARKED), { agentId: S })).sent).toBe(false)
    expect(h.world.owedAgents?.[S]).toMatchObject({ since, parks: [{ taskId: TASK, copies: 2 }] })
  })

  test('its model runs: no shell of its own seen, the shell ended or stopped, a headless run, the placeholder, or the wait passed', async () => {
    const none = harness()
    await none.start()
    none.world.agentRows[S] = [answer()]
    expect((await none.turn(framed(PARKED), { agentId: S })).sent).toBe(true)
    await none.bash(S)
    expect((await none.turn(framed(PARKED), { agentId: S })).sent).toBe(true)

    const over = await restable()
    over.world.agentRows[S] = [answer(), ended(SHELL), user(framed(PARKED))]
    expect((await over.turn(framed(PARKED), { agentId: S })).sent).toBe(true)
    // Ended for good: the shell is forgotten, not looked up again.
    over.world.agentRows[S] = [answer()]
    expect((await over.turn(framed(PARKED), { agentId: S })).sent).toBe(true)

    const stopped = await restable()
    stopped.world.agentRows[S] = [{ role: 'assistant', text: '', toolUses: [{ tool_use_id: 'u1', tool: 'TaskStop', input: { task_id: SHELL } }] }]
    expect((await stopped.turn(framed(PARKED), { agentId: S })).sent).toBe(true)

    const folded = await restable()
    folded.world.agentRows[S] = [results('u2', `<task-notification>\n<task-id>${SHELL}</task-id>\n<status>killed</status>\n</task-notification>`, 'h9')]
    expect((await folded.turn(framed(PARKED), { agentId: S })).sent).toBe(true)

    expect((await (await restable(false)).turn(framed(PARKED), { agentId: S })).sent).toBe(true)
    expect((await (await restable()).turn(framed(notification(INTERIM_TEXT)), { agentId: S })).sent).toBe(true)

    const late = await restable()
    late.world.owedAgents = { [S]: { since: Date.now() - NUDGE_AFTER_MS, parks: [] } }
    expect((await late.turn(framed(PARKED), { agentId: S })).sent).toBe(true)

    const missed = await restable()
    missed.world.isStateBroken = true
    expect((await missed.turn(framed(PARKED), { agentId: S })).sent).toBe(true)
  })

  test('a request of the subagent that the model answers clears what it owed, and no one else\'s', async () => {
    const h = await restable()
    await h.turn(framed(PARKED), { agentId: S })
    h.world.owedAgents = { ...h.world.owedAgents, other: { since: 1, parks: [] } }
    h.world.owed = owedOf()
    await h.turn('A prompt.', { agentId: S, usage: null })
    expect(h.world.owedAgents?.[S]).toBeDefined()
    await h.turn('A prompt.', { agentId: 'other2' })
    expect(h.world.owedAgents?.[S]).toBeDefined()
    await h.turn('A prompt.', { agentId: S })
    expect(Object.keys(h.world.owedAgents ?? {})).toEqual(['other'])
    expect(h.world.owed).not.toBeNull()
  })

  test('a waiting subagent past the wait is sent a nudge, once a wait; a running one is left to its step', async () => {
    const h = await restable()
    const owed: AgentUnread = { since: Date.now() - NUDGE_AFTER_MS, parks: owedOf().parks }
    h.world.owedAgents = { [S]: owed }
    h.world.agents = [{ id: S, status: 'running', description: 'Run the plan' }]
    await h.tick()
    expect(h.world.sent).toEqual([])
    h.world.agents = [{ id: S, status: 'waiting', description: 'Run the plan' }]
    await h.tick()
    expect(h.world.sent).toEqual([{ to: { agentId: S }, text: nudgeText(owed.parks, NUDGE_AFTER_MS, true) }])
    expect(h.world.owedAgents?.[S]?.since).toBe(owed.since)
    expect(Date.now() - (h.world.owedAgents?.[S]?.nudgedAt ?? 0)).toBeLessThan(5_000)
    await h.tick()
    expect(h.world.sent).toHaveLength(1)
    expect(h.world.submitted).toEqual([])
  })

  test('a subagent stopped while its nudge is recorded is not sent it, which would resume it: main reads in its place', async () => {
    const h = await restable()
    h.world.owedAgents = { [S]: { since: Date.now() - NUDGE_AFTER_MS, parks: owedOf().parks } }
    h.world.agents = [{ id: S, status: 'waiting', description: 'Run the plan' }]
    let lists = 0
    h.world.onList = () => { if (++lists === 2) h.world.agents = [{ id: S, status: 'killed', description: 'Run the plan' }] }
    await h.tick()
    expect(h.world.sent).toEqual([])
    expect(h.world.submitted).toEqual([])
    await h.tick()
    expect(h.world.sent).toEqual([])
    expect(h.world.submitted[0]).toContain('ended (killed) before reading them')
  })

  test('main reads in the subagent\'s place once its run is over, or twice the wait has passed, the text copied from its rows', async () => {
    const over = await restable()
    const since = Date.now() - 60_000
    over.world.owedAgents = { [S]: { since, parks: owedOf().parks } }
    over.world.agents = [{ id: S, status: 'killed', description: 'Run the plan' }]
    await over.tick()
    expect(over.world.submitted).toEqual([mainReadsText(`Agent "Run the plan" (${S})`, 'ended (killed) before reading them', owedOf().parks, over.world.agentRows[S]!, `${S}@${since}`)])
    expect(over.world.submitted[0]).toContain('Waiting for the VMAF results.')
    expect(over.world.owedAgents).toBeNull()
    expect(over.world.sent).toEqual([])

    // The subagent's rows as `$.session.messages` gave them live: without the frame.
    const bare = await restable()
    bare.world.agentRows[S] = [answer(), user(PARKED)]
    bare.world.owedAgents = { [S]: { since, parks: owedOf().parks } }
    bare.world.agents = [{ id: S, status: 'killed', description: 'Run the plan' }]
    await bare.tick()
    expect(bare.world.submitted[0]).toContain('Waiting for the VMAF results.')

    const overdue = await restable()
    overdue.world.owedAgents = { [S]: { since: Date.now() - 2 * NUDGE_AFTER_MS, nudgedAt: Date.now() - 1_000, parks: owedOf().parks } }
    overdue.world.agents = [{ id: S, status: 'waiting', description: 'Run the plan' }]
    await overdue.tick()
    expect(overdue.world.submitted).toHaveLength(1)
    expect(overdue.world.submitted[0]).toContain('Waiting for the VMAF results.')
    expect(overdue.world.owedAgents).toBeNull()

    const gone = await restable()
    gone.world.owedAgents = { [S]: { since: Date.now(), parks: owedOf().parks } }
    delete gone.world.agentRows[S]
    await gone.tick()
    expect(gone.world.submitted[0]).toContain(`its text could not be read back from Agent ${S}'s conversation`)
    expect(gone.world.submitted[0]).toContain(output(TASK))
  })

  test('a read in main\'s place that does not enter, or a nudge not delivered, leaves the record for the next tick', async () => {
    const h = await restable()
    h.world.owedAgents = { [S]: { since: Date.now(), parks: owedOf().parks } }
    h.world.submitDrop = 'a hook refused it'
    await h.tick()
    expect(h.world.submitted).toHaveLength(1)
    expect(h.world.owedAgents?.[S]).toBeDefined()
    h.world.submitDrop = undefined
    await h.tick()
    expect(h.world.owedAgents).toBeNull()

    const refused = await restable()
    refused.world.owedAgents = { [S]: { since: Date.now() - NUDGE_AFTER_MS, parks: owedOf().parks } }
    refused.world.agents = [{ id: S, status: 'waiting', description: 'Run the plan' }]
    refused.world.isSendRefused = true
    await refused.tick()
    expect(refused.world.owedAgents?.[S]?.nudgedAt).toBeDefined()
    expect(refused.world.submitted).toEqual([])
  })

  test('a compaction of the subagent\'s loop keeps the parks it owes whole, under the frame', async () => {
    const h = await restable()
    const parkedRow = user(framed(PARKED), 'h2')
    const ridden = user('<system-reminder>Riding.</system-reminder>', 'h3')
    const summary = user('Summary.')
    h.world.owedAgents = { [S]: { since: Date.now(), parks: owedOf().parks } }
    expect((await h.compact({ messages: [handed(answer(), 'h1'), parkedRow, ridden], agentId: S }, [summary])).messages).toEqual([summary, parkedRow, ridden])
    expect((await h.compact({ messages: [handed(answer(), 'h1'), parkedRow, ridden], agentId: 'other' }, [summary])).messages).toEqual([summary])
  })

  test('main\'s nudge waiting on a busy main holds up no subagent\'s read, nor the next round; a read in flight is not sent twice', async () => {
    const h = await restable()
    const isNudge = (text: string) => text.startsWith('Reports of agents parked')
    const isRead = (text: string) => text.startsWith('Parked reports that a subagent never read')
    let release = () => {}
    const held = new Promise<void>((resolve) => { release = resolve })
    h.world.submitGate = (text) => (isNudge(text) ? new Promise<void>(() => {}) : text.includes('(a9third)') ? held : undefined)
    h.world.owed = { ...owedOf('a7main'), since: Date.now() - NUDGE_AFTER_MS }
    h.world.owedAgents = { [S]: { since: Date.now(), parks: owedOf().parks } }
    h.world.agents = [{ id: S, status: 'killed', description: 'Run the plan' }, { id: 'a8second', status: 'failed' }, { id: 'a9third', status: 'killed' }]
    await h.tick()
    expect(h.world.submitted.filter(isNudge)).toHaveLength(1)
    expect(h.world.submitted.filter(isRead)).toHaveLength(1)
    expect(h.world.waits[h.world.submitted.findIndex(isRead)]).toBe(false)
    expect(h.world.owedAgents).toBeNull()
    h.world.owedAgents = { a8second: { since: Date.now(), parks: owedOf('a1x', 'X.').parks }, a9third: { since: Date.now(), parks: owedOf('a2y', 'Y.').parks } }
    await h.tick()
    await h.tick()
    expect(h.world.submitted.filter(isNudge)).toHaveLength(1)
    expect(h.world.submitted.filter(isRead)).toHaveLength(3)
    expect(Object.keys(h.world.owedAgents ?? {})).toEqual(['a9third'])
    release()
    await h.flush()
    expect(h.world.owedAgents).toBeNull()
  })

  test('what main reads in a subagent\'s place becomes main\'s to read once it entered, cleared only by a request main\'s model answers; a park that rested meanwhile stays the subagent\'s', async () => {
    const h = await restable()
    const later = { taskId: 'a8later', label: 'An agent', print: fingerprint('Later.') }
    h.world.owedAgents = { [S]: { since: 5, parks: owedOf().parks } }
    h.world.agents = [{ id: S, status: 'waiting', description: 'Run the plan' }]
    h.world.onSubmit = () => {
      h.world.owedAgents = { [S]: { since: 5, parks: [...owedOf().parks, later] } }
      h.world.agentsVersion += 1
    }
    await h.tick()
    expect(h.world.owedAgents).toEqual({ [S]: { since: 5, parks: [later] } })
    expect(h.world.owed?.parks).toEqual(owedOf().parks.map((park) => ({ ...park, brought: `${S}@5` })))
    // Kept through a compaction, a row a plugin built after it (a Read with no model call) notwithstanding.
    const row = user(`The doperpowers plugin sent a message:\n${h.world.submitted[0]!}`, 'h2')
    const built = [calling('t1', 'h4'), results('t1', 'An image the human attached.', 'h5')]
    expect((await h.compact({ messages: [handed(answer(), 'h1'), row, ...built] }, [user('Summary.')])).messages).toEqual([user('Summary.'), row, ...built])
    await h.turn('Main\'s turn, cut short.', { usage: null })
    expect(h.world.owed).not.toBeNull()
    await h.turn('Main\'s turn.')
    expect(h.world.owed).toBeNull()
  })

  test('a read in main\'s place is withdrawn once the subagent read its record meanwhile, before the prompt is built or as it is admitted', async () => {
    const built = await restable()
    built.world.owedAgents = { [S]: { since: 5, parks: owedOf().parks } }
    built.world.agents = [{ id: S, status: 'killed' }]
    built.world.onList = () => { built.world.owedAgents = null }
    await built.tick()
    expect(built.world.submitted).toEqual([])

    const admitted = await restable()
    admitted.world.owedAgents = { [S]: { since: 5, parks: owedOf().parks } }
    admitted.world.agents = [{ id: S, status: 'killed' }]
    // Read, then a new park rested under a new record: the old prompt is not the new record's.
    const fresh = { [S]: { since: 6, parks: owedOf('a2new', 'New.').parks } }
    admitted.world.onSubmit = () => { admitted.world.owedAgents = fresh }
    await admitted.tick()
    expect(admitted.world.submitted).toHaveLength(1)
    expect(admitted.world.owed).toBeNull()
    expect(admitted.world.owedAgents).toEqual(fresh)
  })

  test('a shell\'s end seen as a turn starts, or in the rows a compaction folds away, retires it; a full window of rows rests nothing', async () => {
    const compacted = await restable()
    await compacted.compact({ messages: [answer(), ended(SHELL)], agentId: S }, [user('Summary.')])
    expect((await compacted.turn(framed(PARKED), { agentId: S })).sent).toBe(true)

    const woken = await restable()
    await woken.turn(ended(SHELL).text, { agentId: S })
    expect((await woken.turn(framed(PARKED), { agentId: S })).sent).toBe(true)

    const full = await restable()
    full.world.agentRows[S] = [...Array.from({ length: 4095 }, () => answer()), user(framed(PARKED))]
    expect((await full.turn(framed(PARKED), { agentId: S })).sent).toBe(true)
  })

  test('main given a framed text (pasted, never notified) runs its model', async () => {
    const h = harness()
    await h.start()
    h.world.agents = [{ id: TASK, status: 'running' }, { id: OTHER, status: 'running' }]
    h.world.rows = [answer(), user(framed(PARKED))]
    expect((await h.turn(framed(PARKED))).sent).toBe(true)
    expect(h.world.owed).toBeNull()
  })

  test('shellEnded reads a notice of the shell anywhere in the rows, and the agent\'s own stop of it', () => {
    expect(shellEnded([answer()], SHELL)).toBe(false)
    expect(shellEnded([ended(SHELL)], SHELL)).toBe(true)
    expect(shellEnded([ended('bother')], SHELL)).toBe(false)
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

  test('a park main took over from a subagent anchors on the prompt carrying its mark, once, apart from the notifications', async () => {
    const S = 'a5sub'
    const brought = (mark: string) => user(`The doperpowers plugin sent a message:\n${mainReadsText(`Agent "Run the plan" (${S})`, 'ended (killed) before reading them', owedOf().parks, [], mark)}`, `p${mark}`)
    const built = [calling('t1', 'h4'), results('t1', 'An image.', 'h5')]
    // S's own park, unread, and then main's read of S's child's in its place: the prompt names S, and must not stand for S's park.
    const own = user(notification(INTERIM_TEXT, 'S half done.', 'completed', S), 'h2')
    const rows = [handed(answer(), 'h1'), own, ...built, brought(`${S}@5`)]
    const owed: Unread = { since: 1, parks: [{ taskId: S, label: 'An agent', print: fingerprint('S half done.') }, { ...owedOf().parks[0]!, brought: `${S}@5` }] }
    expect(keepUnread(rows, [summary], owed)).toEqual([summary, ...rows.slice(1)])
    // An older read in main's place for the same child, read long ago, is not pulled back by a copies count.
    const older = [brought(`${S}@1`), handed(answer(), 'h6'), brought(`${S}@5`)]
    expect(keepUnread(older, [summary], { since: 1, parks: [{ ...owedOf().parks[0]!, copies: 2, brought: `${S}@5` }] })).toEqual([summary, older[2]])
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
