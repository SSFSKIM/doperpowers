import type { EngineInterface, On } from 'claude-code'

import type { InboxEntry, StoredInbox } from '../../types/to-human'
import { followOwn } from './folds'
import { MESSAGE_TOOL, REPLY_LINE, relayedRow, replyText, rowKey } from './message'
import type { RelayedData, ReplyData } from './message'
import { TYPED, keepMain, native } from './to-human'
import type { Setting, View } from './to-human'

/**
 * The inbox: when unread tracking is enabled (`ENABLE_INBOX_READS=1`, or
 * toggled on in-session with `/inbox [on|off]`), every message the person is
 * sent — a main-session message through the tool or a subagent's relayed one
 * (message.tsx) — is unread until they deal with it, and the band above the
 * prompt counts the unread (the view draws the band and each message's buttons,
 * to-human.tsx). Unread tracking defaults to off (`ENABLE_INBOX_READS=0`), so
 * short sessions carry no unread band, `[ read ]` buttons, inbox file writes,
 * or empty-prompt key overrides; subagent `[ reply ]` stays available in every
 * interactive terminal session either way.
 *
 * When unread tracking is on, the rules are the owner's (design
 * docs/doperpowers/specs/2026-12-12-inbox-design.md):
 * - the person's own prompt (`TYPED`: Enter, or a Remote Control client's)
 *   reads every main-session message sent before it;
 * - `[ read ]` on a main-session message reads it and every one before it;
 * - a subagent's message is read only by its own `[ read ]`, a reply to it,
 *   or `read all`.
 * The band's `[ next ]` brings each unread message into view in turn, and
 * its `[ read all ]` reads them all. On an empty prompt, while any is unread,
 * Enter is `[ read all ]` (except while replying to a subagent, where an empty
 * Enter does nothing) and ctrl+L (which clears a prompt that holds text) is
 * `[ next ]`; with text in it, or nothing unread, both keys are the engine's.
 * A message sent before unread tracking was enabled for the session was never
 * in it, and draws as it always has.
 *
 * `[ reply ]` turns the prompt to a subagent: the next Enter sends the draft
 * there instead of to the main session (`deliverReply`), headed by
 * `REPLY_LINE` (the engine hands a plugin's send to the subagent as its
 * coordinator's words), and Escape turns it back. A subagent that has
 * finished is resumed from its transcript with the reply, as SendMessage
 * resumes one; its new report reaches the main session as any report does.
 * The reply is kept in main as a `REPLY` row no model reads. The Enter is
 * taken as a key (`ui.key`) where the draft holds only what was typed: no row
 * but the reply's. A draft holding a paste's or an image's placeholder goes on
 * to its submission, the one place the paste is expanded, and is dropped there
 * (`prompt.submit`), which leaves the engine's `Prompt dropped by a hook` line
 * beside the reply (live, 2.1.346: the drop's reason shown, the draft put back
 * expanded, a fill after it clears it).
 *
 * The state is the session's file (`StoredInbox`, under the configuration's
 * `to-human/inbox/`), read as the module starts and as a conversation is
 * cleared, resumed or forked, and written as unread state or `/inbox` changes.
 */

/** Environment variable that enables inbox unread tracking by default (`0` / unset = off, `1` = on). */
export const INBOX_READS_ENV = 'ENABLE_INBOX_READS'

/** The slash command that toggles or sets inbox unread tracking for the current session. */
export const INBOX_COMMAND = 'inbox'

/** `$.state` key keeping an explicit `/inbox [on|off]` choice across reloads of the same session. */
const INBOX_READS_STATE = { plugin: 'to-human', key: 'inboxReads' } as const

/** Whether an `ENABLE_INBOX_READS` value enables unread tracking (off by default). */
export function isInboxReadsEnabled(value: string | undefined): boolean {
  const normalized = value?.trim().toLowerCase()
  return normalized === '1' || normalized === 'true' || normalized === 'on'
}

/** The prefix of every inbox control's key, the band's and each message's. */
export const INBOX_KEY = 'to-human-inbox:'
export const READ_KEY = `${INBOX_KEY}read:`
export const REPLY_KEY = `${INBOX_KEY}reply:`
export const NEXT_KEY = `${INBOX_KEY}next`
export const ALL_KEY = `${INBOX_KEY}all`
export const CANCEL_KEY = `${INBOX_KEY}cancel`

/** How many read messages the file keeps beside every unread one, newest first: enough for the rows a session still draws. */
export const KEPT_READ = 200

/** What a draft holds where a paste or an image stands in it, which only its submission expands. */
const PLACEHOLDER = /\[(?:Pasted text|Image) #\d+/

/** Why a reply holding an image is not sent: a send carries text alone. */
export const IMAGE_REFUSAL = 'a reply to a subagent carries text only: take the image out of the draft to send it'

/** The engine's line for a reply taken at its submission (`prompt.submit`), after `Prompt dropped by a hook: `. */
export const droppedAs = (task: string) => `sent as your reply to subagent "${task}"`

/** What `[ reply ]` needs to send a reply to a subagent's relayed message. */
export type ReplyTarget = {
  id: string
  agentId: string
  task?: string
}

export type Inbox = {
  /** Oldest first. */
  entries: InboxEntry[]
  /** Subagent relayed rows seen in this session, keyed by row id, so `[ reply ]` works even with unread tracking off. */
  replyTargets: Map<string, ReplyTarget>
  /** Relayed row ids replied to in this process (shown as `· replied` when unread tracking is off). */
  replied: Set<string>
  /** The subagent's message the prompt replies to, while it does. */
  replyTo?: ReplyTarget
  /** The message `[ next ]` brought into view last: the next press goes on from it. */
  shown?: string
  /** The session the entries are of, once known. */
  session?: string
  /** The file's directory, read once. */
  dir?: Promise<string | undefined>
  writes: Promise<void>
  /** This registration's, in its temporary's name: two processes on one session write their own. */
  token: string
  /** False in a headless session (a script's, a MAWS launch), which no one reads at a terminal: nothing is kept there. */
  isOn: boolean
  /** Whether unread tracking, `[ read ]` buttons, the unread band and `Enter`/`ctrl+L` shortcuts are on for this session. */
  readsOn: boolean
  /** What `ENABLE_INBOX_READS` asked for at session start (`false` by default). */
  envReadsOn: boolean
  /** Explicit `/inbox on|off` choice for this session, if set. */
  readsOverride?: boolean
  /** Which read of the file is the latest (`load`): an older one that lands late changes nothing. */
  loads: number
  /** Settles once the active session's `$.state` and inbox file have been restored (`load`). */
  ready: Promise<void>
  /**
   * What this process read of the session's messages, by time: the main
   * session's up to `mainReadAt` (a prompt, a main message's `[ read ]`),
   * every one up to `allReadAt` (`[ read all ]`). Put again over what the
   * file brings, should a read come before the file landed.
   */
  mainReadAt?: number
  allReadAt?: number
}

export const newInbox = (): Inbox => ({
  entries: [],
  replyTargets: new Map(),
  replied: new Set(),
  writes: Promise.resolve(),
  token: Math.random().toString(36).slice(2, 10) || 'tmp',
  isOn: true,
  readsOn: false,
  envReadsOn: false,
  loads: 0,
  ready: Promise.resolve(),
})

/** Remembers a subagent's relayed row as a reply target, so `[ reply ]` works even with unread tracking off. */
export function rememberReplyTarget(inbox: Inbox, target: ReplyTarget) {
  inbox.replyTargets.set(target.id, target)
}

/** A `ui.key` hook's key goes on by itself 50 ms after it is raised; a draft read later than this is left to the submission, so a reply is sent once. */
export const KEY_READ_MS = 30

/** The entry a drawn row is: a call's by its id, a relayed row's by its id's first 24 characters (`rowKey`). */
export const entryOf = (inbox: Inbox, id: string) => inbox.entries.find((entry) => entry.id === id || rowKey(entry.id) === rowKey(id))

export const unreadOf = (inbox: Inbox) => inbox.entries.filter((entry) => entry.read !== true)

/**
 * What `$.ui.scroll` brings a message into view by: a call's row by its id, a
 * relayed row by its kept row's id alone, though its render hook is asked
 * under `row:` and the id (measured on 2.1.346: `row:` is `nothing drawn
 * under that requestId`).
 */
export const requestIdOf = (entry: InboxEntry) => entry.id

/**
 * The unread message `[ next ]` brings into view: the first after the one it
 * brought last (`shown`), in the order they were sent, else the oldest.
 */
export function nextOf(entries: readonly InboxEntry[], shown: string | undefined): InboxEntry | undefined {
  const after = shown === undefined ? -1 : entries.findIndex((entry) => entry.id === shown)
  return entries.find((entry, at) => at > after && entry.read !== true) ?? entries.find((entry) => entry.read !== true)
}

/** Adds a message, once; whether it was new. */
export function addEntry(entries: InboxEntry[], entry: InboxEntry): boolean {
  if (entries.some((known) => known.id === entry.id)) return false
  entries.push(entry)
  entries.sort((a, b) => a.at - b.at)
  return true
}

/** Reads every main-session message sent at `at` or before; whether any was unread. */
export function readThrough(entries: InboxEntry[], at: number): boolean {
  let isChanged = false
  for (const entry of entries) {
    if (entry.kind === 'main' && entry.at <= at && entry.read !== true) {
      entry.read = true
      isChanged = true
    }
  }
  return isChanged
}

/** Marks one message read: a main-session one with every one before it, a subagent's alone. */
export function readEntry(entries: InboxEntry[], id: string): boolean {
  const entry = entries.find((known) => known.id === id)
  if (entry === undefined) return false
  if (entry.kind === 'main') return readThrough(entries, entry.at)
  if (entry.read === true) return false
  entry.read = true
  return true
}

export function readAll(entries: InboxEntry[]): boolean {
  const unread = entries.filter((entry) => entry.read !== true)
  unread.forEach((entry) => (entry.read = true))
  return unread.length > 0
}

/** A subagent's message replied to, which reads it. */
export function markReplied(entries: InboxEntry[], id: string): boolean {
  const entry = entries.find((known) => known.id === id)
  if (entry === undefined || (entry.read === true && entry.replied === true)) return false
  entry.read = true
  entry.replied = true
  return true
}

/**
 * Two copies of a session's inbox as one: every message either holds, read or
 * replied to where either says so, oldest first, every unread one and the
 * `KEPT_READ` newest read ones kept.
 */
export function mergedEntries(own: readonly InboxEntry[], theirs: readonly InboxEntry[]): InboxEntry[] {
  const byId = new Map<string, InboxEntry>()
  for (const entry of [...theirs, ...own]) {
    const known = byId.get(entry.id)
    byId.set(entry.id, {
      ...(known ?? {}),
      ...entry,
      ...((known?.read === true || entry.read === true) && { read: true }),
      ...((known?.replied === true || entry.replied === true) && { replied: true }),
    })
  }
  const all = [...byId.values()].sort((a, b) => a.at - b.at)
  const read = all.filter((entry) => entry.read === true)
  const dropped = new Set(read.slice(0, Math.max(0, read.length - KEPT_READ)))
  return all.filter((entry) => !dropped.has(entry))
}

/** What a session's inbox file holds, or undefined for none it can read. */
export function storedInbox(text: string): { entries: InboxEntry[]; reads?: boolean } | undefined {
  try {
    const stored = JSON.parse(text) as Partial<StoredInbox>
    if (stored.shape !== 1 || !Array.isArray(stored.entries)) return undefined
    const entries = stored.entries.filter(
      (entry): entry is InboxEntry =>
        typeof entry === 'object' &&
        entry !== null &&
        typeof entry.id === 'string' &&
        (entry.kind === 'main' || entry.kind === 'subagent') &&
        typeof entry.at === 'number' &&
        (entry.kind === 'main' || typeof entry.agentId === 'string'),
    )
    return typeof stored.reads === 'boolean' ? { entries, reads: stored.reads } : { entries }
  } catch {
    return undefined
  }
}

/** The entries a file holds, or undefined for none it can read. */
export function storedEntries(text: string): InboxEntry[] | undefined {
  return storedInbox(text)?.entries
}

/** The directory of the sessions' files, under the configuration's `to-human/inbox/`; undefined where there is no configuration directory. */
function dirOf($: EngineInterface, inbox: Inbox): Promise<string | undefined> {
  inbox.dir ??= (async () => {
    const [configured, home] = await Promise.all([$.env.get('CLAUDE_CONFIG_DIR'), $.env.get('HOME')])
    const config = configured || (home ? `${home}/.claude` : undefined)
    return config === undefined ? undefined : `${config}/to-human/inbox`
  })().catch(() => undefined)
  return inbox.dir
}

async function readStored($: EngineInterface, path: string): Promise<{ entries: InboxEntry[]; reads?: boolean } | undefined> {
  if (!(await $.fs.exists(path))) return undefined
  const stored = storedInbox(await $.fs.read(path))
  if (stored === undefined) $.ui.log(`to-human: ${path} holds no inbox it can read`, { to: 'debug' })
  return stored
}

/**
 * Takes up the inbox of the session `session` names (this one when undefined):
 * restores any `/inbox [on|off]` choice for this session (from `$.state` across
 * reloads, or the file across `/resume`), merges what the file holds into what
 * the module holds of the same session, and drops another session's entries.
 * Old files are removed on the way.
 */
async function load($: EngineInterface, inbox: Inbox, session?: string) {
  const load = (inbox.loads += 1)
  try {
    if (session !== undefined && adopt(inbox, session)) $.ui.invalidate('ui.render')
    const id = session ?? (await $.session.id())
    if (load !== inbox.loads) return
    if (adopt(inbox, id)) $.ui.invalidate('ui.render')
    const wasReadsOn = inbox.readsOn
    const keptState = await $.state.get(INBOX_READS_STATE).catch(() => undefined)
    if (load !== inbox.loads || inbox.session !== id) return
    if (inbox.readsOverride === undefined && keptState?.value?.session === id) {
      inbox.readsOverride = keptState.value.enabled
      inbox.readsOn = keptState.value.enabled
      if (typeof keptState.value.allReadAt === 'number') {
        inbox.allReadAt = Math.max(inbox.allReadAt ?? keptState.value.allReadAt, keptState.value.allReadAt)
      }
    }
    const dir = await dirOf($, inbox)
    let stored: { entries: InboxEntry[]; reads?: boolean } | undefined
    if (dir !== undefined) {
      stored = await readStored($, `${dir}/${id}.json`)
      if (load !== inbox.loads || inbox.session !== id) return
      if (stored !== undefined) {
        if (inbox.readsOverride === undefined && stored.reads !== undefined) {
          inbox.readsOn = stored.reads
        }
        inbox.entries = mergedEntries(inbox.entries, stored.entries)
        if (inbox.mainReadAt !== undefined) readThrough(inbox.entries, inbox.mainReadAt)
        if (inbox.allReadAt !== undefined) inbox.entries.filter((entry) => entry.at <= (inbox.allReadAt as number)).forEach((entry) => (entry.read = true))
      }
      void prune($, dir)
    }
    if (inbox.readsOn !== wasReadsOn || (inbox.readsOn && stored?.entries.some((entry) => entry.read !== true) === true)) {
      $.ui.invalidate('ui.render')
    }
  } catch (error) {
    $.ui.log(`to-human: the session's inbox could not be read (${String(error)})`, { to: 'debug' })
  }
}

/**
 * The inbox is the session `id`'s from now on: switching from another session
 * drops its entries, reply targets and overrides and resets `readsOn` to the
 * environment default. Returns whether visible inbox UI changed.
 */
function adopt(inbox: Inbox, id: string): boolean {
  if (inbox.session === id) return false
  if (inbox.session === undefined) {
    inbox.session = id
    return false
  }
  const hadVisual = inbox.readsOn || inbox.replyTo !== undefined
  inbox.entries = []
  inbox.replyTargets.clear()
  inbox.replied.clear()
  inbox.replyTo = undefined
  inbox.shown = undefined
  inbox.mainReadAt = undefined
  inbox.allReadAt = undefined
  inbox.readsOverride = undefined
  inbox.readsOn = inbox.envReadsOn
  inbox.session = id
  return hadVisual
}

/** Reads the main session's messages up to `at`, and remembers it (`mainReadAt`); whether any was unread. */
function readMain(inbox: Inbox, at: number): boolean {
  inbox.mainReadAt = Math.max(inbox.mainReadAt ?? at, at)
  return readThrough(inbox.entries, at)
}

/** Removes the sessions' files older than 30 days, and a temporary a write that died left. */
async function prune($: EngineInterface, dir: string) {
  try {
    if (await $.fs.exists(dir)) await $.process.run(['find', dir, '-type', 'f', '(', '-name', '*.json', '-o', '-name', '*.tmp', ')', '-mtime', '+30', '-delete'])
  } catch (error) {
    $.ui.log(`to-human: the old inbox files could not be removed (${String(error)})`, { to: 'debug' })
  }
}

/** Starts restoring the session's inbox and records the promise callers await before reading `readsOn`. */
function startLoad($: EngineInterface, inbox: Inbox, session?: string) {
  inbox.ready = load($, inbox, session)
}

/**
 * Keeps the inbox in the session's file, after any write before it: the file
 * read again and merged (`mergedEntries`), written to a temporary beside it
 * and moved over it in one step, so a reader finds one whole write.
 */
function keep($: EngineInterface, inbox: Inbox) {
  const known = inbox.session
  const own = inbox.entries.map((entry) => ({ ...entry }))
  const ownOverride = inbox.readsOverride
  const ownAllReadAt = inbox.allReadAt
  inbox.writes = inbox.writes
    .then(async () => {
      // A change before the start's read named the session (a module that starts mid-turn) names it here.
      const session = known ?? (inbox.session ??= await $.session.id())
      const dir = await dirOf($, inbox)
      if (dir === undefined) return
      const path = `${dir}/${session}.json`
      const existing = await readStored($, path)
      const merged = mergedEntries(own, existing?.entries ?? [])
      if (ownAllReadAt !== undefined) {
        for (const entry of merged) {
          if (entry.at <= ownAllReadAt) entry.read = true
        }
      }
      const reads = ownOverride !== undefined ? ownOverride : existing?.reads
      const stored: StoredInbox = reads === undefined ? { shape: 1, entries: merged } : { shape: 1, reads, entries: merged }
      const temporary = `${path}.${inbox.token}.tmp`
      await $.fs.write(temporary, `${JSON.stringify(stored)}\n`)
      const moved = await $.process.run(['mv', '-f', temporary, path])
      if (moved.exitCode !== 0) throw new Error(`the move over it failed (${moved.stderr.trim() || `exit ${moved.exitCode}`})`)
    })
    .catch((error: unknown) => $.ui.log(`to-human: the inbox could not be kept in the session's file (${String(error)})`, { to: 'debug' }))
}

/** The inbox changed: kept, and the band and the messages drawn again. */
function changed($: EngineInterface, inbox: Inbox) {
  keep($, inbox)
  $.ui.invalidate('ui.render')
}

/**
 * Sends the person's reply to the subagent `target` is a message of, run once
 * the hook that took the Enter has answered (`$.clock.after`): the prompt
 * emptied, the reply sent under `REPLY_LINE`, then kept in main as a `REPLY`
 * row, placed by the view and followed by the run tracker as the message mod's
 * relayed rows are (a plugin's own append reaches none of its own hooks). One
 * not delivered goes back into the prompt, which still replies, and a toast
 * says why.
 */
async function deliverReply($: EngineInterface, view: View, inbox: Inbox, target: ReplyTarget, text: string) {
  const task = target.task ?? 'a subagent'
  // The conversation the reply was typed in: one cleared, resumed or forked meanwhile is another's, which it does not touch.
  const session = inbox.session
  await $.prompt.fill({ text: '', mode: 'replace' }).catch(() => undefined)
  let reason: string | undefined
  try {
    const sent = await $.session.send({ to: { agentId: target.agentId }, text: `${REPLY_LINE}\n\n${text}` })
    reason = sent.isDelivered ? undefined : sent.reason
  } catch (error) {
    reason = String(error)
  }
  if (inbox.session !== session) {
    if (reason !== undefined) $.ui.toast(`Your reply did not reach subagent "${task}" (${reason}): ${previewOf(text)}`)
    $.ui.log(`to-human: a reply ${reason === undefined ? 'was sent' : `failed (${reason})`} as the conversation changed; it is not kept in the new one`, { to: 'debug' })
    return
  }
  if (reason !== undefined) {
    // Back in the prompt only where it still replies to this subagent and holds nothing typed since.
    const box = inbox.replyTo?.id === target.id ? await $.prompt.read().catch(() => undefined) : undefined
    const filled = box !== undefined && box.text.trim() === '' && (await $.prompt.fill({ text, mode: 'replace' }).then((r) => r.isFilled, () => false))
    $.ui.toast(
      filled
        ? `Your reply did not reach subagent "${task}" (${reason}); it is back in the prompt.`
        : `Your reply did not reach subagent "${task}" (${reason}): ${previewOf(text)}`,
    )
    return
  }
  if (inbox.replyTo?.id === target.id) inbox.replyTo = undefined
  inbox.replied.add(target.id)
  const updated = markReplied(inbox.entries, target.id)
  if (inbox.readsOn && updated) {
    changed($, inbox)
  } else {
    $.ui.invalidate('ui.render')
  }
  try {
    const data: ReplyData = { to: task, agentId: target.agentId, replyTo: target.id }
    const kept = await $.session.append({ message: { type: 'system', name: 'to-human.reply', content: [{ type: 'text', text: replyText(task, text) }], data } })
    if (kept.deny !== undefined) throw new Error(kept.deny)
    if (inbox.session !== session) return
    const row = { door: 'note', origin: { kind: 'plugin', name: 'to-human' }, uuid: kept.uuid, message: kept.message } as const
    keepMain($, view, row)
    followOwn($, row)
  } catch (error) {
    $.ui.log(`to-human: a reply was sent but could not be kept in the main conversation (${String(error)})`, { to: 'debug' })
  }
}

/** A failed reply's text in a toast, where it cannot go back into the prompt: its start, on one line. */
const previewOf = (text: string) => {
  const line = text.replace(/\s+/g, ' ').trim()
  return line.length > 80 ? `"${line.slice(0, 79)}…"` : `"${line}"`
}

const NOTHING_UNREAD = 'No unread messages.'

/**
 * `[ next ]`: the next unread message brought into view (`nextOf`). The scroll
 * is asked before this returns, so that a key's hook, which has 50 ms, asks it
 * while it answers the person's key, and is not waited on.
 */
function showNext($: EngineInterface, inbox: Inbox): Promise<void> {
  const target = nextOf(inbox.entries, inbox.shown)
  if (target === undefined) {
    $.ui.toast(NOTHING_UNREAD)
    return Promise.resolve()
  }
  inbox.shown = target.id
  return $.ui.scroll({ to: { requestId: requestIdOf(target) }, block: 'start' }).then((shown) => {
    if (shown.deny !== undefined) $.ui.toast(`That unread message is not in the transcript as drawn now (${shown.deny}).`)
  })
}

/**
 * `[ read all ]`: every message read. With none unread it does nothing, so
 * that a press while the session's file is still being read sets no cutoff
 * that would read what the file brings.
 */
function readEverything($: EngineInterface, inbox: Inbox) {
  if (unreadOf(inbox).length === 0) return
  inbox.allReadAt = Date.now()
  if (readAll(inbox.entries)) changed($, inbox)
}

/** Whether the person has a message to read: unread tracking is on and the band's count is drawn. */
const hasUnread = (inbox: Inbox) => inbox.isOn && inbox.readsOn && unreadOf(inbox).length > 0

/** A press on one of the inbox's controls, after its own (empty) closure ran. */
async function pressed($: EngineInterface, inbox: Inbox, element: string) {
  if (element === CANCEL_KEY) {
    inbox.replyTo = undefined
    $.ui.invalidate('ui.render')
    return
  }
  if (element.startsWith(REPLY_KEY)) {
    const id = element.slice(REPLY_KEY.length)
    const entry = inbox.entries.find((known) => known.id === id)
    const target: ReplyTarget | undefined =
      entry?.kind === 'subagent' && entry.agentId !== undefined
        ? { id: entry.id, agentId: entry.agentId, ...(entry.task !== undefined && { task: entry.task }) }
        : inbox.replyTargets.get(id)
    if (target !== undefined) {
      inbox.replyTo = target
      $.ui.invalidate('ui.render')
    }
    return
  }
  if (!inbox.readsOn) return
  if (element === NEXT_KEY) {
    await showNext($, inbox)
    return
  }
  if (element === ALL_KEY) {
    readEverything($, inbox)
    return
  }
  if (element.startsWith(READ_KEY)) {
    const entry = inbox.entries.find((known) => known.id === element.slice(READ_KEY.length))
    if (entry?.kind === 'main' ? readMain(inbox, entry.at) : entry !== undefined && readEntry(inbox.entries, entry.id)) changed($, inbox)
  }
}

/** Handles `/inbox [on|off|status]`: toggles or sets unread tracking for this session. */
async function runInboxCommand($: EngineInterface, inbox: Inbox, args: string, beforeSession: string | undefined, beforeLoads: number) {
  if (!inbox.isOn) {
    $.ui.toast('Inbox reads are only available in interactive terminal sessions.')
    return
  }
  if (inbox.loads !== beforeLoads || (beforeSession !== undefined && inbox.session !== beforeSession)) return
  await inbox.ready
  if (!inbox.isOn || inbox.loads !== beforeLoads || (beforeSession !== undefined && inbox.session !== beforeSession)) return
  const session = inbox.session ?? (await $.session.id().catch(() => undefined))
  if (!inbox.isOn || inbox.loads !== beforeLoads || (beforeSession !== undefined && inbox.session !== beforeSession)) return
  if (session !== undefined && inbox.session === undefined) inbox.session = session

  const arg = args.trim().toLowerCase()
  if (arg === 'status') {
    $.ui.toast(
      inbox.readsOn
        ? 'Inbox reads: on (Enter: read all, ctrl+L: next).'
        : 'Inbox reads: off (run /inbox on to enable).',
    )
    return
  }
  let nextEnabled: boolean
  if (arg === '') {
    nextEnabled = !inbox.readsOn
  } else if (arg === 'on' || arg === '1' || arg === 'true' || arg === 'enable') {
    nextEnabled = true
  } else if (arg === 'off' || arg === '0' || arg === 'false' || arg === 'disable') {
    nextEnabled = false
  } else {
    $.ui.toast('Usage: /inbox [on|off|status]')
    return
  }
  const wasOn = inbox.readsOn
  if (!wasOn && nextEnabled) {
    // Forward-only activation: pre-existing entries (including any merged from disk
    // or left over from before `/inbox off`) do not resurface as a stale backlog.
    const now = Date.now()
    inbox.allReadAt = Math.max(inbox.allReadAt ?? now, now)
    readAll(inbox.entries)
  }
  inbox.readsOverride = nextEnabled
  inbox.readsOn = nextEnabled
  // Snapshot the session's file update synchronously before yielding to `$.state.set`.
  keep($, inbox)
  $.ui.invalidate('ui.render')
  if (session !== undefined) {
    const stateValue = inbox.allReadAt === undefined ? { session, enabled: nextEnabled } : { session, enabled: nextEnabled, allReadAt: inbox.allReadAt }
    await $.state.set(INBOX_READS_STATE, stateValue).catch(() => undefined)
  }
  $.ui.toast(
    nextEnabled
      ? wasOn
        ? 'Inbox reads already enabled.'
        : 'Inbox reads enabled for this session (Enter: read all, ctrl+L: next).'
      : wasOn
        ? 'Inbox reads disabled for this session.'
        : 'Inbox reads already disabled.',
  )
}

/** Registers the inbox's hooks; the view draws what they keep (`inbox`). */
export function registerInbox(on: On, view: View, inbox: Inbox, setting?: Setting) {
  // Each load of the module raises this, the first and every reload.
  on('session.start', { cwd: /^/ }, async ($, e, next) => {
    inbox.isOn = e.isInteractive
    if (inbox.isOn) {
      const raw = await $.env.get('ENABLE_INBOX_READS').catch(() => undefined)
      inbox.envReadsOn = isInboxReadsEnabled(raw)
      if (inbox.readsOverride === undefined) inbox.readsOn = inbox.envReadsOn
      try {
        await $.command.register({
          name: INBOX_COMMAND,
          description: 'Toggle or set inbox unread tracking (on or off).',
          argumentHint: '[on|off]',
          immediate: true,
        })
      } catch (error) {
        $.ui.log(`to-human: /${INBOX_COMMAND} could not be registered (${String(error)})`, { to: 'debug' })
      }
      startLoad($, inbox)
    }
    return next(e)
  })

  // A cleared, resumed or forked conversation is another session's inbox.
  on('classic.SessionStart', { source: /^(?:clear|resume|fork)$/ }, async ($, e, next) => {
    if (inbox.isOn) startLoad($, inbox, e.session_id)
    return next(e)
  })

  // `/inbox [on|off|status]`: toggle or set unread tracking for this session.
  on('command.run', { command: INBOX_COMMAND }, async ($, e, next) => {
    const beforeSession = inbox.session
    const beforeLoads = inbox.loads
    if (setting !== undefined && (await native($, e, setting))) return next(e)
    await runInboxCommand($, inbox, e.args, beforeSession, beforeLoads)
    return {}
  })

  // Each message sent: restore session state before dispatching so nothing
  // awaits between `message.tsx`'s append and the outer view/fold hooks that
  // place it (message.tsx's ordering invariant). A subagent's relayed row is
  // always remembered for `[ reply ]`; unread entries are tracked only while
  // `inbox.readsOn` is true.
  on('tool.call', { tool: MESSAGE_TOOL }, async ($, e, next) => {
    const beforeSession = inbox.session
    const beforeLoads = inbox.loads
    if (inbox.isOn) await inbox.ready
    const result = await next(e)
    if (!inbox.isOn || result.deny !== undefined || result.isError === true) return result
    if (inbox.loads !== beforeLoads || (beforeSession !== undefined && inbox.session !== beforeSession)) return result
    try {
      const at = Date.now()
      if (e.agentId === undefined) {
        const entry: InboxEntry = { id: e.tool_use_id, kind: 'main', at }
        if ((inbox.mainReadAt !== undefined && at <= inbox.mainReadAt) || (inbox.allReadAt !== undefined && at <= inbox.allReadAt)) {
          entry.read = true
        }
        if (inbox.readsOn && addEntry(inbox.entries, entry)) changed($, inbox)
      } else {
        const row = relayedRow(e.tool_use_id)
        if (row !== undefined) {
          const data = row.message.data as Partial<RelayedData> | undefined
          rememberReplyTarget(inbox, { id: row.uuid, agentId: e.agentId, ...(data?.from !== undefined && { task: data.from }) })
          const entry: InboxEntry = { id: row.uuid, kind: 'subagent', at, agentId: e.agentId, ...(data?.from !== undefined && { task: data.from }) }
          if (inbox.allReadAt !== undefined && at <= inbox.allReadAt) entry.read = true
          if (inbox.readsOn && addEntry(inbox.entries, entry)) changed($, inbox)
        }
      }
    } catch (error) {
      $.ui.log(`to-human: a message could not be put in the inbox (${String(error)})`, { to: 'debug' })
    }
    return result
  })

  // While the prompt replies, its submission goes to the subagent; otherwise
  // the person's own prompt reads the main session's messages sent before it.
  on('prompt.submit', { text: /^/ }, async ($, e, next) => {
    const target = inbox.replyTo
    if (target !== undefined && e.origin.kind === 'composer' && e.command === undefined && e.isMeta === undefined) {
      if ((e.attachments?.length ?? 0) > 0) return { drop: IMAGE_REFUSAL }
      const text = e.text
      $.clock.after(0, () => void deliverReply($, view, inbox, target, text))
      return { drop: droppedAs(target.task ?? 'a subagent') }
    }
    const at = Date.now()
    const result = await next(e)
    if (inbox.isOn && result.drop === undefined && TYPED.has(e.origin.kind) && readMain(inbox, at) && inbox.readsOn) changed($, inbox)
    return result
  })

  // Enter on an empty prompt, while a message is unread (and not replying to a
  // subagent), is `[ read all ]`. Enter while the prompt replies: a draft of
  // typed text alone is taken here, before it is submitted; a command, or a
  // draft holding a placeholder, goes on.
  on('ui.key', { component: 'Prompt', key: 'return' }, async ($, e, next) => {
    const target = inbox.replyTo
    const isUnread = hasUnread(inbox)
    if ((target === undefined && !isUnread) || e.ctrl || e.shift || e.meta || e.action !== 'chat:submit') return next(e)
    const asked = Date.now()
    const { text } = await $.prompt.read()
    // Read late, the key may have gone on to the submission already, which then sends it: passed on, it is sent once.
    if (Date.now() - asked > KEY_READ_MS) return next(e)
    // Empty, not blank: a prompt of spaces is the person's draft. While replying, an empty Enter does nothing.
    if (text === '') {
      if (target === undefined && isUnread) readEverything($, inbox)
      return {}
    }
    if (target === undefined) return next(e)
    if (text.trim() === '') return {}
    if (text.trimStart().startsWith('/') || PLACEHOLDER.test(text)) return next(e)
    $.clock.after(0, () => void deliverReply($, view, inbox, target, text))
    return {}
  })

  // Escape while the prompt replies turns it back to the main session, and does nothing else.
  on('ui.key', { component: 'Prompt', key: 'escape' }, async ($, e, next) => {
    if (inbox.replyTo === undefined) return next(e)
    inbox.replyTo = undefined
    $.ui.invalidate('ui.render')
    return {}
  })

  // ctrl+L on an empty prompt, while a message is unread, is `[ next ]`;
  // otherwise the engine's, which clears the prompt (`chat:clearInput`).
  // The scroll is asked before the hook answers: so it is the person's.
  on('ui.key', { component: 'Prompt', key: 'l', ctrl: true }, async ($, e, next) => {
    if (!hasUnread(inbox) || e.shift || e.meta) return next(e)
    const asked = Date.now()
    const { text } = await $.prompt.read()
    if (Date.now() - asked > KEY_READ_MS || text !== '') return next(e)
    void showNext($, inbox)
    return {}
  })

  // Its controls are drawn on the terminal alone (to-human.tsx).
  on('ui.press', { element: /^to-human-inbox:/ }, async ($, e, next) => {
    if (e.surface !== 'terminal') return next(e)
    const result = await next(e)
    await pressed($, inbox, e.element)
    return result
  })
}
