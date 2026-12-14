#!/usr/bin/env bash
# shellcheck source=sminos/tests/devcloud-isolation.sh
. "$(dirname "${BASH_SOURCE[0]}")/devcloud-isolation.sh"   # first: no test reaches a real devcloud (T1's M5)
#
# `sminos guide` (M7 of the sminos org directory,
# docs/doperpowers/specs/2026-10-18-smns-org-directory-design.md §9): the text
# the SessionStart hook injects. It reads the hook's payload on stdin and
# prints nothing on a machine not enrolled at a desk hub, under SMNS_INTERNAL,
# or for a payload naming no session — the gate lives here, not in the hook —
# and otherwise names the session (alias [short]), its project and machine,
# and where that project comes from: the launch directory (a `cd` changes
# nothing), the machine's own project for a directory no .smns claims, or the
# session's own `join`. The CLI is named by its absolute path. Only the facts
# are pinned here; the wording is the evals' to settle.
# Hermetic: HOME and SMINOS_HOME are temporary; the enrollment is a file
# written by hand; nothing reaches a network.
# run-sminos-tests.sh runs this file beside its own cases.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
SCRIPTS="${SMINOS_SCRIPTS:-$PLUGIN_ROOT/skills/sminos/scripts}"
SMINOS="$SCRIPTS/sminos"

FAILURES=0
PASSES=0
T="$(mktemp -d /tmp/smg.XXXXXX)"
T="$(cd "$T" && pwd -P)"
PIDS=()
cleanup() {
  for pid in ${PIDS[@]+"${PIDS[@]}"}; do kill "$pid" 2>/dev/null || true; done
  for pid in ${PIDS[@]+"${PIDS[@]}"}; do wait "$pid" 2>/dev/null || true; done
  rm -rf "$T"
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
gitq() { git -c user.name=t -c user.email=t@t -c init.defaultBranch=main "$@"; }

unset CLAUDE_CODE_SESSION_ID CLAUDE_PID SMNS_INTERNAL DAEMON_HOME AGORA_HOME CLAUDE_PLUGIN_ROOT CLAUDE_PROJECT_DIR
export HOME="$T/home" SMINOS_HOME="$T/s" DAEMON_HOST=alpha DAEMON_BOOT_ID=boot-current SMINOS_DERIVE_EVERY=0
mkdir -p "$HOME/.claude/sessions" "$SMINOS_HOME"

payload() { # session cwd [transcript] — a SessionStart payload
  printf '{"session_id":"%s","cwd":"%s","transcript_path":"%s","hook_event_name":"SessionStart","source":"startup"}' \
    "$1" "$2" "${3:-}"
}
guide() { # payload — what `sminos guide` prints, with its exit code in RC
  set +e; OUT="$(printf '%s' "$1" | "$SMINOS" guide 2>"$T/err")"; RC=$?; set -e
}
transcript() { # session cwd... — a transcript whose rows ran in each cwd in turn (the first: where it launched)
  local sid=$1; shift
  TX="$HOME/.claude/projects/p-$sid/$sid.jsonl"
  mkdir -p "$(dirname "$TX")"
  : > "$TX"
  local n=0
  for d in "$@"; do
    n=$((n + 1))
    printf '{"type":"user","uuid":"%s-u%d","isSidechain":false,"sessionId":"%s","cwd":"%s","message":{"role":"user","content":"step %d"}}\n' \
      "${sid:0:8}" "$n" "$sid" "$d" "$n" >> "$TX"
  done
}
record() { # name session cwd [entrypoint] — an engine record (a running process: this shell)
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"user","kind":"interactive","status":"idle","cwd":"%s","entrypoint":"%s"}\n' \
    "$$" "$2" "$1" "$3" "${4:-cli}" > "$HOME/.claude/sessions/$1.json"
}
write_smns() { # dir name — a hub .smns naming only the org
  python3 -c 'import json, sys, uuid
print(json.dumps({"project": str(uuid.uuid4()), "name": sys.argv[1], "remote": "", "hub": {"org": "org-1"}}))' "$2" > "$1/.smns"
}

STRAY="$T/scratch"
mkdir -p "$STRAY"
S1=1a000001-0000-4000-8000-000000000001
transcript "$S1" "$STRAY"
record new-7e "$S1" "$STRAY"

echo "a machine not enrolled at a desk hub gets nothing:"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_equals "$OUT|$RC" "|0" "no enrollment: nothing printed, exit 0"

# A stray hub.json enrolls nothing.
mkdir -p "$SMINOS_HOME/daemon"
printf '{"hub":"http://127.0.0.1:9","org":"org-1","machine":"alpha"}\n' > "$SMINOS_HOME/daemon/hub.json"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_equals "$OUT|$RC" "|0" "a stray hub.json is no enrollment: nothing printed, exit 0"
rm "$SMINOS_HOME/daemon/hub.json"

# The enrollment, as the endpoint's first welcome leaves it (identity.json).
# shellcheck source=rl10-machines.sh
source "$SCRIPT_DIR/rl10-machines.sh"
rl10_cut_over

echo "a stray: the machine's own project, said as such:"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_equals "$RC" "0" "exit 0"
first="$(head -1 <<<"$OUT")"
assert_contains "$first" "new-7e [1a000001]" "the first line names the session: alias [short]"
assert_contains "$first" "project alpha" "the first line names its project: the machine's own"
assert_contains "$first" "machine alpha" "and its machine"
assert_contains "$OUT" "$STRAY" "it names the launch directory"
assert_contains "$OUT" "no .smns" "and why the machine's project holds it: no .smns claims the directory"
assert_equals "$(grep -cF "$SCRIPTS/sminos" <<<"$OUT")" "0" "no path is named: the plugin's bin/ puts sminos on PATH"
named="$(grep -A1 -F "run sminos in Bash:" <<<"$OUT")"
assert_equals "$named" "${named%%$'\n'*}
  sminos list            peer sessions in your project; --here sessions on this machine, --org every connected host and project" \
  "the frame line says to run sminos, and the verb lines name it so"
assert_contains "$OUT" "  sminos say - <<'EOF'   the text on stdin, as written" "it names the stdin form for text a shell would change"
assert_contains "$OUT" "  sminos list --subagents   your subagents (--done N: finished ones, resumed by SendMessage to the agentId); these two replace ListAgents: use them instead" \
  "it names the subagent view, and says the two replace ListAgents"
for verb in "list" "--here" "--org" "list --subagents" "--done N" "replace ListAgents" "who <commit|PR>" 'say "..."' "wakes no one" "@<short>" "@<project>/<alias>" \
    "say --org|--project P|--machine M|--here" "join <project>"; do
  assert_contains "$OUT" "$verb" "it names $verb"
done
assert_equals "$(cat "$T/err")" "" "nothing on stderr"
assert_contains "$first" "You are a thread: a member still when this process ends" "it is told it is a thread"
assert_contains "$OUT" "a bare @alias reaches your project and the channels you are in" \
  "a bare tag is said to reach the project and the channels the session is in (CH2's M10)"
assert_not_contains "$OUT" "reaches only your project" "never that a bare tag reaches only the project"
assert_contains "$OUT" '  sminos say --in <channel> "@<alias> ..."   said in a channel, as is "@<channel>/<alias> ..."' \
  "it names the two ways to speak in a channel, each a whole command with one tag"
assert_not_contains "$OUT" '@<alias>|' "no quoted body offers alternatives a copy would keep as an invalid tag"
assert_contains "$OUT" "there @all reaches its live members, and untagged prompts no one" \
  "the alternatives to one tag are told outside the quotes"
assert_contains "$OUT" '`sminos channel create <name>`, then `sminos channel add <name> <thread>...`, each thread as <project>/<alias> or its short' \
  "and how one is made, each command whole"
assert_not_contains "$OUT" "Your thread is in the channel" "a thread in no channel is given no channel line"
# A session MAWS launched (lane B: its record's origin) is a member and no thread: it is not told it is one.
REC="$SMINOS_HOME/session-records/$S1.json"
if [ -e "$REC" ]; then cp "$REC" "$T/rec.kept"; fi
python3 - "$REC" <<'PY'
import json, os, sys
path = sys.argv[1]
rec = json.load(open(path)) if os.path.exists(path) else {"owners": ["@machine"], "source": "launch"}
rec["origin"] = {"kind": "maws"}
os.makedirs(os.path.dirname(path), exist_ok=True)
json.dump(rec, open(path, "w"))
PY
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_contains "$(head -1 <<<"$OUT")" "new-7e [1a000001]" "a lane B session is still guided"
assert_not_contains "$OUT" "You are a thread" "and is not told it is a thread"
assert_contains "$OUT" '  sminos say --in <channel> "@<alias> ..."' "it may still say into a channel, as one not in it"
assert_not_contains "$OUT" "channel create" "and is not offered to make one, which needs a thread (H10)"
assert_not_contains "$OUT" "channel add" "nor to place threads in one"
if [ -e "$T/rec.kept" ]; then mv "$T/rec.kept" "$REC"; else rm "$REC"; fi

echo "where the sminos mod runs (its mark on the payload), the agent tools first and the CLI for the rest:"
guide "$(payload "$S1" "$STRAY" "$TX")"
CLI_OUT="$OUT"
marked() { # session cwd transcript mark — the payload with the mod's mark set to `mark` (JSON)
  python3 -c 'import json, sys; p = json.loads(sys.argv[1]); p["sminos_tools"] = json.loads(sys.argv[2]); print(json.dumps(p))' \
    "$(payload "$1" "$2" "$3")" "$4"
}
for mark in false '"yes"' 1; do
  guide "$(marked "$S1" "$STRAY" "$TX" "$mark")"
  assert_equals "$OUT" "$CLI_OUT" "a mark of $mark is none: the CLI's guide"
done
CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1 guide "$(payload "$S1" "$STRAY" "$TX")"
assert_equals "$OUT" "$CLI_OUT" "the environment's flag tells nothing (the engine loads the mod without it)"
guide "$(marked "$S1" "$STRAY" "$TX" true)"
assert_equals "$(head -1 <<<"$OUT")" "$(head -1 <<<"$CLI_OUT")" "the same first line: who it is, where"
for tool in "  ListSessions   " "  SendMessage    to \"@<address>\"" "  Agent          subagent_type \"sminos:thread\"" \
    "  TaskStop       task_id \"@<thread>\"" "in place of ListAgents" "\"@log\" a note" "\"@org\"" \
    "For the rest, run sminos in Bash" "sminos who <commit|PR>" "sminos channel create <name>"; do
  assert_contains "$OUT" "$tool" "it names $tool"
done
tools_at="$(grep -n "ListSessions   " <<<"$OUT" | cut -d: -f1)"
rest_at="$(grep -n "For the rest" <<<"$OUT" | cut -d: -f1)"
assert_equals "$([ "$tools_at" -lt "$rest_at" ] && echo first)" "first" "the tools come before the CLI"
assert_not_contains "$OUT" "run sminos in Bash:" "no CLI list of verbs to find and tell sessions"
assert_not_contains "$OUT" "say - <<'EOF'" "no shell quoting for a message: SendMessage takes the text as it is"
assert_contains "$OUT" "join <project>" "join stays the CLI's"

echo "the human's task board's line, only where the task plugin is installed for the session:"
# The engine's registry of installed plugins is what says so: a hook's PATH is not the session's Bash PATH.
REG="$HOME/.claude/plugins/installed_plugins.json"
installed() { # scope [projectPath] [key] — the registry, holding the task plugin installed at that scope
  mkdir -p "$(dirname "$REG")"
  python3 -c 'import json, sys
scope, where, key = sys.argv[2], sys.argv[3], sys.argv[4]
entry = {"scope": scope, "installPath": "/nowhere/task/0.4.0", "version": "0.4.0"}
if where:
    entry["projectPath"] = where
print(json.dumps({"version": 2, "plugins": {key: [entry], "sminos@doperpowers": [
    {"scope": "user", "installPath": "/nowhere/sminos", "version": "1.0.0"}]}}))' "$REG" "$1" "${2:-}" "${3:-task@doperpowers}" > "$REG"
}
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_not_contains "$OUT" "task assign-human" "no registry: no line naming a command the session may not have"
installed user
guide "$(payload "$S1" "$STRAY" "$TX")"
last="$(tail -1 <<<"$OUT")"
assert_contains "$last" "Your human partner has a task board on this machine: \`task assign-human\`" \
  "installed for the user: the guide's last line is the board's"
assert_contains "$last" "\`task list --human\` shows the board" "it tells the board's list from the tickets'"
assert_equals "$(grep -c "task board" <<<"$OUT")" "1" "once"
assert_equals "$(cat "$T/err")|$RC" "|0" "nothing on stderr, exit 0"
mkdir -p "$HOME/.claude"
printf '{"enabledPlugins":{"task@doperpowers":false}}\n' > "$HOME/.claude/settings.json"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_not_contains "$OUT" "task assign-human" "installed and disabled in the user's settings: no line"
rm "$HOME/.claude/settings.json"
installed project "$STRAY"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_contains "$OUT" "task assign-human" "installed for the project the session launched in: the line"
installed local "$T/elsewhere"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_not_contains "$OUT" "task assign-human" "installed for another project: no line"
installed user "" task@another-marketplace
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_not_contains "$OUT" "task assign-human" "another marketplace's task plugin: no line"
printf 'not json' > "$REG"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_not_contains "$OUT" "task assign-human" "a registry that cannot be read: no line"
assert_equals "$(cat "$T/err")|$RC" "|0" "and nothing on stderr, exit 0"
echo "  the settings, layered as the engine layers them (user, the project's, then its local):"
installed user
mkdir -p "$STRAY/.claude"
printf '{"enabledPlugins":{"task@doperpowers":false}}\n' > "$STRAY/.claude/settings.local.json"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_not_contains "$OUT" "task assign-human" "enabled for the user, disabled in the project's local settings: no line"
printf '{"enabledPlugins":{"task@doperpowers":false}}\n' > "$STRAY/.claude/settings.json"
printf '{"enabledPlugins":{"task@doperpowers":true}}\n' > "$STRAY/.claude/settings.local.json"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_contains "$OUT" "task assign-human" "disabled in the project's settings, enabled again in its local ones: the line"
rm "$STRAY/.claude/settings.local.json"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_not_contains "$OUT" "task assign-human" "disabled in the project's settings alone: no line"
rm -r "$STRAY/.claude"
echo "  the install's scope, by the engine's rule:"
installed managed
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_contains "$OUT" "task assign-human" "a managed install, with no projectPath: the line"
OUTER="$T/outer"
mkdir -p "$OUTER/sub" "$OUTER/inner"
gitq init -q "$OUTER"; gitq init -q "$OUTER/inner"
covered() { # projectPath launch — task_plugin_installed's answer for a project install there
  installed project "$1"
  python3 -B -c 'import sys
sys.path.insert(0, sys.argv[1])
import sminos
print(sminos.task_plugin_installed(sys.argv[2]))' "$SCRIPTS" "$2"
}
assert_equals "$(covered "$OUTER" "$OUTER/sub")" "True" "a project install covers a directory of its repository"
assert_equals "$(covered "$OUTER/sub" "$OUTER")" "True" "and one recorded deeper in the repository the session launched at the root of"
assert_equals "$(covered "$OUTER" "$OUTER/inner")" "False" "not a separate repository nested under its path"
assert_equals "$(covered "$OUTER/inner" "$OUTER")" "False" "nor, from the outer repository, one recorded in the nested one"
assert_equals "$(covered "$STRAY" "$T/elsewhere")" "False" "nor a directory outside it, with no repository"
echo "  a malformed entry:"
python3 -c 'import json, sys
print(json.dumps({"version": 2, "plugins": {"task@doperpowers": [
    {"scope": "project", "projectPath": "/no\u0000where", "installPath": "/nowhere/task"}]}}))' > "$REG"
guide "$(payload "$S1" "$STRAY" "$TX")"
assert_contains "$(head -1 <<<"$OUT")" "new-7e [1a000001]" "a projectPath holding a NUL: the guide still prints"
assert_not_contains "$OUT" "task assign-human" "without the board's line"
assert_equals "$(cat "$T/err")|$RC" "|0" "nothing on stderr, exit 0"
rm "$REG"
mkdir -p "$T/plugin-home"
REG="$T/plugin-home/installed_plugins.json" installed user
set +e; OUT="$(printf '%s' "$(payload "$S1" "$STRAY" "$TX")" | CLAUDE_CODE_PLUGIN_CACHE_DIR="$T/plugin-home" "$SMINOS" guide 2>"$T/err")"; set -e
assert_contains "$OUT" "task assign-human" "the registry is read from the engine's plugin home (CLAUDE_CODE_PLUGIN_CACHE_DIR)"
rm -r "$T/plugin-home"

echo "a session in a hub project, launched there, its shell since moved:"
REPO="$T/repo"
gitq init -q "$REPO"
write_smns "$REPO" teamproj
S2=2b000002-0000-4000-8000-000000000002
transcript "$S2" "$REPO" "$STRAY"
record fixer "$S2" "$STRAY"
guide "$(payload "$S2" "$STRAY" "$TX")"
first="$(head -1 <<<"$OUT")"
assert_contains "$first" "fixer [2b000002]" "it names the session"
assert_contains "$first" "project teamproj" "its project is its launch directory's, not where its shell is now"
assert_contains "$OUT" "$REPO" "the launch directory is named"
assert_contains "$OUT" "cd" "and that a cd does not change it"
assert_not_contains "$OUT" "no .smns" "a project its .smns names is not said to be the machine's"

echo "a session that joined another project:"
transcript "$S1" "$STRAY"
(cd "$REPO" && "$SMINOS" list >/dev/null 2>&1)   # the project registered here, as any verb run in it does
(cd "$STRAY" && CLAUDE_CODE_SESSION_ID=$S1 "$SMINOS" join teamproj >/dev/null 2>&1)
guide "$(payload "$S1" "$STRAY" "$TX")"
first="$(head -1 <<<"$OUT")"
assert_contains "$first" "project teamproj" "the joined project is the session's"
assert_contains "$OUT" "join --cwd" "and the way back is named"
assert_contains "$OUT" "is in alpha;" "with the launch directory's own project"

echo "before the transcript exists the payload's directory stands in:"
S3=3c000003-0000-4000-8000-000000000003
record fresh "$S3" "$REPO"
guide "$(payload "$S3" "$REPO" "$T/none.jsonl")"
first="$(head -1 <<<"$OUT")"
assert_contains "$first" "fresh [3c000003]" "a session with no transcript yet is named"
assert_contains "$first" "project teamproj" "in the payload directory's project"

echo "only a session that is a member on sight, as the record hook decides it:"
S5=5e000005-0000-4000-8000-000000000005
record headless "$S5" "$REPO" sdk-cli
guide "$(payload "$S5" "$REPO" "$T/none.jsonl")"
assert_equals "$OUT|$RC" "|0" "a headless or SDK run (claude -p) gets nothing"
S6=6f000006-0000-4000-8000-000000000006
guide "$(payload "$S6" "$REPO" "$T/none.jsonl")"
assert_equals "$OUT|$RC" "|0" "a session the engine has not recorded gets nothing"
S7=7a000007-0000-4000-8000-000000000007
( sleep 0.5; record late "$S7" "$REPO" ) &
guide "$(payload "$S7" "$REPO" "$T/none.jsonl")"
wait
assert_contains "$(head -1 <<<"$OUT")" "late [7a000007]" "a record the engine writes a moment after the hook starts is waited for"

echo "a seat: no join line (a seat stays where it was spawned):"
S4=4d000004-0000-4000-8000-000000000004
record helper "$S4" "$REPO"
transcript "$S4" "$REPO"
(cd "$REPO" && "$SMINOS" seat add teamproj helper --session "$S4" >/dev/null 2>&1)
guide "$(payload "$S4" "$REPO" "$TX")"
assert_contains "$(head -1 <<<"$OUT")" "helper [4d000004]" "the seat is told who it is"
assert_not_contains "$OUT" "join <project>" "and not offered a join"
assert_contains "$OUT" 'say "@<short> ..."' "the rest stands"
assert_not_contains "$OUT" 'charge "<line>"' "and no session is taught to write its in-charge line: it is derived"

echo "after a compaction or a resume: the roster of the peers it exchanged messages with, from the logs:"
emit() { # project-dir writer kind fields-json minutes-ago — one log event, as sminos appends it, at a given age
  python3 - "$SCRIPTS" "$@" <<'PY'
import json, sys, time
sys.path.insert(0, sys.argv[1])
import sminos
p = sminos.resolve_project(sys.argv[2])
ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 60 * float(sys.argv[6])))
sminos.log_append_batch(p, sys.argv[3], [dict(json.loads(sys.argv[5]), kind=sys.argv[4], ts=ts)])  # a field may be `project`
PY
}
member() { # project-dir session alias machine minutes-ago — a member's joined, as its own writer wrote it
  emit "$1" "$4/$2" joined "{\"session\":\"$2\",\"alias\":\"$3\",\"name_source\":\"user\",\"machine\":\"$4\",\"cwd\":\"$REPO\"}" "$5"
}
say() { # project-dir writer to-json from minutes-ago [extra-json] — a say event
  emit "$1" "$2" say "{\"from\":\"$4\",\"to\":$3,\"text\":\"hi\"${6:+,$6}}" "$5"
}
OTHER="$T/other"
gitq init -q "$OTHER"
write_smns "$OTHER" otherproj
OTHER_ID="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["project"])' "$OTHER/.smns")"
ME=e0000e00-0000-4000-8000-0000000000e0
A=e1000e01-0000-4000-8000-0000000000e1   # here, running; its message to me is unanswered
B=e2000e02-0000-4000-8000-0000000000e2   # another machine's, busy, with an in-charge line; I answered it
C=e3000e03-0000-4000-8000-0000000000e3   # in another project, written through the copy my log keeps
D=e4000e04-0000-4000-8000-0000000000e4   # its session ended
E=e5000e05-0000-4000-8000-0000000000e5   # handed off to E2
E2=e6000e06-0000-4000-8000-0000000000e6
F=e7000e07-0000-4000-8000-0000000000e7   # spoke only untagged, and @all
record me "$ME" "$REPO"
record peer-a "$A" "$REPO"
transcript "$ME" "$REPO"
ME_TX="$TX"
member "$REPO" "$ME" me alpha 120
member "$REPO" "$A" peer-a alpha 120
member "$REPO" "$B" peer-b beta 120
emit "$REPO" "beta/$B" state "{\"session\":\"$B\",\"state\":\"busy\"}" 1
emit "$REPO" "beta/$B" in-charge "{\"session\":\"$B\",\"text\":\"the CI gate\",\"source\":\"set\"}" 100
member "$OTHER" "$C" peer-c beta 120
member "$REPO" "$D" peer-d alpha 120
emit "$REPO" "alpha/$D" retired "{\"session\":\"$D\",\"reason\":\"ended\"}" 25
member "$REPO" "$E" peer-e beta 120
emit "$REPO" "beta/$E" retired "{\"session\":\"$E\",\"reason\":\"continued\",\"to\":\"$E2\"}" 35
member "$REPO" "$E2" peer-e beta 34
member "$REPO" "$F" peer-f alpha 120
say "$REPO" "alpha/$A" "[{\"session\":\"$ME\",\"alias\":\"me\"}]" peer-a 5
say "$REPO" "alpha/$ME" "[{\"session\":\"$B\",\"alias\":\"peer-b\"}]" me 10
say "$REPO" "beta/$B" "[{\"session\":\"$ME\",\"alias\":\"me\"}]" peer-b 20
say "$REPO" "alpha/$ME" "[{\"session\":\"$C\",\"alias\":\"peer-c\",\"project\":\"$OTHER_ID\"}]" me 15 "\"copy\":\"$OTHER_ID:alpha/$ME:1\""
say "$REPO" "alpha/$D" "[{\"session\":\"$ME\",\"alias\":\"me\"}]" peer-d 30
say "$REPO" "alpha/$ME" "[{\"session\":\"$E\",\"alias\":\"peer-e\"}]" me 40
say "$REPO" "alpha/$F" '"*"' peer-f 2
say "$REPO" "alpha/$F" "[{\"session\":\"$ME\",\"alias\":\"me\"}]" peer-f 3 '"wake":true'
say "$REPO" "alpha/$A" "[{\"session\":\"$B\",\"alias\":\"peer-b\"}]" peer-a 1
compact="$(payload "$ME" "$REPO" "$ME_TX" | sed 's/"startup"/"compact"/')"
guide "$compact"
roster="$(sed -n '/who you exchanged sminos messages with/,$p' <<<"$OUT")"
assert_contains "$roster" "as the logs hold them now" "a compaction's guidance ends with the roster"
assert_equals "$(tail -n +2 <<<"$roster" | grep -o 'peer-[a-f] \[' | tr -d ' [' | tr '\n' ' ')" \
  "peer-a peer-b peer-c peer-d peer-e " "the peers it exchanged messages with, newest exchange first, and no one else"
line() { grep -F "$1 [" <<<"$roster"; }
assert_contains "$(line peer-a)" "@peer-a " "a peer in its project is reached by its alias"
assert_contains "$(line peer-a)" "it wrote you" "the last exchange's direction"
assert_contains "$(line peer-a)" "unanswered" "a message to the session it has not answered"
assert_contains "$(line peer-b)" "teamproj on beta, busy" "another machine's peer, with its project, machine and state"
assert_contains "$(line peer-b)" 'works on: "the CI gate"' "and its in-charge line"
assert_contains "$(line peer-b)" "you wrote it" "the session's own reply is the last exchange"
assert_not_contains "$(line peer-b)" "unanswered" "an answered message is not called unanswered"
assert_contains "$(line peer-c)" "@otherproj/peer-c " "a peer in another project is tagged with its project"
assert_contains "$(line peer-d)" "its session ended, no tag reaches it" "a peer whose session ended is named so"
assert_contains "$(line peer-e)" "[${E2:0:8}]" "a handed-off peer is the session it continues in"
resumed="$(payload "$ME" "$REPO" "$ME_TX" | sed 's/"startup"/"resume"/')"
guide "$resumed"
assert_contains "$OUT" "who you exchanged sminos messages with" "a resume reads the roster too"
for src in startup clear fork; do
  guide "$(payload "$ME" "$REPO" "$ME_TX" | sed "s/\"startup\"/\"$src\"/")"
  assert_not_contains "$OUT" "who you exchanged sminos messages with" "$src: no roster"
done
guide "$(payload "$A" "$REPO" "$T/none.jsonl" | sed 's/"startup"/"compact"/')"
assert_contains "$(sed -n '/who you exchanged/,$p' <<<"$OUT")" "peer-b [" "each session's own roster"

echo "the roster across projects, moves, hand-offs, a shared alias and a project name with a space:"
REPO_ID="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["project"])' "$REPO/.smns")"
ME2=f0000f00-0000-4000-8000-0000000000f0   # launched in teamproj, since joined otherproj
G=f1000f01-0000-4000-8000-0000000000f1    # in otherproj; wrote me2 while me2 was in teamproj
record me2 "$ME2" "$REPO"
transcript "$ME2" "$REPO"
ME2_TX="$TX"
member "$REPO" "$ME2" me2 alpha 60
member "$OTHER" "$G" peer-g beta 60
# The delivering event in teamproj's log (its writer's first there: seq 1), and its copy in otherproj's.
say "$REPO" "beta/$G" "[{\"session\":\"$ME2\",\"alias\":\"me2\"}]" peer-g 8 "\"from_project\":\"$OTHER_ID\""
say "$OTHER" "beta/$G" "[{\"session\":\"$ME2\",\"alias\":\"me2\",\"project\":\"$REPO_ID\"}]" peer-g 8 \
  "\"copy\":\"$REPO_ID:beta/$G:1\""
(cd "$REPO" && CLAUDE_CODE_SESSION_ID=$ME2 "$SMINOS" join otherproj >/dev/null 2>&1)
guide "$(payload "$ME2" "$REPO" "$ME2_TX" | sed 's/"startup"/"compact"/')"
roster="$(sed -n '/who you exchanged sminos messages with/,$p' <<<"$OUT")"
assert_contains "$(head -1 <<<"$OUT")" "project otherproj" "me2 is in otherproj by its join, so that log is read first"
assert_contains "$(line peer-g)" "it wrote you" "a message from another project is the peer's, its copy read first"
assert_contains "$(line peer-g)" "unanswered" "and is unanswered"
M=f2000f02-0000-4000-8000-0000000000f2    # moved from teamproj to otherproj
J=f3000f03-0000-4000-8000-0000000000f3    # handed off to J2; both exchanged with me
J2=f4000f04-0000-4000-8000-0000000000f4
W=f5000f05-0000-4000-8000-0000000000f5    # shares its alias with W2, joined here too
W2=f6000f06-0000-4000-8000-0000000000f6
Q=f7000f07-0000-4000-8000-0000000000f7    # in a project whose name has a space
member "$REPO" "$M" peer-m beta 60
say "$REPO" "alpha/$ME" "[{\"session\":\"$M\",\"alias\":\"peer-m\"}]" me 6
emit "$REPO" "beta/$M" retired "{\"session\":\"$M\",\"reason\":\"moved\",\"project\":\"$OTHER_ID\"}" 5
member "$OTHER" "$M" peer-m beta 5
member "$REPO" "$J" peer-j beta 60
say "$REPO" "beta/$J" "[{\"session\":\"$ME\",\"alias\":\"me\"}]" peer-j 9
emit "$REPO" "beta/$J" retired "{\"session\":\"$J\",\"reason\":\"continued\",\"to\":\"$J2\"}" 8
member "$REPO" "$J2" peer-j beta 8
say "$REPO" "alpha/$ME" "[{\"session\":\"$J2\",\"alias\":\"peer-j\"}]" me 7
member "$REPO" "$W" twin alpha 60
member "$REPO" "$W2" twin beta 60
say "$REPO" "alpha/$W" "[{\"session\":\"$ME\",\"alias\":\"me\"}]" twin 3
SPACED="$T/spaced"
gitq init -q "$SPACED"
write_smns "$SPACED" "team proj"
SPACED_ID="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["project"])' "$SPACED/.smns")"
member "$SPACED" "$Q" peer-q beta 60
say "$SPACED" "alpha/$ME" "[{\"session\":\"$Q\",\"alias\":\"peer-q\"}]" me 2 "\"from_project\":\"$REPO_ID\""
say "$REPO" "alpha/$ME" "[{\"session\":\"$Q\",\"alias\":\"peer-q\",\"project\":\"$SPACED_ID\"}]" me 2 \
  "\"copy\":\"$SPACED_ID:alpha/$ME:1\""
guide "$compact"
roster="$(sed -n '/who you exchanged sminos messages with/,$p' <<<"$OUT")"
assert_contains "$(line peer-m)" "otherproj on beta" "a peer that moved is named in the project it moved to"
assert_contains "$(line peer-m)" "@otherproj/peer-m " "and tagged with that project"
assert_equals "$(grep -c 'peer-j \[' <<<"$roster")" "1" "two sessions of one peer, both exchanged with: one row"
assert_contains "$(line peer-j)" "[${J2:0:8}]" "the session it continues in"
assert_contains "$(line peer-j)" "@peer-j " "an alias no other joined member holds takes no #short"
assert_contains "$(line twin)" "@twin#${W:0:8} " "an alias another joined member holds takes #short"
tag="$(python3 -c 'import sys; print(sys.argv[1].strip().split("  ")[0])' "$(line peer-q)")"
assert_equals "$tag" '@"team proj/peer-q"' "a project name with a space is quoted"
assert_equals "$(python3 - "$SCRIPTS" "$tag" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sminos
print(" ".join("%s|%s|%s" % (t["project"], t["name"], t["short"]) for t in sminos.leading_tags(sys.argv[2])))
PY
)" "team proj|peer-q|" "and the tag parses back to its project and name"
ME3=f8000f08-0000-4000-8000-0000000000f8   # continues OLD3 (a hand-off only teamproj's log holds), since joined otherproj
OLD3=f9000f09-0000-4000-8000-0000000000f9
P=fa000f0a-0000-4000-8000-0000000000fa     # in otherproj; OLD3 wrote it from teamproj
record me3 "$ME3" "$REPO"
transcript "$ME3" "$REPO"
ME3_TX="$TX"
member "$REPO" "$OLD3" me3 alpha 60
member "$OTHER" "$P" peer-p beta 60
# OLD3's message into otherproj (its writer's first event there: seq 1), and its copy in teamproj's log.
say "$OTHER" "alpha/$OLD3" "[{\"session\":\"$P\",\"alias\":\"peer-p\"}]" me3 30 "\"from_project\":\"$REPO_ID\""
say "$REPO" "alpha/$OLD3" "[{\"session\":\"$P\",\"alias\":\"peer-p\",\"project\":\"$OTHER_ID\"}]" me3 30 \
  "\"copy\":\"$OTHER_ID:alpha/$OLD3:1\""
emit "$REPO" "alpha/$OLD3" retired "{\"session\":\"$OLD3\",\"reason\":\"continued\",\"to\":\"$ME3\"}" 20
member "$REPO" "$ME3" me3 alpha 20
(cd "$REPO" && CLAUDE_CODE_SESSION_ID=$ME3 "$SMINOS" join otherproj >/dev/null 2>&1)
guide "$(payload "$ME3" "$REPO" "$ME3_TX" | sed 's/"startup"/"compact"/')"
roster="$(sed -n '/who you exchanged sminos messages with/,$p' <<<"$OUT")"
assert_contains "$(head -1 <<<"$OUT")" "project otherproj" "me3 is in otherproj by its join, whose log does not hold its hand-off"
assert_contains "$(line peer-p)" "you wrote it" "a message the session it continues sent there counts, read off the copy at home"

echo "the roster through a channel: peers met only by say --in (CH2's M9):"
# Each session a process of its own (a `sleep`), so that the daemon's tick makes it a thread of its own; a channel
# verb's capability as a welcome that listed `channels` keeps it; `claude` a stub, so that no push reaches an engine.
mkdir -p "$T/bin"
printf '#!/bin/sh\ncase "$1" in agents) echo "[]" ;; esac\nexit 0\n' > "$T/bin/claude"
chmod +x "$T/bin/claude"
export PATH="$T/bin:$PATH"
own_record() { # name session cwd — an engine record for a running interactive session, its process of its own
  sleep 600 &
  PIDS+=("$!")
  printf '{"pid":%s,"sessionId":"%s","name":"%s","nameSource":"user","kind":"interactive","status":"idle","cwd":"%s"}\n' \
    "$!" "$2" "$1" "$3" > "$HOME/.claude/sessions/$1.json"
}
python3 - "$SCRIPTS" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sminos_audience
sminos_audience.keep_capabilities(["channels"])
PY
U=c0000c00-0000-4000-8000-0000000000c0    # in teamproj; creates the channel
V=c1000c01-0000-4000-8000-0000000000c1    # in otherproj; placed in the channel by U
X=c2000c02-0000-4000-8000-0000000000c2    # in otherproj; in no channel, says into it once
Y=c3000c03-0000-4000-8000-0000000000c3    # in otherproj; placed in the channel, written there once, then ended
for s in "chan-u $U $REPO" "chan-v $V $OTHER" "chan-x $X $OTHER" "chan-y $Y $OTHER"; do
  # shellcheck disable=SC2086
  set -- $s
  own_record "$1" "$2" "$3"
  transcript "$2" "$3"
done
tx_of() { printf '%s' "$HOME/.claude/projects/p-$1/$1.jsonl"; }
"$SMINOS" daemon tick >/dev/null 2>&1 || true
as_session() { # session dir command... — OUT and RC of the command as that session runs it there
  local sid=$1 d=$2; shift 2
  set +e; OUT="$(cd "$d" && CLAUDE_CODE_SESSION_ID="$sid" "$SMINOS" "$@" 2>&1)"; RC=$?; set -e
}
as_session "$U" "$REPO" channel create guide-desk
assert_equals "$RC" "0" "a thread creates a channel"
as_session "$U" "$REPO" channel add guide-desk otherproj/chan-v otherproj/chan-y
assert_equals "$RC" "0" "and places two threads of another project in it"
as_session "$U" "$REPO" say --in guide-desk "@chan-v hello through the channel"
assert_equals "$RC" "0" "a member says into the channel"
as_session "$V" "$OTHER" say --in guide-desk "@chan-u hello back"
assert_equals "$RC" "0" "and the other answers there"
as_session "$X" "$OTHER" say --in guide-desk "@chan-u from outside"
assert_equals "$RC" "0" "a thread in no channel says into it"
as_session "$U" "$REPO" say --in guide-desk "@chan-y for the one that will end"
assert_equals "$RC" "0" "and the member writes a third"
assert_equals "$(python3 - "$SCRIPTS" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sminos
[c] = [c for c in sminos.known_channels() if c.name == "guide-desk"]
print(sum(1 for e in sminos.log_read(c) if e["kind"] == "say" and "from_project" not in e),
      sum(1 for e in sminos.log_read(c) if e["kind"] == "say" and "from_project" in e))
PY
)" "3 1" "three members' messages in the channel's log, and the outsider's with its project"
roster_of() { # session dir — the roster its compaction's guidance ends with
  guide "$(payload "$1" "$2" "$(tx_of "$1")" | sed 's/"startup"/"compact"/')"
  roster="$(sed -n '/who you exchanged sminos messages with/,$p' <<<"$OUT")"
}
tag_of() { { line "$1" || true; } | python3 -c 'import sys; print(sys.stdin.read().strip().split("  ")[0])'; }
roster_of "$U" "$REPO"
assert_contains "$OUT" "Your thread is in the channel guide-desk, with sessions of other projects" \
  "a thread in a channel is told its name (CH2's M10)"
assert_contains "$OUT" "A message from a member there ends with a reply line whose tag keeps your answer in that channel" \
  "and that a member's frame's reply line keeps an answer there"
assert_contains "$OUT" "one from a session not in it, marked (not in <channel>) after its sender, ends with a reply line to that session's own project: run each as given" \
  "and that an outsider's reply line goes to its own project (CH2's final reading, H10)"
assert_contains "$(line chan-v)" "@otherproj/chan-v " "a peer met only in a channel is listed, tagged in its own project"
assert_contains "$(line chan-v)" "otherproj on alpha" "with where it is"
assert_contains "$(line chan-v)" "it wrote you" "and the exchange's last direction"
assert_contains "$(line chan-x)" "@otherproj/chan-x " "a thread outside the channel that said into it, for the member, by the channel's log"
assert_contains "$(line chan-x)" "unanswered" "its message unanswered"
assert_not_contains "$roster" "guide-desk" "never a tag qualified by the channel"
U_TO_V="$(tag_of chan-v)"
U_TO_X="$(tag_of chan-x)"
roster_of "$V" "$OTHER"
assert_contains "$(line chan-u)" "@teamproj/chan-u " "and each for the other"
assert_contains "$(line chan-u)" "you wrote it" "its own reply the last exchange"
V_TO_U="$(tag_of chan-u)"
roster_of "$X" "$OTHER"
assert_contains "$(line chan-u)" "@teamproj/chan-u " "the outsider lists the member it wrote, by its copy"
assert_contains "$(line chan-u)" "you wrote it" "never answered"
X_TO_U="$(tag_of chan-u)"
# A peer of the reader's own project that holds a channel member's alias: a bare @chan-v from the reader, in a
# channel, is looked up in the channel's roster too (CH2's M1), so its tag names its project.
W=c4000c04-0000-4000-8000-0000000000c4
own_record chan-v "$W" "$REPO"
transcript "$W" "$REPO"
"$SMINOS" daemon tick >/dev/null 2>&1 || true
as_session "$W" "$REPO" say "@chan-u from your own project"
assert_equals "$RC" "0" "a peer of the reader's project, in no channel, writes it"
roster_of "$U" "$REPO"
w_line="$(grep -F "chan-v [${W:0:8}]" <<<"$roster" || true)"
U_TO_W="$(python3 -c 'import sys; print(sys.argv[1].strip().split("  ")[0])' "$w_line")"
assert_equals "$U_TO_W" "@teamproj/chan-v" "for a reader in a channel, a peer of its own project is tagged with its project"
set +e; OUT="$(cd "$OTHER" && "$SMINOS" retire otherproj/chan-y 2>&1)"; RC=$?; set -e
assert_equals "$RC" "0" "a peer's thread ends"
as_session "$U" "$REPO" channel remove guide-desk
assert_equals "$RC" "0" "the reader leaves the channel"
roster_of "$U" "$REPO"
assert_contains "$(line chan-y)" "chan-y [${Y:0:8}]" "a peer met only in a channel that has since ended is listed by its name"
assert_contains "$(line chan-y)" "its session ended, no tag reaches it" "as ended"
assert_contains "$(line chan-v)" "$U_TO_V " "a channel it has left is still read: the peer, by the tag of its own project"
assert_contains "$(line chan-x)" "$U_TO_X " "and the outsider"
reaches() { # session dir tag peer-session text — the tag, run by the session as written, records a message to the peer
  as_session "$1" "$2" say "$3 $5"
  assert_equals "$RC" "0" "$3 run as written is taken"
  assert_equals "$(python3 - "$SMINOS_HOME/projects" "$4" "$5" <<'PY'
import glob, json, os, sys
print(sum(1 for path in glob.glob(os.path.join(sys.argv[1], "*", "log", "*.jsonl")) for line in open(path)
          for e in [json.loads(line)] if e.get("kind") == "say" and e.get("text", "").endswith(sys.argv[3])
          and "copy" not in e and any(isinstance(r, dict) and r.get("session") == sys.argv[2] for r in e.get("to") or [])))
PY
)" "1" "and reaches the peer it names ($3)"
}
reaches "$U" "$REPO" "$U_TO_V" "$V" "ping one"
reaches "$U" "$REPO" "$U_TO_X" "$X" "ping two"
reaches "$V" "$OTHER" "$V_TO_U" "$U" "ping three"
reaches "$X" "$OTHER" "$X_TO_U" "$U" "ping four"
as_session "$U" "$REPO" channel add guide-desk
assert_equals "$RC" "0" "the reader back in the channel, beside a member that holds the same alias"
reaches "$U" "$REPO" "$U_TO_W" "$W" "ping five"
roster_of "$U" "$REPO"
assert_equals "$(grep -c "chan-v \[${V:0:8}\]" <<<"$roster")" "1" "a peer met in a project and in a channel is one row"
assert_contains "$(grep -F "chan-v [${V:0:8}]" <<<"$roster")" "it wrote you" "its last exchange the newest, whichever log holds it"

echo "the roster of a session in no channel is the merge base's, byte for byte (B11):"
MERGE_BASE=61b27ebee04ab1e3c61c7e966eec656cfc851451   # `git merge-base origin/main HEAD` when M9 was built
TOP="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel)"
if ! git -C "$TOP" cat-file -e "$MERGE_BASE^{commit}" 2>/dev/null && ! git -C "$TOP" fetch -q --depth=1 origin "$MERGE_BASE"; then
  fail "the merge base ${MERGE_BASE:0:8} cannot be had from this clone or from origin"
else
  mkdir -p "$T/base"
  git -C "$TOP" archive "$MERGE_BASE" sminos | tar -x -C "$T/base"
  rosters() { # launcher — each listed session's compaction roster, an age ("35m ago") left out
    local s
    for s in "$ME $REPO $ME_TX" "$ME2 $REPO $ME2_TX" "$ME3 $REPO $ME3_TX" "$A $REPO $T/none.jsonl"; do
      # shellcheck disable=SC2086
      set -- $s
      payload "$1" "$2" "$3" | sed 's/"startup"/"compact"/' | "$LAUNCHER" guide 2>&1 |
        sed -n '/who you exchanged sminos messages with/,$p' | sed -E 's/, [0-9]+[mhd] ago/, _ ago/'
      echo "--"
    done
  }
  LAUNCHER="$SMINOS"
  ours="$(rosters)"
  LAUNCHER="$T/base/sminos/skills/sminos/scripts/sminos"
  # The base's label was `in charge:`; sminos 1.77.0 renamed it `works on:` (the owner's ruling that peers are equals).
  base="$(rosters | sed 's/, in charge: "/, works on: "/')"
  assert_contains "$ours" "peer-a [" "the rosters compared are not empty"
  assert_equals "$ours" "$base" "on a machine that knows a channel, each roster of a session in none is the merge base's"
fi

echo "a fork is told the guidance above it was its parent's:"
S10=0a00000a-0000-4000-8000-00000000000a
record forked "$S10" "$REPO"
guide "$(payload "$S10" "$REPO" "$T/none.jsonl" | sed 's/"startup"/"fork"/')"
assert_contains "$(head -1 <<<"$OUT")" "forked [0a00000a]" "the fork is named"
assert_contains "$(head -1 <<<"$OUT")" "You are a fork" "and told it is one"
assert_contains "$(head -1 <<<"$OUT")" "a copy, with a session id and a name of your own" \
  "a copy with an identity of its own"
assert_contains "$(head -1 <<<"$OUT")" "Every sminos line above this one was written for the session you were copied from" \
  "whose sminos lines above were written for the session it was copied from"
assert_contains "$(head -1 <<<"$OUT")" "messages addressed to it are not for you; you are its peer." \
  "and whose messages are not for it: it is its origin's peer"
assert_not_contains "$(head -1 <<<"$OUT")" "the task you were forked for" \
  "and names no task it was forked for, which its context may not hold (M6's evaluation)"
guide "$(payload "$S10" "$REPO" "$T/none.jsonl")"
assert_not_contains "$OUT" "You are a fork" "a session that is no fork is not told so"

echo "a session that replaces another in the same engine (/branch, an in-session /resume):"
# The engine rewrites its record to the new session only after the SessionStart
# hooks return: while the hook runs, its own engine's record (CLAUDE_PID's)
# still names the session it left. An engine of its own, so no other record shares the pid.
sleep 60 &
ENGINE=$!
S11=1b00000b-0000-4000-8000-00000000000b
S12=2c00000c-0000-4000-8000-00000000000c
printf '{"pid":%s,"sessionId":"%s","name":"left-one","nameSource":"derived","kind":"interactive","status":"busy","cwd":"%s","entrypoint":"cli"}\n' \
  "$ENGINE" "$S11" "$REPO" > "$HOME/.claude/sessions/engine.json"
transcript "$S12" "$REPO"
branch="$(payload "$S12" "$REPO" "$TX" | sed 's/"startup"/"fork","session_title":"left-one (Branch)"/')"
set +e; OUT="$(printf '%s' "$branch" | CLAUDE_CODE_SESSION_ID=$S12 CLAUDE_PID=$ENGINE "$SMINOS" guide 2>"$T/err")"; set -e
first="$(head -1 <<<"$OUT")"
assert_contains "$first" "left-one (Branch) [2c00000c]" "the branch is named by its own id and the title the engine gives it"
assert_contains "$first" "project teamproj" "in its project"
assert_contains "$first" "You are a fork" "and told it is a fork"
resumed="$(payload "$S12" "$REPO" "$TX" | sed 's/"startup"/"resume"/')"
set +e; OUT="$(printf '%s' "$resumed" | CLAUDE_CODE_SESSION_ID=$S12 CLAUDE_PID=$ENGINE "$SMINOS" guide 2>"$T/err")"; set -e
assert_contains "$(head -1 <<<"$OUT")" "left-one [2c00000c]" "with no title, the engine's own name stands (it names the process)"
set +e; OUT="$(printf '%s' "$branch" | CLAUDE_CODE_SESSION_ID=$S11 CLAUDE_PID=$ENGINE "$SMINOS" guide 2>"$T/err")"; set -e
assert_equals "$OUT" "" "an environment written for another session (an outer engine's, inherited) stands for nothing"
printf '{"pid":%s,"sessionId":"%s","name":"left-one","kind":"sdk","status":"busy","cwd":"%s","entrypoint":"sdk-cli"}\n' \
  "$ENGINE" "$S11" "$REPO" > "$HOME/.claude/sessions/engine.json"
set +e; OUT="$(printf '%s' "$branch" | CLAUDE_CODE_SESSION_ID=$S12 CLAUDE_PID=$ENGINE "$SMINOS" guide 2>"$T/err")"; set -e
assert_equals "$OUT" "" "an engine that is no member on sight (claude -p) gets nothing"
kill "$ENGINE" 2>/dev/null; wait "$ENGINE" 2>/dev/null || true
set +e; OUT="$(printf '%s' "$branch" | CLAUDE_CODE_SESSION_ID=$S12 CLAUDE_PID=$ENGINE "$SMINOS" guide 2>"$T/err")"; set -e
assert_equals "$OUT" "" "an engine whose process has ended stands for nothing"
rm -f "$HOME/.claude/sessions/engine.json"

echo "nothing for an internal fork, or a payload naming no session:"
OUT="$(printf '%s' "$(payload "$S1" "$STRAY" "$TX")" | SMNS_INTERNAL=1 "$SMINOS" guide 2>&1)"
assert_equals "$OUT" "" "SMNS_INTERNAL: nothing"
guide '{"cwd":"/tmp","hook_event_name":"SessionStart"}'
assert_equals "$OUT|$RC" "|0" "no session_id: nothing, exit 0"
guide 'not json'
assert_equals "$OUT|$RC" "|0" "a payload that is not JSON: nothing, exit 0"
guide ''
assert_equals "$OUT|$RC" "|0" "no payload: nothing, exit 0"
guide "$(payload "not-a-session" "$STRAY")"
assert_equals "$OUT|$RC" "|0" "a session id that is no uuid: nothing, exit 0"

echo
echo "guide: $PASSES passed, $FAILURES failed"
[ "$FAILURES" -eq 0 ]
