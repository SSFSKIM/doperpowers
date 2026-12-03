# Ticket board M6: execution report (2026-12-01)

Spec: `docs/doperpowers/specs/2026-11-24-ticket-board-design.md`, M6 only. Branch `ticket-board-m6`, cut from `main` at `98868bd3a`; sminos 1.70.1 to 1.71.0.

## Before branching

- `sminos list --org` and the open pull requests: none touched `sminos/skills/sminos/scripts/`; no unmerged branch changed it.
- The question sheet's composite owner (MAWS) was told the four places M6 changes. Its answer, relayed by the dispatching session: C6.2 and C6.3 are MAWS's alone and touch none of them; C6.4 and C7 will be checked against M6 when dispatched.
- The functions the spec names were all where it says on 1.70.1 (`find_devcloud`, `owned_by`, `start_census`, `sweep_threads`, `cleared_from`, `end_human`, `end_seat`, `end_and_stop`, `cmd_retire`, `cmd_remove`).

## What was built

- `sminos_threads.py`: `task_places`, `find_task`, `ask_task` (bounded, its own process session killed whole at the bound or on SIGTERM; answers held to §9's shape), `task_rows`, `TASK_MIN` 0.1.0; `devcloud_version` renamed `plugin_version`, which both plugins use.
- `sminos.py`: `board_line` (the guide's last line; the `/clear` grant from `cleared_from`), `board_after_end` (after retire, purge and remove, outside every lock), and the ending functions return the id of the thread they ended.
- `sminos_daemon.py`: `start_board_settle` at the end of each ending pass, `board_again` for a settle owed while one ran, `daemon board` (a hidden child, as `daemon census` is) with `board_settle`'s logging against `daemon/board.json`.
- Tests: `sminos/tests/task_standin.py`, `sminos/tests/test_board.py` (22 cases, acceptance 16 to 19, in `sminos-suites-c`); `SMINOS_TASK` set by both isolation files and kept by the tests that strip `SMINOS_*`; the scale bench sets it empty.
- `task/tests/live.sh`: `end` (25's retire and remove) and `clear` (26's steps, printed).
- Spec: Progress, M6's *As built*, the delegated unknown on `gh` from the daemon, Concrete Steps, Outcomes.

## Decisions made in the spec's spirit (all written into M6's *As built*)

- `SMINOS_TASK`, when set, is the only place looked at; empty means no plugin (the bench needed a way to say so).
- The board's daemon child stays in the daemon's process group, unlike the census, and creates no directory.
- A plain retire's unknown claim waits for the next settle; only a purge or remove prints a forced release, with a filled-in reason so it runs as printed.
- The daemon half of acceptance 25 is taken by hand: a spawned thread on a separate sminos home could not be tried from the branch.
- The guide's line rides on `guide_text`, so it reaches only sessions the guide speaks to (enrolled machines, members on sight).

## The delegated unknown

`gh` from the daemon: on the Mac where this was built, a launchd job with the daemon agent's `PATH` and `HOME` ran `gh api user` with exit 0. A Linux host's supervisor was not reached.

## Reviews

`doperpowers:reviewer-high`, two rounds. Round 1 (head `5b7a75dc0`): seven findings, six fixed in `af3d49fb8`, one recorded (TASK_HOME not carried into the daemon's service). Round 2 (head `af3d49fb8`): four findings, three fixed in `f8dc018c2`, one recorded (an owed settle is lost by a one-shot `daemon tick`). Stopped there: the remaining items are rare and late-not-lost.

## Gates

`ci-gate` on `5b7a75dc0`, `af3d49fb8` and `f8dc018c2`: RED, `sminos-suites-c` only (`test_scale.py` BenchStops: the bench's ending pass ran this tree's task plugin, which recreated its removed synthetic machine). Fixed in `87c947f32`; `ci-gate 87c947f32`: GREEN, 15 of 15 (https://github.com/SSFSKIM/doperpowers/actions/runs/46654467887).

## Friction

- `bash` in this sandbox prints `child setpgid ... Operation not permitted` on some commands; harmless.
- The first ci-gate run was the only way the bench interaction surfaced; locally only `test_board.py` and `test_scale.py BenchStops` were run.

## Left for the spec holder

- Acceptance 25 (`live.sh end`, plus the daemon half by hand) and 26 (`live.sh clear`'s steps) after the release reaches a machine with the plugin enabled.
- The Linux host check of `gh` from the daemon's supervisor.
