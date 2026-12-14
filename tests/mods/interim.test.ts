import { describe, expect, test, tier } from 'claude-code/testing'
import type { On } from 'claude-code'

import { INTERIM_NOTE, WAITING, readInterim, registerInterim, resetInterim } from '../../hooks/mods/interim'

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

type Hook = { event: string; matcher: unknown; handler: (...args: unknown[]) => Promise<unknown> }
type Report = { text?: string; review?: string; consumed?: string }
type Submitted = { text?: string; drop?: string; context?: readonly string[] }

/** The mod over a fake engine: core answering each hook with what it was given. */
function harness() {
  resetInterim()
  const hooks: Hook[] = []
  registerInterim(((event: string, matcher: unknown, handler: Hook['handler']) => {
    hooks.push({ event, matcher, handler })
  }) as unknown as On)
  const of = (event: string) => hooks.find((hook) => hook.event === event)!.handler
  const entered: Submitted[] = []
  return {
    hooks,
    entered,
    report: (e: { agentId: string; parentAgentId?: string; text: string; subagentType?: string }) =>
      of('agent.report')({}, { status: 'completed', subagentType: 'general-purpose', provider: { plugin: 'engine', tier: 'core' }, ...e }, async (r: { text: string }): Promise<Report> => ({ text: r.text, review: 'off' })) as Promise<Report>,
    submit: (text: string, extra: Record<string, unknown> = {}, beneath = async (e: Submitted): Promise<Submitted> => (entered.push(e), { text: e.text, ...(e.context && { context: e.context }) })) =>
      of('prompt.submit')({}, { text, wait: false, origin: { kind: 'task-notification' }, ...extra }, beneath) as Promise<Submitted>,
  }
}

const isDrop = (s: Submitted) => typeof s.drop === 'string' && s.text === undefined

describe('agent.report', () => {
  test('takes the engine\'s placeholder from any parent', async () => {
    const h = harness()
    for (const parentAgentId of [undefined, 'a0']) {
      expect(typeof (await h.report({ agentId: 'b1', text: `${WAITING}\n`, ...(parentAgentId && { parentAgentId }) })).consumed).toBe('string')
    }
  })

  test('passes an agent\'s own text to any parent, a fork\'s too: it can be the agent\'s report', async () => {
    const h = harness()
    for (const e of [{ agentId: 'b1', text: 'Waiting.' }, { agentId: 'b1', parentAgentId: 'a0', text: 'Status: DONE.' }, { agentId: 'b2', parentAgentId: 'a0', subagentType: 'fork', text: 'Waiting.' }, { agentId: 'b3', subagentType: 'fork', text: WAITING }]) {
      expect(await h.report(e)).toEqual({ text: e.text, review: 'off' })
    }
  })
})

describe('prompt.submit', () => {
  test('holds a placeholder notification that would start a turn, and the next prompt carries its worktree', async () => {
    const h = harness()
    expect(isDrop(await h.submit(withWorktree(notification(INTERIM_TEXT))))).toBe(true)
    expect(h.entered).toEqual([])
    const final = notification(FINAL_NOTE, 'FINAL')
    const entered = await h.submit(final)
    expect(entered.text).toBe(final)
    expect(entered.context?.[0]).toContain(`- "Execute C10 sessions plan" (${TASK}), working in ${WORKTREE}, transcript ${output(TASK)}`)
    expect((await h.submit('next', { origin: { kind: 'composer' } })).context).toBeUndefined()
  })

  test('the placeholder without a worktree is held with nothing to carry; the agent\'s text, a mid-turn delivery, the pointer and the final pass', async () => {
    const h = harness()
    expect(isDrop(await h.submit(notification(INTERIM_TEXT)))).toBe(true)
    expect((await h.submit('hello', { origin: { kind: 'composer' } })).context).toBeUndefined()
    for (const [text, extra] of [[PARKED, {}], [withWorktree(PARKED), {}], [notification(INTERIM_TEXT), { turnId: 't1' }], [notification(INTERIM_TEXT, POINTER), {}], [notification(FINAL_NOTE, 'FINAL'), {}]] as const) {
      expect(await h.submit(text, extra)).toEqual({ text })
    }
  })

  test('what a prompt dropped beneath carried waits for the next one; a slash command carries none', async () => {
    const h = harness()
    await h.submit(withWorktree(notification(INTERIM_TEXT)))
    expect(await h.submit('/compact', { origin: { kind: 'composer' }, command: { name: 'compact' } })).toEqual({ text: '/compact' })
    expect(await h.submit('refused', { origin: { kind: 'composer' } }, async () => ({ drop: 'no' }))).toEqual({ drop: 'no' })
    expect((await h.submit('hello', { origin: { kind: 'composer' } })).context?.[0]).toContain(WORKTREE)
  })
})
