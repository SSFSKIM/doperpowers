import { describe, expect, test, tier } from 'claude-code/testing'

import { spawnView } from '../../hooks/mods/spawn-row'
import { formatSpawnOutcome, registerTools } from '../../hooks/mods/tools'
import { SPAWN_THREAD_TOOL } from '../../hooks/mods/tools-schema'

tier('user')

const input = { prompt: '\nYou lead **simulation** in Palladion.\nMore.', name: 'P3-simulation', host: 'mini', model: 'opus', effort: 'high' }
const row = (output: unknown, more: object = {}, given: object = input) => spawnView({ input: given, output, isRunning: false, isErrored: false, ...more })
const said = (outcome: Parameters<typeof formatSpawnOutcome>[0]) => {
  const formatted = formatSpawnOutcome(outcome)
  return 'result' in formatted ? formatted.result : formatted.deny
}

describe('spawnView', () => {
  test('a reachable remote start closes with the exact machine and session, without changing the row', () => {
    const start = { outcome: 'started', machine: 'mini', machineRef: 'ref_macb_00000000000001',
      session: '433aa504-c462-46ef-b40a-574b4c0d5fbb', short: '433aa504', address: '@alpha/433aa504', alias: 'helper' }
    const hint = '\n[sminos: started ref_macb_00000000000001/433aa504-c462-46ef-b40a-574b4c0d5fbb]'
    expect(said(start).endsWith(hint)).toBe(true)
    expect(row(said(start)).status).toBe('started [433aa504]')
    expect(said({ ...start, address: '' }).includes(hint)).toBe(false)
    expect(said({ ...start, machineRef: undefined }).includes(hint)).toBe(false)
  })

  test('the thread, its model and effort, and its machine; what the call left out is said as it runs', () => {
    expect(row(undefined, { isRunning: true })).toEqual({
      state: 'running',
      name: 'P3-simulation',
      detail: 'opus · high · on mini',
      status: 'starting…',
      preview: 'You lead **simulation** in Palladion.',
    })
    expect(row(undefined, { isRunning: true }, { prompt: 'x' })).toMatchObject({ name: 'new thread', detail: 'default model · on this machine' })
    expect(row(undefined, { isRunning: true }, { prompt: 'x', effort: 'low' }).detail).toBe('default model · low · on this machine')
  })

  test('each outcome as SpawnThread writes it', () => {
    const started = said({ outcome: 'started', alias: 'thread-9f3a', short: '433aa504', machine: 'mini', address: '@alpha/433aa504' })
    expect(row(started, {}, { prompt: 'x' })).toMatchObject({ state: 'started', name: 'thread-9f3a', detail: 'default model · on mini', status: 'started [433aa504]' })
    expect(row(said({ outcome: 'started', alias: 'P3-simulation', short: '433aa504' })).status).toBe('started [433aa504]')
    expect(row(said({ outcome: 'accepted', alias: 'P3-simulation', request: 'c6c07e93b97f45e7' }))).toMatchObject({ state: 'accepted', status: 'launching; its outcome comes as a message' })
    expect(row(said({ outcome: 'unknown', alias: 'P3-simulation', reason: 'the worker ended', where: 'Look at AgentRegistry.' }))).toMatchObject({
      state: 'unknown',
      status: 'not known to have started: the worker ended. Look at AgentRegistry.',
    })
    const refused = row(`Error: ${said({ outcome: 'refused', reason: 'spawn: no active hub project alpha on this machine' })}`, { isErrored: true })
    expect(refused).toMatchObject({ state: 'failed', error: 'spawn: no active hub project alpha on this machine' })
    expect(refused.status).toBeUndefined()
    expect(row('Error: SpawnThread requires a non-empty prompt.', { isErrored: true }).error).toBe('SpawnThread requires a non-empty prompt.')
    for (const why of ['SpawnThread failed: timed out', 'SpawnThread: outcome could not be parsed (exit 1). Check AgentRegistry before retrying.', 'SpawnThread aborted before returning outcome; outcome will arrive by message.']) {
      const left = row(`Error: ${why}`, { isErrored: true })
      expect(left).toMatchObject({ state: 'unknown', status: `not known to have started: ${why.replace(/^SpawnThread(?: failed)?: /, '')}` })
      expect(left.error).toBeUndefined()
    }
    expect(row(undefined, { isInterrupted: true }).state).toBe('interrupted')
  })
})

describe('the row', () => {
  test('SpawnThread draws its own row and no result row; ctrl+o draws the call as the engine does', async ($, on) => {
    registerTools(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [`engine ${e.component}`] }))
    const output = said({ outcome: 'accepted', alias: 'P3-simulation', request: 'c6c07e93b97f45e7' })
    const props = { tool_use_id: 'toolu_s1', tool: SPAWN_THREAD_TOOL, input, isRunning: false, isErrored: false, isInterrupted: false, output }
    const mount = (component: string, id: string, more: object = {}) =>
      $.ui.mount({ plugin: 'sminos', surface: 'terminal', component, requestId: id, props: { ...props, tool_use_id: id, ...more } } as never)
    const drawn = await mount('ToolUse', 'toolu_s1')
    for (const text of ['Spawn thread', ' → P3-simulation', ' (opus · high · on mini)', 'launching; its outcome comes as a message', '"You lead **simulation** in Palladion."']) {
      expect(await drawn.find({ type: 'Text', text })).toBeDefined()
    }
    expect(await (await mount('ToolResult', 'toolu_s1')).find({ type: 'Text' })).toBeUndefined()
    expect(await (await mount('ToolUse', 'toolu_s2', { isExpanded: true })).find({ type: 'Text', text: 'engine ToolUse' })).toBeDefined()
    const failed = await mount('ToolUse', 'toolu_s3', { isErrored: true, output: 'Error: SpawnThread refused: no such machine' })
    expect(await failed.find({ type: 'Text', text: 'not started: no such machine' })).toBeDefined()
  })
})
