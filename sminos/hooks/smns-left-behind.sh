#!/usr/bin/env bash
# SessionStart hook (sources fork and resume): a session just moved to the
# background, or whose process was restarted, is told, once, which of its
# subagents were at work and were left behind by the engine, so that its main
# agent can bring back what it still wants with MessageAgent. `sminos
# left-behind notice` decides and writes the text (sminos_left_behind.py). A
# start that left none behind prints nothing. A failure prints nothing and
# never blocks a start: every path exits 0.
set -uo pipefail
[[ -n ${SMNS_INTERNAL:-} ]] && exit 0

IFS= read -r -d '' input
[[ -n $input ]] || exit 0
home=${SMINOS_HOME:-${DAEMON_HOME:-$HOME/.claude/sminos}}
# shellcheck source=smns-move-gate.sh
. "$(dirname "${BASH_SOURCE[0]}")/smns-move-gate.sh"
smns_held "$home" "$input" && exit 0   # a move's own notice says what became of them

root=${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
if out=$(printf '%s' "$input" | "$root/skills/sminos/scripts/sminos" left-behind notice 2>/dev/null) && [[ -n $out ]]; then
  printf '%s\n' "$out"
fi
exit 0
