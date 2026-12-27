/**
 * The desk's per-control capability (DX5 `capabilities.controls`, the desk
 * control surface spec's Interfaces): one key per control, named as
 * remote-architecture's lane map names them, so a path-B daemon fills the
 * same keys and the web greys a control by its key, never by lane. A key says
 * whether the control works on this bridge, not whether a milestone touched
 * it: the controls the desk has had since M0 are available.
 */

/** One control's capability: whether this bridge can do it, and why not. */
export type Control = { available: boolean; reason?: string }

/**
 * Every key of the lane map's `ControlCapabilities`, in its order, then the
 * bridge's own, which the lane map does not name (a reader passes over a key
 * it does not know): `ask`, the owner's manager's fork agent, which this
 * machine's `manager query` alone sends; `decide.dismiss`, an async
 * question closed unanswered through the decision route (`behavior:
 * "dismiss"`), as the terminal's own `[ dismiss ]` closes it, which a bridge
 * before the key does not carry; `interrupt.turn`, an interrupt that names
 * its turn aborts that turn alone. A bridge before that key passes the name
 * over and aborts whichever runs, so the daemon sends it none.
 */
export const CONTROL_KEYS = [
  'read.usage', 'read.config', 'read.settings', 'read.mcp',
  'btw', 'compact', 'model',
  'mcp.enable', 'mcp.disable', 'mcp.reconnect',
  'decide', 'decide.scope', 'decide.interrupt',
  'decide.addDirectory', 'stop-agent', 'tell',
  'media', 'forget', 'rewind-files', 'elicitation.answer',
  'ask', 'decide.dismiss', 'interrupt.turn',
] as const
export type ControlKey = (typeof CONTROL_KEYS)[number]

/**
 * What this bridge does: the controls from before the wave, and those the
 * wave has built so far (MW1 the reads, MW2 the side question, MW3 the
 * scoped allows: `decide.addDirectory` is an `addDirectories` suggestion
 * through `decide.scope`, never a directory of the desk's own; MW4 one
 * subagent stopped or told; MW5 an image or a PDF read into the conversation),
 * `ask` (the session manager's query; refused `no-guard` at the op when no
 * read-only guard is loaded, which only the op can ask now),
 * `decide.dismiss` (an async question's dismissal), and `interrupt.turn`.
 */
const AVAILABLE: ReadonlySet<ControlKey> = new Set<ControlKey>([
  'read.usage', 'read.config', 'read.settings', 'read.mcp',
  'btw', 'compact', 'model', 'mcp.enable', 'mcp.disable', 'mcp.reconnect', 'decide',
  'decide.scope', 'decide.addDirectory', 'stop-agent', 'tell', 'media', 'ask', 'decide.dismiss', 'interrupt.turn',
])

/** What lane A cannot do, with the standing reason: no later sminos changes these, only the engine or another path. */
export const STANDING: Readonly<Partial<Record<ControlKey, string>>> = {
  'decide.interrupt': "a decision is answered once it is queued, so a deny cannot report what stopping the turn left running: deny, then Interrupt",
  forget: 'after --resume the engine brings back what a cut left out (2.1.310): it needs an engine fix or a supported cut',
  'rewind-files': "the mod API has no file rollback: /rewind in the terminal",
  'elicitation.answer': "a mod's answer carries no action or content, so it cannot answer an MCP server's form: answer it in the terminal",
}

/** Why every control is unavailable in a MAWS lane B session, whose controller is MAWS (O12 M3). */
export const OBSERVER_REASON = 'MAWS controls this session'

/** What a control a later sminos adds says on this one. */
export const notInVersion = (sminos: string) => `not in sminos ${sminos}: a later version of the plugin adds it`

/**
 * The whole map, every key present: the available ones, then each other with
 * its reason; an observer's (a MAWS lane B session, O12 M3), every key
 * unavailable with OBSERVER_REASON.
 */
export function controlsOf(sminos: string, isObserver = false): Record<ControlKey, Control> {
  const map = {} as Record<ControlKey, Control>
  for (const key of CONTROL_KEYS) {
    const standing = STANDING[key]
    map[key] = isObserver
      ? { available: false, reason: OBSERVER_REASON }
      : AVAILABLE.has(key) ? { available: true } : { available: false, reason: standing ?? notInVersion(sminos) }
  }
  return map
}
