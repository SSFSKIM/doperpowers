import type { EngineInterface, On, ToolDescribeResult } from 'claude-code'

import type { AskSnapshot, SheetKept } from '../../types/sminos'
import { askChoiceMade, conversationAsks, deferAskToChoice, readTodayAsks, serveAsk, validateQuestions, yieldAsk } from './ask'
import type { AskInput, HeldMessage } from './ask'
import { isUnbound } from './bridge-state'
import { shutReason } from './move-gate'
import { MAIN } from './move-state'
import { questionRow, rowStateOf } from './question-row'
import { runCli } from './run'
import {
  DESCRIPTION,
  FALLBACK_KEYS,
  FENCED,
  NOT_A_VIDEO_NAME,
  INPUT_SCHEMA,
  MOVE_HELD_MS,
  MOVE_RETRY_MS,
  NOT_KNOWN,
  PLUGIN,
  RING,
  RING_DROP,
  SEAM_RETRY_MS,
  SHEET_TOOL,
  SOURCE_WAIT_MS,
  STARTING,
  VIDEO_REFUSED,
  WITHDRAWN,
  addedDirectoriesOf,
  announcement,
  answerOf,
  askedLines,
  bandLine,
  binaryRefusalOf,
  capturedOf,
  checkRefusal,
  chooseStart,
  contentTexts,
  deliveredIn,
  deliveriesHeld,
  endedNotice,
  entryProblem,
  fallbackAnswerOf,
  floorOfLines,
  floorOfMessages,
  floorOfSearch,
  floorSearchArgs,
  hasVideoName,
  foreclosedResult,
  fromToday,
  hasSubagent,
  heldKeys,
  isAdoptable,
  isInsideOf,
  isNewer,
  isRouteRow,
  isSheetCall,
  isTodayCall,
  isVideoRouteBuild,
  keysIn,
  landedSearchArgs,
  movedAsks,
  onSheetResult,
  outcomeNotice,
  parseResult,
  readInput,
  readsOwnRefusal,
  resultTextOf,
  ringHasAnswer,
  rowHead,
  rowLines,
  searchedKeys,
  sentSearchArgs,
  snapshotOf,
  surfaceOf,
  unreadClause,
  validateCall,
} from './sheet-model'
import type { Asker, ChoiceReads, Chosen, Delivered, Effects, Facts, Move, Probe, ReadSeen, Recipient, Reference, Refusal, Runner, Seam, SheetInput, StartSource, StepAnswer, Surface, TodayHeld, Verdict, View } from './sheet-model'

/**
 * The question sheet's mod (the plan
 * docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md, I8, I11 and
 * M3): the start choice, the tool under the sheet's schema, a call through a
 * step, and the drains that keep the record applied. The record is the
 * command's (`sminos sheet step`, K1): the mod orders steps and keeps the last
 * view a step answered, nothing of the sheet's own. Delivery (M4, I9): the
 * envelopes a view holds ready go by the routes that open, and land on the
 * evidence of the row that holds them; a start's and a compaction's context
 * (I10). The terminal's drawing (M5, §8.3): the line above the prompt and a
 * call's row; a resume's open asks of today's tool staged for its start's
 * import. The other readers (M6): the ask snapshot another plugin reads
 * (I13), and the projection to the project log after a step that owes it
 * (I12).
 *
 * A conversation that moves (C8: MAWS's
 * docs/doperpowers/plans/2026-12-02-question-sheet-c8-moved-conversation.md,
 * §T6): ← or `/background` forks the session X into a background session Y
 * and parks or ends X's process. Y's start finds the move and adopts X's
 * record, or falls back from it; X's module, which nothing tells, is fenced.
 * The states a process's sheet goes through, by its choice (rows) and where
 * its move stands (columns), each cell the event that leads on:
 *
 *               move: none          unsettled              adopted                 fenced
 *   sheet       a refusal or an     a pass's adoption →    a refusal (`not-keeper`, final for the
 *               unbound read →      adopted; a pass's      `fell-back`) or an      process in that
 *               fenced              fallback, the last     unbound read → fenced   session: no drain,
 *                                   pass, or none found                            reservation, hand-
 *                                   → none                                         over, band; a call
 *                                                                                  answers FENCED
 *   today       (nothing to fence)  a pass's fallback,     (today's tool keeps     —
 *                                   the last pass → none   no record)
 *   none        —                   —                      —                       —
 *
 * The choice makes `unsettled` (a fork that asked for a move and made no
 * transition; under MAWS's proof, a resume whose one look found a move it
 * could not settle), `adopted` (adoption due and nothing waiting: the start
 * adopts) or `none`; a start's `adopted` answer makes `adopted` from any column but
 * `fenced`. `adopted` is kept as `record` and `keeperGen`, the column as
 * `move` (types/sminos.d.ts); a reload resumes an unsettled fork's passes
 * from their start. The fence's read is the agents' list, before every drain
 * a check or a nudge orders and at the hop of each route that hands over from
 * one (`isBound`, `isBoundAtHop`).
 *
 * A spare (doperpowers#710): the engine's background host starts a session
 * ahead of use so that a later task starts fast, and kills it unused when it is
 * not needed. It is a session like any other but for the engine's mark, which
 * the host sets in its environment and the engine itself reads
 * (`CLAUDE_CODE_SESSION_KIND` `bg` and `CLAUDE_BG_SOURCE` `spare`; measured on
 * 2.1.335, where the mark stays after the spare is used). Its choice is made
 * as any session's, but its start is held (`SheetKept.spare`): no step is
 * ordered, so no record is made, until its first prompt or main turn uses it.
 * A move's worker is never a spare (its source is `slash`), so C8's adoption
 * and fallback see nothing of this. An engine MAWS starts ahead of use is
 * held the same way (the question sheet's C7): MAWS prestarts a New chat's
 * engine while its person types, under its proof, and one never adopted would
 * otherwise leave an empty record behind it. MAWS marks it in the engine's
 * environment (`MAWS_PRESTART` `1`), which stays once it is adopted; the
 * adopting Send gives it its first prompt at once.
 */

/** What the mod keeps in `$.state` for the process (types/sminos.d.ts). */
const KEPT = { plugin: 'sminos', key: 'sheet' } as const

/** The launch id a spawned session's engine environment holds, `SMINOS_LAUNCH` (sminos_records.LAUNCH_ENV, LAUNCH_RE). */
const LAUNCH_ID = /^[0-9a-f]{32}$/
/** An event's `cwd` is at most this long (the step refuses a longer one). */
const CWD_MAX = 4096

/** A step waits at most 10 s for the record's lock (I1), and the command starts in about 0.3 s. */
const STEP_TIMEOUT_MS = 20_000
/**
 * The wait for a call's step that copies a video (§S3, step 8): up to 256 MiB read, synced and renamed under the
 * lock (§S2), on top of the lock's own wait. Where it runs out, the call is settled as any call whose step did not
 * answer.
 */
const VIDEO_STEP_TIMEOUT_MS = 60_000
/** The check of K4 runs on this timer too: a nudge can be lost, and an idle session dispatches no hook. */
export const TICK_MS = 5_000
/** The band's link is judged again between steps every this many ticks (M5). */
const SURFACE_TICKS = 3
/** How many times a call with no answer from its step is settled in the same dispatch (I5). */
const SETTLES = 3
/** The keys one drain asks verdicts for: what the step takes in one event (I5). */
const EVENT_KEYS = 200
/** A transcript past this is searched, not read whole: what `$.fs.read` takes. */
const READ_LIMIT = 4 * 1024 * 1024
/** A call id names a directory of the staging (`CALL_ID_RE` in sminos_sheet.py). */
const CALL_ID = /^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,255}$/
/** An agent a send reaches without resuming it (I9): the others have ended. */
const RUNNING = new Set(['pending', 'running', 'waiting'])

/** The keys the engine reserves on a tool call's event: the rest are the tool's arguments. */
const RESERVED = new Set(['tool', 'tool_use_id', 'agentId', 'consent', 'requestMeta'])

/**
 * What the sheet reaches the engine through: closures made inside a hook of
 * this file (`portOf`), the `Out` pattern of ask.tsx, so `$` itself is never
 * kept. A test hands its own.
 */
export type Port = {
  /** The sminos command, with `stdin` written to it; rejects when it does not start or runs out of time. */
  /** `timeoutMs`: STEP_TIMEOUT_MS unless given (the probe's asks again under MAWS's proof, C7). */
  run: (args: string[], stdin?: string, timeoutMs?: number) => Promise<{ exitCode: number; stdout: string; stderr: string; isStdoutTruncated?: boolean }>
  /** Any program (the floor's search). */
  exec: (argv: string[]) => Promise<{ exitCode: number; stdout: string; isStdoutTruncated: boolean }>
  /** The engine process's pid (`CLAUDE_PID`), or undefined when it is not known. */
  enginePid: () => Promise<string | undefined>
  /** The session's own transcript, as `$.session.info` names it; undefined where it cannot say. */
  transcript: () => Promise<string | undefined>
  write: (path: string, text: string) => Promise<void>
  read: (path: string) => Promise<string>
  /** A file's size, or undefined when it is not there. */
  size: (path: string) => Promise<number | undefined>
  exists: (path: string) => Promise<boolean>
  /** Where a path lands, its size and modification time: `$.fs.stat` with `resolve`. */
  stat: (path: string) => Promise<{ realPath?: string; size: number; mtimeMs: number }>
  /** The permission decision for a Read (`$.tool.check`), and the Read itself (`$.tool.call`). */
  check: (input: Record<string, unknown>) => Promise<unknown>
  readFile: (input: Record<string, unknown>) => Promise<unknown>
  cwd: () => Promise<string>
  /** The folder the session was launched in (`$.session.root()`), which does not move as `cwd` does with the shell. */
  root: () => Promise<string>
  /** The settings merged (`$.settings.read()`): the directories they add. */
  settings: () => Promise<unknown>
  /** The engine's build (`$.session.version()`'s `version`). */
  build: () => Promise<string>
  agents: () => Promise<{ id: string; description: string; type: string; status: string }[]>
  /** The conversation as today's tool reads a copy's (`conversationAsks`); rejects where it cannot be read yet. */
  held: () => Promise<{ messages: readonly HeldMessage[]; api: readonly { role: string; content: unknown }[] }>
  /** The conversation the engine holds, in both forms; rejects where it cannot be read yet (C0's P5). */
  messages: () => Promise<{ messages: { role: string; text: string; toolUses: { tool: string; text?: string }[] }[]; api: { role: string; content: unknown }[] }>
  notify: (text: string) => void
  log: (text: string) => void
  /** The kept state written (`$.state.set`): whether the write landed; never rejects. */
  keep: (kept: SheetKept) => Promise<boolean>
  /** The ask key another plugin reads (I13): written as `ask.tsx` writes it where the sheet is not chosen; rejects when the write did not land. */
  publish: (snapshot: AskSnapshot) => Promise<void>
  invalidate: () => void
  /** A prompt of this plugin's (`$.prompt.submit`), the idle route; what entered, or why not. */
  submit: (text: string) => Promise<{ drop?: string; text?: string }>
  /** A message to a running subagent (`$.session.send`). */
  send: (agentId: string, text: string) => Promise<{ isDelivered: boolean; reason?: string }>
  /** `fn` from a `$.clock.after(0)` hop: outside every hook's dispatch (C0's P1). */
  after: (fn: () => void) => void
  /** `fn` after `ms` (`$.clock.after`): the move's passes, a seam's retry, the bound on the start's source. */
  later: (ms: number, fn: () => void) => void
  /** The conversation as the model holds it (`$.session.messages({ as: 'api' })`). */
  api: () => Promise<readonly { role: string; content: unknown }[]>
  /** The rows draw again (`ui.render`). */
  redraw: () => void
  toast: (text: string) => void
  /** The names in a directory (`$.fs.list`). */
  list: (path: string) => Promise<string[]>
  /** Milliseconds since the epoch (`$.clock.now`). */
  now: () => Promise<number>
}

type Failure = { ok: false; code: string; error: string }
type Answer = StepAnswer | Failure

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))
const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value)

/** A random name for a start or a call with no id of its own: hex, safe in the staging. */
function newName(prefix: string): string {
  const bytes = crypto.getRandomValues(new Uint8Array(8))
  return `${prefix}${[...bytes].map((b) => b.toString(16).padStart(2, '0')).join('')}`
}

/**
 * One session's work in this process: the view a step answered, the calls
 * waiting for a step, the notices, the drains. A session change (a /clear, a
 * /branch, a fork) retires it and starts another: work still in flight
 * completes into the generation it began in, which nothing reads any more, so
 * a parent's call is never settled against its copy's record and no late
 * completion publishes into the session after it.
 */
type Gen = {
  session: string
  /**
   * The record this work is on (its storage session) and its keeper generation (C8, §T6's Identity): once a view
   * named them, or as kept for a reload; every step but a start carries them, so the step refuses one the record
   * has moved past (`stale`). Undefined before the first view: the step judges by the session alone.
   */
  record?: string
  keeperGen?: number
  /** The generation this one took over from at an adoption: a start in flight goes on in this one. */
  from?: Gen
  /** The last view a step answered for the session. */
  held?: View
  /** Calls the mod holds an answer for, acknowledged on its next step (E18). */
  toAck: Set<string>
  /** Calls answered `Outcome not known yet.`, settled at every trigger until a settle answers (I5). */
  unsettled: Set<string>
  /** Notices composed for the conversation, which M4's routes carry (I9). */
  notices: string[]
  /** The highest id the conversation names, once read (I10). */
  floor?: number
  /** The inbox's size at the last drain that answered, so an unfinished write at its end drains once. */
  drainedAt?: number
  /** The same for the press file (C10, §W8). */
  pressDrainedAt?: number
  /** A drain that gave no answer: ordered again at the next trigger. */
  isDrainOwed: boolean
  draining?: Promise<Answer>
  queued?: { keys: Set<string>; context?: 'compact'; promise: Promise<Answer>; resolve: (answer: Promise<Answer>) => void }
  /** The start in flight, by its nonce: one attempt at a time (I5); another only once it settled with no answer. */
  starting?: { nonce: string; attempt: Promise<Started> }
  isChecking: boolean
  /** The envelopes on a route (I9), until they land or fail. */
  flights: Flight[]
  /** Keys a `landed` or `reroute` step is ordered for and has not answered: still in flight for the routes. */
  landing: Set<string>
  /** Keys whose `landed`, or `reroute`, step gave no answer: ordered again at the next check. */
  landOwed: Set<string>
  rerouteOwed: Set<string>
  /** Keys whose idle flight did not land: their envelope waits for a route that starts no turn, so no turn is started for it again and again. */
  noIdle: Set<string>
  /** I10's context the next result or prompt route carries, once: where no SessionStart could return it (M4's decisions). */
  context?: string
  /** A compaction's context is owed: its drain gave no answer, so the next check's drain composes it. */
  isContextOwed: boolean
  /** A start's context goes by a route: its SessionStart returned before the start answered. */
  isStartRouted: boolean
  /** The transcript a start searches for the envelopes that landed (I9). */
  transcript?: string
  /** The questions a subagent's ended notice has named. */
  named: Set<string>
  /**
   * The keys a send handed to a subagent, and to whom: owned by that agent from the hand-over until a `landed` or
   * `reroute` step for them has answered, retries included. In between they are marked sent on the record (C8, N29),
   * and wait for their landing in that agent's own transcript (`settleSent`).
   */
  sentTo: Map<string, string>
  /** Where each of those keys' search starts: the agent's transcript's length just before the hand-over (N29). */
  sentFrom: Map<string, number>
  /** Keys whose `sent` step gave no answer: ordered again at the next check, and in flight until it answers. */
  sentOwed: Set<string>
  /** The sends' search running, and whether it was asked for again meanwhile: once more after it. */
  isSentSearching: boolean
  isSentAgain: boolean
  /**
   * Keys handed to an agent whose request the engine then cut (its `turn.complete` aborted): that agent's end for
   * them, whatever the list says later, until each is settled, and kept for a reload (N29). A send after the cut
   * inherits nothing.
   */
  cutKeys: Set<string>
  /** Keys whose send the engine did not deliver: owed to the main conversation, kept for a reload until rerouted. */
  rejected: Set<string>
  /**
   * Keys whose hand-over is prepared, its marker kept, and whose receipt has not come: kept as `prepared`, so a reload
   * cannot take them for a send the engine accepted (it may never have had them).
   */
  prepared: Set<string>
  /**
   * Agents a settling found not running: the grace that sighting began (its own token, which only its own timer marks
   * `isDue`). An end is an agent still not running at a list read issued after its grace passed, the engine handing it
   * a queued message in between (N29).
   */
  endSeen: Map<string, { token: number; isDue: boolean }>
  /** The last grace's token. */
  endTokens: number
  /** Prepared keys a reload took up: searched for once from their start, then landed or given to the main conversation. */
  preparedOwed: Set<string>
  /**
   * Outcomes a view gave to a subagent that had stopped, each as `<agentId>\n<key>`, that a step whose agent list
   * left that agent out answered still given there: no drain moves them, and none is ordered for them again.
   */
  corrected: Set<string>
  /** A view gave an outcome to a stopped subagent and no step with that agent left out has answered since: the next check drains. */
  isCorrectionOwed: boolean
  /** The record's answered count when the idle route last failed: a count past it is a fresh answer, wherever the view lists it. */
  idleFailedAt?: number
  /** What the deliveries' blocks this conversation holds say of each question: a row's receipts where the view holds none (M5). */
  delivered: Map<string, Delivered>
  /** The one read of the conversation for those blocks: under way, made, or failed (where it cannot be read yet, C0's P5) when this many turns had started, and whether retried since. */
  deliveriesRead?: { state: 'reading' | 'done' } | { state: 'failed'; turns: number; isRetried: boolean }
  /** The projection to the project log running (I12), and whether a step owed it again meanwhile: one more after it. */
  logging?: Promise<void>
  isLogAgain: boolean
  /** The seam the last answer carried (§T3, N7), not yet searched; a search of it under way; its one retry armed. */
  seam?: Seam
  isSeaming: boolean
  isSeamRetried: boolean
}

/**
 * One envelope on a route (I9), from the moment it is handed over until it
 * lands or fails. Landing is read from the row that holds it, never from
 * here; a flight is settled at a turn's end only by the turn it belongs to.
 */
type Flight = {
  route: 'idle' | 'result' | 'prompt' | 'send'
  keys: string[]
  text: string
  /** A subagent's envelope: whom it is sent to. */
  agentId?: string
  /** The main turn whose end settles it: the one its context entered, or the one its prompt opened; `*` whichever ends next (a turn this module did not see start). */
  turnId?: string
  /** A turn whose end settles it only if the conversation holds it: a prompt typed over a running turn enters that turn or the next. */
  tentative?: string
  /** Its turn is the next main turn to start. */
  awaitsTurn?: boolean
  /**
   * A prompt route's flight while the hooks beneath still hold its prompt: the prompt may yet enter, so no
   * turn's end settles it (a queued turn can start and end meanwhile); it is bound once the prompt resolves.
   */
  isAdmitting?: boolean
  /** How many main turns had started when it was reserved: a turn that started before is not its own. */
  turnsAt: number
  /** An idle prompt or a send given to the engine; until then it is a reservation, which the hop checks again and a route that opens first takes over. */
  handed?: boolean
  /** What opened an idle reservation: spent (`noIdle`, `idleFailedAt`) only if its submit fails. */
  wake?: Wake
}

/**
 * What opens the idle route (I9): fresh keys, or none when it is an answer past what the view lists (the record's
 * answered count); and that count as the view that opened it gave it, which a failed submit spends up to.
 */
type Wake = { keys: string[]; answeredCount?: number }

/** A start's answer, and the context it gives the conversation (I10): the start's own, or after the search's landing, the start's again. */
type Started = { answer: Answer; context?: string }

/**
 * The process's sheet: its choice and the session generation it serves. One
 * module serves one process; a reload starts a new one, which takes the
 * choice up from `$.state`.
 */
type Sheet = {
  port?: Port
  home: string
  kept?: SheetKept
  runner: Runner
  remote: boolean
  /**
   * The session's directory as the engine gave it at session.start, and the
   * launch id its environment holds: each step and the probe carry them, so
   * the facts of its reach (C6.4's R10) rest on nothing a command inherits.
   */
  cwd: string
  launch?: string
  /**
   * The latest facts a probe or a step's view gave (C6.4's R11), which the
   * band's reading between steps judges a version-2 registration by; kept in
   * the module, not in `$.state`: a reload reads them again at its first step.
   */
  facts?: Facts | null
  /** The built-in is withdrawn: the tool registered under the sheet's schema. */
  isWithdrawing: boolean
  /** The process is a person's terminal, as its session.start said: what an in-process /resume chooses by. */
  isInteractive: boolean
  /** The timer of K4 runs: one for the module's life, whichever session it is in. */
  isTicking: boolean
  /** The built-in was described already, so a choice made after it describes it again. */
  wasBuiltinDescribed: boolean
  gen?: Gen
  /** Each call of the tool in flight, by its id: the generation it was dispatched in, which its recovery binds to. */
  dispatching: Map<string, Gen>
  /** The sessions whose left record a removal is under way for. */
  removing: Set<string>
  /** The start a retired generation still has in flight: a removal waits for it, so no late start makes the record again. */
  retiring?: Promise<unknown>
  /**
   * A launch's classic SessionStart that came before the choice was made: at
   * a terminal's launch the engine runs it while session.start still awaits
   * (2.1.331, the live check). Ordered once the choice is the sheet; dropped
   * otherwise.
   */
  early?: { source: StartSource; session: string; transcript: string }
  /** The main turn running, by its id (`turn.start` without an agentId), until it completes. */
  mainTurn?: string
  /** The latest main turn that started, kept across its end: only its aborted end is a Stop (F34). */
  lastMainTurn?: string
  /** How many main turns have started in this module. */
  turns: number
  /** Subagents that stopped and have not started again: never sent to, as a send resumes one (C0's P2). */
  stopped: Set<string>
  /** The surface the band links: the last view's, or the registrations' as a tick read them since (M5). */
  surface?: Surface | null
  /** How many ticks the timer has made: every third reads the registrations. */
  ticks: number
  /** How many views have set the band's link: a registrations' read that one overtook is dropped. */
  surfaceViews: number
  /** A row wanted the deliveries' blocks before the session's generation was there to read them. */
  isDeliveryWanted: boolean
  /** A main turn started before a reload's session.start restored the choice: the kept Stop is not taken up (F34). */
  isTurnStarted: boolean
  /** The ask snapshot last written or being written (I13), as its JSON: one that would say the same is not written again; forgotten when its write fails. */
  published?: string
  /** The snapshot writes, one after another, so the last asked for is the last to land. */
  publishing?: Promise<void>
  /** The choice waits for the classic SessionStart's source (C8, N10): told when one comes early. */
  onEarly?: () => void
  /** The choice's one wait for that SessionStart (sourceOf). */
  sourceWait?: Promise<StartSource | undefined>
  /** The session's own transcript, as the SessionStart or `$.session.info` named it: where a move's probe looks beside. */
  transcript?: string
  /**
   * The session this process is fenced in (C8, N6): its record keeps it no more, or no session is bound in the
   * process. Nothing is drained, reserved or handed over for it again.
   */
  fenced?: string
  /** The session whose start the choice found could be a move's successor's (N10): its start alone asks for the move. */
  moveAskedFor?: string
  /** The move's pass running (N11), one at a time, and what the last one found. */
  passing?: { session: string; pass: Promise<PassOutcome> }
  lastPass?: PassOutcome
  /** Calls of the tool in flight: no adopting start is ordered meanwhile (N12). */
  calling: number
  /** The sheet's Reads, one at a time across every call in flight (`observedRead`): the last one queued. */
  reads: Promise<void>
  /** What the sheet's own hook saw on Read while one of the sheet's Reads was in flight (§S3, step 4). */
  reading?: ReadSeen[]
  /** The engine's build, read once (V18): the lookup, shared while in flight and dropped where it failed. */
  build?: Promise<string | undefined>
  /** A prompt or main turn came before the choice was kept: the process is in use, so no start is held as a spare's. */
  isUsedEarly?: boolean
}

/** What a move's pass found (N11): the move settled, none, a writer waits, or a read or a search failed. */
type PassOutcome = 'settled' | 'none' | 'waits' | 'failed'

function fresh(): Sheet {
  return {
    home: '',
    runner: 'terminal',
    remote: false,
    cwd: '',
    isWithdrawing: false,
    isInteractive: false,
    isTicking: false,
    wasBuiltinDescribed: false,
    dispatching: new Map(),
    removing: new Set(),
    turns: 0,
    stopped: new Set(),
    ticks: 0,
    surfaceViews: 0,
    isDeliveryWanted: false,
    isTurnStarted: false,
    calling: 0,
    reads: Promise.resolve(),
  }
}

const newGen = (session: string): Gen => ({
  session,
  toAck: new Set(),
  unsettled: new Set(),
  notices: [],
  isDrainOwed: false,
  isChecking: false,
  flights: [],
  landing: new Set(),
  landOwed: new Set(),
  rerouteOwed: new Set(),
  noIdle: new Set(),
  isContextOwed: false,
  isStartRouted: false,
  named: new Set(),
  sentTo: new Map(),
  sentFrom: new Map(),
  sentOwed: new Set(),
  isSentSearching: false,
  isSentAgain: false,
  cutKeys: new Set(),
  rejected: new Set(),
  prepared: new Set(),
  endSeen: new Map(),
  endTokens: 0,
  preparedOwed: new Set(),
  corrected: new Set(),
  isCorrectionOwed: false,
  delivered: new Map(),
  isLogAgain: false,
  isSeaming: false,
  isSeamRetried: false,
})

let sheet: Sheet = fresh()

/** Forgets the process's sheet; for tests, which share this module. */
export function resetSheet() {
  sheet = fresh()
}

/** Whether this process asks through the sheet. */
export const isSheetChosen = () => sheet.kept?.choice === 'sheet'

/** Whether the process is fenced in the session it is in (N6). */
const isFenced = () => sheet.fenced !== undefined && sheet.fenced === sheet.kept?.session

/** The current session's generation, when it is the session the process is in. */
const current = (): Gen | undefined => (sheet.gen !== undefined && sheet.gen.session === sheet.kept?.session ? sheet.gen : undefined)

/** The notices composed for the current session's conversation (M4 carries them). */
export const sheetNotices = (): readonly string[] => current()?.notices ?? []

/** The view the mod holds for the session it is in, if any. */
export const sheetView = (): View | undefined => current()?.held

const staging = (session: string) => `${sheet.home}/sheet/.staging/${session}`
/** A generation's inbox: its record's (C8: the storage session's, for a record it adopted). */
const inbox = (gen: Gen) => `${sheet.home}/sheet/${gen.record ?? gen.session}/inbox.jsonl`
/** Its press file, beside the inbox: a press's lines, which only a step of the set's version 4 or later reads (C10). */
const pressFile = (gen: Gen) => `${sheet.home}/sheet/${gen.record ?? gen.session}/press.jsonl`
/** The inbox's size and the press file's, stat'd together; undefined for one that is not there or cannot be read. */
const sizes = (port: Port, gen: Gen) => Promise.all([inbox(gen), pressFile(gen)].map((path) => port.size(path).catch(() => undefined)))
/** A file grown past the cursor the view gives it, and not to the size the last answered drain saw. */
const isGrown = (size: number | undefined, offset: number, drainedAt: number | undefined) => size !== undefined && size > offset && size !== drainedAt

function keep(change: Partial<SheetKept>): Promise<boolean> {
  if (sheet.kept === undefined) return Promise.resolve(false)
  const wasStarted = sheet.kept.started
  sheet.kept = { ...sheet.kept, ...change }
  for (const key of Object.keys(change) as (keyof SheetKept)[]) {
    if (change[key] === undefined) delete sheet.kept[key]
  }
  const written = sheet.port?.keep(sheet.kept) ?? Promise.resolve(false)
  if (sheet.kept.started !== wasStarted) {
    // The band draws only for a started session (M5).
    sheet.port?.redraw()
  }
  return written
}

/**
 * Retires the current generation (a session change): its start in flight is remembered for a removal to wait on,
 * and the sends it kept for a reload are its own: the next generation keeps its own (N29).
 */
function retire() {
  const attempt = sheet.gen?.starting?.attempt
  if (attempt !== undefined) {
    sheet.retiring = attempt.catch(() => undefined)
  }
  sheet.gen = undefined
  if (sheet.kept?.sent !== undefined || sheet.kept?.cutAgents !== undefined) keep({ sent: undefined, cutAgents: undefined })
}

// ------------------------------------------------------------------ the step

/**
 * One step (I5) of a generation's session: the event, with what every event
 * carries (the runner, the reach, the calls now acknowledged, the running
 * agents where the view holds a subagent's question or outcome), to `sminos
 * sheet step`. A view answered is adopted in the record's order, into the
 * generation the step was ordered for. Anything but `ok: true` is no answer:
 * the caller orders the event again, or settles a call.
 *
 * C8 (§T6): every event but a start carries the record and keeper generation
 * the generation is on, once known. A start that adopted a moved
 * conversation's record retires the generation and starts another on that
 * record (`adoptedInto`), which its view is adopted into. A refusal of a
 * session the record keeps no more fences the module (`not-keeper`,
 * `fell-back`); `stale`, the work's own record moved on under it, begins the
 * work again. A seam the answer carries is searched (`settleSeam`).
 */
async function step(port: Port, gen: Gen, event: Record<string, unknown>, agents?: string[], timeoutMs?: number): Promise<Answer> {
  const own = isRecord(event.call) ? event.call.callId : undefined
  const acked = [...gen.toAck].filter((id) => id !== own)
  let running = agents
  // A view not held yet (a reload's first drain) may hold a running subagent's question: its agents are read too. So
  // may the record a start that asks for a move adopts, whose inbox the start drains (N7): a list that cannot be read
  // leaves the start as it was, never waited on.
  const isMoving = event.event === 'start' && isRecord(event.start) && event.start.move === true
  const mayHoldSubagent = (gen.held === undefined && event.event !== 'start') || isMoving || hasSubagent(gen.held) || gen.sentTo.size > 0
  if (running === undefined && mayHoldSubagent) {
    running = await runningAgents(port, gen).catch(() => undefined)
  }
  const full = {
    ...event,
    ...(event.event !== 'start' && gen.record !== undefined && { record: gen.record, keeperGen: gen.keeperGen ?? 0 }),
    runner: sheet.runner,
    remote: sheet.remote,
    ...(sheet.cwd !== '' && { cwd: sheet.cwd }),
    ...(sheet.launch !== undefined && { launch: sheet.launch }),
    ...(acked.length > 0 && { acked }),
    ...(running !== undefined && { agents: { running, direct: true } }),
  }
  let answer: Answer
  try {
    const out = await port.run(['sheet', 'step', '--session', gen.session], JSON.stringify(full), timeoutMs)
    answer = answerOf(out.stdout) ?? { ok: false, code: 'no-answer', error: `the step answered no JSON (exit ${out.exitCode}${out.stderr.trim() === '' ? '' : `: ${out.stderr.trim().slice(0, 300)}`})` }
  } catch (error) {
    answer = { ok: false, code: 'no-answer', error: message(error) }
  }
  if (!answer.ok) {
    port.log(`sheet: a ${String(event.event)} step gave no answer (${answer.code}: ${answer.error})`)
    refused(port, gen, answer)
    return answer
  }
  acked.forEach((id) => gen.toAck.delete(id))
  // An adopting start's answer is the next generation's: the record it adopted is the work's from here.
  gen = adoptedInto(port, gen, answer.effects.start?.adopted)
  if (answer.effects.owed > 0) {
    projectLog(port, gen)
  }
  if (isNewer({ session: gen.session, record: gen.record, keeperGen: gen.keeperGen, view: gen.held }, gen.session, answer.view)) {
    if (gen.record === undefined && answer.view.record !== undefined) {
      // The first view names the work's record.
      gen.record = answer.view.record
      gen.keeperGen = answer.view.keeperGen ?? 0
    }
    const before = gen.held
    gen.held = answer.view
    reconcileSent(gen, answer.view)
    // A view adopted opens the routes it holds envelopes for (I9).
    deliver(port, gen)
    correctStopped(port, gen, running)
    // And the band's line and the rows' receipts draw from it (M5): its surface is the full rule.
    if (gen === current()) {
      if (answer.view.facts !== undefined) {
        // The facts this step read replace the ones held (C6.4's R11).
        sheet.facts = answer.view.facts
      }
      // A registrations' read under way when this view came is older than it: it sets nothing.
      sheet.surfaceViews += 1
      if (before?.seq !== answer.view.seq || JSON.stringify(sheet.surface) !== JSON.stringify(answer.view.surface)) {
        sheet.surface = answer.view.surface
        port.redraw()
      }
      publish(port)
    }
    // The seam is the view's: assigned, or cleared, only by an answer newer than the one held, so a late reply
    // never puts back keys settled since (N7).
    gen.seam = answer.effects.seam
    if (gen.seam !== undefined && gen === current()) {
      void settleSeam(port, gen)
    }
  }
  return answer
}

/**
 * The generation an adopting start's answer belongs to (§T6, Identity): the
 * current one where it is on that record at that generation already (the
 * same start ordered again); otherwise the current one is retired and another
 * begun on the adopted record, taking over the start in flight, the notices
 * and the context the conversation is owed, so a step of the record it left
 * that answers late completes into a generation nothing reads.
 */
function adoptedInto(port: Port, gen: Gen, adopted: { record: string; from: string; keeperGen: number } | undefined): Gen {
  // The work the answer belongs to: the current one, or the one a `stale` refusal began from it meanwhile.
  const base = current()
  if (adopted === undefined || base === undefined || (base !== gen && base.from !== gen)) {
    return gen
  }
  if (base.record === adopted.record && (base.keeperGen ?? 0) === adopted.keeperGen) {
    return base
  }
  const next = newGen(base.session)
  next.record = adopted.record
  next.keeperGen = adopted.keeperGen
  next.from = gen
  next.transcript = base.transcript
  next.floor = base.floor
  next.starting = base.starting
  // A start's context goes by a route where its SessionStart returned already, or where a move's pass ordered it: the
  // start kept says so until its nonce completes, through a lost answer, a replay and a reload alike (N12).
  next.isStartRouted = base.isStartRouted || sheet.kept?.starting?.adoptOnly === true
  next.notices = base.notices.splice(0)
  next.context = base.context
  retire()
  sheet.gen = next
  keep({ record: adopted.record, keeperGen: adopted.keeperGen, move: 'none' })
  port.log(`sheet: this conversation's sheet, moved here from ${adopted.from.slice(0, 8)}, is adopted: the record of ${adopted.record.slice(0, 8)} at generation ${adopted.keeperGen}`)
  return next
}

/** The generation that took over from `gen` at an adoption, where one did; `gen` otherwise. */
function successorOf(gen: Gen): Gen {
  const now = current()
  return now !== undefined && now.from === gen ? now : gen
}

/** The debug line of a process fenced because no session is bound in it (N6, §T6). */
const UNBOUND = 'sheet: no session is bound in this process: nothing is drained or handed over from here'

/**
 * A step refused (§T3): the fence's two codes fence the module; `stale`, the
 * generation's record or keeper generation not the record's now, begins the
 * work again on a generation that knows neither, whose first view names them.
 */
function refused(port: Port, gen: Gen, answer: Refusal) {
  if (gen !== current()) {
    return
  }
  if (answer.code === 'not-keeper' || answer.code === 'fell-back') {
    const why =
      answer.code === 'not-keeper'
        ? `kept by ${(answer.keeper ?? 'another session').slice(0, 8)}, the session that continues it`
        : `closed: its conversation moved on to ${(answer.successor ?? 'another session').slice(0, 8)}`
    fence(port, gen, `sheet: this conversation's question sheet is ${why}: nothing is drained or handed over from here`)
  } else if (answer.code === 'stale') {
    port.log('sheet: the record moved on under the view this process held; its work begins again from a new view')
    const next = newGen(gen.session)
    next.transcript = gen.transcript
    next.floor = gen.floor
    next.notices = gen.notices.splice(0)
    next.context = gen.context
    next.isDrainOwed = true
    // A start in flight goes on in the new work, owing what it owed: a late adoption's answer that comes after this
    // refusal is taken there (adoptedInto), and its context still goes by a route (N12).
    next.from = gen
    next.starting = gen.starting
    next.isStartRouted = gen.isStartRouted
    retire()
    sheet.gen = next
    keep({ record: undefined, keeperGen: undefined })
  }
}

/**
 * The fence (N6): for the life of the process in this session, nothing is
 * drained, reserved or handed to the engine from here. Reservations not yet
 * handed over are let go with no retry; the timer's check, the routes and
 * the band stop (`isStarted`), and a call answers FENCED.
 */
function fence(port: Port, gen: Gen, why: string) {
  // Only the generation still current when the refusal came is fenced: one retired meanwhile changes nothing.
  if (isFenced() || gen !== current()) {
    return
  }
  sheet.fenced = gen.session
  gen.flights = gen.flights.filter((flight) => flight.handed === true)
  keep({ move: 'fenced' })
  port.log(why)
  port.redraw()
}

/**
 * The engine's read that tells whether a session is still bound in this
 * process (N6): the agents' list, which the engine refuses once ← or
 * `/background` moved the session out (bridge-moved.tsx). Only a refusal of
 * that kind after a read had worked is unbound; any other failure is not,
 * and the work goes on as before.
 */
async function isBound(port: Port): Promise<boolean> {
  try {
    await listAgents(port)
    return true
  } catch (error) {
    // Only a session a read was seen to work for, in this process or before its reload, can leave it: a fresh
    // launch's engine may bind the session after its start has answered, and its refusal then is no move (N6).
    return !(isUnbound(error) && sheet.kept?.bound !== undefined && sheet.kept.bound === sheet.kept.session)
  }
}

/**
 * The engine's agents' list; a read that works is kept as the evidence that
 * the session it was issued for is bound here (`bound`), only while that
 * session is still the process's when it answers: a read across a /clear
 * proves nothing of the session after.
 */
async function listAgents(port: Port) {
  const asked = sheet.kept?.session
  const agents = await port.agents()
  if (asked !== undefined && sheet.kept?.session === asked && sheet.kept.bound !== asked) keep({ bound: asked })
  return agents
}

/**
 * A view that gives an outcome to a subagent this module saw stop, which owns
 * no send still in flight: a step that read the agents before that stop's
 * drain committed (a settle waiting for the lock) gave it one, and no send
 * reaches a stopped agent. A drain with the agents as they are now moves it:
 * the step's `agents` rule gives it to the main conversation, which names the
 * asker. `running` is the agent list the adopted view's step carried: one that
 * left the agent out has applied that rule, so what it still gives there no
 * drain moves (`corrected`, never ordered again). Otherwise the correction is
 * owed: drained at once after a step that listed the agent running, and at the
 * next check after one that carried no list (its lookup failed), so a failing
 * lookup is retried on the timer, never in a loop.
 */
function correctStopped(port: Port, gen: Gen, running: readonly string[] | undefined) {
  const owners = new Set(gen.sentTo.values())
  const stale = (gen.held?.pending ?? []).flatMap((o) =>
    o.recipient !== 'main' && sheet.stopped.has(o.recipient.agentId) && !owners.has(o.recipient.agentId) ? [{ agentId: o.recipient.agentId, id: `${o.recipient.agentId}\n${o.key}` }] : [],
  )
  if (running !== undefined) {
    stale.filter((pair) => !running.includes(pair.agentId)).forEach((pair) => gen.corrected.add(pair.id))
  }
  const owed = stale.filter((pair) => !gen.corrected.has(pair.id))
  gen.isCorrectionOwed = owed.length > 0
  if (owed.length > 0 && running !== undefined && isStarted(gen)) {
    port.log(`sheet: the view gives ${owed.length} ${owed.length === 1 ? 'outcome' : 'outcomes'} to a subagent that stopped; a drain moves them to the main conversation`)
    void drain(port, gen)
  }
}

/**
 * The ask snapshot (I13) from the view held for the session the process is
 * in, written when it says something new: the answered questions, their
 * count and the open ones from the view, whether the main turn runs.
 */
function publish(port: Port) {
  const held = current()?.held
  if (held === undefined || !isSheetChosen()) return
  const snapshot = snapshotOf(held, sheet.mainTurn !== undefined)
  const text = JSON.stringify(snapshot)
  if (text === sheet.published) return
  sheet.published = text
  sheet.publishing = (sheet.publishing ?? Promise.resolve()).then(async () => {
    if (sheet.published !== text) return // a newer one is asked for: it is written instead
    try {
      await port.publish(snapshot)
    } catch (error) {
      port.log(`sheet: the ask snapshot is not written: ${message(error)}`)
      if (sheet.published === text) sheet.published = undefined // not acknowledged: the same one is written again when asked
    }
  })
}

/**
 * The projection to the project log (I12), `sminos sheet log`, after a step
 * whose effects say the log is owed: never awaited, one at a time, and one
 * more after it when a step owed it again meanwhile. What it could not write
 * stays owed in the record: the next step that owes orders it again, and
 * the Stop hook's record runs it too.
 */
function projectLog(port: Port, gen: Gen) {
  if (gen.logging !== undefined) {
    gen.isLogAgain = true
    return
  }
  gen.logging = (async () => {
    do {
      gen.isLogAgain = false
      try {
        const out = await port.run(['sheet', 'log', '--session', gen.session])
        if (out.exitCode !== 0) {
          port.log(`sheet: the project log was not written (exit ${out.exitCode}: ${out.stderr.trim().slice(0, 300)}); the next step that owes it orders it again`)
        }
      } catch (error) {
        port.log(`sheet: the project log was not written (${message(error)}); the next step that owes it orders it again`)
      }
    } while (gen.isLogAgain)
    gen.logging = undefined
  })()
}

/**
 * The subagents a step may leave an outcome with: running as the engine
 * lists them and not stopped since, and any that owns a key a send handed
 * it, until its receipt's step has answered, so the `agents` rule does not
 * take a key back for the main conversation while a send may still deliver
 * it (MAWS reads the record meanwhile).
 */
async function runningAgents(port: Port, gen: Gen): Promise<string[]> {
  const listed = (await listAgents(port)).filter((agent) => RUNNING.has(agent.status) && !sheet.stopped.has(agent.id)).map((agent) => agent.id)
  return [...new Set([...listed, ...gen.sentTo.values()])]
}

/**
 * Whether a step other than `start` may be ordered for a generation: it is
 * the current one, its session's start has answered (I8), and the process is
 * not fenced in it (C8, N6).
 */
const isStarted = (gen: Gen | undefined): gen is Gen => gen !== undefined && gen === current() && isSheetChosen() && sheet.kept?.started === gen.session && !isFenced()

/**
 * A drain (K4) of a generation: single-flight, one running and at most one
 * more remembered, which takes the keys of every request made meanwhile, and
 * the compaction's context when one asked for it. Each request resolves with
 * the step that took its keys.
 */
function drain(port: Port, gen: Gen, keys: string[] = [], context?: 'compact'): Promise<Answer> {
  if (gen.draining === undefined) {
    gen.draining = runDrain(port, gen, keys, context)
    return gen.draining
  }
  if (gen.queued === undefined) {
    let resolve: (answer: Promise<Answer>) => void = () => {}
    const promise = new Promise<Answer>((settle) => (resolve = settle))
    gen.queued = { keys: new Set(), promise, resolve }
  }
  keys.forEach((key) => gen.queued?.keys.add(key))
  if (context !== undefined) gen.queued.context = context
  return gen.queued.promise
}

async function runDrain(port: Port, gen: Gen, keys: string[], context?: 'compact'): Promise<Answer> {
  try {
    if (!isStarted(gen)) {
      return { ok: false, code: 'no-sheet', error: 'the sheet has not started in this session' }
    }
    const [size, pressSize] = await sizes(port, gen)
    const answer = await step(port, gen, { event: 'drain', ...(keys.length > 0 && { keys: keys.slice(0, EVENT_KEYS) }), ...(context !== undefined && { context }) })
    gen.isDrainOwed = !answer.ok
    if (answer.ok) {
      gen.drainedAt = size
      gen.pressDrainedAt = pressSize
    }
    if (answer.ok && context === 'compact') {
      // A compaction's context its SessionStart could not return: the next result or prompt route carries it.
      gen.isContextOwed = false
      routeContext(gen, answer.effects.context)
    }
    return answer
  } finally {
    gen.draining = undefined
    const queued = gen.queued
    gen.queued = undefined
    if (queued !== undefined) {
      gen.draining = runDrain(port, gen, [...queued.keys], queued.context)
      queued.resolve(gen.draining)
    }
  }
}

/**
 * The start step owed for the generation's session (kept as `starting`, or
 * as `preparing` while a resume's or a copy's is made ready first):
 * single-flight by its nonce, so a trigger while one runs joins it; ordered
 * again only once an attempt settled with no answer. An answer is followed
 * by the search for what landed (I9), and marks the session started only
 * then, while the generation is current and the start the one kept: no
 * route takes an outcome the search is about to land.
 */
function startStep(port: Port, gen: Gen): Promise<Started> | undefined {
  const owed = sheet.kept?.starting ?? sheet.kept?.preparing
  // A spare nobody has used yet starts nothing: its start is ordered at its use (doperpowers#710).
  // Nor does a session gated for its move, whose record is not this machine's yet: a check orders it once the gate is open.
  if (owed === undefined || gen !== current() || sheet.kept?.spare === true || shutReason(MAIN) !== undefined) {
    return undefined
  }
  if (gen.starting !== undefined && gen.starting.nonce === owed.nonce) {
    return gen.starting.attempt
  }
  const attempt = (async (): Promise<Started> => {
    const starting = sheet.kept?.starting ?? (await prepareStart(port, gen))
    if (starting === undefined) {
      return { answer: { ok: false, code: 'superseded', error: 'another start took the place of this one while it was made ready' } }
    }
    const transcript = starting.transcript
    const event = {
      event: 'start',
      start: {
        source: starting.source,
        nonce: starting.nonce,
        ...(starting.floor !== undefined && { floor: starting.floor }),
        ...(starting.today !== undefined && { today: starting.today }),
        // C8 (§T3, N10, N12): a start the choice found may be a moved conversation's successor's asks for the move;
        // the step adopts where that is due and nothing waits, finding the keeper's transcript beside this
        // session's own. A late pass's adopts or does nothing (N11).
        ...(starting.move === true && { move: true }),
        ...(starting.adoptOnly === true && { adoptOnly: true }),
        ...(transcript !== undefined && transcript !== '' && transcript.length <= CWD_MAX && { transcript }),
      },
    }
    const answer = await step(port, gen, event)
    // An adoption goes on in the generation it began (adoptedInto).
    let g = successorOf(gen)
    if (!answer.ok && answer.code === 'bad-event' && (starting.today?.asks.length ?? 0) > 0 && sheet.kept?.starting?.nonce === starting.nonce) {
      // Asks it could not take (a staged file gone): the start goes without them, and the next start reads them again.
      port.log(`sheet: the start refused the asks of today's tool it was given (${answer.error}); it goes without them`)
      keep({ starting: { ...starting, today: { definite: false, asks: [] } } })
    }
    if (!answer.ok || g !== current() || sheet.kept?.starting?.nonce !== starting.nonce) {
      return { answer }
    }
    const context = await afterStart(port, g, answer, event)
    g = successorOf(g)
    if (g === current() && sheet.kept?.starting?.nonce === starting.nonce) {
      // A start forgets every call (I5): nothing is left to acknowledge.
      g.toAck.clear()
      keep({ started: g.session, starting: undefined })
      if (g.isStartRouted && answer.effects.start?.adopted !== undefined) {
        // An adoption whose SessionStart returned before its answer tells the conversation by a notice on its next
        // route, the idle prompt's included (N12): a background worker's SessionStart settles while its choice still
        // adopts, and the move may next wake it only with an answer.
        if (context !== undefined && context !== '' && !g.notices.includes(context)) g.notices.push(context)
      } else if (g.isStartRouted) {
        routeContext(g, context)
      }
      deliver(port, g)
      // A read of the agents that works now is what tells a later refusal for no session bound from a start (N6).
      void isBound(port)
    }
    return { answer, context }
  })()
  gen.starting = { nonce: owed.nonce, attempt }
  void attempt.finally(() => {
    for (const g of [gen, current()]) {
      if (g?.starting?.attempt === attempt) g.starting = undefined
    }
  })
  return attempt
}

/** A call answered `Outcome not known yet.`, settled again: once a settle answers, its outcome is a notice of its generation (I9). */
async function settleLate(port: Port, gen: Gen, callId: string) {
  const answer = await step(port, gen, { event: 'settle', call: { callId } })
  if (answer.ok) {
    gen.unsettled.delete(callId)
    gen.toAck.add(callId)
    gen.notices.push(outcomeNotice(callId, answer.effects.result !== undefined ? { result: answer.effects.result } : { foreclosed: true }))
  } else if (answer.code === 'gone' || answer.code === 'no-record') {
    // Nothing is left to settle: a start forgot it, or the record went.
    gen.unsettled.delete(callId)
  }
}

/**
 * The check of K4, at every hook dispatch it is triggered from and on the
 * timer, for the current generation: a start owed is ordered (or joined);
 * then, once the session's start has answered, every call still unsettled is
 * settled, and a drain is ordered when the inbox is longer than the view's
 * offset or the press file longer than its `pressOffset` (one `$.fs.stat`
 * each), or a drain is owed. Never awaited by a hook: a hook that only
 * triggers a drain returns before the step does.
 */
async function check(port: Port) {
  const gen = current()
  if (!isSheetChosen() || gen === undefined || gen.isChecking || isFenced()) {
    return
  }
  gen.isChecking = true
  try {
    await startStep(port, gen)
    if (!isStarted(gen)) {
      return
    }
    for (const callId of [...gen.unsettled]) {
      await settleLate(port, gen, callId)
    }
    if (gen.landOwed.size > 0) await orderKeys(port, gen, 'landed', [...gen.landOwed])
    if (gen.rerouteOwed.size > 0) await orderKeys(port, gen, 'reroute', [...gen.rerouteOwed])
    if (gen.sentOwed.size > 0) await orderKeys(port, gen, 'sent', [...gen.sentOwed])
    // The sends waiting for their landing are looked for at every check: the timer is what finds an agent's end.
    if (gen.preparedOwed.size > 0) await settlePrepared(port, gen)
    if (isAwaitingSent(gen)) await settleSent(port, gen)
    const isOwed = async () => {
      const [size, pressSize] = await sizes(port, gen)
      const view = gen.held
      return view === undefined || gen.isDrainOwed || isGrown(size, view.offset, gen.drainedAt) || isGrown(pressSize, view.pressOffset ?? 0, gen.pressDrainedAt)
    }
    if (!gen.isContextOwed && !gen.isCorrectionOwed && !(await isOwed())) {
      return
    }
    // A check drains only where a session is bound in this process (N6), a reload's first drain included: a parked
    // one is fenced.
    if (!(await isBound(port))) {
      fence(port, gen, UNBOUND)
      return
    }
    if (gen.isContextOwed) await drain(port, gen, [], 'compact')
    if (gen.isCorrectionOwed) await drain(port, gen)
    if (await isOwed()) {
      await drain(port, gen)
    }
  } catch (error) {
    port.log(`sheet: the check failed: ${message(error)}`)
  } finally {
    gen.isChecking = false
  }
}

/** A spare, or an engine MAWS started ahead of use, is used (doperpowers#710; C7): its first prompt, main turn or call. The start held until now is ordered. */
function spareUsed() {
  if (sheet.kept === undefined) {
    // The choice is still being made (or a reload restores it): the use is remembered, so no start is held.
    sheet.isUsedEarly = true
    return
  }
  if (sheet.kept.spare !== true) return
  keep({ spare: undefined })
  sheet.port?.log(`sheet: the session is used (${sheet.kept.session.slice(0, 8)}): its sheet starts`)
  triggerCheck()
}

/** Triggers the check from a hook, never waiting for it. */
function triggerCheck() {
  if (sheet.port !== undefined && isSheetChosen()) {
    void check(sheet.port)
  }
}

/**
 * The bridge's `sheet` op (I3), and the nudge a child's hello gives: a drain
 * naming the keys a surface's door appended, answered with their verdicts.
 * `no-sheet` in a session whose choice is not the sheet, or whose start has
 * not answered.
 */
export async function sheetNudge(keys: unknown): Promise<{ ok: true; result: Record<string, unknown> } | { ok: false; error: string; code: string }> {
  const port = sheet.port
  const gen = current()
  if (port === undefined || !isStarted(gen)) {
    return { ok: false, code: 'no-sheet', error: 'this session does not ask through a question sheet, or its sheet has not started' }
  }
  const asked = Array.isArray(keys) ? keys.filter((key): key is string => typeof key === 'string').slice(0, EVENT_KEYS) : []
  // A nudge is drained only where a session is bound in this process (N6): a parked one is fenced.
  if (!(await isBound(port))) {
    fence(port, gen, UNBOUND)
    return { ok: false, code: 'no-sheet', error: 'no session is bound in this process: its question sheet is kept by the session that continues it' }
  }
  const answer = await drain(port, gen, asked)
  if (!answer.ok) {
    return { ok: false, code: answer.code, error: answer.error }
  }
  // Any inbox key is a key here (`__proto__` included): a dictionary with no prototype, read by its own properties.
  const verdicts: Record<string, Verdict> = Object.create(null)
  for (const key of asked) {
    if (Object.hasOwn(answer.effects.verdicts, key)) verdicts[key] = answer.effects.verdicts[key] as Verdict
  }
  return { ok: true, result: { verdicts } }
}

// ------------------------------------------------------------------ delivery (I9)

type Envelope = View['ready'][number]

const isSame = (a: Recipient, b: Recipient) => (a === 'main' ? b === 'main' : b !== 'main' && a.agentId === b.agentId)

/** Whether a key is on a route, or a step that lands or reroutes it has not answered yet. */
const isInFlight = (gen: Gen, key: string) => gen.landing.has(key) || gen.flights.some((flight) => flight.keys.includes(key))

/** A recipient's ready envelope: the view's, when none of its keys is in a flight (I9). */
function readyFor(gen: Gen, recipient: Recipient): Envelope | undefined {
  const envelope = gen.held?.ready.find((ready) => isSame(ready.recipient, recipient))
  return envelope !== undefined && !envelope.keys.some((key) => isInFlight(gen, key)) ? envelope : undefined
}

/**
 * The idle route is a terminal session's alone: in a MAWS-run one the tool delivers by every other route, and MAWS
 * writes the prompt a turn needs, its ring (MAWS's C5, F8): a plugin's own prompt carries no context of its own, and
 * a Stop in MAWS does not withdraw it. The line above the prompt is a terminal's too.
 */
const isTerminal = () => sheet.runner === 'terminal'

/**
 * The routes a view opens (I9): the idle route, when no main turn runs and
 * the main conversation's ready envelope wakes for an answer not already
 * failed on it; a send to each subagent with an envelope ready that has not
 * stopped. Each reserves its envelope here, in one synchronous step, so no
 * other route takes it meanwhile, and goes from a `$.clock.after(0)` hop,
 * never inside a hook's dispatch (C0's P1), where the reservation is checked
 * again before anything is handed to the engine: a session still bound in
 * this process among it (C8, N6; `isBoundAtHop`).
 */
function deliver(port: Port, gen: Gen) {
  if (!isStarted(gen)) {
    return
  }
  if (isTerminal() && sheet.mainTurn === undefined && !isStopHeld(gen)) {
    const envelope = readyFor(gen, 'main')
    const wake = envelope !== undefined && envelope.wakes ? freshWake(gen, envelope) : undefined
    if (envelope !== undefined && wake !== undefined) {
      const flight: Flight = { route: 'idle', keys: envelope.keys, text: envelope.text, turnsAt: sheet.turns, wake }
      gen.flights.push(flight)
      port.after(() => void submitIdle(port, gen, flight))
    }
  }
  for (const envelope of gen.held?.ready ?? []) {
    const recipient = envelope.recipient
    if (recipient !== 'main' && !sheet.stopped.has(recipient.agentId) && readyFor(gen, recipient) !== undefined) {
      const flight: Flight = { route: 'send', keys: envelope.keys, text: envelope.text, agentId: recipient.agentId, turnsAt: sheet.turns }
      gen.flights.push(flight)
      port.after(() => void sendTo(port, gen, flight))
    }
  }
}

/**
 * Whether a pending key wakes the session: an answer, even across a stop
 * (I9). The view lists the first 200 pending; a key past them is taken to
 * wake, as its envelope does.
 */
function isWaking(view: View | undefined, key: string): boolean {
  const outcome = view?.pending.find((o) => o.key === key)
  return outcome === undefined || (outcome.kind === 'answer' && !outcome.held)
}

/**
 * What may open the idle route: the main conversation's answers no idle
 * submit has failed on, in its ready envelope or anywhere the view lists as
 * pending (the envelope packs the failed work first, and may be full of
 * it), or, past what the view lists, an answer the record accepted since
 * the last failure. Failed work alone never opens the route again: a
 * failed submit spends what opened it (`missed`); nothing else does.
 */
function freshWake(gen: Gen, envelope: Envelope): Wake | undefined {
  const view = gen.held
  const fresh = (key: string) => !gen.noIdle.has(key) && isWaking(view, key)
  const keys = [...new Set([...envelope.keys.filter(fresh), ...(view?.pending ?? []).filter((o) => o.recipient === 'main' && fresh(o.key)).map((o) => o.key)])]
  const answeredCount = view?.answeredCount
  if (keys.length > 0) return { keys, ...(answeredCount !== undefined && { answeredCount }) }
  if (view !== undefined && view.pendingCount > view.pending.length && gen.idleFailedAt !== undefined && view.answeredCount > gen.idleFailedAt) {
    return { keys: [], answeredCount: view.answeredCount }
  }
  return undefined
}

/** A reservation the hop finds no longer good: let go, nothing failed; the routes open again for what it held. */
function release(port: Port, gen: Gen, flight: Flight) {
  gen.flights = gen.flights.filter((other) => other !== flight)
  deliver(port, gen)
}

/**
 * The idle route: the envelope as this plugin's prompt, which starts a turn
 * once the session is idle, the notices waiting above it (the engine raises
 * no `prompt.submit` for a plugin's own prompt, so they would wait past this
 * turn). At the hop the reservation must still be good: the session's
 * generation, started, no main turn begun since, and not taken by a route
 * that opened first. It fails when the submit is dropped, rejects, or enters
 * without the envelope; it lands by its row. Its own turn is one that
 * started after the submit: a turn that was running already, or a prompt
 * queued ahead of it, ends without settling it.
 */
async function submitIdle(port: Port, gen: Gen, flight: Flight) {
  const isGood = () => isStarted(gen) && sheet.mainTurn === undefined && !isStopHeld(gen)
  if (!gen.flights.includes(flight)) {
    return
  }
  if (!isGood()) {
    // A turn runs, or a Stop since the reservation holds what the view holds now (F34).
    release(port, gen, flight)
    return
  }
  if (!(await isBoundAtHop(port, gen, flight))) {
    return
  }
  // Checked again, and handed, in the one continuation that hands it to the engine: no route takes it meanwhile.
  if (!gen.flights.includes(flight)) {
    return
  }
  if (!isGood()) {
    release(port, gen, flight)
    return
  }
  flight.handed = true
  const notices = gen.notices.splice(0)
  let entered: { drop?: string; text?: string }
  try {
    entered = await port.submit([...notices, flight.text].join('\n\n'))
  } catch (error) {
    gen.notices.unshift(...notices)
    failIdle(port, gen, flight, message(error))
    return
  }
  const text = entered.drop === undefined ? (entered.text ?? '') : ''
  gen.notices.unshift(...notices.filter((notice) => entered.drop !== undefined || (entered.text !== undefined && !entered.text.includes(notice))))
  if (!gen.flights.includes(flight)) {
    // Its row landed it already.
    return
  }
  if (entered.drop !== undefined) {
    failIdle(port, gen, flight, entered.drop)
  } else if (entered.text !== undefined && !keysIn([text]).some((key) => flight.keys.includes(key))) {
    failIdle(port, gen, flight, 'a hook took the envelope out of the prompt')
  } else {
    turnOf(flight)
  }
}

/**
 * An idle submit that did not enter: failed, then the view held is
 * reconsidered at once, as an answer that came while the submit waited
 * found its envelope in flight and opened nothing; what the failed attempt
 * was opened for wakes nothing again (`missed`).
 */
function failIdle(port: Port, gen: Gen, flight: Flight, why: string) {
  failFlight(port, gen, flight, why)
  deliver(port, gen)
}

/** A flight that entered: its turn is the main turn that started since it was reserved, else the next to start. */
function turnOf(flight: Flight) {
  if (sheet.mainTurn !== undefined && sheet.turns > flight.turnsAt) {
    flight.turnId = sheet.mainTurn
  } else {
    flight.awaitsTurn = true
  }
}

/**
 * A send to a running subagent (§6). The engine answers it delivered once
 * the message is queued for the agent, never read (C8, N29: the rig's
 * sheet-agent set lost one at a move), so delivered marks its keys sent
 * (`sent`) and they wait for their landing in the agent's own transcript
 * (`settleSent`); not delivered, or a rejection, reroutes them to the main
 * conversation. At the hop the reservation must still be good: the
 * generation current, the agent not stopped since (a send would resume it).
 * From the hand-over until a `landed` or `reroute` step for its keys has
 * answered, every step passes the agent as running, and the keys are kept
 * for a reload with where their search starts: the agent's transcript's
 * length just before the hand-over.
 */
async function sendTo(port: Port, gen: Gen, flight: Flight) {
  const agentId = flight.agentId as string
  const isGood = () => isStarted(gen) && !sheet.stopped.has(agentId)
  if (!gen.flights.includes(flight)) {
    return
  }
  if (!isGood()) {
    // The stop's drain hands its outcomes to the main conversation.
    release(port, gen, flight)
    return
  }
  const from = await sentStart(port, gen, agentId)
  if (!gen.flights.includes(flight)) {
    return
  }
  if (!isGood()) {
    release(port, gen, flight)
    return
  }
  // What a reload must take up is written as prepared, and its write acknowledged, before the engine has anything: a
  // reload after the hand-over then never sends it again (N29). Not written, nothing is handed: the answers go to the
  // main conversation.
  flight.keys.forEach((key) => {
    gen.sentTo.set(key, agentId)
    gen.prepared.add(key)
    if (from !== undefined) gen.sentFrom.set(key, from)
  })
  const isKept = await keepSent(gen)
  const undo = () => {
    flight.keys.forEach((key) => {
      gen.sentTo.delete(key)
      gen.sentFrom.delete(key)
      gen.prepared.delete(key)
    })
    void keepSent(gen)
  }
  // The binding is read last before the hand-over: a move can unbind the process while the marker is written.
  if (!(await isBoundAtHop(port, gen, flight))) {
    undo()
    return
  }
  // Checked again, and handed, in the one continuation that hands it to the engine: no stop or fence comes between.
  if (!gen.flights.includes(flight) || !isGood()) {
    undo()
    if (gen.flights.includes(flight)) release(port, gen, flight)
    // An agent that stopped meanwhile: the stop's drain left it what it held for this send (it owned the keys then),
    // so a drain, whose agents no longer name it, gives that to the main conversation.
    if (isStarted(gen) && sheet.stopped.has(agentId) && ![...gen.sentTo.values()].includes(agentId)) void drain(port, gen)
    return
  }
  flight.handed = true
  gen.endSeen.delete(agentId)
  let sent: { isDelivered: boolean; reason?: string }
  if (!isKept) {
    sent = { isDelivered: false, reason: 'what it hands over could not be kept for a reload, so nothing was handed' }
  } else {
    try {
      sent = await port.send(agentId, flight.text)
    } catch (error) {
      sent = { isDelivered: false, reason: message(error) }
    }
  }
  gen.flights = gen.flights.filter((other) => other !== flight)
  flight.keys.forEach((key) => {
    gen.landing.add(key)
    gen.prepared.delete(key)
  })
  if (sent.isDelivered) {
    // Accepted: kept so, for a reload, which then waits for its landing or its agent's end.
    void keepSent(gen)
    await orderKeys(port, gen, 'sent', flight.keys)
  } else {
    port.log(`sheet: a send to the subagent ${agentId} was not delivered (${sent.reason ?? 'no reason'}); its answers go to the main conversation`)
    // Owed to the main conversation from now on, a reload included: never taken for a queued send.
    flight.keys.forEach((key) => gen.rejected.add(key))
    void keepSent(gen)
    await orderKeys(port, gen, 'reroute', flight.keys)
  }
}

/**
 * The hop's read before a reservation is handed to the engine (N6): where no
 * session is bound in this process any more (← or `/background` moved it),
 * the reservation is let go with nothing handed over and the module fenced.
 * The caller checks the reservation again, and hands it over, in the
 * continuation this resolves into, with nothing awaited between.
 */
async function isBoundAtHop(port: Port, gen: Gen, flight: Flight): Promise<boolean> {
  if (await isBound(port)) {
    return true
  }
  gen.flights = gen.flights.filter((other) => other !== flight)
  port.log('sheet: a reserved envelope is let go: no session is bound in this process')
  fence(port, gen, UNBOUND)
  return false
}

/** A flight that did not go: its envelope is ready again, for the next route. */
function failFlight(port: Port, gen: Gen, flight: Flight, why: string) {
  if (!gen.flights.includes(flight)) {
    return
  }
  gen.flights = gen.flights.filter((other) => other !== flight)
  // A failed idle submit spends what opened it too: the hidden fresh answers it was opened for wake nothing more.
  missed(port, gen, flight.route, flight.keys, why, flight.wake)
}

/**
 * Keys a route did not bring to the model: ready again for the next route
 * (today's toast). After a failed idle submit, the idle route does not
 * retry them by itself, nor the answers that opened it (`woke`, up to the
 * answered count the view that opened it gave): no turn started again and
 * again for the same failure; a fresh answer, one that came while the
 * submit waited included, still wakes the session, and takes them along.
 */
function missed(port: Port, gen: Gen, route: Flight['route'], keys: readonly string[], why: string, woke?: Wake) {
  if (route === 'idle') {
    for (const key of [...keys, ...(woke?.keys ?? [])]) gen.noIdle.add(key)
    gen.idleFailedAt = woke?.answeredCount ?? gen.held?.answeredCount
  }
  port.log(`sheet: an envelope's ${route} route failed (${why}); ${keys.length} answers wait for the next route`)
  if (gen === current()) {
    port.toast(`An answer did not reach the model (${why}); it goes with the next message.`)
  }
}

/**
 * Keys the evidence says landed (I9): their flights are done, and a
 * `landed` step is ordered, never awaited by the hook that saw them; until
 * it answers they stay in flight, so no route sends them again.
 */
function land(port: Port, gen: Gen, keys: readonly string[]) {
  if (keys.length === 0) {
    return
  }
  gen.flights = gen.flights.filter((flight) => !flight.keys.some((key) => keys.includes(key)))
  keys.forEach((key) => gen.landing.add(key))
  void orderKeys(port, gen, 'landed', keys)
}

/**
 * A `landed`, `reroute` or `sent` step for keys, 200 an event (I5); with no
 * answer, owed to the next check. A `landed` or `reroute` that answered ends
 * a send's hold on its keys; a `sent` that answered leaves them held, waiting
 * for their landing (N29).
 */
async function orderKeys(port: Port, gen: Gen, event: 'landed' | 'reroute' | 'sent', keys: readonly string[]) {
  const owed = event === 'landed' ? gen.landOwed : event === 'reroute' ? gen.rerouteOwed : gen.sentOwed
  const released = new Set<string>()
  for (let i = 0; i < keys.length; i += EVENT_KEYS) {
    const chunk = keys.slice(i, i + EVENT_KEYS)
    const answer = await step(port, gen, { event, keys: chunk })
    if (answer.ok || answer.code === 'no-record') {
      chunk.forEach((key) => {
        owed.delete(key)
        gen.landing.delete(key)
        if (event === 'landed') gen.noIdle.delete(key)
        const owner = gen.sentTo.get(key)
        if (owner !== undefined && event !== 'sent') {
          gen.sentTo.delete(key)
          gen.sentFrom.delete(key)
          gen.cutKeys.delete(key)
          gen.rejected.delete(key)
          gen.prepared.delete(key)
          gen.preparedOwed.delete(key)
          released.add(owner)
        }
      })
    } else {
      chunk.forEach((key) => owed.add(key))
    }
  }
  if (released.size > 0) void keepSent(gen)
  // An agent that no longer owns a key and has stopped: what was left with it while it did (answers drained
  // meanwhile) goes to the main conversation by a drain, whose `agents` no longer name it.
  const owners = new Set(gen.sentTo.values())
  if ([...released].some((agent) => !owners.has(agent) && sheet.stopped.has(agent)) && isStarted(gen)) {
    void drain(port, gen)
  }
  // A key now marked waits for its landing: read soon, for an agent that already stopped gets no later signal.
  if (event === 'sent') soonSent(port, gen, END_READ_MS)
  deliver(port, gen)
}

// ------------------------------------------------------------------ a send's landing (C8, N29)

/** An agent's id as the engine gives it, before it names a file: at most 128 of these (the set's README). */
const AGENT_ID = /^[A-Za-z0-9_-]{1,128}$/
/** After an agent's turn ends or it stops, its end is read this long after: the engine hands it a queued message first. */
const END_READ_MS = 1_000

/**
 * A subagent's own transcript: `<the session's transcript, less .jsonl>/subagents/agent-<id>.jsonl` (2.1.334; a move's
 * successor links a running agent's file into its own folder, the rig's sheet-agent set), or undefined where the
 * session's transcript is not known or not the generation's session's.
 */
async function agentTranscript(port: Port, gen: Gen, agentId: string): Promise<string | undefined> {
  const own = gen.transcript ?? sheet.transcript ?? (await port.transcript().catch(() => undefined))
  if (own === undefined || !AGENT_ID.test(agentId) || !own.endsWith(`/${gen.session}.jsonl`)) return undefined
  return `${own.slice(0, -'.jsonl'.length)}/subagents/agent-${agentId}.jsonl`
}

/**
 * Where the search for a send's landing starts: the agent transcript's length just before the hand-over, 0 where the
 * file is confirmed absent (it holds nothing before the send), and unknown (undefined) where it cannot be read: a key
 * with no start is never searched, and goes to the main conversation at its agent's end.
 */
async function sentStart(port: Port, gen: Gen, agentId: string): Promise<number | undefined> {
  const path = await agentTranscript(port, gen, agentId)
  if (path === undefined) return undefined
  try {
    return (await port.stat(path)).size
  } catch {
    return (await port.exists(path).catch(() => true)) ? undefined : 0
  }
}

/**
 * What a send handed over and is not settled yet, kept for a reload: each key with where its search starts, whether
 * its agent was cut while it waited, whether it is owed to the main conversation (its send not delivered), and whether
 * its hand-over was only prepared (no receipt from the engine yet).
 * Whether the write landed.
 */
function keepSent(gen: Gen): Promise<boolean> {
  if (gen !== current()) return Promise.resolve(false)
  const sent = [...gen.sentTo].map(([key, agentId]) => ({
    key,
    agentId,
    ...(gen.sentFrom.has(key) && { from: gen.sentFrom.get(key) as number }),
    ...(gen.cutKeys.has(key) && { cut: true }),
    ...(gen.rejected.has(key) && { reroute: true }),
    ...(gen.prepared.has(key) && { prepared: true }),
  }))
  return keep({ sent: sent.length > 0 ? sent : undefined })
}

/**
 * What a module before this reload handed over (N29), taken up: each key held, as at its hand-over, until a `sent`
 * step for it answers (ordered at the next check; a key it marked already stays as it is), so no route sends it
 * again, and searched for from where its search started, its agent's cut kept with it. A key whose send was not
 * delivered is owed to the main conversation instead: its `reroute` is ordered again, never a `sent`.
 */
function restoreSent(gen: Gen, kept: SheetKept['sent']) {
  for (const entry of kept ?? []) {
    if (typeof entry?.key !== 'string' || typeof entry.agentId !== 'string' || !AGENT_ID.test(entry.agentId)) continue
    gen.sentTo.set(entry.key, entry.agentId)
    if (typeof entry.from === 'number' && Number.isSafeInteger(entry.from) && entry.from >= 0) gen.sentFrom.set(entry.key, entry.from)
    if (entry.cut === true) gen.cutKeys.add(entry.key)
    gen.landing.add(entry.key)
    if (entry.reroute === true) {
      gen.rejected.add(entry.key)
      gen.rerouteOwed.add(entry.key)
    } else if (entry.prepared === true) {
      // The engine may never have had it: never sent again, searched for once, and given to the main conversation if
      // that search does not find it.
      gen.prepared.add(entry.key)
      gen.preparedOwed.add(entry.key)
    } else {
      gen.sentOwed.add(entry.key)
    }
  }
}

/**
 * Prepared keys a reload took up (N29): whether the engine had them is not known. Each agent's transcript is searched
 * once from their start: a key found lands; one not found, its search failed or with no start, goes to the main
 * conversation at once, whatever the agent's state (a send that never happened has no landing or end to wait for).
 */
async function settlePrepared(port: Port, gen: Gen) {
  const byAgent = new Map<string, string[]>()
  for (const key of gen.preparedOwed) {
    const agentId = gen.sentTo.get(key)
    if (agentId !== undefined) byAgent.set(agentId, [...(byAgent.get(agentId) ?? []), key])
  }
  gen.preparedOwed.clear()
  for (const [agentId, keys] of byAgent) {
    const { found } = await searchSent(port, gen, agentId, keys)
    if (!isStarted(gen)) return
    const landed = keys.filter((key) => found.has(key))
    const rest = keys.filter((key) => !found.has(key))
    if (landed.length > 0) {
      port.log(`sheet: the subagent ${agentId}'s transcript holds ${landed.length} answer${landed.length === 1 ? '' : 's'} whose send a reload interrupted: delivered`)
      void orderKeys(port, gen, 'landed', landed)
    }
    if (rest.length > 0) {
      port.log(`sheet: ${rest.length} answer${rest.length === 1 ? '' : 's'} whose send to the subagent ${agentId} a reload interrupted ${rest.length === 1 ? 'is' : 'are'} not in its transcript; ${rest.length === 1 ? 'it goes' : 'they go'} to the main conversation`)
      void orderKeys(port, gen, 'reroute', rest)
    }
  }
}

/**
 * A view newer than the one held, read for the sends this generation waits on: a key whose `sent` step answered
 * that the view no longer lists pending for its agent (a start or an adoption moved it to the main conversation, or
 * it was settled) waits no more. Only where the view lists every pending outcome; a key whose step is in flight is
 * left to that step's answer.
 */
function reconcileSent(gen: Gen, view: View) {
  if (gen.sentTo.size === 0 || view.pending.length < view.pendingCount) return
  let isChanged = false
  for (const [key, agentId] of gen.sentTo) {
    if (gen.landing.has(key)) continue
    const outcome = view.pending.find((o) => o.key === key)
    if (outcome === undefined || outcome.recipient === 'main' || outcome.recipient.agentId !== agentId) {
      gen.sentTo.delete(key)
      gen.sentFrom.delete(key)
      gen.cutKeys.delete(key)
      isChanged = true
    }
  }
  if (isChanged) void keepSent(gen)
}

/** Keys a send handed over whose `sent` step answered: they wait for their landing. */
function awaitingSent(gen: Gen): Map<string, string[]> {
  const out = new Map<string, string[]>()
  for (const [key, agentId] of gen.sentTo) {
    if (gen.landing.has(key)) continue
    out.set(agentId, [...(out.get(agentId) ?? []), key])
  }
  return out
}

const isAwaitingSent = (gen: Gen) => awaitingSent(gen).size > 0

/** The sends' settling, after `ms`, from a hop: never inside the hook that asked for it. */
function soonSent(port: Port, gen: Gen, ms: number) {
  if (isAwaitingSent(gen)) port.later(ms, () => void settleSent(port, gen))
}

/**
 * The sends waiting for their landing (N29), each agent's searched for in its
 * own transcript, each key from its own send on: a key found there lands
 * (`landed`). A key whose agent has ended (no longer running as the engine
 * lists it, read before the search) or whose agent's request the engine cut
 * while it waited (that agent's turn ended aborted: at ← or `/background`,
 * 2.1.334; kept with the key, an agent run again meanwhile included) gets no
 * message later: if the search did not find it, a failed or cut search
 * included, it goes to the main conversation (`reroute`), which may then
 * reach both (the composite's kept exception), never neither. Neither a stop
 * nor one read of the list is an end: the engine fires SubagentStop and ends
 * the agent's turn, listing it not running, before it hands the agent a
 * message queued meanwhile and runs it again (2.1.334, the recording of
 * M2b; the rig's sheet-agent set, once ends were read at once, gave an
 * answer to the main conversation in that gap). So an agent is ended only
 * when a read at least END_READ_MS after the first that found it not running
 * finds it so again, and the search that decides runs after that read. A
 * search never makes a key delivered that it did not find. One search at a
 * time; asked for again meanwhile, once more after it.
 */
async function settleSent(port: Port, gen: Gen) {
  if (gen.isSentSearching) {
    gen.isSentAgain = true
    return
  }
  gen.isSentSearching = true
  try {
    do {
      gen.isSentAgain = false
      const waiting = awaitingSent(gen)
      if (waiting.size === 0 || !isStarted(gen)) break
      // The graces passed before this list read is issued: only these may end an agent on it. One that passes during
      // this pass asks for another, whose read comes after it.
      const due = new Map([...gen.endSeen].filter(([, seen]) => seen.isDue).map(([agentId, seen]) => [agentId, seen.token]))
      const listed = await listAgents(port).then(
        (agents) => agents.filter((agent) => RUNNING.has(agent.status)).map((agent) => agent.id),
        () => undefined,
      )
      // An agent seen running again starts its grace afresh when it is next found not running.
      listed?.forEach((agentId) => gen.endSeen.delete(agentId))
      for (const [agentId, keys] of waiting) {
        const isListed = listed === undefined || listed.includes(agentId) || !isEndDue(port, gen, agentId, due)
        const { found, unsearched } = await searchSent(port, gen, agentId, keys)
        const still = (key: string) => gen.sentTo.get(key) === agentId && !gen.landing.has(key)
        if (!isStarted(gen)) return
        const landed = keys.filter((key) => found.has(key) && still(key))
        if (landed.length > 0) {
          port.log(`sheet: the subagent ${agentId}'s transcript holds ${landed.length} sent ${landed.length === 1 ? 'answer' : 'answers'}: delivered`)
          land(port, gen, landed)
        }
        const rest = keys.filter((key) => !found.has(key) && still(key) && (gen.cutKeys.has(key) || !isListed))
        if (rest.length > 0) {
          const unknown = rest.filter((key) => unsearched.has(key)).length
          port.log(
            `sheet: the subagent ${agentId} ${rest.some((key) => gen.cutKeys.has(key)) ? 'was cut' : 'ended'}: its transcript ${unknown === rest.length ? 'could not be searched for' : 'holds no landing of'} ${rest.length} sent ${rest.length === 1 ? 'answer' : 'answers'}${unknown > 0 && unknown < rest.length ? ` (${unknown} not searched)` : ''}; ${rest.length === 1 ? 'it goes' : 'they go'} to the main conversation`,
          )
          rest.forEach((key) => gen.landing.add(key))
          void orderKeys(port, gen, 'reroute', rest)
        }
      }
    } while (gen.isSentAgain)
  } finally {
    gen.isSentSearching = false
  }
}

/**
 * An agent a list read shows not running: whether its end is due, its
 * grace passed before that read was issued (`due`, each passed grace's
 * token, taken before it; the same grace still current). The
 * first such read starts a grace of its own, whose timer marks only that
 * grace due (a grace begun again since, the agent having run, is not
 * shortened by an older timer) and asks for a settling after it.
 */
function isEndDue(port: Port, gen: Gen, agentId: string, due: ReadonlyMap<string, number>): boolean {
  if (due.has(agentId) && gen.endSeen.get(agentId)?.token === due.get(agentId)) return true
  if (!gen.endSeen.has(agentId)) {
    gen.endTokens += 1
    const token = gen.endTokens
    gen.endSeen.set(agentId, { token, isDue: false })
    port.later(END_READ_MS, () => {
      const seen = gen.endSeen.get(agentId)
      if (seen?.token === token) seen.isDue = true
      void settleSent(port, gen)
    })
  }
  return false
}

/**
 * One agent's transcript searched for its sent keys, each only from its own
 * start (keys sent together share one, searched in one pass): `found`, and
 * `unsearched`, the keys whose search failed, was cut, or had nowhere to
 * start (a key whose start is not known is searched for in no file).
 */
async function searchSent(port: Port, gen: Gen, agentId: string, keys: readonly string[]): Promise<{ found: Set<string>; unsearched: Set<string> }> {
  const found = new Set<string>()
  const unsearched = new Set<string>()
  const path = await agentTranscript(port, gen, agentId)
  const byStart = new Map<number, string[]>()
  for (const key of keys) {
    const from = gen.sentFrom.get(key)
    if (path === undefined || from === undefined) unsearched.add(key)
    else byStart.set(from, [...(byStart.get(from) ?? []), key])
  }
  for (const [from, group] of byStart) {
    try {
      const search = await port.exec(sentSearchArgs(path as string, group, from))
      if (search.exitCode === 1) continue
      if (search.exitCode !== 0 || search.isStdoutTruncated) {
        port.log(`sheet: the subagent ${agentId}'s transcript could not be searched for its sent answers (exit ${search.exitCode}${search.isStdoutTruncated ? ', cut' : ''}); nothing is taken as delivered`)
        group.forEach((key) => unsearched.add(key))
        continue
      }
      searchedKeys(search.stdout.split('\n'))
        .filter((key) => group.includes(key))
        .forEach((key) => found.add(key))
    } catch (error) {
      port.log(`sheet: the subagent ${agentId}'s transcript could not be searched for its sent answers (${message(error)}); nothing is taken as delivered`)
      group.forEach((key) => unsearched.add(key))
    }
  }
  return { found, unsearched }
}

/** A context for the next result or prompt route, once (I10): the newer replaces one still waiting. */
function routeContext(gen: Gen, context: string | undefined) {
  if (context !== undefined && context !== '') {
    gen.context = context
  }
}

/**
 * What a result or a prompt route carries (I9), taken in one synchronous
 * step: the ready envelope as a flight of its own (an idle reservation not
 * yet handed over yields it to the route that opened first), the notices
 * waiting, and a context owed; each an entry of its own. The same in a
 * MAWS-run session (MAWS's C5, F8).
 */
function take(gen: Gen, route: 'result' | 'prompt'): { entries: string[]; flight?: Flight; notices: string[]; context?: string } {
  const context = gen.context
  gen.context = undefined
  gen.flights = gen.flights.filter((other) => other.route !== 'idle' || other.handed === true)
  const envelope = readyFor(gen, 'main')
  const flight: Flight | undefined = envelope === undefined ? undefined : { route, keys: envelope.keys, text: envelope.text, turnsAt: sheet.turns }
  if (flight !== undefined) gen.flights.push(flight)
  const notices = gen.notices.splice(0)
  return { entries: [...(flight === undefined ? [] : [flight.text]), ...notices, ...(context === undefined ? [] : [context])], ...(flight !== undefined && { flight }), notices, ...(context !== undefined && { context }) }
}

/** The notices and the context a route took that what entered does not carry (`entered`, its context; none for what did not enter), back where they were, each on its own. */
function putBack(gen: Gen, taken: ReturnType<typeof take>, entered: readonly string[]) {
  gen.notices.unshift(...taken.notices.filter((notice) => !entered.includes(notice)))
  if (taken.context !== undefined && !entered.includes(taken.context)) gen.context ??= taken.context
}

/** The generation a route of the main conversation may open in: the current one, started. */
function routable(): Gen | undefined {
  const gen = current()
  return sheet.port !== undefined && isStarted(gen) ? gen : undefined
}

/**
 * A main turn ended (I9): each flight it settles that neither landed nor
 * failed is looked for in the conversation the model holds, in a route's
 * framing; the keys found land, the rest are ready again (a context a hook
 * outside this plugin dropped, which no return value reports). A prompt
 * typed over this turn that the turn did not take belongs to the next turn,
 * marked before the conversation is read, so a turn that starts during the
 * read is that one. A turn that ends while an idle flight's prompt has not
 * entered settles nothing of it. Then, a turn that ended with the model's
 * answer opens the idle route for what wakes. A turn that ended aborted (a
 * Stop) set `stoppedAt` before this ran (`stopAt`).
 */
async function endTurn(port: Port, gen: Gen, turnId: string, reason: string) {
  const due = gen.flights.filter((flight) => flight.isAdmitting !== true && (flight.turnId === turnId || flight.turnId === '*' || flight.tentative === turnId))
  const typedOver = new Set(due.filter((flight) => flight.turnId === undefined && flight.tentative === turnId))
  typedOver.forEach((flight) => {
    flight.tentative = undefined
    flight.awaitsTurn = true
  })
  if (due.length > 0) {
    let held = new Set<string>()
    try {
      held = heldKeys(await port.api())
    } catch (error) {
      port.log(`sheet: the conversation could not be read at a turn's end (${message(error)})`)
    }
    for (const flight of due) {
      if (!gen.flights.includes(flight)) continue
      const found = flight.keys.filter((key) => held.has(key))
      if (found.length > 0) {
        gen.flights = gen.flights.filter((other) => other !== flight)
        const rest = flight.keys.filter((key) => !found.includes(key))
        if (rest.length > 0) missed(port, gen, flight.route, rest, 'the conversation holds only part of it')
        land(port, gen, found)
      } else if (!typedOver.has(flight)) {
        failFlight(port, gen, flight, 'the conversation does not hold it at its turn\'s end')
      }
    }
  }
  if (reason === 'answer') {
    deliver(port, gen)
  }
}

/**
 * A Stop (MAWS's C5, F34; the composite's Stop rule), in both runners: the
 * time a main turn ended aborted, kept for the session in the state a reload
 * reads, until the next main turn starts (`endStop`). Set in the synchronous
 * stretch that reads the aborted end, from the mod's own clock, which is the
 * step's machine's (`acceptedAt` is written by the same clock). An idle
 * reservation not yet handed to the engine is let go: its hop would submit
 * what it reserved before the Stop, and the next delivery reserves from the
 * view as it then is.
 */
function stopAt() {
  keep({ stoppedAt: new Date(Date.now()).toISOString() })
  const gen = current()
  if (gen !== undefined) gen.flights = gen.flights.filter((flight) => flight.route !== 'idle' || flight.handed === true)
}

/**
 * A main turn started: no Stop holds anything now. Read at the turn's start,
 * an event, never in a continuation after an admission: a prompt folded into
 * the running turn starts none, so a Stop of that turn still holds; the
 * mod's own idle prompt's turn, stopped, sets a time after this. Before a
 * reload's session.start restored the choice, remembered.
 */
function endStop() {
  if (sheet.kept === undefined) {
    sheet.isTurnStarted = true
  } else if (sheet.kept.stoppedAt !== undefined) {
    keep({ stoppedAt: undefined })
  }
}

/**
 * Whether a Stop holds the idle route (F34): `stoppedAt` is set and no answer
 * owed to the main conversation was accepted after it, by the view held now
 * (`mainAcceptedAt`, the latest over the whole of `pending`). The same
 * millisecond is held. Under runner `maws` nothing reads it: there is no idle
 * route there.
 */
function isStopHeld(gen: Gen): boolean {
  const stoppedAt = sheet.kept?.stoppedAt
  if (stoppedAt === undefined) return false
  const accepted = gen.held?.mainAcceptedAt
  return accepted === undefined || !(Date.parse(accepted) > Date.parse(stoppedAt))
}

/** A subagent stopped with questions open (E14): each question named to the main conversation once, from the view held. */
function noticeEnded(gen: Gen, agentId: string) {
  const fresh = (gen.held?.open ?? []).filter((q) => q.asker !== 'main' && q.asker.agentId === agentId && !gen.named.has(q.id))
  if (fresh.length === 0) {
    return
  }
  fresh.forEach((q) => gen.named.add(q.id))
  const asker = fresh[0]?.asker as { agentId: string; name: string }
  gen.notices.push(endedNotice(asker, fresh))
}

/**
 * After a start answered (M4's decisions): when its effects name outcomes
 * pending before its drain, the transcript is searched for the envelopes
 * that landed and their keys handed to `landed`, then the start is ordered
 * again under its nonce, so its context lists what is still owed; the
 * context of the start that answered last. A search that fails lands
 * nothing: those outcomes go again, owed across a stop.
 */
async function afterStart(port: Port, gen: Gen, answer: Extract<Answer, { ok: true }>, event: Record<string, unknown>): Promise<string | undefined> {
  const start = answer.effects.start
  // An adoption holds every outcome it found pending: the seam settles them from the keeper before's history.
  if (start === undefined || start.beforeCount === 0 || gen.transcript === undefined || start.adopted !== undefined) {
    return answer.effects.context
  }
  // When `before` lists every key pending, a key it does not list was not pending: the search prints those alone.
  const isComplete = start.beforeCount <= start.before.length
  const found = await searchLanded(port, gen.transcript, isComplete ? start.before : [])
  const keys = isComplete ? found.filter((key) => start.before.includes(key)) : found
  if (keys.length === 0) {
    return answer.effects.context
  }
  keys.forEach((key) => gen.landing.add(key))
  await orderKeys(port, gen, 'landed', keys)
  const again = await step(port, gen, event)
  return again.ok ? again.effects.context : answer.effects.context
}

/** The keys of the envelopes the transcript holds in rows of the routes' kinds: one perl pass printing each row's kind and keys, newest first. */
async function searchLanded(port: Port, transcript: string, only: readonly string[]): Promise<string[]> {
  try {
    const search = await port.exec(landedSearchArgs(transcript, only))
    if (search.exitCode === 1) return []
    if (search.exitCode !== 0) {
      port.log(`sheet: the transcript's search for delivered envelopes exited ${search.exitCode}; nothing is taken as landed`)
      return []
    }
    const lines = search.stdout.split('\n')
    if (search.isStdoutTruncated) {
      // Newest first, a key once: a cut loses only the oldest rows' keys, which go again owed across the stop.
      port.log('sheet: the transcript\'s search for delivered envelopes was cut; its oldest rows are not taken as landed')
      return searchedKeys(lines.slice(0, -1))
    }
    return searchedKeys(lines)
  } catch (error) {
    port.log(`sheet: the transcript could not be searched for delivered envelopes (${message(error)}); nothing is taken as landed`)
    return []
  }
}

// ------------------------------------------------------------------ the seam (C8, N7)

/**
 * The outcomes held at a keeper change, settled by evidence (N7, §T6): the
 * keeper before's transcript searched up to the row that moved the
 * conversation for the held keys the seam names; a key found lands (the
 * conversation holds it), the rest are cleared and leave by the next route.
 * Only a search that ran to its end settles anything: a seam with no
 * transcript (the row not found) is no evidence, and a search that failed or
 * was cut orders nothing and is made again once after SEAM_RETRY_MS, and at
 * the next start. It goes on while the next answer's seam names keys it has
 * not settled yet (past the first 200), one search at a time.
 */
async function settleSeam(port: Port, gen: Gen) {
  if (gen.isSeaming) {
    return
  }
  gen.isSeaming = true
  try {
    const done = new Set<string>()
    for (;;) {
      const seam = gen.seam
      gen.seam = undefined
      const keys = (seam?.keys ?? []).filter((key) => !done.has(key) && !gen.landing.has(key))
      if (seam === undefined || keys.length === 0 || gen !== current() || isFenced()) {
        return
      }
      if (seam.transcript === '') {
        port.log("sheet: the row that moved this conversation was not found in the keeper before's transcript; the outcomes held at the move stay held")
        retrySeam(port, gen)
        return
      }
      const found = await searchHeld(port, seam.transcript, keys, seam.end)
      if (found === undefined) {
        retrySeam(port, gen)
        return
      }
      keys.forEach((key) => done.add(key))
      const landed = keys.filter((key) => found.includes(key))
      const cleared = keys.filter((key) => !found.includes(key))
      if (landed.length > 0) {
        landed.forEach((key) => gen.landing.add(key))
        await orderKeys(port, gen, 'landed', landed)
      }
      for (let i = 0; i < cleared.length; i += EVENT_KEYS) {
        const answer = await step(port, gen, { event: 'cleared', keys: cleared.slice(i, i + EVENT_KEYS) })
        if (!answer.ok) {
          retrySeam(port, gen)
          return
        }
      }
    }
  } finally {
    gen.isSeaming = false
  }
}

/** The seam's one retry (N4): a drain after SEAM_RETRY_MS, whose answer carries the seam again. */
function retrySeam(port: Port, gen: Gen) {
  if (gen.isSeamRetried) {
    return
  }
  gen.isSeamRetried = true
  port.later(SEAM_RETRY_MS, () => {
    if (isStarted(gen)) void drain(port, gen)
  })
}

/**
 * The keys of `keys` the transcript at `path` holds in a route's row before
 * byte `end` (the landing search, stopped there), or undefined where the
 * search did not run to its end: it failed, was refused or was cut.
 */
async function searchHeld(port: Port, path: string, keys: readonly string[], end: number): Promise<string[] | undefined> {
  try {
    const search = await port.exec(landedSearchArgs(path, keys, end))
    if (search.exitCode === 1) return []
    if (search.exitCode === 0 && !search.isStdoutTruncated) return searchedKeys(search.stdout.split('\n'))
    port.log(`sheet: the search of ${path} before the move ${search.exitCode === 0 ? 'was cut' : `exited ${search.exitCode}`}; nothing it would settle is settled`)
  } catch (error) {
    port.log(`sheet: the search of ${path} before the move failed (${message(error)}); nothing it would settle is settled`)
  }
  return undefined
}

// ------------------------------------------------------------------ the move (C8: N10, N11, N12, N13)

/**
 * A move's pass (N11): the probe asked for a move (`given`, the choice's own,
 * the first time), and what it makes due acted on: adoption by a start where
 * the sheet was chosen, or the fallback after the history's search. A refusal
 * that says the move found is not the record's now (`drifted`, `not-covered`,
 * `not-due`) probes again, a few times.
 */
async function movePass(port: Port, session: string, given?: Probe): Promise<PassOutcome> {
  let probe = given
  for (let tries = 0; tries < 3; tries++) {
    probe ??= await probeOf(port, session, sheet.remote, { wait: 0 })
    // The process went on to another session while it was asked (a /resume, a /clear): the choice standing now is that
    // one's, and nothing is written or ordered by it for the session left, whose next start looks again.
    if (sheet.kept?.session !== session) return 'none'
    const outcome = await actOnMove(port, session, probe)
    if (outcome !== 'again') return outcome
    probe = undefined
  }
  return 'failed'
}

/** One pass at a time for a session; what it found is kept for the call that follows (N13). */
function runPass(port: Port, session: string, given?: Probe): Promise<PassOutcome> {
  if (sheet.passing?.session === session) return sheet.passing.pass
  const pass = movePass(port, session, given).then((outcome) => {
    if (sheet.kept?.session === session) sheet.lastPass = outcome
    if (outcome === 'settled') settleMove(session)
    return outcome
  })
  sheet.passing = { session, pass }
  void pass.finally(() => {
    if (sheet.passing?.pass === pass) sheet.passing = undefined
  })
  return pass
}

/** What a probe's move makes due, acted on. A failed read, of the move or of what it makes due, is `failed`: never "no move". */
async function actOnMove(port: Port, session: string, probe: Probe | undefined): Promise<PassOutcome | 'again'> {
  if (probe === undefined) {
    return 'failed'
  }
  if (probe.moveUnread !== undefined) {
    port.log(`sheet: whether this conversation moved here could not be read (${probe.moveUnread})`)
    return 'failed'
  }
  const move = probe.move
  if (move == null) {
    return 'none'
  }
  if (move.due === 'unknown') {
    port.log(`sheet: what a move from ${move.keeper.slice(0, 8)} makes due could not be read (${move.unknown ?? 'no reason given'})`)
    return 'failed'
  }
  if (move.waits !== undefined) {
    port.log(`sheet: a move from ${move.keeper.slice(0, 8)} waits: ${move.waits}`)
    return 'waits'
  }
  return move.due === 'adopt' ? adoptLate(port, session) : fallBack(port, session, move)
}

/**
 * Adoption found due after the choice (N12): a start that asks for the move,
 * where the sheet is this process's and its start has answered, and never
 * while a call of its own is in flight. Today's tool keeps no record: its
 * evidence is written again, so the next pass finds the fallback due.
 */
async function adoptLate(port: Port, session: string): Promise<PassOutcome> {
  if (!isSheetChosen()) {
    await writeToday(port, session)
    return 'failed'
  }
  const gen = current()
  if (!isStarted(gen) || gen.session !== session || sheet.calling > 0) {
    return 'waits'
  }
  // Nothing of the start but an adoption's context goes by a route (adoptedInto).
  gen.isStartRouted = false
  keep({
    started: undefined,
    // It adopts or does nothing (N11): in a session already running, a start would reset its outcomes' recipients
    // and forget its staged calls.
    starting: { nonce: newName('n'), source: 'resume', move: true, adoptOnly: true, ...(gen.transcript !== undefined && { transcript: gen.transcript }), ...(gen.floor !== undefined && { floor: gen.floor }) },
  })
  const started = await startStep(port, gen)
  const now = current()
  if (now !== undefined && now !== gen && now.from === gen) {
    return 'settled'
  }
  const answer = started?.answer
  if (answer?.ok === true && answer.effects.held !== undefined) {
    // What held the adoption back since the probe: the schedule goes on, and probes again.
    port.log(`sheet: the adoption found due was held back: ${answer.effects.held}`)
    return 'waits'
  }
  return 'failed'
}

/**
 * The fallback (N13): the keeper before's history searched up to the row for
 * every key the probe read pending, and the `fallback` step ordered with the
 * keys searched and found and the evidence it was ordered on. A search that
 * failed orders none.
 */
async function fallBack(port: Port, session: string, move: Move): Promise<PassOutcome | 'again'> {
  const seam = move.seam
  if (seam === undefined || seam.transcript === '') {
    return 'failed'
  }
  if (seam.keys.length > FALLBACK_KEYS) {
    port.log(`sheet: the sheet of ${move.storage.slice(0, 8)} holds ${seam.keys.length} outcomes pending, past the ${FALLBACK_KEYS} a fallback names: it is not fallen back from`)
    return 'settled'
  }
  const found = seam.keys.length === 0 ? [] : await searchHeld(port, seam.transcript, seam.keys, seam.end)
  if (sheet.kept?.session !== session) return 'none'
  if (found === undefined) {
    return 'failed'
  }
  const event = {
    event: 'fallback',
    readAt: seam.readAt,
    searched: seam.keys,
    landed: seam.keys.filter((key) => found.includes(key)),
    record: seam.record,
    keeperGen: seam.keeperGen,
    transcript: seam.transcript,
    end: seam.end,
    runner: sheet.runner,
    ...(sheet.cwd !== '' && { cwd: sheet.cwd }),
    ...(sheet.launch !== undefined && { launch: sheet.launch }),
  }
  let answer: ReturnType<typeof fallbackAnswerOf>
  try {
    answer = fallbackAnswerOf((await port.run(['sheet', 'step', '--session', session], JSON.stringify(event))).stdout)
  } catch (error) {
    port.log(`sheet: the fallback step gave no answer (${message(error)})`)
    return 'failed'
  }
  if (answer === undefined) {
    port.log('sheet: the fallback step gave no answer')
    return 'failed'
  }
  if (answer.ok) {
    const f = answer.fallback
    port.log(`sheet: the sheet of ${f.record.slice(0, 8)} fell back (${f.why}): ${f.withdrew.length} withdrawn, ${f.notDelivered.length} not delivered`)
    return 'settled'
  }
  port.log(`sheet: the fallback was refused (${answer.code}: ${answer.error})`)
  switch (answer.code) {
    case 'drifted':
    case 'not-covered':
    case 'not-due':
      return 'again'
    case 'waits':
      return 'waits'
    case 'no-move':
      return 'none'
    case 'kept':
      return 'settled'
    default:
      return 'failed'
  }
}

/** The unsettled fork's passes (N11): at 5, 15 and 60 s after they begin, then every 60 s while the last said a writer waits or a read failed. */
function schedulePasses(port: Port, session: string) {
  const next = (i: number, last?: PassOutcome) => {
    const at = MOVE_RETRY_MS[i]
    const wait = at !== undefined ? at - (MOVE_RETRY_MS[i - 1] ?? 0) : last === 'waits' || last === 'failed' ? MOVE_HELD_MS : undefined
    if (wait === undefined) {
      settleMove(session)
      return
    }
    port.later(wait, () => {
      if (!isUnsettled(session)) return
      void runPass(port, session).then((outcome) => {
        if (isUnsettled(session)) next(i + 1, outcome)
      })
    })
  }
  next(0)
}

const isUnsettled = (session: string) => sheet.kept?.session === session && sheet.kept.move === 'unsettled'

/** The fork is settled: no move is looked for again in this process (a later start looks once, N10). */
function settleMove(session: string) {
  if (isUnsettled(session)) keep({ move: 'none' })
}

/** After a call's step (N13): where the last pass said a writer waits, a pass, so a call that made the fallback due orders it once nothing waits. */
function afterCall(port: Port) {
  const session = sheet.kept?.session
  if (session !== undefined && isUnsettled(session) && sheet.lastPass === 'waits') {
    void runPass(port, session)
  }
}

/**
 * What a fork's conversation holds of today's tool that is still open and on no sheet: read as the ask itself reads a
 * copy's asks, from its transcript where that is written already, else from the conversation the engine holds.
 */
async function todayHeld(port: Port, transcript: string | undefined): Promise<TodayHeld> {
  try {
    let open: readonly string[]
    let text: string
    if (transcript !== undefined && (await port.exists(transcript))) {
      const read = await readTodayAsks(port, transcript)
      if (!read.isDefinite) return 'unread'
      open = read.asks.map((ask) => ask.callId)
      // Past what one read takes, an ask a sheet took since counts as open.
      text = open.length > 0 && ((await port.size(transcript)) ?? 0) <= READ_LIMIT ? await port.read(transcript) : ''
    } else {
      const held = await port.held()
      open = conversationAsks(held.messages, held.api).filter((ask) => ask.status === 'open').map((ask) => ask.id)
      text = open.length > 0 ? JSON.stringify(held.api) : ''
    }
    const moved = movedAsks(text)
    return !moved.isAll && open.some((id) => !moved.calls.has(id)) ? 'open' : 'none'
  } catch (error) {
    port.log(`sheet: the conversation could not be read for open questions of today's tool (${message(error)})`)
    return 'unread'
  }
}

/** A fork's evidence that its start chose today's tool after it asked for a move (N13, §T1): written before the choice returns. */
async function writeToday(port: Port, session: string) {
  try {
    await port.write(`${sheet.home}/sheet/.today/${session}`, `${new Date(await port.now()).toISOString()}\n`)
  } catch (error) {
    port.log(`sheet: the evidence that this start chose today's tool was not written (${message(error)})`)
  }
}

/**
 * The probe (I5; C8, §T4), with `move` asking for a move: waiting up to
 * `move.wait` ms for the row, the keeper's transcript looked for beside this
 * session's own; given `within`, its process is stopped past that many ms.
 */
async function probeOf(port: Port, session: string, remote: boolean, move?: { wait: number }, within?: number): Promise<Probe | undefined> {
  const looking = move === undefined ? [] : ['--move', ...(move.wait > 0 ? ['--wait', String(move.wait)] : []), ...(sheet.transcript !== undefined ? ['--transcript', sheet.transcript] : [])]
  try {
    const out = await port.run(['sheet', 'probe', '--session', session, ...(remote ? ['--remote'] : []), ...(sheet.cwd !== '' ? ['--cwd', sheet.cwd] : []), ...(sheet.launch !== undefined ? ['--launch', sheet.launch] : []), ...looking], undefined, within)
    const probe: unknown = JSON.parse(out.stdout)
    if (!isRecord(probe) || typeof probe.record !== 'boolean') return undefined
    if (probe.facts !== undefined) sheet.facts = probe.facts as Facts | null
    return probe as Probe
  } catch {
    return undefined
  }
}

/** A session id as the engine writes it: a record's directory or a pointer is named so. */
const SESSION_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

/**
 * Whether a record is near (N10): a session other than this one with a record
 * directory or a pointer whose transcript is beside this session's. Listings
 * only; this session's transcript path read, and its directory listed, only
 * where there is a candidate. A path not known is no evidence that nothing is
 * near: the start looks, and the probe finds a keeper's transcript by the
 * engine's index instead (find_move).
 */
async function isNear(port: Port, session: string, transcriptOf: () => Promise<string | undefined>): Promise<boolean> {
  const names = (path: string) => port.list(path).catch(() => [] as string[])
  const candidates = [...(await names(`${sheet.home}/sheet`)), ...(await names(`${sheet.home}/sheet/.keepers`))].filter((name) => name !== session && SESSION_ID.test(name))
  if (candidates.length === 0) {
    return false
  }
  const transcript = await transcriptOf()
  const at = transcript?.lastIndexOf('/') ?? -1
  if (transcript === undefined || at <= 0) {
    port.log("sheet: this session's transcript path is not known: a record may be near, and the start looks for a move")
    return true
  }
  const beside = new Set(await names(transcript.slice(0, at)))
  return candidates.some((name) => beside.has(`${name}.jsonl`))
}

/**
 * The classic SessionStart's source for the choice (N10): the one that came
 * already, else the first to come within SOURCE_WAIT_MS; undefined past it.
 */
function sourceOf(port: Port): Promise<StartSource | undefined> {
  if (sheet.early !== undefined) {
    return Promise.resolve(sheet.early.source)
  }
  // One wait, whoever asks: the path's read waits for it too (isNear).
  sheet.sourceWait ??= new Promise((resolve) => {
    let isDone = false
    const finish = () => {
      if (isDone) return
      isDone = true
      if (sheet.onEarly === finish) sheet.onEarly = undefined
      resolve(sheet.early?.source)
    }
    sheet.onEarly = finish
    port.later(SOURCE_WAIT_MS, finish)
  })
  return sheet.sourceWait
}

/**
 * Whether a start's move is asked for again on N11's schedule (kept as `unsettled`): a fork's that asked for one, as
 * its row may come late; and under MAWS's proof, a resume's whose one look found a move it could not settle there, or
 * gave no answer. A resume's row was written long before, so a look that found none is the last.
 */
function isPassed(chosen: Chosen): boolean {
  const move = chosen.move
  if (move === undefined) return false
  return move.asked === 'fork' || (chosen.runner === 'maws' && (move.probe === undefined || move.probe.move != null || move.probe.moveUnread !== undefined))
}

/**
 * The move, once the choice is made (§T6): a fork that asked for one and made
 * no transition is unsettled and asks again on N11's schedule (a reload
 * resumes it from its start); a fallback the choice's probe found due, and
 * nothing waiting, is ordered at once, for a fork or a resume alike. An
 * adoption the choice found due is the start's to make.
 */
function afterChoice(port: Port, session: string, chosen: Pick<Chosen, 'move'>) {
  const move = chosen.move
  if (move !== undefined && !isAdoptable(move.probe)) {
    sheet.lastPass = move.probe?.move?.waits !== undefined ? 'waits' : undefined
    if (move.probe?.move?.due === 'fallback' && move.probe.move.waits === undefined) {
      void runPass(port, session, move.probe)
    }
  }
  if (isUnsettled(session)) {
    schedulePasses(port, session)
  }
}

// ------------------------------------------------------------------ the terminal's drawing (M5; §8.3)

/** The timer's tick: the check of K4; every third, the registrations read for the band's link. */
function tick(port: Port) {
  void check(port)
  sheet.ticks += 1
  if (sheet.ticks % SURFACE_TICKS === 0 && bandNow() !== undefined) {
    void readSurfaces(port)
  }
}

/**
 * The band's link between steps (M5): the registrations read with `$.fs`,
 * judged by their heartbeat's age alone (`surfaceOf`); a step's view, the full
 * rule, replaces it at the next step. A change redraws.
 */
async function readSurfaces(port: Port) {
  const dir = `${sheet.home}/sheet/surfaces`
  const views = sheet.surfaceViews
  try {
    const files: { file: string; text: string }[] = []
    for (const file of (await port.list(dir).catch(() => [])).filter((name) => name.endsWith('.json'))) {
      // A file gone since the listing is passed over.
      const text = await port.read(`${dir}/${file}`).catch(() => undefined)
      if (text !== undefined) files.push({ file, text })
    }
    const surface = surfaceOf(files, await port.now(), sheet.remote, sheet.facts)
    if (views === sheet.surfaceViews && JSON.stringify(surface) !== JSON.stringify(sheet.surface ?? null)) {
      sheet.surface = surface
      port.redraw()
    }
  } catch (error) {
    port.log(`sheet: the registrations could not be read: ${message(error)}`)
  }
}

/** The line above the prompt (§8.3), in a terminal session under the sheet whose start has answered: from the view held, and the link the band holds. */
function bandNow(): string | undefined {
  const gen = current()
  if (!isTerminal() || !isStarted(gen) || gen.held === undefined) {
    return undefined
  }
  return bandLine({ open: gen.held.open.length, owed: gen.held.owedAcrossStop }, sheet.surface === undefined ? gen.held.surface : sheet.surface, gen.session)
}

/**
 * The deliveries' blocks the conversation holds, read once (M5): a row whose
 * question the view does not hold draws its receipt from them. Read when a
 * row first needs it, which for a resumed conversation's rows is its start;
 * where the conversation cannot be read yet (C0's P5: a copy's first start),
 * once more after a turn has started. Only for drawing: a read that fails
 * leaves the rows without receipts.
 */
function wantDeliveries() {
  const port = sheet.port
  const gen = current()
  if (port === undefined || gen === undefined) {
    sheet.isDeliveryWanted = true
    return
  }
  sheet.isDeliveryWanted = false
  const read = gen.deliveriesRead
  if (read !== undefined && (read.state !== 'failed' || read.isRetried || sheet.turns <= read.turns)) {
    return
  }
  const isRetry = read?.state === 'failed'
  gen.deliveriesRead = { state: 'reading' }
  void port.api().then(
    (api) => {
      // What the landing hook saw since is as new as anything the read finds.
      deliveriesHeld(api).forEach((outcome, id) => {
        if (!gen.delivered.has(id)) gen.delivered.set(id, outcome)
      })
      gen.deliveriesRead = { state: 'done' }
      port.redraw()
    },
    (error: unknown) => {
      gen.deliveriesRead = { state: 'failed', turns: sheet.turns, isRetried: isRetry }
      port.log(`sheet: the conversation could not be read for the deliveries' receipts (${message(error)})`)
    },
  )
}

/** What a call's row reads beyond its call (I11): the view's while the record lives, the deliveries' blocks for what it does not hold. */
function rowFacts(ids: readonly string[]) {
  const gen = current()
  const view = isSheetChosen() ? gen?.held : undefined
  if (ids.some((id) => view === undefined || (!view.open.some((q) => q.id === id) && view.closed[id] === undefined))) {
    wantDeliveries()
  }
  return { ...(view !== undefined && { view }), delivered: gen?.delivered ?? new Map<string, Delivered>() }
}

/**
 * The line above the prompt (§8.3): drawn above what the hooks beneath
 * drew, the place today's line has, so the to-human view's line (a plugin
 * seated outside this one) stays under it; not while a survey holds the band.
 */
export function registerSheetBand(on: On) {
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const line = bandNow()
    if (line === undefined || e.props.hasSurvey) {
      return next(e)
    }
    const inner = await next(e)
    const { Box, Text } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        <Text dimColor>{line}</Text>
        {inner}
      </Box>
    )
  })
}

// ------------------------------------------------------------------ a call (I6; M3's decisions)

type Capture =
  | { ok: true; kind: 'text'; body: string; startLine: number; numLines: number; totalLines: number; abs: string; size: number; mtimeMs: number }
  | { ok: true; kind: 'image'; body: string; mediaType: string; abs: string; size: number; mtimeMs: number }
  /** A video, named by its resolved path and Read's own words for it: the step copies it (§S1, §S2). */
  | { ok: true; kind: 'video'; path: string; readRefusal: string }
  | { ok: false; reason: string }

/** What `$.tool.call` answered a Read of the sheet's, and what the sheet's own hook saw while it was in flight. */
type Observed = { answer: unknown; seen: ReadSeen[] }

/**
 * A Read of the sheet's (`$.tool.call`), in the one queue every Read the sheet raises goes through, one at a time,
 * across every call of the tool in flight (the main conversation's and a subagent's): what the sheet's hook on Read
 * sees of a dispatch this plugin raised while one is in flight is that Read's (§S3, step 4's first condition). A
 * Read's hook is dispatched only for a call raised inside a dispatch of the plugin's own (M0), as `capture` is,
 * inside the tool's call. No other module of the plugin raises a Read call: bridge-ask.tsx asks the check alone,
 * bridge-media.tsx has the engine make a native Read at a main-loop step, under the engine's origin.
 */
function observedRead(port: Port, input: Record<string, unknown>): Promise<Observed> {
  const run = sheet.reads.then(async () => {
    const seen: ReadSeen[] = []
    sheet.reading = seen
    try {
      return { answer: await port.readFile(input), seen }
    } finally {
      sheet.reading = undefined
    }
  })
  sheet.reads = run.then(
    () => undefined,
    () => undefined,
  )
  return run
}

/** The check's refusal of a Read, or undefined on `allow` (C0's P3). */
async function checkedRefusal(port: Port, input: Record<string, unknown>): Promise<string | undefined> {
  try {
    return checkRefusal(await port.check(input))
  } catch (error) {
    return message(error)
  }
}

/**
 * A reference captured through the engine's own Read (C0's P3): the
 * permission decision first (`$.tool.check`, which runs the other plugins'
 * guards and the settings' rules and opens no dialog), and only on `allow`
 * the Read (`$.tool.call`, whose result a guard's `tool.call` hook scrubs),
 * then where the file lands, its size and modification time. A Read that
 * answers a text or an image is the capture, as before C9; one whose answer
 * is worded as Read's refusal of a file it cannot read goes down the video
 * route (`videoOf`); any other refusal refuses with its reason.
 */
async function capture(port: Port, reference: Reference, cwd: string): Promise<Capture> {
  const input = readInput(reference, cwd)
  const refusal = await checkedRefusal(port, input)
  if (refusal !== undefined) {
    return { ok: false, reason: refusal }
  }
  let read: Observed
  try {
    read = await observedRead(port, input)
  } catch (error) {
    return { ok: false, reason: message(error) }
  }
  const captured = capturedOf(read.answer)
  if (!captured.ok) {
    return binaryRefusalOf(read.answer) === undefined ? captured : videoOf(port, reference, input.file_path, read)
  }
  try {
    const stat = await port.stat(input.file_path)
    return { ...captured, abs: stat.realPath ?? input.file_path, size: stat.size, mtimeMs: stat.mtimeMs }
  } catch (error) {
    return { ok: false, reason: message(error) }
  }
}

/**
 * The engine's build, read once a process: a lookup in flight is shared by every candidate that asks meanwhile, and
 * one that fails is no build of the list and is dropped, so the next candidate reads again.
 */
function buildOf(port: Port): Promise<string | undefined> {
  if (sheet.build === undefined) {
    const lookup: Promise<string | undefined> = port.build().catch(() => {
      if (sheet.build === lookup) sheet.build = undefined
      return undefined
    })
    sheet.build = lookup
  }
  return sheet.build
}

/** Where `port.stat` resolves a path, absolute; undefined where it gives no absolute `realPath` or fails. */
function resolvedOf(port: Port, path: string): Promise<string | undefined> {
  return port.stat(path).then(
    (stat) => (stat.realPath?.startsWith('/') === true ? stat.realPath : undefined),
    () => undefined,
  )
}

/**
 * The video route (C9's Track V; docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md, V1 to V3, V18, §S3's
 * steps 4 to 7), for a reference whose Read answered as Read refuses a file it cannot read. The reference is a video
 * candidate only on an engine build of `VIDEO_ROUTE_BUILDS` and where that refusal is shown, by the hook's
 * evidence, to be the built-in Read's own of the path asked (`readsOwnRefusal`). It takes no line range. Its resolved
 * path (`port.stat`'s absolute `realPath`; none refuses) must lie inside the session's launch folder or a directory
 * the settings add, each resolved (the check's `allow` is the session's permission, not a place), judged before
 * anything is asked of it. Where it differs from the path asked (a link), it must be under a name Read refuses by
 * (`VIDEO_NAMES`), and the check and the call are made again for it, which must answer `allow` and Read's own
 * refusal under the same evidence: the engine decides a link on its name. That second pair only admits: so a link's
 * route raises no Read that could succeed, and none for a place outside (§S3, step 8's note). The capture is then the
 * resolved path and Read's words for the path asked (step 2); nothing of it is read or written here: the step copies
 * it and judges its bytes (§S2).
 *
 * The decisions it carries are the check's (the other plugins' `tool.check` hooks, the settings' rules) and each the
 * engine runs for the call (the other plugins' `tool.call` links). A settings PreToolUse hook on Read is run for no
 * Read the engine refuses by its name, so it guards no video: the limit the owner accepted (V1).
 */
async function videoOf(port: Port, reference: Reference, asked: string, read: Observed): Promise<Capture> {
  const refuse = (reason: string): Capture => ({ ok: false, reason })
  if (!isVideoRouteBuild(await buildOf(port))) {
    return refuse(VIDEO_REFUSED.build)
  }
  const own = readsOwnRefusal(read.answer, asked, read.seen)
  if (own === undefined) {
    return refuse(VIDEO_REFUSED.own)
  }
  if (reference.lines !== undefined) {
    return refuse(VIDEO_REFUSED.lines)
  }
  // Read refuses by the name, so a path that is not there reaches here: no file to place, refused as the step would.
  const resolved = await resolvedOf(port, asked)
  if (resolved === undefined) {
    return refuse(VIDEO_REFUSED.unresolved)
  }
  const outside = await confinedRefusal(port, resolved)
  if (outside !== undefined) {
    return refuse(outside)
  }
  if (resolved !== asked) {
    const denied = hasVideoName(resolved) ? await throughLink(port, resolved) : NOT_A_VIDEO_NAME
    if (denied !== undefined) {
      return refuse(VIDEO_REFUSED.link(denied))
    }
  }
  return { ok: true, kind: 'video', path: resolved, readRefusal: own }
}

/**
 * The second pair of decisions, for the path a link resolves to (V3), an admission gate only: the check, and the call
 * ending in Read's own refusal under the same evidence. Undefined where both let it through; why not otherwise.
 */
async function throughLink(port: Port, resolved: string): Promise<string | undefined> {
  const input = { file_path: resolved }
  const denied = await checkedRefusal(port, input)
  if (denied !== undefined) {
    return denied
  }
  let read: Observed
  try {
    read = await observedRead(port, input)
  } catch (error) {
    return message(error)
  }
  const captured = capturedOf(read.answer)
  if (captured.ok) {
    return `Read read it as ${captured.kind === 'image' ? 'an image' : 'a text'}`
  }
  if (binaryRefusalOf(read.answer) === undefined) {
    return captured.reason
  }
  return readsOwnRefusal(read.answer, resolved, read.seen) === undefined ? VIDEO_REFUSED.own : undefined
}

/**
 * Why a video's resolved path is not the session's (V3), or undefined where it lies inside the folder the session was
 * launched in or a directory the settings add, each resolved, read at each capture. A launch folder that gives no
 * absolute resolved path refuses every video; a settings directory that gives none is not one. A directory added
 * while the session runs is none of these: a module cannot establish it.
 */
async function confinedRefusal(port: Port, resolved: string): Promise<string | undefined> {
  const root = await port.root().then(
    (dir) => resolvedOf(port, dir),
    () => undefined,
  )
  if (root === undefined) {
    return VIDEO_REFUSED.folder
  }
  const added = await Promise.all(addedDirectoriesOf(await port.settings().catch(() => undefined)).map((dir) => resolvedOf(port, dir)))
  const dirs = [root, ...added.filter((dir): dir is string => dir !== undefined)]
  return isInsideOf(resolved, dirs) ? undefined : VIDEO_REFUSED.outside
}

/** The asker of a call: the main conversation, or the subagent by its id and its name (its description, else its type). */
function askerOf(agentId: string, agents: { id: string; description: string; type: string }[] | undefined): Asker {
  const agent = agents?.find((candidate) => candidate.id === agentId)
  return { agentId, name: agent?.description || agent?.type || agentId }
}

/**
 * The conversation's floor (I10), read once and kept: the conversation's
 * ids are fixed while the record has assigned none. Undefined where it cannot
 * be read yet.
 */
async function floorNow(port: Port, gen: Gen): Promise<number | undefined> {
  if (gen.floor !== undefined) {
    return gen.floor
  }
  try {
    const { messages, api } = await port.messages()
    gen.floor = floorOfMessages(messages, api)
  } catch (error) {
    port.log(`sheet: the conversation could not be read for its ids (${message(error)})`)
  }
  return gen.floor
}

/** The result of a call's answered step: its result text, or a foreclosed call's. */
function outcomeOf(port: Port, gen: Gen, callId: string, effects: Effects, why: string, input: SheetInput): { result: string } {
  gen.toAck.add(callId)
  if (effects.result === undefined) {
    return { result: foreclosedResult(why) }
  }
  const told = announcement(input, effects.result)
  // A call of a session the process has left tells the person nothing: its session is not the one in view.
  if (told !== undefined && gen === current()) {
    port.notify(told)
  }
  return { result: effects.result }
}

/**
 * A call (M3's first decision): the whole call validated (a denial reaches no
 * step); each entry's own rules checked and its references captured, one
 * after another, before any step; the call staged (`call.json` always, a file
 * for each entry that passed and each body); the running agents read when the
 * caller or the view has a subagent; `call` ordered. With no answer, the call
 * is settled: its recorded result, a foreclosed call's `Nothing done.`, or,
 * after three settles with none, `Outcome not known yet.`; refused by the
 * fence (C8, N6), it answers FENCED.
 * A whole call of today's form is answered as the same questions in the
 * sheet's (`fromToday`), its result saying so after the sheet's own.
 */
export async function askCall(port: Port, e: Record<string, unknown>): Promise<{ deny: string } | { result: string }> {
  const input = Object.fromEntries(Object.entries(e).filter(([key]) => !RESERVED.has(key)))
  const today = todayOnSheet(input)
  if (today === undefined) {
    return sheetCall(port, e, input)
  }
  const answer = await sheetCall(port, e, today.call)
  return 'deny' in answer ? answer : { result: onSheetResult(answer.result, input.async === false, today.unplaced) }
}

/** A call of today's form, whole by its own rules, as the sheet's; undefined for any other. */
const todayOnSheet = (input: unknown) => (isTodayCall(input) && validateQuestions(input) === undefined ? fromToday((input as AskInput).questions) : undefined)

/** The call itself, in the sheet's form: `e` is the call as the engine dispatched it, `input` what it asks. */
async function sheetCall(port: Port, e: Record<string, unknown>, input: Record<string, unknown>): Promise<{ deny: string } | { result: string }> {
  const denial = validateCall(input)
  if (denial !== undefined) {
    return { deny: denial }
  }
  const call = input as SheetInput
  if (isFenced()) {
    // The record keeps this session no more (N6): a question asked here would reach nobody.
    return { result: FENCED }
  }
  // A call is a use of a spare (doperpowers#710).
  spareUsed()
  let gen = current()
  if (gen !== undefined && !isStarted(gen)) {
    // A start owed and not answered yet (a spare's, ordered at its use; a reload's retry) is ordered or joined, and
    // the call goes on after it rather than being told to call again: in the same conversation only, so a call
    // never crosses into a session the process moved to meanwhile (a /clear).
    await startStep(port, gen)?.catch(() => undefined)
    const after = successorOf(gen)
    if (after !== current()) {
      return { result: foreclosedResult(STARTING) }
    }
    gen = after
  }
  if (!isStarted(gen)) {
    return { result: foreclosedResult(STARTING) }
  }
  const session = gen.session
  const callId = typeof e.tool_use_id === 'string' && CALL_ID.test(e.tool_use_id) && !e.tool_use_id.startsWith('start-') ? e.tool_use_id : newName('call-')
  const agentId = typeof e.agentId === 'string' ? e.agentId : undefined
  const dir = `${staging(session)}/${callId}`
  let copies = false
  try {
    const cwd = await port.cwd()
    const entries: Record<string, unknown>[] = []
    for (const [i, entry] of (call.ask ?? []).entries()) {
      const n = i + 1
      const problem = entryProblem(entry)
      if (problem !== undefined) {
        entries.push({ refused: problem })
        continue
      }
      const captured: Exclude<Capture, { ok: false }>[] = []
      let refused: string | undefined
      for (const reference of entry.references ?? []) {
        const one = await capture(port, reference, cwd)
        if (!one.ok) {
          refused = unreadClause(reference.path, one.reason)
          break
        }
        captured.push(one)
      }
      if (refused !== undefined) {
        // Nothing of a refused entry is staged, so nothing of its files reaches the record.
        entries.push({ refused })
        continue
      }
      const captures: Record<string, unknown>[] = []
      for (const [m, one] of captured.entries()) {
        if (one.kind === 'video') {
          // Named by where it is and what Read said of it, in its place: the step copies it (§S1).
          captures.push(one)
          copies = true
          continue
        }
        const file = `ref-${n}-${m + 1}`
        await port.write(`${dir}/${file}`, one.body)
        const { body: _, ...rest } = one
        captures.push({ ...rest, file })
      }
      await port.write(`${dir}/entry-${n}.json`, JSON.stringify(entry))
      entries.push({ file: `entry-${n}.json`, captures })
    }
    const asker = agentId === undefined ? 'main' : askerOf(agentId, await listAgents(port).catch(() => undefined))
    await port.write(`${dir}/call.json`, JSON.stringify({ asker, entries, withdraw: call.withdraw ?? [] }))
  } catch (error) {
    // Never ordered: the sheet is as it was.
    port.log(`sheet: call ${callId} could not be staged: ${message(error)}`)
    return { result: foreclosedResult(`its input could not be staged: ${message(error)}`) }
  }
  const view = gen.held
  const floor = view === undefined || view.nextId === 1 ? await floorNow(port, gen) : undefined
  // The running agents as each step is ordered: the call's after its staging (a capture can be slow), each settle's
  // then, so an agent that stopped meanwhile is not named.
  const running = () => (agentId !== undefined || hasSubagent(gen.held) || gen.sentTo.size > 0 ? runningAgents(port, gen).catch(() => undefined) : Promise.resolve(undefined))
  // A step that copies a video is given longer (§S3, step 8); its settles copy nothing.
  const first = await step(port, gen, { event: 'call', call: { callId, ...(floor !== undefined && { floor }) } }, await running(), copies ? VIDEO_STEP_TIMEOUT_MS : undefined)
  if (first.ok) {
    return outcomeOf(port, gen, callId, first.effects, 'a settle foreclosed it', call)
  }
  if (first.code === 'not-keeper' || first.code === 'fell-back') {
    // Refused by the fence (N6): nothing was done, and no settle of the call would be let through either.
    return { result: FENCED }
  }
  for (let i = 0; i < SETTLES; i++) {
    const settled = await step(port, gen, { event: 'settle', call: { callId } }, await running())
    if (settled.ok) {
      return outcomeOf(port, gen, callId, settled.effects, first.error, call)
    }
  }
  gen.unsettled.add(callId)
  return { result: NOT_KNOWN }
}

// ------------------------------------------------------------------ the start (I8, I10)

/**
 * The floor at a start (I10): none to find in a new conversation (a
 * startup, a /clear); a resumed session's and a /branch's from the
 * transcript, read whole or searched when it is too large; else from the
 * conversation the engine holds, which a launch's first start cannot read
 * yet (C0's P5), and then every call carries it.
 */
async function floorAtStart(port: Port, gen: Gen, source: StartSource, transcript: string): Promise<number | undefined> {
  if (source === 'startup' || source === 'clear') {
    return 0
  }
  if (await port.exists(transcript).catch(() => false)) {
    try {
      const size = await port.size(transcript)
      if (size !== undefined && size <= READ_LIMIT) {
        return floorOfLines((await port.read(transcript)).split('\n'))
      }
      const search = await port.exec(floorSearchArgs(transcript))
      if (search.exitCode === 1) return 0
      const floor = search.exitCode === 0 && !search.isStdoutTruncated ? floorOfSearch(search.stdout) : undefined
      if (floor !== undefined) return floor
      port.log(`sheet: the transcript's search ${search.exitCode === 0 ? 'printed no floor' : `exited ${search.exitCode}`}; the floor goes with the calls`)
    } catch (error) {
      port.log(`sheet: the transcript could not be read for its ids (${message(error)})`)
    }
    return undefined
  }
  return floorNow(port, gen)
}

/**
 * A resume's or a copy's start made ready (I10; M5): the conversation's floor
 * read, and for a resume its open asks of today's tool staged; then kept as
 * the start owed, under the nonce `preparing` kept before anything was
 * awaited, so a reload in between makes it ready again. Undefined when
 * another start took its place meanwhile.
 */
async function prepareStart(port: Port, gen: Gen): Promise<NonNullable<SheetKept['starting']> | undefined> {
  const preparing = sheet.kept?.preparing
  const isMine = () => gen === current() && sheet.kept?.preparing?.nonce === preparing?.nonce
  if (preparing === undefined || !isMine()) {
    return undefined
  }
  const floor = await floorAtStart(port, gen, preparing.source, preparing.transcript)
  if (!isMine()) {
    return undefined
  }
  if (floor !== undefined) {
    gen.floor = floor
  }
  // A resume's open asks of today's tool go with its start, which imports them once (M5); a copy's never do: its
  // first start records that it imports nothing.
  const today = preparing.source === 'resume' ? await stageToday(port, gen.session, preparing.nonce, preparing.transcript, floor !== undefined) : undefined
  if (!isMine()) {
    return undefined
  }
  const starting = { nonce: preparing.nonce, source: preparing.source, ...(floor !== undefined && { floor }), transcript: preparing.transcript, ...(today !== undefined && { today }), ...(preparing.move === true && { move: true as const }) }
  keep({ preparing: undefined, starting })
  return starting
}

/**
 * The asks of today's tool a resume's start imports (M5; §9): the start reads
 * the transcript itself, as the ask reads it (`readTodayAsks`, its own calls:
 * no hook waits on another's work), and stages each open ask as a file of its
 * own under the start's nonce, its call's time where the transcript holds
 * one, else now. A read that was not definite (a search that failed or was
 * cut) sends none and says so, so nothing is recorded and the next start reads
 * again; so does a staging that fails. With the conversation's ids not known
 * (its floor's search failed) the asks go marked `floorUnknown`: an import
 * takes ids, which must not be ones the conversation used before, so the step
 * imports them only into a record that has assigned an id, past them, and
 * otherwise records nothing for the next start to read again.
 */
async function stageToday(port: Port, session: string, nonce: string, transcript: string, isFloorKnown: boolean): Promise<NonNullable<NonNullable<SheetKept['starting']>['today']>> {
  const none = { definite: false, asks: [] }
  const read = await readTodayAsks(port, transcript).catch((error: unknown) => (port.log(`sheet: the asks of today's tool could not be read (${message(error)})`), undefined))
  if (read === undefined || !read.isDefinite) {
    port.log("sheet: the read of the session's asks of today's tool was not definite; none is imported at this start")
    return none
  }
  try {
    const now = new Date(await port.now()).toISOString()
    const asks: { file: string }[] = []
    for (const [i, ask] of read.asks.entries()) {
      const file = `start-${nonce}/ask-${i + 1}.json`
      const askedAt = ask.askedAt !== undefined && TIME.test(ask.askedAt) ? ask.askedAt : now
      await port.write(`${staging(session)}/${file}`, JSON.stringify({ callId: ask.callId, askedAt, questions: ask.questions }))
      asks.push({ file })
    }
    if (!isFloorKnown) {
      port.log("sheet: the conversation's ids are not known; the asks of today's tool go marked so, imported only into a record that has assigned an id")
    }
    return { definite: true, asks, ...(!isFloorKnown && { floorUnknown: true }) }
  } catch (error) {
    port.log(`sheet: the asks of today's tool could not be staged (${message(error)}); none is imported at this start`)
    return none
  }
}

/** I2's time (K6): what a staged ask's `askedAt` must be. */
const TIME = /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$/

/** A witness as `sminos sheet witness` prints it (the record's identity and the start it had), opaque here: one token. */
const IDENTITY = /^[\x21-\x7e]{1,1024}$/

/**
 * The record a /clear left, as it is now (`sminos sheet witness`, its nonce
 * minted if none is): its identity; null when there is no record; undefined
 * when it has none that can be told, so it is kept.
 */
async function witnessLeft(port: Port, left: string): Promise<string | null | undefined> {
  try {
    const out = await port.run(['sheet', 'witness', '--session', left])
    const identity = out.stdout.trim()
    if (out.exitCode === 0 && IDENTITY.test(identity)) {
      return identity
    }
    if (out.exitCode === 3) {
      return null
    }
    port.log(`sheet: the sheet ${left} a /clear left has no identity to remove it by (exit ${out.exitCode}: ${out.stderr.trim().slice(0, 300)}); it stays`)
  } catch (error) {
    port.log(`sheet: the sheet ${left} a /clear left could not be witnessed (${message(error)}); it stays`)
  }
  return undefined
}

/**
 * The record a /clear left, removed (U10): `sminos sheet remove --cleared`,
 * that record alone (`witnessed`), and not while a process other than this
 * one (`--clearing`, the engine's pid) runs the session: a resume during a
 * retry keeps it, as does a pid not known. True once it is gone or was never
 * there.
 */
async function removeLeft(port: Port, left: string, witnessed: string): Promise<boolean> {
  try {
    const clearing = await port.enginePid()
    if (clearing === undefined) {
      port.log(`sheet: the sheet ${left} a /clear left is kept: this process's pid is not known, so a resume of that session elsewhere could not be told`)
      return false
    }
    const out = await port.run(['sheet', 'remove', '--session', left, '--cleared', '--witness', witnessed, '--clearing', clearing])
    if (out.exitCode === 0 || out.exitCode === 3) {
      return true
    }
    port.log(`sheet: the sheet ${left} a /clear left was not removed (exit ${out.exitCode}: ${out.stderr.trim().slice(0, 300)})`)
  } catch (error) {
    port.log(`sheet: the sheet ${left} a /clear left was not removed: ${message(error)}`)
  }
  return false
}

/**
 * A process starts a session (E11): the session it is in now, the floor of
 * its conversation, and its `start` step, under a nonce of its own that every
 * retry repeats (I5). Kept, so a reload before it answers orders it still.
 * Answers the context for the conversation (I10), which the SessionStart
 * returns; when `isRouted` (the SessionStart has returned already) or the
 * start gives no answer, the start that answers puts it on the next result
 * or prompt route instead.
 */
async function sessionStarted(port: Port, source: StartSource, session: string, transcript: string, isRouted = false): Promise<string | undefined> {
  if (sheet.gen?.session !== session || source === 'clear') {
    // Another conversation in this process (a /clear, a /branch, a fork):
    // the work of the one before is retired, as at a /clear.
    retire()
    sheet.gen = newGen(session)
  }
  const gen = sheet.gen
  gen.transcript = transcript
  sheet.transcript = transcript
  gen.isStartRouted = isRouted
  // A new conversation's floor is known at once, and its start is kept for a
  // retry before anything is awaited; a resumed one's or a copy's is kept as
  // being made ready, also before anything is awaited, and made ready first.
  const isNew = source === 'startup' || source === 'clear'
  const nonce = newName('n')
  // Another session (a fork, a /clear) starts without the last one's Stop (F34).
  const isOther = sheet.kept?.session !== session
  keep({
    session,
    started: undefined,
    ...(isOther && { stoppedAt: undefined, record: undefined, keeperGen: undefined, move: undefined, bound: undefined }),
    // Only a spare's own first start waits for its use: another session the process starts (a claim into another id,
    // a fork, a resume) starts at once, so a move's successor is never held (doperpowers#710).
    ...((isOther || source !== 'startup') && { spare: undefined }),
    ...(isNew ? { starting: { nonce, source, floor: 0, transcript }, preparing: undefined } : { starting: undefined, preparing: { nonce, source: source as 'resume' | 'fork', transcript, ...(sheet.moveAskedFor === session && { move: true as const }) } }),
  })
  // The SessionStart names only the new session (C0's P5): the session a
  // /clear left is the one the end hook kept. Its removal is ordered behind
  // that session's start still in flight, in the background: never a
  // prerequisite of this session's start.
  const left = source === 'clear' ? sheet.kept?.left : undefined
  if (left !== undefined) {
    removeLeftLater(port, left, false)
  }
  if (isNew) {
    gen.floor = 0
  }
  const started = await startStep(port, gen)
  const g = successorOf(gen)
  if (started === undefined || !started.answer.ok) {
    // The retry the next check orders puts its context on a route.
    g.isStartRouted = true
    return undefined
  }
  return g.isStartRouted ? undefined : started.context
}

/**
 * Removes the record a /clear left, in the background, once the start of
 * that session still in flight (if any) has landed, so no late start makes
 * it again; one removal at a time for a session. The record is witnessed
 * once, at the clear (`isAtClear`, the session's end), and that identity is
 * kept (`leftWitness`) for every retry, so a retry never takes a record made
 * since (a resume, after an attempt that detached the original and failed
 * later). A retry with no witness kept removes nothing; nor does one when
 * there was no record at the clear: what a start in flight makes after it
 * is not proven the clear's, and the daemon's sweep has it.
 */
function removeLeftLater(port: Port, left: string, isAtClear: boolean) {
  if (sheet.removing.has(left)) {
    return
  }
  sheet.removing.add(left)
  const inFlight = sheet.retiring
  const witnessing = isAtClear ? witnessLeft(port, left) : Promise.resolve(sheet.kept?.left === left ? sheet.kept.leftWitness : undefined)
  void (async () => {
    try {
      const witnessed = await witnessing
      if (isAtClear && typeof witnessed === 'string' && sheet.kept?.left === left) {
        keep({ leftWitness: witnessed })
      }
      await inFlight
      if (sheet.gen?.session === left) {
        // This process is back in the session it left (a /resume): the record is its own again.
        return
      }
      if (witnessed === undefined && !isAtClear) {
        port.log(`sheet: the sheet ${left} a /clear left is kept: no witness of it was kept from the clear`)
      }
      const isGone = witnessed === null || (witnessed !== undefined && (await removeLeft(port, left, witnessed)))
      if (isGone && sheet.kept?.left === left) {
        keep({ left: undefined, leftWitness: undefined })
      }
    } finally {
      sheet.removing.delete(left)
    }
  })()
}

// ------------------------------------------------------------------ the hooks

/** The sminos home as the command resolves it: SMINOS_HOME, else DAEMON_HOME, else ~/.claude/sminos. */
async function sminosHome($: EngineInterface): Promise<string> {
  const own = (await $.env.get('SMINOS_HOME')) || (await $.env.get('DAEMON_HOME'))
  return own || `${(await $.env.get('HOME')) ?? ''}/.claude/sminos`
}

/** The engine, as the sheet reaches it: closures made here, in this file's hook. */
function portOf($: EngineInterface): Port {
  const command = `${$.plugin.root}/skills/sminos/scripts/sminos`
  return {
    run: (args, stdin, timeoutMs) => runCli($, [command, ...args], { ...(stdin !== undefined && { stdin }), timeoutMs: timeoutMs ?? STEP_TIMEOUT_MS }),
    exec: (argv) => runCli($, argv, { timeoutMs: STEP_TIMEOUT_MS }),
    transcript: () => $.session.info().then((info) => (info.transcriptPath === '' ? undefined : info.transcriptPath), () => undefined),
    enginePid: () =>
      $.process.hookEnv().then(
        (env) => (/^[1-9][0-9]*$/.test(env.CLAUDE_PID ?? '') ? env.CLAUDE_PID : undefined),
        () => undefined,
      ),
    write: (path, text) => $.fs.write(path, text),
    read: (path) => $.fs.read(path),
    size: (path) =>
      $.fs.stat(path).then(
        (stat) => stat.size,
        () => undefined,
      ),
    exists: (path) => $.fs.exists(path),
    stat: async (path) => {
      const stat = await $.fs.stat(path, { resolve: true })
      return { ...(stat.realPath !== undefined && { realPath: stat.realPath }), size: stat.size, mtimeMs: stat.mtimeMs }
    },
    check: (input) => $.tool.check({ tool: 'Read', input }),
    readFile: (input) => $.tool.call({ tool: 'Read', ...input } as Parameters<typeof $.tool.call>[0]),
    cwd: () => $.session.cwd(),
    root: () => $.session.root(),
    settings: () => $.settings.read(),
    build: async () => (await $.session.version()).version,
    agents: async () => (await $.agent.list()).map((agent) => ({ id: agent.id, description: agent.description, type: agent.type, status: agent.status })),
    held: async () => {
      const [messages, api] = await Promise.all([$.session.messages(), $.session.messages({ as: 'api' })])
      return { messages, api }
    },
    messages: async () => {
      const [messages, api] = await Promise.all([$.session.messages(), $.session.messages({ as: 'api' })])
      return { messages: messages.map((m) => ({ role: m.role, text: m.text, toolUses: m.toolUses.map((use) => ({ tool: use.tool, ...(use.text !== undefined && { text: use.text }) })) })), api }
    },
    notify: (text) => void $.ui.notify(text).catch((error: unknown) => $.ui.log(`sheet: the question's notification failed (${message(error)})`, { to: 'debug' })),
    log: (text) => $.ui.log(text, { to: 'debug' }),
    keep: (kept) =>
      $.state.set(KEPT, kept).then(
        () => true,
        (error: unknown) => ($.ui.log(`sheet: the choice is not kept for a reload: ${message(error)}`, { to: 'debug' }), false),
      ),
    publish: async (snapshot) => void (await $.state.set({ plugin: 'sminos', key: 'ask' }, snapshot)),
    invalidate: () => $.ui.invalidate('tool.describe'),
    submit: (text) => $.prompt.submit({ text }),
    send: (agentId, text) => $.session.send({ to: { agentId }, text }),
    after: (fn) => void $.clock.after(0, fn),
    later: (ms, fn) => void $.clock.after(ms, fn),
    api: () => $.session.messages({ as: 'api' }),
    redraw: () => $.ui.invalidate('ui.render'),
    toast: (text) => $.ui.toast(text),
    list: async (path) => (await $.fs.list(path)).map((entry) => entry.name),
    now: () => $.clock.now(),
  }
}

/**
 * Whether the process is a spare the engine's background host started ahead of use and nobody has used yet
 * (doperpowers#710): the engine's own mark (a background session whose source is `spare`, 2.1.335), and no transcript
 * yet, which a spare first writes at its use (so a used spare whose kept state is lost is not taken for an unused one).
 */
async function isUnusedSpare($: EngineInterface): Promise<boolean> {
  if ((await $.env.get('CLAUDE_CODE_SESSION_KIND')) !== 'bg' || (await $.env.get('CLAUDE_BG_SOURCE')) !== 'spare') return false
  return !(await hasTranscript($))
}

/** Whether the session's transcript is written: a session first writes it at its use. */
async function hasTranscript($: EngineInterface): Promise<boolean> {
  const transcript = await $.session.info().then((info) => info.transcriptPath, () => '')
  return transcript !== '' && (await $.fs.exists(transcript).catch(() => false))
}

/** The choice a module before this one kept, when it is one this module reads (shape 1). */
async function keptBefore($: EngineInterface): Promise<SheetKept | undefined> {
  const read = await $.state.get(KEPT).catch(() => undefined)
  const value: unknown = read?.value
  return isRecord(value) && value.shape === 1 && ['sheet', 'today', 'none'].includes(String(value.choice)) && typeof value.session === 'string' ? (value as SheetKept) : undefined
}

/** Whether a module before this one served today's ask here: its snapshot is kept. */
async function hasKeptAsk($: EngineInterface): Promise<boolean> {
  const read = await $.state.get({ plugin: 'sminos', key: 'ask' }).catch(() => undefined)
  return read?.value !== undefined
}

/**
 * Last resort for a terminal whose probe never answered. Mirror resolve_record and the continued-in check in
 * sminos_sheet.probe: even the keeper on disk can be a predecessor before the successor adopts. Read in ranges
 * (the host refuses a read over 4 MiB); only ASCII fields matter, not text split at a character boundary.
 * File growth is enough to order a drain: the step itself judges lines, offsets and the keeper under its lock.
 */
async function diskProbe($: EngineInterface, session: string, transcript: () => Promise<string | undefined>): Promise<Probe> {
  const none: Probe = { record: false, open: 0, pending: 0, queued: 0, surface: null, surfaces: 0, remotes: 0 }
  const unknown = (why: string): Probe => ({ ...none, role: 'unknown', unknown: why })
  const root = `${sheet.home}/sheet`
  const pointer = `${root}/.keepers/${session}`
  const read = async (path: string, offset: number, size: number) => {
    const text = await $.fs.read(path, { offset, length: Math.min(READ_LIMIT, size - offset) })
    if (!text) throw new Error('short read')
    return text
  }
  try {
    const storage = (await $.fs.exists(pointer)) ? (await $.fs.read(pointer)).trim() : session
    if (!SESSION_ID.test(storage)) return unknown('invalid sheet pointer')
    const dir = `${root}/${storage}`
    const path = `${dir}/state.json`
    const size = (await $.fs.stat(path)).size
    let text = ''
    for (let i = 0; i < size; i += READ_LIMIT) text += await read(path, i, size)
    const state: unknown = JSON.parse(text)
    if (!isRecord(state) || state.session !== storage) return unknown('invalid sheet record')
    const keeper = state.keeper ?? storage
    if (keeper !== session || state.fallback != null) return { ...none, role: 'predecessor', storage, keeper: String(keeper) }
    if (!Array.isArray(state.questions) || !Array.isArray(state.pending)) return unknown('invalid sheet counts')
    const grown = async (file: string, cursor: unknown) =>
      (await $.fs.exists(file)) && (await $.fs.stat(file)).size > (isRecord(cursor) && typeof cursor.offset === 'number' ? cursor.offset : 0)
    const queued = (await grown(`${dir}/inbox.jsonl`, state.inbox)) || (await grown(`${dir}/press.jsonl`, state.press))
    if (!queued && !state.questions.length && !state.pending.length) return none
    const own = await transcript()
    if (!own?.endsWith(`/${session}.jsonl`)) return unknown('no transcript for the keeper')
    const end = (await $.fs.stat(own)).size
    let tail = ''
    for (let i = 0; i < end; i += READ_LIMIT) {
      const lines = (tail + (await read(own, i, end))).split('\n')
      tail = lines.pop() ?? ''
      for (const line of lines) {
        if (!line.includes('"continued-in"')) continue
        const row: unknown = JSON.parse(line)
        if (!isRecord(row) || row.type !== 'continued-in' || row.sessionId !== session) continue
        const successor = row.continuedInSessionId
        if (typeof successor === 'string' && SESSION_ID.test(successor) && successor !== session) return { ...none, role: 'predecessor', storage, successor }
      }
    }
    return { ...none, record: true, role: 'keeper', storage, open: state.questions.length, pending: state.pending.length, queued: Number(queued) }
  } catch (error) {
    return unknown(`record or transcript unreadable: ${message(error)}`)
  }
}

/** What the choice reads for a session (I8), each read only where the table needs it; `source` and `transcript` are the caller's. */
function choiceReads($: EngineInterface, port: Port, session: string, source: ChoiceReads['source'], transcript: () => Promise<string | undefined>): Omit<ChoiceReads, 'kept' | 'hasKeptAsk'> {
  return {
    session,
    isInteractive: sheet.isInteractive,
    env: {
      SMNS_INTERNAL: () => $.env.get('SMNS_INTERNAL'),
      MAWS_QUESTION_SHEET: () => $.env.get('MAWS_QUESTION_SHEET'),
      MAWS_NATIVE_TO_HUMAN: () => $.env.get('MAWS_NATIVE_TO_HUMAN'),
      SSH_CONNECTION: () => $.env.get('SSH_CONNECTION'),
      SMINOS_QUESTION_SHEET: () => $.env.get('SMINOS_QUESTION_SHEET'),
      CLAUDE_CODE_SESSION_KIND: () => $.env.get('CLAUDE_CODE_SESSION_KIND'),
      CLAUDE_BG_SOURCE: () => $.env.get('CLAUDE_BG_SOURCE'),
    },
    // A record, or a pointer to the record the session keeps (C8, N14).
    hasRecord: async () =>
      (await $.fs.exists(`${sheet.home}/sheet/${session}/state.json`).catch(() => false)) || (await $.fs.exists(`${sheet.home}/sheet/.keepers/${session}`).catch(() => false)),
    source,
    near: () => isNear(port, session, transcript),
    todayAsks: async () => todayHeld(port, await transcript()),
    probe: (remote, move, within) => probeOf(port, session, remote, move, within),
    fromDisk: () => diskProbe($, session, transcript),
    clock: { now: () => port.now(), sleep: (ms) => new Promise<void>((resolve) => port.later(ms, () => resolve())) },
  }
}

/** The tool registered under the sheet's schema, in place of today's where that stood, and the timer of K4 begun once. */
async function serveSheet($: EngineInterface, port: Port) {
  try {
    await $.tool.register({ name: 'AskUserQuestion', description: DESCRIPTION, inputSchema: INPUT_SCHEMA })
  } catch (error) {
    // No question tool to ask through: the built-in is put back.
    sheet.isWithdrawing = false
    port.log(`sheet: the tool is not registered: ${message(error)}`)
  }
  if (sheet.wasBuiltinDescribed) {
    port.invalidate()
  }
  if (!sheet.isTicking) {
    sheet.isTicking = true
    $.clock.every(TICK_MS, () => tick(port))
  }
}

/**
 * Whether a resume's SessionStart asks the choice again: another session's than the one the process is in, in a
 * terminal that asks through the sheet or today's tool. A process MAWS runs has its one session's proof, and one with
 * no question tool of the plugin's keeps none.
 */
const isChosenAgain = (session: string) => sheet.kept !== undefined && sheet.kept.session !== session && sheet.kept.choice !== 'none' && sheet.kept.runner !== 'maws'

/**
 * The choice for a session a /resume brings into the running process, by the same table as a launch's: the record or
 * the asks it holds are its own, whatever the session before it took. The engine raises no session.start for it, and a
 * tool registered again under its name is the new one from the next request on (measured on 2.1.355), so the process
 * switches in place: to the sheet, the tool registered under its schema and the built-in withdrawn, the start then
 * ordered as any; to today's tool, the ask serving again, which takes the session's asks up in its own SessionStart
 * hook, after this one. A /clear and a /branch keep the choice.
 */
async function chooseAgain($: EngineInterface, port: Port, session: string, transcript: string): Promise<Chosen> {
  const was = sheet.kept?.choice
  // The session before is left at once: nothing of it is drained or handed over while the choice is made, and a record
  // a /clear left and this /resume comes back to is not removed meanwhile (removeLeftLater).
  retire()
  sheet.gen = newGen(session)
  sheet.fenced = undefined
  sheet.facts = undefined
  sheet.lastPass = undefined
  sheet.transcript = transcript
  let chosen: Chosen
  try {
    chosen = await chooseStart({ kept: undefined, hasKeptAsk: false, ...choiceReads($, port, session, async () => 'resume', async () => transcript) })
  } catch (error) {
    // As at a launch: a choice that failed is no sheet.
    chosen = { choice: 'today', why: `the choice failed (${message(error)})` }
  }
  chosen.log?.forEach((line) => port.log(line))
  port.log(`sheet: ${chosen.choice}${chosen.runner === undefined ? '' : ` (${chosen.runner})`}, for the session resumed in this process (${session.slice(0, 8)}): ${chosen.why}`)
  sheet.moveAskedFor = chosen.move !== undefined ? session : undefined
  keep({
    choice: chosen.choice,
    runner: chosen.runner,
    session,
    ...LEFT_BEHIND,
  })
  if (chosen.choice === 'sheet') {
    sheet.runner = chosen.runner ?? 'terminal'
    sheet.isWithdrawing = true
    if (was !== 'sheet') {
      yieldAsk()
      await serveSheet($, port)
    }
  } else if (was === 'sheet') {
    sheet.isWithdrawing = false
    // The ask writes the snapshot from here: one of the sheet's still queued is not written over it.
    sheet.published = undefined
    await serveAsk()
  }
  port.redraw()
  return chosen
}

/** What `$.state` keeps for one session and no other, dropped as the process goes to another. */
const LEFT_BEHIND = { started: undefined, starting: undefined, preparing: undefined, stoppedAt: undefined, record: undefined, keeperGen: undefined, move: undefined, bound: undefined, spare: undefined }

/**
 * Registers the sheet's hooks, before the ask's of the same events, so they
 * are the outer ones: a hook of the sheet's handles what is the sheet's and
 * passes the rest on (I11). Each event is taken with a matcher every input
 * meets: the engine admits one unmatched registration per event per module.
 */
export function registerSheet(on: On) {
  // The ask takes up a session's asks only once the choice is made, whenever
  // a SessionStart comes.
  deferAskToChoice()
  // The choice, made at the process's first session.start and kept (I8);
  // the ask yields before its own session.start runs. A reload takes the kept
  // choice up and drains for a view (E13).
  on('session.start', { cwd: /^/ }, async ($, e, next) => {
    const kept = await keptBefore($)
    const session = await $.session.id()
    sheet.home = await sminosHome($)
    sheet.remote = ((await $.env.get('SSH_CONNECTION')) ?? '') !== ''
    const cwd = await $.session.cwd().catch(() => '')
    sheet.cwd = cwd.length <= CWD_MAX ? cwd : ''
    const launch = (await $.env.get('SMINOS_LAUNCH')) ?? ''
    sheet.launch = LAUNCH_ID.test(launch) ? launch : undefined
    // A spare the background host started ahead of use (doperpowers#710): read at the process's first choice, a reload
    // taking it from what was kept, since the engine's mark stays once the spare is used. Either way, a use seen before
    // the choice was kept, or a transcript already written, means the spare is in use.
    const mayHold = sheet.isUsedEarly !== true && (kept === undefined || (kept.session === session && kept.spare === true))
    const isSpare = mayHold && (await isUnusedSpare($))
    // Only a probe of this start that read them sets the facts (a kept choice probes nothing).
    sheet.facts = undefined
    const port = portOf($)
    sheet.isInteractive = e.isInteractive
    const chosen = await chooseStart({
      kept,
      hasKeptAsk: kept === undefined && (await hasKeptAsk($)),
      ...choiceReads($, port, session, () => sourceOf(port), async () => {
        // Where session.start came first, the engine may not give the path yet: the classic SessionStart names it,
        // waited for within the source's wait.
        const info = sheet.early?.transcript ?? (await $.session.info().then((i) => i.transcriptPath, () => undefined))
        const transcript = info !== undefined && info !== '' ? info : (await sourceOf(port), sheet.early?.transcript)
        sheet.transcript = transcript !== undefined && transcript !== '' ? transcript : undefined
        return sheet.transcript
      }),
    })
    // An engine MAWS started ahead of use and nobody has used yet is held as a spare is (C7): its mark, and no transcript.
    const isPrestart = !isSpare && mayHold && chosen.choice === 'sheet' && chosen.runner === 'maws' && (await $.env.get('MAWS_PRESTART')) === '1' && !(await hasTranscript($))
    chosen.log?.forEach((line) => port.log(line))
    port.log(`sheet: ${chosen.choice}${chosen.runner === undefined ? '' : ` (${chosen.runner})`}: ${chosen.why}`)
    // Only the start of a session the choice found could be a move's successor asks the step for one (N10).
    sheet.moveAskedFor = chosen.move !== undefined ? session : undefined
    if (chosen.move?.asked === 'fork' && chosen.choice === 'today') {
      // The evidence the fallback is decided by (N13), before the choice returns.
      await writeToday(port, session)
    }
    // A start owed is its session's: one kept for another session (the process moved on before this reload) is not
    // ordered under this one, its nonce, transcript and asks being that session's.
    const owed = kept?.session === session ? { starting: kept.starting, preparing: kept.preparing } : {}
    sheet.kept = {
      shape: 1,
      choice: chosen.choice,
      ...(chosen.runner !== undefined && { runner: chosen.runner }),
      session,
      ...(kept?.started !== undefined && { started: kept.started }),
      ...(owed.starting !== undefined && { starting: owed.starting }),
      ...(owed.preparing !== undefined && { preparing: owed.preparing }),
      ...(kept?.left !== undefined && { left: kept.left }),
      ...(kept?.left !== undefined && typeof kept.leftWitness === 'string' && { leftWitness: kept.leftWitness }),
      // A Stop is its session's: taken up by a reload of the same session, before its first drain, unless a main turn
      // started meanwhile (F34).
      ...(kept?.session === session && typeof kept.stoppedAt === 'string' && !sheet.isTurnStarted && { stoppedAt: kept.stoppedAt }),
      // The record the session keeps and where its move stands (C8) are its session's too, as kept for a reload.
      ...(kept?.session === session && typeof kept.record === 'string' && { record: kept.record, keeperGen: typeof kept.keeperGen === 'number' ? kept.keeperGen : 0 }),
      ...(kept?.session === session && (kept.move === 'unsettled' || kept.move === 'none' || kept.move === 'fenced') && { move: kept.move }),
      // The evidence a read worked for the session here (N6): what lets a reload's unbound refusal be a move.
      ...(kept?.session === session && kept.bound === session && { bound: session }),
      // What a send handed over and is not settled (N29): taken up below, never sent again.
      ...(kept?.session === session && Array.isArray(kept.sent) && kept.sent.length > 0 && { sent: kept.sent }),
      // Agents whose request the engine cut: stopped until a turn of their own starts, a reload included (N29).
      ...(kept?.session === session && Array.isArray(kept.cutAgents) && kept.cutAgents.length > 0 && { cutAgents: kept.cutAgents.filter((id) => typeof id === 'string' && AGENT_ID.test(id)) }),
      ...(isPassed(chosen) && { move: 'unsettled' as const }),
      // Read again here, past every wait: a use that came meanwhile holds nothing.
      ...((isSpare || isPrestart) && sheet.isUsedEarly !== true && chosen.choice === 'sheet' && { spare: true as const }),
    }
    if (sheet.kept.spare === true) {
      port.log(
        isSpare
          ? `sheet: a spare the background host started ahead of use (${session.slice(0, 8)}): its sheet starts when it is used`
          : `sheet: an engine MAWS started ahead of use (${session.slice(0, 8)}): its sheet starts when it is used`,
      )
    }
    if (sheet.kept.move === 'fenced') {
      sheet.fenced = session
    }
    sheet.isTurnStarted = false
    sheet.port = port
    if (sheet.gen?.session !== session) {
      sheet.gen = newGen(session)
      if (sheet.kept.record !== undefined) {
        sheet.gen.record = sheet.kept.record
        sheet.gen.keeperGen = sheet.kept.keeperGen ?? 0
      }
      restoreSent(sheet.gen, sheet.kept.sent)
      for (const agentId of sheet.kept.cutAgents ?? []) sheet.stopped.add(agentId)
      const start = owed.starting ?? owed.preparing
      if (start !== undefined) {
        // A start a module before this reload left unanswered, or still being made ready (made ready again then, under
        // its nonce): its retry searches the transcript it was given, and its context goes by a route, its
        // SessionStart long returned.
        sheet.gen.transcript = start.transcript
        sheet.gen.isStartRouted = true
      }
    }
    port.keep(sheet.kept)
    if (sheet.isDeliveryWanted) {
      // A row drawn before this asked for the deliveries' blocks (M5), whatever the choice.
      wantDeliveries()
    }
    const early = sheet.early
    sheet.early = undefined
    sheet.sourceWait = undefined
    sheet.transcript ??= early?.transcript ?? owed.starting?.transcript ?? owed.preparing?.transcript
    if (chosen.choice !== 'sheet') {
      askChoiceMade()
      afterChoice(port, session, chosen)
      return next(e)
    }
    sheet.runner = chosen.runner ?? 'terminal'
    sheet.isWithdrawing = true
    yieldAsk()
    askChoiceMade()
    const result = await next(e)
    await serveSheet($, port)
    if (early !== undefined) {
      // Its SessionStart has returned: the start's context goes by the next result or prompt route. Awaited, as its
      // own calls (a resume's read of its asks included), so no prompt enters before the start has answered.
      await sessionStarted(port, early.source, early.session, early.transcript, true)
    }
    if (kept?.choice === 'sheet' && (kept.started === session || owed.starting !== undefined || owed.preparing !== undefined)) {
      void check(port)
    }
    afterChoice(port, session, chosen)
    return result
  }).catch((_, e, next) => {
    // A choice that failed is no sheet: the ask serves as today.
    askChoiceMade()
    return next(e)
  })

  // A process starts a session (E11): its start step; a compaction (E12): a
  // drain that composes the context M4 hands the model.
  on('classic.SessionStart', { hook_event_name: 'SessionStart' }, async ($, e, next) => {
    const port = sheet.port
    if (sheet.kept === undefined && e.source !== 'compact') {
      // The choice is still being made: its session.start orders this start, and may be waiting for its source.
      sheet.early = { source: e.source, session: e.session_id, transcript: e.transcript_path }
      sheet.onEarly?.()
      return next(e)
    }
    // An in-process /resume of another session: the engine raises no session.start for it, so the choice is made here.
    const again = port !== undefined && e.source === 'resume' && isChosenAgain(e.session_id) ? await chooseAgain($, port, e.session_id, e.transcript_path) : undefined
    if (port === undefined || !isSheetChosen()) {
      if (port !== undefined && again !== undefined) afterChoice(port, e.session_id, again)
      // A /clear or a /branch under another tool: the choice stands, for the session the process is in now.
      if (again === undefined && sheet.kept !== undefined && sheet.kept.session !== e.session_id) keep({ session: e.session_id, ...LEFT_BEHIND })
      return next(e)
    }
    let context: string | undefined
    if (e.source === 'compact') {
      const gen = current()
      if (isStarted(gen)) {
        // Its own step, awaited as its own `$` call (K4 allows it; the
        // record's lock serializes it with any other step): a drain that
        // composes I10's context, which this hook returns. With no answer
        // the next check's drain composes it for the next result or prompt
        // route.
        const answer = await step(port, gen, { event: 'drain', context: 'compact' })
        if (answer.ok) {
          context = answer.effects.context
        } else {
          gen.isContextOwed = true
        }
      }
    } else {
      context = await sessionStarted(port, e.source, e.session_id, e.transcript_path)
      if (again !== undefined) afterChoice(port, e.session_id, again)
    }
    const result = await next(e)
    return context === undefined || context === '' ? result : { ...result, additionalContext: [...(result.additionalContext ?? []), context] }
  }).catch((_, e, next) => next(e))

  // A /clear leaves the session (E15): its record goes, here first, since the
  // next SessionStart names only the new session; not awaited, as a session's
  // end is given little time.
  on('session.end', { sessionId: /./ }, (_, e, next) => {
    const port = sheet.port
    if (port !== undefined && isSheetChosen() && e.reason === 'clear') {
      // The session's work retired, its start forgotten, so no trigger orders
      // it again; a start already in flight lands before the removal.
      retire()
      keep({ left: e.sessionId, leftWitness: undefined, started: undefined, starting: undefined, preparing: undefined, stoppedAt: undefined })
      removeLeftLater(port, e.sessionId, true)
    }
    return next(e)
  })

  // The tool inline, under the sheet's description; the built-in withdrawn.
  on('tool.describe', { tool: SHEET_TOOL }, async (_, e, next) => {
    const described = await next(e)
    return isSheetChosen() ? ({ ...described, description: DESCRIPTION, isDeferred: false } as ToolDescribeResult) : described
  })
  on('tool.describe', { tool: 'AskUserQuestion' }, async (_, e, next) => {
    const described = await next(e)
    sheet.wasBuiltinDescribed = true
    return isSheetChosen() && sheet.isWithdrawing ? ({ description: WITHDRAWN, isDeferred: true } as ToolDescribeResult) : described
  })

  // The tool's own call. Elsewhere today's tool answers it.
  on('tool.call', { tool: SHEET_TOOL }, async (_, e, next) => {
    const port = sheet.port
    if (port === undefined || !isSheetChosen()) {
      return next(e)
    }
    // K4's check first: this hook answers the call and the catch-all below never sees it.
    triggerCheck()
    const id = (e as { tool_use_id?: string }).tool_use_id
    const gen = current()
    if (id !== undefined && gen !== undefined) sheet.dispatching.set(id, gen)
    sheet.calling += 1
    let answered: Awaited<ReturnType<typeof askCall>>
    try {
      answered = await askCall(port, e as unknown as Record<string, unknown>)
    } finally {
      sheet.calling -= 1
    }
    if (id !== undefined) sheet.dispatching.delete(id)
    afterCall(port)
    // The tool's own result is a route like any other's (I9).
    return withResultRoute(gen, e.agentId, next.origin, next.signal, answered)
  }).catch((_, e, next) => {
    if (next.called || !isSheetChosen()) {
      return next(e)
    }
    // The hook failed (it ran out of time, or threw) with the call perhaps
    // committed: settled at the next trigger, its outcome a notice.
    // Bound to the generation the call was dispatched in: one the process has
    // left settles it never (no trigger reads a retired generation).
    const id = (e as { tool_use_id?: string }).tool_use_id
    if (id !== undefined) {
      sheet.dispatching.get(id)?.unsettled.add(id)
      sheet.dispatching.delete(id)
    }
    return { result: NOT_KNOWN }
  })

  // The built-in, withdrawn: a model's call of it is refused.
  on('tool.call', { tool: 'AskUserQuestion' }, (_, e, next) => {
    // K4's check first, as the refusal answers without reaching the catch-all below.
    triggerCheck()
    return isSheetChosen() && sheet.isWithdrawing && next.origin.plugin === 'engine' ? { deny: WITHDRAWN } : next(e)
  }).catch((_, e, next) => (!next.called && isSheetChosen() && sheet.isWithdrawing && next.origin.plugin === 'engine' ? { deny: WITHDRAWN } : next(e)))

  // The check of K4 at every tool call; the result route on the model's
  // main-loop calls (I9). And the sheet's own hook on Read (C9's Track V,
  // §S3 step 4): while a Read of the sheet's is in flight, what it is handed,
  // who raised it and what settled beneath is that Read's evidence, kept of
  // a dispatch this plugin raised and of no other. It hands every call on
  // unchanged; a Read of the model's own costs nothing more.
  on('tool.call', { tool: /^/ }, async (_, e, next) => {
    triggerCheck()
    const gen = current()
    // Counted as it is entered, its links once `next` settled: a second dispatch shows though its `next` never does.
    const seen: ReadSeen | undefined =
      e.tool === 'Read' && sheet.reading !== undefined && next.origin.plugin === PLUGIN ? { path: (e as unknown as Record<string, unknown>).file_path, origin: next.origin } : undefined
    if (seen !== undefined) sheet.reading?.push(seen)
    const result = await next(e)
    // The links beneath (each one's answer whole) are kept only for what may need the evidence: an error, which a
    // refusal of Read's is. A text or an image needs none.
    if (seen !== undefined && (result as { isError?: unknown } | undefined)?.isError === true) seen.trace = next.trace
    return withResultRoute(gen, e.agentId, next.origin, next.signal, result)
  })

  // The prompt route (I9): what is ready rides any prompt that enters, as
  // context of its own; what a prompt dropped beneath, or one that entered
  // without it, did not carry is put back, each entry on its own. MAWS's
  // ring (MAWS's C5, F33) is filled by the same route when the envelope it
  // would carry names an answer, and dropped otherwise, before anything is
  // taken: nothing then needs putting back. Nothing is awaited before
  // `next`, and a ring orders no step: the engine gives a prompt's hooks ten
  // seconds in all.
  on('prompt.submit', { text: /^/ }, async ($, e, next) => {
    // A spare's first prompt is its use (doperpowers#710).
    spareUsed()
    // A ring orders no step (F33): only a prompt that is not one triggers the check.
    const isRinging = isRing(e)
    if (!isRinging) triggerCheck()
    const gen = routable()
    if (isRinging) {
      const why = ringDrop(gen)
      const line = why === undefined ? `sheet: a ring is filled: the main conversation's envelope, ${keysOf(readyFor(gen as Gen, 'main'))}` : `sheet: a ring is dropped: ${why}`
      // While a reload restores the choice the port is not made yet.
      if (sheet.port === undefined) $.ui.log(line, { to: 'debug' })
      else sheet.port.log(line)
      if (why !== undefined) {
        return { drop: RING_DROP }
      }
    }
    // A slash command's prompt is passed over: what it runs may never reach the model.
    if (gen === undefined || e.command !== undefined) {
      return next(e)
    }
    const port = sheet.port as Port
    const taken = take(gen, 'prompt')
    if (taken.entries.length === 0) {
      return next(e)
    }
    const flight = taken.flight
    // Until the hooks beneath resolve, the prompt can still enter with the envelope: no turn's end releases it.
    if (flight !== undefined) flight.isAdmitting = true
    let result: Awaited<ReturnType<typeof next>>
    try {
      result = await next({ ...e, context: [...(e.context ?? []), ...taken.entries] })
    } catch (error) {
      putBack(gen, taken, [])
      if (flight !== undefined) failFlight(port, gen, flight, message(error))
      throw error
    }
    const entered = result.drop === undefined ? [...(result.context ?? [])] : []
    putBack(gen, taken, entered)
    if (flight === undefined) {
      return result
    }
    if (result.drop !== undefined) {
      failFlight(port, gen, flight, result.drop)
    } else if (!keysIn(entered).some((key) => flight.keys.includes(key))) {
      failFlight(port, gen, flight, 'a hook took it out of the prompt')
    } else if (gen.flights.includes(flight)) {
      flight.isAdmitting = false
      if (e.turnId === undefined) {
        // Its prompt opened a turn, started by now.
        turnOf(flight)
      } else if (sheet.mainTurn !== undefined) {
        // Typed over a running turn: it enters the turn running as it is admitted (the one it was typed over, or
        // one that started while it was held), or the next.
        flight.tentative = sheet.mainTurn
      } else {
        // The turn it was typed over ended while it was held: it enters the next turn, which it opens.
        flight.awaitsTurn = true
      }
    }
    return result
  }).catch((_, e, next) => next(e))

  // The main turn: which runs (the idle route waits for none), and which
  // flights a turn's start makes its own. A subagent that starts again is
  // no longer stopped.
  on('turn.start', { turnId: /./ }, (_, e, next) => {
    if (e.agentId === undefined) {
      // A spare's first main turn is its use, whatever began it (doperpowers#710).
      spareUsed()
      // A main turn, whatever began it, ends a Stop's hold (F34); a subagent's does not.
      endStop()
      sheet.mainTurn = e.turnId
      sheet.lastMainTurn = e.turnId
      sheet.turns += 1
      if (sheet.port !== undefined) publish(sheet.port)
      for (const flight of current()?.flights ?? []) {
        if (flight.awaitsTurn === true) {
          flight.awaitsTurn = false
          flight.turnId = e.turnId
        }
      }
    } else {
      sheet.stopped.delete(e.agentId)
      // Running again: an end it was seen near is read afresh.
      current()?.endSeen.delete(e.agentId)
      // A turn of its own: a cut agent is handed answers again.
      if (sheet.kept?.cutAgents?.includes(e.agentId) === true) {
        const rest = sheet.kept.cutAgents.filter((id) => id !== e.agentId)
        keep({ cutAgents: rest.length > 0 ? rest : undefined })
      }
    }
    return next(e)
  })

  // The check of K4; a main turn's end settles the flights it holds (I9).
  on('turn.complete', { turnId: /./ }, (_, e, next) => {
    triggerCheck()
    if (e.agentId !== undefined) {
      const gen = current()
      if (e.isAborted === true) {
        // The engine cut the agent's request (← or `/background` cut a background agent's, its queued message lost,
        // 2.1.334): it is stopped until a turn of its own starts, so nothing more is handed to it, and what it was
        // handed carries the cut until settled (N29). Its other outcomes go to the main conversation by a drain, as
        // at a stop.
        if (isSheetChosen()) {
          sheet.stopped.add(e.agentId)
          if (sheet.kept?.started !== undefined && sheet.kept.cutAgents?.includes(e.agentId) !== true) keep({ cutAgents: [...(sheet.kept.cutAgents ?? []), e.agentId] })
        }
        if (sheet.port !== undefined && isStarted(gen)) {
          const port = sheet.port
          const handed = [...gen.sentTo].filter(([, agentId]) => agentId === e.agentId).map(([key]) => key)
          if (handed.length > 0) {
            handed.forEach((key) => gen.cutKeys.add(key))
            void keepSent(gen)
            port.after(() => void settleSent(port, gen))
          }
          void drain(port, gen)
        }
      } else if (sheet.port !== undefined && isStarted(gen) && gen.sentTo.size > 0) {
        // A subagent's turn that ended: its end is read a moment later, for the sends it waits on (N29).
        soonSent(sheet.port, gen, END_READ_MS)
      }
    } else {
      // A Stop, read here and set before anything else; not when a later main turn has begun (a message preempted it),
      // running still or ended already.
      if (e.isAborted === true && isSheetChosen() && (sheet.lastMainTurn === undefined || sheet.lastMainTurn === e.turnId)) stopAt()
      if (sheet.mainTurn === e.turnId) sheet.mainTurn = undefined
      if (sheet.port !== undefined) publish(sheet.port)
      const gen = routable()
      if (gen !== undefined) {
        void endTurn(sheet.port as Port, gen, e.turnId, e.reason)
      }
    }
    return next(e)
  })

  // Landing (I9): a row of the routes' kinds, as stored, that holds a block
  // lands its keys, whichever module sent it, in both runners. A human's
  // prompt that quotes one, or MAWS's ring itself, is another kind of row and
  // lands nothing; the context the tool attached to a ring is a route's row.
  on('session.append', { door: /./ }, async (_, e, next) => {
    const stored = await next(e)
    const gen = routable()
    if (gen !== undefined && e.agentId !== undefined && gen.sentTo.size > 0 && stored.message !== undefined && keysIn(contentTexts(stored.message.content)).some((key) => gen.sentTo.get(key) === e.agentId)) {
      // A row of an agent's own conversation holding a key sent to it (N29): its transcript is searched for it.
      soonSent(sheet.port as Port, gen, END_READ_MS)
    }
    if (gen !== undefined && stored.message !== undefined && isRouteRow(e)) {
      const texts = contentTexts(stored.message.content)
      const keys = keysIn(texts)
      // What it delivered, for the rows' receipts (M5).
      deliveredIn(texts).forEach((outcome, id) => gen.delivered.set(id, outcome))
      if (keys.length > 0) {
        sheet.port?.log(`sheet: a ${e.door} row (${JSON.stringify(e.origin)}) landed ${keys.length} ${keys.length === 1 ? 'key' : 'keys'}: ${keys.slice(0, 3).join(', ')}${keys.length > 3 ? ', …' : ''}`)
        land(sheet.port as Port, gen, keys)
      }
    }
    return stored
  })

  // A call's row (§8.3; I11): in every session, whatever the choice, a call
  // of the sheet's form, from its input and its result alone, with the
  // receipts the view or the deliveries give. The head is the row's own
  // (`rowHead`), since the engine's is the call's raw JSON, in every state: a
  // call refused or cut keeps the questions it would have asked, over the
  // engine's own error block. ctrl+o (expanded) shows the engine's whole row.
  on('ui.render', { component: 'ToolUse' }, async ($, e, next) => {
    const { tool, input, output, isExpanded } = e.props
    if (tool !== SHEET_TOOL || isExpanded === true) {
      return next(e)
    }
    const state = rowStateOf(e.props)
    const parsed = state === 'done' ? parseResult(resultTextOf(output)) : undefined
    // A call the sheet answered may be stored in today's form (`askCall`).
    const call = isSheetCall(input) ? input : parsed === undefined ? undefined : todayOnSheet(input)?.call
    // Today's form is the ask's row, and so is a result that is none of the sheet's three.
    const outcome = state === 'done' ? parsed : state
    if (call === undefined || outcome === undefined) {
      return next(e)
    }
    const ids = parsed?.form === 'sentences' ? [...parsed.added, ...parsed.revised].map((item) => item.id) : []
    const facts = rowFacts(ids)
    const lines = parsed === undefined ? askedLines(call) : rowLines(call, parsed, facts)
    return questionRow($, e, { state, head: rowHead(call, outcome, facts), lines })
  })
  // Its result block: the row's lines stand in its place.
  on('ui.render', { component: 'ToolResult' }, async ($, e, next) => {
    const { tool, output, isErrored, isExpanded } = e.props
    if (tool !== SHEET_TOOL || isErrored || isExpanded === true || parseResult(resultTextOf(output)) === undefined) {
      return next(e)
    }
    const { Box } = $.ui.resolve(e)
    return <Box />
  })

  // A subagent stops (E14): a drain, so its pending outcomes go to the main
  // conversation; and, when it stopped with questions open, a notice.
  on('classic.SubagentStop', { hook_event_name: 'SubagentStop' }, (_, e, next) => {
    const gen = current()
    if (isSheetChosen()) {
      sheet.stopped.add(e.agent_id)
    }
    if (sheet.port !== undefined && isStarted(gen)) {
      // Named from the view held now, so the route that opens next carries
      // it: a background agent's completion enters as a prompt a few
      // milliseconds after its stop, before any step could answer (2.1.331).
      // The drain's view names a question the held one did not have yet.
      noticeEnded(gen, e.agent_id)
      void drain(sheet.port, gen).then(() => noticeEnded(gen, e.agent_id))
      // Not an end by itself: the engine stops an agent before it hands it a message queued meanwhile (N29).
      soonSent(sheet.port, gen, END_READ_MS)
    }
    return next(e)
  })
}

/**
 * Whether a prompt is MAWS's ring (MAWS's C5, F33): three tests together, the
 * runner, the origin and the whole text, compared exactly with the marked
 * sentence and nothing normalised. A person types no mark, so a person's
 * message of the same words, in any form the engine hands it on, is a
 * prompt like any other; so is any other origin, a terminal session, or
 * text that differs by one character.
 */
function isRing(e: { text: string; origin: { kind: string } }): boolean {
  // A reloaded module has its choice only once its session.start has read it, and the engine does not hold prompts
  // behind that hook: until then the mark alone, which only MAWS writes, says a composer's frame is a ring.
  return (sheet.kept === undefined || (sheet.runner === 'maws' && isSheetChosen())) && e.origin.kind === 'composer' && e.text === RING
}

/**
 * Why a ring is dropped, or undefined when it is filled: read from the view
 * the mod holds at this instant and from the envelope it would attach,
 * nothing else (F33). An answer the step applied and the mod has not adopted
 * is not ready yet: MAWS rings again.
 */
function ringDrop(gen: Gen | undefined): string | undefined {
  if (sheet.kept === undefined) return 'the choice is not restored yet'
  if (gen === undefined) return 'the sheet has not started in this session'
  const envelope = gen.held?.ready.find((ready) => ready.recipient === 'main')
  if (envelope === undefined) return 'no envelope is ready for the main conversation'
  if (readyFor(gen, 'main') === undefined) return "the main conversation's envelope is on a route already"
  return ringHasAnswer(envelope) ? undefined : "the main conversation's envelope holds no answer"
}

/** How many keys an envelope carries, as the log says it. */
function keysOf(envelope: Envelope | undefined): string {
  const n = envelope?.keys.length ?? 0
  return `${n} ${n === 1 ? 'key' : 'keys'}`
}

/**
 * The result route (I9): a call of the model's main loop that returned, not
 * denied and not aborted, carries what is ready as context on its result:
 * the envelope, a flight of the running turn, and the notices and a context
 * waiting, in both runners (MAWS's C5, F8). Only into the generation it was
 * dispatched in (`dispatched`): a call that ran across a session change (a
 * fork, a /clear) returns as it was, carrying nothing of the session after it.
 */
function withResultRoute<R extends object>(dispatched: Gen | undefined, agentId: string | undefined, origin: { plugin: string }, signal: AbortSignal, result: R): R {
  const gen = routable()
  const { deny, context } = result as { deny?: unknown; context?: readonly string[] }
  if (gen === undefined || gen !== dispatched || agentId !== undefined || origin.plugin !== 'engine' || deny !== undefined || signal.aborted) {
    return result
  }
  const taken = take(gen, 'result')
  if (taken.entries.length === 0) {
    return result
  }
  if (taken.flight !== undefined) {
    taken.flight.turnId = sheet.mainTurn ?? '*'
  }
  return { ...result, context: [...(context ?? []), ...taken.entries] }
}

/** For tests: the same entry points the hooks use, on a port of the test's own. */
export const sheetForTests = {
  check,
  drain,
  sessionStarted,
  settleSeam,
  set: (port: Port, kept: SheetKept, home: string) => {
    sheet.port = port
    sheet.kept = kept
    sheet.home = home
    sheet.gen = newGen(kept.session)
  },
  sheet: () => sheet,
}
