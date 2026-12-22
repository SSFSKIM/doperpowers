import { describe, expect, mock, test, tier } from 'claude-code/testing'

import { bandLine, exchangeLine, shownState, threadsOf } from '../../hooks/mods/threads-model'
import type { Thread } from '../../hooks/mods/threads-model'
import {
  BACKSTOP_MS, INBOX_GAP_MS, MARK_FRESH_MS, PANE, PANE_EVERY_MS, delivered, look, prime, resetThreads, send, stop, takeTold, threadsNow, tick,
} from '../../hooks/mods/threads'
import type { ThreadsPort } from '../../hooks/mods/threads'

tier('user')

// Every id, name and address here is invented.
const ME = '5eed0000-0000-4000-8000-0000000000b1'
const T1 = '5eed0000-0000-4000-8000-0000000000c1'
const T2 = '5eed0000-0000-4000-8000-0000000000c2'
const T3 = '5eed0000-0000-4000-8000-0000000000c3'
const T4 = '5eed0000-0000-4000-8000-0000000000c4'
const OTHER = '5eed0000-0000-4000-8000-0000000000b2'

const row = (session: string, alias: string, state: string | null, extra: Record<string, unknown> = {}) => ({
  alias, address: `@${alias}`, target: `@${session}`, session, short: session.slice(0, 8), thread: session, project: 'proj',
  machine: 'here-mac', local: true, state, charge: `doing ${alias}'s part`, spawned: 1, exchange: null, transcript: null, ...extra,
})
const answer = (threads: unknown[], session = ME) => JSON.stringify({ v: 1, session, threads, took: 0.1 })
/** `say --json`'s report for one recipient. */
const said = (session: string, alias: string, status: string, extra: Record<string, unknown> = {}) =>
  JSON.stringify({ recipients: [{ to: `@${session}`, alias, session, status, failed: false }], recorded: [], copies: [], notes: [], nothing_sent: false, ...extra })

const THREADS = answer([
  row(T1, 'reviewer', 'busy', { exchange: { dir: 'in', ts: '2026-12-20T10:00:00Z', text: '@proj/5eed0000 reviewer → main: two findings' }, transcript: '/t/reviewer one.jsonl' }),
  row(T2, 'builder', 'idle', { local: false, machine: 'mini' }),
  row(T3, 'old', 'stopped'),
  row(T4, 'gone-one', 'retired'),
])

describe('the answer and the line', () => {
  test('state words as the person reads them', () => {
    expect(['busy', 'idle', 'waiting', 'stopped', 'retired', 'vacant', 'gone', null].map(shownState))
      .toEqual(['busy', 'idle', 'waiting', 'stopped', 'retired', 'stopped', 'unreachable', 'unreachable'])
  })

  test("another session's answer, or a malformed one, is none", () => {
    expect(threadsOf(answer([], T1), ME)).toBeUndefined()
    expect(threadsOf('{"v":2,"session":"x","threads":[]}', 'x')).toBeUndefined()
    expect(threadsOf('not json', ME)).toBeUndefined()
    expect(threadsOf(answer([{ alias: 'x' }]), ME)).toBeUndefined()
  })

  test('the band names the running threads, the machine when it is not this one, and counts the rest; none when all are retired', () => {
    const threads = threadsOf(THREADS, ME)
    expect(bandLine(threads)).toBe('threads: reviewer busy · mini/builder idle · 1 stopped')
    expect(bandLine(threadsOf(answer([row(T4, 'gone-one', 'retired')]), ME))).toBeUndefined()
    expect(bandLine([])).toBeUndefined()
    expect(bandLine(threadsOf(answer([row(T1, 'a', 'gone'), row(T2, 'b', null)]), ME))).toBe('threads: 2 unreachable')
  })

  test('actions name the session in full, none where nothing reaches the thread; the exchange is the text as said', () => {
    const [t, cut] = threadsOf(answer([row(T1, 'r', 'idle'), { ...row(T2, 'c', null), address: '', target: '' }]), ME) as Thread[]
    expect([t?.address, t?.target]).toEqual(['@r', `@${T1}`])
    expect([cut?.address, cut?.target]).toEqual(['', ''])
    // A target that is no full session id is none.
    expect(threadsOf(answer([{ ...row(T1, 'r', 'idle'), target: '@reviewer' }]), ME)?.[0]?.target).toBe('')
    const now = Date.parse('2026-12-20T10:05:00Z')
    expect(exchangeLine({ dir: 'in', ts: '2026-12-20T10:00:00Z', text: '@alice approved\nthis' }, now))
      .toBe('← 5m ago: @alice approved this')
    expect(exchangeLine({ dir: 'out', ts: 'garbage', text: 'hi' }, now)).toBe('→: hi')
    expect(exchangeLine(null, now)).toBeUndefined()
  })
})

/** Microtask turns, so a read a tick started in the background settles. */
const settle = async () => {
  for (let i = 0; i < 200; i++) await Promise.resolve()
}

/** A port of plain records: the command answers what the test queues. */
function port() {
  resetThreads()
  const world = {
    now: 1_800_000_000_000, spawns: 'dir:1:1', redraws: 0, session: ME,
    // The store's request files: name → its key and spawner; `opened` counts the files read for their spawner.
    files: new Map<string, { key: string; spawner: string }>([['0000000000000001.json', { key: '1:1', spawner: OTHER }]]),
    opened: 0,
    // The producer's files (daemon/threads-status) by path: their text and a stat key; `reads` counts their reads.
    status: new Map<string, { key: string; text: string }>(),
    reads: 0,
  }
  const runs: { args: string[]; stdin?: string }[] = []
  const answers: ({ exitCode: number; stdout?: string; stderr?: string } | Error)[] = []
  const logs: string[] = []
  const p: ThreadsPort = {
    run: async (args, init) => {
      runs.push({ args, stdin: init?.stdin })
      const a = answers.shift() ?? new Error('no answer queued')
      if (a instanceof Error) throw a
      return { exitCode: a.exitCode, stdout: a.stdout ?? '', stderr: a.stderr ?? '' }
    },
    session: async () => world.session,
    spawnsStat: async () => world.spawns,
    spawnsList: async () => [...world.files].map(([name, f]) => ({ name, key: f.key })),
    spawnerOf: async (name) => {
      world.opened += 1
      return world.files.get(name)?.spawner
    },
    now: async () => world.now,
    statOf: async (path) => world.status.get(path)?.key ?? 'absent',
    readText: async (path) => {
      world.reads += 1
      const f = world.status.get(path)
      if (f === undefined) throw new Error('ENOENT')
      return f.text
    },
    redraw: () => void (world.redraws += 1),
    log: (t) => void logs.push(t),
  }
  return { p, world, runs, answers, logs }
}

const DIR = '/h/daemon/threads-status'

/** The producer's mark and this session's file, as `daemon run` writes them (sminos_threads_status). */
function produce(world: ReturnType<typeof port>['world'], n: number, status: string | undefined, mark: { epoch?: string; pass?: number; v?: number } = {}) {
  world.status.set(`${DIR}/mark.json`, { key: `m${n}`, text: JSON.stringify({ v: 1, epoch: 'e1', pass: world.now, pid: 9, every: 20, ...mark }) })
  if (status === undefined) world.status.delete(`${DIR}/${ME}.json`)
  else world.status.set(`${DIR}/${ME}.json`, { key: `f${n}`, text: JSON.stringify({ v: 1, epoch: mark.epoch ?? 'e1', spawner: ME, status: JSON.parse(status) }) })
}

describe('the status daemon run keeps', () => {
  test('a trusted file is the answer, no process started; read again only when its stat moved', async () => {
    const { p, world, runs } = port()
    p.statusDir = DIR
    produce(world, 1, THREADS)
    await look(p)
    expect(runs.length).toBe(0)
    expect(bandLine(threadsNow().threads)).toBe('threads: reviewer busy · mini/builder idle · 1 stopped')
    const reads = world.reads
    await tick(p)
    await settle()
    expect(world.reads).toBe(reads)
    produce(world, 2, answer([row(T1, 'reviewer', 'idle')]), { pass: world.now })
    await tick(p)
    await settle()
    expect(runs.length).toBe(0)
    expect(bandLine(threadsNow().threads)).toBe('threads: reviewer idle')
  })

  test("no file under a trusted mark is no threads, unless a request of this session's is in the store", async () => {
    const { p, world, runs, answers } = port()
    p.statusDir = DIR
    produce(world, 1, undefined)
    await prime(p)
    await look(p)
    expect(runs.length).toBe(0)
    expect(threadsNow().threads).toEqual([])
    // A spawn the producer has not written yet: the command answers.
    world.spawns = 'dir:5:5'
    world.files.set('0000000000000009.json', { key: '1:1', spawner: ME })
    answers.push({ exitCode: 0, stdout: THREADS })
    await tick(p)
    await settle()
    expect(runs.map((r) => r.args[0])).toEqual(['list'])
    // Its file written: back to the files.
    produce(world, 2, THREADS)
    await tick(p)
    await settle()
    expect(runs.length).toBe(1)
    expect(threadsNow().source).toBe('file')
  })

  test('a stale, foreign or unknown producer: the command at once, then its own cadence; back to the files when they hold', async () => {
    const { p, world, runs, answers } = port()
    p.statusDir = DIR
    produce(world, 1, THREADS)
    await look(p)
    expect(runs.length).toBe(0)
    // The mark goes stale: the command runs at once, then only for its own reasons.
    world.now += MARK_FRESH_MS + 1
    answers.push({ exitCode: 0, stdout: THREADS })
    await tick(p)
    await settle()
    expect(runs.length).toBe(1)
    await tick(p)
    await settle()
    expect(runs.length).toBe(1)
    // Another epoch's file, another protocol's mark: untrusted alike.
    produce(world, 2, THREADS, { epoch: 'e2' })
    world.status.set(`${DIR}/${ME}.json`, { key: 'f9', text: JSON.stringify({ v: 1, epoch: 'e1', spawner: ME, status: JSON.parse(THREADS) }) })
    await tick(p)
    await settle()
    expect(threadsNow().source).toBe('command')
    produce(world, 3, THREADS, { v: 2 })
    await tick(p)
    await settle()
    expect(threadsNow().source).toBe('command')
    expect(runs.length).toBe(1)
    // A fresh mark of a protocol it reads: the files again, with no process.
    produce(world, 4, answer([row(T1, 'reviewer', 'waiting')]))
    await tick(p)
    await settle()
    expect(threadsNow().source).toBe('file')
    expect(bandLine(threadsNow().threads)).toBe('threads: reviewer waiting')
    expect(runs.length).toBe(1)
  })

  test('a store not listed whole cannot vouch for no file: the command answers, and the files still come back', async () => {
    const { p, world, runs, answers } = port()
    p.statusDir = DIR
    produce(world, 1, undefined)
    const list = p.spawnsList
    p.spawnsList = async () => { throw new Error('EAGAIN') }
    await prime(p)
    answers.push({ exitCode: 0, stdout: THREADS })
    await look(p)
    expect(runs.length).toBe(1)
    expect(threadsNow().source).toBe('command')
    // The store still unlisted, a file written: the tick's look takes it.
    produce(world, 2, answer([row(T1, 'reviewer', 'waiting')]))
    await tick(p)
    await settle()
    expect(threadsNow().source).toBe('file')
    expect(bandLine(threadsNow().threads)).toBe('threads: reviewer waiting')
    // A file of the store whose spawner was not read leaves it not whole too.
    p.spawnsList = list
    const of = p.spawnerOf
    p.spawnerOf = async (name) => (name === '0000000000000008.json' ? undefined : of(name))
    world.files.set('0000000000000008.json', { key: '1:1', spawner: OTHER })
    world.spawns = 'dir:8:8'
    produce(world, 3, undefined)
    answers.push({ exitCode: 0, stdout: answer([]) })
    await tick(p)
    await settle()
    expect(runs.length).toBe(2)
    expect(threadsNow().threads).toEqual([])
  })

  test('a file read for a session the process left during the look is not taken', async () => {
    const { p, world, runs } = port()
    p.statusDir = DIR
    produce(world, 1, THREADS)
    const NEXT = '5eed0000-0000-4000-8000-0000000000b9'
    const read = p.readText
    p.readText = async (path) => {
      if (path.endsWith(`${ME}.json`)) world.session = NEXT
      return read(path)
    }
    await look(p)
    expect(threadsNow().threads).toBeUndefined()
    expect(runs.length).toBe(0)
  })

  test("a file whose spawner is another session's is no answer for this one", async () => {
    const { p, world, runs, answers } = port()
    p.statusDir = DIR
    produce(world, 1, THREADS)
    world.status.set(`${DIR}/${ME}.json`, { key: 'f1', text: JSON.stringify({ v: 1, epoch: 'e1', spawner: OTHER, status: JSON.parse(THREADS) }) })
    answers.push({ exitCode: 0, stdout: answer([]) })
    await look(p)
    expect(runs.length).toBe(1)
    expect(threadsNow().threads).toEqual([])
  })
})

describe('when the view reads', () => {
  test('a tick reads when the spawn store moved; while a thread is live, a message from another session, the pane\'s interval while it is open, the backstop else', async () => {
    const { p, world, runs, answers } = port()
    answers.push({ exitCode: 0, stdout: THREADS })
    await look(p)
    expect(runs.map((r) => r.args)).toEqual([['list', '--spawned', '--json']])
    await tick(p)
    expect(runs.length).toBe(1)
    // Another session's request moving the store reads nothing; one of this session's does.
    world.spawns = 'dir:1:2'
    world.files.set('0000000000000002.json', { key: '1:1', spawner: OTHER })
    await tick(p)
    await settle()
    expect(runs.length).toBe(1)
    world.spawns = 'dir:2:2'
    world.files.set('0000000000000003.json', { key: '1:1', spawner: ME })
    answers.push({ exitCode: 0, stdout: THREADS })
    await tick(p)
    await settle()
    expect(runs.length).toBe(2)
    // Its settling (the same file rewritten) reads again; each file was opened once for its spawner.
    world.spawns = 'dir:2:3'
    world.files.set('0000000000000003.json', { key: '2:2', spawner: ME })
    answers.push({ exitCode: 0, stdout: THREADS })
    await tick(p)
    await settle()
    expect(runs.length).toBe(3)
    expect(world.opened).toBe(3)
    runs.length = 2
    // The pane closed, the pane's interval is no reason; a message from another session is, past its gap.
    world.now += PANE_EVERY_MS
    await tick(p)
    await settle()
    expect(runs.length).toBe(2)
    answers.push({ exitCode: 0, stdout: THREADS })
    await delivered(p)
    await settle()
    expect(runs.length).toBe(3)
    world.now += INBOX_GAP_MS - 1
    await delivered(p)
    await settle()
    expect(runs.length).toBe(3)
    world.now += BACKSTOP_MS
    answers.push({ exitCode: 0, stdout: THREADS })
    await tick(p)
    await settle()
    expect(runs.length).toBe(4)
    threadsNow().paneOpen = true
    world.now += PANE_EVERY_MS
    answers.push({ exitCode: 0, stdout: THREADS })
    await tick(p)
    await settle()
    expect(runs.length).toBe(5)
  })

  test('with no live thread only the store moving reads; a failure holds the timer and keeps the last answer', async () => {
    const { p, world, runs, answers, logs } = port()
    answers.push({ exitCode: 0, stdout: answer([row(T4, 'gone-one', 'retired')]) })
    await look(p)
    world.now += 10 * BACKSTOP_MS
    await tick(p)
    expect(runs.length).toBe(1)
    answers.push({ exitCode: 0, stdout: THREADS })
    await tick(p)
    world.spawns = 'dir:3:3'
    world.files.set('0000000000000004.json', { key: '1:1', spawner: ME })
    await tick(p)
    await settle()
    expect(runs.length).toBe(2)
    answers.push({ exitCode: 1, stderr: 'refused' })
    world.spawns = 'dir:4:4'
    world.files.set('0000000000000004.json', { key: '2:2', spawner: ME })
    await tick(p)
    await settle()
    expect(runs.length).toBe(3)
    expect(logs[0]).toContain('refused')
    expect(bandLine(threadsNow().threads)).toBe('threads: reviewer busy · mini/builder idle · 1 stopped')
  })
})

describe('reads the timer owes', () => {
  test('a failed read with no live row is read again once its hold is over', async () => {
    const { p, runs, answers } = port()
    answers.push({ exitCode: 1, stderr: 'loaded' })
    await look(p)
    expect(threadsNow().threads).toBeUndefined()
    answers.push({ exitCode: 0, stdout: THREADS })
    await tick(p)
    await settle()
    expect(runs.length).toBe(2)
    expect(bandLine(threadsNow().threads)).toBe('threads: reviewer busy · mini/builder idle · 1 stopped')
    // Answered: nothing more is owed.
    await tick(p)
    await settle()
    expect(runs.length).toBe(2)
  })

  test("a request settling after the start's read is a move the first tick sees", async () => {
    const { p, world, runs, answers } = port()
    world.files.set('0000000000000005.json', { key: '1:1', spawner: ME })
    await prime(p)
    answers.push({ exitCode: 0, stdout: answer([]) })
    await look(p)
    world.spawns = 'dir:9:9'
    world.files.set('0000000000000005.json', { key: '2:2', spawner: ME })
    answers.push({ exitCode: 0, stdout: THREADS })
    await tick(p)
    await settle()
    expect(runs.length).toBe(2)
  })
})

test('a store listing that fails at the start, or a file not yet readable, never hides a request of this session', async () => {
  const { p, world, runs, answers } = port()
  const list = p.spawnsList
  p.spawnsList = async () => { throw new Error('EAGAIN') }
  await prime(p)
  answers.push({ exitCode: 0, stdout: answer([]) })
  await look(p)
  p.spawnsList = list
  // The request settled while the store could not be listed: the first snapshot that can be taken reads again.
  world.files.set('0000000000000006.json', { key: '2:2', spawner: ME })
  answers.push({ exitCode: 0, stdout: THREADS })
  await tick(p)
  await settle()
  expect(runs.length).toBe(2)
  // A file whose spawner cannot be read yet is read again at the next tick, and its request then moves the view.
  const of = p.spawnerOf
  p.spawnerOf = async (name) => (name === '0000000000000007.json' ? undefined : of(name))
  world.spawns = 'dir:7:7'
  world.files.set('0000000000000007.json', { key: '1:1', spawner: ME })
  await tick(p)
  await settle()
  expect(runs.length).toBe(2)
  p.spawnerOf = of
  answers.push({ exitCode: 0, stdout: THREADS })
  await tick(p)
  await settle()
  expect(runs.length).toBe(3)
})

describe("the person's actions", () => {
  test('a message goes as this session, and the model reads what was sent with its next prompt', async () => {
    const { p, runs, answers } = port()
    answers.push({ exitCode: 0, stdout: THREADS })
    await look(p)
    const t = threadsNow().threads![0]!
    answers.push({ exitCode: 0, stdout: said(T1, 'reviewer', 'sent') }, { exitCode: 0, stdout: THREADS })
    await send(p, t, ' look at L42 ')
    expect(runs[1]).toEqual({ args: ['say', '--require-session', '--json', '--to', `@${T1}`, '--', '-'], stdin: 'look at L42' })
    expect(threadsNow().notice).toBe('reviewer: sent')
    const told = takeTold(ME)
    expect(told.length).toBe(1)
    expect(told[0]).toContain('look at L42')
    expect(takeTold(ME)).toEqual([])
    await settle()
    // A write accepted whose delivery is uncertain (exit 5) is said as sminos said it, and the model still hears of it;
    // a tag that reached another session says so.
    answers.push({ exitCode: 5, stdout: said(T1, 'reviewer', 'delivery uncertain (EPIPE)') }, { exitCode: 0, stdout: THREADS })
    await send(p, t, 'again')
    await settle()
    expect(threadsNow().notice).toBe('reviewer: delivery uncertain (EPIPE)')
    expect(takeTold(ME).length).toBe(1)
    answers.push({ exitCode: 0, stdout: said(T3, 'impostor', 'sent') }, { exitCode: 0, stdout: THREADS })
    await send(p, t, 'third')
    await settle()
    expect(threadsNow().notice).toBe(`reviewer: sent (it reached impostor (@${T3}), not reviewer)`)
    expect(takeTold(ME)[0]).toContain(`sminos delivered it to impostor (@${T3})`)
    // Nothing sent: said, and no note.
    answers.push({ exitCode: 1, stdout: JSON.stringify({ recipients: [{ to: `@${T1}`, status: null, failed: true, reason: 'no such member' }], recorded: [], copies: [], notes: [], nothing_sent: true }) }, { exitCode: 0, stdout: THREADS })
    await send(p, t, 'fourth')
    await settle()
    expect(threadsNow().notice).toBe('not sent to reviewer: no such member')
    expect(takeTold(ME)).toEqual([])
  })

  test('a refused message says why and tells the model nothing; halt and retire run stop-thread', async () => {
    const { p, runs, answers } = port()
    answers.push({ exitCode: 0, stdout: THREADS })
    await look(p)
    const t = threadsNow().threads![1]!
    answers.push({ exitCode: 3, stderr: 'no such member\nmore' }, { exitCode: 0, stdout: THREADS })
    await send(p, t, 'hi')
    await settle()
    expect(threadsNow().notice).toBe('not sent to mini/builder: no such member')
    expect(takeTold(ME)).toEqual([])
    answers.push({ exitCode: 0 }, { exitCode: 0, stdout: THREADS })
    await stop(p, t, 'retire')
    expect(runs.filter((r) => r.args[0] === 'stop-thread').at(-1)?.args).toEqual(['stop-thread', '--mode', 'retire', '--', `@${T2}`])
    expect(threadsNow().notice).toBe('mini/builder retired')
  })

  test('a /clear: the old rows, press and draft dropped, a press refused until the next read, a read begun before it discarded, the old session\'s note never the new one\'s', async () => {
    const { p, world, runs, answers } = port()
    answers.push({ exitCode: 0, stdout: THREADS })
    await look(p)
    const t = threadsNow().threads![0]!
    answers.push({ exitCode: 0, stdout: said(T1, 'reviewer', 'sent') }, { exitCode: 0, stdout: THREADS })
    await send(p, t, 'before the clear')
    await settle()
    threadsNow().confirm = { kind: 'retire', session: T1 }
    threadsNow().draft = 'half typed'
    const NEXT = '5eed0000-0000-4000-8000-0000000000b9'
    world.session = NEXT
    // A press before the tick sees it: refused, and a read asked.
    answers.push({ exitCode: 0, stdout: answer([], NEXT) })
    const before = runs.length
    await stop(p, t, 'retire')
    await settle()
    expect(runs.slice(before).map((r) => r.args[0])).toEqual(['list'])
    expect(threadsNow().session).toBe(NEXT)
    expect(threadsNow().threads).toEqual([])
    expect([threadsNow().confirm, threadsNow().draft]).toEqual([undefined, undefined])
    expect(takeTold(NEXT)).toEqual([])
    // A read begun for the old session whose answer comes after the clear is dropped.
    world.session = ME
    answers.push({ exitCode: 0, stdout: THREADS })
    const reading = look(p)
    world.session = NEXT
    await reading
    expect(threadsNow().threads).toBeUndefined()
  })
})

const PANE_TARGET = {
  plugin: 'sminos',
  component: 'Pane',
  requestId: PANE,
  props: { title: 'Threads', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} },
} as const

const BAND_PROPS = { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 10, bodyColumns: 100, scroll: { offset: 0, bodyRows: 9 }, view: {} }

describe('the drawings', () => {
  // sminos's real module, as the kit loads it: a session started, the command answered beneath it.
  test('the band draws the line, a press opens the pane; a row a thread with its actions, halt and retire behind a second press', async ($, on) => {
    const runs: { argv: string[]; stdin?: string }[] = []
    const opened: string[] = []
    mock.env(on, { SMINOS_HOME: '/h', HOME: '/home' })
    mock.clock(on, { now: Date.parse('2026-12-20T10:05:00Z') } as never)
    on('session.start', (_, e) => ({ cwd: e.cwd }))
    on('session.id', () => ({ value: ME }))
    on('command.register', (_, e) => ({ value: { command: e.name } }) as never)
    on('ui.panes', () => ({ value: [] }) as never)
    on('ui.open', (_, e) => {
      opened.push(e.id)
      return { value: { isPlaced: true } } as never
    })
    on('fs.stat', () => ({ value: { kind: 'dir', size: 1, mtimeMs: 1, isLink: false } }) as never)
    on('process.spawn', async function* () {
      await new Promise<never>(() => undefined)
    } as never)
    on('process.run', (_, e) => {
      const argv = e.argv as string[]
      runs.push({ argv: argv.slice(1), stdin: (e.init as { stdin?: string } | undefined)?.stdin })
      const stdout = argv[1] === 'list' && argv[2] === '--spawned' ? THREADS : ''
      return { value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } } as never
    })
    on('ui.render', (_, e) => ({ type: 'Text', children: [`engine ${e.component}`] }))
    on('tool.call', () => ({ result: 'ran' as never }))
    on('ui.log', () => ({ value: undefined }) as never)
    on('tool.list', () => ({ value: [] }) as never)
    await $.session.start({ cwd: '/w', surface: null, isInteractive: true })
    expect(runs.some((r) => r.argv.join(' ') === 'list --spawned --json')).toBe(true)

    const band = await $.ui.mount({ plugin: 'sminos', surface: 'terminal', component: 'AbovePrompt', props: BAND_PROPS } as never)
    const line = await band.find({ type: 'Button', key: 'threads-band' })
    expect((line as { props?: { label?: string } } | undefined)?.props?.label).toBe('threads: reviewer busy · mini/builder idle · 1 stopped')
    expect(await band.find({ type: 'Text', text: 'engine AbovePrompt' })).toBeDefined()
    await band.press({ key: 'threads-band' })
    expect(opened).toContain(PANE)
    await band.unmount()

    for (const surface of ['terminal', 'desktop'] as const) {
      const pane = await $.ui.mount({ ...PANE_TARGET, surface } as never)
      expect(await pane.find({ type: 'Text', text: 'reviewer' })).toBeDefined()
      expect(await pane.find({ type: 'Text', text: 'mini' })).toBeDefined()
      expect(await pane.find({ type: 'Text', text: /works on: doing reviewer's part/ })).toBeDefined()
      expect(await pane.find({ type: 'Text', text: /← 5m ago: @proj\/5eed0000 reviewer → main: two findings/ })).toBeDefined()
      expect(await pane.find(surface === 'terminal' ? { type: 'Link', text: 'transcript' } : { type: 'Button', key: `transcript:${T1}` })).toBeDefined()
      expect(await pane.find({ type: 'Text', text: 'gone-one' })).toBeUndefined()
      expect(await pane.find({ type: 'Text', text: '1 retired' })).toBeDefined()
      // A stopped thread offers no halt.
      expect(await pane.find({ type: 'Button', key: `halt:${T3}` })).toBeUndefined()
      await pane.press({ key: `retire:${T1}` })
      expect(await pane.find({ type: 'Text', text: /Retire reviewer\? It ends for good\./ })).toBeDefined()
      const before = runs.length
      await pane.press({ key: `no:${T1}` })
      expect(runs.length).toBe(before)
      expect(await pane.find({ type: 'Button', key: `retire:${T1}` })).toBeDefined()
      await pane.press({ key: `halt:${T1}` })
      await pane.press({ key: `yes:${T1}` })
      expect(runs.some((r) => r.argv.join(' ') === `stop-thread --mode halt -- @${T1}`)).toBe(true)
      await pane.press({ key: `msg:${T1}` })
      await pane.input({ key: `compose:${T1}`, text: 'ship it', kind: 'submit' })
      expect(runs.find((r) => r.argv[0] === 'say')).toEqual({ argv: ['say', '--require-session', '--json', '--to', `@${T1}`, '--', '-'], stdin: 'ship it' })
      runs.length = 0
      await pane.unmount()
    }
  })
})
