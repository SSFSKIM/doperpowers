# Task Board B8, M1 — execution report (2026-12-04)

The execution of M1 of `docs/doperpowers/plans/2026-12-04-task-board-b8-defer.md`, on the branch `task-board-b8-m1`
cut from `main` at `6bc0a99a3` (which holds #742). M2 and M3 are MAWS's and wait for B7 to land there.

## What was built

- `sminos/skills/sminos/scripts/sminos_tasks.py`: the door's `defer` (`_defer`) and `undefer` (`_undefer`); one
  rule for a standing deferral (`deferred_of`, by `today()`, the machine's date); `told_kind` and the word
  `deferred` in the start line, the ended line and `waiting`'s text; the fourth form in `notice_text`; a done, a
  decline, a withdrawal and both reopens ending a deferral (`_ends_deferral`); the readers' `deferred` on every task,
  outcome and waiting row; `list`'s order and cell, `show`'s line and history, `status`'s counts; the verbs
  `defer` and `undefer`; `SET` 8, `FORM_DEFER` 4. `sminos.py`'s usage names the two verbs.
- The published set at version 8 (`sminos/tests/tasks-contract.gen.py` into `sminos/types/tasks/`): 74 cases, 20 new.
- What agents are told: the skill's one definition, the help's `list` and `revise` entries (30 lines), `words-v7`
  and `DEFAULT_WORDS`, the B5 words document's copies.
- Versions: sminos 1.78.1 to 1.79.0; `task` 0.6.2 to 0.6.3. The set is 8: H6 had not merged.

## Tests

- New `sminos/tests/test_task_defer.py` (suites-c), and `FourthForm` and `Deferral` in `test_tasks_telling.py`;
  `test_tasks.py`, `test_task_files.py` and `test_tasks_contract.py` updated for `set` 8 and the new shapes.
- E.f ran in this checkout, not skipped: the scripts of `6bc0a99a3` (the set's version 7) over a store this door
  wrote, through remind, show, list --json, the notice, a due sending resolved, and the door's done.

## Review

doperpowers:review-code at high, two rounds: seven findings, then three, all taken; none touched the telling or the
wake. The plan records each under "What M1's building settled".

## Friction

None that blocked. A first ci-gate run was stopped when the review's folds moved the head; the gate's verdict is
for the final head alone.
