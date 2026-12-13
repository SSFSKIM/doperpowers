# sminos on events: cost that follows change, not fleet size

Companions: [the polling map](2026-12-13-sminos-on-events-polling-map.md) (every periodic duty of `daemon run` and the uplink at `14b16bbdc`, its cost on the owner's MacBook, and traps T1–T13, which this spec cites by number) and [the file-event spike](2026-12-13-sminos-on-events-fs-events-spike.md) (kqueue, inotify, pidfd and FSEvents measured on that Mac and a Linux VM; prototype loop in [the spike directory](2026-12-13-sminos-on-events-spike/waiter.py)). Paths below are repository-relative; `scripts/` means `sminos/skills/sminos/scripts/`.

## Purpose

sminos is how a fleet of Claude sessions on a machine, and across machines through the MAWS hub, know about and reach each other. Today every part of it learns about change by looking again:
- `daemon run` rebuilds every project's membership every 5 s.
- The uplink stats everything about three times a second, and rebuilds every project whenever any `claude` process starts or ends.
- Each session's bridge child wakes about 13 times a second with nothing to do.
- Each session's Task Board line starts a `sminos` process every minute.
- A qualified `sminos say` reads and reconciles every project's log before it writes.

On the owner's MacBook (35 sessions, 156 projects) that cost a measured 13% plus 12% of a core at idle after the December load fixes (#857, #860). During a load storm the polling, retried in lockstep, held the machine's load average above 200.

**After this work**, one machine runs hundreds of live sessions over about 1,000 projects while sminos costs near nothing when nothing changes. When something changes, the cost follows the change, independent of fleet size and of how long the logs have grown. A peer message, a session's state, a log event and a transcript chunk reach their consumer (the recipient session's inbox, the local MAWS endpoint, an open desk view) within tens of milliseconds of being written, and a `sminos say` reaches the recipient's inbox within 100 ms of being typed. The owner's priorities, in their words: peer messages and remote MAWS app use; Linux devcloud hosts treated equal to the Macs.

**Seeing it work.** The fleet benchmark (milestone M0) shows the whole machine's CPU, wakeups and process launches flat as the synthetic fleet grows from 30 to 300 sessions, and latency from write to consumer in the tens of milliseconds. `daemon status` shows the waiter's coverage and backlog. On the MacBook, `ps` shows `daemon run` and the uplink near 0% at idle.

Terms:
- **Projection:** the daemon's live, queryable model of the machine's sminos state.
- **Hint:** a notification that something may have changed.
- **Obligation:** a piece of work that is not finished yet.
- **Poke:** a hint a sminos writer sends about its own write.
- **Waiter:** the one thread in a process that blocks on all its hints and deadlines.

## Progress

- [x] (2026-12-13) Design approved by the owner (revision 3 of the brainstorm, after a `doperpowers:critique` round and a convergence check); CLI fork A chosen by the owner.
- [ ] Architectural spec review folded.
- [ ] M0 — the fleet benchmark and today's baseline.
- [ ] M1 — the waiter, inputs, recovery, the projection's session layer.
- [ ] M2 — the projection's members, cursors, equivalence with `view_of`.
- [ ] M3 — `daemon run` on the projection: obligations and deadlines.
- [ ] M4 — the uplink on baseline and deltas.
- [ ] M5 — bridges and the Task Board.
- [ ] M6 — the thin CLI.
- [ ] M7 — the idle gate and scale acceptance on both platforms.

## Architecture & Binding Commitments

### Non-negotiables

- **N1. The files stay the source of truth.** Writers do not need to go through the daemon. Every check at the point of effect (a record's policy, a delivery lock, a writer head) still reads the file. Whatever the daemon holds can be rebuilt from the files at any time. *Why:* older sminos copies (1.91 onward are in the plugin cache today), one-shot `daemon tick`s, hooks and the engine all write without asking anyone. A daemon that held the truth would be wrong whenever one of them wrote, and a crash would lose state. A second durable journal of writes was weighed and rejected: those same writers would bypass it, and the writer logs and owed records already give recovery.
- **N2. Hints are never trusted alone.** A hint means "look here". Correctness comes from re-reading what it names, plus a recovery pass (E6) that finds what no hint announced. *Why:* every platform drops or merges events. inotify overflows at 16,384 queued events, and the spike reproduced FSEvents drops under `fseventsd` overload. Mature watchers (watchman, fsnotify, notify) all recrawl.
- **N3. Python standard library only**, with ctypes allowed. No compiled helper. *Why:* sminos ships as plain files to Macs and Linux hosts. The spike shows kqueue, `os.pidfd_open`, epoll and ctypes inotify cover everything needed.
- **N4. One behavior on macOS and Linux.** Only the waiter's kernel interface differs, and both platforms pass the same tests and the same acceptance.
- **N5. An older copy sharing `$SMINOS_HOME` is never broken.** Every new file or protocol is additive and ignorable. An older reader that ignores it keeps working, and an older writer that never pokes is still seen (E2, E6). The generic `daemon/nudge` touch is honored and still sent for as long as supported older copies rely on it.
- **N6. Scope.** This work changes the daemon, the uplink, the bridge child, the Task Board's status path and the CLI's resolution and submission. It does not change:
  - the log's event shapes;
  - the RL10 wire to MAWS;
  - the hub's protocol;
  - the question sheet;
  - how sessions are launched;
  - MAWS itself. MAWS's own latency is measured but not budgeted.

### E1 — the projection, owned by `daemon run`

`daemon run` keeps a generation-tagged, queryable projection of the machine:
- live sessions and their process incarnations (pid plus start time);
- each session's bindings (project, seat, thread), both current and previous;
- each project's member rows, addresses and departures (tombstones);
- per-writer log cursors;
- the Task Board's per-session status;
- what the waiter covers.

It is built from the files at start and kept current from facts (E2). It is never written to disk as truth; a cache of it may be saved to make restarts faster.

**Background reconciliation belongs to `daemon run` alone.** The CLI, hooks, older copies, and the uplink's import and reply delivery still write, so the projection takes in their writes as facts rather than assuming it made them. *Why:* the uplink today runs the same reconcile as the daemon, writes included, on every change to the set of live processes. That is half its CPU, and it blocks on the uplink's consumer thread (T11). Merging the two processes was weighed and rejected: the uplink is optional (enrolled machines only) and crash-isolated, and with one reconciler, merging buys little.

**Equivalence before switching.** No consumer moves off `view_of` until the projection's member rows match `view_of` on the hard cases:
- a session moving between projects;
- joins queued for a writer head;
- hand-offs written by earlier versions;
- a restart over an older store;
- a sender whose notification arrives after its upload.

*Why:* `view_of` carries unsequenced joins, seats, fork suppression, transition and thread de-duplication, and the plane needs previous members for its tombstones. A projection that differs on any of these silently changes who is addressable.

### E2 — facts: pokes, scoped OS events, process exits

Each process that waits for work (`daemon run`; the uplink) has one **waiter**: one thread on one kernel queue, with its sockets and a deadline heap in the same queue.
- On macOS it is kqueue: `EVFILT_VNODE`, `EVFILT_PROC`, timers and sockets.
- On Linux it is epoll holding one inotify fd and a pidfd per watched process.

The waiter emits hints only (`dir changed`, `file changed/gone`, `pid exited`, `deadline`, `readable`, `overflow`), and one platform-independent consumer re-reads what each names.

- **Pokes.** `sminos._append`, the record writers (seats, thread records, session records, the words store) and today's nudge call sites send a datagram to each listening process. It names what was written (E8). Sending never blocks, and a poke is dropped silently when nobody listens or the buffer is full. *Why:* a poke arrives in under a millisecond with the path in hand, on both platforms. It does not depend on macOS's shared `fseventsd`, whose delivery the spike measured at 1–3 s, with losses, while it was overloaded. Pokes are an accelerator: correctness never needs one (N2).
- **OS file events, scoped by what is queried**, not by everything below a directory:
  - the directories of `$SMINOS_HOME` whose entries matter;
  - each config dir's `sessions/`, and each live engine record (the engine rewrites them in place);
  - each config dir's `projects/` root and its first-level directories, where main transcripts live (435 directories on the MacBook against 6,077 in the whole tree; `TranscriptIndex` documents the layout);
  - the transcripts and agent directories of live, subscribed and transitional sessions;
  - on macOS, bounded file watches on recently active writer files. These are for older copies, whose appends a kqueue directory fd cannot see; Linux directory watches report appends by name.

  *Why scoped:* watching every file is impossible: `~/.claude/projects` holds 132,661 files. FSEvents was weighed and is not part of the design. On macOS it reports an append only when the writer closes its file, it is slow and lossy under a shared overload, and scoped kqueue watches cover what sminos queries. It may join later as breadth insurance only if a measured workload is otherwise uncovered.
- **Process exits** of every live engine pid: `EVFILT_PROC`/`NOTE_EXIT` on macOS, which works on pids we did not start and needs no privilege; `pidfd_open` on Linux. On an exit, the projection checks which session and which incarnation it was, and whether another process now holds that session, before it concludes anything. *Why:* `/clear` changes the session under one pid, a pid can be reused, and a Linux zombie can still satisfy `kill(0)`. A killed engine leaves its record behind, so no file event announces its death (T2).

The daemon raises `RLIMIT_NOFILE` at start (launchd's default soft limit is 256). Watch counts are bounded by directories and live sessions, never by writer files (2,182 on the MacBook) or transcripts.

### E3 — a fact updates the projection; nothing rebuilds everything

The router maps each fact to the entities it can affect, and only those are recomputed:
- a log append → that writer's cursor → the reducers it feeds (that project's members, the deliveries it addresses);
- an engine record change → that session (presence, its state candidate);
- a pid exit → that session → its bindings;
- a thread record, seat or session record → the sessions it names.

**Engine record churn costs O(that session).** A busy/idle flip does not rebuild a project. A headless `claude -p` run that belongs to no project costs one record read. That is the T3 trigger, which today rebuilds everything.

**Active cost does not grow with history.** Per-writer cursors fold appended events into the projection's reducers. Late imports, or a replaced or shrunk file, replay only what they affect. Cross-writer append order is never assumed. *Why:* today one appended event re-parses its whole writer file and re-merges the project's history, and machine-wide inputs (`_local_sessions`, `_reconcile`) are walked per project. At 1,000 projects with long histories, that, not idle polling, is the cost of a busy machine.

### E4 — consumers of the projection

- **`daemon run`'s duties** (delivery, state publishing, the thread sweep, release, channels) read it.
- **The uplink** takes a baseline, then ordered deltas, from the daemon over a local socket. An epoch change or a gap makes it take a new baseline (E8). It no longer reconciles. Uploads, host messages, outcomes, member frames and presence are sent when a fact names them. Today that work runs as passes over every project, two to four times a second.
- **The Task Board mod** reads a per-session status file. The daemon rewrites it only when that session's status changes in meaning, and the file names its producer and carries a freshness mark (E8). The mod stats it in-process every 5 s, as it stats the store today, and starts no process. It trusts the file only while a compatible daemon is live; otherwise it falls back to running `task status` on a slow timer. The board's local/SSH address choice is kept. *Why:* status can change with no write to any file (a heartbeat going stale, a pid dying, a deferral crossing midnight, a thread hand-off). Computing it once per machine replaces 300 sessions each computing it. And MAWS rewrites the board's registration every 10 s by atomic replace (`MAWS/src/mawsd/sheet-page/serve.ts`), so a per-session trigger on that directory would start 30 processes a second at 300 sessions.
- **Bridges** hold no file watch of their own: their session's record changes reach them from the daemon. *Why:* Linux allows 128 inotify instances per user by default (`max_user_instances`), and 300 bridges would exhaust it before any other program. A bridge keeps its own detection of parent and socket loss, and a dialog-only fallback for terminal decisions, so it is correct with no compatible daemon or while the daemon restarts. It arms and reads when a dialog opens or its window starts, not only on later record changes.
- **The CLI** resolves addresses and submits through the daemon when a compatible one answers (E7).

### E5 — every unfinished obligation keeps a reason to run again

Today the next poll is the retry for everything. Here, every unfinished obligation is waiting on something concrete:
- a dependency becoming true (a join recorded, a lock freed, a reader reconnected, a policy written);
- queue credit;
- a bounded deadline.

The obligation is reconstructible from the files on restart. Examples today's polling covers implicitly:
- an upload refused at `UPLOAD_AHEAD`;
- a reader waiting to reconnect;
- an interrupted journal;
- a holder grace expiring with no new write;
- a lock that becomes free.

Rules:
- A repeated or duplicate hint never advances a retry or stop counter. A failed delivery's own attempt write is not a new opportunity: today it settles after 60 s, and treating that write as a fact would spend the retry budget at once.
- **Causality, not pass order.** An upload's poke can arrive before the join or policy change it depends on, and "not yet seen" is never read as "absent". Dependent work waits only on its prerequisite, and unrelated work proceeds (T12 restated across producers).
- **Blocking work runs off the control path**, or in bounded slices: delivery to a slow session, unbounded locks, git, recrawls. One slow member never holds up unrelated presence, requests or imports.
- **Tick counts become durations (T5).** A state word is published once it has held for `STATE_HOLD`, about the 5–10 s today's two ticks give. A thread is marked stopped once its process has been gone for `STOP_GRACE`, never while a resume lock is held. Wake due-times, ask expiries (`WORDS_WAIT`), the reply pass, leases, the leave clock (connected time), derive and the hourly sweeps are deadlines on the heap.

### E6 — recovery finds what nobody announced

- A watch is armed before its baseline read, and a path is re-read after re-arming or replacement. Facts that arrive during a scan are kept and applied after it.
- Overflow and drop signals coalesce into one repair with a trailing generation, never one recrawl per signal. (The spike saw 241 drop signals in 10 s on a root stream.)
- On a slow timer (`SWEEP_EVERY`, 60 s provisional), a coverage pass checks two things:
  - **namespace coverage**: new config roots, unknown writers, renamed directories, dead watches;
  - **known contents**: each known writer's and record's stat key against its cursor, with racy keys (changed within the last second, T4) revalidated.

  The second check is what catches an older copy's first append to a cold writer on macOS: that write changes no directory, sends no poke and has no file watch.
- The same pass re-resolves inputs nobody watches (T1): a checkout's `.smns` or git remote, a session the engine relocated. These moves are noticed within `SWEEP_EVERY` instead of today's 5 s. *Why:* watching user repositories risks macOS privacy prompts (T13). These moves are rare, and the cost is stated here rather than hidden.
- An unreadable or torn read is retried. It is never taken as a death or a departure: `end_closed` can journal a real end.
- `daemon status` shows coverage (degraded or full), the oldest unprocessed fact, and repair in progress. Repair latency is measured apart from healthy latency.

### E7 — the thin CLI (owner's fork A)

When a compatible daemon answers, the CLI resolves the address through the projection and submits through it. When none does, it runs today's path, whole. Rules:
- **Fresh or refused.** A resolution is taken against the projection only once the projection has caught up with every fact older than the request. Otherwise the client catches up or refuses, so an alias the projection has not seen yet can never turn an ambiguous tag into a unique send.
- **No fallback after uncertain acceptance.** Once the daemon may have taken the send, the client never resubmits or falls back to the CLI path. It reports the uncertainty, as the CLI does today for an unknown outcome.
- **The client stays small.** The common verbs do not import `sminos.py` (24k lines). The heavy module loads only on the fallback path.
- **Versioned.** Client and daemon negotiate a protocol version (E8). A mismatch means fallback, never a guess.

*Why:* a qualified `sminos say` today pays Python startup, then a read and reconcile of every project's log, before it writes. On a fleet that is most of a peer message's latency, the owner's first priority, and every CLI-spawning hook pays the startup share too.

### E8 — cross-boundary contracts (binding invariants; the shapes are fixed in the milestone that introduces each, and written back here)

| contract | between | invariants |
|---|---|---|
| poke datagram | every sminos writer of this version and newer → `daemon run`, the uplink | versioned, with an unknown field or version ignored; never blocks the writer; loss is harmless (N2); names the kind, the project and the writer or entity |
| projection baseline and deltas | `daemon run` → uplink (local socket) | baseline tagged with an epoch and a generation; deltas ordered and coalescible; a gap or epoch change means a new baseline; a consumer that cannot keep up takes a baseline instead of an unbounded backlog |
| per-session Task Board status file | `daemon run` → the session's mod | names its producer and protocol version, plus a freshness mark; rewritten only on a change in meaning; the mod trusts it only while that producer is live and compatible |
| bridge status line on `GET /events` | bridge child → uplink (and the daemon) | an initial snapshot on subscribe; stream freshness and expiry; gap and socket-replacement recovery; on-demand probes kept for silent and older bridges, and for post-operation evidence (a reload's completion needs evidence begun after the operation was seen: the reload check in `scripts/sminos_rpc.py`); covers members of unopened projects too, since `Requests.follow` follows only open ones |
| thin client protocol | CLI → `daemon run` | version negotiation; freshness rule and the refusal on uncertainty (E7); fallback only before possible acceptance |

### Architectural Notes / Pitfalls (provisional)

- **The spike's loop** ([waiter.py](2026-12-13-sminos-on-events-spike/waiter.py)) passed the same test on macOS and on Linux (3.10 and 3.12). It is a starting point, not a contract.
  - On macOS, a kqueue directory fd reports that entries changed but not which, and never reports appends to files inside. Diff listings by identity (inode, size, mtime), not by name.
  - Atomic replacement deletes the old fd's file: re-open by path.
- **Measured costs.** kqueue file events arrive in 0.03–0.3 ms, inotify in about 0.1–0.2 ms, a process exit in 0.6–3.4 ms (macOS) or under 0.2 ms (Linux). A kqueue fd costs about 25 µs to register.
- **inotify limits.** On Linux, `max_user_watches` follows a RAM formula since kernel 5.11 (about 30k on a 4 GB box), and `max_user_instances` defaults to 128. Check both at start, handle `ENOSPC` by narrowing to the live set plus the coverage pass, and show it in `daemon status`.
- **Older bridges.** Bridges older than this work push no status line and must still be probed (E8). Older daemons ignore pokes and the status file, so the nudge and the old paths stay while those versions are supported (N5).
- **The code-change restart.** It currently stats the scripts directory after every tick (T7). It moves to a slow timer. A marketplace update swaps the whole directory, so a watch on the old inode would see nothing. `restart_in_place` leaves unreaped children (27 `<defunct>` on the MacBook): reap them.
- **The current `sminos-idle` gate encodes polling.** It fails a run that makes fewer than 60% of an idle uplink's calls, and refuses to judge outside 3–4 ticks a second (T8). It cannot judge an event-driven uplink and must be replaced, not tuned (M7).
- **The bench's synthetic live session is `sleep`.** M0 needs representative bridge children and mods, or it measures nothing about per-session cost.
- **Design reasoning kept from the critique:** the first draft's unit of work was "a dirty project gets a tick". That would keep "any change rebuilds a project" and the T3 blow-up, and it gives no answer for retries or causality. Hence E3 and E5. The first draft also bound FSEvents and per-bridge watches, both dropped for the reasons in E2 and E4.

### Empirical Unknowns

- **Projection equivalence** with `view_of` on the E1 cases: settled by M2's golden comparison before any consumer switches.
- **Real devcloud limits** (inotify watches and instances, fds) and behavior at 1,000 projects: measured in M0 and on a devcloud VM in M7.
- **Whether every headless `claude -p` run writes a session record:** discovery does not depend on it, but presence for such runs would. Check in M1 and record the verdict here.

## Acceptance & Verification

The commands below are created by M0 and written back here as it lands. Each item states the behavior they prove.

1. **The fleet benchmark exists and has baselined today** (M0). It is one command that builds a synthetic machine:
   - N live sessions with representative bridge children and Task Board mods;
   - projects with long and short histories;
   - unrelated `claude -p` churn.

   It reports whole-machine incremental CPU, wakeups/s, process launches/s, RSS, threads and kernel watch/instance use, across `daemon run`, the uplink, bridges and mods. It also reports latency from write to consumer for each path in item 4. Scenarios:
   - quiet;
   - steady active traffic across several projects;
   - one long historical log being appended;
   - unrelated process churn;
   - a blocked recipient;
   - uplink lane saturation and reconnect;
   - injected overflow and dropped pokes.

   Today's numbers at 30 and 300 sessions are recorded in this spec's Outcomes.
2. **Quiet** (macOS, and a devcloud Linux VM):
   - No hot polling scales with the fleet.
   - The cost of `daemon run` plus the uplink does not grow from 30 to 300 sessions.
   - Each session's residual (its mod's in-process stat, real leases and heartbeats) is bounded and stated.
   - The whole quiet 300-session machine, full coverage passes included, stays under 1% of one core.
3. **Active.** CPU per delivered change stays flat (within 1.5×) as unrelated fleet size and hot-log length each grow 10×. This holds for ordinary incremental work, not for necessary fan-out or repair. Tail latency and backlog are reported under contention.
4. **Latency, p95 with tails, from the write to the consumer:**
   - local delivery to the recipient's engine inbox, under 50 ms;
   - an own log event to the local MAWS endpoint, under 50 ms;
   - an engine record change to presence at the endpoint, under 100 ms;
   - a transcript append to an open desk subscription, under 100 ms;
   - `sminos say` from invocation to the recipient's inbox, under 100 ms, with a compatible daemon.

   A real remote session (open, stream, prompt and answer, reply, both directions) is traced end to end with network time separated out and reported. MAWS's own part is not budgeted.
5. **Loss.** Injected inotify overflow, a dropped poke, a dead watch and an older copy's append to a cold writer on macOS are each recovered within one coverage pass. A write during repair is not lost. Every existing behavior suite passes unchanged: `bash sminos/tests/run-sminos-tests.sh` with each `SMINOS_PART`, and `bash sminos/tests/mods/run.sh`.
6. **Older copies.** `tests/test-older-cli.sh` passes. A mixed-version run, with an older copy's CLI, hooks and bridge sharing the home, shows its writes reaching consumers.
7. **The thin CLI.**
   - With no daemon it behaves exactly as today.
   - A projection behind a just-written alias refuses or catches up, and never sends uniquely to the wrong session (a test that fails without the freshness rule).
   - An uncertain acceptance is reported, never retried.
8. **Equivalence** (M2, before any consumer switches). The golden comparison of the projection's member rows against `view_of` passes on every E1 case, on stores written by the current and an older version.
9. **Obligations.**
   - A blocked recipient delays no unrelated delivery, presence update or import beyond its budget in item 4.
   - A duplicate or self-caused hint never advances a retry or stop counter (a test that fails without the rule).
   - After `daemon run` is killed and restarted, every pending obligation (a due wake, an unanswered ask, an upload refused at the window) is reconstructed from the files and completes.
10. **Visibility.** `daemon status` shows the waiter's coverage (full or degraded, and why), the oldest unprocessed fact, and any repair in progress. An injected overflow shows as degraded and then returns to full.
11. **The gate.** `sminos-idle` in `.github/ci-kit.yml` judges items 2 and 4 on a reduced fleet instead of calls in a band. Its liveness proof is a synthetic change reaching the stand-in endpoint within the latency bound.

**Verification call.** One architectural spec review (`doperpowers:adversarial-reviewer`, since this is an invariant-heavy spec). Each milestone's PR gets `doperpowers:review-code` at medium, and at high for M1, M2 and M4: those carry the waiter, the projection's equivalence and the uplink's switch, where a defect silently loses delivery. The finished initiative is accepted by items 1–11 on both platforms.

## Plan of Work

Each milestone lands on `main` as its own PR. New paths sit behind today's behavior until their acceptance items pass: a consumer switches only in the milestone that proves it, and the old path is removed only after that. Milestones run in order, except M5's Task Board part and M6, which may start once M2's projection serves queries.

### M0 — the fleet benchmark and today's baseline
**Goal:** acceptance item 1, with today's numbers recorded. This turns every later claim into a measurement.
**Scope boundary:** benchmark and test code only. It changes no shipped behavior.

### M1 — the waiter, inputs and recovery, with the projection's session layer
**Goal:** the waiter (E2) on both platforms; pokes from this version's writers; process-exit watches; recovery (E6); the projection's session layer (incarnations, records, presence facts); `daemon status` coverage. Proves items 5, 10 and the presence part of 4 in shadow: the projection's presence is compared with today's, which still drives everything.
**Exposes:** the poke datagram (E8); the session layer's query interface.

### M2 — the projection's members, cursors and equivalence
**Goal:** member rows, bindings, addresses and departures from per-writer cursors (E3), plus the golden equivalence comparison with `view_of` on the E1 cases (item 8). No consumer switches until it passes.
**Exposes:** the projection's query interface for members and addresses.

### M3 — `daemon run` on the projection
**Goal:** the tick is replaced by facts, obligations (E5) and deadlines. Reconciliation runs only for what changed. Delivery, `publish_state` (`STATE_HOLD`), the thread sweep (`STOP_GRACE`), release and channels read the projection. Proves item 9 and the `daemon run` share of items 2–4.

### M4 — the uplink on baseline and deltas
**Goal:** the uplink consumes the projection (E4, E8), stops reconciling, and sends uploads, host messages, member frames and presence when facts name them. Its passes and `POLL` loop retire. Proves the uplink's share of items 2–4. Highest risk of silently lost delivery, so review is at high.

### M5 — bridges and the Task Board
**Goal:**
- The bridge child's idle timers go, and its own record's changes come from the daemon.
- The bridge status line is pushed (E8), with probes kept for older bridges.
- The Task Board's per-session status files, and the mod reading them (E4).

Proves the per-session residual in item 2.

### M6 — the thin CLI
**Goal:** E7, with acceptance item 7 and the `say` latency in item 4.
**Scope boundary:** the common verbs only (`say`, address resolution, `who`, `list`, the hooks' `record`). Others keep today's path.

### M7 — the gate and scale acceptance on both platforms
**Goal:** the new `sminos-idle` gate (item 11), and items 1–6 and 9–10 run at full scale on the MacBook and on a devcloud VM. The remote trace is taken. Remaining old polling paths whose replacements have proven themselves are removed.

## Outcomes & Retrospective

Pending.
