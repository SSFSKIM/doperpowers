# Task Board B7: the executor's report

This covers the execution of `2026-12-02-task-board-b7-files-html.md`, M2 to M8, and B7c, the follow-up change the owner's report opened. The plan's Progress and Outcomes & Retrospective sections are the durable record. This report adds what a reader of the run needs beyond them.

## What landed

| Landing | MAWS PR | Merged onto master | What it carries |
|---|---|---|---|
| B7a (M2 to M4) | #1039 | `e734c6a4f` | The pin at set 7, the model, the service's file read and staging, the wire (3.76); the page server's file routes and frame host; main's sealed-frame token. |
| B7b (M5 to M8) | #1065 | `0d888caae` | Files drawn, HTML drawn in sealed frames, the human attaching, pictures of both surfaces, and B7's steps in the live rigs. |
| B7c (MAWS #1055) | #1068 | `49a27144c` | A card's path links open in the app beside the writer's session. The daemon admits a file that the board's own record shows the session linked. An agent's comments are drawn as Markdown. |

The doperpowers side is the plan and its progress, on branch `task-board-b7-progress` (DP_PR). M1 (sminos set 7) landed earlier as doperpowers #707.

## Evidence at each landing head

- **B7b at `e6326ad68`:**
  - Hosted Linux `static,unit,probes,e2e:sheet-page,e2e:desk-web`: run 47573934810.
  - Hosted lane-a: run 47573926442.
  - At `dba292f6e`, before the master merge:
    - Linux 47563530873, with one unit flake outside the change (`test/endpoint/sheet-hub-walk.local.test.ts`), rerun green in 47565527560.
    - Lane-a 47563525763.
    - The mini's app dry run, B7's steps 15 to 22 all ok (CI-opt run `dba292f6e571-20261205T213500Z`).
  - The mini's page dry run at `a9cbee5da`, B7's steps 20 to 29 all ok (`a9cbee5dab46-20261205T192522Z`).
  - The mini's lane-a, 70/70 at `ea0fc7e45`.
- **B7c at `715fab174`:** hosted Linux 47576837309 and hosted lane-a 47576839864.
- **Test-first:** every milestone and every fix round ran its new tests red first. The run ids are in the plan's Progress and in each PR body.
- **The owner's look** (the human task t43): "looking fine", 2026-12-05. That covered 36 pictures at `0f984be78`.

## Reviews

- **B7b:**
  - A task review per milestone.
  - A branch review at the high rung, with its re-review.
  - Its unresolved findings are five rows in MAWS's `docs/tech-debt-tracker.md`, dated 2026-12-04.
- **B7c:**
  - A medium review of the change, with the admission lens, then a fix wave of seven items. The coordinator's session-order rule was among them, and it covered one finding.
  - A medium re-review of the fix wave. It found two read-order races, fixed by ordering the closed texts by the board's `seq`. That was the last round, and review converged there.
  - ux-wave read the services side: yes, with a header comment and a `?? null`, both done.
  - Recorded, not fixed:
    - Board admission includes editing: this is the design, U6e.
    - A successor's revised words count as the asker's: tracker row.
    - A `file:///` link on the page is refused with no title: tracker row.
    - Pruned closed evidence and the open-`seq` map's growth: both by design, and noted in `texts.ts`.

## What went off-plan, and how it was handled

- **The rigs' first mini runs** came after the code was done. Each of their three failures was the rig's own, and each was fixed in the rig:
  - **The set guard.** B8's M1 shipped set 8, and the guard demanded set 7 alone. The coordinator ruled: accept the pin or a later set that keeps set 7's acts, each under its digest. That became `LATER_SETS`. I verified the set-8 digest against doperpowers' published `MANIFEST.json`.
  - **A literal set 7** in step 28's expected answer for `task stage`.
  - **The app's step 22 pressing Open** before the relaunched board restored step 21's closed choice. The first diagnosis was wrong: the step's `finally` relaunched the app before its failure evidence was taken, so the evidence showed a fresh app. A second run with evidence kept before the cleanup settled it.
  - On the way, a local reproduction with the real sminos code showed that sminos 1.73.0 reads a set-8 store correctly.
- **B7c was scoped mid-run.** The owner reported that a card's file links did nothing. The coordinator ruled it a separate change, #1055, with these rulings:
  - An agent's comment is Markdown; a person's stays plain.
  - A link opens in the session of whoever wrote it.
  - The daemon's admission meets ux-wave's three conditions: no sminos run per check, fail closed, and authorship read by the daemon.
- **An API connection error** (ECONNREFUSED) stopped me and the B7c executor once. Both were resumed.
- **The trailer:** the harness briefly said to drop attribution, then reinstated it. The coordinator confirmed keeping the `Sminos-Session` line.

## Environmental friction routed around

- A shell warning (`child setpgid … Operation not permitted`) prints on some commands in this sandbox. It is harmless.
- When I stopped the first ci-gate calls on B7c's bare merge, they left their `ci/` branches behind. I cancelled the runs, deleted the branches, and gated the next head instead.

## Residue

- **An Open press right after launch can be undone by the restored closed choice** (MAWS, `src/renderer/src/task-board/TaskBoard.tsx`, the `tab` rule). When the board relaunches with a closed task chosen, an Open press made before that choice is restored gets moved back to Closed. The rule predates B7, and a second press holds. Found by the app rig's step 22.
