import type { EngineInterface, On } from 'claude-code'

import { runCli } from './run'

/**
 * MessageAgent inside a session its person stopped (Esc, the app's Stop).
 *
 * After a Stop the engine refuses every message a plugin sends inside the session, MessageAgent's among them, until the
 * person's input starts a turn. That keeps the Stop: nothing of a plugin's goes on by itself. But what they write while
 * a turn runs (a peer's message or a notification can start one after a Stop) enters that turn and lifts nothing, so
 * the refusal stood for hours after they had written (measured on 2.1.358; tests/mods/live-stopped-check.py). The same
 * words sent with the send-now key (`chat:sendNow`) lift it, mid-turn too. No hook can send a prompt so, and the engine's
 * own line says only "type a message to continue": so the person is shown the key when a message is held (showHeld).
 *
 * So this module notes whether the person has written since their last Stop, and only then takes the ways the engine
 * leaves open: a message to the main conversation goes through the session's inbox, and a stopped subagent is woken by
 * the main model's own SendMessage, which the engine never refuses there. A message to a subagent still running is not
 * refused at all. Until the person has written, the refusal stands, and says so; the main model's own SendMessage, which
 * the engine would let through then too, is refused in tools.tsx.
 */

/** Whether the person has written since their last Stop, kept for a module reload; null or never written: neither seen in this conversation. */
const WRITTEN = { plugin: 'sminos', key: 'writtenSinceStop' } as const

/** The origins the engine stamps on the person's own words: typed, by Remote Control, or an SDK host's turn. */
const PERSON: ReadonlySet<string> = new Set(['composer', 'bridge', 'sdk'])

/** The send-now key that works in any terminal (ctrl+enter arrives as plain enter in some). */
const SEND_NOW = 'ctrl+x ctrl+s'

/** Whether the main model was told to use its own SendMessage since the refusal was last seen lifted. */
let isToldOwnSend = false
/** Whether showHeld's line may still stand. */
let isHeldShown = false

/** Notes that the main model was sent to its own SendMessage: by its call's answer, or by a relay its inbox took. */
export function noteToldOwnSend() {
  isToldOwnSend = true
}

/** Its words once the person's prompt starts a turn, which lifts the refusal: it kept to SendMessage long after. */
export const LIFTED =
  '[sminos] This message of the user\'s lifted the hold their Stop had put on MessageAgent: use it again for subagents, ended ones too, instead of SendMessage.'

const HELD_LINE = { place: 'bar', key: 'afterStop' } as const
const HELD_LINE_MS = 10 * 60_000

/** The person shown, where a message was just held after they wrote, how to lift it; gone once they write again. */
export function showHeld($: EngineInterface) {
  isHeldShown = true
  $.ui.toast(`Your Stop still holds messages to ended subagents: send your next one with ${SEND_NOW}, or while Claude is idle`, {
    ...HELD_LINE,
    timeoutMs: HELD_LINE_MS,
  })
}

/** The engine's refusal, for a subagent it did not resume and for the main conversation. */
const REFUSAL = /the session was stopped and nobody has sent input since/

export const isStopRefusal = (said: string) => REFUSAL.test(said)

let isWritten: boolean | null | undefined

/** Forgets what this process knows (the tests' own start). */
export function resetStopped() {
  isWritten = undefined
  isToldOwnSend = false
  isHeldShown = false
}

async function note($: EngineInterface, value: boolean | null): Promise<void> {
  if (isWritten === value) return
  isWritten = value
  await $.state.set(WRITTEN, value).catch((error: unknown) => $.ui.log(`stopped: not kept for a reload: ${String(error)}`, { to: 'debug' }))
}

async function known($: EngineInterface): Promise<boolean | null | undefined> {
  if (isWritten === undefined) {
    const kept = await $.state.get(WRITTEN).then(
      (read) => read.value,
      () => undefined,
    )
    isWritten ??= kept
  }
  return isWritten
}

/** Whether the person has written since the last Stop. Where neither was seen (the module loaded after the Stop), no. */
export async function hasWrittenSinceStop($: EngineInterface): Promise<boolean> {
  return (await known($)) === true
}

/** Whether a Stop was seen and nothing the person wrote since: what a model's own SendMessage is held by (tools.tsx). */
export async function isHeldByStop($: EngineInterface): Promise<boolean> {
  return (await known($)) === false
}

export function registerStopped(on: On) {
  on('session.stop', ($, e, next) => {
    void note($, false)
    return next(e)
  }).catch((_$, e, next) => next(e))
  on('prompt.submit', { text: /^/ }, async ($, e, next) => {
    if (!PERSON.has(e.origin.kind)) return next(e)
    if (isHeldShown) $.ui.toast(undefined, HELD_LINE)
    isHeldShown = false
    void note($, true)
    // Into a running turn it may lift nothing (send now does, and a hook cannot tell the two apart).
    if (!isToldOwnSend || e.turnId !== undefined) return next(e)
    const entered = await next({ ...e, context: [...(e.context ?? []), LIFTED] })
    if (entered.drop === undefined) isToldOwnSend = false
    return entered
  }).catch((_$, e, next) => next(e))
  // Another conversation in the same process (/clear, /resume, /branch) was not the one stopped.
  on('classic.SessionStart', { session_id: /^/ }, ($, e, next) => {
    if (isWritten !== undefined && e.source !== 'startup' && e.source !== 'compact') {
      isToldOwnSend = false
      void note($, null)
    }
    return next(e)
  }).catch((_$, e, next) => next(e))
}

/** A subagent as the main conversation is told of it: its id, and its task where it has one. */
export type Sender = { id: string; description?: string }

const senderOf = ({ id, description }: Sender) => (description ? `${id} ("${description}")` : id)

/** A subagent's message to the main conversation, as its inbox carries it. */
export const toMainText = (from: Sender, body: string) =>
  `[MessageAgent] From this session's own subagent ${senderOf(from)}:\n${body}\n[To reply, use MessageAgent with to: "${from.id}"]`

/** A subagent's message to stopped subagents, handed to the main conversation to send on. */
export const relayText = (from: Sender, to: readonly string[], body: string) =>
  [
    `[MessageAgent] This session's own subagent ${senderOf(from)} is sending the message below to ${to.join(', ')}, which ended or was stopped.`,
    `Since the user's Stop only your own SendMessage can wake a subagent. ${OWN_SEND} Send it to ${to.length === 1 ? 'that id' : 'each of those ids'}, word for word, with its first line, unless the user has said that work should stay stopped.`,
    '',
    `From subagent ${senderOf(from)}:`,
    body,
  ].join('\n')

/** How a main model reaches the tool no list shows it (tools.tsx hides SendMessage from every loop's list). */
const OWN_SEND =
  'Load it with ToolSearch ("select:SendMessage") if you do not have it; if that finds nothing, tell the user that a message they send with ctrl+x ctrl+s, or while this session is idle, lifts the refusal.'

/** What the main model is told of the subagents its MessageAgent could not wake. */
export const useOwnSend = (to: readonly string[]) =>
  `The user stopped this session and has written since, but Claude Code still refuses a plugin's message to a stopped subagent. Your own SendMessage is not refused: send the same message with it to ${to.join(', ')}. ${OWN_SEND}`

/** What any loop is told while the person has not written since their Stop. */
export const STILL_STOPPED =
  'not sent: the user stopped this session and has not written since, so nothing wakes a stopped subagent or the main conversation. Do not try another way. Once they have written, send it again to those named here alone, or put what matters in your final report.'

/** What a subagent is told of a message put in the session's inbox: the engine says nothing of taking it, and drops one when its queue is full. */
export const TO_MAIN_SAID =
  "put in the main conversation's inbox. Its arrival is not confirmed: Claude Code drops a message without a word when the queue is full. If an answer you need does not come, ask again, saying it is a repeat."
export const RELAY_SAID =
  "put in the main conversation's inbox to be sent on, since after the user's stop only it can wake a stopped subagent. Its arrival is not confirmed. If the subagent does not answer, ask the main conversation rather than sending it again."

/**
 * One text to the main conversation through the session's own inbox, which the engine takes after a Stop: undefined once
 * sent, else why it was not. Throws where it may have arrived.
 */
export async function sendToOwnInbox($: EngineInterface, cli: string, session: string, text: string): Promise<string | undefined> {
  const r = await runCli($, [cli, 'bridge-work', '--session', session], {
    stdin: JSON.stringify({ v: 1, op: 'inbox', text, sender: 'subagent' }),
    env: { CLAUDE_CODE_SESSION_ID: session },
    timeoutMs: INBOX_TIMEOUT_MS,
  })
  if (r.exitCode === 0) return undefined
  const why = r.stderr.trim() || `exit ${r.exitCode}`
  if (/may not have arrived/.test(why)) throw new Error(why)
  return why
}
const INBOX_TIMEOUT_MS = 30_000
