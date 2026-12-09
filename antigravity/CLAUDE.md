# antigravity/ — Gemini 4 Neon subagents via Google Antigravity ACP

Standalone sibling plugin in the `doperpowers` marketplace, versioned on its own
(`scripts/bump-version.sh --plugin antigravity`). Requires `agy` (Google
Antigravity CLI, signed in) on `PATH` and `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`.

| Path | What it is |
|------|-----------|
| `.claude-plugin/plugin.json` | Plugin manifest. |
| `hooks/hooks.json` | Loads `./mods/register.tsx`. |
| `hooks/mods/register.tsx` | Registers `antigravity:neon`, intercepts `Agent`/`SendMessage`/`TaskStop` at `tool.run`, drives `agy acp --dangerously-skip-permissions` over stdio JSON-RPC, and draws running agents in `AbovePrompt`. |
| `types/antigravity.d.ts` | `$.state` contract for reload-persistent worktree ownership. |
| `tests/mods/` | Unit tests (`register.test.ts`) and runner (`run.sh`). |

## Invariants & traps

- **ToS boundary:** Delegates whole tasks to unmodified `agy acp` as a real subagent (Antigravity owns its own sign-in, tools, and agent loop); never strip it down into a raw model proxy for Claude's loop.
- **`tool.run` interception & Plan mode:** Intercepts `Agent`/`SendMessage`/`TaskStop` at `tool.run` (not `tool.call`) so Claude Code's permission checks, auto-mode classifier, and `PreToolUse` hooks run first, and explicitly refuses Neon launches/turns while `engine.mode === 'plan'` (since `agy acp` runs with `--dangerously-skip-permissions`). Direct `agent.spawn` calls (e.g. Workflow `agent()`) for `antigravity:neon` are refused so the placeholder prompt never executes on Claude.
- **`session.start` timer owns launches and `$.prompt.submit`:** The host refuses `$.prompt.submit` from a tool hook or async work it spawns, so `Agent`/`SendMessage` push onto queues and a `session.start` `$.clock.every` ticker launches ACP sessions, serializes one in-flight turn per session, and drains `outbox`. `session.end` bumps `state.epoch` and clears pending queues so `/clear` never leaks results across conversations.
- **Top-level `$` helpers only:** Every function accepting `$` must stay a top-level declaration in `register.tsx` (static analyzer rule enforced by `claude plugin validate`).
- **Auto-compact window (`500K`):** Passes `AGY_CLI_AUTO_COMPACT_OVERRIDE=500K` to `agy acp`. Through `agy` v1.5.27, ACP ignores this env var (`google-antigravity/antigravity-cli#1812`) and uses Gemini 4 Neon's built-in `512,000`-token default; keeping the env var wired ensures it takes effect as soon as upstream fixes `#1812`.
- **Worktree cleanup:** `isolation: "worktree"` creates `.claude/worktrees/<slug>` on branch `worktree-<slug>` from the recorded `baseHead` SHA and tracks it in `$.state` so reloads can sweep orphaned unchanged checkouts. Untracked and ignored files are always checked (`--untracked-files=all --ignored=matching`), and branch deletion uses atomic `git update-ref -d refs/heads/<branch> <baseHead>`.

## Commands

- Tests: `bash antigravity/tests/mods/run.sh`
- Typecheck: `bash tests/mods/typecheck.sh --lay`
- Validate: `claude plugin validate antigravity`
