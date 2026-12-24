import { describe, expect, test, tier } from 'claude-code/testing'

import { ASYNC_RESULT, asyncAsks, observeAsks } from '../../hooks/mods/ask'
import type { AskNote } from '../../hooks/mods/ask'
import { DESCRIPTION, INPUT_SCHEMA, NOT_KNOWN, SHEET_TOOL, WITHDRAWN } from '../../hooks/mods/sheet-model'
import { TICK_MS, sheetNotices, sheetNudge, sheetView } from '../../hooks/mods/sheet'
import { ALIVE, ENGINE_PID, HOME, MODEL, S1, S2, SHEET_OFF, SHEET_ON, W1, W2, defaultStep, gated, harness, linesOf, ok, sheetOn, view } from './sheet-harness'
import type { StepEvent, StepScript } from './sheet-harness'

tier('user')

describe('the start choice, at session.start (I8)', () => {
  test('the setting on and a surface alive: the tool under the sheet\'s description and schema, the ask registering nothing', async () => {
    const h = sheetOn()
    await h.start()
    expect(h.registered()).toEqual([{ name: 'AskUserQuestion', description: DESCRIPTION, inputSchema: INPUT_SCHEMA }])
    expect(h.kept.get('sminos.sheet')).toEqual({ shape: 1, choice: 'sheet', runner: 'terminal', session: S1 })
    expect(h.kept.get('sminos.ask')).toBeUndefined()
    expect(h.timers).toHaveLength(1)
  })

  test("the setting off, no surface, or SSH with a local one only: today's tool, as the ask registers it", async () => {
    for (const h of [harness({ env: SHEET_OFF, probe: ALIVE }), sheetOn({ probe: { ...ALIVE, surface: null, surfaces: 0 } }), sheetOn({ env: { SSH_CONNECTION: '1 2 3 4' }, probe: { ...ALIVE, surface: null } })]) {
      await h.start()
      expect(h.registered().map((r) => (r.inputSchema as { required: string[] }).required)).toEqual([['questions']])
      expect((h.kept.get('sminos.sheet') as { choice: string }).choice).toBe('today')
      expect(h.timers).toHaveLength(0)
    }
    const remote = sheetOn({ env: { SSH_CONNECTION: '1 2 3 4' }, probe: { ...ALIVE, surface: null } })
    await remote.start()
    expect(remote.runs()).toEqual([`sheet probe --session ${S1} --remote --cwd /work`])
  })

  test("the probe and every step carry the session's directory, and the launch id the engine's environment holds (C6.4's R10)", async () => {
    const launch = '0123456789abcdef0123456789abcdef'
    const h = sheetOn({ env: { SMINOS_LAUNCH: launch } })
    await h.ready()
    expect(h.runs()[0]).toBe(`sheet probe --session ${S1} --cwd /work --launch ${launch}`)
    expect(h.steps.length).toBeGreaterThan(0)
    for (const event of h.steps) expect(event).toMatchObject({ cwd: '/work', launch })
    // A value that is no launch id is left out of both, so no step is refused for it.
    const odd = sheetOn({ env: { SMINOS_LAUNCH: 'not-a-launch' } })
    await odd.ready()
    expect(odd.runs()[0]).toBe(`sheet probe --session ${S1} --cwd /work`)
    for (const event of odd.steps) expect(event.launch).toBeUndefined()
  })

  test('with the setting off and no record, the choice runs no process', async () => {
    const h = harness({ env: SHEET_OFF, probe: ALIVE })
    await h.start()
    expect(h.runs()).toEqual([])
  })

  test("C7: with no setting given, a surface alive is the sheet; with none alive, today's tool after the one probe", async () => {
    const h = harness({ probe: ALIVE })
    await h.start()
    expect(h.kept.get('sminos.sheet')).toEqual({ shape: 1, choice: 'sheet', runner: 'terminal', session: S1 })
    expect(h.registered().map((r) => r.inputSchema)).toEqual([INPUT_SCHEMA])
    const none = harness()
    await none.start()
    expect((none.kept.get('sminos.sheet') as { choice: string }).choice).toBe('today')
    expect(none.runs()).toEqual([`sheet probe --session ${S1} --cwd /work`])
    expect(none.logs()).toContain('sheet: today: no surface is alive')
  })

  test('a sheet with a question open: the sheet, the setting off', async () => {
    const h = harness({ env: SHEET_OFF, record: true, probe: { ...ALIVE, surface: null, surfaces: 0, record: true, open: 2 } })
    await h.start()
    expect(h.registered().map((r) => r.inputSchema)).toEqual([INPUT_SCHEMA])
  })

  test("not interactive, an internal session, MAWS serving its own ask: none, and the sheet's hooks pass on", async () => {
    for (const h of [sheetOn({ isInteractive: false }), sheetOn({ env: { SMNS_INTERNAL: '1' } }), sheetOn({ env: { MAWS_NATIVE_TO_HUMAN: '1' } })]) {
      await h.start()
      expect((h.kept.get('sminos.sheet') as { choice: string }).choice).toBe('none')
      expect(h.registered().filter((r) => r.inputSchema === INPUT_SCHEMA)).toEqual([])
    }
  })

  test("MAWS's proof: its variable naming the form and this session is the sheet run by MAWS; a nested claude -p with another's id, and the published plugin's form, are not, said in the debug log", async () => {
    const maws = harness({ env: { MAWS_QUESTION_SHEET: `2:${S1}`, MAWS_NATIVE_TO_HUMAN: '1' }, isInteractive: false })
    await maws.start(false)
    expect(maws.kept.get('sminos.sheet')).toEqual({ shape: 1, choice: 'sheet', runner: 'maws', session: S1 })
    expect(maws.registered().map((r) => r.inputSchema)).toEqual([INPUT_SCHEMA])
    const nested = harness({ env: { MAWS_QUESTION_SHEET: `2:${S2}`, MAWS_NATIVE_TO_HUMAN: '1' }, isInteractive: false })
    await nested.start(false)
    expect(nested.registered()).toEqual([])
    expect(nested.logs()).toContain(`sheet: MAWS_QUESTION_SHEET names another session (${S2}, not ${S1}): not taken as MAWS's proof`)
    const bare = harness({ env: { MAWS_QUESTION_SHEET: S1, MAWS_NATIVE_TO_HUMAN: '1' }, isInteractive: false })
    await bare.start(false)
    expect(bare.registered()).toEqual([])
    expect(bare.logs()).toContain(`sheet: MAWS_QUESTION_SHEET names no form (${S1}): not taken as MAWS's proof`)
  })

  test('the choice is kept across a reload, whatever the setting says then; a kept ask snapshot with no choice kept is today', async () => {
    const first = sheetOn()
    await first.ready()
    const reloaded = harness({ env: SHEET_OFF, kept: first.kept, probe: { ...ALIVE, surface: null } })
    await reloaded.start()
    expect(reloaded.registered().map((r) => r.inputSchema)).toEqual([INPUT_SCHEMA])
    // The reload drains for a view (E13), its start having answered before.
    await reloaded.settle()
    expect(reloaded.steps.map((s) => s.event)).toEqual(['drain'])
    const older = sheetOn({ kept: new Map([['sminos.ask', { shape: 2, asks: [], undelivered: [], isTurnRunning: false, isDialogUp: false, answered: 0 }]]) })
    await older.start()
    expect((older.kept.get('sminos.sheet') as { choice: string }).choice).toBe('today')
    expect(older.runs()).toEqual([])
  })

  test("a launch's SessionStart that comes while session.start still chooses (a terminal's, 2.1.331) is ordered once the choice is the sheet", async () => {
    const h = sheetOn()
    let release: () => void = () => {}
    const engine = h.engine as unknown as { process: { run: (argv: string[], init?: unknown) => Promise<unknown> } }
    const run = engine.process.run
    // The probe waits, as the choice's process call does, while the engine runs the SessionStart.
    engine.process.run = async (argv, init) => (argv[2] === 'probe' ? (await new Promise<void>((r) => (release = r)), run(argv, init)) : run(argv, init))
    const starting = h.start()
    await h.settle()
    // The ask's SessionStart waits for the choice, as the sheet's orders nothing yet.
    const classic = h.classicStart('startup')
    await h.settle()
    expect(h.steps).toEqual([])
    release()
    await starting
    await classic
    await h.settle()
    expect(h.steps).toHaveLength(1)
    expect(h.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup', floor: 0 } })
    expect(h.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', started: S1 })
  })

  test("a SessionStart that came early is dropped when the choice is not the sheet", async () => {
    const h = harness({ env: SHEET_OFF, probe: ALIVE })
    await h.classicStart('startup')
    await h.start()
    await h.settle()
    expect(h.steps).toEqual([])
  })

  test('a reload before the start answered orders that start, under its nonce', async () => {
    const first = sheetOn({ step: () => Promise.reject(new Error('the command did not start')) })
    await first.start()
    await first.classicStart('resume')
    const nonce = (first.kept.get('sminos.sheet') as { starting: { nonce: string } }).starting.nonce
    const reloaded = harness({ kept: first.kept })
    await reloaded.start()
    await reloaded.settle()
    expect(reloaded.steps[0]).toMatchObject({ event: 'start', start: { source: 'resume', nonce } })
    expect((reloaded.kept.get('sminos.sheet') as { started?: string }).started).toBe(S1)
  })

  test("a reload that finds the process in another session: the start owed for the one before, or being made ready for it, is not carried over, nor ordered for the session it is in now", async () => {
    for (const owed of [{ starting: { nonce: 'n1', source: 'resume', transcript: `/t/${S1}.jsonl` } }, { preparing: { nonce: 'n1', source: 'resume', transcript: `/t/${S1}.jsonl` } }]) {
      const kept = new Map<string, unknown>([['sminos.sheet', { shape: 1, choice: 'sheet', runner: 'terminal', session: S1, ...owed }]])
      const reloaded = harness({ kept, session: S2, probe: ALIVE })
      await reloaded.start()
      await reloaded.settle()
      await reloaded.tick()
      expect(reloaded.steps).toEqual([])
      expect(reloaded.writes()).toEqual([])
      const now = reloaded.kept.get('sminos.sheet') as Record<string, unknown>
      expect(now).toMatchObject({ choice: 'sheet', session: S2 })
      expect(now).not.toHaveProperty('starting')
      expect(now).not.toHaveProperty('preparing')
    }
  })
})

describe('a spare the background host starts ahead of use (doperpowers#710)', () => {
  /** The engine's own mark of a spare, as 2.1.335 sets and reads it: a background session whose source is `spare`. */
  const SPARE = { CLAUDE_CODE_SESSION_KIND: 'bg', CLAUDE_BG_SOURCE: 'spare' }

  test('it chooses the sheet as any session does, but orders no start, so it makes no record, while it is not used', async () => {
    const h = sheetOn({ env: SPARE })
    await h.ready()
    await h.tick()
    expect(h.registered()).toEqual([{ name: 'AskUserQuestion', description: DESCRIPTION, inputSchema: INPUT_SCHEMA }])
    expect(h.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', session: S1 })
    expect(h.steps).toEqual([])
    expect(h.writes()).toEqual([])
    expect(h.logs()).toContain(`sheet: a spare the background host started ahead of use (${S1.slice(0, 8)}): its sheet starts when it is used`)
  })

  test("its first prompt, or a main turn's start, is its use: the start is ordered then, as a new session's", async () => {
    const prompted = sheetOn({ env: SPARE })
    await prompted.ready()
    await prompted.prompt('a task for the spare')
    await prompted.settle()
    expect(prompted.steps).toHaveLength(1)
    expect(prompted.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup', floor: 0 } })
    expect(prompted.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', started: S1 })
    const turned = sheetOn({ env: SPARE })
    await turned.ready()
    await turned.turnStart('t1')
    await turned.settle()
    expect(turned.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup' } })
  })

  test("a call that comes while the start its use ordered is still running waits for it, rather than being told to call again", async () => {
    const g = gated(['start'])
    const h = sheetOn({ env: SPARE, step: g.script })
    await h.ready()
    await h.prompt('a task for the spare')
    await h.settle()
    const asking = h.ask({ ask: [{ question: 'Which?' }] })
    await h.settle()
    expect(g.waiting.map((w) => w.event.event)).toEqual(['start'])
    g.waiting[0]?.release()
    expect((await asking).result).toEqual({ result: 'Added q1.' })
    expect(h.steps.map((s) => s.event).slice(0, 2)).toEqual(['start', 'call'])
  })

  test('a module reloaded in a spare keeps its place: an unused one still orders nothing; a used one orders the start it owes, under its nonce, though the mark still says spare', async () => {
    const unusedFirst = sheetOn({ env: SPARE })
    await unusedFirst.ready()
    const unused = harness({ env: SPARE, kept: new Map(unusedFirst.kept) })
    await unused.start()
    await unused.tick()
    expect(unused.steps).toEqual([])
    const usedFirst = sheetOn({ env: SPARE, step: () => Promise.reject(new Error('the command did not start')) })
    await usedFirst.ready()
    await usedFirst.prompt('a task for the spare')
    await usedFirst.settle()
    const nonce = (usedFirst.kept.get('sminos.sheet') as { starting: { nonce: string } }).starting.nonce
    const used = harness({ env: SPARE, kept: new Map(usedFirst.kept) })
    await used.start()
    await used.settle()
    expect(used.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup', nonce } })
  })

  test("only the spare's own first start waits for its use: a fork, a resume, or a start of another session id starts at once", async () => {
    for (const source of ['resume', 'fork']) {
      const h = sheetOn({ env: SPARE })
      await h.ready(source)
      await h.settle()
      expect(h.steps[0]).toMatchObject({ event: 'start', start: { source } })
      expect(h.kept.get('sminos.sheet')).not.toHaveProperty('spare')
    }
    const claimed = sheetOn({ env: SPARE })
    await claimed.ready()
    expect(claimed.steps).toEqual([])
    await claimed.classicStart('startup', S2)
    await claimed.settle()
    expect(claimed.steps[0]).toMatchObject({ event: 'start', session: S2, start: { source: 'startup' } })
    expect(claimed.kept.get('sminos.sheet')).not.toHaveProperty('spare')
  })

  test('a process whose mark says spare but whose transcript is there was used before its kept state was: it starts at once', async () => {
    const h = sheetOn({ env: SPARE, files: { [`/t/${S1}.jsonl`]: '{}\n' } })
    await h.ready()
    expect(h.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup' } })
  })

  test('a use that comes before the choice is kept (a prompt, a turn), or a transcript a reload finds, starts the sheet at once', async () => {
    const early = sheetOn({ env: SPARE })
    await early.prompt('a task for the spare')
    await early.ready()
    expect(early.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup' } })
    expect(early.kept.get('sminos.sheet')).not.toHaveProperty('spare')
    const first = sheetOn({ env: SPARE })
    await first.ready()
    const nonce = (first.kept.get('sminos.sheet') as { starting: { nonce: string } }).starting.nonce
    const reloaded = harness({ env: SPARE, kept: new Map(first.kept), files: { [`/t/${S1}.jsonl`]: '{}\n' } })
    await reloaded.start()
    await reloaded.settle()
    expect(reloaded.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup', nonce } })
  })

  test("a call is a use: a held spare's first call orders its start and is added", async () => {
    const h = sheetOn({ env: SPARE })
    await h.ready()
    expect((await h.ask({ ask: [{ question: 'Which?' }] })).result).toEqual({ result: 'Added q1.' })
    expect(h.steps.map((s) => s.event).slice(0, 2)).toEqual(['start', 'call'])
  })

  test('a use that comes while the choice is still being made (its probe running) holds nothing', async () => {
    const h = sheetOn({ env: SPARE })
    let release: () => void = () => {}
    const engine = h.engine as unknown as { process: { run: (argv: string[], init?: unknown) => Promise<unknown> } }
    const run = engine.process.run
    engine.process.run = async (argv, init) => (argv[2] === 'probe' ? (await new Promise<void>((r) => (release = r)), run(argv, init)) : run(argv, init))
    const starting = h.start()
    await h.settle()
    const prompting = h.prompt('a task for the spare')
    await h.settle()
    release()
    await starting
    await prompting
    await h.classicStart('startup')
    await h.settle()
    expect(h.kept.get('sminos.sheet')).not.toHaveProperty('spare')
    expect(h.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup' } })
  })

  test('a call that waited for a start is not carried into a session the process moved to meanwhile (a /clear)', async () => {
    const g = gated(['start'])
    const h = sheetOn({ env: SPARE, step: g.script })
    await h.ready()
    await h.prompt('a task for the spare')
    await h.settle()
    const asking = h.ask({ ask: [{ question: 'Which?' }] })
    await h.settle()
    await h.sessionEnd('clear')
    // The new session's start goes through the same gate: released with the first, not awaited before.
    const clearing = h.classicStart('clear', S2)
    for (let i = 0; i < 3; i++) {
      await h.settle()
      g.waiting.splice(0).forEach((w) => w.release())
    }
    await clearing
    await h.settle()
    expect((await asking).result).toEqual({ result: 'Nothing done.\nNot done: the sheet could not be written (the sheet is still starting); call again.' })
    expect(h.steps.filter((s) => s.event === 'call')).toEqual([])
  })

  test("C7: an engine MAWS started ahead of use (MAWS_PRESTART, under its proof) is held as a spare is: no record until its first prompt", async () => {
    const PRESTART = { MAWS_QUESTION_SHEET: `2:${S1}`, MAWS_NATIVE_TO_HUMAN: '1', MAWS_PRESTART: '1' }
    const held = harness({ env: PRESTART, isInteractive: false })
    await held.start(false)
    await held.classicStart('startup')
    await held.settle()
    expect(held.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', runner: 'maws', session: S1, spare: true })
    expect(held.registered().map((r) => r.inputSchema)).toEqual([INPUT_SCHEMA])
    expect(held.steps).toEqual([])
    expect(held.writes()).toEqual([])
    expect(held.logs()).toContain(`sheet: an engine MAWS started ahead of use (${S1.slice(0, 8)}): its sheet starts when it is used`)
    // Send adopts it and gives it its first prompt: the start is ordered then, as a new session's.
    await held.prompt('the first message of the chat')
    await held.settle()
    expect(held.steps[0]).toMatchObject({ event: 'start', runner: 'maws', start: { source: 'startup', floor: 0 } })
    expect(held.kept.get('sminos.sheet')).not.toHaveProperty('spare')
    // A launch MAWS did not start ahead of use, and a prestarted one whose transcript is written, start at once.
    const fresh = harness({ env: { MAWS_QUESTION_SHEET: `2:${S1}`, MAWS_NATIVE_TO_HUMAN: '1' }, isInteractive: false })
    await fresh.start(false)
    await fresh.classicStart('startup')
    await fresh.settle()
    expect(fresh.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup' } })
    const written = harness({ env: PRESTART, isInteractive: false, files: { [`/t/${S1}.jsonl`]: '{}\n' } })
    await written.start(false)
    await written.classicStart('startup')
    await written.settle()
    expect(written.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup' } })
    expect(written.kept.get('sminos.sheet')).not.toHaveProperty('spare')
    // A mark of another value is none: the launch starts at once.
    const other = harness({ env: { ...PRESTART, MAWS_PRESTART: '0' }, isInteractive: false })
    await other.start(false)
    await other.classicStart('startup')
    await other.settle()
    expect(other.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup' } })
    // Without MAWS's proof the mark holds nothing: such a launch takes no sheet.
    const unproved = harness({ env: { MAWS_NATIVE_TO_HUMAN: '1', MAWS_PRESTART: '1' }, isInteractive: false })
    await unproved.start(false)
    expect((unproved.kept.get('sminos.sheet') as { choice: string }).choice).toBe('none')
  })

  test("a move's worker (its source `slash`) and a session the person opens start their sheet at once, as before", async () => {
    for (const env of [{ CLAUDE_CODE_SESSION_KIND: 'bg', CLAUDE_BG_SOURCE: 'slash' }, {}] as Record<string, string>[]) {
      const h = sheetOn({ env })
      // The source known first: a background worker's choice waits for it (what a fork's conversation holds is read).
      await h.classicStart('startup')
      await h.start()
      await h.settle()
      expect(h.steps).toHaveLength(1)
      expect(h.steps[0]).toMatchObject({ event: 'start', start: { source: 'startup', floor: 0 } })
      expect(h.kept.get('sminos.sheet')).not.toHaveProperty('spare')
    }
  })
})

describe('the ask yields (I11)', () => {
  test("yielded, it describes nothing and draws no band; the sheet's description stands and the built-in is withdrawn", async () => {
    const h = sheetOn()
    await h.start()
    expect(await h.describe(SHEET_TOOL, 'from the registration')).toEqual({ description: DESCRIPTION, isDeferred: false })
    expect(await h.describe('AskUserQuestion', 'The built-in.')).toEqual({ description: WITHDRAWN, isDeferred: true })
    expect(await h.render('AbovePrompt', { hasSurvey: false })).toBe('beneath')
  })

  test("yielded, the ask passes a stored call of the sheet's form on (the sheet's row draws it, M5); one of today's form is still the ask's", async () => {
    const h = sheetOn()
    await h.start()
    // The sheet's own row draws the engine's head (what passed beneath) and its lines; its result block stands aside.
    expect(linesOf(await h.render('ToolUse', { tool: SHEET_TOOL, tool_use_id: 't1', input: { ask: [{ question: 'a' }] }, output: 'Added q1.', isRunning: false, isErrored: false }))).toEqual(['  ⎿  ', 'q1 — a'])
    expect(await h.render('ToolResult', { tool: SHEET_TOOL, tool_use_id: 't1', output: 'Added q1.\nNot done: entry 2, multiSelect needs options.', isErrored: false })).toMatchObject({ type: 'Box' })
    expect(await h.render('ToolResult', { tool: SHEET_TOOL, tool_use_id: 't2', output: 'Outcome not known yet.\nThe sheet did not answer.', isErrored: false })).toMatchObject({ type: 'Box' })
    // Today's form, answered: the ask draws it.
    const today = { questions: [{ question: 'Which?', header: 'H', multiSelect: false, options: [{ label: 'A', description: 'a' }, { label: 'B', description: 'b' }] }] }
    const drawn = await h.render('ToolUse', { tool: SHEET_TOOL, tool_use_id: 't3', input: today, output: 'User has answered your questions: "Which?"="A". You can now continue with these answers in mind.', isRunning: false, isErrored: false })
    expect(linesOf(drawn)).toContain('· Which? → A')
  })

  test("not yielded (today), the sheet's hooks pass every call on: today's tool answers", async () => {
    const h = harness()
    await h.start()
    const { result } = await h.ask({ questions: [{ question: 'Which?', header: 'H', multiSelect: false, options: [{ label: 'A', description: 'a' }, { label: 'B', description: 'b' }] }] })
    expect(result).toEqual({ result: ASYNC_RESULT })
    expect(h.steps).toEqual([])
  })

  test("the built-in's call from the model is refused with the sheet's sentence; another plugin's passes", async () => {
    const h = sheetOn()
    await h.start()
    expect((await h.call('AskUserQuestion', { questions: [] })).result).toEqual({ deny: WITHDRAWN })
    expect((await h.call('AskUserQuestion', { questions: [] }, undefined, { plugin: 'cua', tier: 'user' })).ran).toHaveLength(1)
  })
})

describe('a call (I6)', () => {
  test("a whole-call refusal is a denial in today's words, reaching no step and staging nothing", async () => {
    const h = sheetOn()
    await h.ready()
    const before = h.steps.length
    for (const args of [{}, { ask: [{ question: 'a', id: 'q1' }], withdraw: ['q1'] }, { ask: [{ question: 'x'.repeat(2001) }] }, { ask: [{ question: 'a', extra: 1 }] }]) {
      const { result } = await h.ask(args)
      expect(result.deny?.startsWith('InputValidationError: AskUserQuestion failed due to the following issue')).toBe(true)
    }
    expect(h.steps.length).toBe(before)
    expect(h.writes()).toEqual([])
  })

  test("each entry's own refusal is staged as its clause, the others staged whole, and the step's result answered", async () => {
    const h = sheetOn({ step: (event, n) => (event.event === 'call' ? ok(n, { result: 'Added q1 (entry 2).\nNot done: entry 1, two options share the label "X".' }) : ok(n)) })
    await h.ready()
    const entries = [
      { question: 'Dup?', options: [{ label: 'X' }, { label: 'X' }] },
      { question: 'Fine?', options: [{ label: 'A' }] },
      { question: 'Multi preview?', multiSelect: true, options: [{ label: 'A', preview: 'p' }] },
      { question: 'Multi bare?', multiSelect: true },
      { question: 'Lines?', references: [{ path: 'a.ts', lines: [9, 2] }] },
    ]
    const { result, id } = await h.ask({ ask: entries })
    expect(result).toEqual({ result: 'Added q1 (entry 2).\nNot done: entry 1, two options share the label "X".' })
    const dir = `${HOME}/sheet/.staging/${S1}/${id}`
    expect(h.staged(`${dir}/call.json`)).toEqual({
      asker: 'main',
      entries: [
        { refused: 'two options share the label "X"' },
        { file: 'entry-2.json', captures: [] },
        { refused: "an option's preview needs a single-select question" },
        { refused: 'multiSelect needs options' },
        { refused: 'lines must be [a, b] with 1 <= a <= b' },
      ],
      withdraw: [],
    })
    expect(h.staged(`${dir}/entry-2.json`)).toEqual(entries[1] as Record<string, unknown>)
    expect(h.steps.at(-1)).toMatchObject({ event: 'call', call: { callId: id }, runner: 'terminal', remote: false })
    expect(h.calls.filter((c) => c.op === 'ui.notify').map((c) => c.args)).toEqual(['Fine?'])
  })

  test("a reference is captured through Read: checked, read, then where it lands; its body staged beside the entry", async () => {
    const h = sheetOn()
    await h.ready()
    const { id } = await h.ask({ ask: [{ question: 'Auth?', references: [{ path: 'src/auth.ts', lines: [40, 80] }, { path: '/abs/logo.png' }] }] })
    expect(h.calls.filter((c) => c.op === 'tool.check').map((c) => c.args)).toEqual([{ file_path: '/work/src/auth.ts', offset: 40, limit: 41 }, { file_path: '/abs/logo.png' }])
    expect(h.calls.filter((c) => c.op === 'tool.call').map((c) => c.args)).toEqual([
      { tool: 'Read', file_path: '/work/src/auth.ts', offset: 40, limit: 41 },
      { tool: 'Read', file_path: '/abs/logo.png' },
    ])
    const dir = `${HOME}/sheet/.staging/${S1}/${id}`
    expect(h.staged(`${dir}/call.json`).entries).toEqual([
      {
        file: 'entry-1.json',
        captures: [
          { ok: true, kind: 'text', startLine: 1, numLines: 1, totalLines: 1, abs: '/real/work/src/auth.ts', size: 5, mtimeMs: 1763900000000, file: 'ref-1-1' },
          { ok: true, kind: 'text', startLine: 1, numLines: 1, totalLines: 1, abs: '/real/abs/logo.png', size: 5, mtimeMs: 1763900000000, file: 'ref-1-2' },
        ],
      },
    ])
    expect(h.files.get(`${dir}/ref-1-1`)).toBe('content of /work/src/auth.ts\n')
  })

  test('an image is staged as its base64, with its media type', async () => {
    const h = sheetOn({ reads: { '/w/logo.png': { result: { type: 'image', file: { base64: 'iVBORw0KGgo=', type: 'image/png', originalSize: 9 } }, text: '' } } })
    await h.ready()
    const { id } = await h.ask({ ask: [{ question: 'Logo?', references: [{ path: '/w/logo.png' }] }] })
    const dir = `${HOME}/sheet/.staging/${S1}/${id}`
    expect((h.staged(`${dir}/call.json`).entries as { captures: unknown[] }[])[0]?.captures).toEqual([
      { ok: true, kind: 'image', mediaType: 'image/png', abs: '/real/w/logo.png', size: 5, mtimeMs: 1763900000000, file: 'ref-1-1' },
    ])
    expect(h.files.get(`${dir}/ref-1-1`)).toBe('iVBORw0KGgo=')
  })

  test("a capture refused by the check (a deny rule, a guard, the ask of a path outside the working directories), by a failing Read, and by the stub: the entry refused with the engine's reason, nothing of the file staged", async () => {
    const outside = "Claude requested permissions to read from /etc/hosts, but you haven't granted it yet."
    const h = sheetOn({
      checks: {
        '/work/.env': { decision: 'deny', reason: 'Permission to read /work/.env has been denied.', rule: 'Read(**/.env)' },
        '/work/secrets.txt': { decision: 'deny', reason: 'SECRETS GUARD: a secrets file' },
        '/etc/hosts': { decision: 'ask', reason: outside },
      },
      reads: {
        '/work/gone.ts': { isError: true, result: 'x', text: 'File does not exist. Note: your current working directory is /work.' },
        '/work/big.log': { isError: true, result: 'x', text: 'File content (1.4MB) exceeds maximum allowed size (256KB). Use offset and limit parameters to read specific portions.' },
        '/work/same.ts': { result: { type: 'file_unchanged', file: { filePath: '/work/same.ts' } }, text: 'File unchanged since last read.' },
      },
    })
    await h.ready()
    const paths = ['.env', 'secrets.txt', '/etc/hosts', 'gone.ts', 'big.log', 'same.ts']
    const { id } = await h.ask({ ask: paths.map((path) => ({ question: `About ${path}?`, references: [{ path: 'fine.ts' }, { path }] })) })
    const dir = `${HOME}/sheet/.staging/${S1}/${id}`
    expect(h.staged(`${dir}/call.json`).entries).toEqual([
      { refused: 'the reference .env could not be read: Permission to read /work/.env has been denied.' },
      { refused: 'the reference secrets.txt could not be read: SECRETS GUARD: a secrets file' },
      { refused: `the reference /etc/hosts could not be read: ${outside}` },
      { refused: 'the reference gone.ts could not be read: File does not exist. Note: your current working directory is /work.' },
      { refused: 'the reference big.log could not be read: File content (1.4MB) exceeds maximum allowed size (256KB). Use offset and limit parameters to read specific portions.' },
      { refused: 'the reference same.ts could not be read: File unchanged since last read.' },
    ])
    // Neither the refused file nor the entry's other reference, read before it, is staged.
    expect(h.writes().map((w) => w.path)).toEqual([`${dir}/call.json`])
    // A file the check refused is never read.
    expect(h.calls.filter((c) => c.op === 'tool.call').map((c) => (c.args as { file_path: string }).file_path)).not.toContain('/work/.env')
  })

  test('a call that only withdraws is staged and ordered', async () => {
    const h = sheetOn({ step: (event, n) => (event.event === 'call' ? ok(n, { result: 'Withdrew q2.' }) : ok(n)) })
    await h.ready()
    const { result, id } = await h.ask({ withdraw: ['q2'] })
    expect(result).toEqual({ result: 'Withdrew q2.' })
    expect(h.staged(`${HOME}/sheet/.staging/${S1}/${id}/call.json`)).toEqual({ asker: 'main', entries: [], withdraw: ['q2'] })
    expect(h.calls.filter((c) => c.op === 'ui.notify')).toEqual([])
  })

  test("a subagent's call: its asker by its agent's description, else its type; the running agents with the step", async () => {
    const agents = [
      { id: 'a1', description: 'reviewer', type: 'general-purpose', status: 'running' },
      { id: 'a2', description: '', type: 'Explore', status: 'running' },
      { id: 'a3', description: 'done', type: 'x', status: 'completed' },
    ]
    const h = sheetOn({ agents })
    await h.ready()
    const one = await h.ask({ ask: [{ question: 'Mine?' }] }, 'a1')
    expect(h.staged(`${HOME}/sheet/.staging/${S1}/${one.id}/call.json`).asker).toEqual({ agentId: 'a1', name: 'reviewer' })
    expect(h.steps.at(-1)).toMatchObject({ agents: { running: ['a1', 'a2'], direct: true } })
    const two = await h.ask({ ask: [{ question: 'Mine too?' }] }, 'a2')
    expect(h.staged(`${HOME}/sheet/.staging/${S1}/${two.id}/call.json`).asker).toEqual({ agentId: 'a2', name: 'Explore' })
  })

  test('a call before the session\'s start has answered changes nothing and says so', async () => {
    const h = sheetOn()
    await h.start()
    const { result } = await h.ask({ ask: [{ question: 'Early?' }] })
    expect(result).toEqual({ result: 'Nothing done.\nNot done: the sheet could not be written (the sheet is still starting); call again.' })
    expect(h.steps).toEqual([])
  })

  test('a call at every bound of the schema stages no file over 4 MiB', async () => {
    const big = (n: number) => '\u{10FFFF}'.repeat(n)
    const entry = (i: number) => ({
      question: big(2000),
      header: big(60),
      context: big(8000),
      options: Array.from({ length: 12 }, (_, k) => ({ label: `${String.fromCharCode(65 + k)}${big(199)}`, description: big(500), preview: big(8000) })),
      references: Array.from({ length: 8 }, (_, k) => ({ path: `f${i}-${k}.txt` })),
    })
    const huge = 'x'.repeat(256 * 1024)
    const reads = Object.fromEntries(
      Array.from({ length: 20 }, (_, i) => Array.from({ length: 8 }, (_, k) => [`/work/f${i}-${k}.txt`, { result: { type: 'text', file: { content: huge, numLines: 1, startLine: 1, totalLines: 1 } } }])).flat(),
    )
    const h = sheetOn({ reads })
    await h.ready()
    const { result } = await h.ask({ ask: Array.from({ length: 20 }, (_, i) => entry(i)) })
    expect(result).toEqual({ result: 'Added q1.' })
    const sizes = h.writes().map((w) => w.bytes)
    expect(sizes.length).toBe(20 * 8 + 20 + 1)
    expect(Math.max(...sizes)).toBeLessThan(4 * 1024 * 1024)
  })
})

describe('a call with no answer from its step (I5)', () => {
  test('a step that committed and whose answer was lost: settled, the recorded result answered once, then acknowledged', async () => {
    const h = sheetOn({
      step: (event, n) => {
        if (event.event === 'call') return 'Traceback: the answer was lost'
        if (event.event === 'settle') return ok(n, { result: 'Added q1.' })
        return ok(n)
      },
    })
    await h.ready()
    const { result, id } = await h.ask({ ask: [{ question: 'Lost?' }] })
    expect(result).toEqual({ result: 'Added q1.' })
    expect(h.steps.slice(-2).map((s) => s.event)).toEqual(['call', 'settle'])
    // The acknowledgement rides the next step, and only that one.
    await sheetNudge([])
    expect(h.steps.at(-1)).toMatchObject({ event: 'drain', acked: [id] })
    await sheetNudge([])
    expect(h.steps.at(-1)?.acked).toBeUndefined()
  })

  test("a step that never ran: the settle forecloses it, and the model reads Nothing done with the clause", async () => {
    const h = sheetOn({
      step: (event, n) => {
        if (event.event === 'call') throw new Error('the lock was not had in 10 s')
        if (event.event === 'settle') return ok(n, { foreclosed: true })
        return ok(n)
      },
    })
    await h.ready()
    const { result } = await h.ask({ ask: [{ question: 'Never?' }] })
    expect(result).toEqual({ result: 'Nothing done.\nNot done: the sheet could not be written (the lock was not had in 10 s); call again.' })
  })

  test('three settles unanswered: Outcome not known yet; a later settle that answers becomes one notice, and the call is acknowledged', async () => {
    let isDown = true
    const h = sheetOn({ step: (event, n) => (event.event === 'call' || (event.event === 'settle' && isDown) ? Promise.reject(new Error('timed out')) : event.event === 'settle' ? ok(n, { result: 'Added q1, q2.' }) : ok(n)) })
    await h.ready()
    const { result, id } = await h.ask({ ask: [{ question: 'A?' }, { question: 'B?' }] })
    expect(result).toEqual({ result: NOT_KNOWN })
    expect(h.steps.slice(-4).map((s) => s.event)).toEqual(['call', 'settle', 'settle', 'settle'])
    await h.tick()
    expect(sheetNotices()).toEqual([])
    isDown = false
    await h.tick()
    expect(sheetNotices()).toEqual([`[sheet v1] Your earlier call (${id}) did change the sheet: Added q1, q2.`])
    await h.tick()
    expect(sheetNotices()).toHaveLength(1)
    await sheetNudge([])
    await sheetNudge([])
    expect(h.steps.filter((s) => s.acked?.includes(id))).toHaveLength(1)
  })
})

describe('views and drains', () => {
  test("an answer of an older seq arriving after a newer one changes no view; its own result is still returned", async () => {
    let release: (stdout: string) => void = () => {}
    const h = sheetOn({ step: (event, n) => (event.event === 'call' ? new Promise<string>((r) => (release = r)) : ok(n + 10)) })
    await h.ready()
    const asking = h.ask({ ask: [{ question: 'Slow?' }] })
    await h.settle()
    // A drain the check orders answers a newer record while the call waits.
    await h.tick()
    const newer = sheetView()?.seq
    release(ok(2, { result: 'Added q1.' }, { nextId: 2 }))
    expect((await asking).result).toEqual({ result: 'Added q1.' })
    expect(sheetView()?.seq).toBe(newer as number)
  })

  test('a second drain asked for while one runs is one more step, not two; a hook that only triggers a drain returns before the step does', async () => {
    const pending: ((stdout: string) => void)[] = []
    const h = sheetOn({ step: (event, n) => (event.event === 'drain' ? new Promise<string>((r) => pending.push(() => r(ok(n)))) : ok(n)) })
    await h.ready()
    const before = h.steps.length
    const nudges = [sheetNudge(['k1']), sheetNudge(['k2']), sheetNudge(['k3'])]
    await h.settle()
    expect(h.steps.length - before).toBe(1)
    // The check's hooks return while the drain waits.
    const { ran } = await h.call('Bash', { command: 'ls' })
    expect(ran).toHaveLength(1)
    pending.shift()?.(ok(0))
    await h.settle()
    expect(h.steps.length - before).toBe(2)
    expect(h.steps.at(-1)).toMatchObject({ event: 'drain', keys: ['k2', 'k3'] })
    pending.shift()?.(ok(0))
    await Promise.all(nudges)
    expect(h.steps.length - before).toBe(2)
  })

  test("the bridge's nudge answers the verdicts of its keys from the drain's effects", async () => {
    const verdict = { verdict: 'stale', kind: 'answer', at: '2026-11-24T10:00:00.000Z', id: 'q2', current: 2 }
    const h = sheetOn({ step: (event, n) => (event.event === 'drain' ? ok(n, { verdicts: { 'page-1': verdict } }) : ok(n)) })
    await h.ready()
    expect(await sheetNudge(['page-1', 'page-2'])).toEqual({ ok: true, result: { verdicts: { 'page-1': verdict } } })
    expect(h.steps.at(-1)).toMatchObject({ event: 'drain', keys: ['page-1', 'page-2'] })
  })

  test("the nudge's verdicts are the drain's own for each key: `__proto__` is a key like another, and a key with none (`toString`) has none", async () => {
    const verdict = { verdict: 'applied', kind: 'answer', at: '2026-11-24T10:00:00.000Z', id: 'q2' }
    const h = sheetOn({ step: (event, n) => (event.event === 'drain' ? ok(n, { verdicts: JSON.parse(`{"__proto__": ${JSON.stringify(verdict)}}`) }) : ok(n)) })
    await h.ready()
    const answered = await sheetNudge(['__proto__', 'toString'])
    if (!answered.ok) throw new Error(answered.error)
    const verdicts = answered.result.verdicts as Record<string, unknown>
    expect(Object.keys(verdicts)).toEqual(['__proto__'])
    expect(Object.getOwnPropertyDescriptor(verdicts, '__proto__')?.value).toEqual(verdict)
    // As the bridge sends it.
    expect(JSON.parse(JSON.stringify(answered))).toEqual(JSON.parse(`{"ok": true, "result": {"verdicts": {"__proto__": ${JSON.stringify(verdict)}}}}`))
  })

  test('the check drains when the inbox is longer than the view says, once for a write that did not finish', async () => {
    const h = sheetOn({ files: { [`${HOME}/sheet/${S1}/inbox.jsonl`]: '' } })
    await h.ready()
    const drains = () => h.steps.filter((s) => s.event === 'drain').length
    await h.tick()
    expect(drains()).toBe(0)
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1,"key":"page-0001"')
    await h.tick()
    await h.tick()
    expect(drains()).toBe(1)
  })

  test("a press's line whose nudge was lost is drained at the next check, by the press file's own cursor; once for a write that did not finish; none with no press file (C10, §W8)", async () => {
    const press = `${HOME}/sheet/${S1}/press.jsonl`
    const line = '{"v":1,"key":"desk-0001","kind":"dismiss","id":"q1","by":"desk","press":{"at":"2026-11-24T08:00:00.000Z"},"bound":{"id":"q1","revision":1,"digest":"00"},"at":"2026-11-24T10:00:00.000Z"}\n'
    // The step reads the press file to its last newline: the view's pressOffset is how far that is.
    const read = () => {
      const text = h.files.get(press) ?? ''
      return new TextEncoder().encode(text.slice(0, text.lastIndexOf('\n') + 1)).length
    }
    const h = sheetOn({ files: { [`${HOME}/sheet/${S1}/inbox.jsonl`]: '' }, step: (event, n) => (event.event === 'drain' && h.files.has(press) ? ok(n, {}, { pressOffset: read() }) : ok(n)) })
    await h.ready()
    const drains = () => h.steps.filter((s) => s.event === 'drain').length
    await h.tick()
    await h.tick()
    expect(drains()).toBe(0)
    h.files.set(press, line)
    await h.tick()
    expect(drains()).toBe(1)
    expect(sheetView()?.pressOffset).toBe(read())
    await h.tick()
    expect(drains()).toBe(1)
    h.files.set(press, `${line}{"v":1,"key":"desk-0002"`)
    await h.tick()
    await h.tick()
    await h.tick()
    expect(drains()).toBe(2)
  })

  test("a press file the start's view already read past orders no drain: the check reads the view's pressOffset, not 0 (C10, §W8)", async () => {
    const press = `${HOME}/sheet/${S1}/press.jsonl`
    const line = '{"v":1,"key":"desk-0001","kind":"dismiss","id":"q1","by":"desk","press":{"at":"2026-11-24T08:00:00.000Z"},"bound":{"id":"q1","revision":1,"digest":"00"},"at":"2026-11-24T10:00:00.000Z"}\n'
    const length = new TextEncoder().encode(line).length
    // The start applied the line: its view's cursor is at the file's end, and no drain has recorded a size yet.
    const h = sheetOn({ files: { [`${HOME}/sheet/${S1}/inbox.jsonl`]: '', [press]: line }, step: (event, n) => (event.event === 'start' ? ok(n, {}, { pressOffset: length }) : ok(n)) })
    await h.ready()
    expect(sheetView()?.pressOffset).toBe(length)
    await h.tick()
    await h.tick()
    expect(h.steps.filter((s) => s.event === 'drain')).toHaveLength(0)
  })

  test("a bridge hello and a tick before a fork's start order nothing; the fork's start carries the floor its conversation holds", async () => {
    const h = sheetOn({ messages: { rows: [{ role: 'assistant', text: '', toolUses: [{ tool: SHEET_TOOL, text: 'Added q7, q8.' }] }], api: [] } })
    await h.start()
    expect(await sheetNudge([])).toMatchObject({ ok: false, code: 'no-sheet' })
    await h.tick()
    expect(h.steps).toEqual([])
    await h.classicStart('fork', S2)
    expect(h.steps).toHaveLength(1)
    expect(h.steps[0]).toMatchObject({ event: 'start', start: { source: 'fork', floor: 8 } })
    expect(h.kept.get('sminos.sheet')).toMatchObject({ session: S2, started: S2 })
  })

  test("every call carries the floor while the view assigns q1 next; past it, none; a conversation not readable at the start is read at the call", async () => {
    const h = sheetOn({ step: (event, n) => (event.event === 'call' ? ok(n, { result: 'Added q5.' }, { nextId: 6 }) : ok(n)) })
    await h.start()
    await h.classicStart('fork', S2)
    expect(h.steps[0]?.start).not.toHaveProperty('floor')
    h.converse({ rows: [], api: [{ role: 'system', content: 'SessionStart hook additional context: [sheet v1] Your question sheet, after a resume.\nNew ids continue from q5.' }] })
    await h.ask({ ask: [{ question: 'First?' }] })
    expect(h.steps.at(-1)?.call).toMatchObject({ floor: 4 })
    await h.ask({ ask: [{ question: 'Second?' }] })
    expect(h.steps.at(-1)?.call).not.toHaveProperty('floor')
  })
})

describe('the other triggers (E12, E14)', () => {
  test("a compaction drains with the context named, and starts nothing; a subagent's stop drains", async () => {
    const h = sheetOn()
    await h.ready()
    await h.classicStart('compact')
    expect(h.steps.at(-1)).toMatchObject({ event: 'drain', context: 'compact' })
    expect(h.steps.filter((s) => s.event === 'start')).toHaveLength(1)
    await h.dispatch('classic.SubagentStop', { hook_event_name: 'SubagentStop', session_id: S1, agent_id: 'a1' })
    await h.settle()
    expect(h.steps.at(-1)).toMatchObject({ event: 'drain' })
    expect(h.steps.at(-1)).not.toHaveProperty('context')
    expect(h.steps).toHaveLength(3)
  })
})


describe("a resume's legacy asks wait for the choice (I11)", () => {
  /** A transcript holding one open async ask of today's tool, as the engine stores it. */
  const legacy = () => {
    const question = { question: 'Which port?', header: 'Port', multiSelect: false, options: [{ label: 'A', description: 'a' }, { label: 'B', description: 'b' }] }
    const rows = [
      { type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', id: 't-open', name: SHEET_TOOL, input: { questions: [question], async: true } }] } },
      { type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: 't-open', content: ASYNC_RESULT }] } },
    ]
    return rows.map((row, i) => JSON.stringify({ parentUuid: i === 0 ? null : `u${i - 1}`, uuid: `u${i}`, ...row })).join('\n') + '\n'
  }

  /**
   * A resume's SessionStart that comes before the choice is made: while the
   * choice's probe waits (`order: 'during'`), or before session.start runs
   * at all (`'first'`). Timers fire meanwhile, as many as `ticks` (each a
   * clock tick past any wait a timer could bound). Then the choice is made.
   */
  async function earlyResume(over: Parameters<typeof harness>[0], order: 'during' | 'first' = 'during', ticks = 0) {
    const h = harness({ ...over, files: { [`/t/${S1}.jsonl`]: legacy() } })
    const notes: AskNote[] = []
    observeAsks((note) => notes.push(note))
    let release: () => void = () => {}
    const engine = h.engine as unknown as { process: { run: (argv: string[], init?: unknown) => Promise<unknown> } }
    const run = engine.process.run
    engine.process.run = async (argv, init) => (argv[2] === 'probe' ? (await new Promise<void>((r) => (release = r)), run(argv, init)) : run(argv, init))
    let starting: Promise<unknown> = Promise.resolve()
    if (order === 'during') {
      starting = h.start()
      await h.settle()
    }
    // The hook returns without waiting for the choice.
    await h.classicStart('resume')
    if (order === 'first') {
      starting = h.start()
      await h.settle()
    }
    for (let i = 0; i < ticks; i++) await h.tick()
    // Read, not taken up: nothing published while the choice is open.
    expect(notes).toEqual([])
    expect(asyncAsks()).toEqual([])
    release()
    await starting
    await h.settle()
    return { h, notes }
  }

  for (const order of ['during', 'first'] as const) {
    test(`a SessionStart ${order === 'first' ? 'before' : 'during'} the choice, which is the sheet: the ask takes up none and publishes nothing; what it read is kept for the import`, async () => {
      const { h, notes } = await earlyResume({ env: SHEET_ON, probe: ALIVE }, order)
      expect((h.kept.get('sminos.sheet') as { choice: string }).choice).toBe('sheet')
      expect(notes).toEqual([])
      expect(asyncAsks()).toEqual([])
      expect(await h.render('AbovePrompt', { hasSurvey: false })).toBe('beneath')
      // The start reads it itself and imports it (M5): staged under the start's nonce, named by the event.
      const start = h.steps.find((step) => step.event === 'start')?.start as { nonce: string; today?: { definite: boolean; asks: { file: string }[] } }
      expect(start.today).toEqual({ definite: true, asks: [{ file: `start-${start.nonce}/ask-1.json` }] })
      expect(h.staged(`${HOME}/sheet/.staging/${S1}/start-${start.nonce}/ask-1.json`)).toMatchObject({ callId: 't-open', questions: [{ question: 'Which port?' }] })
    })

    test(`a SessionStart ${order === 'first' ? 'before' : 'during'} the choice, which is today: the ask takes them up as it does today, once the choice is made`, async () => {
      const { h, notes } = await earlyResume({ env: SHEET_ON, probe: { ...ALIVE, surface: null, surfaces: 0 } }, order)
      expect((h.kept.get('sminos.sheet') as { choice: string }).choice).toBe('today')
      expect(notes).toEqual([expect.objectContaining({ kind: 'open', id: 't-open' })])
      expect(asyncAsks().map((ask) => [ask.id, ask.status])).toEqual([['t-open', 'open']])
    })
  }

  test('a choice of the sheet that comes after every timer has fired (a slow probe) still takes up nothing', async () => {
    const { notes } = await earlyResume({ env: SHEET_ON, probe: ALIVE }, 'during', 5)
    expect(notes).toEqual([])
    expect(asyncAsks()).toEqual([])
  })

  for (const [choice, probe] of [['sheet', ALIVE], ['today', { ...ALIVE, surface: null, surfaces: 0 }]] as const) {
    test(`the choice made (${choice}) while the SessionStart's read of the transcript is still pending: ${choice === 'sheet' ? 'nothing is adopted, the read kept for the import' : 'the asks are adopted once read'}`, async () => {
      const h = harness({ env: SHEET_ON, probe, files: { [`/t/${S1}.jsonl`]: legacy() } })
      const notes: AskNote[] = []
      observeAsks((note) => notes.push(note))
      const engine = h.engine as unknown as { process: { run: (argv: string[], init?: unknown) => Promise<unknown> }; fs: { read: (path: string) => Promise<string> } }
      let releaseProbe: () => void = () => {}
      const run = engine.process.run
      engine.process.run = async (argv, init) => (argv[2] === 'probe' ? (await new Promise<void>((r) => (releaseProbe = r)), run(argv, init)) : run(argv, init))
      // The ask's first read of the transcript waits; any later read (the sheet's floor) does not.
      let releaseRead: () => void = () => {}
      let isHeld = false
      const read = engine.fs.read
      engine.fs.read = async (path) => {
        if (path === `/t/${S1}.jsonl` && !isHeld) {
          isHeld = true
          await new Promise<void>((r) => (releaseRead = r))
        }
        return read(path)
      }
      const starting = h.start()
      await h.settle()
      const classic = h.classicStart('resume')
      await h.settle()
      expect(isHeld).toBe(true)
      // The choice is made while the read is pending.
      releaseProbe()
      await starting
      await h.settle()
      expect((h.kept.get('sminos.sheet') as { choice: string }).choice).toBe(choice)
      releaseRead()
      await classic
      await h.settle()
      if (choice === 'sheet') {
        expect(notes).toEqual([])
        expect(asyncAsks()).toEqual([])
        // The start read it, and imports it.
        expect((h.steps.find((step) => step.event === 'start')?.start as { today?: { definite: boolean; asks: unknown[] } }).today).toMatchObject({ definite: true, asks: [{}] })
      } else {
        expect(notes).toEqual([expect.objectContaining({ kind: 'open', id: 't-open' })])
        expect(asyncAsks().map((ask) => [ask.id, ask.status])).toEqual([['t-open', 'open']])
      }
    })
  }

  test('once the choice is made, a later SessionStart takes the asks up at once (today)', async () => {
    const h = harness({ env: SHEET_OFF, probe: ALIVE, files: { [`/t/${S1}.jsonl`]: legacy() } })
    const notes: AskNote[] = []
    observeAsks((note) => notes.push(note))
    await h.start()
    await h.classicStart('resume')
    expect(notes).toEqual([expect.objectContaining({ kind: 'open', id: 't-open' })])
  })
})

describe('one start at a time (I5)', () => {
  test('a trigger while the start runs joins it: one start step, and nothing else ordered before it answers', async () => {
    const g = gated(['start'])
    const h = sheetOn({ step: g.script })
    await h.start()
    const starting = h.classicStart('startup')
    await h.settle()
    await h.tick()
    await h.tick()
    expect(sheetNudge([])).resolves.toMatchObject({ ok: false, code: 'no-sheet' })
    expect(h.steps.map((s) => s.event)).toEqual(['start'])
    g.waiting.shift()?.release()
    await starting
    await h.settle()
    expect(h.steps.filter((s) => s.event === 'start')).toHaveLength(1)
    expect(h.kept.get('sminos.sheet')).toMatchObject({ started: S1 })
  })

  test('a start that settled with no answer is ordered again at the next trigger, under the same nonce', async () => {
    const g = gated(['start'])
    const h = sheetOn({ step: g.script })
    await h.start()
    const starting = h.classicStart('startup')
    await h.settle()
    g.waiting.shift()?.release(new Error('timed out'))
    await starting
    await h.tick()
    expect(h.steps.map((s) => s.event)).toEqual(['start', 'start'])
    expect(h.steps[1]?.start).toEqual(h.steps[0]?.start)
    g.waiting.shift()?.release()
    await h.settle()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ started: S1 })
  })
})

describe('a session change fences the work of the one before (I5)', () => {
  /** A session whose call got no answer from three settles: unsettled in S1. */
  async function unsettled(over: { settle?: () => string | Promise<string> } = {}) {
    let isDown = true
    const h = sheetOn({
      messages: { rows: [], api: [] },
      step: (event, n) => {
        if (event.event === 'call' && isDown) return Promise.reject(new Error('timed out'))
        if (event.event === 'settle') return isDown ? Promise.reject(new Error('timed out')) : (over.settle?.() ?? ok(n, { result: 'Added q1.' }))
        return defaultStep(event, n)
      },
    })
    await h.ready()
    const { id } = await h.ask({ ask: [{ question: 'Parent?' }] })
    return { h, id, up: () => (isDown = false) }
  }

  test("a /branch's session never settles the parent's call against its record, nor tells the copy of it", async () => {
    const { h, up } = await unsettled()
    await h.classicStart('fork', S2)
    up()
    await h.tick()
    await h.tick()
    const before = h.steps.findIndex((s) => s.session === S2)
    expect(h.steps.slice(before).filter((s) => s.event === 'settle')).toEqual([])
    expect(sheetNotices()).toEqual([])
  })

  test("a settle in flight when the session changes completes into the generation it began in", async () => {
    let release: (stdout: string) => void = () => {}
    const { h, id, up } = await unsettled({ settle: () => new Promise<string>((r) => (release = r)) })
    up()
    void h.tick()
    await h.settle()
    expect(h.steps.at(-1)).toMatchObject({ event: 'settle', session: S1, call: { callId: id } })
    await h.classicStart('fork', S2)
    release(ok(9, { result: 'Added q1.' }))
    await h.settle()
    expect(sheetNotices()).toEqual([])
    await sheetNudge([])
    expect(h.steps.at(-1)).toMatchObject({ event: 'drain', session: S2 })
    expect(h.steps.at(-1)).not.toHaveProperty('acked')
  })

  test("a call whose hook fails after the session changed is the parent's to settle: the copy never settles it, and its late answer tells no one", async () => {
    const g = gated(['call'])
    const h = sheetOn({ step: g.script })
    await h.ready()
    let giveUp: () => void = () => {}
    const asking = h.call(SHEET_TOOL, { ask: [{ question: 'Parent?' }] }, undefined, MODEL, new Promise<void>((r) => (giveUp = r)))
    await h.settle()
    await h.classicStart('fork', S2)
    giveUp()
    expect((await asking).result).toEqual({ result: NOT_KNOWN })
    await h.tick()
    await h.tick()
    expect(h.steps.filter((s) => s.session === S2 && s.event === 'settle')).toEqual([])
    g.waiting.shift()?.release(ok(5, { result: 'Added q1.' }))
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'ui.notify')).toEqual([])
    expect(sheetNotices()).toEqual([])
  })

  test("a call whose hook fails in its own session is settled there at the next trigger", async () => {
    const g = gated(['call'])
    const h = sheetOn({ step: g.script })
    await h.ready()
    let giveUp: () => void = () => {}
    const asking = h.call(SHEET_TOOL, { ask: [{ question: 'Mine?' }] }, undefined, MODEL, new Promise<void>((r) => (giveUp = r)))
    await h.settle()
    giveUp()
    const { id } = await asking
    await h.tick()
    expect(h.steps.at(-1)).toMatchObject({ event: 'settle', session: S1, call: { callId: id } })
  })

  test("a fork's session starts with nothing of the parent's to acknowledge", async () => {
    const h = sheetOn({ step: (event, n) => (event.event === 'call' ? 'lost' : event.event === 'settle' ? ok(n, { result: 'Added q1.' }) : ok(n)) })
    await h.ready()
    await h.ask({ ask: [{ question: 'Parent?' }] })
    await h.classicStart('fork', S2)
    await sheetNudge([])
    expect(h.steps.filter((s) => s.session === S2).every((s) => s.acked === undefined)).toBe(true)
  })

  test("a /clear retires the session's start: no trigger orders it again, and the removal waits for one in flight", async () => {
    const g = gated(['start'])
    const h = sheetOn({ step: g.script })
    await h.start()
    void h.classicStart('startup')
    await h.settle()
    await h.sessionEnd('clear')
    await h.settle()
    expect(h.kept.get('sminos.sheet')).not.toHaveProperty('starting')
    expect(h.runs().filter((r) => r.startsWith('sheet remove'))).toEqual([])
    await h.tick()
    expect(h.steps.map((s) => s.event)).toEqual(['start'])
    g.waiting.shift()?.release()
    await h.settle()
    expect(h.runs().filter((r) => r.startsWith('sheet remove'))).toEqual([`sheet remove --session ${S1} --cleared --witness ${W1} --clearing ${ENGINE_PID}`])
    expect(h.kept.get('sminos.sheet')).not.toHaveProperty('started')
  })
})

describe("the check of K4 where the sheet's own hooks answer", () => {
  test("the tool's own call and the built-in's refusal trigger it", async () => {
    const h = sheetOn({ files: { [`${HOME}/sheet/${S1}/inbox.jsonl`]: '' } })
    await h.ready()
    const drains = () => h.steps.filter((s) => s.event === 'drain').length
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n')
    await h.ask({})
    await h.settle()
    expect(drains()).toBe(1)
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n{"v":1}\n')
    await h.call('AskUserQuestion', { questions: [] })
    await h.settle()
    expect(drains()).toBe(2)
  })
})

describe('a /clear (E15)', () => {
  test("the new session's start never waits for the old record's removal, and is kept for a retry before anything is awaited", async () => {
    const g = gated(['start'])
    const h = sheetOn({ step: g.script })
    await h.start()
    void h.classicStart('startup')
    await h.settle()
    await h.sessionEnd('clear')
    // The old start is still in flight: the removal waits for it, the new session's start does not.
    const clearing = h.classicStart('clear', S2)
    await h.settle()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ session: S2, starting: { source: 'clear', floor: 0 } })
    expect(h.steps.map((s) => [s.event, s.session])).toEqual([['start', S1], ['start', S2]])
    expect(h.runs().filter((r) => r.startsWith('sheet remove'))).toEqual([])
    // The new start gives no answer: it is ordered again under its nonce.
    g.waiting[1]?.release(new Error('timed out'))
    await clearing
    await h.tick()
    expect(h.steps.filter((s) => s.session === S2).map((s) => s.start)).toEqual([h.steps[1]?.start, h.steps[1]?.start])
    // The old start lands: only then is its record removed, once.
    g.waiting[0]?.release()
    await h.settle()
    expect(h.runs().filter((r) => r.startsWith('sheet remove'))).toEqual([`sheet remove --session ${S1} --cleared --witness ${W1} --clearing ${ENGINE_PID}`])
    expect(h.kept.get('sminos.sheet')).not.toHaveProperty('started', S1)
  })

  test("the record it leaves is removed at the session's end; the new session's start, removing nothing more, then answers", async () => {
    const h = sheetOn()
    await h.ready()
    await h.sessionEnd('clear')
    await h.settle()
    expect(h.runs()).toContain(`sheet remove --session ${S1} --cleared --witness ${W1} --clearing ${ENGINE_PID}`)
    await h.classicStart('clear', S2)
    expect(h.runs().filter((r) => r === `sheet remove --session ${S1} --cleared --witness ${W1} --clearing ${ENGINE_PID}`)).toHaveLength(1)
    expect(h.steps.at(-1)).toMatchObject({ event: 'start', start: { source: 'clear', floor: 0 } })
    expect(h.kept.get('sminos.sheet')).toEqual({ shape: 1, choice: 'sheet', runner: 'terminal', session: S2, started: S2, bound: S2 })
  })

  test('a removal the end could not make is made at the start, on the record witnessed at the clear', async () => {
    let fails = true
    // What is there by the start's retry is another record (its own identity): the retry still names the clear's.
    const h = sheetOn({ witness: (n) => ({ exitCode: 0, stdout: `${n === 1 ? W1 : W2}\n` }) })
    await h.ready()
    const engine = h.engine as unknown as { process: { run: (argv: string[], init?: unknown) => Promise<unknown> } }
    const run = engine.process.run
    engine.process.run = async (argv, init) =>
      argv[2] === 'remove' && fails ? (h.calls.push({ op: 'process.run', args: argv }), { exitCode: 1, stdout: '', stderr: 'busy', isStdoutTruncated: false, isStderrTruncated: false }) : run(argv, init)
    await h.sessionEnd('clear')
    await h.settle()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ left: S1, leftWitness: W1 })
    fails = false
    await h.classicStart('clear', S2)
    expect(h.runs().filter((r) => r.startsWith('sheet witness'))).toHaveLength(1)
    expect(h.runs().filter((r) => r.startsWith('sheet remove'))).toEqual([
      `sheet remove --session ${S1} --cleared --witness ${W1} --clearing ${ENGINE_PID}`,
      `sheet remove --session ${S1} --cleared --witness ${W1} --clearing ${ENGINE_PID}`,
    ])
    expect(h.kept.get('sminos.sheet')).not.toHaveProperty('left')
    expect(h.kept.get('sminos.sheet')).not.toHaveProperty('leftWitness')
  })
})

describe('a /clear removes the record it witnessed (R1)', () => {
  const removals = (h: { runs: () => string[] }) => h.runs().filter((r) => r.startsWith('sheet remove') || r.startsWith('sheet witness'))

  test('the record is witnessed at the clear, before the removal waits behind the start in flight, and only that record goes', async () => {
    const g = gated(['start'])
    // Witnessed at the clear; a resume of the left session elsewhere has made another record by the time the removal runs.
    const h = sheetOn({ step: g.script, witness: (n) => ({ exitCode: 0, stdout: `${n === 1 ? W1 : W2}\n` }) })
    await h.start()
    void h.classicStart('startup')
    await h.settle()
    await h.sessionEnd('clear')
    await h.settle()
    expect(removals(h)).toEqual([`sheet witness --session ${S1}`])
    g.waiting.shift()?.release()
    await h.settle()
    expect(removals(h)).toEqual([`sheet witness --session ${S1}`, `sheet remove --session ${S1} --cleared --witness ${W1} --clearing ${ENGINE_PID}`])
  })

  test('with the engine pid not known, whether another process holds the record cannot be told: it is kept', async () => {
    const h = sheetOn({ enginePid: null })
    await h.ready()
    await h.sessionEnd('clear')
    await h.settle()
    expect(removals(h)).toEqual([`sheet witness --session ${S1}`])
    expect(h.kept.get('sminos.sheet')).toMatchObject({ left: S1 })
  })

  test('the process back in the session it left before the removal runs keeps its record', async () => {
    const g = gated(['start'])
    const h = sheetOn({ step: g.script })
    await h.start()
    void h.classicStart('startup')
    await h.settle()
    await h.sessionEnd('clear')
    await h.settle()
    void h.classicStart('resume', S1)
    await h.settle()
    g.waiting.shift()?.release()
    await h.settle()
    expect(removals(h)).toEqual([`sheet witness --session ${S1}`])
  })

  test('a record with no identity at the clear is kept', async () => {
    const h = sheetOn({ witness: () => ({ exitCode: 1 }) })
    await h.ready()
    await h.sessionEnd('clear')
    await h.settle()
    expect(removals(h)).toEqual([`sheet witness --session ${S1}`])
    expect(h.kept.get('sminos.sheet')).toMatchObject({ left: S1 })
  })

  test('no record at the clear and no start in flight: nothing to remove', async () => {
    const h = sheetOn({ witness: () => ({ exitCode: 3 }) })
    await h.ready()
    await h.sessionEnd('clear')
    await h.settle()
    expect(removals(h)).toEqual([`sheet witness --session ${S1}`])
    expect(h.kept.get('sminos.sheet')).not.toHaveProperty('left')
  })

  test('no record at the clear while its start is in flight: a record found after it lands is not proven the clear\'s, and is kept', async () => {
    const g = gated(['start'])
    const h = sheetOn({ step: g.script, witness: (n) => (n === 1 ? { exitCode: 3 } : { exitCode: 0, stdout: `${W2}\n` }) })
    await h.start()
    void h.classicStart('startup')
    await h.settle()
    await h.sessionEnd('clear')
    await h.settle()
    expect(removals(h)).toEqual([`sheet witness --session ${S1}`])
    g.waiting.shift()?.release()
    await h.settle()
    expect(removals(h)).toEqual([`sheet witness --session ${S1}`])
  })

  test('a start retry with no witness kept from the clear (a reload before it came) removes nothing', async () => {
    const h = sheetOn({ kept: new Map<string, unknown>([['sminos.sheet', { shape: 1, choice: 'sheet', runner: 'terminal', session: S1, left: S1 }]]) })
    await h.start()
    await h.classicStart('clear', S2)
    await h.settle()
    expect(removals(h)).toEqual([])
  })
})

describe('the other readers (M6): the ask snapshot (I13), the project log (I12)', () => {
  const read = view({
    seq: 4,
    open: [
      { id: 'q1', revision: 2, asker: 'main', header: 'Auth', question: 'Which method?', askedAt: '2026-11-24T10:00:00.000Z' },
      { id: 'q3', revision: 1, asker: { agentId: 'a1', name: 'reviewer' }, question: 'Theirs?', askedAt: '2026-11-24T10:00:01.000Z' },
    ],
    pending: [{ key: 'k1', id: 'q2', kind: 'answer', recipient: 'main', taken: false, acrossStop: false }],
    pendingCount: 2,
    answered: [{ id: 'q2', header: 'Ship', question: 'Ship today?', answer: '"Ship today?" → Yes. Their text: "after the review"' }],
    answeredCount: 3,
  })

  test("a view adopted writes the ask key as today's readers read it: the answered questions as answered asks, the count, the open ones apart", async () => {
    const h = sheetOn({ step: (event, n) => (event.event === 'start' ? ok(n) : ok(n, {}, { ...read, seq: n })) })
    await h.ready()
    expect(h.kept.get('sminos.ask')).toEqual({ shape: 2, asks: [], undelivered: [], isTurnRunning: false, isDialogUp: false, answered: 0, sheet: { open: [], owed: 0 } })
    await sheetNudge([])
    expect(h.kept.get('sminos.ask')).toEqual({
      shape: 2,
      asks: [{ id: 'sheet:q2', questions: [{ question: 'Ship today?', header: 'Ship', options: [], multiSelect: false }], status: 'answered', answer: '"Ship today?" → Yes. Their text: "after the review"' }],
      undelivered: [],
      isTurnRunning: false,
      isDialogUp: false,
      answered: 3,
      sheet: {
        open: [
          { id: 'q1', revision: 2, header: 'Auth', question: 'Which method?', asker: 'main' },
          { id: 'q3', revision: 1, question: 'Theirs?', asker: 'a1' },
        ],
        owed: 2,
      },
    })
  })

  test('isTurnRunning follows the main turn; a subagent\'s turn changes nothing; a session under today\'s tool is left to the ask', async () => {
    const h = sheetOn()
    await h.ready()
    await h.turnStart('t1')
    expect((h.kept.get('sminos.ask') as { isTurnRunning: boolean }).isTurnRunning).toBe(true)
    await h.turnStart('s1', 'a1')
    await h.turnComplete('s1', 'answer', 'a1')
    expect((h.kept.get('sminos.ask') as { isTurnRunning: boolean }).isTurnRunning).toBe(true)
    await h.turnComplete('t1')
    expect((h.kept.get('sminos.ask') as { isTurnRunning: boolean }).isTurnRunning).toBe(false)
    const today = harness({ env: SHEET_OFF, probe: ALIVE })
    await today.start()
    await today.turnStart('t1')
    expect((today.kept.get('sminos.ask') as { sheet?: unknown } | undefined)?.sheet).toBeUndefined()
  })

  test('a step that leaves the log owed orders the projection, not awaited and one at a time; one that owes nothing orders none', async () => {
    let release: () => void = () => {}
    const h = sheetOn({
      step: (event, n) => (event.event === 'call' ? ok(n, { result: 'Added q1.', owed: 1 }, { nextId: 2 }) : event.event === 'drain' ? ok(n, { owed: 2 }) : ok(n)),
      log: (n) => (n === 1 ? new Promise((resolve) => (release = () => resolve({ exitCode: 0 }))) : { exitCode: 0 }),
    })
    await h.ready()
    expect(h.runs().filter((r) => r.startsWith('sheet log'))).toEqual([])
    const asked = await h.ask({ ask: [{ question: 'Ship?' }] })
    expect(asked.result.result).toBe('Added q1.')
    expect(h.runs().filter((r) => r.startsWith('sheet log'))).toEqual([`sheet log --session ${S1}`])
    // Two more owing steps while the first projection runs: one more projection, after it.
    await sheetNudge([])
    await sheetNudge([])
    await h.settle()
    expect(h.runs().filter((r) => r.startsWith('sheet log'))).toHaveLength(1)
    release()
    await h.settle()
    expect(h.runs().filter((r) => r.startsWith('sheet log'))).toHaveLength(2)
  })

  test('a snapshot whose write the host refused is not taken as written: the same snapshot asked for again is written again', async () => {
    const h = sheetOn({ refuseSet: (key, n) => key === 'sminos.ask' && n === 1 })
    await h.ready()
    await h.settle()
    expect(h.kept.get('sminos.ask')).toBeUndefined()
    expect(h.logs()).toContain('sheet: the ask snapshot is not written: the host refused sminos.ask')
    await sheetNudge([])
    await h.settle()
    expect(h.kept.get('sminos.ask')).toEqual({ shape: 2, asks: [], undelivered: [], isTurnRunning: false, isDialogUp: false, answered: 0, sheet: { open: [], owed: 0 } })
    const writes = () => h.calls.filter((c) => c.op === 'state.set' && (c.args as { key: string }).key === 'sminos.ask').length
    expect(writes()).toBe(2)
    await sheetNudge([])
    await h.settle()
    expect(writes()).toBe(2)
  })

  test("a projection that fails says so in the debug log and is ordered again by the next step that owes", async () => {
    const h = sheetOn({ step: (event, n) => (event.event === 'call' ? ok(n, { result: 'Added q1.', owed: 1 }, { nextId: 2 }) : ok(n)), log: (n) => (n === 1 ? { exitCode: 75, stderr: 'busy' } : { exitCode: 0 }) })
    await h.ready()
    await h.ask({ ask: [{ question: 'Ship?' }] })
    await h.settle()
    expect(h.logs()).toContain('sheet: the project log was not written (exit 75: busy); the next step that owes it orders it again')
    await h.ask({ ask: [{ question: 'And?' }] })
    await h.settle()
    expect(h.runs().filter((r) => r.startsWith('sheet log'))).toHaveLength(2)
  })
})
