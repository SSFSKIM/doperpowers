# Task Board, B6 — times, reopen, finding a task, and the notice's words: execution (2026-12-01)

> **Composite:** `docs/doperpowers/specs/2026-11-27-task-board-design.md`, child **B6**. **Parent pin:** `849e4637b` (the composite with R19 and R20 ruled, B6's section written and its two reviews folded). The child's section in the composite ("### B6: …") is its spec; D1, D3, D4, D5, D8 and D9 are its design, D4's one door and D5's form binding; X1, X2, X3, X6 and X8 are the contracts it changes in place. This document carries the constraints, the decisions the composite left to this child, the interfaces and the milestones, and nothing of the design.
>
> **Written against:** this repository's `main` at `cd2e06ab0` (sminos 1.71.0, the published set at version 5). MAWS `master` at `5fc131cb7`, where B2 and B3 are landed whole (MAWS #918, #925, #924, #935) and whose code was read; its facts below are as read there.
>
> **Read before M1:** the composite whole; B1's execution document `docs/doperpowers/plans/2026-11-27-task-board-b1.md`, "The store's steps" and §1, §3 and §5; `sminos/types/tasks/README.md`; `sminos/tests/tasks-contract.gen.py`'s head. **Before M2**, in MAWS: B2's execution document `docs/doperpowers/plans/2026-11-28-task-board-b2-local-page.md` (its Constraints, P10 to P13, P21, "The look", §7, §8, §12 to §14) and B3's `docs/doperpowers/plans/2026-11-29-task-board-b3-maws-app.md` (its Constraints, §16 to §18); `src/shared/ipc/wire.ts`'s head, the wire's rule.

After this child the owner works the board as a list they can search and order, and takes back a closing. Each row says when its task was created and, once it has changed, when it last changed; the card's head gives both as full dates and times. One toolbar row over the list searches it and filters it by project, priority and tag, and sorts it; the app and the local page each remember the filters and the sort chosen on them. A closed task's card, whether the task was done, declined or withdrawn, has a Reopen with an optional reason: the task is back under Open at once, and its asker is told nothing. And when the owner completes, declines or comments on a task, the notice its asker receives carries the owner's own words, so the session can act on them without a command.

Nothing in use today breaks on the way. The first milestone is sminos's and ships alone; a MAWS that has not caught up reads the newer sminos as it reads today's, and the new MAWS over an older sminos draws the board as before this child, with no Reopen and no last-changed time.

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-01) This document written against the composite at `a1addec47`, this repository's `main` at `cd2e06ab0` and MAWS `master` at `5fc131cb7`, and self-reviewed.
- [x] (2026-12-01) The document's two independent reviews, of its design and of its milestones' buildability, each asking for changes: fourteen findings, thirteen taken and one moot (the last section). The notice carries the human's words and not the task's title, the title put to the owner again; with it went the paid run the first draft set. An outcome carries its form, so no note written before this child is published by a later sending. A surface reads the door's version on the connection it would act on, and never from a field's presence. An unanswered act on a closed card comes before its Reopen. M6 runs the app as well as the page against the installed plugin, and A4's notice is witnessed with a real stopped asker. The page's holder accepted the page's stored view, on conditions (W17).
- [x] (2026-12-01, about 15:30Z) The owner's answer on the task's title in the notice (W8): "Your words only (Recommended)". The form is the words alone, as written.
- [x] (2026-12-01 17:40Z) M1 — sminos: the times, the human's reopen, the readers, the notice's form; the set at version 6. #698, merged as `d1ec9a105`, sminos 1.72.0; the set at version 6, 44 cases, digest `9cbf64870061c1c861455aba2790dfc24d40c2bd87fe6ce37d3ba0267c9326e7` (confirmed on the merge commit). Task review: four fixes; branch review at medium: one (the words through the peer envelope); both re-reviewed clean.
- [x] (2026-12-01 17:46Z) A4's notice witnessed in a real stopped asker on the released plugin (M1's Gate), sminos 1.72.0 installed: Outcomes, "A4's witness".
- [x] (2026-12-01 20:30Z) M2 — MAWS: the pin at version 6, the model, the reopen through the service, the wire's minor. `task-board-b6` at `42ea0eb8a`, the wire's minor 72 on the branch; hosted gates green; on the mini `e2e:lane-a`, `e2e:supervisor-daemon` and `e2e:cross-build` (against a peer at 71) green on `01b3b89fe`, before a fix to the rigs' notice reader alone. Task review: two fixes and one renamed test, re-reviewed clean.
- [x] (2026-12-01 22:30Z) M3 — MAWS: one rule for a card. `task-board-b6` at `711a6c652`, hosted gates green. Task review: the stores' signatures restored and `forget()` made whole, re-reviewed clean; the mini's `e2e:lane-a` is taken on B6a's landing head.
- [x] (2026-12-02) Landing B6a (M2, M3). MAWS #950, `task-board-b6a` at `f29d0289a`, merged into master as `ed0b7a8a8`; master's wire minor is 72. The branch review at medium went three rounds, all on test support and the rigs; its last finding, that the page rig's step 9 no longer has the woken session run `task show`, dismissed as a deliberate narrowing (M2's Decisions), the dispatching session concurring.
- [x] (2026-12-02 03:40Z) M4 — MAWS: the times on the row and the card, and the toolbar. `task-board-b6` at `2c3eb5df5`, merged with master (B6a) as `c8e0db7bd`; hosted gates green; the mini's `e2e:lane-a` green on `c8e0db7bd` (44). Task review: four fixes (a denied storage getter, K25 over an empty tab, the app's cases, the page's stored-value case), re-reviewed clean.
- [x] (2026-12-02 06:00Z) M5 — MAWS: Reopen on the closed card. `task-board-b6` at `a5172abeb`; hosted gates green; the mini's `e2e:lane-a` green (47). Task review: a pending reopen's "Send again" made to stand alone, a lane-a case restored, the two seconds measured on the move to Open; the desktop's generation race narrowed in W19; re-reviewed clean. The page's holder accepted the one line of `App.tsx`.
- [x] (2026-12-03) M6 — MAWS: the pictures, the owner's look, the real door; the acceptance. Both rigs' dry runs and `e2e:lane-a` were green on the Mac runner, every reopen drawn under Open within the literal two seconds. The owner looked at the pictures and answered "Looks right" on 2026-12-03. Task review: two rounds, re-reviewed clean.
- [x] (2026-12-03) Landing B6b (M4 to M6). MAWS #976, `task-board-b6` at `fb7f93cb6`, merged into master as `a8091019d`. The branch review at medium found one P1 and two P2s, all fixed. Its re-review left two P2s, recorded in the PR. The landing's runs found one tab defect, fixed and reviewed (M6, "Found at the landing's runs").

## Words this document adds

The composite's Terms, B1's words (the store's steps, due, shown, the tasks' module), B2's (the board's service, the snapshot, the stamp, the stand-in, the look, the holder) and B3's keep their meaning here. Added:

- **Changed**: a task is changed by a step that moves its `updatedAt` (W1). Opening a card changes nothing.
- **The view**: one tab's filters and sort, with the search typed over them. **The head**: the list's toolbar row.
- **An older sminos**: one whose readers give no `set`, or one under 6.
- **A form**: a notice's text as the set's grammar fixes it. **The first form** is `[tasks v1]`, B1's; **the second** is `[tasks v2]`, this child's (§24). An outcome's `form` says which its notice takes.
- **CI-opt**: the MAWS session that runs the Mac mini's gate by hand. **The architect**: MAWS's master-landing-architect, the session that merges into MAWS's master.

Interface sections are §23 to §28, on from B3's §16 to §22, so a number names one place across the unit's documents. Decisions are W1 to W21 (the composite's are R, D, X and U; B2's are P and K; B3's Q and N). The look's settlements go on from B2's K1 to K18 as K19 to K28, since they are settlements of the same components. `S/` is `sminos/skills/sminos/scripts/`, `T/` is `sminos/tests/`, and in MAWS `R/` is `src/renderer/src/`.

## Verification

- This document: one independent read of its design and one of its milestones' buildability by `doperpowers:adversarial-reviewer`, routed by the composite's writer; both ran on 2026-12-01 and are folded (Progress). It is reviewed no further: the milestones' task reviews take it from here.
- Each milestone: the task review of doperpowers:subagent-driven-execution at its boundary. M1 (the set every later milestone pins) and M2 (the model M3 to M5 read) are reviewed before anything consumes them.
- The branches, through doperpowers:review-code: M1's pull request at **medium**; landing B6a at **medium**; landing B6b at **medium**. The reason is the composite's: nothing here decides whether or to whom anything is sent, wakes a session, or starts a process. Two things raise a rung to **high**: a diff that touches the sending in `S/sminos_tasks.py` beyond the one composer (`send`, `_notice`'s table, `told_of`), and a diff that touches anything under `src/mawsd/sheet-page/` (B2's rule for its own landings: the page server is a door into every session on the machine). A file of the page's holder that a landing touches, there or under `apps/sheet-page/`, the holder reads before it is handed over.
- A4's notice: witnessed once in a real stopped asker's first message, on the installed plugin, after M1 is released (M1's Gate). No gate calls a model.
- The look: the owner's eye, on pictures of the built board at M6. No review by an agent stands in for it.

## How it lands

Three pull requests.

| landing | where | holds | waits on | what a user has after it |
|---|---|---|---|---|
| M1 | this repository, a worktree's branch from `main` | M1 | nothing | from a terminal: `sminos task reopen`, the times in `sminos task show`, and the notice in its new form for every asker, whatever MAWS is installed |
| B6a | MAWS, branch `task-board-b6` | M2, M3 | M1 merged and released: the pin is cut from its merge commit, which carries the plugin's new version | nothing new on screen: the board reads a sminos of either side of version 6, and its two stores share one rule |
| B6b | MAWS, the same branch | M4, M5, M6 | B6a; the owner's look at the pictures | the toolbar, the times, Reopen |

In this repository: the pull request raises the sminos plugin's version (`scripts/bump-version.sh --plugin sminos <new-version>`, checked with `--since origin/main --plugin sminos`); merged to `main` under that version, it is released, since the marketplace installs by version; `ci-gate` is green on its head, its body ends with the session line, and it merges when its review is clean. In MAWS, each landing follows B2's steps: its gates green on its head; its branch review clean; one line to the architect, `Ready to merge: #<pr>, task-board-b6 at <sha>, holding master <sha>. Runs green: …`, each run named with its id and the wire's minor the branch holds; the architect merges and this branch merges nothing itself. Where master moved under the branch, the branch takes master and the gates run again. B6a's pull request is opened from `task-board-b6a`, a branch cut at its landing head and changed only by B6a's own fixes, so that M4 goes on on `task-board-b6` while B6a waits on its gates and its merge; `task-board-b6` takes `task-board-b6a`'s fixes by merge. The collisions known: the wire's minor (W13) and `src/shared/ipc/schema/layout.ts` (one key, W17).

## Constraints on every milestone

**Binding inheritance** (the composite).

- **One door** (D4, X2). A reopen is a line handed to `sminos task act`. No surface computes its verdict, and nothing in MAWS opens `tasks/state.json`.
- **The notice's form** (D5, X6) is the set's grammar's, composed by one function. MAWS writes no text to any session and parses none.
- **A reopen tells nobody** (R19): no outcome, no notice, no start line, nothing made due.
- **The store's rules** stand as B1's document states them: the lock is a leaf, only the command writes, a writer keeps every field it does not know, and the store's own `version` stays 1.
- **The published set** is written by its generator by hand from this document's shapes, never by the commands (`T/tasks-contract.gen.py`'s own rule); MAWS pins it by digest from its merge commit and never edits the copy.

**This repository's rules** (M1): Python 3.9 and the standard library only; a whole value checked with `fullmatch`; nothing of the question sheet's touched; the repository is public, so no host name, address, account, path under a home, secret or session id in code, tests, fixtures, documents or commit messages; version bumps by `scripts/bump-version.sh` in the same commit as the change; gates through `ci-gate` on the committed head, never run on a developer's machine.

**MAWS's rules** (M2 to M6).

- **Nothing of MAWS is built or run on the owner's MacBook**, not a focused test file either.
- **The gates.** Class 1a (`static,unit,probes`) and the two browser groups that drive no Electron (`e2e:sheet-page`, `e2e:desk-web`) run on hosted Linux: `scripts/ci-gate.sh "$PWD" --class1a linux --gates …`. An Electron group (`e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`) runs on the Mac mini through CI-opt's manual gate: the executor asks CI-opt for the groups on a committed head and records the run it is answered with. A red Electron group is taken to CI-opt before anything is changed for it (MAWS #891). A known order flake (`artifact-tools.test.ts`, a tie of two creation times) reads red on some hosted unit runs and is in MAWS's tracker.
- **Landing goes through the architect**, by "How it lands".
- **Another session's live work is not touched**: `src/renderer/src/sheet/`, `src/services/sheet/`, `src/shared/sheet/`, `src/endpoint/`, `src/engine-host/`, `src/services/sessions/`. B6 imports from the first three as they stand. It needs no new wire command, so `src/endpoint/` gains no row (W12).
- **The sheet page's server and page are their holder's** (`src/mawsd/sheet-page/`, `apps/sheet-page/`). `apps/sheet-page/src/board/` and the board's own specs and rig under `apps/sheet-page/e2e/` (`board.spec.ts`, `board-drawn.spec.ts`, `board.ts`, `board-live.rig.ts`, `board-live.ts`) are B2's and are B6's to change. Any other file there is a sentence to the holder before code depends on it. The holder has answered the two that were foreseen (2026-12-01): the page's stored view is accepted on conditions (W17), and the page's pictures are taken in B2's `board-drawn.spec.ts`. A third, met in M5, was answered on 2026-12-02: one line of `apps/sheet-page/src/App.tsx` hands the page's board host `takesReopen` from the board's own store, which the holder accepted as it is ("Keeping the sent-line tracking in one place is the right call over a wrapper in BoardView").
- **Both repositories are public**: the rule above binds MAWS's files, fixtures, commit messages and pull requests too. Pictures of the built board are kept outside both.
- Light theme is the default and components use tokens only; copy lives in `copy.ts` under the word cut's rules; dates and ages are written by `@shared/app/date-format`; `R/task-board/**` imports what B2's ESLint block allows and nothing of the app.

**Facts of the code**, each read at the pins above.

- **Where a time is today** (`S/sminos_tasks.py`). A task has `createdAt`; a comment, an outcome and a closing each have `at`. A revise writes `revision` and `agentSeq` and no time. `cmd_reopen` (the asker's) nulls `closed`: a done's or a decline's text survives in its outcome, and a withdrawal's reason, which lives only in `closed`, would not.
- **The door refuses a line whose `act` it does not know** with exit 2 for the whole call, nothing applied (`check_line`, `read_lines`). `LINE_FIELDS` is the closed list of each act's fields.
- **The notice has one composer**, `notice_text(clause, kind, task_id, agent)` at the pin (since M1, `notice_text(clause, task_id, outcome, agent=None)`), called by `_notice` for the log's event and by `send` for the bridge's message to a running subagent; a `tell` (MAWS's waker) reaches it through the same sending. Outside the module it is called by `T/test_tasks_contract.py` and by B5's harness, `tests/output-styles/task_board.py`. The start line (`start_line`) and the ended line (`ended_line`) are composed apart from it.
- **A sending can be resolved long after its act, and by another sminos.** Any call of the door first resolves every sending due for more than a minute (`resolve_due`), and the daemon's hourly duty does the same; a `tell` reopens the sending of an outcome of any age. Several plugin versions run on one machine at once.
- **`examples/rejected.json` holds lines the schema takes and the door refuses** (a fraction, a lone surrogate); `T/test_tasks_contract.py` asserts both halves for each. A line the schema itself refuses has no place in the set today.
- **A reader hands on what the store holds.** `reader_task` starts from the stored task (`dict(t)`), so a sminos older than this child, reading a store a newer one wrote, prints that task's `updatedAt` and `reopens` as stored, with no `set`, and never moves the time itself.
- **The set's grammar publishes a pattern for the notice** (`sminos/types/tasks/grammar/texts.md`, "A reader recognizes one"), with examples beside it; four `tell-*` fixtures carry the text. The `v1` line is also written out in `T/test_tasks_telling.py`, `T/test_tasks_contract.py`, `T/mods/live-tasks-check.py` and `tests/output-styles/test-task-board-logic.py`.
- **A reader's envelope is closed in the set's schemas** (`list`, `show`: `additionalProperties: false`) and a reader's task is open, with its required fields listed. `retold` is the precedent for a field that is optional in the store and always present from a reader.
- **MAWS parses what it reads openly and what it sends exactly** (B2's §7): a field the model does not know is dropped; `BoardActLineSchema` is the closed set of lines a surface may send, and `readLine` takes a text only when it is the compact form of its own parse.
- **The wire's rule** (`src/shared/ipc/wire.ts`). A new optional property of an object, at any depth, is additive and takes `WIRE_MINOR`; a changed union member set, an added enum member included, is a break and takes a major. `diffSchema` walks a union's members by position and calls a changed count a break. `taskBoard.act` answers B2's `BoardActResultSchema`, whose `verdicts` are a union. `WIRE_MINOR` is 71 at the pin.
- **The rule a card is drawn by lives twice** (MAWS's `docs/tech-debt-tracker.md`, the row of 2026-11-29): `cardOf` and the serial reader in `R/stores/task-board.ts` copy `apps/sheet-page/src/board/store.ts`.
- **The list's tab and tag are the view's own state** (`useState` in `R/task-board/TaskBoard.tsx`); nothing of a view is kept today. `boardOrder` (`src/shared/task-board/order.ts`) is the one order; `closedOrder` (`R/task-board/words.ts`) the closed tab's.
- **Both hosts refuse a new line for a task that is not current** (B2's P21; `apps/sheet-page/src/board/host.ts`, `R/task-board-app/host.ts`), and `cardOf` never calls a task drawn from the closed list current.
- **A closed card can hold an unanswered act.** A Done whose answer was lost leaves its line pending, and the card, closed by then, offers "Send again" (`TaskCard.tsx`, the closed branch); `press` answers the pending line whatever act is asked of it (`memory.ts`).
- **The page keeps one value of no session's data in the browser today**: whether the outline is open, `maws.sheet.outline`. `forgetEverything` (`apps/sheet-page/src/credential.ts`) removes every key under `maws.sheet.` at the person's Unpair; `sweepMemory` touches only the memory's own kinds.
- **The app's layout keys are a closed list** (`LayoutKeySchema`, `src/shared/ipc/schema/layout.ts`), each with a schema of its own; `layout.*` is main to renderer and outside the wire's manifest.
- **The notice's old line is written out in two live rigs**: `apps/sheet-page/e2e/board-live.rig.ts` (B2's page rig), and `doneNotice(id)` in `test/support/board-app-live.ts`, which B3's app rig `e2e/board-live.rig.ts` looks for both in decoded message text and inside serialized rows; `test/support/board-live.test.ts` and `board-app-live.test.ts` hold it in examples. Both rigs have a dry mode that runs their model-free steps on the Mac runner (the gate groups `e2e:board-live` and `e2e:board-app-live`); no other gate runs them.
- **The compact age** ("5m", "2h", "now" under a minute) is `dateFormats().age(elapsedMs)` in `@shared/app/date-format`; `formatAgo` writes "2m ago". `formatDateTime` writes a full date and time.

## Decisions settled at authoring

Each is a choice the composite left to this child. Shapes and constants are in §23 to §28.

**The store, the door, the notice** (M1).

- **W1 · One stored time, written by every step that changes a task.** `updatedAt` is set to the step's time by an assign (where it equals `createdAt`), a revise, a comment by anyone, a done, a decline, a withdrawal and a reopen by anyone. It is not set by a `seen`, a `shown`, a `tell`, a sending resolved, the ended line or a successor's pair: those record what the human looked at and whom the board told, and a sort by "Recently updated" that followed them would move a task up the list whenever its asker restarted. The field is optional in the store; a reader always gives it, as the later of the stored value and every time the task carries (`createdAt`, each comment's, each outcome's and each reopen's `at`, `closed.at`). So a task written before this child, and one an older sminos has changed since, read right, but for an older sminos's revise, which leaves no time (the composite's D9). The alternative, a time stored at a revise alone and the rest derived always, lost because "every change writes it" is the rule the next change to the store will keep without knowing this history.
- **W2 · The human's reopen is a line of the door that names a revision and makes no outcome.** §23 fixes the line, the order of its checks and its verdicts. It names the revision because a closed task's revision moves only by a reopen: `stale` then means exactly "reopened and closed again since this card was read", which the card can say. It writes no `wake`, there being nobody to wake. Applied, it leaves `agentSeq` and `seenSeq` alone, so the task does not read "Updated" for what the human did themself. Every verdict is kept by its key, `too-many-open` among them, as a `tell`'s refusals are: a retry is a new act under a new key.
- **W3 · The closing a reopen undid is kept in the reopen's own record** (`reopens[].was`). A done's and a decline's text is also in its outcome; a withdrawal's reason is nowhere else. One rule for the three is simpler than a special case for the withdrawal.
- **W4 · A reopen recalls nothing.** A sending due or sent for the closing stands and the asker's next start line still names the closing. sminos cannot take back a message, and a door that cancelled a due sending would add a second state machine to save a line the history already explains.
- **W5 · The asker's reopen is unchanged** but for writing `updatedAt`: of a done task, with a comment, recorded as that comment. It is not entered in `reopens`, which is the human's.
- **W6 · The command line gets the act, and `show` the times.** `sminos task reopen <id>[@revision] [--reason "…"] [--key UUID]` from a terminal that is no session is the door's line, as `sminos task comment` already is both. Inside a session the verb is the asker's, and `--comment` stays required there, now checked in the command since the parser can no longer require it for both; `--reason` or a revision in a session, and `--comment` outside one, are usage errors (exit 2). `sminos task show` prints one line of times and a history line for each reopen; `sminos task list` prints what it prints today.
- **W7 · The readers say which set they implement** (`set`, 6). A surface must know whether the door beside the reader takes a `reopen` before it offers one, since an older door refuses the whole call. Reading it from the presence of `updatedAt` was weighed: it is silent on an empty board and makes one field mean two things.
- **W8 · The notice's form is `[tasks v2]`: the human's words, and no title.** §24 fixes it. The label moves because the set publishes a pattern for `[tasks v1]` that the new text does not match. The words are one JSON string, cut at 1,500 code points, whole code points, with the cut said in the notice's closing sentence. The title is out, though R20's words ask for it, for the composite's reason (D5): what baseline 7 records is the engine's permission classifier, which no harness here runs, so the title could ship only unmeasured; the owner answered for the words alone (Progress). Should they put it back, the title is captured into the outcome in the act's own step and every sending, `tell` and fallback composes from that capture, never from the task as it stands later. With the words alone nothing is measured before the form ships: the words are the human's own, the rule that kept them out had no incident behind it, and its one cost, the log, the owner accepted.
- **W9 · An outcome carries the form its notice takes** (`form`, 2, written by the door in the act's step). The composer writes the new form only for an outcome so marked, and the first form, exactly as today, for any other. So a note written before this child, when it stayed on the machine, is never published: not by a sending left due across the upgrade, not by the daemon's hourly duty, not by a `tell` of an old outcome. It also keeps two sminos versions on one machine honest: an older door's outcome is told in the first form by a newer sender, and an older sender tells a newer door's outcome in the first form, which is less, never more. The set's grammar keeps both forms and a pattern for each. The start line, the ended line and what agents are told are not touched (the composite's D5, D2, X7).

**MAWS reading and writing** (M2, M3).

- **W10 · The pin moves to version 6 and the model reads either side of it.** `set`, `updatedAt` and `reopens` are optional where MAWS reads them. Nothing in MAWS derives a last-changed time, and none is taken from a field's presence: a task's `updatedAt` and `reopens` are read only from an answer that carries `set` at 6 or more (W18).
- **W11 · What a surface may send gains one line.** `BoardActLineSchema` takes a `reopen` (the task, the revision, a text of 0 to 10,000 code points); `readLine` and `lineText` follow, so the service hands the door the surface's own bytes as for any act (B2's P10).
- **W12 · The door's answer to a reopen rides an optional member beside the verdicts**, `reopened`, on `BoardActResult`'s answered branch. The wire calls a new member of the verdict union a break (the facts above), and a new optional property additive. The alternative weighed is a command of its own, `taskBoard.reopen`: it needs a row of another session's table under `src/endpoint/`, the eight places a wire command is registered and a second remote rule for B4, and gains nothing, since an older daemon refuses the line whole either way (`readLine`) and an older app never sends one.
- **W13 · The wire moves once, in M2, by its minor.** The optional properties (`set`, a task's `updatedAt` and `reopens`, the answer's `reopened`) are additive. On the branch the minor is one above master's and is renumbered at each merge of master; the hand-over line says which number the branch holds. If the manifest's test classes any part of M2's change as a break, the executor stops and reports before changing the shape.
- **W14 · One rule for a card, in the shared tree** (M3). `cardOf` and the serial reader move to `src/shared/task-board/reads.ts` and both stores call them. It is done before M4 and M5 change the stores, so each later change lands once. It changes no behaviour: both stores' existing tests pass with nothing edited but their imports, and that is its proof.

**The drawn board** (M4, M5).

- **W15 · The view is a pure function beside the board's order** (`src/shared/task-board/view.ts`), so both surfaces filter and sort alike and the rule is tested without a browser. The search is case-insensitive over the id, the title and the body; its text is cut into words at white space and a task matches when every word is found in one of the three. A filter takes one value. The project filter offers the names the rows draw (B2's P16), so a task whose project has no name is found only with the filter clear. The sort orders rows within each class on the Open tab and the whole list on the Closed tab; "Newest" and "Oldest" order by the id's number, which is the order of creation and needs no time.
- **W16 · The filters and the sort are the surface's to keep; the search is the component's own and is not kept.** A search left behind would hide tasks at the next opening with nothing chosen on screen to explain it.
- **W17 · Where each surface keeps its view.** The app: a layout key, `taskBoard.view`, holding the whole view. The page: one value in the browser's storage, `maws.sheet.board-view`, which the page's holder accepted (2026-12-01) as the second value of no session's data under the page's rule for what a browser keeps (the sheet page's T19), of the kind `maws.sheet.outline` is. The holder's conditions bind M4. It holds only the view's own choices and nothing the board sent: no task's text, title or id, and no project's or session's name a filter took from the board. So the page keeps each tab's sort and its class filter, and a project or a tag filter lasts for the tab's life, in the page's store. It is one key outside the memory's kinds (`draft.`, `seen.`, `header.`, `act.`, `send.`), so the memory's reconcile and its 30-day sweep never touch it. Its value is versioned, and a value that cannot be read is the default view, with no error. Unpair deletes it, with every key of the page's prefix; a refusal deletes nothing. B2's P11 stands as it is for drafts, acts and tasks.
- **W18 · Over an older sminos the board says less and offers less, and probes nothing.** What decides is the `set` of the read that supplied the task, never whether a field is there (the facts above: an older reader hands on a stored `updatedAt` it has not kept current). Under 6 or absent: no "updated" on a row, the card's head gives "Created" alone, "Recently updated" is not offered and a remembered one reads as the tab's default, no reopen is drawn in a history, no Reopen is offered, and a closed card is as B2 drew it (K14).
- **W19 · A Reopen is offered only where the door's version was read on the present connection, and after any unanswered act on the card.** The surface's host says whether a board read that carries `set` at 6 or more was started and applied in the connection's present generation (`takesReopen`, §28): a read kept from before a reconnect does not vouch for a door that may have been replaced by an older one meanwhile. The card itself need not be current (B2's P21): P21 guards a choice the card shows from a state that moves with no write, the asker's, a closed card shows none, and the door's revision check is the guard; holding a reopen to P21 would also need a closed task's own read to win over the closed list's in `cardOf`, an ordering nothing else wants. And where a closed card still holds an unanswered act of the person's, that act's "Send again" is the card's only action until a verdict settles it; Reopen is drawn then, and its press is a new line under a fresh key. Without this the press of Reopen would send the old Done again. A reopen is resent as the same bytes under the same key until it is answered (B2's P11). "The present connection" is the link as the surface has seen it: in the app, the renderer's observed generation. A daemon replaced between the renderer's check and main's forwarding is a race this child does not close, as no act's check closes it today; its cost is an older door refusing the call whole, nothing applied, and the line offered again.
- **W20 · Two landings in MAWS.** B6a draws nothing new and can land while the look is still to be seen; it also takes the refactor out of the diff the owner's pictures are of.
- **W21 · No model is needed to see this child work in MAWS.** Its last milestone runs the built page and the built app against the installed plugin on the Mac runner, each in its rig's dry mode, which spends nothing. The tasks are assigned from the rig's shell under a session id the rig has made a member of the scratch project, so that the project's log can be read for what a reopen did not write.

## The look

The new controls follow the board's look as B2's document settles it (K1 to K18): today's tokens, shapes and type, the app's menus and fields from `R/ui/`, nothing styled for the board alone.

**The owner's answers** (2026-12-01), verbatim, with what each option showed.

1. Reopen: "Any closed task; asker not told".
2. The list's head: "One toolbar row (Recommended)". The option's preview read:

       Open 4 · Closed 22
       [ search… ] Project ▾  Priority ▾  Tag ▾   Sort: Board order ▾
       (Board order · Recently updated · Newest · Oldest · Due date)

   with the rows keeping their class headings (BLOCKING, NEEDED…), a row's first line ending `updated 5m` and its second `created 2h · due Dec 3`. The option said the choices are remembered per surface.
3. Times: "Row and card (Recommended)": the row as in the preview, "updated" shown only when the task changed after it was created; the card's head with both as full dates and times.
4. Comment times: "actually never mind comment times are shown". Nothing is built for it.

**Settled.** Every string below that is not the preview's is this document's: it goes into `copy.ts` marked `own`, for the owner to see in the pictures.

| | what is settled | by | lands in |
|---|---|---|---|
| K19 | **The list's head is two lines**: the tabs as they are (K2), then one toolbar row: a search field, "Project", "Priority", "Tag", and at the row's end the sort, "Sort: Board order". **Changed by the owner's ruling of 2026-12-02**, after the pictures showed one row clipping at 340 px: in the list's 340 px column the toolbar is two rows, the search field alone at full width, then Project, Priority, Tag and the sort, each value cut with "…" where it does not fit and whole on hover, the row wrapping the sort to a line of its own when it is full; every control stays one press away, and K24's line stays below. Where the list stands alone at full width the one row stands if it reads well. A control shows its chosen value in its name's place. | the owner (answer 2; ruling of 2026-12-02) | M4, M6 |
| K20 | **The sorts.** Open: "Board order" (today's), "Recently updated", "Newest", "Oldest", "Due date". Closed: "Recently closed" (today's), "Newest", "Oldest". The class headings (K3) stand under every sort of the Open tab, each with the count of the rows under it. | the preview; the Closed tab's by this document | M4 |
| K21 | **Each filter's menu** opens with "All" and lists what the tab's rows show: the projects' names; "Blocking", "Needed", "Optional"; the tags. K17's chip in the head goes: a tag pressed on a card sets the Tag filter of the tab shown, and the tab stays (as built in M4: the filters are each tab's own). | the preview; this document | M4 |
| K22 | **A row's times.** The first line ends "updated 5m", only for a task that changed after it was created. Where the row reads "Updated" (K11), that badge carries the age, "Updated 5m", and no second word is drawn. The second line ends "created 2h · due Dec 3", the due date as K4 draws it. A closed row's second line ends "created 3d · closed 2h". The ages are the app's compact ones (`dateFormats().age`): "now" under a minute. | the owner (answer 3); the badge and the closed row by this document | M4 |
| K23 | **The card's head** gains one line under who asked: "Created Dec 1, 2026, 2:02 PM · Updated Dec 1, 2026, 3:10 PM". Both are always drawn, equal or not: only the row leaves "updated" out for an unchanged task. Over an older sminos the line is "Created" alone. | the owner (answer 3) | M4 |
| K24 | **What a view hides** is one line under the toolbar while the filters or the search hide open tasks: "2 of 4 shown"; where a hidden one is blocking, in the warning tone with the task mark, "1 blocking hidden"; then "Show all", which clears the filters and the search. The tab's count stays the count of all open tasks. As built in M4, the Closed tab draws the same line without its blocking part, so that a filter hides closed rows in silence on neither tab; and where nothing matches, K25's "Show all" is the only one on screen, K24's line keeping its counts and its blocking warning. | this document | M4 |
| K25 | **Nothing matches**: "No task matches." and "Show all", in the list's place, whenever a filter or the search leaves the tab no row, an empty tab included; an unfiltered empty tab keeps its ordinary empty line. | this document | M4 |
| K26 | **A closed card** (K14): under what became of the task, a one-line field, "Why you reopen it (optional)", and the button "Reopen", drawn as Comment is. The sentence under it is "It is kept for 30 days." for all three closings. Where the door's version is not known on the present connection, or is older, the card is K14's as built, with no field and no button. Where the card still holds an unanswered act, that act's "Send again" stands alone until it settles (W19). | the owner (answer 1) | M5 |
| K27 | **After a reopen** the card is the open card. Its history has "You reopened it" with its time and the reason, and before it, where the closing was a withdrawal, "Withdrawn by its session" with its time and reason. | this document | M5 |
| K28 | **What the door answered a Reopen.** `open`: K15's note at the list's head, "t9 was already reopened". `stale`: K12's note on the card, "The task changed before your Reopen arrived, so nothing was applied. Read it again, then choose Reopen." `too-many-open`: "The board holds its most open tasks. Close one, then reopen this." Not sent: as any act (P11). | this document | M5 |

**What the answers do not show.** How the toolbar's five controls fit 340 px (K19 gives the rule and the pictures show the result); the dark theme and keyboard focus, which tokens and the components' own outline carry; the head below 900 px, where the list stands alone at the board's full width.

## Interfaces and Dependencies

Paths are from each repository's root. A name given here is the name that must exist at the end of the milestone that makes it; where an executor finds a better shape, it reports it and the controller rewrites this section.

### §23 · The store, the door and the readers at the set's version 6 (M1)

    // tasks/state.json, a task. Both fields are optional in the store and kept by every writer.
    "updatedAt": "<time>",                                        // W1
    "reopens": [{ "seq": 15, "at": "<time>", "text": "",          // the human's reopens, oldest first; text is the reason, "" for none
                  "was": { "how": "done" | "declined" | "withdrawn", "seq": 13, "at": "<time>", "text": "…" } }]   // `closed` as it stood (W3)

    // an outcome the door makes from this version on (W9); optional in the store
    "form": 2,

    // the door's line (X2). No `wake`. `text` is 0 to 10,000 characters and holds no lone surrogate.
    {"v":1,"key":"<uuid>","act":"reopen","task":"t7","revision":2,"text":"the console still asks for a login"}

    // its verdicts, their keys in the door's order
    {"v":1,"key":"…","act":"reopen","verdict":"applied","task":"t7","revision":3,"state":"open"}
    {"v":1,"key":"…","act":"reopen","verdict":"open","task":"t7","revision":3,"state":"open"}
    {"v":1,"key":"…","act":"reopen","verdict":"stale","task":"t7","revision":3,"state":"done"}
    {"v":1,"key":"…","act":"reopen","verdict":"unknown","task":"t7"}
    {"v":1,"key":"…","act":"reopen","verdict":"refused","reason":"too-many-open"}
    {"v":1,"key":"…","act":"reopen","verdict":"refused","reason":"key-reused"}      // answers a key already kept; not kept itself

**The step, in its order**, after the key's own check (a kept key answers its first verdict; another line under it is `key-reused`):

| the task | verdict | what changes |
|---|---|---|
| not in the store | `unknown` | the verdict kept |
| open | `open`, with its revision and state | the verdict kept |
| closed, at another revision than the line's | `stale`, with its revision and state | the verdict kept |
| closed, at the line's revision, 500 tasks open | `refused`, `too-many-open` | the verdict kept |
| closed, at the line's revision | `applied`, with the new revision and `open` | `state` open; `closed` null; `revision` + 1; `reopens` gains its entry; `updatedAt`; the verdict kept. `agentSeq`, `seenSeq`, `acts` and `outcomes` are not touched, and nothing is left for the door to send |

A `done`, a `decline` and a `comment` on the reopened task are judged as on any open task, at its new revision.

    // the readers (X3): list, list --closed, list --all, show, waiting
    {"v":1,"set":6,"seq":31,"tasks":[ … ]}          // `set` beside `v` on every reader's answer
    a reader's task: "updatedAt" always (W1's rule), "reopens" always ([] where the store has none)
    a reader's outcome and a waiting row: "form" always (1 where the store has none)

    sminos task reopen <id>[@revision] [--reason "…"] [--key UUID]     # no session: the door's line; exit 0 applied, 3 otherwise (W6)
    sminos task reopen <id> --comment "…"                              # a session: the asker's, as today

    sminos task show t7, as text: under the line that names who asked,
        created 2026-12-01 14:02            and ", changed 2026-12-01 15:10" where the task changed after it was created
    and in its history, by seq:
        reopened  2026-12-01 15:10  "the console still asks for a login"       (the reason only where one was given)
        withdrawn  2026-12-01 14:40  "no longer needed"                         (from a reopen's `was`, for a withdrawal that was reopened)

In the tasks' module: `LINE_FIELDS` gains `reopen`; `SET = 6` is the one constant the readers print; the reader's rule for `updatedAt` is one function the readers and `show`'s text share. The published set (X1) at version 6: the schemas for the store, the line, the verdict and the readers; the examples, a reopened task and each reopen verdict among them; in `examples/rejected.json`, which stays what it is, a reopen whose revision is written `2.0` and one whose text holds a lone surrogate; a new `examples/invalid.json` for lines the schema itself refuses and the door with it (exit 2, nothing applied), each with the home it is sent to: a reopen with a `wake`, and one with no `revision`; every fixture's `after` carrying `updatedAt` where its step changed a task; new fixtures, one step each, for the proofs M1 names; the grammar (§24); the README's "Versions" and readings. The store's `version` stays 1.

**As built (M1, `f853b1cb7`).** The readers' rule for `updatedAt` is `changed_at`. In the set's schemas `set` is an integer of at least 6 and required on the `list`, `show` and `waiting` answers, so a later reader still validates. A reader gives `form` 1 to an outcome stored without one; on a waiting row `form` follows `retold`. `examples/invalid.json` is sent to `fixtures/done-current/after`, and the contract's test sends a valid `seen` before each of its lines to show the whole call refused. There is no `too-many-open` fixture (it would pin 500 tasks); that verdict is in `examples/verdicts.json` and proven in `T/test_tasks.py`, as is a call that mixes a reopen with other lines. Existing fixtures keep the `before` version 5 wrote, so a `before` is also a store from before this child; the new reopen fixtures start from version-6 stores. `examples/state.json` is a version-6 store with no reopened task; the reopen's store shape is in the fixtures' `after`s. So the door fixtures no longer chain byte for byte: where a step wrote a version-6 field, the next fixture's `before` is still the version-5 form of that `after` (`same-line-twice/before` is `done-current/after` without its `form` and `updatedAt`). A consumer that chains steps reads a step that writes nothing by its own `before` and `after` (MAWS's stand-in does, M2). Off a session, `reopen`'s positional is `id[@revision]` for both verbs, and `show` prints `created …, changed …` directly under the line that names who asked.

### §24 · The notice's forms (M1)

    notice-2  = "[tasks v2] The human " word ", " clause said tail          ; for an outcome whose `form` is 2
    word      = "marked " id " done"  /  "declined " id  /  "commented on " id
    clause    = "a task you assigned"
              / "a task assigned by the conversation this one replaced at a /clear"
              / "a task your subagent " agent " assigned"
    said      = "."                                  ; a done with no note
              / ": " words "."
    tail      = " The task whole: sminos task show " id
              / " Their words are cut here; the rest is in the task: sminos task show " id      ; where the words were cut
    words     = the outcome's text, its first 1,500 code points, as a JSON string; where it was cut, "…" (U+2026) is its last character

    notice-1  = the set's `[tasks v1]` forms, word for word as today                ; for every other outcome

    [tasks v2] The human marked t7 done, a task you assigned: "logged in with account B". The task whole: sminos task show t7
    [tasks v2] The human marked t5 done, a task you assigned. The task whole: sminos task show t5
    [tasks v2] The human declined t9, a task your subagent a1b2c3d4e5f60718 assigned: "that key is not mine to rotate". The task whole: sminos task show t9
    [tasks v2] The human commented on t4, a task assigned by the conversation this one replaced at a /clear: "which one, March or April?". The task whole: sminos task show t4
    [tasks v1] The human marked t3 done, a task you assigned. Read it: sminos task show t3

A JSON string here is Python's `json.dumps(text, ensure_ascii=False)` with DEL, the C1 controls, U+2028 and U+2029 written as `\u` escapes too, so that a notice is one line wherever it is shown and the quotation ends only where the composer ended it. Since M1's branch review, "<" and the fifteen angle lookalikes the peer envelope neutralizes (`_OPEN` in `S/sminos.py`) are written as `\u` escapes too, so that a note holding a closing-tag lookalike arrives as it was composed; the second form's reader pattern refuses them raw. `NOTICE_WORDS_MAX = 1500`. The one composer is `notice_text(clause, task_id, outcome, agent=None)`: the form is the outcome's (`form` 2, else the first), and the log's event, a `tell`'s sending and the bridge's message to a running subagent (which takes the asker's clause, as today) all call it. Which clause a notice takes is as the set's grammar gives it today. The grammar holds both forms: the first's pattern for a reader stays as it is, and the second's is written beside it by the generator's author, with the four `v2` examples above and one that is cut.

**As built (M1).** The cut keeps the quoted words at 1,500 code points with the "…": the first 1,499 and then U+2026, so 1,500 stay whole and 1,501 are cut. Escapes are written with lower-case hex. The second form is told only for an outcome whose `form` is exactly the integer 2; any other value, a newer door's 3 among them, takes the first (W9's "less, never more"). The second form's reader pattern is the one in `sminos/types/tasks/grammar/texts.md`: it captures the task's id as its one group and ties the tail's id to it, needs words for a decline and a comment, and takes the cut tail only after words that end in "…"; `grammar/texts.near-misses.json` holds texts neither pattern may read, and `texts.md` says what a reader still checks after decoding the words (at most 1,500 code points, exactly 1,500 where cut, no lone surrogate). In the verdict schema a reopen's `applied` and `open` carry `state` `open` and its `stale` a closed state. The grammar's notice examples gained `words` and `outcomeForm` beside their existing keys. Nothing on the way bounds the longest notice (`say_appends`, the log's append and the delivery impose no text bound; a test appends and delivers one of about 9,100 characters), so `NOTICE_WORDS_MAX` stays 1,500. B5's harness composes form 2 through `notice_text` and takes the note as a parameter.

### §25 · The model in MAWS at the set's version 6 (M2)

    test/fixtures/task-board/set/, PROVENANCE.md     the set at version 6, copied from M1's merge commit; the digest the pin's test recomputes

    src/shared/task-board/model.ts
      SET_REOPENS = 6                                the set's version from which the door takes a reopen and a task has `updatedAt`
      BoardTaskSchema                                + updatedAt?: Time
                                                     + reopens?: { seq, at, text (0 to 10,000), was: the closed object }[]
      BoardSnapshotSchema, BoardShownSchema, BoardWaitingSchema     + set?: integer from 1
      TaskRead, its answered branch with a task      + set?: number
      OutcomeSchema, a waiting row                   + form?: integer from 1
      BoardActLineSchema                             + strictObject({ v, key, task, act: 'reopen', revision, text: 0 to 10,000, well formed })
      BoardReopenVerdictSchema                       §23's verdicts: applied, open and stale with task, revision and state; unknown with task;
                                                     refused with reason 'too-many-open' | 'key-reused'
      BoardActResultSchema, its answered branch      + reopened?: BoardReopenVerdict[]            (W12)
    src/shared/task-board/lines.ts
      reopenLine({ key, task, revision, text })      lineText writes it in §23's order; readLine takes it

    src/services/task-board/service.ts
      act(lines)        a reopen's verdict is read under BoardReopenVerdictSchema and answered in `reopened`, every other in `verdicts`,
                        each list in its lines' order; `reopened` is absent where the call held no reopen
      board(), closed(), task()      pass the reader's `set` on

    test/support/fake-sminos-board.mjs
      prints `set`, `updatedAt` (W1's rule over the store it reads), `reopens` and an outcome's `form` as the pin's readers do; replays a
      staged `reopen-*` step as any door step. FAKE_SMINOS_BOARD_SET names a file that holds the set's version to play, read at
      each call, so a running daemon's test can move the door between 6 and 5 (no file: 6). At 5 it is an older sminos as it really reads:
      no `set`; a task's `updatedAt` and `reopens` handed on exactly as the store holds them, absent where it holds none; a `reopen` line exits 2

A verdict is matched to its line by its key in either list. A read that carries no `set` is read as under 6, whatever its tasks carry (W18). `readLine` refuses each line of the pin's `examples/rejected.json` and of its `examples/invalid.json`.

**As built (M2, MAWS `01b3b89fe`; the wire's minor 72 on the branch).** `setTakesReopen(set)` stands beside `SET_REOPENS` in `model.ts`, the one place that reads an absent or sub-6 `set` as an older sminos; every consumer asks it rather than comparing. The model keeps an older reader's `updatedAt` and `reopens` as printed, and the consumer decides by `set` (W18). A reopen's verdicts are a schema of their own; the service matches each verdict to its line by key and reads it under that line's schema, and a verdict of the wrong kind answers `failed`. `TaskRead` carries `set` only where the reader printed one. In the stand-in a staged step whose `before` equals its `after` writes nothing, and `stageStep` stages the `before` too (§23's note on chained fixtures); at version 5 it hands on a stored `form` and gives a waiting row none. Both rigs read the notice through one reader, `test/support/task-notice.ts`, which takes the `[tasks v2]` pattern from the pinned `texts.md` and matches the kind, the task and the words on decoded text: `holdsNotice` a line at a time in a wrapped message, `isNotice` over a project-log event's whole text, and a cut read only from the tail after the quotation (a real notice arrives on a line of its own inside the peer envelope, as A4's witness saw); `startContextProblems(asked, context, acts)` no longer takes a notice. The pin's `examples/list.json` holds three tasks now (t3 reopened from a withdrawal), so a suite that draws the whole list draws t3.

### §26 · One rule for a card (M3)

    src/shared/task-board/reads.ts
      ReadMark            { at: number; fresh: number | null }
      cardOf(reads, id)   → { task, seq, current } | null, over { live, board, closed, tasks, marks }: the rule both stores state today
                            (the later seq; of two at one seq the later started; `current` is that read's own; never for a task
                            drawn from the closed list)
      the serial reader   one read of a kind in flight and one queued; an answer applied only where no read of its kind started
                            later has been; whether a queued read may go is asked again when it would start

`apps/sheet-page/src/board/store.ts` and `R/stores/task-board.ts` call both and keep their own exports (`cardOf`, `chosenOf`, `wakesMawsOf`, the store's methods) with the same signatures. The row of 2026-11-29 in MAWS's `docs/tech-debt-tracker.md` is closed by this milestone.

**As built (M3, MAWS `711a6c652`).** `chosenOf` moved with `cardOf`, being a third copy built on it. Each store exports `cardOf` and `chosenOf` as typed aliases of the shared functions over its own state (`BoardState`, `TaskBoardState`), so their signatures stand and the rule is written once. The shared reader holds the connection's generation and the order reads start in, so the rule that marks a read fresh is in one place. `forget()` discards every outstanding answer and frees every kind's queue at once; the page calls it at a pairing reset and the app at its teardown, the one place the two readers differed, kept each store's own. An ordinary reconnect releases the queues without discarding old answers. The app's single task lane (B3's §18) stays the app's own: it is a designed mechanism rather than a drifted copy, and it starts and marks its reads through the shared reader. Both stores' test files are unedited. The tracker's row of 2026-11-29 is removed.

### §27 · The view (M4)

    src/shared/task-board/view.ts
      OPEN_SORTS   = ['board', 'updated', 'newest', 'oldest', 'due']
      CLOSED_SORTS = ['closed', 'newest', 'oldest']
      BoardFilters   { project: string | null; class: 'blocking' | 'needed' | 'optional' | null; tag: string | null }   // project: the name a row draws
      BoardView      { open: { filters: BoardFilters; sort: OpenSort }; closed: { filters: BoardFilters; sort: ClosedSort } }
      DEFAULT_BOARD_VIEW                   no filter; open 'board'; closed 'closed'
      BoardViewSchema                      strict, { version: 1, open, closed }; readBoardView(value: unknown): BoardView, the default for anything else
      changedAt(task, set): string | null  its updatedAt where the read's `set` is SET_REOPENS or more and it is later than createdAt, else null (K22)
      pageKept(view), readPageView(value)  what the page stores of a view, { version: 1, open: { class, sort }, closed: { class, sort } }, and a
                                           view read back from it, its project and tag filters empty (W17)
      openRows(tasks, view.open, search, set)              → { groups: { class, rows }[]; shown: number; hidden: { open: number; blocking: number } }
      closedRows(tasks, view.closed, search)               → { rows; shown: number; hidden: number }
      optionsOf(tasks)                     → { projects: string[]; tags: string[] }, distinct and sorted, from the tab's tasks before any filter

| sort | orders by | ties |
|---|---|---|
| `board` | `boardOrder` as it is | |
| `updated` | `updatedAt`, latest first | the id's number, highest first |
| `newest`, `oldest` | the id's number | |
| `due` | the due date, earliest first, the undated last, in every class | the id's number |
| `closed` | `closedOrder` as it is | |

    R/task-board/TaskBoard.tsx       props gain `view: BoardView` and `onView(view: BoardView): void`; the search is its own state, as the tab is;
                                     `card(task)`'s answer gains `set?: number`, the `set` of the read the card is drawn from
    src/shared/task-board/reads.ts   cardOf's answer gains that read's `set`
    R/task-board/TaskList.tsx        the head (K19 to K21), the rows' times (K22), what a view hides (K24, K25)
    R/task-board/TaskCard.tsx        the head's line of times (K23)
    apps/sheet-page/src/board/view.ts            the page's kept view: BOARD_VIEW_KEY = 'maws.sheet.board-view', holding pageKept(view) and nothing else (W17);
                                                 the whole view, its project and tag filters with it, lives in the page's board store for the tab's life
    src/shared/ipc/schema/layout.ts              the layout key 'taskBoard.view', its value BoardViewSchema; the app's store reads and writes it

A view whose filter names a project or a tag no task of the tab has is kept as it is, in the app across launches and on the page for the tab's life: the list then reads K25 with "Show all". A kept `updated` sort over an older sminos reads as the tab's default and is not rewritten.

**As built (M4, MAWS `2c3eb5df5`, merged with master as `c8e0db7bd`).** `view.ts` also exports `openSortOf` (a kept `updated` sort reads as `board` under `set` below 6), `BOARD_CLASSES` and the ages' helpers `ageOf` and `fullOf`; `closedOrder` and `byNumber` moved to `src/shared/task-board/order.ts` (re-exported from `words.ts`, their behaviour unchanged) so the shared view can sort; "Recently updated" orders by `updatedAt ?? createdAt`. `TaskList` exports `withFilters`. One search serves both tabs; "Show all" clears it with the shown tab's filters and keeps the sort. A closed row ends "closed 2h" and never "updated", since a closing writes `updatedAt`. A kept filter that names something absent stays in its menu, checked, so "All" can clear it; a chosen control's accessible name is "Project: quayside". The toolbar's controls draw no chevron, so that at 340 px the search keeps about 64 px; a chosen value is truncated in the control's place. The page's store takes its storage as a dependency, resolved inside its error guard so a browser that denies storage reads the default view; it writes through `setView` and re-reads the kept view at `reset()`, so a view goes with its pairing. The app reads `taskBoard.view` when the board is first shown, not at connect, and writes it through `taskBoard.setView`. "A refused request deletes nothing" is tested by `mawsd sheet unpair <id>` from the command line. A store a version-5 sminos revised shows D9's limit: its revise left no time, so the task reads "Updated" with no age.

### §28 · Reopen on the card (M5)

    R/task-board/host.ts
      TaskBoardHost.takesReopen: boolean            W19: a board read carrying `set` at SET_REOPENS or more was started and applied in the present
                                                    generation of the connection a line would go out on; read when a card is drawn and at a press
    apps/sheet-page/src/board/host.ts, R/task-board-app/host.ts
                                                    each answers it from its store's reads and their marks; a reopen line goes out only while it is true,
                                                    a new one or one sent before (X2), and is not held to `current(task)`; a line sent before is
                                                    sent again as it was, under its key, once it is true again (since B6b's branch review)
    R/task-board/memory.ts
      press(memory, task, 'reopen', key, null)      on a task with no pending line: reopenLine with the task's revision and the note, no wake.
                                                    On a task with a line pending it answers that line, as it does for any act; the card does not offer
                                                    Reopen then (W19), so no press reaches here
      answered                                      a reopen's verdict is found in `reopened`. applied: the note and the pending line go.
                                                    open: the pending line goes and K15's list gains { task, state: 'open' }.
                                                    stale, unknown, a refusal: as a done's stale today, the note kept.
                                                    No verdict for the key, busy or failed: 'not-sent' under the same key (P11)
      BoardMemory.second                            its state gains 'open' (K28)
    R/task-board/TaskCard.tsx                       a closed card: where the memory holds a pending line, that line's "Send again" and nothing else (as built);
                                                    else, where its prop `canReopen` is true, the field and Reopen (K26); TaskAct gains 'reopen'
    R/task-board/TaskBoard.tsx                      hands the card `canReopen`: host.takesReopen
    R/task-board/words.ts                           historyOf gains the reopens and a reopened withdrawal's `was` (K27), for a card whose read's `set` allows (W18)

On a closed card with nothing pending the memory's note is the reason and its one pending slot the reopen's line. After an applied reopen the surface reads the task again (`onActed`), and the card is the open card once that read lands.

**As built (M5, MAWS `a5172abeb`).** `takesReopenOf(reads)` in `reads.ts` answers W19 from the last board read alone: a successful snapshot whose `set` is 6 or more, fresh in the present generation as the surface has seen it. Both stores answer `takesReopen` from it; the page's host is handed it in `apps/sheet-page/src/App.tsx` (one line, the holder's consent in Constraints). A host that refuses a new reopen answers it `failed` with its own string; P21's `current` does not apply to a reopen line. Both hosts find a reopen's verdict through `verdictFor`, in `reopened`. The field and Reopen are drawn only for a new act, with nothing pending and `canReopen` true; a pending act's "Send again" stands alone, a reopen's included, its reason kept in the memory, and a reopen's lead is the open card's ("The answer to what you sent was not received." where no verdict came, "Not sent." where one did). On an `open` verdict the reason stays in the field, as for every verdict but `applied`. The press pins the tab the card was chosen under. K26's sentence is drawn wherever Reopen is offered or a reopen is pending. The history draws reopens by the `set` of the card's own read. In the browser suite the withdrawn case types the pin's reason, since the stand-in takes only its step's own line, and the `stale` and `open` cases seed stores of their own; that a `stale` keeps the reason in the field is proven in the component test.

## The acceptance, by clause

The composite's acceptance for this child, a clause a sentence, with the milestone whose proof covers it.

| | clause | proven in |
|---|---|---|
| F.a | The store writes when a task last changed at every revise, comment, done, decline, withdrawal and reopen and at no `seen`, `shown` or `tell`; the readers give that time for every task, one written before this child among them | M1 |
| F.b | The door applies the human's `reopen` to a done, a declined and a withdrawn task, once by its key: open at the next revision, the closing and the reason in its history, no outcome, no notice, no start line; `open`, `stale` and `refused` as the composite's D4 gives them | M1 |
| F.c | `sminos task reopen` from a terminal that is no session is that act; inside a session it is the asker's verb as before | M1 |
| F.d | A notice for a done, a decline and a comment made by a door of version 6 reads as §24 gives it, for the asker, a successor, a subagent's thread and a running subagent; cut past 1,500 code points and said to be; an outcome made before version 6 is told in the first form, by a late sending and by a `tell`; the start line and the ended line unchanged; A4's notice seen in a real stopped asker's first message | M1 |
| F.e | On both surfaces a row shows when its task was created and, once changed, when it last changed, and the card's head both as full dates and times | M4, M6 |
| F.f | The toolbar's search, filters and sort do what the composite's D8 says on both tabs; each surface remembers what D8 says it keeps (W17); a list whose filters hide open tasks says how many and how many are blocking | M4, M6 |
| F.g | A closed card offers Reopen with an optional reason, only where the door's version was read on the present connection and once any unanswered act on the card has settled; what the door answered is drawn | M5, M6 |
| F.h | Over an older sminos both surfaces work as before this child, with no Reopen and no last-changed time, a store a newer sminos has written among the cases | M2, M4, M5 |
| F.i | The wire's change is additive | M2 |
| F.j | The owner has seen pictures of the built toolbar, rows, card head and Reopen before the last landing | M6 |
| A13 | the composite's Parent-Level Acceptance, on the page and on the app | M6 |
| A4's notice | the composite's A4, its notice in the new form | M1, after its release |

## Plan of Work

Six milestones in three landings. M1 is sminos's and waits on nothing. M2 pins what M1 published and carries it through MAWS's model, service and wire; M3 makes the two stores share their rule. M4 draws the times and the toolbar and M5 the Reopen, in that order, since they edit the same components. M6 is the look and the real door.

### M1 — sminos: the times, the human's reopen, the readers, the notice's form; the set at version 6

**At its end.** From a terminal that is no session, `sminos task reopen t7@2 --reason "…"` puts a closed task back on the board and prints the door's verdict; the same act arrives as a line of `sminos task act`. `sminos task show` says when a task was created and last changed and who reopened it. Every reader's JSON carries `set`, and every task its `updatedAt` and `reopens`. An asker told of a done, a decline or a comment reads the human's own words in the notice. `sminos/types/tasks/` is at version 6 with a new digest.

**Touches.** `S/sminos_tasks.py`; `S/sminos.py` (the usage text for `sminos task`); `S/CLAUDE.md` and `sminos/README.md` where they describe the board's verbs, the store's fields or the notice; `T/tasks-contract.gen.py` and the set it writes, `sminos/types/tasks/`; `T/test_tasks.py`, `T/test_tasks_telling.py`, `T/test_tasks_contract.py`, `T/task_standin.py` if the new fields reach it; `T/mods/live-tasks-check.py` (the forms it looks for); B5's harness where it composes or samples a notice (`tests/output-styles/task_board.py`, which calls `notice_text`, `task_board_session.py`, `test-task-board-logic.py`); the plugin's manifests through `scripts/bump-version.sh --plugin sminos <new-version>`.

**Interfaces.** Exposes §23 and §24: the set at version 6 is what M2 pins.

**Decisions.** W1 to W9. The set's fixtures are written by hand in the generator, as its head says, and the commands are then held to them. An existing fixture's `after` changes only by the `updatedAt` its step wrote and the `form` on an outcome its step made; a `tell-*` fixture whose outcome was made in its `before` keeps the first form's text, and one new fixture tells an outcome of form 2. `--comment` leaves the parser's `required` and is checked in the session's path, with today's message and exit. The human's `reopen` is made by `human_act`, as `done` is, so its key is printed on standard error before anything is applied. `history` and `show_text` print a reopen and a reopened withdrawal from `reopens`. B5's harness goes on telling its sessions in the form the board ships: it composes through `notice_text` with an outcome of form 2. A notice at its longest (1,500 code points of words, every one a character a JSON string escapes in six) is appended to a project's log and delivered: if `say_appends` or the delivery bounds a text below that, the executor stops and reports before lowering `NOTICE_WORDS_MAX`.

**Does not touch.** `told_of`, `_notice`'s table of when a notice is sent, `send`'s order, the start line, the ended line, the fork's sentence. The `task` plugin, its skill and its help (X7). The store's `version`. `keeps` (D7). The tasks' mod.

**Proves.** F.a to F.d. Behaviours its tests pin, one line each:

- Each changing step sets `updatedAt` to its own time; a `seen`, a `shown`, a `tell`, a sending resolved and a successor's pair leave it as it was.
- A reader gives a task with no stored `updatedAt` the latest time it carries; a task whose stored time is older than a comment an older writer added reads the comment's time.
- A reopen of a done, a declined and a withdrawn task: each of §23's fields after it, `was` equal to `closed` before it; `acts`, `agentSeq` and `seenSeq` equal before and after; the reader's `updated` unchanged.
- **What a reopen does not make**, over a task whose done is still waiting for an asker that is a member of a project: after the reopen the task's outcomes have the keys they had and no other; each outcome's `send`, `shown` and `retold` is what it was; the project's log holds no `tasks` notice, by writer and `seq`, that it did not hold; `waiting --json` still lists the done's outcome under its key. The proof is of keys and sending records, never of equal output: the start line's count of open tasks moves by one, as it should.
- A done whose sending was due when the task was reopened is still sent by the next call of the door, once, in its own form, and the reopen's own call sends nothing for the reopen.
- `open`, `stale`, `unknown` and `too-many-open` each change nothing but the kept verdict; the same line again answers the first verdict; another line under the key is `key-reused`.
- A door call that mixes a reopen with other lines answers each in order. Each line of `examples/invalid.json` refuses the whole call with exit 2 and fails the line's schema; each line of `examples/rejected.json`, the two reopens among them, passes the schema and is refused by the door, as the contract's test asserts for every line there.
- `sminos task reopen` with no session and with one: each path's exits and messages, `--reason` and `--comment` in the wrong one.
- Every reader prints `set` 6, on an empty board too, and `form` on every outcome.
- **The form follows the outcome** (W9). An outcome the door makes carries `form` 2 and is told in §24's second form, word for word, for the three kinds and the three clauses and for a done with no note. An outcome with no `form`, left `due` in a store from before this child, is resolved by the door's next call and by the hourly duty in the first form, byte for byte what today's composer writes, and its note is in no event of the log; the same for one a `tell` reopens. Words of 1,500 code points are uncut and of 1,501 cut with the other tail; words that hold a quotation mark, a backslash, a line break and U+2028 make one line whose quotation parses back to the original; the bridge's message to a subagent is the asker's clause in the outcome's form; the start line and the ended line are byte for byte what they were.
- The generator's `--check` holds the committed set, and the contract's test holds the commands to it, each grammar's pattern matching its own examples and not the other's.

**Gate.** `ci-gate` on the head, green, before the merge. **After the release, by hand, once** (as B1's own live check ran after its merge, since a background wake loads the installed plugin and never a `--plugin-dir`): on a Mac whose installed sminos is the released one and whose daemon serves the home in use, the steps B1's document quotes for the composite's A1, A3 and A4 ("The acceptance (M5)" in its Concrete Steps): a terminal session assigns a blocking task, the terminal is closed, `sminos task done t1 --note "logged in with account B"`. Seen and written into Outcomes: the woken session's first message is the second form with that note; `sminos chat --since <the run's start> --json` for the project holds exactly one new `tasks` notice, by writer and `seq`, and the note is in it; the start context names the act by its id alone. It is two short turns of a real model, and the composite's writer has the owner's leave for it as for B1's. A7's message to a running subagent is separate evidence: `T/mods/live-tasks-check.py`'s `subagent` case, which can load the worktree by flag because the subagent's session is already running. M1's box in Progress is ticked on the merge; this witness is its own line there. **Review:** medium (Verification).

### M2 — MAWS: the pin at version 6, the model, the reopen through the service, the wire's minor

**At its end.** MAWS holds the set at version 6 by its digest and reads a sminos of either side of it. A reopen line handed to the board's service reaches the door as the bytes it was given and its verdict comes back beside the others. An app and a daemon one build apart still read each other. Nothing drawn has changed.

**Touches.** `test/fixtures/task-board/` (the set, its provenance); `src/shared/task-board/model.ts`, `lines.ts`, `pin.test.ts` and their tests; `src/services/task-board/service.ts` and its test; `test/support/fake-sminos-board.mjs` and its test; `src/shared/ipc/wire.ts` (the minor and its history's words), the generated `wire-manifest.json`, and whatever else the wire's tests name for a moved minor; `src/mawsd/sheet-page/board-routes.ts` and `board.ts` only if a reopen's answer needs them (they are B2's files); the two rigs' expectation of the notice: the page rig (`apps/sheet-page/e2e/board-live.rig.ts`, `test/support/board-live.ts` and its test) and the app rig (`doneNotice` in `test/support/board-app-live.ts` with its test, and its uses in `e2e/board-live.rig.ts`).

**Interfaces.** Exposes §25. Consumes §23 and §24 through the pin.

**Decisions.** W10 to W13. The set is copied from M1's merge commit by `git archive`, never from a checkout's files, into a directory emptied first. The rigs expect the second form, since every act of theirs is made by a version 6 door: each takes the note it sent as well as the task's id, and matches the notice on a message's decoded text, by the pin's own pattern and then its id and its words, never on a serialized row, where a note's quotation is escaped a second time. Their helpers' tests use a note that holds a quotation mark and a line break. Since B6a's branch review, the page rig's step 9 asks the woken session for nothing more once its first message has carried the note: a follow-up prompt could open a paid turn after a stop or wake a replacement process, and `task show` in text form writes a `seen`. The note in the task is read from `task show --json` with the outcome, and that a woken session can itself run `sminos task show` stands on A4's witness by hand (Outcomes), where it did, unprompted. The rigs' notice reader returns the clause, and each rig compares it with the one its scenario expects. No gate runs the rigs' live paths; the next paid run of either is where they meet a real notice. The history's words for the minor: "the Task Board's B6 (M2): the readers' set, a task's updatedAt and reopens, and taskBoard.act's reopened".

**Does not touch.** Any component or store. The page's routes' set (`checks.ts`), `handler.ts`, `serve.ts`. `src/endpoint/`. The waker and the watch, but for types that follow the model.

**Proves.** F.i, and F.h at the model. Its tests pin:

- The digest recomputed over the copy is the provenance's; every example and every fixture line of the pin parses under the model, the reopen's among them; `readLine` takes the pin's reopen lines and refuses the ones `examples/rejected.json` holds.
- A snapshot from a sminos of version 5, with no `set`, no `updatedAt` and no `reopens`, parses; one of version 6 keeps all three; and one from a version 5 reader over a store a version 6 command wrote, its tasks carrying `updatedAt` and `reopens` and the answer no `set`, parses and reads as under 6.
- `readLine` refuses each line of the pin's `examples/invalid.json`, as it refuses each of `examples/rejected.json`.
- A reopen line handed to `act` reaches the stand-in as the bytes given and its verdict is in `reopened`; a call of a comment and a reopen answers one in each list; a call with no reopen has no `reopened`.
- With the stand-in playing version 5, a reopen line is `refused` and the store's bytes do not move.
- Every door step of the pin at version 6 replays through the stand-in to the pin's `stdout` and `after`.
- The wire's test classes the change as additive, and the cross-build suite passes with either side a build older.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page`. On the mini, through CI-opt: `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`.

### M3 — MAWS: one rule for a card

**At its end.** The page's store and the app's store draw a card by one function and queue their reads by one reader, in `src/shared/task-board/`. Nothing either store does has changed.

**Touches.** `src/shared/task-board/reads.ts` and its test (new); `apps/sheet-page/src/board/store.ts`; `R/stores/task-board.ts`; MAWS's `docs/tech-debt-tracker.md` (the row closed).

**Interfaces.** Exposes §26.

**Decisions.** W14. The new module's own tests are the cases the two stores' tests state for `cardOf` and the reader, said once. Where the two copies differ in anything a test can see, the executor stops and reports the difference instead of choosing one: a difference is a finding about B2 or B3, not a detail of the move.

**Does not touch.** Any component, the hosts, the wire, what either store exports. The stores' test files, but for imports.

**Proves.** `apps/sheet-page/src/board/store.test.ts`, `wiring.test.ts` and `R/stores/task-board.test.ts` pass with no edit but imports; neither store holds a second statement of the rule.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page`. On the mini: `e2e:lane-a`. **Landing B6a's head**: hosted `static,unit,probes,e2e:sheet-page,e2e:desk-web`; on the mini `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`. **Review:** medium.

### M4 — MAWS: the times on the row and the card, and the toolbar

**At its end.** On the page and in the app, each row says when its task was created and, once it has changed, when; the card's head gives both in full. The list has its toolbar row: the search, the three filters, the sort, on both tabs. Each surface opens with the filters and the sort it was left with. A list that hides open tasks says how many and how many are blocking.

**Touches.** `src/shared/task-board/view.ts` and its test (new), `reads.ts` (a card's read's `set`); `R/task-board/TaskBoard.tsx`, `TaskList.tsx`, `TaskCard.tsx`, `words.ts`, `copy.ts`, `index.ts` and their tests; `apps/sheet-page/src/board/view.ts` (new), `BoardView.tsx`, `store.ts`; `R/stores/task-board.ts`, `R/task-board-app/TaskBoardPage.tsx`; `src/shared/ipc/schema/layout.ts` (the key) and its test; `apps/sheet-page/e2e/board-drawn.spec.ts`; `e2e/lane-a.spec.ts`; `apps/desk-web/src/task-board-import.test.tsx` if the components' props reach it.

**Interfaces.** Exposes §27. Consumes §25 and §26.

**Decisions.** W15 to W18; K19 to K25. The page stores what W17's conditions allow and nothing more: a test reads the stored value after a project and a tag were chosen and finds neither, nor any id or text of a task. The menus and the field are `R/ui/`'s, or Radix primitives as the board's checkbox is. The kept view is validated when it is read (`readBoardView`), so a value an older or a newer build wrote never breaks the board. A row's ages follow the board's own minute clock (`useNow`). The times are drawn by the `set` of the read a row or a card is drawn from (W18).

**Does not touch.** The door, the service, the wire. `boardOrder` and `closedOrder`, which stay the defaults. The acts on a card. `apps/sheet-page/src/credential.ts` and the sheet's memory.

**Proves.** F.e, F.f, and F.h for the times. In `view.ts`'s tests: each sort's order and ties, the class groups standing under each; the search's words, case and three fields, and that a comment's text is not searched; each filter alone and together; `hidden` counted over open tasks with the blocking ones apart; `changedAt` null for a task unchanged since its creation and for one with no `updatedAt`; `readBoardView` answering the default for a value that is not the schema's. In the browser suite over the stand-in, and in `e2e:lane-a` for the app:

- A row of a task revised after its creation ends "updated" and its age; a new task's does not; the card's head shows "Created" and "Updated" as full dates and times for both, equal for the new one (K23).
- Pressing a card of a task that reads "Updated" clears the badge and leaves the row's age: a `seen` moved no time.
- Each sort orders the rows under their headings as §27's table says; "Recently closed" is the Closed tab's default.
- A project, a class and a tag chosen narrow the list; the search narrows it further; K24's line counts what is hidden and names a hidden blocking task; "Show all" clears all four.
- **What each surface remembers** (W17). The page, reloaded: each tab's sort and its class filter are as left; the project filter, the tag filter and the search are empty; the stored value holds a version, two sorts and two classes and nothing else. With the stored value made unreadable the page opens on the default view and shows no error. After the page's Unpair the value is gone, and a refused request has deleted nothing. The app, its window closed and opened: the sort and all three filters are as left and the search is empty.
- With the stand-in playing version 5 over a store whose tasks carry `updatedAt` and `reopens`: no row ends "updated", the card's head gives "Created" alone, the history draws no reopen, and the sort offers no "Recently updated".

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page,e2e:desk-web`. On the mini: `e2e:lane-a`.

### M5 — MAWS: Reopen on the closed card

**At its end.** A closed task's card, on the page and in the app, has a field for a reason and a Reopen. Pressed, the task is under Open again with its three acts, and its history says who reopened it and what closing that undid. What the door refused is said on the card or at the list's head.

**Touches.** `R/task-board/host.ts`, `memory.ts`, `TaskCard.tsx`, `TaskBoard.tsx`, `words.ts`, `copy.ts` and their tests (`TaskBoard.test.tsx`'s case of an act whose answer was lost among them); `apps/sheet-page/src/board/host.ts`, `store.ts`, `R/task-board-app/host.ts`, `R/stores/task-board.ts` and their tests; `apps/sheet-page/e2e/board-drawn.spec.ts`; `e2e/lane-a.spec.ts`.

**Interfaces.** Exposes §28. Consumes §25.

**Decisions.** W19; K26 to K28. `takesReopen` is answered from the stores' own marks (§26), so no second account of a connection's generation is kept. The reason is held to the door's 10,000 code points as a note is. The tab a card was chosen under is kept when its task reopens, as it is when a task closes under an open card (B2's P17); the list then shows the task under Open. A reopen pressed again before its answer is the pending line, never a second one.

**Does not touch.** The three acts of an open card and P21 for them. The service, the wire. The view.

**Proves.** F.g, and F.h for the Reopen. In `memory.ts`'s tests: `press` builds a reopen with the task's revision and the note and no `wake`; `answered` for each verdict of §23 and for no verdict; `again` returns the same line under the same key. In the browser suite over the stand-in staged with the pin's reopen steps, and in `e2e:lane-a`:

- Reopen with a typed reason on a done task hands the door exactly one line: `reopen`, the card's task and revision, the reason, a fresh UUID. Within two seconds the task is under Open, its card has the three acts once read, and its history reads K27's line with the reason.
- The same on a declined and on a withdrawn task with no reason; the withdrawn one's history has the withdrawal before the reopen.
- A reopen staged to answer `open` leaves K28's note at the list's head; one staged `stale` draws K28's note on the card with the reason still in the field.
- A reopen the stand-in was told to fail is offered again and its second line is byte for byte the first.
- **The door's version is read on the present connection** (W19). With the door at 6 a closed card offers Reopen. The daemon is restarted with the stand-in moved to 5 and the tab's first board read on the new connection held: the card offers no Reopen and no request carries a reopen line; the read released, it still offers none. Moved back to 6 and read again, it offers one. A reopen pressed before the restart and never answered is offered again as the bytes it was.
- **An unanswered act comes first** (W19), extending `TaskBoard.test.tsx`'s case of a Done whose answer was lost and whose card then reads closed: the card draws "Send again" and no Reopen; "Send again" hands the host a line byte for byte the first Done's, under its key; once the door has answered it, with the verdict it first gave that key, the card draws Reopen, and its press hands the host a `reopen` line under a key the Done's never was.
- A closed card whose own read is not current still offers Reopen while `takesReopen` is true, and a Done on an open card in the same state cannot be pressed (B2's P21 stands for the three acts).
- With the stand-in playing version 5 a closed card has no field and no Reopen, and the stand-in is handed no `reopen`.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page,e2e:desk-web`. On the mini: `e2e:lane-a`.

### M6 — MAWS: the pictures, the owner's look, the real door; the acceptance

**At its end.** The owner has seen the built toolbar, rows, card head and Reopen, on both surfaces, and what they asked to change is changed. The built page and the built app have each reopened tasks through the installed plugin's door on the Mac runner. The composite's A13 is seen on both.

**Touches.** `apps/sheet-page/e2e/board-drawn.spec.ts` (the page's pictures, where the page's holder asked for them); `e2e/lane-a.spec.ts` (the app's pictures, as test output); the page's rig (`apps/sheet-page/e2e/board-live.rig.ts`, `board-live.ts`, `test/support/board-live.ts`) and the app's rig (`e2e/board-live.rig.ts`, `e2e/support/board-app-live.ts`, `test/support/board-app-live.ts`), each gaining this child's steps in its dry mode; MAWS's `docs/tech-debt-tracker.md` (the limits accepted); this document's Progress and Outcomes.

**Decisions.** W20, W21. The pictures are of both surfaces, each wide and narrow: the toolbar with a filter chosen and the sort's menu open, and at 340 px with long chosen values (the controls draw no chevron, M4's call, for the owner to settle here); rows with their times and K24's line; a card's head with both times; a closed card with a reason typed; the reopened card's history; a board over an older sminos. They are kept outside both repositories and handed to the composite's writer, who asks the owner. What the owner asks changed is changed where it lives, the pictures taken again, and B6b is not handed to the architect before the owner has said the pictures stand. The steps need no model, so each rig runs them in its dry mode and that run is their whole proof; each rig installs the sminos plugin from this repository's `main` at M1's merge commit or later, as its earlier runs did, and a run whose installed command does not print a `set` of 6 or more stops at its first step (a later set, B7's 7 among them, keeps every field and line of 6, and the board gates on `set >= 6` everywhere). **The rig's asker is a member of the scratch project**: the rig runs the plugin's own session-start hooks for a session id of its making in that project, which is what makes a session a member, and asserts the membership before anything is assigned. Should a member be impossible to make without an engine, the rig says so in its evidence and that run's proof is of outcome keys and sending records alone, the log's half standing on M1's tests; it does not pass in silence.

**As built (M6, MAWS `5e480ebf8`).** The pictures are written to `b6-pictures/` under each project's test output: the page's in B2's `board-drawn.spec.ts`, kept by the hosted `e2e:sheet-page` gate only on a failure or under `--evidence`, so a green run whose pictures are wanted is run with `--evidence`; the app's in `e2e/lane-a.spec.ts`, kept by the mini's run. Each picture test also asserts what its picture shows, and a picture of a reopened card waits for the task to leave Closed. The rigs' B6 steps are the page's 12 to 19 and the app's 9 to 14, run in dry mode only; step 0 of each stops a run whose installed `sminos task list --json` gives no `set` of 6 or more. The asker's engine is stood in (`/bin/sleep` and its peer record) so that the plugin's own session-start hooks make it a member; it is then stopped, so a Done waits. Its stopped membership is soft-checked before the first assign and after; with no member the run writes `NO-MEMBER.txt`, ends red, marks the checks that need a member unproved and goes on to the outcome keys and the sending records. The log's reader is calibrated in the same project and window by a line the rig posts with a no-session `sminos say`, under the human's writer that a `tasks` notice uses; a malformed log line fails. The two seconds run from the press, or the command's return, to the task's own row under Open, judged by the repository's load-aware latency budget, which reports when it loosens; A13's literal two seconds is read from the recorded milliseconds. Every writer id in evidence and diagnostics is aliased (`human-writer`, `session-writer-<n>`, the machine as `this-machine`), the raw ids compared only in memory, and both rigs' text evidence goes through the same redaction. The app's rig adds a second task-giver in a project of its own, so that the project filter visibly hides a task. The toolbar is two rows at every width (the owner's ruling, K19).

**Found at the landing's runs (MAWS `19b4504e7`, `25de6fca0`).** The app's rig reached step 12 with the blocking task's card shown by an address: step 10's last choice, kept by step 11's relaunch. No row press or tab change had pinned a tab, so the Done moved the list to Closed (the tab rule from B2, P17) and the next row could not be found. Pressing the selected Open tab pins nothing, because a Radix tab reports only a change. Pressing the row of the card already shown pinned nothing either: `chooseRow` set the tab only for a different task. That second case was a defect a person would meet, and it is fixed: every row press pins the tab it was pressed under. The rig's step 12 now presses that row and checks that Open stays selected once the card reads closed. A card reached by an address and never touched still follows its task to Closed. That was B2's rule before B6. On 2026-12-03 the owner ruled that the list should stay on Open, a ticket after B6 (the composite's writer, entry 4).

**Does not touch.** Anything a milestone before it built, but for a fault the pictures or a run find, fixed where it lives and reported.

**Proves.** F.e to F.g on the built page and the built app against the real command; F.j; A13. The steps are Concrete Steps'.

**Gate.** **Landing B6b's head**: hosted `static,unit,probes,e2e:sheet-page,e2e:desk-web`; on the mini `e2e:lane-a`; and on the Mac runner, through CI-opt's gate tool, the dry runs of `e2e:board-live` and `e2e:board-app-live`, each green on the same head. **Review:** medium.

## Concrete Steps

A gate tests the committed head. Nothing here builds or runs MAWS on the owner's MacBook. The transcripts are what the milestones' tests pin; the executor corrects this section to what was built.

**M1, in this repository**, from a worktree's root.

    python3 -B sminos/tests/tasks-contract.gen.py            # writes sminos/types/tasks/ at version 6
    python3 -B sminos/tests/tasks-contract.gen.py --check    # tasks-contract: <n> cases, digest <sha256>
    scripts/bump-version.sh --plugin sminos <new-version>    # the next version above main's
    scripts/bump-version.sh --since origin/main --plugin sminos
    ci-gate                                                  # GREEN <run-url>

**What M1's commands answer**, from a terminal that is no session, over a scratch `SMINOS_HOME`; the one assign is run with a stand-in session id in its environment (`CLAUDE_CODE_SESSION_ID=5eed0000-0000-4000-8000-000000000001`).

    sminos task assign --class needed --title "Rotate the key"          t1 needed "Rotate the key"
    sminos task done t1 --note "rotated"                                 {"v":1,"key":"…","act":"done","verdict":"applied","task":"t1","revision":1,"state":"done","outcome":"t1.1","told":"next-start"}
    sminos task reopen t1 --reason "the old key still works"             {"v":1,"key":"…","act":"reopen","verdict":"applied","task":"t1","revision":2,"state":"open"}
    sminos task reopen t1@2                                              {"v":1,"key":"…","act":"reopen","verdict":"open","task":"t1","revision":2,"state":"open"}      exit 3
    sminos task list --json                                              {"v":1,"set":6,"seq":…,"tasks":[{…,"revision":2,"state":"open","updatedAt":"…","reopens":[{"seq":…,"at":"…","text":"the old key still works","was":{"how":"done",…}}],…}]}
    sminos task waiting --json                                           the done's outcome under its key t1.1, and no row with another key
    sminos task show t1                                                  … created <time>, changed <time> … done <time> "rotated" … reopened <time> "the old key still works"
    CLAUDE_CODE_SESSION_ID=<the stand-in id> sminos task reopen t1 --reason x        exit 2: --reason is the human's

**The pin (M2)**, run from the root of the MAWS worktree the milestone is built in, after checking that it is that worktree (`git rev-parse --show-toplevel`, and the branch `task-board-b6`). `<doperpowers>` is a checkout of this repository that holds M1's merge commit, named in full; it is only read.

    rm -rf test/fixtures/task-board/set && mkdir -p test/fixtures/task-board/set
    git -C <doperpowers> archive <M1's merge commit> sminos/types/tasks | tar -x --strip-components=3 -C test/fixtures/task-board/set
    # then PROVENANCE.md: the commit, the sminos version, the set's version 6 and its digest, which pin.test.ts recomputes

**MAWS's gates**, from the worktree's root. The Electron groups are asked of CI-opt on the same head.

    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes,e2e:sheet-page                  # M2, M3
    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes,e2e:sheet-page,e2e:desk-web     # M4, M5; the heads of B6a and B6b
    CI-opt, on the mini:   e2e:lane-a, e2e:supervisor-daemon, e2e:cross-build      # M2; the head of B6a
    CI-opt, on the mini:   e2e:lane-a                                              # M3, M4, M5; the head of B6b

**What M2's service answers**, as its tests ask it:

    act(["<a pinned reopen line>"])                       { ok: true, verdicts: [], reopened: [{ v: 1, key: …, act: 'reopen', verdict: 'applied', … }] }
    act(["<a pinned comment line>", "<a reopen line>"])   { ok: true, verdicts: [<the comment's>], reopened: [<the reopen's>] }
    act(["<a reopen line>"]) with the stand-in at version 5   { ok: false, why: 'refused', … }; the store unchanged

**M6, on the Mac runner**, with the tree built from B6b's head. Two dry runs, launched as B2's and B3's dry runs were, through CI-opt's gate tool with `--evidence`: the page's (`--gates e2e:board-live --e2e-script e2e:board-live --e2e-env 'BOARD_LIVE_DRY=1'`) and the app's (the group `e2e:board-app-live` in its dry mode). In each, the daemon is the rig's private `mawsd` over its scratch homes with the installed plugin's `sminos`, and `S` is the session id the rig made a member of the scratch project. Each step asserts what the store, the command and the surface show, and leaves one picture or text file as evidence. What a reopen did not make is read the same way everywhere: before and after, every task's outcome keys with each outcome's `send`, `shown` and `retold` (`sminos task show <id> --json`), and the project's `tasks` notices by writer and `seq` (`sminos chat --since <the run's start> --json`).

The page:

1. The scratch's `sminos task list --json` carries `"set":6`, and `S` is a member of the scratch project. Four tasks are assigned from the rig's shell as `S`: a blocking one; a needed one with a tag; an optional one whose body holds a word no title has; and a second needed one.
2. The paired page lists the four under their headings, each row ending "created" and its age. The first needed task is revised from the rig's shell: within two seconds its row ends "updated" and its age. Its card's head shows "Created" and "Updated" with full dates and times, and so does the blocking task's, where the two are equal.
3. The search, typed with the word only the optional task's body holds, leaves that one row; K24's line reads "1 of 4 shown" and names the hidden blocking task. "Show all" brings the four back.
4. Priority is set to "Needed", Tag to the tag, and the sort to "Newest"; the page is reloaded. Priority and the sort are as left, the Tag filter and the search are empty, and the stored value holds no tag. "Show all" then clears the filters, and the sort is set back to "Board order", so that every task is in the list for the steps that follow.
5. The blocking task is marked done from the page with a note. The first needed one is declined from the rig's shell with `sminos task decline`, the optional one withdrawn as `S` with `sminos task withdraw`, and the second needed one marked done with `sminos task done`. Under Closed, each of the four cards has its Reopen. The done's outcome of the blocking task is unshown and waits for `S`.
6. The rig reads the outcome keys, the sending records and the project's `tasks` notices. Reopen is pressed on the blocking task's card with a reason, and on the declined and the withdrawn tasks' cards with none. Each is under Open within two seconds at its next revision; each card's history says the human reopened it, the withdrawn one's with its withdrawal before; `sminos task show` prints the same. Read again: no task has an outcome key it did not have, no outcome's sending record moved, the blocking task's done still waits under its key, and the log holds no `tasks` notice it did not hold.
7. From the rig's shell, `sminos task reopen <the second needed task> --reason "from the terminal"` answers `applied` at revision 2 and exits 0; the page shows it under Open within two seconds with the reason in its history. The same command again answers `open` and exits 3.
8. The pictures of M6's Decisions, of the page.

The app, on the same head:

1. As the page's step 1, in the app rig's scratch: `"set":6`, `S` a member, a blocking task, a needed one with a tag and an optional one assigned.
2. The Tasks page lists the three, each row ending "created" and its age; after a revise from the shell, the revised row ends "updated" within two seconds and its card's head shows both times.
3. A project, a class, a tag and the sort "Newest" are chosen; the app is quit and launched again: all four are as left and the search is empty. The filters are cleared and the sort set back.
4. The blocking task is marked done from its card with a note, the needed one declined from its card with a reason, the optional one withdrawn from the shell as `S`.
5. The comparison of step 6 of the page, around three presses of Reopen in the app, the first with a reason: each task is under Open within two seconds at its next revision with its history saying so; no new outcome key, no moved sending record, the done still waiting, no new `tasks` notice.
6. The app's pictures, where `e2e:lane-a`'s do not already hold them.

## Outcomes & Retrospective

**What the child delivered (2026-12-02).**
- In sminos (#698, 1.72.0, the set at version 6):
  - The store keeps when a task last changed.
  - The human can reopen a closed task, from the door and from a terminal.
  - The notice carries the human's words in its second form.
  - The readers give both times.
- In MAWS, B6a (#950, master `ed0b7a8a8`): the pin at set 6, the model that reads it, and one rule for a card shared by both stores.
- In MAWS, B6b (#976, `task-board-b6` at `25de6fca0`), on the page and in the app alike:
  - the times on rows and cards;
  - the two-row toolbar of search, filters and sort, with the view each surface keeps;
  - K24's hidden-tasks line;
  - Reopen on a closed card.
- The acceptance, by clause:
  - F.a to F.d: M1's tests and A4's witness (below).
  - F.e to F.g: on the built page and the built app, against the installed plugin's door, in both rigs' dry runs on the Mac runner (page `34680a12d`, app `25de6fca0`).
  - F.h and F.i: B6a's cases.
  - A13 on both surfaces: every reopen was drawn under Open within the literal two seconds, unloosened. The page took 817 to 850 ms. The app took 1079 to 1620 ms, its slowest readings quantized by the test's retry step.
  - F.j: the owner looked at the pictures of both surfaces and answered "Looks right" on 2026-12-03. B6b went to the architect the same morning.

**What was learned.**
- **A held asker has no wake to clear.** Both rigs expected a stopped asker's Done to be told `next-start`. A stand-in asker has no transcript, though, so the card draws no wake box, the line leaves the wake to the task's class, and the door says `wake`, which stays held. The rigs now read the expectation off the card (`doneFromCard`). The lesson for a later rig: an expectation about the door should come from what the surface drew, not from the case the rig set out to build.
- **A tab rule that only a different row could pin.** The app's relaunch restored the chosen card as an address. No press since then had pinned a tab: Radix fires on a change only, and `chooseRow` pinned only a different task. So a Done moved the list to Closed, under a person who had just pressed that row in the Open list. A unit case could not have shown it without the relaunch; the live rig found it on its first full run. The row press now always pins its tab. For a card never touched, the owner ruled on 2026-12-03 that the list stays on Open. That is a ticket after B6 (the composite's writer, entry 4).
- **The rigs' first green took more than their build.** M6's rigs went through five review rounds of false positives (membership, the log reader's control, timing, the withdrawal's history, writer ids) before their first run on the real door, and two runs after that. A later child's rig is cheaper if it starts from the shared support this one grew (`test/support/board-live.ts`, `board-app-live.ts`). The steps' scaffolding is the residue below.
- **The process.** Six milestones and three landings ran under one executor, each milestone reviewed at its boundary and each landing at medium. The coordinator relayed every Mac run and every decision of the owner and the page's holder. The one stall that came from outside was a worktree removed mid-run; the ledger was rebuilt from the committed plan.

**Residue for tickets** (as the B6b PR lists them): share the two live rigs' step scaffolding; move the Reopen cases out of the page's `board-drawn.spec.ts`; keep the list on Open when a card reached by an address closes (the owner's ruling, 2026-12-03).

What follows was written while the child ran.


**A4's witness (M1's Gate), 2026-12-01, on the released sminos 1.72.0** installed on the owner's laptop, its daemon serving the home in use, in a scratch repository whose committed `.smns` made it a project of its own. A real interactive session (Haiku, auto mode, in tmux) ran `sminos task assign --class blocking --title "Log in to the console"` and printed `t27 blocking "Log in to the console"`. Its terminal was closed; after two `sminos daemon tick`s the row read `(stopped, to be woken)`. From no session, `sminos task done t27 --note "logged in with account B"` answered `applied`, outcome `t27.1`, `"told":"wake"`. Seen:
- The woken session's first message, seven seconds later, was `[tasks v2] The human marked t27 done, a task you assigned: "logged in with account B". The task whole: sminos task show t27`, followed by sminos's line that it was woken in the background.
- Its start context named the act by its id alone: `The human acted on tasks you assigned: marked t27 done. Read one: sminos task show t27`.
- The outcome reads `form: 2`, `send` `sent` as a notice that may wake, and `shown` naming the session.
- The project's log since the run's start holds exactly one entry, the `tasks` notice by the machine's human writer at `seq` 1, with the note in it.
- `sminos task show t27` printed `created …, changed …` under the line naming who asked.

One friction: `sminos task done` run from a shell that inherits a session's `CLAUDE_CODE_SESSION_ID` is refused as an agent's act (exit 3), as designed; the human's act was run with that variable unset.

## For the composite's writer

Each entry is a sentence of the composite this child's work makes false or incomplete, with the replacement proposed. The composite was written with this document, so what stands here is what a milestone has yet to produce, and what the owner has yet to answer.

1. **X1, "its digest is recorded here when it is published".** Proposed, when M1 merges: the pull request, the sminos version and the digest of the set's version 6, in X1 and in the Tracking Map's row for B1's set.
2. **B6's Status and the Tracking Map's row**, at each landing: M1's pull request; MAWS's two.
3. *Done (2026-12-01): the owner kept the words alone, and D5, R20's row and "Since the approval" record their answer; the entry under "Since the approval" stays, as the answer's record.* **D5, "It is out pending the owner's answer", and R20's row.** If the owner keeps the words alone: the two say so, and the entry under "Since the approval" goes. If the owner puts the title back: D5 carries it as a second JSON string, captured into the outcome in the act's step so that a revise before a late sending cannot change what is told (the design review's first finding, moot while the title is out), and says how it ships, measured by a live run of the engine's classifier or unmeasured by the owner's word; §24, W8 and M1's proofs here follow.

4. **P17's closed card under an address.** A card the person reached by an address (the app's relaunch, ⇧⌘J) and never pinned to a tab follows its task to Closed when it closes. P17 says only that the task stays on screen. The owner ruled on 2026-12-03: "Stay on Open". A card reached by an address keeps the list on Open when its task closes, as a card picked from a row does. An address that names a task already closed still opens under Closed. The change is a ticket for the board's next child (in `TaskBoard.tsx`, the `tab` derivation), and P17's sentence gains the clause.

**Findings of the two reviews not taken**, each with its reason, so a later reader does not raise them again.

- *Capture the title under the act's lock and compose every sending from that capture* (design, 1): moot while the notice carries no title; it is the rule if the title returns (entry 3, W8).
- *The measured run cannot test what baseline 7 records, and F.d cannot be met by it* (design, 3; buildability, on F.d and W8): not dismissed but dissolved. The run and its threshold are gone with the title, and F.d now asks for what M1's tests and the witness of A4 can show.
