import { describe, expect, test, tier } from 'claude-code/testing'

import { ASYNC_RESULT, asyncAsks, rebuildAsks } from '../../hooks/mods/ask'
import { SHEET_TOOL, fromSheet, fromToday, onSheetResult, validateCall } from '../../hooks/mods/sheet-model'
import { ALIVE, SHEET_OFF, defaultStep, harness, linesOf, ok } from './sheet-harness'
import type { StepEvent, StepScript } from './sheet-harness'

tier('user')

/**
 * The tool answers a call in either of its two forms: a resumed conversation is offered the schema it recorded, so
 * the model may call in the form of the tool that does not serve now.
 */

const PORT = {
  question: 'Which port?',
  header: 'Port',
  multiSelect: false,
  options: [
    { label: '80', description: 'The usual one.', preview: 'listen 80' },
    { label: '8080', description: 'Needs no root.' },
  ],
}
const PARTS = { question: 'Which parts?', header: 'Parts', multiSelect: true, options: [{ label: 'A', description: 'a' }, { label: 'B', description: 'b' }] }

type Harness = ReturnType<typeof harness>
type Answer = { result?: string; deny?: string }
const answerOf = async (h: Harness, input: Record<string, unknown>): Promise<Answer> => (await h.call(SHEET_TOOL, input)).result as Answer
const row = (input: unknown, output: unknown, id = 'toolu_1') => ({ tool: SHEET_TOOL, tool_use_id: id, input, output, isRunning: false, isErrored: false, isInterrupted: false })

/** A session on the sheet whose step answers a call with `result`. */
async function onSheet(result = 'Added q1.') {
  const step: StepScript = (event: StepEvent, n) => (event.event === 'call' ? ok(n, { result }) : defaultStep(event, n))
  const h = harness({ probe: ALIVE, step })
  await h.ready()
  const entries = () => [...h.files].filter(([path]) => /\/entry-\d+\.json$/.test(path)).map(([, text]) => JSON.parse(text as string) as unknown)
  return { h, entries }
}
async function onToday() {
  const h = harness({ env: SHEET_OFF })
  await h.ready()
  return h
}

describe("the sheet serves, the call is in today's form", () => {
  test('each question is an entry, with its header, options, previews and multiSelect; the result is the sheet\'s, then where the questions went', async () => {
    const { h, entries } = await onSheet('Added q1, q2.')
    const { result } = await answerOf(h, { questions: [PORT, PARTS], async: true })
    expect(entries()).toEqual([
      { question: 'Which port?', header: 'Port', options: PORT.options },
      { question: 'Which parts?', header: 'Parts', options: PARTS.options, multiSelect: true },
    ])
    const lines = (result ?? '').split('\n')
    expect(lines[0]).toBe('Added q1, q2.')
    expect(lines).toHaveLength(2)
    expect(lines[1]).toContain('question sheet')
    expect(lines[1]).toContain('returned at once')
    expect(lines[1]).toContain('later message')
    expect(lines[1]).not.toContain('did not wait')
  })

  test('a call that asked to wait is told it did not; a call the sheet did nothing for has the sheet\'s result alone', async () => {
    const { h } = await onSheet()
    expect((await answerOf(h, { questions: [PORT], async: false })).result).toContain('did not wait')
    const nothing = 'Nothing done.\nNot done: entry 1, the sheet holds 500 open questions.'
    expect((await answerOf((await onSheet(nothing)).h, { questions: [PORT] })).result).toBe(nothing)
  })

  test('what is past a field\'s limit on the sheet goes whole into the card\'s context; what has no room there either is named', () => {
    const long = 'd'.repeat(600)
    const { call, unplaced } = fromToday([{ ...PORT, options: [{ label: '80', description: long }, { label: '8080', description: '' }] }])
    expect(validateCall(call)).toBeUndefined()
    expect(call.ask?.[0]?.options?.[0]?.description).toHaveLength(500)
    expect(call.ask?.[0]?.context).toContain(long)
    expect(call.ask?.[0]?.options?.[1]).toEqual({ label: '8080' })
    expect(unplaced).toEqual([])
    const both = fromToday([
      { ...PARTS, options: [{ label: 'A', description: 'a', preview: 'small' }, { label: 'B', description: 'b', preview: 'p'.repeat(9000) }] },
      { ...PORT, question: 'q'.repeat(9000), header: 'h'.repeat(70), options: [{ label: 'L'.repeat(300), description: '' }, { label: 'x', description: '', preview: 'p'.repeat(9000) }] },
    ])
    expect(validateCall(both.call)).toBeUndefined()
    expect(both.call.ask?.[0]?.options?.every((o) => o.preview === undefined)).toBe(true)
    expect(both.call.ask?.[0]?.context).toContain('small')
    expect(both.unplaced).toEqual(['the preview of "B" (entry 1)', 'the end of the question (entry 2)', 'the end of the preview of "x" (entry 2)'])
  })

  test("what the sheet left out is named in the call's result", async () => {
    const { h } = await onSheet()
    const { result } = await answerOf(h, { questions: [{ ...PORT, question: 'q'.repeat(9000) }] })
    expect(result?.split('\n').at(-1)).toBe('Not carried onto the sheet: the end of the question (entry 1).')
    const unknown = 'Outcome not known yet.\nThe sheet did not answer.'
    expect(onSheetResult(unknown, false, [])).toBe(unknown)
    expect(onSheetResult(unknown, false, ['the end of the question (entry 1)'])).toBe(`${unknown}\nIf the sheet took them, not carried onto it: the end of the question (entry 1).`)
  })

  test("a call with parts of both forms, or whole in neither, is denied in the sheet's words and orders nothing", async () => {
    const { h } = await onSheet()
    for (const input of [{ questions: [PORT], ask: [{ question: 'x' }] }, { questions: [PORT], withdraw: ['q1'] }, { questions: [{ ...PORT, options: [PORT.options[0]] }] }, { questions: [PORT], other: 1 }, { questions: [{ ...PORT, id: 'q3' }] }, { questions: [{ ...PORT, context: 'x', references: [{ path: 'a' }] }] }, { questions: [{ ...PORT, options: [{ ...PORT.options[0], recommended: true }, PORT.options[1]] }] }]) {
      expect((await answerOf(h, input)).deny).toContain('An unexpected parameter `questions` was provided')
    }
    expect(h.steps.filter((s) => s.event === 'call')).toEqual([])
  })

  test("its row is the sheet's: a line a question, whichever form the stored input has; its result block stands aside", async () => {
    const { h } = await onSheet()
    const drawn = await h.render('ToolUse', row({ questions: [PORT, PARTS] }, 'Added q1, q2.\nThis session…'))
    expect(linesOf(drawn)).toEqual(['⏺ ', 'Asked 2 questions', '  ⎿  ', 'q1 Port — Which port?', 'q2 Parts — Which parts?'])
    expect(linesOf(await h.render('ToolResult', { tool: SHEET_TOOL, tool_use_id: 'toolu_1', output: 'Added q1, q2.', isErrored: false }))).toEqual([])
  })
})

describe("a call of today's form refused or cut", () => {
  test("its row names what it asked, not its raw input, over the engine's own result; ctrl+o is the engine's", async () => {
    const h = await onToday()
    const input = { questions: [PORT, PARTS] }
    const asked = ['  ⎿  ', 'Port — Which port?', 'Parts — Which parts?']
    const refused = { isErrored: true, output: 'InputValidationError: …' }
    expect(linesOf(await h.render('ToolUse', { ...row(input, undefined), ...refused }))).toEqual(['⏺ ', 'Claude could not ask', ...asked])
    expect(linesOf(await h.render('ToolUse', { ...row(input, undefined), isInterrupted: true }))).toEqual(['⏺ ', "Claude's questions, interrupted", ...asked])
    expect(linesOf(await h.render('ToolUse', { ...row({ questions: [], withdraw: ['q1'] }, undefined), ...refused }))).toEqual(['⏺ ', 'Claude could not ask'])
    expect(await h.render('ToolUse', { ...row(input, undefined), ...refused, isExpanded: true })).toBe('beneath')
    expect(await h.render('ToolResult', { tool: SHEET_TOOL, tool_use_id: 'toolu_1', ...refused })).toBe('beneath')
  })
})

describe("today's tool serves, the call is in the sheet's form", () => {
  const ENTRY = {
    question: 'Which port?',
    context: 'Two are free.',
    references: [{ path: 'conf/a.ini' }, { path: '/etc/b', lines: [3, 9] as [number, number] }],
    options: [{ label: '80', description: 'The usual one.', recommended: true }, { label: '8080', preview: 'listen 8080' }],
  }
  const TEXT = 'Two are free.\n\nFiles: conf/a.ini, /etc/b (lines 3 to 9)\n\nWhich port?'

  test('its questions are asked, context and files above the question, the recommended option marked; the result says they stand on no sheet', async () => {
    const h = await onToday()
    const { result } = await answerOf(h, { ask: [ENTRY, { question: 'Which parts?', header: 'Parts', multiSelect: true, options: [{ label: 'A' }, { label: 'B' }] }] })
    expect(asyncAsks()).toMatchObject([
      {
        status: 'open',
        questions: [
          { question: TEXT, header: 'Question', multiSelect: false, options: [{ label: '80 (Recommended)', description: 'The usual one.' }, { label: '8080', description: '', preview: 'listen 8080' }] },
          { question: 'Which parts?', header: 'Parts', multiSelect: true, options: [{ label: 'A', description: '' }, { label: 'B', description: '' }] },
        ],
      },
    ])
    expect(result?.startsWith(`${ASYNC_RESULT}\n`)).toBe(true)
    expect(result?.split('\n')).toHaveLength(2)
    expect(result).toContain('no question sheet')
  })

  test('what cannot be asked or shown here is named: a question with too few or too many options, a fifth one, one asked twice, a page as a preview, a revise and a withdrawal', async () => {
    const h = await onToday()
    const two = [{ label: 'A' }, { label: 'B' }]
    const { result } = await answerOf(h, {
      ask: [
        { question: 'In words?' },
        { question: 'One?', options: [{ label: 'A', preview: '<p>x</p>', previewFormat: 'html' }, { label: 'B' }] },
        { question: 'One?', options: two },
        { question: 'Five?', options: [...two, { label: 'C' }, { label: 'D' }, { label: 'E' }] },
        { id: 'q3', question: 'Changed?', options: two },
        { question: '2?', options: two },
        { question: '3?', options: two },
        { question: '4?', options: two },
        { question: '5?', options: two },
      ],
      withdraw: ['q4'],
    })
    expect(asyncAsks()[0]?.questions.map((q) => q.question)).toEqual(['One?', '2?', '3?', '4?'])
    expect(asyncAsks()[0]?.questions[0]?.options[0]).toEqual({ label: 'A', description: '' })
    for (const named of ['entry 1, it has no options', 'entry 3, it is asked twice', 'entry 4, it has 5 options', 'entry 9, a call asks at most 4 questions here', 'the HTML preview of "A" (entry 2)', 'q3 and q4 stand as they were']) {
      expect(result).toContain(named)
    }
    // Its row in a process that does not know the ask (a resume's): the questions it asked, none it refused.
    const drawn = linesOf(await h.render('ToolUse', row({ ask: [{ question: 'In words?' }, { question: 'One?', options: two }], withdraw: ['q4'] }, result, 'toolu_unknown')))
    expect(drawn).toEqual(['⏺ ', 'Claude asked', '  ⎿  ', 'Question — One?'])
  })

  test('a call that only revises or withdraws, or whose questions all cannot be asked, asks nothing and says so', async () => {
    const h = await onToday()
    for (const input of [{ withdraw: ['q4'] }, { ask: [{ id: 'q4', question: 'x' }] }, { ask: [{ question: 'In words?' }] }]) {
      const { result } = await answerOf(h, input)
      expect(result?.startsWith('Nothing asked.\n')).toBe(true)
    }
    expect(asyncAsks()).toEqual([])
  })

  test("a call with parts of both forms, or whole in neither, is denied in today's words; a subagent's is refused as before", async () => {
    const h = await onToday()
    expect((await answerOf(h, { ask: [ENTRY], questions: [PORT] })).deny).toContain('An unexpected parameter `ask` was provided')
    expect((await answerOf(h, { ask: [{ header: 'x' }] })).deny).toContain('The required parameter `questions` is missing')
    expect(asyncAsks()).toEqual([])
  })

  test('its open ask is read back from the transcript as it was asked, and its row stands with its buttons', async () => {
    const h = await onToday()
    const input = { ask: [ENTRY, { question: 'In words?' }], withdraw: ['q4'] }
    const { id, result } = (await h.call(SHEET_TOOL, input)) as { id: string; result: Answer }
    const lines = [
      { type: 'assistant', message: { content: [{ type: 'tool_use', id, name: SHEET_TOOL, input }] } },
      { type: 'user', message: { content: [{ type: 'tool_result', tool_use_id: id, content: result.result }] } },
    ].map((r) => JSON.stringify(r))
    expect(rebuildAsks(lines)).toEqual(asyncAsks() as never)
    expect(rebuildAsks([lines[0] as string, (lines[1] as string).replace(ASYNC_RESULT, 'Added q1.')])).toEqual([])
    const drawn = linesOf(await h.render('ToolUse', row(input, result.result, id))).join('\n')
    expect(drawn).toContain('Claude asked')
    expect(drawn).toContain('· Question — Which port?')
    expect(drawn).not.toContain('Two are free.')
  })

  test('the questions a call holds are the same at each reading of it', () => {
    expect(fromSheet({ ask: [ENTRY] })).toEqual(fromSheet(JSON.parse(JSON.stringify({ ask: [ENTRY] }))))
  })
})
