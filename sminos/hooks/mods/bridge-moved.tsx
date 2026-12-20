import type { EngineInterface } from 'claude-code'

import { message, moveFields, state } from './bridge-state'
import type { Moved, Submission } from './bridge-state'
import { emit } from './bridge-stream'
import { runCli } from './run'

/**
 * A session that left this process (#682). On 2.1.333, ← ("for agents") in
 * the terminal starts the engine's background host and goes on there: the
 * session is forked under a new id into a process of its own (`--fork-session
 * --resume`), which loads the plugins, this one and its bridge included, and
 * the terminal's process stays up as the agents view, keeping this module and
 * no session. Its reads and writes are refused from then on ("no session is
 * bound in this process"); `$.session.id()` still names the old session, and
 * no hook says it left. Coming back to the prompt (Enter in the agents view)
 * makes the terminal a client of the background session: this process holds
 * no session again. sminos records the fork as the old session's successor
 * (its thread's current session, `former` naming the old one), which
 * `sminos who --thread <old id>` answers.
 *
 * So once a read that had worked is refused that way (noteMoved):
 * - each delivery whose prompt the engine had not started is refused as the
 *   move: a prompt queued before it may never be answered (settleDelivery:
 *   one fate per delivery, whichever answer comes first);
 * - the stream says `session` `moved` with what is known of where it went
 *   (moveFields), and says it again as more is known: the successor once
 *   sminos names it, its bridge's socket once that answers; a resync carries
 *   the last of these;
 * - each delivery after is refused at once, code `moved`, in words a person
 *   reads (movedReason), with the successor when known;
 * - the reads that can only fail now stop.
 * The lookup is bounded (MOVED_LOOKUP_MS) and cached once it names the
 * successor; while none is named it is tried again after each wait of
 * MOVED_RETRY_MS, and once those are spent, at each delivery. The socket is
 * checked apart, after each wait of MOVED_SOCKET_MS. No delivery waits for
 * either.
 */

/** How long one lookup of the successor (`sminos who --thread`) may take. */
export const MOVED_LOOKUP_MS = 5_000
/** The waits before each further lookup while none named the successor. */
export const MOVED_RETRY_MS = [2_000, 5_000, 15_000, 60_000]
/** The waits before each further check that the successor's bridge answers. */
export const MOVED_SOCKET_MS = [1_000, 2_000, 5_000, 15_000, 60_000]

/** A read that had worked was refused for the session being gone: say so once, settle what waits, look for where it went. */
export function noteMoved($: EngineInterface) {
  if (state.moved !== undefined) {
    return
  }
  state.moved = { isLooking: false, tries: 0, isRetryArmed: false, socketTries: 0, isSocketArmed: false }
  $.ui.log('bridge: the session left this process (← moved it to the background); deliveries are refused with where it went', { to: 'debug' })
  announceMove()
  // A prompt queued before the move may never be answered here: each is refused as the move now.
  for (const w of [...state.waiting]) {
    state.waiting = state.waiting.filter((x) => x !== w)
    state.submissions = state.submissions.filter((s) => s !== w.submission)
    settleDelivery(w.submission, () => state.refuseAsMoved?.(w.key))
  }
  void lookUpSuccessor($)
}

/**
 * Names a delivery's fate once: `name` runs for the first of its prompt's
 * answer, its row and the session's move, and never for a later one.
 */
export function settleDelivery(submission: Submission, name: () => void) {
  if (submission.isSettled === true) {
    return
  }
  submission.isSettled = true
  name()
}

function announceMove() {
  const m = state.moved
  if (m !== undefined) {
    emit({ type: 'session', phase: 'moved', ...moveFields(m) })
  }
}

/**
 * A lookup asked for by a delivery: only once the scheduled lookups are
 * spent, so a send in a backoff neither repeats the one armed nor spends the
 * next.
 */
export function lookUpOnSend($: EngineInterface) {
  const m = state.moved
  if (m !== undefined && !m.isRetryArmed && m.tries >= MOVED_RETRY_MS.length) {
    void lookUpSuccessor($)
  }
}

/** The successor, as sminos names it, looked up once at a time; found, it is kept and said. */
export async function lookUpSuccessor($: EngineInterface) {
  const m = state.moved
  const session = state.session
  if (m === undefined || m.successor !== undefined || m.isLooking || session === undefined) {
    return
  }
  m.isLooking = true
  let found: { session?: unknown; alias?: unknown; short?: unknown } | undefined
  try {
    const r = await runCli($, [`${$.plugin.root}/skills/sminos/scripts/sminos`, 'who', '--thread', session], { timeoutMs: MOVED_LOOKUP_MS })
    if (r.exitCode === 0) {
      found = JSON.parse(r.stdout) as typeof found
    }
  } catch (error) {
    $.ui.log(`bridge: where the session went was not found: ${message(error)}`, { to: 'debug' })
  }
  m.isLooking = false
  if (state.moved !== m) {
    return
  }
  const successor = typeof found?.session === 'string' && found.session !== '' && found.session !== session ? found.session : undefined
  if (successor === undefined) {
    armRetry($, m)
    return
  }
  m.successor = successor
  if (typeof found?.alias === 'string' && found.alias !== '') {
    m.alias = found.alias
  }
  m.short = typeof found?.short === 'string' && found.short !== '' ? found.short : successor.slice(0, 8)
  announceMove()
  void checkSocket($, m)
}

function armRetry($: EngineInterface, m: Moved) {
  const wait = MOVED_RETRY_MS[m.tries]
  if (wait === undefined || state.after === undefined) {
    return
  }
  m.tries++
  m.isRetryArmed = true
  state.after(wait, () => {
    m.isRetryArmed = false
    void lookUpSuccessor($)
  })
}

/** The successor's bridge, beside this one's: said once it answers, checked again after each wait until then. */
async function checkSocket($: EngineInterface, m: Moved) {
  const successor = m.successor
  if (successor === undefined || m.socket !== undefined || state.socket === undefined) {
    return
  }
  const socket = `${state.socket.slice(0, state.socket.lastIndexOf('/') + 1)}${successor}.sock`
  const isThere = await $.fs.exists(socket).catch(() => false)
  if (state.moved !== m || m.socket !== undefined) {
    return
  }
  if (isThere) {
    m.socket = socket
    announceMove()
    return
  }
  const wait = MOVED_SOCKET_MS[m.socketTries]
  if (wait === undefined || state.after === undefined || m.isSocketArmed) {
    return
  }
  m.socketTries++
  m.isSocketArmed = true
  state.after(wait, () => {
    m.isSocketArmed = false
    void checkSocket($, m)
  })
}

/** Why a delivery is refused once the session left: what happened, and where it goes on when that is known. */
export function movedReason(): string {
  const m = state.moved
  const said = 'the session moved to the background (← in the terminal)'
  if (m?.successor === undefined) {
    return said
  }
  return `${said}; it continues as ${m.alias !== undefined ? `${m.alias} (${m.short})` : m.short}`
}
