#!/usr/bin/env bash
# One run of .github/workflows/sminos-bench.yml's matrix (the events spec's M8), on a GitHub-hosted runner of its
# own: $NAME, $AT ("head", or a commit whose sminos/skills/sminos/scripts are measured) and $RUN (a command, with
# $SCRIPTS the scripts measured and $OUT where its figures go). Everything kept goes to ./bench-out: the command's
# output and figures, the machine's description, and its load and memory every 5 s through the run (machine.tsv),
# which is what a run on the owner's Mac would take.
set -u
OUT="$PWD/bench-out"
mkdir -p "$OUT"
export OUT
if [ "${AT:-head}" = head ]; then
  SCRIPTS="$PWD/sminos/skills/sminos/scripts"
else
  base="$(mktemp -d)"
  git archive "$AT" sminos/skills/sminos/scripts | tar -x -C "$base"
  SCRIPTS="$base/sminos/skills/sminos/scripts"
fi
export SCRIPTS
if [ "$(uname)" = Darwin ]; then
  # The owner's Macs run Homebrew's bash 5 and GNU timeout first on PATH; the runner's /bin/bash is 3.2, which
  # the suites' scripts do not parse.
  brew install -q bash coreutils >/dev/null 2>&1 || true
  tools="$(mktemp -d)"
  ln -s "$(brew --prefix)/bin/gtimeout" "$tools/timeout"
  PATH="$tools:$(brew --prefix)/bin:$PATH"
  export PATH
fi
git config --global user.name bench
git config --global user.email bench@example.com
ulimit -n "$(ulimit -Hn)" 2>/dev/null || ulimit -n 65536 2>/dev/null || true

{
  echo "name: $NAME"
  echo "scripts: ${AT:-head} ($(git rev-parse HEAD) for the bench)"
  echo "run: $RUN"
  uname -a
  python3 --version
  echo "cpus: $(getconf _NPROCESSORS_ONLN)"
  echo "ulimit -n: $(ulimit -n)"
  if [ "$(uname)" = Linux ]; then
    free -m
    for f in max_user_instances max_user_watches max_queued_events; do
      echo "inotify $f: $(cat /proc/sys/fs/inotify/$f)"
    done
  else
    sysctl -n hw.memsize hw.ncpu vm.swapusage 2>/dev/null
  fi
} > "$OUT/machine.txt" 2>&1

sample() {
  printf 't\tload1\tmem_avail_mb\tswap_used_mb\tprocs\n'
  while :; do
    if [ "$(uname)" = Linux ]; then
      mem="$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)"
      swap="$(awk '/SwapTotal/ {t=$2} /SwapFree/ {f=$2} END {print int((t-f)/1024)}' /proc/meminfo)"
      load="$(cut -d' ' -f1 /proc/loadavg)"
    else
      pages="$(vm_stat | awk '/Pages free|Pages inactive|Pages speculative/ {gsub("\\.","",$NF); s+=$NF} END {print s}')"
      mem=$(( pages * $(pagesize) / 1048576 ))
      swap="$(sysctl -n vm.swapusage | awk '{gsub("M","",$6); print int($6)}')"
      load="$(sysctl -n vm.loadavg | awk '{print $2}')"
    fi
    printf '%s\t%s\t%s\t%s\t%s\n' "$(date +%s)" "$load" "$mem" "$swap" "$(ps -A -o pid= | wc -l | tr -d ' ')"
    sleep 5
  done
}
sample > "$OUT/machine.tsv" 2>/dev/null &
sampler=$!

start=$(date +%s)
bash -c "$RUN" > "$OUT/run.out" 2>&1
code=$?
end=$(date +%s)
kill "$sampler" 2>/dev/null
{
  echo "exit: $code"
  echo "wall: $((end - start)) s"
  echo "peak load1: $(awk 'NR>1 && $2>m {m=$2} END {print m}' "$OUT/machine.tsv")"
  echo "least memory available: $(awk 'NR>1 && (m=="" || $3<m) {m=$3} END {print m}' "$OUT/machine.tsv") MB"
  echo "most swap used: $(awk 'NR>1 && $4>m {m=$4} END {print m+0}' "$OUT/machine.tsv") MB"
  echo "left after the run (python, sleep, sminos): $(pgrep -fl 'fleet_session|sminos|sleep 86398' | grep -v -e pgrep -e bench-ci.sh | wc -l | tr -d ' ')"
} >> "$OUT/machine.txt"
tail -40 "$OUT/run.out"
cat "$OUT/machine.txt"
exit "$code"
