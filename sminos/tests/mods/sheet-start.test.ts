import { describe, expect, test, tier } from 'claude-code/testing'

import { ASYNC_RESULT, asyncAsks, observeAsks } from '../../hooks/mods/ask'
import type { AskNote } from '../../hooks/mods/ask'
import { DESCRIPTION, SHEET_TOOL, WITHDRAWN } from '../../hooks/mods/sheet-model'
import type { Probe } from '../../hooks/mods/sheet-model'
import { sheetView } from '../../hooks/mods/sheet'
import { ALIVE, HOME, S1, S2, SHEET_OFF, defaultStep, harness, linesOf, ok } from './sheet-harness'
import type { StepEvent, StepScript } from './sheet-harness'

tier('user')

/**
 * The starts where the choice made at the flip (C7) lost a question: a background successor of a session on today's
 * tool, a successor that never adopted resumed under MAWS's proof, and a /resume inside a running process, for which
 * the engine raises no session.start.
 */

const X = '5eed0000-0000-4000-8000-0000000000a1'
const BG = { CLAUDE_CODE_SESSION_KIND: 'bg' }
const NONE: Probe = { ...ALIVE, surface: null, surfaces: 0 }
/** X's record and its transcript beside this session's: a record is near. */
const NEAR = { [`${HOME}/sheet/${X}/state.json`]: '{}', [`/t/${X}.jsonl`]: '' }
const QUESTION = { question: 'Which port?', header: 'Port', multiSelect: false, options: [{ label: 'A', description: 'a' }, { label: 'B', description: 'b' }] }
/** The conversation a copy holds, one open async ask of today's tool in it, in the engine's two forms; `said`, a context beside it. */
const asking = (said?: string) => ({
  rows: [
    { role: 'user', text: 'Ask me.', toolUses: [] },
    { role: 'assistant', text: '', toolUses: [{ tool: SHEET_TOOL, tool_use_id: 't-open', input: { questions: [QUESTION], async: true }, text: ASYNC_RESULT }] },
  ],
  api: said === undefined ? [] : [{ role: 'system', content: `SessionStart hook additional context: ${said}` }],
})
/** The same ask as a transcript holds it. */
const legacy = [
  { type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', id: 't-open', name: SHEET_TOOL, input: { questions: [QUESTION], async: true } }] } },
  { type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: 't-open', content: ASYNC_RESULT }] } },
]
  .map((row, i) => JSON.stringify({ parentUuid: i === 0 ? null : `u${i - 1}`, uuid: `u${i}`, ...row }))
  .join('\n')

type Harness = ReturnType<typeof harness>
const choiceOf = (h: Harness) => h.kept.get('sminos.sheet') as { choice: string; session: string; runner?: string; started?: string; move?: string }
const starts = (h: Harness) => h.steps.filter((s: StepEvent) => s.event === 'start')
/** The schema the tool stands under now: the last registration's. */
const schema = (h: Harness) => Object.keys((h.registered().at(-1)?.inputSchema as { properties: Record<string, unknown> }).properties)
const today = ['questions', 'async']
const sheet = ['ask', 'withdraw']
const withdrawnBy = async (h: Harness) => ((await h.describe('AskUserQuestion', 'The built-in.')) as { description: string }).description
const band = async (h: Harness) => linesOf(await h.render('AbovePrompt', { hasSurvey: false }))

describe('a terminal resume when the probe times out', () => {
  test('a queued or pending answer still has a sheet, but a predecessor never takes it', async () => {
    for (const where of ['pending', 'queued', 'adopted', 'former', 'moved']) {
      const storage = where === 'adopted' ? X : S1
      const dir = `${HOME}/sheet/${storage}`
      const state = { session: storage, keeper: where === 'former' ? X : S1, questions: [], pending: where === 'queued' ? [] : [{ kind: 'answer' }], inbox: { offset: 0 } }
      const row = { type: 'continued-in', sessionId: S1, continuedInSessionId: S2 }
      const h = harness({
        env: SHEET_OFF,
        probes: async () => { throw new Error('timeout') },
        files: {
          [`${dir}/state.json`]: JSON.stringify(state),
          [`/t/${S1}.jsonl`]: where === 'moved' ? JSON.stringify(row) + '\n' : '',
          ...(where === 'queued' && { [`${dir}/press.jsonl`]: '{"kind":"answer"}\n' }),
          ...(where === 'adopted' && { [`${HOME}/sheet/.keepers/${S1}`]: X + '\n' }),
        },
      })
      await h.classicStart('resume')
      const starting = h.start()
      await h.settle()
      await h.elapse(3000)
      await starting
      expect(choiceOf(h).choice).toBe(['former', 'moved'].includes(where) ? 'today' : 'sheet')
      expect(h.runs().filter((r) => r.startsWith('sheet probe')).length).toBeGreaterThan(1)
      expect(h.logs().join('\n')).toContain('probe gave no answer')
    }
  })
})

describe("a session on today's tool, moved to the background with a question open", () => {
  test("its successor keeps today's tool, the question on its band, and makes no record", async () => {
    const h = harness({ env: BG, probe: ALIVE, messages: asking() })
    await h.classicStart('fork')
    await h.start()
    await h.settle()
    expect(choiceOf(h).choice).toBe('today')
    expect(schema(h)).toEqual(today)
    expect(asyncAsks().map((ask) => [ask.id, ask.status])).toEqual([['t-open', 'open']])
    expect((await band(h)).join('\n')).toContain('1 open question')
    expect(h.steps).toEqual([])
  })

  test('its later start under the sheet imports the question, once its own transcript holds it', async () => {
    const h = harness({ env: BG, probe: ALIVE, files: { [`/t/${S1}.jsonl`]: legacy } })
    await h.classicStart('resume')
    await h.start()
    await h.settle()
    expect(choiceOf(h).choice).toBe('sheet')
    expect(starts(h)[0]?.start).toMatchObject({ source: 'resume', today: { definite: true, asks: [{}] } })
  })

  test("where the conversation cannot be read, today's tool too, said in the debug log", async () => {
    const h = harness({ env: BG, probe: ALIVE })
    await h.classicStart('fork')
    await h.start()
    expect(choiceOf(h).choice).toBe('today')
    expect(h.logs().some((l) => l.startsWith("sheet: the conversation could not be read for open questions of today's tool"))).toBe(true)
  })

  test('a question a sheet took over since holds nothing back: the copy takes the sheet, also where the line naming the calls was cut', async () => {
    for (const said of ['Moved onto the sheet from the earlier question tool: q1 "Which port?" (call t-open, question 1).', 'Moved onto the sheet from the earlier question tool: q1 "Other?" (call t-other, question 1), and 3 more, q2 to q4: sminos sheet show --session x prints them.']) {
      const h = harness({ env: BG, probe: ALIVE, messages: asking(said) })
      await h.classicStart('fork')
      await h.start()
      expect(choiceOf(h).choice).toBe('sheet')
    }
  })

  test("a terminal's --fork-session is a copy: the sheet, importing nothing", async () => {
    const h = harness({ probe: ALIVE, messages: asking() })
    await h.classicStart('fork')
    await h.start()
    await h.settle()
    expect(choiceOf(h).choice).toBe('sheet')
    expect(starts(h)[0]?.start).not.toHaveProperty('today')
  })
})

describe("a successor that never adopted, resumed under MAWS's proof", () => {
  const PROOF = { MAWS_QUESTION_SHEET: `2:${S1}`, MAWS_NATIVE_TO_HUMAN: '1' }
  const move = { storage: X, keeper: X, keeperGen: 0, due: 'adopt' as const }
  const adopting: StepScript = (event, n) =>
    event.event === 'start' && event.start?.move === true
      ? ok(n, { start: { empty: null, before: ['k1'], beforeCount: 1, imported: [], adopted: { record: X, from: X, keeperGen: 1 } } }, { record: X, keeperGen: 1 })
      : ok(n, {}, event.event === 'start' ? {} : { record: X, keeperGen: 1 })
  const moveProbes = (h: Harness) => h.runs().filter((r) => r.startsWith('sheet probe') && r.includes('--move'))

  test('it looks once, without the wait, and adopts, run by MAWS', async () => {
    const h = harness({ isInteractive: false, env: PROOF, files: NEAR, probes: () => ({ ...NONE, move }), step: adopting })
    await h.classicStart('resume')
    await h.start()
    await h.settle()
    expect(moveProbes(h)).toEqual([`sheet probe --session ${S1} --cwd /work --move --transcript /t/${S1}.jsonl`])
    expect(starts(h)[0]).toMatchObject({ runner: 'maws', start: { source: 'resume', move: true } })
    expect(h.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', runner: 'maws', record: X, keeperGen: 1, move: 'none' })
    await h.elapse(120_000)
    expect(moveProbes(h)).toHaveLength(1)
  })

  test('a move that waits is asked for again by the later passes, and adopted once nothing waits; one never found is not', async () => {
    let waits: string | undefined = 'an earlier sminos daemon runs'
    const h = harness({ isInteractive: false, env: PROOF, files: NEAR, probes: () => ({ ...NONE, move: { ...move, ...(waits !== undefined && { waits }) } }), step: (event, n) => (waits === undefined ? adopting(event, n) : ok(n)) })
    await h.classicStart('resume')
    await h.start()
    await h.settle()
    expect(choiceOf(h)).toMatchObject({ choice: 'sheet', runner: 'maws', move: 'unsettled' })
    waits = undefined
    await h.elapse(5_000)
    expect(starts(h).at(-1)?.start).toMatchObject({ move: true, adoptOnly: true })
    expect(h.kept.get('sminos.sheet')).toMatchObject({ record: X, move: 'none' })
    const none = harness({ isInteractive: false, env: PROOF, files: NEAR, probes: () => NONE })
    await none.classicStart('resume')
    await none.start()
    await none.elapse(120_000)
    expect(moveProbes(none)).toHaveLength(1)
    expect(choiceOf(none).move).toBeUndefined()
  })
})

describe('a /resume inside a running process', () => {
  /** The process's first session S1, chosen by what `first` says; then what the probe says of S2. */
  async function resumeInside(first: Probe, second: Probe, over: Parameters<typeof harness>[0] = {}) {
    const notes: AskNote[] = []
    const h = harness({ probes: (argv) => (argv.includes(S2) ? second : first), ...over, files: { [`${HOME}/sheet/${S2}/state.json`]: '{}', ...over.files } })
    observeAsks((note) => notes.push(note))
    await h.classicStart('startup')
    await h.start()
    await h.settle()
    const before = choiceOf(h).choice
    await h.sessionEnd('resume')
    await h.classicStart('resume', S2)
    await h.settle()
    return { h, before, notes }
  }
  const predecessor: Probe = { ...ALIVE, role: 'predecessor', storage: S2, keeper: X }
  const queued: Probe = { ...NONE, record: true, role: 'keeper', storage: S2, open: 1, queued: 1 }

  test("a process on the sheet that resumes a predecessor takes today's tool in place: registered, the built-in's words back, its questions asked and shown there; nothing is ordered for the sheet that another keeps", async () => {
    const { h, before } = await resumeInside(ALIVE, predecessor)
    expect(before).toBe('sheet')
    expect(choiceOf(h)).toMatchObject({ choice: 'today', session: S2 })
    expect(choiceOf(h).started).toBeUndefined()
    expect(schema(h)).toEqual(today)
    expect(h.calls.filter((c) => c.op === 'ui.invalidate').map((c) => c.args)).toContain('tool.describe')
    expect(await withdrawnBy(h)).toContain('takes this tool')
    expect(((await h.describe(SHEET_TOOL, 'x')) as { description: string }).description).toContain('The built-in.')
    const asked = await h.call(SHEET_TOOL, { questions: [QUESTION] })
    expect(asked.result.result).toBe(ASYNC_RESULT)
    expect((await band(h)).join('\n')).toContain('1 open question')
    await h.tick()
    expect(h.steps.filter((s) => s.session === S2)).toEqual([])
  })

  test("a process on today's tool that resumes a session whose sheet holds a queued answer takes the sheet in place, its start ordered, the answer delivered; the session before's asks are let go", async () => {
    const text = '[sheet v1] The human answered questions on your sheet.\n<sheet-delivery>{"v":1,"keys":["k1"],"answered":[{"id":"q1","revision":1,"picks":[],"text":"yes","images":[]}],"dismissed":[]}</sheet-delivery>'
    const pending = [{ key: 'k1', id: 'q1', kind: 'answer' as const, recipient: 'main' as const, taken: false, acrossStop: false }]
    const step: StepScript = (event, n) => (event.session === S2 ? ok(n, {}, { pending, pendingCount: 1, ready: [{ recipient: 'main', keys: ['k1'], text, wakes: true, more: false }] }) : defaultStep(event, n))
    const { h, before, notes } = await resumeInside(NONE, queued, { step, messages: { rows: [], api: [] } })
    expect(before).toBe('today')
    expect(choiceOf(h)).toMatchObject({ choice: 'sheet', runner: 'terminal', session: S2, started: S2 })
    expect(schema(h)).toEqual(sheet)
    expect(await h.describe(SHEET_TOOL, 'x')).toEqual({ description: DESCRIPTION, isDeferred: false })
    expect(await withdrawnBy(h)).toBe(WITHDRAWN)
    expect(starts(h).map((s) => [s.session, s.start?.source])).toEqual([[S2, 'resume']])
    await h.hop()
    expect(h.submits.join('\n')).toContain('"keys":["k1"]')
    expect(sheetView()?.pendingCount).toBe(1)
    expect(notes).toEqual([])
    expect(asyncAsks()).toEqual([])
  })

  test("the asks open in the session left behind are forgotten as at any session change, and none is written over the sheet's snapshot", async () => {
    const h = harness({ probes: (argv) => (argv.includes(S2) ? queued : NONE), files: { [`${HOME}/sheet/${S2}/state.json`]: '{}' } })
    const notes: AskNote[] = []
    observeAsks((note) => notes.push(note))
    await h.start()
    await h.classicStart('startup')
    const { id } = await h.call(SHEET_TOOL, { questions: [QUESTION] })
    await h.classicStart('resume', S2)
    await h.settle()
    expect(notes.at(-1)).toEqual({ kind: 'forgotten', ids: [id] })
    await h.turnStart('t1')
    await h.settle()
    expect(h.kept.get('sminos.ask')).toMatchObject({ asks: [], sheet: { open: [] } })
  })

  test("a successor that never adopted looks once and adopts, as at a launch; a session with nothing of the sheet's is chosen for as at a launch too, its asks imported", async () => {
    const { h } = await resumeInside(NONE, { ...NONE, move: { storage: X, keeper: X, keeperGen: 0, due: 'adopt' } }, {
      files: NEAR,
      step: (event, n) => (event.event === 'start' && event.start?.move === true ? ok(n, { start: { empty: null, before: [], beforeCount: 0, imported: [], adopted: { record: X, from: X, keeperGen: 1 } } }, { record: X, keeperGen: 1 }) : defaultStep(event, n)),
    })
    expect(h.runs().filter((r) => r.includes('--move'))).toEqual([`sheet probe --session ${S2} --cwd /work --move --transcript /t/${S2}.jsonl`])
    expect(h.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', session: S2, record: X, keeperGen: 1 })
    let isUp = false
    const later = harness({ probes: () => (isUp ? ALIVE : NONE), files: { [`/t/${S2}.jsonl`]: legacy } })
    await later.start()
    await later.classicStart('startup')
    isUp = true
    await later.classicStart('resume', S2)
    await later.settle()
    expect(starts(later)[0]).toMatchObject({ session: S2, start: { source: 'resume', today: { definite: true, asks: [{}] } } })
  })

  test('there and back: each session its own tool, one timer, the sheet left drained no more', async () => {
    const h = harness({ probes: (argv) => (argv.includes(S2) ? predecessor : { ...ALIVE, record: true, open: 1 }), files: { [`${HOME}/sheet/${S2}/state.json`]: '{}', [`${HOME}/sheet/${S1}/state.json`]: '{}' } })
    await h.start()
    await h.classicStart('startup')
    await h.classicStart('resume', S2)
    await h.settle()
    const ordered = h.steps.length
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n')
    await h.tick()
    expect(h.steps).toHaveLength(ordered)
    expect(schema(h)).toEqual(today)
    await h.classicStart('resume', S1)
    await h.settle()
    expect(choiceOf(h)).toMatchObject({ choice: 'sheet', session: S1, started: S1 })
    expect(schema(h)).toEqual(sheet)
    expect(await withdrawnBy(h)).toBe(WITHDRAWN)
    expect(h.timers).toHaveLength(1)
  })

  test("a pass still asking for the session left acts on nothing for it: no evidence that it chose today's tool is written, and the resumed session's own pass is not joined to it", async () => {
    const move = { storage: X, keeper: X, keeperGen: 0, due: 'adopt' as const }
    let release: () => void = () => {}
    let isHeld = false
    const fallback = { ...move, due: 'fallback' as const, why: 'today' as const, seam: { record: X, keeperGen: 0, transcript: `/t/${X}.jsonl`, end: 0, keys: [], readAt: '2026-11-24T10:00:30.000Z' } }
    const h = harness({
      env: BG,
      files: NEAR,
      probes: async (argv) => {
        if (argv.includes(S2)) return { ...NONE, move: fallback }
        if (!argv.includes('--wait')) {
          isHeld = true
          await new Promise<void>((r) => (release = r))
          return { ...ALIVE, move }
        }
        return { ...ALIVE, move: { ...move, waits: 'an earlier sminos daemon runs' } }
      },
      step: (event, n) => (event.event === 'fallback' ? JSON.stringify({ ok: true, fallback: { record: X, why: 'today', withdrew: [], notDelivered: [] } }) : defaultStep(event, n)),
    })
    await h.classicStart('fork')
    await h.start()
    await h.settle()
    expect(choiceOf(h)).toMatchObject({ choice: 'sheet', move: 'unsettled' })
    await h.elapse(5_000)
    expect(isHeld).toBe(true)
    await h.classicStart('resume', S2)
    await h.settle()
    expect(choiceOf(h)).toMatchObject({ choice: 'today', session: S2 })
    expect(h.steps.filter((s) => s.event === 'fallback').map((s) => s.session)).toEqual([S2])
    release()
    await h.settle()
    expect(h.files.has(`${HOME}/sheet/.today/${S1}`)).toBe(false)
    expect(h.steps.filter((s) => s.event === 'fallback')).toHaveLength(1)
  })

  test("under today's tool a /clear or a /branch moves the session kept, so a /resume back to the first is chosen for again", async () => {
    for (const source of ['clear', 'fork']) {
      let holds = false
      const h = harness({ probes: () => (holds ? { ...NONE, record: true, role: 'keeper', storage: S1, open: 1 } : NONE), files: { [`${HOME}/sheet/${S1}/state.json`]: '{}' } })
      await h.start()
      await h.classicStart('startup')
      await h.classicStart(source, S2)
      expect(choiceOf(h)).toMatchObject({ choice: 'today', session: S2 })
      // The first session ran under the sheet elsewhere meanwhile, and left a question open.
      holds = true
      await h.classicStart('resume', S1)
      await h.settle()
      expect(choiceOf(h)).toMatchObject({ choice: 'sheet', session: S1, started: S1 })
    }
  })

  test('a reload after it keeps the choice made for the session resumed', async () => {
    const { h } = await resumeInside(ALIVE, predecessor)
    const reloaded = harness({ session: S2, kept: h.kept, probe: ALIVE, files: { [`${HOME}/sheet/${S2}/state.json`]: '{}' } })
    await reloaded.start()
    expect(choiceOf(reloaded)).toMatchObject({ choice: 'today', session: S2 })
    expect(schema(reloaded)).toEqual(today)
    expect(reloaded.runs().filter((r) => r.startsWith('sheet probe'))).toEqual([])
  })

  test("a /clear, a /branch and the session's own SessionStart again keep the process's choice; so does a process MAWS runs, or one with no question tool of the plugin's", async () => {
    for (const source of ['clear', 'fork']) {
      const h = harness({ env: SHEET_OFF, probe: ALIVE })
      await h.start()
      await h.classicStart('startup')
      await h.classicStart(source, S2)
      expect(choiceOf(h).choice).toBe('today')
      expect(h.runs().filter((r) => r.startsWith('sheet probe'))).toEqual([])
    }
    let isUp = true
    const same = harness({ probes: () => (isUp ? ALIVE : NONE) })
    await same.start()
    await same.classicStart('startup')
    isUp = false
    await same.classicStart('resume')
    expect(choiceOf(same).choice).toBe('sheet')
    const maws = harness({ isInteractive: false, env: { MAWS_QUESTION_SHEET: `2:${S1}` }, probe: NONE })
    await maws.start()
    await maws.classicStart('startup')
    await maws.classicStart('resume', S2)
    expect(choiceOf(maws)).toMatchObject({ choice: 'sheet', runner: 'maws' })
    const none = harness({ isInteractive: false, probe: ALIVE })
    await none.start()
    await none.classicStart('resume', S2)
    expect(choiceOf(none).choice).toBe('none')
    expect(none.registered()).toEqual([])
  })
})
