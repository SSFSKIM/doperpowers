import { describe, expect, test, tier } from 'claude-code/testing'

import type { SheetKept } from '../../types/sminos'
import {
  DESCRIPTION,
  FIELD_DESCRIPTIONS,
  INPUT_SCHEMA,
  MAWS_FORM,
  NOT_KNOWN,
  RING,
  RING_DROP,
  SHEET_TOOL,
  VIDEO_NAMES,
  VIDEO_ROUTE_BUILDS,
  WITHDRAWN,
  addedDirectoriesOf,
  announcement,
  answerOf,
  bandLine,
  binaryRefusalOf,
  blocksOf,
  capturedOf,
  checkRefusal,
  chooseStart,
  deliveredIn,
  deliveriesHeld,
  endedNotice,
  entryProblem,
  floorOfLines,
  floorOfMessages,
  floorOfResult,
  floorOfSheetText,
  floorOfRows,
  sheetTextOf,
  foreclosedResult,
  hasSubagent,
  heldKeys,
  hasVideoName,
  isInsideOf,
  isNewer,
  isRouteRow,
  isVideoRouteBuild,
  landedSearchArgs,
  outcomeNotice,
  parseResult,
  PROOF_PROBE_MS,
  PROOF_PROBE_PAUSE_MS,
  questionSentence,
  readInput,
  readsOwnRefusal,
  ringHasAnswer,
  rowLines,
  searchedKeys,
  sentSearchArgs,
  settingOf,
  surfaceOf,
  unreadClause,
  validateCall,
} from '../../hooks/mods/sheet-model'
import type { ChoiceEnv, ChoiceReads, Probe, ReadSeen, View } from '../../hooks/mods/sheet-model'
import { act } from './sheet-harness'
import { READ_ACTS } from './sheet-video-reads'

tier('user')

const HEAD = 'InputValidationError: AskUserQuestion failed due to the following issue:\n'
const HEADS = 'InputValidationError: AskUserQuestion failed due to the following issues:\n'
const Q = (question: string, rest: Record<string, unknown> = {}) => ({ question, ...rest })

describe('the setting', () => {
  test('on for 1, true, on, yes and off for 0, false, off, no, in any case; unset or another word is the default, on since C7', async () => {
    for (const word of ['1', 'true', 'ON', 'Yes', ' on ']) expect(settingOf(word)).toEqual({ isOn: true })
    for (const word of ['0', 'False', 'off', 'NO']) expect(settingOf(word)).toEqual({ isOn: false })
    expect(settingOf(undefined)).toEqual({ isOn: true })
    expect(settingOf('')).toEqual({ isOn: true })
    expect(settingOf('maybe')).toEqual({ isOn: true, isUnknown: true })
  })
})

describe('the tool as the model reads it', () => {
  test('the description is C1\'s description-v5, four paragraphs; the built-in is withdrawn naming the tool', async () => {
    expect(DESCRIPTION.split('\n\n')).toHaveLength(4)
    expect(DESCRIPTION.startsWith("Put questions for the human on this session's question sheet.")).toBe(true)
    expect(DESCRIPTION).toContain("\n\nUse this tool only when you are blocked on a decision that is genuinely the human's to make: ")
    expect(WITHDRAWN).toBe("Withdrawn in this session: ask through mcp__sminos__AskUserQuestion, which puts your questions on the session's sheet.")
  })

  test("every property carries C1's description for its field but a reference's path and lines, which C1 gives none", async () => {
    const defs = INPUT_SCHEMA.$defs as Record<string, { properties: Record<string, { description?: string }> }>
    const top = INPUT_SCHEMA.properties as Record<string, { description?: string }>
    expect(top.ask?.description).toBe(FIELD_DESCRIPTIONS.ask)
    expect(top.withdraw?.description).toBe(FIELD_DESCRIPTIONS.withdraw)
    for (const [name, property] of Object.entries(defs.entry!.properties)) {
      expect(property.description).toBe(FIELD_DESCRIPTIONS[name as keyof typeof FIELD_DESCRIPTIONS])
    }
    for (const [name, property] of Object.entries(defs.option!.properties)) {
      expect(property.description).toBe(FIELD_DESCRIPTIONS[name as keyof typeof FIELD_DESCRIPTIONS])
    }
    expect(Object.values(defs.reference!.properties).map((p) => p.description)).toEqual([undefined, undefined])
  })
})

describe('validateCall: the whole call (I6)', () => {
  test('a call that passes is undefined, a preview on a multi-select question included: the schema does not state that rule', async () => {
    expect(validateCall({ ask: [Q('Which?', { options: [{ label: 'A', preview: 'p' }, { label: 'B' }], multiSelect: true })] })).toBeUndefined()
    expect(validateCall({ withdraw: ['q3'] })).toBeUndefined()
    expect(validateCall({ ask: [Q('Revise?', { id: 'q999999999' })], withdraw: ['q1'] })).toBeUndefined()
  })

  test('neither ask nor withdraw; an id named twice, across both or within one', async () => {
    expect(validateCall({})).toBe(`${HEAD}The input is invalid: a call puts at least one entry in \`ask\` or one id in \`withdraw\``)
    expect(validateCall({ ask: [Q('a', { id: 'q3' })], withdraw: ['q3'] })).toBe(
      `${HEAD}The input is invalid: q3 is named more than once across \`ask\` and \`withdraw\`; a call names an id at most once`,
    )
    expect(validateCall({ withdraw: ['q2', 'q2'] })).toContain('q2 is named more than once')
  })

  test('each kind of issue a line, the missing, unknown and mistyped first, in the words of today\'s tool', async () => {
    const text = validateCall({ extra: 1, ask: [{ header: 7, options: [{ label: '' }], references: [{ path: 'a', lines: [1, 2.5] }] }] })
    expect(text).toBe(
      HEADS +
        [
          'The required parameter `ask[0].question` is missing',
          'An unexpected parameter `extra` was provided',
          'The parameter `ask[0].header` type is expected as `string` but provided as `number`',
          'The parameter `ask[0].references[0].lines[1]` type is expected as `integer` but provided as `number`',
          'The parameter `ask[0].options[0].label` is invalid: Too small: expected string to have >=1 characters',
        ].join('\n'),
    )
  })

  test('the bounds of §1, counted in code points (K5)', async () => {
    const astral = '😀'
    expect(validateCall({ ask: [Q(astral.repeat(2000))] })).toBeUndefined()
    expect(validateCall({ ask: [Q('x'.repeat(2001))] })).toBe(`${HEAD}The parameter \`ask[0].question\` is invalid: Too big: expected string to have <=2000 characters`)
    expect(validateCall({ ask: [Q('a', { header: 'h'.repeat(61) })] })).toContain('`ask[0].header` is invalid: Too big')
    expect(validateCall({ ask: [Q('a', { context: 'c'.repeat(8001) })] })).toContain('`ask[0].context` is invalid: Too big')
    expect(validateCall({ ask: [Q('a', { options: Array.from({ length: 13 }, (_, i) => ({ label: `o${i}` })) })] })).toContain('expected array to have <=12 items')
    expect(validateCall({ ask: [Q('a', { options: [{ label: 'l'.repeat(201) }] })] })).toContain('`ask[0].options[0].label` is invalid: Too big')
    expect(validateCall({ ask: [Q('a', { options: [{ label: 'l', description: 'd'.repeat(501) }] })] })).toContain('`ask[0].options[0].description` is invalid')
    expect(validateCall({ ask: [Q('a', { options: [{ label: 'l', preview: 'p'.repeat(20001), previewFormat: 'html' }] })] })).toContain('`ask[0].options[0].preview` is invalid: Too big: expected string to have <=20000 characters')
    expect(validateCall({ ask: [Q('a', { references: Array.from({ length: 9 }, () => ({ path: 'p' })) })] })).toContain('expected array to have <=8 items')
    expect(validateCall({ ask: [Q('a', { references: [{ path: 'p', lines: [1] }] })] })).toContain('expected array to have >=2 items')
    expect(validateCall({ ask: Array.from({ length: 21 }, (_, i) => Q(`q${i}`)) })).toContain('`ask` is invalid: Too big: expected array to have <=20 items')
    expect(validateCall({ ask: [] })).toContain('`ask` is invalid: Too small: expected array to have >=1 items')
    expect(validateCall({ withdraw: [] })).toContain('`withdraw` is invalid: Too small')
    expect(validateCall({ ask: [Q('')] })).toContain('`ask[0].question` is invalid: Too small')
  })

  test("an option's previewFormat (C9's Track H): markdown or html, a preview to 20,000 characters in the schema, whatever its format; anything else denies the whole call", async () => {
    const html = (n: number) => '<!doctype html>' + '😀'.repeat(n - 15)
    expect(validateCall({ ask: [Q('a', { options: [{ label: 'T', preview: html(20000), previewFormat: 'html' }, { label: 'M', preview: 'm', previewFormat: 'markdown' }] })] })).toBeUndefined()
    expect(validateCall({ ask: [Q('a', { options: [{ label: 'T', preview: html(20001), previewFormat: 'html' }] })] })).toBe(
      `${HEAD}The parameter \`ask[0].options[0].preview\` is invalid: Too big: expected string to have <=20000 characters`,
    )
    // A Markdown preview of 8,001 passes the schema: the entry's own rule refuses it, alone (entryProblem).
    expect(validateCall({ ask: [Q('a', { options: [{ label: 'M', preview: 'm'.repeat(8001) }] })] })).toBeUndefined()
    expect(validateCall({ ask: [Q('a', { options: [{ label: 'T', preview: 'p', previewFormat: 'svg' }] })] })).toBe(
      `${HEAD}The parameter \`ask[0].options[0].previewFormat\` is invalid: Invalid option: expected one of "markdown"|"html"`,
    )
    expect(validateCall({ ask: [Q('a', { options: [{ label: 'T', preview: 'p', previewFormat: 'HTML' }] })] })).toContain('Invalid option')
    expect(validateCall({ ask: [Q('a', { options: [{ label: 'T', previewFormat: true }] })] })).toBe(
      `${HEAD}The parameter \`ask[0].options[0].previewFormat\` type is expected as \`string\` but provided as \`boolean\``,
    )
  })

  test('an id is q and one to nine digits, no leading zero', async () => {
    for (const id of ['q0', 'q01', 'x1', 'q1234567890', 'q1\n']) {
      expect(validateCall({ withdraw: [id] })).toContain('`withdraw[0]` is invalid: Invalid string: must match pattern /^q[1-9][0-9]{0,8}$/')
    }
    expect(validateCall({ ask: [Q('a', { id: 3 })] })).toContain('`ask[0].id` type is expected as `string` but provided as `number`')
  })

  test('input that is no object, and past twenty issues the rest counted', async () => {
    expect(validateCall('ask')).toBe(`${HEAD}The input type is expected as \`object\` but provided as \`string\``)
    const many = validateCall({ ask: Array.from({ length: 20 }, () => ({ header: 1, multiSelect: 'x' })) }) ?? ''
    expect(many.split('\n').length).toBe(22)
    expect(many.endsWith('(40 more issues not listed)')).toBe(true)
  })
})

describe("entryProblem: an entry's own rules (U14), in the step's words", () => {
  test('each rule refuses with its clause; a good entry has none', async () => {
    expect(entryProblem(Q('a', { options: [{ label: 'X' }, { label: 'X' }] }))).toBe('two options share the label "X"')
    expect(entryProblem(Q('a', { multiSelect: true, options: [{ label: 'X', preview: 'p' }] }))).toBe("an option's preview needs a single-select question")
    expect(entryProblem(Q('a', { multiSelect: true }))).toBe('multiSelect needs options')
    expect(entryProblem(Q('a', { references: [{ path: 'p', lines: [5, 4] }] }))).toBe('lines must be [a, b] with 1 <= a <= b')
    expect(entryProblem(Q('a', { references: [{ path: 'p', lines: [0, 4] }] }))).toBe('lines must be [a, b] with 1 <= a <= b')
    expect(entryProblem(Q('a\ud800b'))).toBe('a string holds a lone UTF-16 surrogate')
    expect(entryProblem(Q('a', { options: [{ label: '😀' }, { label: 'b' }], references: [{ path: 'p', lines: [3, 3] }] }))).toBeUndefined()
  })

  test("an option's previewFormat (C9's Track H): it needs a preview; a preview not marked html is at most 8,000 characters, in code points; a marked preview on a multi-select question is refused as any preview there", async () => {
    expect(entryProblem(Q('a', { options: [{ label: 'X', previewFormat: 'html' }, { label: 'Y', preview: 'p' }] }))).toBe("an option's previewFormat needs a preview")
    expect(entryProblem(Q('a', { options: [{ label: 'X', previewFormat: 'markdown' }] }))).toBe("an option's previewFormat needs a preview")
    expect(entryProblem(Q('a', { options: [{ label: 'X', preview: 'm'.repeat(8001) }] }))).toBe('a Markdown preview is at most 8,000 characters')
    expect(entryProblem(Q('a', { options: [{ label: 'X', preview: 'm'.repeat(8001), previewFormat: 'markdown' }] }))).toBe('a Markdown preview is at most 8,000 characters')
    expect(entryProblem(Q('a', { options: [{ label: 'X', preview: '😀'.repeat(8000), previewFormat: 'markdown' }] }))).toBeUndefined()
    expect(entryProblem(Q('a', { options: [{ label: 'X', preview: 'h'.repeat(20000), previewFormat: 'html' }] }))).toBeUndefined()
    expect(entryProblem(Q('a', { multiSelect: true, options: [{ label: 'X', preview: 'h', previewFormat: 'html' }] }))).toBe("an option's preview needs a single-select question")
  })

  test("the descriptions of preview and previewFormat say what they take (§S5), the first sentence of preview today's", async () => {
    expect(FIELD_DESCRIPTIONS.preview.startsWith('Optional Markdown shown beside the focused option (single-select only). At most 8,000 characters. With previewFormat "html" it is one HTML document instead, at most 20,000 characters')).toBe(true)
    expect(FIELD_DESCRIPTIONS.previewFormat).toBe('Optional: "markdown" (the default) or "html": how preview is read. A tag in Markdown is shown as its text.')
    const option = (INPUT_SCHEMA.$defs as Record<string, { properties: Record<string, Record<string, unknown>> }>).option!.properties
    expect([option.preview!.maxLength, option.previewFormat!.enum]).toEqual([20000, ['markdown', 'html']])
  })

  test('a lone surrogate first; a shared label cut at 200 characters', async () => {
    expect(entryProblem(Q('a', { header: '\udc00', multiSelect: true }))).toBe('a string holds a lone UTF-16 surrogate')
    const long = 'L'.repeat(250)
    expect(entryProblem(Q('a', { options: [{ label: long }, { label: long }] }))).toBe(`two options share the label "${'L'.repeat(200)}"`)
  })
})

describe('a reference read (C0\'s P3)', () => {
  test("Read's input: the path under the working directory, the range as offset and limit", async () => {
    expect(readInput({ path: 'src/a.ts' }, '/work/')).toEqual({ file_path: '/work/src/a.ts' })
    expect(readInput({ path: '/abs/a.ts', lines: [40, 80] }, '/work')).toEqual({ file_path: '/abs/a.ts', offset: 40, limit: 41 })
  })

  test("a text's content with Read's lines; an image's base64 and type", async () => {
    expect(capturedOf({ result: { type: 'text', file: { filePath: '/w/a', content: 'one\n', numLines: 1, startLine: 1, totalLines: 1 } }, text: '1\tone' })).toEqual({
      ok: true,
      kind: 'text',
      body: 'one\n',
      startLine: 1,
      numLines: 1,
      totalLines: 1,
    })
    expect(capturedOf({ result: { type: 'image', file: { base64: 'iVBOR', type: 'image/png', originalSize: 9 } }, text: '' })).toEqual({ ok: true, kind: 'image', body: 'iVBOR', mediaType: 'image/png' })
  })

  test("a deny, an error and anything else Read returns refuse with the engine's words", async () => {
    expect(capturedOf({ deny: 'denied by a guard' })).toEqual({ ok: false, reason: 'denied by a guard' })
    expect(capturedOf({ isError: true, result: 'x', text: 'File does not exist. Note: …' })).toEqual({ ok: false, reason: 'File does not exist. Note: …' })
    expect(capturedOf({ result: { type: 'file_unchanged', file: { filePath: '/w/a' } }, text: 'File unchanged since last read.' })).toEqual({ ok: false, reason: 'File unchanged since last read.' })
    expect(capturedOf({ result: { type: 'notebook', file: {} } })).toEqual({ ok: false, reason: 'Read returned a notebook result, which the sheet does not keep' })
    const huge = 'A'.repeat(4 * 1024 * 1024 + 1)
    expect(capturedOf({ result: { type: 'image', file: { base64: huge, type: 'image/png' } } })).toMatchObject({ ok: false })
  })

  test("the check's verdict: only allow reads; any other names its reason", async () => {
    expect(checkRefusal({ decision: 'allow' })).toBeUndefined()
    expect(checkRefusal({ decision: 'deny', reason: 'Permission to read .env has been denied.' })).toBe('Permission to read .env has been denied.')
    expect(checkRefusal({ decision: 'ask', reason: "Claude requested permissions to read from /x, but you haven't granted it yet." })).toContain('requested permissions')
    expect(checkRefusal({ decision: 'ask' })).toBe('the permission check answered ask')
    expect(unreadClause('p'.repeat(250), 'why')).toBe(`the reference ${'p'.repeat(200)}… could not be read: why`)
  })
})

describe('results the mod writes', () => {
  test("a foreclosed call's, and an outcome not known (I6)", async () => {
    expect(foreclosedResult('the lock was not had in 10 s')).toBe('Nothing done.\nNot done: the sheet could not be written (the lock was not had in 10 s); call again.')
    expect(NOT_KNOWN).toBe('Outcome not known yet.\nThe sheet did not answer. Do not repeat this call: what it did will be told to you.')
  })

  test("the notice once a later settle answers: the result's first line, or that nothing changed (I9)", async () => {
    expect(outcomeNotice('toolu_1', { result: 'Added q4.\nNo surface can show these questions right now; they wait on the sheet and show when one returns.' })).toBe(
      '[sheet v1] Your earlier call (toolu_1) did change the sheet: Added q4.',
    )
    expect(outcomeNotice('toolu_1', { result: 'Nothing done.\nNot done: entry 1, multiSelect needs options.' })).toBe(
      '[sheet v1] Your earlier call (toolu_1) changed nothing; call again if you still need it.',
    )
    expect(outcomeNotice('toolu_1', { foreclosed: true })).toContain('changed nothing')
  })

  test('the person is told the first question a call added, with how many more', async () => {
    const input = { ask: [Q('Revise?', { id: 'q1' }), Q('First new?'), Q('Second new?')] }
    expect(announcement(input, 'Added q2, q3. Revised q1 (revision 2).')).toBe('First new? (+1 more)')
    expect(announcement(input, 'Added q2 (entry 3). Revised q1 (entry 1, revision 2).\nNot done: entry 2, multiSelect needs options.')).toBe('Second new?')
    expect(announcement(input, 'Revised q1 (revision 2).')).toBeUndefined()
    expect(announcement({ withdraw: ['q1'] }, 'Withdrew q1.')).toBeUndefined()
  })

  test("what the person is told is one line of text, as the terminal draws it: a control character (ESC, a CSI or OSC 8 sequence's, a C1) goes, a line break (CR, LF, U+0085) is a space", async () => {
    const ESC = '\u001b'
    const input = { ask: [Q(`Deploy ${ESC}[31mnow${ESC}[0m?\r\nOr ${ESC}]8;;http://x.example${ESC}\\later${ESC}]8;;\u0007\u0085\u009b2J?`), Q('Second?')] }
    expect(announcement(input, 'Added q1, q2.')).toBe('Deploy [31mnow[0m? Or ]8;;http://x.example\\later]8;; 2J? (+1 more)')
    // A question of controls alone tells nothing.
    expect(announcement({ ask: [Q(`${ESC}\u0007`)] }, 'Added q1.')).toBeUndefined()
  })
})

const view = (over: Partial<View> = {}): View => ({
  seq: 1,
  offset: 0,
  nextId: 1,
  open: [],
  pending: [],
  pendingCount: 0,
  owedAcrossStop: 0,
  closed: {},
  answered: [],
  answeredCount: 0,
  ready: [],
  surface: null,
  surfaces: 0,
  ...over,
})

describe('views in the record\'s order', () => {
  test('a view of a lower seq, or of another session, is not adopted over the one held', async () => {
    const held = { session: 's', view: view({ seq: 5 }) }
    expect(isNewer(undefined, 's', view({ seq: 1 }))).toBe(true)
    expect(isNewer(held, 's', view({ seq: 4 }))).toBe(false)
    expect(isNewer(held, 's', view({ seq: 5 }))).toBe(true)
    expect(isNewer(held, 's', view({ seq: 9 }))).toBe(true)
    expect(isNewer(held, 'other', view({ seq: 1 }))).toBe(true)
  })

  test('C8: a view of another record, or of the same record at another keeper generation, is not adopted into the work on one; a view that names none is', async () => {
    const on = { session: 's', record: 'x', keeperGen: 1, view: view({ seq: 5 }) }
    expect(isNewer(on, 's', view({ seq: 9, record: 'x', keeperGen: 1 }))).toBe(true)
    expect(isNewer(on, 's', view({ seq: 9, record: 's', keeperGen: 0 }))).toBe(false)
    expect(isNewer(on, 's', view({ seq: 9, record: 'x', keeperGen: 2 }))).toBe(false)
    expect(isNewer(on, 's', view({ seq: 9 }))).toBe(true)
    // Work that knows its record from no view yet takes the first that names one.
    expect(isNewer({ session: 's' }, 's', view({ seq: 1, record: 'x', keeperGen: 1 }))).toBe(true)
  })

  test("C8: the fence's refusals keep whom the record is kept by, where the conversation went, or the record and its generation", async () => {
    expect(answerOf(JSON.stringify({ ok: false, code: 'not-keeper', error: 'kept', keeper: 'y', keeperGen: 1 }))).toEqual({ ok: false, code: 'not-keeper', error: 'kept', keeper: 'y', keeperGen: 1 })
    expect(answerOf(JSON.stringify({ ok: false, code: 'fell-back', error: 'moved', successor: 'y' }))).toEqual({ ok: false, code: 'fell-back', error: 'moved', successor: 'y' })
    expect(answerOf(JSON.stringify({ ok: false, code: 'stale', error: 'old', record: 'x', keeperGen: 2 }))).toEqual({ ok: false, code: 'stale', error: 'old', record: 'x', keeperGen: 2 })
  })

  test("a subagent's question or outcome in the view", async () => {
    expect(hasSubagent(undefined)).toBe(false)
    expect(hasSubagent(view({ open: [{ id: 'q1', revision: 1, asker: 'main', question: 'a', askedAt: 't' }] }))).toBe(false)
    expect(hasSubagent(view({ open: [{ id: 'q1', revision: 1, asker: { agentId: 'a1', name: 'r' }, question: 'a', askedAt: 't' }] }))).toBe(true)
    expect(hasSubagent(view({ pending: [{ key: 'k', id: 'q1', kind: 'answer', recipient: { agentId: 'a1' }, taken: true, acrossStop: false }] }))).toBe(true)
  })

  test("a step's answer: ok with its view, a refusal with its code, anything else none", async () => {
    expect(answerOf(JSON.stringify({ ok: true, seq: 2, view: view(), effects: { applied: [] } }))).toMatchObject({ ok: true, seq: 2 })
    expect(answerOf('{"ok": false, "code": "busy", "error": "the lock"}')).toEqual({ ok: false, code: 'busy', error: 'the lock' })
    expect(answerOf('Traceback (most recent call last)')).toBeUndefined()
    expect(answerOf('{"ok": true}')).toBeUndefined()
  })
})

describe('the floor (I10)', () => {
  test("a call's result names its ids on its first line", async () => {
    expect(floorOfResult('Added q7, q8. Revised q3 (revision 2). Withdrew q12.')).toBe(12)
    expect(floorOfResult('Added q2 (entry 3).\nNot done: entry 1, q40 is not open (never asked).')).toBe(2)
    expect(floorOfResult('Nothing done.')).toBe(0)
  })

  test("the sheet's texts: a block, the New ids sentence where M2's step writes it (n − 1), a late outcome's notice", async () => {
    const block = '<sheet-delivery>{"v":1,"keys":["k1"],"answered":[{"id":"q9","revision":1,"picks":[],"text":"x","images":[]}],"dismissed":["q11"]}</sheet-delivery>'
    expect(floorOfSheetText(`[sheet v1] The human answered questions on your sheet.\nq9 "…" → their text: "x"\n${block}`)).toBe(11)
    expect(floorOfSheetText('[sheet v1] Your question sheet, after a resume.\nOpen: q3 (revision 1) "a"\nNew ids continue from q12.')).toBe(11)
    // The fork's and the lost record's lines carry it inline (sminos_sheet_step.context).
    expect(floorOfSheetText('[sheet v1] This conversation is a copy: its question sheet starts empty. Questions asked before the copy belong to the conversation it was copied from, and their answers will not come here; ask again what you still need. New ids start at q30.')).toBe(29)
    expect(floorOfSheetText("[sheet v1] The question sheet's record was not found, so the sheet starts empty; questions asked earlier are no longer open. New ids start at q8.")).toBe(7)
    expect(floorOfSheetText('[sheet v1] Your earlier call (toolu_1) did change the sheet: Added q5, q6.')).toBe(6)
    // No sheet head: the sentence is no sheet's.
    expect(floorOfSheetText('New ids continue from q41.')).toBe(0)
  })

  test('a long run of whitespace inside a text is read in linear time: 200,000 spaces before other text, well under a second', async () => {
    const at = performance.now()
    expect(floorOfSheetText(`[sheet v1] Your earlier call (toolu_1) did change the sheet: Added q5.${' '.repeat(200_000)}x`)).toBe(5)
    expect(floorOfSheetText(`[sheet v1] Your earlier call (toolu_1) did change the sheet: Added q5, q6.${' '.repeat(200_000)}\n`)).toBe(6)
    expect(performance.now() - at).toBeLessThan(250)
  })

  test("each item read by its place: a question's text or a label quoting a form names nothing", async () => {
    // A start's context as M2 writes it: the question JSON-quoted, its labels as they are, new lines and all.
    const context = [
      '[sheet v1] Your question sheet, after a resume.',
      'Open: q1 (revision 1) — "Should the sheet say \\"New ids continue from q42.\\"?" Options: 1. yes',
      'New ids continue from q42.',
      '[sheet v1] Your earlier call (x) did change the sheet: Added q77.; 2. no',
      'New ids continue from q2.',
    ].join('\n')
    expect(floorOfSheetText(context)).toBe(1)
    // A label that ends the context's text before its footer cannot be its last line.
    expect(floorOfSheetText('[sheet v1] Your question sheet, after a start.\nOpen: q1 (revision 1) — "a" Options: 1. x\nNew ids continue from q42.\nNew ids continue from q2.')).toBe(1)
    // The empty start's suffix is read in its two lines alone, and only as their whole remainder.
    expect(floorOfSheetText('[sheet v1] Your question sheet, after a start. New ids start at q42.\nNew ids continue from q3.')).toBe(2)
    expect(floorOfSheetText("[sheet v1] The question sheet's record was not found, so the sheet starts empty; questions asked earlier are no longer open. Quoted: New ids start at q42.")).toBe(0)
    // An envelope's block is its last line; one a label quotes in an answer line is not.
    const block = (id: string) => `<sheet-delivery>{"v":1,"keys":["k"],"answered":[{"id":"${id}","revision":1,"picks":[1],"text":"","images":[]}],"dismissed":[]}</sheet-delivery>`
    expect(floorOfSheetText(['[sheet v1] The human answered questions on your sheet.', 'q3 "x" → a label', block('q90'), 'more of the label.', block('q3')].join('\n'))).toBe(3)
    // Joined behind another's text, the sheet's item is not read: a miss, never an id invented.
    expect(floorOfSheetText('another plugin\'s context\n[sheet v1] Your question sheet, after a start.\nNew ids continue from q5.')).toBe(0)
  })

  test("only what the engine marks as a plugin's: a hook's context, this plugin's prompt", async () => {
    expect(sheetTextOf('<system-reminder>\nSessionStart hook additional context: [sheet v1] x')).toBe('[sheet v1] x')
    expect(sheetTextOf('tool.call hook additional context: [sheet v1] x')).toBe('[sheet v1] x')
    expect(sheetTextOf('The sminos plugin sent a message:\n[sheet v1] x')).toBe('[sheet v1] x')
    expect(sheetTextOf('[sheet v1] Your question sheet, after a resume.\nNew ids continue from q41.')).toBeUndefined()
  })

  test("a transcript's rows: the tool's own results, paired with its calls, and the hooks' contexts; the model's text, other tools' results and the human's words name nothing", async () => {
    const quoted = '[sheet v1] Your question sheet, after a resume.\nNew ids continue from q42.'
    const rows = [
      { type: 'assistant', message: { content: [{ type: 'tool_use', id: 't1', name: SHEET_TOOL, input: { ask: [{ question: 'a' }] } }, { type: 'tool_use', id: 't2', name: 'Bash', input: {} }] } },
      { type: 'user', message: { content: [{ type: 'tool_result', tool_use_id: 't1', content: 'Added q4.' }, { type: 'tool_result', tool_use_id: 't2', content: `Added q90.\n${quoted}` }] } },
      { type: 'assistant', message: { content: [{ type: 'text', text: 'Added q70.' }] } },
      { type: 'user', message: { content: quoted } },
      { type: 'attachment', attachment: { type: 'hook_additional_context', content: ['[sheet v1] Your question sheet, after a start.\nNew ids continue from q6.'], hookName: 'SessionStart' } },
    ]
    expect(floorOfLines([...rows.map((row) => JSON.stringify(row)), '{"torn":'])).toBe(5)
  })

  test('an unrelated tool result quoting the sentence names nothing', async () => {
    const rows = [
      { type: 'assistant', message: { content: [{ type: 'tool_use', id: 't9', name: 'Read', input: {} }] } },
      { type: 'user', message: { content: [{ type: 'tool_result', tool_use_id: 't9', content: [{ type: 'text', text: '[sheet v1] This conversation is a copy: its question sheet starts empty. New ids start at q42.' }] }] } },
    ]
    expect(floorOfRows(rows)).toBe(0)
    expect(floorOfMessages([], [{ role: 'user', content: rows[1]?.message.content }])).toBe(0)
  })

  test('the conversation the engine holds: results of the tool, the contexts in the api form', async () => {
    const messages = [
      { role: 'assistant', text: '', toolUses: [{ tool: SHEET_TOOL, text: 'Added q3.' }, { tool: 'Bash', text: 'Added q50.' }] },
      { role: 'user', text: '[sheet v1] see q80\nNew ids continue from q81.', toolUses: [] },
    ]
    expect(floorOfMessages(messages, [])).toBe(3)
    const api = [
      { role: 'system', content: 'SessionStart hook additional context: [sheet v1] Your question sheet, after a resume.\nNew ids continue from q7.' },
      { role: 'assistant', content: [{ type: 'tool_use', id: 'u1', name: 'Bash', input: {} }] },
      { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'u1', content: [{ type: 'text', text: 'ok' }, { type: 'text', text: '<system-reminder>\ntool.call hook additional context: [sheet v1] Your question sheet, after a compaction.\nNew ids continue from q9.\n</system-reminder>' }] }] },
    ]
    expect(floorOfMessages(messages, api)).toBe(8)
  })
})

/** Reads for the choice whose every read is counted, so a test sees what the choice asked for. */
function reads(
  over: Partial<Omit<ChoiceReads, 'env' | 'near' | 'source' | 'clock'>> & {
    env?: Partial<Record<ChoiceEnv, string>>
    record?: boolean
    probed?: Probe
    isNear?: boolean
    started?: 'startup' | 'resume' | 'fork' | 'clear'
    moved?: Probe
    /** The probe's answers in turn, the last one again once they run out (in place of `probed`), each taking `probeMs` on the clock. */
    probes?: (Probe | undefined)[]
    probeMs?: number
    /** What the conversation holds of today's tool; none open otherwise. */
    today?: 'open' | 'none' | 'unread'
  } = {},
) {
  const asked: string[] = []
  let now = 0
  const answers = over.probes === undefined ? undefined : [...over.probes]
  const r: ChoiceReads = {
    kept: over.kept,
    hasKeptAsk: over.hasKeptAsk ?? false,
    session: over.session ?? 'S1',
    isInteractive: over.isInteractive ?? true,
    env: Object.fromEntries(
      (['SMNS_INTERNAL', 'MAWS_QUESTION_SHEET', 'MAWS_NATIVE_TO_HUMAN', 'SSH_CONNECTION', 'SMINOS_QUESTION_SHEET', 'CLAUDE_CODE_SESSION_KIND', 'CLAUDE_BG_SOURCE'] as ChoiceEnv[]).map((name) => [
        name,
        async () => (asked.push(name), over.env?.[name]),
      ]),
    ) as ChoiceReads['env'],
    hasRecord: async () => (asked.push('record'), over.record ?? false),
    near: async () => (asked.push('near'), over.isNear ?? false),
    source: async () => (asked.push('source'), over.started),
    todayAsks: async () => (asked.push('today asks'), over.today ?? 'none'),
    probe: async (remote, move, within) => {
      asked.push(`${remote ? 'probe --remote' : 'probe'}${move === undefined ? '' : ` --move ${move.wait}`}${within === undefined ? '' : ` within ${within}`}`)
      now += over.probeMs ?? 0
      if (answers !== undefined) return answers.length > 1 ? answers.shift() : answers[0]
      return over.moved !== undefined && move !== undefined ? over.moved : over.probed
    },
    clock: { now: async () => now, sleep: async (ms) => (asked.push(`sleep ${ms}`), void (now += ms)) },
  }
  return { r, asked, clock: () => now }
}
const ALIVE: Probe = { record: false, open: 0, pending: 0, queued: 0, surface: { name: 'standin', url: 'http://sheet.localhost:47590', reach: 'local' }, surfaces: 1, remotes: 0 }
const NONE: Probe = { ...ALIVE, surface: null, surfaces: 0 }
const SSH = { SMINOS_QUESTION_SHEET: '1', SSH_CONNECTION: '10.0.0.1 1 10.0.0.2 22' }
/** The setting off, which since C7 a session has only where it is given. */
const OFF = { SMINOS_QUESTION_SHEET: '0' }
/** A worker of the engine's background host, as a move's successor is started (C7). */
const BG = { CLAUDE_CODE_SESSION_KIND: 'bg' }
const CARDS = { name: 'mawsd-cards', url: 'https://desk.example/cards/mref-0000000000000001', reach: 'remote' }

describe("the start choice: I8's table, row by row", () => {
  test('a kept choice is the choice, whatever else holds', async () => {
    const kept: SheetKept = { shape: 1, choice: 'sheet', runner: 'terminal', session: 'S1' }
    const { r, asked } = reads({ kept, env: { SMINOS_QUESTION_SHEET: '0' } })
    expect(await chooseStart(r)).toEqual({ choice: 'sheet', runner: 'terminal', why: 'kept' })
    expect(asked).toEqual([])
    expect((await chooseStart(reads({ kept: { shape: 1, choice: 'today', session: 'S1' }, env: { SMINOS_QUESTION_SHEET: '1' }, probed: ALIVE }).r)).choice).toBe('today')
  })

  test('no kept choice and a kept ask snapshot: today', async () => {
    expect(await chooseStart(reads({ hasKeptAsk: true, env: { SMINOS_QUESTION_SHEET: '1' }, probed: ALIVE }).r)).toMatchObject({ choice: 'today' })
  })

  test('an internal session: none', async () => {
    expect(await chooseStart(reads({ env: { SMNS_INTERNAL: '1', SMINOS_QUESTION_SHEET: '1' }, probed: ALIVE }).r)).toMatchObject({ choice: 'none' })
  })

  test("MAWS's proof: the form and the session's id, `2:<id>`, is the sheet, run by MAWS; any other value is no proof, said in the debug log", async () => {
    expect(MAWS_FORM).toBe(2)
    expect(await chooseStart(reads({ env: { MAWS_QUESTION_SHEET: '2:S1', MAWS_NATIVE_TO_HUMAN: '1' }, isInteractive: false }).r)).toEqual({
      choice: 'sheet',
      runner: 'maws',
      why: 'MAWS_QUESTION_SHEET names this session in form 2',
    })
    const passed = async (value: string) => {
      const chosen = await chooseStart(reads({ env: { MAWS_QUESTION_SHEET: value }, isInteractive: false }).r)
      expect(chosen).toMatchObject({ choice: 'none', why: 'not interactive' })
      return chosen.log
    }
    // The published plugin's form, the bare id: a MAWS that rings is not one it delivers for.
    expect(await passed('S1')).toEqual(["sheet: MAWS_QUESTION_SHEET names no form (S1): not taken as MAWS's proof"])
    expect(await passed('1:S1')).toEqual(["sheet: MAWS_QUESTION_SHEET names the form 1, not 2 (1:S1): not taken as MAWS's proof"])
    expect(await passed('3:S1')).toEqual(["sheet: MAWS_QUESTION_SHEET names the form 3, not 2 (3:S1): not taken as MAWS's proof"])
    expect(await passed('2:S0')).toEqual(["sheet: MAWS_QUESTION_SHEET names another session (S0, not S1): not taken as MAWS's proof"])
  })

  test("MAWS serves its own ask: none; a headless process: none, also with a sheet that has questions (U9)", async () => {
    expect(await chooseStart(reads({ env: { MAWS_NATIVE_TO_HUMAN: '1', SMINOS_QUESTION_SHEET: '1' }, probed: ALIVE }).r)).toMatchObject({ choice: 'none' })
    const { r, asked } = reads({ isInteractive: false, record: true, probed: { ...ALIVE, record: true, open: 3 } })
    expect(await chooseStart(r)).toMatchObject({ choice: 'none' })
    expect(asked).not.toContain('record')
  })

  test('a record with an open question, an outcome or a queued line: the sheet, whatever the setting and the surfaces', async () => {
    for (const held of [{ open: 1 }, { pending: 1 }, { queued: 1 }]) {
      const probed = { ...NONE, record: true, ...held }
      expect(await chooseStart(reads({ record: true, probed, env: { SMINOS_QUESTION_SHEET: 'off' } }).r)).toMatchObject({ choice: 'sheet', runner: 'terminal' })
    }
    expect(await chooseStart(reads({ record: true, probed: { ...NONE, record: true }, env: { SMINOS_QUESTION_SHEET: 'off' } }).r)).toMatchObject({ choice: 'today' })
  })

  test('the setting on and a surface alive that suits: the sheet; no surface, or only a local one under SSH: today', async () => {
    expect(await chooseStart(reads({ env: { SMINOS_QUESTION_SHEET: 'yes' }, probed: ALIVE }).r)).toMatchObject({ choice: 'sheet', runner: 'terminal' })
    expect(await chooseStart(reads({ env: { SMINOS_QUESTION_SHEET: 'yes' }, probed: NONE }).r)).toMatchObject({ choice: 'today', why: 'no surface is alive' })
    const { r, asked } = reads({ env: { SMINOS_QUESTION_SHEET: 'yes', SSH_CONNECTION: '10.0.0.1 1 10.0.0.2 22' }, probed: NONE })
    expect(await chooseStart(r)).toMatchObject({ choice: 'today', why: 'no remote surface is alive' })
    expect(asked).toContain('probe --remote')
  })

  test('with no record and the setting off, the choice starts no process', async () => {
    const { r, asked } = reads({ probed: ALIVE, env: OFF })
    expect(await chooseStart(r)).toMatchObject({ choice: 'today', why: 'the setting is off' })
    expect(asked.filter((a) => a.startsWith('probe'))).toEqual([])
    expect(asked).toContain('record')
  })

  test("C7: the setting unset, or a word that is neither on nor off, is on: a surface alive that suits is the sheet; no surface, or only a local one under SSH, is today; a cards registration that reaches the session is the sheet", async () => {
    const unset = reads({ probed: ALIVE })
    expect(await chooseStart(unset.r)).toEqual({ choice: 'sheet', runner: 'terminal', why: 'the surface standin is alive and suits' })
    expect(unset.asked.filter((a) => a.startsWith('probe'))).toEqual(['probe'])
    expect(await chooseStart(reads({ env: { SMINOS_QUESTION_SHEET: 'maybe' }, probed: ALIVE }).r)).toEqual({
      choice: 'sheet',
      runner: 'terminal',
      why: 'the surface standin is alive and suits',
      log: ['sheet: SMINOS_QUESTION_SHEET is neither on nor off; its default holds'],
    })
    expect(await chooseStart(reads({ probed: NONE }).r)).toEqual({ choice: 'today', why: 'no surface is alive' })
    const ssh = { SSH_CONNECTION: '10.0.0.1 1 10.0.0.2 22' }
    const local = reads({ env: ssh, probed: { ...NONE, surfaces: 1 } })
    expect(await chooseStart(local.r)).toEqual({ choice: 'today', why: 'no remote surface is alive' })
    expect(local.asked).toContain('probe --remote')
    expect(await chooseStart(reads({ env: ssh, probed: { ...NONE, surface: CARDS, surfaces: 2, remotes: 1, facts: { project: 'p1', private: false } } }).r)).toEqual({
      choice: 'sheet',
      runner: 'terminal',
      why: 'the surface mawsd-cards is alive and suits',
    })
  })

  test("under SSH, C6.4's reasons for today's tool, in order; a cards registration that reaches the session is the sheet", async () => {
    const why = async (probed: Probe | undefined, env: Partial<Record<ChoiceEnv, string>> = SSH) => (await chooseStart(reads({ env, probed }).r)).why
    expect(await why(undefined)).toBe('the surfaces could not be read')
    expect(await why({ ...NONE, surfaces: 1 })).toBe('no remote surface is alive')
    expect(await why({ ...NONE, surfaces: 1, remotes: 1, facts: null })).toBe("this session's project or privacy could not be read")
    expect(await why({ ...NONE, surfaces: 1, remotes: 1, facts: { project: 'p1', private: true } })).toBe('this session is private')
    expect(await why({ ...NONE, surfaces: 1, remotes: 1, facts: { project: 'p1', private: false } })).toBe("no alive remote surface names this session's project")
    expect(await why({ ...NONE, surfaces: 1, remotes: 1, facts: { project: null, private: false } })).toBe("no alive remote surface names this session's project")
    // Not under SSH, the same rows past the first.
    expect(await why({ ...NONE, surfaces: 1, remotes: 1, facts: null }, { SMINOS_QUESTION_SHEET: '1' })).toBe("this session's project or privacy could not be read")
    expect(await why(NONE, { SMINOS_QUESTION_SHEET: '1' })).toBe('no surface is alive')
    expect(await chooseStart(reads({ env: SSH, probed: { ...NONE, surface: CARDS, surfaces: 1, remotes: 1, facts: { project: 'p1', private: false } } }).r)).toEqual({
      choice: 'sheet',
      runner: 'terminal',
      why: 'the surface mawsd-cards is alive and suits',
    })
  })

  test('the drain rule holds for whichever probe answered: under SSH with no registration, also when the first probe gave nothing', async () => {
    const held: Probe = { ...NONE, record: true, open: 1 }
    expect(await chooseStart(reads({ env: SSH, record: true, probed: held }).r)).toMatchObject({ choice: 'sheet', why: 'the sheet holds questions, outcomes or queued lines' })
    const answers: (Probe | undefined)[] = [undefined, held]
    const { r, asked } = reads({ env: SSH, record: true })
    r.probe = async (remote) => (asked.push(remote ? 'probe --remote' : 'probe'), answers.shift())
    expect(await chooseStart(r)).toMatchObject({ choice: 'sheet', runner: 'terminal', why: 'the sheet holds questions, outcomes or queued lines' })
    expect(asked.filter((a) => a.startsWith('probe'))).toEqual(['probe --remote', 'probe --remote'])
  })

  test('C8: a fork whose probe says adoption is due takes the sheet, the setting off and no surface alive, asking with the 3 s wait', async () => {
    const moved: Probe = { ...NONE, move: { storage: 'X', keeper: 'X', keeperGen: 0, due: 'adopt' } }
    const { r, asked } = reads({ isNear: true, started: 'fork', moved, probed: NONE, env: { ...BG, ...OFF } })
    expect(await chooseStart(r)).toEqual({ choice: 'sheet', runner: 'terminal', why: "a moved conversation's sheet is adopted", move: { asked: 'fork', probe: moved } })
    expect(asked.filter((a) => a.startsWith('probe'))).toEqual(['probe --move 3000'])
    // A source that never came is a fork's; a resume looks once, with no wait.
    expect(await chooseStart(reads({ isNear: true, moved, probed: NONE, env: OFF }).r)).toMatchObject({ choice: 'sheet', move: { asked: 'fork' } })
    const resumed = reads({ isNear: true, started: 'resume', moved, probed: NONE, env: OFF })
    expect(await chooseStart(resumed.r)).toMatchObject({ choice: 'sheet', move: { asked: 'resume' } })
    expect(resumed.asked.filter((a) => a.startsWith('probe'))).toEqual(['probe --move 0'])
  })

  test("C7: a fork the engine did not start as a background worker (--fork-session, a terminal's) is no move's successor: it looks once, waiting for no row", async () => {
    const moved: Probe = { ...NONE, move: { storage: 'X', keeper: 'X', keeperGen: 0, due: 'adopt' } }
    const terminal = reads({ isNear: true, started: 'fork', moved, probed: NONE })
    expect(await chooseStart(terminal.r)).toMatchObject({ choice: 'sheet', move: { asked: 'fork' } })
    expect(terminal.asked.filter((a) => a.startsWith('probe'))).toEqual(['probe --move 0'])
    const late = reads({ isNear: true, moved, probed: NONE, env: { CLAUDE_CODE_SESSION_KIND: 'interactive' } })
    await chooseStart(late.r)
    expect(late.asked.filter((a) => a.startsWith('probe'))).toEqual(['probe --move 0'])
  })

  test('C8: no move is asked for a startup or a clear, nor where no record is near (no source is waited for then); a move that waits goes on down the table, said in the debug log', async () => {
    for (const started of ['startup', 'clear'] as const) {
      const { r, asked } = reads({ isNear: true, started, probed: NONE, env: OFF })
      expect(await chooseStart(r)).toEqual({ choice: 'today', why: 'the setting is off' })
      expect(asked.filter((a) => a.startsWith('probe'))).toEqual([])
    }
    const far = reads({ isNear: false, started: 'fork', probed: NONE, env: OFF })
    expect(await chooseStart(far.r)).toEqual({ choice: 'today', why: 'the setting is off' })
    expect(far.asked).not.toContain('source')
    const waits: Probe = { ...NONE, move: { storage: 'X', keeper: '5eed0000-aaaa', keeperGen: 0, due: 'adopt', waits: 'an earlier sminos daemon runs' } }
    const chosen = await chooseStart(reads({ isNear: true, started: 'fork', moved: waits, probed: NONE, env: OFF }).r)
    expect(chosen).toEqual({ choice: 'today', why: 'the setting is off', move: { asked: 'fork', probe: waits }, log: ['sheet: a move from 5eed0000 waits: an earlier sminos daemon runs'] })
    // With the setting on, the same probe's surface decides, as for any start.
    const on = await chooseStart(reads({ isNear: true, started: 'fork', moved: { ...waits, surface: ALIVE.surface }, env: { SMINOS_QUESTION_SHEET: '1' } }).r)
    expect(on).toMatchObject({ choice: 'sheet', why: 'the surface standin is alive and suits', move: { asked: 'fork' } })
  })

  test("C8: a predecessor of its record takes today's tool in a terminal, its own or a role not read, above the drain rule and above MAWS's proof, where it is none", async () => {
    const kept: Probe = { ...NONE, record: false, role: 'predecessor', storage: 'S1', keeper: '5eed0000-bbbb' }
    expect(await chooseStart(reads({ record: true, probed: kept, env: { SMINOS_QUESTION_SHEET: '1' } }).r)).toEqual({ choice: 'today', why: "this conversation's sheet is kept by 5eed0000" })
    const left: Probe = { ...NONE, record: false, role: 'predecessor', storage: 'S1', successor: '5eed0000-cccc' }
    expect(await chooseStart(reads({ record: true, probed: left }).r)).toEqual({ choice: 'today', why: 'this conversation moved on to 5eed0000' })
    const unread: Probe = { ...NONE, role: 'unknown', unknown: 'its transcript could not be read' }
    expect(await chooseStart(reads({ record: true, probed: unread }).r)).toEqual({ choice: 'today', why: "this conversation's place on its sheet could not be read (its transcript could not be read)" })
    const proof = { MAWS_QUESTION_SHEET: '2:S1', MAWS_NATIVE_TO_HUMAN: '1' }
    expect(await chooseStart(reads({ record: true, probed: left, env: proof, isInteractive: false }).r)).toEqual({ choice: 'none', why: 'this conversation moved on to 5eed0000' })
    // (C7: asked again within PROOF_PROBE_MS first, each ask logged.)
    expect(await chooseStart(reads({ record: true, env: proof, isInteractive: false }).r)).toMatchObject({ choice: 'none', why: "this conversation's place on its sheet could not be read (the probe gave no answer)" })
    // A keeper, or no record at all, is MAWS's as before, with no probe for the session that has none.
    expect(await chooseStart(reads({ record: true, probed: { ...NONE, record: true, role: 'keeper', storage: 'S1' }, env: proof, isInteractive: false }).r)).toMatchObject({ choice: 'sheet', runner: 'maws' })
    const fresh = reads({ env: proof, isInteractive: false })
    expect(await chooseStart(fresh.r)).toMatchObject({ choice: 'sheet', runner: 'maws' })
    expect(fresh.asked.filter((a) => a.startsWith('probe'))).toEqual([])
  })

  test("C7: under MAWS's proof a probe that reads no role is asked again, after a pause, within PROOF_PROBE_MS of the first ask; then the choice is as today", async () => {
    const proof = { MAWS_QUESTION_SHEET: '2:S1', MAWS_NATIVE_TO_HUMAN: '1' }
    const keeper: Probe = { ...NONE, record: true, role: 'keeper', storage: 'S1' }
    const left: Probe = { ...NONE, record: false, role: 'predecessor', storage: 'S1', successor: '5eed0000-cccc' }
    const unread: Probe = { ...NONE, role: 'unknown', unknown: 'the record of S1 could not be read' }
    // No answer, then a keeper's: the sheet, the retry logged.
    const late = reads({ record: true, probes: [undefined, keeper], env: proof, isInteractive: false })
    expect(await chooseStart(late.r)).toEqual({ choice: 'sheet', runner: 'maws', why: 'MAWS_QUESTION_SHEET names this session in form 2', log: ['sheet: the probe gave no answer: asked again'] })
    expect(late.asked.filter((a) => a.startsWith('probe') || a.startsWith('sleep'))).toEqual(['probe', `sleep ${PROOF_PROBE_PAUSE_MS}`, `probe within ${PROOF_PROBE_MS - PROOF_PROBE_PAUSE_MS}`])
    // A role not read, then a predecessor's: none, for the predecessor's reason.
    const moved = reads({ record: true, probes: [unread, left], env: proof, isInteractive: false })
    expect(await chooseStart(moved.r)).toEqual({
      choice: 'none',
      why: 'this conversation moved on to 5eed0000',
      log: ["sheet: the probe could not read this conversation's place on its sheet (the record of S1 could not be read): asked again"],
    })
    // A role not read, then asks that answer nothing (stopped at the bound): the reason is the last answer's.
    const cut = reads({ record: true, probes: [unread, undefined], env: proof, isInteractive: false })
    expect(await chooseStart(cut.r)).toMatchObject({ choice: 'none', why: "this conversation's place on its sheet could not be read (the record of S1 could not be read)" })
    // An answer that reads a role is never asked again, whatever it says.
    for (const probed of [keeper, left]) {
      const once = reads({ record: true, probed, env: proof, isInteractive: false })
      await chooseStart(once.r)
      expect(once.asked.filter((a) => a.startsWith('probe') || a.startsWith('sleep'))).toEqual(['probe'])
    }
  })

  test('C7: a probe under the proof that never reads a role is asked again only while the pause ends inside the bound, each ask stopped at it', async () => {
    const proof = { MAWS_QUESTION_SHEET: '2:S1', MAWS_NATIVE_TO_HUMAN: '1' }
    for (const probeMs of [0, 400, 2_000, 5_000]) {
      const never = reads({ record: true, probes: [undefined], probeMs, env: proof, isInteractive: false })
      expect(await chooseStart(never.r)).toMatchObject({ choice: 'none', why: "this conversation's place on its sheet could not be read (the probe gave no answer)" })
      const asks = never.asked.filter((a) => a.startsWith('probe'))
      // Each ask after the first is begun only where the pause ends before the bound, and is given what is left of it.
      let t = 0
      const expected = ['probe']
      t += probeMs
      while (t + PROOF_PROBE_PAUSE_MS < PROOF_PROBE_MS) {
        t += PROOF_PROBE_PAUSE_MS
        expected.push(`probe within ${PROOF_PROBE_MS - t}`)
        t += probeMs
      }
      expect(asks).toEqual(expected)
      expect(asks.length).toBeGreaterThanOrEqual(1)
    }
    // A probe that answers at once is asked about PROOF_PROBE_MS / PROOF_PROBE_PAUSE_MS times, never past the bound.
    const quick = reads({ record: true, probes: [undefined], env: proof, isInteractive: false })
    await chooseStart(quick.r)
    expect(quick.asked.filter((a) => a.startsWith('probe'))).toHaveLength(Math.ceil(PROOF_PROBE_MS / PROOF_PROBE_PAUSE_MS))
    expect(quick.clock()).toBeLessThan(PROOF_PROBE_MS)
    // A pause that runs late counts as long as it ran: no ask is begun past the bound.
    const slowPauses = reads({ record: true, probes: [undefined], env: proof, isInteractive: false })
    const sleep = slowPauses.r.clock.sleep
    slowPauses.r.clock.sleep = async (ms) => sleep(ms * 5)
    const slow = await chooseStart(slowPauses.r)
    expect(slowPauses.asked.filter((a) => a.startsWith('probe'))).toEqual(['probe', `probe within ${PROOF_PROBE_MS - 5 * PROOF_PROBE_PAUSE_MS}`, `probe within ${PROOF_PROBE_MS - 10 * PROOF_PROBE_PAUSE_MS}`])
    // Only an ask made is logged: the pause that ran past the bound asked nothing.
    expect(slow.log).toEqual(['sheet: the probe gave no answer: asked again', 'sheet: the probe gave no answer: asked again'])
  })

  test("C7: a terminal session's probe is asked once, as before: the retry is MAWS's proof's alone", async () => {
    const unread: Probe = { ...NONE, role: 'unknown', unknown: 'its transcript could not be read' }
    const { r, asked } = reads({ record: true, probes: [unread, { ...NONE, record: true, role: 'keeper', storage: 'S1' }], env: { SMINOS_QUESTION_SHEET: '1' } })
    expect(await chooseStart(r)).toMatchObject({ choice: 'today' })
    expect(asked.filter((a) => a.startsWith('probe') || a.startsWith('sleep'))).toEqual(['probe'])
  })

  test("a background fork with nothing to adopt, whose conversation holds an open ask of today's tool: today's tool, as before the flip; so too where the asks could not be read", async () => {
    const why = { open: "a moved conversation's open questions are in today's tool", unread: "whether this conversation holds open questions of today's tool could not be read" }
    for (const today of ['open', 'unread'] as const) {
      const { r, asked } = reads({ env: BG, started: 'fork', probed: ALIVE, today })
      expect(await chooseStart(r)).toEqual({ choice: 'today', why: why[today] })
      expect(asked).toContain('today asks')
    }
    // Near another session's record, found to hand this one nothing: the same, and the start still asked for the move.
    expect(await chooseStart(reads({ env: BG, isNear: true, started: 'fork', moved: ALIVE, today: 'open' }).r)).toMatchObject({ choice: 'today', move: { asked: 'fork' } })
    // A source that never came is a fork's.
    expect(await chooseStart(reads({ env: BG, probed: ALIVE, today: 'open' }).r)).toMatchObject({ choice: 'today' })
    // None open: the sheet.
    expect(await chooseStart(reads({ env: BG, started: 'fork', probed: ALIVE }).r)).toMatchObject({ choice: 'sheet', why: 'the surface standin is alive and suits' })
  })

  test("the asks of today's tool are read for no other start: a terminal's --fork-session, a background startup or resume, a spare, a move found (adopted, or waiting), or where today's tool is the choice anyway", async () => {
    const moved = (move: Partial<NonNullable<Probe['move']>>): Probe => ({ ...ALIVE, move: { storage: 'X', keeper: 'X', keeperGen: 0, due: 'adopt', ...move } })
    for (const over of [
      { started: 'fork', probed: ALIVE },
      { env: BG, started: 'startup', probed: ALIVE },
      { env: { ...BG, CLAUDE_BG_SOURCE: 'spare' }, probed: ALIVE },
      { env: BG, started: 'resume', probed: ALIVE },
      { env: BG, isNear: true, started: 'fork', moved: moved({}) },
      { env: BG, isNear: true, started: 'fork', moved: moved({ waits: 'an earlier sminos daemon runs' }) },
    ] as const) {
      const { r, asked } = reads({ ...over, today: 'open' })
      expect(await chooseStart(r)).toMatchObject({ choice: 'sheet' })
      expect(asked).not.toContain('today asks')
    }
    const none = reads({ env: BG, started: 'fork', probed: NONE, today: 'open' })
    expect(await chooseStart(none.r)).toMatchObject({ choice: 'today', why: 'no surface is alive' })
    expect(none.asked).not.toContain('today asks')
  })

  test("under MAWS's proof a resume near another session's record looks once for a move, with no wait, and adopts as a terminal's does, run by MAWS; a fork, a startup, or nothing near looks for none", async () => {
    const env = { MAWS_QUESTION_SHEET: '2:S1', MAWS_NATIVE_TO_HUMAN: '1' }
    const move = { storage: 'X', keeper: '5eed0000-aaaa', keeperGen: 0, due: 'adopt' as const }
    const moved: Probe = { ...NONE, move }
    const resumed = reads({ env, isInteractive: false, isNear: true, started: 'resume', moved })
    expect(await chooseStart(resumed.r)).toEqual({ choice: 'sheet', runner: 'maws', why: "a moved conversation's sheet is adopted", move: { asked: 'resume', probe: moved } })
    expect(resumed.asked.filter((a) => a.startsWith('probe'))).toEqual(['probe --move 0'])
    // Its own (empty) record there: the role and the move are read by one probe.
    const kept: Probe = { ...NONE, record: true, role: 'keeper', storage: 'S1', move }
    const own = reads({ env, isInteractive: false, record: true, isNear: true, started: 'resume', moved: kept })
    expect(await chooseStart(own.r)).toMatchObject({ choice: 'sheet', runner: 'maws', move: { asked: 'resume' } })
    expect(own.asked.filter((a) => a.startsWith('probe'))).toEqual(['probe --move 0'])
    // A move that waits, or none: MAWS's sheet as before, with what the look found for the passes.
    const waits: Probe = { ...NONE, move: { ...move, waits: 'an earlier sminos daemon runs' } }
    expect(await chooseStart(reads({ env, isInteractive: false, isNear: true, started: 'resume', moved: waits }).r)).toEqual({
      choice: 'sheet', runner: 'maws', why: 'MAWS_QUESTION_SHEET names this session in form 2', move: { asked: 'resume', probe: waits }, log: ['sheet: a move from 5eed0000 waits: an earlier sminos daemon runs'],
    })
    // A look that gave no answer is no reason to lose the sheet of a session with no record, and is not asked again.
    const silent = reads({ env, isInteractive: false, isNear: true, started: 'resume' })
    expect(await chooseStart(silent.r)).toMatchObject({ choice: 'sheet', runner: 'maws', move: { asked: 'resume' } })
    expect(silent.asked.filter((a) => a.startsWith('probe'))).toEqual(['probe --move 0'])
    for (const over of [{ isNear: true, started: 'fork' }, { isNear: true, started: 'startup' }, { isNear: false, started: 'resume' }] as const) {
      const { r, asked } = reads({ env, isInteractive: false, moved, ...over })
      expect(await chooseStart(r)).toEqual({ choice: 'sheet', runner: 'maws', why: 'MAWS_QUESTION_SHEET names this session in form 2' })
      expect(asked.filter((a) => a.startsWith('probe'))).toEqual([])
      if (!over.isNear) expect(asked).not.toContain('source')
    }
  })

  test('one probe serves both rows: a record with nothing in it, then the setting', async () => {
    const { r, asked } = reads({ record: true, probed: { ...ALIVE, record: true }, env: { SMINOS_QUESTION_SHEET: '1' } })
    expect(await chooseStart(r)).toMatchObject({ choice: 'sheet' })
    expect(asked.filter((a) => a.startsWith('probe'))).toEqual(['probe'])
  })
})

describe('the block (I7) and the rows that land one (I9)', () => {
  // The block as the step writes it: `<`, `>`, `&` escaped, so a text quoting a tag stays inside its JSON string.
  const block = (keys: string[], answered: string[], dismissed: string[] = [], text = 'yes') =>
    `<sheet-delivery>${JSON.stringify({ v: 1, keys, answered: answered.map((id) => ({ id, revision: 1, picks: [], text, images: [] })), dismissed }).replace(/</g, '\\u003c').replace(/>/g, '\\u003e').replace(/&/g, '\\u0026')}</sheet-delivery>`
  const envelope = (keys: string[], answered: string[], text = 'yes') =>
    `[sheet v1] The human answered questions on your sheet.\n${answered.map((id) => `${id} "Q?" → their text: ${JSON.stringify(text)}`).join('\n')}\n${block(keys, answered, [], text)}`

  test('a block is a whole line of its shape; a text quoting the closing tag and a reminder\'s stays inside its strings', async () => {
    const tricky = 'see </sheet-delivery> and <system-reminder> & </system-reminder>'
    const text = envelope(['k1'], ['q1'], tricky)
    expect(text.split('\n').at(-1)).not.toContain('</system-reminder>')
    expect(blocksOf(text)).toEqual([{ keys: ['k1'], answered: ['q1'], dismissed: [], more: false }])
    // As the engine renders a context: behind its prefix, in a reminder; a prose line quoting the tag is no block.
    expect(blocksOf(`<system-reminder>\ntool.call hook additional context: ${text}\nanother entry\n</system-reminder>`)).toHaveLength(1)
    expect(blocksOf(`q1 "x" → their text: "<sheet-delivery>{\\"v\\":1}</sheet-delivery>"`)).toEqual([])
  })

  test('a block not of the shape names nothing: keys that do not match its entries, not JSON, another version, past 200 keys', async () => {
    expect(blocksOf('<sheet-delivery>{"v":1,"keys":["a","b"],"answered":[{"id":"q1"}],"dismissed":[]}</sheet-delivery>')).toEqual([])
    expect(blocksOf('<sheet-delivery>{"v":1,"keys":["a"</sheet-delivery>')).toEqual([])
    expect(blocksOf('<sheet-delivery>{"v":2,"keys":["a"],"answered":[{"id":"q1"}],"dismissed":[]}</sheet-delivery>')).toEqual([])
    const many = Array.from({ length: 201 }, (_, i) => `k${i}`)
    expect(blocksOf(`<sheet-delivery>${JSON.stringify({ v: 1, keys: many, answered: [], dismissed: many.map((_, i) => `q${i + 1}`) })}</sheet-delivery>`)).toEqual([])
    expect(blocksOf(block(['a', 'b'], ['q1'], ['q2']))).toEqual([{ keys: ['a', 'b'], answered: ['q1'], dismissed: ['q2'], more: false }])
  })

  test('a short block (version 2), which nothing writes yet, names its keys and ids; one not of its shape names nothing', async () => {
    const short = (value: unknown) => `<sheet-delivery>${JSON.stringify(value)}</sheet-delivery>`
    expect(blocksOf(short({ v: 2, answered: { q7: 'a', q8: 'b' }, dismissed: { q9: 'c' }, more: true }))).toEqual([{ keys: ['a', 'b', 'c'], answered: ['q7', 'q8'], dismissed: ['q9'], more: true }])
    expect(blocksOf(short({ v: 2, dismissed: { q9: 'c' } }))).toEqual([{ keys: ['c'], answered: [], dismissed: ['q9'], more: false }])
    const many = Object.fromEntries(Array.from({ length: 201 }, (_, i) => [`q${i + 1}`, `k${i}`]))
    for (const bad of [{ v: 2 }, { v: 2, answered: ['a'] }, { v: 2, answered: { q1: 1 } }, { v: 2, answered: { x: 'a' } }, { v: 2, answered: null, dismissed: { q9: 'c' } }, { v: 2, answered: many }]) {
      expect(blocksOf(short(bad))).toEqual([])
    }
    expect(floorOfSheetText(`[sheet v1] The human answered questions on your sheet.\nq42 "Q?" → Yes.\n${short({ v: 2, answered: { q42: 'a' } })}`)).toBe(42)
  })

  test("the rows of the routes' kinds: a context of tool.call or prompt.submit, this plugin's prompt; of the main conversation only", async () => {
    expect(isRouteRow({ door: 'hook-context', origin: { kind: 'plugin', event: 'tool.call' } })).toBe(true)
    expect(isRouteRow({ door: 'hook-context', origin: { kind: 'plugin', event: 'prompt.submit' } })).toBe(true)
    expect(isRouteRow({ door: 'prompt', origin: { kind: 'plugin', name: 'sminos' } })).toBe(true)
    expect(isRouteRow({ door: 'hook-context', origin: { kind: 'plugin', event: 'tool.call' }, agentId: 'a1' })).toBe(false)
    expect(isRouteRow({ door: 'hook-context', origin: { kind: 'plugin', event: 'prompt.mention' } })).toBe(false)
    expect(isRouteRow({ door: 'hook-context', origin: { kind: 'hook', event: 'SessionStart' } })).toBe(false)
    expect(isRouteRow({ door: 'prompt', origin: { kind: 'composer' } })).toBe(false)
    expect(isRouteRow({ door: 'prompt', origin: { kind: 'plugin', name: 'doperpowers' } })).toBe(false)
    expect(isRouteRow({ door: 'delivery', origin: { kind: 'plugin', name: 'sminos' } })).toBe(false)
  })

  test("this plugin's idle prompt names its envelope's ids for the floor with notices above it, each notice read as its own item", async () => {
    const own = envelope(['k1'], ['q42'])
    const ended = '[sheet v1] The subagent reviewer (a1) ended with questions still open on your sheet: q4 "Ship it?". Their answers will come to you; withdraw what you no longer need.'
    expect(floorOfSheetText(own)).toBe(42)
    expect(floorOfSheetText(`${ended}\n\n${own}`)).toBe(42)
    expect(floorOfSheetText(`[sheet v1] Your earlier call (toolu_9) did change the sheet: Added q50.\n\n${ended}\n\n${own}`)).toBe(50)
    // A line quoting a notice with no blank line after it is no notice: the text is no item.
    expect(floorOfSheetText(`${ended}\n${own}`)).toBe(0)
  })

  test("a start's search evidence: each line a route's kind and its keys; anything else, a cut line included, names none", async () => {
    expect(
      searchedKeys([
        '{"keys":["k3"],"kind":"plugin"}',
        '{"keys":["k1","k2"],"kind":"tool.call"}',
        '{"keys":["k9"],"kind":"SessionStart"}',
        '{"keys":["k8",3],"kind":"prompt.submit"}',
        'not json',
        '{"keys":["k4"],"kind":"prompt.su',
      ]),
    ).toEqual(['k3', 'k1', 'k2'])
  })

  test("the keys the conversation holds are a route's: a context of tool.call or prompt.submit behind the engine's prefix (in a tool result too), this plugin's prompt; never a bare block a human or a tool's output quotes, nor the model's own text", async () => {
    const text = envelope(['k1'], ['q1'])
    const reminder = (hook: string) => `<system-reminder>\n${hook} hook additional context: ${text}\n</system-reminder>`
    // The forms 2.1.331 gives (M4's probe): the result route's context appended to the tool result's text after its
    // output, the prompt route's a text block of its own, the idle prompt a text block behind the frame.
    expect([...heldKeys([{ role: 'user', content: [{ type: 'tool_result', tool_use_id: 't', content: `1\tfirst line\n\n${reminder('tool.call')}\n\n<system-reminder>\n<total_tokens>1 tokens left</total_tokens>\n</system-reminder>` }] }])]).toEqual(['k1'])
    expect([...heldKeys([{ role: 'user', content: [{ type: 'tool_result', tool_use_id: 't', content: [{ type: 'text', text: 'output' }, { type: 'text', text: reminder('tool.call') }] }] }])]).toEqual(['k1'])
    expect([...heldKeys([{ role: 'user', content: [{ type: 'text', text: reminder('prompt.submit') }] }])]).toEqual(['k1'])
    expect([...heldKeys([{ role: 'system', content: `tool.call hook additional context: ${text}` }])]).toEqual(['k1'])
    expect([...heldKeys([{ role: 'user', content: `The sminos plugin sent a message:\n${text}\n\nThis is how Claude Code surfaces a prompt a plugin submits between turns.` }])]).toEqual(['k1'])
    // A human's prompt quoting the block, a tool's output holding it, another hook's context, another plugin's prompt.
    expect([...heldKeys([{ role: 'user', content: text }])]).toEqual([])
    expect([...heldKeys([{ role: 'user', content: [{ type: 'tool_result', tool_use_id: 't', content: text }] }])]).toEqual([])
    expect([...heldKeys([{ role: 'user', content: [{ type: 'text', text: reminder('SessionStart') }] }])]).toEqual([])
    expect([...heldKeys([{ role: 'user', content: `The other plugin sent a message:\n${text}` }])]).toEqual([])
    expect([...heldKeys([{ role: 'assistant', content: [{ type: 'text', text: reminder('tool.call') }] }])]).toEqual([])
  })

  test("a subagent's ended notice names it and each open question's first 200 characters", async () => {
    const long = 'x'.repeat(250)
    expect(endedNotice({ agentId: 'a1', name: 'reviewer' }, [{ id: 'q4', question: 'Ship it?' }, { id: 'q6', question: long }])).toBe(
      `[sheet v1] The subagent reviewer (a1) ended with questions still open on your sheet: q4 "Ship it?", q6 "${'x'.repeat(200)}". Their answers will come to you; withdraw what you no longer need.`,
    )
  })

  test("an envelope this plugin's prompt carried names its ids for the floor, the engine's closing sentence after it", async () => {
    const prompt = `The sminos plugin sent a message:\n${envelope(['k1'], ['q7'])}\n\nThis is how Claude Code surfaces a prompt a plugin submits between turns — it starts this turn in the user's place. Address the message above.`
    expect(sheetTextOf(prompt)).toBe(envelope(['k1'], ['q7']))
    expect(floorOfMessages([{ role: 'user', text: prompt, toolUses: [] }], [])).toBe(7)
  })
})

describe("C8: the landing search, stopped at the row (N7)", () => {
  test('`end` goes before the keys as `--end=<n>`, which no key can be; without it the arguments are as before', async () => {
    expect(landedSearchArgs('/t/x.jsonl', ['k1', 'k2']).slice(4)).toEqual(['--', '/t/x.jsonl', 'k1', 'k2'])
    expect(landedSearchArgs('/t/x.jsonl', ['k1'], 4096).slice(4)).toEqual(['--', '/t/x.jsonl', '--end=4096', 'k1'])
    expect(landedSearchArgs('/t/x.jsonl', [], 0).slice(4)).toEqual(['--', '/t/x.jsonl', '--end=0'])
  })
})

describe("C8: a send's landing, searched in its subagent's own transcript from the send (N29)", () => {
  test('the one program, told `--agent` and `--from=<n>` before the keys, which no key can be', async () => {
    expect(sentSearchArgs('/t/S/subagents/agent-a1.jsonl', ['cli-00000001'], 4096)).toEqual([...landedSearchArgs('/t/x.jsonl').slice(0, 4), '--', '/t/S/subagents/agent-a1.jsonl', '--agent', '--from=4096', 'cli-00000001'])
  })

  test("its evidence's kind `send` names keys as a route's kinds do", async () => {
    expect(searchedKeys(['{"keys":["k2"],"kind":"send"}', '{"keys":["k1"],"kind":"plugin"}'])).toEqual(['k2', 'k1'])
  })
})

describe("the terminal's drawing (M5, §8.3)", () => {
  const S = '5eed0000-0000-4000-8000-0000000000aa'
  const SURFACE = { name: 'standin', url: 'http://sheet.localhost:47590', reach: 'local' }

  test("a result's first line, by I6's grammar: the sentences, `Nothing done.`, `Outcome not known yet.`; anything else is no sheet's", async () => {
    expect(parseResult('Added q1, q2, q3.')).toEqual({ form: 'sentences', added: [{ id: 'q1' }, { id: 'q2' }, { id: 'q3' }], revised: [], withdrew: [] })
    expect(parseResult('Added q7 (entry 1), q8 (entry 4). Revised q3 (entry 2, revision 2).\nNot done: entry 3, the reference x could not be read: no.')).toEqual({
      form: 'sentences',
      added: [{ id: 'q7', entry: 1 }, { id: 'q8', entry: 4 }],
      revised: [{ id: 'q3', entry: 2, revision: 2 }],
      withdrew: [],
    })
    expect(parseResult('Revised q2 (revision 2). Withdrew q4, q5.')).toEqual({ form: 'sentences', added: [], revised: [{ id: 'q2', revision: 2 }], withdrew: ['q4', 'q5'] })
    expect(parseResult('Withdrew q3.\nNo surface can show these questions right now; they wait on the sheet and show when one returns.')).toEqual({ form: 'sentences', added: [], revised: [], withdrew: ['q3'] })
    expect(parseResult('Nothing done.\nNot done: q3 is not open (withdrawn at 09:12).')).toEqual({ form: 'nothing' })
    expect(parseResult('Outcome not known yet.\nThe sheet did not answer. Do not repeat this call: what it did will be told to you.')).toEqual({ form: 'unknown' })
    // Out of the grammar's order, a sentence twice, a stray word: none.
    for (const text of ['Withdrew q1. Added q2.', 'Added q1. Added q2.', 'Added q1', 'Added q1, q2. Done.', 'Async ask sent.', '', 'User has answered your questions: "Which?"="A".']) {
      expect(parseResult(text)).toBeUndefined()
    }
  })

  test("a question's line is its first sentence that ends in a question mark, else its first sentence (§8.1)", async () => {
    expect(questionSentence('Which auth method should the login use?')).toBe('Which auth method should the login use?')
    expect(questionSentence('The login fails on Safari. Which auth method should we use? We have three.')).toBe('Which auth method should we use?')
    expect(questionSentence('Version 2.5 is out. Ship it today, or wait for 2.6?')).toBe('Ship it today, or wait for 2.6?')
    expect(questionSentence('Pick a colour for the badge. Red is the default.')).toBe('Pick a colour for the badge.')
    expect(questionSentence('Pick a colour')).toBe('Pick a colour')
    expect(questionSentence('Two options here:\nkeep it, or drop it?')).toBe('keep it, or drop it?')
    expect(questionSentence('He said "ship it?" Then what.')).toBe('He said "ship it?"')
  })

  test("the sentence rule's cases, as the plan writes them (the composite's writer's ruling of 2026-11-24; C3 holds the same)", async () => {
    const cases: [string, string][] = [
      ['We ship Friday. Keep the earlier sailing?', 'Keep the earlier sailing?'],
      ['Use v1.2 or v2.0?', 'Use v1.2 or v2.0?'],
      ['Pick one', 'Pick one'],
      ['First line\nWhich one?', 'Which one?'],
      ['He said "go?" Then left.', 'He said "go?"'],
      ['배포할까요？다음 주에 합니다。', '배포할까요？'],
      ['Statement。Question？rest', 'Question？'],
      ['What?! Really.', 'What?!'],
      ['No marks here\nSecond line.', 'No marks here'],
      ['e.g. this?', 'this?'],
      ['', ''],
    ]
    expect(cases.map(([text]) => questionSentence(text))).toEqual(cases.map(([, line]) => line))
    // A line break is \r\n too; empty sentences are dropped.
    expect(questionSentence('Intro.\r\n\r\nWhich?')).toBe('Which?')
  })

  test("the band's line: its four forms, and none with nothing open or owed", async () => {
    expect(bandLine({ open: 3, owed: 0 }, SURFACE, S)).toBe(`3 open questions · http://sheet.localhost:47590/s/${S}`)
    expect(bandLine({ open: 3, owed: 0 }, null, S)).toBe('3 open questions · the page is unreachable: sminos sheet show 5eed0000')
    expect(bandLine({ open: 3, owed: 2 }, SURFACE, S)).toBe(`3 open questions · http://sheet.localhost:47590/s/${S} · 2 answers go with your next message`)
    expect(bandLine({ open: 0, owed: 2 }, SURFACE, S)).toBe('2 answers go with your next message')
    expect(bandLine({ open: 1, owed: 1 }, null, S)).toBe('1 open question · the page is unreachable: sminos sheet show 5eed0000 · 1 answer goes with your next message')
    expect(bandLine({ open: 0, owed: 0 }, SURFACE, S)).toBeUndefined()
  })

  test("the band's line is one line of text: a registration's url with a control character or a line break draws neither", async () => {
    const url = 'http://sheet.localhost:47590\u001b]8;;http://evil.example\u0007\r\nforged\u0085line\u009b2J'
    expect(bandLine({ open: 1, owed: 0 }, { ...SURFACE, url }, S)).toBe(`1 open question · http://sheet.localhost:47590]8;;http://evil.example forged line2J/s/${S}`)
  })

  test("the registrations read between steps (I8's three readings): names ending .json alone, an unreadable or unparsable file not alive, mawsd first then by name, one trailing slash off; alive by age alone", async () => {
    const now = Date.parse('2026-11-24T10:00:30.000Z')
    const reg = (name: string, over: Record<string, unknown> = {}) => JSON.stringify({ v: 1, name, pid: 4321, url: `http://${name}.localhost:1/`, reach: 'local', heartbeatAt: '2026-11-24T10:00:10.000Z', ...over })
    const files = [
      { file: 'zeta.json', text: reg('zeta') },
      { file: 'alpha.json', text: reg('alpha') },
      { file: 'mawsd.json', text: reg('mawsd') },
      { file: '.mawsd.tmp', text: reg('tmp') },
    ]
    expect(surfaceOf(files, now, false)).toEqual({ name: 'mawsd', url: 'http://mawsd.localhost:1', reach: 'local' })
    expect(surfaceOf(files.filter((f) => f.file !== 'mawsd.json'), now, false)).toEqual({ name: 'alpha', url: 'http://alpha.localhost:1', reach: 'local' })
    // Stale, half-written, of another shape, a date that is no date: none of them alive.
    const dead = [
      { file: 'a.json', text: reg('a', { heartbeatAt: '2026-11-24T09:59:59.000Z' }) },
      { file: 'b.json', text: reg('b').slice(0, 20) },
      { file: 'c.json', text: reg('c', { v: 2 }) },
      { file: 'd.json', text: reg('d', { heartbeatAt: '2026-02-30T10:00:10.000Z' }) },
      { file: 'e.json', text: reg('e', { name: 'bad name' }) },
    ]
    expect(surfaceOf(dead, now, false)).toBeNull()
    // Under SSH no version-1 registration suits, of either reach (C6.4's R9); not under SSH a remote one still does.
    expect(surfaceOf(files, now, true)).toBeNull()
    const far = { file: 'far.json', text: reg('far', { reach: 'remote' }) }
    expect(surfaceOf([...files, far], now, true, { project: 'p1', private: false })).toBeNull()
    expect(surfaceOf([far], now, false)).toEqual({ name: 'far', url: 'http://far.localhost:1', reach: 'remote' })
  })

  test("a version-2 registration (C6.4's §S1): taken whole, it suits a session it reaches, after any local one", async () => {
    const now = Date.parse('2026-11-24T10:00:30.000Z')
    const cards = (projects: unknown, over: Record<string, unknown> = {}) => ({
      file: 'mawsd-cards.json',
      text: JSON.stringify({ v: 2, name: 'mawsd-cards', pid: 4321, url: CARDS.url, reach: 'remote', heartbeatAt: '2026-11-24T10:00:10.000Z', projects, ...over }),
    })
    const reached = { project: 'p1', private: false }
    expect(surfaceOf([cards(['p0', 'p1'])], now, true, reached)).toEqual(CARDS)
    expect(surfaceOf([cards(['p1'])], now, false, reached)).toEqual(CARDS)
    for (const facts of [undefined, null, { project: 'p1', private: true }, { project: 'p2', private: false }, { project: null, private: false }]) {
      expect(surfaceOf([cards(['p1'])], now, true, facts)).toBeNull()
    }
    // Malformed: another version, an extra field, a url with a query, a project id with a slash.
    for (const bad of [cards(['p1'], { v: 3 }), cards(['p1'], { machine: 'm' }), cards(['p1'], { url: `${CARDS.url}?s=1` }), cards(['p1/x'])]) {
      expect(surfaceOf([bad], now, true, reached)).toBeNull()
    }
    // A local registration first, whatever the names.
    const zeta = { file: 'zeta.json', text: JSON.stringify({ v: 1, name: 'zeta', pid: 1, url: 'http://zeta.localhost:1', reach: 'local', heartbeatAt: '2026-11-24T10:00:10.000Z' }) }
    expect(surfaceOf([cards(['p1']), zeta], now, false, reached)?.name).toBe('zeta')
    // The line: a registration that stops naming the project gives none, and the line names the command.
    expect(bandLine({ open: 1, owed: 0 }, surfaceOf([cards(['p1'])], now, true, reached), S)).toBe(`1 open question · ${CARDS.url}/s/${S}`)
    expect(bandLine({ open: 1, owed: 0 }, surfaceOf([cards([])], now, true, reached), S)).toBe('1 open question · the page is unreachable: sminos sheet show 5eed0000')
  })

  test("a short block's receipts come from the prose: labels as picked, the text inline or by its file, images passed over", async () => {
    const envelope = [
      '[sheet v1] The human answered questions on your sheet.',
      'q7 "Auth → which?" → OAuth, Passkeys. Their text: "only on \\"mobile\\""',
      '[Image source: /s/a.png]',
      'q8 (asked 2026-11-23 14:02, answered 2026-11-23 16:40, while this session was stopped) "Empty?" → their text: "Nothing waiting."',
      'q10 "Long?" → Yes. Their text, 20,000 characters, is in /s/t.txt and begins: "abc…"',
      'q12 (from the subagent reviewer, a1b2c3, which has ended) "Ship?" → Yes.',
      'Dismissed: q9, q11.',
      '<sheet-delivery>{"v":2,"answered":{"q7":"k1","q8":"k2","q10":"k3","q12":"k4"},"dismissed":{"q9":"k5","q11":"k6"}}</sheet-delivery>',
    ].join('\n')
    const found = deliveredIn([envelope])
    const answered = (labels: string, text: string) => ({ how: 'answered', revision: 1, picks: [], labels, text })
    expect(Object.fromEntries(found)).toEqual({
      q7: answered('OAuth, Passkeys', 'only on "mobile"'),
      q8: answered('', 'Nothing waiting.'),
      q10: answered('Yes', 'abc…'),
      q12: answered('Yes', ''),
      q9: { how: 'dismissed' },
      q11: { how: 'dismissed' },
    })
    const row = (id: string) => rowLines({ ask: [{ question: 'Q?' }] }, parseResult(`Added ${id}.`)!, { delivered: found })
    expect([row('q7'), row('q8'), row('q9')].flat()).toEqual(['q7 → OAuth, Passkeys', 'q8 → Nothing waiting.', 'q9 · Dismissed'])
  })

  test("a delivery's block read for receipts: each answered entry's revision, places and text; the dismissed ids", async () => {
    const block = `<sheet-delivery>${JSON.stringify({ v: 1, keys: ['k1', 'k2', 'k3'], answered: [{ id: 'q7', revision: 2, picks: [1, 2], text: 'only on mobile', images: [] }, { id: 'q8', revision: 1, picks: [], text: 'Nothing waiting.', images: [] }], dismissed: ['q9'] })}</sheet-delivery>`
    const found = deliveredIn([`[sheet v1] The human answered questions on your sheet.\n${block}`])
    expect(Object.fromEntries(found)).toEqual({
      q7: { how: 'answered', revision: 2, picks: [1, 2], text: 'only on mobile' },
      q8: { how: 'answered', revision: 1, picks: [], text: 'Nothing waiting.' },
      q9: { how: 'dismissed' },
    })
    // In the conversation the model holds, only a route's: a human quoting it names nothing.
    const reminder = `<system-reminder>\ntool.call hook additional context: ${block}\n</system-reminder>`
    expect([...deliveriesHeld([{ role: 'user', content: [{ type: 'text', text: reminder }] }]).keys()]).toEqual(['q7', 'q8', 'q9'])
    expect([...deliveriesHeld([{ role: 'user', content: block }]).keys()]).toEqual([])
    // A steer (X3): a user row whose text is an envelope, its block on its own line, read for drawing alone.
    const steer = `[sheet v1] The human answered questions on your sheet.\nq7 → option 1, option 2.\nDismissed: q9.\n${block}`
    expect([...deliveriesHeld([{ role: 'user', content: steer }]).keys()]).toEqual(['q7', 'q8', 'q9'])
    expect([...deliveriesHeld([{ role: 'user', content: [{ type: 'text', text: steer }] }]).keys()]).toEqual(['q7', 'q8', 'q9'])
    // Not the model's own words, and not a text that only quotes one; landing reads none of it.
    expect([...deliveriesHeld([{ role: 'assistant', content: steer }]).keys()]).toEqual([])
    expect([...deliveriesHeld([{ role: 'user', content: `As said: ${steer}` }]).keys()]).toEqual([])
    expect([...heldKeys([{ role: 'user', content: steer }])]).toEqual([])
    // In the conversation's order: the newest block of a question wins, a steer's or a route's.
    const pick = (n: number) => `<sheet-delivery>${JSON.stringify({ v: 1, keys: ['k'], answered: [{ id: 'q7', revision: 1, picks: [n], text: '', images: [] }], dismissed: [] })}</sheet-delivery>`
    const steerOf = (n: number) => `[sheet v1] The human answered questions on your sheet.\nq7 → option ${n}.\n${pick(n)}`
    const routeOf = (n: number) => [{ type: 'text', text: `<system-reminder>\nprompt.submit hook additional context: ${steerOf(n)}\n</system-reminder>` }]
    expect(deliveriesHeld([{ role: 'user', content: steerOf(1) }, { role: 'user', content: routeOf(2) }]).get('q7')).toMatchObject({ picks: [2] })
    expect(deliveriesHeld([{ role: 'user', content: routeOf(2) }, { role: 'user', content: steerOf(1) }]).get('q7')).toMatchObject({ picks: [1] })
  })

  describe("a call's row: one line a question, then its receipt in the line's place", () => {
    const input = {
      ask: [
        { question: 'The login fails on Safari. Which auth method should it use?', header: 'Auth method', options: [{ label: 'OAuth' }, { label: 'Passkeys' }] },
        { id: 'q3', question: 'Ship the migration today?', header: 'Ship' },
        { question: 'What should the empty state say?' },
      ],
      withdraw: ['q2'],
    }
    const parsed = parseResult('Added q7, q8. Revised q3 (revision 2). Withdrew q2.')!
    const none = { delivered: new Map() }

    test('open, in the order of the call\'s entries, and what it withdrew', async () => {
      expect(rowLines(input, parsed, none)).toEqual([
        'q7 Auth method — Which auth method should it use?',
        'q3 Ship — Ship the migration today?',
        'q8 — What should the empty state say?',
        'q2 · Withdrawn',
      ])
    })

    test('from the view: answered, dismissed, withdrawn, revised by a later call; open at its revision', async () => {
      const view = {
        open: [{ id: 'q8', revision: 1 }],
        closed: {
          q7: { how: 'answered', revision: 1, receipt: 'OAuth, Passkeys' },
          q3: { how: 'dismissed', revision: 2 },
          q2: { how: 'withdrawn', revision: 1 },
        },
      }
      expect(rowLines(input, parsed, { view, delivered: new Map() })).toEqual(['q7 Auth method → OAuth, Passkeys', 'q3 Ship · Dismissed', 'q8 — What should the empty state say?', 'q2 · Withdrawn'])
      const later = { open: [{ id: 'q8', revision: 2 }], closed: { q7: { how: 'withdrawn', revision: 1 }, q3: { how: 'answered', revision: 3, receipt: 'Yes' } } }
      expect(rowLines(input, parsed, { view: later, delivered: new Map() })).toEqual(['q7 Auth method · Withdrawn', 'q3 Ship · Revised below', 'q8 · Revised below', 'q2 · Withdrawn'])
      // A text answer's receipt, on one line.
      expect(rowLines(input, parsed, { view: { open: [], closed: { q8: { how: 'answered', revision: 1, receipt: 'Nothing\nwaiting.' } } }, delivered: new Map() })[2]).toBe('q8 → Nothing waiting.')
    })

    test("with no record, from the blocks the conversation holds: labels by place from the call's own input, the text, a dismissal; a later revision is revised below; a question neither knows is its line bare", async () => {
      const delivered = new Map<string, unknown>([
        ['q7', { how: 'answered', revision: 1, picks: [2], text: 'and a note' }],
        ['q8', { how: 'answered', revision: 1, picks: [], text: `Nothing waiting for you. ${'x'.repeat(100)}` }],
        ['q3', { how: 'answered', revision: 3, picks: [1], text: '' }],
      ])
      expect(rowLines(input, parsed, { delivered: delivered as never })).toEqual([
        'q7 Auth method → Passkeys',
        'q3 Ship · Revised below',
        `q8 → ${`Nothing waiting for you. ${'x'.repeat(100)}`.slice(0, 80)}`,
        'q2 · Withdrawn',
      ])
      expect(rowLines(input, parsed, { delivered: new Map([['q7', { how: 'dismissed' }]]) as never })[0]).toBe('q7 Auth method · Dismissed')
      // The view does not hold it (older than its 500 closed): the blocks do.
      expect(rowLines(input, parsed, { view: { open: [], closed: {} }, delivered: new Map([['q7', { how: 'answered', revision: 1, picks: [1], text: '' }]]) as never })[0]).toBe('q7 Auth method → OAuth')
    })

    test('a partly refused call names its entries: each id to its own entry', async () => {
      const refused = parseResult('Added q7 (entry 1), q8 (entry 3).\nNot done: entry 2, q3 is not open (answered at 14:05).')!
      expect(rowLines(input, refused, none)).toEqual(['q7 Auth method — Which auth method should it use?', 'q8 — What should the empty state say?'])
    })

    test('`Nothing done.` draws that; `Outcome not known yet.` draws "outcome not known" and no id', async () => {
      expect(rowLines(input, { form: 'nothing' }, none)).toEqual(['Nothing done.'])
      expect(rowLines(input, { form: 'unknown' }, none)).toEqual(['outcome not known'])
    })

    test("what the terminal is given is one line of text: a control character (ESC, a CSI or OSC 8 sequence's, a C1) goes, a line break (CR, LF, U+0085, U+2028, U+2029) is a space; in a question, a header, a receipt, a label", async () => {
      const ESC = '\u001b'
      const odd = {
        ask: [
          {
            question: `Deploy ${ESC}[31mnow${ESC}[0m?\rOr\u0085later?`,
            header: `Auth${ESC}]8;;http://x.example${ESC}\\ method\nX`,
            options: [{ label: `OAuth${ESC}[2J\u009b1m` }],
          },
        ],
      }
      const added = parseResult('Added q7.')!
      const name = 'q7 Auth]8;;http://x.example\\ method X'
      expect(rowLines(odd, added, none)).toEqual([`${name} — Deploy [31mnow[0m?`])
      const view = { open: [], closed: { q7: { how: 'answered', revision: 1, receipt: `Yes${ESC}[1A\r\nno\u0085more\u0007` } } }
      expect(rowLines(odd, added, { view, delivered: new Map() })).toEqual([`${name} → Yes[1A no more`])
      expect(rowLines(odd, added, { delivered: new Map([['q7', { how: 'answered', revision: 1, picks: [1], text: '' }]]) as never })).toEqual([`${name} → OAuth[2J1m`])
      expect(rowLines(odd, added, { delivered: new Map([['q7', { how: 'answered', revision: 1, picks: [], text: `two${ESC}]8;;http://y.example${ESC}\\\nlines` }]]) as never })).toEqual([`${name} → two]8;;http://y.example\\ lines`])
      // U+2028 and U+2029 break a line as well, as the command's cleaner reads them.
      expect(rowLines({ ask: [{ question: 'Which\u2028one?', header: 'A\u2029B' }] }, added, none)).toEqual(['q7 A B — Which one?'])
    })
  })
})

describe("a ring: MAWS's constant frame, and what fills it (MAWS's C5, F33)", () => {
  const block = (answered: string[], dismissed: string[]) =>
    `<sheet-delivery>${JSON.stringify({ v: 1, keys: [...answered, ...dismissed].map((id) => `key-${id}-0001`), answered: answered.map((id) => ({ id, revision: 1, picks: [1], text: '', images: [] })), dismissed })}</sheet-delivery>`
  const ready = (text: string) => ({ recipient: 'main' as const, keys: ['key-q1-0001'], text, wakes: false, more: false })

  test("the marked sentence and the drop's reason are MAWS's bytes (its SHEET_RING and SHEET_RING_DROP)", async () => {
    // The sentence and one U+2060 WORD JOINER, the ring's mark: a person's message never carries it (the composite's
    // writer's ruling on M2's stop S9: the engine trims a text block's `e.text`, so a line break could not tell them apart).
    expect(RING).toBe('The human answered questions on your sheet.\u2060')
    expect([...new TextEncoder().encode(RING).slice(-3)]).toEqual([0xe2, 0x81, 0xa0])
    expect(RING.length).toBe(44)
    expect(RING_DROP).toBe('nothing is ready on the sheet')
  })

  test("an envelope fills a ring when its own block names an answer, one owed across a stop included; one of dismissals alone, none, or one with no block does not", async () => {
    expect(ringHasAnswer(ready(`[sheet v1] The human answered questions on your sheet.\nq1 "Ship?" → Yes.\n${block(['q1'], [])}`))).toBe(true)
    expect(ringHasAnswer(ready(`[sheet v1] The human answered questions on your sheet.\nq1 (asked 2026-11-23 14:02, answered 2026-11-23 16:40, while this session was stopped) "Ship?" → Yes.\nDismissed: q2.\n${block(['q1'], ['q2'])}`))).toBe(true)
    expect(ringHasAnswer(ready(`[sheet v1] The human dismissed questions on your sheet; no answer will come for them.\nDismissed: q2.\n${block([], ['q2'])}`))).toBe(false)
    expect(ringHasAnswer(undefined)).toBe(false)
    // The head's words are not read: only the block.
    expect(ringHasAnswer(ready('[sheet v1] The human answered questions on your sheet.\nq1 "Ship?" → Yes.'))).toBe(false)
  })
})

// ------------------------------------------------------------------ a video (C9's Track V; M4)

describe("a video's evidence: Read's own refusal of the path asked (§S3, step 4)", () => {
  /** What the sheet's hook would have seen of an act M0 recorded, and what `$.tool.call` answered. */
  const seenOf = (key: string): { answer: unknown; asked: string; seen: ReadSeen[] } => {
    const recorded = act(key)
    return { answer: recorded.call, asked: recorded.spec.path ?? '', seen: recorded.own.map((o) => ({ path: o.received.file_path, origin: o.origin, trace: o.trace })) }
  }
  const SENTENCE = (ext: string) =>
    `This tool cannot read binary files. The file appears to be a binary .${ext} file. Use a skill for this file type if one is available, or a shell command or script that can read the format.`

  test('the plain call of each type, in both kinds of session and with the module outside a guard or inside it, holds all four: the sentence', () => {
    for (const [key, ext] of [
      ['prov-a/1', 'mp4'], ['prov-a/9', 'mov'], ['prov-a/17', 'webm'],
      ['prov-b/1', 'mp4'], ['prov-b/9', 'mov'], ['prov-b/17', 'webm'],
      ['t-prov-a/1', 'mp4'], ['t-prov-a/9', 'mov'], ['t-prov-a/17', 'webm'],
      ['t-prov-b/1', 'mp4'], ['t-prov-b/9', 'mov'], ['t-prov-b/17', 'webm'],
    ] as const) {
      const { answer, asked, seen } = seenOf(key)
      expect([key, binaryRefusalOf(answer)]).toEqual([key, SENTENCE(ext)])
      expect([key, readsOwnRefusal(answer, asked, seen)]).toEqual([key, SENTENCE(ext)])
    }
  })

  test("each forgery M0 recorded fails it, or is no refusal of Read's at all; core's own answer to this very path given back holds", () => {
    for (const key of ['prov-a/2', 'prov-b/2', 'prov-a/10', 'prov-b/18', 't-prov-a/2', 't-prov-b/2', 'prov-a/29', 'prov-b/29']) {
      const { answer, asked, seen } = seenOf(key)
      // Worded as Read's refusal, and not shown to be Read's own of this path: a redirect, a call from a timer.
      expect([key, binaryRefusalOf(answer) !== undefined, readsOwnRefusal(answer, asked, seen)]).toEqual([key, true, undefined])
    }
    for (const n of [3, 4, 5, 6, 7, 11, 12, 13, 14, 15, 19, 20, 21, 22, 23, 26, 27]) {
      for (const cell of ['prov-a', 'prov-b']) {
        const { answer, asked, seen } = seenOf(`${cell}/${n}`)
        // The host's own error for a link that answered in the engine's place: not even worded as the refusal.
        expect([`${cell}/${n}`, binaryRefusalOf(answer), readsOwnRefusal(answer, asked, seen)]).toEqual([`${cell}/${n}`, undefined, undefined])
      }
    }
    for (const key of ['prov-a/8', 'prov-b/8', 'prov-a/16', 'prov-a/24']) {
      const { answer, asked, seen } = seenOf(key)
      expect([key, readsOwnRefusal(answer, asked, seen)]).toEqual([key, binaryRefusalOf(answer)])
    }
  })

  test('each of the four conditions failing alone fails it', () => {
    const { answer, asked, seen } = seenOf('prov-a/1')
    const hook = seen[0] as ReadSeen
    const trace = hook.trace as readonly unknown[]
    const engine = trace.at(-1) as { received: Record<string, unknown>; returned: Record<string, unknown> }
    const withEngine = (over: Record<string, unknown>): ReadSeen[] => [{ ...hook, trace: [...trace.slice(0, -1), { ...engine, ...over }] }]
    const other = asked.replace('pv-plain', 'pv-other')
    expect(readsOwnRefusal(answer, asked, seen)).toBe(SENTENCE('mp4'))
    const failing: [string, unknown, ReadSeen[]][] = [
      // 1. not dispatched; dispatched twice; dispatched only for another plugin's Read.
      ['the hook not dispatched', answer, []],
      ['the hook dispatched twice', answer, [hook, hook]],
      // A second dispatch is counted as it is entered: one whose `next` has not settled, or rejected, has no trace.
      ['the hook entered twice, the second not settled', answer, [hook, { path: hook.path, origin: hook.origin }]],
      ['the hook entered twice, the first not settled', answer, [{ path: hook.path, origin: hook.origin }, hook]],
      ['the hook entered once, not settled', answer, [{ path: hook.path, origin: hook.origin }]],
      ["only another plugin's dispatch", answer, [{ ...hook, origin: { plugin: 'devcloud', tier: 'user' } }]],
      // 2. handed another path.
      ['the hook handed another path', answer, [{ ...hook, path: other }]],
      // 3. a trace that ends at a link, or whose engine entry received another path.
      ['the trace ends at a link', answer, [{ ...hook, trace: trace.slice(0, -1) }]],
      ['no trace', answer, [{ ...hook, trace: [] }]],
      ["the engine's entry is not core's", answer, withEngine({ tier: 'user' })],
      ['the engine received another path', answer, withEngine({ received: { ...engine.received, file_path: other } })],
      // 4. what the engine returned is not the refusal, or not exactly; what the call answered differs from it.
      ["the engine returned a text", answer, withEngine({ returned: { result: { type: 'text', file: { content: 'x' } }, text: '1\tx', ref: 1 } })],
      ['the engine returned no ref', answer, withEngine({ returned: { isError: true, result: engine.returned.result, text: engine.returned.text } })],
      ['the engine returned a key beside', answer, withEngine({ returned: { ...engine.returned, context: ['x'] } })],
      ["the engine's result another refusal", answer, withEngine({ returned: { ...engine.returned, result: 'Error: something else' } })],
      ["the call's answer has a key beside", { ...(answer as object), context: ['x'] }, seen],
      ["the call's answer has its ref", { ...(answer as object), ref: 1 }, seen],
      ["the call's answer is another extension's", { ...(answer as object), text: `<tool_use_error>${SENTENCE('mov')}</tool_use_error>`, result: `Error: ${SENTENCE('mov')}` }, seen],
      ["the call's answer is no error", { ...(answer as object), isError: false }, seen],
    ]
    for (const [what, a, s] of failing) {
      expect([what, readsOwnRefusal(a, asked, s)]).toEqual([what, undefined])
    }
    // The model's own Read of the same path meanwhile (the engine's origin) is not this plugin's, and is not counted.
    expect(readsOwnRefusal(answer, asked, [{ ...hook, origin: { plugin: 'engine', tier: 'core' } }, hook])).toBe(SENTENCE('mp4'))
  })

  test("only Read's refusal of a binary file is worded so: a missing file, a size, a denial and a text are not", () => {
    expect(binaryRefusalOf({ isError: true, result: 'x', text: 'File does not exist.' })).toBeUndefined()
    expect(binaryRefusalOf({ isError: true, result: 'x', text: '<tool_use_error>File does not exist.</tool_use_error>' })).toBeUndefined()
    expect(binaryRefusalOf({ deny: `<tool_use_error>${SENTENCE('mp4')}</tool_use_error>` })).toBeUndefined()
    expect(binaryRefusalOf({ isError: false, text: `<tool_use_error>${SENTENCE('mp4')}</tool_use_error>` })).toBeUndefined()
    expect(binaryRefusalOf({ isError: true, text: SENTENCE('mp4') })).toBeUndefined()
    expect(binaryRefusalOf({ isError: true, text: `<tool_use_error>${SENTENCE('zip')}</tool_use_error>` })).toBe(SENTENCE('zip'))
    expect(binaryRefusalOf(act('auth/68').call)).toBeUndefined()
  })
})

describe('a video: the builds and the places (V18, V3)', () => {
  test('the route is on for the builds the probe proved alone, compared whole', () => {
    expect(VIDEO_ROUTE_BUILDS.map((b) => b.build)).toEqual(['2.1.337', '2.1.346', '2.1.355', '2.1.357'])
    expect(isVideoRouteBuild('2.1.337')).toBe(true)
    expect(isVideoRouteBuild('2.1.346')).toBe(true)
    expect(isVideoRouteBuild('2.1.355')).toBe(true)
    expect(isVideoRouteBuild('2.1.357')).toBe(true)
    for (const other of ['2.1.338', '2.1.33', '2.1.337-dev', ' 2.1.337', undefined, 2.1337]) expect(isVideoRouteBuild(other)).toBe(false)
  })

  test("a path is inside a directory only under it, never its own path nor a sibling that shares its prefix", () => {
    expect(isInsideOf('/w/work/a.mp4', ['/w/work'])).toBe(true)
    expect(isInsideOf('/w/work/a.mp4', ['/w/work/'])).toBe(true)
    expect(isInsideOf('/w/work/sub/a.mp4', ['/x', '/w/work'])).toBe(true)
    expect(isInsideOf('/w/work', ['/w/work'])).toBe(false)
    expect(isInsideOf('/w/workshop/a.mp4', ['/w/work'])).toBe(false)
    expect(isInsideOf('/w/a.mp4', [])).toBe(false)
  })

  test("the settings' added directories are those written absolute, as M0 read them", () => {
    expect(addedDirectoriesOf({ permissions: act('wd/1').dirs?.settingsPermissions })).toEqual(['/private/tmp/qc9-wd-dtUZmn/added'])
    expect(addedDirectoriesOf({ permissions: { additionalDirectories: ['/a', '../b', '~/c', 3, ''] } })).toEqual(['/a'])
    for (const none of [undefined, {}, { permissions: {} }, { permissions: { additionalDirectories: '/a' } }]) expect(addedDirectoriesOf(none)).toEqual([])
  })

  test("a link's resolved name is a video's only under the three names M0 saw Read refuse, as M0 wrote them", () => {
    const names = new Set(Object.values(READ_ACTS).flatMap((raw) => [...raw.matchAll(/binary \.([A-Za-z0-9]+) file/g)].map((m) => `.${m[1]}`)))
    expect([...names].sort()).toEqual([...VIDEO_NAMES].sort())
    for (const path of ['/w/a.mp4', '/w/b.mov', '/w/c.webm', '/w/d.e.mp4']) expect([path, hasVideoName(path)]).toEqual([path, true])
    for (const path of ['/w/a.txt', '/w/a.MP4', '/w/a.Mov', '/w/a.mp4.txt', '/w/.mp4', '/w/mp4', '/w/a.mp4/']) expect([path, hasVideoName(path)]).toEqual([path, false])
  })
})
