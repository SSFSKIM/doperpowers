#!/usr/bin/env bash
# Runs the sminos plugin's mod tests. `claude plugin test <dir>` runs every
# *.test.ts under a plugin folder, and sminos/ is one whose only TypeScript
# tests are these, so it takes the folder as it is. Then what the mods' tests
# cannot reach (a process, a file), beside them. All of them side by side
# (scripts/side_by_side.py): the longest takes as long as the rest together.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
list="$(mktemp)"
trap 'rm -f "$list"' EXIT
suite() { local label="$1"; shift; printf '%s\t1\t%s\t%s\n' "$PWD" "$label" "$(printf '%q ' "$@")" >> "$list"; }
suite "the sheet mod against the real sheet step" bash "$root/tests/mods/test-sheet-step.sh"
# The live sheet check's own start, which no gate otherwise runs (its live cases need an engine and a model).
suite "the live sheet check's setup" python3 "$root/tests/mods/test_live_sheet_setup.py"
# And its runner on the second Mac, in a stubbed environment.
suite "the live sheet check's runner" python3 "$root/tests/mods/test_live_sheet_runner.py"
suite "the ask's transcript search" bash "$root/tests/mods/test-ask-search.sh"
suite "the mods' tests" claude plugin test "$root"
# What the engine's loader refuses, which a test does not meet (it imports the
# module's files itself): a module the loader refuses never loads in a session,
# whatever its tests say (a `$` kept in a variable did so in O12 M4b's live check).
suite "the engine's loader takes the plugin" claude plugin validate "$root"
python3 -B "$root/../scripts/side_by_side.py" "$list"
