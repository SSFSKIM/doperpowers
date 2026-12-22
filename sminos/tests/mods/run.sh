#!/usr/bin/env bash
# Runs the sminos plugin's mod tests. `claude plugin test <dir>` runs every
# *.test.ts under a plugin folder, and sminos/ is one whose only TypeScript
# tests are these, so it takes the folder as it is. Then what the mods' tests
# cannot reach (a process, a file), beside them.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
claude plugin test "$root"
# What the engine's loader refuses, which a test does not meet (it imports the
# module's files itself): a module the loader refuses never loads in a session,
# whatever its tests say (a `$` kept in a variable did so in O12 M4b's live check).
claude plugin validate "$root"
"$root/tests/mods/test-ask-search.sh"
"$root/tests/mods/test-sheet-step.sh"
# The live sheet check's own start, which no gate otherwise runs (its live cases need an engine and a model).
python3 "$root/tests/mods/test_live_sheet_setup.py"
# And its runner on the second Mac, in a stubbed environment.
python3 "$root/tests/mods/test_live_sheet_runner.py"
