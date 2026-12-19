import type { EngineInterface, RenderElement, RenderInput } from 'claude-code'

import { parseSpecialDestination, parseSubagentAddress } from './tools-schema'

/**
 * MessageAgent's row: who a message went to, as a person reads them, and
 * what became of it for each, in place of the call's raw input and result.
 *
 * Recipients come from the call's `to`: an @ address by the name it ends in,
 * with what it is (a thread, a cross-session subagent, a broadcast, a log
 * note) and the project or channel it names; a local name as MessageAgent
 * resolved it when it ran (`LocalSeen`, the subagent's own name and task),
 * else as written. Outcomes come from the result the model read: sminos'
 * line per recipient (`<alias>: sent`), the engine's SendMessage answer per
 * local recipient, and the `failed:` lines MessageAgent adds. A row drawn
 * after a reload or a resume has no `LocalSeen` and reads local recipients
 * from the result alone, in order.
 *
 * Pure but for `messageRow`, which draws; `tools.tsx` registers the hooks.
 * to-human's fold line names recipients by the same rule (`recipientName`
 * in to-human/hooks/mods/folds.tsx).
 */

/** A local recipient as MessageAgent resolved it when it ran. */
export type LocalSeen = { raw: string; name: string; detail?: string }

/** One recipient's line: who, what it is, and what became of the message. */
export type Recipient = { name: string; detail?: string; status?: string; isFailed?: boolean }

export type MessageView = {
  state: 'running' | 'sent' | 'partial' | 'failed' | 'interrupted'
  /** What the row's head says after `Message →`: the one recipient's name, else how many. */
  headline: string
  recipients: Recipient[]
  /** The body's first line, cut. */
  preview: string
  /** Why nothing was sent, where the call was refused or errored. */
  error?: string
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const PREVIEW_MAX = 100
const STATUS_MAX = 160

function cut(text: string, max: number): string {
  const chars = Array.from(text.replace(/\s+/g, ' ').trim())
  return chars.length > max ? `${chars.slice(0, max - 1).join('')}…` : chars.join('')
}

/** An @ address's recipient and the label sminos' line for it opens with (`match`: its alias, or `.<agent id>` for a subagent). */
function addressed(raw: string): Recipient & { match?: string; isBroadcast?: boolean; isLog?: boolean } {
  const special = parseSpecialDestination(raw)
  if (special?.kind === 'broadcast') {
    const name = special.mode === 'named' ? `everyone in ${special.target}` : special.mode === 'project' ? 'everyone in the project' : special.mode === 'here' ? 'everyone on this machine' : 'everyone in the org'
    return { name, detail: 'broadcast', isBroadcast: true }
  }
  if (special?.kind === 'log') {
    return { name: special.channel === '' ? 'the project log' : `${special.channel}'s log`, detail: 'note, wakes no one', isLog: true }
  }
  const sub = parseSubagentAddress(raw)
  if (sub !== null) {
    const qual = /^@"?([^/"]+)\//.exec(raw)?.[1]
    const where = qual !== undefined && !UUID.test(qual) ? `subagent in ${qual}` : `subagent of session ${sub.session.slice(0, 8)}`
    return { name: `subagent ${sub.agent}`, detail: where, match: `.${sub.agent}` }
  }
  const path = raw.slice(1).replace(/"/g, '')
  const slash = path.lastIndexOf('/')
  const name = path.slice(slash + 1).replace(/#[0-9a-f]{1,8}$/, '')
  const qual = slash > 0 ? path.slice(0, slash) : undefined
  const detail = qual !== undefined && !UUID.test(qual) ? `thread · ${qual}` : 'thread'
  return { name: name === '' ? raw : name, detail, match: name }
}

/** The engine's SendMessage answer (`{"success":…,"message":…}`) as an outcome. */
function localOutcome(text: string): { status: string; isFailed: boolean } {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    return { status: cut(text, STATUS_MAX) || 'delivered', isFailed: false }
  }
  const { success, message } = (typeof parsed === 'object' && parsed !== null ? parsed : {}) as { success?: unknown; message?: unknown }
  const said = typeof message === 'string' ? message : ''
  if (success === false) return { status: cut(said || 'not delivered', STATUS_MAX), isFailed: true }
  if (said.startsWith('Message queued for delivery')) return { status: 'queued for its next tool round', isFailed: false }
  if (said.startsWith('Resuming agent')) return { status: 'resumed with the message', isFailed: false }
  return { status: said === '' ? 'delivered' : cut(said, STATUS_MAX), isFailed: false }
}

const textOf = (output: unknown): string => {
  if (typeof output === 'string') return output
  if (Array.isArray(output)) {
    return output.map((block: unknown) => (typeof block === 'object' && block !== null && typeof (block as { text?: unknown }).text === 'string' ? (block as { text: string }).text : '')).join('\n')
  }
  return output === undefined || output === null ? '' : JSON.stringify(output)
}

/**
 * Why a refused call sent nothing, in one line: its first line that says why,
 * past the engine's `Error: ` and sminos' `nothing was sent` (its stdout,
 * which comes before the reason on its stderr) and `sminos: ` before it.
 */
function refusalOf(text: string): string {
  const why = text
    .split('\n')
    .map((line) => line.trim().replace(/^(?:<tool_use_error>)?Error: /, '').replace(/<\/tool_use_error>$/, '').replace(/^sminos: /, '').trim())
    .find((line) => line !== '' && line !== 'nothing was sent')
  return cut(why ?? 'nothing was sent', 300)
}

/**
 * What a MessageAgent row draws, from the call as the row has it: its input,
 * its result (`output`, the text the model read), whether it is running,
 * errored or cut, and the local recipients as the run resolved them.
 */
export function messageView(
  props: { input: unknown; output?: unknown; isRunning: boolean; isErrored: boolean; isInterrupted?: boolean },
  seen: readonly LocalSeen[] = [],
): MessageView {
  const input = (typeof props.input === 'object' && props.input !== null ? props.input : {}) as { to?: unknown; message?: unknown }
  const tos = (typeof input.to === 'string' ? [input.to] : Array.isArray(input.to) ? input.to : []).filter((t): t is string => typeof t === 'string' && t.trim() !== '').map((t) => t.trim())
  const body = typeof input.message === 'string' ? input.message : ''
  const preview = cut(body.split('\n').find((line) => line.trim() !== '') ?? '', PREVIEW_MAX)
  const text = props.output === undefined ? '' : textOf(props.output)

  // The result's lines: local answers in order, sminos' line per recipient, MessageAgent's failures.
  const lines = text.split('\n').map((line) => line.trim()).filter((line) => line !== '')
  const answers = lines.filter((line) => line.startsWith('{'))
  const failures = new Map<string, string>()
  const said = new Map<string, string>()
  const recordedIn: string[] = []
  let sent = 0
  for (const line of lines) {
    const failed = /^failed(?: or uncertain)?: (.+?): ([\s\S]+)$/.exec(line)
    if (failed !== null) {
      failures.set(failed[1]!, failed[2]!)
      continue
    }
    const recorded = /^recorded \S+ in (.+)$/.exec(line)
    if (recorded !== null) {
      recordedIn.push(recorded[1]!)
      continue
    }
    const each = /^([^\s:{]+): (.+)$/.exec(line)
    if (each !== null) {
      said.set(each[1]!, each[2]!)
      if (each[2] === 'sent') sent += 1
    }
  }

  let answer = 0
  const recipients: Recipient[] = tos.map((raw) => {
    if (!raw.startsWith('@')) {
      const known = seen.find((s) => s.raw === raw)
      const base: Recipient = known ?? { name: raw === 'main' ? 'main session' : raw }
      const failure = failures.get(raw)
      if (failure !== undefined) return { name: base.name, ...(base.detail !== undefined && { detail: base.detail }), status: cut(failure, STATUS_MAX), isFailed: true }
      const reply = answers[answer]
      answer += 1
      return reply === undefined ? { name: base.name, ...(base.detail !== undefined && { detail: base.detail }) } : { name: base.name, ...(base.detail !== undefined && { detail: base.detail }), ...localOutcome(reply) }
    }
    const { match, isBroadcast, isLog, ...recipient } = addressed(raw)
    if (isBroadcast === true) return text === '' ? recipient : { ...recipient, status: sent > 0 ? `sent to ${sent}` : 'recorded' }
    if (isLog === true) return text === '' ? recipient : { ...recipient, status: 'noted' }
    const line = match === undefined ? undefined : match.startsWith('.') ? [...said].find(([label]) => label.endsWith(match))?.[1] : said.get(match)
    return line === undefined ? recipient : { ...recipient, status: cut(line, STATUS_MAX), ...(/^(?:not |refused|nothing)/.test(line) && { isFailed: true }) }
  })

  // One thread whose address named no project: the project sminos recorded it in.
  const threads = recipients.filter((r) => r.detail === 'thread')
  if (threads.length === 1 && recordedIn.length === 1 && tos.filter((t) => t.startsWith('@')).length === 1) threads[0]!.detail = `thread · ${recordedIn[0]}`
  // One sminos recipient and one line for it under another name (an address by short id): that line is its, and the
  // alias it names is the name a person knows it by.
  const sminos = recipients.filter((r, i) => tos[i]!.startsWith('@') && r.status === undefined && r.detail !== 'broadcast' && r.detail !== 'note, wakes no one')
  if (sminos.length === 1 && said.size === 1 && recipients.filter((_, i) => tos[i]!.startsWith('@')).length === 1) {
    const [label, line] = [...said][0]!
    sminos[0]!.name = label
    sminos[0]!.status = cut(line, STATUS_MAX)
    if (/^not |^refused|^nothing/.test(line)) sminos[0]!.isFailed = true
  }

  const headline = recipients.length === 1 ? recipients[0]!.name : recipients.length === 0 ? '(no recipient)' : `${recipients.length} recipients`
  if (props.isInterrupted === true) return { state: 'interrupted', headline, recipients, preview }
  if (props.isRunning || props.output === undefined) return { state: 'running', headline, recipients, preview }
  if (props.isErrored) return { state: 'failed', headline, recipients, preview, error: refusalOf(text) }
  const isPartial = failures.size > 0 || recipients.some((r) => r.isFailed === true)
  return { state: isPartial ? 'partial' : 'sent', headline, recipients, preview }
}

const BULLET: Record<MessageView['state'], string> = { running: 'inactive', sent: 'success', partial: 'warning', failed: 'error', interrupted: 'warning' }

/**
 * The row: `⏺ Message → <who>` with what each is, then beneath it each
 * recipient's outcome (one recipient's on the preview's line) and the
 * body's first line, dim. A refused call says why nothing was sent.
 */
export function messageRow<E extends RenderInput>($: EngineInterface, e: E, view: MessageView): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  const one = view.recipients.length === 1 ? view.recipients[0] : undefined
  const status = (r: Recipient | undefined) =>
    view.state === 'running' ? 'sending…' : view.state === 'interrupted' ? 'interrupted' : r?.status ?? (view.state === 'sent' ? 'sent' : undefined)
  const quoted = view.preview === '' ? '' : `"${view.preview}"`
  return (
    <Box flexDirection="column" marginTop={1}>
      <Box>
        <Text color={BULLET[view.state]}>⏺ </Text>
        <Text bold>Message</Text>
        <Text>{` → ${view.headline}`}</Text>
        {one?.detail !== undefined ? <Text dimColor>{` (${one.detail})`}</Text> : null}
      </Box>
      <Box flexDirection="row">
        <Text dimColor>{'  ⎿  '}</Text>
        <Box flexDirection="column">
          {view.error !== undefined ? <Text color="error">{`not sent: ${view.error}`}</Text> : null}
          {one === undefined
            ? view.recipients.map((r, i) => (
                <Box key={`r${i}`}>
                  <Text>{r.name}</Text>
                  {r.detail !== undefined ? <Text dimColor>{` (${r.detail})`}</Text> : null}
                  {status(r) !== undefined ? <Text {...(r.isFailed === true ? { color: 'error' } : { dimColor: true })}>{` — ${status(r)}`}</Text> : null}
                </Box>
              ))
            : null}
          {one !== undefined && view.error === undefined ? (
            <Box>
              {status(one) !== undefined ? <Text {...(one.isFailed === true ? { color: 'error' } : {})}>{status(one)}</Text> : null}
              {quoted !== '' ? <Text dimColor>{`${status(one) !== undefined ? '  ' : ''}${quoted}`}</Text> : null}
            </Box>
          ) : quoted !== '' ? (
            <Text dimColor>{quoted}</Text>
          ) : null}
        </Box>
      </Box>
    </Box>
  )
}
