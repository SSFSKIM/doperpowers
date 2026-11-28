# Task Board, B1 M1 — execution report (2026-11-28)

> **Executes:** `docs/doperpowers/plans/2026-11-27-task-board-b1.md`, milestone M1 only (gate G1), built from the text at `5d509ad59`. **Composite:** `docs/doperpowers/specs/2026-11-27-task-board-design.md`, child B1. **Branch:** `task-board-spec`, whose pull request carries both documents and M1.

## How it ran

The work ran through `doperpowers:subagent-driven-execution`:
- One `doperpowers:task-executor` built M1, and the same executor was resumed for every fix round.
- One `doperpowers:task-reviewer` reviewed it at the dependency frontier.
- The whole-branch review ran through `doperpowers:review-code` at the medium rung that the document's Verification names.

The pre-flight found the plan sound, and `origin/main` (`40b79a7d1`) was already the branch's base, so the merge was a no-op. The one change it made was a line in "How it lands": M1 lands on the spec's own branch, by the dispatching session's ruling.

| step | range | result |
|---|---|---|
| pre-flight | `5d509ad59..4e527dec3` | "How it lands" names the branch |
| M1 built | `4e527dec3..601ffa971` | gate GREEN |
| task review, round 1 | 6 Important, 2 Minor, plus the coordinator's refused-then-reopened test | fixed in `ae692122e`, gate GREEN |
| task review, round 2 | 2 Important (introduced by round 1), 1 Minor | fixed in `5b773a653`, gate GREEN; review clean |
| spec write-back | `fb92b3816`, `ab1c32252` | as-built interfaces, Progress ticked, the composite writer's list |
| whole-branch review, round 1 | 1 P1, 6 P2 | fixed in `3433398f7` (code) and `cf7870475` (document), gate GREEN |
| whole-branch review, round 2 | 2 P2, 1 P3 (document) | fixed in `5cba68a99` (document) and `9cd7e1354` (code), gate GREEN |
| whole-branch review, round 3 | verdict correct; 1 P3, left as is (below) | converged |

M1's gate line is `ci-gate --gates sminos,sminos-suites-a,sminos-suites-b,sminos-suites-c,shell-lint,version-bump`. It was GREEN on `601ffa971`, `ae692122e`, `5b773a653`, `3433398f7` and `9cd7e1354`. Every commit after `9cd7e1354` touches only the two documents and this report.

## Decisions the dispatching session confirmed

Each of these was checked by the dispatching session against the design.
- **Ten readings of gaps.** These are the README's "Readings fixed with the set", and the session kept them.
- **Every first verdict is kept by its key, refusals included.** Re-judging a refused line was tried and dropped. A keyed comment refused `closed` applied after a reopen, and a `done` on an id not yet made would apply once that id was made. §3 now says that a retry after a refusal needs a new key.
- **One limit of the /clear pair is accepted.** When both of its writers fail, each past its 10 s wait, the alias is released anyway. It goes to D5 through the B1 document's list for the composite's writer.

## Decisions made in execution

These are recorded in the B1 document's "As built" paragraph under M1:
- The record hook's pair write pauses its alarm and moves its wall-clock deadline by the same time.
- The start hook's timeout is 30 s.
- The bind runs after the record hook's join.
- A pair is replaced when a reopened session is cleared again.
- The door's memo is reset when the pairs change, and a `shown` uses no memo.
- A door line where no store exists makes the store.
- The door's wire rules beyond the schema are published with rejection vectors.

## Left for later

- **`shown --keys` resolves the target once per outcome** under the store's lock (whole-branch review, round 3, P3). This costs one membership scan per waiting outcome at a start. Most starts mark a few keys, so it was left as is. A memo scoped to that one step would restore a single scan.
- **The illustrative history in `examples/state.json`** counts sequence slots only for the outcome and the final `shown` step (task review, round 3, Minor). It does not change how a snapshot is read, and it matters only if the example is replayed as a history.
- **Unguarded `daemon_log` in `release_alias`.** The release's own failure handler in `sminos.py` calls `daemon_log` unguarded. That predates this branch and is outside the task path, which M1 made best-effort.
- **Notes for M2.** M2 replaces `told_of` with §3's table and writes `send: due`, and its hourly duty also prunes the kept keys of unknown ids.

## M3 — the `task` verbs (2026-11-28)

Built on `task-board-b1-m3` from `main` at `f695ab504`, once the `task` plugin's change to `create` and `claim` (#648) had merged; one PR. One `doperpowers:task-executor` built it and was resumed for the fix. The milestone's review was `doperpowers:review-code` at the medium rung the document names; the dispatching session ruled that, for a PR of one milestone, it stands in for a separate task review of the same range.

| step | range | result |
|---|---|---|
| M3 built | `f695ab504..5db5b5bc6` | `ci-gate --gates task,version-bump` GREEN |
| review, medium | 2 P2 | one fixed in `0c0844640` (gate GREEN), one recorded |
| main merged in | `497d8d875` | the doperpowers bump on main had moved past the base |

Decisions made in execution are in the document's "As built" paragraph under M3. Recorded, not fixed: the ticket-number refusal of `revise`, `withdraw` and `reopen` reads only the first argument, so `task revise --title X 7` reaches sminos and exits 1 or 3, not 2. The plain form the document names exits 2, and sminos refuses the others. Found for another writer: the ticket board's spec still says the human's verb names stay unused (the document's list for the composite's writer).

## M2 — telling the asker now (2026-11-28)

M2 was built on `task-board-b1-m2` from `main` at `8aaa9c9ae`, after B1a, and lands as one PR. One `doperpowers:task-executor` built it and was resumed for each fix round. The milestone's review was `doperpowers:review-code` at the high rung that the document names, with `doperpowers:reviewer-high` resumed for each re-review. By the dispatching session's ruling, U2's live check runs after the merge on the released sminos.

| step | range | result |
|---|---|---|
| M2 built | `8aaa9c9ae..a74d68809` | gate RED 1/6: B1a's act-step test counted the sending's second replace |
| test fixed | `5d1fecab5` | gate GREEN 6/6 |
| review, high, round 1 | 4 P1, 3 P2 | all fixed in `5a549c10e`, gate GREEN |
| re-review, round 2 | 2 P2 | both fixed in `785c32615`, gate GREEN |
| re-review, round 3 | 1 P2 | recorded (below); review converged |
| rebased onto #655 | `426559c59..` | the version lines kept 1.63.0, and main's other versions were restored in a commit of their own |

Decisions made in execution are in the document's "As built" paragraph under M2. Two things are recorded rather than fixed:
- **The ended line's project is looked up at the append.** An ended session reopened in another project, in the instant between the decision and the append, takes the line there. It is rare, and it costs one misplaced log line.
- **A door that dies before the ended line loses the line.** The start line still names the act if the thread returns.

Two things went to the document's list for the composite's writer: the published set's README still describes the time before M2, and the bridge's `tell` puts a line of its own before form A.

Friction: a rebase conflict on the version lines was resolved with `git checkout --theirs`. That took M2's whole `marketplace.json`, which held the stale doperpowers and task versions. `git diff origin/main` caught it before the push, and a commit restored main's versions.

## The help fix, beside M2 (2026-11-28)

B5 found that `task assign-human --help` was a usage error. The cause was that `sminos task`'s verbs were parsed with `add_help=False`. I fixed it in #655 (sminos 1.62.1, task 0.3.1), which has merged:
- each verb now answers `--help` before the registry's migration;
- the texts describe each flag and whose it is;
- `decline --reason` is required.

A low-rung review raised 1 P1 (help ran the migration) and 6 problems in the help texts, and all were fixed before the PR. The rebase moved M2 onto it.

## U2, M2's live check (2026-11-28)

U2 ran on the released sminos 1.63.0, once it reached the plugin cache, through one opus subagent with throwaway `u2-` seats in scratch directories. Cases (a) to (d) passed, (e) held the frame in `bypassPermissions`, and (f) was not at hand. The account is in the document's Outcomes, after M4's entry.

Friction: the subagent's first brief asked a seat to reply to its spawner. A subagent sends under its parent's address, so the reply reached the dispatching session, which relayed it. Later seats were told to message no one. Side findings went to the dispatching session: a local `sminos spawn` started a `bypassPermissions` seat under an `auto` ceiling, and `sminos task waiting` prints local times.

## M4 — the session's side (2026-11-28)

M4 was built on `task-board-b1-m4` from `main` at `2e720fc53`, by one `doperpowers:task-executor` resumed for each fix round, and reviewed through `doperpowers:review-code` at the medium rung.

| step | range | result |
|---|---|---|
| M4 built | `2e720fc53..7953bc8e6` | gate GREEN; live `subagent` 8/8, `attributed` 10/10 |
| rebased onto `f89c328d9`, rebumped | `..6f6a657a8` | sminos 1.65.0, above the question sheet's 1.64.0 |
| review, medium, round 1 | 1 P1, 5 P2, 2 P3 | the P1 and P2s fixed in `f4fe3c242`, gate GREEN; the P3s recorded |
| re-review, round 2 | 1 P1, 1 P2, 1 P3 | the P1 and P2 fixed in `942432717`, gate GREEN; the P3 recorded; the fix checked by the controller |
| rebased onto `f16bbad19` | | the document's write-back |

The decisions made in execution are in the document's "As built" paragraph under M4. The recorded P3s are in M4's Outcomes.

A slip of my own, found here: M2's write-back (#656) replaced the "For the composite's writer" heading with M2's Outcomes entry, which left that list without a heading on main. This commit restores it.

## The no-abbreviation fix, beside M4 (2026-11-28)

B5 found that `sminos task assign --body "text"` was read as `--body-file` through argparse's prefix matching, and lost the call: 2 of 85 sessions under the words hit it. The fix is its own PR (sminos 1.64.1). The verbs' parser turns `allow_abbrev` off, and `assign`'s body help says how the human knows the task is done (R15). `task`'s human verbs hand their arguments to these verbs unread, so the fix covers them too. With it, an abbreviated `--asker-a…` is refused by sminos; M4's attribution still counts it as the flag, which leaves such a call unchanged, so it is harmless.

## The acceptance and M5 (2026-11-28)

The acceptance ran on the released plugins while M5's words were being built, since M5 touches no behaviour. One opus subagent drove it, through tmux terminal sessions and background seats. `task` ran from the marketplace clone, at the dispatching session's ruling, because the plugin is not installed on this Mac and installing it is a question still open with the owner. All eight steps passed. Step 8's three-day part ran under the dispatching session's guards, and its after-check was confirmed against the snapshot. The two findings became #663 and #664.

M5 was built on `task-board-b1-m5` from `68520df54`, by one `doperpowers:task-executor` resumed for two fix rounds, and reviewed through `doperpowers:review-code` at the medium rung.

| step | range | result |
|---|---|---|
| pre-flight | `6cd19a8ec` | M5's Decisions and the composite's X7 hold the dispatching session's rulings |
| M5 built | `..e2276fe13` | `ci-gate` whole GREEN, 15 of 15; B5's words eval broken (3 FAIL, no gate) |
| eval and pointer | `ece71801f` | the eval reads the shipped help; the pointer reworded; `ci-gate` whole GREEN |
| review, medium | 2 P2, 1 P3 | all fixed in `31a0aef0a` (the guide line's install check follows the engine), gates GREEN; converged |
