#!/usr/bin/env bash
# The web plugin's whole suite (the `web` gate): the clipper's tests, the
# check that the committed bundle (bin/clip.mjs) is what its source and
# lockfile build, and the mod's tests. Tests that need Chromium or pdftotext
# skip, with the reason printed, where those are absent or WEB_CHROME=none.
set -euo pipefail

web="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "== the clipper's tests"
# No dependency needs its install script: esbuild's only one (postinstall)
# checks a platform binary that arrives as an optional dependency anyway.
# Two files at once, where `npm test` runs one: most of their time is waits (a
# page that stalls), and more at once would slow the tests that time their work.
(cd "$web/clipper" && npm ci --ignore-scripts --no-audit --no-fund && npm run typecheck \
  && node --test --test-concurrency=2 'test/*.test.ts')

echo "== the bundle matches its source"
(cd "$web/clipper" && npm run build)
git -C "$web" diff --exit-code -- bin/clip.mjs

echo "== the mod's tests"
bash "$web/tests/mods/run.sh"

echo "== the eval scripts' tests"
python3 -I -m unittest discover -s "$web/evals/tests" -t "$web/evals"
