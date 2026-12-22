import type { EngineInterface, RenderElement, RenderInput } from 'claude-code'

import { parseSpecialDestination, parseSubagentAddress } from './tools-schema'

/**
 * MessageAgent's row: who a message went to, as a person reads them, and
 * what became of it for each, in place of the call's raw input and result.
 *
 * The outcomes are MessageAgent's own: as a call runs it records each
 * recipient's (`Delivery`, by the call's id, tools.tsx), from what it knows
 * there and the result text does not say whole: which local recipients one
 * delivery served, whether sminos' run for the @ addresses was refused,
 * partial or cut short, and each address's entry of the report `sminos say
 * --json` gives (`SayReport`: one an input tag, in order, so an address by
 * short id or uuid has its own outcome too). A row with no record (drawn
 * after a reload or a resume) reads the result text, whose lines open with
 * the tag that named a recipient otherwise than its alias, says no outcome
 * it cannot attribute, and names a local recipient from the agents this
 * process knows when it draws (none after a resume).
 *
 * Recipients by name: an @ address by the name it ends in, with what it is (a
 * thread and the project or channel it names, a cross-session subagent, a
 * broadcast, a log note); a local one by the subagent's own name and task as
 * the call resolved it. to-human's fold line names them by the same rule
 * (`recipientName` in to-human/hooks/mods/folds.tsx).
 */

/** One recipient's line: who, what it is, and what became of the message (`isFailed` for a failure or an unknown). */
export type Recipient = { name: string; detail?: string; status?: string; isFailed?: true }

/** What a call recorded as it ran: each recipient of its `to`, in order, and whether every delivery went through. */
export type Delivery = { recipients: Recipient[]; isPartial?: true }

export type MessageView = {
  /** `done` where the result says the call ended but not that every recipient got the message (a row with no record). */
  state: 'running' | 'sent' | 'done' | 'partial' | 'failed' | 'interrupted'
  /** What the row's head says after `Message →`: the one recipient's name, else how many. */
  headline: string
  recipients: Recipient[]
  /** The body's first line, cut. */
  preview: string
  /** Why nothing was sent, where the call was refused or errored. */
  error?: string
}

/**
 * How sminos' run for a call's @ addresses ended (`sayResult` in tools.tsx), `thrown` where it did not answer, or
 * `unknown` where only its text is left to read (a row with no record).
 */
export type SayVerdict = 'ok' | 'partial' | 'deny' | 'thrown' | 'unknown'

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const PREVIEW_MAX = 100
const STATUS_MAX = 160

/**
 * A sminos outcome that is no confirmed delivery: refused (there or here), not recorded, uncertain, owed with a
 * question mark, pending behind an undelivered one, settled elsewhere and not seen in the recipient's conversation
 * (`could not be confirmed` is the older CLIs' word for it, still read from a resumed transcript's rows).
 */
const FAILED_STATUS = /^(?:not |refused|nothing|delivery uncertain|uncertain|sent\?|failed)|refuses it|admits nothing|pending behind|could not be confirmed|conversation yet|failed: /

export function cut(text: string, max = STATUS_MAX): string {
  const chars = Array.from(text.replace(/\s+/g, ' ').trim())
  return chars.length > max ? `${chars.slice(0, max - 1).join('')}…` : chars.join('')
}

const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

type Addressed = Recipient & { match?: string; special?: 'broadcast' | 'log' }

/** An @ address as a recipient, and the label sminos' line for it opens with (its alias, or `.<agent id>` for a subagent). */
export function addressed(raw: string): Addressed {
  const special = parseSpecialDestination(raw)
  if (special?.kind === 'broadcast') {
    const name = special.mode === 'named' ? `everyone in ${special.target}` : special.mode === 'project' ? 'everyone in the project' : special.mode === 'here' ? 'everyone on this machine' : 'everyone in the org'
    return { name, detail: 'broadcast', special: 'broadcast' }
  }
  if (special?.kind === 'log') {
    return { name: special.channel === '' ? 'the project log' : `${special.channel}'s log`, detail: 'note, wakes no one', special: 'log' }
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

/** A recipient as written, before any outcome: an @ address as `addressed` names it, a local name as it is. */
export const plain = (raw: string): Recipient => {
  if (!raw.startsWith('@')) return { name: raw === 'main' ? 'main session' : raw }
  const { match: _match, special: _special, ...recipient } = addressed(raw)
  return recipient
}

/** The engine's SendMessage answer (`{"success":…,"message":…}`) as an outcome. */
export function localOutcome(text: string): Pick<Recipient, 'status' | 'isFailed'> {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    return { status: cut(text) || 'delivered' }
  }
  const { success, message } = (typeof parsed === 'object' && parsed !== null ? parsed : {}) as { success?: unknown; message?: unknown }
  const said = typeof message === 'string' ? message : ''
  if (success === false) return { status: cut(said || 'not delivered'), isFailed: true }
  if (said.startsWith('Message queued for delivery')) return { status: 'queued for its next tool round' }
  if (said.startsWith("Message queued for the main conversation's next turn")) return { status: 'queued for its next turn' }
  if (said.startsWith('Resuming agent')) return { status: 'resumed with the message' }
  return { status: said === '' ? 'delivered' : cut(said) }
}

/** What sminos writes beside its per-recipient lines: where it recorded, and its diagnostics; never a recipient's line. */
const isDiagnostic = (line: string) => /^(?:recorded \S+ in |copy \S+ in |nothing was sent$|sminos: |warning: |Error: )/.test(line)

/** Why sminos refused, in one line: past `Error: `, `nothing was sent` (its stdout, ahead of the reason) and `sminos: `. */
export function refusalOf(text: string): string {
  const why = text
    .split('\n')
    .map((line) => line.trim().replace(/^(?:<tool_use_error>)?Error: /, '').replace(/<\/tool_use_error>$/, '').replace(/^(?:failed(?: or uncertain)?: )?(?:sminos: )+/, '').trim())
    .find((line) => line !== '' && line !== 'nothing was sent')
  return cut(why ?? 'nothing was sent', 300)
}

/**
 * Each @ address's outcome from sminos' output for one run: the line it
 * wrote for the recipient (`<alias>: <outcome>`, aliases with spaces
 * included), drawn as sminos wrote it (`sent`, `held: …`, `recorded (on …)`),
 * and nothing it did not write: an address no line names has no outcome, nor
 * do two addresses ending in one alias (sminos writes a project's lines
 * together, not in the call's order, so which line is whose is not known). A
 * refused run gives each its refusal; one that did not answer, uncertainty.
 * A broadcast says how many it reached; a note, that it was noted.
 */
export function sayOutcomes(targets: readonly string[], text: string, verdict: SayVerdict): Recipient[] {
  const lines = text.split('\n').map((line) => line.trim()).filter((line) => line !== '' && !isDiagnostic(line))
  const recordedIn = text.split('\n').flatMap((line) => /^recorded \S+ in (.+)$/.exec(line.trim())?.[1] ?? [])
  // Which lines each target's label opens (an alias by its whole self, a subagent by its `.<agent id>` suffix): a target
  // takes a line only where it opens that one line and that line no other target's.
  // sminos opens a recipient's line with the tag that named it otherwise than its alias (`@b36e17bf → alias: `).
  const labels = targets.map((raw) => {
    const match = addressed(raw).match
    if (match === undefined) return undefined
    const own = match.startsWith('.') ? `[^\\s:]*${escaped(match)}: ` : `${escaped(match)}: `
    return new RegExp(`^(?:${own}|${escaped(raw)} → [^:]+: )`)
  })
  const opens = labels.map((label) => (label === undefined ? [] : lines.flatMap((line, i) => (label.test(line) ? [i] : []))))
  const taken = new Set<number>()
  const take = (at: number): string | undefined => {
    const found = opens[at]!
    if (found.length !== 1 || opens.filter((other) => other.includes(found[0]!)).length !== 1) return undefined
    taken.add(found[0]!)
    const line = lines[found[0]!]!
    return line.slice((labels[at]!.exec(line)?.[0] ?? '').length)
  }
  const reason = verdict === 'deny' ? refusalOf(text) : verdict === 'thrown' ? cut(text) || 'no answer' : undefined
  const outcomes = lines.flatMap((line) => /^[^:]+: (.+)$/.exec(line)?.[1] ?? [])
  // `sent (delivered by a concurrent delivery)`: a push another deliverer made, its frame seen in the conversation.
  const sent = outcomes.filter((outcome) => outcome === 'sent' || outcome.startsWith('sent (')).length
  const unconfirmed = outcomes.filter((outcome) => FAILED_STATUS.test(outcome)).length
  const out: Recipient[] = targets.map((raw, at) => {
    const { match: _match, special, ...recipient } = addressed(raw)
    if (reason !== undefined) return { ...recipient, status: verdict === 'thrown' ? `outcome uncertain: ${reason}` : `not sent: ${reason}`, isFailed: true }
    if (special === 'broadcast') {
      // What the lines say, each counted: a broadcast's run can exit clean beside an unconfirmed delivery, or not.
      const counted = [sent > 0 ? `sent to ${sent}` : undefined, unconfirmed > 0 ? `${unconfirmed} not confirmed` : undefined].filter((part) => part !== undefined).join(', ')
      if (verdict === 'partial') return { ...recipient, status: sent > 0 ? `partly delivered (${counted}): check the log` : 'not delivered: check the log', isFailed: true }
      if (counted !== '') return { ...recipient, status: counted, ...(unconfirmed > 0 && { isFailed: true as const }) }
      return verdict === 'ok' ? { ...recipient, status: 'recorded' } : recipient
    }
    if (special === 'log') {
      if (verdict === 'ok') return { ...recipient, status: 'noted' }
      return verdict === 'partial' ? { ...recipient, status: 'may not be noted: check the log', isFailed: true } : recipient
    }
    const line = take(at)
    return line === undefined ? recipient : { ...recipient, status: cut(line), ...(FAILED_STATUS.test(line) && { isFailed: true as const }) }
  })
  // One address, one line no address took (an address by short id): that line is its, and the alias it names is the
  // name a person knows it by.
  const left = lines.filter((line, i) => !taken.has(i) && /^[^:]+: /.test(line))
  if (reason === undefined && targets.length === 1 && out[0]!.status === undefined && addressed(targets[0]!).special === undefined && left.length === 1) {
    const [said, line] = [left[0]!.slice(0, left[0]!.indexOf(': ')), left[0]!.slice(left[0]!.indexOf(': ') + 2)]
    const label = said.includes(' → ') ? said.slice(said.lastIndexOf(' → ') + 3) : said
    out[0] = { ...out[0]!, name: label, status: cut(line), ...(FAILED_STATUS.test(line) && { isFailed: true as const }) }
  }
  // One thread whose address named no project: the project sminos recorded it in.
  if (targets.length === 1 && out[0]?.detail === 'thread' && recordedIn.length === 1) out[0] = { ...out[0], detail: `thread · ${recordedIn[0]}` }
  return out
}

/** `sminos say --to --json`'s object (cmd_say_to's docstring in sminos.py is the contract). */
export type SayReport = {
  recipients: Array<{
    to: string
    project?: { id: string; name: string; channel?: true }
    alias?: string
    session?: string
    agent?: string
    status: string | null
    failed: boolean
    same_as?: string
    held?: true
    reason?: string
  }>
  recorded: Array<{ ref: string; in: string }>
  copies: Array<{ ref: string; in: string }>
  notes: string[]
  nothing_sent: boolean
}

/** The report, where `text` (say's stdout) is one: its last line, an object of that shape. */
export function sayReport(text: string): SayReport | undefined {
  try {
    const doc = JSON.parse(text.trim().split('\n').at(-1) ?? '') as SayReport
    return Array.isArray(doc?.recipients) && Array.isArray(doc.recorded) && typeof doc.nothing_sent === 'boolean' ? doc : undefined
  } catch {
    return undefined
  }
}

type ReportEntry = SayReport['recipients'][number]

/** How an entry's recipient reads: a thread by its alias and where it is; a subagent by its id and whose it is. */
function reportRecipient(raw: string, entry: ReportEntry): Recipient {
  if (entry.alias === undefined || entry.project === undefined) return plain(raw)
  if (entry.agent !== undefined) return { name: `subagent ${entry.agent}`, detail: `subagent of ${entry.alias} · ${entry.project.name}` }
  return { name: entry.alias, detail: `thread · ${entry.project.name}` }
}

/** Each @ address's outcome from the report, by its place in the call's targets (one tag each, in order). */
export function reportOutcomes(targets: readonly string[], report: SayReport): Recipient[] | undefined {
  if (report.recipients.length !== targets.length) return undefined
  return targets.map((raw, at) => {
    const entry = report.recipients[at]!
    const status = entry.status ?? `not sent: ${entry.reason ?? 'nothing was said of it'}`
    // The CLI's `failed` is what makes its exit partial; a row also marks what the sender cannot count on that the
    // exit lets pass (taken by another delivery, `not found in <alias>'s conversation yet`), as a row read from text does.
    const isFailed = entry.failed || FAILED_STATUS.test(status)
    return { ...reportRecipient(raw, entry), status: cut(status), ...(isFailed && { isFailed: true as const }) }
  })
}

/**
 * The report as the model reads it, in sminos' own words: what was recorded, each tag's line (opened by the tag
 * where it names its recipient otherwise than the alias, as sminos' own lines are), what else was said, and
 * `nothing was sent` last where nothing was.
 */
export function reportText(report: SayReport, stderr = ''): string {
  const lines = [...report.recorded.map((r) => `recorded ${r.ref} in ${r.in}`), ...report.copies.map((r) => `copy ${r.ref} in ${r.in}`)]
  for (const entry of report.recipients) {
    if (entry.alias === undefined) {
      lines.push(`${entry.to}: not sent: ${entry.reason ?? 'nothing was said of it'}`)
      continue
    }
    const label = entry.agent !== undefined ? `${entry.alias}.${entry.agent}` : entry.alias
    // The name the tag ends in, as `addressed` reads it: its `#short` pin and the quotes around it left out.
    const named = entry.to.slice(1).replace(/#[0-9a-f]{1,8}$/, '').replace(/"/g, '').split('/').at(-1)!
    const head = named === entry.alias && entry.agent === undefined ? label : `${entry.to} → ${label}`
    const said = entry.status ?? `not sent: ${entry.reason ?? 'nothing was said of it'}`
    lines.push(`${head}: ${said}${entry.same_as !== undefined ? ` (the recipient ${entry.same_as} reached: one delivery)` : ''}`)
  }
  // sminos also writes a refusal on stderr (`sminos: …` and its continuation lines), which a tag's reason already
  // says: only the rest of stderr (an independent warning) is added.
  const said = new Set(report.recipients.flatMap((entry) => (entry.reason ?? '').split('\n').map((line) => line.trim())).filter((line) => line !== ''))
  const unsaid = stderr
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line !== '' && !said.has(line.replace(/^sminos: (?:warning: )?/, '')))
  lines.push(...report.notes, ...unsaid)
  if (report.nothing_sent) lines.push('nothing was sent')
  return lines.join('\n')
}

const textOf = (output: unknown): string => {
  if (typeof output === 'string') return output
  if (Array.isArray(output)) {
    return output.map((block: unknown) => (typeof block === 'object' && block !== null && typeof (block as { text?: unknown }).text === 'string' ? (block as { text: string }).text : '')).join('\n')
  }
  return output === undefined || output === null ? '' : JSON.stringify(output)
}

const tosOf = (input: { to?: unknown }) =>
  (typeof input.to === 'string' ? [input.to] : Array.isArray(input.to) ? input.to : []).filter((t): t is string => typeof t === 'string' && t.trim() !== '').map((t) => t.trim())

/**
 * A row with no record of its call: the outcomes the result text says, and
 * none it cannot attribute. Local answers are taken in order only where
 * their count is the local recipients'; sminos' verdict is read from
 * MessageAgent's own words (`failed:`, `failed or uncertain:`, `Outcome
 * uncertain:`), a failure no local recipient's being the @ addresses' run's.
 */
function fromResult(tos: readonly string[], text: string, named: (raw: string) => Recipient): Recipient[] {
  const lines = text.split('\n').map((line) => line.trim())
  const locals = tos.filter((raw) => !raw.startsWith('@'))
  const targets = tos.filter((raw) => raw.startsWith('@'))
  const failedLocal = new Map<string, string>()
  let batch: { why: string; isUncertain: boolean } | undefined
  for (const line of lines) {
    const failed = /^failed( or uncertain)?: ([\s\S]+)$/.exec(line)
    if (failed === null) continue
    const local = locals.find((raw) => failed[2]!.startsWith(`${raw}: `))
    if (local !== undefined) failedLocal.set(local, failed[2]!.slice(local.length + 2))
    else batch ??= { why: lines.slice(lines.indexOf(line)).join('\n').replace(/^failed(?: or uncertain)?: /, ''), isUncertain: failed[1] !== undefined }
  }
  // What the text alone cannot say is a clean run: sminos' partial runs read as successful ones there.
  const verdict: SayVerdict = batch !== undefined ? (batch.isUncertain ? 'thrown' : 'deny') : /^Outcome uncertain: /.test(text) ? 'thrown' : 'unknown'
  const said = sayOutcomes(targets, batch?.why ?? text, verdict)
  const answers = lines.filter((line) => line.startsWith('{'))
  const isAligned = answers.length === locals.length - failedLocal.size && new Set(locals).size === locals.length
  let answer = 0
  let target = 0
  return tos.map((raw) => {
    if (raw.startsWith('@')) return said[target++]!
    const recipient = named(raw)
    const failure = failedLocal.get(raw)
    if (failure !== undefined) return { ...recipient, status: cut(failure), isFailed: true }
    const reply = isAligned ? answers[answer++] : undefined
    return reply === undefined ? recipient : { ...recipient, ...localOutcome(reply) }
  })
}

/**
 * What a MessageAgent row draws, from the call as the row has it (its input;
 * its result, the text the model read; whether it runs, errored or was cut)
 * and the call's record where this process ran it. A row with no record
 * names a local recipient by `named` (the agents this process knows now),
 * else as written.
 */
export function messageView(
  props: { input: unknown; output?: unknown; isRunning: boolean; isErrored: boolean; isInterrupted?: boolean },
  delivery?: Delivery,
  named: (raw: string) => Recipient = plain,
): MessageView {
  const input = (typeof props.input === 'object' && props.input !== null ? props.input : {}) as { to?: unknown; message?: unknown }
  const tos = tosOf(input)
  const body = typeof input.message === 'string' ? input.message : ''
  const preview = cut(body.split('\n').find((line) => line.trim() !== '') ?? '', PREVIEW_MAX)
  const text = props.output === undefined ? '' : textOf(props.output)
  const headline = (rs: readonly Recipient[]) => (rs.length === 1 ? rs[0]!.name : rs.length === 0 ? '(no recipient)' : `${rs.length} recipients`)
  const bare = delivery?.recipients.map(({ name, detail }) => ({ name, ...(detail !== undefined && { detail }) })) ?? tos.map((raw) => (raw.startsWith('@') ? plain(raw) : named(raw)))
  if (props.isInterrupted === true) return { state: 'interrupted', headline: headline(bare), recipients: bare, preview }
  if (props.isRunning || props.output === undefined) return { state: 'running', headline: headline(bare), recipients: bare, preview }
  if (props.isErrored) return { state: 'failed', headline: headline(bare), recipients: bare, preview, error: refusalOf(text) }
  // The record knows whether every delivery went through (its run's verdict, as the model was told it); the text read
  // back cannot say so, and draws done.
  const recipients = delivery?.recipients ?? fromResult(tos, text, named)
  const state = delivery?.isPartial === true || recipients.some((r) => r.isFailed === true) ? 'partial' : delivery !== undefined ? 'sent' : 'done'
  return { state, headline: headline(recipients), recipients, preview }
}

const BULLET: Record<MessageView['state'], string> = { running: 'inactive', sent: 'success', done: 'text', partial: 'warning', failed: 'error', interrupted: 'warning' }

/**
 * The row: `⏺ Message → <who>` with what each is, then beneath it each
 * recipient's outcome (one recipient's on the preview's line) and the
 * body's first line, dim. A refused call says why nothing was sent.
 */
export function messageRow<E extends RenderInput>($: EngineInterface, e: E, view: MessageView): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  const one = view.recipients.length === 1 ? view.recipients[0] : undefined
  const status = (r: Recipient | undefined) =>
    view.state === 'running' ? 'sending…' : view.state === 'interrupted' ? 'interrupted' : view.state === 'failed' ? undefined : r?.status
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
