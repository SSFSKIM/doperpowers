import { describe, expect, test } from 'claude-code/testing'
import type { EngineInterface } from 'claude-code'

import { runCli } from '../../hooks/mods/run'

const ENOENT = new Error("sminos: $.process.run(/p/sminos) failed to start: ENOENT: no such file or directory, posix_spawn '/p/sminos'")

function engine(opts: { fail: (init: { cwd?: string } | undefined) => Error | undefined; cwd: string; root: string; exists: string[] }) {
  const runs: Array<{ argv: readonly string[]; init?: { cwd?: string; timeoutMs?: number } }> = []
  const $ = {
    plugin: { root: '/plugin' },
    session: { cwd: async () => opts.cwd, root: async () => opts.root },
    fs: { exists: async (path: string) => opts.exists.includes(path) },
    process: {
      run: async (argv: readonly string[], init?: { cwd?: string; timeoutMs?: number }) => {
        runs.push({ argv, ...(init !== undefined && { init }) })
        const err = opts.fail(init)
        if (err !== undefined) throw err
        return { exitCode: 0, stdout: 'ok', stderr: '' }
      },
    },
  } as unknown as EngineInterface
  return { $, runs }
}

describe('runCli', () => {
  test('a CLI that could not start in a removed directory starts again in the session root', async () => {
    const { $, runs } = engine({ fail: (init) => (init?.cwd === undefined ? ENOENT : undefined), cwd: '/repo/.claude/worktrees/gone', root: '/repo', exists: ['/repo'] })
    expect((await runCli($, ['/p/sminos', 'say'], { timeoutMs: 5 })).stdout).toBe('ok')
    expect(runs.map((r) => r.init)).toEqual([{ timeoutMs: 5 }, { timeoutMs: 5, cwd: '/repo' }])
  })

  test('the plugin folder where the root is gone too', async () => {
    const { $, runs } = engine({ fail: (init) => (init?.cwd === undefined ? ENOENT : undefined), cwd: '/gone', root: '/gone', exists: [] })
    await runCli($, ['/p/sminos', 'who'])
    expect(runs[1]!.init).toEqual({ cwd: '/plugin' })
  })

  test('a run whose outcome is its directory\'s is refused in words, not started elsewhere', async () => {
    const { $, runs } = engine({ fail: (init) => (init?.cwd === undefined ? ENOENT : undefined), cwd: '/repo/.claude/worktrees/gone', root: '/repo', exists: ['/repo'] })
    await expect(runCli($, ['/p/sminos', 'spawn'], {}, { stays: true })).rejects.toThrow("this session's directory (/repo/.claude/worktrees/gone) no longer exists")
    expect(runs.length).toBe(1)
  })

  test('no second start where the directory is there, the caller named one, or the failure is another', async () => {
    for (const [fail, cwd, init] of [
      [() => ENOENT, '/repo', {}],
      [() => ENOENT, '/gone', { cwd: '/x' }],
      [() => new Error('sminos: $.process.run(/p/sminos) aborted: still running after 120000ms'), '/gone', {}],
    ] as const) {
      const { $, runs } = engine({ fail, cwd, root: '/repo', exists: ['/repo'] })
      await expect(runCli($, ['/p/sminos'], init)).rejects.toThrow()
      expect(runs.length).toBe(1)
    }
  })
})
