import { describe, expect, test, tier } from 'claude-code/testing'

import { PROOF_PROBE_MS, PROOF_PROBE_PAUSE_MS, SHEET_TOOL } from '../../hooks/mods/sheet-model'
import type { Probe } from '../../hooks/mods/sheet-model'
import { sheetNudge, sheetView } from '../../hooks/mods/sheet'
import { ALIVE, HOME, S1, S2, SHEET_OFF, SHEET_ON, gated, harness, linesOf, ok } from './sheet-harness'
import type { StepEvent, StepScript } from './sheet-harness'

tier('user')

/**
 * A conversation that moves (C8: MAWS's
 * docs/doperpowers/plans/2026-12-02-question-sheet-c8-moved-conversation.md,
 * M2 and §T6): the start that finds a move and adopts, the unsettled fork's
 * passes and the fallback, the fence of the session the conversation left,
 * and the seam's settlement. The session the harness runs is the successor
 * Y (S1) in every case but the fence's, where it is the keeper before.
 */

/** The session the conversation moved from: its record's storage session. */
const X = '5eed0000-0000-4000-8000-0000000000a1'
/** A third session: a later keeper. */
const Z = '5eed0000-0000-4000-8000-0000000000a3'
const NONE: Probe = { ...ALIVE, surface: null, surfaces: 0 }
const UNBOUND = 'not available in this mode: no session is bound in this process'
const CONTEXT = '[sheet v1] Your question sheet, after this conversation moved to a new session.\nq1 (revision 1) "Ship it?"\nNew ids continue from q2.'
const ADOPTED = { record: X, from: X, keeperGen: 1 }
/** X's record and its transcript beside Y's: a record is near. */
const NEAR = { [`${HOME}/sheet/${X}/state.json`]: '{}', [`/t/${X}.jsonl`]: '' }
const SEAM_AT = { record: X, keeperGen: 0, transcript: `/t/${X}.jsonl`, end: 4096, readAt: '2026-11-24T10:00:30.000Z' }
const FENCED = "Nothing done.\nNot done: this conversation's question sheet is kept by the session that continues it; a question asked here reaches nobody."

const adoptable = (over: Partial<NonNullable<Probe['move']>> = {}, base: Probe = NONE): Probe => ({ ...base, move: { storage: X, keeper: X, keeperGen: 0, due: 'adopt', ...over } })
/** A worker of the engine's background host, as a move's successor is started (C7). */
const BG = { CLAUDE_CODE_SESSION_KIND: 'bg' }
const moveArgs = (wait?: number) => ['--move', ...(wait === undefined ? [] : ['--wait', String(wait)]), '--transcript', `/t/${S1}.jsonl`]
const probesWithMove = (h: { runs: () => string[] }) => h.runs().filter((r) => r.startsWith('sheet probe') && r.includes('--move'))
const steps = (h: { steps: StepEvent[] }, event: string) => h.steps.filter((s) => s.event === event)

/** An envelope for `keys`, answered, in I7's form. */
function envelope(keys: readonly string[], recipient: 'main' | { agentId: string } = 'main') {
  const block = { v: 1, keys, answered: keys.map((_, i) => ({ id: `q${i + 1}`, revision: 1, picks: [], text: 'yes', images: [] })), dismissed: [] }
  const text = [...(recipient === 'main' ? [] : ['From the human, through the question tool, not from your coordinator: answers to questions you put on the sheet.']), '[sheet v1] The human answered questions on your sheet.', `<sheet-delivery>${JSON.stringify(block)}</sheet-delivery>`].join('\n')
  return { recipient, keys: [...keys], text, wakes: true, more: false }
}

/** A step that adopts at a start asking for a move, as the step answers one; every other step a view of the adopted record. */
const adopting: StepScript = (event, n) =>
  event.event === 'start' && (event.start as { move?: boolean }).move === true
    ? ok(n, { context: CONTEXT, start: { empty: null, before: ['k1'], beforeCount: 1, imported: [], adopted: ADOPTED } }, { record: X, keeperGen: 1 })
    : ok(n, event.event === 'start' ? { start: { empty: 'fork', before: [], beforeCount: 0, imported: [] } } : {}, { record: X, keeperGen: 1 })

/** A step whose start adopts only while `row()` says X's row is written; every other step a view naming no record. */
const adoptingOnce =
  (row: () => boolean): StepScript =>
  (event, n) =>
    event.event === 'start' && row() && (event.start as { move?: boolean }).move === true ? adopting(event, n) : ok(n, event.event === 'call' ? { result: 'Added q1.' } : {})

/** Y, a fork near X's record, chosen with the classic SessionStart after session.start: the source is waited for, then taken for a fork's. */
async function forkStarts(h: ReturnType<typeof harness>) {
  const starting = h.start()
  await h.settle()
  await h.elapse(250)
  await starting
  await h.settle()
}

describe('the choice finds a move (N10, N14; §T6)', () => {
  test('a fork whose probe answers adoption due takes the sheet with the setting off and no surface alive; its start asks for the move and adopts', async () => {
    const h = harness({ files: NEAR, env: { ...BG, ...SHEET_OFF }, probes: (argv) => (argv.includes('--move') ? adoptable() : NONE), step: adopting })
    await forkStarts(h)
    expect(probesWithMove(h)).toEqual([`sheet probe --session ${S1} --cwd /work ${moveArgs(3000).join(' ')}`])
    expect(h.logs()).toContain("sheet: sheet (terminal): a moved conversation's sheet is adopted")
    expect(h.registered().map((r) => r.name)).toEqual(['AskUserQuestion'])
    const classic = (await h.classicStart('fork')) as { additionalContext?: string[] }
    await h.settle()
    // The adopter's SessionStart returns the context, with X's questions.
    expect(classic.additionalContext).toContain(CONTEXT)
    expect(steps(h, 'start')[0]).toMatchObject({ start: { source: 'fork', move: true, transcript: `/t/${S1}.jsonl` } })
    expect(h.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', session: S1, started: S1, record: X, keeperGen: 1, move: 'none' })
    // The record's inbox is the one the timer stats; every step but a start carries the record and its generation.
    h.files.set(`${HOME}/sheet/${X}/inbox.jsonl`, '{"v":1}\n')
    await h.tick()
    expect(steps(h, 'drain').at(-1)).toMatchObject({ record: X, keeperGen: 1 })
    // Adopted at the start: no pass asks again.
    await h.elapse(120_000)
    expect(probesWithMove(h)).toHaveLength(1)
    // The SessionStart carried it: no route carries it again.
    expect(((await h.prompt('hello')) as { context?: string[] }).context ?? []).not.toContain(CONTEXT)
  })

  test("a start that asks for the move carries the running agents, so the adopted record's inbox it drains gives a running subagent its answer (N7); a list not read leaves it as it was", async () => {
    const agents = [{ id: 'a1', description: 'reviewer', type: 'general-purpose', status: 'running' }]
    const h = harness({ files: NEAR, agents, probes: (argv) => (argv.includes('--move') ? adoptable() : NONE), step: adopting })
    await forkStarts(h)
    await h.classicStart('fork')
    await h.settle()
    expect(steps(h, 'start')[0]).toMatchObject({ start: { move: true }, agents: { running: ['a1'], direct: true } })
    const unread = harness({ files: NEAR, probes: (argv) => (argv.includes('--move') ? adoptable() : NONE), step: adopting })
    const engine = unread.engine as unknown as { agent: { list: () => Promise<unknown> } }
    engine.agent.list = () => Promise.reject(new Error(UNBOUND))
    await forkStarts(unread)
    await unread.classicStart('fork')
    await unread.settle()
    expect(steps(unread, 'start')[0]).toMatchObject({ start: { move: true } })
    expect(steps(unread, 'start')[0]!.agents).toBeUndefined()
    expect(unread.kept.get('sminos.sheet')).toMatchObject({ record: X, keeperGen: 1, move: 'none' })
  })

  test("a session.start before the classic SessionStart, its path not given by the engine yet: the path is the SessionStart's, waited for within the source's wait; one never given is no \"nothing near\"", async () => {
    for (const late of [true, false]) {
      const h = harness({ files: NEAR, probes: (argv) => (argv.includes('--move') ? adoptable() : NONE), step: adopting })
      const engine = h.engine as unknown as { session: { info: () => Promise<unknown> } }
      engine.session.info = () => Promise.reject(new Error(UNBOUND))
      const starting = h.start()
      await h.settle()
      if (late) await h.classicStart('fork')
      else await h.elapse(250)
      await starting
      await h.settle()
      const probes = probesWithMove(h)
      expect(probes).toHaveLength(1)
      if (late) {
        expect(probes[0]).toContain(`--transcript /t/${S1}.jsonl`)
      } else {
        expect(probes[0]).not.toContain('--transcript')
        expect(h.logs()).toContain("sheet: this session's transcript path is not known: a record may be near, and the start looks for a move")
      }
    }
  })

  test('an adoption whose SessionStart returned before its answer tells the conversation by a notice (N12): the idle prompt carries it above the envelope, once', async () => {
    let isReady = false
    const pending = [{ key: 'k1', id: 'q1', kind: 'answer' as const, recipient: 'main' as const, taken: false, acrossStop: false }]
    const step: StepScript = (event, n) => {
      if (!isReady || event.event === 'start') return adopting(event, n)
      return ok(n, {}, { record: X, keeperGen: 1, ready: [envelope(['k1'])], pending, pendingCount: 1 })
    }
    const h = harness({ files: NEAR, probes: (argv) => (argv.includes('--move') ? adoptable() : NONE), step })
    await h.classicStart('fork')
    await h.start()
    await h.settle()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ started: S1, record: X })
    // An answer is put: the record's inbox grows, the check drains, and the idle route opens.
    isReady = true
    h.files.set(`${HOME}/sheet/${X}/inbox.jsonl`, '{"v":1}\n')
    await h.tick()
    await h.hop()
    expect(h.submits).toHaveLength(1)
    expect(h.submits[0]!.startsWith(`${CONTEXT}\n\n[sheet v1] The human answered questions on your sheet.`)).toBe(true)
    // Once: neither a prompt nor a call's result carries it again.
    expect(((await h.prompt('hello')) as { context?: string[] }).context ?? []).not.toContain(CONTEXT)
    expect(h.submits.join('\n').split(CONTEXT)).toHaveLength(2)
  })

  test("a start asks the step for a move only where the choice found one could be (N10): not with no record near, nor for a fork under MAWS's proof", async () => {
    const far = harness({ env: SHEET_ON, probe: ALIVE })
    await far.start()
    await far.classicStart('fork')
    await far.settle()
    expect(steps(far, 'start')).toHaveLength(1)
    expect(steps(far, 'start')[0]!.start).not.toHaveProperty('move')
    const maws = harness({ env: { MAWS_QUESTION_SHEET: `2:${S1}` }, files: NEAR, probe: ALIVE })
    await maws.classicStart('fork')
    await maws.start(false)
    await maws.settle()
    expect((maws.kept.get('sminos.sheet') as { runner: string }).runner).toBe('maws')
    expect(steps(maws, 'start')).toHaveLength(1)
    expect(steps(maws, 'start')[0]!.start).not.toHaveProperty('move')
  })

  test('the source is waited for at most 250 ms, then the start is a fork\'s; a resume looks once, without the wait', async () => {
    const h = harness({ files: NEAR, env: BG, probes: () => NONE })
    const starting = h.start()
    await h.settle()
    expect(h.runs()).toEqual([])
    await h.elapse(249)
    expect(h.runs()).toEqual([])
    await h.elapse(1)
    await starting
    expect(probesWithMove(h)).toEqual([`sheet probe --session ${S1} --cwd /work ${moveArgs(3000).join(' ')}`])
    const resumed = harness({ files: NEAR, probes: () => NONE })
    await resumed.classicStart('resume')
    await resumed.start()
    expect(probesWithMove(resumed)).toEqual([`sheet probe --session ${S1} --cwd /work ${moveArgs().join(' ')}`])
  })

  test('no probe for a startup or a clear, nor for a fork or a resume with no record near; a pointer\'s session beside counts as near', async () => {
    for (const source of ['startup', 'clear']) {
      // The setting off, so that no probe for the surfaces runs either.
      const h = harness({ env: SHEET_OFF, files: NEAR, probes: () => NONE })
      await h.classicStart(source)
      await h.start()
      // No sminos process; a resume of today's tool still reads its own asks (ask.tsx's search).
      expect(h.runs().filter((r) => r.startsWith('sheet '))).toEqual([])
    }
    for (const source of ['fork', 'resume']) {
      // X's record without its transcript beside Y's, and a transcript with no record: nothing near.
      const h = harness({ env: SHEET_OFF, files: { [`${HOME}/sheet/${X}/state.json`]: '{}', [`/t/${Z}.jsonl`]: '' }, probes: () => NONE })
      await h.classicStart(source)
      await h.start()
      expect(h.runs().filter((r) => r.startsWith('sheet '))).toEqual([])
    }
    const pointed = harness({ files: { [`${HOME}/sheet/.keepers/${Z}`]: `${X}\n`, [`/t/${Z}.jsonl`]: '' }, probes: () => NONE })
    await pointed.classicStart('fork')
    await pointed.start()
    expect(probesWithMove(pointed)).toHaveLength(1)
  })

  test("a fork's choice of today's tool after it asked writes its evidence before the choice returns; a resume's does not, nor a fork's with no record near", async () => {
    const h = harness({ files: NEAR, probes: () => NONE })
    await h.classicStart('fork')
    await h.start()
    expect((h.kept.get('sminos.sheet') as { choice: string }).choice).toBe('today')
    expect(h.files.has(`${HOME}/sheet/.today/${S1}`)).toBe(true)
    const resumed = harness({ files: NEAR, probes: () => NONE })
    await resumed.classicStart('resume')
    await resumed.start()
    expect(resumed.files.has(`${HOME}/sheet/.today/${S1}`)).toBe(false)
    const far = harness({ probes: () => NONE })
    await far.classicStart('fork')
    await far.start()
    expect(far.files.has(`${HOME}/sheet/.today/${S1}`)).toBe(false)
  })

  test("a resumed session the probe names a predecessor takes today's tool, its record untouched; under MAWS's proof the same is none, and a role not read is no sheet", async () => {
    const pred: Probe = { ...NONE, role: 'predecessor', storage: X, keeper: Z }
    const h = harness({ record: true, env: SHEET_ON, probe: { ...pred, surface: ALIVE.surface } })
    await h.classicStart('resume')
    await h.start()
    await h.settle()
    expect(h.logs()).toContain(`sheet: today: this conversation's sheet is kept by ${Z.slice(0, 8)}`)
    expect(h.steps).toEqual([])
    const maws = harness({ record: true, env: { MAWS_QUESTION_SHEET: `2:${S1}` }, probe: { ...NONE, role: 'predecessor', storage: S1, successor: Z } })
    await maws.start(false)
    expect(maws.logs()).toContain(`sheet: none: this conversation moved on to ${Z.slice(0, 8)}`)
    expect((maws.kept.get('sminos.sheet') as { choice: string }).choice).toBe('none')
    // A role not read is asked again within PROOF_PROBE_MS (C7), then is none.
    const unread = harness({ record: true, env: { MAWS_QUESTION_SHEET: `2:${S1}` }, probe: { ...NONE, role: 'unknown', unknown: 'state.json is not a file' } })
    const starting = unread.start(false)
    // Each pause is a timer set once the ask before it answered: settled, then passed, one pause at a time.
    for (let waited = 0; waited <= PROOF_PROBE_MS; waited += PROOF_PROBE_PAUSE_MS) {
      await unread.settle()
      await unread.elapse(PROOF_PROBE_PAUSE_MS)
    }
    await starting
    expect((unread.kept.get('sminos.sheet') as { choice: string }).choice).toBe('none')
    expect(unread.runs().filter((r) => r.startsWith('sheet probe'))).toHaveLength(Math.ceil(PROOF_PROBE_MS / PROOF_PROBE_PAUSE_MS))
    expect(unread.logs()).toContain("sheet: the probe could not read this conversation's place on its sheet (state.json is not a file): asked again")
    // One that reads a role on a later ask is the sheet, as a keeper's.
    let n = 0
    const late = harness({ record: true, env: { MAWS_QUESTION_SHEET: `2:${S1}` }, probes: () => (n++ === 0 ? { ...NONE, role: 'unknown', unknown: 'state.json is not a file' } : { ...NONE, record: true, role: 'keeper', storage: S1 }) })
    const lateStarting = late.start(false)
    await late.settle()
    await late.elapse(PROOF_PROBE_PAUSE_MS)
    await lateStarting
    expect(late.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', runner: 'maws' })
    expect(late.runs().filter((r) => r.startsWith('sheet probe'))).toHaveLength(2)
  })
})

describe("an unsettled fork's passes (N11, N13)", () => {
  test('passes at 5, 15 and 60 s whatever they answer, then none; a fork that asked for no move makes none', async () => {
    const h = harness({ files: NEAR, probes: () => NONE })
    await h.classicStart('fork')
    await h.start()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ choice: 'today', move: 'unsettled' })
    const passes = () => probesWithMove(h).length - 1
    await h.elapse(4_999)
    expect(passes()).toBe(0)
    await h.elapse(1)
    expect(passes()).toBe(1)
    await h.elapse(10_000)
    expect(passes()).toBe(2)
    await h.elapse(45_000)
    expect(passes()).toBe(3)
    expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'none' })
    await h.elapse(600_000)
    expect(passes()).toBe(3)
    const far = harness({ probes: () => NONE })
    await far.classicStart('fork')
    await far.start()
    await far.elapse(600_000)
    // The choice's one probe for the surfaces (the setting's default, on), and no pass.
    expect(far.runs()).toEqual([`sheet probe --session ${S1} --cwd /work`])
  })

  test("a late pass's start adopts or does nothing (N11): held back since its probe, it changes nothing and the schedule goes on probing", async () => {
    let row = false
    const step: StepScript = (event, n) =>
      event.event === 'start' && (event.start as { adoptOnly?: boolean }).adoptOnly === true
        ? ok(n, { held: 'waits: the surface standin does not read keepers' })
        : ok(n, event.event === 'call' ? { result: 'Added q1.' } : {})
    const h = harness({ env: SHEET_ON, files: NEAR, probes: (argv) => (argv.includes('--move') ? (row ? adoptable({}, ALIVE) : ALIVE) : ALIVE), step })
    await h.classicStart('fork')
    await h.start()
    await h.settle()
    row = true
    await h.elapse(5_000)
    expect(steps(h, 'start')).toHaveLength(2)
    expect(steps(h, 'start')[1]).toMatchObject({ start: { source: 'resume', move: true, adoptOnly: true } })
    expect(h.logs()).toContain('sheet: the adoption found due was held back: waits: the surface standin does not read keepers')
    expect(h.kept.get('sminos.sheet')).toMatchObject({ started: S1, move: 'unsettled' })
    await h.elapse(10_000)
    await h.elapse(45_000)
    await h.elapse(60_000)
    // At 15 s, 60 s, then each 60 s while the last was held back.
    expect(steps(h, 'start')).toHaveLength(5)
    expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'unsettled' })
  })

  test('past those, one each 60 s only while the last said waits; a reload resumes the schedule from its start', async () => {
    let waits = true
    const probes = (argv: readonly string[]) => (argv.includes('--move') ? (waits ? adoptable({ due: 'fallback', why: 'today', waits: 'an earlier sminos daemon runs' }) : NONE) : NONE)
    const h = harness({ files: NEAR, probes })
    await h.classicStart('fork')
    await h.start()
    expect(h.logs()).toContain(`sheet: a move from ${X.slice(0, 8)} waits: an earlier sminos daemon runs`)
    await h.elapse(60_000)
    await h.elapse(120_000)
    expect(probesWithMove(h).length - 1).toBe(5)
    waits = false
    await h.elapse(60_000)
    await h.elapse(600_000)
    expect(probesWithMove(h).length - 1).toBe(6)
    // A reload of an unsettled fork: the passes begin again at 5 s.
    const first = harness({ files: NEAR, probes: () => NONE })
    await first.classicStart('fork')
    await first.start()
    const reloaded = harness({ kept: first.kept, files: NEAR, probes: () => NONE })
    await reloaded.start()
    await reloaded.elapse(5_000)
    expect(probesWithMove(reloaded)).toHaveLength(1)
  })

  test('a fallback found due at a pass: the history before the row is searched for every key, and the event names the keys searched and found with its evidence; a search that failed orders none, and the next pass orders it', async () => {
    let isSearchFailing = true
    const searched: string[][] = []
    const fallback = adoptable({ due: 'fallback', why: 'today', seam: { ...SEAM_AT, keys: ['k1', 'k2'] } })
    const h = harness({
      files: NEAR,
      probes: (argv, n) => (argv.includes('--move') && n > 1 ? fallback : NONE),
      exec: (argv) => (searched.push([...argv]), isSearchFailing ? { exitCode: 2, stdout: '' } : { exitCode: 0, stdout: '{"kind":"tool.call","keys":["k1"]}\n' }),
      step: (event, n) => (event.event === 'fallback' ? JSON.stringify({ ok: true, fallback: { record: X, why: 'today', withdrew: ['q1'], notDelivered: ['k2'] } }) : ok(n)),
    })
    await h.classicStart('fork')
    await h.start()
    await h.elapse(5_000)
    expect(searched).toHaveLength(1)
    expect(searched[0]?.slice(4)).toEqual(['--', `/t/${X}.jsonl`, '--end=4096', 'k1', 'k2'])
    expect(steps(h, 'fallback')).toEqual([])
    isSearchFailing = false
    await h.elapse(10_000)
    expect(steps(h, 'fallback')).toEqual([
      { event: 'fallback', session: S1, readAt: SEAM_AT.readAt, searched: ['k1', 'k2'], landed: ['k1'], record: X, keeperGen: 0, transcript: `/t/${X}.jsonl`, end: 4096, runner: 'terminal', cwd: '/work' },
    ])
    expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'none' })
    expect(h.logs()).toContain(`sheet: the sheet of ${X.slice(0, 8)} fell back (today): 1 withdrawn, 1 not delivered`)
  })

  test('a fallback refused as drifted probes again at once; a failed read of the move keeps the schedule going, never taken for no move', async () => {
    const fallback = adoptable({ due: 'fallback', why: 'today', seam: { ...SEAM_AT, keys: [] } })
    let refusals = 1
    const h = harness({
      files: NEAR,
      probes: (argv, n) => (!argv.includes('--move') ? NONE : n === 1 ? { ...NONE, move: null, moveUnread: 'the record could not be read' } : fallback),
      step: (event, n) => (event.event !== 'fallback' ? ok(n) : refusals-- > 0 ? JSON.stringify({ ok: false, code: 'drifted', error: 'moved' }) : JSON.stringify({ ok: true, fallback: { record: X, why: 'today', withdrew: [], notDelivered: [] } })),
    })
    await h.classicStart('fork')
    await h.start()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'unsettled' })
    await h.elapse(5_000)
    expect(steps(h, 'fallback')).toHaveLength(2)
    expect(probesWithMove(h)).toHaveLength(3)
    expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'none' })
  })

  test('a call made while the probe says a move waits is followed by a pass, and the fallback once nothing waits', async () => {
    let waits: string | undefined = 'an earlier module runs ' + X.slice(0, 8)
    const h = harness({
      env: SHEET_ON,
      files: NEAR,
      probes: (argv) => (argv.includes('--move') ? adoptable({ due: 'fallback', why: 'asked', ...(waits !== undefined && { waits }), seam: { ...SEAM_AT, keys: [] } }, ALIVE) : ALIVE),
      step: (event, n) => (event.event === 'fallback' ? JSON.stringify({ ok: true, fallback: { record: X, why: 'asked', withdrew: ['q1'], notDelivered: [] } }) : event.event === 'call' ? ok(n, { result: 'Added q1.' }) : ok(n)),
    })
    await h.classicStart('fork')
    await h.start()
    await h.settle()
    // The surface made it the sheet; the move waits.
    expect(h.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', move: 'unsettled', started: S1 })
    waits = undefined
    await h.ask({ ask: [{ question: 'Which?' }] })
    await h.settle()
    expect(steps(h, 'fallback')).toHaveLength(1)
    expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'none' })
  })

  test('adoption found at a pass: a start that asks for the move, its context on the next route; never while a call is in flight', async () => {
    let row = false
    const call = gated(['call'], adoptingOnce(() => row))
    const h = harness({ env: SHEET_ON, files: NEAR, probes: (argv) => (argv.includes('--move') ? (row ? adoptable({}, ALIVE) : ALIVE) : ALIVE), step: call.script })
    await h.classicStart('fork')
    await h.start()
    await h.settle()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ choice: 'sheet', move: 'unsettled', started: S1 })
    row = true
    const asking = h.ask({ ask: [{ question: 'Which?' }] })
    await h.settle()
    await h.elapse(5_000)
    // A call is in flight: no adopting start is ordered.
    expect(steps(h, 'start')).toHaveLength(1)
    call.waiting.splice(0).forEach((w) => w.release())
    await asking
    await h.settle()
    await h.settle()
    // The pass that waited on the call goes once it is done.
    expect(steps(h, 'start')).toHaveLength(2)
    expect(steps(h, 'start')[1]).toMatchObject({ start: { source: 'resume', move: true } })
    expect(h.kept.get('sminos.sheet')).toMatchObject({ started: S1, record: X, keeperGen: 1, move: 'none' })
    const prompt = (await h.prompt('hello')) as { context?: string[] }
    expect(prompt.context).toContain(CONTEXT)
  })

  test("a late pass's start whose answer was lost, ordered again by the next check, adopts: its context still a notice on the next route, without a reload (N12)", async () => {
    let row = false
    let lateStarts = 0
    const base = adoptingOnce(() => row)
    const step: StepScript = (event, n) =>
      event.event === 'start' && (event.start as { adoptOnly?: boolean }).adoptOnly === true && lateStarts++ === 0
        ? JSON.stringify({ ok: false, code: 'busy', error: "the sheet's lock was not had in 5 s" })
        : base(event, n)
    const h = harness({ env: SHEET_ON, files: NEAR, probes: (argv) => (argv.includes('--move') ? (row ? adoptable({}, ALIVE) : ALIVE) : ALIVE), step })
    await h.classicStart('fork')
    await h.start()
    await h.settle()
    row = true
    await h.elapse(5_000)
    expect(steps(h, 'start')).toHaveLength(2)
    expect(h.kept.get('sminos.sheet')).toMatchObject({ starting: { adoptOnly: true }, move: 'unsettled' })
    await h.tick()
    await h.settle()
    const starts = steps(h, 'start')
    expect(starts).toHaveLength(3)
    expect((starts[2]!.start as { nonce?: string }).nonce).toBe((starts[1]!.start as { nonce?: string }).nonce)
    expect(h.kept.get('sminos.sheet')).toMatchObject({ started: S1, record: X, keeperGen: 1, move: 'none' })
    const prompt = (await h.prompt('hello')) as { context?: string[] }
    expect(prompt.context).toContain(CONTEXT)
  })
})

describe('identity across a late adoption (§T6)', () => {
  test("a drain of the former record refused as stale before the late adoption's answer: the adoption is the work's, and its context a notice on the next route (N12)", async () => {
    let row = false
    const base = adoptingOnce(() => row)
    const held: ((out?: string) => void)[] = []
    let isHolding = false
    let lateStarts = 0
    const step: StepScript = (event, n) => {
      // The late pass's start: a resume's that asks for the move (the fork's own start came first).
      const isLate = event.event === 'start' && (event.start as { source?: string; move?: boolean }).source === 'resume' && (event.start as { move?: boolean }).move === true
      if ((isHolding && event.event === 'drain') || (isLate && lateStarts++ === 0)) {
        return new Promise<string>((resolve) => held.push((out) => resolve(out ?? (base(event, n) as string))))
      }
      return base(event, n)
    }
    const h = harness({ env: SHEET_ON, files: NEAR, probes: (argv) => (argv.includes('--move') ? (row ? adoptable({}, ALIVE) : ALIVE) : ALIVE), step })
    await h.classicStart('fork')
    await h.start()
    await h.settle()
    isHolding = true
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n')
    await h.tick()
    expect(held).toHaveLength(1)
    isHolding = false
    row = true
    await h.elapse(5_000)
    expect(held).toHaveLength(2)
    const [drained, adopted] = held.splice(0)
    drained!(JSON.stringify({ ok: false, code: 'stale', error: 'the record moved on', record: X, keeperGen: 1 }))
    await h.settle()
    adopted!()
    await h.settle()
    await h.tick()
    await h.settle()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ started: S1, record: X, keeperGen: 1, move: 'none' })
    expect(sheetView()).toMatchObject({ record: X, keeperGen: 1 })
    const prompt = (await h.prompt('hello')) as { context?: string[] }
    expect(prompt.context).toContain(CONTEXT)
  })

  for (const order of ['the drain first', 'the adoption first'] as const) {
    test(`a drain of the session's former record in flight across a late adoption, ${order}: the new work holds only the adopted record's view, nothing fenced, the late reply changing nothing`, async () => {
      let row = false
      const drains = gated(['drain'], adoptingOnce(() => row))
      const h = harness({ env: SHEET_ON, files: NEAR, probes: (argv) => (argv.includes('--move') ? (row ? adoptable({}, ALIVE) : ALIVE) : ALIVE), step: drains.script })
      await h.classicStart('fork')
      await h.start()
      await h.settle()
      // A drain of Y's own record goes out and waits.
      h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n')
      await h.tick()
      expect(drains.waiting).toHaveLength(1)
      const late = JSON.stringify({ ok: true, seq: 99, view: { ...JSON.parse(ok(99)).view, record: S1, keeperGen: 0, open: [{ id: 'q9', revision: 1, asker: 'main', question: 'Old?', askedAt: '2026-11-24T10:00:00.000Z' }] }, effects: { applied: [], skipped: 0, verdicts: {}, owed: 0 } })
      if (order === 'the drain first') drains.waiting.splice(0).forEach((w) => w.release(late))
      row = true
      await h.elapse(5_000)
      if (order === 'the adoption first') drains.waiting.splice(0).forEach((w) => w.release(late))
      await h.settle()
      expect(h.kept.get('sminos.sheet')).toMatchObject({ record: X, keeperGen: 1, move: 'none' })
      expect(sheetView()).toMatchObject({ record: X, keeperGen: 1 })
      expect(sheetView()?.open).toEqual([])
      expect(h.logs().some((line) => line.includes('nothing is drained or handed over from here'))).toBe(false)
    })
  }
})

describe('the fence (N6)', () => {
  /** X, under the sheet and started, holding a view whose envelope for the main conversation waits on the idle route. */
  async function keeperBefore(step: StepScript, agents: { id: string; description: string; type: string; status: string }[] = []) {
    const h = harness({ env: SHEET_ON, probe: ALIVE, step, agents })
    await h.start()
    await h.classicStart('startup')
    await h.settle()
    return h
  }
  const refusal = JSON.stringify({ ok: false, code: 'not-keeper', error: `${S1}'s question sheet is kept by ${Z}`, keeper: Z, keeperGen: 1 })

  test("after a not-keeper answer no route reserves, the next tick orders nothing, a call answers the fence's text, and the band is gone", async () => {
    let fenced = false
    const h = await keeperBefore((event, n) => (fenced && event.event === 'drain' ? refusal : ok(n, {}, { open: [{ id: 'q1', revision: 1, asker: 'main', question: 'Which?', askedAt: '2026-11-24T10:00:00.000Z' }] })))
    fenced = true
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n')
    await h.tick()
    expect(h.logs()).toContain(`sheet: this conversation's question sheet is kept by ${Z.slice(0, 8)}, the session that continues it: nothing is drained or handed over from here`)
    expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'fenced' })
    const before = h.steps.length
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n{"v":1}\n')
    await h.tick()
    expect(h.steps.length).toBe(before)
    const asked = await h.ask({ ask: [{ question: 'Which?' }] })
    expect(asked.result.result).toBe(FENCED)
    expect(h.steps.length).toBe(before)
    const prompt = (await h.prompt('hello')) as { context?: string[] }
    expect(prompt.context ?? []).toEqual([])
    expect(linesOf(await h.render('AbovePrompt', { hasSurvey: false }))).toEqual([])
    expect(h.submits).toEqual([])
  })

  test("a call whose own step is refused by the fence answers the fence's text at once, with no settle", async () => {
    for (const code of ['not-keeper', 'fell-back'] as const) {
      const answer = code === 'not-keeper' ? refusal : JSON.stringify({ ok: false, code, error: `${S1}'s conversation moved on to ${Z}`, successor: Z })
      const h = await keeperBefore((event, n) => (event.event === 'call' ? answer : ok(n)))
      const asked = await h.ask({ ask: [{ question: 'Which?' }] })
      expect(asked.result.result).toBe(FENCED)
      expect(steps(h, 'settle')).toEqual([])
      expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'fenced' })
    }
  })

  test('a fresh launch whose engine binds the session after its start answered is not fenced by an early refusal: only a session a read worked for can leave', async () => {
    let bound = false
    const h = harness({ env: SHEET_ON, probe: ALIVE, step: (_, n) => ok(n) })
    const engine = h.engine as unknown as { agent: { list: () => Promise<unknown> } }
    engine.agent.list = () => (bound ? Promise.resolve([]) : Promise.reject(new Error(UNBOUND)))
    await h.start()
    await h.classicStart('startup')
    await h.settle()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ started: S1 })
    expect(await sheetNudge(['k1'])).toMatchObject({ ok: true })
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n')
    await h.tick()
    await h.settle()
    expect(h.logs()).not.toContain('sheet: no session is bound in this process: nothing is drained or handed over from here')
    expect((h.kept.get('sminos.sheet') as { move?: string }).move).toBeUndefined()
    bound = true
    const drains = steps(h, 'drain').length
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n{"v":1}\n')
    await h.tick()
    await h.settle()
    expect(steps(h, 'drain').length).toBeGreaterThan(drains)
    expect(h.kept.get('sminos.sheet')).toMatchObject({ bound: S1 })
    // Once a read has worked for the session, its refusal is a move, after a reload too.
    bound = false
    const reloaded = harness({ env: SHEET_ON, probe: ALIVE, kept: h.kept, step: (_, n) => ok(n) })
    const again = reloaded.engine as unknown as { agent: { list: () => Promise<unknown> } }
    again.agent.list = () => Promise.reject(new Error(UNBOUND))
    await reloaded.start()
    await reloaded.settle()
    expect(reloaded.kept.get('sminos.sheet')).toMatchObject({ move: 'fenced' })
  })

  test("a read issued for the session before a /clear, answering after the next session's start, proves nothing of that session: it stays unproven until its own read works", async () => {
    const h = await keeperBefore((_, n) => ok(n))
    expect(h.kept.get('sminos.sheet')).toMatchObject({ session: S1, bound: S1 })
    const engine = h.engine as unknown as { agent: { list: () => Promise<unknown> } }
    const held: { session: string; settle: (fails: boolean) => void }[] = []
    let current = S1
    engine.agent.list = () => {
      const session = current
      return new Promise((resolve, reject) => held.push({ session, settle: (fails) => (fails ? reject(new Error(UNBOUND)) : resolve([])) }))
    }
    // X's read in flight: a nudge's.
    const nudged = sheetNudge(['k1'])
    await h.settle()
    expect(held.map((r) => r.session)).toEqual([S1])
    await h.sessionEnd('clear')
    await h.settle()
    current = S2
    await h.classicStart('clear', S2)
    await h.settle()
    expect(h.kept.get('sminos.sheet')).toMatchObject({ session: S2, started: S2 })
    // X's read answers now that Y has started.
    held.shift()!.settle(false)
    await nudged
    await h.settle()
    expect(h.kept.get('sminos.sheet')).not.toHaveProperty('bound')
    // Y's own reads refused as unbound: no move, since none worked for Y.
    held.splice(0).forEach((r) => r.settle(true))
    engine.agent.list = () => Promise.reject(new Error(UNBOUND))
    expect(await sheetNudge(['k2'])).toMatchObject({ ok: true })
    expect((h.kept.get('sminos.sheet') as { move?: string }).move).toBeUndefined()
    engine.agent.list = () => Promise.resolve([])
    expect(await sheetNudge(['k3'])).toMatchObject({ ok: true })
    expect(h.kept.get('sminos.sheet')).toMatchObject({ session: S2, bound: S2 })
  })

  test('with the read refused as unbound before a drain for a grown inbox or a nudge, no step is ordered and the module is fenced; a read that fails another way drains as today', async () => {
    for (const how of ['tick', 'nudge'] as const) {
      const h = await keeperBefore((_, n) => ok(n))
      const engine = h.engine as unknown as { agent: { list: () => Promise<unknown> } }
      engine.agent.list = () => Promise.reject(new Error(UNBOUND))
      const before = h.steps.length
      h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n')
      if (how === 'tick') await h.tick()
      else expect(await sheetNudge(['k1'])).toMatchObject({ ok: false, code: 'no-sheet' })
      expect(h.steps.length).toBe(before)
      expect(h.logs()).toContain('sheet: no session is bound in this process: nothing is drained or handed over from here')
      expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'fenced' })
    }
    const h = await keeperBefore((_, n) => ok(n))
    const engine = h.engine as unknown as { agent: { list: () => Promise<unknown> } }
    engine.agent.list = () => Promise.reject(new Error('the agents could not be listed'))
    const before = h.steps.length
    h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n')
    await h.tick()
    expect(steps(h, 'drain').length).toBeGreaterThan(0)
    expect(h.steps.length).toBeGreaterThan(before)
    expect((h.kept.get('sminos.sheet') as { move?: string }).move).toBeUndefined()
  })

  test('a reload whose session is no longer bound in this process drains nothing: its first check reads the engine first, and is fenced', async () => {
    const h = await keeperBefore((_, n) => ok(n))
    const reloaded = harness({ env: SHEET_ON, probe: ALIVE, kept: h.kept, step: (_, n) => ok(n) })
    const engine = reloaded.engine as unknown as { agent: { list: () => Promise<unknown> } }
    engine.agent.list = () => Promise.reject(new Error(UNBOUND))
    await reloaded.start()
    await reloaded.settle()
    expect(reloaded.steps).toEqual([])
    expect(reloaded.logs()).toContain('sheet: no session is bound in this process: nothing is drained or handed over from here')
    expect(reloaded.kept.get('sminos.sheet')).toMatchObject({ move: 'fenced' })
    expect(await sheetNudge(['k1'])).toMatchObject({ ok: false })
    expect(reloaded.steps).toEqual([])
  })

  test('refused as unbound between a reservation and its hop: an idle reservation and a send are each let go, nothing submitted or sent', async () => {
    const A1 = { id: 'a1', description: 'reviewer', type: 'general', status: 'running' }
    for (const recipient of ['main', { agentId: 'a1' }] as const) {
      let isReady = false
      const h = await keeperBefore((_, n) => ok(n, {}, isReady ? { ready: [envelope(['k1'], recipient)], pending: [{ key: 'k1', id: 'q1', kind: 'answer', recipient, taken: false, acrossStop: false }], pendingCount: 1 } : {}), [A1])
      await h.hop()
      isReady = true
      const engine = h.engine as unknown as { agent: { list: () => Promise<unknown> } }
      const list = engine.agent.list
      // The check's read before its drain works; the one at the hop is refused.
      let reads = 0
      engine.agent.list = () => (++reads > 1 ? Promise.reject(new Error(UNBOUND)) : list())
      h.files.set(`${HOME}/sheet/${S1}/inbox.jsonl`, '{"v":1}\n')
      await h.tick()
      expect(h.submits).toEqual([])
      expect(h.sends).toEqual([])
      expect(h.logs()).toContain('sheet: a reserved envelope is let go: no session is bound in this process')
      expect(h.kept.get('sminos.sheet')).toMatchObject({ move: 'fenced' })
    }
  })
})

describe('the seam (N7)', () => {
  const SEAM = { transcript: `/t/${X}.jsonl`, end: 4096, keys: ['k1', 'k2'], count: 2 }

  /** Y keeping X's record, whose steps answer the seam until it is settled. */
  function seamed(exec: (argv: readonly string[]) => { exitCode: number; stdout: string; isStdoutTruncated?: boolean } | Promise<{ exitCode: number; stdout: string }>, seam: (event: StepEvent) => typeof SEAM | undefined) {
    return harness({
      files: NEAR,
      probes: (argv) => (argv.includes('--move') ? adoptable() : NONE),
      exec,
      step: (event, n) => {
        const s = seam(event)
        const base = JSON.parse(adopting(event, n) as string) as { effects: Record<string, unknown> }
        return JSON.stringify({ ...base, effects: { ...base.effects, ...(s !== undefined && { seam: s }) } })
      },
    })
  }

  test('a key in a route\'s row before the row lands, the rest are cleared; the search stops at the row', async () => {
    let isHeld = true
    const searched: string[][] = []
    const h = seamed(
      (argv) => (searched.push([...argv]), { exitCode: 0, stdout: '{"kind":"prompt.submit","keys":["k1"]}\n' }),
      (event) => (isHeld && event.event !== 'cleared' && event.event !== 'landed' ? SEAM : undefined),
    )
    await forkStarts(h)
    await h.classicStart('fork')
    await h.settle()
    isHeld = false
    expect(searched[0]?.slice(4)).toEqual(['--', `/t/${X}.jsonl`, '--end=4096', 'k1', 'k2'])
    expect(steps(h, 'landed').map((s) => s.keys)).toEqual([['k1']])
    expect(steps(h, 'cleared').map((s) => s.keys)).toEqual([['k2']])
  })

  for (const [what, exec] of [
    ['exits 2', () => ({ exitCode: 2, stdout: '' })],
    ['rejects', () => Promise.reject(new Error('perl did not start'))],
    ['is cut', () => ({ exitCode: 0, stdout: '{"kind":"tool.call","keys":["k1"]}\n{"kind"', isStdoutTruncated: true })],
  ] as const) {
    test(`a search that ${what} settles nothing, and is made again after 30 s`, async () => {
      let n = 0
      const h = seamed(() => (n++ === 0 ? exec() : { exitCode: 1, stdout: '' }), (event) => (event.event === 'cleared' ? undefined : SEAM))
      await forkStarts(h)
      await h.classicStart('fork')
      await h.settle()
      expect(steps(h, 'landed')).toEqual([])
      expect(steps(h, 'cleared')).toEqual([])
      await h.elapse(30_000)
      expect(steps(h, 'cleared').map((s) => s.keys)).toEqual([['k1', 'k2']])
    })
  }

  test('a seam with no transcript is no evidence: nothing is searched or settled', async () => {
    const searched: string[][] = []
    const h = seamed((argv) => (searched.push([...argv]), { exitCode: 1, stdout: '' }), () => ({ ...SEAM, transcript: '', end: 0 }))
    await forkStarts(h)
    await h.classicStart('fork')
    await h.settle()
    expect(searched).toEqual([])
    expect(steps(h, 'landed')).toEqual([])
    expect(steps(h, 'cleared')).toEqual([])
  })

  test('more than 200 held keys are settled over successive answers', async () => {
    const all = Array.from({ length: 250 }, (_, i) => `k${String(i).padStart(4, '0')}`)
    const settled = new Set<string>()
    const h = seamed(
      () => ({ exitCode: 1, stdout: '' }),
      (event) => {
        ;((event.keys as string[] | undefined) ?? []).forEach((key) => event.event === 'cleared' && settled.add(key))
        const left = all.filter((key) => !settled.has(key))
        return left.length === 0 ? undefined : { ...SEAM, keys: left.slice(0, 200), count: left.length }
      },
    )
    await forkStarts(h)
    await h.classicStart('fork')
    await h.settle()
    expect(steps(h, 'cleared').map((s) => (s.keys as string[]).length)).toEqual([200, 50])
    expect(settled.size).toBe(250)
  })

  test('a late reply, holding the seam as it was before a newer answer, changes nothing: more than 200 held keys are all settled, whatever moment it comes (N7)', async () => {
    const all = Array.from({ length: 250 }, (_, i) => `k${String(i).padStart(4, '0')}`)
    for (let k = 0; k < 30; k++) {
      const settled = new Set<string>()
      const seamNow = () => {
        const left = all.filter((key) => !settled.has(key))
        return left.length === 0 ? undefined : { ...SEAM, keys: left.slice(0, 200), count: left.length }
      }
      let isDrainHeld = false
      let late: (() => void) | undefined
      let searching: (() => void) | undefined
      const step: StepScript = (event, n) => {
        if (event.event === 'cleared') ((event.keys as string[] | undefined) ?? []).forEach((key) => settled.add(key))
        const seam = seamNow()
        const base = JSON.parse(adopting(event, n) as string) as { effects: Record<string, unknown> }
        const stdout = JSON.stringify({ ...base, effects: { ...base.effects, ...(seam !== undefined && { seam }) } })
        if (event.event === 'drain' && isDrainHeld) {
          isDrainHeld = false
          return new Promise<string>((resolve) => (late = () => resolve(stdout)))
        }
        if (event.event === 'cleared' && late !== undefined) {
          // The drain's reply, older than this one, comes k microtask turns after it is given.
          const release = late
          late = undefined
          let turns = Promise.resolve()
          for (let i = 0; i < k; i++) turns = turns.then(() => {})
          void turns.then(release)
        }
        return stdout
      }
      let searches = 0
      const h = harness({
        files: NEAR,
        probes: (argv) => (argv.includes('--move') ? adoptable() : NONE),
        step,
        exec: () => (searches++ === 0 ? new Promise((resolve) => (searching = () => resolve({ exitCode: 1, stdout: '' }))) : { exitCode: 1, stdout: '' }),
      })
      await forkStarts(h)
      await h.classicStart('fork')
      await h.settle()
      // A drain goes out while the seam's first search runs, and its reply is held.
      isDrainHeld = true
      void sheetNudge([])
      await h.settle()
      searching?.()
      await h.settle()
      await h.settle()
      expect({ k, settled: settled.size }).toEqual({ k, settled: 250 })
    }
  })
})

describe('the tool name the fence and the choice keep', () => {
  test('the sheet stays the tool registered once adopted, under the sheet\'s name', async () => {
    const h = harness({ files: NEAR, probes: (argv) => (argv.includes('--move') ? adoptable() : NONE), step: adopting })
    await h.classicStart('fork')
    await h.start()
    expect(h.registered().map((r) => r.name)).toEqual(['AskUserQuestion'])
    const asked = await h.ask({ ask: [{ question: 'Which?' }] })
    expect(asked.result.result).not.toBe(FENCED)
    expect(SHEET_TOOL).toBe('mcp__sminos__AskUserQuestion')
  })
})
