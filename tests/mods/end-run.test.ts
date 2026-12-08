import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { registerEndRun, resetEndRun, retiredNotice, RETIRED_NOTE } from '../../hooks/mods/end-run'
import { INTERIM_NOTE } from '../../hooks/mods/interim'

tier('user')

type Handler = ($: unknown, e: Record<string, unknown>, next: (e: Record<string, unknown>) => Promise<unknown>) => Promise<unknown>
type Registration = { event: string; matcher: Record<string, unknown>; handler: Handler }

function hooks() {
  const registered: Registration[] = []
  const on = ((event: string, matcher: Record<string, unknown>, handler: Handler) => {
    registered.push({ event, matcher, handler })
    return { catch: () => undefined }
  }) as unknown as On
  registerEndRun(on)
  return registered
}

const INTERIM = `${INTERIM_NOTE} It may resume on its own when that work completes or reports, and the same task-id notifies again if it does; the result below may be interim.`

const notice = (id: string, note = INTERIM) => `<task-notification>\n<task-id>${id}</task-id>\n<status>completed</status>\n<summary>Agent "x" is waiting on its own background work</summary>\n<note>${note}</note>\n<result>This agent's report was delivered to you as a message.</result>\n</task-notification>`

/** An engine whose TaskStop records what it was asked to stop; the hooks over it. */
function engine(status = 'waiting', refused = false) {
  const stops: string[] = []
  const $ = {
    agent: { list: async () => [{ id: 'a1', status }, { id: 'a2', status }] },
    tool: { call: async (input: { tool: string; task_id: string }) => { stops.push(input.task_id); return refused ? { deny: 'refused' } : { result: { message: 'stopped' }, text: 'stopped' } } },
    ui: { log: () => undefined },
  } as unknown as EngineInterface
  const registered = hooks()
  const of = (event: string) => registered.find((r) => r.event === event && (event !== 'tool.call' || r.matcher.tool === 'mcp__doperpowers__end_run'))!
  const endRun = (agentId?: string) => of('tool.call').handler($, { tool: 'mcp__doperpowers__end_run', tool_use_id: 'e', ...(agentId && { agentId }) }, async () => ({ deny: 'core' }))
  const turnEnds = (agentId: string) => of('turn.complete').handler($, { agentId, reason: 'answer' }, async () => ({ text: '' }))
  const submit = async (text: string) => {
    let entered: string | undefined
    await of('prompt.submit').handler($, { text, origin: { kind: 'task-notification' } }, async (e) => { entered = e.text as string; return { text: entered } })
    return entered
  }
  return { stops, endRun, turnEnds, submit }
}

describe('end_run', () => {
  test('stops the calling agent when its turn ends, not before, and only that agent', async () => {
    resetEndRun()
    const { stops, endRun, turnEnds } = engine()
    await endRun('a1')
    expect(stops).toEqual([])
    await turnEnds('a2')
    expect(stops).toEqual([])
    await turnEnds('a1')
    expect(stops).toEqual(['a1'])
    await turnEnds('a1')
    expect(stops).toEqual(['a1'])
  })

  test('stops nothing when the agent already ended or a message started a new turn', async () => {
    for (const status of ['completed', 'running']) {
      resetEndRun()
      const { stops, endRun, turnEnds } = engine(status)
      await endRun('a1')
      await turnEnds('a1')
      expect(stops).toEqual([])
    }
  })

  test('announces no retirement when the stop was refused', async () => {
    resetEndRun()
    const { endRun, turnEnds, submit } = engine('waiting', true)
    await endRun('a1')
    await turnEnds('a1')
    expect(await submit(notice('a1'))).toBe(notice('a1'))
  })

  test('refuses the main conversation', async () => {
    resetEndRun()
    const { stops, endRun } = engine()
    expect(await endRun()).toHaveProperty('deny')
    expect(stops).toEqual([])
  })

  test('rewrites a retired agent\'s interim note once, and no other notification', async () => {
    resetEndRun()
    const { endRun, turnEnds, submit } = engine()
    await endRun('a1')
    await turnEnds('a1')
    expect(await submit(notice('a2'))).toBe(notice('a2'))
    expect(await submit(notice('a1', 'This agent finished.'))).toBe(notice('a1', 'This agent finished.'))
    expect(await submit(notice('a1'))).toBe(notice('a1', RETIRED_NOTE))
    expect(await submit(notice('a1'))).toBe(notice('a1'))
  })
})

describe('retiredNotice', () => {
  test('reads only an engine-shaped notification of a retired task', async () => {
    expect(retiredNotice(`quoted ${notice('a1')}`, () => true)).toBeUndefined()
    expect(retiredNotice(notice('a1'), () => false)).toBeUndefined()
  })
})
