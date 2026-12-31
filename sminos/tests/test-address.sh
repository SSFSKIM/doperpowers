#!/usr/bin/env bash
# shellcheck source=sminos/tests/devcloud-isolation.sh
. "$(dirname "${BASH_SOURCE[0]}")/devcloud-isolation.sh"   # first: no test reaches a real devcloud (T1's M5)
#
# Addressing across the org and the copy in the sender's log (M5 of the
# sminos org directory, docs/doperpowers/specs/2026-10-18-smns-org-directory-design.md
# §5, §6): a bare `@alias` reaches only the sender's project, and its refusal
# lists the org's candidates as `@<project>/<alias>#<short>`; `@short` and
# `@alias#short` resolve across every project known here, a short two
# sessions share refused naming both; `@<project>/<alias>` reaches a stray as
# `@<machine>/<alias>`, reads an ordinary project before a machine project of
# the same name, and names a session that moved away `moved to <project>`; a
# message into another project is recorded where it delivers and copied into
# the sender's own log (`copy`, `to[].project`), and the copy delivers
# nothing; a reply through the frame's reply line crosses back the same way;
# `say --to` on a machine cut over never takes the raw-name route. Two machines
# simulated on one Mac — two SMINOS_HOMEs, alpha and beta, each cut over to
# its own endpoint_standin.py and running its daemon, delivering to scripted
# inboxes — what one endpoint took reaching the other as arrivals
# (rl10-machines.sh's hand-off); then a third home whose logs alone pin the
# resolution rules.
# Hermetic: HOME and SMINOS_HOME are temporary, one pair per machine; `claude`
# is a stub; nothing reaches a network beyond 127.0.0.1.
# run-sminos-tests.sh runs this file beside its own cases.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SCRIPTS="${SMINOS_SCRIPTS:-$PLUGIN_ROOT/skills/sminos/scripts}"
SMINOS="$SCRIPTS/sminos"

FAILURES=0
PASSES=0
T="$(mktemp -d /tmp/sma.XXXXXX)"
PIDS=()
cleanup() {
  for pid in ${PIDS[@]+"${PIDS[@]}"}; do kill "$pid" 2>/dev/null || true; done
  for pid in ${PIDS[@]+"${PIDS[@]}"}; do wait "$pid" 2>/dev/null || true; done
  for _ in $(seq 1 60); do pgrep -f "$T/" >/dev/null 2>&1 || break; sleep 0.05; done
  rm -rf "$T" || true   # a helper on its way out may still write there: no failure of the suite
}
trap cleanup EXIT

pass() { PASSES=$((PASSES + 1)); echo "  ok   $1"; }
fail() { FAILURES=$((FAILURES + 1)); echo "  FAIL $1"; }
assert_equals() {
  if [[ "$1" == "$2" ]]; then pass "$3"; else
    fail "$3"; echo "    expected: $2"; echo "    actual:   $1"; fi
}
assert_contains() {
  if grep -Fq -- "$2" <<<"$1"; then pass "$3"; else
    fail "$3"; echo "    expected to find: $2"; echo "    in: ${1:0:900}"; fi
}
assert_not_contains() {
  if grep -Fq -- "$2" <<<"$1"; then
    fail "$3"; echo "    expected NOT to find: $2"; echo "    in: ${1:0:900}"
  else pass "$3"; fi
}
assert_rc() { if [[ "$1" == "$2" ]]; then pass "$3"; else fail "$3"; echo "    expected rc $1, got $2"; fi; }
run_in() { # dir command... — OUT and RC of the command run there
  local d=$1; shift
  set +e; OUT="$(cd "$d" && "$@" 2>&1)"; RC=$?; set -e
}
# Polls every 50 ms until the command holds; one liveness bound, 30 s (ci-kit §6).
until_true() {
  local end=$((SECONDS + 30))
  until "$@"; do
    [ "$SECONDS" -ge "$end" ] && return 1
    sleep 0.05
  done
}
gitq() { git -c user.name=t -c user.email=t@t -c init.defaultBranch=main "$@"; }

unset CLAUDE_CODE_SESSION_ID SMNS_INTERNAL DAEMON_HOME AGORA_HOME DAEMON_HOST CLAUDE_PLUGIN_ROOT CLAUDE_PROJECT_DIR
export SMINOS_DERIVE_EVERY=0 DAEMON_BOOT_ID=boot-current SCRIPTS
mkdir -p "$T/bin"
as() { # a|b host — one machine: its HOME, its SMINOS_HOME, its host name
  export HOME="$T/$1/home" SMINOS_HOME="$T/$1/s" STUB_STATE="$T/$1/stub" DAEMON_HOST="$2"
  mkdir -p "$HOME/.claude/sessions" "$STUB_STATE"
}

cat > "$T/bin/claude" <<'STUB'
#!/usr/bin/env bash
case "${1:-}" in
  agents) cat "$STUB_STATE/agents.json" 2>/dev/null || echo "[]"; exit 0 ;;
esac
echo "$*" >> "$STUB_STATE/launches"
exit 0
STUB
chmod +x "$T/bin/claude"
export PATH="$T/bin:$PATH"

# A running session with an inbox (inbox_standin.py, which appends each frame
# it receives and answers nothing, as the engine's does): its engine record
# (the inbox's pid is the session's process), its transcript launched in
# `dir`. Frames land in $T/<name>.received.
live_session() { # name session dir [entrypoint] [inbox, else the name]
  local box=${5:-$1}
  : > "$T/$box.received"
  python3 "$SCRIPT_DIR/inbox_standin.py" "$T/$box.sock" "$T/$box.received" & PIDS+=("$!")
  local pid=$!
  until_true test -S "$T/$box.sock"
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"user","kind":"interactive","status":"idle","cwd":"%s","messagingSocketPath":"%s","entrypoint":"%s"}\n' \
    "$pid" "$2" "$1" "$3" "$T/$box.sock" "${4:-cli}" > "$HOME/.claude/sessions/$box.json"
  local tx="$HOME/.claude/projects/p-$2/$2.jsonl"
  mkdir -p "$(dirname "$tx")"
  printf '{"type":"user","uuid":"%s-u1","isSidechain":false,"sessionId":"%s","cwd":"%s","origin":{"kind":"human"},"message":{"role":"user","content":"go"}}\n' \
    "${2:0:8}" "$2" "$3" > "$tx"
}
received() { cat "$T/$1.received" 2>/dev/null || true; }
got() { received "$1" | grep -Fq -- "$2"; }   # name text — whether the inbox holds a frame carrying the text

smns_id() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["project"])' "$1/.smns"; }
write_smns() { # dir name — a .smns naming only the org
  python3 -c 'import json, sys, uuid
print(json.dumps({"project": str(uuid.uuid4()), "name": sys.argv[1], "remote": "", "hub": {"org": "org-1"}}, indent=2))' \
    "$2" > "$1/.smns"
}
start_daemon() {
  "$SMINOS" daemon run --interval 1 >> "$SMINOS_HOME/run.out" 2>&1 & PIDS+=("$!")
}
# The events of a project's log on this machine that carry a text, as JSON lines.
events_with() { # project-id text
  cat "$SMINOS_HOME/projects/$1/log/"*.jsonl 2>/dev/null | grep -F -- "$2" || true
}
has_event() { [ -n "$(events_with "$1" "$2")" ]; }
field_of() { # json-line field — one field of an event, as JSON
  python3 -c 'import json, sys; print(json.dumps(json.loads(sys.argv[1]).get(sys.argv[2])))' "$1" "$2"
}
in_session() { # session dir command... — the command as that session runs it, in dir
  local sid=$1 d=$2; shift 2
  set +e; OUT="$(cd "$d" && env CLAUDE_CODE_SESSION_ID="$sid" "$@" 2>&1)"; RC=$?; set -e
}
member_of() { # project session → whether this machine's log of the project holds the session joined
  (cd "$T/x" && "$SMINOS" list "$1" --json --all 2>/dev/null) | grep -q "\"session\": \"$2\""
}
mkdir -p "$T/x"

# ---- RL10: two machines' addressing, each cut over to its endpoint (#153 M3d)
# alpha and beta are real sminos homes, each with its daemon and its
# endpoint_standin.py, never enrolled at a hub.
# What one endpoint accepted reaches the other's connection as arrivals
# through the stand-in's own echo (rl10_relay); each case asserts what the
# producer's endpoint took (its half) and what the consumer resolved,
# recorded or delivered (the other's). The org's directory is the
# stand-ins': both projects and both machine projects.
echo "RL10: two machines through their endpoints:"
# shellcheck source=rl10-machines.sh
. "$SCRIPT_DIR/rl10-machines.sh"
rl10_as ra alpha
rl10_cut_over
EPA=$EP
RRA="$T/ra/projA"
gitq init -q "$RRA"
write_smns "$RRA" projA
RAID="$(smns_id "$RRA")"
RAMP="$(rl10_mp alpha)"
RSA=6a00000a-0000-4000-8000-0000000000a1
live_session sa "$RSA" "$RRA" cli r-sa
RABARE="$T/ra/bare"
mkdir -p "$RABARE"
RWD=6a00000d-0000-4000-8000-0000000000a4
live_session wand "$RWD" "$RABARE" cli r-wand
run_in "$RRA" "$SMINOS" list
run_in "$RABARE" "$SMINOS" list
rl10_as rb beta
rl10_cut_over
EPB=$EP
RRB="$T/rb/projB"
gitq init -q "$RRB"
write_smns "$RRB" projB
RBID="$(smns_id "$RRB")"
RBMP="$(rl10_mp beta)"
RRBS=6b00000b-0000-4000-8000-0000000000b1
live_session rb "$RRBS" "$RRB" cli r-rb
RBHOME="$T/rb/home"
RM7=6b00007c-0000-4000-8000-0000000000b7
live_session mini-7c "$RM7" "$RBHOME" cli r-mini-7c
RM8=6b00008c-0000-4000-8000-0000000000b8
live_session m8 "$RM8" "$RBHOME" cli r-m8
run_in "$RRB" "$SMINOS" list
run_in "$RBHOME" "$SMINOS" list
RDIR="$(python3 - "$RAID" "$RBID" "$RAMP" "$RBMP" <<'PY'
import json, sys
a, b, amp, bmp = sys.argv[1:5]
print(json.dumps({"projects": [{"id": a, "name": "projA", "kind": "hub", "retired": False},
                               {"id": b, "name": "projB", "kind": "hub", "retired": False},
                               {"id": amp, "name": "alpha", "kind": "machine", "machine": "alpha", "retired": False},
                               {"id": bmp, "name": "beta", "kind": "machine", "machine": "beta", "retired": False}],
                  "machines": [{"name": "alpha", "online": True}, {"name": "beta", "online": True}]}))
PY
)"
rl10_as ra alpha
rl10_serve "\"org\": $RDIR"
start_daemon
rl10_as rb beta
rl10_serve "\"org\": $RDIR"
start_daemon
relayed() { rl10_relay "$EPA" "$EPB"; "$@"; }
r_up() { [ -n "$(rl10_up "$@")" ]; }   # ep-dir pid text — the endpoint took an event of the project carrying it
r_signer() { # json-line → the name of the machine the endpoint verified it from
  python3 -c 'import json, sys; print(json.loads(sys.argv[1]).get("verified", {}).get("signer", {}).get("name"))' "$1"
}
r_joined_up() { [ "$(rl10_q "$1" "any(e['kind'] == 'joined' and e.get('session') == '$3' for c, e in up('$2'))")" = true ]; }

rl10_as ra alpha
until_true r_joined_up "$EPB" "$RBID" "$RRBS" || true
r_joined_up "$EPB" "$RBID" "$RRBS" && pass "RL10: beta's endpoint takes rb's joined in projB" \
  || fail "RL10: beta's endpoint takes rb's joined in projB"
until_true relayed member_of "$RBID" "$RRBS" || true
member_of "$RBID" "$RRBS" && pass "RL10: alpha follows projB and reads rb there" || fail "RL10: alpha follows projB and reads rb there"
until_true relayed member_of "$RBMP" "$RM7" || true
until_true relayed member_of "$RBMP" "$RM8" || true
member_of "$RBMP" "$RM7" && pass "RL10: and beta's strays in beta's machine project" \
  || fail "RL10: and beta's strays in beta's machine project"
assert_equals "$(r_signer "$(events_with "$RBID" "\"session\": \"$RRBS\"" | head -1)")" beta \
  "RL10: rb's joined is held on alpha as the endpoint verified it, from beta"
# Every session's joined in every project goes both ways before the cases below read them.
until_true relayed r_joined_up "$EPA" "$RAID" "$RSA" || true
rl10_as rb beta
until_true relayed member_of "$RAID" "$RSA" || true
until_true relayed member_of "$RAMP" "$RWD" || true

echo "RL10: a bare name:"
rl10_as ra alpha
in_session "$RSA" "$RRA" "$SMINOS" say "@rb are you there"
assert_rc 4 "$RC" "RL10: @alias of another project's member is refused"
assert_contains "$OUT" "@projB/rb#${RRBS:0:8}" "RL10: naming the member as @<project>/<alias>#<short>"
assert_contains "$OUT" "a bare name reaches only your project; @short reaches anyone" "RL10: and how to reach anyone"
in_session "$RSA" "$RRA" "$SMINOS" say "@mini-7c are you there"
assert_rc 4 "$RC" "RL10: @alias of a stray on another machine is refused"
assert_contains "$OUT" "@beta/mini-7c#${RM7:0:8}" "RL10: naming it by its machine: @<machine>/<alias>#<short>"
assert_equals "$(events_with "$RBID" "are you there")$(events_with "$RAID" "are you there")" "" "RL10: a refused message is recorded nowhere"

echo "RL10: @<project>/<alias> and the copy:"
in_session "$RSA" "$RRA" "$SMINOS" say "@projB/rb hello B"
assert_rc 0 "$RC" "RL10: @projB/rb is accepted"
assert_contains "$OUT" "rb: written here, on its way to beta" "RL10: for beta's daemon to deliver"
DEST="$(events_with "$RBID" "hello B")"
COPY="$(events_with "$RAID" "hello B")"
assert_equals "$(field_of "$DEST" from_project)" "\"$RAID\"" "RL10: the delivering event is in projB's log, from projA"
assert_equals "$(field_of "$COPY" copy)" "\"$RBID:alpha/$RSA:$(field_of "$DEST" seq)\"" \
  "RL10: the copy in projA's log names the delivering event: <project>:<writer>:<seq>"
assert_equals "$(field_of "$COPY" to)" "[{\"session\": \"$RRBS\", \"alias\": \"rb\", \"project\": \"$RBID\"}]" \
  "RL10: its recipients carry their project"
assert_equals "$(field_of "$COPY" from_project)$(field_of "$DEST" copy)" "nullnull" "RL10: the copy names no from_project, the delivering event no copy"
assert_equals "$(field_of "$COPY" ts)$(field_of "$COPY" from)$(field_of "$COPY" text)" \
  "$(field_of "$DEST" ts)$(field_of "$DEST" from)$(field_of "$DEST" text)" "RL10: with the same ts, from and text"
assert_equals "$(python3 - "$RAID" "$RRBS" <<'PY'
import os, sys
sys.path.insert(0, os.environ["SCRIPTS"])
import sminos
p = sminos.find_project(sys.argv[1])
print([e["text"] for e in sminos._owed(sminos.log_read(p), sys.argv[2], {})])
PY
)" "[]" "RL10: the copy, whose to names rb, is owed to no one in projA's log"
until_true r_up "$EPA" "$RBID" "hello B" || true
DEST_UP="$(rl10_up "$EPA" "$RBID" "hello B")"
assert_equals "$(field_of "$DEST_UP" from_project) $(field_of "$DEST_UP" seq)" "\"$RAID\" $(field_of "$DEST" seq)" \
  "RL10: alpha's endpoint takes the delivering event in projB, at its position"
until_true r_up "$EPA" "$RAID" "hello B" || true
assert_equals "$(field_of "$(rl10_up "$EPA" "$RAID" "hello B")" copy)" "$(field_of "$COPY" copy)" \
  "RL10: and the copy in projA"
run_in "$RRA" "$SMINOS" chat projA -n 5
assert_contains "$OUT" "sa → @rb → projB  @projB/rb hello B" "RL10: chat in projA shows the copy marked with its destination"
rl10_as rb beta
until_true relayed got r-rb "hello B" || true
got r-rb "hello B" && pass "RL10: rb receives it on beta" || fail "RL10: rb receives it on beta"
assert_equals "$(r_signer "$(events_with "$RBID" "hello B")")" alpha "RL10: from the event beta holds as the endpoint verified it, from alpha"
assert_equals "$(received r-rb | grep -c "hello B")" 1 "RL10: once"
REPLY="$(python3 - "$T/r-rb.received" <<'PY'
import json, re, sys
for line in open(sys.argv[1]):
    if "hello B" in line:
        m = re.search(r'\[To reply, use MessageAgent with to: "([^"]+)"\]', json.loads(line)["message"]["content"])
        print(m.group(1) if m else "")
PY
)"
assert_equals "$REPLY" "@$RAID/${RSA:0:8}" "RL10: its reply line names the sender in projA"

echo "RL10: @short:"
rl10_as ra alpha
in_session "$RSA" "$RRA" "$SMINOS" say "@${RRBS:0:8} by short"
assert_rc 0 "$RC" "RL10: @short resolves to a member of another project"
assert_contains "$OUT" "in projB" "RL10: recorded in its project"
assert_contains "$(events_with "$RAID" "by short")" "\"copy\": \"$RBID:alpha/$RSA:" "RL10: with its copy in the sender's"
until_true r_up "$EPA" "$RBID" "by short" || true
r_up "$EPA" "$RBID" "by short" && pass "RL10: alpha's endpoint takes it in projB" || fail "RL10: alpha's endpoint takes it in projB"
rl10_as rb beta
until_true relayed got r-rb "by short" || true
got r-rb "by short" && pass "RL10: and beta delivers it" || fail "RL10: and beta delivers it"
assert_equals "$(received r-rb | grep -c "hello B")" 1 "RL10: the copy is never pushed: rb's inbox holds the message once"

echo "RL10: the reply:"
in_session "$RRBS" "$RRB" "$SMINOS" say --to "$REPLY" "back from rb"
assert_rc 0 "$RC" "RL10: the reply address reaches the sender"
assert_contains "$OUT" "in projA" "RL10: into projA"
assert_contains "$(events_with "$RBID" "back from rb")" "\"copy\": \"$RAID:beta/$RRBS:" "RL10: its copy in rb's own project"
until_true r_up "$EPB" "$RAID" "back from rb" || true
r_up "$EPB" "$RAID" "back from rb" && pass "RL10: beta's endpoint takes the reply in projA" \
  || fail "RL10: beta's endpoint takes the reply in projA"
rl10_as ra alpha
until_true relayed got r-sa "back from rb" || true
got r-sa "back from rb" && pass "RL10: sa receives the reply on alpha" || fail "RL10: sa receives the reply on alpha"

echo "RL10: @<machine>/<alias>:"
in_session "$RSA" "$RRA" "$SMINOS" say "@beta/mini-7c did the image build"
assert_rc 0 "$RC" "RL10: @beta/mini-7c is accepted"
assert_contains "$OUT" "in beta" "RL10: into beta's machine project"
assert_contains "$(events_with "$RBMP" "did the image build")" "\"from_project\": \"$RAID\"" "RL10: recorded in its log"
assert_contains "$(events_with "$RAID" "did the image build")" "\"copy\": \"$RBMP:alpha/$RSA:" "RL10: and copied into projA"
until_true r_up "$EPA" "$RBMP" "did the image build" || true
r_up "$EPA" "$RBMP" "did the image build" && pass "RL10: alpha's endpoint takes it in beta's machine project" \
  || fail "RL10: alpha's endpoint takes it in beta's machine project"
rl10_as rb beta
until_true relayed got r-mini-7c "did the image build" || true
got r-mini-7c "did the image build" && pass "RL10: the stray receives it on beta" || fail "RL10: the stray receives it on beta"

echo "RL10: a session that moved:"
rl10_as ra alpha
in_session "$RWD" "$RABARE" "$SMINOS" join projA
assert_rc 0 "$RC" "RL10: wand joins projA"
r_moved_up() { [ "$(rl10_q "$EPA" "any(e['kind'] == 'retired' and e.get('reason') == 'moved' and e.get('session') == '$RWD' for c, e in up('$RAMP'))")" = true ]; }
until_true r_moved_up || true
r_moved_up && pass "RL10: alpha's endpoint takes wand's moved retirement in alpha's machine project" \
  || fail "RL10: alpha's endpoint takes wand's moved retirement in alpha's machine project"
rl10_as rb beta
r_moved_here() { [ -n "$(events_with "$RAMP" '"reason": "moved"')" ] && member_of "$RAID" "$RWD"; }
until_true relayed r_moved_here || true
in_session "$RRBS" "$RRB" "$SMINOS" say "@alpha/wand still there"
assert_rc 4 "$RC" "RL10: on beta, a tag naming its former project is refused"
assert_contains "$OUT" "moved to projA" "RL10: saying where it went"
in_session "$RRBS" "$RRB" "$SMINOS" say "@${RWD:0:8} found you"
assert_rc 0 "$RC" "RL10: @short reaches it"
assert_contains "$OUT" "in projA" "RL10: in the project it moved to"
until_true r_up "$EPB" "$RAID" "found you" || true
r_up "$EPB" "$RAID" "found you" && pass "RL10: beta's endpoint takes it in projA" || fail "RL10: beta's endpoint takes it in projA"
rl10_as ra alpha
until_true relayed got r-wand "found you" || true
got r-wand "found you" && pass "RL10: and it delivers on alpha" || fail "RL10: and it delivers on alpha"

echo "RL10: shorts:"
RX1=6d0000dd-0000-4000-8000-000000000001
RX2=6d0000dd-0000-4000-8000-000000000002
live_session x1 "$RX1" "$RABARE" cli r-x1
live_session x2 "$RX2" "$RRA" cli r-x2
run_in "$RABARE" "$SMINOS" list
in_session "$RSA" "$RRA" "$SMINOS" say "@6d0000dd which one"
assert_rc 4 "$RC" "RL10: a short two sessions share is refused"
assert_contains "$OUT" "@alpha/x1#6d0000dd" "RL10: naming one with its project"
assert_contains "$OUT" "@projA/x2#6d0000dd" "RL10: and the other"
RH8=6a0000e8-0000-4000-8000-0000000000e8
live_session 6d0000dd "$RH8" "$RRA" cli r-6d0000dd
in_session "$RSA" "$RRA" "$SMINOS" say "@6d0000dd the alias"
assert_rc 0 "$RC" "RL10: a bare 8-hex name a member of the sender's project has as alias is that alias"
assert_contains "$(events_with "$RAID" "the alias")" "\"session\": \"$RH8\"" "RL10: the member, not the short"

echo "RL10: a project named after a machine:"
RRN="$T/ra/named-beta"
gitq init -q "$RRN"
write_smns "$RRN" beta
RNID="$(smns_id "$RRN")"
RN7=6a0000f7-0000-4000-8000-0000000000f7
live_session mini-7c "$RN7" "$RRN" cli r-mini-7c-alpha
run_in "$RRN" "$SMINOS" list
in_session "$RSA" "$RRA" "$SMINOS" say "@beta/mini-7c which beta"
assert_rc 0 "$RC" "RL10: @beta/mini-7c resolves"
assert_contains "$(events_with "$RNID" "which beta")" "\"session\": \"$RN7\"" "RL10: to the ordinary project's member first"
assert_equals "$(events_with "$RBMP" "which beta")" "" "RL10: not the machine project's"
in_session "$RSA" "$RRA" "$SMINOS" say "@beta/m8 only on the machine"
assert_rc 0 "$RC" "RL10: @beta/m8, which the project named beta has not"
assert_contains "$(events_with "$RBMP" "only on the machine")" "\"session\": \"$RM8\"" "RL10: falls back to the machine project"
rl10_as rb beta
until_true relayed got r-m8 "only on the machine" || true
got r-m8 "only on the machine" && pass "RL10: and m8 receives it on beta" || fail "RL10: and m8 receives it on beta"

echo "RL10: say --to:"
rl10_as ra alpha
RHL=6a0000c1-0000-4000-8000-0000000000c1
live_session hl "$RHL" "$RABARE" sdk-cli r-hl
run_in "$RRA" "$SMINOS" say --to "@hl" "raw by name"
assert_rc 4 "$RC" "RL10: say --to refuses a raw harness name on a machine cut over"
in_session "$RSA" "$RABARE" "$SMINOS" say --to "@hl" "raw from a session"
assert_rc 4 "$RC" "RL10: from a session too"
assert_equals "$(received r-hl)" "" "RL10: and nothing reaches the session by its raw name"
run_in "$RRA" "$SMINOS" say --to "@rb" "a bare address"
assert_rc 4 "$RC" "RL10: say --to refuses a bare alias from another project"
assert_contains "$OUT" "projB/rb#${RRBS:0:8}" "RL10: naming it as <project>/<alias>#<short>"
in_session "$RSA" "$RRA" "$SMINOS" say --to "@projB/rb" "sent across"
assert_rc 0 "$RC" "RL10: say --to @<project>/<alias> records for the member"
assert_contains "$(events_with "$RAID" "sent across")" "\"copy\": \"$RBID:alpha/$RSA:" "RL10: with its copy in the sender's project"
until_true r_up "$EPA" "$RBID" "sent across" || true
r_up "$EPA" "$RBID" "sent across" && pass "RL10: alpha's endpoint takes it in projB" || fail "RL10: alpha's endpoint takes it in projB"
rl10_as rb beta
until_true relayed got r-rb "sent across" || true
got r-rb "sent across" && pass "RL10: and beta delivers it" || fail "RL10: and beta delivers it"

echo "RL10: say --to @alias#short:"
rl10_as ra alpha
RP1=dddd00e2-0000-4000-8000-000000000001
RP2=dddd00e2-0000-4000-8000-000000000002
live_session peer "$RP1" "$RRA" cli r-peer-a
live_session peer "$RP2" "$RABARE" cli r-peer-b
run_in "$RABARE" "$SMINOS" list
run_in "$RRA" "$SMINOS" list
in_session "$RSA" "$RRA" "$SMINOS" say --to "@peer#dddd00e2" "which peer"
assert_rc 4 "$RC" "RL10: say --to @alias#short two sessions answer to is refused, one of them in the caller's project"
assert_contains "$OUT" "alpha/peer#dddd00e2" "RL10: naming the one in the machine project"
assert_contains "$OUT" "projA/peer#dddd00e2" "RL10: and the one in the caller's"
assert_equals "$(received r-peer-a)$(received r-peer-b)" "" "RL10: and sends nothing"
in_session "$RSA" "$RRA" "$SMINOS" say --to "@x1#6d0000dd" "x1 across"
assert_rc 0 "$RC" "RL10: say --to @alias#short reaches a session of another project when it is the only one"
assert_contains "$(events_with "$RAMP" "x1 across")" "\"session\": \"$RX1\"" "RL10: in its project's log"

echo "RL10: a copy that cannot be written:"
RSAW="$SMINOS_HOME/projects/$RAID/log/alpha.$RSA.jsonl"
chmod 400 "$RSAW"
in_session "$RSA" "$RRA" "$SMINOS" say "@projB/rb no copy of this"
chmod 600 "$RSAW"
assert_rc 0 "$RC" "RL10: a say whose copy cannot be written still succeeds"
assert_contains "$OUT" "delivered, but its copy could not be recorded in projA" "RL10: warning that the copy is missing"
assert_equals "$(events_with "$RAID" "no copy of this")" "" "RL10: no copy is in projA's log"
assert_contains "$(events_with "$RBID" "no copy of this")" "\"from_project\": \"$RAID\"" "RL10: the delivering event is in projB's"
until_true r_up "$EPA" "$RBID" "no copy of this" || true
r_up "$EPA" "$RBID" "no copy of this" && pass "RL10: alpha's endpoint takes it" || fail "RL10: alpha's endpoint takes it"
assert_equals "$(rl10_up "$EPA" "$RAID" "no copy of this")" "" "RL10: and no copy of it"
rl10_as rb beta
until_true relayed got r-rb "no copy of this" || true
got r-rb "no copy of this" && pass "RL10: and rb receives it" || fail "RL10: and rb receives it"
for m in ra rb; do
  assert_not_contains "$(cat "$T/$m/s/daemon.log" 2>/dev/null)" "Traceback" "RL10: nothing in $m's daemon.log is a traceback"
done
unset MAWS_USER_DATA

# ---- decisions pinned on one machine's logs alone, in a home of their own
echo "the logs alone:"
as c gamma
reg() { # id name [hub] — a project registered here with no checkout
  python3 - "$SMINOS_HOME/projects/$1" "$1" "$2" "${3:-}" <<'PY'
import json, os, sys
d, pid, name, hub = sys.argv[1:5]
os.makedirs(d, exist_ok=True)
info = {"project": pid, "name": name, "remote": "", "root": ""}
if hub:
    info["hub"] = {"url": "", "org": "org-1"}
json.dump(info, open(os.path.join(d, "project.json"), "w"))
PY
}
HUBSH=0c0c0c01-1111-4222-8333-444455556661
reg "$HUBSH" shared hub
reg 0c0c0c02-1111-4222-8333-444455556662 shared
reg 0c0c0c03-1111-4222-8333-444455556663 shared
assert_equals "$(python3 -c 'import os, sys
sys.path.insert(0, os.environ["SCRIPTS"])
import sminos
print(sminos.find_project("shared").id)' 2>&1)" "$HUBSH" \
  "a name a hub project has resolves to it, though two local projects share it"
run_in "$T/x" "$SMINOS" chat shared -n 1
assert_rc 0 "$RC" "and a verb naming it runs"
# Remote sessions joined in two logs, as machine delta would have written them.
PA=0c0c0c0a-1111-4222-8333-44445555666a
PB=0c0c0c0b-1111-4222-8333-44445555666b
PS=0c0c0c0f-1111-4222-8333-44445555666f
PR=0c0c0c0e-1111-4222-8333-44445555666e
reg "$PA" pa hub
reg "$PB" pb hub
reg "$PS" ps hub
reg "$PR" pr hub
mkdir -p "$SMINOS_HOME/daemon"
printf '{"projects": [{"id": "%s", "name": "pr", "kind": "hub", "retired": true}], "machines": [], "at": ""}\n' "$PR" \
  > "$SMINOS_HOME/daemon/org.json"
resolve() { # sender-project text → the destination's name and the recipients, or the exit
  python3 - "$@" <<'PY' 2>/dev/null
import os, sys
sys.path.insert(0, os.environ["SCRIPTS"])
import sminos
try:
    dest, to, _, _ = sminos.resolve_tags(sminos.find_project(sys.argv[1]), sys.argv[2])
    print(dest.name, " ".join(r["alias"] for r in to))
except SystemExit as e:
    print("exit", e.code)
PY
}
joined() { # project session alias ts
  python3 - "$@" <<'PY'
import os, sys
sys.path.insert(0, os.environ["SCRIPTS"])
import sminos
p, sid, alias, ts = sys.argv[1:5]
sminos.log_append(sminos.find_project(p), "delta/" + sid, "joined", ts=ts, session=sid, alias=alias,
                  name_source="user", machine="delta", cwd="/d", worktree="", role="", seat="", by="")
PY
}
D1=0d0d0d01-0000-4000-8000-000000000001
D2=0d0d0d02-0000-4000-8000-000000000002
joined pa "$D1" dual1 2026-10-18T01:00:00.000Z
joined pb "$D1" dual1 2026-10-18T02:00:00.000Z
joined pb "$D2" dual2 2026-10-18T01:00:00.000Z
joined pa "$D2" dual2 2026-10-18T02:00:00.000Z
assert_equals "$(resolve ps "@${D1:0:8} hi")" "pb dual1" "a session two logs hold resolves where it joined last (pb)"
assert_equals "$(resolve ps "@${D2:0:8} hi")" "pa dual2" "whichever log that is (pa)"
D3=0d0d0d03-0000-4000-8000-000000000003
D4=0d0d0d04-0000-4000-8000-000000000004
joined pa "$D3" stale3 2026-10-18T01:00:00.000Z
joined pr "$D3" stale3 2026-10-18T02:00:00.000Z
joined pr "$D4" stale4 2026-10-18T02:00:00.000Z
assert_equals "$(resolve ps "@${D3:0:8} hi")" "pa stale3" \
  "a newer membership in a project the org's directory retires is passed over"
assert_equals "$(resolve ps "@stale3#${D3:0:8} hi")" "pa stale3" "for alias#short too"
assert_equals "$(resolve ps "@${D4:0:8} hi")" "exit 4" "a session only a retired project holds is reached by no short"
assert_equals "$(resolve ps "@pr/stale4 hi")" "exit 4" "nor by @<project>/<alias> naming the retired project"
assert_equals "$(python3 - "@stale4 hi" <<'PY' 2>/dev/null
import os, sys
sys.path.insert(0, os.environ["SCRIPTS"])
import sminos
try:
    dest, to, _, _ = sminos.resolve_tags(None, sys.argv[1])
    print(dest.name, " ".join(r["alias"] for r in to))
except SystemExit as e:
    print("exit", e.code)
PY
)" "exit 4" "nor by name from no project"
# A local project named as a hub project is: its members' printed labels must reach them.
LPA=0c0c0c04-1111-4222-8333-444455556664
reg "$LPA" pa
D5=0d0d0d05-0000-4000-8000-000000000005
joined "$LPA" "$D5" lonely 2026-10-18T01:00:00.000Z
LONELY="$(python3 - <<'PY' 2>&1
import os, sys
sys.path.insert(0, os.environ["SCRIPTS"])
import sminos
try:
    sminos.resolve_tags(sminos.find_project("ps"), "@lonely hi")
except SystemExit:
    pass
PY
)"
assert_contains "$LONELY" "@$LPA/lonely#${D5:0:8}" \
  "a candidate in a project whose name resolves elsewhere is labelled by its project's id"
assert_not_contains "$LONELY" "@pa/lonely" "never by the name, which reaches the hub project"
assert_equals "$(resolve ps "@$LPA/lonely#${D5:0:8} hi")" "pa lonely" "and the label reaches it"
assert_contains "$(resolve ps "@lonely#${D5:0:8} hi") " "pa lonely" "as its alias#short does"
# --here is this machine, exactly: a machine whose name begins with this one's is another.
python3 - <<'PY'
import os, sys
sys.path.insert(0, os.environ["SCRIPTS"])
import sminos
sid = "0d0d0d06-0000-4000-8000-000000000006"
sminos.log_append(sminos.find_project("pb"), "gamma2/" + sid, "joined", session=sid, alias="neighbour",
                  name_source="user", machine="gamma2", cwd="/g2", worktree="", role="", seat="", by="")
PY
run_in "$T/x" "$SMINOS" list --here --json --all
assert_not_contains "$OUT" "neighbour" "list --here leaves out a machine whose name only begins with this one's"
run_in "$T/x" "$SMINOS" list --machine gamma --json --all
assert_contains "$OUT" "neighbour" "while --machine still matches by prefix"

echo
if [ "$FAILURES" -eq 0 ]; then
  echo "test-address: all $PASSES assertions passed"
else
  echo "test-address: $FAILURES of $((PASSES + FAILURES)) assertions FAILED"
  for f in "$T"/ra/s/daemon.log "$T"/rb/s/daemon.log "$T"/ra/s/run.out "$T"/rb/s/run.out; do
    [ -f "$f" ] && { echo "--- $f"; tail -30 "$f"; }
  done
  exit 1
fi
