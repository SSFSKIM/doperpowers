#!/usr/bin/env bash
# Runs the codex plugin's mod tests (tests/mods/*.test.ts) via `claude plugin
# test` and its deterministic contract tests (tests/*.test.mjs) via `node --test`.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
claude plugin test "$root"
shopt -s nullglob
contracts=("$root"/tests/*.test.mjs)
[ "${#contracts[@]}" -gt 0 ] || { echo "no tests/*.test.mjs in $root" >&2; exit 1; }
node --test "${contracts[@]}"
