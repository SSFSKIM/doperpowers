import type { EngineInterface, On } from 'claude-code'

import { bandLine, exchangeLine, isLive, nameOf, threadsOf } from './threads-model'
import type { Thread } from './threads-model'
import { runCli } from './run'
import { sayReport } from './message-row'

/**
 * The threads this session spawned, shown to the person: a line above the prompt while any is not retired, and a
 * pane (`/threads`, or a press on the line) with a row a thread and the person's actions on it. The model's own
 * tools (MessageAgent, StopThread) are untouched: everything here is the person's choice.
 *
 * **Which threads**: `sminos list --spawned --json`'s answer (sminos_spawned.py): those whose spawn request names
 * this session as its spawner, and members whose record's origin does.
 *
 * **The status `daemon run` keeps** (the events spec's M10, E8's row "per-spawner threads status file"; its producer
 * sminos_threads_status.py): each look first stats `$SMINOS_HOME/daemon/threads-status/mark.json` and this session's
 * `<session>.json` beside it, in-process, reading each only when its stat moved, and takes the file's `status` as
 * the answer while all of these hold: the mark names a protocol this mod reads (SUPPORTED), the file's `v` and
 * `epoch` are the mark's and its `spawner` this session, and the mark's `pass` is at most MARK_FRESH_MS old. No
 * file under a trusted mark is an answer too, of no threads (the producer keeps one only for a spawner with a row),
 * unless a spawn request of this session's is in the store: that is a spawn the producer has not written yet, or a
 * session it does not hold live, and the command answers. It starts no process then, and the timer's look is the
 * files' every tick. When any fails (no producer, another protocol, a stopped or stale one) the look is the
 * command's below, run at once as the files stop being trusted, and it comes back to the files when all hold
 * again. `SMINOS_THREADS_FILES=0` keeps the command alone. The answer is the same either way: the producer builds
 * it with the command's own function.
 *
 * **When the mod reads the command** (the files not trusted). Never awaited by a hook; one read at a time, one more
 * after it for any asked meanwhile.
 * - at the start, once;
 * - on a TICK_MS timer, when a spawn request of this session's was written or settled (spawnsMoved: one `$.fs.stat`
 *   of `$SMINOS_HOME/spawns`, and only when it moved a listing compared, each file not seen before read once for its
 *   spawner: the store is every session's), or when the session changed (a `/clear`, which raises no
 *   `session.start`: the old session's rows, press, draft and notes are dropped, a read begun before it discarded,
 *   and a press before the next read refused);
 * - after this session's SpawnThread, StopThread or MessageAgent call returns, a Bash call naming a `sminos` verb
 *   that spawns, says or stops, the pane's opening and its own actions: at once;
 * - while a thread is not retired, when a message from another session reaches this one (a prompt whose origin is a
 *   delivery: a thread's report), at most every INBOX_GAP_MS;
 * - and on the timer only while a thread is not retired: every PANE_EVERY_MS while the pane is open, else every
 *   BACKSTOP_MS. What moves a thread's state (the engine's session files) writes nothing the mod could stat cheaply,
 *   and polling it is the cost the daemon's idle bar is measured against, so the band's state word may lag by up
 *   to the backstop where nothing above fires.
 * A read that fails leaves the last answer standing and holds the timer's reads for a number of ticks that doubles
 * with each failure in a row, up to BACKOFF_MAX_TICKS (as tasks.tsx: a loaded machine's reads time out, and
 * retrying each tick is the load).
 *
 * **The person's actions**, each through `runCli` as this session (`CLAUDE_CODE_SESSION_ID`), as the model's
 * tools run them, naming the thread by its session in full (`target`, `@<uuid>`: an alias taken since by another
 * session never receives them): a message typed in the pane (`say --to <address>`; the model is told, with its next prompt, what
 * the person sent as it, so a reply to that is not a surprise), or one put in the prompt for Claude to send; halt
 * and retire (`stop-thread`), each behind a second press; for a thread on this machine, its transcript (a `file:`
 * link on the terminal, its path copied on a surface that draws only `https:` links) and `sminos watch <session>`
 * copied for a terminal.
 *
 * **What a read costs.** The files: two `$.fs.stat` a look, a read only of what moved. The command (measured on a
 * machine of ~100 members in the caller's project, 2026-12-20): 0.3–0.45 s in the verb, ~0.5 s wall and CPU on the
 * CLI's own path, the view of the project (view_of) most of it.
 *
 * A session marked `SMNS_INTERNAL` runs none of it.
 */

export const PANE = 'sminos-threads'
export const COMMAND = 'threads'
export const TICK_MS = 5_000
export const BACKSTOP_MS = 180_000
export const PANE_EVERY_MS = 10_000
export const INBOX_GAP_MS = 10_000
/** A prompt's origins that are a message another session sent this one. */
const DELIVERED = new Set(['peer', 'peer-send-message', 'projects-relay', 'unclassified'])
export const BACKOFF_MAX_TICKS = 60
/** The protocols of the producer's files this mod reads (sminos_threads_status.PROTOCOL). */
export const SUPPORTED = new Set([1])
/** The oldest a mark's `pass` may be for its files to be trusted (the producer stamps it every 20 s). */
export const MARK_FRESH_MS = 60_000
const READ_TIMEOUT_MS = 15_000
const ACT_TIMEOUT_MS = 120_000
/** The tools whose result can change what the view shows. */
const TOOLS = /^(?:SpawnThread|StopThread|MessageAgent)$/
/** A Bash call that runs a sminos verb which spawns, says or stops. */
const VERBS = /\bsminos(?:\.py)?\s+(?:[^|;&\n]*\s)?(?:spawn|say|halt|retire|remove|stop-thread)\b/

type Run = (args: string[], init?: { stdin?: string; timeoutMs?: number }) => Promise<{ exitCode: number; stdout: string; stderr: string }>

/** One spawn request's file as the directory lists it: its name and `size:mtime`. */
export type SpawnEntry = { name: string; key: string }

/** What the mod reaches the engine through: closures made in its `session.start` hook (portOf); a test hands its own. */
export type ThreadsPort = {
  run: Run
  session: () => Promise<string>
  /** The spawn store's stat as one string, `absent` where it is not there. */
  spawnsStat: () => Promise<string>
  /** The spawn store's `<rid>.json` files; and the spawner a request names (its `session`), or undefined. */
  spawnsList: () => Promise<SpawnEntry[]>
  spawnerOf: (name: string) => Promise<string | undefined>
  now: () => Promise<number>
  /** The producer's directory (daemon/threads-status), or undefined where its files are not to be read. */
  statusDir?: string
  /** A file's stat as one string, `absent` where it is not there; and its text. */
  statOf: (path: string) => Promise<string>
  readText: (path: string) => Promise<string>
  redraw: () => void
  log: (text: string) => void
}

type Pending = { kind: 'halt' | 'retire'; session: string }

type ThreadsState = {
  port?: ThreadsPort
  /** The session the view is of: a `/clear` hands the process another, and everything below is the old one's. */
  session?: string
  threads?: Thread[]
  /** When the last read that answered was taken. */
  readAt: number
  /** The spawn store's stat, and each request file seen: its key and its spawner (which a request never changes). */
  spawnsKey?: string
  spawns?: Map<string, { key: string; spawner?: string }>
  /** The last listing of the store read every file's spawner: what `spawns` holds is the store, not part of it. */
  spawnsWhole?: boolean
  reading?: Promise<void>
  again: boolean
  againForced?: boolean
  /** prime() could not list the store: the first snapshot taken later is no baseline the start's read covered. */
  unprimed: boolean
  /** The producer's mark as last read, by its stat; the session's file last adopted (`absent` for none). */
  mark?: { key: string; v?: number; epoch?: string; pass?: number }
  file?: { key: string; session: string; epoch: string }
  /** Where the answer last adopted came from: the files falling out of trust run the command at once. */
  source?: 'file' | 'command'
  /** A read failed and none has answered since: the timer reads again once its hold is over, whatever else holds. */
  owed: boolean
  ticks: number
  failures: number
  heldUntil: number
  paneOpen: boolean
  /** The thread whose halt or retire waits for its second press; the thread a message is being written to. */
  confirm?: Pending
  composing?: string
  /** What is typed in that field so far: a redraw (each read, while the pane is open) draws it back. */
  draft?: string
  /** The last action's outcome, drawn at the pane's head. */
  notice?: string
  /** What the person sent, for the next prompt of the session it was sent as. */
  told: { session: string; text: string }[]
}

const state: ThreadsState = { readAt: 0, again: false, owed: false, unprimed: false, ticks: 0, failures: 0, heldUntil: 0, paneOpen: false, told: [] }

/** Forgets everything (tests). */
export function resetThreads() {
  Object.assign(state, {
    port: undefined, session: undefined, threads: undefined, readAt: 0, mark: undefined, file: undefined, source: undefined, spawnsKey: undefined, spawns: undefined, spawnsWhole: undefined,
    reading: undefined, again: false, againForced: undefined, owed: false, unprimed: false, ticks: 0, failures: 0, heldUntil: 0, paneOpen: false, confirm: undefined,
    composing: undefined, draft: undefined, notice: undefined, told: [],
  })
}

/** The view's state (tests). */
export const threadsNow = () => state

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))
const firstLine = (text: string) => text.trim().split('\n')[0]?.slice(0, 300) ?? ''

/**
 * The view taken to `session`: what it held of another session (a `/clear`'s predecessor) is dropped, the rows, a
 * pending press and a draft with it; what was told for that session stays its own (takeTold).
 */
function adoptSession(port: ThreadsPort, session: string) {
  if (state.session === session) return
  const had = state.session !== undefined
  Object.assign(state, { session, threads: undefined, readAt: 0, confirm: undefined, composing: undefined, draft: undefined, notice: undefined })
  if (had) port.redraw()
}

/** An answer taken, from the files or the command: drawn again when it changed (or while the pane is open). */
async function adopt(port: ThreadsPort, threads: Thread[]) {
  state.readAt = await port.now()
  const before = JSON.stringify(state.threads)
  state.threads = threads
  if (JSON.stringify(threads) !== before || state.paneOpen) port.redraw()
}

const recordOf = (text: string): Record<string, unknown> | undefined => {
  try {
    const v: unknown = JSON.parse(text)
    return typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : undefined
  } catch {
    return undefined
  }
}

/**
 * Whether the spawn store may hold a request of `session`'s: one as last listed, or a listing that was not whole
 * (never taken, failed, or a file's spawner not read), which cannot tell there is none.
 */
const ownRequest = (session: string) =>
  state.spawns === undefined || state.spawnsWhole !== true || [...state.spawns.values()].some((f) => f.spawner === session)

/**
 * The producer's answer for `session` (the header): 'adopted' (taken now), 'same' (what was taken still stands),
 * 'left' (the process left `session` during the look: nothing taken, the tick's `/clear` check reads for its
 * successor) or 'untrusted' (the command answers).
 */
export async function fromFiles(port: ThreadsPort, session: string): Promise<'adopted' | 'same' | 'left' | 'untrusted'> {
  const dir = port.statusDir
  if (dir === undefined) return 'untrusted'
  const markPath = `${dir}/mark.json`
  const markKey = await port.statOf(markPath)
  if (markKey === 'absent') return 'untrusted'
  if (state.mark?.key !== markKey) {
    const m = recordOf(await port.readText(markPath).catch(() => ''))
    state.mark = {
      key: markKey,
      v: typeof m?.v === 'number' ? m.v : undefined,
      epoch: typeof m?.epoch === 'string' ? m.epoch : undefined,
      pass: typeof m?.pass === 'number' ? m.pass : undefined,
    }
  }
  const mark = state.mark
  if (mark.v === undefined || !SUPPORTED.has(mark.v) || mark.epoch === undefined || mark.pass === undefined) return 'untrusted'
  if ((await port.now()) - mark.pass > MARK_FRESH_MS) return 'untrusted'
  const path = `${dir}/${session}.json`
  const key = await port.statOf(path)
  const held = state.file
  if (key === 'absent' && ownRequest(session)) return 'untrusted'
  if (state.source === 'file' && held !== undefined && held.key === key && held.session === session && held.epoch === mark.epoch) {
    return 'same'
  }
  let threads: Thread[] | undefined = []
  if (key !== 'absent') {
    const f = recordOf(await port.readText(path).catch(() => ''))
    if (f === undefined || f.v !== mark.v || f.epoch !== mark.epoch || f.spawner !== session) return 'untrusted'
    threads = threadsOf(JSON.stringify(f.status), session)
    if (threads === undefined) return 'untrusted'
  }
  if ((await port.session()) !== session || state.session !== session) return 'left'
  state.file = { key, session, epoch: mark.epoch }
  await adopt(port, threads)
  return 'adopted'
}

/**
 * One look: the producer's files while they are trusted; else the command, when `forced` (a trigger, or the
 * timer's reason: above) or at once as the files stop being trusted.
 */
async function read(port: ThreadsPort, forced: boolean) {
  const session = await port.session()
  adoptSession(port, session)
  try {
    const files = await fromFiles(port, session)
    if (files === 'left') return
    if (files !== 'untrusted') {
      state.source = 'file'
      state.owed = false
      return
    }
  } catch (error) {
    port.log(`threads: the threads' status files were not read: ${message(error)}`)
  }
  const wasFile = state.source === 'file'
  state.source = 'command'
  if (!forced && !wasFile) return
  try {
    const out = await port.run(['list', '--spawned', '--json'], { timeoutMs: READ_TIMEOUT_MS })
    const threads = out.exitCode === 0 ? threadsOf(out.stdout, session) : undefined
    if (threads === undefined) {
      throw new Error(`exit ${out.exitCode}: ${firstLine(out.stderr)}`)
    }
    state.failures = 0
    state.heldUntil = 0
    state.owed = false
    // An answer for a session the process has left since (a `/clear` during the read) is no answer for its successor.
    if ((await port.session()) !== session || state.session !== session) return
    await adopt(port, threads)
  } catch (error) {
    state.failures += 1
    state.owed = true
    const hold = Math.min(2 ** (state.failures - 1), BACKOFF_MAX_TICKS)
    state.heldUntil = state.ticks + hold
    port.log(`threads: the spawned threads were not read (${state.failures} in a row; the timer's next in ${hold} ticks): ${message(error)}`)
  }
}

/** One read (above): one at a time, one more after it for any asked meanwhile (forced if any of them was). */
export async function look(port: ThreadsPort, forced = true): Promise<void> {
  if (state.reading !== undefined) {
    state.again = true
    state.againForced = (state.againForced ?? false) || forced
    return state.reading
  }
  const reading = read(port, forced).catch((error: unknown) => port.log(`threads: a look failed: ${message(error)}`))
  state.reading = reading
  await reading
  state.reading = undefined
  if (state.again) {
    const againForced = state.againForced ?? false
    state.again = false
    state.againForced = undefined
    await look(port, againForced)
  }
}

/**
 * Whether the spawn store moved for `session`: a request of its own written or settled since the store was last
 * looked at. Every session on the machine shares the store, so a move alone is no reason for the full read: the
 * listing's entries are compared, and only a request file not seen before is read, for its spawner. The first look
 * learns the store and answers false: prime() makes it before the start's read, which covers what it saw.
 */
export async function spawnsMoved(port: ThreadsPort, session: string): Promise<boolean> {
  const key = await port.spawnsStat()
  if (key === state.spawnsKey) return false
  let entries: SpawnEntry[]
  try {
    entries = key === 'absent' ? [] : await port.spawnsList()
  } catch (error) {
    state.spawnsWhole = false
    throw error
  }
  const first = state.spawns === undefined
  const before = state.spawns ?? new Map<string, { key: string; spawner?: string }>()
  const after = new Map<string, { key: string; spawner?: string }>()
  let moved = false
  let whole = true
  for (const e of entries) {
    const known = before.get(e.name)
    const spawner = known?.spawner ?? (await port.spawnerOf(e.name).catch(() => undefined))
    // A file not read (mid-write, or refused) is left out, and the store's key not taken: the next tick reads it again.
    if (spawner === undefined) {
      whole = false
      continue
    }
    after.set(e.name, { key: e.key, spawner })
    if (spawner === session && (known === undefined || known.key !== e.key)) moved = true
  }
  state.spawns = after
  state.spawnsWhole = whole
  if (whole) state.spawnsKey = key
  // The first snapshot is the baseline only when it was taken before the start's read (prime); one taken after a
  // failed prime cannot tell what that read covered, so a request of this session's in it reads again.
  if (first) return state.unprimed && [...after.values()].some((f) => f.spawner === session)
  return moved
}

/** The store learned before the start's read, so a request settling after that read is a move the timer sees. */
export async function prime(port: ThreadsPort) {
  try {
    await spawnsMoved(port, await port.session())
  } catch (error) {
    state.unprimed = true
    port.log(`threads: the spawn store was not listed: ${message(error)}`)
  }
}

/**
 * The timer's tick: the files' look every tick (two stats); the command when the session changed (a `/clear`),
 * when a request of this session's moved in the spawn store, when a read is owed, or when a live view's interval
 * has passed, never while a failure holds it.
 */
export async function tick(port: ThreadsPort) {
  state.ticks += 1
  if (state.reading !== undefined) return
  try {
    const session = await port.session()
    if (state.session !== undefined && session !== state.session) {
      adoptSession(port, session)
      void look(port)
      return
    }
    // A store not listed leaves the files' look standing (an absent file is then not trusted: ownRequest).
    const moved = await spawnsMoved(port, session).catch((error: unknown) => {
      port.log(`threads: the spawn store was not listed: ${message(error)}`)
      return false
    })
    const every = state.paneOpen ? PANE_EVERY_MS : BACKSTOP_MS
    const due = moved || state.owed || (isLive(state.threads) && (await port.now()) - state.readAt >= every)
    const command = due && state.ticks >= state.heldUntil
    // The files' look costs two stats; with none to read (SMINOS_THREADS_FILES=0) a tick with no reason reads nothing.
    if (command || port.statusDir !== undefined) void look(port, command)
  } catch (error) {
    port.log(`threads: the tick failed: ${message(error)}`)
  }
}

const trigger = () => {
  if (state.port !== undefined) void look(state.port)
}

/** A message from another session reached this one: a read, while a thread is live and none was taken just now. */
export async function delivered(port: ThreadsPort) {
  if (isLive(state.threads) && (await port.now()) - state.readAt >= INBOX_GAP_MS) void look(port)
}

// ------------------------------------------------------------------ the person's actions

/** Whether the view is still of the session the process is: a press between a `/clear` and the next read is refused. */
async function current(port: ThreadsPort): Promise<boolean> {
  if ((await port.session()) === state.session) return true
  state.notice = 'this session changed (a /clear): read again, then act'
  port.redraw()
  void look(port)
  return false
}

/**
 * Sends `text` to a thread as this session (`say --to --json`, MessageAgent's contract): the pane says what sminos
 * said of the recipient (sent, held, pending, uncertain), and the model hears of it with its next prompt whenever a
 * write was accepted, a delivery still uncertain included, so a retry is the person's informed choice.
 */
export async function send(port: ThreadsPort, t: Thread, text: string) {
  const body = text.trim()
  if (body === '' || t.target === '' || !(await current(port))) return
  const session = state.session as string
  state.composing = undefined
  state.draft = undefined
  state.notice = `sending to ${nameOf(t)}…`
  port.redraw()
  try {
    const r = await port.run(['say', '--require-session', '--json', '--to', t.target, '--', '-'], { stdin: body, timeoutMs: ACT_TIMEOUT_MS })
    const report = sayReport(r.stdout)
    const entry = report?.recipients[0]
    const accepted = report !== undefined ? !report.nothing_sent : r.exitCode === 0
    const said = entry?.status ?? entry?.reason ?? (firstLine(r.stderr || r.stdout) || `exit ${r.exitCode}`)
    // The identity the tag resolved to, where it is not the thread the row shows: said, never hidden.
    const reached = entry?.session !== undefined && entry.session !== t.session ? `${entry.alias ?? 'another session'} (@${entry.session})` : undefined
    const other = reached !== undefined ? ` (it reached ${reached}, not ${t.alias})` : ''
    state.notice = accepted ? `${nameOf(t)}: ${said}${other}` : `not sent to ${nameOf(t)}: ${said}`
    if (accepted) {
      state.told.push({
        session,
        text: reached === undefined
          ? `The person sent this message to the thread ${t.alias} (${t.target}) from the threads pane, as this session (sminos: ${said}); a reply from it answers this:\n${body}`
          : `The person sent this message from the threads pane, as this session, to the thread ${t.alias} (${t.target}); sminos delivered it to ${reached} (${said}), whose reply answers this:\n${body}`,
      })
    }
  } catch (error) {
    state.notice = `${nameOf(t)}: the send's outcome is not known (${message(error)}); look before sending again`
  }
  port.redraw()
  void look(port)
}

/** Halts or retires a thread (its second press). */
export async function stop(port: ThreadsPort, t: Thread, kind: 'halt' | 'retire') {
  state.confirm = undefined
  if (t.target === '' || !(await current(port))) return
  state.notice = `${kind === 'halt' ? 'halting' : 'retiring'} ${nameOf(t)}…`
  port.redraw()
  try {
    const r = await port.run(['stop-thread', '--mode', kind, '--', t.target], { timeoutMs: ACT_TIMEOUT_MS })
    state.notice = r.exitCode === 0
      ? `${nameOf(t)} ${kind === 'halt' ? 'halted' : 'retired'}`
      : `${nameOf(t)} not ${kind === 'halt' ? 'halted' : 'retired'}: ${firstLine(r.stderr || r.stdout) || `exit ${r.exitCode}`}`
  } catch (error) {
    state.notice = `${nameOf(t)} not ${kind === 'halt' ? 'halted' : 'retired'}: ${message(error)}`
  }
  port.redraw()
  void look(port)
}

/** The notes the model of `session` reads with its next prompt, taken once; another session's are dropped. */
export function takeTold(session: string): string[] {
  const told = state.told.filter((t) => t.session === session).map((t) => t.text)
  state.told = []
  return told
}

// ------------------------------------------------------------------ the engine

/** The sminos home as the command resolves it: SMINOS_HOME, else DAEMON_HOME, else ~/.claude/sminos. */
async function sminosHome($: EngineInterface): Promise<string> {
  const own = (await $.env.get('SMINOS_HOME')) || (await $.env.get('DAEMON_HOME'))
  return own || `${(await $.env.get('HOME')) ?? ''}/.claude/sminos`
}

function portOf($: EngineInterface, home: string, files: boolean): ThreadsPort {
  const command = `${$.plugin.root}/skills/sminos/scripts/sminos`
  return {
    run: async (args, init = {}) =>
      runCli($, [command, ...args], { ...init, env: { CLAUDE_CODE_SESSION_ID: await $.session.id() } }),
    session: () => $.session.id(),
    spawnsStat: () =>
      $.fs.stat(`${home}/spawns`).then(
        (s) => `${s.kind}:${s.size}:${s.mtimeMs}`,
        () => 'absent',
      ),
    spawnsList: async () =>
      (await $.fs.list(`${home}/spawns`))
        .filter((e) => e.kind === 'file' && /^[0-9a-f]{16}\.json$/.test(e.name))
        .map((e) => ({ name: e.name, key: `${e.size}:${e.mtimeMs}` })),
    spawnerOf: async (name) => {
      const v: unknown = JSON.parse(await $.fs.read(`${home}/spawns/${name}`))
      const spawner = typeof v === 'object' && v !== null ? (v as { session?: unknown }).session : undefined
      return typeof spawner === 'string' ? spawner : undefined
    },
    now: () => $.clock.now(),
    statusDir: files ? `${home}/daemon/threads-status` : undefined,
    statOf: (path) =>
      $.fs.stat(path).then(
        (st) => `${st.kind}:${st.size}:${st.mtimeMs}`,
        () => 'absent',
      ),
    readText: (path) => $.fs.read(path),
    redraw: () => $.ui.invalidate('ui.render'),
    log: (text) => $.ui.log(text, { to: 'debug' }),
  }
}

async function openPane($: EngineInterface) {
  const opened = await $.ui.open({ id: PANE, title: 'Threads' })
  state.paneOpen = true
  trigger()
  return opened
}

/** The line above the prompt: beneath the tasks' line, above what the hooks beneath drew; a press opens the pane. */
export function registerThreadsBand(on: On) {
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const line = bandLine(state.threads)
    if (line === undefined || e.props.hasSurvey) {
      return next(e)
    }
    const inner = await next(e)
    const { Box, Button } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        <Button key="threads-band" plain dimColor label={line} onPress={() => void openPane($)} />
        {inner}
      </Box>
    )
  })
}

function paneTree($: EngineInterface, kit: ReturnType<EngineInterface['ui']['resolve']>, surface: string, now: number) {
  const { Box, Button, Text, Input, Link } = kit
  const port = state.port
  const threads = state.threads ?? []
  const shown = threads.filter((t) => t.state !== 'retired')
  const retired = threads.length - shown.length
  const redraw = () => port?.redraw()
  // The field takes the keys at once: the pane given the keyboard, its ring put on the field (a press alone leaves them
  // where they were, and what is typed next would go to the prompt).
  const compose = async (t: Thread) => {
    state.composing = t.session
    state.draft = undefined
    redraw()
    await $.ui.open({ id: PANE, title: 'Threads', focus: true }).catch(() => undefined)
    await $.ui.focus({ requestId: PANE, key: `compose:${t.session}` }).catch(() => undefined)
  }
  const copy = (on: Parameters<EngineInterface['ui']['copy']>[0]['surface'], text: string) =>
    void $.ui.copy({ text, surface: on }).then(
      (c) => { state.notice = c.isCopied ? `copied: ${text}` : `not copied: ${c.reason}`; redraw() },
      (error: unknown) => { state.notice = `not copied: ${message(error)}`; redraw() },
    )
  const head = state.threads === undefined
    ? 'reading…'
    : `${shown.length} thread${shown.length === 1 ? '' : 's'} this session spawned`
  return (
    <Box flexDirection="column" gap="sm">
      <Box gap="sm">
        <Text dimColor>{head}</Text>
        <Button key="refresh" dimColor label="refresh" onPress={trigger} />
      </Box>
      {state.notice !== undefined && <Text>{state.notice}</Text>}
      {state.threads !== undefined && shown.length === 0 && <Text dimColor>No thread this session spawned is running or stopped.</Text>}
      {shown.map((t) => {
        const ex = exchangeLine(t.exchange, now)
        const reach = t.target !== ''
        const confirming = state.confirm?.session === t.session ? state.confirm : undefined
        return (
          <Box key={`row:${t.session}`} flexDirection="column">
            <Box gap="sm">
              <Text bold>{t.alias}</Text>
              <Text dimColor>{t.local ? 'here' : t.machine || 'unknown machine'}</Text>
              <Text color={t.state === 'busy' ? 'success' : t.state === 'waiting' ? 'warning' : t.state === 'unreachable' ? 'error' : undefined} dimColor={t.state === 'stopped'}>
                {t.state}
              </Text>
              {t.address !== '' && <Text dimColor>{t.address}</Text>}
            </Box>
            {t.charge !== '' && t.charge !== t.alias && <Text wrap="truncate-end">  works on: {t.charge}</Text>}
            <Text dimColor wrap="truncate-end">  {ex ?? 'no exchange with this session found'}</Text>
            {confirming !== undefined ? (
              <Box gap="sm" flexWrap="wrap" paddingLeft={2}>
                <Text>{confirming.kind === 'halt' ? `Halt ${nameOf(t)}? It stops now and wakes when messaged.` : `Retire ${nameOf(t)}? It ends for good.`}</Text>
                <Button key={`yes:${t.session}`} variant="primary" label={`yes, ${confirming.kind}`}
                  onPress={() => port !== undefined && void stop(port, t, confirming.kind)} />
                <Button key={`no:${t.session}`} label="cancel" onPress={() => { state.confirm = undefined; redraw() }} />
              </Box>
            ) : (
              <Box gap="sm" flexWrap="wrap" paddingLeft={2}>
                {reach && <Button key={`msg:${t.session}`} label="message" onPress={() => void compose(t)} />}
                {reach && <Button key={`draft:${t.session}`} dimColor label="via Claude"
                  onPress={() => void $.prompt.fill({ text: `Message ${t.alias} (MessageAgent to ${t.target}): `, mode: 'insert' })} />}
                {reach && t.state !== 'stopped' && <Button key={`halt:${t.session}`} label="halt"
                  onPress={() => { state.confirm = { kind: 'halt', session: t.session }; redraw() }} />}
                {reach && <Button key={`retire:${t.session}`} label="retire"
                  onPress={() => { state.confirm = { kind: 'retire', session: t.session }; redraw() }} />}
                {/* The session in full, bare: watch takes it from any terminal here and follows a hand-off. */}
                {t.local && <Button key={`watch:${t.session}`} dimColor label="watch" onPress={(press) => copy(press.surface, `sminos watch ${t.session}`)} />}
                {/* A terminal opens a file: link; a remote surface draws only https: ones, so there the path is copied. */}
                {t.transcript !== null && (surface === 'terminal'
                  ? <Link href={`file://${encodeURI(t.transcript)}`} label="transcript" />
                  : <Button key={`transcript:${t.session}`} dimColor label="transcript path" onPress={(press) => copy(press.surface, t.transcript ?? '')} />)}
              </Box>
            )}
            {state.composing === t.session && (
              <Box gap="sm">
                <Input key={`compose:${t.session}`} autoFocus label={`to ${nameOf(t)}`} placeholder="sent as this session" submitLabel="send"
                  value={state.draft} onInput={(value) => { state.draft = value }}
                  onSubmit={(value) => port !== undefined && void send(port, t, value)} />
                <Button key={`nocompose:${t.session}`} dimColor label="cancel" onPress={() => { state.composing = undefined; state.draft = undefined; redraw() }} />
              </Box>
            )}
          </Box>
        )
      })}
      {retired > 0 && <Text dimColor>{retired} retired</Text>}
    </Box>
  )
}

/** The reads, the command, the pane and the model's note. */
export function registerThreads(on: On) {
  on('session.start', { cwd: /^/ }, async ($, e, next) => {
    const result = await next(e)
    if ((await $.env.get('SMNS_INTERNAL')) !== undefined) {
      return result
    }
    await $.command.register({ name: COMMAND, description: 'Show the threads this session spawned, and act on them', immediate: true })
      .catch((error: unknown) => $.ui.log(`threads: /${COMMAND} was not registered (${message(error)})`, { to: 'debug' }))
    if (state.port === undefined) {
      const port = portOf($, await sminosHome($), (await $.env.get('SMINOS_THREADS_FILES')) !== '0')
      state.port = port
      $.clock.every(TICK_MS, () => void tick(port))
    }
    // A reload keeps the pane up: the engine's record says so.
    state.paneOpen = (await $.ui.panes().catch(() => [])).some((p) => p.id === PANE)
    const port = state.port
    void prime(port).then(() => look(port))
    return result
  }).catch((_$, e, next) => next(e))

  on('command.run', { command: COMMAND }, async ($) => {
    await openPane($)
    return {}
  }).catch((_$, _e, next) => ({ text: `threads: the pane did not open (${next.error.message ?? next.error.kind ?? 'unknown'})` }))

  on('ui.close', { id: PANE }, (_$, e, next) => {
    state.paneOpen = false
    state.confirm = undefined
    state.composing = undefined
    state.draft = undefined
    return next(e)
  }).catch((_$, e, next) => next(e))

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => paneTree($, $.ui.resolve(e), e.surface, await $.clock.now()))

  // No `.catch` on these two: what throws there is `next(e)` itself, and passing again would run the call twice.
  on('tool.call', { tool: TOOLS }, async (_$, e, next) => {
    const result = await next(e)
    trigger()
    return result
  })
  on('tool.call', { tool: 'Bash' }, async (_$, e, next) => {
    const result = await next(e)
    if (typeof e.command === 'string' && VERBS.test(e.command)) trigger()
    return result
  })
  // What the person sent as this session reaches the model with its next prompt, whatever its origin; a message
  // another session sent (a thread's report) asks for a read.
  on('prompt.submit', { text: /^/ }, async ($, e, next) => {
    if (state.port !== undefined && DELIVERED.has(e.origin?.kind ?? '')) void delivered(state.port)
    if (state.told.length === 0) return next(e)
    const told = takeTold(await $.session.id())
    return told.length === 0 ? next(e) : next({ ...e, context: [...(e.context ?? []), ...told] })
  }).catch((_$, e, next) => next(e))
}
