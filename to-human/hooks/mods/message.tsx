import type { ApiContentBlock, EngineInterface, On, SessionAppendInput } from 'claude-code'

import { isNotifying, previewLine } from './notify'

/**
 * The message tool: how a session under the to-human output style sends its
 * human every message; a `<message>` tag is the form only where the tool is
 * not registered. Written as text before a tool call, a message comes back
 * from the API (claude-opus-5-5, claude-fable-5-1) as a progress note's
 * paraphrase without its tags and reaches no one; a tool's input is never
 * summarized, so it arrives word for word. The view draws the call where it
 * sits, and sminos exports it to the project's log by this name (design:
 * docs/doperpowers/specs/2026-10-20-to-human-message-tool-design.md). A
 * message that ends the turn says so (`final: true`), and the turn ends once
 * it is sent, with no request after it (`registerMessage`).
 *
 * The name, input, result and refusal are a contract MAWS and the desk build
 * on; nothing renames them.
 */
export const MESSAGE_TOOL = 'mcp__to-human__message' // the name register() returns; a test pins it

/**
 * When the main conversation uses it is the style's rule, not the
 * description's: the style is its one source there. A subagent runs under no
 * style (a fork under main's), so the description says what its message does:
 * one description serves every loop (`tool.describe` names none). One line
 * in single quotes: the output-style evals read it as it ships
 * (tests/output-styles/mid_turn.py's `_const`).
 */
export const DESCRIPTION = 'Send the human a message. A subagent\'s message reaches them in the main session\'s view, headed by its task\'s description; the session that dispatched the subagent never sees it, so the subagent\'s report still carries what that session needs.'

export const INPUT_SCHEMA = {
  type: 'object',
  properties: {
    text: { type: 'string', description: 'The message, in Markdown.' },
    final: {
      type: 'boolean',
      description:
        'True when this message ends your turn: once it is sent the turn ends, and you write nothing after it. In a subagent it ends nothing: your report still follows.',
    },
  },
  required: ['text'],
}

/**
 * The response the plugin answers in place of the request that would follow
 * a final message: what the transcript keeps as the turn's last row (no
 * request id, the engine's `answeredWithoutRequest` flag), which the view
 * draws as nothing (`isMadeUp`). A headless launch's stdout streams it as
 * any response (`message_start` to `message_stop`, then an `assistant`
 * frame) with a `msg_hook_` id, zero usage and no `request_id`, but without
 * the row's `answeredWithoutRequest`, and the `result` frame's `result` is
 * its text (live, 2.1.312).
 */
export const FINAL_ANSWER = 'Message sent to the human.'

/**
 * The output style the tool is registered under, as `/config`'s `outputStyle`
 * row names it (`$.config.list()`, read live on 2.1.305: a plugin's style is
 * `<plugin>:<name>`). Under any other style no rule tells the model when to
 * use the tool, so it is not offered.
 */
export const TO_HUMAN_STYLE = 'doperpowers:to-human'

/** What an accepted call returns. */
export const SENT = 'sent'

/**
 * A subagent's call where its message would reach no one: under a MAWS that
 * does not draw it (`isRefusingSubagents`), or where its row could not be kept.
 */
export const SUBAGENT_REFUSAL =
  'message is for the main conversation; a subagent reaches the human through the session that dispatched it: put this in your report.'

/**
 * What a subagent's accepted call returns: it was sent, and what it changes
 * nothing about. A fork runs under main's style, whose rule is to end a turn
 * on a message: a fork that did so would hand its dispatcher an empty report.
 */
export const RELAYED_RESULT = 'sent. The session that dispatched you does not see it: your turn goes on, and your report to that session is still yours to write.'

/**
 * The row a subagent's message is kept as in the main conversation
 * (`$.session.append`, a named `system` row): a notice no model reads, which
 * the view draws as a message (`to-human.tsx`, its `RELAYED_COMPONENT` site)
 * and the run tracker counts as one the person reads (`folds.tsx`). Its text
 * opens with `relayedHeader`, so an export, or the engine's own dim line where
 * no hook draws it, says whose it is; its `data` is `RelayedData`.
 */
export const RELAYED = 'to-human.relayed'

/** The component the engine raises `ui.render` at for a `RELAYED` row, under the plugin's name. */
export const RELAYED_COMPONENT = 'relayed'

/** A `RELAYED` row's `data`: whose message it is. */
export type RelayedData = {
  /** The subagent's task as its Agent call described it (`relayedFrom`). */
  from: string
  agentId: string
  /** The agent type it was spawned as, where the session still lists it. */
  type?: string
}

/** The line a relayed message's row opens with, ahead of the message. */
export const relayedHeader = (from: string) => `From subagent "${from}":`

/** A relayed row's text as it was kept: the header, a blank line, the message word for word. */
export const relayedText = (from: string, text: string) => `${relayedHeader(from)}\n\n${text}`

/**
 * A drawn `RELAYED` row read back: whose it is and the message, from the
 * props the engine draws it with (`{ text, data }`). Undefined for props that
 * are not such a row's.
 */
export function readRelayed(props: { text?: unknown; data?: unknown }): { from: string; text: string } | undefined {
  const data = props.data as Partial<RelayedData> | undefined
  if (typeof props.text !== 'string' || typeof data?.from !== 'string') return undefined
  const header = `${relayedHeader(data.from)}\n\n`
  return { from: data.from, text: props.text.startsWith(header) ? props.text.slice(header.length) : props.text }
}

/** A `RELAYED` row as the main conversation kept it, as a `session.append` hook would have heard it. */
export type RelayedRow = Pick<SessionAppendInput, 'door' | 'origin' | 'uuid' | 'message'>

/** How many relayed rows are remembered by their calls: far more than one turn's calls run at once. */
const RELAYED_KEPT = 32
const relayedRows = new Map<string, RelayedRow>()

/**
 * The `RELAYED` row the subagent's call `toolUseId` kept, once its `tool.call`
 * returned. The engine skips the calling plugin's own hooks on its op
 * (`$.tool.list`'s docs: "as on every op"), so the plugin's `session.append`
 * hooks never hear the row: the view and the run tracker read it here, from
 * `tool.call` hooks outside this module's (a plugin's registrations nest in
 * order, first outermost, and theirs register first).
 */
export const relayedRow = (toolUseId: string) => relayedRows.get(toolUseId)

/**
 * What a relayed message is headed by: the subagent's task as its Agent call
 * described it (`$.agent.list()`), else its name or type, else its id, which
 * is all a workflow's agent has (the list holds none of them).
 */
export async function relayedFrom($: EngineInterface, agentId: string): Promise<Pick<RelayedData, 'from' | 'type'>> {
  try {
    const agent = (await $.agent.list()).find((listed) => listed.id === agentId)
    if (agent !== undefined) {
      return { from: agent.description.trim() || agent.name || agent.type, type: agent.type }
    }
  } catch {
    // The id still says which agent it was.
  }
  return { from: `agent ${agentId.slice(0, 8)}` }
}

/**
 * The line the person's reply to a subagent's message opens with, as the
 * subagent reads it (inbox.tsx sends it). The engine hands a plugin's send to
 * the subagent as its coordinator's words, so the line says whose they are.
 */
export const REPLY_LINE = 'Your human partner replied to your message (this is from them, not from your coordinator):'

/**
 * What every subagent is told as it starts under a MAWS that draws its messages
 * (`isRefusingSubagents`), which has no reply control: `SUBAGENT_NOTE` without
 * its promise of one.
 */
export const SUBAGENT_NOTE_MAWS =
  `Though you are a subagent, you can message your human partner directly with mcp__to-human__message: it reaches them in the main session's report, headed by your task's description. The session that dispatched you never sees it, so your report still carries what that session needs. Send one for what they should know or act on before your report would reach them, such as a blocker only they can clear.`

/**
 * What every subagent is told as it starts, where its message would reach the
 * human (the tool registered, no MAWS): its own instructions say its report is
 * all its dispatcher sees, and a subagent reads no style, so without this it
 * takes the tool for the main conversation's (the owner's request, 2026-12-12).
 */
export const SUBAGENT_NOTE =
  `${SUBAGENT_NOTE_MAWS} They may reply: a reply reaches you as a message opening with "${REPLY_LINE}", and you answer it with the tool again.`

/**
 * The row the person's reply to a subagent's message is kept as in the main
 * conversation (inbox.tsx, a named `system` row like `RELAYED`): a notice no
 * model reads, which the view draws under the person's name (its
 * `REPLY_COMPONENT` site). Its text opens with `replyHeader`, for an export and
 * the engine's own dim line; its `data` is `ReplyData`.
 */
export const REPLY = 'to-human.reply'

/** The component the engine raises `ui.render` at for a `REPLY` row, under the plugin's name. */
export const REPLY_COMPONENT = 'reply'

/** A `REPLY` row's `data`: whom the reply went to, and the relayed row it answers. */
export type ReplyData = {
  /** The subagent's task, as its relayed message was headed (`RelayedData.from`). */
  to: string
  agentId: string
  /** The `RELAYED` row's id. */
  replyTo: string
}

/** The line a reply's row opens with, ahead of the reply. */
export const replyHeader = (to: string) => `You replied to subagent "${to}":`

/** A reply's row text as it is kept: the header, a blank line, the reply word for word. */
export const replyText = (to: string, text: string) => `${replyHeader(to)}\n\n${text}`

/** A drawn `REPLY` row read back, from the props the engine draws it with (`{ text, data }`); undefined for other props. */
export function readReply(props: { text?: unknown; data?: unknown }): { to: string; text: string } | undefined {
  const data = props.data as Partial<ReplyData> | undefined
  if (typeof props.text !== 'string' || typeof data?.to !== 'string') return undefined
  const header = `${replyHeader(data.to)}\n\n`
  return { to: data.to, text: props.text.startsWith(header) ? props.text.slice(header.length) : props.text }
}

/** A call with nothing to send: it is refused, so nothing is drawn, notified or exported for it. */
export const EMPTY_REFUSAL = 'message needs its text: the message to send, in Markdown.'

const ESCAPES: Record<string, string> = { n: '\n', t: '\t', r: '\r', b: '\b', f: '\f' }

/**
 * The message a call's input carries: `{ text }` once the input is whole, or,
 * while it streams as JSON text, the `text` field read so far (an escape cut
 * in two left out). Undefined when no text has arrived; never the raw JSON.
 */
export function readMessage(input: unknown): { text: string; isWhole: boolean } | undefined {
  if (typeof input === 'string') {
    try {
      return readMessage(JSON.parse(input))
    } catch {
      return partialText(input)
    }
  }
  if (typeof input === 'object' && input !== null && typeof (input as { text?: unknown }).text === 'string') {
    return { text: (input as { text: string }).text, isWhole: true }
  }
  return undefined
}

function partialText(json: string): { text: string; isWhole: boolean } | undefined {
  const start = /"text"\s*:\s*"/.exec(json)
  if (start === null) return undefined
  let text = ''
  for (let at = start.index + start[0].length; at < json.length; at++) {
    const char = json[at]!
    if (char === '"') break
    if (char !== '\\') {
      text += char
      continue
    }
    const escape = json[at + 1]
    if (escape === undefined) break
    if (escape === 'u') {
      const hex = json.slice(at + 2, at + 6)
      if (!/^[0-9a-fA-F]{4}$/.test(hex)) break
      text += String.fromCharCode(parseInt(hex, 16))
      at += 5
      continue
    }
    text += ESCAPES[escape] ?? escape
    at += 1
  }
  return { text, isWhole: false }
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

const isFinal = (input: unknown) => typeof input === 'object' && input !== null && (input as { final?: unknown }).final === true

const resultText = (content: unknown): string | undefined =>
  typeof content === 'string'
    ? content
    : Array.isArray(content) && content.length === 1 && (content[0] as ApiContentBlock).type === 'text'
      ? String((content[0] as ApiContentBlock).text)
      : undefined

/**
 * The attachments the engine puts beside a request whatever happened before
 * it, which ask nothing of the model, so a final message still ends the turn
 * with them unread: the style's reminder (`<style> output style is active`)
 * and the token budget's, live on 2.1.312 after a message call's result, and
 * the announcements of tools and skills now available. In the owner's
 * transcripts (2026-10-27, 672 responses of message calls alone) these were
 * what stood after the results but for a prompt queued mid-turn
 * (`queued_command`, 37 of them), which is for the model to read, as is any
 * other attachment.
 */
export const STANDING_ATTACHMENTS: ReadonlySet<string> = new Set(['output_style', 'total_tokens_reminder', 'deferred_tools_delta', 'skill_listing'])

/** What the main loop kept since its last step began, as the next request would carry it. */
type Since = { calls: number; finals: number; sent: number; isOther: boolean }

const fresh = (): Since => ({ calls: 0, finals: 0, sent: 0, isOther: false })

/**
 * One kept main-loop row taken into `since`: a response's calls (any but the
 * message tool's is other), a tool result (any but `sent` is other: a
 * refusal, an error, context beside it), a standing attachment (nothing), a
 * row no request carries or that carries no block (nothing), and any other
 * row a request carries (a prompt typed mid-turn, a delivery, a hook's
 * context, a reminder, a steer).
 */
export function note(since: Since, door: string, message: { role?: string; name?: string; content: readonly ApiContentBlock[] }): Since {
  if (message.role === undefined || message.content.length === 0) {
    return since
  }
  if (door === 'response') {
    const calls = message.content.filter((block) => block.type === 'tool_use')
    return {
      ...since,
      calls: since.calls + calls.length,
      finals: since.finals + calls.filter((call) => call.name === MESSAGE_TOOL && isFinal(call.input)).length,
      isOther: since.isOther || calls.some((call) => call.name !== MESSAGE_TOOL),
    }
  }
  if (door === 'tool-result') {
    const isSent = (block: ApiContentBlock) => block.type === 'tool_result' && block.is_error !== true && resultText(block.content) === SENT
    return { ...since, sent: since.sent + message.content.filter(isSent).length, isOther: since.isOther || !message.content.every(isSent) }
  }
  if (door === 'attachment' && message.name !== undefined && STANDING_ATTACHMENTS.has(message.name)) {
    return since
  }
  return { ...since, isOther: true }
}

/** Whether the main loop's step after `since` would carry nothing for the model but final messages sent. */
export const endsOnFinal = (since: Since) => since.finals > 0 && since.sent === since.calls && !since.isOther

let isRegistered = false
// The main loop's rows since its last step began.
let since = fresh()
// Whether a made-up response streamed and its row is still to be kept; and the rows kept for one.
let isMakingUp = false
const madeUpRows = new Set<string>()

const isFinalAnswer = (text: string) => text.trim() === FINAL_ANSWER

const ROW_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

/**
 * What a kept row is known by wherever a drawn row is matched to it: its
 * id's first 24 characters. `session.append` and the transcript file name a
 * row by its own id, and the engine draws it under that id only until one
 * message in its list holds more than one block (a prompt with an image, a
 * response that arrived whole and not streamed): from that message on, every
 * text and prompt row of the process draws under its row's id with the last
 * twelve characters replaced by the block's index (`…-000000000000`). Seen
 * on 2.1.322 in two sessions' dumps, 121 of 121 such rows kept under the
 * same 24 characters. An id of another shape (a tool call's) is its own key.
 */
export const rowKey = (id: string) => (ROW_ID.test(id) ? id.slice(0, 24) : id)

/**
 * Which block of its kept row a drawn row is, so blocks that share a key keep
 * their order: a derived id's tail is the block's index in hex padded with
 * zeros (2.1.322's own form), and the row's own id, a random tail, is block 0.
 */
export const blockOf = (id: string) => (ROW_ID.test(id) && id.startsWith('00000000', 24) ? parseInt(id.slice(24), 16) : 0)

/**
 * Whether the assistant row `id`, which reads `text`, is the response this
 * module made up after a final message, not a model's saying the same: a row
 * kept as one, or, while the made-up response's row is still to be kept, a
 * row with its text. The view reads a resumed transcript's for itself.
 */
export const isMadeUp = (id: string, text: string) => isFinalAnswer(text) && (madeUpRows.has(rowKey(id)) || isMakingUp)

/** Whether this session registered the tool under its contract name: the reminder names it. */
export const isMessageToolOn = () => isRegistered

/**
 * The MAWS contract version from which MAWS offers no message tool of its
 * own, its sessions sending through this one (MAWS's Decision Log 92).
 */
const MAWS_WITHOUT_TOOL = 8

/**
 * The contract version a MAWS launch advertises in `MAWS_NATIVE_TO_HUMAN`;
 * NaN where none is set, or what is set is no number.
 */
const mawsVersion = (advertised: string | undefined) =>
  advertised === undefined || advertised.trim() === '' ? NaN : Number(advertised)

/** Whether a MAWS launch, of any version, runs this session: `MAWS_NATIVE_TO_HUMAN` set to anything but empty. */
const isMaws = (advertised: string | undefined) => advertised !== undefined && advertised !== ''

/**
 * Whether a subagent's message would reach no one: under a MAWS that does not
 * draw it. One that does says so with `MAWS_SUBAGENT_MESSAGES`, exactly `1`,
 * in the launch's environment, and draws it from the subagent's accepted call,
 * not from the `RELAYED` row, which is kept there all the same.
 */
const isRefusingSubagents = (advertised: string | undefined, drawsSubagents: string | undefined) =>
  isMaws(advertised) && drawsSubagents !== '1'

/**
 * Whether a session starting so gets the tool, under the to-human style
 * (only the style says when to use it). An interactive one does, except
 * under a MAWS that registers its own `mcp__maws__message` (a version below
 * `MAWS_WITHOUT_TOOL`), so a session never has two message tools, or none,
 * across MAWS's switch to this one. A headless one does only under a MAWS
 * that offers none (from `MAWS_WITHOUT_TOOL` on): every MAWS launch is
 * headless (`claude -p`, stream-json both ways) and MAWS reads its report,
 * where nobody reads another headless session's (a script's, a sminos
 * internal fork's).
 */
const getsTool = (isInteractive: boolean, advertised: string | undefined) =>
  isInteractive ? !(mawsVersion(advertised) < MAWS_WITHOUT_TOOL) : mawsVersion(advertised) >= MAWS_WITHOUT_TOOL

/**
 * Registers the tool and serves it, in a session that gets it (`getsTool`),
 * as the session starts. The style is read once, at the start: a session that
 * switches to the style in `/config` gets the tool at its next start. It is always loaded, so the first message costs no
 * ToolSearch. A call from the main conversation raises the person's
 * notification where the session notifies (`isNotifying`) and returns `sent`.
 * A subagent's call (any depth, a fork's included) is relayed: kept in the
 * main conversation as a `RELAYED` row, which the person reads in the view
 * and no model reads, headed by the subagent's task (`relayedFrom`); it
 * notifies so headed and returns `RELAYED_RESULT`. Under a MAWS that does not
 * draw it (`isRefusingSubagents`) it is refused (`SUBAGENT_REFUSAL`), as one is
 * when the row could not be kept, under any MAWS too: MAWS draws accepted
 * calls alone, so a refused one is shown nowhere and its answer is true. The notification is raised here, not from the call's
 * row, because the row is kept before the call runs and a refused call sends
 * nothing.
 *
 * A final message ends the turn once it is sent. The engine would otherwise
 * ask the model again after every tool result, and that request, over the
 * whole context, buys a closing text that mostly restates the message (told
 * to write nothing after it, haiku answered an empty response, which drew
 * the engine's "no visible output" nudge and a third request). So the
 * main loop's next step is answered here, without `next` and so without a
 * request, by a made-up response (`FINAL_ANSWER`, stopping `end_turn`), and
 * the turn ends as any answered turn does. Only when that step would carry
 * nothing else for the model, which the main loop's rows kept since the
 * step before tell (`note`, `endsOnFinal`): a final call beside another
 * tool's, a refused call, or anything kept beside the results but the
 * engine's standing reminders lets the request go. A subagent's step is
 * never answered here (its report is still to come), nor a turn's first;
 * a relayed row kept in main is a notice, which no request carries. The step
 * answered here reaches no hook beneath, so sminos' bridge streams no step
 * for it (a steer the turn left unread still wakes the session at its end,
 * as the bridge does for any turn); the call's rows and the made-up response's are kept and exported
 * as any row is, and the view draws the made-up one as nothing.
 */
export function registerMessage(on: On) {
  // Every start, headless ones included (a MAWS launch is headless): `cwd` matches any.
  on('session.start', { cwd: /^/ }, async ($, e, next) => {
    isRegistered = false
    if (!getsTool(e.isInteractive, await $.env.get('MAWS_NATIVE_TO_HUMAN'))) {
      return next(e)
    }
    let style: unknown
    try {
      style = (await $.config.list()).find((row) => row.key === 'outputStyle')?.value
    } catch (error) {
      $.ui.log(`to-human: the message tool is not registered: the output style could not be read (${message(error)})`, { to: 'debug' })
    }
    if (style === TO_HUMAN_STYLE) {
      try {
        const { tool } = await $.tool.register({ name: 'message', description: DESCRIPTION, inputSchema: INPUT_SCHEMA })
        isRegistered = tool === MESSAGE_TOOL
        if (tool !== MESSAGE_TOOL) {
          $.ui.log(`to-human: the message tool registered as ${tool}, not ${MESSAGE_TOOL}: the view and the export know it by ${MESSAGE_TOOL}`, { to: 'debug' })
        }
      } catch (error) {
        $.ui.log(`to-human: the message tool is not registered: ${message(error)}`, { to: 'debug' })
      }
    }
    return next(e)
  })

  // Each subagent, as it starts, is told the tool reaches the human (`SUBAGENT_NOTE`).
  on('classic.SubagentStart', { agent_type: /^/ }, async ($, e, next) => {
    const result = await next(e)
    const [maws, drawsSubagents] = await Promise.all([$.env.get('MAWS_NATIVE_TO_HUMAN'), $.env.get('MAWS_SUBAGENT_MESSAGES')])
    if (!isRegistered || isRefusingSubagents(maws, drawsSubagents)) return result
    return { ...result, additionalContext: [...(result.additionalContext ?? []), isMaws(maws) ? SUBAGENT_NOTE_MAWS : SUBAGENT_NOTE] }
  })

  // A plugin's tool is an MCP tool to the engine, which defers it behind
  // ToolSearch: the model would see its name alone.
  on('tool.describe', { tool: MESSAGE_TOOL }, async (_, e, next) => ({ ...(await next(e)), isDeferred: false }))

  on('tool.call', { tool: MESSAGE_TOOL }, async ($, e) => {
    // All read before a relayed row is kept: from its append to the outer hooks that place it, nothing waits,
    // so no main row the loop keeps meanwhile can take a place before it.
    const [maws, drawsSubagents, internal] = await Promise.all([$.env.get('MAWS_NATIVE_TO_HUMAN'), $.env.get('MAWS_SUBAGENT_MESSAGES'), $.env.get('SMNS_INTERNAL')])
    if (e.agentId !== undefined && isRefusingSubagents(maws, drawsSubagents)) {
      return { deny: SUBAGENT_REFUSAL }
    }
    const text = (e as { text?: unknown }).text
    if (typeof text !== 'string' || text.trim() === '') {
      return { deny: EMPTY_REFUSAL }
    }
    let preview = previewLine(text)
    if (e.agentId !== undefined) {
      const agentId = e.agentId
      const { from, type } = await relayedFrom($, agentId)
      const data: RelayedData = { from, agentId, ...(type !== undefined && { type }) }
      let kept: Awaited<ReturnType<typeof $.session.append>>
      try {
        kept = await $.session.append({ message: { type: 'system', name: 'to-human.relayed', content: [{ type: 'text', text: relayedText(from, text) }], data } })
      } catch (error) {
        kept = { deny: message(error) }
      }
      if (kept.deny !== undefined) {
        $.ui.log(`to-human: a subagent's message could not be kept in the main conversation (${kept.deny})`, { to: 'debug' })
        return { deny: `${SUBAGENT_REFUSAL} (${kept.deny})` }
      }
      relayedRows.set(e.tool_use_id, { door: 'note', origin: { kind: 'plugin', name: 'to-human' }, uuid: kept.uuid, message: kept.message })
      for (const old of relayedRows.keys()) {
        if (relayedRows.size <= RELAYED_KEPT) break
        relayedRows.delete(old)
      }
      preview = preview === undefined ? undefined : previewLine(`${relayedHeader(from)} ${preview}`)
    }
    // Not awaited, as a span's notification is not: the person's hooks it runs would hold the call.
    if (preview !== undefined && isNotifying(maws, internal)) {
      $.ui.notify(preview).catch((error) => $.ui.log(`to-human: a message's notification failed (${String(error)})`, { to: 'debug' }))
    }
    return { result: e.agentId === undefined ? SENT : RELAYED_RESULT }
  })

  on('session.append', { door: /^/ }, async (_, e, next) => {
    const result = await next(e)
    if (e.agentId === undefined && result.deny === undefined) {
      const [block, ...rest] = result.message.content
      if (isMakingUp && e.door === 'response' && rest.length === 0 && block?.type === 'text' && isFinalAnswer(String(block.text))) {
        madeUpRows.add(rowKey(result.uuid))
        isMakingUp = false
      }
      since = note(since, e.door, result.message)
    }
    return result
  })

  on('turn.step', { turnId: /^/ }, async function* ($, e, next) {
    if (e.agentId !== undefined) {
      return yield* next(e)
    }
    // A made-up response's row is kept before the main loop's next step.
    isMakingUp = false
    const before = since
    since = fresh()
    // A turn's first step follows the person's prompt, not a message (a turn cut short after one).
    if (e.index === 0 || before.finals === 0) {
      return yield* next(e)
    }
    if (!endsOnFinal(before)) {
      $.ui.log('to-human: the turn goes on after a final message: the request carries more for the model', { to: 'debug' })
      return yield* next(e)
    }
    $.ui.log('to-human: a final message ends the turn, with no request after it', { to: 'debug' })
    isMakingUp = true
    yield { kind: 'text', index: 0, text: FINAL_ANSWER }
    yield { kind: 'stop', stopReason: 'end_turn', usage: null }
    return { turnId: e.turnId, index: e.index, answer: FINAL_ANSWER, toolUses: [], stopReason: 'end_turn', usage: null }
  })
}
