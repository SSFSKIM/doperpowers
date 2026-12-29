import { describe, expect, test, tier } from 'claude-code/testing'

import { movingRefusal, requestOver } from '../../hooks/mods/move'
import { PARKED } from '../../hooks/mods/move-gate'
import type { Plan, Revival } from '../../hooks/mods/move-gate'
import { NOT_REPORTED, SCRIPT_REQUESTS, ended, notRun } from '../../hooks/mods/move-rest'
import { loopOf, moving, owners, wordsOf, writeList } from '../../hooks/mods/move-state'
import { state } from '../../hooks/mods/bridge-state'
import { HOME, OP, SID, gateFile, markerFile, moveHarness } from './move-harness'

tier('user')

const REST = { to: 'bee', leaseMs: 60_000, limitMs: 30_000 }
const A = 'a000000000000000a'
const B = 'a000000000000000b'
const C = 'a000000000000000c'
const D = 'a000000000000000d'

describe('coming to rest', () => {
  test('a call not begun is answered as not run, one that runs goes on until the limit, a hand-over passes', async () => {
    const h = moveHarness()
    await h.start()
    await h.turn(undefined, 'go')
    const running = await h.call('Bash', { input: { command: 'sleep 60' } })
    const asked = await h.call('Bash', { begins: false })
    await h.op('move-rest', REST)
    expect(asked.outcome.result).toEqual({ deny: notRun('bee') })
    expect(running.outcome.result).toBeUndefined()
    expect((await h.call('Read')).outcome.result).toEqual({ deny: notRun('bee') })
    const hand = await h.call('SubagentHandback', { agentId: A })
    expect(hand.isRunning()).toBe(true)
    await hand.end()
    await h.pass(20_000)
    const asks = await h.op('move-state')
    expect(asks.result?.waitsFor).toMatchObject([{ id: 'main', calls: [{ what: 'sleep 60', begun: true, since: expect.any(Number) }] }])
    expect(running.outcome.result).toBeUndefined()
    await h.pass(12_000)
    expect(running.outcome.result).toEqual({ deny: ended('bee') })
  })

  test('a call the model makes in an agent the plugin started is held as any other; the plugin\'s own is not', async () => {
    const h = moveHarness()
    await h.start()
    await h.turn(A, 'work')
    const long = await h.call('Bash', { agentId: A, origin: 'sminos', input: { command: 'make' } })
    expect((await h.op('move-rest', { ...REST, limitMs: 5_000 })).result?.waitsFor).toMatchObject([{ id: A }])
    expect((await h.call('Bash', { agentId: A, origin: 'sminos' })).outcome.result).toEqual({ deny: notRun('bee') })
    expect((await h.call('Bash', { agentId: A, origin: 'sminos', id: 'toolu_plugin_agent_1' })).isRunning()).toBe(true)
    await h.pass(7_000)
    expect(long.outcome.result).toEqual({ deny: ended('bee') })
  })

  test('each loop holds before its next request, and every one of them is what rest means', async () => {
    const h = moveHarness()
    await h.start()
    const first = await h.op('move-rest', REST)
    expect(first.result?.isAtRest).toBe(true)
    await h.op('move-release')
    await h.turn(A, 'work')
    expect(h.requests).toEqual([A])
    const busy = await h.op('move-rest', REST)
    expect(busy.result?.isAtRest).toBe(false)
    expect(busy.result?.waitsFor).toMatchObject([{ id: A, state: 'request' }])
    h.answers.set(A, 'done')
    await h.pass(200)
    await h.turn(A, 'more')
    await h.turn(undefined, 'go')
    expect(h.requests).toEqual([A])
    const rest = await h.op('move-state')
    expect(rest.result?.isAtRest).toBe(true)
    expect((rest.result?.loops as { id: string; state: string }[]).map((l) => [l.id, l.state])).toEqual([['main', 'held'], [A, 'held']])
    await h.op('move-release')
    await h.settle()
    expect(h.requests.sort()).toEqual([A, A, 'main'].sort())
  })

  test('a hold nobody renews lets go, a sealed one stands', async () => {
    const h = moveHarness()
    await h.start()
    await h.op('move-rest', { ...REST, leaseMs: 5_000 })
    await h.turn(undefined, 'go')
    await h.pass(4_000)
    await h.op('move-state')
    await h.pass(4_000)
    expect(h.requests).toEqual([])
    const sealed = await h.op('move-state', { sealMs: 30_000 })
    expect(sealed.result?.sealedUntil).toBe(h.now() + 30_000)
    await h.pass(20_000)
    expect(h.requests).toEqual([])
    await h.pass(12_000)
    expect(h.requests).toEqual(['main'])
    expect((await h.op('move-state')).code).toBe('not-held')
  })

  test('main that a module loaded again never saw is idle once its own record says so', async () => {
    const h = moveHarness()
    await h.start()
    state.isTurnUnknown = true
    const main = async (body = {}) => ((await h.op('move-state', body)).result?.loops as { id: string; state: string }[]).find((l) => l.id === 'main')?.state
    await h.op('move-rest', REST)
    expect(await main()).toBe('unknown')
    expect((await h.op('move-state')).result?.isAtRest).toBe(false)
    expect(await main({ mainOver: true })).toBe('idle')
    expect((await h.op('move-state', { mainOver: true, sealMs: 1_000 })).result?.isAtRest).toBe(true)
    expect(await main()).toBe('unknown')
    expect(state.isTurnUnknown).toBe(true)
    await h.turn(undefined, 'go')
    expect(await main({ mainOver: true })).toBe('held')
    state.isTurnUnknown = false
  })

  test('a renewal that comes to it only as it is let go holds nothing', async () => {
    const h = moveHarness()
    await h.start()
    await h.op('move-rest', REST)
    const late = h.op('move-rest', REST)
    expect((await h.op('move-release')).ok).toBe(true)
    expect((await late).code).toBe('not-held')
    await h.turn(undefined, 'go')
    expect(h.requests).toEqual(['main'])
    expect((await h.op('move-rest', REST)).ok).toBe(true)
  })

  test('a loop is at rest from the row that holds its last result, however long the engine makes up its next request', async () => {
    const h = moveHarness()
    h.preparing.set('main', 60_000)
    await h.start()
    await h.turn(undefined, 'go')
    expect((await h.op('move-rest', REST)).result).toMatchObject({ isAtRest: true, loops: [{ id: 'main', state: 'held' }] })
    await h.op('move-release')
    await h.pass(61_000)
    expect(h.requests).toEqual(['main'])
    const row = (door: string, ...content: unknown[]) => h.raise('session.append', { door, uuid: 'r', origin: { kind: 'engine' }, message: { type: 'user', content } }, () => ({ uuid: 'r' }))
    await row('response', { type: 'tool_use', id: 'one' }, { type: 'tool_use', id: 'two' })
    await row('tool-result', { type: 'tool_result', tool_use_id: 'one', content: 'ok' })
    requestOver(undefined)
    const at = async () => (await h.op('move-rest', REST)).result as { isAtRest: boolean; waitsFor: unknown }
    expect(await at()).toMatchObject({ isAtRest: false, waitsFor: [{ id: 'main', state: 'turn' }] })
    await row('tool-result', { type: 'tool_result', tool_use_id: 'two', content: 'ok' })
    expect((await at()).isAtRest).toBe(true)
    // What the engine puts in on the way changes nothing, but for a compaction, which is waited for.
    await row('delivery', { type: 'text', text: 'a reminder' })
    expect((await at()).isAtRest).toBe(true)
    // What it was owed counts as read once the row that brought it is on disk, whatever that came by.
    await h.op('move-release')
    await h.raise('session.send', { to: A, text: 'hello' }, () => ({ isDelivered: true }))
    await h.raise('session.append', { door: 'attachment', uuid: 'late', agentId: A, origin: { kind: 'engine' }, message: { type: 'user', content: [{ type: 'text', text: 'hello' }] } }, () => ({ uuid: 'late' }))
    expect(loopOf(A)).toMatchObject({ owed: [], lastRow: 'late' })
    // A compaction on the way is waited for, and after it the next request, since the summary may not be on disk.
    let end: (r: unknown) => void = () => undefined
    const compacted = h.raise('session.compact', { trigger: 'auto' }, () => new Promise((resolve) => (end = resolve)))
    await h.settle()
    expect(await at()).toMatchObject({ isAtRest: false, waitsFor: [{ id: 'main', state: 'compacting' }] })
    end({})
    await compacted
    expect(await at()).toMatchObject({ isAtRest: false, waitsFor: [{ id: 'main', state: 'turn' }] })
  })

  test('an agent that hands its report over is waited for until that is owed to the one it is for', async () => {
    const h = moveHarness()
    await h.start()
    await h.turn(A, 'work')
    const row = (door: string, ...content: unknown[]) => h.raise('session.append', { door, uuid: 'r', agentId: A, origin: { kind: 'engine' }, message: { type: 'user', content } }, () => ({ uuid: 'r' }))
    await row('response', { type: 'tool_use', id: 'one', name: 'SubagentHandback' })
    requestOver(A)
    await row('tool-result', { type: 'tool_result', tool_use_id: 'one', content: 'ok' })
    const at = async () => (await h.op('move-rest', REST)).result
    const busy = { isAtRest: false, waitsFor: [{ id: A, state: 'turn' }] }
    expect(await at()).toMatchObject(busy)
    h.listed.set(A, { id: A, status: 'completed' })
    await h.raise('turn.complete', { turnId: loopOf(A).turnId, agentId: A, reason: 'answer' }, () => ({}))
    expect(await at()).toMatchObject({ isAtRest: false })
    let reviewed: (r: unknown) => void = () => undefined
    const said = h.raise('agent.report', { agentId: A, status: 'completed' }, () => new Promise((resolve) => (reviewed = resolve)))
    await h.settle()
    await h.pass(70_000, 5_000)
    expect(await at()).toMatchObject({ isAtRest: false })
    reviewed({ text: 'A is done' })
    await said
    expect(await at()).toMatchObject({ isAtRest: true, unread: [{ loop: 'main', kind: 'report', text: 'A is done' }] })
    // A run that reports to nobody is not waited for for ever.
    loopOf(A).phase = 'turn'
    await h.raise('turn.complete', { turnId: loopOf(A).turnId, agentId: A, reason: 'answer' }, () => ({}))
    expect(await at()).toMatchObject({ isAtRest: false })
    await h.pass(50_000, 5_000)
    // Another turn of it has its own time.
    await h.raise('turn.start', { turnId: 'later', agentId: A, text: '' }, () => ({}))
    await h.raise('turn.complete', { turnId: 'later', agentId: A, reason: 'answer' }, () => ({}))
    await h.pass(20_000, 5_000)
    expect(await at()).toMatchObject({ isAtRest: false })
    await h.pass(41_000, 5_000)
    expect(await at()).toMatchObject({ isAtRest: true })
  })

  test('a script a call left open is waited for: its loop may ask for the rest of it, and no more', async () => {
    const EXEC = 'mcp__astra-code__exec'
    const WAIT = 'mcp__astra-code__wait'
    const open = { text: 'Script running with cell ID C-1\nWall time 31.0 seconds\nOutput:\n' }
    const over = { text: 'Script completed\nWall time 0.0 seconds\nOutput:\nthe tests passed' }
    const h = moveHarness()
    await h.start()
    await h.turn(A, 'work')
    requestOver(A)
    // Its command ends in the hold, and the call answers without what it printed.
    const exec = await h.call(EXEC, { agentId: A })
    const before = h.requests.length
    expect((await h.op('move-rest', { ...REST, limitMs: 600_000 })).result?.waitsFor).toMatchObject([{ id: A, state: 'calls' }])
    await exec.end(open)
    const state = async () => (await h.op('move-state')).result as { isAtRest: boolean; loops: { id: string; scripts?: string[] }[] }
    expect((await state()).isAtRest).toBe(false)
    await h.step(A)
    expect(h.requests.length).toBe(before + 1)
    // Nothing else begins; the rest of the script is brought.
    expect((await h.call('Read', { agentId: A })).outcome.result).toEqual({ deny: notRun('bee') })
    expect((await h.call(EXEC, { agentId: A })).outcome.result).toEqual({ deny: notRun('bee') })
    const wait = await h.call(WAIT, { agentId: A, input: { cell_id: 'C-1' } })
    expect(wait.isRunning()).toBe(true)
    await wait.end(over)
    expect(wait.outcome.result).toEqual(over)
    await h.step(A)
    expect(h.requests.length).toBe(before + 1)
    expect((await h.call(WAIT, { agentId: A, input: { cell_id: 'C-1' } })).outcome.result).toEqual({ deny: notRun('bee') })
    const rest = await state()
    expect(rest.isAtRest).toBe(true)
    expect(rest.loops.flatMap((l) => l.scripts ?? [])).toEqual([])
  })

  test('a loop that never asks for the rest of its script is held after a few requests, and the script is named', async () => {
    const h = moveHarness()
    await h.start()
    await h.turn(A, 'work')
    requestOver(A)
    const exec = await h.call('mcp__astra-code__exec', { agentId: A })
    await h.op('move-rest', { ...REST, leaseMs: 600_000, limitMs: 600_000 })
    await exec.end({ text: 'Script running with cell ID C-1\n' })
    const before = h.requests.length
    for (let i = 0; i < SCRIPT_REQUESTS + 2; i++) {
      await h.step(A)
    }
    expect(h.requests.length - before).toBe(SCRIPT_REQUESTS)
    const rest = await h.op('move-state')
    expect(rest.result?.isAtRest).toBe(true)
    expect(rest.result?.loops).toMatchObject([{ id: 'main' }, { id: A, scripts: ['C-1'] }])
    // The code tool ends an agent's scripts with its run.
    await h.op('move-release')
    h.answers.set(A, 'done')
    await h.pass(200)
    expect(loopOf(A).scripts.size).toBe(0)
  })

  test("main's script outlives its turn, unless that was cut short", async () => {
    const h = moveHarness()
    await h.start()
    for (const isAborted of [false, true]) {
      await h.turn(undefined, 'go')
      requestOver(undefined)
      const exec = await h.call('mcp__astra-code__exec')
      await exec.end({ text: 'Script running with cell ID C-1\n' })
      await h.raise('turn.complete', { turnId: loopOf(undefined).turnId as string, isAborted }, () => ({ text: '' }))
      expect([...loopOf(undefined).scripts]).toEqual(isAborted ? [] : ['C-1'])
    }
  })

  test('whose a command is outlives a module loaded again: the end of one a script started is owed to its loop', async () => {
    const one = moveHarness()
    await one.start()
    await one.turn(A, 'work')
    requestOver(A)
    const nested = await one.call('Bash', { agentId: A, origin: 'astra-code', id: 'toolu_plugin_agent_1', input: { command: 'make' } })
    await nested.end({ text: 'Command running in background with ID: b77.', result: { backgroundTaskId: 'b77' } })
    await one.settle()
    owners.clear()
    const two = moveHarness({ state: one.state, files: Object.fromEntries(one.files) })
    await two.turn(A, 'more')
    await two.append('queue', '<task-notification>\n<task-id>b77</task-id>\n<status>completed</status>\n</task-notification>')
    const rest = await two.op('move-rest', REST)
    expect(rest.result?.unread).toMatchObject([{ loop: A, kind: 'notice', from: 'b77' }])
    expect(rest.result?.owners).toEqual({ b77: A })
  })

  test('a loop that is owed something is waited for up to its next request, which may take it in', async () => {
    const h = moveHarness()
    h.preparing.set(A, 20_000)
    await h.start()
    await h.op('move-rest', REST)
    await h.turn(A, 'work')
    expect((await h.op('move-state')).result?.isAtRest).toBe(true)
    await h.raise('session.send', { to: A, text: 'hello' }, () => ({ isDelivered: true }))
    expect((await h.op('move-state')).result?.isAtRest).toBe(false)
    await h.pass(21_000)
    expect((await h.op('move-state')).result).toMatchObject({ isAtRest: true, unread: [{ loop: A, text: 'hello' }] })
  })

  test('what a held loop is given makes it take no step: it is named as unread until a row brings it', async () => {
    const h = moveHarness()
    await h.start()
    await h.op('move-rest', REST)
    await h.turn(A, 'work')
    await h.raise('agent.report', { agentId: B, parentAgentId: A, status: 'completed' }, () => ({ text: 'B is done' }))
    await h.pass(5_000)
    expect((await h.op('move-state')).result).toMatchObject({ isAtRest: true, unread: [{ loop: A, kind: 'report', text: 'B is done', from: B }] })
    await h.append('delivery', `<agent-message from="${B}">B is done</agent-message>`, A)
    expect((await h.op('move-state')).result?.unread).toEqual([])
    expect(h.requests).toEqual([])
    await h.op('move-release')
    await h.settle()
    expect(h.requests).toEqual([A])
  })

  test('a monitor that goes on speaking keeps no loop from its rest: the last of what it said is told as unread', async () => {
    const h = moveHarness()
    await h.start()
    const watch = await h.call('Monitor')
    await watch.end({ text: 'watching', result: { taskId: 'm1' } })
    await h.turn(undefined, 'go')
    h.answers.set('main', 'a step')
    await h.op('move-rest', REST)
    await h.pass(200)
    await h.turn(undefined, 'again')
    const before = h.requests.length
    const notice = (body: string) => h.append('queue', `<task-notification>\n<task-id>m1</task-id>\n${body}\n</task-notification>`)
    for (let i = 1; i <= 9; i++) {
      await notice(`<summary>Monitor event: "ticker"</summary>\n<event>tick ${i}</event>`)
      await h.pass(1_000)
    }
    const at = (await h.op('move-state')).result as { isAtRest: boolean; unread: { text: string }[] }
    expect(h.requests.length).toBe(before)
    expect(at.isAtRest).toBe(true)
    expect(at.unread.map((u) => /tick \d/.exec(u.text)?.[0])).toEqual(['tick 5', 'tick 6', 'tick 7', 'tick 8', 'tick 9'])
    await notice('<status>completed</status>\n<summary>Monitor "ticker" ended</summary>')
    expect((await h.op('move-state')).result?.unread).toMatchObject([{}, {}, {}, {}, {}, { kind: 'notice' }])
    expect(h.requests.length).toBe(before)
  })

  test('the seal answers with what the session has scheduled, but the project\'s own', async () => {
    const h = moveHarness()
    h.crons.push({ id: 'a', prompt: 'remind', nextFireAt: 5 }, { id: 'b', prompt: 'all', recurring: true, durable: true, nextFireAt: 6 })
    await h.start()
    await h.op('move-rest', REST)
    expect((await h.op('move-state', { sealMs: 1_000 })).result?.scheduled).toEqual([{ id: 'a', prompt: 'remind', isRecurring: false, at: 5 }])
  })

  test('a call that was answered never runs afterwards, whatever becomes of the move', async () => {
    const h = moveHarness()
    await h.start()
    await h.turn(undefined, 'go')
    let run: () => Promise<Record<string, unknown>> = async () => ({})
    let isRun = false
    const e = { tool: 'Bash', tool_use_id: 'toolu_01late', command: 'rm x' }
    let end: (r: unknown) => void = () => undefined
    const said = h.raise('tool.call', e, async () => {
      run = () => h.raise('tool.run', e, () => ((isRun = true), { text: 'ran' }))
      return new Promise((resolve) => (end = resolve))
    })
    await h.settle()
    await h.op('move-rest', REST)
    expect(await said).toEqual({ deny: notRun('bee') })
    await h.op('move-release')
    expect(await run()).toEqual({ deny: notRun('bee') })
    expect(isRun).toBe(false)
    end({ text: '' })
    await h.settle()
    // Another call of that id is none of its business.
    expect(await run()).toEqual({ text: 'ran' })
  })

  test('no number of a monitor\'s events pushes out what somebody waits for, nor does one stand for its end', async () => {
    const h = moveHarness()
    await h.start()
    const watch = await h.call('Monitor')
    await watch.end({ text: 'watching', result: { taskId: 'm1' } })
    await h.raise('agent.report', { agentId: A, status: 'completed' }, () => ({ text: 'A is done' }))
    const notice = (body: string) => `<task-notification>\n<task-id>m1</task-id>\n${body}\n</task-notification>`
    for (let i = 1; i <= 250; i++) {
      await h.append('queue', notice(`<event>tick ${i}</event>`))
    }
    await h.append('queue', notice('<status>completed</status>'))
    expect(loopOf(undefined).owed.map((o) => o.kind)).toEqual(['report', 'event', 'event', 'event', 'event', 'event', 'notice'])
    for (let i = 1; i <= 9; i++) {
      await h.append('prompt', notice(`<event>tick ${i}</event>`))
    }
    expect(loopOf(undefined).owed.map((o) => o.kind)).toEqual(['report', 'notice'])
  })

  test('of two writers of a list at once the later one\'s stands', async () => {
    const files = new Map<string, string>()
    const waits: (() => void)[] = []
    const fs = {
      write: async (path: string, text: string) => {
        if (waits.length === 0) {
          await new Promise<void>((resolve) => waits.push(resolve))
        }
        files.set(path, text)
      },
      rename: async (from: string, to: string) => void files.set(to, files.get(from) as string),
    }
    const list = ['one']
    const first = writeList({ fs } as never, '/x', list)
    await Promise.resolve()
    await Promise.resolve()
    await Promise.resolve()
    list.push('two')
    const second = writeList({ fs } as never, '/x', list)
    let isSecond = false
    void second.then(() => (isSecond = true))
    for (let i = 0; i < 20; i++) {
      await Promise.resolve()
    }
    expect(isSecond).toBe(false)
    waits[0]?.()
    await first
    await second
    expect(files.get('/x')).toBe('["one","two"]')
  })

  test('what a loop is owed goes by the row that brings it: one for one, and never by its own answer', async () => {
    const h = moveHarness()
    await h.start()
    for (const text of ['yes', 'yes', 'and then?']) {
      await h.submit(text)
    }
    const owed = async () => ((await h.op('move-rest', { ...REST, limitMs: 0 })).result?.unread as { text: string }[]).map((u) => u.text)
    await h.append('response', 'yes, and then? I will')
    await h.append('prompt', 'yes, but look at this')
    expect(await owed()).toEqual(['yes', 'yes', 'and then?'])
    await h.append('prompt', 'yes')
    expect(await owed()).toEqual(['yes', 'and then?'])
    await h.submit('')
    await h.submit('  a picture of it\n  and this ')
    await h.append('prompt', '  a picture of it\n  and this ')
    await h.append('tool-result', 'and then?')
    await h.append('attachment', '<system-reminder>\nas they said: and then?</system-reminder>')
    expect(await owed()).toEqual(['yes', 'and then?'])
    await h.append('attachment', '<system-reminder>\nThe user sent a new message while you were working:\nand then?\n</system-reminder>')
    expect(await owed()).toEqual(['yes'])
  })

  test("calls run to the mover's limit, but not past what a held subagent stands", async () => {
    const h = moveHarness({ env: { CLAUDE_ASYNC_AGENT_STALL_TIMEOUT_MS: '300000' } })
    await h.start()
    await h.turn(undefined, 'go')
    const long = await h.call('Bash', { input: { command: 'make' } })
    const asked = await h.op('move-rest', { ...REST, leaseMs: 600_000, limitMs: 3_600_000 })
    expect(asked.result?.limitAt).toBe(h.now() + 3_600_000)
    await h.pass(240_000, 1_000)
    expect(long.outcome.result).toBeUndefined()
    await h.turn(A, 'work')
    expect((await h.op('move-state')).result?.limitAt).toBe(h.now() + 180_000)
    await h.pass(182_000, 1_000)
    expect(long.outcome.result).toEqual({ deny: ended('bee') })
  })

  test('a report is read where it is carried, not where its agent is listed', async () => {
    const h = moveHarness()
    await h.start()
    await h.raise('agent.report', { agentId: A, status: 'completed' }, () => ({ text: '\nall is done\nand so on' }))
    const owed = async () => ((await h.op('move-rest', { ...REST, limitMs: 0 })).result?.unread as { text: string }[]).length
    const result = (text: string) => h.raise('session.append', { door: 'tool-result', message: { type: 'user', content: [{ type: 'tool_result', content: [{ type: 'text', text }] }] }, uuid: 'r', origin: { kind: 'engine' } }, () => ({ uuid: 'r' }))
    await result(`agents: ${A} running`)
    expect(await owed()).toBe(1)
    await result('  all is done')
    await result(`all is done\nbut not the rest\nagentId: ${A}`)
    expect(await owed()).toBe(1)
    await result(`all is done\nand so on\nagentId: ${A}`)
    expect(await owed()).toBe(0)
  })

  test('a hold that begins while what was caught is being given takes over what is left, and no more', async () => {
    const h = moveHarness({ drops: ['two'] })
    await h.start()
    await h.op('move-rest', REST)
    await h.submit('one', 'remote')
    await h.submit('two', 'remote')
    await h.op('move-release')
    await h.pass(500)
    await h.op('move-rest', { ...REST, limitMs: 0 })
    expect(((await h.op('move-state')).result?.caught as { text: string }[]).map((c) => c.text)).toEqual(['two'])
    expect(h.files.get(`${HOME}/moves/${OP}/rest/caught.json`)).not.toContain('one')
    await h.op('move-release')
    await h.pass(40_000, 1_000)
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['one', 'two', 'two'])
  })

  test('where no process can be started to wait on, the hold is let go rather than outlasted', async () => {
    const h = moveHarness({ noProcess: true })
    await h.start()
    await h.op('move-rest', REST)
    await h.turn(undefined, 'go')
    expect(h.requests).toEqual(['main'])
    expect((await h.op('move-state')).code).toBe('not-held')
  })

  test('under a seal, where no process can be started to wait on, the turn ends rather than the hold', async () => {
    const h = moveHarness({ noProcess: true })
    await h.start()
    await h.op('move-rest', REST)
    await h.op('move-state', { sealMs: 60_000 })
    await h.turn(undefined, 'go')
    expect(h.requests).toEqual([])
    expect(h.rows.at(-1)?.text).toContain('being moved to bee')
    expect((await h.op('move-state')).ok).toBe(true)
  })

  test('a mover that finds the last rows unwritten has the conversation drawn', async () => {
    const h = moveHarness()
    await h.start()
    await h.op('move-rest', REST)
    await h.op('move-state')
    expect(h.logs).toEqual([])
    await h.op('move-state', { unwritten: true })
    expect(h.logs).toEqual(['sminos: this session is being moved to bee, and is held until then.'])
  })

  test('another session taken up in the process brings nothing of the last one', async () => {
    const h = moveHarness()
    await h.start()
    await h.submit('for the first')
    await h.append('prompt', 'a row')
    await h.op('move-rest', REST)
    await h.submit('caught for the first', 'remote')
    await h.switchTo('5b000002-0000-4000-8000-00000000005b')
    expect((await h.op('move-state')).code).toBe('not-held')
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
    expect(h.files.get(`${HOME}/moves/${OP}/rest/caught.json`)).toContain('caught for the first')
    const now = await h.op('move-rest', REST)
    expect(now.result).toMatchObject({ isAtRest: true, unread: [] })
    expect((now.result?.loops as { lastRow?: string }[])[0]?.lastRow).toBeUndefined()
  })

  test('what reaches the engine is dropped, kept on disk, and given once the session goes on, again where it is dropped', async () => {
    const h = moveHarness({ drops: ['from the phone'] })
    await h.start()
    await h.op('move-rest', REST)
    expect((await h.submit('from the phone', 'remote')).drop).toContain('bee')
    expect((await h.submit('typed here')).drop).toContain('bee')
    expect((await h.submit('<task-notification>x', 'task-notification')).drop).toBeUndefined()
    expect(await h.raise('session.receive', { text: 'a peer writes', origin: { kind: 'peer' } }, () => ({}))).toEqual({ consumed: 'the session is being moved' })
    await h.raise('agent.report', { agentId: A, status: 'completed' }, () => ({ text: 'A is done' }))
    expect(await h.raise('session.receive', { text: `<agent-message from="${A}">A is done`, origin: { kind: 'peer' } }, () => ({ isTaken: true }))).toEqual({ isTaken: true })
    const kept = JSON.parse(h.files.get(`${HOME}/moves/${OP}/rest/caught.json`) as string) as { text: string }[]
    expect(kept.map((c) => c.text)).toEqual(['from the phone', 'a peer writes'])
    expect(((await h.op('move-state')).result?.caught as { text: string }[]).map((c) => c.text)).toEqual(['from the phone', 'a peer writes'])
    await h.op('move-release')
    expect(h.files.has(`${HOME}/moves/${OP}/rest/caught.json`)).toBe(true)
    await h.pass(2_500)
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['from the phone', 'from the phone', 'a peer writes'])
    expect(h.files.has(`${HOME}/moves/${OP}/rest/caught.json`)).toBe(false)
  })

  test('what is caught as the hold is let go is given, not lost', async () => {
    const h = moveHarness()
    await h.start()
    await h.op('move-rest', REST)
    const peer = h.raise('session.receive', { text: 'a peer writes', origin: { kind: 'peer' } }, () => ({ isTaken: true }))
    const phone = h.submit('from the phone', 'remote')
    await h.op('move-release')
    expect((await peer).consumed).toBeDefined()
    expect((await phone).drop).toContain('did not reach it here')
    await h.pass(3_000)
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['a peer writes', 'from the phone'])
  })

  test('a call a hook answers has begun, and is waited for; one that is put to the person has not, begun before the hold or in it', async () => {
    const h = moveHarness()
    await h.start()
    await h.turn(undefined, 'go')
    const ASK = 'mcp__sminos__AskUserQuestion'
    const put = (id: string) => h.raise('tool.check', { tool: 'mcp__x__send', input: {}, tool_use_id: id }, () => ({ decision: 'ask' }))
    const sheet = await h.call(ASK, { begins: false })
    const before = await h.call('mcp__x__send', { begins: false, id: 'toolu_01a' })
    const during = await h.call('mcp__x__send', { begins: false, id: 'toolu_01b' })
    await put('toolu_01a')
    await h.op('move-rest', REST)
    expect(sheet.outcome.result).toBeUndefined()
    expect(before.outcome.result).toEqual({ deny: notRun('bee') })
    expect(during.outcome.result).toBeUndefined()
    await put('toolu_01b')
    await h.settle()
    expect(during.outcome.result).toEqual({ deny: notRun('bee') })
    await sheet.end({ text: 'the sheet was put' })
    expect(sheet.outcome.result).toEqual({ text: 'the sheet was put' })
  })

  test('no compaction, no new agent and no reload of the plugins begins; a compaction under way is waited for', async () => {
    const h = moveHarness()
    await h.start()
    let finish: (r: Record<string, unknown>) => void = () => undefined
    void h.raise('session.compact', { trigger: 'auto' }, () => new Promise((resolve) => (finish = resolve)))
    await h.settle()
    expect((await h.op('move-rest', REST)).result?.waitsFor).toMatchObject([{ id: 'main', state: 'compacting' }])
    finish({ messages: [] })
    await h.settle()
    expect((await h.op('move-state')).result?.isAtRest).toBe(true)
    expect((await h.raise('session.compact', { trigger: 'auto' }, () => ({ messages: [] }))).skip).toContain('bee')
    expect((await h.raise('agent.spawn', { prompt: 'x', description: 'new', subagentType: 'general-purpose' }, () => ({ agentId: B }))).deny).toBe(notRun('bee'))
    expect((await h.raise('command.run', { command: 'reload-plugins' }, () => ({ text: 'reloaded' }))).text).toContain('not reloaded')
  })

  test('a module loaded again holds on, and the bridge refuses all but what only looks', async () => {
    const one = moveHarness()
    await one.start()
    expect(movingRefusal('deliver')).toBeUndefined()
    await one.op('move-rest', REST)
    await one.submit('from the phone', 'remote')
    const two = moveHarness({ state: one.state, files: Object.fromEntries(one.files) })
    await two.turn(undefined, 'go')
    expect(two.requests).toEqual([])
    expect((await two.op('move-state')).result?.caught).toMatchObject([{ text: 'from the phone' }])
    expect(movingRefusal('deliver')).toMatchObject({ ok: false, code: 'moving' })
    expect(movingRefusal('ping')).toBeUndefined()
    expect(movingRefusal('sheet')).toBeUndefined()
    expect((await two.op('move-rest', { ...REST, move: 'another' })).code).toBe('moving')
    await two.op('move-release')
    // The turn it held, and the one of what was caught.
    expect(two.requests).toEqual(['main', 'main'])
    expect(two.state.get('move')).toBeNull()
  })
})

const plan = (over: Partial<Plan> = {}): Plan => ({
  v: 1,
  op: OP,
  session: SID,
  main: { go: true, text: 'main: moved' },
  agents: [
    { id: A, parent: null, depth: 1, role: 'wait', text: 'A: moved', reportWait: 'follow report-A' },
    { id: C, parent: B, depth: 3, role: 'work', text: 'C: moved', reportWait: 'follow report-C' },
    { id: B, parent: A, depth: 2, role: 'wait', text: 'B: moved', reportWait: 'follow report-B' },
    { id: D, parent: null, depth: 1, role: 'wait', text: 'D: moved', reportWait: 'follow report-D' },
  ],
  commands: [{ task: 'b1', loop: D, description: 'build', run: 'follow b1' }],
  finished: { ids: [], text: '' },
  caught: [],
  ...over,
})
const gated = (p: Plan = plan(), over: Record<string, string> = {}) => ({ [gateFile('closed')]: '', [gateFile('gate.json')]: JSON.stringify(p), [markerFile]: JSON.stringify({ v: 1, state: 'here' }), ...over })
const revivalOf = (h: ReturnType<typeof moveHarness>) => JSON.parse(h.files.get(gateFile('revival.json')) as string) as Revival
const open = async (h: ReturnType<typeof moveHarness>) => {
  h.files.delete(gateFile('closed'))
  await h.op('move-open')
  await h.pass(2_000)
}

describe('behind the gate', () => {
  test('nothing goes, and the engine starts nobody again, until it is opened; it says so', async () => {
    const h = moveHarness({ files: gated(), state: new Map([['mode', 'auto']]) })
    await h.start()
    expect((await h.submit('hello', 'remote')).drop).toContain('held until the move is decided')
    await h.turn(undefined, 'from the engine')
    expect((await h.resume(A, '', undefined)).deny).toBeDefined()
    expect((await h.call('Bash')).outcome.result?.deny).toContain('was not run')
    expect(movingRefusal('sheet')).toMatchObject({ code: 'moving' })
    await h.pass(30_000, 1_000)
    expect(h.requests).toEqual([])
    moving.effort = 'low'
    const who = await h.op('move-who')
    expect(who.result).toMatchObject({ session: SID, effort: 'low', permissionMode: 'auto', gate: { kind: 'gated', phase: 'closed', op: OP, isHolding: true }, held: ['main'] })
  })

  test('opened: each by its parent, main goes on once they have begun, the waiting are put back to waiting, then those that worked go on', async () => {
    const h = moveHarness({ files: gated() })
    await h.start()
    await open(h)
    const sent = h.calls.filter((c) => c.op === 'send' || c.op === 'agent.SendMessage').map((c) => (c.op === 'send' ? ['main', (c.args as { to: { agentId: string } }).to.agentId] : [(c.args as { agentId: string }).agentId, (c.args as { input: { to: string } }).input.to]))
    expect(sent).toEqual([['main', A], ['main', D], [A, B], [B, C]])
    expect(h.shells).toEqual([{ loop: D, command: 'follow b1', id: 'bg1' }])
    // No model request but C's and main's; A, B and D wait as before.
    expect(h.requests).toEqual(['main', C])
    expect(h.rows.filter((r) => r.text === PARKED).map((r) => r.agentId)).toEqual([A, D, B])
    expect([A, B, D].map((id) => h.listed.get(id)?.status)).toEqual(['waiting', 'waiting', 'waiting'])
    expect(h.files.has(gateFile('live'))).toBe(true)
    const before = revivalOf(h)
    expect(before.tree).toBe(true)
    expect(before.done).toBe(false)
    expect(before.agents[C]?.state).toBe('released')
    await h.append('response', 'C goes on', C)
    await h.pass(2_000)
    const after = revivalOf(h)
    expect(after.done).toBe(true)
    expect(Object.fromEntries(Object.entries(after.agents).map(([id, a]) => [id, a.state]))).toEqual({ [A]: 'waiting', [B]: 'waiting', [C]: 'on', [D]: 'waiting' })
    expect(movingRefusal('deliver')).toBeUndefined()
  })

  test('nobody waits for another\'s way to its first request, main least, and one that takes minutes is not missing', async () => {
    const h = moveHarness({ files: gated() })
    for (const [id, s] of [[A, 200], [B, 100], [C, 50], [D, 10]] as const) {
      h.preparing.set(id, s * 1_000)
    }
    await h.start()
    await open(h)
    expect(h.spawned.map((s) => s.id)).toEqual([A, D, B, C])
    expect(h.requests).toEqual(['main'])
    expect((await h.call('Bash')).isRunning()).toBe(true)
    await h.submit('from the person', 'composer')
    // What main starts goes on as well.
    await h.turn('a00000000000000e1', 'new')
    expect(h.requests).toEqual(['main', 'a00000000000000e1'])
    expect((await h.call('Bash', { agentId: C })).outcome.result?.deny).toContain('was not run')
    await h.pass(150_000, 1_000)
    // A parent's turn ends before its child's goes on: C waits for B, and B for A.
    expect(h.rows.filter((r) => r.text === PARKED).map((r) => r.agentId)).toEqual([D])
    expect(revivalOf(h)).toMatchObject({ tree: false, main: 'prompted' })
    await h.pass(60_000, 1_000)
    expect(h.rows.filter((r) => r.text === PARKED).map((r) => r.agentId)).toEqual([D, A, B])
    expect(h.requests).toEqual(['main', 'a00000000000000e1', C])
    expect(revivalOf(h).tree).toBe(true)
    await h.append('response', 'C goes on', C)
    await h.pass(2_000)
    expect(revivalOf(h).done).toBe(true)
  })

  test('main waits no longer than half a minute for one that begins no turn', async () => {
    const h = moveHarness({ files: gated() })
    h.queues.add(D)
    await h.start()
    await open(h)
    expect(h.requests).toEqual([])
    await h.pass(31_000, 1_000)
    expect(h.requests).toEqual(['main'])
    // Nobody but the one that waits for it starts it meanwhile.
    expect((await h.resume(D, 'main has a question', undefined)).deny).toContain('once more in a minute')
    await h.pass(400_000, 1_000)
    expect(revivalOf(h)).toMatchObject({ tree: true, agents: { [D]: { state: 'missing' }, [C]: { state: 'released' } } })
  })

  test('an agent that is still brought back is sent nothing by others, and its sender hears so', async () => {
    const h = moveHarness({ files: gated() })
    h.preparing.set(D, 20_000)
    await h.start()
    await open(h)
    expect(h.requests).toContain('main')
    const send = () => h.raise('session.send', { to: D, text: 'how far are you?' }, () => ({ isDelivered: true }))
    expect(await send()).toMatchObject({ isDelivered: false, reason: expect.stringContaining('once more in a minute') })
    await h.pass(25_000)
    expect(h.rows.filter((r) => r.text === PARKED).map((r) => r.agentId)).toEqual([A, B, D])
    expect(await send()).toEqual({ isDelivered: true })
  })

  test('main reads of the move first, though that is dropped once and somebody speaks meanwhile', async () => {
    const h = moveHarness({ files: gated(plan({ caught: [{ text: 'from before', origin: 'remote' }] })), drops: ['main: moved'] })
    h.preparing.set(A, 60_000)
    await h.start()
    h.files.delete(gateFile('closed'))
    await h.op('move-open')
    await h.pass(1_000)
    expect(revivalOf(h)).toMatchObject({ tree: false, main: 'prompting' })
    expect((await h.submit('from the phone', 'remote')).drop).toBeDefined()
    expect(movingRefusal('deliver')).toMatchObject({ code: 'moving' })
    await h.pass(5_000)
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['main: moved', 'main: moved', 'from before', 'from the phone'])
    expect(revivalOf(h).tree).toBe(false)
    expect((await h.submit('from the box')).drop).toBeUndefined()
  })

  test('an agent whose loop the engine has yet to start is waited for, not gone round', async () => {
    const h = moveHarness({ files: gated() })
    h.unstarted.set(A, 1_004_000)
    await h.start()
    await open(h)
    expect(h.requests).toEqual([])
    await h.pass(4_000)
    expect(h.parents.get(B)).toBe(A)
    expect(revivalOf(h).agents[B]?.detour).toBeUndefined()
    expect(h.requests).toEqual(['main', C])
  })

  test('no message reaches main before its word of the move and what follows its commands', async () => {
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [{ task: 'b1', loop: 'main', description: 'build', run: 'follow b1' }] })) })
    await h.start()
    await h.turn(undefined, 'from the engine')
    const { call } = h.$.tool
    ;(h.$.tool as { call: unknown }).call = async (...args: Parameters<typeof call>) => (await h.$.clock.sleep(5_000), call(...args))
    await open(h)
    expect(h.requests).toEqual([])
    expect(movingRefusal('deliver')).toMatchObject({ code: 'moving' })
    await h.pass(5_000)
    expect(movingRefusal('deliver')).toBeUndefined()
    expect(revivalOf(h)).toMatchObject({ tree: true, main: 'prompted', commands: { b1: { id: 'bg1' } } })
  })

  test('the word an agent says when its turn is ended for it starts nobody; a later one goes through', async () => {
    const h = moveHarness({ files: gated(plan({ commands: [{ task: 'b1', loop: B, description: 'build', run: 'follow b1' }] })) })
    await h.start()
    await open(h)
    expect(h.reports).toEqual([{ id: B, isConsumed: true }])
    expect(h.requests).toEqual(['main', D, C])
    h.answers.set(C, 'done')
    await h.pass(200)
    expect(await h.raise('agent.report', { agentId: B, status: 'completed' }, () => ({ text: `${NOT_REPORTED}: it is waiting` }))).toEqual({ text: `${NOT_REPORTED}: it is waiting` })
  })

  test('under a parent that cannot send, a child goes on under main and its report reaches the parent by a stand-in', async () => {
    const h = moveHarness({ files: gated(), noSend: [B] })
    await h.start()
    await open(h)
    expect(h.calls.filter((c) => c.op === 'send').map((c) => (c.args as { to: { agentId: string } }).to.agentId)).toEqual([A, D, C])
    // B then waits on a command alone, which the engine counts as nothing alive for A: A waits on one of its own.
    expect(h.shells.map((s) => [s.loop, s.command])).toEqual([[D, 'follow b1'], [A, 'follow report-B'], [B, 'follow report-C']])
    expect(await h.raise('agent.report', { agentId: C, status: 'completed' }, () => ({ text: 'C is done' }))).toEqual({ consumed: 'given to the agent that waits for it' })
    expect(JSON.parse(h.files.get(gateFile(`reports/${C}.json`)) as string)).toMatchObject({ task: C, status: 'completed', result: 'C is done' })
    expect(await h.raise('agent.report', { agentId: B, parentAgentId: A, status: 'completed' }, () => ({ text: 'B is done' }))).toEqual({ consumed: 'given to the agent that waits for it' })
    expect(h.files.has(gateFile(`reports/${B}.json`))).toBe(true)
    // Its next report is its caller's.
    expect(await h.raise('agent.report', { agentId: C, status: 'completed' }, () => ({ text: 'again' }))).toEqual({ text: 'again' })
  })

  test('a report that cannot be written where its stand-in waits for it is sent to the parent itself', async () => {
    const h = moveHarness({ files: gated(), noSend: [B] })
    await h.start()
    await open(h)
    h.failing.add(gateFile(`reports/${C}.json`))
    let said: Record<string, unknown> | undefined
    void h.raise('agent.report', { agentId: C, status: 'completed' }, () => ({ text: 'C is done' })).then((r) => (said = r))
    await h.pass(5_000)
    expect(said).toEqual({ consumed: 'given to the agent that waits for it' })
    expect(h.calls.filter((c) => c.op === 'send').at(-1)?.args).toMatchObject({ to: { agentId: B }, text: expect.stringContaining('C is done') })
  })

  test('a report the engine would bring to main, though another waited for it, goes to that one, once', async () => {
    const h = moveHarness({ files: gated() })
    await h.start()
    await open(h)
    const sent = () => h.calls.filter((c) => c.op === 'send').map((c) => c.args as { to: { agentId: string }; text: string })
    const before = sent().length
    h.queues.add(A)
    expect(await h.raise('agent.report', { agentId: B, status: 'completed' }, () => ({ text: 'B is done' }))).toEqual({ consumed: 'given to the agent that waits for it' })
    expect(sent().slice(before)).toMatchObject([{ to: { agentId: A }, text: expect.stringContaining('B is done') }])
    // Sent on is not read: that it is once a row of A's brings it.
    expect(revivalOf(h).read ?? []).toEqual([])
    await h.append('prompt', sent()[before]?.text ?? '', A)
    expect(revivalOf(h).read).toEqual([B])
    expect(await h.raise('agent.report', { agentId: B, status: 'completed' }, () => ({ text: 'again' }))).toEqual({ text: 'again' })
    expect(await h.raise('agent.report', { agentId: C, parentAgentId: B, status: 'completed' }, () => ({ text: 'C is done' }))).toEqual({ text: 'C is done' })
  })

  test('a child whose parent had finished has its report sent to it', async () => {
    const h = moveHarness({ files: gated(plan({ agents: [{ id: C, parent: B, depth: 2, role: 'work', text: 'C: moved', reportWait: '' }], commands: [], finished: { ids: [B], text: 'B: moved' } })) })
    await h.start()
    await open(h)
    await h.raise('agent.report', { agentId: C, status: 'completed' }, () => ({ text: 'C is done' }))
    expect(h.calls.filter((c) => c.op === 'send').map((c) => (c.args as { to: { agentId: string } }).to.agentId)).toEqual([C, B])
    // B reads of the move once, before its own first request.
    expect(h.rows.filter((r) => r.agentId === B && r.text === 'B: moved')).toHaveLength(1)
    h.answers.set(B, 'ok')
    await h.pass(200)
    await h.turn(B, 'again')
    expect(h.rows.filter((r) => r.agentId === B && r.text === 'B: moved')).toHaveLength(1)
  })

  test('one that does not start is tried again, then named to the loop that waits for it', async () => {
    const h = moveHarness({ files: gated() })
    h.gone.add(C)
    await h.start()
    await open(h)
    await h.pass(70_000)
    // B then has nothing alive to wait on: it goes on as one that worked, and is told.
    const r = revivalOf(h)
    expect(r.agents[C]).toMatchObject({ state: 'missing', tries: 2 })
    await h.append('response', 'B goes on', B)
    await h.pass(2_000)
    expect(revivalOf(h).done).toBe(true)
    const told = h.calls.filter((c) => c.op === 'send').map((c) => c.args as { to: { agentId: string }; text: string }).filter((c) => c.text.includes('did not go on'))
    expect(told.map((t) => [t.to.agentId, t.text.includes(C)])).toEqual([[B, true]])
  })

  test('what came meanwhile, at the old place or behind the gate, is given after main goes on; the start hooks speak then', async () => {
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [], caught: [{ text: 'from the phone', origin: 'bridge' }] }), { [gateFile('start.json')]: '{"session_id":"x"}' }) })
    await h.start()
    await h.submit('behind the gate', 'remote')
    await open(h)
    const texts = h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)
    expect(texts).toEqual(['main: moved\n\nthe guide', 'sminos: your human partner sent this to the session while it was being moved:\n\nfrom the phone', 'behind the gate'])
    expect(h.calls.filter((c) => c.op === 'run').map((c) => (c.args as { argv: string[] }).argv[0])).toEqual(['/plug/hooks/smns-record.sh', '/plug/hooks/smns-guide.sh', '/plug/hooks/smns-tasks.sh'])
    expect(h.files.has(gateFile('start.json'))).toBe(false)
  })

  test('a scheduled prompt whose time came while no process ran is given once; not one the engine ran, or still has before it', async () => {
    const at = (id: string, ms: number, isRecurring = false) => ({ id, prompt: `do ${id}`, isRecurring, at: ms })
    const scheduled = [at('once', 900_000), at('daily', 900_000, true), at('ran', 900_000, true), at('ranThere', 900_000), at('ahead', 900_000), at('later', 9_000_000), { ...at('loop', 900_000, true), prompt: '<<autonomous-loop>>' }]
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [], scheduled, caught: [{ text: 'do ranThere', origin: 'scheduled-trigger' }] })) })
    h.crons.push({ id: 'daily', prompt: 'do daily', recurring: true, nextFireAt: 87_000_000 }, { id: 'ahead', prompt: 'do ahead', nextFireAt: 2_000_000 })
    await h.start()
    await h.submit('do ran', 'scheduled-trigger')
    await open(h)
    const texts = (x: typeof h) => x.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)
    const due = (...prompts: string[]) => prompts.map((text) => wordsOf({ text, origin: 'scheduled-trigger' }))
    expect(due('do once')[0]).toMatch(/^sminos: a prompt this session had scheduled.*\n\ndo once$/s)   // else it reads as the plugin's own word
    expect(texts(h)).toEqual(['main: moved', ...due('do ranThere', 'do ran', 'do once', 'do daily')])
    const two = moveHarness({ files: Object.fromEntries([...h.files, [gateFile('revival.json'), JSON.stringify({ ...revivalOf(h), done: false })]]), pid: 4001 })
    await two.start()
    await two.pass(2_000)
    expect(texts(two)).toEqual(['main: moved'])
    // The time of another passes while nobody runs once more: that one is given, and not one the engine ran meanwhile.
    const again = revivalOf(h)
    h.files.set(gateFile('gate.json'), JSON.stringify(plan({ agents: [], commands: [], caught: [{ text: 'do ranThere', origin: 'scheduled-trigger' }], scheduled: [...scheduled, at('soon', 1_001_500), { ...at('soon2', 1_001_600), prompt: 'do soon' }, at('ranSince', 1_001_500)] })))
    // What the engine runs itself before all is done is kept as caught, and so known.
    h.files.set(gateFile('caught.json'), JSON.stringify([...JSON.parse(h.files.get(gateFile('caught.json')) as string), { text: 'do ranSince', origin: 'scheduled-trigger' }]))
    const three = moveHarness({ files: Object.fromEntries([...h.files, [gateFile('revival.json'), JSON.stringify({ ...again, main: 'prompted', isMainOver: true, dueThrough: 1_001_000, done: false })]]), pid: 4001 })
    await three.pass(10_000)
    await three.start()
    await three.pass(2_000)
    expect(texts(three)).toEqual(due('do ranSince', 'do soon', 'do soon'))
  })

  test('a state the mover waits for is written until it is there', async () => {
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [] })) })
    await h.start()
    h.failing.add(gateFile('revival.json'))
    await open(h)
    await h.pass(60_000, 1_000)
    h.failing.clear()
    expect(h.files.has(gateFile('revival.json'))).toBe(false)
    await h.pass(31_000, 1_000)
    expect(revivalOf(h)).toMatchObject({ done: true, main: 'prompted' })
  })

  test('what came behind the gate outlives the process that took it in', async () => {
    const p = plan({ agents: [], commands: [], caught: [{ text: 'first', origin: 'remote' }] })
    const one = moveHarness({ files: gated(p) })
    await one.start()
    await one.submit('second', 'remote')
    const two = moveHarness({ files: Object.fromEntries(one.files) })
    await two.start()
    await two.submit('third', 'remote')
    await open(two)
    expect(two.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['main: moved', 'first', 'second', 'third'])
    const three = moveHarness({ files: Object.fromEntries(two.files) })
    await three.start()
    await three.pass(2_000)
    expect(three.calls.filter((c) => c.op === 'submit')).toEqual([])
    three.files.set(gateFile('revival.json'), JSON.stringify({ ...revivalOf(three), caughtGiven: 2 }))
    const four = moveHarness({ files: Object.fromEntries(three.files) })
    await four.start()
    await four.pass(2_000)
    expect(four.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['third'])
  })

  test('one that is dropped is given again, before those that came after it', async () => {
    const caught = ['first', 'second'].map((text) => ({ text, origin: 'remote' }))
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [], caught })), drops: ['main: moved', 'first'] })
    await h.start()
    await open(h)
    await h.pass(1_000)
    expect(revivalOf(h).caughtGiven).toBeUndefined()
    await h.pass(4_000)
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['main: moved', 'main: moved', 'first', 'first', 'second'])
    expect(revivalOf(h).caughtGiven).toBe(2)
  })

  test("a word main does not take in keeps the revival undone while it is given still", async () => {
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [] })), drops: Array(4).fill('main: moved') as string[] })
    await h.start()
    await open(h)
    await h.pass(6_000)
    expect(revivalOf(h)).toMatchObject({ main: 'failed', done: false })
    await h.pass(62_000, 1_000)
    expect(revivalOf(h)).toMatchObject({ main: 'prompted', done: true })
  })

  test('a word main never takes in ends the revival as failed, and the next process gives it', async () => {
    const one = moveHarness({ files: gated(plan({ agents: [], commands: [] })), drops: Array(20).fill('main: moved') as string[] })
    await one.start()
    await open(one)
    await one.pass(600_000, 1_000)
    expect(revivalOf(one)).toMatchObject({ main: 'failed', done: true, pid: 4000 })
    const two = moveHarness({ files: Object.fromEntries(one.files), pid: 4001 })
    await two.start()
    await two.pass(2_000)
    expect(two.requests).toEqual(['main'])
    expect(revivalOf(two)).toMatchObject({ main: 'prompted', done: true, pid: 4001 })
  })

  test("main's word to go on is given again where it is dropped, and the revival is not done before it is in", async () => {
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [] })), drops: ['main: moved', 'main: moved'] })
    await h.start()
    await open(h)
    expect(revivalOf(h)).toMatchObject({ main: 'prompting', done: false })
    await h.pass(6_000)
    expect(h.requests).toEqual(['main'])
    expect(revivalOf(h)).toMatchObject({ main: 'prompted', done: true })
  })

  test('a command nothing follows is said to the loop that would wait for it', async () => {
    const h = moveHarness({ files: gated() })
    h.noShell.add(D)
    await h.start()
    await open(h)
    expect(revivalOf(h).commands.b1).toEqual({ loop: D, why: 'no Bash here' })
    const told = h.calls.filter((c) => c.op === 'send').map((c) => c.args as { to: { agentId: string }; text: string }).filter((c) => c.text.includes('is not followed here'))
    expect(told.map((t) => [t.to.agentId, t.text.includes('follow b1')])).toEqual([[D, true]])
  })

  test('one started once more while its parent waits has its report taken to that parent', async () => {
    const h = moveHarness({ files: gated() })
    await h.start()
    await open(h)
    // Its turn ends with nothing of its own in it, as one the engine cut.
    loopOf(C).phase = 'idle'
    await h.pass(63_000)
    expect(h.calls.filter((c) => c.op === 'send').map((c) => (c.args as { to: { agentId: string } }).to.agentId)).toEqual([A, D, C])
    expect(await h.raise('agent.report', { agentId: C, status: 'completed' }, () => ({ text: 'C is done' }))).toEqual({ consumed: 'given to the agent that waits for it' })
    expect(h.calls.filter((c) => c.op === 'send').map((c) => c.args as { to: { agentId: string }; text: string }).at(-1)).toMatchObject({ to: { agentId: B }, text: expect.stringContaining('C is done') })
  })

  test('main that was idle is only told, and makes no request', async () => {
    const h = moveHarness({ files: gated(plan({ main: { go: false, text: 'main: moved' }, agents: [], commands: [] })) })
    await h.start()
    await open(h)
    expect(h.requests).toEqual([])
    expect(h.rows.filter((r) => r.door === 'note').map((r) => r.text)).toEqual(['main: moved'])
    expect(revivalOf(h)).toMatchObject({ done: true, main: 'noted' })
  })

  describe('taken up again', () => {
    const half = (over: Partial<Revival> = {}): Partial<Revival> => ({
      op: OP, tree: true, done: false, main: 'prompted', told: [], pid: 4000,
      commands: { b1: { loop: D, id: 'bg9' }, [`report-${C}`]: { loop: B, id: 'bg8' } },
      agents: { [A]: { state: 'waiting', tries: 1 }, [B]: { state: 'waiting', tries: 1 }, [C]: { state: 'on', tries: 1, hasReported: true }, [D]: { state: 'waiting', tries: 1 } },
      ...over,
    })
    const taken = (r: Partial<Revival>, pid: number) => {
      const files = gated(plan(), { [gateFile('revival.json')]: JSON.stringify(r), [gateFile(`reports/${C}.json`)]: JSON.stringify({ isLost: r.agents?.[C]?.hasReported !== true }) })
      delete (files as Record<string, string>)[gateFile('closed')]
      return moveHarness({ files, pid })
    }

    test('by a second process: all that had not reported is started again, with its stand-ins, whatever it had shown', async () => {
      const h = taken(half({ agents: { ...half().agents, [C]: { state: 'on', tries: 1 } } }), 4001)
      await h.start()
      await h.pass(2_000)
      expect(h.spawned.map((s) => s.id)).toEqual([A, D, B, C])
      expect(h.shells.map((s) => [s.loop, s.command])).toEqual([[D, 'follow b1']])
      expect(revivalOf(h)).toMatchObject({ pid: 4001, tree: true, commands: { b1: { loop: D, id: 'bg1' } } })
    })

    test('by a second process after all had shown that they go on, until the mover has heard it; then it is any other process', async () => {
      const files = () => ({ ...gated(plan(), { [gateFile('revival.json')]: JSON.stringify(half({ done: true, isMainOver: true, agents: { ...half().agents, [C]: { state: 'on', tries: 1 } } })) }) }) as Record<string, string>
      for (const isHeard of [false, true]) {
        const there = files()
        delete there[gateFile('closed')]
        const h = moveHarness({ files: { ...there, ...(isHeard && { [gateFile('settled')]: '' }) }, pid: 4001 })
        await h.start()
        expect(h.spawned.length === 0).toBe(true)
        await h.pass(2_000)
        expect(h.spawned.map((s) => s.id)).toEqual(isHeard ? [] : [A, D, B, C])
        expect(revivalOf(h)).toMatchObject({ pid: 4001, done: isHeard, tree: true })
      }
    })

    test('a process that cannot tell which it is says nothing and brings nothing back until it can', async () => {
      const files = gated(plan(), { [gateFile('revival.json')]: JSON.stringify(half({ done: true, isMainOver: true })) }) as Record<string, string>
      delete files[gateFile('closed')]
      const options = { files, pid: 0 }
      const h = moveHarness(options)
      await h.start()
      await h.pass(20_000, 500)
      expect(revivalOf(h).pid).toBe(4000)
      expect(h.spawned).toEqual([])
      options.pid = 4001
      await h.pass(12_000, 500)
      expect(revivalOf(h)).toMatchObject({ pid: 4001, tree: true })
      expect(h.spawned.map((s) => s.id)).toEqual([A, D, B])
    })

    test('by a second process: a filed report that cannot be read at first is waited for, and one for a parent that is over is sent to it', async () => {
      const F = 'a00000000000000ff'
      const p = plan({ agents: [{ id: C, parent: F, depth: 2, role: 'work', text: 'C: moved', reportWait: '' }], commands: [], finished: { ids: [F], text: '' } })
      const files = gated(p, {
        [gateFile('revival.json')]: JSON.stringify(half({ commands: {}, agents: { [C]: { state: 'on', tries: 1 } } })),
        [gateFile(`reports/${C}.json`)]: JSON.stringify({ status: 'completed', task: C, summary: 'Agent "C" finished', result: 'C is done' }),
      }) as Record<string, string>
      delete files[gateFile('closed')]
      const h = moveHarness({ files, pid: 4001, failing: [gateFile(`reports/${C}.json`)] })
      await h.start()
      await h.pass(1_000)
      expect(revivalOf(h).pid).toBe(4000)
      h.failing.clear()
      await h.pass(5_000)
      expect(h.spawned.map((s) => s.id)).toEqual([F])
      expect(h.calls.filter((c) => c.op === 'send').map((c) => c.args)).toEqual([{ to: { agentId: F }, text: 'Agent "C" finished. Its report:\nC is done' }])
      expect(revivalOf(h).read).toEqual([C])
    })

    test('by a second process: one whose report was filed and not noted has reported', async () => {
      const h = taken(half({ agents: { ...half().agents, [C]: { state: 'on', tries: 1, hasReported: true } } }), 4001)
      h.files.set(gateFile('revival.json'), JSON.stringify(half({ agents: { ...half().agents, [C]: { state: 'on', tries: 1 } } })))
      await h.start()
      await h.pass(2_000)
      expect(h.spawned.map((s) => s.id)).toEqual([A, D, B])
      expect(h.shells.map((s) => s.command)).toContain('follow report-C')
    })

    test('by a second process: one that had reported is not, and the report its parent waited for is there again', async () => {
      const h = taken(half(), 4001)
      await h.start()
      await h.pass(2_000)
      expect(h.spawned.map((s) => s.id)).toEqual([A, D, B])
      expect(h.shells.map((s) => [s.loop, s.command])).toEqual(expect.arrayContaining([[D, 'follow b1'], [B, 'follow report-C']]))
    })

    test('what was reported or ended is given to the next process where the loop that waits had not read it, and only there', async () => {
      const told = (id: string) => `<task-notification>\n<task-id>${id}</task-id>\n<status>completed</status>\n<summary>x</summary>\n</task-notification>`
      for (const isRead of [false, true]) {
        const one = moveHarness({ files: gated() })
        await one.start()
        await open(one)
        // By the engine itself, and it dies as the parent has it or has it not.
        expect(await one.raise('agent.report', { agentId: C, parentAgentId: B, status: 'completed' }, () => ({ text: 'C is done' }))).toEqual({ text: 'C is done' })
        if (isRead) {
          await one.append('prompt', `<agent-message from="${C}">C is done</agent-message>`, B)
          await one.append('prompt', told('bg1'), D)
        }
        expect(revivalOf(one).read ?? []).toEqual(isRead ? [C, 'b1'] : [])
        const two = moveHarness({ files: Object.fromEntries(one.files), pid: 4001 })
        await two.start()
        await two.pass(2_000)
        expect(two.spawned.map((s) => s.id)).not.toContain(C)
        const runs = two.shells.map((s) => s.command)
        expect([runs.includes('follow report-C'), runs.includes('follow b1')]).toEqual([!isRead, !isRead])
        expect(JSON.parse(two.files.get(gateFile(`reports/${C}.json`)) as string)).toMatchObject({ result: 'C is done' })
      }
    })

    test('what the process before let speak, and said of one tried again, is gone before the stand-ins of this one start', async () => {
      const h = taken(half({ agents: { ...half().agents, [C]: { state: 'missing', tries: 3, isNamed: true } }, read: [C] }), 4001)
      h.files.set(gateFile('live'), '')
      h.failing.add(gateFile('live'))
      await h.start()
      await h.pass(1_000)
      expect(h.spawned.map((s) => s.id)).toEqual([A, D, B, C])
      expect(h.files.has(gateFile('live'))).toBe(false)
      expect(h.files.has(gateFile(`reports/${C}.json`))).toBe(false)
      expect(revivalOf(h).read).toEqual([])
    })

    test('main is given its word again where the process ended in the turn of it, and only there', async () => {
      for (const [isMainOver, submits] of [[undefined, ['main: moved']], [true, []]] as const) {
        const h = taken(half({ isMainOver }), 4001)
        await h.start()
        await h.pass(2_000)
        expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual([...submits])
      }
      const h = moveHarness({ files: gated() })
      await h.start()
      await open(h)
      expect(revivalOf(h).isMainOver).toBeUndefined()
      h.answers.set('main', 'done')
      await h.pass(200)
      expect(revivalOf(h)).toMatchObject({ isMainOver: true, done: false })
    })

    test('by the same process, its module loaded anew: what goes on goes on', async () => {
      // C reported a moment before, and was not looked at since.
      const h = taken(half({ agents: { ...half().agents, [C]: { state: 'released', tries: 1, hasReported: true } } }), 4000)
      await h.start()
      await h.pass(2_000)
      expect(h.spawned).toEqual([])
      expect(h.shells).toEqual([])
      expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
      expect(revivalOf(h)).toMatchObject({ done: true, commands: half().commands })
    })
  })

  test('the tree is not live before the stand-ins are let speak, however long that cannot be written', async () => {
    const h = moveHarness({ files: gated(), failing: [gateFile('live')] })
    await h.start()
    await open(h)
    await h.pass(120_000, 1_000)
    expect(revivalOf(h).tree).toBe(false)
    expect(h.requests).toEqual(['main', C])
    expect(movingRefusal('deliver')).toMatchObject({ code: 'moving' })
    h.failing.clear()
    await h.pass(31_000, 1_000)
    expect(h.files.has(gateFile('live'))).toBe(true)
    expect(revivalOf(h).tree).toBe(true)
    expect(revivalOf(h).commands.b1).toEqual({ loop: D, id: 'bg1' })
  })

  test('the stand-in for the report of one that did not go on ends with that word', async () => {
    const h = moveHarness({ files: gated(), noSend: [B] })
    await h.start()
    await open(h)
    // C is started under main, and its turn ends with nothing of its own in it; so does the one it is given then.
    loopOf(C).phase = 'idle'
    await h.pass(63_000, 1_000)
    loopOf(C).phase = 'idle'
    h.gone.add(C)
    await h.pass(65_000, 1_000)
    expect(revivalOf(h)).toMatchObject({ done: true, agents: { [C]: { state: 'missing' } } })
    expect(JSON.parse(h.files.get(gateFile(`reports/${C}.json`)) as string)).toMatchObject({ task: C, status: 'failed', result: expect.stringContaining('MessageAgent') as unknown as string })
    // Its parent has it from there, and is not told twice.
    expect(h.calls.filter((c) => c.op === 'send' && (c.args as { text: string }).text.includes('did not go on'))).toEqual([])
    // Brought back, its report is its caller's.
    expect(await h.raise('agent.report', { agentId: C, status: 'completed' }, () => ({ text: 'C is done' }))).toEqual({ text: 'C is done' })
  })

  test("the engine's words about agents and stand-ins are put right in the row", async () => {
    const h = moveHarness({ files: gated() })
    await h.start()
    await h.append('prompt', `<task-notification>\n<task-id>${A}</task-id>\n<status>failed</status>\n<summary>Agent didn't finish before the previous session ended</summary>\n</task-notification>`)
    expect(h.rows.at(-1)?.text).toContain('goes on with its work')
    await open(h)
    const orphan = `<task-notification>\n<task-id>${A}</task-id>\n<status>failed</status>\n<summary>Agent didn't finish before the previous session ended</summary>\n</task-notification>`
    h.files.set(gateFile('ends/b1.json'), JSON.stringify({ task: 'b1', status: 'completed', summary: 'Background command "build" ended on ay', result: 'The end of its output:\nok' }))
    await h.append('prompt', '<task-notification>\n<task-id>bg1</task-id>\n<status>completed</status>\n<summary>Background command "follow" completed (exit code 0)</summary>\n</task-notification>', D)
    expect(h.rows.at(-1)?.text).toBe('<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>\n<summary>Background command "build" ended on ay</summary>\n<result>\nThe end of its output:\nok\n</result>\n</task-notification>')
    // Several in a row, with other words and what is no text: each for itself.
    const other = '<task-notification>\n<task-id>zz</task-id>\n<status>completed</status>\n<summary>other</summary>\n</task-notification>'
    const image = { type: 'image', source: {} }
    let stored: unknown
    await h.raise('session.append', { door: 'prompt', uuid: 'r', origin: { kind: 'engine' }, message: { type: 'user', content: [{ type: 'text', text: `before\n${orphan}\n${other}\n<task-notification>\n<task-id>bg1</task-id>\n<status>completed</status>\n<summary>follow</summary>\n</task-notification>\nafter` }, image] } }, (e) => ((stored = (e.message as { content: unknown }).content), {}))
    const [text, second] = stored as [{ text: string }, unknown]
    expect(second).toEqual(image)
    expect(text.text.startsWith('before\n')).toBe(true)
    expect(text.text.endsWith('\nafter')).toBe(true)
    for (const has of ['goes on with its work', other, 'Background command "build" ended on ay']) {
      expect(text.text).toContain(has)
    }
    // A later process of the session, its move long done: one that did not come back then did not.
    await h.append('response', 'C goes on', C)
    await h.pass(2_000)
    h.files.set(gateFile('settled'), '')
    const later = moveHarness({ files: Object.fromEntries(h.files), pid: 4001 })
    await later.start()
    await later.append('prompt', orphan)
    expect(later.rows.at(-1)?.text).toBe(orphan)
  })
})

describe('what this machine says of the session', () => {
  test('one that lives elsewhere does nothing here and says where', async () => {
    const h = moveHarness({ files: { ...gated(), [markerFile]: JSON.stringify({ v: 1, state: 'away', machine: { name: 'bee' }, at: '2026-12-26T22:22:36Z', address: 'app/builder' }) } })
    await h.start()
    expect(h.toasts[0]).toMatch(/lives on bee now \(moved 2026-12-2[67] \d\d:22\)\. .* as @app\/builder\.$/)
    expect((await h.submit('hello')).drop).toContain('lives on bee now')
    await h.turn(undefined, 'anyway')
    expect(h.requests).toEqual([])
    expect(h.rows.at(-1)?.text).toContain('lives on bee now')
    expect((await h.resume(A, '', undefined)).deny).toContain('lives on bee now')
    await h.pass(30_000, 1_000)
    expect(h.spawned.every((s) => s.denied !== undefined)).toBe(true)
  })

  test('with no gate folder, only a move that cut it or has not decided yet holds it', async () => {
    for (const [marker, acts] of [[{ state: 'moving' }, false], [{ state: 'moving', cut: 1 }, false], [{ state: 'gated' }, false], [{ state: 'here' }, true]] as const) {
      const h = moveHarness({ files: { [markerFile]: JSON.stringify(marker) } })
      await h.start()
      await h.turn(undefined, 'go')
      expect(h.requests).toEqual(acts ? ['main'] : [])
    }
  })

  test('a process started in the middle of a move holds until the move is given up; the one that is moved does not, loaded again', async () => {
    const moving = { [markerFile]: JSON.stringify({ state: 'moving', op: OP }) }
    const own = moveHarness()
    await own.start()
    const again = moveHarness({ files: moving, state: own.state })
    await again.start()
    await again.turn(undefined, 'go')
    expect(again.requests).toEqual(['main'])
    const h = moveHarness({ files: moving })
    await h.start()
    await h.submit('a word', 'remote')
    await h.turn(undefined, 'go')
    await h.pass(12_000)
    expect(h.requests).toEqual([])
    h.files.delete(markerFile)
    await h.pass(6_000)
    expect(h.requests).toEqual(['main', 'main'])
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['a word'])
  })

  test('what an earlier move left open opens nothing for this one', async () => {
    const files = gated(plan({ agents: [], commands: [] }), { [markerFile]: JSON.stringify({ state: 'gated', op: 'another' }) })
    delete (files as Record<string, string>)[gateFile('closed')]
    const h = moveHarness({ files })
    await h.start()
    await h.turn(undefined, 'go')
    await h.pass(12_000)
    expect(h.requests).toEqual([])
  })

  test('a home that cannot be read holds an ordinary session for a moment, and loses none of its words', async () => {
    const h = moveHarness({ unreadable: true })
    await h.start()
    expect(await h.raise('session.receive', { text: 'a peer writes', origin: { kind: 'peer' } }, () => ({ isTaken: true }))).toEqual({ isTaken: true })
    await h.turn(undefined, 'go')
    expect(h.requests).toEqual([])
    await h.pass(12_000)
    expect(h.requests).toEqual(['main'])
    expect(h.logs.some((l) => l.includes('takes it that it is not'))).toBe(true)
  })

  test('a gate that is there and cannot be read stays shut, and is read once it can be', async () => {
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [] })), failing: [gateFile('closed')] })
    await h.start()
    await h.turn(undefined, 'go')
    await h.pass(30_000, 1_000)
    expect(h.requests).toEqual([])
    expect((await h.op('move-who')).result?.gate).toMatchObject({ phase: 'closed', why: expect.stringContaining('cannot be read') as unknown as string })
    h.failing.clear()
    await h.pass(6_000)
    expect((await h.op('move-who')).result?.gate).toEqual({ kind: 'gated', phase: 'closed', op: OP, isHolding: true })
  })

  test('a marker that cannot be looked up opens no gate that is closed', async () => {
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [] })), failing: [markerFile] })
    await h.start()
    await h.turn(undefined, 'go')
    await h.pass(30_000, 1_000)
    expect(h.requests).toEqual([])
  })

  test('a gate long open whose reading failed gives what came meanwhile once it is read', async () => {
    const one = moveHarness({ files: gated(plan({ agents: [], commands: [] })) })
    await one.start()
    await open(one)
    await one.pass(2_000)
    const h = moveHarness({ files: Object.fromEntries(one.files), failing: [gateFile('revival.json')] })
    await h.start()
    await h.submit('from the phone', 'remote')
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
    h.failing.clear()
    await h.pass(6_000)
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['from the phone'])
  })

  test('a session taken up in the middle of a revival is given nothing of the last one', async () => {
    const caught = [{ text: 'for the first', origin: 'remote' }]
    const h = moveHarness({ files: gated(plan({ agents: [], commands: [], caught })), drops: Array(9).fill('main: moved') as string[] })
    await h.start()
    await open(h)
    const before = h.calls.filter((c) => c.op === 'submit').length
    await h.switchTo('5b000002-0000-4000-8000-00000000005b')
    await h.pass(40_000, 1_000)
    expect(before).toBeGreaterThan(0)
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(before)
  })

  test('a gate being read when the process goes to another session is not that one\'s', async () => {
    const other = '5b000002-0000-4000-8000-00000000005b'
    const h = moveHarness({ files: { [`${HOME}/moved/${other}.json`]: JSON.stringify({ state: 'away' }) } })
    void h.start()
    for (let i = 0; i < 3; i++) {
      await Promise.resolve()
    }
    await h.switchTo(other)
    await h.turn(undefined, 'go')
    expect(h.requests).toEqual([])
    expect((await h.op('move-who')).result?.gate).toEqual({ kind: 'away' })
  })

  test("the engine's restart of an agent waits for a gate not read yet, and goes where there is none", async () => {
    const h = moveHarness({ failing: [markerFile] })
    let r: Record<string, unknown> | undefined
    void h.raise('agent.spawn', { resume: { agentId: A }, prompt: '', description: 'x', subagentType: 'general-purpose' }, () => ({ agentId: A })).then((x) => (r = x))
    await h.pass(2_000)
    expect(r).toBeUndefined()
    h.failing.clear()
    await h.pass(2_000)
    expect(r).toEqual({ agentId: A })
  })

  test('a session taken up in the process, whose gate is closed, goes on once it is opened', async () => {
    const other = '5b000002-0000-4000-8000-00000000005b'
    const there = Object.fromEntries(Object.entries(gated(plan({ session: other, agents: [], commands: [] }))).map(([k, v]) => [k.replace(SID, other), v]))
    const h = moveHarness({ files: there })
    await h.start()
    await h.switchTo(other)
    h.files.delete(gateFile('closed').replace(SID, other))
    await h.pass(8_000)
    expect(h.requests).toEqual(['main'])
  })

  test('behind a gate, where no process can be started to wait on, the request is answered here', async () => {
    const h = moveHarness({ files: gated(), noProcess: true })
    await h.start()
    await h.turn(undefined, 'go')
    expect(h.requests).toEqual([])
    expect(h.rows.at(-1)?.text).toContain('Nothing was done here')
  })

  test('a session no move touched passes everything on', async () => {
    const h = moveHarness()
    await h.start()
    expect(await h.submit('hello')).toEqual({ text: 'hello' })
    await h.turn(undefined, 'hello')
    const call = await h.call('Bash')
    await call.end({ text: 'ok' })
    expect(call.outcome.result).toEqual({ text: 'ok' })
    expect(h.requests).toEqual(['main'])
    expect(h.calls).toEqual([])
    expect(h.rows.map((r) => r.text)).toEqual(['hello'])
  })
})
