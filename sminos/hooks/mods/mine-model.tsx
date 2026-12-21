import type { MineKept } from '../../types/sminos'

/** The parts of the checklist nudge (mine.tsx) that take no `$`. */

/** The binding wording (docs/doperpowers/specs/2026-12-21-thread-checklist-design.md, D4). */
export const NUDGE =
  "If you're working on long-horizon work that would benefit from tracking progress, consider using `task mine` to add items and update their status (start when you begin one, done when it is finished). Ignore this if it does not apply."

export const DEFAULT_EVERY = 40

/** N: `SMINOS_MINE_NUDGE_EVERY` when it is a positive integer, else 40. */
export const everyOf = (raw: string | undefined): number => (raw !== undefined && /^[1-9][0-9]*$/.test(raw.trim()) ? Number(raw.trim()) : DEFAULT_EVERY)

/**
 * A Bash command that runs `task mine`: `task` (a path to it too) as a command
 * word — at the start, after a separator (`;`, `&`, `|`, `(`, a newline, a
 * backtick) — followed by `mine` as its own word. Not `echo task mine`, not a
 * quoted string, not `mytask mine`.
 */
const TASK_MINE = /(?:^|[\n;&|(`])\s*(?:[^\s;&|()`'"]*\/)?task[ \t]+mine(?=$|[\s;&|)`])/

export const runsTaskMine = (command: string): boolean => TASK_MINE.test(command)

/** `sminos mine status --json`'s answer; anything else is no answer. */
export type MineStatus = { settled: boolean; open: number; cli: boolean }

export function statusOf(stdout: string): MineStatus | undefined {
  try {
    const v: unknown = JSON.parse(stdout)
    if (typeof v !== 'object' || v === null || Array.isArray(v)) return undefined
    const r = v as Record<string, unknown>
    if (r.v !== 1 || typeof r.settled !== 'boolean' || typeof r.cli !== 'boolean') return undefined
    if (typeof r.open !== 'number' || !Number.isInteger(r.open) || r.open < 0) return undefined
    return { settled: r.settled, open: r.open, cli: r.cli }
  } catch {
    return undefined
  }
}

/** A fresh conversation's state: no count, no compaction credited. */
export const freshKept = (session: string): MineKept => ({ shape: 1, session, count: 0, compacted: false, nudged: false })

/** The case 2 nudge (no open items) is still available in this conversation's segment. */
export const segmentOpen = (kept: MineKept): boolean => kept.compacted && !kept.nudged

/** Whether an answer calls for the nudge: a settled thread and a CLI that has `mine`, and open items or an unspent segment. */
export const wantsNudge = (status: MineStatus, kept: MineKept): boolean =>
  status.settled && status.cli && (status.open > 0 || segmentOpen(kept))

/** A kept value this module reads (shape 1). */
export function keptOf(value: unknown): MineKept | undefined {
  if (typeof value !== 'object' || value === null) return undefined
  const v = value as Record<string, unknown>
  return v.shape === 1 && typeof v.session === 'string' && typeof v.count === 'number' && typeof v.compacted === 'boolean' && typeof v.nudged === 'boolean'
    ? { shape: 1, session: v.session, count: v.count, compacted: v.compacted, nudged: v.nudged }
    : undefined
}
