# antigravity/ — Gemini 4 Neon subagents via Google Antigravity ACP

Standalone sibling plugin in the `doperpowers` marketplace, versioned on its own
(`scripts/bump-version.sh --plugin antigravity`). Requires `agy` (Google
Antigravity CLI, signed in) on `PATH` and `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`.

| Path | What it is |
|------|-----------|
| `.claude-plugin/plugin.json` | Plugin manifest. |
| `hooks/hooks.json` | Loads `./mods/register.ts`. |
| `hooks/mods/register.ts` | Registers `antigravity:neon`, intercepts `Agent`/`SendMessage`/`TaskStop` for it, and drives `agy acp --dangerously-skip-permissions` over stdio JSON-RPC. |
| `tests/mods/` | Unit tests (`register.test.ts`) and runner (`run.sh`). |

## Invariants & traps

- **ToS boundary:** Delegates whole tasks to unmodified `agy acp` as a real subagent (Antigravity owns its own sign-in, tools, and agent loop); never strip it down into a raw model proxy for Claude's loop.
- **`session.start` timer owns launches and `$.prompt.submit`:** The host refuses `$.prompt.submit` from a `tool.call` hook or async work it spawns, so `Agent`/`SendMessage` push onto `workQueue` and a `session.start` `$.clock.every` ticker runs ACP sessions and drains `outbox`.
- **Top-level `$` helpers only:** Every function accepting `$` must stay a top-level declaration in `register.ts` (static analyzer rule enforced by `claude plugin validate`).
- **Worktree cleanup:** `isolation: "worktree"` creates `.claude/worktrees/<slug>` on branch `worktree-<slug>` from `HEAD`. Unchanged worktrees stay alive while the ACP session is idle (so `SendMessage` follow-ups work) and are auto-removed on `TaskStop`, `session.end`, or launch failure; modified worktrees are kept.

## Commands

- Tests: `bash antigravity/tests/mods/run.sh`
- Typecheck: `bash tests/mods/typecheck.sh --lay`
- Validate: `claude plugin validate antigravity`
