#!/usr/bin/env bash
# SessionStart hook (compact only): after a compaction, the open items of the
# session's thread's own checklist come back into its context
# (docs/doperpowers/specs/2026-12-21-thread-checklist-design.md, D3), as
# `sminos mine remind` prints them: a header line and one line an item, or
# nothing. A startup, resume or wake prints nothing (the owner's ruling), so
# the hook acts on the payload's source `compact` alone, whatever matcher runs
# it. No checklist on the machine, no Python. Never blocks: every path exits
# 0, and a failure prints nothing.
set -uo pipefail
[[ -n ${SMNS_INTERNAL:-} ]] && exit 0
home=${SMINOS_HOME:-${DAEMON_HOME:-$HOME/.claude/sminos}}
[[ -d $home/checklists ]] || exit 0

IFS= read -r -d '' input
[[ -n $input ]] || exit 0
# The payload's session_id and source, read without Python: a session id is a UUID, a source a word.
sid=${input#*\"session_id\":}
[[ $sid != "$input" ]] || exit 0
sid=${sid#"${sid%%[![:space:]]*}"}
sid=${sid#\"}
sid=${sid%%\"*}
[[ $sid =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || exit 0
rest=${input#*\"source\":}
[[ $rest != "$input" ]] || exit 0
rest=${rest#"${rest%%[![:space:]]*}"}
rest=${rest#\"}
[[ ${rest%%\"*} == compact ]] || exit 0

root=${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
out=$("$root/skills/sminos/scripts/sminos" mine remind --session "$sid" 2>/dev/null) || exit 0
[[ -n $out ]] && printf '%s\n' "$out"
exit 0
