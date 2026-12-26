#!/usr/bin/env bash
# Runs the to-human plugin's mod tests. `claude plugin test <dir>` runs every
# *.test.ts under a plugin folder, and to-human/ is one whose only TypeScript
# tests are these, so it takes the folder as it is. Then the transcript search
# a module that starts mid-session runs, proved by execution (session-places.ts,
# run by bun: it starts processes, which a kit test does not), and the checks of
# the plugin's contract files, which a kit test cannot read (the kit loads no
# file but code): the declaration a client reads against the view's gate, and
# the table of which run a fold line reads, through labelOf, under its digest;
# and every envelope of the question sheet's published set, as the view reads
# a sheet answer; and what SpawnThread answers, as the report names a thread.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
claude plugin test "$root"
command -v bun >/dev/null || { echo "to-human tests need bun" >&2; exit 1; }
bun "$root/tests/mods/session-places.ts"
bun "$root/tests/mods/maws-surface.ts"
bun "$root/tests/mods/fold-label-cases.ts"
bun "$root/tests/mods/sheet-envelopes.ts"
bun "$root/tests/mods/spawn-outcomes.ts"
