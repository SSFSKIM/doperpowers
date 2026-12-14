import type { EngineInterface, On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { describe, expect, mock, test, tier } from 'claude-code/testing'

import type { InboxEntry } from '../../types/to-human'
import {
  ALL_KEY,
  CANCEL_KEY,
  IMAGE_REFUSAL,
  INBOX_COMMAND,
  INBOX_READS_ENV,
  KEPT_READ,
  NEXT_KEY,
  READ_KEY,
  REPLY_KEY,
  droppedAs,
  isInboxReadsEnabled,
  markReplied,
  mergedEntries,
  newInbox,
  nextOf,
  readAll,
  readEntry,
  readThrough,
  registerInbox,
  storedEntries,
  storedInbox,
} from '../../hooks/mods/inbox'
import { MESSAGE_TOOL, RELAYED_COMPONENT, REPLY, REPLY_COMPONENT, REPLY_LINE, relayedText, replyText } from '../../hooks/mods/message'
import { newView } from '../../hooks/mods/to-human'

// The kit runs tests with the timer the hooks' declarations leave out.
declare const setTimeout: (callback: (value?: unknown) => void, ms: number) => unknown

/** Lets work the hooks left running unawaited settle. */
const settle = async () => {
  for (let i = 0; i < 5; i += 1) await new Promise((resolve) => setTimeout(resolve, 0))
}

tier('user')

const main = (id: string, at: number): InboxEntry => ({ id, kind: 'main', at })
const sub = (id: string, at: number) => ({ id, kind: 'subagent' as const, at, agentId: 'agent-1', task: 'Fix the parser' })
const readIds = (entries: InboxEntry[]) => entries.filter((entry) => entry.read === true).map((entry) => entry.id)

describe("the inbox's rules", () => {
  test("the person's prompt reads the main session's messages sent before it, never a subagent's", () => {
    const entries = [main('m1', 1), sub('s1', 2), main('m2', 3)]
    expect(readThrough(entries, 2)).toBe(true)
    expect(readIds(entries)).toEqual(['m1'])
    expect(readThrough(entries, 2)).toBe(false)
  })

  test("[ read ] on a main-session message reads it and every one before it; on a subagent's, that one alone", () => {
    const entries = [main('m1', 1), sub('s1', 2), main('m2', 3), main('m3', 4)]
    expect(readEntry(entries, 'm2')).toBe(true)
    expect(readIds(entries)).toEqual(['m1', 'm2'])
    expect(readEntry(entries, 's1')).toBe(true)
    expect(readIds(entries)).toEqual(['m1', 's1', 'm2'])
    expect(readEntry(entries, 'gone')).toBe(false)
  })

  test('read all reads every message; a reply reads its message and says so', () => {
    const entries = [main('m1', 1), sub('s1', 2)]
    expect(markReplied(entries, 's1')).toBe(true)
    expect(entries[1]).toMatchObject({ read: true, replied: true })
    expect(readAll(entries)).toBe(true)
    expect(readAll(entries)).toBe(false)
  })

  test('two copies merge by id, read or replied where either says so, every unread kept and the newest read', () => {
    const own = [main('m1', 1), { ...sub('s1', 2), read: true as const, replied: true as const }]
    const theirs = [{ ...main('m1', 1), read: true as const }, sub('s1', 2), main('m0', 0)]
    expect(mergedEntries(own, theirs)).toEqual([main('m0', 0), { ...main('m1', 1), read: true }, { ...sub('s1', 2), read: true, replied: true }])
    const many = Array.from({ length: KEPT_READ + 5 }, (_, i) => ({ ...main(`r${i}`, i), read: true as const }))
    const kept = mergedEntries([...many, main('unread', -1)], [])
    expect(kept).toHaveLength(KEPT_READ + 1)
    expect(kept[0]?.id).toBe('unread')
    expect(kept[1]?.id).toBe('r5')
  })

  test('[ next ] goes on from the message it brought into view last to the next unread, then round to the oldest', () => {
    const entries = [main('m1', 1), sub('s1', 2), { ...main('m2', 3), read: true as const }, sub('s2', 4)]
    expect(nextOf(entries, undefined)?.id).toBe('m1')
    expect(nextOf(entries, 'm1')?.id).toBe('s1')
    expect(nextOf(entries, 's1')?.id).toBe('s2')
    expect(nextOf(entries, 's2')?.id).toBe('m1')
    // From one read since, or no longer kept.
    expect(nextOf(entries, 'm2')?.id).toBe('s2')
    expect(nextOf(entries, 'gone')?.id).toBe('m1')
    expect(nextOf([{ ...main('m1', 1), read: true }], 'm1')).toBeUndefined()
  })

  test('a file holds shape 1 and its well-formed entries (plus optional reads flag); anything else is no inbox', () => {
    expect(storedEntries(JSON.stringify({ shape: 1, entries: [main('m1', 1), { id: 's1', kind: 'subagent', at: 2 }, { id: 3 }] }))).toEqual([main('m1', 1)])
    expect(storedInbox(JSON.stringify({ shape: 1, reads: true, entries: [main('m1', 1)] }))).toEqual({ reads: true, entries: [main('m1', 1)] })
    expect(storedInbox(JSON.stringify({ shape: 1, reads: false, entries: [] }))).toEqual({ reads: false, entries: [] })
    expect(storedInbox(JSON.stringify({ shape: 1, reads: 'yes', entries: [] }))).toEqual({ entries: [] })
    expect(storedEntries(JSON.stringify({ shape: 2, entries: [] }))).toBeUndefined()
    expect(storedEntries('{')).toBeUndefined()
  })

  test('ENABLE_INBOX_READS defaults to off and turns on only for 1/true/on', () => {
    expect(INBOX_READS_ENV).toBe('ENABLE_INBOX_READS')
    for (const off of [undefined, '', '0', 'false', 'off', 'no', 'random']) expect(isInboxReadsEnabled(off)).toBe(false)
    for (const on of ['1', 'true', 'TRUE', 'on', ' On ']) expect(isInboxReadsEnabled(on)).toBe(true)
  })
})

describe('the inbox in a session', () => {
  const PLUGIN = 'to-human'
  const BAND = { hasSurvey: false, isWorking: false, isCollapsed: false, maxRows: 5, bodyColumns: 80, scroll: { offset: 0, bodyRows: 5 }, view: {} }
  const DIR = '/home/.claude/to-human/inbox'
  const FILE = `${DIR}/s1.json`

  /**
   * The engine beneath the plugin: a session `s1` with a configuration
   * directory, an in-memory file system the inbox keeps its file in (`mv`
   * moves within it), the prompt box (`draft`), the sends, and the toasts.
   */
  function engine(on: On, { send = () => ({ isDelivered: true }) as unknown, files = {} as Record<string, string>, env = { ENABLE_INBOX_READS: '1' } as Record<string, string | undefined> } = {}) {
    mock.env(on, { HOME: '/home', ...env })
    mock.store(on)
    const clock = mock.clock(on)
    const session = mock.session(on)
    const disk = new Map(Object.entries(files))
    const box = { draft: '' }
    const sent: { to: unknown; text: string }[] = []
    const toasts: string[] = []
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    on('ui.log', () => ({ value: undefined }))
    on('session.start', (_, e) => ({ cwd: e.cwd }))
    on('prompt.submit', (_, e) => ({ text: e.text }))
    on('session.id', () => ({ value: 's1' }))
    on('agent.list', () => ({ value: [{ id: 'agent-1', description: 'Fix the parser', type: 'general-purpose', kind: 'local_agent' }] }) as never)
    on('fs.exists', (_, e) => ({ value: disk.has((e as { path: string }).path) }) as never)
    on('fs.read', (_, e) => ({ value: disk.get((e as { path: string }).path) ?? '' }) as never)
    on('fs.write', (_, e) => (disk.set((e as { path: string }).path, (e as { text: string }).text), { value: undefined }) as never)
    on('process.run', (_, e) => {
      const argv = (e as { argv: string[] }).argv
      if (argv[0] === 'mv') {
        disk.set(argv[3] as string, disk.get(argv[2] as string) ?? '')
        disk.delete(argv[2] as string)
      }
      return { value: { exitCode: argv[0] === 'mv' ? 0 : 1, stdout: '', stderr: '' } } as never
    })
    on('prompt.read', () => ({ value: { text: box.draft, cursor: box.draft.length } }) as never)
    on('prompt.fill', (_, e) => ((box.draft = e.text), { isFilled: true, text: e.text, cursor: e.text.length }) as never)
    on('session.send', (_, e) => (sent.push({ to: e.to, text: e.text }), send()) as never)
    on('ui.toast', (_, e) => (toasts.push(String((e as { text?: string }).text)), { value: undefined }) as never)
    return { clock, session, disk, box, sent, toasts }
  }

  /** A main-session message sent through the tool, its row drawn (which turns the view on). */
  async function mainMessage($: Engine, id: string, text: string) {
    await $.tool.call({ tool: MESSAGE_TOOL, tool_use_id: id, text } as never)
    return $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: id,
      props: { tool_use_id: id, tool: MESSAGE_TOOL, input: { text }, isRunning: false, isErrored: false, isInterrupted: false, output: 'sent' },
    } as never)
  }

  /** A subagent's message relayed to main, and its row as the terminal draws it. */
  async function relayed($: Engine, rig: ReturnType<typeof engine>, id: string, text: string) {
    await $.tool.call({ tool: MESSAGE_TOOL, tool_use_id: id, text, agentId: 'agent-1' } as never)
    const notice = rig.session.appended().filter((row) => row.door === 'note').at(-1)!
    const props = { text: relayedText('Fix the parser', text), data: { from: 'Fix the parser', agentId: 'agent-1', type: 'general-purpose' } }
    const draw = () => $.ui.render({ surface: 'terminal', plugin: PLUGIN, component: RELAYED_COMPONENT, requestId: `row:${notice.uuid}`, props } as never)
    return { uuid: notice.uuid, draw }
  }

  const band = ($: Engine) => $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AbovePrompt', props: BAND } as never)
  const typed = ($: Engine, text: string) => $.prompt.submit({ text, origin: { kind: 'composer' }, wait: false } as never)

  test("a main-session message is counted unread above the prompt until the person's own prompt passes it", async ($, on) => {
    const rig = engine(on)
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    const row = await mainMessage($, 'toolu_m1', 'Done.')
    expect(await row.find({ type: 'Button', text: 'read' })).toBeDefined()
    expect(await row.find({ type: 'Button', text: 'reply' })).toBeUndefined()
    const above = await band($)
    expect(await above.find({ type: 'Text', text: '1 unread message · ' })).toBeDefined()
    expect(await above.find({ type: 'Button', text: 'next' })).toBeDefined()
    expect(await above.find({ type: 'Button', text: 'read all' })).toBeDefined()

    // A plugin's prompt is not the person's: nothing is read.
    await $.prompt.submit({ text: 'The sminos plugin sent a message.', origin: { kind: 'plugin', name: 'sminos' }, wait: false } as never)
    expect(await (await band($)).find({ type: 'Text', text: '1 unread message · ' })).toBeDefined()
    await typed($, 'Thanks, go on.')
    expect(await (await band($)).find({ type: 'Button', text: 'next' })).toBeUndefined()
    expect(await row.find({ type: 'Button', text: 'read' })).toBeUndefined()
    // Kept in the session's file, as read.
    await rig.clock.advance(0)
    expect(storedEntries(rig.disk.get(FILE) ?? '')).toEqual([expect.objectContaining({ id: 'toolu_m1', kind: 'main', read: true })])
  })

  /** sminos' row of the band while an ask is open, as the engine hands it over settled: the task board's line, then the ask's, then the engine's own row. */
  const askRow = (after: unknown[] = []) => ({
    plugin: 'sminos',
    tree: {
      type: 'Box', props: { flexDirection: 'column' }, children: [
        { type: 'Text', props: { dimColor: true }, children: ['2 open tasks for you · a line longer than the ask'] },
        { type: 'Box', children: [
          { type: 'Text', props: { dimColor: true }, children: ['1 open question · '] },
          { type: 'Button', props: { key: 'ask-answer:a1', label: 'answer' } },
          { type: 'Text', children: [' '] },
          { type: 'Button', props: { key: 'ask-dismiss:a1', label: 'dismiss' } },
        ] },
        { type: 'engine', ref: 2 },
        ...after,
      ],
    },
  })
  const ownRow = { plugin: PLUGIN, tree: { type: 'Text', children: ['to-human view'] } }
  const otherRow = { plugin: 'antigravity', tree: { type: 'Text', children: ['neon'] } }

  /**
   * The band's arrangement: `arrange` draws it, answering what the hook
   * answered and the plugins of the rows the engine beneath was handed, in the
   * order handed; `undefined` where nothing reached it.
   */
  function arrangement($: Engine, on: On) {
    let stacked: string[] | undefined
    on('ui.render', { component: 'AbovePromptList' }, (_, e) => {
      stacked = e.props.rows.map((row) => row.plugin)
      return { type: 'Text', children: [`stack of ${stacked.join(',')}`] } as never
    })
    return async (rows: unknown[], { surface = 'terminal', bodyColumns = 120 } = {}) => {
      stacked = undefined
      const tree = await $.ui.render({ surface, component: 'AbovePromptList', requestId: 'band', props: { ...BAND, bodyColumns, rows } } as never)
      return { stacked, drawn: JSON.stringify(tree) }
    }
  }

  test("the count sits at the end of the ask's line, its row moved to stand right above the view's line", async ($, on) => {
    engine(on)
    const arrange = arrangement($, on)
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await mainMessage($, 'toolu_m1', 'Done.')
    const { stacked, drawn } = await arrange([ownRow, askRow(), otherRow])
    // This plugin's row is drawn by the wrapper; the ask's row is the stack's last.
    expect(stacked).toEqual(['antigravity', 'sminos'])
    // `1 open question · [ answer ] [ dismiss ]` is 40 cells; the count starts three past it.
    expect(drawn).toContain('"position":"absolute","bottom":0,"left":43')
    expect(drawn).toContain('1 unread message · ')
    expect(drawn.indexOf('"read all"')).toBeLessThan(drawn.indexOf('"next"'))
    expect(drawn).toContain('full transcript')
  })

  test("without an ask's line it can sit beside, the band only moves this plugin's row last", async ($, on) => {
    engine(on)
    const arrange = arrangement($, on)
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await mainMessage($, 'toolu_m1', 'Done.')
    // No ask open.
    expect((await arrange([ownRow, otherRow])).stacked).toEqual(['antigravity', PLUGIN])
    // The ask's line is not its row's last.
    expect((await arrange([ownRow, askRow([{ type: 'Text', children: ['a line after the ask'] }])])).stacked).toEqual(['sminos', PLUGIN])
    // The two would not fit across the band (40 + 3 + 40 cells).
    expect((await arrange([ownRow, askRow()], { bodyColumns: 82 })).stacked).toEqual(['sminos', PLUGIN])
    expect((await arrange([ownRow, askRow()], { bodyColumns: 83 })).drawn).toContain('"left":43')
    // Off the terminal the band is the engine's.
    expect((await arrange([ownRow, askRow()], { surface: 'desktop' })).stacked).toEqual([PLUGIN, 'sminos'])
  })

  test("with nothing unread, the ask keeps its line and this plugin's row stands last", async ($, on) => {
    engine(on)
    const arrange = arrangement($, on)
    await mainMessage($, 'toolu_m1', 'Done.')
    await typed($, 'ok')
    const { stacked, drawn } = await arrange([ownRow, askRow()])
    expect(stacked).toEqual(['sminos', PLUGIN])
    expect(drawn).not.toContain('unread')
  })

  test("a subagent's message stays unread past the person's prompt, until its own [ read ]", async ($, on) => {
    const rig = engine(on)
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await mainMessage($, 'toolu_m0', 'Starting.')
    const message = await relayed($, rig, 'toolu_s1', 'The **gh** login expired.')
    const drawn = JSON.stringify(await message.draw())
    expect(drawn).toContain(JSON.stringify(`${READ_KEY}${message.uuid}`))
    expect(drawn).toContain(JSON.stringify(`${REPLY_KEY}${message.uuid}`))
    await typed($, 'ok')
    expect(await (await band($)).find({ type: 'Text', text: '1 unread message · ' })).toBeDefined()

    await $.ui.press({ plugin: PLUGIN, key: `${READ_KEY}${message.uuid}` } as never)
    expect(await (await band($)).find({ type: 'Button', text: 'next' })).toBeUndefined()
    // Read, its bullet dims and its buttons are gone.
    const after = JSON.stringify(await message.draw())
    expect(after).not.toContain('"type":"Button"')
    expect(after).toContain('"dimColor":true},"children":["● "]')
  })

  test('[ read all ] reads every message', async ($, on) => {
    const rig = engine(on)
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await mainMessage($, 'toolu_m1', 'One.')
    const message = await relayed($, rig, 'toolu_s1', 'Two.')
    await message.draw()
    const above = await band($)
    expect(await above.find({ type: 'Text', text: '2 unread messages · ' })).toBeDefined()
    await above.press({ key: ALL_KEY })
    expect(await (await band($)).find({ type: 'Button', text: 'next' })).toBeUndefined()
  })

  test("a reply goes to the subagent, headed as the person's, and is kept in main under their name", async ($, on) => {
    const rig = engine(on)
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await mainMessage($, 'toolu_m0', 'Starting.')
    const message = await relayed($, rig, 'toolu_s1', 'Which database?')
    await message.draw()
    await $.ui.press({ plugin: PLUGIN, key: `${REPLY_KEY}${message.uuid}` } as never)
    const above = await band($)
    expect(await above.find({ type: 'Text', text: '↳ replying to subagent "Fix the parser"' })).toBeDefined()
    expect(await above.find({ type: 'Button', text: 'cancel' })).toBeDefined()
    expect(JSON.stringify(await message.draw())).toContain(JSON.stringify(' · replying'))

    // Submitted (the form a draft holding a paste takes: the key passes it on), it is dropped and sent.
    rig.box.draft = 'Use the staging one.'
    expect(await typed($, 'Use the staging one.')).toEqual({ drop: droppedAs('Fix the parser') })
    await rig.clock.advance(0)
    await settle()
    expect(rig.sent).toEqual([{ to: 'agent-1', text: `${REPLY_LINE}\n\nUse the staging one.` }])
    expect(rig.box.draft).toBe('')
    const kept = rig.session.appended().find((row) => (row.message as { name?: string }).name === REPLY)!
    expect(kept.message).toMatchObject({ type: 'system', content: [{ type: 'text', text: replyText('Fix the parser', 'Use the staging one.') }], data: { to: 'Fix the parser', agentId: 'agent-1', replyTo: message.uuid } })
    const props = { text: replyText('Fix the parser', 'Use the staging one.'), data: (kept.message as { data?: unknown }).data }
    const reply = JSON.stringify(await $.ui.render({ surface: 'terminal', plugin: PLUGIN, component: REPLY_COMPONENT, requestId: `row:${kept.uuid}`, props } as never))
    expect(reply).toContain(JSON.stringify(' · replied to subagent "Fix the parser"'))
    expect(reply).toContain(JSON.stringify('Use the staging one.'))
    expect(reply).not.toContain('You replied')
    // The message is read and says it was replied to; the prompt is the main session's again.
    const after = JSON.stringify(await message.draw())
    expect(after).toContain(JSON.stringify(' · replied'))
    expect(after).not.toContain('"type":"Button"')
    expect(await (await band($)).find({ type: 'Button', text: 'cancel' })).toBeUndefined()
    expect(await typed($, 'Next step.')).toEqual({ text: 'Next step.' })
  })

  test('a reply holding an image is refused at its submission: a send carries text alone', async ($, on) => {
    const rig = engine(on)
    await mainMessage($, 'toolu_m0', 'Starting.')
    const message = await relayed($, rig, 'toolu_s1', 'Send the screenshot.')
    await message.draw()
    await $.ui.press({ plugin: PLUGIN, key: `${REPLY_KEY}${message.uuid}` } as never)
    const image = await $.prompt.submit({ text: 'Here.', origin: { kind: 'composer' }, wait: false, attachments: [{ id: 'i1', kind: 'image' }] } as never)
    expect(image).toEqual({ drop: IMAGE_REFUSAL })
    await rig.clock.advance(0)
    expect(rig.sent).toEqual([])
    expect(await (await band($)).find({ type: 'Button', text: 'cancel' })).toBeDefined()
  })

  test('[ cancel ] turns the prompt back to the main session', async ($, on) => {
    const rig = engine(on)
    await mainMessage($, 'toolu_m0', 'Starting.')
    const message = await relayed($, rig, 'toolu_s1', 'Which?')
    await message.draw()
    await $.ui.press({ plugin: PLUGIN, key: `${REPLY_KEY}${message.uuid}` } as never)
    await (await band($)).press({ key: CANCEL_KEY })
    expect(await (await band($)).find({ type: 'Button', text: 'cancel' })).toBeUndefined()
    expect(await typed($, 'For the main session.')).toEqual({ text: 'For the main session.' })
    await rig.clock.advance(0)
    expect(rig.sent).toEqual([])
  })

  test('a reply that does not reach the subagent goes back into the prompt, which still replies, and a toast says why', async ($, on) => {
    const rig = engine(on, { send: () => ({ isDelivered: false, reason: 'no agent named agent-1' }) })
    await mainMessage($, 'toolu_m0', 'Starting.')
    const message = await relayed($, rig, 'toolu_s1', 'Which?')
    await message.draw()
    await $.ui.press({ plugin: PLUGIN, key: `${REPLY_KEY}${message.uuid}` } as never)
    await typed($, 'This one.')
    await rig.clock.advance(0)
    await settle()
    expect(rig.box.draft).toBe('This one.')
    expect(rig.toasts.some((text) => text.includes('no agent named agent-1'))).toBe(true)
    expect(rig.session.appended().some((row) => (row.message as { name?: string }).name === REPLY)).toBe(false)
    expect(await (await band($)).find({ type: 'Button', text: 'cancel' })).toBeDefined()
  })

  test('a session that starts over takes its inbox up from its file', async ($, on) => {
    const stored = { shape: 1, entries: [{ ...sub('r1', 1), id: 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee' }, { ...main('toolu_old', 0), read: true }] }
    engine(on, { files: { [FILE]: JSON.stringify(stored) } })
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await mainMessage($, 'toolu_m0', 'Starting.')
    const above = await band($)
    expect(await above.find({ type: 'Text', text: '2 unread messages · ' })).toBeDefined()
  })

  test('a headless session keeps no inbox', async ($, on) => {
    const rig = engine(on)
    await $.session.start({ cwd: '/work', isInteractive: false } as never)
    await mainMessage($, 'toolu_m0', 'Done.')
    expect(await (await band($)).find({ type: 'Button', text: 'next' })).toBeUndefined()
    await rig.clock.advance(0)
    expect(rig.disk.has(FILE)).toBe(false)
  })

  test('with ENABLE_INBOX_READS unset or 0 (default), unread tracking is off and no file is written, while subagent [ reply ] still works', async ($, on) => {
    const rig = engine(on, { env: { ENABLE_INBOX_READS: '0' } })
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    const row = await mainMessage($, 'toolu_m1', 'Done.')
    expect(await row.find({ type: 'Button', text: 'read' })).toBeUndefined()
    expect(await (await band($)).find({ type: 'Button', text: 'read all' })).toBeUndefined()
    expect(await (await band($)).find({ type: 'Button', text: 'next' })).toBeUndefined()

    const message = await relayed($, rig, 'toolu_s1', 'Which branch?')
    const drawn = JSON.stringify(await message.draw())
    expect(drawn).not.toContain(JSON.stringify(`${READ_KEY}${message.uuid}`))
    expect(drawn).toContain(JSON.stringify(`${REPLY_KEY}${message.uuid}`))
    expect(await (await band($)).find({ type: 'Text', text: 'unread' })).toBeUndefined()

    await $.ui.press({ plugin: PLUGIN, key: `${REPLY_KEY}${message.uuid}` } as never)
    expect(await (await band($)).find({ type: 'Text', text: '↳ replying to subagent "Fix the parser"' })).toBeDefined()
    expect(JSON.stringify(await message.draw())).toContain(JSON.stringify(' · replying'))
    rig.box.draft = 'Use main.'
    expect(await typed($, 'Use main.')).toEqual({ drop: droppedAs('Fix the parser') })
    await rig.clock.advance(0)
    await settle()
    expect(rig.sent).toEqual([{ to: 'agent-1', text: `${REPLY_LINE}\n\nUse main.` }])
    expect(rig.session.appended().some((r) => (r.message as { name?: string }).name === REPLY)).toBe(true)
    expect(JSON.stringify(await message.draw())).toContain(JSON.stringify(' · replied'))
    expect(rig.disk.has(FILE)).toBe(false)
  })

  test('/inbox on enables unread tracking mid-session without retroactively flagging earlier messages, and /inbox off disables it', async ($, on) => {
    const rig = engine(on, { env: {} })
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    const earlier = await mainMessage($, 'toolu_m0', 'Before.')
    expect(await earlier.find({ type: 'Button', text: 'read' })).toBeUndefined()

    await $.command.run({ command: INBOX_COMMAND, args: 'on' } as never)
    await settle()
    expect(rig.toasts.at(-1)).toContain('Inbox reads enabled')
    // Earlier message was never added; band stays empty until a new message arrives.
    expect(await earlier.find({ type: 'Button', text: 'read' })).toBeUndefined()
    expect(await (await band($)).find({ type: 'Button', text: 'read all' })).toBeUndefined()
    expect(storedInbox(rig.disk.get(FILE) ?? '')).toEqual({ reads: true, entries: [] })

    const after = await mainMessage($, 'toolu_m1', 'After.')
    expect(await after.find({ type: 'Button', text: 'read' })).toBeDefined()
    expect(await (await band($)).find({ type: 'Text', text: '1 unread message · ' })).toBeDefined()

    // `/inbox` with no args toggles off.
    await $.command.run({ command: INBOX_COMMAND, args: '' } as never)
    await settle()
    expect(rig.toasts.at(-1)).toContain('Inbox reads disabled')
    expect(await after.find({ type: 'Button', text: 'read' })).toBeUndefined()
    expect(await (await band($)).find({ type: 'Button', text: 'read all' })).toBeUndefined()
    expect(storedInbox(rig.disk.get(FILE) ?? '')?.reads).toBe(false)

    // `/inbox status` reports without changing state; unknown arg shows usage.
    await $.command.run({ command: INBOX_COMMAND, args: 'status' } as never)
    expect(rig.toasts.at(-1)).toContain('Inbox reads: off')
    await $.command.run({ command: INBOX_COMMAND, args: 'bogus' } as never)
    expect(rig.toasts.at(-1)).toContain('Usage: /inbox')
  })

  test('a resumed session restores its /inbox on choice from its file even when ENABLE_INBOX_READS=0', async ($, on) => {
    const stored = { shape: 1, reads: true, entries: [{ ...sub('r1', 1), id: 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee' }] }
    engine(on, { env: { ENABLE_INBOX_READS: '0' }, files: { [FILE]: JSON.stringify(stored) } })
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await settle()
    await mainMessage($, 'toolu_m0', 'Starting.')
    const above = await band($)
    expect(await above.find({ type: 'Text', text: '2 unread messages · ' })).toBeDefined()
  })

  test('a resumed session restores its /inbox off choice from its file even when ENABLE_INBOX_READS=1', async ($, on) => {
    const stored = { shape: 1, reads: false, entries: [{ ...sub('r1', 1), id: 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee' }] }
    engine(on, { env: { ENABLE_INBOX_READS: '1' }, files: { [FILE]: JSON.stringify(stored) } })
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await settle()
    const row = await mainMessage($, 'toolu_m0', 'Starting.')
    expect(await row.find({ type: 'Button', text: 'read' })).toBeUndefined()
    expect(await (await band($)).find({ type: 'Button', text: 'read all' })).toBeUndefined()
  })

  test('explicit /inbox off persists even when ENABLE_INBOX_READS=0 so resuming under ENABLE_INBOX_READS=1 stays off', async ($, on) => {
    const rig = engine(on, { env: { ENABLE_INBOX_READS: '0' } })
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await $.command.run({ command: INBOX_COMMAND, args: 'off' } as never)
    await settle()
    expect(storedInbox(rig.disk.get(FILE) ?? '')).toEqual({ reads: false, entries: [] })
  })

  test('re-enabling /inbox on marks pre-existing unread entries read so they never resurface, while redundant /inbox on keeps current unreads', async ($, on) => {
    const oldFile = { shape: 1, entries: [main('toolu_old', 1), sub('r1', 2)] }
    const rig = engine(on, { env: { ENABLE_INBOX_READS: '0' }, files: { [FILE]: JSON.stringify(oldFile) } })
    await $.session.start({ cwd: '/work', isInteractive: true } as never)
    await settle()
    // Enabling from off establishes a forward-only baseline: old entries do not appear unread and are persisted as read.
    await $.command.run({ command: INBOX_COMMAND, args: 'on' } as never)
    await settle()
    expect(await (await band($)).find({ type: 'Button', text: 'read all' })).toBeUndefined()
    const saved = storedInbox(rig.disk.get(FILE) ?? '')
    expect(saved?.reads).toBe(true)
    expect(saved?.entries.every((entry) => entry.read === true)).toBe(true)

    // A new message sent while on is unread, and redundant `/inbox on` leaves it unread.
    await mainMessage($, 'toolu_new', 'Fresh.')
    expect(await (await band($)).find({ type: 'Text', text: '1 unread message · ' })).toBeDefined()
    await $.command.run({ command: INBOX_COMMAND, args: 'on' } as never)
    await settle()
    expect(await (await band($)).find({ type: 'Text', text: '1 unread message · ' })).toBeDefined()

    // Turning off then back on again does not resurrect `toolu_new` as unread.
    await $.command.run({ command: INBOX_COMMAND, args: 'off' } as never)
    await settle()
    await $.command.run({ command: INBOX_COMMAND, args: 'on' } as never)
    await settle()
    expect(await (await band($)).find({ type: 'Button', text: 'read all' })).toBeUndefined()
  })
})

/**
 * The inbox's keys, which no test's `$` raises (the terminal raises `ui.key`
 * alone): its hooks registered on their own and called as the terminal calls
 * them, over an engine of the prompt box, the clock's waits and the sends.
 */
describe('the keys while the prompt replies', () => {
  type Event = Record<string, unknown>
  type Handler = (engine: EngineInterface, e: Event, next: (e: Event) => Promise<unknown>) => Promise<unknown>

  type Options = {
    send?: (box: { draft: string }, inbox: ReturnType<typeof newInbox>) => unknown
    readMs?: number
    files?: Record<string, string>
    env?: Record<string, string | undefined>
    readsOn?: boolean
    state?: Map<string, unknown>
  }
  const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

  function keys({ send = () => ({ isDelivered: true }), readMs = 0, files = {}, env = { ENABLE_INBOX_READS: '1' }, readsOn = true, state = new Map() }: Options = {}) {
    const hooks: { event: string; matcher: Event; handler: Handler }[] = []
    const on = ((event: string, ...rest: unknown[]) => {
      hooks.push({ event, matcher: rest.length > 1 ? (rest[0] as Event) : {}, handler: rest[rest.length - 1] as Handler })
    }) as unknown as On
    const inbox = newInbox()
    inbox.readsOn = readsOn
    inbox.envReadsOn = readsOn
    registerInbox(on, newView(() => true), inbox)
    const box = { draft: '' }
    const sent: string[] = []
    const appended: unknown[] = []
    const toasts: string[] = []
    const later: (() => void)[] = []
    const commands: unknown[] = []
    const engine = {
      prompt: {
        read: async () => (await sleep(readMs), { text: box.draft, cursor: box.draft.length }),
        fill: async ({ text }: { text: string }) => ((box.draft = text), { isFilled: true, text, cursor: text.length }),
      },
      clock: { after: (_: number, run: () => void) => (later.push(run), { cancel: () => {} }) },
      command: { register: async (spec: unknown) => (commands.push(spec), { command: '', dispose: async () => {} }) },
      state: {
        get: async (ref: { plugin: string; key: string }) => ({ value: state.get(`${ref.plugin}:${ref.key}`) }),
        set: async (ref: { plugin: string; key: string }, value: unknown) => (state.set(`${ref.plugin}:${ref.key}`, value), { version: 1 }),
      },
      session: {
        send: async ({ text }: { text: string }) => (sent.push(text), send(box, inbox)),
        append: async ({ message }: { message: unknown }) => (appended.push(message), { uuid: 'reply-1', message }),
        id: async () => 's1',
      },
      env: { get: async (name: string) => (name === 'HOME' ? '/home' : env[name]) },
      fs: {
        exists: async (path: string) => path in files,
        read: async (path: string) => (await sleep(5), files[path] ?? ''),
        write: async () => {},
      },
      process: { run: async () => ({ exitCode: 0, stdout: '', stderr: '' }) },
      ui: { invalidate: () => {}, log: () => {}, toast: (text: string) => toasts.push(text), scroll: async (args: unknown) => (scrolled.push(args), {}) },
    } as unknown as EngineInterface
    const scrolled: unknown[] = []
    const target = { ...sub('s1', 1) }
    inbox.entries.push(target)
    inbox.replyTo = target
    /** Raises the key as the terminal does; whether it went on past the hook. */
    const key = async (name: string, e: Event = {}) => {
      const hook = hooks.find((h) => h.event === 'ui.key' && h.matcher.key === name)!
      let isPassed = false
      await hook.handler(engine, { component: 'Prompt', requestId: 'site:prompt', key: name, ...e }, async () => ((isPassed = true), {}))
      return isPassed
    }
    /** A press of one of the inbox's controls on the terminal. */
    const press = async (element: string) => {
      const hook = hooks.find((h) => h.event === 'ui.press')!
      await hook.handler(engine, { surface: 'terminal', element }, async () => ({}))
    }
    /** Raises the hook of `event` the inbox registered, as the engine does, `next` answering `answer`. */
    const raise = (event: string, e: Event, answer: unknown = {}) =>
      hooks.find((h) => h.event === event)!.handler(engine, e, async () => answer)
    return { inbox, box, sent, appended, toasts, later, scrolled, commands, state, key, press, raise }
  }

  test("Enter on a draft of typed text takes the key and sends it, once the hook has answered", async () => {
    const rig = keys()
    rig.box.draft = 'Use the staging one.'
    expect(await rig.key('return', { action: 'chat:submit' })).toBe(false)
    expect(rig.sent).toEqual([])
    rig.later.forEach((run) => run())
    await settle()
    expect(rig.sent).toEqual([`${REPLY_LINE}\n\nUse the staging one.`])
    expect(rig.box.draft).toBe('')
    expect(rig.inbox.replyTo).toBeUndefined()
    expect(rig.inbox.entries[0]).toMatchObject({ read: true, replied: true })
  })

  test('Enter goes on for a paste or an image the draft holds, a slash command, a modifier, or another action', async () => {
    for (const [draft, e] of [
      ['Here: [Pasted text #1 +40 lines]', { action: 'chat:submit' }],
      ['[Image #1] this', { action: 'chat:submit' }],
      ['/compact', { action: 'chat:submit' }],
      ['A newline', { action: 'chat:submit', shift: true }],
      ['@src/ma', { action: 'autocomplete:accept' }],
    ] as const) {
      const rig = keys()
      rig.box.draft = draft
      expect(await rig.key('return', e)).toBe(true)
      expect(rig.later).toEqual([])
    }
  })

  test('Enter on an empty or blank draft while replying sends nothing and reads nothing', async () => {
    const rig = keys()
    for (const draft of ['', '  \n']) {
      rig.box.draft = draft
      expect(await rig.key('return', { action: 'chat:submit' })).toBe(false)
    }
    expect(rig.later).toEqual([])
    expect(rig.scrolled).toEqual([])
    expect(rig.inbox.entries[0]?.read).toBeUndefined()
  })

  test('Escape turns the prompt back to the main session, and then is the engine\'s again', async () => {
    const rig = keys()
    expect(await rig.key('escape')).toBe(false)
    expect(rig.inbox.replyTo).toBeUndefined()
    expect(await rig.key('escape')).toBe(true)
    rig.box.draft = 'For the main session.'
    expect(await rig.key('return', { action: 'chat:submit' })).toBe(true)
  })

  test('[ next ] brings each unread message into view in turn, a call\'s row and a relayed row each by its id', async () => {
    const rig = keys()
    rig.inbox.entries.unshift({ id: 'toolu_m1', kind: 'main', at: 0, read: true })
    await rig.press(NEXT_KEY)
    expect(rig.scrolled).toEqual([{ to: { requestId: 's1' }, block: 'start' }])
    rig.inbox.entries.unshift({ id: 'toolu_m0', kind: 'main', at: -1 })
    await rig.press(NEXT_KEY)
    expect(rig.scrolled.at(-1)).toEqual({ to: { requestId: 'toolu_m0' }, block: 'start' })
    await rig.press(NEXT_KEY)
    expect(rig.scrolled.at(-1)).toEqual({ to: { requestId: 's1' }, block: 'start' })
  })

  test('on an empty prompt with a message unread, ctrl+L is [ next ] and Enter is [ read all ]', async () => {
    const rig = keys()
    rig.inbox.replyTo = undefined
    rig.inbox.entries.push({ id: 'toolu_m1', kind: 'main', at: 2 })
    // Asked before the hook answers: the scroll is the person's, and the key's 50 ms are not spent on it.
    expect(await rig.key('l', { ctrl: true, action: 'chat:clearInput' })).toBe(false)
    expect(rig.scrolled).toEqual([{ to: { requestId: 's1' }, block: 'start' }])
    expect(await rig.key('l', { ctrl: true, action: 'chat:clearInput' })).toBe(false)
    expect(rig.scrolled.at(-1)).toEqual({ to: { requestId: 'toolu_m1' }, block: 'start' })
    expect(await rig.key('return', { action: 'chat:submit' })).toBe(false)
    expect(rig.inbox.entries.every((entry) => entry.read === true)).toBe(true)
    // Nothing unread: both keys are the engine's again.
    expect(await rig.key('return', { action: 'chat:submit' })).toBe(true)
    expect(await rig.key('l', { ctrl: true, action: 'chat:clearInput' })).toBe(true)
    expect(rig.scrolled).toHaveLength(2)
    expect(rig.later).toEqual([])
  })

  test('with text in the prompt, a modifier, another action, a late read or a headless session, the keys are the engine\'s', async () => {
    const rig = keys()
    rig.inbox.replyTo = undefined
    rig.box.draft = 'Go on.'
    expect(await rig.key('return', { action: 'chat:submit' })).toBe(true)
    expect(await rig.key('l', { ctrl: true, action: 'chat:clearInput' })).toBe(true)
    // A prompt of spaces or a blank line is the person's draft, not an empty prompt.
    for (const blank of [' ', '\n']) {
      rig.box.draft = blank
      expect(await rig.key('return', { action: 'chat:submit' })).toBe(true)
      expect(await rig.key('l', { ctrl: true, action: 'chat:clearInput' })).toBe(true)
    }
    rig.box.draft = ''
    expect(await rig.key('return', { action: 'chat:submit', shift: true })).toBe(true)
    expect(await rig.key('return', { action: 'autocomplete:accept' })).toBe(true)
    expect(await rig.key('l', { ctrl: true, meta: true, action: 'chat:clearInput' })).toBe(true)
    const late = keys({ readMs: 40 })
    late.inbox.replyTo = undefined
    expect(await late.key('return', { action: 'chat:submit' })).toBe(true)
    expect(await late.key('l', { ctrl: true, action: 'chat:clearInput' })).toBe(true)
    const headless = keys()
    headless.inbox.replyTo = undefined
    headless.inbox.isOn = false
    expect(await headless.key('return', { action: 'chat:submit' })).toBe(true)
    expect(await headless.key('l', { ctrl: true, action: 'chat:clearInput' })).toBe(true)
    expect([...rig.scrolled, ...late.scrolled, ...headless.scrolled]).toEqual([])
    expect([rig, late, headless].every((each) => each.inbox.entries.every((entry) => entry.read !== true))).toBe(true)
  })

  test('a draft read too late for the key is left to its submission, which sends it, so it is sent once', async () => {
    const rig = keys({ readMs: 40 })
    rig.box.draft = 'Use the staging one.'
    expect(await rig.key('return', { action: 'chat:submit' })).toBe(true)
    expect(rig.later).toEqual([])
  })

  test('a failed reply goes back only into an empty prompt that still replies; else the toast carries it', async () => {
    const rig = keys({ send: (box) => ((box.draft = 'Something else'), { isDelivered: false, reason: 'no agent named agent-1' }) })
    rig.box.draft = 'Use the staging one.'
    await rig.key('return', { action: 'chat:submit' })
    rig.later.forEach((run) => run())
    await settle()
    expect(rig.box.draft).toBe('Something else')
    expect(rig.toasts).toEqual([expect.stringContaining('"Use the staging one."')])
    expect(rig.inbox.replyTo?.id).toBe('s1')
  })

  test('a reply sent as the conversation changes is not kept in the new one', async () => {
    const rig = keys({ send: (_, inbox) => ((inbox.session = 's2'), { isDelivered: true }) })
    rig.inbox.session = 's1'
    rig.box.draft = 'Use the staging one.'
    await rig.key('return', { action: 'chat:submit' })
    rig.later.forEach((run) => run())
    await settle()
    expect(rig.sent).toHaveLength(1)
    expect(rig.appended).toEqual([])
    expect(rig.inbox.entries[0]?.replied).toBeUndefined()
  })

  test("a prompt typed before the session's file is read still reads the main session's messages the file brings", async () => {
    const stored = { shape: 1, entries: [main('toolu_old', 1), sub('r1', 2)] }
    const rig = keys({ files: { '/home/.claude/to-human/inbox/s1.json': JSON.stringify(stored) } })
    rig.inbox.entries.length = 0
    rig.inbox.replyTo = undefined
    await rig.raise('session.start', { cwd: '/work', isInteractive: true })
    await rig.raise('prompt.submit', { text: 'Go on.', origin: { kind: 'composer' }, wait: false }, { text: 'Go on.' })
    await settle()
    await sleep(20)
    expect(rig.inbox.entries.map((entry) => [entry.id, entry.read === true])).toEqual([['toolu_old', true], ['r1', false]])
  })

  test("Enter pressed before the session's file is read reads nothing the file brings", async () => {
    const stored = { shape: 1, entries: [main('toolu_old', 1), sub('r1', 2)] }
    const rig = keys({ files: { '/home/.claude/to-human/inbox/s1.json': JSON.stringify(stored) } })
    rig.inbox.entries.length = 0
    rig.inbox.replyTo = undefined
    await rig.raise('session.start', { cwd: '/work', isInteractive: true })
    expect(await rig.key('return', { action: 'chat:submit' })).toBe(true)
    await settle()
    await sleep(20)
    expect(rig.inbox.entries.map((entry) => [entry.id, entry.read === true])).toEqual([['toolu_old', false], ['r1', false]])
  })

  test('with unread tracking off (default), empty-prompt Enter and ctrl+L pass to the engine while subagent reply Enter/Escape still work', async () => {
    const rig = keys({ env: { ENABLE_INBOX_READS: '0' }, readsOn: false })
    rig.inbox.replyTo = undefined
    expect(await rig.key('return', { action: 'chat:submit' })).toBe(true)
    expect(await rig.key('l', { ctrl: true, action: 'chat:clearInput' })).toBe(true)
    expect(rig.scrolled).toEqual([])
    expect(rig.inbox.entries[0]?.read).toBeUndefined()

    // While replying to a subagent with reads off, Enter still delivers the reply and Escape cancels.
    rig.inbox.replyTo = { id: 's1', agentId: 'agent-1', task: 'Fix the parser' }
    rig.box.draft = 'Use main.'
    expect(await rig.key('return', { action: 'chat:submit' })).toBe(false)
    rig.later.forEach((run) => run())
    await settle()
    expect(rig.sent).toEqual([`${REPLY_LINE}\n\nUse main.`])
    expect(rig.inbox.replyTo).toBeUndefined()
  })

  test('/inbox on survives a plugin reload in the same session via $.state, and /clear resets to ENABLE_INBOX_READS', async () => {
    const sharedState = new Map<string, unknown>()
    const first = keys({ env: { ENABLE_INBOX_READS: '0' }, readsOn: false, state: sharedState })
    await first.raise('session.start', { cwd: '/work', isInteractive: true })
    expect(first.inbox.readsOn).toBe(false)
    await first.raise('command.run', { command: INBOX_COMMAND, args: 'on' })
    expect(first.inbox.readsOn).toBe(true)

    // Simulated hot-reload in the same session: fresh Inbox, same $.state, stale unread file still on disk.
    const staleFile = { '/home/.claude/to-human/inbox/s1.json': JSON.stringify({ shape: 1, entries: [main('toolu_stale', 1)] }) }
    const reloaded = keys({ env: { ENABLE_INBOX_READS: '0' }, readsOn: false, state: sharedState, files: staleFile })
    reloaded.inbox.entries.length = 0
    await reloaded.raise('session.start', { cwd: '/work', isInteractive: true })
    await settle()
    await sleep(20)
    expect(reloaded.inbox.readsOn).toBe(true)
    expect(reloaded.inbox.entries).toEqual([{ ...main('toolu_stale', 1), read: true }])

    // Switching sessions (`/clear`) drops the previous session's override and returns to env default (off).
    await reloaded.raise('classic.SessionStart', { source: 'clear', session_id: 's2' })
    await settle()
    expect(reloaded.inbox.session).toBe('s2')
    expect(reloaded.inbox.readsOn).toBe(false)
  })

  test('messages and bare /inbox toggles wait for async session restoration before acting', async () => {
    const file = '/home/.claude/to-human/inbox/s1.json'
    // Saved `reads: true` under default-off env: an immediate message is still tracked, and bare `/inbox` disables it.
    const onRig = keys({ env: { ENABLE_INBOX_READS: '0' }, readsOn: false, files: { [file]: JSON.stringify({ shape: 1, reads: true, entries: [] }) } })
    onRig.inbox.entries.length = 0
    onRig.inbox.replyTo = undefined
    await onRig.raise('session.start', { cwd: '/work', isInteractive: true })
    // Immediately (while `fs.read` is still sleeping 5ms), a message arrives: it awaits restoration and is tracked.
    await onRig.raise('tool.call', { tool: MESSAGE_TOOL, tool_use_id: 'toolu_early' })
    expect(onRig.inbox.readsOn).toBe(true)
    expect(onRig.inbox.entries.map((entry) => entry.id)).toEqual(['toolu_early'])

    // Same race with bare `/inbox` toggle: awaits restored `reads: true` and toggles it OFF.
    const toggleRig = keys({ env: { ENABLE_INBOX_READS: '0' }, readsOn: false, files: { [file]: JSON.stringify({ shape: 1, reads: true, entries: [] }) } })
    toggleRig.inbox.entries.length = 0
    toggleRig.inbox.replyTo = undefined
    await toggleRig.raise('session.start', { cwd: '/work', isInteractive: true })
    await toggleRig.raise('command.run', { command: INBOX_COMMAND, args: '' })
    expect(toggleRig.inbox.readsOn).toBe(false)

    // Inverse: saved `reads: false` under ENABLE_INBOX_READS=1: an immediate message is NOT tracked.
    const offRig = keys({ env: { ENABLE_INBOX_READS: '1' }, readsOn: true, files: { [file]: JSON.stringify({ shape: 1, reads: false, entries: [] }) } })
    offRig.inbox.entries.length = 0
    offRig.inbox.replyTo = undefined
    await offRig.raise('session.start', { cwd: '/work', isInteractive: true })
    await offRig.raise('tool.call', { tool: MESSAGE_TOOL, tool_use_id: 'toolu_skip' })
    expect(offRig.inbox.readsOn).toBe(false)
    expect(offRig.inbox.entries).toEqual([])

    // Session switch during restoration: an `/inbox on` started for s1 is abandoned if `/clear` switches to s2.
    const switchRig = keys({ env: { ENABLE_INBOX_READS: '0' }, readsOn: false, files: { [file]: JSON.stringify({ shape: 1, entries: [] }) } })
    switchRig.inbox.entries.length = 0
    switchRig.inbox.replyTo = undefined
    await switchRig.raise('session.start', { cwd: '/work', isInteractive: true })
    const pendingCmd = switchRig.raise('command.run', { command: INBOX_COMMAND, args: 'on' })
    await switchRig.raise('classic.SessionStart', { source: 'clear', session_id: 's2' })
    await pendingCmd
    await settle()
    await sleep(20)
    expect(switchRig.inbox.session).toBe('s2')
    expect(switchRig.inbox.readsOn).toBe(false)
    expect(switchRig.toasts).toEqual([])
  })
})
