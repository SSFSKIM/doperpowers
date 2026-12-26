#!/usr/bin/env bash
# SessionStart hook: on a machine enrolled in its org (daemon/identity.json,
# the identity its endpoint gave), tell the session who it is in the org and
# how it reaches the org's other sessions
# (docs/doperpowers/specs/2026-10-18-smns-org-directory-design.md §9). What it
# prints joins the session's context; `sminos guide` writes the text and holds
# the gate (not enrolled, an internal fork, no session: nothing). A failure
# prints nothing and never blocks a start: every path exits 0.
set -uo pipefail
[[ -n ${SMNS_INTERNAL:-} ]] && exit 0
# Only an enrolled machine gets guidance: its enrollment file, identity.json,
# is looked for, never read, so an unenrolled machine starts no Python here.
# A hub.json is no enrollment.
home=${SMINOS_HOME:-${DAEMON_HOME:-$HOME/.claude/sminos}}
[[ -e $home/daemon/identity.json || -d $home/moved ]] || exit 0

IFS= read -r -d '' input
[[ -n $input ]] || exit 0
# shellcheck source=smns-move-gate.sh
. "$(dirname "${BASH_SOURCE[0]}")/smns-move-gate.sh"
if smns_held "$home" "$input"; then
  # The one word the hooks of a session that lives elsewhere have (D8), where its own module may not be loaded to say it.
  [[ -n $smns_lives ]] && printf 'sminos: this session was moved to %s and lives there now. Do no work here: tell the person to open it on %s.\n' "$smns_lives" "$smns_lives"
  exit 0
fi
[[ -e $home/daemon/identity.json ]] || exit 0

root=${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
if out=$(printf '%s' "$input" | "$root/skills/sminos/scripts/sminos" guide 2>/dev/null) && [[ -n $out ]]; then
  printf '%s\n' "$out"
fi
exit 0
