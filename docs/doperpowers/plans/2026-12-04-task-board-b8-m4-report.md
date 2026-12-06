# M4 report — sminos and `task`: a session's done, any session's reopen, the door's `dismiss`, the readers, the fifth and sixth forms, the words; the set at version 9

Worktree `.claude/worktrees/task-board-b8-m4`, branch `task-board-b8-m4`, cut from main `e29f99e69` (set 8; H6 not
merged, so this publishes 9). sminos 1.89.0 -> 1.90.0, task 0.6.4 -> 0.7.0 (a new verb).

## What I implemented

**sminos_tasks.py** (`S/`):
- `SET = 9`, `FORM_SESSION = 5`, `FORM_REOPEN = 6`, `LINE_FIELDS["dismiss"]`, `VERBS` + `dismiss`, the usage; `IN_SESSION`
  reworded to §43's text.
- `closer_of`, `closer_reads`, `by_of`, `closing_entry`, `closings_of` (§43's one shape and one reader of an entry).
- `told_kind` gives `session-done` / `session-reopen` where `by` reads; `word`, `ended_line` ("was completed" /
  "was reopened"); `notice_text` writes the fifth and sixth forms only for form exactly 5 + kind done + by reads, and
  6 + kind comment + by reads, else the first form; `start_line` in sentences (`acted`, `others`, `reopened`, `more`
  once in the last printed), the human's sentence byte for byte as before.
- The door: `dismiss` (unknown / closed / stale / applied) through `_dismiss`, `_closes` (done + closing, kept in
  `closings` when it makes no outcome, deferral ended). Nothing in MADE.
- `settle_made(told, task_id, key, target, memo=None)`: door_line's inline sending moved here unchanged; door_line and
  both session verbs call it.
- `_session_done` (session `done`): args checked before the store is read (note first, then the human's flags);
  closer read; one step; target read once (`target_of(st.state, t, {})`); own -> `closings`, no outcome; another's ->
  outcome form 5 with `by`, wake = class is blocking, `told_of(target, t, {"act":"done","wake":None}, o)`, due made in
  the step; prints `t7 done` then settles.
- Session `reopen`: `_the_askers` dropped; another session's -> outcome form 6 (comment kind, "", wake false, by),
  the comment's `outcome` its key, told as `{"act":"comment","wake":None}`; prints then settles. Reads/writes no
  `closings`.
- `cmd_dismiss` through `human_act`; parser help per §45.
- Readers: outcome `by` (null unless it reads), `closed` via `reader_closed` (by only where it reads, dismissed only
  where true), task `closings` always; `waiting` rows `by`, and the text form's word from `told_kind`.
- `show`: second line `done by <who>` / `done, dismissed by the human: nobody was told`; history lines for the form-5
  and form-6 outcomes and for each `closings` entry (dismissed / done by).

**The published set** (`T/tasks-contract.gen.py` -> `sminos/types/tasks/`, version 9): schemas (CLOSER, closed's
`by`/`dismissed`, READER_CLOSING, outcome `by`, task `closings`, reader requirements, waiting row `by`, `dismiss`
line and verdicts); 33 new fixtures (all of §43's list); `read_as` gives outcome `by`, comment `files`, task
`closings` (in closing_entry's key order); examples (state.json gains t14 another session's done, t15 own done then
another session's reopen so `closings` holds a closing a reopen undid, t16 dismissed; list.json a t5 another
session's done; lines/verdicts/rejected/invalid gain dismiss); grammar v5/v6 patterns, examples (carry `by`),
near-misses, the start rule's `others`/`reopened`, the ended word; README "How a task closes" reading and Versions 9.

**Tests:** new `T/test_task_closers.py` (29 tests, registered in run-sminos-tests.sh beside test_task_defer.py);
`T/test_tasks_telling.py` gains `SessionClosing` (7 engine-level tests); `T/test_tasks_contract.py` (version 9;
`session_made`, the outcome-to-verdict rule's second source as M4's Decisions word it; forms v5/v6; example `by`);
set-8 -> 9 assertions and the refusal's words in test_tasks.py, test_task_defer.py, test_task_files.py.

**task plugin:** `human.py` (`ONLY_HUMAN["done"]`, ticket-number check, `done` unbounded, docstring),
`human_help.txt` (§45's three entries, still 30 lines), `skills/human-tasks/SKILL.md` (§45's item), stand-in `sminos`
gains `sleep` for a task answer, `test_human.py` (done form, ticket number, help, `TheFrontsBoundTest`).

**Words and docs:** `tests/output-styles/task-board/words-v9/` + `DEFAULT_WORDS`; the B5 words doc's copies and a
section "How a task closes (B8, `words-v9/`)"; `sminos.py` usage; `sminos/README.md`; `docs/whats-inside.md`'s task
board row; `tests/output-styles/test-task-board-logic.py` (its three checks that a session's `done` is refused now
use the human's `decline`).

## Tests and results

- Focused (all green): test_task_closers.py 29/29, test_tasks_contract.py 23/23 (the generator's `--check` among
  them), test_tasks_telling.py 81/81, test_tasks.py 83/83, test_task_defer.py OK, test_task_files.py 47/47;
  task/tests test_human 15/15; tests/output-styles/test-task-board-logic.py "all passed".
- Full `bash sminos/tests/run-sminos-tests.sh` in this worktree: 2 of 2761 assertions failed, both outside this
  change: `test_sheet_moved.py` and `test_sheet_press.py`, each one error where `bridge_standin.StandIn` reads no
  hello from its child. Both fail the same way on the base with my changes stashed (`git stash -u`, run, pop):
  `test_sheet_press: 37 passed, 1 failed`, `test_sheet_moved: 61 passed, 1 failed`. Environmental here (the long
  worktree path under the bridge socket is the likely cause); CI's run is the check.
- Full `bash task/tests/run.sh`: Ran 252 tests ... OK.
- `scripts/bump-version.sh --since origin/main`: sminos 1.89.0 -> 1.90.0 and task 0.6.4 -> 0.7.0, nothing else.
- ci-gate: see the end of this report.

## TDD Evidence

RED — the tests were written against the plan, then run with `sminos_tasks.py` put back to the base (`git show
HEAD:sminos/skills/sminos/scripts/sminos_tasks.py > ...`), everything else (tests, set) as built:

    $ cd sminos/tests && python3 -B test_task_closers.py
    ... FAIL: SessionDone.test_another_sessions_done_closes_the_task_and_makes_one_outcome
    ... FAIL: Dismiss.test_a_dismiss_closes_the_task_and_makes_nothing
    ... FAIL: Forms.test_the_fifth_and_the_sixth_form_for_each_clause_quoting_nothing (clause='asker'|'successor'|'subagent')
    ... ERROR: Forms.test_the_start_lines_sentences_for_other_sessions / test_the_ended_lines_words (KeyError: no such word)
    ... FAIL: Readers.test_every_reader_says_set_9_and_gives_by_and_closings_everywhere
    ... FAIL: OlderSminos.test_a_sminos_of_version_8_reads_every_closing_as_the_humans_and_loses_nothing
    Ran 29 tests ... FAILED (failures=69, errors=2)
    $ python3 -B test_tasks_contract.py       Ran 23 tests ... FAILED (failures=38, errors=39)
    $ python3 -B test_tasks_telling.py SessionClosing     Ran 7 tests ... FAILED (failures=7)

Expected: the base refuses a session's done (exit 3), has no `dismiss`, no forms 5/6, no sentences, says `set` 8 and
gives no `by`/`closings`.

GREEN — with the module restored (byte-compared to the built copy):

    $ python3 -B test_task_closers.py          Ran 29 tests ... OK
    $ python3 -B test_tasks_contract.py        Ran 23 tests ... OK   test_tasks_contract: 23 passed
    $ python3 -B test_tasks_telling.py         Ran 81 tests ... OK
    $ python3 -B test_tasks.py                 Ran 83 tests ... OK
    $ python3 -B test_task_defer.py / test_task_files.py    OK / Ran 47 tests ... OK
    $ (task/tests) python3 -B -m unittest test_human        Ran 15 tests ... OK

## E.t: the older sminos, run here (not skipped)

    $ cd sminos/tests && python3 -B test_task_closers.py -v OlderSminos
    The version-8 module over a store this branch wrote, with another session's done unshown (t1), another ... ok
    ----------------------------------------------------------------------
    Ran 1 test in 3.401s
    OK

The case takes `868b637f0`'s `sminos/skills/sminos/scripts` by `git archive` and checks its `SET = 8`; it skips only
where the checkout lacks that commit (a shallow clone), saying so.

## Files changed

sminos/skills/sminos/scripts/sminos_tasks.py, sminos/skills/sminos/scripts/sminos.py, sminos/README.md,
sminos/tests/{tasks-contract.gen.py, test_tasks_contract.py, test_tasks.py, test_task_defer.py, test_task_files.py,
test_tasks_telling.py, test_task_closers.py (new), run-sminos-tests.sh}, sminos/types/tasks/** (regenerated),
task/cli/{human.py, human_help.txt}, task/skills/human-tasks/SKILL.md, task/tests/{test_human.py, standin/sminos},
tests/output-styles/{task_board.py, test-task-board-logic.py, task-board/words-v9/*}, docs/whats-inside.md,
docs/doperpowers/plans/2026-11-27-task-board-b5-words.md, manifests through bump-version.sh.

## Decisions made

1. **`closer_reads` needs all four keys present** (`thread`, `session`, `alias`, `project`), each null or of its type.
   §43 says "whose `alias` and `project` are each a string or None"; a missing key is neither, and the schema
   requires all four (as zod's `.nullable()` without `.optional()` would). M5's `closerReads` should match.
2. **Session done's argument order**: no/empty `--note` is checked first, then the human's flags (§43 lists them in
   that order); `t1@1` with no note says the note is missing.
3. **Session done's "not open" refusal reads the task before the target** (exit 3 `t7 is <state>: only an open task is
   marked done`), and a pair `bind` changed is still written, as every agent verb's step does.
4. **A failed sending after a session's done or reopen that reads the target afresh**: `settle_made` is handed no
   memo by the session verbs (the plan's signature `settle_made(told, task id, key, target)`), so `send` reads the
   target as it stands then. Consequence, pinned in `SessionClosing.test_a_reopens_notice_whose_asker_stopped_before_the_push_starts_nothing`:
   a running asker that stops between the step and the push is recorded `none / not-addressable` (the human's door
   records `sent / recorded` there, since door_line hands its memo). Either way nothing is started, which is what the
   plan requires.
5. **`waiting --json` row key order**: `by` after `deferred`, before `target` (the schema's and the reader's order).
6. **`reader_closed` keeps the stored key order** and only drops a `by` that does not read and a `dismissed` that is
   not true.
7. **`read_as` in the generator** gives each comment `files: []` and each `closings` entry in `closing_entry`'s key
   order (how, seq, at, text, then dismissed or by): the first fixtures over a reader with comments and closings.
8. **The contract test's `session_made`** holds a form-6 outcome to kind `comment`, text `""` and wake `false` as well
   as a reading `by` (§43's shape), a form-5 one to kind `done` and a reading `by`. The every-value test reads `told`
   only from verdicts that carry one (a dismiss's has none).
9. **Examples**: state.json's t15 is a session's own done later reopened by another session (form 6), so one task
   shows `closings` holding a closing a reopen undid; list.json gains t5, another session's done; the `dismiss`
   verdict for `closed` uses state `declined` to show the field is any closed state.
10. **The E.t proof prints nothing**: M1's older-sminos test writes a line to stdout when it runs; mine does not, so
    the suite's output stays clean. The run with `-v` is shown above as the evidence it ran and was not skipped.
11. **`test-task-board-logic.py`** (eval tooling, not a gate) asserted that a session's `done` is refused; its three
    checks now use the human's `decline`, which still is.
12. **Help strings**: `done`'s `--key`/`--wake`/`--no-wake` help prefixed "the human's: "; `reopen --comment` is "a
    session's only, and needed: why it is not done". `is_asker`'s docstring no longer names reopen (logic untouched).
13. **B5 words doc**: only the changed items of its copies (the skill's Done item, help's show/done/reopen) brought to
    §45's text; the copies' older drift from the shipped files (the help's opening lines, the HTML paragraph) left as
    it was, since that drift predates this milestone.
14. **sminos 1.90.0 and task 0.7.0**: a new verb on each side is a minor.

## Discoveries

- The contract replay's `world` handles a subagent asker with no bridge: `tell_agent` finds no socket and answers
  `unanswered`, so the fixture `session-done-subagents-task` shows the subagent's clause through `board_notice`.
- The first fixtures to read a task with comments through `read_as` showed the generator had never given comments
  their `files` (no earlier reader fixture had a comment).
- `door_line` hands its memo to `send`, so the human's act is sent against the target its step read; a session's
  settle reads afresh (Decision 4).

## Concerns

- None blocking. Decision 4 (a session's settle reads the target afresh, so an asker that stops before the push is
  recorded `none` where the human's door records `sent`) is a small behavioural difference from the human's path
  that the plan's `settle_made` signature implies; nothing is started either way.

## ci-gate

Commit `b4fb850b5` (branch `task-board-b8-m4`, pushed, no PR opened): GREEN, all 14 gates, sminos-suites-c included
(where test_task_closers.py runs and the two sheet tests that failed locally passed).
https://github.com/SSFSKIM/doperpowers/actions/runs/47590652518

## After review: the six fixes (commit e8122b62b)

1. **The front waits for `reopen` too.** `task/cli/human.py`: `UNBOUND = ("done", "reopen")`, no timeout for either,
   every other verb `sminos_client.TIMEOUT`. `TheFrontsBoundTest.test_a_done_and_a_reopen_are_waited_for_past_the_bound_and_a_revise_is_cut_off`
   (bound 1 s, stand-in answers after 3 s): done and reopen exit 0 with the output; revise exits 1 with "gave no
   answer within 1 s".
2. **A refused session done or reopen keeps the pair its step bound.** `_refusal_kept(change)` returns the
   `Refused` from inside the step, so `step` writes what it changed (the bind), and `_refused_after` raises it once
   the step is over. In both steps `bind` now runs before `_task_of`, so a "no task" refusal keeps the pair too.
   Test `SessionDone.test_a_refused_done_or_reopen_keeps_the_pair_its_step_bound`: an unbound successor's refused
   done (t1 done already) and refused reopen (t2 open), each exit 3; afterwards the pair's thread is the successor's
   and `target_of` gives the successor. RED: with `_refusal_kept` patched to give the change back unwrapped, both
   subtests fail (`None != '<thread>' : the pair the step bound is kept`).
3. **One reading of a `closings` entry.** `closing_entry` now needs `at` in the store's form (`STAMP`, stamp()'s
   milliseconds-and-Z form) and a real time (`_stamp_reads`, strptime), and `text` of at most TEXT_MAX (10,000).
   The schemas are unchanged, so the generator's `--check` holds: digest 34033dc1…, 108 cases. The malformed-entry
   test gains `at` "yesterday", `2026-02-30T12:00:00.000Z`, an `at` with no milliseconds and a 10,001-character
   text. Each is left out by the readers and by `show`, and every task's `show --json` validates under
   `show.schema.json`. RED: with `_stamp_reads` patched to accept any string, the test fails (the entry with
   `at` "yesterday" is given). This branch adds no new rendering of a time reached through `closed` or
   `reopens[].was`: `closed_words` prints no time, and `reader_closed` passes `closed` on as the readers did before.
4. **The words harness.** `task_board.filed` counts a successful `done` made as the session as a write.
   `task-board-eval.measures` counts a `done` as a door call only when it is `as_human`, and adds
   `session_dones`. Two new checks in `test-task-board-logic.py`: a session's done is no door call (`door_calls`
   0, `session_dones` 1), and `filed` counts it, but not one made as the human and not one refused.
5. The reopen refusal at a terminal now says: `--comment is a session's, from inside one; the human's reopen takes
   --reason`. A test asserts the whole stderr.
6. `docs/whats-inside.md`: the task board row no longer counts dismissal among the human's announced acts. It says
   the human's reopen and dismissal, and a session's done or reopen of its own task, tell nobody.

Covering tests on the fix head: test_task_closers.py 30/30, test_tasks_telling.py 81/81, test_tasks_contract.py
23/23 (the generator's `--check` among them, and run alone: OK), test_tasks.py 83/83, test_task_defer.py 24/24,
test_task_files.py 47/47, task test_human OK, and the output-styles tests test-task-board-logic.py,
test-eval-logic.py and test-question-sheet-logic.py all report "all passed". `bump-version.sh --since origin/main`
asks for nothing new: still sminos 1.90.0 and task 0.7.0.

ci-gate on the fix head e8122b62b (pushed): GREEN, https://github.com/SSFSKIM/doperpowers/actions/runs/47593194933

## Second re-review: the two closing_entry fixes (commit e33af7ae8)

1. **A lone surrogate in a closing's note.** `closing_entry` now also requires `_no_surrogate(text)`, so such an entry is
   passed over. The malformed-entry test adds `dict(good, text="half \ud800 a pair")`.
2. **A time with second 60 or 61.** `_stamp_reads` now parses with `datetime.datetime.strptime`, which accepts no
   second past 59. The test adds `at` with second 61.

To hold a lone surrogate, the test writes its store as JSON escapes, and it reads the text `show` as a session.
Discovery, which was there before this branch: `_replace` writes the store as UTF-8 with ensure_ascii off, so no store
that holds a lone surrogate in any field can be written. The human's `show` writes a `seen` after it prints, so it
fails with UnicodeEncodeError on such a store, whatever the reader gives. The door's `check_line` refuses a lone
surrogate, so only a hand-edited or foreign store can hold one.

RED: each case was run on its own with only its own condition undone:
- With `_no_surrogate` patched to accept any text, the test fails: the entry with the surrogate is given.
- With `time.strptime` patched in place of datetime's parse, the test fails: the entry at second 61 is given.

GREEN:
- test_task_closers.py: Ran 30 tests, OK.
- test_tasks_contract.py: 23 passed, with the generator's `--check` holding at digest 34033dc1…, 108 cases.
- test_tasks.py: 83 tests, OK.
- `bump-version.sh --since origin/main`: still sminos 1.90.0 and task 0.7.0.
- ci-gate on e33af7ae8 (pushed): GREEN, https://github.com/SSFSKIM/doperpowers/actions/runs/47595158240
