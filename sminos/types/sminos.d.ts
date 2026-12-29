/**
 * sminos's contract: the values it keeps in `$.state`, held by the host for
 * the session.
 *
 * `btw`: the ids of the session's side questions answered `started` whose
 * end the bridge's child has not taken yet (hooks/mods/bridge-btw.tsx), so
 * that the module that loads after a reload ends those whose fork the reload
 * aborted. Only sminos writes or reads it.
 *
 * `ask`: the ask mod's async asks and the answers on their way to the model
 * (hooks/mods/ask.tsx), kept so that a reload of the module takes them up,
 * and written on every change of any field it carries; in a session under
 * the question sheet, the sheet's answered questions in the same shape
 * (hooks/mods/sheet.tsx, its `sheet` field below). Another plugin reads it
 * and observes its writes; only sminos writes it. doperpowers' appeal ends
 * its passes when `answered` grows, and its reload waits while `isDialogUp`:
 *
 *   const ASK = { plugin: 'sminos', key: 'ask' } as const
 *   const { value } = await $.state.get(ASK)          // undefined at version 0 where sminos is not loaded
 *   on('state.set', { plugin: 'sminos', key: 'ask' }, ($, e, next) => { ...e.value...; return next(e) })
 *
 * The matcher is written out where it is used: `claude plugin validate`
 * refuses a `$.state.get` reference const that is also handed to `on`.
 */
export type AskSnapshot = {
  shape: 2
  /** The session's async asks, oldest first: the call's id, its questions, and the engine's text once answered. */
  asks: {
    id: string
    questions: { question: string; header: string; options: { label: string; description: string; preview?: string }[]; multiSelect: boolean }[]
    status: 'open' | 'answered'
    answer?: string
  }[]
  /** The answers that have not reached the model, in the order given: the call's id, the delivery text, and whether it waits for a route rather than waking the session (a dismissal). */
  undelivered: { id: string; text: string; isQuiet?: boolean }[]
  isTurnRunning: boolean
  /** An ask's dialog is up: open, or queued behind another. A reload waits for it. */
  isDialogUp: boolean
  /** How many times the human answered this session — an async ask's delivery, a blocking dialog's outcome — so a reader ends what must end when the human speaks (the appeal's passes). */
  answered: number
  /** Where the session's pasted pictures are kept, once the session start named it. */
  store?: { slug: string; sessionId: string; root?: string | null }
  /**
   * A session under the question sheet (hooks/mods/sheet.tsx; the plan
   * docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md, I13): its
   * open questions, each at its revision (`asker` is `main` or the asking
   * agent's id), and how many accepted answers are still owed to the
   * agent (a dismissal, which it is not told of, is none). There, `asks` holds the questions answered last as
   * answered asks, one each (`id` `sheet:<question id>`, no options), from
   * the sheet's record, `answered` counts every question the human
   * answered, a dismissal not being an answer, and no ask is open,
   * undelivered or behind a dialog: the sheet raises none.
   */
  sheet?: { open: { id: string; revision: number; header?: string; question: string; asker: string }[]; owed: number }
}

/**
 * `sheet`: the question sheet's start choice (hooks/mods/sheet.tsx; the plan
 * docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md, I8), made at
 * the process's first `session.start` and kept, so a reload of the module and
 * a /clear keep the process's choice, until a /resume in the process brings
 * another session, which is chosen for again: `sheet` (the tool under the sheet's
 * schema, its `runner` a terminal or MAWS), `today` (today's ask) or `none`.
 * `session` is the session the process is in; `started` the session whose
 * `start` step has answered, before which no other step is ordered for it;
 * `starting` the start step owed for `session` (its nonce, which every retry
 * repeats, its source, the conversation's floor, its transcript and, for a
 * resume, the asks of today's tool it imports), until it answers;
 * `preparing` a resume's or a copy's start still being made ready (its
 * nonce, source and transcript, kept before its floor is read and its asks
 * staged), so that a reload makes it ready again under the same nonce;
 * `left` the session a /clear left, whose record is removed, and
 * `leftWitness` that record's identity as witnessed at the clear
 * (`sminos sheet witness`), which every retry of the removal names. Only sminos
 * writes or reads it.
 */
export type SheetKept = {
  shape: 1
  choice: 'sheet' | 'today' | 'none'
  runner?: 'terminal' | 'maws'
  session: string
  started?: string
  /** `move`: the start asks the step for a move, only where the choice found one could be (C8, N10); `adoptOnly`: a late pass's start, which adopts or does nothing (N11). */
  starting?: { nonce: string; source: 'startup' | 'resume' | 'fork' | 'clear'; floor?: number; transcript?: string; today?: { definite: boolean; asks: { file: string }[]; floorUnknown?: boolean }; move?: true; adoptOnly?: true }
  preparing?: { nonce: string; source: 'resume' | 'fork'; transcript: string; move?: true }
  left?: string
  leftWitness?: string
  /** When a main turn of `session` last ended aborted (a Stop), UTC to the millisecond, until a prompt enters: the idle route opens only for an answer the step accepted later (MAWS's C5, F34). */
  stoppedAt?: string
  /** The storage session of the record `session` keeps where it is another's (C8: it adopted a moved conversation's), and that record's keeper generation. */
  record?: string
  keeperGen?: number
  /**
   * Where a move stands for `session` (C8, §T6): `unsettled`, a fork (or a resume MAWS runs) that asked for one and made no
   * transition yet, still asking on its schedule; `none`, settled; `fenced`, the record keeps `session` no more (or no session is
   * bound in this process), so nothing is drained or handed over from here for the life of the process.
   */
  move?: 'unsettled' | 'none' | 'fenced'
  /** The session an agents' list was read for in this process (C8, N6): only its later refusal with no session bound is a move. */
  bound?: string
  /**
   * What a send handed to a subagent and is not settled yet (C8, N29), so a reload sends none of it again: each key,
   * its agent, where the search for its landing starts in that agent's transcript (its length before the send),
   * whether the engine cut the agent's request while it waited (`cut`), and whether its send was not delivered and it
   * is owed to the main conversation (`reroute`), and whether its hand-over was only prepared, no receipt from the
   * engine yet (`prepared`: a reload searches for it once and gives it to the main conversation if not found).
   */
  sent?: { key: string; agentId: string; from?: number; cut?: boolean; reroute?: boolean; prepared?: boolean }[]
  /** Agents whose request the engine cut (C8, N29): handed nothing until a turn of their own starts, a reload included. */
  cutAgents?: string[]
  /**
   * `session` is a spare the engine's background host started ahead of use, and nobody has used it yet
   * (doperpowers#710), or an engine MAWS started ahead of use under its proof and nobody has used yet (the question
   * sheet's C7: a prestart, which may never be adopted): its start is not ordered, so it has no record, until its first
   * prompt or main turn.
   */
  spare?: true
}

/**
 * `bridgeAsk`: the session manager's questions this session's bridge answered
 * `started` (hooks/mods/bridge-ask.tsx), each its op id and its fork's agent
 * id, until the bridge's child took its end, so that the module that loads
 * after a reload ends those it finds there, `aborted`. A key of its own: `ask`
 * is the ask mod's AskSnapshot, which another plugin observes. Only sminos
 * writes or reads it.
 */
export type BridgeAskKept = { id: string; agentId: string }[]

/**
 * `media`: the desk's uploads this session holds (hooks/mods/bridge-media.tsx,
 * the desk control surface spec's MW5), each attachment where its intake
 * stands, so that the module that loads after a reload claims nothing twice
 * and ends what it cannot know. Only sminos writes or reads it.
 */
export type MediaState = 'pending' | 'claimed' | 'read' | 'forwarded' | 'aborted' | 'failed'
export type MediaAttachment = {
  /** The upload: the desk RPC's nonce. Attachment `index` of it is `<upload>.<index>`. */
  upload: string
  index: number
  /** The name the person gave it, for display: the prelude and the events. */
  name: string
  mediaType: string
  /** Where the daemon saved it, absolute and resolved, inside `root`. */
  path: string
  /** The upload directory the daemon resolved from the live working directory, pinned. */
  root: string
  state: MediaState
  /** The Read's tool-use id, generated when the attachment is claimed. */
  toolUseId?: string
  reason?: string
  /** The last state whose event the bridge's child took. */
  told?: MediaState
}
export type MediaSnapshot = { shape: 1; attachments: MediaAttachment[] }

/**
 * `lane`: the bridge child's resolved verdict on whether this process is a
 * MAWS lane B session (hooks/mods/bridge.tsx, O12 M3): `match`, the bridge
 * only observes; `mismatch`, it controls. Kept so that the module that
 * loads after a reload holds the verdict this process already has. Only
 * sminos writes or reads it.
 */
export type LaneVerdictKept = 'match' | 'mismatch'

/**
 * `launch`: this process's launch (hooks/mods/bridge.tsx, O12 M7), 16
 * random bytes in base64url, minted at the process's first session start:
 * what a remote lane A action is sealed for, which the bridge's child
 * checks before the mod acts. Kept so that the module that loads after a
 * reload names the launch this process already has; a new process (a
 * `--resume`) starts with none and mints its own. Only sminos writes or
 * reads it.
 */
export type LaunchKept = string

/**
 * `mode`: the main loop's permission mode as the engine last reported it to
 * the bridge (hooks/mods/bridge.tsx, `observeMode`): the engine's word for it,
 * when the bridge read it (`$.clock.now()`'s milliseconds) and the event the
 * report came in. Written when the mode reported changes, so that the module
 * that loads after a reload says what was reported before it, not nothing; a
 * new process (a `--resume`) starts with none. Only sminos writes or reads it.
 */
export type ModeKept = { mode: string; at: number; from: string }

/**
 * `holder`: the lane B observer's state (hooks/mods/bridge-holder.tsx, O12
 * M4a), the process's for its life. `observerStarted` is written before the
 * mod first tells its child it is ready, so before the gate's first hello,
 * and never taken back: a seen observer is not an absent one (O12 M4b reads
 * it). `fences` are the gate's live fences, each its connection's `epoch`,
 * the host's `fence`, its latest arm's generation (`armGeneration`, which
 * moves with every arm of it) and that arm's lease; the module that loads
 * after a reload holds each before any model request passes, for its lease
 * plus the heartbeat margin from the load. `owner` is the module instance
 * that wrote it last, for diagnosis.
 *
 * `receipts` (O12 M4b; hooks/mods/bridge-receipts.tsx) is written by every
 * module that knows receipts, so its absence beside `observerStarted` says an
 * M4a observer's module kept the state: that process stays `legacy` for
 * settlement. `reports` are the admission and release reports the child has
 * not durably acknowledged, each naming the session it was made in, replayed
 * until it has; `stopped` the receipts whose request the gate's `stop`
 * ended, released for a retry in this launch once no fence holds. Only
 * sminos writes or reads it.
 */
export type HolderKept = {
  shape: 1
  owner: string
  observerStarted: boolean
  armGenerations: number
  fences: { epoch: string; fence: number; armGeneration: number; leaseMs: number }[]
  receipts?: { reports: ReceiptReport[]; stopped: StoppedReceipt[] }
  /**
   * Whether the process is a fresh one, whose first module was this plugin's
   * M4b or later (O12 M4b): decided once, at the first bootstrap, from the
   * child's word on the process's age, and kept so every later module of the
   * process decides alike. Absent from an M4a module's.
   */
  fresh?: boolean
}

/** A report to the bridge child's route (POST /holder `admit` or `release`), as the mod keeps it until acknowledged. */
export type ReceiptReport =
  | { kind: 'admit'; session: string; ids: string[] }
  | { kind: 'release'; session: string; items: { id: string; attempt: number; present: boolean }[] }

/**
 * A receipt held for its release in this launch: its id, the attempt its row
 * named, the session it was delivered to. A request's `stop` ended it, or a
 * request judged its wake `bodiless` (no body among what it included): that
 * verdict is released `present` false whatever the conversation shows then,
 * so its retry is the full body, the release and the admission reading the
 * same evidence.
 */
export type StoppedReceipt = { session: string; id: string; attempt: number; bodiless?: boolean }

/**
 * `move` (hooks/mods/move.tsx): the hold of a session being moved to another machine, null once it is let go, kept so
 * that a reload of the module holds on: `op` the move, `to` the machine, the lease's length, and, on the engine's
 * clock, when a call that runs is ended and until when a stop seals the hold. Only sminos writes or reads it.
 */
export type MoveKept = { op: string; to: string; leaseMs: number; limitAt: number; sealedUntil: number }

/**
 * `bridgeSeat` (hooks/mods/bridge.tsx): the tier sminos sits in, as the
 * bridge's own `state.get` hook answers the bridge's read of it, a hook
 * hearing a call another hook of its plugin makes. Never stored, and answered
 * to sminos alone: another plugin's read gets the host's nothing.
 */
/**
 * `writtenSinceStop` (hooks/mods/stopped.tsx): whether the person has written
 * since they last stopped the session; absent, or null after the process took up
 * another conversation, while neither was seen. Kept for a module reload. Only sminos writes or reads it.
 */
declare module 'claude-code' {
  interface PluginState {
    sminos: { move: MoveKept | null; moveOwners: Record<string, string>; moveLive: string; ask: AskSnapshot; btw: string[]; bridgeAsk: BridgeAskKept; media: MediaSnapshot; lane: LaneVerdictKept; launch: LaunchKept; mode: ModeKept; holder: HolderKept; bridgeSeat: Tier; sheet: SheetKept; writtenSinceStop: boolean | null }
  }
}
