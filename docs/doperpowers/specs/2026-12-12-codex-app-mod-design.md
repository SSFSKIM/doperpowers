# Codex inside Claude Code

## Purpose

Choose the native Codex agent loop from the same Claude conversation or delegate to it, without replacing the Claude-native gateway route. A user can read a file with `/model codex:astra`, switch to `/model codex:sol` and continue from the tool result, or ask a `codex:sol` child to read it. The tool call should look and behave like a Claude tool call because it is one.

## Progress

- [x] 2026-12-12: Approved for implementation alongside the existing Astra lane.
- [x] 2026-12-12: Architectural review of `328e0618a`; strengthened proof of routing, tool ownership and delivery.
- [ ] Implementation and branch review.

## Architecture & binding commitments

An independent opt-in Claude plugin named `codex` (separate from `codex/agents`, which contains Codex-native TOML ports). Only the exact two names select the new route, as main models and registered agent types. `codex:astra` means `gpt-6.3-astra`, `codex:sol` means `gpt-6.2-sol`. No gateway alias, existing agent, Neon custom picker slot, global settings, or default CLI replacement. Typed `/model` is the contract; simultaneous picker entries aren't promised. Use a separately provisioned plugin runtime, check availability and surface failures, never intentionally substitute a different model or send these IDs to a gateway, including side requests.

Unmodified `codex app-server` owns login, model calls, reasoning, streaming and thread history. Claude owns the conversation UI, tools, permissions, hooks and agent lifecycle. Use Codex's experimental dynamic tools (client callbacks) to request actual Claude tool uses via `turn.step`; no parallel native execution path for shell, file changes, delegation or independent workspace MCP. Only route tools the host exposes, with results/errors from the matching Claude tool call. Carry host instructions, new user input and tool feedback, respecting subagent restrictions and final message delivery. No requirement to duplicate Codex's standalone TUI, its local customizations or every Claude auxiliary feature.

One active Codex turn per Claude session/agent loop. Bind its pending calls to the exact turn and step continuation. End, interrupt, session replacement and failure must retire outstanding work without replaying side effects or confusing subsequent turns. Preserve a thread across Astra/Sol swaps; on process restart resume only a known matching thread. On history divergence (rewind, branch, compaction or stale state), rebuild from the retained Claude conversation rather than leak discarded turns or share writable history. Hand off intervening Claude messages when switching lanes. Summaries and side requests must not mutate the active Codex thread. Surface limits where faithful reconstruction isn't possible.

### Provisional direction

0.177.3 from npm ran both models in a disposable Claude mod with the existing ChatGPT login. PATH 0.163.0 lacked both; 0.171 rejected Astra even after accepting thread creation. Test the model catalog, not thread creation alone. A native registered child reaches `turn.start` with the assignment and `turn.step` with its model and agentId. This avoids emulating agent management. Read results from the API transcript; presentation rows omit the raw blocks. Avoid duplicating host customizations: even with project docs disabled, Codex can load global AGENTS.md. Claude's MCP listings omit some schemas. Prefer explicit fallback for such tools over inventing required properties.

## Acceptance & verification

- With the pinned runtime and a signed-in Codex, `claude --plugin-dir ./codex-host --model codex:astra` can use a real Claude Read and answer a derived question. Switch via `/model codex:sol` and recall the unquoted value without a second read. Exercise a registered child through Agent and check its completed result. Check a non-Codex route still passes through. Confirm actual requested models, shared main thread and independent child from runtime evidence. Check the effective runtime tool boundary and a real host denial with no side effect. Check that side calls stay off the gateway and that with to-human a standalone final delivers once without stranding the next turn.
- `claude plugin validate codex-host`, `claude plugin test codex-host` and `node --test codex-host/tests/*.test.mjs` check the plugin and deterministic contracts, including unavailable models, tool correlation and failure, concurrent agents, cancellation and transcript continuity across resume, compact and rewind. Check marketplace/version and CI as a sibling plugin. Distinguish live from simulated evidence in the report.
- One architectural review and whole-branch `doperpowers:review-code` at xhigh.

## Outcomes & Retrospective

Pending.
