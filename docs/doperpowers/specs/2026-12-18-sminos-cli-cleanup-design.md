# Sminos CLI Cleanup — Architecture & Acceptance Spec

## Purpose

Condense and modernize the `sminos` CLI around a single thread-first mental model and orthogonal host management before building the new sminos mod tools (Phase 2) and unified hub/MAWS remote-host transport (Phase 3).

After this change, an agent or human using `sminos` sees one clean set of verbs:
- **`sminos spawn`** starts a persistent thread (alias optional, always async, inheriting the spawner's channel when in exactly one, with sminos-managed worktrees that survive wakes). It no longer creates cloud VMs (`--on new` is gone; host provisioning stays strictly in `devcloud`).
- **`sminos say`** is the single messaging verb (`--to`, `--broadcast`, `--log` with an opaque message body, plus backwards-compatible inline `@tag` support for existing callers). Legacy `seat add`, `fill`, `resume`, `reply`, `wake`, and agent-facing `send` are gone.
- **`sminos halt`** stops a local background thread's running process while leaving the thread wakeable, distinct from **`sminos retire`** (permanent end, clean worktree removal, ticket release).
- **`sminos find`** accepts `list`'s scope filters (`--org`, `--here`, `--project`, `--machine`, `--state`, `--channel`, `--all`) so semantic Haiku search narrows its corpus before spending tokens.

How to see it working: run `sminos help` (no legacy seat/fill/resume/reply/send/`--on new`/`--wait`/`--role`), spawn a thread with `sminos spawn "do X"` without specifying an alias from inside a single-channel session and verify it inherits that channel, message it with `sminos say --to @<short> "@all is literal text"`, halt it with `sminos halt @<short>` and wake it again with `say --to`, filter `sminos find --project <p> "question"`, and confirm `sminos spawn --on new` is refused with directions to `devcloud vm up --enroll`.

**Context in the 3-phase redesign (advisory, captured for continuity):**
- **Phase 1 (this spec, `doperpowers`):** CLI cleanup, dropping `spawn --on new`, `sminos_worktrees.py`, `sminos halt`, `say --to`/`--broadcast`/`--log`, `find` scope filters, and softened "What gets a session" doctrine.
- **Phase 2 (next spec, `doperpowers`):** Dedicated sminos mod tools — keep native `Agent` for subagents (with `tool.describe` pointer) and add eager `SpawnThread`; replace `SendMessage` with our own tool (opaque body, multi-recipient, broadcast/log params, `"parent"` and sibling subagent messaging, `peer-tell` subagent revival); add deferred `ListEnv`, `AgentRegistry` (replacing `ListAgents`), `SearchSessions` (backed by filtered `find`), and one deferred `StopThread` (`halt` / `retire` / `"self"` at `tool.run` behind the auto-mode classifier). Single `Agent` replacement is deferred until MAWS / mod TUI is the primary UI.
- **Phase 3 (cross-repo spec, `MAWS` + `doperpowers`):** Unified hub/MAWS transport — real online/spawnable host presence for `ListEnv`, authenticated confidential at-most-once hub RPC for agent-initiated remote `spawn`, `halt`, and `retire` across both Macs and devcloud VMs, then retiring `sminos_on.py` (`--on <vm>` and `--asked-from`).

Terms:
- **Thread:** a persistent Claude session tracked by sminos (`sminos_threads.py`) that outlives its process and wakes when addressed. What older docs called a "seat" is a spawned thread; internal `$SMINOS_HOME/seats/` storage and `list --json`'s `seat`/`kind` fields remain unchanged for wire compatibility.
- **Channel:** a cross-project team/workstream workspace (`sminos_channels.py`) with its own roster, shared log, optional lead, and machine pool.

## Progress

- [x] (2026-12-18) Redesign direction approved by owner; PR #877 closed and `t131` withdrawn; Phase 2 naming (`AgentRegistry`) and stop tool (`StopThread`) settled.
- [ ] Approved Phase 1 baseline commit and architectural spec review folded.
- [ ] Phase 1 implementation, acceptance checks, whole-branch review, and PR open.

## Architecture & Binding Commitments

### C1. Retired CLI surface vs. preserved internal contracts

| Surface | Status | Reason |
|---|---|---|
| `seat add`, `fill`, `resume`, `reply`, `wake` | **Removed** from parser, help, skills, and guide | Legacy board-pipeline slot/wait era. Threads spawn directly, auto-wake on message, and restart via `halt` + `say`. |
| `spawn --wait`, `--no-wait`, `--role`, `--vm-project`, `--vm-confirmed` | **Removed** from parser and docs | Spawns are always async; auto-derive replaces `--role`; VM creation belongs in `devcloud`. |
| `spawn --on new` | **Refused** with clear directions to `devcloud vm up --enroll` | Host provisioning is orthogonal to session spawning (owner's ruling). `--on <existing-vm>` and `--asked-from` remain temporarily until Phase 3's hub RPC replaces `sminos_on.py`. |
| `send` | **Hidden compatibility verb** (`_PublicChoices`, omitted from `help`/`SKILL.md`/`guide`) | Installed `MAWS` (`src/services/peers/send.ts`) invokes `sminos send --session <uuid> -- <uuid> <text>` and parses `id: <msg_id>`. Also preserves `codex:<id\|name>` queue sends. Any other `sminos send` call (including `--wait`, which is dropped) exits 2 pointing to `sminos say --to`. |
| `spawn --permission-mode`, `--stamp` | **Hidden internal flags** (omitted from agent-facing help/SKILL.md) | `sminos_rpc.py` passes `--permission-mode=<ceiling>` and `--stamp=rpc_nonce=<op>` for the desk's remote spawn RPC and at-most-once reconciliation. |
| `chat` | **Kept** (CLI-only) | Still needed to read untagged `--log` notes, `--host` summaries, and prior channel history before joining. |
| `$SMINOS_HOME/seats/` layout, `list --json` schema (`kind`, `seat`), `sminos/types/*`, `say --notice --pools` exit codes, `who --thread` | **Unchanged** | Pinned by MAWS (`wire-manifest.json`, `src/services/peers/service.ts`, `held.schema.json`), `devcloud` (`notices.py`, `owned.py`), `task` (`claiming.py`), and older sminos copies (`test-older-cli.sh`). |

- **`sminos_tui.py`** replaces its `sminos send` invocation with `sminos say --to` (or addressed `say`) and drops `sminos fill` hints.
- **`sminos/hooks/mods/backticks.tsx`** updates its refusal guidance to drop retired verbs (`send`, `resume`, `fill`) while continuing to guard active verbs (`say`, `spawn`, `steer`, `compact`, plus hidden `send` if typed).

### C2. `sminos spawn` — optional alias, channel inheritance, `--agent`, and sminos-managed worktrees

1. **Optional alias:**
   - Two forms: `sminos spawn <task|-> [flags]` (1 positional — alias auto-generated, including `sminos spawn - <<'EOF'` on stdin) or `sminos spawn <alias> <task|-> [flags]` (2 positionals — explicit alias, preserving compatibility with `sminos_rpc.py`, `sminos_on.py`, and scripts). Also accept `--alias <name>` as an explicit alternative when passing 1 positional (conflicting explicit positional alias + `--alias` is a usage error).
   - Auto-generated alias: derived as a valid slug from `--brief` if provided, else from the opening words of `<task>` (fallback `thread-<hex>`), disambiguated against existing active threads in the project so it never collides with a live thread. Background `derive` refines the session name later as usual.
   - Refusing a live alias points to `sminos say --to @<alias>` (never `send` or `resume`).
2. **Default channel inheritance:**
   - `--channel <ch>` (repeatable): explicit placement, identical to existing `EN.G2` semantics (refuses before launch on unknown/uncarried/unserved channel).
   - `--no-channel`: explicit opt-out, places in no channel (mutually exclusive with `--channel`: usage error if both passed).
   - Default (neither `--channel` nor `--no-channel`, from a session with `CLAUDE_CODE_SESSION_ID`, for local spawn or `--on <vm>`, never `--asked-from` or desk `sminos_rpc` spawns):
     - Read the spawner's current channels (`sminos_channels.channels_of(sid)`).
     - **0 channels:** no placement.
     - **1 channel:** inherit that channel by default when this machine is enrolled, carries the channel, and its kept welcome advertises `channels`. If enrollment/carriage/welcome does not support placement, proceed with the local spawn unplaced and print a one-line note on stderr explaining why the channel was not inherited (never failing an ordinary local spawn solely because of implicit inheritance).
     - **2+ channels:** do not auto-place; spawn unplaced and print a one-line note listing the spawner's channels so the caller can pass `--channel <name>` explicitly.
3. **`--agent <name>`:** optional flag passed through to `claude --bg --agent <name>` (and carried across `--on <vm>`), preparing `spawn` for Phase 2's `SpawnThread` without requiring a second CLI revision. Validated against flag injection (must not start with `-`, no control chars/whitespace).
4. **Sminos-managed worktrees (`sminos_worktrees.py`):**
   - Salvaged cleanly from PR #877 (without the retired `fill` restore path).
   - `sminos spawn --worktree <name>` creates `<main checkout>/.claude/worktrees/<safe_name>` on branch `worktree-<safe_name>` (reusing an existing worktree on that branch, never resetting an existing branch, applying `worktree.baseRef`, `worktree.sparsePaths`, and `worktree.symlinkDirectories` from Claude settings; falling back to engine `--worktree` only when a `WorktreeCreate` hook is configured) and launches `claude --bg` inside that worktree directory so wakes always resume inside the worktree (#89).
   - `sminos retire` removes the worktree directory only when provably owned by that thread alone (all seat records and engine records read strictly), its process is confirmed stopped, and `git status --porcelain --untracked-files=all --ignored=matching` is empty; never deletes the branch.

### C3. `sminos halt` — reversible process stop

- `sminos halt <target>` accepts a single thread target (`@alias`, `@short`, `@project/alias`, or bare `<alias>` / `<short>`) on this machine.
- Refuses multi-target inputs, scopes, channels, remote threads (pointing to running on that machine until Phase 3's hub RPC), interactive/human-opened sessions, and non-seat sessions.
- Takes the thread's wake lock (`launch_hold`), verifies live process state under E5's whole evidence (`process_holds` — unreadable job list is an error, never assumed stopped), stops the background process (`stop_background_turn`), and leaves the thread record `stopped` so its next message wakes it.
- Distinct from `sminos retire`, which permanently ends the thread, releases GitHub ticket claims, removes a clean owned worktree, and enforces the devcloud VM-owner guard.

### C4. `sminos say` — unified addressing (`--to`, `--broadcast`, `--log`) with opaque body

`sminos say` adds three explicit, opaque-body addressing modes where `<text>` is **never** scanned for leading `@tags` (a body starting with `@all` or `@decorator` is delivered verbatim as text):

1. **`--to <recipients>`** (repeatable, and each value may hold space-separated tokens):
   - Tokens: session tags (`@alias`, `@"a b"`, `@short`, `@alias#short`, `@project/alias`, `@channel/alias`), `@all`, `@<channel>/all`, scope tokens (`@org`, `@here`, `@project:<p>`, `@machine:<m>`, `@state:<w>`), and log tokens (`@log`, `@log:<channel>`).
   - Incompatible with `--in`, `--broadcast`, `--log`, `--notice`, `--pools`, or CLI selector flags (usage error).
   - Groups resolved recipients by destination log, emits one outcome line per recipient/refusal. Exit 0 when all recipients succeeded, exit 5 (`EXIT_PARTIAL`) when something was recorded and another recipient was refused or uncertain; when nothing was recorded, prints `nothing was sent` as the last stdout line and exits non-zero.
   - Accepts `--require-session` (for Phase 2's mod so a missing `CLAUDE_CODE_SESSION_ID` is refused rather than speaking as the operator); without it, speaks as the calling session when `CLAUDE_CODE_SESSION_ID` is set or as the operator from a terminal/TUI.
2. **`--broadcast`**:
   - Broadcasts an opaque body to live sessions (excluding the caller):
     - `--broadcast` alone → live members of caller's project (refused in a machine project, as `@all` is).
     - `--broadcast --in <channel>` → live members of that channel.
     - `--broadcast` combined with selector flags (`--org`, `--here`, `--project`, `--machine`, `--state`) → live sessions matching that selector (cannot combine with `--in` for a channel).
3. **`--log`**:
   - Records an untagged note in the caller's project log (or `--in <channel>`), waking no one, with an opaque body.
4. **Backwards compatibility & thin CLI (`sminos_thin.py` / `sminos_executor.py`):**
   - When none of `--to`, `--broadcast`, `--log` is passed, existing inline `@tag`, selector-flag, `--in`, `--notice`, `--pools`, and `--exit-held` behavior stays unchanged so running devcloud VMs, `task`, and scripts keep working.
   - `say` is served by `sminos_executor.py` (`VERBS = ("say", "who", "list", "record")`). Every new `say` mode must work identically under both the thin executor (`SMINOS_THIN=1`) and direct execution (`SMINOS_THIN=0`), without introducing import-time globals or ancestry reads that break `test_thin.py`.

### C5. `sminos find` — scope-filtered semantic search

- `sminos find` accepts `list`'s scope filters: `--org`, `--here`, `--project P,..`, `--machine M,..`, `--state W,..`, `--channel CH` (repeatable), plus existing `--all` and `--json`.
- With no scope filter, defaults to `--org` (preserving existing behavior).
- With any scope filter, `find_corpus()` restricts candidate `(project, member)` pairs to the matching scope (combining filters with AND, matching `list`'s semantics; `--channel` restricts to members in any named channel; `--state` narrows states, including stopped/ended when named) before building the corpus prompt and checking `FIND_PROMPT_MAX`.
- Never returns the caller's own session or thread.

### C6. Docs, skill, guide, and doctrine

- Update `sminos.py` docstring (`sminos help`), `sminos/skills/sminos/SKILL.md`, `sminos/skills/sminos/references/spawn-preamble.md`, `sminos/README.md`, and `guide_text()` to reflect the cleaned CLI: thread-first model, channels as team/workstream workspaces, `say --to`/`--broadcast`/`--log`, `halt` vs `retire`, `find` with scope filters, optional alias + channel inheritance on `spawn`, and the softened "What gets a session" rule (work that must persist OR needs ongoing human interaction).
- Update `devcloud/CLAUDE.md` and `devcloud/README.md` to remove claims that `sminos spawn --on new` invokes `devcloud vm up` (leaving `devcloud vm up --enroll` itself intact).
- Bump plugin versions with `scripts/bump-version.sh` (`--plugin sminos`, and any other plugin whose shipped files change).

### C7. Scope boundaries (explicitly NOT in Phase 1)

- No new mod tools (`SpawnThread`, `Message`, `ListEnv`, `AgentRegistry`, `SearchSessions`, `StopThread`) and no `bridge-agent-ops.tsx` `peer-tell` / `@log/sid.aid` subagent addressing (Phase 2).
- No MAWS or hub protocol changes, and no removal of `sminos_on.py`'s `--on <existing-vm>` / `--asked-from` path yet (Phase 3).
- No changes to `sminos-dianosis`'s event-driven daemon/uplink rollback levers or soak behavior (`sminos_loop.py`, `sminos_projection.py`, `sminos_members.py`, `sminos_uplink.py`, `sminos_feed.py`).

### Architectural Notes / Pitfalls (provisional)

- **Existing tests using `seat add` / `send` / `fill` / `resume` as fixtures:** Dozens of tests in `sminos/tests/` (`run-sminos-tests.sh`, `test_threads*.py`, `test_wake*.py`, `test_channels*.py`, `test-guide.sh`, `test-join.sh`, `test-sync.sh`, `test-who.sh`, etc.) call `sminos seat add` or `sminos send` merely to seed a fake seat record or trigger a wake. Delete tests whose sole purpose was testing retired verbs (`seat add`, `fill`, `resume`, `reply`, `wake`, `--on new` VM creation), and migrate fixture calls in tests of *kept* behavior (`list`, `status`, `retire`, `wake`, `channels`, `who`, `guide`, `sync`, `send --session`) to a small shared fixture helper or `spawn` / `say --to`. Keep `test_reply.py`'s tests of `transcript_reply` / `turn_end` if `transcript_reply` is still used internally (check callers first — `sminos_tui.py` reads `reply_text`).
- **Executor globals (`test_thin.py`):** `sminos_executor.py` imports `sminos` once and forks per call. Any new module-level mutable state (like `SAY_TO`) must be reset cleanly per call (or passed as local state rather than a global!) and never read env vars at import time.
- **`test_channels_spawn.py`'s `SameAsBase`:** compares `spawn`'s parser against a historical merge base — update it to reflect the intentionally cleaned `spawn` flags rather than preserving retired flags.
- **`sminos_on.py` and `sminos-on-devcloud` gate:** `.github/ci-kit.yml`'s `sminos-on-devcloud` gate runs `sminos/tests/test_on.py && sminos/tests/test_vm_info.py`. Ensure both pass cleanly after removing `--on new` / `--vm-project` / `--vm-confirmed` from `sminos_on.py`.
- **`sminos_worktrees.py` salvage:** Reference `git show worktree-sminos-agent-tools:sminos/skills/sminos/scripts/sminos_worktrees.py` and its tests (`test_worktrees.py` if present) — it already passed four review rounds + whole-branch `reviewer-high`, just drop the `fill`-specific restore branch.

## Acceptance & Verification

Verification bar: one focused architectural spec review (`doperpowers:adversarial-reviewer`) before implementation, plus whole-branch `doperpowers:review-code` at `high` rung (given the size of `sminos.py` and external contracts) and green `ci-gate` across all affected CI gates before PR handoff.

### Build-verifiable acceptance checks (run before review)

1. **Retired verbs & flags rejected, hidden compat intact:**
   - `sminos seat add g a`, `sminos fill s t`, `sminos resume s m`, `sminos reply s`, `sminos wake s m` each exit with usage error (exit 2); none appears in `sminos help`.
   - `sminos spawn a t --wait`, `sminos spawn a t --role r`, `sminos spawn a t --vm-project o/r`, `sminos spawn a t --vm-confirmed` each exit 2.
   - `sminos spawn a t --on new` exits non-zero with a message pointing to `devcloud vm up --enroll` and never calls `devcloud`.
   - `sminos send a "hi"` exits 2 pointing to `sminos say --to`; `sminos send --session <uuid> -- <uuid> "hi"` (MAWS compat) succeeds and prints `id: <hex>`.
2. **Spawn ergonomics (optional alias, channel inheritance, `--agent`, worktree wake & clean retire):**
   - `sminos spawn "fix parser bug"` (1 positional, no alias) spawns a thread with a valid auto-generated alias; `sminos spawn custom "fix parser bug"` and `sminos spawn --alias custom "fix parser bug"` use `custom`.
   - From a session in 1 enrolled channel: `sminos spawn "task"` inherits that channel; `sminos spawn --no-channel "task"` places in none; from a session in 2 channels, `sminos spawn "task"` places in none and notes the spawner's channels.
   - `sminos spawn --worktree wt-a "task"` creates `<main>/.claude/worktrees/wt-a` on branch `worktree-wt-a`, launches in that directory (surviving a wake), and `sminos retire` removes the directory when clean while keeping branch `worktree-wt-a` (and leaves a dirty worktree untouched with a reason).
   - `sminos spawn --agent reviewer "task"` passes `--agent reviewer` to `claude --bg`.
3. **`sminos halt` vs `sminos retire`:**
   - `sminos halt @<alias>` stops a running local background thread's process while leaving it `stopped` so a subsequent `sminos say --to @<alias> "wake"` wakes it.
   - `sminos halt` refuses interactive human sessions, scopes, and remote threads.
4. **Unified `sminos say` (`--to`, `--broadcast`, `--log`) on both direct and thin paths:**
   - `sminos say --to @<alias> "@all literal body"` delivers to `<alias>` with `@all literal body` intact (never parsed as a broadcast).
   - `sminos say --to "@a @b" "hi"` delivers to both; partial failure exits 5 (`EXIT_PARTIAL`); pre-send refusal prints `nothing was sent` last and exits non-zero.
   - `sminos say --broadcast "@foo literal"` reaches live project members (and `--broadcast --in <ch>` reaches live channel members; `--broadcast --machine <m>` reaches matching scope) with opaque body.
   - `sminos say --log "@foo literal"` records untagged without waking anyone.
   - All three forms work with `SMINOS_THIN=1` (served via `sminos_executor.py`) and `SMINOS_THIN=0`.
5. **Filtered `sminos find`:**
   - `sminos find --project <p> "question"`, `--machine <m>`, `--channel <ch>`, `--state idle`, `--here`, and combined filters narrow the corpus passed to the model (verified against `fake_claude.py`) and never include the caller.
6. **Test suites & CI gates:**
   - Focused unit/integration tests pass locally (`test_on.py`, `test_vm_info.py`, `test_find.py`, `test_channels_spawn.py`, `test_send_session.py`, `test_thin.py`, `test_stdin_bodies.py`, `test_tui_pending_send.py`, new tests for CLI cleanup, worktrees, halt, say `--to`/`--broadcast`/`--log`, filtered `find`).
   - `ci-gate` is GREEN on the final committed HEAD across all triggered gates (`sminos`, `sminos-suites-a..d`, `sminos-channels`, `sminos-on-devcloud`, `sminos-idle`, `sminos-mods`, `mods-types`, `devcloud-unit`, `task`, `version-bump`, `repo-checks`, `shell-lint`).

## Outcomes & Retrospective

Pending.
