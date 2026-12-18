# Phase 2: Dedicated sminos Mod Tools (`SpawnThread`, `Message`, `AgentRegistry`, `ListEnv`, `SearchSessions`, `StopThread`)

## Purpose

Give Claude Code sessions first-class, structured tools for persistent thread spawning, unified agent/peer messaging, discovery, search, and lifecycle control — eliminating Bash shell-quoting hazards, inline `@tag` collisions, and engine tool workarounds — while keeping native `Agent` for short-lived subagents and native `TaskStop` / `end_run` for subagent/shell/monitor teardown.

After this change lands, in any session where the `sminos` mod loads:
- **Spawning (`SpawnThread`, eager):** Any main session or authorized subagent can spawn a fresh persistent sminos thread (locally or onto an existing enrolled devcloud VM) with structured `name`, `brief`, `host`, `cwd`, `worktree`, `channel` / `no_channel`, `model`, `effort`, and `agent` inputs, receiving either the new thread's `@address` immediately or an `accepted` handle whose outcome arrives by message even if the calling turn is interrupted. Native `Agent` remains for short-lived subagents, with a one-sentence `tool.describe` pointer to `SpawnThread`.
- **Messaging (`Message`, eager — replacing hidden `SendMessage`):** One structured, opaque-body messaging tool handles local subagents (by id, name, `"main"`, and `"parent"` so nested subagents can message their immediate parent or siblings with native `<agent-message from="...">` attribution and ended-subagent revival) as well as sminos threads, multi-recipient lists, scoped broadcasts (`broadcast: true`), log notes (`log: true`), channels, notices, and cross-session subagent delivery (`@<log>/<session-uuid>.<agentId>` via `peer-tell`, reviving ended subagents from disk). Native `SendMessage` is hidden from every loop via `tool.offer`.
- **Discovery & search (deferred behind `ToolSearch`):**
  - `AgentRegistry` replaces `ListAgents` (removed via `tool.list`): lists live threads/sessions, subagents (self or another thread's), channels, and `who` lookups, with every row carrying an address `Message` accepts directly.
  - `ListEnv` lists this machine, enrolled org machines, and live/non-live devcloud VMs with spawn eligibility and refusal reasons (ready for Phase 3's live hub/MAWS host presence).
  - `SearchSessions` wraps Phase 1's filtered `sminos find` (`query` + `list`-matching scope filters).
- **Stopping (`StopThread`, deferred):** One destructive tool running at `tool.run` behind PreToolUse and the auto-mode classifier exposes both wake-safe `mode: "halt"` (optional `force`) and permanent `mode: "retire"` (optional `purge`), including `target: "self"` for main sessions (refused from subagents).

**Context in the 3-phase redesign (advisory, captured for continuity):**
- **Phase 1 (merged in PR #906, `84821858d`):** Thread-first CLI cleanup (`sminos spawn` fresh-only + optional alias + channel inheritance + `--agent` + `sminos_worktrees.py`, `sminos halt`, `sminos say --to`/`--broadcast`/`--log`/`--require-session`, filtered `sminos find`, dropped `--on new`, softened "What gets a session" doctrine).
- **Phase 2 (this spec, `doperpowers`):** The six dedicated sminos mod tools, cross-session subagent addressing (`@<log>/<uuid>.<agentId>` + `peer-tell`), interruption-safe thread spawn worker (`sminos_agent_threads.py`), event-driven daemon parity (`sminos_members.py` / `sminos_loop.py` / `sminos_executor.py`), SessionStart mod-aware guidance, and read-only agent `disallowedTools` updates. Single `Agent` tool replacement stays deferred until MAWS / mod TUI is the primary UI.
- **Phase 3 (next, cross-repo `MAWS` + `doperpowers`):** Unified hub/MAWS transport — live online/spawnable host presence feeding `ListEnv`, authenticated confidential at-most-once hub RPC for remote `spawn`/`halt`/`retire` across Macs and VMs, MAWS `SMINOS_REPLY_LINE` / `to-human` fold-label updates, and retiring `sminos_on.py`.

Terms:
- **Thread:** A persistent Claude session tracked by sminos (`sminos_threads.py`) that outlives its process and wakes when addressed.
- **Local subagent / teammate:** An agent loop tracked by the current Claude Code process (`$.agent.list()`).
- **Agent address:** `@<log_id>/<session-uuid>.<agentId>` (or `@<session-uuid>.<agentId>`), pinning a subagent to its exact 36-char session UUID so a message can never misdeliver to a successor session.

## Progress

- [x] (2026-12-18) Phase 1 merged in PR #906 (`84821858d`); live Claude Code 2.1.352 engine probes verified `tool.list` (6 top-level tools + `ListAgents` removal), `tool.offer` (`SendMessage` hidden while `$.agent.call({ tool: 'SendMessage' })` succeeds with native `<agent-message from="...">` attribution for `"main"`, parent, and sibling subagents, plus `Explore` gating on `tool.list` tools), `anyOf` JSON schemas, `Agent` `tool.describe`, and `classic.SessionStart` `sminos_tools` payload mark.
- [ ] Approved spec baseline committed; architectural spec review (`doperpowers:adversarial-reviewer`) folded.
- [ ] Core implementation (Python CLI/daemon/bridge + sminos mods + `doperpowers` agent definitions + tests + docs + version bumps).
- [ ] Whole-branch code review (`doperpowers:reviewer-high`), full `ci-gate` green, and PR opened for review.

## Architecture & Binding Commitments

### C1. Tool Registration, Offering, and Permission Boundaries

All six tools are added as **non-MCP top-level tools** (`mcp: false`) in a single `tool.list` hook in `sminos/hooks/mods/`, removing built-in `ListAgents` in the same answer.

| Tool | Placement | Traits | Permission / Offering Gate |
|---|---|---|---|
| `SpawnThread` | Eager (`isDeferred: false`) | *(writes)* | Runs at `tool.run` (behind PreToolUse + permission check + auto-mode classifier). Hidden by `tool.offer` for `Explore` and `Plan`; withheld by `disallowedTools` in `doperpowers` read-only agent definitions. Refused at runtime in `plan` mode, from unaddressable loops (e.g. workflow agents), or without a valid session UUID. |
| `Message` | Eager (`isDeferred: false`) | *(writes)* | Runs at `tool.run` (behind PreToolUse + permission check + auto-mode classifier). Replaces native `SendMessage`, which `tool.offer` hides (`{ isOffered: false }`) across all loops (`list` and `call`). |
| `AgentRegistry` | Deferred (`isDeferred: true`) | `isReadOnly: true`, `isConcurrencySafe: true` | Runs at `tool.run`. Replaces `ListAgents` (removed in `tool.list`). |
| `ListEnv` | Deferred (`isDeferred: true`) | `isReadOnly: true`, `isConcurrencySafe: true` | Runs at `tool.run`. |
| `SearchSessions` | Deferred (`isDeferred: true`) | `isReadOnly: true`, `isConcurrencySafe: true` | Runs at `tool.run`. |
| `StopThread` | Deferred (`isDeferred: true`) | `isDestructive: true` | Runs at `tool.run` (behind PreToolUse + permission check + auto-mode classifier). Hidden by `tool.offer` for `Explore` and `Plan`; withheld by `disallowedTools` in `doperpowers` read-only agent definitions. |

**Why `tool.list` over `$.tool.register`:** `tool.list` gives clean top-level names (no `mcp__sminos__` prefix), honors `isReadOnly` in `tool.check` (unlike `$.tool.register`, where `isReadOnly` is display-only), respects `disallowedTools` and `tool.offer`, and removes `ListAgents` atomically in the same hook so loops never see both or neither.

**Why `tool.offer` (not `tool.list`) hides `SendMessage`:** Removing `SendMessage` in `tool.list` deletes it from `$.agent.call` too. Returning `{ isOffered: false }` in `tool.offer` removes `SendMessage` from active tools, deferred tools, and `ToolSearch` across all loops while allowing `Message`'s `tool.run` hook to invoke `$.agent.call({ tool: 'SendMessage', input, agentId })` (measured on Claude Code 2.1.352). Executing local sends via `$.agent.call` (rather than `$.session.send`) preserves exact sender `agentId` attribution (`<agent-message from="...">`), revives ended subagents natively, and passes through `doperpowers`'s `resume-agent.ts` `session.send` alias/lazy-revival hook.

**Failing closed:** Every `tool.run` hook carries a `.catch` handler returning `{ deny }` with the reason. Once a call enters `tool.run`, a failure never falls through silently or retries an already-attempted side effect.

**`Agent` pointer (`tool.describe`):** One `tool.describe` hook on `Agent` appends a single sentence directing sessions to `SpawnThread` when work needs a persistent, human-interactive, or long-lived peer session rather than a short-lived subagent.

**SessionStart detection (`TOOLS_MARK = "sminos_tools"`):** A `classic.SessionStart` hook sets `sminos_tools: true` on the payload passed to `smns-guide.sh` (measured on Claude Code 2.1.352). `sminos guide` teaches the six tools only when `sminos_tools` is truthy, and preserves the Phase 1 CLI guide where the mod is not loaded.

### C2. `Message` Tool Contract & Routing

Schema (`inputSchema`):
- `message`: `string` (required, non-empty opaque body — never scanned for `@tags`).
- Destination (mutually exclusive — **exactly one** of `to`, `broadcast: true`, or `log: true` must be supplied; any combination or omission is refused before sending anything):
  - `to`: `string | string[]` — one or more atomic recipients (`"parent"`, `"main"`, a local subagent id/name or teammate name, or a sminos `@` address such as `@alias`, `@project/alias`, `@short`, `@channel/alias`, `@project/<uuid>.<agentId>`).
  - `broadcast`: `boolean` — send to every live session in scope (excluding sender).
  - `log`: `boolean` — record an untagged note in the project log (or channel log with `channel`), waking no one.
- Optional modifiers:
  - `channel`: `string` — channel name/id. Valid with `log` (`--in <channel>`), `broadcast` (`--in <channel>`), or `@` targets in `to` (qualifies bare `@alias` targets to `@<channel>/<alias>`, refusing targets that already include a `/` qualifier). Refused if passed with local non-`@` targets alone or alongside `scope`/`project`/`machine`.
  - `scope`: `'project' | 'here' | 'org'` — valid only with `broadcast: true` (default `'project'` when no `channel`/`project`/`machine` is given; mutually exclusive with `channel`).
  - `project`: `string` — valid only with `broadcast: true` (maps to `--project`; mutually exclusive with `channel`).
  - `machine`: `string` — valid only with `broadcast: true` (maps to `--machine`; mutually exclusive with `channel`).
  - `notice`: `boolean` — sminos `--notice` flag; valid only with sminos `to` or `broadcast` (refused with `log` or local-only targets).
  - `summary`: `string` — optional short preview label forwarded to local `SendMessage` calls.

Validation & routing rules (checked **before** any send runs):
1. Empty `message` (whitespace-only) or empty `to` entry is refused.
2. Any `@` recipient containing unquoted whitespace (e.g. `"@a @b"`) is refused with a hint to pass an array `["@a", "@b"]` (quoted aliases such as `@"my session"` remain valid single tokens).
3. Local targets (entries without leading `@`):
   - `"parent"`: refused from the main loop (`e.agentId === undefined`). From any subagent, resolves via `$.agent.list()` to `me.parentId ?? "main"` (so nested subagents reach their immediate parent subagent and depth-1 subagents reach `"main"`).
   - `"main"`: refused from the main loop. From a subagent, sends to `"main"`.
   - Any other bare target (subagent id, subagent name, teammate name, `name [ref]`): passed directly to `$.agent.call({ tool: 'SendMessage', input: { to: resolved, message, ...(summary && { summary }) }, ...(e.agentId !== undefined && { agentId: e.agentId }) })`.
   - If native `SendMessage` refuses with `No agent named '<name>' is reachable` (and the input wasn't `"parent"`/`"main"`), the hook checks whether sminos knows a live member by `<name>` and appends a hint (`to: "@<name>"`) without silently rerouting.
4. Sminos targets (`@`-prefixed `to` entries, `broadcast: true`, or `log: true`):
   - Requires a valid session UUID from `$.session.id()` (refused otherwise — never writes as the operator).
   - Invokes `sminos say` with `CLAUDE_CODE_SESSION_ID=<session>`, `--require-session`, `--from-agent <e.agentId>` (when called from a subagent), and `message` on stdin:
     - `to` (`@` targets): `sminos say --to <t1> [--to <t2> ...] [--notice] [--from-agent <aid>] --require-session -`.
     - `broadcast: true`: `sminos say --broadcast [--in <channel> | --org | --here | --project <p> | --machine <m>] [--notice] [--from-agent <aid>] --require-session -`.
     - `log: true`: `sminos say --log [--in <channel>] [--from-agent <aid>] --require-session -`.
   - Outcome reporting: exit 0 returns CLI output lines; stdout ending with `nothing was sent` returns `{ deny: text }` (pure refusal); `EXIT_PARTIAL` (5) or any other non-zero exit without `nothing was sent` returns a non-denying structured warning result containing every printed line so the model sees which deliveries succeeded or are uncertain and does not blindly retry.
5. Mixed arrays (`to` containing both local and `@` targets): all entries are validated up front; local targets run via `$.agent.call` and `@` targets run as one `sminos say --to` batch; results are reported per recipient, returning `{ deny }` only when zero deliveries succeeded and a partial/uncertain report whenever at least one succeeded or is uncertain.

### C3. Cross-Session Subagent Addressing, `peer-tell`, and Event-Driven Daemon Parity

- **Address grammar & reservation:**
  - `AGENT_ID_RE = [A-Za-z0-9_-]{1,64}` and `AGENT_NAME_RE = <36-char-uuid>.<agentId>`.
  - `agent_address(log_id, session, agent)` formats `@<log_id>/<session>.<agent>` (or `@<session>.<agent>` when `log_id` is empty).
  - Seat aliases matching `AGENT_NAME_RE` are refused (`alias_refused`).
- **Event fields & sender attribution:**
  - `sminos say` accepts `--from-agent <agentId>` (validated against `AGENT_ID_RE`) and writes `from_agent` onto both project and channel log events.
  - A `to` entry targeting a subagent carries `"agent": <agentId>` alongside `"session": <uuid>` (and `"thread"` in channels).
  - Events targeting a subagent include `AGENT_LABEL` (`[sminos: this message is for your subagent <id>. If it reached you instead, pass it on with Message (or SendMessage) to "<id>" if it still matters]`) as the leading line of the stored text so an older sminos copy or a fallback delivery to the main loop is labelled by construction; direct subagent delivery strips `AGENT_LABEL` (`agent_body`).
- **Delivery into a subagent (`sminos_control.py` + `bridge-agent-ops.tsx`):**
  - `bridge-agent-ops.tsx` adds `peerTellAgent($, agentId, text)` handling bridge command `op: "peer-tell"`: validates `agentId` against `AGENT_ID_RE` and non-empty `text`, then calls `$.session.send({ to: { agentId }, text })` directly (without requiring the agent to still be running in `$.agent.list()`, so ended subagents revive from their transcript).
  - `peer-tell` is **not** in `OPS` (desks never advertise or call it) and **is** in `CONTROL_OPS` (MAWS lane-B observers refuse it with `code: 'lane-b'`).
  - `sminos_control.deliver_agent(session, agent, text)` classifies bridge responses strictly:
    - HTTP 200 `{ ok: true }` → delivered into subagent (`True`).
    - Definite non-delivery (no bridge socket, HTTP 400/404, HTTP 200/409 `{ ok: false, code in ('refused', 'bad-request', 'lane-b', 'launch') }`, or older bridge `unknown op`) → returns refusal reason string; `_routes` falls back to delivering the labelled message to the session's main loop and records the path in `AGENT_PATHS` so `deliver_say` reports accurately to the sender.
    - Ambiguous / lost / timed-out response (`Unanswered`, HTTP 504, unclassified error) → raises `SendFailed("after")` so the event settles `sent?` and is **never** double-delivered to the main loop.
  - In channels, `sminos_channels.agent_entry` requires the target thread's current or continued conversation to match the full session UUID in the agent address, and `agent_stale` settles any queued channel message for an earlier occupant's subagent stale before delivery.
- **Reply lines & MAWS contract preservation:**
  - **Main-loop peer frames** preserve MAWS's exact single-line `SMINOS_REPLY_LINE` format (`[To reply, run in Bash: <path>/sminos say "<tag> <your reply>"]`) with **no** extra line before or after it (so MAWS's `SMINOS_REPLY_LINE` + `SMINOS_NOTE` + `sminosParts()` keep working unchanged until Phase 3). When `from_agent` is set, `<tag>` is `@<project>/<session-uuid>.<agentId>` (already matched by MAWS's `@[^\s"/]+/[^\s"/]+` pattern).
  - **Subagent `peer-tell` deliveries** (which only succeed when the sminos mod is loaded and are never parsed by MAWS's `SMINOS_REPLY_LINE`) close with `[To reply, use Message with to: "main"]` (from own main loop) or `[To reply, use Message with to: "<tag>"]` (from peers or sibling subagents).
- **Event-driven daemon & thin executor parity (`sminos_members.py`, `sminos_executor.py`, `sminos_loop.py`):**
  - Both `sminos._owed` AND `sminos_members.py` (`Cursor.to` / `addressed_past` / `Delivery.owed`) must owe a session's own writer events (`writer_session(w) == sid`) **when and only when** the event is addressed to a subagent of `sid` (`agent_of(e, sid)`) or carries `SPAWN_MARK` (`spawn_request`). Without this parity, `sminos_loop.py` would silently drop async `SpawnThread` outcomes and own-session subagent messages.
  - `sminos_executor.py` (thin `say` path) preserves `.agent` target tags and `--from-agent` cleanly (or hands agent-targeted/from-agent calls cleanly without losing `.agent` metadata), verified under `SMINOS_THIN_TRACE`.

### C4. `SpawnThread` Tool & Interruption-Safe Worker (`sminos_agent_threads.py`)

Schema (`inputSchema`):
- `prompt`: `string` (required, non-empty — initial task passed on stdin).
- `name`: `string` (optional alias; omitted → Phase 1's `--brief` slug + 4 hex or opaque `thread-<6-hex>`, never derived from `prompt`).
- `brief`: `string` (optional short human-readable summary / in-charge line).
- `host`: `string` (optional target machine name; omitted or self → local; live enrolled devcloud VM → `sminos_on.spawn_on`; `"new"` → refused pointing to `devcloud vm up --enroll`; retired/unknown/other Mac → refused clearly naming why).
- `cwd`: `string` (optional working directory).
- `worktree`: `boolean | string` (optional — `true` creates a sminos-managed worktree named after the thread's resolved alias; a string names the worktree explicitly; all lifecycle managed by Phase 1's `sminos_worktrees.py`).
- `channel`: `string | string[]` (optional explicit channel(s); mutually exclusive with `no_channel: true`).
- `no_channel`: `boolean` (optional — opt out of Phase 1's default single-channel inheritance; maps to `--no-channel`).
- `model`: `string` (optional), `effort`: `string` (optional), `agent`: `string` (optional — maps to Phase 1's `--agent <name>`).

Execution & concurrency invariants:
1. Pre-launch mod checks: refuse in `plan` mode, refuse unaddressable subagent loops (`e.agentId` absent from `$.agent.list()`), refuse missing/invalid `$.session.id()`.
2. Detached worker & linearization (`sminos_agent_threads.py`, internal verbs `spawn --thread` / `thread-worker <id>`):
   - Request record persisted under `$SMINOS_HOME/spawns/<rid>.json` (`0600`) after acquiring both `<rid>.wait` and `<rid>.lock`; `<rid>.lock` is handed directly to the `setsid=True` worker via `LOCK_FD` in `os.posix_spawn` so the worker owns it from its first instruction and survives hook aborts / Esc interrupts.
   - Worker calls Phase 1's `spawn_here` (local) or `sminos_on.spawn_on` (existing devcloud VM, carrying `thread` provenance refreshed on retry) — **never** creating VMs (`--on new` stays permanently absent).
   - Call waits up to `--within 5` seconds; under the store `.lock`, `answer` transitions atomically once to `"call"` (if settled in time) or `"message"` (returning `accepted` immediately; worker or sweep delivers the settled outcome to the requesting loop — main or subagent — tagged with `spawn_request: <rid>` (`SPAWN_MARK`)).
   - Idempotent delivery: before writing an outcome message, check the requesting session's log for an existing `SPAWN_MARK == rid` event so a crashed worker or sweep never double-delivers.
   - `duty()` sweep runs in **both** `sminos_daemon.py` and `sminos_loop.py` (`duties` pass), plus at the next `SpawnThread` call when no daemon runs (background sessions without a running daemon are refused up front because nothing would sweep a lost outcome).
   - An interrupted/lost launch after execution began settles as `unknown` naming where to inspect (`AgentRegistry` / `sminos list` / `sminos chat` or `devcloud vm ssh <vm> -- sminos list`) and **never** auto-retries.
   - Subagent provenance: when spawned by a subagent, the thread's `report_to` is the subagent's `@<project>/<session>.<agentId>` address, and `by_agent` is withheld from any audience where `spawnerSession` is withheld (`member_json`).
   - Returned local `@address` is checked via `addresses_session`: uses `@alias` (or `@project/alias`) when unambiguous, else `@<project>/<short>`.

### C5. `AgentRegistry` Tool (Deferred, Replaces `ListAgents`)

Backed by read-only CLI door `sminos registry -` (`sminos_registry.py`, reading one JSON object on stdin, requiring valid `CLAUDE_CODE_SESSION_ID`).

Schema (`inputSchema`):
- `view`: `'all' | 'threads' | 'subagents' | 'channels'` (default `'all'`).
  - `'all'`: current project's threads/sessions (or filtered scope) **plus** caller's own subagents.
  - `'threads'`: threads/sessions only (matching `sminos list` filters).
  - `'subagents'`: subagent tree only (caller's own, or `subagents_of`).
  - `'channels'`: declared channels and their rosters/leads/memberships (`sminos channel list`).
- Thread filters (matching `sminos list`): `org` (boolean), `here` (boolean), `projects` (string[]), `machines` (string[]), `channels` (string[]), `states` (string[]), `words` (string[]), `all` (boolean).
- Subagent filters: `subagents_of` (string — `@address` or alias/short of another thread), `done` (integer — N recently finished subagents), `depth` (integer), `all` (boolean).
- Identity lookup: `who` (string — `"self"` for caller's own identity/address/project/machine/channels, or any `@address`/alias/short/commit/PR for `sminos who`). Mutually exclusive with explicit non-default `view` or filters.

Formatting contract:
- Every reachable thread row opens with the exact `@address` `Message({ to })` takes.
- Every subagent row shows its bare id/name (for local `Message`) and ends with its `@<log>/<uuid>.<agentId>` address (for cross-session sharing).
- Unknown keys, wrong types, or conflicting views fail closed (exit 2) before reading anything.

### C6. `ListEnv` Tool (Deferred)

Backed by read-only CLI door `sminos env` (`sminos_env.py` / `hosts_view` with valid `CLAUDE_CODE_SESSION_ID`).

Schema (`inputSchema`):
- `include_retired`: `boolean` (default `false` — include retired machines from the org directory).

Output contract:
- Header with caller's current environment (machine name, org enrollment status, current project, active channel(s)).
- Host table showing for each machine: `machine`, `spawnable` (`yes` / `no`), and how to target it (`host` omitted for local, `host: "<vm>"` for live enrolled devcloud VMs when `sminos_on.route_refusal(session)` passes) or exact refusal reason (e.g. devcloud VM not live, `sminos_on.route_refusal` reason, other enrolled Mac not yet remotely spawnable until Phase 3 hub RPC, or devcloud CLI missing/unresponsive).
- No `(a new VM)` row; footer states plainly that new VMs are created via `devcloud vm up --enroll` before spawning onto them.
- Schema and text layout stay forward-compatible with Phase 3 swapping in live hub/MAWS host presence.

### C7. `SearchSessions` Tool (Deferred)

Backed directly by Phase 1's filtered `sminos find`.

Schema (`inputSchema`):
- `query`: `string` (required, non-empty natural-language search query).
- Optional scope filters (mapped 1:1 to `sminos find` flags, applied before `FIND_PROMPT_MAX`): `org` (boolean), `here` (boolean), `project` (string), `machine` (string), `state` (string), `channel` (string), `all` (boolean).

Behavior:
- Runs `sminos find` with `CLAUDE_CODE_SESSION_ID` set and `--` before `query`.
- Exit 0 → returns formatted matches (each with its `@address` usable in `Message` / `StopThread`).
- Exit 4 (`EXIT_UNKNOWN`, no matches) → returns non-error result (`no session matches...`) rather than `{ deny }`.
- Any other non-zero exit (prompt over budget, model error, invalid filter) → returns `{ deny }` with the CLI's stderr/stdout and narrowing hint.

### C8. `StopThread` Tool (Deferred, Unified `halt` + `retire`)

Schema (`inputSchema`):
- `target`: `string` (required — thread `@address`, alias, short id, or `"self"`).
- `mode`: `'halt' | 'retire'` (optional, default `'halt'`).
- `force`: `boolean` (optional, default `false` — valid only with `mode: 'halt'`; passes `--force` to `sminos halt`; refused if passed with `mode: 'retire'`).
- `purge`: `boolean` (optional, default `false` — valid only with `mode: 'retire'`; passes `--purge` to `sminos retire`; refused if passed with `mode: 'halt'`).

Safety invariants:
1. Runs at `tool.run` with `isDestructive: true`, behind PreToolUse, permission rules, and the auto-mode classifier.
2. `target: "self"` from a subagent (`e.agentId !== undefined`) is **refused** before invoking the CLI (a subagent must never stop/retire its parent main session; points to ending its turn or `mcp__doperpowers__end_run`).
3. `target: "self"` from the main loop resolves to `$.session.id()` (refused if missing/invalid UUID).
4. Agent addresses (`@<uuid>.<agentId>`) are refused pointing to `TaskStop` for local subagents; multi-target whitespace strings and scope tokens (`@org`, `@here`, `@all`, `@log`) are refused before invoking the CLI.
5. `mode: "retire"` strips a single leading `@` (and unquotes `@"..."`) before passing `-- <target>` to `sminos retire`, and never passes `--owner-unknown`.
6. Native `TaskStop` and `mcp__doperpowers__end_run` are completely untouched.

### C9. Docs, Skills, Guide, Agent Definitions, and Scope Boundaries

- **`sminos` plugin (`1.110.0` → `1.111.0`):**
  - `guide_text()` teaches the 6 dedicated tools (`Message`, `SpawnThread`, `AgentRegistry`, `ListEnv`, `SearchSessions`, `StopThread`) + CLI-only verbs (`chat`, `join`, `channel`, `watch`, `who <commit>`) when `sminos_tools` is truthy, and preserves the Phase 1 CLI guide otherwise.
  - Update `sminos/skills/sminos/SKILL.md`, `sminos/skills/sminos/references/spawn-preamble.md`, `sminos/README.md`, `sminos/hooks/mods/README.md`, `sminos/hooks/mods/CLAUDE.md`, `sminos/hooks/hooks.json`, `sminos/skills/sminos/scripts/CLAUDE.md`, and `docs/whats-inside.md`.
- **`doperpowers` plugin (minor bump via `scripts/bump-version.sh`):**
  - Read-only / non-spawning agent definitions (`agents/adversarial-reviewer.md`, `agents/advisor.md`, `agents/reviewer-high.md`, `agents/reviewer-medium.md`, `agents/reviewer-low.md`, `agents/task-reviewer.md`) add `SpawnThread, StopThread` to `disallowedTools`.
  - `agents/plan-executor.md` and `agents/task-executor.md` note that spawning a persistent thread (`SpawnThread`) does not bypass escalating human decisions up the dispatch chain to the design session.
  - Update `SendMessage` mentions in `agents/advisor.md`, `agents/plan-executor.md`, `skills/execspec/SKILL.md`, and `skills/brainstorming/SKILL.md` so they work naturally whether the sminos mod is active (`Message`) or not (`SendMessage`).
- **Explicitly NOT in Phase 2:**
  - No MAWS or hub protocol changes, no removal of `sminos_on.py` `--on <existing-vm>` / `--asked-from` (Phase 3).
  - No changes to `to-human` (preserves MAWS-pinned `fold-label-cases.json` until Phase 3).
  - No changes to MAWS-pinned contracts: `SMINOS_REPLY_LINE` single-line main-loop reply line, `sminos send --session <uuid>`, `seat spawned:` stdout banner, `list --json` schema, `sminos/types/*`.
  - No single `Agent` tool replacement (deferred until MAWS / mod TUI is primary UI).

### Architectural Notes & Pitfalls (Provisional)

- **Mod loader static rules (`claude plugin validate`):** The engine permits at most one unmatched registration per event per module and forbids passing `$` to non-top-level/non-imported functions or keeping references to hook functions. Use targeted matchers (e.g. `RegExp` tool matchers for `tool.list`-added tools, `{ session_id: /^/ }` for `classic.SessionStart`) and run `claude plugin validate sminos` + `tests/mods/typecheck.sh` on every increment.
- **No `SendMessage` carrier hack needed:** Because `Message` is a `tool.list` tool rather than a `tool.call` rewrite of `SendMessage`, there is no full-width `＠` carrier rewrite and no `sminos:thread@host` type-suffix hack.
- **Forkserver (`sminos_executor.py`) safety:** Any new Python module imported at startup or touched by `say`/`who`/`list`/`record` must respect `IMPORT_ENV`, `SCRIPT_DIR` rerooting, and `FORK_UNSAFE` (`test_thin.py`).
- **Detached worker (`sminos_agent_threads.py`) fd hygiene:** `fcntl.F_DUPFD_CLOEXEC` from `10` before `POSIX_SPAWN_DUP2` onto `LOCK_FD = 3` ensures the worker inherits `.lock` open without `O_CLOEXEC` even if the parent's fd happened to be `3`.

## Acceptance & Verification

Every check below is run against the finished branch before PR creation (hermetic unit/integration suites + localhost-stub real-engine integration checks on Claude Code 2.1.352 + `ci-gate`). Checks requiring live cloud billing (live GCP VM spawn) are explicitly named if not run.

- **A1. Tool pool & offering (real engine via localhost stub + mod tests):**
  - With the sminos mod loaded: `SpawnThread` and `Message` appear in active `/v1/messages` tools; `AgentRegistry`, `ListEnv`, `SearchSessions`, `StopThread` appear in deferred tools; `ListAgents` is absent; `SendMessage` is absent from active tools, deferred tools, and `ToolSearch`; `Agent` description ends with the `SpawnThread` pointer; `Explore` / `Plan` subagents are not offered `SpawnThread` or `StopThread`.
  - Without the mod loaded: native tools and Phase 1 CLI guide are unchanged.
- **A2. `Message` local routing (real engine via localhost stub + mod tests):**
  - Depth-1 subagent `Message(to: "parent", ...)` and `Message(to: "main", ...)` deliver to main with `<agent-message from="...">`.
  - Nested subagent (depth-2) `Message(to: "parent", ...)` delivers directly to its immediate parent subagent (NOT main) with `<agent-message from="...">`; `Message(to: "<sibling-name>", ...)` revives an ended sibling and delivers with `<agent-message from="...">`.
  - Main loop `Message(to: "parent" | "main")` is refused; unknown bare name matching a sminos member includes the `@name` hint without silently rerouting.
- **A3. `Message` sminos routing (hermetic + mod tests + thin executor):**
  - Single and multi-recipient `to: ["@a", "@b"]` deliver opaque bodies (body starting with `@c` reaches only `@a`/`@b`); partial failure returns partial/uncertain outcome without claiming nothing was sent; zero-write refusal returns `{ deny }`.
  - `broadcast: true` with `scope: "project" | "here" | "org"`, `project`, `machine`, or `channel` reaches exactly the scoped live sessions excluding sender.
  - `log: true` (project and `channel`) writes an untagged note waking no one, even if the body starts with `@all`.
  - Mixed local + `@` array validates all entries up front before sending anything; unquoted whitespace in a single `@` string and conflicting mode flags (`to` + `broadcast`, `log` + `notice`, etc.) are refused before sending anything.
  - Missing session UUID is refused (never writes as operator).
- **A4. Cross-session subagent addressing & `peer-tell` (hermetic + mod tests + daemon loop):**
  - Subagent sending `Message(to: "@peer", ...)` records `from_agent` and delivers a peer frame whose single-line `SMINOS_REPLY_LINE` carries `@<project>/<session-uuid>.<agentId>` (passing MAWS's `SMINOS_REPLY_LINE` and `test_words_reply.py`!).
  - Peer replying to `@<project>/<session-uuid>.<agentId>` delivers into that subagent via bridge `peer-tell` (stripping `AGENT_LABEL`, closing with `[To reply, use Message with to: "..."]`), reviving an ended subagent.
  - Definite non-delivery (no bridge, user-stopped agent, MAWS lane-B observer, older bridge) falls back cleanly to main loop with `AGENT_LABEL` intact; ambiguous/timed-out bridge response settles `sent?` and never double-delivers.
  - Channel subagent message to a moved/refilled thread is settled stale before delivery.
  - Event-driven daemon (`sminos_loop.py` / `sminos_members.py`) delivers both self-session subagent messages and `SPAWN_MARK` outcome events identically to the tick loop (`sminos_daemon.py`).
  - Thin executor (`SMINOS_THIN_TRACE`) serves `say --to` with `.agent` tags and `--from-agent` cleanly.
- **A5. `SpawnThread` (hermetic + mod tests):**
  - Local spawn returns `started` with unambiguous `@address`, fresh thread identity, optional alias (slug from `brief` or `thread-<6-hex>`, never from `prompt`), `worktree: true | "<name>"` (via `sminos_worktrees.py`), default single-channel inheritance + `no_channel` + explicit `channel`, and `--agent`.
  - Slow/remote spawn returns `accepted` within `--within`, and worker delivers one idempotent `SPAWN_MARK` outcome message to the requesting loop (main or subagent); worker survives hook abort (`setsid=True`); dead worker swept by `duty()` in both `sminos_daemon.py` and `sminos_loop.py` reports `unknown` with inspection hints and never auto-retries.
  - Subagent spawn sets thread `report_to` to the subagent's agent address and withholds `by_agent` wherever `spawnerSession` is withheld.
  - `host: "new"` is refused pointing to `devcloud vm up --enroll`; another Mac / retired / unknown host is refused clearly; `plan` mode and workflow agents are refused.
- **A6. `AgentRegistry`, `ListEnv`, `SearchSessions` (hermetic + mod tests):**
  - `AgentRegistry` returns project threads + caller's subagents by default, supports all `view`s (`all`, `threads`, `subagents`, `channels`), scope filters, `subagents_of`, `done`, `depth`, and `who` (`"self"` and address/commit/PR lookup); rejects unknown keys/conflicting views (exit 2).
  - `ListEnv` lists local machine, enrolled org machines, live/non-live devcloud VMs (with `route_refusal` explanations), other Macs (not-yet-spawnable), omits retired by default (`include_retired: true` shows them), and never lists `(a new VM)`.
  - `SearchSessions` passes scope filters to `sminos find`, returns exit-4 no-match cleanly (not `{ deny }`), and surfaces over-budget/error refusals cleanly.
- **A7. `StopThread` (hermetic + mod tests):**
  - `mode: "halt"` (default) stops a running local background thread while keeping its seat wakeable (with optional `force` for starting-grace/wake-eligibility); refuses human-opened, interactive, remote, agent-address, and multi-target inputs.
  - `mode: "retire"` permanently retires the thread (stripping leading `@`, supporting optional `purge: true`, refusing `force: true` and never passing `--owner-unknown`).
  - `target: "self"` works from main loop and is refused from subagents.
  - Native `TaskStop` and `mcp__doperpowers__end_run` remain unaffected.
- **A8. Guide, docs, agent definitions, and gates:**
  - `sminos guide` with `sminos_tools: true` teaches the six tools; without `sminos_tools`, teaches Phase 1 CLI verbs.
  - `bash sminos/tests/run-sminos-tests.sh` (all parts), `sminos/tests/mods/run.sh`, `tests/mods/run-mods-tests.sh`, `tests/mods/typecheck.sh`, `claude plugin validate sminos`, `scripts/lint-shell.sh`, `tests/skill-links/test-cross-doc-refs.sh`, `scripts/bump-version.sh --since origin/main HEAD`, and `ci-gate` all pass green.

**Verification call:** One focused architectural spec review (`doperpowers:adversarial-reviewer`) before implementation, followed by whole-branch `doperpowers:review-code` at **high** (`doperpowers:reviewer-high`) and full `ci-gate` at PR time.

## Outcomes & Retrospective

Pending.
