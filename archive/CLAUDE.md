# archive/

A bare directory name is this directory's; `skills/…` paths are the repository's.

Retired skills and agents kept for reference; no harness loads anything here.

- `codex-migration/`: moved a Claude Code session into Codex as a resumable thread.
- `experimental-context/`: the keyed `<revisit>` re-injection mode, with its skill, hooks and test, unwired.
- `architecture-mapping/`: wrote and maintained a repo's `ARCHITECTURE.md` codemap.
- `domain-modeling/`: the CONTEXT.md glossary and ADR convention.
- `execplan/`, `writing-plans/`: the single-ExecPlan skill and the execution-plan skill, both folded into the living spec; their surviving rules live in `skills/execspec/references/living-spec.md`, stated in its own words; the vendored Codex PLANS.md they came from stays at `execplan/references/PLANS.md`.
- `issue-tracker/`: the old board scripts and their skill, replaced by the `task` plugin (`task/`), whose `task:tickets` skill holds the board's surviving rules in its own words (the ticket board spec, `docs/doperpowers/specs/2026-11-24-ticket-board-design.md`). With them is the board's automatic dispatch, dormant since the owner's ruling of 2026-10-18 (`docs/doperpowers/specs/2026-10-18-board-dispatch-dormant.md`): the sweep, the dispatchers, the worker protocols, the review stand-in and the Arkho board service binding. `tests/` holds the old `tests/issue-tracker/` and `tests/claude-code/board-api/`; their paths still name the tree they ran in, and no gate runs them.
- `qa-loop/`: the board seats' PR review loop agent, dormant with board dispatch. The protocols in `issue-tracker/` still name `doperpowers:qa-loop`.
- `codex-companion/`: the skill that drove OpenAI's vendored Codex companion runtime, replaced by the native Codex agent ports and `review-code`. Its tests moved with it, and the review bench's `--engine codex` baseline still runs the runtime from here, so it is not dead code.
- `subagent-driven-execution/`: the sequential per-milestone execution loop (`SKILL.md`, `sde-workspace`, `review-package`, `sde-telemetry`), its `task-executor` and `task-reviewer` agents (plus the Codex `task-reviewer.toml` port), and its tests. Retired in favor of direct execution for empirical/coupled work and opportunistic parallel or context-shielding delegation inside `agents/plan-executor.md`, gated by `doperpowers:review-code`. Its isolated-workspace reference moved to `skills/execspec/references/isolated-workspace.md`.
