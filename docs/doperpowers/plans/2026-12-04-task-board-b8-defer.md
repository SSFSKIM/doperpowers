# Task Board, B8 — defer: execution (2026-12-04)

> **Composite:** `docs/doperpowers/specs/2026-11-27-task-board-design.md`, child **B8**. **Parent pin:** `56975dc1c` (the composite with R47 ruled, B8's section written and its review folded). The child's section in the composite ("### B8: …") is its spec; D1 to D5 and D7 to D9 are its design, with D4's one door, D5's form, D3's rule that an outcome's `kind` stays one of three, and D7's predicate binding; X1 to X3 and X6 to X8 are the contracts it changes in place. This document carries the constraints, the decisions the composite left to this child, the interfaces and the milestones, and nothing of the design.
>
> **Written against:** this repository's `main` at `f149f7f41` (sminos 1.78.0, the `task` plugin 0.6.1, the published set at version 7). MAWS `master` at `6b9e3b66a`, where B6 is landed whole and B7's work in MAWS is not merged (it is on the branch `task-board-b7`); its facts below are as read on master. This document's work in MAWS starts after B7 has landed whole, and its executor reads B7's document and the card as they stand then.
>
> **Read before M1:** the composite whole; B1's execution document `docs/doperpowers/plans/2026-11-27-task-board-b1.md`, "The store's steps" and §1, §3 and §5; B6's `docs/doperpowers/plans/2026-12-01-task-board-b6-times-reopen-sort.md`, §23 and §24, and B7's `docs/doperpowers/plans/2026-12-02-task-board-b7-files-html.md`, §29 to §31, which this child extends; `sminos/types/tasks/README.md`; `sminos/tests/tasks-contract.gen.py`'s head; `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`. **Before M2**, in MAWS: B2's execution document `docs/doperpowers/plans/2026-11-28-task-board-b2-local-page.md` (its Constraints, P10 to P13, P17, P21, "The look", §7, §8, §12 to §14), B3's `docs/doperpowers/plans/2026-11-29-task-board-b3-maws-app.md` (its Constraints, §16 to §19), B6's document (§25 to §28, K19 to K28) and B7's as landed (§32, §37, its look); `src/shared/ipc/wire.ts`'s head.

After this child the owner can put a task off without closing it. Beside Decline a task's card has Defer: Tomorrow, Next week, a day picked from a calendar, or No date. The task leaves the Open list for a third tab, Later, and no longer counts as waiting on the owner: the sidebar's blocking count drops and the session that asked stops showing "Task for you". The session is told at once, if it is running, that the task was deferred and until when, in the owner's own words if they wrote a note, so that it stops waiting and plans around the day; a stopped session is not started for it and reads of it at its next start. On its day the task is back under Open by itself. Before that, or for a task with no date, Move to Open on its card brings it back. A deferred task is still open: its asker revises it, comments on it and withdraws it as before, and the owner marks it done or declines it from Later.

Nothing in use today breaks on the way. The first milestone is sminos's and ships alone. A MAWS that has not caught up, and a session still running the sminos it started with, read a deferred task as an open task the human commented on, which is less than the truth and never wrong enough to fail: no start line is lost, no `sminos task show` fails and the board stays readable. The new MAWS over an older sminos draws the board as before this child, with no Later tab and no Defer.

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-04) This document written against the composite at `1c04dee26`, this repository's `main` at `f149f7f41` and MAWS `master` at `6b9e3b66a`, and self-reviewed.
- [x] (2026-12-04) The independent review of this document's milestones by `doperpowers:adversarial-reviewer`: ten findings, all taken, none dismissed; it found nothing against the three kinds, the rule for a deferral an older writer left, D7 untouched, the command line or the help's 30 lines. What moved: Later is drawn from the read a board shows and only sending needs the present connection, so a lost connection hides no task (L16, K43, §42); Move to Open takes nothing of a card's draft and a deferral takes the note alone (L23, §42); the rigs keep the stood-in asker alive across the first press, give the marked session one blocking task, and stop where the real door cannot show what A15 asks, with A15's refusals read at the command line (M3, Concrete Steps; the composite's A15); MAWS's model holds `until` to a calendar day, so the pin's rejected lines stay refused (§41); a deferral whose line asked for the wake sends a notice that can wake, as any act's (L7); the pressed time goes on the two new lines in either order of the merges (L12); the service drops an outcome's `deferred` with its task's (L14); Closed keeps no count (K43); the version-7 proof must be seen to run (M1).
- [ ] M1 — sminos and `task`: the deferral in the store, the door's `defer` and `undefer`, the readers, the command line, the notice's fourth form, what agents are told; the set at version 8. (2026-12-04) Built on branch `task-board-b8-m1` from `main` at `6bc0a99a3` (which holds #742), commit `5d558494b`: sminos 1.79.0, `task` 0.6.3, the set at version 8 (H6 had not merged), 74 cases, digest `e6aa0063ec784e88f82d027e030aac5a989d22744e1a63381dd8077fd161173c` (after the review's folds). The behaviours of M1's Proves are in a new suite, `T/test_task_defer.py` (run in `suites-c` beside `test_task_files.py`), with the telling's in `T/test_tasks_telling.py` (`FourthForm`, `Deferral`). E.f's older sminos is the scripts of `6bc0a99a3` taken by `git archive`, run once in this checkout, not skipped. The high review's seven findings were all taken (the points above beginning "An outcome's `deferred`" to "E.f's proof"). Its second round's three were taken too (a record missing `at`, `text` or `outcome` is no deferral; §38's floor corrected to 7; the test's files closed); the review then converged.
- [ ] M2 — MAWS: the pin at version 8, the model, the two lines through the service, the wire's minor.
- [ ] M3 — MAWS: the Later tab, Defer and Move to Open on the card, the counts and the mark; the pictures, the owner's look, the real door; the acceptance.
- [ ] Landing B8a (M2, M3).

## Words this document adds

The composite's Terms (deferred, deferral, Later among them), B1's words, B2's, B3's, B6's and B7's keep their meaning here. Added:

- **A deferral stands** while the readers give it: its task is open, nothing has closed the task since it was made, and its day has not come (§38).
- **The machine's date**: the local calendar date of the machine the store is on, as the reading process's own zone gives it.
- **Version 8**: the version of the published set this child's M1 publishes. It is 8 unless B4's H6 (this repository's #723) has merged first; then it is 9, and every "8" in this document reads 9, the constant `SET` and MAWS's `SET_DEFERS` among them (L12).
- **An older sminos**: here, one whose readers give no `set`, or one under version 8. **A daemon of before this child**: a `mawsd` built before B8a, which a newer app can be connected to (L16).
- **CI-opt**, **the architect**: as B6's document names them.

Interface sections are §38 to §42, on from B7's §29 to §37. Decisions are L1 to L23. The look's settlements go on from B7's as K43 to K52. `S/` is `sminos/skills/sminos/scripts/`, `T/` is `sminos/tests/`, and in MAWS `R/` is `src/renderer/src/`.

## Verification

- This document: its design is the composite's section, which the owner's three answers and the composite's approval cover; its milestones get one independent read for buildability by `doperpowers:adversarial-reviewer`, folded (Progress). It is reviewed no further: the milestones' task reviews take it from here.
- Each milestone: the task review of doperpowers:subagent-driven-execution at its boundary. M1 (the set M2 pins) and M2 (the model and the service M3 reads) are reviewed before anything consumes them.
- The branches, through doperpowers:review-code: M1's pull request at **high**; landing B8a at **medium**. M1 changes `told_of`, the table that decides whether and to whom a notice is sent, and how an outcome's wake is resolved: a mistake there wakes a thread the owner said to leave, or tells nobody (the composite's rule for B1's M2 and B6's raised rung). B8a decides nothing of a sending and starts no process; a diff of it that touches anything under `src/mawsd/sheet-page/` raises it to **high** (B2's rule for its own landings).
- No gate calls a model, and no paid run is planned. What is therefore not seen before the child closes: a fourth-form notice in a real asker's conversation (its text is M1's tests' and the set's fixtures'; A15 asks for the notice in the project's log, which a rig reads). It can be witnessed later for two short turns of a model, with the owner's yes; it does not block.
- The look: the owner's eye, on pictures of the built board at M3. No review by an agent stands in for it.

## How it lands

Two pull requests.

| landing | where | holds | waits on | what a user has after it |
|---|---|---|---|---|
| M1 | this repository, a worktree's branch from `main` | M1 | nothing: neither B7's unlanded work in MAWS nor H6 | from a terminal: `sminos task defer` and `undefer`, a deferred task said so in `list` and `show`, the terminal's line no longer counting it, the asker told in the fourth form; a MAWS not yet caught up lists the task under Open as before |
| B8a | MAWS, branch `task-board-b8` from master | M2, M3 | M1 merged and released (the pin is cut from its merge commit); B7 landed whole; the owner's look at the pictures | the Later tab, Defer and Move to Open, on the app's board and the local page; the count and the mark without deferred tasks |

In this repository: the pull request raises the sminos plugin's version and the `task` plugin's (`scripts/bump-version.sh --plugin sminos <new>`, `--plugin task <new>`, each checked with `--since origin/main`), in the commit that changes each; `ci-gate` is green on its head, its body ends with the session line, and it merges when its review is clean. In MAWS the landing follows B6's steps ("How it lands" there): its gates green on its head, its branch review clean, one line to the architect, and the architect merges. Where master moved under the branch, the branch takes master and the gates run again. The collisions known: the wire's minor (L15); in this repository, `task/cli/human_help.txt` and `task/skills/human-tasks/SKILL.md`, which pull request #742 also edits (L13), and the set's version number, which H6 also takes (L12).

## Constraints on every milestone

**Binding inheritance** (the composite).

- **One door** (D4, X2). A `defer` and an `undefer` are lines handed to `sminos task act`. No surface computes a verdict, judges a day or writes a deferral, and nothing in MAWS opens anything under the sminos home's `tasks/`.
- **The notice's form** (D5, X6) is the set's grammar's, composed by one function. MAWS writes no text to any session and parses none.
- **An outcome's `kind` is one of three** (D3). A deferral's outcome is stored with the kind `comment` and says what it is by a member of its own. No list an installed reader holds closed gains a value.
- **The three-day rule's predicate is not touched** (D7): `keeps` and `_holds` read a task's state and class as they do, and a deferred blocking task holds its thread.
- **An undefer and a day that comes tell nobody**: no outcome, no notice, no start line, nothing made due.
- **The store's rules** stand as B1's document states them: the lock is a leaf, only the command writes, a writer keeps every field it does not know, and the store's own `version` stays 1.
- **The published set** is written by its generator by hand from this document's shapes, never by the commands; MAWS pins it by digest from its merge commit and never edits the copy.

**This repository's rules** (M1): those B6's document lists under the same heading (Python 3.9 and the standard library only, `fullmatch`, nothing of the question sheet's touched, the repository public, version bumps by the script, gates through `ci-gate`), and the root `CLAUDE.md`'s "Changing agent-facing text" for §40.

**MAWS's rules** (M2, M3): those B6's document lists under the same heading, with B7's additions, word for word: nothing of MAWS is built or run on the owner's MacBook; the hosted gates and CI-opt's Electron groups; landing through the architect; the six directories of another holder, from which B8 imports as they stand and in which it edits nothing; the page server and the page as their holder's, with `apps/sheet-page/src/board/` and the board's own specs and rigs B2's and so B8's to change, and any other file there a sentence to the holder before code depends on it; both repositories public, pictures kept outside both; tokens only, copy in `copy.ts`, dates by `@shared/app/date-format`. And one of the owner's that binds this child in particular: the local page gets no work of its own after B7 (the composite's R43). It gains Later and Defer because the components it shares with the app draw them; what B8 changes under `apps/sheet-page/` is what those components ask of a host, and nothing else.

**Facts of the code**, each read at the pins above.

- **An outcome's kind is looked up among three, with nothing for a fourth** (`S/sminos_tasks.py`). `word(kind, task_id)` indexes a dictionary of `done`, `declined` and `comment`, and is called by `start_of` (the start line), by `cmd_waiting`'s text and by `notice_text`; `ended_line` and `history` index the same way. A kind none of them holds raises `KeyError`, which `cmd_task` does not catch (it catches a refusal and an `OSError`). The start hook (`sminos/hooks/smns-tasks.sh`) drops a failed `remind` whole (`|| exit 0`), so a session of an older sminos with one such outcome among its tasks would be shown no start line at all, for any of them. The set's `state.schema.json` and `waiting.schema.json` hold `kind` to the three, and so do MAWS's `OutcomeSchema` and the waiting row's (`z.enum`), where one unknown value fails the whole board's parse.
- **An outcome of kind `comment` is read without its comment.** A human's comment is an entry of the task's `comments` that names its outcome; `history()` skips that entry and prints the outcome (`commented <time> "text"`), and MAWS's `historyOf` draws the entry and skips every outcome of kind `comment`. So an outcome of kind `comment` with no entry is printed by an older `sminos task show` as a comment and drawn by an older MAWS nowhere, and neither fails.
- **The notice's composer tells the second and third forms only for exactly those integers** (`notice_text`): any other `form`, a newer door's among them, takes the first, in the outcome's kind's words.
- **How the asker is told is one function**, `told_of(target, task, line, outcome)`: a running target is told `now` where the act is `urgent` (a done, a comment, any act on a blocking task, a line whose `wake` is true); a stopped one `wake` only where the outcome's `wake` is true. `_act` resolves the outcome's `wake`: the line's, else whether the task is blocking. The door sends for what `apply_line` leaves in `MADE`.
- **`_holds` (D7) reads a task's `state` and `class`, and an outcome's `wake`, `shown` and `at`**, and nothing else of a task.
- **A line's fields are a closed list for each act** (`LINE_FIELDS`, `check_line`): a line with a field its act does not list, or an act the door does not know, refuses the whole call, exit 2, nothing applied. `FILES_ACTS` names the acts that may also carry `files`.
- **Every writer changes a task in place**, so a member an older sminos does not know survives its steps: an older door's done, an older `withdraw` and an older reopen leave a task's `deferred` as they found it.
- **Time is read in one place**, `clock()`, which a fixture's replay sets; `local_time` is the module's only use of the local zone, for printing. A fixture's `case.json` carries `now`.
- **The tasks' mod reads `sminos task status --json`** (`sminos/hooks/mods/tasks-model.tsx`): `open.count` and `open.blocking` make the terminal's line, and `mine`, the open blocking tasks the session assigned, raises the notification once for each whose `born` is above the first answer's `seq`. The mod's own code needs no change for a count that moves.
- **`sminos task list`, as text, prints `row()` for each open task in `board_order`**; `task list --human` is that command (`task/cli/human.py` hands every argument on), and it is where a session looks for its task.
- **The help is 30 lines, and a test holds it there** (`task/cli/human_help.txt`; `task/tests/test_human.py` asserts the human's help within the first 30 lines of `task --help`, since a session was seen to cut it there). Pull request #742, open at this writing, rewrites the help's opening three lines and the skill's first paragraph and description, and adds `tests/output-styles/task-board/words-v6/`.
- **B5's harness reads the words from a directory** (`tests/output-styles/task-board/words-v<n>/`, `DEFAULT_WORDS` in `tests/output-styles/task_board.py`), and its words document copies them.
- **An older writer is tested from its own commit**: `T/test_task_files.py`'s older-writer case takes the scripts of the set's version 6 from a named commit with `git archive`, and skips where the checkout's history does not hold that commit. The gate's checkout is shallow, so the case can skip there.

In MAWS, at master `6b9e3b66a`:

- **MAWS parses what it reads openly and what it sends exactly** (B2's §7): a member the model does not know is dropped; `BoardActLineSchema` is the closed, strict set of lines a surface may send, and `readLine` takes a text only when it is the compact form of its own parse. `BoardVerdictSchema` is a union whose members name their acts; the wire takes a changed union for a break and a new optional property for an addition (B6's W12), which is why a reopen's verdict rides `reopened`.
- **Two functions decide what counts as waiting.** `boardCounts` (`src/shared/task-board/counts.ts`) gives the open and the blocking counts to the watch (`src/services/task-board/watch.ts`, whose state the Tasks row draws), to the list's head (`R/task-board/TaskList.tsx`) and to the page's title (`apps/sheet-page/src/views/Workspace.tsx`, the page's holder's file). `boardItemsOf` (`src/shared/attention/board-item.ts`) makes a session's mark from each open blocking task whose target has not ended. Each takes the tasks alone, with no `set`.
- **The watch reads the board again every 30 s whatever the store's stamp** (`BOARD_WATCH.idleMs`) and tells the windows any state that differs from the last told, its counts among it; a board that shows reads on its own shorter interval. So what changes with no write is seen with no write.
- **The list has two tabs** (`BoardTab`, `'open' | 'closed'`, in `TaskList.tsx`); the tab is the board's own state (`picked` in `TaskBoard.tsx`), derived for a card reached by an address from its task's state (R27's rule). The Open tab's rows are `openRows(tasks, view.open, search, set)` (`src/shared/task-board/view.ts`), grouped by class in `boardOrder`. A surface keeps `BoardView`, `{ open, closed }`, under a strict versioned schema (the app's layout key, the page's stored value).
- **A card has one field and one wake box.** `wakeChoice(task, memory, wakesMawsSessions)` gives the box as drawn and what a line carries: ticked on a blocking task until the person moves it (`memory.wake`, null while untouched). `press(memory, task, act, key, wake)` builds the line and holds it pending; a task with a line pending is offered that line again whatever act is pressed. The acts stand in one row: Decline, Comment, Done.
- **Both hosts refuse a new line for a task that is not current** (B2's P21), a reopen excepted (B6's W19); `takesReopen` says the door's version was read on the present connection, and B7 adds a second such word for files, with the service's own (`files: true` on a read's answer; its Y23).
- **The stand-in for sminos** (`test/support/fake-sminos-board.mjs`) plays a set's version named by a file and replays the pin's fixtures; **the rigs read a notice by the pin's own pattern** (`test/support/task-notice.ts`).

## Decisions settled at authoring

Each is a choice the composite left to this child. Shapes and constants are in §38 to §42.

**The store, the door, the notice** (M1).

- **L1 · A deferral is one record on its task, `deferred`, and the task's state stays `open`.** Everything that reads `state == "open"` (who may revise, the 500, the three-day rule, the door's `closed`) is right for a deferred task with no change. The record holds the step's `seq` and time, the day or null, the note, and the key of the outcome that told of it. A history of deferrals needs no list of its own: each one's outcome stays in the task's outcomes.
- **L2 · The outcome a deferral makes has the kind `comment`, the member `deferred` and the form 4, and no entry in `comments`.** The kind is the composite's ruling and its reason is the first two facts above. No comment entry is written because an older surface draws a human's comment from that entry and would then show the note as something the owner said in the thread; with none, an older MAWS draws nothing for the deferral, and an older `show` prints one line, `commented`, with the note. The outcome's `deferred` holds the day it named (`{"until": …}`), so a later deferral of the same task does not change what an earlier notice is composed from.
- **L3 · A deferral stands by one function of the readers', and a newer writer also removes what no longer stands.** `deferred_of(task, today)` gives the record where the task is open, no outcome of kind `done` or `declined` and no entry of `reopens` has a `seq` above the record's, and the day is null or after `today`; else nothing. The door's done and decline, `cmd_withdraw`, both reopens and the undefer set `deferred` to null in their own step. The function's second condition is for an older writer, which closes a deferred task and leaves the record (the facts above): every closing that can be undone leaves either a done's or a decline's outcome, or, for a withdrawal, the human's reopen that undid it, each with a later `seq`. Without it such a task, reopened, would be under Later again with nobody having deferred it.
- **L4 · The day is the machine's date, read at each read; nothing is written when it comes.** The composite's D4 gives the rule and why. Here: `today()` is the local date of `clock()` (`time.localtime`), written `YYYY-MM-DD` and compared as text; a day that has come leaves the record in the store, which the readers pass over and the next closing or deferral replaces. No step of `hourly()` is added.
- **L5 · The `defer` line and its checks.** §38 fixes the line, the order of its checks and its verdicts. It names the revision, as a done does, since the human defers the task they read. `until` is null or a date that is a real calendar day, checked with the line (exit 2 otherwise, as `--due` is checked); whether the day is still to come is the door's verdict, `refused` with `until-past`, kept by its key, because it depends on when the line is applied. The text is 0 to 10,000 characters. It carries no `files`. A deferred task takes a second `defer`: the record is replaced, a new outcome is made and the asker is told the new day.
- **L6 · The `undefer` line names the task alone.** No revision: it decides nothing about the task's words, and a comment's line is the precedent. No text and no `wake`: there is nobody to tell. On an open task with no deferral standing it answers `open`, the reopen's word for "already there", so a surface that pressed it late draws nothing wrong. Applied, it sets `deferred` to null and `updatedAt` to its time, and leaves `agentSeq`, `seenSeq`, `acts` and `outcomes` alone.
- **L7 · A deferral's wake is false unless the line says true, and a running target is told now whatever the class.** In `_act`'s terms: the outcome's `wake` is the line's where it is a boolean, else false, the task's class not consulted. In `told_of`'s: a `defer` is `urgent`. So a running asker is sent the notice, for the live alone unless the line asked for the wake: the unchanged `_notice` marks a notice for the live alone from the outcome's `wake`, and a choice to wake binds the notice for as long as it lives, as for any act (the composite's D5). A stopped one is `next-start` unless the line asked; a MAWS-run one whose process is gone is `maws` only where the line asked; an ended one gets the ended line. The composite's D5 gives the reason against the decline's rule.
- **L8 · The notice's fourth form is the second's with the day in its word and one sentence more.** §39 fixes it. The day is written as the line carried it, `2026-12-10`: the composer has no locale, and an agent reads a date in that form without a year to guess. "It stays open." follows the words, because a notice is all a subagent reads of the board and "deferred" alone could pass for a refusal. The composer writes it only for an outcome whose `form` is exactly 4 and whose `deferred` reads; one marked 4 whose `deferred` does not read is told in the first form, never the second, whose pattern needs words for a comment.
- **L9 · The start line and the ended line say "deferred", and nothing else of them moves.** The start line's word for a deferral is `deferred t9`, with no day, and the ended line's is `was deferred`. Both are chosen by one function over the outcome, `told_kind`, which every caller of `word` and `ended_line` uses in the kind's place. The start line's count of open tasks is as it was: a deferred task is open, and the count is the asker's account of what it asked.
- **L10 · The command line.** `sminos task defer <id>[@revision] [--until YYYY-MM-DD] [--note "…"] [--wake|--no-wake] [--key UUID]` and `sminos task undefer <id> [--key UUID]` are the door's lines made for a caller that is no session, by `human_act`, as `done` is; inside a session each is refused by the door's own rule (exit 3). No `--until` is no date. `sminos task list`, as text, prints every open task as it does, the deferred ones after the others and each with one more cell, `deferred until 2026-12-10` or `deferred, no date`: it hides none, since a session looks for its task there. `sminos task show` says the same under its line of times and prints each deferral in the history. Neither gains a flag.
- **L11 · The mod's read counts what waits now.** `status`'s `open.count` and `open.blocking` leave out a task whose deferral stands; `mine` is as it was, so a task that returns raises no second notification (the mod has it as notified already). The mod's own code does not change.
- **L12 · The set's number.** This child publishes the version after the one `main` holds when M1 merges: 8 over today's 7, or 9 if H6 has merged. Whichever of the two merges second rebases its generator on the other's set, takes the next number, adds to the README's "Versions" under it, and fits the two together: a `defer` and an `undefer` are lines of the human's, so they carry H6's pressed time exactly as a done's does, written and kept by H6's own rule. Where H6 has merged first, that is this child's to add, to §38's two field lists, to the schemas and to a fixture of each line with the member; where this child has merged first, it is H6's. Nothing else of this child depends on the number. MAWS's `SET_DEFERS` is this child's number from the pin, so a set that holds H6's version alone is a door that takes no deferral.
- **L13 · What agents are told gains one definition, in the skill and in the help, and the help stays 30 lines.** §40 fixes both texts. It is a definition an asker cannot derive from the word (that a deferred task is still open and its own to change), asks no behaviour, and ships on review with nothing measured, as B7's definitions did. In the help it rides the `list` entry, where a session meets a deferred task, and the `revise` entry's two lines of prose become one to make the room. Where #742 has merged first, the same two edits are made to the help as it then stands; where it has not, #742's author meets them at its rebase. The start guide's line and the skill's description do not change.

**MAWS reading and writing** (M2).

- **L14 · The pin moves to version 8, and the service hands on a deferral only from a reader that judged it.** A task's `deferred` and an outcome's are optional where MAWS reads them. An older reader hands on a stored `deferred` unjudged, for a day that has come or a task since closed and reopened (the composite's X3). B6 left that kind of decision to each consumer (`setTakesReopen(set)` asked wherever a time is drawn). Here the consumers are the counts, the mark, the list and the page's title, one of them another holder's file, and each takes tasks with no `set`. So the board's service drops `deferred` from every task of an answer whose `set` is under `SET_DEFERS`, and from every outcome of those tasks, which an older reader hands on too, in the one place that parses a reader's answer; everything after it tests the field. Over an older sminos a card's history then draws no deferral, as it drew none before this child.
- **L15 · Two lines, and their verdicts beside the others.** `BoardActLineSchema` gains a `defer` and an `undefer`; `readLine` and `lineText` follow, so the service hands the door the surface's own bytes. The door's answer to either rides a new optional member of `BoardActResult`'s answered branch, `deferred`, as a reopen's rides `reopened` (B6's W12). The wire moves once, in M2, by its minor; if the manifest's test classes any part of the change as a break, the executor stops and reports before changing a shape.
- **L16 · Later is drawn from the read a board shows; a deferral is sent only where the present connection takes one.** Two questions with two answers. *What is drawn* follows the board read on screen: where that read carried the service's word and a `set` of 8 or more (`showsLater`, §42), the tabs are three and its deferred tasks stand under Later, also after the connection is lost, when both hosts keep the last board on screen and refuse new acts (B2's P21). Tying the tab to the connection would take Later away at a disconnect while the Open list still left the deferred tasks out, and they would be on no tab. When a read that does not carry them replaces it, the tabs are two, every open task is under Open, and a Later tab that was picked falls to Open. *What is sent* follows the connection, as a reopen does (B6's W19). As B7's Y23 found for files, the app can be a build ahead of its daemon: a daemon of before this child passes the reader's `set` 8 on, drops every `deferred` its model does not know and refuses a `defer` line in its own `readLine`. So a board read's answer says, beside the snapshot, that the service that made it reads and sends deferrals (`defers: true`), and `takesDefer` is true where a board read applied in the connection's present generation carried both that and a `set` of 8 or more.

**The drawn board** (M3).

- **L17 · One test says a task is deferred**, `isDeferred(task)` in the model: its `deferred` is there and not null. `boardCounts` and `boardItemsOf` leave such a task out, and the list divides by it. L14 is what makes the bare field safe to test.
- **L18 · Later is the Open list's other half.** Its rows are the open tasks that are deferred, drawn by the function that draws Open's, under the same class headings, with the Open tab's filters and sort; under the board's own order a class's rows stand by their day, the soonest first, those with no date last, then by the id's number. No view is added to what a surface keeps, so `BoardViewSchema`, the app's layout key and the page's stored value stay as they are. The line that says what a view hides counts the tab shown.
- **L19 · Defer's wake is its own.** The composite's D8 gives the rule and why. Here: where the card draws a wake box, Defer's menu has a box of its own, clear each time the menu opens, and a `defer` line's `wake` is that box's value; where the card draws none, the line carries what `wakeChoice` gives any act there (null, or `false` for a MAWS-run asker MAWS does not wake). The card's own box and `memory.wake` are neither read nor moved by a deferral.
- **L20 · A deferral and an undefer are held to a current card, as the three acts are** (B2's P21): each is offered on an open card, whose asker's state the card shows. A pending line comes first, as for every act (B6's W19): while one waits, its "Send again" is the card's only action.
- **L21 · One landing in MAWS.** The work that draws nothing (M2) is small enough to ride with what the owner's pictures are of; B6's and B7's first landings each carried a refactor or a new server route that deserved a review of its own, and this child has neither.
- **L22 · The day's turn is shown on a built surface without waiting a day and without a seam in sminos.** The browser suites move the stand-in's date (§41). The rigs, which run the installed plugin's command, use the zone: a task deferred, from the rig's shell under the zone twelve hours behind UTC, until the day after that zone's date, is under Later while the rig's private daemon runs under that zone, and under Open once the daemon is started again under the zone fourteen hours ahead, whose date is always at least one day on; the store's file is byte for byte the same across the two. Should a rig be unable to start its daemon under a zone, the executor stops and reports, as M3's Decisions say of everything A15 asks of the real door.
- **L23 · A deferral sends the note and nothing else of a card's draft, and Move to Open sends none of it.** A `defer` line carries the field's text, so an applied deferral clears the field; it carries no file, so what the person attached under the acts (B7's §37) stays staged on the card for the act that takes it, and Defer's menu says so while anything is attached. An `undefer` line carries nothing, so an applied Move to Open leaves the field and the attached files exactly as they were. Clearing either would lose something the person made and did not send.

**What M1's building settled** (2026-12-04, the executor's; nothing here changes an interface of §38 to §40).

- The rule for a standing deferral, `deferred_of`, also passes over a record that does not read (no integer `seq`, or an `until` that is no calendar day): a reader never fails on a damaged record, and it is read as no deferral.
- The text `waiting` prints a deferral's row as `deferred t9`, chosen by the row's `deferred`, as the start line's word is.
- `sminos task defer --help`'s `--wake` and `--no-wake` say a deferral's own default (no wake), not the done's.
- An outcome's `deferred`, as the readers give it, is `{"until"}` alone where it reads and null otherwise, so a stored extra member or a damaged one never breaks a reader's closed shape; `told_kind` reads a deferral by the same test.
- The readers' schemas keep `set` an integer of at least 7 ("as it is", §38): the readers say 8, and the floor is not moved with the publication. The new acts' failure verdicts have branches of their own (a `defer` is `stale` only on an open task; either is `closed` only on a closed one).
- The grammar's `word` stays the three notice words; `deferred` is added to the start line's alternative alone, and the fourth form's day is a calendar day the reader checks after the match (the pattern cannot say it).
- E.f's proof also has the version-7 module resolve a deferral's sending left due by this door: the first form, for the live alone, recorded sent.
- The fixtures' `defer-until-past` names a day before the fixture's own clock, and the readers' fixture (`list-deferrals`) names its day that has come in 2026-11, before every fixture's clock: neither depends on the day the set is replayed.

## The look

The new parts follow the board's look as B2's, B6's and B7's documents settle it: today's tokens, shapes and type, the app's menus and fields from `R/ui/`, nothing styled for the board alone.

**The owner's words** (2026-12-04), verbatim: "also for task board, make 'defer' too -- sometimes I'd defer a task for later. make it next to decline." And the three answers: "Optional date (Recommended)", whose option offered Tomorrow, Next week, Pick a date, or No date; "Tell it, don't wake it (Recommended)"; "A Later tab (Recommended)", whose option read the tabs as Open, Later, Closed.

**Settled.** Every string below that is not the owner's is this document's: it goes into `copy.ts` marked `own`, for the owner to see in the pictures.

| | what is settled | by |
|---|---|---|
| K43 | **The tabs** read "Open", "Later", "Closed" wherever the read on screen carries deferrals (L16); elsewhere they are the two they were. Open keeps its count and Later has its own; Closed has none, as today, the closed tasks being read only while their tab shows. Later with no task under it says "Nothing is deferred." | the owner; the counts and the empty line by this document |
| K44 | **Defer stands directly after Decline** in the card's row of acts: Decline, Defer, Comment, Done. It is drawn as Decline is, and is pressable with the field empty, the note being optional. It opens a menu. | the owner ("next to decline") |
| K45 | **Defer's menu**: "Tomorrow" and "Next week", each with its day at the row's end ("Sat, Dec 5", "Mon, Dec 7"); "Pick a date…"; "No date". Next week is the first Monday after today. Tomorrow, Next week and No date send the deferral at once, with the field's text as its note. "Pick a date…" shows a date field in the menu's place, its earliest day tomorrow, and a button "Defer". The days are the surface's own, read when the menu opens. While a file is attached under the acts, the menu's first line reads "Attached files stay on the card." (L23). | the owner's option; Monday, the days shown and the picker by this document |
| K46 | **Defer's wake** (L19): where the card draws its wake box, the menu's last row is a box "Wake ‹asker› to tell it", clear when the menu opens. | this document, for the owner's look |
| K47 | **A row under Later** is a row as Open draws it, its second line ending "until Dec 10" after the due date, or "no date". | this document |
| K48 | **A deferred task's card** says so under who asked: "Deferred until Thu, Dec 10" or "Deferred, no date", the note after it where one was written, and a button "Move to Open". Under it the card is any open card's; its Defer opens the same menu and changes the day. | this document |
| K49 | **A deferral in the history**: "You deferred it until Dec 10", or "You deferred it, no date", with its time and the note, and under it the line on what was sent (B2's K13). | this document |
| K50 | **What the door answered.** A `defer` refused `stale`: B2's K12 note on the card, "The task changed before your Defer arrived, so nothing was applied. Read it again, then choose Defer." `until-past`: on the card, "That day has already come. Pick a later one." `closed`, for either act: B2's K15 note at the list's head. An undefer answered `open`: nothing is said, the card being the open card already. Not sent: as any act (B2's P11). | this document |
| K51 | **What no longer counts.** The Open tab's count, the Tasks row's count of blocking tasks and the page's title leave a deferred task out, and its session shows its own glyph. | the owner; the glyph by the composite |
| K52 | **Where the list stands.** A task deferred, or moved back, under its card stays on screen and the list stays on the tab it was on, the task's row gone from it. A card reached by an address whose task is deferred opens under Later. | this document, after the composite's R27 |

**What the answers do not show.** How four acts fit the card's row at the list's narrowest, and where B7's attaching stands beside them (the pictures show the result; a row that does not fit wraps, and nothing is hidden behind a second menu); the dark theme and keyboard focus, which tokens and the components' own outline carry.

## Interfaces and Dependencies

Paths are from each repository's root. A name given here is the name that must exist at the end of the milestone that makes it; where an executor finds a better shape, it reports it and the controller rewrites this section.

### §38 · The store, the door, the readers and the command line at the set's version 8 (M1)

    // tasks/state.json, a task. Optional in the store and kept by every writer; null or absent where none.
    "deferred": { "seq": 21, "at": "<time>", "until": "2026-12-10" | null, "text": "after the release", "outcome": "t9.2" }

    // the outcome a `defer` makes (L2): a comment's kind, no entry in `comments`
    { "key": "t9.2", "seq": 21, "kind": "comment", "at": "<time>", "revision": 2, "text": "after the release", "wake": false,
      "shown": null, "send": null, "endedLine": null, "form": 4, "deferred": { "until": "2026-12-10" | null } }

    // the door's lines (X2), their members in this order
    {"v":1,"key":"<uuid>","act":"defer","task":"t9","revision":2,"text":"after the release","until":"2026-12-10","wake":null}
    {"v":1,"key":"<uuid>","act":"undefer","task":"t9"}

    // a defer's verdicts, their keys in the door's order
    {"v":1,"key":"…","act":"defer","verdict":"applied","task":"t9","revision":2,"state":"open","outcome":"t9.2","told":"now|wake|next-start|ended|maws"}
    {"v":1,"key":"…","act":"defer","verdict":"stale","task":"t9","revision":3,"state":"open"}
    {"v":1,"key":"…","act":"defer","verdict":"closed","task":"t9","revision":2,"state":"done"}
    {"v":1,"key":"…","act":"defer","verdict":"unknown","task":"t9"}
    {"v":1,"key":"…","act":"defer","verdict":"refused","reason":"until-past"}
    {"v":1,"key":"…","act":"defer","verdict":"refused","reason":"key-reused"}       // answers a key already kept; not kept itself

    // an undefer's
    {"v":1,"key":"…","act":"undefer","verdict":"applied","task":"t9","revision":2,"state":"open"}
    {"v":1,"key":"…","act":"undefer","verdict":"open","task":"t9","revision":2,"state":"open"}
    {"v":1,"key":"…","act":"undefer","verdict":"closed","task":"t9","revision":2,"state":"done"}
    {"v":1,"key":"…","act":"undefer","verdict":"unknown","task":"t9"}
    {"v":1,"key":"…","act":"undefer","verdict":"refused","reason":"key-reused"}

**A line as it is checked** (`check_line`, exit 2 for the whole call otherwise): a `defer` has exactly `v`, `key`, `act`, `task`, `revision`, `text`, `until`, `wake`; `until` is null or a string of the form `YYYY-MM-DD` that is a calendar day; `text` is 0 to 10,000 characters with no lone surrogate; `wake` is true, false or null. An `undefer` has exactly `v`, `key`, `act`, `task`. Neither may carry `files`.

**A `defer`'s step, in its order**, after the key's own check:

| the task | verdict | what changes |
|---|---|---|
| not in the store | `unknown` | the verdict kept |
| not open | `closed`, with its revision and state | the verdict kept |
| open, at another revision than the line's | `stale`, with its revision and state | the verdict kept |
| open, at the line's revision, `until` not null and not after `today()` | `refused`, `until-past` | the verdict kept |
| open, at the line's revision | `applied`, with the outcome's key and `told` | `acts` + 1; the outcome of the shape above, its `wake` the line's or false (L7), a sending due where `told` is `now` or `wake`; `deferred` set to this step's record, replacing one that stood; `updatedAt`; the verdict kept. `state`, `revision`, `closed`, `comments`, `agentSeq` and `seenSeq` are not touched |

**An `undefer`'s step**: `unknown`; not open, `closed`; open with no deferral standing by `deferred_of`, `open`, nothing changed but the kept verdict; else `applied`: `deferred` null, `updatedAt` the step's time, and nothing else: no outcome, nothing due, nothing in `MADE`.

**The other steps.** The door's done and decline, `cmd_withdraw`, the door's `reopen` and the asker's `cmd_reopen` each set `deferred` to null where the task has one. A revise and a comment, by anyone, leave it.

    deferred_of(task, today) -> the record | None        L3: the one rule for "a deferral stands", shared by the readers,
                                                         `show`'s and `list`'s text, `status` and the undefer's step
    today(now=None) -> "YYYY-MM-DD"                      L4: the local date of clock()
    told_kind(outcome) -> "done" | "declined" | "comment" | "deferred"      L9: "deferred" where the outcome's `deferred` is a record

    // the readers (X3): list, list --closed, list --all, show, waiting
    {"v":1,"set":8,"seq":31,"tasks":[ … ]}
    a reader's task: "deferred" always: the record that stands at the read, as stored, or null
    a reader's outcome and a waiting row: "deferred" always: {"until": …} or null; "kind" as stored, "comment" for a deferral

    sminos task defer <id>[@revision] [--until YYYY-MM-DD] [--note "…"] [--wake|--no-wake] [--key UUID]    # no session; exit 0 applied, 3 otherwise
    sminos task undefer <id> [--key UUID]                                                                  # no session; exit 0 applied, 3 otherwise

    sminos task list, as text: every open task; those whose deferral stands after the others, in the board's order among
        themselves, each row with one more cell: `deferred until 2026-12-10`, or `deferred, no date`
    sminos task show t9, as text: under the line of times, where a deferral stands,
        deferred until 2026-12-10            or `deferred, no date`
    and in its history, by seq, one line for each deferral's outcome in the place of `commented`:
        deferred  2026-12-04 10:02  until 2026-12-10  "after the release"       (`no date` for none; the note only where one was written)
    followed by what was sent for it, as for any outcome
    sminos task waiting, as text: a deferral's row says `deferred t9`

    sminos task status --session <id> --json: `open.count` and `open.blocking` count the target's open tasks whose
        deferral does not stand; `mine` as it was (L11)

In the tasks' module: `LINE_FIELDS` gains `defer` and `undefer`; `SET` is 8; `FORM_DEFER = 4`. The published set (X1) at version 8: the schemas for the store (a task's `deferred`, an outcome's `deferred`, `form` 4), the line (the two acts), the verdict (their verdicts, `until-past`) and the readers (`deferred` on a task, an outcome and a waiting row; `set` as it is, an integer of at least 7, its floor since version 7), an outcome's `kind` left at its three values; the examples, a deferred task, each verdict and each line among them; in `examples/rejected.json` a `defer` whose `until` is `2026-02-30` and one whose `revision` is written `2.0`; in `examples/invalid.json` a `defer` with `files`, a `defer` with no `until`, and an `undefer` with a `revision`; the grammar (§39); the README's "Versions" and readings; and new fixtures, one step each:

- a `defer` to a day with a note, of a needed task whose asker is stopped: `applied`, `told` `next-start`, the record and the outcome;
- a `defer` with no date and no note;
- a `defer` of a blocking task with `wake` null, its asker stopped: the outcome's `wake` false and `told` `next-start`, where a done's would be `wake`;
- a `defer` with `wake` true, its asker a session MAWS runs whose process is gone: `told` `maws`;
- a `defer` of a deferred task to another day: the record replaced, a second outcome, the first as it was;
- a `defer` answered `stale`, one `closed`, one `unknown`, one `until-past`, and the same line twice;
- an `undefer`; one answered `open` for a task never deferred; one answered `open` for a task whose day has come, its record still in the store; one `closed`;
- a done on a deferred task: closed, `deferred` null;
- a reader's answer over a store that holds a deferral that stands, one whose day has come, and one an older door left on a task it marked done and the human reopened: `deferred` given for the first alone;
- a `tell` of a deferral's outcome, sent in the fourth form;
- `sminos task defer` and `sminos task undefer` from a terminal that is no session;
- a `remind` whose start line names a deferral.

**The days the set names.** A deferral that is to stand, in a fixture's store and in the readers' examples, names a day in 2099, and one whose day has come names a day before its fixture's own clock; a notice's text in the grammar is judged by no clock and names what day it likes. So the set reads alike in every zone and on a real clock for as long as it is pinned: MAWS's stand-in, and any reader that judges a day by the date it runs on, never sees a pinned deferral lapse. The day's own edge is M1's unit tests', under a set zone. The store's `version` stays 1.

### §39 · The notice's fourth form, and the two lines' word (M1)

    notice-4  = "[tasks v4] The human " word-4 ", " clause said " It stays open." tail       ; for an outcome whose `form` is 4
    word-4    = "deferred " id " until " day  /  "deferred " id " with no date"
    day       = the outcome's `deferred.until`, as stored: YYYY-MM-DD
    clause, said, tail, words = the second form's (B6's §24): the clause for the asker, a successor or a subagent's thread;
                the note as one JSON string cut at 1,500 code points, or "." alone where there is none; the cut said in the tail

    [tasks v4] The human deferred t9 until 2026-12-10, a task you assigned: "after the release". It stays open. The task whole: sminos task show t9
    [tasks v4] The human deferred t6 with no date, a task you assigned. It stays open. The task whole: sminos task show t6
    [tasks v4] The human deferred t9 until 2026-12-10, a task your subagent a1b2c3d4e5f60718 assigned: "after the release". It stays open. The task whole: sminos task show t9
    [tasks v4] The human deferred t4 with no date, a task assigned by the conversation this one replaced at a /clear: "not this quarter". It stays open. The task whole: sminos task show t4

    the start line's word for a deferral:   "deferred " id                    ; `…: marked t7 done; deferred t9. Read one: sminos task show t7`
    the ended line's:                       "tasks: t9 was deferred; the conversation that assigned it has ended. It is on the board: sminos task show t9"

`notice_text` writes the fourth form for an outcome whose `form` is exactly the integer 4 and whose `deferred` is a record whose `until` is null or a date of the form above; for one marked 4 whose `deferred` does not read, the first form in its kind's words (L8); every other outcome as today. The log's event, a `tell`'s sending and the bridge's message to a running subagent all reach it through the one composer, as they do today. The grammar holds the four forms: the fourth's pattern for a reader is written beside the others by the generator's author, with the four examples above, one that is cut, and its near misses (a `v4` text with no "It stays open.", one with a day that is no date, one whose two ids differ); the start line's and the ended line's rules gain their word.

### §40 · What agents are told (M1)

`task/skills/human-tasks/SKILL.md` gains one item, after the item on "Done"; its description is unchanged:

    - A task the human deferred is still open, and yours to revise, comment
      on or withdraw: they chose when to come back to it, and the message
      that tells you says until when.

`task/cli/human_help.txt` stays 30 lines. Its `list` entry becomes two lines and its `revise` entry's prose one:

      task list --human [--mine] [--closed|--all] [--json]    the board, blocking first. A task the human deferred is
                                       still open, listed last: they chose when to come back to it
      task revise t7 [--title ...] [--body-file F|-] [--class ...] [--due ...|--no-due] [--tag x]... [--no-tags]
                     [--attach F]... [--detach NAME]...
            change a task you assigned; the human sees it marked Updated. A file attached under a held name replaces that one

`docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`'s copies of the skill and the help are brought to these texts, with one line saying B8 added the definition and ran nothing; the harness gains the next `words-v<n>/` above what `main` holds, the shipped words with these two edits, and `DEFAULT_WORDS` names it. `sminos task <verb> --help` (argparse's) says of `defer`: "the human's: put an open task off, to a day or with no date; it stays open and its asker is told", of `--until`: "the day it returns to the open tasks (YYYY-MM-DD); none: no date", and of `undefer`: "the human's: move a deferred task back among the open ones". The usage line `sminos task` prints names the two verbs. The start guide's line does not change.

### §41 · The model, the service and the wire in MAWS at the set's version 8 (M2)

    test/fixtures/task-board/set/, PROVENANCE.md      the set at version 8, copied from M1's merge commit; the digest the pin's test recomputes

    src/shared/task-board/model.ts
      SET_DEFERS = 8; setTakesDefer(set)              as SET_REOPENS and setTakesReopen
      BoardDeferralSchema                             { seq, at, until: a date or null, text (0 to 10,000), outcome: an outcome's key }
      BoardTaskSchema                                 + deferred?: BoardDeferral | null
      OutcomeSchema, a waiting row                    + deferred?: { until: a date or null } | null
      isDeferred(task): boolean                       L17: `deferred` is there and not null
      BoardActLineSchema                              + strictObject({ v, key, task, act: 'defer', revision, text: 0 to 10,000, well formed,
                                                          until: a calendar day or null, wake })
                                                      + strictObject({ v, key, task, act: 'undefer' })
      BoardDeferVerdictSchema                         §38's verdicts of both acts
      BoardActResultSchema, its answered branch       + deferred?: BoardDeferVerdict[]           (L15)
      BoardRead, TaskRead, their answered branches    + defers?: true                             (L16)
    src/shared/task-board/lines.ts
      deferLine({ key, task, revision, text, until, wake }), undeferLine({ key, task })
                                                      lineText writes each in §38's order; readLine takes each

    src/services/task-board/service.ts
      board(), closed(), task()      set `defers: true` on what they answer; drop `deferred` from every task, and from every
                                     outcome of it, of an answer whose `set` is absent or under SET_DEFERS (L14)
      act(lines)                     a defer's and an undefer's verdict is read under BoardDeferVerdictSchema and answered in
                                     `deferred`, in its lines' order; absent where the call held neither

    test/support/fake-sminos-board.mjs
      prints a task's and an outcome's `deferred` as the pin's readers do, by §38's rule over the store it reads, and replays a staged
      `defer-*` or `undefer-*` step as any door step. FAKE_SMINOS_BOARD_TODAY names a file that holds the date the stand-in judges a
      day by, read at each call (no file: the process's own local date). Playing version 7 it is an older sminos as it really reads:
      `set` 7, a task's `deferred` handed on exactly as the store holds it, an outcome's too, and a `defer` or an `undefer` line exits 2

    test/support/task-notice.ts
      reads the fourth form by the pin's pattern, giving the act as a deferral with its day or null

A verdict is matched to its line by its key. `readLine` refuses each line of the pin's `examples/rejected.json` and `examples/invalid.json`. A date the model reads is the pin's pattern, `YYYY-MM-DD`. A `defer` line's `until` is held to more: a day the calendar has, so that the pin's rejected line naming `2026-02-30` is refused by `readLine` as every line of that file is, and no surface sends what the door would refuse for its shape. Whether a day has come is never the model's to say: that is the door's verdict. The history's words for the wire's minor: "the Task Board's B8 (M2): a task's and an outcome's deferred, a read's defers, and taskBoard.act's deferred".

### §42 · The drawn board (M3)

    src/shared/task-board/counts.ts
      boardCounts(tasks)             open and blocking count the open tasks that are not deferred (isDeferred); its shape as it is
    src/shared/attention/board-item.ts
      boardItemsOf(snapshot, …)      no item for a deferred task
    src/shared/task-board/view.ts
      openRows(tasks, view.open, search, set)        over the open tasks that are not deferred
      laterRows(tasks, view.open, search, set)       the same answer's shape over the deferred ones; under 'board', a class's rows by
                                                     `deferred.until`, the soonest first, null last, then the id's number (L18)
    src/shared/task-board/model.ts
      showsLater(read: BoardRead | null): boolean    L16: an answered read that carried `defers: true` and a `set` of SET_DEFERS or more,
                                                     whatever the connection has become since
    src/shared/task-board/reads.ts
      takesDeferOf(reads): boolean                   L16, beside takesReopenOf: the last board read was applied in the present
                                                     generation and showsLater is true of it

    R/task-board/host.ts
      TaskBoardHost.takesDefer: boolean              read when the board is drawn and at a press; a defer or an undefer line goes out only
                                                     while it is true, a new one or one sent before
    apps/sheet-page/src/board/host.ts, R/task-board-app/host.ts
                                                     each answers it from its store's reads; both lines are held to `current(task)` (L20)
    R/task-board/memory.ts
      press(memory, task, 'defer', key, wake, until)     on a task with no pending line: deferLine with the task's revision, the note,
                                                     `until` (a date or null) and `wake` (L19)
      press(memory, task, 'undefer', key, null)      undeferLine
      answered                                       a defer's or an undefer's verdict is found in `deferred`. A defer applied: the note and
                                                     the pending line go, and what is attached stays (L23). An undefer applied, or answered
                                                     `open`: the pending line goes, the note and what is attached stay, nothing is said.
                                                     stale, closed, unknown, a refusal: as a done's today, the note kept; `closed`
                                                     also adds to K15's list. No verdict for the key, busy or failed: 'not-sent'
                                                     under the same key (P11)
    R/task-board/TaskList.tsx                        BoardTab gains 'later'; the three tabs where showsLater is true of the board read drawn
                                                     (K43), the two as they were elsewhere; a Later row's day (K47)
    R/task-board/TaskCard.tsx                        TaskAct gains 'defer' and 'undefer'; Defer and its menu (K44 to K46) where its prop
                                                     `canDefer` is true; a deferred card's line and Move to Open (K48)
    R/task-board/TaskBoard.tsx                       hands the card `canDefer`: host.takesDefer; the tab of a card reached by an address is
                                                     Later where its task is deferred (K52); a task deferred or moved back under its card
                                                     keeps the tab it was chosen under; a picked Later reads as Open while showsLater is false
    R/task-board/words.ts                            historyOf draws an outcome whose `deferred` is a record as a deferral (K49), where today
                                                     it skips every outcome of kind `comment` that no comment names; laterDay(task, now)
                                                     gives a row's and a card's words for the day; the menu's days (tomorrow, the first
                                                     Monday after today) as dates of the surface's own zone, written YYYY-MM-DD

After an applied defer or undefer the surface reads the task again (`onActed`), and the card is drawn from that read.

## The acceptance, by clause

The composite's acceptance for this child, a clause a sentence, with the milestone whose proof covers it.

| | clause | proven in |
|---|---|---|
| E.a | The door applies a `defer` to an open task once by its key: the task stays open at its revision and carries the deferral; an outcome is made whose kind every reader of before this child knows and which says it is a deferral; the asker is told by D5's table: a running one by a notice in the fourth form, for the live alone unless the line asked for the wake, a stopped one at its next start unless the line asked, an ended one by the ended line, a MAWS-run one whose process is gone by the waker where the line asked | M1 |
| E.b | A `defer` of a closed task answers `closed`, one naming another revision `stale`, one whose day is not after the machine's date `refused` (`until-past`); a `defer` of a deferred task replaces the day and tells the asker again | M1 |
| E.c | An `undefer` moves a deferred task back and makes no outcome; on a task that is open and not deferred it answers `open`; a done, a decline, a withdrawal and a reopen end a deferral | M1 |
| E.d | The readers give every task its `deferred`, the deferral that stands at the read or null, by the machine's date and with nothing written when the day comes, and pass over one an older sminos left on a task it closed; every outcome its `deferred`; and `set` at this child's version | M1 |
| E.e | `sminos task defer` and `sminos task undefer` from a terminal that is no session are those acts and are refused inside one; `sminos task list` prints a deferred task after the others and `sminos task show` says it is deferred; the mod's read counts no deferred task | M1 |
| E.f | A sminos of the set's version 7, over a store that holds a deferral, prints its start line, its `show` and its notice with no failure, the deferral read as a comment | M1 |
| E.g | The notice for a deferral reads as §39 gives it, for the asker, a successor, a subagent's thread and a running subagent; the start line names a deferral by its word and no day, and the ended line likewise; every other outcome is told as before | M1 |
| E.h | What agents are told gains the one definition and nothing else | M1 |
| E.i | On both surfaces the tabs are Open, Later and Closed; a deferred task is listed under Later with its day and counted there alone, also while the connection is lost; the Tasks row's count, the page's title and a session's mark leave it out | M3 |
| E.j | A card offers Defer beside Decline with its four choices, only where the door's version and the service's word were read on the connection the line would go out on; a deferred task's card says so and offers Move to Open; a deferral takes the card's note and no file, and Move to Open nothing of its draft; what the door refused is said on the card | M3 |
| E.k | Over a sminos older than the set's version 8, and through a daemon of before this child, both surfaces work as before it, a store that holds a deferral among the cases | M2, M3 |
| E.l | The wire's change is additive | M2 |
| E.m | The owner has seen pictures of the built tabs, Defer and a deferred card before the landing in MAWS | M3 |
| A15 | the composite's Parent-Level Acceptance, on the page and on the app | M3; its command-line sentences M1 |

## Plan of Work

Three milestones in two landings. M1 is sminos's and waits on nothing. M2 pins what M1 published and carries it through MAWS's model, service and wire, drawing nothing. M3 draws it on both surfaces, shows it to the owner and runs it against the real door.

### M1 — sminos and `task`: the deferral, the door's `defer` and `undefer`, the readers, the command line, the fourth form, the words; the set at version 8

**At its end.** From a terminal that is no session, `sminos task defer t9@2 --until 2026-12-10 --note "…"` puts an open task off and prints the door's verdict, and `sminos task undefer t9` brings it back; the same acts arrive as lines of `sminos task act`. `sminos task list` prints a deferred task after the others, saying until when, and `sminos task show` says the same. Every reader's JSON carries `set` 8, every task its `deferred` and every outcome its own. An asker that runs is told of a deferral in the fourth form; one that is stopped reads `deferred t9` in its next start line. On the day, the task is among the open ones again with nothing written. A session's line above the prompt no longer counts a deferred task. `sminos/types/tasks/` is at version 8 with a new digest, and the skill and the help say what a deferred task is.

**Touches.** `S/sminos_tasks.py`; `S/sminos.py` where it prints the usage of `sminos task`; `S/CLAUDE.md` and `sminos/README.md` where they describe the board's verbs, the store's fields or the notice; `T/tasks-contract.gen.py` and the set it writes, `sminos/types/tasks/`; `T/test_tasks.py`, `T/test_tasks_telling.py`, `T/test_tasks_contract.py`, `T/task_standin.py` if the new fields reach it, `T/test-tasks-hook.sh` where the start line's words reach it; `T/mods/live-tasks-check.py` (the forms it looks for); `task/cli/human_help.txt`, `task/skills/human-tasks/SKILL.md` and `task/tests/test_human.py` where it quotes the help; `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`, `tests/output-styles/task-board/` (the next words directory) and `tests/output-styles/task_board.py` (`DEFAULT_WORDS`, and what it samples of a notice); both plugins' manifests through `scripts/bump-version.sh`.

**Interfaces.** Exposes §38, §39 and §40: the set at version 8 is what M2 pins.

**Decisions.** L1 to L13. The set's fixtures are written by hand in the generator, as its head says, and the commands are then held to them; an existing fixture changes in nothing but what a reader now prints (`set`, a task's and an outcome's `deferred`). `defer` is applied by a function of its own beside `_act` and `_reopen`, not by `_act` with a fourth kind: it writes no comment and closes nothing. The human's two commands are made by `human_act`, so each prints its key on standard error before anything is applied. `told_of` learns a deferral from the line's act, and the wake's default from it too; no other line's telling moves. Every caller of `word` and `ended_line` passes `told_kind(outcome)`. The day's edge is tested under a zone the test sets and restores (`TZ` and `time.tzset()`), one zone ahead of UTC and one behind, at the last second of the day before and the first of the day. The version-7 sminos for E.f is taken from the commit this branch was cut from, as `T/test_task_files.py`'s older-writer case takes the set's version 6: its scripts run over a store this branch's door wrote. The case skips, saying why, where the checkout's history does not hold that commit, and the gate's checkout is shallow; E.f is the reason an outcome keeps a comment's kind, so a skip does not prove it. Before the pull request is handed to its review, the case is run once in a checkout that holds the commit, and its output, the case named and not skipped, is in the pull request; if the gate's own run skipped it, the pull request says so.

**Does not touch.** `send`, `_notice`, `resolve_due`, `write_ended_line`'s logic (it passes a different word, nothing more), `keeps` and `_holds` (D7), `hourly()` and the files' sweep, the fork's sentence, the start hook's script, the tasks' mod (`sminos/hooks/mods/`), `task/cli/human.py` (an agent gains no verb), the store's `version`, the start guide's line and the skill's description.

**Proves.** E.a to E.h, and A15's command-line sentences. Behaviours its tests pin, one line each:

- A `defer` applied: each of §38's fields after it; `state`, `revision`, `closed`, `comments`, `agentSeq` and `seenSeq` equal before and after; the reader's `updated` unchanged; `updatedAt` the step's time.
- **The wake is the line's, never the class's.** A blocking task deferred with `wake` null: the outcome's `wake` is false; its stopped asker is `next-start` and no sending is due; the same line with `wake` true is `wake` and a sending is due. A needed task deferred with `wake` null whose asker runs: `told` is `now`, the sending's `liveOnly` is true, and nothing is started when that asker has stopped before the push. The same with `wake` true: `told` is `now` and `liveOnly` is false, a notice that can wake, as a done's with the wake asked is.
- For each state of the target in D5's table (running, stopped, ended, MAWS-run with its process gone, no thread and no process), a `defer` with `wake` null and one with `wake` true: the `told` the table gives, and a decline's and a done's `told` for the same targets as they were before this child.
- `stale`, `closed`, `unknown` and `until-past` each change nothing but the kept verdict; the same line again answers the first verdict; another line under the key is `key-reused`. `until-past` for the machine's own date and for the day before it; applied for the day after.
- A second `defer` of a deferred task: the record is the second's, the outcomes are two, the first outcome and what was sent for it as they were.
- An `undefer`: `deferred` null and `updatedAt` moved; the task's outcomes have the keys they had and each one's `send`, `shown` and `retold` is what it was; the project's log holds no `tasks` notice it did not hold; `waiting --json` lists what it listed. Answered `open` for a task never deferred and for one whose day has come, the store changed in nothing but the kept verdict.
- A done, a decline, a withdrawal, the human's reopen and the asker's reopen each leave `deferred` null on a task that had one.
- **A deferral stands by the rule and by nothing stored.** With the clock moved past the day and no step made, every reader gives `deferred` null, `status` counts the task, `list` prints it among the others, and `tasks/state.json` is byte for byte what it was. A store in which an older door marked a deferred task done and the human reopened it, the record left on it: the readers give null. The same for a withdrawal the human reopened.
- The day's edge, under a zone ahead of UTC and one behind: deferred at the last second before the day, not at its first.
- Every reader prints `set` 8, on an empty board too; `deferred` on every task and every outcome, null where there is none; a deferral's outcome's `kind` is `comment` in every reader's JSON.
- `sminos task list` as text: a deferred task's row comes after every other and ends with its cell; `show`'s line and history; `waiting`'s word.
- `sminos task defer` and `undefer` with no session and with one: each path's exits and messages; `--until` that is no date is exit 2 and applies nothing; no `--until` is a line whose `until` is null.
- `status --json`: a deferred task in neither count and still in `mine`; back in both counts on its day.
- **The fourth form.** An outcome the door makes for a `defer` carries `form` 4 and is told in §39's words, for the three clauses, with a day and with none, with a note and with none; words of 1,501 code points are cut with the cut's tail; the bridge's message to a running subagent is the asker's clause in the fourth form; a `tell` of such an outcome sends the same text. An outcome marked 4 whose `deferred` is damaged is told in the first form. A done's, a decline's and a comment's notice, with files and without, are byte for byte what they were.
- The start line names a deferral `deferred t9` among other acts and alone; the ended line says `was deferred`; both for every other outcome are byte for byte what they were.
- **An older sminos is not broken** (E.f). The module of the set's version 7, over a store this branch's door wrote with a deferral whose outcome is unshown: its `remind` prints a start line that names every waiting outcome, the deferral as `commented on`; its `show` prints the task; its `list --json` parses under the version-7 schemas; its resolution of the deferral's due sending writes the first form; its door's done on the task closes it and leaves `deferred` in the store.
- Each line of `examples/invalid.json` refuses the whole call with exit 2 and fails the line's schema; each line of `examples/rejected.json` passes the schema and is refused by the door.
- The generator's `--check` holds the committed set, and the contract's test holds the commands to it, each of the grammar's four patterns matching its own examples and none of another's.
- `task --help`'s first 30 lines hold the human's help whole, with the definition in it.

**Gate.** `ci-gate` on the head, green, before the merge. **Review:** high (Verification).

### M2 — MAWS: the pin at version 8, the model, the two lines through the service, the wire's minor

**At its end.** MAWS holds the set at version 8 by its digest and reads a sminos of either side of it. A `defer` or an `undefer` line handed to the board's service reaches the door as the bytes it was given, and its verdict comes back beside the others. A read's answer says that its service takes deferrals, and a task's `deferred` reaches a window only from a reader that judged it. An app and a daemon one build apart still read each other. Nothing drawn has changed, and no count has moved.

**Touches.** `test/fixtures/task-board/` (the set, its provenance); `src/shared/task-board/model.ts`, `lines.ts`, `pin.test.ts` and their tests; `src/services/task-board/service.ts` and its test; `test/support/fake-sminos-board.mjs` and its test; `test/support/task-notice.ts` and its test; `src/shared/ipc/wire.ts` (the minor and its history's words), the generated `wire-manifest.json`, `src/shared/ipc/schema/task-board.ts` where an answer's shape is restated, and whatever else the wire's tests name for a moved minor.

**Interfaces.** Exposes §41. Consumes §38 and §39 through the pin.

**Decisions.** L14 to L16. The set is copied from M1's merge commit by `git archive`, never from a checkout's files, into a directory emptied first (Concrete Steps). The service drops `deferred` after the answer is parsed and before anything else reads it, in the function that already reads the reader's `set`; a task read alone (`task()`) follows the same rule by its own answer's `set`. `defers: true` is set by the service on every answered read, whatever the sminos beneath it: it says what the service does, and the door's version is the `set`'s to say.

**Does not touch.** Any component, store or host. `boardCounts`, `boardItemsOf` and the watch. The page's routes and their checks. `src/endpoint/`. The waker, but for types that follow the model: an outcome's `deferred` changes nothing of what it acts on.

**Proves.** E.l, and E.k at the model. Its tests pin:

- The digest recomputed over the copy is the provenance's; every example and every fixture line of the pin parses under the model, the two new acts' among them; `readLine` takes the pin's `defer` and `undefer` lines and refuses each line of `examples/rejected.json` and of `examples/invalid.json`.
- A snapshot from a sminos of version 7 parses and none of its tasks is deferred; one of version 8 keeps a task's and an outcome's `deferred`; one from a version 7 reader over a store a version 8 command wrote, its tasks and their outcomes carrying `deferred` and the answer `set` 7, comes out of the service with no task and no outcome carrying it.
- A `defer` line handed to `act` reaches the stand-in as the bytes given and its verdict is in `deferred`; a call of a comment, a reopen, a defer and an undefer answers each in its own list, in its lines' order; a call with neither new act has no `deferred`.
- With the stand-in playing version 7, a `defer` line is `refused` and the store's bytes do not move.
- Every door step of the pin at version 8 replays through the stand-in to the pin's `stdout` and `after`; with `FAKE_SMINOS_BOARD_TODAY` moved past a fixture's day, the stand-in's readers give that task no `deferred` and write nothing.
- Every answered read carries `defers: true`.
- `readLine` refuses a `defer` whose `until` is a day the calendar does not have, and takes one whose day is long past: that one is the door's to refuse.
- Where the pin holds H6's version too, the pin's `defer` and `undefer` lines with the pressed time are taken by `readLine` and replay; and a snapshot whose `set` is H6's alone is one whose tasks are not deferred and for which `showsLater` is false.
- The notice's reader takes the pin's fourth-form examples and none of its near misses.
- The wire's test classes the change as additive, and the cross-build suite passes with either side a build older.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page`. On the mini, through CI-opt: `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`.

### M3 — MAWS: the Later tab, Defer and Move to Open, the counts and the mark; the pictures, the owner's look, the real door; the acceptance

**At its end.** On the page and in the app the board has three tabs. A card has Defer beside Decline; a choice of its menu puts the task under Later within two seconds, with its day on the row, and the task is gone from the Open tab's count, from the Tasks row's count and the page's title, and from its session's mark. A deferred task's card says so and has Move to Open. On its day a deferred task is under Open again, and counted again. The owner has seen pictures of all of it and what they asked to change is changed. The built page and the built app have each deferred and moved back tasks through the installed plugin's door on the Mac runner, and the composite's A15 is seen on both.

**Touches.** `src/shared/task-board/counts.ts`, `view.ts`, `order.ts`, `reads.ts` and their tests; `src/shared/attention/board-item.ts` and its test; `R/task-board/TaskBoard.tsx`, `TaskList.tsx`, `TaskCard.tsx`, `memory.ts`, `words.ts`, `copy.ts`, `host.ts`, `index.ts` and their tests; `apps/sheet-page/src/board/host.ts`, `store.ts` and their tests; `R/task-board-app/host.ts`, `R/stores/task-board.ts`, `R/task-board-app/TaskBoardPage.tsx` and their tests; `apps/sheet-page/e2e/board-drawn.spec.ts` (the page's cases and pictures); `e2e/lane-a.spec.ts` (the app's); the page's rig (`apps/sheet-page/e2e/board-live.rig.ts`, `board-live.ts`, `test/support/board-live.ts`) and the app's (`e2e/board-live.rig.ts`, `e2e/support/board-app-live.ts`, `test/support/board-app-live.ts`), each gaining this child's steps in its dry mode; `apps/desk-web/src/task-board-import.test.tsx` if the components' props reach it; MAWS's `docs/tech-debt-tracker.md` for a limit accepted; this document's Progress and Outcomes.

**Interfaces.** Exposes §42. Consumes §41.

**Decisions.** L17 to L23; K43 to K52. `takesDefer` is answered from the stores' own marks, as `takesReopen` is, so no second account of a connection's generation is kept. If the page's host can be handed `takesDefer` only from a file of the page's holder (B6 needed one line of `apps/sheet-page/src/App.tsx` for `takesReopen`), that line is a sentence to the holder before it is written. The menu is `R/ui/`'s or a Radix primitive, as the board's other controls are; the date field is the platform's own. The menu's days are computed when it opens, from the surface's own clock, and sent as dates; whether a day has come is never judged on the surface (K50 draws the door's `until-past`). A Later row's ages and a card's day follow the board's own minute clock (`useNow`). The pictures are of both surfaces, each wide and narrow: the three tabs; a card's row of four acts with Defer's menu open, and with the date field shown; the menu's wake box on a stopped asker's card; the Later tab with a dated and an undated row; a deferred task's card with its note and Move to Open; a deferral in a card's history; a board over an older sminos. They are kept outside both repositories and handed to the composite's writer, who asks the owner; what the owner asks changed is changed where it lives and the pictures taken again, and B8a is not handed to the architect before the owner has said the pictures stand. The rigs' steps need no model: each rig runs them in its dry mode against the plugin installed from this repository's `main` at M1's merge commit or later, and a run whose installed `sminos task list --json` gives no `set` of 8 or more stops at its first step. They start from the shared support B6's rigs grew (the stood-in asker made a member by the plugin's own start hooks, the log's reader, the aliased evidence) and from whatever B7's leave. The first deferral is pressed while the stood-in asker's process still runs, so that the door tells it now and the project's log gains the notice. B6's support stops the stand-in before it returns (`hookMember` in `test/support/board-live-run.ts`), so that support gains a way to leave it running until the rig stops it, and to stop it at teardown whatever the run did. In the app's rig the asker whose mark is watched is an app session the rig holds, as B3's rig holds one, with one blocking task and no other; the page has no mark, and watches its title's count. **What A15 asks of the real door is seen there or the child does not close**: if the door does not read the stood-in process as running, or the app's dry mode cannot hold an app session for the asker, the executor stops and reports to the composite's writer before a rig is written around the gap. The stand-in's cases are E.i's and E.j's proof; they are not A15's.

**Does not touch.** The door, the service, the wire. The three acts of an open card, B7's attaching and B6's Reopen, but for the row they share. `BoardViewSchema`, the app's layout key and the page's stored view. `apps/sheet-page/src/views/Workspace.tsx` and every other file of the page's holder. `src/endpoint/`. The waker.

**Proves.** E.i, E.j, E.k, E.m and A15. In the shared modules' tests: `boardCounts` and `boardItemsOf` over a snapshot with a deferred blocking task; `laterRows`' order under each sort, and that a filter and the search narrow Later as they narrow Open; `takesDeferOf` over reads with and without `defers` and with `set` 7; in `memory.ts`'s tests, `press` for a `defer` with a day, with none and with each `wake`, `press` for an `undefer`, `answered` for each verdict of §38 and for none, and `again` returning the same line under the same key. In the browser suite over the stand-in staged with the pin's steps, and in `e2e:lane-a` for the app:

- With the door at 8 the tabs are three, Open and Later each with its count; a board with a deferred blocking task shows it under Later with its day, the Open tab's count without it, and the Tasks row's count and the page's title without it; the app's session row for its asker shows the session's own glyph.
- Defer's "Pick a date…", with the pin's day typed, sends nothing until "Defer" is pressed and then hands the door exactly one line: `defer`, the card's task and revision, the field's text, that day, `wake` as L19 says, a fresh UUID. Within two seconds the task is under Later, its card says it is deferred until that day, and its history reads K49's line. "No date" likewise, at once, with `until` null. The stand-in applies a step only for its own staged line, so these two are the cases it applies.
- "Tomorrow" and "Next week" each send one `defer` line whose `until` is the day the menu showed beside the choice: the day after the browser's date, and the first Monday after it. These are asserted on the request; the rigs press Tomorrow against the real door.
- **The wake is Defer's own** (L19). On a blocking task's card for a stopped asker, the card's box ticked as it is by default: a deferral sent with the menu's box untouched carries `wake` false; with it ticked, true; and a Done pressed afterwards on that card still carries true, the card's box unmoved. On a card with no box the line carries what a Done's would.
- Move to Open hands the door one `undefer` line and nothing else, and within two seconds the task is under Open, counted, and its session marked again.
- A `defer` staged `stale` draws K50's note with the note's text still in the field; one staged `until-past` draws its own; one staged `closed` leaves K15's note at the list's head.
- A deferral the stand-in was told to fail is offered again and its second line is byte for byte the first.
- **The day's turn.** With the stand-in's date moved to a deferred task's day and no line sent: within the surface's reading interval the task is under Open and counted, and in the app the Tasks row's count and the session's mark follow within the watch's interval.
- A card reached by an address whose task is deferred opens under Later; a task deferred under a card picked from the Open tab leaves the list on Open.
- A done pressed on a deferred task's card closes it as from Open.
- **The door's version and the service's word are read on the present connection** (L16). With the door at 8 a card offers Defer. The daemon restarted with the stand-in at 7: the tabs are two, no card offers Defer, a task whose store holds a deferral is listed under Open and counted, and no request carries a `defer` line. With a daemon of before this child standing in (a read's answer with `set` 8 and no `defers`): the same.
- A card whose own read is not current offers no Defer and no Move to Open (L20).
- **A lost connection hides nothing** (L16). With Later picked and a deferred task under it, the connection is dropped: the tabs are still three, the task is still under Later, and its card offers neither Defer nor Move to Open. The connection back and the first board read held: the same. That read released from a door at 8: the acts are offered again. Released instead from a door at 7: the tabs are two, the picked tab is Open, and the task is under it.
- **A draft is kept** (L23). On a deferred task's card with a note typed and a file attached, Move to Open is applied: the field and the attached file are as they were. On an open card with a note typed and a file attached, a deferral is applied: the field is empty, the file is still attached, and Defer's menu had said so.
- With the stand-in playing version 7 over a store that holds a deferral, the task's card is opened: its history draws no deferral, and its head no deferred line.

On the Mac runner, each rig's dry run, its steps Concrete Steps'.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page,e2e:desk-web`. On the mini, through CI-opt: `e2e:lane-a`. **Landing B8a's head**: hosted `static,unit,probes,e2e:sheet-page,e2e:desk-web`; on the mini `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`; and on the Mac runner, through CI-opt's gate tool, the dry runs of `e2e:board-live` and `e2e:board-app-live`, each green on the same head. **Review:** medium (Verification).

## Concrete Steps

A gate tests the committed head. Nothing here builds or runs MAWS on the owner's MacBook. The transcripts are what the milestones' tests pin; the executor corrects this section to what was built.

**M1, in this repository**, from a worktree's root.

    python3 -B sminos/tests/tasks-contract.gen.py            # writes sminos/types/tasks/ at version 8
    python3 -B sminos/tests/tasks-contract.gen.py --check    # tasks-contract: <n> cases, digest <sha256>
    scripts/bump-version.sh --plugin sminos <new-version>    # the next version above main's
    scripts/bump-version.sh --plugin task <new-version>
    scripts/bump-version.sh --since origin/main --plugin sminos
    scripts/bump-version.sh --since origin/main --plugin task
    ci-gate                                                  # GREEN <run-url>

**What M1's commands answer**, from a terminal that is no session, over a scratch `SMINOS_HOME`; the one assign is run with a stand-in session id in its environment (`CLAUDE_CODE_SESSION_ID=5eed0000-0000-4000-8000-000000000001`), and `<a later day>` is any date after today.

    sminos task assign --class blocking --title "Log in to the console"     t1 blocking "Log in to the console"
    sminos task defer t1 --until <a later day> --note "after the release"   {"v":1,"key":"…","act":"defer","verdict":"applied","task":"t1","revision":1,"state":"open","outcome":"t1.1","told":"next-start"}
    sminos task list                                                        the row of t1, ending: deferred until <a later day>
    sminos task list --json                                                 {"v":1,"set":8,"seq":…,"tasks":[{…,"state":"open","deferred":{"seq":…,"at":"…","until":"<a later day>","text":"after the release","outcome":"t1.1"},"outcomes":[{"key":"t1.1",…,"kind":"comment","wake":false,"form":4,"deferred":{"until":"<a later day>"},…}],…}]}
    sminos task show t1                                                     … created <time>, changed <time> / deferred until <a later day> … deferred <time> until <a later day> "after the release"
    sminos task status --session <the stand-in id> --json                   {…,"open":{"count":0,"blocking":0},"mine":[{"id":"t1",…}],…}
    sminos task remind --session <the stand-in id> --source resume          t1.1 / Tasks you assigned to the human: 1 open (1 blocking). / The human acted on tasks you assigned: deferred t1. Read one: sminos task show t1
    sminos task undefer t1                                                  {"v":1,"key":"…","act":"undefer","verdict":"applied","task":"t1","revision":1,"state":"open"}
    sminos task undefer t1                                                  {…,"verdict":"open",…}                                    exit 3
    sminos task defer t1 --until 2020-01-01                                 {"v":1,"key":"…","act":"defer","verdict":"refused","reason":"until-past"}      exit 3
    sminos task defer t1 --until 2026-02-30                                 exit 2: --until 2026-02-30 is no date
    CLAUDE_CODE_SESSION_ID=<the stand-in id> sminos task defer t1           exit 3: an agent's session does not complete the human's task …

**The day's turn, seen without waiting**, over the same home. The zone twelve hours behind UTC and the one fourteen ahead are always at least a day apart.

    D=$(TZ=Etc/GMT+12 python3 -c 'import datetime; print(datetime.date.today() + datetime.timedelta(days=1))')
    TZ=Etc/GMT+12 sminos task defer t1 --until "$D"            applied
    shasum tasks/state.json under the home                      <a>
    TZ=Etc/GMT+12 sminos task list                              the row of t1, ending: deferred until <D>
    TZ=Pacific/Kiritimati sminos task list                      the row of t1, with no such cell
    TZ=Pacific/Kiritimati sminos task list --json               …"deferred":null…
    shasum tasks/state.json under the home                      <a>, the same

**The pin (M2)**, run from the root of the MAWS worktree the milestone is built in, after checking that it is that worktree (`git rev-parse --show-toplevel`, and the branch `task-board-b8`). `<doperpowers>` is a checkout of this repository that holds M1's merge commit, named in full; it is only read.

    rm -rf test/fixtures/task-board/set && mkdir -p test/fixtures/task-board/set
    git -C <doperpowers> archive <M1's merge commit> sminos/types/tasks | tar -x --strip-components=3 -C test/fixtures/task-board/set
    # then PROVENANCE.md: the commit, the sminos version, the set's version and its digest, which pin.test.ts recomputes

**MAWS's gates**, from the worktree's root. The Electron groups are asked of CI-opt on the same head.

    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes,e2e:sheet-page                  # M2
    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes,e2e:sheet-page,e2e:desk-web     # M3; the head of B8a
    CI-opt, on the mini:   e2e:lane-a, e2e:supervisor-daemon, e2e:cross-build      # M2; the head of B8a
    CI-opt, on the mini:   e2e:lane-a                                              # M3

**What M2's service answers**, as its tests ask it:

    act(["<a pinned defer line>"])                         { ok: true, verdicts: [], deferred: [{ v: 1, key: …, act: 'defer', verdict: 'applied', … }] }
    act(["<a pinned comment line>", "<an undefer line>"])  { ok: true, verdicts: [<the comment's>], deferred: [<the undefer's>] }
    act(["<a defer line>"]) with the stand-in at version 7 { ok: false, why: 'refused', … }; the store unchanged
    board() over a version 8 sminos                        { ok: true, board: { …, set: 8, tasks: [{ …, deferred: { … } }] }, defers: true }
    board() over a version 7 reader of a version 8 store   { ok: true, board: { …, set: 7, tasks: [{ … no deferred … }] }, defers: true }

**M3, on the Mac runner**, with the tree built from B8a's head. Two dry runs, launched as B6's were, through CI-opt's gate tool with `--evidence`: the page's (`--gates e2e:board-live --e2e-script e2e:board-live --e2e-env 'BOARD_LIVE_DRY=1'`) and the app's (the group `e2e:board-app-live` in its dry mode). In each, the daemon is the rig's private `mawsd` over its scratch homes with the installed plugin's `sminos`, and `S` is the session id the rig made a member of the scratch project. Each step asserts what the store, the command and the surface show, and leaves one picture or text file as evidence. What an act did not make is read as B6's rigs read it: before and after, every task's outcome keys with each outcome's `send`, `shown` and `retold` (`sminos task show <id> --json`), and the project's `tasks` notices by writer and `seq` (`sminos chat --since <the run's start> --json`).

On each surface, the page and then the app:

1. The scratch's `sminos task list --json` carries a `set` of 8 or more. `S` and a second session, `S2`, are members of the scratch project, `S`'s stood-in process running; in the app `S` is an app session the rig holds. Three tasks are assigned from the rig's shell: a blocking one and a needed one as `S`, and a second blocking one as `S2`.
2. The surface lists the three under Open, the tabs reading Open, Later, Closed. In the app the Tasks row counts two blocking tasks and `S`'s session row shows the task's mark, `S` standing in Needs you; on the page the title counts two.
3. Defer's "Tomorrow" is pressed on the first blocking task's card, with a note typed. Within two seconds the task is under Later with its day and gone from Open; the count of blocking tasks is one; in the app `S`'s row shows no task's mark and `S` has left Needs you; `sminos task show --json` gives its `deferred` with that day, the task open at revision 1, and its outcome of form 4 with a notice sent for the live alone; the project's log holds one new `tasks` notice, which the notice's reader takes as a deferral of that task with that day and that note.
4. `S`'s stood-in process is stopped. Defer's "No date" is pressed on the needed task's card: its outcome has nothing sent and nothing due; no notice is added; the plugin's start hook, run for `S`, prints a start line that names both deferrals as `deferred`.
5. The rig reads the outcome keys, the sending records and the log's notices. Move to Open is pressed on the first task's card: within two seconds it is under Open, the count of blocking tasks is two, and in the app `S`'s row shows the task's mark again. Read again: no task has an outcome key it did not have, no sending record moved, the log holds no notice it did not hold.
6. The second blocking task, `S2`'s, is deferred to a day from the rig's shell and by the zone, as L22 gives it: under Later while the daemon runs under the first zone, the count one; the daemon started again under the second, the task is under Open and the count two; the store's file has the digest it had.
7. The needed task, under Later, is marked done from its card with a note: it is under Closed, `sminos task show --json` gives it no `deferred`, its done's outcome is as any done's, and the plugin's start hook, run for `S`, names the done.
8. From the rig's shell, `sminos task defer <the first task>@1 --until <a later day>` answers `applied` and exits 0, and the surface shows the task under Later within two seconds; `sminos task undefer` answers `applied`, then `open` with exit 3. The task is then revised as `S`: `sminos task defer <the first task>@1` answers `stale` with revision 2, and `sminos task defer <the first task>@2 --until 2020-01-01` answers `refused`, `until-past`; the surface still shows the task under Open.
9. The pictures of M3's Decisions.

## Outcomes & Retrospective

Pending — written when the child closes, against its purpose: what the owner can do with a task that is not for now, what remains, and what was learned.

**M1** (2026-12-04). From a terminal the owner can put a task off and bring it back (`sminos task defer`, `undefer`); a session told of it reads the fourth form or `deferred t9` at its start, and its line no longer counts the task; the set at version 8 is what B8a pins. What remains is MAWS's: the Later tab, Defer on the card, and the counts there (B8a). Learned: the high review's two rounds found only reader-side robustness and contract-precision gaps (a damaged or partial record, the schema's `set` floor, the grammar's shared `word`), none in the telling; the plan's §38 said 6 for the readers' `set` floor where the set had held 7 since B7, now corrected. The report: `docs/doperpowers/plans/2026-12-04-task-board-b8-m1-report.md`.

## For the composite's writer

Each entry is a sentence of the composite this child's work makes false or incomplete, with the replacement proposed. The composite was written with this document, so what stands here is what a milestone has yet to produce, what the owner has yet to see, and what other documents the composite's writer holds need of this child.

1. **X1, "B8's, 8 unless H6's has merged before it".** Proposed, when M1 merges: the pull request, the sminos and `task` versions, the set's number as it fell and its digest, in X1 and in the Tracking Map's row for B1's set; "The set is at version 7" moves with it.
2. **B8's Status and the Tracking Map's row**, at each landing: M1's pull request; MAWS's one.
3. **D8, "For a stopped asker Defer carries a wake choice of its own", and K45's Monday.** Both are this document's, to be seen by the owner in the pictures (the composite's "Since the approval" says so of the first). Proposed, after the look: D8 says what the owner kept, and the entry under "Since the approval" records the answer.
4. **For the hosted store's document** (B4; the same writer). Three things its children need of this child, none of which changes its design: H6's pressed time goes on the `defer` and `undefer` lines too, added by whichever of H6 and M1 merges second (L12); a `defer` pressed on the hosted page is judged for its day when its machine applies it and can come back `until-past`, which the card must say (D4); and the hub's copy holds a task's `deferred` as its machine's reader last gave it, so a copy older than the day shows the task under Later until the machine's next sync, which the slow pass of its section 3 bounds, unless H7's host judges the day against the viewer's date itself. A push at a deferred blocking task's return is not asked for (the composite's Deferred).
5. **For Fleet View's FV6.** The app's Tasks place mounts the board's components as they stand, so the Later tab and Defer come with them; the count FV6 draws at the Tasks row's place is `boardCounts`', which leaves a deferred task out.
