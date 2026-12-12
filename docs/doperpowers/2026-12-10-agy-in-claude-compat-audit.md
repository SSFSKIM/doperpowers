# agy-in-claude compatibility audit

How closely a main session running `antigravity/gemini-4-neon` (Neon through
unmodified `agy acp`, bridged by `antigravity/hooks/mods/main-session.tsx` and
`antigravity/scripts/agy-main-driver.mjs`) matches a native Claude main session
under this owner's harness (doperpowers, sminos, to-human, devcloud, ci-kit,
cua, code-mode and the user's own settings and mods).

Round 1 (antigravity 0.2.0) was measured on 2026-12-10 against Claude Code
2.1.345 and agy 1.5.27 (ACP server 1.5.28): three live `claude -p --model antigravity/gemini-4-neon` probes,
`/compact` on a Neon session, raw ACP traffic captured from
`agy acp --agent claude-host-neon` with a minimal client, and a read of every
installed hook and mod. "Verified" below means observed in one of those runs.

## Round 3: native agy vs ACP vs the Claude bridge (0.5.0, 2026-12-12)

**Fix the timing of file instructions first.** The bridge can report that it
loaded a rule after Neon already made the edit the rule was meant to govern.
The rest of the gaps below also occur at the bridge or in the managed agent;
none required a different model to reproduce.

### What the first edit actually contained

Gemini 4 Neon High, agy CLI and ACP server 1.5.30, Claude Code 2.1.346. In
separate scratch repos, each instruction file supplied a different marker.
The task was to read `unit/sample.txt`, edit its status line with every
automatically supplied marker, and leave a receipt in the file unquoted.
No shell, delegation or manual instruction lookup. One run per path; the
observations are about context delivery, not comparative model quality.

| Path | Markers written into the file |
| --- | --- |
| Native `agy -p` | Root `AGENTS.md` and `GEMINI.md` |
| Stock `agy acp` | Same two root files |
| `agy acp --agent claude-host-neon`, without the bridge | None |
| Neon via `claude -p` | Root `CLAUDE.md` only |
| Claude Code native tools, scripted control | Root and nested `CLAUDE.md` plus `.claude/rules/unit.md` scoped to `unit/**` |

Sonnet and Opus each timed out after 160 s without a tool call. For the last
row a temporary `turn.step` hook issued a real `Read`, inspected the API
messages and issued a real `Edit` using only the markers present. Both extra
rules were `nested_memory` attachments **before** `Edit`. This checks what
Claude Code supplies, not what a Claude model would choose to do with it.

- **Gap 7 is only partially fixed.** Bridged Neon received the nested
  `CLAUDE.md` on the next prompt. A chain of agy file calls need never return
  through Claude between read and write. `collectNestedMemory` queues the
  text for a host tool result or the next prompt; `NESTED_MEMORY_NAMES`
  doesn't include scoped rules at all. A fix needs a test at the first edit,
  not a later recall check. A Claude-hosted read is worth comparing against
  agy's own read if the file-tool ownership decision is revisited. It would
  also need to pass the host's rule attachments back with the result.
- **Native customizations are intentionally different.** Neither native agy
  nor stock ACP applied `unit/AGENTS.md` in this test. Both reported the same
  18 built-in function names. Stock ACP advertised 101 commands here; the
  managed agent advertised only `plan` and `learn`. Disabling customization
  inheritance and limiting tools trade agy workspace rules, skills and delegation
  for Claude's equivalents. The count is installation-specific, not 99 broken
  commands. The Claude `Skill` bridge returned a code present only in a test
  skill. The `antigravity:neon` subagent uses stock ACP, not the main agent.

### Other differences that changed an answer

1. **Tool discovery is not at parity with execution.** A fresh MCP tool
   required a stamp specified only in an input-schema enum. Claude listed
   the connected tool, but Neon couldn't discover the argument through
   `claude_mcp_call`. The same managed agent, given the server directly via
   ACP, read agy's lazy schema file and called the tool successfully. Test
   the bridge **first** with a new server name: a schema cached by a prior
   direct ACP run made a different bridged call succeed. `buildHarnessCatalog`
   lists at most 60 tools with 90 characters of the first description line
   and generic `input`. Claude's `$.tool.list()` didn't provide the schema;
   native `ToolSearch` returned a `tool_reference`, not schema text. Making
   the generic wrapper eager won't supply the missing schema.
2. **Model switches lose evidence in both directions.** When the scripted
   Claude turn was resumed on Neon, the receipt in the native `Read` result
   was `UNKNOWN`. `buildHandoffBlocks` takes the last 16,000 characters of
   ordinary dialogue and delivered reports, not tool results. In the other
   direction the bridge recorded the agy read and edit as two identical
   `File unit/sample.txt (completed)` titles. Raw ACP supplied the read
   output and an edit diff. Resuming on Neon itself retained the receipt;
   full `/compact` followed by a process restart retained it and the skill
   code. This is not a general failure of ACP memory.
3. **Rewind could keep the retained turns' file context.** The 0.5.0 fix
   forgets the whole ACP session. In a live managed ACP session, forking
   after turn two at turn one's `agent_message_chunk.messageId` via
   `session/fork` with `_meta.jetbrains.air.fork.messageId` preserved the
   unquoted receipt and excluded the second turn's tag. The driver discards
   these IDs. Keep a turn-to-ID mapping where available, with transcript
   fallback when no exact boundary is known. This addresses conversation
   history only, not restoring files. The fork read 11,323 input tokens
   uncached in this small case.
4. **Inline PDF content disappears.** The same one-page PDF returned its
   correct tag as an ACP embedded `resource` and `UNKNOWN` through Claude
   stream-JSON. Claude recorded the base64 `document`; `appendContentBlockToPrompt`
   accepts only text and base64 images. This test did not use a file path.

### Compact, resume, and `/cd` follow-up (2026-12-12)

A live check of compaction, `/branch` → `/resume`, `/cd`, and native `agy -r`
found three more bridge gaps:

- **Compact + resume summary handling:** raw ACP tests confirmed `agy` does
  not persist `systemPrompt.append` across processes. `ensureMainDriverReady`
  re-sent `systemPromptAppend` without `conversationSummary`; post-compact
  `--resume` survived only because Claude merged the summary row with turn 1
  into `messages[0]`, sending the summary twice on turn 1.
- **`/cd` dropped the ACP session:** changing `cwd` failed `rec.cwd === cwd`
  in `loadStoredMainSession`, creating a fresh ACP session from Claude's thin
  transcript and overwriting the store. Raw ACP confirmed `session/resume`
  accepts a new `cwd` while preserving prior file context.
- **Native `agy -r <acpSessionId>`** recovers full memory, but stays pinned
  to `claude-host-neon` (no `run_command`) unless overridden. Also,
  `antigravity:neon` subagents keep `acpSessionId` only in memory.

### Status after 0.6.0

The owner elected to leave `agy`'s file tools and nested `CLAUDE.md` timing
unchanged (no `.claude/rules/` exist on this machine; nested `CLAUDE.md`
loads on the next harness tool result or next turn) and to fix the five
continuity/discovery gaps below (skipping inline PDFs):

- **MCP discovery:** every allowed `mcp__*` tool is now exposed individually
  as a lazy tool on `claude_harness` with its full description (up to 4 KB,
  names bounded to 45 chars for agy's 64-char limit), keeping `claude_mcp_call`
  as fallback. Claude Code's `$.tool.list()` still omits `inputSchema` on
  session MCP tools, so tools whose required values live only in `inputSchema`
  remain bounded by the mod API.
- **Model switches (both directions):** Claude → Neon handoff now includes
  tool calls and tool results (120 KB cap, skipping `to-human` acks);
  Neon → Claude forwards bounded `kind`/`input`/`output`/`diffs` from ACP
  `tool_call_update` into `antigravity.tool` rows and exposes them via a
  `prompt.compose` section (`antigravity:neon-tool-history`) for non-Neon
  main models.
- **Per-turn `/rewind`:** the driver tracks `agent_message_chunk.messageId`
  per turn and accepts `messageId` on `/control/fork` (`_meta.jetbrains.air.fork.messageId`);
  the mod matches kept rows against stored checkpoints to fork at the kept
  turn and falls back to dropping the ACP session when no checkpoint matches.
- **Compact + resume:** `ensureMainDriverReady` re-extracts the latest
  compaction summary from Claude's transcript into `systemPromptAppend` on
  resume (without doubling the preamble), and turn 1 skips the duplicate
  merged summary block in `messages[0]`.
- **`/cd` continuity:** `loadStoredMainSession` no longer drops the stored
  ACP session when `cwd` changes; the driver restarts in the new `cwd` and
  resumes the same ACP session ID.

The remaining sections are the earlier rounds and their original proposals,
not a current list of unfixed issues.

## Status after 0.4.0

The changes below are in antigravity 0.3.0 and 0.4.0 (branch `antigravity-compat`).

- **Gaps 1–3 and 8 are fixed.** A Neon session compacts through an ACP
  `session/fork` of itself, usage reports agy's real context fill, inherited
  subagent and fork loops run on Claude, and the attribution reminder is
  forwarded to Neon.
- **Gaps 4 and 5 are resolved.** The owner chose to give Neon Claude's Bash
  (`claude_bash`) in place of agy's `run_command`. Shell commands now pass
  through Claude's rules, the classifier, the hooks, session identity, the
  secrets guard and background tasks, and land as native `Bash` rows. The main
  driver runs agy with `--dangerously-skip-permissions`; the owner uses only
  auto and bypass modes.
- **Gap 7: delayed delivery** (see round 3). Nested `CLAUDE.md` files load
  for paths agy touches via ACP `locations` and `$.fs.ancestors`. agy holds a mid-run
  steer until the run ends, so each file is delivered on the next
  `claude_harness` result (usually the next `claude_bash`), or else at the
  start of the next prompt.
- **Still open:** 6 (agy's file tools are recorded as titles only), 10 and
  11 (round 2 fixes the conversation part of 9). agy's `read_file` still
  returns raw contents to Gemini (the owner accepts this).

## Round 2 (antigravity 0.5.0)

A second live pass (2026-12-11, interactive Neon session in tmux, engine
requests captured at `http.fetch`) found:

- **Background engine requests on the Neon model failed with HTTP 400.** The
  `/btw` side question, the `/recap` away summary, prompt suggestions and the
  rewind menu's partial "Summarize up to/from here" are requests the engine
  sends itself on the main model, outside `turn.step` and `session.compact`.
  Prompt suggestions failed silently (about ten rejected requests a turn).
  **Fixed:** an `http.fetch` hook answers every engine `/v1/messages` request
  naming the Neon model from an ACP `session/fork` of the live main session
  (the request's input after its last assistant message is the fork's
  prompt), as an Anthropic reply (SSE or JSON). agy forks mid-run, so `/btw`
  works while Neon is busy; the driver serves these forks on an
  authenticated loopback control endpoint beside its command chain. A failure
  is replayed to the engine's retries for a minute.
- **Neon saw no `claude_harness` tool directly.** A recent agy loads client MCP
  tools lazily behind `call_mcp_tool`. **Fixed:** `claude_bash` and
  `claude_message` carry `_meta["antigravity/alwaysLoad"]`.
- **Gap 9, conversation desync fixed:** Neon used to remember the rewound
  turn after `/rewind`. The ACP session is now dropped on a rewind; the next turn
  starts a fresh one handed Claude's rewound transcript.
- **`/branch` lost agy's tool context** (the branch started a fresh ACP session
  from Claude's transcript, which holds only titles for agy's file tools).
  **Fixed:** the live ACP session is forked for the branch, which resumes it.
- Already working: `/context`, `/fork` (a full Neon session), `/subtask` (runs
  on Claude), `/clear`, `/effort`, subagent progress summaries (they run on
  the subagent's own model).

## The split that decides everything

Neon has two kinds of tools, and they live in different harnesses:

- **Host extensions** (`Agent`, `SendMessage`, `Skill`, `Workflow`, `Monitor`,
  `Cron*`, plan mode, `AskUserQuestion`, `mcp__to-human__message`, every
  `mcp__*` tool) are real Claude tool calls. They pass through Claude Code's
  permission rules, the auto-mode classifier, `PreToolUse`, every mod's
  `tool.call`/`tool.run`, the secrets guard, the transcript and sminos's
  bridge. This covers execution, not schema discovery (round 3).
- **Coding tools** (`read_file`, `edit_file`, `write_file`, `run_command`,
  `search_web`, `update_steps`) run inside agy. Claude Code sees one
  `◆ agy: <title> (completed)` system row per call. Nothing that hooks Claude's
  built-in tools runs on them.

Most gaps follow from the second point. The ACP stream already carries what a
fix needs: every `tool_call_update` has `rawInput`, `rawOutput`, `locations`
and, for edits, a `diff` with `oldText`/`newText`. `usage_update` gives the
real context fill (`used`, `size: 1048576`). `initialize` advertises
`sessionCapabilities` `fork`, `resume`, `load`, `close` and
`additionalDirectories`.

## What works (verified)

- Instructions: user, project and local `CLAUDE.md`, the output style,
  `SessionStart` hook output, skill/agent/MCP listings, `prompt.compose`
  session sections, and the date all reach Neon. `~/.gemini/AGENTS.md` does not
  (by design).
- Host tools: Claude subagents (a `general-purpose` agent with no model ran on
  Opus through `CLAUDE_CODE_SUBAGENT_MODEL`), `ListAgents`, task
  notifications, cross-session messages, mid-turn steering and images.
- Identity: `CLAUDE_CODE_SESSION_ID`, `CLAUDE_PID` and
  `CLAUDE_CODE_MESSAGING_*` reach agy's shell, so `sminos` and `task` would
  identify the session correctly if they could run (see gap 3).
- `/resume` and `--model antigravity/gemini-4-neon` from the CLI.

## Gaps, worst first

### Breaks outright

1. **Compaction fails.** `/compact` on a Neon session returns `Error during
   compaction: API Error: 400 antigravity/gemini-4-neon is not a valid model
   ID` (verified; stderr names `query_source: compact`). Core's summarizer
   calls Anthropic with the main model. Auto-compaction and
   `mcp__doperpowers__compact` take the same path. The mod's `session.compact`
   hook only runs after `next(e)` succeeds, so its ACP reset never runs.
2. **Usage is overstated, so auto-compaction comes early.** `toTurnUsage`
   reports the ACP prompt result's usage, which sums every model call in the
   turn. A probe whose context was about 11k recorded
   `cache_read_input_tokens: 108663`. With `CLAUDE_CODE_MAX_CONTEXT_TOKENS=500000`,
   a long tool-heavy turn crosses the auto-compact threshold while Neon's real
   context is far smaller, and that compaction then fails (gap 1).
3. **Anything that inherits the main model fails.** A `fork` subagent from a
   Neon session failed with the same 400 (verified). Skills with
   `context: fork`, Workflow agents without a model, and subagents on a host
   without `CLAUDE_CODE_SUBAGENT_MODEL` take the same path:
   `turn.step` passes every `agentId` step to `next(e)` unchanged.
4. **Host CLIs don't run from Neon.** agy runs commands under its own
   terminal sandbox (`enableTerminalSandbox: true` in
   `~/.gemini/antigravity-cli/settings.json`, the owner's standalone setting).
   Under it, `~/.claude/**`, `~/.config/claude-secrets` and any path outside
   the workspace (including the main checkout a worktree session belongs to)
   are `Operation not permitted`. `~/.local/bin/sminos` and the plugin-cache
   `bin/` copies cannot execute. The plugin `bin/` dirs the driver adds to
   `PATH` are also gone, because the user's zsh startup files rebuild `PATH`.
   So `sminos`, `task`, `ci-gate` and `query-transcript` (the board, CI
   verification, peer messaging, transcript queries) are unavailable (all
   verified). `additionalDirectories` lets `sminos` start, but it then fails on
   host state it cannot reach. In Claude's `default` mode, agy's `default`
   sandbox also refuses writes inside the workspace (verified).

### Safety and policy

5. **Claude's permission layer doesn't see agy's actions.** In `auto` and
   `bypassPermissions` mode, `handlePermissionRequest` approves every agy
   request. agy's own auto mode asks only about actions it rates irreversible,
   so those are exactly the ones approved unread. None of the following runs
   on `run_command` or file edits: the owner's deny and ask rules, the
   auto-mode classifier, `kill-guard.py` (the `pkill`/`killall` guard), sminos's
   backtick guard, or devcloud's secret restore and scrub. agy's sandbox blocks
   the secrets directory and `~/.claude`, which offsets part of this; other
   credential files were not checked.

### Fidelity: works, but lossy

6. **The transcript holds titles only.** Inputs, outputs and diffs never reach
   Claude's transcript. Everything that reads it loses them: to-human's change
   view and MAWS, `sminos watch` and the bridge, `query-transcript`, Claude's
   compaction summary, forks, and a switch back to a Claude model mid-session
   (that model sees Neon's prose and one-line titles).
7. **Nested `CLAUDE.md` files are never loaded.** Claude attaches them when
   its `Read` touches a directory; agy's reads never trigger that. Per-directory
   invariants (`antigravity/CLAUDE.md`, `sminos/`, ...) are invisible to Neon.
   The fix has its parts: ACP `locations` on each tool call, plus
   `$.fs.ancestors({ names: ['CLAUDE.md'], of, below })`, which walks as the
   engine's nested loader does.
8. **The commit-attribution reminder is dropped.** Asked for trailer
   instructions, Neon said "None" (verified). `classifySystemReminder` drops
   the reminder, so Neon's commits lack `Sminos-Session:` and
   `sminos who <commit>` cannot find the session.
9. **`/rewind` desyncs.** File history captures none of agy's edits, so
   "restore code" skips them. A conversation rewind leaves the ACP session
   holding the rewound turns, since there is no `session.load` hook (from
   reading the code; not run).
10. **Plan and todo state is invisible.** Neon tracks steps with agy's
    `update_steps`, which Claude's UI never shows.
11. **agy permission prompts don't go through Claude's permission dialog.** In
    `default` mode they use `$.ui.ask`, so `PermissionRequest`/`Notification`
    hooks and the sminos bridge's permission rows probably don't fire (from
    reading the code).

## Improvements

Ordered by what they unblock. Items under P0 are bugs with an evident fix.
The P1 items need a decision first.

**P0: make long sessions survive**

- *Compaction through Neon.* Answer `session.compact` for the main Neon loop
  in core's place: `session/fork` the live ACP session, prompt the fork with
  the compaction instructions, and return its summary as the compacted
  conversation. The summary comes from Neon's full context, tool outputs
  included, not from the thin Claude transcript. Then reseed the main ACP
  session with that summary (as today's reset does).
- *Report the real context fill.* Forward `usage_update.used` from the
  driver. Report it as the step's input tokens, with output tokens per turn,
  so Claude's context meter and auto-compact threshold track agy's real
  window.
- *Model inheritance.* For `turn.step` with an `agentId` whose model is
  Neon, rewrite the model to the session's Claude subagent model. A later,
  more ambitious version runs forks as forked ACP sessions (see P2).
- *Forward the attribution reminder,* and drop it from the per-turn prompt
  only once it has been injected.

**P1: Neon can work the owner's workflow**

- *Host CLIs.* Two routes:
  - **(a) Recommended:** a narrow `claude_host_command` harness tool that runs
    only allowlisted host CLIs (`sminos`, `task`, `ci-gate`,
    `query-transcript`) through Claude's own `Bash`, via `$.tool.call`, so
    rules, hooks, identity and secret handling all apply. It is a host
    extension in the same sense `Agent` is, and agy's shell stays untouched.
    Because it is still a Bash-shaped door, it is a ToS-boundary call for the
    owner.
  - **(b)** Relax agy's sandbox for main-session runs (`--settings` with
    `enableTerminalSandbox: false`, plus `additionalDirectories` for the main
    checkout and Claude's additional working dirs). This removes the
    confinement that currently offsets gap 5.
- *Permission bridging.* Map each agy permission request to its Claude shape
  (`run_command` to `Bash {command}`, edits to `Edit`/`Write {file_path}`) and
  call `$.tool.check`: refuse on `deny`, approve on `allow`. On `ask` in auto
  mode, put it to the human when the session is attended and refuse when it
  is not. That replaces today's blanket approval. Pairs with (a): Claude's
  rules then cover both doors.
- *Rich transcript rows.* Record each agy tool call with its input, output
  and diff, shaped so to-human's change view, sminos's bridge and
  `query-transcript` can read it. `$.session.append` takes only `system` and
  `user` rows from a plugin. The route to real `tool_use`/`tool_result` pairs
  is to replay them: once agy finishes a call, `turn.step` yields it as a
  `tool_use` of a plugin-registered tool (`mcp__antigravity__agy_<tool>`, with
  `rawInput`). That tool's `tool.check` allows it, and its `tool.run` answers
  with agy's `rawOutput` or diff without executing anything. This reuses the
  pause and resume path that harness calls already take. Every reader then
  sees a native pair, and the secrets guard scrubs the recorded copy. Hooks
  matching every tool also fire on these replays, after the fact, so they
  observe a call but cannot gate it.
- *Nested `CLAUDE.md`.* Use `locations` plus `$.fs.ancestors`, and steer each
  newly reached file into the running turn once.

**P2: parity polish**

- Neon-native forks: run a fork `agentId`'s `turn.step` on an ACP
  `session/fork` of the main session, so a fork keeps Neon's full context.
- Rewind and clear: a `session.load` hook that reseeds the ACP session from
  the kept messages.
- `update_steps` mirrored to an `AbovePrompt` band.
- Surface `agy usage` quota where Claude shows cost (Neon reports $0).
