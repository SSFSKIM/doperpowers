# antigravity/ — Gemini 4 Neon via Google Antigravity ACP

Standalone sibling plugin in the `doperpowers` marketplace, versioned on its own
(`scripts/bump-version.sh --plugin antigravity`). Requires `agy` (Google
Antigravity CLI, signed in) on `PATH` and `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`.

| Path | What it is |
|------|-----------|
| `.claude-plugin/plugin.json` | Plugin manifest. |
| `hooks/hooks.json` | Loads `./mods/register.tsx`. |
| `hooks/mods/register.tsx` | Subagent orchestration (`antigravity:neon` via `Agent`/`SendMessage`/`TaskStop` at `tool.run`, worktree isolation, `AbovePrompt`), plus wiring for main-session mode. |
| `hooks/mods/main-session.tsx` | Main-session `/model` option (`antigravity/gemini-4-neon`), `turn.step` ACP streaming, permission-mode mirroring, Claude↔Neon handoff, `to-human` delivery bridge, and `turn.step` pause/resume for `claude_harness` MCP tools. |
| `scripts/agy-main-driver.mjs` | Zero-dep Node multiplexer owning unmodified `agy acp --agent claude-host-neon` (custom agent allowlist hiding `run_command` and competing built-in subagent/swarm/ask/schedule/workflow tools) and an authenticated loopback Streamable HTTP MCP server (`claude_harness`) over one NDJSON stdio channel, with live ACP mid-turn steering. |
| `types/antigravity.d.ts` | `$.state` contract for reload-persistent worktree ownership. |
| `tests/mods/` | Unit tests (`register.test.ts`, `main-session.test.ts`) and runner (`run.sh`). |

## Invariants & traps

- **ToS boundary:** Unmodified `agy acp` always owns its own sign-in, built-in file/search/steps tools, and agentic loop (Antigravity ToS Section 6). Shell is the one exception, by the owner's decision (2026-12-10): the managed main-session agent has no `run_command`, and every Neon shell command is Claude Code's own `Bash` via `claude_bash`, so Claude's permission rules, hooks, secret handling and session identity cover it. Main-session mode uses Antigravity's supported custom `--agent claude-host-neon` (`~/.gemini/config/agents/claude-host-neon/agent.md`, `inheritMcp: false`, `inheritCustomizations: false`, overridable via `AGY_MAIN_AGENT`; user-authored definitions without the managed marker are left untouched) to hide competing built-in delegation/question/schedule/workflow tools and suppress standalone `~/.gemini/AGENTS.md`/hooks/MCP duplication while keeping Antigravity's file/web/steps tools intact (forwarding Claude Code's `CLAUDE.md`, output style, `prompt.compose` session sections, and `SessionStart`/nested-`CLAUDE.md` reminders into `systemPromptAppend`, while `antigravity:neon` subagents stay on `~/.gemini/AGENTS.md`), and exposes Claude Code's `Bash` (`claude_bash`) and host extensions (`Agent`, `SendMessage`, `TaskStop`, `ListAgents`, `Skill`, `Workflow`, `Monitor`, `Cron*`, `EnterPlanMode`/`ExitPlanMode`, `AskUserQuestion`, `mcp__to-human__message`, and `mcp__*` tools/resources) via `claude_harness` MCP — never built-in `Read`/`Edit`/`Write`/`Grep`/`Glob`/`WebFetch`/`WebSearch`, and never mid-turn worktree switches (`EnterWorktree`/`ExitWorktree`) while an ACP prompt is rooted in an existing checkout.
- **Single-channel driver for `HookBudget` and pause/resume:** `turn.step` pauses its 10 s `HookBudget` clock only while a `$` call (`$.process.read`) is in flight. Multiplexing `agy acp` and the loopback HTTP MCP server inside `scripts/agy-main-driver.mjs` lets `turn.step` hold one `$.process.read` at a time and pause cleanly on `mcp_tool_calls` (with `turnSeq` tagging to drop stale events) so Claude Code executes harness tools natively and resumes on `turn.step(index + 1)`.
- **`/model` registration without clobbering:** `session.start` sets `ANTHROPIC_CUSTOM_MODEL_OPTION` (`antigravity/gemini-4-neon`) only when unset or already ours. Main-session ACP `sessionId` is stored in `$.store` keyed by Claude session ID for `session/resume` across reloads and `/resume`.
- **Subagent `tool.run` interception & Plan mode:** Intercepts `Agent`/`SendMessage`/`TaskStop` at `tool.run` (not `tool.call`) so Claude Code's permission checks, auto-mode classifier, and `PreToolUse` hooks run first, and refuses subagent launches/turns while `engine.mode === 'plan'`. Subagents and the main-session driver both start agy with `--dangerously-skip-permissions`; main-session mode still mirrors `engine.mode` via `session/set_mode`, and any `session/request_permission` agy still sends is answered by `handlePermissionRequest`. Direct `agent.spawn` calls for `antigravity:neon` are refused.
- **`session.start` timer owns subagent launches and `$.prompt.submit`:** The host refuses `$.prompt.submit` from a tool hook or async work it spawns, so subagent `Agent`/`SendMessage` push onto queues drained by a `session.start` `$.clock.every` ticker. `session.end` bumps `state.epoch`, clears queues, and shuts down the main-session driver.
- **Top-level `$` helpers only:** Every function accepting `$` must be a top-level declaration in its module (static analyzer rule enforced by `claude plugin validate`).
- **Neon is never sent to Anthropic:** core's summarizer and any loop that inherits the main model would call Anthropic with `antigravity/gemini-4-neon` and fail (HTTP 400). So `session.compact` for a Neon main session is answered in core's place: an ACP `session/fork` of the live session writes the summary, and the main ACP session is reset with it in `systemPromptAppend`. A subagent or fork `turn.step` that inherits Neon is redirected to `CLAUDE_CODE_SUBAGENT_MODEL` (else `opus`), and its compaction is written by that model. Step usage reports agy's `usage_update.used` (real context fill), not the prompt result's turn-summed usage, so Claude's auto-compact threshold tracks Neon's real window.
- **Auto-compact window (`500K`):** Passes `AGY_CLI_AUTO_COMPACT_OVERRIDE=500K` to `agy acp` (wired for upstream `google-antigravity/antigravity-cli#1812`; Neon uses its built-in 512k default meanwhile).
- **Worktree cleanup:** `isolation: "worktree"` creates `.claude/worktrees/<slug>` on `worktree-<slug>` from recorded `baseHead`, checks `--untracked-files=all --ignored=matching`, deletes unchanged branches via atomic `git update-ref -d refs/heads/<branch> <baseHead>`, and sweeps reload orphans from `$.state`.

## Commands

- Tests: `bash antigravity/tests/mods/run.sh`
- Typecheck: `bash tests/mods/typecheck.sh --lay`
- Validate: `claude plugin validate antigravity`
