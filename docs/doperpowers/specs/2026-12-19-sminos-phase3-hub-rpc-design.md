# Sminos Phase 3: Unified Hub/MAWS Host Presence & Peer-Machine RPC — Architecture & Acceptance Spec

## Purpose

Make cross-machine agent coordination uniform across every enrolled machine in the org — Macs (`macbook`, `mini`) and cloud devcloud VMs alike — using MAWS's existing blind-hub end-to-end encrypted transport instead of `devcloud vm ssh` screen-scraping.

After this change lands across `MAWS` and `doperpowers`:
- **`ListEnv` (`sminos env`)** reports live hub-backed host presence, spawnability, declared usable checkouts, resolved permission ceiling, and exact refusal reasons (`offline`, `read-only`, `peer RPC disabled`, `owner policy`, `ceiling below auto`, `sminos daemon disconnected`, `needs mawsd/sminos upgrade`, `local uplink disconnected`, `retired`) without invoking `devcloud vm ls` or GCP/Tailscale CLIs.
- **`SpawnThread` and `sminos spawn --on <machine>`** spawn persistent threads on any online, eligible enrolled machine — Macs (`mini`, etc.) and devcloud VMs identically — over a mutually authenticated, end-to-end encrypted machine-to-machine RL2 channel relayed blindly by `desk-hub`, with scoped at-most-once `opId` idempotency, atomic `peer-tombstone` absence recovery, and verified reply reachability back to the caller.
- **`StopThread`, `sminos halt`, and `sminos retire`** stop or retire remote spawned threads on other online enrolled machines with the exact same pinned `(project, thread, session)`, non-interactive safety guarantees as local threads.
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
- [x] (2026-12-19) Architectural spec review (`doperpowers:adversarial-reviewer`) folded into spec (baseline `28d918736` → revised in place).
- [ ] Track A (`MAWS`): `org-protocol`, `desk-hub`, `src/endpoint`, `peer-envelope.ts`, `label.ts` implemented and verified.
- [ ] Track B (`doperpowers`): `sminos` peer RPC + hub-backed `ListEnv` + remote `StopThread`/`halt`/`retire` + `sminos_on.py` retirement + `reply_line()` + `to-human` fold labels implemented and verified.
- [ ] Independent code review (`doperpowers:review-code` high rung) on both `MAWS` and `doperpowers` PRs and CI green.

## Architecture & Binding Commitments

### C1. Live Host Presence, Certificate Discovery, & Hub-Only `ListEnv`

**Why:** Today `src/endpoint/rl10/org-directory.ts` hardcodes `online: false` on RL1, forcing `ListEnv` to run `devcloud vm ls` locally and mislabel offline VMs as Macs while hiding live Macs like `mini` and tailnet-enrolled Linux hosts like `dc-linux171-1e68`.

- **End-to-end RL1 capability negotiation (binding, zero-downtime deploy safe):**
  - Add `RL1_CAPABILITIES.peers = 'peers'` in `apps/org-protocol/src/relay.ts`.
  - Matching H5's `store-waits` pattern (`RELAY_SOCKET_URL`), the routing `Worker` declares peer-route support on its internal upgrade URL (`https://machine/socket?reads=waits,peers`). `Relay.endpoint()` advertises `'peers'` in `welcome.capabilities` **only** when BOTH the Worker URL declares `peers` AND `Registry.keepsPeers()` succeeds (same-build `Machine.fetch` serves `/peer`). Older Workers, Registries, or endpoints lacking `'peers'` degrade cleanly without sending or expecting `machines-all`/`machines`/`certs` frames or `GET /machine/peer/:ref` upgrades.
- **Connection-fenced, ordered, lease-bounded hub presence (`desk-hub`):**
  - `Registry` persists per-ref presence in `relay_presence(ref PRIMARY KEY, generation INTEGER, seq INTEGER, rev INTEGER, online INTEGER, seen TEXT, expires INTEGER, endpoint_peer_rpc INTEGER, sminos_peer_rpc INTEGER, read_only INTEGER, allow_peer_rpc INTEGER, ceiling TEXT)`.
  - Every `Registry.setRelayPresence(ref, update)` carries the connection's `(generation, seq)` (monotonic within a generation; `Relay` increments `seq` per status write) and checks strictly: updates with `generation < stored.generation`, or `generation === stored.generation && seq <= stored.seq`, are ignored — so a predecessor `Relay` connection retired after its replacement installed (`Relay.endpoint` installs before retiring) can never clobber the newer connection's presence.
  - On `Relay.hello()` (welcomed), `Relay` publishes `online: true, endpointPeerRpc: current.endpointPeers, sminosPeerRpc: false, readOnly: null, allowPeerRpc: null, ceiling: null, expires: now + LEASE_MS` at `(generation, seq=1)` (resetting readiness until the fresh connection sends `peer-status`).
  - On `Relay` receiving `{ t: 'peer-status', sminosPeerRpc, readOnly, allowPeerRpc, ceiling }` from `mawsd`, `Relay` updates `Registry.setRelayPresence` at `(generation, ++seq)` with refreshed `expires: now + LEASE_MS`.
  - **Independent heartbeat expiry (no project required):** On `Relay.heartbeat` (`hb`), whenever the stored lease has less than half its TTL remaining, `Relay` renews `expires = now + LEASE_MS` in `Registry` (fenced by `generation`). `Registry.alarm()` sweeps any `relay_presence` row with `online = 1 AND expires <= now` to `online = 0` and broadcasts a `machines` delta — so even a welcomed machine with zero opened projects that vanishes without a TCP close transitions offline within `LEASE_MS`.
  - On `Relay.retire()`, `Relay` publishes `online: false` at `(generation, ++seq)`.
  - Every committed presence mutation increments a monotonic `Registry` presence revision `rev`. After `welcome` on a `peers`-capable connection, `Relay` sends `{ t: 'machines-all', rev, machines: MachinePresence[] }`; on each mutation, `Registry` pushes `{ t: 'machines', rev, machine: MachinePresence }` to connected `peers`-capable relays. `mawsd` drops any `machines` delta whose `rev <= snapshotRev` or `rev <= lastRev[ref]`, preventing snapshot-vs-delta regressions.
  - Hub-reported presence is **advisory discovery only** (preserving `remote-layer-design.md` §5.9): target machine `B` still enforces every authorization and policy check locally on every RPC.
- **Fresh delegated certificate discovery (binding, closes the 10-minute boot stall):**
  - `Registry.storeCert()` and `Registry.machineRetiresCert()` push `{ t: 'certs' }` to connected `peers`-capable relays.
  - When `mawsd` receives `{ t: 'certs' }`, receives a `machines-all`/`machines` entry whose `ref` is absent from its verified `OrgState` + `Certificates`, or receives a local `peer-rpc` whose `target` does not resolve in its current `directoryMachines(head, certs, now)`, `mawsd` triggers a rate-limited bounded `syncNow()` (`GET /machine/org/state?since=...`, which returns the updated `certificates` set) and rebuilds `orgDirectory()` / retries resolution once.
- **Endpoint `orgDirectory()` enrichment (`MAWS/src/endpoint/rl10/org-directory.ts` + `link.ts`):**
  - `orgDirectory()` joins hub-reported presence ONLY onto machines present in signed `OrgState.machines` or `Certificates` (unlisted hub entries are dropped), and adds top-level `hub_connected: boolean` (set `false` and restated immediately when `hubLink` drops, `true` once `machines-all` arrives on a welcomed hub link).
  - For each non-retired machine in `org.machines[]`, `mawsd` adds optional fields (ignored by older `sminos`, preserved verbatim by `sminos_uplink.keep_org()` in `daemon/org.json`):
    - `ref`: target `MachineRef`
    - `online`: `boolean`
    - `seen`: ISO timestamp or `null`
    - `endpoint_peer_rpc`: `boolean` (target endpoint advertised peer-RPC support)
    - `sminos_peer_rpc`: `boolean` (target's local `sminos` uplink is connected and advertised `'peer-rpc'`)
    - `read_only`: `boolean | null`
    - `allow_peer_rpc`: `boolean | null`
    - `ceiling`: `string | null` (the **resolved effective permission mode**, e.g. `"auto"`, `"default"`, `"bypassPermissions"` — target `mawsd` resolves `policy.ceiling === "settings"` via `settingsDefaultMode()` before publishing `peer-status`!)
    - `owner_eligible`: `boolean` (computed locally by `mawsd` from signed `OrgState` + `Certificates`: `owners(self) ⊆ owners(target)`)
    - `checkouts`: `Array<{ id: string; name: string; path: string }>` (ONLY usable declared locations from verified `HeldProjects` where `loc.state === undefined` — excluding `missing`/`replaced` locations and `known`-only project entries)
- **Hub-only `ListEnv` (`sminos_agent_threads.py`):**
  - `hosts_view()` / `env_text()` reads ONLY `daemon/org.json`, local daemon/uplink liveness, and local caller context — zero `devcloud vm ls` subprocess calls (owner's ruling).
  - **Local staleness guard:** If `org.json`'s `hub_connected` is `false` OR the local `sminos` daemon is not running (`not daemon_runs()`) OR `rl10.json` is absent, `ListEnv` refuses to treat cached remote `online: true` rows as spawnable and reports them unavailable (`"local uplink/hub disconnected — presence stale"`).
  - A remote enrolled machine is shown as **spawnable for `SpawnThread`** iff `online`, not `retired`, `endpoint_peer_rpc`, `sminos_peer_rpc`, `read_only === false`, `allow_peer_rpc !== false`, `owner_eligible`, `ceiling` admits `"auto"` (`MODES.index("auto") <= MODES.index(ceiling)`), and caller preflight (`caller_spawn_refusal` + caller reply-route check) passes.
  - Each spawnable row states `host: "<name>"`, its resolved `ceiling`, and honest checkout visibility (`"declared checkout for <project>"` if `checkouts` contains the caller's project, else `"no declared checkout for <project> (checks ~/Developer/GitHub or pass explicit cwd)"`).
  - Unavailable rows give the exact first blocking reason: `retired in the org's directory` (only when `include_retired: true`), `local uplink/hub disconnected — presence stale`, `offline` (with last-seen time if known), `needs mawsd upgrade (peer RPC not advertised)`, `sminos daemon disconnected or needs upgrade`, `read-only`, `peer RPC disabled by host policy`, `permission ceiling is <ceiling> (below auto)`, or `owner policy does not allow peer RPC from this machine`.
  - Footer: `New or un-enrolled cloud VMs: run \`devcloud vm ls\` or \`devcloud vm up --enroll\` in Bash, then pass the machine name as \`host\` to SpawnThread.`

### C2. Confidential, Mutually Authenticated Machine-to-Machine RL2 Channel

**Why:** `remote-layer-design.md` §5.9 forbids the hub from reading prompts, diffs, or actions, or forging/replaying remote operations. Reusing RL1's binary channel multiplex + RL2's SIGMA-I / AES-256-GCM framing avoids a second crypto stack, works across NAT/VMs/Macs without SSH, and keeps `desk-hub` 100% blind.

- **Hub blind relay route (`apps/desk-hub/src/worker.ts` + `objects/machine.ts` + `objects/relay.ts`):**
  - New machine-authenticated WebSocket route: `GET /machine/peer/:ref` (`MACHINE_PEER_SOCKET_PATH`).
  - Authenticated by the calling machine's existing Cloudflare Access service token (`principal.kind === 'machine'`).
  - Worker resolves the caller's `ref` via `registry.machineRefOf(principal.machine)` (`409` if unlisted/no-ref), validates `:ref` matches `isMachineRef` and `:ref !== callerRef`, verifies `:ref` is a known target ref in the org (`404` if unknown), and forwards the upgrade to target's `Relay` DO (`relayObjectName(org, targetRef)`) via `https://machine/peer` with `ORG_HEADER`, `REF_HEADER: targetRef`, `PEER_REF_HEADER: callerRef`, `MACHINE_HEADER: principal.machine.name`.
  - `Machine.fetch` routes `/peer` to `this.relay.peer(request)`. `Relay.peer(request)` upgrades with tag `'peer'` and attachment `{ kind: 'peer', peerRef: callerRef, channels: [] }`, shares the exact binary channel multiplex (`[u8 type][u32 channel][payload]`) with `app` sockets (`closeAllChannels()`, `map()`, `fromEndpointBinary()`, and `gone()` handle both `'app'` and `'peer'` tags), and sends `{ t: 'presence', online: boolean }` ONLY (never leaking `pending` session counts to peer sockets).
  - If a mid-deploy Worker lacks `/machine/peer/:ref` (`404`) or `503`, initiator `mawsd` maps that to retryable `'unavailable'` (`hub-updating`).
- **RL2 peer-machine SIGMA-I handshake (`apps/org-protocol/src/peer-channel.ts`):**
  - **Strict domain separation:** `SIGNING_DOMAINS.rl2Peer = 'smns-rl2-peer-v1'` and distinct handshake message types `t: 'p1' | 'p2' | 'p3'` (never overlapping device RL2's `smns-rl2-v1` / `'h1' | 'h2' | 'h3'`).
  - Protocol version: `RL2_PEER_PROTOCOL = { major: 1, minor: 0 }`.
  - Three-flight handshake over any `ByteDuplex`:
    - `p1` (initiator `A` → responder `B`): `{ t: 'p1', protocol, build, capabilities, org, machine: ref_B, peer: ref_A, stateVersion, e, n, cert?: Signed<MachineCert> }`
    - `p2` (responder `B` → initiator `A`): `{ t: 'p2', protocol, build, capabilities, stateVersion, keyId: kid_B, e, n, states?, transitions?, cert?: Signed<MachineCert>, sig, mac }`
    - `p3` (initiator `A` → responder `B`): `{ t: 'p3', keyId: kid_A, states?, transitions?, sig, mac }`
  - Key derivation: P-256 ECDH + `SHA-256(canonical(p1) || canonical(p2bare))` salt + HKDF-Extract/Expand under `'smns-rl2-peer-v1 ...'` labels → `kmR`, `kmI`, `i2r`, `r2i`, `channelId`.
  - Signatures & MACs under `SIGNING_DOMAINS.rl2Peer`:
    - `sig(p2)` signs `{ role: 'responder', p1, p2: p2bare }`; `mac(p2)` MACs `{ role: 'responder', machine: ref_B, keyId: kid_B }` under `kmR`.
    - `sig(p3)` signs `{ role: 'initiator', p1, p2: p2bare, p3: p3bare }`; `mac(p3)` MACs `{ role: 'initiator', peer: ref_A, keyId: kid_A }` under `kmI`.
  - **Identity verification on both ends:** Resolves peer keys from `OrgState.machines` OR standing unrevoked, unretired, uncontested `Certificates` (`machineKeys`). If `p1`/`p2` includes inline `cert: Signed<MachineCert>`, it is merged ONLY after passing `verifyMachineCert(state, cert, now)` AND confirming the key is absent from `state.revoked`, `state.retired`, and `certificates.retirements` and contests no `OrgState.machines` entry or standing cert. Org-state catch-up pages (`states`, `transitions`) and `connectPeerChannel` retry on `behind` match `channel.ts`.
  - **Agreed completion signal & complete directional vocabulary (binding):**
    - Immediately after `acceptPeerChannel` succeeds, responder `B` sends either:
      - `{ t: 'peer-ready', ref: ref_B, stateVersion, capabilities }` (the first sealed message that resolves `openPeerChannel`'s `whenFirst(timeoutMs)`), OR
      - sealed `{ t: 'close', reason: 'behind' | 'grade' | 'read-only' | 'peer-rpc-disabled' | 'removed' | 'unavailable', stateVersion? }` to fail fast before any RPC is sent.
    - **Initiator `A` → Responder `B`:**
      - `{ t: 'peer-act', opId, opCreated, created, nonce, rpc: 'peer.spawn' | 'peer.stop', project?: string, args: Record<string, unknown> }`
      - `{ t: 'peer-query', opId, opCreated }`
      - `{ t: 'peer-tombstone', opId, opCreated }`
      - `{ t: 'ping', at?: number }`, `{ t: 'pong', at?: number }`, `{ t: 'state', states?, transitions? }`
    - **Responder `B` → Initiator `A`:**
      - `{ t: 'peer-ready', ref, stateVersion, capabilities }`
      - `{ t: 'peer-ack', opId, state: 'accepted' }` | `{ t: 'peer-ack', opId, state: 'refused', code: string, message: string }`
      - `{ t: 'peer-done', opId, outcome: { state: 'done', result } | { state: 'failed', error: { code, message } } | { state: 'refused', code, message } }`
      - `{ t: 'peer-queried', opId, state: 'done' | 'in-progress' | 'refused' | 'not-received' | 'expired' | 'unavailable', outcome?: unknown }`
      - `{ t: 'peer-tombstoned', opId, ok: boolean, state: string, outcome?: unknown }`
      - `{ t: 'ping', at?: number }`, `{ t: 'pong', at?: number }`, `{ t: 'close', reason: string, stateVersion?: number }`
  - **Complete route isolation on `B`:** When `mawsd` receives a binary channel `open` on RL1, it peeks the first frame's `t`: `'h1'` dispatches to device `Channels` (`acceptChannel`), `'p1'` dispatches to `PeerChannels` (`acceptPeerChannel`). A peer-machine channel NEVER reaches device `call`/`act`/`sub`/`stream`/`decide`/`shell` routes.
  - **Lifecycle:** Initiator `mawsd` opens peer channels on demand and pools per `targetRef` with idle close (60 s). On every `OrgState` adoption or certificate retirement, responder `mawsd` synchronously re-verifies every open peer channel and closes (`removed`) any peer whose key was revoked/retired or that lost owner-subset standing.

### C3. Target Authorization, Opt-Out Policy (`allow_peer_rpc`), Scoped Ledger, & Operation Semantics

**Why:** A peer machine acts without per-action human Touch ID. Security rests on cryptographic machine identity, owner-subset containment, explicit opt-out policy on personal Macs, permission-mode ceilings, known-checkout confinement, verified reply reachability, and pinned `(project, thread, session)` checks for `halt`/`retire`.

- **Opt-out policy flag (binding, owner's ruling):**
  - Extend `Policy` in both `MAWS` (`src/endpoint/state/store.ts`, `policy.ts`, `answers.ts`, `cli.ts`) and `doperpowers` (`sminos_policy.py`, `sminos.py`) with optional `allow_peer_rpc?: boolean` (defaults to `true` when omitted so existing `policy.json` files remain valid and existing default CLI output stays unchanged; written when set to `false` or explicitly toggled; corrupt non-bool fails closed as `read_only: true, allow_peer_rpc: false`).
  - CLI toggles: `mawsd endpoint policy [--read-only on|off] [--ceiling MODE|settings] [--peer-rpc on|off]` and `sminos daemon policy [--read-only on|off] [--ceiling MODE|settings] [--peer-rpc on|off]`.
  - Synced over RL10 `policy` / `policy-set` frames and published up RL1 in `peer-status`.
- **Ordered authorization on target `mawsd` (`src/endpoint/peer-rpc.ts`) — first failure refuses `{ t: 'peer-ack', opId, state: 'refused', code, message }`:**
  1. Authentic peer channel (`ref_A` live, unrevoked, unretired, uncontested in `B`'s current `OrgState` + `Certificates`).
  2. Shape & freshness: `opId` (`OP_ID`), `opCreated` within `OP_HORIZON_S`, `created` within `FRESH_MS` (60 s), `rpc` in `('peer.spawn', 'peer.stop')`, `project` absent/empty only when `rpc === 'peer.spawn'` with explicit `args.cwd` (else a valid project ID accepted by `org-protocol` / `sminos`), `args` plain object with allowlisted fields only (no arbitrary flags, env vars, or settings paths).
  3. Machine policy on `B`: head past max age → `'state-too-old'`; `policy.read_only` → `'read-only'`; `policy.allow_peer_rpc === false` → `'peer-rpc-disabled'`.
  4. **Owner-subset rule (binding, owner's ruling):**
     - Resolve `owners_A = ownerMembers(head, machineOwners(head, certs, ref_A))` and `owners_B = ownerMembers(head, machineOwners(head, certs, ref_B))` (`'org'` → org admins).
     - Require `owners_A.length > 0` and `owners_A ⊆ owners_B` (else `'grade'`).
     - **Initiator-side session-owner check on `A`:** When `caller.session` is provided to `A`'s `mawsd`, resolve that session's owners from `A`'s RL10 `Members` (`@machine` → `owners_A`). Require `session_owners ⊆ owners_B` before dialing `B` (else `'grade'`), preventing privilege escalation by another member's shared session on `A`.
  5. Local `sminos` readiness on `B`: `B`'s RL10 uplink must be connected and have advertised `'peer-rpc'` (else `'unavailable'`).
- **Composite operation ledger key (binding — strict isolation across peers and devices):**
  - Human device ops keep bare `opId` in `sminos_rpc.py` (100% compatible with existing `daemon/rpcs.json` files and `sminos rpc-query`).
  - Peer ops carry `peer: ref_A` across RL10 (`rpc`, `rpc-result`, `rpc-ack`, `query`, `tombstone`) and use the composite ledger/correlation key **`peer:<ref_A>:<opId>`** throughout `sminos_rpc.py` (`ledger`, `flight`, `unwritten`, `query`, `tombstone`, `rpc-ack`, `rpc_nonce`) AND in `MAWS` `rl10/link.ts` (`#queries`, `#tombstones`, result routing).
  - Consequence: two different peers `A1` and `A2` and a human device can concurrently issue the exact same `opId` string with completely independent dispatch, claims, reconciliation, results, queries, and tombstones.
- **`peer.spawn` semantics (`sminos_rpc.py`):**
  - Allowed `args`: `alias?`, `task` (required non-empty string, ≤ 256 KiB), `cwd?` (optional path on `B`, may select a different repo/project than caller's reply project!), `remote?` (optional normalized git remote key), `channel?` (list of channel IDs), `no_channel?` (bool), `model?`, `effort?`, `permission_mode?` (default `'auto'`), `brief?`, `worktree?`, `agent?`, `by?` (`{ session, project, alias?, agent?, report_to?, by_agent? }`).
  - **Target project & checkout resolution (supports cross-repo `cwd` and non-UUID project IDs):**
    - `sminos_policy.peer_checkouts(project, remote=None)` combines `sminos_policy.known_checkouts(project)` PLUS safe immediate-child scan of `~/Developer/GitHub` (skipping `sminos.read_refused`, rejecting symlinks escaping `~`, requiring `sminos.resolve_project(cand).id == project.id`, and matching `remote_key(origin_url(cand)) == remote` when `remote` is provided).
    - When `args.cwd` is **explicitly provided**: `B` expands leading `~/`, checks `not sminos.read_refused(path)` and no symlink escape outside `~`, resolves `target_proj = sminos.resolve_project(path)`, verifies `target_proj` is a known non-retired hub project of `B`'s org AND `realpath(path)` is in `peer_checkouts(target_proj)` (else `'unknown-checkout'` / `'unknown-project'`, each naming the folder and what is wrong with it). Two folders outside `peer_checkouts` are taken since 2026-12-26 (the owner's decision, after a spawn was refused three times in a row), both only for the calling session's own project, `by.project`: any folder that resolves to it, and a folder of no project (it falls back to `B`'s machine project), whose session is placed in it by a join override (the `joins` of its pending launch, `sminos_records.claim`), unless that folder is the home folder or holds a project's checkout. A folder Claude Code was not told to trust is then trusted within the limits of `sminos_trust`. Thus `cwd` can legitimately target a different repo than `by.project` while remaining confined to known checkouts of org hub projects and the caller's own project!
    - When `args.cwd` is **omitted**: `rpc["project"]` (caller's project ID, UUID or valid non-UUID `.smns` project ID) selects `target_proj` on `B`, and `B` resolves `peer_checkouts(target_proj, remote=args.remote)`: 1 match → use it; >1 with `target_proj.root` present → use `target_proj.root`; 0 → `'unknown-checkout'`; >1 ambiguous → `'ambiguous-checkout'` listing paths.
  - **Permission mode ceiling:** `permission_mode` defaults to `'auto'`, refused `'above-ceiling'` if looser than `B`'s resolved `policy.ceiling` (never escalating above `'auto'` when `ceiling` is `'bypassPermissions'`).
  - **Verified reply reachability (binding — preserves `sminos_on.py`'s `hold_to_spawner` & caller reach invariants):**
    - On caller `A` (`sminos_peer.py`): before dialing `B`, run caller-side reply-route preflight (caller session belongs to a project carried by `A`'s enrollment and has reachable default/non-private reach so the child on `B` can reply back).
    - On target `B` (`sminos_rpc.py`): when `args.by` names a spawner session (`by.session`, `by.project`, `by.report_to`), `B` runs `hold_to_spawner` before claiming/launching (bounded wait up to 15 s for RL1 log sync on a fresh host if `by.session` has not appeared in `by.project`'s log yet): confirms `by.project` is carried by `B`'s enrollment and `by.report_to` resolves unambiguously to `by.session` (not missing → `'spawner-unknown'`, not shadowed by an alias collision → `'spawner-shadowed'`).
  - **Channels:** Validate every requested channel ID is a known non-retired channel in `B`'s org directory before claim (`'unknown-channel'`), place after spawn via `sminos_channels.place_spawned`, and return placement outcomes.
  - **Immutable crash-recovery evidence:** Write immutable `spawn_op = scoped_key` and `spawn_session = sid` on the seat record (never overwritten on subsequent wakes/moves) and record `channels_placed` via `self.note(scoped_key, ...)` as each phase commits. On daemon restart, `reconcile()` returns `done` with the original immutable `{ session, short, alias, project, cwd, machine, channels, note }` only when every requested phase (including requested channel placement) is durably confirmed; if launch crashed before the seat was written or placement cannot be proven, it reconciles `failed("interrupted", ...)` rather than returning a replacement session or claiming `not-received`.
- **`peer.stop` semantics (`sminos_rpc.py`):**
  - Allowed `args`: `session` (required UUID), `thread` (required canonical thread ID, included in operation fingerprint), `mode` (`'halt' | 'retire'`), `force?` (bool, `'halt'` only), `purge?` (bool, `'retire'` only).
  - Strictly checks `session` belongs to a **spawned thread (seat)** in `project` on `B` — refuses interactive/human-opened sessions and non-seat sessions (`'unsupported'`).
  - Calls `cmd_stop_thread`'s locked core pinned to **`(project, thread, session)`** under `launch_hold(thread)`: refuses (`'stale-session'`) if the session moved to another thread before RPC arrival OR during lock acquisition; enforces `wake_refusal` on `halt` unless `force`; verifies `process_holds(session)` confirms `(held=False, readable=True)`.
  - **Crash reconciliation:** Records `stop_phase` via `self.note(scoped_key, ...)`. On restart after claim, `reconcile()` confirms `done` ONLY when every requested effect is durably verified (`halt`: thread still pinned to `(thread, session)` and `process_holds` confirmed stopped; `retire`: thread record durably ended, and if `purge` was requested, record durably purged); otherwise reconciles `failed("interrupted", ...)`.

### C4. Local RL10 Peer Door (`peer-hello`), Recovery Contract, & `sminos` Client Flow

**Why:** `sminos daemon uplink` holds the single persistent `hello` connection on `rl10.sock`. Short-lived `sminos` CLI processes and `SpawnThread`'s detached `thread-worker` need peer RPCs without disrupting the uplink or adding a hop through `sminos-dianosis`'s event-driven loop.

- **Multi-client short-lived peer door on `Rl10Server` (`MAWS/src/endpoint/rl10/server.ts` + `link.ts`):**
  - On `rl10.sock`, if the first JSON line is `{ t: 'peer-hello', token }` with a matching 64-hex token from `rl10.json`, `Rl10Server` hands the socket to `peerClient` WITHOUT replacing `#current` (bounded concurrent cap of 32 peer clients + idle timeout).
  - Peer client request frames (newline-delimited JSON, 1 MiB limit):
    - `{ t: 'peer-rpc', target, opId, opCreated, rpc: 'peer.spawn' | 'peer.stop', project?, args, caller?: { session, agent? }, timeoutMs? }` — returns `{ t: 'peer-result', opId, targetRef?, state: 'done' | 'refused' | 'failed' | 'unknown', ... }` (always includes resolved `targetRef` once resolved so the caller can pin it!).
    - `{ t: 'peer-query', targetRef, opId, opCreated, timeoutMs? }` — returns `{ t: 'peer-result', opId, targetRef, state: 'done' | 'in-progress' | 'refused' | 'not-received' | 'expired' | 'unavailable', outcome? }`.
    - `{ t: 'peer-tombstone', targetRef, opId, opCreated, timeoutMs? }` — atomically tombstones `peer:<ref_A>:<opId>` on `B` if not received/in-flight; returns `{ t: 'peer-result', opId, targetRef, ok: boolean, state: 'tombstoned' | 'done' | 'in-progress' | 'refused' | 'expired' | 'unavailable', outcome? }`.
  - **Target resolution + cert refresh:** `mawsd` resolves `target` (machine name or `MachineRef`) via `directoryMachines(head, certs, now)`; if unresolved and not synced recently, runs one bounded `syncNow()` and retries once before refusing `unknown-machine`. Refuses retired, contested, or self targets.
- **Terminal absence & durability contract (binding):**
  - Pre-dispatch endpoint refusals on `B` (`read-only`, `peer-rpc-disabled`, `grade`, `state-too-old`, `bad-shape`) are NOT stored in `B`'s `sminos_rpc` ledger.
  - On transport drop after sending `peer-rpc`, `sminos_peer.py` pins the original `targetRef` and `opCreated` (stored in `spawns/<rid>.json` before first send for `SpawnThread`!) and polls `peer-query(targetRef, opId, opCreated)` with bounded backoff:
    - `done` / `refused` (with durable ledger outcome) → returns that exact outcome.
    - `in-progress` → keeps polling until deadline, then returns `unknown`.
    - `not-received` (either the `peer-act` never arrived, was delayed in flight, or its pre-dispatch refusal was dropped) → calls **`peer-tombstone(targetRef, opId, opCreated)`**!
      - If `peer-tombstone` answers `ok: true` (`tombstoned`): any delayed copy of `peer-act` is now atomically fenced on `B` and can never execute → safe to return `refused` (`"request did not execute on target before connection dropped; tombstoned safely"`).
      - If `peer-tombstone` answers `ok: false` because the delayed `peer-act` arrived first (`done` / `in-progress`): follow that live outcome!
      - If `B` remains unreachable (`unavailable`) → preserve `outcome: unknown` naming `opId`, `targetRef`, and `AgentRegistry`!
- **Integration in `sminos_agent_threads.py` and `sminos.py`:**
  - `sminos_rl10.CAPABILITIES` adds `'peer-rpc'`; `mawsd` advertises `sminosPeerRpc: true` in RL1 `peer-status` only while connected to an `sminos` uplink whose `hello` listed `'peer-rpc'`.
  - `SpawnThread` (`sminos_agent_threads.py`): remote launches use `sminos_peer.spawn(...)` keyed by durable `opId = "thread-" + rec["id"]` and pinned `opCreated` / `targetRef`. Replaces `vm_stop()`'s `devcloud vm ssh` message with `StopThread`.
  - `StopThread`, `sminos halt`, and `sminos retire`: when target resolves to a spawned thread on another enrolled machine (`not m.local`), pin `(p.id, m.thread, m.session)` (refusing remote interactive sessions or missing `m.thread` locally before dialing) and route through `sminos_peer.stop(...)`.
  - `sminos spawn --on <machine>`: routes through `sminos_peer.spawn(...)`; keeps `--on new` refusal (exit 2 pointing to `devcloud vm up --enroll`).

### C5. Retiring `sminos_on.py`, `SMINOS_REPLY_LINE`, & `to-human` Fold Labels

- **Retire `sminos_on.py` (binding, owner's ruling):**
  - Remove `sminos/skills/sminos/scripts/sminos_on.py`, `--asked-from` from `sminos.py`, `sminos/tests/test_on.py`, and `sminos/tests/test-on.sh`. Update `.github/ci-kit.yml` (`sminos-on-devcloud` runs `sminos/tests/test_vm_info.py`) and `sminos/tests/run-sminos-tests.sh` (runs `test_peer_rpc.py`).
  - Update `sminos/hooks/mods/tools-schema.tsx`, `sminos/skills/sminos/SKILL.md`, `sminos/CLAUDE.md`, `sminos/skills/sminos/scripts/CLAUDE.md`, `devcloud/skills/vm/SKILL.md`, and `devcloud/CLAUDE.md`.
- **`SMINOS_REPLY_LINE` (`MAWS` + `doperpowers`):**
  - Update `MAWS/src/shared/engine/peer-envelope.ts` so `SMINOS_REPLY_LINE` matches and strips BOTH:
    1. Legacy Bash form (kept permanently for historical transcripts): `[To reply, run in Bash: /.../sminos say "@<project>/<target> <your reply>"]`
    2. New `MessageAgent` form: `[To reply, use MessageAgent with to: "@<target>"]` (`@[^\s"/]+(?:/[^\s"/]+)?`).
  - Update `doperpowers/sminos/skills/sminos/scripts/sminos.py` `reply_line()` to emit `[To reply, use MessageAgent with to: "%s"] % tag`.
- **`to-human` fold labels (`doperpowers` + `MAWS` parity):**
  - Update `lineFor()` identically in `doperpowers/to-human/hooks/mods/folds.tsx` AND `MAWS/src/renderer/src/owner/view/label.ts` for all 6 sminos mod tools (`MessageAgent`, `SpawnThread`, `AgentRegistry`, `ListEnv`, `SearchThreads`, `StopThread`), preserving `fold-label-cases.json` byte-for-byte parity.
  - Bump modified plugin versions via `scripts/bump-version.sh` (`sminos`, `to-human`, `devcloud`).

### C6. Scope Boundaries (Explicitly NOT in Phase 3)

- **No production `desk-hub` deployment by agents:** staging (`desk-hub-staging`) and hermetic Miniflare tests only; production deploy waits for human rollout.
- **No changes to human device RL2 (`smns-rl2-v1` / `h1`-`h3`)**, `Action` (`smns-action-v1`), Touch ID step-up, `sminos send` hidden compatibility verb (`MAWS/src/services/peers/send.ts`), `sminos/types/*` pinned contracts, or `sminos-dianosis`'s event-driven daemon/uplink hot-path modules (`sminos_loop.py`, `sminos_projection.py`, `sminos_members.py`, `sminos_feed.py`, `sminos_executor.py`).
- **No direct Tailnet peer-machine carrier in Phase 3:** all peer-machine channels traverse the blind hub relay (`GET /machine/peer/:ref`) over `ByteDuplex`.

### Architectural Notes & Pitfalls (Provisional)

- **Rollout order:** `MAWS` (`desk-hub` + `mawsd` + `SMINOS_REPLY_LINE` + fold labels) deploys before `doperpowers` (`sminos` + `to-human`), because `doperpowers` retires `sminos_on.py` and switches `reply_line()` to `MessageAgent`. During mixed-version rollout, RL1 `'peers'` (negotiated across Worker + Relay + Registry) and RL10 `'peer-rpc'` degrade cleanly.
- **Fork safety in `sminos`:** `sminos_peer.py` imports only stdlib + `sminos` / `sminos_rl10` (no Objective-C / CoreFoundation / import-time env caching) so `sminos_executor.py` (`tests/test_thin.py`) stays green.
- **macOS TCC protected folders:** `peer_checkouts()` scanning `~/Developer/GitHub` guards every stat/resolve with `sminos.read_refused()` and `sminos.git_refused()` and never follows symlinks escaping home.

## Acceptance & Verification

**Verification bar:**
- One independent architectural spec review via `doperpowers:adversarial-reviewer` (astra/high) — completed and folded above.
- Whole-branch independent code review via `doperpowers:review-code` (`high` rung) on BOTH the `MAWS` PR and the `doperpowers` PR before merge, plus full CI green on both repos.

**End-to-end observable acceptance checks:**
- **A1 (RL2 peer-machine handshake, completion signal, & isolation — `MAWS`):** `pnpm --filter org-protocol test` proves:
  1. `openPeerChannel` / `acceptPeerChannel` / `connectPeerChannel` mutually authenticate enrolled and delegation-certified machines (including inline `cert` catch-up and `behind` org-state catch-up) using `smns-rl2-peer-v1`, resolving on `peer-ready`.
  2. Cross-domain replay (`smns-rl2-v1` ↔ `smns-rl2-peer-v1`), revoked/retired/contested certs, wrong `org`, wrong `ref`, and tampered frames are all refused.
- **A2 (Hub presence fencing, lease expiry, mixed-version rollout, & blind peer relay — `MAWS`):** `pnpm --filter desk-hub test` (Miniflare) proves:
  1. Connection-fenced `(generation, seq)` presence prevents a retired predecessor connection from overwriting its replacement; replacement resets `sminosPeerRpc` readiness until fresh `peer-status`; snapshot-vs-delta `rev` ordering prevents regression.
  2. Independent heartbeat lease expiry marks a vanished 0-project machine offline via `Registry.alarm()` without waiting for any reconnect.
  3. Mixed Worker/Relay/Registry versions (Worker lacking `?reads=...,peers`, Registry lacking `keepsPeers`, older endpoint without `'peers'`) negotiate cleanly in both directions without advertising broken peer RPC.
  4. `GET /machine/peer/:ref` authenticates via service token, rejects self/unlisted/revoked callers, relays binary RL2 frames blindly, and sends `{ t: 'presence', online }` without leaking `pending` counts.
- **A3 (Endpoint auth, opt-out policy, fresh cert bootstrap, real-dispatcher handshake, & RL10 peer door — `MAWS`):** `pnpm vitest run` over `test/endpoint/` (including real two-endpoint Miniflare hub test) proves:
  1. `mawsd endpoint policy --peer-rpc off|on` persists `allow_peer_rpc`, rejects inbound `peer-act` with `peer-rpc-disabled`, and updates `peer-status`.
  2. Owner-subset enforcement admits `owners_A ⊆ owners_B`, refuses `owners_A ⊄ owners_B` (`grade`), refuses `read_only`, refuses initiator sessions with non-subset explicit owners, and closes open peer channels immediately on head adoption revoking `A`.
  3. Fresh delegated VM bootstrap: previously connected `A` with stale `Certificates` discovers newly certified `B` via `{ t: 'certs' }` / unknown-ref refresh and completes its first peer handshake + RPC through the real endpoint dispatcher (no injected fake `peer-ready`).
  4. Peer channels (`t: 'p1'`) never reach device `Channels` routes; `Rl10Server` serves `{ t: 'peer-hello', token }` without disturbing the persistent uplink; composite `peer:<ref>:<opId>` isolates concurrent identical `opId`s across two peers and a device (including queries and tombstones).
  5. `orgDirectory()` reports independent `endpoint_peer_rpc`, `sminos_peer_rpc`, resolved `ceiling`, `owner_eligible`, `hub_connected`, and only usable (`state === undefined`) declared `checkouts`.
- **A4 (MAWS `SMINOS_REPLY_LINE` & fold labels — `MAWS` & `doperpowers`):**
  1. `pnpm vitest run src/shared/engine/peer-envelope.test.ts src/renderer/src/owner/view/label.test.ts src/renderer/src/owner/view/label-cases.test.ts` passes with both legacy Bash and new `MessageAgent` reply lines, all 6 sminos mod tool fold labels, and unchanged `fold-label-cases.json` SHA-256.
  2. `bash to-human/tests/mods/run.sh` passes with identical fold labels for all 6 sminos mod tools.
- **A5 (Hermetic end-to-end peer RPC, crash recovery, reply reachability, hub-only `ListEnv`, remote `StopThread`, & `sminos_on.py` retirement — `doperpowers`):**
  1. `sminos env` (`ListEnv`) runs with zero `devcloud` calls, respects local uplink/hub staleness, enforces `ceiling >= auto`, distinguishes `endpoint_peer_rpc` vs `sminos_peer_rpc`, and shows honest checkout availability.
  2. `SpawnThread` and `sminos spawn --on` execute `peer.spawn` against real `sminos_rpc.Rpcs` across two `SMINOS_HOME`s: auto-resolving checkouts (including fresh `~/Developer/GitHub/<repo>`), supporting explicit cross-repo `cwd` and non-UUID project IDs, enforcing `policy.ceiling`, verifying `hold_to_spawner` (fresh host wait, alias-shadow refusal, real reply reaching caller main loop and subagent), isolating concurrent identical `opId`s across two peers and a device, and testing delayed-action-vs-query + atomic `peer-tombstone` + dropped pre-dispatch refusal recovery + crash-boundary reconciliation (before seat write, after seat write before channel placement, and after move).
  3. `StopThread`, `sminos halt`, and `sminos retire` execute `peer.stop` pinned to `(project, thread, session)`, refusing remote interactive sessions, non-wakeable halts without `force`, thread moves before RPC arrival and during lock acquisition, and verifying crash-boundary reconciliation for `halt`, `retire`, and `purge`.
  4. `sminos_on.py`, `--asked-from`, `test_on.py`, and `test-on.sh` are removed; `sminos spawn --on new` still exits 2 pointing to `devcloud vm up --enroll`; `reply_line()` emits `[To reply, use MessageAgent with to: "..."]`.
  5. Full `doperpowers` and `MAWS` test/typecheck/lint/version-bump gates pass.
- **A6 (Staging / live boundary — noted explicitly):** Live production `desk-hub` deploy and live multi-host Mac↔Mac / Mac↔VM smoke test run only after human rollout of `MAWS` + production `desk-hub`; local Miniflare two-endpoint test verifies the real wire protocol hermetically before PR merge.

## Outcomes & Retrospective

Implemented across both repositories on branch `sminos-phase3-hub-rpc` (`MAWS` head `e0b04e50d` + `doperpowers` Track B), verified against all binding contracts (C1–C5) and acceptance checks (A1–A5), with A6 live production rollout explicitly held for human review and deployment order (`MAWS` / `desk-hub` first, then `doperpowers`).

**Key findings caught by independent review and CI before PR:**
- Cross-repo channel directory wire alignment (`org-directory.ts` / `keep_org()` emit channels as `kind: "hub"` identified by `is_channel_id()`, not `kind: "channel"`), caught independently by both repo reviewers.
- Explicit `targetRef` pinning on initial `peer-rpc` action frames so a disappeared ref never falls back to a same-named machine, plus `certs_owed` retry delivery on `Registry`'s alarm for dropped certificate retirement pushes.
- Disjoint `loose_key(nonce, peer)` preserving bare device nonces while isolating peer-machine nonces/acks, crash-durable peer ledger commits, revalidation of pinned seat & process absence on `halt`/`retire` reconciliation, and keeping `launching`/`launched` phases open through `SPAWN_TRACE_S` so surviving isolated executors can finish cleanly.
- Synced `rl10-conversation.json` across `MAWS` (`e0b04e50d`, blob `2b070ec68`) and `doperpowers` for `"peer-rpc"` RL10 capability parity.
