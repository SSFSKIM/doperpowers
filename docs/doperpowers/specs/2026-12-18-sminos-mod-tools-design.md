# Phase 2: Dedicated sminos Mod Tools (`SpawnThread`, `MessageAgent`, `AgentRegistry`, `ListEnv`, `SearchThreads`, `StopThread`)

## Purpose

Give Claude Code sessions first-class, structured tools for persistent thread spawning, unified agent/peer messaging, discovery, search, and lifecycle control — eliminating Bash shell-quoting hazards, inline `@tag` collisions, and engine tool workarounds — while keeping native `Agent` for short-lived subagents and native `TaskStop` / `end_run` for subagent/shell/monitor teardown.

After this change lands, in any session where the `sminos` mod loads:
- **Spawning (`SpawnThread`, deferred):** Any main session or authorized subagent can spawn a fresh persistent sminos thread (locally or onto another live enrolled machine) with structured `name`, `host`, `cwd`, `channel` (`[]` opts out of inheriting), `model`, and `effort` inputs, receiving either the new thread's `@address` immediately (with durable unacknowledged-result fallback if the turn aborts before delivery) or an `accepted` handle whose outcome arrives by message even if the calling turn is interrupted. Native `Agent` remains for subagents, its text unpointed (owner, 2026-12-20). SpawnThread's description says what it does and nothing of when to use it; when it fits is its `whenToUse` and, in the same words, the session-start guide's line (most sessions list a deferred tool by its bare name and never show the `whenToUse`), and otherwise left to the places that teach it (skills, instructions).
- **Messaging (`MessageAgent`, eager — replacing hidden `SendMessage`):** One compact two-field (`{ to, message }`), opaque-body messaging tool handles local subagents (by id, name, `"main"`, and `"parent"` so nested subagents can message their immediate parent or siblings with native `<agent-message from="...">` attribution and ended-subagent revival) as well as sminos threads, multi-recipient lists, broadcasts (`"@all"`, `"@<channel-or-project>/all"`, `"@here"`, `"@org"`), passive log notes (`"@log"`, `"@<channel>/log"`), channels (`"@<channel>/<alias>"`), and cross-session subagent delivery (`@<log>/<session-uuid>.<agentId>` via `peer-tell`, reviving ended subagents from disk with crash-safe at-most-once handoff). Native `SendMessage` is hidden from every loop via `tool.offer`.
- **Discovery & search (deferred behind `ToolSearch`):**
  - `AgentRegistry` replaces `ListAgents` (removed via `tool.list`): lists live threads/sessions, subagents (self or another thread's), channels, and `who` lookups, with every row carrying an address `MessageAgent` accepts directly.
  - `ListEnv` lists this machine, enrolled org machines, and live/non-live devcloud VMs with spawn eligibility and refusal reasons (ready for Phase 3's live hub/MAWS host presence).
  - `SearchThreads` wraps Phase 1's filtered `sminos find` (`query` + `list`-matching scope filters), distinguishing valid empty searches from invalid scope/resolution errors.
- **Stopping (`StopThread`, deferred):** One destructive tool running at `tool.run` behind PreToolUse and the auto-mode classifier exposes both wake-safe `mode: "halt"` (optional `force`) and permanent `mode: "retire"` (optional `purge`), resolving targets strictly with pinned-session lock verification and rejecting any caller-self resolution from subagents regardless of spelling.

**Context in the 3-phase redesign (advisory, captured for continuity):**
- **Phase 1 (merged in PR #906, `84821858d`):** Thread-first CLI cleanup (`sminos spawn` fresh-only + optional alias + channel inheritance + `--agent` + `sminos_worktrees.py`, `sminos halt`, `sminos say --to`/`--broadcast`/`--log`/`--require-session`, filtered `sminos find`, dropped `--on new`, softened "What gets a session" doctrine).
- **Phase 2 (this spec, `doperpowers`):** The six dedicated sminos mod tools, cross-session subagent addressing (`@<log>/<uuid>.<agentId>` + crash-safe `peer-tell`), interruption-safe thread spawn worker (`sminos_agent_threads.py`), event-driven daemon parity (`sminos_members.py` / `sminos_loop.py` / `sminos_executor.py`), SessionStart mod-aware guidance, and read-only agent `disallowedTools` updates. Single `Agent` tool replacement stays deferred until MAWS / mod TUI is the primary UI.
- **Phase 3 (next, cross-repo `MAWS` + `doperpowers`):** Unified hub/MAWS transport — live online/spawnable host presence feeding `ListEnv`, authenticated confidential at-most-once hub RPC for remote `spawn`/`halt`/`retire` across Macs and VMs, MAWS `SMINOS_REPLY_LINE` / `to-human` fold-label updates, and retiring `sminos_on.py`.

Terms:
- **Thread:** A persistent Claude session tracked by sminos (`sminos_threads.py`) that outlives its process and wakes when addressed.
- **Local subagent / teammate:** An agent loop tracked by the current Claude Code process (`$.agent.list()`).
- **Agent address:** `@<log_id>/<session-uuid>.<agentId>` (or `@<session-uuid>.<agentId>`), pinning a subagent to its exact 36-char session UUID so a message can never misdeliver to a successor session.

## Progress

- [x] (2026-12-18) Phase 1 merged in PR #906 (`84821858d`); live Claude Code 2.1.352 engine probes verified `tool.list` (6 top-level tools + `ListAgents` removal), `tool.offer` (`SendMessage` hidden while `$.agent.call({ tool: 'SendMessage' })` succeeds with native `<agent-message from="...">` attribution for `"main"`, parent, and sibling subagents, plus `Explore` gating on `tool.list` tools), `anyOf` JSON schemas, `Agent` `tool.describe`, and `classic.SessionStart` `sminos_tools` payload mark.
- [x] (2026-12-18) Approved spec baseline (`dfd00521b`); architectural spec review (`doperpowers:adversarial-reviewer`) folded (all 10 findings resolved).
- [x] (2026-12-18) Core implementation (Python CLI/daemon/bridge + sminos mods + `doperpowers` agent definitions + `devcloud --no-reap` + `antigravity` Neon main-session catalog + tests + docs + version bumps).
- [x] (2026-12-19) Whole-branch code review (`doperpowers:reviewer-high`, 4 rounds converged) and full `ci-gate` green; PR opened for human review before merge.

## Architecture & Binding Commitments

### C1. Tool Registration, Offering, and Permission Boundaries

All six tools are added as **non-MCP top-level tools** (`mcp: false`) in a single `tool.list` hook in `sminos/hooks/mods/`, removing built-in `ListAgents` in the same answer.

| Tool | Placement | Traits | Permission / Offering Gate |
|---|---|---|---|
| `SpawnThread` | Deferred (`isDeferred: true`; eager until the owner's ruling of 2026-12-20, when the tool-history review found it never called and AgentRegistry called 14 times) | *(writes)* | Runs at `tool.run` (behind PreToolUse + permission check + auto-mode classifier). Hidden by `tool.offer` for `Explore` and `Plan`; withheld by `disallowedTools` in `doperpowers` read-only agent definitions. Refused at runtime in `plan` mode, from unaddressable loops (e.g. workflow agents), or without a valid session UUID / project membership. |
| `MessageAgent` | Eager (`isDeferred: false`) | *(writes)* | Runs at `tool.run` (behind PreToolUse + permission check + auto-mode classifier). Replaces native `SendMessage`, which `tool.offer` lists in no subagent's loop (`{ isOffered: false }` for `list`; the main conversation's list keeps it since 2026-12-27, deferred, because after a person's Stop only the main model's own SendMessage wakes a subagent, `hooks/mods/stopped.tsx`) and still runs when a model calls it (`call`): a loop whose list predates the hiding keeps listing it and the engine's `Agent` text names it, and refusing those calls stranded a nested subagent (tool-history review, 2026-12-20). |
| `AgentRegistry` | Eager (`isDeferred: false`, since the owner's ruling of 2026-12-20) | `isReadOnly: true`, `isConcurrencySafe: true` | Runs at `tool.run`. Replaces `ListAgents` (removed in `tool.list`). |
| `ListEnv` | Deferred (`isDeferred: true`) | `isReadOnly: true`, `isConcurrencySafe: true` | Runs at `tool.run`. |
| `SearchThreads` | Deferred (`isDeferred: true`) | `isReadOnly: true`, `isConcurrencySafe: true` | Runs at `tool.run`. |
| `StopThread` | Deferred (`isDeferred: true`) | `isDestructive: true` | Runs at `tool.run` (behind PreToolUse + permission check + auto-mode classifier). Hidden by `tool.offer` for `Explore` and `Plan`; withheld by `disallowedTools` in `doperpowers` read-only agent definitions. |

**Why `tool.list` over `$.tool.register`:** `tool.list` gives clean top-level names (no `mcp__sminos__` prefix), honors `isReadOnly` in `tool.check` (unlike `$.tool.register`, where `isReadOnly` is display-only), respects `disallowedTools` and `tool.offer`, and removes `ListAgents` atomically in the same hook so loops never see both or neither.

**Why `tool.offer` (not `tool.list`) hides `SendMessage`:** Removing `SendMessage` in `tool.list` deletes it from `$.agent.call` too. Returning `{ isOffered: false }` in `tool.offer` removes `SendMessage` from active tools, deferred tools, and `ToolSearch` across all loops while allowing `MessageAgent`'s `tool.run` hook to invoke `$.agent.call({ tool: 'SendMessage', input, agentId })` (measured on Claude Code 2.1.352). Executing local sends via `$.agent.call` (rather than `$.session.send`) preserves exact sender `agentId` attribution (`<agent-message from="...">`), revives ended subagents natively, and passes through `doperpowers`'s `resume-agent.ts` `session.send` alias/lazy-revival hook.

**Failing closed:** Every `tool.run` hook carries a `.catch` handler returning `{ deny }` with the reason. Once a call enters `tool.run`, a failure never falls through silently or retries an already-attempted side effect.

**`Agent` pointer (`tool.describe`):** One `tool.describe` hook on `Agent` appends a single sentence directing sessions to `SpawnThread` when work needs a persistent, human-interactive, or long-lived peer session rather than a short-lived subagent.

**SessionStart detection (`TOOLS_MARK = "sminos_tools"`):** A `classic.SessionStart` hook sets `sminos_tools: true` on the payload passed to `smns-guide.sh` (measured on Claude Code 2.1.352). `sminos guide` teaches the six tools only when `sminos_tools` is truthy, and preserves the Phase 1 CLI guide where the mod is not loaded.

### C2. `MessageAgent` Tool Contract & Routing

Schema (`inputSchema` — two required fields, zero mode-exclusivity or unused preview fields):
- `to`: `string | string[]` (required) — recipient(s) or a single-string broadcast destination:
  - Local (no leading `@`, string or array): `"parent"`, `"main"`, or a local subagent id/name or teammate name (`name [ref]` supported).
  - Cross-session (`@`, string or array): `@alias`, `@project/alias`, `@channel/alias`, `@short`, `@project/<uuid>.<agentId>`, `@channel/<uuid>.<agentId>`.
  - Broadcast (single string only, wakes live peers excluding sender): `"@all"` (caller's project), `"@<channel-or-project>/all"` (resolved via `sminos say --broadcast --broadcast-in <name>`, checking declared channels first, refusing channel/project name ambiguity, then projects), `"@here"` (this machine), `"@org"` (entire org).
  - `"@log"` and `"@<channel>/log"`, once a passive note into a log, are refused since 2026-12-22 (agents do not read logs, so it was a message to nobody): the refusal says to message the sessions that need it or write it in a document.
- `message`: `string` (required, non-empty opaque body — never scanned for `@tags`).
- *(Dropped from earlier draft on human review: `summary` was never transmitted or rendered in `MessageAgent`'s transcript; `channel`, `broadcast`, `log`, `scope`, `project`, and `machine` folded into `to`, cutting the eager schema from 9 fields to 2 and eliminating broadcast-widening flag combinations. Rare machine-filtered blind broadcasts stay on `sminos say --broadcast --machine ...` in Bash or explicit `AgentRegistry` + `to: [...]` arrays. No `notice` parameter: `sminos say --notice` is strictly for machine-level non-session programs.)*

Collision-free addressing with reserved aliases:
- `RESERVED_MOD_ALIASES` (`org`, `here`, `all`, `log`, `self`, `parent`, `main`) prevents bare `@<alias>` emission in `row_address` and `reaching_address`; `QUALIFIED_RESERVED_MOD_ALIASES` (`all`, `log`) also prevents `@<project>/all` and `@<project>/log` emission (falling back to `@<project>/<short>`). Explicit `#short` pins (`@proj/log#12345678`) and quoted aliases (`@"log"`) remain individual recipients.

Validation & routing rules (checked **before** any send runs):
1. Empty `message` (whitespace-only) or missing/empty `to` entry is refused.
2. Broadcast tokens (`@all`, `@<x>/all`, `@here`, `@org`) are handled only as a single target; combining any of them in a multi-recipient array is refused up front before any delivery runs.
3. Any `@` recipient containing unquoted whitespace (e.g. `"@a @b"`) is refused with a hint to pass an array `["@a", "@b"]` (quoted aliases such as `@"my session"` remain valid single tokens).
4. Local targets (entries without leading `@`):
   - `"parent"`: refused from the main loop (`e.agentId === undefined`). From any subagent, resolves via `$.agent.list()` to `me.parentId ?? "main"` (so nested subagents reach their immediate parent subagent and depth-1 subagents reach `"main"`).
   - `"main"`: refused from the main loop. From a subagent, sends to `"main"`.
   - Any other bare target (subagent id, subagent name, teammate name, `name [ref]`): passed directly to `$.agent.call({ tool: 'SendMessage', input: { to: resolved, message }, ...(e.agentId !== undefined && { agentId: e.agentId }) })`.
   - Deduplication: identical resolved local endpoints in one array (e.g. a subagent named by both its `id` and its `name`, or `"parent"` beside its resolved parent id) are deduplicated before sending.
   - If native `SendMessage` refuses with `No agent named '<name>' is reachable` (and the input wasn't `"parent"`/`"main"`), the hook appends a hint (`to: "@<name>"`) for scope words (`all`, `here`, `org`, `log`) or matching sminos threads without silently rerouting.
5. Sminos targets (`@`-prefixed individual recipients, broadcasts, or logs):
   - Requires a valid session UUID from `$.session.id()` (refused otherwise — never writes as the operator).
   - Invokes `sminos say` with `CLAUDE_CODE_SESSION_ID=<session>`, `--require-session`, `--from-agent <e.agentId>` (when called from a subagent), and `message` on stdin.
   - Outcome reporting: exit 0 returns CLI output lines; stdout ending with `nothing was sent` or exit 2 returns `{ deny: text }` (pure refusal); `EXIT_PARTIAL` (5) or any other non-zero exit without `nothing was sent` returns a non-denying structured warning result containing every printed line so the model sees which deliveries succeeded or are uncertain and does not blindly retry.
6. Mixed arrays (`to` containing both local and `@` targets): all entries are validated up front before any delivery runs (and if a local subagent is also named in the same batch by its own `@<project>/<own-session>.<agentId>` address, deduplicate the duplicate endpoint so it is not sent twice); local targets run via `$.agent.call` and `@` targets run as one `sminos say --to` batch; results are reported per recipient, returning `{ deny }` only when zero deliveries succeeded and a partial/uncertain report whenever at least one succeeded or is uncertain.

### C3. Cross-Session Subagent Addressing, Crash-Safe `peer-tell`, and Event-Driven Daemon Parity

- **Address grammar & reservation:**
  - `AGENT_ID_RE = [A-Za-z0-9_-]{1,64}` and `AGENT_NAME_RE = <36-char-uuid>.<agentId>`.
  - `agent_address(log_id, session, agent)` formats `@<log_id>/<session>.<agent>` (or `@<session>.<agent>` when `log_id` is empty).
  - Seat aliases matching `AGENT_NAME_RE` are refused (`alias_refused`).
- **Session-bound routing & independent per-agent events (cross-version safety):**
  - Every distinct `(project, session, agent)` subagent destination is written as its **own independent log event** (never merged with plain session recipients or with another subagent of the same session), carrying only that subagent's `AGENT_LABEL` (`[sminos: this message is for your subagent <id>. If it reached you instead, pass it on with MessageAgent (or SendMessage) to "<id>" if it still matters]`), its own `to: [{"session": <uuid>, "alias": ..., "agent": <agentId>}]`, and its own settlement. Deduplicate only identical `(project, session, agent)` endpoints.
  - **Session-bound log for pinned subagent messages (prevents older-reader channel misdelivery):** Phase 1 channel readers owe channel events by `to[].thread` alone and ignore `session` and `agent`, so an older sminos copy could deliver a channel subagent event to a replacement occupant. Therefore, when `@<channel>/<uuid>.<agentId>` resolves via `sminos_channels.agent_entry(channel, session)` to `(member_project, member)`, `cmd_say_to` routes that pinned subagent message into **`member_project`'s session-bound log** (never the thread-bound channel log) whenever `member_project` is carried on this machine (`org_scope()`), refusing clearly if `member_project` is not carried here! Even an older Phase 1 reader keys project logs strictly on `session == m.session`, making cross-occupant misdelivery structurally impossible.
  - **No batch-swallowing in `SendDelivery`:** Legacy `SendDelivery` (and `sminos send --session`) MUST NOT group an event that has `agent_of(e, session)`, `from_agent_of(e)`, or `SPAWN_MARK` into a multi-event batch with another event; such events are delivered singly in writer seq order so a queued subagent message is never swallowed into a main-loop send and distinct `from_agent` reply lines are never lost.
- **Event fields & sender attribution:**
  - `sminos say` accepts `--from-agent <agentId>` (validated against `AGENT_ID_RE`) and writes `from_agent` onto project and channel log events.
  - Direct subagent delivery strips `AGENT_LABEL` (`agent_body`); fallback delivery to the main loop (or an older sminos copy) keeps `AGENT_LABEL` intact by construction.
- **Crash-safe at-most-once `peer-tell` delivery (`sminos_control.py` + `bridge-agent-ops.tsx`):**
  - `bridge-agent-ops.tsx` adds `peerTellAgent($, agentId, text, key?)` handling bridge command `op: "peer-tell"`: validates `agentId` against `AGENT_ID_RE` and non-empty `text`, deduplicates `key` against a bounded in-memory ring (256 entries) so an in-flight retry never double-enqueues inside the same bridge process, and calls `$.session.send({ to: { agentId }, text })` directly (reviving ended subagents from their transcript without requiring `$.agent.list()`).
  - `peer-tell` is **not** in `OPS` (desks never advertise or call it) and **is** in `CONTROL_OPS` (MAWS lane-B observers refuse it with `code: 'lane-b'`).
  - **Durable pre-handoff boundary (crash recovery):** Under the session's delivery lock in `deliver_next`, **before** posting `peer-tell` to the bridge, sminos persists a durable `handoff` mark (`{"seq": e["seq"], "agent": agent, "key": delivery_key}`) in `delivered/<session>.json` (atomic replace).
    - If `peer-tell` returns **definite non-delivery** (`AGENT_REFUSED`: no bridge socket, HTTP 400/404, HTTP 200/409 `{ ok: false, code in ('refused', 'bad-request', 'lane-b', 'launch') }`, or older bridge `unknown op`): clear `handoff` and fall back cleanly to delivering the labelled message to the session's main loop, recording the path in `AGENT_PATHS`.
    - If `peer-tell` returns HTTP 200 `{ ok: true }`: mark `delivered_pushed` (`"sent"`) and clear `handoff`, then settle cleanly in `_conclude`.
    - If `peer-tell` returns an ambiguous/timed-out response (`Unanswered`, HTTP 504, unclassified error), OR if the deliverer process **crashes** after persisting `handoff` and before settling: the next pass under the delivery lock sees `handoff` matching `(writer, seq, agent)` and settles it as uncertain (`sent?`) without issuing a second `peer-tell` or falling back to main!
- **Reply lines & MAWS contract preservation:**
  - **Main-loop peer frames** preserve MAWS's exact single-line `SMINOS_REPLY_LINE` format (`[To reply, run in Bash: <path>/sminos say "<tag> <your reply>"]`) with **no** extra line before or after it (preserving MAWS's `SMINOS_REPLY_LINE` + `SMINOS_NOTE` + `sminosParts()`). When `from_agent` is set, `<tag>` is `@<project>/<session-uuid>.<agentId>` (matched by MAWS's `@[^\s"/]+/[^\s"/]+`).
  - **Subagent `peer-tell` deliveries** (bridge-only, never parsed by MAWS's `SMINOS_REPLY_LINE`) close with `[To reply, use MessageAgent with to: "main"]` (from own main loop) or `[To reply, use MessageAgent with to: "<tag>"]` (from peers or sibling subagents).
- **Event-driven daemon & thin executor parity (`sminos_members.py`, `sminos_executor.py`, `sminos_loop.py`):**
  - Both `sminos._owed` AND `sminos_members.py` (`Cursor.add` / `addressed_past` / `Delivery.owed`) owe a session's own writer events (`writer_session(w) == sid`) **when and only when** the event targets a subagent of `sid` (`agent_of(e, sid)`) or carries `SPAWN_MARK` (`spawn_request`).
  - `sminos_executor.py` (`_slim`) forwards `agent_paths` from daemon delivery passes to thin CLI children so served `say --to` reports exact subagent delivery paths (`SMINOS_THIN_TRACE` verified).

### C4. `SpawnThread` Tool & Interruption-Safe Worker (`sminos_agent_threads.py`)

Schema (`inputSchema`):
- `prompt`: `string` (required, non-empty — initial task passed on stdin).
- `name`: `string` (optional short alias; omitted → opaque `thread-<6-hex>`, never derived from `prompt`).
- `host`: `string` (optional target machine name; omitted or self → local; another live enrolled machine → remote (`sminos_on.spawn_on` for devcloud VMs in Phase 2, hub RPC across Macs and VMs in Phase 3); `"new"` → refused pointing to `devcloud vm up --enroll`; retired/unknown/unroutable Mac → refused clearly naming why).
- `cwd`: `string` (optional working directory; omitted → local cwd or auto-derived remote repo checkout).
- `channel`: `string | string[]` (optional declared channel(s); omitted → inherit caller's single active channel; `[]` → opt out of inheriting via `--no-channel`).
- `model`: `string` (optional), `effort`: `string` (optional).
- *(Dropped from earlier draft on human review: `brief` removed — `name` + background `derive` cover it; `no_channel` folded into `channel: []`; `worktree` removed — spawned main sessions own their own worktree isolation; `agent` removed — registered agent definitions are for subagents via `Agent`, not main threads. CLI `sminos spawn` keeps `--brief`, `--worktree`, and `--agent`.)*

Execution, ack-recovery, & wire-version invariants:
1. Pre-launch checks: refuse in `plan` mode, refuse unaddressable subagent loops (`e.agentId` absent from `$.agent.list()`), refuse missing/invalid `$.session.id()`, and refuse any caller that is not a member of a usable local sminos project log (guaranteeing a working fallback delivery route before anything is launched).
2. Detached worker & two-phase fast-return ack (`sminos_agent_threads.py`, internal verbs `spawn --thread`, `thread-worker <id>`, `thread-ack <id>`):
   - Request record persisted under `$SMINOS_HOME/spawns/<rid>.json` (`0600`) after acquiring both `<rid>.wait` and `<rid>.lock`; `<rid>.lock` is handed directly to the `setsid=True` worker via `LOCK_FD = 3` in `os.posix_spawn` so the worker survives hook aborts / Esc interrupts.
   - Worker calls Phase 1's `spawn_here` (local) or `sminos_on.spawn_on` (existing devcloud VM, carrying `thread` provenance refreshed on retry) — never creating VMs (`--on new` stays absent).
   - Call waits up to `--within 5` seconds; under the store `.lock`:
     - If not settled in time: sets `answer = "message"` and returns `{ outcome: "accepted", request: rid, alias }`; worker or sweep delivers the settled outcome once via `SPAWN_MARK`.
     - If settled in time (`started` or `unknown`): sets `answer = "pending-ack"` with `ack_deadline = now + ACK_GRACE_S` (15 s) and returns the outcome JSON including `"request": rid`. The mod's `tool.run` hook immediately calls `sminos thread-ack <rid>` right before returning `{ result }` (if not aborted), transitioning `answer` to `"call"`. If Esc / process death aborts the hook before `thread-ack` completes, `duty()` (or the worker/next sweep past `ack_deadline`) sees unacknowledged `"pending-ack"` and delivers the outcome **once** via `SPAWN_MARK` message so a started thread is never silently orphaned! (Pure pre-launch `refused` needs no ack.)
   - Idempotent delivery: before writing an outcome message, check the requesting session's log for an existing `SPAWN_MARK == rid` event so no worker or sweep ever double-delivers.
   - `duty()` sweep runs in **both** `sminos_daemon.py` and `sminos_loop.py` (`duties` pass), plus at the next `SpawnThread` call when no daemon runs (background sessions without a running daemon are refused up front).
   - An interrupted/lost launch after execution began settles as `unknown` naming where to inspect and **never** auto-retries.
   - Subagent provenance: when spawned by a subagent, the thread's `report_to` is the subagent's `@<project>/<session>.<agentId>` address, and `by_agent` is withheld from any audience where `spawnerSession` is withheld (`member_json`).
   - **Remote VM wire-version gate (`sminos_on.py`):** Main-loop remote spawns keep `v: 1` (compatible with Phase 1 VMs). Subagent-originated remote spawns (`by_agent != ""`) send **`v: 2`** carrying `thread: { report_to, by_agent }`. Phase 2's `sminos_on.py` accepts `v in (1, 2)` (requiring valid `thread` for `v == 2`), while an older Phase 1 VM rejects `v: 2` **before launch** instead of silently dropping the subagent's return address!
   - Returned local `@address` is checked via `addresses_session`: uses `@alias` (or `@project/alias`) when unambiguous, else `@<project>/<short>`.

### C5. `AgentRegistry` Tool (Deferred, Replaces `ListAgents`)

Backed by read-only CLI door `sminos registry -` (`sminos_registry.py`, reading one JSON object on stdin, requiring valid `CLAUDE_CODE_SESSION_ID`).

Schema (`inputSchema`, 4 optional fields):
- `scope`: `string | string[]` — what to list or inspect:
  - Omitted: default overview of this project, active channels, and caller's own subagents (or all projects when narrowed by `host` or `filter`).
  - `"org"`: every project in the org.
  - `"channels"`: declared channels with leads and rosters.
  - `"subagents"`: caller's own subagents.
  - `"self"`: caller's own identity, `@address`, project, machine, active channels, and commit attribution line.
  - `"@<tag>"` (single string, e.g. `"@alice"`, `"@project/alias"`, `"@channel/alias"`, `"@short"`): inspects that thread (`who` status/summary/reachability) and, if it runs on this machine, appends its subagents below it. A subagent's own address (`"@<log>/<uuid>.<agentId>"`, as its row prints it) inspects its thread and lists that subagent alone, whatever its state. With `filter`, the thread's subagents it matches. A tag that reaches no thread and names a channel or a project (`"@<channel>"`, as ListEnv prints one) is that one's listing.
  - `"<project-or-channel>"` (string or array): resolves each name/id against projects and declared channels via shared `resolve_scope_names()` (refuses ambiguous project/channel names with `EXIT_UNKNOWN` and refuses mixing projects with channels in one array with `EXIT_USAGE`).
- `host`: `string | string[]` — filter to machine(s): `"local"` (`--here`, exact local machine) or machine name/prefix(es).
- `include`: `'stopped' | 'all'` — `"stopped"` adds wakeable stopped threads (`--stopped`); `"all"` includes retired/ended threads, retired channels, or all finished subagents (`--all`).
- `filter`: `string` — whitespace-separated case-insensitive keyword filter over alias, short id, repo, branch, and work: the rows holding every word, else, said so, those holding any (a model names several threads in one filter).
- *(Collapsed from earlier 13-field draft on human review: folded `view`, `org`, `projects`, `channels`, `who`, and `subagents_of` into `scope`; folded `here` into `host: "local"`; replaced `states` + `all` with `include`; simplified `words` to `filter`; dropped `done`, `depth`, `view: "threads"`, and git commit/PR provenance, which remain on `sminos list` / `sminos who <commit|PR>` in CLI.)*

Formatting contract:
- Every reachable thread row opens with the exact `@address` `MessageAgent({ to })` takes, and uses `on <machine>` (never `@<machine>`).
- Every subagent row shows its bare id/name (for local `MessageAgent`) and ends with its `@<log>/<uuid>.<agentId>` address (for cross-session sharing).
- Unknown keys, wrong types, or conflicting scopes/flags fail closed (exit 2) before reading anything.

### C6. `ListEnv` Tool (Deferred)

Backed by read-only CLI door `sminos env` (`sminos_agent_threads.cmd_env` / `hosts_view`, requiring valid `CLAUDE_CODE_SESSION_ID`).

Schema (`inputSchema`):
- `include_retired`: `boolean` (default `false` — include retired machines from the org directory).

Output contract:
- Header with caller's current environment (machine name, org enrollment status, current project, active channel(s)).
- Host table showing for each machine: `machine`, `spawnable` (`yes` / `no`), and how to target it (`host` omitted for local, `host: "<vm>"` for live enrolled devcloud VMs when `sminos_on.route_refusal(session)` passes) or exact refusal reason (devcloud VM not live, `sminos_on.route_refusal` reason, other enrolled Mac not yet remotely spawnable until Phase 3 hub RPC, or devcloud CLI missing/unresponsive).
- No `(a new VM)` row; footer states plainly that new VMs are created via `devcloud vm up --enroll` before spawning onto them.
- Schema and text layout stay forward-compatible with Phase 3 swapping in live hub/MAWS host presence.

### C7. `SearchThreads` Tool (Deferred)

Backed directly by filtered `sminos find --json --read-only` (with shared `--scope` resolution alongside the Phase 1 CLI flags).

Schema (`inputSchema`, 4 fields — collapsed from 8 on human review to match `AgentRegistry`):
- `query`: `string` (required, non-empty natural-language search query).
- `scope`: `string | string[]` (optional — `"org"` default, or project/channel name(s)/id(s) via `--scope`, refusing mixed projects+channels or unknown/ambiguous names).
- `host`: `string | string[]` (optional — `"local"` for `--here`, or machine name/prefix(es) for `--machine`).
- `all`: `boolean` (optional — include retired/ended threads; default already searches live and wakeable stopped threads).

Behavior:
- Runs `sminos find --json --read-only` with `CLAUDE_CODE_SESSION_ID` set and `--` before `query`.
- Exit 0 with valid JSON payload → formats matches cleanly with copyable `@address`es usable in `MessageAgent` / `StopThread` (plus `why`, summary, and reach hint).
- Exit 4 (`EXIT_UNKNOWN`) with a valid JSON payload carrying `"matches": []` → returns non-error `"no session matches..."` result.
- Any exit 4 (or other non-zero exit) **without** a valid find JSON payload (e.g. unknown/ambiguous `--scope`, prompt over budget, model error) → returns `{ deny }` with the CLI's error text, never disguising an invalid scope as an empty search!

### C8. `StopThread` Tool (Deferred, Unified `halt` + `retire`)

Backed by a dedicated strict CLI door `sminos stop-thread` (sharing `cmd_halt` and `cmd_retire`'s lifecycle locks and core logic, requiring valid `CLAUDE_CODE_SESSION_ID`).

Schema (`inputSchema`):
- `target`: `string` (required — thread `@address`, alias, short id, or `"self"`).
- `mode`: `'halt' | 'retire'` (optional, default `'halt'`).
- `force`: `boolean` (optional, default `false` — valid only with `mode: 'halt'`; passes `--force` to halt; refused if passed with `mode: 'retire'`).
- `purge`: `boolean` (optional, default `false` — valid only with `mode: 'retire'`; passes `--purge` to retire; refused if passed with `mode: 'halt'`).

Safety & pinned-identity invariants:
1. Runs at `tool.run` with `isDestructive: true`, behind PreToolUse, permission rules, and the auto-mode classifier.
2. **Strict tag resolution & pinned lifecycle lock (both `halt` AND `retire`):**
   - `@`-prefixed targets are resolved strictly through `resolve_tag` (never stripping `@` into `find_target`, so a qualified `@unknown-project/alias` never falls back to a seat `group`!).
   - Both `halt` and `retire` (including `--purge` and main-loop `"self"`) pin the resolved `(session_id, thread_id)` before taking the lifecycle lock and re-verify under the lock that the target still holds that exact session/thread before stopping or retiring.
3. **Caller-self exclusion for subagents (by resolved identity, never by spelling):**
   - When `e.agentId !== undefined`, the mod passes `--from-agent <e.agentId>` (and also rejects literal `"self"` immediately).
   - After resolving the target (whether spelled `"self"`, `@alias`, bare `alias`, short id, `@project/alias`, or full UUID), if the resolved target's session OR thread matches the caller's session/thread, **refuse** before stopping or retiring anything (`"StopThread from a subagent cannot stop or retire its parent main session; finish your turn or call mcp__doperpowers__end_run"`).
4. Main-loop `"self"` resolves to `CLAUDE_CODE_SESSION_ID` (refused if missing/invalid UUID).
5. Agent addresses (`@<uuid>.<agentId>`) are refused pointing to `TaskStop` for local subagents; multi-target whitespace strings and scope/channel tokens (`@org`, `@here`, `@all`, `@log`, `@<channel>/...` for halt) are refused before invoking the CLI.
6. Never passes `--owner-unknown` (blocked inside sessions).
7. Native `TaskStop` and `mcp__doperpowers__end_run` are completely untouched.

### C9. Docs, Skills, Guide, Agent Definitions, and Scope Boundaries

- **`sminos` plugin (`1.110.0` → `1.111.0`):**
  - `guide_text()` teaches the 6 dedicated tools (`MessageAgent`, `SpawnThread`, `AgentRegistry`, `ListEnv`, `SearchThreads`, `StopThread`) + CLI-only verbs (`chat`, `join`, `channel`, `watch`, `who <commit>`) when `sminos_tools` is truthy, and preserves the Phase 1 CLI guide otherwise.
  - Update `sminos/skills/sminos/SKILL.md`, `sminos/skills/sminos/references/spawn-preamble.md`, `sminos/README.md`, `sminos/hooks/mods/README.md`, `sminos/hooks/mods/CLAUDE.md`, `sminos/hooks/hooks.json`, `sminos/skills/sminos/scripts/CLAUDE.md`, and `docs/whats-inside.md`.
- **`doperpowers` plugin (minor bump via `scripts/bump-version.sh`):**
  - Read-only / non-spawning agent definitions (`agents/adversarial-reviewer.md`, `agents/advisor.md`, `agents/reviewer-high.md`, `agents/reviewer-medium.md`, `agents/reviewer-low.md`, `agents/task-reviewer.md`) add `SpawnThread, StopThread` to `disallowedTools`.
  - `agents/plan-executor.md` and `agents/task-executor.md` note that spawning a persistent thread (`SpawnThread`) does not bypass escalating human decisions up the dispatch chain to the design session.
  - Update `SendMessage` mentions in `agents/advisor.md`, `agents/plan-executor.md`, `skills/execspec/SKILL.md`, and `skills/brainstorming/SKILL.md` so they work naturally whether the sminos mod is active (`MessageAgent`) or not (`SendMessage`).
- **Explicitly NOT in Phase 2:**
  - No MAWS or hub protocol changes, no removal of `sminos_on.py` `--on <existing-vm>` / `--asked-from` (Phase 3).
  - No changes to `to-human` (preserves MAWS-pinned `fold-label-cases.json` until Phase 3).
  - No changes to MAWS-pinned contracts: `SMINOS_REPLY_LINE` single-line main-loop reply line, `sminos send --session <uuid>`, `seat spawned:` stdout banner, `list --json` schema, `sminos/types/*`.
  - No single `Agent` tool replacement (deferred until MAWS / mod TUI is primary UI).

### Architectural Notes & Pitfalls (Provisional)

- **Mod loader static rules (`claude plugin validate`):** The engine permits at most one unmatched registration per event per module and forbids passing `$` to non-top-level/non-imported functions or keeping references to hook functions. Use targeted matchers (`RegExp` tool matchers for `tool.list`-added tools, `{ session_id: /^/ }` for `classic.SessionStart`) and run `claude plugin validate sminos` + `tests/mods/typecheck.sh` on every increment.
- **No `SendMessage` carrier hack needed:** Because `MessageAgent` is a `tool.list` tool rather than a `tool.call` rewrite of `SendMessage`, there is no full-width `＠` carrier rewrite and no `sminos:thread@host` type-suffix hack.
- **Forkserver (`sminos_executor.py`) safety:** Any new Python module imported at startup or touched by `say`/`who`/`list`/`record` must respect `IMPORT_ENV`, `SCRIPT_DIR` rerooting, and `FORK_UNSAFE` (`test_thin.py`).
- **Detached worker (`sminos_agent_threads.py`) fd hygiene:** `fcntl.F_DUPFD_CLOEXEC` from `10` before `POSIX_SPAWN_DUP2` onto `LOCK_FD = 3` ensures the worker inherits `.lock` open without `O_CLOEXEC` even if the parent's fd happened to be `3`.

## Acceptance & Verification

Every check below is run against the finished branch before PR creation (hermetic unit/integration suites + localhost-stub real-engine integration checks on Claude Code 2.1.352 + `ci-gate`). Checks requiring live cloud billing (live GCP VM spawn) are explicitly named if not run.

- **A1. Tool pool & offering (real engine via localhost stub + mod tests):**
  - With the sminos mod loaded: `SpawnThread` and `MessageAgent` appear in active `/v1/messages` tools; `AgentRegistry`, `ListEnv`, `SearchThreads`, `StopThread` appear in deferred tools; `ListAgents` is absent; `SendMessage` is absent from active tools, deferred tools, and `ToolSearch`; `Agent` description ends with the `SpawnThread` pointer; `Explore` / `Plan` subagents are not offered `SpawnThread` or `StopThread`.
  - Without the mod loaded: native tools and Phase 1 CLI guide are unchanged.
- **A2. `MessageAgent` local routing (real engine via localhost stub + mod tests):**
  - Depth-1 subagent `MessageAgent(to: "parent", ...)` and `MessageAgent(to: "main", ...)` deliver to main with `<agent-message from="...">`.
  - Nested subagent (depth-2) `MessageAgent(to: "parent", ...)` delivers directly to its immediate parent subagent (NOT main) with `<agent-message from="...">`; `MessageAgent(to: "<sibling-name>", ...)` revives an ended sibling and delivers with `<agent-message from="...">`.
  - Main loop `MessageAgent(to: "parent" | "main")` is refused; unknown bare name matching a sminos member includes the `@name` hint without silently rerouting; duplicate local references in one array deduplicate cleanly.
- **A3. `MessageAgent` sminos routing, broadcasts, & logs (hermetic + mod tests + thin executor):**
  - Single and multi-recipient `to: ["@a", "@b"]` deliver opaque bodies; partial failure returns partial/uncertain outcome without claiming nothing was sent; zero-write refusal returns `{ deny }`.
  - Mixed `[@S.a, @S.b, @S]` batch writes independent labelled events for each subagent and separate plain event for `@S`, handling partial failure accurately; duplicate local + `@<project>/<own-sid>.<aid>` endpoints deduplicate.
  - Broadcast destinations (`"@all"`, `"@<channel-or-project>/all"`, `"@here"`, `"@org"`) route cleanly (with `--broadcast-in` resolving declared channels and projects and refusing unknown/ambiguous names); passive log destinations (`"@log"`, `"@<channel>/log"`) write untagged notes waking no one even when the body starts with `@all`, and refuse non-channel names cleanly.
  - Special broadcast/log tokens mixed into multi-recipient arrays, missing session UUIDs, and malformed `@` addresses are refused before sending anything; `row_address` and `reaching_address` avoid colliding with reserved bare/qualified destinations.
- **A4. Cross-session subagent addressing, crash-safe `peer-tell`, and daemon parity (hermetic + mod tests):**
  - Subagent sending `MessageAgent(to: "@peer", ...)` records `from_agent` and delivers a peer frame whose single-line `SMINOS_REPLY_LINE` carries `@<project>/<session-uuid>.<agentId>` (passing MAWS's `SMINOS_REPLY_LINE` and `test_words_reply.py`).
  - Peer replying to `@<project>/<session-uuid>.<agentId>` delivers into that subagent via bridge `peer-tell` (stripping `AGENT_LABEL`, closing with `[To reply, use MessageAgent with to: "..."]`), reviving an ended subagent.
  - `@<channel>/<uuid>.<agentId>` routes through the target session's session-bound project log (verified that a Phase 1 reader on a replaced channel occupant cannot owe or receive the message), and refuses when the target project is uncarried.
  - Crash-safe handoff: persisting durable `handoff` before `peer-tell` ensures a simulated crash between bridge enqueue and `_conclude` recovers on the next pass as uncertain (`sent?`) without a second `peer-tell` or main-loop fallback; definite non-delivery clears `handoff` and falls back to main with `AGENT_LABEL` intact; duplicate `key` inside the bridge deduplicates.
  - Queued subagent or `from_agent` message is never swallowed into a subsequent `SendDelivery` / `sminos send` batch to the same session's main loop.
  - Event-driven daemon (`sminos_loop.py` / `sminos_members.py`) delivers both self-session subagent messages and `SPAWN_MARK` outcome events identically to the tick loop (`sminos_daemon.py`).
  - Thin executor (`SMINOS_THIN_TRACE`) serves `say --to` with `.agent` tags and `--from-agent`, propagating `agent_paths` cleanly.
- **A5. `SpawnThread` (hermetic + mod tests):**
  - Local spawn returns `started` with unambiguous `@address`, fresh thread identity, optional alias (or opaque `thread-<6-hex>`, never from `prompt`), default single-channel inheritance + `channel: []` opt-out + explicit `channel`, `model`, and `effort` (CLI `sminos spawn` continues supporting `--worktree` and `--agent`).
  - Two-phase fast-return ack: an acknowledged fast `started` outcome emits zero duplicate messages; an interrupted/unacknowledged fast `started` outcome (hook aborted before `thread-ack`) is recovered by `duty()` after `ack_deadline` and delivered once via `SPAWN_MARK`.
  - Slow/remote spawn returns `accepted` within `--within`, worker survives hook abort (`setsid=True`), and worker or `duty()` (in both `sminos_daemon.py` and `sminos_loop.py`) delivers one idempotent `SPAWN_MARK` outcome (or `unknown` with inspection hints on dead worker, never auto-retrying).
  - Subagent spawn sets thread `report_to` to the subagent's agent address, withholds `by_agent` wherever `spawnerSession` is withheld, and uses `sminos_on.py` `v: 2` on remote VM spawns (verified that a Phase 1 `v: 1`-only VM parser rejects `v: 2` before launch instead of silently dropping agent provenance).
  - `host: "new"` is refused pointing to `devcloud vm up --enroll`; another Mac / retired / unknown host, `plan` mode, workflow agents, and callers with no project log are refused up front.
- **A6. `AgentRegistry`, `ListEnv`, `SearchThreads` (hermetic + mod tests):**
  - `AgentRegistry` returns project threads + caller's subagents by default, supports `scope` (`"org"`, `"channels"`, `"subagents"`, `"self"`, `"@<tag>"` with inline local subagents, and project/channel name(s)/id(s)), `host` (`"local"` and machine prefixes), `include` (`"stopped" | "all"`), and `filter`; rejects unknown keys, mixed project+channel scopes, and conflicting combinations (exit 2).
  - `ListEnv` lists local machine, enrolled org machines, live/non-live devcloud VMs (with `route_refusal` explanations), other Macs (not-yet-spawnable), omits retired by default (`include_retired: true` shows them), and never lists `(a new VM)`.
  - `SearchThreads` passes `scope` (`--org` / `--scope`), `host` (`--here` / `--machine`), and `all` (`--all`) to `sminos find --json --read-only`, returns valid empty search cleanly, and refuses invalid/unknown/mixed scopes as `{ deny }` (never disguising exit-4 scope errors as empty results).
- **A7. `StopThread` (hermetic + mod tests):**
  - `mode: "halt"` (default) stops a running local background thread while keeping its seat wakeable (with optional `force` for starting-grace/wake-eligibility); refuses human-opened, interactive, remote, agent-address, and multi-target inputs.
  - `mode: "retire"` permanently retires the thread via strict tag resolution and pinned-session lock verification (never falling back from a qualified `@unknown-proj/alias` to a seat `group`), supporting optional `purge: true`, refusing `force: true`, and never passing `--owner-unknown`.
  - Subagent calling `StopThread` targeting its own main session by `"self"`, alias, short id, `@project/alias`, OR full UUID is refused in every spelling; main-loop `"self"` works cleanly.
  - Native `TaskStop` and `mcp__doperpowers__end_run` remain unaffected.
- **A8. Guide, docs, agent definitions, and gates:**
  - `sminos guide` with `sminos_tools: true` teaches the six tools; without `sminos_tools`, teaches Phase 1 CLI verbs.
  - `bash sminos/tests/run-sminos-tests.sh` (all parts), `sminos/tests/mods/run.sh`, `tests/mods/run-mods-tests.sh`, `tests/mods/typecheck.sh`, `claude plugin validate sminos`, `scripts/lint-shell.sh`, `tests/skill-links/test-cross-doc-refs.sh`, `scripts/bump-version.sh --since origin/main HEAD`, and `ci-gate` all pass green.

**Verification call:** One focused architectural spec review (`doperpowers:adversarial-reviewer`, completed and folded), followed by whole-branch `doperpowers:review-code` at **high** (`doperpowers:reviewer-high`) and full `ci-gate` at PR time.

## Outcomes & Retrospective

**Shipped:**
- **Six top-level sminos mod tools** (`sminos/hooks/mods/tools.tsx`, `tools-schema.tsx`, `register.tsx`): eager `MessageAgent` and read-only `AgentRegistry` (atomically replacing removed `ListAgents`), deferred `SpawnThread`, `ListEnv`, `SearchThreads`, and deferred destructive `StopThread` (`mode: "halt" | "retire"`), plus `tool.offer` hiding native `SendMessage` across all loops while preserving internal `$.agent.call({ tool: 'SendMessage' })` delivery/attribution/revival, `Explore`/`Plan` offering gates, `Agent`'s `tool.describe` naming `MessageAgent` for `SendMessage`, and `classic.SessionStart` `sminos_tools` payload mark.
- **Cross-session subagent addressing & crash-safe `peer-tell`** (`sminos.py`, `sminos_control.py`, `sminos_channels.py`, `sminos_members.py`, `sminos_executor.py`, `sminos_subagents.py`, `bridge-agent-ops.tsx`, `bridge-state.tsx`): `@<log>/<uuid>.<agentId>` exact-session pinning (routing channel-addressed subagent messages into the target's session-bound project log), durable fsync'd pre-handoff fence (`delivered_handoff` + strict reads across `deliver_next`, `SendDelivery`, `_verdict_choice`, `deliver_verdict`, `deliver_reach`, `words_unanswered`, and `delivered_fail`), session-bound `peer-tell` dispatch with in-flight + ring dedup, single-line MAWS `SMINOS_REPLY_LINE` preservation, and event-driven daemon / thin-executor parity.
- **Interruption-safe `SpawnThread`, read-only discovery, & strict `StopThread`** (`sminos_agent_threads.py`, `sminos_registry.py`, `sminos_on.py`, `sminos_daemon.py`, `sminos_loop.py`, `devcloud/driver/{cli,ops}.py`): detached `setsid` worker with `LOCK_FD` inheritance, two-phase `pending-ack`/`thread-ack` fast-return recovery, persisted `tell_logs`/`tell_event` + writer-scoped strict recovery scan + cross-project continuation recovery, `v: 2` subagent remote wire-version gate, `no_reconcile()` + pre-`migrate()` dispatch + `devcloud vm ls --json --no-reap`, and pinned `(session, thread)` `stop-thread` lifecycle locks with resolved-identity subagent self-exclusion.
- **Cross-plugin compatibility & docs:** Updated `antigravity/hooks/mods/main-session.tsx` so Gemini 4 Neon main sessions expose and route all six sminos tools cleanly (avoiding collision with `to-human`'s `claude_message`) while keeping native `SendMessage`/`ListAgents` when sminos is absent; updated `doperpowers` read-only agent `disallowedTools` (`SpawnThread, StopThread`), executor escalation notes, skills, `sminos` guide/docs, and bumped all four affected plugins (`sminos` `1.111.0`, `devcloud` `0.20.5`, `antigravity` `0.7.0`, `doperpowers` `7.258.0`).

**Verification:**
- **Real-engine localhost-stub checks (Claude Code 2.1.352):** Verified A1 (all 6 tools active/deferred placement, `ListAgents` and `SendMessage` absent, `Agent` pointer, `Explore` hiding) and A2 (depth-2 `to: "parent"` direct to depth-1 without leaking to main, depth-1 to main, ended sibling revival, `<agent-message from="...">` attribution).
- **Hermetic suites:** `test_subagent_messaging.py` (34/34), `test_mod_cli_doors.py` (42/42), `test_cli_cleanup.py` (21/21), `test_channels_pools.py` (13/13), `test_words_reply.py` (35/35), `test_members.py` (18/18), `test_thin.py` (41/41, 1 APFS skip), `devcloud/tests/unit/test_driver_*.py` (488/488), `sminos` mod suite (1,385/1,385 across 24 files + `claude plugin validate sminos`), `antigravity` mod suite (61/61 + 28/28 driver tests), `tests/mods/typecheck.sh` (6/6 plugins), `tests/skill-links/test-cross-doc-refs.sh`, `tests/codex/test-native-agents.py`, `scripts/lint-shell.sh`, and full GitHub Actions `ci-gate` (all 19 gates green).
- **Independent review (`doperpowers:reviewer-high`):** Four rounds caught and fixed real bugs across delivery fencing (`_verdict_choice`, `delivered_fail`, `durable=True` fsync), read-only discovery (`--no-reap`, `no_reconcile()` inside `reconcile()`), cross-session continuation & move recovery, `bridge-agent-ops` `/clear` session binding, `SearchThreads`/`SpawnThread`/`MessageAgent` input validation and ended-agent deduplication, and Antigravity Neon main-session integration. Two narrow edge boundaries were accepted and logged in `docs/doperpowers/TECH-DEBT.md`.
- **Not run:** Live billed GCP devcloud VM spawn (remote `v: 1`/`v: 2` wire protocol and `sminos_on.py` behavior verified hermetically; live hub/MAWS remote transport is Phase 3).

**Retrospective:**
- Grepping every sibling plugin for `ListAgents`/`SendMessage` earlier would have surfaced `antigravity`'s Neon main-session catalog on day one rather than in Round 3 review.
- Putting structural guards at the lowest layer (`no_reconcile()` inside `reconcile()` itself, `delivered_load_strict` inside `_writable()` and `_verdict_choice()`, `DeliveryFenced` inside `delivered_fail()`) eliminated whole classes of findings in one move compared to patching individual call sites.
