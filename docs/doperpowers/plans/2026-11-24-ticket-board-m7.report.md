# Ticket board M7: execution report (2026-12-01)

Spec: `docs/doperpowers/specs/2026-11-24-ticket-board-design.md`, M7 only. Branch `ticket-board-m7`, cut from `main` at `cd2e06ab0`; doperpowers 7.231.0 to 7.232.0, task 0.5.0 to 0.5.1, sminos unchanged.

## Before the move

The scratch cases 21 to 24 ran first, from this worktree on `cd2e06ab0`, against the two private scratch repositories:

- `fork`: the GitHub client named the upstream project; `task` listed the scratch board (2 of 2 URLs the scratch repository's).
- `edge`: cross-repository blocked-by held.
- `migrate`: 14 issues seeded, one per row of D6's table; applied (13 relabelled, 7 bodies rewritten, 1 left, 47 writes); lint 0 FAIL; a second apply wrote nothing.
- `race`: 20 rounds of five appends in competition; one winner in each, no confirming read that missed a lower claim, `task show` naming each winner.
- `lapse`: a spawned thread claimed a scratch ticket and was retired; a later `task list` listed it unheld, with a `release` of reason `ended` and the label off.

## What moved and what changed

- `skills/issue-tracker/` became `archive/issue-tracker/` (the skill, its scripts, its references: the old board scripts, the dormant dispatch machinery, the Arkho binding). `tests/issue-tracker/` became its `tests/`, `tests/claude-code/board-api/` its `tests/board-api/`. They are not rewritten: their paths name the tree they ran in.
- `.github/ci-kit.yml`: the `issue-tracker` and `board-api` gates gone, with the header's and claude-code's comments that named them. `tests/claude-code/run-skill-tests.sh`: the board-api tier and its exit-77 skip gone.
- `tests/skill-links/test-cross-doc-refs.sh`: the `BOARD_SCRIPTS` check and the qa-loop licence gone, so a live skill naming `doperpowers:issue-tracker` fails it (it caught the four calling-skill lines before they were edited).
- Skills (through doperpowers:writing-skills; removals, on review): `execspec`, `decomposing` (step 6; Recomposition without `ready-for-architect` and `in-review`), `organizing-sprints` (step 8, Materialization) name `task:tickets` alone; `task:tickets` lost its sentence on the old scripts.
- Docs: root `CLAUDE.md` (the board section, the `skills/` and `infra/` rows, the testing paragraph), `README.md`, `docs/whats-inside.md`, `docs/INSTALL-doperpowers.md` (the gh 2.53 floor now attributed to `task`, which uses `--paginate --slurp`), `archive/CLAUDE.md`, `tests/CLAUDE.md`, `sminos/skills/sminos/scripts/CLAUDE.md` (the `_sweep_api.sh` contract clause), `.gitignore`'s comment on `board.json`, `task/cli/legacy.py`'s docstring path.
- `application-agents/triaging-feedback/` and `infra/`: their paths to the scripts point into the archive; triaging-feedback's README opens with a note that it is written against the archived scripts, runs nowhere, and must not be run on a moved board; the worker-host runbook is marked historical.
- `tests/trigger-compare/prompts/05-board-followup.md` expects `task:tickets`.
- Spec: Progress (M6 ticked with 25 and 26; M7), M7's *As built* with the final verification, D7's and M7's sentence on what the move removes (corrected), Outcomes & Retrospective.

## Decisions made in the spec's spirit

- `infra/` stays where it is (M7's Touches); confirmed by the dispatching session. Its worker-host also hosts triaging-feedback.
- task's version moved (0.5.1) because `task:tickets` named the old skill; sminos's did not, since its only line was in an unshipped CLAUDE.md.
- `.gitignore` had no render-cache line to remove (the old map wrote under the board's checkout, never ignored here); its board.json comment was rewritten instead.
- The moved shell files lint clean (`scripts/lint-shell.sh`, 70 files), so the `shell-lint` gate needed no archive exclusion.

## Final verification (acceptance 32 to 34, and the citations)

- 32: `ls skills/issue-tracker`: no such directory. `git grep -l 'doperpowers:issue-tracker\|board-[a-z]*\.sh' -- skills agents sminos/skills task CLAUDE.md README.md docs/whats-inside.md`: no output.
- 33: see Gates.
- 34: `task lint --repo` on doperpowers, cua, MAWS, arkho: 0 FAIL each; doperpowers 1 WARN (#563, planned with no blocker, as M4's approved table had it); 0 untracked on each.
- 20: last passing `issue-tracker` and `board-api` gates: M6's head `b0c0de9c3`, 2026-12-01, Actions run 46658535076 (it carried M4's refusals).
- 25, 26: the dispatching session's receipts, recorded in Progress under M6.
- 27, 28, 29, 31: M4's and M5's Progress lines and *As built*.
- 30: this repository's at M4; `cua` #649 and `MAWS` #939 are the first tickets registered after each flip (MAWS #937 and #938 are pull requests), each with a `task-record` naming its registering session; `arkho`'s board was emptied at its flip and has no registration to read.
- O3's ticket: #685, open.

## Review

`doperpowers:reviewer-medium` on `cd2e06ab0..c65053941`: four findings.

- P3, triaging-feedback's note overstated the refusal (a stale clone does not refuse): fixed in `a6d10ea71`.
- P3, the worker-host runbook read as current: marked historical in `a6d10ea71`.
- P2, the installed plugin keeps the scripts under `archive/` (the marketplace installs the whole tree): the spec's claim that the move removes the installed copies was wrong about the codebase; D7 and M7 rewritten. Not otherwise fixed: every moved board refuses the scripts, no skill names them, and `archive/` was already shipped this way.
- P2, `task:tickets` is not reachable from Codex (the task plugin has no Codex manifest): predates M7 (since M4 the old skill refused every moved board); left as residue.

No re-review: the fixes were two README paragraphs and a spec sentence.

## Gates

- `ci-gate` on `c65053941`: 21 of 23 PASS; `devcloud-systemd` FAIL (`docker build` of its systemd image timed out at 900 s), `devcloud-host` cancelled (run 46667033565).
- `ci-gate` on `a6d10ea71`: 21 of 23 PASS; `devcloud-host` FAIL (this repository's `devenv up` exited 100, apt-get, so `shellcheck` was missing at validate) and `devcloud-systemd` FAIL (the same build timeout) (run 46673171507). No `issue-tracker` or `board-api` gate exists in either run.
- Those two gates on the base `cd2e06ab0`: GREEN (run 46677399331); on `a6d10ea71` again: GREEN (run 46678057589). They ran only because `.github/ci-kit.yml` changed, and the failures were the runner's network.
- `ci-gate --gates task` on `a6d10ea71`: PASS (run 46676463275).
- `ci-gate` on `7a172e94a` (this report and the spec's Progress): GREEN, 23 of 23 (run 46678811967). The commit after it only records that run.

## Friction

None that blocked. The gh token reads the private scratch repositories and arkho's board from this machine.
