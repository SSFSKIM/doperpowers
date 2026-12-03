# Task Board B6: the executor's report

The plan is `2026-12-01-task-board-b6-times-reopen-sort.md`, child B6 of the composite `docs/doperpowers/specs/2026-11-27-task-board-design.md`. The plan's Progress, its "As built" paragraphs and its Outcomes & Retrospective are the full account. This report covers what a reader of the run needs beyond them.

## Status

All six milestones are built and reviewed, and all three landings are made or opened:

| landing | pull request | state |
|---|---|---|
| M1 | doperpowers #698 | Merged as `d1ec9a105`. sminos 1.72.0, the set at version 6, 44 cases, digest `9cbf6487…26e7`. |
| B6a (M2, M3) | MAWS #950 | Merged as `ed0b7a8a8`. The wire's minor is 72. |
| B6b (M4, M5, M6) | MAWS #976 | Open. `task-board-b6` at `fb7f93cb6`, holding master `996d8d2ff`, every gate green. The owner looked at the pictures and answered "Looks right" on 2026-12-03, and the coordinator handed it to the architect. |

This repository's record of the run (the plan, the composite's two recorded rulings and this report) is on the branch `task-board-b6-progress`.

## Evidence

**Hosted gates:**
- MAWS run 46912494509 on `34680a12d`: static, unit 1–4, probes, e2e:sheet-page, e2e:desk-web.
- Static run 46915695504 on `25de6fca0`.
- Run 46895895637 on `fb09e2c96` with `--evidence`: the page's pictures and cross-build.

**Mac runner, relayed by the coordinator through CI-opt's manual gate:**
- App rig dry, `25de6fca0074-20261202T153558Z` (and `34680a12d3d8-20261202T151614Z` before the rig-only last commit).
- Page rig dry, `34680a12d3d8-20261202T155553Z`.
- `e2e:lane-a` 57/57, `34680a12d3d8-20261202T155827Z`.
- The diff `34680a12d..25de6fca0` is two lines of the app rig.

**Reopen drawn under Open, against A13's literal 2000 ms:**
- Page: 850, 827 and 833 ms, and 817 ms for the terminal reopen.
- App: 1079, 1100 and 1600 ms, and 1620, 1107 and 1100 ms on the earlier head.

The app's slow reading moves between tasks and between loads. The readings fall into two groups 500 ms apart, which is Playwright's expect retry step, so they are upper bounds. That is my reading; I have not instrumented it.

**A4's notice** was witnessed by hand on the released 1.72.0, in a real stopped session (the plan's Outcomes).

## Decisions made during the run (each recorded in the plan)

- **The owner's rulings:**
  - The notice carries the human's words alone, without the task's title (W8).
  - The toolbar is two rows in the narrow column (K19, the composite's D8).
- **The page's holder accepted the one line of `apps/sheet-page/src/App.tsx`** that hands the page's host `takesReopen`.
- **A reopen line, new or resent, goes out only while the connection the surface has seen took a set of 6 or more.** This came from the B6b branch review's P1, folded into §28 and W19.
- **B6a's step 9 narrowing.** The page rig's woken session no longer runs `task show`, which would have written a `seen`. The dismissal of that review finding was agreed with the coordinator.
- **The board gates on `set >= 6` everywhere.** B7's set 7 keeps every field of 6.
- **A row press pins its tab, the shown card's row included.** The landing's app run found this, and it was fixed in `TaskBoard.tsx` with a unit case. It was reviewed at the low rung: one P2 in the rig's check, fixed, then re-reviewed clean.

## Unresolved review findings (recorded, not fixed)

Both are from the B6b branch re-review at medium, which converged:
- The rigs' no-member fallback ends the run red where the plan has it continue to the outcome keys. It is never reached on the runner: the member is made each run.
- `nothingStarted` polls only after the act's response. A start that came and went before the response would be missed. The stand-in asker cannot be started at all, which makes this low-value.

## Friction routed around

- **The M1 worktree was removed by another session mid-run.** I recreated it on the same branch and rebuilt the execution ledger from the committed plan. One task report was lost; its content is in the plan.
- **The hosted runners' 30-minute job cancellations** (a stalled package mirror) were rerun with `gh run rerun --failed`.
- **`ci-gate --class1a linux` in the brief belongs to MAWS's own `scripts/ci-gate.sh`.** The plugin's `ci-gate` refuses that option.
- **A shell that inherits a session's id is refused as an agent's act by `sminos task done`.** This is as designed; A4's human act was run with the variable unset.
- **Both runners moved to sminos 1.74.x (set 7) and then 1.75.0 during the run.** The counted dry runs ran on 1.74.1, and the set the board reads is unchanged across both.

## Residue

1. **Share the two live rigs' step scaffolding.** The page's and the app's rigs each grew B6's steps, a few hundred lines apiece, over shared support. A pass that shares the step scaffolding makes the next child's rig cheaper.
2. **Move the Reopen cases out of the page's `board-drawn.spec.ts`**, which is past 1,000 lines, to a board-owned spec, if the page's holder agrees.
3. **Keep the list on Open when a card reached by an address closes** (the owner's ruling, 2026-12-03: "Stay on Open"). Today, a card reached by a link, ⇧⌘J or the app's relaunch, with no tab change or row press since, moves the list to Closed when Done or Decline closes its task. The cause is the `tab` derivation in `src/renderer/src/task-board/TaskBoard.tsx`: when nothing pinned a tab for the chosen task, the tab comes from the task's state. The fix should pin the tab once, when an address first shows a card, and keep P17's other rule: an address that names a task already closed opens under Closed.
