import type { EngineInterface, On, ToolGroupCall } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { describe, expect, mock, test, tier } from 'claude-code/testing'

import type { RowKind } from '../../hooks/mods/to-human'
import { READ_KEY, REPLY_KEY } from '../../hooks/mods/inbox'
import { FINAL_ANSWER, MESSAGE_TOOL, RELAYED, RELAYED_COMPONENT, TO_HUMAN_STYLE, relayedText } from '../../hooks/mods/message'
import { LIST_FILE_ARGS, START_WAIT_MS, editorUrl, errorsIn, fileLinks, isRead, markdownBlocks, newView, parse, placeAll, placeArgs, placesIn, PROMPT_DRAWN_MAX, failureOf, promptRow, readList, registerToHuman, reorder, runEnd, runStart, sessionPlaceArgs, sheetAnswerLine, unrequestedIn } from '../../hooks/mods/to-human'

// The kit runs tests with the timer the hooks' declarations leave out.
declare const setTimeout: (callback: (value?: unknown) => void, ms: number) => unknown

tier('user')

/** A `next` as the engine hands a hook the tests call themselves: the chain beneath, and the dispatch's signal. */
const beneath = <F extends (e: Record<string, unknown>) => Promise<unknown>>(chain: F, signal = new AbortController().signal) => Object.assign(chain, { signal })

/** Resolves after `ms` milliseconds of the kit's own timer. */
const tick = (ms = 1) => new Promise((resolve) => setTimeout(resolve, ms))

/**
 * The question sheet's envelope as sminos's published set holds it
 * (sminos/types/sheet/examples/terminal/envelope.txt): picks with a note and
 * an image, a text alone answered across a stop, a subagent's question, two
 * dismissals.
 */
const SHEET_ENVELOPE = [
  '[sheet v1] The human answered questions on your sheet.',
  'q7 "Which auth method should the login use?" → OAuth, Passkeys. Their text: "passkeys only on mobile"',
  '[Image source: {HOME}/sheet/5eed0000-0000-4000-8000-0000000000e1/uploads/sketch.png]',
  'q8 (asked 2026-11-23 14:02, answered 2026-11-23 16:40, while this session was stopped) "What should the empty state say?" → their text: "Nothing waiting for you."',
  'q12 (from the subagent reviewer, a1b2c3, which has ended) "Ship the migration today?" → Yes.',
  'Dismissed: q9, q11.',
  '<sheet-delivery>{"v":1,"keys":["page-7f3a91c2","page-7f3a91c3","cli-20c41d07","page-7f3a91c4","page-7f3a91c5"],"answered":[{"id":"q7","revision":2,"picks":[1,2],"text":"passkeys only on mobile","images":["{HOME}/sheet/5eed0000-0000-4000-8000-0000000000e1/uploads/sketch.png"]},{"id":"q8","revision":1,"picks":[],"text":"Nothing waiting for you.","images":[]},{"id":"q12","revision":1,"picks":[1],"text":"","images":[]}],"dismissed":["q9","q11"]}</sheet-delivery>',
].join('\n')
/** A notice the sheet puts above an envelope at an idle prompt, a blank line after it. */
const SHEET_NOTICE = '[sheet v1] Your earlier call (toolu_01) changed nothing; call again if you still need it.'
/** The idle prompt sminos submits: the notices waiting, then the envelope. */
const SHEET_IDLE = `${SHEET_NOTICE}\n\n${SHEET_ENVELOPE}`
/**
 * The idle prompt of a conversation that moved to a new session, as a probe
 * recorded it (MAWS's spikes/protocol-probe/fixtures/uxwave/bg-move/): the
 * sheet's start context, several lines, above the envelope.
 */
const SHEET_MOVED = [
  '[sheet v1] Your question sheet, after this conversation moved to a new session.',
  'Open: q1 (revision 1) "Probe" — "Which probe option should the session take?" Options: 1. Alpha; 2. Beta.',
  'New ids continue from q2.',
  '',
  '[sheet v1] The human answered questions on your sheet.',
  'q1 "Which probe option should the session take?" → Alpha.',
  '<sheet-delivery>{"v":1,"keys":["cli-ec76823f07bf486a"],"answered":[{"id":"q1","revision":1,"picks":[1],"text":"","images":[]}],"dismissed":[]}</sheet-delivery>',
].join('\n')
/** What the engine puts after a plugin's prompt in the row it keeps. */
const PLUGIN_FRAMING = "\n\nThis is how Claude Code surfaces a prompt a plugin submits between turns — it starts this turn in the user's place. Address the message above."
/** What the report shows of `SHEET_ENVELOPE`. */
const SHEET_LINE = [
  '"Which auth method should the login use?" → OAuth, Passkeys — passkeys only on mobile (1 image)',
  '"What should the empty state say?" → Nothing waiting for you.',
  '"Ship the migration today?" → Yes',
  'q9, q11 · Dismissed',
].join('\n')

/** An envelope of answers in the sheet's grammar: their prose lines, and their entries in its block. */
function sheetEnvelope(prose: string[], answered: { id: string; picks: number[]; text: string; textCut?: true; textFile?: string; images?: string[] }[]): string {
  const block = { v: 1, keys: answered.map((a) => `page-${a.id}0000`), answered: answered.map(({ images = [], ...a }) => ({ ...a, revision: 1, images })), dismissed: [] }
  return ['[sheet v1] The human answered questions on your sheet.', ...prose, `<sheet-delivery>${JSON.stringify(block)}</sheet-delivery>`].join('\n')
}

/**
 * The view's hooks called as the engine would call them, over a start-up read
 * whose conversation (a mark sent before) answers once `release` runs, and a
 * clock whose wait for the rows the test ends itself (`endWait`).
 */
function startingView() {
  type Event = Record<string, unknown>
  type Handler = (engine: EngineInterface, e: Event, next: unknown) => Promise<unknown>
  const hooks: { event: string; matcher: Event; handler: Handler }[] = []
  const on = ((event: string, ...rest: unknown[]) => {
    hooks.push({ event, matcher: rest.length > 1 ? (rest[0] as Event) : {}, handler: rest[rest.length - 1] as Handler })
  }) as unknown as On
  registerToHuman(on)
  const state = { reads: 0, invalidations: 0, waits: [] as number[] }
  let release = () => {}
  const gate = new Promise<void>((resolve) => (release = resolve))
  let endWait = () => {}
  const engine = {
    env: { get: async () => undefined },
    session: {
      messages: async () => ((state.reads += 1), await gate, [{ role: 'assistant', text: '<message>Earlier.</message>', toolUses: [] }]),
      id: async () => 's1',
    },
    process: { run: async () => ({ exitCode: 1, stdout: '', stderr: '' }) },
    clock: {
      after: (ms: number, fn: () => void) => (state.waits.push(ms), (endWait = fn), { cancel: () => (endWait = () => {}) }),
      now: async () => 0,
    },
    ui: {
      resolve: () => ({ Box: 'Box', Text: 'Text', Button: 'Button', Markdown: 'Markdown' }),
      invalidate: () => {
        state.invalidations += 1
      },
      log: () => {},
    },
  } as unknown as EngineInterface
  const hook = (event: string, component?: string) => hooks.find((h) => h.event === event && h.matcher.component === component)!.handler
  const draw = (requestId: string, signal = new AbortController().signal) =>
    hook('ui.render', 'AssistantMessage')(
      engine,
      { surface: 'terminal', component: 'AssistantMessage', requestId, props: { text: 'Reading.', isFirstOfReply: true } },
      beneath(async () => ({ type: 'Text', children: ['raw'] }), signal),
    )
  const start = () => hook('session.start')(engine, { cwd: '/w', surface: 'terminal', isInteractive: true }, beneath(async () => ({ cwd: '/w' })))
  return { state, draw, start, release: () => release(), endWait: () => endWait() }
}

describe('register', () => {
  test('parse splits marked spans from the working record', async () => {
    const parsed = parse(
      'Reading the file.\n<message>Done.</message>\n<insight>Tests fail.</insight>',
    )

    expect(parsed.spans).toEqual([
      { kind: 'message', text: 'Done.', isOpen: false },
      { kind: 'message', text: 'Tests fail.', isOpen: false },
    ])
    expect(parsed.hasRecord).toBe(true)
  })

  test('parse reads old to-human marks as messages', async () => {
    const parsed = parse('<to-human>Done.</to-human>\nWorking.')

    expect(parsed.spans).toEqual([{ kind: 'message', text: 'Done.', isOpen: false }])
    expect(parsed.hasRecord).toBe(true)
  })

  test('parse reads old essential marks as messages', async () => {
    const parsed = parse('<essential>Tests fail.</essential>\nWorking.')

    expect(parsed.spans).toEqual([{ kind: 'message', text: 'Tests fail.', isOpen: false }])
    expect(parsed.hasRecord).toBe(true)
  })

  test('parse closes nested aliases by the tag the model wrote', async () => {
    const parsed = parse('<to-human>Done.\n<essential>Tests fail.</to-human>\nWorking.')

    expect(parsed.spans).toEqual([
      { kind: 'message', text: 'Done.', isOpen: false },
      { kind: 'message', text: 'Tests fail.', isOpen: false },
    ])
    expect(parsed.hasRecord).toBe(true)
  })

  test('parse leaves an unclosed span open while it streams', async () => {
    const parsed = parse('<message>Which branch')

    expect(parsed.spans).toEqual([{ kind: 'message', text: 'Which branch', isOpen: true }])
    expect(parsed.hasRecord).toBe(false)
  })

  test('parse reads old need-input marks as messages, their choice lines as text', async () => {
    const question = 'Which backend?\n<choice recommended>Postgres: already running</choice>\n<choice>SQLite</choice>'
    expect(parse(`<need-input>\n${question}\n</need-input>\nWorking.`)).toEqual({
      spans: [{ kind: 'message', text: question, isOpen: false }],
      hasRecord: true,
    })
    expect(parse('<need-input>Which branch').spans).toEqual([{ kind: 'message', text: 'Which branch', isOpen: true }])
  })

  test('parse lifts a mark nested inside another into a span of its own', async () => {
    const parsed = parse(
      '<message>\nDone.\n\n<insight>\nTests fail.\n</insight>\nMore.\n</message>',
    )

    expect(parsed.spans).toEqual([
      { kind: 'message', text: 'Done.', isOpen: false },
      { kind: 'message', text: 'Tests fail.', isOpen: false },
      { kind: 'message', text: 'More.', isOpen: false },
    ])
    expect(parsed.hasRecord).toBe(false)
  })

  test('parse does not let an unclosed mark swallow the marks after it', async () => {
    const parsed = parse('<message>Done.\n<insight>Tests fail.</insight>\n<need-input>Which')

    expect(parsed.spans).toEqual([
      { kind: 'message', text: 'Done.', isOpen: false },
      { kind: 'message', text: 'Tests fail.', isOpen: false },
      { kind: 'message', text: 'Which', isOpen: true },
    ])
  })

  // Captured from a live session: what the transcript holds once
  // to-human-stream.sh has drawn the marks while the message streamed.
  const streamed =
    'Notes: formatting-only request, no tools needed.\n\n\n' +
    '\u001b[1;36mto human\u001b[0m\n\n\nRivers carry water downhill.\n\n\n' +
    '\u001b[1;32messential\u001b[0m\n\n\nNo files were changed.\n\n\n' +
    '\u001b[2mDone \u2014 nothing else pending.\u001b[0m\n'

  test('parse reads the old headers the streaming hook drew as messages', async () => {
    const parsed = parse(streamed)

    expect(parsed.spans).toEqual([
      { kind: 'message', text: 'Rivers carry water downhill.', isOpen: false },
      { kind: 'message', text: 'No files were changed.', isOpen: false },
    ])
    expect(parsed.hasRecord).toBe(true)
  })

  test('parse ends a span at the record that follows it', async () => {
    const parsed = parse(
      '\u001b[1;36mmessage\u001b[0m\n\nKept.\n\u001b[2mDropped from the span.\u001b[0m\n',
    )

    expect(parsed.spans).toEqual([{ kind: 'message', text: 'Kept.', isOpen: false }])
    expect(parsed.hasRecord).toBe(true)
  })

  test('parse reads an old insight as a message, in either form', async () => {
    expect(parse('Editing.\n<insight>The cache key is the path.</insight>').spans).toEqual([
      { kind: 'message', text: 'The cache key is the path.', isOpen: false },
    ])
    expect(parse('\u001b[1;33minsight\u001b[0m\n\nThe cache key is the path.\n').spans).toEqual([
      { kind: 'message', text: 'The cache key is the path.', isOpen: false },
    ])
  })

  test('parse finds no spans in an unmarked message', async () => {
    const parsed = parse('Plain reply.')

    expect(parsed.spans).toEqual([])
    expect(parsed.hasRecord).toBe(true)
  })
})

// Golden MessageDisplay output: the record's SGR sequences interrupt the
// fence lines and literal tags, but do not change their code meaning.
const renderedFenceRecord = (fence: string, close: boolean, blank = false) =>
  '\n\u001b[1;38;2;215;119;87mmessage\u001b[0m\n\nReport.\n' +
  `\u001b[2m${fence}\u001b[0m\n` + (blank ? '\n' : '') +
  '\u001b[2m<need-input>\u001b[0m\u001b[2mExample</need-input>\u001b[0m\n' +
  (close ? `\u001b[2m${fence}\u001b[0m\n` : '')

describe('tags in code', () => {
  const sentence = 'The style now asks for three marks: `<message>`, `<need-input>`, `<insight>`.'

  test('rendered headers win over literal raw tags in ANSI-dimmed fenced record', async () => {
    for (const [fence, close, blank] of [['~~~', true, false], ['```', true, true], ['```', false, true]] as const) {
      expect(parse(renderedFenceRecord(fence, close, blank))).toEqual({
        spans: [{ kind: 'message', text: 'Report.', isOpen: false }], hasRecord: true,
      })
    }
  })

  test('rendered headers quoted in fenced or inline code remain part of the real message', async () => {
    const quoted = '\u001b[1;35mneed input\u001b[0m'
    for (const example of [`~~~\n<need-input>Example</need-input>\n${quoted}\n~~~`, `Use \`${quoted}\` literally.`]) {
      const body = `Example:\n${example}\nDone.`
      expect(parse(`\u001b[1;38;2;215;119;87mmessage\u001b[0m\n\n${body}`)).toEqual({
        spans: [{ kind: 'message', text: body, isOpen: false }], hasRecord: false,
      })
    }
    expect(parse(`~~~\n${quoted}\n~~~`)).toEqual({ spans: [], hasRecord: true })
    expect(parse(`<message>Use \`${quoted}\` literally.</message>`)).toEqual({
      spans: [{ kind: 'message', text: `Use \`${quoted}\` literally.`, isOpen: false }], hasRecord: false,
    })
  })

  test('quoted vocabulary is working record, not three empty reports', async () => {
    expect(parse(sentence)).toEqual({ spans: [], hasRecord: true })
  })

  test('a real message keeps its backticked vocabulary without nested marks', async () => {
    expect(parse(`<message>${sentence}</message>`)).toEqual({
      spans: [{ kind: 'message', text: sentence, isOpen: false }], hasRecord: false,
    })
  })

  test('fenced questions and choices are literal, with either fence character', async () => {
    for (const fence of ['```', '~~~~']) {
      const example = `${fence}md\n<need-input>Which?\n<choice recommended>A</choice>\n<choice>B</choice>\n</need-input>\n${fence}`
      expect(parse(example)).toEqual({ spans: [], hasRecord: true })
      expect(parse(`<message>Example:\n${example}\nDone.</message>`)).toEqual({
        spans: [{ kind: 'message', text: `Example:\n${example}\nDone.`, isOpen: false }], hasRecord: false,
      })
    }
  })

  test('quoted closers do not end a mark', async () => {
    const question = 'Which form?\nWrite `<choice>A</choice>` lines.\n```\n</need-input>\n<choice>B</choice>\n```'
    expect(parse(`<need-input>${question}\n<choice recommended>Yes</choice>\n</need-input>`)).toEqual({
      spans: [{ kind: 'message', text: `${question}\n<choice recommended>Yes</choice>`, isOpen: false }],
      hasRecord: false,
    })
  })

  test('fences close only with the same character and sufficient length, or run to the end', async () => {
    expect(parse('````\n```\n~~~~\n<message>quoted</message>\n````\n<message>Shown.</message>')).toEqual({
      spans: [{ kind: 'message', text: 'Shown.', isOpen: false }], hasRecord: true,
    })
    expect(parse('Intro\n```\n<message>quoted</message>')).toEqual({ spans: [], hasRecord: true })
  })

  test('inline spans pair equal-length runs within a paragraph, skipping unpaired other lengths', async () => {
    for (const text of ['Use ``a ` <message>x</message>`` ok', '```<message>x</message>```', 'Use ``` x `` <message>x</message> ``']) {
      expect(parse(text)).toEqual({ spans: [], hasRecord: true })
    }
    for (const text of ['A stray ` then <message>Done.</message>', 'A ` start\n\n<message>Done.</message> and ` end']) {
      expect(parse(text)).toEqual({ spans: [{ kind: 'message', text: 'Done.', isOpen: false }], hasRecord: true })
    }
  })

  test('JavaScript line terminators in fence info leave the line in its inline paragraph', async () => {
    for (const info of ['\r', ' ', ' ']) {
      expect(parse(`Use \`\n<need-input>Example</need-input>\n~~~${info}\n x\`\n`)).toEqual({ spans: [], hasRecord: true })
    }
  })

  test('JavaScript trim whitespace ends an inline-code paragraph', async () => {
    for (const blank of [' ', ' ', '\f']) {
      expect(parse(`stray \`\n${blank}\nUse \`<need-input>Example</need-input>\`\n`)).toEqual({ spans: [], hasRecord: true })
    }
  })

  test('a glued fence recovers balanced marks, but never reinterprets a balanced strict report', async () => {
    for (const fence of ['```', '~~~']) {
      expect(parse(`<message>Run this:\n${fence}bash\nnpm test\n${fence}</message>\n<need-input>Go?</need-input>`)).toEqual({
        spans: [{ kind: 'message', text: `Run this:\n${fence}bash\nnpm test\n${fence}`, isOpen: false },
          { kind: 'message', text: 'Go?', isOpen: false }], hasRecord: false,
      })
    }
    expect(parse('<message>```bash\nnpm test\n```\n</message>\n<need-input>Go?</need-input>').spans).toEqual([
      { kind: 'message', text: '```bash\nnpm test\n```', isOpen: false }, { kind: 'message', text: 'Go?', isOpen: false },
    ])
    const example = 'Example syntax:\n```text\n```</message>\n<need-input>Example only?</need-input>\n```\nEnd of example.'
    expect(parse(`<message>${example}</message>`)).toEqual({
      spans: [{ kind: 'message', text: example, isOpen: false }], hasRecord: false,
    })
  })

  test('rendered orange messages keep quoted tags; an old need-input header reads as a message with its markers as text', async () => {
    expect(parse(`\u001b[1;38;2;215;119;87mmessage\u001b[0m\n\n${sentence}\n`)).toEqual({
      spans: [{ kind: 'message', text: sentence, isOpen: false }], hasRecord: false,
    })
    expect(parse('\u001b[1;35mneed input\u001b[0m\n\nExample:\n```\n◇ literal\n```\n◆ Yes\n').spans).toEqual([
      { kind: 'message', text: 'Example:\n```\n◇ literal\n```\n◆ Yes', isOpen: false },
    ])
  })
})

describe('runStart', () => {
  const rows = (...pairs: [string, RowKind][]) => ({
    order: pairs.map(([id]) => id),
    rowOf: new Map<string, RowKind>(pairs),
  })

  test('every message of a run of working record names the run it starts at', async () => {
    const { order, rowOf } = rows(['r1', 'record'], ['r2', 'record'], ['r3', 'record'])

    expect(order.map((id) => runStart(order, rowOf, id))).toEqual(['r1', 'r1', 'r1'])
  })

  test('a prompt breaks the run', async () => {
    const { order, rowOf } = rows(['r1', 'record'], ['p', 'user'], ['r2', 'record'], ['r3', 'record'])

    expect(runStart(order, rowOf, 'r3')).toBe('r2')
  })

  test('a message carrying marks breaks the run', async () => {
    const { order, rowOf } = rows(['r1', 'record'], ['m', 'marked'], ['r2', 'record'])

    expect(runStart(order, rowOf, 'r2')).toBe('r2')
    expect(runStart(order, rowOf, 'r1')).toBe('r1')
  })

  test('a mixed message, marks with record beside them, is where the run after it starts', async () => {
    const { order, rowOf } = rows(['r1', 'record'], ['m', 'mixed'], ['r2', 'record'], ['r3', 'record'], ['n', 'mixed'])

    expect(runStart(order, rowOf, 'r1')).toBe('r1')
    expect(runStart(order, rowOf, 'm')).toBe('m')
    expect(runStart(order, rowOf, 'r2')).toBe('m')
    expect(runStart(order, rowOf, 'r3')).toBe('m')
    expect(runStart(order, rowOf, 'n')).toBe('n')
    expect(runEnd(order, rowOf, 'm')).toBe('r3')
  })

  test('a message the transcript has not drawn yet stands alone', async () => {
    const { order, rowOf } = rows(['r1', 'record'])

    expect(runStart(order, rowOf, 'unseen')).toBe('unseen')
  })
})

describe('runEnd', () => {
  const rows = (...pairs: [string, RowKind][]) => ({
    order: pairs.map(([id]) => id),
    rowOf: new Map<string, RowKind>(pairs),
  })

  test('every message of a run of working record names the row it ends at', async () => {
    const { order, rowOf } = rows(['r1', 'record'], ['r2', 'record'], ['r3', 'record'])

    expect(order.map((id) => runEnd(order, rowOf, id))).toEqual(['r3', 'r3', 'r3'])
  })

  test('a prompt, and a message carrying marks, end the run before them', async () => {
    const { order, rowOf } = rows(['r1', 'record'], ['p', 'user'], ['r2', 'record'], ['m', 'marked'], ['r3', 'record'])

    expect(runEnd(order, rowOf, 'r1')).toBe('r1')
    expect(runEnd(order, rowOf, 'r2')).toBe('r2')
    expect(runEnd(order, rowOf, 'r3')).toBe('r3')
  })

  test('a message the transcript has not drawn yet stands alone', async () => {
    const { order, rowOf } = rows(['r1', 'record'])

    expect(runEnd(order, rowOf, 'unseen')).toBe('unseen')
  })
})

describe('transcript order', () => {
  // The plugin under test.
  const PLUGIN = 'to-human'

  test("a list's file goes when the search's own run rejects, as on a timeout", async () => {
    const runs: string[][] = []
    const read = readList(async (argv) => {
      runs.push(argv)
      if (argv === LIST_FILE_ARGS) return { exitCode: 0, stdout: '/tmp/to-human-places.abc\n' }
      if (argv[0] === 'rm') return { exitCode: 0, stdout: '' }
      throw new Error('process.run timed out')
    }, (list) => placeArgs('/t.jsonl', list))

    await expect(read).rejects.toThrow('timed out')
    expect(runs.at(-1)).toEqual(['rm', '-f', '--', '/tmp/to-human-places.abc'])
  })

  test('the search lists each row by its id and each call by its tool_use_id, in the file\'s order', async () => {
    expect(placeArgs('/t.jsonl', '/tmp/list').includes('/t.jsonl')).toBe(true)
    const stdout = ['"uuid":"u1"', '"type":"tool_use","id":"toolu_1"', '"uuid":"u2"', '"isApiErrorMessage":true', '', 'noise'].join('\n')

    expect(placesIn(stdout)).toEqual(['u1', 'toolu_1', 'u2'])
  })

  test('the search names an API error by the row whose line flags it', async () => {
    const stdout = ['"isApiErrorMessage":true', '"uuid":"u1"', '"type":"tool_use","id":"toolu_1"', '"uuid":"e1"', '"isApiErrorMessage":true', '"uuid":"u2"'].join('\n')

    expect(errorsIn(stdout)).toEqual(['e1'])
  })

  test('the search names a response answered without a request by the row whose line flags it', async () => {
    const stdout = ['"uuid":"u1"', '"uuid":"h1"', '"answeredWithoutRequest":true', '"uuid":"e1"', '"isApiErrorMessage":true', '"uuid":"u2"'].join('\n')

    expect(unrequestedIn(stdout)).toEqual(['h1'])
    expect(errorsIn(stdout)).toEqual(['e1'])
    expect(placesIn(stdout)).toEqual(['u1', 'h1', 'e1', 'u2'])
  })

  test('line-numbered search output merges two-pass tool_use ids in line order and pairs flags regardless of key order', async () => {
    const stdout = [
      '1:"uuid":"u1"',
      '1:"type":"tool_use","id":"call_std_second"',
      '2:"uuid":"u2"',
      '3:"isApiErrorMessage":true',
      '3:"uuid":"e1"',
      '4:"answeredWithoutRequest":true',
      '4:"uuid":"h1"',
      '5:"isApiErrorMessage":true',
      '1:tool_use:call_reordered_first',
      '1:tool_use:call_std_second',
    ].join('\n')

    expect(placesIn(stdout)).toEqual(['u1', 'call_reordered_first', 'call_std_second', 'u2', 'e1', 'h1'])
    expect(errorsIn(stdout)).toEqual(['e1'])
    expect(unrequestedIn(stdout)).toEqual(['h1'])
  })

  test('drawn rows sort by their places; a row with none keeps its spot after them', async () => {
    const view = newView(() => true)
    view.order.push('c', 'unplaced', 'b', 'a')
    placeAll(view, ['a', 'b', 'c'])
    placeAll(view, ['a'], 99)

    expect(reorder(view)).toBe(true)
    expect(view.order).toEqual(['a', 'b', 'c', 'unplaced'])
    expect(reorder(view)).toBe(false)
  })

  test("the hooks beneath a resumed session's start run while its transcript is searched", async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    let release = () => {}
    const searched = new Promise<void>((resolve) => (release = resolve))
    on('process.run', async () => {
      await searched
      return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    })
    let isReached = false
    on('classic.SessionStart', () => ((isReached = true), {}))
    const started = $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })
    for (let i = 0; i < 100 && !isReached; i++) {
      await new Promise((resolve) => setTimeout(resolve, 1))
    }
    expect(isReached).toBe(true)
    release()
    await started
  })

  test('a resumed transcript drawn newest first opens each run at its first row', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    const transcript = ['m1', 'r1', 'r2', 'm2', 'r3'].map((id) => `"uuid":"${id}"`).join('\n')
    on('process.run', listing(transcript))
    on('classic.SessionStart', () => ({}))
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: false } })

    // The fullscreen transcript lays out the newest rows first, then the
    // older ones as the human scrolls up.
    const r3 = await message('r3', 'Pushing.')
    await message('m2', '<message>Two.</message>')
    const r2 = await message('r2', 'Testing.')
    const r1 = await message('r1', 'Reading.')
    await message('m1', '<message>One.</message>')

    expect(await r1.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await r2.find({ type: 'Button' })).toBeUndefined()
    expect(await r3.find({ type: 'Button', text: 'working record' })).toBeDefined()

    // Unfolded from its first row, the run ends at its last.
    await r1.press({ key: 'to-human-toggle' })
    expect(await r2.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    expect(await r1.find({ type: 'Button', text: 'fold to report' })).toBeUndefined()
  })

  // On a --resume start the engine draws the history before the module
  // loads, then asks it about every row; its first answer must already fold
  // (#539: what stays raw is the terminal's scrollback, which
  // live-resume-check.py pins).
  test("a resumed history's marked row folds from the module's first answer", async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    // A folded marked row never draws the engine's own: any next(e) for it
    // means an answer, the first included, came out raw (the kit redraws a
    // mount the view invalidates before a find reads it).
    let rawAnswers = 0
    on('ui.render', (_, e) => {
      if (e.component === 'AssistantMessage') rawAnswers += 1
      return { type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }
    })
    const row = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'm1',
      props: { text: '<message>Done.</message>', isFirstOfReply: true },
    })
    const texts = (await row.findAll({ type: 'Text' })).map((text) => text.text)
    expect(texts.some((text) => text.includes('<message>'))).toBe(false)
    expect(texts.some((text) => text.includes('● message'))).toBe(true)
    expect(rawAnswers).toBe(0)
  })

  test('rows drawn before the transcript is read move to their places once it is', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    const transcript = ['m1', 'r1', 'r2', 'm2'].map((id) => `"uuid":"${id}"`).join('\n')
    on('process.run', listing(transcript))
    on('classic.SessionStart', () => ({}))
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: false } })
    await message('m2', '<message>Two.</message>')
    const r2 = await message('r2', 'Testing.')
    const r1 = await message('r1', 'Reading.')
    await message('m1', '<message>One.</message>')

    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })

    expect(await r1.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await r2.find({ type: 'Button' })).toBeUndefined()
  })
})

// The fullscreen transcript holds a row off its window at the height it last
// had and lets go of it as the row scrolls back in at the window's top edge,
// where the release reads as the transcript pulling the person back down. So
// the view does not fold a row it drew with height while that row may be off
// the window: not after its module starts over, and not after a fold the
// person asked for, whose run's first row it brings into view.
describe('rows off the window', () => {
  const PLUGIN = 'to-human'

  test("a module that starts over in a session that has sent a mark folds from its first answer, its rows in the transcript's order", async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    // Any next(e) for a row is an answer that came out as the engine draws it.
    let rawAnswers = 0
    on('ui.render', (_, e) => {
      if (e.component !== 'AbovePrompt') rawAnswers += 1
      return { type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }
    })
    on('session.messages', () => ({ value: [{ role: 'assistant', text: '<message>Earlier.</message>', toolUses: [] }] }))
    on('session.id', () => ({ value: 's1' }))
    const searches: (readonly string[])[] = []
    const transcript = ['m1', 'r1', 'r2', 'm2'].map((id) => `"uuid":"${id}"`).join('\n')
    const answer = listing(transcript)
    on('process.run', async (_, e) => {
      searches.push(e.argv)
      return answer(_, e)
    })
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: false } })

    // No session start: the rows are asked about as they stand, newest first.
    const r2 = await message('r2', 'Testing.')
    const r1 = await message('r1', 'Reading.')

    expect(rawAnswers).toBe(0)
    expect(await r1.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await r2.find({ type: 'Button' })).toBeUndefined()
    expect(searches).toContainEqual(sessionPlaceArgs('s1', '/tmp/to-human-places.test'))
  })

  test('at the foot, old hidden work waits for scrollback; the tail, fresh output and other surfaces do not', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    const viewport = { columns: 100, rows: 12, isFullscreen: true }
    const message = (requestId: string, text: string, surface: 'terminal' | 'desktop' = 'terminal') =>
      $.ui.mount({ plugin: PLUGIN, surface, viewport, component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
    await message('first', '<message>First.</message>')
    const head = await message('head', 'Old run.')
    const inside = await message('inside', 'Old notes.')
    const desktop = await message('inside', 'Old notes.', 'desktop')
    await message('second', '<message>Second.</message>')
    for (let i = 0; i < viewport.rows; i++) await message('row' + i, 'More notes.')
    const tail = await message('tail', 'Latest notes.')
    const props = {
      hasSurvey: false, isWorking: false, isCollapsed: false, maxRows: 5, bodyColumns: 80,
      scroll: { offset: 0, bodyRows: 5 }, view: { isScrolledBack: false },
    }
    const band = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', viewport, component: 'AbovePrompt', props })
    await band.press({ key: 'to-human-mode' })
    expect(await head.find({ type: 'Text', text: 'Old run.' })).toBeDefined()
    expect(await inside.find({ type: 'Text', text: 'Old notes.' })).toBeUndefined()
    expect(await desktop.find({ type: 'Text', text: 'Old notes.' })).toBeDefined()
    expect(await tail.find({ type: 'Text', text: 'Latest notes.' })).toBeDefined()
    const fresh = await message('fresh', 'Arrived during full view.')
    expect(await fresh.find({ type: 'Text', text: 'Arrived during full view.' })).toBeDefined()
    await band.redraw({ ...props, view: { isScrolledBack: true } })
    expect(await inside.find({ type: 'Text', text: 'Old notes.' })).toBeDefined()
    await band.press({ key: 'to-human-mode' })
    expect(await head.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await inside.find({ type: 'Text', text: 'Old notes.' })).toBeUndefined()
  })

  // The kit's mounted rows do not say where the transcript scrolls, so the
  // hooks are called as the engine would call them.
  test("a fold brings the run's first row into view only when its top is out of the window, by the requestId it draws under", async () => {
    type Event = Record<string, unknown>
    type Handler = (engine: EngineInterface, e: Event, next: (e: Event) => Promise<unknown>) => unknown
    const hooks: { event: string; matcher: Event; handler: Handler }[] = []
    const on = ((event: string, ...rest: unknown[]) => {
      hooks.push({ event, matcher: rest.length > 1 ? rest[0] as Event : {}, handler: rest[rest.length - 1] as Handler })
    }) as unknown as On
    registerToHuman(on)
    const scrolls: unknown[] = []
    const engine = {
      env: { get: async () => undefined },
      session: { messages: async () => [], id: async () => 's1' },
      process: { run: async () => ({ exitCode: 1, stdout: '', stderr: '' }) },
      clock: { after: () => ({ cancel: () => {} }), now: async () => 0 },
      ui: {
        resolve: () => ({ Box: 'Box', Text: 'Text', Button: 'Button', Markdown: 'Markdown' }),
        invalidate: () => {},
        log: () => {},
        scroll: async (args: unknown) => (scrolls.push(args), {}),
      },
    } as unknown as EngineInterface
    const render = (component: string) => hooks.find((h) => h.event === 'ui.render' && h.matcher.component === component)!
    const toggle = hooks.find((h) => h.event === 'ui.press' && h.matcher.element === 'to-human-toggle')!
    const draw = (component: string, requestId: string, props: Event) =>
      render(component).handler(engine, { surface: 'terminal', component, requestId, props }, beneath(async () => ({ type: 'Text', children: [component] })))
    // The closure of the button labelled `label` in a drawn tree.
    const pressOf = (node: unknown, label: string): (() => void) | undefined => {
      if (typeof node !== 'object' || node === null) return undefined
      const element = node as { props?: { label?: string }; onPress?: () => void }
      if (element.props?.label === label && typeof element.onPress === 'function') return element.onPress
      return Object.values(node).map((child) => pressOf(child, label)).find((press) => press !== undefined)
    }
    // A press as the engine makes it: the hooks, then the button's own closure beneath them.
    const press = (tree: unknown, label: string, surface = 'terminal') =>
      toggle.handler(engine, { surface, element: 'to-human-toggle' }, beneath(async () => (pressOf(tree, label)!(), { element: 'to-human-toggle' })))

    await draw('AssistantMessage', 'm1', { text: '<message>One.</message>', isFirstOfReply: true })
    const calls = [{ tool_use_id: 't1', tool: 'Read', input: {} }]
    // The run's first row, a group, as the window last showed it.
    const start = (onScreen?: unknown) => draw('ToolGroup', 'collapsed-1', { calls, isExpanded: false, ...(onScreen !== undefined && { onScreen }) })
    const end = () => draw('AssistantMessage', 'r2', { text: 'Reading.', isFirstOfReply: false })
    await start()
    await end()
    await draw('AssistantMessage', 'm2', { text: '<message>Two.</message>', isFirstOfReply: true })
    // Unfolded from the group, the run read down to its end, the group shown
    // as given, then folded at the end.
    const unfoldAndFold = async (shown: unknown, surface = 'terminal') => {
      await press(await start(), 'working record', surface)
      await start(shown)
      await press(await end(), 'fold to report', surface)
    }

    // Unfolding moves nothing, nor does folding a run whose first row stands
    // whole in the window, or at least its top does: a reveal would stop the
    // transcript following its bottom. Nor where no window says (the main
    // screen holds no row).
    await press(await start(), 'working record')
    await press(await end(), 'fold to report')
    expect(scrolls).toEqual([])
    await unfoldAndFold({ first: 0, last: 3, of: 4 })
    await unfoldAndFold({ first: 0, last: 1, of: 4 })
    expect(scrolls).toEqual([])

    // Out of the window, or its top cut off, the group is brought into view
    // by the id its row draws under.
    await unfoldAndFold(null)
    expect(scrolls).toEqual([{ to: { requestId: 'collapsed-1' }, block: 'nearest' }])
    await unfoldAndFold({ first: 2, last: 3, of: 4 })
    expect(scrolls.length).toBe(2)

    // Another surface keeps where it is: the hold is the fullscreen terminal's.
    await unfoldAndFold(null, 'desktop')
    expect(scrolls.length).toBe(2)
  })

  test('a start-up read cut short by its dispatch is made again by the hooks still waiting, and the row cut short answers at once', async () => {
    const view = startingView()

    // The first row's dispatch starts the read and is superseded while it runs.
    const first = new AbortController()
    const superseded = view.draw('r1', first.signal)
    for (let i = 0; i < 100 && view.state.reads === 0; i++) await tick()
    const waiting = view.draw('r2')
    await tick(5)
    first.abort()
    expect(await Promise.race([superseded.then(() => 'answered'), tick(50).then(() => 'still waiting')])).toBe('answered')
    view.release()

    expect(JSON.stringify(await waiting)).not.toContain('raw')
    expect(view.state.reads).toBe(2)
  })

  test("the start-up read begun at the module's session.start is not cut short by a row's redraw", async () => {
    const view = startingView()
    void view.start()
    const row = new AbortController()
    const superseded = view.draw('r1', row.signal)
    await tick(5)
    row.abort()
    await superseded
    view.release()

    expect(JSON.stringify(await view.draw('r1'))).not.toContain('raw')
    expect(view.state.reads).toBe(1)
  })

  test('the rows wait for the start-up read START_WAIT_MS at most, then draw with what is known, and are asked for again once it lands', async () => {
    const view = startingView()
    void view.start()
    const row = view.draw('r1')
    await tick(5)
    expect(view.state.waits).toEqual([START_WAIT_MS])

    // Past the wait a row draws as the engine does, no mark being known yet,
    // and a row asked about later does not wait at all.
    view.endWait()
    expect(JSON.stringify(await row)).toContain('raw')
    expect(JSON.stringify(await view.draw('r2'))).toContain('raw')

    const asked = view.state.invalidations
    view.release()
    for (let i = 0; i < 100 && view.state.invalidations === asked; i++) await tick()
    expect(view.state.invalidations).toBeGreaterThan(asked)
    expect(JSON.stringify(await view.draw('r1'))).not.toContain('raw')
  })

  test('a session that has sent no mark still draws as the engine does, and no transcript yet places nothing', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    on('session.messages', () => ({ value: [{ role: 'assistant', text: '`<message>` marks a message.', toolUses: [] }] }))
    on('session.id', () => ({ value: 's1' }))
    on('process.run', async () => ({ value: { exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
    const row = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'r1', props: { text: 'Reading.', isFirstOfReply: true } })

    expect(await row.find({ type: 'Text', text: 'Reading.' })).toBeDefined()
    expect(await row.find({ type: 'Button' })).toBeUndefined()
  })

  test('a session under the style folds with no message in its conversation, as after a compaction and a restart', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    on('config.list', () => ({
      value: [{ key: 'outputStyle', label: 'Output style', kind: 'choice', value: TO_HUMAN_STYLE, options: ['default'], provider: { plugin: 'engine', tier: 'core' }, isLocked: false }],
    }))
    on('session.messages', () => ({ value: [{ role: 'assistant', text: 'Reading.', toolUses: [] }] }))
    on('session.id', () => ({ value: 's1' }))
    on('process.run', async () => ({ value: { exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
    const row = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'r1', props: { text: 'Reading.', isFirstOfReply: true } })

    expect(await row.find({ type: 'Button' })).toBeDefined()
  })

  test("a session whose only message is a subagent's relayed one folds from the start, that row not drawn", async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    // The conversation's rows hold no mark; read by its name, the relayed notice is there.
    on('session.messages', (_, e) =>
      (e as { name?: string }).name === RELAYED
        ? { value: [{ role: 'user', text: relayedText('Fix the parser', 'Log in.'), toolUses: [], uuid: 'r0', name: RELAYED }] }
        : { value: [{ role: 'assistant', text: 'Reading.', toolUses: [] }] },
    )
    on('session.id', () => ({ value: 's1' }))
    on('process.run', async () => ({ value: { exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
    const row = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'r1', props: { text: 'Reading.', isFirstOfReply: true } })

    expect(await row.find({ type: 'Button' })).toBeDefined()
  })
})

describe('promptRow', () => {
  test('a prompt the person typed, or one of unknown origin, is theirs', async () => {
    expect(promptRow({ origin: { kind: 'composer' } })).toBe('user')
    expect(promptRow({ origin: { kind: 'bridge' } })).toBe('user')
    expect(promptRow({ origin: { kind: 'unclassified' } })).toBe('user')
    expect(promptRow({})).toBe('user')
  })

  test('a delivery of the model\'s own business is working record, an agent\'s finish among them', async () => {
    expect(promptRow({ origin: { kind: 'scheduled-trigger' } })).toBe('record')
    expect(promptRow({ origin: { kind: 'coordinator' } })).toBe('record')
    // A background command's notification.
    expect(promptRow({ origin: { kind: 'task-notification' }, task: { id: 'br5d455do', toolUseId: 'toolu_1' } })).toBe('record')
    // A subagent's finish: the model reports what it returned.
    expect(promptRow({ origin: { kind: 'task-notification' }, task: { id: 'a5d804ff68753fdeb', toolUseId: 'toolu_2' } })).toBe('record')
  })

  test('the failure of an agent the report shows the spawn of stays in the report', async () => {
    const spawns = new Set(['toolu_agent'])
    const failed = (toolUseId: string) => ({ origin: { kind: 'task-notification' as const }, task: { id: 'a1', toolUseId, status: 'failed' } })
    expect(promptRow(failed('toolu_agent'), spawns)).toBe('marked')
    // A background command that failed is the model's business.
    expect(promptRow(failed('toolu_bash'), spawns)).toBe('record')
    expect(promptRow({ origin: { kind: 'task-notification' }, task: { id: 'a1', toolUseId: 'toolu_agent', status: 'completed' } }, spawns)).toBe('record')
    expect(promptRow({ origin: { kind: 'task-notification' }, task: { id: 'a1', toolUseId: 'toolu_agent', status: 'killed' } }, spawns)).toBe('record')
  })

  test('an agent\'s failure is known by its notice\'s words where its spawn never drew', async () => {
    const notice = (text: string, status: string, toolUseId = 'toolu_unseen') => ({ origin: { kind: 'task-notification' as const }, text, task: { id: 'a1', toolUseId, status } })
    const crashed = 'Agent "Execute P3-F, the finish child" failed: Agent terminated early due to an API error: API Error: 529 Overloaded'
    // After a reload of the plugin, a resume or a fullscreen window, the view never drew the spawn.
    expect(promptRow(notice(crashed, 'failed'))).toBe('marked')
    expect(failureOf(notice(crashed, 'failed'))).toEqual({
      title: 'Agent "Execute P3-F, the finish child" failed',
      reason: 'Agent terminated early due to an API error: API Error: 529 Overloaded',
    })
    // A colon inside the agent's own name is not where the reason starts.
    expect(failureOf(notice('Agent "P4-A3: the edit protocol" failed: Error: ACP session/prompt timed out after 1800s', 'failed'))).toEqual({
      title: 'Agent "P4-A3: the edit protocol" failed',
      reason: 'Error: ACP session/prompt timed out after 1800s',
    })
    // The engine's notice as a kept row holds it: the summary inside the notification.
    const kept = `<task-notification>\n<task-id>a1</task-id>\n<tool-use-id>toolu_unseen</tool-use-id>\n<status>failed</status>\n<summary>${crashed}</summary>\n</task-notification>`
    expect(failureOf(notice(kept, 'failed'))?.title).toBe('Agent "Execute P3-F, the finish child" failed')
    // Work lost when the session before ended, whatever status the notice gives it.
    const lost = 'Background agent "P4-A2 G2: slide/design provisional layer" didn\'t finish before the previous session ended'
    expect(failureOf(notice(lost, 'stopped'))).toEqual({ title: lost })
    // A background command's failure, a monitor's, and work someone stopped stay the model's business.
    expect(promptRow(notice('Background command "Run the gates" failed with exit code 1', 'failed'))).toBe('record')
    expect(promptRow(notice('Monitor "ci" script failed (exit 2)', 'failed'))).toBe('record')
    expect(promptRow(notice('Agent "Audit 80 candidates" was stopped by user', 'killed'))).toBe('record')
    expect(promptRow(notice('Agent "Audit 80 candidates" finished', 'completed'))).toBe('record')
    expect(promptRow(notice('Background shell command didn\'t finish before the previous session ended', 'failed'))).toBe('record')
  })

  test('a thread sminos could not start stays in the report, and one that may not have started warns', async () => {
    const delivery = (line: string) => ({ origin: { kind: 'plugin' as const, name: 'sminos' }, text: `[sminos chat doperpowers 224621e3:9 from agent-thread-spawn → @you]\n${line}` })
    const refused = delivery('sminos: the thread "auth-fix" you asked for with SpawnThread was not started: the machine mini is read-only [sminos: thread request r-5f2a]')
    expect(promptRow(refused)).toBe('marked')
    expect(failureOf(refused)).toEqual({ title: 'Thread "auth-fix" was not started', reason: 'the machine mini is read-only' })
    const unknown = delivery('sminos: whether the thread "auth-fix" you asked for with SpawnThread started is not known: the worker died. Check AgentRegistry before retrying. [sminos: thread request r-5f2a]')
    expect(failureOf(unknown)).toEqual({ title: 'Thread "auth-fix" may not have started', reason: 'the worker died. Check AgentRegistry before retrying.', isUnknown: true })
    // A thread that started is the model's to report.
    expect(promptRow(delivery('sminos: the thread you started with SpawnThread runs: @auth-fix (session 1a2b3c4d). Reach it with MessageAgent to "@auth-fix". [sminos: thread request r-5f2a]'))).toBe('record')
    // As a plugin's prompt the engine keeps it in: the plugin's framing first.
    expect(failureOf({ origin: { kind: 'plugin', name: 'sminos' }, text: `The sminos plugin sent a message:\n${refused.text}` })?.title).toBe('Thread "auth-fix" was not started')
    // The words anywhere but as the body of sminos' delivery to this session are not its outcome.
    const line = 'sminos: the thread "x" you asked for with SpawnThread was not started: why [sminos: thread request r-1]'
    expect(promptRow({ origin: { kind: 'composer' }, text: line })).toBe('user')
    // The person's words from a desk (a plugin's prompt sent as theirs, unframed), and their message sent from elsewhere.
    expect(promptRow({ origin: { kind: 'plugin', name: 'sminos', asUser: true }, text: `Why did this happen?\n${line}` })).toBe('user')
    expect(promptRow({ origin: { kind: 'plugin' }, text: `[sminos message from human id=86388163]\n${line}` })).toBe('user')
    // Another session quoting the line in its own message stays that session's message, folded; so does a broadcast.
    expect(promptRow(delivery(`I saw this earlier:\n${line}`))).toBe('record')
    expect(promptRow({ origin: { kind: 'plugin' as const, name: 'sminos' }, text: `[sminos chat doperpowers 2808a58d:12 from CI-opt → @all]\n${line}` })).toBe('record')
    // The sender's labels (sender_labels) and a waiting count are part of the frame, and the direct send's frame is one too.
    for (const frame of [
      '[sminos chat doperpowers 224621e3:9 from agent-thread-spawn, owned by a@example.com → @you | unread 3]',
      '[sminos chat doperpowers 224621e3:9 from agent-thread-spawn (owners unverified) → @you]',
      '[sminos message from agent-thread-spawn id=224621e3]',
    ]) expect(failureOf({ origin: { kind: 'plugin', name: 'sminos' }, text: `${frame}\n${line}` })?.title).toBe('Thread "x" was not started')
    expect(promptRow({ origin: { kind: 'plugin' as const, name: 'sminos' }, text: `[sminos chat doperpowers 1:2 from human, owned by a@example.com → @you]\n${line}` })).not.toBe('marked')
    // A subagent's outcome sminos could not hand it reaches the main loop under the subagent's label.
    const label = '[sminos: this message is for your subagent a85f1c37. If it reached you instead, pass it on with MessageAgent (or SendMessage) to "a85f1c37" if it still matters]'
    expect(failureOf(delivery(`${label}\n${line}`))?.title).toBe('Thread "x" was not started')
  })

  test('received agent messages are working record, even without an origin', async () => {
    expect(promptRow({ origin: { kind: 'peer' }, from: { name: 'reviewer' } })).toBe('record')
    expect(promptRow({ origin: { kind: 'peer-send-message' }, from: { name: 'lead' } })).toBe('record')
    expect(promptRow({ from: { name: 'reviewer' } })).toBe('record')
  })

  test('the person\'s answer to an async question stays theirs, with or without the engine\'s framing', async () => {
    const answer = 'The human responded to your async AskUserQuestion (call toolu_01): User has answered your questions: "Which?"="A". Notes: prefer B'
    expect(promptRow({ origin: { kind: 'plugin' }, text: answer })).toBe('user')
    expect(promptRow({ origin: { kind: 'plugin' }, text: `The doperpowers plugin sent a message:\n${answer}` })).toBe('user')
    // The ask moves to the sminos plugin; a transcript holds its framing or doperpowers'.
    expect(promptRow({ origin: { kind: 'plugin' }, text: `The sminos plugin sent a message:\n${answer}` })).toBe('user')
    expect(promptRow({ origin: { kind: 'plugin' }, text: `The cua plugin sent a message:\n${answer}` })).toBe('record')
    // Any other plugin prompt is the model's business.
    expect(promptRow({ origin: { kind: 'plugin' }, text: 'Continue from the summary.' })).toBe('record')
    expect(promptRow({ origin: { kind: 'plugin' }, text: 'The doperpowers plugin sent a message:\nContinue from the summary.' })).toBe('record')
  })

  test('a sminos delivery is read by its frame: the person\'s stays, another session\'s is working record', async () => {
    // The bridge submits both as the person's words, under its own plugin's origin.
    expect(promptRow({ origin: { kind: 'plugin' }, text: '[sminos message from CI-opt id=2808a58d]\nCI-opt: the hold is granted.' })).toBe('record')
    expect(promptRow({ origin: { kind: 'plugin' }, text: '[sminos message from human id=86388163]\nstatus?' })).toBe('user')
    // A `say` arrives in the chat frame; the project's name may hold spaces.
    expect(promptRow({ origin: { kind: 'plugin' }, text: '[sminos chat my project 86388163:7 from human → @you]\n@rover status?' })).toBe('user')
    expect(promptRow({ origin: { kind: 'plugin' }, text: '[sminos chat doperpowers 2808a58d:12 from CI-opt → @you]\nthe hold is granted.' })).toBe('record')
    expect(promptRow({ origin: { kind: 'plugin' }, text: '[sminos chat doperpowers 2808a58d:12 from CI-opt → @you | unread 3]\nthe hold is granted.' })).toBe('record')
    expect(promptRow({ origin: { kind: 'plugin' }, text: '[sminos chat doperpowers 2808a58d:13 from CI-opt → @all]\nheads up' })).toBe('record')
    expect(promptRow({ origin: { kind: 'plugin' }, text: '[sminos chat doperpowers 86388163:8 from human → @all | unread 2]\nstop' })).toBe('user')
    // Typed at the prompt, a chat frame is still the person's.
    expect(promptRow({ origin: { kind: 'composer' }, text: '[sminos chat doperpowers 2808a58d:12 from CI-opt → @you]\nquoted' })).toBe('user')
    // The inbox frame, where no bridge runs, comes with no stamp the engine can name.
    expect(promptRow({ origin: { kind: 'unclassified' }, text: '[sminos message from CI-opt id=2808a58d]\nhi' })).toBe('record')
    // What the person typed is theirs, whatever it opens with.
    expect(promptRow({ origin: { kind: 'composer' }, text: '[sminos message from CI-opt id=2808a58d]\nquoted' })).toBe('user')
    // A plugin's other prompts stay working record.
    expect(promptRow({ origin: { kind: 'plugin' }, text: 'Continue from the summary.' })).toBe('record')
  })

  test("the person's words sminos's bridge sends unframed are theirs; its wake is the run's", async () => {
    // A desk's or MAWS's composer sends through the bridge with no frame, under sminos's origin and `asUser` (such
    // a prompt read as record, so a run of working record crossed it and its summary stated what the words claimed).
    const bridged = { kind: 'plugin' as const, name: 'sminos', asUser: true as const }
    expect(promptRow({ origin: bridged, text: 'run echo hi, please' })).toBe('user')
    expect(promptRow({ origin: bridged, text: '[sminos bridge]\nA message for you was added to the conversation after your turn was stopped.' })).toBe('record')
    // Framed, it is still who the frame names.
    expect(promptRow({ origin: bridged, text: '[sminos message from CI-opt id=2808a58d]\nCI-opt: the hold is granted.' })).toBe('record')
    expect(promptRow({ origin: bridged, text: '[sminos message from human id=2808a58d]\nhi' })).toBe('user')
    // Without `asUser`, a plugin's unframed prompt stays the model's business.
    expect(promptRow({ origin: { kind: 'plugin', name: 'sminos' }, text: 'run echo hi, please' })).toBe('record')
  })

  test("the question sheet's answer at an idle prompt is mixed: the person's picks read, its envelope the run's", async () => {
    const sminos = { kind: 'plugin' as const, name: 'sminos' }
    for (const text of [SHEET_ENVELOPE, SHEET_IDLE, SHEET_MOVED, `The sminos plugin sent a message:\n${SHEET_IDLE}${PLUGIN_FRAMING}`]) {
      expect(promptRow({ origin: sminos, text })).toBe('mixed')
    }
    // Typed or pasted at the prompt, it is the person's whole.
    expect(promptRow({ origin: { kind: 'composer' }, text: SHEET_ENVELOPE })).toBe('user')
    // Sent by another plugin, framed or as the row draws it, or a notice with no envelope under it, it is the record it was.
    expect(promptRow({ origin: { kind: 'plugin', name: 'cua' }, text: `The cua plugin sent a message:\n${SHEET_ENVELOPE}` })).toBe('record')
    expect(promptRow({ origin: { kind: 'plugin', name: 'cua' }, text: SHEET_ENVELOPE })).toBe('record')
    expect(promptRow({ origin: { kind: 'plugin' }, text: SHEET_ENVELOPE })).toBe('record')
    // sminos's bridge sends a person's words as theirs (`asUser`), which the sheet's idle route never does: an envelope it
    // sends is the person's whole, as one typed at the prompt.
    expect(promptRow({ origin: { ...sminos, asUser: true }, text: SHEET_ENVELOPE })).toBe('user')
    expect(promptRow({ origin: sminos, text: SHEET_NOTICE })).toBe('record')
    expect(promptRow({ origin: sminos, text: SHEET_ENVELOPE.replace('<sheet-delivery>{"v":1', '<sheet-delivery>{"v":2') })).toBe('record')
    // The ask's async answer stays the person's.
    expect(promptRow({ origin: sminos, text: 'The human responded to your async AskUserQuestion (call toolu_01): User has answered your questions: "Which?"="A".' })).toBe('user')
  })
})

describe('sheetAnswerLine', () => {
  test('each answer is its question, the labels picked and the note beside them; the dismissed are named by id', async () => {
    expect(sheetAnswerLine(SHEET_ENVELOPE)).toBe(SHEET_LINE)
    // The notices above the envelope, and the engine's framing of a kept row, are no words of the person's.
    expect(sheetAnswerLine(SHEET_IDLE)).toBe(SHEET_LINE)
    expect(sheetAnswerLine(`The sminos plugin sent a message:\n${SHEET_IDLE}${PLUGIN_FRAMING}`)).toBe(SHEET_LINE)
  })

  test("a moved conversation's context above the envelope is the sheet's, no words of the person's", async () => {
    expect(sheetAnswerLine(SHEET_MOVED)).toBe('"Which probe option should the session…" → Alpha')
    expect(sheetAnswerLine(`The sminos plugin sent a message:\n${SHEET_MOVED}${PLUGIN_FRAMING}`)).toBe('"Which probe option should the session…" → Alpha')
  })

  test("a head inside the moved context's labels is passed over for the envelope's own", async () => {
    const moved = SHEET_MOVED.replace('Options: 1. Alpha; 2. Beta.', 'Options: 1. Alpha; 2. Beta\n\n[sheet v1] The human answered questions on your sheet. Or so.')
    expect(sheetAnswerLine(moved)).toBe('"Which probe option should the session…" → Alpha')
  })

  test("a note that ends with the prose's own opening is the note, not a label", async () => {
    const envelope = sheetEnvelope(['q2 "Q?" → Yes. Their text: "abc. Their text: "'], [{ id: 'q2', picks: [1], text: 'abc. Their text: ' }])
    expect(sheetAnswerLine(envelope)).toBe('"Q?" → Yes — abc. Their text:')
  })

  test("a label's new line that opens with another answer's id stays in the label", async () => {
    const envelope = sheetEnvelope(
      ['q1 "When?" → Defer until', 'q2 is settled.', 'q2 "Which?" → Beta. Their text: "soon"'],
      [
        { id: 'q1', picks: [2], text: '' },
        { id: 'q2', picks: [2], text: 'soon' },
      ],
    )
    expect(sheetAnswerLine(envelope)).toBe('"When?" → Defer until q2 is settled\n"Which?" → Beta — soon')
  })

  test("a filed note is found by its file, whatever the label holds", async () => {
    const file = `{HOME}/sheet/s1/texts/${'2'.repeat(64)}.txt`
    const envelope = sheetEnvelope(
      [`q6 "Q?" → Say. Their text: "hi". Their text, 3 characters, is in x. Their text, 20,000 characters, is in ${file} and begins: "${'c'.repeat(500)}…"`],
      [{ id: 'q6', picks: [1], text: 'c'.repeat(500), textCut: true, textFile: file }],
    )
    expect(sheetAnswerLine(envelope)).toBe(`"Q?" → Say. Their text: "hi". Their text, 3 characters, is in x — ${'c'.repeat(500)}…`)
  })

  test('a question or a label that holds the prose\'s own marks still gives the labels picked, the question shown decoded', async () => {
    const envelope = sheetEnvelope(
      ['q3 "Ship \\"now\\" → or wait? Their text: \\"x\\"" → Now, then verify. Their text: "after the 5 p.m. freeze. Their text, 3 characters, is in"'],
      [{ id: 'q3', picks: [2], text: 'after the 5 p.m. freeze. Their text, 3 characters, is in' }],
    )
    expect(sheetAnswerLine(envelope)).toBe('"Ship "now" → or wait? Their text: "x"" → Now, then verify — after the 5 p.m. freeze. Their text, 3 characters, is in')
  })

  test('a long text is shown as far as the block holds it; a filed one too, with or without picks', async () => {
    const head = 'a'.repeat(500)
    const file = (n: string) => `{HOME}/sheet/s1/texts/${n.repeat(64)}.txt`
    const filed = sheetEnvelope(
      [
        `q1 "Q1?" → their text, 20,000 characters, is in ${file('0')} and begins: "${head}…"`,
        `q2 "Q2?" → Yes. Their text, 20,000 characters, is in ${file('1')} and begins: "${head}…"`,
        `q3 "Q3?" → No. Their text: "${'b'.repeat(600)}"`,
      ],
      [
        { id: 'q1', picks: [], text: head, textCut: true, textFile: file('0') },
        { id: 'q2', picks: [1], text: head, textCut: true, textFile: file('1') },
        // Filed or not, by whether the envelope had room: this one had.
        { id: 'q3', picks: [2], text: 'b'.repeat(500), textCut: true, textFile: file('3') },
      ],
    )
    expect(sheetAnswerLine(filed)).toBe([`"Q1?" → ${head}…`, `"Q2?" → Yes — ${head}…`, `"Q3?" → No — ${'b'.repeat(500)}…`].join('\n'))
  })

  test('many answers stay within what the terminal draws of a prompt: notes cut shorter, then the rest counted', async () => {
    const batch = (n: number) =>
      sheetEnvelope(
        Array.from({ length: n }, (_, i) => `q${i + 1} "Q?" → their text: "${'x'.repeat(600)}"`),
        Array.from({ length: n }, (_, i) => ({ id: `q${i + 1}`, picks: [], text: 'x'.repeat(500), textCut: true as const })),
      )
    const thirty = sheetAnswerLine(batch(30)) ?? ''
    expect(thirty.length).toBeLessThanOrEqual(PROMPT_DRAWN_MAX)
    expect(thirty.split('\n')).toEqual(Array.from({ length: 30 }, () => `"Q?" → ${'x'.repeat(200)}…`))
    const many = (sheetAnswerLine(batch(200)) ?? '').split('\n')
    expect(many.join('\n').length).toBeLessThanOrEqual(PROMPT_DRAWN_MAX)
    const counted = /^… and (\d+) more answers$/.exec(many.at(-1) ?? '')
    expect(counted).not.toBeNull()
    expect(many.length - 1 + Number(counted?.[1])).toBe(200)
    expect(many[0]).toBe(`"Q?" → ${'x'.repeat(80)}…`)
  })

  test('a note is one line, its control characters out; images are counted', async () => {
    const envelope = sheetEnvelope(
      ['q4 "Q?" → their text: "one\\n\\ttwo\\u0007"', '[Image source: /s/a.png]', '[Image source: /s/b.png]'],
      [{ id: 'q4', picks: [], text: 'one\n\ttwo\u0007', images: ['/s/a.png', '/s/b.png'] }],
    )
    expect(sheetAnswerLine(envelope)).toBe('"Q?" → one two (2 images)')
  })

  test('a dismissal alone is its fact; an envelope that says more follows reads as any other', async () => {
    const dismissed = '[sheet v1] The human dismissed questions on your sheet; no answer will come for them.\nDismissed: q4.\n<sheet-delivery>{"v":1,"keys":["page-00000004"],"answered":[],"dismissed":["q4"]}</sheet-delivery>'
    expect(sheetAnswerLine(dismissed)).toBe('q4 · Dismissed')
    expect(sheetAnswerLine(SHEET_ENVELOPE.replace('on your sheet.', 'on your sheet. More follows.').replace('"dismissed":["q9","q11"]', '"dismissed":["q9","q11"],"more":true'))).toBe(SHEET_LINE)
  })

  test('an answer whose prose cannot be read names its picks by place, and its id for its question', async () => {
    const envelope = sheetEnvelope(['q5 → Yes.'], [{ id: 'q5', picks: [1], text: '' }])
    expect(sheetAnswerLine(envelope)).toBe('q5 → option 1')
  })

  test('a question past 40 code points is cut at the last space from the 24th on, else hard at the 40th', async () => {
    const answered = (...ids: string[]) => ids.map((id) => ({ id, picks: [1], text: '' }))
    const envelope = sheetEnvelope(
      [
        // Whole at 40 code points exactly.
        `q1 "${'a bc'.repeat(10)}" → Yes.`,
        // A space at the 37th code point is the last in range.
        'q2 "Which approach should we take for the database migration?" → Yes.',
        // The first space in range keeps 24 code points; none comes after it.
        `q3 "abcdefghi jklmnopqrstuvw ${'w'.repeat(40)}" → Yes.`,
        // A space only before the 24th: hard at the 40th.
        `q4 "ab ${'x'.repeat(60)}" → Yes.`,
        // Code points, not UTF-16 units.
        `q5 "${'😀'.repeat(41)}" → Yes.`,
        // A space right after the 40th code point ends the cut cleanly.
        `q6 "${'x'.repeat(40)} ${'y'.repeat(9)}" → Yes.`,
        // Runs of spaces count as one before the cut.
        `q7 "Deploy?${' '.repeat(33)}Only after QA?" → Yes.`,
      ],
      answered('q1', 'q2', 'q3', 'q4', 'q5', 'q6', 'q7'),
    )
    expect(sheetAnswerLine(envelope)?.split('\n')).toEqual([
      `"${'a bc'.repeat(10)}" → Yes`,
      '"Which approach should we take for the…" → Yes',
      '"abcdefghi jklmnopqrstuvw…" → Yes',
      `"ab ${'x'.repeat(37)}…" → Yes`,
      `"${'😀'.repeat(40)}…" → Yes`,
      `"${'x'.repeat(40)}…" → Yes`,
      '"Deploy? Only after QA?" → Yes',
    ])
  })

  test('a question is one line, its JSON read; an answer with no words says it was answered', async () => {
    const envelope = sheetEnvelope(['q1 "Two\\nlines\\tand \\u00e9?" → their text: "x"', 'q2 "Anything?" → .'], [
      { id: 'q1', picks: [], text: 'x' },
      { id: 'q2', picks: [], text: '' },
    ])
    expect(sheetAnswerLine(envelope)).toBe('"Two lines and é?" → x\n"Anything?" answered')
  })

  test('an answer whose question cannot be read keeps its id, beside one whose question can', async () => {
    const envelope = sheetEnvelope(
      ['q1 → Yes.', 'q2 "Bad \\x escape" → Yes.', 'q3 "" → Yes.', 'q4 "Fine?" → Yes.'],
      [
        { id: 'q1', picks: [1], text: '' },
        { id: 'q2', picks: [1], text: '' },
        { id: 'q3', picks: [1], text: '' },
        { id: 'q4', picks: [1], text: '' },
      ],
    )
    expect(sheetAnswerLine(envelope)).toBe('q1 → option 1\nq2 → Yes\nq3 → Yes\n"Fine?" → Yes')
  })

  test('a text that is no envelope gives nothing', async () => {
    for (const text of ['Continue from the summary.', SHEET_NOTICE, SHEET_ENVELOPE.slice(0, -1), `x\n${SHEET_ENVELOPE}`, SHEET_ENVELOPE.replace('"answered":[', '"answered":7,"x":[')]) {
      expect(sheetAnswerLine(text)).toBeUndefined()
    }
  })
})

describe('rows', () => {
  // The plugin under test.
  const PLUGIN = 'to-human'

  test('incoming messages fold into the surrounding run and remain available when unfolded', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
    await message('m1', '<message>Checking.</message>')
    const first = await message('r1', 'Working.')
    const incoming = await $.ui.mount({
      plugin: PLUGIN,
      surface: 'terminal',
      component: 'UserMessage',
      requestId: 'peer1',
      props: { text: 'Review ready.', origin: { kind: 'peer' }, from: { name: 'reviewer' }, isExpanded: false },
    })
    const last = await message('r2', 'Reading the review.')
    await message('m2', '<message>Checked.</message>')

    expect(await first.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await incoming.find({ type: 'Text', text: 'Review ready.' })).toBeUndefined()
    expect(await incoming.find({ type: 'Button' })).toBeUndefined()
    expect(await last.find({ type: 'Button' })).toBeUndefined()
    await first.press({ key: 'to-human-toggle' })
    expect(await incoming.find({ type: 'Text', text: 'Review ready.' })).toBeDefined()
    expect(await last.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
  })

  test('a run whose last call runs under the pill draws its fold under the pill, and under the row once the call is done', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string; hint?: string }).text ?? (e.props as { hint?: string }).hint ?? e.component)] }))
    await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'm1', props: { text: '<message>Checking.</message>', isFirstOfReply: true } })
    const first = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'r1', props: { text: 'Working.', isFirstOfReply: true } })
    const props = { tool_use_id: 'b1', tool: 'Bash', input: { command: 'sleep 9' }, isRunning: true, isErrored: false, isInterrupted: false }
    const call = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: 'b1', props } as never)
    await first.press({ key: 'to-human-toggle' })
    // Before the pill shows, the live row is the run's end.
    expect(await call.find({ type: 'Button', text: 'fold to report' })).toBeDefined()

    const pill = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolProgress', requestId: 'b1',
      props: { tool_use_id: 'b1', kind: 'background_hint', hint: '(ctrl+b to run in background)' },
    } as never)
    await call.redraw(props as never)
    expect(await call.find({ type: 'Button', text: 'fold to report' })).toBeUndefined()
    expect(await pill.find({ type: 'Text', text: '(ctrl+b to run in background)' })).toBeDefined()
    expect(await pill.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    await pill.press({ key: 'to-human-toggle' })
    expect(await first.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await pill.find({ type: 'Button', text: 'fold to report' })).toBeUndefined()
    await first.press({ key: 'to-human-toggle' })

    await call.redraw({ ...props, isRunning: false, output: { stdout: '', stderr: '' } } as never)
    const result = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolResult', requestId: 'b1',
      props: { tool_use_id: 'b1', tool: 'Bash', output: { stdout: '', stderr: '' }, isErrored: false },
    } as never)
    expect(await result.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    expect((await result.findAll({ type: 'Box' })).some((box) => box.props.marginTop === 1 && box.text === '‹ fold to report')).toBe(true)
  })

  test('a live group draws its fold again once the call its pill named is done', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string; hint?: string }).text ?? (e.props as { hint?: string }).hint ?? e.component)] }))
    await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'm1', props: { text: '<message>Checking.</message>', isFirstOfReply: true } })
    const live = (...running: string[]) => ({
      calls: ['b1', 'b2'].map((id) => ({ tool_use_id: id, tool: 'Bash', input: {}, isRunning: running.includes(id), isErrored: false, isInterrupted: false })),
      isExpanded: false, isActive: true,
    })
    const pillOf = (id: string) => ({ tool_use_id: id, kind: 'background_hint', hint: '(ctrl+b to run in background)' })
    const hasFold = async (row: { find: (query: { type: 'Button'; text: string }) => Promise<unknown> }) =>
      (await row.find({ type: 'Button', text: 'fold to report' })) !== undefined
    const group = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'g1', props: live('b1', 'b2') } as never)
    await group.press({ key: 'to-human-toggle' })
    expect(await hasFold(group)).toBe(true)

    const pill = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'ToolProgress', requestId: 'b1', props: pillOf('b1') } as never)
    await group.redraw(live('b1', 'b2') as never)
    expect([await hasFold(group), await hasFold(pill)]).toEqual([false, true])

    // The pill moves on to the next call still running, and leaves with it.
    await pill.redraw(pillOf('b2') as never)
    await group.redraw(live('b2') as never)
    expect([await hasFold(group), await hasFold(pill)]).toEqual([false, true])
    await pill.unmount()
    await group.redraw(live() as never)
    expect(await hasFold(group)).toBe(true)
    await group.press({ key: 'to-human-toggle' })
    expect(await group.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('an expanded group draws its fold under its last call alone, whichever of its calls the pill names', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string; hint?: string }).text ?? (e.props as { hint?: string }).hint ?? e.component)] }))
    await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'm1', props: { text: '<message>Checking.</message>', isFirstOfReply: true } })
    const first = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'r1', props: { text: 'Working.', isFirstOfReply: true } })
    const bash = (id: string, isRunning: boolean) => ({ tool_use_id: id, tool: 'Bash', input: { command: id }, isRunning, isErrored: false, isInterrupted: false })
    await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'g1',
      props: { calls: [{ tool_use_id: 'b1', tool: 'Bash', input: {} }, { tool_use_id: 'b2', tool: 'Bash', input: {} }], isExpanded: true, isActive: true },
    } as never)
    const slow = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: 'b1', props: bash('b1', true) } as never)
    const fast = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: 'b2', props: { ...bash('b2', false), output: 'ok' } } as never)
    const pill = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolProgress', requestId: 'b1',
      props: { tool_use_id: 'b1', kind: 'background_hint', hint: '(ctrl+b to run in background)' },
    } as never)
    await first.press({ key: 'to-human-toggle' })
    await slow.redraw(bash('b1', true) as never)
    await fast.redraw({ ...bash('b2', false), output: 'ok' } as never)
    await pill.redraw({ tool_use_id: 'b1', kind: 'background_hint', hint: '(ctrl+b to run in background)' } as never)
    const folds = [slow, fast, pill].map(async (row) => (await row.findAll({ type: 'Button', text: 'fold to report' })).length)
    expect(await Promise.all(folds)).toEqual([0, 1, 0])
  })

  test('another session\'s sminos message folds into the run; the person\'s own stays', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
    const delivery = (requestId: string, text: string) =>
      $.ui.mount({
        plugin: PLUGIN,
        surface: 'terminal',
        component: 'UserMessage',
        requestId,
        props: { text, origin: { kind: 'plugin', name: 'doperpowers', asUser: true }, isExpanded: false },
      })
    await message('m1', '<message>Waiting on CI.</message>')
    const peer = await delivery('d1', '[sminos message from CI-opt id=2808a58d]\nCI-opt: the hold is granted.')
    const own = await delivery('d2', '[sminos message from human id=86388163]\nstatus?')

    expect(await peer.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await peer.find({ type: 'Text', text: '[sminos message from CI-opt id=2808a58d]\nCI-opt: the hold is granted.' })).toBeUndefined()
    expect(await own.find({ type: 'Text', text: '[sminos message from human id=86388163]\nstatus?' })).toBeDefined()
  })

  test('the band draws its line under what the hooks beneath draw there', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    // Beneath the view: the ask's open-question line, as the doperpowers plugin draws it.
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [e.component === 'AbovePrompt' ? '1 open question' : String((e.props as { text?: string }).text ?? e.component)],
    }))
    await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'm1', props: { text: '<message>Asked.</message>', isFirstOfReply: true } })
    const band = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'AbovePrompt',
      props: { hasSurvey: false, isWorking: false, isCollapsed: false, maxRows: 5, bodyColumns: 80, scroll: { offset: 0, bodyRows: 5 }, view: {} },
    })
    // What is beneath draws in the view's column, ahead of its line; the kit
    // draws it as a ref in its place (its text then follows the tree).
    expect(await band.keepsBeneath()).toBe(true)
    const column = JSON.stringify(await band.drawn())
    expect(column.indexOf('"type":"engine"')).toBeGreaterThan(-1)
    expect(column.indexOf('"type":"engine"')).toBeLessThan(column.indexOf('to-human view'))
    expect(await band.find({ type: 'Button', text: 'full transcript' })).toBeDefined()
  })

  test('an agent\'s finish notification stands in the run it falls in', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    // The engine's own drawing beneath the mod: the row's text, one line.
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))

    // Nothing keeps these rows, so they stand in the order they first drew:
    // each is mounted once the row above it has drawn. Mounts raised at once
    // reach the hooks in no order the test sets: from 2.1.326 the host enters
    // them hook by hook, in the order the plugin registered its hooks, which
    // put the notification's row ahead of every message's.
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
    await message('m1', '<message>One.</message>')
    const first = await message('u1', 'Working.')
    const note = await $.ui.mount({
      plugin: PLUGIN,
      surface: 'terminal',
      component: 'UserMessage',
      requestId: 'n1',
      props: {
        text: 'Agent "Resolve the merge" finished · 5m 3s',
        origin: { kind: 'task-notification' },
        isExpanded: false,
        task: { id: 'a1', toolUseId: 'toolu_1' },
      },
    })
    await message('m2', '<message>Two.</message>')
    const second = await message('u2', 'More.')

    // The first unmarked message opens the run the notification stands in; the
    // second opens the run after the second mark. The notification draws no
    // button of its own.
    expect(await first.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await second.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await note.find({ type: 'Button' })).toBeUndefined()

    // Unfolded from its first row, the run ends at the notification, which
    // draws the fold; the first row does not.
    await first.press({ key: 'to-human-toggle' })
    expect(await note.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    expect(await first.find({ type: 'Button', text: 'fold to report' })).toBeUndefined()
  })

  test('an agent\'s failure draws in the report as its own row, though its spawn never drew', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
    await message('m1', '<message>One.</message>')
    const first = await message('u1', 'Working.')
    const failed = await $.ui.mount({
      plugin: PLUGIN,
      surface: 'terminal',
      component: 'UserMessage',
      requestId: 'n1',
      props: {
        text: 'Agent "Resolve the merge" failed: Agent terminated early due to an API error: API Error: 529 Overloaded',
        origin: { kind: 'task-notification' },
        isExpanded: false,
        task: { id: 'a1', toolUseId: 'toolu_unseen', status: 'failed' },
      },
    })
    const second = await message('u2', 'Retrying.')

    // The failure is the report's: a row of its own, not the engine's notice, and no button.
    expect(await failed.find({ type: 'Text', text: 'Agent "Resolve the merge" failed' })).toBeDefined()
    expect(await failed.find({ type: 'Text', text: 'Agent terminated early due to an API error: API Error: 529 Overloaded' })).toBeDefined()
    expect(await failed.find({ type: 'Button' })).toBeUndefined()
    // It ends the run before it, and the record after it opens a run of its own.
    expect(await first.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await second.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

})

/**
 * A `process.run` answer for the transcript's search as the engine runs it:
 * the list's file is made (`LIST_FILE_ARGS`), the search writes `list` to it
 * (`placeArgs`), a piece is read back from it (`pieceArgs`), and the file
 * goes; `cap` is the engine's bound on one run's output, 4 MiB.
 */
const listing = (list: string, { exitCode = list === '' ? 1 : 0, cap = 4 * 1024 * 1024 } = {}) =>
  async (_: unknown, e: { argv: readonly string[] }) => {
    const script = e.argv[2] ?? ''
    const answer = (stdout: string, code = 0) => ({ value: { exitCode: code, stdout: stdout.slice(0, cap), stderr: '', isStdoutTruncated: stdout.length > cap, isStderrTruncated: false } })
    if (script.startsWith('tail -c')) {
      const from = Number(e.argv[5]) - 1
      return answer(list.slice(from, from + Number(e.argv[6])))
    }
    if (script.startsWith('mktemp')) return answer('/tmp/to-human-places.test\n')
    // The search itself: its exit code; a search that printed its list, as one did before the list went to a file, is cut at `cap`.
    if (script.includes('search')) return answer(list, exitCode)
    return answer('')
  }

// Rows the engine draws under ids the main conversation never keeps: a
// prompt's preview while it waits in the queue (the person's own, a
// hand-back), a subagent's transcript opened in the fullscreen view. The
// events below are those a probe recorded live on 2.1.322, in their order
// (`~/.local/share/fold-runs/evidence/`): rows kept before they draw, a group
// drawn while its call streams, previews drawn under a new id at each redraw.
describe('rows nothing keeps', () => {
  const PLUGIN = 'to-human'
  const engineDrawing = (on: On) =>
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
  /** A live session: a new one, whose transcript lists no rows yet. */
  const live = (on: On, list = '') => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    on('session.id', () => ({ value: 's1' }))
    on('process.run', listing(list))
  }
  const message = ($: Engine, requestId: string, text: string) =>
    $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
  const group = ($: Engine, requestId: string, calls: string[]) =>
    $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId,
      props: { calls: calls.map((id) => ({ tool_use_id: id, tool: 'Bash', input: {} })), isExpanded: false, isActive: false, isCallsOnly: true },
    } as never)
  const call = ($: Engine, id: string, tool: string, input: unknown, output?: unknown) =>
    $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: id,
      props: { tool_use_id: id, tool, input, isRunning: false, isErrored: false, isInterrupted: false, output },
    } as never)
  const prompt = ($: Engine, requestId: string, text: string, origin: Record<string, unknown>, extra: Record<string, unknown> = {}) =>
    $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'UserMessage', requestId, props: { text, origin, isExpanded: false, ...extra } } as never)
  const kept = ($: Engine, uuid: string, content: unknown[], agentId?: string) =>
    $.session.append({
      door: 'response', uuid, origin: { kind: 'model', model: 'claude-haiku' },
      message: { type: 'assistant', role: 'assistant', content },
      ...(agentId !== undefined && { agentId }),
    } as never)
  const result = ($: Engine, uuid: string, id: string) =>
    $.session.append({
      door: 'tool-result', uuid, origin: { kind: 'tool', tool: 'Bash' },
      message: { type: 'user', role: 'user', content: [{ type: 'tool_result', tool_use_id: id, content: 'ok' }] },
    } as never)
  const delivered = ($: Engine, uuid: string, door: 'delivery' | 'prompt', kind: string) =>
    $.session.append({ door, uuid, origin: { kind }, message: { type: 'user', role: 'user', content: [{ type: 'text', text: 'x' }] } } as never)
  const bashUse = (id: string) => ({ type: 'tool_use', id, name: 'Bash', input: {} })
  const peer = { origin: { kind: 'peer' }, from: { name: 'general-purpose' } }
  const QUEUED = 'Queued note from me while you work: no reply needed, carry on.'

  /** The turn's start as the probe saw it: the prompt, a message sent, then a group whose call streams before its row is kept. */
  const turnStart = async ($: Engine) => {
    await delivered($, 'p0', 'prompt', 'composer')
    await prompt($, 'p0', 'Run the steps.', { kind: 'composer' })
    await kept($, 'a0', [{ type: 'tool_use', id: 'toolu_m1', name: MESSAGE_TOOL, input: { text: 'starting six' } }])
    await call($, 'toolu_m1', MESSAGE_TOOL, { text: 'starting six' }, 'sent')
    await result($, 'u0', 'toolu_m1')
    const first = await group($, 'grouped-b1', ['toolu_b1'])
    await kept($, 'a1', [bashUse('toolu_b1')])
    await result($, 'u1', 'toolu_b1')
    return first
  }

  test('a prompt typed into a running turn draws no button more, however often its preview redraws', async ($, on) => {
    live(on)
    const first = await turnStart($)
    // The person types while a command runs: the queued prompt draws under a new id at each redraw.
    const previews = [await prompt($, 'q1', QUEUED, { kind: 'composer' }), await prompt($, 'q2', QUEUED, { kind: 'composer' }), await prompt($, 'q3', QUEUED, { kind: 'composer' })]
    // The command's notification, then the prompt itself, kept into the turn.
    await delivered($, 'n1', 'delivery', 'task-notification')
    const note = await prompt($, 'n1', 'Background command finished', { kind: 'task-notification' }, { task: { id: 't1', status: 'completed', toolUseId: 'toolu_b1' } })
    await delivered($, 'p1', 'delivery', 'composer')
    const typed = await prompt($, 'p1', QUEUED, { kind: 'composer' })
    const second = await group($, 'grouped-b2', ['toolu_b2'])
    await kept($, 'a2', [bashUse('toolu_b2')])

    for (const preview of previews) {
      expect(await preview.find({ type: 'Text', text: QUEUED })).toBeDefined()
      expect(await preview.find({ type: 'Button' })).toBeUndefined()
    }
    expect(await first.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await note.find({ type: 'Button' })).toBeUndefined()
    // The prompt kept into the turn is the person's and cuts the run, as it shows.
    expect(await typed.find({ type: 'Text', text: QUEUED })).toBeDefined()
    // A live run's button reads its newest call's line (folds.tsx): here a Bash call's, with no description.
    expect((await second.find({ type: 'Button' }))?.text).toBe('› Bash')
  })

  test("a subagent's message relayed to main draws as a message headed by its task, and ends the run before it", async ($, on) => {
    live(on)
    const session = mock.session(on)
    on('agent.list', () => ({ value: [{ id: 'agent-1', description: 'Fix the parser', type: 'general-purpose', kind: 'local_agent' }] }) as never)
    const first = await turnStart($)
    // The subagent's call, which the message mod keeps in main as a plugin's own notice (its id minted).
    await $.tool.call({ tool: MESSAGE_TOOL, tool_use_id: 'toolu_s1', text: 'The **gh** login expired.', agentId: 'agent-1' } as never)
    const notice = session.appended().find((row) => row.door === 'note')!
    const text = relayedText('Fix the parser', 'The **gh** login expired.')
    expect(notice.message).toMatchObject({ type: 'system', name: RELAYED, content: [{ type: 'text', text }] })
    // The kit mounts the engine's components alone: the plugin's site is raised as the terminal raises it.
    const props = { text, data: { from: 'Fix the parser', agentId: 'agent-1', type: 'general-purpose' } }
    const drawn = JSON.stringify(await $.ui.render({ surface: 'terminal', plugin: PLUGIN, component: RELAYED_COMPONENT, requestId: `row:${notice.uuid}`, props } as never))
    const second = await group($, 'grouped-b2', ['toolu_b2'])
    await kept($, 'a2', [bashUse('toolu_b2')])

    expect(drawn).toContain(JSON.stringify(' · from subagent "Fix the parser"'))
    expect(drawn).toContain(JSON.stringify('The **gh** login expired.'))
    // Its header is for an export and the engine's own line: the view draws the message alone; with unread tracking
    // off by default (`ENABLE_INBOX_READS=0`), only the subagent `[ reply ]` button is drawn.
    expect(drawn).not.toContain('From subagent')
    expect(drawn.match(/"type":"Button"/g)).toHaveLength(1)
    expect(drawn).not.toContain(JSON.stringify(`${READ_KEY}${notice.uuid}`))
    expect(drawn).toContain(JSON.stringify(`${REPLY_KEY}${notice.uuid}`))
    // The runs on each side are two, each with its button, past the next step's end too (which sets apart a drawn
    // row nothing placed): the first closed by the message, its summary still to come (no model answers here), the
    // second live, reading its call.
    await result($, 'u2', 'toolu_b2')
    expect((await first.find({ type: 'Button' }))?.text).toBe('› working record')
    expect((await second.find({ type: 'Button' }))?.text).toBe('› Bash')
  })

  test('a hand-back queued right after a row the person reads leaves the next run its button', async ($, on) => {
    live(on)
    await delivered($, 'p0', 'prompt', 'composer')
    await prompt($, 'p0', 'Run the steps.', { kind: 'composer' })
    await kept($, 'a0', [{ type: 'tool_use', id: 'toolu_m1', name: MESSAGE_TOOL, input: { text: 'waiting' } }])
    await call($, 'toolu_m1', MESSAGE_TOOL, { text: 'waiting' }, 'sent')
    await result($, 'u0', 'toolu_m1')
    // The group draws while its call streams; the agent's hand-back, queued, draws its preview.
    const first = await group($, 'grouped-b1', ['toolu_b1'])
    const preview = await prompt($, 'h0', 'done', peer.origin, { from: peer.from })
    await kept($, 'a1', [bashUse('toolu_b1')])
    await result($, 'u1', 'toolu_b1')
    await delivered($, 'h1', 'delivery', 'peer')
    const handBack = await prompt($, 'h1', 'done', peer.origin, { from: peer.from })

    expect((await first.find({ type: 'Button' }))?.text).toBe('› Bash')
    expect(await preview.find({ type: 'Button' })).toBeUndefined()
    expect(await preview.find({ type: 'Text', text: 'done' })).toBeUndefined()
    expect(await handBack.find({ type: 'Button' })).toBeUndefined()
  })

  test("a run unfolded mid-turn is not cut by a preview and keeps its fold at its end", async ($, on) => {
    live(on)
    const first = await turnStart($)
    await first.press({ key: 'to-human-toggle' })
    await prompt($, 'q1', QUEUED, { kind: 'composer' })
    await prompt($, 'q2', QUEUED, { kind: 'composer' })
    await delivered($, 'n1', 'delivery', 'task-notification')
    const note = await prompt($, 'n1', 'Background command finished', { kind: 'task-notification' }, { task: { id: 't1', status: 'completed', toolUseId: 'toolu_b1' } })

    expect(await note.find({ type: 'Text', text: 'Background command finished' })).toBeDefined()
    expect(await note.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    expect(await note.find({ type: 'Button', text: 'working record' })).toBeUndefined()
    expect(await first.find({ type: 'Button', text: 'fold to report' })).toBeUndefined()
  })

  test("an agent's transcript, opened mid-turn, draws as the engine does and leaves the main run whole", async ($, on) => {
    live(on)
    const first = await turnStart($)
    // The agent's rows, kept as it ran, drawn once its transcript is opened.
    await kept($, 'x1', [{ type: 'text', text: '<message>agent hello</message>' }], 'agent-1')
    await kept($, 'x2', [bashUse('toolu_a1')], 'agent-1')
    const agentGroup = await group($, 'grouped-x2', ['toolu_a1'])
    const agentText = await message($, 'x1', '<message>agent hello</message>')
    // Back in the main view, the turn goes on: the agent's hand-back, then more calls.
    await delivered($, 'h1', 'delivery', 'peer')
    const handBack = await prompt($, 'h1', 'done', peer.origin, { from: peer.from })
    const second = await group($, 'grouped-b2', ['toolu_b2'])
    await kept($, 'a2', [bashUse('toolu_b2')])

    expect(await agentText.find({ type: 'Text', text: '<message>agent hello</message>' })).toBeDefined()
    expect(await agentGroup.find({ type: 'Text', text: 'ToolGroup' })).toBeDefined()
    expect(await agentGroup.find({ type: 'Button' })).toBeUndefined()
    // One run between the message and the turn's end, behind the first group's one button.
    expect((await first.find({ type: 'Button' }))?.text).toBe('› Bash')
    expect(await handBack.find({ type: 'Button' })).toBeUndefined()
    expect(await second.find({ type: 'Button' })).toBeUndefined()
    await first.press({ key: 'to-human-toggle' })
    expect(await handBack.find({ type: 'Text', text: 'done' })).toBeDefined()
    expect(await second.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
  })

  test('an agent row that drew before it was kept leaves the main order once it is', async ($, on) => {
    live(on)
    const first = await turnStart($)
    // The agent writes while its transcript is open: its row draws as it streams.
    const agentText = await message($, 'x1', '<message>agent hello</message>')
    const later = await group($, 'grouped-b2', ['toolu_b2'])
    await kept($, 'x1', [{ type: 'text', text: '<message>agent hello</message>' }], 'agent-1')
    await kept($, 'a2', [bashUse('toolu_b2')])

    expect(await agentText.find({ type: 'Text', text: '<message>agent hello</message>' })).toBeDefined()
    expect((await first.find({ type: 'Button' }))?.text).toBe('› Bash')
    expect(await later.find({ type: 'Button' })).toBeUndefined()
  })

  test("an agent's older rows, kept before the module loaded, stand in no run once the main conversation's step ends", async ($, on) => {
    live(on)
    const first = await turnStart($)
    // Its transcript opened: its prompt, its marked text, its group, none of them kept as the module saw.
    const agentPrompt = await prompt($, 'x0', 'Write the document.', { kind: 'coordinator' })
    const agentText = await message($, 'x1', '<message>agent hello</message>')
    const agentGroup = await group($, 'grouped-x2', ['toolu_a1'])
    // The main conversation's next step: a row kept between its steps judges them.
    const second = await group($, 'grouped-b2', ['toolu_b2'])
    await kept($, 'a2', [bashUse('toolu_b2')])
    await result($, 'u2', 'toolu_b2')
    await delivered($, 'h1', 'delivery', 'peer')
    const handBack = await prompt($, 'h1', 'done', peer.origin, { from: peer.from })

    // Its own instructions, from whoever dispatched it, still read in its transcript.
    expect(await agentPrompt.find({ type: 'Text', text: 'Write the document.' })).toBeDefined()
    expect(await agentPrompt.find({ type: 'Button' })).toBeUndefined()
    expect(await agentText.find({ type: 'Text', text: '<message>agent hello</message>' })).toBeDefined()
    expect(await agentGroup.find({ type: 'Text', text: 'ToolGroup' })).toBeDefined()
    expect((await first.find({ type: 'Button' }))?.text).toBe('› Bash')
    expect(await second.find({ type: 'Button' })).toBeUndefined()
    expect(await handBack.find({ type: 'Button' })).toBeUndefined()
  })

  test("every call of an older agent's group the engine expands draws as the engine does once the group is judged", async ($, on) => {
    live(on)
    await turnStart($)
    // Its transcript opened in the ctrl+o form: the group expanded, each call a row of its own.
    const calls = (ids: string[]) => ids.map((id) => ({ tool_use_id: id, tool: 'Bash', input: {} }))
    await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'grouped-x1',
      props: { calls: calls(['toolu_a1', 'toolu_a2']), isExpanded: true, isActive: false, isCallsOnly: true },
    } as never)
    const rows = [await call($, 'toolu_a1', 'Bash', {}, 'ok'), await call($, 'toolu_a2', 'Bash', {}, 'ok')]
    // The main conversation's next step's end judges the group.
    await kept($, 'a2', [bashUse('toolu_b2')])
    await result($, 'u2', 'toolu_b2')

    for (const row of rows) {
      expect(await row.find({ type: 'Text', text: 'ToolUse' })).toBeDefined()
    }
  })

  test("a response's blocks streaming across another's row are not judged away; its step's end keeps them", async ($, on) => {
    live(on)
    await delivered($, 'p0', 'prompt', 'composer')
    await prompt($, 'p0', 'Run the steps.', { kind: 'composer' })
    await kept($, 'a0', [{ type: 'tool_use', id: 'toolu_m1', name: MESSAGE_TOOL, input: { text: 'waiting' } }])
    await call($, 'toolu_m1', MESSAGE_TOOL, { text: 'waiting' }, 'sent')
    await result($, 'u0', 'toolu_m1')
    // A response's blocks, each kept as it ends: its thinking, then a call that streamed meanwhile.
    const streaming = await call($, 'toolu_s1', 'SendMessage', { to: 'agent', message: 'hello' })
    await kept($, 'a1', [{ type: 'thinking', thinking: '…' }])
    expect(await streaming.find({ type: 'Button', text: 'working record' })).toBeDefined()
    await kept($, 'a2', [{ type: 'tool_use', id: 'toolu_s1', name: 'SendMessage', input: {} }])
    await result($, 'u1', 'toolu_s1')

    expect((await streaming.find({ type: 'Button' }))?.text).toBe('› SendMessage')
    expect(await streaming.find({ type: 'Text', text: 'ToolUse' })).toBeUndefined()
  })

  test("the person's prompt drawn before its row is kept is theirs once it is, and cuts the run after it", async ($, on) => {
    live(on)
    const first = await turnStart($)
    // The next prompt draws as it is submitted, then its row is kept.
    const next = await prompt($, 'p1', 'And now this.', { kind: 'composer' })
    await delivered($, 'p1', 'prompt', 'composer')
    const second = await group($, 'grouped-b2', ['toolu_b2'])
    await kept($, 'a2', [bashUse('toolu_b2')])

    expect(await next.find({ type: 'Text', text: 'And now this.' })).toBeDefined()
    expect(await first.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect((await second.find({ type: 'Button' }))?.text).toBe('› Bash')
  })

  test("a transcript's list past one run's output is read whole: its last rows fold in its order", async ($, on) => {
    // About 5 MB of rows before the ones drawn, past the 4 MiB one run returns.
    const older = Array.from({ length: 200_000 }, (_, i) => `"uuid":"older-${String(i).padStart(7, '0')}"`)
    live(on, [...older, '"uuid":"m1"', '"uuid":"r1"', '"uuid":"r2"'].join('\n'))
    on('session.messages', () => ({ value: [{ role: 'assistant', text: '<message>Earlier.</message>', toolUses: [] }] }))
    // A module that starts over is asked about its rows newest first.
    const r2 = await message($, 'r2', 'Testing.')
    const r1 = await message($, 'r1', 'Reading.')
    await message($, 'm1', '<message>Starting.</message>')

    expect(await r1.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await r2.find({ type: 'Button' })).toBeUndefined()
  })

  // Once one message in the engine's list holds more than one block (a
  // prompt with an image, a response that arrived whole), the engine draws
  // every later text and prompt row under its row's id with the last twelve
  // characters replaced by the block's index, while the row's append names it
  // by its own id. The events are those a probe recorded live on 2.1.323
  // after a prompt with a pasted image (`probe-runs.py --scenario image`,
  // `~/.local/share/fold-runs/`).
  const rowId = (n: number) => `${String(n).padStart(8, '0')}-3136-4b66-9326-2f14b701b37b`
  const drawnId = (n: number, block = 0) => `${rowId(n).slice(0, 24)}${block.toString(16).padStart(12, '0')}`
  const text = (value: string) => ({ type: 'text', text: value })
  const apiError = ($: Engine, uuid: string, value: string) =>
    $.session.append({ door: 'response', uuid, origin: { kind: 'model', model: '<synthetic>' }, message: { type: 'assistant', role: 'assistant', content: [text(value)] } } as never)

  /** A turn after the image's prompt: a message sent, a call, a note, a call, and a last text that sends nothing. */
  const derivedTurn = async ($: Engine, on: On) => {
    on('turn.complete', () => ({ text: '' }))
    await delivered($, rowId(1), 'prompt', 'composer')
    const asked = await prompt($, drawnId(1), 'Run the steps.', { kind: 'composer' })
    await kept($, rowId(2), [{ type: 'tool_use', id: 'toolu_m1', name: MESSAGE_TOOL, input: { text: 'starting image' } }])
    await call($, 'toolu_m1', MESSAGE_TOOL, { text: 'starting image' }, 'sent')
    await result($, rowId(3), 'toolu_m1')
    const first = await group($, 'grouped-b1', ['toolu_b1'])
    await kept($, rowId(4), [bashUse('toolu_b1')])
    await result($, rowId(5), 'toolu_b1')
    await kept($, rowId(6), [text('note alpha')])
    const note = await message($, drawnId(6), 'note alpha')
    await group($, 'grouped-b2', ['toolu_b2'])
    await kept($, rowId(7), [bashUse('toolu_b2')])
    await result($, rowId(8), 'toolu_b2')
    await kept($, rowId(9), [text('turn note one')])
    const last = await message($, drawnId(9), 'turn note one')
    await $.turn.complete({ turnId: 't1', answer: '', durationMs: 1, isAborted: false, reason: 'answer' })
    return { asked, first, note, last }
  }

  test('a note and a turn\'s last text drawn under a derived id fold into their run', async ($, on) => {
    live(on)
    const { asked, first, note, last } = await derivedTurn($, on)

    expect(await asked.find({ type: 'Text', text: 'Run the steps.' })).toBeDefined()
    expect(await first.find({ type: 'Button' })).toBeDefined()
    expect(await note.find({ type: 'Text', text: 'note alpha' })).toBeUndefined()
    expect(await note.find({ type: 'Button' })).toBeUndefined()
    expect(await last.find({ type: 'Text', text: 'turn note one' })).toBeUndefined()
    expect(await last.find({ type: 'Button' })).toBeUndefined()
  })

  test('a prompt and a delivery drawn under a derived id are the person\'s and the run\'s', async ($, on) => {
    live(on)
    const { first } = await derivedTurn($, on)
    // A hand-back opens the next turn: working record, in the run the turn's last text is in.
    await delivered($, rowId(10), 'delivery', 'peer')
    const handBack = await prompt($, drawnId(10), 'done', peer.origin, { from: peer.from })
    const third = await group($, 'grouped-b3', ['toolu_b3'])
    await kept($, rowId(11), [bashUse('toolu_b3')])
    await result($, rowId(12), 'toolu_b3')
    // The person's next prompt cuts the run, and the run after it has a button of its own.
    await delivered($, rowId(13), 'prompt', 'composer')
    const again = await prompt($, drawnId(13), 'And now this.', { kind: 'composer' })
    const fourth = await group($, 'grouped-b4', ['toolu_b4'])
    await kept($, rowId(14), [bashUse('toolu_b4')])
    await result($, rowId(15), 'toolu_b4')

    expect(await first.find({ type: 'Button' })).toBeDefined()
    expect(await handBack.find({ type: 'Text', text: 'done' })).toBeUndefined()
    expect(await handBack.find({ type: 'Button' })).toBeUndefined()
    expect(await third.find({ type: 'Button' })).toBeUndefined()
    expect(await again.find({ type: 'Text', text: 'And now this.' })).toBeDefined()
    expect(await fourth.find({ type: 'Button' })).toBeDefined()
  })

  test('an API error drawn under a derived id stays in the report, kept before it drew or after', async ($, on) => {
    live(on)
    const { first } = await derivedTurn($, on)
    const error = 'API Error: Connection refused'
    await apiError($, rowId(20), error)
    const late = await message($, drawnId(20), error)
    const early = await message($, drawnId(21), error)
    expect(await early.find({ type: 'Text', text: error })).toBeUndefined()
    await apiError($, rowId(21), error)

    expect(await late.find({ type: 'Text', text: error })).toBeDefined()
    expect(await early.find({ type: 'Text', text: error })).toBeDefined()
    expect(await first.find({ type: 'Button' })).toBeDefined()
  })

  test("a subagent's row drawn under a derived id draws as the engine does and stands in no run", async ($, on) => {
    live(on)
    const first = await turnStart($)
    await kept($, rowId(30), [text('agent note')], 'agent-1')
    const agentNote = await message($, drawnId(30), 'agent note')
    const early = await message($, drawnId(31), 'agent note two')
    await kept($, rowId(31), [text('agent note two')], 'agent-1')

    expect(await agentNote.find({ type: 'Text', text: 'agent note' })).toBeDefined()
    expect(await early.find({ type: 'Text', text: 'agent note two' })).toBeDefined()
    expect(await first.find({ type: 'Button' })).toBeDefined()
  })

  test('a resumed transcript\'s rows drawn under derived ids take the places its list gives them', async ($, on) => {
    const list = [1, 2, 3, 4, 5, 6].map((n) => `"uuid":"${rowId(n)}"`)
    // Row 2 sent a message; row 4 is an API error; row 6 a response a hook answered without a request.
    list.splice(2, 0, '"type":"tool_use","id":"toolu_m1"')
    list.splice(5, 0, '"isApiErrorMessage":true')
    list.push('"answeredWithoutRequest":true')
    live(on, list.join('\n'))
    on('classic.SessionStart', () => ({}))
    on('turn.complete', () => ({ text: '' }))
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })
    await call($, 'toolu_m1', MESSAGE_TOOL, { text: 'starting' }, 'sent')
    // Drawn out of order, as a fullscreen window draws what scrolls into it.
    const made = await message($, drawnId(6), FINAL_ANSWER)
    const later = await message($, drawnId(5), 'Later note.')
    const error = await message($, drawnId(4), 'API Error: Connection refused')
    const note = await message($, drawnId(3), 'Working.')
    await $.turn.complete({ turnId: 't1', answer: '', durationMs: 1, isAborted: false, reason: 'answer' })

    expect(await note.find({ type: 'Button' })).toBeDefined()
    expect(await note.find({ type: 'Text', text: 'Working.' })).toBeUndefined()
    expect(await error.find({ type: 'Text', text: 'API Error: Connection refused' })).toBeDefined()
    expect(await later.find({ type: 'Button' })).toBeDefined()
    expect(await later.find({ type: 'Text', text: 'Later note.' })).toBeUndefined()
    expect(await made.find({ type: 'Text' })).toBeUndefined()
    expect(await made.find({ type: 'Button' })).toBeUndefined()
  })

  /** The person's next prompt after `derivedTurn`, where a run of its own starts after it. */
  const askAgain = async ($: Engine) => {
    await delivered($, rowId(30), 'prompt', 'composer')
    await prompt($, drawnId(30), 'Report back.', { kind: 'composer' })
  }

  test("a response's blocks drawn newest first stand in its order: the record after its message has a button of its own", async ($, on) => {
    live(on)
    await derivedTurn($, on)
    await askAgain($)
    // A response that arrived whole, its note then its message, and the record after it.
    await kept($, rowId(31), [text('Before report.'), text('<message>Report.</message>')])
    await kept($, rowId(32), [text('After report.')])
    // Drawn newest first, as a fullscreen window draws what scrolls into it from above.
    const after = await message($, drawnId(32), 'After report.')
    const report = await message($, drawnId(31, 1), '<message>Report.</message>')
    const before = await message($, drawnId(31, 0), 'Before report.')

    expect(await before.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await report.find({ type: 'Markdown', text: 'Report.' })).toBeDefined()
    expect(await after.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await after.find({ type: 'Text', text: 'After report.' })).toBeUndefined()
  })

  test('a row that draws under its own id, then under its derived one, keeps its run\'s button', async ($, on) => {
    live(on)
    await derivedTurn($, on)
    await askAgain($)
    await kept($, rowId(31), [text('Working.')])
    await message($, rowId(31), 'Working.')
    // Another view draws the same row under the other form of its id.
    const derived = await message($, drawnId(31), 'Working.')

    expect(await derived.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await derived.find({ type: 'Text', text: 'Working.' })).toBeUndefined()
  })

  test('an unfolded run whose first row changes the form of its id stays unfolded, and folds from it', async ($, on) => {
    live(on)
    await derivedTurn($, on)
    await askAgain($)
    await kept($, rowId(31), [text('Working.')])
    const own = await message($, rowId(31), 'Working.')
    await own.press({ key: 'to-human-toggle' })
    const derived = await message($, drawnId(31), 'Working.')

    expect(await derived.find({ type: 'Text', text: 'Working.' })).toBeDefined()
    await derived.press({ key: 'to-human-toggle' })
    expect(await derived.find({ type: 'Text', text: 'Working.' })).toBeUndefined()
    expect(await derived.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test("rows of other kept rows at one guessed place stand as they drew, whatever their blocks", async ($, on) => {
    // No list of the transcript: every row drawn before an append is guessed at one place.
    live(on)
    on('session.messages', () => ({ value: [{ role: 'assistant', text: '<message>Earlier.</message>', toolUses: [] }] }))
    // A whole response's second block, then another response's message, then a third's note.
    const before = await message($, drawnId(1, 1), 'Before report.')
    const report = await message($, drawnId(2), '<message>Report.</message>')
    const after = await message($, drawnId(3), 'After report.')

    expect(await before.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await report.find({ type: 'Markdown', text: 'Report.' })).toBeDefined()
    expect(await after.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test("a run's fold drawn before its first row changed the form of its id folds the run", async ($, on) => {
    live(on)
    await derivedTurn($, on)
    await askAgain($)
    await kept($, rowId(31), [text('Working.')])
    const own = await message($, rowId(31), 'Working.')
    const end = await group($, 'grouped-b9', ['toolu_b9'])
    await kept($, rowId(32), [bashUse('toolu_b9')])
    await own.press({ key: 'to-human-toggle' })
    expect(await end.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    // The window draws the run's end first, then its first row under the other form of its id.
    const derived = await message($, drawnId(31), 'Working.')
    expect(await derived.find({ type: 'Text', text: 'Working.' })).toBeDefined()
    await end.press({ key: 'to-human-toggle' })

    // Folded, the run's button reads its live call's line.
    expect(await derived.find({ type: 'Text', text: 'Working.' })).toBeUndefined()
    expect(await derived.find({ type: 'Button', text: '› Bash' })).toBeDefined()
    expect(await end.find({ type: 'Button' })).toBeUndefined()
  })

  test("/to-human-dump writes the view's order with each row's kind and place", async ($, on) => {
    live(on)
    const writes: { path: string; text: string }[] = []
    on('fs.write', (_, e) => (writes.push(e as { path: string; text: string }), { value: undefined }))
    on('fs.read', () => ({ value: '{"version":"9.9.9"}' }))
    on('session.version', () => ({ value: { version: '2.1.322' } }))
    await turnStart($)
    await prompt($, 'q1', QUEUED, { kind: 'composer' })
    await $.command.run({ command: 'to-human-dump', args: '' } as never)

    expect(writes).toHaveLength(1)
    expect(writes[0]!.path).toMatch(/\/to-human\/dumps\/.+-s1\.json$/)
    const dump = JSON.parse(writes[0]!.text) as { engine: string; plugin: string; order: { id: string; kind: string; place: string }[]; apart: { id: string; isUnkept: boolean }[] }
    expect(dump.engine).toBe('2.1.322')
    expect(dump.plugin).toBe('9.9.9')
    expect(dump.order).toContainEqual({ id: 'group:toolu_b1', kind: 'record', place: 'placed' })
    expect(dump.apart).toContainEqual({ id: 'q1', hasDrawn: true, isUnkept: true, drewAs: `UserMessage: ${QUEUED.slice(0, 60)}` })
  })

  test('/to-human-dump says what each row set apart drew as, and nothing for one that never drew', async ($, on) => {
    live(on)
    const writes: { path: string; text: string }[] = []
    on('fs.write', (_, e) => (writes.push(e as { path: string; text: string }), { value: undefined }))
    await turnStart($)
    const long = 'An agent note long enough that the dump keeps only its first sixty characters of it.'
    await kept($, 'g1', [text(long)], 'agent-1')
    await message($, 'g1', long)
    await kept($, 'g2', [bashUse('toolu_g2')], 'agent-1')
    await call($, 'toolu_g2', 'Bash', {})
    await kept($, 'g3', [text('never drawn')], 'agent-1')
    await $.command.run({ command: 'to-human-dump', args: '' } as never)

    const dump = JSON.parse(writes[0]!.text) as { apart: { id: string; hasDrawn: boolean; drewAs?: string }[] }
    expect(dump.apart).toContainEqual({ id: 'g1', hasDrawn: true, isUnkept: false, drewAs: `AssistantMessage: ${long.slice(0, 60)}` })
    expect(dump.apart).toContainEqual({ id: 'toolu_g2', hasDrawn: true, isUnkept: false, drewAs: 'ToolUse: Bash' })
    expect(dump.apart).toContainEqual({ id: 'g3', hasDrawn: false, isUnkept: false })
  })
})

describe('failures', () => {
  const PLUGIN = 'to-human'
  const engineDrawing = (on: On) =>
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))

  const response = (uuid: string, text: string, model = '<synthetic>', agentId?: string) => ({
    message: { type: 'assistant' as const, role: 'assistant' as const, content: [{ type: 'text' as const, text }] },
    door: 'response' as const,
    origin: { kind: 'model' as const, model },
    uuid,
    ...(agentId !== undefined && { agentId }),
  })
  const message = ($: Engine, requestId: string, text: string) =>
    $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
  const bash = ($: Engine, id: string) =>
    $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: id,
      props: { tool_use_id: id, tool: 'Bash', input: { command: 'ls' }, isRunning: false, isErrored: false, isInterrupted: false, output: 'ok' },
    } as never)

  test('an API error stays in the report, whether it drew before its row was kept or after', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const error = 'API Error: Connection refused'
    await message($, 'm1', '<message>Starting.</message>')
    const record = await message($, 'r1', 'Working.')
    const early = await message($, 'e1', error)
    // Drawn before it is kept, it is one more unmarked row of the run.
    expect(await early.find({ type: 'Text', text: error })).toBeUndefined()

    await $.session.append(response('e1', error))
    await $.session.append(response('e2', 'API Error: 400 bad request'))
    const late = await message($, 'e2', 'API Error: 400 bad request')

    expect(await early.find({ type: 'Text', text: error })).toBeDefined()
    expect(await late.find({ type: 'Text', text: 'API Error: 400 bad request' })).toBeDefined()
    expect(await record.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await record.find({ type: 'Text', text: 'Working.' })).toBeUndefined()
  })

  test('the turn going on after an API error opens a run of its own', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const error = 'API Error: Connection lost mid-response. The response above may be incomplete.'
    await message($, 'm1', '<message>Starting.</message>')
    await $.session.append(response('e1', error))
    const row = await message($, 'e1', error)
    const after = await bash($, 'toolu_b1')

    expect(await row.find({ type: 'Text', text: error })).toBeDefined()
    expect(await row.find({ type: 'Button' })).toBeUndefined()
    expect(await after.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test("the model's text and the stand-in for no response are working record; a subagent's error is its own transcript's", async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm1', '<message>Starting.</message>')
    await $.session.append(response('r1', 'API Error: quoted by the model', 'claude-opus-5-5'))
    await $.session.append(response('r2', 'API Error: terminated', '<synthetic>', 'a1'))
    await $.session.append(response('r3', 'No response requested.'))
    const rows = [
      await message($, 'r1', 'API Error: quoted by the model'),
      await message($, 'r3', 'No response requested.'),
    ]
    // Drawn only where the subagent's transcript is open, as the engine draws it.
    const subagent = await message($, 'r2', 'API Error: terminated')

    // One run, folded behind the first row's button.
    expect(await rows[0]!.find({ type: 'Button', text: 'working record' })).toBeDefined()
    for (const row of rows) {
      expect((await row.findAll({ type: 'Text' })).some((text) => text.text.startsWith('API Error') || text.text.startsWith('No response'))).toBe(false)
    }
    expect(await subagent.find({ type: 'Text', text: 'API Error: terminated' })).toBeDefined()
    expect(await subagent.find({ type: 'Button' })).toBeUndefined()
  })

  test('an API error a resumed transcript holds stays in the report', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const transcript = ['"uuid":"m1"', '"uuid":"r1"', '"uuid":"e1"', '"isApiErrorMessage":true', '"uuid":"p2"'].join('\n')
    on('process.run', listing(transcript))
    on('classic.SessionStart', () => ({}))
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })
    await message($, 'm1', '<message>Starting.</message>')
    const record = await message($, 'r1', 'Working.')
    const row = await message($, 'e1', 'API Error: Connection refused')

    expect(await row.find({ type: 'Text', text: 'API Error: Connection refused' })).toBeDefined()
    expect(await record.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('a fork keeps an agent failure in the report when its spawn is offscreen', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    on('process.run', listing(['"uuid":"m1"', '"uuid":"m2"', '"type":"tool_use","id":"toolu_agent"', '"uuid":"n1"'].join('\n')))
    on('classic.SessionStart', () => ({}))
    await message($, 'm1', '<message>Dispatching.</message>')
    const spawn = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: 'toolu_agent',
      props: { tool_use_id: 'toolu_agent', tool: 'Agent', input: {}, isInterrupted: false },
    } as never)
    await spawn.unmount()
    await $.classic.SessionStart({ source: 'fork', transcript_path: '/t.jsonl' })

    const text = 'Agent "Review" failed: Agent terminated early due to an API error: terminated'
    const failure = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'UserMessage', requestId: 'n1',
      props: { text, origin: { kind: 'task-notification' }, isExpanded: false, task: { id: 'a1', toolUseId: 'toolu_agent', status: 'failed' } },
    })

    // The report's own row: what failed, and beneath it why.
    expect(await failure.find({ type: 'Text', text: 'Agent "Review" failed' })).toBeDefined()
    expect(await failure.find({ type: 'Text', text: 'Agent terminated early due to an API error: terminated' })).toBeDefined()
  })

  test('a spawned agent\'s failure notification stays in the report, a failed command\'s does not', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'm1', props: { text: '<message>Dispatching.</message>', isFirstOfReply: true } })
    await $.ui.mount({
      plugin: PLUGIN,
      surface: 'terminal',
      component: 'ToolUse',
      requestId: 'toolu_agent',
      props: { tool_use_id: 'toolu_agent', tool: 'Agent', input: {}, isInterrupted: false },
    } as never)
    const notification = (requestId: string, text: string, toolUseId: string) =>
      $.ui.mount({
        plugin: PLUGIN,
        surface: 'terminal',
        component: 'UserMessage',
        requestId,
        props: { text, origin: { kind: 'task-notification' }, isExpanded: false, task: { id: requestId, toolUseId, status: 'failed' } },
      })
    const agent = await notification('n1', 'Agent "Review" failed: Agent terminated early due to an API error: terminated', 'toolu_agent')
    const shell = await notification('n2', 'Background command "npm test" failed with exit code 1', 'toolu_bash')

    expect(await agent.find({ type: 'Text', text: 'Agent "Review" failed' })).toBeDefined()
    expect(await agent.find({ type: 'Text', text: 'Agent terminated early due to an API error: terminated' })).toBeDefined()
    expect(await shell.find({ type: 'Text', text: 'Background command "npm test" failed with exit code 1' })).toBeUndefined()
  })
})

describe('mixed', () => {
  const PLUGIN = 'to-human'

  test('a marked message with record beside it draws the one button for itself and the run after it', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
    const mixed = await message('m1', 'Looking first.\n<message>One.</message>')
    const record = await message('u1', 'Working.')
    const after = await message('m2', '<message>Two.</message>')

    // One button, the mixed message's; the record row after it draws nothing.
    expect(await mixed.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await record.find({ type: 'Button' })).toBeUndefined()
    expect(await after.find({ type: 'Button' })).toBeUndefined()

    // Unfolded from the mixed message, the run ends at the record row, which
    // draws the fold; the mixed message does not.
    await mixed.press({ key: 'to-human-toggle' })
    expect(await record.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    expect(await mixed.find({ type: 'Button', text: 'fold to report' })).toBeUndefined()
  })

  test("the sheet's answer at an idle prompt shows the person's picks and note; its envelope opens the run after it", async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
    const prompt = (requestId: string, text: string, origin: Record<string, unknown>) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'UserMessage', requestId, props: { text, origin, isExpanded: false } as never })
    await message('m1', '<message>Two questions are on the sheet.</message>')
    const answer = await prompt('p1', SHEET_IDLE, { kind: 'plugin', name: 'sminos' })
    const record = await message('r1', 'Reading the answers.')
    const after = await message('m2', '<message>Going with OAuth.</message>')

    // Folded: the person's words, and the one button of the envelope and the record after it.
    expect(await answer.find({ type: 'Text', text: SHEET_LINE })).toBeDefined()
    expect(await answer.find({ type: 'Text', text: SHEET_IDLE })).toBeUndefined()
    expect(await answer.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await record.find({ type: 'Button' })).toBeUndefined()
    expect(await record.find({ type: 'Text', text: 'Reading the answers.' })).toBeUndefined()
    expect(await after.find({ type: 'Button' })).toBeUndefined()

    // Unfolded: the envelope whole, as the engine draws it, and the run's end under its last row.
    await answer.press({ key: 'to-human-toggle' })
    expect(await answer.find({ type: 'Text', text: SHEET_IDLE })).toBeDefined()
    expect(await answer.find({ type: 'Button', text: 'fold to report' })).toBeUndefined()
    expect(await record.find({ type: 'Text', text: 'Reading the answers.' })).toBeDefined()
    expect(await record.find({ type: 'Button', text: 'fold to report' })).toBeDefined()

    // The ask's async answer still draws whole as the person's; another plugin prompt still folds.
    const ask = 'The human responded to your async AskUserQuestion (call toolu_01): User has answered your questions: "Which?"="A". Notes: prefer B'
    const asked = await prompt('p2', ask, { kind: 'plugin', name: 'sminos' })
    const other = await prompt('p3', 'Continue from the summary.', { kind: 'plugin', name: 'doperpowers' })
    expect(await asked.find({ type: 'Text', text: ask })).toBeDefined()
    expect(await asked.find({ type: 'Button' })).toBeUndefined()
    expect(await other.find({ type: 'Text', text: 'Continue from the summary.' })).toBeUndefined()
    expect(await other.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('a sheet answer whose run is its envelope alone folds to report under itself', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
    await message('m1', '<message>Asked.</message>')
    const answer = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'UserMessage', requestId: 'p1', props: { text: SHEET_ENVELOPE, origin: { kind: 'plugin', name: 'sminos' }, isExpanded: false } as never })
    await message('m2', '<message>Noted.</message>')

    await answer.press({ key: 'to-human-toggle' })
    expect(await answer.find({ type: 'Text', text: SHEET_ENVELOPE })).toBeDefined()
    expect(await answer.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    await answer.press({ key: 'to-human-toggle' })
    expect(await answer.find({ type: 'Text', text: SHEET_LINE })).toBeDefined()
  })
})

describe('surfaces', () => {
  const PLUGIN = 'to-human'
  // An old transcript's question: its mark reads as a message, its choice lines as text.
  const QUESTION = 'Which branch?\n<choice recommended>main</choice>\n<choice>dev</choice>'
  const TEXT = `<message>One.</message>\n<need-input>${QUESTION}\n</need-input>`

  test('a remote surface draws every span body as its own Markdown, an old question included', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    // The engine's own drawing beneath the mod, as the terminal case reads it.
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const ui = await $.ui.mount({
      plugin: PLUGIN,
      surface: 'desktop',
      component: 'AssistantMessage',
      requestId: 'm1',
      props: { text: TEXT, isFirstOfReply: true },
    })

    expect(await ui.find({ type: 'Markdown', text: 'One.' })).toBeDefined()
    expect(await ui.find({ type: 'Markdown', text: QUESTION })).toBeDefined()
    expect(await ui.find({ type: 'Button' })).toBeUndefined()
    // Nothing is handed back beneath the hook: a second block would not draw.
    expect(await ui.find({ type: 'Text', text: 'One.' })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: QUESTION })).toBeUndefined()
  })

  test('MessageDisplay fenced record folds without losing the report or inventing a reply button', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    const ui = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'fenced-record',
      props: { text: renderedFenceRecord('~~~', true), isFirstOfReply: true },
    })
    expect(await ui.find({ type: 'Markdown', text: 'Report.' })).toBeDefined()
    expect(await ui.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await ui.find({ type: 'Button', text: 'reply…' })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: '● need input' })).toBeUndefined()
  })

  test('the terminal draws each span body as its own Markdown, directly under its label', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const ui = await $.ui.mount({
      plugin: PLUGIN,
      surface: 'terminal',
      component: 'AssistantMessage',
      requestId: 'm1',
      props: { text: TEXT, isFirstOfReply: true },
    })

    expect(await ui.find({ type: 'Text', text: '● message' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: '  message' })).toBeDefined()
    expect(await ui.find({ type: 'Markdown', text: 'One.' })).toBeDefined()
    expect(await ui.find({ type: 'Markdown', text: QUESTION })).toBeDefined()
    // The engine's block is not handed back: it would carry its row margin,
    // a blank line between the label and the body.
    expect(await ui.find({ type: 'Text', text: 'One.' })).toBeUndefined()
    expect(await ui.find({ type: 'Button' })).toBeUndefined()
  })

  test('on the terminal a plain click on a span\'s file link opens VS Code at its line', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }))
    const runs: string[][] = []
    on('process.run', async (_, e) => {
      runs.push([...e.argv])
      return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    })
    const text = '<message>Read [the plan](/repo/plan.md#L12).</message>'
    const terminal = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId: 'm1', props: { text, isFirstOfReply: true } })

    expect(await terminal.find({ type: 'Markdown', text: 'Read [\uea7b the plan](file:///repo/plan.md#L12).' })).toBeDefined()
    await terminal.press({ key: 'to-human-links:0:0', link: { href: 'file:///repo/plan.md#L12' } })
    expect(runs).toContainEqual(['open', 'vscode://file/repo/plan.md:12'])

    // A remote surface opens nothing on this machine: the link stays as written.
    const desktop = await $.ui.mount({ plugin: PLUGIN, surface: 'desktop', component: 'AssistantMessage', requestId: 'm2', props: { text, isFirstOfReply: true } })
    expect(await desktop.find({ type: 'Markdown', text: 'Read [the plan](/repo/plan.md#L12).' })).toBeDefined()
  })

  test('the report\'s rows stand a line apart, as the engine\'s rows do', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const message = (requestId: string, text: string) =>
      $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
    const marked = await message('m1', '<message>One.</message>')
    const record = await message('r1', 'Working.')
    const mixed = await message('m2', '<message>Two.</message>\nNotes.')
    const band = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'AbovePrompt',
      props: { hasSurvey: false, isWorking: false, isCollapsed: false, maxRows: 5, bodyColumns: 80, scroll: { offset: 0, bodyRows: 5 }, view: {} },
    })
    const marginTop = async (ui: { drawn: () => Promise<unknown> }) => ((await ui.drawn()) as { props?: { marginTop?: number } }).props?.marginTop
    expect(await marginTop(marked)).toBe(1)
    expect(await marginTop(record)).toBe(1)
    expect((await band.findAll({ type: 'Box' })).some((box) => box.props.marginTop === 1 && box.text.includes('full transcript'))).toBe(true)
    // A mixed message's button stands a line below its body.
    expect((await mixed.findAll({ type: 'Box' })).some((box) => box.props.marginTop === 1 && box.text === '› working record')).toBe(true)
  })

  test('without MAWS, the report band and its press still switch the desktop transcript', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? e.component)],
    }))
    const message = await $.ui.mount({
      plugin: PLUGIN, surface: 'desktop', component: 'AssistantMessage',
      requestId: 'm1', props: { text: TEXT, isFirstOfReply: true },
    })
    const band = await $.ui.mount({
      plugin: PLUGIN, surface: 'desktop', component: 'AbovePrompt',
      props: {
        hasSurvey: false, isWorking: false, isCollapsed: false, maxRows: 5, bodyColumns: 80,
        scroll: { offset: 0, bodyRows: 5 }, view: {},
      },
    })
    expect(await message.find({ type: 'Markdown', text: QUESTION })).toBeDefined()
    expect(await band.find({ type: 'Button', text: 'full transcript' })).toBeDefined()
    await band.press({ key: 'to-human-mode' })
    expect(await band.find({ type: 'Button', text: 'report only' })).toBeDefined()
    expect(await message.find({ type: 'Text', text: TEXT })).toBeDefined()
    expect(await message.find({ type: 'Markdown' })).toBeUndefined()
  })

  test('markdownBlocks strips control characters and cuts under the cap at paragraph breaks', async () => {
    expect(markdownBlocks('a\u001b[2mb\u001b[0m\r\nc\td')).toEqual(['ab\nc\td'])

    const paragraph = 'x'.repeat(6000)
    const blocks = markdownBlocks(`${paragraph}\n\n${paragraph}\n\nend`)
    expect(blocks).toEqual([paragraph, `${paragraph}\n\nend`])
    expect(blocks.every((block) => block.length <= 10000)).toBe(true)

    const long = markdownBlocks('y'.repeat(25000))
    expect(long.map((block) => block.length)).toEqual([10000, 10000, 5000])
  })
})

describe('file links', () => {
  test('fileLinks draws local file links as file URLs behind an icon, and leaves web links and code alone', async () => {
    const { text, targets } = fileLinks('See [plan](/repo/plan.md#L12), [노트](/repo/노트.md), [site](https://x.dev), `[raw](/repo/a.md)`.')

    expect(targets).toEqual(['file:///repo/plan.md#L12', 'file:///repo/%EB%85%B8%ED%8A%B8.md'])
    expect(text).toBe('See [\uea7b plan](file:///repo/plan.md#L12), [\uea7b 노트](file:///repo/%EB%85%B8%ED%8A%B8.md), [site](https://x.dev), `[raw](/repo/a.md)`.')
    expect(fileLinks('```\n[raw](/repo/a.md)\n```').targets).toEqual([])
  })

  test('fileLinks takes a path with parentheses whole', async () => {
    const { text, targets } = fileLinks('Open [page](/repo/app/(auth)/page.tsx#L42).')

    expect(targets).toEqual(['file:///repo/app/(auth)/page.tsx#L42'])
    expect(text).toBe('Open [\uea7b page](file:///repo/app/(auth)/page.tsx#L42).')
  })

  test('fileLinks leaves a link whose href the engine would refuse as written', async () => {
    const long = `[long](/repo/${'노'.repeat(300)}.md) and [short](/repo/a.md)`
    const { text, targets } = fileLinks(long)

    expect(targets).toEqual(['file:///repo/a.md'])
    expect(text).toBe(`[long](/repo/${'노'.repeat(300)}.md) and [\uea7b short](file:///repo/a.md)`)
  })

  test('fileLinks leaves a link reaching into code, and an escaped opener, as written', async () => {
    const reaching = 'Write [For example, `[raw](/repo/a.md)`] and \\[raw](/repo/b.md), then [real](/repo/c.md).'
    const { text, targets } = fileLinks(reaching)

    expect(targets).toEqual(['file:///repo/c.md'])
    expect(text).toBe('Write [For example, `[raw](/repo/a.md)`] and \\[raw](/repo/b.md), then [\uea7b real](file:///repo/c.md).')
  })

  test('editorUrl opens the file at the line its target names', async () => {
    expect(editorUrl('file:///repo/plan.md#L12')).toBe('vscode://file/repo/plan.md:12')
    expect(editorUrl('file:///repo/plan.md#L3-L9')).toBe('vscode://file/repo/plan.md:3')
    expect(editorUrl('/repo/plan.md')).toBe('vscode://file/repo/plan.md')
    expect(editorUrl('https://x.dev/plan.md')).toBeUndefined()
  })
})

describe('isRead', () => {
  test('questions, agent spawns and the message tool stay visible while other messaging is working record', async () => {
    expect(['AskUserQuestion', 'mcp__doperpowers__AskUserQuestion', 'mcp__sminos__AskUserQuestion', 'Agent', 'Workflow', 'SpawnThread', MESSAGE_TOOL].map(isRead)).toEqual([true, true, true, true, true, true, true])
    expect(['SendMessage', 'Bash', 'Read', 'Monitor', 'TaskOutput'].map(isRead)).toEqual([false, false, false, false, false])
  })
})

describe('the message tool', () => {
  const PLUGIN = 'to-human'
  const engineDrawing = (on: On) =>
    on('ui.render', (_, e) => ({
      type: 'Text',
      children: [String((e.props as { text?: string }).text ?? (e.component === 'ToolResult' ? 'sent' : e.component))],
    }))
  type Call = { input: unknown; isRunning?: boolean; isErrored?: boolean; isInterrupted?: boolean; isExpanded?: boolean; output?: unknown }
  const callRow = ($: Engine, id: string, { input, isRunning = false, isErrored = false, isInterrupted = false, isExpanded, output }: Call) =>
    $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: id,
      props: { tool_use_id: id, tool: MESSAGE_TOOL, input, isRunning, isErrored, isInterrupted, isExpanded, output },
    })
  const resultRow = ($: Engine, id: string, output: unknown, isErrored = false) =>
    $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolResult', requestId: id,
      props: { tool_use_id: id, tool: MESSAGE_TOOL, output, isErrored },
    } as never)
  const message = ($: Engine, requestId: string, text: string) =>
    $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'AssistantMessage', requestId, props: { text, isFirstOfReply: true } })
  const bash = ($: Engine, id: string) =>
    $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: id,
      props: { tool_use_id: id, tool: 'Bash', input: { command: 'ls' }, isRunning: false, isErrored: false, isInterrupted: false, output: 'ok' },
    } as never)

  const groupedMessage = {
    tool_use_id: 'toolu_m1', tool: MESSAGE_TOOL, input: { text: 'Done.' }, output: 'sent',
    isRunning: false, isErrored: false, isInterrupted: false,
  }
  const groupedBash = {
    tool_use_id: 'toolu_b1', tool: 'Bash', input: { command: 'ls' }, output: 'ok',
    isRunning: false, isErrored: false, isInterrupted: false,
  }
  const expandedGroup = ($: Engine, calls: readonly ToolGroupCall[]) =>
    $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'expanded-1',
      props: { calls, isExpanded: true, isActive: false },
    })
  const viewBand = ($: Engine) =>
    $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'AbovePrompt',
      props: { hasSurvey: false, isWorking: false, isCollapsed: false, maxRows: 5, bodyColumns: 80, scroll: { offset: 0, bodyRows: 5 }, view: {} },
    })

  test('its call draws as a message, between runs of working record it breaks, and turns the view on', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const before = await message($, 'r1', 'Reading the logs.')
    // Before any mark the view draws as the engine does.
    expect(await before.find({ type: 'Text', text: 'Reading the logs.' })).toBeDefined()
    const call = await callRow($, 'toolu_m1', { input: { text: 'Approve the **codesign** prompt now.' }, output: 'sent' })
    const after = await bash($, 'toolu_b1')

    expect(await call.find({ type: 'Text', text: '● message' })).toBeDefined()
    expect(await call.find({ type: 'Markdown', text: 'Approve the **codesign** prompt now.' })).toBeDefined()
    expect(await call.find({ type: 'Button' })).toBeUndefined()
    expect(await call.find({ type: 'Text', text: 'ToolUse' })).toBeUndefined()
    // The record before it folds once the view is on, and the call closes its run: the call after opens one of its own.
    expect(await before.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await before.find({ type: 'Text', text: 'Reading the logs.' })).toBeUndefined()
    expect(await after.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('an expanded group holding only a message stays unfolded as its call draws', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const group = await expandedGroup($, [groupedMessage])
    const call = await callRow($, groupedMessage.tool_use_id, groupedMessage)

    expect(await group.find({ type: 'Button', text: 'working record' })).toBeDefined()
    await group.press({ key: 'to-human-toggle' })
    expect(await call.find({ type: 'Text', text: 'ToolUse' })).toBeDefined()
    expect(await group.find({ type: 'Button', text: 'working record' })).toBeUndefined()
    expect(await call.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    await call.press({ key: 'to-human-toggle' })
    expect(await group.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('an expanded group ending in a message keeps its fold under that call across redraws', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const group = await expandedGroup($, [groupedBash, groupedMessage])
    const first = await bash($, 'toolu_b1')
    const last = await callRow($, groupedMessage.tool_use_id, groupedMessage)

    await group.press({ key: 'to-human-toggle' })
    const fold = { type: 'Button', text: 'fold to report' } as const
    expect(await last.find(fold)).toBeDefined()
    await group.redraw()
    await first.redraw()
    await last.redraw()
    expect(await first.find(fold)).toBeUndefined()
    expect(await group.find(fold)).toBeUndefined()
    expect(await last.find(fold)).toBeDefined()
  })

  test('a standalone result releases a message whose expanded group unmounted', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const band = await viewBand($)
    await band.press({ key: 'to-human-mode' })
    const group = await expandedGroup($, [groupedMessage])
    const child = await callRow($, groupedMessage.tool_use_id, groupedMessage)
    await child.unmount()
    await group.unmount()
    const call = await callRow($, groupedMessage.tool_use_id, groupedMessage)
    const after = await message($, 'r1', 'Reading the logs.')

    // ToolUse alone cannot distinguish a group child from a standalone call.
    expect(await call.find({ type: 'Text', text: 'ToolUse' })).toBeDefined()
    await resultRow($, groupedMessage.tool_use_id, groupedMessage.output)
    // The result asks for a redraw even in the full transcript.
    expect(await call.find({ type: 'Text', text: '● message' })).toBeDefined()
    await band.press({ key: 'to-human-mode' })
    expect(await after.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('a standalone message stays visible until its result releases it from an unmounted folded group', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const group = await expandedGroup($, [groupedMessage])
    expect(await group.find({ type: 'Button', text: 'working record' })).toBeDefined()
    await group.unmount()

    // The standalone call draws before its separate result, still carrying isExpanded.
    const call = await callRow($, groupedMessage.tool_use_id, { ...groupedMessage, isExpanded: true })
    expect(await call.find({ type: 'Text', text: 'ToolUse' })).toBeDefined()
    await resultRow($, groupedMessage.tool_use_id, groupedMessage.output)
    expect(await call.find({ type: 'Text', text: '● message' })).toBeDefined()
  })

  test('shrinking an expanded group redraws a message that already drew as a grouped call', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const band = await viewBand($)
    await band.press({ key: 'to-human-mode' })
    const group = await expandedGroup($, [groupedBash, groupedMessage])

    // The standalone call draws before its old group shrinks, so it still looks grouped.
    const call = await callRow($, groupedMessage.tool_use_id, groupedMessage)
    expect(await call.find({ type: 'Text', text: 'ToolUse' })).toBeDefined()
    await group.redraw({ calls: [groupedBash], isExpanded: true, isActive: false })
    await resultRow($, groupedMessage.tool_use_id, groupedMessage.output)

    expect(await call.find({ type: 'Text', text: '● message' })).toBeDefined()
    expect(await call.find({ type: 'Markdown', text: 'Done.' })).toBeDefined()
  })

  test('an errored desktop message and its nested call and result keep their group unfolded', async ($, on) => {
    mock.env(on, { MAWS_NATIVE_TO_HUMAN: '9' })
    mock.store(on)
    on('ui.render', { component: 'ToolResult' }, (_, e) => ({ type: 'Text', children: [String(e.props.output)] }))
    engineDrawing(on)
    await $.ui.mount({
      plugin: PLUGIN, surface: 'desktop', component: 'AssistantMessage', requestId: 'm0',
      props: { text: '<message>Starting.</message>', isFirstOfReply: true },
    })
    const failed = { ...groupedMessage, isErrored: true, output: 'Message was refused.' }
    const group = await $.ui.mount({
      plugin: PLUGIN, surface: 'desktop', component: 'ToolGroup', requestId: 'run-of-one',
      props: { calls: [failed], isExpanded: false, isActive: false },
    })
    await group.press({ key: 'to-human-toggle' })
    const fold = { type: 'Button', text: 'fold to report' } as const
    expect(await group.find(fold)).toBeDefined()
    const child = await $.ui.mount({
      plugin: PLUGIN, surface: 'desktop', component: 'ToolUse', requestId: failed.tool_use_id,
      props: failed,
    })
    expect(await group.find(fold)).toBeDefined()
    expect(await child.find({ type: 'Text', text: 'ToolUse' })).toBeDefined()
    const result = await $.ui.mount({
      plugin: PLUGIN, surface: 'desktop', component: 'ToolResult', requestId: failed.tool_use_id,
      props: { tool_use_id: failed.tool_use_id, tool: MESSAGE_TOOL, output: failed.output, isErrored: true },
    })

    expect(await group.find({ type: 'Text', text: 'ToolGroup' })).toBeDefined()
    expect(await group.find({ type: 'Button', text: 'working record' })).toBeUndefined()
    expect(await result.find({ type: 'Text', text: 'Message was refused.' })).toBeDefined()
  })

  test('a group expanded by a downstream hook stays unfolded with a single fold control', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    on('ui.render', { component: 'ToolGroup' }, (_, e, next) => next({ ...e, props: { ...e.props, isExpanded: true } }))
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const group = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'expanded-downstream',
      props: { calls: [groupedMessage], isExpanded: false, isActive: false },
    })
    await group.press({ key: 'to-human-toggle' })
    // The engine draws the child with the rewritten expansion state, not the group's incoming props.
    const child = await callRow($, groupedMessage.tool_use_id, { ...groupedMessage, isExpanded: true })

    const fold = { type: 'Button', text: 'fold to report' } as const
    expect(await group.findAll(fold)).toHaveLength(1)
    expect(await child.find(fold)).toBeUndefined()
    expect(await child.find({ type: 'Text', text: 'ToolUse' })).toBeDefined()
    expect(await child.find({ type: 'Markdown', text: 'Done.' })).toBeUndefined()
  })

  test('a call a group held and let go of draws as a message', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    // A resume's first frame puts every call in one group, then the group lets the message go.
    const props = (calls: string[]) =>
      ({ calls: calls.map((id) => ({ tool_use_id: id, tool: id.startsWith('b') ? 'Bash' : MESSAGE_TOOL, input: {} })), isExpanded: false, isActive: false }) as never
    const group = await $.ui.mount({ plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'collapsed-1', props: props(['b1', 'toolu_m1']) } as never)
    await group.redraw(props(['b1']))
    const call = await callRow($, 'toolu_m1', { input: { text: 'Done.' }, output: 'sent' })

    expect(await call.find({ type: 'Text', text: '● message' })).toBeDefined()
    expect(await call.find({ type: 'Text', text: 'ToolUse' })).toBeUndefined()
  })

  test('a lone message whose group unmounts without redrawing draws as a message and drops its phantom group', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    // On a resume, a message call alone in its stretch (e.g. right after an Agent spawn)
    // first renders as a collapsed ToolGroup of one, which then unmounts once the MCP tool loads.
    const group = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'collapsed-1',
      props: { calls: [{ tool_use_id: 'toolu_m1', tool: MESSAGE_TOOL, input: {} }], isExpanded: false, isActive: false },
    } as never)
    await group.unmount()
    const call = await callRow($, 'toolu_m1', { input: { text: 'Done.' }, output: 'sent' })
    const after = await message($, 'r1', 'Reading the logs.')

    expect(await call.find({ type: 'Text', text: '● message' })).toBeDefined()
    expect(await call.find({ type: 'Text', text: 'ToolUse' })).toBeUndefined()
    // The phantom group must not linger in order as record and steal the next run's button.
    expect(await after.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('a group led by a message that splits into a message and a new group draws both and drops the old group', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const groupProps = (calls: { id: string; tool: string }[]) =>
      ({ calls: calls.map(({ id, tool }) => ({ tool_use_id: id, tool, input: {} })), isExpanded: false, isActive: false }) as never
    const first = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'collapsed-1',
      props: groupProps([{ id: 'toolu_m1', tool: MESSAGE_TOOL }, { id: 'toolu_b1', tool: 'Bash' }]),
    } as never)
    await first.unmount()
    // The new group mounts under its own first call (toolu_b1) before the message renders.
    const rest = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'collapsed-2',
      props: groupProps([{ id: 'toolu_b1', tool: 'Bash' }]),
    } as never)
    const call = await callRow($, 'toolu_m1', { input: { text: 'Done.' }, output: 'sent' })

    expect(await call.find({ type: 'Text', text: '● message' })).toBeDefined()
    expect(await call.find({ type: 'Text', text: 'ToolUse' })).toBeUndefined()
    expect(await rest.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('an AskUserQuestion whose lone group unmounts breaks the run and drops its phantom group', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const group = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: 'collapsed-1',
      props: { calls: [{ tool_use_id: 'toolu_q1', tool: 'mcp__sminos__AskUserQuestion', input: {} }], isExpanded: false, isActive: false },
    } as never)
    await group.unmount()
    await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolUse', requestId: 'toolu_q1',
      props: { tool_use_id: 'toolu_q1', tool: 'mcp__sminos__AskUserQuestion', input: {}, isRunning: false, isErrored: false, isInterrupted: false },
    } as never)
    const after = await message($, 'r1', 'Reading the logs.')

    expect(await after.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('its result row draws nothing', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await callRow($, 'toolu_m1', { input: { text: 'Done.' }, output: 'sent' })
    const result = await resultRow($, 'toolu_m1', 'sent')

    expect(await result.find({ type: 'Text' })).toBeUndefined()
    expect(await result.find({ type: 'Markdown' })).toBeUndefined()
    expect(await result.find({ type: 'Button' })).toBeUndefined()
  })

  test('a call whose input still streams draws the text so far, never the raw JSON', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const partial = await callRow($, 'toolu_m1', { input: '{"text": "Approve the dialog\\non the', isRunning: true })
    const empty = await callRow($, 'toolu_m2', { input: '{"te', isRunning: true })

    expect(await partial.find({ type: 'Text', text: '● message …' })).toBeDefined()
    expect(await partial.find({ type: 'Markdown', text: 'Approve the dialog\non the' })).toBeDefined()
    const texts = [...(await partial.findAll({ type: 'Text' })), ...(await empty.findAll({ type: 'Text' }))].map((t) => t.text)
    expect(texts.some((text) => text.includes('{'))).toBe(false)
    expect(await empty.find({ type: 'Markdown' })).toBeUndefined()
  })

  test('a refused, errored or interrupted call was not sent: it stays working record, its result too', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    const refused = await callRow($, 'toolu_m1', { input: { text: 'Done.' }, isErrored: true, output: 'message is for the main conversation' })
    const result = await resultRow($, 'toolu_m1', 'message is for the main conversation', true)
    const interrupted = await callRow($, 'toolu_m2', { input: { text: 'Later.' }, isInterrupted: true, output: 'Interrupted' })
    const after = await resultRow($, 'toolu_m2', 'Interrupted')

    expect(await refused.find({ type: 'Markdown' })).toBeUndefined()
    expect(await refused.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await result.find({ type: 'Button' })).toBeUndefined()
    expect(await interrupted.find({ type: 'Markdown' })).toBeUndefined()
    expect(await after.find({ type: 'Markdown' })).toBeUndefined()

    // Unfolded, the run shows the engine's own rows.
    await refused.press({ key: 'to-human-toggle' })
    expect(await refused.find({ type: 'Text', text: 'ToolUse' })).toBeDefined()
    expect(await result.find({ type: 'Text', text: 'sent' })).toBeDefined()
  })

  test('the full transcript draws it as a message too, the rows around it as the engine does', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const call = await callRow($, 'toolu_m1', { input: { text: 'Approve the **codesign** prompt now.' }, output: 'sent' })
    const band = await viewBand($)
    await band.press({ key: 'to-human-mode' })
    expect(await band.find({ type: 'Button', text: 'report only' })).toBeDefined()
    const result = await resultRow($, 'toolu_m1', 'sent')
    const after = await bash($, 'toolu_b1')

    expect(await call.find({ type: 'Text', text: '● message' })).toBeDefined()
    expect(await call.find({ type: 'Markdown', text: 'Approve the **codesign** prompt now.' })).toBeDefined()
    expect(await call.find({ type: 'Text', text: 'ToolUse' })).toBeUndefined()
    expect(await result.find({ type: 'Text' })).toBeUndefined()
    expect(await after.find({ type: 'Text', text: 'ToolUse' })).toBeDefined()
    expect(await after.find({ type: 'Button' })).toBeUndefined()
  })

  test('a module that starts over in a session whose only message went through the tool folds from its first answer', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    let rawAnswers = 0
    on('ui.render', (_, e) => {
      if (e.component !== 'AbovePrompt') rawAnswers += 1
      return { type: 'Text', children: [String((e.props as { text?: string }).text ?? e.component)] }
    })
    on('session.messages', () => ({
      value: [{
        role: 'assistant', text: '',
        toolUses: [{ tool_use_id: 'toolu_m1', tool: MESSAGE_TOOL, input: { text: 'Approve it.' }, result: 'sent', text: 'sent' }],
      }],
    }))
    on('session.id', () => ({ value: 's1' }))
    on('process.run', async () => ({ value: { exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
    const row = await message($, 'r1', 'Reading.')

    expect(rawAnswers).toBe(0)
    expect(await row.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('a refused call in the conversation is no mark', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    on('session.messages', () => ({
      value: [{
        role: 'assistant', text: '',
        toolUses: [{ tool_use_id: 'toolu_m1', tool: MESSAGE_TOOL, input: { text: 'Done.' }, text: 'refused', isError: true }],
      }],
    }))
    on('session.id', () => ({ value: 's1' }))
    on('process.run', async () => ({ value: { exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
    const row = await message($, 'r1', 'Reading.')

    expect(await row.find({ type: 'Text', text: 'Reading.' })).toBeDefined()
  })

  /** The rows a turn keeps up to a final message: its call and its result, then the step after it, which the message mod makes up. */
  const finalTurn = async ($: Engine) => {
    await $.session.append({
      door: 'response', uuid: 'a1', origin: { kind: 'model', model: 'claude-haiku' },
      message: { type: 'assistant', role: 'assistant', content: [{ type: 'tool_use', id: 'toolu_m1', name: MESSAGE_TOOL, input: { text: 'Done.', final: true } }] },
    } as never)
    await $.session.append({
      door: 'tool-result', uuid: 'u1', origin: { kind: 'tool', tool: MESSAGE_TOOL },
      message: { type: 'user', role: 'user', content: [{ type: 'tool_result', tool_use_id: 'toolu_m1', content: 'sent' }] },
    } as never)
    const step = $.turn.step({ turnId: 't1', index: 1, model: 'haiku', messageCount: 3 })
    for (let read = await step.next(); read.done !== true; read = await step.next()) {
      // The made-up response streams; the engine keeps its row after the step.
    }
  }
  const madeUpKept = ($: Engine, uuid: string) =>
    $.session.append({
      door: 'response', uuid, origin: { kind: 'model', model: 'claude-haiku' },
      message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: FINAL_ANSWER }] },
    } as never)
  const isBlank = async (row: Awaited<ReturnType<typeof message>>) =>
    (await row.find({ type: 'Text' })) === undefined && (await row.find({ type: 'Markdown' })) === undefined && (await row.find({ type: 'Button' })) === undefined

  test('the response made up after a final message draws nothing in the report, and the run before the message folds as before', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const before = await message($, 'r1', 'Reading the logs.')
    await finalTurn($)
    await callRow($, 'toolu_m1', { input: { text: 'Done.', final: true }, output: 'sent' })
    await resultRow($, 'toolu_m1', 'sent')
    // Drawn as it streams, before its row is kept, and again once it is.
    const streaming = await message($, 'x1', FINAL_ANSWER)
    expect(await isBlank(streaming)).toBe(true)
    await madeUpKept($, 'x1')
    await streaming.unmount()
    const made = await message($, 'x1', FINAL_ANSWER)
    const next = await bash($, 'toolu_b1')

    expect(await isBlank(made)).toBe(true)
    expect(await before.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await before.find({ type: 'Text', text: 'Reading the logs.' })).toBeUndefined()
    // It stands in no run: the next turn's record opens one of its own, behind its own button.
    expect(await next.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('the made-up response kept under its own id and drawn under a derived one draws nothing', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const before = await message($, 'r1', 'Reading the logs.')
    await finalTurn($)
    await callRow($, 'toolu_m1', { input: { text: 'Done.', final: true }, output: 'sent' })
    await resultRow($, 'toolu_m1', 'sent')
    // The engine draws a later row under its id's first 24 characters and the block's index (`rowKey`).
    await madeUpKept($, '0a4be947-9653-4b24-9b84-4c47aaa6e7a7')
    const made = await message($, '0a4be947-9653-4b24-9b84-000000000000', FINAL_ANSWER)
    const next = await bash($, 'toolu_b1')

    expect(await isBlank(made)).toBe(true)
    expect(await before.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await next.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('in the full transcript the made-up response draws nothing too, as the message\'s result row does', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await finalTurn($)
    await callRow($, 'toolu_m1', { input: { text: 'Done.', final: true }, output: 'sent' })
    await madeUpKept($, 'x1')
    const band = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'AbovePrompt',
      props: { hasSurvey: false, isWorking: false, isCollapsed: false, maxRows: 5, bodyColumns: 80, scroll: { offset: 0, bodyRows: 5 }, view: {} },
    })
    await band.press({ key: 'to-human-mode' })
    expect(await band.find({ type: 'Button', text: 'report only' })).toBeDefined()
    const made = await message($, 'x1', FINAL_ANSWER)
    const record = await message($, 'r2', 'Reading more.')

    expect(await isBlank(made)).toBe(true)
    expect(await record.find({ type: 'Text', text: 'Reading more.' })).toBeDefined()
  })

  test('a model that writes the same sentence is drawn as ever', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    await message($, 'm0', '<message>Starting.</message>')
    await $.session.append({
      door: 'response', uuid: 'w1', origin: { kind: 'model', model: 'claude-haiku' },
      message: { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: FINAL_ANSWER }] },
    } as never)
    const written = await message($, 'w1', FINAL_ANSWER)

    expect(await written.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test("a resumed transcript's made-up response draws nothing, known by the engine's flag and its text", async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    // The made-up row, a model's row saying the same, and another hook's own response (sminos' synthetic Read).
    const transcript = ['"uuid":"m1"', '"uuid":"h1"', '"answeredWithoutRequest":true', '"uuid":"w1"', '"uuid":"m2"', '"uuid":"h2"', '"answeredWithoutRequest":true', '"uuid":"p2"'].join('\n')
    on('process.run', listing(transcript))
    on('classic.SessionStart', () => ({}))
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })
    await message($, 'm1', '<message>Starting.</message>')
    const made = await message($, 'h1', FINAL_ANSWER)
    const written = await message($, 'w1', FINAL_ANSWER)
    await message($, 'm2', '<message>Next.</message>')
    const other = await message($, 'h2', 'The person attached a file from the desk.')

    expect(await isBlank(made)).toBe(true)
    // Each of the others opens a run of working record, as any unmarked response does.
    expect(await written.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await other.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('a made-up response drawn before its transcript flag arrives leaves order once known so the next run keeps its button', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const transcript = ['"uuid":"m1"', '"uuid":"h1"', '"answeredWithoutRequest":true', '"uuid":"r1"'].join('\n')
    let release = () => {}
    const gate = new Promise<void>((resolve) => (release = resolve))
    const base = listing(transcript)
    on('process.run', async (ctx, e) => {
      if ((e.argv[2] ?? '').startsWith('search()')) await gate
      return base(ctx, e)
    })
    on('classic.SessionStart', () => ({}))
    const m1 = await message($, 'm1', '<message>Starting.</message>')
    const resuming = $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })
    // While the resume search is still running, both the made-up response and the next record row draw.
    await m1.redraw()
    const made = await message($, 'h1', FINAL_ANSWER)
    const after = await message($, 'r1', 'Reading the logs.')
    release()
    await resuming

    expect(await isBlank(made)).toBe(true)
    expect(await after.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('a standalone thinking ToolGroup (empty calls, collapsed-<uuid>) stays folded after judgeUnkept while a subagent one stays apart', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const mainThought = '09cea152-c73a-4701-a588-e83641a66994'
    const subThought = '2b0f9880-2da6-4053-b117-f76d89d8c1da'
    const transcript = [
      '1:"uuid":"m1"',
      `2:"uuid":"${mainThought}"`,
      '3:"uuid":"r1"',
    ].join('\n')
    on('process.run', listing(transcript))
    on('classic.SessionStart', () => ({}))
    on('turn.complete', () => ({ text: '' }))
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })

    await message($, 'm1', '<message>Starting.</message>')
    const thought = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: `collapsed-${mainThought}`,
      props: { calls: [], isExpanded: false, isActive: false, isCallsOnly: true },
    } as never)
    const sub = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: `collapsed-${subThought}`,
      props: { calls: [], isExpanded: false, isActive: false, isCallsOnly: true },
    } as never)

    await $.turn.complete({ turnId: 't1', answer: '', durationMs: 1, isAborted: false, reason: 'answer' })

    // Main's thinking row resolved through collapsed-<uuid> to its transcript place and stayed folded.
    expect(await thought.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await thought.find({ type: 'Text', text: 'ToolGroup' })).toBeUndefined()
    // The subagent's thinking row has no place in main and draws apart (raw).
    expect(await sub.find({ type: 'Text', text: 'ToolGroup' })).toBeDefined()
    expect(await sub.find({ type: 'Button', text: 'working record' })).toBeUndefined()
  })

  test('an empty-calls ToolGroup that later gains a call drops its old thinking id instead of stealing the fold button', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const thoughtUuid = 'a94b6c15-774d-45c8-8edc-fa7ac3352616'
    const transcript = [
      '1:"uuid":"m1"',
      `2:"uuid":"${thoughtUuid}"`,
      '3:"uuid":"u_call"',
      '3:tool_use:call_read_1',
    ].join('\n')
    on('process.run', listing(transcript))
    on('classic.SessionStart', () => ({}))
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })

    await message($, 'm1', '<message>Starting.</message>')
    const group = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: `collapsed-${thoughtUuid}`,
      props: { calls: [], isExpanded: false, isActive: true, isCallsOnly: true },
    } as never)
    expect(await group.find({ type: 'Button', text: 'working record' })).toBeDefined()

    // Same ToolGroup mount now includes a Read call under the same requestId.
    await group.redraw({
      calls: [{ tool_use_id: 'call_read_1', tool: 'Read', input: { file_path: '/a.ts' } }],
      isExpanded: false,
      isActive: false,
      isCallsOnly: true,
    } as never)

    expect(await group.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await group.find({ type: 'Text', text: 'ToolGroup' })).toBeUndefined()
  })

  test('a ToolGroup whose message call leaves and becomes empty-calls releases the message and keeps the thought folded', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const thoughtUuid = '66da224d-b5bb-4236-a7c4-a06def61bb95'
    const transcript = [
      '1:"uuid":"m0"',
      `2:"uuid":"${thoughtUuid}"`,
      '3:"uuid":"u_msg"',
      '3:tool_use:call_msg_1',
    ].join('\n')
    on('process.run', listing(transcript))
    on('classic.SessionStart', () => ({}))
    on('turn.complete', () => ({ text: '' }))
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })

    await message($, 'm0', '<message>Starting.</message>')
    const group = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: `collapsed-${thoughtUuid}`,
      props: {
        calls: [{ tool_use_id: 'call_msg_1', tool: MESSAGE_TOOL, input: { text: 'Merged.' } }],
        isExpanded: false,
        isActive: false,
        isCallsOnly: true,
      },
    } as never)
    // Message leaves the ToolGroup on the next frame, leaving the thinking row alone in the group.
    await group.redraw({ calls: [], isExpanded: false, isActive: false, isCallsOnly: true } as never)
    const msgCall = await callRow($, 'call_msg_1', { input: { text: 'Merged.' }, output: 'sent' })
    await $.turn.complete({ turnId: 't1', answer: '', durationMs: 1, isAborted: false, reason: 'answer' })

    expect(await group.find({ type: 'Button', text: 'working record' })).toBeDefined()
    expect(await group.find({ type: 'Text', text: 'ToolGroup' })).toBeUndefined()
    expect(await msgCall.find({ type: 'Text', text: '● message' })).toBeDefined()
  })

  test('a ToolGroup round-tripping from empty to a call and back to empty does not cycle heldBy when toggled', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const thoughtUuid = '11111111-2222-3333-4444-555555555555'
    const transcript = [
      '1:"uuid":"m1"',
      `2:"uuid":"${thoughtUuid}"`,
      '3:"uuid":"u_call"',
      '3:"type":"tool_use","id":"call_roundtrip_1"',
    ].join('\n')
    on('process.run', listing(transcript))
    on('classic.SessionStart', () => ({}))
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })

    await message($, 'm1', '<message>Starting.</message>')
    const group = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: `collapsed-${thoughtUuid}`,
      props: { calls: [], isExpanded: false, isActive: true, isCallsOnly: true },
    } as never)
    // Gains a call (group:<thought> -> group:call_roundtrip_1)
    await group.redraw({
      calls: [{ tool_use_id: 'call_roundtrip_1', tool: 'Read', input: {} }],
      isExpanded: false,
      isActive: true,
      isCallsOnly: true,
    } as never)
    // Returns to empty (group:call_roundtrip_1 -> group:<thought>)
    await group.redraw({
      calls: [],
      isExpanded: false,
      isActive: false,
      isCallsOnly: true,
    } as never)

    // Pressing toggle after the round trip must resolve without hanging and unfold/fold cleanly.
    await group.press({ key: 'to-human-toggle' })
    expect(await group.find({ type: 'Text', text: 'ToolGroup' })).toBeDefined()
    expect(await group.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    await group.press({ key: 'to-human-toggle' })
    expect(await group.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })

  test('a stale ToolGroup request redrawing as empty does not drop another request that took over its call', async ($, on) => {
    mock.env(on, {})
    mock.store(on)
    engineDrawing(on)
    const thoughtA = 'aaaaaaaa-1111-2222-3333-444444444444'
    const thoughtB = 'bbbbbbbb-1111-2222-3333-444444444444'
    const transcript = [
      '1:"uuid":"m1"',
      `2:"uuid":"${thoughtB}"`,
      '3:"uuid":"u_call"',
      '3:"type":"tool_use","id":"call_shared_x"',
      '4:"uuid":"m2"',
      `5:"uuid":"${thoughtA}"`,
    ].join('\n')
    on('process.run', listing(transcript))
    on('classic.SessionStart', () => ({}))
    await $.classic.SessionStart({ source: 'resume', transcript_path: '/t.jsonl' })

    await message($, 'm1', '<message>Starting.</message>')
    const reqA = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: `collapsed-${thoughtA}`,
      props: { calls: [{ tool_use_id: 'call_shared_x', tool: 'Read', input: {} }], isExpanded: false, isActive: false, isCallsOnly: true },
    } as never)
    // Request B takes over call_shared_x and the user unfolds B's run.
    const reqB = await $.ui.mount({
      plugin: PLUGIN, surface: 'terminal', component: 'ToolGroup', requestId: `collapsed-${thoughtB}`,
      props: { calls: [{ tool_use_id: 'call_shared_x', tool: 'Read', input: {} }], isExpanded: false, isActive: false, isCallsOnly: true },
    } as never)
    await message($, 'm2', '<message>Next.</message>')
    await reqB.press({ key: 'to-human-toggle' })
    expect(await reqB.find({ type: 'Text', text: 'ToolGroup' })).toBeDefined()

    // Request A redraws as empty (collapsed-thoughtA). It must NOT drop reqB's group:call_shared_x!
    await reqA.redraw({ calls: [], isExpanded: false, isActive: false, isCallsOnly: true } as never)

    expect(await reqB.find({ type: 'Text', text: 'ToolGroup' })).toBeDefined()
    expect(await reqB.find({ type: 'Button', text: 'fold to report' })).toBeDefined()
    expect(await reqA.find({ type: 'Button', text: 'working record' })).toBeDefined()
  })
})
