# tests/

A bare directory name is this directory's; `tests/…` paths are the repository's.

One subdir per area (`claude-code/`, `codex/`, `mods/`, `skill-links/`, …), each run by its `run-*.sh` or its `test-*` files directly. Which of them CI runs, and how, is `.github/ci-kit.yml`; tests that call a live model are left out of it and run by hand.

- `mods/`: the function-hook mods' TypeScript tests, run with `run-mods-tests.sh`, which stages a plugin folder because `claude plugin test` requires one. `typecheck.sh` is the `mods-types` gate.
- `mods/live-interim-check.py` checks the interim filter against live sessions in auto and bypassPermissions modes; rerun it when the Claude Code engine version changes, since the filter reads the engine's own wording and agent states.
- `trigger-compare/run.py` compares which skills sessions invoke under two checkouts' skill descriptions. Each cell is a paid live session, so it runs by hand; its docstring holds what it measures and what it cannot.
