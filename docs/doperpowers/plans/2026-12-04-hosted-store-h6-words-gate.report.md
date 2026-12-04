# H6 G-words: execution report (2026-12-04)

**Status:** DONE_WITH_CONCERNS. PR #762 (https://github.com/SSFSKIM/doperpowers/pull/762), ready for review, "Part of #723 (G-words)". Range `ecd2b7ec9..5e42cc86a` on `h6-words-gate`; sminos 1.86.0. `ci-gate 5e42cc86a` GREEN (https://github.com/SSFSKIM/doperpowers/actions/runs/47438237076).

The concern is #760, which this branch leaves as ruled: a pre-existing reconcile path can still end a reply's receipt.

This file is left uncommitted beside the plan, so the PR head stays the one CI verified.

## How it ran

The plan was run with doperpowers:subagent-driven-execution, one task-executor (opus) per milestone and a task-reviewer per milestone; the ledger is under `.doperpowers/sde/2026-12-04-hosted-store-h6-words-gate/` (gitignored), and the per-task reports are there too.

- **Start:** `origin/main` (sminos 1.82.0, question sheet C7) was merged in first.
- **Landing:** `origin/main` (1.84.0, Peers S1 PRs A and B) was merged last, then the bump went to 1.86.0, because #758 claims 1.85.0.
- **M1, the reply store and the delivery on a word:** `7dcbfea9e..f801005f7`. Three review rounds; the last finding (an impossible date escaping the strict read) I fixed myself.
- **M2, the asks, the passes and the listing:** `d329051df..48d13c0e5`. Two fix rounds. CI caught one thing: the A6 test fetched the older copy by a short SHA, which a shallow clone cannot do. It was fixed in `83a2870ae`.
- **M3, the door, the published set and the acceptance:** `9634bccf2..43fffc164`. Two fix rounds.
- **Branch review (review-code, high):** ten findings, five fixed in `6c14359b6..21ad10b9d`, five recorded in TECH-DEBT. One re-review closed four of the five fixes; what remains of the fifth is the reconcile path, ruled out of this branch and registered as #760. The review then stopped.

## Spec statements revised in place

Each was revised in the plan's own text: Progress, the "As built" paragraphs, G8, A7 and Constraints.

- **A7:** a reply's inbox frame carries no reply line. A reply has no sending session, like every `<machine>/human` frame.
- **M1's Proves, "owed and marked":** a hold leaves no mark, per G15's table.
- **§3 `taken`:** it also keeps the verdict's `words`, because `held_line` reads the machine's ceiling when it is called.
- **G8:** a held reply's words close "else it is not delivered" in place of "else it stays in the log" (`held_line(ending=)`).
- **Version:** the next free minor at landing.
- **Constraints, "not touched":** the receipt-release fix also reaches a log event's crash race, where a pointer now goes instead of a second body. Ruled by the coordinator to keep.

## Interface facts for H5 and MAWS

- Under `peer`, the frame and its envelope say `from press`. MAWS's `peerMessage` (arrival.ts at c8ec32b44) reads `from human` as the owner's own. The frozen event keeps `from: human`.
- An answer to `press?` is bound sminos-side to the `(writer, seq)` of the event asked about. The wire shape is the plan's §4.
- `press?` goes only after a current `member` frame for the session's project is on the lane, never for a reply at one of G14's ends, and with the hold read last.

## Recorded, not fixed

Each is listed in `docs/doperpowers/TECH-DEBT.md`, in the section "Recorded by H6's words gate's reviews", with its trigger. Under the stopping rule each is a label, no answer, or a refusal in a broken home:

- a wrong settlement label;
- a receipt or `.tmp` file that outlives its reply;
- the door's narrow races;
- `release --end` followed by a reopen;
- a key reused after `KEPT`;
- `on_press` running on the consumer;
- a malformed `press` stopping the ask pass.

## Friction routed around

- A test of `test_channels_delivery` flaked once during M1 and did not recur.
- `test_holder_deliveries`' `Grace` test failed once under nine suites run in parallel, and passes alone.
- Neither is this branch's.

## Residue

- #760 (registered at the coordinator's instruction): the reconcile retires a lane B session whose engine record cannot be read.
