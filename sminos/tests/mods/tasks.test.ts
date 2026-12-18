import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { BACKOFF_MAX_TICKS, FORCED_TICKS, MARK_FRESH_MS, TICK_MS, registerTaskBand, registerTasks, resetTasks } from '../../hooks/mods/tasks'

tier('user')

// Every id, path and title here is invented.
const S1 = '5eed0000-0000-4000-8000-0000000000a1'
const S2 = '5eed0000-0000-4000-8000-0000000000a2'
const HOME = '/home/sm'

type Mine = { id: string; title: string; born: number }
const answer = (seq: number, open: [number, number], mine: Mine[] = [], board: { url: string } | null = null) =>
  JSON.stringify({ v: 1, seq, open: { count: open[0], blocking: open[1] }, mine, board })

type Handler = ($: EngineInterface, e: Record<string, unknown>, next: (e: Record<string, unknown>) => Promise<unknown>) => unknown

/**
 * The tasks' hooks in register.tsx's order (the band, then the reads) on an
 * engine of plain records: the command answers what the test queues (an Error
 * for a run that fails to start), each run held until released when `held`.
 */
function harness(options: { env?: Record<string, string>; held?: boolean } = {}) {
  resetTasks()
  const hooks: { event: string; matcher: Record<string, unknown>; handler: Handler }[] = []
  const on = ((event: string, matcher: Record<string, unknown>, handler: Handler) => {
    hooks.push({ event, matcher, handler })
    return { catch: () => undefined }
  }) as unknown as On
  registerTaskBand(on)
  registerTasks(on)
  const world = { session: S1, stat: 'file:10:1' as string | undefined, now: 1_800_000_000_000, files: new Map<string, { text: string; n: number }>(), reads: 0 }
  const answers: (string | Error | { exitCode: number })[] = []
  const runs: string[][] = []
  const notes: string[] = []
  const timers: { ms: number; fn: () => void }[] = []
  const releases: (() => void)[] = []
  let redraws = 0
  const $ = {
    plugin: { root: '/plug' },
    env: { get: async (name: string) => ({ SMINOS_HOME: HOME, ...options.env })[name] },
    session: { id: async () => world.session },
    process: {
      run: async (argv: string[]) => {
        runs.push(argv)
        if (options.held) await new Promise<void>((resolve) => releases.push(resolve))
        const a = answers.shift() ?? new Error('no answer queued')
        if (a instanceof Error) throw a
        return typeof a === 'string' ? { exitCode: 0, stdout: a, stderr: '' } : { exitCode: a.exitCode, stdout: '', stderr: 'refused' }
      },
    },
    fs: {
      stat: async (path: string) => {
        if (path !== `${HOME}/tasks/state.json`) {
          expect(path.startsWith(`${HOME}/daemon/tasks-status/`)).toBe(true)
          const f = world.files.get(path)
          if (f === undefined) throw new Error('ENOENT')
          return { kind: 'file', size: f.text.length, mtimeMs: f.n, isLink: false }
        }
        if (world.stat === undefined) throw new Error('ENOENT')
        const [kind, size, mtimeMs] = world.stat.split(':')
        return { kind, size: Number(size), mtimeMs: Number(mtimeMs), isLink: false }
      },
      read: async (path: string) => {
        world.reads += 1
        const f = world.files.get(path)
        if (f === undefined) throw new Error('ENOENT')
        return f.text
      },
    },
    ui: {
      notify: async (text: string) => {
        notes.push(text)
        return { isSent: true }
      },
      log: () => undefined,
      invalidate: () => {
        redraws += 1
      },
      resolve: () => ({ Box: 'Box', Text: 'Text' }),
    },
    clock: {
      now: async () => world.now,
      every: (ms: number, fn: () => void) => {
        timers.push({ ms, fn })
        return () => undefined
      },
    },
  } as unknown as EngineInterface
  const settle = async () => {
    for (let i = 0; i < 50; i++) await Promise.resolve()
  }
  const fire = async (event: string, e: Record<string, unknown>) => {
    for (const hook of hooks.filter((x) => x.event === event)) await hook.handler($, e, async (passed) => passed)
    await settle()
  }
  const start = () => fire('session.start', { cwd: '/w' })
  const band = async (props: Record<string, unknown> = { hasSurvey: false }) => {
    const hook = hooks.find((x) => x.event === 'ui.render')!
    return hook.handler($, { component: 'AbovePrompt', props, surface: 'terminal' }, async () => 'beneath')
  }
  const tick = async (n = 1) => {
    for (let i = 0; i < n; i++) timers[0]!.fn()
    await settle()
  }
  const release = async () => {
    releases.shift()?.()
    await settle()
  }
  let n = 0
  /** The producer's files as it writes them (each a new stat). */
  const write = (name: string, body: unknown) => world.files.set(`${HOME}/daemon/tasks-status/${name}.json`, { text: JSON.stringify(body), n: ++n })
  const mark = (over: Record<string, unknown> = {}) => write('mark', { v: 1, epoch: 'e1', pass: world.now, pid: 7, every: 20, ...over })
  const file = (status: string, over: Record<string, unknown> = {}) => write(world.session, { v: 1, epoch: 'e1', session: world.session, status: JSON.parse(status), ...over })
  return { hooks, world, answers, runs, notes, timers, start, fire, band, tick, release, redraws: () => redraws, mark, file }
}

/** The line a band holds above what was beneath. */
const lineOf = (drawn: unknown) => {
  const children = [(drawn as { children: unknown }).children].flat(2)
  const text = children[0] as { type: unknown; children: unknown }
  expect(text.type).toBe('Text')
  return [[text.children].flat(2).join(''), children[1]]
}


describe('the reads', () => {
  test('the start reads once, and a timer of five seconds is set', async () => {
    const h = harness()
    h.answers.push(answer(3, [0, 0]))
    await h.start()
    expect(h.runs).toEqual([['/plug/skills/sminos/scripts/sminos', 'task', 'status', '--session', S1, '--json']])
    expect(h.timers.map((t) => t.ms)).toEqual([TICK_MS])
  })

  test('a look reads only when the store or the session moved; every twelfth tick reads regardless', async () => {
    const h = harness()
    h.answers.push(answer(3, [0, 0]))
    await h.start()
    await h.tick(3)
    await h.fire('tool.call', { tool: 'Read' })
    expect(h.runs.length).toBe(1)
    h.world.stat = 'file:20:2'
    h.answers.push(answer(4, [1, 0]))
    await h.fire('turn.complete', { turnId: 't1' })
    expect(h.runs.length).toBe(2)
    h.world.session = S2
    h.answers.push(answer(4, [0, 0]))
    await h.fire('prompt.submit', { text: 'go' })
    expect(h.runs.at(-1)).toContain(S2)
    h.answers.push(answer(4, [0, 0]))
    await h.tick(FORCED_TICKS - 3)
    expect(h.runs.length).toBe(4)
  })

  test('a store that is not there is a stat like any other', async () => {
    const h = harness()
    h.world.stat = undefined
    h.answers.push(answer(0, [0, 0]))
    await h.start()
    await h.tick()
    expect(h.runs.length).toBe(1)
    h.world.stat = 'file:10:1'
    h.answers.push(answer(1, [1, 1]))
    await h.tick()
    expect(h.runs.length).toBe(2)
  })

  test('a failed read is tried again at the next look', async () => {
    for (const failure of [new Error('timed out'), { exitCode: 1 }, 'not json']) {
      const h = harness()
      h.answers.push(failure, answer(2, [1, 0]))
      await h.start()
      await h.tick()
      expect(h.runs.length).toBe(2)
      expect(lineOf(await h.band())[0]).toBe('1 task for the human · sminos task list')
    }
  })

  test('failures in a row hold every look for twice as many ticks each, up to the cap', async () => {
    const h = harness()
    for (let i = 0; i < 9; i++) h.answers.push(new Error('timed out'))
    await h.start()
    const gaps: number[] = []
    let last = 0
    for (let tick = 1; gaps.length < 8; tick++) {
      const before = h.runs.length
      // A hook's look within the hold is held too.
      await h.fire('tool.call', { tool: 'Bash' })
      expect(h.runs.length).toBe(before)
      await h.tick()
      if (h.runs.length > before) {
        gaps.push(tick - last)
        last = tick
      }
    }
    expect(gaps).toEqual([1, 2, 4, 8, 16, 32, BACKOFF_MAX_TICKS, BACKOFF_MAX_TICKS])
  })

  test('an answer clears the hold: the next failure holds one tick again', async () => {
    const h = harness()
    h.answers.push(new Error('timed out'), new Error('timed out'), answer(2, [1, 0]))
    await h.start()
    for (let i = 0; i < 3; i++) await h.tick()
    expect(h.runs.length).toBe(3)
    h.world.stat = 'file:20:2'
    h.answers.push({ exitCode: 1 }, answer(3, [2, 0]))
    await h.fire('turn.complete', { turnId: 't1' })
    expect(h.runs.length).toBe(4)
    await h.tick()
    expect(h.runs.length).toBe(5)
    expect(lineOf(await h.band())[0]).toBe('2 tasks for the human · sminos task list')
  })

  test('one read at a time; looks asked for while it runs make one more after it', async () => {
    const h = harness({ held: true })
    h.answers.push(answer(1, [0, 0]), answer(2, [0, 0]))
    await h.start()
    h.world.stat = 'file:30:3'
    await h.tick()
    await h.fire('tool.call', { tool: 'Bash' })
    expect(h.runs.length).toBe(1)
    await h.release()
    expect(h.runs.length).toBe(2)
    await h.release()
    await h.tick()
    expect(h.runs.length).toBe(2)
  })

  test('an internal fork registers nothing: no read and no timer', async () => {
    const h = harness({ env: { SMNS_INTERNAL: '1' } })
    await h.start()
    await h.fire('tool.call', { tool: 'Bash' })
    expect(h.runs).toEqual([])
    expect(h.timers).toEqual([])
    expect(await h.band()).toBe('beneath')
  })
})

describe('the notification', () => {
  test('once for a new blocking task, never for one open at the start', async () => {
    const h = harness()
    const old = { id: 't1', title: 'Rotate the key', born: 3 }
    h.answers.push(answer(5, [1, 1], [old]))
    await h.start()
    expect(h.notes).toEqual([])
    h.world.stat = 'file:11:2'
    h.answers.push(answer(7, [2, 2], [{ id: 't2', title: 'Log in to the console', born: 7 }, old]))
    await h.tick()
    expect(h.notes).toEqual(['A blocking task for you: Log in to the console'])
    h.world.stat = 'file:12:3'
    h.answers.push(answer(8, [2, 2], [{ id: 't2', title: 'Log in to the console', born: 7 }, old]))
    await h.tick()
    expect(h.notes.length).toBe(1)
  })

  test('the floor is the first answer adopted, not a read that failed', async () => {
    const h = harness()
    h.answers.push(new Error('busy'), answer(4, [1, 1], [{ id: 't4', title: 'Open the door', born: 4 }]))
    await h.start()
    await h.tick()
    expect(h.notes).toEqual([])
  })
})

describe('the line', () => {
  test('none, open, blocking, a board; drawn again when it changes; not while a survey holds the band', async () => {
    const h = harness()
    h.answers.push(answer(1, [0, 0]))
    await h.start()
    expect(await h.band()).toBe('beneath')
    const redraws = h.redraws()
    h.world.stat = 'file:2:2'
    h.answers.push(answer(2, [2, 1], [], { url: 'http://tasks.localhost:47590/board' }))
    await h.tick()
    expect(h.redraws()).toBe(redraws + 1)
    expect(lineOf(await h.band())).toEqual(['2 tasks for the human (1 blocking) · http://tasks.localhost:47590/board', 'beneath'])
    expect(await h.band({ hasSurvey: true })).toBe('beneath')
    h.world.stat = 'file:3:3'
    h.answers.push(answer(3, [2, 1], [], { url: 'http://tasks.localhost:47590/board' }))
    await h.tick()
    expect(h.redraws()).toBe(redraws + 1)
  })
})

describe("the status daemon run keeps (the events spec's M5)", () => {
  test('a trusted file is the answer: no process, and a quiet hour reads nothing again', async () => {
    const h = harness()
    h.mark()
    h.file(answer(3, [1, 0]))
    await h.start()
    expect(h.runs).toEqual([])
    expect(lineOf(await h.band())[0]).toBe('1 task for the human · sminos task list')
    const reads = h.world.reads
    for (let i = 0; i < 720; i++) {
      h.world.now += TICK_MS
      if (i % 4 === 0) h.mark()   // the producer's stamp every 20 s
      await h.tick()
    }
    expect(h.runs).toEqual([])
    expect(h.world.reads - reads).toBe(180)   // the mark, as its stat moved; the file never again
  })

  test('a stalled producer falls back to the command, forced once, and the files come back', async () => {
    const h = harness()
    h.mark()
    h.file(answer(3, [1, 0]))
    await h.start()
    h.world.now += MARK_FRESH_MS + 1
    h.answers.push(answer(4, [2, 0]))
    await h.tick()
    expect(h.runs.length).toBe(1)   // the store did not move: the fall back is a forced read
    expect(lineOf(await h.band())[0]).toBe('2 tasks for the human · sminos task list')
    await h.tick(3)
    expect(h.runs.length).toBe(1)   // then the command's own pace
    h.mark()
    h.file(answer(5, [0, 0]))
    await h.tick()
    expect(h.runs.length).toBe(1)
    expect(await h.band()).toBe('beneath')
  })

  test('a mark of a protocol this mod does not read, newer or older, is the command', async () => {
    for (const v of [2, 0]) {
      const h = harness()
      h.mark({ v })
      h.file(answer(3, [1, 0]), { v })
      h.answers.push(answer(3, [4, 0]))
      await h.start()
      expect(h.runs.length).toBe(1)
      expect(lineOf(await h.band())[0]).toBe('4 tasks for the human · sminos task list')
    }
  })

  test("a file of another epoch (a restart in place), session or protocol is not trusted", async () => {
    for (const over of [{ epoch: 'e0' }, { session: S2 }, { v: 2 }]) {
      const h = harness()
      h.mark()
      h.file(answer(3, [1, 0]), over)
      h.answers.push(answer(3, [6, 0]))
      await h.start()
      expect(h.runs.length).toBe(1)
      h.file(answer(3, [1, 0]))   // written again under the mark's epoch
      await h.tick()
      expect(lineOf(await h.band())[0]).toBe('1 task for the human · sminos task list')
      expect(h.runs.length).toBe(1)
    }
  })

  test('a new blocking task raises one notification, whichever source told it', async () => {
    const h = harness()
    const old = { id: 't1', title: 'Rotate the key', born: 3 }
    const fresh = { id: 't2', title: 'Log in to the console', born: 7 }
    h.mark()
    h.file(answer(5, [1, 1], [old]))
    await h.start()
    h.file(answer(7, [2, 2], [fresh, old]))
    await h.tick()
    expect(h.notes).toEqual(['A blocking task for you: Log in to the console'])
    h.world.now += MARK_FRESH_MS + 1
    h.answers.push(answer(7, [2, 2], [fresh, old]))
    await h.tick()
    h.mark()
    h.file(answer(8, [2, 2], [fresh, old]))
    await h.tick()
    expect(h.notes.length).toBe(1)
  })

  test("a session over SSH takes the file's address for one, a local session the other", async () => {
    const LOCAL = { url: 'http://tasks.localhost:47590/board' }
    const REMOTE = { url: 'https://board.example.ts.net/board' }
    const local = harness()
    local.mark()
    local.file(answer(3, [1, 0], [], LOCAL), { remoteBoard: REMOTE })
    await local.start()
    expect(lineOf(await local.band())[0]).toBe('1 task for the human · http://tasks.localhost:47590/board')
    const ssh = harness({ env: { SSH_CONNECTION: '10.0.0.2 50000 10.0.0.1 22' } })
    ssh.mark()
    ssh.file(answer(3, [1, 0], [], LOCAL), { remoteBoard: REMOTE })
    await ssh.start()
    expect(ssh.runs).toEqual([])
    expect(lineOf(await ssh.band())[0]).toBe('1 task for the human · https://board.example.ts.net/board')
    const older = harness({ env: { SSH_CONNECTION: '10.0.0.2 50000 10.0.0.1 22' } })
    older.mark()
    older.file(answer(3, [1, 0], [], LOCAL))
    older.answers.push(answer(3, [1, 0]))
    await older.start()
    expect(older.runs.length).toBe(1)   // a file with no address for it: the command, in this environment
  })

  test('SMINOS_TASKS_FILES=0 keeps the command alone', async () => {
    const h = harness({ env: { SMINOS_TASKS_FILES: '0' } })
    h.mark()
    h.file(answer(3, [1, 0]))
    h.answers.push(answer(3, [2, 0]))
    await h.start()
    expect(h.runs.length).toBe(1)
    expect(h.world.reads).toBe(0)
  })
})
