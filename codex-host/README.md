# Codex inside Claude Code

Choose a native Codex thread for a conversation or for one delegated task. This opt-in Claude plugin does not change `astra`, `sol`, the gateway, or the `antigravity` plugin. The [Codex-native agent ports](../codex/agents/) are unrelated.

| In Claude Code | Agent `subagent_type` | Codex model |
| --- | --- | --- |
| `/model codex:astra` | `codex:astra` | `gpt-6.3-astra` |
| `/model codex:sol` | `codex:sol` | `gpt-6.2-sol` |

## Setup

Use Claude Code with function hooks enabled (`CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`), Node.js 22 and npm. From the repository root, with the [marketplace configured](../docs/INSTALL-doperpowers.md):

```sh
bash codex-host/scripts/setup.sh
claude plugin install codex@doperpowers
claude --model codex:astra
```

Setup installs OpenAI's CLI at `~/.local/share/doperpowers/codex/0.177.3` and checks `codex login status`. It doesn't replace the CLI on PATH. If needed run `~/.local/share/doperpowers/codex/0.177.3/node_modules/.bin/codex login` yourself. For development, `CODEX_HOST_BIN` selects an absolute executable instead. Use a trusted binary: it runs with your normal Codex account. The app-server dynamic tools contract is experimental and earlier releases may not expose these models. An unavailable model is an error, not a fallback.

Type the full `/model` command: these names aren't added to the interactive picker. For a child ask Claude to delegate to `codex:sol` or `codex:astra`. Other agent types should use their own Claude-side models: if they inherit a Codex ID, the plugin reports that their private agent instructions are unavailable rather than silently running a generic agent. To use the Claude-native gateway route again, choose the original model, e.g. `/model astra`.

## Boundaries

- The selected conversation, host instructions and tool results go to Codex using its own login. Claude and Codex both retain their normal local histories. The driver disables standalone workspace execution and native MCP; Codex can still reason and process results in its own code mode. Actions like `Bash`, `Read`, `Write` and `Agent` are Claude calls with normal permissions and hooks. No separate shell approval policy is needed. Codex can still load global `AGENTS.md`; avoid conflicting instructions there.
- The Claude transcript is the source for handoff. A checkpoint pairs a completed Codex turn with the corresponding Claude transcript rows. Reconnect verifies both histories before reuse. Switching between these two models or restarting can resume the same thread. A missing checkpoint, another model's reply, or a changed tool surface can require a fresh thread with bounded history. A rewind restores conversation context, not files. Switching models may miss the prompt cache.
- Handoff uses recent text (up to 200k characters, up to 24k per tool output); a switch or reconnect supplements Codex's history with up to 48k characters of recent Claude tool results. Compaction and side questions use separate tool-free turns on bounded transcript text, not Codex's internal context. Inline images are subject to Claude's 4 MiB mod pipe limit. Provide file paths instead of inline PDFs. Some MCP tools don't provide schemas to mods; their arguments travel in `arguments_json` and Claude validates the call.

## Development

`claude --plugin-dir ./codex-host --model codex:astra` loads the checkout without a marketplace install. `bash codex-host/tests/mods/run.sh` exercises both the hooks and the app-server wire contract without a model or login. See the [design and live acceptance scenarios](../docs/doperpowers/specs/2026-12-12-codex-app-mod-design.md).
