#!/usr/bin/env bash
#
# Hermetic tests for the sminos CLI (skills/sminos/scripts/sminos → sminos.py)
# of the sminos plugin, whose root this file's parent is (PLUGIN_ROOT).
#
# sminos shells out to the real `claude` CLI (--bg [--resume] / agents --json /
# stop / rm) and reads the harness's peer registry (~/.claude/sessions/*.json)
# and inbox sockets. To stay deterministic, offline, and free of real sessions,
# this suite puts a STUB `claude` first on PATH (coloured bg banner, agents
# --json rows from a state dir, transcript files, same-id --resume, stop/rm),
# redirects HOME and SMINOS_HOME to temp dirs, and runs a tiny unix-socket
# server standing in for a live session's inbox. Every test drives the real
# CLI and asserts on the registry, replies, frames, and rendered views.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# Physical path: the CLI renders its own location resolved (a peer frame's
# reply line), so a root kept through a symlink (/tmp on macOS) would
# mismatch it.
PLUGIN_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
SMINOS="$PLUGIN_ROOT/skills/sminos/scripts/sminos"
# set_lane <session> <A|B>: the session's controller on its record. From T1's
# M3 a thread (lane A) stays a member when its process ends; a test of an
# ending turns its session lane B first.
set_lane() {
  python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import sminos_records as r
sys.exit(0 if r.set_controller(sys.argv[2], sys.argv[3]) else 1)' "$PLUGIN_ROOT/skills/sminos/scripts" "$1" "$2"
}
# The root is the plugin's, not a repository's that holds it: its manifest says so.
if [ "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("name"))' "$PLUGIN_ROOT/.claude-plugin/plugin.json" 2>/dev/null)" != sminos ]; then
  echo "run-sminos-tests: $PLUGIN_ROOT is not the sminos plugin's root" >&2
  exit 2
fi

FAILURES=0
PASSES=0
# Under /tmp, not $TMPDIR: a bridge's socket, $SMINOS_HOME/bridge/<session>.sock,
# must fit a Unix socket path (103 bytes on macOS), which macOS's per-user
# TMPDIR leaves no room for.
TEST_ROOT="$(mktemp -d /tmp/smt.XXXXXX)"
SOCK_PID=""
EXTRA_PIDS=()
cleanup() {
  [ -n "$SOCK_PID" ] && kill "$SOCK_PID" 2>/dev/null || true
  for pid in ${EXTRA_PIDS[@]+"${EXTRA_PIDS[@]}"}; do kill "$pid" 2>/dev/null || true; done
  rm -rf "$TEST_ROOT"
}
trap cleanup EXIT

pass() { PASSES=$((PASSES + 1)); echo "  ok   $1"; }
fail() { FAILURES=$((FAILURES + 1)); echo "  FAIL $1"; }
assert_equals() {
  if [[ "$1" == "$2" ]]; then pass "$3"; else
    fail "$3"; echo "    expected: $2"; echo "    actual:   $1"; fi
}
# A here-string, not `printf | grep -q`: under pipefail an early grep exit
# SIGPIPEs printf, failing a match (or passing a negative check) on long text.
assert_contains() {
  if grep -Fq -- "$2" <<<"$1"; then pass "$3"; else
    fail "$3"; echo "    expected to find: $2"; echo "    in: ${1:0:600}"; fi
}
assert_not_contains() {
  if grep -Fq -- "$2" <<<"$1"; then
    fail "$3"; echo "    expected NOT to find: $2"; echo "    in: ${1:0:600}"
  else pass "$3"; fi
}
assert_file_exists() { if [[ -f "$1" ]]; then pass "$2"; else fail "$2"; echo "    missing: $1"; fi; }
assert_file_absent() { if [[ ! -e "$1" ]]; then pass "$2"; else fail "$2"; echo "    still present: $1"; fi; }
assert_rc() { # expected-rc actual-rc label
  if [[ "$1" == "$2" ]]; then pass "$3"; else fail "$3"; echo "    expected rc $1, got $2"; fi
}
# Waits for a condition (a command) to hold, polling. The ceiling is a liveness
# bound, generous and uniform, not a claim about how fast the machine is: a
# loaded host is slow, not wrong (ci-kit §6). Exit 1 if it never holds.
LIVENESS_SECONDS=30
wait_until() {
  local end=$((SECONDS + LIVENESS_SECONDS))
  until "$@"; do
    [ "$SECONDS" -ge "$end" ] && return 1
    sleep 0.05
  done
}
mode_of() { python3 -c 'import os, sys; print("%04o" % (os.stat(sys.argv[1]).st_mode & 0o777))' "$1"; }
field() { # seat-id field  → value (via python, never jq)
  python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); v = d.get(sys.argv[2], ""); print(v if isinstance(v, str) else json.dumps(v))' "$SMINOS_HOME/$1.json" "$2"
}
has_key() { # seat-id key → True | False: whether the record on disk carries the key at all
  python3 -c 'import json, sys; print(sys.argv[2] in json.load(open(sys.argv[1])))' "$SMINOS_HOME/$1.json" "$2"
}
seat_id_of() { # alias → seat id of the first record carrying it
  python3 -c 'import glob, json, os, sys
for p in sorted(glob.glob(os.path.join(sys.argv[1], "*.json"))):
    if p.endswith(".reply.json"):
        continue
    try:
        d = json.load(open(p))
    except Exception:
        continue
    if (d.get("alias") or d.get("name")) == sys.argv[2]:
        print(os.path.basename(p)[:-5])
        break' "$SMINOS_HOME" "$1"
}
banner_uuid() { printf '%s' "$1" | sed -n 's/.*\[[0-9a-f]* \/ \([0-9a-f-]*\)\].*/\1/p' | head -1; }
banner_short() { printf '%s' "$1" | sed -n 's/.*\[\([0-9a-f]*\) \/ [0-9a-f-]*\].*/\1/p' | head -1; }

# ---- environment: isolated HOME, registry, PATH-shadowed claude stub ---------
# The transport env starts EMPTY: the stub snapshots exactly these names into
# calls.log and assertion failures print that log, so a real credential in the
# runner's shell must never reach it.
unset ANTHROPIC_BASE_URL ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_SUBAGENT_MODEL UNRELATED_TRANSPORT_VAR
unset ANTHROPIC_API_KEY ANTHROPIC_MODEL CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_OAUTH_TOKEN CLODEX_SETTINGS GATEWAY_ONLY_KEY
unset DAEMON_CLAUDE_SETTINGS DAEMON_CLAUDE_EFFORT SMINOS_ALIAS RUNNER_TRACKING_ID DAEMON_HOME MAWS_LANE MAWS_LAUNCHED_BY
# The harness exports CLAUDE_CODE_SESSION_ID to Bash tools; sminos derives the
# sender identity from it. The suite is "a real terminal" unless a case sets it.
unset CLAUDE_CODE_SESSION_ID
lock_file() { printf '%s/locks/name__%s.lock' "$SMINOS_HOME" "$(printf '%s' "$1" | python3 -c 'import hashlib,sys; print(hashlib.sha1(sys.stdin.read().encode()).hexdigest())')"; }
export HOME="$TEST_ROOT/home"
export SMINOS_HOME="$TEST_ROOT/registry"
export STUB_STATE="$TEST_ROOT/stub"
export SMINOS_POLL_INTERVAL=0.05
export DAEMON_TIMEOUT=10
export SMINOS_UUID_POLL=5
export DAEMON_BOOT_ID="boot-current"
export DAEMON_HOST="testhost"
export SMINOS_NO_EXEC=1
# The daemon's derivation (every five minutes) starts a child; only the cases that pin it turn it on.
export SMINOS_DERIVE_EVERY=0
# devcloud is a stand-in for every suite run from here (T1's M5), exported to each file it runs.
# shellcheck source=sminos/tests/devcloud-isolation.sh
. "$SCRIPT_DIR/devcloud-isolation.sh"
WORK="$TEST_ROOT/work"
mkdir -p "$HOME/.claude/sessions" "$WORK" "$STUB_STATE/agents" "$STUB_STATE/log"

STUB_BIN="$TEST_ROOT/bin"
mkdir -p "$STUB_BIN"
cat > "$STUB_BIN/claude" <<'STUB'
#!/usr/bin/env bash
# Minimal deterministic stand-in for the `claude` CLI (test use only).
set -euo pipefail
mkdir -p "$STUB_STATE/agents" "$STUB_STATE/log"
echo "$*" >> "$STUB_STATE/log/calls.log"
# The test engine (wake_engine.py, T2's §8) takes a wake with no message, and
# the stop or removal of a job it started; its jobs are listed beside the stub's.
export WAKE_ENGINE_STATE="${WAKE_ENGINE_STATE:-$STUB_STATE/wake}"

case "${1:-}" in
  agents)
    # STUB_AGENTS_FAIL=1: the harness itself fails (distinct from an empty fleet).
    [ "${STUB_AGENTS_FAIL:-0}" = "1" ] && { echo "stub: agents unavailable" >&2; exit 1; }
    [ -e "$WAKE_ENGINE_STATE/agents-fail" ] && { echo "stub: agents unavailable" >&2; exit 1; }
    python3 - "$STUB_STATE/agents" "$WAKE_ENGINE_STATE/jobs" <<'PY'
import glob, json, os, sys
# One job per short, as the engine lists them: the test engine's (a wake of a session the stub spawned, under the
# same short) stands for the stub's own entry of it.
engine = set(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(glob.escape(sys.argv[2]), '*.json')))
out = []
for f in glob.glob(os.path.join(sys.argv[1], '*')):
    if os.path.basename(f) in engine:
        continue
    m = dict(l.rstrip('\n').split('=', 1) for l in open(f) if '=' in l)
    row = {"id": m.get("short"), "sessionId": m.get("uuid"), "kind": m.get("kind", "background"),
           "name": m.get("name"), "state": m.get("state", "done"),
           "status": m.get("status", ""), "cwd": m.get("cwd", "")}
    if m.get("pid"):
        row["pid"] = int(m["pid"])
    out.append(row)
for f in sorted(glob.glob(os.path.join(glob.escape(sys.argv[2]), '*.json'))):
    try:
        out.append(json.load(open(f)))
    except (OSError, ValueError):
        pass
print(json.dumps(out))
PY
    exit 0 ;;
  stop|rm)
    # A job the test engine started is its own to stop or remove; the stub's entry of the same short (the
    # session the stub spawned, which the engine woke) follows it below.
    if [ -n "${WAKE_ENGINE:-}" ] && [ -f "$WAKE_ENGINE_STATE/jobs/${2:-}.json" ]; then
      python3 -B "$WAKE_ENGINE" "$@" || exit $?
      [ -f "$STUB_STATE/agents/${2:-}" ] || exit 0
    fi ;;
esac
# Every background resume is the test engine's (T2's M2): a wake, with no message after the id; one that
# carries a message is written to its `violations` and exits 2, and the suite fails on any (summary).
if [ -n "${WAKE_ENGINE:-}" ] && [[ " $* " == *" --bg "* ]] && [[ " $* " == *" --resume "* ]]; then
  # STUB_FAIL_BG=1: the launch fails before anything starts, a wake's as a fresh launch's.
  [ "${STUB_FAIL_BG:-0}" = "1" ] && { echo "stub: simulated --bg launch failure" >&2; exit 1; }
  exec python3 -B "$WAKE_ENGINE" "$@"
fi

case "${1:-}" in
  stop)
    # STUB_STOP_FAIL=1: the supervisor refuses. STUB_STOP_NOOP=1: it accepts
    # but the turn keeps running (the row never leaves state=working).
    [ "${STUB_STOP_FAIL:-0}" = "1" ] && { echo "stub: stop refused" >&2; exit 1; }
    f="$STUB_STATE/agents/${2:-}"
    if [ -f "$f" ] && [ "${STUB_STOP_NOOP:-0}" != "1" ]; then sed -i.bak 's/^state=.*/state=stopped/' "$f" && rm -f "$f.bak"; fi
    echo "stopped ${2:-}"; exit 0 ;;
  rm) rm -f "$STUB_STATE/agents/${2:-}"; echo "removed ${2:-}"; exit 0 ;;
  attach) echo "attached ${2:-}"; exit 0 ;;
esac

args=("$@")
prompt="${args[$((${#args[@]} - 1))]}"
has_bg=0; fork=0; session_id=""; name=""; resume_uuid=""; worktree=""; tools="<unset>"; pmode="<unset>"; i=0
while [ $i -lt ${#args[@]} ]; do
  case "${args[$i]}" in
    --bg) has_bg=1 ;;
    --fork-session) fork=1 ;;
    --session-id) i=$((i + 1)); session_id="${args[$i]}" ;;
    -n) i=$((i + 1)); name="${args[$i]}" ;;
    --resume) i=$((i + 1)); resume_uuid="${args[$i]}" ;;
    --worktree) i=$((i + 1)); worktree="${args[$i]}" ;;
    --tools) i=$((i + 1)); tools="${args[$i]}" ;;
    --permission-mode) i=$((i + 1)); pmode="${args[$i]}" ;;
  esac
  i=$((i + 1))
done

# Session uuids come from a counter, shared across homes through STUB_COUNTER
# (two homes on one machine must never mint the same uuid).
counter="${STUB_COUNTER:-$STUB_STATE/counter}"
tx_path() { printf '%s/.claude/projects/%s/%s.jsonl' "$HOME" "$(printf '%s' "$PWD" | sed 's#/#-#g')" "$1"; }
write_asst() {
  local f; f="$(tx_path "$1")"; mkdir -p "$(dirname "$f")"
  python3 - "$f" "$2" <<'PY'
import json, sys
open(sys.argv[1], 'a').write(json.dumps(
    {"type": "assistant", "message": {"content": [{"type": "text", "text": sys.argv[2]}]}}) + "\n")
PY
}

# `-p` with no `--resume` (find's model call, a fresh internal process): the
# find-env line records whether it was marked internal and which transport and
# login variables it was given (never a value: `set`, and for the OAuth token
# whether it is the suite's own `first-party`), its standard input is kept in
# find-prompt.txt, and STUB_FIND_RESULT is its answer; it fails
# (STUB_FORK_FAIL=1), crashes (STUB_FORK_CRASH=1) or is slow (STUB_FORK_SLEEP)
# on the switches the fork reads.
if [ "${1:-}" = "-p" ] && [ -z "$resume_uuid" ]; then
  echo "find-env:internal=${SMNS_INTERNAL:-} marker=$([ -f "$SMINOS_HOME/internal/$$" ] && echo yes || echo no) base=${ANTHROPIC_BASE_URL:+set} token=${ANTHROPIC_AUTH_TOKEN:+set} key=${ANTHROPIC_API_KEY:+set} model=${ANTHROPIC_MODEL:+set} bedrock=${CLAUDE_CODE_USE_BEDROCK:+set} gateway=${GATEWAY_ONLY_KEY:+set} clodex=${CLODEX_SETTINGS:+set} oauth=$([ "${CLAUDE_CODE_OAUTH_TOKEN:-}" = first-party ] && echo first-party || echo "${CLAUDE_CODE_OAUTH_TOKEN:+other}") cwd=$PWD" >> "$STUB_STATE/log/calls.log"
  cat > "$STUB_STATE/log/find-prompt.txt"
  if [ "${STUB_FORK_CRASH:-0}" = "1" ]; then echo "stub: the engine crashed" >&2; exit 3; fi
  [ -n "${STUB_FORK_SLEEP:-}" ] && sleep "$STUB_FORK_SLEEP"
  is_error=false; [ "${STUB_FORK_FAIL:-0}" = "1" ] && is_error=true
  python3 -c 'import json, sys; print(json.dumps({"type": "result", "is_error": sys.argv[2] == "true", "result": sys.argv[1], "session_id": sys.argv[3]}))' \
    "${STUB_FIND_RESULT:-}" "$is_error" "$session_id"
  [ "$is_error" = "true" ] && exit 1
  exit 0
fi

# `-p --resume <id> --fork-session …` (derive's internal fork): a copy of the
# parent's transcript as a new session, registered while it runs, the hook run
# at its start and stop as the harness would, and the JSON result on stdout.
# `--session-id` pins the fork's id, as the real harness honours it.
# STUB_FORK_RESULT is its answer, STUB_FORK_FAIL=1 a failed run,
# STUB_FORK_CRASH=1 a crash that prints nothing on stdout (STUB_FORK_CRASH_STDERR,
# what it prints on stderr), and STUB_FORK_LIST=1 has it
# list the project's members while it runs. STUB_FORK_RENAME=<record>=<name>
# has the parent's owner rename it (/rename: the record's name, source user)
# while the fork runs. The prompt it was given is kept in fork-prompt.txt; the
# fork-env line records its environment and the --tools and --permission-mode
# values it was given (`<unset>` for a flag it was not given).
if [ $fork -eq 1 ]; then
  echo "fork-env:internal=${SMNS_INTERNAL:-} marker=$([ -f "$SMINOS_HOME/internal/$$" ] && echo yes || echo no) nocache=${DISABLE_PROMPT_CACHING:-} tools=[$tools] mode=[$pmode]" >> "$STUB_STATE/log/calls.log"
  printf '%s' "$prompt" > "$STUB_STATE/log/fork-prompt.txt"
  if [ -n "${STUB_FORK_RENAME:-}" ]; then
    python3 - "${STUB_FORK_RENAME%=*}" "${STUB_FORK_RENAME##*=}" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
d["name"], d["nameSource"] = sys.argv[2], "user"
open(sys.argv[1], "w").write(json.dumps(d) + "\n")
PY
  fi
  n=$(cat "$counter" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$counter"
  fork_uuid="${session_id:-$(printf '%08x' "$n")-f0f0-4000-8000-00000000f0f0}"
  parent="$(ls "$HOME"/.claude/projects/*/"$resume_uuid.jsonl" 2>/dev/null | head -1 || true)"
  f="$(tx_path "$fork_uuid")"; mkdir -p "$(dirname "$f")"
  if [ -n "$parent" ]; then cp "$parent" "$f"; else : > "$f"; fi
  printf '{"pid":%s,"sessionId":"%s","name":"stubfork","kind":"interactive","status":"busy","cwd":"%s"}\n' \
    "$$" "$fork_uuid" "$PWD" > "$HOME/.claude/sessions/stubfork-$$.json"
  trap 'rm -f "$HOME/.claude/sessions/stubfork-$$.json"' EXIT
  answer="${STUB_FORK_RESULT:-<message>owns the stub tool</message>}"
  hook() { printf '{"session_id":"%s","transcript_path":"%s","cwd":"%s","hook_event_name":"%s","source":"%s"}' \
    "$fork_uuid" "$f" "$PWD" "$1" "$2" | CLAUDE_PLUGIN_ROOT="$STUB_PLUGIN_ROOT" "$STUB_PLUGIN_ROOT/hooks/smns-record.sh"; }
  hook SessionStart fork
  if [ "${STUB_FORK_CRASH:-0}" = "1" ]; then
    if [ -n "${STUB_FORK_CRASH_STDERR:-}" ]; then printf '%s\n' "$STUB_FORK_CRASH_STDERR" >&2; fi
    exit 3
  fi
  # STUB_FORK_SLEEP: a model call that takes this many seconds.
  [ -n "${STUB_FORK_SLEEP:-}" ] && sleep "$STUB_FORK_SLEEP"
  python3 - "$f" "$answer" <<'PY'
import json, sys
open(sys.argv[1], 'a').write(json.dumps({"type": "assistant", "uuid": "f0f0f0f0-answer", "isSidechain": False,
    "message": {"role": "assistant", "content": [{"type": "text", "text": sys.argv[2]}]}}) + "\n")
PY
  hook Stop ""
  if [ "${STUB_FORK_LIST:-0}" = "1" ]; then "$STUB_SMINOS" list --json > "$STUB_STATE/fork-list.json" 2>&1 || true; fi
  is_error=false; [ "${STUB_FORK_FAIL:-0}" = "1" ] && is_error=true
  python3 -c 'import json, sys; print(json.dumps({"type": "result", "is_error": sys.argv[3] == "true", "result": sys.argv[1], "session_id": sys.argv[2]}))' \
    "$answer" "$fork_uuid" "$is_error"
  if [ "$is_error" = "true" ]; then printf 'stub: warming up\nstub: the fork exploded\n' >&2; exit 1; fi
  exit 0
fi

if [ $has_bg -eq 1 ]; then
  # Transport-env snapshot: what the launched agent would actually inherit,
  # keyed by the prompt's first line so tests can grep the exact launch.
  # `path=` records only whether PATH survived.
  first="${prompt%%$'\n'*}"
  echo "bg-env:$first base=${ANTHROPIC_BASE_URL:-};token=${ANTHROPIC_AUTH_TOKEN:-};sub=${CLAUDE_CODE_SUBAGENT_MODEL:-};keep=${UNRELATED_TRANSPORT_VAR:-};runner=${RUNNER_TRACKING_ID:-};path=${PATH:+set};lane=${MAWS_LANE:-};launched=${MAWS_LAUNCHED_BY:-}" >> "$STUB_STATE/log/calls.log"
  if [ "${STUB_FAIL_BG:-0}" = "1" ]; then
    echo "stub: simulated --bg launch failure" >&2
    exit 1
  fi
  n=$(cat "$counter" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$counter"
  short=$(printf '%08x' "$n")
  uuid="${short}-e808-4cad-a7e0-c1e6447bad28"
  [ "${STUB_NO_UUID:-0}" = "1" ] && uuid=""
  cwd="$PWD"; [ -n "$worktree" ] && cwd="$PWD/.claude/worktrees/$worktree"
  { echo "short=$short"; echo "uuid=$uuid"; echo "name=$name"; echo "state=${STUB_BG_STATE:-done}"
    echo "status=${STUB_BG_STATUS:-}"; echo "cwd=$cwd"; } > "$STUB_STATE/agents/$short"
  if [ -n "$uuid" ]; then
    write_asst "$uuid" "ANSWER:$prompt"
    # The engine's row of a fresh background session (E8), its options saved: a later wake passes no flag.
    python3 - "$HOME/.claude/jobs/${uuid:0:8}/state.json" "$uuid" "$cwd" "$name" "${args[@]}" <<'PY'
import json, os, sys
path, sid, cwd, name, argv = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]
os.makedirs(os.path.dirname(path), exist_ok=True)
flags = [a for a in argv[:-1] if a != "--bg"]
json.dump({"sessionId": sid, "cwd": cwd, "respawnFlags": flags, "state": "working", "name": name},
          open(path, "w"))
PY
  fi
  printf 'backgrounded · \033[36m%s\033[39m · %s\n' "$short" "$name"
  exit 0
fi

echo "stub: unhandled invocation: $*" >&2; exit 1
STUB
chmod +x "$STUB_BIN/claude"
CLAUDE_STUB="$STUB_BIN/claude"
# Stand-in for the `codex` CLI's `queue` verb, in its own PATH dir so one case
# can run without it. It knows the threads listed in $STUB_STATE/codex-threads
# (one "<uuid> <name>" per line), appends every accepted message to
# codex-queue.log, and answers like the real CLI. It shadows any real codex:
# the real one would spin up an app-server under the test HOME.
CODEX_BIN="$TEST_ROOT/bin-codex"
mkdir -p "$CODEX_BIN"
cat > "$CODEX_BIN/codex" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
echo "$*" >> "$STUB_STATE/log/calls.log"
[ "${1:-}" = "queue" ] || { echo "stub: unhandled codex invocation: $*" >&2; exit 1; }
thread=""; message=""
while [ $# -gt 0 ]; do
  case "$1" in
    --thread) thread="$2"; shift ;;
    --message) message="$2"; shift ;;
  esac
  shift
done
[ "${STUB_CODEX_FAIL:-0}" = "1" ] && { echo "Error: failed to queue session message: app server exploded" >&2; exit 1; }
tid="$(awk -v q="$thread" '$1 == q || substr($0, length($1) + 2) == q { print $1; exit }' "$STUB_STATE/codex-threads" 2>/dev/null || true)"
if [ -z "$tid" ]; then
  echo "Error: No active session found matching '$thread'." >&2; exit 1
fi
printf '%s\t%s\n' "$tid" "$message" >> "$STUB_STATE/log/codex-queue.log"
echo "Queued message 01a0aaaa-0000-7000-8000-000000000001 for thread $tid."
STUB
chmod +x "$CODEX_BIN/codex"
export PATH="$STUB_BIN:$CODEX_BIN:$PATH"
# What the stub's derive fork runs: the hook, and the CLI itself.
export STUB_PLUGIN_ROOT="$PLUGIN_ROOT" STUB_SMINOS="$SMINOS"
# The test engine the stub hands a wake to (T2's §8).
export WAKE_ENGINE="$SCRIPT_DIR/wake_engine.py"

# A stand-in for a live session's inbox socket (inbox_standin.py): appends
# every frame it receives to inbox.received, one connection at a time,
# forever, and writes nothing back, as the engine's inbox does. While
# <received>.hold exists, a frame's close waits (<received>.held marks it).
SOCK="$TEST_ROOT/inbox.sock"
RECEIVED="$TEST_ROOT/inbox.received"
python3 "$SCRIPT_DIR/inbox_standin.py" "$SOCK" "$RECEIVED" &
SOCK_PID=$!
disown "$SOCK_PID"
for _ in $(seq 1 50); do [ -S "$SOCK" ] && break; sleep 0.05; done

run() { # capture stdout+stderr and rc without aborting the suite
  set +e; OUT="$("$@" 2>&1)"; RC=$?; set -e
}
held_debt() {   # <session>: "<some event marked held> <attempts counted>" across its delivered records (T2's M3)
  python3 - "$SMINOS_HOME" "$1" <<'PY_HELD_DEBT'
import glob, json, os, sys
ws = [w for p in glob.glob(os.path.join(sys.argv[1], "projects", "*", "delivered", sys.argv[2] + ".json"))
      for w in json.load(open(p)).values() if isinstance(w, dict)]
print(any(w.get("held") for w in ws), sum(w.get("attempts", 0) for w in ws))
PY_HELD_DEBT
}
held_mark() {   # <delivered record> <writer> <seq>: "<attempts> <whether seq is marked held>" (T2's M3)
  python3 -c 'import json,sys; w = json.load(open(sys.argv[1])).get(sys.argv[2], {}); print(w.get("attempts", 0), int(sys.argv[3]) in [int(x[0]) for x in w.get("held", [])])' "$1" "$2" "$3"
}

# ---- the suite's parts -------------------------------------------------------
# SMINOS_PART picks one, for a CI gate each: `core` is this file's own cases,
# `suites` the files it runs beside them (run_suites), `channels` the declared
# channels' suites (run_channels, CH1); unset runs all three. The parts are
# disjoint: no suite runs in two. The suites' files are cut into four lists,
# `suites-a` to `suites-d`, one CI gate each (a, b and c about 8 min each on
# 2026-11-21, when the one list took 24; c, grown to its 20-minute timeout, cut
# again at the question sheet on 2026-12-16); a new file goes at the end of d,
# and moving a cut line rebalances them.
SMINOS_PART="${SMINOS_PART:-all}"
case "$SMINOS_PART" in all | core | suites | suites-a | suites-b | suites-c | suites-d | channels) ;; *)
  echo "SMINOS_PART is all, core, suites, suites-a, suites-b, suites-c, suites-d or channels" >&2; exit 2 ;; esac
run_suites_a() {
  if python3 "$SCRIPT_DIR/test_tui_pending_send.py"; then pass "pending TUI sends survive stopped folding (test_tui_pending_send.py)"; else
    fail "pending TUI sends survive stopped folding (test_tui_pending_send.py)"; fi
  if python3 "$SCRIPT_DIR/test_list_fold.py"; then pass "stopped members fold only in text views (test_list_fold.py)"; else
    fail "stopped members fold only in text views (test_list_fold.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_view_race.py"; then pass "a view holds what another process joined during its reconciliation (test_view_race.py)"; else
    fail "a view holds what another process joined during its reconciliation (test_view_race.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_threads.py"; then pass "every member a thread: its record, the stamp, the reader rule, the journal (test_threads.py)"; else
    fail "every member a thread: its record, the stamp, the reader rule, the journal (test_threads.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_threads_stopped.py"; then pass "a closed session stays: stopped, held, its sender told, a /clear (test_threads_stopped.py)"; else
    fail "a closed session stays: stopped, held, its sender told, a /clear (test_threads_stopped.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_threads_ended.py"; then pass "a thread ends, and returns: the three-day rule, a retire, the settlement, a fill (test_threads_ended.py)"; else
    fail "a thread ends, and returns: the three-day rule, a retire, the settlement, a fill (test_threads_ended.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_threads_branch_b.py"; then pass "the branch review's interleavings: a push rebound, held kept owed, questions by episode and project, a send's end, the sweep's record, join's lock (test_threads_branch_b.py)"; else
    fail "the branch review's interleavings: a push rebound, held kept owed, questions by episode and project, a send's end, the sweep's record, join's lock (test_threads_branch_b.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_threads_owner.py"; then pass "a thread that made a VM is neither retired nor ended: devcloud asked, the census (test_threads_owner.py)"; else
    fail "a thread that made a VM is neither retired nor ended: devcloud asked, the census (test_threads_owner.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_threads_branch_a.py"; then pass "a seat's lifecycle verbs against the writers that race them (test_threads_branch_a.py)"; else
    fail "a seat's lifecycle verbs against the writers that race them (test_threads_branch_a.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_wake.py"; then pass "what a wake reads and says, the record's field, the test engine (test_wake.py)"; else
    fail "what a wake reads and says, the record's field, the test engine (test_wake.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_wake_seat.py"; then pass "the wake: its table for both records, a seat's message after it (test_wake_seat.py)"; else
    fail "the wake: its table for both records, a seat's message after it (test_wake_seat.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_wake_transitions.py"; then pass "the wake against the sweep, a retire, a hand-off, a return, a /clear (test_wake_transitions.py)"; else
    fail "the wake against the sweep, a retire, a hand-off, a return, a /clear (test_wake_transitions.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_wake_delivery.py"; then pass "delivery wakes every stopped thread, and holds what it cannot push (test_wake_delivery.py)"; else
    fail "delivery wakes every stopped thread, and holds what it cannot push (test_wake_delivery.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_wake_verbs.py"; then pass "the verbs, what a sender is told on any machine, and the direct send (test_wake_verbs.py)"; else
    fail "the verbs, what a sender is told on any machine, and the direct send (test_wake_verbs.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_wake_senders.py"; then pass "one, two and five senders over the three ways against the wake, its holds, its grace and its transitions (test_wake_senders.py)"; else
    fail "one, two and five senders over the three ways against the wake, its holds, its grace and its transitions (test_wake_senders.py)"; fi
  if "$SCRIPT_DIR/test-older-cli.sh"; then pass "sminos 1.27.10, 1.51.0, 1.52.0 and 1.54.1 beside this code, each held to its version, over a store whose channel holds messages too (test-older-cli.sh)"; else
    fail "sminos 1.27.10, 1.51.0, 1.52.0 and 1.54.1 beside this code, each held to its version, over a store whose channel holds messages too (test-older-cli.sh)"; fi
  if python3 -B "$SCRIPT_DIR/test_org_retired.py"; then pass "a retired machine's sessions read gone; machines says what the endpoint carries (test_org_retired.py)"; else
    fail "a retired machine's sessions read gone; machines says what the endpoint carries (test_org_retired.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_manager.py"; then pass "the session manager's command: windows, pending, subscriptions (test_manager.py)"; else
    fail "the session manager's command: windows, pending, subscriptions (test_manager.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_manager_serve.py"; then pass "the session manager's page: serve, install, status (test_manager_serve.py)"; else
    fail "the session manager's page: serve, install, status (test_manager_serve.py)"; fi
  # The bridge's session endpoint has a file of its own (short socket paths, a
  # stand-in for the mod); its assertions count here as one.
  echo
  if "$SCRIPT_DIR/test-bridge.sh"; then pass "the bridge endpoint (test-bridge.sh)"; else fail "the bridge endpoint (test-bridge.sh)"; fi
  echo
  if "$SCRIPT_DIR/test-bridge-control.sh"; then pass "the bridge's control and delivery (test-bridge-control.sh)"; else
    fail "the bridge's control and delivery (test-bridge-control.sh)"; fi
  echo
  if "$SCRIPT_DIR/test-bridge-requests.sh"; then pass "the bridge's requests and their settlement (test-bridge-requests.sh)"; else
    fail "the bridge's requests and their settlement (test-bridge-requests.sh)"; fi
  echo
  if "$SCRIPT_DIR/test-bridge-export.sh"; then pass "the bridge's live export to the host (test-bridge-export.sh)"; else
    fail "the bridge's live export to the host (test-bridge-export.sh)"; fi
  echo
  if "$SCRIPT_DIR/test-bridge-order.sh"; then pass "the bridge's row order and snapshot cut (test-bridge-order.sh)"; else
    fail "the bridge's row order and snapshot cut (test-bridge-order.sh)"; fi
  if python3 -B "$SCRIPT_DIR/test_bridge_events.py"; then pass "the bridge child on events: no idle wakeups, the dialog's observation bound to its dialog, the pushed status line (test_bridge_events.py)"; else
    fail "the bridge child on events: no idle wakeups, the dialog's observation bound to its dialog, the pushed status line (test_bridge_events.py)"; fi
}
run_suites_b() {
  # The child's gate client on MAWS's holder socket and its relay to the mod (O12 M4a), O16's fixture replayed at the
  # child; what only the fix-wave host can show it prints as PENDING.
  if python3 -B "$SCRIPT_DIR/test_holder.py"; then
    pass "the bridge's gate client: hello, heartbeats, reconnects, acks in arm order, the relay (test_holder.py)"
  else fail "the bridge's gate client: hello, heartbeats, reconnects, acks in arm order, the relay (test_holder.py)"; fi

  if python3 -B "$SCRIPT_DIR/test_holder_receipts.py"; then
    pass "the bridge child's receipts: activation before the hello, the M4a upgrade, durable admit and release reports (test_holder_receipts.py)"
  else fail "the bridge child's receipts: activation before the hello, the M4a upgrade, durable admit and release reports (test_holder_receipts.py)"; fi
  # Deliveries to a gate process (O12 M4b): the process mode, receipts before the inbox write, settlement at admission.
  if python3 -B "$SCRIPT_DIR/test_holder_deliveries.py"; then
    pass "a gate process's deliveries: its mode, receipts, admission, stop, retries, restarts (test_holder_deliveries.py)"
  else fail "a gate process's deliveries: its mode, receipts, admission, stop, retries, restarts (test_holder_deliveries.py)"; fi
  echo
  if "$SCRIPT_DIR/test-uplink.sh"; then pass "the uplink to the endpoint (test-uplink.sh)"; else
    fail "the uplink to the endpoint (test-uplink.sh)"; fi
  if "$SCRIPT_DIR/test-hub.sh"; then pass "hub projects, and the hub verbs on an endpoint's enrollment (test-hub.sh)"; else
    fail "hub projects, and the hub verbs on an endpoint's enrollment (test-hub.sh)"; fi
  if python3 "$SCRIPT_DIR/test_rl10.py"; then pass "the endpoint (RL10): discovery, the cutover's identity, revocations, policy, legacy-key? (test_rl10.py)"; else
    fail "the endpoint (RL10): discovery, the cutover's identity, revocations, policy, legacy-key? (test_rl10.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_endpoint_standin.py"; then pass "the endpoint stand-in: the hand-off between two machines, known by MAWS's rule (test_endpoint_standin.py)"; else
    fail "the endpoint stand-in: the hand-off between two machines, known by MAWS's rule (test_endpoint_standin.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_streams.py"; then pass "audience streams on the writing side: the names, a session's own stream, the split say, the private sender's refusal, redaction, an unreadable record (test_streams.py)"; else
    fail "audience streams on the writing side: the names, a session's own stream, the split say, the private sender's refusal, redaction, an unreadable record (test_streams.py)"; fi
  if python3 "$SCRIPT_DIR/test_snapshots.py"; then pass "the endpoint's policy-cache rebuild: snapshots? answered in bounded pages, remote writers only, the last done (test_snapshots.py)"; else
    fail "the endpoint's policy-cache rebuild: snapshots? answered in bounded pages, remote writers only, the last done (test_snapshots.py)"; fi
  if python3 "$SCRIPT_DIR/test_words.py"; then pass "a person's words on a cut-over machine: members, receipts, revocations, words?, the deliverers, the label (test_words.py)"; else
    fail "a person's words on a cut-over machine: members, receipts, revocations, words?, the deliverers, the label (test_words.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_words_reply.py"; then
    pass "a reply in the words door's store, delivered on the endpoint's word: its routes, never twice, its note, its ends (test_words_reply.py)"
  else fail "a reply in the words door's store, delivered on the endpoint's word: its routes, never twice, its note, its ends (test_words_reply.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_words_asks.py"; then
    pass "a reply asked about on the endpoint's link and settled by the daemon's pass: press?, its answer, the listing, no older copy (test_words_asks.py)"
  else fail "a reply asked about on the endpoint's link and settled by the daemon's pass: press?, its answer, the listing, no older copy (test_words_asks.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_frame_alias.py"; then pass "a sender's alias in the frames: quoted where it could read as the label or the syntax, bare otherwise, read back whole (test_frame_alias.py)"; else
    fail "a sender's alias in the frames: quoted where it could read as the label or the syntax, bare otherwise, read back whole (test_frame_alias.py)"; fi
  if python3 "$SCRIPT_DIR/test_owed.py"; then pass "what a machine still owes: daemon owed's kinds, its bound and exit, the uplink's taken (test_owed.py)"; else
    fail "what a machine still owes: daemon owed's kinds, its bound and exit, the uplink's taken (test_owed.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_reach.py"; then
    pass "message reach on the log plane: the admitted have, retries, dead writers and voids (test_reach.py)"
  else fail "message reach on the log plane: the admitted have, retries, dead writers and voids (test_reach.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_visibility.py"; then
    pass "a session's reach set by its owner: access and share, widening at the operator's terminal alone and through the app once the endpoint serves its record acts, the unlisted notice before the snapshot, unlisting through the endpoint's audience (test_visibility.py)"
  else fail "a session's reach set by its owner: access and share, widening at the operator's terminal alone and through the app once the endpoint serves its record acts, the unlisted notice before the snapshot, unlisting through the endpoint's audience (test_visibility.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_withheld.py"; then
    pass "the sender's side of a not-reachable refusal: an own event settled withheld, its writer going on, its session told once, a withheld own snapshot restated once (test_withheld.py)"
  else fail "the sender's side of a not-reachable refusal: an own event settled withheld, its writer going on, its session told once, a withheld own snapshot restated once (test_withheld.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_reach_gate.py"; then
    pass "message reach at the send boundary: reach? asked by the uplink alone for every peer push, refused-reach, owed, same owner, projectless (test_reach_gate.py)"
  else fail "message reach at the send boundary: reach? asked by the uplink alone for every peer push, refused-reach, owed, same owner, projectless (test_reach_gate.py)"; fi
  if python3 "$SCRIPT_DIR/test_heads.py"; then pass "an own writer of no session waits for its upstream's head on a new enrolment (test_heads.py)"; else
    fail "an own writer of no session waits for its upstream's head on a new enrolment (test_heads.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_rl10_probes.py"; then
    pass "what the rl10 replay checks in place of its probes: a position is its log's, a words? held to the log it names, a member any session staged here, an unattested scene (test_rl10_probes.py)"
  else fail "what the rl10 replay checks in place of its probes: a position is its log's, a words? held to the log it names, a member any session staged here, an unattested scene (test_rl10_probes.py)"; fi
  # O10's RL10 conversation, MAWS's fixture copied byte for byte, replayed against sminos's own uplink
  # (rl10_conformance.py): every line as written, its probes checked over the whole conversation instead.
  while IFS= read -r line; do
    case "$line" in
      "ok "*) pass "rl10 conformance: ${line#ok }" ;;
      *) fail "rl10 conformance: ${line#FAIL }" ;;
    esac
  done < <(python3 -B "$SCRIPT_DIR/rl10_conformance.py" "$PLUGIN_ROOT/skills/sminos/scripts" "$SCRIPT_DIR/rl10-conversation.json" 2>&1)
}
run_suites_c() {
  if "$SCRIPT_DIR/test-sync.sh"; then pass "sync through the endpoint, two machines (test-sync.sh)"; else
    fail "sync through the endpoint, two machines (test-sync.sh)"; fi
  if "$SCRIPT_DIR/test-archive.sh"; then pass "the archive of a hub project (test-archive.sh)"; else fail "the archive of a hub project (test-archive.sh)"; fi
  if "$SCRIPT_DIR/test-org.sh"; then pass "the org's directory: machine projects, follow-only hellos (test-org.sh)"; else
    fail "the org's directory: machine projects, follow-only hellos (test-org.sh)"; fi
  if "$SCRIPT_DIR/test-remote.sh"; then pass "a repository is a project by its remote (test-remote.sh)"; else
    fail "a repository is a project by its remote (test-remote.sh)"; fi
  if "$SCRIPT_DIR/test-join.sh"; then pass "a session's project: its launch directory, join, moves (test-join.sh)"; else
    fail "a session's project: its launch directory, join, moves (test-join.sh)"; fi
  if "$SCRIPT_DIR/test-address.sh"; then pass "addressing across the org and the sender's copy (test-address.sh)"; else
    fail "addressing across the org and the sender's copy (test-address.sh)"; fi
  if "$SCRIPT_DIR/test-broadcast.sh"; then pass "a say to a scope: list's selector, recorded per project (test-broadcast.sh)"; else
    fail "a say to a scope: list's selector, recorded per project (test-broadcast.sh)"; fi
  if "$SCRIPT_DIR/test-guide.sh"; then pass "the SessionStart guidance (test-guide.sh)"; else
    fail "the SessionStart guidance (test-guide.sh)"; fi
  if "$SCRIPT_DIR/test-smns-guide-hook.sh"; then pass "the guidance's SessionStart hook (test-smns-guide-hook.sh)"; else
    fail "the guidance's SessionStart hook (test-smns-guide-hook.sh)"; fi
  if "$SCRIPT_DIR/test-who.sh"; then pass "a session's address and who reads it back (test-who.sh)"; else
    fail "a session's address and who reads it back (test-who.sh)"; fi
  echo
  if python3 "$SCRIPT_DIR/test_session_plane.py"; then pass "the session plane: presence and subscriptions (test_session_plane.py)"; else
    fail "the session plane: presence and subscriptions (test_session_plane.py)"; fi
  if python3 "$SCRIPT_DIR/test_policy_requests.py"; then
    pass "the machine's policy, requests and settlements, delivery outcomes (test_policy_requests.py)"; else
    fail "the machine's policy, requests and settlements, delivery outcomes (test_policy_requests.py)"; fi
  if python3 "$SCRIPT_DIR/test_rpcs.py"; then pass "the RPCs: checked, bound, at most once (test_rpcs.py)"; else
    fail "the RPCs: checked, bound, at most once (test_rpcs.py)"; fi
  if python3 "$SCRIPT_DIR/test_media.py"; then pass "a desk upload's files: no link followed, excluded, swept (test_media.py)"; else
    fail "a desk upload's files: no link followed, excluded, swept (test_media.py)"; fi
  if python3 "$SCRIPT_DIR/test_records.py"; then pass "each session's record: owners, origin, route, claimed at launch (test_records.py)"; else
    fail "each session's record: owners, origin, route, claimed at launch (test_records.py)"; fi
  if python3 "$SCRIPT_DIR/test_scale.py"; then
    pass "a machine that follows its whole org: no walk per session, no stale re-join, the directory first (test_scale.py)"
  else fail "a machine that follows its whole org: no walk per session, no stale re-join, the directory first (test_scale.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_bench_fleet.py"; then
    pass "the fleet benchmark's figures, launches, stand-in session and sweep (test_bench_fleet.py)"
  else fail "the fleet benchmark's figures, launches, stand-in session and sweep (test_bench_fleet.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_protected.py"; then
    pass "macOS's protected folders: a session there told from what is recorded, no member moved on a directory not read, no derive fork in or above one (test_protected.py)"
  else fail "macOS's protected folders: a session there told from what is recorded, no member moved on a directory not read, no derive fork in or above one (test_protected.py)"; fi
  # What a session runs, from its rows: DX4's shared vectors pin the derivation (jobs_parity.py, vendored by DC9).
  while IFS= read -r line; do
    case "$line" in "ok "*) pass "jobs parity: ${line#ok }" ;; *) fail "jobs parity: ${line#FAIL }" ;; esac
  done < <(python3 "$SCRIPT_DIR/jobs_parity.py" "$PLUGIN_ROOT/skills/sminos/scripts" "$SCRIPT_DIR/dx4-jobs.json" 2>&1)
  # The desk's route tables, one fixture per measured engine, which the bridge loads (MAWS vendors 2.1.307's): their
  # shape, what M1 enables, and what a table carried from an older one changed.
  while IFS= read -r line; do
    case "$line" in "ok "*) pass "route fixture: ${line#ok }" ;; *) fail "route fixture: ${line#FAIL }" ;; esac
  done < <(python3 "$SCRIPT_DIR/routes_check.py" "$SCRIPT_DIR"/routes-*.json 2>&1)
  if python3 "$SCRIPT_DIR/test_subagents.py"; then
    pass "list --subagents: each agent's lifecycle from the engine or the disk, the tree, --done (test_subagents.py)"
  else fail "list --subagents: each agent's lifecycle from the engine or the disk, the tree, --done (test_subagents.py)"; fi
  if python3 "$SCRIPT_DIR/test_jobs.py"; then pass "the jobs ledger: rows in any batches, copies (test_jobs.py)"; else
    fail "the jobs ledger: rows in any batches, copies (test_jobs.py)"; fi
  if python3 "$SCRIPT_DIR/test_reply.py"; then
    pass "a seat's reply is the last thing it said, a final message through the tool included (test_reply.py)"
  else fail "a seat's reply is the last thing it said, a final message through the tool included (test_reply.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_stdin_bodies.py"; then
    pass "each verb's prose from stdin, and the launcher on a session's PATH (test_stdin_bodies.py)"
  else fail "each verb's prose from stdin, and the launcher on a session's PATH (test_stdin_bodies.py)"; fi
  # EN.G1 (docs/doperpowers/plans/2026-11-21-sminos-environments-en-g1.md): its five suite files and its live check's
  # (test-fresh-machine.sh), here and nowhere else.
  if python3 -B "$SCRIPT_DIR/test_notice.py"; then
    pass "a machine's notice: the marker, its route and frame, a direct send's runs, say --exit-held (test_notice.py)"
  else fail "a machine's notice: the marker, its route and frame, a direct send's runs, say --exit-held (test_notice.py)"; fi
  if "$SCRIPT_DIR/test-notice-machines.sh"; then
    pass "a machine's notice between two machines: the thread's current session, the frame, going on (test-notice-machines.sh)"
  else fail "a machine's notice between two machines: the thread's current session, the frame, going on (test-notice-machines.sh)"; fi
  if "$SCRIPT_DIR/test-fresh-machine.sh"; then
    pass "a machine enrolled late: no thread until the spawner is read, the backlog a page at a time, the row wins (test-fresh-machine.sh)"
  else fail "a machine enrolled late: no thread until the spawner is read, the backlog a page at a time, the row wins (test-fresh-machine.sh)"; fi
  if FRESH_MACHINE_ORDER=reverse "$SCRIPT_DIR/test-fresh-machine.sh"; then
    pass "the same with the backlog's writers in reverse order: nothing depends on the hub's lexical order"
  else fail "the same with the backlog's writers in reverse order: nothing depends on the hub's lexical order"; fi
  if python3 -B "$SCRIPT_DIR/test_who_thread.py"; then
    pass "who --thread: the thread a name is, one JSON line for devcloud vm owner (test_who_thread.py)"
  else fail "who --thread: the thread a name is, one JSON line for devcloud vm owner (test_who_thread.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_on.py"; then
    pass "spawn --on, the Mac side: its refusals, vm up's call, origin's branch, the reach rule, the outcome line (test_on.py)"
  else fail "spawn --on, the Mac side: its refusals, vm up's call, origin's branch, the reach rule, the outcome line (test_on.py)"; fi
  if "$SCRIPT_DIR/test-on.sh"; then
    pass "spawn --on between two machines: the VM side for real, its refusals, the wait, what is not known (test-on.sh)"
  else fail "spawn --on between two machines: the VM side for real, its refusals, the wait, what is not known (test-on.sh)"; fi
  # EN.G2's M2: the question channel show asks devcloud (its rendering is test_channels_roster.py's, in channels).
  if python3 -B "$SCRIPT_DIR/test_vm_info.py"; then
    pass "devcloud vm info asked for channel show: its bound, devcloud's own replies read, unavailable, failed, each reply not whole (test_vm_info.py)"
  else fail "devcloud vm info asked for channel show: its bound, devcloud's own replies read, unavailable, failed, each reply not whole (test_vm_info.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_git_isolation.py"; then pass "a fixture's git under a caller's GIT_DIR and GIT_WORK_TREE leaves the caller's repository (test_git_isolation.py)"; else
    fail "a fixture's git under a caller's GIT_DIR and GIT_WORK_TREE leaves the caller's repository (test_git_isolation.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_summary.py"; then pass "a session's summary: asked with its line at every derive and compaction, read from a marked answer, shown by who @<session> and who <commit>, never a withdrawn session's, and who wrote it in list --json (test_summary.py)"; else
    fail "a session's summary: asked with its line at every derive and compaction, read from a marked answer, shown by who @<session> and who <commit>, never a withdrawn session's, and who wrote it in list --json (test_summary.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_find.py"; then pass "find as the org's search: one internal call on the first-party login, list --org's corpus capped, the shorts checked, the gate (test_find.py)"; else
    fail "find as the org's search: one internal call on the first-party login, list --org's corpus capped, the shorts checked, the gate (test_find.py)"; fi
}
run_suites_d() {
  # The question sheet's C2, M1 (docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md): the published set
  # (sminos/types/sheet/), the door and the reader.
  if python3 -B "$SCRIPT_DIR/test_sheet_contract.py"; then
    pass "the question sheet's published set: the generator's, valid, the reader's model, the envelopes, the door (test_sheet_contract.py)"
  else fail "the question sheet's published set: the generator's, valid, the reader's model, the envelopes, the door (test_sheet_contract.py)"; fi
  # M2: the step, the lock, the command's other verbs; the vectors (sheet-vectors/) for what the set does not carry.
  if python3 -B "$SCRIPT_DIR/test_sheet_step.py"; then
    pass "the question sheet's step: every fixture and vector replays, the envelopes, the context, the verbs, deaths, bounds, at once (test_sheet_step.py)"
  else fail "the question sheet's step: every fixture and vector replays, the envelopes, the context, the verbs, deaths, bounds, at once (test_sheet_step.py)"; fi
  # M6: the project log's projection, the stop cleanup's pass, removal's closings, the daemon's sweep.
  if python3 -B "$SCRIPT_DIR/test_sheet_log.py"; then
    pass "the question sheet in the project log: one question and its real answer across stop and resume, where each goes, removal and the sweep (test_sheet_log.py)"
  else fail "the question sheet in the project log: one question and its real answer across stop and resume, where each goes, removal and the sweep (test_sheet_log.py)"; fi
  # C6.4 (MAWS's docs/doperpowers/plans/2026-12-01-question-sheet-c6-4-reach.md): a registration's two versions, the
  # facts a version-2 one reaches a session by, the probe and the step.
  if python3 -B "$SCRIPT_DIR/test_sheet_reach.py"; then
    pass "the question sheet's reach: both versions read, R9's table, the facts, the probe and the step (test_sheet_reach.py)"
  else fail "the question sheet's reach: both versions read, R9's table, the facts, the probe and the step (test_sheet_reach.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_tasks_contract.py"; then
    pass "the Task Board's published set: the generator's, valid, every fixture replayed, the readers, the texts (test_tasks_contract.py)"
  else fail "the Task Board's published set: the generator's, valid, every fixture replayed, the readers, the texts (test_tasks_contract.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_tasks.py"; then
    pass "the Task Board: the store, the door, the start line, the target and a /clear's pair (test_tasks.py)"
  else fail "the Task Board: the store, the door, the start line, the target and a /clear's pair (test_tasks.py)"; fi
  if "$SCRIPT_DIR/test-tasks-hook.sh"; then pass "the Task Board's SessionStart hook: printed first, marked after (test-tasks-hook.sh)"; else
    fail "the Task Board's SessionStart hook: printed first, marked after (test-tasks-hook.sh)"; fi
  if python3 -B "$SCRIPT_DIR/test_tasks_telling.py"; then
    pass "the Task Board telling the asker: the table, the notice, the tell, a due sending, the ended line, the hourly duty (test_tasks_telling.py)"
  else fail "the Task Board telling the asker: the table, the notice, the tell, a due sending, the ended line, the hourly duty (test_tasks_telling.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_task_files.py"; then
    pass "the Task Board's files: the kinds, --attach, stage and file, the human's lines, the readers, the sweep, beneath descriptors (test_task_files.py)"
  else fail "the Task Board's files: the kinds, --attach, stage and file, the human's lines, the readers, the sweep, beneath descriptors (test_task_files.py)"; fi
  # B9 (docs/doperpowers/plans/2026-12-06-task-board-b9-linked-files.md): a linked file copied to the board.
  if python3 -B "$SCRIPT_DIR/test_task_links.py"; then
    pass "the Task Board's linked copies: the writer's reading and its table, the copy at the write, the lines, the readers, the sweep, an older sminos (test_task_links.py)"
  else fail "the Task Board's linked copies: the writer's reading and its table, the copy at the write, the lines, the readers, the sweep, an older sminos (test_task_links.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_task_defer.py"; then
    pass "the Task Board's deferral: defer and undefer at the door, what ends one, the day, the readers, the command line, an older sminos (test_task_defer.py)"
  else fail "the Task Board's deferral: defer and undefer at the door, what ends one, the day, the readers, the command line, an older sminos (test_task_defer.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_task_closers.py"; then
    pass "how a Task Board task closes: a session's done, any session's reopen, the dismissal, the readers, the fifth and sixth forms, an older sminos (test_task_closers.py)"
  else fail "how a Task Board task closes: a session's done, any session's reopen, the dismissal, the readers, the fifth and sixth forms, an older sminos (test_task_closers.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_task_delivery.py"; then
    pass "what became of a Task Board notice: the sending's event, the readers' delivery, show, an older sminos, nothing else moved (test_task_delivery.py)"
  else fail "what became of a Task Board notice: the sending's event, the readers' delivery, show, an older sminos, nothing else moved (test_task_delivery.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_board.py"; then
    pass "the ticket board's plugin called: the guide's line, the /clear grant, a retire's settle, the ending pass's (test_board.py)"
  else fail "the ticket board's plugin called: the guide's line, the /clear grant, a retire's settle, the ending pass's (test_board.py)"; fi
  # C8 (MAWS's docs/doperpowers/plans/2026-12-02-question-sheet-c8-moved-conversation.md): a moved conversation's record.
  if python3 -B "$SCRIPT_DIR/test_sheet_moved.py"; then
    pass "a moved conversation's sheet: the row, what is due, adoption and its waits, the door, the probe, the cleanup, the projection, a chain (test_sheet_moved.py)"
  else fail "a moved conversation's sheet: the row, what is due, adoption and its waits, the door, the probe, the cleanup, the projection, a chain (test_sheet_moved.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_sheet_press.py"; then
    pass "a press on the sheet: the door, what put prints, the reader's snapshot, sheet version, the digest, the envelope, a move (test_sheet_press.py)"
  else fail "a press on the sheet: the door, what put prints, the reader's snapshot, sheet version, the digest, the envelope, a move (test_sheet_press.py)"; fi
  # C9's Track H (docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md): an option's HTML preview.
  if python3 -B "$SCRIPT_DIR/test_sheet_preview.py"; then
    pass "an option's HTML preview: the marker through the step, show's mark, what the model is told, the earlier copy on mixed (test_sheet_preview.py)"
  else fail "an option's HTML preview: the marker through the step, show's mark, what the model is told, the earlier copy on mixed (test_sheet_preview.py)"; fi
  # C9's Track V: the step copies a video into the record; it prints the lock's hold, two figures for the plan.
  if python3 -B "$SCRIPT_DIR/test_sheet_video.py"; then
    pass "a video on a question: the copy on real files, the bound, a call the record holds, the reclaim, show, what the model is told, the lock's hold (test_sheet_video.py)"
  else fail "a video on a question: the copy on real files, the bound, a call the record holds, the reclaim, show, what the model is told, the lock's hold (test_sheet_video.py)"; fi
  # FV3 (docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md): a keyed door's ledger, and the channel door's set.
  if python3 -B "$SCRIPT_DIR/test_doors.py"; then
    pass "a keyed door's ledger: the lines, K2's table, no answer, the file, the lock, the prune (test_doors.py)"
  else fail "a keyed door's ledger: the lines, K2's table, no answer, the file, the lock, the prune (test_doors.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channel_act_contract.py"; then
    pass "the channel door's published set: the generator's, valid, --set, the invalid lines refused (test_channel_act_contract.py)"
  else fail "the channel door's published set: the generator's, valid, --set, the invalid lines refused (test_channel_act_contract.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_words_act_contract.py"; then
    pass "the words door's published set: the generator's, valid, --set, the invalid lines refused, the notes sminos composes (test_words_act_contract.py)"
  else fail "the words door's published set: the generator's, valid, --set, the invalid lines refused, the notes sminos composes (test_words_act_contract.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_released.py"; then
    pass "a session MAWS released: a member, stopped; held, listed, delivered once; only MAWS ends it (test_released.py)"
  else fail "a session MAWS released: a member, stopped; held, listed, delivered once; only MAWS ends it (test_released.py)"; fi
  # MAWS's docs/doperpowers/specs/2026-12-04-peer-sessions-design.md §13 (a) to (c).
  if python3 -B "$SCRIPT_DIR/test_spawn_edge.py"; then
    pass "the spawn edge as it leaves a machine: a cross-machine spawner and its machine, withheld until its audience is known, list --org's published edge, first_joined (test_spawn_edge.py)"
  else fail "the spawn edge as it leaves a machine: a cross-machine spawner and its machine, withheld until its audience is known, list --org's published edge, first_joined (test_spawn_edge.py)"; fi
  # MAWS's docs/doperpowers/specs/2026-12-04-peer-sessions-design.md §13 (d).
  if python3 -B "$SCRIPT_DIR/test_send_session.py"; then
    pass "send --session: only to the session that fills the target, nothing recorded otherwise; every send's id line (test_send_session.py)"
  else fail "send --session: only to the session that fills the target, nothing recorded otherwise; every send's id line (test_send_session.py)"; fi
  # The events spec's M1 (docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md): the waiter, pokes, recovery, presence.
  if python3 -B "$SCRIPT_DIR/test_waiter.py"; then
    pass "the waiter's kernel queue and the poke datagram: each write's hint, an exit not ours, deadlines, the hooks; the shape, a reader's rules, a writer never blocked (test_waiter.py)"
  else fail "the waiter's kernel queue and the poke datagram: each write's hint, an exit not ours, deadlines, the hooks; the shape, a reader's rules, a writer never blocked (test_waiter.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_projection.py"; then
    pass "the projection's coverage and sessions: item 5's recoveries, presence against today's reader, daemon status's coverage (test_projection.py)"
  else fail "the projection's coverage and sessions: item 5's recoveries, presence against today's reader, daemon status's coverage (test_projection.py)"; fi
  # M2: the member layer from per-writer cursors, and item 8's golden comparison with view_of.
  if python3 -B "$SCRIPT_DIR/test_members.py"; then
    pass "the member layer's rows from per-writer cursors equal today's projection after every kind of change, reading only what moved (test_members.py)"
  else fail "the member layer's rows from per-writer cursors equal today's projection after every kind of change, reading only what moved (test_members.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_members_golden.py"; then
    pass "item 8: the projection's member rows equal view_of's on every E1 case, over stores of this code and of 1.27.10, 1.51.0 and 1.95.7; daemon run's member shadow agrees (test_members_golden.py)"
  else fail "item 8: the projection's member rows equal view_of's on every E1 case, over stores of this code and of 1.27.10, 1.51.0 and 1.95.7; daemon run's member shadow agrees (test_members_golden.py)"; fi
  # M7: the delivery path's read of a recipient's own membership, keyed by offset.
  if python3 -B "$SCRIPT_DIR/test_own_membership.py"; then
    pass "a seat-less recipient's membership read on the delivery path equals today's whole read after every kind of change, reading only what was appended (test_own_membership.py)"
  else fail "a seat-less recipient's membership read on the delivery path equals today's whole read after every kind of change, reading only what was appended (test_own_membership.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_upload_read.py"; then
    pass "the upload pass's read of a writer past what was sent equals today's whole read after every kind of change and for any sent, reading only what was appended (test_upload_read.py)"
  else fail "the upload pass's read of a writer past what was sent equals today's whole read after every kind of change and for any sent, reading only what was appended (test_upload_read.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_migrate_reads.py"; then
    pass "migrate leaves the same files with its seat-record reads kept by stat key as with every record parsed, and parses none that held still (test_migrate_reads.py)"
  else fail "migrate leaves the same files with its seat-record reads kept by stat key as with every record parsed, and parses none that held still (test_migrate_reads.py)"; fi
  # M3: daemon run's loop on the projection, its obligations and deadlines (sminos_loop).
  if python3 -B "$SCRIPT_DIR/test_loop.py"; then
    pass "daemon run on the projection: local delivery's latency, every obligation's reason to run again, hints never counted, durations, no durable effect without current absence, a restart's reconstruction (test_loop.py)"
  else fail "daemon run on the projection: local delivery's latency, every obligation's reason to run again, hints never counted, durations, no durable effect without current absence, a restart's reconstruction (test_loop.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_loop_refused.py"; then
    pass "daemon run on the projection: a refusal the bridge keeps after delivery is reported by its own fact (test_loop_refused.py)"
  else fail "daemon run on the projection: a refusal the bridge keeps after delivery is reported by its own fact (test_loop_refused.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_daemon_children.py"; then
    pass "daemon run reaps the children an image before a restart in place left, in both loops, and never a pid that is no longer the one found (test_daemon_children.py)"
  else fail "daemon run reaps the children an image before a restart in place left, in both loops, and never a pid that is no longer the one found (test_daemon_children.py)"; fi
  # M4: the uplink on the projection's baseline and deltas (sminos_feed).
  if python3 -B "$SCRIPT_DIR/test_feed.py"; then
    pass "the projection's feed: a baseline and gap-free deltas, a gap, an epoch and a fallen-behind subscriber each rebaselined, a sync after its rows, the owner's socket alone (test_feed.py)"
  else fail "the projection's feed: a baseline and gap-free deltas, a gap, an epoch and a fallen-behind subscriber each rebaselined, a sync after its rows, the owner's socket alone (test_feed.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_uplink_events.py"; then
    pass "the uplink on the feed: item 4's endpoint legs, an older copy's nudge, a feed gap's rebaseline, no reconciliation, the upload window across a restart (test_uplink_events.py)"
  else fail "the uplink on the feed: item 4's endpoint legs, an older copy's nudge, a feed gap's rebaseline, no reconciliation, the upload window across a restart (test_uplink_events.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_task_status.py"; then
    pass "the Task Board's status kept by daemon run: task status's answer through the store, the board, a hand-off, sessions, a restart in place, a stopped producer (test_task_status.py)"
  else fail "the Task Board's status kept by daemon run: task status's answer through the store, the board, a hand-off, sessions, a restart in place, a stopped producer (test_task_status.py)"; fi
  # M6: the thin CLI (sminos_thin, sminos_executor).
  if python3 -B "$SCRIPT_DIR/test_thin.py"; then
    pass "the thin CLI: say, who, list and record served as today's, fresh against an older copy's write, no fallback after go, the caller's context, today's path when refused (test_thin.py)"
  else fail "the thin CLI: say, who, list and record served as today's, fresh against an older copy's write, no fallback after go, the caller's context, today's path when refused (test_thin.py)"; fi
}
run_suites() { run_suites_a; run_suites_b; run_suites_c; run_suites_d; }
# The declared channels' suites (CH1 of docs/doperpowers/specs/2026-11-21-sminos-channels-ch-design.md), a
# gate of their own (sminos-channels).
run_channels() {
  if python3 -B "$SCRIPT_DIR/test_channels.py"; then
    pass "a channel id told from a project's at every door: the vectors, the kind, names, the .smns rule, an older join (test_channels.py)"
  else fail "a channel id told from a project's at every door: the vectors, the kind, names, the .smns rule, an older join (test_channels.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_wire.py"; then
    pass "the wire: the checker's breaches, a thread's channels on its member frame, a channel's follow, a real uplink over an older copy's join (test_channels_wire.py)"
  else fail "the wire: the checker's breaches, a thread's channels on its member frame, a channel's follow, a real uplink over an older copy's join (test_channels_wire.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_store.py"; then
    pass "a thread's declared set: one durable operation, its statement and its reader, against a wake (test_channels_store.py)"
  else fail "a thread's declared set: one durable operation, its statement and its reader, against a wake (test_channels_store.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_life.py"; then
    pass "the set across a thread's life: the log kept equal to the record, a return, a continuation, an absorption (test_channels_life.py)"
  else fail "the set across a thread's life: the log kept equal to the record, a return, a continuation, an absorption (test_channels_life.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_requests.py"; then
    pass "requests on one machine: every row of the table, under the lock, the words, order and identity (test_channels_requests.py)"
  else fail "requests on one machine: every row of the table, under the lock, the words, order and identity (test_channels_requests.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_roster.py"; then
    pass "the roster, the listing and the pool: list's sections, --channel, answers, channel show and env (test_channels_roster.py)"
  else fail "the roster, the listing and the pool: list's sections, --channel, answers, channel show and env (test_channels_roster.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_names.py"; then
    pass "names through a channel: a verb's target, a bare alias through a shared channel, every row of the id rule (test_channels_names.py)"
  else fail "names through a channel: a verb's target, a bare alias through a shared channel, every row of the id rule (test_channels_names.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_debt.py"; then
    pass "what a channel owes a thread: by its id, past its boundary, across every transition; daemon owed (test_channels_debt.py)"
  else fail "what a channel owes a thread: by its id, past its boundary, across every transition; daemon owed (test_channels_debt.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_delivery.py"; then
    pass "a channel's message pushed, woken for and held, by the thread: the last check, the boundary, receipts, the frame (test_channels_delivery.py)"
  else fail "a channel's message pushed, woken for and held, by the thread: the last check, the boundary, receipts, the frame (test_channels_delivery.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_say.py"; then
    pass "saying into a channel: the doors, a member and an outsider, the reply line, the refusals, chat and list, the merge base's output (test_channels_say.py)"
  else fail "saying into a channel: the doors, a member and an outsider, the reply line, the refusals, chat and list, the merge base's output (test_channels_say.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_lead.py"; then
    pass "the lead: the verb at a terminal and its refusals, whose lead is in effect, the post as its human's words, a notice, channel show (test_channels_lead.py)"
  else fail "the lead: the verb at a terminal and its refusals, whose lead is in effect, the post as its human's words, a notice, channel show (test_channels_lead.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_spawn.py"; then
    pass "spawn --channel here: its statement, its refusals before a launch, its warnings after one, the deadline, the merge base's spawn (test_channels_spawn.py)"
  else fail "spawn --channel here: its statement, its refusals before a launch, its warnings after one, the deadline, the merge base's spawn (test_channels_spawn.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channels_pools.py"; then
    pass "a machine's notice in its pools' channels: the form, which channels, the event, the copy's two errors, queued (test_channels_pools.py)"
  else fail "a machine's notice in its pools' channels: the form, which channels, the event, the copy's two errors, queued (test_channels_pools.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channel_act.py"; then
    pass "the channel door: a session refused, each act once a key, a create and an add cut, a devcloud host, the verdicts (test_channel_act.py)"
  else fail "the channel door: a session refused, each act once a key, a create and an add cut, a devcloud host, the verdicts (test_channel_act.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channel_act_recovery.py"; then
    pass "the channel door's add, remove, pin and unpin: every cut, no answer (test_channel_act_recovery.py)"
  else fail "the channel door's add, remove, pin and unpin: every cut, no answer (test_channel_act_recovery.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channel_act_create.py"; then
    pass "the channel door's create: every cut, a reach changed, two keys of one name, the creation lock, no answer (test_channel_act_create.py)"
  else fail "the channel door's create: every cut, a reach changed, two keys of one name, the creation lock, no answer (test_channel_act_create.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channel_act_retire.py"; then
    pass "the channel door's retire: every cut, a refill, a reopening, a terminal's end, a process, lane B, no stop (test_channel_act_retire.py)"
  else fail "the channel door's retire: every cut, a refill, a reopening, a terminal's end, a process, lane B, no stop (test_channel_act_retire.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_channel_act_bound.py"; then
    pass "the channel door's sets 2 and 3: add, remove and create bound to the thread's session, at the door, at the carry, and past a carrier before set 3 (test_channel_act_bound.py)"
  else fail "the channel door's sets 2 and 3: add, remove and create bound to the thread's session, at the door, at the carry, and past a carrier before set 3 (test_channel_act_bound.py)"; fi
  if python3 -B "$SCRIPT_DIR/test_words_act.py"; then
    pass "the words door: A1 to A9 through it, every cut of its apply, G7's refusals, nothing in a log (test_words_act.py)"
  else fail "the words door: A1 to A9 through it, every cut of its apply, G7's refusals, nothing in a log (test_words_act.py)"; fi
  echo
  if "$SCRIPT_DIR/test-channels.sh"; then pass "channels through the launcher: join, .smns, a verb's fact, create, add, remove, the listing, what is said into one (test-channels.sh)"; else
    fail "channels through the launcher: join, .smns, a verb's fact, create, add, remove, the listing, what is said into one (test-channels.sh)"; fi
  if "$SCRIPT_DIR/test-channels-machines.sh"; then pass "channels across three machines: known for two holders and not a follower, a removal, a return, the last member (test-channels-machines.sh)"; else
    fail "channels across three machines: known for two holders and not a follower, a removal, a return, the last member (test-channels-machines.sh)"; fi
}
summary() {
  echo
  # T2's M2: no launch carries a message. Every resume the stub saw went to the test engine, which wrote one that
  # did to its `violations` (each machine's state of the suite's tree).
  local carried
  carried="$(find "$TEST_ROOT" -name violations -type f -size +0 2>/dev/null | head -5)"
  if [ -n "$carried" ]; then fail "no launch carried a message"; echo "    in: $carried"; head -3 $carried; else
    pass "no launch carried a message"; fi
  if [ "$FAILURES" -eq 0 ]; then
    echo "all $PASSES assertions passed"
  else
    echo "$FAILURES of $((PASSES + FAILURES)) assertions FAILED"
    exit 1
  fi
  exit 0
}
case "$SMINOS_PART" in
  suites) run_suites; summary ;;
  suites-a) run_suites_a; summary ;;
  suites-b) run_suites_b; summary ;;
  suites-c) run_suites_c; summary ;;
  suites-d) run_suites_d; summary ;;
  channels) run_channels; summary ;;
esac

if [[ "${SMINOS_FAMILY_ONLY:-0}" != 1 ]]; then

# ---- 1) usage ----------------------------------------------------------------
echo "usage:"
run "$SMINOS"; assert_rc 2 "$RC" "no arguments is a usage error (exit 2)"
run "$SMINOS" help; assert_rc 0 "$RC" "help exits 0"; assert_contains "$OUT" "sminos spawn" "help lists the verbs"
for verb in post board topology view groups mark leave listen log; do   # `join` came back: a session declaring its project
  run "$SMINOS" "$verb"
  assert_rc 2 "$RC" "removed $verb is a usage error"
  assert_contains "$OUT" 'usage: sminos' "removed $verb shows usage"
done
run "$SMINOS" --help
for verb in post board topology view groups mark leave listen log; do
  assert_not_contains "$OUT" "sminos $verb" "--help omits removed $verb"
done
run "$SMINOS" bogus; assert_rc 2 "$RC" "unknown command is a usage error"
run "$SMINOS" seat; assert_rc 2 "$RC" "bare 'seat' is a usage error"

# ---- 2) migration ------------------------------------------------------------
# Runs only when the DEFAULT root is in use: a separate HOME with the old
# daemon registry, an sminos v2 group, and a record lacking `group`.
echo "migration:"
cd "$WORK"   # a directory in no project: lists and bare names span every project
MH="$TEST_ROOT/mighome"
OLD="$MH/.claude/orchestrating-daemons"
NEW="$MH/.claude/sminos"
mkdir -p "$OLD/board-claims" "$NEW/groups/demo/nodes"
OLD_UUID="11111111-aaaa-4000-8000-000000000001"
printf '{"uuid":"%s","name":"old-worker","status":"idle","current":"%s","cwd":"%s","ticket":"42","task":"legacy"}\n' \
  "$OLD_UUID" "$OLD_UUID" "$WORK" > "$OLD/$OLD_UUID.json"
printf 'legacy reply\n' > "$OLD/$OLD_UUID.reply.txt"
printf '{}' > "$OLD/board-claims/7.json"
printf '{"alias":"scout","parent":"orchestrator","addr":"scout","session":"22222222-bbbb-4000-8000-000000000002","cwd":"/x","branch":"","desc":"scouts ahead","joined":"2026-01-01T00:00:00Z","updated":"2026-01-01T00:00:00Z"}\n' \
  > "$NEW/groups/demo/nodes/scout.json"
# A sessionless v2 node: its seat id is derived, and the derivation is pinned below.
printf '{"alias":"nosess","parent":"","addr":"nosess","session":"","cwd":"/n","branch":"","desc":"no session","joined":"2026-01-01T00:00:00Z","updated":"2026-01-01T00:00:00Z"}\n' \
  > "$NEW/groups/demo/nodes/nosess.json"
CODEX_UUID="12121212-abab-4000-8000-000000000012"
printf '{"uuid":"%s","name":"codexy","status":"idle","current":"%s","cwd":"%s","engine":"codex","pid":"99999","event_log":"/x.events.jsonl","updated":"2026-07-09T09:09:09Z"}\n' \
  "$CODEX_UUID" "$CODEX_UUID" "$WORK" > "$OLD/$CODEX_UUID.json"
# Duplicate (group, alias): the old substrate respawned workers under one name.
DUP_OLD="e1e1e1e1-abab-4000-8000-0000000e1e11"; DUP_NEW="e2e2e2e2-abab-4000-8000-0000000e2e22"
printf '{"uuid":"%s","name":"review-pr-470","group":"fleet","status":"idle","current":"%s","short":"aaaa1111","updated":"2026-07-11T10:00:00Z"}\n' "$DUP_OLD" "$DUP_OLD" > "$OLD/$DUP_OLD.json"
printf '{"uuid":"%s","name":"review-pr-470","group":"fleet","status":"idle","current":"%s","short":"bbbb2222","updated":"2026-07-11T12:00:00Z"}\n' "$DUP_NEW" "$DUP_NEW" > "$OLD/$DUP_NEW.json"
# A codex record with a NEWER updated must not win the alias over a claude record.
DUP_CX="e3e3e3e3-abab-4000-8000-0000000e3e33"
printf '{"uuid":"%s","name":"review-pr-470","group":"fleet","status":"idle","current":"%s","short":"cccc3333","engine":"codex","pid":"99999","updated":"2026-07-12T00:00:00Z"}\n' "$DUP_CX" "$DUP_CX" > "$OLD/$DUP_CX.json"
# A working codex record whose pid is alive is left alone by migration.
CX_LIVE="e4e4e4e4-abab-4000-8000-0000000e4e44"
printf '{"uuid":"%s","name":"cx-live","group":"fleet","status":"working","current":"%s","engine":"codex","pid":"%s","updated":"2026-07-10T00:00:00Z"}\n' "$CX_LIVE" "$CX_LIVE" "$$" > "$OLD/$CX_LIVE.json"
# The same session id joined two v2 groups: the second node must not overwrite the first's seat.
mkdir -p "$NEW/groups/other/nodes"
printf '{"alias":"scout2","parent":"","addr":"scout2","session":"22222222-bbbb-4000-8000-000000000002","cwd":"/y","branch":"","desc":"other side","joined":"2026-01-01T00:00:00Z","updated":"2026-01-01T00:00:00Z"}\n' \
  > "$NEW/groups/other/nodes/scout2.json"
chmod 755 "$OLD"; chmod 644 "$OLD/$OLD_UUID.json"   # the old substrate's wide modes
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" list --all
assert_rc 0 "$RC" "first command against the default root migrates and lists"
if [ -L "$OLD" ]; then pass "old daemon root became a symlink"; else fail "old daemon root became a symlink"; fi
assert_file_exists "$NEW/$OLD_UUID.json" "daemon meta moved into the new root"
assert_file_exists "$NEW/$OLD_UUID.reply.txt" "reply file moved"
assert_file_exists "$NEW/board-claims/7.json" "pipeline sibling dir moved intact"
assert_contains "$(cat "$NEW/$OLD_UUID.json")" '"group": "work"' "record lacking group is stamped from its cwd (dir basename)"
assert_contains "$(cat "$NEW/$OLD_UUID.json")" '"ticket": "42"' "pipeline fields survive the stamp"
assert_file_absent "$NEW/groups/demo/nodes" "v2 nodes dir converted away"
assert_file_exists "$NEW/22222222-bbbb-4000-8000-000000000002.json" "v2 node became a seat keyed by its session"
# The derived id keeps the tool's former name in its namespace: a conversion
# interrupted before the rename already wrote a seat under this very id.
NOSESS_ID="$(python3 -c 'import uuid; print(uuid.uuid5(uuid.NAMESPACE_URL, "agora:demo/nosess"))')"
assert_file_exists "$NEW/$NOSESS_ID.json" "a sessionless v2 node keeps its pre-rename deterministic seat id"
assert_contains "$(cat "$NEW/22222222-bbbb-4000-8000-000000000002.json")" '"brief": "scouts ahead"' "v2 desc became brief"
assert_contains "$(cat "$NEW/22222222-bbbb-4000-8000-000000000002.json")" '"status": "retired"' "converted seat is retired"
assert_contains "$OUT" "old-worker" "migrated daemon listed as a seat"
assert_contains "$OUT" "scout" "converted node listed as a seat"
assert_not_contains "$OUT" "null" "list never prints null for pre-seat records"
assert_contains "$(cat "$NEW/$CODEX_UUID.json")" '"status": "retired"' "legacy codex records are retired by migration"
assert_not_contains "$OUT" "killed" "migration does not signal legacy codex pids"
assert_contains "$(cat "$NEW/$DUP_OLD.json")" '"alias": "review-pr-470@aaaa1111"' "the older duplicate is renamed alias@short"
assert_contains "$(cat "$NEW/$DUP_OLD.json")" '"status": "retired"' "the older duplicate is retired"
assert_contains "$(cat "$NEW/$DUP_OLD.json")" '"name": "review-pr-470"' "dedupe leaves the pipeline's name field untouched"
assert_not_contains "$(cat "$NEW/$DUP_NEW.json")" '"alias": "review-pr-470@' "the newest duplicate keeps the alias"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["updated"])' "$NEW/$DUP_OLD.json")" "2026-07-11T10:00:00Z" "a demoted duplicate keeps its original updated"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("updated",""))' "$NEW/$CODEX_UUID.json")" "2026-07-09T09:09:09Z" "a retired codex record keeps its original updated"
assert_contains "$(cat "$NEW/$DUP_CX.json")" '"alias": "review-pr-470@cccc3333"' "a codex record never wins an alias over a claude record"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$NEW/$CX_LIVE.json")" "working" "a working codex record with a live pid is left as is"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$NEW/$DUP_NEW.json")" "idle" "the newest duplicate keeps its status"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" list y --all
assert_contains "$OUT" "scout2" "a second group's node sharing a session id still converts"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" list x --json
assert_contains "$OUT" '"alias": "scout"' "the first group's node keeps its seat"
assert_equals "$(mode_of "$NEW")" "0700" "migration tightens a 0755 root to 0700"
assert_equals "$(mode_of "$NEW/$OLD_UUID.json")" "0600" "migration tightens a 0644 record to 0600"
rm "$MH/.claude/orchestrating-daemons"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" list
if [ -L "$MH/.claude/orchestrating-daemons" ]; then pass "a missing legacy symlink is recreated on the next run"; else fail "a missing legacy symlink is recreated on the next run"; fi
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" list
assert_contains "$(cat "$NEW/$DUP_OLD.json")" '"alias": "review-pr-470@aaaa1111"' "dedupe is idempotent (no alias@short@short)"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" send codexy "x"
assert_rc 4 "$RC" "send refuses a legacy codex record"
assert_contains "$OUT" "legacy codex" "and says it is a legacy codex record"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" resume codexy "x"
assert_rc 4 "$RC" "resume refuses a legacy codex record"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" fill codexy "x"
assert_rc 4 "$RC" "fill refuses a legacy codex record"
if ls -d "$MH/.claude/sminos.v2-"* >/dev/null 2>&1; then fail "the set-aside v2 root is removed once merged"; else pass "the set-aside v2 root is removed once merged"; fi
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" migrate
assert_rc 0 "$RC" "explicit migrate exits 0 when nothing is left to do"
assert_equals "$OUT" "" "explicit migrate is silent when it did nothing"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" migrate --quiet
assert_rc 0 "$RC" "migrate --quiet is accepted"
# The root's former name: a machine that ran sminos as `agora` has a real
# ~/.claude/agora holding v3 records, with the daemon-era path already a symlink
# into it. That root is renamed into place and the old path becomes a symlink,
# so a still-cached older plugin keeps resolving it.
AH="$TEST_ROOT/agorahome"
mkdir -p "$AH/.claude/agora/groups/g1"
ln -s "$AH/.claude/agora" "$AH/.claude/orchestrating-daemons"
V3_UUID="33333333-cccc-4000-8000-000000000003"
printf '{"uuid":"%s","alias":"keeper","name":"keeper","group":"g1","status":"idle","current":"%s","cwd":"/k","updated":"2026-09-01T00:00:00Z"}\n' "$V3_UUID" "$V3_UUID" > "$AH/.claude/agora/$V3_UUID.json"
run env -u SMINOS_HOME HOME="$AH" "$SMINOS" list --all
assert_rc 0 "$RC" "a root under the former name migrates on the first command"
assert_contains "$OUT" "keeper" "the former root's seats are listed"
assert_file_exists "$AH/.claude/sminos/$V3_UUID.json" "the former root was renamed into place"
if [ -L "$AH/.claude/agora" ] && [ "$(readlink "$AH/.claude/agora")" = "$AH/.claude/sminos" ]; then pass "the former path is a symlink to the root"; else fail "the former path is a symlink to the root"; fi
if [ -L "$AH/.claude/orchestrating-daemons" ]; then pass "the daemon-era symlink is left alone"; else fail "the daemon-era symlink is left alone"; fi
# A real directory recreated at the former path (an older consumer's mkdir -p
# landing in the cutover gap) must never displace a root that holds records.
rm "$AH/.claude/agora"; mkdir "$AH/.claude/agora"
run env -u SMINOS_HOME HOME="$AH" "$SMINOS" list --all
assert_contains "$OUT" "keeper" "a directory recreated at the former path does not displace the root"
assert_file_exists "$AH/.claude/sminos/$V3_UUID.json" "the record-holding root stays where it is"
if [ -L "$AH/.claude/agora" ]; then pass "the recreated directory is folded away and the symlink restored"; else fail "the recreated directory is folded away and the symlink restored"; fi
if ls -d "$AH/.claude/sminos.v2-"* >/dev/null 2>&1; then fail "an empty recreated directory leaves no aside behind"; else pass "an empty recreated directory leaves no aside behind"; fi
# The migration lock keeps the former name so a cached older binary and this one
# serialise on the same file during the upgrade.
assert_file_exists "$AH/.claude/.agora-migrate.lock" "the migration lock is the one older agora binaries take"
# A recreated former root that an older plugin already WROTE INTO — a seat and
# its flock file — is merged, not stranded: the seat surfaces in the fleet.
rm "$AH/.claude/agora"; mkdir "$AH/.claude/agora"
LATE_UUID="44444444-dddd-4000-8000-000000000004"
printf '{"uuid":"%s","alias":"latecomer","name":"latecomer","group":"g1","status":"idle","current":"%s","cwd":"/l","updated":"2026-09-04T00:00:00Z"}\n' "$LATE_UUID" "$LATE_UUID" > "$AH/.claude/agora/$LATE_UUID.json"
printf 'late reply\n' > "$AH/.claude/agora/$LATE_UUID.reply.txt"
: > "$AH/.claude/agora/.metalock"
run env -u SMINOS_HOME HOME="$AH" "$SMINOS" list --all
assert_rc 0 "$RC" "a recreated former root holding a seat migrates cleanly"
assert_file_exists "$AH/.claude/sminos/$LATE_UUID.json" "a seat written into the recreated former root moves into the root"
assert_file_exists "$AH/.claude/sminos/$LATE_UUID.reply.txt" "its reply file moves with it"
assert_contains "$OUT" "latecomer" "the merged seat is listed"
assert_contains "$OUT" "keeper" "the root's own seats are untouched by the merge"
assert_not_contains "$OUT" "unmerged aside entry" "a colliding flock file is dropped, not reported"
if ls -d "$AH/.claude/sminos.v2-"* >/dev/null 2>&1; then fail "the merged aside is removed"; else pass "the merged aside is removed"; fi
if [ -L "$AH/.claude/agora" ]; then pass "the former path is a symlink again after the merge"; else fail "the former path is a symlink again after the merge"; fi
# A leftover $AGORA_HOME would aim every consumer at a fresh, empty registry:
# refuse it outright rather than let dispatchers launch over live seats.
run env -u SMINOS_HOME AGORA_HOME="$AH/.claude/sminos" HOME="$AH" "$SMINOS" list
assert_rc 2 "$RC" "a stale AGORA_HOME is refused (exit 2)"
assert_contains "$OUT" "SMINOS_HOME" "the refusal names the knob that replaced it"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" list
assert_rc 0 "$RC" "migration is idempotent (second run exits 0)"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" list x --json
assert_not_contains "$OUT" '"null"' "list never prints null for a converted node"
assert_contains "$OUT" '"parent": "orchestrator"' "converted node retains its parent"
run env -u SMINOS_HOME HOME="$MH" "$SMINOS" list work --json
assert_contains "$OUT" '"alias": "old-worker"' "list falls back alias → name"

# ---- 3) seats: validation and vacant/registered seats ------------------------
echo "seat add:"
run "$SMINOS" seat add grp "bad/alias"; assert_rc 2 "$RC" "alias with a slash is rejected"
run "$SMINOS" seat add grp ".."; assert_rc 2 "$RC" "'..' is rejected as an alias"
run "$SMINOS" seat add grp human; assert_rc 2 "$RC" "'human' is reserved"
run "$SMINOS" seat add "../grp" x; assert_rc 2 "$RC" "group name with traversal is rejected"
ORCH_UUID="33333333-cccc-4000-8000-000000000003"
run "$SMINOS" seat add grp orchestrator --role lead --session "$ORCH_UUID"
assert_rc 0 "$RC" "registering an existing session as a seat"
assert_equals "$OUT" "seat grp/orchestrator added (session: $ORCH_UUID)" "the confirmation line names the seat and session, no addr"
assert_file_exists "$SMINOS_HOME/$ORCH_UUID.json" "a registered session's seat is keyed by its session id"
assert_equals "$(has_key "$ORCH_UUID" addr)" "False" "a seat record carries no addr"
assert_equals "$(field "$ORCH_UUID" name)" "orchestrator" "a seat record's name is its alias"
run "$SMINOS" seat add grp q --addr q
assert_rc 2 "$RC" "seat add --addr is an unknown argument"
assert_equals "$(seat_id_of q)" "" "the refused seat add wrote no record"
assert_equals "$(field "$ORCH_UUID" role)" "lead" "--role is stored"
assert_equals "$(field "$ORCH_UUID" status)" "idle" "a registered session starts idle"
assert_equals "$(mode_of "$SMINOS_HOME/$ORCH_UUID.json")" "0600" "seat records are private (umask 077)"
assert_equals "$(mode_of "$SMINOS_HOME")" "0700" "the registry root is private"
run "$SMINOS" seat add grp scribe --role writer --brief "keeps notes"
assert_rc 0 "$RC" "adding a vacant seat"
assert_contains "$OUT" "vacant" "vacant seat reported"
run "$SMINOS" list work
assert_contains "$OUT" "vacant" "list shows the vacant seat's state word"
run "$SMINOS" list work --json
assert_contains "$OUT" '"role": "writer"' "list --json carries the seat's role"
# ---- 4) spawn ----------------------------------------------------------------
echo "spawn:"
cd "$WORK"
run "$SMINOS" spawn researcher "PING-scope-42" --role researcher
assert_rc 0 "$RC" "spawn exits 0"
assert_contains "$OUT" "seat spawned: work/researcher" "spawn banner names the seat"
R_UUID="$(banner_uuid "$OUT")"; R_SHORT="$(banner_short "$OUT")"
assert_file_exists "$SMINOS_HOME/$R_UUID.json" "record is named after the first session's uuid (banner bracket form)"
assert_equals "$(field "$R_UUID" alias)" "researcher" "alias recorded"
assert_equals "$(field "$R_UUID" name)" "researcher" "harness display name = alias"
assert_equals "$(has_key "$R_UUID" addr)" "False" "a spawned seat's record carries no addr"
assert_equals "$(field "$R_UUID" group)" "work" "the group derives from the cwd"
assert_equals "$(field "$R_UUID" parent)" "" "no parent is recorded"
assert_equals "$(field "$R_UUID" role)" "researcher" "role recorded"
assert_equals "$(field "$R_UUID" current)" "$R_UUID" "current = first session"
assert_equals "$(field "$R_UUID" short)" "$R_SHORT" "short recorded"
assert_equals "$(field "$R_UUID" status)" "idle" "a first turn that already ended records idle"
assert_equals "$(field "$R_UUID" turns)" "1" "turn 1 recorded"
assert_equals "$(field "$R_UUID" cwd)" "$WORK" "cwd recorded from the harness row"
assert_contains "$(field "$R_UUID" task)" 'You are "researcher", a member of the project "work", spawned by' "every spawn renders the preamble, naming its project"
assert_contains "$(field "$R_UUID" task)" 'the operator. Every session working in this project is a member' "and its spawner: the operator's spawn says so"
assert_not_contains "$(field "$R_UUID" task)" '{{' "and leaves no placeholder"
assert_contains "$(field "$R_UUID" task)" "    sminos chat -n 30" "spawned seat reads family chat before acting, by the name its PATH holds"
assert_not_contains "$(field "$R_UUID" task)" "$PLUGIN_ROOT" "the preamble names no installed path"
assert_equals "$(field "$R_UUID" task | grep -m1 '^    sminos \(chat\|say\|status\|spawn\) ')" "    sminos chat -n 30" "reading chat is the first sminos instruction"
assert_contains "$(field "$R_UUID" task)" "sminos say \"merged #12\"" "preamble teaches an untagged record"
assert_contains "$(field "$R_UUID" task)" "sminos say \"@<alias> your change renames a column I read\"" "preamble teaches a message addressed to one member"
assert_contains "$(field "$R_UUID" task)" "sminos say \"@all main is being rebased, stop pushing\"" "preamble teaches @all"
assert_contains "$(field "$R_UUID" task)" "    sminos say - <<'EOF'" "preamble teaches text with code on stdin, from a quoted heredoc"
assert_contains "$(field "$R_UUID" task)" 'keep it for what every member must act on' "and what @all is for"
assert_contains "$(field "$R_UUID" task)" 'only the tags that open a message' "member preamble teaches that only leading tags address"
assert_contains "$(field "$R_UUID" task)" '@<project>/<alias>' "preamble names another project's member"
assert_contains "$(field "$R_UUID" task)" "it, a reply line to that session's own project" "preamble: an outsider's reply line goes to its own project (CH2's final reading, H10)"
assert_contains "$(field "$R_UUID" task)" "with no reply line: nobody answers it, and its content" "preamble teaches a machine's notice as it arrives: a chat frame from <program>@<machine>, no reply line (X8)"
assert_contains "$(field "$R_UUID" task)" 'message tool (mcp__to-human__message, where you have it) or a' "preamble: the human is reached through the message tool or a <message>, not a say"
assert_not_contains "$(field "$R_UUID" task)" "sminos charge" "preamble does not teach writing the in-charge line: it is derived"
assert_contains "$(field "$R_UUID" task)" "sminos status researcher \"…\"" "and the status line, under the seat's own alias"
assert_contains "$(field "$R_UUID" task)" "sminos spawn <alias> - --brief \"<its standing line>\" [--worktree <name>] <<'EOF'" "preamble teaches spawning a sibling with its line, its task on stdin"
assert_not_contains "$(field "$R_UUID" task)" 'ListAgents' "preamble no longer routes outside a family: the project is the reach"
assert_not_contains "$(field "$R_UUID" task)" '--team' "nor teaches a team chat"
assert_not_contains "$(field "$R_UUID" task)" 'sminos topology' "spawned seat does not read removed topology view"
assert_not_contains "$(field "$R_UUID" task)" 'sminos post' "spawned seat does not use removed board post"
assert_contains "$(field "$R_UUID" task)" "Your task follows." "preamble separates protocol from task"
assert_contains "$(field "$R_UUID" task)" "PING-scope-42" "task text follows the preamble"
assert_file_exists "$SMINOS_HOME/$R_UUID.reply.txt" "reply of an already-finished first turn is recorded"
assert_contains "$(cat "$SMINOS_HOME/$R_UUID.reply.txt")" "ANSWER:" "recorded reply comes from the transcript"
assert_contains "$(grep 'bg-env:You are "' "$STUB_STATE/log/calls.log" | tail -1)" "path=set" "PATH survives the plain-route launch"
assert_contains "$(grep -- '--bg' "$STUB_STATE/log/calls.log" | tail -1)" "--permission-mode auto -n researcher" "launch uses auto permission mode and the alias as display name"

run "$SMINOS" spawn stdinworker - <<'TASK'
STDIN-TASK-1: read `notes.md` and keep "$WORK" as written
TASK
assert_rc 0 "$RC" "spawn reads its task from stdin given -"
assert_contains "$(field "$(banner_uuid "$OUT")" task)" 'STDIN-TASK-1: read `notes.md` and keep "$WORK" as written' "the task reaches the seat verbatim"
run "$SMINOS" spawn plainworker "NOGROUP-1"
assert_rc 0 "$RC" "a second spawn"
P_UUID="$(banner_uuid "$OUT")"
assert_equals "$(field "$P_UUID" group)" "work" "group derived from the cwd"
assert_contains "$(field "$P_UUID" task)" 'You are "plainworker", a member of the project' "every spawn renders the preamble"
assert_equals "$(field "$P_UUID" preamble)" "1" "and records that it did"

# One name: the alias is the harness name, so there is no second address to give.
nb=$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")
run "$SMINOS" spawn z "t" --addr q
assert_rc 2 "$RC" "spawn --addr is an unknown argument"
assert_equals "$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")" "$nb" "no session is launched for the refused --addr"

STUB_BG_STATE=working run "$SMINOS" spawn nowaiter "LONG-TASK-7" --no-wait
assert_rc 0 "$RC" "--no-wait is accepted"
NW_UUID="$(banner_uuid "$OUT")"
assert_equals "$(field "$NW_UUID" status)" "working" "a running first turn records working"
assert_file_absent "$SMINOS_HOME/$NW_UUID.reply.txt" "no reply file while the turn runs"
run "$SMINOS" reply nowaiter
assert_contains "$OUT" "ANSWER:" "reply reads the running turn's transcript"
assert_contains "$OUT" "--- latest reply ---" "reply prints its header"

# spawn refuses a FILLED seat (nowaiter's session answers, busy) but RE-FILLS a
# stopped one.
printf '{"pid":%s,"sessionId":"%s","name":"nowaiter","kind":"background","status":"busy","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$NW_UUID" "$SOCK" > "$HOME/.claude/sessions/nowaiter.json"
run "$SMINOS" spawn nowaiter "x"
assert_rc 4 "$RC" "spawning a filled seat is refused"
assert_contains "$OUT" "is filled (busy) — message it with sminos send" "filled refusal names the state word and points at send"
rm -f "$HOME/.claude/sessions/nowaiter.json"
run "$SMINOS" spawn refillme "FIRST" --role r1 --brief b1
assert_rc 0 "$RC" "first spawn of refillme exits 0"
RF="$(seat_id_of refillme)"
"$SMINOS" meta set refillme ticket 42 lane implement board_dispatch n-8 >/dev/null   # pipeline-owned: ticket and the dispatch marker are per-run, lane describes the seat
"$SMINOS" status refillme "did the first pass" >/dev/null
RF_FIRST="$(field "$RF" current)"
# PROVENANCE RIDES THE LAUNCH DICT. `--stamp field=value` merges into the very
# first write of the record, which is what the board pipeline needs: a separate
# `meta set` after the spawn never runs when the uuid poll times out or the
# caller dies inside it, and the client reads `board_dispatch` precisely to tell
# a dispatched seat from an operator's own.
run "$SMINOS" spawn stamped "STAMPED-1" --stamp board_dispatch=n-7 --stamp lane=implementer
assert_rc 0 "$RC" "spawn with --stamp exits 0"
ST="$(seat_id_of stamped)"
assert_equals "$(field "$ST" board_dispatch)" "n-7" "--stamp lands on the record"
assert_equals "$(field "$ST" lane)" "implementer" "--stamp is repeatable"
run "$SMINOS" spawn badstamp "X" --stamp nosign
assert_rc 2 "$RC" "--stamp without field=value is a usage error"
run "$SMINOS" spawn badstamp "X" --stamp run_bearer=leak
assert_rc 2 "$RC" "--stamp refuses a credential field"
# The drop and the stamp meet on a re-fill, and the stamp wins: meta_set removes
# AFTER it merges, so a dispatched re-fill has to be exempt from its own drop.
"$SMINOS" meta set stamped board_dispatch n-old >/dev/null
run "$SMINOS" spawn stamped "STAMPED-2" --stamp board_dispatch=n-new
assert_rc 0 "$RC" "a dispatched re-fill exits 0"
assert_equals "$(field "$ST" board_dispatch)" "n-new" "its --stamp survives the re-fill's own drop"

run "$SMINOS" spawn refillme "SECOND"
assert_rc 0 "$RC" "re-spawning a stopped seat re-fills it (exit 0)"
assert_contains "$OUT" "seat re-filled: work/refillme" "re-fill is reported"
assert_equals "$(banner_uuid "$OUT")" "$RF" "re-fill banner's bracket uuid is the RECORD filename, not the new session"
assert_equals "$(seat_id_of refillme)" "$RF" "re-fill keeps the same seat id"
assert_equals "$(field "$RF" role)" "r1" "re-fill without --role keeps the seat's role"
assert_equals "$(field "$RF" brief)" "b1" "re-fill without --brief keeps the seat's brief"
assert_contains "$(field "$RF" task)" "SECOND" "re-fill updates the task"
assert_equals "$(field "$RF" turns)" "1" "re-fill resets turns"
assert_equals "$(field "$RF" lane)" "implement" "re-fill keeps the seat-describing pipeline field (lane)"
assert_equals "$(field "$RF" ticket)" "" "re-fill clears the predecessor's run binding (ticket)"
# A RE-FILL IS A NEW OCCUPANT, so it does not inherit the predecessor's
# provenance: a seat a dispatcher once launched, re-filled by hand, would
# otherwise still read as dispatched — and the board client refuses a
# dispatched seat whose bind never lands. A dispatched re-fill re-stamps it.
assert_equals "$(field "$RF" board_dispatch)" "" "re-fill drops the predecessor's dispatch marker"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["history"][0]["ticket"])' "$SMINOS_HOME/$RF.json")" "42" "history[0].ticket records the predecessor's ticket"
if [ "$(field "$RF" current)" != "$RF" ]; then pass "re-fill gives the seat a new session"; else fail "re-fill gives the seat a new session"; fi
assert_not_contains "$(field "$RF" now)" "did the first pass" "a fresh re-fill clears the stale now line"
assert_equals "$(field "$RF" attempts)" "2" "re-fill bumps attempts"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["history"][0]["current"])' "$SMINOS_HOME/$RF.json")" "$RF_FIRST" "history[0] records the previous occupant's session"
run "$SMINOS" spawn refillme "THIRD" --role r2 --brief b2
assert_equals "$(field "$RF" role)" "r2" "re-fill with --role updates the role"
assert_equals "$(field "$RF" brief)" "b2" "re-fill with --brief updates the brief"
assert_equals "$(field "$RF" attempts)" "3" "attempts keeps counting"
"$SMINOS" remove work/refillme >/dev/null

run "$SMINOS" spawn waiter "WAIT-1" --wait
assert_rc 0 "$RC" "--wait exits 0 on a finished turn"
assert_contains "$OUT" "--- reply ---" "--wait prints the reply block"
assert_contains "$OUT" "ANSWER:" "--wait prints the reply text"
W_UUID="$(banner_uuid "$OUT")"
assert_equals "$(field "$W_UUID" status)" "idle" "--wait records idle"

STUB_BG_STATE=working run "$SMINOS" spawn slow "SLOW-1" --wait
assert_rc 1 "$RC" "--wait watcher timeout exits 1"
assert_contains "$OUT" "watcher expired" "watcher timeout is reported"
S_UUID="$(seat_id_of slow)"
assert_equals "$(field "$S_UUID" status)" "working" "watcher timeout leaves status working (the turn is live)"

record_count() { local n=0 f; for f in "$SMINOS_HOME"/*.json; do case "$f" in *.reply.json) ;; *) n=$((n + 1)) ;; esac; done; echo "$n"; }
before=$(record_count)
STUB_FAIL_BG=1 run "$SMINOS" spawn failer "F"
assert_rc 1 "$RC" "a launch that prints no id exits 1"
after=$(record_count)
assert_equals "$after" "$before" "a failed launch leaves no phantom seat"

STUB_NO_UUID=1 run "$SMINOS" spawn nouuid "N"
assert_rc 1 "$RC" "a session with no uuid exits 1"
NU_ID="$(seat_id_of nouuid)"
assert_equals "$(field "$NU_ID" status)" "error" "no-uuid launch records status error"
if [ -n "$(field "$NU_ID" pending_short)" ]; then pass "no-uuid launch records pending_short for recovery"; else fail "no-uuid launch records pending_short for recovery"; fi
"$SMINOS" remove "work/nouuid" >/dev/null

# gateway dimension: env-injected settings/effort ride the launch and are
# persisted; the plain route scrubs the gateway's transport env (PATH survives).
GW="$TEST_ROOT/gw.json"
printf '{"env":{"ANTHROPIC_BASE_URL":"http://gw","ANTHROPIC_AUTH_TOKEN":"tok","CLAUDE_CODE_SUBAGENT_MODEL":"m","PATH":"/nope"}}' > "$GW"
mkdir -p "$HOME/.claude"; cp "$GW" "$HOME/.claude/clodex-settings.json"
export ANTHROPIC_BASE_URL="http://gw" ANTHROPIC_AUTH_TOKEN="fixture-token" CLAUDE_CODE_SUBAGENT_MODEL="sub" UNRELATED_TRANSPORT_VAR="keep" RUNNER_TRACKING_ID="run-1" MAWS_LANE=B MAWS_LAUNCHED_BY=launched-fixture
DAEMON_CLAUDE_SETTINGS="$GW" DAEMON_CLAUDE_EFFORT=high run "$SMINOS" spawn gwworker "GW-1"
assert_rc 0 "$RC" "gateway spawn exits 0"
G_UUID="$(banner_uuid "$OUT")"
assert_equals "$(field "$G_UUID" settings)" "$GW" "DAEMON_CLAUDE_SETTINGS persisted as settings"
assert_equals "$(field "$G_UUID" effort)" "high" "DAEMON_CLAUDE_EFFORT persisted as effort"
launch_settings_of() { # the --settings value of the last --bg launch
  grep -- '--bg' "$STUB_STATE/log/calls.log" | tail -1 | sed -n 's/.*--settings \([^ ]*\).*/\1/p'
}
settings_json() { # file key → that key of the settings file, as JSON
  python3 -c 'import json, sys; print(json.dumps(json.load(open(sys.argv[1])).get(sys.argv[2]), sort_keys=True))' "$1" "$2"
}
settings_env() { # file → its env, as JSON, less the launch id every spawn's settings carry (test_records.py pins it)
  python3 -c 'import json, sys
env = json.load(open(sys.argv[1])).get("env") or {}
launch = env.pop("SMINOS_LAUNCH", "")
print(json.dumps(env, sort_keys=True) if len(launch) == 32 else "no SMINOS_LAUNCH: %r" % launch)' "$1"
}
GW_LAUNCH="$(launch_settings_of)"
assert_contains "$GW_LAUNCH" "$SMINOS_HOME/settings/" "a seat launched under a set SMINOS_HOME gets settings written under it"
assert_equals "$(settings_env "$GW_LAUNCH")" \
  "{\"ANTHROPIC_AUTH_TOKEN\": \"tok\", \"ANTHROPIC_BASE_URL\": \"http://gw\", \"CLAUDE_CODE_SUBAGENT_MODEL\": \"m\", \"PATH\": \"/nope\", \"SMINOS_HOME\": \"$SMINOS_HOME\"}" \
  "the caller's settings merged with the spawner's SMINOS_HOME"
assert_contains "$(grep -- '--bg' "$STUB_STATE/log/calls.log" | tail -1)" "--settings $GW_LAUNCH --effort high" "gateway flags reach the launch"
assert_contains "$(grep 'bg-env:' "$STUB_STATE/log/calls.log" | tail -1)" "base=http://gw;token=fixture-token" "gateway route keeps the transport env"
assert_contains "$(grep 'bg-env:' "$STUB_STATE/log/calls.log" | tail -1)" "runner=;" "RUNNER_TRACKING_ID is always stripped"
assert_contains "$(grep 'bg-env:' "$STUB_STATE/log/calls.log" | tail -1)" ";lane=" "the launch's environment is recorded with its lane marker"
assert_not_contains "$(grep 'bg-env:' "$STUB_STATE/log/calls.log" | tail -1)" "lane=B" \
  "MAWS_LANE is always stripped: a seat a lane B session spawns is no observer (O12 M3)"
assert_not_contains "$(grep 'bg-env:' "$STUB_STATE/log/calls.log" | tail -1)" "launched=launched-fixture" \
  "MAWS_LAUNCHED_BY is always stripped: a seat copies its parent's record, never the spawner's variable (O12 M11)"
run "$SMINOS" spawn plain2 "PLAIN-2"
assert_contains "$(grep 'bg-env:' "$STUB_STATE/log/calls.log" | tail -1)" "base=;token=;sub=;keep=keep;runner=;path=set" "plain route scrubs the gateway env keys, keeps PATH and unrelated vars"
PLAIN_LAUNCH="$(launch_settings_of)"
assert_equals "$(settings_env "$PLAIN_LAUNCH")" "{\"SMINOS_HOME\": \"$SMINOS_HOME\"}" \
  "a plain-route seat's settings carry only the spawner's SMINOS_HOME (and its launch id), the route still the caller's"
assert_equals "$(field "$(banner_uuid "$OUT")" settings)" "" "and its record keeps the plain route"
unset ANTHROPIC_BASE_URL ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_SUBAGENT_MODEL UNRELATED_TRANSPORT_VAR RUNNER_TRACKING_ID MAWS_LANE MAWS_LAUNCHED_BY
# A caller's --settings given inline (a JSON object) is merged the same way.
run "$SMINOS" spawn inlineset "IN-1" --settings '{"model": "x", "env": {"SMINOS_HOME": "/elsewhere"}}'
assert_rc 0 "$RC" "spawn with inline JSON settings exits 0"
assert_equals "$(settings_json "$(launch_settings_of)" model)" '"x"' "an inline settings object is kept"
assert_equals "$(settings_env "$(launch_settings_of)")" "{\"SMINOS_HOME\": \"$SMINOS_HOME\"}" "and its SMINOS_HOME is the spawner's"
"$SMINOS" remove work/inlineset >/dev/null
run "$SMINOS" spawn badset "B" --settings "$TEST_ROOT/no-such-settings.json"
assert_rc 2 "$RC" "a --settings file that cannot be read is a usage error"
assert_contains "$OUT" "no-such-settings.json" "naming it"
# `claude --bg` gives a seat its supervisor's environment, not its spawner's:
# what the seat sees of SMINOS_HOME is what its settings carry. A seat
# spawned under a non-default registry, its hook and a CLI call run in that
# environment, writes into that registry and nowhere else.
ISO_HOME="$TEST_ROOT/iso-home"; ISO_REG="$TEST_ROOT/iso-registry"; ISO_REPO="$TEST_ROOT/iso-repo"
mkdir -p "$ISO_HOME/.claude/sessions" "$ISO_REG" "$ISO_REPO"; chmod 700 "$ISO_REG"
git -c init.defaultBranch=main init -q "$ISO_REPO"
SUITE_REG_BEFORE="$(find "$SMINOS_HOME" -type f ! -name '*.lock' | sort)"
run env HOME="$ISO_HOME" SMINOS_HOME="$ISO_REG" "$SMINOS" spawn isoseat "wait" --cwd "$ISO_REPO"
assert_rc 0 "$RC" "a seat spawns under a non-default registry"
ISO_U="$(banner_uuid "$OUT")"
ISO_SET="$(launch_settings_of)"
SEAT_REG="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["env"]["SMINOS_HOME"])' "$ISO_SET" 2>/dev/null || true)"
assert_equals "$SEAT_REG" "$ISO_REG" "its launch settings name the spawner's registry"
ISO_TX="$ISO_HOME/.claude/projects/iso/$ISO_U.jsonl"
mkdir -p "$(dirname "$ISO_TX")"
printf '%s\n' '{"type":"user","uuid":"iso00001","isSidechain":false,"origin":{"kind":"human"},"message":{"role":"user","content":"go"}}' \
  '{"type":"assistant","uuid":"iso00002","isSidechain":false,"message":{"role":"assistant","content":[{"type":"text","text":"<message>from the isolated seat</message>"}]}}' > "$ISO_TX"
seat_env() { env -u SMINOS_HOME -u DAEMON_HOME HOME="$ISO_HOME" SMINOS_HOME="$SEAT_REG" CLAUDE_CODE_SESSION_ID="$ISO_U" "$@"; }
printf '{"session_id":"%s","transcript_path":"%s","cwd":"%s","hook_event_name":"Stop"}' "$ISO_U" "$ISO_TX" "$ISO_REPO" \
  | seat_env CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" "$PLUGIN_ROOT/hooks/smns-record.sh"
(cd "$ISO_REPO" && seat_env "$SMINOS" status isoseat "reading the brief" > /dev/null 2>&1) || true
assert_contains "$(cat "$ISO_REG"/projects/*/log/*.jsonl 2>/dev/null)" "from the isolated seat" "the seat's hook records into the spawner's registry"
assert_contains "$(cat "$ISO_REG"/projects/*/log/*.jsonl 2>/dev/null)" "reading the brief" "and so does its CLI"
assert_file_absent "$ISO_HOME/.claude/sminos" "the default registry under the seat's HOME is never created"
SUITE_REG_AFTER="$(find "$SMINOS_HOME" -type f ! -name '*.lock' | sort)"
assert_equals "$SUITE_REG_AFTER" "$SUITE_REG_BEFORE" "and no other registry gains a file"

run "$SMINOS" spawn wtworker "WT-1" --worktree "feat x"
assert_rc 0 "$RC" "worktree spawn exits 0"
WT_UUID="$(banner_uuid "$OUT")"
assert_contains "$(grep -- '--bg' "$STUB_STATE/log/calls.log" | tail -1)" "--worktree feat-x" "worktree name is sanitized"
assert_equals "$(field "$WT_UUID" cwd)" "$WORK/.claude/worktrees/feat-x" "cwd is the worktree path the harness reports"
assert_contains "$OUT" "worktree=" "banner notes the worktree"

# Uniqueness is per seat: a live harness session outside the fleet that
# already answers to the alias does not block the alias (the harness tells two
# sessions of one name apart itself).
printf '{"pid":%s,"sessionId":"77777777-aaaa-4000-8000-000000000007","name":"taken","kind":"interactive","status":"idle","messagingSocketPath":"%s"}\n' "$$" "$SOCK" > "$HOME/.claude/sessions/$$.json"
run "$SMINOS" seat add grp taken
assert_rc 0 "$RC" "seat add takes an alias a live session outside the fleet answers to"
run "$SMINOS" seat add grp taken --session 77777777-aaaa-4000-8000-000000000007
assert_rc 0 "$RC" "seat add registers the very session that holds the name"
"$SMINOS" remove grp/taken >/dev/null
run "$SMINOS" spawn taken "T"
assert_rc 0 "$RC" "spawn takes an alias a live session outside the fleet answers to"
rm -f "$HOME/.claude/sessions/$$.json"
"$SMINOS" remove work/taken >/dev/null

# Two projects may both hold an alias; from a directory that is no project a
# bare alias is then ambiguous, and `group/alias` (or `project/alias`) names each.
mkdir -p "$TEST_ROOT/one" "$TEST_ROOT/two"
run "$SMINOS" spawn a "wait" --cwd "$TEST_ROOT/one"
assert_rc 0 "$RC" "spawn one/a exits 0"
ONE_A="$(banner_uuid "$OUT")"
printf '{"pid":%s,"sessionId":"%s","name":"a","kind":"background","status":"busy","messagingSocketPath":"%s"}\n' "$SOCK_PID" "$ONE_A" "$SOCK" > "$HOME/.claude/sessions/one-a.json"
run "$SMINOS" spawn a "wait" --cwd "$TEST_ROOT/two"
assert_rc 0 "$RC" "spawn two/a exits 0 while one/a is live"
TWO_A="$(banner_uuid "$OUT")"
printf '{"pid":%s,"sessionId":"%s","name":"a","kind":"background","status":"idle","messagingSocketPath":"%s"}\n' "$SOCK_PID" "$TWO_A" "$SOCK" > "$HOME/.claude/sessions/two-a.json"
run "$SMINOS" list --json
assert_equals "$(printf '%s' "$OUT" | python3 -c 'import json, sys
print(sorted((d["project"], d["state"]) for d in json.load(sys.stdin) if d["alias"] == "a"))')" \
  "[('one', 'busy'), ('two', 'idle')]" "both projects hold a live seat named a"
assert_equals "$(field "$TWO_A" name)" "a" "the second seat's name is its alias too"
assert_contains "$(grep -- '--bg' "$STUB_STATE/log/calls.log" | tail -1)" "-n a " "the second seat launches under its alias"
run "$SMINOS" send a "x"
assert_rc 4 "$RC" "send to an alias two projects hold exits 4"
assert_equals "$OUT" "sminos: ambiguous seat 'a' matches: one/a, two/a" "the ambiguity lists group/alias, no ids"
run "$SMINOS" status a "x"
assert_equals "$OUT" "sminos: ambiguous seat 'a' matches: one/a, two/a" "every seat verb lists the ambiguity the same way"
: > "$RECEIVED"
run "$SMINOS" send two/a "x"
assert_rc 0 "$RC" "send to group/alias delivers"
assert_equals "$(grep -v '^id: ' <<<"$OUT")" "sent to two/a" "the delivery names the seat by its one name, no harness name beside it"
rm -f "$HOME/.claude/sessions/one-a.json" "$HOME/.claude/sessions/two-a.json"
"$SMINOS" remove one/a >/dev/null; "$SMINOS" remove two/a >/dev/null

# Lifecycle lock: a spawn of a seat whose lock another sminos process holds is
# refused, never duplicated.
python3 - "$(lock_file work/locked)" <<'PY' &
import fcntl, os, sys, time
os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)
f = open(sys.argv[1], "a+")
fcntl.flock(f, fcntl.LOCK_EX)
time.sleep(3)
PY
HOLDER=$!
sleep 0.4
nb=$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")
run "$SMINOS" spawn locked "L"
assert_rc 4 "$RC" "a spawn while the seat's lifecycle lock is held is refused"
assert_contains "$OUT" "being changed by another sminos process" "lock refusal is explained"
assert_equals "$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")" "$nb" "no session is launched while the lock is held"
mkdir -p "$TEST_ROOT/other"
run "$SMINOS" spawn locked "L" --cwd "$TEST_ROOT/other"
assert_rc 0 "$RC" "the lock is the seat's (group/alias): the same alias in another group spawns meanwhile"
kill "$HOLDER" 2>/dev/null || true; wait "$HOLDER" 2>/dev/null || true
"$SMINOS" remove other/locked >/dev/null

# ---- 5) sync (finalize) and blocked shapes -----------------------------------
echo "sync:"
run "$SMINOS" sync waiter; assert_equals "$OUT" "noop" "sync on an idle seat is noop"
# The seat 'slow' is working with a live row (state running) → live.
run "$SMINOS" sync slow; assert_equals "$OUT" "live" "sync on a running turn is live"
# Lingering finished shape: state=working + status=idle → done → idle.
SLOW_SHORT="$(field "$S_UUID" short)"
sed -i.bak 's/^state=.*/state=working/; s/^status=.*/status=idle/' "$STUB_STATE/agents/$SLOW_SHORT" && rm -f "$STUB_STATE/agents/$SLOW_SHORT.bak"
run "$SMINOS" sync slow; assert_equals "$OUT" "idle" "lingering working+idle shape finalizes as idle"
assert_equals "$(field "$S_UUID" status)" "idle" "sync wrote status idle"
assert_file_exists "$SMINOS_HOME/$S_UUID.reply.txt" "sync recorded the reply"
# absent: a working seat whose row is gone.
"$SMINOS" meta set slow status working >/dev/null
rm -f "$STUB_STATE/agents/$SLOW_SHORT"
run "$SMINOS" sync slow; assert_equals "$OUT" "absent" "sync with no harness row is absent"
assert_equals "$(field "$S_UUID" status)" "working" "absent leaves the record untouched"
# error: state failed.
{ echo "short=$SLOW_SHORT"; echo "uuid=$S_UUID"; echo "name=slow"; echo "state=failed"; echo "status="; echo "cwd=$WORK"; } > "$STUB_STATE/agents/$SLOW_SHORT"
run "$SMINOS" sync slow; assert_equals "$OUT" "error" "a failed row finalizes as error"
assert_equals "$(field "$S_UUID" status)" "error" "sync wrote status error"

# Blocked on AskUserQuestion: the question lives in the tool_use input; the
# reply must render it and point at the answer path.
ASKQ_UUID="44444444-dddd-4000-8000-000000000004"
ASKQ_TX="$HOME/.claude/projects/fake-proj/$ASKQ_UUID.jsonl"
mkdir -p "$(dirname "$ASKQ_TX")"
python3 - "$ASKQ_TX" <<'PY'
import json, sys
row = {"type": "assistant", "message": {"content": [
    {"type": "text", "text": "Before I pick, one question."},
    {"type": "tool_use", "name": "AskUserQuestion",
     "input": {"questions": [{"question": "Which color should the widget be?",
                              "options": [{"label": "Red"}, {"label": "Blue"}]}]}}]}}
open(sys.argv[1], "w").write(json.dumps(row) + "\n")
PY
"$SMINOS" seat add grp asker --session "$ASKQ_UUID" >/dev/null
"$SMINOS" meta set asker status blocked >/dev/null
{ echo "short=aaaa0001"; echo "uuid=$ASKQ_UUID"; echo "name=asker"; echo "state=blocked"; echo "status=idle"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/aaaa0001"
run "$SMINOS" sync asker; assert_equals "$OUT" "idle" "an ended blocked-shape turn finalizes as idle"
ASK_REPLY="$(cat "$SMINOS_HOME/$ASKQ_UUID.reply.txt")"
assert_contains "$ASK_REPLY" "Which color should the widget be?" "pending AskUserQuestion surfaced in the reply"
assert_contains "$ASK_REPLY" "Red / Blue" "pending question options rendered"
assert_contains "$ASK_REPLY" "Before I pick, one question." "turn text still printed alongside the question"
assert_contains "$ASK_REPLY" 'sminos send asker "<answer>"' "reply points at the answer path"
assert_not_contains "$ASK_REPLY" "blocked on a harness prompt" "a rendered question gets no harness-prompt marker"
PERM_UUID="55555555-eeee-4000-8000-000000000005"
python3 - "$HOME/.claude/projects/fake-proj/$PERM_UUID.jsonl" <<'PY'
import json, sys
open(sys.argv[1], "w").write(json.dumps(
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "About to ask something."}]}}) + "\n")
PY
"$SMINOS" seat add grp permer --session "$PERM_UUID" >/dev/null
"$SMINOS" meta set permer status blocked >/dev/null
{ echo "short=aaaa0002"; echo "uuid=$PERM_UUID"; echo "name=permer"; echo "state=blocked"; echo "status=idle"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/aaaa0002"
run "$SMINOS" sync permer; assert_equals "$OUT" "idle" "blocked-without-question also finalizes idle"
assert_contains "$(cat "$SMINOS_HOME/$PERM_UUID.reply.txt")" "blocked on a harness prompt" "blocked-without-question reply carries the harness-prompt marker"

# A natively-woken turn: the harness's own SendMessage started it and it ended
# between two syncs, so the record never left `idle` and the reply file still
# describes the PREVIOUS turn. The transcript's mtime is the only witness.
NAT_UUID="3d3d2222-abab-4000-8000-00000003d3d2"
"$SMINOS" seat add grp nativewoke --session "$NAT_UUID" >/dev/null
printf 'PREVIOUS TURN TEXT\n' > "$SMINOS_HOME/$NAT_UUID.reply.txt"
python3 - "$HOME/.claude/projects/fake-proj/$NAT_UUID.jsonl" <<'PY'
import json, sys
open(sys.argv[1], "w").write(json.dumps(
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "NATIVELY WOKEN ANSWER"}]}}) + "\n")
PY
python3 -c 'import os, sys, time; t = time.time()
os.utime(sys.argv[1], (t - 10, t - 10)); os.utime(sys.argv[2], (t, t))' \
  "$SMINOS_HOME/$NAT_UUID.reply.txt" "$HOME/.claude/projects/fake-proj/$NAT_UUID.jsonl"
run "$SMINOS" reply nativewoke
assert_contains "$OUT" "NATIVELY WOKEN ANSWER" "reply prefers a transcript newer than the recorded reply"
assert_not_contains "$OUT" "PREVIOUS TURN TEXT" "the previous turn's recorded reply is not what reply shows"
{ echo "short=nat00099"; echo "uuid=$NAT_UUID"; echo "name=nativewoke"; echo "state=working"; echo "status=idle"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/nat00099"
run "$SMINOS" sync nativewoke
assert_equals "$OUT" "idle" "sync reconciles an idle seat whose transcript moved on"
assert_contains "$(cat "$SMINOS_HOME/$NAT_UUID.reply.txt")" "NATIVELY WOKEN ANSWER" "sync re-recorded the natively-woken turn's reply"
run "$SMINOS" sync nativewoke
assert_equals "$OUT" "noop" "a second sync, with the reply now current, is noop"
"$SMINOS" remove grp/nativewoke >/dev/null; rm -f "$STUB_STATE/agents/nat00099"

run "$SMINOS" sync --all
assert_rc 0 "$RC" "sync --all runs"
run "$SMINOS" sync
assert_rc 0 "$RC" "bare sync = --all"

# ---- 6) send: the one delivery verb ------------------------------------------
echo "send:"
# A live peer record for the orchestrator seat: the socket server's pid is
# alive, its socket accepts connections.
printf '{"pid":%s,"sessionId":"%s","name":"my session","kind":"interactive","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$ORCH_UUID" "$WORK" "$SOCK" > "$HOME/.claude/sessions/$SOCK_PID.json"
run "$SMINOS" send orchestrator "hello there"
assert_rc 0 "$RC" "send to a live seat exits 0"
assert_equals "$(grep -v '^id: ' <<<"$OUT")" "sent to grp/orchestrator" "send reports the target by its one name"
assert_equals "$(tail -n 1 <<<"$OUT" | grep -cE '^id: [0-9a-f]{8}$')" "1" "send's last line is the id its frame carries"
assert_contains "$(cat "$RECEIVED")" "id=$(tail -n 1 <<<"$OUT" | cut -c5-)]" "the id printed is the frame's"
sleep 0.2
assert_contains "$(cat "$RECEIVED")" '"type": "user"' "frame is the documented user-message shape"
assert_contains "$(tail -c 400 "$RECEIVED")" '[sminos message from human id=' "the frame's first line names the sender and carries a message id"
assert_contains "$(tail -c 400 "$RECEIVED")" ']\nhello there' "the message follows the frame's first line"
if grep -q 'sminos message from human id=[0-9a-f]\{8\}\]' "$RECEIVED"; then pass "the frame id is eight hex digits"; else fail "the frame id is eight hex digits"; fi
assert_equals "$(field "$ORCH_UUID" status)" "working" "a send to a live seat records its turn as working"
"$SMINOS" meta set orchestrator status idle >/dev/null
run "$SMINOS" send scribe "x"
assert_rc 4 "$RC" "send to a vacant seat is refused (exit 4)"
assert_contains "$OUT" 'sminos fill grp/scribe "<task>"' "the vacant refusal points at fill"
run "$SMINOS" send "my session" "by name" --from ops
assert_rc 0 "$RC" "send resolves a live harness session name when no seat matches"
sleep 0.2
assert_contains "$(tail -c 400 "$RECEIVED")" '[sminos message from ops id=' "--from is honored"
assert_contains "$(tail -c 400 "$RECEIVED")" ']\nby name' "the raw-name frame carries the message"
# --wait needs a seat record to watch: a session name or a codex thread is
# refused before anything is delivered.
RECV_BEFORE="$(wc -c < "$RECEIVED")"
run "$SMINOS" send "my session" "not delivered" --wait
assert_rc 2 "$RC" "send --wait to a raw session name is refused"
assert_contains "$OUT" "--wait needs a seat" "the refusal says why"
assert_equals "$(printf '%s' "$OUT" | wc -l | tr -d ' ')" "0" "the refusal is one line"
sleep 0.2
assert_equals "$(wc -c < "$RECEIVED")" "$RECV_BEFORE" "nothing reached the session before the refusal"
run "$SMINOS" send nobody-here "x"
assert_rc 4 "$RC" "send to an unknown target exits 4"

# ---- 6b) codex threads, through codex's durable message queue ----------------
# When no seat and no live harness session matches, the target is tried as a
# Codex thread (id or exact name) via `codex queue`; `codex:` skips the lookups.
echo "send to codex:"
NOCODEX_PATH="$STUB_BIN:$(dirname "$(command -v python3)"):/usr/bin:/bin"
run env PATH="$NOCODEX_PATH" "$SMINOS" send nobody-here "x"
assert_rc 4 "$RC" "without codex on PATH an unknown target still exits 4"
assert_contains "$OUT" "no seat or live session matching" "without codex the refusal names only seats and sessions"
assert_not_contains "$OUT" "codex" "without codex the refusal does not mention codex"
printf '%s\n' "01a07a8a-569e-7923-b476-8a7d7d6271c3 spike thread" "01a0730b-88ff-7591-a446-c278aa14093f orchestrator" > "$STUB_STATE/codex-threads"
run "$SMINOS" send nobody-here "x"
assert_rc 4 "$RC" "with codex on PATH an unknown target exits 4"
assert_contains "$OUT" "or codex thread matching" "with codex the refusal names codex threads too"
assert_not_contains "$(cat "$STUB_STATE/log/calls.log")" "queue --thread nobody-here" "a bare name is never tried as a codex thread (a name miss costs codex a full history scan)"
run "$SMINOS" send 01a0aaaa-0000-7000-8000-00000000dead "x"
assert_rc 4 "$RC" "an unknown thread id exits 4"
assert_contains "$(cat "$STUB_STATE/log/calls.log")" "queue --thread 01a0aaaa-0000-7000-8000-00000000dead" "a bare thread id IS tried with codex before giving up"
run "$SMINOS" send codex:01a07a8a-569e-7923-b476-8a7d7d6271c3 "held back" --wait
assert_rc 2 "$RC" "send --wait to a codex thread is refused"
assert_contains "$OUT" "--wait needs a seat" "the codex refusal says why"
assert_not_contains "$(cat "$STUB_STATE/log/calls.log")" "queue --thread 01a07a8a" "nothing was queued before the refusal"
run "$SMINOS" send 01a07a8a-569e-7923-b476-8a7d7d6271c3 "ping codex"
assert_rc 0 "$RC" "a codex thread id is accepted"
assert_contains "$OUT" "queued for codex thread 01a07a8a-569e-7923-b476-8a7d7d6271c3 (01a0aaaa-0000-7000-8000-000000000001)" "send reports the thread and the queued submission"
assert_contains "$OUT" "read between turns" "the report says when codex reads it"
assert_not_contains "$OUT" "sent to" "a queued message is not reported as sent"
assert_contains "$(cat "$STUB_STATE/log/codex-queue.log")" "[sminos message from human id=" "the queued text opens with the same frame header"
assert_contains "$(cat "$STUB_STATE/log/codex-queue.log")" "ping codex" "the message body is queued"
run "$SMINOS" send "spike thread" "by name"
assert_rc 4 "$RC" "a bare codex thread NAME is not resolved"
run "$SMINOS" send "codex:spike thread" "by name" --from ops
assert_rc 0 "$RC" "codex:<name> resolves an exact codex thread name"
assert_contains "$OUT" "queued for codex thread 01a07a8a" "the name is reported as its thread id"
assert_contains "$(cat "$STUB_STATE/log/codex-queue.log")" "[sminos message from ops id=" "--from is honored for codex targets"
run "$SMINOS" send orchestrator "to the seat"
assert_rc 0 "$RC" "a seat alias that a codex thread also carries reaches the seat"
assert_contains "$OUT" "sent to grp/orchestrator" "the seat wins over the codex thread of the same name"
run "$SMINOS" send codex:orchestrator "to codex"
assert_rc 0 "$RC" "codex: routes straight to codex"
assert_contains "$OUT" "queued for codex thread 01a0730b" "codex: skips the seat lookup"
run "$SMINOS" send codex:no-such-thread "x"
assert_rc 4 "$RC" "codex: with an unknown thread exits 4"
assert_contains "$OUT" "no codex thread matching 'no-such-thread'" "codex: refusal names the thread"
run env STUB_CODEX_FAIL=1 "$SMINOS" send codex:orchestrator "x"
assert_rc 1 "$RC" "a codex failure other than an unknown thread exits 1"
assert_contains "$OUT" "codex queue failed for 'orchestrator': Error: failed to queue session message: app server exploded" "the codex error text is surfaced"
run "$SMINOS" list work
assert_contains "$OUT" "idle" "a seat with a live peer record shows idle"

# procStart is a wall-clock string with no zone in it: the harness writes it in
# UTC while `ps -o lstart=` prints local time, so comparing the two as text
# read every live seat as `stopped` and made send refuse everything on any
# machine that is not on UTC. The pid below is really running, so its start
# time is real; these cases pin that the same instant written either way still
# reads as the same process, and that an unrelated time still reads as a
# recycled pid.
lstart_as() { # utc|local → the socket server's real start time in that zone
  # LC_ALL=C, exactly as sminos reads it: a localized ps prints "수  9/ 2 23:08:14 2026".
  LSTART="$(LC_ALL=C LANG=C ps -o lstart= -p "$SOCK_PID")" python3 -c '
import os, sys, time
t = time.strptime(" ".join(os.environ["LSTART"].split()), "%a %b %d %H:%M:%S %Y")
epoch = time.mktime(t)
print(time.strftime("%a %b %e %H:%M:%S %Y", time.gmtime(epoch) if sys.argv[1] == "utc" else time.localtime(epoch)))' "$1"
}
peer_with_procstart() { # procStart-string → rewrite the orchestrator's peer record
  printf '{"pid":%s,"sessionId":"%s","name":"my session","kind":"interactive","status":"idle","cwd":"%s","procStart":"%s","messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$ORCH_UUID" "$WORK" "$1" "$SOCK" > "$HOME/.claude/sessions/$SOCK_PID.json"
}
peer_with_procstart "$(lstart_as local)"
run "$SMINOS" send orchestrator "procstart local"
assert_rc 0 "$RC" "a procStart written in local time identifies the process"
peer_with_procstart "$(lstart_as utc)"
run "$SMINOS" send orchestrator "procstart utc"
assert_rc 0 "$RC" "a procStart written in UTC identifies the same process (the harness writes UTC; ps prints local)"
run "$SMINOS" list work
assert_contains "$OUT" "idle" "and the seat still reads idle rather than stopped"
peer_with_procstart "Mon Jan  1 00:00:00 2001"
run "$SMINOS" send orchestrator "procstart bogus"
assert_rc 0 "$RC" "an unrelated procStart reads as a recycled pid: the send is recorded and held (T2's §6)"
assert_contains "$OUT" "recorded and held: the session is stopped and is not woken: no conversation of it is on that machine" "held for its thread, with no transcript for its session here (T2's §5)"
assert_equals "$(grep -v '^id: ' <<<"$OUT" | wc -l | tr -d ' ')" "1" "said in one line, beside the id line"
assert_not_contains "$(cat "$RECEIVED")" "procstart bogus" "the recycled pid receives no frame"
assert_equals "$(held_debt "$ORCH_UUID")" "True 0" "owed, marked for its thread, no attempt counted"
assert_not_contains "$(grep -- '^--bg --resume' "$STUB_STATE/log/calls.log" | tail -1)" "procstart bogus" "no resume of a gone seat is attempted"
printf '{"pid":%s,"sessionId":"%s","name":"my session","kind":"interactive","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$ORCH_UUID" "$WORK" "$SOCK" > "$HOME/.claude/sessions/$SOCK_PID.json"

run "$SMINOS" wake orchestrator "wake up" --from boss
assert_rc 2 "$RC" "wake exits 2"
assert_equals "$OUT" 'sminos: wake was folded into send — sminos send <seat> "<msg>" [--wait] [--from F]' "wake answers with the pointer to send, one line"
run "$SMINOS" wake --wait nobody-at-all "x" --from boss
assert_rc 2 "$RC" "wake with its old flags first still exits 2"
assert_contains "$OUT" "wake was folded into send" "and prints the pointer, never looking the seat up"
run "$SMINOS" wake
assert_contains "$OUT" "wake was folded into send" "a bare wake prints the pointer too"

# send --wait needs EVIDENCE the message landed (the frame's id in the
# target's transcript, or a busy row) before it waits for a reply.
{ echo "short=orch0001"; echo "uuid=$ORCH_UUID"; echo "name=my session"; echo "kind=interactive"; echo "state="; echo "status=idle"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/orch0001"
SMINOS_ACK_TIMEOUT=0.4 run "$SMINOS" send orchestrator "ACK-0" --wait
assert_rc 1 "$RC" "send --wait without evidence of receipt exits 1"
assert_not_contains "$OUT" "--- reply ---" "no reply block is printed without evidence"
"$SMINOS" meta set orchestrator status idle >/dev/null
# The window is a liveness bound: the send waits as long as it needs for the
# frame to land, and returns as soon as the marker is in the transcript.
( SMINOS_ACK_TIMEOUT="$LIVENESS_SECONDS" "$SMINOS" send orchestrator "ACK-1" --wait > "$TEST_ROOT/ack.out" 2>&1; echo $? > "$TEST_ROOT/ack.rc" ) &
ACKW=$!
wait_until grep -qF 'ACK-1' "$RECEIVED" || echo "    (ACK-1 never reached the inbox)"
ACK_ID="$(grep -F 'ACK-1' "$RECEIVED" | grep -o 'id=[0-9a-f]\{8\}' | tail -1 | cut -d= -f2)"
mkdir -p "$HOME/.claude/projects/fake-proj"
python3 - "$HOME/.claude/projects/fake-proj/$ORCH_UUID.jsonl" "$ACK_ID" <<'PY'
import json, sys
with open(sys.argv[1], "a") as f:
    f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "[sminos message from human id=%s]\nACK-1" % sys.argv[2]}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ACKED " + sys.argv[2]}]}}) + "\n")
PY
wait "$ACKW" || true
assert_equals "$(cat "$TEST_ROOT/ack.rc")" "0" "send --wait exits 0 once the marker appears in the transcript"
assert_contains "$(cat "$TEST_ROOT/ack.out")" "sent to grp/orchestrator" "acknowledged send --wait names the seat"
assert_contains "$(cat "$TEST_ROOT/ack.out")" "--- reply ---" "acknowledged send --wait prints the reply block"
assert_contains "$(cat "$TEST_ROOT/ack.out")" "ACKED $ACK_ID" "acknowledged send --wait prints the turn's reply"

# Wake branch (T2's M2): 'researcher' has a session but no live peer → its process started again with
# `--bg --resume <id>` and no message, then the frame pushed to it as to a live session.
wake_inputs() { cat "$STUB_STATE/wake/inputs/$1" 2>/dev/null || true; }
# bg_row <session> <cwd>: the engine's row of a background session as a spawn under `auto` leaves it (E8), for a
# seat added over a made-up session: its wakes pass no flag and its turns run in that mode, as a spawned seat's do
# (with none, a wake runs it in the default mode, which asks, and the next wake is refused for it).
bg_row() {
  python3 - "$HOME/.claude/jobs/${1:0:8}/state.json" "$1" "$2" <<'PY_ROW'
import json, os, sys
os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)
json.dump({"sessionId": sys.argv[2], "cwd": sys.argv[3], "respawnFlags": ["--permission-mode", "auto"],
           "state": "done"}, open(sys.argv[1], "w"))
PY_ROW
}
run "$SMINOS" send researcher "again please"
assert_rc 0 "$RC" "send to a stopped seat exits 0"
assert_contains "$OUT" "sent to work/researcher (woken)" "a send to a stopped seat wakes it and says so"
RESUME_LINE="$(grep -- '^--bg --resume' "$STUB_STATE/log/calls.log" | tail -1)"
assert_equals "$RESUME_LINE" "--bg --resume $R_UUID" "the wake's argv ends at the session id: no flag (its row), no message"
assert_equals "$(wake_inputs "$R_UUID" | grep -c 'again please')" "1" "the message reaches the woken process's inbox once"
assert_contains "$(wake_inputs "$R_UUID")" "[sminos] A note from sminos on this machine" "opened by the wake's line"
assert_equals "$(field "$R_UUID" current)" "$R_UUID" "same-id wake keeps current"
assert_equals "$(field "$R_UUID" turns)" "2" "the push increments turns"
assert_equals "$(field "$R_UUID" short)" "$R_SHORT" "a same-id wake keeps the session's short"
assert_equals "$(field "$R_UUID" status)" "working" "a pushed message records working"
assert_equals "$(has_key "$R_UUID" pending_short)" "False" "a wake writes no pending_short"
run "$SMINOS" send researcher "with reply" --wait
assert_contains "$OUT" "--- reply ---" "send --wait prints the reply block"
assert_contains "$OUT" "reply to " "send --wait prints the reply to its own message"
assert_not_contains "$(grep -- '^--bg --resume' "$STUB_STATE/log/calls.log" | tail -1)" "with reply" "a live seat is pushed to, not woken"
"$CLAUDE_STUB" stop "$R_SHORT" >/dev/null
NJOBS=$(ls "$STUB_STATE/wake/jobs" 2>/dev/null | wc -l | tr -d ' ')
touch "$STUB_STATE/wake/silent-copy"
run "$SMINOS" send researcher "silent copy?"
rm -f "$STUB_STATE/wake/silent-copy"
assert_rc 0 "$RC" "a send whose wake the engine answered with a silent copy is recorded and held (T2's §6)"
assert_contains "$OUT" "recorded and held: the session is stopped and is not woken: waking it failed, and its machine tries again" "and says so"
assert_equals "$(field "$R_UUID" current)" "$R_UUID" "the record is left untouched after a copy"
assert_equals "$(ls "$STUB_STATE/wake/jobs" 2>/dev/null | wc -l | tr -d ' ')" "$NJOBS" "the copy is removed: no new job is left"
assert_contains "$(tail -4 "$STUB_STATE/log/calls.log")" "rm " "the copy was removed with claude rm"

# ---- 6b) resume: process-level continuation ---------------------------------
echo "resume:"
run "$SMINOS" resume plainworker "RES-1"
assert_rc 0 "$RC" "resume exits 0"
assert_contains "$OUT" "resumed work/plainworker" "resume reports the seat"
assert_equals "$(grep -- '^--bg --resume' "$STUB_STATE/log/calls.log" | tail -1)" "--bg --resume $P_UUID" "resume's wake argv is exactly --bg --resume <id>"
assert_equals "$(wake_inputs "$P_UUID" | grep -c 'RES-1')" "1" "its message is pushed to the woken process once"
assert_contains "$(cat "$SMINOS_HOME"/projects/*/log/*.jsonl)" '"text": "RES-1"' "and recorded in the project's log first, as send records one"
assert_equals "$(field "$P_UUID" turns)" "2" "resume increments turns"
assert_equals "$(field "$P_UUID" current)" "$P_UUID" "same-id resume keeps current"
run "$SMINOS" resume plainworker "RES-1b" --model opus --effort high
assert_rc 0 "$RC" "resume accepts route flags for argv compatibility"
assert_contains "$OUT" "keeps its saved options; --model/--settings/--effort ignored" "resume warns that route flags are ignored"
assert_equals "$(grep -- '^--bg --resume' "$STUB_STATE/log/calls.log" | tail -1)" "--bg --resume $P_UUID" "route flags never reach a resume argv"
assert_equals "$(field "$P_UUID" model)" "" "resume leaves the recorded model untouched"
assert_equals "$(field "$P_UUID" effort)" "" "resume leaves the recorded effort untouched"
P_SHORT="$(field "$P_UUID" short)"
sed -i.bak 's/^state=.*/state=working/; s/^status=.*/status=busy/' "$STUB_STATE/agents/$P_SHORT" && rm -f "$STUB_STATE/agents/$P_SHORT.bak"
run "$SMINOS" resume plainworker "RES-2"
assert_rc 0 "$RC" "resume of a live turn exits 0"
assert_contains "$(grep -E '^(stop|--bg)' "$STUB_STATE/log/calls.log" | tail -2 | head -1)" "stop $P_SHORT" "a live turn is stopped before the wake"
run "$SMINOS" resume plainworker "RES-4" --wait
assert_rc 0 "$RC" "resume --wait exits 0"
assert_contains "$OUT" "--- reply ---" "resume --wait prints the reply block"
assert_contains "$OUT" "reply to " "resume --wait prints the reply to its own message"
# The wake lock: a launch already in flight (its holder line) past the wait is not doubled.
"$CLAUDE_STUB" stop "$R_SHORT" >/dev/null
python3 - "$SMINOS_HOME/$R_UUID.resume.lock" <<'PY' &
import fcntl, sys, time
f = open(sys.argv[1], "a+")
fcntl.flock(f, fcntl.LOCK_EX)
f.seek(0); f.truncate(); f.write("pid 1 since 2026-01-01T00:00:00Z"); f.flush()
time.sleep(8)
PY
LOCKER=$!
sleep 0.4
nb=$(grep -c -- '^--bg --resume' "$STUB_STATE/log/calls.log" || true)
run "$SMINOS" send researcher "twin"
assert_rc 0 "$RC" "a send while another wake is in flight is recorded, not refused"
assert_contains "$OUT" "researcher: recorded: its process is starting, and the daemon delivers it" "the wake in flight is a hold that passes on its own (T2's §5)"
assert_equals "$(grep -c -- '^--bg --resume' "$STUB_STATE/log/calls.log" || true)" "$nb" "and no second launch is made"
kill "$LOCKER" 2>/dev/null || true; wait "$LOCKER" 2>/dev/null || true

# ---- 7) retire / fill --------------------------------------------------------
echo "retire / fill:"
run "$SMINOS" retire researcher
assert_rc 0 "$RC" "retire exits 0"
assert_equals "$(field "$R_UUID" status)" "retired" "retire marks the seat retired"
assert_contains "$(tail -3 "$STUB_STATE/log/calls.log")" "stop $(field "$R_UUID" short)" "retire stops the current turn"
assert_contains "$OUT" "sminos fill work/researcher --resume" "retire hints at re-filling"
nb=$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")
run "$SMINOS" send researcher "are you there"
assert_rc 4 "$RC" "send to a retired seat is refused (exit 4)"
assert_contains "$OUT" "work/researcher is retired" "the refusal names the state"
assert_contains "$OUT" 'sminos fill work/researcher' "and points at fill"
assert_equals "$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")" "$nb" "no session is resumed for a retired seat"
run "$SMINOS" fill researcher "FRESH-START"
assert_rc 0 "$RC" "fresh fill exits 0"
assert_contains "$OUT" "seat filled: work/researcher" "fill reports the seat"
NEWCUR="$(field "$R_UUID" current)"
if [ "$NEWCUR" != "$R_UUID" ]; then pass "fresh fill gives the seat a new session while keeping the seat id"; else fail "fresh fill gives the seat a new session while keeping the seat id"; fi
assert_not_contains "$(grep -- '--bg' "$STUB_STATE/log/calls.log" | tail -1)" "--resume" "fresh fill does not resume"
assert_contains "$(field "$R_UUID" task)" 'You are "researcher", a member of the project' "fresh fill re-renders the preamble for a wired seat"
assert_contains "$(field "$R_UUID" task)" "FRESH-START" "fresh fill carries the new task"
assert_equals "$(field "$R_UUID" turns)" "1" "fresh fill resets turns"
run "$SMINOS" fill researcher "CONTINUE" --resume
assert_rc 0 "$RC" "fill --resume exits 0"
assert_contains "$OUT" "filled work/researcher" "fill --resume reports the seat"
assert_equals "$(grep -- '^--bg' "$STUB_STATE/log/calls.log" | tail -1)" "--bg --resume $NEWCUR" "fill --resume wakes the current session with the bare argv"
assert_equals "$(wake_inputs "$NEWCUR" | grep -c 'CONTINUE')" "1" "and pushes its task to it once"
assert_equals "$(field "$R_UUID" current)" "$NEWCUR" "fill --resume keeps the session id"
printf '{"pid":%s,"sessionId":"%s","name":"researcher","kind":"bg","status":"idle","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$(field "$R_UUID" current)" "$SOCK" > "$HOME/.claude/sessions/live-researcher.json"
run "$SMINOS" fill researcher "x"
assert_rc 4 "$RC" "filling a live seat is refused"
rm -f "$HOME/.claude/sessions/live-researcher.json"
run "$SMINOS" retire waiter --purge
assert_rc 0 "$RC" "retire --purge exits 0"
assert_file_absent "$SMINOS_HOME/$W_UUID.json" "purge removes the record"
assert_file_absent "$SMINOS_HOME/$W_UUID.reply.txt" "purge removes the reply"
run "$SMINOS" retire wtworker
assert_contains "$OUT" "branch worktree-feat-x" "retiring a worktree'd seat notes the branch"

# ---- 8) status / meta / attach ----------------------------------------
echo "status / meta / attach:"
run "$SMINOS" status plainworker "drafting the outline"
assert_equals "$(field "$P_UUID" now)" "drafting the outline" "status writes the now line"
run "$SMINOS" list work --stopped
assert_contains "$OUT" "drafting the outline" "list --stopped shows the stopped seat's now line"
run "$SMINOS" meta get plainworker now
assert_equals "$OUT" "drafting the outline" "meta get reads a field"
run "$SMINOS" meta set plainworker lane implement
assert_equals "$(field "$P_UUID" lane)" "implement" "meta set writes a field"
printf '{"uuid":"%s","name":"bearer-one","group":"grp","status":"working","run_bearer":"tok-fake"}' "66666666-ffff-4000-8000-000000000006" > "$SMINOS_HOME/66666666-ffff-4000-8000-000000000006.json"
chmod 600 "$SMINOS_HOME/66666666-ffff-4000-8000-000000000006.json"
chmod 640 "$SMINOS_HOME/$P_UUID.json"
chmod 755 "$SMINOS_HOME"
run "$SMINOS" meta set bearer-one status blocked
assert_contains "$OUT" "sminos: migrated: tightened the root to 0700; tightened 1 file(s) to 0600" "the next run says what it tightened"
"$SMINOS" meta set plainworker status blocked >/dev/null
assert_equals "$(mode_of "$SMINOS_HOME/66666666-ffff-4000-8000-000000000006.json")" "0600" "a bearer-carrying record stays 0600 across writes"
assert_equals "$(mode_of "$SMINOS_HOME/$P_UUID.json")" "0600" "a record left wider than 0600 is tightened on the next run"
assert_equals "$(mode_of "$SMINOS_HOME")" "0700" "a root left wider than 0700 is tightened on the next run"
"$SMINOS" remove bearer-one >/dev/null
run "$SMINOS" attach plainworker
assert_contains "$OUT" "claude attach $(field "$P_UUID" short)" "attach prints the harness command when not a TTY"
run "$SMINOS" status nope idle
assert_rc 4 "$RC" "an unknown seat exits 4"
run "$SMINOS" status "$(printf '%s' "$P_UUID" | cut -c1-8)" idle
assert_rc 4 "$RC" "a seat id prefix no longer names a seat"
assert_contains "$OUT" "no seat or member matching" "the prefix is reported as no seat"
run "$SMINOS" status "$(field "$P_UUID" short)" idle
assert_rc 4 "$RC" "a harness short id no longer names a seat"
run "$SMINOS" status "$P_UUID" idle
assert_rc 0 "$RC" "a full seat id resolves"
# A seat re-filled into a new session: its session id differs from its seat id.
RS_SEAT="0a0a1111-abab-4000-8000-0000000a1111"; RS_SESS="0a0a2222-abab-4000-8000-0000000a2222"
printf '{"uuid":"%s","alias":"refilled","group":"grp","status":"idle","current":"%s","short":"rs000001"}' \
  "$RS_SEAT" "$RS_SESS" > "$SMINOS_HOME/$RS_SEAT.json"
run "$SMINOS" status "$RS_SESS" idle
assert_contains "$OUT" "grp/refilled" "a full session id resolves to its seat"
run "$SMINOS" status "$(printf '%s' "$RS_SESS" | cut -c1-13)" idle
assert_rc 4 "$RC" "a session id prefix no longer names a seat"
run "$SMINOS" status rs000001 idle
assert_rc 4 "$RC" "nor does the short id the record carries"
"$SMINOS" remove grp/refilled >/dev/null

run "$SMINOS" list
assert_not_contains "$OUT" "null" "fleet list never prints null"
run "$SMINOS" list --state retired
assert_contains "$OUT" "wtworker" "--state filters"
assert_not_contains "$OUT" "orchestrator" "--state excludes other words"

# ---- 11) exit-gate wave ------------------------------------------------------
echo "exit-gate wave:"

# Redaction: a secret-shaped field never reaches a model-facing surface.
SEC_UUID="88888888-abab-4000-8000-000000000088"
printf '{"uuid":"%s","name":"secretary","alias":"secretary","group":"grp","status":"idle","current":"%s","run_bearer":"SEKRIT","api_token":"NOPE"}' \
  "$SEC_UUID" "$SEC_UUID" > "$SMINOS_HOME/$SEC_UUID.json"
run "$SMINOS" list --json grp
assert_not_contains "$OUT" "SEKRIT" "list --json never emits run_bearer"
assert_not_contains "$OUT" "NOPE" "list --json never emits a *_token field"
run "$SMINOS" list grp
assert_not_contains "$OUT" "SEKRIT" "list never emits run_bearer"
run "$SMINOS" meta get secretary run_bearer
assert_rc 4 "$RC" "meta get refuses a credential field (the CLI is model-callable)"
assert_not_contains "$OUT" "SEKRIT" "the refused credential value is not echoed"
run "$SMINOS" meta get secretary status
assert_equals "$OUT" "idle" "meta get still reads ordinary fields"
"$SMINOS" remove grp/secretary >/dev/null

# send: an ambiguous seat name propagates (exit 4), never silently falling
# through to a raw harness-name lookup.
"$SMINOS" seat add ga dup >/dev/null
"$SMINOS" seat add gb dup >/dev/null
run "$SMINOS" send dup "hi"
assert_rc 4 "$RC" "send to an ambiguous seat name exits 4"
assert_equals "$OUT" "sminos: ambiguous seat 'dup' matches: ga/dup, gb/dup" "the ambiguity is named, not hidden by a name fallback"
"$SMINOS" remove ga/dup >/dev/null; "$SMINOS" remove gb/dup >/dev/null

# Recycled-pid peer: a peer record whose pid is alive but names another
# process (its procStart is not the live pid's) must NOT count as live (so it
# can't block a fill or a name reuse). The record decides, never the socket: a
# record whose process runs is live whether or not its inbox answers.
STALE_UUID="99999999-abab-4000-8000-000000000099"
"$SMINOS" seat add grp stale --session "$STALE_UUID" >/dev/null
printf '{"pid":%s,"sessionId":"%s","name":"stale","kind":"bg","status":"idle","messagingSocketPath":"%s/gone.sock"}\n' \
  "$$" "$STALE_UUID" "$TEST_ROOT" > "$HOME/.claude/sessions/stale.json"
run "$SMINOS" fill grp/stale "REFILL" --resume
assert_rc 4 "$RC" "a record whose process runs is live though its socket is missing — fill refuses (a resume would copy it)"
assert_contains "$OUT" "is filled (idle)" "saying it is filled"
printf '{"pid":%s,"sessionId":"%s","name":"stale","kind":"bg","status":"idle","procStart":"Mon Jan  1 00:00:00 2001","messagingSocketPath":"%s/gone.sock"}\n' \
  "$$" "$STALE_UUID" "$TEST_ROOT" > "$HOME/.claude/sessions/stale.json"
run "$SMINOS" fill grp/stale "REFILL" --resume
assert_not_contains "$OUT" "is filled" "a record whose live pid is another process is not live — fill is not refused as filled"
rm -f "$HOME/.claude/sessions/stale.json"; "$SMINOS" remove grp/stale >/dev/null

# sync promotes a natively-woken idle seat (harness shows it running) to working.
NAT_UUID="aaaa1111-abab-4000-8000-0000000a1111"
"$SMINOS" seat add grp native --session "$NAT_UUID" >/dev/null   # status idle
{ echo "short=nat00001"; echo "uuid=$NAT_UUID"; echo "name=native"; echo "state=working"; echo "status=busy"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/nat00001"
"$SMINOS" meta set native short nat00001 >/dev/null
run "$SMINOS" sync grp/native
assert_equals "$OUT" "live" "sync reports a natively-woken idle seat as live"
assert_equals "$(field "$NAT_UUID" status)" "working" "sync promotes the idle-but-running seat to working"
rm -f "$STUB_STATE/agents/nat00001"; "$SMINOS" remove grp/native >/dev/null

# send's socket-send failure falls through to the resume path (never raises).
FAIL_UUID="bbbb2222-abab-4000-8000-0000000b2222"
"$SMINOS" seat add grp flaky --session "$FAIL_UUID" >/dev/null
# Its record's pid runs but is another process (a recycled pid): not live.
printf '{"pid":%s,"sessionId":"%s","name":"flaky","kind":"bg","status":"idle","procStart":"Mon Jan  1 00:00:00 2001","messagingSocketPath":"%s"}\n' \
  "$$" "$FAIL_UUID" "$SOCK" > "$HOME/.claude/sessions/flaky.json"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$FAIL_UUID.jsonl"   # resumable: its transcript is here
kill "$SOCK_PID" 2>/dev/null || true; wait "$SOCK_PID" 2>/dev/null || true; rm -f "$SOCK"   # socket_ok now fails
run "$SMINOS" send grp/flaky "PLEASE"
assert_rc 0 "$RC" "send whose live socket vanished still exits 0 via the wake"
assert_contains "$OUT" "sent to grp/flaky (woken)" "the vanished-socket send fell through to a wake"
rm -f "$HOME/.claude/sessions/flaky.json"; "$SMINOS" remove grp/flaky >/dev/null
# restart the socket server for any later use / clean teardown
python3 "$SCRIPT_DIR/inbox_standin.py" "$SOCK" "$RECEIVED" & SOCK_PID=$!; disown "$SOCK_PID"
for _ in $(seq 1 50); do [ -S "$SOCK" ] && break; sleep 0.05; done

# Legacy records remain read-only history: remove drops the record, not its
# unrelated historical scratch file.
CX_UUID="cccc3333-abab-4000-8000-0000000c3333"
EL="$TEST_ROOT/legacy.events.jsonl"
: > "$EL"
printf '{"uuid":"%s","name":"cx","alias":"cx","group":"grp","status":"retired","engine":"codex","event_log":"%s"}' \
  "$CX_UUID" "$EL" > "$SMINOS_HOME/$CX_UUID.json"
run "$SMINOS" remove grp/cx
assert_rc 0 "$RC" "removing a legacy record succeeds"
assert_file_absent "$SMINOS_HOME/$CX_UUID.json" "remove deletes legacy record"
assert_file_exists "$EL" "remove leaves legacy history alone"

# derive_group uses the OWNING repository, not a linked worktree's dir name.
REPO="$TEST_ROOT/myrepo"
mkdir -p "$REPO"; git init -q "$REPO"; git -C "$REPO" config user.email t@t; git -C "$REPO" config user.name t
git -C "$REPO" commit -q --allow-empty -m init
WTDIR="$REPO/.claude/worktrees/feat-x"
git -C "$REPO" worktree add -q "$WTDIR" -b wt-feat-x >/dev/null 2>&1
run "$SMINOS" spawn wtchild "WT-GROUP" --cwd "$WTDIR"
assert_rc 0 "$RC" "spawn in a linked worktree exits 0"
WC_UUID="$(banner_uuid "$OUT")"
assert_equals "$(field "$WC_UUID" group)" "myrepo" "group derives from the owning repo, not the worktree dir"
"$SMINOS" remove "myrepo/wtchild" >/dev/null

# cwd that does not exist is refused (exit 2) — never HOME-substituted.
run "$SMINOS" spawn nodir "X" --cwd "$TEST_ROOT/does-not-exist"
assert_rc 2 "$RC" "spawn with a nonexistent cwd exits 2"
assert_contains "$OUT" "cwd does not exist" "the missing cwd is named"

# ---- 11b) exit-gate round 2 --------------------------------------------------
echo "exit-gate round 2:"

# Integration shape: spawn → retire → spawn (same alias). The second banner's
# bracket uuid is the record filename; attempts and history track the occupants.
run "$SMINOS" spawn resp "R-1" --role reviewer
RESP="$(seat_id_of resp)"
assert_equals "$(banner_uuid "$OUT")" "$RESP" "a new seat's banner bracket is its record filename"
RESP_FIRST="$(field "$RESP" current)"
# The pipeline stamps a failed occupant (retired_from + a note) before retiring
# it, and retire then writes status=retired over the failure — so the stamp and
# its note are the only surviving evidence that this occupant failed. History
# must carry both, or the outage streak forgets every retired failure.
"$SMINOS" meta set resp status error note "worker died mid-run" >/dev/null
"$SMINOS" meta set resp retired_from failure >/dev/null
run "$SMINOS" retire resp
assert_rc 0 "$RC" "retire exits 0"
run "$SMINOS" spawn resp "R-2"
assert_rc 0 "$RC" "re-spawning a retired seat exits 0"
assert_equals "$(banner_uuid "$OUT")" "$RESP" "the re-spawn banner's bracket uuid equals the record filename"
assert_equals "$(field "$RESP" attempts)" "2" "attempts == 2 after one re-spawn"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["history"][0]["current"])' "$SMINOS_HOME/$RESP.json")" "$RESP_FIRST" "history[0].current is the first session"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["history"][0].get("retired_from",""))' "$SMINOS_HOME/$RESP.json")" "failure" "history[0] carries the predecessor's retired_from stamp"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["history"][0].get("note",""))' "$SMINOS_HOME/$RESP.json")" "worker died mid-run" "history[0] carries the note explaining the failure"
assert_equals "$(field "$RESP" retired_from)" "" "the re-filled record itself drops the predecessor's stamp"
assert_equals "$(field "$RESP" role)" "reviewer" "re-spawn without --role keeps the role"
"$SMINOS" remove work/resp >/dev/null

# Re-fill of a retired legacy record clears its engine fields for the new
# Claude occupant; old scratch is historical and not deleted.
CXR_UUID="dddd4444-abab-4000-8000-0000000d4444"
mkdir -p "$TEST_ROOT/codexruns"
: > "$TEST_ROOT/codexruns/cxr.events.jsonl"; : > "$TEST_ROOT/codexruns/cxr.rc"
printf '{"uuid":"%s","name":"cxr","alias":"cxr","group":"work","status":"idle","current":"","engine":"codex","pid":"99999","event_log":"%s/codexruns/cxr.events.jsonl","cwd":"%s"}' \
  "$CXR_UUID" "$TEST_ROOT" "$WORK" > "$SMINOS_HOME/$CXR_UUID.json"
run "$SMINOS" spawn cxr "CLAUDE-NOW"
assert_rc 0 "$RC" "re-spawning a retired codex seat exits 0"
assert_equals "$(field "$CXR_UUID" engine)" "" "re-fill clears engine"
assert_equals "$(field "$CXR_UUID" pid)" "" "re-fill clears pid"
assert_equals "$(field "$CXR_UUID" event_log)" "" "re-fill clears event_log"
assert_file_exists "$TEST_ROOT/codexruns/cxr.rc" "re-fill leaves legacy scratch alone"
"$SMINOS" remove work/cxr >/dev/null

# A vanished cwd holds a resume (recorded, nothing started, exit 4) and a plain send, launching nothing.
run "$SMINOS" spawn nocwd "N"
"$SMINOS" meta set nocwd cwd "$TEST_ROOT/vanished" >/dev/null
nb=$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")
run "$SMINOS" resume nocwd "x"
assert_rc 4 "$RC" "resume with a vanished cwd records its message, starts nothing and exits 4 (T2's §6)"
assert_contains "$(printf '%s\n' "$OUT" | head -1)" "recorded and held: the session is stopped and is not woken: its directory is gone" "its first line saying it is recorded and held, and why (T2's §5)"
assert_contains "$OUT" "nothing was started: its directory is gone" "and that nothing was started"
run "$SMINOS" send nocwd "x"
assert_rc 0 "$RC" "a plain send to a seat whose cwd vanished is recorded and held (T2's §6)"
assert_contains "$OUT" "recorded and held: the session is stopped and is not woken: its directory is gone" "saying why (T2's §5)"
assert_equals "$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")" "$nb" "nothing is launched for a vanished cwd"
"$SMINOS" meta set nocwd cwd "$WORK" >/dev/null; "$SMINOS" remove work/nocwd >/dev/null

# Generation guard: a retire during a --wait watcher wins; the watcher writes
# neither status nor a reply over it.
( STUB_BG_STATE=working SMINOS_POLL_INTERVAL=0.1 DAEMON_TIMEOUT=20 "$SMINOS" spawn genseat "GEN" --wait > "$TEST_ROOT/gen.out" 2>&1; echo $? > "$TEST_ROOT/gen.rc" ) &
GENW=$!
# The retire must land once the spawn has written its record and let go of the
# seat's lifecycle lock, when its watcher waits: until then a retire is refused
# with the lock held (rc 4), and is simply tried again.
genseat_recorded() { [ -n "$(seat_id_of genseat)" ]; }
retire_genseat() { run "$SMINOS" retire genseat; [ "$RC" != 4 ]; }
wait_until genseat_recorded || echo "    (genseat was never recorded)"
wait_until retire_genseat || true
assert_rc 0 "$RC" "retire while a watcher waits exits 0"
# Read once the spawn has let go: until then its record may still be under its
# provisional id, renamed to the session's once the harness names it.
GEN="$(seat_id_of genseat)"
wait "$GENW" || true
assert_equals "$(field "$GEN" status)" "retired" "the watcher's finalize does not overwrite a retire"
assert_file_absent "$SMINOS_HOME/$GEN.reply.txt" "no reply file is written over a retired seat"
"$SMINOS" remove work/genseat >/dev/null

# resume: a refused or ineffective `claude stop` aborts before any launch.
STUB_BG_STATE=working run "$SMINOS" spawn stopper "S"
nb=$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")
STUB_STOP_FAIL=1 run "$SMINOS" resume stopper "x"
assert_rc 1 "$RC" "a refused claude stop aborts the resume"
assert_contains "$OUT" "claude stop" "the stop failure is surfaced"
STUB_STOP_NOOP=1 SMINOS_STOP_TIMEOUT=0.3 run "$SMINOS" resume stopper "x"
assert_rc 1 "$RC" "a turn still running after the stop deadline aborts the resume"
assert_contains "$OUT" "still running" "the still-running turn is reported"
assert_equals "$(grep -c -- '--bg' "$STUB_STATE/log/calls.log")" "$nb" "no resume is launched over a running turn"
"$SMINOS" remove work/stopper >/dev/null

# send respects the lifecycle lock.
python3 - "$(lock_file work/plainworker)" <<'PY' &
import fcntl, os, sys, time
os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)
f = open(sys.argv[1], "a+")
fcntl.flock(f, fcntl.LOCK_EX)
time.sleep(3)
PY
HOLDER=$!
sleep 0.4
run "$SMINOS" send plainworker "x"
assert_rc 4 "$RC" "send while the seat's lifecycle lock is held is refused"
kill "$HOLDER" 2>/dev/null || true; wait "$HOLDER" 2>/dev/null || true

# Peer liveness needs a listener: a socket FILE with nobody behind it is dead.
DEAD_UUID="ffff5555-abab-4000-8000-0000000f5555"
"$SMINOS" seat add grp deadsock --session "$DEAD_UUID" >/dev/null
: > "$TEST_ROOT/dead.sock"
printf '{"pid":%s,"sessionId":"%s","name":"deadsock","kind":"bg","status":"idle","procStart":"Mon Jan  1 00:00:00 2001","messagingSocketPath":"%s/dead.sock"}\n' \
  "$$" "$DEAD_UUID" "$TEST_ROOT" > "$HOME/.claude/sessions/deadsock.json"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$DEAD_UUID.jsonl"   # a conversation to wake
run "$SMINOS" fill grp/deadsock "REFILL" --resume
assert_rc 0 "$RC" "a record of another process whose socket file has no listener is not live — resume proceeds"
rm -f "$HOME/.claude/sessions/deadsock.json" "$HOME/.claude/projects/fake-proj/$DEAD_UUID.jsonl"
"$SMINOS" remove grp/deadsock >/dev/null

# seat add --session records the harness row's short, and clears it when the row is gone.
SA_UUID="abcd6666-abab-4000-8000-000000ab6666"
{ echo "short=sa000001"; echo "uuid=$SA_UUID"; echo "name=sadd"; echo "kind=interactive"; echo "state="; echo "status=idle"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/sa000001"
"$SMINOS" seat add grp sadd --session "$SA_UUID" >/dev/null
assert_equals "$(field "$SA_UUID" short)" "sa000001" "seat add --session records the current short from the harness"
rm -f "$STUB_STATE/agents/sa000001"
"$SMINOS" seat add grp sadd --session "$SA_UUID" >/dev/null
assert_equals "$(field "$SA_UUID" short)" "" "seat add --session clears a short the harness no longer shows"
"$SMINOS" remove grp/sadd >/dev/null

# One liveness probe both classifies a send and routes it. A second probe could
# disagree with the first (the session came up, or went away, in between) and
# route a live seat to a resume, which stops and relaunches its turn. The push
# reads it once more, at its last hop, only to bind the frame to the process
# that runs the session (sminos.bound_peer): it never reroutes, and one that
# finds it gone is a socket that vanished before the write (below).
PROBE_UUID="0f0f1212-abab-4000-8000-0000000f1212"
"$SMINOS" seat add grp probed --session "$PROBE_UUID" >/dev/null
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$PROBE_UUID.jsonl"
PROBE_OUT="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" "$PROBE_UUID" "$SOCK" <<'PY'
import contextlib, io, sys
sys.path.insert(0, sys.argv[1])
import sminos
sid, sock = sys.argv[2], sys.argv[3]
live = {"pid": 1, "sessionId": sid, "status": "idle", "messagingSocketPath": sock}
out = []
for first_live in (True, False):
    probes, actions = [], []
    def probe(cur, first_live=first_live):
        probes.append(cur)
        return live if first_live or len(probes) > 1 else None   # dead-first: up only after the route
    sminos.peer_for_session = probe
    sminos.send_frame = lambda path, text, sender="": actions.append("socket")
    # The wake, answering that its process does not answer yet: the send then stops there, nothing pushed.
    sminos.resume_session = lambda *a, **k: (actions.append("resume"), sminos.WakeResult(False, "starting"))[1]
    sminos.harness_row = lambda s: None
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            sminos.send_to_seat(sminos.resolve_seat("grp/probed"), "frame", "abcd1234", False)
        except SystemExit:
            pass
    out.append("%s:%d:%s" % ("live-first" if first_live else "dead-first", len(probes), ",".join(actions)))
print(" ".join(out))
PY
)"
assert_equals "$PROBE_OUT" "live-first:2:socket dead-first:1:resume" "a send routes on its one probe; the push binds it once more"
rm -f "$HOME/.claude/projects/fake-proj/$PROBE_UUID.jsonl"; "$SMINOS" remove grp/probed >/dev/null

# A session's transcript sits directly in a project dir; the newest copy wins
# when a moved repository left one under two dirs, and a file nested deeper
# (where subagent transcripts live) is not a session transcript.
TP_UUID="0f0f3434-abab-4000-8000-0000000f3434"
mkdir -p "$HOME/.claude/projects/old-dir" "$HOME/.claude/projects/new-dir" "$HOME/.claude/projects/deep/x/subagents"
: > "$HOME/.claude/projects/old-dir/$TP_UUID.jsonl"; : > "$HOME/.claude/projects/new-dir/$TP_UUID.jsonl"
python3 -c 'import os, sys, time; t = time.time(); os.utime(sys.argv[1], (t - 60, t - 60))' "$HOME/.claude/projects/old-dir/$TP_UUID.jsonl"
: > "$HOME/.claude/projects/deep/x/subagents/0f0f5656-abab-4000-8000-0000000f5656.jsonl"
TP_OUT="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" "$TP_UUID" <<'PY'
import os, sys
sys.path.insert(0, sys.argv[1])
import sminos
print(os.path.basename(os.path.dirname(sminos.transcript_path(sys.argv[2]))),
      repr(sminos.transcript_path("0f0f5656-abab-4000-8000-0000000f5656")))
PY
)"
assert_equals "$TP_OUT" "new-dir ''" "transcript_path finds the newest one-level copy and nothing nested"
rm -rf "$HOME/.claude/projects/old-dir" "$HOME/.claude/projects/new-dir" "$HOME/.claude/projects/deep"

# Socket delivery that fails BEFORE the frame is written falls through to a
# resume; a failure AFTER the frame is written is 'uncertain' and never resumes.
cat > "$TEST_ROOT/oneshot.py" <<'PY'
import os, socket, sys
path = sys.argv[1]
try:
    os.unlink(path)
except FileNotFoundError:
    pass
srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
srv.bind(path); srv.listen(1)
c, _ = srv.accept()          # the liveness probe
os.unlink(path)              # nobody can connect after this
c.close(); srv.close()
PY
OS_UUID="0a0a7777-abab-4000-8000-0000000a7777"
"$SMINOS" seat add grp oneshot --session "$OS_UUID" >/dev/null
python3 "$TEST_ROOT/oneshot.py" "$TEST_ROOT/oneshot.sock" & OS_PID=$!; disown "$OS_PID"
for _ in $(seq 1 50); do [ -S "$TEST_ROOT/oneshot.sock" ] && break; sleep 0.05; done
printf '{"pid":%s,"sessionId":"%s","name":"oneshot","kind":"bg","status":"idle","messagingSocketPath":"%s/oneshot.sock"}\n' \
  "$OS_PID" "$OS_UUID" "$TEST_ROOT" > "$HOME/.claude/sessions/oneshot.json"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$OS_UUID.jsonl"   # a conversation to wake
run "$SMINOS" send grp/oneshot "HELLO"
assert_rc 0 "$RC" "a socket that vanishes before the frame is written falls through to a wake (exit 0)"
assert_contains "$OUT" "failed before the frame was written" "the pre-write failure is explained"
assert_contains "$OUT" "sent to grp/oneshot (woken)" "the send completed after a wake"
rm -f "$HOME/.claude/sessions/oneshot.json"; "$SMINOS" remove grp/oneshot >/dev/null
AFTER_PHASE="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sminos
class Fake:
    def settimeout(self, t): pass
    def connect(self, p): pass
    def sendall(self, b): pass
    def shutdown(self, how): raise OSError("reset after write")
    def recv(self, n): return b""
    def close(self): pass
sminos.socket.socket = lambda *a, **k: Fake()
try:
    sminos.send_frame("/nowhere", "t")
    print("none")
except sminos.SendFailed as e:
    print(e.phase)
PY
)"
assert_equals "$AFTER_PHASE" "after" "a close-out failure after the frame was written is the 'after' phase"

# Round 3: sender identity derives from CLAUDE_CODE_SESSION_ID when present.
# (The socket server was restarted above; re-point the orchestrator's peer
# record at its current pid so the seat is live again.)
rm -f "$HOME/.claude/sessions/"*.json
printf '{"pid":%s,"sessionId":"%s","name":"my session","kind":"interactive","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$ORCH_UUID" "$WORK" "$SOCK" > "$HOME/.claude/sessions/$SOCK_PID.json"
run "$SMINOS" send orchestrator "from a terminal"
assert_rc 0 "$RC" "send without a session id in the environment exits 0"
sleep 0.2
assert_contains "$(tail -c 400 "$RECEIVED")" '[sminos message from human id=' "no session id in the environment → human"
ID_UUID="0b0b8888-abab-4000-8000-0000000b8888"
"$SMINOS" seat add grp me-agent --session "$ID_UUID" >/dev/null
CLAUDE_CODE_SESSION_ID="$ID_UUID" run "$SMINOS" send orchestrator "from an agent"
assert_rc 0 "$RC" "send from a registered agent session exits 0"
sleep 0.2
assert_contains "$(tail -c 400 "$RECEIVED")" '[sminos message from me-agent id=' "an agent's default --from is its seat alias"
CLAUDE_CODE_SESSION_ID="$ID_UUID" run "$SMINOS" send orchestrator "impostor" --from human
assert_rc 4 "$RC" "--from human inside a Claude session is refused"
"$SMINOS" remove grp/me-agent >/dev/null
run "$SMINOS" spawn me-agent "NON-FAMILY-IDENTITY"  # no explicit group, no preamble
PLAIN_ME="$(banner_uuid "$OUT")"
CLAUDE_CODE_SESSION_ID="$PLAIN_ME" run "$SMINOS" send orchestrator "from a pipeline root"
assert_rc 0 "$RC" "a non-family seat still sends to an unrelated seat"
sleep 0.2
assert_contains "$(tail -c 400 "$RECEIVED")" '[sminos message from me-agent id=' "a non-family seat still derives sender alias"
"$SMINOS" remove work/me-agent >/dev/null

# A harness failure is never read as an empty fleet.
STUB_BG_STATE=working run "$SMINOS" spawn unk "U"
STUB_AGENTS_FAIL=1 run "$SMINOS" sync unk
assert_equals "$OUT" "live" "sync claims nothing (live) when the harness fails"
assert_equals "$(field "$(seat_id_of unk)" status)" "working" "a harness failure never finalizes a seat"
"$SMINOS" remove work/unk >/dev/null

# A previous occupant that still answers blocks a fresh re-fill.
PO_UUID="0c0c9999-abab-4000-8000-0000000c9999"
"$SMINOS" seat add work prevocc --session "$PO_UUID" >/dev/null
"$SMINOS" meta set prevocc status retired >/dev/null
printf '{"pid":%s,"sessionId":"%s","name":"prevocc","kind":"bg","status":"idle","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$PO_UUID" "$SOCK" > "$HOME/.claude/sessions/prevocc.json"
run "$SMINOS" spawn prevocc "again"
assert_rc 4 "$RC" "re-spawn is refused while the previous occupant still answers"
assert_contains "$OUT" "previous occupant" "the live previous occupant is named"
assert_contains "$OUT" "still answers — stop it first" "the hint says to stop it"
assert_not_contains "$OUT" "sminos resume" "and not resume, which refuses a retired seat (T1's M4)"
assert_not_contains "$OUT" "sminos send" "and not send, which refuses a retired seat"
run "$SMINOS" fill work/prevocc "again"
assert_rc 4 "$RC" "fresh fill is refused while the previous occupant still answers"
assert_contains "$OUT" "still answers — stop it first" "fill's hint says to stop it"
assert_not_contains "$OUT" "sminos resume" "and not resume"
assert_not_contains "$OUT" "sminos send" "and not send"
rm -f "$HOME/.claude/sessions/prevocc.json"; "$SMINOS" remove work/prevocc >/dev/null

# Repointing a seat whose occupant is STILL LIVE would leave that process
# running with nothing in the fleet naming it: refused, and the record is left
# exactly as it was.
RPT_UUID="0e0ebbbb-abab-4000-8000-0000000ebbbb"
"$SMINOS" seat add grp pinned --session "$RPT_UUID" >/dev/null
# The live session answers to the harness name it already had (a `seat add
# --session` seat was never named by sminos) — only the record ties the
# process to the fleet.
printf '{"pid":%s,"sessionId":"%s","name":"a name sminos never chose","kind":"interactive","status":"idle","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$RPT_UUID" "$SOCK" > "$HOME/.claude/sessions/pinned.json"
run "$SMINOS" seat add grp pinned --session "0e0ecccc-abab-4000-8000-0000000ecccc"
assert_rc 4 "$RC" "re-pointing a seat whose session is still live is refused"
assert_contains "$OUT" "still holds a live session" "the refusal names the live session"
assert_not_contains "$OUT" "addr" "the refusal names no addr"
assert_equals "$(printf '%s' "$OUT" | grep -c .)" "1" "the refusal is one stderr line"
assert_equals "$(field "$RPT_UUID" current)" "$RPT_UUID" "the refused re-point left the session untouched"
run "$SMINOS" seat add grp pinned --role keeper
assert_rc 0 "$RC" "a seat add that re-points nothing succeeds while the occupant is live"
run "$SMINOS" list work --json
assert_contains "$OUT" '"alias": "pinned"' "a joined session lists under its alias"
assert_not_contains "$OUT" "a name sminos never chose" "never under the harness name it kept"
run "$SMINOS" list work
assert_contains "$OUT" "pinned" "the joined seat's row reads its alias"
assert_contains "$(printf '%s\n' "$OUT" | grep pinned)" "idle" "with its session's live word"
rm -f "$HOME/.claude/sessions/pinned.json"
run "$SMINOS" seat add grp pinned --session "0e0ecccc-abab-4000-8000-0000000ecccc"
assert_rc 0 "$RC" "once the occupant is gone the same re-point succeeds"
assert_equals "$(field "$RPT_UUID" current)" "0e0ecccc-abab-4000-8000-0000000ecccc" "and the new session is recorded"
"$SMINOS" remove grp/pinned >/dev/null

# harness_row prefers a RUNNING row for the session over the recorded short
# (attach reads it for the short id to attach to).
HR_UUID="0d0daaaa-abab-4000-8000-0000000daaaa"
"$SMINOS" seat add grp revived --session "$HR_UUID" >/dev/null
"$SMINOS" meta set revived short hr000001 >/dev/null
{ echo "short=hr000001"; echo "uuid=$HR_UUID"; echo "name=revived"; echo "state=stopped"; echo "status="; echo "cwd=$WORK"; } > "$STUB_STATE/agents/hr000001"
{ echo "short=hr000002"; echo "uuid=$HR_UUID"; echo "name=revived"; echo "state=working"; echo "status=busy"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/hr000002"
run "$SMINOS" attach grp/revived
assert_equals "$OUT" "claude attach hr000002" "an out-of-band revival's running row wins over the stale recorded short"
rm -f "$STUB_STATE/agents/hr000001" "$STUB_STATE/agents/hr000002"; "$SMINOS" remove grp/revived >/dev/null

# peer liveness: a recycled pid (procStart differs from the live process) is dead.
RP_UUID="0e0ebbbb-abab-4000-8000-0000000ebbbb"
printf '{"pid":%s,"sessionId":"%s","name":"recycled","kind":"bg","status":"idle","procStart":"Mon Jan  1 00:00:00 1990","messagingSocketPath":"%s"}\n' \
  "$$" "$RP_UUID" "$SOCK" > "$HOME/.claude/sessions/recycled.json"
run "$SMINOS" send recycled "R"
assert_rc 4 "$RC" "a peer record whose procStart does not match the live pid is not a live session to send to"
LSTART="$(LC_ALL=C ps -o lstart= -p $$ | sed 's/  */ /g;s/^ //;s/ $//')"
printf '{"pid":%s,"sessionId":"%s","name":"recycled","kind":"bg","status":"idle","procStart":"%s","messagingSocketPath":"%s"}\n' \
  "$$" "$RP_UUID" "$LSTART" "$SOCK" > "$HOME/.claude/sessions/recycled.json"
run "$SMINOS" send recycled "R"
assert_rc 0 "$RC" "a peer record whose procStart matches the live pid is live"
assert_contains "$OUT" "sent to session recycled" "and the raw-name send reaches it"
rm -f "$HOME/.claude/sessions/recycled.json"

# status / meta set never resurrect a removed seat (unit level).
RES_OUT="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" <<'PY'
import os, sys
sys.path.insert(0, sys.argv[1])
import sminos
sid = "0f0fcccc-abab-4000-8000-0000000fcccc"
w = sminos.meta_set(sid, {"now": "x"}, bump=False, create=False)
print("wrote" if w else "refused", "exists" if os.path.exists(sminos.meta_path(sid)) else "absent")
PY
)"
assert_equals "$RES_OUT" "refused absent" "a create=False write on a missing record writes nothing and creates nothing"

# send to a raw harness name: a SendFailed before the write is 'not live' (exit
# 4); after the write it is 'uncertain' (exit 1). Driven at unit level — the
# failure is injected into send_frame, so no timing race decides the outcome.
printf '{"pid":%s,"sessionId":"1a1adddd-abab-4000-8000-0000001adddd","name":"rawname","kind":"interactive","status":"idle","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$SOCK" > "$HOME/.claude/sessions/rawname.json"
RAW_OUT="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" 2>"$TEST_ROOT/raw-codes.err" <<'PY'
import argparse, sys
sys.path.insert(0, sys.argv[1])
import sminos
codes = []
for phase in ("before", "after"):
    def boom(path, text, sender="", phase=phase):
        raise sminos.SendFailed(phase, OSError("injected"))
    sminos.send_frame = boom
    try:
        sminos.cmd_send(argparse.Namespace(target="rawname", msg="x", frm="", wait=False, session=None))
        codes.append("0")
    except SystemExit as e:
        codes.append(str(e.code))
print(" ".join(codes))
PY
)"
RAW_CODES="$(printf '%s\n' "$RAW_OUT" | grep -v '^id: ')"
assert_equals "$RAW_CODES" "4 1" "raw-name send: failure before the write exits 4, after the write exits 1"
assert_equals "$(printf '%s\n' "$RAW_OUT" | grep -c '^id: [0-9a-f]\{8\}$')" "1" "raw-name send: the written frame's id said, the unwritten one's not"
assert_contains "$(cat "$TEST_ROOT/raw-codes.err")" "session 'rawname' went away mid-send (injected) — not live" "the failure before the write says the session is not live"
assert_contains "$(cat "$TEST_ROOT/raw-codes.err")" "delivery to session 'rawname' is UNCERTAIN" "the failure after the write says delivery is uncertain"
rm -f "$HOME/.claude/sessions/rawname.json"

# retire hint for a legacy codex record.
CXH_UUID="1b1beeee-abab-4000-8000-0000001beeee"
printf '{"uuid":"%s","name":"cxh","alias":"cxh","group":"grp","status":"idle","current":"%s","engine":"codex","pid":"99999"}' "$CXH_UUID" "$CXH_UUID" > "$SMINOS_HOME/$CXH_UUID.json"
run "$SMINOS" retire grp/cxh
assert_contains "$OUT" "no resume path; remove with: sminos remove grp/cxh" "retire of a codex record hints at remove, not fill --resume"
"$SMINOS" remove grp/cxh >/dev/null

# Aside merge: a colliding board is appended with renumbered ids; any other
# collision is left in place and warned about on every run.
AM="$TEST_ROOT/asidehome"
mkdir -p "$AM/.claude/sminos/groups/g1" "$AM/.claude/sminos.v2-20260101T000000Z/groups/g1" "$AM/.claude/sminos.v2-20260101T000000Z/groups/g1/nodes"
printf '{"id":1,"ts":"t","from":"human","title":"","cwd":"/","branch":"","text":"root one"}\n' > "$AM/.claude/sminos/groups/g1/board.jsonl"
printf '{"id":1,"ts":"t","from":"human","title":"","cwd":"/","branch":"","text":"aside one"}\n{"id":2,"ts":"t","from":"human","title":"","cwd":"/","branch":"","text":"aside two"}\n' > "$AM/.claude/sminos.v2-20260101T000000Z/groups/g1/board.jsonl"
printf 'root notes\n' > "$AM/.claude/sminos/groups/g1/notes.txt"   # a colliding non-board entry
printf 'aside notes\n' > "$AM/.claude/sminos.v2-20260101T000000Z/groups/g1/notes.txt"
rmdir "$AM/.claude/sminos.v2-20260101T000000Z/groups/g1/nodes"
run env -u SMINOS_HOME HOME="$AM" "$SMINOS" list
MERGED_BOARD="$AM/.claude/sminos/groups/g1/board.jsonl"
assert_equals "$(python3 -c 'import json,sys; print(len([json.loads(line) for line in open(sys.argv[1])]))' "$MERGED_BOARD")" "3" "aside board posts are appended to the root board"
assert_contains "$(cat "$MERGED_BOARD")" '"id": 3' "appended posts are renumbered after the root's last id"
assert_contains "$(cat "$MERGED_BOARD")" "aside two" "the aside's posts survive the merge"
assert_contains "$OUT" "unmerged aside entry left in place" "a non-board collision is warned about"
run env -u SMINOS_HOME HOME="$AM" "$SMINOS" list
assert_contains "$OUT" "unmerged aside entry left in place" "the warning repeats on every run until resolved"

# lib.sh creates the root 0700 and tightens a wide one.
LIBROOT="$TEST_ROOT/libroot"
( SMINOS_HOME="$LIBROOT" bash -c "source '$PLUGIN_ROOT/skills/sminos/scripts/lib.sh'" )
assert_equals "$(mode_of "$LIBROOT")" "0700" "lib.sh creates the registry root 0700"
chmod 755 "$LIBROOT"
( SMINOS_HOME="$LIBROOT" bash -c "source '$PLUGIN_ROOT/skills/sminos/scripts/lib.sh'" )
assert_equals "$(mode_of "$LIBROOT")" "0700" "lib.sh tightens a wide root to 0700"

# ---- 12) remove --------------------------------------------------------------
echo "remove:"
run "$SMINOS" remove grp/scribe
assert_rc 0 "$RC" "remove exits 0"
run "$SMINOS" list work --all
assert_not_contains "$OUT" "scribe" "removed seat is gone"

# ---- 12b) the state word: one word per seat, from the session record ---------
# A live seat's word comes from ~/.claude/sessions/<pid>.json plus one socket
# connect; only a seat with no live peer asks `claude agents` (stopped when it
# lists the session or cannot be asked, else gone). Each case constructs a seat
# record, (where live) a peer record on the suite's socket server, whose pid is
# alive, and (where listed) a harness row.
echo "state word:"
ST_BUSY=5a5a0001-0000-4000-8000-00000000a001
ST_SHELL=5a5a0002-0000-4000-8000-00000000a002
ST_BARE=5a5a0003-0000-4000-8000-00000000a003
ST_IDLE=5a5a0004-0000-4000-8000-00000000a004
ST_WAIT=5a5a0005-0000-4000-8000-00000000a005
ST_STOP=5a5a0006-0000-4000-8000-00000000a006
ST_RET=5a5a0007-0000-4000-8000-00000000a007
ST_LONG=5a5a0008-0000-4000-8000-00000000a008
ST_GONE=5a5a000a-0000-4000-8000-00000000a00a
st_peer() { # session-id alias extra-json [pid]
  printf '{"pid":%s,"sessionId":"%s","name":"%s","kind":"background"%s,"messagingSocketPath":"%s"}\n' \
    "${4:-$SOCK_PID}" "$1" "$2" "$3" "$SOCK" > "$HOME/.claude/sessions/st-$2.json"
}
( exit 0 ) & DEAD_PID=$!
wait "$DEAD_PID" || true
st_peer "$ST_BUSY" s-busy ',"status":"busy"'
st_peer "$ST_SHELL" s-shell ',"status":"shell"'
st_peer "$ST_BARE" s-bare ''
st_peer "$ST_IDLE" s-idle ',"status":"idle"'
st_peer "$ST_WAIT" s-wait ',"status":"waiting","waitingFor":"permission to run rm"'
st_peer "$ST_STOP" s-stop ',"status":"busy"' "$DEAD_PID"   # a dead pid whose socket FILE still answers
st_peer "$ST_RET" s-ret ',"status":"idle"'                  # retired wins over a session that answers
st_peer "$ST_LONG" lone-seat-with-a-long-name-past-24 ',"status":"busy"'
# Each fixture lives in a directory of its own, so it is a project of its own
# (a directory in no repository names its seats' project): st, st2, st4.
mkdir -p "$TEST_ROOT/st" "$TEST_ROOT/st2" "$TEST_ROOT/st4"
cd "$TEST_ROOT/st"
"$SMINOS" seat add st s-busy --session "$ST_BUSY" >/dev/null
"$SMINOS" seat add st s-shell --session "$ST_SHELL" >/dev/null
"$SMINOS" seat add st s-bare --session "$ST_BARE" >/dev/null
"$SMINOS" seat add st s-idle --role scout --session "$ST_IDLE" >/dev/null
"$SMINOS" seat add st s-wait --session "$ST_WAIT" >/dev/null
"$SMINOS" seat add st s-stop --session "$ST_STOP" >/dev/null
# s-stop's transcript is on this machine and the harness does not list it;
# s-gone's session is listed by the harness but has no transcript here. The
# transcript decides: it is what a `claude --bg --resume` needs.
mkdir -p "$HOME/.claude/projects/fake-proj"
printf '{"type":"user","message":{"role":"user","content":"start"}}\n' > "$HOME/.claude/projects/fake-proj/$ST_STOP.jsonl"
{ echo "short=5a5a000a"; echo "uuid=$ST_GONE"; echo "name=s-gone"; echo "state=stopped"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/5a5a000a"
"$SMINOS" seat add st s-gone --session "$ST_GONE" >/dev/null
"$SMINOS" seat add st s-ret --session "$ST_RET" >/dev/null
"$SMINOS" meta set st/s-ret status retired >/dev/null
"$SMINOS" seat add st s-vac >/dev/null
# The recorded status never speaks for the word: a `working` record whose
# session is idle reads idle.
"$SMINOS" meta set st/s-idle status working >/dev/null
st_state() { # alias → the state key of its list --json row
  "$SMINOS" list st --json | python3 -c 'import json, sys
print(next(d["state"] for d in json.load(sys.stdin) if d["alias"] == sys.argv[1]))' "$1"
}
assert_equals "$(st_state s-busy)" "busy" "a live peer whose status is busy reads busy"
assert_equals "$(st_state s-shell)" "busy" "a live peer whose status is shell reads busy"
assert_equals "$(st_state s-bare)" "busy" "a live peer with no status reads busy"
assert_equals "$(st_state s-idle)" "idle" "a live peer whose status is idle reads idle (the recorded working says nothing)"
assert_equals "$(st_state s-wait)" "waiting" "a live peer whose status is waiting reads waiting"
assert_equals "$(st_state s-stop)" "stopped" "a dead pid with a socket file, its transcript here and no harness row, reads stopped"
assert_equals "$(st_state s-gone)" "gone" "a session id with no live peer and no transcript here reads gone, though the harness lists it"
assert_equals "$(STUB_AGENTS_FAIL=1 st_state s-gone)" "gone" "the harness is not asked: a failing listing changes no word"
assert_equals "$(st_state s-ret)" "retired" "a retired record reads retired even while its session answers"
assert_equals "$(st_state s-vac)" "vacant" "a seat with no current session reads vacant"
run "$SMINOS" list st --json
assert_rc 0 "$RC" "list --json exits 0"
assert_equals "$(printf '%s' "$OUT" | python3 -c 'import json, sys
rows = json.load(sys.stdin)
print(len(rows) == 9 and all("state" in d and "live" not in d and "addr" not in d and "addr" not in d["seat"] and
                             all(k in d for k in ("session", "short", "status", "seat", "project")) for d in rows))')" \
  "True" "list --json rows carry state and the ids, never live or addr"
# A record written before the one name keeps its stale addr (and a name that
# held it) on disk; nothing reads either, so neither surfaces.
ST_OLD=5a5a0009-0000-4000-8000-00000000a009
printf '{"uuid":"%s","alias":"s-old","name":"old harness name","addr":"old harness name","group":"st3","status":"retired","current":""}' \
  "$ST_OLD" > "$SMINOS_HOME/$ST_OLD.json"
run "$SMINOS" list st3 --json
assert_not_contains "$OUT" "old harness name" "a stale addr or name on disk never reaches list --json"
assert_contains "$OUT" '"name": "s-old"' "the record's name reads as its alias"
"$SMINOS" remove st3/s-old >/dev/null
"$SMINOS" meta set st/s-busy now "parsing the schema" >/dev/null
(cd "$TEST_ROOT/st2" && "$SMINOS" seat add st2 lone-seat-with-a-long-name-past-24 --session "$ST_LONG" >/dev/null)
(cd "$TEST_ROOT/st2" && "$SMINOS" seat add st2 z --role reviewer >/dev/null)
run "$SMINOS" list st
assert_rc 0 "$RC" "list of a project exits 0"
st_rows() { # label word rest ... → rows as list prints them (`alias [short]` padded to 18, kind seat, word to 7, machine)
  while [ $# -gt 0 ]; do printf '  %-18s  seat  %-7s  @testhost  %s\n' "$1" "$2" "$3"; shift 3; done | sed 's/ *$//'
}
# Members newest join first (the seats joined in the order they were added),
# then the seats no member stands for: `alias [short]`, kind, word, machine,
# then the in-charge line and `· now:` the status. Stopped, retired and gone fold into
# a tail line, as chart and tui do; --all shows them in place; --json keeps them.
EXPECTED_ST_ALL="$(printf 'st\n'; st_rows 's-ret [5a5a0007]' retired '' 's-gone [5a5a000a]' gone '' \
  's-stop [5a5a0006]' stopped '' 's-wait [5a5a0005]' waiting '' 's-idle [5a5a0004]' idle '' 's-bare [5a5a0003]' busy '' \
  's-shell [5a5a0002]' busy '' 's-busy [5a5a0001]' busy '· now: parsing the schema' s-vac vacant '')"
EXPECTED_ST="$(printf 'st\n'; st_rows 's-wait [5a5a0005]' waiting '' \
  's-idle [5a5a0004]' idle '' 's-bare [5a5a0003]' busy '' 's-shell [5a5a0002]' busy '' \
  's-busy [5a5a0001]' busy '· now: parsing the schema' s-vac vacant ''
  printf '+3 hidden (stopped, retired, gone) — sminos list --stopped shows stopped; --all shows all')"
assert_equals "$OUT" "$EXPECTED_ST" "list is the project heading, then alias [short], kind, state word, machine and the member's lines — no header or recorded status; stopped, retired and gone fold into the tail"
run "$SMINOS" list st --all
assert_equals "$OUT" "$EXPECTED_ST_ALL" "--all shows the stopped, retired and gone rows in place and prints no tail"
run "$SMINOS" list st --stopped
assert_contains "$OUT" "s-stop [5a5a0006]" "--stopped adds the stopped row"
assert_not_contains "$OUT" "s-ret" "--stopped still folds retired"
assert_not_contains "$OUT" "s-gone" "--stopped still folds gone"
assert_contains "$OUT" "+2 hidden (retired, gone) — sminos list --all" "--stopped hints at the remaining fold"
run "$SMINOS" list --json st
assert_contains "$OUT" '"state": "stopped"' "--json keeps a stopped row"
assert_contains "$OUT" '"state": "retired"' "--json keeps a retired row"
assert_contains "$OUT" '"state": "gone"' "--json keeps a gone row"
(cd "$TEST_ROOT/st4" && "$SMINOS" seat add st4 ghost --session 0e0e0e0e-0e0e-4000-8000-0e0e0e0e0e0e >/dev/null)
run "$SMINOS" list st4
assert_equals "$OUT" "$(printf '(no members in st4)\n+1 hidden (stopped, retired, gone) — sminos list --stopped shows stopped; --all shows all')" "a project of only folded members says so, naming the project it read, then the count on its own line"
"$SMINOS" remove st4/ghost >/dev/null
run "$SMINOS" list --all
# From a directory of no project: every project, flat, each row with its project.
assert_contains "$OUT" "  lone-seat-with-a-long-name-past-24 [5a5a0008]  seat  busy     @testhost  st2" \
  "from no project, list is every project, flat with the project column; a label is never cut"
assert_contains "$OUT" "  $(printf '%-36s' z)  seat  vacant   @testhost  st2" "and pads to at most 36 cells"
assert_not_contains "$(printf '%s\n' "$OUT" | grep -x 'st2' || true)" "st2" "with no project heading"
assert_not_contains "$OUT" "ALIAS" "list prints no header line"
run "$SMINOS" list st --state busy
assert_equals "$(printf '%s\n' "$OUT" | sed 1d | awk '{print $1}' | tr '\n' ' ')" "s-bare s-shell s-busy " "--state keeps only the rows with that word"
run "$SMINOS" list st --state stopped
assert_equals "$OUT" "$(printf 'st\n  s-stop [5a5a0006]  seat  stopped  @testhost')" "--state stopped selects the stopped row"
run "$SMINOS" list st --state gone
assert_equals "$OUT" "$(printf 'st\n  s-gone [5a5a000a]  seat  gone  @testhost')" "--state gone keeps only the gone rows"
run "$SMINOS" list st --state blocked
assert_rc 2 "$RC" "--state accepts only the seven words"
run "$SMINOS" list st --status retired
assert_rc 2 "$RC" "--status is gone, not aliased"
run "$SMINOS" list nosuchproject
assert_rc 4 "$RC" "list of a project not known here exits 4"
assert_equals "$OUT" "sminos: no project 'nosuchproject' is known on this machine" "and says so"
# The word never asks the harness listing: list runs no `claude agents`, even
# for a group whose seats have no live peer.
: > "$STUB_STATE/log/calls.log"
"$SMINOS" list st --json >/dev/null
"$SMINOS" list st >/dev/null
assert_equals "$(grep -c '^agents' "$STUB_STATE/log/calls.log" || true)" "0" "list runs no claude agents, even for seats with no live peer"
STUB_AGENTS_FAIL=1 run "$SMINOS" list st --all
assert_rc 0 "$RC" "list is unaffected by a failing harness"
assert_contains "$OUT" "s-idle [5a5a0004]   seat  idle" "and still reads the live word"
assert_contains "$OUT" "s-gone [5a5a000a]   seat  gone" "and a gone member stays gone"
# The chart's hide rule is the word: stopped, retired or gone.
run "$SMINOS" chart st --width 200
assert_not_contains "$OUT" "s-stop" "a stopped seat is hidden by default"
assert_contains "$OUT" "◐ waiting" "a waiting seat is charted with the half glyph"
assert_not_contains "$OUT" "s-ret" "a retired seat is hidden by default"
assert_not_contains "$OUT" "s-gone" "a gone seat is hidden by default"
assert_contains "$OUT" "9 members · 5 live · 3 hidden" "live counts busy, idle and waiting; hidden counts stopped, retired and gone"
STUB_AGENTS_FAIL=1 run "$SMINOS" chart st --width 200
assert_not_contains "$OUT" "s-gone" "a failing harness listing does not bring a gone seat back onto the chart"
run "$SMINOS" chart st --stopped --width 200
assert_contains "$OUT" "■ stopped" "--stopped charts a stopped seat with its glyph"
assert_not_contains "$OUT" "s-gone" "--stopped still folds gone in the chart"
assert_not_contains "$OUT" "s-ret" "--stopped still folds retired in the chart"
run "$SMINOS" chart st --all --width 200
assert_contains "$OUT" "⊘ retired" "--all shows the retired seat with its glyph"
assert_contains "$OUT" "✕ gone" "--all shows the gone seat with its glyph"
VIEWS="$(cat <<<"$OUT")
$("$SMINOS" list st)
$("$SMINOS" tui st --headless --all --width 140 --height 40)"
for w in blocked unknown working "done" error failed; do
  assert_not_contains "$VIEWS" " $w" "no view draws the retired word '$w'"
done
run "$SMINOS" tui st --headless --width 140 --height 40 --keys "a,!focus:st/s-stop,s"
assert_contains "$OUT" "send → st/s-stop ▏" "s on a stopped seat opens the send line (the send resumes it)"
nb=$(grep -c -- '--bg' "$STUB_STATE/log/calls.log" || true)
run "$SMINOS" send st/s-gone "hi"
assert_rc 0 "$RC" "a plain send to a gone seat is recorded and held (T2's §6)"
assert_contains "$OUT" "for s-gone: recorded and held: the session is stopped and is not woken: no conversation of it is on that machine" "one line saying why (T2's §5)"
assert_equals "$(held_debt "$ST_GONE")" "True 0" "owed, marked for its thread, no attempt counted"
assert_equals "$(grep -c -- '--bg' "$STUB_STATE/log/calls.log" || true)" "$nb" "and nothing launched for it"
run "$SMINOS" send st/s-ret "hi"
assert_rc 4 "$RC" "send to a retired seat is refused even while its session answers"
assert_contains "$OUT" "sminos fill st/s-ret" "pointing at fill"
nb=$(grep -c -- '^--bg --resume' "$STUB_STATE/log/calls.log" || true)
run "$SMINOS" tui st --headless --width 140 --height 40 --keys "a,!focus:st/s-stop,s,text:back to work,enter"
assert_contains "$OUT" "send s-stop back to work → rc=0 sent to st/s-stop" "the TUI's send to a stopped seat resumes it"
assert_equals "$(grep -c -- '^--bg --resume' "$STUB_STATE/log/calls.log" || true)" "$((nb + 1))" "through one --bg --resume"
assert_equals "$(grep -- '^--bg --resume' "$STUB_STATE/log/calls.log" | tail -1)" "--bg --resume $ST_STOP" "carrying no message"
assert_contains "$(cat "$STUB_STATE/wake/inputs/$ST_STOP" 2>/dev/null)" "back to work" "which is pushed to it once it runs"
run "$SMINOS" tui st --headless --all --width 140 --height 40 --keys "!focus:st/s-ret,s"
assert_not_contains "$OUT" "send → st/s-ret" "s on a retired seat opens no send line"
assert_contains "$OUT" "s-ret is retired" "and says why"
run "$SMINOS" tui st --headless --all --width 140 --height 40 --keys "!focus:st/s-gone,s"
assert_not_contains "$OUT" "send → st/s-gone" "s on a gone seat opens no send line"
assert_contains "$OUT" "s-gone is gone — no transcript for its session on this machine" "and says why"
assert_contains "$OUT" "sminos fill st/s-gone" "pointing at fill"
run "$SMINOS" reply st/s-idle
assert_contains "$OUT" "st/s-idle  [$ST_IDLE]  state=idle  turns=" "reply's summary line carries the state word, not the recorded status"
rm -f "$STUB_STATE/agents/5a5a000a" "$HOME/.claude/sessions/"st-*.json
for a in s-busy s-shell s-bare s-idle s-wait s-stop s-gone s-ret s-vac; do "$SMINOS" remove "st/$a" >/dev/null; done
"$SMINOS" remove st2/lone-seat-with-a-long-name-past-24 >/dev/null
"$SMINOS" remove st2/z >/dev/null
cd "$WORK"

# ---- 13) chart: the members as boxes ---------------------------------------------
# The `org` fixture below is shared with the tui tests that follow it: a project
# of its own (the directory org) whose members are lead (busy), scout (idle),
# scribe (busy), qa (waiting), a vacant intern, and a retired old-worker folded
# away. There is no tree: the members stand in one column, newest join first.
# Every state word comes from a peer record on the suite's socket server.
echo "chart:"
mkdir -p "$TEST_ROOT/org"
cd "$TEST_ROOT/org"
LEAD_UUID=cccc0001-0000-4000-8000-00000000c001
SCOUT_UUID=cccc0002-0000-4000-8000-00000000c002
SCRIBE_UUID=cccc0003-0000-4000-8000-00000000c003
QA_UUID=cccc0004-0000-4000-8000-00000000c004
{ echo "short=cc000001"; echo "uuid=$LEAD_UUID"; echo "name=lead"; echo "state=working"; echo "status=busy"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/cc000001"
{ echo "short=cc000002"; echo "uuid=$SCOUT_UUID"; echo "name=scout"; echo "state=done"; echo "status="; echo "cwd=$WORK"; } > "$STUB_STATE/agents/cc000002"
{ echo "short=cc000003"; echo "uuid=$SCRIBE_UUID"; echo "name=scribe"; echo "state=working"; echo "status=busy"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/cc000003"
{ echo "short=cc000004"; echo "uuid=$QA_UUID"; echo "name=qa"; echo "state=blocked"; echo "status=busy"; echo "cwd=$WORK"; } > "$STUB_STATE/agents/cc000004"
org_peer() { # alias session-id status
  printf '{"pid":%s,"sessionId":"%s","name":"%s","kind":"background","status":"%s","cwd":"%s","messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$2" "$1" "$3" "$WORK" "$SOCK" > "$HOME/.claude/sessions/org-$1.json"
}
org_peer lead "$LEAD_UUID" busy
org_peer scout "$SCOUT_UUID" idle
org_peer scribe "$SCRIBE_UUID" busy
org_peer qa "$QA_UUID" waiting
"$SMINOS" seat add org lead --role LEAD --session "$LEAD_UUID" >/dev/null
"$SMINOS" seat add org scout --role RES --session "$SCOUT_UUID" >/dev/null
"$SMINOS" seat add org scribe --role DOC --session "$SCRIBE_UUID" >/dev/null
"$SMINOS" seat add org intern >/dev/null
"$SMINOS" seat add org qa --role QA --session "$QA_UUID" >/dev/null
"$SMINOS" seat add org old-worker >/dev/null
"$SMINOS" meta set org/old-worker status retired >/dev/null
"$SMINOS" status org/scribe "notes → board" >/dev/null
"$SMINOS" status org/scout "스펙 읽는 중 어쩌구저쩌구 매우 긴 문장입니다" >/dev/null

# boxcheck: every row of the box holding <marker> has its left and right
# borders in the same display columns (Korean counts two cells).
cat > "$TEST_ROOT/boxcheck.py" <<'PY'
import sys, unicodedata
marker = sys.argv[1]
rows = sys.stdin.read().split("\n")
def cw(ch): return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
def col(row, idx): return sum(cw(c) for c in row[:idx])
def at_col(row, c):
    x = 0
    for ch in row:
        if x == c: return ch
        x += cw(ch)
    return ""
r = next(i for i, row in enumerate(rows) if marker in row)
i = rows[r].index(marker)
li = rows[r].rindex("│", 0, i); ri = rows[r].index("│", i)
L, R = col(rows[r], li), col(rows[r], ri)
ok = all(at_col(rows[r + k], L) == "│" and at_col(rows[r + k], R) == "│" for k in (1, 2, 3))
ok = ok and at_col(rows[r - 1], L) in "┌┏╭" and at_col(rows[r - 1], R) in "┐┓╮"
ok = ok and at_col(rows[r + 4], L) in "└┗╰" and at_col(rows[r + 4], R) in "┘┛╯"
print("aligned" if ok else "misaligned:\n" + "\n".join(rows[r - 1:r + 5]))
PY

run "$SMINOS" chart org --width 120
assert_rc 0 "$RC" "chart of a project exits 0"
CHART="$OUT"
assert_contains "$(printf '%s\n' "$CHART" | grep -c 'lead .*LEAD')" "1" "alias left and ROLE right share the first box line"
assert_contains "$CHART" "● busy" "busy member shows the filled glyph"
assert_contains "$CHART" "○ idle" "idle member (live peer) shows the hollow glyph"
assert_contains "$CHART" "◐ waiting" "waiting member shows the half glyph"
assert_contains "$CHART" "◌ vacant" "vacant seat shows the dotted glyph"
assert_not_contains "$CHART" "old-worker" "a retired seat is folded away by default"
assert_contains "$CHART" "notes → board" "a member's status is drawn on its third line"
assert_equals "$(printf '%s' "$CHART" | python3 -c 'import sys; print(any(c in sys.stdin.read() for c in "┬┼├┤┴"))')" "False" "no connector: the chart draws no tree"
assert_contains "$CHART" "6 members · 4 live · 1 hidden (stopped, retired, gone) — sminos chart org --stopped shows stopped; --all shows all" "summary counts members, live, hidden and explains visibility options"
assert_equals "$(printf '%s\n' "$CHART" | python3 "$TEST_ROOT/boxcheck.py" scout)" "aligned" "a Korean status line keeps the box borders aligned"
assert_equals "$(printf '%s\n' "$CHART" | python3 "$TEST_ROOT/boxcheck.py" lead)" "aligned" "an ASCII box is aligned too"
assert_contains "$CHART" "…" "an over-long status line is truncated with an ellipsis"
# One column, newest join first: qa, scribe, scout, lead, then the vacant intern.
assert_equals "$(printf '%s\n' "$CHART" | python3 -c '
import sys
rows = sys.stdin.read().split("\n")
def at(m): return next((i, r.index(m)) for i, r in enumerate(rows) if m in r)
names = ("qa ", "scribe ", "scout ", "lead ", "intern ")
ys, xs = [at(n)[0] for n in names], {at(n)[1] for n in names}
print(ys == sorted(ys) and len(xs) == 1)')" "True" "members stand in one column, newest join first, the seats no member stands for last"
run "$SMINOS" chart org --all --width 120
assert_contains "$OUT" "old-worker" "--all shows the retired seat"
assert_not_contains "$OUT" "hidden" "--all summary has nothing hidden"
run "$SMINOS" chart --width 200
assert_rc 0 "$RC" "fleet chart exits 0"
assert_contains "$OUT" "╭" "fleet chart draws projects as rounded boxes"
assert_contains "$(printf '%s\n' "$OUT" | grep -c '│ org ')" "1" "the org project is a root box"
assert_contains "$OUT" "6 members · 4 live" "the project box counts its members and live members"
assert_contains "$OUT" "projects ·" "fleet summary counts projects"
run "$SMINOS" chart nope
assert_rc 4 "$RC" "chart of an unknown project exits 4"

# ---- 14) tui: the interactive chart, driven headlessly -----------------------
# `sminos tui --headless --keys …` runs the same state machine the curses screen
# runs, then prints the final grid, `--- focus: <id>`, and the actions it would
# have taken (attach) or did take (send, over the real launcher). Reuses the
# org fixture from section 13: one column of qa, scribe, scout, lead, intern;
# old-worker is folded away.
echo "tui:"
TUI="$SMINOS tui org --headless --width 110 --height 40"
run $TUI
assert_rc 0 "$RC" "headless tui exits 0"
assert_contains "$OUT" "--- focus: org/qa" "the first member is focused by default"
assert_contains "$OUT" "┏━━" "the focused box has heavy borders"
assert_contains "$OUT" "sminos · org · 6 members · 4 live · 1 hidden · a" "the header carries the counts and the hidden hint"
assert_contains "$OUT" "── detail ──" "the detail panel is shown by default"
assert_contains "$OUT" "org/qa · QA · seat cccc0004 · session cccc0004" "the detail panel names the focused member, role, seat and session"
assert_contains "$OUT" "◐ waiting · short cc000004 · updated" "the detail panel shows the state word and the short id, not the recorded status"
assert_contains "$OUT" "enter attach · s send · b chat" "the footer lists the keys"
run $TUI --keys down
assert_contains "$OUT" "--- focus: org/scribe" "down moves to the next box in the column"
run $TUI --keys "down,down,down,down,down,down"
assert_contains "$OUT" "--- focus: org/intern" "down past the last box stays put"
run $TUI --keys "down,down,up"
assert_contains "$OUT" "--- focus: org/scribe" "up moves back"
run $TUI --keys "down,right"
assert_contains "$OUT" "--- focus: org/scribe" "right on a member goes nowhere: there is no tree"
run $TUI --keys "down,down,home"
assert_contains "$OUT" "--- focus: org/qa" "home returns to the first box"
run $TUI --keys end
assert_contains "$OUT" "--- focus: org/intern" "end goes to the last"
run $TUI --keys "down,down,enter"
assert_contains "$OUT" "attach org/scout cc000002 → claude attach cc000002" "enter on a live seat records the attach against the qualified member and the harness short id"
assert_contains "$OUT" "would run: claude attach cc000002" "the footer flashes the attach command"
run $TUI --keys "end,enter"
assert_not_contains "$OUT" "attach org/intern" "enter on a vacant seat attaches nothing"
assert_contains "$OUT" "intern is vacant — no session to attach; sminos fill org/intern" "the footer explains the vacant seat and names the fill command"
run $TUI --keys "down,down,enter" --no-tmux
assert_contains "$OUT" "→ claude attach cc000002" "--no-tmux still records the plain attach command"
# Tall enough for all six boxes: the two vacant seats order by their
# whole-second `updated`, so which comes last is not fixed.
run "$SMINOS" tui org --headless --width 110 --height 60 --keys a
assert_contains "$OUT" "old-worker" "a shows the folded retired seat"
assert_contains "$OUT" "all shown · a" "the header notes that hidden members are shown"
run $TUI --keys "a,a"
assert_not_contains "$OUT" "old-worker" "a again hides it"
run $TUI --keys s
assert_contains "$OUT" "send → org/qa ▏" "s on a live member opens the send line naming the target"
run $TUI --keys "s,text:abc,backspace,text:d"
assert_contains "$OUT" "send → org/qa ▏abd" "typing and backspace edit the send line"
run $TUI --keys "s,text:abc,esc"
assert_not_contains "$OUT" "send → org/qa" "esc cancels the send line"
assert_contains "$OUT" "enter attach · s send" "and the footer shows the keys again"
run $TUI --keys "end,s"
assert_contains "$OUT" 'intern is vacant — nothing to send to; sminos fill org/intern "<task>" fills it' "s on a vacant seat refuses with the reason"
assert_not_contains "$OUT" "send →" "and opens no send line"
run $TUI --keys "down,down,s,text:ping-from-tui here,enter"
assert_contains "$OUT" "send scout ping-from-tui here → rc=0 sent to org/scout" "enter on the send line delivers through the real launcher and records the result"
assert_contains "$(tail -c 400 "$RECEIVED")" "[sminos message from human id=" "the frame reached the seat's inbox socket with the human sender line"
assert_contains "$(tail -c 400 "$RECEIVED")" "]\nping-from-tui here" "carrying the typed message"
run $TUI --keys b
assert_contains "$OUT" "── chat · org · " "b shows the focused member's project chat"
assert_contains "$OUT" "ping-from-tui here" "the project chat carries the send recorded a moment ago"
"$SMINOS" say --in org 'hello chat from the tui test' >/dev/null
run $TUI --keys b
assert_contains "$OUT" "testhost/human:" "chat panel lists the event id"
assert_contains "$OUT" "hello chat from the tui test" "chat panel shows the first line"
run $TUI --keys "b,tab"
assert_contains "$OUT" "↑↓ enter opens · tab back" "tab moves the keys into the chat list"
run $TUI --keys "b,tab,enter"
assert_contains "$OUT" " · human → * · " "enter opens the message overlay with sender, target and time"
assert_contains "$OUT" "hello chat from the tui test" "message overlay shows the text"
assert_contains "$OUT" "esc closes" "the overlay says how to close"
run $TUI --keys "b,tab,enter,esc"
assert_not_contains "$OUT" "esc closes" "esc closes the overlay"
# Every member of the project shows the one project chat.
run $TUI --keys "down,b"
assert_contains "$OUT" "chat · org · " "another member's panel shows the same project chat"
run $TUI --keys "end,b"
assert_contains "$OUT" "hello chat from the tui test" "so does a vacant seat's"
run $TUI --keys "b,tab,tab,down"
assert_contains "$OUT" "--- focus: org/scribe" "tab again hands the keys back to the chart"
run $TUI --keys "?"
assert_contains "$OUT" "┃ keys" "? opens the help overlay"
assert_contains "$OUT" "a — show / hide stopped, retired and gone members" "the help lists the keys"
assert_contains "$OUT" "■ stopped · ✕ gone · ◌ vacant · ⊘ retired" "the help's glyph line names all seven words"
run $TUI --keys "?,q,down"
assert_contains "$OUT" "--- focus: org/scribe" "q inside the overlay only closes it"
run $TUI --keys q
assert_contains "$OUT" "--- quit" "q quits"
run $TUI --keys r
assert_rc 0 "$RC" "r refreshes without error"
assert_contains "$OUT" "--- focus: org/qa" "and keeps the focus"
run "$SMINOS" tui org --headless --width 60 --height 14 --keys "end"
assert_rc 0 "$RC" "a 60x14 terminal renders"
assert_contains "$OUT" "┃ intern" "the viewport scrolls so the focused box is on screen"
assert_not_contains "$OUT" "── detail ──" "the panel collapses below 16 rows"
run "$SMINOS" tui --headless --width 120 --height 40
assert_rc 0 "$RC" "fleet tui exits 0"
assert_contains "$OUT" "sminos · fleet · " "the fleet header names the fleet"
assert_contains "$OUT" "members · " "the focused project box is on screen even when its members fill the top of the viewport"
run "$SMINOS" tui --headless --width 120 --height 160
assert_contains "$OUT" "╭" "unfocused projects are rounded boxes"
assert_equals "$(printf '%s\n' "$OUT" | sed -n 's/^--- focus: //p' | grep -c '/')" "0" "the default fleet focus is a project box"
run "$SMINOS" tui --headless --width 120 --height 40 --keys enter
assert_contains "$OUT" "▸ " "enter on a project collapses it"
# A `!` token in --keys is a DRIVER instruction, not a keystroke: it does what
# only the refresh thread does in a live screen. !focus moves the focus (a
# rebuild does that when the focused member disappears); !drop removes a box
# from the layout (a snapshot does that when a seat is retired mid-turn).
run $TUI --keys "down,down,s,text:bound,!focus:org/qa,enter"
assert_contains "$OUT" "send scout bound → rc=0 sent to org/scout" "a composed message goes to the member that was focused when the editor opened, not to wherever the focus moved"
assert_contains "$OUT" "--- focus: org/qa" "even though the focus did move"
run $TUI --keys "down,down,s,text:gone,!drop:org/scout,enter"
assert_contains "$OUT" "org/scout is no longer on the chart — nothing was sent" "a message is dropped, with a reason, when its target leaves the chart while it is being typed"
assert_equals "$(printf '%s\n' "$OUT" | sed -n '/^--- actions:/,$p' | tail -n +2 | wc -l | tr -d ' ')" "0" "and nothing is sent"
run $TUI --keys "s,text:x"
assert_contains "$OUT" "send → org/qa ▏x" "the send line names the captured target"

run "$SMINOS" tui nope --headless
assert_rc 4 "$RC" "tui of an unknown project exits 4"
run "$SMINOS" tui org
assert_rc 2 "$RC" "tui without a terminal exits 2"
assert_contains "$OUT" "sminos tui needs a terminal — for text use: sminos chart org" "and points at chart"
cd "$WORK"

fi # existing fleet tests; family-only runs skip to the focused section

# ---- the project chat ------------------------------------------------------------
# say and chat speak in the project the seats' cwd resolves to (fam-work, a
# .smns in $WORK); every seat there is a member, whoever spawned it, and a
# name resolves among them.
echo "project chat:"
export SMINOS_HOME="$TEST_ROOT/family-registry"
mkdir -p "$SMINOS_HOME" "$HOME/.claude/projects/fake-proj"
chmod 700 "$SMINOS_HOME"
touch "$RECEIVED"   # a family-only run starts before any frame has arrived
rm -f "$HOME/.claude/sessions/"*.json
cd "$WORK"
git -c init.defaultBranch=main init -q "$WORK"
"$SMINOS" project init --name fam-work >/dev/null
FAMP="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["project"])' "$WORK/.smns")"
FAMLOG="$SMINOS_HOME/projects/$FAMP/log"
recv_size() { wc -c < "$RECEIVED" | tr -d ' '; }
run "$SMINOS" spawn root-alone 'ROOT-TASK'
assert_rc 0 "$RC" "a seat spawns into the project"
ROOT_ID="$(banner_uuid "$OUT")"
assert_contains "$(field "$ROOT_ID" task)" 'You are "root-alone", a member of the project "fam-work", spawned by' "every spawn renders the preamble, naming the project"
assert_not_contains "$(field "$ROOT_ID" task)" '"none"' "the preamble never invents a none host"
assert_not_contains "$(field "$ROOT_ID" task)" '{{' "and leaves no placeholder"
assert_contains "$(field "$ROOT_ID" task)" 'only the tags that open a message' "the preamble teaches that only leading tags address"
export CLAUDE_CODE_SESSION_ID="$ROOT_ID"
run "$SMINOS" chat -n 30
assert_rc 0 "$RC" "a seat alone in its project reads the chat as the preamble says"
assert_contains "$OUT" 'chat fam-work' "the chat is the project's"
run "$SMINOS" chat
assert_contains "$OUT" '(no new messages)' "with nothing unread"
run "$SMINOS" chat --team
assert_rc 2 "$RC" "chat --team is gone with the per-host chats"
run "$SMINOS" say 'not yet'
assert_rc 0 "$RC" "a seat alone in its project still records"
assert_contains "$(cat "$FAMLOG/testhost.$ROOT_ID.jsonl")" '"text": "not yet"' "into its own writer file"
unset CLAUDE_CODE_SESSION_ID
"$SMINOS" remove work/root-alone >/dev/null
run "$SMINOS" seat add fam lead --session 11111111-aaaa-4000-8000-000000000001
LEAD=11111111-aaaa-4000-8000-000000000001
run "$SMINOS" seat add fam a --session 22222222-aaaa-4000-8000-000000000002
A=22222222-aaaa-4000-8000-000000000002
run "$SMINOS" seat add fam b --session 33333333-aaaa-4000-8000-000000000003
B=33333333-aaaa-4000-8000-000000000003
run "$SMINOS" seat add other x --session 44444444-aaaa-4000-8000-000000000004
# A bare alias outranks id prefixes: `a` is also a hex prefix of another seat's id.
run "$SMINOS" seat add other hexa --session aaaaaaab-aaaa-4000-8000-0000000000ab
assert_rc 0 "$RC" "a seat whose id starts with the alias a is added"
run "$SMINOS" meta get a group
assert_rc 0 "$RC" "a bare alias resolves beside a seat-id prefix match"
assert_equals "$OUT" fam "meta get a reads the aliased seat, not the id-prefix match"
run "$SMINOS" status a 'alias check'
assert_contains "$OUT" 'fam/a now: alias check' "status a resolves the alias before a seat-id prefix"
"$SMINOS" status a >/dev/null
run "$SMINOS" meta get aaaaaaab group
assert_rc 4 "$RC" "a seat-id prefix does not resolve even when no alias matches"
run "$SMINOS" meta get aaaaaaab-aaaa-4000-8000-0000000000ab group
assert_equals "$OUT" other "the full seat id resolves"
"$SMINOS" remove other/hexa >/dev/null
printf '{"pid":%s,"sessionId":"%s","name":"lead","status":"idle","messagingSocketPath":"%s"}\n' "$SOCK_PID" "$LEAD" "$SOCK" > "$HOME/.claude/sessions/lead.json"
printf 'short=bbbb0003\nuuid=%s\nname=b\nstate=stopped\nstatus=\ncwd=%s\n' "$B" "$WORK" > "$STUB_STATE/agents/bbbb0003"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$B.jsonl"   # stopped, not gone: its transcript is here
export CLAUDE_CODE_SESSION_ID="$A"
BEFORE_RECV="$(recv_size)"
run "$SMINOS" say 'schema done'
assert_rc 0 "$RC" "an untagged report records"
assert_not_contains "$OUT" 'lead:' "an untagged message pushes to no one, the host included"
assert_equals "$(recv_size)" "$BEFORE_RECV" "nothing reaches an inbox"
A_LOG="$FAMLOG/testhost.$A.jsonl"
assert_equals "$(mode_of "$A_LOG")" 0600 "a writer file is private"
assert_contains "$(cat "$A_LOG")" '"from": "a", "to": "*", "text": "schema done"' "an untagged report is a say to *"
run env -u CLAUDE_CODE_SESSION_ID "$SMINOS" tui fam-work --headless --keys "b,tab,enter"
assert_contains "$OUT" " · a → * · " "chat overlay names the target of an untagged message"
run env -u CLAUDE_CODE_SESSION_ID "$SMINOS" tui --all --headless --keys "!focus:fam-work,b"
assert_contains "$OUT" "chat · fam-work · " "a project box selects its own chat"
run env -u CLAUDE_CODE_SESSION_ID "$SMINOS" tui --headless --keys "!focus:nothing,b"
assert_contains "$OUT" "chat · - · 0 messages" "no focused box selects no chat"
run "$SMINOS" say '@b your migration renames my column'
assert_rc 0 "$RC" "tag to a stopped member is recorded"
assert_contains "$OUT" 'b: sent (woken)' "tag resumes a stopped member"
assert_contains "$(cat "$STUB_STATE/log/calls.log")" "--bg --resume $B" "resume uses saved session"
"$CLAUDE_STUB" stop "${B:0:8}" >/dev/null   # the woken process stopped again: b is a stopped member below
run "$SMINOS" say '@all standup'
assert_rc 0 "$RC" "broadcast is recorded"
assert_contains "$OUT" 'lead: sent' "@all reaches a live member"
assert_not_contains "$OUT" 'b:' "a stopped member is not in the @all audience"
assert_equals "$(python3 -c 'import json,sys; s = [json.loads(x)["seq"] for x in open(sys.argv[1])]; print(s == list(range(1, len(s) + 1)))' "$A_LOG")" 'True' "a writer's seq increases, its lifecycle and its messages in one sequence"
last_seq() { tail -1 "$1" | python3 -c 'import json,sys; print(json.load(sys.stdin)["seq"])'; }
# A live socket for b makes a later tag push.
printf '{"pid":%s,"sessionId":"%s","name":"b","status":"idle","messagingSocketPath":"%s"}\n' "$SOCK_PID" "$B" "$SOCK" > "$HOME/.claude/sessions/b.json"
export CLAUDE_CODE_SESSION_ID="$LEAD"
run "$SMINOS" say '@b merge b first'
assert_rc 0 "$RC" "a member tags another"
assert_contains "$OUT" 'b: sent' "a tag reaches a live member"
export CLAUDE_CODE_SESSION_ID="$A"
run "$SMINOS" say '@b check again'
assert_rc 0 "$RC" "a tagged message delivers"
assert_contains "$(cat "$RECEIVED")" "[sminos chat fam-work ${A:0:8}:$(last_seq "$A_LOG") from a \u2192 @you | unread 5]" "unread counts what the reader has not read, the pushed message aside"
export CLAUDE_CODE_SESSION_ID="$B"
run "$SMINOS" chat
assert_contains "$OUT" 'chat fam-work · 6 new' "chat reads what is above the cursor"
assert_contains "$OUT" '→ @b' "tagged chat entry marks its recipient"
assert_contains "$(cat "$SMINOS_HOME/projects/$FAMP/cursors/$B.json")" "\"testhost/$A\": $(last_seq "$A_LOG")" "chat read advances the cursor"
export CLAUDE_CODE_SESSION_ID="$A"
run "$SMINOS" say '@b final'
assert_contains "$(cat "$RECEIVED")" "[sminos chat fam-work ${A:0:8}:$(last_seq "$A_LOG") from a \u2192 @you]" "the message after a read is pushed with no unread count"
# Tags address only at the start of a message; an @ later in the text is text.
run "$SMINOS" say 'report: the @x attempt failed'
assert_rc 0 "$RC" "an @ inside the text is not refused"
assert_not_contains "$OUT" 'x:' "an @ inside the text addresses no one"
assert_contains "$(tail -1 "$A_LOG")" '"to": "*"' "a report quoting an alias is recorded to *"
run "$SMINOS" say 'tell @all'
assert_rc 0 "$RC" "an @all inside the text is not refused"
assert_contains "$(tail -1 "$A_LOG")" '"to": "*"' "an @all inside the text is not a broadcast"
assert_not_contains "$(tail -1 "$A_LOG")" '"wake"' "and wakes no one"
run "$SMINOS" say '@b hi'
assert_contains "$(tail -1 "$A_LOG")" "\"session\": \"$B\", \"alias\": \"b\"" "a leading tag addresses its recipient by session"
printf '{"pid":%s,"sessionId":"%s","name":"a","status":"idle","messagingSocketPath":"%s"}\n' "$SOCK_PID" "$A" "$SOCK" > "$HOME/.claude/sessions/a.json"
export CLAUDE_CODE_SESSION_ID="$LEAD"
run "$SMINOS" say '@a, @b: go'
assert_rc 0 "$RC" "a leading tag run with punctuation delivers"
assert_contains "$(tail -1 "$FAMLOG/testhost.$LEAD.jsonl")" '"alias": "a"' "tags separated by , and : both address"
assert_contains "$(tail -1 "$FAMLOG/testhost.$LEAD.jsonl")" '"alias": "b"' "the second of them too"
rm -f "$HOME/.claude/sessions/a.json"
export CLAUDE_CODE_SESSION_ID="$A"
run "$SMINOS" list --json
assert_contains "$OUT" '"alias": "lead"' "a member lists the project"
assert_contains "$OUT" '"alias": "x"' "every member of it, whichever group its seat is in"
run "$SMINOS" send other/x hi
assert_rc 0 "$RC" "a send to a gone seat of the project is recorded and held for it, not refused as outside a family"
assert_contains "$OUT" 'for x: recorded and held: the session is stopped and is not woken: no conversation of it is on that machine' "naming why (T2's §5)"
run "$SMINOS" say '@x hi'
assert_rc 0 "$RC" "the project is a tag's reach: a seat of another group in the project is addressed"
assert_contains "$OUT" 'x: recorded' "and recorded for it (no session of its runs here)"
run "$SMINOS" say '@all @b hi'
assert_rc 2 "$RC" "all cannot mix with tags"
run "$SMINOS" say '@a hi'
assert_rc 2 "$RC" "self-tag refused"
run "$SMINOS" say --team '@lead hi'
assert_rc 2 "$RC" "say --team is gone with the per-host chats"
run "$SMINOS" say --in lead hi
assert_rc 2 "$RC" "--in is the operator's, not a session's"
unset CLAUDE_CODE_SESSION_ID
CLAUDE_CODE_SESSION_ID=55555555-aaaa-4000-8000-000000000005 run "$SMINOS" seat add fam interactive --session 55555555-aaaa-4000-8000-000000000005
assert_rc 0 "$RC" "a session registers itself as a seat through seat add"
"$SMINOS" remove fam/interactive >/dev/null
export CLAUDE_CODE_SESSION_ID="$A"
run "$SMINOS" spawn c t --worktree c
assert_rc 0 "$RC" "a member spawns a sibling"
C="$(seat_id_of c)"
assert_equals "$(field "$C" parent)" "" "a sibling records no parent"
assert_equals "$(field "$C" group)" work "its group derives from its cwd, not from its spawner"
assert_contains "$(field "$C" task)" "    sminos chat -n 30" "its preamble begins with the chat instruction"
assert_contains "$(field "$C" task)" 'a. Every session working in this project is a member' "and names the member that spawned it"
# A member's own messages are never its unread: a's note is not counted in the
# frame a receives for the report of the seat it spawned.
printf '{"pid":%s,"sessionId":"%s","name":"a","status":"idle","messagingSocketPath":"%s"}\n' "$SOCK_PID" "$A" "$SOCK" > "$HOME/.claude/sessions/a.json"
"$SMINOS" chat >/dev/null
run "$SMINOS" say 'a note of my own'
assert_rc 0 "$RC" "the spawner speaks in the project"
CHILD_SESSION="$(field "$C" current)"
export CLAUDE_CODE_SESSION_ID="$CHILD_SESSION"
run "$SMINOS" say '@a c reporting'
assert_rc 0 "$RC" "the spawned seat reports to its spawner by tag"
assert_contains "$OUT" 'a: sent' "the report reaches the live spawner"
assert_contains "$(cat "$RECEIVED")" "[sminos chat fam-work ${CHILD_SESSION:0:8}:$(last_seq "$FAMLOG/testhost.$CHILD_SESSION.jsonl") from c \u2192 @you]" "the spawner receives it, its own note not counted unread"
rm -f "$HOME/.claude/sessions/a.json"
export CLAUDE_CODE_SESSION_ID="$A"
run "$SMINOS" say '@c @lead cross'
assert_rc 0 "$RC" "two tags in one project are one message"
assert_contains "$OUT" 'c:' "reaching the one"
assert_contains "$OUT" 'lead:' "and the other"
run "$SMINOS" chat
assert_rc 0 "$RC" "a member reads the project chat"
run "$SMINOS" chat --team
assert_rc 2 "$RC" "chat --team is gone"
assert_file_exists "$SMINOS_HOME/projects/$FAMP/cursors/$A.json" "a member's cursor is its own file"
unset CLAUDE_CODE_SESSION_ID
run "$SMINOS" say hi
assert_rc 0 "$RC" "the operator says in the working directory's project"
assert_contains "$(tail -1 "$FAMLOG/testhost.human.jsonl")" '"kind": "human", "from": "human", "to": "*", "text": "hi"' "as human to *"
run "$SMINOS" chat
assert_rc 0 "$RC" "the operator reads the working directory's project chat"
run "$SMINOS" say --in fam-work 'hello team'
assert_rc 0 "$RC" "operator speaks as human into a named project"
assert_contains "$(tail -1 "$FAMLOG/testhost.human.jsonl")" '"from": "human"' "operator identity recorded"
HELLO_TS="$(tail -1 "$FAMLOG/testhost.human.jsonl" | python3 -c 'import json,sys; print(json.load(sys.stdin)["ts"])')"
run "$SMINOS" say '@all operator broadcast'
assert_rc 0 "$RC" "operator can broadcast to the project"
assert_contains "$(tail -1 "$FAMLOG/testhost.human.jsonl")" '"wake": true' "an operator @all is recorded with wake"
run "$SMINOS" chat --since "$HELLO_TS" --json
assert_rc 0 "$RC" "operator can read selected messages as JSONL"
assert_contains "$OUT" '"text": "@all operator broadcast"' "JSONL since prints messages from that time"
assert_not_contains "$OUT" 'schema done' "since skips earlier messages"
run "$SMINOS" retire fam/lead --cascade
assert_rc 2 "$RC" "retire --cascade left with the tree"
assert_not_contains "$(field "$LEAD" status)" retired "and the refused retire touches nothing"
# A spawner is provenance, not a host: retiring it leaves what it spawned.
run "$SMINOS" retire fam/a
assert_rc 0 "$RC" "the spawner retires"
assert_not_contains "$(field "$C" status)" retired "the seat it spawned is not retired with it"
SPAWNED="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts/sminos.py" "$FAMP" "$C" <<'PY_SPAWNED'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
ms = {m.session: m for m in mod.members(mod.find_project(sys.argv[2]))}
cur = mod.reload_seat(sys.argv[3])["current"]
print(ms[cur].by if cur in ms else "-", cur in ms)
PY_SPAWNED
)"
assert_equals "$SPAWNED" "a True" "and stays a member, its spawner kept as provenance"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$A.jsonl"   # a conversation for its wake
"$SMINOS" fill fam/a "back" --resume >/dev/null
rm -f "$HOME/.claude/sessions/b.json"
printf 'short=bbbb0003\nuuid=%s\nname=b\nstate=stopped\nstatus=\ncwd=%s\n' "$B" "$WORK" > "$STUB_STATE/agents/bbbb0003"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$B.jsonl"   # stopped, not gone: its transcript is here
export CLAUDE_CODE_SESSION_ID="$A"
run "$SMINOS" spawn c 'restore the seat'
assert_rc 0 "$RC" "a member re-fills a stopped seat of the project"
assert_equals "$(field "$C" parent)" "" "the re-filled seat records no parent"
unset CLAUDE_CODE_SESSION_ID
run "$SMINOS" seat add fam all
assert_rc 2 "$RC" "all alias is reserved"
# Board pipeline workers are seats like any other: they list, spawn, and resume.
run "$SMINOS" spawn pipeline-root t
PIPE="$(seat_id_of pipeline-root)"
CLAUDE_CODE_SESSION_ID="$(field "$PIPE" current)"
export CLAUDE_CODE_SESSION_ID
run "$SMINOS" list --json
assert_contains "$OUT" '"alias": "x"' "a pipeline worker lists the project"
run "$SMINOS" spawn pipeline-child t
assert_rc 0 "$RC" "a pipeline worker spawns"
assert_equals "$(field "$(seat_id_of pipeline-child)" parent)" '' "what it spawns records no parent"
X_SID=44444444-aaaa-4000-8000-000000000004
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$X_SID.jsonl"   # a conversation to wake
bg_row "$X_SID" "$(field "$(seat_id_of x)" cwd)"
run "$SMINOS" resume other/x 'pipeline resume'
assert_rc 0 "$RC" "a pipeline worker can resume another seat"
unset CLAUDE_CODE_SESSION_ID
# A blocked row with no process must reconcile even if the record was already idle.
run "$SMINOS" seat add fam blocked-one --session 55555555-aaaa-4000-8000-000000000005
BLOCK=55555555-aaaa-4000-8000-000000000005
printf 'short=abcde012\nuuid=%s\nname=blocked-one\nstate=blocked\nstatus=\n' "$BLOCK" > "$STUB_STATE/agents/abcde012"
run "$SMINOS" list --state gone
assert_contains "$OUT" 'blocked-one' "a blocked row with no peer and no transcript here reads gone"
run "$SMINOS" sync fam/blocked-one
assert_rc 0 "$RC" "blocked row sync succeeds"
assert_contains "$OUT" 'idle' "idle blocked row is reconciled"
assert_contains "$(cat "$SMINOS_HOME/$BLOCK.reply.txt")" 'blocked on a harness prompt' "blocked reply carries prompt marker"
BLOCK_GEN="$(field "$BLOCK" gen)"
run "$SMINOS" sync fam/blocked-one
assert_contains "$OUT" 'noop' "repeated blocked sync has nothing new to reconcile"
assert_equals "$(field "$BLOCK" gen)" "$BLOCK_GEN" "repeated sync does not bump lifecycle generation"
run "$SMINOS" seat add fam blocked-working --session bbbbbbbb-aaaa-4000-8000-00000000000b
BW=bbbbbbbb-aaaa-4000-8000-00000000000b
printf 'short=abcde013\nuuid=%s\nname=blocked-working\nstate=blocked\nstatus=\n' "$BW" > "$STUB_STATE/agents/abcde013"
"$SMINOS" meta set blocked-working status working >/dev/null
run "$SMINOS" sync fam/blocked-working
assert_contains "$OUT" idle "working record with dead blocked row reconciles to idle"
assert_contains "$(cat "$SMINOS_HOME/$BW.reply.txt")" 'blocked on a harness prompt' "working blocked row records pending question"

# Fan-out continues after a stopped member's resume is refused.
run "$SMINOS" seat add fam duo --session 66666666-aaaa-4000-8000-000000000006
DUO=66666666-aaaa-4000-8000-000000000006
run "$SMINOS" seat add fam d1 --session 77777777-aaaa-4000-8000-000000000007
D1=77777777-aaaa-4000-8000-000000000007
run "$SMINOS" seat add fam d2 --session 88888888-aaaa-4000-8000-000000000008
D2=88888888-aaaa-4000-8000-000000000008
printf 'short=dddd0001\nuuid=%s\nname=d1\nstate=stopped\n' "$D1" > "$STUB_STATE/agents/dddd0001"
printf 'short=dddd0002\nuuid=%s\nname=d2\nstate=stopped\n' "$D2" > "$STUB_STATE/agents/dddd0002"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$D1.jsonl"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$D2.jsonl"
bg_row "$D1" "$WORK"; bg_row "$D2" "$WORK"
python3 - "$SMINOS_HOME/$D1.json" "$SMINOS_HOME/$D2.json" "$WORK" <<'PY_FIX_CWD'
import json, sys
for path, cwd in ((sys.argv[1], sys.argv[3] + '/no-such-sminos-cwd'), (sys.argv[2], sys.argv[3])):
    d = json.load(open(path)); d['cwd'] = cwd
    with open(path, 'w') as f: json.dump(d, f)
PY_FIX_CWD
export CLAUDE_CODE_SESSION_ID="$DUO"
python3 - "$(lock_file d1)" "$TEST_ROOT/d1-lock-ready" <<'PY_D1_LOCK' & d1_holder=$!
import fcntl,pathlib,sys,time
with open(sys.argv[1], 'a') as f:
    fcntl.flock(f,fcntl.LOCK_EX)
    pathlib.Path(sys.argv[2]).touch()
    time.sleep(.7)
PY_D1_LOCK
for _ in $(seq 1 50); do [ -f "$TEST_ROOT/d1-lock-ready" ] && break; sleep .02; done
run "$SMINOS" say '@d1 @d2 lock contention'
wait "$d1_holder"
assert_rc 0 "$RC" "one busy lifecycle lock does not abort sibling fan-out"
assert_contains "$OUT" "d1: recorded and held: the session is stopped and is not woken: its directory is gone" "a member held for its directory is said per member (T2's §5)"
assert_contains "$OUT" 'd2: sent (woken)' "later member still resumes after lock contention"
"$CLAUDE_STUB" stop "${D2:0:8}" >/dev/null   # stopped again, for the next fan-out to wake
run "$SMINOS" say '@d1 @d2 please respond'
assert_rc 0 "$RC" "one refused resume does not abort the fan-out"
assert_contains "$OUT" "d1: recorded and held: the session is stopped and is not woken: its directory is gone" "a held earlier message holds the later one too"
assert_contains "$OUT" 'd2: sent (woken)' "the later tagged member resumes"
assert_contains "$(cat "$SMINOS_HOME/projects/$FAMP/delivered/$D2.json")" "\"testhost/$DUO\": {\"settled\": $(last_seq "$FAMLOG/testhost.$DUO.jsonl")" "fan-out settles the successful member"
assert_equals "$(python3 -c 'import json,sys; w = json.load(open(sys.argv[1]))["testhost/"+sys.argv[2]]; print(w.get("attempts", 0), sorted(int(x[0]) for x in w.get("held", [])))' "$SMINOS_HOME/projects/$FAMP/delivered/$D1.json" "$DUO")" \
  "0 [$(( $(last_seq "$FAMLOG/testhost.$DUO.jsonl") - 1 )), $(last_seq "$FAMLOG/testhost.$DUO.jsonl")]" "and keeps both owed, held for its thread, no attempt counted"
unset CLAUDE_CODE_SESSION_ID
# A tagged member with no transcript on this machine (and no process) is not
# woken (T2's §4): no resume is attempted, the message is held for its thread
# and the sender told why, and the live member still gets the message.
D4=4d4d4d4d-aaaa-4000-8000-0000000000d4
"$SMINOS" seat add fam d4 --session "$D4" >/dev/null
"$SMINOS" meta set fam/d4 cwd "$WORK" >/dev/null
printf '{"pid":%s,"sessionId":"%s","name":"d2","kind":"background","status":"idle","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$D2" "$SOCK" > "$HOME/.claude/sessions/fam-d2.json"
: > "$STUB_STATE/log/calls.log"
CLAUDE_CODE_SESSION_ID="$DUO" run "$SMINOS" say '@d4 @d2 anyone there'
assert_rc 0 "$RC" "a tagged gone member does not abort the chat"
assert_contains "$OUT" 'd4: recorded' "a tagged gone member's message is recorded"
assert_contains "$OUT" 'd4: recorded and held: the session is stopped and is not woken: no conversation of it is on that machine' "held for its thread, the sender told why (T2's §5)"
assert_equals "$(held_mark "$SMINOS_HOME/projects/$FAMP/delivered/$D4.json" "testhost/$DUO" "$(last_seq "$FAMLOG/testhost.$DUO.jsonl")")" \
  "0 True" "owed, marked for its thread, no attempt counted"
assert_not_contains "$(cat "$STUB_STATE/log/calls.log")" "--resume $D4" "no resume of a gone member is attempted"
assert_contains "$OUT" 'd2: sent' "and the fan-out still reaches the live member"
rm -f "$HOME/.claude/sessions/fam-d2.json"
"$SMINOS" remove fam/d4 >/dev/null
run "$SMINOS" seat add fam d3 --session 99999999-aaaa-4000-8000-000000000009
export CLAUDE_CODE_SESSION_ID="$D1"
D3=99999999-aaaa-4000-8000-000000000009
printf 'short=dddd0003\nuuid=%s\nname=d3\nstate=stopped\n' "$D3" > "$STUB_STATE/agents/dddd0003"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/fake-proj/$D3.jsonl"
python3 - "$SMINOS_HOME/$D3.json" "$WORK" <<'PY_FIX_CWD2'
import json, sys
p=sys.argv[1]; d=json.load(open(p)); d['cwd']=sys.argv[2]
with open(p, 'w') as f: json.dump(d, f)
PY_FIX_CWD2
echo 3 > "$STUB_STATE/wake/late-process"   # its process appears after the wake's wait (T2's §3, row 16)
run "$SMINOS" say '@d3 check'
rm -f "$STUB_STATE/wake/late-process"
assert_rc 0 "$RC" "a wake whose process is not seen in time does not erase the message"
assert_contains "$OUT" 'd3: recorded: its process is starting, and the daemon delivers it' "it is held while its process starts, no attempt counted"
assert_equals "$(held_mark "$SMINOS_HOME/projects/$FAMP/delivered/$D3.json" "testhost/$D1" "$(last_seq "$FAMLOG/testhost.$D1.jsonl")")" \
  "0 True" "owed and marked for its thread"
assert_not_contains "$(cat "$SMINOS_HOME/projects/$FAMP/delivered/$D3.json" 2>/dev/null)" "\"testhost/$D1\": {\"settled\": $(last_seq "$FAMLOG/testhost.$D1.jsonl")" "and not settled: the wake carried nothing"
assert_equals "$(has_key "$D3" pending_short)" "False" "a wake writes no pending_short"
unset CLAUDE_CODE_SESSION_ID
run "$SMINOS" seat add fam solo --session aaaaaaaa-aaaa-4000-8000-00000000000a
export CLAUDE_CODE_SESSION_ID=aaaaaaaa-aaaa-4000-8000-00000000000a
run "$SMINOS" say 'on my own'
assert_rc 0 "$RC" "a seat that spawned nothing and was spawned by no one speaks in its project"
run "$SMINOS" chart fam-work
assert_rc 0 "$RC" "a member reads the chart: it is the project, not an operator view"
run "$SMINOS" tui fam-work --headless
assert_rc 0 "$RC" "and the tui"
unset CLAUDE_CODE_SESSION_ID
# Malformed and torn lines, and concurrent appends, are pinned in "projects
# and the log" below, on the writer files that replaced the per-host chats.
# The startup window: no current, harness row matches provisional short.
run "$SMINOS" seat add fam starter --session aaaaaaaa-bbbb-4000-8000-00000000000a
START=aaaaaaaa-bbbb-4000-8000-00000000000a
PROVISIONAL=bbbbbbbb-bbbb-4000-8000-00000000000b
python3 - "$SMINOS_HOME/$START.json" "$SMINOS_HOME/$PROVISIONAL.json" <<'PY_PROVISIONAL'
import json,os,sys
d=json.load(open(sys.argv[1])); d['current']=''; d['short']='aaaa000a'
with open(sys.argv[2], 'w') as f: json.dump(d,f)
os.unlink(sys.argv[1])
PY_PROVISIONAL
printf 'short=aaaa000a\nuuid=%s\nname=starter\nstate=working\nstatus=busy\n' "$START" > "$STUB_STATE/agents/aaaa000a"
export CLAUDE_CODE_SESSION_ID="$START"
run "$SMINOS" chat -n 30
assert_rc 0 "$RC" "provisional caller reads its project chat"
assert_contains "$OUT" 'chat fam-work' "provisional caller finds its project by its record"
run "$SMINOS" say 'starting'
assert_rc 0 "$RC" "provisional caller records a report"
assert_contains "$(tail -1 "$FAMLOG/testhost.$START.jsonl")" '"from": "starter"' "startup report has seat identity"
assert_file_absent "$SMINOS_HOME/$START.json" "startup chat read does not create promoted record"
# A provisional caller spawns without waiting for its promotion: there is no
# tree to key, and its spawn is recorded under the seat's alias.
run "$SMINOS" spawn starter-child t
assert_rc 0 "$RC" "a provisional caller spawns"
assert_contains "$(head -1 "$FAMLOG/testhost.$(field "$(seat_id_of starter-child)" current).jsonl")" '"by": "starter"' "recording the seat it is as the spawner"
python3 - "$SMINOS_HOME/$PROVISIONAL.json" "$SMINOS_HOME/$START.json" "$WORK" <<'PY_PROMOTE'
import json,os,sys
d=json.load(open(sys.argv[1])); d['current']='aaaaaaaa-bbbb-4000-8000-00000000000a'
d['short']='aaaa000a'; d['cwd']=sys.argv[3]
with open(sys.argv[2], 'w') as f: json.dump(d,f)
os.unlink(sys.argv[1])
PY_PROMOTE
BEFORE_GEN="$(field "$START" gen)"
run "$SMINOS" chat
assert_equals "$(field "$START" gen)" "$BEFORE_GEN" "chat read does not invalidate lifecycle watcher"
assert_file_exists "$SMINOS_HOME/projects/$FAMP/cursors/$START.json" "a cursor is keyed by session, so a promotion cannot strand it"
unset CLAUDE_CODE_SESSION_ID

# A delivery record is replaced atomically: a kill just before replace leaves all old bytes.
BEFORE_REC="$(cat "$SMINOS_HOME/projects/$FAMP/delivered/$D2.json")"
RESULT="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts/sminos.py" "$FAMP" "$D2" <<'PY_ATOMIC'
import subprocess, sys
script = '''import importlib.util, os, signal, sys
spec=importlib.util.spec_from_file_location("sminos",sys.argv[1]); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
def interrupt(*args): os.kill(os.getpid(), signal.SIGKILL)
p = mod.find_project(sys.argv[2])
mod.os.replace=interrupt
mod.delivered_fail(p, sys.argv[3], "testhost/someone", 1)'''
p=subprocess.run([sys.executable, '-c', script, *sys.argv[1:]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(p.returncode)
PY_ATOMIC
)"
assert_equals "$RESULT" '-9' "the record writer was killed before replacement"
assert_equals "$(cat "$SMINOS_HOME/projects/$FAMP/delivered/$D2.json")" "$BEFORE_REC" "a killed write preserves the whole delivery record"
# A member retired while an earlier member's push ran is not resumed from a stale snapshot.
run "$SMINOS" seat add fam stale --session eeeeeeee-aaaa-4000-8000-00000000000e
STALE=eeeeeeee-aaaa-4000-8000-00000000000e
printf 'short=eeee000e\nuuid=%s\nname=stale\nstate=stopped\ncwd=%s\n' "$STALE" "$WORK" > "$STUB_STATE/agents/eeee000e"
"$SMINOS" meta set fam/stale cwd "$WORK" >/dev/null
run "$SMINOS" retire fam/stale
PUSHED="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts/sminos.py" "$STALE" 2>&1 <<'PY_STALE'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1])
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
seat = {**mod.reload_seat(sys.argv[2]), "status": "idle"}   # the fan-out snapshot, stale
member = mod.Member(session=seat["current"], short=seat["current"][:8], alias=seat["alias"], name_source="seat",
                    machine="testhost", local=True, state="stopped", state_age=None, charge="", charge_source="",
                    status="", by="", worktree="", seat=seat)
print(mod.push_member(member, "[sminos chat fam-work testhost/human:99 from human \u2192 @you]\nhi", True))
PY_STALE
)"
assert_contains "$PUSHED" 'recorded' "a push decides retirement on the reloaded record"
assert_contains "$PUSHED" 'is retired; re-fill it to reach it' "a tagged retired member still warns"
assert_not_contains "$(cat "$STUB_STATE/log/calls.log")" "--resume $STALE" "a retired member is never resumed"
assert_equals "$(field "$STALE" status)" retired "a stale push leaves the member retired"
"$SMINOS" remove fam/stale >/dev/null
rm -f "$STUB_STATE/agents/eeee000e"
# A long-held flock is not a timed lease: no second writer overtakes it at 30 s.
if [[ "${SMINOS_FAMILY_ONLY:-0}" != 1 ]]; then
  python3 - "$FAMLOG/testhost.human.jsonl.lock" "$TEST_ROOT/lock-ready" <<'PY_LOCK_HOLDER' & holder=$!
import fcntl, pathlib, sys, time
with open(sys.argv[1], 'a') as f:
    fcntl.flock(f, fcntl.LOCK_EX)
    pathlib.Path(sys.argv[2]).touch()
    time.sleep(31)
PY_LOCK_HOLDER
  for _ in $(seq 1 100); do [ -f "$TEST_ROOT/lock-ready" ] && break; sleep .05; done
  "$SMINOS" say --in fam-work 'wait behind lock' > "$TEST_ROOT/waited-say.log" & waiter=$!
  sleep 30.25
  assert_not_contains "$(cat "$FAMLOG/testhost.human.jsonl")" 'wait behind lock' "writer held beyond thirty seconds is not overtaken"
  wait "$holder"; wait "$waiter"
  assert_contains "$(cat "$FAMLOG/testhost.human.jsonl")" 'wait behind lock' "waiting writer records after flock releases"
fi


run "$SMINOS" retire fam/duo --purge
assert_rc 0 "$RC" "retire --purge succeeds"
assert_file_absent "$SMINOS_HOME/$DUO.json" "and purges the one seat named"
assert_file_exists "$SMINOS_HOME/$D1.json" "nothing else: there is no tree to cascade through"
assert_contains "$(tail -1 "$FAMLOG/testhost.$DUO.jsonl")" '"kind": "retired"' "a purge records the session retired"


run "$SMINOS" seat add fam legacy --session dddddddd-aaaa-4000-8000-00000000000d
"$SMINOS" meta set fam/legacy engine codex >/dev/null
"$SMINOS" list >/dev/null 2>&1  # migrate retires the legacy record once
run "$SMINOS" resume fam/legacy 'try legacy'
assert_rc 4 "$RC" "resume refuses legacy codex seat"
assert_contains "$OUT" 'its resume path was retired — retire or remove the seat' "resume keeps actionable legacy codex refusal"
python3 - "$FAMLOG/h0.human.jsonl" <<'PY_HISTORY'
import json, sys
with open(sys.argv[1], 'w') as f:
    for n in range(1, 36):
        f.write(json.dumps({'ts': '2099-01-01T00:00:%02d.000Z' % n, 'writer': 'h0/human', 'seq': n, 'kind': 'human',
                            'from': 'human', 'to': '*', 'text': 'entry %d' % n}) + '\n')
PY_HISTORY
run "$SMINOS" chat
assert_equals "$(printf '%s\n' "$OUT" | grep -c 'entry ')" 30 "an unread chat prints at most thirty messages"
assert_contains "$OUT" "entry 35" "the newest of them"
assert_contains "$OUT" "earlier — sminos chat fam-work -n" "and says how to read the earlier ones"
run "$SMINOS" chat -n 35 --json
assert_equals "$(printf '%s\n' "$OUT" | grep -c '"text": "entry ')" 35 "chat -n reaches back past the unread window"
assert_contains "$OUT" '"text": "entry 1"' "to the earliest message"

# ---- projects and the log -----------------------------------------------------
# A project is named by a committed .smns, or by its owning repository; what
# crosses sessions is an event in the project's append-only log, one file per
# writer, and delivery is the deliverer's own record (spec 2026-10-13, M1).
echo "projects and the log:"
export SMINOS_HOME="$TEST_ROOT/project-registry"
mkdir -m 700 "$SMINOS_HOME"
rm -f "$HOME/.claude/sessions/"*.json
unset CLAUDE_CODE_SESSION_ID
gitq() { git -c user.name=t -c user.email=t@t -c init.defaultBranch=main "$@"; }
# Each member gets an inbox of its own, so a test can tell who received what.
start_inbox() { # name
  python3 "$SCRIPT_DIR/inbox_standin.py" "$TEST_ROOT/in-$1.sock" "$TEST_ROOT/in-$1.received" &
  EXTRA_PIDS+=("$!"); disown "$!"
  for _ in $(seq 1 50); do [ -S "$TEST_ROOT/in-$1.sock" ] && break; sleep 0.05; done
  : > "$TEST_ROOT/in-$1.received"
}
live_peer() { # name session status
  printf '{"pid":%s,"sessionId":"%s","name":"%s","status":"%s","messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$2" "$1" "$3" "$TEST_ROOT/in-$1.sock" > "$HOME/.claude/sessions/pl-$1.json"
}
inbox() { cat "$TEST_ROOT/in-$1.received"; }
# A frame's text inside the engine's peer envelope sminos wraps it in, less
# a peer's reply line (test-bridge-control.sh pins both).
UNWRAP='import re
def unwrap(c):
    m = re.match(r"<cross-session-message[^>\n]*>\n([\s\S]*)\n</cross-session-message>$", c)
    return re.sub(r"\n\[To reply, run in Bash: [^\n]*\]$", "", m.group(1)) if m else c
'
frames() { # name → each frame the inbox received, decoded, newlines shown as " / "
  python3 -c "$UNWRAP"'
import json, sys
for l in open(sys.argv[1]):
    if l.strip():
        print(unwrap(json.loads(l)["message"]["content"]).replace("\n", " / "))' "$TEST_ROOT/in-$1.received" 2>/dev/null || true
}
bodies() { # name → each received frame's text below its header line, one frame a line
  python3 -c "$UNWRAP"'
import json, sys
for l in open(sys.argv[1]):
    if l.strip():
        print(unwrap(json.loads(l)["message"]["content"]).split("\n", 1)[-1])' "$TEST_ROOT/in-$1.received" 2>/dev/null || true
}
run_in() { # dir cmd... — run, from another directory
  local dir="$1"; shift
  set +e; OUT="$(cd "$dir" && "$@" 2>&1)"; RC=$?; set -e
}
smns_id() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["project"])' "$1/.smns"; }
log_of() { cat "$SMINOS_HOME/projects/$1/log/"*.jsonl 2>/dev/null || true; }
SMINOS_PY="$PLUGIN_ROOT/skills/sminos/scripts/sminos.py"

# Resolution: a .smns names the project; a git repository without one is a
# local project named after its owning repository; anything else is none.
PR="$TEST_ROOT/demo-repo"
mkdir -p "$PR"
gitq init -q "$PR"
cd "$PR"
run "$SMINOS" project show
assert_rc 0 "$RC" "project show resolves a plain git repository"
assert_contains "$OUT" "local-demo-repo" "a repository without .smns is the local project named after it"
mkdir -p "$TEST_ROOT/nowhere"
run "$SMINOS" project show "$TEST_ROOT/nowhere"
assert_rc 4 "$RC" "a directory in no repository and under no .smns is no project"
assert_contains "$OUT" "no project" "and says so"
run "$SMINOS" project init --name demo
assert_rc 0 "$RC" "project init writes .smns"
assert_file_exists "$PR/.smns" "the .smns lands at the repository root"
DEMO="$(smns_id "$PR")"
assert_equals "$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["name"], repr(d["remote"]))' "$PR/.smns")" "demo ''" ".smns carries the name and an empty remote"
run "$SMINOS" project init --name again
assert_rc 2 "$RC" "a second init refuses to replace the project id"
mkdir -p "$PR/deep/er"
run "$SMINOS" project show "$PR/deep/er"
assert_contains "$OUT" "$DEMO" "a subdirectory resolves to the .smns above it"
assert_contains "$OUT" "demo" "with its name"
gitq -C "$PR" add .smns
gitq -C "$PR" commit -qm smns
LR="$TEST_ROOT/plain-repo"
mkdir -p "$LR"
gitq init -q "$LR"
gitq -C "$LR" commit -q --allow-empty -m root
gitq -C "$LR" worktree add -q "$LR/.claude/worktrees/w1" -b w1
run "$SMINOS" project show "$LR/.claude/worktrees/w1"
assert_contains "$OUT" "local-plain-repo" "a linked worktree without .smns resolves to its owning repository"
gitq -C "$PR" worktree add -q "$PR/.claude/worktrees/w2" -b w2
run "$SMINOS" project show "$PR/.claude/worktrees/w2"
assert_contains "$OUT" "$DEMO" "a linked worktree carries the project by checkout"
BROKEN="$TEST_ROOT/broken-repo"
mkdir -p "$BROKEN"
gitq init -q "$BROKEN"
printf 'not json' > "$BROKEN/.smns"
run "$SMINOS" project show "$BROKEN"
assert_rc 0 "$RC" "a broken .smns is not fatal"
assert_contains "$OUT" "ignoring unreadable $BROKEN/.smns" "it is named"
assert_contains "$OUT" "local-broken-repo" "and skipped for the repository's local project"

# Members in M1 are seat records whose cwd resolves to the project.
SA=a0000001-0000-4000-8000-0000000000a1
SB=b0000002-0000-4000-8000-0000000000b2
SC=c0000003-0000-4000-8000-0000000000c3
SD=d0000004-0000-4000-8000-0000000000d4
"$SMINOS" seat add demo a --session "$SA" >/dev/null
"$SMINOS" seat add demo b --session "$SB" >/dev/null
"$SMINOS" seat add demo c --session "$SC" >/dev/null
"$SMINOS" seat add demo d --session "$SD" >/dev/null
for m in a b c; do start_inbox "$m"; done
live_peer a "$SA" idle
live_peer b "$SB" idle
live_peer c "$SC" busy
mkdir -p "$HOME/.claude/projects/pl-proj"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/pl-proj/$SD.jsonl"   # d is stopped: no process, a transcript here
printf 'short=dddd0d04\nuuid=%s\nname=d\nstate=stopped\nstatus=\ncwd=%s\n' "$SD" "$PR" > "$STUB_STATE/agents/dddd0d04"
: > "$STUB_STATE/log/calls.log"

# Acceptance 2: untagged is a record, a tag delivers, @all wakes the live.
export CLAUDE_CODE_SESSION_ID="$SA"
run "$SMINOS" say "merged #12"
assert_rc 0 "$RC" "an untagged say records"
assert_contains "$OUT" "in demo" "into the project's log"
assert_contains "$(log_of "$DEMO")" '"kind": "say", "from": "a", "to": "*", "text": "merged #12"' "an untagged say is a say to *"
assert_file_exists "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl" "the writer file is <machine>.<session>.jsonl"
assert_equals "$(inbox a)$(inbox b)$(inbox c)" "" "a say to * pushes nothing"
CLAUDE_CODE_SESSION_ID="$SB" run "$SMINOS" chat
assert_rc 0 "$RC" "a member reads the project chat"
assert_contains "$OUT" "a → *" "the chat attributes the line to its sender"
assert_contains "$OUT" "merged #12" "and carries the text"
assert_file_exists "$SMINOS_HOME/projects/$DEMO/cursors/$SB.json" "chat saves the reader's cursor"
CURSOR_BEFORE="$(cat "$SMINOS_HOME/projects/$DEMO/cursors/$SB.json")"
CLAUDE_CODE_SESSION_ID="$SB" run "$SMINOS" chat
assert_contains "$OUT" "no new messages" "a second chat has nothing above the cursor"
CLAUDE_CODE_SESSION_ID="$SB" run "$SMINOS" chat -n 5
assert_contains "$OUT" "merged #12" "chat -n tails the log"
assert_equals "$(cat "$SMINOS_HOME/projects/$DEMO/cursors/$SB.json")" "$CURSOR_BEFORE" "chat -n does not move the cursor"
run "$SMINOS" say "@b look at X"
assert_rc 0 "$RC" "a tagged say records"
assert_contains "$OUT" "b: sent" "and delivers to the live member"
assert_contains "$(inbox b)" "[sminos chat demo ${SA:0:8}:$(last_seq "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl") from a \u2192 @you]" "the frame names project, event id, sender, and @you"
assert_contains "$(inbox b)" "look at X" "the frame carries the text"
assert_equals "$(inbox c)" "" "a tag reaches only its recipient"
assert_contains "$(cat "$SMINOS_HOME/projects/$DEMO/delivered/$SB.json")" "\"testhost/$SA\": {\"settled\": $(last_seq "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl")" "delivery is the deliverer's record, settled per writer"
assert_not_contains "$(log_of "$DEMO")" '"delivered"' "the log is never rewritten with outcomes"
run "$SMINOS" say "@all rebase in progress"
assert_rc 0 "$RC" "an @all records"
assert_contains "$(inbox b)" "\u2192 @all" "@all wakes an idle member"
assert_contains "$(inbox b)" "rebase in progress" "with the text"
assert_contains "$(inbox c)" "rebase in progress" "@all reaches a busy member"
assert_not_contains "$(cat "$STUB_STATE/log/calls.log")" "--resume $SD" "@all resumes no stopped member"
assert_equals "$(inbox a)" "" "@all is never delivered to its sender"
assert_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl")" '"wake": true' "@all is recorded with wake"
# A body from stdin (`-`): a quoted heredoc carries backticks, `$`, quotes and lines verbatim.
run "$SMINOS" say - <<'BODY'
@b the fix is in `parse()`; $HOME stays "as is", it's 'kept'
second line
BODY
assert_rc 0 "$RC" "a say reads its text from stdin given -"
assert_contains "$OUT" "b: sent" "and delivers it as a tag in it says"
assert_equals "$(python3 -c 'import json, sys; print(json.loads(open(sys.argv[1]).read().splitlines()[-1])["text"])' "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl")" \
  "@b the fix is in \`parse()\`; \$HOME stays \"as is\", it's 'kept'
second line" "the log keeps the text verbatim, less the heredoc's last newline"
assert_contains "$(inbox b)" 'the fix is in `parse()`' "the frame carries it as written"
run "$SMINOS" send b - <<'BODY'
see `make check` for $PATH
BODY
assert_rc 0 "$RC" "a send reads its message from stdin given -"
assert_contains "$(inbox b)" 'see `make check` for $PATH' "and delivers it verbatim"
assert_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl")" "\"alias\": \"b\"" "its audience is the live members at submission"
assert_not_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl")" "\"alias\": \"d\"" "a stopped member is not in its audience"
assert_not_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl")" "\"alias\": \"a\"" "nor is its sender"
# A member that joins after the broadcast never receives it.
SE=e0000005-0000-4000-8000-0000000000e5
unset CLAUDE_CODE_SESSION_ID
"$SMINOS" seat add demo e --session "$SE" >/dev/null
start_inbox e
live_peer e "$SE" idle
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@e welcome"
assert_contains "$(inbox e)" "welcome" "a later member is reached by a tag"
assert_not_contains "$(inbox e)" "rebase in progress" "an @all written before a member joined is never delivered to it"
# A tag to a stopped member resumes it.
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@d wake up"
assert_contains "$OUT" "d: sent (woken)" "a tag resumes a stopped member"
assert_contains "$(cat "$STUB_STATE/log/calls.log")" "--bg --resume $SD" "through its saved session"
"$CLAUDE_STUB" stop "${SD:0:8}" >/dev/null   # its woken process stopped again: d stays a stopped member
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@a hi"
assert_rc 2 "$RC" "a member cannot tag itself"
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@all @b hi"
assert_rc 2 "$RC" "@all stands alone"
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@nobody hi"
assert_rc 4 "$RC" "a tag matching no member is refused as unknown"
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "report: the @b attempt failed"
assert_not_contains "$OUT" "b:" "an @ later in the text addresses no one"
# Ambiguity: two members share an alias; #short and @short tell them apart.
SC2=c0000006-0000-4000-8000-0000000000c6
"$SMINOS" seat add other c --session "$SC2" >/dev/null
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@c hi"
assert_rc 4 "$RC" "a tag matching two members is refused"
assert_contains "$OUT" "c#c0000003" "naming the first as alias#short"
assert_contains "$OUT" "c#c0000006" "and the second"
: > "$TEST_ROOT/in-c.received"
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@c#c0000003 the busy one"
assert_rc 0 "$RC" "@name#short resolves"
assert_contains "$(inbox c)" "the busy one" "to the member it names"
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@c0000006 by short"
assert_rc 0 "$RC" "@short resolves"
assert_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl")" "\"session\": \"$SC2\"" "an address is stored as the session id"
"$SMINOS" remove other/c >/dev/null
# A quoted tag reaches a display name with spaces.
SW=f0000007-0000-4000-8000-0000000000f7
python3 - "$SMINOS_HOME/$SW.json" "$SW" "$PR" <<'PY_TWO'
import json, sys
json.dump({"uuid": sys.argv[2], "current": sys.argv[2], "alias": "two words", "name": "two words",
           "group": "demo", "status": "idle", "cwd": sys.argv[3]}, open(sys.argv[1], "w"))
PY_TWO
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say '@"two words" hello there'
assert_rc 0 "$RC" '@"two words" resolves'
assert_contains "$OUT" "two words:" "and is reported per recipient"
assert_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl")" '"alias": "two words"' "recorded with its alias"
rm -f "$SMINOS_HOME/$SW.json"

# Another project: a tag names it; a message has one destination.
P2="$TEST_ROOT/other-repo"
mkdir -p "$P2"
gitq init -q "$P2"
(cd "$P2" && "$SMINOS" project init --name other >/dev/null)
OTHER="$(smns_id "$P2")"
SX=0a000008-0000-4000-8000-0000000000a8
(cd "$P2" && "$SMINOS" seat add other x --session "$SX" >/dev/null)
start_inbox x
live_peer x "$SX" idle
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@other/x the shared plugin changed"
assert_rc 0 "$RC" "a tag into another project records"
assert_contains "$OUT" "in other" "in the destination project"
assert_contains "$(log_of "$OTHER")" "the shared plugin changed" "the message lands in the tagged project's log"
assert_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.$SA.jsonl")" \
  "\"copy\": \"$OTHER:testhost/$SA:$(last_seq "$SMINOS_HOME/projects/$OTHER/log/testhost.$SA.jsonl")\"" \
  "and is copied into the sender's own project's log, naming the event that delivers it"
assert_contains "$(inbox x)" "[sminos chat other " "the recipient's frame names its project"
assert_equals "$(grep -c "the shared plugin changed" "$TEST_ROOT/in-x.received")" 1 "the recipient receives it once"
# A copy is no message spoken in its project: b, having read the chat, is
# told of nothing unread when a tag reaches it after one.
CLAUDE_CODE_SESSION_ID="$SB" run "$SMINOS" chat
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@other/x a second change"
: > "$TEST_ROOT/in-b.received"
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@b after the copy"
assert_contains "$(inbox b)" "@b after the copy" "the next tag reaches b"
assert_not_contains "$(inbox b)" "| unread" "a copy is not counted unread in its frame"
assert_contains "$(log_of "$DEMO")" "\"text\": \"@other/x a second change\"" "though the log holds it"
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" say "@other/x @b both"
assert_rc 2 "$RC" "tags naming two projects are refused"
assert_contains "$OUT" "one message, one project" "with the reason"
assert_not_contains "$(log_of "$DEMO")$(log_of "$OTHER")" '"text": "@other/x @b both"' "and nothing is recorded"
CLAUDE_CODE_SESSION_ID="$SA" run "$SMINOS" chat other -n 5
assert_contains "$OUT" "the shared plugin changed" "the sender reads the record with chat <project>"
unset CLAUDE_CODE_SESSION_ID

# The operator: human events, --in a project by name or id.
run "$SMINOS" say "operator note"
assert_rc 0 "$RC" "the operator says in the cwd's project"
assert_contains "$(log_of "$DEMO")" '"kind": "human", "from": "human", "to": "*", "text": "operator note"' "an operator's untagged say is human to *"
run_in "$TEST_ROOT/nowhere" "$SMINOS" say "lost"
assert_rc 2 "$RC" "outside a project the operator must name one"
run_in "$TEST_ROOT/nowhere" "$SMINOS" say --in other "by name"
assert_rc 0 "$RC" "--in accepts a project name"
run_in "$TEST_ROOT/nowhere" "$SMINOS" say --in "$OTHER" "by id"
assert_rc 0 "$RC" "--in accepts a project id"
assert_contains "$(log_of "$OTHER")" '"text": "by id"' "and records there"
: > "$TEST_ROOT/in-b.received"
run "$SMINOS" say "@b from the operator"
assert_contains "$(inbox b)" "from human \u2192 @you" "an operator's tag delivers as human"
run "$SMINOS" chat
assert_rc 0 "$RC" "the operator reads the chat"
assert_file_exists "$SMINOS_HOME/projects/$DEMO/cursors/human.json" "with a cursor of its own"

# send is recorded to the one session it reaches, and never owed again.
: > "$TEST_ROOT/in-b.received"
run "$SMINOS" send demo/b "direct line"
assert_rc 0 "$RC" "send still delivers"
assert_contains "$(inbox b)" "[sminos message from human id=" "with its own frame"
assert_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.human.jsonl")" '"text": "direct line"' "send is recorded in the target's project"
assert_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.human.jsonl")" "\"session\": \"$SB\"" "addressed to its session"
OWED="$(python3 - "$SMINOS_PY" "$DEMO" "$SB" <<'PY_OWED'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
print(len(mod.owed(p, next(m for m in mod.members(p) if m.session == sys.argv[3]))))
PY_OWED
)"
assert_equals "$OWED" 0 "a sent message is settled in its recipient's delivery record"
owed_count() { # session → events owed to the seat holding it
  python3 - "$SMINOS_PY" "$DEMO" "$1" <<'PY_OWEDN'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
print(len(mod.owed(p, next(m for m in mod.members(p) if m.session == sys.argv[3]))))
PY_OWEDN
}
last_frame() { python3 -c "$UNWRAP"'
import json,sys; print(unwrap(json.loads(open(sys.argv[1]).read().splitlines()[-1])["message"]["content"]))' "$TEST_ROOT/in-$1.received"; }
DEMO_HUMAN="$SMINOS_HOME/projects/$DEMO/log/testhost.human.jsonl"
# --from signs the frame; the log keeps who sent it.
: > "$TEST_ROOT/in-b.received"
run "$SMINOS" send demo/b "signed" --from sweep
assert_contains "$(inbox b)" "[sminos message from sweep id=" "--from signs the frame"
assert_contains "$(tail -1 "$DEMO_HUMAN")" '"kind": "human", "from": "human"' "the log keeps the operator as the sender"
assert_contains "$(tail -1 "$DEMO_HUMAN")" '"via": "sweep"' "and carries the override beside it"
# A send that dies between its append and its push stays owed, and a later
# deliver_next pushes it with its own frame.
: > "$TEST_ROOT/in-b.received"
python3 - "$SMINOS_PY" "$SB" <<'PY_WINDOW'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
mod.record_send(mod.reload_seat(sys.argv[2]), "human", "", "lost in the window", "deadbeef").release()
PY_WINDOW
assert_equals "$(owed_count "$SB")" 1 "a send that died between append and push is still owed"
assert_equals "$(inbox b)" "" "and was not pushed"
python3 - "$SMINOS_PY" "$DEMO" "$SB" <<'PY_LATER' >/dev/null
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
print(mod.deliver_next(p, next(m for m in mod.members(p) if m.session == sys.argv[3])))
PY_LATER
assert_contains "$(inbox b)" "[sminos message from human id=deadbeef]" "a later deliver_next delivers it with its own frame"
assert_equals "$(owed_count "$SB")" 0 "and settles it"
# A send that follows an earlier pending event of its writer carries it first, in one push.
python3 - "$SMINOS_PY" "$DEMO" "$SB" <<'PY_PENDING'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, w = mod.find_project(sys.argv[2]), mod.writer_id()
e = mod.log_append(p, w, "human", **{"from": "human", "to": [{"session": sys.argv[3], "alias": "b"}], "text": "earlier pending"})
mod.delivered_fail(p, sys.argv[3], w, e["seq"])
PY_PENDING
: > "$TEST_ROOT/in-b.received"
run "$SMINOS" send demo/b "after pending"
assert_rc 0 "$RC" "a send behind a pending event delivers"
assert_equals "$(last_frame b | python3 -c 'import sys; c = sys.stdin.read(); print(-1 < c.find("earlier pending") < c.find("after pending"))')" True "the earlier pending event goes first, in the same push"
assert_equals "$(owed_count "$SB")" 0 "and both are settled"
# A message the log cannot hold is not sent.
chmod 400 "$DEMO_HUMAN"
: > "$TEST_ROOT/in-b.received"
run "$SMINOS" send demo/b "unrecordable"
chmod 600 "$DEMO_HUMAN"
assert_rc 1 "$RC" "a send that cannot be recorded fails"
assert_contains "$OUT" "could not be recorded" "and says why"
assert_equals "$(inbox b)" "" "and delivers nothing"
# Overlapping chat reads: an older snapshot saved last never moves a cursor back.
CURSOR_RACE="$(python3 - "$SMINOS_PY" "$DEMO" <<'PY_RACE'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, reader = mod.find_project(sys.argv[2]), "0e00000e-0000-4000-8000-00000000000e"
mod.cursor_save(p, reader, {"w/one": 5, "w/two": 2})   # the newer read saves first
mod.cursor_save(p, reader, {"w/one": 3, "w/two": 4})   # the older snapshot saves last
print(json.dumps(mod.cursor_load(p, reader), sort_keys=True))
PY_RACE
)"
assert_equals "$CURSOR_RACE" '{"w/one": 5, "w/two": 4}' "overlapping reads merge per writer, never moving a cursor back"
# A session cannot send to its own seat.
CLAUDE_CODE_SESSION_ID="$SB" run "$SMINOS" send demo/b "to myself"
assert_rc 2 "$RC" "a send to your own seat is refused"
assert_contains "$OUT" "you cannot send to yourself" "with the reason"
# A send another deliverer settled first still waits for the turn under --wait.
printf 'short=bbbb0b02\nuuid=%s\nname=b\nkind=interactive\nstate=\nstatus=idle\ncwd=%s\n' "$SB" "$PR" > "$STUB_STATE/agents/bbbb0b02"
: > "$TEST_ROOT/in-b.received"
python3 - "$SMINOS_PY" "$DEMO" "$SB" > "$TEST_ROOT/race-wait.out" 2>&1 <<'PY_RACE_WAIT' &
import argparse, importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
append = mod.log_append
def append_then_deliver(project, writer, kind, **fields):
    e = append(project, writer, kind, **fields)
    if fields.get("msg_id"):  # a concurrent deliverer gets there first
        mod.deliver_next(project, next(m for m in mod.members(project) if m.session == sys.argv[3]))
    return e
mod.log_append = append_then_deliver
mod.cmd_send(argparse.Namespace(target="demo/b", msg="raced", frm="", wait=True, session=None))
PY_RACE_WAIT
RACEW=$!
for _ in $(seq 1 100); do grep -q 'id=' "$TEST_ROOT/in-b.received" && break; sleep 0.05; done
RACE_ID="$(grep -o 'id=[0-9a-f]\{8\}' "$TEST_ROOT/in-b.received" | tail -1 | cut -d= -f2)"
sleep 0.3
if kill -0 "$RACEW" 2>/dev/null; then pass "send --wait is still waiting for the turn the other deliverer started"
else fail "send --wait is still waiting for the turn the other deliverer started"; fi
python3 - "$HOME/.claude/projects/pl-proj/$SB.jsonl" "$RACE_ID" <<'PY_TURN'
import json, sys
with open(sys.argv[1], "a") as f:
    f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "[sminos message from human id=%s]\nraced" % sys.argv[2]}}) + "\n")
    f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "RACED " + sys.argv[2]}]}}) + "\n")
PY_TURN
wait "$RACEW" || true
assert_equals "$(grep -c 'raced' "$TEST_ROOT/in-b.received")" 1 "the settled send is not pushed twice"
assert_contains "$(cat "$TEST_ROOT/race-wait.out")" "delivered by a concurrent delivery" "send says who delivered it"
assert_contains "$(cat "$TEST_ROOT/race-wait.out")" "--- reply ---" "and still prints the reply block"
assert_contains "$(cat "$TEST_ROOT/race-wait.out")" "RACED $RACE_ID" "with the turn's reply"
# On a machine cut over to its endpoint (O12 M6) an operator's send and say
# are a person's words, which only the endpoint's verdict delivers: both send
# paths (a seat's, a seatless session's) and say's fast path record the event,
# say so and push nothing — the uplink asks `words?` and delivers it
# (test_words.py) — while a session's send is a peer's and goes as today.
SENTINEL_ID="$SMINOS_HOME/daemon/identity.json"
mkdir -p "$SMINOS_HOME/daemon"
python3 - "$SENTINEL_ID" <<'PY_CUT'
import json, os, sys
with open(sys.argv[1], "w") as f:
    json.dump({"org": "org-1", "hub": "http://127.0.0.1:9", "name": "testhost", "former": {}, "ref": "machine-ref-1",
               "enrolled": "2026-10-27T00:00:00.000Z", "cutover": "2026-10-27T00:00:01.000Z", "build": "b"}, f)
os.chmod(sys.argv[1], 0o600)
PY_CUT
start_inbox sl
SSL=5e000005-0000-4000-8000-0000000000e5
printf '{"pid":%s,"sessionId":"%s","name":"sl","nameSource":"user","kind":"interactive","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$SSL" "$PR" "$TEST_ROOT/in-sl.sock" > "$HOME/.claude/sessions/pl-sl.json"
: > "$TEST_ROOT/in-b.received"
OWED_B="$(owed_count "$SB")"
NUDGE_BEFORE="$(python3 -c 'import os, sys; print(os.stat(sys.argv[1]).st_mtime_ns if os.path.exists(sys.argv[1]) else 0)' "$SMINOS_HOME/daemon/nudge")"
run_in "$PR" "$SMINOS" send demo/b "words held for b"
assert_rc 0 "$RC" "on a cut-over machine an operator's send to a seat exits 0"
assert_contains "$OUT" "for b; the endpoint decides its delivery" "saying it is recorded and the endpoint decides its delivery"
assert_contains "$OUT" "recorded testhost/human:" "naming the event"
assert_equals "$(inbox b)" "" "and pushing nothing"
assert_equals "$(owed_count "$SB")" "$((OWED_B + 1))" "the send stays owed to b"
assert_contains "$(tail -1 "$DEMO_HUMAN")" '"text": "words held for b"' "recorded in the project's log"
assert_equals "$(python3 -c 'import os, sys; print(os.stat(sys.argv[1]).st_mtime_ns > int(sys.argv[2]))' "$SMINOS_HOME/daemon/nudge" "$NUDGE_BEFORE")" True \
  "and the daemon nudged, whose uplink asks"
run_in "$PR" "$SMINOS" send sl "words held for a seatless session"
assert_rc 0 "$RC" "an operator's send to a seatless session exits 0"
assert_contains "$OUT" "for sl; the endpoint decides its delivery" "recorded alike"
assert_equals "$(inbox sl)" "" "and pushing nothing"
assert_equals "$(owed_count "$SSL")" 1 "the send stays owed to it"
run_in "$PR" "$SMINOS" say "@b a say held for b"
assert_rc 0 "$RC" "an operator's say exits 0"
assert_contains "$OUT" "b: recorded; the endpoint decides its delivery" "say's fast path leaves it to the endpoint"
assert_equals "$(inbox b)" "" "and pushes nothing"
run_in "$PR" "$SMINOS" chat demo -n 3
assert_contains "$OUT" "a say held for b" "chat shows what is held, recorded"
python3 - "$SMINOS_PY" "$DEMO" "$SB" > "$TEST_ROOT/cut-deliver.out" <<'PY_HELD'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
r = mod.deliver_next(p, next(m for m in mod.members(p) if m.session == sys.argv[3]))
print(r["delivered"], [(e["writer"], e["text"]) for e in r["gated"]])
PY_HELD
assert_contains "$(cat "$TEST_ROOT/cut-deliver.out")" "0 [('testhost/human', 'words held for b')]" \
  "the daemon's delivery leaves the writer owed for the endpoint, at its first held event"
assert_equals "$(inbox b)" "" "nothing pushed by it either"
CLAUDE_CODE_SESSION_ID="$SA" run_in "$PR" "$SMINOS" send demo/b "a peer's send"
assert_rc 0 "$RC" "a session's send to a seat exits 0"
assert_contains "$(inbox b)" "a peer's send" "a session's send is a peer's: pushed as today"
# The earlier events a session's send carries to a seat are checked against the
# revocation set as every deliverer checks them: one signed by a revoked key is
# marked and left out, and with the set unreadable a signed one holds the send.
signed_by_a() { # text keyId... → appended to a's writer, to b, each carrying a machine signer
  python3 - "$SMINOS_PY" "$DEMO" "$SA" "$SB" "$@" <<'PY_SIGNED'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
writer = mod.writer_id(sys.argv[3])
seq = max([e["seq"] for e in mod.log_read(p) if e["writer"] == writer] or [0])
with open(mod.writer_path(p, writer), "a") as f:
    for n, (text, key) in enumerate(zip(sys.argv[5::2], sys.argv[6::2]), 1):
        f.write(json.dumps({"ts": "2026-10-27T01:00:00.000Z", "writer": writer, "seq": seq + n, "kind": "say",
                            "from": "a", "to": [{"session": sys.argv[4], "alias": "b"}], "text": text,
                            "verified": {"signer": {"kind": "machine", "keyId": key}, "owners": []}}) + "\n")
PY_SIGNED
}
OWED_B="$(owed_count "$SB")"
signed_by_a "signed by a revoked key" k-gone "signed and kept" k-kept
printf '{"version": 3, "devices": [], "members": [], "keys": ["k-gone"]}\n' > "$SMINOS_HOME/daemon/revoked.json"
: > "$TEST_ROOT/in-b.received"
CLAUDE_CODE_SESSION_ID="$SA" run_in "$PR" "$SMINOS" send demo/b "after a revoked one"
assert_rc 0 "$RC" "a session's send behind a revoked event exits 0"
assert_contains "$(inbox b)" "after a revoked one" "the send is pushed"
assert_contains "$(inbox b)" "signed and kept" "with the valid earlier event"
assert_not_contains "$(inbox b)" "signed by a revoked key" "and without the revoked one"
assert_equals "$(owed_count "$SB")" "$OWED_B" "all three leave b's owed events"
signed_by_a "signed, set unreadable" k-kept
printf '{not json' > "$SMINOS_HOME/daemon/revoked.json"
: > "$TEST_ROOT/in-b.received"
CLAUDE_CODE_SESSION_ID="$SA" run_in "$PR" "$SMINOS" send demo/b "behind an unclearable one"
assert_rc 0 "$RC" "a session's send behind an event the set cannot clear exits 0"
assert_contains "$OUT" "for b; it waits behind" "saying it is recorded and what it waits behind"
assert_equals "$(inbox b)" "" "and pushing nothing"
assert_equals "$(owed_count "$SB")" "$((OWED_B + 2))" "both stay owed"
rm -f "$SMINOS_HOME/daemon/revoked.json"
# Back to a machine not cut over: what was held is delivered as it always was.
rm -f "$SENTINEL_ID"
python3 - "$SMINOS_PY" "$DEMO" "$SB" "$SSL" >/dev/null <<'PY_FLUSH'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
for sid in sys.argv[3:]:
    mod.deliver_next(p, next(m for m in mod.members(p) if m.session == sid))
PY_FLUSH
assert_contains "$(inbox b)" "words held for b" "a machine not cut over delivers the held send"
assert_contains "$(inbox sl)" "words held for a seatless session" "and the seatless one"
assert_equals "$(owed_count "$SB")" 0 "settling them"
rm -f "$HOME/.claude/sessions/pl-sl.json"
# A pending @all is settled, not replayed, when a send resumes a stopped member.
python3 - "$SMINOS_PY" "$DEMO" "$SB" <<'PY_WAKE'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, w = mod.find_project(sys.argv[2]), mod.writer_id()
e = mod.log_append(p, w, "human", **{"from": "human", "to": [{"session": sys.argv[3], "alias": "b"}],
                                    "text": "@all stale broadcast", "wake": True})
mod.delivered_fail(p, sys.argv[3], w, e["seq"])  # it failed while b was live
PY_WAKE
mv "$HOME/.claude/sessions/pl-b.json" "$TEST_ROOT/pl-b.json.aside"   # b stops
: > "$STUB_STATE/log/calls.log"
run "$SMINOS" send demo/b "after a broadcast"
assert_rc 0 "$RC" "a send to a stopped member behind a pending @all delivers"
assert_contains "$OUT" "sent to demo/b (woken)" "by waking it"
assert_contains "$(cat "$STUB_STATE/wake/inputs/$SB" 2>/dev/null)" "after a broadcast" "the push after the wake carries the send"
assert_not_contains "$(cat "$STUB_STATE/wake/inputs/$SB" 2>/dev/null)" "stale broadcast" "but not the broadcast a stopped member is never woken for"
assert_equals "$(owed_count "$SB")" 0 "the broadcast is settled by passing"
"$CLAUDE_STUB" stop "${SB:0:8}" >/dev/null   # the woken process stopped: b is its inbox stand-in again
mv "$TEST_ROOT/pl-b.json.aside" "$HOME/.claude/sessions/pl-b.json"
rm -f "$STUB_STATE/agents/bbbb0b02"

# The merged display: per-writer streams in seq order, heads by (ts, writer).
MERGE="$SMINOS_HOME/projects/merge-test"
mkdir -p "$MERGE/log"
printf '{"project": "merge-test", "name": "merge", "remote": "", "root": "/nowhere"}\n' > "$MERGE/project.json"
python3 - "$MERGE/log" <<'PY_MERGE'
import json, os, sys
d = sys.argv[1]
def w(name, events):
    with open(os.path.join(d, name), "w") as f:
        for e in events:
            f.write((e if isinstance(e, str) else json.dumps(e)) + "\n")
w("h1.w1.jsonl", [
    {"ts": "2026-10-13T08:00:01.000Z", "writer": "h1/w1", "seq": 1, "kind": "human", "from": "w1", "to": "*", "text": "w1-1"},
    {"ts": "2026-10-13T08:00:04.000Z", "writer": "h1/w1", "seq": 2, "kind": "human", "from": "w1", "to": "*", "text": "w1-2"},
    "not json at all",
    {"ts": "2026-10-13T08:00:02.000Z", "writer": "h1/w1", "seq": 3, "kind": "human", "from": "w1", "to": "*", "text": "w1-3 clock stepped back"}])
w("h2.w2.jsonl", [
    {"ts": "2026-10-13T08:00:03.000Z", "writer": "h2/w2", "seq": 1, "kind": "human", "from": "w2", "to": "*", "text": "w2-1"}])
PY_MERGE
run "$SMINOS" chat merge -n 10 --json
assert_equals "$(printf '%s\n' "$OUT" | python3 -c 'import json,sys; print(" ".join(json.loads(l)["text"].split()[0] for l in sys.stdin if l.strip()))')" \
  "w1-1 w2-1 w1-2 w1-3" "two writers interleave by ts while one writer keeps seq order under a backwards ts"
run "$SMINOS" chat merge --since 2026-10-13T08:00:03Z --json
assert_equals "$(printf '%s\n' "$OUT" | grep -c '"text"')" 2 "chat --since reads from a time"

# Appends: seq under the file lock, a torn or malformed line skipped and never rewritten.
HUMAN_LOG="$SMINOS_HOME/projects/$DEMO/log/testhost.human.jsonl"
LAST_SEQ="$(tail -1 "$HUMAN_LOG" | python3 -c 'import json,sys; print(json.load(sys.stdin)["seq"])')"
printf '%s\n%s' 'garbage line' '{"ts":"x","seq":' >> "$HUMAN_LOG"
run "$SMINOS" say "after a torn append"
assert_rc 0 "$RC" "a say after a torn append records"
assert_contains "$(tail -1 "$HUMAN_LOG")" "\"seq\": $((LAST_SEQ + 1))" "seq follows the last well-formed line"
assert_contains "$(cat "$HUMAN_LOG")" "garbage line" "a malformed line is never rewritten"
"$SMINOS" say "parallel one" >/dev/null & p1=$!
"$SMINOS" say "parallel two" >/dev/null & p2=$!
wait "$p1"; wait "$p2"
assert_equals "$(tail -2 "$HUMAN_LOG" | python3 -c 'import json,sys; print(sorted(json.loads(l)["seq"] for l in sys.stdin))')" \
  "[$((LAST_SEQ + 2)), $((LAST_SEQ + 3))]" "two concurrent appends take distinct consecutive seqs"
assert_equals "$(tail -1 "$HUMAN_LOG" | python3 -c 'import json,re,sys; print(bool(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", json.load(sys.stdin)["ts"])))')" True "ts is ISO-8601 UTC with milliseconds"
BATCH="$(python3 - "$SMINOS_PY" "$DEMO" <<'PY_BATCH'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, w = mod.find_project(sys.argv[2]), "testhost/0d00000d-0000-4000-8000-00000000000d"
spans = [{"kind": "message", "src": "r1#0", "text": "one"}, {"kind": "message", "src": "r1#1", "text": "two"}]
first = mod.log_append_batch(p, w, spans)
again = mod.log_append_batch(p, w, spans + [{"kind": "message", "src": "r2#0", "text": "three"}])
plain = mod.log_append_batch(p, w, [{"kind": "status", "text": "no src"}, {"kind": "status", "text": "nor here"}])
print([e["seq"] for e in first], [e["seq"] for e in again], [e["seq"] for e in plain])
PY_BATCH
)"
assert_equals "$BATCH" "[1, 2] [3] [4, 5]" "a batch drops the events whose src the file holds, and never one without a src"
QA="$(python3 - "$SMINOS_PY" "$DEMO" <<'PY_QA'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, w = mod.find_project(sys.argv[2]), "testhost/0f00000f-0000-4000-8000-00000000000f"
question = {"kind": "question", "src": "toolu_1", "text": ["Pick?"], "choices": ["a", "b"]}
answered = {"kind": "answered", "src": "toolu_1", "text": "a"}
print(len(mod.log_append_batch(p, w, [question])), len(mod.log_append_batch(p, w, [answered])),
      len(mod.log_append_batch(p, w, [question, answered])))
PY_QA
)"
assert_equals "$QA" "1 1 0" "an answer shares its question's src and is still appended, once"

# Delivery settles in order per writer: event 10 failing holds back event 11.
DELIVERY_TEST="$TEST_ROOT/deliver_test.py"
cat > "$DELIVERY_TEST" <<'PY_DELIVER'
import importlib.util, json, os, sys, time
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
project, seat_id, mode, record = mod.find_project(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
member = next(m for m in mod.members(project) if m.session == seat_id)
down = os.path.join(os.path.dirname(record), "push-down")
def fake_push(member, text, tagged, session=None, event=None, project=None):
    body = text.split("\n", 1)[1]
    time.sleep(0.05)
    if body == "ten" and os.path.exists(down):
        if mode == "once":
            os.unlink(down)  # the next attempt succeeds
        with open(record, "a") as f:
            f.write("fail:%s\n" % body)
        return "failed:simulated"
    with open(record, "a") as f:
        f.write("sent:%s\n" % body)
    return "sent"
mod.push_member = fake_push
# The push's own mechanics: the hold and the wake (T2's M3) out of the way, g a session pushed to.
mod.hold_now = lambda session: ""
mod.wake_member = lambda *a, **k: ("", None)
print(json.dumps({k: v for k, v in mod.deliver_next(project, member).items() if k != "outcomes"}))
PY_DELIVER
SG=09000009-0000-4000-8000-000000000009
"$SMINOS" seat add demo g --session "$SG" >/dev/null
W10=0c00000c-0000-4000-8000-00000000000c
python3 - "$SMINOS_PY" "$DEMO" "$W10" <<'PY_FILL'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
for _ in range(9):
    mod.log_append(p, mod.writer_id(sys.argv[3]), "say", **{"from": "k", "to": "*", "text": "filler"})
PY_FILL
REC="$TEST_ROOT/deliver.log"
: > "$REC"; touch "$TEST_ROOT/push-down"
append_g() { python3 - "$SMINOS_PY" "$DEMO" "$W10" "$SG" "$1" <<'PY_APPEND'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
e = mod.log_append(p, mod.writer_id(sys.argv[3]), "say", **{"from": "k", "to": [{"session": sys.argv[4], "alias": "g"}], "text": sys.argv[5]})
print(e["seq"])
PY_APPEND
}
assert_equals "$(append_g ten)" 10 "the failing event is the writer's event 10"
assert_equals "$(python3 "$DELIVERY_TEST" "$SMINOS_PY" "$DEMO" "$SG" sticky "$REC")" '{"delivered": 0, "pending": 1}' "a failed push leaves the event pending"
assert_equals "$(append_g eleven)" 11 "the next event is 11"
assert_equals "$(python3 "$DELIVERY_TEST" "$SMINOS_PY" "$DEMO" "$SG" sticky "$REC")" '{"delivered": 0, "pending": 2}' "11 waits while 10 still fails"
assert_equals "$(tr '\n' ' ' < "$REC")" "fail:ten fail:ten " "11 is never pushed before 10"
assert_contains "$(cat "$SMINOS_HOME/projects/$DEMO/delivered/$SG.json")" '"pending": 10, "attempts": 2' "the record keeps the pending event and its attempts"
rm -f "$TEST_ROOT/push-down"
assert_equals "$(python3 "$DELIVERY_TEST" "$SMINOS_PY" "$DEMO" "$SG" sticky "$REC")" '{"delivered": 2, "pending": 0}' "a later attempt delivers both"
assert_equals "$(tr '\n' ' ' < "$REC")" "fail:ten fail:ten sent:ten sent:eleven " "in order"
assert_equals "$(python3 "$DELIVERY_TEST" "$SMINOS_PY" "$DEMO" "$SG" sticky "$REC")" '{"delivered": 0, "pending": 0}' "nothing is delivered twice"
# The same, with the sender's fast path and a daemon tick (two deliver_next) at once.
"$SMINOS" seat add demo h --session 0a00000a-0000-4000-8000-00000000000a >/dev/null
SH=0a00000a-0000-4000-8000-00000000000a
python3 - "$SMINOS_PY" "$DEMO" "$SH" <<'PY_FILL2'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
w = "testhost/0b00000b-0000-4000-8000-00000000000b"
for text in ["ten", "eleven", "twelve"]:
    mod.log_append(p, w, "say", **{"from": "k", "to": [{"session": sys.argv[3], "alias": "h"}], "text": text})
PY_FILL2
: > "$REC"; touch "$TEST_ROOT/push-down"
python3 "$DELIVERY_TEST" "$SMINOS_PY" "$DEMO" "$SH" once "$REC" >/dev/null & d1=$!
python3 "$DELIVERY_TEST" "$SMINOS_PY" "$DEMO" "$SH" once "$REC" >/dev/null & d2=$!
wait "$d1"; wait "$d2"
python3 "$DELIVERY_TEST" "$SMINOS_PY" "$DEMO" "$SH" once "$REC" >/dev/null
assert_equals "$(grep '^sent:' "$REC" | tr '\n' ' ')" "sent:ten sent:eleven sent:twelve " "concurrent deliverers push each event once, in writer order"
assert_equals "$(head -1 "$REC")" "fail:ten" "the first attempt at 10 failed and held 11 back"
# The same through the real mechanisms: a writer's event 10 fails in its own
# fast path (a resume that does not launch); then its event 11 goes out on
# the sender's fast path while a real `daemon tick` delivers at once. (The
# in-process race above stays: it stages a failure inside the race itself.)
SQ=0d00000d-0000-4000-8000-00000000000d
WQ=0e00000e-0000-4000-8000-00000000000e
"$SMINOS" seat add demo q --session "$SQ" >/dev/null
mkdir -p "$HOME/.claude/projects/q-proj"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/q-proj/$SQ.jsonl"   # q is stopped: a tag resumes it
python3 - "$SMINOS_PY" "$DEMO" "$WQ" <<'PY_FILLQ'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
for _ in range(9):
    mod.log_append(p, mod.writer_id(sys.argv[3]), "say", **{"from": "w", "to": "*", "text": "filler"})
PY_FILLQ
STUB_FAIL_BG=1 CLAUDE_CODE_SESSION_ID="$WQ" run "$SMINOS" say "@q ten"
assert_contains "$OUT" "q: recorded and held: the session is stopped and is not woken: waking it failed" "event 10 is held in the fast path: the wake does not launch"
assert_contains "$(tail -1 "$SMINOS_HOME/projects/$DEMO/log/testhost.$WQ.jsonl")" '"seq": 10, "kind": "say"' "it is the writer's event 10"
start_inbox q
live_peer q "$SQ" idle
CLAUDE_CODE_SESSION_ID="$WQ" "$SMINOS" say "@q eleven" > "$TEST_ROOT/q-say.out" 2>&1 & qs=$!
"$SMINOS" daemon tick > "$TEST_ROOT/q-tick.out" 2>&1 & qt=$!
set +e; wait "$qs"; QS_RC=$?; wait "$qt"; QT_RC=$?; set -e
assert_rc 0 "$QS_RC" "the sender's say exits 0"
assert_rc 0 "$QT_RC" "the concurrent daemon tick exits 0"
assert_contains "$(cat "$TEST_ROOT/q-tick.out")" "demo: reconciled" "and ticked the project"
assert_not_contains "$(cat "$TEST_ROOT/q-tick.out")" "failed" "reporting no failure (its delivery count may be 0: the fast path may win)"
assert_equals "$(bodies q | grep -e '^@q ten$' -e '^@q eleven$' | tr '\n' ' ')" "@q ten @q eleven " \
  "with the fast path and a daemon tick at once, 10 and 11 each arrive once, 11 never before 10"
assert_equals "$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1]))[sys.argv[2]]; print(d["settled"], d["pending"])' \
  "$SMINOS_HOME/projects/$DEMO/delivered/$SQ.json" "testhost/$WQ")" "11 None" "and both are settled"
rm -f "$HOME/.claude/sessions/pl-q.json"

# attach adopts the existing log/; an unreachable remote is not an error.
P3="$TEST_ROOT/remote-repo"
mkdir -p "$P3"
gitq init -q "$P3"
(cd "$P3" && "$SMINOS" project init --name mirrored --remote "$TEST_ROOT/no-such-remote.git" >/dev/null)
MIRRORED="$(smns_id "$P3")"
(cd "$P3" && "$SMINOS" say "before attach" >/dev/null)
run_in "$P3" "$SMINOS" project attach
assert_rc 0 "$RC" "attach with an unreachable remote succeeds"
assert_contains "$OUT" "the daemon" "and says the first sync is left to the daemon"
assert_contains "$(log_of "$MIRRORED")" "before attach" "attach preserves the local log"
assert_contains "$(git -C "$SMINOS_HOME/projects/$MIRRORED/log" log --oneline 2>&1)" "attach" "the existing log is the first commit"
assert_contains "$(git -C "$SMINOS_HOME/projects/$MIRRORED/log" ls-files)" "testhost.human.jsonl" "the writer files are committed"
assert_not_contains "$(git -C "$SMINOS_HOME/projects/$MIRRORED/log" ls-files)" ".lock" "lock files are never committed"
assert_equals "$(git -C "$SMINOS_HOME/projects/$MIRRORED/log" remote get-url origin)" "$TEST_ROOT/no-such-remote.git" "the remote is added"
# A remote that already carries another machine's history is integrated.
BARE="$TEST_ROOT/smns-remote.git"
gitq init -q --bare "$BARE"
SEED="$TEST_ROOT/seed"
gitq clone -q "$BARE" "$SEED" 2>/dev/null
printf '{"ts": "2026-10-13T08:00:00.000Z", "writer": "h9/human", "seq": 1, "kind": "human", "from": "human", "to": "*", "text": "from h9"}\n' > "$SEED/h9.human.jsonl"
gitq -C "$SEED" add h9.human.jsonl
gitq -C "$SEED" commit -qm "h9"
gitq -C "$SEED" push -q origin HEAD:main 2>/dev/null
python3 - "$P3/.smns" "$BARE" <<'PY_REMOTE'
import json, sys
d = json.load(open(sys.argv[1])); d["remote"] = sys.argv[2]; json.dump(d, open(sys.argv[1], "w"))
PY_REMOTE
run_in "$P3" "$SMINOS" project attach
assert_rc 0 "$RC" "attach to a populated remote succeeds"
assert_file_exists "$SMINOS_HOME/projects/$MIRRORED/log/h9.human.jsonl" "the remote's writer files arrive"
assert_contains "$(log_of "$MIRRORED")" "before attach" "beside the local ones (unrelated histories integrated)"
run_in "$P3" "$SMINOS" chat -n 10
assert_contains "$OUT" "from h9" "the merged log reads both machines"
run_in "$PR" "$SMINOS" project attach
assert_rc 2 "$RC" "attach of a project without a remote is refused"
chmod 500 "$SMINOS_HOME/projects/$MIRRORED/log/.git"
run_in "$P3" "$SMINOS" project attach
chmod 700 "$SMINOS_HOME/projects/$MIRRORED/log/.git"
assert_rc 1 "$RC" "a git step that fails ends the attach"
assert_contains "$OUT" "git config user.name in" "naming the step that failed"

# migrate imports the former per-host family chats as legacy writers.
HOST_ID="$SA"
mkdir -p "$SMINOS_HOME/chats"
python3 - "$SMINOS_HOME/chats/$HOST_ID.jsonl" <<'PY_CHATS'
import json, sys
rows = [{"id": 1, "ts": "2026-09-26T05:00:00Z", "from": "b", "to": ["a"], "mode": "host", "text": "old report", "delivered": {"a": "sent"}},
        {"id": 2, "ts": "2026-09-26T05:00:01Z", "from": "a", "to": ["b"], "mode": "tagged", "text": "@b old tag", "delivered": {"b": "sent"}},
        {"id": 3, "ts": "2026-09-26T05:00:02Z", "from": "human", "to": ["a", "b"], "mode": "operator", "text": "old operator", "delivered": {}},
        {"id": 4, "ts": "2026-09-26T05:00:03Z", "from": "a", "to": ["gone"], "mode": "tagged", "text": "@gone hello", "delivered": {}}]
with open(sys.argv[1], "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
PY_CHATS
run "$SMINOS" migrate
assert_rc 0 "$RC" "migrate runs"
assert_contains "$OUT" "imported 1 family chat" "and reports the import"
LEGACY="$SMINOS_HOME/projects/$DEMO/log/legacy.$HOST_ID.jsonl"
assert_file_exists "$LEGACY" "a family chat becomes the legacy writer's file in the host's project"
assert_file_absent "$SMINOS_HOME/chats/$HOST_ID.jsonl" "the chat file is set aside once imported"
assert_contains "$(cat "$LEGACY")" '"ts": "2026-09-26T05:00:01.000Z", "writer": "legacy/'"$HOST_ID"'", "seq": 2, "kind": "say", "from": "a", "to": [{"session": "'"$SB"'", "alias": "b"}]' "a tag is resolved against the seats to a session"
assert_contains "$(cat "$LEGACY")" '"kind": "human", "from": "human", "to": "*", "text": "old operator"' "an operator line imports as human to *"
assert_contains "$(cat "$LEGACY")" '"to": "*", "text": "@gone hello"' "an unresolvable tag stays as text"
assert_not_contains "$(cat "$LEGACY")" '"delivered"' "the old delivery maps are not imported"
run "$SMINOS" migrate
assert_not_contains "$OUT" "imported" "the import runs once"
OWED_LEGACY="$(python3 - "$SMINOS_PY" "$DEMO" "$SB" <<'PY_OWED2'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
print(sum(1 for e in mod.owed(p, next(m for m in mod.members(p) if m.session == sys.argv[3])) if e["writer"].startswith("legacy/")))
PY_OWED2
)"
assert_equals "$OWED_LEGACY" 0 "imported history is never delivered again"
run "$SMINOS" chat -n 100
assert_contains "$OUT" "old tag" "imported lines read in the project chat"
# The previous CLI appends to a chat under chats/<host-seat-id>.lock: an import
# waits for it, so a line appended meanwhile is imported, never archived alone.
printf '{"id":1,"ts":"2026-09-26T06:00:00Z","from":"b","to":[],"mode":"broadcast","text":"before the append"}\n' > "$SMINOS_HOME/chats/$SB.jsonl"
rm -f "$TEST_ROOT/held" "$TEST_ROOT/release"
python3 - "$SMINOS_HOME/chats/$SB" "$TEST_ROOT/held" "$TEST_ROOT/release" <<'PY_OLDCLI' & holder=$!
import fcntl, json, os, sys, time
with open(sys.argv[1] + ".lock", "a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    open(sys.argv[2], "w").close()
    while not os.path.exists(sys.argv[3]) and os.path.isdir(os.path.dirname(sys.argv[3])):   # ends with its run's directory
        time.sleep(0.05)
    with open(sys.argv[1] + ".jsonl", "a") as f:
        f.write(json.dumps({"id": 2, "ts": "2026-09-26T06:00:01Z", "from": "a", "to": [], "mode": "broadcast",
                            "text": "appended under the lock", "delivered": {}}) + "\n")
PY_OLDCLI
for _ in $(seq 1 100); do [ -f "$TEST_ROOT/held" ] && break; sleep .05; done
"$SMINOS" migrate > "$TEST_ROOT/migrate-wait.out" 2>&1 & migrating=$!
sleep 0.5
touch "$TEST_ROOT/release"; wait "$holder"; wait "$migrating"
assert_equals "$(grep -c '"kind"' "$SMINOS_HOME/projects/$DEMO/log/legacy.$SB.jsonl" 2>/dev/null || true)" "2" \
  "a line the previous CLI appends while the import waits for the chat's lock is imported"
assert_equals "$(grep -c '"id"' "$SMINOS_HOME/chats/$SB.jsonl.imported" 2>/dev/null || true)" "2" "the archive holds the same lines"
cd "$WORK"
rm -f "$HOME/.claude/sessions/pl-"*.json

# ---- the project family ---------------------------------------------------------
# Members are derived: a session whose latest joined/retired is joined, plus, on
# this machine, every live harness session and every seat in the project, joined
# into the log on sight. There is no host and no tree: a spawn records its
# spawner as provenance and nothing more (spec 2026-10-13, M2).
echo "the project family:"
export SMINOS_HOME="$TEST_ROOT/pf-registry"
mkdir -m 700 "$SMINOS_HOME"
rm -f "$HOME/.claude/sessions/"*.json
unset CLAUDE_CODE_SESSION_ID
R="$TEST_ROOT/pf-repo"
mkdir -p "$R/deep"
gitq init -q "$R"
(cd "$R" && "$SMINOS" project init --name pfdemo >/dev/null)
gitq -C "$R" add .smns
gitq -C "$R" commit -qm smns
PF="$(smns_id "$R")"
PFLOG="$SMINOS_HOME/projects/$PF/log"
pf_peer() { # name session status [nameSource] [cwd] [pid] — a live harness session with an inbox of its own
  [ -S "$TEST_ROOT/in-$1.sock" ] || start_inbox "$1"
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"%s","kind":"interactive","status":"%s","cwd":"%s","messagingSocketPath":"%s"}\n' \
    "${6:-$SOCK_PID}" "$2" "$1" "${4:-derived}" "$3" "${5:-$R}" "$TEST_ROOT/in-$1.sock" > "$HOME/.claude/sessions/pf-$1.json"
}
events_of() { # session → its own writer file's events as "kind[:reason]" words
  python3 -c 'import json, sys
for l in open(sys.argv[1]):
    e = json.loads(l)
    print(e["kind"] + (":" + e["reason"] if e.get("reason") else ""), end=" ")' "$PFLOG/testhost.$1.jsonl" 2>/dev/null || true
}
json_row() { # alias field [project] → that field of the alias's row in list --json
  "$SMINOS" list ${3:-} --json | python3 -c 'import json, sys
rows = [d for d in json.load(sys.stdin) if d["alias"] == sys.argv[1]]
v = rows[0].get(sys.argv[2]) if rows else "<no row>"
print(v if isinstance(v, str) else json.dumps(v))' "$1" "$2"
}
# The Stop / SessionStart hook, run as the harness runs it: one JSON payload on stdin.
HOOK="$PLUGIN_ROOT/hooks/smns-record.sh"
# HOOK_OUT is everything it printed (the harness would inject a SessionStart
# hook's stdout as context), HOOK_RC its exit code.
hook_run() { # event session cwd transcript [source]
  set +e
  HOOK_OUT="$(printf '{"session_id":"%s","transcript_path":"%s","cwd":"%s","hook_event_name":"%s","source":"%s"}' \
    "$2" "$4" "$3" "$1" "${5:-}" | CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" "$HOOK" 2>&1)"
  HOOK_RC=$?
  set -e
}
cd "$R"

# Acceptance 1: two interactive sessions in the project list under its name,
# with their state words, no seat add run.
IA=1a000001-0000-4000-8000-00000000001a
IB=1b000002-0000-4000-8000-00000000001b
pf_peer ia "$IA" idle user
pf_peer ib "$IB" busy derived "$R/deep"
run "$SMINOS" list
assert_rc 0 "$RC" "list in a project with two interactive sessions exits 0"
assert_equals "$(printf '%s\n' "$OUT" | head -1)" "pfdemo" "list prints the project's heading"
assert_contains "$OUT" "  ia [${IA:0:8}]  interactive  idle" "a seat-less interactive session lists with its short, kind and state word"
assert_contains "$OUT" "  ib [${IB:0:8}]  interactive  busy" "so does one working in a subdirectory of the project"
assert_equals "$(events_of "$IA")" "joined " "the first list joins a live session into the log"
assert_contains "$(cat "$PFLOG/testhost.$IA.jsonl")" '"name_source": "user"' "with the harness's name source"
assert_contains "$(cat "$PFLOG/testhost.$IA.jsonl")" '"seat": "", "by": ""' "seat-less and spawned by no one"
run "$SMINOS" list
assert_equals "$(events_of "$IA")" "joined " "reconciliation is idempotent: a second list joins nothing"
run_in "$TEST_ROOT/nowhere" "$SMINOS" list
assert_contains "$OUT" "pfdemo" "from a directory that is no project, list shows every project"
pf_peer outsider 1c000003-0000-4000-8000-00000000001c idle derived "$TEST_ROOT/nowhere"
run "$SMINOS" list --all
assert_not_contains "$OUT" "outsider" "a session in no project is in no family"
rm -f "$HOME/.claude/sessions/pf-outsider.json"
# An internal fork (derive's headless run) is never a member.
pf_peer forked 1d000004-0000-4000-8000-00000000001d idle derived "$R" "$$"
mkdir -p "$SMINOS_HOME/internal"; : > "$SMINOS_HOME/internal/$$"
run "$SMINOS" list
assert_not_contains "$OUT" "forked" "a session whose pid is marked internal is not listed"
assert_file_absent "$PFLOG/testhost.1d000004-0000-4000-8000-00000000001d.jsonl" "and never joined"
rm -f "$SMINOS_HOME/internal/$$" "$HOME/.claude/sessions/pf-forked.json"
# A session running before the log existed: a seat record with no membership event.
OLDS=1e000005-0000-4000-8000-00000000001e
printf '{"uuid":"%s","current":"%s","alias":"oldtimer","group":"pf-repo","status":"idle","cwd":"%s","role":"keeper"}' \
  "$OLDS" "$OLDS" "$R" > "$SMINOS_HOME/$OLDS.json"
chmod 600 "$SMINOS_HOME/$OLDS.json"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/pl-proj/$OLDS.jsonl"   # stopped: its transcript is here
run "$SMINOS" list --stopped
assert_contains "$OUT" "oldtimer" "a stopped seat that predates the log lists with --stopped"
assert_equals "$(events_of "$OLDS")" "joined " "and is joined on the first list"
assert_contains "$(cat "$PFLOG/testhost.$OLDS.jsonl")" "\"role\": \"keeper\", \"seat\": \"$OLDS\", \"by\": \"\"" "with its seat and role"

# Acceptance 4: a spawn records its spawner; retiring the spawner leaves the
# spawned seat live; aliases collide and #short tells them apart.
nb=$(grep -c -- '--bg' "$STUB_STATE/log/calls.log" || true)
run "$SMINOS" spawn pc t --parent ia
assert_rc 2 "$RC" "spawn --parent is refused as an unknown argument"
run "$SMINOS" spawn pc t --group pfdemo
assert_rc 2 "$RC" "so is spawn --group"
assert_equals "$(grep -c -- '--bg' "$STUB_STATE/log/calls.log" || true)" "$nb" "nothing is launched for either"
CLAUDE_CODE_SESSION_ID="$IA" run "$SMINOS" spawn pc "wait for instructions" --brief "owns the parser"
assert_rc 0 "$RC" "a member spawns a sibling"
PC="$(banner_uuid "$OUT")"
assert_equals "$(events_of "$PC")" "joined in-charge " "the spawn records joined, then the brief as its in-charge line"
assert_contains "$(cat "$PFLOG/testhost.$PC.jsonl")" "\"seat\": \"$PC\", \"by\": \"ia\"" "joined carries the seat and the spawner"
assert_contains "$(cat "$PFLOG/testhost.$PC.jsonl")" '"text": "owns the parser", "source": "set"' "the brief is a set in-charge line"
assert_equals "$(field "$PC" parent)" "" "the seat records no parent"
pf_peer pc "$PC" idle seat
run "$SMINOS" list
assert_contains "$OUT" "owns the parser" "list shows the in-charge line"
assert_contains "$OUT" "· by ia" "and the provenance"
assert_equals "$(json_row pc charge_source)" "set" "list --json carries the charge's source"
assert_equals "$(json_row pc by)" "ia" "and the spawner"
assert_equals "$(json_row pc seat | python3 -c 'import json,sys; print(json.load(sys.stdin)["seat_id"])')" "$PC" "and the seat"
assert_equals "$(json_row ia seat)" "null" "a seat-less member carries no seat"
assert_equals "$(json_row ia machine)" "testhost" "every row names its machine"
printf 'short=1a00001a\nuuid=%s\nname=ia\nkind=interactive\nstate=\nstatus=idle\ncwd=%s\n' "$IA" "$R" > "$STUB_STATE/agents/1a00001a"
run "$SMINOS" retire ia
assert_rc 0 "$RC" "retire takes a seat-less member"
assert_contains "$(tail -3 "$STUB_STATE/log/calls.log")" "stop 1a00001a" "and stops its session"
assert_equals "$(events_of "$IA")" "joined retired:retire " "recording retired in its own file"
rm -f "$HOME/.claude/sessions/pf-ia.json" "$STUB_STATE/agents/1a00001a"   # the stopped session exits
run "$SMINOS" list
assert_not_contains "$OUT" "  ia " "a retired seat-less session leaves the family"
assert_equals "$(json_row pc state)" "idle" "retiring the spawner leaves the spawned seat live"
IC=1f000006-0000-4000-8000-00000000001f
mkdir -p "$TEST_ROOT/pf-other-cwd"
start_inbox pc2
printf '{"pid":%s,"sessionId":"%s","name":"pc","nameSource":"user","kind":"interactive","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$IC" "$R" "$TEST_ROOT/in-pc2.sock" > "$HOME/.claude/sessions/pf-pc2.json"
# A seat-less session whose harness name is a live seat's alias (a --bg
# copy inherits its source's name, `nameSource: user` as for a /rename)
# does not take it: the alias stands for the seat alone.
run "$SMINOS" list
assert_contains "$OUT" "pc [${PC:0:8}]" "the seat keeps its alias"
assert_contains "$OUT" "${IC:0:8} [${IC:0:8}]" "a session named as a live seat goes by its short"
assert_equals "$(events_of "$IC")" "joined " "and is never renamed onto the seat's alias"
run "$SMINOS" say "@${IC:0:8} only you"
assert_rc 0 "$RC" "its short reaches it"
assert_contains "$(inbox pc2)" "only you" "and delivers to a seat-less member over its socket"
rm -f "$HOME/.claude/sessions/pf-pc2.json"

# A session its human opened has nothing the harness can stop (`claude
# agents` gives it no id): its retirement holds for the life of the process
# that ran when it was recorded, and a new process (a resume) re-joins it.
IT=1f00000a-0000-4000-8000-00000000002a
start_inbox it
it_record() { # pid startedAt-ms — the harness record of the session's process
  printf '{"pid":%s,"sessionId":"%s","name":"it","nameSource":"user","kind":"interactive","startedAt":%s,"status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
    "$1" "$IT" "$2" "$R" "$TEST_ROOT/in-it.sock" > "$HOME/.claude/sessions/pf-it.json"
}
ms_ago() { python3 -c 'import sys, time; print(int((time.time() - float(sys.argv[1])) * 1000))' "$1"; }
it_record "$SOCK_PID" "$(ms_ago 120)"
run "$SMINOS" list
assert_equals "$(events_of "$IT")" "joined " "an interactive session joins on sight"
run "$SMINOS" retire it
assert_rc 0 "$RC" "retire takes an interactive member"
assert_contains "$OUT" "it's session keeps running in its terminal; it re-joins when resumed as a new process" \
  "saying its session keeps running and when it comes back"
assert_contains "$(tail -1 "$PFLOG/testhost.$IT.jsonl")" "\"reason\": \"retire\", \"pid\": $SOCK_PID" "the retirement names the process it saw"
run "$SMINOS" list
run "$SMINOS" daemon tick
run "$SMINOS" list
assert_equals "$(events_of "$IT")" "joined retired:retire " "a retired live interactive session stays retired across lists and ticks"
assert_not_contains "$OUT" "  it " "and is not listed"
tx_it="$HOME/.claude/projects/pl-proj/$IT.jsonl"
printf '{"type":"assistant","uuid":"it000001","isSidechain":false,"message":{"role":"assistant","content":[{"type":"text","text":"<message>still here</message>"}]}}\n' > "$tx_it"
hook_run Stop "$IT" "$R" "$tx_it"
assert_equals "$(events_of "$IT")" "joined retired:retire " "nor does its Stop hook re-join it"
start_inbox it-next
NEWPID="${EXTRA_PIDS[${#EXTRA_PIDS[@]}-1]}"
it_record "$NEWPID" "$(ms_ago 0)"
run "$SMINOS" list
assert_equals "$(events_of "$IT")" "joined retired:retire joined " "the same session under a new process re-joins"
assert_contains "$OUT" "  it " "and lists again"
run "$SMINOS" retire it
it_record "$NEWPID" "$(ms_ago -1)"
run "$SMINOS" list
assert_equals "$(events_of "$IT")" "joined retired:retire joined retired:retire joined " "so does a process with the same pid that started after the retirement"
rm -f "$HOME/.claude/sessions/pf-it.json" "$tx_it"
run "$SMINOS" list
# A delivery decides on the membership as it is at the push, not on the member
# it was handed: a seat-less member retired after the deliverer's snapshot,
# its process running on in its terminal, is pushed nothing (§2, §4).
IR=1f00000c-0000-4000-8000-00000000002c
pf_peer ir "$IR" idle user
run "$SMINOS" list
RETIRED_PUSH="$(python3 - "$SMINOS_PY" "$PF" "$IR" "$SOCK_PID" <<'PY_SNAPSHOT'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, sid = mod.find_project(sys.argv[2]), sys.argv[3]
member = next(m for m in mod.members(p) if m.session == sid)   # the snapshot a deliverer holds
mod.log_append(p, mod.writer_id(), "human", **{"from": "human", "to": [{"session": sid, "alias": "ir"}], "text": "after the retire"})
mod.lifecycle(p, sid, "retired", by="", reason="retire", pid=int(sys.argv[4]))
print([o for _, o in mod.deliver_next(p, member)["outcomes"]], len(mod.owed(p, member)))
PY_SNAPSHOT
)"
assert_equals "$RETIRED_PUSH" "['recorded'] 0" "a seat-less member retired after the deliverer's snapshot is pushed nothing, the event settled"
assert_equals "$(inbox ir)" "" "though its process still runs"
rm -f "$HOME/.claude/sessions/pf-ir.json"
run "$SMINOS" list

# Occupancy: a fresh fill displaces; a resume of a retired seat re-joins.
run "$SMINOS" retire pc
assert_rc 0 "$RC" "retire a seat"
assert_equals "$(events_of "$PC")" "joined in-charge retired:retire " "retire records retired"
run "$SMINOS" list
run "$SMINOS" daemon tick
assert_rc 0 "$RC" "a daemon tick runs over the project"
run "$SMINOS" list
run "$SMINOS" daemon tick
assert_equals "$(events_of "$PC")" "joined in-charge retired:retire " "a retired seat stays retired across repeated lists and ticks, though its session still answers"
run "$SMINOS" list
assert_not_contains "$OUT" "  pc " "and is folded away"
rm -f "$HOME/.claude/sessions/pf-pc.json"
run "$SMINOS" fill pc "again"
assert_rc 0 "$RC" "a fresh fill of the retired seat"
PC2="$(field "$PC" current)"
assert_equals "$(events_of "$PC")" "joined in-charge retired:retire retired:replaced " "the displaced session is retired as replaced"
assert_equals "$(events_of "$PC2")" "joined in-charge " "the new one joins (the seat's brief stays its line)"
assert_equals "$(python3 -c 'import json,sys
a = json.loads(open(sys.argv[1]).read().splitlines()[-1])["ts"]; b = json.loads(open(sys.argv[2]).readline())["ts"]
print(a <= b)' "$PFLOG/testhost.$PC.jsonl" "$PFLOG/testhost.$PC2.jsonl")" "True" "retired (replaced) is written before joined"
run "$SMINOS" retire pc
run "$SMINOS" fill pc "continue" --resume
assert_rc 0 "$RC" "fill --resume of the retired seat"
assert_equals "$(field "$PC" current)" "$PC2" "keeps its session"
assert_equals "$(events_of "$PC2")" "joined in-charge retired:retire joined " "and re-joins it under the same uuid"
"$CLAUDE_STUB" stop "${PC2:0:8}" >/dev/null   # its woken process stopped
run "$SMINOS" list --stopped
assert_contains "$OUT" "pc" "the revived seat lists again with --stopped once its process stops"
# seat add records joined; remove records retired.
SAS=2a000007-0000-4000-8000-00000000002a
run "$SMINOS" seat add pf-repo added --session "$SAS"
assert_rc 0 "$RC" "seat add registers a session"
assert_equals "$OUT" "seat pf-repo/added added (session: $SAS)" "naming no parent"
assert_equals "$(events_of "$SAS")" "joined " "seat add records joined"
run "$SMINOS" seat add pf-repo added --parent pc
assert_rc 2 "$RC" "seat add --parent is gone"
run "$SMINOS" remove pf-repo/added
assert_equals "$(events_of "$SAS")" "joined retired:retire " "remove records retired"

# Lifecycle order is by seq within the session's own file, never by ts: the
# hook's joined at session start, then an operator retire and a resume under
# a clock stepped back.
HK=2b000008-0000-4000-8000-00000000002b
printf '{"uuid":"%s","current":"%s","alias":"hk","group":"pf-repo","status":"idle","cwd":"%s"}' \
  "$HK" "$HK" "$R" > "$SMINOS_HOME/$HK.json"
chmod 600 "$SMINOS_HOME/$HK.json"
printf '{"type":"user"}\n' > "$HOME/.claude/projects/pl-proj/$HK.jsonl"
bg_row "$HK" "$R"
hook_run SessionStart "$HK" "$R" "$HOME/.claude/projects/pl-proj/$HK.jsonl" startup
assert_equals "$(events_of "$HK")" "joined " "the hook joins a seat's session at its start, at the real time"
CLOCK="$(python3 - "$SMINOS_PY" "$PF" "$HK" 2>&1 <<'PY_CLOCK'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, hk = mod.find_project(sys.argv[2]), sys.argv[3]
joined = hk in {m.session for m in mod.members(p)}        # the joined of the hook stands; nothing is reconciled
real_now = mod.now
mod.now = lambda ms=False: "2001-01-01T00:00:00.000Z" if ms else real_now(ms)   # the clock steps back
mod.main(["retire", hk])
retired = hk not in {m.session for m in mod.members(p)}
mod.main(["fill", hk, "back", "--resume"])
rejoined = hk in {m.session for m in mod.members(p)}
mod.now = real_now
mod.main(["status", hk, "first"])
mod.lifecycle(p, hk, "in-charge", text="first line", source="set")
mod.now = lambda ms=False: "2001-01-01T00:00:00.000Z" if ms else real_now(ms)
mod.main(["status", hk, "second"])
mod.lifecycle(p, hk, "in-charge", text="second line", source="set")
m = next(x for x in mod.members(p) if x.session == hk)
print(m.status, m.charge)
print(joined, retired, rejoined)
PY_CLOCK
)"
assert_equals "$(printf '%s\n' "$CLOCK" | tail -1)" "True True True" "joined, retired, re-joined in seq order though the later two carry earlier ts"
assert_equals "$(printf '%s\n' "$CLOCK" | tail -2 | head -1)" "second second line" "a writer's later status and in-charge line win by seq, though they carry an earlier ts"
assert_equals "$(events_of "$HK" | cut -d' ' -f1-3)" "joined retired:retire joined" "the hook's joined is the first of the session's own sequence"

# Reach is the project: a name resolves in the working directory's project;
# from no project, across every project known here.
run_in "$TEST_ROOT/nowhere" "$SMINOS" say "@ib from nowhere"
assert_rc 0 "$RC" "from no project, a name resolves across the projects known here"
assert_contains "$OUT" "in pfdemo" "into the project that holds it"
assert_contains "$(inbox ib)" "from nowhere" "and delivers"
P4="$TEST_ROOT/pf-second"
mkdir -p "$P4"
gitq init -q "$P4"
(cd "$P4" && "$SMINOS" seat add pf-second ib --session 2c000009-0000-4000-8000-00000000002c >/dev/null)
run_in "$TEST_ROOT/nowhere" "$SMINOS" say "@ib which one"
assert_rc 4 "$RC" "a name two projects hold is refused from no project"
assert_contains "$OUT" "pfdemo/ib#${IB:0:8}" "naming each with its project"
assert_contains "$OUT" "pf-second/ib#2c000009" "both"
run "$SMINOS" say "@ib in my project"
assert_rc 0 "$RC" "inside a project the same name resolves in it"
run "$SMINOS" send ib "direct to a session"
assert_rc 0 "$RC" "send reaches a seat-less member"
assert_contains "$OUT" "sent to ib" "and says so"
assert_contains "$(inbox ib)" "[sminos message from human id=" "with send's own frame, over its socket"
assert_contains "$(tail -1 "$PFLOG/testhost.human.jsonl")" "\"session\": \"$IB\"" "recorded to its session"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["testhost/human"]["settled"])' "$SMINOS_HOME/projects/$PF/delivered/$IB.json")" \
  "$(tail -1 "$PFLOG/testhost.human.jsonl" | python3 -c 'import json,sys; print(json.load(sys.stdin)["seq"])')" "and settled in its delivery record"
SMINOS_ACK_TIMEOUT=0.4 run "$SMINOS" send ib "waited for" --wait
assert_rc 1 "$RC" "send --wait to a seat-less member pushes and waits for its reply by the message's id (T2's §6): none here"
assert_contains "$OUT" "no evidence that ib received the message" "the waiter looked for the message's id in its transcript"
assert_contains "$(inbox ib)" "waited for" "the message was pushed to its process"
CLAUDE_CODE_SESSION_ID="$IB" run "$SMINOS" status ib "reading the schema"
assert_rc 0 "$RC" "a seat-less member sets its status"
assert_contains "$(tail -1 "$PFLOG/testhost.$IB.jsonl")" '"kind": "status"' "as a status event in its own file"
run "$SMINOS" status pc "parsing"
assert_contains "$(tail -1 "$PFLOG/testhost.$PC2.jsonl")" '"kind": "status", "session": "'"$PC2"'", "text": "parsing"' "a seat's status is an event too"
assert_equals "$(field "$PC" now)" "parsing" "beside the local now line"
run "$SMINOS" list
assert_contains "$OUT" "· now: reading the schema" "list shows a member's status"

# A status set in one home reaching the other's list is pinned through the
# real mirror, in "the mirror and the daemon".

# A seat-less member that its human opened (a thread, T1) stays a member when
# its process ends: stopped, folded out of a plain list, and what is addressed
# to it is recorded and held for its reopening (T1's M3). Only interactive and
# bg sessions are members on sight.
IE=2d00000d-0000-4000-8000-00000000002d
pf_peer closer "$IE" idle user
run "$SMINOS" list
assert_contains "$OUT" "closer" "a live interactive session lists"
rm -f "$HOME/.claude/sessions/pf-closer.json"   # its session exits
run "$SMINOS" list
assert_not_contains "$OUT" "closer" "once its session exits, a plain list folds it"
assert_equals "$(events_of "$IE")" "joined " "and nothing retires it: it is stopped"
run "$SMINOS" say "@closer are you there"
assert_rc 0 "$RC" "a tag to it while it is closed is recorded"
assert_contains "$OUT" "closer: recorded and held: the session is stopped and is not woken: no conversation of it is on that machine" \
  "saying it is held, and why (T2's §5)"
pf_peer closer "$IE" idle user                  # resumed outside sminos
run "$SMINOS" list
assert_contains "$OUT" "closer" "when it runs again it lists again"
assert_equals "$(events_of "$IE")" "joined " "the same membership, under the same uuid"
rm -f "$HOME/.claude/sessions/pf-closer.json"
HL=2e00000e-0000-4000-8000-00000000002e
start_inbox headless
printf '{"pid":%s,"sessionId":"%s","name":"headless","kind":"sdk","status":"busy","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$HL" "$R" "$TEST_ROOT/in-headless.sock" > "$HOME/.claude/sessions/pf-headless.json"
run "$SMINOS" list
assert_not_contains "$OUT" "headless" "a session of another kind (a tool's headless run) is not a member on sight"
assert_file_absent "$PFLOG/testhost.$HL.jsonl" "and is never joined"
rm -f "$HOME/.claude/sessions/pf-headless.json"

# A session sent to the background (/background, the agents view's ←) is
# forked by the harness into a job under a new session id, the interactive
# process exiting, and its old transcript ends in a `continued-in` record
# naming the job. The member goes on in the job: under its alias, with its
# in-charge line, status, chat position, and seat, and what named the old
# session names the job.
handoff_tx() { # old new — the old transcript as the harness leaves it at a hand-off
  printf '%s\n' '{"type":"user","message":{"role":"user","content":"keep going"}}' \
    '{"type":"assistant","uuid":"h0000001","message":{"role":"assistant","stop_reason":"end_turn","content":[{"type":"text","text":"done"}]}}' \
    "{\"type\":\"continued-in\",\"timestamp\":\"2026-10-17T21:01:52.408Z\",\"sessionId\":\"$1\",\"continuedInSessionId\":\"$2\"}" \
    '{"type":"last-prompt","lastPrompt":"keep going"}' > "$HOME/.claude/projects/pl-proj/$1.jsonl"
}
bg_peer() { # name session nameSource — a background job's harness record, with an inbox of its own
  [ -S "$TEST_ROOT/in-$1.sock" ] || start_inbox "$1"
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"%s","kind":"bg","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$2" "$1" "$3" "$R" "$TEST_ROOT/in-$1.sock" > "$HOME/.claude/sessions/pf-$1.json"
}
HO=4f00001d-0000-4000-8000-00000000004f
HN=5a00001e-0000-4000-8000-00000000005a
pf_peer handy "$HO" idle derived
run "$SMINOS" list
CLAUDE_CODE_SESSION_ID="$HO" run "$SMINOS" charge "owns the hand-off"
run "$SMINOS" status handy "mid-flight"
CLAUDE_CODE_SESSION_ID="$HO" run "$SMINOS" chat
handoff_tx "$HO" "$HN"
bg_peer handyjob "$HN" auto   # the job registers while the interactive process still exits
: > "$HOME/.claude/projects/pl-proj/$HN.jsonl"
hook_run SessionStart "$HN" "$R" "$HOME/.claude/projects/pl-proj/$HN.jsonl" startup
assert_rc 0 "$HOOK_RC" "the job's SessionStart hook exits 0"
assert_contains "$(events_of "$HO")" "status retired:continued " "the job's start retires the session it continues, reason continued"
assert_contains "$(tail -1 "$PFLOG/testhost.$HO.jsonl")" "\"reason\": \"continued\", \"to\": \"$HN\"" "naming the job"
assert_contains "$(cat "$PFLOG/testhost.$HN.jsonl")" '"alias": "handy", "name_source": "derived"' "which joins under the member's alias"
run "$SMINOS" list
assert_not_contains "$OUT" "handyjob" "the job does not list under the title the harness gave it"
assert_equals "$(json_row handy session)" "$HN" "the member is the job now"
assert_equals "$(json_row handy former)" "[\"$HO\"]" "continuing the session it was forked from"
assert_equals "$(json_row handy charge)" "owns the hand-off" "with its in-charge line"
assert_equals "$(json_row handy status)" "mid-flight" "and its status"
CLAUDE_CODE_SESSION_ID="$HN" run "$SMINOS" chat
assert_contains "$OUT" "(no new messages)" "and its place in the chat"
run "$SMINOS" say "@handy over to you"
assert_rc 0 "$RC" "a tag of the alias is accepted"
assert_contains "$(inbox handyjob)" "over to you" "and reaches the job"
assert_not_contains "$(inbox handy)" "over to you" "not the process still exiting"
run "$SMINOS" say "@handy#${HO:0:6} by the old short"
assert_rc 0 "$RC" "alias#short of the session it continues still names the member"
assert_contains "$(inbox handyjob)" "by the old short" "and reaches the job"
run "$SMINOS" daemon tick
run "$SMINOS" list
assert_not_contains "$(events_of "$HO")" "continued joined" "the exiting process does not re-join while it runs"
rm -f "$HOME/.claude/sessions/pf-handy.json"   # it exits
run "$SMINOS" list
assert_not_contains "$(events_of "$HO")" "ended" "nor does its exit end anything"
assert_equals "$(events_of "$HN")" "joined " "and the job holds the alias with no rename"
FOLLOWED="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" "$HO" "$HN" <<'PY_FOLLOW'
import json, sys
sys.path.insert(0, sys.argv[1])
import sminos, sminos_bridge
old, new = sys.argv[2], sys.argv[3]
print(sminos_bridge.watch_session(old) == new, end=" ")
# An old session resumed and worked in again is its own: the record no longer ends it.
with open(sminos.transcript_path(old), "a") as f:
    f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "one more thing"}}) + "\n")
print(sminos.continued_in(old) == "")
PY_FOLLOW
)"
assert_equals "$FOLLOWED" "True True" "a full id of a handed-off session names the job (watch, the controls); a resumed one is its own again"
rm -f "$HOME/.claude/sessions/pf-handyjob.json"
# A job seen before its predecessor's record: a member of its own until the
# interactive process exits, when the hand-off is read as its membership ends.
LO=5b00001f-0000-4000-8000-00000000005b
LN=5c000020-0000-4000-8000-00000000005c
pf_peer tardy "$LO" idle derived
run "$SMINOS" list
bg_peer tardyjob "$LN" auto
run "$SMINOS" list
assert_equals "$(json_row tardyjob session)" "$LN" "a job seen before any hand-off names it is a member of its own"
handoff_tx "$LO" "$LN"
rm -f "$HOME/.claude/sessions/pf-tardy.json"
run "$SMINOS" list
assert_equals "$(events_of "$LO")" "joined retired:continued " "the exit is read as the hand-off, not an end"
assert_equals "$(events_of "$LN")" "joined joined " "the job is joined again under the thread it carries on, and its alias"
assert_equals "$(json_row tardy session)" "$LN" "and is the member"
assert_not_contains "$OUT" "tardyjob" "no longer listed under its title"
rm -f "$HOME/.claude/sessions/pf-tardyjob.json"
# A seat that held the session moves to the job.
SO=5e000022-0000-4000-8000-00000000005e
SN=5f000023-0000-4000-8000-00000000005f
run "$SMINOS" seat add pf-repo warden --session "$SO"
pf_peer warden "$SO" idle user
run "$SMINOS" list
handoff_tx "$SO" "$SN"
bg_peer wardenjob "$SN" auto
run "$SMINOS" list
assert_equals "$(field "$SO" current)" "$SN" "a seat that held the session moves to the job"
assert_equals "$(json_row warden session)" "$SN" "which stands for the seat"
assert_not_contains "$OUT" "wardenjob" "under the seat's alias alone"
assert_contains "$(events_of "$SO")" "retired:continued" "the session it held is retired, continued"
rm -f "$HOME/.claude/sessions/pf-warden.json" "$HOME/.claude/sessions/pf-wardenjob.json"
"$SMINOS" remove pf-repo/warden >/dev/null
# A seat whose job joined before the harness wrote the record: the hand-off
# is read once the record is there and the old process has exited.
KO=6a000024-0000-4000-8000-00000000006a
KN=6b000025-0000-4000-8000-00000000006b
run "$SMINOS" seat add pf-repo keeper --session "$KO"
pf_peer keeper "$KO" idle user
run "$SMINOS" list
bg_peer keeperjob "$KN" auto
run "$SMINOS" list
assert_equals "$(events_of "$KN")" "joined " "a seat's job seen before the record joins as a member of its own"
handoff_tx "$KO" "$KN"
rm -f "$HOME/.claude/sessions/pf-keeper.json"
run "$SMINOS" list
assert_equals "$(field "$KO" current)" "$KN" "once the record is there and the seat's process gone, the seat moves to the job"
assert_contains "$(events_of "$KO")" "retired:continued" "and the session it held is retired, continued"
assert_equals "$(json_row keeper session)" "$KN" "the seat's alias names the job"
# One writer (a remote operator) that set a line for the old session, then for
# the job: the job's is the later, and clearing it leaves neither.
python3 - "$PLUGIN_ROOT/skills/sminos/scripts" "$PF" "$KO" "$KN" <<'PY_CHARGES'
import sys
sys.path.insert(0, sys.argv[1])
import sminos as mod
project = mod.find_project(sys.argv[2])
for sid, text in ((sys.argv[3], "the old line"), (sys.argv[4], "the job's line")):
    mod._append(project, mod.writer_id(), [{"kind": "in-charge", "session": sid, "text": text, "source": "set"}])
PY_CHARGES
assert_equals "$(json_row keeper charge)" "the job's line" "lines one writer set along the chain are read in its order"
python3 - "$PLUGIN_ROOT/skills/sminos/scripts" "$PF" "$KN" <<'PY_CLEAR'
import sys
sys.path.insert(0, sys.argv[1])
import sminos as mod
mod._append(mod.find_project(sys.argv[2]), mod.writer_id(),
            [{"kind": "in-charge", "session": sys.argv[3], "text": "", "source": "set"}])
PY_CLEAR
assert_equals "$(json_row keeper charge_source)" "" "and a line it clears is cleared, the old one not read again"
rm -f "$HOME/.claude/sessions/pf-keeperjob.json"
"$SMINOS" remove pf-repo/keeper >/dev/null
# A seat resolved directly (no list between) when the hand-off is only now
# readable: the target is the job, by its alias and by the old session id
# alike, the id binding the job.
bound_pair() { # alias old new query — a seat whose hand-off is readable but not yet read
  run "$SMINOS" seat add pf-repo "$1" --session "$2"
  pf_peer "$1" "$2" idle user
  run "$SMINOS" list
  bg_peer "$1job" "$3" auto
  run "$SMINOS" list
  handoff_tx "$2" "$3"
  rm -f "$HOME/.claude/sessions/pf-$1.json"
}
BO=8a00002c-0000-4000-8000-00000000008a
BN=8b00002d-0000-4000-8000-00000000008b
bound_pair binder "$BO" "$BN"
BOUND="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" "$BN" <<'PY_BOUND'
import sys
sys.path.insert(0, sys.argv[1])
import sminos_bridge
print(sminos_bridge.watch_session("pf-repo/binder") == sys.argv[2])
PY_BOUND
)"
assert_equals "$BOUND" "True" "a seat named by its alias, before any reading reconciled it, is watched as the job"
rm -f "$HOME/.claude/sessions/pf-binderjob.json"
"$SMINOS" remove pf-repo/binder >/dev/null
CO=7a00002a-0000-4000-8000-00000000007a
CN=7b00002b-0000-4000-8000-00000000007b
CP=7c00002e-0000-4000-8000-00000000007c
bound_pair clasp "$CO" "$CN"
run "$SMINOS" list
assert_equals "$(field "$CO" current)" "$CN" "a seat moves to the job it went on in"
bg_peer claspjob2 "$CP" auto
run "$SMINOS" list
handoff_tx "$CN" "$CP"   # and the job is sent on in turn, unread yet
rm -f "$HOME/.claude/sessions/pf-claspjob.json"
BOUND="$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" "$CN" "$CP" <<'PY_BOUND2'
import sys
sys.path.insert(0, sys.argv[1])
import sminos
t = sminos.find_target(sys.argv[2])
print(t[0] == "seat" and t[1]["current"] == sys.argv[3] and t[2] == sys.argv[3])
PY_BOUND2
)"
assert_equals "$BOUND" "True" "a name bound to the session a seat holds binds the job it went on in, once the seat is moved"
rm -f "$HOME/.claude/sessions/pf-claspjob2.json"
"$SMINOS" remove pf-repo/clasp >/dev/null
# A hand-off whose seat another command holds locked is left whole, not half
# done: nothing retired and the seat unmoved, and the next reading finishes it.
GO=6c000026-0000-4000-8000-00000000006c
GN=6d000027-0000-4000-8000-00000000006d
run "$SMINOS" seat add pf-repo gatekeeper --session "$GO"
pf_peer gatekeeper "$GO" idle user
run "$SMINOS" list
handoff_tx "$GO" "$GN"
rm -f "$HOME/.claude/sessions/pf-gatekeeper.json" "$TEST_ROOT/seat-held" "$TEST_ROOT/seat-release"
python3 - "$(lock_file pf-repo/gatekeeper)" "$TEST_ROOT/seat-held" "$TEST_ROOT/seat-release" <<'PY_SEATLOCK' &
import fcntl, os, sys, time
os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)
with open(sys.argv[1], "a+") as f:
    fcntl.flock(f, fcntl.LOCK_EX)
    open(sys.argv[2], "w").close()
    while not os.path.exists(sys.argv[3]) and os.path.isdir(os.path.dirname(sys.argv[3])):   # ends with its run's directory
        time.sleep(0.05)
PY_SEATLOCK
SEATHOLDER=$!
for _ in $(seq 1 100); do [ -f "$TEST_ROOT/seat-held" ] && break; sleep .05; done
bg_peer gatekeeperjob "$GN" auto
run "$SMINOS" list
assert_not_contains "$(events_of "$GO")" "retired" "with the seat's lock held, the session it holds is not retired"
assert_equals "$(field "$GO" current)" "$GO" "nor the seat moved"
touch "$TEST_ROOT/seat-release"; wait "$SEATHOLDER"
run "$SMINOS" list
assert_equals "$(field "$GO" current)" "$GN" "once the lock is free, the next reading moves the seat"
assert_contains "$(events_of "$GO")" "retired:continued" "and retires the session it held, continued"
rm -f "$HOME/.claude/sessions/pf-gatekeeperjob.json"
"$SMINOS" remove pf-repo/gatekeeper >/dev/null
# A handed-off session the human resumes is its own member again: its id and
# short name it alone, and what it sets is not the job's.
VO=6e000028-0000-4000-8000-00000000006e
VN=6f000029-0000-4000-8000-00000000006f
pf_peer rover "$VO" idle derived
run "$SMINOS" list
handoff_tx "$VO" "$VN"
bg_peer roverjob "$VN" auto
run "$SMINOS" list
rm -f "$HOME/.claude/sessions/pf-rover.json"
run "$SMINOS" list
assert_contains "$(events_of "$VO")" "retired:continued" "a handed-off session is retired, continued"
printf '%s\n' '{"type":"user","message":{"role":"user","content":"back to it"}}' >> "$HOME/.claude/projects/pl-proj/$VO.jsonl"
printf '{"pid":%s,"sessionId":"%s","name":"rover-2a","nameSource":"derived","kind":"interactive","startedAt":%s,"status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$VO" "$(python3 -c 'import time; print(int(time.time() * 1000))')" "$R" "$TEST_ROOT/in-rover.sock" \
  > "$HOME/.claude/sessions/pf-rover.json"
run "$SMINOS" list
assert_equals "$(events_of "$VO")" "joined retired:continued joined " "resumed, it re-joins"
session_row() { # session field → that field of the session's row in list --json
  "$SMINOS" list --json | python3 -c 'import json, sys
rows = [d for d in json.load(sys.stdin) if d["session"] == sys.argv[1]]
v = rows[0].get(sys.argv[2]) if rows else "<no row>"
print(v if isinstance(v, str) else json.dumps(v))' "$1" "$2"
}
assert_equals "$(session_row "$VN" former)" "[]" "and the job no longer continues it"
run "$SMINOS" say "@${VO:0:8} to the resumed one"
assert_rc 0 "$RC" "its short names one member"
assert_contains "$(inbox rover)" "to the resumed one" "the resumed session"
assert_not_contains "$(inbox roverjob)" "to the resumed one" "not the job"
CLAUDE_CODE_SESSION_ID="$VO" run "$SMINOS" charge "the resumed line"
assert_rc 0 "$RC" "the resumed session sets its line"
assert_not_contains "$(session_row "$VN" charge)" "the resumed line" "which is not the job's"
rm -f "$HOME/.claude/sessions/pf-rover.json" "$HOME/.claude/sessions/pf-roverjob.json"
run "$SMINOS" list
# A name the harness made up is drawn again by every process: a resume
# keeps the member's alias. A name someone gives renames it.
RS=5d000021-0000-4000-8000-00000000005d
pf_peer drifter "$RS" idle derived
run "$SMINOS" list
rm -f "$HOME/.claude/sessions/pf-drifter.json"
run "$SMINOS" list
pf_peer drifter-3f "$RS" idle derived   # resumed: the harness drew its name again
run "$SMINOS" list
assert_equals "$(events_of "$RS")" "joined " "a resumed session is the member it was (stopped meanwhile, T1's M3)"
assert_contains "$(tail -1 "$PFLOG/testhost.$RS.jsonl")" '"alias": "drifter"' "under the alias it held, not the name drawn again"
assert_equals "$(json_row drifter session)" "$RS" "and lists under it"
CLAUDE_CODE_SESSION_ID="$RS" run "$SMINOS" say "back again"
assert_contains "$(tail -1 "$PFLOG/testhost.$RS.jsonl")" '"from": "drifter"' "and speaks under it"
rm -f "$HOME/.claude/sessions/pf-drifter-3f.json"
pf_peer anchor "$RS" idle user
run "$SMINOS" list
assert_equals "$(json_row anchor session)" "$RS" "a name someone gives the session renames it"
rm -f "$HOME/.claude/sessions/pf-anchor.json"
run "$SMINOS" list

# A seat and a seat-less session that share an alias: every member verb
# refuses the name as ambiguous, as a tag is refused, and #short picks one.
# The seat is named after the session already went by the name — an alias a
# human gives may collide, while a harness name a seat already holds is not
# taken (test_rpcs.py, CopyNames).
DS=2f00000f-0000-4000-8000-00000000002f
DL=3a000010-0000-4000-8000-00000000003a
pf_peer dupe "$DL" idle user
run "$SMINOS" list
assert_equals "$(json_row dupe session)" "$DL" "the seat-less session goes by its harness name"
run "$SMINOS" seat add pf-repo dupe --session "$DS"
# A project qualifier, by name or by id, resolves the same way: only a full id
# or a group qualifier that is no project names a seat directly.
for name in dupe pfdemo/dupe "$PF/dupe"; do
  for verb in "send $name hi" "status $name busy" "retire $name"; do
    run "$SMINOS" $verb
    assert_rc 4 "$RC" "$verb: a name a seat and a seat-less session share is refused"
    assert_contains "$OUT" "pf-repo/dupe" "$verb: naming the seat"
    assert_contains "$OUT" "dupe#${DL:0:8}" "$verb: and the session"
  done
done
assert_not_contains "$(field "$DS" status)" "retired" "the refused retires touched nothing"
run "$SMINOS" say "@dupe hi"
assert_rc 4 "$RC" "a tag both answer to is refused"
assert_contains "$OUT" "dupe#${DS:0:8}" "naming the seat"
assert_contains "$OUT" "dupe#${DL:0:8}" "and the session"
run "$SMINOS" say "@dupe#${DL:0:4} only you"
assert_rc 0 "$RC" "#short picks one"
assert_contains "$(inbox dupe)" "only you" "and delivers to it"
run "$SMINOS" status pf-repo/dupe "the seat's"
assert_rc 0 "$RC" "a group qualifier that is no project names the seat directly"
run "$SMINOS" status "$DS" "the seat's, by id"
assert_rc 0 "$RC" "and so does its full id"
run "$SMINOS" send "dupe#${DL:0:4}" "the session one"
assert_rc 0 "$RC" "alias#short picks the seat-less one"
assert_contains "$(inbox dupe)" "the session one" "and reaches it"
rm -f "$HOME/.claude/sessions/pf-dupe.json"
"$SMINOS" remove pf-repo/dupe >/dev/null
# alias#short names a session, and keeps naming it through the verb: a refill
# of the seat between the name's resolution and the verb's lifecycle lock is
# refused, never carried out on the replacement (§2: an address is a session).
BS1=4d000019-0000-4000-8000-00000000004d
BS2=4e00001a-0000-4000-8000-00000000004e
"$SMINOS" seat add pf-repo bound --session "$BS1" >/dev/null
pf_peer bound "$BS1" idle seat
start_inbox bound2   # the replacement's inbox
refill_under() { # seat-id new-session cli-args... — the verb, the seat refilled just before its lock is had
  set +e
  OUT="$(python3 - "$SMINOS_PY" "$@" 2>&1 <<'PY_REFILL'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
seat_id, new = sys.argv[2], sys.argv[3]
lock_seat = mod.lock_seat
def refilled_first(s, *args, **kwargs):
    locks = lock_seat(s, *args, **kwargs)
    if s["seat_id"] == seat_id:
        mod.meta_set(seat_id, {"current": new})
    return locks
mod.lock_seat = refilled_first
mod.main(sys.argv[4:])
PY_REFILL
)"
  RC=$?
  set -e
}
printf '{"pid":%s,"sessionId":"%s","name":"bound","nameSource":"seat","kind":"bg","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$BS2" "$R" "$TEST_ROOT/in-bound2.sock" > "$HOME/.claude/sessions/pf-bound2.json"
refill_under "$BS1" "$BS2" send "bound#${BS1:0:8}" "for the first session only"
assert_rc 4 "$RC" "a send to alias#short whose session left the seat before the lock is refused"
assert_contains "$OUT" "no send: session ${BS1:0:8} left seat pf-repo/bound, which now holds ${BS2:0:8}" "saying the named session left the seat"
assert_equals "$(inbox bound2)$(inbox bound)" "" "nothing reaches the replacement, nor anyone"
assert_not_contains "$(log_of "$PF")" "for the first session only" "and nothing is recorded"
refill_under "$BS1" "$BS1" retire "bound#${BS2:0:8}"
assert_rc 4 "$RC" "so is a retire of alias#short whose session left the seat"
assert_equals "$(field "$BS1" status)" "idle" "leaving the seat as it is"
rm -f "$HOME/.claude/sessions/pf-bound.json" "$HOME/.claude/sessions/pf-bound2.json"
"$SMINOS" remove pf-repo/bound >/dev/null
# A fan-out resume that launched stands, though its re-join cannot be recorded:
# the frame settles, a warning says what failed, and the next recipient is
# still delivered.
STP=4c000018-0000-4000-8000-00000000004c
"$SMINOS" seat add pf-repo stp --session "$STP" >/dev/null
printf '{"type":"user"}\n' > "$HOME/.claude/projects/pl-proj/$STP.jsonl"   # stopped: its transcript is here
: > "$TEST_ROOT/in-ib.received"
chmod 400 "$PFLOG/testhost.$STP.jsonl"
run "$SMINOS" say "@stp @ib wake both"
chmod 600 "$PFLOG/testhost.$STP.jsonl"
assert_rc 0 "$RC" "a say whose resumed recipient cannot be re-joined in the log still completes"
assert_contains "$OUT" "stp: sent (woken)" "the resume launched with the frame"
assert_contains "$OUT" "pf-repo/stp was woken, but recording joined of ${STP:0:8}" "a warning names the failed re-join"
assert_contains "$OUT" "ib: sent" "the fan-out goes on to the next recipient"
assert_contains "$(inbox ib)" "wake both" "which is delivered"
assert_equals "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["testhost/human"]["settled"])' "$SMINOS_HOME/projects/$PF/delivered/$STP.json")" \
  "$(tail -1 "$PFLOG/testhost.human.jsonl" | python3 -c 'import json,sys; print(json.load(sys.stdin)["seq"])')" "the launched frame is settled, never pushed again"
"$SMINOS" remove pf-repo/stp >/dev/null
# send and status reconcile the project before they resolve: a session no
# reading verb has seen yet is joined, then reached.
FR=3b000011-0000-4000-8000-00000000003b
pf_peer fresh "$FR" idle user
run "$SMINOS" send fresh "first contact"
assert_rc 0 "$RC" "a send before any list reaches a session that just opened"
assert_equals "$(events_of "$FR")" "joined " "joining it first"
FR2=3c000012-0000-4000-8000-00000000003c
pf_peer fresh2 "$FR2" idle user
CLAUDE_CODE_SESSION_ID="$FR2" run "$SMINOS" status fresh2 "starting"
assert_rc 0 "$RC" "so does a status"
assert_equals "$(events_of "$FR2")" "joined status " "joined before its status is recorded"
rm -f "$HOME/.claude/sessions/pf-fresh.json" "$HOME/.claude/sessions/pf-fresh2.json"
# From inside a project a bare name never reaches past it, recorded or not.
FA=3d000013-0000-4000-8000-00000000003d
pf_peer faraway "$FA" idle user "$P4"
run "$SMINOS" send faraway "across"
assert_rc 4 "$RC" "a bare name of another project's live session is refused"
assert_contains "$OUT" "elsewhere: pf-second/faraway#${FA:0:8}" "pointing at the qualified name"
assert_equals "$(inbox faraway)" "" "and nothing is sent"
run "$SMINOS" send pf-second/faraway "across, qualified"
assert_rc 0 "$RC" "the qualified name reaches it"
assert_contains "$(log_of local-pf-second)" "across, qualified" "recorded in its project's log"
rm -f "$HOME/.claude/sessions/pf-faraway.json"
# Membership follows the process, not the inbox: a running session whose
# socket does not answer stays a member.
MU=3e000014-0000-4000-8000-00000000003e
printf '{"pid":%s,"sessionId":"%s","name":"mute","nameSource":"user","kind":"interactive","status":"idle","cwd":"%s","messagingSocketPath":"%s/no-such.sock"}\n' \
  "$SOCK_PID" "$MU" "$R" "$TEST_ROOT" > "$HOME/.claude/sessions/pf-mute.json"
run "$SMINOS" list
assert_contains "$OUT" "mute" "a running session whose inbox does not answer joins"
run "$SMINOS" list
assert_contains "$OUT" "mute" "and stays a member"
assert_equals "$(events_of "$MU")" "joined " "with no retired (ended) for an unanswering inbox"
rm -f "$HOME/.claude/sessions/pf-mute.json"
run "$SMINOS" list   # its process is gone now: its membership ends
# One session the legacy conversion left in seats of two projects is bound,
# in each project, by that project's own seat: another project's retired seat
# neither names it, nor colours its state, nor keeps it from joining.
SHR=5d00001b-0000-4000-8000-00000000005d
legacy_seat() { # seat-id session alias group status cwd
  printf '{"uuid":"%s","current":"%s","alias":"%s","group":"%s","status":"%s","cwd":"%s"}' "$1" "$2" "$3" "$4" "$5" "$6" \
    > "$SMINOS_HOME/$1.json"
  chmod 600 "$SMINOS_HOME/$1.json"
}
legacy_seat "$SHR" "$SHR" primary pf-repo idle "$R"
pf_peer primary "$SHR" idle seat
run "$SMINOS" list
assert_equals "$(events_of "$SHR")" "joined " "a seat's session joins"
legacy_seat fe00001c-0000-4000-8000-0000000000fe "$SHR" secondary pf-second retired "$P4"   # read after it
run "$SMINOS" list
assert_contains "$OUT" "  primary" "a session another project's retired seat also holds lists under its own seat's alias"
assert_not_contains "$OUT" "secondary" "never the other project's"
assert_equals "$(json_row primary state)" "idle" "with its own seat's state"
SHB=6d00001d-0000-4000-8000-00000000006d
legacy_seat 0a00001e-0000-4000-8000-0000000000a0 "$SHB" secondary2 pf-second retired "$P4"   # read before it
legacy_seat "$SHB" "$SHB" primary2 pf-repo idle "$R"
pf_peer primary2 "$SHB" idle seat
hook_run SessionStart "$SHB" "$R" "$TEST_ROOT/no-such-transcript.jsonl" startup
assert_equals "$(events_of "$SHB")" "joined " "the hook joins a seat's session that another project's retired seat also holds"
rm -f "$SMINOS_HOME/fe00001c-0000-4000-8000-0000000000fe.json" "$SMINOS_HOME/0a00001e-0000-4000-8000-0000000000a0.json" \
  "$HOME/.claude/sessions/pf-primary.json" "$HOME/.claude/sessions/pf-primary2.json"
"$SMINOS" remove pf-repo/primary >/dev/null
"$SMINOS" remove pf-repo/primary2 >/dev/null
run "$SMINOS" list

# The chart and the tui draw what list prints (§7): the in-charge line,
# `now:` the status, `by` the spawner, and a remote member's @machine age.
CLAUDE_CODE_SESSION_ID="$IB" run "$SMINOS" spawn helper "t" --brief "helps the parser"
HELPER="$(banner_uuid "$OUT")"
"$SMINOS" status helper "drafting" >/dev/null
pf_peer helper "$HELPER" idle seat
FAR=3f000015-0000-4000-8000-00000000003f
python3 - "$PFLOG/h2.$FAR.jsonl" "$FAR" <<'PY_FAR'
import datetime, json, sys
t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=3)
ts = t.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (t.microsecond // 1000)
w, s = "h2/" + sys.argv[2], sys.argv[2]
with open(sys.argv[1], "w") as f:
    f.write(json.dumps({"ts": "2026-01-01T00:00:00.000Z", "writer": w, "seq": 1, "kind": "joined", "session": s,
                        "alias": "far", "name_source": "user", "machine": "h2", "cwd": "/elsewhere", "worktree": "",
                        "role": "", "seat": "", "by": ""}) + "\n")
    f.write(json.dumps({"ts": ts, "writer": w, "seq": 2, "kind": "state", "session": s, "state": "idle",
                        "machine": "h2"}) + "\n")
PY_FAR
run "$SMINOS" chart pfdemo --width 200
assert_contains "$OUT" "helps the parser" "a chart box carries the in-charge line"
assert_contains "$OUT" "now: drafting · by ib" "then now: the status and by the spawner"
assert_contains "$OUT" "○ idle @h2 3m" "a remote member's word carries its machine and age"
run "$SMINOS" tui pfdemo --headless --width 200 --height 90 --keys "!focus:pfdemo/helper"
assert_contains "$OUT" "now: drafting · by ib" "the tui draws the same boxes"
run "$SMINOS" tui pfdemo --headless --width 200 --height 90 --keys "!focus:pfdemo/far"
assert_contains "$OUT" "○ idle @h2 3m" "with the remote member's machine and age"
run "$SMINOS" tui pfdemo --headless --width 200 --height 90 --keys "!focus:pfdemo/far,enter"
assert_contains "$OUT" "far is on h2 — attach to it there" "enter on a remote member says where it runs"
# Enter attaches to a seat-less local member when the harness offers an
# attachable session, and says why not otherwise.
BG=4a000016-0000-4000-8000-00000000004a
start_inbox bgone
printf '{"pid":%s,"sessionId":"%s","name":"bgone","kind":"bg","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$BG" "$R" "$TEST_ROOT/in-bgone.sock" > "$HOME/.claude/sessions/pf-bgone.json"
{ echo "short=bb00b001"; echo "uuid=$BG"; echo "name=bgone"; echo "kind=background"; echo "state=working"; echo "status=idle"; echo "cwd=$R"; } > "$STUB_STATE/agents/bb00b001"
run "$SMINOS" tui pfdemo --headless --width 200 --height 90 --keys "!focus:pfdemo/bgone,enter"
assert_contains "$OUT" "attach pfdemo/bgone bb00b001 → claude attach bb00b001" "enter attaches to a seat-less member the harness can attach to"
run "$SMINOS" tui pfdemo --headless --width 200 --height 90 --keys "!focus:pfdemo/ib,enter"
assert_contains "$OUT" "ib holds no seat, and the harness offers no session to attach to" "and says why it cannot, for an interactive terminal's"
rm -f "$HOME/.claude/sessions/pf-bgone.json" "$STUB_STATE/agents/bb00b001" "$PFLOG/h2.$FAR.jsonl"
# A box is keyed by its project's id and its seat's, never by names: two
# projects both named same, each with a seat worker, are two boxes, and the
# keys reach each one's own session.
C4="$TEST_ROOT/c4"
C4E=(HOME="$C4/home" SMINOS_HOME="$C4/sminos" STUB_STATE="$C4/stub")
mkdir -p "$C4/home/.claude/sessions" "$C4/stub/agents" "$C4/stub/log"
C4W=()
for i in 1 2; do
  mkdir -p "$C4/p$i"
  gitq init -q "$C4/p$i"
  run_in "$C4/p$i" env "${C4E[@]}" "$SMINOS" project init --name same
  S="4c00000$i-0000-4000-8000-00000000004c"
  { echo "short=c4c4c40$i"; echo "uuid=$S"; echo "name=worker"; echo "state=working"; echo "status=idle"; echo "cwd=$C4/p$i"; } > "$C4/stub/agents/c4c4c40$i"
  printf '{"pid":%s,"sessionId":"%s","name":"worker","kind":"background","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$S" "$C4/p$i" "$SOCK" > "$C4/home/.claude/sessions/w$i.json"
  run_in "$C4/p$i" env "${C4E[@]}" "$SMINOS" seat add "g$i" worker --session "$S"
  C4W+=("$(smns_id "$C4/p$i")")
done
FIRST="$(printf '%s\n' "${C4W[@]}" | sort | head -1)"
if [[ "$FIRST" == "${C4W[0]}" ]]; then C4A=c4c4c401 C4B=c4c4c402; else C4A=c4c4c402 C4B=c4c4c401; fi
run_in "$C4" env "${C4E[@]}" "$SMINOS" tui --all --headless --width 120 --height 60 --keys "right,enter"
assert_contains "$OUT" "attach same/worker $C4A → claude attach $C4A" "two projects named alike: enter in the first reaches the first's seat"
run_in "$C4" env "${C4E[@]}" "$SMINOS" tui --all --headless --width 120 --height 60 --keys "down,right,enter"
assert_contains "$OUT" "attach same/worker $C4B → claude attach $C4B" "and in the second, the second's"
run_in "$C4" env "${C4E[@]}" "$SMINOS" tui --all --headless --width 120 --height 60 --keys "right,left"
assert_contains "$OUT" "--- focus: same#${FIRST:0:8}" "left from the first's member returns to the first project"
# The tui sends by the exact id: a seat work/parser and a seat-less session
# also named parser, in the project work, are each reached from their own box
# (by group/alias, the seat's name would answer to both).
C5="$TEST_ROOT/c5"
C5E=(HOME="$C5/home" SMINOS_HOME="$C5/sminos" STUB_STATE="$C5/stub")
mkdir -p "$C5/home/.claude/sessions" "$C5/stub/agents" "$C5/stub/log" "$C5/work"
gitq init -q "$C5/work"
# The free one goes by parser before the seat is named so (a list joins it):
# an alias a human gives may collide; a harness name a seat holds is not taken.
for who in free seat; do
  S="$( [ "$who" = seat ] && echo 5c000001 || echo 5c000002 )-0000-4000-8000-00000000005c"
  start_inbox "c5-$who"
  { echo "short=${S:0:8}"; echo "uuid=$S"; echo "name=parser"; echo "kind=background"; echo "state=working"; echo "status=idle"; echo "cwd=$C5/work"; } > "$C5/stub/agents/${S:0:8}"
  printf '{"pid":%s,"sessionId":"%s","name":"parser","kind":"bg","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$S" "$C5/work" "$TEST_ROOT/in-c5-$who.sock" > "$C5/home/.claude/sessions/c5-$who.json"
  [ "$who" = free ] && run_in "$C5/work" env "${C5E[@]}" "$SMINOS" list
done
run_in "$C5/work" env "${C5E[@]}" "$SMINOS" seat add work parser --session 5c000001-0000-4000-8000-00000000005c
run_in "$C5/work" env "${C5E[@]}" "$SMINOS" tui --headless --width 120 --height 40 --keys "!focus:work/parser#5c000001,s,text:to the seat,enter"
assert_contains "$OUT" "send parser#5c000001 to the seat → rc=0" "the seat is reached from its box, though a seat-less member shares its name"
assert_contains "$(inbox c5-seat)" "to the seat" "the frame lands in the seat's session"
assert_not_contains "$(inbox c5-free)" "to the seat" "and not in the other's"
run_in "$C5/work" env "${C5E[@]}" "$SMINOS" tui --headless --width 120 --height 40 --keys "!focus:work/parser#5c000002,s,text:to the free one,enter"
assert_contains "$OUT" "send parser#5c000002 to the free one → rc=0" "the seat-less one, by its session"
assert_contains "$(inbox c5-free)" "to the free one" "reaching its own session"

# A lifecycle event is part of its verb: a failed append exits 1, saying the
# local operation completed and the log write failed.
RFS=4b000017-0000-4000-8000-00000000004b
"$SMINOS" seat add pf-repo rfail --session "$RFS" >/dev/null
chmod 400 "$PFLOG/testhost.$RFS.jsonl"
run "$SMINOS" retire pf-repo/rfail
chmod 600 "$PFLOG/testhost.$RFS.jsonl"
assert_rc 1 "$RC" "a retire whose event cannot be recorded exits 1"
assert_contains "$OUT" "retire completed, but recording retired of ${RFS:0:8} in pfdemo's log failed" "saying the retire happened and the log write did not"
assert_equals "$(field "$RFS" status)" "retired" "the local retire stands"
chmod 500 "$PFLOG"
run "$SMINOS" spawn sfail "t"
chmod 700 "$PFLOG"
assert_rc 0 "$RC" "a spawn whose joined cannot be recorded still exits 0: its worker runs, and a dispatcher must not release it"
assert_contains "$OUT" "seat spawned: pf-repo/sfail" "its banner names the seat it launched"
assert_contains "$OUT" "sminos: warning: spawn completed, but recording joined of" "a loud warning says the log write failed"
assert_contains "$OUT" "but its spawner (by the operator) is not recorded" "naming what the failed event loses"
assert_not_contains "$OUT" "in-charge" "and nothing it does not: the spawn had no brief to record"
run "$SMINOS" list --json
assert_contains "$OUT" '"alias": "sfail"' "reconciliation repairs the membership on the next reading verb"
assert_contains "$(head -1 "$PFLOG/testhost.$(field "$(seat_id_of sfail)" current).jsonl")" '"kind": "joined"' "joining it into the log"
cd "$WORK"
rm -f "$HOME/.claude/sessions/pf-"*.json

# ---- the org directory: rows from the engine's records ---------------------------
# Every list row is the session's: alias [short], kind, the word the engine's
# record gives (for a seat as for a seat-less member: the socket is delivery's,
# never the word's), machine, repo@branch, the in-charge line's age, the
# record's last activity. Filters widen to every project known here, then
# narrow; --here lists this machine and the sessions in no project; inside a
# session the list ends with its subagents (spec 2026-10-18, M1).
echo "the org directory:"
export SMINOS_HOME="$TEST_ROOT/od-registry"
mkdir -m 700 "$SMINOS_HOME"
rm -f "$HOME/.claude/sessions/"*.json
unset CLAUDE_CODE_SESSION_ID
ODA="$TEST_ROOT/od-alpha"; ODB="$TEST_ROOT/od-beta"; ODH="$TEST_ROOT/od-home"
mkdir -p "$ODH"
for d in "$ODA" "$ODB"; do gitq init -q "$d"; done
(cd "$ODA" && "$SMINOS" project init --name odalpha >/dev/null)
(cd "$ODB" && "$SMINOS" project init --name odbeta >/dev/null)
gitq -C "$ODB" checkout -qb feature-x
ODALOG="$SMINOS_HOME/projects/$(smns_id "$ODA")/log"
ODTX="$HOME/.claude/projects/od"
mkdir -p "$ODTX"
od_peer() { # file name session kind status cwd [socket] — the engine's record of a running session, active 2 minutes ago
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"user","kind":"%s","entrypoint":"cli","status":"%s","cwd":"%s","updatedAt":%s,"messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$3" "$2" "$4" "$5" "$6" "$(python3 -c 'import time; print(int(time.time() * 1000) - 120000)')" \
    "${7:-$TEST_ROOT/od-nobody.sock}" > "$HOME/.claude/sessions/od-$1.json"
}
od_tx() { printf '{"type":"user","message":{"role":"user","content":"start"}}\n' > "$ODTX/$1.jsonl"; }
od_row() { # alias field [list args...] → that field of the alias's row in list --json
  local alias="$1" key="$2"; shift 2
  "$SMINOS" list "$@" --json | python3 -c 'import json, sys
rows = [d for d in json.load(sys.stdin) if d["alias"] == sys.argv[1]]
v = rows[0].get(sys.argv[2]) if rows else "<no row>"
print(v if isinstance(v, str) else json.dumps(v))' "$alias" "$key"
}

# board:646: a session the engine records as idle, listed as stopped. The
# session's hook joined it where its turn ran (the payload's cwd), while its
# record names the directory it started in, which is no project: the word was
# taken only from records whose cwd resolves to the project, so it fell to
# `stopped`. Liveness is the record naming the session, its process running.
OD_S1=0d000001-0000-4000-8000-0000000000d1
od_peer s1 devcloud-setup "$OD_S1" interactive idle "$ODH"
od_tx "$OD_S1"
hook_run Stop "$OD_S1" "$ODA" "$ODTX/$OD_S1.jsonl"
cd "$ODA"
assert_equals "$(od_row devcloud-setup state)" "idle" "a member whose record names a directory of no project reads the record's word, never stopped (board:646)"
assert_equals "$(od_row devcloud-setup kind)" "interactive" "and its kind, from the record"

# A seat whose inbox socket is closed while its process runs reads the
# record's word, and a tagged message to it is recorded, never a resume.
OD_SEAT=0d000002-0000-4000-8000-0000000000d2
od_peer seat quiet-seat "$OD_SEAT" bg idle "$ODA"
od_tx "$OD_SEAT"
"$SMINOS" seat add od-alpha quiet-seat --session "$OD_SEAT" >/dev/null
assert_equals "$(od_row quiet-seat state)" "idle" "a running seat whose inbox does not answer reads the record's word, never stopped"
assert_equals "$(od_row quiet-seat kind)" "seat" "a seat's kind is seat"
: > "$STUB_STATE/log/calls.log"
run "$SMINOS" say "@quiet-seat are you there"
assert_contains "$OUT" "quiet-seat: recorded" "a tagged say to it is recorded"
assert_equals "$(grep -c -- '--resume' "$STUB_STATE/log/calls.log" || true)" "0" "and launches no claude --bg --resume of the running process"
run "$SMINOS" send od-alpha/quiet-seat "are you there"
assert_rc 0 "$RC" "a plain send to a running seat whose inbox does not answer is recorded and held (T2's §6)"
assert_contains "$OUT" "for quiet-seat: recorded: its process is starting, and the daemon delivers it" "saying the daemon delivers it once it answers (T2's §5)"
assert_equals "$(held_debt "$OD_SEAT")" "True 0" "owed, marked for its thread, no attempt counted"
assert_equals "$(grep -c -- '--resume' "$STUB_STATE/log/calls.log" || true)" "0" "and resumes nothing either"

# The row: alias [short] always, kind, word, @machine, repo@branch, the
# in-charge line with its age, the record's last activity.
"$SMINOS" charge od-alpha/quiet-seat "watching the schema migration" >/dev/null
run "$SMINOS" list
ROW="$(grep 'quiet-seat' <<<"$OUT")"
assert_equals "$(head -1 <<<"$OUT")" "odalpha" "one project shown: its heading"
assert_contains "$ROW" "quiet-seat [0d000002]" "a row carries the short, always"
assert_contains "$ROW" "  seat  " "its kind"
assert_contains "$ROW" "  idle  " "its word"
assert_contains "$ROW" "@testhost" "its machine"
assert_contains "$ROW" "od-alpha@main" "repo@branch, read live"
assert_equals "$(grep -Eo 'works on: watching the schema migration \([0-9]+s\)' <<<"$ROW" | wc -l | tr -d ' ')" "1" "the in-charge line with its age"
assert_contains "$ROW" "· active 2m" "the record's last activity"
assert_contains "$(grep devcloud-setup <<<"$OUT")" "devcloud-setup [0d000001]  interactive" "a seat-less member's kind"
assert_equals "$(od_row quiet-seat repo)" "od-alpha" "--json carries repo"
assert_equals "$(od_row quiet-seat branch)" "main" "branch"
assert_equals "$(od_row quiet-seat cwd)" "$(cd "$ODA" && pwd -P)" "cwd"
assert_equals "$(od_row quiet-seat project_kind)" "local" "project_kind"
assert_equals "$(od_row quiet-seat project)" "odalpha" "project"
assert_equals "$(python3 -c 'import sys; print(0 <= float(sys.argv[1]) < 60)' "$(od_row quiet-seat charge_age)")" "True" "charge_age in seconds"
assert_equals "$(python3 -c 'import sys; print(100 <= float(sys.argv[1]) < 300)' "$(od_row quiet-seat active_age)")" "True" "active_age in seconds, from the record's updatedAt"

# joined carries session_kind, repo and branch, and still projects as joined.
J="$(grep '"kind": "joined"' "$ODALOG/testhost.$OD_SEAT.jsonl" | tail -1)"
assert_contains "$J" '"session_kind": "seat"' "a joined written now carries session_kind"
assert_contains "$J" '"repo": "od-alpha"' "and repo"
assert_contains "$J" '"branch": "main"' "and branch"
assert_contains "$(grep '"kind": "joined"' "$ODALOG/testhost.$OD_S1.jsonl" | tail -1)" '"session_kind": "interactive"' "a seat-less session's joined carries the record's kind"
assert_equals "$(python3 - "$SMINOS_PY" "$ODALOG/testhost.$OD_SEAT.jsonl" <<'PY'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("sminos_od", sys.argv[1])
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
evs = [json.loads(l) for l in open(sys.argv[2])]
print(S.latest_membership(evs))
PY
)" "joined" "and projects as joined"

# A second project, a waiting session in it on a branch of its own.
OD_B1=0d000003-0000-4000-8000-0000000000d3
OD_B2=0d000004-0000-4000-8000-0000000000d4
od_peer b1 ci-gate-keeper "$OD_B1" bg waiting "$ODB"
od_peer b2 b-idler "$OD_B2" interactive idle "$ODB"
run_in "$ODB" "$SMINOS" charge ci-gate-keeper "tending the release gate"
run "$SMINOS" list --state waiting,busy
assert_contains "$OUT" "ci-gate-keeper" "--state from a project directory widens to every project known here"
assert_not_contains "$OUT" "quiet-seat" "and narrows to the words named"
assert_not_contains "$OUT" "b-idler" "in every project"
run "$SMINOS" list --state idle
assert_contains "$OUT" "  odbeta  " "several projects shown: the rows are flat, with the project column"
assert_contains "$OUT" "  odalpha  " "each row naming its own"
run "$SMINOS" list --state waiting,nosuch
assert_rc 2 "$RC" "--state takes only the seven words"
run "$SMINOS" list --project odbeta
assert_contains "$OUT" "b-idler" "--project names a project"
assert_not_contains "$OUT" "quiet-seat" "and only it"
run "$SMINOS" list --machine test
assert_contains "$OUT" "quiet-seat" "--machine matches a machine by prefix"
assert_contains "$OUT" "b-idler" "across every project"
run "$SMINOS" list --machine elsewhere
assert_not_contains "$OUT" "quiet-seat" "and a machine that is not this one lists none of its sessions"
run "$SMINOS" list --org release gate
assert_contains "$OUT" "ci-gate-keeper" "list --org <words> matches the in-charge line"
assert_not_contains "$OUT" "b-idler" "every word"
run "$SMINOS" list --org feature-x
assert_contains "$OUT" "ci-gate-keeper" "list --org <words> matches the branch"
assert_contains "$OUT" "b-idler" "for every session on it"
assert_not_contains "$OUT" "quiet-seat" "and no other"

# find "<question>" (the session-search design's §3): one internal model call
# on the caller's first-party login, the corpus then the question on its
# standard input; the shorts it names checked against the corpus.
echo '{"env": {"GATEWAY_ONLY_KEY": "g", "ANTHROPIC_BASE_URL": "http://gateway.invalid"}}' > "$TEST_ROOT/gateway-settings.json"
STUB_FIND_RESULT='{"matches": [{"short": "0d000003", "why": "tends the release gate"}, {"short": "0dffffff", "why": "x"}], "note": ""}' \
  CLODEX_SETTINGS="$TEST_ROOT/gateway-settings.json" GATEWAY_ONLY_KEY=g ANTHROPIC_BASE_URL=http://gateway.invalid \
  ANTHROPIC_AUTH_TOKEN=gwtok ANTHROPIC_API_KEY=apikey ANTHROPIC_MODEL=a-model CLAUDE_CODE_USE_BEDROCK=1 \
  CLAUDE_CODE_OAUTH_TOKEN=first-party run "$SMINOS" find who tends the release gate
assert_rc 0 "$RC" "find answers with a match"
assert_contains "$OUT" "ci-gate-keeper [0d000003]" "find prints the session the model named, its list row"
assert_contains "$OUT" "  why: tends the release gate" "with why it fits"
assert_contains "$OUT" 'reach: sminos say "@0d000003 ..."' "and how to reach it"
assert_contains "$OUT" "(the model named 1 session that is not in the directory; left out)" "a short the corpus does not hold is dropped and counted"
FIND_CALL="$(grep -- '^-p --safe-mode' "$STUB_STATE/log/calls.log" | tail -1)"
assert_contains "$FIND_CALL" "-p --safe-mode --no-session-persistence --session-id" "find's call: safe mode, persisting nothing"
assert_contains "$FIND_CALL" "--model haiku --effort medium --tools  --output-format json" "haiku, no tools, a JSON result"
assert_not_contains "$FIND_CALL" "--bare" "never bare (an API key's auth)"
FIND_ENV="$(grep '^find-env:' "$STUB_STATE/log/calls.log" | tail -1)"
assert_contains "$FIND_ENV" "internal=1 marker=yes" "an internal process, marked before it starts"
assert_contains "$FIND_ENV" "base= token= key= model= bedrock= gateway= clodex= oauth=first-party" "no gateway, API key or provider switch reaches it; the first-party login does"
assert_equals "$(tail -c 36 "$STUB_STATE/log/find-prompt.txt")" "Question: who tends the release gate" "the question last on its standard input"
assert_contains "$(cat "$STUB_STATE/log/find-prompt.txt")" "[0d000003] ci-gate-keeper — odbeta on testhost" "after the corpus"
STUB_FIND_RESULT='{"matches": [], "note": "nobody translates dictionaries"}' run "$SMINOS" find who is translating the Klingon dictionary
assert_rc 4 "$RC" "find with no match exits 4"
assert_contains "$OUT" "no session matches: nobody translates dictionaries" "and says so with the model's note"
STUB_FORK_CRASH=1 run "$SMINOS" find anyone
assert_rc 1 "$RC" "a crashed call exits 1"
assert_contains "$OUT" "sminos: find: the model call failed (exit 3): stub: the engine crashed; list --org <words> lists the sessions some words match" "with its reason, and the keyword filter named"
STUB_FIND_RESULT='I found nobody.' run "$SMINOS" find anyone
assert_rc 1 "$RC" "an answer with no JSON object exits 1"
run "$SMINOS" find
assert_rc 2 "$RC" "find with no question is a usage error"
run "$SMINOS" list --org
assert_contains "$OUT" "quiet-seat" "--org lists every project"
assert_contains "$OUT" "b-idler" "both of them"
run "$SMINOS" list odbeta
assert_equals "$(head -1 <<<"$OUT")" "odbeta" "a project named positionally is still its own heading"

# --here: this machine, and every running session in no project.
OD_H1=0d000005-0000-4000-8000-0000000000d5
od_peer h1 home-session "$OD_H1" interactive busy "$ODH"
run_in "$ODH" "$SMINOS" list --here
assert_contains "$OUT" "(no project)" "--here lists the sessions in no project under their own heading"
assert_contains "$(sed -n '/(no project)/,$p' <<<"$OUT")" "home-session [0d000005]  interactive  busy" "with the row the engine's record gives"
assert_not_contains "$(sed -n '/(no project)/,$p' <<<"$OUT")" "devcloud-setup" "a member of a project is not listed there again, whatever its record's directory"
assert_contains "$OUT" "quiet-seat" "and the members on this machine"
run_in "$ODA" "$SMINOS" list --here
assert_contains "$OUT" "home-session" "wherever it runs"

# Inside a session, the list says which session the caller is, then ends with
# one cheap line on its subagents; list --subagents is the whole view: the
# counts, live ones nested under their parents, then those ended in the last
# minutes, every other one folded into a count; --all shows them with their
# ids. With no bridge for the session, the transcript tells, and a note says
# so.
OD_AG="$ODTX/$OD_S1/subagents"
mkdir -p "$OD_AG"
python3 - "$ODTX/$OD_S1.jsonl" "$OD_AG" <<'PY'
import json, sys
main, d = sys.argv[1], sys.argv[2]
def call(tid, desc, bg=False):
    inp = {"description": desc, "prompt": "p"}
    if bg:
        inp["run_in_background"] = True
    return {"type": "assistant", "uuid": "u-" + tid, "timestamp": "2026-10-18T10:00:00.000Z",
            "message": {"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": "Agent", "input": inp}]}}
def result(tid, tur, text="done"):
    return {"type": "user", "uuid": "r-" + tid, "timestamp": "2026-10-18T10:01:00.000Z", "toolUseResult": tur,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}}
with open(main, "a") as f:
    for row in (call("toolu_A", "scan the repo"), result("toolu_A", {"status": "completed"}),
                call("toolu_B", "watch the build", True),
                result("toolu_B", {"status": "async_launched", "agentId": "a2222222222222222"})):
        f.write(json.dumps(row) + "\n")
with open(d + "/agent-a1111111111111111.jsonl", "w") as f:
    for row in ({"type": "user", "uuid": "p-A", "timestamp": "2026-10-18T10:00:01.000Z",
                 "message": {"role": "user", "content": "scan the repo"}},
                {"type": "assistant", "uuid": "e-A", "timestamp": "2026-10-18T10:00:59.000Z",
                 "message": {"id": "mA", "role": "assistant", "stop_reason": "end_turn",
                             "content": [{"type": "text", "text": "scanned"}]}}):
        f.write(json.dumps(row) + "\n")
with open(d + "/agent-a2222222222222222.jsonl", "w") as f:
    f.write(json.dumps(call("toolu_C", "review the diff")) + "\n")
with open(d + "/agent-a3333333333333333.jsonl", "w") as f:
    f.write(json.dumps({"type": "user", "uuid": "p-C", "timestamp": "2026-10-18T10:00:02.000Z",
                        "message": {"role": "user", "content": "review the diff"}}) + "\n")
for name, meta in (("a1111111111111111", {"agentType": "Explore", "description": "scan the repo", "toolUseId": "toolu_A"}),
                   ("a2222222222222222", {"agentType": "general-purpose", "description": "watch the build",
                                          "toolUseId": "toolu_B", "requestShape": "background"}),
                   ("a3333333333333333", {"agentType": "doperpowers:reviewer-low", "description": "review the diff",
                                          "toolUseId": "toolu_C", "parentAgentId": "a2222222222222222"})):
    json.dump(meta, open("%s/agent-%s.meta.json" % (d, name), "w"))
PY
run_in "$ODA" env CLAUDE_CODE_SESSION_ID="$OD_S1" "$SMINOS" list
assert_contains "$OUT" "you: " "inside a session the list says who the caller is"
assert_contains "$(grep '^you: ' <<<"$OUT")" "[0d000001]" "by its alias and short"
assert_equals "$(tail -1 <<<"$OUT")" "subagents: 2 with a turn open (read from transcripts) — sminos list --subagents" \
  "and ends with one line on its subagents, from their transcripts' tails when no bridge answers"
assert_not_contains "$OUT" "a2222222222222222" "with no tree"
run_in "$ODA" env CLAUDE_CODE_SESSION_ID="$OD_S1" "$SMINOS" list --subagents
TREE="$(sed -n '/^subagents /,$p' <<<"$OUT")"
assert_equals "$(head -1 <<<"$TREE")" "subagents [2 running · 0 waiting on background]" \
  "list --subagents shows its subagents' counts"
assert_contains "$(sed -n 2p <<<"$TREE" | tr -s ' ')" " a2222222222222222 general-purpose watch the build running " "then its live subagents"
assert_contains "$(sed -n 2p <<<"$TREE")" "(disk) · in Agent " "each with its lifecycle, its source and what it does"
assert_contains "$(sed -n 3p <<<"$TREE")" "    a3333333333333333  " "nested under their parents"
assert_contains "$(sed -n 3p <<<"$TREE" | tr -s ' ')" " a3333333333333333 doperpowers:reviewer-low review the diff running " "with its type and description"
assert_contains "$(sed -n 4p <<<"$TREE" | tr -s ' ')" " a1111111111111111 Explore scan the repo completed " \
  "then the one that ended just now, its outcome"
assert_contains "$(sed -n 4p <<<"$TREE")" "s ago" "and how long ago"
assert_not_contains "$TREE" "done (on disk)" "with nothing else to fold behind a count"
assert_contains "$TREE" "note: no bridge runs in this session" "and a note says the lifecycle is the disk's"
run_in "$ODA" env CLAUDE_CODE_SESSION_ID="$OD_S1" "$SMINOS" list --subagents --all
assert_contains "$(sed -n '/^subagents /,$p' <<<"$OUT" | tr -s ' ')" " a1111111111111111 Explore scan the repo completed " \
  "--all shows the ended agent with its id"
run_in "$ODA" "$SMINOS" list
assert_not_contains "$OUT" "subagents" "outside a session there is no tree"
run_in "$ODA" env CLAUDE_CODE_SESSION_ID="$OD_S1" "$SMINOS" list --json
assert_equals "$(python3 -c 'import json, sys; print(type(json.loads(sys.argv[1])).__name__)' "$OUT")" "list" "--json stays the rows' list"

# Filters combine: a project named with --here keeps the sessions in no
# project out, as it keeps every other project's.
run_in "$ODH" "$SMINOS" list --project odalpha --here --json
assert_contains "$OUT" '"alias": "quiet-seat"' "--project with --here lists the project's members on this machine"
assert_not_contains "$OUT" "home-session" "and no session in no project"
run_in "$ODH" "$SMINOS" list odalpha --here
assert_not_contains "$OUT" "(no project)" "nor does a project named first"

# A remote session's published title is searched whatever line it is in
# charge of: its title is not its in-charge line when a higher source wins.
OD_R1=0d000006-0000-4000-8000-0000000000d6
python3 - "$SMINOS_PY" "$ODA" "$OD_R1" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos_od", sys.argv[1])
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
p, sid = S.resolve_project(sys.argv[2]), sys.argv[3]
S._append(p, "elsewhere/" + sid, [
    {"kind": "joined", "session": sid, "alias": "far-one", "name_source": "user", "machine": "elsewhere",
     "cwd": "/srv/x", "worktree": "", "role": "", "seat": "", "by": "", "session_kind": "interactive",
     "repo": "x", "branch": "main"},
    {"kind": "titled", "session": sid, "title": "unique-remote-title"},
    {"kind": "in-charge", "session": sid, "text": "an explicit line", "source": "set"}])
PY
run_in "$ODA" "$SMINOS" list --org unique-remote-title
assert_contains "$OUT" "far-one [0d000006]" "list --org <words> matches a remote session's published title under a set line"
assert_contains "$OUT" "works on: an explicit line" "while its row shows the line that wins"

# A socket that answers the probe and is gone before the frame: the record
# says the process runs, so nothing resumes it (a resume would copy it).
OD_FLIP=0d000007-0000-4000-8000-0000000000d7
cat > "$TEST_ROOT/oneshot.py" <<'PY'
import os, socket, sys
path = sys.argv[1]
srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
srv.bind(path)
srv.listen(1)
c, _ = srv.accept()   # the liveness probe: connect, then close
c.close()
srv.close()
os.unlink(path)
PY
python3 "$TEST_ROOT/oneshot.py" "$TEST_ROOT/od-flip.sock" & EXTRA_PIDS+=("$!")
for _ in $(seq 1 50); do [ -S "$TEST_ROOT/od-flip.sock" ] && break; sleep 0.05; done
od_peer flip flipper "$OD_FLIP" bg idle "$ODA" "$TEST_ROOT/od-flip.sock"
od_tx "$OD_FLIP"
"$SMINOS" seat add od-alpha flipper --session "$OD_FLIP" >/dev/null
: > "$STUB_STATE/log/calls.log"
run_in "$ODA" "$SMINOS" send od-alpha/flipper "are you there"
assert_rc 4 "$RC" "send whose inbox vanished after the probe, its process running, is refused (exit 4)"
assert_contains "$OUT" "runs, but its inbox does not answer" "saying why"
assert_equals "$(grep -c -- '--resume' "$STUB_STATE/log/calls.log" || true)" "0" "and resumes nothing"
# resume itself never launches over a running process it cannot stop: here
# the harness lists no row and the seat records no short to stop.
STUB_AGENTS_FAIL=1 run_in "$ODA" "$SMINOS" resume od-alpha/quiet-seat "go on"
assert_rc 1 "$RC" "resume of a running seat it cannot stop is refused"
assert_contains "$OUT" "still runs" "saying the session still runs"
assert_equals "$(grep -c -- '--resume' "$STUB_STATE/log/calls.log" || true)" "0" "and launches no resume"
# A short the seat recorded is no proof of a background job of this session (T2's M2): with no job list to show
# one, nothing is stopped and nothing launched.
"$SMINOS" meta set od-alpha/quiet-seat short 0d00ab02 >/dev/null
: > "$STUB_STATE/log/calls.log"
SMINOS_STOP_TIMEOUT=0.5 STUB_AGENTS_FAIL=1 run_in "$ODA" "$SMINOS" resume od-alpha/quiet-seat "go on"
assert_not_contains "$(cat "$STUB_STATE/log/calls.log")" "stop 0d00ab02" "resume never stops a short the seat recorded alone"
assert_rc 1 "$RC" "and, its process still running, refuses"
assert_contains "$OUT" "still runs" "saying the session still runs"
assert_equals "$(grep -c -- '--resume' "$STUB_STATE/log/calls.log" || true)" "0" "and launches no resume"
cd "$WORK"
rm -f "$HOME/.claude/sessions/od-"*.json

# ---- messages to the host and the in-charge line --------------------------------
# A session's <message> marks and async asks reach the project's log through
# the Stop / SessionStart hook (§4); every member has one in-charge line, set,
# named, derived by a headless internal fork, or the transcript's title (§5).
echo "messages to the host and the in-charge line:"
export SMINOS_HOME="$TEST_ROOT/hp-registry"
mkdir -m 700 "$SMINOS_HOME"
rm -f "$HOME/.claude/sessions/"*.json
unset CLAUDE_CODE_SESSION_ID
R3="$TEST_ROOT/hp-repo"
mkdir -p "$R3"
gitq init -q "$R3"
(cd "$R3" && "$SMINOS" project init --name hostdemo >/dev/null)
HP="$(smns_id "$R3")"
HPLOG="$SMINOS_HOME/projects/$HP/log"
TXD="$HOME/.claude/projects/hp-proj"
mkdir -p "$TXD"
cd "$R3"

# The mark grammar is the to-human mod's, ported: its own parse fixtures pin it.
while IFS= read -r line; do
  case "$line" in
    "ok "*) pass "mark parity: ${line#ok }" ;;
    *) fail "mark parity: ${line#FAIL }" ;;
  esac
done < <(python3 "$SCRIPT_DIR/marks_parity.py" "$PLUGIN_ROOT/skills/sminos/scripts" 2>&1)
# A peer frame's envelope round-trips the engine's parser (envelope_parity.py).
if python3 "$SCRIPT_DIR/envelope_parity.py" >"$TEST_ROOT/envelope.out" 2>&1; then
  pass "the peer envelope matches the engine's serializer ($(tail -1 "$TEST_ROOT/envelope.out"))"
else
  fail "the peer envelope matches the engine's serializer"; sed 's/^/    /' "$TEST_ROOT/envelope.out"
fi
# An inbox, as the engine serves one, writes nothing back and closes after the
# sender's end: the suites' stand-in and send_frame are held to it.
if python3 "$SCRIPT_DIR/test_inbox_contract.py" >"$TEST_ROOT/inbox-contract.out" 2>&1; then
  pass "the inbox stand-in and send_frame keep the engine's receiver contract (test_inbox_contract.py)"
else
  fail "the inbox stand-in and send_frame keep the engine's receiver contract (test_inbox_contract.py)"
  sed 's/^/    /' "$TEST_ROOT/inbox-contract.out"
fi
# The desk's canonical JSON is the hub's: DX1's shared numbers and digests pin it, with base64url and a log
# position's shape (codes_parity.py).
while IFS= read -r line; do
  case "$line" in "ok "*) pass "codes parity: ${line#ok }" ;; *) fail "codes parity: ${line#FAIL }" ;; esac
done < <(python3 "$SCRIPT_DIR/codes_parity.py" "$PLUGIN_ROOT/skills/sminos/scripts" "$SCRIPT_DIR/dx1-codes.json" 2>&1)
# A machine's own project has the id the hub computes: its shared vectors pin it (machine_project_parity.py).
while IFS= read -r line; do
  case "$line" in "ok "*) pass "machine project id parity: ${line#ok }" ;; *) fail "machine project id parity: ${line#FAIL }" ;; esac
done < <(python3 "$SCRIPT_DIR/machine_project_parity.py" "$PLUGIN_ROOT/skills/sminos/scripts" "$SCRIPT_DIR/machine-project-id.json" 2>&1)
# A repository's remote key and the id it derives: the vectors pin both (remote_key_parity.py).
while IFS= read -r line; do
  case "$line" in "ok "*) pass "remote key parity: ${line#ok }" ;; *) fail "remote key parity: ${line#FAIL }" ;; esac
done < <(python3 "$SCRIPT_DIR/remote_key_parity.py" "$PLUGIN_ROOT/skills/sminos/scripts" "$SCRIPT_DIR/remote-key.json" 2>&1)
# A directory's project by design §8's rule, as MAWS applies it too: MAWS's vectors, vendored and pinned
# (vectors/maws/, project_rule_parity.py), each case's project, source and folder, and the anchor comparison.
while IFS= read -r line; do
  case "$line" in
    "ok "*) pass "project rule parity: ${line#ok }" ;;
    "SKIP "*) echo "  skip project rule parity: ${line#SKIP }" ;;
    *" cases, 0 failed") ;;
    *) fail "project rule parity: ${line#FAIL }" ;;
  esac
done < <(python3 -B -I "$SCRIPT_DIR/project_rule_parity.py" "$PLUGIN_ROOT/skills/sminos/scripts" \
  "$SCRIPT_DIR/vectors/maws/project-rule.json" 2>&1)
# The rule where the vectors say nothing: a worktree's walk with no stored statement, a `.git` file with no
# `commondir` (no worktree), and `locations` kept with an empty `at`, the rule in force (test_project_rule.py).
if python3 -B "$SCRIPT_DIR/test_project_rule.py" > "$TEST_ROOT/project-rule.out" 2>&1; then
  pass "the rule beyond the vectors: worktrees with no statement, separate git dirs, submodules, an empty locations (test_project_rule.py)"
else
  fail "the rule beyond the vectors: worktrees with no statement, separate git dirs, submodules, an empty locations (test_project_rule.py)"
  sed 's/^/    /' "$TEST_ROOT/project-rule.out"
fi
# `project init` and `show` beside a stored statement (§E.5): init writes the id in effect and says the file does
# not decide; show names a .smns the statement overrides, both ids; a plain folder is `maws project add`'s.
if python3 -B "$SCRIPT_DIR/test_project_words.py" > "$TEST_ROOT/project-words.out" 2>&1; then
  pass "project init and show beside a stored statement: the id in effect, the overridden file, a plain folder (test_project_words.py)"
else
  fail "project init and show beside a stored statement: the id in effect, the overridden file, a plain folder (test_project_words.py)"
  sed 's/^/    /' "$TEST_ROOT/project-words.out"
fi
# Declared locations (§E.2): known checkouts a spawn is admitted into and the presence lists; a project held,
# registered rooted there with the hub, but where its entry says `hub: false` or it is the machine's own.
if python3 -B "$SCRIPT_DIR/test_declared.py" > "$TEST_ROOT/declared.out" 2>&1; then
  pass "declared locations: known checkouts, registered and held, hub: false and the machine project as today (test_declared.py)"
else
  fail "declared locations: known checkouts, registered and held, hub: false and the machine project as today (test_declared.py)"
  sed 's/^/    /' "$TEST_ROOT/declared.out"
fi
# The idle reads (sminos 1.46.1): what an idle uplink reads again, counted in calls and never in time, so a machine's
# load cannot fail it. Written with 1.46.1 and named by no gate until 2026-11-12.
if python3 -B "$SCRIPT_DIR/test_idle_reads.py" > "$TEST_ROOT/idle-reads.out" 2>&1; then
  pass "idle reads: an unchanged uplink.json never opened, a log listed again only once its directory moved, no getcwd outside a protected folder, one addressee index over a still log (test_idle_reads.py)"
else
  fail "idle reads: an unchanged uplink.json never opened, a log listed again only once its directory moved, no getcwd outside a protected folder, one addressee index over a still log (test_idle_reads.py)"
  sed 's/^/    /' "$TEST_ROOT/idle-reads.out"
fi
# The org frame's `locations` (§D, §E.3): kept with the directory in one write, a frame without them keeping the
# held ones, each kept gen acknowledged, the hello listing them; while a welcome promises them and none is kept, a
# session keeps its recorded project, so none moves twice.
if python3 -B "$SCRIPT_DIR/test_locations_kept.py" > "$TEST_ROOT/locations-kept.out" 2>&1; then
  pass "locations kept and acknowledged; the unknown state holds each session where it is recorded (test_locations_kept.py)"
else
  fail "locations kept and acknowledged; the unknown state holds each session where it is recorded (test_locations_kept.py)"
  sed 's/^/    /' "$TEST_ROOT/locations-kept.out"
fi
# Leaving (§E.4): a followed project with no folder here that complete frames lack for the counted period leaves the
# subscription and list --org, its log kept; disconnected or incomplete time adds nothing; a listing resets and
# brings it back; a held project never leaves.
if python3 -B "$SCRIPT_DIR/test_leaving.py" > "$TEST_ROOT/leaving.out" 2>&1; then
  pass "leaving: counted connected time under complete frames, reset by a listing, never a held project (test_leaving.py)"
else
  fail "leaving: counted connected time under complete frames, reset by a listing, never a held project (test_leaving.py)"
  sed 's/^/    /' "$TEST_ROOT/leaving.out"
fi
# daemon profile: the live uplink and daemon run profile themselves at a request riding the nudge; no look without a
# nudge, an older process untouched and said so, names and counts only, mode 0600.
if python3 -B "$SCRIPT_DIR/test_daemon_profile.py" > "$TEST_ROOT/daemon-profile.out" 2>&1; then
  pass "daemon profile: a window at a nudge's request, every thread, no idle look, an older daemon said so (test_daemon_profile.py)"
else
  fail "daemon profile: a window at a nudge's request, every thread, no idle look, an older daemon said so (test_daemon_profile.py)"
  sed 's/^/    /' "$TEST_ROOT/daemon-profile.out"
fi
# A copy that is not the pinned one fails, naming both hashes.
mkdir -p "$TEST_ROOT/rule-pin"
cp "$SCRIPT_DIR/vectors/maws/PIN.json" "$TEST_ROOT/rule-pin/"
{ cat "$SCRIPT_DIR/vectors/maws/project-rule.json"; echo; } > "$TEST_ROOT/rule-pin/project-rule.json"
set +e
OUT="$(python3 -B -I "$SCRIPT_DIR/project_rule_parity.py" "$PLUGIN_ROOT/skills/sminos/scripts" \
  "$TEST_ROOT/rule-pin/project-rule.json" 2>&1)"; RC=$?
set -e
PINNED="$(python3 -c 'import json, sys; p = json.load(open(sys.argv[1])); print(p["sha256"], p["commit"])' \
  "$SCRIPT_DIR/vectors/maws/PIN.json")"
VENDORED="$(python3 -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' \
  "$TEST_ROOT/rule-pin/project-rule.json")"
assert_contains "$OUT" "project-rule.json: vendored $VENDORED is not the pinned ${PINNED% *} (MAWS ${PINNED#* })" \
  "project rule parity: a vendored copy that is not the pinned one fails, naming both hashes"
assert_equals "$RC" "1" "project rule parity: and exits 1"
# The installed engine still stamps and reads `relocated` as launch_cwd reads
# it (engine_relocated_shape.py); where no engine is installed (CI) it says SKIP.
while IFS= read -r line; do
  case "$line" in
    "ok "*) pass "engine relocated shape: ${line#ok }" ;;
    "SKIP "*) echo "  skip engine relocated shape: ${line#SKIP }" ;;
    *) fail "engine relocated shape: ${line#FAIL }" ;;
  esac
done < <(python3 "$SCRIPT_DIR/engine_relocated_shape.py" 2>&1)

# Transcript records as the harness stores them (the shapes the ask design and
# a live 2.1.296 transcript record).
cat > "$TEST_ROOT/tx.py" <<'PY_TX'
import json, sys
ASK = "mcp__doperpowers__AskUserQuestion"
ASYNC_RESULT = ("Your questions are waiting for the human; this call does not wait for them. Their answer will "
                "reach you in a later message that quotes each question. Go on with work that does not depend on it.")
HEAD = "The human responded to your async AskUserQuestion (call %s): %s"
path, kind, args = sys.argv[1], sys.argv[2], sys.argv[3:]
base = {"isSidechain": False, "uuid": args[0] if args else ""}
if kind == "prompt":
    rec = {"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": args[1]}}
elif kind == "asst":
    rec = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": args[1]}]}}
elif kind == "peer":
    rec = {"type": "user", "origin": {"kind": "peer", "name": "other"}, "message": {"role": "user", "content":
           '<cross-session-message from="uds:/tmp/x.sock" from-name="other">\n%s\n</cross-session-message>' % args[1]}}
elif kind == "ask":   # uuid call async|blocking|keyless|native questions-json [tool name]
    inp = {"questions": json.loads(args[3])}
    if args[2] not in ("native", "keyless"):
        inp["async"] = args[2] == "async"
    rec = {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": args[1], "name": "AskUserQuestion" if args[2] == "native" else (args[4] if len(args) > 4 else ASK), "input": inp}]}}
elif kind == "result":   # uuid call text|ASYNC [error]
    rec = {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": args[1], "content": ASYNC_RESULT if args[2] == "ASYNC" else args[2],
         **({"is_error": True} if args[3:] == ["error"] else {})}]}}
elif kind == "msg":   # uuid call text [tool name] [lead text]: a message tool's call, after a text block when given
    lead = [{"type": "text", "text": args[4]}] if len(args) > 4 else []
    rec = {"type": "assistant", "message": {"role": "assistant", "content": lead + [
        {"type": "tool_use", "id": args[1], "name": args[3] if len(args) > 3 else "mcp__to-human__message", "input": {"text": args[2]}}]}}
elif kind == "deliver-att":
    rec = {"type": "attachment", "attachment": {"type": "hook_additional_context", "content": [HEAD % (args[1], args[2])],
                                                "hookName": "tool.call", "hookEvent": "PostToolUse"}}
elif kind == "deliver-prompt":   # uuid call text [plugin that submitted it]
    plugin = args[3] if len(args) > 3 else "doperpowers"
    rec = {"type": "user", "origin": {"kind": "plugin", "name": plugin}, "message": {"role": "user", "content":
           "The %s plugin sent a message:\n" % plugin + HEAD % (args[1], args[2]) + "\n\nThis is how Claude Code "
           "surfaces a prompt a plugin submits between turns — it starts this turn in the user's place. "
           "Address the message above."}}
elif kind == "asst-part":   # uuid message-id thinking|text text: one block of a message the harness writes per block
    block = {"type": "thinking", "thinking": args[3]} if args[2] == "thinking" else {"type": "text", "text": args[3]}
    rec = {"type": "assistant", "message": {"id": args[1], "role": "assistant", "content": [block]}}
elif kind == "title":
    rec, base = {"type": "ai-title", "aiTitle": args[0]}, {}
elif kind == "custom-title":   # what /rename writes; "" clears it
    rec, base = {"type": "custom-title", "customTitle": args[0]}, {}
elif kind == "sidechain":
    rec = {"type": "assistant", "isSidechain": True, "message": {"role": "assistant", "content": [{"type": "text", "text": args[1]}]}}
    base.pop("isSidechain")
elif kind in ("tool", "sidechain-tool"):   # uuid [count]: an assistant record of the model's tool calls
    calls = [{"type": "tool_use", "id": "toolu_%s_%d" % (args[0], i), "name": "Bash", "input": {"command": "true"}}
             for i in range(int(args[1]) if len(args) > 1 else 1)]
    rec = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Running."}] + calls}}
    if kind == "sidechain-tool":
        base["isSidechain"] = True
else:
    sys.exit("tx.py: unknown kind " + kind)
with open(path, "a") as f:
    f.write(json.dumps({**base, **rec}, ensure_ascii=False) + "\n")
PY_TX
tx() { python3 "$TEST_ROOT/tx.py" "$@"; }
hp_peer() { # name session nameSource kind — a running harness session in the project
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"%s","kind":"%s","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$2" "$1" "$3" "$4" "$R3" "$TEST_ROOT/in-$1.sock" > "$HOME/.claude/sessions/hp-$1.json"
}
sdk_peer() { # name session — a running sdk-ts session in the project
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"user","kind":"interactive","entrypoint":"sdk-ts","status":"busy","cwd":"%s"}\n' \
    "$SOCK_PID" "$2" "$1" "$R3" > "$HOME/.claude/sessions/hp-$1.json"
}
# The member mark its launcher sets: the pid that spawned the engine, here the
# parent of the process the sdk_peer records stand for.
sdk_mark() { ps -o ppid= -p "$SOCK_PID" | tr -d ' '; }
hp_events() { # session → "kind[:src]" words from its own writer file
  python3 -c 'import json, sys
for l in open(sys.argv[1]):
    e = json.loads(l)
    print(e["kind"] + (":" + e["src"] if e.get("src") else ""), end=" ")' "$HPLOG/testhost.$1.jsonl" 2>/dev/null || true
}
host_count() { "$SMINOS" chat hostdemo --host --json 2>/dev/null | grep -c '"kind"' || true; }

if python3 - "$PLUGIN_ROOT/hooks/hooks.json" <<'PY_WIRED'
import json, sys
hooks = json.load(open(sys.argv[1]))["hooks"]
def wired(event, matcher=None):
    return any("smns-record.sh" in h["command"] and (matcher is None or e.get("matcher") == matcher)
               for e in hooks.get(event, []) for h in e["hooks"])
assert wired("SessionStart", "startup|resume|clear|fork") and wired("Stop")
PY_WIRED
then pass "hooks.json runs the hook on Stop and on SessionStart (startup|resume|clear|fork)"
else fail "hooks.json runs the hook on Stop and on SessionStart (startup|resume|clear|fork)"; fi

# A session starts: the hook joins it and sets its export position at the
# transcript's start (the file does not exist yet).
HA=5a000001-0000-4000-8000-00000000005a
TA="$TXD/$HA.jsonl"
hp_peer ha "$HA" user interactive
hook_run SessionStart "$HA" "$R3" "$TA" startup
assert_equals "$(hp_events "$HA")" "joined " "the hook joins a session at its start"
assert_contains "$(cat "$HPLOG/testhost.$HA.jsonl")" '"alias": "ha", "name_source": "user"' "under its harness name"
assert_file_exists "$SMINOS_HOME/projects/$HP/cursors/export/$HA.json" "and initialises its export position"
assert_rc 0 "$HOOK_RC" "the hook exits 0"
assert_equals "$HOOK_OUT" "" "and prints nothing: a SessionStart hook's output would be read as context"

# One turn: marks in every form the grammar knows, a peer frame mid-turn.
tx "$TA" prompt a1000001 "parse it"
tx "$TA" asst a1000002 'Reading.
<message>done with the parser</message>
And `<message>not this</message>` is an example.'
tx "$TA" asst a1000003 'An example:
```
<message>fenced, not sent</message>
```
<to-human>an old mark</to-human>'
tx "$TA" peer a1000004 "your change renames a column I read"
tx "$TA" asst a1000005 '<message>outer <insight>inner</insight> tail</message>
<message>left open to the end'
tx "$TA" sidechain a1000006 '<message>a subagent writes this</message>'
hook_run Stop "$HA" "$R3" "$TA"
assert_equals "$(hp_events "$HA")" "joined message:a1000002#0 message:a1000003#0 message:a1000005#0 message:a1000005#1 message:a1000005#2 message:a1000005#3 " \
  "Stop records each span as a message, src record uuid and span index; marks after a peer frame too"
run "$SMINOS" chat hostdemo --host
assert_rc 0 "$RC" "chat --host exits 0"
assert_contains "$OUT" "ha: done with the parser" "chat --host prints the message attributed to its session"
assert_not_contains "$OUT" "not this" "a backticked tag is not a message to the host"
assert_not_contains "$OUT" "fenced, not sent" "nor a fenced one"
assert_contains "$OUT" "ha: an old mark" "an old <to-human> mark records as a message"
assert_contains "$OUT" "ha: inner" "a nested alias mark is a run of its own"
assert_contains "$OUT" "ha: tail" "and the outer mark resumes after it"
assert_contains "$OUT" "ha: left open to the end" "an unclosed mark runs to the end of the text"
assert_not_contains "$OUT" "a subagent writes this" "a sidechain record is not the session's"
assert_contains "$(cat "$HPLOG/testhost.$HA.jsonl")" '"kind": "message", "from": "ha", "to": "host", "text": "done with the parser", "src": "a1000002#0"' \
  "a message event carries from, to host, text, and src"
BEFORE="$(hp_events "$HA")"
hook_run Stop "$HA" "$R3" "$TA"
assert_equals "$(hp_events "$HA")" "$BEFORE" "a Stop replayed over the same transcript appends nothing"
run "$SMINOS" chat hostdemo
assert_not_contains "$OUT" "done with the parser" "the chat itself carries no host message"

# Asks: an async ask records a question with its labels; its delivery records
# the answer under the same src; a blocking ask, plugin or native, records nothing.
# A call with no async key is async by its result (the default), or blocking
# (one written before async defaulted to true).
Q1='[{"question":"Which backend?","header":"Backend","multiSelect":false,"options":[{"label":"Postgres","description":"running"},{"label":"SQLite","description":"a file"}]}]'
tx "$TA" prompt a2000001 "ask me"
tx "$TA" ask a2000002 toolu_async1 async "$Q1"
tx "$TA" result a2000003 toolu_async1 ASYNC
tx "$TA" ask a2000004 toolu_block1 blocking "$Q1"
tx "$TA" result a2000005 toolu_block1 'Your questions have been answered: "Which backend?"="SQLite". You can now continue with these answers in mind.'
tx "$TA" ask a2000006 toolu_native native "$Q1"
tx "$TA" result a2000007 toolu_native 'User has answered your questions: "Which backend?"="Postgres".'
tx "$TA" ask a2000008 toolu_refused async '[{"question":"Pick?","header":"P","multiSelect":false,"options":[{"label":"Only","description":""}]}]'
tx "$TA" result a2000009 toolu_refused '<tool_use_error>a question with fewer than 2 options</tool_use_error>'
tx "$TA" ask a200000b toolu_keyless_async keyless '[{"question":"Which shelf?","header":"Shelf","multiSelect":false,"options":[{"label":"Top","description":""},{"label":"Low","description":""}]}]'
tx "$TA" result a200000c toolu_keyless_async ASYNC
tx "$TA" ask a200000d toolu_keyless_block keyless "$Q1"
tx "$TA" result a200000e toolu_keyless_block 'Your questions have been answered: "Which backend?"="SQLite". You can now continue with these answers in mind.'
tx "$TA" asst a200000a "Asked; going on."
hook_run Stop "$HA" "$R3" "$TA"
assert_contains "$(hp_events "$HA")" "question:toolu_async1 " "an async ask the tool accepted records a question, src its call id"
assert_not_contains "$(hp_events "$HA")" "toolu_block1" "a blocking ask records nothing"
assert_not_contains "$(hp_events "$HA")" "toolu_native" "nor the native AskUserQuestion"
assert_not_contains "$(hp_events "$HA")" "toolu_refused" "nor an async call the tool refused"
assert_contains "$(hp_events "$HA")" "question:toolu_keyless_async " "a call with no async key the tool accepted as async records a question"
assert_not_contains "$(hp_events "$HA")" "toolu_keyless_block" "a call with no async key that blocked (before the default) records nothing"
assert_contains "$(grep toolu_async1 "$HPLOG/testhost.$HA.jsonl")" '"text": ["Which backend?"], "choices": ["Postgres", "SQLite"]' \
  "the question carries its text and its option labels"
run "$SMINOS" chat hostdemo --host
assert_contains "$OUT" "ha asks (open): Which backend?" "chat --host shows the question, open"
assert_contains "$OUT" "Postgres · SQLite" "with both labels"
tx "$TA" prompt a3000001 "later"
tx "$TA" deliver-att a3000002 toolu_async1 'Your questions have been answered: "Which backend?"="SQLite". You can now continue with these answers in mind.'
tx "$TA" asst a3000003 "Taking SQLite."
hook_run Stop "$HA" "$R3" "$TA"
assert_contains "$(hp_events "$HA")" "question:toolu_async1 " "the question stays"
assert_contains "$(hp_events "$HA")" "answered:toolu_async1 " "its delivery records answered with the same src"
assert_contains "$(grep '"kind": "answered"' "$HPLOG/testhost.$HA.jsonl")" '"from": "ha", "src": "toolu_async1", "text": "Your questions have been answered: \"Which backend?\"=\"SQLite\". You can now continue with these answers in mind."' \
  "carrying the engine's result text"
run "$SMINOS" chat hostdemo --host
assert_contains "$OUT" "ha asks: Which backend?" "an answered question is no longer open"
assert_contains "$OUT" '    answered: Your questions have been answered: "Which backend?"="SQLite".' "and its answer stands under it"
# A delivery the plugin submitted as a prompt, framed by the engine.
tx "$TA" ask a3000004 toolu_async2 async "$Q1"
tx "$TA" result a3000005 toolu_async2 ASYNC
tx "$TA" asst a3000006 "Asked again."
tx "$TA" deliver-prompt a3000007 toolu_async2 'Your questions have been answered: "Which backend?"="Postgres". You can now continue with these answers in mind.'
tx "$TA" asst a3000008 "Taking Postgres."
hook_run Stop "$HA" "$R3" "$TA"
assert_contains "$(grep '"src": "toolu_async2"' "$HPLOG/testhost.$HA.jsonl" | grep answered)" '=\"Postgres\". You can now continue with these answers in mind."' \
  "a plugin-submitted delivery records its answer without the engine's framing"
assert_equals "$(grep -c 'This is how Claude Code' "$HPLOG/testhost.$HA.jsonl" || true)" "0" "the framing is not part of it"
# The ask moves from the doperpowers plugin to sminos, so a transcript holds
# its calls and its deliveries under either plugin's name: each pairing exports.
tx "$TA" ask a3100001 toolu_old_name async "$Q1" mcp__doperpowers__AskUserQuestion
tx "$TA" result a3100002 toolu_old_name ASYNC
tx "$TA" ask a3100003 toolu_new_name async "$Q1" mcp__sminos__AskUserQuestion
tx "$TA" result a3100004 toolu_new_name ASYNC
tx "$TA" ask a3100005 toolu_other_frame async "$Q1" mcp__sminos__AskUserQuestion
tx "$TA" result a3100006 toolu_other_frame ASYNC
tx "$TA" asst a3100007 "Asked three times."
tx "$TA" deliver-prompt a3100008 toolu_old_name 'Your questions have been answered: "Which backend?"="SQLite".' sminos
tx "$TA" deliver-prompt a3100009 toolu_new_name 'Your questions have been answered: "Which backend?"="Postgres".' doperpowers
tx "$TA" deliver-prompt a310000a toolu_other_frame 'Your questions have been answered: "Which backend?"="Neither".' cua
tx "$TA" asst a310000b "Taking two."
hook_run Stop "$HA" "$R3" "$TA"
for event in question:toolu_old_name answered:toolu_old_name question:toolu_new_name answered:toolu_new_name; do
  assert_contains "$(hp_events "$HA")" "$event " "an async ask under either tool name, answered under either plugin's framing, records its question and its answer ($event)"
done
assert_contains "$(grep '"src": "toolu_old_name"' "$HPLOG/testhost.$HA.jsonl" | grep answered)" '=\"SQLite\"."' "the sminos framing's answer is the text after it"
assert_contains "$(hp_events "$HA")" "question:toolu_other_frame " "an ask whose delivery came under another plugin's framing records its question"
assert_not_contains "$(hp_events "$HA")" "answered:toolu_other_frame" "and no answer: another plugin's prompt carrying a delivery is not the ask's"
# A copy of the session (a resume the engine starts under a new id, source
# fork) starts with its transcript unwritten; with its first row the engine
# writes there the conversation it copied, the original's records with their
# own times. The copy exports none of them, and its answer to a question the
# original asked goes under the asker's writer; the original's own later
# answer to it appends nothing.
tx "$TA" ask a3000009 toolu_async3 async "$Q1"
tx "$TA" result a300000a toolu_async3 ASYNC
tx "$TA" asst a300000b "Asked a third."
hook_run Stop "$HA" "$R3" "$TA"
HCOPY=5a000009-0000-4000-8000-0000000000c5
TCOPY="$TXD/$HCOPY.jsonl"
hp_peer hcopy "$HCOPY" user interactive
hook_run SessionStart "$HCOPY" "$R3" "$TCOPY" fork
python3 -c 'import json, sys
with open(sys.argv[2], "a") as out:
    for l in open(sys.argv[1]):
        out.write(json.dumps({**json.loads(l), "timestamp": "2026-01-01T00:00:00.000Z"}) + "\n")' "$TA" "$TCOPY"
tx "$TCOPY" deliver-att c1000001 toolu_async3 'Your questions have been answered: "Which backend?"="SQLite". You can now continue with these answers in mind.'
tx "$TCOPY" deliver-att c1000002 toolu_orphan2 'Your questions have been answered: "Old?"="No".'
tx "$TCOPY" asst c1000003 '<message>taking SQLite</message>'
hook_run Stop "$HCOPY" "$R3" "$TCOPY"
assert_equals "$(hp_events "$HCOPY")" "joined answered:toolu_orphan2 message:c1000003#0 " \
  "a copy exports none of what it copied, nor its answer to its original's question; an answer no session asked stays its own"
assert_contains "$(grep '"kind": "answered"' "$HPLOG/testhost.$HA.jsonl" | grep toolu_async3)" '"from": "ha", "src": "toolu_async3", "text": "Your questions have been answered: \"Which backend?\"=\"SQLite\".' \
  "it is under the asker's writer, as the asker's"
tx "$TA" deliver-att a300000c toolu_async3 'Your questions have been answered: "Which backend?"="Postgres". You can now continue with these answers in mind.'
tx "$TA" asst a300000d "Taking Postgres."
hook_run Stop "$HA" "$R3" "$TA"
assert_equals "$(grep -c '"src": "toolu_async3"' "$HPLOG/testhost.$HA.jsonl")" "2" "the original's own later answer to it appends nothing"

# A session under MAWS asks through MAWS's own tool (mcp__maws__ask, blocking
# false), whose shape MAWS owns: maws-ask-async.jsonl is a live transcript of
# one, answered by MAWS's steer while the session was idle, and
# maws-ask-async-midturn.jsonl the same steer as the engine writes a prompt it
# took into a running turn (both built from MAWS's recorded fixtures). Its
# question records once its acceptance is on disk and its answer once the
# steer is, both under the call's id, and chat --host shows them as it shows
# the plugin's. MAWS registers its sessions with an sdk-ts entrypoint and
# marks them members (SMNS_MEMBER, its own pid, in the environment of each
# engine it spawns, which the engine's hooks inherit).
MAWS_CALL=toolu_016zBCDTWVXbAqbGdLyd1Zzj
HM=5d000001-0000-4000-8000-00000000005d
TM="$TXD/$HM.jsonl"
sdk_peer hm "$HM"
SMNS_MEMBER="$(sdk_mark)" hook_run SessionStart "$HM" "$R3" "$TM" startup
head -n 5 "$SCRIPT_DIR/maws-ask-async.jsonl" >> "$TM"
SMNS_MEMBER="$(sdk_mark)" hook_run Stop "$HM" "$R3" "$TM"
assert_equals "$(hp_events "$HM")" "joined question:$MAWS_CALL " "a MAWS async ask records a question at the Stop after its acceptance, src its call id"
assert_contains "$(grep "$MAWS_CALL" "$HPLOG/testhost.$HM.jsonl")" '"text": ["Proceed?"], "choices": ["Yes", "No"]' \
  "carrying its question and its option labels, as the plugin's does"
run "$SMINOS" chat hostdemo --host
assert_contains "$OUT" "hm asks (open): Proceed?" "chat --host shows the MAWS question, open"
assert_contains "$OUT" "    choices: Yes · No" "with its labels"
tail -n +6 "$SCRIPT_DIR/maws-ask-async.jsonl" >> "$TM"
SMNS_MEMBER="$(sdk_mark)" hook_run Stop "$HM" "$R3" "$TM"
assert_equals "$(hp_events "$HM")" "joined question:$MAWS_CALL answered:$MAWS_CALL " "its steer records answered under the same src"
assert_contains "$(grep '"kind": "answered"' "$HPLOG/testhost.$HM.jsonl")" '"from": "hm", "src": "'"$MAWS_CALL"'", "text": "1. Proceed? — Yes"' \
  "carrying the steer's answer lines, without its tag, header or result block"
run "$SMINOS" chat hostdemo --host
assert_contains "$OUT" "hm asks: Proceed?" "the answered MAWS question is no longer open"
assert_contains "$OUT" "    answered: 1. Proceed? — Yes" "and its answer stands under it"
SMNS_MEMBER="$(sdk_mark)" hook_run Stop "$HM" "$R3" "$TM"
assert_equals "$(hp_events "$HM")" "joined question:$MAWS_CALL answered:$MAWS_CALL " "a replayed Stop appends nothing"
# The steer taken into a running turn: one turn, one Stop, both events.
HN=5e000001-0000-4000-8000-00000000005e
TN="$TXD/$HN.jsonl"
MAWS_MID=toolu_01MidTurnMawsAskStandIn00
hp_peer hn "$HN" user interactive
hook_run SessionStart "$HN" "$R3" "$TN" startup
python3 - "$SCRIPT_DIR/maws-ask-async-midturn.jsonl" "$MAWS_CALL" "$MAWS_MID" >> "$TN" <<'PY_MID'
import sys
sys.stdout.write(open(sys.argv[1]).read().replace(sys.argv[2], sys.argv[3]))   # its own call id, so chat --host tells the two apart
PY_MID
hook_run Stop "$HN" "$R3" "$TN"
assert_equals "$(hp_events "$HN")" "joined question:$MAWS_MID answered:$MAWS_MID " "a steer the engine queued into the running turn records the answer too"
run "$SMINOS" chat hostdemo --host
assert_contains "$OUT" "hn asks: Proceed?" "chat --host shows that question answered"
# What is no async MAWS ask, or no answer to one: a blocking call (answered in
# its own result), a call made async whose result answered it anyway (MAWS
# holds a subagent's ask as blocking), a refused call, and steers that are not
# the human's (a peer quoting one) or whose result names another ask. Among
# them, an ask whose call reached MAWS without the engine's tool-use id, so
# MAWS accepted and steered it under its request id: it records under that id.
HO=5f000001-0000-4000-8000-00000000005f
TO="$TXD/$HO.jsonl"
hp_peer ho "$HO" user interactive
hook_run SessionStart "$HO" "$R3" "$TO" startup
python3 - "$SCRIPT_DIR/maws-ask-async.jsonl" "$MAWS_CALL" >> "$TO" <<'PY_NOT'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1])]
call = sys.argv[2]
use, accepted, steer = rows[2], rows[3], rows[5]
answered = steer["message"]["content"].split("```json\n")[1].rsplit("\n```", 1)[0]

def ask(new, blocking, result, is_error=False):
    u = json.loads(json.dumps(use).replace(call, new))
    u["message"]["content"][0]["input"]["blocking"] = blocking
    r = json.loads(json.dumps(accepted).replace(call, new))
    r["message"]["content"][0]["content"] = [{"type": "text", "text": result.replace(call, new)}]
    if is_error:
        r["message"]["content"][0]["is_error"] = True
    return [u, r]

def steer_as(new, text_call=None, origin=None):
    s = json.loads(json.dumps(steer).replace(call, new))
    if text_call:
        s["message"]["content"] = s["message"]["content"].replace('"askId": "%s"' % new, '"askId": "%s"' % text_call)
    if origin:
        s["origin"] = origin
    return [s]

out = ask("toolu_maws_blocking", True, answered) + ask("toolu_maws_held", False, answered) \
    + ask("toolu_maws_refused", False, "the session ended before the user answered", True) \
    + ask("toolu_maws_unnamed", False, json.dumps({"status": "asked", "askId": "req_maws_unnamed"}, indent=2)) \
    + steer_as("req_maws_unnamed") \
    + steer_as("toolu_maws_quoted", origin={"kind": "peer", "name": "other"}) \
    + steer_as("toolu_maws_mismatch", text_call="toolu_maws_else")
for r in out:
    print(json.dumps(r, ensure_ascii=False))
PY_NOT
hook_run Stop "$HO" "$R3" "$TO"
assert_equals "$(hp_events "$HO")" "joined question:req_maws_unnamed answered:req_maws_unnamed " \
  "an ask MAWS accepted under its request id records its question and answer under that id; a blocking, a held or a refused MAWS ask, a peer's quote and a mismatched steer record nothing"
# A Stop that reads the MAWS call before its acceptance reaches the transcript
# holds the export position before the call, so the next Stop still pairs the
# two and records the question.
HW=60000001-0000-4000-8000-000000000060
TW="$TXD/$HW.jsonl"
hp_peer hw "$HW" user interactive
hook_run SessionStart "$HW" "$R3" "$TW" startup
head -n 3 "$SCRIPT_DIR/maws-ask-async.jsonl" >> "$TW"
hook_run Stop "$HW" "$R3" "$TW"
assert_equals "$(hp_events "$HW")" "joined " "a MAWS ask whose acceptance is not on disk yet records no question"
sed -n 4,5p "$SCRIPT_DIR/maws-ask-async.jsonl" >> "$TW"
hook_run Stop "$HW" "$R3" "$TW"
assert_equals "$(hp_events "$HW")" "joined question:$MAWS_CALL " "the next Stop, its acceptance on disk, records the question under the call id"

# A message sent through a message tool (the to-human plugin's, and MAWS's
# own in a MAWS launch): an accepted call is a message at the call's place
# among the spans, src its call id; a refused call is none; a call whose
# result is not on disk yet holds the export position, so the next Stop
# still exports it, and never twice.
for MT in mcp__to-human__message mcp__maws__message; do
  case "$MT" in
    mcp__to-human__*) HT=61000001-0000-4000-8000-000000000061 MTA=mtplugin ;;
    *) HT=62000001-0000-4000-8000-000000000062 MTA=mtmaws ;;
  esac
  TT="$TXD/$HT.jsonl"
  hp_peer "$MTA" "$HT" user interactive
  hook_run SessionStart "$HT" "$R3" "$TT" startup
  tx "$TT" prompt m1000001 "tell me, then work"
  tx "$TT" asst m1000002 '<message>before the call</message>'
  tx "$TT" msg m1000003 toolu_msg1 'Approve the dialog on the mini at 07:15.' "$MT" '<message>in the same row, ahead of it</message>'
  tx "$TT" result m1000004 toolu_msg1 sent
  tx "$TT" msg m1000005 toolu_msg_refused 'from a subagent' "$MT"
  tx "$TT" result m1000006 toolu_msg_refused 'message is for the main conversation' error
  tx "$TT" asst m1000007 '<message>after the call</message>'
  tx "$TT" msg m1000008 toolu_msg2 'Its result is not on disk yet.' "$MT"
  hook_run Stop "$HT" "$R3" "$TT"
  assert_equals "$(hp_events "$HT")" "joined message:m1000002#0 message:m1000003#0 message:toolu_msg1 message:m1000007#0 " \
    "$MT: an accepted call records a message at its place among the spans, src its call id; a refused one and one with no result yet record nothing"
  assert_contains "$(grep toolu_msg1 "$HPLOG/testhost.$HT.jsonl")" '"kind": "message", "from": "'"$MTA"'", "to": "host", "text": "Approve the dialog on the mini at 07:15.", "src": "toolu_msg1"' \
    "$MT: the message carries from, to host, the call's text word for word, and src the call id"
  tx "$TT" result m1000009 toolu_msg2 sent
  tx "$TT" asst m100000a 'Done.'
  hook_run Stop "$HT" "$R3" "$TT"
  assert_equals "$(hp_events "$HT")" "joined message:m1000002#0 message:m1000003#0 message:toolu_msg1 message:m1000007#0 message:toolu_msg2 " \
    "$MT: the call that waited for its result held the export position: the next Stop records it"
  hook_run Stop "$HT" "$R3" "$TT"
  assert_equals "$(grep -c '"src": "toolu_msg' "$HPLOG/testhost.$HT.jsonl")" "2" "$MT: a Stop replayed records neither again"
  run "$SMINOS" chat hostdemo --host
  assert_contains "$OUT" "$MTA: Approve the dialog on the mini at 07:15." "$MT: chat --host prints the message as it prints a span"
done

# An export that died after the first of two spans in one record: the retry
# appends only the second.
tx "$TA" asst a4000001 '<message>first of two</message> <message>second of two</message>'
python3 - "$SMINOS_PY" "$HP" "$HA" <<'PY_HALF'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, s = mod.find_project(sys.argv[2]), sys.argv[3]
mod.log_append_batch(p, mod.writer_id(s), [{"kind": "message", "from": "ha", "to": "host", "text": "first of two", "src": "a4000001#0"}])
PY_HALF
hook_run Stop "$HA" "$R3" "$TA"
assert_equals "$(grep -c '"src": "a4000001#0"' "$HPLOG/testhost.$HA.jsonl")" "1" "the span already recorded is not recorded again"
assert_equals "$(grep -c '"src": "a4000001#1"' "$HPLOG/testhost.$HA.jsonl")" "1" "and the one after it is recorded once"

# A mark written before the process died, never exported: a resume keeps the
# position, and the next Stop exports it once.
tx "$TA" asst a5000001 '<message>written before the crash</message>'
hook_run SessionStart "$HA" "$R3" "$TA" resume
assert_not_contains "$(cat "$HPLOG/testhost.$HA.jsonl")" "written before the crash" "a SessionStart exports nothing"
tx "$TA" prompt a5000002 "back"
tx "$TA" asst a5000003 "Resumed."
hook_run Stop "$HA" "$R3" "$TA"
assert_equals "$(grep -c 'written before the crash' "$HPLOG/testhost.$HA.jsonl")" "1" "the resumed session's next Stop exports it once"
hook_run Stop "$HA" "$R3" "$TA"
assert_equals "$(grep -c 'written before the crash' "$HPLOG/testhost.$HA.jsonl")" "1" "and never again"

# The hook never blocks a turn: with the export lock, or the log's lock for
# the session's file, held by a stalled process, it gives up in time, appends
# nothing, and keeps the position; the next Stop exports.
tx "$TA" asst a6000001 '<message>while a lock is held</message>'
POS="$SMINOS_HOME/projects/$HP/cursors/export/$HA.json"
POS_BEFORE="$(cat "$POS")"
for held in "export lock:$SMINOS_HOME/projects/$HP/cursors/export/$HA.lock" "log lock:$HPLOG/testhost.$HA.jsonl.lock"; do
  rm -f "$TEST_ROOT/held" "$TEST_ROOT/release"
  python3 - "${held#*:}" "$TEST_ROOT/held" "$TEST_ROOT/release" <<'PY_HOLD' & holder=$!
import fcntl, os, sys, time
with open(sys.argv[1], 'a') as f:
    fcntl.flock(f, fcntl.LOCK_EX)
    open(sys.argv[2], 'w').close()
    while not os.path.exists(sys.argv[3]) and os.path.isdir(os.path.dirname(sys.argv[3])):   # ends with its run's directory
        time.sleep(0.05)
PY_HOLD
  for _ in $(seq 1 100); do [ -f "$TEST_ROOT/held" ] && break; sleep .05; done
  t0=$(date +%s)
  SMNS_RECORD_TIMEOUT=1 hook_run Stop "$HA" "$R3" "$TA"
  elapsed=$(( $(date +%s) - t0 ))
  touch "$TEST_ROOT/release"; wait "$holder"
  assert_rc 0 "$HOOK_RC" "with the ${held%%:*} held, the hook exits 0"
  assert_equals "$(( elapsed < 4 ))" "1" "promptly (${elapsed}s for a 1s bound)"
  assert_not_contains "$(cat "$HPLOG/testhost.$HA.jsonl")" "while a lock is held" "appending nothing"
  assert_equals "$(cat "$POS")" "$POS_BEFORE" "and keeping the export position"
done
assert_contains "$(tail -1 "$SMINOS_HOME/daemon.log")" "record: gave up after 1s" "the give-up is a line in daemon.log"
# A SessionStart cut short while it joins (the session file's lock held) has
# set the export position first: the first Stop exports the whole first turn,
# not only the trailing run past its last user-role record.
HJ=5c00000c-0000-4000-8000-00000000005c
TJ="$TXD/$HJ.jsonl"
hp_peer hj "$HJ" user interactive
rm -f "$TEST_ROOT/held" "$TEST_ROOT/release"
python3 - "$HPLOG/testhost.$HJ.jsonl.lock" "$TEST_ROOT/held" "$TEST_ROOT/release" <<'PY_HOLD' & holder=$!
import fcntl, os, sys, time
with open(sys.argv[1], 'a') as f:
    fcntl.flock(f, fcntl.LOCK_EX)
    open(sys.argv[2], 'w').close()
    while not os.path.exists(sys.argv[3]) and os.path.isdir(os.path.dirname(sys.argv[3])):   # ends with its run's directory
        time.sleep(0.05)
PY_HOLD
for _ in $(seq 1 100); do [ -f "$TEST_ROOT/held" ] && break; sleep .05; done
SMNS_RECORD_TIMEOUT=1 hook_run SessionStart "$HJ" "$R3" "$TJ" startup
touch "$TEST_ROOT/release"; wait "$holder"
assert_rc 0 "$HOOK_RC" "a SessionStart whose join outlasts the hook's bound exits 0"
assert_equals "$(hp_events "$HJ")" "" "without joining"
assert_file_exists "$SMINOS_HOME/projects/$HP/cursors/export/$HJ.json" "having set the export position first"
tx "$TJ" prompt f1000001 "go"
tx "$TJ" asst f1000002 '<message>early in the first turn</message>'
tx "$TJ" result f1000003 toolu_f1 "ok"
tx "$TJ" asst f1000004 '<message>end of the first turn</message>'
hook_run Stop "$HJ" "$R3" "$TJ"
assert_contains "$(hp_events "$HJ")" "joined " "its first Stop joins it"
assert_contains "$(hp_events "$HJ")" "message:f1000002#0 message:f1000004#0" "and exports the whole first turn, a tool result in between"
rm -f "$HOME/.claude/sessions/hp-hj.json"
# With migrate's lock held elsewhere, the hook neither migrates nor exports.
rm -f "$TEST_ROOT/held" "$TEST_ROOT/release"
python3 - "$HOME/.claude/.agora-migrate.lock" "$TEST_ROOT/held" "$TEST_ROOT/release" <<'PY_HOLD' & holder=$!
import fcntl, os, sys, time
with open(sys.argv[1], 'a') as f:
    fcntl.flock(f, fcntl.LOCK_EX)
    open(sys.argv[2], 'w').close()
    while not os.path.exists(sys.argv[3]) and os.path.isdir(os.path.dirname(sys.argv[3])):   # ends with its run's directory
        time.sleep(0.05)
PY_HOLD
for _ in $(seq 1 100); do [ -f "$TEST_ROOT/held" ] && break; sleep .05; done
t0=$(date +%s)
SMNS_RECORD_TIMEOUT=1 hook_run Stop "$HA" "$R3" "$TA"
elapsed=$(( $(date +%s) - t0 ))
touch "$TEST_ROOT/release"; wait "$holder"
assert_rc 0 "$HOOK_RC" "with migrate's lock held, the hook exits 0"
assert_equals "$(( elapsed < 4 ))" "1" "promptly (${elapsed}s for a 1s bound)"
assert_not_contains "$(cat "$HPLOG/testhost.$HA.jsonl")" "while a lock is held" "exporting nothing"
assert_equals "$(cat "$POS")" "$POS_BEFORE" "and keeping the export position"
assert_contains "$(tail -1 "$SMINOS_HOME/daemon.log")" "migrate's lock held elsewhere" "saying so in daemon.log"
# A migration step is never cut short: a colliding aside board merged by the
# hook, its merge outlasting the hook's bound, completes once and only once.
MG="$TEST_ROOT/mergehome"
mkdir -p "$MG/.claude/sessions" "$MG/sminos/groups/g1" "$MG/sminos.v2-20260101T000000Z/groups/g1"
chmod 700 "$MG/sminos"
printf '{"id":1,"ts":"t","from":"human","title":"","cwd":"/","branch":"","text":"root one"}\n' > "$MG/sminos/groups/g1/board.jsonl"
printf '{"id":1,"ts":"t","from":"human","title":"","cwd":"/","branch":"","text":"aside one"}\n{"id":2,"ts":"t","from":"human","title":"","cwd":"/","branch":"","text":"aside two"}\n' \
  > "$MG/sminos.v2-20260101T000000Z/groups/g1/board.jsonl"
HOME="$MG" SMINOS_HOME="$MG/sminos" SMNS_RECORD_TIMEOUT=0.2 SMINOS_TEST_MERGE_PAUSE=0.6 hook_run Stop "$HA" "$R3" "$TA"
assert_rc 0 "$HOOK_RC" "a hook whose migration outlasts its bound exits 0"
HOME="$MG" SMINOS_HOME="$MG/sminos" SMNS_RECORD_TIMEOUT=0.2 hook_run Stop "$HA" "$R3" "$TA"
board_check() { python3 -c 'import json, sys
posts = [json.loads(l) for l in open(sys.argv[1])]
print(len(posts), sorted(p["id"] for p in posts) == list(range(1, len(posts) + 1)), sorted(p["text"] for p in posts))' "$1"; }
assert_equals "$(board_check "$MG/sminos/groups/g1/board.jsonl")" "3 True ['aside one', 'aside two', 'root one']" \
  "the board holds each post once, every line whole, ids in sequence, after a second run"
if ls -d "$MG/sminos.v2-"* >/dev/null 2>&1; then fail "the merged aside is gone"; else pass "the merged aside is gone"; fi
# A migration step's own lock is waited for only until the hook's deadline: a
# step that cannot have it is skipped untouched, and a later call does it.
MW="$TEST_ROOT/migwait"
mkdir -p "$MW/.claude/sessions" "$MW/sminos/chats" "$MW/sminos/projects/$HP/log"
chmod 700 "$MW/sminos"
NEEDY=7b00000c-0000-4000-8000-00000000007b
printf '{"uuid":"%s","current":"%s","alias":"needy","status":"idle","cwd":"%s"}' "$NEEDY" "$NEEDY" "$R3" > "$MW/sminos/$NEEDY.json"
chmod 600 "$MW/sminos/$NEEDY.json"
hold_lock() { # path — hold an exclusive flock on it until $TEST_ROOT/release appears
  rm -f "$TEST_ROOT/held" "$TEST_ROOT/release"
  python3 - "$1" "$TEST_ROOT/held" "$TEST_ROOT/release" <<'PY_HOLD' & holder=$!
import fcntl, os, sys, time
with open(sys.argv[1], 'a') as f:
    fcntl.flock(f, fcntl.LOCK_EX)
    open(sys.argv[2], 'w').close()
    while not os.path.exists(sys.argv[3]) and os.path.isdir(os.path.dirname(sys.argv[3])):   # ends with its run's directory
        time.sleep(0.05)
PY_HOLD
  for _ in $(seq 1 100); do [ -f "$TEST_ROOT/held" ] && break; sleep .05; done
}
mw_hook() { # timed: sets elapsed
  local t0
  t0=$(date +%s)
  HOME="$MW" SMINOS_HOME="$MW/sminos" SMNS_RECORD_TIMEOUT=1 hook_run Stop "$HA" "$R3" "$TA"
  elapsed=$(( $(date +%s) - t0 ))
}
needy_group() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("group", "<none>"))' "$MW/sminos/$NEEDY.json"; }
hold_lock "$MW/sminos/.metalock"
mw_hook
touch "$TEST_ROOT/release"; wait "$holder"
assert_rc 0 "$HOOK_RC" "with .metalock held, a hook whose migration must stamp a seat record exits 0"
assert_equals "$(( elapsed < 4 ))" "1" "promptly (${elapsed}s for a 1s bound)"
assert_equals "$(needy_group)" "<none>" "leaving the record untouched"
assert_contains "$(cat "$MW/sminos/daemon.log")" "migrate: skipped migrating record ${NEEDY:0:8} — .metalock held past the deadline" "and saying what it skipped"
mw_hook
assert_equals "$(needy_group)" "hp-repo" "once the lock is free, a later call stamps it"
# A pending legacy chat import, its project's log lock held.
printf '{"id":1,"ts":"2026-01-01T00:00:00Z","from":"human","to":[],"mode":"broadcast","text":"legacy hello"}\n' > "$MW/sminos/chats/$NEEDY.jsonl"
# The chat's own lock held (the previous CLI appends under it): the import
# waits for it only until the deadline, and takes nothing meanwhile.
hold_lock "$MW/sminos/chats/$NEEDY.lock"
mw_hook
touch "$TEST_ROOT/release"; wait "$holder"
assert_rc 0 "$HOOK_RC" "with the chat's own lock held, a hook whose migration must import it exits 0"
assert_equals "$(( elapsed < 4 ))" "1" "promptly (${elapsed}s for a 1s bound)"
assert_file_exists "$MW/sminos/chats/$NEEDY.jsonl" "leaving the chat in place"
assert_file_absent "$MW/sminos/projects/$HP/log/legacy.$NEEDY.jsonl" "importing nothing"
assert_contains "$(cat "$MW/sminos/daemon.log")" "migrate: skipped importing chat ${NEEDY:0:8} — chats/$NEEDY.lock held past the deadline" "saying which lock it waited for"
hold_lock "$MW/sminos/projects/$HP/log/.sync.lock"
mw_hook
touch "$TEST_ROOT/release"; wait "$holder"
assert_rc 0 "$HOOK_RC" "with the log's .sync.lock held, a hook whose migration must import a chat exits 0"
assert_equals "$(( elapsed < 4 ))" "1" "promptly (${elapsed}s for a 1s bound)"
assert_file_exists "$MW/sminos/chats/$NEEDY.jsonl" "leaving the chat to import"
assert_file_absent "$MW/sminos/projects/$HP/log/legacy.$NEEDY.jsonl" "writing nothing into the log"
assert_equals "$(find "$MW/sminos/projects/$HP/log" -name '.tmp-*' | wc -l | tr -d ' ')" "0" "and leaving no temporary file"
assert_contains "$(cat "$MW/sminos/daemon.log")" "migrate: skipped importing chat ${NEEDY:0:8} — the log's .sync.lock held past the deadline" "saying what it skipped"
mw_hook
assert_contains "$(cat "$MW/sminos/projects/$HP/log/legacy.$NEEDY.jsonl" 2>/dev/null)" "legacy hello" "once the lock is free, a later call imports it"
assert_file_exists "$MW/sminos/chats/$NEEDY.jsonl.imported" "and sets the chat aside as imported"
hook_run Stop "$HA" "$R3" "$TA"
assert_equals "$(grep -c 'while a lock is held' "$HPLOG/testhost.$HA.jsonl")" "1" "once the locks are free, the next Stop exports"

# No position at all (the plugin arrived mid-session): the first Stop exports
# the trailing run of assistant records and nothing before the peer frame.
HB=5b000002-0000-4000-8000-00000000005b
TB="$TXD/$HB.jsonl"
hp_peer hb "$HB" derived interactive
tx "$TB" prompt b1000001 "go"
tx "$TB" asst b1000002 '<message>before the frame</message>'
tx "$TB" peer b1000003 "a peer interrupts"
tx "$TB" asst b1000004 '<message>after the frame</message>'
hook_run Stop "$HB" "$R3" "$TB"
assert_contains "$(cat "$HPLOG/testhost.$HB.jsonl")" "after the frame" "a first Stop with no position exports the trailing run"
assert_not_contains "$(cat "$HPLOG/testhost.$HB.jsonl")" "before the frame" "and nothing before the peer frame"
assert_equals "$(hp_events "$HB" | cut -d' ' -f1)" "joined" "joining the session first"
tx "$TB" asst b1000005 '<message>next turn</message>'
hook_run Stop "$HB" "$R3" "$TB"
assert_contains "$(cat "$HPLOG/testhost.$HB.jsonl")" "next turn" "from there the position carries on"
assert_not_contains "$(cat "$HPLOG/testhost.$HB.jsonl")" "before the frame" "and the earlier mark stays out"
# An answer to a question the log never held (asked before the plugin came) stands alone.
tx "$TB" deliver-att b1000006 toolu_orphan 'Your questions have been answered: "Old?"="Yes".'
tx "$TB" asst b1000007 "Noted."
hook_run Stop "$HB" "$R3" "$TB"
run "$SMINOS" chat hostdemo --host
assert_contains "$OUT" 'hb answered (call toolu_orphan): Your questions have been answered: "Old?"="Yes".' "an answer with no question in the log is shown on its own"
run "$SMINOS" chat hostdemo --host --kind message
assert_rc 2 "$RC" "chat --host takes no --kind"
# The harness flushes its transcript every 100 ms and starts the Stop hooks
# without a flush: the turn's last record can land after the hook started.
# The Stop payload's last_assistant_message is what the hook waits for.
hook_stop_last() { # session cwd transcript last-message
  python3 -c 'import json, sys
print(json.dumps({"session_id": sys.argv[1], "cwd": sys.argv[2], "transcript_path": sys.argv[3],
                  "hook_event_name": "Stop", "last_assistant_message": sys.argv[4]}))' "$1" "$2" "$3" "$4" \
    | CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" "$HOOK" > /dev/null 2>&1
}
tx "$TB" prompt b2000001 "one more"
hook_stop_last "$HB" "$R3" "$TB" "<message>flushed late</message>" & LATE=$!
sleep 0.4
tx "$TB" asst b2000002 '<message>flushed late</message>'
wait "$LATE"
assert_equals "$(grep -c 'flushed late' "$HPLOG/testhost.$HB.jsonl" || true)" "1" "a Stop whose last message lands after the hook started waits for it and exports it"
# A message the harness writes as one record per block (thinking, then text)
# is found by its text blocks joined, as the payload carries it.
tx "$TB" prompt b2000003 "and another"
hook_stop_last "$HB" "$R3" "$TB" $'<message>two blocks</message>\nsecond paragraph' & LATE=$!
sleep 0.3
tx "$TB" asst-part b2000004 msg_two thinking "considering"
tx "$TB" asst-part b2000005 msg_two text "<message>two blocks</message>"
sleep 0.3
tx "$TB" asst-part b2000006 msg_two text "second paragraph"
T0="$(python3 -c 'import time; print(time.time())')"
wait "$LATE"
TOOK="$(python3 -c 'import sys, time; print("%.2f" % (time.time() - float(sys.argv[1])))' "$T0")"
assert_equals "$(grep -c '"text": "two blocks"' "$HPLOG/testhost.$HB.jsonl" || true)" "1" "a message split into one record per block is found by its joined text"
# Matched, not timed out: the deadline (2 s from the hook's start, about
# 1.3 s after the last block landed) would hold the hook far longer.
if python3 -c 'import sys; sys.exit(not float(sys.argv[1]) < 0.8)' "$TOOK"; then
  pass "the wait ends as soon as the whole message is on the transcript (${TOOK}s after its last block)"
else fail "the wait ends as soon as the whole message is on the transcript"; echo "    took ${TOOK}s after its last block"; fi
# The wait is for the turn's own answer: the same mark earlier, not yet
# exported, does not end it while a tool result stands after it.
tx "$TB" prompt b2000011 "again"
tx "$TB" asst b2000012 '<message>Done.</message>'
tx "$TB" result b2000013 toolu_b2 "ok"
hook_stop_last "$HB" "$R3" "$TB" "<message>Done.</message>" & LATE=$!
sleep 0.6
tx "$TB" asst b2000014 '<message>Done.</message>'
wait "$LATE"
assert_contains "$(hp_events "$HB")" "message:b2000012#0 message:b2000014#0" "an earlier identical mark does not end the wait: the turn's answer is exported by its own Stop"
# At the deadline the export takes what is there; the next Stop the rest.
tx "$TB" prompt b2000007 "last"
tx "$TB" asst b2000008 '<message>on disk in time</message>'
T0="$(python3 -c 'import time; print(time.time())')"
hook_stop_last "$HB" "$R3" "$TB" "<message>still in the queue</message>"
TOOK="$(python3 -c 'import sys, time; print("%.1f" % (time.time() - float(sys.argv[1])))' "$T0")"
assert_equals "$(grep -c 'on disk in time' "$HPLOG/testhost.$HB.jsonl" || true)" "1" "a last message that never lands: the export takes what is there"
if python3 -c 'import sys; sys.exit(not (1.5 <= float(sys.argv[1]) < 4.5))' "$TOOK"; then
  pass "after waiting out the flush bound, inside the record budget (${TOOK}s)"
else fail "after waiting out the flush bound, inside the record budget"; echo "    took ${TOOK}s"; fi
assert_not_contains "$(cat "$HPLOG/testhost.$HB.jsonl")" "still in the queue" "nothing is recorded for the one not yet on disk"
tx "$TB" asst b2000009 '<message>still in the queue</message>'
hook_run Stop "$HB" "$R3" "$TB"
assert_equals "$(grep -c 'still in the queue' "$HPLOG/testhost.$HB.jsonl" || true)" "1" "the next Stop exports it once it is on disk"
# A turn that ends on a message tool's result, with no response after it (an
# Esc, a hook that stops the continuation, a turn end the engine asked for):
# the payload's last message is empty, and the result can still be queued.
# The Stop waits for it under the same bound, so the message is exported now
# rather than at the next Stop.
for MT in mcp__to-human__message mcp__maws__message; do
  tag="${MT#mcp__}"; tag="${tag%%__*}"
  tx "$TB" prompt "b3-$tag-1" "tell me and stop"
  tx "$TB" msg "b3-$tag-2" "toolu_flush_$tag" "sent as the turn ended ($tag)" "$MT"
  hook_stop_last "$HB" "$R3" "$TB" "" & LATE=$!
  sleep 0.4
  tx "$TB" result "b3-$tag-3" "toolu_flush_$tag" sent
  wait "$LATE"
  assert_equals "$(grep -c '"src": "toolu_flush_'"$tag"'"' "$HPLOG/testhost.$HB.jsonl" || true)" "1" \
    "$MT: a Stop whose transcript ends on the call, its result landing after the hook started, exports the message"
done
# The wait itself, driven step by step (the hook above may start after the
# result is down on a slow runner): await_flush is seen holding on the open
# call before its result is written, and ends once it is. (Written to a file
# first: bash 3.2 misparses a heredoc inside a process substitution.)
cat > "$TEST_ROOT/flush-wait.py" <<'PY_WAIT'
import importlib.util, json, sys, threading, time
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
path = sys.argv[2]

def row(f, r):
    f.write(json.dumps({"isSidechain": False, **r}) + "\n")

def call(name, call_id, uuid):
    return {"type": "assistant", "uuid": uuid, "message": {"id": "msg_" + uuid, "role": "assistant", "content": [
        {"type": "tool_use", "id": call_id, "name": name, "input": {"text": "waiting on " + call_id}}]}}

def result(call_id, uuid):
    return {"type": "user", "uuid": uuid, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": call_id, "content": "sent"}]}}

def check(ok, what):
    print(("ok " if ok else "FAIL ") + what)

real, seen = mod._message_call_open, threading.Event()
def spy(t):
    is_open = real(t)
    if is_open:
        seen.set()
    return is_open
mod._message_call_open = spy
for name in mod.MESSAGE_TOOLS:
    seen.clear()
    with open(path, "w") as f:
        row(f, {"type": "user", "uuid": "p", "message": {"role": "user", "content": "go"}})
        row(f, call(name, "toolu_w", "w1"))
    out = {}
    waiter = threading.Thread(target=lambda: out.setdefault("done", mod.await_flush(path, "", time.time() + 10)))
    waiter.start()
    entered = seen.wait(5)
    time.sleep(0.3)
    held = waiter.is_alive()
    with open(path, "a") as f:
        row(f, result("toolu_w", "w2"))
    waiter.join(5)
    check(entered and held, "%s: with an empty last message, the wait holds on an open call at the tail" % name)
    check(not waiter.is_alive() and out.get("done") is True, "%s: and ends, True, once its result is written" % name)
    # A result that never comes: at the deadline the export takes what is there.
    with open(path, "w") as f:
        row(f, call(name, "toolu_never", "n1"))
    t0 = time.time()
    done = mod.await_flush(path, "", t0 + 0.4)
    check(done is False and 0.3 <= time.time() - t0 < 2, "%s: a result that never lands ends the wait at the deadline, False" % name)
# What holds no wait: a call answered, then a response after it; a call of another tool.
with open(path, "w") as f:
    row(f, call(mod.MESSAGE_TOOLS[0], "toolu_a", "a1"))
    row(f, result("toolu_a", "a2"))
    row(f, {"type": "assistant", "uuid": "a3", "message": {"id": "msg_a3", "role": "assistant", "content": [{"type": "text", "text": "Done."}]}})
check(real(path) is False, "an answered call with a response after it holds no wait")
with open(path, "w") as f:
    row(f, call("Bash", "toolu_b", "b1"))
check(real(path) is False, "another tool's open call holds no wait")
PY_WAIT
while IFS= read -r line; do
  case "$line" in "ok "*) pass "flush wait: ${line#ok }" ;; *) fail "flush wait: ${line#FAIL }" ;; esac
done < <(python3 "$TEST_ROOT/flush-wait.py" "$SMINOS_PY" "$TEST_ROOT/flush-wait.jsonl" 2>&1)
# The window is chosen before grouping: an answer given now to a question
# asked long ago shows, its question beneath it, by default and since today.
HQ=6f00000a-0000-4000-8000-00000000006f
python3 - "$HPLOG/testhost.$HQ.jsonl" "$HQ" <<'PY_OLDQ'
import datetime, json, sys
w = "testhost/" + sys.argv[2]
t = datetime.datetime.now(datetime.timezone.utc)
now = t.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (t.microsecond // 1000)
rows = [{"ts": "2000-01-01T00:00:00.000Z", "kind": "question", "from": "hq", "to": "host", "text": ["Old question?"],
         "choices": ["Yes", "No"], "src": "toolu_old"}]
rows += [{"ts": "2000-01-02T00:00:%02d.000Z" % i, "kind": "message", "from": "hq", "to": "host", "text": "filler %d" % i,
          "src": "q%d#0" % i} for i in range(35)]
rows += [{"ts": now, "kind": "answered", "from": "hq", "src": "toolu_old", "text": "Your questions have been answered: \"Old question?\"=\"Yes\"."}]
with open(sys.argv[1], "w") as f:
    for seq, r in enumerate(rows, 1):
        f.write(json.dumps({"ts": r.pop("ts"), "writer": w, "seq": seq, **r}) + "\n")
PY_OLDQ
TODAY="$(date -u +%Y-%m-%d)"
for window in "" "--since $TODAY"; do
  # shellcheck disable=SC2086
  run "$SMINOS" chat hostdemo --host $window
  assert_contains "$OUT" 'hq answered (call toolu_old): Your questions have been answered: "Old question?"="Yes".' "an answer whose question is outside the window shows (${window:-default})"
  assert_contains "$OUT" "    to: Old question? (asked 2000-01-01 00:00)" "with its question beneath it (${window:-default})"
  assert_not_contains "$OUT" "hq asks" "and the question itself stays outside the window (${window:-default})"
done
run "$SMINOS" chat hostdemo --host --since "$TODAY" --json
assert_contains "$(printf '%s\n' "$OUT" | grep toolu_old | head -1)" '"kind": "question"' "--json gives the question first, as context"
assert_contains "$(printf '%s\n' "$OUT" | grep toolu_old | tail -1)" '"kind": "answered"' "then the answer"
assert_not_contains "$OUT" "filler" "and nothing else outside the window"
rm -f "$HPLOG/testhost.$HQ.jsonl"
# A machine cut over to its endpoint (RL10's first welcome writes
# daemon/identity.json) keeps a hub project's host events in its host store
# from then on (O12 M8): chat --host reads the store beside the log's older
# ones, a question asked before the cutover with its answer after it beneath.
mkdir -m 700 "$SMINOS_HOME/daemon"
printf '{"org": "org-cut", "hub": "https://hub.test", "name": "testhost", "former": {}, "ref": "machine-ref", "enrolled": "2026-10-01T00:00:00Z", "cutover": "2026-10-27T00:00:00Z", "build": "x"}\n' \
  > "$SMINOS_HOME/daemon/identity.json"
chmod 600 "$SMINOS_HOME/daemon/identity.json"
HXR="$TEST_ROOT/hx-repo"
mkdir -p "$HXR"
gitq init -q "$HXR"
(cd "$HXR" && "$SMINOS" project init --hub --name hostcut >/dev/null)
HXP="$(smns_id "$HXR")"
HX=5f00000c-0000-4000-8000-00000000005f
TX="$TXD/$HX.jsonl"
python3 - "$SMINOS_HOME/projects/$HXP/log/testhost.$HX.jsonl" "$HX" <<'PY_CUTQ'
import json, sys
with open(sys.argv[1], "w") as f:
    f.write(json.dumps({"ts": "2026-10-01T00:00:00.000Z", "writer": "testhost/" + sys.argv[2], "seq": 1, "kind": "question",
                        "from": "hx", "to": "host", "text": ["Cut over?"], "choices": ["Yes", "No"], "src": "toolu_cut"}) + "\n")
PY_CUTQ
printf '{"pid":%s,"sessionId":"%s","name":"hx","nameSource":"user","kind":"interactive","status":"idle","cwd":"%s"}\n' \
  "$SOCK_PID" "$HX" "$HXR" > "$HOME/.claude/sessions/hp-hx.json"
hook_run SessionStart "$HX" "$HXR" "$TX" startup
tx "$TX" prompt x1000001 "later"
tx "$TX" deliver-att x1000002 toolu_cut 'Your questions have been answered: "Cut over?"="Yes".'
tx "$TX" asst x1000003 '<message>cut over</message>'
hook_run Stop "$HX" "$HXR" "$TX"
assert_equals "$(python3 -c 'import json, sys; print(" ".join(json.loads(l)["kind"] for l in open(sys.argv[1])))' \
  "$SMINOS_HOME/projects/$HXP/host/testhost.$HX.jsonl" 2>/dev/null)" "answered message" \
  "after the cutover, a hub project's answer and message are in its host store"
assert_not_contains "$(cat "$SMINOS_HOME/projects/$HXP/log/testhost.$HX.jsonl")" '"answered"' "and not in its log"
run "$SMINOS" chat hostcut --host
assert_contains "$OUT" "hx asks: Cut over?" "chat --host shows the question from the log, answered"
assert_contains "$OUT" '    answered: Your questions have been answered: "Cut over?"="Yes".' "its answer from the store beneath it"
assert_contains "$OUT" "hx: cut over" "and the store's message after it"
rm -f "$SMINOS_HOME/daemon/identity.json" "$HOME/.claude/sessions/hp-hx.json"
# Every reading chat reconciles first, the host view too.
HR=7a00000b-0000-4000-8000-00000000007a
hp_peer hr "$HR" derived interactive
run "$SMINOS" chat hostdemo --host
assert_equals "$(hp_events "$HR")" "joined " "a first host read joins a live session"

# Who is not a member records nothing: another tool's headless run, a session
# in no project, an internal fork.
HS=5c000003-0000-4000-8000-00000000005c
hp_peer tool "$HS" derived sdk
tx "$TXD/$HS.jsonl" asst c1000001 '<message>from a tool run</message>'
hook_run SessionStart "$HS" "$R3" "$TXD/$HS.jsonl" startup
hook_run Stop "$HS" "$R3" "$TXD/$HS.jsonl"
assert_file_absent "$HPLOG/testhost.$HS.jsonl" "a session of another kind records nothing"
assert_rc 0 "$HOOK_RC" "and the hook exits 0"
mkdir -p "$TEST_ROOT/hp-nowhere"
NOW_HOMES="$(ls "$SMINOS_HOME/projects" | wc -l | tr -d ' ')"
hook_run SessionStart "$HA" "$TEST_ROOT/hp-nowhere" "$TA" startup
hook_run Stop "$HA" "$TEST_ROOT/hp-nowhere" "$TA"
assert_equals "$(ls "$SMINOS_HOME/projects" | wc -l | tr -d ' ')" "$NOW_HOMES" "a session in no project records nothing anywhere"
HI=5d000004-0000-4000-8000-00000000005d
hp_peer fork "$HI" derived interactive
tx "$TXD/$HI.jsonl" asst d1000001 '<message>a fork answers</message>'
SMNS_INTERNAL=1 hook_run SessionStart "$HI" "$R3" "$TXD/$HI.jsonl" fork
SMNS_INTERNAL=1 hook_run Stop "$HI" "$R3" "$TXD/$HI.jsonl"
assert_file_absent "$HPLOG/testhost.$HI.jsonl" "an internal fork records nothing"
rm -f "$HOME/.claude/sessions/hp-fork.json" "$HOME/.claude/sessions/hp-tool.json"

# The harness record not yet written at SessionStart: no join on no evidence,
# but the position is set, so the first turn's marks all count at its Stop.
HC=5e000005-0000-4000-8000-00000000005e
TC="$TXD/$HC.jsonl"
hook_run SessionStart "$HC" "$R3" "$TC" startup
assert_file_absent "$HPLOG/testhost.$HC.jsonl" "a session the harness has not registered yet is not joined at its start"
assert_file_exists "$SMINOS_HOME/projects/$HP/cursors/export/$HC.json" "but its export position is set"
hp_peer hc "$HC" derived interactive
tx "$TC" prompt e1000001 "first"
tx "$TC" asst e1000002 '<message>first mark</message>'
tx "$TC" peer e1000003 "a frame"
tx "$TC" asst e1000004 '<message>second mark</message>'
hook_run Stop "$HC" "$R3" "$TC"
assert_equals "$(hp_events "$HC")" "joined message:e1000002#0 message:e1000004#0 " "its Stop joins it and exports the whole first turn"

# The in-charge line: charge beats a derived line; a derived line beats a name
# the human set; the name beats the transcript's title.
run "$SMINOS" list --json
assert_equals "$(json_row ha charge)" "ha" "a user-named member's line is its name"
assert_equals "$(json_row ha charge_source)" "name" "sourced from the name"
run "$SMINOS" list
assert_equals "$(printf '%s\n' "$OUT" | grep '^  ha ' | grep -c 'works on' || true)" "0" "list does not print the name twice"
python3 - "$SMINOS_PY" "$HP" "$HA" <<'PY_DERIVED'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
mod.lifecycle(mod.find_project(sys.argv[2]), sys.argv[3], "in-charge", text="a derived guess", source="derived")
PY_DERIVED
assert_equals "$(json_row ha charge)|$(json_row ha charge_source)" "a derived guess|derived" "a derived line beats the name"
run "$SMINOS" charge hb "owns the GUI tool"
assert_rc 0 "$RC" "the operator sets a member's line"
assert_contains "$(tail -1 "$HPLOG/testhost.$HB.jsonl")" '"kind": "in-charge", "session": "'"$HB"'", "text": "owns the GUI tool", "source": "set"' \
  "as a set in-charge event in the member's own file"
run "$SMINOS" list
assert_contains "$OUT" "owns the GUI tool" "list shows the line"
assert_equals "$(json_row hb charge_source)" "set" "list --json says it was set"
CLAUDE_CODE_SESSION_ID="$HA" run "$SMINOS" charge "parser"
assert_rc 0 "$RC" "a session sets its own line"
run "$SMINOS" list
assert_contains "$OUT" "  ha " "the member keeps its alias"
assert_contains "$OUT" "parser" "and shows the line it set"
assert_equals "$(json_row ha charge_source)" "set" "charge beats a name the human set"
run "$SMINOS" charge "orphan line"
assert_rc 2 "$RC" "the operator names the member"
run "$SMINOS" charge hb "two" "three"
assert_rc 2 "$RC" "a line given as several words is refused: quote it"
tx "$TC" title "구글 테이크아웃 Gemini 대화 기록"
assert_equals "$(json_row hc charge)" "구글 테이크아웃 Gemini 대화 기록" "with no line set, named, or derived, the transcript's latest title"
assert_equals "$(json_row hc charge_source)" "title" "sourced from the title"
# The title is the harness's "Session name": the name /rename gave it, else the generated one.
tx "$TC" custom-title "interactive learning"
tx "$TC" title "구글 테이크아웃 Gemini 대화 기록"
assert_equals "$(json_row hc charge)" "interactive learning" \
  "a name /rename gave the session is its title, however recent the generated one (the harness re-appends both)"
tx "$TC" custom-title ""
assert_equals "$(json_row hc charge)" "구글 테이크아웃 Gemini 대화 기록" "an empty one clears it: the generated title again"

# derive: a headless internal fork answers; nothing of it stays.
# Every derive prompt asks the question, then the summary (SUMMARY_ASK, the
# session-search design's §1a), and closes on the lines it asks for.
DERIVE_QUESTION_NOW="In one line of at most 120 characters: what does this session work on in this project — its standing area of work, not its latest step? Name the work, not a claim to it: no session owns an area."
SUMMARY_ASK_NOW="$(cat <<'SUMMARY_ASK'
Then three lines that summarize this session's work now, for a session in another project that has never seen this conversation and is deciding whether to ask you about something:
doing: the task in hand and how far it has got
made: what you own or have produced, named so that session can find it: file and spec paths, PR and issue numbers with their repository, the decisions taken
next: what you are waiting on, and what comes next
Name everything by what it is, never by a label coined in this conversation (a milestone, finding or step number, a nickname for a piece of work) unless you say what it stands for. At most 200 characters a line. Write the three lines afresh each time, whether or not the line above changes.
SUMMARY_ASK
)"
DERIVE_PROMPT_NOW="$DERIVE_QUESTION_NOW"$'\n'"$SUMMARY_ASK_NOW"$'\nAnswer with these four lines only.'
HD=5f000006-0000-4000-8000-00000000005f
TD="$TXD/$HD.jsonl"
hp_peer hd "$HD" derived interactive
# The threshold is ten tool calls by the session's own model in its main
# conversation: not the human's prompts, not a subagent's calls.
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do tx "$TD" prompt "f00000$i" "prompt $i"; tx "$TD" asst "f10000$i" "answer $i"; done
tx "$TD" tool f2000001 4
tx "$TD" tool f2000002 5
tx "$TD" sidechain-tool f2000003 6
tx "$TD" tool f2000002 1   # a block the engine wrote again, its id the same: counted once
run "$SMINOS" derive hd
assert_contains "$OUT" "hd: not derived — 9 tool calls, needs 10" "a session whose model made nine tool calls is not derived, the count named"
assert_not_contains "$(cat "$HPLOG/testhost.$HD.jsonl" 2>/dev/null)" "in-charge" "however many prompts its human typed, and however many calls a subagent made"
tx "$TD" tool f2000004
tx "$TD" peer f0000011 "a frame is not a prompt"
run "$SMINOS" list --json
MEMBERS_BEFORE="$(printf '%s' "$OUT" | grep -c '"session"')"
HOST_BEFORE="$(host_count)"
TX_BEFORE="$(find "$HOME/.claude/projects" -name '*.jsonl' | wc -l | tr -d ' ')"
: > "$STUB_STATE/fork-list.json"
STUB_FORK_LIST=1 STUB_FORK_RESULT='<message>Keeps the stub tool working.
A second line.</message>' run "$SMINOS" derive hd
assert_rc 0 "$RC" "derive exits 0"
assert_contains "$OUT" "hd: Keeps the stub tool working." "derive prints the one-line answer, marks stripped, first line"
assert_contains "$OUT" "sminos: derive hd via headless fork · cache read 0 · input 0" "and says on stderr how it asked: a session with no bridge, the headless fork"
assert_contains "$(tail -1 "$HPLOG/testhost.$HD.jsonl")" '"text": "Keeps the stub tool working.", "source": "derived"' "and records it as a derived line"
assert_equals "$(json_row hd charge_source)" "derived" "list --json says the line was derived"
run "$SMINOS" list --json
assert_equals "$(printf '%s' "$OUT" | grep -c '"session"')" "$MEMBERS_BEFORE" "list --json has the same number of members after"
assert_not_contains "$(cat "$STUB_STATE/fork-list.json")" "stubfork" "nor during the fork: its session is marked internal"
assert_contains "$(cat "$STUB_STATE/fork-list.json")" '"alias": "hd"' "while the members stay listed"
assert_equals "$(host_count)" "$HOST_BEFORE" "the host stream has no new line"
assert_equals "$(find "$HOME/.claude/projects" -name '*.jsonl' | wc -l | tr -d ' ')" "$TX_BEFORE" "the fork's transcript is deleted"
assert_contains "$(grep 'fork-env:' "$STUB_STATE/log/calls.log" | tail -1)" "internal=1 marker=yes" "the fork runs with SMNS_INTERNAL set and its pid marked before it starts"
assert_contains "$(grep 'fork-env:' "$STUB_STATE/log/calls.log" | tail -1)" "nocache=1" "and is sent uncached: nothing would read the cache it wrote"
assert_contains "$(grep 'fork-env:' "$STUB_STATE/log/calls.log" | tail -1)" "tools=[] mode=[<unset>]" "with no tools and no permission mode: a session with no bridge gets today's fork"
FORK_ARGV="$(grep -- '--fork-session' "$STUB_STATE/log/calls.log" | tail -1)"
if grep -Eq -- "^-p --resume $HD --fork-session --session-id [0-9a-f-]{36} --safe-mode --no-session-persistence --model haiku --effort medium --tools  --output-format json In one line of at most 120 characters: what does this session work on" <<<"$FORK_ARGV"; then
  pass "the fork is the headless resume the design names, its id pinned, in safe mode and persisting nothing, the prompt last"
else fail "the fork is the headless resume the design names, its id pinned, in safe mode and persisting nothing, the prompt last"; echo "    in: $FORK_ARGV"; fi
assert_equals "$(ls "$SMINOS_HOME/internal" 2>/dev/null | wc -l | tr -d ' ')" "0" "and its marker is removed"
FORK_ID="$(sed -n 's/.*--session-id \([0-9a-f-]*\).*/\1/p' <<<"$FORK_ARGV")"
assert_file_absent "$HPLOG/testhost.$FORK_ID.jsonl" "and the hook recorded nothing for the fork"
run "$SMINOS" derive hd
assert_contains "$OUT" "not derived" "a session derived within six hours is not derived again"
# Past the six hours, a session whose transcript was not written since its
# line (a stopped one never retired, say) is not forked again: the same
# conversation gives the same answer.
python3 - "$HPLOG/testhost.$HD.jsonl" "$TD" <<'PY_IDLE'
import json, os, sys, time
rows = [json.loads(l) for l in open(sys.argv[1])]
for e in rows:
    if e.get("kind") == "in-charge":
        e["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 7 * 3600))
open(sys.argv[1], "w").write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows))
t = time.time() - 8 * 3600
os.utime(sys.argv[2], (t, t))
PY_IDLE
HD_FORKS="$(grep -c -- "--resume $HD --fork-session" "$STUB_STATE/log/calls.log" || true)"
run "$SMINOS" derive hd
assert_contains "$OUT" "hd: not derived — no activity since its last line, " "a transcript unchanged since its line, past the six hours, is not derived again"
assert_equals "$(grep -c -- "--resume $HD --fork-session" "$STUB_STATE/log/calls.log" || true)" "$HD_FORKS" "(no fork was started for it)"
# Within one second: a transcript last written at .800 is idle for a line
# written at .900 of the same second (the line's milliseconds count).
python3 - "$HPLOG/testhost.$HD.jsonl" "$TD" <<'PY_SAME_SECOND'
import json, os, sys, time
whole = int(time.time() - 7 * 3600)
rows = [json.loads(l) for l in open(sys.argv[1])]
for e in rows:
    if e.get("kind") == "in-charge":
        e["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(whole)) + ".900Z"
open(sys.argv[1], "w").write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows))
os.utime(sys.argv[2], (whole + 0.8, whole + 0.8))
PY_SAME_SECOND
run "$SMINOS" derive hd
assert_contains "$OUT" "hd: not derived — no activity since its last line, " "a transcript written earlier in the same second as its line is idle too"
assert_equals "$(grep -c -- "--resume $HD --fork-session" "$STUB_STATE/log/calls.log" || true)" "$HD_FORKS" "(no fork was started for it)"
tx "$TD" asst f3000001 "one more turn"
run "$SMINOS" derive hd
assert_contains "$OUT" "hd: owns the stub tool" "once one more record is written, it is derived again"
# Every compaction derives again at once (smns-derive.sh runs derive --compacted):
# the pacing rules are waived, nothing else is, and nothing is counted (the
# session-search design's §2, replacing the every-third count of
# docs/doperpowers/specs/2026-11-08-sminos-derive-on-compact-design.md §4).
run "$SMINOS" derive hd
assert_contains "$OUT" "hd: not derived — derived" "a plain derive right after its line refuses"
HD_FORKS="$(grep -c -- "--resume $HD --fork-session" "$STUB_STATE/log/calls.log" || true)"
STUB_FORK_RESULT="Owns the compacted stub." run "$SMINOS" derive hd --compacted
assert_contains "$OUT" "hd: Owns the compacted stub." "derive --compacted derives a member whose line is minutes old"
assert_contains "$(tail -1 "$HPLOG/testhost.$HD.jsonl")" '"text": "Owns the compacted stub.", "source": "derived"' "and records the new line"
STUB_FORK_RESULT="Owns the compacted stub, again." run "$SMINOS" derive hd --compacted
assert_contains "$OUT" "hd: Owns the compacted stub, again." "and so does the compaction right after it"
assert_equals "$(grep -c -- "--resume $HD --fork-session" "$STUB_STATE/log/calls.log" || true)" "$((HD_FORKS + 2))" \
  "two compactions in a row, two forks"
assert_file_absent "$SMINOS_HOME/compactions" "and no compaction is counted"
run "$SMINOS" derive hd
assert_contains "$OUT" "hd: not derived — derived" "the compaction's line restarts the six-hour spacing"
# A set line (a spawn's brief, an operator's charge) is a placeholder: the
# next derived line replaces it, whatever runs the derive
# (2026-11-08-sminos-derive-on-compact-design.md §6).
tx "$TA" tool h8000001 10
CLAUDE_CODE_SESSION_ID="$HA" run "$SMINOS" charge "parser"
run "$SMINOS" derive ha
assert_contains "$OUT" "ha: not derived — derived" "a set line refuses no derive: only its last derived line's spacing holds one"
CLAUDE_CODE_SESSION_ID="$HA" run "$SMINOS" status ha "drafting the parser"
STUB_FORK_RESULT="Owns the parser rewrite." run "$SMINOS" derive ha --compacted
assert_contains "$OUT" "ha: Owns the parser rewrite." "--compacted derives over a set line"
assert_contains "$OUT" "ha now: (cleared at compaction)" "and clears its now: status"
assert_equals "$(json_row ha charge)|$(json_row ha charge_source)" "Owns the parser rewrite.|derived" "the line derived after the set one wins"
assert_equals "$(json_row ha status)" "" "the status is cleared in the log"
run "$SMINOS" derive ha --compacted
assert_not_contains "$OUT" "now: (cleared" "a status already clear writes nothing"
CLAUDE_CODE_SESSION_ID="$HA" run "$SMINOS" charge "parser, again"
assert_equals "$(json_row ha charge)|$(json_row ha charge_source)" "parser, again|set" "a line set after it wins again"
HF=6f00000a-0000-4000-8000-00000000006f
hp_peer hf "$HF" derived interactive
tx "$TXD/$HF.jsonl" tool h9000001 9
run "$SMINOS" derive hf --compacted
assert_contains "$OUT" "hf: not derived — 9 tool calls, needs 10" "and still asks for ten tool calls by the session's model"
run "$SMINOS" derive --all --compacted
assert_rc 2 "$RC" "--compacted speaks for one session: with --all it is a usage error"
# Within one writer's file seq orders a set and a derived line, never ts: a
# clock stepped back, or two lines in one millisecond, leave the later line
# the later (latest_across_writers).
ha_append() { # source text ts-offset-seconds → an in-charge line of ha's, written by lifecycle, its ts the latest's plus the offset
  python3 - "$SMINOS_PY" "$HP" "$HA" "$@" <<'PY_HA_APPEND'
import calendar, importlib.util, sys, time
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, sid, source, text, offset = mod.find_project(sys.argv[2]), *sys.argv[3:]
last = [e for e in mod.log_read(p, kinds=("in-charge",)) if e.get("session") == sid][-1]["ts"]
t = calendar.timegm(time.strptime(last[:19], "%Y-%m-%dT%H:%M:%S")) + int(offset)
ts = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + last[19:]
mod.now = lambda ms=False: ts
mod.lifecycle(p, sid, "in-charge", text=text, source=source)
PY_HA_APPEND
}
ha_append derived "Owns the parser, derived under a clock stepped back." -60
assert_equals "$(json_row ha charge)|$(json_row ha charge_source)" "Owns the parser, derived under a clock stepped back.|derived" \
  "a line derived after a set one in the same file wins, its ts earlier"
ha_append set "parser, set in the same millisecond" 0
assert_equals "$(json_row ha charge)|$(json_row ha charge_source)" "parser, set in the same millisecond|set" \
  "and a line set after it with the same ts wins back"
ha_append derived "Owns the parser, derived in the same millisecond." 0
assert_equals "$(json_row ha charge)|$(json_row ha charge_source)" "Owns the parser, derived in the same millisecond.|derived" \
  "as a line derived after that with the same ts wins in turn"
ha_append derived "" 0
assert_equals "$(json_row ha charge)|$(json_row ha charge_source)" "parser, set in the same millisecond|set" \
  "a derived line written empty after it is no line: the set one stands"
# A derive whose fork is answering while a line is set records its own,
# later line: a set line stands only until the next derived one.
tx "$TXD/$HF.jsonl" tool h9000002 1
STUB_FORK_SLEEP=3 STUB_FORK_RESULT="Owns the fixture, from a slow fork." "$SMINOS" derive hf > "$TEST_ROOT/hf-derive.out" 2>&1 & HF_DERIVE=$!
hf_forking() { grep -q -- "--resume $HF --fork-session" "$STUB_STATE/log/calls.log"; }
wait_until hf_forking || true
CLAUDE_CODE_SESSION_ID="$HF" run "$SMINOS" charge "fixtures, set while it forked"
wait "$HF_DERIVE"
assert_contains "$(cat "$TEST_ROOT/hf-derive.out")" "hf: Owns the fixture, from a slow fork." \
  "a derive whose fork answered after a line was set records its line"
assert_equals "$(json_row hf charge)|$(json_row hf charge_source)" "Owns the fixture, from a slow fork.|derived" "which replaces the set one"
# The hook: the compaction's SessionStart payload starts the derive detached
# and returns at once, printing nothing into the session's context.
DERIVE_HOOK="$PLUGIN_ROOT/hooks/smns-derive.sh"
hd_forks() { grep -c -- "--resume $HD --fork-session" "$STUB_STATE/log/calls.log" || true; }
HD_FORKS="$(hd_forks)"
HOOK_START=$SECONDS
HOOK_OUT="$(printf '{"session_id":"%s","hook_event_name":"SessionStart","source":"compact","cwd":"%s"}' "$HD" "$R3" \
  | STUB_FORK_SLEEP=4 STUB_FORK_RESULT="Owns the stub after its compaction." CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" "$DERIVE_HOOK")"
assert_rc 0 "$?" "the compaction hook exits 0"
assert_equals "$HOOK_OUT" "" "and prints nothing (its stdout would reach the model)"
# The fork takes four seconds: a hook that waited on it could not be back in two,
# nor find the line still unwritten.
if [ $((SECONDS - HOOK_START)) -le 2 ]; then pass "and returns without waiting on the derive"; else
  fail "and returns without waiting on the derive"; fi
assert_not_contains "$(tail -1 "$HPLOG/testhost.$HD.jsonl")" "Owns the stub after its compaction." \
  "(the derive still runs when the hook is back)"
hd_derived_after_compaction() { grep -q '"text": "Owns the stub after its compaction."' "$HPLOG/testhost.$HD.jsonl"; }
wait_until hd_derived_after_compaction || true
assert_contains "$(tail -1 "$HPLOG/testhost.$HD.jsonl")" '"text": "Owns the stub after its compaction.", "source": "derived"' \
  "the derive it started records the session's line, minutes after the last"
assert_equals "$(hd_forks)" "$((HD_FORKS + 1))" "through one fork"
# A failed fork's reason is said only on stderr: the hook keeps it in daemon.log,
# where the daemon's derive --all keeps its own, and still prints nothing.
HOOK_OUT="$(printf '{"session_id":"%s","source":"compact"}' "$HD" \
  | STUB_FORK_FAIL=1 STUB_FORK_RESULT="API Error: 401 compaction-hook-probe" CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" "$DERIVE_HOOK")"
assert_equals "$HOOK_OUT" "" "a failing derive prints nothing into the session either"
hd_failure_logged() { grep -q "compaction-hook-probe" "$SMINOS_HOME/daemon.log" 2>/dev/null; }
wait_until hd_failure_logged || true
assert_contains "$(grep "compaction-hook-probe" "$SMINOS_HOME/daemon.log" 2>/dev/null)" "derive hd failed" \
  "and its reason survives in daemon.log"
rm -f "$SMINOS_HOME/derive-failed/$HD"
HD_FORKS="$(hd_forks)"
printf '{"session_id":"%s","source":"compact"}' "$HD" | SMNS_INTERNAL=1 CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" "$DERIVE_HOOK"
printf '{"session_id":"not-a-session","source":"compact"}' | CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" "$DERIVE_HOOK"
sleep 1
assert_equals "$(hd_forks)" "$HD_FORKS" "in an internal fork, or with no session id, the hook starts nothing"
# A user-named session with tool calls enough and no line set: its name is its
# line until it is derived, as it is; its name is left alone.
HU=6e000009-0000-4000-8000-00000000006e
hp_peer hu "$HU" user interactive
tx "$TXD/$HU.jsonl" tool u9000001 10
run "$SMINOS" list --json
assert_equals "$(json_row hu charge)|$(json_row hu charge_source)" "hu|name" "an owner-named member with no derived line has its name as its line"
STUB_FORK_RESULT=$'Owns the user-named fixture.\nname: user-fixture-owner' run "$SMINOS" derive hu
assert_contains "$OUT" "hu: Owns the user-named fixture." "a user-named session is derived"
assert_equals "$(cat "$STUB_STATE/log/fork-prompt.txt")" "$DERIVE_PROMPT_NOW" "with today's question, verbatim"
assert_not_contains "$OUT" "hu: name" "and no name proposed"
assert_not_contains "$OUT" "no name" "nor anything said of one"
assert_not_contains "$(grep '"in-charge"' "$HPLOG/testhost.$HU.jsonl")" '"name"' "its derived line carries none"
assert_file_absent "$SMINOS_HOME/names/$HU.json" "nor is a name pending for it"
assert_equals "$(json_row hu charge)|$(json_row hu charge_source)" "Owns the user-named fixture.|derived" "after its first derive, its line is the derived one"
run "$SMINOS" derive --all
assert_contains "$OUT" "hu: not derived — derived" "--all leaves it to the six-hour spacing like any member"
# A fork that fails prints its stderr's tail and writes nothing.
HE=6a000007-0000-4000-8000-00000000006a
TE="$TXD/$HE.jsonl"
hp_peer he "$HE" derived interactive
tx "$TE" tool g0000001 10
TX_BEFORE="$(find "$HOME/.claude/projects" -name '*.jsonl' | wc -l | tr -d ' ')"
STUB_FORK_FAIL=1 run "$SMINOS" derive he
assert_rc 1 "$RC" "a failed fork exits 1"
assert_contains "$OUT" "stub: the fork exploded" "printing the tail of its stderr"
assert_not_contains "$(cat "$HPLOG/testhost.$HE.jsonl")" "in-charge" "and writing nothing"
assert_equals "$(find "$HOME/.claude/projects" -name '*.jsonl' | wc -l | tr -d ' ')" "$TX_BEFORE" "its transcript is deleted all the same"
assert_equals "$(ls "$SMINOS_HOME/internal" 2>/dev/null | wc -l | tr -d ' ')" "0" "and its marker"
assert_contains "$OUT" "sminos: derive he failed: the fork failed (exit 1): <message>owns the stub tool</message>; nothing recorded" \
  "the failed line says why: the error text its result reported"
STUB_FORK_FAIL=1 STUB_FORK_RESULT="API Error: 503 $(printf 'x%.0s' $(seq 1 300))TAIL" run "$SMINOS" derive he
assert_contains "$OUT" "the fork failed (exit 1): API Error: 503 xxxx" "an error text in the failed line"
assert_not_contains "$OUT" "TAIL" "cut short: the line stays bounded"
STUB_FORK_CRASH=1 run "$SMINOS" derive he
assert_rc 1 "$RC" "a fork that crashes without printing anything exits 1"
assert_contains "$OUT" "sminos: derive he failed: the fork failed (exit 3); nothing recorded" "saying only how it ended when it said nothing"
assert_not_contains "$(cat "$HPLOG/testhost.$HE.jsonl")" "in-charge" "writing nothing"
assert_equals "$(find "$HOME/.claude/projects" -name '*.jsonl' | wc -l | tr -d ' ')" "$TX_BEFORE" "and leaves no transcript: its id was pinned before it started"
STUB_FORK_CRASH=1 STUB_FORK_CRASH_STDERR=$'Error: the gateway refused\n  at its second line' run "$SMINOS" derive he
assert_contains "$OUT" "sminos: derive he failed: the fork failed (exit 3): Error: the gateway refused at its second line; nothing recorded" \
  "with no result to read, the head of its stderr, on one line"
# A failed fork holds its member out of --all (the daemon's, every five
# minutes) for an hour; a derive that names it tries at once; a success clears it.
he_forks() { grep -c -- "--resume $HE --fork-session" "$STUB_STATE/log/calls.log" || true; }
assert_file_exists "$SMINOS_HOME/derive-failed/$HE" "a failed fork leaves a stamp"
HE_FORKS="$(he_forks)"
run "$SMINOS" derive --all
assert_contains "$OUT" "he: not derived — its last fork failed" "--all does not fork it again within the hour"
assert_equals "$(he_forks)" "$HE_FORKS" "(no fork was started for it)"
python3 -c 'import os, sys, time; t = time.time() - 3601; os.utime(sys.argv[1], (t, t))' "$SMINOS_HOME/derive-failed/$HE" 2>/dev/null || true
STUB_FORK_FAIL=1 run "$SMINOS" derive --all
assert_equals "$(he_forks)" "$((HE_FORKS + 1))" "an hour after the failure, --all tries it again"
run "$SMINOS" derive --all
assert_contains "$OUT" "he: not derived — its last fork failed" "and, failing again, holds it out for another hour"
run "$SMINOS" derive he
assert_rc 0 "$RC" "a derive that names the member does not wait for the hour"
assert_contains "$OUT" "he: owns the stub tool" "and records its line"
assert_file_absent "$SMINOS_HOME/derive-failed/$HE" "a derive that succeeds clears the stamp"
# A live session whose bridge offers the side question (btw) is not asked
# through it: btw forks on the session's own model, which on a Fable session
# whose cache lapsed rewrote the whole conversation at Fable's price. derive
# starts the headless fork on Haiku, as for any session. The bridge is the real
# child with bridge_standin.py as its mod.
standin() { # session config — the session's bridge, until standin_stop
  rm -f "$TEST_ROOT/standin.ready" "$TEST_ROOT/standin.log"
  python3 "$SCRIPT_DIR/bridge_standin.py" "$SMINOS" "$1" "$2" "$TEST_ROOT/standin.ready" "$TEST_ROOT/standin.log" &
  STANDIN_PID=$!
  for _ in $(seq 1 200); do [ -f "$TEST_ROOT/standin.ready" ] && break; sleep 0.05; done
}
standin_stop() { kill "$STANDIN_PID" 2>/dev/null || true; wait "$STANDIN_PID" 2>/dev/null || true; }
forks() { grep -c -- '--fork-session' "$STUB_STATE/log/calls.log" || true; }
HV=7e000001-0000-4000-8000-00000000007e
hp_peer dbtw "$HV" user interactive
tx "$TXD/$HV.jsonl" tool v0000001 10
standin "$HV" '{"ops": ["btw", "ask"], "btw": {"text": "<message>Not asked.</message>"}}'
FORKS_BEFORE="$(forks)"
STUB_FORK_RESULT="Owns the bridged fixture." run "$SMINOS" derive dbtw
standin_stop
assert_rc 0 "$RC" "a live session whose bridge offers btw: derive exits 0"
assert_contains "$OUT" "dbtw: Owns the bridged fixture." "with the headless fork's line"
assert_contains "$OUT" "sminos: derive dbtw via headless fork" "saying it asked the headless fork"
assert_equals "$(forks)" "$((FORKS_BEFORE + 1))" "one fork process"
assert_contains "$(grep -- "--resume $HV --fork-session" "$STUB_STATE/log/calls.log" | tail -1)" "--model haiku --effort medium" \
  "on Haiku, never the session's own model"
assert_equals "$(python3 -c 'import json, os, sys
print(sum(1 for c in map(json.loads, open(sys.argv[1])) if c.get("op") == "btw") if os.path.exists(sys.argv[1]) else 0)' \
  "$TEST_ROOT/standin.log")" "0" "the bridge is asked no side question"
assert_equals "$(cat "$STUB_STATE/log/fork-prompt.txt")" "$DERIVE_PROMPT_NOW" "asked derive's prompt, last"
# A headless or SDK run registers as interactive with an sdk-* entrypoint: no
# member, whatever its kind — neither reconciliation nor the hook joins it.
HH=6b000008-0000-4000-8000-00000000006b
printf '{"pid":%s,"sessionId":"%s","name":"headless","kind":"interactive","entrypoint":"sdk-cli","status":"busy","cwd":"%s"}\n' \
  "$SOCK_PID" "$HH" "$R3" > "$HOME/.claude/sessions/hp-headless.json"
run "$SMINOS" list --all
assert_not_contains "$OUT" "headless" "an sdk-cli run is not listed, though its kind reads interactive"
assert_file_absent "$HPLOG/testhost.$HH.jsonl" "nor joined by reconciliation"
tx "$TXD/$HH.jsonl" asst h1000001 '<message>from a headless run</message>'
hook_run SessionStart "$HH" "$R3" "$TXD/$HH.jsonl" startup
hook_run Stop "$HH" "$R3" "$TXD/$HH.jsonl"
assert_file_absent "$HPLOG/testhost.$HH.jsonl" "nor joined by the hook, and it exports nothing"
assert_rc 0 "$HOOK_RC" "the hook exits 0 for it"
for ep in cli:6c000009 claude-vscode:6d00000a; do
  printf '{"pid":%s,"sessionId":"%s-0000-4000-8000-00000000006c","name":"ide","kind":"interactive","entrypoint":"%s","status":"idle","cwd":"%s"}\n' \
    "$SOCK_PID" "${ep#*:}" "${ep%%:*}" "$R3" > "$HOME/.claude/sessions/hp-ide-${ep#*:}.json"
  run "$SMINOS" list --json
  assert_contains "$OUT" "${ep#*:}-0000" "an interactive session from entrypoint ${ep%%:*} still joins"
done
# An SDK run its host marked as a member (SMNS_MEMBER, the pid that spawned
# its engine, which MAWS sets on the sessions it launches) joins as a terminal
# session does. The harness record carries no environment, so only what runs
# inside the session reads the mark: its hook, and a verb its tools run, for
# that session alone; and only while the pid it names is the engine's parent.
MARK="$(sdk_mark)"
HK=6e00000b-0000-4000-8000-00000000006e
sdk_peer mawsk "$HK"
tx "$TXD/$HK.jsonl" asst k1000001 '<message>from a MAWS session</message>'
run "$SMINOS" list --all
assert_not_contains "$OUT" "mawsk" "reconciliation does not join an sdk-ts run: it cannot see the mark"
SMNS_MEMBER="$PPID" hook_run SessionStart "$HK" "$R3" "$TXD/$HK.jsonl" startup
assert_file_absent "$HPLOG/testhost.$HK.jsonl" "a mark naming a process other than the engine's parent (one a nested run inherited) admits nothing"
SMNS_MEMBER="$MARK" hook_run SessionStart "$HK" "$R3" "$TXD/$HK.jsonl" startup
assert_equals "$(hp_events "$HK")" "joined " "the marked run's SessionStart hook joins it"
tx "$TXD/$HK.jsonl" asst k1000002 '<message>a turn later</message>'
SMNS_MEMBER="$MARK" hook_run Stop "$HK" "$R3" "$TXD/$HK.jsonl"
assert_equals "$(hp_events "$HK")" "joined message:k1000002#0 " "and its Stop exports what it sent its human since"
run "$SMINOS" list --all
assert_contains "$OUT" "mawsk" "it is listed, and reconciliation leaves the running member be"
HL=6e00000c-0000-4000-8000-00000000006e
HSX=6e00000d-0000-4000-8000-00000000006e
sdk_peer mawsl "$HL"
sdk_peer other "$HSX"
SMNS_MEMBER="$MARK" CLAUDE_CODE_SESSION_ID="$HL" run "$SMINOS" list --all
assert_contains "$OUT" "mawsl" "a verb the marked session's tools run joins that session"
assert_not_contains "$OUT" "other" "and no other SDK run the reconciliation sees"
assert_file_absent "$HPLOG/testhost.$HSX.jsonl" "which stays out of the log"
tx "$TXD/$HSX.jsonl" asst n1000001 '<message>an unmarked SDK run</message>'
hook_run SessionStart "$HSX" "$R3" "$TXD/$HSX.jsonl" startup
hook_run Stop "$HSX" "$R3" "$TXD/$HSX.jsonl"
assert_file_absent "$HPLOG/testhost.$HSX.jsonl" "an unmarked SDK run's own hook joins and exports nothing"
SMNS_MEMBER="$MARK" SMNS_INTERNAL=1 hook_run SessionStart "$HSX" "$R3" "$TXD/$HSX.jsonl" fork
SMNS_MEMBER="$MARK" SMNS_INTERNAL=1 hook_run Stop "$HSX" "$R3" "$TXD/$HSX.jsonl"
assert_file_absent "$HPLOG/testhost.$HSX.jsonl" "an internal fork that inherited the mark records nothing"
sed -i.bak "s/\"pid\":$SOCK_PID,/\"pid\":$$,/" "$HOME/.claude/sessions/hp-other.json"
mkdir -p "$SMINOS_HOME/internal"; : > "$SMINOS_HOME/internal/$$"
SMNS_MEMBER="$PPID" hook_run Stop "$HSX" "$R3" "$TXD/$HSX.jsonl"
SMNS_MEMBER="$PPID" CLAUDE_CODE_SESSION_ID="$HSX" run "$SMINOS" list --all
rm -f "$SMINOS_HOME/internal/$$" "$HOME/.claude/sessions/hp-other.json.bak"
assert_file_absent "$HPLOG/testhost.$HSX.jsonl" "nor does a marked session whose pid derive marked internal, by hook or by verb"
HI=6e00000e-0000-4000-8000-00000000006e
sdk_peer mawsi "$HI"
SMNS_MEMBER="$MARK" SMNS_INTERNAL=1 CLAUDE_CODE_SESSION_ID="$HI" run "$SMINOS" list --all
assert_not_contains "$(grep -v '^you: ' <<<"$OUT")" "mawsi" "a verb an internal fork runs, with the mark and its session id inherited, joins nothing"
assert_file_absent "$HPLOG/testhost.$HI.jsonl" "and writes nothing for it"
# MAWS resumed a marked session whose engine crashed: the dead engine's record
# lingers beside the running one's, and the hook reads the running one. The
# registry lists records in the filesystem's order, so the dead one is written
# under new names (and the running one again, for an order by creation) until
# it is listed first.
HR=6e00000f-0000-4000-8000-00000000006e
( exit 0 ) & GONE_PID=$!
wait "$GONE_PID" || true
first_pid() { # session → the pid of the first record peer_records reads for it
  python3 -c 'import glob, json, os, sys
for p in glob.glob(os.path.join(os.environ["HOME"], ".claude", "sessions", "*.json")):
    try:
        d = json.load(open(p))
    except Exception:
        continue
    if isinstance(d, dict) and d.get("sessionId") == sys.argv[1]:
        print(d.get("pid"))
        break' "$1"
}
sdk_peer mawsr "$HR"
for i in $(seq 1 32); do
  printf '{"pid":%s,"sessionId":"%s","name":"mawsr","nameSource":"user","kind":"interactive","entrypoint":"sdk-ts","status":"busy","cwd":"%s"}\n' \
    "$GONE_PID" "$HR" "$R3" > "$HOME/.claude/sessions/hp-crashed$i.json"
  [ "$(first_pid "$HR")" = "$GONE_PID" ] && break
  rm -f "$HOME/.claude/sessions/hp-mawsr.json"; sdk_peer mawsr "$HR"
  [ "$(first_pid "$HR")" = "$GONE_PID" ] && break
  rm -f "$HOME/.claude/sessions/hp-crashed$i.json"
done
assert_equals "$(first_pid "$HR")" "$GONE_PID" "(the dead engine's record is the one the registry lists first)"
tx "$TXD/$HR.jsonl" asst r1000001 '<message>before the crash</message>'
SMNS_MEMBER="$MARK" hook_run SessionStart "$HR" "$R3" "$TXD/$HR.jsonl" resume
assert_equals "$(hp_events "$HR")" "joined " "a resumed marked session whose dead engine's record lingers joins at its SessionStart"
tx "$TXD/$HR.jsonl" asst r1000002 '<message>after the resume</message>'
SMNS_MEMBER="$MARK" hook_run Stop "$HR" "$R3" "$TXD/$HR.jsonl"
assert_equals "$(hp_events "$HR")" "joined message:r1000002#0 " "and its Stop exports what it sent its human since"
# A session MAWS spawned for a remote member (O12 M11): its engine host sets
# MAWS_LAUNCHED_BY beside the mark, naming the spawner and a proof file that
# holds the sealed spawn action, and the session is the spawner's from its
# first hook. A /clear goes on with its predecessor's record, as it stands
# then, never the variable's; a claude its Bash starts claims nothing.
LB_MEMBER=0123456789abcdef0123456789abcdef
LB_OTHER=fedcba9876543210fedcba9876543210
LB_PROOF="$TEST_ROOT/launched-by-v.json"
printf '{"action":{"device":"dev-v","opId":"op-v-000000000001","v":1},"device":"dev-v","member":"%s","opId":"op-v-000000000001"}' \
  "$LB_MEMBER" > "$LB_PROOF"
LB_VAR="$(printf '{"appSessionId":"app-v","device":"dev-v","member":"%s","opId":"op-v-000000000001","proofFile":"%s"}' \
  "$LB_MEMBER" "$LB_PROOF")"
record_of() { # session key… → those keys of its record, as one JSON list
  python3 -c 'import json, sys; r = json.load(open(sys.argv[1])); print(json.dumps([r.get(k) for k in sys.argv[2:]]))' \
    "$SMINOS_HOME/session-records/$1.json" "${@:2}"
}
HV=6e000010-0000-4000-8000-00000000006e
HW=6e000011-0000-4000-8000-00000000006e
HXB=6e000012-0000-4000-8000-00000000006e
sdk_peer mawsv "$HV"
tx "$TXD/$HV.jsonl" asst v1000001 'spawned'
SMNS_MEMBER="$MARK" MAWS_LANE=B MAWS_LAUNCHED_BY="$LB_VAR" hook_run SessionStart "$HV" "$R3" "$TXD/$HV.jsonl" startup
assert_equals "$(record_of "$HV" owners principal origin source)" \
  "[[\"$LB_MEMBER\"], \"$LB_MEMBER\", {\"kind\": \"maws\", \"requester\": \"$LB_MEMBER\"}, \"hook\"]" \
  "a session MAWS launched for a member is that member's, final, from its first hook"
assert_equals "$(record_of "$HV" ownersProof)" '[[{"device": "dev-v", "opId": "op-v-000000000001", "v": 1}]]' \
  "its ownersProof is the proof file's sealed action"
assert_contains "$(grep '"joined"' "$HPLOG/testhost.$HV.jsonl")" "\"owners\": [\"$LB_MEMBER\"]" "and its joined publishes the spawner"
hp_peer bashv "$HXB" derived interactive
tx "$TXD/$HXB.jsonl" asst x1000001 'nested'
SMNS_MEMBER="$PPID" MAWS_LANE=B MAWS_LAUNCHED_BY="$LB_VAR" hook_run SessionStart "$HXB" "$R3" "$TXD/$HXB.jsonl" startup
assert_equals "$(record_of "$HXB" owners origin)" '[["@machine"], {"kind": "terminal"}]' \
  "a claude the session's Bash starts (another parent) claims nothing: a terminal's record"
python3 -c 'import json, sys; p = sys.argv[1]; r = json.load(open(p)); r.update(owners=[sys.argv[2]], principal=sys.argv[2]); json.dump(r, open(p, "w"))' \
  "$SMINOS_HOME/session-records/$HV.json" "$LB_OTHER"
sdk_peer mawsv "$HW"
tx "$TXD/$HW.jsonl" asst w1000001 'cleared'
SMNS_MEMBER="$MARK" MAWS_LANE=B MAWS_LAUNCHED_BY="$LB_VAR" hook_run SessionStart "$HW" "$R3" "$TXD/$HW.jsonl" clear
assert_equals "$(record_of "$HW" owners source former)" "[[\"$LB_OTHER\"], \"lineage\", [\"$HV\"]]" \
  "a /clear goes on with its predecessor's owners as they were changed, not the variable's"
cd "$WORK"
rm -f "$HOME/.claude/sessions/hp-"*.json

# ---- charge names ----------------------------------------------------------------
# derive names a session whose name the engine made up after what it is in
# charge of, hands the name to the session through a pending file that
# `name-due` checks, and reads every name it proposed as its own (spec
# 2026-10-20-sminos-charge-names, M1).
echo "charge names:"
export SMINOS_HOME="$TEST_ROOT/cn-registry"
mkdir -m 700 "$SMINOS_HOME"
rm -f "$HOME/.claude/sessions/"*.json
R4="$TEST_ROOT/cn-repo"
mkdir -p "$R4" "$TEST_ROOT/cn-nowhere"
gitq init -q "$R4"
(cd "$R4" && "$SMINOS" project init --name cndemo >/dev/null)
CNP="$(smns_id "$R4")"
CNLOG="$SMINOS_HOME/projects/$CNP/log"
CTX="$HOME/.claude/projects/cn-proj"
mkdir -p "$CTX"
cd "$R4"
FORK_PROMPT="$STUB_STATE/log/fork-prompt.txt"
DERIVE_PROMPT_TODAY="$DERIVE_PROMPT_NOW"
cn_record() { printf '%s' "$HOME/.claude/sessions/cn-${1:0:8}.json"; }
cn_peer() { # name session nameSource [cwd] — the session's running engine record, one file per session
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"%s","kind":"interactive","status":"idle","cwd":"%s"}\n' \
    "$SOCK_PID" "$2" "$1" "$3" "${4:-$R4}" > "$(cn_record "$2")"
}
cn_member() { # name session nameSource — a running session whose model made ten tool calls
  cn_peer "$1" "$2" "$3"
  tx "$CTX/$2.jsonl" tool "${2:0:4}0001" 10
}
cn_charge() { # session → its latest in-charge event as "source|text|name"
  python3 -c 'import json, sys
rows = [json.loads(l) for l in open(sys.argv[1]) if "\"in-charge\"" in l]
e = rows[-1] if rows else {}
print("%s|%s|%s" % (e.get("source", ""), e.get("text", ""), e.get("name", "<none>")))' "$CNLOG/testhost.$1.jsonl" 2>/dev/null || true
}
cn_age() { # session → its in-charge events dated long ago: a derive is due again
  [ -f "$CNLOG/testhost.$1.jsonl" ] || return 0
  python3 - "$CNLOG/testhost.$1.jsonl" <<'PY'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1])]
for e in rows:
    if e.get("kind") == "in-charge":
        e["ts"] = "2000-01-01T00:00:00.000Z"
open(sys.argv[1], "w").write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows))
PY
}
pending() { # session field → that field of the session's pending name, or <none>
  python3 -c 'import json, sys
try:
    print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))
except FileNotFoundError:
    print("<none>")' "$SMINOS_HOME/names/$1.json" "$2"
}
write_pending() { # session name from — a pending name, as derive writes one
  [ -d "$SMINOS_HOME/names" ] || mkdir -m 700 "$SMINOS_HOME/names"
  python3 -c 'import json, sys
json.dump({"session": sys.argv[2], "name": sys.argv[3], "from": sys.argv[4], "line": "a line", "ts": "2026-10-20T00:00:00Z"},
          open(sys.argv[1], "w"))' "$SMINOS_HOME/names/$1.json" "$1" "$2" "$3"
}
renamed_to() { # session alias → how many of its renamed events name that alias, as "<count> <name_source>…"
  python3 -c 'import json, sys
rows = [json.loads(l) for l in open(sys.argv[1]) if "\"renamed\"" in l]
hits = [e.get("name_source", "") for e in rows if e.get("alias") == sys.argv[2]]
print(" ".join([str(len(hits))] + hits))' "$CNLOG/testhost.$1.jsonl" "$2" 2>/dev/null || true
}
last_joined_source() { # session → the name_source of its latest joined event
  grep '"joined"' "$CNLOG/testhost.$1.jsonl" | tail -1 | python3 -c 'import json, sys; print(json.loads(sys.stdin.read())["name_source"])'
}
# Another machine reading the same log: its own HOME (none of this machine's
# engine records), its own name; the log, the project and the registry shared.
CN_OTHER_HOME="$TEST_ROOT/cn-other"
mkdir -p "$CN_OTHER_HOME/.claude/sessions"
other_row() { # alias field → that field of the alias's row in list --json, as the other machine reads it
  HOME="$CN_OTHER_HOME" DAEMON_HOST=othermachine "$SMINOS" list --json | python3 -c 'import json, sys
rows = [d for d in json.load(sys.stdin) if d["alias"] == sys.argv[1]]
v = rows[0].get(sys.argv[2]) if rows else "<no row>"
print(v if isinstance(v, str) else json.dumps(v))' "$1" "$2"
}

# Acceptance 1: a member under a name the engine made up is named after its line.
CA=0c000001-0000-4000-8000-0000000000c1
CB=0c000002-0000-4000-8000-0000000000c2
CE=0c00000e-0000-4000-8000-0000000000ce
cn_member cnrepo-a1 "$CA" derived
cn_member cnrepo-b2 "$CB" derived
cn_peer elsewhere-session "$CE" derived "$TEST_ROOT/cn-nowhere"   # this machine's, in no project
STUB_FORK_RESULT=$'Owns the desk\'s uplink.\nname: desk-uplink-owner' run "$SMINOS" derive cnrepo-a1
assert_rc 0 "$RC" "derive names a member whose name the engine made up"
assert_contains "$OUT" "cnrepo-a1: Owns the desk's uplink." "printing its line"
assert_contains "$OUT" "cnrepo-a1: name desk-uplink-owner" "then the name, on a line of its own"
assert_equals "$(cn_charge "$CA")" "derived|Owns the desk's uplink.|desk-uplink-owner" "the derived in-charge event carries the name"
assert_equals "$(pending "$CA" name)|$(pending "$CA" from)" "desk-uplink-owner|cnrepo-a1" "a pending file hands the name over, from the engine name it replaces"
assert_equals "$(pending "$CA" session)|$(pending "$CA" line)" "$CA|Owns the desk's uplink." "naming the session and its line"
assert_equals "$(mode_of "$SMINOS_HOME/names")|$(mode_of "$SMINOS_HOME/names/$CA.json")" "0700|0600" "kept private"
assert_contains "$(cat "$FORK_PROMPT")" 'On a second line, name the session after that work: `name: ` followed by 2 to 4 lowercase English words joined by hyphens' "the fork is asked for a name"
assert_contains "$(cat "$FORK_PROMPT")" "Taken by other sessions: cnrepo-b2, elsewhere-session." "told the names the project's other members and this machine's other sessions hold"
assert_not_contains "$(cat "$FORK_PROMPT")" "Its current name is" "with no name proposed yet, none to keep"
assert_contains "$(cat "$FORK_PROMPT")" $'\n'"$SUMMARY_ASK_NOW"$'\nAnswer with these five lines only.' "and asked for five lines: the line, the name, and the summary's three"

# Acceptance 7, then 5: name-due, and the name applied, read as the engine
# reads it (user), its line still the derived one.
run "$SMINOS" name-due --session "$CA"
assert_equals "$RC|$OUT" "0|desk-uplink-owner" "name-due prints the pending name while the engine holds the name it replaces"
run "$SMINOS" name-due --session "$CB"
assert_equals "$RC|$OUT" "0|" "nothing for a session with no pending name"
cn_peer desk-uplink-owner "$CA" user   # the mod's /rename: the engine registers it as any /rename
run "$SMINOS" name-due --session "$CA"
assert_equals "$RC|$OUT" "0|" "nothing once the engine holds the name"
assert_equals "$(json_row desk-uplink-owner name_source)" "user" "the member lists under its charge name, source user, as the engine says"
assert_equals "$(json_row desk-uplink-owner charge)|$(json_row desk-uplink-owner charge_source)" "Owns the desk's uplink.|derived" \
  "its in-charge line the derived one: a derived line outranks the name"
run "$SMINOS" daemon tick
run "$SMINOS" daemon tick
assert_equals "$(renamed_to "$CA" desk-uplink-owner)" "1 user" "the daemon's tick publishes the rename once, source user"
assert_equals "$(other_row desk-uplink-owner machine)|$(other_row desk-uplink-owner local)" "testhost|false" "(the other machine reads the member as testhost's)"
assert_equals "$(other_row desk-uplink-owner name_source)|$(other_row desk-uplink-owner charge_source)" "user|derived" \
  "another machine reads the same label and the same line"
set_lane "$CA" B   # a session that ends (a thread would stay, stopped)
rm -f "$(cn_record "$CA")"
run "$SMINOS" list   # the session ends: retired
set_lane "$CA" A
cn_peer desk-uplink-owner "$CA" user   # and is resumed under the name it restored
run "$SMINOS" list
assert_equals "$(last_joined_source "$CA")" "user" "a resumed session joins again under the engine's label"

# Acceptance 3: the name holds from one derive to the next.
cn_age "$CA"
STUB_FORK_RESULT=$'Owns the desk\'s uplink.\nname: desk-uplink-owner' run "$SMINOS" derive desk-uplink-owner
assert_not_contains "$OUT" "its human named it" "derive does not take the resumed name for its human's"
assert_contains "$(cat "$FORK_PROMPT")" 'Its current name is `desk-uplink-owner`: answer with it unchanged unless it no longer fits the work, as for the line. A better wording is no reason: a name that changes is a session others lose track of.' \
  "the fork is told to keep the name it holds unless it no longer fits, a better wording being no reason"
assert_contains "$(cat "$FORK_PROMPT")" $'\nIts current line is: Owns the desk\'s uplink.\nOther sessions and your human partner follow this session by its line' \
  "and shown its current line, to answer unchanged while it holds"
assert_contains "$OUT" "desk-uplink-owner: name desk-uplink-owner" "and keeps it"
assert_equals "$(pending "$CA" name)" "<none>" "no pending file remains: the engine holds the name already"
cn_age "$CA"
STUB_FORK_RESULT=$'Owns the desk\'s uplink and its retries.\nname: desk-uplink-steward' run "$SMINOS" derive desk-uplink-owner
assert_equals "$(pending "$CA" name)|$(pending "$CA" from)" "desk-uplink-steward|desk-uplink-owner" "a new name is pending, from the name the engine holds"
# Acceptance 5's sequence: the new name is taken before it applies.
cn_peer desk-uplink-steward "$CB" user
run "$SMINOS" name-due --session "$CA"
assert_equals "$RC|$OUT" "0|" "a pending name another session came to hold is not due"
assert_equals "$(json_row desk-uplink-owner name_source)" "user" "the session still lists under its applied name"
cn_age "$CA"
STUB_FORK_RESULT=$'Owns the desk\'s uplink and its retries.\nname: desk-uplink-keeper' run "$SMINOS" derive desk-uplink-owner
assert_not_contains "$OUT" "not derived" "its next derive runs"
assert_contains "$(cat "$FORK_PROMPT")" "Taken by other sessions: desk-uplink-steward, elsewhere-session." "told the name it proposed is taken"
assert_contains "$(cat "$FORK_PROMPT")" 'Its current name is `desk-uplink-owner`' "and to keep the name it holds"
assert_equals "$(pending "$CA" name)|$(pending "$CA" from)" "desk-uplink-keeper|desk-uplink-owner" "its new proposal is pending"
run "$SMINOS" name-due --session "$CA"
assert_equals "$OUT" "desk-uplink-keeper" "and due"
cn_peer desk-uplink-keeper "$CA" user
assert_equals "$(json_row desk-uplink-keeper name_source)" "user" "applied, it lists under it"
# The owner renames it to a name sminos never proposed: their name stays, and
# derive goes on deriving its line alone.
cn_peer my-own-desk "$CA" user
run "$SMINOS" name-due --session "$CA"
assert_equals "$RC|$OUT" "0|" "a pending name is not due once the engine holds neither name"
assert_equals "$(json_row my-own-desk name_source)" "user" "the owner's name lists as user too"
cn_age "$CA"
STUB_FORK_RESULT=$'Owns the desk\'s uplink.\nname: desk-uplink-renamer' run "$SMINOS" derive my-own-desk
assert_not_contains "$OUT" "not derived" "its next derive runs"
assert_equals "$(cat "$FORK_PROMPT")" "$DERIVE_QUESTION_NOW"$'\nIts current line is: Owns the desk\'s uplink and its retries.\nOther sessions and your human partner follow this session by its line, so answer with it unchanged while it still holds. Write a new line only when it is wrong about the work (a line that claims an area as the session\'s own is wrong) or the work itself changed: work taken on or handed off, a goal reached, a move to other work.\n'"$SUMMARY_ASK_NOW"$'\nAnswer with these four lines only.' \
  "with today's question and its current line to keep, verbatim, and no name asked for"
assert_equals "$(cn_charge "$CA")" "derived|Owns the desk's uplink.|<none>" "its line recorded with no name"
assert_equals "$(pending "$CA" name)" "desk-uplink-keeper" "and no new name handed over"
run "$SMINOS" name-due --session "$CA"
assert_equals "$RC|$OUT" "0|" "nor is any due"
assert_equals "$(json_row my-own-desk charge)" "Owns the desk's uplink." "its line is the derived one"
# sminos has no name source of its own.
assert_equals "$(cat "$CNLOG"/*.jsonl | grep -c '"name_source": "charge"' || true)" "0" "no log event carries a charge source"
run "$SMINOS" list --json
assert_not_contains "$OUT" '"name_source": "charge"' "nor does any member row"

# Acceptance 4: a bad name is dropped, the line kept.
CD=0c000004-0000-4000-8000-0000000000c4
cn_member cnrepo-d4 "$CD" derived
LONG_NAME="$(printf 'a%.0s' $(seq 1 30))-$(printf 'b%.0s' $(seq 1 29))"
bad_name() { # answer's name line, the reason it gives, label
  cn_age "$CD"
  STUB_FORK_RESULT="Watches the parser's fixtures.${1:+$'\n'$1}" run "$SMINOS" derive cnrepo-d4
  assert_equals "$(cn_charge "$CD")" "derived|Watches the parser's fixtures.|<none>" "$3: the line is recorded with no name"
  assert_contains "$OUT" "cnrepo-d4: no name: $2" "$3: and derive says why"
  assert_equals "$(pending "$CD" name)" "<none>" "$3: no pending file is written"
}
bad_name "name: Desk Uplink" "'desk uplink' is not 2 to 4 lowercase words joined by hyphens" "spaces"
bad_name "name: one-two-three-four-five" "'one-two-three-four-five' is not 2 to 4" "five words"
bad_name "name: $LONG_NAME" "'$LONG_NAME' is longer than 48 characters" "60 characters"
bad_name "name: desk-uplink-steward" "'desk-uplink-steward' is taken by another session" "a taken name"
bad_name "" "the answer has no name line" "no name line"
cn_age "$CD"
STUB_FORK_RESULT=$'<message>name: `Parser-Fixture-Watch`.\nWatches the parser\'s fixtures.</message>' run "$SMINOS" derive cnrepo-d4
assert_equals "$(cn_charge "$CD")" "derived|Watches the parser's fixtures.|parser-fixture-watch" \
  "a name line is found anywhere in the answer's mark, lowercased, its quotes and trailing period trimmed"

# Acceptance 2: names sminos must not touch.
not_named() { # alias session label — its derive asks today's question and names nothing
  STUB_FORK_RESULT=$'Runs the thing.\nname: some-fresh-name' run "$SMINOS" derive "$1"
  assert_not_contains "$OUT" "not derived" "$3: derive runs"
  assert_equals "$(cat "$FORK_PROMPT")" "$DERIVE_PROMPT_TODAY" "$3: the fork is asked today's question, verbatim"
  assert_equals "$(cn_charge "$2")" "derived|Runs the thing.|<none>" "$3: the line is recorded with no name"
  assert_not_contains "$OUT" "no name" "$3: with nothing to say of a name"
  assert_equals "$(pending "$2" name)" "<none>" "$3: and no pending file"
}
CP=0c000005-0000-4000-8000-0000000000c5
CC=0c000006-0000-4000-8000-0000000000c6
CH=0c000007-0000-4000-8000-0000000000c7
CU=0c000013-0000-4000-8000-0000000000d3
cn_member host-given "$CP" peer
cn_member cnrepo-c6-2 "$CC" collision
cn_member hook-given-name "$CH" hook
cn_member owner-given-name "$CU" user
not_named owner-given-name "$CU" "a name its owner gave (user), derived all the same"
not_named host-given "$CP" "a name a host gave (peer)"
not_named cnrepo-c6-2 "$CC" "a collision name"
not_named hook-given-name "$CH" "a hook's name sminos never proposed"
# Renamed by its owner after it joined under a generated alias, its row still
# lists that alias: the engine record decides.
CG=0c000008-0000-4000-8000-0000000000c8
CS=0c000009-0000-4000-8000-0000000000c9
cn_member cnrepo-g8 "$CG" derived
cn_member cnrepo-s9 "$CS" derived
run "$SMINOS" list
cn_peer owners-pick "$CG" collision   # the owner's /rename collided
cn_peer cnrepo-d4 "$CS" user   # the owner's /rename shadows another member's alias
assert_equals "$(json_row cnrepo-g8 name_source)|$(json_row cnrepo-s9 name_source)" "derived|derived" "(both rows still list the old generated alias)"
not_named cnrepo-g8 "$CG" "an owner's rename that collided"
not_named cnrepo-s9 "$CS" "an owner's rename that shadows another member"
# A seat with no set line.
CT=0c00000a-0000-4000-8000-0000000000ca
cn_member cnseat-engine "$CT" derived
"$SMINOS" seat add cn-repo cnseat --session "$CT" >/dev/null
not_named cnseat "$CT" "a seat"
# A member that stopped after its row was read: a session its human opened,
# stopped, is not forked (T1's M3), so no line and no name.
CZ=0c00000b-0000-4000-8000-0000000000cb
cn_member cnrepo-z0 "$CZ" derived
run "$SMINOS" list
rm -f "$FORK_PROMPT"
set +e
OUT="$(STUB_FORK_RESULT=$'Runs the thing.\nname: some-fresh-name' python3 - "$SMINOS_PY" "$CNP" "$CZ" "$(cn_record "$CZ")" 2>&1 <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
m = next(x for x in mod.members(p) if x.session == sys.argv[3])
os.unlink(sys.argv[4])
mod.derive_member(p, m)
PY
)"
set -e
assert_equals "$(cat "$FORK_PROMPT" 2>/dev/null)" "" "a stopped member: no fork is started"
assert_contains "$OUT" "its human opened it" "a stopped member: saying why"
assert_equals "$(cn_charge "$CZ")" "||<none>" "a stopped member: no line is recorded"
assert_equals "$(pending "$CZ" name)" "<none>" "a stopped member: and no pending file"
# The owner renames the session while its fork runs.
CR=0c00000c-0000-4000-8000-0000000000cc
cn_member cnrepo-r1 "$CR" derived
STUB_FORK_RENAME="$(cn_record "$CR")=owners-late-name" STUB_FORK_RESULT=$'Guards the race.\nname: race-guard-owner' \
  run "$SMINOS" derive cnrepo-r1
assert_contains "$OUT" "cnrepo-r1: no name: renamed during derive" "a rename during the fork discards the name"
assert_equals "$(cn_charge "$CR")" "derived|Guards the race.|<none>" "the line is recorded with no name"
assert_equals "$(pending "$CR" name)" "<none>" "no pending file is written"
run "$SMINOS" name-due --session "$CR"
assert_equals "$RC|$OUT" "0|" "and name-due prints nothing"

# Acceptance 7: when a pending name is not due.
CF=0c00000d-0000-4000-8000-0000000000cd
cn_peer cnrepo-f6 "$CF" derived
write_pending "$CF" remote-held-name cnrepo-f6
run "$SMINOS" name-due --session "$CF"
assert_equals "$RC|$OUT" "0|remote-held-name" "(a pending name, free, is due)"
CFR=0d00000f-0000-4000-8000-0000000000df
python3 - "$SMINOS_PY" "$CNP" "$CFR" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p, sid = mod.find_project(sys.argv[2]), sys.argv[3]
mod._append(p, "elsewhere/" + sid, [
    {"kind": "joined", "session": sid, "alias": "remote-held-name", "name_source": "user", "machine": "elsewhere",
     "cwd": "/srv/x", "worktree": "", "role": "", "seat": "", "by": "", "session_kind": "interactive",
     "repo": "x", "branch": "main"}])
PY
run "$SMINOS" name-due --session "$CF"
assert_equals "$RC|$OUT" "0|" "not once another machine's member of the project holds it"
write_pending "$CF" elsewhere-session cnrepo-f6
run "$SMINOS" name-due --session "$CF"
assert_equals "$RC|$OUT" "0|" "nor while another running session of this machine holds it as its engine name"
write_pending "$CF" fresh-free-name cnrepo-f6
rm -f "$(cn_record "$CF")"
run "$SMINOS" name-due --session "$CF"
assert_equals "$RC|$OUT" "0|" "nor when no record of the session runs"
run "$SMINOS" name-due
assert_rc 2 "$RC" "name-due without --session is a usage error"

# name-due judges the session as derive does, as it stands now: an owner's
# /rename to the very name it had, or a seat it took since, ends the naming.
CO=0c000010-0000-4000-8000-0000000000d0
cn_member cnrepo-o5 "$CO" derived
STUB_FORK_RESULT=$'Owns the owner race.\nname: owner-race-name' run "$SMINOS" derive cnrepo-o5
run "$SMINOS" name-due --session "$CO"
assert_equals "$RC|$OUT" "0|owner-race-name" "(a proposal for a generated name is due)"
cn_peer cnrepo-o5 "$CO" user   # the owner /renames it to the name it already had
run "$SMINOS" name-due --session "$CO"
assert_equals "$RC|$OUT" "0|" "not once the owner gave the session the very name it had"
CQ=0c000011-0000-4000-8000-0000000000d1
cn_member cnrepo-q7 "$CQ" derived
STUB_FORK_RESULT=$'Owns the seated work.\nname: seated-later-name' run "$SMINOS" derive cnrepo-q7
run "$SMINOS" name-due --session "$CQ"
assert_equals "$RC|$OUT" "0|seated-later-name" "(a proposal for a seat-less session is due)"
# This code refuses `seat add --session` for a session its human opened that is a member (its thread
# record keeps it); an older sminos still gives one a seat, as its seat record says (older_seat).
older_seat() { # group alias session cwd — a seat record as an older sminos's `seat add --session` writes it
  printf '{"uuid":"%s","current":"%s","name":"%s","alias":"%s","group":"%s","status":"idle","cwd":"%s","history":[]}' \
    "$3" "$3" "$2" "$2" "$1" "$4" > "$SMINOS_HOME/$3.json"
  chmod 600 "$SMINOS_HOME/$3.json"
}
run "$SMINOS" seat add cn-repo cnseatq --session "$CQ"
assert_rc 4 "$RC" "seat add --session is refused for a member its human opened"
assert_contains "$OUT" "its record already keeps it" "saying its record keeps it"
older_seat cn-repo cnseatq "$CQ" "$R4"
run "$SMINOS" name-due --session "$CQ"
assert_equals "$RC|$OUT" "0|" "nor once the session took a seat"

# A name the session held before a seat took it binds that session, as its
# short does, so a refill between the lookup and the lock is refused
# (locked_fresh) rather than acted on.
CW=0c000012-0000-4000-8000-0000000000d2
cn_member cnrepo-w1 "$CW" derived
run "$SMINOS" list
older_seat cn-repo cnseatw "$CW" "$R4"
bound_by() { # name → find_target's kind and the session it binds
  python3 - "$SMINOS_PY" "$1" 2>/dev/null <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
t = mod.find_target(sys.argv[2])
print("%s %s" % (t[0], t[2]))
PY
}
assert_equals "$(bound_by cnrepo-w1)" "seat $CW" "a seat found by an alias its session held before binds that session"
assert_equals "$(bound_by cnseatw)" "seat " "while the seat's own name binds the seat"

# derive --all sweeps pending names a week old.
write_pending "$CB" stale-old-name desk-uplink-steward
write_pending "$CS" fresh-new-name desk-uplink-steward
python3 -c 'import os, sys, time; t = time.time() - 8 * 86400; os.utime(sys.argv[1], (t, t))' "$SMINOS_HOME/names/$CB.json"
run "$SMINOS" derive --all
assert_file_absent "$SMINOS_HOME/names/$CB.json" "derive --all removes a pending name older than a week"
assert_file_exists "$SMINOS_HOME/names/$CS.json" "and keeps a newer one"

# derive --all forks one member after another, each fork up to two minutes:
# members with no line go first, and the daemon's --refreshes caps the members
# with a line it forks, oldest line first, so a first line never waits long.
# Its own HOME and registry, so only these members are known.
SCH="$TEST_ROOT/sched"
SCH_ENV=(HOME="$SCH/home" SMINOS_HOME="$SCH/registry")
mkdir -p "$SCH/home/.claude/sessions" "$SCH/home/.claude/projects/sched" "$SCH/repo"
mkdir -m 700 "$SCH/registry"
gitq init -q "$SCH/repo"
(cd "$SCH/repo" && env "${SCH_ENV[@]}" "$SMINOS" project init --name sched >/dev/null)
SCHP="$(smns_id "$SCH/repo")"
sch_member() { # name session — a running session of the project whose model made ten tool calls
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"derived","kind":"interactive","status":"idle","cwd":"%s"}\n' \
    "$SOCK_PID" "$2" "$1" "$SCH/repo" > "$SCH/home/.claude/sessions/$1.json"
  tx "$SCH/home/.claude/projects/sched/$2.jsonl" tool "${2:0:8}" 10
  (cd "$SCH/repo" && env "${SCH_ENV[@]}" "$SMINOS" list >/dev/null)
}
sch_line() { # session ts — a derived line dated ts
  (cd "$SCH/repo" && env "${SCH_ENV[@]}" python3 - "$SMINOS_PY" "$SCHP" "$1" "$2" <<'PY'
import importlib.util, json, os, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])
mod.lifecycle(p, sys.argv[3], "in-charge", text="an old line", source="derived")
path = os.path.join(os.environ["SMINOS_HOME"], "projects", sys.argv[2], "log", "testhost.%s.jsonl" % sys.argv[3])
rows = [json.loads(l) for l in open(path)]
for e in rows:
    if e.get("kind") == "in-charge":
        e["ts"] = sys.argv[4]
open(path, "w").write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows))
PY
  )
}
SF=0e000001-0000-4000-8000-0000000000e1
sch_member sched-first "$SF"   # joined first: listed last, behind every refresh
for i in 1 2 3 4 5; do
  sch_member "sched-old$i" "0e00001$i-0000-4000-8000-0000000000f$i"
done
sch_line 0e000011-0000-4000-8000-0000000000f1 "2000-01-03T00:00:00.000Z"
sch_line 0e000012-0000-4000-8000-0000000000f2 "2000-01-01T00:00:00.000Z"   # the oldest line
sch_line 0e000013-0000-4000-8000-0000000000f3 "2000-01-04T00:00:00.000Z"
sch_line 0e000014-0000-4000-8000-0000000000f4 "2000-01-02T00:00:00.000Z"
sch_line 0e000015-0000-4000-8000-0000000000f5 "1999-12-31T00:00:00.000Z"   # older still, but idle since
python3 -c 'import os, sys; t = 946512000; os.utime(sys.argv[1], (t, t))' "$SCH/home/.claude/projects/sched/0e000015-0000-4000-8000-0000000000f5.jsonl"
sch_forks() { # → the sessions the forks since line $1 of calls.log resumed, in order
  tail -n +"$(( $1 + 1 ))" "$STUB_STATE/log/calls.log" | sed -n 's/.*--resume \([0-9a-f-]*\) --fork-session.*/\1/p' | tr '\n' ' '
}
CALLS_AT="$(wc -l < "$STUB_STATE/log/calls.log" | tr -d ' ')"
STUB_FORK_SLEEP=1 run env "${SCH_ENV[@]}" "$SMINOS" derive --all --refreshes 2
assert_rc 0 "$RC" "a capped derive --all exits 0"
assert_equals "$(sch_forks "$CALLS_AT")" "$SF 0e000012-0000-4000-8000-0000000000f2 0e000014-0000-4000-8000-0000000000f4 " \
  "the member with no line is forked first, then only two refreshes, the oldest lines first"
assert_contains "$OUT" "sched-old1: not derived — left to the next run, which refreshes at most 2" "the other refreshes are left to the next run"
assert_contains "$OUT" "sched-old3: not derived — left to the next run, which refreshes at most 2" "both of them"
assert_contains "$OUT" "sched-old5: not derived — no activity since its last line" \
  "a member idle since its line is refused, taking no refresh, though its line is the oldest"
CALLS_AT="$(wc -l < "$STUB_STATE/log/calls.log" | tr -d ' ')"
run env "${SCH_ENV[@]}" "$SMINOS" derive --all
assert_equals "$(sch_forks "$CALLS_AT")" "0e000011-0000-4000-8000-0000000000f1 0e000013-0000-4000-8000-0000000000f3 " \
  "a derive --all with no cap forks every member it finds due"
run env "${SCH_ENV[@]}" "$SMINOS" derive "sched-first" --refreshes 2
assert_rc 2 "$RC" "--refreshes goes with --all only"

# Acceptance 8: an alias a member held before still reaches it, behind every
# current alias, and the sender is told the name it goes by now (§4).
echo "former aliases:"
FAR="$TEST_ROOT/fa-repo"
FAO="$TEST_ROOT/fa-other"
mkdir -p "$FAR" "$FAO"
gitq init -q "$FAR"
gitq init -q "$FAO"
(cd "$FAR" && "$SMINOS" project init --name fademo >/dev/null)
(cd "$FAO" && "$SMINOS" project init --name faother >/dev/null)
FAP="$(smns_id "$FAR")"
FALOG="$SMINOS_HOME/projects/$FAP/log"
fa_peer() { # name session cwd inbox — a running session its owner named, with an inbox of its own
  [ -S "$TEST_ROOT/in-$4.sock" ] || start_inbox "$4"
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"user","kind":"interactive","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$2" "$1" "$3" "$TEST_ROOT/in-$4.sock" > "$HOME/.claude/sessions/fa-$4.json"
}
FS=0fa00001-0000-4000-8000-0000000000f1
FT=0fa00002-0000-4000-8000-0000000000f2
FX=0fa00003-0000-4000-8000-0000000000f3
FU=0fa00004-0000-4000-8000-0000000000f4
cd "$FAR"
fa_peer fa-sender "$FS" "$FAR" fa-s
fa_peer oldname "$FT" "$FAR" fa-t
fa_peer fa-outsider "$FX" "$FAO" fa-x
run "$SMINOS" list
fa_peer newname "$FT" "$FAR" fa-t   # its owner renames it
run "$SMINOS" daemon tick
assert_contains "$(grep '"renamed"' "$FALOG/testhost.$FT.jsonl")" '"alias": "newname"' "(the rename is in the log)"
CLAUDE_CODE_SESSION_ID="$FS" run "$SMINOS" say "@oldname still there?"
assert_rc 0 "$RC" "a tag of an alias the member held before is accepted"
assert_contains "$OUT" "note: @oldname is now @newname#${FT:0:8}" "and the sender is told the name it goes by now"
assert_contains "$(inbox fa-t)" "still there?" "the message reaches the renamed member"
assert_contains "$(tail -1 "$FALOG/testhost.$FS.jsonl")" "\"session\": \"$FT\", \"alias\": \"newname\"" "recorded to it under its alias now"
FA_STDOUT="$(CLAUDE_CODE_SESSION_ID="$FS" "$SMINOS" say "@oldname once more" 2>/dev/null || true)"
assert_not_contains "$FA_STDOUT" "note:" "the note is on stderr: stdout is unchanged"
CLAUDE_CODE_SESSION_ID="$FX" run_in "$FAO" "$SMINOS" say "@oldname#${FT:0:6} from another project"
assert_rc 0 "$RC" "@old#short reaches it from another project"
assert_contains "$OUT" "note: @oldname is now @fademo/newname#${FT:0:8}" "the note naming it with its project"
assert_contains "$(inbox fa-t)" "from another project" "and the message arrives"
CLAUDE_CODE_SESSION_ID="$FX" run_in "$FAO" "$SMINOS" say "@oldname bare"
assert_rc 4 "$RC" "a bare former alias still reaches only the sender's project"
run "$SMINOS" status oldname "reading the rename"
assert_rc 0 "$RC" "a member verb (find_target) reaches it by its former alias"
assert_contains "$OUT" "note: @oldname is now @newname#${FT:0:8}" "with the note"
assert_contains "$(tail -1 "$FALOG/testhost.$FT.jsonl")" '"kind": "status", "session": "'"$FT"'", "text": "reading the rename"' "on the renamed member"
run "$SMINOS" steer oldname "keep going"
assert_contains "$OUT" "note: @oldname is now @newname#${FT:0:8}" "steer, a member verb, says so too"
run "$SMINOS" status fademo/oldname "qualified"
assert_rc 0 "$RC" "<project>/<old> reaches it"
assert_contains "$OUT" "note: @oldname is now @newname#${FT:0:8}" "with the note"
# A current alias always wins.
fa_peer oldname "$FU" "$FAR" fa-u
run "$SMINOS" list
assert_equals "$(json_row oldname session)" "$FU" "(another session now goes by the name)"
: > "$TEST_ROOT/in-fa-t.received"
CLAUDE_CODE_SESSION_ID="$FS" run "$SMINOS" say "@oldname to the holder"
assert_rc 0 "$RC" "a tag of a name a member holds now"
assert_not_contains "$OUT" "note:" "prints no note"
assert_contains "$(inbox fa-u)" "to the holder" "and reaches the member that holds it now"
assert_equals "$(inbox fa-t)" "" "not the one that held it before"
run "$SMINOS" status oldname "the holder"
assert_contains "$(tail -1 "$FALOG/testhost.$FU.jsonl")" '"text": "the holder"' "find_target too takes the current holder"
set_lane "$FU" B   # a session that ends (a thread would stay, stopped, holding the name)
rm -f "$HOME/.claude/sessions/fa-fa-u.json"
run "$SMINOS" list   # it ends: retired
# Two members held a name before: the more recent holder gets it.
FV=0fa00005-0000-4000-8000-0000000000f5
FW=0fa00006-0000-4000-8000-0000000000f6
FY=0fa00007-0000-4000-8000-0000000000f7
FZ=0fa00008-0000-4000-8000-0000000000f8
python3 - "$SMINOS_PY" "$FAP" "$FV" "$FW" "$FY" "$FZ" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sminos", sys.argv[1]); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
p = mod.find_project(sys.argv[2])

def event(sid, kind, alias, ts):
    mod.now = lambda ms=False: ts
    fields = {"session": sid, "alias": alias, "name_source": "user"}
    if kind == "joined":
        fields.update({"machine": "elsewhere", "cwd": "/srv/x", "worktree": "", "role": "", "seat": "", "by": "",
                       "session_kind": "interactive", "repo": "x", "branch": "main"})
    mod._append(p, "elsewhere/" + sid, [{"kind": kind, **fields}])

v, w, y, z = sys.argv[3:7]
event(v, "joined", "twice-held", "2026-10-01T00:00:00.000Z")
event(v, "renamed", "vee-now", "2026-10-02T00:00:00.000Z")
event(w, "joined", "twice-held", "2026-10-03T00:00:00.000Z")
event(w, "renamed", "wee-now", "2026-10-04T00:00:00.000Z")
event(y, "joined", "tie-held", "2026-10-05T00:00:00.000Z")
event(y, "renamed", "why-now", "2026-10-06T00:00:00.000Z")
event(z, "joined", "tie-held", "2026-10-05T00:00:00.000Z")
event(z, "renamed", "zed-now", "2026-10-06T00:00:00.000Z")
PY
CLAUDE_CODE_SESSION_ID="$FS" run "$SMINOS" say "@twice-held which of you"
assert_rc 0 "$RC" "a name two members held before"
assert_contains "$(tail -1 "$FALOG/testhost.$FS.jsonl")" "\"session\": \"$FW\", \"alias\": \"wee-now\"" "reaches the one that held it last"
assert_contains "$OUT" "note: @twice-held is now @wee-now#${FW:0:8}" "naming it"
CLAUDE_CODE_SESSION_ID="$FS" run "$SMINOS" say "@tie-held which of you"
assert_rc 4 "$RC" "two members that last held it at the same time are refused as ambiguous"
assert_contains "$OUT" "why-now#${FY:0:8}" "naming the one"
assert_contains "$OUT" "zed-now#${FZ:0:8}" "and the other"
# A retired member's former alias reaches nothing.
set_lane "$FT" B   # a session that ends (a thread would stay, stopped)
rm -f "$HOME/.claude/sessions/fa-fa-t.json"
run "$SMINOS" list   # it ends: retired
CLAUDE_CODE_SESSION_ID="$FS" run "$SMINOS" say "@oldname are you there"
assert_rc 4 "$RC" "a retired member's former alias reaches nothing"
assert_not_contains "$OUT" "note:" "and tells of no rename"
# Nor does a retired seat's: a seat-less member put into a seat of another
# name, then retired, is still a row find_target reads (by its seat's name).
FQ=0fa00009-0000-4000-8000-0000000000f9
fa_peer seatless-old "$FQ" "$FAR" fa-q
run "$SMINOS" list
older_seat fa-repo fa-seat "$FQ" "$FAR"   # a member its human opened takes a seat only from an older sminos
run "$SMINOS" status seatless-old "seated"
assert_contains "$OUT" "note: @seatless-old is now @fa-seat#${FQ:0:8}" "(seated, its alias before the seat's reaches it)"
run "$SMINOS" retire fa-seat
assert_rc 0 "$RC" "(the seat is retired)"
run "$SMINOS" status seatless-old "retired"
assert_rc 4 "$RC" "a retired seat's former alias reaches nothing through find_target"
assert_not_contains "$OUT" "note:" "and tells of no rename"
assert_not_contains "$(cat "$FALOG/testhost.$FQ.jsonl")" '"text": "retired"' "nothing is recorded on it"
run "$SMINOS" status fa-seat "by its name"
assert_rc 0 "$RC" "the retired seat is still found by its own name"
rm -f "$HOME/.claude/sessions/fa-"*.json
cd "$WORK"
rm -f "$HOME/.claude/sessions/cn-"*.json

# ---- the label on a cut-over machine ----------------------------------------------
# On a machine cut over to its endpoint (O12 M6) a chat line says whose session
# sent it, from the endpoint's verdict stored on the line alone: a signer since
# revoked reads so however old the event, never `owned by`; an event under this
# machine's operator writer with no append receipt (a git mirror's import) reads
# unverified, while one `sminos say` appended here reads as it always did.
echo "the label on a cut-over machine:"
export SMINOS_HOME="$TEST_ROOT/label-registry"
mkdir -m 700 "$SMINOS_HOME"
LR="$TEST_ROOT/label-repo"
mkdir -p "$LR"
gitq init -q "$LR"
(cd "$LR" && "$SMINOS" project init --name labels >/dev/null)
LPLOG="$SMINOS_HOME/projects/$(smns_id "$LR")/log"
cd "$LR"
run "$SMINOS" say 'said here'
assert_rc 0 "$RC" "(an operator say before the cutover)"
python3 - "$SMINOS_HOME" "$LPLOG" <<'PY'
import json, os, sys
home, log = sys.argv[1:]
def private(path, d):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path, "w") as f:
        json.dump(d, f)
    os.chmod(path, 0o600)
private(os.path.join(home, "daemon", "identity.json"), {
    "org": "org-1", "hub": "http://127.0.0.1:9", "name": "testhost", "former": {}, "ref": "machine-ref-1",
    "enrolled": "2026-10-27T00:00:00.000Z", "cutover": "2026-10-27T00:00:01.000Z", "build": "b"})
private(os.path.join(home, "daemon", "revoked.json"), {"version": 2, "devices": [], "members": [], "keys": ["k-old"]})
def machine(key):
    return {"kind": "machine", "ref": "ref-other", "name": "othermachine", "keyId": key}
one = [{"id": "mem-1", "email": "one@example.com"}]
other = "othermachine/6e0000ff-0000-4000-8000-0000000000ff"
lines = {other: [({"seq": 1, "text": "owned"}, machine("k-1"), one),
                 ({"seq": 2, "text": "unattested"}, machine("k-1"), []),
                 ({"seq": 3, "text": "before the revocation"}, machine("k-old"), one)],
         "hub/mem-2": [({"seq": 1, "kind": "human", "from": "human", "text": "legacy"}, {"kind": "legacy"}, None)],
         "testhost/human": [({"seq": 2, "kind": "human", "from": "human", "text": "from a mirror"}, None, None)]}
for writer, events in lines.items():
    with open(os.path.join(log, writer.replace("/", ".") + ".jsonl"), "a") as f:
        for fields, signer, owners in events:
            e = {"ts": "2026-10-27T01:00:%02d.000Z" % fields["seq"], "writer": writer, "kind": "say",
                 "from": "peer", "to": "*", **fields}
            if signer is not None:
                e["verified"] = {"signer": signer, **({"owners": owners} if owners is not None else {})}
            f.write(json.dumps(e) + "\n")
PY
run "$SMINOS" chat labels -n 10
assert_contains "$OUT" "peer, owned by one@example.com → *  owned" "a verified sender's owners, by email"
assert_contains "$OUT" "peer (owners unverified) → *  unattested" "an attestation that failed"
assert_contains "$OUT" "human (unverified, legacy) → *  legacy" "a legacy signer"
assert_contains "$OUT" "peer (signed by a revoked key) → *  before the revocation" "a revoked key's earlier event"
assert_not_contains "$OUT" "owned by one@example.com → *  before" "and never owned by"
assert_contains "$OUT" "human (unverified) → *  from a mirror" "an operator event no receipt bears out"
assert_contains "$OUT" "human → *  said here" "an operator event appended here, as before"
cd "$WORK"
export SMINOS_HOME="$TEST_ROOT/hp-registry"

# ---- the mirror and the daemon ----------------------------------------------------
# A project whose .smns names a remote mirrors its log through it; one daemon
# per machine syncs, delivers what is owed to its members, and publishes their
# state (spec 2026-10-13, §8, M4). Two homes on one machine stand for two
# machines: each its own HOME (harness sessions, transcripts), SMINOS_HOME,
# stub harness state and machine name; the stub mints session uuids from one
# shared counter. With SMINOS_TRANSCRIPT=1 the acceptance steps print as a
# transcript.
echo "the mirror and the daemon:"
unset CLAUDE_CODE_SESSION_ID
MD="$TEST_ROOT/md"
mkdir -p "$MD"
export STUB_COUNTER="$MD/uuid-counter"
for h in h1 h2 h3 solo inst; do
  mkdir -p "$MD/$h/.claude/sessions" "$MD/$h/stub/agents" "$MD/$h/stub/log" "$MD/$h/sminos"
  chmod 700 "$MD/$h/sminos"
done
H1=(HOME="$MD/h1" SMINOS_HOME="$MD/h1/sminos" DAEMON_HOST=h1 STUB_STATE="$MD/h1/stub")
H2=(HOME="$MD/h2" SMINOS_HOME="$MD/h2/sminos" DAEMON_HOST=h2 STUB_STATE="$MD/h2/stub")
H3=(HOME="$MD/h3" SMINOS_HOME="$MD/h3/sminos" DAEMON_HOST=h2 STUB_STATE="$MD/h3/stub")   # a second machine named h2
SOLO=(HOME="$MD/solo" SMINOS_HOME="$MD/solo/sminos" DAEMON_HOST=solo STUB_STATE="$MD/solo/stub")
md_peer() { # home name session status [kind] [cwd] — a live harness session in that home, its own inbox
  [ -S "$TEST_ROOT/in-md-$2.sock" ] || start_inbox "md-$2"
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"derived","kind":"%s","status":"%s","cwd":"%s","messagingSocketPath":"%s"}\n' \
    "$SOCK_PID" "$3" "$2" "${5:-bg}" "$4" "${6:-$RR}" "$TEST_ROOT/in-md-$2.sock" > "$MD/$1/.claude/sessions/$2.json"
}
md_inbox() { cat "$TEST_ROOT/in-md-$1.received" 2>/dev/null || true; }
tscript() { # the command as the acceptance reads it, then what it printed
  [[ "${SMINOS_TRANSCRIPT:-0}" == 1 ]] || return 0
  printf '    $ %s\n' "$1"
  [ -z "$2" ] || printf '%s\n' "$2" | sed 's/^/      /'
}
clock() { python3 -c 'import time; print(time.time())'; }
since() { python3 -c 'import sys, time; print("%.1f" % (time.time() - float(sys.argv[1])))' "$1"; }
seq_of() { python3 -c 'import json, sys; print(json.loads(open(sys.argv[1]).read().splitlines()[-1])["seq"])' "$1"; }

# Acceptance 6. A scratch repository R, its .smns naming a local bare repository.
REMOTE="$MD/remote.git"
gitq init -q --bare "$REMOTE"
RR="$MD/R"
mkdir -p "$RR"
gitq init -q "$RR"
cd "$RR"
run env "${H1[@]}" "$SMINOS" project init --name demo --remote "$REMOTE"
tscript "env \$H1 sminos project init --name demo --remote $REMOTE" "$OUT"
assert_rc 0 "$RC" "project init names the remote"
gitq -C "$RR" add .smns
gitq -C "$RR" commit -qm smns
MDP="$(smns_id "$RR")"
LOG1="$MD/h1/sminos/projects/$MDP/log"
LOG2="$MD/h2/sminos/projects/$MDP/log"
run env "${H1[@]}" "$SMINOS" spawn a "wait for instructions"
tscript "env \$H1 sminos spawn a \"wait for instructions\"" "$OUT"
A="$(banner_uuid "$OUT")"
run env "${H2[@]}" "$SMINOS" spawn b "wait for instructions"
tscript "env \$H2 sminos spawn b \"wait for instructions\"" "$OUT"
B="$(banner_uuid "$OUT")"
assert_contains "$A" "-e808-" "a spawns under h1"
assert_contains "$B" "-e808-" "b spawns under h2"
if [[ -n "$A" && "$A" != "$B" ]]; then pass "the two homes mint distinct session uuids before anything replicates"; else
  fail "the two homes mint distinct session uuids before anything replicates"; echo "    a=$A b=$B"; fi
md_peer h1 a "$A" idle
md_peer h2 b "$B" busy
run env "${H1[@]}" "$SMINOS" daemon tick
tscript "env \$H1 sminos daemon tick" "$OUT"
assert_rc 0 "$RC" "h1 ticks"
assert_contains "$OUT" "demo: synced · reconciled 0 · published 1 · delivered 0 · pushed" "its first tick attaches the mirror, publishes a's state, and pushes"
assert_contains "$(gitq -C "$REMOTE" ls-tree -r --name-only main)" "h1.$A.jsonl" "a's file is on the remote"
assert_contains "$(gitq -C "$REMOTE" ls-tree -r --name-only main)" "machines/h1.json" "with h1's claim on its name"
run env "${H2[@]}" "$SMINOS" project attach
tscript "env \$H2 sminos project attach" "$OUT"
assert_rc 0 "$RC" "h2 attaches"
assert_contains "$OUT" "attached demo to $REMOTE" "and says so"
assert_file_exists "$LOG2/h1.$A.jsonl" "the attach brings h1's files"
assert_file_exists "$LOG2/h2.$B.jsonl" "beside h2's own"
run env "${H2[@]}" "$SMINOS" daemon tick
tscript "env \$H2 sminos daemon tick" "$OUT"
assert_contains "$OUT" "demo: synced · reconciled 0 · published 1 · delivered 0 · pushed" "h2 ticks: b's state published and pushed"
assert_not_contains "$OUT" "migrated" "the daemon's own files are no seat records"
assert_equals "$(printf '%s\n' "$OUT" | grep -c ': ')" 1 "and make no project of their own"
run env "${H1[@]}" "$SMINOS" daemon tick
tscript "env \$H1 sminos daemon tick" "$OUT"
run env "${H1[@]}" "$SMINOS" list
tscript "env \$H1 sminos list" "$OUT"
assert_contains "$OUT" "demo" "after one h2 tick and one h1 tick, list under h1 shows the project"
B_ROW="$(printf '%s\n' "$OUT" | grep '^  b ' || true)"
assert_contains "$B_ROW" "  busy  @h2  " "with b on h2, its state"
assert_contains "$B_ROW" "· active " "and the state's age"
assert_contains "$(printf '%s\n' "$OUT" | grep '^  a ' || true)" "idle" "and a, local, by its live word"
CLAUDE_CODE_SESSION_ID="$A" run env "${H1[@]}" "$SMINOS" say "@b hello"
tscript "env \$H1 CLAUDE_CODE_SESSION_ID=<a> sminos say \"@b hello\"" "$OUT"
assert_rc 0 "$RC" "a says @b from h1"
assert_contains "$OUT" "b: recorded (on h2)" "recorded for b's machine to deliver"
run env "${H1[@]}" "$SMINOS" daemon tick
tscript "env \$H1 sminos daemon tick" "$OUT"
assert_contains "$OUT" "pushed" "one h1 tick pushes it"
assert_equals "$(md_inbox b)" "" "and it reaches no socket until h2 ticks"
run env "${H2[@]}" "$SMINOS" daemon tick
tscript "env \$H2 sminos daemon tick" "$OUT"
assert_contains "$OUT" "delivered 1 to b" "h2's tick delivers it to b"
assert_contains "$(frames md-b)" "[sminos chat demo ${A:0:8}:" "b's socket receives the frame, the event's id in it"
assert_contains "$(frames md-b)" "from a → @you] / @b hello" "from a, carrying the text"
run env "${H2[@]}" "$SMINOS" daemon tick
tscript "env \$H2 sminos daemon tick" "$OUT"
assert_contains "$OUT" "delivered 0" "a second h2 tick delivers nothing more"
assert_equals "$(bodies md-b | grep -c '^@b hello$')" 1 "b holds the frame once"
md_peer h2 b "$B" idle
run env "${H2[@]}" "$SMINOS" daemon tick
tscript "env \$H2 sminos daemon tick    # b went idle" "$OUT"
assert_contains "$OUT" "published 0" "one tick of a new word publishes nothing"
run env "${H2[@]}" "$SMINOS" daemon tick
tscript "env \$H2 sminos daemon tick" "$OUT"
assert_contains "$OUT" "published 1" "the second publishes it"
run env "${H1[@]}" "$SMINOS" daemon tick
tscript "env \$H1 sminos daemon tick" "$OUT"
run env "${H1[@]}" "$SMINOS" list
tscript "env \$H1 sminos list" "$OUT"
assert_contains "$(printf '%s\n' "$OUT" | grep '^  b ' || true)" "  idle  @h2  " "after b went idle for two h2 ticks and one h1 tick, list under h1 shows b idle @h2"

# M2's status across homes, through the mirror: a status set under h1 is in
# h2's list --json after a sync.
run env "${H1[@]}" "$SMINOS" status a "reading the schema"
assert_rc 0 "$RC" "the operator sets a's status under h1"
run env "${H1[@]}" "$SMINOS" daemon tick
run env "${H2[@]}" "$SMINOS" daemon tick
A_ROW="$(env "${H2[@]}" "$SMINOS" list --json | python3 -c 'import json, sys
r = next(d for d in json.load(sys.stdin) if d["session"] == sys.argv[1])
print(r["status"], r["machine"], r["local"], r["state"])' "$A")"
assert_equals "$A_ROW" "reading the schema h1 False idle" "h2's list --json shows a remote, on h1, with its status and published state"

# Both daemons running: the same say lands with no tick run by hand. How soon
# is the machine's business; the wait is a liveness bound (ci-kit §6).
# A tick's end is daemon/ticked's mtime (a quiet project's record is not written).
md_ticks() { python3 -c 'import os, sys; print(os.stat(sys.argv[1]).st_mtime_ns)' "$MD/$1/sminos/daemon/ticked" 2>/dev/null || true; }
H1_TICKS="$(md_ticks h1)"; H2_TICKS="$(md_ticks h2)"
md_loops_ticked() { [ "$(md_ticks h1)" != "$H1_TICKS" ] && [ "$(md_ticks h2)" != "$H2_TICKS" ]; }
env "${H1[@]}" "$SMINOS" daemon run --interval 1 > "$MD/run-h1.out" 2>&1 & RUN1=$!
env "${H2[@]}" "$SMINOS" daemon run --interval 1 > "$MD/run-h2.out" 2>&1 & RUN2=$!
wait_until md_loops_ticked || echo "    (a loop never ticked)"
T0="$(clock)"
CLAUDE_CODE_SESSION_ID="$A" run env "${H1[@]}" "$SMINOS" say "@b while both daemons run"
md_b_got() { grep -q "$1" "$TEST_ROOT/in-md-b.received" 2>/dev/null; }
wait_until md_b_got 'while both daemons run' || true
LANDED="$(since "$T0")"
tscript "env \$H1 sminos daemon run --interval 1 & env \$H2 sminos daemon run --interval 1 &" ""
tscript "env \$H1 CLAUDE_CODE_SESSION_ID=<a> sminos say \"@b while both daemons run\"" "$OUT
(landed in b's socket after ${LANDED}s)"
if md_b_got 'while both daemons run'; then
  pass "with daemon run --interval 1 under both homes the say lands in b's socket (${LANDED}s)"
else fail "with daemon run --interval 1 under both homes the say lands in b's socket"; echo "    not there after ${LANDED}s"; fi
run env "${H1[@]}" "$SMINOS" daemon run --interval 1
assert_rc 1 "$RC" "a second run in the same home is refused"
assert_contains "$OUT" "a daemon already runs" "saying one runs"
run env "${H1[@]}" "$SMINOS" daemon status
assert_contains "$OUT" "daemon: running (pid $RUN1" "daemon status names the running loop"
assert_contains "$OUT" "demo: last tick " "and the last tick per project"
kill "$RUN1"; wait "$RUN1" || true
run env "${H1[@]}" "$SMINOS" daemon status
assert_contains "$OUT" "daemon: not running here" "once stopped, status says so"
# The sender's machine does not wait out its interval: a say to a remote member
# asks the local loop for a tick at once.
# The loop's interval is far beyond the liveness bound, and the say comes
# after its first tick: only the nudge can deliver it in time.
H1_TICKS="$(md_ticks h1)"
md_h1_ticked() { [ "$(md_ticks h1)" != "$H1_TICKS" ]; }
env "${H1[@]}" "$SMINOS" daemon run --interval 3600 > "$MD/run-h1-slow.out" 2>&1 & RUN1=$!
wait_until md_h1_ticked || echo "    (the slow loop never ticked)"
T0="$(clock)"
CLAUDE_CODE_SESSION_ID="$A" run env "${H1[@]}" "$SMINOS" say "@b nudged"
wait_until md_b_got 'nudged' || true
NUDGED="$(since "$T0")"
if md_b_got 'nudged'; then
  pass "a say to a remote member has the sender's daemon push at once, whatever its interval (${NUDGED}s)"
else fail "a say to a remote member has the sender's daemon push at once, whatever its interval"; echo "    not there after ${NUDGED}s"; fi
kill "$RUN1" "$RUN2"; wait "$RUN1" "$RUN2" || true
assert_contains "$(cat "$MD/run-h2.out")" "delivered 1 to b" "the loop says what it delivered"

# The sync invariant: an append after a successful sync, while the other home
# publishes, syncs on the next tick with both histories intact.
run env "${H1[@]}" "$SMINOS" daemon tick
run env "${H1[@]}" "$SMINOS" say "after the sync"
md_peer h2 b "$B" waiting
run env "${H2[@]}" "$SMINOS" daemon tick
run env "${H2[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "published 1 · delivered 0 · pushed" "meanwhile h2 publishes and pushes"
H2_HEAD="$(gitq -C "$LOG2" rev-parse HEAD)"
run env "${H1[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "demo: synced" "h1's next tick syncs"
assert_contains "$OUT" "pushed" "and pushes"
H1_SAY="$(gitq -C "$LOG1" log -S'after the sync' --format=%H | tail -1)"
run env "${H2[@]}" "$SMINOS" daemon tick
assert_contains "$(cat "$LOG2/h1.human.jsonl")" "after the sync" "h1's append reaches h2"
assert_contains "$(cat "$LOG1/h2.$B.jsonl")" '"state": "waiting"' "h2's publication reaches h1"
if gitq -C "$REMOTE" merge-base --is-ancestor "$H1_SAY" main && gitq -C "$REMOTE" merge-base --is-ancestor "$H2_HEAD" main; then
  pass "the remote holds both histories"; else fail "the remote holds both histories"; fi
assert_equals "$(gitq -C "$LOG1" status --porcelain)" "" "h1's mirror is clean: every event is in a commit"

# A state flip lasting one tick is not published.
STATES_BEFORE="$(grep -c '"kind": "state"' "$LOG1/h1.$A.jsonl")"
md_peer h1 a "$A" busy
run env "${H1[@]}" "$SMINOS" daemon tick
md_peer h1 a "$A" idle
run env "${H1[@]}" "$SMINOS" daemon tick
assert_equals "$(grep -c '"kind": "state"' "$LOG1/h1.$A.jsonl")" "$STATES_BEFORE" "a state flip lasting one tick is not published"
md_peer h1 a "$A" busy
run env "${H1[@]}" "$SMINOS" daemon tick
md_peer h1 a "$A" waiting
run env "${H1[@]}" "$SMINOS" daemon tick
assert_equals "$(grep -c '"kind": "state"' "$LOG1/h1.$A.jsonl")" "$STATES_BEFORE" "two different unpublished words, a tick each, publish nothing"
run env "${H1[@]}" "$SMINOS" daemon tick
assert_contains "$(tail -1 "$LOG1/h1.$A.jsonl")" '"state": "waiting", "machine": "h1"' "the second word held for a second tick is published"
md_peer h1 a "$A" idle
run env "${H1[@]}" "$SMINOS" daemon tick
run env "${H1[@]}" "$SMINOS" daemon tick
STATES_BEFORE="$(grep -c '"kind": "state"' "$LOG1/h1.$A.jsonl")"
md_peer h1 a "$A" busy
run env "${H1[@]}" "$SMINOS" daemon tick
run env "${H1[@]}" "$SMINOS" daemon tick
assert_contains "$(tail -1 "$LOG1/h1.$A.jsonl")" '"kind": "state", "session": "'"$A"'", "state": "busy", "machine": "h1"' "one that holds for two ticks is"
md_peer h1 a "$A" idle

# A second machine under a claimed name refuses to run, and writes nothing to the remote.
REMOTE_HEAD="$(gitq -C "$REMOTE" rev-parse main)"
run env "${H3[@]}" "$SMINOS" project attach
assert_rc 1 "$RC" "attach under a name another instance claimed is refused"
assert_contains "$OUT" "the machine name h2 is claimed by another instance" "saying the name is claimed"
assert_contains "$OUT" "Events already written under this name cannot be published under another name." "the refusal says a rename cannot publish existing events"
assert_contains "$OUT" "Choose a unique DAEMON_HOST before this registry's first say or attach." "the refusal places the unique-name recovery before the first write or attach"
assert_contains "$OUT" "keep the name and remove machines/h2.json from the remote only when the other machine is gone and pushed nothing under this name" "the refusal limits claim removal to a departed machine that pushed no events"
assert_contains "$OUT" "or accept that the pre-attach events stay local" "the refusal names accepting a local-only pre-attach stream"
run env "${H3[@]}" "$SMINOS" daemon tick
assert_rc 1 "$RC" "a claimed machine name refuses to run: tick"
assert_contains "$OUT" "refuses to run" "saying so"
run env "${H3[@]}" "$SMINOS" daemon run --interval 1
assert_rc 1 "$RC" "and run"
assert_equals "$(gitq -C "$REMOTE" rev-parse main)" "$REMOTE_HEAD" "nothing of it reached the remote"
assert_contains "$(cat "$MD/h3/sminos/daemon.log")" "refused: the machine name h2 is claimed" "the refusal is in daemon.log"

# A stalled remote: the fetch and the push wait outside .sync.lock, so a
# fetch that hangs blocks no say and no Stop export; what they append during
# it is committed and integrated in the same exclusive phase. The remote is
# reached over a stand-in ssh that waits while a gate file exists.
cat > "$MD/fake-ssh" <<'SSH'
#!/bin/sh
# ssh, as GIT_SSH_VARIANT=simple calls it (host, command): run the command here.
[ -z "${SSH_ENTERED:-}" ] || : > "$SSH_ENTERED"
while [ -n "${SSH_GATE:-}" ] && [ -f "$SSH_GATE" ]; do sleep 0.05; done
exec sh -c "$2"
SSH
chmod +x "$MD/fake-ssh"
export GIT_SSH_COMMAND="$MD/fake-ssh" GIT_SSH_VARIANT=simple
STALL="$MD/stall.git"
gitq init -q --bare "$STALL"
SR="$MD/SR"
mkdir -p "$SR"
gitq init -q "$SR"
cd "$SR"
run env "${H1[@]}" "$SMINOS" project init --name stall --remote "ssh://stall$STALL"
gitq -C "$SR" add .smns
gitq -C "$SR" commit -qm smns
STP="$(smns_id "$SR")"
SLOG="$MD/h1/sminos/projects/$STP/log"
SS=5a000005-0000-4000-8000-00000000005a
STX="$MD/h1/.claude/projects/st/$SS.jsonl"
mkdir -p "$(dirname "$STX")"
tx "$STX" prompt 5b000001 "start"
md_peer h1 sess "$SS" idle interactive "$SR"
md_hook() { # event session cwd transcript [source] — the hook under h1
  set +e
  HOOK_OUT="$(printf '{"session_id":"%s","transcript_path":"%s","cwd":"%s","hook_event_name":"%s","source":"%s"}' \
    "$2" "$4" "$3" "$1" "${5:-}" | env "${H1[@]}" CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" "$HOOK" 2>&1)"
  HOOK_RC=$?
  set -e
}
md_hook SessionStart "$SS" "$SR" "$STX" startup
run env "${H1[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "stall: synced" "a project mirrored over ssh syncs"
run env "${H2[@]}" "$SMINOS" project attach
run env "${H2[@]}" "$SMINOS" say "from h2 before the stall"
run env "${H2[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "stall: synced" "the other home pushes to it"
GATE="$MD/ssh-gate"
touch "$GATE"
rm -f "$MD/ssh-entered"
env "${H1[@]}" SSH_GATE="$GATE" SSH_ENTERED="$MD/ssh-entered" "$SMINOS" daemon tick > "$MD/stalled-tick.out" 2>&1 & STALLED=$!
for _ in $(seq 1 100); do [ -f "$MD/ssh-entered" ] && break; sleep 0.05; done
assert_file_exists "$MD/ssh-entered" "h1's tick is inside a fetch that hangs"
T0="$(clock)"
run env "${H1[@]}" "$SMINOS" say "said while the fetch hangs"
SAY_TOOK="$(since "$T0")"
assert_rc 0 "$RC" "a say during the hung fetch records"
if python3 -c 'import sys; sys.exit(float(sys.argv[1]) > 2.0)' "$SAY_TOOK"; then pass "unblocked (${SAY_TOOK}s)"; else
  fail "unblocked"; echo "    took ${SAY_TOOK}s"; fi
tx "$STX" asst 5b000002 "<message>exported while the fetch hangs</message>"
T0="$(clock)"
md_hook Stop "$SS" "$SR" "$STX"
STOP_TOOK="$(since "$T0")"
assert_contains "$(cat "$SLOG/h1.$SS.jsonl")" "exported while the fetch hangs" "a Stop export during the hung fetch records the message"
if python3 -c 'import sys; sys.exit(float(sys.argv[1]) > 2.0)' "$STOP_TOOK"; then pass "unblocked (${STOP_TOOK}s)"; else
  fail "unblocked"; echo "    took ${STOP_TOOK}s"; fi
if kill -0 "$STALLED" 2>/dev/null; then pass "while the tick still waits on the fetch"; else fail "while the tick still waits on the fetch"; fi
rm -f "$GATE"
wait "$STALLED" || true
assert_contains "$(cat "$MD/stalled-tick.out")" "stall: synced" "released, the tick integrates"
SAID="$(gitq -C "$SLOG" log -S'said while the fetch hangs' --format=%H | tail -1)"
EXPORTED="$(gitq -C "$SLOG" log -S'exported while the fetch hangs' --format=%H | tail -1)"
# The commit holding both appends is the merge's first parent: committed in the
# phase that merged, not after it.
MERGES="$(gitq -C "$SLOG" rev-list --merges --parents HEAD)"
if [[ -n "$SAID" && "$SAID" == "$EXPORTED" ]] && grep -q "^[0-9a-f]* $SAID " <<<"$MERGES"; then
  pass "what was appended during the fetch is committed before the remote is merged, in the same phase"
else fail "what was appended during the fetch is committed before the remote is merged, in the same phase"
  echo "    said=$SAID exported=$EXPORTED"; gitq -C "$SLOG" log --graph --format='%h %p %s' | sed 's/^/    /'; fi
assert_contains "$(cat "$SLOG/h2.human.jsonl")" "from h2 before the stall" "the other home's history is integrated"
assert_contains "$(gitq -C "$STALL" log -p main)" "said while the fetch hangs" "and h1's append is pushed"
# A fetch past its bound is abandoned, and the tick goes on.
touch "$GATE"
T0="$(clock)"
run env "${H1[@]}" SSH_GATE="$GATE" SMINOS_GIT_TIMEOUT=1 "$SMINOS" daemon tick
TOOK="$(since "$T0")"
rm -f "$GATE"
assert_contains "$OUT" "stall: not synced" "a fetch that hangs past its bound is abandoned"
assert_contains "$OUT" "demo: synced" "and the tick goes on with the other projects"
if python3 -c 'import sys; sys.exit(float(sys.argv[1]) > 5.0)' "$TOOK"; then pass "within its bound (${TOOK}s for 1s)"; else
  fail "within its bound"; echo "    took ${TOOK}s"; fi
assert_contains "$(cat "$MD/h1/sminos/daemon.log")" "timed out after 1s" "daemon.log says why"
run env "${H1[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "stall: synced" "the next tick syncs again"
# A git killed mid-step leaves its lock in the mirror, and every sync after it
# would fail on that lock. One older than the git bound is a leftover (no git
# of the daemon's runs while it holds the sync): removed and logged. A fresh
# one is left alone.
run env "${H2[@]}" "$SMINOS" say --in demo "moves the remote past a stale lock"
run env "${H2[@]}" "$SMINOS" daemon tick
run env "${H1[@]}" "$SMINOS" say --in demo "said past a stale lock"
mkdir -p "$LOG1/.git/refs/remotes/origin"
: > "$LOG1/.git/index.lock"
: > "$LOG1/.git/refs/remotes/origin/main.lock"
run env "${H1[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "demo: not synced" "a fresh git lock in the mirror is left alone: the sync waits on it"
assert_file_exists "$LOG1/.git/index.lock" "the lock stays"
python3 -c 'import os, sys, time
t = time.time() - 120
for p in sys.argv[1:]:
    os.utime(p, (t, t))' "$LOG1/.git/index.lock" "$LOG1/.git/refs/remotes/origin/main.lock"
run env "${H1[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "demo: synced" "one older than the git bound is a leftover: removed, and the sync goes on"
assert_file_absent "$LOG1/.git/index.lock" "the stale index lock is gone"
assert_file_absent "$LOG1/.git/refs/remotes/origin/main.lock" "and the stale ref lock a killed fetch would leave"
assert_contains "$(cat "$LOG1/h2.human.jsonl")" "moves the remote past a stale lock" "the fetch brings the other home's append"
assert_contains "$(gitq -C "$REMOTE" log -p main)" "said past a stale lock" "and this home's append is committed and pushed"
# The age is the lock's when the tick read it: 120 s, or a little more.
if grep -qE 'index\.lock, a git lock 1[2-9][0-9]s old' "$MD/h1/sminos/daemon.log"; then
  pass "daemon.log names each lock removed, with its age"; else
  fail "daemon.log names each lock removed, with its age"; tail -3 "$MD/h1/sminos/daemon.log"; fi
unset GIT_SSH_COMMAND GIT_SSH_VARIANT
cd "$RR"

# A read-only machine (the desk's DC7, §6): nothing written on another machine
# is delivered on it — not to a live session, and no stopped seat is resumed
# for it — and the event is settled undelivered, never delivered later; what
# is written on the machine itself is delivered as before.
run env "${H1[@]}" "$SMINOS" spawn c "wait for instructions"
C="$(banner_uuid "$OUT")"
run env "${H1[@]}" "$SMINOS" daemon tick
run env "${H2[@]}" "$SMINOS" daemon tick
run env "${H1[@]}" "$SMINOS" daemon policy --read-only on
assert_rc 0 "$RC" "the owner sets h1 read-only"
assert_contains "$OUT" "read-only: yes" "and the policy says so"
RESUMES_C="$(grep -c -- "--resume $C" "$MD/h1/stub/log/calls.log" || true)"
CLAUDE_CODE_SESSION_ID="$B" run env "${H2[@]}" "$SMINOS" say "@a @c from h2 while h1 is read-only"
assert_contains "$OUT" "c: recorded (on h1)" "b's say to a and to the stopped seat c is for h1 to deliver"
run env "${H2[@]}" "$SMINOS" daemon tick
run env "${H1[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "delivered 0" "h1 delivers none of it"
assert_not_contains "$(md_inbox a)" "while h1 is read-only" "the live session is sent nothing"
assert_equals "$(grep -c -- "--resume $C" "$MD/h1/stub/log/calls.log" || true)" "$RESUMES_C" "and the stopped seat is not resumed"
run env "${H1[@]}" "$SMINOS" say "@a written on h1 itself"
assert_contains "$OUT" "a: sent" "a message written on h1 is delivered as before"
assert_contains "$(md_inbox a)" "written on h1 itself" "a receives it"
run env "${H1[@]}" "$SMINOS" daemon policy --read-only off
assert_contains "$OUT" "read-only: no" "the owner lifts it"
run env "${H1[@]}" "$SMINOS" daemon tick
assert_not_contains "$(md_inbox a)" "while h1 is read-only" "what was refused was settled: it is never delivered later"
assert_equals "$(grep -c -- "--resume $C" "$MD/h1/stub/log/calls.log" || true)" "$RESUMES_C" "nor resumes c"

# One machine, a project with no remote: the daemon delivers what the fast
# path left owed. x and y are seats; a seat whose session is down is woken
# by a tag, and a wake that does not launch holds the message (T2's §4).
LR2="$MD/solo-repo"
mkdir -p "$LR2"
gitq init -q "$LR2"
cd "$LR2"
run env "${SOLO[@]}" "$SMINOS" spawn x "wait"
X="$(banner_uuid "$OUT")"
run env "${SOLO[@]}" "$SMINOS" spawn y "wait"
Y="$(banner_uuid "$OUT")"
SOLOP=local-solo-repo
md_peer solo x "$X" idle bg "$LR2"
STUB_FAIL_BG=1 run env "${SOLO[@]}" "$SMINOS" say "@x @y both of you"
assert_contains "$OUT" "x: sent" "an event to two local members reaches the first"
assert_contains "$OUT" "y: recorded and held: the session is stopped and is not woken: waking it failed" "and the second's wake fails: held"
md_peer solo y "$Y" idle bg "$LR2"
run env "${SOLO[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "solo-repo: reconciled 0 · delivered 1 to y" "a later tick delivers it to the second"
run env "${SOLO[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "delivered 0" "and nothing more"
assert_equals "$(bodies md-x | grep -c 'both of you$')" 1 "the first received it once"
assert_equals "$(bodies md-y | grep -c 'both of you$')" 1 "the second once"

# A daemon restarted between the push and the record delivers at most once more.
rm -f "$MD/solo/.claude/sessions/y.json"
STUB_FAIL_BG=1 run env "${SOLO[@]}" "$SMINOS" say "@y restart me"
assert_contains "$OUT" "y: recorded and held: the session is stopped and is not woken: waking it failed" "an event to y is owed"
md_peer solo y "$Y" idle bg "$LR2"
touch "$TEST_ROOT/in-md-y.received.hold"
rm -f "$TEST_ROOT/in-md-y.received.held"
env "${SOLO[@]}" "$SMINOS" daemon tick > /dev/null 2>&1 & DOOMED=$!
disown "$DOOMED"
wait_until test -f "$TEST_ROOT/in-md-y.received.held" || true
assert_file_exists "$TEST_ROOT/in-md-y.received.held" "a tick pushes to y"
kill -9 "$DOOMED"
doomed_gone() { ! kill -0 "$DOOMED" 2>/dev/null; }
wait_until doomed_gone || true
rm -f "$TEST_ROOT/in-md-y.received.hold"
run env "${SOLO[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "delivered 1 to y" "killed before settling it, the restarted daemon pushes it again"
run env "${SOLO[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "delivered 0" "and then never again"
assert_equals "$(bodies md-y | grep -c '^@y restart me$')" 2 "at most once more: two frames in all"
# A wake that keeps failing holds the message (T2's §4): no attempt is counted and it is never given up; the
# daemon tries again on the wake's schedule, not every tick, and delivers it once a process of y takes it.
rm -f "$MD/solo/.claude/sessions/y.json"
STUB_FAIL_BG=1 run env "${SOLO[@]}" "$SMINOS" say "@y never arrives"
assert_contains "$OUT" "y: recorded and held: the session is stopped and is not woken: waking it failed" "the sender is told it is held, and why"
HELD_SEQ="$(seq_of "$MD/solo/sminos/projects/$SOLOP/log/solo.human.jsonl")"
CALLS_BEFORE="$(grep -c -- "--resume $Y" "$MD/solo/stub/log/calls.log")"
STUB_FAIL_BG=1 run env "${SOLO[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "delivered 0" "a tick before its wake is due delivers nothing"
STUB_FAIL_BG=1 run env "${SOLO[@]}" "$SMINOS" daemon tick
assert_equals "$(grep -c -- "--resume $Y" "$MD/solo/stub/log/calls.log")" "$CALLS_BEFORE" "and launches nothing"
assert_equals "$(python3 -c 'import json,sys; w = json.load(open(sys.argv[1]))["solo/human"]; s = int(sys.argv[2]); print(w.get("attempts", 0), s in [int(x[0]) for x in w.get("held", [])], w["settled"] < s)' "$MD/solo/sminos/projects/$SOLOP/delivered/$Y.json" "$HELD_SEQ")" \
  "0 True True" "held for its thread, owed, no attempt counted"
assert_not_contains "$(cat "$MD/solo/sminos/daemon.log")" "gave up delivering solo/human:$HELD_SEQ" "never given up"
md_peer solo y "$Y" idle bg "$LR2"
run env "${SOLO[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "delivered 1 to y" "pushed once a process of y takes it"
assert_equals "$(bodies md-y | grep -c '^@y never arrives$')" 1 "once"

# daemon run: an owed event in a remote-less project is delivered while a
# derivation child sleeps (one at a time), and a session that appears after
# the loop started is seen.
rm -f "$MD/solo/.claude/sessions/y.json"
STUB_FAIL_BG=1 run env "${SOLO[@]}" "$SMINOS" say "@y from before the run"
assert_contains "$OUT" "y: recorded and held: the session is stopped and is not woken: waking it failed" "another event to y is owed"
SL=5c000005-0000-4000-8000-00000000005c
SLX="$MD/solo/.claude/projects/sl/$SL.jsonl"
mkdir -p "$(dirname "$SLX")"
tx "$SLX" prompt 5d000001 "prompt 1"
tx "$SLX" tool 5e000001 10
md_peer solo sleeper "$SL" idle interactive "$LR2"
env "${SOLO[@]}" STUB_FAIL_BG=1 SMINOS_DERIVE_EVERY=1 STUB_FORK_SLEEP=10 STUB_FORK_RESULT="watches the sleepy fixture" \
  "$SMINOS" daemon run --interval 1 > "$MD/run-solo.out" 2>&1 & RUNS=$!
for _ in $(seq 1 100); do grep -q '^fork-env:' "$MD/solo/stub/log/calls.log" 2>/dev/null && break; sleep 0.05; done
assert_contains "$(cat "$MD/solo/stub/log/calls.log")" "fork-env:internal=1" "run starts derive --all, whose fork sleeps"
md_peer solo y "$Y" idle bg "$LR2"
for _ in $(seq 1 100); do grep -q 'from before the run' "$TEST_ROOT/in-md-y.received" && break; sleep 0.05; done
assert_contains "$(md_inbox y)" "from before the run" "run delivers an owed event in a project with no remote"
assert_not_contains "$(cat "$MD/solo/sminos/projects/$SOLOP/log/solo.$SL.jsonl")" '"source": "derived"' "while the derivation child still sleeps"
NC=5f00000f-0000-4000-8000-00000000005f
md_peer solo newcomer "$NC" idle interactive "$LR2"
for _ in $(seq 1 100); do grep -q '"kind": "joined"' "$MD/solo/sminos/projects/$SOLOP/log/solo.$NC.jsonl" 2>/dev/null && break; sleep 0.05; done
assert_contains "$(cat "$MD/solo/sminos/projects/$SOLOP/log/solo.$NC.jsonl" 2>/dev/null)" '"kind": "joined"' "run sees a session that appeared after it started"
assert_equals "$(grep -c '^fork-env:' "$MD/solo/stub/log/calls.log")" 1 "one derivation in flight at a time, though one is due every second"
kill "$RUNS"; wait "$RUNS" || true
assert_contains "$(cat "$MD/run-solo.out")" "delivered 1 to y" "the loop reports the delivery"
for _ in $(seq 1 300); do grep -q '"source": "derived"' "$MD/solo/sminos/projects/$SOLOP/log/solo.$SL.jsonl" && break; sleep 0.05; done
assert_contains "$(cat "$MD/solo/sminos/projects/$SOLOP/log/solo.$SL.jsonl")" '"text": "watches the sleepy fixture", "source": "derived"' "the derivation finishes on its own"
# Two ticks at once, a derivation due: exactly one derive starts.
FORKS_BEFORE="$(grep -c '^fork-env:' "$MD/solo/stub/log/calls.log")"
STARTS_BEFORE="$(grep -c 'derive --all started' "$MD/solo/sminos/daemon.log")"
python3 - "$MD/solo/sminos/daemon/state.json" <<'PY_DUE'
import json, sys
d = json.load(open(sys.argv[1])); d["derive"]["started"] = 0; json.dump(d, open(sys.argv[1], "w"))
PY_DUE
python3 - "$MD/solo/sminos/projects/$SOLOP/log/solo.$SL.jsonl" <<'PY_STALE'
import json, sys
lines = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
with open(sys.argv[1], "w") as f:
    for e in lines:
        if e.get("kind") == "in-charge":
            e["ts"] = "2000-01-01T00:00:00.000Z"   # the derived line is old: a derivation is due again
        f.write(json.dumps(e) + "\n")
PY_STALE
env "${SOLO[@]}" SMINOS_DERIVE_EVERY=1 STUB_FORK_SLEEP=3 "$SMINOS" daemon tick > "$TEST_ROOT/md-tick-a.out" 2>&1 & TA=$!
env "${SOLO[@]}" SMINOS_DERIVE_EVERY=1 STUB_FORK_SLEEP=3 "$SMINOS" daemon tick > "$TEST_ROOT/md-tick-b.out" 2>&1 & TB=$!
set +e; wait "$TA"; TA_RC=$?; wait "$TB"; TB_RC=$?; set -e
assert_rc 0 "$TA_RC" "the first of two concurrent ticks exits 0"
assert_rc 0 "$TB_RC" "the second exits 0"
assert_contains "$(cat "$TEST_ROOT/md-tick-a.out")" "solo-repo: reconciled" "the first ticked the project"
assert_contains "$(cat "$TEST_ROOT/md-tick-b.out")" "solo-repo: reconciled" "the second ticked the project"
for _ in $(seq 1 100); do [ "$(grep -c '^fork-env:' "$MD/solo/stub/log/calls.log")" -gt "$FORKS_BEFORE" ] && break; sleep 0.05; done
sleep 0.5
assert_equals "$(( $(grep -c 'derive --all started' "$MD/solo/sminos/daemon.log") - STARTS_BEFORE ))" 1 "two ticks at once start exactly one derive between them"
assert_equals "$(( $(grep -c '^fork-env:' "$MD/solo/stub/log/calls.log") - FORKS_BEFORE ))" 1 "one fork"
# A derivation child the process holds no handle on: one started before
# `daemon run` restarted in place, which keeps the pid and its children. It
# reads as running while it runs; once it ends it is reaped, where its zombie
# would read as running for the rest of the process's life.
assert_equals "$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" <<'PY_ORPHAN'
import os, sys, time
sys.path.insert(0, sys.argv[1])
import sminos, sminos_daemon as d
pid = os.posix_spawn("/bin/sleep", ["sleep", "0.5"], dict(os.environ))
rec = {"pid": pid, "start": sminos.proc_start(pid)}
running = d.derive_running(rec)
time.sleep(1.5)
ended = d.derive_running(rec)
try:
    os.waitpid(pid, os.WNOHANG)
    reaped = False
except ChildProcessError:
    reaped = True
print(running, ended, reaped)
PY_ORPHAN
)" "True False True" "a derivation from before a restart in place reads as running, then is reaped once it ends"
for _ in $(seq 1 200); do [ -z "$(find "$MD/solo/sminos/internal" -type f 2>/dev/null)" ] && break; sleep 0.05; done
# The daemon's own cadence (no SMINOS_DERIVE_EVERY): derive --all every five
# minutes, so a member that reaches ten tool calls is first derived within
# about that.
FR=5f000010-0000-4000-8000-000000000060
tx "$MD/solo/.claude/projects/sl/$FR.jsonl" tool 5f100001 9
md_peer solo fresh "$FR" idle interactive "$LR2"
derive_started_ago() { # seconds → the machine's last derivation started that long ago
  python3 - "$MD/solo/sminos/daemon/state.json" "$1" <<'PY_AGO'
import json, sys, time
d = json.load(open(sys.argv[1])); d["derive"]["started"] = time.time() - float(sys.argv[2]); json.dump(d, open(sys.argv[1], "w"))
PY_AGO
}
derive_starts() { grep -c 'derive --all started' "$MD/solo/sminos/daemon.log" || true; }
fresh_refused() { grep -q 'fresh: not derived — 9 tool calls, needs 10' "$MD/solo/sminos/daemon.log"; }
fresh_derived() { grep -q '"source": "derived"' "$MD/solo/sminos/projects/$SOLOP/log/solo.$FR.jsonl" 2>/dev/null; }
derive_child_gone() {
  ! kill -0 "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["derive"]["pid"])' "$MD/solo/sminos/daemon/state.json")" 2>/dev/null
}
wait_until derive_child_gone || true
STARTS_BEFORE="$(derive_starts)"
derive_started_ago 301
env -u SMINOS_DERIVE_EVERY "${SOLO[@]}" "$SMINOS" daemon tick > /dev/null 2>&1
assert_equals "$(( $(derive_starts) - STARTS_BEFORE ))" 1 "five minutes after the last derivation, a tick starts one"
wait_until fresh_refused || true
assert_contains "$(cat "$MD/solo/sminos/daemon.log")" "fresh: not derived — 9 tool calls, needs 10" "which refuses a member below the threshold"
wait_until derive_child_gone || true
tx "$MD/solo/.claude/projects/sl/$FR.jsonl" tool 5f100002
derive_started_ago 290
env -u SMINOS_DERIVE_EVERY "${SOLO[@]}" "$SMINOS" daemon tick > /dev/null 2>&1
assert_equals "$(( $(derive_starts) - STARTS_BEFORE ))" 1 "within five minutes of it, no tick starts another"
derive_started_ago 301
env -u SMINOS_DERIVE_EVERY "${SOLO[@]}" "$SMINOS" daemon tick > /dev/null 2>&1
assert_equals "$(( $(derive_starts) - STARTS_BEFORE ))" 2 "five minutes on, the next starts"
wait_until fresh_derived || true
assert_contains "$(cat "$MD/solo/sminos/projects/$SOLOP/log/solo.$FR.jsonl" 2>/dev/null)" '"source": "derived"' \
  "and derives the member that reached ten tool calls since"
for _ in $(seq 1 200); do [ -z "$(find "$MD/solo/sminos/internal" -type f 2>/dev/null)" ] && break; sleep 0.05; done
# A harness rename is recorded in a project with no remote too: the only
# record of a name change.
printf '{"pid":%s,"sessionId":"%s","name":"night-shift","nameSource":"user","kind":"interactive","status":"idle","cwd":"%s","messagingSocketPath":"%s"}\n' \
  "$SOCK_PID" "$NC" "$LR2" "$TEST_ROOT/in-md-newcomer.sock" > "$MD/solo/.claude/sessions/newcomer.json"
run env "${SOLO[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "solo-repo: reconciled 0 · published 1" "a tick in a project with no remote publishes a harness rename"
assert_contains "$(tail -1 "$MD/solo/sminos/projects/$SOLOP/log/solo.$NC.jsonl")" '"kind": "renamed", "session": "'"$NC"'", "alias": "night-shift", "name_source": "user"' "as renamed, with the name's source"
assert_not_contains "$(cat "$MD/solo/sminos/projects/$SOLOP/log/solo.$NC.jsonl")" '"kind": "state"' "and no state: only another machine reads that"
run env "${SOLO[@]}" "$SMINOS" daemon tick
assert_contains "$OUT" "solo-repo: reconciled 0 · delivered 0" "once"
cd "$RR"

# daemon install writes the launchd agent under the HOME it is given and loads nothing.
# (SMINOS_SERVICE pins the platform's choice to launchd, so these run on Linux too.)
export SMINOS_SERVICE=launchd
mkdir -p "$MD/inst/.claude" "$MD/lc"
printf '{"env": {"ANTHROPIC_BASE_URL": "x", "ANTHROPIC_AUTH_TOKEN": "y"}}\n' > "$MD/inst/.claude/clodex-settings.json"
printf '#!/bin/sh\necho "$*" >> "%s/launchctl.calls"\n' "$MD" > "$MD/lc/launchctl"
chmod +x "$MD/lc/launchctl"
run env HOME="$MD/inst" SMINOS_HOME="$MD/inst/sminos" PATH="$MD/lc:$PATH" ANTHROPIC_BASE_URL=http://gateway.test "$SMINOS" daemon install
assert_rc 0 "$RC" "daemon install succeeds"
PLIST="$MD/inst/Library/LaunchAgents/com.doperpowers.sminos-daemon.plist"
assert_file_exists "$PLIST" "it writes the agent under the HOME it is given"
assert_contains "$OUT" "launchctl bootstrap gui/" "and says how to load it"
assert_file_absent "$MD/launchctl.calls" "loading nothing itself"
# The Python the launcher ran, as it names itself (the install pins
# sys.executable, which need not be the path PATH found: Homebrew's python3
# reports its versioned binary).
INSTALL_PY="$(PATH="$MD/lc:$PATH" python3 -c 'import sys; print(sys.executable)')"
assert_equals "$(python3 - "$PLIST" "$MD/inst/sminos" "$PLUGIN_ROOT/skills/sminos/scripts/sminos.py" "$INSTALL_PY" <<'PY_PLIST'
import os, plistlib, sys
d = plistlib.load(open(sys.argv[1], "rb"))
env = d["EnvironmentVariables"]
args = d["ProgramArguments"]
print(d["Label"], args[2:], os.path.realpath(args[1]) == os.path.realpath(sys.argv[3]),
      os.path.realpath(args[0]) == os.path.realpath(sys.argv[4]),
      env["SMINOS_HOME"] == sys.argv[2], env.get("ANTHROPIC_BASE_URL"), "ANTHROPIC_AUTH_TOKEN" in env,
      bool(env.get("PATH")), d["KeepAlive"], d["RunAtLoad"], d.get("ProcessType"))
PY_PLIST
)" "com.doperpowers.sminos-daemon ['daemon', 'run'] True True True http://gateway.test False True True True Interactive" \
  "a well-formed plist: daemon run through this CLI's sminos.py on the Python that ran the install, SMINOS_HOME, PATH, the gateway route as the environment sets it, in the sessions' scheduling band"
assert_contains "$OUT" "on $INSTALL_PY (Python 3." "the install says which Python the service runs on"
assert_equals "$(mode_of "$PLIST")" "0600" "readable only by its owner: it may carry the gateway's token"
# A first install, before any verb made the registry: launchd opens daemon.out
# in it before the daemon runs, so the install makes it.
run env HOME="$MD/fresh-inst" SMINOS_HOME="$MD/fresh-inst/sminos" PATH="$MD/lc:$PATH" "$SMINOS" daemon install
assert_rc 0 "$RC" "a first install, with no registry yet, succeeds"
FRESH_LOG="$(python3 -c 'import plistlib, sys; d = plistlib.load(open(sys.argv[1], "rb")); print(d["StandardOutPath"], d["StandardErrorPath"])' "$MD/fresh-inst/Library/LaunchAgents/com.doperpowers.sminos-daemon.plist")"
assert_equals "$FRESH_LOG" "$MD/fresh-inst/sminos/daemon.out $MD/fresh-inst/sminos/daemon.out" "its output paths are in the registry"
assert_equals "$(mode_of "$MD/fresh-inst/sminos" 2>/dev/null || echo absent)" "0700" "which the install made, its owner's only"
# A CLI running from the versioned plugin cache installs the marketplace
# clone's CLI, which plugin updates keep: the sminos plugin's folder in the
# clone (the marketplace is the doperpowers repository, sminos one of its
# plugins); with no clone known, refused.
CACHE="$MD/inst/.claude/plugins/cache/doperpowers/sminos/9.9.9"
MKT="$MD/inst/.claude/plugins/marketplaces/doperpowers"
mkdir -p "$CACHE/skills" "$MKT/sminos/skills/sminos/scripts"
cp -R "$PLUGIN_ROOT/skills/sminos" "$CACHE/skills/"
printf '\n' > "$MKT/sminos/skills/sminos/scripts/sminos.py"
printf '{"doperpowers": {"installLocation": "%s", "autoUpdate": true}}\n' "$MKT" > "$MD/inst/.claude/plugins/known_marketplaces.json"
plist_cli() { python3 -c 'import os, plistlib, sys; print(os.path.realpath(plistlib.load(open(sys.argv[1], "rb"))["ProgramArguments"][1]))' "$PLIST"; }
real() { python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$1"; }
run env HOME="$MD/inst" SMINOS_HOME="$MD/inst/sminos" PATH="$MD/lc:$PATH" "$CACHE/skills/sminos/scripts/sminos" daemon install
assert_rc 0 "$RC" "install from the plugin cache succeeds"
assert_equals "$(plist_cli)" "$(real "$MKT/sminos/skills/sminos/scripts/sminos.py")" "and runs the marketplace clone's CLI, the sminos plugin's folder in it, not the versioned cache's"
PLIST_BEFORE="$(cat "$PLIST")"
mv "$MKT/sminos/skills/sminos/scripts/sminos.py" "$MD/clone-cli.away"
run env HOME="$MD/inst" SMINOS_HOME="$MD/inst/sminos" PATH="$MD/lc:$PATH" "$CACHE/skills/sminos/scripts/sminos" daemon install
assert_rc 1 "$RC" "from the cache with the clone's CLI missing, install is refused"
assert_contains "$OUT" "marketplace clone it would run instead is missing ($MKT/sminos/skills/sminos/scripts/sminos.py)" "saying the clone's CLI is missing, by its path"
assert_contains "$OUT" "or run the install from a checkout" "and how to recover"
mv "$MD/clone-cli.away" "$MKT/sminos/skills/sminos/scripts/sminos.py"
rm "$MD/inst/.claude/plugins/known_marketplaces.json"
run env HOME="$MD/inst" SMINOS_HOME="$MD/inst/sminos" PATH="$MD/lc:$PATH" "$CACHE/skills/sminos/scripts/sminos" daemon install
assert_rc 1 "$RC" "with no marketplace entry at all, refused too"
assert_contains "$OUT" "no doperpowers entry in" "naming what is missing"
assert_equals "$(cat "$PLIST")" "$PLIST_BEFORE" "a refused install writes no plist"
assert_file_absent "$MD/launchctl.calls" "still loading nothing"
unset SMINOS_SERVICE
# On Linux, daemon install writes a systemd user unit under the launchd
# agent's contract: the stable CLI, the same environment, 0600, daemon.out,
# and nothing loaded. A value the unit file must escape (a quote, a
# backslash, a specifier's %, a variable's $) comes back as the environment
# set it.
printf '#!/bin/sh\necho "$0 $*" >> "%s/service.calls"\n' "$MD" > "$MD/lc/systemctl"
cp "$MD/lc/systemctl" "$MD/lc/loginctl"
chmod +x "$MD/lc/systemctl" "$MD/lc/loginctl"
SD_URL='http://gw.test/p%41th?a="b"&c=\d$HOME'
mkdir -p "$MD/sd/.claude"
printf '{"env": {"ANTHROPIC_BASE_URL": "x", "ANTHROPIC_AUTH_TOKEN": "y"}}\n' > "$MD/sd/.claude/clodex-settings.json"
run env HOME="$MD/sd" SMINOS_HOME="$MD/sd/sminos" SMINOS_SERVICE=systemd XDG_CONFIG_HOME= PATH="$MD/lc:$PATH" \
  LOGNAME='x; printf injected' ANTHROPIC_BASE_URL="$SD_URL" DAEMON_HOST=sd-box "$SMINOS" daemon install
assert_rc 0 "$RC" "daemon install writes a systemd unit"
UNIT="$MD/sd/.config/systemd/user/sminos-daemon.service"
assert_file_exists "$UNIT" "under the HOME it is given, where the user's manager looks"
assert_contains "$OUT" "systemctl --user daemon-reload && systemctl --user enable --now sminos-daemon.service" "and says how to load it"
assert_contains "$OUT" "systemctl --user disable --now sminos-daemon.service" "and unload it"
assert_contains "$OUT" "loginctl enable-linger" "and that lingering keeps it with nobody logged in"
assert_not_contains "$OUT" "injected" "naming no user after it: LOGNAME is the caller's to set"
assert_file_absent "$MD/service.calls" "running neither systemctl nor loginctl"
assert_equals "$(mode_of "$UNIT")" "0600" "readable only by its owner: it may carry the gateway's token"
assert_equals "$(mode_of "$MD/sd/sminos" 2>/dev/null || echo absent)" "0700" "the registry, made for daemon.out"
unit_fields() { # unit-file → the fields a reader of it gets, one per line
  python3 - "$1" <<'PY_UNIT'
import os, re, sys
def word(w):
    # One double-quoted word: C escapes undone, then a specifier's %%.
    m = re.fullmatch(r'"((?:[^"\\]|\\.)*)"', w)
    assert m, w
    return re.sub(r'\\(.)', lambda e: {"n": "\n"}.get(e.group(1), e.group(1)), m.group(1)).replace("%%", "%")
section, out = "", []
for line in open(sys.argv[1]):
    line = line.rstrip("\n")
    if not line or line.startswith("#"):
        continue
    if line.startswith("["):
        section = line
        continue
    key, value = line.split("=", 1)
    if key == "ExecStart":
        # The program, then its first argument, whose `$$` systemd reads as `$`.
        cmd, script, args = re.fullmatch(r'("(?:[^"\\]|\\.)*") ("(?:[^"\\]|\\.)*") (.*)', value).groups()
        value = "%s %s | %s" % (os.path.realpath(word(cmd)), os.path.realpath(word(script).replace("$$", "$")), args)
    elif key == "Environment":
        value = word(value)
    out.append("%s %s=%s" % (section, key, value))
print("\n".join(out))
PY_UNIT
}
FIELDS="$(unit_fields "$UNIT")"
assert_contains "$FIELDS" "[Service] ExecStart=$(real "$INSTALL_PY") $(real "$PLUGIN_ROOT/skills/sminos/scripts/sminos.py") | daemon run" \
  "it runs daemon run through this CLI's sminos.py, on the Python that ran the install"
assert_contains "$FIELDS" "[Service] Environment=SMINOS_HOME=$MD/sd/sminos" "with the registry"
assert_contains "$FIELDS" "[Service] Environment=PATH=$MD/lc:" "the PATH it was installed with"
assert_contains "$FIELDS" "[Service] Environment=DAEMON_HOST=sd-box" "the machine's name"
assert_contains "$FIELDS" "[Service] Environment=ANTHROPIC_BASE_URL=$SD_URL" "and the gateway route, escaped so systemd reads it back as set"
assert_not_contains "$FIELDS" "ANTHROPIC_AUTH_TOKEN" "only what the environment sets"
assert_contains "$FIELDS" "[Service] Restart=always" "restarted whenever it exits: on new code, after a crash"
assert_contains "$FIELDS" "[Service] KillMode=process" "a stop signals the daemon alone, as launchd does its process group"
assert_contains "$FIELDS" "[Service] StandardOutput=append:$MD/sd/sminos/daemon.out" "its output to daemon.out"
assert_contains "$FIELDS" "[Service] StandardError=append:$MD/sd/sminos/daemon.out" "both streams"
assert_contains "$FIELDS" "[Install] WantedBy=default.target" "started with the user's manager, so at boot under lingering"
# A registry path holding a line break would put directives of its own in the
# unit's output lines: the install refuses, writing nothing.
run env HOME="$MD/nl" SMINOS_HOME="$MD/nl/reg"$'\n'"ExecStartPre=/bin/true" SMINOS_SERVICE=systemd XDG_CONFIG_HOME= PATH="$MD/lc:$PATH" "$SMINOS" daemon install
assert_rc 1 "$RC" "a registry path with a line break refuses the systemd install"
assert_contains "$OUT" "line break" "saying so"
assert_file_absent "$MD/nl/.config/systemd" "and writes no unit"
# The user's manager reads XDG_CONFIG_HOME when it is set; so does install.
run env HOME="$MD/sd" SMINOS_HOME="$MD/sd/sminos" SMINOS_SERVICE=systemd XDG_CONFIG_HOME="$MD/sd/xdg" PATH="$MD/lc:$PATH" "$SMINOS" daemon install
assert_file_exists "$MD/sd/xdg/systemd/user/sminos-daemon.service" "under XDG_CONFIG_HOME when it is set"
# From the versioned plugin cache, the unit runs the marketplace clone's CLI.
printf '{"doperpowers": {"installLocation": "%s", "autoUpdate": true}}\n' "$MKT" > "$MD/inst/.claude/plugins/known_marketplaces.json"
run env HOME="$MD/inst" SMINOS_HOME="$MD/inst/sminos" SMINOS_SERVICE=systemd XDG_CONFIG_HOME= PATH="$MD/lc:$PATH" \
  "$CACHE/skills/sminos/scripts/sminos" daemon install
assert_rc 0 "$RC" "a systemd install from the plugin cache succeeds"
assert_contains "$(unit_fields "$MD/inst/.config/systemd/user/sminos-daemon.service")" \
  "[Service] ExecStart=$(real "$INSTALL_PY") $(real "$MKT/sminos/skills/sminos/scripts/sminos.py") | daemon run" \
  "and runs the marketplace clone's CLI, not the versioned cache's"
assert_file_absent "$MD/service.calls" "still loading nothing"
# The platform chooses: launchd on macOS, systemd on Linux, a refusal elsewhere.
run env HOME="$MD/pc" SMINOS_HOME="$MD/pc/sminos" XDG_CONFIG_HOME= PATH="$MD/lc:$PATH" "$SMINOS" daemon install
assert_rc 0 "$RC" "with nothing forcing it, install follows the platform"
case "$(uname -s)" in
  Darwin) assert_file_exists "$MD/pc/Library/LaunchAgents/com.doperpowers.sminos-daemon.plist" "on macOS, the launchd agent"
          assert_file_absent "$MD/pc/.config/systemd" "and no unit" ;;
  Linux)  assert_file_exists "$MD/pc/.config/systemd/user/sminos-daemon.service" "on Linux, the systemd unit"
          assert_file_absent "$MD/pc/Library" "and no plist" ;;
esac
assert_equals "$(python3 - "$PLUGIN_ROOT/skills/sminos/scripts" <<'PY_PLATFORM' 2>/dev/null
import sys
sys.path.insert(0, sys.argv[1])
import sminos_daemon as d
picked = []
for platform in ("darwin", "linux", "freebsd14"):
    sys.platform = platform
    try:
        picked.append(d.service())
    except SystemExit as e:
        picked.append("refused %s" % e.code)
print(" ".join(picked))
PY_PLATFORM
)" "launchd systemd refused 1" "launchd on darwin, systemd on linux, and a refusal on any other platform"
assert_file_absent "$MD/service.calls" "and no install ran a service manager"
# sminos needs Python 3.10 (sminos.MIN_PYTHON), and the launcher runs the first
# python3 on PATH. From a shell whose first python3 is older (macOS's own
# /usr/bin/python3 is 3.9) every verb, install among them, stops saying what
# fixes it. An install run there with a newer Python pins that one, so the
# service it writes starts though its recorded PATH still finds the old one.
# The old python3 here is this one reporting 3.9; a real one is tried below.
mkdir -p "$MD/oldpy"
cat > "$MD/oldpy/python3" <<OLDPY
#!/bin/sh
exec "$INSTALL_PY" -c 'import collections, runpy, sys
sys.version_info = collections.namedtuple("version_info", "major minor micro releaselevel serial")(3, 9, 6, "final", 0)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")' "\$@"
OLDPY
chmod +x "$MD/oldpy/python3"
run env HOME="$MD/oldpy-home" SMINOS_HOME="$MD/oldpy-home/sminos" SMINOS_SERVICE=launchd PATH="$MD/oldpy:$MD/lc:$PATH" \
  "$SMINOS" daemon install
assert_rc 1 "$RC" "from a shell whose first python3 is 3.9, daemon install is refused"
assert_contains "$OUT" "sminos needs Python 3.10 or newer, and $INSTALL_PY is 3.9" "naming the Python it found too old"
assert_contains "$OUT" "put it first on PATH, or run sminos with it: <that python3> $(real "$PLUGIN_ROOT/skills/sminos/scripts/sminos.py")" \
  "and the fix"
assert_not_contains "$OUT" "Traceback" "not a traceback from the middle of an import"
assert_file_absent "$MD/oldpy-home/Library" "writing no service"
OLD_REAL=/usr/bin/python3
if [ -x "$OLD_REAL" ] && "$OLD_REAL" -c 'import sys; sys.exit(sys.version_info >= (3, 10))' 2>/dev/null; then
  run env HOME="$MD/oldpy-home" SMINOS_HOME="$MD/oldpy-home/sminos" SMINOS_SERVICE=launchd PATH="/usr/bin:/bin:$MD/lc" \
    "$SMINOS" daemon install
  assert_rc 1 "$RC" "under this machine's own $OLD_REAL ($("$OLD_REAL" -V 2>&1)), refused the same way"
  assert_contains "$OUT" "sminos needs Python 3.10 or newer, and " "sminos.py compiles on it, and its check runs"
  assert_not_contains "$OUT" "Traceback" "with no traceback"
else
  echo "  skip no python3 older than 3.10 at $OLD_REAL to try sminos's check on"
fi
run env HOME="$MD/pin" SMINOS_HOME="$MD/pin/sminos" SMINOS_SERVICE=launchd PATH="$MD/oldpy:$MD/lc:$PATH" \
  "$INSTALL_PY" "$PLUGIN_ROOT/skills/sminos/scripts/sminos.py" daemon install
assert_rc 0 "$RC" "run with a newer Python from that shell, the install succeeds"
assert_equals "$(python3 - "$MD/pin/Library/LaunchAgents/com.doperpowers.sminos-daemon.plist" "$MD/pin" "$MD/oldpy/python3" <<'PY_PINNED'
# The service as launchd starts it: its program and arguments, its environment
# alone. It is running once `daemon status`, run the same way, says so.
import os, plistlib, subprocess, sys, time
d = plistlib.load(open(sys.argv[1], "rb"))
argv, env = d["ProgramArguments"], {**d["EnvironmentVariables"], "HOME": sys.argv[2]}
first = subprocess.run(["sh", "-c", "command -v python3"], env=env, capture_output=True, text=True).stdout.strip()
with open(os.path.join(sys.argv[2], "service.out"), "w") as out:
    service = subprocess.Popen(argv, env=env, stdout=out, stderr=subprocess.STDOUT)
said, end = "", time.time() + 30
while time.time() < end and service.poll() is None and "daemon: running" not in said:
    said = subprocess.run(argv[:2] + ["daemon", "status"], env=env, capture_output=True, text=True).stdout
    time.sleep(0.2)
alive = service.poll() is None
service.terminate()
service.wait()
print(first == sys.argv[3], "daemon: running" in said, alive)
PY_PINNED
)" "True True True" "its service starts and runs though the PATH it records finds the 3.9 python3 first"
assert_equals "$(cd "$MD" && env HOME="$MD/pin" SMINOS_HOME="$MD/pin/sminos" PATH="$MD/oldpy:$PATH" "$INSTALL_PY" - "$PLUGIN_ROOT/skills/sminos/scripts" <<'PY_VERB'
import sys
sys.path.insert(0, sys.argv[1])
import sminos_rpc
rc, out, err = sminos_rpc.run_verb(["list", "--all"], ".", 60)
print(rc, err.strip()[:200])
PY_VERB
)" "0 " "and a verb it runs for the desk runs on its own Python, not the first python3 on that PATH"
# run notices new code: a change to its own scripts restarts the loop in place,
# the same process on the new code, so launchd's KeepAlive never sees an exit
# to throttle.
env HOME="$MD/inst" SMINOS_HOME="$MD/inst/sminos" "$CACHE/skills/sminos/scripts/sminos" daemon run --interval 1 > "$MD/run-code.out" 2>&1 & RUNC=$!
RUNC_LOG="$MD/inst/sminos/daemon.log"
# The change has to come after the loop read its code, so it is made again
# until the loop notices, rather than once after a guessed start-up time; a
# change waits for the scripts to hold still, so each is given time to.
run_restarted() { grep -Fq "daemon run (pid $RUNC): its code changed; restarting in place" "$RUNC_LOG" 2>/dev/null; }
# A marketplace update re-clones the marketplace: every script is a new file
# with a new mtime, most of them the same bytes. That is no change of code.
run_began() { grep -Fq "daemon run started (pid $RUNC," "$RUNC_LOG" 2>/dev/null; }
wait_until run_began || true
sleep 1  # its code is read just after that line
for f in "$CACHE"/skills/sminos/scripts/*.py; do cp "$f" "$f.new" && mv "$f.new" "$f"; done
sleep 4  # a tick (1 s) and the settle (1 s) would have restarted it by now
if kill -0 "$RUNC" 2>/dev/null && ! run_restarted; then pass "run keeps running when its scripts are re-made with the same bytes"; else
  fail "run keeps running when its scripts are re-made with the same bytes"; fi
run_noticed_code() {
  printf '\n' >> "$CACHE/skills/sminos/scripts/sminos_daemon.py"
  for _ in $(seq 1 60); do run_restarted && return 0; sleep 0.05; done
  return 1
}
wait_until run_noticed_code || true
run_started_twice() { [ "$(grep -Fc "daemon run started (pid $RUNC," "$RUNC_LOG" 2>/dev/null)" -ge 2 ]; }
wait_until run_started_twice || true
if kill -0 "$RUNC" 2>/dev/null && run_started_twice; then pass "run restarts in place once its code changes"; else
  fail "run restarts in place once its code changes"; fi
assert_contains "$(cat "$MD/run-code.out")" "its code changed: restarting in place" "saying why"
kill "$RUNC" 2>/dev/null || true
set +e; wait "$RUNC"; RUNC_RC=$?; set -e
assert_rc 0 "$RUNC_RC" "and SIGTERM still ends it, with exit 0"
run env "${H1[@]}" "$SMINOS" daemon
assert_rc 2 "$RC" "daemon with no verb is a usage error"
cd "$WORK"
unset STUB_COUNTER

if [ "$SMINOS_PART" = all ]; then run_suites; run_channels; fi
summary
