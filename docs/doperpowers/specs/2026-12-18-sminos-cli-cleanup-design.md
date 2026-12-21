# Sminos CLI Cleanup — Architecture & Acceptance Spec

## Purpose

Condense and modernize the `sminos` CLI around a single thread-first mental model and orthogonal host management before building the new sminos mod tools (Phase 2) and unified hub/MAWS remote-host transport (Phase 3).

After this change, an agent or human using `sminos` sees one clean set of verbs:
- **`sminos spawn`** always creates a fresh persistent thread (alias optional, always async, inheriting the spawner's channel when in exactly one, with sminos-managed worktrees that survive wakes). It never implicitly refills an existing stopped or retired thread, and it no longer creates cloud VMs (`--on new` is gone; host provisioning stays strictly in `devcloud`).
- **`sminos say`** is the single messaging verb (`--to` for individual targets only, `--broadcast` for live-session broadcasts, `--log` for untagged notes — all with an opaque message body, plus backwards-compatible inline `@tag` support for existing callers). Legacy `seat add`, `fill`, `resume`, `reply`, `wake`, and agent-facing `send` are gone.
- **`sminos halt`** stops a local background thread's running process (after verifying wake eligibility so the next message can restart it, and confirming absence after stop), distinct from **`sminos retire`** (permanent end, clean managed worktree removal, ticket release).
- **`sminos find`** accepts `list`'s scope filters (`--org`, `--here`, `--project`, `--machine`, `--state`, `--channel`, `--all`) so semantic Haiku search narrows its project-member corpus before spending tokens.

How to see it working: run `sminos help` (no legacy seat/fill/resume/reply/send/`--on new`/`--wait`/`--role`), spawn a thread with `sminos spawn "do X"` without specifying an alias from inside a single-channel session and verify it gets an opaque handle and inherits that channel, message it with `sminos say --to @<short> "@all is literal text"`, halt it with `sminos halt @<short>` and wake it again with `say --to`, filter `sminos find --project <p> "question"`, and confirm `sminos spawn --on new` is refused with directions to `devcloud vm up --enroll`.

**Context in the 3-phase redesign (advisory, captured for continuity):**
- **Phase 1 (this spec, `doperpowers`):** CLI cleanup, dropping `spawn --on new`, `sminos_worktrees.py`, `sminos halt`, `say --to`/`--broadcast`/`--log`, `find` scope filters, and softened "What gets a session" doctrine.
- **Phase 2 (next spec, `doperpowers`):** Dedicated sminos mod tools — keep native `Agent` for subagents (with `tool.describe` pointer) and add eager `SpawnThread`; replace `SendMessage` with our own tool (opaque body, multi-recipient, broadcast/log params, `"parent"` and sibling subagent messaging, `peer-tell` subagent revival); add deferred `ListEnv`, `AgentRegistry` (replacing `ListAgents`), `SearchSessions` (backed by filtered `find`), and one deferred `StopThread` (`halt` / `retire` / `"self"` at `tool.run` behind the auto-mode classifier). Single `Agent` replacement is deferred until MAWS / mod TUI is the primary UI.
- **Phase 3 (cross-repo spec, `MAWS` + `doperpowers`):** Unified hub/MAWS transport — real online/spawnable host presence for `ListEnv`, authenticated confidential at-most-once hub RPC for agent-initiated remote `spawn`, `halt`, and `retire` across both Macs and devcloud VMs, then retiring `sminos_on.py` (`--on <vm>` and `--asked-from`).

Terms:
- **Thread:** a persistent Claude session tracked by sminos (`sminos_threads.py`) that outlives its process and wakes when addressed. What older docs called a "seat" is a spawned thread; internal `$SMINOS_HOME/seats/` storage, `list --json`'s `seat`/`kind` fields, and `spawn`'s `seat spawned:` stdout banner remain unchanged for wire compatibility.
- **Channel:** a cross-project team/workstream workspace (`sminos_channels.py`) with its own roster, shared log, optional lead, and machine pool.

## Progress

- [x] (2026-12-18) Redesign direction approved by owner; PR #877 closed and `t131` withdrawn; Phase 2 naming (`AgentRegistry`) and stop tool (`StopThread`) settled.
- [x] (2026-12-18) Approved Phase 1 baseline (`33ae00642`); architectural spec review (`doperpowers:adversarial-reviewer`) folded.
- [ ] Phase 1 implementation, acceptance checks, whole-branch review, and PR open.

## Architecture & Binding Commitments

### C1. Retired CLI surface vs. preserved external contracts

| Surface | Status | Reason |
|---|---|---|
| `seat add`, `fill`, `resume`, `reply`, `wake` | **Removed** from parser, help, skills, and guide | Legacy board-pipeline slot/wait era. Threads spawn fresh, auto-wake on message, and restart via `halt` + `say`. |
| `spawn --wait`, `--no-wait`, `--role`, `--vm-project`, `--vm-confirmed` | **Removed** from parser and docs | Spawns are always async; auto-derive replaces `--role`; VM creation belongs in `devcloud`. |
| `spawn --on new` | **Refused** (exit 2) pointing to `devcloud vm up --enroll` | Host provisioning is orthogonal to session spawning (owner's ruling). `--on <existing-vm>` and `--asked-from` remain temporarily until Phase 3's hub RPC replaces `sminos_on.py`. |
| `send` | **Hidden compatibility verb** (`_PublicChoices`, omitted from `help`/`SKILL.md`/`guide`) | Installed `MAWS` (`src/services/peers/send.ts`, `classifySend`) invokes `sminos send --session <uuid> -- <uuid> <text>` and requires exact stdout/stderr shapes: recognized sent/recorded/held status lines, final 8-lowercase-hex `id: <hex>` line, and exit 4 + stderr prefixes for no-write refusals. Also preserves `codex:<id\|name>` queue sends. Any other `sminos send` call (and `--wait`, which is removed) exits 2 pointing to `sminos say --to`. |
| `spawn` stdout banner (`seat spawned: <group>/<alias>  [<short> / <uuid>]  status=...`) | **Frozen** | Parsed by `MAWS` deployment guard (`apps/desk-hub/deploy/vm/production.sh`), `endpoint-items.ts`, and `sminos_rpc.py` (`SEAT_RE`). |
| `spawn --permission-mode`, `--stamp` | **Hidden internal flags** (omitted from agent-facing help/SKILL.md) | `sminos_rpc.py` passes `--permission-mode=<ceiling>` and `--stamp=rpc_nonce=<op>` for the desk's remote spawn RPC and at-most-once reconciliation. |
| `chat` | **Kept** for the human and sminos maintenance; no agent-facing text names it (2026-12-22) | A message to a session reaches it by itself, a compaction's summary carries what it read, and what others must know is told to them or written in a document. |
| `$SMINOS_HOME/seats/` layout, `list --json` schema (`kind`, `seat`), `sminos/types/*`, `say --notice --pools` exit codes, `who --thread` | **Unchanged** | Pinned by MAWS (`wire-manifest.json`, `src/services/peers/service.ts`, `held.schema.json`), `devcloud` (`notices.py`, `owned.py`), `task` (`claiming.py`), and older sminos copies (`test-older-cli.sh`). |

- **`sminos_tui.py`** replaces its `sminos send` invocation with `sminos say --to @<ref> -` (passing message text on stdin so leading `-` or literal `-` never collide with flags) and drops `sminos fill` hints.
- **`sminos/hooks/mods/backticks.tsx`** updates its refusal guidance to drop retired verbs (`send`, `resume`, `fill`) while continuing to guard active verbs (`say`, `spawn`, `steer`, `compact`, plus hidden `send` if typed).

### C2. `sminos spawn` — fresh thread identity, optional alias, channel inheritance, `--agent`, and managed worktrees

1. **Always a fresh thread identity (never an implicit refill):**
   - `sminos spawn` always creates a brand-new thread (`seat_id=None`), never refills a stopped, gone, or retired seat. Reusing a halted/stopped seat's record would retire the conversation `say` should wake and silently inherit its thread id and old channel set (even under `--no-channel`).
   - Under the `(group, alias)` lifecycle lock: if ANY retained seat record in `group` holds `alias` (live, stopped, gone, or retired) or any live/stopped human-opened thread in the project holds `alias`, an explicit alias is refused (exit 4): for live/stopped threads, naming an unambiguous `@<project>/<short>` (or `@<short>`) address to message/wake it; for retired/gone seats, directing the caller to choose another alias or run `sminos remove` first.
2. **Optional alias without leaking private task text:**
   - Two forms: `sminos spawn <task|-> [flags]` (1 positional — alias auto-generated, including `sminos spawn - <<'EOF'` on stdin) or `sminos spawn <alias> <task|-> [flags]` (2 positionals — explicit alias, preserving compatibility with `sminos_rpc.py`, `sminos_on.py`, and scripts). Also accept `--alias <name>` when passing 1 positional (both explicit positional alias and `--alias` is a usage error).
   - Auto-generated alias: never derived from `<task>` (which `public_seat()` intentionally omits from model-facing listings, whereas `joined` publishes the alias and `charge_naming` excludes seats). If `--brief` (already published as the public `in-charge` line) is given, derive a short slug from `--brief` plus a 4-hex random suffix; otherwise generate an opaque handle `thread-<6-hex>`. Disambiguate against all retained seat records and project members on this machine so it never collides locally (and the random suffix avoids colliding with an existing stopped seat even when forwarded over `--on <vm>` to an older VM). The alias stays stable while background `derive` populates the thread's public `works on:` line and summary.
3. **Default channel inheritance:**
   - `--channel <ch>` (repeatable): explicit placement, identical to existing `EN.G2` semantics (refuses before launch on unknown/uncarried/unserved channel).
   - `--no-channel`: explicit opt-out, places in no channel (mutually exclusive with `--channel`: usage error if both passed).
   - Default (neither `--channel` nor `--no-channel`, from a session with `CLAUDE_CODE_SESSION_ID`, for local spawn or `--on <vm>`, never `--asked-from` or desk `sminos_rpc` spawns):
     - Read the spawner's current channels (`sminos_channels.channels_of(sid)`).
     - **0 channels:** no placement.
     - **1 channel:** inherit that channel by default when this machine is enrolled, carries the channel, and (for local spawn) its kept welcome advertises `channels`. If enrollment/carriage/welcome does not support placement, proceed with the spawn unplaced and print a one-line note on stderr explaining why the channel was not inherited (never failing an ordinary spawn solely because of implicit inheritance).
     - **2+ channels:** do not auto-place; spawn unplaced and print a one-line note listing the spawner's channels so the caller can pass `--channel <name>` explicitly.
4. **`--agent <name>`:** optional flag passed through to `claude --bg --agent <name>` (and carried across `--on <vm>` only when specified, preserving compatibility with older VMs). Validated against flag injection (must not start with `-`, no whitespace or control characters). Already preserved across wakes by `sminos_threads.LAUNCH_OPTIONS`.
5. **Sminos-managed worktrees (`sminos_worktrees.py`):**
   - Salvaged from PR #877 (without the retired `fill` restore path) and hardened for exclusive ownership:
   - `sminos spawn --worktree <name>` acquires a per-worktree lock (`worktree-<sha256(realpath)>`), creates `<main checkout>/.claude/worktrees/<safe_name>` on branch `worktree-<safe_name>` (reusing an existing worktree on that branch, never resetting an existing branch, applying `worktree.baseRef`, `worktree.sparsePaths`, and `worktree.symlinkDirectories` from Claude settings; falling back to engine `--worktree` only when a `WorktreeCreate` hook is configured), records `worktree_managed: true` on the seat record only when sminos freshly created the checkout (`false` when reusing a pre-existing checkout), and launches `claude --bg` inside that worktree directory so wakes always resume inside it (#89).
   - `sminos retire` acquires the same per-worktree lock across ownership checks and removal (preventing concurrent spawns from landing in the checkout), and removes the worktree directory **only** when all hold:
     1. `worktree_managed` is explicitly `True` (a pre-existing checkout or older record without positive provenance is never removed);
     2. strict read of **both** `$SMINOS_HOME/seats/` and `$SMINOS_HOME/threads/` (including stopped human-opened threads) finds zero unreadable records and zero other non-ended seats or threads whose `cwd` / `launch.cwd` is inside or equal to the worktree (or shares the same `(main_root, worktree)`);
     3. the thread's process is confirmed stopped (`process_holds` readable and `False`);
     4. the checkout is registered on its expected branch, unlocked, and `git status --porcelain --untracked-files=all --ignored=matching` is empty.
     The branch is never deleted; any uncertainty leaves the worktree in place with a line explaining why.

### C3. `sminos halt` — wake-safe reversible process stop

- `sminos halt <target> [--force]` accepts a single thread target (`@alias`, `@short`, `@project/alias`, or bare `<alias>` / `<short>`) on this machine.
- Refuses multi-target inputs, channels, remote threads (pointing to running on that machine until Phase 3's hub RPC), interactive/human-opened sessions, and non-seat sessions.
- Under the thread's wake lock (`launch_hold(t["thread"])`):
  1. Verifies current-session ownership and process state under E5's whole evidence (`process_holds` — unreadable job list fails non-zero, never assumed stopped; already stopped prints so and exits 0).
  2. Unless `--force` is given, verifies wake eligibility via `wake_refusal(t["thread"], m.session)` (record present, session still current, not ended, no blocking open entry, wakeable permission mode / dir / transcript, not inside a previous wake's `starting` grace) so `halt` never strands a thread that the next message could not wake.
  3. Stops the background process (`stop_background_turn`), then freshly re-reads `process_holds(m.session)` and confirms `(held is False and readable is True)` before reporting success; if the process is still present or unreadable, exits non-zero without claiming it stopped.
  4. Leaves the thread record `stopped` so its next message wakes it.
- Preserve the stop-safety test cases from `test_wake_verbs.py` when retiring `resume`.
- Distinct from `sminos retire`, which permanently ends the thread, releases GitHub ticket claims, removes a clean managed worktree, and enforces the devcloud VM-owner guard.

### C4. `sminos say` — unified opaque-body addressing (`--to`, `--broadcast`, `--log`)

`sminos say` adds three explicit, opaque-body addressing modes where `<text>` is **never** scanned for leading `@tags` (a body starting with `@all` or `@decorator` is delivered verbatim as text; channel speaks set `body_only` so `leading_run`/`split_text` never touch the body and `--log` never routes to `lead_of`):

1. **`--to <recipients>`** (repeatable, and each value may hold space-separated session tags):
   - Accepts **only individual session tags** (`@alias`, `@"a b"`, `@short`, `@alias#short`, `@project/alias`, `@channel/alias`). Never interprets `@all`, `@org`, `@here`, `@log`, `@project:...`, `@machine:...`, or `@state:...` as broadcast/scope/log keywords — so an existing session named `org`, `here`, or `log` can never accidentally trigger a fleet-wide broadcast.
   - Incompatible with `--in`, `--broadcast`, `--log`, `--notice`, `--pools`, or CLI selector flags (exit 2 usage error).
   - Groups resolved recipients by destination log, emits one outcome line per recipient/refusal.
   - **Retry-safe outcome boundary:** every successful `log_append` — both numbered (`seq is not None`) and durably queued (`seq is None`, as on a fresh enrollment for an operator/TUI write) — counts as an accepted write. Exit 0 when all recipients succeeded; exit 5 (`EXIT_PARTIAL`) when at least one write was accepted and another recipient failed, was refused, or had an uncertain outcome; emit `nothing was sent` as the last stdout line **only** when zero writes were accepted (never after a queued `seq=None` write, and never on thin CLI's post-`go` lost-connection `EXIT_UNKNOWN`).
   - Accepts `--require-session` (for Phase 2's mod so missing `CLAUDE_CODE_SESSION_ID` fails closed rather than speaking as the operator); without it, speaks as `kind="say"` when `CLAUDE_CODE_SESSION_ID` is set or `kind="human"` from a terminal/TUI.
2. **`--broadcast`**:
   - Broadcasts an opaque body to live sessions (excluding the caller):
     - `--broadcast` alone → live members of caller's project (refused in a machine project, as `@all` is).
     - `--broadcast --in <channel>` → live members of that channel (cannot combine with selector flags).
     - `--broadcast` with selector flags (`--org`, `--here`, `--project`, `--machine`, `--state`) → live sessions matching that selector, using `list`'s exact semantics (union within the machine dimension `--here` ∪ `--machine` prefixes; intersection across project × machine × state dimensions).
3. **`--log`**:
   - Records an untagged note in the caller's project log (or `--in <channel>`, bypassing channel `lead_of` even from a terminal), waking no one, with an opaque body.
4. **Backwards compatibility & thin CLI (`sminos_thin.py` / `sminos_executor.py`):**
   - When none of `--to`, `--broadcast`, `--log` is passed, existing inline `@tag`, selector-flag, `--in`, `--notice`, `--pools`, and `--exit-held` behavior stays unchanged so running devcloud VMs, `task`, and scripts keep working.
   - `say` is served by `sminos_executor.py` (`VERBS = ("say", "who", "list", "record")`). Every new `say` mode must work identically under both the thin executor (proven served via `SMINOS_THIN_TRACE`, not silent fallback) and direct execution (`SMINOS_THIN=0`), without leaking per-call state across forked/in-process runs or breaking `test_thin.py`.

### C5. `sminos find` — scope-filtered semantic search

- `sminos find` accepts `list`'s scope filters: `--org`, `--here`, `--project P,..`, `--machine M,..`, `--state W,..`, `--channel CH` (repeatable), plus existing `--all` and `--json`.
- With no scope filter, defaults to `--org` (preserving existing behavior).
- `find` searches **project members only** (intentionally excluding unprojected loose sessions, which have no project or derived summary corpus).
- Filter semantics match `row_matches` (`sminos list`): **union** within the machine dimension (`--here` ∪ `--machine` prefixes), **intersection** across dimensions (projects ∩ machines ∩ channels ∩ states). `--state` reveals any state it explicitly names (including `retired`); `--all` adds retired and ended rows.
- Filtering runs **before** constructing the prompt entries and enforcing `FIND_PROMPT_MAX`, so narrowing scope lets searches succeed on large orgs that would otherwise exceed budget.
- Never returns the caller's own session or thread.

### C6. Docs, skills, guide, and doctrine

- Update `sminos.py` docstring (`sminos help`), `sminos/skills/sminos/SKILL.md`, `sminos/skills/sminos/references/spawn-preamble.md`, `sminos/README.md`, and `guide_text()` to reflect the cleaned CLI: thread-first model, channels as team/workstream workspaces, `say --to`/`--broadcast`/`--log`, `halt` vs `retire`, `find` with scope filters, optional alias + channel inheritance on `spawn`, and the softened "What gets a session" rule (work that must persist OR needs ongoing human interaction).
- Update `devcloud/skills/vm/SKILL.md` (shipped skill!), `devcloud/CLAUDE.md`, and `devcloud/README.md` to teach the orthogonal two-step VM workflow (`devcloud vm up --enroll` with devcloud's own `--confirmed` cap rule, then `sminos spawn --on <vm>`), removing all `--on new`, `--vm-project`, and `--vm-confirmed` instructions.
- Bump versions with `scripts/bump-version.sh` for both `sminos` and `devcloud` (since `devcloud/skills/vm/SKILL.md` is a shipped file).

### C7. Scope boundaries (explicitly NOT in Phase 1)

- No new mod tools (`SpawnThread`, `Message`, `ListEnv`, `AgentRegistry`, `SearchSessions`, `StopThread`) and no `bridge-agent-ops.tsx` `peer-tell` / `@log/sid.aid` subagent addressing (Phase 2).
- No MAWS or hub protocol changes, and no removal of `sminos_on.py`'s `--on <existing-vm>` / `--asked-from` path yet (Phase 3).
- No changes to `sminos-dianosis`'s event-driven daemon/uplink rollback levers or soak behavior (`sminos_loop.py`, `sminos_projection.py`, `sminos_members.py`, `sminos_uplink.py`, `sminos_feed.py`).

### Architectural Notes / Pitfalls (provisional)

- **Existing tests using `seat add` / `send` / `fill` / `resume` as fixtures:** Dozens of tests in `sminos/tests/` (`run-sminos-tests.sh`, `test_threads*.py`, `test_wake*.py`, `test_channels*.py`, `test-guide.sh`, `test-join.sh`, `test-sync.sh`, `test-who.sh`, etc.) call `sminos seat add` or `sminos send` merely to seed a fake seat record or trigger a wake. Delete tests whose sole purpose was testing retired verbs (`seat add`, `fill`, `resume`, `reply`, `wake`, `--on new` VM creation), preserve stop-safety tests from `test_wake_verbs.py` against `halt`, and migrate fixture calls in tests of *kept* behavior (`list`, `status`, `retire`, `wake`, `channels`, `who`, `guide`, `sync`) to a small shared fixture helper or `spawn` / `say --to`. Keep `test_reply.py`'s tests of `transcript_reply` / `turn_end` if `transcript_reply` stays internal (check callers — `sminos_tui.py` reads `reply_text`).
- **Executor globals (`test_thin.py`):** `sminos_executor.py` imports `sminos` once and forks per call. Any new per-call state must reset cleanly per call (or be passed as local state) and never read env vars at import time.
- **`test_channels_spawn.py`'s `SameAsBase`:** compares `spawn`'s parser against a historical merge base — update it to match the intentionally cleaned `spawn` flags rather than preserving retired flags.
- **`sminos_on.py` and `sminos-on-devcloud` gate:** `.github/ci-kit.yml`'s `sminos-on-devcloud` gate runs `sminos/tests/test_on.py && sminos/tests/test_vm_info.py`. Both must pass cleanly after removing `--on new` / `--vm-project` / `--vm-confirmed`.

## Acceptance & Verification

Verification bar: one focused architectural spec review (`doperpowers:adversarial-reviewer`, folded above) before implementation, plus whole-branch `doperpowers:review-code` at `high` rung and green `ci-gate` across all triggered CI gates before PR handoff.

### Build-verifiable acceptance checks (run before review)

1. **Retired verbs & flags rejected; MAWS & external contracts intact:**
   - `sminos seat add g a`, `sminos fill s t`, `sminos resume s m`, `sminos reply s`, `sminos wake s m` each exit 2; none appears in `sminos help`.
   - `sminos spawn a t --wait`, `sminos spawn a t --role r`, `sminos spawn a t --vm-project o/r`, `sminos spawn a t --vm-confirmed` each exit 2.
   - `sminos spawn a t --on new` exits 2 with a message pointing to `devcloud vm up --enroll` and never calls `devcloud`.
   - `sminos send a "hi"` exits 2 pointing to `sminos say --to`; `sminos send --session <uuid> -- <uuid> "hi"` preserves MAWS `classifySend`'s exact sent/recorded/held status lines, final 8-lowercase-hex `id:` line, and exit-4 refusal prefixes (`test_send_session.py` green).
   - `sminos spawn` stdout banner retains `seat spawned: <group>/<alias>  [<short> / <uuid>]  status=...`.
2. **Spawn ergonomics (fresh thread identity, opaque auto-alias, channel inheritance, `--agent`, safe worktrees):**
   - Spawning with an explicit alias of an existing stopped, halted, live, or retired seat refuses (exit 4) rather than refilling or inheriting channels, printing an unambiguous session-qualified address for live/stopped threads.
   - `sminos spawn "secret task text"` (1 positional, no `--brief`) spawns with an opaque `thread-<hex>` alias that contains none of the task text; `sminos spawn --brief "parser cleanup" "secret task"` derives a slug from `--brief` + hex suffix; `sminos spawn - <<'EOF'` reads task from stdin.
   - From a session in 1 enrolled channel: `sminos spawn "task"` inherits that channel; `sminos spawn --no-channel "task"` places in none; from a session in 2 channels, `sminos spawn "task"` places in none and notes the spawner's channels.
   - `sminos spawn --worktree wt-a "task"` creates `<main>/.claude/worktrees/wt-a` on `worktree-wt-a` with `worktree_managed=True`, launches inside it (surviving a wake), and `sminos retire` removes it only when clean, managed, unlocked, process confirmed stopped, and no other seat OR stopped human-opened thread uses it (verified under the per-worktree lock), keeping branch `worktree-wt-a`. Pre-existing worktrees (`worktree_managed=False`) and dirty worktrees are left in place.
   - `sminos spawn --agent reviewer "task"` passes `--agent reviewer` to `claude --bg` and rejects flag-like `--agent -x`.
3. **`sminos halt` wake-safety & post-stop confirmation:**
   - `sminos halt @<alias>` stops a wakeable local background thread, confirms fresh readable absence (`process_holds == (False, True)`), and leaves it `stopped` so `sminos say --to @<alias> "wake"` wakes it.
   - `sminos halt` refuses non-wakeable threads (e.g., `plan`/`default` mode, missing cwd, open entry, `starting` grace) unless `--force` is given; refuses interactive human sessions and remote threads; fails non-zero if post-stop check still sees a process or cannot read the job list.
4. **Unified `sminos say` (`--to`, `--broadcast`, `--log`) on both direct and thin paths:**
   - `sminos say --to @<alias> "@all literal body"` delivers to `<alias>` with `@all literal body` intact; an alias named `org` or `log` reached via `say --to @org` delivers ONLY to that session (never broadcasts or logs).
   - `sminos say --to "@a @b" "hi"` delivers to both; partial failure exits 5 (`EXIT_PARTIAL`); pre-send refusal with zero writes prints `nothing was sent` last; a durably queued `seq=None` write (or mixed queued + refused) never prints `nothing was sent`.
   - `sminos say --broadcast "@foo literal"` reaches live project members; `--broadcast --in <ch>` reaches live channel members; `--broadcast --here --machine <m>` unions machine filters and intersects across dimensions; all keep body opaque.
   - `sminos say --log "@foo literal"` (and `--log --in <ch>` even from a terminal) records untagged without waking anyone or routing to channel lead.
   - All three forms work identically under direct execution (`SMINOS_THIN=0`) and thin execution (`SMINOS_THIN=1`, verified served via `SMINOS_THIN_TRACE`, not fallback).
5. **Filtered `sminos find`:**
   - `sminos find --project <p> "question"`, `--machine <m>`, `--here`, `--here --machine <remote>` (union within machine dimension!), `--channel <ch>`, `--state idle`, and cross-dimension intersections narrow the project-member corpus before checking `FIND_PROMPT_MAX` (verified against `fake_claude.py`) and never include the caller.
6. **Docs, skills, test suites & CI gates:**
   - `devcloud/skills/vm/SKILL.md`, `sminos/skills/sminos/SKILL.md`, `sminos help`, and `guide_text()` reflect the cleaned two-step VM workflow and thread-first CLI with no stale references to retired verbs or `--on new`.
   - Focused tests pass locally, and `ci-gate` is GREEN on the final committed HEAD across all triggered gates (`sminos`, `sminos-suites-a..d`, `sminos-channels`, `sminos-on-devcloud`, `sminos-idle`, `sminos-mods`, `mods-types`, `devcloud-unit`, `task`, `version-bump`, `repo-checks`, `shell-lint`).

## Outcomes & Retrospective

- **Delivered (C1–C6):**
  - Removed legacy verbs (`seat add`, `fill`, `resume`, `reply`, `wake`) and retired `spawn` flags (`--wait`, `--no-wait`, `--role`, `--vm-project`, `--vm-confirmed`, `--on new`) from parser, help, skills, guide, and dead internal handlers.
  - Hid `sminos send` behind `_PublicChoices` while preserving MAWS's `send --session <uuid>` (`classifySend`) and `codex:` queue paths, the frozen `seat spawned:` banner, `spawn --permission-mode`/`--stamp` for `sminos_rpc.py`, `list --json`, `sminos/types/*`, and `sminos_thin.py`/`sminos_executor.py` parity.
  - Upgraded `sminos spawn` with fresh-only thread identity (never implicitly refilling stopped/gone/retired seats), flexible 1-or-2 positional parsing with intermixed flags (`_SpawnParser`), opaque `thread-<6-hex>` or `--brief`-slug auto-aliases (never reading `<task>`), default single-channel inheritance with `--no-channel` opt-out (best-effort on remote `--on <vm>` pre-launch channel refusal, strict on explicit `--channel`), validated `--agent <name>` preserved on fallback wakes, and hardened sminos-managed worktrees (`sminos_worktrees.py`).
  - Added wake-safe `sminos halt <target> [--force]` pinned strictly to the originally resolved session and canonical thread record, confirming fresh readable absence after stop.
  - Unified opaque-body messaging onto `sminos say --to`, `--broadcast`, and `--log` (plus `--require-session`) across both direct and thin-executor paths (`SMINOS_THIN_TRACE` verified), with independent channel target resolution, per-split/per-recipient error isolation, remote read-only refusal propagation to `EXIT_PARTIAL` (5), and TUI outcome formatting (`sminos_tui.py`).
  - Added `list`-matching scope filters (`--org`, `--here`, `--project`, `--machine`, `--state`, `--channel`) to `sminos find` before `FIND_PROMPT_MAX`.
  - Updated `sminos/skills/sminos/SKILL.md`, `spawn-preamble.md`, `sminos/README.md`, `devcloud/skills/vm/SKILL.md`, `devcloud/CLAUDE.md`, `devcloud/README.md`, `sminos help`, `guide_text()`, and `backticks.tsx`; bumped `sminos` `1.109.0 -> 1.110.0` and `devcloud` `0.20.3 -> 0.20.4`.
- **Review & hardening notes:**
  - Four rounds of high-rung independent review (`doperpowers:reviewer-high`) caught real concurrency, provenance, and platform hazards that we fixed at the root: replacing global `git worktree list --porcelain` with direct `<common_git_dir>/worktrees/` metadata + lexical chained-symlink `_path_refused` guards (avoiding macOS TCC prompts on unrelated linked worktrees), adding private-gitdir creation tokens and pre-registration setup sentinels, APFS case-insensitive `samefile` ancestry checks, `retire --purge` non-resurrection (`create=False`) and pre-purge wake-grace snapshots, strict multi-config transcript discovery, full `refs/heads/...` symbolic-ref reads (reftable + tag collision safe), and `say --to` split/delivery/queued-readonly partial-exit propagation.
  - Pre-existing unrelated local note: `sminos/tests/engine_relocated_shape.py` fails locally against installed Claude Code 2.1.352 (skips in CI where no engine binary is installed; untouched as out of scope).
- **Next:** Phase 2 (dedicated sminos mod tools: `SpawnThread`, custom messaging tool replacing `SendMessage`, `ListEnv`, `AgentRegistry`, `SearchSessions`, `StopThread`) and Phase 3 (unified MAWS/hub remote-host presence and RPC retiring `sminos_on.py`).
