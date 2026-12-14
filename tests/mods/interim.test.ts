import { describe, expect, test, tier } from 'claude-code/testing'
import type { On } from 'claude-code'

import { INTERIM_NOTE, WAITING, endedTasks, heldContext, heldPrefix, hold, passes, readInterim, registerInterim, resetInterim, type Held } from '../../hooks/mods/interim'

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

describe('held texts', () => {
  test('keeps the newest few distinct texts, clipped', async () => {
    const store = new Map<string, Held>()
    for (const text of ['one', 'two', 'one', 'three', 'four']) hold(store, 'a1', '"A"', text)
    expect(store.get('a1')?.texts).toEqual(['one', 'three', 'four'])
    hold(store, 'a2', '"B"', 'x'.repeat(5000))
    expect(store.get('a2')?.texts[0]).toBe('x'.repeat(5000))
    hold(store, 'a3', '"C"', 'y'.repeat(30_000), undefined, '/t/a3.output')
    expect(store.get('a3')?.texts[0]).toBe(`${'y'.repeat(20_000)}… [clipped at 20000 of 30000 characters; the whole text is in the agent's transcript, /t/a3.output]`)
  })

  test('reads beside a prompt newest first, and heads a report', async () => {
    const store = new Map<string, Held>()
    hold(store, 'a1', '"A"', 'Waiting.')
    hold(store, 'a1', '"A"', 'Waiting for VMAF.', WORKTREE)
    expect(heldContext(store)).toContain(`- "A" (a1), working in ${WORKTREE}: "Waiting for VMAF."\n  earlier: "Waiting."`)
    expect(heldPrefix(store.get('a1'))).toBe('[While parked on its own background work, this agent also wrote (held back so it would not wake you):]\n"Waiting."\n"Waiting for VMAF."\n\n')
    expect(heldPrefix(undefined)).toBe('')
  })

  test('passes the pointer and the turn limit', async () => {
    expect(passes(POINTER)).toBe(true)
    expect(passes('NOTE: this agent stopped at its 200-turn limit before finishing. The text below is PARTIAL')).toBe(true)
    expect(passes('Waiting.')).toBe(false)
  })
})

describe('endedTasks', () => {
  test('reads terminal notifications in user text and in folded tool results, not monitor events', async () => {
    const ended = endedTasks([
      { role: 'user', content: '<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>\n</task-notification>' },
      { role: 'user', content: [{ type: 'tool_result', content: [{ type: 'text', text: 'out\n\n<system-reminder>\n<task-notification>\n<task-id>b2</task-id>\n<status>killed</status>\n</task-notification>\n</system-reminder>' }] }] },
      { role: 'user', content: [{ type: 'text', text: '<task-notification>\n<task-id>b3</task-id>\n<summary>Monitor event</summary>\n<event>tick</event>\n</task-notification>' }] },
      { role: 'user', content: '<task-notification>\n<task-id>b5</task-id>\n<status>stopped</status>\n<summary>Task "sleep 40" was stopped by main session</summary>\n</task-notification>' },
      { role: 'assistant', content: [{ type: 'text', text: '<task-notification>\n<task-id>b4</task-id>\n<status>completed</status>\n</task-notification>' }] },
    ])
    expect([...ended]).toEqual(['b1', 'b2', 'b5'])
  })
})

type Hook = { event: string; matcher: unknown; handler: (...args: unknown[]) => Promise<unknown> }
type Agent = { id: string; status: string; description?: string; parentId?: string }
type Report = { text: string; review?: string; warning?: string; consumed?: string }
type Submitted = { text?: string; drop?: string; context?: readonly string[] }

/**
 * The mod over a fake engine: the agents `$.agent.list()` names, each agent's
 * conversation, the clock, what `$.session.send` and `$.prompt.submit` were
 * given, and the hooks beneath (core answering with the text it was given).
 */
function harness({
  agents = [] as Agent[],
  conversations = {} as Record<string, unknown[]>,
  delivered = true,
  send = undefined as undefined | ((args: { to: unknown; text: string }) => Promise<unknown>),
  enter = async (text: string): Promise<Submitted> => ({ text }),
} = {}) {
  resetInterim()
  const hooks: Hook[] = []
  registerInterim(((event: string, matcher: unknown, handler: Hook['handler']) => {
    hooks.push({ event, matcher, handler })
  }) as unknown as On)
  let now = 0
  let tick: (() => void) | undefined
  const sent: { to: unknown; text: string }[] = []
  const submitted: string[] = []
  const $ = {
    agent: { list: async () => agents },
    session: {
      messages: async ({ agentId }: { agentId: string }) => conversations[agentId] ?? [],
      send: async (args: { to: unknown; text: string }) => (sent.push(args), send ? send(args) : delivered ? { isDelivered: true } : { isDelivered: false, reason: 'gone' }),
    },
    prompt: { submit: async ({ text }: { text: string }) => (submitted.push(text), enter(text)) },
    clock: { now: async () => now, every: (_ms: number, fn: () => void) => { tick = fn } },
    ui: { log: (line: string, options: { to: string }) => void logged.push([options.to, line]) },
  }
  const logged: [string, string][] = []
  const of = (event: string) => hooks.find((hook) => hook.event === event)!.handler
  const entered: Submitted[] = []
  const api = {
    hooks,
    agents,
    sent,
    submitted,
    entered,
    logged,
    start: () => of('session.start')($, {}, async (e: unknown) => e),
    turn: (agentId: string) => of('turn.start')($, { agentId, turnId: 't', text: '' }, async () => ({ turnId: 't' })),
    shell: (agentId: string, taskId: string) => of('tool.call')($, { tool: 'Bash', agentId, command: 'sleep 40', run_in_background: true }, async () => ({ result: { backgroundTaskId: taskId } })),
    report: (e: { agentId: string; parentAgentId?: string; text: string; copiedTo?: string[]; status?: string; subagentType?: string }, beneath = async (r: { text: string }): Promise<Report> => ({ text: r.text, review: 'off' })) =>
      of('agent.report')($, { status: 'completed', subagentType: 'general-purpose', provider: { plugin: 'engine', tier: 'core' }, ...e }, beneath) as Promise<Report>,
    submit: (text: string, extra: Record<string, unknown> = {}, beneath = async (e: Submitted): Promise<Submitted> => (entered.push(e), { text: e.text, ...(e.context && { context: e.context }) })) =>
      of('prompt.submit')($, { text, wait: false, origin: { kind: 'task-notification' }, ...extra }, beneath) as Promise<Submitted>,
    advance: async (ms: number) => {
      now += ms
      tick!()
      for (let i = 0; i < 50; i++) await Promise.resolve() // settle's own awaits
    },
  }
  return api
}

const isDrop = (s: Submitted) => typeof s.drop === 'string' && s.text === undefined
const ENDED = (task: string) => ({ role: 'user', content: `<task-notification>\n<task-id>${task}</task-id>\n<status>completed</status>\n</task-notification>` })

describe('agent.report', () => {
  test('takes the engine\'s placeholder from any parent, before the review', async () => {
    const h = harness()
    let isReviewed = false
    for (const parentAgentId of [undefined, 'a0']) {
      const r = await h.report({ agentId: 'b1', text: `${WAITING}\n`, ...(parentAgentId && { parentAgentId }) }, async (e) => (isReviewed = true, { text: e.text }))
      expect(typeof r.consumed).toBe('string')
    }
    expect(isReviewed).toBe(false)
  })

  test('passes an agent\'s own text to the main session: the notification\'s note decides there', async () => {
    const h = harness({ agents: [{ id: 'b1', status: 'running' }] })
    await h.shell('b1', 'bash1')
    expect(await h.report({ agentId: 'b1', text: 'PARKED' })).toEqual({ text: 'PARKED', review: 'off' })
  })

  test('takes a subagent parent\'s report from an agent whose shell still runs, and passes it once the shell ended', async () => {
    const conversations: Record<string, unknown[]> = {}
    const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running', description: 'leaf' }], conversations })
    await h.start()
    await h.shell('b1', 'bash1')
    expect(typeof (await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'PARKED' })).consumed).toBe('string')
    conversations.b1 = [ENDED('bash1')]
    expect(await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'FINAL' })).toEqual({ text: `${heldPrefix({ label: '"leaf"', texts: ['PARKED'] })}FINAL`, review: 'off' })
  })

  test('passes when nothing it started runs, its parent ended, others get a copy, the result passes as it came, or the contract is on', async () => {
    const h = harness({ agents: [{ id: 'a0', status: 'completed' }, { id: 'a9', status: 'running' }, { id: 'b1', status: 'running' }] })
    await h.start()
    expect((await h.report({ agentId: 'b1', parentAgentId: 'a9', text: 'no shell' })).consumed).toBeUndefined()
    await h.shell('b1', 'bash1')
    expect((await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'parent ended' })).consumed).toBeUndefined()
    expect((await h.report({ agentId: 'b1', parentAgentId: 'a9', text: 'copied', copiedTo: ['a8'] })).consumed).toBeUndefined()
    expect((await h.report({ agentId: 'b1', parentAgentId: 'a9', text: POINTER })).consumed).toBeUndefined()
    expect((await h.report({ agentId: 'b1', parentAgentId: 'a9', text: 'handed back' }, async (e) => ({ text: e.text, review: 'cleared' }))).consumed).toBeUndefined()
    expect((await h.report({ agentId: 'b1', parentAgentId: 'a9', text: 'taken' })).consumed).toBeDefined()
  })

  test('in auto mode takes a fork\'s text, which no hand-back contract covers, unless the review flagged or could not judge it', async () => {
    const h = harness({ agents: [{ id: 'a9', status: 'running' }, { id: 'b1', status: 'running', parentId: 'a9' }] })
    await h.start()
    await h.shell('b1', 'bash1')
    await h.shell('a9', 'parent-bash')
    const reviewed = (review: string) => async (e: { text: string }): Promise<Report> => ({ text: e.text, review })
    for (const review of ['cleared', 'none']) {
      expect((await h.report({ agentId: 'b1', parentAgentId: 'a9', subagentType: 'fork', text: `Waiting (${review}).` }, reviewed(review))).consumed).toBeDefined()
    }
    for (const review of ['flagged', 'refused', 'unavailable']) {
      expect((await h.report({ agentId: 'b1', parentAgentId: 'a9', subagentType: 'fork', text: `Waiting (${review}).` }, reviewed(review))).consumed).toBeUndefined()
    }
  })

  test('takes a fork\'s text only while its parent has other work to wait on, since a consume that leaves it none ends the parent', async () => {
    const agents: Agent[] = [{ id: 'a9', status: 'waiting' }, { id: 'b1', status: 'running', parentId: 'a9' }]
    const conversations: Record<string, unknown[]> = {}
    const h = harness({ agents, conversations })
    await h.start()
    await h.shell('b1', 'bash1')
    const fork = { agentId: 'b1', parentAgentId: 'a9', subagentType: 'fork', text: 'Waiting.' }
    expect((await h.report(fork)).consumed).toBeUndefined()
    const sibling: Agent = { id: 'b2', status: 'waiting', parentId: 'a9' }
    agents.push(sibling)
    expect((await h.report(fork)).consumed).toBeDefined()
    sibling.status = 'completed'
    await h.shell('a9', 'parent-bash')
    expect((await h.report(fork)).consumed).toBeDefined()
    conversations.a9 = [ENDED('parent-bash')]
    expect((await h.report(fork)).consumed).toBeUndefined()
  })

  test('takes nothing until settle runs: a module reloaded into a running session missed its start', async () => {
    const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running' }] })
    await h.shell('b1', 'bash1')
    expect((await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'PARKED' })).consumed).toBeUndefined()
  })

  test('a taken report whose agent waits is held, and heads its next report', async () => {
    const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running', description: 'leaf' }] })
    await h.start()
    await h.shell('b1', 'bash1')
    await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'PARKED' })
    h.agents[1]!.status = 'waiting'
    await h.advance(2000)
    expect(h.sent).toEqual([])
    h.agents[1]!.status = 'running'
    const next = await h.report({ agentId: 'b1', text: 'FINAL' })
    expect(next.text).toBe(`${heldPrefix({ label: '"leaf"', texts: ['PARKED'] })}FINAL`)
    expect((await h.report({ agentId: 'b1', text: 'again' })).text).toBe('again')
  })

  test('an agent that ran again since counts as parked; one still unsettled long after counts as ended', async () => {
    const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running' }] })
    await h.start()
    await h.shell('b1', 'bash1')
    await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'PARKED' })
    await h.advance(2000)
    expect(h.sent).toEqual([])
    await h.turn('b1')
    await h.advance(500)
    expect(h.sent).toEqual([])
    await h.shell('b1', 'bash2')
    await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'second' })
    await h.advance(31_000)
    expect(h.sent.length).toBe(1)
  })

  test('a later report carries a taken text still settling: the agent ran again, so that text was interim', async () => {
    const conversations: Record<string, unknown[]> = {}
    const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running', description: 'leaf' }], conversations })
    await h.start()
    await h.shell('b1', 'bash1')
    await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'FINAL-QUICK' })
    await h.turn('b1')
    conversations.b1 = [ENDED('bash1')]
    const later = await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'done' })
    expect(later.text).toBe(`${heldPrefix({ label: '"leaf"', texts: ['FINAL-QUICK'] })}done`)
    h.agents[1]!.status = 'completed'
    await h.advance(2000)
    expect(h.sent.length + h.submitted.length).toBe(0)
  })

  test('a failed or stopped run\'s report carries what was held', async () => {
    const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running', description: 'leaf' }] })
    await h.start()
    await h.shell('b1', 'bash1')
    await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'PARKED' })
    const stopped = await h.report({ agentId: 'b1', parentAgentId: 'a0', text: '', status: 'stopped' })
    expect(stopped.text).toBe(heldPrefix({ label: '"leaf"', texts: ['PARKED'] }))
  })

  test('a taken report whose agent ended is delivered to its parent, or to the main session when the parent is gone', async () => {
    for (const [parentStatus, delivered] of [['waiting', true], ['waiting', false], ['completed', true]] as const) {
      const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running', description: 'leaf' }], delivered })
      await h.start()
      await h.shell('b1', 'bash1')
      await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'FINAL' })
      h.agents[0]!.status = parentStatus
      h.agents[1]!.status = 'completed'
      await h.advance(1000)
      expect(h.sent.length + h.submitted.length).toBe(0)
      await h.advance(1000)
      const text = h.submitted[0] ?? h.sent[0]!.text
      expect(text).toContain('The report of agent "leaf" (b1, general-purpose), which has ended.')
      expect(text.endsWith('\n\nFINAL')).toBe(true)
      expect(h.sent.map((s) => s.to)).toEqual(parentStatus === 'waiting' ? [{ agentId: 'a0' }] : [])
      expect(h.submitted.length).toBe(parentStatus === 'waiting' && delivered ? 0 : 1)
    }
  })
})

describe('settling', () => {
  const taken = async (h: ReturnType<typeof harness>, id = 'b1') => {
    await h.shell(id, `bash-${id}`)
    await h.report({ agentId: id, parentAgentId: 'a0', text: `FINAL-${id}` })
  }

  test('a tick while a delivery is in flight skips, and a report passing meanwhile leaves the one being delivered alone', async () => {
    let release: (() => void) | undefined
    const h = harness({
      agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'completed' }, { id: 'b2', status: 'running' }],
      send: () => new Promise((resolve) => { release = () => resolve({ isDelivered: true }) }),
    })
    await h.start()
    await taken(h, 'b1')
    await taken(h, 'b2')
    await h.advance(2000) // b1's delivery starts and waits
    expect(h.sent.length).toBe(1)
    await h.advance(500) // skipped: the first settle is still in flight
    expect(h.sent.length).toBe(1)
    expect((await h.report({ agentId: 'b1', text: 'later' })).text).toBe('later')
    expect((await h.report({ agentId: 'b2', text: 'b2 later' })).text).toContain('FINAL-b2') // b2's pending text, carried
    release!()
    await h.advance(0)
    await h.advance(2000)
    expect(h.sent.map((s) => s.text.includes('FINAL-b1'))).toEqual([true])
  })

  test('a delivery that fails stays pending with what was held, and is tried again', async () => {
    let refusals = 2
    const h = harness({
      agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running', description: 'leaf' }],
      enter: async (text) => (refusals-- > 0 ? { drop: 'busy' } : { text }),
    })
    await h.start()
    await h.shell('b1', 'bash1')
    await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'PARKED' })
    h.agents[1]!.status = 'waiting'
    await h.advance(2000) // held
    h.agents[1]!.status = 'running'
    await h.report({ agentId: 'b1', parentAgentId: 'a0', text: 'FINAL' }) // its shell still looks live: taken
    h.agents[0]!.status = 'completed' // the parent is gone: the main session it is
    h.agents[1]!.status = 'completed'
    for (let i = 0; i < 3; i++) await h.advance(2000)
    expect(h.submitted.length).toBe(3)
    expect(h.submitted.every((t) => t.includes('"PARKED"') && t.endsWith('FINAL'))).toBe(true)
    await h.advance(2000)
    expect(h.submitted.length).toBe(3)
  })

  test('a delivery to the main session that keeps failing (a Stop stands) rides in with the next prompt that enters', async () => {
    const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running', description: 'leaf' }], enter: async () => ({ drop: 'a Stop stands' }) })
    await h.start()
    await taken(h)
    h.agents[0]!.status = 'completed'
    h.agents[1]!.status = 'completed'
    for (let i = 0; i < 25; i++) await h.advance(2000)
    expect(h.submitted.length).toBe(20)
    const entered = await h.submit('the person types', { origin: { kind: 'composer' } })
    expect(entered.context?.[0]).toContain('FINAL-b1')
  })

  test('a send to a living parent that keeps failing is given up in a transcript line carrying the whole report', async () => {
    const long = `${'z'.repeat(30_000)}-END`
    const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running', description: 'leaf' }], send: async () => { throw new Error('inbox closed') } })
    await h.start()
    await h.shell('b1', 'bash1')
    await h.report({ agentId: 'b1', parentAgentId: 'a0', text: long })
    h.agents[1]!.status = 'completed'
    for (let i = 0; i < 25; i++) await h.advance(2000)
    expect(h.sent.length).toBe(20)
    expect(h.submitted.length).toBe(0)
    expect(h.logged.some(([to, line]) => to === 'transcript' && line.endsWith(long))).toBe(true)
  })

  test('a text held for a subagent parent is not clipped', async () => {
    const long = `${'w'.repeat(30_000)}-END`
    const h = harness({ agents: [{ id: 'a0', status: 'waiting' }, { id: 'b1', status: 'running', description: 'leaf' }] })
    await h.start()
    await h.shell('b1', 'bash1')
    await h.report({ agentId: 'b1', parentAgentId: 'a0', text: long })
    h.agents[1]!.status = 'waiting'
    await h.advance(2000)
    expect((await h.report({ agentId: 'b1', text: 'FINAL' })).text).toContain(`"${long}"`)
  })
})

describe('prompt.submit', () => {
  test('holds an interim notification that would start a turn, and the next prompt carries its text', async () => {
    const h = harness()
    expect(isDrop(await h.submit(withWorktree(PARKED)))).toBe(true)
    expect(h.entered).toEqual([])
    const final = notification(FINAL_NOTE, 'FINAL')
    const entered = await h.submit(final)
    expect(entered.text).toBe(final)
    expect(entered.context?.[0]).toContain(`- "Execute C10 sessions plan" (${TASK}), working in ${WORKTREE}, transcript ${output(TASK)}: "Waiting for the VMAF results."`)
    expect((await h.submit('next', { origin: { kind: 'composer' } })).context).toBeUndefined()
  })

  test('the placeholder is held with nothing to carry; a mid-turn delivery, the pointer and the final pass', async () => {
    const h = harness()
    expect(isDrop(await h.submit(notification(INTERIM_TEXT)))).toBe(true)
    expect((await h.submit('hello', { origin: { kind: 'composer' } })).context).toBeUndefined()
    for (const [text, extra] of [[PARKED, { turnId: 't1' }], [notification(INTERIM_TEXT, POINTER), {}], [notification(FINAL_NOTE, 'FINAL'), {}]] as const) {
      expect(await h.submit(text, extra)).toEqual({ text })
    }
  })

  test('what a prompt dropped beneath carried waits for the next one; a slash command carries none', async () => {
    const h = harness()
    await h.submit(PARKED)
    expect(await h.submit('/compact', { origin: { kind: 'composer' }, command: { name: 'compact' } })).toEqual({ text: '/compact' })
    expect(await h.submit('refused', { origin: { kind: 'composer' } }, async () => ({ drop: 'no' }))).toEqual({ drop: 'no' })
    expect((await h.submit('hello', { origin: { kind: 'composer' } })).context?.[0]).toContain('Waiting for the VMAF results.')
  })
})
