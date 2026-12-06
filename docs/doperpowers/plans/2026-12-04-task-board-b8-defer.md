# Task Board, B8 — defer, and two ways a task closes: execution (2026-12-04)

> **Composite:** `docs/doperpowers/specs/2026-11-27-task-board-design.md`, child **B8**. **Parent pin:** `4c3d78cb3` (the composite with R47, R49 and R50 ruled, B8's section written for all three). The child's section in the composite ("### B8: …") is its spec; D1 to D5 and D7 to D9 are its design, with D4's one door, D5's form, D3's rule that an outcome's `kind` stays one of three, and D7's predicate binding; X1 to X3 and X5 to X8 are the contracts it changes in place. This document carries the constraints, the decisions the composite left to this child, the interfaces and the milestones, and nothing of the design.
>
> **Written against:** this repository's `main` at `f149f7f41` (sminos 1.78.0, the `task` plugin 0.6.1, the published set at version 7). MAWS `master` at `6b9e3b66a`, where B6 is landed whole and B7's work in MAWS is not merged (it is on the branch `task-board-b7`); its facts below are as read on master. This document's work in MAWS starts after B7 has landed whole, and its executor reads B7's document and the card as they stand then. M4 to M6 (R49, R50) were written on 2026-12-05 against this repository's `main` at `3e49f3793` (sminos 1.89.0, the `task` plugin 0.6.4, the published set at version 8) and MAWS `master` at `49a27144c`, where B7 is landed whole, B7c among it.
>
> **Read before M1:** the composite whole; B1's execution document `docs/doperpowers/plans/2026-11-27-task-board-b1.md`, "The store's steps" and §1, §3 and §5; B6's `docs/doperpowers/plans/2026-12-01-task-board-b6-times-reopen-sort.md`, §23 and §24, and B7's `docs/doperpowers/plans/2026-12-02-task-board-b7-files-html.md`, §29 to §31, which this child extends; `sminos/types/tasks/README.md`; `sminos/tests/tasks-contract.gen.py`'s head; `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`. **Before M2**, in MAWS: B2's execution document `docs/doperpowers/plans/2026-11-28-task-board-b2-local-page.md` (its Constraints, P10 to P13, P17, P21, "The look", §7, §8, §12 to §14), B3's `docs/doperpowers/plans/2026-11-29-task-board-b3-maws-app.md` (its Constraints, §16 to §19), B6's document (§25 to §28, K19 to K28) and B7's as landed (§32, §37, its look); `src/shared/ipc/wire.ts`'s head. **Before M4:** §38 to §40 of this document as M1 built them, and M1's report (`docs/doperpowers/plans/2026-12-04-task-board-b8-m1-report.md`). **Before M5**, in MAWS: B7's document as landed (§35 to §37, its Y10 as B7c changed it) and M2's and M3's code.

After this child the owner can put a task off without closing it. Beside Decline a task's card has Defer: Tomorrow, Next week, a day picked from a calendar, or No date. The task leaves the Open list for a third tab, Later, and no longer counts as waiting on the owner: the sidebar's blocking count drops and the session that asked stops showing "Task for you". The session is told at once, if it is running, that the task was deferred and until when, in the owner's own words if they wrote a note, so that it stops waiting and plans around the day; a stopped session is not started for it and reads of it at its next start. On its day the task is back under Open by itself. Before that, or for a task with no date, Move to Open on its card brings it back. A deferred task is still open: its asker revises it, comments on it and withdraws it as before, and the owner marks it done or declines it from Later.

Nothing in use today breaks on the way. The first milestone is sminos's and ships alone. A MAWS that has not caught up, and a session still running the sminos it started with, read a deferred task as an open task the human commented on, which is less than the truth and never wrong enough to fail: no start line is lost, no `sminos task show` fails and the board stays readable. The new MAWS over an older sminos draws the board as before this child, with no Later tab and no Defer.

The child also carries two ways a task closes, which the owner asked for while it was being built (R49, R50; M4 to M6). An agent that has done a task's act marks the task done itself, with a note saying what was done: `task done t7 --note "…"`, from any session, for its own task or for one the owner handed it. Whoever asked the task is told at once, as of the owner's own done, in a notice that says another session did it and where its note is read. Any session can put a done task back on the board, saying why, and whoever asked it is told that too, without being woken for it. The board says who closed a task: "Done by" and the session's name on the Closed row, on the card and in its history. And the owner can dismiss a task that is done already and whose agent knows it: Dismiss, beside Done, closes it with nobody told, no notice and no wake, and the Closed row reads "Dismissed".

These ship the same way as the deferral. M4 is sminos's and ships alone. An older MAWS, and a session still on the sminos it started with, read a task a session marked done, and a dismissed one, as a task the owner marked done: less than the truth, and nothing fails. The new MAWS over an older sminos has no Dismiss.

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-04) This document written against the composite at `1c04dee26`, this repository's `main` at `f149f7f41` and MAWS `master` at `6b9e3b66a`, and self-reviewed.
- [x] (2026-12-04) The independent review of this document's milestones by `doperpowers:adversarial-reviewer`: ten findings, all taken, none dismissed; it found nothing against the three kinds, the rule for a deferral an older writer left, D7 untouched, the command line or the help's 30 lines. What moved: Later is drawn from the read a board shows and only sending needs the present connection, so a lost connection hides no task (L16, K43, §42); Move to Open takes nothing of a card's draft and a deferral takes the note alone (L23, §42); the rigs keep the stood-in asker alive across the first press, give the marked session one blocking task, and stop where the real door cannot show what A15 asks, with A15's refusals read at the command line (M3, Concrete Steps; the composite's A15); MAWS's model holds `until` to a calendar day, so the pin's rejected lines stay refused (§41); a deferral whose line asked for the wake sends a notice that can wake, as any act's (L7); the pressed time goes on the two new lines in either order of the merges (L12); the service drops an outcome's `deferred` with its task's (L14); Closed keeps no count (K43); the version-7 proof must be seen to run (M1).
- [x] M1 — sminos and `task`: the deferral in the store, the door's `defer` and `undefer`, the readers, the command line, the notice's fourth form, what agents are told; the set at version 8. (2026-12-04) Built on branch `task-board-b8-m1` from `main` at `6bc0a99a3` (which holds #742), commit `5d558494b`: sminos 1.79.0, `task` 0.6.3, the set at version 8 (H6 had not merged), 74 cases, digest `e6aa0063ec784e88f82d027e030aac5a989d22744e1a63381dd8077fd161173c` (after the review's folds). The behaviours of M1's Proves are in a new suite, `T/test_task_defer.py` (run in `suites-c` beside `test_task_files.py`), with the telling's in `T/test_tasks_telling.py` (`FourthForm`, `Deferral`). E.f's older sminos is the scripts of `6bc0a99a3` taken by `git archive`, run once in this checkout, not skipped. The high review's seven findings were all taken (the points above beginning "An outcome's `deferred`" to "E.f's proof"). Its second round's three were taken too (a record missing `at`, `text` or `outcome` is no deferral; §38's floor corrected to 7; the test's files closed); the review then converged. Merged as pull request #747 (merge `868b637f0`, 2026-12-04), released as sminos 1.79.0 and `task` 0.6.3; the set's version 8 is what M2 pins.
- [x] M2 — MAWS: the pin at version 8, the model, the two lines through the service, the wire's minor. (2026-12-05) Built on MAWS branch `task-board-b8` from master `49a27144c`, commits `9f6f6583c` to `4ebfec5d6`: the pin copied from `868b637f0` (set 8, digest `e6aa0063…`), the wire at minor 79 (B8's one minor, 81, at its landing: master took 79 and Peers 80). Green on hosted runners alone: `static,unit,probes,e2e:sheet-page` (run 47585426406), `e2e:lane-a` and `e2e:supervisor-daemon` on GitHub's hosted Macs (run 47587248970), `e2e:cross-build` added by the gate's plan for the moved minor and run on a hosted Mac; nothing owed to the mini. The task review's one Important finding (the notice reader took year 0000) and one Minor (a deferral's verdict held to its own act) were fixed (runs 47589784543 red, 47589768498 green); the review then approved.
- [x] M3 — MAWS: the Later tab, Defer and Move to Open on the card, the counts and the mark; the pictures, the owner's look, the real door; the acceptance. (2026-12-05) Built and reviewed on `task-board-b8`, commits `f8cd0d9e6` to `2af906d34` and the review's fixes `bdaa21a5b` to `f2c13d69e` (after M5 and a merge of master with the hosted store's H3). Green on the hosted gates: `static,unit,probes,e2e:sheet-page,e2e:desk-web` (run 47609953280, unit rerun 47611551946) and `e2e:lane-a` on a hosted Mac (run 47609947447). The task review's Important finding (both rigs read `task revise`'s line as a verdict) and three Minors were fixed; with them the card's wide and narrow layouts now keep one element (the cause of B7's lane-a flake at its picture case, a visible reload of the card's pictures when the window crossed 900 px). Recorded: the built app's case of a set-8 read without `defers` (the page and the app's store prove it), the files' sizes. The owner's look and the rigs' dry runs were taken with M6's, in one set and one run each (the writer's call): the look approved (t53, below), the dry runs green on the mini at `5f0751c32` (2026-12-06; the page's steps 1 to 45 evidenced with nothing spent, the app's in 17.6 minutes).
- [x] (2026-12-06) The owner's look at the combined pictures (M3's and M6's, MAWS `task-board-b8` at `902867c38`; 32 on one page, 66 in all, kept outside both repositories): their task t53, marked done with "yes this is good". The pictures stand as they are; nothing was asked changed. This settles E.m and E.w's look, and the composite's "For the composite's writer" items 3 and 6 (D8's wake box for Defer, K45's Monday, K53's place for Dismiss and its rule for a file) as drawn.
- [x] Landing B8a (M2, M3). Carries M5 and M6 too, by the writer's call. (2026-12-06) MAWS pull request #1103 opened at `c0a6c9a4f` for the architect's landing; the rigs' dry runs green on the mini at `5f0751c32`, the hosted gates green (Linux 47667472122 and 47671455980, the Mac's lane-a 47667491936). Its whole-branch review at medium converged after two fix rounds and one product fix lane-a found (the board's watch told a window "off" after a daemon restart until its first read finished). Then master `4e70c09e9` merged in (`70df654fb`; the wire's two minors renumbered 80 and 81 over master's 79), and a second product fix lane-a found: `taskBoard.state` is answered only once the switch has answered (a daemon just started had answered off, drawing the board off for a moment and dropping the person's tab), `254532e5a`, and its review's wave (an off answered at once, not after the home), `98c4be771`: the hosted gates green there (Linux 47695215489, the Mac's lane-a 47695219056, its restart cases first try), as at `254532e5a` (Linux 47685073709; lane-a 47685056686 and 47687682015). At the architect's asking, master `a74b6cdc7` (the acc14 fix and its bundle guard) and then `248818f8b` (Peers, which took minor 80) were merged in, and B8's two minors folded into one, 81 (`1f6acbf3f`): class 1a green (run 47702938775), the hosted Mac's lane-a (47702891958, its restart cases first try) and `e2e:cross-build --peer-exact c0e29891` (47702926281), nothing owed to the mini. Merged into master as `7cbe1007d` (2026-12-06); master's wire minor is 81.
- [x] (2026-12-05) The owner's two rulings on how a task closes (the composite's R49 and R50), to be built with this child: M4 to M6, L24 to L42, K53 to K59, §43 to §47 and the acceptance's clauses E.n to E.w written against the code at the pins above, and self-reviewed.
- [x] (2026-12-05) The independent review of M4 to M6 by `doperpowers:adversarial-reviewer`: ten findings, all taken, none dismissed; it found the split sound, `target_of` the right test of whose done it is, the door's refusal intact and an installed MAWS and a version-8 sminos unbroken by a well-formed store. What moved: the fifth form quotes nothing of the session's note, since a notice is written with the machine's reach and a subagent is handed it under the desk's line (L29; the composite's D5); a closing that makes no outcome is also kept in a list on the task, which a version-8 reopen leaves in place, where a member of the reopening comment would have been lost (L31, §43); `task done` is waited for past the front's 30 s (L41); one closer's shape for both repositories, and a `by` that does not read is the human's on every reader (§43, §46); the rigs' steps are A16's, with a third session, a dismissal from Later and a session's reopen of a dismissed task; the rigs' guard of the installed set is fed each later version by its digest; the contract test's rule that every outcome has a door's verdict, MAWS's page rig's older case that expects a session's done refused, and M2's stale proof for H6 are named for change; K58's sentence is held to a door that takes any session's reopen. A second round on the fold found the design converged and five corrections, all taken: the front puts no bound at all on `done`, since no one number covers a wake (L41); E.t's older sminos is M1's merge in either order; the contract's test tells a held session's done from one a step made; an entry of `closings` has one decoder on both sides, a dismissal winning over a maker (§43, §46); the rigs see a done with no note refused and the text `show`, and read their baseline after a Defer has settled. Review stops here.
- [x] (2026-12-05) A ruling of the composite's writer's on this document as reviewed: another session's reopen is told to the asker, in a sixth form that quotes nothing, and never wakes (L42; §43, §44; E.p, E.s; M4's proofs and the rigs' steps). No review round follows it, by the writer's word.
- [x] M4 — sminos and `task`: a session's done, any session's reopen, the door's `dismiss`, the readers, the command line, the notice's fifth form, what agents are told; the set at version 9. (2026-12-05) Built on branch `task-board-b8-m4` from `main` at `e29f99e69` (H6 had not merged), commits `b4fb850b5` to `e33af7ae8`: sminos 1.90.0, `task` 0.7.0, the set at version 9, 108 cases, digest `34033dc1b63778cda1faef795e83fdadc8ade5aa728caefa2dcd75356eb4facc`. The behaviours of M4's Proves are in a new suite, `T/test_task_closers.py`; E.t's older sminos is the scripts of `868b637f0` taken by `git archive`, run once in this checkout, not skipped (`test_task_closers.py -v OlderSminos`). Its task review and the pull request's high review ran together; their findings were all taken but one minor recorded (the file sizes): `reopen` unbounded in the front (L41, L42 and §45 revised), a refused session step keeps the pair it bound, one reading of a `closings` entry that the reader's schema always takes and `show` always prints (§43 revised), the words harness telling a session's done from the human's, and two wordings; a second round's two (a lone surrogate in an entry's note, a second past 59) were taken too, and the reviews then converged. `ci-gate` green on `e33af7ae8` (run 47595158240). Merged as pull request #780 (merge `3c1175424`, 2026-12-05), released as sminos 1.90.0 and `task` 0.7.0; the set's version 9 is what M5 pins.
- [x] M5 — MAWS: the pin at version 9, the model, the `dismiss` line through the service, the wire's minor. (2026-12-05) Built on `task-board-b8` after M3 (by the writer's call), commits `8742bcc07` to `c11598217`: the pin copied from `3c1175424` (set 9, digest `34033dc1…4facc`), the wire at minor 80 (folded into M2's at its landing: B8 holds one minor, 81). Green on hosted runners: `static,unit,probes,e2e:sheet-page` with the plan's own `e2e:cross-build` (run 47604323130), `e2e:lane-a`, `e2e:supervisor-daemon` and `e2e:cross-build` on GitHub's hosted Macs (run 47604326460). The task review's one Important finding was recorded, not fixed (below); the review is otherwise clean.
- [x] M6 — MAWS: Dismiss on the card, who closed a task on the Closed row, the card and its history; the pictures, the owner's look, the real door; the acceptance. (2026-12-06) Built and reviewed on `task-board-b8`, commits `e271246e5` to `902867c38` and the review's fixes `9c487c411` to `1c5de1cb6`, then a merge of master (`b2a0eff31`, holding the architect's fix of the A12 spine flake). Green on the hosted gates: `static,unit,probes,e2e:sheet-page,e2e:desk-web` (run 47623527597), `e2e:lane-a` and `e2e:cross-build` on a hosted Mac (run 47623516577). The task review's findings were taken (the rigs' two-second clocks time the row and the card, not the counts; the rigs' acceptance shared; the page's host gates the line it keeps) but one recorded: the built app's case of a read with `set` 9 and no `dismisses`, since B8a lands M2 to M6 as one, so no daemon of B8a ever ships, and the app's store proves the reading. The owner's look is above. The rigs' dry runs, with M3's, green on the mini at `5f0751c32` (2026-12-06).
- [x] Landing B8b (M5, M6): not cut; M5 and M6 land in B8a (the writer's call, M4 having merged first).

## Words this document adds

The composite's Terms (deferred, deferral, Later among them), B1's words, B2's, B3's, B6's and B7's keep their meaning here. Added:

- **A deferral stands** while the readers give it: its task is open, nothing has closed the task since it was made, and its day has not come (§38).
- **The machine's date**: the local calendar date of the machine the store is on, as the reading process's own zone gives it.
- **Version 8**: the version of the published set this child's M1 published (pull request #747).
- **Version 9**: the version this child's M4 publishes. It is 9 unless B4's H6 (this repository's #723) has merged first; then it is 10, and every "9" in this document reads 10, the constant `SET` and MAWS's `SET_DISMISS` among them (L12).
- **A session's done**: `sminos task done` run inside a session (R49). **Its own done**: one whose session is the task's target when it is applied, so that nobody is to be told; **another session's done**: any other.
- **The closer**: the session a session's done records, as `{thread, session, alias, project}` (§43).
- **An older sminos**: here, one whose readers give no `set`, or one under version 8; in M4 to M6, one under version 9. **A daemon of before this child**: a `mawsd` built before B8a, which a newer app can be connected to (L16).
- **CI-opt**, **the architect**: as B6's document names them.

Interface sections are §38 to §47, on from B7's §29 to §37. Decisions are L1 to L42. The look's settlements go on from B7's as K43 to K59. `S/` is `sminos/skills/sminos/scripts/`, `T/` is `sminos/tests/`, and in MAWS `R/` is `src/renderer/src/`.

## Verification

- This document: its design is the composite's section, which the owner's three answers and the composite's approval cover; its milestones get one independent read for buildability by `doperpowers:adversarial-reviewer`, folded (Progress). It is reviewed no further: the milestones' task reviews take it from here.
- Each milestone: the task review of doperpowers:subagent-driven-execution at its boundary. M1 (the set M2 pins) and M2 (the model and the service M3 reads) are reviewed before anything consumes them, and so are M4 (the set M5 pins) and M5.
- The branches, through doperpowers:review-code: M1's pull request and M4's at **high**; landings B8a and B8b at **medium**. M4 lets a session close a task, and decides whether and to whom that is told and whether a stopped thread is woken for it: the same table as M1's, reached by a new caller. M1 changes `told_of`, the table that decides whether and to whom a notice is sent, and how an outcome's wake is resolved: a mistake there wakes a thread the owner said to leave, or tells nobody (the composite's rule for B1's M2 and B6's raised rung). B8a and B8b decide nothing of a sending and start no process; a diff of either that touches anything under `src/mawsd/sheet-page/` raises it to **high** (B2's rule for its own landings).
- No gate calls a model, and no paid run is planned. What is therefore not seen before the child closes: a fourth-form notice in a real asker's conversation (its text is M1's tests' and the set's fixtures'; A15 asks for the notice in the project's log, which a rig reads). It can be witnessed later for two short turns of a model, with the owner's yes; it does not block. The same holds for the fifth form: M4's tests and the set's fixtures hold its text, A16 reads it in the project's log, and a stopped asker woken by another session's done is M4's tests', not a real session's.
- The look: the owner's eye, on pictures of the built board at M3 and again at M6. No review by an agent stands in for it.
- M4 to M6 as written: one independent read for buildability by `doperpowers:adversarial-reviewer` (Progress).

## How it lands

Four pull requests, two in each repository.

| landing | where | holds | waits on | what a user has after it |
|---|---|---|---|---|
| M1 | this repository, a worktree's branch from `main` | M1 | nothing: neither B7's unlanded work in MAWS nor H6 | from a terminal: `sminos task defer` and `undefer`, a deferred task said so in `list` and `show`, the terminal's line no longer counting it, the asker told in the fourth form; a MAWS not yet caught up lists the task under Open as before |
| B8a | MAWS, branch `task-board-b8` from master | M2, M3 | M1 merged and released (the pin is cut from its merge commit); B7 landed whole; the owner's look at the pictures | the Later tab, Defer and Move to Open, on the app's board and the local page; the count and the mark without deferred tasks |
| M4 | this repository, a worktree's branch from `main` | M4 | nothing: neither B8a nor H6 | from any session: `task done t7 --note "…"` and `task reopen` of any done task, the asker told of the done in the fifth form and of the reopen in the sixth; from a terminal: `sminos task dismiss`; `sminos task show` saying who closed a task; a MAWS not yet caught up draws each as a done by the owner |
| B8b | MAWS, branch `task-board-b8b` from master | M5, M6 | M4 merged and released (the pin is cut from its merge commit); B8a merged, since both change the card's row of acts; the owner's look at the pictures | Dismiss beside Done; "Done by" and the session's name, and "Dismissed", on the Closed row, the card and its history, on the app's board and the local page |

In this repository: the pull request raises the sminos plugin's version and the `task` plugin's (`scripts/bump-version.sh --plugin sminos <new>`, `--plugin task <new>`, each checked with `--since origin/main`), in the commit that changes each; `ci-gate` is green on its head, its body ends with the session line, and it merges when its review is clean. In MAWS the landing follows B6's steps ("How it lands" there): its gates green on its head, its branch review clean, one line to the architect, and the architect merges. Where master moved under the branch, the branch takes master and the gates run again. The collisions known: the wire's minor (L15, L35); in this repository, the set's version number, which H6 also takes (L12).

**The order.** M4 waits on nothing and is cut first, ahead of H6's tasks gate where the composite's writer can order the two, so that this child's two versions of the set are 8 and 9 and H6 takes 10 (L12). M2 and M3 run in MAWS beside it and pin version 8, from M1's merge commit, whatever `main` holds by then: a pin is cut from a named commit, and M2's model reads version 8's shapes alone. M5 moves the pin to version 9. The rigs know an installed set by its digest (the facts of MAWS's code): a rig of B8a run after M4 has shipped lists version 9 and its digest in `LATER_SETS` first, and a rig of B8b run after H6 has shipped lists H6's, each in the landing that meets it. B8b follows B8a, so the owner sees the card's row of acts twice, with Defer and then with Dismiss. Should M4 be merged and released before M3's pictures are taken, the composite's writer may have M5 and M6 built on B8a's branch and shown in the same pictures, one look and one landing; that is the writer's call at M3's start, and nothing in M5 or M6 changes with it but the branch and the pictures' count.

**The writer's call** (2026-12-05, at the dispatch of M2 to M6). M4 and M2 are built at once, so the set goes 8 → 9 before H6's tasks gate takes 10. If M4 is merged and released before M3's pictures are taken, M5 and M6 are built on B8a's branch (`task-board-b8`), and one set of pictures shows M3's and M6's parts together, so the owner looks once; B8a then holds M2, M3, M5 and M6 and is one landing, and B8b is not cut. Otherwise B8a lands as the table says, with M3's pictures alone. M4 merged first (#780, before M3's pictures), so M5 and M6 are built on `task-board-b8` after M3, and B8a carries all four. Nothing of MAWS is built or run as the app on the owner's Mac; a Mac group runs on GitHub's hosted Macs or, asked of the writer first, on CI-opt's mini (its no-start windows 06:13–07:00Z and 22:30–23:50Z). No paid live run without the owner's yes.

## Constraints on every milestone

**Binding inheritance** (the composite).

- **One door** (D4, X2). A `defer` and an `undefer` are lines handed to `sminos task act`. No surface computes a verdict, judges a day or writes a deferral, and nothing in MAWS opens anything under the sminos home's `tasks/`.
- **The notice's form** (D5, X6) is the set's grammar's, composed by one function. MAWS writes no text to any session and parses none.
- **An outcome's `kind` is one of three** (D3). A deferral's outcome is stored with the kind `comment` and says what it is by a member of its own. No list an installed reader holds closed gains a value.
- **The three-day rule's predicate is not touched** (D7): `keeps` and `_holds` read a task's state and class as they do, and a deferred blocking task holds its thread.
- **An undefer and a day that comes tell nobody**: no outcome, no notice, no start line, nothing made due.
- **The door refuses every session** (D4), after M4 as before: `sminos task act` and every command that makes one of its lines. A session's done is no line of the door. It is a verb, applied in a step of its own that records the session.
- **A task's state, the manner of its closing and an outcome's kind keep their values** (D3). A session's done and a dismissal are a `done` task with a `done` closing, each said by a member of its own.
- **A session's done or reopen of its own task, the human's reopen and a dismissal tell nobody**: no outcome, no notice, no start line, nothing made due. Another session's done and another session's reopen are told by D5's table, and by nothing else; a reopen's outcome never asks for a wake.
- **Revise and withdraw stay the asker's** (D2): `is_asker` and its two callers are not touched.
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

For M4, read at `main` `3e49f3793`:

- **`done` is the human's alone today, and `reopen` is the asker's.** `cmd_done(a, act)` opens with `refuse_session()`, which raises exit 3 with `IN_SESSION` ("an agent's session does not complete the human's task: …"); `T/test_tasks.py` and `T/test_task_defer.py` assert those words. `cmd_reopen` and `cmd_comment` are each two verbs by `caller()`: the human's makes a line through `human_act`, the session's runs a step of its own. The session's `cmd_reopen` calls `_the_askers(st, t, session, "reopen")`, refuses a task whose state is not `done`, sets `closed` to null without keeping it, and writes a comment entry `{n, seq, by: {session, alias, agent: null}, at, text, outcome: null}`; only the human's `_reopen` keeps the closing, in `reopens[].was`. Every sminos installed today reopens that way, and a session keeps the sminos it started with. Each changes the task in place, so a member of the task it does not know survives its reopen.
- **A closing is `{how, seq, at, text}`**, written by `_act` (a done's and a decline's) and by `cmd_withdraw`. The set's `state.schema.json` holds `how` to `done`, `declined`, `withdrawn`, and a task's `state` to those and `open`; MAWS's `ClosedSchema` holds `how` to the same enum, where one unknown value fails the whole board's parse. The schema's objects are open: a member it does not name passes.
- **`history()` prints a done from its outcome**, `done  <time>  "text"`, and prints a closing only where it is a withdrawal, from `closed` and from each `reopens[].was`. So a done with no outcome prints nothing there today. `show_text`'s second line ends with the task's state. `row()` has no cell for how a task closed.
- **The sending needs no terminal.** `send(task_id, key, memo=None)` resolves a due sending through `_notice`, which calls `sminos.board_notice(session, project, text, live_only)`. That function is not `cmd_say`: it asks nothing of its caller's environment, appends under the machine's own writer (`writer_id()` with no session) and delivers as a sender's own call does, waking a stopped thread where the notice may wake. A process inside a session can call it, as a session's `sminos say` to a stopped thread already wakes that thread from inside a session. `door_line` is what calls them today: after `apply_line`, for each entry of `MADE`, `send` where the verdict's `told` is `now` or `wake`, and `write_ended_line` where it is `ended`.
- **A notice is written with the machine's reach, and the bridge puts the desk's line before it.** `board_notice` hands `say_appends` no writer session, so the audience module (`stream_for`) bounds the event by its recipient's audience alone; a session's own `say` is bounded by the writing session's too. `send` tells a running subagent that asked through the bridge's `tell` op, which sets `TELL_LINE`, "From the person at the desk, not from your coordinator:", before the text (`sminos/hooks/mods/bridge-agent-ops.tsx`; this repository's #667). So no notice may carry a session's words (L29).
- **A wake is launched inside the sending.** `board_notice` delivers as a sender's own call does, and for a stopped thread that launches `claude --bg` and waits for it (`run_claude_bg`, bounded by `SMINOS_LAUNCH_TIMEOUT`, 300 s; seconds in practice). `task`'s front runs every `sminos task` verb under one bound, `sminos_client.TIMEOUT`, 30 s, and answers exit 1 past it (`task/cli/human.py`, `run`). No verb of the front sends anything today.
- **The contract's test holds every outcome to a door's verdict** (`T/test_tasks_contract.py`: each outcome of a fixture's `after` is matched to the verdict of a human's line, and its example test indexes that verdict). Another session's done makes an outcome with no verdict.
- **`told_of(target, task, line, outcome)` reads two members of the line**, `act` and `wake`, and nothing else of it; `_act` resolves a done's `wake` as the line's, else whether the task is blocking.
- **The start line is two sentences at most**, `count` and `acted`, joined by a line feed, each only when it has something to say (`start_line`); `start_of` names the first `START_NAMED` (20) waiting outcomes by `seq` and counts the rest in `more`.
- **`notice_text` writes the second, third and fourth forms only for exactly their integers** and the first for any other `form`, a newer door's among them, in the outcome's kind's words: for a kind of `done`, "The human marked t7 done".
- **`task`'s dispatch knows the human's board's verbs by name** (`task/cli/human.py`): `ONLY_HUMAN` maps `assign-human`, `revise`, `withdraw` and `reopen`, and `run` exits 2 for `revise`, `withdraw` or `reopen` given a ticket's number. `done` is no verb of the ticket board, whose word is `close`. The help is 30 lines, held there by `task/tests/test_human.py`.
- **The words in the harness are at `words-v8/`** (`DEFAULT_WORDS`), and `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md` has a section for each version since B5's.
- **A fixture can stand in a running session.** A `case.json`'s `world` names the sessions a process holds, each one's project and alias, and each notice the step sends, with whether it is for the live alone; `session` is the caller's `CLAUDE_CODE_SESSION_ID`. A fixture with no `world` sends nothing (the set's README, "Reading the fixtures").

In MAWS, at master `6b9e3b66a`:

- **MAWS parses what it reads openly and what it sends exactly** (B2's §7): a member the model does not know is dropped; `BoardActLineSchema` is the closed, strict set of lines a surface may send, and `readLine` takes a text only when it is the compact form of its own parse. `BoardVerdictSchema` is a union whose members name their acts; the wire takes a changed union for a break and a new optional property for an addition (B6's W12), which is why a reopen's verdict rides `reopened`.
- **Two functions decide what counts as waiting.** `boardCounts` (`src/shared/task-board/counts.ts`) gives the open and the blocking counts to the watch (`src/services/task-board/watch.ts`, whose state the Tasks row draws), to the list's head (`R/task-board/TaskList.tsx`) and to the page's title (`apps/sheet-page/src/views/Workspace.tsx`, the page's holder's file). `boardItemsOf` (`src/shared/attention/board-item.ts`) makes a session's mark from each open blocking task whose target has not ended. Each takes the tasks alone, with no `set`.
- **The watch reads the board again every 30 s whatever the store's stamp** (`BOARD_WATCH.idleMs`) and tells the windows any state that differs from the last told, its counts among it; a board that shows reads on its own shorter interval. So what changes with no write is seen with no write.
- **The list has two tabs** (`BoardTab`, `'open' | 'closed'`, in `TaskList.tsx`); the tab is the board's own state (`picked` in `TaskBoard.tsx`), derived for a card reached by an address from its task's state (R27's rule). The Open tab's rows are `openRows(tasks, view.open, search, set)` (`src/shared/task-board/view.ts`), grouped by class in `boardOrder`. A surface keeps `BoardView`, `{ open, closed }`, under a strict versioned schema (the app's layout key, the page's stored value).
- **A card has one field and one wake box.** `wakeChoice(task, memory, wakesMawsSessions)` gives the box as drawn and what a line carries: ticked on a blocking task until the person moves it (`memory.wake`, null while untouched). `press(memory, task, act, key, wake)` builds the line and holds it pending; a task with a line pending is offered that line again whatever act is pressed. The acts stand in one row: Decline, Comment, Done.
- **Both hosts refuse a new line for a task that is not current** (B2's P21), a reopen excepted (B6's W19); `takesReopen` says the door's version was read on the present connection, and B7 adds a second such word for files, with the service's own (`files: true` on a read's answer; its Y23).
- **The stand-in for sminos** (`test/support/fake-sminos-board.mjs`) plays a set's version named by a file and replays the pin's fixtures; **the rigs read a notice by the pin's own pattern** (`test/support/task-notice.ts`).

For M5 and M6, read at master `49a27144c` (B7 landed whole):

- **A closing and a comment are parsed openly** (`ClosedSchema`, `CommentSchema` in `src/shared/task-board/model.ts`): a member the model does not name is dropped, so an installed MAWS drops a closing's `by` and `dismissed`. `OutcomeSchema` likewise. A daemon a build behind its app drops them before the app sees them.
- **What became of a closed task is one function**, `closingOf(task, files)` in `R/task-board/words.ts`: the closing's `how`, `at` and `text`, and the outcome whose `seq` and `kind` are the closing's, null for a withdrawal. It already answers a done with no outcome. The card's `Closing` draws `W.closedHow[how]` ("Done by you", "Declined by you", "Withdrawn by its session"), the text, and under it `sentLine(task, outcome)` where there is an outcome; `ClosedSecond` in `TaskList.tsx` draws the same `W.closedHow` on a closed row. `W.keptDone` reads "The asker can reopen it. It is kept for 30 days."
- **The history is `historyOf(task, since, set, files)`**: an agent's comment, a person's act from its outcome, a person's reopen, and a withdrawal a reopen undid (`reopens[].was`). It skips the outcome that closed the task, which `closingOf` draws.
- **An agent's words are drawn as Markdown from B7c on** (`TaskWords` in `R/task-board/TaskMarkdown.tsx`, handed the engine session that wrote them): an agent's comment for its author, a withdrawal's note for the asker; a person's words are a plain paragraph. The daemon's provider of a session's own texts (`src/services/task-board/texts.ts`) holds, for a session, the bodies of the tasks it asked, its own comments and the notes of its withdrawals, which is what lets a path link in them open a file outside the session's folders.
- **The acts stand in one row** in `Acts` (`TaskCard.tsx`): Decline, Comment, Done at master, with Defer after Decline from M3. `busy` (a line pending or queued, or a card not current) disables each; `chosen` counts the files of the draft.
- **A verdict of an act the union does not name rides a member of its own**: `reopened`, `fileMissing`, and from M2 `deferred` (L15), each absent where the call held none.
- **The rigs hold the installed board to a set they know by its digest**: the pin's, or one of `LATER_SETS` (`test/support/board-live.ts`), each a version with its digest, which `releasedSetOk` asks before a rig's first step. B7's rigs gained version 8 there when M1 shipped. A rig that runs after a later version has shipped stops at that guard until the version and its digest are listed.
- **The page's rig holds a session's done refused**, in its step with a model (`apps/sheet-page/e2e/board-live.rig.ts`: `sminos task done … --note 'by hand'` under a session's id, expected to exit 3). From M4 that command closes the task.

## Decisions settled at authoring

Each is a choice the composite left to this child. Shapes and constants are in §38 to §47.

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
- **L12 · The set's numbers.** This child publishes twice. M1 published version 8; H6 had not merged. M4 publishes the version after the one `main` holds when it merges: 9, or 10 if H6 has merged. Whichever of M4 and H6 merges second rebases its generator on the other's set, takes the next number, adds to the README's "Versions" under it, and fits the two together. A `defer`, an `undefer` and a `dismiss` are lines of the human's, so each carries H6's pressed time exactly as a done's does, written and kept by H6's own rule: H6 adds it to `defer` and `undefer`, which merged before it; to `dismiss` too where M4 has merged first; and where H6 has merged first, M4 adds it to `dismiss`, to §43's field list, to the schemas and to a fixture of the line with the member. A session's done is no press and carries no such time. M4 is cut ahead of H6's tasks gate where the composite's writer can order them ("How it lands"), which gives 8, 9 and then H6's 10. Nothing else of this child depends on the numbers. MAWS's `SET_DEFERS` is 8 and its `SET_DISMISS` is M4's number from the pin, so a set that holds H6's version alone is a door that takes no dismissal.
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

**A session's done, any session's reopen, the dismissal** (M4).

- **L24 · A session's done is a verb beside the asker's others, not a line of the door.** `cmd_done` becomes two verbs by its caller for `done`, as `cmd_reopen` and `cmd_comment` are: from a terminal that is no session the human's line, as today; inside a session, a step of its own (`_session_done`). `decline` inside a session is refused as today. The door is not opened to sessions for three reasons: a line is what a surface sends for the human with the session's variable removed, so a line that named a session could be sent by anything as any session; a line is applied once by a key because a press can arrive twice, and an agent's command cannot; and `cmd_act`'s refusal of a session is what keeps a done from passing for the human's.
- **L25 · The closer is recorded on the closing, and on the outcome or the task's own list, whichever the closing has.** `closer_of(session)` gives `{thread, session, alias, project}`: the session's thread as `asker_of` reads it, the session, and its alias and project from `_membership`, each null where there is none. It is read before the step, as an assign reads its asker. The closing's `by` is what a surface and `show` read for a task that is closed now. A reopen sets `closed` to null, so who closed must also stand where a reopen leaves it: on the outcome, for another session's done, which the notice's composer reads too; and for a closing that makes no outcome, in the task's `closings` (L31). A closing with no `by` is the human's, which is what every closing written before version 9 is.
- **L26 · The note is required, and what is the human's is refused.** A session's `done` with no `--note`, or an empty one, is exit 2 and changes nothing. So is one with `@revision`, `--key`, `--wake`, `--no-wake` or `--attach`: a revision guards the human against a task revised under their card, a key is a press's, the wake choice is the human's by R5, and the composite gives a session's done no file (a picture goes on a comment first). The note is 1 to 10,000 characters, by `checked_text`.
- **L27 · Its own or another's is decided in the step, by the target.** With the store's lock held, `target_of(st.state, t, {})` is read once: where its `session` is the caller's, the done is the session's own and makes no outcome; else it is another session's and makes one. `is_asker` is not the test: it also answers yes for the session a `/clear` left, whose successor is the one to tell. Within a session the test cannot tell a subagent from its main loop (the composite's baseline 10), so a done by the session of a task its own subagent assigned is its own, and that subagent is sent nothing.
- **L28 · Another session's done is told by the door's table and sent by the door's sending.** The outcome is a done's: kind `done`, the note as its `text`, `wake` whether the task is blocking, `form` 5 and `by`. `told_of` is asked with the line a done with no wake choice would be (`{"act": "done", "wake": None}`), so a running target is told now, a stopped one woken where the task is blocking and has a project, a MAWS-run one whose process is gone left to the waker where the wake is true, an ended one given the ended line. Where `told` is `now` or `wake` the outcome's `send` is made due in the same step. Then, with the lock let go, the command sends as `door_line` does for a line's outcome, through one function the two share (`settle_made`, §43), and a failure there is said on standard error and leaves the sending due for `resolve_due` and the hourly duty. Nothing new decides a sending: `send`, `_notice`, `_tells` and `write_ended_line` are called, not changed, so a running subagent that asked is told through the bridge first, as of the human's done. The bridge's own first line stands before the fifth form there as before every notice (the facts above); the form quotes no session's words, so nothing of a session's stands under it (L29).
- **L29 · The fifth form says another session did it and where its note is read, and quotes nothing.** §44 fixes it. The composite's D5 gives the rule and its reasons: no notice carries an agent's text; a notice is written with the machine's reach, not the closing session's; and the bridge hands a subagent every notice under the desk's line. So the form has no words to cut and no clause of its own beyond the second form's. The composer writes it only for an outcome whose `form` is exactly 5, whose kind is `done` and whose `by` reads; one marked 5 that fails either is told in the first form, as L8 does for a fourth that does not read. It names no alias.
- **L30 · The start line names another session's done, and another session's reopen, each in a sentence of its own; the ended line gains one word.** "The human acted on tasks you assigned" would be false of either, and rewording that sentence would change it for every start. So `start_line` gains a third and a fourth sentence, each printed only when one of the outcomes it names is its kind, and the two before them are byte for byte what they were. `told_kind` gives `session-done` and `session-reopen` for such outcomes, by which `start_of` divides the named outcomes. The ended line says "was completed" of another session's done, which names nobody and is true, and "was reopened" of a reopen. The text `waiting` prints such rows as `another session marked t7 done` and `another session reopened t7`.
- **L31 · Any session's reopen is the asker's reopen without the asker's test, and a closing that made no outcome is kept on the task.** `_the_askers` is no longer called for `reopen`; everything else of the step stands, byte for byte: only a `done` task, a comment required, the 500, the revision raised, `agentSeq` moved so the human sees Updated. Whom it tells is L42's. A dismissed task is a `done` task and is reopened the same way. What a reopen must not lose is the two closings recorded nowhere but in `closed`: a session's own done and a dismissal, with the note each carries. A reopen cannot be trusted to save them, since the sminos that reopens may be any installed one, and version 8's sets `closed` to null and keeps nothing. So the step that makes such a closing also appends it to a list on the task, `closings`, which no reopen touches and every installed writer keeps as a member it does not know. The history reads the list, and reads a done that was told from its outcome, so nothing is read twice.
- **L32 · The `dismiss` line names the revision and carries a note; its step closes the task and makes nothing else.** §43 fixes the line, its checks and its verdicts. It names the revision because the human dismisses the task they read, and its verdicts are a done's without `told`. Applied: the task's state is `done`, its closing a done's with `dismissed` true and the note, the same closing appended to `closings` (L31), a deferral ended, `updatedAt` the step's time; `acts`, `outcomes`, `comments`, `agentSeq` and `seenSeq` are not touched, and nothing is left in `MADE`. It carries no `wake` and no `files`.
- **L33 · The command line.** `sminos task dismiss <id>[@revision] [--note "…"] [--key UUID]` is the door's line made by `human_act`, refused inside a session. `sminos task show` says who closed a task in its second line and in its history, in words that need no skill to read (§43): a dismissal's line says that the human dismissed the task and that nobody was told, since "dismissed" alone could pass for a refusal. `list` gains no cell. `IN_SESSION` is reworded, since "does not complete the human's task" is no longer what the refusal means, and it names the verb a session has.
- **L34 · What agents are told changes one definition and gains one verb, and the help stays 30 lines.** §45 fixes the texts. The skill's item on "Done" is replaced; the help gains `task done`, its `reopen` entry says any session's, and its `show` entry's two lines become one to make the room. `task`'s dispatch learns `done` as a verb of the human's board alone. It is a definition of an interface the owner's ruling changed and no line of guidance, so it ships on review with no run (the root `CLAUDE.md`, "Changing agent-facing text": the text it replaces has become false, and nothing with an incident or an eval behind it is weakened). The skill's description and the start guide's line do not change.
- **L41 · `task`'s front puts no bound of its own on `done` or `reopen`.** Another session's done sends from its own process, and for a stopped asker of a blocking task that launches a wake (the facts above). sminos bounds that itself: a launch by `SMINOS_LAUNCH_TIMEOUT`, which can be set, then its polls for the session, and a launch can be made twice. No number in the front covers all of it, and a front that kills the command after the step has applied it answers exit 1 for a done that was made, with a notice perhaps appended and its sending not yet recorded, which a later resolution then sends twice. So the front runs `done` and `reopen` with no timeout and every other verb under the bound it has. `reopen` joined `done` at M4's review (2026-12-05): another session's reopen sends too, and a running asker's delivery waits on that asker's delivery lock with no deadline, so a bound there kills an applied reopen with its sending still due, and a retry can append the notice twice. `sminos task done` prints `t7 done` before it sends, so the caller reads its answer at once, and a caller that stops waiting leaves a sending due for `resolve_due` and the hourly duty, late and not lost. Sending from a detached child was weighed, to return at once: it is a second way for this module to start a process, and the set's fixtures, which stand in what a step sends, could not see it.
- **L42 · Another session's reopen makes an outcome of a comment's kind, told in a sixth form to a target that runs, and never wakes.** The composite's D5 gives the rule and why. In the reopen's step, `target_of(st.state, t, {})` is read as L27 reads it: where its `session` is the caller's, the reopen is the session's own and makes nothing, as today; else `acts` + 1 and an outcome whose kind is `comment` (D3: a reopen leaves the task open, and no installed reader knows a fourth kind), whose `text` is empty, whose `wake` is false, whose `form` is 6 and whose `by` is the closer's record of the caller; and the reopening comment's `outcome` names it, where an agent's comment has null today. `told_of` is asked with the line a comment with no wake choice would be (`{"act": "comment", "wake": None}`): a running target is told now, an ended one gets the ended line, and every other is `next-start`, since the outcome's `wake` is false. The command prints, then settles through `settle_made` as a session's done does; `_notice` marks the notice for the live alone from the outcome's `wake`, so a target that stops before the push is not started. The empty text is what keeps the comment's words out of every notice, an older sender's first form among them, and out of an older `show`'s line for the outcome. The front runs `reopen` unbounded too (L41): it launches nothing, but its delivery to a running asker can wait past any bound.

**MAWS reading and writing a closing** (M5).

- **L35 · The pin moves to version 9, and who closed a task is taken wherever it is read.** A closing's `by` and `dismissed`, an outcome's `by` and a task's `closings` are optional where MAWS reads them. Unlike a task's `deferred` (L14) they are facts of a step that no reader judges and no later step changes, and an older sminos hands them on as stored, so the service drops nothing and every consumer tests the member. Because an older reader hands on whatever the store holds, unchecked, the model reads a `by` that does not parse as absent, and an entry of `closings` that does not parse as not there, where any other malformed member fails the board's parse: who closed a task is never worth an unreadable board. The wire moves once, in M5, by its minor; if the manifest's test classes any part of the change as a break, the executor stops and reports before changing a shape.
- **L36 · One line, its verdicts beside the others, and the service's word.** `BoardActLineSchema` gains a `dismiss`; its verdict rides a new optional member of the answered branch, `dismissed`, as a reopen's rides `reopened` (B6's W12). A board read's answer says that the service sends dismissals (`dismisses: true`), for the reason L16 gives for `defers`: an app can be a build ahead of its daemon, and a daemon of B8a passes `set` 9 on and refuses a `dismiss` line in its own `readLine`. `takesDismiss` is true where a board read applied in the connection's present generation carried both that word and a `set` of 9 or more.
- **L37 · A session's note for its done is one of that session's own texts.** The daemon's provider of a session's texts (`src/services/task-board/texts.ts`) also holds, for a session, the note of each done it made: an outcome's text where its `by.session` is one of the session's engine sessions, and the text of each entry of `closings` likewise, which is where its own done stays after a reopen has undone it. That is what lets a path link in the note open as one in that session's comment does (B7c), for as long as the card draws the note.

**The drawn closing** (M6).

- **L38 · Who closed a task is one function of a closing**, `closerOf`: the human, a session with the name the board draws for it (its alias, or "session" and the first eight of its id, as an asker's), or the human's dismissal. The Closed row, the card's closing and the history's entries all ask it, so the three never disagree. The history takes a done that was told from its outcome, whose `by` is the closing's, and a closing that made no outcome from the task's `closings`. Through a daemon of before B8b, whose model drops a closing's `by` and `dismissed`, it answers the human, and the board draws "Done by you" as today.
- **L39 · Dismiss is held to a current open card and to a connection that takes it, sends the note alone, and is not offered while a file is attached.** It is offered where `canDismiss` is true (the host's `takesDismiss`) on an open card, a deferred one among them. A pending line comes first, as for every act. Its line carries the field's text and nothing else: no file, so while the draft holds one Dismiss is disabled and says why, since a file dropped in silence is something the person made and did not send; and no wake, so the card's box is neither read nor moved. An applied dismissal clears the field and the pending line.
- **L40 · The real door is shown another session's done with its asker running.** A16 reads the fifth form in the project's log. The rigs make the done from their shell under a second session's id while the stood-in asker's process runs, so the notice is sent, able to wake, and is read back from the log. A stopped asker woken by another session's done is M4's tests', where the delivery is stood in; no rig starts a session.

**What M1's building settled** (2026-12-04, the executor's; nothing here changes an interface of §38 to §40).

- The rule for a standing deferral, `deferred_of`, also passes over a record that does not read (no integer `seq`, or an `until` that is no calendar day): a reader never fails on a damaged record, and it is read as no deferral.
- The text `waiting` prints a deferral's row as `deferred t9`, chosen by the row's `deferred`, as the start line's word is.
- `sminos task defer --help`'s `--wake` and `--no-wake` say a deferral's own default (no wake), not the done's.
- An outcome's `deferred`, as the readers give it, is `{"until"}` alone where it reads and null otherwise, so a stored extra member or a damaged one never breaks a reader's closed shape; `told_kind` reads a deferral by the same test.
- The readers' schemas keep `set` an integer of at least 7 ("as it is", §38): the readers say 8, and the floor is not moved with the publication. The new acts' failure verdicts have branches of their own (a `defer` is `stale` only on an open task; either is `closed` only on a closed one).
- The grammar's `word` stays the three notice words; `deferred` is added to the start line's alternative alone, and the fourth form's day is a calendar day the reader checks after the match (the pattern cannot say it).
- E.f's proof also has the version-7 module resolve a deferral's sending left due by this door: the first form, for the live alone, recorded sent.
- The fixtures' `defer-until-past` names a day before the fixture's own clock, and the readers' fixture (`list-deferrals`) names its day that has come in 2026-11, before every fixture's clock: neither depends on the day the set is replayed.

**What M2's building settled** (2026-12-05, the executor's; nothing here changes an interface of §41).

- A defer's or an undefer's verdict is matched by its key and by the act its line carried (`ActLine.defer`, `'defer' | 'undefer'`), so a verdict of the other act under the same key is `failed`. `BoardDeferVerdictSchema` holds each act to the verdicts the door gives it (an undefer is never `stale` or `until-past`, a defer never `open`).
- `isCalendarDay` is the model's one test of a day the calendar has (year 0000 refused, as the pin's `_a_day` does); a `defer` line's `until` and the notice reader's day are held to it, and a day the model reads elsewhere is the pin's pattern alone.
- `isDeferred` is in M2's model; nothing outside tests calls it until M3.
- `waiting()` drops nothing: an older reader puts no `deferred` on a waiting row.
- `LATER_SETS` (`test/support/board-live.ts`) is empty, the pin being version 8; M3 adds version 9 and its digest there if M4 has shipped before the rigs run.
- `memory.ts`'s file-missing branch names `done | decline | comment`; a defer's or undefer's verdict is not yet found by `verdictFor`, which is M3's `answered` (§42).
- The pin's `examples/list.json` holds `t4`, a needed task deferred until 2099, which M2's board still lists under Open: three renderer and desk tests expect `t1, t2, t4, t3`, and M3 moves it to Later.
- `SET_DEFERS` and `setTakesDefer` are named exports of `src/shared/task-board/model.ts`, which the hosted store's H3 imports.
- The gate's plan runs `e2e:cross-build` on its own whenever the committed wire manifest is a minor from its peer, on a hosted Mac; `scripts/ci-gate.sh "$PWD" --runner macos --lane hosted --gates e2e:lane-a,e2e:supervisor-daemon` runs the other Electron groups on GitHub's hosted Macs.

**What M4's building settled** (2026-12-05, the executor's and the reviews'; §43 to §45 as written, with the two revisions above).

- `closer_reads` requires all four keys of a closer, each null or of its type; a missing key does not read. MAWS's `BoardCloserSchema` takes the same reading.
- `closing_entry` reads an entry only where its `at` is a time in the store's form (milliseconds and `Z`) that the calendar has, and its `text` at most 10,000 characters; MAWS's `BoardClosingEntrySchema` takes the same reading.
- A session's `done` checks a missing or empty note before the human's flags. Both session steps bind the caller's `/clear` pair before the task is looked up, and a refusal is returned from the step and raised after the store is written, so a refused done or reopen keeps the pair it bound.
- The session verbs call `settle_made` with no memo, so `send` reads the target at the push: an asker that stops between the step and the push is recorded `none` (`not-addressable`) where the human's door, which hands its memo, records `sent`. Nothing is started either way.
- A waiting row's `by` stands after `deferred` and before `target`; a reader's `closed` keeps its stored key order.
- The set's examples: `state.json`'s t14 (another session's done), t15 (a session's own done another session then reopened) and t16 (a dismissal); `list.json`'s t5 (another session's done).
- The words harness counts a session's `done` as its own write and only the human's as a door call (`measures()`'s `session_dones`).

**What M5's building settled** (2026-12-05, the executor's and the review's).

- "Read as absent" (§46's `.catch`) is done before the parse: a `z.preprocess` removes a closing's `by` that does not read, so the key is absent and not `undefined`, and maps an outcome's to null. A field's `.catch` was not used: zod 4 renders it in the wire's JSON schema as `default: undefined`, which the manifest's diff classes as a break.
- `closings` that is no array, and a closing's `dismissed` that is no boolean, still fail the board's parse: L35's leniency is for a `by` and an entry of `closings` alone. A stored `dismissed: false` parses, and `closerOf` tests `=== true`.
- `texts.ts` takes a session's done notes from outcomes of kind `done` alone.
- With the pin at 9, `LATER_SETS` stays empty and both rigs, M3's steps among them, hold the installed plugin to set 9 and its digest: sminos 1.90.0 or later.
- Accepted at review: MAWS cannot read a `closings` entry's `seq` as sminos's `closing_entry` does at the edges of damage. `JSON.parse` cannot tell a stored `1.0` from `1`, which sminos passes over, and MAWS's integers stop at the safe range, past which sminos still reads one. Only a hand-edited store holds either; through an older reader such an entry shows in MAWS's history where sminos's own `show` passes it over, and neither side fails.

**What M3's building settled** (2026-12-05, the executor's).

- `TaskBoardHost.takesDefer` is optional, absent meaning false, as `takesReopen` is; the app's store answers it (`AppTaskBoardStore.takesDefer()`, required). The page gets it through `withDefers(host, board.takesDefer)` in `apps/sheet-page/src/board/BoardView.tsx`, a board file, so the holder's `App.tsx` is unchanged; `withDefers` also holds the host's `act` to it for the two lines. Should the holder want one host shape: "`pageBoardHost` could take `takesDefer: board.takesDefer` directly, and `BoardView` would drop `withDefers`."
- No surface guards a task's `deferred` where Later is not shown: L14 drops it under 8, and a daemon of before this child drops it in its own model.
- The date field's earliest day is tomorrow, and a day typed earlier is still sent: whether it has come is the door's (K50). A day outside the present year is written with it ("Thu, Dec 10, 2099").
- Later is filtered, searched and sorted by Open's view; no view key is added.
- A defer and an undefer never wait for files being attached; only Done, Decline and Comment queue behind them. Move to Open stands at the right of the deferred line's first row, under the head and above the body; it is hidden while a line waits for Send again and disabled while one is sending or the card is not current. An undefer answered `open` adds no note.
- A row's second line is one row of parts: its age gives way first and wholly, then who asked; the due date and the day never shrink.
- The card keeps one element across the board's wide and narrow layouts (it was built in two trees, so crossing 900 px rebuilt it).
- The rigs' terminal commands (assign, defer, undefer, revise, show, the start hook) are one sequence in `test/support/board-live.ts` that both rigs call; `revise` is read by the line it prints, `tN revision 2`.
- The pictures are taken by `board-drawn.spec.ts` and lane-a under the gate tool's `--evidence`, and kept outside both repositories.

**What M6's building settled** (2026-12-06, the executor's).

- `TaskBoardHost.takesDismiss` is optional, absent meaning false, as `takesDefer` is; the page gets it through `withDismisses(host, board.takesDismiss)` in `BoardView.tsx`, around `withDefers`, and the app's store answers it (required). Both of the page's gates judge the line kept under a key, not the line proposed, so a kept line goes out as it was or not at all.
- Dismiss is disabled for a file that is checking, attaching or staged, the same files Defer's menu counts; a refused tile is not attached and does not disable it. An applied dismissal clears the note and the draft's files, as a done does.
- `closingOf`'s `closer` is null for a decline and a withdrawal; one function, `closedHowOf`, writes the words for the Closed row and the card's head.
- A history entry for a closing draws the line on what was sent where it has an outcome (a told done a reopen undid), and closings are drawn whatever the read's `set` (L35).
- K58 is seen in the browser suites by losing the connection: a connected card at set 6 or more always offers Reopen.
- The rigs make an asker `S` of M6's own, beside M3's (whose blocking task stays open), and give `S2` and `S3` distinct first eight characters so their "Done by" names differ. A session's note in the app is drawn under `[data-task-words]`.
- `LATER_SETS` lists version 10 (B10's M1, digest `30c6d68e…93fc`): the mini's installed sminos 1.92.0 is at 10, and nothing set 10 adds changes what the rigs read. Every set shipped above 9 is listed before the final dry runs; version 11 (B9's M1, #792, digest `a39d8ca5…cd03`) was added after them.
- The board's watch, after a daemon restart or a spine loaded again, tells the windows on as soon as the switch answers (`ffa4072d4`), and `taskBoard.state` waits for the switch's answer rather than answering an off nobody knows yet (`BoardWatch.answer()`, `254532e5a`); an off is answered at once, an on once the home is had as well (`98c4be771`). Both were lane-a's finds at B8a's head, in code older than B8; the second showed as M6's restart case losing t2's row about once a run.

## The look

The new parts follow the board's look as B2's, B6's and B7's documents settle it: today's tokens, shapes and type, the app's menus and fields from `R/ui/`, nothing styled for the board alone.

**The owner's words** (2026-12-04), verbatim: "also for task board, make 'defer' too -- sometimes I'd defer a task for later. make it next to decline." And the three answers: "Optional date (Recommended)", whose option offered Tomorrow, Next week, Pick a date, or No date; "Tell it, don't wake it (Recommended)"; "A Later tab (Recommended)", whose option read the tabs as Open, Later, Closed.

On how a task closes (2026-12-05), verbatim. On an agent's done: "Same done as yours". On who may: "Any session", with "Any session on this Mac may close any task as done, and reopen one you marked done, saying why. This suits telling some other session 'you do t12'. I won't block any other session from marking done." On a part of a task: "Comment and revise (Recommended)". And: "can we also make 'silently dismiss'? sometimes there's task that's done, and agent already know it's done, so I just clean up board without need to notify".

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
| K53 | **Dismiss stands directly before Done** in the card's row of acts: Decline, Defer, Comment, Dismiss, Done. It is drawn as Decline is, Done staying the row's one primary button, and is pressable with the field empty. Its title reads "Close it as done. Nobody is told." While a file is attached under the acts it is disabled, its title "A dismissal carries no file. Remove it, or choose Done." (L39). It asks for no confirmation: a dismissed task is reopened from its card. | the owner ("silently dismiss", beside Done by the composite); its place, its titles and the file rule by this document |
| K54 | **A closed row says who closed it.** Where it reads "Done by you" today, a task a session marked done reads "Done by ‹name›", the name the board draws for a session (its alias, or "session" and the first eight of its id), and a dismissed one "Dismissed". | the owner ("the history says who"); the name by this document |
| K55 | **A closed card's closing** says the same in its head, with its time. A session's note under it is drawn as an agent's words are, as Markdown (B7c), and under it the line on what was sent to the asker, where the done was told (B2's K13); a session's own done has no such line. A dismissal's note is the person's own and plain text, and under it one faint line: "Nobody was told." | this document |
| K56 | **In the history**, a closing a reopen has since undone: "‹name› marked it done" with its time and its note, for another session's done and for a session's own, and "You dismissed it" with its time and its note; each a line of the history where the closing itself no longer stands on the card. | this document |
| K57 | **What the door answered a Dismiss.** `stale`: B2's K12 note on the card, "The task changed before your Dismiss arrived, so nothing was applied. Your note is kept. Read it again, then choose Dismiss." `closed`: B2's K15 note at the list's head. Not sent: as any act (B2's P11). | this document |
| K58 | **Who can reopen.** Under a done card that offers no Reopen, the sentence reads "Any session can reopen it. It is kept for 30 days." where the read the card is drawn from carries a `set` of 9 or more, and today's sentence elsewhere: an older sminos still holds a session's reopen to the asker. | the owner (R49); the gate by this document |
| K59 | **A reopen that was told.** Under the comment of a session that reopened another's task, the history's faint line on what was sent to the asker (B2's K13), as under an act of the person's. | this document |

**What the answers do not show.** How four acts, and then five, fit the card's row at the list's narrowest, and where B7's attaching stands beside them (the pictures show the result; a row that does not fit wraps, and nothing is hidden behind a second menu); the dark theme and keyboard focus, which tokens and the components' own outline carry.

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

### §43 · A session's done, any session's reopen and the dismissal at the set's version 9 (M4)

    // tasks/state.json, a task's closing. Two members more, each optional in the store and kept by every writer.
    "closed": { "how": "done", "seq": 31, "at": "<time>", "text": "logged in with account B",
                "by": { "thread": "<uuid>" | null, "session": "<uuid>", "alias": "relay-fix" | null, "project": "<project id>" | null } }
    "closed": { "how": "done", "seq": 32, "at": "<time>", "text": "already merged", "dismissed": true }

    // the outcome another session's done makes (L28): a done's kind, with the closer
    { "key": "t7.3", "seq": 31, "kind": "done", "at": "<time>", "revision": 2, "text": "logged in with account B", "wake": true,
      "shown": null, "send": null, "endedLine": null, "form": 5, "by": { "thread": …, "session": …, "alias": …, "project": … } }

    // the outcome another session's reopen makes (L42): a comment's kind, no words, never a wake; its comment names it
    { "key": "t7.4", "seq": 40, "kind": "comment", "at": "<time>", "revision": 3, "text": "", "wake": false,
      "shown": null, "send": null, "endedLine": null, "form": 6, "by": { "thread": …, "session": …, "alias": …, "project": … } }
    { "n": 4, "seq": 40, "by": { "session": "<uuid>", "alias": "relay-fix" | null, "agent": null }, "at": "<time>",
      "text": "the console still asks for a login", "outcome": "t7.4" }

    // a task (L31): the closings that made no outcome, a session's own done and a dismissal, each as `closed` stood, oldest first.
    // Optional in the store and kept by every writer; no reopen changes it.
    "closings": [ { "how": "done", "seq": 33, "at": "<time>", "text": "ran the migration", "by": { … } },
                  { "how": "done", "seq": 32, "at": "<time>", "text": "already merged", "dismissed": true } ]

    // the door's line (X2), its members in this order
    {"v":1,"key":"<uuid>","act":"dismiss","task":"t7","revision":2,"text":"already merged"}

    // a dismiss's verdicts, their keys in the door's order
    {"v":1,"key":"…","act":"dismiss","verdict":"applied","task":"t7","revision":2,"state":"done"}
    {"v":1,"key":"…","act":"dismiss","verdict":"stale","task":"t7","revision":3,"state":"open"}
    {"v":1,"key":"…","act":"dismiss","verdict":"closed","task":"t7","revision":2,"state":"declined"}
    {"v":1,"key":"…","act":"dismiss","verdict":"unknown","task":"t7"}
    {"v":1,"key":"…","act":"dismiss","verdict":"refused","reason":"key-reused"}       // answers a key already kept; not kept itself

**The line as it is checked** (`check_line`, exit 2 for the whole call otherwise): a `dismiss` has exactly `v`, `key`, `act`, `task`, `revision`, `text`; `text` is 0 to 10,000 characters with no lone surrogate. It may carry neither `files` nor `wake`.

**A `dismiss`'s step, in its order**, after the key's own check:

| the task | verdict | what changes |
|---|---|---|
| not in the store | `unknown` | the verdict kept |
| not open | `closed`, with its revision and state | the verdict kept |
| open, at another revision than the line's | `stale`, with its revision and state | the verdict kept |
| open, at the line's revision | `applied`, with its revision and the state `done` | `state` is `done`; `closed` is `{how: "done", seq, at, text, dismissed: true}`, and the same record is appended to `closings`; `deferred` null where it had one; `updatedAt`; the verdict kept. `acts`, `outcomes`, `comments`, `revision`, `agentSeq` and `seenSeq` are not touched, and nothing is left in `MADE` |

**A session's done** (`sminos task done <id> --note "…"` with `CLAUDE_CODE_SESSION_ID` a session's id). Its arguments are checked before the store is read: no `--note`, or an empty one, is exit 2 (`a session's done says what was done: --note "…"`); `@revision` in the handle, `--key`, `--wake`, `--no-wake` or `--attach` is exit 2 (`a revision, --key, --wake and --attach are the human's, at a terminal that is no session`). The closer is read (`closer_of`). Then one step:

| the task | answer | what changes |
|---|---|---|
| not in the store | exit 3, `no task t7 on this machine's board` | nothing but a pair the step bound, as every agent's verb |
| not open | exit 3, `t7 is <state>: only an open task is marked done` | nothing but a pair the step bound, as every agent's verb |
| open, and the caller is its target (L27) | exit 0, `t7 done` | `state` is `done`; `closed` is `{how: "done", seq, at, text: the note, by: the closer}`, and the same record is appended to `closings`; `deferred` null where it had one; `updatedAt`. `acts`, `outcomes`, `comments`, `revision`, `agentSeq` and `seenSeq` are not touched |
| open, and the caller is not its target | exit 0, `t7 done` | `state`, `closed`, `deferred` and `updatedAt` as in the row above, nothing appended to `closings`, and `acts` + 1 and the outcome of the shape above: its `wake` whether the task's class is `blocking`, its `by` the closer, a sending due (`{state: "due", since, seq}`) where `told_of` gives `now` or `wake` |

After the step, with the lock let go, another session's done is settled as a line's outcome is: `settle_made(told, task id, key, target)`. The command prints `t7 done` once the step is applied, before it sends, so a failed sending changes neither the exit nor the output.

**A session's reopen** (`sminos task reopen <id> --comment "…"` inside a session): the step it has today without `_the_askers`; it reads and writes no `closings`. Where the caller is the task's target (L27's test) nothing else of the step changes. Where it is not, the step also adds `acts` + 1 and the outcome above, at the task's new revision, a sending due where `told_of` gives `now`, and writes the outcome's key as the comment's `outcome` (L42); the command prints `t7 reopened: revision 3` as today and then settles through `settle_made`. Its refusals are as today: a task that is not `done` (exit 3, `only a done task is reopened`), the 500, the human's flags (exit 2).

    closer_of(session, membership=None) -> {"thread", "session", "alias", "project"}     L25: read before the step
    closer_reads(x) -> bool               x is a dict whose `session` is a session id (`UUID`), whose `thread` is one or None,
                                          and whose `alias` and `project` are each a string or None. The one shape of a closer,
                                          which MAWS's model holds too (§46)
    closing_entry(x) -> a closing | None  the one reading of an entry of `closings`, which MAWS's model holds too (§46): x is a
                                          dict whose `how` is "done", whose `seq` is an integer from 1 and whose `at` is a time in the
                                          store's form that the calendar and the clock have (no second 60) and whose `text` is a string of at most 10,000
                                          characters with no lone surrogate (so the reader's schema admits it and `show` can print it), and it is a dismissal (`dismissed` is true) or a session's done (`by` reads).
                                          A dismissal wins where both are there, and is given without `by`: its note is the
                                          human's. A session's done is given without `dismissed`. Anything else is None
    told_kind(outcome) -> "done" | "declined" | "comment" | "deferred" | "session-done" | "session-reopen"
                                          "deferred" as today; else, where `by` reads, "session-done" for a kind of `done` and
                                          "session-reopen" for a kind of `comment` (L30); else the kind
    settle_made(told, task_id, key, target, memo=None)
                                          what door_line does for a line's outcome, moved here and called by both: send() where
                                          `told` is `now` or `wake`, write_ended_line() where it is `ended`; an exception is said on
                                          standard error (`the sending of t7.3 is left as it stands: …`) and not raised
    IN_SESSION                            "this act is the human's, and an agent's session does not make it for them: the human acts
                                          from a terminal that is no session, or from a surface (CLAUDE_CODE_SESSION_ID is set here).
                                          A session that has done a task's act marks it done with: sminos task done <id> --note \"what was done\""

    // the readers (X3): list, list --closed, list --all, show, waiting
    {"v":1,"set":9,"seq":41,"tasks":[ … ]}
    a reader's task: "closed" as stored, but its `by` given only where closer_reads and its `dismissed` only where it is true;
                     "closings" always, `[]` where there is none: the stored entries that read by closing_entry(), each given
                     as that function gives it
    a reader's outcome and a waiting row: "by" always: the stored record where closer_reads, else null

    sminos task dismiss <id>[@revision] [--note "…"] [--key UUID]      # no session; exit 0 applied, 3 otherwise

    sminos task show t7, as text. Its second line ends with the state, and for a done task says who:
        asked by planner [5eed0000], at revision 2, done by relay-fix
        asked by planner [5eed0000], at revision 2, done, dismissed by the human: nobody was told
      A session is written as an asker is (`_who`): its alias, or `[` the first eight of its session id `]`.
      In its history, by seq:
        done  2026-12-05 10:02  by relay-fix  "logged in with account B"       an outcome whose `by` reads, followed by what was
                                                                               sent for it, as for any outcome
        done  2026-12-05 10:02  by relay-fix  "ran the migration"              an entry of `closings` whose `by` reads: a session's
                                                                               own done
        dismissed  2026-12-05 10:04  "already merged"                          an entry of `closings` whose `dismissed` is true
        reopened  2026-12-05 10:09  by relay-fix                               an outcome of kind `comment` whose `by` reads: another
                                                                               session's reopen, followed by what was sent for it; its
                                                                               comment is the line above it, as any agent's
      A withdrawal is read from `closed` and from each `reopens[].was`, as today. A store in which a version-9 writer closed a task
      and a version-8 one reopened it prints the same lines: the list is where each was kept.
    sminos task waiting, as text: such rows say `another session marked t7 done` and `another session reopened t7`

In the tasks' module: `LINE_FIELDS` gains `dismiss`; `SET` is 9; `FORM_SESSION = 5`; `FORM_REOPEN = 6`; `VERBS` gains `dismiss`; the usage names it. The published set (X1) at version 9: the schemas for the store (a closing's `by` and `dismissed`, an outcome's `by`, `form` 5 and 6, an agent's comment's `outcome` no longer always null, a task's `closings`), the line (`dismiss`), the verdict (its verdicts, which the store's schema admits among those it keeps under `applied`) and the readers (`by` on an outcome and a waiting row, required and nullable; `closings` on a task, required; a closing's two members, optional; `set` as it is, an integer of at least 7); a task's `state`, a closing's `how` and an outcome's `kind` left at their values; the examples, with a task another session marked done, one its own session marked done, a dismissed one, one whose `closings` holds a closing a reopen undid, the line and each verdict; in `examples/rejected.json` a `dismiss` whose `revision` is written `2.0`; in `examples/invalid.json` a `dismiss` with `wake`, one with `files` and one with no `revision`; the grammar (§44); the README's "Versions" and readings; and new fixtures, one step each:

- a session's done of a blocking task another session asked, that asker running (`world`): the closing, the outcome with `wake` true, and one notice in the fifth form that is not for the live alone;
- the same of a needed task: the notice for the live alone;
- the same with no `world`, the asker stopped: the outcome's `send` null, nothing sent;
- a session's done of a task a subagent of another session assigned (`world`): the notice in the subagent's clause;
- a session's done of its own task: the closing with `by`, the same in `closings`, `acts` as it was, no outcome;
- a session's done of a deferred task: closed, `deferred` null;
- a session's done with no `--note`, one with `--key`, and one of a closed task: exits 2, 2 and 3, the store as it was;
- a reopen, by a session that did not ask it, of a task the human marked done, its asker running (`world`): open at the next revision, the outcome of §43's shape named by the comment, and one notice in the sixth form, for the live alone;
- the same with no `world`, the asker stopped, the task blocking: the outcome's `wake` false and its `send` null, nothing sent;
- a session's reopen of its own task, which another session had marked done: no outcome, the comment's `outcome` null;
- a session's reopen of a task its own session marked done and of a dismissed task: `closed` null and `closings` as it was;
- a session's reopen of a declined task, and a `revise` and a `withdraw` by a session that did not ask: exit 3 each;
- a `dismiss` with a note (the closing, and the same in `closings`), one with none, and one of a deferred task;
- a `dismiss` answered `stale`, one `closed`, one `unknown`, the same line twice, and another line under its key;
- the human's `reopen` of a dismissed task: `reopens[].was` holds `dismissed`, and `closings` is as it was;
- `sminos task dismiss` from a terminal that is no session, and inside one (exit 3);
- a `tell` of a fifth-form outcome, sent in the fifth form, and one that names a reopen's outcome, which is passed over, its `wake` being false;
- a `remind` whose start line names an act of the human's, another session's done and another session's reopen, and one that names another session's done alone;
- a reader's answer over a store that holds each of the three closings: `list --closed --json` and `show --json`.

The store's `version` stays 1.

### §44 · The notice's fifth and sixth forms, and the start line's sentences for other sessions (M4)

    notice-5  = "[tasks v5] Another session marked " id " done, " clause ". Its note is in the task: sminos task show " id
    clause    = the second form's (B6's §24): for the asker, a successor or a subagent's thread

    [tasks v5] Another session marked t7 done, a task you assigned. Its note is in the task: sminos task show t7
    [tasks v5] Another session marked t7 done, a task your subagent a1b2c3d4e5f60718 assigned. Its note is in the task: sminos task show t7
    [tasks v5] Another session marked t4 done, a task assigned by the conversation this one replaced at a /clear. Its note is in the task: sminos task show t4

    notice-6  = "[tasks v6] Another session reopened " id ", " clause ". Its comment is in the task: sminos task show " id

    [tasks v6] Another session reopened t7, a task you assigned. Its comment is in the task: sminos task show t7
    [tasks v6] Another session reopened t7, a task your subagent a1b2c3d4e5f60718 assigned. Its comment is in the task: sminos task show t7
    [tasks v6] Another session reopened t4, a task assigned by the conversation this one replaced at a /clear. Its comment is in the task: sminos task show t4

    start     = [ count ] [ LF ] [ acted ] [ LF ] [ others ] [ LF ] [ reopened ]      ; LF only between two parts that are there
    others    = "Other sessions marked tasks you assigned done: " id *( "; " id ) [ more ] ". Read one: sminos task show " id
    reopened  = "Other sessions reopened tasks you assigned: " id *( "; " id ) [ more ] ". Read one: sminos task show " id

    Tasks you assigned to the human: 1 open (0 blocking).
    The human acted on tasks you assigned: declined t9. Read one: sminos task show t9
    Other sessions marked tasks you assigned done: t7; t12. Read one: sminos task show t7
    Other sessions reopened tasks you assigned: t3. Read one: sminos task show t3

    the ended line's word for another session's reopen:   "tasks: t7 was reopened; the conversation that assigned it has ended. It is on the board: sminos task show t7"

`notice_text` writes the fifth form for an outcome whose `form` is exactly the integer 5, whose `kind` is `done` and whose `by` reads (`closer_reads`); for one marked 5 that fails either, the first form in its kind's words (L29); every other outcome as today. It quotes nothing of the outcome's text, and names no alias and nothing else of the closer. It writes the sixth form for an outcome whose `form` is exactly 6, whose `kind` is `comment` and whose `by` reads, and the first form for one marked 6 that fails either. The log's event, a `tell`'s sending and the bridge's message to a running subagent all reach it through the one composer.

`start_of` names the first `START_NAMED` waiting outcomes by `seq`, as today, and hands `start_line` each with its `told_kind`. `acted` lists those that are neither `session-done` nor `session-reopen`, in that order; `others` lists the `session-done` ones and `reopened` the `session-reopen` ones, each by its task's id in that order; each sentence is printed only when it lists something. `more` stands once, in the last sentence that is printed, and the id after a sentence's "Read one" is that sentence's first. With neither kind among them the start line is byte for byte what it was. The ended line for another session's done is a done's, "tasks: t7 was completed; …", and for another session's reopen the line above.

The grammar holds the six forms: the fifth's and the sixth's patterns for a reader are written beside the others by the generator's author, each with its three examples above and its near misses (a text that opens "The human", one that goes on to quote words after the clause, one whose two ids differ, and a `v6` text that says "marked … done"); the start line's rule gains `others` and `reopened`, with the example above and one of each alone; the ended line's rule gains its word.

### §45 · What agents are told, and `task`'s verb (M4)

`task/skills/human-tasks/SKILL.md`: the item that opens `"Done" is the human's word about their step` is replaced by this one, in its place; the description and every other item are unchanged:

    - Any session marks a task done once its act is done, saying what was
      done: `task done t<n> --note "..."`. `task reopen t<n> --comment "..."`
      puts a done task back on the board, whoever marked it done. Where
      another session assigned the task, that session is told of either.

`task/cli/human_help.txt` stays 30 lines. Its `show` entry's two lines become one, a `done` entry is added after `comment`, and the `reopen` entry is reworded:

      task show t7 [--json]            the task whole: its body, its comments, what was done and said, each file's path
      task comment t7 "..." | --body-file F|- [--attach F]...    a comment on an open task, its files shown under it
      task done t7 --note "..."                  mark a task done once its act is done, saying what was done (any session)
      task withdraw t7 [--reason "..."]          take back a task you assigned
      task reopen t7 --comment "..."             put a done task back on the board, saying why (any session)

`task/cli/human.py`: `ONLY_HUMAN` gains `"done": "done"`, so `task done t7 --note "…"` runs `sminos task done t7 --note "…"`, and `done` joins `revise`, `withdraw` and `reopen` in the check that exits 2 for a ticket's number; its docstring's list of the human's forms gains the verb. `run` gives `done` and `reopen` no timeout and every other verb `sminos_client.TIMEOUT` as today (L41).

`docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`'s copies of the skill and the help are brought to these texts, in a section of its own that says R49 changed the definition and nothing was run; the harness gains `words-v9/`, `words-v8/` with these edits, and `DEFAULT_WORDS` names it. `sminos task <verb> --help` (argparse's) says of `done`: "from a terminal that is no session, the human marks a task done; from a session, that session marks it done, saying what was done", of its `--note`: "a note for the asker; from a session it is required, and says what was done", of `reopen`: "from a terminal that is no session, the human's: put a closed task back on the board, telling nobody; from a session: open a done task again, saying why", and of `dismiss`: "the human's: close an open task as done and tell nobody, for a task that is done already and whose asker knows it". The usage `sminos` prints for `sminos task` (`S/sminos.py`) says the same of `done` and `reopen` and names `dismiss`. The start guide's line does not change.

### §46 · The model, the service and the wire in MAWS at the set's version 9 (M5)

    test/fixtures/task-board/set/, PROVENANCE.md      the set at version 9, copied from M4's merge commit; the digest the pin's test recomputes

    src/shared/task-board/model.ts
      SET_DISMISS = 9; setTakesDismiss(set)           as SET_DEFERS and setTakesDefer
      BoardCloserSchema                               { thread: a uuid or null, session: a uuid, alias: a string or null, project: a string or null },
                                                      §43's closer_reads
      ClosedSchema                                    + by?: BoardCloser, read as absent where it does not parse (`.catch`); + dismissed?: boolean
      OutcomeSchema, a waiting row                    + by?: BoardCloser | null, read as null where it does not parse
      BoardClosingEntrySchema                         §43's closing_entry, a decoder of its own and not ClosedSchema: a done's closing that is a
                                                      dismissal ({ how: 'done', seq, at, text, dismissed: true }, a `by` beside it dropped) or a
                                                      session's done ({ how: 'done', seq, at, text, by })
      BoardTaskSchema                                 + closings?: BoardClosingEntry[], an entry that is neither left out
      BoardActLineSchema                              + strictObject({ v, key, task, act: 'dismiss', revision, text: 0 to 10,000, well formed })
      BoardDismissVerdictSchema                       §43's verdicts of a dismiss
      BoardActResultSchema, its answered branch       + dismissed?: BoardDismissVerdict[]         (L36)
      BoardRead, TaskRead, their answered branches    + dismisses?: true                          (L36)
    src/shared/task-board/lines.ts
      dismissLine({ key, task, revision, text })      lineText writes it in §43's order; readLine takes it

    src/services/task-board/service.ts
      board(), closed(), task()      set `dismisses: true` on what they answer; a closing's `by` and `dismissed`, an outcome's `by` and a
                                     task's `closings` pass as parsed, whatever the answer's `set` (L35)
      act(lines)                     a dismiss's verdict is read under BoardDismissVerdictSchema and answered in `dismissed`, in its lines'
                                     order; absent where the call held none
    src/services/task-board/texts.ts
      a session's texts              + the note of each done that session made: an outcome's text where its `by.session` is one of the
                                     session's engine sessions, and the text of each entry of the task's `closings`, as BoardClosingEntrySchema reads it, that is a session's done by one of them;
                                     its working folder the base of a relative link, as for its comments (L37). A dismissal's note is the
                                     person's and is no session's text

    test/support/fake-sminos-board.mjs
      prints a closing, an outcome's `by` and a task's `closings` as the pin's readers do, and replays a staged `dismiss-*` step as any door
      step. Playing version 8 it is an older sminos as it really reads: `set` 8, each of those members handed on exactly as the store holds
      it, and a `dismiss` line exits 2

    test/support/task-notice.ts
      reads the fifth and the sixth form by the pin's patterns, giving the act as another session's done or reopen

A verdict is matched to its line by its key. `readLine` refuses each line of the pin's `examples/rejected.json` and `examples/invalid.json`. The history's words for the wire's minor: "the Task Board's B8 (M5): a closing's by and dismissed, an outcome's by, a task's closings, a read's dismisses, and taskBoard.act's dismissed".

### §47 · The drawn closing (M6)

    R/task-board/words.ts
      closerOf(closing)              L38: { who: 'dismissed' } where `dismissed` is true; { who: 'session', name, session } where `by` is
                                     there, `name` its alias or W.session(its session); else { who: 'person' }. A closing other than a
                                     done's is the person's or its session's as today, and is not asked
      closingOf(task, files)         + closer: closerOf of the closing that stands, for a done
      historyOf(task, since, set, files)
                                     HistoryEntry gains { kind: 'closed', seq, at, closer, text, outcome: BoardOutcome | null, files }.
                                     A done's outcome whose `by` is a record, and that is not the closing that stands, is such an entry
                                     with a session's closer, where today it is the person's 'done'. So is each entry of the task's
                                     `closings`, as the model reads it, whose `seq` is not that of the closing that stands (K56). Nothing is read from a
                                     reopen's `was` for either, so a closing is one entry however it was undone
                                     An agent's comment whose `outcome` names an outcome of the task carries that outcome, and the
                                     history draws the line on what was sent under it (K59); today an agent's entry has none
    R/task-board/copy.ts             the words of K53 to K59, marked `own` but for the owner's
    R/task-board/TaskList.tsx        ClosedSecond draws closerOf's words for a done in W.closedHow's place (K54)
    R/task-board/TaskCard.tsx        TaskAct gains 'dismiss'; Dismiss directly before Done where its prop `canDismiss` is true (K53),
                                     disabled while the row is busy or the draft holds a file; Closing draws the closer's words, a
                                     session's note through TaskWords for `by.session` and a dismissal's as a plain paragraph with its
                                     line (K55); History draws a 'closed' entry (K56); the sentence of K58 where the card's `set`
                                     is SET_DISMISS or more
    R/task-board/TaskBoard.tsx       hands the card `canDismiss`: host.takesDismiss
    R/task-board/host.ts
      TaskBoardHost.takesDismiss: boolean            read when the board is drawn and at a press; a dismiss line goes out only while it is
                                                     true, a new one or one sent before
    src/shared/task-board/reads.ts
      takesDismissOf(reads): boolean                 L36, beside takesDeferOf: the last board read was applied in the present generation,
                                                     carried `dismisses: true` and a `set` of SET_DISMISS or more
    apps/sheet-page/src/board/host.ts, R/task-board-app/host.ts
                                                     each answers it from its store's reads; the line is held to `current(task)` (L39)
    R/task-board/memory.ts
      press(memory, task, 'dismiss', key, null)      on a task with no pending line: dismissLine with the task's revision and the note
      answered                                       a dismiss's verdict is found in `dismissed`. Applied: the note and the pending line go.
                                                     stale, closed, unknown, a refusal: as a done's today, the note kept; `closed` also adds
                                                     to K15's list. No verdict for the key, busy or failed: 'not-sent' under the same key (P11)

After an applied dismissal the surface reads the task again (`onActed`), the card is drawn from that read, and the list stays on the tab it was on (the composite's R27).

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
| E.n | `sminos task done` inside a session, with its note, closes any open task as done, a deferred one among them, its closing naming the session; with no note it changes nothing | M4 |
| E.o | Where the session is not the task's target an outcome of kind `done` is made that names it, marked for the fifth form, and the target is told by D5's table as of the human's done, by that command's own sending; where it is the target no outcome is made | M4 |
| E.p | `sminos task reopen` inside a session opens any done task again, a dismissed one among them, whichever session asks, the closing it undid kept in the task's history; where the session is not the task's target an outcome of a comment's kind is made that names it, marked for the sixth form with its wake false, and a running target is sent the notice for the live alone while a stopped one is never started; a declined or a withdrawn task is refused it, and `revise` and `withdraw` are still refused a session that did not ask | M4 |
| E.q | The door applies a `dismiss` to an open task once by its key: the task is done, its closing marked dismissed with the note, and no outcome is made, no notice written and no start line names it; a `dismiss` of a closed task answers `closed` and one naming another revision `stale`; `sminos task dismiss` from a terminal that is no session is that act and is refused inside one | M4 |
| E.r | The readers give a closing's maker and its mark, every outcome its maker, null for the human's, and each task the closings that made no outcome; `sminos task show` says which session marked a task done and that the human dismissed one | M4 |
| E.s | The notice for another session's done reads as §44 gives it, for the asker, a successor, a subagent's thread and a running subagent; the start line names such a done in a sentence of its own and the human's sentence is unchanged; the ended line's words are a done's; and the same holds of another session's reopen in the sixth form, with a sentence and a word of its own | M4 |
| E.t | A sminos of the set's version 8, over a store that holds a session's done, another session's reopen and a dismissal, prints its start line, its `show` and its notice with no failure, the done and the dismissal read as the human's done and the reopen as a comment with no words | M4 |
| E.u | What agents are told changes the one definition and gains `task done` in the help | M4 |
| E.v | On both surfaces a card offers Dismiss beside Done, only where the door's version and the service's word were read on the connection the line would go out on, and what the door refused is said on the card; the Closed row, a closed card's head and its history say "Done by" and the name for a session's done and "Dismissed" for a dismissal; a session's note is drawn as an agent's words | M6 |
| E.w | Over a sminos older than version 9, and through a daemon of before B8b, both surfaces work as before it; the wire's change is additive; the owner has seen pictures of the built Dismiss and of a task a session closed before B8b lands | M5, M6 |
| A16 | the composite's Parent-Level Acceptance, on the page and on the app | M6; its command-line sentences M4 |

## Plan of Work

Six milestones in four landings. M1 is sminos's and waits on nothing. M2 pins what M1 published and carries it through MAWS's model, service and wire, drawing nothing. M3 draws it on both surfaces, shows it to the owner and runs it against the real door. M4 to M6 repeat that shape for R49 and R50: M4 is sminos's and waits on nothing, M5 pins what it published, M6 draws it, shows it and runs it. M4 may be built while M2 and M3 are; M5 starts after B8a has merged.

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

### M4 — sminos and `task`: a session's done, any session's reopen, the door's `dismiss`, the readers, the fifth form, the words; the set at version 9

**At its end.** Inside any session, `task done t7 --note "…"` closes an open task as done and prints `t7 done`; the task's asker, where it is another session, is sent the fifth-form notice at once if it runs, is woken for it if it is stopped and the task was blocking, and reads `Other sessions marked tasks you assigned done: t7` at its next start in any case. Inside any session, `task reopen t7 --comment "…"` opens a done task again, whoever asked it and whoever closed it; its asker, where it is another session and runs, is sent the sixth-form notice, and reads `Other sessions reopened tasks you assigned: t7` at its next start in any case, never woken for it. From a terminal that is no session, `sminos task dismiss t7@2 --note "…"` closes a task as done with nothing sent and nothing named at any start, and the same act arrives as a line of `sminos task act`. `sminos task show` says who marked a task done and that the human dismissed one. Every reader's JSON carries `set` 9 and every outcome its `by`. `sminos/types/tasks/` is at version 9 with a new digest, and the skill and the help say who marks a task done.

**Touches.** `S/sminos_tasks.py`; `S/sminos.py` where it prints the usage of `sminos task`; `S/CLAUDE.md` and `sminos/README.md` where they describe the board's verbs, who completes a task or the notice; `T/tasks-contract.gen.py` and the set it writes, `sminos/types/tasks/`; `T/test_tasks.py` (the asker's verbs, the refusal's words), `T/test_tasks_telling.py`, `T/test_tasks_contract.py` (whose rule for an outcome's verdict gains its second source), `T/test_task_defer.py` (the refusal's words it quotes), a new suite `T/test_task_closers.py` registered in `T/run-sminos-tests.sh` beside `test_task_defer.py`, `T/task_standin.py` if the new fields reach it, `T/test-tasks-hook.sh` where the start line's words reach it; `T/mods/live-tasks-check.py` (the forms it looks for); `task/cli/human.py`, `task/cli/human_help.txt`, `task/skills/human-tasks/SKILL.md` and `task/tests/test_human.py`; `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`, `tests/output-styles/task-board/words-v9/` and `tests/output-styles/task_board.py` (`DEFAULT_WORDS`, and what it samples of a notice); `docs/whats-inside.md` if its row for the skill says who completes a task; both plugins' manifests through `scripts/bump-version.sh`.

**Interfaces.** Exposes §43, §44 and §45: the set at version 9 is what M5 pins. Consumes §38 to §40 as M1 built them.

**Decisions.** L12, L24 to L34, L41, L42. The set's fixtures are written by hand in the generator and the commands are then held to them; an existing fixture changes in nothing but what a reader now prints (`set`, an outcome's and a waiting row's `by`, a task's `closings`), the session's `reopen` fixture among them, whose step writes what it wrote. The contract's test tells the two kinds of outcome by what the outcome holds, and holds each to its own rule. One of form 5 that is in a fixture's `before`, or in an example, is held to its shape: kind `done`, a `by` that reads, and no verdict under `applied` that names it. One of form 5 that a step made (in `after` and not in `before`) is held to the step as well: the fixture's command is a session's `done` and the outcome's `by.session` is the caller. Every other outcome is held to a door's verdict as today. No verdict is made up for a session's done. `_session_done` is a function of its own beside `cmd_withdraw` and the session's half of `cmd_reopen`: it reads its arguments, reads the closer, runs one `step`, prints, and then calls `settle_made`. `door_line`'s inline sending moves into `settle_made` with no change of what it does, and `door_line` calls it. The step reads the target once (`target_of(st.state, t, {})`) and hands `told_of` the line `{"act": "done", "wake": None}` and the outcome, so no new branch decides a telling; the reopen's step does the same with the line `{"act": "comment", "wake": None}` (L42). The human's `dismiss` is applied by a function of its own beside `_reopen` and `_defer` and made at a terminal by `human_act`. `history()` reads a closing that made no outcome from `closings` and a withdrawal from where it reads it today, and never fails on a `by` or an entry that does not read: a `by` is then the human's, and an entry is passed over. That `done` runs unbounded is `task/cli/human.py`'s own and touches nothing of `sminos_client`. The older sminos for E.t is the scripts of M1's merge commit, `868b637f0`, the set's version 8, in either order of M4 and H6: version 8 is what is installed, and its two reopens are what E.t is about. It is taken by `git archive`, as M1 took version 7 for E.f, and the same rule holds for a skip: before the pull request is handed to its review the case is run once in a checkout that holds the commit, and its output, the case named and not skipped, is in the pull request.

**Does not touch.** `send`, `_notice`, `_tells`, `resolve_due` and `write_ended_line`'s logic (they are called from one more place, and `write_ended_line` passes the word `told_kind` gives); `told_of`; `is_asker`, `_the_askers` and the two verbs that keep calling it; `keeps` and `_holds` (D7); `cmd_act` and `human_act`'s refusal of a session; `deferred_of`; `hourly()` and the files' sweep; the start hook's script; the tasks' mod (`sminos/hooks/mods/`), so a subagent's done carries no attribution; the store's `version`; the start guide's line and the skill's description.

**Proves.** E.n to E.u, and A16's command-line sentences. Behaviours its tests pin, one line each:

- **Another session's done.** For a task whose target is another session: `state`, `closed` with its `by`, `updatedAt`; one outcome of §43's shape, its `by` the closing's, `form` 5, `wake` true for a blocking task and false for a needed one; `acts` one more; `revision`, `comments`, `agentSeq` and `seenSeq` equal before and after; the command's output `t7 done` and exit 0.
- **It is told by the table, from a session's own process.** For each state of the target in D5's table (running, stopped with a project, stopped with none, ended, MAWS-run with its process gone, no thread and no process), a blocking task and a needed one: the `send` the outcome is left with and what was written is what the human's `done` line with `wake` null leaves for the same target and class, the notice's text apart. The caller's `CLAUDE_CODE_SESSION_ID` is set throughout: a running target's notice is appended under the machine's own writer, and a stopped target of a blocking task is sent a notice that may wake (`liveOnly` false).
- A running subagent that asked the task is told through the bridge's stand-in, in the asker's clause and the fifth form; where the bridge refuses, the thread is sent the subagent's clause.
- A sending that raises leaves the outcome's `send` due, the exit 0 and the output as it was, and one line on standard error; `resolve_due` then sends it.
- **Its own done.** For a task whose target is the caller: the closing with `by`, the same record last in `closings`, no outcome, `acts` as it was, the project's log with no notice it did not hold; the same where the caller is the successor of the session that asked. Where the caller is the session a `/clear` left and its successor lives, the done is another session's and the successor is told.
- A session's done of a deferred task leaves `deferred` null. One of a closed task is exit 3 and changes nothing; one with no `--note`, an empty one, `@2`, `--key`, `--wake`, `--no-wake` or `--attach` is exit 2 and changes nothing.
- **Any session's reopen.** A session that neither asked nor closed a task reopens one the human marked done, one another session marked done, one its asker marked done and one the human dismissed: each is open at the next revision, `closed` is null and `closings` is what it was, `agentSeq` is the step's. A declined and a withdrawn task are refused, exit 3. `revise` and `withdraw` by a session that did not ask are refused, exit 3, as before.
- **Another session's reopen is told, and never wakes** (L42). For each of those reopens: one outcome of §43's shape, at the new revision, its `text` empty, its `wake` false whatever the task's class, `form` 6 and `by` the caller; the comment's `outcome` its key; `acts` one more. For each state of the target in D5's table: a running one is sent one notice in the sixth form, for the live alone, appended under the machine's own writer with the caller's `CLAUDE_CODE_SESSION_ID` set; a stopped one, of a blocking task and of a needed one, is sent nothing and nothing is started, the outcome's `send` null; an ended one gets the ended line with `was reopened`; a MAWS-run one whose process is gone is `next-start`, and `waiting --json` lists the outcome as no row the waker acts on. A running target that stops before the push is not started. The comment's words are in no notice and in no event of the project's log. A `tell` naming the outcome passes it over.
- **A session's reopen of its own task makes nothing more than today.** Where the caller is the task's target, the asker itself or its successor: no outcome, `acts` as it was, the comment's `outcome` null, the log with no notice it did not hold, and the store after the step equal to what the version-8 step writes for the same reopen.
- **The dismissal.** A `dismiss` applied: each of §43's fields after it, the closing last in `closings`; `acts`, `outcomes`, `comments`, `revision`, `agentSeq` and `seenSeq` equal before and after; a sending due for an earlier comment's outcome still due and resolved as it would have been; the project's log with no notice it did not hold; `waiting --json` listing what it listed; the asker's `remind` naming nothing of it and counting one open task fewer. A deferred task dismissed: `deferred` null. A blocking task dismissed no longer keeps its thread (`keeps` gives none).
- `stale`, `closed` and `unknown` each change nothing but the kept verdict; the same line again answers the first verdict; another line under the key is `key-reused`. The human's reopen of a dismissed task keeps `dismissed` in `reopens[].was` and leaves `closings` as it was.
- `sminos task dismiss` with no session and with one: each path's exits and messages; inside a session the refusal's words are §43's.
- **The readers.** Every reader prints `set` 9; `by` on every outcome and every waiting row, null but on another session's done; `closings` on every task, `[]` where none; a closing's `by` and `dismissed` where the store holds them and they read. A stored `by` that does not read is given as none on an outcome and on `closed`, and `show` prints that done as the human's. An entry of `closings` is given only as `closing_entry` reads it: one whose `by` does not read and that is no dismissal, a withdrawal's and a done's with neither marker are left out, by the readers and by `show`; one with both markers is given as a dismissal.
- `sminos task show` as text: the second line and the history's lines of §43, for another session's done, a session's own done, a dismissal, and each of the three after a reopen has undone it, with another session's reopen's own line and what was sent for it; `waiting`'s two words.
- **The fifth and the sixth form.** An outcome another session's reopen makes is told in §44's sixth form for the three clauses, and one marked 6 whose `by` is damaged or whose kind is not `comment` in the first. An outcome another session's done makes is told in §44's words, for the three clauses, and the note, whatever it holds, is in no notice and in no event of the project's log; a `tell` of such an outcome sends the same text. An outcome marked 5 whose `by` is damaged and one whose kind is not `done` are each told in the first form. A done's, a decline's, a comment's and a deferral's notice are byte for byte what they were.
- **The start line.** With an act of the human's, another session's done and another session's reopen waiting: the four sentences of §44, in that order; with an act of the human's and another session's done: the first three; with another session's done alone: `count` and `others`; with twenty-one waiting, `more` once, in the last sentence printed. With neither kind waiting it is byte for byte what it was. The ended line for another session's done says `was completed`, and for another session's reopen `was reopened`.
- **An older sminos is not broken, and loses nothing** (E.t). The version-8 module, over a store this branch wrote with another session's done unshown, another session's reopen unshown, a session's own done and a dismissal: its `remind` prints a start line that names the first as `marked t1 done` and the second as `commented on`; its `show` prints the reopen's outcome as `commented` with no words; its `show` prints each task; its `list --closed --json` parses under its own set's reader schemas; its resolution of the done's due sending writes the first form. Then both of its reopens: its human's reopen of the dismissed task keeps `dismissed` in `was`, and its session's reopen, by the asker, of the dismissed task and of the session's own done leaves each task's `closings` byte for byte, after which this branch's `show` prints the dismissal with its note and the done with its maker.
- Each line of `examples/invalid.json` refuses the whole call with exit 2 and fails the line's schema; each line of `examples/rejected.json` passes the schema and is refused by the door.
- The generator's `--check` holds the committed set, and the contract's test holds the commands to it, each of the grammar's six patterns matching its own examples and none of another's.
- `task done t7 --note x` runs `sminos task done t7 --note x`; `task done 7` exits 2 as `task reopen 7` does; `task --help`'s first 30 lines hold the human's help whole, with `task done` in it.
- **The front waits for a done and a reopen** (L41). With the front's bound set small in the test, a stand-in `sminos` that prints `t7 done` and ends well after that bound is waited for under `task done` and under `task reopen`, each exiting 0 with that output, and is cut off with exit 1 under a verb that keeps the bound (`task revise`).

**Gate.** `ci-gate` on the head, green, before the merge. **Review:** high (Verification).

### M5 — MAWS: the pin at version 9, the model, the `dismiss` line through the service, the wire's minor

**At its end.** MAWS holds the set at version 9 by its digest and reads a sminos of either side of it. A `dismiss` line handed to the board's service reaches the door as the bytes it was given, and its verdict comes back beside the others. A read's answer says that its service sends dismissals. A closing's maker and mark reach a window as the reader gave them. A session's note for its done is one of that session's texts. An app and a daemon one build apart still read each other. Nothing drawn has changed.

**Touches.** `test/fixtures/task-board/` (the set, its provenance); `src/shared/task-board/model.ts`, `lines.ts`, `pin.test.ts` and their tests; `src/services/task-board/service.ts`, `texts.ts` and their tests; `test/support/fake-sminos-board.mjs` and its test; `test/support/task-notice.ts` and its test; `src/shared/ipc/wire.ts` (the minor and its history's words), the generated `wire-manifest.json`, `src/shared/ipc/schema/task-board.ts` where an answer's shape is restated, and whatever else the wire's tests name for a moved minor.

**Interfaces.** Exposes §46. Consumes §43 and §44 through the pin, and §41 as M2 built it.

**Decisions.** L35 to L37. The set is copied from M4's merge commit by `git archive`, into a directory emptied first, as M2 copied version 8 (Concrete Steps). `dismisses: true` is set by the service on every answered read, whatever the sminos beneath it, as `defers` is. `SET_DISMISS` is M4's number from the pin's manifest; where the pin also holds H6's version, the model takes the pressed time on the pin's lines, which is then this milestone's to add where H3's work in MAWS has not.

**Does not touch.** Any component, store or host. `boardCounts`, `boardItemsOf` and the watch: a task a session marked done, and a dismissed one, is a closed task to each already. The page's routes and their checks. `src/endpoint/`. The waker, but for types that follow the model: another session's done is an outcome it acts on by the rule it has.

**Proves.** E.w at the model. Its tests pin:

- The digest recomputed over the copy is the provenance's; every example and every fixture line of the pin parses under the model; `readLine` takes the pin's `dismiss` line and refuses each line of `examples/rejected.json` and of `examples/invalid.json`.
- A snapshot from a sminos of version 8 parses, and none of its closings has `by` or `dismissed`; one of version 9 keeps a closing's `by` and `dismissed`, an outcome's `by` and a task's `closings`; one from a version 8 reader over a store a version 9 command wrote keeps them too (L35). A snapshot in which a `by` is malformed (a `thread` that is no id, an `alias` that is a number) parses: on `closed` that `by` is absent, on an outcome null, and in `closings` the entry is left out unless it is a dismissal. An entry of `closings` that is a withdrawal, or a done's with neither marker, is left out; one with both markers is a dismissal with no `by`, and `texts` holds its note for no session.
- A `dismiss` line handed to `act` reaches the stand-in as the bytes given and its verdict is in `dismissed`; a call of a comment, a reopen, a defer and a dismiss answers each in its own list, in its lines' order; a call with no dismiss has no `dismissed`.
- With the stand-in playing version 8, a `dismiss` line is `refused` and the store's bytes do not move.
- Every door step of the pin at version 9 replays through the stand-in to the pin's `stdout` and `after`.
- Every answered read carries `dismisses: true`.
- For a session's engine session, `texts` holds the note of a done it made, a told one and its own, and still holds its own after a reopen has undone it and the watch has read the task open; it holds none of a done another session made, and none of a dismissal's note, which is the person's.
- Where the pin holds H6's version too (M4 at 10): the pin's lines with the pressed time are taken by `readLine` and replay, `dismiss` among them; a snapshot whose `set` is 9, H6's alone, shows Later and takes no dismissal (`setTakesDefer` true, `setTakesDismiss` false), and one whose `set` is 10 takes both.
- The notice's reader takes the pin's fifth-form and sixth-form examples, each as its own act, and none of their near misses.
- The wire's test classes the change as additive, and the cross-build suite passes with either side a build older.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page`. On the mini, through CI-opt: `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`.

### M6 — MAWS: Dismiss on the card, who closed a task; the pictures, the owner's look, the real door; the acceptance

**At its end.** On the page and in the app a card has Dismiss directly before Done; pressed, it puts the task under Closed within two seconds, reading "Dismissed", with nothing told to anyone. A task a session marked done reads "Done by" and that session's name on its Closed row, in its card's head and, once reopened, in its history, with the session's note drawn as an agent's words. The owner has seen pictures of all of it and what they asked to change is changed. The built page and the built app have each shown another session's done, a session's reopen and a dismissal made through the installed plugin on the Mac runner, and the composite's A16 is seen on both.

**Touches.** `src/shared/task-board/reads.ts` and its test; `R/task-board/TaskBoard.tsx`, `TaskList.tsx`, `TaskCard.tsx`, `memory.ts`, `words.ts`, `copy.ts`, `host.ts`, `index.ts` and their tests; `apps/sheet-page/src/board/host.ts`, `store.ts` and their tests; `R/task-board-app/host.ts`, `R/stores/task-board.ts`, `R/task-board-app/TaskBoardPage.tsx` and their tests; `apps/sheet-page/e2e/board-drawn.spec.ts`; `e2e/lane-a.spec.ts`; the page's rig and the app's, each gaining this child's steps in its dry mode after M3's, and `test/support/board-live.ts` where a later set is listed; the page rig's older step with a model, which holds a session's done refused and now holds a session's `decline` refused instead; `apps/desk-web/src/task-board-import.test.tsx` if the components' props reach it; MAWS's `docs/tech-debt-tracker.md` for a limit accepted; this document's Progress and Outcomes.

**Interfaces.** Exposes §47. Consumes §46.

**Decisions.** L38 to L40; K53 to K59. `takesDismiss` is answered from the stores' own marks, as `takesReopen` and `takesDefer` are. If the page's host can be handed it only from a file of the page's holder, that line is a sentence to the holder before it is written. A session's note is drawn through `TaskWords`, the component B7c gave an agent's words, handed `by.session`; the person's note on a dismissal is a plain paragraph. The pictures are of both surfaces, each wide and narrow: the card's row of five acts; Dismiss disabled with a file attached; a Closed tab with a row a session closed and a dismissed one; the closed card of each, the session's note holding a link; a card's history after each was reopened; a board over an older sminos. They are kept outside both repositories and handed to the composite's writer, who asks the owner; what the owner asks changed is changed where it lives and the pictures taken again, and B8b is not handed to the architect before the owner has said the pictures stand. The rigs' steps need no model and start from M3's support: each rig runs them in its dry mode against the plugin installed from this repository's `main` at M4's merge commit or later, and a run whose installed `sminos task list --json` gives no `set` of 9 or more stops at its first step. A session's done and a session's reopen are made from the rig's shell under a member session's id, of which the rig makes three; the asker's stood-in process runs throughout (L40). **What A16 asks of the real door is seen there or the child does not close**: if the installed command, run under a second session's id, does not send the stood-in asker its notice, the executor stops and reports to the composite's writer before a rig is written around the gap.

**Does not touch.** The door, the service, the wire. The Later tab, Defer and Move to Open, but for the row they share. The counts and the mark. `BoardViewSchema`, the app's layout key and the page's stored view. `apps/sheet-page/src/views/Workspace.tsx` and every other file of the page's holder. `src/endpoint/`. The waker.

**Proves.** E.v, E.w and A16. In the shared modules' tests: `closerOf` over a closing with `by`, with `dismissed`, with neither and with an alias of null; `closingOf` and `historyOf` over a task another session marked done, one its own session did, a dismissed one, and each after the human's reopen and after a session's, one entry for each closing however it was undone; `takesDismissOf` over reads with and without `dismisses` and with `set` 8; in `memory.ts`'s tests, `press` for a `dismiss` with a note and with none, `answered` for each verdict of §43 and for none, and `again` returning the same line under the same key. In the browser suite over the stand-in staged with the pin's steps, and in `e2e:lane-a` for the app:

- With the door at 9 an open card and a deferred card each offer Dismiss directly before Done. Pressed with a note, it hands the door exactly one line: `dismiss`, the card's task and revision, the field's text, a fresh UUID, with no `wake` and no `files`. Within two seconds the task is under Closed and reads "Dismissed", its card's closing says so with the note and "Nobody was told.", and the list is on the tab it was on.
- **The wake box is not Dismiss's** (L39). On a blocking task's card for a stopped asker, the card's box ticked: the `dismiss` line carries no `wake`, and a Done pressed on another such card still carries true.
- **No file is dropped in silence** (L39). With a file attached under the acts, Dismiss is disabled and its title says why; with the file removed it is pressable.
- A `dismiss` staged `stale` draws K57's note with the note's text still in the field; one staged `closed` leaves K15's note at the list's head. A dismissal the stand-in was told to fail is offered again and its second line is byte for byte the first.
- **Who closed a task.** A board whose store holds a task another session marked done: its Closed row reads "Done by" and that session's alias, its card's closing the same with the note drawn as Markdown and the line on what was sent; one whose closer has no alias reads "session" and the first eight of its id. A task its own session marked done reads the same and has no line on a sending. A task the human marked done reads "Done by you", as before.
- In the app, a path link in a session's note opens through the host as a link in that session's comment does; on the page it is refused, its title saying it opens in the app (B7c's rule, for the closer's session).
- **After a reopen.** A dismissed task reopened from its card: its history holds "You dismissed it" with the note, then the reopen. A task another session marked done, reopened by the human and by a session: its history holds "‹name› marked it done" with the note.
- **A reopen that was told** (K59). A task another session reopened: under that session's comment the history draws the line on what was sent to the asker; under a comment that reopened its own session's task, and under any other agent's comment, none.
- K58's sentence stands under a done card that offers no Reopen where the card's `set` is 9 or more, and today's sentence where it is 8.
- **The door's version and the service's word are read on the present connection** (L36). With the door at 9 a card offers Dismiss. The daemon restarted with the stand-in at 8: no card offers it, and no request carries a `dismiss` line. With a daemon of B8a standing in (a read's answer with `set` 9 and no `dismisses`): the same, and a closing whose `by` that daemon dropped reads "Done by you".
- A card whose own read is not current offers no Dismiss (L39).
- With the stand-in playing version 8 over a store that holds a session's done and a dismissal, each card is opened: each draws its closing with the name or the mark the store holds, and no card offers Dismiss.

On the Mac runner, each rig's dry run, its steps Concrete Steps'.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page,e2e:desk-web`. On the mini, through CI-opt: `e2e:lane-a`. **Landing B8b's head**: hosted `static,unit,probes,e2e:sheet-page,e2e:desk-web`; on the mini `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`; and on the Mac runner, through CI-opt's gate tool, the dry runs of `e2e:board-live` and `e2e:board-app-live`, each green on the same head. **Review:** medium (Verification).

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

**M4, in this repository**, from a worktree's root: M1's commands, the set written at version 9.

**What M4's commands answer**, over a scratch `SMINOS_HOME`. `<A>` and `<B>` are two stand-in session ids (`5eed0000-0000-4000-8000-00000000000a`, `…0b`), given in `CLAUDE_CODE_SESSION_ID` where a line names one; a line that names none is run from a terminal that is no session. Neither has a thread or a project there, so nothing is sent and each outcome waits for its asker's start.

    <A>  sminos task assign --class blocking --title "Log in to the console"     t1 blocking "Log in to the console"
    <B>  sminos task done t1                                                      exit 2: a session's done says what was done: --note "…"
    <B>  sminos task done t1@1 --note "x"                                         exit 2: a revision, --key, --wake and --attach are the human's …
    <B>  sminos task done t1 --note "logged in with account B"                    t1 done
         sminos task show t1                                                      … at revision 1, done by [5eed0000] / … done <time> by [5eed0000] "logged in with account B"
         sminos task list --closed --json                                         {"v":1,"set":9,…,"tasks":[{…,"state":"done","closed":{"how":"done",…,"text":"logged in with account B","by":{"thread":null,"session":"<B>","alias":null,"project":null}},"outcomes":[{"key":"t1.1",…,"kind":"done","wake":true,"form":5,"by":{…},…}],…}]}
         sminos task remind --session <A> --source resume                         t1.1 / Other sessions marked tasks you assigned done: t1. Read one: sminos task show t1
    <B>  sminos task withdraw t1                                                  exit 3: t1 is not this session's to withdraw …
    <B>  sminos task reopen t1 --comment "the console still asks for a login"     t1 reopened: revision 2
         sminos task show t1 --json                                               …"state":"open","revision":2,"closed":null,"closings":[],…"comments":[{…,"outcome":"t1.2"}],"outcomes":[{"key":"t1.1",…},{"key":"t1.2",…,"kind":"comment","text":"","wake":false,"form":6,"by":{…"session":"<B>"…}}]…
    <A>  sminos task done t1 --note "logged in myself"                            t1 done
         sminos task show t1 --json                                               …"closed":{…,"by":{…"session":"<A>"…}},"closings":[{…"by":{…"session":"<A>"…}}]… and no outcome but t1.1 and t1.2
    <B>  sminos task reopen t1 --comment "again"                                  t1 reopened: revision 3
         sminos task dismiss t1@3 --note "already merged"                         {"v":1,"key":"…","act":"dismiss","verdict":"applied","task":"t1","revision":3,"state":"done"}
         sminos task show t1                                                      … at revision 3, done, dismissed by the human: nobody was told / … done <time> by [5eed0000] "logged in with account B" … done <time> by [5eed0000] "logged in myself" … dismissed <time> "already merged"
         sminos task waiting                                                      t1.1  another session marked t1 done  <time> / t1.2  another session reopened t1  <time> / t1.3  another session reopened t1  <time>, and no row for <A>'s own done or for the dismissal
         sminos task dismiss t1@3                                                 {…,"verdict":"closed",…}                               exit 3
    <A>  sminos task dismiss t1                                                   exit 3: this act is the human's, and an agent's session does not make it for them …
    <A>  sminos task decline t1 --reason "x"                                      exit 3, the same words


**The pin (M5)**: M2's commands, with M4's merge commit in M1's place.

**MAWS's gates** for M5 and M6: M2's and M3's lines, M5 in M2's place and M6 and the head of B8b in M3's and B8a's.

**What M5's service answers**, as its tests ask it:

    act(["<a pinned dismiss line>"])                        { ok: true, verdicts: [], dismissed: [{ v: 1, key: …, act: 'dismiss', verdict: 'applied', … }] }
    act(["<a pinned comment line>", "<a dismiss line>"])    { ok: true, verdicts: [<the comment's>], dismissed: [<the dismiss's>] }
    act(["<a dismiss line>"]) with the stand-in at version 8  { ok: false, why: 'refused', … }; the store unchanged
    board() over a version 9 sminos                         { ok: true, board: { …, set: 9, … }, defers: true, dismisses: true }
    closed() over a version 8 reader of a version 9 store   { ok: true, board: { …, set: 8, tasks: [{ …, closed: { how: 'done', …, by: { … } } }] }, defers: true, dismisses: true }

**M6, on the Mac runner**, with the tree built from B8b's head: the two dry runs, launched as M3's. `S`, `S2` and `S3` are member sessions of the scratch project, `S`'s stood-in process running throughout and, in the app, `S` an app session the rig holds. What an act did not make is read as in M3's steps: before and after, every task's outcome keys with each outcome's `send`, `shown` and `retold`, and the project's `tasks` notices. On each surface, the page and then the app:

1. The installed set passes the rig's guard, and the scratch's `sminos task list --json` carries a `set` of 9 or more. Four tasks are assigned from the rig's shell as `S`: a blocking one, `t1`, and three needed ones, `t2`, `t3` and `t4`.
2. From the rig's shell as `S2`, `sminos task done t1` with no note exits 2, and the store's file has the digest it had. Then `sminos task done t1 --note "…"` prints `t1 done`. Within two seconds the surface shows `t1` under Closed, its row reading "Done by" and `S2`'s alias, and its card's closing the same with the note; the count of blocking tasks is one less, and in the app `S`'s row shows no task's mark. `sminos task show t1 --json` gives the closing's `by` as `S2`, one outcome of form 5 with the same `by`, and a notice sent to `S` that may wake; the project's log holds one new `tasks` notice, which the notice's reader takes as another session's done of `t1`, and no event of the log holds the note. `sminos task show t1`, as text, says the task is done by `S2`'s alias and prints the done's line with it and the note.
3. The rig reads the outcome keys, the sending records and the log's notices. As `S3`, `sminos task reopen t1 --comment "…"`: within two seconds `t1` is under Open, marked Updated, at revision 2, and its card's history reads K56's line for `S2`, with the note, and then `S3`'s comment with K59's line under it. Read again: `t1` has one outcome key more, of form 6 with `S3` as its `by` and a notice sent to `S` for the live alone, and nothing else moved; the log holds one new `tasks` notice, which the notice's reader takes as another session's reopen of `t1`, and no event of the log holds the comment's words. As `S3`, `sminos task withdraw t1` and `sminos task revise t1 --title x` each exit 3.
4. As `S`, `sminos task done t2 --note "…"`: the surface shows `t2` under Closed, "Done by" and `S`'s alias; `t2` has no outcome, and the log holds no notice it did not hold.
5. Dismiss is pressed on `t3`'s card, with a note typed, `S`, its asker, running. Within two seconds `t3` is under Closed and reads "Dismissed", its card's closing saying so with the note. Read again: nothing made, as in step 3. The plugin's start hook, run for `S`, prints a start line that names `t1`'s done among other sessions' and nothing of `t3`. `sminos task show t3` says the human dismissed it.
6. `t4` is deferred from its card with "No date", which makes an outcome of its own and sends `S` its notice. Once the surface shows `t4` under Later the rig reads the outcome keys, the sending records and the log's notices again. Then Dismiss is pressed on its card under Later: within two seconds it is under Closed and reads "Dismissed"; `sminos task show t4 --json` gives it no `deferred`; and against that second reading nothing was made.
7. Reopen is pressed on `t3`'s closed card: it is under Open at revision 2, and its history reads "You dismissed it" with the note. As `S3`, `sminos task reopen t4 --comment "…"`: `t4` is under Open at revision 2, marked Updated, its history reads "You dismissed it" and then the comment, and `S` is sent a sixth-form notice for it. `t2`, which `S` marked done itself in step 4, is reopened by `S`: `sminos task reopen t2 --comment "…"` makes no outcome, and the log holds no notice it did not hold.
8. From the rig's shell: `sminos task dismiss t3@2` answers `applied` and exits 0, and the surface shows `t3` under Closed within two seconds; the same command again answers `closed` with exit 3. As `S2`, `sminos task dismiss t4` exits 3. `t1` is then revised as `S`: `sminos task dismiss t1@2` answers `stale` with revision 3.
9. The pictures of M6's Decisions.

## Outcomes & Retrospective

Pending — written when the child closes, against its purpose: what the owner can do with a task that is not for now, how a task now closes and who the board says closed it, what remains, and what was learned.

**M1** (2026-12-04). From a terminal the owner can put a task off and bring it back (`sminos task defer`, `undefer`); a session told of it reads the fourth form or `deferred t9` at its start, and its line no longer counts the task; the set at version 8 is what B8a pins. What remains is MAWS's: the Later tab, Defer on the card, and the counts there (B8a). Learned: the high review's two rounds found only reader-side robustness and contract-precision gaps (a damaged or partial record, the schema's `set` floor, the grammar's shared `word`), none in the telling; the plan's §38 said 6 for the readers' `set` floor where the set had held 7 since B7, now corrected. The report: `docs/doperpowers/plans/2026-12-04-task-board-b8-m1-report.md`.

**M4** (2026-12-05). From any session a task is marked done with a note, and any done task reopened, the asker told in the fifth or the sixth form; the owner dismisses a task from a terminal with nobody told; `show` says who closed a task. The set at version 9 is what M5 pins. Learned: the two reviews' findings were all at the edges a new sending and a new history reading open, not in the table that decides a telling: a front whose bound outlives no delivery it now waits on, a refusal raised inside a step that also binds, and a decoder looser than the schema it publishes. A store holding a lone surrogate in any field still fails the human's `show` at its write of the seen step, as before this child (the residue). The report: `docs/doperpowers/plans/2026-12-04-task-board-b8-m4-report.md`.

**B8a: M2, M3, M5 and M6** (2026-12-06). The owner can now put a task off from its card, on the app's board and the local page: Defer beside Decline, a Later tab whose tasks come back by themselves on their day, and Move to Open. A deferred task stops counting as waiting on them, and stops marking its session. They can also dismiss a task that is done already, with nobody told, and every closed task now says who closed it: "Done by" and a session's name, or "Dismissed". The owner saw all of it in one set of pictures (t53) and kept it as drawn. Both rigs ran their dry steps against the installed sminos on the mini, the page's and the app's, so A15 and A16 were seen at the real door. What remains: the landing itself through the architect, and the residue listed in the pull request.

What was learned:
- The milestone reviews and the final review found gaps between a test and what it was meant to measure more often than defects in the product. Examples: a rig whose two-second clock stopped on a count rather than on the row, a stale-draft case that typed no draft, and a rig that parsed a non-JSON line as a verdict.
- Lane-a, at B8a's head, found two defects older than B8 in how the board's watch answers a window right after a daemon restart: it told off until its first read finished, and it answered off before the switch was known. The second hid behind the first and showed only as a lost row in about three runs out of four; a diagnostic run that recorded what the page drew named it.
- The two product defects of B8's own worth noting were both about reading what an older or damaged piece hands on:
  - a pre-8 reader's damaged deferral made a board unreadable;
  - the card was built in two element trees, one for the wide layout and one for the narrow, so crossing 900 px rebuilt it and reloaded its pictures. This was also the cause of B7's long-standing lane-a picture flake.
- Hosted CI never loads the rigs' Playwright configs, so the page rig's import chain through a `@shared/` alias was first seen on the mini. A hosted unit test now walks the page's e2e module graph.
- The set's numbers moved under the work: 10 went to B10 and 11 to B9. The rigs list each shipped set by its digest, so the guard caught both and a one-line change to the list absorbed each.

## For the composite's writer

Each entry is a sentence of the composite this child's work makes false or incomplete, with the replacement proposed. The composite was written with this document, so what stands here is what a milestone has yet to produce, what the owner has yet to see, and what other documents the composite's writer holds need of this child.

1. **X1, "M4 and H6 each take the number after the one `main` holds when they merge".** Proposed, when M4 merges: the pull request, the sminos and `task` versions, the set's number as it fell and its digest, in X1 and in the Tracking Map's row for B1's set; "The set is at version 8" moves with it. M1's own entry is folded (the composite's X1).
2. **B8's Status and the Tracking Map's row**, at each landing: MAWS's B8a; M4's pull request; MAWS's B8b.
3. **D8, "For a stopped asker Defer carries a wake choice of its own", and K45's Monday.** Both are this document's, to be seen by the owner in the pictures (the composite's "Since the approval" says so of the first). Proposed, after the look: D8 says what the owner kept, and the entry under "Since the approval" records the answer.
4. **For the hosted store's document** (B4; the same writer). Three things its children need of this child, none of which changes its design: H6's pressed time goes on the `defer` and `undefer` lines too, added by whichever of H6 and M1 merges second (L12); a `defer` pressed on the hosted page is judged for its day when its machine applies it and can come back `until-past`, which the card must say (D4); and the hub's copy holds a task's `deferred` as its machine's reader last gave it, so a copy older than the day shows the task under Later until the machine's next sync, which the slow pass of its section 3 bounds, unless H7's host judges the day against the viewer's date itself. A push at a deferred blocking task's return is not asked for (the composite's Deferred).
5. **For Fleet View's FV6.** The app's Tasks place mounts the board's components as they stand, so the Later tab, Defer, Dismiss and who closed a task come with them; the count FV6 draws at the Tasks row's place is `boardCounts`', which leaves a deferred task out.
6. **D8, K53's place for Dismiss and its rule for an attached file.** Both are this document's, to be seen by the owner in M6's pictures. Proposed, after the look: D8 says what the owner kept.
7. **For the hosted store's document** (B4). H6's pressed time goes on the `dismiss` line as on every line of the human's (L12). A `dismiss` pressed on the hosted page is a press as a done is, and its verdict has no `told`. The hub's copy holds a closing's `by` and `dismissed` as its machine's reader gave them, and H7's host draws them by `closerOf`. A session's done is made on the task's own machine and is no press.
8. **L12 and X1's numbers, as they fell.** M4 published version 9 (#780). Version 10 is B10's M1 (sminos 1.91.0, digest `30c6d68e…93fc`), not H6's; H6's tasks gate takes the next set after 10, as does any other child that publishes first. B8's rigs list version 10 and its digest in `LATER_SETS`, the mini's installed sminos 1.92.0 being at 10; MAWS's `SET_DISMISS` stays 9. Version 11 is B9's M1 (#792, sminos 1.94.0, digest `a39d8ca5…cd03`); the rigs list it too.
