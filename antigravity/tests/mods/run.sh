#!/usr/bin/env bash
# Runs the antigravity plugin's mod tests via `claude plugin test` and driver tests via `node --test`.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
claude plugin test "$root"
node --test "$root/tests/driver.test.mjs"
