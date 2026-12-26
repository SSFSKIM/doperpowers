#!/usr/bin/env bash
# SessionStart hook (source fork): a session just moved to the background is
# told, once, which of its subagents were at work and were not carried over by
# the engine, so that its main agent can bring back what it still wants with
# MessageAgent. `sminos left-behind notice` decides and writes the text: which
# move this is, who was at work, who is missing (sminos_left_behind.py). A
# fork that is no move prints nothing. The move's own source is `fork`, and a
# later start of the same session is `resume` or `compact`, so it is said once.
# A failure prints nothing and never blocks a start: every path exits 0.
set -uo pipefail
[[ -n ${SMNS_INTERNAL:-} ]] && exit 0

IFS= read -r -d '' input
[[ -n $input ]] || exit 0

root=${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
if out=$(printf '%s' "$input" | "$root/skills/sminos/scripts/sminos" left-behind notice 2>/dev/null) && [[ -n $out ]]; then
  printf '%s\n' "$out"
fi
exit 0
