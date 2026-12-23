# Remote workstation · RW2

Test tooling, not an activation or a performance result. MAWS owns
`docs/doperpowers/specs/2026-12-20-remote-workstation-design.md` (RW1–RW3),
`docs/doperpowers/specs/2026-12-20-remote-workstation-interfaces.md` (rw-x2.2,
93a21bb0b), and `test/support/rw/README.md` (rw-x1.1). Product reference here:
ebcf37d2ec259e5837cfafebff9abf4f7415eacc. Ship a compatible MAWS reader first,
then these fixtures. Pin the exact clean test and product SHAs in the rig, not
branch names. The approved hardware run and its private manifest are separate.

## Offline controls

From this checkout with Python 3.12 (stdlib), git and ordinary Unix tools:

```sh
cd sminos/tests/rw2
python3 -B -m unittest test_contract test_terminal test_pace test_producer test_faults test_peer test_spawn test_observer test_cleanup
RW2_PACED=1 python3 -B test_producer.py Machine.test_paced_stream_across_existing_subscription
python3 -B peer.py 0123456789abcdef0123456789abcdef:peer/deliver:macos/relay/quick#0
python3 -B peer.py --release-probe
```

- `test_producer` and `test_faults` run the controller over private pipes.
  Remote means a separate endpoint **stand-in**, the real daemon, provider feed,
  supervised uplink and real bridge child with a stand-in mod. The local control
  uses the bridge directly. No socket ACK, old listing or host stamp is a paint.
  The tests include a withheld first snapshot and distinguish pre-dispatch and
  bridge delay (#801), a confirmed entry followed by endpoint replacement and
  replay of the same operation, and an inbox wake after synthetic idle exit
  (#802). They do not reproduce an old deployment, provider settings or VM load.
- `peer.py` accepts the ten X1 sender-peer scenarios, including local controls.
  It uses real sminos projection, RPC, claim, stop/retire (#803), delivery and
  inbox code with synthetic engine processes. Endpoint, relay, contention slot,
  readiness publication, projection transport, replication, daemon, uplink and
  status transport are stand-ins. The path selects synthetic shaping, not a
  claim about the OS or native relay. A reply is the sending peer's first
  confirmation of all three delivery milestones. Keep `diagnostics` separately;
  the remaining object is an X1 trial. Never pool it with hardware results.
  The release probe tests held debt and reacquisition by a synthetic B owner,
  not the app's idle timer. Use X2 for peer/open.
- `peer_local.py` is a separate one-shot control for the ten local X1
  sender-peer rows, **not** peer/open. Run `python3 -B peer_local.py` once
  per attempt. Private JSON lines, one request at a time; add an integer
  `id` to each, echoed with `ok`. Send `{op:"arm",version:"rw-x2.2",barrier}`
  with the collection-qualified X1 slot; wait for `{ready:true,version,barrier}`.
  Only `{op:"trigger",barrier}` releases it and returns `{trial}`. Send
  `{op:"close"}` for cleanup before acknowledgement; EOF also cleans up.
  A failed control invalidates setup; a non-ok **trial** is evidence.
  Run `python3 -B test_peer_local.py` for scratch functional checks.

  This uses a fresh actual daemon and local lifecycle authorities, not
  self-RPC, an endpoint, or a hub. Jobs are scripted. Delivery follows
  `say --to` through the daemon and real inboxes; bytes count the local
  CLI socket and inbox frames. The held control explicitly halts an
  approval-mode job and checks the daemon's hold and outstanding debt.
  Wake starts from an eligible synthetic idle exit. Ordinary deliberate
  halt still allows automatic wake instead of requiring explicit resume;
  test that gap off clock. A push alone does not confirm entry. Lost-reply
  discards the send result, restarts the sender and checks the same event
  via chat after 2 s. Finding the request is not an entry receipt either.
- The packed X1 export is data, not a second scenario definition. To reproduce
  it, set MAWS to a clean checkout at c4e72377e78ec5d6ce45005c25a7db243709f0f1:

```sh
(cd "$MAWS" && node --experimental-strip-types test/support/rw/cli.ts catalog) | gzip -n -9 >catalog.json.gz
python3 -B test_contract.py
```

`contract.py` checks the canonical export digest, including schema and order.
A changed contract requires a new reviewed pin and matching reference.

## Joint controller

Have the MAWS scratch runner start one process per machine. Example (absolute
paths from the private rig, short private temporary directories; never point
these variables at an existing installation):

```sh
env -i PATH="$PATH" HOME="$scratch_sminos" TMPDIR="$scratch_profile" PYTHONNOUSERSITE=1 \
  python3 -B "$pinned_checkout/sminos/tests/rw2/producer.py"
```

Keep its pipes open. Send the X2 ledger's `start` after the scratch endpoint
serves, with the whole catalog object and explicit bindings. The profile has
`claude-config` and `mawsd/endpoint/rl10.json`; the socket must fit there.
Use a fresh private `mws-*` sminos directory. For local only, use explicit
null endpoint and member. RW1 checks the actual engine/app mapping and owner.
A new generation here means a completed restatement write on the replacement
socket; RW1 still needs a fresh endpoint-side witness. Close or EOF before
the launcher removes either directory. Never publish control data, paths,
frames, diagnostics containing identifiers or a scratch log.

The launcher supplies the process ID and 16-hex build ID independently of
the endpoint descriptor, **also** after replacement. A private exchange
(template; replace each angle-bracket field from the trusted runner):

```text
→ {id:1,op:"start",version:"rw-x2.2",catalog:<X1>,userData:<profile>,sminosHome:<registry>,claudeConfigDir:<engine-store>,rl10Path:<descriptor>,machine:<name>,member:<owner>,endpoint:{pid:<launcher-pid>,build:<pinned-entry-build>}}
← {id:1,ok:true,version:"rw-x2.2",generation:1,cwd:<checkout>,project:<project>}
→ {id:2,op:"reconnected",generation:1,endpoint:{pid:<new-pid>,build:<new-entry-build>}}
← {id:2,ok:true,generation:2}
```

For an isolated stand-in, the launcher names its actual PID and
`endpoint-standin`. The controller checks the descriptor, socket peer and
welcome; a build label alone is not launcher provenance. A stale
generation, faulty witness or ambiguous selection appears as `status.fault`
(`generation`, `witness`, `ambiguous`; otherwise null). Still collect
`finish`: the X1 `executor` is accompanied by `final:{entered,normalized,fault}`.
Use those counts, not an earlier poll, for replay/duplicate checks. Finishing
without releasing a held reply abandons it without posting it.

`finish`, `finishStream` and `overflow` also return `reader` on this private
pipe, never in X1. Match the actual remote `sub` or local page watch ID to
the requesting page and its received data. Null does not attest a reader.
Only the Mac test fixture marks its local page `GET /events` with
`X-MAWS-RW-Watch: <watch UUID>`; an unmarked state stream can establish
attention, not page delivery. A new view needs a fresh reader. For
short-gap replay or a build transition, the same reader can supply an update
if RW1 verifies the intended page (and a replacement vs the pre-transition
reader). When a reader is known at arm time, `arm` accepts its ID as `sub`.

A switch is either: the page kept its reader, and `sub` names it, or it closed
it, and there is no `sub`. `arm` waits up to 3 s for a close still on its way,
refuses with `reader-disagrees` when the host does not hold what the page says,
and answers `reader: "attached"|"detached"`. Attached, only that reader counts,
open to the end; detached, only one subscribed after the arm.

Every `finish` also returns `olderComplete`. True requires all 32 intended
records (24544–24575), by ID and content, written in one or more page
responses on the selected remote reader during `A/older` or `A/long-drop`.
A failed follow-up page does not erase the earlier long-gap current view.
For local history the field stays false: verify disk acquisition in RW1.

A terminal and an operation carry the same ordinal. Arm before the trigger.
Independent targets can be armed together. The sender watches the UI and
checks the expected row IDs, content, order, reachability, owner, absence of
outstanding work and carrier bytes. This producer reports only its own marks.
The optional observers in `observe/` wrap the real modules only in fixture
children; their overhead belongs on both builds. `firstSnapshot` is bridge
arrival, `queued` the reader handing it to the plane, `read` the build request
after consumption, `build` worker completion and `emit` successful writer completion.
A claim is admission; mod entry requires the exact new transcript position.
`normalized` counts loss of the final LF only. An absence audit compares
host history and outstanding claims; it cannot prove the sender or endpoint
withdrew a queue or actually showed a refusal. A cached local view or pane
search with no producer acquisition needs an independent Mac-side witness.
Never upgrade an unknown or skipped hop to a success.

Additional controls (all take `engine`):

- `child` returns the synthetic `agent` for an agent-scoped subscription, four
  records. `overflow` writes 16,384 ordered chunks and a final row. It returns
  `success,count,bytes,reader` for one witnessed output exceeding 2 MiB.
  Match the pre-cut remote reader. Check expiry and a real cursor miss
  separately; a local unwatch needs a new watch, not an overflow. Unreached paced markers have null lag.
- `releaseProbe` checks the existing lane A refusal. `stopProbe` on a spawned
  seat runs an intentional halt and checks it is stopped, not retired. Its
  `eligible` refers to the legacy wake mechanism, **not** to user consent.
  `stopStatus` reports `running,entered,resumes` separately. `idleExit` and
  `delay` are isolated-endpoint fault controls, not native operations.

## Paired peer/open

Use two explicitly authorized, distinct fixture-only machine enrollments in
one generated test org, each with its own controller and pinned checkout.
The launcher supplies verified machine name, immutable ref, org, identity
and isolated endpoint binding, never a production login. Use the MAWS
paired driver to invoke the two controller commands above over private pipes.

1. Start the target. Call its returned checkout and project `cwd` and
   `project`. Start the separate initiator with its own ordinary X2 fields
   **plus** `peerTarget:{machine,ref,org,cwd,project}` from the trusted target
   manifest and that fresh response. Both endpoints must permit peer RPC.
2. On the initiator, `terminal {ordinal,size:"small"}` returns the caller's
   engine. Issue `spawnOn {caller,machine,ref,cwd,project}` with the same target.
   This waits for the initiator's directory before invoking the real peer
   client in default permission mode. A changed checkout, enrollment or
   caller publication fails closed at the sending door or target launch. The target's normal peer executor
   checks the carried project, checkout and reply address. A refusal,
   ambiguity or missing listing is not a reason to start a new job.
3. Pass **both** returned fields to the target: `peer {ordinal,engine,alias}`.
   It verifies the live synthetic job and seat, retains the existing inbox
   and launch history and adds the generated current window and bridge.
   Use `peer {ordinal}` (omit both identifiers, not null) for an isolated
   peer/open or the target-local deliberate halt in A/resume-send, never as
   a fallback when paired peer/open fails.
   Select the exact returned listing over the requested native carrier and
   arm the peer/open barrier, not a second peer RPC. Close both controllers.

## Two-producer peer RPC slots (private rw-x2.2 extension)

One fresh pair per remote X1 `peer-rpc` slot, both on the same enrolled
scratch org. This is not `peer.py`, a local control or a measurement by
itself. Use the paired peer/open bindings above, with the target's exact
checkout already declared through MAWS and the caller's membership
replicated. All controls travel on the original private pipes. A failed
precondition is not an X1 observation; never repeat an ambiguous action.

- For measured spawn start with the caller alone. For the other four
  actions prepare a seat then use target `peer` as above. For retire and
  busy-query use the original five-field `spawnOn`. For stop and busy-stop
  use `rpcSetupHalt` with those five fields and the exact slot's additional
  `barrier`: those synthetic jobs need an already eligible auto ceiling.
  The ordinary halt refuses a default-mode job because it cannot wake it.
  No force, policy change or fallback. Query uses the original spawn claim.
- Source `rpcPlan {barrier,caller}` returns a private `plan`. Check its
  barrier, source and target refs, caller, project and seat against the
  original bindings. Pass the whole object to target `rpcArm {plan}`.
  Calibrate the actual carrier before contention; do not warm cold spawn
  with the subject probe.
- For busy only: source `rpcBusy {barrier}`, then target `rpcHeld {barrier}`.
  Both acknowledge the barrier. An actual unrelated launch gates itself
  for two seconds. Target `blockerLeadMs` measures from its receipt of that
  launch to the start of the hold, rounded down on the same monotonic clock
  (receipt ≤ admission ≤ hold start). Both it and `holdMs` are null outside
  busy slots. Verify the foreground operation reached the same relay slot
  during the hold; time spent starting the blocker isn't contention.
- Source `rpcInvoke {barrier}` returns `sender,end,outcome,violations,seat`.
  End the carrier observation there. Target `rpcFinish {barrier}` returns
  `executor,outcome,violations,holdMs,blockerLeadMs,confirmedSeat`. The executor lacks
  `wireBytes`; the harness supplies that and `probe`. Validate both independent
  results, including incomplete timelines. The sender's `seat` and target's
  `confirmedSeat` are each `{engine,alias}` only for a measured spawn proven
  on that side, null otherwise. A lost reply can leave only the target's
  proof. Compare both before attachment: never substitute the target's
  seat for a missing or mismatched sender receipt. Attach the matching seat
  on the target and verify the listing and replicated seat. A successful
  retry counts only a query of the same claim on the same actors; the
  carrier witness must still verify continuity. Keep the
  60 s sender deadline even when settlement comes later. Allow 360 s for
  `rpcFinish` (330 s observation plus audit) and 450 s for its outer
  control including attachment. The plan, seats and gate times stay outside X1.
  Close both producers, even on failure.

Focused check: `python3 -B -m unittest test_rpc.Pair.test_busy_query`.
The module connects two real supervised daemons over private stand-in
endpoints and a serialized test door. It cannot establish relay behavior,
calibration, hardware results or live agency.
