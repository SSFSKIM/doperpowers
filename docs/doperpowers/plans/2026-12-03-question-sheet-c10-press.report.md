# Question sheet C10: execution report (2026-12-04)

This is the executor's account of carrying out `2026-12-03-question-sheet-c10-press.md`, the plan beside this file. The plan's `Progress` and `Outcomes & Retrospective` are the short record. This file holds the detail behind them.

## Status

**DONE.** All three milestones are built and reviewed.

- **doperpowers:** pull request #735 is merged as `71b1374a9`. It closed #724.
- **MAWS:** branch `question-sheet-c10` is at `dca34c4c9` and its gate is green. Its pull request waits for the dispatcher's word.

## What was built

| Milestone | Where | Result |
|---|---|---|
| M1: the press's line, `press.jsonl`, the bound judged by the step, the pressed time in the envelope, `sminos sheet version`, the set at version 4 | doperpowers | `5349e328a`, review fixes `7dfc7fe85` and `1fe2f26ad` |
| M2: the module checks the press file; the real sminos 1.77.1 run beside this version; Acceptance 22 on a real record | doperpowers | `78d3bea46` to `831e3e155` |
| Branch-review fixes | doperpowers | `23c85c027` to `ac4aa9659`, then `95e6d2e8c` and `a4af14ad2` |
| M3: MAWS pins the set at version 4 and reads it with the reader as it stands | MAWS | `843a0383b` to `dca34c4c9` |

sminos went from 1.77.1 to 1.78.0. The set's digest at the merge is `70170b29eb5a9c8b349ac77a547ff1b45f3ce5f6033d904d13f2d7609eeb6994`.

## Evidence

Every suite and gate ran on GitHub Actions. On the MacBook, the only programs run were the two set generators.

**doperpowers gates** (all ten, via `ci-gate`):
- M1: run 47201277096, green.
- M1 after its fixes: runs 47206086812 and 47209401902, green.
- M2: run 47245467460, green. After its fixes: run 47248792089, green.
- Branch-review fixes: run 47264428647, green.
- Last code and set commit (`a4af14ad2`): run 47267164585, green.

**RED before GREEN:**
- M1's suites against the base code: run 47200258546.
- The module's lost-nudge test: run 47242273326.
- The check that reads `pressOffset`: run 47248620239.
- The branch-review fixes: run 47264429018 (a FIFO hangs `show`, `probe` and `put`; a bad keeper used as a path; `--session ""` exits 0; `show` breaks its schema after a rollback).

**MAWS gates** (class 1a on the pool):
- Rehearsals before the merge: 47244606393, 47247908516, 47266836601 and 47267245900, all green. The last one read the set that merged.
- Landing: runs 47270980314 and 47272771848, green.
- Planned red: run 47236043720. It copied in the set with the walkers unchanged, and 24 tests failed, all on version-4 cases.

**Reviews:**
- M1 task review: three rounds.
- M2 task review: two rounds.
- doperpowers branch review, high rung: three rounds (six findings, then one, then one), then a clean narrow check.
- MAWS branch review, medium rung: one finding, then a clean narrow check.

## Decisions made during execution

These are written into the plan where a later reader needs them.

- **Reader snapshot (J16).** It compares the record's identity as well as `seq` and the inbox's size. A record made again at the same path can reach the same `seq` and size.
- **Nonce first.** The door mints the record's nonce before it writes a press's first line, and refuses the press if it cannot. So every record that holds a press's line has a nonce.
- **Record files.** Every one is opened without following links or blocking, and must be a regular file. Before this, a FIFO could hang a reader, or hang a press while it held the lock.
- **Press lines keep `keys`.** A press's line keeps the optional `keys` member that a line of today's has.
- **Reader order.** The reader looks up a press's key before it judges the picks, the same order the step uses.
- **`version` exits.** `sminos sheet version --session` checks the stored keeper before using it as a path, and refuses an empty address. A record it cannot read is exit 1, not exit 3 ("no sheet").
- **Module check.** It stats the inbox and the press file at the same time, so a check takes no more turns than before.
- **Row 12a, a new stated limit** (the composite's writer ruled it on 2026-12-04). After a rollback, a line of today's under the key of a stale dismissal is applied by the earlier step. Only a sender that ignores the contract makes such a line. `show` still reads the record correctly. It is logged as TECH-DEBT row 68, and the plan lists it for the composite's writer.
- **Digest vectors.** Three extra vectors (DEL, U+2028 and U+2029, each alone in a question's text) were added at the coordinator's request.

## Things worth knowing

- **The set's README is a contract and needs reviewing like code.** Four of the branch review's findings were README sentences. Each one changed the digest and cost another MAWS rehearsal. After the first rehearsal the set changed five times, so tying the merge to the digest of the last rehearsal mattered.
- **A test that only checks that something parses proves little.** An empty list is valid. The MAWS review caught one such test.
- **`ci-gate` in MAWS can give up when Actions is slow to start a run.** Follow the late run with `gh run list --commit <sha>` instead of pushing again.

## Not verified, as the plan says

- §W10 row 6 and row 12 (TECH-DEBT rows 65 and 66).
- Row 9, which belongs to H4.
- The stated limits are TECH-DEBT rows 65 to 68.

## Residue

- **`sminos/tests/test_sheet_press.py` is about 1,300 lines.** Its earlier-copy cases could become their own suite in the same gate. Worth doing before the next child adds to it.
- **`sminos-suites-c` prints ResourceWarnings and a thread traceback** from `test_rpcs.py` and `test_scale.py`. This was there before this work. It makes a real warning harder to see in that gate's log.
