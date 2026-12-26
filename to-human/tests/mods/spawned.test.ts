import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { describe, expect, mock, test, tier } from 'claude-code/testing'

import type { Spawn } from '../../hooks/mods/spawned'
import { spawnOf, spawnedParts } from '../../hooks/mods/spawned'

tier('user')

const call = { isErrored: false, isInterrupted: false }
const STARTED = 'Started thread docs-audit (session 1a2b3c4d on mini): a persistent background Claude session with its own permissions. Address: @docs-audit — reach it.'
const ACCEPTED = 'Accepted thread spawn request r-1 for "docs-audit" (launch still in progress; @docs-audit is not yet confirmed).'
const line = (spawns: Spawn[]) => spawnedParts(spawns).map((part) => part.text).join('')

describe('what a call spawned', () => {
  test('a subagent is named by its task, once it runs', async () => {
    const input = { description: 'Count the words', prompt: 'go', subagent_type: 'general-purpose' }
    expect(spawnOf({ ...call, tool: 'Agent', input, output: { status: 'async_launched' } })).toEqual({ kind: 'subagent', name: 'Count the words', more: [] })
    expect(spawnOf({ ...call, tool: 'Agent', input })).toBeUndefined()
    expect(spawnOf({ ...call, tool: 'Agent', input, output: 'no such type', isErrored: true })).toBeUndefined()
    expect(spawnOf({ ...call, tool: 'Agent', input, output: 'cut', isInterrupted: true })).toBeUndefined()
    expect(spawnOf({ ...call, tool: 'Bash', input: { command: 'ls' }, output: {} })).toBeUndefined()
  })

  test('a thread is named with its model, effort and machine', async () => {
    const thread = (input: object, output: unknown) => spawnOf({ ...call, tool: 'SpawnThread', input: { prompt: 'go', ...input }, output })
    expect(thread({ name: 'docs-audit', model: 'opus', effort: 'high', host: 'mini' }, STARTED)).toEqual({ kind: 'thread', name: 'docs-audit', more: ['opus', 'high', 'mini'] })
    // What the call left out, its result says: the name sminos chose, and the machine.
    expect(thread({}, [{ type: 'text', text: STARTED }])).toEqual({ kind: 'thread', name: 'docs-audit', more: ['default model', 'mini'] })
    expect(thread({ name: 'docs-audit', model: 'opus' }, ACCEPTED)).toEqual({ kind: 'thread', name: 'docs-audit', more: ['opus', 'launching'] })
  })

  test('a thread not known to have started keeps its own row', async () => {
    expect(spawnOf({ ...call, tool: 'SpawnThread', input: { name: 'x', prompt: 'go' }, output: 'Outcome unknown for thread "x": the worker died. Check AgentRegistry before retrying.' })).toBeUndefined()
  })

  test('the line counts them and names every one', async () => {
    const agent = (name: string): Spawn => ({ kind: 'subagent', name, more: [] })
    expect(line([agent('Count the words')])).toBe('Spawned 1 subagent: Count the words')
    expect(line(['A', 'B', 'C', 'D', 'E'].map(agent))).toBe('Spawned 5 subagents: A, B, C, D, E')
    expect(line([{ kind: 'thread', name: 'docs-audit', more: ['opus', 'high', 'mini'] }, { kind: 'thread', name: 'probe', more: ['default model', 'macbook'] }]))
      .toBe('Spawned 2 threads: docs-audit · opus · high · mini, probe · default model · macbook')
  })
})

describe('the spawn line', () => {
  const PLUGIN = 'to-human'
  type Call = { tool_use_id: string; tool: string; input: object; output?: unknown; isRunning: boolean; isErrored: boolean; isInterrupted: boolean }
  const agent = (id: string, description: string, more: Partial<Call> = {}): Call =>
    ({ tool_use_id: id, tool: 'Agent', input: { description, prompt: 'go' }, isRunning: false, isErrored: false, isInterrupted: false, output: { status: 'async_launched' }, ...more })
  const thread = (id: string, name: string, more: Partial<Call> = {}): Call =>
    ({ ...agent(id, ''), tool: 'SpawnThread', input: { name, prompt: 'go', model: 'opus', host: 'mini' }, output: `Started thread ${name} (session 1a2b3c4d on mini): a persistent session.`, ...more })
  const message = ($: Engine, id: string) =>
    $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: id, props: { text: '<message>Hello.</message>', isFirstOfReply: true } })
  const setUp = async ($: Engine, on: On) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    await message($, 'm1')
  }
  const useRow = ($: Engine, props: Call, isExpanded = false) =>
    $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: props.tool_use_id, props: { ...props, isExpanded } } as never)
  const resultRow = ($: Engine, props: Call, isExpanded = false) =>
    $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolResult', requestId: props.tool_use_id,
      props: { tool_use_id: props.tool_use_id, tool: props.tool, output: props.output, isErrored: props.isErrored, isExpanded },
    } as never)
  const rows = async ($: Engine, props: Call, isExpanded = false) => ({ use: await useRow($, props, isExpanded), result: await resultRow($, props, isExpanded) })
  type Row = Awaited<ReturnType<typeof useRow>>
  const lineOf = async (row: Row) => (await row.find({ type: 'Button', key: 'to-human-spawned' }))?.text
  const engines = async (row: Row) => (await row.find({ type: 'Text', text: /^Tool(Use|Result)$/ })) !== undefined

  test('subagents spawned one after another draw one line in the report, and a press unfolds their rows', async ($, on) => {
    await setUp($, on)
    const [first, second] = [await rows($, agent('a1', 'Count the words')), await rows($, agent('a2', 'Check the links'))]

    expect(await lineOf(first.use)).toBe('∷ Spawned 2 subagents: Count the words, Check the links ›')
    expect(await lineOf(second.use)).toBeUndefined()
    for (const row of [first.use, first.result, second.use, second.result]) expect(await engines(row)).toBe(false)

    await first.use.press({ key: 'to-human-spawned' })
    expect(await lineOf(first.use)).toBe('∷ Spawned 2 subagents: Count the words, Check the links')
    for (const row of [first.use, first.result, second.use, second.result]) expect(await engines(row)).toBe(true)

    await first.use.press({ key: 'to-human-spawned' })
    expect(await engines(second.result)).toBe(false)
  })

  test('threads stand in the report on a line of their own, apart from subagents beside them', async ($, on) => {
    await setUp($, on)
    const spawned = await rows($, agent('a1', 'Count the words'))
    const first = await rows($, thread('t1', 'docs-audit'))
    await rows($, thread('t2', 'probe'))

    expect(await lineOf(spawned.use)).toBe('∷ Spawned 1 subagent: Count the words ›')
    expect(await lineOf(first.use)).toBe('∷ Spawned 2 threads: docs-audit · opus · mini, probe · opus · mini ›')
  })

  test('a message or work between two spawns keeps them on lines of their own', async ($, on) => {
    await setUp($, on)
    const first = await rows($, agent('a1', 'Count the words'))
    await message($, 'm2')
    const second = await rows($, agent('a2', 'Check the links'))

    expect(await lineOf(first.use)).toBe('∷ Spawned 1 subagent: Count the words ›')
    expect(await lineOf(second.use)).toBe('∷ Spawned 1 subagent: Check the links ›')
  })

  test('spawns drawn again after a resume stand on their line, though nothing of them changed', async ($, on) => {
    // The transcript the resume reads the rows' places from (`listing` in to-human.test.ts tells its steps).
    const list = ['a1', 'a2'].map((id) => `"type":"tool_use","id":"${id}"`).join('\n')
    on('process.run', (_, e) => {
      const script = e.argv[2] ?? ''
      const stdout = script.startsWith('mktemp') ? '/tmp/places\n' : script.startsWith('tail -c') ? list.slice(Number(e.argv[5]) - 1) : ''
      return { value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    })
    on('classic.SessionStart', () => ({}))
    await setUp($, on)
    for (const id of ['a1', 'a2']) {
      const row = await rows($, agent(id, `Task ${id}`))
      await row.use.unmount()
      await row.result.unmount()
    }
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })

    // The window draws the first alone, then the second under it.
    const first = await rows($, agent('a1', 'Task a1'))
    await rows($, agent('a2', 'Task a2'))
    expect(await lineOf(first.use)).toBe('∷ Spawned 2 subagents: Task a1, Task a2 ›')
  })

  test('a row drawn late between two spawns already drawn parts their line', async ($, on) => {
    await setUp($, on)
    const kept = (uuid: string, block: object) =>
      $.session.append({ door: 'response', uuid, origin: { kind: 'model', model: 'opus' }, message: { type: 'assistant', role: 'assistant', content: [block] } } as never)
    const use = (id: string) => ({ type: 'tool_use', id, name: 'Agent', input: {} })
    await kept('r1', use('a1'))
    await kept('m2', { type: 'text', text: '<message>Hello.</message>' })
    await kept('r2', use('a2'))
    const [first, second] = [await rows($, agent('a1', 'Count the words')), await rows($, agent('a2', 'Check the links'))]
    await message($, 'm2')
    expect(await lineOf(first.use)).toBe('∷ Spawned 1 subagent: Count the words ›')
    expect(await lineOf(second.use)).toBe('∷ Spawned 1 subagent: Check the links ›')
  })

  test('a call still running or failed keeps the row beneath, and one the engine took into its own group takes no line with it', async ($, on) => {
    await setUp($, on)
    // Two calls of one response: rows while it streams, then the engine's group, which no hook sees.
    const streamed = await useRow($, agent('g1', 'Grouped one', { output: undefined }))
    expect(await engines(streamed)).toBe(true)
    await useRow($, agent('g2', 'Grouped two', { output: undefined }))
    const failed = await rows($, agent('a1', 'Bad type', { isErrored: true, output: 'no such agent type' }))
    const next = await rows($, agent('a2', 'Check the links'))

    expect(await engines(failed.use)).toBe(true)
    expect(await engines(failed.result)).toBe(true)
    expect(await lineOf(next.use)).toBe('∷ Spawned 1 subagent: Check the links ›')
  })

  test('a result drawn before its call is hidden once the call is named', async ($, on) => {
    await setUp($, on)
    const result = await resultRow($, agent('a1', 'Count the words'))
    expect(await engines(result)).toBe(true)
    await useRow($, agent('a1', 'Count the words'))
    expect(await engines(result)).toBe(false)
  })

  test('a thread that was refused is working record, its result too', async ($, on) => {
    await setUp($, on)
    const refused = await rows($, thread('t1', 'docs-audit', { isErrored: true, output: 'SpawnThread refused: studio is offline' }))
    expect(await lineOf(refused.use)).toBeUndefined()
    expect(await engines(refused.use)).toBe(false)
    expect(await refused.use.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await engines(refused.result)).toBe(false)
  })

  test('the full transcript and ctrl+o keep the rows', async ($, on) => {
    await setUp($, on)
    const plain = await rows($, agent('a1', 'Count the words'))
    const band = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AbovePrompt', requestId: 'above-prompt', props: { hasSurvey: false, view: {} } } as never)
    await band.press({ key: 'to-human-mode' })
    expect(await lineOf(plain.use)).toBeUndefined()
    expect(await engines(plain.use)).toBe(true)
    expect(await engines(plain.result)).toBe(true)
    await band.press({ key: 'to-human-mode' })

    const whole = await rows($, agent('a2', 'Check the links'), true)
    expect(await engines(whole.use)).toBe(true)
    expect(await engines(whole.result)).toBe(true)
  })
})
