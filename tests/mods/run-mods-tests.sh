#!/usr/bin/env bash
# Runs the function-hook mods' tests. `claude plugin test <dir>` takes a
# plugin folder and runs every *.test.ts under it, which at the repo root
# would sweep in the TypeScript tests of application-agents/; so the mods
# and their tests are staged as a copy in a plugin folder of their own
# (the runner refuses symlinks as path traversal).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT

mkdir -p "$stage/.claude-plugin" "$stage/hooks" "$stage/tests" "$stage/sminos"
printf '{ "name": "doperpowers-mods", "version": "0.0.0" }\n' > "$stage/.claude-plugin/plugin.json"
printf '{ "modules": ["./mods/register.tsx"] }\n' > "$stage/hooks/hooks.json"
cp -R "$root/hooks/mods" "$stage/hooks/mods"
cp -R "$root/tests/mods" "$stage/tests/mods"
# sminos's contract, which appeal and reload read the ask's snapshot by
# (sminos/types/sminos.d.ts), where the repository keeps it; and the question
# sheet's composer of that snapshot, which appeal's case reads the sheet's by.
cp -R "$root/sminos/types" "$stage/sminos/types"
mkdir -p "$stage/sminos/hooks/mods"
cp "$root/sminos/hooks/mods/sheet-model.tsx" "$stage/sminos/hooks/mods/sheet-model.tsx"
# antigravity's hook that carries a Neon call under code mode's REPL, which an
# appeal case runs in one chain with the appeal's.
mkdir -p "$stage/antigravity/hooks/mods"
cp "$root/antigravity/hooks/mods/main-session.tsx" "$stage/antigravity/hooks/mods/main-session.tsx"

status=0
claude plugin test "$stage" || status=1
python3 "$root/tests/mods/test-resume-agent-python.py" "$root" || status=1
exit "$status"
