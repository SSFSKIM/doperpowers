#!/usr/bin/env bash
# shellcheck source=sminos/tests/devcloud-isolation.sh
. "$(dirname "${BASH_SOURCE[0]}")/devcloud-isolation.sh"   # first: no test reaches a real devcloud (T1's M5)
# The shell hooks of a session being moved, or living elsewhere (hooks/smns-move-gate.sh;
# docs/doperpowers/specs/2026-12-26-session-move-design.md, D8 and D9): behind a closed gate, or under a marker that
# says `away`, none starts the CLI; the SessionStart payload is kept for the module; the session that lives elsewhere
# reads one sentence. Everywhere else each runs as before. The CLI is a stand-in that says which verb it was given.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
FAILURES=0
T="$(mktemp -d)"; T="$(cd "$T" && pwd -P)"
trap 'rm -rf "$T"' EXIT
unset SMNS_INTERNAL CLAUDE_CODE_SESSION_ID DAEMON_HOME CLAUDE_PID CLAUDE_PROJECT_DIR
export HOME="$T/home" SMINOS_HOME="$T/s" CLAUDE_PLUGIN_ROOT="$T/plugin"
SID=5eed0000-0000-4000-8000-0000000000a1
mkdir -p "$HOME" "$SMINOS_HOME/daemon" "$SMINOS_HOME/moved" "$T/repo/.git" "$T/plugin/skills/sminos/scripts"
echo '{}' > "$SMINOS_HOME/daemon/identity.json"
cat > "$T/plugin/skills/sminos/scripts/sminos" <<EOF
#!/usr/bin/env bash
echo "\$*" >> "$T/ran"
cat >/dev/null
EOF
chmod +x "$T/plugin/skills/sminos/scripts/sminos"

fail() { echo "  [FAIL] $1"; FAILURES=$((FAILURES + 1)); }
pass() { echo "  [PASS] $1"; }
start() { # [event] — every hook given the payload: what they printed in OUT, the verbs the CLI was given in RAN
  local h
  : > "$T/ran"; OUT=""
  PAYLOAD="{\"session_id\":\"$SID\",\"cwd\":\"$T/repo\",\"hook_event_name\":\"${1:-SessionStart}\",\"source\":\"resume\"}"
  for h in record guide tasks left-behind; do
    OUT="$OUT$(printf '%s' "$PAYLOAD" | "$PLUGIN_ROOT/hooks/smns-$h.sh" 2>"$T/err")"
    [ ! -s "$T/err" ] || fail "smns-$h.sh wrote on stderr: $(cat "$T/err")"
  done
  RAN="$(tr '\n' ' ' < "$T/ran")"
}
marker() { printf '%s' "$1" > "$SMINOS_HOME/moved/$SID.json"; }
quiet() { # <what>
  if [ -z "$RAN" ] && [ -z "$OUT" ]; then pass "$1"; else fail "$1: ran [$RAN] printed [$OUT]"; fi
}
acts() { # <what>
  case "$RAN" in *record*guide*left-behind*) [ -z "$OUT" ] && pass "$1" && return ;; esac
  fail "$1: ran [$RAN] printed [$OUT]"
}

echo "the hooks of a moved session:"
start; acts "no move: each runs its verb"
GATE="$SMINOS_HOME/gate/$SID"
mkdir -p "$GATE"; touch "$GATE/closed"; echo '{"v": 1, "op": "m1", "session": "x"}' > "$GATE/gate.json"
start; quiet "a closed gate: nothing runs, nothing is said"
if [ "$(cat "$GATE/start.json" 2>/dev/null)" = "$PAYLOAD" ]; then pass "the start's payload is kept for when it opens"
else fail "start.json holds [$(cat "$GATE/start.json" 2>/dev/null)]"; fi
start Stop
if [ -z "$RAN" ] && grep -q SessionStart "$GATE/start.json"; then pass "another event's payload does not take its place"
else fail "a Stop behind the gate: ran [$RAN]"; fi
marker '{"v": 1, "session": "'$SID'", "op": "m1", "state": "gated", "machine": {"name": "ay", "ref": "ay"}}'
start; quiet "gated, its gate closed"
rm "$GATE/closed"
start; acts "its gate opened: the hooks run, whatever the marker still says"
marker '{"v": 1, "session": "'$SID'", "op": "m1", "state": "moving", "cut": 12.5, "machine": {"name": "bee", "ref": "bee"}}'
start; acts "a move undone, its gate opened"
marker '{"v": 1, "session": "'$SID'", "op": "m2", "state": "gated", "machine": {"name": "ay", "ref": "ay"}}'
start; quiet "the gate an earlier move left open opens nothing for this one"
marker '{"v": 1, "session": "'$SID'", "op": "m1", "state": "moving", "cut": 12.5, "machine": {"name": "bee", "ref": "bee"}}'
rm -r "$GATE"
start; quiet "a process started by hand once the session was cut"
marker '{"v": 1, "session": "'$SID'", "state": "gated", "machine": {"name": "ay", "ref": "ay"}}'
start; quiet "gated and no gate written"
marker '{"v": 1, "session": "'$SID'", "state": "moving", "machine": {"name": "bee", "ref": "bee"}}'
start Stop
if [ -n "$RAN" ]; then pass "a move under way, the session still running here"
else fail "a Stop before the cut: ran [$RAN]"; fi
start; quiet "a process started by hand before the cut"
marker '{"v": 1, "session": "'$SID'", "state": "here", "machine": {"name": "ay", "ref": "ay"}}'
start; acts "it lives here"
marker '{
 "v": 1,
 "session": "'$SID'",
 "state": "away",
 "machine": {
  "name": "bee",
  "ref": "bee.tail"
 }
}'
start
if [ -z "$RAN" ] && [ "$OUT" = "sminos: this session was moved to bee and lives there now. Do no work here: tell the person to open it on bee." ]; then
  pass "it lives elsewhere: one sentence, and nothing else"
else fail "away: ran [$RAN] printed [$OUT]"; fi
rm "$SMINOS_HOME/daemon/identity.json"
start
case "$OUT" in *"lives there now"*) pass "said on a machine that is not enrolled too" ;; *) fail "not enrolled: printed [$OUT]" ;; esac

[ "$FAILURES" = 0 ] || { echo "$FAILURES failed"; exit 1; }
