# Task Board, B10 — when a notice was delivered: execution (2026-12-06)

> **Composite:** `docs/doperpowers/specs/2026-11-27-task-board-design.md`, child **B10**. **Parent pin:** `744d13b4d` (the composite with R53 ruled, B10's section written, and this document's review folded into it). The child's section in the composite ("### B10: …") is its spec; D5's "What became of a notice", D8 and D9 are its design, with D5's one message an act, the store's lock as a leaf that no delivery waits on, and D9's meaning of "delivered" binding; X1, X3 and X8 are the contracts it changes in place. This document carries the constraints, the decisions the composite left to this child, the interfaces and the milestones, and nothing of the design.
>
> **Written against:** this repository's `main` at `3c1175424` (sminos 1.90.0, the `task` plugin 0.7.0, the published set at version 9). MAWS `master` at `17a06d038`, with its branch `task-board-b8` at `2af906d34` read for what this child's work in MAWS will meet; that work starts after B8 has landed whole.
>
> **Read before M1:** the composite's D5 and D9 and its baseline 1 to 5; B1's execution document `docs/doperpowers/plans/2026-11-27-task-board-b1.md`, §3 and §5 (the sending); `sminos/types/tasks/README.md`, "A due sending"; in `sminos/skills/sminos/scripts/sminos.py`, `board_notice`, `deliver_next`, `_conclude`, `delivered_settle`, `delivered_entries` and `settled_already`; in `sminos_tasks.py`, `send`, `_notice`, `reader_outcome` and `sent_words`. **Before M2**, in MAWS: `src/renderer/src/task-board/words.ts` (`sentLine`, `historyOf`) and `copy.ts` as B8 leaves them, and `src/shared/task-board/model.ts`'s `OutcomeSchema`.

After this child the board says what became of a notice. Today, under an act on a card, a notice that sminos could not push at the moment it was sent reads "A notice to ‹asker› was recorded; its delivery was not confirmed then", and stays so for good, though the daemon pushed it seconds later. After B10 that line reads "Delivered to ‹asker›" with the time, as soon as the surface next reads the task. It says as plainly when the asker was woken for the notice, when the notice is still waiting, and when it was not delivered, a notice for the live alone whose session had stopped among the cases. `sminos task show` prints the same.

Nothing in use today breaks on the way, and nothing an agent is sent or told changes. The first milestone is sminos's and ships alone: a MAWS that has not caught up draws what it drew. The new MAWS over an older sminos draws what it drew.

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-06) This document written against the composite at `c93166fe0`, this repository's `main` at `3c1175424` and MAWS `master` at `17a06d038`, and self-reviewed.
- [x] (2026-12-06) The independent review of this document's milestones by `doperpowers:adversarial-reviewer`: eleven findings, all taken, none dismissed; it found the event's identity sound, the push and uncertain-push words and the due and tell distinctions consistent with the code, a file of its own safe among writers of several versions, MAWS's line holding what T9 needs, and no capability word needed. What moved: the receipt is written at every place a notice leaves a session's debt, each with the word that place knows, a grouped send's carried and skipped events told apart (T2); it is written after the settlement has succeeded, never before (T3); a session MAWS runs is delivered at the time its model request took the notice (T12); the reader says owed only where this machine can judge the debt (T4); `board_notice` keeps its two values and a second function gives the event (T1); the delayed delivery is tested by standing in the sender's own pass; the page's rig is given a peer that takes a frame; the older sminos is the set before this child's, and the pin moves only forward (T10, T11); A18 stays open until A4's live run.
- [x] (2026-12-06) The review's second round, on the fold: five findings, all taken. What moved: a grouped send settles through one helper wherever it settles, a run that failed and a queue disposed of among the places (T2); a receipt carries sminos's own word as the place reports it, `recorded` for a thread's end and `refused-revoked` for a revocation (T2); a revocation's receipt is written by the callers that hold the whole event (T2); the reader takes a settled prefix or a revocation's mark as proof whatever became of the membership, and needs this machine's authority only to say owed (T4); M2 takes H6's pressed time on the pinned lines where it is the first landing to pin it (T11). Review stops here.
- [x] (2026-12-05) M1 — sminos: the receipt, the event a sending names, the readers' `delivery`, `sminos task show`; the set's next version. Built in `08334f164`, then a fix wave `530137a8c` folding the task review and the branch's high review (fourteen findings, all taken: the admission's time read before the settlement, a thread's end reading policy last, a reader's one read a session, a present non-object record, a receipts file kept on a read error, a run's lookup by identity, a receipt's time validated, a channel's pass tested); both re-reviews clean. The set at version 10, 111 cases, digest `30c6d68e…24493fc`; sminos 1.92.0, after `main`'s own 1.91.0.
- [x] (2026-12-07) M2 — MAWS: the pin, the model, the line under an act; the pictures, the owner's look; the acceptance.
  - Built on MAWS branch `task-board-b10`; the pin is at set 11; wire minor 82.
  - The task review and the branch's low review ran one fix wave (`037b7b33e`, `7045c71d4`) and came back clean.
  - The owner kept K68 to K72 as photographed (board task t72).
  - On the mini, both rigs' dry runs went red once at the new step, on the rig's own premise: the text `show`'s `seen` moved `seq`, and the delivery wrote nothing. `3e6640137` fixed it, and both ran green at `e80f17647` (runs 47727942301 and 47734838819).
  - MAWS PR #1116, handed to the architect.
- [x] (2026-12-07) Landing M2: MAWS #1116 merged as master `4d82648fd`. The branch took master `c73399eb0`, where the question sheet's Track V had taken wire 82, and B10 renumbered to 83. The architect's cross-build ran against the installed build `c0e29891` (run 47752250119). The mini dry runs at `e80f17647` stand, because the merge changed no rig step.

## Words this document adds

The composite's Terms (notice, outcome, receipt, delivered among them) and B1's words keep their meaning here. Added:

- **The event**: the one event of a project's log that a notice is (`sminos.board_notice` appends it), named by its writer and its sequence in that writer's part of the log.
- **Settled**: said of an event for one session once sminos's delivery record for that session has moved past it (`delivered_settle`), with or without a push.
- **The delivery version**: the version of the published set this child's M1 publishes: the number after the one `main` holds when M1 merges. It is 11 where H6's tasks gate has merged first and B9's M1 has not, as the composite orders them (X1); wherever this document writes "the delivery version", the constant `SET` and the schemas' text read that number.
- **An older sminos**: here, one of before M1: its sendings name no event, its delivery keeps no receipt, and its readers give no `delivery`.

Interface sections are §53 and §54, on from B9's §48 to §52. Decisions are T1 to T12. The look's settlements go on from B9's K67 as K68 to K72. `S/` is `sminos/skills/sminos/scripts/`, `T/` is `sminos/tests/`, and in MAWS `R/` is `src/renderer/src/`.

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
- **No delivery waits on the board, and nothing of a delivery writes the tasks' store** (D3, D5). The receipt is sminos's own file, written under the lock the delivery already holds, after the settlement it reports has succeeded; a failure to write it, or to log that failure, fails no delivery and no pass and causes no second push. A message of any other kind costs no file read or write more than today; a notice of the board's costs one small file replaced. The store's `seq` does not move when a notice is delivered.
- **"Delivered" is sminos's push, and no reading** (D9). The board says it only where sminos's own delivery said it: from a receipt, or from the answer the sending recorded.
- **A reader takes no lock and writes nothing** (X3).
- **The store's rules** stand as B1's document states them, and **the published set** is written by its generator by hand from this document's shapes, never by the commands; MAWS pins it by digest and never edits the copy.

**This repository's rules** (M1): those B6's document lists under the same heading (Python 3.9 and the standard library only, nothing of the question sheet's touched, the repository public, version bumps by the script, gates through `ci-gate`). No agent-facing text changes.

**MAWS's rules** (M2): those B6's document lists under the same heading, with B7's and B8's additions: nothing of MAWS is built or run on the owner's MacBook; the hosted gates; landing through the architect; copy in `copy.ts`, dates by `@shared/app/date-format`; the local page gains what the shared components draw and nothing of its own (R43).

**Facts of the code**, each read at the pins above.

- **A sent notice's record names no event.** `_notice` (`S/sminos_tasks.py`) writes `{"state": "sent", "how": "notice", "at", "session", "agent": null, "liveOnly", "project", "answer"}`, where `answer` is `str` of what `sminos.board_notice` answered and `at` the tasks' clock then. `send` records it in a step only while the outcome's sending is still the due one it resolved. A message handed to a running subagent is `{"state": "sent", "how": "tell", …, "answer": "queued"}`.
- **`board_notice(session, project, text, live_only)` returns `(how, answer)`** (`S/sminos.py`), to `_notice` and to `write_ended_line` in the tasks' module; `T/test_notice.py` unpacks it directly, the contract's replay stands it in (`T/test_tasks_contract.py`, `World`, from a `case.json`'s ordered `notices`), and so do `T/test_task_closers.py`'s `Telling.world` and the probes of an archived sminos in `T/test_task_defer.py` and `T/test_task_closers.py`, whose two values must stay two. It appends one `human` event marked `notice: "tasks"` through `say_appends`, whose identity is `(e["writer"], e["seq"])`; the writer can carry a stream's suffix, and `e["seq"]` is `None` where the event waits for its writer's head. It then delivers as a sender's own call does (`deliver_next(dest, member, due=True)`) and answers that delivery's outcome for the event, or `owed` where the call gave none. The identity is dropped.
- **The answers.** A push is `sent`, `woken`, `sent?` or `woken?` (`PUSHED`). `recorded` is an event settled with nothing pushed: one for the live alone whose session no process holds, a stale hold, a retired member. `held:<why>`, `failed:<…>` and `awaiting-admission` leave the event owed. `owed` is no outcome at this call.
- **sminos's delivery record keeps no word of a settlement.** `projects/<id>/delivered/<session>.json` holds, a writer, `{settled, pending, attempts, …}` (`delivered_entries`): the settled prefix, and no outcome and no time for anything in it. `settled_already(project, session, writer, seq)` says whether an event is in the prefix, as a boolean: `delivered_load` gives an empty record alike for a file that is not there and for one that does not read, and can raise on a malformed number. Both the record and anything beside it are written through `write_json`, a temporary file in the same directory and a rename. `daemon_log` opens and writes with no guard of its own. `deliver_next` takes the session's delivery lock with no deadline. Every sminos rebuilds an entry from the fields it knows when it writes the record (`_entry`), so a member an older one does not know is dropped at its next write.
- **An event is settled in `_conclude`** (`S/sminos.py`), which `deliver_next` and the other passes call with the push's outcome while they hold the session's delivery lock (`delivered/<session>.lock`): it calls `delivered_settle(project, key, e["writer"], e["seq"])` for a push, for `recorded`, for a refusal and for a failure given up after `DELIVERY_ATTEMPTS` (60). It is not the only place an event leaves a session's debt. `SendDelivery.landed` (the class a grouped `send` delivers through) settles, in one call, the frames its run just wrote and the events it skipped ahead of them (one for the live alone, a stale one), and is also reached after a write it could not confirm. In `S/sminos_outcomes.py`, `refuse_owed` settles an event as `refused-read-only`, and `settle_ended` settles what a thread still owed when it ended (`settle_ended_owed` calls it). And `delivered_revoke` marks an event revoked, after which `_entry` moves the prefix past it with no call of `delivered_settle`. A channel's passes (`owing` given) keep a thread's record under a thread's lock; the board writes into no channel (`board_notice` refuses one). For a session MAWS runs (its process recorded `gate`) the outcome is `awaiting-admission` until a model request has taken the row: the bridge's `admit` then writes `admitted: {…, at}` on the holder's receipt (`S/sminos_holder_deliveries.py`), a later pass settles the event `sent`, and that settlement removes the holder's receipt. The later pass can be long after the admission.
- **Who delivers later**: the daemon's pass (`deliver_owed`, every tick), and any sender's own call to the same session, which runs `deliver_next` over everything that session is owed. Each may be a sminos of another version than the one that sent. A member whose row is of another machine is delivered there (`board_notice` answers `owed` for one that is not `local`), and its record and receipt are on that machine.
- **`notice_of(e)` says whether an event is a machine's notice and of which program**; the board's is `TASKS_NOTICE`, `"tasks"`.
- **`show` prints a sending through `sent_words(o)`**: `a notice to [<8 of the session>] for the live alone|that may wake: <answer>`. **A reader's outcome is `reader_outcome(o)`**, the stored outcome with what the readers always give. `cmd_waiting` gives a row's `send` as stored.
- **The set's schema leaves a sending open**: `state.schema.json`'s `send` takes an `answer` of any string and members it does not name.
- **A fixture stands in what a step sends** (`case.json`'s `world`: the sessions a process holds, each notice the step sends and whether it is for the live alone); the replay never runs sminos's delivery.
- In MAWS: **the line under an act is one function**, `sentLine(task, outcome)` (`R/task-board/words.ts`): for a sent notice, `W.woken(recipient)` where the answer is `woken`, `W.owed(recipient)` where it is `owed` ("A notice to ‹who› was recorded; its delivery was not confirmed then"), and `W.sentTo(recipient)` for any other, `recorded` among them; then the due sending, the ended line, the start that showed it, and nothing sent. `OutcomeSchema` is parsed openly, so a member it does not name is dropped, by a daemon of before this child too.

## Decisions settled at authoring

- **T1 · The sending records its event, and `board_notice` keeps its two values.** A second function, `board_notice_event`, does what `board_notice` does and answers three values, the third the event's `{"writer", "seq"}` where the append gave it a sequence and `None` where it gave none; `board_notice` is its first two. `_notice` calls the new one and keeps the event on the sent record as `event`; `write_ended_line` and every double of the two-valued function are left as they are, the probes of an archived sminos among them. The writer is kept as given, a stream's suffix with it. A notice whose event had no sequence yet is joined to nothing, and reads as it does today.
- **T2 · A receipt is written wherever a notice of the board's leaves a session's debt, in sminos's own word for what happened there.** One function, `notice_receipt`, which returns at once for an event that `notice_of` does not read as the board's and for a channel's pass. Its callers, each read at the pin: `_conclude`, with the push's outcome as it settles it (`sent`, `woken`, their uncertain forms, `recorded`, a refusal, a failure given up); `SendDelivery`, which settles in three places (`landed`, after a run that wrote; `fail`, for the events skipped ahead of a frame that failed; `settle`, for what is left of its queue) and comes to settle each event through one helper of its own that settles and then writes the receipt, with the run's word (`sent`, `woken`, or its uncertain form) for an event the run carried and `recorded` for one it skipped, a frame that failed and stays owed having none; `refuse_owed`, its `refused-read-only`; `settle_ended`, the word it reports for the event (`recorded`, or `refused-read-only` where policy refused it), but the push's own word where a push of the event was already noted, and `sent` where a holder's receipt says it was admitted; and a revocation, `refused-revoked` (`REFUSED_REVOKED`), written by `revoke_owed` and `WordsGate.held`, which hold the whole event, after `delivered_revoke` has made a new mark: `delivered_revoke` itself is handed only a writer and a sequence, from which no notice can be told. No word is made up for the board: `delivery.answer` and `show` print what sminos itself calls the settlement. The executor searches for any other place an event leaves the debt and gives it its word.
- **T3 · The receipt is a file of its own, written after the settlement and never in the way.** `delivered/<session>.notices.json` beside the delivery record, replaced through a temporary file, under the session's delivery lock, which every caller holds. It is written immediately after the settlement it reports has succeeded, and before a holder's receipt is removed: written before, a settlement that then failed would leave a receipt that says `recorded` for a notice still owed, which an older daemon could later push with nothing to correct it. A receipt lost after a settlement reads as `unknown`, which is true. Any error in writing it is one line in `daemon.log`, itself best-effort, and nothing else: no exception leaves `notice_receipt`. A file that holds something else is replaced by the new receipt alone. It holds at most `RECEIPTS_MAX` (512) notices, the oldest by time dropped first. The other way, a member of the delivery record's own entries, is dropped by the next older sminos that writes the record (the facts above).
- **T4 · The reader's rule is one function over an outcome, and it says owed only where this machine can judge** (§53, `delivery_of`), in this order: no sent notice, nothing; a receipt for the sending's event decides; else the sending's own answer, where it was a push; else, where the sending names an event, what sminos's delivery record says of it. That last is asked through one read-only function, `notice_debt`, which answers `settled`, `owed`, or nothing. What the record itself proves comes first, whoever the session now is: a settled prefix that has reached the event, or the event's sequence among the writer's revoked marks, is `settled`, for a member since retired too. Saying `owed` needs more: the project known here and the session's row in it this machine's own, since a record that is not there yet, or a prefix below the event, proves a debt only for a delivery this machine makes. Everything else is nothing: a project not known, a row of another machine or none where the record proves no settlement, a record that does not read. Where it answers nothing, `delivery` is null and the surfaces say what they said before. The sending's own `project` and `session` are what is asked of, never the task's target as it now stands. Both reads take no lock: each file is replaced whole by its writer.
- **T5 · Five states, and sminos's own word beside each** (§53): `delivered`, `woken`, `owed`, `not-delivered`, `unknown`. `sent?` and `woken?`, a push sminos could not confirm, are `delivered` and `woken`, their word kept in `answer` for `show` to print. Every settlement that is no push is `not-delivered`. `unknown` is an event no longer owed with no receipt: an older sminos settled it.
- **T6 · A sending whose own answer was a push needs no receipt.** It is `delivered` or `woken` as of the sending's own time. So every outcome sent before this child that was pushed at once, which is most of them, reads delivered with no new record, and one that was owed then, with no event to join, reads as it did.
- **T7 · The message handed to a subagent is left as it is.** Its record says `queued`, the bridge's answer, and nothing later confirms it; `delivery` is null for it.
- **T8 · `waiting`'s rows carry no `delivery`.** MAWS's waker acts on an outcome nothing was sent for (`send` null, or `none`), which no receipt bears on.
- **T9 · In MAWS the line under an act asks `delivery` first.** `delivered` and `woken` are K68 and K69 with the receipt's time. `owed` is K70. `not-delivered` is the start that showed the act where there was one (today's "Shown to ‹who› at its start"), since that is what then told the asker, and K71 where none has. `unknown` is K72. An outcome with no `delivery` is drawn as today, word for word. No capability word is asked of the service: `delivery` is computed by the reader that printed it and never stored, so an answer either holds it, judged, or does not.
- **T10 · The set's number, and the set before it.** M1 publishes the delivery version: the number after the one `main` holds when it merges. Whichever of M1, H6's tasks gate and B9's M1 merges later rebases its generator on the others' set, takes the next number, keeps the others' fields and fixtures, and adds its part to the README's "Versions". Nothing of this child depends on the number but `SET`. The older sminos of C.e is the scripts of `main` at the commit this branch stands on when it merges, the set's version before the delivery version, whatever that is, named with its digest in the pull request.
- **T11 · One landing in MAWS, and its pin moves only forward.** Where MAWS's pin already holds a version at or past the delivery version when M2 starts (B9's, cut later), M2 copies no set and reads `delivery` from the pin it has. Where it holds an older one, M2 copies the set from the newest commit of `main` that any landed work of MAWS's pins, or from M1's merge commit where that is newer, never an older set over a newer; B9's document binds its own M2 the same way (its N16), and the rule is checked again at each landing. The stand-in's switch between an older reader and a newer is the delivery version itself. Where the set M2 pins holds H6's pressed time and MAWS's model does not yet take it, M2 takes it on the pinned lines of the human's acts, read and written back byte for byte as `pin.test.ts` asks, with no surface made to send it, as B9's N16 says of its own M2.
- **T12 · A session MAWS runs is delivered when its model request took the notice.** The receipt's time for such a settlement is the holder's `admitted.at`, read before the holder's receipt is removed, and not the time of the later pass that noticed it, which a stopped daemon can put a day on. Every other receipt's time is sminos's clock at the settlement.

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
      board_notice_event(session, project, text, live_only) -> (how, answer, event)
            T1: board_notice's work. event: {"writer": e["writer"], "seq": e["seq"]} where `how` is "sent" and the append gave the
            event a sequence; else None
      board_notice(session, project, text, live_only) -> (how, answer)          the first two of it, as today
      notice_receipt(project, session, e, outcome, at=None, owing=None)
            T2, T3, T12: nothing for an event notice_of() does not read as TASKS_NOTICE, and nothing where `owing` is given; else the
            event's entry written into the session's receipts, its `at` the time given or now. Called under the session's delivery
            lock, immediately after the settlement it reports. It raises nothing: an error is one best-effort daemon.log line
      notice_receipts(project_id, session) -> {writer: {seq: {"outcome": str, "at": str}}}
            read with no lock; {} where the project is not known, there is no file, or it does not read
      notice_debt(project_id, session, writer, seq) -> "settled" | "owed" | None
            T4: read with no lock and never raising. "settled" where the session's delivery record reads and its settled prefix for
            the writer has reached `seq`, or `seq` is among the writer's revoked marks, whatever the session's membership is now;
            else "owed" where the project is known here, the session's row in it is this machine's own, and the record is not
            there yet or reads; else None (a project not known, a row of another machine or none, a record that is there and does
            not read: not JSON, or an entry whose numbers do not read)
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

**As built (M1).** The names above exist as given, with these beside them:

- `notice_evidence(project, session, e, outcome, owing=None) -> (word, at) | None`. It reads a board notice's word, and for a `sent` the holder's `admitted.at` (`sminos_holder_deliveries.admitted_at`), under the lock and **before** `delivered_settle`; the holder sweep takes no delivery lock and can remove the holder's receipt between the settlement and a later read. For any other event it reads nothing.
- `_conclude` and `settle_ended` take the evidence first, settle, then call `notice_receipt` with that word and time. `notice_receipt` itself reads no admission.
- `notice_receipt`'s `outcome` may be a function, called only for the board's notice, so a caller never tests the event's kind and pays nothing for another message.
- `sminos_outcomes.ended_word(project, sid, record, e, outside, policy)` gives a thread end's word. A noted push and an admission come first; policy is read last and only where both miss, as before this child.
- `SendDelivery.settled(e, word)` is the one helper its `landed`, `fail` and `settle` settle through. A run's carried events are a set of `(writer, seq)`, asked of a board notice alone.
- A grouped send that woke its session gives its runs `woken`/`woken?`, as `deliver_next` calls a push after a wake.
- `notice_debt(…, memo=None)`: one reader call reads a session's delivery record and its row once, however many of its notices are asked about.
- A record that is present but not a JSON object (`null` among them) answers nothing; only a missing file is "not there yet".
- `notice_receipts` passes over an entry whose `at` is not a real time in the store's form (`receipt_time`). A receipts file that cannot be read for any reason but its absence is left as it is, not replaced.
- `reader_outcome(o, memo=None)`; `sminos_tasks.delivery_words(d)` and `PUSHED_AS` give `show`'s ending.
- The set at M1's merge is version 10 (111 cases); X1's entry takes the number and digest as they fall at the merge (T10).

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
| no receipt, and `notice_debt` of `send.project`, `send.session` and the event answers `settled` | `{"state": "unknown", "at": null, "answer": null}` |
| no receipt, and it answers `owed` | `{"state": "owed", "at": null, "answer": send.answer}` |
| no receipt, and it answers nothing | null |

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

The published set (X1) at the delivery version: the store's schema (a sent notice's `event`, optional), the readers' (an outcome's `delivery`, required, an object of the three members or null; `state` one of the five); the examples, an outcome of each state among them; the README's "Versions", "A due sending" brought to what a sending now records, and a paragraph on the receipt: that it is sminos's own file beside its delivery record and no part of the store, what its outcomes are, and that `delivery` is judged at the read and never stored. A `case.json`'s `world` gains what the replay's stand-in answers from, each only where used. An entry of `notices` may carry `event`, `{"writer", "seq"}`, which the stand-in's `board_notice_event` gives with that notice's answer, and none gives `None`. And `delivery`, by session: `{"<session>": {"settled": {"<writer>": <n>}, "receipts": {"<writer>": {"<seq>": {"outcome", "at"}}}}}`, with an optional `"revoked": {"<writer>": [<seq>, …]}` beside them, from which the stand-in answers `notice_receipts` and `notice_debt` (a writer absent from `settled` owes everything); a session absent from `delivery` is one this machine cannot judge, and `notice_debt` answers nothing for it. New fixtures, one step each:

- a done whose notice sminos answers `owed`, with an event: the sent record with `event`;
- a done whose notice's event has no sequence: the sent record with no `event`;
- a reader's answer (`show --json`) over one store, once for each row of the table above: a receipt `sent`, one `woken`, one `recorded`, an answer `sent` with no receipt, an answer `owed` with no event, an event settled with no receipt, an event not settled, an event of a session `delivery` does not hold, and a `tell`'s record.

The store's `version` stays 1.

### §54 · The model and the line under an act in MAWS (M2)

    test/fixtures/task-board/set/, PROVENANCE.md      the set at the delivery version or later (T11); the digest the pin's test recomputes

    src/shared/task-board/model.ts
      BoardDeliverySchema      { state: 'delivered' | 'woken' | 'owed' | 'not-delivered' | 'unknown', at: a time or null, answer: a string or null }
      OutcomeSchema            + delivery?: BoardDelivery | null, read as absent where it does not parse
    R/task-board/words.ts
      sentLine(task, outcome, now)  T9 (`now` sets the time's form: the clock alone when it is today's, else the day and clock): for a sent notice whose outcome carries a `delivery`, K68 to K72 and the shown start; every other case,
                               and every outcome with none, as today
    R/task-board/copy.ts       K68 to K72, marked `own` but for "Delivered"
    test/support/fake-sminos-board.mjs
      prints each outcome's `delivery` as the pin's readers do: from FAKE_SMINOS_BOARD_RECEIPTS, a file of `{ "<outcome key>": <a delivery> }`
      read at each call, where it names the outcome; else by §53's two rows for a sending's own answer; else null. Playing a version
      before the delivery version it prints none

**As built (M2).**
- **The pin** is the set at version 11, copied from `main` at `2f5499336`. It is byte for byte what #792 (`12430dd0b`) first published, digest `a39d8ca5…6cd03`. MAWS's root `.gitignore` drops `*.log`, so the set's `run.log` fixtures are kept by a negation for the set's directory. `LATER_SETS` is empty, since the pin is the newest set.
- **The stand-in** prints no `links` at 11. MAWS's model takes them at B9's M2. Until then the exact-step tests compare the pin's output with `links` set aside.
- **A malformed `delivery`** reads as absent and the board is read, including one whose `at` has the store time's shape but is no real time.
- **The wire's minor** is 82.
- **The rigs** check the delivered time against the outcome's own `at`, not `send.at`. A push made inside the door's call is settled, and its receipt stamped, before the sending's `at` is written.
- **The expected lines** of the page's and the app's suites are one table, in `test/support/task-board-delivery.ts`.
- **Files touched beyond M2's list:** `.gitignore`, `tsconfig.e2e.json`, `kinds.test.ts`, the service's tests, the IPC schema test, and `test/support/board-live{,-run}.ts`.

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
| A18 | the composite's Parent-Level Acceptance, on the page and on the app | M2, and for its `woken` sentence A4's live run at the recomposition; its command-line sentences M1 |

## Plan of Work

Two milestones. M1 is sminos's and waits on nothing. M2 pins what M1 published and changes the words of one line.

### M1 — sminos: the receipt, the sending's event, the readers' `delivery`, `show`; the set's next version

**At its end.** A notice of the board's that sminos pushes, at once or later, leaves a receipt beside its session's delivery record. `sminos task show` prints `delivered` with the time for it, and `--json` gives its outcome a `delivery`. A notice still owed reads `owed`; one settled with nothing pushed, `not delivered`. No message of any other kind leaves a receipt or costs a file read or written more, and no delivery is decided differently for one. `sminos/types/tasks/` is at the delivery version with a new digest.

**Touches.** `S/sminos.py` (`board_notice`, `board_notice_event`, `notice_receipt`, `notice_receipts`, `notice_debt`, `_conclude`, `SendDelivery`'s `landed`, `fail` and `settle`, `revoke_owed`, `WordsGate.held`); `S/sminos_outcomes.py` (`refuse_owed`, `settle_ended`); `S/sminos_tasks.py` (`_notice`, `delivery_of`, `reader_outcome`, `sent_words`, `SET`); `S/CLAUDE.md` and `sminos/README.md` where they describe a delivery's record or the board's sending; `T/tasks-contract.gen.py` and the set it writes; `T/test_notice.py` (the receipt, in sminos's own suite), `T/test_tasks_telling.py`, `T/test_tasks_contract.py` (the replay's stand-in, `World`, and `world`'s new members), `T/test_task_closers.py` (`Telling.world`, the double of the live code), a new suite `T/test_task_delivery.py` registered in `T/run-sminos-tests.sh`; `T/task_standin.py` if `board_notice`'s third value reaches it; the sminos plugin's manifests through `scripts/bump-version.sh`.

**Interfaces.** Exposes §53: the set at the delivery version is what M2 pins.

**Decisions.** T1 to T8, T10, T12. `board_notice`'s callers and doubles are not edited but the two that must give an event: `_notice`, and the doubles of the live code (the replay's `World`, `Telling.world`). `notice_receipt` decides by `notice_of` alone, so no caller tests the event's kind. A receipt's time is in the form the tasks' store writes a time, so the readers print it as they print any. `delivery_of` asks `sminos` through `notice_receipts` and `notice_debt` alone, which a test stands in; it never imports the delivery's own writers. The older sminos for C.e is T10's, taken by `git archive` as B8's M4 took version 8's, with the same rule for a skip: run once in a checkout that holds the commit before the pull request is handed to its review, the case named and not skipped in the pull request.

**Does not touch.** `deliver_next`'s order, `_conclude`'s decisions (what is settled, what stays owed, what is counted as an attempt), what `SendDelivery` pushes and settles (it is only told which events its run carried), `delivered_settle`, `delivered_entries` and the delivery record's shape; a channel's passes; `write_ended_line`; `told_of`, `send`'s order and its step, `resolve_due`, the notice's text, the start line, the ended line; every line and verdict of the door; `cmd_waiting`'s rows; the bridge's `tell`; the store's `version`; the `task` plugin; anything agents are told.

**Proves.** C.a to C.f, and A18's command-line sentences. Behaviours its tests pin, one line each:

- **The receipt, at each place a notice leaves the debt** (T2). A notice of the board's pushed to a running session leaves `{"outcome": "sent", "at"}` under its writer and sequence; one that wakes a stopped thread, `woken`; one for the live alone whose session no process holds, `recorded`; one given up after its attempts, its failure's word; one refused as read-only, `refused-read-only`; one its thread's end settles, `recorded`, and `refused-read-only` where the end reports that; one revoked, by each of its two callers, `refused-revoked`. A failure under the attempts' limit, a hold and `awaiting-admission` leave none, the event being still owed; the pass that later settles it writes it then.
- **A grouped send tells what it carried from what it skipped.** With an earlier notice of the board's and a notice for the live alone, both owed to one session, an operator's `send` to that session drains them: the notice its run wrote has the run's word (`sent`, and `sent?` where the run could not confirm its write; `woken`, or `woken?`, where the send woke the session), and the one it skipped has `recorded`.
- **A grouped send that fails** (T2). With a stale notice of the board's ahead of a frame whose write fails before anything is written: the skipped notice is settled with the receipt `recorded`, and the failed frame stays owed with none.
- **A thread's end keeps a push that was made.** A notice whose push was noted, or whose holder's receipt says it was admitted, and whose thread then ends before it is settled: its receipt is the push's word (`sent` for the admitted one), not the end's.
- **A session MAWS runs** (T12): for a process recorded `gate`, the receipt is written by the pass that settles after the admission, its time the holder's `admitted.at`, with the test's clock moved between the admission and that pass.
- **After the settlement, never before** (T3). With the settlement's own write made to fail after a notice was judged `recorded`: no receipt is written and the notice is still owed; the older module's pass then pushes it, and a reader here says `unknown`, never not delivered.
- **Only the board's notices.** A session's own `say` to another, an `@all`, a `say --notice` of another program and a channel's pass, each settled, leave no receipts file where there was none, change none that was there, and read and write no file they did not before.
- **Never in the way.** With the receipt's own write made to fail (a seam at that write alone: the delivery record's directory is the same one, so no permission can fail the one and spare the other), a notice's delivery settles as it does without the failure: the same outcome answered, the same record written, the frame pushed once. The same with the log's write made to fail as well. With the file holding something that is no JSON, or JSON of another shape, the next receipt replaces it and the delivery settles.
- The file holds at most `RECEIPTS_MAX` notices: the 513th drops the oldest by time.
- **The sending's event.** `board_notice` answers two values as before, to `write_ended_line` and to the archived probes' doubles. A notice sminos answers `sent` or `owed` records `event` with the appended event's writer and sequence, a stream's suffix kept; one whose event had no sequence records none; a `none` sending and a `tell` record none. The record is otherwise byte for byte what it was.
- **The rule, row by row**: `delivery_of` over an outcome for each row of §53's table, the receipt's time given for a receipt and the sending's for a sending's own push; a receipt wins over the sending's answer where both stand (an answer `owed`, a receipt `sent`).
- **Owed, then delivered, with nothing written to the store.** As `T/test_tasks_telling.py`'s case of a push delayed to the daemon does it: the sender's own first pass is stood in to give no outcome (holding the delivery lock would only block the sender, which takes it with no deadline), so the notice is answered `owed` and reads `owed`; the stand-in taken away and the real daemon's pass run against the live receiving peer, it reads `delivered` with the receipt's time; and `tasks/state.json` after that pass is byte for byte what it was before it, its `seq` among it.
- **A reader takes no lock.** With the session's delivery lock and the store's lock both held by the test, `sminos task show --json`, run as a child process under a bound of its own, answers.
- **What the record proves is believed first** (T4): a notice an older module settled at its session's retirement, the session's row since gone, reads `unknown`, as C.e says; a notice revoked while an earlier event still holds the prefix down, with no receipt (an older module made the mark), reads `unknown` before that gap closes and after.
- **Owed only where this machine can judge** (T4): a session of this machine with no delivery record yet reads `owed`; a session whose row is of another machine, a project this machine does not know, and a delivery record that is no JSON or whose numbers do not read each read null, and `show` prints the sending's answer as today; what is asked is the sending's own project and session, with the task's target since moved to a successor.
- A receipts file that does not read is no receipt, and no reader fails.
- `sminos task show` prints each of §53's lines; every reader prints the delivery version and `delivery` on every outcome, null where the table says; `waiting`'s rows are what they were.
- **An older sminos** (C.e). The older module's (T10) `show` and `list --json`, over a store this branch wrote whose sendings name events, print with no failure. A notice this branch sent `owed` and the older module's delivery pass then settled reads `unknown` here, and `show` prints "no longer owed; what became of it was not kept".
- **Nothing else moved** (C.f): for a done, a decline, a comment, a deferral, another session's done and reopen, the notice's text, what `told_of` gives, the verdict and the store after the act are what they are on `main`, but for `event` on a sent notice's record.
- The generator's `--check` holds the committed set, and the contract's test holds the commands to it.

**Gate.** `ci-gate` on the head, green, before the merge. **Review:** high (Verification).

### M2 — MAWS: the pin, the model, the line under an act; the pictures, the owner's look; the acceptance

**At its end.** On the page and in the app, the line under an act in a card's history says "Delivered to ‹who› at ‹time›" once sminos has pushed the notice, within the surface's reading interval and with no press; it says that the asker was woken, that the notice is waiting, or that it was not delivered, as §53's states give them. Over an older sminos, and through a daemon of before this child, the line is what it was. The owner has seen two pictures of it.

**Touches.** `test/fixtures/task-board/` where the pin moves (T11); `src/shared/task-board/model.ts`, `pin.test.ts` and their tests; `R/task-board/words.ts`, `copy.ts` and their tests; `test/support/fake-sminos-board.mjs` and its test; `src/shared/ipc/wire.ts` (the minor and its history's words) and the generated `wire-manifest.json`; `apps/sheet-page/e2e/board-drawn.spec.ts` and `e2e/lane-a.spec.ts` (one case and the pictures each); the page's rig and the app's, each gaining one step in its dry mode; this document's Progress and Outcomes.

**Interfaces.** Exposes §54. Consumes §53 through the pin.

**Decisions.** T9, T11; K68 to K72. The pictures are two, of each surface: one card's history whose acts' lines read K68, K69 and "Shown to ‹who› at its start", and one whose lines read K70, K71 and K72, so that the owner sees every new line. They are kept outside both repositories and handed to the composite's writer, who asks the owner, with any look then pending; what the owner asks changed is changed in `copy.ts` and the pictures taken again. The rigs' step needs no model and runs against the plugin installed from this repository's `main` at M1's merge commit or later.

**Does not touch.** The service, the hosts, the stores, the page server, the acts of a card. `historyOf` and what stands above the line. The waker.

**Proves.** C.g and A18. In `words.ts`'s tests: `sentLine` for an outcome of each state of `delivery`, with a start that showed the act and without; for a `tell`'s record; for a due sending; and for every case with no `delivery`, the string it gives on master. In `model.ts`'s tests: an outcome whose `delivery` is malformed parses with it absent, and the board is read. In the browser suite over the stand-in, and in `e2e:lane-a` for the app:

- A card whose act's outcome reads `owed` draws K70; the receipts' file then names it `delivered` and nothing else changes: within the surface's reading interval the line draws K68 with the time, with no press and no request but the surface's own reads.
- An outcome of each other state draws its line; one `not-delivered` whose act a start has shown draws "Shown to ‹who› at its start".
- With the stand-in playing the version before the delivery version, every line is what master draws for the same store.
- **A daemon of before this child**: reads that carry the delivery version's `set` and outcomes with no `delivery`, as such a daemon hands them on, draw on the page and in the app what master draws (in each store's unit tests, as B7's M5 carried the same case).

On the Mac runner, in each rig's dry mode, after its B8 steps. A notice reads delivered only where something took its frame, and the page's rig's stood-in asker is a sleeping process with a session record and no inbox (`startStandIn`, `test/support/board-live-run.ts`). So the page's rig gives that asker a peer that accepts one frame at the session's inbox, and the app's rig uses the app session it already holds against its scripted relay, waiting for the admission where the session is gated. If the installed sminos cannot be brought to push to either, the executor stops and reports to the composite's writer before a rig is written around the gap. Then, in each: a comment is pressed on a task of that asker's; once the sending's own step has been written (the outcome's `send` is `sent`), the rig reads the store's `seq`; `sminos task show <id> --json` gives the comment's outcome a `delivery` of `delivered` with a time, `sminos task show <id>` prints that time, the card's line under the comment reads "Delivered to" the asker with the same time, and the store's `seq` is the one read.

**A18 is not closed by this milestone alone.** Its `woken` sentence is the composite's A4, run live with a model at the recomposition: there, after A4's done, `sminos task show t1 --json` gives the done's outcome a `delivery` of `woken` whose time is the receipt's, the card's line says the asker was woken for it at that time, and the store's `seq` is what the sending's step left. Until that run A18 stands open in the composite, and this document's M2 proves C.g and A18's other sentences.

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

(2026-12-07, when M2 landed as MAWS `4d82648fd`.)

**What the board now says of a notice.** Under an act, the board says what became of its notice: delivered, with the time; the asker woken for it; waiting; not delivered and read at the next start; or no longer waiting, with nothing recorded. `sminos task show` prints the same. The line moves on its own, within a surface's reading interval. The owner's word, "delivered", stands, and the owner kept the rest of the wording as photographed.

**What "delivered" rests on.** It is sminos's push and no reading. A receipt is written in sminos's own file beside the delivery record, after the settlement and never in its way. Where there is no receipt, the sending's own answer stands. The store never moves for a delivery. Both live rigs proved that last point on the mini once their check stood where only the delivery had happened.

**What remains.**
- A18's `woken` sentence is seen live at the composite's A4, at the recomposition.
- The hub's copy of a delivery waits on the hosted store's read noticing a changed print, since a delivery moves no `seq` (For the composite's writer, 4).
- One review finding was recorded and not fixed (M1's PR): a reader's `member_row` failure is not memoized.

**What was learned.**
- **Settling a message.** Wherever a delivery writes evidence, the evidence it depends on must be read before the settlement publishes; the holder sweep takes no delivery lock. M1's first task review caught this.
- **Rig premises.** A rig asserting "nothing wrote" has to account for the reads that write. Text `show` from a terminal writes a `seen`, and B10's M1 report had said so. The executor had read that report, but its rig still put the text `show` before the check, so the miss was a premise carried into a check rather than unknown information.
- **Version collisions.** sminos's version number collided twice with concurrent `main` bumps. Merging `main` before the gate became routine.

## For the composite's writer

Each entry is a sentence of the composite this child's work makes false or incomplete, with the replacement proposed.

1. **X1, B10's version.** Proposed, when M1 merges: the pull request, the sminos version, the set's number as it fell and its digest, in X1 and in the Tracking Map's row for B1's set.
2. **B10's Status and the Tracking Map's row**, at each landing.
3. **D8, K68 to K72's words.** The owner saw them in M2's pictures (board task t72, 2026-12-07) and marked the look done with no change. Proposed: D8 records K68 to K72 as kept, word for word as §K's table gives them.
4. **For the hosted store's document** (B4; the same writer). The hub's copy of a task holds each outcome's `delivery` as its machine's reader last printed it. A delivery moves no `seq`, so a machine that sends a task only when its `seq` moves shows the hub "owed" until something else changes the task; whether H3's read notices a changed print, or the store engine's slow pass bounds it, is that document's to say.
5. **For B9's document.** Its M1 and this child's edit the readers and the generator; whichever merges second rebases on the other's set and takes the next number (T10).

**Decisions a reviewer is likely to raise, each with its reason here so it is not raised twice.**

- *Why the delivery does not write the outcome* (the composite's "Since the approval"): the store's lock would then stand under every delivery pass of every message on the machine.
- *Why the receipt is not a member of the delivery record* (T3): every sminos rebuilds that record's entries from the fields it knows, and an older one would drop it.
- *Why no transcript is searched* (the composite's "Since the approval"): a scan at every read of the board, for a notice an older sminos delivered, which a restart of the daemon on the new code ends.
- *Why the receipt is written after the settlement* (T3): a receipt that outlives a failed settlement says not delivered of a notice that is then pushed; one lost after a settlement says only that what became of it was not kept.
- *Why `sent?` reads delivered* (T5): it is a push sminos made and could not confirm; `show` prints the word beside it.
