#!/usr/bin/env bash
# The app-server protocol is experimental. Keep this version independent of PATH.
set -euo pipefail
version=0.177.3
prefix="$HOME/.local/share/doperpowers/codex/$version"
mkdir -p "$prefix"
npm install --prefix "$prefix" --ignore-scripts --no-audit --no-fund --no-save "@openai/codex@$version"
"$prefix/node_modules/.bin/codex" --version
"$prefix/node_modules/.bin/codex" login status
