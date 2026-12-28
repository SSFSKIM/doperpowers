import type { EngineInterface, HookStream, HttpResponse, ProcessSpawnChunk, ProcessSpawnResult, Timer } from 'claude-code'

import type { MediaAttachment, ModeKept, ReceiptReport, StoppedReceipt } from '../../types/sminos'

import type { Place, Seat } from './bridge-place'
import type { Catalog } from './bridge-catalog'

/**
 * The bridge's state: one object for the session, which each of the bridge's
 * modules reads and writes (bridge.tsx names them), the types they share, and
 * their common helpers. `resetBridge` replaces the object whole.
 */

/**
 * The first line of every wake the bridge sends, naming who sends it, so a
 * reader of the transcript (the desk among them) tells a wake from the
 * human's own prompt or a peer's message.
 */
export const WAKE_LINE = '[sminos bridge]'
/** The longest string an event carries; the rest is in the transcript. */
export const TEXT_CAP = 65_536
/** How long a Bash call of an interrupted turn waits for the interrupt's record, and what an agent's stop hands its parent for the stop's note, at most (a TaskStop or an append that never answers). */
export const INTERRUPT_HOLD_MS = 10_000
/** A child that ended on its own is started again after this long, the first time (after a stable run, or ever)... */
export const RESPAWN_FIRST_MS = 0
/** ...and this long the next time it ends at once, doubling from there while it keeps doing so. */
export const RESPAWN_STEP_MS = 1_000
/** Characters of a block's text a snapshot or a resync carries: past it, its tail, marked `truncated`. */
export const BLOCK_TAIL = 65_536
export const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max'] as const
export type Effort = (typeof EFFORTS)[number]

/**
 * The bridge child's verdict on whether this session is MAWS's lane B (O12
 * M3): `match`, its parent is the pid SMNS_MEMBER names; `mismatch`, another
 * spawner is evident (that pid's process alive, older than the session and
 * not its parent: a `claude` a lane B session's Bash started, the marker
 * inherited); `unresolved`, not known (the session's pid not in the
 * registry, `ps` failing, the host gone), which the child retries.
 */
export type LaneVerdict = 'match' | 'mismatch' | 'unresolved'
export const isLaneVerdict = (value: unknown): value is LaneVerdict => value === 'match' || value === 'mismatch' || value === 'unresolved'

export type BridgeEvent = Record<string, unknown> & { type: string }
export type Command = Record<string, unknown> & { id: string; op: string }
/** A command's answer: the `result` event's fields; a refusal's `code` names its kind where DX5 gives one. */
export type Answer = { ok: true; result: Record<string, unknown> } | { ok: false; error: string; code?: string; successor?: string }
/**
 * A fork-agent question answered `started` (bridge-ask.tsx): its fork's agent
 * id, and its end once the fork's turn.complete gave it, until the child took
 * that end. `settle` hands the end to the op that waits for it.
 */
export type OpenAsk = { agentId: string; end?: Record<string, unknown>; settle: (end: Record<string, unknown>) => void; ended: Promise<Record<string, unknown>> }
/**
 * A main-loop response that completed, as the rows can be searched for it
 * (bridge-ask.tsx): its tool calls' ids and its text blocks, a response with
 * no tool call found by its text.
 */
export type ResponseMark = { toolUseIds: string[]; texts: string[] }
/** The model and effort chosen for this session through the bridge; null keeps the session's own. */
export type Override = { model: string | null; effort: Effort | null }
/** A value as an event carries it (`capped`): every string held to TEXT_CAP, and whether any was. */
export type Capped = { value: unknown; cut: boolean }
/**
 * A tool call running now: `owner` is the main turn it belongs to (a main-loop
 * call's turn, or the turn a foreground subagent it runs in was spawned in);
 * `done` resolves with its result's text once it settles; `shown`, its input
 * as the bridge's `tool.call` hook was handed it, the form its events carry.
 */
export type Call = {
  tool: string
  owner: string | undefined
  done: Promise<string | undefined>
  settle: (text: string | undefined) => void
  shown: Capped
  toolUseId?: string
  /** An ask call's first question: what pairs it with the dialog the ask mod opens inside it. */
  question?: unknown
}
/**
 * A steer (or a delivery given into the turn), bound to the main turn it was
 * given in before its row is appended.
 * `isAppended`: the row is in; `isRead`: a main-loop request began after it;
 * `ended`: how its turn ended, while some append of that turn is still pending;
 * `isDelivery`: a delivery's row, which an interrupted turn does not leave unread;
 * `text`: a delivery's text, by which its row is found in the conversation;
 * `frame`: a delivery's frame line, which a wake names (bridge.tsx, wakeText).
 */
export type Steer = { turnId: string; isAppended: boolean; isRead: boolean; ended?: string; isDelivery?: boolean; text?: string; frame?: string }
/**
 * The wake a turn owes for delivered rows it answered before reading, until
 * its prompt settles: `isRead`, a main-loop request began since that carries
 * them; `turnAt`, the main turn already running when it was given, whose
 * first request was built before the rows went in.
 */
export type Wake = { isRead: boolean; turnAt?: string }
/** What an interrupt did to the Bash calls it moved to the background: the tasks it stopped, and those it could not. */
export type Stops = { stopped: string[]; running: string[] }
/** An interrupt of a main turn: `recorded` settles once its record is in (or it failed); the turn's Bash calls wait for it. */
export type Interrupt = { recorded: Promise<void> }
/**
 * A content block of a request still open: its text (a tool call's arguments
 * as JSON) and its last chunk's index; once its `block-row` named it, `uuid`
 * the row and `namedAt` the notice's stamp (ms). A named block is kept until
 * its step ends, since the engine flushes its row only then.
 */
export type Block = { index: number; kind: string; text: string; upTo: number; id?: string; name?: string; uuid?: string; namedAt?: number; truncated?: true }
/**
 * A message still streaming, as the child's snapshot carries it (DX4): its
 * blocks, named or not, the ones a row settled, and `upTo`, its last chunk.
 */
export type Streaming = { turnId: string; agentId: string | null; step: number; model: string; upTo: number; blocks: Map<number, Block>; settled: Set<number> }
/** A loop's latest model request: where its blocks started, in order, and which a row has named. */
export type StepBlocks = {
  turnId: string
  agentId: string | null
  step: number
  starts: { index: number; kind: string; id?: string }[]
  named: Set<number>
  /** The step's end, held until every block that streamed has its row named (STEP_END_WAIT_MS at most). */
  heldEnd?: BridgeEvent
}
/**
 * What a client decided, as the child hands it over: a question's answers;
 * a scoped allow's rules (`updatedPermissions`), resolved by the daemon from
 * the request's own suggestions.
 */
export type Decision = { behavior: 'allow' | 'deny'; message?: string; updatedInput?: { answers?: Record<string, string> }; updatedPermissions?: Record<string, unknown>[] }
export type Outcome = 'allow' | 'deny' | 'answered' | 'withdrawn'
/**
 * A request from outside the terminal, raised until settled: a permission
 * prompt or a question in a dialog (under its call's tool-use id), or an
 * async question of the ask mod's.
 */
export type Request = {
  id: string
  /**
   * This raise of it, a fresh id each time the request becomes pending (`raise`):
   * a call asked again carries the same id and input, so only this tells the
   * card a person answered from the one up now. Kept across a resync.
   */
  appearance: string
  tool: string
  /**
   * The tool's input as `raised` carries it (capped): a permission's call as
   * the bridge's `tool.call` hook saw it, a question's as the engine gave it.
   * `rawInput`, as the engine gave it, never leaves the machine.
   */
  input: unknown
  rawInput: unknown
  isTruncated: boolean
  agentId: string | null
  /** A background subagent's window: after it, the prompt is the terminal's. */
  deadline?: number
  isAsync: boolean
  isQuestion: boolean
  t: number
  /** The turn of its loop it was raised in: that turn's end withdraws it. */
  turnId?: string
  decided?: { decision: Decision; by: string }
  /** The bridge's interrupt aborted its turn. */
  isAborted: boolean
  /** The session's transcript (the PermissionRequest's `transcript_path`): where its loop's rows are read when no record came. */
  transcript?: string
  /** The ask mod's dialog: the call it opened inside, which the transcript names (DX5 `toolUseId`). */
  toolUseId?: string
  /** The engine's `permission_suggestions`, raised only within their bound and for the call this module saw (DX5 `suggestions`). */
  suggestions?: Record<string, unknown>[]
}
/** A row as the session's transcript keeps it, in the shape the Stop hook's export reads (`sminos record`). */
export type TranscriptRecord =
  | { type: 'assistant' | 'user'; uuid: string; origin?: unknown; message: { content: Record<string, unknown>[] } }
  | { type: 'attachment'; uuid: string; attachment: Record<string, unknown> }
  | { type: 'system'; subtype: 'informational'; uuid: string; content: string; pluginRow: { plugin: string; name: string; data?: unknown } }
/** A response row holding message calls, held for the export until `calls`, those still without a result, is empty. */
export type HeldRow = { row: TranscriptRecord; calls: Set<string>; results: TranscriptRecord[] }
/**
 * A call the engine's check put to the dialog: `input` as the check holds it,
 * which pairs the call with its PermissionRequest; `shown`, the running call's
 * input as the bridge's `tool.call` hook saw it, none when it saw no such call.
 */
export type Check = { toolUseId: string; tool: string; agentId: string | null; input: unknown; shown?: Capped }
/** One agent of the session as `$.agent.list()` gives it (the fields the bridge reads). */
/** An agent the desk is stopping: its id, and its note's keeping (resolved once kept, or not to be). */
export type AgentStop = { agentId: string; noted: Promise<void> }
export type ListedAgent = { id: string; description: string; type: string; status: string; parentId?: string; name?: string }
/** A log event's key: its project (absent from a CLI older than the project in the key), writer and seq. */
export type DeliveryKey = { project?: string; writer: string; seq: number }
/**
 * A log event submitted as the human's words, whose row is still to be kept:
 * `isSettled` once its fate was named (`entered` or `refused`), by whichever
 * of its prompt's answer, its row or the session's move came first; nothing
 * names a second.
 */
export type Submission = { key: DeliveryKey; text: string; isSettled?: true }
/**
 * The session left this process (bridge-moved.tsx): ← put it in a background
 * host, where it goes on under `successor` once sminos names it (its alias and
 * short id, and its bridge's socket once that answers).
 */
export type Moved = {
  successor?: string
  alias?: string
  short?: string
  socket?: string
  isLooking: boolean
  /** The lookups' scheduled waits spent so far (MOVED_RETRY_MS); one is armed while `isRetryArmed`. */
  tries: number
  isRetryArmed: boolean
  /** The successor's socket checks spent (MOVED_SOCKET_MS), one armed while `isSocketArmed`. */
  socketTries: number
  isSocketArmed: boolean
}

/** What a move says on the stream and in a resync: where the session goes on, as far as known. */
export function moveFields(m: Moved) {
  return {
    ...(m.successor !== undefined && { successor: m.successor }),
    ...(m.alias !== undefined && { alias: m.alias }),
    ...(m.socket !== undefined && { socket: m.socket }),
  }
}
/**
 * A delivery's prompt the engine has not started yet (its `$.prompt.submit`
 * unsettled): `checks`, the checks of the holds that found it waiting with no
 * main turn running since one last started, `hold` while the hold is named on
 * the delivery (bridge.tsx, watchHolds).
 */
export type Waiting = { key: DeliveryKey; checks: number; hold?: Hold; submission: Submission }
/** What holds a delivery's prompt, as named on it: a panel the engine says is open, or a wait past STALL_CHECKS no engine fact explains. */
export type Hold = 'panel' | 'stalled'
/**
 * A delivery the bridge put in the conversation as a row, until the
 * conversation is known to keep it: `turnId`, the main turn it was appended
 * in, none for a row given while no turn ran (a stop refused its prompt).
 */
export type DeliveredRow = { key: DeliveryKey; text: string; turnId?: string }
/** A delivery the engine dropped after it was submitted, as `delivered {outcome: "refused"}` reports it. */
export type Refusal = { key: DeliveryKey; reason: string; code?: typeof UNCONFIRMED }
/** What the bridge can do, as `GET /status` and the plane's presence carry it (DX5 `capabilities`). */
export type Capabilities = {
  sminos: string
  protocol: number
  engine: string
  ops: string[]
  reads: string[]
  routes: { measured: string }
  /** Each desk control's capability, every key present (bridge-controls.tsx). */
  controls: Record<string, { available: boolean; reason?: string }>
}
/** A desk command (DX5 op `command`) the bridge runs: its op id, the command and its trimmed args. */
export type DeskRun = { id: string; name: string; args: string; prompt?: boolean }
/** How a command's outcome was read back (DX5 `run` end): the settled text, its output row, or nothing sure. */
export type Readback = { how: 'text' | 'row' | 'effect' | 'none'; text?: string; uuid?: string }
/**
 * The readback of the desk run that settled last, while its rows are looked
 * for in the `session.append` hook (bridge-rows.tsx): its command row, then
 * the output row after it; `output` once seen, until its window closes.
 */
export type ReadbackWatch = {
  name: string
  args: string
  phase: 'command' | 'output'
  output?: { text: string; uuid: string }
  done: (readback: Readback) => void
}

/**
 * A main turn's origin as the gate's `turn` names it (OX10): what started it,
 * from the engine's stamp on the prompt that started it (bridge-holder.tsx);
 * `unknown` when nothing correlates, never an inferred `query`.
 */
export type TurnOrigin = 'query' | 'cron' | 'task' | 'peer' | 'unknown'
/**
 * A fence the gate armed (O12 M4a), installed when its arm is relayed: the
 * connection's `epoch` and the host's `fence` number name it (a fence number
 * alone names nothing across a reconnect); `armGeneration` moves with every
 * arm of it, first or renewal, so only the latest arm's `timer` (its lease
 * plus the heartbeat margin, from that arm's receipt) may release it.
 */
export type HolderFence = { epoch: string; fence: number; armGeneration: number; leaseMs: number; timer?: Timer }
/**
 * The bridge child's private route to the gate (its holder bootstrap line):
 * where `POST /holder` goes and what it must carry, the child that said it
 * (`child`, the module's child generation: a later child's relay replaces
 * it), and the connection the child was last welcomed on.
 */
export type HolderRelay = { socket: string; nonce: string; generation: string; pid: number | null; childPid: number | null; child: number; epoch?: string }
/**
 * What came of asking the child to write a `turn` (or an `armed`): `written`;
 * `moot`, the connection it was for gone (409) or the ask malformed, so it
 * never will be; `failed`, no answer, to be asked again.
 */
export type HolderAsked = 'written' | 'moot' | 'failed'
/**
 * A main-loop model request while it is entering, waiting at the fence or
 * inside the model step: the `turn` asked of each fence it waits on (by
 * fence key; one that failed is dropped, to be asked again), and the host's
 * answer to each (`stop` with its reason, else proceed).
 */
export type FencedStep = { turnId: string; entered: number; turns: Map<string, Promise<HolderAsked>>; answers: Map<string, { stop?: string }>; wake?: () => void }
/**
 * A prompt seen entering the main loop, by its engine-stamped origin, at its
 * submission or as its row: `seq` orders it among the turns' starts, and
 * `isTaken` once a turn has it, the one it started or the one running when
 * it came (a delivery into that turn, which starts none).
 */
export type PromptSeen = { kind: string; text: string; uuid?: string; seq: number; isTaken: boolean }
/** A receipt's marker as a row carries it (O12 M4b): the receipt's id, and which delivery attempt of it the row is. */
/** A receipt's marker as a row names it: its attempt, and whether that attempt is a wake (no body of its own: sminos_holder_deliveries.WAKE_MARKER). */
export type ReceiptMark = { id: string; attempt: number; isWake?: boolean }
/**
 * What the observer knows of the receipts its process was handed (O12 M4b,
 * bridge-receipts.tsx): which rows carry markers and where each came among
 * the main turns' starts and requests (`seq`, the holder's order), the
 * markers the conversation held before this module saw any row
 * (`preload`, highest attempt by id and whether a body of it was there, for a conversation this module did not
 * watch begin), the ids nothing more is owed for, the reports the child has
 * not acknowledged, and the stopped receipts awaiting their release.
 */
export type ReceiptsState = {
  rows: Map<string, { marks: ReceiptMark[]; seq: number }>
  preload: Map<string, { attempt: number; hasBody: boolean }>
  /** Every receipt id the live conversation held at the scan: an activation's `retained`. */
  retained: string[]
  scan?: Promise<void>
  /** The scan read the conversation (a failed one is tried again by the next request that may carry a receipt). */
  isScanned: boolean
  /** The receipts no admission is owed for any more, by session and id (receiptKey): an admission of any attempt settles; a release is no admission. */
  done: Set<string>
  reports: ReceiptReport[]
  stopped: StoppedReceipt[]
  isPumping: boolean
  isRetryArmed: boolean
  isReleasing: boolean
}
/** The observer's state (bridge-holder.tsx): what a module keeps of the gate, reloaded from `$.state`. */
export type HolderState = {
  /** This module instance's mark on what it keeps, for diagnosis: a reload's module writes its own. */
  owner: string
  load?: Promise<void>
  /** The kept state restored (or none to restore: no gate): until then every main request waits. */
  isLoaded: boolean
  loaded: Promise<void>
  markLoaded: () => void
  /** The process committed to the gate (O12 M4a): kept before its first ready, never taken back. */
  observerStarted: boolean
  armGenerations: number
  fences: Map<string, HolderFence>
  relay?: HolderRelay
  /** The acknowledgements, one after another in the order the arms came (R1). */
  acks: Promise<void>
  /** The writes of the kept state, in order. */
  writes: Promise<boolean>
  step?: FencedStep
  prompts: PromptSeen[]
  /** Each main turn running, by id: its text at its start, where it started among the prompts seen (`seq`), and its origin once correlated. */
  turns: Map<string, { text: string; seq: number; origin?: TurnOrigin }>
  /** Orders prompts seen, turns started, main requests entered and rows carrying receipt markers. */
  seq: number
  /**
   * Whether the process is a fresh one (O12 M4b, bridge-holder.tsx's
   * restore and bootstrap): one whose first module knew receipts may
   * activate them; any other is an existing process, `legacy` for
   * settlement, observed only if an observer served it before. Undefined
   * until decided: from what a module before this one kept, else at the
   * first bootstrap from the process's age.
   */
  fresh?: boolean
  /** This module handled the process's own SessionStart (`startup`, `resume`, `fork`): its first load's evidence. */
  isProcessStart: boolean
  /** A first bootstrap waiting for that evidence. */
  onProcessStart?: () => void
  receipts: ReceiptsState
  /** The child loop's report pump and release (the session start's `$`, which outlives every hook), set at its bootstrap. */
  pumpReports?: () => void
  releaseStopped?: () => void
}

export type BridgeState = {
  /**
   * The calls that outlive a hook, made in session.start: its `$` lives as
   * long as the child's loop does, so posts, timers and restarts run on it.
   */
  post?: (socketPath: string, nonce: string | undefined, body: string) => Promise<HttpResponse>
  /** A file's text, outside any hook (a transcript read when no record of a decision came). */
  read?: (path: string) => Promise<string>
  log?: (text: string) => void
  after?: (ms: number, fn: () => void) => void
  readId?: () => Promise<string>
  /**
   * A loop's rows on disk past one of them, in disk order, as the child reads
   * its transcript (GET /rows); undefined while that row is not on disk.
   */
  rowsAfter?: (loop: string, after: string) => Promise<string[] | undefined>
  /** Stops the child and starts one for this session. */
  restart?: (session: string) => void
  /** The session's agents as the engine lists them now (`$.agent.list()`). */
  listAgents?: () => Promise<readonly ListedAgent[]>
  /** What the session start said, sent to each child once it says hello. */
  info?: Record<string, unknown>
  /** The session the child serves, the socket it named, and the child itself. */
  session?: string
  socket?: string
  /** The child's, from its hello: every post carries it (DX5 fence). */
  nonce?: string
  child?: HookStream<ProcessSpawnChunk, ProcessSpawnResult>
  /**
   * The bridge's place among the secrets guards (bridge-place.tsx), this
   * module instance's alone: none until a dispatch first settles it. Until
   * then a tool event waits in the queue and no permission's input is raised.
   * While `off` there is no child, nothing is queued (the live state is still
   * kept, for the resync of the child a later `safe` starts), and nothing is
   * raised.
   */
  place?: Place
  /** The bridge's seat (bridge-place.tsx), read once a dispatch first needs it, for this module instance. */
  seat?: Seat
  /**
   * How many times the bridge turned off or back on. A dispatch begun before
   * the last of them read a chain that may no longer stand: it neither turns
   * the bridge back on nor, reading off, turns it off again.
   */
  transitions: number
  /** A read of which guard is loaded failed, and the person was told (once per module instance). */
  isUnreadSaid: boolean
  /** Bumped whenever a child is started or stopped on purpose; a loop of an older one does nothing more. */
  generation: number
  respawnMs: number
  heartbeat?: Timer
  /** The state the last heartbeat posted carried (its JSON), and when it went (bridge.tsx's beat). */
  beatSaid?: string
  beatAt: number
  queue: BridgeEvent[]
  isPosting: boolean
  /** The poster loop (started in session.start) and, while it sleeps, what wakes it. */
  isPosterRunning: boolean
  wake?: () => void
  /**
   * A post to the child of `generation` failed: that child's next post waits
   * RETRY_MS. A wait set for a child since replaced holds up nothing: its
   * successor posts at once.
   */
  retry?: { generation: number }
  /**
   * Between a /clear's session.end and the new session's child: nothing is
   * sent (the old child must not get the new session's events), and the live
   * state they build reaches the new child as its first resync.
   */
  isEnding: boolean
  /** The session's live state, the source of every resync. */
  turns: Map<string, Record<string, unknown>>
  messages: Map<string, Streaming>
  agents: Map<string, Record<string, unknown>>
  mainTurn?: string
  /** Main-loop model requests streaming now. */
  steps: number
  /** Tool calls running now, by call. */
  calls: Map<string, Call>
  toolCalls: number
  /** The model and effort chosen through the bridge, if any. */
  override?: Override
  /**
   * Per mark, the highest seq of a log event submitted: delivery goes in seq
   * order, so any key at or below it was. A mark is `<project>/<writer>`, or
   * the bare writer for a key naming no project; kept marks are taken as
   * they come, whichever they are.
   */
  delivered: Map<string, number>
  /**
   * Whether the module's first hello was read: what the child keeps
   * (override, delivered) and its seed of each loop's cut are taken from it
   * once per module, and a model request begun before it never streams.
   */
  isSeeded: boolean
  /** Steers given in the main turn, and those whose turn ended before their row was in. */
  steers: Steer[]
  /** Wakes for unread delivered rows whose prompt has not settled (bridge.tsx, wakeForSteer). */
  wakes: Wake[]
  /** The main turns the bridge's interrupt is ending, by turn, until each one ends. */
  interrupts: Map<string, Interrupt>
  /**
   * The main turn's streaming messages each interrupt took before its abort,
   * until its record is in: a response row kept once the live state dropped
   * them settles its block there (bridge-rows.tsx, settleCaptured).
   */
  captured: Set<Streaming[]>
  /** For each running foreground subagent, the main turn it belongs to (its tool calls are that turn's). */
  foreground: Map<string, string>
  /** A compaction asked for during the main turn, run when it ends. */
  compact?: { id: string; instructions?: string }
  /** Each loop's running turn (the main loop's under ''). */
  loopTurns: Map<string, string>
  /** Each loop's latest model request and where its blocks started, for pairing rows with blocks. */
  stepBlocks: Map<string, StepBlocks>
  /** Calls the engine's check put to the dialog, oldest first: a PermissionRequest takes its call's id from one. */
  checks: Check[]
  /** Checks whose decision the engine recorded before a PermissionRequest took them (no dialog, or answered at once). */
  decidedChecks: Check[]
  /**
   * The engine's recent decision records by call, oldest first: kept until a
   * request is raised or an async question's dialog is attributed, which may
   * come after the record (the person answered while the hook still ran).
   */
  records: Map<string, { source: string; isAccepted: boolean }>
  /** An async question answered through a dialog whose request had not settled yet: dialog id → question id. */
  askDialogs: Map<string, string>
  /** The ask mod's dialogs running now: dialog id → the ask call it opened inside, if one runs. */
  dialogCalls: Map<string, string | undefined>
  /** Each loop's last row notice (`main`, or the subagent's id): the cut a resync carries. */
  cut: Map<string, string>
  /** Each loop's rows its latest notices named (as `cut` keys them), oldest first: a row past a cut that none named is one no hook saw. */
  named: Map<string, Set<string>>
  /** The loops this module saw from their first row (as `cut` keys them): no seed, nothing held back. */
  freshLoops: Set<string>
  /**
   * Whether a main turn may be running unseen: a module loaded into a session
   * that had its conversation (a reload, a resume) knows neither, until a
   * main turn starts or completes, its next request names it, or the
   * session's engine record says idle.
   */
  isTurnUnknown: boolean
  /** The session's engine record (`<config>/sessions/<pid>.json`), from the child's hello. */
  record?: string
  /** The main loop's async asks and message calls, their call and result rows by call, until both are kept (`export`). */
  pairs: Map<string, { use?: TranscriptRecord; result?: TranscriptRecord }>
  /**
   * The main loop's exports in the transcript's order while a row holding a
   * message call waits for its calls' results: the row (HeldRow), and the
   * exports kept after it by their records. Empty while no row waits.
   */
  exportHold: (HeldRow | TranscriptRecord[])[]
  /** Requests raised and not yet settled, by id; and the last settlements, oldest first. */
  requests: Map<string, Request>
  settled: Record<string, unknown>[]
  /** Request ids minted for a question no check named. */
  minted: number
  /** The agents `$.agent.list()` has named: only a finished agent leaves the list. */
  listed: Set<string>
  /** The agents of the conversation before a /clear: never the new session's. */
  cleared: Set<string>
  /** The agents this conversation's own hooks named since the last /clear (a spawn, a loop's first turn): never set aside. */
  claimed: Set<string>
  /** `agent.spawn` hooks between their `next` and their spawn event: the agent they report is theirs to report. */
  spawning: number
  /** A refresh of the list is due (while any agent runs). */
  isAgentsWatched: boolean
  /** Reads of the list, numbered as they begin: the last begun, and the latest applied. */
  agentReads: { asked: number; applied: number }
  /** Moves at each /clear: a read begun in an earlier conversation is not this one's. */
  conversation: number
  /**
   * Moves at each compaction of the main conversation: a check of delivered
   * rows begun before it holds rows the summary now carries (bridge.tsx).
   */
  compactions: number
  /** After a /clear, the answers that set the old conversation's agents aside; every later read waits for them. */
  clearing?: Promise<void>
  /** The reads of the list not answered yet: a /clear waits for each of them. */
  agentListsInFlight: Set<Promise<readonly ListedAgent[]>>
  /** Deliveries submitted whose prompt row has not been kept yet, oldest first (`delivered` `entered`). */
  submissions: Submission[]
  /** The deliveries whose row is being appended now (appendDelivery). */
  appending: { key: DeliveryKey }[]
  /** The engine answered a read for this session once: a later "no session is bound" is the session leaving, not a start. */
  wasBound: boolean
  /** The session left this process (bridge-moved.tsx); undefined while it is here. */
  moved?: Moved
  /** Set at the session start: a read found the session gone from this process (bridge-moved.tsx, noteMoved). */
  onUnbound?: () => void
  /** Set at the session start: a delivery refused as the session's move (bridge.tsx, refuseDelivery). */
  refuseAsMoved?: (key: DeliveryKey) => void
  /** Deliveries whose prompt the engine has not started, oldest first, and whether a check of their holds is due (bridge.tsx, watchHolds). */
  waiting: Waiting[]
  /** A check of the holds armed or in flight: one at a time. */
  isHoldWatched: boolean
  /** Moves as a main turn starts and at a /clear: a hold sampled across it says nothing of the prompts now waiting. */
  holdEpoch: number
  /** Delivered rows not yet known to stay in the conversation the next request reads (bridge.tsx, recheckDeliveries). */
  deliveredRows: DeliveredRow[]
  /**
   * Refusals no post the child answered has carried yet, oldest first: every
   * resync carries them, so one whose post was lost still reaches the child.
   */
  refusals: Refusal[]
  /** What this module can do, assembled at its session start (and again when the lane verdict moves it); every resync carries it to the child. */
  capabilities?: Capabilities
  /**
   * MAWS's lane B marker (MAWS_LANE=B) on the session's process, read at its
   * session start: the bridge only observes until its child's verdict says
   * `mismatch` (isObserver).
   */
  isLaneMarked: boolean
  /** The child's verdict, once one came; a resolved one is the process's and stands. */
  laneVerdict?: LaneVerdict
  /**
   * The launch (O12 M7): this process's id, minted at its first session
   * start and kept in `$.state` for a reload, handed to every child
   * (`--launch`), which refuses a desk action sealed for another launch.
   */
  launch?: string
  /**
   * Where `launch` came from: `kept` by a module before this one (this
   * process ran before this module), `new` (none was kept: a new process),
   * `unread` (the kept state could not be read: taken as kept).
   */
  launchFrom?: 'kept' | 'new' | 'unread'
  /**
   * The main loop's permission mode as the engine last reported it, absent
   * until it has (bridge.tsx, `observeMode`); kept in `$.state` for a reload.
   * `modeReports` counts the reports, so one read after a later one never
   * replaces it.
   */
  permissionMode?: ModeKept
  modeReports: number
  catalog?: Catalog
  refreshCatalog?: () => Promise<Catalog>
  /** The desk command called and not yet read back: the next waits for it (one at a time, spec §6). */
  deskRun?: DeskRun
  /** Desk commands waiting for the one before them, oldest first. */
  deskQueue: DeskRun[]
  /** The readback looked for now, if any. */
  readback?: ReadbackWatch
  /** Events a caller waits to see posted (bridge-stream, emitTaken): settled true once the child took one, false once it is lost. */
  taking: Map<BridgeEvent, (isTaken: boolean) => void>
  /**
   * The ends of ops answered at once (a desk command's `run`, a side
   * question's `btw`) that no post the child answered has carried yet, oldest
   * first, each with what waits on its taking (bridge-stream, emitOwed): every
   * resync is followed by them, so one whose post was lost, or that came while
   * no child was there, still reaches the child.
   */
  owedEnds: Map<BridgeEvent, () => void>
  /** The side questions open in this session as this module knows them: its own, and those it ends for a module before it (bridge-btw.tsx). */
  btwOpen: Set<string>
  /** The writes of `btwOpen` to the session's `$.state`, in order. */
  btwWrites: Promise<void>
  /** The fork-agent questions open in this session as this module knows them, by op id: its own, and those it ends for a module before it (bridge-ask.tsx). */
  askOpen: Map<string, OpenAsk>
  /** The writes of `askOpen` to the session's `$.state`, in order. */
  askWrites: Promise<void>
  /** An ask is between its busy check and its spawn's answer: another is busy meanwhile. */
  isAskStarting: boolean
  /**
   * The forks whose turn.complete this module heard (bridge-ask.tsx): the
   * next ask reads the list again for a short grace while one is still listed
   * pending or running, since the list lags an end; it never exempts one.
   */
  askEndedAgents: Set<string>
  /**
   * The main loop's last response that completed (its stop chunk carried
   * usage): a fork's tail starts at the row holding it (bridge-ask.tsx).
   */
  lastResponse: ResponseMark
  /**
   * The desk's agent stops whose note to the parent is not in yet
   * (bridge-agent-ops.tsx): an Agent call's result and the stopped agent's
   * task notification wait for them, so the parent's next request carries
   * the note.
   */
  agentStops: Set<AgentStop>
  peerKeys: Set<string>
  peerInFlight: Map<string, Promise<Answer>>
  /**
   * The desk's uploads this module holds (bridge-media.tsx): what `$.state`
   * kept for the session, reconciled once (`mediaLoad`), then every upload the
   * bridge accepts, each attachment where its intake stands.
   */
  media: MediaAttachment[]
  mediaLoad?: Promise<void>
  /** The writes of `media` to the session's `$.state`, in order. */
  mediaWrites: Promise<void>
  /** The one wake an intake may owe: armed until a turn starts, then submitted until its turn starts. */
  mediaWake: { armed?: object; isSubmitted: boolean }
  /** Whether the main turn's state is still unknown (bridge.tsx): a wake waits while it is. */
  isTurnStillUnknown?: () => Promise<boolean>
  /** The lane B observer's fences and the origins of main turns (O12 M4a, bridge-holder.tsx). */
  holder: HolderState
}

const freshHolder = (): HolderState => {
  let markLoaded = () => undefined as void
  const loaded = new Promise<void>((resolve) => (markLoaded = resolve))
  return {
    owner: Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, '0')).join(''),
    isLoaded: false,
    loaded,
    markLoaded,
    observerStarted: false,
    armGenerations: 0,
    fences: new Map(),
    acks: Promise.resolve(),
    writes: Promise.resolve(true),
    prompts: [],
    turns: new Map(),
    seq: 0,
    isProcessStart: false,
    receipts: { rows: new Map(), preload: new Map(), retained: [], isScanned: false, done: new Set(), reports: [], stopped: [], isPumping: false, isRetryArmed: false, isReleasing: false },
  }
}

const fresh = (): BridgeState => ({
  loopTurns: new Map(),
  stepBlocks: new Map(),
  checks: [],
  decidedChecks: [],
  records: new Map(),
  askDialogs: new Map(),
  dialogCalls: new Map(),
  cut: new Map(),
  named: new Map(),
  freshLoops: new Set(),
  isTurnUnknown: false,
  pairs: new Map(),
  exportHold: [],
  requests: new Map(),
  settled: [],
  minted: 0,
  listed: new Set(),
  cleared: new Set(),
  claimed: new Set(),
  spawning: 0,
  isAgentsWatched: false,
  agentReads: { asked: 0, applied: 0 },
  conversation: 0,
  compactions: 0,
  agentListsInFlight: new Set(),
  submissions: [],
  appending: [],
  wasBound: false,
  waiting: [],
  isHoldWatched: false,
  holdEpoch: 0,
  deliveredRows: [],
  refusals: [],
  deskQueue: [],
  taking: new Map(),
  owedEnds: new Map(),
  btwOpen: new Set(),
  btwWrites: Promise.resolve(),
  askOpen: new Map(),
  askWrites: Promise.resolve(),
  isAskStarting: false,
  askEndedAgents: new Set(),
  lastResponse: { toolUseIds: [], texts: [] },
  agentStops: new Set(),
  peerKeys: new Set(),
  peerInFlight: new Map(),
  media: [],
  mediaWrites: Promise.resolve(),
  mediaWake: { isSubmitted: false },
  transitions: 0,
  modeReports: 0,
  isLaneMarked: false,
  isUnreadSaid: false,
  generation: 0,
  respawnMs: RESPAWN_FIRST_MS,
  beatAt: 0,
  queue: [],
  isPosting: false,
  isPosterRunning: false,
  isEnding: false,
  turns: new Map(),
  messages: new Map(),
  agents: new Map(),
  steps: 0,
  calls: new Map(),
  toolCalls: 0,
  delivered: new Map(),
  isSeeded: false,
  steers: [],
  wakes: [],
  interrupts: new Map(),
  captured: new Set(),
  foreground: new Map(),
  holder: freshHolder(),
})

export let state = fresh()

/** Forgets everything; for tests, which share this module. */
export function resetBridge() {
  state = fresh()
}

/**
 * Whether the bridge only observes (O12 M3): a marked session until its
 * child's verdict says `mismatch`, so a lane B session that MAWS controls
 * never has a second controller, and a marked one whose verdict is not in
 * yet (or unresolved) is held to the safe side.
 */
export const isObserver = () => state.isLaneMarked && state.laneVerdict !== 'mismatch'

export const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** An op whose effect may be in, though its call broke: the answer's code, which the daemon reports as an outcome nobody knows. */
export const UNCONFIRMED = 'unconfirmed' as const

/** An effect's call that broke once made: nothing says whether it ran (runCommand answers it UNCONFIRMED). */
export class MayHaveRun extends Error {}

/**
 * An effect's call, a rejection of which is a MayHaveRun: the engine names no
 * case in which one of these rejects with nothing done (a refusal resolves,
 * saying so), but that of a process with no session (isUnbound). Not for
 * `$.turn.abort`, whose rejection is its refusal.
 */
export const effect = <T,>(call: Promise<T>): Promise<T> =>
  call.catch((error: unknown) => {
    throw isUnbound(error) ? error : new MayHaveRun(message(error))
  })

/** A fresh id: 16 random bytes, base64url without padding. */
export function mintId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

/**
 * The engine's words for a call made where the process holds no session
 * (2.1.333): after ← put the session in a background host, the terminal's
 * process keeps the module but no session (bridge-moved.tsx).
 */
export const isUnbound = (error: unknown) => message(error).includes('no session is bound in this process')

export const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value)

export const parsed = (text: string): Record<string, unknown> | undefined => {
  try {
    const value: unknown = JSON.parse(text)
    return isRecord(value) ? value : undefined
  } catch {
    return undefined
  }
}

/**
 * A value with every string in it, at any depth, held to `cap` (TEXT_CAP)
 * UTF-16 units; `cut` says whether any was. A cut never ends inside a
 * surrogate pair (one that would keep a pair's high half alone is a unit
 * shorter): a lone surrogate has no canonical form, so the input could be
 * neither sealed nor matched against a decision's digest.
 */
export function capped(value: unknown, cap = TEXT_CAP): Capped {
  if (typeof value === 'string') {
    if (value.length <= cap) {
      return { value, cut: false }
    }
    const last = value.charCodeAt(cap - 1)
    return { value: value.slice(0, last >= 0xd800 && last <= 0xdbff ? cap - 1 : cap), cut: true }
  }
  if (Array.isArray(value)) {
    const items = value.map((v) => capped(v, cap))
    return { value: items.map((i) => i.value), cut: items.some((i) => i.cut) }
  }
  if (typeof value === 'object' && value !== null) {
    const entries = Object.entries(value).map(([k, v]) => [k, capped(v, cap)] as const)
    return { value: Object.fromEntries(entries.map(([k, c]) => [k, c.value])), cut: entries.some(([, c]) => c.cut) }
  }
  return { value, cut: false }
}

/** A UTF-16 surrogate without its pair: no canonical JSON or UTF-8 carries one. */
const LONE_SURROGATE = /[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/

/**
 * A JSON value's canonical text (RFC 8785, as the hub's codes and the
 * daemon's digests write it: keys sorted by UTF-16 code units, no
 * whitespace, strings and numbers as JSON.stringify writes them), or
 * undefined for a value that has none: a lone surrogate, a number that is
 * not finite, anything that is not JSON.
 */
export function canonical(value: unknown): string | undefined {
  if (value === null || typeof value === 'boolean') {
    return JSON.stringify(value)
  }
  if (typeof value === 'number') {
    return Number.isFinite(value) ? JSON.stringify(value) : undefined
  }
  if (typeof value === 'string') {
    return LONE_SURROGATE.test(value) ? undefined : JSON.stringify(value)
  }
  if (Array.isArray(value)) {
    const items = value.map(canonical)
    return items.every((i) => i !== undefined) ? `[${items.join(',')}]` : undefined
  }
  const proto = isRecord(value) ? Object.getPrototypeOf(value) : undefined
  if (isRecord(value) && (proto === Object.prototype || proto === null)) {
    const entries = Object.keys(value)
      .filter((k) => value[k] !== undefined)
      .sort()
      .map((k) => [canonical(k), canonical(value[k])])
    return entries.every(([k, v]) => k !== undefined && v !== undefined) ? `{${entries.map(([k, v]) => `${k}:${v}`).join(',')}}` : undefined
  }
  return undefined
}

/** UTF-8 bytes of a text that holds no lone surrogate (a canonical text). */
export function utf8Bytes(text: string): number {
  let bytes = 0
  for (const ch of text) {
    const cp = ch.codePointAt(0)!
    bytes += cp < 0x80 ? 1 : cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4
  }
  return bytes
}

/** The key of a loop: a subagent's id, '' for the main loop. */
export const loopKey = (agentId: unknown) => (typeof agentId === 'string' ? agentId : '')

export const isEffort = (value: unknown): value is Effort => EFFORTS.includes(value as Effort)
