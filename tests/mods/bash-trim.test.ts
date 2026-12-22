import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { assemble, FLOOR, FORK_TIMEOUT_MS, isMarked, linesOf, parseSelection, prompt, RECORD_DIR, registerBashTrim, SPOOL } from '../../hooks/mods/bash-trim'

tier('user')

type Handler = ($: unknown, e: Record<string, unknown>, next: (e: Record<string, unknown>) => Promise<unknown>) => Promise<unknown>

function hook(event: string): Handler {
  const registered: { event: string; handler: Handler }[] = []
  const on = ((name: string, a: unknown, b?: unknown) => {
    registered.push({ event: name, handler: (b ?? a) as Handler })
    return { catch: () => undefined }
  }) as unknown as On
  registerBashTrim(on)
  return registered.find((r) => r.event === event)!.handler
}

/** An engine whose fork answers `reply` (undefined: it fails), with the files it holds and the prompts it was asked. */
function engine(reply: string | undefined, files: Record<string, string> = {}, env: Record<string, string> = {}, scratchpadDir: string | null = '/scratch') {
  const asked: { text: string; from?: string; effort?: string; timeoutMs?: number; signal?: unknown }[] = []
  const $ = {
    env: { get: async (name: string) => (name === 'HOME' ? '/home' : env[name]) },
    model: {
      complete: async (r: { prompt: string; effort?: string; timeoutMs?: number; from: { agentId?: string } }, o: { signal?: unknown }) => {
        asked.push({ text: r.prompt, effort: r.effort, from: r.from.agentId, timeoutMs: r.timeoutMs, signal: o.signal })
        return reply === undefined ? { isAnswered: false, reason: 'api-error', status: 429, error: 'rate_limit' } : { isAnswered: true, text: reply }
      },
    },
    fs: {
      read: async (path: string) => {
        if (!(path in files)) throw new Error(`ENOENT ${path}`)
        return files[path]
      },
      write: async (path: string, data: string) => { files[path] = data },
      exists: async (path: string) => path in files,
      list: async () => [],
      remove: async (path: string) => { delete files[path] },
    },
    session: { info: async () => (scratchpadDir === null ? {} : { scratchpadDir }), id: async () => 'sess' },
    ui: { log: () => undefined },
  } as unknown as EngineInterface
  const run = (command: string, record: Record<string, unknown>, more: Record<string, unknown> = {}) =>
    hook('tool.call')($, { tool: 'Bash', tool_use_id: 'tu1', command, ...more }, Object.assign(async () => ({ result: { stderr: '', interrupted: false, ...record }, text: String(record.stdout) }), { signal: SIGNAL })) as Promise<{ result: Record<string, unknown> }>
  return { $, asked, files, run }
}

const SIGNAL = { aborted: false }

const numbers = (n: number, pad = 0) => Array.from({ length: n }, (_, i) => `line ${i + 1}${' x'.repeat(pad)}`).join('\n')
const KEEP_ENDS = (n: number) => JSON.stringify({ keep: [[1, 2], [n, n]], omit: [{ lines: [3, n - 1], why: 'passing tests' }] })

describe('the mark', () => {
  test('is a comment alone on the first line', async () => {
    expect(isMarked('# trim\nnpm test')).toBe(true)
    expect(isMarked('  #trim\nnpm test')).toBe(true)
    expect(isMarked('npm test # trim')).toBe(false)
    expect(isMarked('# trim the logs\nnpm test')).toBe(false)
    expect(isMarked('npm test\n# trim')).toBe(false)
  })
})

describe('the selection', () => {
  test('reads ranges out of a reply with text around the JSON, clamped to the output', async () => {
    const s = parseSelection('Here:\n```json\n{"keep": [[0, 2], [5, 99]], "omit": [{"lines": [3, 4], "why": "  debug   noise "}]}\n```', 6)!
    expect(s.keep).toEqual([true, true, false, false, true, true])
    expect(s.why[2]).toBe('debug noise')
  })

  test('is undefined for a reply with no keep list', async () => {
    expect(parseSelection('I cannot do that.', 5)).toBeUndefined()
    expect(parseSelection('{"omit": []}', 5)).toBeUndefined()
    expect(parseSelection('{"keep": [[1, 2]', 5)).toBeUndefined()
  })

  test('assembles kept lines verbatim with one note per cut stretch', async () => {
    const lines = linesOf('a\nb\nc\nd\ne\nf\n')
    const out = assemble(lines, parseSelection('{"keep": [[1, 1], [5, 5]], "omit": [{"lines": [2, 4], "why": "setup"}]}', lines.length)!, '/full.txt')
    expect(out).toBe('[bash-trim: 2 of 6 lines kept; full output: /full.txt]\na\n[… 3 lines omitted: setup …]\ne\n[… 1 line omitted …]')
  })

  test('gives adjacent cut stretches each their own reason', async () => {
    const lines = linesOf('a\nb\nc\nd\ne\nf\n')
    const out = assemble(lines, parseSelection('{"keep": [[1, 1]], "omit": [{"lines": [2, 3], "why": "setup"}, {"lines": [4, 5], "why": "passing tests"}]}', lines.length)!, '/f')
    expect(out!.split('\n').slice(2)).toEqual(['[… 2 lines omitted: setup …]', '[… 2 lines omitted: passing tests …]', '[… 1 line omitted …]'])
  })

  test('is not applied when it keeps nothing or nearly everything', async () => {
    const lines = linesOf(numbers(20))
    expect(assemble(lines, parseSelection('{"keep": []}', 20)!, '/f')).toBeUndefined()
    expect(assemble(lines, parseSelection('{"keep": [[1, 19]]}', 20)!, '/f')).toBeUndefined()
  })
})

describe('the hook', () => {
  const long = numbers(900, 4)

  test('trims a marked command\'s long output and keeps the full output in the session\'s scratchpad', async () => {
    expect(long.length).toBeGreaterThan(FLOOR)
    const { run, asked, files } = engine(KEEP_ENDS(900))
    const answered = await run('# trim\nnpm test', { stdout: long }, { description: 'Run tests' })
    const path = '/scratch/bash-trim/tu1.txt'
    expect(String(answered.result.stdout).split('\n')).toEqual([`[bash-trim: 3 of 900 lines kept; full output: ${path}]`, linesOf(long)[0], linesOf(long)[1], '[… 897 lines omitted: passing tests …]', linesOf(long)[899]])
    expect(files[path]).toBe(long)
    expect(asked[0]!.effort).toBe('low')
    expect(asked[0]!.timeoutMs).toBe(FORK_TIMEOUT_MS)
    expect(asked[0]!.signal).toBe(SIGNAL)
    expect(asked[0]!.from).toBeUndefined()
    expect(asked[0]!.text.includes('You marked it')).toBe(true)
    expect(asked[0]!.text.includes('described as "Run tests"')).toBe(true)
    expect(answered.result.stderr).toBe('')
  })

  test('leaves alone an unmarked output, and a marked one under the floor', async () => {
    const { run, asked } = engine(KEEP_ENDS(900))
    expect((await run('npm test', { stdout: long })).result.stdout).toBe(long)
    expect((await run('# trim\nnpm test', { stdout: numbers(50) })).result.stdout).toBe(numbers(50))
    expect(asked.length).toBe(0)
  })

  test('trims an output past the engine\'s limit from its file, marked or not', async () => {
    const full = numbers(5000, 4)
    const { run, asked, files } = engine(KEEP_ENDS(5000), { '/results/b1.txt': full })
    const answered = await run('make build', { stdout: full.slice(0, 30000), persistedOutputPath: '/results/b1.txt', persistedOutputSize: full.length })
    expect(String(answered.result.stdout).startsWith('[bash-trim: 3 of 5000 lines kept; full output: /results/b1.txt]\n')).toBe(true)
    expect(answered.result.persistedOutputPath).toBeUndefined()
    expect(asked[0]!.text.includes('too long to return whole')).toBe(true)
    expect(Object.keys(files).filter((f) => !f.startsWith(RECORDS))).toEqual(['/results/b1.txt'])
  })

  test('asks a subagent\'s own conversation', async () => {
    const { run, asked } = engine(KEEP_ENDS(900))
    await run('# trim\nnpm test', { stdout: long }, { agentId: 'a1' })
    expect(asked[0]!.from).toBe('a1')
  })

  test('returns the engine\'s answer when the fork fails, answers nonsense or keeps it all', async () => {
    for (const reply of [undefined, 'no', '{"keep": [[1, 900]], "omit": []}']) {
      const { run, files } = engine(reply)
      expect((await run('# trim\nnpm test', { stdout: long })).result.stdout).toBe(long)
      expect(Object.keys(files).filter((f) => !f.startsWith(RECORDS)).length).toBe(0)
    }
  })

  test('does nothing for a background command, an image, an error, or when switched off', async () => {
    const { run, asked } = engine(KEEP_ENDS(900))
    expect((await run('# trim\nx', { stdout: long, backgroundTaskId: 'b' })).result.stdout).toBe(long)
    expect((await run('# trim\nx', { stdout: long, isImage: true })).result.stdout).toBe(long)
    const off = engine(KEEP_ENDS(900), {}, { BASH_TRIM: 'off' })
    expect((await off.run('# trim\nx', { stdout: long })).result.stdout).toBe(long)
    expect(asked.length + off.asked.length).toBe(0)
  })

  test('BASH_TRIM_FLOOR moves the floor', async () => {
    const { run } = engine(KEEP_ENDS(50), {}, { BASH_TRIM_FLOOR: '100' })
    expect(String((await run('# trim\nx', { stdout: numbers(50) })).result.stdout).startsWith('[bash-trim: 3 of 50')).toBe(true)
  })

  test('with no scratchpad the full output goes under /tmp by session', async () => {
    const { run, files } = engine(KEEP_ENDS(900), {}, {}, null)
    const answered = await run('# trim\nnpm test', { stdout: long })
    expect(String(answered.result.stdout).startsWith(`[bash-trim: 3 of 900 lines kept; full output: ${SPOOL}/sess/tu1.txt]`)).toBe(true)
    expect(files[`${SPOOL}/sess/tu1.txt`]).toBe(long)
  })

  test('the prompt numbers every line', async () => {
    expect(prompt({ command: 'x', isMarked: true, lines: ['a', 'b'] }).includes('<output>\n1\ta\n2\tb\n</output>')).toBe(true)
  })
})

const RECORDS = `/home/${RECORD_DIR}/`
const outcomes = (files: Record<string, string>) => Object.keys(files).filter((f) => f.startsWith(`${RECORDS}sess.`)).sort().map((f) => JSON.parse(files[f]!) as Record<string, unknown>)

describe('the outcome record', () => {
  test('records a trim, a fork with no answer and its status, and a selection that kept most', async () => {
    const trimmed = engine(KEEP_ENDS(900))
    await trimmed.run('# trim\nnpm test', { stdout: numbers(900, 4) })
    expect(outcomes(trimmed.files)).toMatchObject([{ outcome: 'trimmed', toolUseId: 'tu1', marked: true, lines: 900, keptLines: 3 }])

    const failed = engine(undefined)
    await failed.run('# trim\nnpm test', { stdout: numbers(900, 4) })
    expect(outcomes(failed.files)).toMatchObject([{ outcome: 'no-answer', reason: 'api-error', status: 429, error: 'rate_limit' }])

    const most = engine(JSON.stringify({ keep: [[1, 899]] }))
    await most.run('# trim\nnpm test', { stdout: numbers(900, 4) })
    expect(outcomes(most.files)).toMatchObject([{ outcome: 'kept-most', keptLines: 899 }])
  })

  test('records a persisted file it could not read, and nothing for an output it never considers', async () => {
    const { run, files } = engine(KEEP_ENDS(900))
    await run('make', { stdout: 'x', persistedOutputPath: '/gone.txt', persistedOutputSize: 40000 })
    await run('ls', { stdout: 'a\nb\n' })
    expect(outcomes(files)).toMatchObject([{ outcome: 'failed', marked: false, chars: 40000 }])
  })
})
