import type { ApiContentBlock, EngineInterface, On, PluginRenderInput, PromptOrigin, RenderElement, RenderInput, SessionAppendInput, Timer } from 'claude-code'

import { registerEdits } from './edits'
import { labelOf, registerFolds } from './folds'
import { BYTES_MAX, blockImages } from './images'
import { ALL_KEY, CANCEL_KEY, NEXT_KEY, READ_KEY, REPLY_KEY, entryOf, newInbox, registerInbox, rememberReplyTarget, unreadOf } from './inbox'
import type { Inbox } from './inbox'
import { FINAL_ANSWER, MESSAGE_TOOL, RELAYED, RELAYED_COMPONENT, REPLY_COMPONENT, blockOf, isMadeUp, readMessage, readRelayed, readReply, relayedRow, rowKey } from './message'
import type { RelayedData } from './message'

/**
 * The ask mod's tool, the model's one way to ask the human in an interactive
 * session, under each plugin that registered it: sminos, where it moves, and
 * doperpowers, where it was first. A transcript holds either, for good.
 */
const ASK_TOOLS: readonly string[] = ['mcp__sminos__AskUserQuestion', 'mcp__doperpowers__AskUserQuestion']

/**
 * The mark the `to-human` output style asks the model to write: a message
 * to the human. The old `to-human`, `essential`, `need-input` and `insight`
 * marks read as messages too (a `need-input` question's `<choice>` lines
 * stay in its text). Everything outside a mark is the model's working
 * record.
 */
export type Kind = 'message'

export type Span = {
  kind: Kind
  text: string
  /** True while the closing tag has not arrived: the span is still streaming. */
  isOpen: boolean
}

export type Parsed = {
  spans: Span[]
  /** True when non-blank text sits outside every span. */
  hasRecord: boolean
}

// Code regions (grammar 2): half-open [start, end) offsets into the text, in order.
type CodeRegion = readonly [start: number, end: number]

// A fence line's two patterns: group 1 the fence run, group 2 what follows it on the line (an opening fence's info string
// a closing fence's trailing mark tags, empty in the strict reading).
type Fences = { open: RegExp; close: RegExp }
const STRICT: Fences = { open: /^[ \t]*(`{3,}|~{3,})(.*)$/, close: /^[ \t]*(`{3,}|~{3,})[ \t]*()$/ }
// MAWS's glued recovery reading: mark tags are transparent at a fence line's edges, so `<to-human>` glued
// before an opening fence or `</to-human>` after a closing one still means the fence, the tags outside the region. It
// is a recovery only: a report the strict reading balances never reads through it.
const MARK_TAGS = String.raw`(?:<\/?(?:message|to-human|essential|need-input|insight)>[ \t]*)*`
const GLUED: Fences = {
  open: new RegExp(String.raw`^[ \t]*${MARK_TAGS}(\x60{3,}|~{3,})(.*)$`),
  close: new RegExp(String.raw`^[ \t]*(\x60{3,}|~{3,})[ \t]*(${MARK_TAGS})$`),
}

export function codeRegions(text: string): CodeRegion[] {
  return regionsOf(text, STRICT)
}

function regionsOf(text: string, fences: Fences): CodeRegion[] {
  const regions: CodeRegion[] = []
  let paragraph: [number, number] | null = null
  let fence: { char: string; length: number; start: number } | null = null
  const closeParagraph = () => {
    if (paragraph !== null) inlineSpans(text, paragraph[0], paragraph[1], regions)
    paragraph = null
  }
  for (let at = 0; at <= text.length;) {
    const newline = text.indexOf('\n', at)
    const end = newline === -1 ? text.length : newline
    const line = text.slice(at, end)
    if (fence !== null) {
      const close = fences.close.exec(line)
      if (close !== null && close[1]![0]! === fence.char && close[1]!.length >= fence.length) {
        regions.push([fence.start, end - close[2]!.length])
        fence = null
      }
    } else {
      const open = fences.open.exec(line)
      // A backtick fence's info string holds no backtick; such a line is an inline span instead.
      if (open !== null && !(open[1]![0]! === '`' && open[2]!.includes('`'))) {
        closeParagraph()
        fence = { char: open[1]![0]!, length: open[1]!.length, start: end - open[1]!.length - open[2]!.length }
      } else if (line.trim() === '') closeParagraph()
      else paragraph = paragraph === null ? [at, end] : [paragraph[0], end]
    }
    at = end + 1
  }
  if (fence !== null) regions.push([fence.start, text.length])
  closeParagraph()
  return regions.sort((a, b) => a[0] - b[0])
}

// A run of N backticks opens a span closed by the next run of exactly N; a run with no partner is literal backticks.
// Linear in the runs: one pass links each run to the next run of its length, then the walk pairs left to right.
function inlineSpans(text: string, start: number, end: number, regions: CodeRegion[]) {
  const runs = [...text.slice(start, end).matchAll(/`+/g)]
  const next: number[] = runs.map(() => -1)
  const latest = new Map<number, number>()
  runs.forEach((run, i) => {
    const previous = latest.get(run[0].length)
    if (previous !== undefined) next[previous] = i
    latest.set(run[0].length, i)
  })
  for (let i = 0; i < runs.length; i++) {
    const close = next[i]!
    if (close === -1) continue
    regions.push([start + runs[i]!.index, start + runs[close]!.index + runs[close]![0].length])
    i = close
  }
}

// Whether an offset lies in one of `codeRegions`' regions (binary search over the ordered, disjoint regions).
export const insideCode = (regions: readonly CodeRegion[]) => (offset: number): boolean => {
  let low = 0
  let high = regions.length - 1
  while (low <= high) {
    const middle = (low + high) >> 1
    if (offset < regions[middle]![0]) high = middle - 1
    else if (offset >= regions[middle]![1]) low = middle + 1
    else return true
  }
  return false
}

// The code-region reading is shared with MAWS grammar 2. Unlike stored text,
// this display parser still draws unclosed marks as open.
const TAG = /<(\/?)(message|to-human|essential|need-input|insight)>/g

function readingOf(text: string, regions: readonly CodeRegion[]) {
  const inCode = insideCode(regions)
  const tokens = [...text.matchAll(TAG)].filter((token) => !inCode(token.index))
  const stack: string[] = []
  let balanced = true
  for (const token of tokens) {
    if (!token[1]) stack.push(token[2]!)
    else if (stack.at(-1) === token[2]) stack.pop()
    else { balanced = false; stack.length = 0 }
  }
  return { inCode, tokens, balanced: balanced && stack.length === 0 }
}

/**
 * Splits text still carrying its marks. Marks may nest (an old `<insight>`
 * inside a `<message>`): each contiguous run of text under one mark is a
 * span of its own, in the order written. An unclosed mark runs to the end.
 */
function parseMarked(text: string): Parsed {
  let reading = readingOf(text, codeRegions(text))
  if (!reading.balanced) {
    const glued = readingOf(text, regionsOf(text, GLUED))
    if (glued.balanced) reading = glued
  }
  const { tokens } = reading
  const spans: Span[] = []
  // One entry per open mark, innermost last; `span` is the entry's current
  // run of text, or null once an inner mark has interrupted it.
  const open: { tag: string; kind: Kind; span: Span | null }[] = []
  let outside = ''
  let last = 0

  const take = (piece: string) => {
    const top = open[open.length - 1]
    if (!top) {
      outside += piece
    } else if (top.span) {
      top.span.text += piece
    } else if (piece.trim() !== '') {
      top.span = { kind: top.kind, text: piece, isOpen: true }
      spans.push(top.span)
    }
  }

  const close = (entry: { span: Span | null }) => {
    if (entry.span) {
      entry.span.isOpen = false
    }
    entry.span = null
  }

  for (const match of tokens) {
    const [whole, slash] = match
    const tag = match[2] as string
    const kind: Kind = 'message'
    const at = match.index ?? 0
    take(text.slice(last, at))
    last = at + whole.length

    if (slash === '') {
      const top = open[open.length - 1]
      if (top) {
        close(top)
      }
      const span: Span = { kind, text: '', isOpen: true }
      spans.push(span)
      open.push({ tag, kind, span })
    } else {
      const depth = open.map((entry) => entry.tag).lastIndexOf(tag)
      if (depth === -1) {
        continue // a stray closing tag: nothing to close
      }
      while (open.length > depth) {
        close(open.pop()!)
      }
    }
  }

  take(text.slice(last))

  for (const span of spans) {
    span.text = span.text.trim()
  }

  return {
    spans: spans.filter((span) => span.text !== '' || span.isOpen),
    hasRecord: outside.trim() !== '',
  }
}

/**
 * What `to-human-stream.sh` leaves behind. That hook draws the marks while
 * the message streams, so by the time the message is whole its text carries
 * the hook's headers and dimmed record instead of the tags: a header is the
 * mark's label in its own bold color, a dimmed run is working record. The
 * old labels (`to human`, `essential`, `need input`, `insight`) read as
 * messages.
 *
 * The first group is the header's color, the second a dimmed run's text.
 */
const RENDERED = /\[1;(3[2356]|38;2;215;119;87)m(?:message|to human|essential|need input|insight)\[0m|\[2m([\s\S]*?)\[0m/g

const HEADER = /\[1;(?:3[2356]|38;2;215;119;87)m(?:message|to human|essential|need input|insight)\[0m/

const SGR = /\u001b\[[0-9;]*m/g

const KIND_OF_COLOR: Record<string, Kind> = {
  '38;2;215;119;87': 'message',
  '36': 'message',
  '32': 'message',
  '35': 'message',
  '33': 'message',
}

/**
 * Splits text the streaming hook already drew. A header opens a span that
 * runs to the next header; a dimmed run is record and ends the span it
 * follows, which is how a mark's close survives a form that has no closing
 * marker.
 */
function parseRendered(text: string): Parsed | null {
  // Color escapes are not Markdown syntax. Scan the visible text, then track
  // visible offsets through the raw tokens so dimmed fences still fence code.
  const inCode = insideCode(codeRegions(text.replace(SGR, '')))
  const spans: Span[] = []
  let outside = ''
  let current: Span | null = null
  let last = 0
  let visibleAt = 0
  let hasHeader = false

  const take = (piece: string) => {
    if (piece === '') {
      return
    }
    if (current) {
      current.text += piece
    } else {
      outside += piece
    }
  }

  for (const match of text.matchAll(RENDERED)) {
    const [whole, color, dimmed] = match
    const at = match.index ?? 0
    const before = text.slice(last, at)
    take(before)
    visibleAt += before.replace(SGR, '').length
    last = at + whole.length

    if (color !== undefined && inCode(visibleAt)) {
      take(whole)
    } else if (color !== undefined) {
      hasHeader = true
      current = { kind: KIND_OF_COLOR[color] as Kind, text: '', isOpen: false }
      spans.push(current)
    } else {
      current = null
      outside += dimmed ?? ''
    }
    visibleAt += whole.replace(SGR, '').length
  }

  take(text.slice(last))

  for (const span of spans) {
    span.text = span.text.trim()
  }

  return hasHeader ? { spans: spans.filter((span) => span.text !== ''), hasRecord: outside.trim() !== '' } : null
}

/**
 * Splits one assistant text block into its marked spans and notes whether a
 * working record surrounds them, in whichever of the two forms the block
 * reaches the transcript in: its own marks, or the headers the streaming
 * hook drew over them.
 */
export function parse(text: string): Parsed {
  // A real rendered header identifies hook output, whose remaining raw tags
  // are quoted examples. A header quoted in code does not select this reader.
  return (HEADER.test(text) ? parseRendered(text) : null) ?? parseMarked(text)
}

/**
 * What one row of the transcript is: the person's prompt; a row they read
 * (an assistant message carrying marks, a question they answered, an
 * agent's dispatch, an agent's failure, an API error); a mixed row, which the
 * person reads and which opens the run of working record after it (a message
 * carrying marks with unmarked text beside them, or the question sheet's
 * answers delivered at an idle prompt, whose envelope is the record); or
 * working record (an unmarked message, a tool call and its result, agent
 * messages and background notifications).
 */
export type RowKind = 'user' | 'marked' | 'mixed' | 'record'

/**
 * The origins of a prompt row that is a delivery to the session and not the
 * person's own words: a task's notification, a schedule firing, another
 * session's or a coordinator's message, an observer's report, a plugin's
 * submission. These deliveries are working record. An unknown origin without
 * a sender or task is taken as the person's:
 * hiding their own prompt is the worse mistake.
 */
const DELIVERED: ReadonlySet<string> = new Set([
  'task-notification',
  'scheduled-trigger',
  'peer',
  'peer-send-message',
  'projects-relay',
  'coordinator',
  'observer',
  'observer-activity',
  'plugin',
])

/** The origins the person's own gesture stamps: Enter at the prompt, and a Remote Control client's message. */
export const TYPED: ReadonlySet<string> = new Set(['composer', 'bridge'])

/** The first line of sminos's bridge's wake (sminos's `WAKE_LINE`, bridge-state.tsx), which it submits `asUser`. */
const BRIDGE_WAKE_LINE = '[sminos bridge]'

/**
 * The line sminos opens every delivery with, whichever way it reaches the
 * session (the bridge's prompt, a background job's reply, the inbox), naming
 * who sent it: `human` for the person, else another session's alias. A
 * `send` opens `[sminos message from <sender> id=<id>]`; anything else (a
 * `say`) opens `[sminos chat <project> <ref> from <sender> → @you|@all]`,
 * with ` | unread N` before the bracket when messages are waiting. The
 * project's name is free text in its `.smns` (spaces allowed), so the chat
 * frame is read from its tail, where the sender sits, not from its head.
 */
const SMINOS_FRAMES = [
  /^\[sminos message from (\S+) id=[0-9a-f]{8}\]/,
  /^\[sminos chat [^\n]* from (\S+) → @(?:you|all)(?: \| unread \d+)?\]/,
]

/** Who a sminos delivery's opening line names as its sender, if it opens with one. */
function deliverySender(text: string): string | undefined {
  for (const frame of SMINOS_FRAMES) {
    const sender = frame.exec(text)?.[1]
    if (sender !== undefined) {
      return sender
    }
  }
  return undefined
}

/**
 * How the ask mod opens the plugin prompt that hands the model the person's
 * answer to an async question (its `deliveryText`), possibly after the
 * framing the engine stores before a plugin prompt, under either plugin that
 * submits it (`ASK_TOOLS`). It stays the person's: the ask's own row does
 * not draw the feedback a person gives with "Chat about this" or the notes
 * added to an answer, so this row carries their words whole.
 */
const ASK_DELIVERY = /^(?:The (?:sminos|doperpowers) plugin sent a message:\s*)?The human responded to your async AskUserQuestion \(call /

/**
 * The question sheet's envelope: how sminos hands the model the person's
 * answers and dismissals (its grammar is I7 of
 * docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md, its
 * examples sminos/types/sheet/examples/). When no turn runs, sminos submits
 * it as its plugin's prompt (the sheet's idle route), with the sheet's own
 * items waiting above it, each ending in a blank line: its notices, a line
 * each, and after a conversation moved, its start's context, several lines.
 * The engine draws that row with the text sent and keeps it inside its
 * framing (`SHEET_FRAME`, then `SHEET_FRAME_END` and its sentences). The
 * envelope is the head line (with ` More follows.` where another envelope
 * comes after), a line for each answer (`q7 "<question>" → <labels>. Their
 * text: "<note>"`, the question and the note as JSON strings, a label as it
 * was written, new lines and all, each image a line of its own after it),
 * the line of the dismissed, and last its block,
 * `<sheet-delivery>{…}</sheet-delivery>`, which names each answer's id,
 * picks (by place), text (its first 500 characters, `textCut` past them, and
 * `textFile` where it was filed) and images, and the dismissed. The labels
 * picked are in the prose alone. The short block, version 2
 * (`{"v":2,"answered":{"q7":"<key>"},"dismissed":{"q9":"<key>"}}`, an empty
 * member left out), names the questions alone, and every word is read from the
 * prose; no sminos writes it yet.
 */
const SHEET_PLUGIN = 'sminos'
const SHEET_FRAME = `The ${SHEET_PLUGIN} plugin sent a message:\n`
const SHEET_FRAME_END = '\n\nThis is how Claude Code surfaces a prompt a plugin submits between turns'
const SHEET_HEADS = ['[sheet v1] The human answered questions on your sheet.', '[sheet v1] The human dismissed questions on your sheet; no answer will come for them.']
const SHEET_MORE = ' More follows.'
const SHEET_ITEM = '[sheet v1] '
const SHEET_BLOCK = '\n<sheet-delivery>'
const SHEET_BLOCK_END = '</sheet-delivery>'
const SHEET_ID = /^q[1-9][0-9]{0,8}$/

/**
 * An answer's line up to its labels, read where it is set (`lastIndex`): its
 * id, the subagent that asked it and the times of an answer across a stop
 * where the envelope names them, and the question, a JSON string (which may
 * hold ` → ` and quotes; the string, quotes and all, is the first group),
 * then ` → `. A subagent's name is cut at 200 characters, so its part is
 * bounded.
 */
const SHEET_ANSWER_HEAD =
  /q[1-9][0-9]{0,8}(?: \(from the subagent [\s\S]{0,410}?, [^\s,()]+, which (?:has ended|could not be sent it)\))?(?: \(asked [^()\n]*, answered [^()\n]*, while this session was stopped\))? ("(?:[^"\\\n]|\\.)*") → /y

/**
 * How much of a prompt's text the terminal draws: past 10,000 UTF-16 units
 * it draws the first and last 2,500 alone (measured on 2.1.337), which would
 * drop the answers between. The cuts a note takes in turn until a sheet
 * answer's lines fit, and the room kept for the line that counts the rest.
 */
export const PROMPT_DRAWN_MAX = 10_000
const NOTE_CUTS = [500, 200, 80]
const MORE_ROOM = 48

/** What opens an inline note after the labels, and the JSON string it is. */
const SHEET_NOTE = '. Their text: '
const SHEET_JSON_STRING = /^"(?:[^"\\\n]|\\.)*"$/

type SheetAnswer = { id: string; picks: number[]; text: string; textCut?: boolean; textFile?: string; images: string[] }

/** What ends an answer's line: its images' lines, and before them its text, inline or by its file. */
const SHEET_IMAGES = /(?:\n\[Image source: [^\n]*\])+$/
const SHEET_SAID = /(?:^|\. )[tT]heir text(, [0-9,]+ characters, is in [^\n]+ and begins)?: ("(?:[^"\\\n]|\\.)*")$/
/** How much of a text version 1's block holds, and so how much of one read from the prose is shown. */
const SHEET_TEXT = 500

const isStrings = (value: unknown): value is string[] => Array.isArray(value) && value.every((item) => typeof item === 'string')

/** The ids a member of a version 2 block names, or undefined where it is no map of ids to keys. */
function idsOf(member: unknown): string[] | undefined {
  if (member === undefined) return []
  if (typeof member !== 'object' || member === null || Array.isArray(member)) return undefined
  return Object.entries(member).every(([id, key]) => SHEET_ID.test(id) && typeof key === 'string') ? Object.keys(member) : undefined
}

/** The block's answers and dismissals, or undefined where it is of neither version; `isShort` where the words are in the prose alone. */
function sheetBlock(json: string): { answered: SheetAnswer[]; dismissed: string[]; isShort?: true } | undefined {
  try {
    const block: unknown = JSON.parse(json)
    if (typeof block !== 'object' || block === null) return undefined
    const { v, answered, dismissed } = block as { v?: unknown; answered?: unknown; dismissed?: unknown }
    if (v === 2) {
      const [ids, gone] = [idsOf(answered), idsOf(dismissed)]
      if (ids === undefined || gone === undefined || ids.length + gone.length === 0) return undefined
      return { answered: ids.map((id) => ({ id, picks: [], text: '', images: [] })), dismissed: gone, isShort: true }
    }
    if (v !== 1 || !Array.isArray(answered) || !isStrings(dismissed) || !dismissed.every((id) => SHEET_ID.test(id))) return undefined
    const isAnswer = (a: unknown): a is SheetAnswer => {
      const { id, picks, text, textFile, images } = (typeof a === 'object' && a !== null ? a : {}) as Partial<Record<keyof SheetAnswer, unknown>>
      return (
        typeof id === 'string' &&
        SHEET_ID.test(id) &&
        Array.isArray(picks) &&
        picks.every((p) => Number.isInteger(p)) &&
        typeof text === 'string' &&
        (textFile === undefined || typeof textFile === 'string') &&
        isStrings(images)
      )
    }
    return answered.every(isAnswer) ? { answered, dismissed } : undefined
  } catch {
    return undefined
  }
}

/** The answer's head that opens `text` at `at`, or null where none does. */
function matchHead(text: string, at: number): RegExpExecArray | null {
  SHEET_ANSWER_HEAD.lastIndex = at
  return SHEET_ANSWER_HEAD.exec(text)
}

/** The length of the answer's head that opens `text` at `at`, or undefined where none does. */
function answerHead(text: string, at: number): number | undefined {
  return matchHead(text, at)?.[0].length
}

/** How much of a question the line shows whole, and the first place a cut may fall at a space. */
const QUESTION_SHOWN = 40
const QUESTION_CUT_FROM = 24

/**
 * The question an answer's prose line (`line` from its id on) holds, as one
 * line and cut short: shown whole within 40 code points, else cut at the last
 * space from the 24th on (hard at the 40th where there is none) and `…`.
 * Undefined where the line holds no question that reads as a JSON string.
 */
function questionOf(line: string): string | undefined {
  const json = matchHead(line, 0)?.[1]
  if (json === undefined) return undefined
  let question: string
  try {
    // Runs of spaces count as one, so padding never crowds out the words.
    question = oneLine(JSON.parse(json) as string).replace(/\s+/g, ' ')
  } catch {
    return undefined
  }
  if (question === '') return undefined
  const chars = Array.from(question)
  if (chars.length <= QUESTION_SHOWN) return question
  let end = QUESTION_SHOWN
  for (let i = QUESTION_SHOWN; i >= QUESTION_CUT_FROM; i--) {
    if (chars[i] === ' ') {
      end = i
      break
    }
  }
  return `${chars.slice(0, end).join('').trimEnd()}…`
}

/**
 * Where each answer's line starts in the envelope's prose, in the block's
 * order, which is the prose's: the first line after the one before that
 * opens with its id and an answer's head (a label's new line can open with an
 * id too, never with the head); -1 where none does.
 */
function answerStarts(prose: string, answers: readonly SheetAnswer[]): number[] {
  let from = 0
  return answers.map((answer) => {
    for (let at = prose.indexOf(`${answer.id} `, from); at >= 0; at = prose.indexOf(`${answer.id} `, at + 1)) {
      if ((at === 0 || prose[at - 1] === '\n') && answerHead(prose, at) !== undefined) {
        from = at + 1
        return at
      }
    }
    return -1
  })
}

/** A piece of the person's words as one line: line breaks to a space, other control characters out. */
const oneLine = (text: string) =>
  text
    .replace(/\s*[\r\n\u0085\u2028\u2029]+\s*/g, ' ')
    .replace(/[\t\v\f]/g, ' ')
    .replace(/[\u0000-\u001f\u007f-\u009f]/g, '')
    .trim()

/**
 * The labels an answer's prose line names (`line` from its id on, its image
 * lines taken off), joined as the envelope joins them; undefined where the
 * line is not in the grammar. The note's opening is found from the line's
 * end, where the note stands: a filed one by the file the block names, an
 * inline one as the last `. Their text: ` that opens a JSON string running
 * to the end.
 */
function labelsOf(line: string, answer: SheetAnswer): string | undefined {
  const head = answerHead(line, 0)
  if (head === undefined) return undefined
  const rest = line.slice(head)
  if (answer.text === '') return rest.endsWith('.') ? rest.slice(0, -1) : undefined
  if (answer.textFile !== undefined) {
    const filed = rest.lastIndexOf(` characters, is in ${answer.textFile} and begins: "`)
    const opening = filed < 0 ? null : /\. Their text, [0-9][0-9,]*$/.exec(rest.slice(0, filed))
    if (opening !== null) return rest.slice(0, opening.index)
  }
  for (let at = rest.lastIndexOf(`${SHEET_NOTE}"`); at >= 0; at = at === 0 ? -1 : rest.lastIndexOf(`${SHEET_NOTE}"`, at - 1)) {
    if (SHEET_JSON_STRING.test(rest.slice(at + SHEET_NOTE.length))) return rest.slice(0, at)
  }
  return undefined
}

/** What an answer's prose line (`line` from its id on) says where the block holds none of it: the labels, the text, whether it was cut, and how many images. */
function saidIn(line: string): { labels: string; text: string; isCut: boolean; images: number } {
  const head = answerHead(line, 0)
  if (head === undefined) return { labels: '', text: '', isCut: false, images: 0 }
  const whole = line.slice(head).replace(/\n$/, '')
  const pictures = SHEET_IMAGES.exec(whole)?.[0] ?? ''
  const body = whole.slice(0, whole.length - pictures.length)
  const images = pictures.split('\n').length - 1
  const said = SHEET_SAID.exec(body)
  if (said === null) return { labels: body.replace(/\.$/, ''), text: '', isCut: false, images }
  const isFiled = said[1] !== undefined
  let text = ''
  try {
    text = JSON.parse(said[2] as string) as string
  } catch {
    // Not the text the envelope wrote: the labels stand alone.
  }
  const chars = Array.from(isFiled ? text.replace(/…$/, '') : text)
  return { labels: body.slice(0, said.index), text: chars.slice(0, SHEET_TEXT).join(''), isCut: isFiled || chars.length > SHEET_TEXT, images }
}

/**
 * Where the envelope's head line stands in `own` (the text sent, its block
 * at `at`): at its start, or past the sheet's own items above it, the first
 * whole head line after a blank one; undefined where neither.
 */
function headAt(own: string, at: number): number | undefined {
  const isHead = (from: number) => {
    const line = own.slice(from, own.indexOf('\n', from))
    return SHEET_HEADS.some((head) => line === head || line === head + SHEET_MORE)
  }
  if (isHead(0)) return 0
  if (!own.startsWith(SHEET_ITEM)) return undefined
  const blank = `\n\n${SHEET_ITEM}`
  for (let i = own.indexOf(blank); i >= 0 && i < at; i = own.indexOf(blank, i + 1)) {
    if (isHead(i + 2)) return i + 2
  }
  return undefined
}

/**
 * What the report shows of a sheet envelope (`text` as the row draws it, or
 * as the conversation keeps it): the person's words, one line for each
 * answer and one for the dismissed, nothing of the envelope's own. An answer
 * is its question, cut short (40 code points, at a space from the 24th on,
 * then `…`), the labels picked, the note beside them or the text written
 * instead (as far as the block holds it, `…` where it holds less) and how
 * many images came with it: `"Which auth method should the login use?" →
 * OAuth, Passkeys — passkeys only on mobile (1 image)`. Where the prose gives
 * no question for an answer, its id stands in the question's place (`q7 →
 * …`). Labels the prose does not give are named by place (`option 2`). The
 * dismissed, for whom the envelope names no question, are named by id: `q9,
 * q11 · Dismissed`. A withdrawal is the model's, in no envelope. The whole
 * stays within what the terminal draws of a prompt (`PROMPT_DRAWN_MAX`):
 * notes cut shorter as the answers
 * grow many (`NOTE_CUTS`), then the answers past it counted, `… and 12 more
 * answers`. Undefined for a text that is no envelope.
 */
export function sheetAnswerLine(text: string): string | undefined {
  let own = text
  if (own.startsWith(SHEET_FRAME)) {
    own = own.slice(SHEET_FRAME.length)
    const end = own.lastIndexOf(SHEET_FRAME_END)
    if (end >= 0) own = own.slice(0, end)
  }
  own = own.trimEnd()
  const at = own.lastIndexOf(SHEET_BLOCK)
  if (at < 0 || !own.endsWith(SHEET_BLOCK_END)) return undefined
  const block = sheetBlock(own.slice(at + SHEET_BLOCK.length, own.length - SHEET_BLOCK_END.length))
  const from = headAt(own, at)
  if (block === undefined || from === undefined) return undefined
  let prose = own.slice(own.indexOf('\n', from) + 1, at)
  const dismissedLine = `Dismissed: ${block.dismissed.join(', ')}.`
  if (block.dismissed.length > 0 && prose.endsWith(dismissedLine)) prose = prose.slice(0, -dismissedLine.length).replace(/\n$/, '')
  // An answer's line runs to the next answer's; its images' lines end it.
  const starts = answerStarts(prose, block.answered)
  const parts = block.answered.map((answer, i) => {
    const start = starts[i] ?? -1
    const next = starts.slice(i + 1).find((later) => later >= 0)
    let line = start < 0 ? '' : prose.slice(start, next === undefined ? prose.length : next - 1)
    const said = block.isShort === true ? saidIn(line) : undefined
    for (const image of [...answer.images].reverse()) {
      const imageLine = `\n[Image source: ${image}]`
      if (line.endsWith(imageLine)) line = line.slice(0, -imageLine.length)
    }
    const labels = said !== undefined ? said.labels : answer.picks.length === 0 ? '' : (labelsOf(line, answer) ?? answer.picks.map((place) => `option ${place}`).join(', '))
    const count = said?.images ?? answer.images.length
    return {
      id: answer.id,
      question: start < 0 ? undefined : questionOf(line),
      labels: oneLine(labels),
      note: Array.from(oneLine(said?.text ?? answer.text)),
      isCut: said?.isCut ?? answer.textCut === true,
      images: count === 0 ? '' : `${count} image${count === 1 ? '' : 's'}`,
    }
  })
  const lineOf = (part: (typeof parts)[number], cut: number) => {
    const note = part.note.length > cut || (part.isCut && part.note.length > 0) ? `${part.note.slice(0, cut).join('')}…` : part.note.join('')
    const said = [part.labels, note].filter((piece) => piece !== '').join(' — ')
    const body = said === '' ? part.images : part.images === '' ? said : `${said} (${part.images})`
    const who = part.question === undefined ? part.id : `"${part.question}"`
    return body === '' ? `${who} answered` : `${who} → ${body}`
  }
  const dismissed = block.dismissed.length > 0 ? [`${block.dismissed.join(', ')} · Dismissed`] : []
  for (const cut of NOTE_CUTS) {
    const all = [...parts.map((part) => lineOf(part, cut)), ...dismissed].join('\n')
    if (all.length <= PROMPT_DRAWN_MAX) return all === '' ? undefined : all
  }
  // Too many to draw whole even so: the answers that fit, and how many more there are.
  const kept: string[] = []
  let size = dismissed.join('').length + MORE_ROOM
  for (const part of parts) {
    const line = lineOf(part, NOTE_CUTS[NOTE_CUTS.length - 1] as number)
    if (size + line.length + 1 > PROMPT_DRAWN_MAX) break
    kept.push(line)
    size += line.length + 1
  }
  return [...kept, `… and ${parts.length - kept.length} more answers`, ...dismissed].join('\n')
}

/** The props of a prompt row that say what it is. */
export type PromptRowProps = {
  /** Where it came from; for a plugin's prompt, which plugin (`name`), and whether it sent the person's own words (`asUser`). */
  origin?: Pick<PromptOrigin, 'kind'> & { name?: string; asUser?: true }
  /** What the row shows; a delivery's text opens with its sender's frame. */
  text?: string
  /** Present when someone other than the person sent it: an agent, a teammate, another session, a channel. */
  from?: { name: string }
  /** Present on a notification row: the background task it reports on, an agent's run among them. */
  task?: { id?: string; toolUseId?: string; status?: string }
}

/**
 * A delegated piece of work that ended without its result, which the report
 * shows whoever writes of it: the model is told, but nothing makes it tell
 * the person, and a fold hides it. `title` is the row's line, `reason` what
 * the notice said of why; `isUnknown` where it may still have run.
 */
export type Failure = { title: string; reason?: string; isUnknown?: true }

/**
 * How the engine's notice of a subagent, a workflow or a remote agent opens
 * (`Agent "…" failed: …`, `Background agent "…" didn't finish before the
 * previous session ended`); a shell's opens `Background command "…"`, a
 * monitor's `Monitor`. The words, not only the spawn's id, say whose notice
 * it is: the view knows a spawn only from its row's drawing, which a reload
 * of the plugin, a resume or a fullscreen window that never reached the row
 * leaves out.
 */
const AGENT_NOTICE = /^(?:Background agent|Agent|Dynamic workflow|Workflow|Remote agent) "/
const LOST_AT_EXIT = /didn't finish before the previous session ended/
/** A notice's line split at its first `: ` after the quoted name: what ended, and why. */
const NOTICE_REASON = /^([^"]*"[^\n]*?" [^:]*?): ([\s\S]+)$/

/**
 * sminos' outcome of a `SpawnThread` it could not start, or cannot say it
 * started (`outcome_text` in sminos_agent_threads.py): the whole body of a
 * sminos delivery, under its frame.
 */
const SPAWN_REFUSED = /^sminos: the thread "([^"\n]*)" you asked for with SpawnThread was not started: ([^\n]*?)\s*\[sminos: thread request [^\]\n]+\]\s*$/
const SPAWN_UNKNOWN = /^sminos: whether the thread "([^"\n]*)" you asked for with SpawnThread started is not known: ([^\n]*?)\s*\[sminos: thread request [^\]\n]+\]\s*$/
/** The framing the engine keeps a plugin's prompt in, before the text the plugin sent. */
const PLUGIN_FRAME = /^The sminos plugin sent a message:\s*/
/**
 * sminos' frame on a message addressed to this session alone, as
 * `compose_chat_frame` and the direct send write it: the sender's alias, then
 * any label saying whose session sent it (`sender_labels`: `, owned by …`,
 * ` (owners unverified)` and the like). A broadcast (`→ @all`) is no reply
 * to this session's own request.
 */
const ADDRESSED_FRAMES = [/^\[sminos chat [^\n]* from (.+?) → @you(?: \| unread \d+)?\]$/, /^\[sminos message from (.+?) id=[0-9a-f]{8}\]$/]
const SENDER_LABEL = /(?:, owned by .*| \((?:owners unverified|unverified, legacy|unverified|signed by a revoked key)\))$/

/** Who sminos' frame names as the sender of a message addressed to this session alone, its labels left out. */
function addressedSender(line: string): string | undefined {
  for (const frame of ADDRESSED_FRAMES) {
    const sender = frame.exec(line)?.[1]
    if (sender !== undefined) return sender.replace(SENDER_LABEL, '')
  }
  return undefined
}

/** A notification's summary: its `<summary>` where the text is the engine's notice (a kept row's), else the text (a drawn row's). */
export function noticeSummary(text: string): string {
  const summary = /^\s*<task-notification>[\s\S]*?<summary>([\s\S]*?)<\/summary>/.exec(text)?.[1]
  return (summary ?? text).trim()
}

/**
 * The failure a prompt row reports, if it reports one: a subagent's,
 * workflow's or remote agent's notice that it failed or was lost when the
 * session before ended, known by its spawn's id (`spawns`) or by its words;
 * or sminos' word that a thread asked for was not started, or may not have
 * been. A background command's failure, and work someone stopped, are the
 * model's business and stay working record.
 */
export function failureOf(props: PromptRowProps, spawns: ReadonlySet<string> = new Set()): Failure | undefined {
  const { task } = props
  const text = props.text ?? ''
  if (task !== undefined) {
    const summary = noticeSummary(text)
    const isAgent = (task.toolUseId !== undefined && spawns.has(task.toolUseId)) || AGENT_NOTICE.test(summary)
    if (!isAgent || (task.status !== 'failed' && !LOST_AT_EXIT.test(summary))) return undefined
    const split = NOTICE_REASON.exec(summary)
    if (split !== null) return { title: split[1]!.trim(), reason: split[2]!.trim() }
    return { title: summary === '' ? 'A background agent failed' : summary }
  }
  if (props.origin?.kind !== undefined && TYPED.has(props.origin.kind)) return undefined
  // Only sminos' own delivery of the outcome: a frame addressed to this session alone, from a sender other than the
  // person (sminos sends it under the requester's own alias), the outcome its whole body.
  const framed = text.replace(PLUGIN_FRAME, '')
  const newline = framed.indexOf('\n')
  const sender = newline < 0 ? undefined : addressedSender(framed.slice(0, newline))
  if (sender === undefined || sender === 'human') return undefined
  // A subagent's outcome sminos could not hand it comes to the main loop under its label (`agent_label`), then the outcome.
  const body = framed.slice(newline + 1).trim().replace(/^\[sminos: this message is for your subagent [^\n]*\]\n/, '')
  const refused = SPAWN_REFUSED.exec(body)
  if (refused !== null) return { title: `Thread "${refused[1]}" was not started`, reason: refused[2]!.trim() }
  const unknown = SPAWN_UNKNOWN.exec(body)
  if (unknown !== null) return { title: `Thread "${unknown[1]}" may not have started`, reason: unknown[2]!.trim(), isUnknown: true }
  return undefined
}

/**
 * The person's own words stay visible. Messages delivered by agents and
 * background notifications belong to the working record, except a failure
 * of delegated work (`failureOf`): a subagent's or workflow's, whose spawn
 * stays in the report, so its failure does too, and a thread sminos could
 * not start. A sminos
 * delivery is read by its frame: the person's, sent from elsewhere, stays,
 * and another session's is working record, though the bridge submits both as
 * the person's words. The ask mod's delivery of an async answer stays too.
 * The question sheet's envelope at an idle prompt is mixed: the person reads
 * their answers (`sheetAnswerLine`), and the envelope opens the run of
 * working record after it.
 */
export function promptRow(props: PromptRowProps, spawns: ReadonlySet<string> = new Set()): RowKind {
  const { task } = props
  if (failureOf(props, spawns) !== undefined) {
    return 'marked'
  }
  if (props.from !== undefined || task !== undefined) {
    return 'record'
  }
  const kind = props.origin?.kind
  if (kind === 'plugin' && props.origin?.name === SHEET_PLUGIN && props.origin.asUser !== true && sheetAnswerLine(props.text ?? '') !== undefined) {
    return 'mixed'
  }
  if (ASK_DELIVERY.test(props.text ?? '')) {
    return 'user'
  }
  const sender = kind !== undefined && TYPED.has(kind) ? undefined : deliverySender(props.text ?? '')
  if (sender !== undefined) {
    return sender === 'human' ? 'user' : 'record'
  }
  // A plugin that submits the person's own words says so (`asUser`): sminos's bridge sends what the person wrote at a
  // desk's or MAWS's composer unframed. Its wake opens with its own line and is the run's.
  if (kind === 'plugin' && props.origin?.asUser === true && (props.text ?? '').split('\n', 1)[0] !== BRIDGE_WAKE_LINE) {
    return 'user'
  }
  return kind !== undefined && DELIVERED.has(kind) ? 'record' : 'user'
}

/**
 * The first row of the run of working record `id` belongs to: walking back
 * over the rows that are working record too and stopping at a prompt or at
 * a message that carries marks. A mixed message, marks with unmarked text
 * beside them, is where the run after it starts: its own record and the run
 * open and close as one, under its one button, so two things the person
 * reads have one `› working record` between them and not two. A run of
 * unmarked messages draws as one button rather than one button each, so the
 * report reads as a report; this names the row that draws it, and the rest
 * of the run draw nothing.
 */
export function runStart(
  order: readonly string[],
  rowOf: ReadonlyMap<string, RowKind>,
  id: string,
): string {
  let at = order.indexOf(id)
  if (at < 0 || rowOf.get(id) === 'mixed') {
    return id
  }
  while (at > 0 && rowOf.get(order[at - 1] as string) === 'record') {
    at -= 1
  }
  if (at > 0 && rowOf.get(order[at - 1] as string) === 'mixed') {
    at -= 1
  }
  return order[at] as string
}

/** Whether a row stands in a run of working record: as record, or as the mixed message that opens one. */
const inRun = (kind: RowKind | undefined) => kind === 'record' || kind === 'mixed'

/**
 * The last message of the run of working record `id` belongs to: walking
 * forward over the rows that are working record too. This is the row that
 * draws the run's `‹ fold to report`, under itself, where the person is
 * when they finish reading; as the run grows, the button moves down with it.
 */
export function runEnd(
  order: readonly string[],
  rowOf: ReadonlyMap<string, RowKind>,
  id: string,
): string {
  let at = order.indexOf(id)
  if (at < 0) {
    return id
  }
  while (at < order.length - 1 && rowOf.get(order[at + 1] as string) === 'record') {
    at += 1
  }
  return order[at] as string
}

/**
 * A span's body is drawn as its own `Markdown`, on every surface. A render
 * answer to a remote surface carries one props, so of several blocks handed
 * back beneath the hook only the first can draw there: Claude Desktop
 * portals its native row into the first `engine` node and draws nothing at
 * the rest, which left every span after the first label-only (2026-10-03).
 * The terminal drew the engine's block until 2026-10-14, but that block
 * carries the engine's row margin, a blank line between the label and the
 * body. `Markdown.text` took at most 10000 characters and takes no control
 * character but tab and newline.
 */
const MARKDOWN_MAX = 10000

/**
 * A span's text as `Markdown` accepts it: residual escape sequences and
 * control characters out, and cut into blocks under the cap at paragraph
 * breaks (a paragraph over the cap is cut where it must be).
 */
export function markdownBlocks(text: string): string[] {
  const clean = text.replace(/\u001b\[[0-9;]*m/g, '').replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, '')
  const blocks: string[] = []
  let current = ''
  const push = (block: string) => {
    if (block !== '') {
      blocks.push(block)
    }
  }
  for (const paragraph of clean.split(/\n{2,}/)) {
    const joined = current === '' ? paragraph : `${current}\n\n${paragraph}`
    if (Array.from(joined).length <= MARKDOWN_MAX) {
      current = joined
      continue
    }
    push(current)
    let rest = Array.from(paragraph)
    while (rest.length > MARKDOWN_MAX) {
      push(rest.slice(0, MARKDOWN_MAX).join(''))
      rest = rest.slice(MARKDOWN_MAX)
    }
    current = rest.join('')
  }
  push(current)
  return blocks
}

/**
 * A link to a local file, as the human's CLAUDE.md asks it written:
 * `[name](/absolute/path)`, a line as GitHub writes one on the end of the
 * target (`#L42`, `#L42-L60`). On the terminal the view draws it as an
 * explicit `file:` link behind a file icon and answers a plain click on it
 * (`ui.press` below), opening VS Code at the line; a cmd click stays the
 * terminal's, which hands the `file:` URL to the file's default app. A link
 * with any part in code, an escaped opener, or an href the engine would refuse
 * (`pressableLinks` entries past 2048 characters refuse the whole row) stays
 * as written. The target takes one level of parentheses (`app/(auth)/page.tsx`).
 * An image's `!` is dropped: the picture draws under the block (images.tsx).
 */
const FILE_LINK = /(?<!\\)!?\[([^[\]\n]*)\]\(((?:\/|file:\/\/\/)(?:[^()\s]|\([^()\s]*\))*)\)/g
const HREF_MAX = 2048
/** nf-cod-file, VS Code's own file glyph, from the terminal's Nerd Font. */
const FILE_ICON = ''
const LINKS = 'to-human-links:'

/** A block with its file links drawn as the view answers them, and their targets as drawn. */
export function fileLinks(block: string): { text: string; targets: string[] } {
  const inCode = insideCode(codeRegions(block))
  const targets: string[] = []
  const text = block.replace(FILE_LINK, (link, name: string, target: string, offset: number) => {
    if (inCode(offset) || inCode(offset + link.length - 1)) return link
    const href = target.startsWith('/') ? `file://${target.replace(/[^\x21-\x7e]/gu, encodeURIComponent)}` : target
    if (href.length > HREF_MAX) return link
    targets.push(href)
    return `[${FILE_ICON} ${name}](${href})`
  })
  return { text, targets }
}

/** What opens a pressed file link in VS Code: the file, at the line its target names. */
export function editorUrl(href: string): string | undefined {
  const match = /^(?:file:\/\/)?(\/[^?#]*)[^#]*(?:#L(\d+))?/.exec(href)
  if (match === null) return undefined
  return `vscode://file${match[1]}${match[2] === undefined ? '' : `:${match[2]}`}`
}

const STYLE: Record<Kind, { label: string; color: string }> = {
  message: { label: 'message', color: 'claude' },
}

const TOGGLE = 'to-human-toggle'
const MODE = 'to-human-mode'

/** What the view's controls lead with, as the engine's rows that unfold do (`› Message from …`). */
const UNFOLD = '›' as const
const FOLD = '‹' as const

/**
 * A control of the view drawn as the engine draws a row that unfolds: dim
 * text that the pointer brightens anywhere on its row, where a Button alone
 * is a bracketed label the pointer inverts. A Button's `hover` applies only
 * inside a keyed Box, which is the row; the Button's own key is the press's
 * address, its `label` what names it. The mark of which way it goes stands
 * before the label, or after it (`isMarkLast`) where a caption leads, as on
 * the band. `children` stand before it on the row (a bullet, a caption).
 */
function control<E extends RenderInput>(
  $: EngineInterface,
  e: E,
  { key, label, mark, isMarkLast = false, onPress, children = null }: {
    key: string
    label: string
    mark: typeof UNFOLD | typeof FOLD
    isMarkLast?: boolean
    onPress: () => void
    children?: RenderElement | null
  },
): RenderElement {
  const { Box, Button } = $.ui.resolve(e)
  return (
    <Box key={`${key}-row`}>
      {children}
      <Button key={key} label={label} plain dimColor hover={{ inverse: false, dimColor: false }} onPress={onPress}>
        {isMarkLast ? `${label} ${mark}` : `${mark} ${label}`}
      </Button>
    </Box>
  )
}

export const isSpawn = (tool: string) => tool === 'Agent' || tool === 'Workflow'

/**
 * Questions (the built-in's and the ask mod's), agent spawns and the message
 * tool's messages stay in the report; other messaging (an agent's
 * `SendMessage`) is working record.
 */
export const isRead = (tool: string) => tool === 'AskUserQuestion' || ASK_TOOLS.includes(tool) || isSpawn(tool) || tool === MESSAGE_TOOL

/**
 * Whether an appended row is an API error: one the engine writes in place of
 * a response, naming `<synthetic>` as its model (observed on 2.1.306), as it
 * does for no response at all (`No response requested.`), which is no error
 * and which the transcript does not flag as one. Whether the turn ends on it
 * (retries spent, the context limit) or goes on after it (a connection lost
 * mid-response), the model never writes the person about it, so the row
 * stays in the report.
 */
export function isApiError(origin: SessionAppendInput['origin'], message: { content: readonly ApiContentBlock[] }): boolean {
  if (origin.kind !== 'model' || !('model' in origin) || origin.model !== '<synthetic>') return false
  const text = message.content.map((block) => (block.type === 'text' ? block.text : '')).join('').trim()
  return text !== '' && text !== 'No response requested.'
}

/** A message tool call that sent nothing: refused, errored, or cut by an abort. */
const isUnsent = (props: { tool: string; isErrored: boolean; isInterrupted?: boolean }) =>
  props.tool === MESSAGE_TOOL && (props.isErrored || props.isInterrupted === true)

/** A row's `onScreen`: the units of it the window shows, `null` while it is out of the window. */
type Shown = { first: number; last: number; of: number } | null

/**
 * Whether a fold of the run that starts at a row can pull the view down: the
 * row is out of the window, or its top is (it shows from a unit past its
 * first). Where no `onScreen` was said (a surface that holds no row, the main
 * screen), nothing is held, so nothing can.
 */
export const isTopOut = (shown: Shown | undefined) => shown === null || (shown !== undefined && shown.first > 0)

/**
 * Expanding hundreds of zero-height rows at once leaves the fullscreen
 * terminal holding their expanded heights above the window. On switching
 * back it then shows a nearly empty report, releasing the heights a few
 * rows per frame. At the foot, leave the *interiors* of older folds at
 * zero until the person looks back. The run heads still draw, and the
 * snapshot cannot swallow new work or a run the person already opened.
 *
 * Reserve the entire surface in nonempty rows, counting just one line
 * per row even where the engine draws several. Never scroll to simulate
 * this: even revealing the last row stops following new output.
 */
function olderInteriors(view: View, rows: number): Set<string> {
  const older = new Set<string>()
  let limit = view.order.length
  while (limit > 0 && rows > 0) {
    if (view.nonempty.has(view.order[--limit]!)) rows--
  }
  let head: string | undefined
  for (let i = 0; i < limit; i++) {
    const id = view.order[i]!
    const kind = view.rowOf.get(id)
    if (kind === 'record' && head !== undefined) {
      if (!view.unfolded.has(head)) older.add(id)
    } else {
      head = inRun(kind) ? id : undefined
    }
  }
  return older
}

/**
 * Keep the newest message whose end the person could see. Collapsing
 * from inside a long run, keep its closing message instead (or its own
 * button when there's none); otherwise the window can stay mostly empty
 * where the run was.
 */
function switchAnchor(view: View, collapsing: boolean): string | undefined {
  const { order, rowOf, shown } = view
  const message = order.findLast((id) => {
    const part = shown.get(id)
    return rowOf.get(id) === 'marked' && part != null && part.last === part.of - 1
  })
  if (message !== undefined || !collapsing) return message
  const record = order.findLast((id) => rowOf.get(id) === 'record' && shown.get(id) != null)
  if (record === undefined) return undefined
  const head = runStart(order, rowOf, record)
  if (view.unfolded.has(head)) return undefined
  const after = order[order.indexOf(runEnd(order, rowOf, record)) + 1]
  if (after !== undefined && rowOf.get(after) === 'marked') return after
  return view.requestIds.get(head) ?? head
}

/** A scroll, a larger window, ctrl+o and /export need more than the tail. */
function revealHistory($: EngineInterface, view: View) {
  if (view.deferred.size === 0) return
  view.deferred.clear()
  $.ui.invalidate('ui.render')
}

/** Notes where a row stood in the window as it drew (`View.shown`). */
function note($: EngineInterface, view: View, id: string, e: { viewport?: { rows: number }; props: { onScreen?: Shown; isExpanded?: boolean } }, nonempty: boolean) {
  const { props } = e
  if (nonempty) view.nonempty.add(id)
  else view.nonempty.delete(id)
  // A height-only resize need not redraw the band. Rows crossing the
  // edge report the new size. Visibility alone is not a scroll: a tool
  // can briefly enter the window while the tail itself is expanding.
  if (props.isExpanded || (e.viewport?.rows ?? 0) > view.footRows) revealHistory($, view)
  if (props.onScreen !== undefined) {
    view.shown.set(id, props.onScreen)
  }
}

/**
 * What the view keeps between draws: the rows unfolded by a button (a marked
 * message by its own, a run of working record by the one button that stands
 * for it, keyed by the row the run starts at), and the rows drawn so far, in
 * the transcript's order, with what each one is.
 *
 * The order rows first draw in is not the transcript's: the fullscreen
 * transcript lays out only the rows near its window, a resumed session's
 * newest first, and a row that arrived while the human was scrolled away
 * draws once they scroll to it. So each row's place is read from the
 * transcript file when the module starts and when a session is resumed, and
 * taken from each append after; a row that draws before its place is known
 * stands after every row appended by then.
 */
export type View = {
  unfolded: Set<string>
  order: string[]
  rowOf: Map<string, RowKind>
  /** Each row's place in the transcript, by its id (a tool row's is its call's `tool_use_id`). */
  place: Map<string, number>
  /** The place a row took when it drew before its own was known. */
  guess: Map<string, number>
  /** The rows appended since the module loaded, each placed past the file's. */
  appended: number
  /** The `requestId` the engine draws a row under, where the view knows it by another id (a group, by its first call's). */
  requestIds: Map<string, string>
  /** The id each drawn row a later drawing took over stood under, to the id that took it (`adopt`). */
  heldBy: Map<string, string>
  /** The run a press just folded, by its first row, which the press then brings into view if its top is out of the window. */
  folded?: string
  /** Where each row stood in the window when it last drew, as its `onScreen` said; only the fullscreen transcript says. */
  shown: Map<string, Shown>
  /** Main terminal height while following the bottom, zero otherwise. */
  footRows: number
  /** Fold interiors outside the initial fullscreen window (olderInteriors). */
  deferred: Set<string>
  /** Rows known to occupy at least a line in full mode. */
  nonempty: Set<string>
  /** The rows that are an API error, by their ids: kept as they were appended, and read from the transcript file with the places. */
  errors: Set<string>
  /** The rows the engine kept as answered without a request (a hook's own response), read from the transcript file with the places. */
  unrequested: Set<string>
  /** The drawn rows that are not the main conversation's, by their ids, each with whether it has drawn so: no run holds them (`setApart`, `judgeUnkept`). */
  apart: Map<string, boolean>
  /** What each of those that drew drew as (`noteApart`), by its key. */
  drewAs: Map<string, string>
  /** Of those, the ones no loop was seen to keep (`judgeUnkept`): a preview of a queued prompt, an older subagent's row. */
  unkept: Set<string>
  /** The module's start-up read (`started`) while one runs; it settles once it finished or was cut short. */
  reading?: Promise<void>
  /** Settles once the start-up read finished, or the rows stopped waiting for it. */
  start: { promise: Promise<void>; settle: () => void }
  /** The read finished under a dispatch that ran on. */
  isStarted: boolean
  /** Every row the main conversation kept is placed: the transcript's list was read whole (or there was none), so a drawn row with no place is another's. */
  isWhole: boolean
  /** `START_WAIT_MS` ran out before the read finished: the rows draw with what is known. */
  isPastWait: boolean
  /** The timer that ends the rows' wait, set by the first row that waited. */
  deadline?: Timer
  /** Whether the view folds now: a mark has been seen and the whole transcript is not asked for. */
  isFolding: () => boolean
  /**
   * The folded runs whose button read its label from the run beginning
   * inside its stretch (`labelOf`'s last clause), by their first rows, each
   * with the stretch's last row it was read to: a row that moves that end
   * asks for the button again (`see`).
   */
  endOf: Map<string, string>
}

export const newView = (isFolding: () => boolean): View => {
  let settle = () => {}
  const promise = new Promise<void>((resolve) => (settle = resolve))
  return {
    unfolded: new Set(),
    order: [],
    rowOf: new Map(),
    place: new Map(),
    guess: new Map(),
    appended: 0,
    requestIds: new Map(),
    heldBy: new Map(),
    shown: new Map(),
    footRows: 0,
    deferred: new Set(),
    nonempty: new Set(),
    errors: new Set(),
    unrequested: new Set(),
    apart: new Map(),
    drewAs: new Map(),
    unkept: new Set(),
    start: { promise, settle },
    isStarted: false,
    isWhole: false,
    isPastWait: false,
    isFolding,
    endOf: new Map(),
  }
}

/** A group of calls is known by its first call's id, which is where it stands. */
const GROUP = 'group:'
/** A collapsed group's engine requestId prefix (`collapsed-<first row uuid>`), stripped when the group holds no calls. */
const COLLAPSED = 'collapsed-'
const groupKey = (requestId: string) => (requestId.startsWith(COLLAPSED) ? requestId.slice(COLLAPSED.length) : requestId)
/** A plugin's named row (a relayed message) draws under `row:` and the id it was kept under. */
const ROW = 'row:'
/** Where the rows appended while the session runs are placed: past any line of a file. */
const LIVE = 1e12

/**
 * What a row is known by in every table a kept row's id reads or writes
 * (`place`, `guess`, `apart`, `unkept`, `errors`, `unrequested`): a group by
 * its first call's id, a plugin's named row by the id after `row:`, a kept row
 * by `rowKey`, since the engine can draw it under another form of its id than
 * the one it was kept under. The tables of drawn rows (`rowOf`, `order`,
 * `unfolded`) hold the ids the rows draw under.
 */
export const keyOf = (id: string) => rowKey(id.startsWith(GROUP) ? id.slice(GROUP.length) : id.startsWith(ROW) ? id.slice(ROW.length) : id)

/** Whether a row known by `id` (a kept row's, a call's) has drawn, under whatever id the engine drew it. */
function hasDrawn(view: View, id: string): boolean {
  const key = keyOf(id)
  return view.rowOf.has(id) || view.rowOf.has(GROUP + id) || view.order.some((row) => keyOf(row) === key)
}

/**
 * A client asks a row the transcript holds no record of (a turn's closing
 * line, a notice the client's host made) under `<anchor>~<tag>`, its anchor
 * the nearest row before it that the file holds: the row the ask stands
 * right after. Undefined for any other id.
 */
export function anchorOf(id: string): string | undefined {
  const at = id.indexOf('~')
  return at > 0 ? id.slice(0, at) : undefined
}

/**
 * How far past its anchor's place an anchored ask stands: before whatever
 * followed the anchor, the next row of the file (a step of 1) or the next
 * call of a row appended live (a step of 1/1000, `placeAll`).
 */
const PAST_ANCHOR = 1 / 2000

/**
 * A row's place, where it is known: its own (`View.place`), or for an
 * anchored ask (`anchorOf`) its anchor's and a little past it. A place only
 * guessed is none.
 */
export function placeAt(view: View, id: string): number | undefined {
  const anchor = anchorOf(id)
  if (anchor === undefined) return view.place.get(keyOf(id))
  const at = view.place.get(keyOf(anchor))
  return at === undefined ? undefined : at + PAST_ANCHOR
}

/** Whether a drawn row is an ask anchored at the row `id`, whose place follows that row's. */
const isAnchoredAt = (view: View, id: string) => view.order.some((row) => anchorOf(row) !== undefined && keyOf(anchorOf(row) as string) === keyOf(id))

function placeOf(view: View, id: string): number {
  return placeAt(view, id) ?? view.guess.get(keyOf(id)) ?? Infinity
}

/**
 * The index `id` takes in `order`: after every drawn row placed at or before
 * it, but before any block of its own kept row with a larger index. Rows of
 * one place stand as they drew, except the blocks of one kept row, which
 * stand in block order among themselves: rows of other kept rows share a
 * place only while it is a guess, where the order they drew in is all there is.
 */
function slotOf(view: View, id: string): number {
  const at = placeOf(view, id)
  let low = 0
  let high = view.order.length
  while (low < high) {
    const middle = (low + high) >> 1
    if (placeOf(view, view.order[middle] as string) <= at) {
      low = middle + 1
    } else {
      high = middle
    }
  }
  const [key, block] = [keyOf(id), blockOf(id)]
  let slot = low
  for (let i = low - 1; i >= 0 && placeOf(view, view.order[i] as string) === at; i -= 1) {
    const row = view.order[i] as string
    if (keyOf(row) === key && blockOf(row) > block) {
      slot = i
    }
  }
  return slot
}

/** Sorts the drawn rows by their places as `slotOf` places one, now that more are known; whether any moved. */
export function reorder(view: View): boolean {
  const sorted = view.order
    .map((id, i) => ({ id, i, at: placeOf(view, id) }))
    .sort((a, b) => (a.at === b.at ? a.i - b.i : a.at < b.at ? -1 : 1))
    .map(({ id }) => id)
  // Within each stretch of one place, each kept row's blocks in block order across the slots they hold.
  for (let start = 0; start < sorted.length; ) {
    const at = placeOf(view, sorted[start] as string)
    let end = start
    while (end < sorted.length && placeOf(view, sorted[end] as string) === at) end += 1
    const slotsOf = new Map<string, number[]>()
    for (let i = start; i < end; i += 1) {
      const key = keyOf(sorted[i] as string)
      slotsOf.set(key, [...(slotsOf.get(key) ?? []), i])
    }
    for (const slots of slotsOf.values()) {
      const rows = slots.map((i) => sorted[i] as string).sort((a, b) => blockOf(a) - blockOf(b))
      slots.forEach((i, n) => (sorted[i] = rows[n] as string))
    }
    start = end
  }
  if (sorted.every((id, i) => id === view.order[i])) {
    return false
  }
  view.order.splice(0, view.order.length, ...sorted)
  return true
}

/**
 * Places `ids` as the main conversation's, in the order given, from `at` by
 * `step`, each one whose place is not known yet. A row placed so is no other
 * loop's, whatever set it apart before (a person's prompt can draw before
 * its row is kept, and is judged unkept meanwhile): whether one of those had
 * drawn apart, which it now draws in the main order once asked for again.
 */
export function placeAll(view: View, ids: readonly string[], at = 0, step = 1): boolean {
  let isRevoked = false
  ids.forEach((id, i) => {
    const key = keyOf(id)
    if (!view.place.has(key)) {
      view.place.set(key, at + i * step)
    }
    isRevoked = view.apart.get(key) === true || isRevoked
    view.apart.delete(key)
    view.unkept.delete(key)
  })
  return isRevoked
}

/**
 * What a transcript search lists: each row's id, a tool call's id where its
 * call is written in standard key order, and the flags the engine writes on an
 * API error's row (786 of 786 on this machine, 2026-10-21) and on a response a
 * hook answered without a request (2.1.312). Matches carry their transcript
 * line number (`-n`) so `placesIn` and `flaggedIn` merge tokens per JSONL row.
 */
const PLACES = '"uuid":"[^"]+"|"type":"tool_use","id":"[^"]+"|"isApiErrorMessage":true|"answeredWithoutRequest":true'

/**
 * Lines holding a `tool_use` block whose `"id"` does not immediately follow
 * `"type":"tool_use"` (e.g. gateway serializers with arbitrary JSON key order).
 * Only those lines are scanned by `EXTRACT_TOOL_USES`, keeping standard Claude
 * transcripts at full rg speed with zero extra parsing.
 */
const REORDERED_TOOL_USE =
  '"type"[[:space:]]+:[[:space:]]*"tool_use"|' +
  '"type":[[:space:]]+"tool_use"|' +
  '"type":"tool_use"[[:space:]]|' +
  '"type":"tool_use"\\}|' +
  '"type":"tool_use",[[:space:]]|' +
  '"type":"tool_use","[^i]|' +
  '"type":"tool_use","i[^d]|' +
  '"type":"tool_use","id[^"]|' +
  '"type":"tool_use","id"[[:space:]]|' +
  '"type":"tool_use","id":[[:space:]]'

/**
 * Linear-time O(N) POSIX awk scanner over `<line>:<json>` rows matching
 * `REORDERED_TOOL_USE`: splits on `"` once per line, resolves escaped quotes
 * via trailing backslash parity, strips non-structural characters outside
 * strings, and tracks JSON object nesting depth so only actual `tool_use`
 * blocks inside `message.content` (depth 3) emit `<line>:tool_use:<id>`,
 * ignoring enclosing `message.id` (depth 2) and nested `input.id` (depth 4+).
 */
const EXTRACT_TOOL_USES = String.raw`{
  sep = index($0, ":")
  if (sep == 0) next
  ln = substr($0, 1, sep - 1)
  n = split(substr($0, sep + 1), p, "\"")
  d = 0; in_str = 0; str = ""; has = 0; keep = 0
  for (i = 1; i <= n; i++) {
    seg = p[i]
    if (!in_str) {
      if (d >= 4) {
        gsub(/[^{}]+/, "", seg)
      } else {
        gsub(/[^{}[\]:]*[^ \t\r\n{}[\]:][^{}[\]:]*/, ",", seg)
        gsub(/[ \t\r\n]+/, "", seg)
      }
      m = split(seg, ch, "")
      for (j = 1; j <= m; j++) {
        c = ch[j]
        if (c == "{") { k[d] = ""; v[d] = 0; d++; tu[d] = 0; id[d] = ""; k[d] = ""; v[d] = 0 }
        else if (c == "}") {
          if (d == 3 && tu[d] && id[d] != "") printf "%s:tool_use:%s\n", ln, id[d]
          if (d > 0) d--
        } else if (c == "[" || c == "]" || c == ",") { k[d] = ""; v[d] = 0 }
        else if (c == ":") { v[d] = 1 }
      }
      if (i < n) {
        in_str = 1; str = ""; has = 0
        keep = (d == 3 && (!v[3] || k[3] == "type" || k[3] == "id"))
      }
    } else {
      bs = 0; l = length(seg)
      while (l - bs > 0 && substr(seg, l - bs, 1) == "\\") bs++
      if (keep) { str = (has ? str "\"" seg : seg); has = 1 }
      if (bs % 2 == 0) {
        in_str = 0
        if (d == 3) {
          if (v[3]) {
            if (k[3] == "type" && str == "tool_use") tu[3] = 1
            else if (k[3] == "id") id[3] = str
            k[3] = ""; v[3] = 0
          } else { k[3] = str }
        }
        str = ""; has = 0; keep = 0
      }
    }
  }
}`

/**
 * The search of the file `$1` for `$2` (fast pass) plus `$3` piped to awk `$4`
 * for reordered/spaced `tool_use` blocks, each match on a line of its own with
 * its transcript line number (`<line>:<match>`), exiting 0 when one was found,
 * 1 when none was, and >1 when either search pass or `awk` fails: by rg where
 * the machine has it, else by grep. A long session's transcript runs to
 * hundreds of MB, where macOS's grep takes seconds (437 MB: 8.6 s; rg, 0.7 s).
 */
const SEARCH =
  'pass2() { prog=$1; shift; { rc2=$( ( ("$@"; echo $? >&3) | LC_ALL=C awk "$prog" >&4 ) 3>&1 ); awk_rc=$?; } 4>&1; ' +
  'if [ "${rc2:-2}" -gt 1 ] || [ "$awk_rc" -ne 0 ]; then return 2; fi; return "$rc2"; }; ' +
  'search() { ' +
  'if command -v rg >/dev/null 2>&1; then ' +
  'rg --no-config -a -o -n --no-filename -e "$2" -- "$1"; rc=$?; [ "$rc" -gt 1 ] && return "$rc"; ' +
  'pass2 "$4" rg --no-config -a -n --no-filename -e "$3" -- "$1"; rc2=$?; ' +
  'else ' +
  'grep -o -n -E -e "$2" -- "$1"; rc=$?; [ "$rc" -gt 1 ] && return "$rc"; ' +
  'pass2 "$4" grep -n -E -e "$3" -- "$1"; rc2=$?; ' +
  'fi; ' +
  '[ "$rc2" -gt 1 ] && return "$rc2"; ' +
  '{ [ "$rc" -eq 0 ] || [ "$rc2" -eq 0 ]; } && return 0; return 1; }'

/**
 * The search that lists a transcript's rows in its order (`PLACES`) into the
 * file `list`: a run's output stops at 4 MiB and a long session's list runs
 * past it, so `readList` makes the file and reads it back.
 */
export function placeArgs(path: string, list: string): string[] {
  return ['sh', '-c', `${SEARCH}; ( search "$1" "$2" "$3" "$4" ) > "$5"`, 'sh', path, PLACES, REORDERED_TOOL_USE, EXTRACT_TOOL_USES, list]
}

/**
 * The same search over the session's own transcript, found by its id under
 * the configuration's `projects/` (the engine names the file after the
 * session): what a module that starts mid-session reads, with no path to go
 * by. A session with no file yet (a new one, a fork before its first write)
 * lists no rows, as a search that finds none.
 */
export function sessionPlaceArgs(sessionId: string, list: string): string[] {
  const script = `${SEARCH}; ( for f in "\${CLAUDE_CONFIG_DIR:-$HOME/.claude}"/projects/*/"$1".jsonl; do [ -f "$f" ] && { search "$f" "$2" "$3" "$4"; exit $?; }; done; exit 1 ) > "$5"`
  return ['sh', '-c', script, 'sh', sessionId, PLACES, REORDERED_TOOL_USE, EXTRACT_TOOL_USES, list]
}

/** The run that makes a list's file, printing its path. */
export const LIST_FILE_ARGS = ['sh', '-c', 'mktemp "${TMPDIR:-/tmp}/to-human-places.XXXXXX"']

/** How much of a search's list one run reads back: under the 4 MiB a run's output stops at. */
export const PIECE_BYTES = 3 * 1024 * 1024

/** The run that prints `bytes` bytes of the file `path` from byte `from` (0 the first). */
export function pieceArgs(path: string, from: number, bytes = PIECE_BYTES): string[] {
  return ['sh', '-c', 'tail -c +"$2" -- "$1" | head -c "$3"', 'sh', path, String(from + 1), String(bytes)]
}

/** The UTF-8 length of `text`, in bytes. */
function utf8Length(text: string): number {
  if (/^[\x00-\x7f]*$/.test(text)) return text.length
  let bytes = 0
  for (const char of text) {
    const code = char.codePointAt(0) as number
    bytes += code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4
  }
  return bytes
}

/** How a list is read: a run of `argv`, its exit code and output. */
export type Run = (argv: string[]) => Promise<{ exitCode: number; stdout: string }>

/**
 * A search's whole list and its exit code: the list's file is made first
 * (`LIST_FILE_ARGS`), the search (`placeArgs` for that file) writes it, and it
 * is read back a piece at a time (`pieceArgs`), each piece cut at its last
 * line's end. The file is this read's from its making on, so it goes however
 * the read ends: a search that failed (an exit past 1, which reads nothing
 * back), or a run that rejected (a timeout, an abort). A file that could not
 * be made is a failed search.
 */
export async function readList(run: Run, search: (list: string) => string[], bytes = PIECE_BYTES): Promise<{ exitCode: number; stdout: string }> {
  const made = await run(LIST_FILE_ARGS)
  const path = made.stdout.trim()
  if (made.exitCode !== 0 || path === '') {
    return { exitCode: 2, stdout: '' }
  }
  try {
    const listed = await run(search(path))
    if (listed.exitCode > 1) {
      return { exitCode: listed.exitCode, stdout: '' }
    }
    let text = ''
    for (let from = 0; ;) {
      const piece = await run(pieceArgs(path, from, bytes))
      if (piece.exitCode !== 0) {
        throw new Error(`a piece of the list was not read (exit ${piece.exitCode})`)
      }
      if (utf8Length(piece.stdout) < bytes) {
        return { exitCode: listed.exitCode, stdout: text + piece.stdout }
      }
      const lines = piece.stdout.slice(0, piece.stdout.lastIndexOf('\n') + 1)
      if (lines === '') {
        throw new Error('a line of the list is longer than a piece')
      }
      text += lines
      from += utf8Length(lines)
    }
  } finally {
    await run(['rm', '-f', '--', path]).catch(() => {})
  }
}

const NUMBERED = /^(\d+):(.*)$/
const UUID_TOKEN = /^"uuid":"([^"]+)"$/
const FAST_CALL_TOKEN = /^"type":"tool_use","id":"([^"]+)"$/
const EXACT_CALL_TOKEN = /^tool_use:(.+)$/
const LEGACY_PLACE_TOKEN = /^(?:"uuid"|"type":"tool_use","id"):"([^"]+)"$/

/**
 * The ids `placeArgs`' output names, in the transcript's order. Numbered lines
 * merge pass 1 (`uuid` and standard-order `tool_use` ids) with pass 2 (exact
 * depth-3 `tool_use` ids from reordered lines, which replace pass 1's calls on
 * those lines so block order is exact and nested `input` objects are ignored).
 */
export function placesIn(stdout: string): string[] {
  const byLine = new Map<number, { uuids: string[]; fast: string[]; exact: string[] }>()
  const legacy: string[] = []
  const rowOf = (no: number) => {
    let entry = byLine.get(no)
    if (entry === undefined) {
      entry = { uuids: [], fast: [], exact: [] }
      byLine.set(no, entry)
    }
    return entry
  }
  for (const line of stdout.split('\n')) {
    const numbered = NUMBERED.exec(line)
    if (numbered === null) {
      const id = LEGACY_PLACE_TOKEN.exec(line)?.[1]
      if (id !== undefined) legacy.push(id)
      continue
    }
    const no = Number(numbered[1])
    const token = numbered[2] as string
    const uuid = UUID_TOKEN.exec(token)?.[1]
    if (uuid !== undefined) {
      rowOf(no).uuids.push(uuid)
      continue
    }
    const fast = FAST_CALL_TOKEN.exec(token)?.[1]
    if (fast !== undefined) {
      rowOf(no).fast.push(fast)
      continue
    }
    const exact = EXACT_CALL_TOKEN.exec(token)?.[1]
    if (exact !== undefined) {
      rowOf(no).exact.push(exact)
    }
  }
  if (byLine.size === 0) return legacy
  const ids: string[] = []
  for (const no of [...byLine.keys()].sort((a, b) => a - b)) {
    const { uuids, fast, exact } = byLine.get(no)!
    ids.push(...uuids, ...(exact.length > 0 ? exact : fast))
  }
  if (legacy.length > 0) ids.push(...legacy)
  return ids
}

/** The ids of the rows `placeArgs`' output flags with `flag`. */
function flaggedIn(stdout: string, flag: string): string[] {
  const byLine = new Map<number, { uuid?: string; flagged: boolean }>()
  const legacy: string[] = []
  let row: string | undefined
  for (const line of stdout.split('\n')) {
    const numbered = NUMBERED.exec(line)
    if (numbered === null) {
      if (line === flag) {
        if (row !== undefined) legacy.push(row)
      } else {
        row = UUID_TOKEN.exec(line)?.[1] ?? row
      }
      continue
    }
    const no = Number(numbered[1])
    const token = numbered[2] as string
    let entry = byLine.get(no)
    if (entry === undefined) {
      entry = { flagged: false }
      byLine.set(no, entry)
    }
    if (token === flag) {
      entry.flagged = true
    } else if (entry.uuid === undefined) {
      entry.uuid = UUID_TOKEN.exec(token)?.[1]
    }
  }
  if (byLine.size === 0) return legacy
  const ids: string[] = []
  for (const no of [...byLine.keys()].sort((a, b) => a - b)) {
    const entry = byLine.get(no)!
    if (entry.flagged && entry.uuid !== undefined) ids.push(entry.uuid)
  }
  if (legacy.length > 0) ids.push(...legacy)
  return ids
}

/** The ids of the rows `placeArgs`' output flags as API errors. */
export const errorsIn = (stdout: string) => flaggedIn(stdout, '"isApiErrorMessage":true')

/** The ids of the rows `placeArgs`' output flags as answered without a request. */
export const unrequestedIn = (stdout: string) => flaggedIn(stdout, '"answeredWithoutRequest":true')

/** What a drawn row reads of its run: whether it opens it, whether the run is unfolded, and then whether it ends it. */
function shapeOf(view: View, id: string | undefined): string {
  if (id === undefined || !inRun(view.rowOf.get(id))) {
    return ''
  }
  const start = runStart(view.order, view.rowOf, id)
  const isOpen = view.unfolded.has(start)
  return `${start === id}:${isOpen}:${isOpen && runEnd(view.order, view.rowOf, id) === id}`
}

/**
 * A drawn row is the main conversation's only if the main conversation kept
 * it: its append placed it, or the transcript's list names it. Rows the
 * engine draws under ids nothing keeps stood in the main order where they
 * first drew, after every row appended by then, and shaped its runs from
 * there, where the main view shows nothing (live on 2.1.322):
 * - a prompt the person types while a turn runs draws a preview under a new
 *   id at each redraw, each a prompt of theirs: every one cut the run, a
 *   `› working record` more with nothing between;
 * - a hand-back waiting in the queue draws a preview so too, working record:
 *   right after a row the person reads it took the next run's start, and the
 *   run's button with it, gone once the preview went;
 * - an unfolded run ended at such a preview, its `‹ fold to report` drawn
 *   there and the next button right under it;
 * - a subagent's transcript, opened in the fullscreen view (its agent picked
 *   in the strip under the prompt), draws through these same hooks, with
 *   nothing on the event to say whose row it is.
 *
 * Sets apart rows another loop keeps (a subagent's, by its append's
 * `agentId`); `judgeUnkept` the rest. One already placed as the main
 * conversation's is left there, and one placed so later is the main
 * conversation's again (`placeAll`). Whether any had drawn in the main order,
 * which it leaves.
 */
export function setApart(view: View, ids: readonly string[]): boolean {
  let isMoved = false
  for (const id of ids) {
    const key = keyOf(id)
    if (view.place.has(key) || view.apart.has(key)) {
      continue
    }
    view.apart.set(key, false)
    view.guess.delete(key)
    // Under whatever id the engine drew it.
    for (const row of view.order.filter((drawn) => keyOf(drawn) === key)) {
      view.rowOf.delete(row)
      view.order.splice(view.order.indexOf(row), 1)
      isMoved = true
    }
  }
  return isMoved
}

/**
 * The doors through which the main conversation keeps a row between two of
 * its steps: a tool's result, a delivery, a prompt. Every block of a response
 * is kept, one row each, before any of them, while a response's blocks
 * stream one after another, each drawing before its row is kept.
 */
const STEP_DOORS: ReadonlySet<string> = new Set(['tool-result', 'delivery', 'prompt'])

/**
 * Sets apart the drawn rows the main conversation has not kept, once it
 * reached a step's end (a row kept through a `STEP_DOORS` door, the turn's
 * end), where every row it drew is kept: they are no row of its (see
 * `setApart`). Never while the transcript's list is not whole, where a row
 * with no place can be one of its older rows. Whether any had drawn in the
 * main order, which it leaves.
 */
export function judgeUnkept(view: View, ids: readonly string[] = view.order): boolean {
  if (!view.isWhole) {
    return false
  }
  const unkept = ids.filter((id) => placeAt(view, id) === undefined && !view.apart.has(keyOf(id)))
  for (const id of unkept) {
    const key = keyOf(id)
    view.apart.set(key, true)
    view.unkept.add(key)
    if (view.rowOf.delete(id)) {
      view.order.splice(view.order.indexOf(id), 1)
    }
  }
  return unkept.length > 0
}

/** Notes what a row set apart drew as, for `/to-human-dump`: its component, and its text's start or its tool's name. */
function noteApart(view: View, id: string, component: string, what: string) {
  view.drewAs.set(keyOf(id), `${component}: ${what.slice(0, 60)}`)
}

/** Whether a row is another loop's (`setApart`, `judgeUnkept`), noting that it drew so, and as what: it stands in no run. */
function drawsApart(view: View, id: string, component: string, what: string): boolean {
  const key = keyOf(id)
  if (!view.apart.has(key)) {
    return false
  }
  view.apart.set(key, true)
  noteApart(view, id, component, what)
  return true
}

/**
 * Moves a kept row's block to the id it now draws under, where it drew under
 * another before: the engine draws a row under its own id or a derived one by
 * which list a view renders (the ordinary view drops rows before it derives
 * the ids, the ctrl+o view does not), so switching views can change a row's
 * form, and the stale entry, standing first in its run, took the run's button
 * with it. Its slot, its kind, its run's unfolding and where it stood in the
 * window go to the new id, and a control drawn before under the old one acts
 * on the new (`holderOf`).
 */
function adopt(view: View, requestId: string) {
  const key = rowKey(requestId)
  if (key === requestId || view.rowOf.has(requestId)) {
    return
  }
  const block = blockOf(requestId)
  const old = view.order.find((row) => rowKey(row) === key && blockOf(row) === block)
  if (old === undefined) {
    return
  }
  view.order[view.order.indexOf(old)] = requestId
  view.heldBy.set(old, requestId)
  view.heldBy.delete(requestId)
  view.rowOf.set(requestId, view.rowOf.get(old) as RowKind)
  view.rowOf.delete(old)
  if (view.unfolded.delete(old)) {
    view.unfolded.add(requestId)
  }
  const shown = view.shown.get(old)
  if (shown !== undefined && !view.shown.has(requestId)) {
    view.shown.set(requestId, shown)
  }
  view.shown.delete(old)
  if (view.folded === old) {
    view.folded = requestId
  }
}

/**
 * Makes each call a group now holds that stands in the order as a row of its
 * own one row with the group: a client asks a lone call as `ToolUse`, under
 * the call's id, and its run as `ToolGroup` from the second call on, no
 * longer mounting the lone row, which would otherwise head the run and keep
 * its button. The group takes the earliest such row's slot (unless it already
 * stands in the order) with what that row carried: its run's unfolding, where
 * it stood in the window, the end its label was read to, and the controls
 * drawn under it (`holderOf`); the others leave the order. A call the person
 * reads (a message, a spawn, a question) keeps its own row. Whether any row
 * joined.
 */
export function joinGroup(view: View, id: string, calls: readonly string[]): boolean {
  const keys = new Set(calls.map(keyOf))
  const own = view.order.filter((row) => !row.startsWith(GROUP) && keys.has(keyOf(row)) && view.rowOf.get(row) === 'record')
  if (own.length === 0) {
    return false
  }
  let isPlaced = view.order.includes(id)
  for (const row of own) {
    const at = view.order.indexOf(row)
    if (isPlaced) {
      view.order.splice(at, 1)
    } else {
      view.order[at] = id
      view.rowOf.set(id, 'record')
      isPlaced = true
    }
    view.rowOf.delete(row)
    view.heldBy.set(row, id)
    view.requestIds.delete(row)
    if (view.unfolded.delete(row)) {
      view.unfolded.add(id)
    }
    const shown = view.shown.get(row)
    if (shown !== undefined && !view.shown.has(id)) {
      view.shown.set(id, shown)
    }
    view.shown.delete(row)
    const end = view.endOf.get(row)
    if (end !== undefined && !view.endOf.has(id)) {
      view.endOf.set(id, end)
    }
    view.endOf.delete(row)
    if (view.folded === row) {
      view.folded = id
    }
  }
  return true
}

/** Removes a row that no longer stands in the view's order; whether it stood there. */
function dropRow(view: View, id: string): boolean {
  const was = view.rowOf.delete(id)
  const at = view.order.indexOf(id)
  if (at >= 0) {
    view.order.splice(at, 1)
  }
  view.unfolded.delete(id)
  view.shown.delete(id)
  view.endOf.delete(id)
  view.requestIds.delete(id)
  if (view.folded === id) {
    view.folded = undefined
  }
  return was || at >= 0
}

/**
 * Notes a row as it draws: its place among the rows drawn so far, and what it
 * is. A row that lands beside another, or turns into a kind that ends or joins
 * its run, can change what that neighbour draws (whether it opens its run and
 * draws `› working record`, whether it ends an unfolded one and draws
 * `‹ fold to report`), and the neighbour's drawing is cached as it was: the
 * rows are asked for again. So is a turn's closing line, which reads the row
 * before it, when a row lands among those already drawn while a run is open.
 */
function see($: EngineInterface, view: View, requestId: string, kind: RowKind) {
  adopt(view, requestId)
  const { order, rowOf } = view
  const known = rowOf.get(requestId)
  if (known === kind) {
    return
  }
  const key = keyOf(requestId)
  if (known === undefined && placeAt(view, requestId) === undefined && !view.guess.has(key)) {
    view.guess.set(key, LIVE + view.appended + 0.5)
  }
  const at = known === undefined ? slotOf(view, requestId) : order.indexOf(requestId)
  const neighbours = [order[at - 1], order[known === undefined ? at : at + 1]]
  const shapes = neighbours.map((id) => shapeOf(view, id))
  if (known === undefined) {
    order.splice(at, 0, requestId)
  }
  rowOf.set(requestId, kind)
  const isAmong = known === undefined && at < order.length - 1 && view.unfolded.size > 0
  const start = inRun(kind) ? runStart(order, rowOf, requestId) : undefined
  const read = start === undefined ? undefined : view.endOf.get(start)
  const isEndMoved = read !== undefined && read !== runEnd(order, rowOf, start as string)
  if (view.isFolding() && (isAmong || isEndMoved || neighbours.some((id, i) => shapeOf(view, id) !== shapes[i]))) {
    $.ui.invalidate('ui.render')
  }
}

/**
 * The id a drawn row stands under now, for an id a control or a stored value
 * took when it was drawn: the row may since draw under the other form of its
 * id (`adopt`), and a drawing cached before still holds the old one.
 */
function holderOf(view: View, id: string): string {
  for (let held = view.heldBy.get(id); held !== undefined; held = view.heldBy.get(id)) {
    id = held
  }
  return id
}

/**
 * Whether a turn's line that takes the slot `at` in the drawn rows' order
 * stands beside an unfolded run of its turn: the run it stands in (that of
 * the row before it), or one that begins at or after it and before the next
 * row of the person's. The turn is read forward from the line, so the
 * contract with a client is that the line stands at the head of its turn's
 * work: its anchor is the row that opens the turn (the prompt, or the last
 * row before the turn's first). A line anchored after its turn's rows reads
 * the rows that follow it, which are the next turn's.
 */
function isTurnOpen(view: View, at: number): boolean {
  const { order, rowOf, unfolded } = view
  const prior = order[at - 1]
  if (prior !== undefined && inRun(rowOf.get(prior)) && unfolded.has(runStart(order, rowOf, prior))) {
    return true
  }
  for (let i = at; i < order.length && rowOf.get(order[i] as string) !== 'user'; i += 1) {
    const id = order[i] as string
    if (inRun(rowOf.get(id)) && runStart(order, rowOf, id) === id && unfolded.has(id)) {
      return true
    }
  }
  return false
}

/** Unfolds the run or message `id` stands for, or folds it, noting the fold for the press's hook. */
function toggle(view: View, drawn: string) {
  const id = holderOf(view, drawn)
  if (view.unfolded.delete(id)) {
    view.folded = id
  } else {
    view.unfolded.add(id)
  }
}

/**
 * The runs the tracker publishes (`folds.tsx`, the plugin's contract in
 * `types/to-human.d.ts`): a button that reads them is drawn again when
 * either is written.
 */
const FOLDS_KEPT = { plugin: 'to-human', key: 'folds' } as const
const OPEN_KEPT = { plugin: 'to-human', key: 'fold' } as const

/** What the button the row `id` draws for its run reads: the live line or summary of the run its stretch holds (`labelOf`), else `working record`. */
async function foldLabel($: EngineInterface, view: View, id: string): Promise<string> {
  try {
    const [folds, open] = await Promise.all([$.state.get(FOLDS_KEPT), $.state.get(OPEN_KEPT)])
    const end = runEnd(view.order, view.rowOf, id)
    // No run holds the row: what it reads rests on where its stretch ends, which a row drawn later can move.
    if (labelOf(folds.value, open.value, view, id) === undefined) view.endOf.set(id, end)
    else view.endOf.delete(id)
    return labelOf(folds.value, open.value, view, id, end) ?? 'working record'
  } catch {
    return 'working record'
  }
}

/**
 * A row of working record, drawn as its run is. Folded, the row the run
 * starts at draws the one button, `› ` and what the run's label reads
 * (`foldLabel`), and the rest draw nothing. Unfolded, each row is the engine's own drawing, as the transcript
 * draws it, and the row the run ends at draws `‹ fold to report` a line
 * under it, as the rows stand apart, where the person is when they finish
 * reading.
 *
 * `id` names the row when it is not the request's (a group is known by its
 * first call's). A call's row and its result's share an id: `opens` is false
 * for the one that never carries the run's button (the result's, whose call
 * drew it), `closes` for the one that is not the last of its row (the
 * call's, once its result is there to draw beneath it).
 */
async function recordRow<E extends RenderInput>(
  $: EngineInterface,
  e: E,
  next: (e: E) => Promise<RenderElement>,
  view: View,
  {
    bullet = '  ',
    id = e.requestId,
    opens = true,
    closes = true,
  }: { bullet?: string; id?: string; opens?: boolean; closes?: boolean } = {},
): Promise<RenderElement> {
  const { Box, Text } = $.ui.resolve(e)
  const start = runStart(view.order, view.rowOf, id)
  const toggleRun = () => toggle(view, start)

  if (!view.unfolded.has(start)) {
    return opens && start === id ? (
      <Box marginTop={1}>
        {control($, e, { key: TOGGLE, label: await foldLabel($, view, id), mark: UNFOLD, onPress: toggleRun, children: <Text dimColor>{bullet}</Text> })}
      </Box>
    ) : (
      <Box />
    )
  }

  const isEnd = closes && runEnd(view.order, view.rowOf, id) === id
  return (
    <Box flexDirection="column">
      {await next(e)}
      {isEnd ? (
        <Box paddingLeft={2} marginTop={1}>{control($, e, { key: TOGGLE, label: 'fold to report', mark: FOLD, onPress: toggleRun })}</Box>
      ) : null}
    </Box>
  )
}

/**
 * A mixed row unfolded (`RowKind`): the first row of its run, the engine's
 * whole row, under which the run's end draws the fold where the run is this
 * row alone.
 */
async function openMixed<E extends RenderInput>($: EngineInterface, e: E, next: (e: E) => Promise<RenderElement>, view: View): Promise<RenderElement> {
  const { Box } = $.ui.resolve(e)
  const requestId = e.requestId
  return (
    <Box flexDirection="column">
      {await next(e)}
      {runEnd(view.order, view.rowOf, requestId) === requestId ? (
        <Box paddingLeft={2} marginTop={1}>{control($, e, { key: TOGGLE, label: 'fold to report', mark: FOLD, onPress: () => toggle(view, requestId) })}</Box>
      ) : null}
    </Box>
  )
}

/** A mixed row's one button, folded: of its own record and of the run after it, under what the person reads of it. */
async function mixedButton<E extends RenderInput>($: EngineInterface, e: E, view: View): Promise<RenderElement> {
  const { Box } = $.ui.resolve(e)
  const requestId = e.requestId
  return (
    <Box paddingLeft={2} marginTop={1}>
      {control($, e, { key: TOGGLE, label: await foldLabel($, view, requestId), mark: UNFOLD, onPress: () => toggle(view, requestId) })}
    </Box>
  )
}

/**
 * A search's whole list (`readList`); undefined where it failed, said in the
 * debug log as `what` could not be read, `meaning` after, unless `signal`'s
 * abort cut it short.
 */
async function searched($: EngineInterface, search: (list: string) => string[], signal: AbortSignal, what: string, meaning: string): Promise<string | undefined> {
  try {
    const found = await readList((argv) => $.process.run(argv), search)
    // grep: 0 found, 1 none, anything else a failure.
    if (found.exitCode > 1) {
      throw new Error(`grep exited ${found.exitCode}`)
    }
    return found.stdout
  } catch (error) {
    if (!signal.aborted) {
      $.ui.log(`to-human: ${what} could not be read (${String(error)}); ${meaning}`, { to: 'debug' })
    }
    return undefined
  }
}

/**
 * Places the rows a transcript search lists (see `View`), and notes which of
 * them are API errors. A transcript can be far past what one read takes
 * whole, so a search lists its rows, read back whole in pieces; one that
 * fails leaves the rows it could not place to draw in the order they come,
 * and leaves the list short of whole (`isWhole`), so no row is judged unkept.
 * `signal` is the dispatch's that searches: a search its abort cut short says
 * nothing.
 */
async function place($: EngineInterface, view: View, search: (list: string) => string[], signal: AbortSignal) {
  const main = await searched($, search, signal, "the transcript's order", 'its runs follow the order rows draw in')
  if (main === undefined) {
    return
  }
  const isRevoked = placeAll(view, placesIn(main))
  const errors = errorsIn(main).filter((id) => !view.errors.has(keyOf(id)))
  errors.forEach((id) => view.errors.add(keyOf(id)))
  const unrequested = unrequestedIn(main).filter((id) => !view.unrequested.has(keyOf(id)))
  unrequested.forEach((id) => view.unrequested.add(keyOf(id)))
  view.isWhole = true
  if ((reorder(view) || isRevoked || [...errors, ...unrequested].some((id) => hasDrawn(view, id))) && view.isFolding()) {
    $.ui.invalidate('ui.render')
  }
}

/** Whether the conversation holds a marked assistant message, a message sent through the tool, or a subagent's relayed one. */
async function sentMark($: EngineInterface, signal: AbortSignal): Promise<boolean> {
  const isSent = (use: { tool: string; input: unknown; isError?: true }) =>
    use.tool === MESSAGE_TOOL && use.isError !== true && (readMessage(use.input)?.text.trim() ?? '') !== ''
  try {
    if ((await $.session.messages()).some((m) => m.role === 'assistant' && (parse(m.text).spans.length > 0 || m.toolUses.some(isSent)))) {
      return true
    }
    // A subagent's message relayed to main, a notice the read above lists no row of.
    const relayed = await $.session.messages({ name: RELAYED, last: 1 })
    return Array.isArray(relayed) && relayed.some((m) => m.name === RELAYED)
  } catch (error) {
    if (!signal.aborted) {
      $.ui.log(`to-human: the conversation could not be read for a mark (${String(error)})`, { to: 'debug' })
    }
    return false
  }
}

/** Places the rows of the session's own transcript, found by its id. */
async function placeSession($: EngineInterface, view: View, signal: AbortSignal) {
  try {
    const id = await $.session.id()
    await place($, view, (list) => sessionPlaceArgs(id, list), signal)
  } catch (error) {
    if (!signal.aborted) {
      $.ui.log(`to-human: the session's id could not be read (${String(error)}); its runs follow the order rows draw in`, { to: 'debug' })
    }
  }
}

/**
 * Reads, under one dispatch, whether the session has sent a mark (`onMark`
 * runs as soon as one is found, the conversation answering well before the
 * transcript's search) and where its rows stand; false when that dispatch
 * was aborted before the read finished, which leaves it for another to make.
 * Rows that stopped waiting for it are asked for again.
 */
async function startUp($: EngineInterface, view: View, signal: AbortSignal, onMark: () => void): Promise<boolean> {
  const marked = sentMark($, signal).then((isMarked) => {
    if (isMarked) {
      onMark()
      if (view.isPastWait) {
        $.ui.invalidate('ui.render')
      }
    }
  })
  await Promise.all([marked, placeSession($, view, signal)])
  if (signal.aborted) {
    return false
  }
  if (view.isPastWait) {
    $.ui.invalidate('ui.render')
  }
  return true
}

/**
 * Begins a start-up read under the dispatch `$` and `signal` belong to. It
 * settles once the read finished, which ends every row's wait, or was cut
 * short, which leaves the next read to whoever asks.
 */
function begin($: EngineInterface, view: View, signal: AbortSignal, onMark: () => void): Promise<void> {
  const read: Promise<void> = startUp($, view, signal, onMark)
    .catch(() => false)
    .then((isRead) => {
      if (isRead) {
        view.isStarted = true
        view.deadline?.cancel()
        view.start.settle()
      }
      if (view.reading === read) {
        view.reading = undefined
      }
    })
  view.reading = read
  return read
}

/** How long the rows wait, together, for the start-up read: well inside a draw's 10 s budget. */
export const START_WAIT_MS = 3000

/** Resolves once `promise` settles or `signal` aborts, whichever comes first. */
function untilAborted(promise: Promise<unknown>, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const done = () => {
      signal.removeEventListener('abort', done)
      resolve()
    }
    signal.addEventListener('abort', done, { once: true })
    promise.then(done, done)
  })
}

/**
 * What the module reads once, before its first answer: whether the session
 * has sent a mark, and where its rows stand. A module that starts over in a
 * running session (an update the reload applied, a `/reload-plugins`) is
 * asked about every row the transcript holds at once. Answered as the engine
 * draws them until a mark turned up, and only then folded, the rows off the
 * screen kept the engine's height: the fullscreen transcript holds a row off
 * its window at the height it last had and lets go of it as the row scrolls
 * back in at the window's top edge, where the release reads as the transcript
 * pulling the person back down. So every hook that draws waits on this read,
 * the rows keeping what they drew meanwhile, but only while its own dispatch
 * stands and for at most `START_WAIT_MS` from the first row that waited: the
 * engine holds a draw's budget at 10 s, and two draws in a row that ran on
 * past it, deaf to their signal, have it end the hooks worker and unload the
 * plugin (2.1.302, on a 437 MB transcript). Past the wait the rows draw with
 * what is known, and are asked for again once the read lands.
 * The read runs under `session.start`, which each load of the module raises,
 * and where no redraw cuts it short. A row asked about before that begins one
 * under its own dispatch, which a redraw of the row cuts short: the hooks
 * still waiting read again under their own. `$.session.messages()` starts at
 * the last compaction, so a mark sent only before one is not found.
 */
async function started($: EngineInterface, view: View, signal: AbortSignal, onMark: () => void) {
  if (view.isStarted || view.isPastWait) {
    return
  }
  view.deadline ??= $.clock.after(START_WAIT_MS, () => {
    view.isPastWait = true
    view.start.settle()
  })
  while (!view.isStarted && !view.isPastWait && !signal.aborted) {
    await untilAborted(Promise.race([view.reading ?? begin($, view, signal, onMark), view.start.promise]), signal)
  }
  // The rows that waited go on each from an answer of its own, not all in
  // one turn of the hooks worker, which would keep it from its heartbeat.
  // Only a pause: a clock that does not answer holds no row back.
  if (!signal.aborted) {
    await $.clock.now().catch(() => {})
  }
}

/**
 * A message's body: markdown as it was written (a table, a list, a code
 * fence), drawn as the surface draws a reply's text (see `markdownBlocks`); on
 * the terminal its file links open in VS Code (see `fileLinks`), each block's
 * under a key of its own (`at`, the body's place among its row's), and the
 * pictures a block links drawn under it (`blockImages`), within `budget`,
 * the bytes one drawing may still carry.
 */
function markdownBody<E extends RenderInput | PluginRenderInput>(
  $: EngineInterface,
  e: E,
  body: string,
  at: string,
  budget: { bytes: number } = { bytes: BYTES_MAX },
): RenderElement {
  const { Box, Markdown } = $.ui.resolve(e)
  return (
    <Box flexDirection="column">
      {markdownBlocks(body).flatMap((block, j) => {
        const pictures = block.includes('](') ? blockImages($, e, block, insideCode(codeRegions(block)), budget) : []
        if (e.surface !== 'terminal') return [<Markdown text={block} />, ...pictures]
        const { text, targets } = fileLinks(block)
        return [
          targets.length === 0 ? (
            <Markdown text={text} />
          ) : (
            <Markdown key={`${LINKS}${at}:${j}`} text={text} onLinkPress={() => {}} pressableLinks={targets.slice(0, 256)} />
          ),
          ...pictures,
        ]
      })}
    </Box>
  )
}

/** A button's own press does nothing: a `ui.press` hook answers it, where the engine can be reached. */
const noop = () => {}

/**
 * What the inbox adds to a message's first line, on the terminal: when unread
 * tracking is on (`inbox.readsOn`), an unread message gets `[ read ]` (and
 * beside a subagent's, `[ reply ]`), a read one's bullet dims, and a subagent's
 * replied to says so. When unread tracking is off (or on a relayed row sent
 * before tracking was enabled), a subagent's relayed message still keeps
 * `[ reply ]` so the person can answer it without turning inbox reads on.
 */
function inboxHead<E extends RenderInput | PluginRenderInput>($: EngineInterface, e: E, inbox: Inbox, id: string, from?: string, agentId?: string): Head {
  const head: Head = from === undefined ? {} : { from }
  if (e.surface !== 'terminal' || !inbox.isOn) return head
  if (agentId !== undefined && agentId !== '') {
    rememberReplyTarget(inbox, { id, agentId, ...(from !== undefined && { task: from }) })
  }
  const { Box, Text, Button } = $.ui.resolve(e)
  const entry = inbox.readsOn ? entryOf(inbox, id) : undefined
  if (entry !== undefined) {
    if (entry.read === true) {
      return { ...head, isRead: true, controls: entry.replied === true ? <Text dimColor> · replied</Text> : null }
    }
    const isSubagent = entry.kind === 'subagent'
    return {
      ...head,
      controls: (
        <Box>
          <Text> </Text>
          <Button key={`${READ_KEY}${entry.id}`} label="read" onPress={noop} />
          {isSubagent ? <Text> </Text> : null}
          {isSubagent ? <Button key={`${REPLY_KEY}${entry.id}`} label="reply" onPress={noop} /> : null}
          {inbox.replyTo?.id === entry.id ? <Text dimColor> · replying</Text> : null}
        </Box>
      ),
    }
  }
  if (agentId === undefined || agentId === '') return head
  const isReplying = inbox.replyTo !== undefined && (inbox.replyTo.id === id || rowKey(inbox.replyTo.id) === rowKey(id))
  const isReplied = inbox.replied.has(id)
  return {
    ...head,
    controls: (
      <Box>
        <Text> </Text>
        <Button key={`${REPLY_KEY}${id}`} label="reply" onPress={noop} />
        {isReplying ? <Text dimColor> · replying</Text> : isReplied ? <Text dimColor> · replied</Text> : null}
      </Box>
    ),
  }
}

/** The person's reply to a subagent's message (inbox.tsx), under their name and whom it went to, its body as a message's. */
function replyRows($: EngineInterface, e: PluginRenderInput, reply: { to: string; text: string }): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  return (
    <Box flexDirection="column" marginTop={1}>
      <Box>
        <Text color={STYLE.message.color} bold>
          {'↳ you'}
        </Text>
        <Text dimColor>{` · replied to subagent "${reply.to}"`}</Text>
      </Box>
      <Box paddingLeft={2}>{markdownBody($, e, reply.text, 'reply')}</Box>
    </Box>
  )
}

/**
 * The inbox's lines in the band, on the terminal: how many messages are
 * unread, with `[ read all ]` and `[ next ]` (each unread brought into view in
 * turn; on an empty prompt Enter and ctrl+L, inbox.tsx),
 * and the cells that line takes; and while the prompt replies to a subagent,
 * a line saying so, which stands last, right above the prompt.
 */
function inboxLines<E extends RenderInput>($: EngineInterface, e: E, inbox: Inbox): { count: RenderElement | null; countCells: number; replying: RenderElement | null } {
  if (e.surface !== 'terminal' || !inbox.isOn) return { count: null, countCells: 0, replying: null }
  const { Box, Text, Button } = $.ui.resolve(e)
  const unread = inbox.readsOn ? unreadOf(inbox).length : 0
  const said = `${unread} unread ${unread === 1 ? 'message' : 'messages'} · `
  const target = inbox.replyTo
  return {
    count:
      unread === 0 ? null : (
        <Box>
          <Text dimColor>{said}</Text>
          <Button key={ALL_KEY} label="read all" onPress={noop} />
          <Text> </Text>
          <Button key={NEXT_KEY} label="next" onPress={noop} />
        </Box>
      ),
    countCells: unread === 0 ? 0 : cellsOf([said, '[ read all ] [ next ]']),
    replying:
      target === undefined ? null : (
        <Box>
          <Text color={STYLE.message.color} bold>{`↳ replying to subagent "${target.task ?? 'a subagent'}"`}</Text>
          <Text dimColor>{' · Enter sends it there · Esc cancels · '}</Text>
          <Button key={CANCEL_KEY} label="cancel" onPress={noop} />
        </Box>
      ),
  }
}

/**
 * The view's lines in the band: the inbox's (above) and the view's own, which
 * names the view and switches it (`toggle`) between the report and the whole
 * transcript as the engine draws it.
 */
function bandLines<E extends RenderInput>($: EngineInterface, e: E, inbox: Inbox, isFullTranscript: boolean, toggle: () => void) {
  const { Text } = $.ui.resolve(e)
  return {
    ...inboxLines($, e, inbox),
    view: control($, e, {
      key: MODE,
      label: isFullTranscript ? 'report only' : 'full transcript',
      mark: UNFOLD,
      isMarkLast: true,
      onPress: toggle,
      children: <Text dimColor>to-human view · </Text>,
    }),
  }
}

/** This plugin, as a band row names it. */
const OWN_PLUGIN = 'to-human'
/** The plugin whose band row holds the ask's line, `N open questions · [ answer ] [ dismiss ]`. */
const ASK_PLUGIN = SHEET_PLUGIN
/** The start of the ask's `[ answer ]` key, sminos' `ANSWER_KEY` (`sminos/hooks/mods/ask.tsx`): how the band finds that line. */
const ASK_ANSWER = 'ask-answer:'
/** Cells between the ask's line and the inbox's count drawn beside it. */
const BESIDE_GAP = 3

/** An element of a settled band row as the hook reads it: plain data, its children beside its props. */
type Settled = { type?: unknown; props?: { key?: unknown; label?: unknown; plain?: unknown }; children?: unknown }

/**
 * The cells an element takes on one line of the terminal, its children side
 * by side: a Button's `[ label ]` (a plain one's, its children), a Text's
 * characters.
 */
function cellsOf(node: unknown): number {
  if (typeof node === 'string' || typeof node === 'number') return [...String(node)].length
  if (Array.isArray(node)) return node.reduce((sum: number, child) => sum + cellsOf(child), 0)
  if (node === null || typeof node !== 'object') return 0
  const element = node as Settled
  return element.type === 'Button' && element.props?.plain !== true ? [...String(element.props?.label ?? '')].length + 4 : cellsOf(element.children)
}

/**
 * Whether an element draws anything: text that is not blank, or a button. An
 * engine ref (`type: 'engine'`, the engine's own row that `next(e)` stood for
 * in a plugin's row) draws nothing there (measured on 2.1.346).
 */
function draws(node: unknown): boolean {
  if (typeof node === 'string') return node.trim() !== ''
  if (typeof node === 'number') return true
  if (Array.isArray(node)) return node.some(draws)
  if (node === null || typeof node !== 'object') return false
  const element = node as Settled
  return element.type === 'Button' || draws(element.children)
}

const isAskAnswer = (node: unknown) => {
  const element = node as Settled | null
  return typeof element === 'object' && element !== null && element.type === 'Button' && typeof element.props?.key === 'string' && element.props.key.startsWith(ASK_ANSWER)
}

/**
 * The cells of the ask's line in a settled band row: the Box holding its
 * `[ answer ]`, when nothing the row draws comes after it, so that the line
 * is the row's last; undefined otherwise.
 */
export function askLineCells(tree: unknown): number | undefined {
  let cells: number | undefined
  let isFollowed = false
  const visit = (node: unknown): void => {
    if (isFollowed) return
    if (Array.isArray(node)) {
      node.forEach(visit)
      return
    }
    if (cells !== undefined) {
      isFollowed = draws(node)
      return
    }
    if (node === null || typeof node !== 'object') return
    const element = node as Settled
    const children = Array.isArray(element.children) ? element.children : [element.children]
    if (element.type === 'Box' && children.some(isAskAnswer)) {
      cells = cellsOf(element)
      return
    }
    visit(element.children)
  }
  visit(tree)
  return isFollowed ? undefined : cells
}

/**
 * What a message's first line carries beside its label: the subagent whose
 * message it is (`from`), the inbox's controls (`inboxHead`), and whether the
 * person has read it, which dims its bullet.
 */
type Head = { from?: string; controls?: RenderElement | null; isRead?: boolean }

/**
 * Messages as the report draws them, a span's or the message tool's alike:
 * each under its label, `after` beneath them. A subagent's relayed message
 * names its task after the label (`head.from`), and the inbox's controls
 * follow on that line.
 *
 * A span's body is markdown as the model wrote it (a table, a list, a code
 * fence), drawn as the surface draws a reply's text (see `markdownBlocks`),
 * directly under its label. The bullet is the engine's two-column gutter, so
 * the body is padded by as much to sit where the transcript's text does. The
 * row stands one line below the row above, as the engine's rows do. On the
 * terminal its file links open in VS Code (see `fileLinks`).
 */
function spanRows<E extends RenderInput | PluginRenderInput>(
  $: EngineInterface,
  e: E,
  spans: readonly Span[],
  bullet: string,
  after: RenderElement | null = null,
  head: Head = {},
): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  const last = spans.length - 1
  const budget = { bytes: BYTES_MAX }
  const bodies = spans.map((span, i) => markdownBody($, e, span.text, `${i}`, budget))

  return (
    <Box flexDirection="column" marginTop={1}>
      {spans.map((span, i) => {
        const style = STYLE[span.kind]
        return (
          <Box flexDirection="column" marginBottom={i < last ? 1 : 0}>
            <Box>
              {i === 0 && head.isRead === true ? (
                [
                  <Text color={style.color} bold dimColor>
                    {bullet}
                  </Text>,
                  <Text color={style.color} bold>
                    {style.label}
                    {span.isOpen ? ' …' : ''}
                  </Text>,
                ]
              ) : (
                <Text color={style.color} bold>
                  {i === 0 ? bullet : '  '}
                  {style.label}
                  {span.isOpen ? ' …' : ''}
                </Text>
              )}
              {head.from !== undefined && i === 0 ? <Text dimColor>{` · from subagent "${head.from}"`}</Text> : null}
              {i === 0 ? (head.controls ?? null) : null}
            </Box>
            <Box paddingLeft={2}>{bodies[i]}</Box>
          </Box>
        )
      })}
      {after}
    </Box>
  )
}

/** How long a failure's reason runs in the report before it is cut; ctrl+o shows the notice whole. */
const REASON_MAX = 400

/**
 * A failure of delegated work as the report draws it (`failureOf`): a mark in
 * the error color (the warning color where the work may still have run) with
 * what ended, and beneath it, dim, what the notice said of why. It stands one
 * line below the row above, as a message does.
 */
function failureRow<E extends RenderInput>($: EngineInterface, e: E, failure: Failure): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  const color = failure.isUnknown === true ? 'warning' : 'error'
  const chars = Array.from(failure.reason ?? '')
  const reason = chars.length > REASON_MAX ? `${chars.slice(0, REASON_MAX - 1).join('')}…` : chars.join('')
  return (
    <Box flexDirection="column" marginTop={1}>
      <Box>
        <Text color={color} bold>
          {failure.isUnknown === true ? '! ' : '✗ '}
        </Text>
        <Text color={color}>{failure.title}</Text>
      </Box>
      {reason === '' ? null : (
        <Box paddingLeft={2}>
          <Text dimColor>{reason}</Text>
        </Box>
      )}
    </Box>
  )
}

/**
 * The MAWS contract version from which the client reads this view's drawing
 * on its own surface. The plugin's `maws-surface.json` declares it to the
 * client, which reads that file without running the plugin
 * (`{ "toHumanView": { "drawsFrom": 9 } }`); the two must agree. An
 * installation without the file (every release before 0.9.0) steps aside
 * for any non-empty value.
 */
export const MAWS_DRAWS_FROM = 9

/**
 * Whether MAWS draws this channel itself, by what it advertises in
 * `MAWS_NATIVE_TO_HUMAN`: a non-empty value that is not a number of
 * `MAWS_DRAWS_FROM` or more (8 and below, or no number). Unset or empty is no
 * MAWS, and from 9 the client reads this view's drawing. The view steps aside
 * off the terminal where this holds; the run tracker asks for summaries from 8
 * on all the same, where MAWS puts them on its own fold lines
 * (`MAWS_READS_FOLDS_FROM`, folds.tsx).
 */
export const isMawsDrawing = (value: string | undefined) => value !== undefined && value !== '' && !(Number(value) >= MAWS_DRAWS_FROM)

/** The setting as one registration of the view read it: every hook awaits the same read. */
export type Setting = { maws?: Promise<boolean> }

/** Whether the view steps aside for this event: MAWS draws (`isMawsDrawing`) and the surface is not the terminal, which keeps the view. */
export async function native($: EngineInterface, e: object, setting: Setting): Promise<boolean> {
  return (await (setting.maws ??= $.env.get('MAWS_NATIVE_TO_HUMAN').then(isMawsDrawing))) && (!('surface' in e) || e.surface !== 'terminal')
}

/** The slash command that writes the view's state to a file (`dumpView`). */
export const DUMP_COMMAND = 'to-human-dump'

/**
 * Writes the view's state as it stands, for a fold drawn wrong to be read
 * after: each drawn row in the main order with its kind and whether its place
 * is known (`placed`) or only guessed (`guessed`), the rows set apart (another
 * loop's, or kept by none), the unfolded runs, and the engine's and the
 * plugin's versions; under the configuration's `to-human/dumps/`. Its path.
 */
async function dumpView($: EngineInterface, view: View, state: { isFolding: boolean; isFullTranscript: boolean }): Promise<string> {
  const [engine, sessionId, configured, home] = await Promise.all([
    $.session.version().catch(() => undefined),
    $.session.id().catch(() => 'session'),
    $.env.get('CLAUDE_CONFIG_DIR'),
    $.env.get('HOME'),
  ])
  const manifest = await $.fs.read(`${$.plugin.root}/.claude-plugin/plugin.json`).catch(() => '{}')
  const plugin = (JSON.parse(manifest) as { version?: string }).version
  const at = new Date().toISOString()
  const path = `${configured ?? `${home}/.claude`}/to-human/dumps/${at.replace(/[:.]/g, '-')}-${sessionId.slice(0, 8)}.json`
  const placeKind = (id: string) => (placeAt(view, id) !== undefined ? 'placed' : view.guess.has(keyOf(id)) ? 'guessed' : 'none')
  const dump = {
    at,
    engine: engine?.version,
    plugin,
    session: sessionId,
    ...state,
    isWhole: view.isWhole,
    isStarted: view.isStarted,
    isPastWait: view.isPastWait,
    appended: view.appended,
    unfolded: [...view.unfolded],
    order: view.order.map((id) => ({ id, kind: view.rowOf.get(id), place: placeKind(id) })),
    apart: [...view.apart].map(([id, hasDrawn]) => ({ id, hasDrawn, isUnkept: view.unkept.has(id), drewAs: view.drewAs.get(id) })),
  }
  await $.fs.write(path, `${JSON.stringify(dump, null, 1)}\n`)
  return path
}

/**
 * Registers the view. Nothing changes until the session's first marked
 * assistant message, whether the module finds it in the conversation when it
 * starts or draws it later, so a session without the output style draws as
 * the engine does; from then on, assistant messages fold to their marks and
 * the working record (unmarked messages, tool calls and their results) folds
 * behind buttons, until a row is unfolded by its button or the whole
 * transcript by the band above the prompt. Agent spawns and their failures
 * stay in the report, as do a thread sminos could not start and an API
 * error, mid-turn or at its end; agent
 * messages, finish notifications and other sessions' messages are working
 * record.
 */
/**
 * Places a row the main conversation kept, as its append resolves: after every
 * row before it, its tool calls with it, and noted when it is an API error. A
 * row that drew while it streamed, before its place was known, moves to it;
 * one that drew before it was known for an error is asked for again. A row
 * kept between two steps judges the drawn rows that still have no place
 * (`judgeUnkept`).
 */
export function keepMain($: EngineInterface, view: View, row: Pick<SessionAppendInput, 'door' | 'origin' | 'uuid' | 'message'>) {
  try {
    view.appended += 1
    const calls = row.message.content.flatMap((block) => (block.type === 'tool_use' && typeof block.id === 'string' ? [block.id] : []))
    const ids = [row.uuid, ...calls]
    // A row that drew apart, taken for none of the main conversation's, is its again.
    const isRevoked = placeAll(view, ids, LIVE + view.appended, 1 / 1000)
    const isError = isApiError(row.origin, row.message)
    if (isError) {
      view.errors.add(keyOf(row.uuid))
    }
    const moved = ids.some((id) => hasDrawn(view, id) || isAnchoredAt(view, id)) && reorder(view)
    const isJudged = STEP_DOORS.has(row.door) && judgeUnkept(view)
    if ((moved || isRevoked || isJudged || (isError && hasDrawn(view, row.uuid))) && view.isFolding()) {
      $.ui.invalidate('ui.render')
    }
  } catch (error) {
    // The row is kept whatever this hook makes of it; only its place is lost.
    $.ui.log(`to-human: an appended row could not be placed (${String(error)})`, { to: 'debug' })
  }
}

export function registerToHuman(on: On) {
  let hasSeenMark = false
  let isFullTranscript = false
  const view = newView(() => hasSeenMark && !isFullTranscript)
  const { unfolded, isFolding } = view
  // From the band, not a button closure: either band site can draw it.
  let scrolledBack = false

  function isDeferred(e: RenderInput, id: string): boolean {
    return view.deferred.has(id) && e.surface === 'terminal' && e.viewport?.isFullscreen === true &&
      !('isExpanded' in e.props && e.props.isExpanded)
  }

  // The messages the person was sent and which they have read (inbox.tsx), drawn on each message and in the band.
  const inbox: Inbox = newInbox()

  const markSeen = () => {
    hasSeenMark = true
  }

  // What MAWS advertises, read once for this registration (`native`).
  const setting: Setting = {}

  // Where the engine expands a group itself (`--verbose`, the ctrl+o
  // transcript) each call is a row of its own: which group's run a call's
  // row stands in, and which call is a group's last, whose row draws the
  // run's end in the group's place.
  const groupOf = new Map<string, string>()
  const membersOf = new Map<string, Set<string>>()
  const groupByRequest = new Map<string, string>()
  const lastOf = new Map<string, string>()
  const expanded = new Set<string>()

  // The ids of the Agent and Workflow calls the transcript drew, whose
  // failure notifications stay in the report as the spawns do.
  const spawns = new Set<string>()

  // The row drawn before each TurnDuration whose place was not yet known.
  const before = new Map<string, string | undefined>()

  // The message tool's calls that sent nothing (refused, errored, cut by an
  // abort), by their ids: their rows, the call's and its result's, stand in
  // the working record as the engine draws them. The result row cannot say
  // it was cut, so it reads what its call's row said.
  const unsent = new Set<string>()

  // The rows the engine's pill has drawn under, by the view's id for the row
  // (a group's, for a call in one): while the row is live, the pill draws
  // the run's end beneath itself, and a pill that first draws asks the row
  // to draw again without it. An expanded group's last call draws its end.
  const pills = new Set<string>()

  /**
   * Takes `call` out of whichever group held it; when that empties the group
   * (or its first call leaves a collapsed group or is confirmed standalone),
   * drops the group's row from the view's order so it cannot stay as an
   * unmounted head of a run. Whether a group row was dropped.
   */
  function dropGroup(old: string): boolean {
    const owner = view.requestIds.get(old)
    if (owner !== undefined && groupByRequest.get(owner) === old) {
      groupByRequest.delete(owner)
    }
    for (const member of membersOf.get(old) ?? []) {
      if (groupOf.get(member) === old) {
        groupOf.delete(member)
      }
      if (view.heldBy.get(member) === old) {
        view.heldBy.delete(member)
      }
    }
    membersOf.delete(old)
    lastOf.delete(old)
    expanded.delete(old)
    pills.delete(old)
    return dropRow(view, old)
  }

  function leaveGroup(call: string, isStandalone = false): boolean {
    const old = groupOf.get(call)
    if (old === undefined) {
      return false
    }
    groupOf.delete(call)
    if (view.heldBy.get(call) === old) {
      view.heldBy.delete(call)
    }
    const members = membersOf.get(old)
    if (members === undefined) {
      return false
    }
    members.delete(call)
    if (members.size === 0 || ((isStandalone || !expanded.has(old)) && old === GROUP + call)) {
      return dropGroup(old)
    }
    if (lastOf.get(old) === call) {
      let last: string | undefined
      for (const member of members) {
        last = member
      }
      if (last === undefined) lastOf.delete(old)
      else lastOf.set(old, last)
      return expanded.has(old) && unfolded.has(runStart(view.order, view.rowOf, old))
    }
    return false
  }

  // Each load of the module raises this, the first and every reload: the
  // start-up read (`started`) runs here, where no redraw of a row cuts it
  // short, unless it already finished under a row's draw.
  on('session.start', async ($, e, next) => {
    if (!view.isStarted) {
      begin($, view, next.signal, markSeen)
    }
    try {
      await $.command.register({ name: DUMP_COMMAND, description: "Writes the to-human view's state (its rows' order and kinds) to a file, for a fold drawn wrong.", immediate: true })
    } catch (error) {
      $.ui.log(`to-human: /${DUMP_COMMAND} could not be registered (${String(error)})`, { to: 'debug' })
    }
    return next(e)
  })

  // A cleared or resumed session's rows are another transcript's: what the
  // view knew of the one before is dropped, the new file's order is read, and
  // the rows still drawn are asked for again.
  on('classic.SessionStart', { source: /^/ }, async ($, e, next) => {
    if (e.source === 'clear' || e.source === 'resume' || e.source === 'fork') {
      view.deferred.clear()
      view.nonempty.clear()
      scrolledBack = false
      view.footRows = 0
      view.order.length = 0
      view.rowOf.clear()
      view.place.clear()
      view.guess.clear()
      view.errors.clear()
      view.unrequested.clear()
      view.apart.clear()
      view.drewAs.clear()
      view.unkept.clear()
      view.heldBy.clear()
      view.endOf.clear()
      view.requestIds.clear()
      view.shown.clear()
      view.folded = undefined
      unfolded.clear()
      groupOf.clear()
      membersOf.clear()
      groupByRequest.clear()
      lastOf.clear()
      expanded.clear()
      before.clear()
      pills.clear()
      // A cleared conversation keeps no row yet; a resumed one's are listed by its file.
      view.isWhole = e.source === 'clear'
      if (e.source === 'clear') {
        // Resume and fork retain tool-use IDs that results and notifications can refer to before the call redraws.
        spawns.clear()
        unsent.clear()
        $.ui.invalidate('ui.render')
      }
    }
    if (e.source !== 'resume' && e.source !== 'fork') {
      return next(e)
    }
    // The hooks beneath run while this searches: sminos' ask mod reads
    // the same transcript for the questions it draws. Invalidate once the
    // search finishes so rows redraw with places, errors and unrequested
    // flags already known.
    const [result] = await Promise.all([
      next(e),
      place($, view, (list) => placeArgs(e.transcript_path, list), next.signal).finally(() => $.ui.invalidate('ui.render')),
    ])
    return result
  })

  // Each row the main conversation keeps, as its append resolves (`keepMain`).
  on('session.append', { door: /./ }, async ($, e, next) => {
    const stored = await next(e)
    if (e.agentId !== undefined && e.door !== 'queue' && stored.deny === undefined) {
      // A subagent's row: its transcript, opened, draws through these hooks too.
      try {
        const calls = stored.message.content.flatMap((block) => (block.type === 'tool_use' && typeof block.id === 'string' ? [block.id] : []))
        if (setApart(view, [stored.uuid, ...calls]) && isFolding()) {
          $.ui.invalidate('ui.render')
        }
      } catch (error) {
        $.ui.log(`to-human: a subagent's row could not be set apart (${String(error)})`, { to: 'debug' })
      }
    } else if (e.agentId === undefined && e.door !== 'queue' && stored.deny === undefined) {
      keepMain($, view, { door: e.door, origin: e.origin, uuid: stored.uuid, message: stored.message })
    }
    return stored
  })

  // A subagent's message the message mod kept in main, which this plugin's
  // own append hook never hears (`relayedRow`): placed as the call returns.
  on('tool.call', { tool: MESSAGE_TOOL }, async ($, e, next) => {
    const result = await next(e)
    const row = e.agentId === undefined ? undefined : relayedRow(e.tool_use_id)
    if (row !== undefined && !view.place.has(keyOf(row.uuid))) {
      keepMain($, view, row)
    }
    return result
  })

  // The main conversation's turn's end is a step's end too: every row it drew is kept.
  on('turn.complete', { turnId: /^/ }, async ($, e, next) => {
    const result = await next(e)
    if (e.agentId === undefined && judgeUnkept(view) && isFolding()) {
      $.ui.invalidate('ui.render')
    }
    return result
  })

  // /export reuses the terminal's cached drawings, even the empty ones.
  on('command.run', { command: 'export' }, ($, e, next) => {
    revealHistory($, view)
    return next(e)
  })

  // `/to-human-dump`: the view's state as it stands, to a file, for a wrong fold seen live.
  on('command.run', { command: DUMP_COMMAND }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    try {
      const path = await dumpView($, view, { isFolding: isFolding(), isFullTranscript })
      $.ui.toast(`to-human: the view's state is in ${path}`)
    } catch (error) {
      $.ui.toast(`to-human: the view's state could not be written (${String(error)})`)
    }
    return {}
  })

  // The person's prompt breaks a run: the record before it and the record
  // after it are two, as the person reads them. Agent messages and background
  // deliveries are working record, and stand in the run they fall in. The
  // question sheet's answers at an idle prompt are a mixed row: the person's
  // words (`sheetAnswerLine`) drawn as their prompt is, under them the one
  // button of the envelope and the run after it, which unfolds the envelope
  // whole as the engine draws it.
  on('ui.render', { component: 'UserMessage' }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    const kind = promptRow(e.props, spawns)
    const answers = () => next({ ...e, props: { ...e.props, text: sheetAnswerLine(e.props.text) ?? e.props.text } })
    // A prompt row is kept before it draws (the person's own only now and
    // then after, which their append takes back): one with no place is a
    // preview of a queued one, or another loop's. A queued delivery's
    // preview draws nothing, as the delivery does; the person's own shows,
    // and so does a loop's own instructions from whoever dispatched it
    // (`coordinator`), which the main conversation's queue never holds; a
    // queued sheet answer's shows what its row will.
    if (drawsApart(view, e.requestId, 'UserMessage', e.props.text) || judgeUnkept(view, [e.requestId])) {
      noteApart(view, e.requestId, 'UserMessage', e.props.text)
      const isQueued = view.unkept.has(keyOf(e.requestId)) && isFolding()
      if (isQueued && kind === 'record' && e.props.origin?.kind !== 'coordinator') {
        const { Box } = $.ui.resolve(e)
        return <Box />
      }
      return isQueued && kind === 'mixed' ? answers() : next(e)
    }
    note($, view, e.requestId, e, kind === 'user')
    see($, view, e.requestId, kind)
    if (kind === 'record' && isDeferred(e, e.requestId)) {
      const { Box } = $.ui.resolve(e)
      return <Box />
    }
    if (!isFolding() || (kind !== 'record' && kind !== 'mixed')) {
      // A failure of delegated work draws as the report's own row, the notice as the engine draws it in ctrl+o.
      const failure = isFolding() && kind === 'marked' && !e.props.isExpanded ? failureOf(e.props, spawns) : undefined
      return failure === undefined ? next(e) : failureRow($, e, failure)
    }
    if (kind === 'record') {
      return recordRow($, e, next, view)
    }
    if (unfolded.has(e.requestId)) {
      return openMixed($, e, next, view)
    }
    const { Box } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        {await answers()}
        {await mixedButton($, e, view)}
      </Box>
    )
  })

  // The line that closes a turn (`Baked for 3s`, `Waiting for N background
  // agents to finish`) is working record, but never a row of a run: a run it
  // started would have no row to draw its button. It is drawn only while
  // the run of the row before it is unfolded, where it is read as the
  // transcript's footer of that stretch; otherwise it draws nothing, and the
  // full transcript shows it as the engine does. The row before it is the
  // drawn row placed last before it, or, while its place is unknown, the row
  // drawn last when it first drew.
  //
  // A client that draws its turns asks for their lines under `<anchor>~turn`
  // (`anchorOf`), a line the transcript holds no record of, placed right
  // after its anchor: the line stands for its turn, shown while a run of
  // that turn is unfolded (`isTurnOpen`), the run it stands in included.
  on('ui.render', { component: 'TurnDuration' }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    if (e.requestId.endsWith('~turn') && anchorOf(e.requestId) !== undefined) {
      if (!isFolding() || isTurnOpen(view, slotOf(view, e.requestId))) {
        return next(e)
      }
      const { Box } = $.ui.resolve(e)
      return <Box />
    }
    if (!before.has(e.requestId)) {
      before.set(e.requestId, view.order[view.order.length - 1])
    }
    if (!isFolding()) {
      return next(e)
    }
    const drawn = before.get(e.requestId)
    const prior = view.place.has(keyOf(e.requestId)) ? view.order[slotOf(view, e.requestId) - 1] : drawn === undefined ? undefined : holderOf(view, drawn)
    const isShown =
      prior !== undefined && inRun(view.rowOf.get(prior)) && unfolded.has(runStart(view.order, view.rowOf, prior))
    if (isShown) {
      return next(e)
    }
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  // The response the message mod makes up after a final message stands for
  // no text of the model's: in either view it draws nothing and stands in no
  // run, as the message's result row draws nothing. It is known by where it
  // came from (the mod's own record of it, or the engine's flag on a row read
  // from the file) and by its exact text, so a model that writes the same
  // sentence is drawn as ever. A thought a client asks (`isSummary` set)
  // holds no mark, so it is working record, folded with its run.
  on('ui.render', { component: 'AssistantMessage' }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    if (drawsApart(view, e.requestId, 'AssistantMessage', e.props.text)) return next(e)
    if (isMadeUp(e.requestId, e.props.text) || (view.unrequested.has(keyOf(e.requestId)) && e.props.text.trim() === FINAL_ANSWER)) {
      adopt(view, e.requestId)
      if (dropRow(view, e.requestId) && isFolding()) {
        $.ui.invalidate('ui.render')
      }
      const { Box } = $.ui.resolve(e)
      return <Box />
    }
    const parsed = parse(e.props.text)
    const isError = view.errors.has(keyOf(e.requestId))
    note($, view, e.requestId, e, !e.props.isSummary && e.props.text.trim() !== '')
    see($, view, e.requestId, isError ? 'marked' : parsed.spans.length === 0 ? 'record' : parsed.hasRecord ? 'mixed' : 'marked')

    if (parsed.spans.length > 0 && !hasSeenMark) {
      // Rows drawn before the first mark (the tool rows of this turn, the
      // band) are cached; ask for them again now that the view folds.
      hasSeenMark = true
      $.ui.invalidate('ui.render')
    }

    if (!isError && parsed.spans.length === 0 && isDeferred(e, e.requestId)) {
      const { Box } = $.ui.resolve(e)
      return <Box />
    }
    if (!isFolding() || isError) {
      return next(e)
    }

    const bullet = e.props.isFirstOfReply ? '● ' : '  '

    if (parsed.spans.length === 0) {
      return recordRow($, e, next, view, { bullet })
    }

    // Unfolded, a mixed message is the first row of its run.
    if (unfolded.has(e.requestId)) {
      return openMixed($, e, next, view)
    }

    return spanRows($, e, parsed.spans, bullet, parsed.hasRecord ? await mixedButton($, e, view) : null)
  })

  // A subagent's message, kept in the main conversation as a notice no model
  // reads (message.tsx's `RELAYED` row): drawn as a message sent through the
  // tool is, in either view, its label naming the subagent's task, and like
  // one it breaks the run and turns the view on. Its place is its row's
  // (`keyOf` reads the id after `row:`). Props that are no such row's draw as
  // the engine's dim line.
  on('ui.render', { plugin: 'to-human', component: RELAYED_COMPONENT }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    const relayed = readRelayed(e.props)
    const text = relayed?.text.trim() ?? ''
    if (relayed === undefined || text === '') return next(e)
    see($, view, e.requestId, 'marked')
    if (!hasSeenMark) {
      hasSeenMark = true
      $.ui.invalidate('ui.render')
    }
    const id = e.requestId.startsWith(ROW) ? e.requestId.slice(ROW.length) : e.requestId
    const data = e.props.data as Partial<RelayedData> | undefined
    const agentId = typeof data?.agentId === 'string' ? data.agentId : undefined
    return spanRows($, e, [{ kind: 'message', text, isOpen: false }], '● ', null, inboxHead($, e, inbox, id, relayed.from, agentId))
  })

  // The person's reply to a subagent's message, kept in the main conversation
  // as a notice no model reads (message.tsx's `REPLY` row, which inbox.tsx
  // keeps): drawn under their name in either view, a row they read, which
  // breaks the run as the message it answers does.
  on('ui.render', { plugin: 'to-human', component: REPLY_COMPONENT }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    const reply = readReply(e.props)
    if (reply === undefined || reply.text.trim() === '') return next(e)
    see($, view, e.requestId, 'marked')
    return replyRows($, e, reply)
  })

  // A tool call is working record too, and stands in the run it falls in,
  // except a standalone call the person reads: the question dialog's, whose
  // row is the answer they gave, an agent spawn, and a message sent through
  // the tool. Each breaks the run as a marked message does. A standalone call's
  // result is a row of its own beneath it once the call resolves, so until
  // then (no output, and no abort, which leaves one) the call's row is the
  // last of the two. A row of a group the engine expanded draws its output
  // inline and is whole: it stands in the group's run, and the group's last
  // call draws the run's end where the group would, live or not: its calls
  // finish in any order, and the pill names the first one running. A
  // standalone call still running, and a collapsed group still live, under
  // the engine's pill (`ctrl+b to run in background`) leave the run's end to
  // the pill, which draws it beneath itself: drawn by the row, the end would
  // stand between the row and its pill.
  on('ui.render', { component: 'ToolUse' }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    // A call stands apart with the group it is drawn in: a group is set apart by its first call alone.
    const held = groupOf.get(e.requestId)
    if (drawsApart(view, e.props.tool_use_id, 'ToolUse', e.props.tool) || (held !== undefined && drawsApart(view, held, 'ToolUse', e.props.tool))) return next(e)
    if (isUnsent(e.props)) {
      unsent.add(e.props.tool_use_id)
    }
    const read = isRead(e.props.tool) && !unsent.has(e.props.tool_use_id)
    // On the terminal, a collapsed group never draws ToolUse, so a call
    // it still holds is standalone (on resume the group can unmount without
    // redrawing) unless a hook beneath us expanded the group.
    if (e.surface === 'terminal' && held !== undefined && isRead(e.props.tool) && !expanded.has(held) && !e.props.isExpanded) {
      if (leaveGroup(e.requestId) && isFolding()) {
        $.ui.invalidate('ui.render')
      }
    }
    // A message sent through the tool draws as a span does, under its label,
    // and turns the view on as a span does. While its input streams the row
    // draws the text so far, or nothing until some has arrived. The full
    // transcript draws it so too: the engine's row is the call's input as one
    // dim, cut line, where the message would be lost among the tool calls.
    if (read && e.props.tool === MESSAGE_TOOL && groupOf.get(e.requestId) === undefined) {
      const message = readMessage(e.props.input)
      const text = message?.text.trim() ?? ''
      note($, view, e.requestId, e, text !== '')
      see($, view, e.requestId, 'marked')
      if (text !== '' && !hasSeenMark) {
        hasSeenMark = true
        $.ui.invalidate('ui.render')
      }
      if (text === '') {
        const { Box } = $.ui.resolve(e)
        return <Box />
      }
      return spanRows($, e, [{ kind: 'message', text, isOpen: message?.isWhole !== true }], '● ', null, inboxHead($, e, inbox, e.props.tool_use_id))
    }
    if (isSpawn(e.props.tool)) {
      spawns.add(e.props.tool_use_id)
    }
    const group = groupOf.get(e.requestId)
    if (group === undefined) {
      // Most tools can be drawn empty by a lower hook (notably edits);
      // sminos always gives a standalone MessageAgent call a line.
      note($, view, e.requestId, e, e.props.tool === 'MessageAgent')
      see($, view, e.requestId, read ? 'marked' : 'record')
    }
    if (!read && isDeferred(e, group ?? e.requestId)) {
      const { Box } = $.ui.resolve(e)
      return <Box />
    }
    if (!isFolding() || (read && (group === undefined || !expanded.has(group) || !unfolded.has(runStart(view.order, view.rowOf, group))))) {
      return next(e)
    }
    if (group !== undefined) {
      return recordRow($, e, next, view, { id: group, opens: false, closes: lastOf.get(group) === e.requestId })
    }
    return recordRow($, e, next, view, { closes: e.props.output === undefined && !e.props.isInterrupted && !(e.props.isRunning && pills.has(e.requestId)) })
  })

  // A group's own id changes while it forms, so the row is known by its
  // first call's, which does not. Unfolded, the group draws as the
  // transcript does, one count line: each call in its place would be the
  // ctrl+o form, its whole output inline. Where the engine expands it
  // itself (`--verbose`, the ctrl+o transcript) each call is a row of its
  // own that finds the group's run by `groupOf`, never through the order: a
  // group expands and collapses as the view changes, and a call added to
  // the order late would land after rows that drew since, or stay in it
  // with no row to draw once the group collapses again. The last call
  // draws the run's end in the group's place, and when a call joins the
  // group the row that drew it is asked for again. A call that drew as a row
  // of its own before a group held it (a client's lone call) is one row with
  // the group from then on (`joinGroup`), and is asked again, to draw as the
  // group's.
  on('ui.render', { component: 'ToolGroup' }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    const id = `${GROUP}${e.props.calls[0]?.tool_use_id ?? groupKey(e.requestId)}`
    const calls = e.props.calls.flatMap((call) => (call.tool_use_id ? [call.tool_use_id] : []))
    const held = new Set(calls)
    let isReleased = false
    let isSwapped = false
    const prev = groupByRequest.get(e.requestId)
    // Only transfer or drop `prev` if this request still owns it; another
    // request may have taken over the same first call during regrouping.
    if (prev !== undefined && prev !== id && view.requestIds.get(prev) === e.requestId) {
      const prevMembers = membersOf.get(prev)
      if (prevMembers !== undefined && [...prevMembers].some((call) => !held.has(call))) {
        isReleased = true
      }
      const wasOpen = unfolded.has(prev)
      isSwapped = dropGroup(prev)
      if (isSwapped) {
        if (wasOpen) unfolded.add(id)
        // Clear any stale outgoing link on the returning id before redirecting
        // `prev` to it, so a round trip (A -> B -> A) cannot form a cycle in `heldBy`.
        view.heldBy.delete(id)
        view.heldBy.set(prev, id)
      }
    }
    if (drawsApart(view, id, 'ToolGroup', e.props.calls[0]?.tool ?? '')) {
      if (groupByRequest.get(e.requestId) === id) {
        groupByRequest.delete(e.requestId)
      }
      if (isReleased || (isSwapped && isFolding())) {
        $.ui.invalidate('ui.render')
      }
      return next(e)
    }
    // Clear any stale outgoing link on an active group id and retire any prior
    // request's mapping when this request takes over `id`.
    view.heldBy.delete(id)
    const prevOwner = view.requestIds.get(id)
    if (prevOwner !== undefined && prevOwner !== e.requestId && groupByRequest.get(prevOwner) === id) {
      groupByRequest.delete(prevOwner)
    }
    groupByRequest.set(e.requestId, id)
    view.requestIds.set(id, e.requestId)
    if (e.props.isExpanded) {
      expanded.add(id)
    } else {
      expanded.delete(id)
    }
    note($, view, id, e, calls.length > 0 && !e.props.isExpanded)
    // A group can let a call go: a resume's first frame groups every call of
    // a turn, a message's included, then draws the message as a row of its
    // own. A call let go stands in no group, or its row is the engine's; one
    // now held by a group under a new first call leaves its old group behind.
    for (const call of membersOf.get(id) ?? []) {
      if (!held.has(call) && groupOf.get(call) === id) {
        groupOf.delete(call)
        isReleased = true
        // A call the group took up (`joinGroup`) is its own row again: its controls act on it.
        if (view.heldBy.get(call) === id) {
          view.heldBy.delete(call)
        }
      }
    }
    let isDropped = false
    for (const call of held) {
      if (groupOf.get(call) !== undefined && groupOf.get(call) !== id) {
        isDropped = leaveGroup(call) || isDropped
      }
    }
    const isJoined = joinGroup(view, id, calls)
    see($, view, id, 'record')
    membersOf.set(id, held)
    let last: string | undefined
    for (const call of e.props.calls) {
      if (call.tool_use_id) {
        groupOf.set(call.tool_use_id, id)
        last = call.tool_use_id
        if (isSpawn(call.tool)) {
          spawns.add(call.tool_use_id)
        }
      }
    }
    // A released call may have already drawn as grouped, even in the full transcript.
    if (isReleased || ((isJoined || isDropped || isSwapped) && isFolding())) {
      $.ui.invalidate('ui.render')
    }
    if (last !== undefined && lastOf.get(id) !== last) {
      const moved = lastOf.has(id)
      lastOf.set(id, last)
      if (moved && e.props.isExpanded && isFolding() && unfolded.has(runStart(view.order, view.rowOf, id))) {
        $.ui.invalidate('ui.render')
      }
    }
    if (isDeferred(e, id)) {
      const { Box } = $.ui.resolve(e)
      return <Box />
    }
    return isFolding() ? recordRow($, e, next, view, { id, closes: !e.props.isExpanded && !(e.props.isActive && pills.has(id)) }) : next(e)
  })

  on('ui.render', { component: 'ToolProgress' }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    const id = groupOf.get(e.props.tool_use_id) ?? e.props.tool_use_id
    if (drawsApart(view, e.props.tool_use_id, 'ToolProgress', e.props.hint) || drawsApart(view, id, 'ToolProgress', e.props.hint) || expanded.has(id)) {
      return next(e)
    }
    if (!pills.has(id)) {
      pills.add(id)
      if (isFolding()) {
        $.ui.invalidate('ui.render')
      }
    }
    const drawn = await next(e)
    if (!isFolding() || !inRun(view.rowOf.get(id))) {
      return drawn
    }
    const start = runStart(view.order, view.rowOf, id)
    if (!unfolded.has(start) || runEnd(view.order, view.rowOf, id) !== id) {
      return drawn
    }
    const { Box } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        {drawn}
        <Box paddingLeft={2} marginTop={1}>{control($, e, { key: TOGGLE, label: 'fold to report', mark: FOLD, onPress: () => toggle(view, start) })}</Box>
      </Box>
    )
  })

  // The result row shares its call's id: folded, the call's row has drawn
  // the run's button and this one draws nothing; unfolded, it is the last
  // of the two, and carries the run's end.
  on('ui.render', { component: 'ToolResult' }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    if (drawsApart(view, e.requestId, 'ToolResult', e.props.tool)) return next(e)
    // On the terminal, expanded groups draw results inline. A separate result
    // confirms the call is standalone; redraw its ToolUse even in the full
    // transcript. MAWS can draw a result inside a group of one.
    if (e.surface === 'terminal' && groupOf.get(e.requestId) !== undefined && isRead(e.props.tool)) {
      leaveGroup(e.requestId, true)
      $.ui.invalidate('ui.render')
    }
    if (isUnsent(e.props)) {
      unsent.add(e.props.tool_use_id)
    }
    const read = isRead(e.props.tool) && !unsent.has(e.props.tool_use_id)
    see($, view, e.requestId, read ? 'marked' : 'record')
    if ((read && e.props.tool === MESSAGE_TOOL) || (!read && isDeferred(e, e.requestId))) {
      // The call's row is the message, in either view; "sent" is for the model.
      const { Box } = $.ui.resolve(e)
      return <Box />
    }
    return isFolding() && !read ? recordRow($, e, next, view, { opens: false }) : next(e)
  })

  const toggleView = () => {
    isFullTranscript = !isFullTranscript
  }

  // The plugin's row of the band above the prompt: the inbox's count of
  // unread messages, the view's line, and, while the prompt replies to a
  // subagent, the line saying so.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    await started($, view, next.signal, markSeen)
    if (e.surface === 'terminal') {
      // The band is asked again on the first scroll away from the foot,
      // even for wheel scrolling. A larger window also needs more history.
      const main = e.viewport?.isFullscreen && e.props.view.agentId === undefined ? e.viewport : undefined
      scrolledBack = main !== undefined && e.props.view.isScrolledBack === true
      const rows = main && e.props.view.isScrolledBack === false ? main.rows : 0
      if (rows !== view.footRows) revealHistory($, view)
      view.footRows = rows
    }
    if (!hasSeenMark || e.props.hasSurvey) {
      return next(e)
    }

    const inner = await next(e)
    const { Box } = $.ui.resolve(e)
    const { count, view: viewLine, replying } = bandLines($, e, inbox, isFullTranscript, toggleView)

    return (
      <Box flexDirection="column">
        {inner}
        <Box marginTop={1} flexDirection="column">
          {count}
          {viewLine}
          {replying}
        </Box>
      </Box>
    )
  })

  // The band's rows stack one plugin's under another's, in the chain's order,
  // so this plugin's would stand first. On the terminal it stands last, the
  // reply's line right above the prompt; and while the ask's line
  // (`N open questions · [ answer ] [ dismiss ]`) is the last of its row, the
  // inbox's count is drawn beside it, that row moved to stand right above the
  // view's lines, which keep their place as the count comes and goes (the
  // blank line between the two plugins' rows stays). A wrapper cannot reach
  // into another plugin's row, so the
  // count sits over the stack, placed at the ask's line's end; where the line
  // is not the row's last, or the two would not fit across the band, the
  // row is only moved.
  on('ui.render', { component: 'AbovePromptList' }, async ($, e, next) => {
    if (e.surface !== 'terminal') return next(e)
    const rows = e.props.rows
    const mine = rows.find((row) => row.plugin === OWN_PLUGIN)
    if (mine === undefined) return next(e)
    const others = rows.filter((row) => row !== mine)
    const lines = bandLines($, e, inbox, isFullTranscript, toggleView)
    const ask = lines.count === null ? undefined : others.find((row) => row.plugin === ASK_PLUGIN)
    const cells = ask === undefined ? undefined : askLineCells(ask.tree)
    if (ask === undefined || cells === undefined || cells + BESIDE_GAP + lines.countCells > e.props.bodyColumns) {
      return next({ ...e, props: { ...e.props, rows: [...others, mine] } })
    }

    const stack = await next({ ...e, props: { ...e.props, rows: [...others.filter((row) => row !== ask), ask] } })
    const { Box } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        <Box>
          {stack}
          <Box position="absolute" bottom={0} left={cells + BESIDE_GAP}>
            {lines.count}
          </Box>
        </Box>
        <Box marginTop={1} flexDirection="column">
          {lines.view}
          {lines.replying}
        </Box>
      </Box>
    )
  })

  // A press runs the button's own closure beneath this hook; the redraw
  // follows it so the transcript reflects the state the closure left. A fold
  // of a run whose first row has its top out of the window then brings that
  // row into view. The person presses `‹ fold to report` at the run's end,
  // so the run's rows above the window fold while off it, where the
  // fullscreen transcript holds each at the height it had and lets go of it as
  // it scrolls back in at the window's top edge, the transcript jumping down
  // by as much each time; with the run's first row in the window, every row
  // that folds stands in it or below it. A run whose first row's top is in the
  // window is left where it is: any reveal, even one that moves nothing, stops
  // the transcript following new output at its bottom.
  on('ui.press', { element: TOGGLE }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    view.folded = undefined
    const result = await next(e)
    $.ui.invalidate('ui.render')
    const folded = view.folded
    view.folded = undefined
    if (folded !== undefined && e.surface === 'terminal' && isTopOut(view.shown.get(folded))) {
      const shown = await $.ui.scroll({ to: { requestId: view.requestIds.get(folded) ?? folded }, block: 'nearest' })
      if (shown.deny !== undefined) {
        $.ui.log(`to-human: the folded run's button could not be brought into view (${shown.deny})`, { to: 'debug' })
      }
    }
    return result
  })

  on('ui.press', { element: MODE }, async ($, e, next) => {
    if (await native($, e, setting)) return next(e)
    // Away from the foot, keep the newest visible message with the work
    // leading up to it. At the foot the terminal owns the scroll position.
    const anchor = e.surface === 'terminal' && scrolledBack ? switchAnchor(view, isFullTranscript) : undefined
    const result = await next(e)
    view.deferred.clear()
    if (isFullTranscript && e.surface === 'terminal' && view.footRows > 0) {
      view.deferred = olderInteriors(view, view.footRows)
    }
    $.ui.invalidate('ui.render')
    if (anchor !== undefined) await $.ui.scroll({ to: { requestId: anchor }, block: 'end' })
    return result
  })

  // A plain click on a span's file link opens it in VS Code, at its line.
  on('ui.press', { element: /^to-human-links:/ }, async ($, e, next) => {
    const url = e.link === undefined ? undefined : editorUrl(e.link.href)
    if (url !== undefined) {
      const opened = await $.process.run(['open', url]).catch(() => undefined)
      if (opened?.exitCode !== 0) $.ui.toast(`could not open ${url} in VS Code`)
    }
    return next(e)
  })

  // The summary lines of file changes, beneath every hook above, so they draw
  // wherever the view hands a row on to be drawn as the engine would.
  registerEdits(on, view, () => hasSeenMark)

  // The run tracker, which follows the rows as they are kept and publishes
  // what each fold's button reads (`foldLabel`).
  registerFolds(on, view, () => hasSeenMark)

  // The inbox: which messages the person has read, and their replies to subagents.
  registerInbox(on, view, inbox, setting)
}
