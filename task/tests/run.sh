#!/usr/bin/env bash
# The task plugin's suite (the `task` gate): the CLI against the stand-in gh
# and sminos in tests/standin/. No network, no real board. With arguments
# (`-k name`, `-v`) it is unittest's own discovery over all files, one by one.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$here"
if [ $# -gt 0 ]; then exec python3 -B -m unittest discover -s "$here" -p 'test_*.py' "$@"; fi
list="$(mktemp)"
trap 'rm -f "$list"' EXIT
for f in test_*.py; do printf '%s\t1\ttask\tpython3 -B -m unittest %s\n' "$here" "$(basename "$f" .py)"; done > "$list"
python3 -B "$here/../../scripts/side_by_side.py" "$list"   # each file on its own, as many at once as there are processors
