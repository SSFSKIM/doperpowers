# Sminos Phase 3: Unified Hub/MAWS Host Presence & Peer-Machine RPC — Architecture & Acceptance Spec

## Purpose

Make cross-machine agent coordination uniform across every enrolled machine in the org — Macs (`macbook`, `mini`) and cloud devcloud VMs alike — using MAWS's existing blind-hub end-to-end encrypted transport instead of `devcloud vm ssh` screen-scraping.

After this change lands across `MAWS` and `doperpowers`:
- **`ListEnv` (`sminos env`)** reports live hub-backed host presence, spawnability, available project checkouts, permission ceiling, and exact refusal reasons (`offline`, `read-only`, `peer RPC disabled`, `owner policy`, `sminos disconnected`, `needs mawsd/sminos upgrade`, `retired`) without invoking `devcloud vm ls` or GCP/Tailscale CLIs.
- **`SpawnThread` and `sminos spawn --on <machine>`** spawn persistent threads on any online, eligible enrolled machine — Macs (`mini`, etc.) and devcloud VMs identically — over a mutually authenticated, end-to-end encrypted machine-to-machine RL2 channel relayed blindly by `desk-hub`, with at-most-once `opId` idempotency and query recovery on transport drops.
- **`StopThread`, `sminos halt`, and `sminos retire`** stop or retire remote spawned threads on other online enrolled machines with the exact same pinned-session, non-interactive safety guarantees as local threads.
- **`sminos_on.py` and `--asked-from`** are retired; `MAWS` strips the new `MessageAgent` reply line alongside the legacy Bash form (`SMINOS_REPLY_LINE`); and both `to-human` and `MAWS` draw clean fold labels for all six sminos mod tools.

**Context in the 3-phase redesign (advisory, captured for continuity):**
- **Phase 1 (merged in PR #906, `84821858d`):** Thread-first CLI cleanup (`sminos spawn`, `sminos halt`, opaque `sminos say`, filtered `sminos find`, dropped `--on new`).
- **Phase 2 (merged in PR #907, `6da0ee610`):** Six dedicated sminos mod tools (`SpawnThread`, `MessageAgent`, `AgentRegistry`, `ListEnv`, `SearchThreads`, `StopThread`), cross-session subagent addressing (`@<log>/<uuid>.<agentId>`), interruption-safe spawn worker, Antigravity Neon parity.
- **Phase 3 (this spec, cross-repo `MAWS` + `doperpowers`):** Unified hub/MAWS live host presence, confidential at-most-once peer-machine RPC across Macs and VMs, retiring `sminos_on.py`, and MAWS `SMINOS_REPLY_LINE` / `to-human` fold-label parity.

Terms:
- **RL1:** Persistent WebSocket between a machine's `mawsd` endpoint and its `desk-hub` `Relay` Durable Object (`apps/org-protocol/src/relay.ts`, `apps/desk-hub/src/objects/relay.ts`).
- **RL2:** Mutually authenticated SIGMA-I ECDH P-256 + AES-256-GCM end-to-end encrypted channel over RL1's binary channel multiplex (`apps/org-protocol/src/channel.ts`).
- **RL10:** Local Unix socket (`rl10.sock`, 0600 + 256-bit token in `rl10.json`) between `mawsd` and `sminos` on the same machine (`src/endpoint/rl10/server.ts`, `sminos_rl10.py`).
- **Peer-machine channel:** A machine-to-machine RL2 channel (`t: 'p1'`/`'p2'`/`'p3'`, domain `smns-rl2-peer-v1`) authenticated by both machines' org-attested machine keys (`OrgState.machines` or live `MachineCert`), completely isolated from human device RL2 channels (`h1`/`h2`/`h3`).

## Progress

- [x] (2026-12-19) Human partner approved merging Phase 2 PR #907 (`6da0ee610`) and settled Phase 3's four frontier forks (owner-subset + opt-out `allow_peer_rpc`, retire `sminos_on.py` in Phase 3, hub-presence-only `ListEnv`).
- [ ] Architectural spec review (`doperpowers:adversarial-reviewer`) folded into spec.
- [ ] Track A (`MAWS`): `org-protocol`, `desk-hub`, `src/endpoint`, `peer-envelope.ts`, `label.ts` implemented and verified.
- [ ] Track B (`doperpowers`): `sminos` peer RPC + hub-backed `ListEnv` + remote `StopThread`/`halt`/`retire` + `sminos_on.py` retirement + `reply_line()` + `to-human` fold labels implemented and verified.
- [ ] Independent code review (`doperpowers:review-code` high rung) on both `MAWS` and `doperpowers` PRs and CI green.

## Architecture & Binding Commitments

### C1. Live Host Presence & Hub-Only `ListEnv`

**Why:** Today `src/endpoint/rl10/org-directory.ts` hardcodes `online: false` on RL1, forcing `ListEnv` to run `devcloud vm ls` locally and mislabel offline VMs as Macs while hiding live Macs like `mini` and tailnet-enrolled Linux hosts like `dc-linux171-1e68`.

- **RL1 capability negotiation (binding, zero-downtime deploy safe):**
  - Add `RL1_CAPABILITIES.peers = 'peers'` in `apps/org-protocol/src/relay.ts`.
  - `Relay.endpoint()` probes `Registry.keepsPeers()` (matching `keepsProjects()` / `keepsStore()`): older `Registry` builds return `lacksMethod` and `welcome.capabilities` omits `'peers'`. Older endpoints that omit `'peers'` from `hello.capabilities` receive neither `machines-all` nor `machines` frames.
- **Hub presence state & frames (`desk-hub`):**
  - `Registry` stores per-ref live presence (`relay_presence`: `ref`, `online`, `seen`, `peer_rpc`, `read_only`, `allow_peer_rpc`, `ceiling`, `sminos_ready`, `updated`).
  - `Relay` updates `Registry.setRelayPresence(ref, ...)` on `hello` (welcomed → `online: true`), on incoming `{ t: 'peer-status', peerRpc, readOnly, allowPeerRpc, ceiling, sminosReady }` from `mawsd`, and on `retire()` (`online: false`). When `Registry.refreshOnline()` observes a machine's project leases lapse to offline (`1 -> 0`) without a clean socket close, it reconciles `relay_presence.online = 0` too.
  - After `welcome` on a `peers`-capable connection, `Relay` pushes `{ t: 'machines-all', machines: MachinePresence[] }` (keyed by machine `ref`, containing `{ ref, online, seen, peerRpc, readOnly, allowPeerRpc, ceiling, sminosReady }`). On each state change, `Registry` fans out `{ t: 'machines', machine: MachinePresence }` to connected `peers`-capable relays (retrying owed pushes or healing via snapshot on reconnect; failure to push presence never tears down an RL1 connection).
  - Hub-reported presence is **advisory discovery only** (preserving `remote-layer-design.md` §5.9): target machine `B` still enforces every authorization and policy check locally on every RPC.
- **Endpoint `orgDirectory()` enrichment (`MAWS/src/endpoint/rl10/org-directory.ts` + `link.ts`):**
  - `orgDirectory()` joins hub-reported presence ONLY onto machines present in signed `OrgState.machines` or `Certificates` (unlisted hub entries are dropped).
  - For each non-retired machine entry in `org.machines[]`, `mawsd` adds optional fields (ignored by older `sminos`, preserved verbatim by `sminos_uplink.keep_org()` in `daemon/org.json`):
    - `ref`: target `MachineRef`
    - `online`: `boolean` (live hub-reported state; `false` when hub lacks `'peers'` or machine is disconnected)
    - `seen`: ISO timestamp or `null` (most recent of hub presence `seen` and relayed event time)
    - `peer_rpc`: `boolean` (`true` iff hub reports `peerRpc && sminosReady`)
    - `read_only`: `boolean | null`
    - `allow_peer_rpc`: `boolean | null`
    - `ceiling`: `string | null`
    - `owner_eligible`: `boolean` (computed locally by `mawsd` from signed `OrgState` + `Certificates`: `owners(self) ⊆ owners(target)`)
    - `projects`: `Array<{ id: string; name: string }>` (derived from verified `HeldProjects` records for that machine's `ref`, never from unsigned hub assertions)
- **Hub-only `ListEnv` (`sminos_agent_threads.py`):**
  - `hosts_view()` / `env_text()` reads ONLY `daemon/org.json` and local caller context — zero `devcloud vm ls` subprocess calls (owner's ruling).
  - A remote enrolled machine is shown as **spawnable** iff `online == true`, not `retired`, `peer_rpc == true`, `read_only == false`, `allow_peer_rpc != false`, `owner_eligible == true`, and the caller session is eligible to spawn remotely (`caller_spawn_refusal` / route checks pass). Each spawnable row shows `host: "<name>"`, whether it holds a checkout of the caller's project (or its held projects), and its permission `ceiling`.
  - Unavailable rows give the exact first blocking reason: `retired in the org's directory` (only when `include_retired: true`), `offline` (with last-seen time if known), `read-only`, `peer RPC disabled by host policy`, `owner policy does not allow peer RPC from this machine`, `sminos daemon disconnected`, or `needs mawsd/sminos upgrade (peer RPC not advertised)`.
  - Footer states plainly: `New or un-enrolled cloud VMs: run \`devcloud vm ls\` or \`devcloud vm up --enroll\` in Bash, then pass the machine name as \`host\` to SpawnThread.`

### C2. Confidential, Mutually Authenticated Machine-to-Machine RL2 Channel

**Why:** `remote-layer-design.md` §5.9 forbids the hub from reading prompts, diffs, or actions, or forging/replaying remote operations. Reusing RL1's binary channel multiplex + RL2's SIGMA-I / AES-256-GCM framing avoids a second crypto stack, works across NAT/VMs/Macs without SSH, and keeps `desk-hub` 100% blind.

- **Hub blind relay route (`apps/desk-hub/src/worker.ts` + `relay.ts`):**
  - New machine-authenticated WebSocket route: `GET /machine/peer/:ref` (`MACHINE_PEER_SOCKET_PATH`).
  - Authenticated by the calling machine's existing Cloudflare Access service token (`principal.kind === 'machine'`).
  - Worker resolves the caller's `ref` via `registry.machineRefOf(principal.machine)` (returning `409` if unlisted/no-ref), validates `:ref` matches `isMachineRef` and `:ref !== callerRef`, verifies `:ref` belongs to a known org machine or live certificate (or refuses `404`), and forwards the upgrade to target's `Relay` DO (`relayObjectName(org, targetRef)`) carrying `ORG_HEADER`, `REF_HEADER: targetRef`, `PEER_REF_HEADER: callerRef`, `MACHINE_HEADER: principal.machine.name`.
  - `Relay.peer(request)` upgrades the socket with tag `'peer'` and attachment `{ kind: 'peer', peerRef: callerRef, channels: [] }` (separate from `AppAttachment` so member-removal announcements don't confuse peer refs, while machine revocations close peer sockets whose `peerRef` was revoked). It reuses the exact same binary channel multiplex (`[u8 type][u32 channel][payload]`) as `app` sockets, sending `{ t: 'presence', online: boolean }` on connect and forwarding channel frames blindly without inspection.
- **RL2 peer-machine SIGMA-I handshake (`apps/org-protocol/src/peer-channel.ts`):**
  - **Strict domain separation:** `SIGNING_DOMAINS.rl2Peer = 'smns-rl2-peer-v1'` and distinct handshake message types `t: 'p1' | 'p2' | 'p3'` (never overlapping device RL2's `smns-rl2-v1` / `'h1' | 'h2' | 'h3'`).
  - Protocol version: `RL2_PEER_PROTOCOL = { major: 1, minor: 0 }`.
  - Three-flight handshake over any `ByteDuplex`:
    - `p1` (initiator `A` → responder `B`): `{ t: 'p1', protocol, build, capabilities, org, machine: ref_B, peer: ref_A, stateVersion, e, n, cert?: Signed<MachineCert> }`
    - `p2` (responder `B` → initiator `A`): `{ t: 'p2', protocol, build, capabilities, stateVersion, keyId: kid_B, e, n, states?, transitions?, cert?: Signed<MachineCert>, sig, mac }`
    - `p3` (initiator `A` → responder `B`): `{ t: 'p3', keyId: kid_A, states?, transitions?, sig, mac }`
  - Key derivation: identical P-256 ECDH + `SHA-256(canonical(p1) || canonical(p2bare))` salt + HKDF-Extract/Expand under `'smns-rl2-peer-v1 ...'` labels → `kmR`, `kmI`, `i2r`, `r2i`, `channelId`.
  - Signatures & MACs under `SIGNING_DOMAINS.rl2Peer`:
    - `sig(p2)` signs `{ role: 'responder', p1, p2: p2bare }`; `mac(p2)` MACs `{ role: 'responder', machine: ref_B, keyId: kid_B }` under `kmR`.
    - `sig(p3)` signs `{ role: 'initiator', p1, p2: p2bare, p3: p3bare }`; `mac(p3)` MACs `{ role: 'initiator', peer: ref_A, keyId: kid_A }` under `kmI`.
  - **Identity verification on both ends:** Each side resolves the peer's public keys from `OrgState.machines` OR standing unrevoked, unretired, uncontested `Certificates` (`machineKeys`). If `p1`/`p2` includes an optional `cert: Signed<MachineCert>` for a freshly provisioned delegated VM not yet in the peer's cached `Certificates`, the verifier merges it ONLY after passing `verifyMachineCert(state, cert, now)` AND verifying the cert's key is absent from `state.revoked`, `state.retired`, and `certificates.retirements` and does not contest any `OrgState.machines` entry or standing certificate (preventing retired/contested cert smuggling). Org-state catch-up pages (`states`, `transitions`) work identically to `channel.ts` (`behind` + `connectPeerChannel` retry loop).
  - **Complete route isolation on `B`:** When `mawsd` receives a binary channel `open` on RL1, it peeks the first message's `t` (canonical JSON object): `'h1'` routes to device `Channels` (`acceptChannel`), `'p1'` routes to `PeerChannels` (`acceptPeerChannel`). A peer-machine channel ONLY accepts `{ t: 'peer-act' | 'peer-query' | 'peer-tombstone' | 'ping' | 'pong' | 'state' }` and can NEVER invoke device `call`/`act`/`sub`/`stream`/`decide`/`shell` routes.
  - **Lifecycle:** Initiator `mawsd` opens peer channels on demand and pools per target `ref` with a short idle close (60 s) so orgs do not hold persistent N×N sockets. On every `OrgState` adoption or certificate retirement, responder `mawsd` re-verifies every open peer channel synchronously and closes (`removed`) any peer whose key was revoked/retired or that lost owner-subset standing.

### C3. Target Authorization, Opt-Out Policy (`allow_peer_rpc`), & Operation Semantics

**Why:** A peer machine acts without per-action human Touch ID. Security rests on cryptographic machine identity, owner-subset containment, explicit opt-out policy on personal Macs, permission-mode ceilings, known-checkout confinement, and strict pinned-session checks for `halt`/`retire`.

- **Opt-out policy flag (binding, owner's ruling):**
  - Extend `Policy` in both `MAWS` (`src/endpoint/state/store.ts`, `policy.ts`, `answers.ts`, `cli.ts`) and `doperpowers` (`sminos_policy.py`, `sminos.py`) with optional `allow_peer_rpc?: boolean` (defaults to `true` when omitted, preserving all existing `policy.json` files without migration; corrupt non-bool values fail closed as `read_only: true, allow_peer_rpc: false`).
  - CLI toggles: `mawsd endpoint policy [--read-only on|off] [--ceiling MODE|settings] [--peer-rpc on|off]` and `sminos daemon policy [--read-only on|off] [--ceiling MODE|settings] [--peer-rpc on|off]`.
  - Synced over RL10 `policy` / `policy-set` frames and published up RL1 in `peer-status`.
- **Ordered authorization on target `mawsd` (`src/endpoint/peer-rpc.ts`) — first failure refuses `{ t: 'peer-ack', opId, state: 'refused', code, message }`:**
  1. Authentic peer channel (`ref_A` live, unrevoked, unretired, uncontested in `B`'s current `OrgState` + `Certificates`).
  2. Shape & freshness: `opId` (`[A-Za-z0-9_-]{16,128}`), `opCreated` within `OP_HORIZON_S`, `created` within `FRESH_MS` (60 s), `org === B.org`, `target === ref_B`, `peer === ref_A`, `rpc` in `('peer.spawn', 'peer.stop')`, `project` valid UUID, `args` valid plain object with allowlisted fields only (no arbitrary flags, env vars, or settings paths).
  3. Machine policy on `B`:
     - Head past max age (`state-too-old`, matching `authorize.ts`).
     - `policy.read_only === true` → `'read-only'`.
     - `policy.allow_peer_rpc === false` → `'peer-rpc-disabled'`.
  4. **Owner-subset rule (binding, owner's ruling):**
     - Resolve `owners_A = ownerMembers(head, machineOwners(head, certs, ref_A))` and `owners_B = ownerMembers(head, machineOwners(head, certs, ref_B))` (where `'org'` resolves to org admins).
     - Require `owners_A.length > 0` and every member in `owners_A` is in `owners_B` (`owners_A ⊆ owners_B`); otherwise refuse `'grade'`.
     - **Initiator-side session-owner check on `A`:** When `caller.session` is provided to `A`'s `mawsd`, resolve that session's owners from `A`'s RL10 `Members` (`@machine` → `owners_A`). Require every resolved session owner to be in `owners_B` (else refuse `'grade'` before dialing `B`), so a shared session owned by another member on `A` cannot escalate through `A`'s machine key.
  5. Local `sminos` readiness on `B`: `B`'s RL10 uplink must be connected and have advertised `'peer-rpc'` (else `'unavailable'`).
- **Execution & at-most-once `opId` ledger on target `sminos_rpc.py`:**
  - Add `'peer.spawn'` and `'peer.stop'` to `RL10_RPC_NAMES` (gated behind RL10 `hello` capability `'peer-rpc'`).
  - Bind peer ops in `daemon/rpcs.json` with `peer: ref_A` and `fingerprint` (SHA-256 of canonical `{ rpc, project, peer: ref_A, target: ref_B, args }`), setting `member: "peer:" + ref_A` so peer ops are completely namespace-separated from human member IDs (32 hex) in `CONFLICTING` checks and `query`/`tombstone` responses: a peer machine can query/tombstone ONLY its own `peer: ref_A` ops and can never inspect or collide with human device ops or another peer's ops.
  - **`peer.spawn`:**
    - Allowed `args`: `alias?` (optional short alias; omitted → `thread-<6-hex>`), `task` (required non-empty string, ≤ 256 KiB), `cwd?` (optional absolute or `~/...` path on `B`), `remote?` (optional normalized git remote key for checkout disambiguation), `channel?` (optional list of channel UUIDs), `no_channel?` (bool), `model?`, `effort?`, `permission_mode?` (default `'auto'`), `brief?`, `worktree?`, `agent?`, `by?` (`{ session, project, alias?, agent?, report_to?, by_agent? }` validated strictly against `UUID_RE`, `AGENT_ID_RE`, and `@<log>/<target>` address grammar).
    - Policy check: `permission_mode` defaults to `'auto'` and MUST NOT exceed `B`'s resolved `policy.ceiling` (refuses `'above-ceiling'`; never silently escalates above `'auto'` when `ceiling` is `'bypassPermissions'`).
    - Checkout resolution on `B` (`sminos_policy.peer_checkouts(project, remote=None)`):
      - Base set: `sminos_policy.known_checkouts(project)` (project root, previously joined session dirs, `mawsd`-declared locations).
      - Safe devcloud/clone discovery: also scan immediate child directories of `~/Developer/GitHub` (skipping `sminos.read_refused`, rejecting symlinks escaping `~`, requiring `sminos.resolve_project(cand).id == project.id`, and matching `remote_key(origin_url(cand)) == remote` when `remote` is provided) so newly booted devcloud VMs (`devenv up`) and fresh clones on `mini` work on first spawn without allowing arbitrary directories.
      - If `args.cwd` is given: expand leading `~/` against `B`'s home, require realpath match in allowed checkouts (else `'unknown-checkout'`).
      - If `args.cwd` is omitted: if 1 allowed checkout → use it; if >1 and `project.root` is among them → use `project.root`; if 0 → `'unknown-checkout'`; if >1 without a clear root → `'ambiguous-checkout'` naming the candidate paths.
    - Channels: validate every requested channel UUID is a known non-retired channel in `B`'s org directory (else `'unknown-channel'` before claiming/launching); place after spawn via `sminos_channels.place_spawned` and include placement results in the returned payload.
    - Spawns via `sminos.spawn_here` with `stamp="rpc_nonce=" + op` (enabling crash reconciliation in `sminos_rpc.reconcile()` identical to desk `spawn`), `thread` reporting context from `args.by`, and `owners` copied/attested as `@machine` on `B`.
    - Returns `{ session, short, alias, project, cwd, machine, channels?, note? }`.
  - **`peer.stop`:**
    - Allowed `args`: `session` (required UUID), `mode` (`'halt' | 'retire'`), `force?` (bool, only with `'halt'`), `purge?` (bool, only with `'retire'`).
    - Strictly checks that `session` belongs to a **spawned thread (seat)** on `B` in `project` — refuses interactive/human-opened sessions and non-seat sessions (`'unsupported'`).
    - Runs pinned-session stop/retire logic under `launch_hold(thread_id)` (shared core with `cmd_stop_thread`): refuses if `session` is no longer the thread's current session (`'stale-session'`), enforces `wake_refusal` on `halt` unless `force`, verifies `process_holds` confirms process stopped cleanly before returning `done`, and honors `purge` (worktree/record cleanup) on `retire`.
    - Returns `{ session, alias, mode, status, purged? }`.

### C4. Local RL10 Peer Door (`peer-hello`) & `sminos` Client Flow

**Why:** `sminos daemon uplink` holds the single persistent `hello` connection on `rl10.sock`. Short-lived `sminos` CLI processes (`sminos spawn --on`, `sminos halt`, `sminos retire`, `sminos stop-thread`) and `SpawnThread`'s detached `thread-worker` must issue peer RPCs without disrupting the uplink or adding a second daemon hop through `sminos-dianosis`'s event-driven loop.

- **Multi-client short-lived peer door on `Rl10Server` (`MAWS/src/endpoint/rl10/server.ts` + `link.ts`):**
  - On `rl10.sock`, if the first JSON line after connect is `{ t: 'peer-hello', token }` with a matching 64-hex token from `rl10.json`, `Rl10Server` hands the socket to a dedicated `peerClient` handler WITHOUT replacing `#current` (the persistent uplink) and enforces a bounded concurrent peer-client cap (e.g., 32) and idle timeout.
  - Peer client protocol (newline-delimited JSON, same 1 MiB line limit):
    - Request: `{ t: 'peer-rpc', target, opId, opCreated, rpc: 'peer.spawn' | 'peer.stop', project, args, caller?: { session, agent? }, timeoutMs? }` OR `{ t: 'peer-query', target, opId, opCreated, timeoutMs? }`.
    - Response: `{ t: 'peer-result', opId, state: 'done', result }` | `{ t: 'peer-result', opId, state: 'refused', code, message }` | `{ t: 'peer-result', opId, state: 'failed', code, message }` | `{ t: 'peer-result', opId, state: 'unknown', reason }` | (for query) `{ t: 'peer-result', opId, state: 'in-progress' | 'not-received' | 'expired' | 'unavailable', outcome? }`.
  - `mawsd` resolves `target` (machine name or `MachineRef`) via `directoryMachines(head, certs, now)` (refusing unknown, retired, contested, or self), checks initiator session owners, opens/reuses the RL2 peer channel to `targetRef`, sends `peer-act` / `peer-query`, waits up to deadline, and returns the single `peer-result` frame.
- **`sminos_peer.py` (stdlib-only Python client in `doperpowers`):**
  - Discovers `rl10.json` via `sminos_rl10.find()` (honoring `SMINOS_RL10` in hermetic tests!).
  - Sends `peer-hello` + `peer-rpc` keyed by a durable `opId`.
  - On transport drop / `unknown` after sending, polls `peer-query` with the same `opId` (bounded retries) so transient network blips recover the exact `done` or `refused` outcome without ever duplicating a spawn or stop!
- **Integration in `sminos_agent_threads.py` and `sminos.py`:**
  - `SpawnThread` (`sminos_agent_threads.py`): remote launches use `sminos_peer.spawn(...)` keyed by `opId = "thread-" + rec["id"]`. Removes `devcloud_hosts()`, `_vm_for()`, `locate()`'s devcloud lookup, and `vm_stop()`'s `devcloud vm ssh` advice (replacing with `StopThread`).
  - `StopThread`, `sminos halt`, and `sminos retire`: when target resolves to a spawned thread on another enrolled machine (`not m.local`), route cleanly through `sminos_peer.stop(...)` pinned to `m.session` and `p.id` (refusing remote interactive sessions locally before even dialing).
  - `sminos spawn --on <machine>`: routes through `sminos_peer.spawn(...)`; keeps `--on new` refusal (exit 2 pointing to `devcloud vm up --enroll`).

### C5. Retiring `sminos_on.py`, `SMINOS_REPLY_LINE`, & `to-human` Fold Labels

- **Retire `sminos_on.py` (binding, owner's ruling):**
  - Remove `sminos/skills/sminos/scripts/sminos_on.py`, `--asked-from` from `sminos.py`, and `sminos/tests/test_on.py`.
  - Update `sminos/hooks/mods/tools-schema.tsx` (`StopThread` now covers local and online remote spawned threads; `ListEnv` / `SpawnThread` descriptions reflect uniform hub presence across Macs and VMs), `sminos/skills/sminos/SKILL.md`, `sminos/CLAUDE.md`, `sminos/skills/sminos/scripts/CLAUDE.md`, `devcloud/skills/vm/SKILL.md`, and `devcloud/CLAUDE.md`.
- **`SMINOS_REPLY_LINE` (`MAWS` + `doperpowers`):**
  - Update `MAWS/src/shared/engine/peer-envelope.ts` so `SMINOS_REPLY_LINE` matches and strips BOTH:
    1. Legacy Bash form (kept permanently for historical transcripts and older machines): `[To reply, run in Bash: /.../sminos say "@<project>/<target> <your reply>"]`
    2. New `MessageAgent` form: `[To reply, use MessageAgent with to: "@<target>"]` (where `<target>` is `[^\s"/]+(?:/[^\s"/]+)?`, covering `@<project>/<short>`, `@<project>/<uuid>.<agent>`, and `@<short>`).
  - Update `doperpowers/sminos/skills/sminos/scripts/sminos.py` `reply_line()` to emit `[To reply, use MessageAgent with to: "%s"] % tag`.
- **`to-human` fold labels (`doperpowers` + `MAWS` parity):**
  - Update `lineFor()` identically in `doperpowers/to-human/hooks/mods/folds.tsx` AND `MAWS/src/renderer/src/owner/view/label.ts`:
    - `MessageAgent`: `to` (string, or non-empty string array joined with `, `) → `Message to ${to}`
    - `SpawnThread`: `name` and/or `host` → `Spawn ${name} on ${host}` / `Spawn ${name}` / `Spawn thread on ${host}` / `Spawn thread`
    - `AgentRegistry`: `scope` (string or array joined with `, `) → `List agents (${scope})` / `List agents`
    - `ListEnv`: `List hosts`
    - `SearchThreads`: `query` → `Search threads "${query}"`
    - `StopThread`: `mode` (`retire` → `Retire`, else `Halt`) + `target` → `${verb} ${target}`
  - Keep `fold-label-cases.json` byte-for-byte unchanged and pinned.
  - Bump modified plugin versions via `scripts/bump-version.sh` (`sminos`, `to-human`, and `devcloud` if modified).

### C6. Scope Boundaries (Explicitly NOT in Phase 3)

- **No production `desk-hub` deployment by agents:** follow `apps/desk-hub/deploy/README.md` (`desk-hub-staging` and hermetic Miniflare tests only; production deploy stays the human's rollout step).
- **No changes to human device RL2 (`smns-rl2-v1` / `h1`-`h3`)**, `Action` (`smns-action-v1`), Touch ID step-up, `sminos send` hidden compatibility verb (`MAWS/src/services/peers/send.ts`), `sminos/types/*` pinned contracts, or `sminos-dianosis`'s event-driven daemon/uplink hot-path modules (`sminos_loop.py`, `sminos_projection.py`, `sminos_members.py`, `sminos_feed.py`, `sminos_executor.py`).
- **No direct Tailnet peer-machine carrier in Phase 3:** all peer-machine channels traverse the blind hub relay (`GET /machine/peer/:ref`) over `ByteDuplex`, guaranteeing uniform reachability across Macs and cloud VMs; direct Tailnet carrier remains an additive future optimization on the same `ByteDuplex` interface.

### Architectural Notes & Pitfalls (Provisional)

- **Rollout order:** `MAWS` (`desk-hub` + `mawsd` + `SMINOS_REPLY_LINE` + fold labels) deploys before `doperpowers` (`sminos` + `to-human`), because `doperpowers` retires `sminos_on.py` and switches `reply_line()` to `MessageAgent`. During mixed-version rollout, RL1 `'peers'` and RL10 `'peer-rpc'` capability flags ensure older hubs/endpoints degrade cleanly without errors or crashes.
- **Zero-copy / fork-safety in `sminos`:** `sminos_peer.py` must import only stdlib + `sminos` / `sminos_rl10` (no Objective-C / CoreFoundation / import-time env caching) so `sminos_executor.py` fork-safety (`tests/test_thin.py`) stays green.
- **macOS TCC protected folders:** `peer_checkouts()` scanning `~/Developer/GitHub` must still guard every stat/resolve with `sminos.read_refused()` and `sminos.git_refused()` and never follow symlinks escaping home.
- **Peer `opId` ledger reconciliation:** `sminos_rpc.reconcile()` already reconciles interrupted `spawn` claims by matching `rpc_nonce=<opId>` on seat records; `peer.spawn` reuses the exact same `rpc_nonce` stamp so a daemon restart between `claim()` and `answer()` never leaves a zombie or duplicate thread. For `peer.stop`, a restart after `claim()` checks whether the pinned session is already stopped/retired before answering `interrupted`.

## Acceptance & Verification

**Verification bar:**
- One independent architectural spec review via `doperpowers:adversarial-reviewer` (astra/high) focusing on RL2 peer-machine cryptography & domain separation, owner-subset authorization, cert smuggling/revocation, at-most-once `opId` isolation, and zero-downtime deploy safety.
- Whole-branch independent code review via `doperpowers:review-code` (`high` rung) on BOTH the `MAWS` PR and the `doperpowers` PR before merge, plus full CI green on both repos.

**End-to-end observable acceptance checks:**
- **A1 (RL2 peer-machine handshake & isolation — `MAWS`):** `pnpm --filter org-protocol test` proves:
  1. `openPeerChannel` / `acceptPeerChannel` mutually authenticate two enrolled machines (both `OrgState.machines` entries and delegation-certified `MachineCert` VMs, including inline `cert` catch-up) and seal/open messages end-to-end with domain `smns-rl2-peer-v1`.
  2. Cross-domain replay (a `smns-rl2-v1` device signature replayed as `p2`/`p3` or vice versa), revoked/retired/contested machine certs, wrong `org`, wrong target `ref`, and tampered frames are all refused.
- **A2 (Hub presence & blind peer relay — `MAWS`):** `pnpm --filter desk-hub test` (Miniflare) proves:
  1. Two endpoints connecting with `capabilities: ['peers']` receive `machines-all` and incremental `machines` updates as machines connect, publish `peer-status` (`readOnly`, `allowPeerRpc`, `ceiling`, `sminosReady`), or disconnect.
  2. Older endpoints without `'peers'` receive no `machines-all`/`machines` frames, and a `Relay` facing a `Registry` lacking `keepsPeers` omits `'peers'` cleanly.
  3. `GET /machine/peer/:ref` authenticates caller via service token, rejects self/unlisted/revoked callers, and relays opaque binary RL2 frames blindly between Machine `A` and Machine `B`'s `Relay` DO.
- **A3 (Endpoint authorization, policy opt-out, & RL10 peer door — `MAWS`):** `pnpm test` over `test/endpoint/` proves:
  1. `mawsd endpoint policy --peer-rpc off|on` persists `allow_peer_rpc`, rejects inbound `peer-act` with `peer-rpc-disabled` when off, and publishes updated `peer-status`.
  2. Owner-subset enforcement admits `owners_A ⊆ owners_B`, refuses `owners_A ⊄ owners_B` (`grade`), refuses `read_only` (`read-only`), refuses initiator sessions whose explicit owner is not in `owners_B`, and closes open peer channels immediately on head adoption revoking `A`.
  3. Peer channels (`t: 'p1'`) NEVER reach device `Channels` routes (`call`/`act`/`sub`/`stream`), and `Rl10Server` serves `{ t: 'peer-hello', token }` without disturbing the persistent uplink connection.
  4. `orgDirectory()` includes hub-reported `online`/`seen`/`peer_rpc`/`read_only`/`allow_peer_rpc`/`ceiling`/`owner_eligible`/`projects` only for org-listed/certified machines.
- **A4 (MAWS `SMINOS_REPLY_LINE` & fold labels — `MAWS` & `doperpowers`):**
  1. `pnpm vitest run src/shared/engine/peer-envelope.test.ts src/renderer/src/owner/view/label.test.ts src/renderer/src/owner/view/label-cases.test.ts` passes with tests for both legacy Bash and new `MessageAgent` reply lines, all 6 sminos mod tool fold labels, and unchanged `fold-label-cases.json` SHA-256.
  2. `bash to-human/tests/mods/run.sh` passes with identical fold labels for all 6 sminos mod tools.
- **A5 (Hermetic end-to-end peer RPC, hub-only `ListEnv`, remote `StopThread`, & `sminos_on.py` retirement — `doperpowers`):**
  1. `sminos env` (`ListEnv`) runs with zero `devcloud` calls, listing live eligible hosts (Macs and VMs identically) as spawnable with checkout/ceiling details and reporting exact refusal reasons for offline, read-only, `peer-rpc` disabled, owner-ineligible, or un-upgraded hosts.
  2. `SpawnThread({ host: "mini", ... })` and `sminos spawn --on mini ...` execute `peer.spawn` through a mock RL10 peer server + real `sminos_rpc.Rpcs` on target `SMINOS_HOME`, auto-resolving known checkouts (including fresh `~/Developer/GitHub/<repo>` clones), enforcing `policy.ceiling`, placing channels, preserving `by`/`thread` attribution, and recovering exact outcomes via `peer-query` on transport drop without duplicate spawns.
  3. `StopThread`, `sminos halt`, and `sminos retire` stop/retire remote spawned threads via `peer.stop` pinned to `m.session`, refusing remote interactive sessions, non-wakeable halts without `force`, and moved sessions.
  4. `sminos_on.py` and `--asked-from` are removed; `sminos spawn --on new` still exits 2 pointing to `devcloud vm up --enroll`; `reply_line()` emits `[To reply, use MessageAgent with to: "..."]`.
  5. Full `doperpowers` suites (`sminos/tests/run-sminos-tests.sh`, `sminos/tests/mods/run.sh`, `to-human/tests/mods/run.sh`, `tests/mods/typecheck.sh`, `tests/skill-links/test-cross-doc-refs.sh`, `scripts/lint-shell.sh`, `scripts/bump-version.sh --since origin/main`, and GitHub Actions `ci-gate`) and `MAWS` `static`/`unit` suites pass.
- **A6 (Staging / live boundary — noted explicitly):** Live production `desk-hub` deploy and live multi-host Mac↔Mac / Mac↔VM smoke test run only after human rollout of `MAWS` + production `desk-hub`; staging (`desk-hub-staging`) or local Miniflare end-to-end two-endpoint test verifies the real wire protocol before PR merge.

## Outcomes & Retrospective

Pending.
