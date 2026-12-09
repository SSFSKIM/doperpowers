export type TrackedWorktree = {
  repoRoot: string
  path: string
  branch: string
  baseHead: string
}

declare module 'claude-code' {
  interface PluginState {
    antigravity: {
      worktrees: TrackedWorktree[]
    }
  }
}
