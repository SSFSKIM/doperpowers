import type { EngineInterface } from 'claude-code'

/**
 * `$.process.run` for the sminos CLI, which finds its session by id rather
 * than by directory: run where the session is, and where that directory is
 * gone (a session that removed the worktree it sat in, its Bash call
 * beside this one), started again in the session's root, else the plugin's
 * own folder. A process that could not start ran nothing, so starting it
 * again repeats no effect; the engine says only that the command was not
 * found, naming the CLI.
 */
export async function runCli($: EngineInterface, argv: readonly string[], init: Parameters<EngineInterface['process']['run']>[1] = {}) {
  try {
    return await $.process.run(argv, init)
  } catch (err) {
    if (init?.cwd !== undefined || !/failed to start: ENOENT/.test(err instanceof Error ? err.message : String(err))) throw err
    const here = await $.session.cwd().catch(() => undefined)
    if (here !== undefined && (await $.fs.exists(here).catch(() => true))) throw err
    const root = await $.session.root().catch(() => undefined)
    const cwd = root !== undefined && root !== here && (await $.fs.exists(root).catch(() => false)) ? root : $.plugin.root
    return $.process.run(argv, { ...init, cwd })
  }
}
