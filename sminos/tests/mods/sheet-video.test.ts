import { describe, expect, test, tier } from 'claude-code/testing'

import { sheetForTests } from '../../hooks/mods/sheet'
import { NOT_A_VIDEO_NAME, VIDEO_REFUSED, binaryRefusalOf, unreadClause } from '../../hooks/mods/sheet-model'
import { HOME, S1, act, recordedRead, sheetOn } from './sheet-harness'
import type { RecordedRead } from './sheet-harness'

/**
 * A video on a question, the module's half (C9's Track V; docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md,
 * M4's Proves): every Read here is one M0's probe recorded on engine build 2.1.337 (sheet-video-reads.ts), answered
 * byte for byte with what the probe module's own hook on Read saw of it, run through the sheet's own hooks. The
 * step's half is test_sheet_video.py; the module against the real step is test-sheet-step.sh.
 */

tier('user')

/** The scratch folders M0's cells were launched in. */
const PA = '/private/tmp/qc9-pa-jU5G6H/work'
const PB = '/private/tmp/qc9-pb-hh6rYk/work'
const TPA = '/private/tmp/qc9-tpa-w6Sw91/work'
const TPB = '/private/tmp/qc9-tpb-4Dbxt1/work'
const AU = '/private/tmp/qc9-au-OJjf3d/work'
const WD = '/private/tmp/qc9-wd-dtUZmn'
const TYPES = ['mp4', 'mov', 'webm'] as const

const pathOf = (key: string) => act(key).spec.path as string
/** Read's own words for a file the act's call was refused as (the step's `readRefusal`). */
const wordsOf = (key: string) => binaryRefusalOf(act(key).call) as string
const same = (path: string) => path
const staged = (h: ReturnType<typeof sheetOn>, id: string) => h.staged(`${HOME}/sheet/.staging/${S1}/${id}/call.json`).entries as Record<string, unknown>[]
const video = (path: string, readRefusal: string) => ({ ok: true, kind: 'video', path, readRefusal })
const refused = (path: string, reason: string) => ({ refused: unreadClause(path, reason) })
/** One entry a reference, each asked as its own question. */
const askEach = (paths: readonly string[]) => ({ ask: paths.map((path, i) => ({ question: `Reference ${i + 1}?`, references: [{ path }] })) })
const readsOf = (h: ReturnType<typeof sheetOn>) => h.calls.filter((c) => c.op === 'tool.call').map((c) => (c.args as { file_path: string }).file_path)
const checksOf = (h: ReturnType<typeof sheetOn>) => h.calls.filter((c) => c.op === 'tool.check').map((c) => (c.args as { file_path: string }).file_path)

describe('a recording, through the real Read call (§S3)', () => {
  test('each type, in both kinds of session and with the module outside a guard or inside it, is named in its entry by its resolved path and Read\'s words; nothing of it is staged, and its step is given 60 s', async () => {
    for (const [cell, root] of [['prov-a', PA], ['prov-b', PB], ['t-prov-a', TPA], ['t-prov-b', TPB]] as const) {
      const keys = [1, 9, 17].map((n) => `${cell}/${n}`)
      const h = sheetOn({ root, resolve: same, recorded: Object.fromEntries(keys.map((k) => [pathOf(k), recordedRead(k)])) })
      await h.ready()
      const { id } = await h.ask({ ask: [{ question: 'Which recording shows it?', references: keys.map((k) => ({ path: pathOf(k) })) }] })
      expect(staged(h, id)).toEqual([{ file: 'entry-1.json', captures: keys.map((k) => video(pathOf(k), wordsOf(k))) }])
      expect(keys.map(wordsOf)).toEqual(TYPES.map((t) => `This tool cannot read binary files. The file appears to be a binary .${t} file. Use a skill for this file type if one is available, or a shell command or script that can read the format.`))
      const dir = `${HOME}/sheet/.staging/${S1}/${id}`
      expect(h.writes().map((w) => w.path)).toEqual([`${dir}/entry-1.json`, `${dir}/call.json`])
      expect(h.stepWaits.at(-1)).toBe(60_000)
    }
  })

  test('a reference Read answers as a text makes the calls it made before this child, the hook dispatched and nothing of the route read; a call that names no video waits as before', async () => {
    const path = pathOf('auth/26')
    const h = sheetOn({ root: AU, resolve: same, recorded: { [path]: recordedRead('auth/26', 'auth/25') } })
    await h.ready()
    const { id } = await h.ask({ ask: [{ question: 'The control?', references: [{ path }] }] })
    const ops = h.calls.filter((c) => ['tool.check', 'tool.call', 'session.root', 'session.version', 'settings.read'].includes(c.op) || (c.op === 'fs.stat' && c.args === path))
    expect(ops.map((c) => c.op)).toEqual(['tool.check', 'tool.call', 'fs.stat'])
    expect(staged(h, id)).toEqual([{ file: 'entry-1.json', captures: [{ ok: true, kind: 'text', startLine: 1, numLines: 2, totalLines: 2, abs: path, size: 5, mtimeMs: 1763900000000, file: 'ref-1-1' }] }])
    expect(h.files.get(`${HOME}/sheet/.staging/${S1}/${id}/ref-1-1`)).toBe('AU-CTL ptlog mp4\n')
    expect(h.stepWaits.at(-1)).toBe(20_000)
  })

  test('a recording that names a line range is refused', async () => {
    const path = pathOf('prov-a/1')
    const h = sheetOn({ root: PA, resolve: same, recorded: { [path]: recordedRead('prov-a/1') } })
    await h.ready()
    const { id } = await h.ask({ ask: [{ question: 'Lines?', references: [{ path, lines: [1, 2] }] }] })
    expect(staged(h, id)).toEqual([refused(path, VIDEO_REFUSED.lines)])
  })

  test("a text under a recording's name is a video candidate, which the step judges by its bytes; a recording under a text's name is captured as the text Read gave", async () => {
    const env = pathOf('auth/70')
    const rec = pathOf('auth/68')
    const h = sheetOn({ root: AU, resolve: same, recorded: { [env]: recordedRead('auth/70', 'auth/69'), [rec]: recordedRead('auth/68', 'auth/67') } })
    await h.ready()
    const { id } = await h.ask(askEach([env, rec]))
    const entries = staged(h, id)
    expect(entries[0]).toEqual({ file: 'entry-1.json', captures: [video(env, wordsOf('auth/70'))] })
    expect((entries[1] as { captures: { kind: string }[] }).captures.map((c) => c.kind)).toEqual(['text'])
    expect(h.files.get(`${HOME}/sheet/.staging/${S1}/${id}/ref-2-1`)).toBe((act('auth/68').call as { result: { file: { content: string } } }).result.file.content)
  })
})

describe('the decisions a recording carries (V1, A2, A3)', () => {
  test("a guard's check, a guard's call and a deny rule each refuse it with their reason; a settings PreToolUse hook that denies refuses the text and not the recording, the limit as it is", async () => {
    for (const [t, type] of TYPES.entries()) {
      // M0's auth cell: each decider an arm of four acts a type, the check and the call of the control, then of the recording.
      const arm = (base: number, recording: boolean) => {
        const at = base + 4 * t + (recording ? 2 : 0)
        return { path: pathOf(`auth/${at}`), read: recordedRead(`auth/${at + 1}`, `auth/${at}`), check: act(`auth/${at}`).check as { reason?: string }, call: act(`auth/${at + 1}`).call as { deny?: string } }
      }
      const gchk = arm(1, true)
      const gcall = arm(13, true)
      const ptlog = arm(25, true)
      const ptdeny = arm(37, true)
      const ruledeny = arm(49, true)
      const ptdenyText = arm(37, false)
      const ptlogText = arm(25, false)
      const all = [gchk, gcall, ptlog, ptdeny, ruledeny, ptdenyText, ptlogText]
      const h = sheetOn({ root: AU, resolve: same, recorded: Object.fromEntries(all.map((a) => [a.path, a.read])) })
      await h.ready()
      const { id } = await h.ask(askEach(all.map((a) => a.path)))
      const entries = staged(h, id)
      expect(entries[0]).toEqual(refused(gchk.path, gchk.check.reason as string))
      expect(entries[1]).toEqual(refused(gcall.path, gcall.call.deny as string))
      expect(entries[2]).toEqual({ file: 'entry-3.json', captures: [video(ptlog.path, wordsOf(`auth/${25 + 4 * t + 3}`))] })
      expect(entries[3]).toEqual({ file: 'entry-4.json', captures: [video(ptdeny.path, wordsOf(`auth/${37 + 4 * t + 3}`))] })
      expect(entries[4]).toEqual(refused(ruledeny.path, ruledeny.check.reason as string))
      expect(entries[5]).toEqual(refused(ptdenyText.path, ptdenyText.call.deny as string))
      expect((entries[6] as { captures: { kind: string }[] }).captures.map((c) => c.kind)).toEqual(['text'])
      expect([type, gchk.check.reason, ruledeny.check.reason?.startsWith('Permission to read')]).toEqual([type, `QC9GUARD: the check denies au-gchk-${type}.${type}`, true])
      // A path the check refused is never read.
      expect(readsOf(h)).not.toContain(gchk.path)
      expect(readsOf(h)).not.toContain(ruledeny.path)
    }
  })
})

describe('whose refusal it is (§S3, step 4; A3)', () => {
  test("each forgery M0 recorded is refused: a redirect and a call the hook never saw as not shown to be Read's own, a link answering in the engine's place with the host's own error; core's own answer to this path given back is taken; a redirect to a text is captured as that text", async () => {
    for (const [cell, root] of [['prov-a', PA], ['prov-b', PB]] as const) {
      const n = [2, 3, 4, 5, 6, 7, 8, 26, 27, 28, 29]
      const keys = n.map((i) => `${cell}/${i}`)
      const h = sheetOn({ root, resolve: same, recorded: Object.fromEntries(keys.map((k) => [pathOf(k), recordedRead(k)])) })
      await h.ready()
      const { id } = await h.ask(askEach(keys.map(pathOf)))
      const entries = staged(h, id)
      const byKey = Object.fromEntries(keys.map((k, i) => [k, entries[i]]))
      const hostError = (k: string) => refused(pathOf(k), ((act(k).call as { text: string }).text).trim())
      expect(byKey[`${cell}/2`]).toEqual(refused(pathOf(`${cell}/2`), VIDEO_REFUSED.own))
      for (const i of [3, 4, 5, 6, 7, 26, 27]) expect(byKey[`${cell}/${i}`]).toEqual(hostError(`${cell}/${i}`))
      expect(byKey[`${cell}/8`]).toEqual({ file: 'entry-7.json', captures: [video(pathOf(`${cell}/8`), wordsOf(`${cell}/8`))] })
      expect((byKey[`${cell}/28`] as { captures: { kind: string }[] }).captures.map((c) => c.kind)).toEqual(['text'])
      expect(h.files.get(`${HOME}/sheet/.staging/${S1}/${id}/ref-10-1`)).toBe('PV-TR-TARGET the text a redirect hands the engine\n')
      expect(byKey[`${cell}/29`]).toEqual(refused(pathOf(`${cell}/29`), VIDEO_REFUSED.own))
    }
  })

  test('each of the four conditions failing alone refuses the entry with the clause, and nothing of it reaches the staging', async () => {
    const path = pathOf('prov-a/1')
    const plain = recordedRead('prov-a/1')
    const hook = plain.own[0] as RecordedRead['own'][number]
    const engine = hook.trace.at(-1) as { received: Record<string, unknown>; returned: Record<string, unknown> }
    const other = `${PA}/pv-other.mp4`
    const withEngine = (over: Record<string, unknown>): RecordedRead => ({ ...plain, own: [{ ...hook, trace: [...hook.trace.slice(0, -1), { ...engine, ...over }] }] })
    const variants: [string, RecordedRead][] = [
      ['not dispatched', { ...plain, own: [] }],
      ['dispatched twice', { ...plain, own: [hook, hook] }],
      // Counted as entered: a second dispatch whose `next` never settles, or rejects, is still a second.
      ['dispatched twice, the second never settling', { ...plain, own: [hook, { ...hook, settles: 'never' }] }],
      ['dispatched twice, the second rejecting', { ...plain, own: [hook, { ...hook, settles: 'rejects' }] }],
      ['dispatched once, rejecting', { ...plain, own: [{ ...hook, settles: 'rejects' }] }],
      ['handed another path', { ...plain, own: [{ ...hook, received: { ...hook.received, file_path: other } }] }],
      ['a trace that ends at a link', { ...plain, own: [{ ...hook, trace: hook.trace.slice(0, -1) }] }],
      ["the engine's entry holding another path", withEngine({ received: { ...engine.received, file_path: other } })],
      ["the engine's returned not the refusal", withEngine({ returned: { isError: true, ref: 1, result: 'Error: File does not exist.', text: '<tool_use_error>File does not exist.</tool_use_error>' } })],
      ["$.tool.call's answer differing from it", { ...plain, call: { ...(plain.call as object), context: ['a link added this'] } }],
    ]
    for (const [what, read] of variants) {
      const h = sheetOn({ root: PA, resolve: same, recorded: { [path]: read } })
      await h.ready()
      const { id } = await h.ask({ ask: [{ question: 'A?', references: [{ path }] }, { question: 'B?' }] })
      expect([what, staged(h, id)]).toEqual([what, [refused(path, VIDEO_REFUSED.own), { file: 'entry-2.json', captures: [] }]])
      expect([what, h.writes().map((w) => w.path.split('/').at(-1))]).toEqual([what, ['entry-2.json', 'call.json']])
    }
  })
})

describe("a link: both paths get both decisions (V3, A4's module half; §S3, step 8's note)", () => {
  const links = (path: string) => ({ [pathOf('auth/71')]: pathOf('auth/73'), [pathOf('auth/75')]: pathOf('auth/77'), [pathOf('auth/79')]: pathOf('auth/81') })[path] ?? path

  test("a link to an allowed recording is taken at the resolved path, with Read's words for the path asked; a link to a recording a guard denies is refused with the guard's reason; a denied name that leads to an allowed recording is refused by its name", async () => {
    const recorded = {
      [pathOf('auth/71')]: recordedRead('auth/72', 'auth/71'),
      [pathOf('auth/73')]: recordedRead('auth/74', 'auth/73'),
      [pathOf('auth/75')]: recordedRead('auth/76', 'auth/75'),
      [pathOf('auth/77')]: recordedRead('auth/78', 'auth/77'),
      [pathOf('auth/79')]: recordedRead('auth/80', 'auth/79'),
    }
    const h = sheetOn({ root: AU, resolve: links, recorded })
    await h.ready()
    const { id } = await h.ask(askEach([pathOf('auth/71'), pathOf('auth/75'), pathOf('auth/79')]))
    const entries = staged(h, id)
    expect(act('auth/71').stat?.realPath).toBe(pathOf('auth/73'))
    expect(entries[0]).toEqual({ file: 'entry-1.json', captures: [video(pathOf('auth/73'), wordsOf('auth/72'))] })
    expect(entries[1]).toEqual(refused(pathOf('auth/75'), VIDEO_REFUSED.link((act('auth/77').check as { reason: string }).reason)))
    expect(entries[2]).toEqual(refused(pathOf('auth/79'), (act('auth/79').check as { reason: string }).reason))
    expect(checksOf(h)).toEqual([pathOf('auth/71'), pathOf('auth/73'), pathOf('auth/75'), pathOf('auth/77'), pathOf('auth/79')])
    expect(readsOf(h)).toEqual([pathOf('auth/71'), pathOf('auth/73'), pathOf('auth/75')])
  })

  test("a link whose resolved path the check answers ask is refused; a recording that is no link costs the two calls it costs today", async () => {
    const asked = `${AU}/lk-ask.mp4`
    const askedTo = `${AU}/lk-ask-target.mp4`
    const plain = pathOf('auth/28')
    const recorded = {
      [asked]: recordedRead('auth/72', 'auth/71', asked),
      [askedTo]: recordedRead('auth/74', 'wd/2', askedTo),
      [plain]: recordedRead('auth/28', 'auth/27'),
    }
    const h = sheetOn({ root: AU, resolve: (p) => ({ [asked]: askedTo })[p] ?? p, recorded })
    await h.ready()
    const { id } = await h.ask(askEach([asked, plain]))
    const entries = staged(h, id)
    // The check's answer of M0's for a path outside the project, `ask` (a reason names the path it was given for).
    expect(entries[0]).toEqual(refused(asked, VIDEO_REFUSED.link((act('wd/2').check as { reason: string }).reason)))
    expect(entries[1]).toEqual({ file: 'entry-2.json', captures: [video(plain, wordsOf('auth/28'))] })
    expect(checksOf(h).filter((p) => p === plain)).toHaveLength(1)
    expect(readsOf(h).filter((p) => p === plain)).toHaveLength(1)
  })

  test("a link to a file under no video's name raises no second check or Read and is refused; one to a recording under another video's name gets both pairs and keeps the first Read's words; one to a text under a video's name is Read's refusal, for the step's bytes to judge", async () => {
    const toText = `${AU}/a-text.mp4`
    const text = `${AU}/b.txt`
    const toWebm = `${AU}/a-webm.mp4`
    const webm = `${AU}/b.webm`
    const toEnv = `${AU}/a-env.mp4`
    const env = `${AU}/b.mp4`
    const recorded = {
      [toText]: recordedRead('auth/72', 'auth/71', toText),
      [text]: recordedRead('auth/26', 'auth/25', text),
      [toWebm]: recordedRead('auth/72', 'auth/71', toWebm),
      [webm]: recordedRead('prov-a/17', undefined, webm),
      [toEnv]: recordedRead('auth/72', 'auth/71', toEnv),
      [env]: recordedRead('auth/70', 'auth/69', env),
    }
    const h = sheetOn({ root: AU, resolve: (p) => ({ [toText]: text, [toWebm]: webm, [toEnv]: env })[p] ?? p, recorded })
    await h.ready()
    const { id } = await h.ask(askEach([toText, toWebm, toEnv]))
    const entries = staged(h, id)
    expect(entries[0]).toEqual(refused(toText, VIDEO_REFUSED.link(NOT_A_VIDEO_NAME)))
    // The webm's own Read is refused in .webm's words; the capture keeps Read's words for the path the agent wrote.
    expect(wordsOf('prov-a/17')).not.toBe(wordsOf('auth/72'))
    expect(entries[1]).toEqual({ file: 'entry-2.json', captures: [video(webm, wordsOf('auth/72'))] })
    expect(entries[2]).toEqual({ file: 'entry-3.json', captures: [video(env, wordsOf('auth/72'))] })
    expect(checksOf(h)).toEqual([toText, toWebm, webm, toEnv, env])
    expect(readsOf(h)).toEqual([toText, toWebm, webm, toEnv, env])
  })
})

describe('the builds the route is on for (V18)', () => {
  test("on a build outside the list, and with the build unreadable, a recording that would pass everything else is refused with the clause, its hook's observations not consulted; a text is captured as ever", async () => {
    for (const version of ['2.1.338', null]) {
      const plain = pathOf('prov-a/1')
      const redirect = pathOf('prov-a/2')
      const textPath = `${PA}/notes.txt`
      const h = sheetOn({ root: PA, resolve: same, version, recorded: { [plain]: recordedRead('prov-a/1'), [redirect]: recordedRead('prov-a/2'), [textPath]: recordedRead('auth/26', 'auth/25', textPath) } })
      await h.ready()
      const { id } = await h.ask(askEach([plain, redirect, textPath]))
      const entries = staged(h, id)
      expect([version, entries[0], entries[1]]).toEqual([version, refused(plain, VIDEO_REFUSED.build), refused(redirect, VIDEO_REFUSED.build)])
      expect((entries[2] as { captures: { kind: string }[] }).captures.map((c) => c.kind)).toEqual(['text'])
    }
  })

  test('two candidates at once share one read of the build; a read that fails is read again by the next candidate, and one that succeeded is kept', async () => {
    const one = pathOf('prov-a/1')
    const two = pathOf('prov-a/9')
    const three = pathOf('prov-a/17')
    const recorded = { [one]: recordedRead('prov-a/1'), [two]: recordedRead('prov-a/9'), [three]: recordedRead('prov-a/17') }
    let release = () => {}
    const held = new Promise<void>((resolve) => (release = resolve))
    const h = sheetOn({ root: PA, resolve: same, recorded, version: async () => (await held, '2.1.337') })
    await h.ready()
    const a = h.ask(askEach([one]))
    await h.settle()
    const b = h.ask(askEach([two]))
    await h.settle()
    // Both wait on the one read of the build, held.
    expect(h.calls.filter((c) => c.op === 'tool.call')).toHaveLength(2)
    release()
    const [x, y] = await Promise.all([a, b])
    expect(h.calls.filter((c) => c.op === 'session.version')).toHaveLength(1)
    expect([staged(h, x.id), staged(h, y.id)]).toEqual([[{ file: 'entry-1.json', captures: [video(one, wordsOf('prov-a/1'))] }], [{ file: 'entry-1.json', captures: [video(two, wordsOf('prov-a/9'))] }]])

    const failing = sheetOn({ root: PA, resolve: same, recorded, version: async (n) => (n === 1 ? Promise.reject(new Error('not yet')) : '2.1.337') })
    await failing.ready()
    const first = await failing.ask(askEach([one]))
    const second = await failing.ask(askEach([two]))
    const third = await failing.ask(askEach([three]))
    expect(staged(failing, first.id)).toEqual([refused(one, VIDEO_REFUSED.build)])
    expect(staged(failing, second.id)).toEqual([{ file: 'entry-1.json', captures: [video(two, wordsOf('prov-a/9'))] }])
    expect(staged(failing, third.id)).toEqual([{ file: 'entry-1.json', captures: [video(three, wordsOf('prov-a/17'))] }])
    expect(failing.calls.filter((c) => c.op === 'session.version')).toHaveLength(2)
  })

  test('the build is read once, and only for a candidate', async () => {
    const one = pathOf('prov-a/1')
    const two = pathOf('prov-a/9')
    const h = sheetOn({ root: PA, resolve: same, recorded: { [one]: recordedRead('prov-a/1'), [two]: recordedRead('prov-a/9') } })
    await h.ready()
    await h.ask({ ask: [{ question: 'No reference?' }] })
    expect(h.calls.filter((c) => c.op === 'session.version')).toHaveLength(0)
    await h.ask(askEach([one]))
    await h.ask(askEach([two]))
    expect(h.calls.filter((c) => c.op === 'session.version')).toHaveLength(1)
  })
})

describe("the session's places (V3, A2)", () => {
  const settings = { permissions: act('wd/1').dirs?.settingsPermissions }
  const out = pathOf('wd/2')
  const added = `${WD}/added/wd-added.mp4`
  const live = pathOf('wd/9')
  const inside = `${WD}/work/in.mp4`

  test("with the check answering allow for each, a recording outside, one through a link inside that resolves outside, and one under a directory added while the session runs are refused; one under a directory the settings add is taken; a text outside is captured as today", async () => {
    const text = pathOf('wd-allow/2').split('/private/tmp/qc9-wa-B2vtbI').join(WD)
    const recorded = {
      [out]: recordedRead('wd/2', 'wd-allow/1', out),
      [added]: recordedRead('wd/2', 'wd/4', added),
      [live]: recordedRead('wd/2', 'wd/9', live),
      [inside]: recordedRead('wd/2', 'wd/4', inside),
      [text]: recordedRead('auth/26', 'wd-allow/2', text),
    }
    expect(act('wd-allow/1').check).toEqual({ decision: 'allow', rule: 'Read' })
    const h = sheetOn({ root: `${WD}/work`, settings, resolve: (p) => (p === inside ? out : p), recorded })
    await h.ready()
    const { id } = await h.ask(askEach([out, inside, live, added, text]))
    const entries = staged(h, id)
    expect(entries.slice(0, 3)).toEqual([refused(out, VIDEO_REFUSED.outside), refused(inside, VIDEO_REFUSED.outside), refused(live, VIDEO_REFUSED.outside)])
    // The link inside that leads outside is judged by its place before anything is asked of where it leads.
    expect([checksOf(h).filter((p) => p === out), readsOf(h).filter((p) => p === out)]).toEqual([[out], [out]])
    expect(entries[3]).toEqual({ file: 'entry-4.json', captures: [video(added, wordsOf('wd/2'))] })
    expect((entries[4] as { captures: { kind: string }[] }).captures.map((c) => c.kind)).toEqual(['text'])
    expect(h.calls.filter((c) => c.op === 'settings.read').length).toBeGreaterThan(0)
  })

  test("the launch folder decides, not the shell's: a recording named from a folder the shell moved to outside is refused, one named from a folder inside is taken", async () => {
    const sub = `${WD}/work/sub/rec.mp4`
    const recorded = { [out]: recordedRead('wd/2', 'wd-allow/1', out), [sub]: recordedRead('wd/2', 'wd/4', sub) }
    for (const [cwd, path, want] of [[`${WD}/outside`, out, refused('wd-out.mp4', VIDEO_REFUSED.outside)], [`${WD}/work/sub`, sub, { file: 'entry-1.json', captures: [video(sub, wordsOf('wd/2'))] }]] as const) {
      const h = sheetOn({ root: `${WD}/work`, cwd, settings, resolve: same, recorded })
      await h.ready()
      const { id } = await h.ask({ ask: [{ question: 'Here?', references: [{ path: path.split('/').at(-1) as string }] }] })
      expect(staged(h, id)).toEqual([want])
    }
  })

  test("with the session's folder unreadable, or resolving to no absolute path, every video is refused", async () => {
    const unresolved = (dir: string) => (p: string) => (p === dir ? undefined : p)
    for (const [root, resolve] of [[null, same], [`${WD}/work`, unresolved(`${WD}/work`)]] as const) {
      const h = sheetOn({ root, settings, resolve, recorded: { [added]: recordedRead('wd/2', 'wd/4', added) } })
      await h.ready()
      const { id } = await h.ask(askEach([added]))
      expect([root, staged(h, id)]).toEqual([root, [refused(added, VIDEO_REFUSED.folder)]])
    }
  })

  test("a recording whose own path is not there or resolves to no absolute path is refused as no regular file, not sent to be copied; a directory the settings add that resolves to none is no directory of the session's", async () => {
    const recorded = { [inside]: recordedRead('wd/2', 'wd/4', inside), [added]: recordedRead('wd/2', 'wd/4', added) }
    const cases = [
      ['no realPath', inside, { resolve: (p: string) => (p === inside ? undefined : p) }, VIDEO_REFUSED.unresolved],
      ['a relative realPath', inside, { resolve: (p: string) => (p === inside ? 'relative/real' : p) }, VIDEO_REFUSED.unresolved],
      ['a stat that fails (a missing file Read refused by its name)', inside, { resolve: same, statFails: (p: string) => p === inside }, VIDEO_REFUSED.unresolved],
      ['a settings directory with no realPath', added, { resolve: (p: string) => (p === `${WD}/added` ? undefined : p) }, VIDEO_REFUSED.outside],
    ] as const
    for (const [what, path, over, reason] of cases) {
      const h = sheetOn({ root: `${WD}/work`, settings, recorded, ...over })
      await h.ready()
      const { id } = await h.ask(askEach([path]))
      expect([what, staged(h, id)]).toEqual([what, [refused(path, reason)]])
      expect([what, checksOf(h)]).toEqual([what, [path]])
    }
  })
})

describe("the sheet's Reads, one at a time (§S3, step 4's first condition)", () => {
  /** The first Read of `path` held in flight until the test lets it go; every other Read goes at once. */
  const holding = (path: string) => {
    let release = () => {}
    let isHeld = false
    return {
      holdRead: (read: string) => (read !== path || isHeld ? undefined : ((isHeld = true), new Promise<void>((resolve) => (release = resolve)))),
      release: () => release(),
    }
  }

  test('two calls at once, each naming a recording, the same recording, or one a text and one a recording: the second Read waits for the first, and each is told by its own evidence', async () => {
    const mp4 = pathOf('prov-a/1')
    const mov = pathOf('prov-a/9')
    const text = `${PA}/notes.txt`
    const recorded = { [mp4]: recordedRead('prov-a/1'), [mov]: recordedRead('prov-a/9'), [text]: recordedRead('auth/26', 'auth/25', text) }
    for (const [first, second] of [[mp4, mov], [mp4, mp4], [text, mp4], [mp4, text]] as const) {
      const gate = holding(first)
      const h = sheetOn({ root: PA, resolve: same, recorded, holdRead: gate.holdRead })
      await h.ready()
      const one = h.ask({ ask: [{ question: 'First?', references: [{ path: first }] }] })
      await h.settle()
      const two = h.ask({ ask: [{ question: 'Second?', references: [{ path: second }] }] })
      await h.settle()
      expect([first, second, readsOf(h)]).toEqual([first, second, [first]])
      gate.release()
      const [a, b] = await Promise.all([one, two])
      expect(readsOf(h)).toEqual([first, second])
      const kind = (path: string) => (path === text ? 'text' : 'video')
      expect((staged(h, a.id)[0] as { captures: { kind: string }[] }).captures.map((c) => c.kind)).toEqual([kind(first)])
      expect((staged(h, b.id)[0] as { captures: { kind: string }[] }).captures.map((c) => c.kind)).toEqual([kind(second)])
    }
  })

  test("while a Read of the sheet's is in flight, the model's own Read of the same path is not kept; a text's dispatch is kept without what settled beneath it once Read gave the text", async () => {
    const text = `${PA}/notes.txt`
    const gate = holding(text)
    const h = sheetOn({ root: PA, resolve: same, recorded: { [text]: recordedRead('auth/26', 'auth/25', text) }, holdRead: gate.holdRead })
    await h.ready()
    const asked = h.ask({ ask: [{ question: 'Notes?', references: [{ path: text }] }] })
    await h.settle()
    const reading = sheetForTests.sheet().reading
    expect(reading).toEqual([])
    await h.call('Read', { file_path: text })
    expect(reading).toEqual([])
    gate.release()
    const { id } = await asked
    expect(reading?.map((s) => [s.path, s.origin.plugin, 'trace' in s])).toEqual([[text, 'sminos', false]])
    expect((staged(h, id)[0] as { captures: { kind: string }[] }).captures.map((c) => c.kind)).toEqual(['text'])
  })
})
