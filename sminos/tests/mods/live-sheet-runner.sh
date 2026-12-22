#!/usr/bin/env bash
# The live sheet check's runner, for a line booked on the second Mac with a start time and an end time:
#
#   bash sminos/tests/mods/live-sheet-runner.sh <sha> <start-by HH:MM:SS> <stop-at HH:MM:SS> --case <name> [<the check's other arguments>]
#
# Times are UTC, each taken at its occurrence nearest now. From the checkout this file is in, it fetches origin and
# puts <sha> in a worktree of its own, then checks the environment in the form the check's sessions run under (the
# check's env file, less the gateway's values, which `--version` does not read, read by
# `env -i /bin/bash --noprofile --norc`), printing each check by name and never a value:
#   claude    `claude --version` under the env file answers a Claude Code version;
#   path      the env file's PATH line puts $HOME/.local/bin, where the engine's installer puts claude, on the PATH;
#   gateway   each of the check's gateway variables (its GATEWAY_KEYS) is set and not empty; one the environment
#             lacks is taken, by name, from the env block of the engine's settings file (CLAUDE_CONFIG_DIR, else
#             ~/.claude);
#   head      the worktree's head is <sha>, whose check stops as this runner stops it (its module has tmux_socket).
# Only if all four pass and it is still before <start-by> (in epoch seconds) does it start live-sheet-check.py from
# the worktree with the check's arguments. At <stop-at> it stops the check (SIGTERM), whose own cleanup then runs and
# keeps the panes of the stopped run; a check still running a minute later is killed. The check's output goes to a log
# under ~/.local/share/sminos-live-sheet, each gateway value in it replaced by its name once the check has ended. The
# runner ends with the line's outcome, the log, and on a failure the evidence directory the check saved; then it
# removes what the run made: the worktree, the env file, the check's tmux server and that server's socket file, and,
# where the check ended without its own cleanup, what still names the check's scratch root.
#
# Exit: 0 passed, 1 failed, 2 not started (a check refused, or the check did not run), 124 stopped at stop-at.
set -u

usage() {
  echo "usage: live-sheet-runner.sh <sha> <start-by HH:MM:SS> <stop-at HH:MM:SS> --case <name> [<the check's arguments>] (UTC)" >&2
  exit 2
}

# HH:MM:SS (UTC) as epoch seconds, at its occurrence nearest now: a line is booked at most hours ahead.
epoch() {
  [[ $1 =~ ^([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])$ ]] || return 1
  local now t
  now=$(date -u +%s)
  t=$((now - now % 86400 + 10#${BASH_REMATCH[1]} * 3600 + 10#${BASH_REMATCH[2]} * 60 + 10#${BASH_REMATCH[3]}))
  if ((t - now > 43200)); then
    t=$((t - 86400))
  elif ((now - t > 43200)); then
    t=$((t + 86400))
  fi
  echo "$t"
}

[ $# -ge 4 ] || usage
sha=$1
start_by=$(epoch "$2") || usage
stop_at=$(epoch "$3") || usage
echo "live-sheet-runner: $1, start by $2, stop at $3 UTC"
shift 3
[[ $sha =~ ^[0-9a-f]{7,40}$ ]] || usage
# Without a case named the check runs every case, which no line is booked for.
named=""
keep=""
previous=""
for a in "$@"; do
  [ "$previous" = --case ] && [ -n "$a" ] && [[ $a != -* ]] && named=1
  [ "$a" = --keep ] && keep=1
  previous=$a
done
[ -n "$named" ] || usage
unset previous a named
((stop_at > start_by)) || {
  echo "live-sheet-runner: stop-at is not after start-by" >&2
  exit 2
}

GRACE=60 # seconds the check is given to end once stopped
export PATH="$HOME/.local/bin:$PATH"
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
wt=$(mktemp -d /tmp/lsr.XXXXXXXX)
scratch=$(mktemp -d /tmp/lsr-env.XXXXXXXX)
logs="$HOME/.local/share/sminos-live-sheet"
log=""
pid=""
killed=""

# The check's own module, from the worktree: its key lists and its tmux socket's path, so none is repeated here.
lb() {
  python3 -B - "$wt/sminos/tests/mods/live-bridge-check.py" "$@" <<'PY'
import importlib.util, json, os, shlex, sys

spec = importlib.util.spec_from_file_location("live_bridge_check", sys.argv[1])
lb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lb)
verb, args = sys.argv[2], sys.argv[3:]
if verb == "gateway":      # export lines for the gateway variables the environment lacks, from the settings file
    try:
        with open(args[0]) as f:
            env = json.load(f).get("env") or {}
    except (OSError, ValueError):
        env = {}
    for k in lb.GATEWAY_KEYS:
        if not os.environ.get(k) and isinstance(env.get(k), str) and env[k]:
            print("export %s=%s" % (k, shlex.quote(env[k])))
elif verb == "envfile":    # the env file the check writes (Live.setup), less the gateway's values; its folders under args[0]
    d = args[0]
    env = {k: os.environ[k] for k in lb.BASE_KEYS if k in os.environ}
    env.update(HOME=d + "/home", SMINOS_HOME=d + "/s", CLAUDE_CONFIG_DIR=d + "/home/.claude")
    env["CLAUDE_CODE_ENABLE_FUNCTION_HOOKS"] = "1"
    for sub in ("home/.claude", "s"):
        os.makedirs(os.path.join(d, sub), mode=0o700, exist_ok=True)
    fd = os.open(os.path.join(d, "env"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        for k, v in sorted(env.items()):
            f.write("export %s=%s\n" % (k, shlex.quote(v)))
elif verb == "unset":      # the gateway variables not set, or empty, by name
    print(" ".join(k for k in lb.GATEWAY_KEYS if not os.environ.get(k)))
elif verb == "stops":      # whether the sha's check stops as this runner stops it (tmux_socket came with that)
    sys.exit(0 if hasattr(lb, "tmux_socket") else 1)
elif verb == "socket":     # the socket path of the server `tmux -L <args[0]>` names
    print(lb.tmux_socket(["tmux", "-L", args[0]]))
elif verb == "redact":     # the file args[0] with each gateway value of six characters or more replaced by its name
    import re              # (a model's too as the check prints it, its [...] suffix dropped)
    with open(args[0], errors="replace") as f:
        text = f.read()
    values = [(k, v) for k in lb.GATEWAY_KEYS for v in {os.environ.get(k) or "", re.sub(r"\[[^\]]*\]$", "", os.environ.get(k) or "")}]
    for k, v in sorted(values, key=lambda kv: -len(kv[1])):
        if len(v) >= 6:
            text = text.replace(v, "<%s>" % k)
    with open(args[0], "w") as f:
        f.write(text)
PY
}

# Stops the check, whose cleanup runs and keeps the stopped run's panes; kills it if it has not ended in GRACE.
stop_check() {
  kill -TERM "$pid" 2>/dev/null || return 0
  local i
  for ((i = 0; i < GRACE; i++)); do
    kill -0 "$pid" 2>/dev/null || return 0
    sleep 1
  done
  kill -KILL "$pid" 2>/dev/null && killed=1
}

cleanup() {
  trap - EXIT INT TERM HUP
  if [ -n "$pid" ]; then
    kill -0 "$pid" 2>/dev/null && stop_check
    tmux -L "shl-$pid" kill-server >/dev/null 2>&1
    sock=$(lb socket "shl-$pid") && [ -n "$sock" ] && rm -f "$sock"
    # The check's cleanup removes its scratch root (/tmp/brl.<random>, as its first line names it) unless --keep, and
    # its env file whatever --keep says: one still there names a check that ended without that cleanup.
    root=$(sed -n 's/^live sheet check (\(\/tmp\/brl\.[A-Za-z0-9_]*\)):$/\1/p' "$log" 2>/dev/null | head -1)
    if [ -n "$root" ] && [ -d "$root" ]; then
      pkill -KILL -f "$root" 2>/dev/null
      rm -f "$root/env"
      [ -n "$keep" ] || rm -rf "$root"
    fi
    lb redact "$log" || {
      echo "live-sheet-runner: the log could not be redacted; it is removed"
      rm -f "$log"
    }
  fi
  [ -n "$pid" ] || [ -z "$log" ] || rm -f "$log"
  rm -rf "$scratch"
  git -C "$here" worktree remove --force "$wt" >/dev/null 2>&1 || {
    rm -rf "$wt"
    git -C "$here" worktree prune
  }
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

echo "worktree: $wt"
git -C "$here" fetch -q origin || echo "  the fetch from origin failed: the sha must be here already"
git -C "$here" worktree add -q --detach "$wt" "$sha" >/dev/null 2>&1
head=$(git -C "$wt" rev-parse -q --verify HEAD 2>/dev/null)
at=""
[ -n "$head" ] && [[ $head == "$sha"* ]] && at=1
if [ -n "$at" ]; then
  # The names are the sha's check's; the values are read here, into this environment, and the check inherits them.
  exports=$(lb gateway "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json") && eval "$exports"
  unset exports
  lb envfile "$scratch"
fi

ok=1
pass() { echo "CHECK $1: ok"; }
fail() {
  echo "CHECK $1: FAIL, $2"
  ok=""
}
in_env() { env -i /bin/bash --noprofile --norc -c ". '$scratch/env'; $1" 2>/dev/null; }

if [ -f "$scratch/env" ]; then
  if [[ $(in_env "exec claude --version") =~ ^[0-9]+\.[0-9]+\.[0-9]+\ \(Claude\ Code\)$ ]]; then
    pass claude
  else
    fail claude "no Claude Code version under the env file"
  fi
  # shellcheck disable=SC2016 # $PATH is the env file's, expanded in the shell that reads it
  if [ "$(grep -c '^export PATH=' "$scratch/env")" = 1 ] && [[ ":$(in_env 'printf %s "$PATH"'):" == *":$HOME/.local/bin:"* ]]; then
    pass path
  else
    fail path "the env file's PATH line does not put \$HOME/.local/bin on the PATH"
  fi
else
  fail claude "no env file: it is written from the sha's worktree"
  fail path "no env file: it is written from the sha's worktree"
fi
if [ -n "$at" ]; then
  missing=$(lb unset)
  if [ -z "$missing" ]; then pass gateway; else fail gateway "not set: $missing"; fi
  if lb stops; then pass head; else fail head "the sha's check predates this runner: it cannot be stopped at stop-at"; fi
else
  fail gateway "the check's names are read from the sha's worktree"
  fail head "the worktree's head is not $sha"
fi

mkdir -p "$logs" && log=$(mktemp "$logs/$(date -u +%Y%m%dT%H%M%SZ)-runner.XXXXXX") || fail log "the log cannot be made"
echo "time: $(date -u +%H:%M:%S) UTC"
# The last thing before the start: nothing that can stall stands between this reading of the clock and the check.
if [ -n "$ok" ] && (($(date -u +%s) < start_by)); then
  (cd "$wt" && exec python3 -B sminos/tests/mods/live-sheet-check.py "$@") >"$log" 2>&1 &
  pid=$!
else
  [ -n "$ok" ] && echo "start-by has passed"
  echo "NOT STARTED"
  exit 2
fi
echo "STARTED $(date -u +%H:%M:%S) UTC"
stopped=""
while kill -0 "$pid" 2>/dev/null; do
  if (($(date -u +%s) >= stop_at)); then
    echo "STOPPING at stop-at, $(date -u +%H:%M:%S) UTC"
    stopped=1
    stop_check
    break
  fi
  sleep 1
done
wait "$pid"
code=$?
echo "ENDED $(date -u +%H:%M:%S) UTC, exit $code"
if lb redact "$log"; then
  grep -E '^(FAIL |SKIPPED |NOTED |live-sheet-check: )' "$log"
  evidence=$(sed -n 's/^  saved for the failure: //p' "$log" | tail -1)
else
  echo "live-sheet-runner: the log could not be redacted, so no line of it is shown"
  evidence=""
fi
if [ -n "$stopped" ]; then
  echo "OUTCOME stopped at stop-at${killed:+, killed after ${GRACE} s}"
  code=124
elif [ "$code" = 0 ]; then
  echo "OUTCOME passed"
elif [ "$code" = 2 ]; then
  echo "OUTCOME not run: the check refused to start (see the log)"
else
  echo "OUTCOME failed"
  code=1
fi
[ "$code" != 0 ] && [ -n "$evidence" ] && echo "evidence: $evidence"
echo "log: $log"
exit "$code"
