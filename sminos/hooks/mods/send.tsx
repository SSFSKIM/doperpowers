import type { EngineInterface, On } from 'claude-code'

/**
 * SendMessage reaches sminos (the sminos agent tools spec,
 * docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md, B1 and B2):
 * a `to` whose first character is `@` is sminos's, the whole of it a list of
 * sminos addresses (`say --to`'s tokens: tags, agent addresses, scope tokens,
 * the log token); any other `to` is the engine's and passes untouched.
 *
 * The engine's input validation refuses an `@` anywhere in `to`, between
 * `tool.call` and `tool.run` (measured on 2.1.346). So the `tool.call` hook
 * rewrites such a `to` into a carrier with no `@` (each `@` the full-width
 * `＠`, U+FF20) and remembers the call's `tool_use_id`; the permission check,
 * the classifier and PreToolUse run on the carrier, and the `tool.run` hook
 * claims exactly the calls it remembered. A `＠` the mod did not write (a
 * model-typed carrier) is never claimed, and a `to` that already holds one is
 * refused at `tool.call`, so the carrier is lossless. What sminos hands out is
 * spelled with a plain `@`: the `＠` lives only between the two hooks.
 *
 * A claimed call runs `sminos say --to <to> [--from-agent <id>] -`, the
 * message on stdin, as the session this module runs in, named by its whole id
 * (CLAUDE_CODE_SESSION_ID set for the CLI, which reads it as the speaker): a
 * subagent's call names the session it runs in, and its own id as the sender.
 * A call with no session to name is refused, never sent as the operator's.
 * Once claimed, a failure of the hook refuses the call with the reason: it
 * never falls through to the native tool, which would send again by another
 * route after a partial delivery.
 *
 * What the CLI says is each recipient's line. Its exit tells the call's
 * shape (`cmd_say_to` in sminos.py): 0, every recipient sent; NOTHING_SENT as
 * stdout's last line, a refusal before anything was written, which refuses
 * the call; anything else (SAY_PARTIAL, or an exit that never said nothing
 * was sent) is answered with the lines and no whole-call claim, since some
 * recipients may have the message.
 *
 * SendMessage's description gains the addresses (SEND_ADDRESSES), after the
 * engine's own text, which still describes a native `to`.
 *
 * A native `to` the engine refused as no one's (`No agent named …`) that
 * sminos knows gets one line after the refusal naming the `@` form.
 */

/** The carrier's stand-in for `@`: full-width, so the approval prompt and the classifier still read the address. */
export const CARRIER_AT = '＠'
/** How many calls rewritten at tool.call and not yet claimed are remembered (a call refused between is forgotten). */
export const REMEMBERED_MAX = 256
/** A `say --to` that wakes sessions or reaches many may take long: bounded well above a wake's own waits. */
export const SAY_TIMEOUT_MS = 300_000

/** Why a `to` cannot be rewritten into a carrier, or "" when it can (a `to` that opens with `@`). */
export function carrierRefusal(to: string): string {
  return to.includes(CARRIER_AT)
    ? `"${to}" holds a full-width ＠ (U+FF20), which sminos uses to carry an address through the engine's checks: write a plain @`
    : ''
}

export const toCarrier = (to: string): string => to.replaceAll('@', CARRIER_AT)
export const fromCarrier = (to: string): string => to.replaceAll(CARRIER_AT, '@')

/** `say --to`'s exit when something was recorded and a recipient was refused or its outcome is not known (EXIT_PARTIAL). */
export const SAY_PARTIAL = 5
/** `say --to`'s last stdout line when its call wrote nothing (NOTHING_SENT in sminos.py). */
export const NOTHING_SENT = 'nothing was sent'

/** What SendMessage's description adds: sminos's addresses, B2's tokens. */
export const SEND_ADDRESSES = `

Other Claude sessions (sminos): a \`to\` that opens with @ is a list of sminos addresses, separated by spaces, and the message goes through sminos to other Claude sessions — peers in this project, its channels or the org — recorded in the log as this session's message. Each address gets its own line in the result. A recipient replies the same way, to the address its message's reply line names. ListSessions lists the sessions and subagents you can reach, each with its address.
- @<alias>, @<short id>, @<project>/<alias>, @<channel>/<alias>: one session.
- @all: every live session of this project but you; @<channel>/all: every live member of that channel but you. Each stands alone.
- @<log>/<session id>.<agent id>: one subagent of a session, as a reply line gives it (one of this session's own agents too, by the address handed out for it).
- @org, @here, @project:<p>, @machine:<m>, @state:<w>: every live session of that scope but you, the stopped and ended ones a listing shows left out; scopes combine with each other, never with names.
- @log, @log:<channel>: a note in the project's (or the channel's) log that prompts no one; it stands alone.
The text is never read for addresses: a message that opens with @all or @name is just text. A \`to\` without a leading @ is one of your own agents by its name, as above, and stands alone: a list of @ addresses takes no such name.`

/** The model's reading of what `say --to` printed: its lines (stdout, then stderr's), whole. */
export function sayResult(r: { exitCode: number; stdout: string; stderr: string }):
  | { result: { success: boolean; message: string }; content?: { type: 'text'; text: string }[] }
  | { deny: string } {
  const text = [r.stdout.trim(), r.stderr.trim()].filter((t) => t !== '').join('\n')
  if (r.exitCode === 0) {
    return { result: { success: true, message: text === '' ? 'recorded' : text } }
  }
  if (r.stdout.trimEnd().split('\n').at(-1) === NOTHING_SENT) {
    return { deny: text }
  }
  const head =
    r.exitCode === SAY_PARTIAL
      ? 'Not every recipient was sent this, or whether it arrived is not known for one; each recipient\'s outcome:'
      : `sminos say --to exited ${r.exitCode} without saying that nothing was sent: the message may have reached some recipients. What it printed:`
  const message = `${head}\n${text === '' ? '(nothing)' : text}`
  return { result: { success: false, message }, content: [{ type: 'text', text: message }] }
}

/** The name the engine found no one by, from its refusal's text, else "". */
export function refusedName(result: unknown): string {
  const message = (result as { message?: unknown } | undefined)?.message
  const m = typeof message === 'string' ? /^No agent named '([^'\n]+)' is reachable/.exec(message) : null
  return m?.[1] ?? ''
}

/** The `@` form of a name, as a tag spells it (quoted when it holds a space). */
export const atForm = (name: string): string => (/\s/.test(name) ? `@"${name}"` : `@${name}`)

type State = { remembered: string[]; claimed: Set<string> }

const state: State = { remembered: [], claimed: new Set() }

/** Forgets every remembered call (tests). */
export function resetSend() {
  state.remembered = []
  state.claimed.clear()
}

function remember(id: string) {
  state.remembered.push(id)
  if (state.remembered.length > REMEMBERED_MAX) {
    state.remembered.splice(0, state.remembered.length - REMEMBERED_MAX)
  }
}

/** Whether the call is one this module rewrote, forgetting it: a call is claimed once. */
function recall(id: string | undefined): boolean {
  const i = id === undefined ? -1 : state.remembered.indexOf(id)
  if (i < 0) {
    return false
  }
  state.remembered.splice(i, 1)
  return true
}

const cli = ($: EngineInterface) => `${$.plugin.root}/skills/sminos/scripts/sminos`

type SendInput = { to?: unknown; message?: unknown; tool_use_id?: string; agentId?: string }

/** The claimed call: `say --to` as this session, the sending subagent named when one sent it. */
export async function sayTo($: EngineInterface, e: SendInput) {
  const session = await $.session.id()
  if (typeof session !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(session)) {
    return { deny: 'sminos: this session has no id to send as, so nothing was sent (a message is never sent as the operator)' }
  }
  if (typeof e.message !== 'string' || e.message.trim() === '') {
    return { deny: 'sminos: the message has no text; nothing was sent' }
  }
  const to = fromCarrier(String(e.to))
  const argv = [cli($), 'say', '--to', to, ...(e.agentId !== undefined ? ['--from-agent', e.agentId] : []), '-']
  const r = await $.process.run(argv, { stdin: e.message, env: { CLAUDE_CODE_SESSION_ID: session }, timeoutMs: SAY_TIMEOUT_MS })
  return sayResult(r)
}

/** The line added to the engine's refusal of a name sminos knows, or "". The address is the one the CLI reads back
 * as reaching that one session (`who --address`), never the name with an @ put before it: a session may hold a name
 * `say --to` reads as a broadcast or the log (`org`, `here`, `log`). */
export async function knownLine($: EngineInterface, name: string): Promise<string> {
  try {
    const session = await $.session.id()
    const r = await $.process.run([cli($), 'who', '--address', atForm(name)], { env: { CLAUDE_CODE_SESSION_ID: session }, timeoutMs: 10_000 })
    const to = r.exitCode === 0 ? String(r.stdout ?? '').trim() : ''
    return /^@[^\n]+$/.test(to) ? `sminos knows ${name}: a session is reached through sminos, with SendMessage to "${to}"` : ''
  } catch {
    return ''
  }
}

export function registerSend(on: On) {
  on('tool.describe', { tool: 'SendMessage' }, async (_$, e, next) => {
    const r = await next(e)
    return { ...r, description: `${r.description}${SEND_ADDRESSES}` }
  })

  on('tool.call', { tool: 'SendMessage' }, (_$, e, next) => {
    const to = (e as SendInput).to
    if (typeof to !== 'string' || !to.startsWith('@')) {
      return next(e)
    }
    const refusal = carrierRefusal(to)
    if (refusal !== '') {
      return { deny: refusal }
    }
    const id = (e as SendInput).tool_use_id
    if (id === undefined) {
      return { deny: 'sminos: this SendMessage call has no id to carry its @ address by; nothing was sent' }
    }
    remember(id)
    return next({ ...e, to: toCarrier(to) } as typeof e)
  }).catch((_$, e, next) =>
    // What the hooks beneath answered stands; a failure before them refuses, as the engine would refuse the @.
    next.called ? next(e) : { deny: `sminos: the @ address could not be carried (${next.error.message ?? 'the hook failed'}); nothing was sent` },
  )

  on('tool.run', { tool: 'SendMessage' }, async ($, e, next) => {
    const id = (e as SendInput).tool_use_id
    if (!recall(id)) {
      const r = await next(e)
      if (r.deny !== undefined) {
        return r
      }
      const name = refusedName(r.result) || refusedName({ message: r.text })
      const line = name === '' || name.includes(CARRIER_AT) ? '' : await knownLine($, name)
      return line === '' ? r : { ...r, context: [...(r.context ?? []), line] }
    }
    // Kept until the answer: a hook that throws or overruns leaves it, and its .catch refuses the call.
    state.claimed.add(id!)
    const answer = await sayTo($, e as SendInput)
    state.claimed.delete(id!)
    return answer
  }).catch(($, e, next) => {
    const id = (e as SendInput).tool_use_id
    if (id !== undefined && state.claimed.has(id)) {
      state.claimed.delete(id)
      const why = next.error.message ?? (next.error.kind === 'timeout' ? 'it ran out of time' : 'it failed')
      return { deny: `sminos: sending to ${fromCarrier(String((e as SendInput).to))} failed (${why}); it may have reached some recipients, and was not sent by any other route` }
    }
    return next(e)
  })
}
