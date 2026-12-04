# FV3 execution report (2026-12-04)

**Status:** DONE. PR https://github.com/SSFSKIM/doperpowers/pull/751 is open and ready for review. Base `main`, merge base `00b07ca83`, head `a900c72c6`. ci-gate was GREEN on the head (run 47390008727).

## How it ran

The work went through subagent-driven execution, one opus/high executor per milestone and a sol/xhigh task reviewer for each. The ledger is in `.doperpowers/sde/2026-12-03-fleet-view-fv3-channel-act/progress.md` (gitignored), alongside every executor report and review package.

| step | commits | review |
|---|---|---|
| refresh pass: parent re-pinned at `72b72b396`, the writer list pruned | `c6b1ebbe4` | — |
| M1: the person's pin; `channel show --json`'s `lead_event`, `pins`, `mine` | `ca3904de1..1f446fa5e` | clean after 2 fix rounds |
| M2: the ledger, the door, add/remove/pin/unpin, the published set | `f969dd8bb..853331727` | clean after 3 fix rounds (I made the last one, one line) |
| merge main, sminos 1.79.0 | `e64ea9cb7` | — |
| M3: create, retire, the acceptance, the suite split, TECH-DEBT | `4902a253f..112fd9607` | clean after 3 fix rounds (I made the last one, a few lines) |
| merge main, sminos 1.80.0 | `e9e88178a` | ci-gate GREEN |
| branch review (reviewer-high), 13 findings, then a re-review with 4 more | `4b683d62e`, `e43edbe31` | stopped by the coordinator's rule |
| Outcomes & Retrospective | `a900c72c6` | ci-gate GREEN |

## Decisions and spec changes (all written into the spec)

- **Parent pin.** The plan is re-pinned to `2a55ec637`, and the composite has now taken all nine entries of "For the composite's writer".
- **Durability, narrowed (the coordinator's ruling).** The once-only guarantee covers an interrupted process, and the effect is as durable as any sminos append. This is in K1/K2 and listed under "Limits accepted".
- **Lane B.** A retire refuses any lane B session, whatever its state (the coordinator's ruling, ahead of #711). This is in K11 and M3, with tests.
- **§5's strict receipt reader is dropped.** A request carrying the key's id that `appended_here` cannot confirm gets no answer.
- **§4 gains `Unkept`.** Its only use was M2's "not served yet" refusal, which M3 removed.
- **K10's list of reads grew with each review.** It now covers:
  - every registration, through `known_logs_strictly`;
  - uncached reads: `requests_of(fresh=True)`, `get_strictly`;
  - a channel's emptiness and a thread's project: `held_strictly`, `membership_in_effect_strictly` and `last_project_strictly`, sharing the ordinary readers' scan and fold through an opt-in `unread` list;
  - a process, a lane, a seat's project (`seat_project_strictly` with `reads_whole()`, which honours the privacy guard first), the welcome, and the org's directory (`org_strictly`).
- **K9/K10/M3: the end's lookup reads the intent's project's whole log strictly.** This is reconciled to what was built. The accepted cost: an unreadable writer file of a peer holds door retires in that project unanswered.
- **`unsent` counts `channel-env`** (M1, accepted by the coordinator).
- **Version.** Main took 1.78.0, then 1.78.1, then 1.79.0 while the branch ran. Main was merged twice, and sminos now stands at 1.80.0.

## Contradictions noted

The repository has no `.doperpowers/repo-facts.md`, so there was nothing there to apply. The dispatch said to bump in "the same commit as the change"; the bumps after the first went into the merge commits that resolved main's later numbers.

## Environmental friction routed around

- **A loaded machine.** The load average reached 175 during runs. A devcloud stand-in's 1-second limit, and some timing-dependent channels tests (delivery wake, sender against daemon, manager bridge), failed once each under that load. Each passed when run alone, and CI ran green. Every executor and reviewer was told to run suites one at a time.
- **Two warnings from before the branch.** A ResourceWarning in `test_threads_stopped.py` and an enrolment warning from `test_channels_names.py` were both checked against the base commit and appear there too.

## Unresolved review findings (in the PR and in TECH-DEBT)

1. The retire finisher can append a second `retired` after a machine rename while a former writer's file cannot be read. The journal's finisher was off limits to this branch.
2. A permission flip within one call can keep a "no thread" refusal. The refusal is visible to the owner.

## Residue

- **Move the task door onto `sminos_doors`.** `sminos_doors.read_lines` and `digest` duplicate `sminos_tasks.py`'s copies; moving the task door onto the shared module removes the duplicate, perhaps with H6's words gate.
- **`migrate()` stops every verb.** A seat record that parses as JSON but is not an object makes it raise AttributeError. This predates the branch and is in TECH-DEBT.
- **`channel lead` can leave an empty writer log file** on its rename and head-wait refusals. This predates the branch and is in TECH-DEBT.
- **Two lines for the composite's FV3 section.** The lane B refusal and the narrowed durability guarantee are now in the plan, not yet in the composite.
