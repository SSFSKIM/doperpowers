# Task Board, B10 — when a notice was delivered: execution (2026-12-06)

> **Composite:** `docs/doperpowers/specs/2026-11-27-task-board-design.md`, child **B10**. **Parent pin:** `c93166fe0` (the composite with R53 ruled and B10's section written). The child's section in the composite ("### B10: …") is its spec; D5's "What became of a notice", D8 and D9 are its design, with D5's one message an act, the store's lock as a leaf that no delivery waits on, and D9's meaning of "delivered" binding; X1, X3 and X8 are the contracts it changes in place. This document carries the constraints, the decisions the composite left to this child, the interfaces and the milestones, and nothing of the design.
>
> **Written against:** this repository's `main` at `3c1175424` (sminos 1.90.0, the `task` plugin 0.7.0, the published set at version 9). MAWS `master` at `17a06d038`, with its branch `task-board-b8` at `2af906d34` read for what this child's work in MAWS will meet; that work starts after B8 has landed whole.
>
> **Read before M1:** the composite's D5 and D9 and its baseline 1 to 5; B1's execution document `docs/doperpowers/plans/2026-11-27-task-board-b1.md`, §3 and §5 (the sending); `sminos/types/tasks/README.md`, "A due sending"; in `sminos/skills/sminos/scripts/sminos.py`, `board_notice`, `deliver_next`, `_conclude`, `delivered_settle`, `delivered_entries` and `settled_already`; in `sminos_tasks.py`, `send`, `_notice`, `reader_outcome` and `sent_words`. **Before M2**, in MAWS: `src/renderer/src/task-board/words.ts` (`sentLine`, `historyOf`) and `copy.ts` as B8 leaves them, and `src/shared/task-board/model.ts`'s `OutcomeSchema`.

After this child the board says what became of a notice. Today, under an act on a card, a notice that sminos could not push at the moment it was sent reads "A notice to ‹asker› was recorded; its delivery was not confirmed then", and stays so for good, though the daemon pushed it seconds later. After B10 that line reads "Delivered to ‹asker›" with the time, as soon as the surface next reads the task. It says as plainly when the asker was woken for the notice, when the notice is still waiting, and when it was not delivered, a notice for the live alone whose session had stopped among the cases. `sminos task show` prints the same.

Nothing in use today breaks on the way, and nothing an agent is sent or told changes. The first milestone is sminos's and ships alone: a MAWS that has not caught up draws what it drew. The new MAWS over an older sminos draws what it drew.

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-06) This document written against the composite at `c93166fe0`, this repository's `main` at `3c1175424` and MAWS `master` at `17a06d038`, and self-reviewed.
- [ ] M1 — sminos: the receipt, the event a sending names, the readers' `delivery`, `sminos task show`; the set's next version.
- [ ] M2 — MAWS: the pin, the model, the line under an act; the pictures, the owner's look; the acceptance.

## Words this document adds

The composite's Terms (notice, outcome, receipt, delivered among them) and B1's words keep their meaning here. Added:

- **The event**: the one event of a project's log that a notice is (`sminos.board_notice` appends it), named by its writer and its sequence in that writer's part of the log.
- **Settled**: said of an event for one session once sminos's delivery record for that session has moved past it (`delivered_settle`), with or without a push.
- **The delivery version**: the version of the published set this child's M1 publishes: the number after the one `main` holds when M1 merges. It is 11 where H6's tasks gate has merged first and B9's M1 has not, as the composite orders them (X1); wherever this document writes "the delivery version", the constant `SET` and the schemas' text read that number.
- **An older sminos**: here, one of before M1: its sendings name no event, its delivery keeps no receipt, and its readers give no `delivery`.

Interface sections are §53 and §54, on from B9's §48 to §52. Decisions are T1 to T11. The look's settlements go on from B9's K67 as K68 to K72. `S/` is `sminos/skills/sminos/scripts/`, `T/` is `sminos/tests/`, and in MAWS `R/` is `src/renderer/src/`.

## Verification

- This document: its design is the composite's section, which the owner's words (R53) and the composite's writer's decisions under "Since the approval" cover; its milestones get one independent read for buildability by `doperpowers:adversarial-reviewer`, folded (Progress). It is reviewed no further.
- Each milestone: the task review of doperpowers:subagent-driven-execution at its boundary. M1 (the set M2 pins) is reviewed before M2 consumes it.
- The branches, through doperpowers:review-code: M1's pull request at **high**; M2's landing at **low**. M1 adds a write to the step in which sminos settles the delivery of every message on the machine, the board's or not: a mistake there loses a message, holds one, or fails a pass. M2 changes the words of one line.
- No gate calls a model, and no paid run is planned. `woken` for a real stopped asker is seen where the composite's A4 is run live, at the recomposition; here it is M1's tests', with the delivery stood in.
- The look: the owner's eye, on two pictures at M2. No review by an agent stands in for it.

## How it lands

Two pull requests.

| landing | where | holds | waits on | what a user has after it |
|---|---|---|---|---|
| M1 | this repository, a worktree's branch from `main` | M1 | nothing: neither B9's M1 nor H6's tasks gate | `sminos task show` saying what became of each notice; every reader's outcome with its `delivery`; a MAWS not yet caught up draws what it drew |
| M2 | MAWS, a branch from master | M2 | M1 merged and released (the pin is cut from its merge commit, or from a later one that holds it); B8 landed whole; the owner's look at two pictures | the line under an act says delivered, woken, still waiting or not delivered, on the app's board and the local page |

In this repository: the pull request raises the sminos plugin's version (`scripts/bump-version.sh --plugin sminos <new>`, checked with `--since origin/main`), in the commit that changes it; the `task` plugin does not change. `ci-gate` is green on its head, its body ends with the session line, and it merges when its review is clean. In MAWS the landing follows B6's steps ("How it lands" there). The collisions known: the set's version number, which H6's tasks gate and B9's M1 also take (T10); the generator and the readers in `S/sminos_tasks.py`, which B9's M1 also edits; in MAWS the wire's minor, and `words.ts` and `copy.ts`, which B8's M6 and B9's M3 also edit.

## Constraints on every milestone

**Binding inheritance** (the composite).

- **One message an act** (D5). No notice is sent, sent again, reworded or recalled by this child. `told_of`, `send`'s order, `_notice`'s table, `resolve_due`, the start line, the ended line and every line and verdict of the door are as they were.
- **No delivery waits on the board, and nothing of a delivery writes the tasks' store** (D3, D5). The receipt is sminos's own file, written under the lock the delivery already holds; a failure to write it fails no delivery and no pass. The store's `seq` does not move when a notice is delivered.
- **"Delivered" is sminos's push, and no reading** (D9). The board says it only where sminos's own delivery said it: from a receipt, or from the answer the sending recorded.
- **A reader takes no lock and writes nothing** (X3).
- **The store's rules** stand as B1's document states them, and **the published set** is written by its generator by hand from this document's shapes, never by the commands; MAWS pins it by digest and never edits the copy.

**This repository's rules** (M1): those B6's document lists under the same heading (Python 3.9 and the standard library only, nothing of the question sheet's touched, the repository public, version bumps by the script, gates through `ci-gate`). No agent-facing text changes.

**MAWS's rules** (M2): those B6's document lists under the same heading, with B7's and B8's additions: nothing of MAWS is built or run on the owner's MacBook; the hosted gates; landing through the architect; copy in `copy.ts`, dates by `@shared/app/date-format`; the local page gains what the shared components draw and nothing of its own (R43).

**Facts of the code**, each read at the pins above.

- **A sent notice's record names no event.** `_notice` (`S/sminos_tasks.py`) writes `{"state": "sent", "how": "notice", "at", "session", "agent": null, "liveOnly", "project", "answer"}`, where `answer` is `str` of what `sminos.board_notice` answered and `at` the tasks' clock then. `send` records it in a step only while the outcome's sending is still the due one it resolved. A message handed to a running subagent is `{"state": "sent", "how": "tell", …, "answer": "queued"}`.
- **`board_notice(session, project, text, live_only)` returns `(how, answer)`** (`S/sminos.py`). It appends one `human` event marked `notice: "tasks"` through `say_appends`, whose identity is `(e["writer"], e["seq"])`; the writer can carry a stream's suffix, and `e["seq"]` is `None` where the event waits for its writer's head. It then delivers as a sender's own call does (`deliver_next(dest, member, due=True)`) and answers that delivery's outcome for the event, or `owed` where the call gave none. The identity is dropped.
- **The answers.** A push is `sent`, `woken`, `sent?` or `woken?` (`PUSHED`). `recorded` is an event settled with nothing pushed: one for the live alone whose session no process holds, a stale hold, a retired member. `held:<why>`, `failed:<…>` and `awaiting-admission` leave the event owed. `owed` is no outcome at this call.
- **sminos's delivery record keeps no word of a settlement.** `projects/<id>/delivered/<session>.json` holds, a writer, `{settled, pending, attempts, …}` (`delivered_entries`): the settled prefix, and no outcome and no time for anything in it. `settled_already(project, session, writer, seq)` says whether an event is in the prefix. Every sminos rebuilds an entry from the fields it knows when it writes the record (`_entry`), so a member an older one does not know is dropped at its next write.
- **An event is settled in `_conclude`** (`S/sminos.py`), which `deliver_next` and the other passes call with the push's outcome while they hold the session's delivery lock (`delivered/<session>.lock`): it calls `delivered_settle(project, key, e["writer"], e["seq"])` for a push, for `recorded`, for a refusal and for a failure given up after `DELIVERY_ATTEMPTS` (60). Three more calls of `delivered_settle` stand in a class further down the file; the executor reads what each settles. For a session MAWS runs (its process recorded `gate`) the outcome is `awaiting-admission` until a model request has taken the row, and the pass after that settles it `sent`.
- **Who delivers later**: the daemon's pass (`deliver_owed`, every tick), and any sender's own call to the same session, which runs `deliver_next` over everything that session is owed. Each may be a sminos of another version than the one that sent.
- **`notice_of(e)` says whether an event is a machine's notice and of which program**; the board's is `TASKS_NOTICE`, `"tasks"`.
- **`show` prints a sending through `sent_words(o)`**: `a notice to [<8 of the session>] for the live alone|that may wake: <answer>`. **A reader's outcome is `reader_outcome(o)`**, the stored outcome with what the readers always give. `cmd_waiting` gives a row's `send` as stored.
- **The set's schema leaves a sending open**: `state.schema.json`'s `send` takes an `answer` of any string and members it does not name.
- **A fixture stands in what a step sends** (`case.json`'s `world`: the sessions a process holds, each notice the step sends and whether it is for the live alone); the replay never runs sminos's delivery.
- In MAWS: **the line under an act is one function**, `sentLine(task, outcome)` (`R/task-board/words.ts`): for a sent notice, `W.woken(recipient)` where the answer is `woken`, `W.owed(recipient)` where it is `owed` ("A notice to ‹who› was recorded; its delivery was not confirmed then"), and `W.sentTo(recipient)` for any other, `recorded` among them; then the due sending, the ended line, the start that showed it, and nothing sent. `OutcomeSchema` is parsed openly, so a member it does not name is dropped, by a daemon of before this child too.

## Decisions settled at authoring

- **T1 · The sending records its event.** `board_notice` answers a third value, the event's `{"writer", "seq"}` where the append gave it a sequence and `None` where it gave none, and `_notice` keeps it on the sent record as `event`. The writer is kept as given, a stream's suffix with it. A notice whose event had no sequence yet is joined to nothing, and reads as it does today.
- **T2 · The receipt is written where the delivery record is settled, for the board's notices alone.** One function, `notice_receipt`, called immediately before each `delivered_settle` for a session's own record, with the outcome that call knows (the push's word in `_conclude`; the word `settled` where a caller settles with none). It returns at once for an event that `notice_of` does not read as the board's. So the receipt costs nothing for any other message, and the board's notice is the one kind whose settlement is kept.
- **T3 · The receipt is a file of its own, written whole, and never in the way.** `delivered/<session>.notices.json` beside the delivery record, replaced through a temporary file, under the session's delivery lock, which every caller of `delivered_settle` holds. Any error writing it is one line in `daemon.log` and nothing else: the settle that follows is made exactly as it would be. It holds at most `RECEIPTS_MAX` (512) notices, the oldest by time dropped first. The other way, a member of the delivery record's own entries, is dropped by the next older sminos that writes the record (the facts above).
- **T4 · The reader's rule is one function over an outcome** (§53, `delivery_of`), in this order: no sent notice, nothing; a receipt for the sending's event decides; else the sending's own answer, where it was a push; else, where the sending names an event, sminos's delivery record says owed or no longer owed; else nothing. It reads the receipt and the delivery record with no lock, each replaced whole by its writer, and a file that does not read is no receipt and no record.
- **T5 · Five states, and sminos's own word beside each** (§53): `delivered`, `woken`, `owed`, `not-delivered`, `unknown`. `sent?` and `woken?`, a push sminos could not confirm, are `delivered` and `woken`, their word kept in `answer` for `show` to print. Every settlement that is no push is `not-delivered`. `unknown` is an event no longer owed with no receipt: an older sminos settled it.
- **T6 · A sending whose own answer was a push needs no receipt.** It is `delivered` or `woken` as of the sending's own time. So every outcome sent before this child that was pushed at once, which is most of them, reads delivered with no new record, and one that was owed then, with no event to join, reads as it did.
- **T7 · The message handed to a subagent is left as it is.** Its record says `queued`, the bridge's answer, and nothing later confirms it; `delivery` is null for it.
- **T8 · `waiting`'s rows carry no `delivery`.** MAWS's waker acts on an outcome nothing was sent for (`send` null, or `none`), which no receipt bears on.
- **T9 · In MAWS the line under an act asks `delivery` first.** `delivered` and `woken` are K68 and K69 with the receipt's time. `owed` is K70. `not-delivered` is the start that showed the act where there was one (today's "Shown to ‹who› at its start"), since that is what then told the asker, and K71 where none has. `unknown` is K72. An outcome with no `delivery` is drawn as today, word for word. No capability word is asked of the service: `delivery` is computed by the reader that printed it and never stored, so an answer either holds it, judged, or does not.
- **T10 · The set's number.** M1 publishes the delivery version: the number after the one `main` holds when it merges. Whichever of M1, H6's tasks gate and B9's M1 merges later rebases its generator on the others' set, takes the next number and adds its part to the README's "Versions". Nothing of this child depends on the number but `SET`.
- **T11 · One landing in MAWS, and its pin moves only forward.** Where MAWS's pin already holds a version at or past the delivery version when M2 starts (B9's, cut later), M2 copies no set and reads `delivery` from the pin it has.

## The look

**The owner's words** (2026-12-06), verbatim: "another feature request I'll propose is notifying when the notification gets delivered to agent. currently it says only "A notice to event-manager was recorded; its delivery was not confirmed then", and when the push message actually arrives to agent, I'd make it show 'delievered'".

**Settled.** Each is the faint line under an act in a card's history (B2's K13), in its place and its type. Every string but "Delivered" is this document's: it goes into `copy.ts` marked `own`, for the owner to see in the pictures. A time is drawn as the history's times are.

| | the outcome's `delivery` | the line | by |
|---|---|---|---|
| K68 | `delivered` | "Delivered to ‹who› at ‹14:02›" | the owner ("delivered"); the rest by this document |
| K69 | `woken` | "‹asker› was woken for it at ‹14:02›" | this document, after K13's "‹asker› was woken for it" |
| K70 | `owed` | "A notice to ‹who› is waiting to be delivered" | this document |
| K71 | `not-delivered`, and no start has shown the act | "Not delivered to ‹who›; it reads it at its next start" | this document |
| K72 | `unknown` | "A notice to ‹who› is no longer waiting; what became of it was not recorded" | this document |

Where `delivery` is `not-delivered` and a start has shown the act, the line is today's "Shown to ‹who› at its start". Where an outcome has no `delivery`, every line is today's.

## Interfaces and Dependencies

Paths are from each repository's root. A name given here is the name that must exist at the end of the milestone that makes it; where an executor finds a better shape, it reports it and the controller rewrites this section.

### §53 · The receipt, the sending's event, the readers and `show` at the delivery version (M1)

    S/sminos.py
      board_notice(session, project, text, live_only) -> (how, answer, event)
            event: {"writer": e["writer"], "seq": e["seq"]} where `how` is "sent" and the append gave the event a sequence; else None
      notice_receipt(project, session, e, outcome)
            T2, T3: nothing for an event notice_of() does not read as TASKS_NOTICE; else the event's entry written into the session's
            receipts, its `at` now. Called under the session's delivery lock, immediately before each delivered_settle of a session's own
            record. It raises nothing: an OSError is one daemon_log line
      notice_receipts(project, session) -> {writer: {seq: {"outcome": str, "at": str}}}
            read with no lock; {} where there is no file or it does not read
      RECEIPTS_MAX = 512

    projects/<id>/delivered/<session>.notices.json         beside <session>.json; replaced whole
      {"v": 1, "notices": {"<writer>": {"<seq>": {"outcome": "sent", "at": "<time>"}}}}

    // tasks/state.json: a sent notice's record gains one member, absent where sminos gave no event
    "send": {"state": "sent", "how": "notice", "at": "<time>", "session": "<uuid>", "agent": null, "liveOnly": true,
             "project": "<project id>", "answer": "owed", "event": {"writer": "<writer>", "seq": 412}}

    S/sminos_tasks.py
      delivery_of(o, memo=None) -> None | {"state", "at", "answer"}
      reader_outcome(o)        + "delivery": delivery_of(o), always there
      sent_words(o)            a sent notice's line ends with what became of it (below)
      SET                      the delivery version

**`delivery_of`, in its order** (T4 to T7). `send` is the outcome's sending.

| where | `delivery` |
|---|---|
| `send` is no dict, or its `state` is not `sent`, or its `how` is not `notice` | null |
| a receipt stands for `send.event` in `send.project` for `send.session`, its outcome `sent` or `sent?` | `{"state": "delivered", "at": <the receipt's>, "answer": <its outcome>}` |
| … its outcome `woken` or `woken?` | `{"state": "woken", "at": <the receipt's>, "answer": <its outcome>}` |
| … any other outcome | `{"state": "not-delivered", "at": <the receipt's>, "answer": <its outcome>}` |
| no receipt, and `send.answer` is `sent` or `sent?` | `{"state": "delivered", "at": send.at, "answer": send.answer}` |
| no receipt, and `send.answer` is `woken` or `woken?` | `{"state": "woken", "at": send.at, "answer": send.answer}` |
| no receipt, and `send` names no `event` that reads (a writer that is a string, a sequence that is an integer from 1) | null |
| no receipt, the project is one this machine knows, and `settled_already` says the event is settled for the session | `{"state": "unknown", "at": null, "answer": null}` |
| no receipt, and the event is not settled | `{"state": "owed", "at": null, "answer": send.answer}` |
| the project is not known here, or the delivery record cannot be read | null |

A reader makes one `memo` a call, so each session's receipts and delivery record are read once however many outcomes name them.

    sminos task show, as text: a sent notice's line, by its delivery
      a notice to [a66cd55b] for the live alone: delivered 2026-12-06 14:02
      a notice to [a66cd55b] that may wake: woken 2026-12-06 14:02
      a notice to [a66cd55b] for the live alone: delivered 2026-12-06 14:02 (sent?)        `answer` in brackets where it is `sent?` or `woken?`
      a notice to [a66cd55b] for the live alone: owed
      a notice to [a66cd55b] for the live alone: not delivered (recorded) 2026-12-06 14:02
      a notice to [a66cd55b] that may wake: no longer owed; what became of it was not kept
      a notice to [a66cd55b] for the live alone: <answer>                                  no delivery: as today

    // the readers (X3): list, list --closed, list --all, show
    a reader's outcome: "delivery" always: the object above, or null
    `waiting`'s rows carry no `delivery` (T8)

The published set (X1) at the delivery version: the store's schema (a sent notice's `event`, optional), the readers' (an outcome's `delivery`, required, an object of the three members or null; `state` one of the five); the examples, an outcome of each state among them; the README's "Versions", "A due sending" brought to what a sending now records, and a paragraph on the receipt: that it is sminos's own file beside its delivery record and no part of the store, what its outcomes are, and that `delivery` is judged at the read and never stored. A `case.json`'s `world` gains two members where used, which the replay's stand-in answers from: `events`, the identity the stand-in's `board_notice` gives each notice the step sends, and `receipts`, the receipts and the settled prefix the stand-in's reads give. New fixtures, one step each:

- a done whose notice sminos answers `owed`, with an event: the sent record with `event`;
- a done whose notice's event has no sequence: the sent record with no `event`;
- a reader's answer (`show --json`) over one store, once for each row of the table above: a receipt `sent`, one `woken`, one `recorded`, an answer `sent` with no receipt, an answer `owed` with no event, an event settled with no receipt, an event not settled, and a `tell`'s record.

The store's `version` stays 1.

### §54 · The model and the line under an act in MAWS (M2)

    test/fixtures/task-board/set/, PROVENANCE.md      the set at the delivery version or later (T11); the digest the pin's test recomputes

    src/shared/task-board/model.ts
      BoardDeliverySchema      { state: 'delivered' | 'woken' | 'owed' | 'not-delivered' | 'unknown', at: a time or null, answer: a string or null }
      OutcomeSchema            + delivery?: BoardDelivery | null, read as absent where it does not parse
    R/task-board/words.ts
      sentLine(task, outcome)  T9: for a sent notice whose outcome carries a `delivery`, K68 to K72 and the shown start; every other case,
                               and every outcome with none, as today
    R/task-board/copy.ts       K68 to K72, marked `own` but for "Delivered"
    test/support/fake-sminos-board.mjs
      prints each outcome's `delivery` as the pin's readers do: from FAKE_SMINOS_BOARD_RECEIPTS, a file of `{ "<outcome key>": <a delivery> }`
      read at each call, where it names the outcome; else by §53's two rows for a sending's own answer; else null. Playing a version
      before the delivery version it prints none

The history's words for the wire's minor: "the Task Board's B10 (M2): an outcome's delivery". The page's host, the app's host, the stores and the service are not edited: the outcome rides the reads they already make.

## The acceptance, by clause

| | clause | proven in |
|---|---|---|
| C.a | A sending of a notice records which event of the project's log it appended, where sminos gave one | M1 |
| C.b | Wherever sminos's delivery settles a notice of the board's for a session it keeps a receipt of the outcome and the time, in a file of its own beside that session's delivery record, under the lock it already holds; a failure to keep one fails no delivery; no other event leaves a receipt | M1 |
| C.c | The readers give every outcome its `delivery`, judged at the read by D5's rule, null where nothing was sent as a notice; reading it takes no lock and writes nothing, and the store's `seq` is unmoved by a delivery | M1 |
| C.d | `sminos task show` prints what became of each notice | M1 |
| C.e | An older sminos, over a store whose sendings name their events, prints its `show` and its readers' answers with no failure; where an older sminos delivers a notice, a newer reader says it is no longer owed and that what became of it was not kept | M1 |
| C.f | No notice's text, no line of the door, no verdict and nothing agents are told changes | M1 |
| C.g | On both surfaces the line under an act says what `delivery` gives, in the words the owner has seen, and what it said before where the read carries none; the wire's change is additive | M2 |
| A18 | the composite's Parent-Level Acceptance, on the page and on the app | M2; its command-line sentences M1 |

## Plan of Work

Two milestones. M1 is sminos's and waits on nothing. M2 pins what M1 published and changes the words of one line.

### M1 — sminos: the receipt, the sending's event, the readers' `delivery`, `show`; the set's next version

**At its end.** A notice of the board's that sminos pushes, at once or later, leaves a receipt beside its session's delivery record. `sminos task show` prints `delivered` with the time for it, and `--json` gives its outcome a `delivery`. A notice still owed reads `owed`; one settled with nothing pushed, `not delivered`. No message of any other kind leaves a receipt, and no delivery is slower, later or different for one. `sminos/types/tasks/` is at the delivery version with a new digest.

**Touches.** `S/sminos.py` (`board_notice`, `notice_receipt`, `notice_receipts`, the callers of `delivered_settle`); `S/sminos_tasks.py` (`_notice`, `delivery_of`, `reader_outcome`, `sent_words`, `SET`); `S/CLAUDE.md` and `sminos/README.md` where they describe a delivery's record or the board's sending; `T/tasks-contract.gen.py` and the set it writes; `T/test_notice.py` (the receipt, in sminos's own suite), `T/test_tasks_telling.py`, `T/test_tasks_contract.py` (the replay's stand-in, `world`'s two members), a new suite `T/test_task_delivery.py` registered in `T/run-sminos-tests.sh`; `T/task_standin.py` if `board_notice`'s third value reaches it; the sminos plugin's manifests through `scripts/bump-version.sh`.

**Interfaces.** Exposes §53: the set at the delivery version is what M2 pins.

**Decisions.** T1 to T8, T10. Every caller of `board_notice` is found and takes three values; none outside the tasks' module is expected. `notice_receipt` is called with the same arguments at each settle and decides by `notice_of` alone, so no caller tests the event's kind. The receipt's time is sminos's own clock at the settle, in the form the tasks' store writes a time, so the readers print it as they print any. `delivery_of` asks `sminos` for the receipt and the delivery record through two small functions it can stand in for in a test; it never imports the delivery's own writers. The older sminos for C.e is the scripts of `3c1175424`, taken by `git archive` as B8's M4 took version 8's, with the same rule for a skip: run once in a checkout that holds the commit before the pull request is handed to its review, the case named and not skipped in the pull request.

**Does not touch.** `deliver_next`'s order, `_conclude`'s decisions (what is settled, what stays owed, what is counted as an attempt), `delivered_settle`, `delivered_entries` and the delivery record's shape; `told_of`, `send`'s order and its step, `resolve_due`, the notice's text, the start line, the ended line; every line and verdict of the door; `cmd_waiting`'s rows; the bridge's `tell`; the store's `version`; the `task` plugin; anything agents are told.

**Proves.** C.a to C.f, and A18's command-line sentences. Behaviours its tests pin, one line each:

- **The receipt.** A notice of the board's pushed to a running session leaves `{"outcome": "sent", "at"}` under its writer and sequence; one that wakes a stopped thread, `woken`; one for the live alone whose session no process holds, `recorded`; one given up after its attempts, its failure's word. A failure under the attempts' limit, a hold and `awaiting-admission` leave none, the event being still owed; the pass that later settles it writes it then. For a session recorded `gate`, the receipt is written by the pass that settles after the admission.
- **Only the board's notices.** A session's own `say` to another, an `@all`, and a `say --notice` of another program, each settled, leave no receipts file where there was none and change none that was there.
- **Never in the way.** With the receipts' file made unwritable (its directory read-only for the test), a notice's delivery settles as it does with it writable: the same outcome answered, the same record written, one line in `daemon.log`. With the file holding something that is no JSON, the next receipt replaces it and the delivery settles.
- The file holds at most `RECEIPTS_MAX` notices: the 513th drops the oldest by time.
- **The sending's event.** A notice sminos answers `sent` or `owed` records `event` with the appended event's writer and sequence, a stream's suffix kept; one whose event had no sequence records none; a `none` sending and a `tell` record none. The record is otherwise byte for byte what it was.
- **The rule, row by row**: `delivery_of` over an outcome for each row of §53's table, the receipt's time given for a receipt and the sending's for a sending's own push; a receipt wins over the sending's answer where both stand (an answer `owed`, a receipt `sent`).
- **Owed, then delivered, with nothing written to the store.** A notice sminos answers `owed` (its session's delivery lock held by the test) reads `owed`; the lock let go and the daemon's pass run, it reads `delivered` with the receipt's time; `tasks/state.json` is byte for byte what it was after the act, its `seq` among it.
- **A reader takes no lock.** With the session's delivery lock and the store's lock both held by the test, `sminos task show --json` answers.
- A receipts file that does not read, a delivery record that does not read and a project this machine does not know each give the row the table says, and no reader fails.
- `sminos task show` prints each of §53's lines; every reader prints the delivery version and `delivery` on every outcome, null where the table says; `waiting`'s rows are what they were.
- **An older sminos** (C.e). The version-9 module's `show` and `list --json`, over a store this branch wrote whose sendings name events, print with no failure. A notice this branch sent `owed` and the version-9 module's delivery pass then settled reads `unknown` here, and `show` prints "no longer owed; what became of it was not kept".
- **Nothing else moved** (C.f): for a done, a decline, a comment, a deferral, another session's done and reopen, the notice's text, what `told_of` gives, the verdict and the store after the act are what they are on `main`, but for `event` on a sent notice's record.
- The generator's `--check` holds the committed set, and the contract's test holds the commands to it.

**Gate.** `ci-gate` on the head, green, before the merge. **Review:** high (Verification).

### M2 — MAWS: the pin, the model, the line under an act; the pictures, the owner's look; the acceptance

**At its end.** On the page and in the app, the line under an act in a card's history says "Delivered to ‹who› at ‹time›" once sminos has pushed the notice, within the surface's reading interval and with no press; it says that the asker was woken, that the notice is waiting, or that it was not delivered, as §53's states give them. Over an older sminos, and through a daemon of before this child, the line is what it was. The owner has seen two pictures of it.

**Touches.** `test/fixtures/task-board/` where the pin moves (T11); `src/shared/task-board/model.ts`, `pin.test.ts` and their tests; `R/task-board/words.ts`, `copy.ts` and their tests; `test/support/fake-sminos-board.mjs` and its test; `src/shared/ipc/wire.ts` (the minor and its history's words) and the generated `wire-manifest.json`; `apps/sheet-page/e2e/board-drawn.spec.ts` and `e2e/lane-a.spec.ts` (one case and the pictures each); the page's rig and the app's, each gaining one step in its dry mode; this document's Progress and Outcomes.

**Interfaces.** Exposes §54. Consumes §53 through the pin.

**Decisions.** T9, T11; K68 to K72. The pictures are of both surfaces: a card's history with one act whose line reads K68 and one whose line reads K70. They are kept outside both repositories and handed to the composite's writer, who asks the owner, with any look then pending; what the owner asks changed is changed in `copy.ts` and the pictures taken again. The rigs' step needs no model and runs against the plugin installed from this repository's `main` at M1's merge commit or later.

**Does not touch.** The service, the hosts, the stores, the page server, the acts of a card. `historyOf` and what stands above the line. The waker.

**Proves.** C.g and A18. In `words.ts`'s tests: `sentLine` for an outcome of each state of `delivery`, with a start that showed the act and without; for a `tell`'s record; for a due sending; and for every case with no `delivery`, the string it gives on master. In `model.ts`'s tests: an outcome whose `delivery` is malformed parses with it absent, and the board is read. In the browser suite over the stand-in, and in `e2e:lane-a` for the app:

- A card whose act's outcome reads `owed` draws K70; the receipts' file then names it `delivered` and nothing else changes: within the surface's reading interval the line draws K68 with the time, with no press and no request but the surface's own reads.
- An outcome of each other state draws its line; one `not-delivered` whose act a start has shown draws "Shown to ‹who› at its start".
- With the stand-in playing the version before the delivery version, every line is what master draws for the same store.

On the Mac runner, in each rig's dry mode, after its B8 steps: with the stood-in asker's process running, a comment is pressed on a task of its own; `sminos task show <id> --json` gives the comment's outcome a `delivery` of `delivered` with a time, the card's line under the comment reads "Delivered to" the asker with that time, and the store's `seq` is the one the comment's step left.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page,e2e:desk-web`. The Electron groups: `e2e:lane-a`; `e2e:cross-build` for the moved minor. On the Mac runner, through CI-opt's gate tool, the dry runs of `e2e:board-live` and `e2e:board-app-live`. **Review:** low (Verification).

## Concrete Steps

A gate tests the committed head. Nothing here builds or runs MAWS on the owner's MacBook.

**M1, in this repository**, from a worktree's root.

    python3 -B sminos/tests/tasks-contract.gen.py            # writes sminos/types/tasks/ at the delivery version
    python3 -B sminos/tests/tasks-contract.gen.py --check    # tasks-contract: <n> cases, digest <sha256>
    scripts/bump-version.sh --plugin sminos <new-version>    # the next version above main's
    scripts/bump-version.sh --since origin/main --plugin sminos
    ci-gate                                                  # GREEN <run-url>

**What M1's commands answer.** On a machine where a session `<A>` runs in a project and has assigned `t1`, from a terminal that is no session:

    sminos task comment t1 "which one, March or April?"     {"v":1,"key":"…","act":"comment","verdict":"applied",…,"outcome":"t1.1","told":"now"}
    sminos task show t1                                      … commented <time> "which one, March or April?" / a notice to [<8 of A>] for the live alone: delivered <time>
    sminos task show t1 --json                               …"outcomes":[{"key":"t1.1",…,"send":{"state":"sent","how":"notice",…,"answer":"sent","event":{"writer":"…","seq":<n>}},"delivery":{"state":"delivered","at":"<time>","answer":"sent"},…}]…
    cat <sminos home>/projects/<project id>/delivered/<A>.notices.json
                                                             {"v":1,"notices":{"<writer>":{"<n>":{"outcome":"sent","at":"<time>"}}}}

**The pin (M2)**, where it moves (T11): as B9's Concrete Steps give it, with M1's merge commit.

**MAWS's gates**, from the worktree's root:

    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes,e2e:sheet-page,e2e:desk-web
    scripts/ci-gate.sh "$PWD" --runner macos --lane hosted --gates e2e:lane-a        # e2e:cross-build where the wire's minor moved

## Outcomes & Retrospective

Pending — written when the child closes, against its purpose: what the board now says of a notice, what "delivered" rests on, what remains, and what was learned.

## For the composite's writer

Each entry is a sentence of the composite this child's work makes false or incomplete, with the replacement proposed.

1. **X1, B10's version.** Proposed, when M1 merges: the pull request, the sminos version, the set's number as it fell and its digest, in X1 and in the Tracking Map's row for B1's set.
2. **B10's Status and the Tracking Map's row**, at each landing.
3. **D8, K68 to K72's words.** They are this document's, to be seen by the owner in M2's pictures. Proposed, after the look: D8 says what the owner kept.
4. **For the hosted store's document** (B4; the same writer). The hub's copy of a task holds each outcome's `delivery` as its machine's reader last printed it. A delivery moves no `seq`, so a machine that sends a task only when its `seq` moves shows the hub "owed" until something else changes the task; whether H3's read notices a changed print, or the store engine's slow pass bounds it, is that document's to say.
5. **For B9's document.** Its M1 and this child's edit the readers and the generator; whichever merges second rebases on the other's set and takes the next number (T10).

**Decisions a reviewer is likely to raise, each with its reason here so it is not raised twice.**

- *Why the delivery does not write the outcome* (the composite's "Since the approval"): the store's lock would then stand under every delivery pass of every message on the machine.
- *Why the receipt is not a member of the delivery record* (T3): every sminos rebuilds that record's entries from the fields it knows, and an older one would drop it.
- *Why no transcript is searched* (the composite's "Since the approval"): a scan at every read of the board, for a notice an older sminos delivered, which a restart of the daemon on the new code ends.
- *Why `sent?` reads delivered* (T5): it is a push sminos made and could not confirm; `show` prints the word beside it.
