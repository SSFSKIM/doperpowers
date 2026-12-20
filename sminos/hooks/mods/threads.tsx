import type { EngineInterface, On } from 'claude-code'

import { bandLine, exchangeLine, isLive, nameOf, threadsOf } from './threads-model'
import type { Thread } from './threads-model'
import { runCli } from './run'

/**
 * The threads this session spawned, shown to the person: a line above the prompt while any is not retired, and a
 * pane (`/threads`, or a press on the line) with a row a thread and the person's actions on it. The model's own
 * tools (MessageAgent, StopThread) are untouched: everything here is the person's choice.
 *
 * **Which threads**: `sminos list --spawned --json` (sminos_spawned.py): those whose spawn request names this
 * session as its spawner, and members whose record's origin does. A `list` call, so `daemon run`'s executor
 * serves it (the thin path) where its code is the CLI's.
 *
 * **When the mod reads it.** Never awaited by a hook; one read at a time, one more after it for any asked meanwhile.
 * - at the start, once;
 * - on a TICK_MS timer, when one `$.fs.stat` of `$SMINOS_HOME/spawns` moved since the last read (a spawn request
 *   written, or settled);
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
 * tools run them: a message typed in the pane (`say --to <address>`; the model is told, with its next prompt, what
 * the person sent as it, so a reply to that is not a surprise), or one put in the prompt for Claude to send; halt
 * and retire (`stop-thread`), each behind a second press; for a thread on this machine, its transcript (a `file:`
 * link on the terminal, its path copied on a surface that draws only `https:` links) and `sminos watch @<short>`
 * copied for a terminal.
 *
 * **What a read costs** (measured on a machine of ~100 members in the caller's project, 2026-12-20): 0.3–0.45 s
 * in the verb, ~0.5 s wall and CPU on the CLI's own path, the view of the project (view_of) most of it; served,
 * the interpreter's start and import go. A session that spawned nothing reads once at its start and again only
 * when the spawn store moves; one with a live thread, once a message reaches it, every 10 s while its pane is open,
 * else every 3 min. The daemon keeping this status (as daemon/tasks-status for the Task Board) is the home this
 * read gives way to: sminos-dianosis's redesign.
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
const READ_TIMEOUT_MS = 15_000
const ACT_TIMEOUT_MS = 120_000
/** The tools whose result can change what the view shows. */
const TOOLS = /^(?:SpawnThread|StopThread|MessageAgent)$/
/** A Bash call that runs a sminos verb which spawns, says or stops. */
const VERBS = /\bsminos(?:\.py)?\s+(?:[^|;&\n]*\s)?(?:spawn|say|halt|retire|remove|stop-thread)\b/

type Run = (args: string[], init?: { stdin?: string; timeoutMs?: number }) => Promise<{ exitCode: number; stdout: string; stderr: string }>

/** What the mod reaches the engine through: closures made in its `session.start` hook (portOf); a test hands its own. */
export type ThreadsPort = {
  run: Run
  session: () => Promise<string>
  /** The spawn store's stat as one string, `absent` where it is not there. */
  spawnsStat: () => Promise<string>
  now: () => Promise<number>
  redraw: () => void
  log: (text: string) => void
}

type Pending = { kind: 'halt' | 'retire'; session: string }

type ThreadsState = {
  port?: ThreadsPort
  threads?: Thread[]
  /** When the last read that answered was taken, and the store's stat it was taken against. */
  readAt: number
  spawnsKey?: string
  reading?: Promise<void>
  again: boolean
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
  /** What the person sent as this session, for the model's next prompt. */
  told: string[]
}

const state: ThreadsState = { readAt: 0, again: false, ticks: 0, failures: 0, heldUntil: 0, paneOpen: false, told: [] }

/** Forgets everything (tests). */
export function resetThreads() {
  Object.assign(state, {
    port: undefined, threads: undefined, readAt: 0, spawnsKey: undefined, reading: undefined, again: false,
    ticks: 0, failures: 0, heldUntil: 0, paneOpen: false, confirm: undefined, composing: undefined, draft: undefined, notice: undefined,
    told: [],
  })
}

/** The view's state (tests). */
export const threadsNow = () => state

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))
const firstLine = (text: string) => text.trim().split('\n')[0]?.slice(0, 300) ?? ''

async function read(port: ThreadsPort) {
  try {
    const [session, key] = await Promise.all([port.session(), port.spawnsStat()])
    const out = await port.run(['list', '--spawned', '--json'], { timeoutMs: READ_TIMEOUT_MS })
    const threads = out.exitCode === 0 ? threadsOf(out.stdout, session) : undefined
    if (threads === undefined) {
      throw new Error(`exit ${out.exitCode}: ${firstLine(out.stderr)}`)
    }
    state.failures = 0
    state.heldUntil = 0
    state.spawnsKey = key
    state.readAt = await port.now()
    const before = JSON.stringify(state.threads)
    state.threads = threads
    if (JSON.stringify(threads) !== before || state.paneOpen) port.redraw()
  } catch (error) {
    state.failures += 1
    const hold = Math.min(2 ** (state.failures - 1), BACKOFF_MAX_TICKS)
    state.heldUntil = state.ticks + hold
    port.log(`threads: the spawned threads were not read (${state.failures} in a row; the timer's next in ${hold} ticks): ${message(error)}`)
  }
}

/** One read (above): one at a time, one more after it for any asked meanwhile. */
export async function look(port: ThreadsPort): Promise<void> {
  if (state.reading !== undefined) {
    state.again = true
    return state.reading
  }
  const reading = read(port)
  state.reading = reading
  await reading
  state.reading = undefined
  if (state.again) {
    state.again = false
    await look(port)
  }
}

/** The timer's tick: a read when the spawn store moved, or when a live view's interval has passed. */
export async function tick(port: ThreadsPort) {
  state.ticks += 1
  if (state.ticks < state.heldUntil || state.reading !== undefined) return
  const key = await port.spawnsStat().catch(() => 'absent')
  const every = state.paneOpen ? PANE_EVERY_MS : BACKSTOP_MS
  const due = isLive(state.threads) && (await port.now()) - state.readAt >= every
  if (key !== state.spawnsKey || due) void look(port)
}

const trigger = () => {
  if (state.port !== undefined) void look(state.port)
}

/** A message from another session reached this one: a read, while a thread is live and none was taken just now. */
export async function delivered(port: ThreadsPort) {
  if (isLive(state.threads) && (await port.now()) - state.readAt >= INBOX_GAP_MS) void look(port)
}

// ------------------------------------------------------------------ the person's actions

/** Sends `text` to a thread as this session; the model hears of it with its next prompt. */
export async function send(port: ThreadsPort, t: Thread, text: string) {
  const body = text.trim()
  if (body === '') return
  state.composing = undefined
  state.draft = undefined
  state.notice = `sending to ${nameOf(t)}…`
  port.redraw()
  try {
    const r = await port.run(['say', '--require-session', '--to', t.address, '--', '-'], { stdin: body, timeoutMs: ACT_TIMEOUT_MS })
    if (r.exitCode === 0) {
      state.notice = `sent to ${nameOf(t)}`
      state.told.push(
        `The person sent this message to the thread ${t.alias} (${t.address}) from the threads pane, as this session; a reply from it answers this:\n${body}`,
      )
    } else {
      state.notice = `not sent to ${nameOf(t)}: ${firstLine(r.stderr || r.stdout) || `exit ${r.exitCode}`}`
    }
  } catch (error) {
    state.notice = `not sent to ${nameOf(t)}: ${message(error)}`
  }
  port.redraw()
  void look(port)
}

/** Halts or retires a thread (its second press). */
export async function stop(port: ThreadsPort, t: Thread, kind: 'halt' | 'retire') {
  state.confirm = undefined
  state.notice = `${kind === 'halt' ? 'halting' : 'retiring'} ${nameOf(t)}…`
  port.redraw()
  try {
    const r = await port.run(['stop-thread', '--mode', kind, '--', t.address], { timeoutMs: ACT_TIMEOUT_MS })
    state.notice = r.exitCode === 0
      ? `${nameOf(t)} ${kind === 'halt' ? 'halted' : 'retired'}`
      : `${nameOf(t)} not ${kind === 'halt' ? 'halted' : 'retired'}: ${firstLine(r.stderr || r.stdout) || `exit ${r.exitCode}`}`
  } catch (error) {
    state.notice = `${nameOf(t)} not ${kind === 'halt' ? 'halted' : 'retired'}: ${message(error)}`
  }
  port.redraw()
  void look(port)
}

/** The notes the model reads with its next prompt, taken once. */
export function takeTold(): string[] {
  const told = state.told
  state.told = []
  return told
}

// ------------------------------------------------------------------ the engine

/** The sminos home as the command resolves it: SMINOS_HOME, else DAEMON_HOME, else ~/.claude/sminos. */
async function sminosHome($: EngineInterface): Promise<string> {
  const own = (await $.env.get('SMINOS_HOME')) || (await $.env.get('DAEMON_HOME'))
  return own || `${(await $.env.get('HOME')) ?? ''}/.claude/sminos`
}

function portOf($: EngineInterface, home: string): ThreadsPort {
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
    now: () => $.clock.now(),
    redraw: () => $.ui.invalidate('ui.render'),
    log: (text) => $.ui.log(text, { to: 'debug' }),
  }
}

async function openPane($: EngineInterface) {
  state.paneOpen = true
  await $.ui.open({ id: PANE, title: 'Threads' })
  trigger()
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
        const reach = t.address !== ''
        const confirming = state.confirm?.session === t.session ? state.confirm : undefined
        return (
          <Box key={`row:${t.session}`} flexDirection="column">
            <Box gap="sm">
              <Text bold>{t.alias}</Text>
              <Text dimColor>{t.local ? 'here' : t.machine || 'unknown machine'}</Text>
              <Text color={t.state === 'busy' ? 'success' : t.state === 'waiting' ? 'warning' : t.state === 'unreachable' ? 'error' : undefined} dimColor={t.state === 'stopped'}>
                {t.state}
              </Text>
              {reach && <Text dimColor>{t.address}</Text>}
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
                  onPress={() => void $.prompt.fill({ text: `Message ${t.address} (MessageAgent): `, mode: 'insert' })} />}
                {reach && t.state !== 'stopped' && <Button key={`halt:${t.session}`} label="halt"
                  onPress={() => { state.confirm = { kind: 'halt', session: t.session }; redraw() }} />}
                {reach && <Button key={`retire:${t.session}`} label="retire"
                  onPress={() => { state.confirm = { kind: 'retire', session: t.session }; redraw() }} />}
                {/* `@short` names it from any terminal here; an alias resolves in the asker's project alone. */}
                {t.local && <Button key={`watch:${t.session}`} dimColor label="watch" onPress={(press) => copy(press.surface, `sminos watch @${t.session.slice(0, 8)}`)} />}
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
      const port = portOf($, await sminosHome($))
      state.port = port
      $.clock.every(TICK_MS, () => void tick(port))
    }
    // A reload keeps the pane up: the engine's record says so.
    state.paneOpen = (await $.ui.panes().catch(() => [])).some((p) => p.id === PANE)
    void look(state.port)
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
  on('prompt.submit', { text: /^/ }, (_$, e, next) => {
    if (state.port !== undefined && DELIVERED.has(e.origin?.kind ?? '')) void delivered(state.port)
    if (state.told.length === 0) return next(e)
    return next({ ...e, context: [...(e.context ?? []), ...takeTold()] })
  }).catch((_$, e, next) => next(e))
}
