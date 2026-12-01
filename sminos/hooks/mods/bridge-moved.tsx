import type { EngineInterface } from 'claude-code'

import { message, state } from './bridge-state'
import { emit } from './bridge-stream'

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
 * So once a read that had worked is refused that way (noteMoved), the bridge
 * says so on its stream, `session` `moved`, with the successor, its alias and
 * its bridge's socket once sminos names it (said again then, so a stream with
 * no successor yet gets one); it refuses each delivery at once, code `moved`,
 * in words a person reads (movedReason), with the successor when known; and
 * it stops the reads that can only fail now. The lookup is bounded
 * (MOVED_LOOKUP_MS), cached once found, and tried again after each wait of
 * MOVED_RETRY_MS while none is found, and at each delivery after that; no
 * delivery waits for it.
 */

/** How long one lookup of the successor (`sminos who --thread`) may take. */
export const MOVED_LOOKUP_MS = 5_000
/** The waits before each further lookup while none named the successor. */
export const MOVED_RETRY_MS = [2_000, 5_000, 15_000, 60_000]

/** A read that had worked was refused for the session being gone: say so once, and look for where it went. */
export function noteMoved($: EngineInterface) {
  if (state.moved !== undefined) {
    return
  }
  state.moved = { isLooking: false, tries: 0 }
  $.ui.log('bridge: the session left this process (← moved it to the background); deliveries are refused with where it went', { to: 'debug' })
  announceMove()
  void lookUpSuccessor($)
}

function announceMove() {
  const m = state.moved
  if (m === undefined) {
    return
  }
  emit({
    type: 'session',
    phase: 'moved',
    ...(m.successor !== undefined && { successor: m.successor }),
    ...(m.alias !== undefined && { alias: m.alias }),
    ...(m.socket !== undefined && { socket: m.socket }),
  })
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
    const r = await $.process.run([`${$.plugin.root}/skills/sminos/scripts/sminos`, 'who', '--thread', session], { timeoutMs: MOVED_LOOKUP_MS })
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
    const wait = MOVED_RETRY_MS[m.tries]
    if (wait !== undefined && state.after !== undefined) {
      m.tries++
      state.after(wait, () => void lookUpSuccessor($))
    }
    return
  }
  m.successor = successor
  if (typeof found?.alias === 'string' && found.alias !== '') {
    m.alias = found.alias
  }
  m.short = typeof found?.short === 'string' && found.short !== '' ? found.short : successor.slice(0, 8)
  // Its bridge listens beside this one's, once it answers.
  const socket = state.socket === undefined ? undefined : `${state.socket.slice(0, state.socket.lastIndexOf('/') + 1)}${successor}.sock`
  if (socket !== undefined && (await $.fs.exists(socket).catch(() => false))) {
    m.socket = socket
  }
  announceMove()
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
