#!/usr/bin/env bash
# PostCompact hook: a compaction ends a long stretch of work, so the session's
# in-charge line (and its name, where sminos may name it) is derived again now
# rather than at the daemon's six-hour spacing, from the summary the engine
# just wrote, which the payload carries (compact_summary;
# docs/doperpowers/specs/2026-11-08-sminos-derive-on-compact-design.md §7).
# `sminos derive --compacted-payload FILE` does the work, detached: the session
# never waits on it, and nothing is printed. Every path exits 0.
#
# The payload goes to derive whole, in a private file derive reads and removes
# (_read_compacted_payload), which also tells a subagent's compaction (one with
# an `agent_id`) from the session's. Nothing of it is matched here: the
# summary quotes the conversation, "agent_id" and "session_id" included.
set -uo pipefail
# derive's own calls of the engine: never a member, never recorded.
[[ -n ${SMNS_INTERNAL:-} ]] && exit 0

root=${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
sminos=$root/skills/sminos/scripts/sminos
[[ -x $sminos ]] || exit 0

# What derive says goes where the daemon's derive --all puts it, daemon.log: a
# failed call's reason is said only on stderr. The payload goes in a directory
# of its own (record_files reads a file at the root as a seat), which
# `derive --all` sweeps of what no derive came to read; mktemp makes it 0600.
home=${SMINOS_HOME:-${DAEMON_HOME:-$HOME/.claude/sminos}}
log=/dev/null
dir=${TMPDIR:-/tmp}
if [[ -d $home ]]; then
  log=$home/daemon.log
  dir=$home/derive-payloads
  (umask 077 && mkdir -p "$dir" && chmod 700 "$dir") 2>/dev/null || exit 0
fi
payload=$(mktemp "$dir/derive-hook.XXXXXX" 2>/dev/null) || exit 0
if ! cat >"$payload" 2>/dev/null || [[ ! -s $payload ]]; then
  rm -f "$payload"
  exit 0
fi
nohup "$sminos" derive --compacted-payload "$payload" </dev/null >>"$log" 2>&1 &
exit 0
