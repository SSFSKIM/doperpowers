#!/usr/bin/env bash
# The task plugin's suite (the `task-*` gates): the CLI against the stand-in gh
# and sminos in tests/standin/. No network, no real board. With arguments
# (`-k name`, `-v`) it is unittest's own discovery over all files, one by one.
# TASK_PART=K/N runs the K-th of N shares of the files, a CI gate each.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$here"
if [ $# -gt 0 ]; then exec python3 -B -m unittest discover -s "$here" -p 'test_*.py' "$@"; fi
list="$(mktemp)"
trap 'rm -f "$list"' EXIT
# Each file on its own, as many at once as there are processors; one that would hold up its whole share in parts.
for f in test_*.py; do
  name="$(basename "$f" .py)" parts=1
  case "$name" in test_claims_review | test_migrate) parts=3 ;; esac
  printf '%s\t%s\ttask\tpython3 -B -m unittest %s\n' "$here" "$parts" "$name"
done > "$list"
python3 -B "$here/../../scripts/side_by_side.py" "$list" --shard "${TASK_PART:-1/1}" --seconds "$here/suite-seconds.json"
