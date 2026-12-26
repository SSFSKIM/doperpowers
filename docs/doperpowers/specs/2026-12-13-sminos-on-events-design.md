# sminos on events: cost that follows change, not fleet size

Companions: [the polling map](2026-12-13-sminos-on-events-polling-map.md) (every periodic duty of `daemon run` and the uplink at `14b16bbdc`, its cost on the owner's MacBook, and traps T1–T13, which this spec cites by number) and [the file-event spike](2026-12-13-sminos-on-events-fs-events-spike.md) (kqueue, inotify, pidfd and FSEvents measured on that Mac and a Linux VM; prototype loop in [the spike directory](2026-12-13-sminos-on-events-spike/waiter.py)). Paths below are repository-relative; `scripts/` means `sminos/skills/sminos/scripts/`.

## Purpose

sminos is how a fleet of Claude sessions on a machine, and across machines through the MAWS hub, know about and reach each other. Today every part of it learns about change by looking again:
- `daemon run` rebuilds every project's membership every 5 s.
- The uplink stats everything about three times a second, and rebuilds every project whenever any `claude` process starts or ends.
- Each session's bridge child wakes about 13 times a second with nothing to do.
- Each session's Task Board line starts a `sminos` process every minute.
- A qualified `sminos say` reads and reconciles every project's log before it writes.

On the owner's MacBook (35 sessions, 156 projects) that cost a measured 13% (`daemon run`) plus 12% (the uplink) of a core at idle on `14b16bbdc`, after #857 and before #860. #860 then cut `daemon run`'s thread-record copying, which was most of its tick. During a load storm the polling, retried in lockstep, held the machine's load average above 200.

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
- [x] (2026-12-13) Architectural spec review folded (`doperpowers:adversarial-reviewer`, 10 findings, all taken).
- [x] (2026-12-13) M0 — the fleet benchmark and today's baseline (macOS, 30 and 100 sessions; Outcomes, Baseline (M0)).
- [x] (2026-12-13) M1 — the waiter, inputs, recovery, the projection's session layer (shadow only; Outcomes, M1).
- [x] (2026-12-13) M2 — the projection's members, cursors, equivalence with `view_of` (shadow only; Outcomes, M2).
- [x] (2026-12-14) M3 — `daemon run` on the projection: obligations and deadlines (the uplink on today's path until M4; Outcomes, M3).
- [x] (2026-12-14) M4 — the uplink on baseline and deltas (switched; item 3's uplink bench run moved to M7 by the MacBook's load; Outcomes, M4).
- [x] (2026-12-14) M5 — bridges and the Task Board (switched; item 2's per-session residual measured at live 3 in a quiet window; Outcomes, M5).
- [x] (2026-12-15) M6 — the thin CLI (served by `daemon run`'s executor; item 7 proved; item 4's `say` leg measured only in the test home, sequential, on macOS: its active-scenario proof on both platforms moved to M7 by the MacBook's load, as the design session ruled; Outcomes, M6).
- [x] (2026-12-16) M7 — the residue: reads that grow with history or fleet (component proofs; each fix flat, or its remaining scaling stated as inherent — a registration's and a known file's stat — or taken by M8 — a qualified say's per-seat-directory check, the start's joins before the baseline, the executor's RSS — as the design session ruled; Outcomes, M7).
- [x] (2026-12-17) M8 — scale acceptance: Linux at full scale on GitHub-hosted runners (items 1, 3, 5, 6, 9–11 proved; item 2 met on Linux under the bar as the owner restated it on 2026-12-17, with the fixed part's mean at 1.35% against 1.5%; item 4's local, inbound and say bars not met, and kept as goals by the owner's ruling, with the redesigns as tickets); macOS measured up to 30 sessions, with no 300-session run by the owner's ruling (2026-12-19) and item 3's hot log at the bar there (#916), and the remote trace not proved (its plan and prerequisites recorded); levers tuned by measurement, each with its rollback (Outcomes, M8).
- [x] (2026-12-22) M9 — retire the old paths: every rollback lever and the path only it kept are gone, each bound check replaced by one of the same guarantee; the waiter's failure degrades instead of falling to the tick (the design session's rulings of 2026-12-22); merged after 6.2 days of soak from 2026-12-16T20:07Z with no lever used, the week cut short by the owner on 2026-12-23 (Outcomes, M9).
- [x] (2026-12-20) M10 — the threads status file: `daemon run` keeps each spawner's `list --spawned --json` answer for the threads mod, from facts, with a beat narrowed to the rows no local fact covers and a rolling pass bounding every other input to 300 s (the design session's rulings of 2026-12-20). The quiet cost at 10×10 is 0.045–0.058% of a core local, and 0.23% all-remote, recorded as ruled; the restructure is #926 (Outcomes, M10).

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
- appends queued for a writer head (the operator writer's, `<name>/human`, which waits for its head under a new enrolment; a session's `joined` never waits: `waits_for_head`, `tests/test_heads.py`), and their release above the head with the ts they were said at;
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

**Irreversible effects need positive, current absence.** An effect that cannot be taken back requires the session's absence to be established at the moment of the effect, by a fresh read at the effect boundary, and not inherited from an exit hint, a timer or an earlier row:
- marking a thread stopped and closing its open questions;
- journaling a lane B end (`end_closed`);
- retiring a member.

Today's readers treat some uncertain states as alive: `peer_records` leaves unreadable records out, `same_process` accepts a missing start time, and `peer_running` accepts an unreaped zombie. Those uncertain states must never become evidence of death. A stale exit or deadline that races a resume, a reused pid, a same-pid `/clear`, overlapping holders, or a torn record being replaced during the grace period ends in no effect. This is different from temporarily withdrawing presence when a policy frame cannot be read, which stays (`tests/test_idle_reads.py`). The projection's equivalence with `view_of` (E1) does not settle these cases, since `view_of` is not authoritative on uncertain liveness: they are checked on durable effects, not on rows.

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
- **The uplink** takes a baseline, then ordered deltas, from the daemon over a local socket. An epoch change or a gap makes it take a new baseline (E8). It no longer reconciles. With no projection provider (a standalone uplink, as some fixtures run today after a one-shot tick), it builds a read-only projection of its own with the same code and still never reconciles. Uploads, host messages, outcomes, member frames and presence are sent when a fact names them. Today that work runs as passes over every project, two to four times a second.
- **The Task Board mod** reads a per-session status file. The daemon rewrites it only when that session's status changes in meaning (E8). The mod stats it and the producer mark in-process every 5 s, as it stats the store today, and starts no process. It trusts the file only when all three hold: the producer mark names a protocol version the mod supports, the mark's epoch matches the session file's, and the producer's last pass is recent. Otherwise it falls back to running `task status` on a slow timer. The board's local/SSH address choice is kept. *Why:* status can change with no write to any file (a heartbeat going stale, a pid dying, a deferral crossing midnight, a thread hand-off). Computing it once per machine replaces 300 sessions each computing it. And MAWS rewrites the board's registration every 10 s by atomic replace (`MAWS/src/mawsd/sheet-page/serve.ts`), so a per-session trigger on that directory would start 30 processes a second at 300 sessions.
- **Bridges** hold no file watch at idle. Their idle wakeups (watchdog, server loop, export queue, stream timers: about 13 a second today) become waits on their own sockets, real leases and their parent's exit. *Why:* Linux allows 128 inotify instances per user by default (`max_user_instances`), so 300 bridges each holding a watch would exhaust it before any other program.

  **Terminal decisions stay the bridge's own observation.** It is armed only while a dialog is drawn, read at once when the dialog opens or its window starts, and bound to that engine and that dialog window. Once `waiting` has been seen during a dialog, that is kept across gaps, so a later non-waiting state settles it. An observation from an earlier dialog never closes a later one. It uses one watch on its own record (with dialogs open at once, never one per bridge), and when no watch can be had, today's 0.25 s read for that dialog only. It never depends on the daemon. A bridge also keeps its own detection of parent and socket loss.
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
- A repeated or duplicate hint never advances a retry or stop counter. Retries are paced by their own deadlines, independent of how many hints arrive. Today a failed delivery records an attempt, and the settled prefix moves past it only after 60 counted failures. At one attempt per 5 s tick that budget lasts about five minutes. A failed wake, separately, first becomes due again after 60 s (`sminos_wake.due_at`). Both stay as they are:
  - The delivery budget stays a count of failures, with retries paced at today's interval, so a sustained outage of a few minutes does not abandon a recoverable message.
  - Wake backoff stays its own schedule.
  - A failed delivery's own attempt write is not a new opportunity. Treating it as one would spend the budget in a burst.
- **Causality, not pass order.** An upload's poke can arrive before the join or policy change it depends on, and "not yet seen" is never read as "absent". Dependent work waits only on its prerequisite, and unrelated work proceeds (T12 restated across producers).
- **Blocking work runs off the control path**, or in bounded slices: delivery to a slow session, unbounded locks, git, recrawls. One slow member never holds up unrelated presence, requests or imports.
- **Dirty until clean, with a slow full backstop (M3).** A scope (a project's turn, a recipient, a channel, a mirror, a side job, the thread sweep) stays owed until a run of it reports clean, and runs again at its paced interval, doubling up to `SWEEP_EVERY`; no caller arms that retry by hand. A path that leaves work undone with no marker in the files says so (`sminos.deferred`), and one owed at a known moment arms it (`sminos.due_at`). Each coverage pass reruns every owed scope and reconstructs from the files what is still owed (recipients past their settled prefix, unreported refusals, owed restatements, due release expiries, open journals). On top, a rolling full reconciliation gives every project with local evidence here a full turn at least once every `RESOLVE_WHOLE` passes (10 min at the default 60 s): the designed bound for anything a path forgot to mark. *Why:* the tick retried everything every 5 s implicitly; each place the event loop must arm a retry by hand is one a change can forget, and three review rounds kept finding such places. An event-driven controller pairs its events with a slow resync for the same reason.
- **Tick counts become durations (T5).** A member's first state word is published at once, as today. Each later change is published once it has held for `STATE_HOLD`, about the 5–10 s today's two ticks give. A thread is marked stopped once its process has been gone for `STOP_GRACE`, never while a resume lock is held. Wake due-times, ask expiries (`WORDS_WAIT`), the reply pass, leases, the leave clock (connected time), derive and the hourly sweeps are deadlines on the heap.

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
- **Fresh against writes, not against notifications.** A drained queue of facts does not prove an address is unique. An older copy's `renamed` appended to a cold writer on macOS raises no hint at all until the coverage pass. So a resolution is valid only against every write completed before the request across the resolution's whole candidate scope: every project and shared roster the address could match, including inputs nothing watches. The daemon establishes that authoritatively at request time, for example by validating the candidate scope's stat keys and folding whatever moved, or it refuses. An alias the projection has not seen can never turn an ambiguous tag into a unique send. Ordinary sends are measured under the same rule: a client that always refuses, or always scans the fleet, does not meet the latency goal.
- **The caller's context travels with the call, and the effects are today's.** The compatible path gives the same result as today's CLI run in the caller's own context:
  - the caller's session or human identity (`cmd_say` tells a session's words from a person's by the caller's environment);
  - its working directory and project (`caller_project`);
  - its config directory, its pid, its launch provenance;
  - the hook obligations of a verb like `record`: provenance claimed before migration, the caller's config directory recorded, and a `/clear`'s task pair written before its alias is released (`run_record`, `record_session`).

  Concurrent calls are isolated from one another, and one-shot effects keep their order.
- **No fallback after uncertain acceptance.** Once the daemon may have taken the send, the client never resubmits or falls back to the CLI path. It reports the uncertainty, as the CLI does today for an unknown outcome.
- **The client stays small.** The common verbs do not import `sminos.py` (24k lines). The heavy module loads only on the fallback path.
- **Versioned.** Client and daemon negotiate a protocol version (E8). A mismatch means fallback, never a guess.
- **The one intended difference: a served call does not reconcile (M6, agreed with the design session).** Today's CLI reconciles the project before it resolves; a served call resolves against the log as it stands (fresh, above) and `daemon run`'s own reconciliation with its graces (E2). So within `ABSENT_GRACE` of a member's process ending, a say can still reach that member where today's CLI would first have retired it, and a session not yet joined resolves through today's code in the call's own process. *Why:* a reconciliation per call is the O(fleet) read this milestone removes, and an end is an irreversible effect E2 leaves to the daemon's grace.

*Why:* a qualified `sminos say` today pays Python startup, then a read and reconcile of every project's log, before it writes. On a fleet that is most of a peer message's latency, the owner's first priority, and every CLI-spawning hook pays the startup share too.

### E8 — cross-boundary contracts (binding invariants; the shapes are fixed in the milestone that introduces each, and written back here)

| contract | between | invariants |
|---|---|---|
| poke datagram | every sminos writer of this version and newer → `daemon run`, the uplink | versioned, with an unknown field or version ignored; never blocks the writer; loss is harmless (N2); names the kind, the project and the writer or entity. **Shape (M1, protocol 1; `sminos_poke.py`):** one Unix datagram to every socket `$SMINOS_HOME/daemon/poke/<listener>.sock` (`daemon run` is `run`), holding one compact UTF-8 JSON object of at most 1,024 bytes: `{"v": 1, "kind", "path", "project", "store", "writer", "entity", "pid"}`. Only `v` and `kind` are always there. `kind` is `log` (an append to a project's store: `project`, `store` `log` or `host`, `writer`), `seat`, `session-record`, `thread`, `words` (`entity`), `outcomes` (M4: a project's outcomes owed to the hub, `project`; written beside every append to `outcomes.jsonl`), `delivered` (M4: a session's delivery record moved, `project`; the projection never watches those files, and the uplink's words pass takes the hint), or `nudge` (beside today's touch of `daemon/nudge`, which stays; from M4 it may carry `project`, the one project whose work is asked for). `path` is relative to `$SMINOS_HOME` with `/` separators. A reader drops a datagram that is not an object, whose `v` is not an int, or whose `v` is above its own. It ignores an unknown kind or field, and takes `path` only inside the home. A datagram past 1,024 bytes is sent as `{v, kind}` alone. The sender is non-blocking and drops the poke on any error (no listener, a stale socket file, a full buffer). A listener removes its own socket at start and at exit. |
| projection baseline and deltas | `daemon run` → uplink (local socket) | the baseline and the deltas after it are one gap-free history: the baseline is cut at a generation and the stream resumes exactly after it. A gap or epoch change means a new baseline, and a consumer that cannot keep up takes one instead of an unbounded backlog. On every new baseline, the uplink reconciles against what it has **already published or has in flight**: a member it advertised that the baseline lacks is withdrawn at the endpoint, because hub presence never expires on its own (`Plane.presence`). A departure mark advances only after the frame covering it is written (`Link.open`). All outstanding file-backed work (unsent uploads, host messages, outcomes) is rediscovered from the files, not from the delta stream. Deltas are coalesced only where the consumer can reconstruct every effect from the result. **Publishing asks the files at its boundary (M3):** before anything of a hub project goes up (uploads, host messages), the uplink checks that project's registration and its registered root's `.smns` as they are now, the `.smns` re-read only when its stat key moved, each still naming a hub of this machine's org; one that does not is withheld and closed at once (`Link.withdrawn`). Neither a baseline, a delta, nor the last scan may stand in for that check. *Why:* leaving the hub is the owner withdrawing consent, and an upload cannot be taken back (E2's principle applied to publishing); a `.smns` edit is a T1 input the projection learns only at its pass (E6), and a say written after the edit was saved must not go up meanwhile. **Shape (M4, protocol 1; `sminos_feed.py`):** `daemon run` serves `$SMINOS_HOME/daemon/feed.sock`, a stream socket created owner-only (0600 under the umask); a peer of another uid is refused where the platform reports peer credentials, and a hello naming another protocol is refused. Lines of compact JSON, each an object whose `t` names it. The consumer sends `hello {v: 1}`, later `sync {id, project}`; the producer answers `baseline {v, epoch, gen, live, rows}` once its projection has flushed once (never the empty rows of a projection still reading its files), then numbered deltas, each `gen` one past the last: `live {sid, rec}` (an engine record whose process runs, `rec` null once it does not), `rows {project, rows}` (one project's local member rows, its `here` and `left` maps, always the whole project), `touch {cls, path, project, kind}` (a hint for file-backed work: the uplink reads the file itself), and the unnumbered `synced {id}`, sent after the rows the project's files give at the time of the ask. `epoch` is new at every producer start. A subscriber holding more than 20,000 unsent messages is dropped and re-hellos for a baseline. **The uplink's choice is made once, at its start:** a provider that answers within 120 s is used (`provider`); none, and it runs a read-only projection of its own over the same code (`standalone`), which never reconciles (`sminos.RECONCILES` stays 0 in either mode, shown in `daemon/uplink-status.json`). In `provider` mode `daemon run` is the only local deliverer; the uplink delivers only an endpoint verdict's words and reach. **A nudge is a hint that names nothing** unless it carries a project: the uplink acts on the specific facts beside it and fans out to every project only when no specific fact comes within 0.5 s either side, coalesced to at most one fan-out a second and counted (`figures["fan-outs"]`). |
| per-session Task Board status file | `daemon run` → the session's mod | rewritten only on a change in meaning, including the store's `seq`, which the mod's first-adoption notification floor depends on. The answer the mod reads stays the one `task status` gives. Freshness is not the file's own age: a quiet session's file is legitimately old. A machine-level producer mark names the producer's **epoch**, which is new at every process image start, including `restart_in_place` (it keeps the pid and start time, so neither can serve as the epoch). The mark also carries the time of the producer's last successful pass over the Task Board's inputs, and the protocol version the producer writes. The mod trusts a session file only when all three hold: the mark names a protocol version the mod supports, the mark's epoch matches the session file's, and that pass is recent. Otherwise it falls back to `task status` on a slow timer, and returns when all three hold again. *Why the version:* epoch and recency prove a producer is current, not that it writes what this mod reads, and older and newer copies share one `$SMINOS_HOME` (N5). **Shape (M5, protocol 1; `sminos_task_status.py`):** `$SMINOS_HOME/daemon/tasks-status/<session>.json` is `{"v": 1, "epoch", "session", "status", "remoteBoard"}`, `status` being exactly `task status --session <session> --json`'s answer for a session local to the machine and `remoteBoard` that answer's `board` for a session over SSH (the address depends on the asker's `SSH_CONNECTION`, which the daemon's environment is not; a mod in a session over SSH takes it, and falls back when the field is missing; one serves every such session, since the rule asks only whether `SSH_CONNECTION` is set, never which of the machine's addresses the client reached); `mark.json` is `{"v": 1, "epoch", "pass", "pid", "every"}`, `pass` the epoch milliseconds of the last pass that left nothing owed, `every` the stamping period in seconds. Each is written by atomic replace. The producer stamps the mark every 20 s while it is clean, and a beat that falls while work is owed is stamped by the run that finishes that work; a failed run makes the next one whole, held to its retry pace, and stamps nothing; the mod trusts a pass at most 60 s old. The producer removes a file whose session left the board's live set, and removes the mark when it is switched off (`SMINOS_TASKS_STATUS=0`) and when `daemon run` runs the tick loop, so every mod falls back at once. The store's writers poke kind `tasks` (`tasks/state.json`). |
| per-spawner threads status file | `daemon run` → the spawner's threads mod (`hooks/mods/threads.tsx`) | The file holds exactly what `sminos list --spawned --json` answers for that spawner. The producer builds it with the same function the command uses (`sminos_spawned.rows` under `no_reconcile`), so the two cannot drift. It is rewritten only on a change in meaning, and it exists only while its spawner is a live session on this machine with at least one spawned-thread row. The producer runs on facts, not on a timer: what moves a row is the spawn store (`spawns/`), a member or session record of a thread or of the spawner, an append to the spawner's or a thread's writer files (state events and the exchange), and the spawner's process exit; a fact the waiter missed is the coverage pass's to find (E6), as everywhere in the loop. The producer mark is the Task Board's in every respect (epoch, last clean pass, protocol version; withdrawn under the tick loop). The mod trusts a file on the same three conditions, and falls back to the command on its own slow cadence. There is no producer lever: the fallback covers a missing, stale or foreign producer. *Why:* the threads pane otherwise reads the command on a timer, about 0.3–0.45 s of CPU a call in a fresh process, for every session with a live spawned thread; in a warm `daemon run` the same rows cost about 2 ms. **Shape (M10, protocol 1, from the other session's proposal of 2026-12-20, checked against the Task Board's):** `$SMINOS_HOME/daemon/threads-status/<spawner>.json` is `{"v": 1, "epoch", "spawner", "status"}`, `status` being `list --spawned --json`'s answer for that spawner (`{"v", "session", "threads": [{alias, address, target, session, short, thread, project, machine, local, state, charge, spawned, exchange, transcript}, …]}`). `mark.json` is `{"v": 1, "epoch", "pass", "pid", "every"}`, stamped every 20 s while clean. The beat re-derives only the spawners showing a row no local fact covers (a thread on another machine, or a row from its spawn record alone, state null), so such a row is at most one beat stale; local rows move by facts (the design session's ruling of 2026-12-20, after a beat re-deriving every spawner measured 337–466 ms of CPU at 10 spawners of 10 threads, about 2% of a core against the 0.05% target). Behind the facts, a rolling pass re-derives every spawner at least once every 300 s, spread across the beats in batches of a third of the spawners, the ones derived longest ago first (a batch's computations share the project views one run draws, which are most of a computation's cost; accepted by the design session on 2026-12-20), so an input of `rows()` that no fact names is stale for at most 300 s (the design session's ruling of 2026-12-20: the producer does not own that function and cannot enumerate its inputs; it is E5's rolling backstop, as the Task Board's). Facts stay the fast path for what the pane shows: a thread's state, the exchange, a thread appearing or ending. Each file is written by atomic replace. The mod trusts a spawner's file while the mark's `v` is one it reads, the file's `v` and `epoch` match the mark's and its `spawner` is the mod's session, and `pass` is at most 60 s old. |
| bridge status line on `GET /events` | bridge child → uplink (and the daemon) | an initial snapshot on subscribe; stream freshness and expiry; gap and socket-replacement recovery; on-demand probes kept for silent and older bridges, and for post-operation evidence (a reload's completion needs evidence begun after the operation was seen: the reload check in `scripts/sminos_rpc.py`); covers members of unopened projects too, since `Requests.follow` follows only open ones. **Shape (M5, the bridge's protocol unchanged; `sminos_bridge.py`, `sminos_plane.StatusStreams`):** `GET /events?only=<type>[,<type>…]` subscribes to those types alone; a subscriber that names `status` gets `{"type": "status", "session", "pid", "protocol", "launch"?, "lane"?, "capabilities"?, …the mode fields /status gives, "t"}` in its snapshot and again on every change, and once 30 s old at the next mod heartbeat (the lease). An unfiltered subscriber never gets `status`, so an older consumer sees the stream it saw. A resync of the mod ends the other subscriptions, not a status-only one. The uplink follows every bridged session's stream on one thread, numbered as a probe; a stream silent for 75 s, or ended, makes that session due for a probe at once and is followed again, a subscription asked at most once a `BRIDGE_RECHECK` a session. Only the session's current subscription (its socket's inode and number) speaks for it; a probe a pushed line overtook, or one that failed while the stream stands, leaves the line's answer. A stream that ends before its snapshot is a silent bridge. The child lets a subscriber go when the stream is cut, the child ends, or, with nothing to say, its connection is found closed at a 60 s lease. A snapshot with no status line is a bridge older than M5: it stays probed every `BRIDGE_RECHECK` for as long as that socket stands. A session a pending reload names is probed whatever its stream says (`Rpcs.evidence`). A newer child replacing the socket tells the older (`POST /superseded`, believed only once the path is no longer the older's own), and the older ends at once. `SMINOS_BRIDGE_PUSH=0` in the daemon's environment keeps the probes alone. |
| thin client protocol | CLI → `daemon run` | version negotiation; the request carries the caller's identity and context (E7) and is answered as if run there; the freshness rule against completed writes, and refusal when it cannot be established; fallback only before possible acceptance, never after. **Shape (M6, protocol 1; `sminos_thin.py`, `sminos_executor.py`):** `daemon run` keeps an executor (a child that imported sminos once) serving `$SMINOS_HOME/daemon/cli.sock`, owner-only, a peer of another uid or of an unknown one refused. Lines of compact JSON. The client sends `call {v: 1, argv, env, cwd, ppid, scripts, executable, argv0, stdio, fds}` with its descriptors 0–2 (those open) passed beside it (SCM_RIGHTS), for `say`, `who`, `list`, `record` and `registry` (since #934) only. The executor forks a child per connection, which answers `refuse {why}` (another protocol, uid, state root or HOME; an environment variable sminos read at import, or a `PYTHON*`, that differs; scripts whose `*.py` digest is not the executor's; a directory it cannot enter) or `ready {pid}`; anything but `ready` within 2 s is today's path, whole. The client's `go` is the acceptance boundary: before it the child has done nothing; after it the client never falls back, and a connection that ends before `exit {code}` is reported as an unknown outcome (exit 4; `record` logs it and exits 0). The child runs today's `sminos.main` in the caller's context; its pid is the caller's from the socket's peer credentials. A served say asks the loop over `$SMINOS_HOME/daemon/query.sock` (owner-only; `channel`, `resolve`, `deliver`), each answer after a waiter barrier and, for `resolve`, the candidate projects' files re-read by stat key; anything but one member is "today's code in the child". `SMINOS_THIN=0` in the caller's environment takes today's path; in `daemon run`'s (carried by `service_env`), or `SMINOS_DAEMON_LOOP=tick`, no executor runs. |
| push notes | whichever process delivers → a sender whose event it settled first, and a background hand-off | `pushes/<session>.jsonl` in the project's directory, one line a push: `[[writer, seq, addressed session], …]`, appended under the delivery lock before the events settle, the last 128 kept past 64 KiB. A push whose hand-over was uncertain adds a line `{"uncertain": [[writer, seq], …]}` after its own, which an older reader skips. A note not marked so says the event was handed to the session's process; no note says nothing (a receipt, a reply, a subagent's event and a deliverer older than 1.130.5 leave none), and the reader falls back to the conversation. A note is no evidence once the session went on in a background job. It stays out of the delivery record, which every pass reads (#958, #940). |

### Architectural Notes / Pitfalls (provisional)

- **The spike's loop** ([waiter.py](2026-12-13-sminos-on-events-spike/waiter.py)) passed the same test on macOS and on Linux (3.10 and 3.12). It is a starting point, not a contract.
  - On macOS, a kqueue directory fd reports that entries changed but not which, and never reports appends to files inside. Diff listings by identity (inode, size, mtime), not by name.
  - Atomic replacement deletes the old fd's file: re-open by path.
- **Measured costs.** kqueue file events arrive in 0.03–0.3 ms, inotify in about 0.1–0.2 ms, a process exit in 0.6–3.4 ms (macOS) or under 0.2 ms (Linux). A kqueue fd costs about 25 µs to register.
- **inotify limits.** On Linux, `max_user_watches` follows a RAM formula since kernel 5.11 (about 30k on a 4 GB box), and `max_user_instances` defaults to 128. Check both at start, handle `ENOSPC` by narrowing to the live set plus the coverage pass, and show it in `daemon status`.
- **Older bridges.** Bridges older than this work push no status line and must still be probed (E8). Older daemons ignore pokes and the status file, so the nudge and the old paths stay while those versions are supported (N5).
- **The code-change restart.** It currently stats the scripts directory after every tick (T7). It moves to a slow timer. A marketplace update swaps the whole directory, so a watch on the old inode would see nothing. `restart_in_place` leaves unreaped children (27 `<defunct>` on the MacBook): reap them.
- **The current `sminos-idle` gate encodes polling.** It fails a run that makes fewer than 60% of an idle uplink's calls, and refuses to judge outside 3–4 ticks a second (T8). It cannot judge an event-driven uplink and must be replaced, not tuned, in the milestone whose switch it would reject (M4).
- **The bench's synthetic live session is `sleep`.** M0 needs representative bridge children and mods, or it measures nothing about per-session cost.
- **Design reasoning kept from the critique:** the first draft's unit of work was "a dirty project gets a tick". That would keep "any change rebuilds a project" and the T3 blow-up, and it gives no answer for retries or causality. Hence E3 and E5. The first draft also bound FSEvents and per-bridge watches, both dropped for the reasons in E2 and E4.

### Empirical Unknowns

- **Projection equivalence** with `view_of` on the E1 cases: settled by M2's golden comparison before any consumer switches. **Verdict (M2, 2026-12-13): equal on every E1 case, over stores of this code and of 1.27.10, 1.51.0 and 1.95.7** (Outcomes, M2). The one shape that could still differ is a writer whose events span two files with its clock gone back.
- **Real devcloud limits** (inotify watches and instances, fds) and behavior at 1,000 projects: measured in M0 and on a devcloud VM in M8.
- **Whether every headless `claude -p` run writes a session record:** discovery does not depend on it, but presence for such runs would. **Verdict (M1, 2026-12-13, engine 2.1.346 on the MacBook): it does.** A plain `claude -p` wrote `sessions/<pid>.json` at its start (`entrypoint` `sdk-cli`, `kind` `interactive`, a `sessionId`, `status` `idle`, its pid the process's own) and removed it at a clean exit. It ran under a scratch `SMINOS_HOME`. Live records also carry `entrypoint` `cli` and `sdk-ts`. So presence for headless runs comes from the same records as any session's, and so does T3's churn, which E3 makes cost O(that session).

## Acceptance & Verification

The commands below are created by M0 and written back here as it lands. Each item states the behavior they prove. "On both platforms" means the owner's MacBook and a Linux host: a devcloud Linux VM, or, while devcloud cannot make one, a GitHub-hosted runner (below).

**The Linux host for M8 is a GitHub-hosted `ubuntu-latest` runner, as the design session ruled (2026-12-16).** *Why:* devcloud cannot make a VM while billing is off on the GCP project that holds its Secret Manager (the owner's board holds that as t89). This repository is public, so its hosted runners are free. Each run gets a dedicated VM of 4 vCPU and 16 GB, against the devcloud VM this preamble first named. The runs go through `.github/workflows/sminos-bench.yml`. It runs only on a push to a `bench/sminos/**` branch, never on a pull request, with one job per run of `sminos/tests/bench-matrix.json`. It uploads only the bench's figures of its synthetic machine, because a public repository's artifacts are public. A GitHub-hosted `macos-latest` runner (3 cores, 7 GB) pre-runs the macOS fleet and the suites, to find problems before the owner's Mac run. It does not replace that run. devcloud resumes as the Linux host when t89 is resolved.

**Full-scale runs (300 sessions) happen on the Linux host above.** The macOS full-scale run uses the MacBook only in a quiet window the owner agrees to. *Why:* the MacBook is the owner's working machine. On 2026-12-13, M0's one 300-session run took it from load 20 to 245: the fleet's own start-up of 300 bridge children and their first `task status` reads, with another session's filesystem crawl running at the same time. Runs of 30 and 100 sessions are bounded and check their cleanup, but a start under the bar is not enough: on 2026-12-14 a 30-session run started at load 27 took the machine to 86 within its 30 s ramp, with swap at 8.75 of 10 GB and the owner's builds beside it. So from M3 on the MacBook runs only live-3 fleets, one at a time, started while the 1-minute load is under 15, and every run is watched for its whole length: `bench_fleet.py` samples the load and free swap throughout and aborts through its normal cleanup past `--max-load` or under `--min-swap-free` (15%), recording why. Every other run of 30 sessions or more goes to the Linux host or the macOS runner.

**macOS is not measured at 300 sessions, by the owner's ruling (2026-12-19).** *Why:* a real session holds about 360 MB, so the owner's 32 GB MacBook runs 60 to 80 at most. A 300-session figure would describe a load it never carries, and the macOS runner (7 GB) cannot hold 300. On macOS the acceptance items stand on the macOS runner's 30-session runs, the MacBook's live-3 runs, the suites, and the soak's live figures (M9). Where an item is defined at 300 (items 1 and 2's fixed part, item 3's fleet growth), macOS records it as not measured.

1. **The fleet benchmark exists and has baselined today** (M0). It is one command that builds a synthetic machine:
   - 300 live sessions, with representative bridge children and Task Board mods;
   - 1,000 projects with long and short histories;
   - a representative enrollment: hub projects opened by the uplink, projects known but unopened, and local-only ones;
   - unrelated `claude -p` churn.

   It reports whole-machine incremental CPU, wakeups/s, process launches/s, RSS, threads and kernel watch/instance use, across `daemon run`, the uplink, bridges and mods. It also reports latency for each path in item 4. Scenarios:
   - quiet;
   - steady active traffic across several projects;
   - one long historical log being appended;
   - unrelated process churn;
   - a blocked recipient;
   - uplink lane saturation and reconnect;
   - injected overflow and dropped pokes.

   Today's numbers are recorded in this spec's Outcomes. On macOS M0 recorded them at 30 and 100 sessions. The 300-session and Linux baselines are taken in M8, with today's code (`origin/main` at M0's merge) as the comparison point.

   **Commands** (`sminos/tests/bench_fleet.py`; its docstring defines every figure and scenario). `--live` is the fleet size: 30, 100 or 300. Each run is bounded to a few minutes. It refuses to start above `--max-load`, and it ends by checking that every process it started is gone:

   ```
   python3 -B sminos/tests/bench_fleet.py sminos/skills/sminos/scripts --live N \
       --scenarios quiet,active --measures-out fleet-N-a.json
   python3 -B sminos/tests/bench_fleet.py sminos/skills/sminos/scripts --live N \
       --scenarios longlog,churn,blocked,saturation,overflow --window 30 --measures-out fleet-N-b.json
   ```

   The scenario `overflow` today times unannounced appends to cold writers: no nudge, no poke, as an older copy writes. M1 added its waiter's injection hook: the bench starts `daemon run` with `SMINOS_WAITER_INJECT=1` and `SMINOS_WAITER_TRACE`. Each write is also timed to the waiter's fact for its file (`waiter_one`, `waiter_burst`). The scenario then injects an overflow and drops every poke, and times the same kind of writes again over other cold writers (`injected`). `python3 -B sminos/tests/test_bench_fleet.py` checks the bench's own parts.
2. **Quiet**, on both platforms.
   - **Hot path:** no hot polling scales with the fleet, and the hot-path cost of `daemon run` plus the uplink does not grow from 30 to 300 sessions.
   - **Coverage pass:** its amortized cost (E6), which necessarily scales with what is known, is reported on its own.
   - **Per session:** each session's residual (its mod's in-process stats, real leases and heartbeats) is bounded and stated.
   - **Whole machine:** on the quiet 300-session, 1,000-project machine, coverage passes included, `daemon run` plus the uplink stay under 1.5% of one core, with the coverage pass's amortized share reported on its own. On top of that is a per-session residual (the session's bridge child) of at most 0.005% of one core per live session on Linux and 0.012% on macOS, about 1.5% and 3.6% at 300. *Restated by the owner (2026-12-17) from "stays under 1% of one core".* M8 measured the bridges, one Python child per session, at 0.003–0.004% each on Linux and 0.008–0.010% on macOS, with their own Python work negligible. Under 1% at 300 would need a shared bridge host, a redesign left to a ticket (#900).
3. **Active.** CPU per delivered change stays flat (within 1.5×) as unrelated fleet size and hot-log length each grow 10×. This holds for ordinary incremental work, not for necessary fan-out or repair. Tail latency and backlog are reported under contention.
4. **Latency**, p95 with tails, on both platforms, under the active scenario's contention. Each leg is the part sminos controls.
   - Outbound and local:
     - local delivery, from the write to the recipient's engine inbox: under 50 ms;
     - an own log event, from the write to the local MAWS endpoint: under 50 ms;
     - an engine record change, to presence at the endpoint: under 100 ms;
     - a transcript append, to an open desk subscription: under 100 ms;
     - a session's permission prompt or question, from the bridge to its RL10 frame: under 50 ms.
   - Inbound: an event imported from the endpoint, to the recipient's inbox: under 50 ms.
   - The thin CLI: `sminos say`, from invocation to the recipient's inbox, with a compatible daemon: under 100 ms.

   A real remote session (open, stream, prompt and answer, reply, both directions) is traced end to end with network time separated out and reported. MAWS's own part is not budgeted.
5. **Loss and recovery.**
   - Each of these is recovered within one coverage pass: injected inotify overflow, a dropped poke, a dead watch, and an older copy's append to a cold writer on macOS. A write made during repair is not lost.
   - Under a local feed gap with the RL10 connection still up (a member moves or departs, and an upload is pending), the uplink takes a new baseline. It withdraws the member it had advertised, sends the pending upload, and loses nothing (E8).
   - Every existing behavioral guarantee holds. `bash sminos/tests/run-sminos-tests.sh` passes with each `SMINOS_PART`, and so does `bash sminos/tests/mods/run.sh`. A check bound to the polling implementation (a periodic-tick failure in `test-uplink.sh`, a standalone uplink fixture in `test_session_plane.py`, the current idle gate) is replaced by a check of the same guarantee in the milestone that retires that implementation, never dropped.
6. **Older copies.** `tests/test-older-cli.sh` passes. A mixed-version run, with an older copy's CLI, hooks and bridge sharing the home, shows its writes reaching consumers.
7. **The thin CLI.**
   - With no compatible daemon it behaves exactly as today.
   - On the compatible path, these produce the same effects as today's CLI run in the caller's context, compared against today's path:
     - interleaved concurrent callers;
     - a session words call against a person's words call;
     - a launch and a `/clear` under a nondefault config directory.
   - Before any coverage pass, an older copy appends a `renamed` to a cold writer on macOS, making an alias ambiguous. A send to that alias then refuses, or resolves only after establishing the write, and never sends uniquely to the wrong session. The test fails without the freshness rule.
   - Ordinary sends meet item 4's budget under that same rule.
   - An uncertain acceptance is reported, never retried or sent again by the fallback.
8. **Equivalence** (M2, before any consumer switches). The golden comparison of the projection's member rows against `view_of` passes on every E1 case, on stores written by the current and an older version.
9. **Obligations and effects.**
   - A blocked recipient delays no unrelated delivery, presence update or import beyond its item 4 budget.
   - A duplicate or self-caused hint never advances a retry or stop counter. The test fails without the rule.
   - A recipient that stays unreachable for several minutes and then returns gets its message: the counted delivery budget is not spent by the outage.
   - A member's first state is published at once; later changes are published after `STATE_HOLD`.
   - After `daemon run` is killed and restarted, every pending obligation (a due wake, an unanswered ask, an upload refused at the window) is reconstructed from the files and completes.
   - None of these produces a durable stop, end or retirement: a stale exit after pid reuse, a same-pid `/clear`, overlapping holders, an unreaped zombie, or a torn record being replaced through the grace period. They are checked on the thread records and the log, not on member rows (E2).
10. **Bridges and the Task Board** (on the switched paths).
    - A terminal decision settles correctly against a racing remote decision. An observation from an earlier dialog never closes a later one.
    - The Task Board line stays correct through each of these: a quiet hour, a same-pid `restart_in_place`, and a stalled producer while a task or the board's address changes. It falls back and returns.
    - A producer mark from an incompatible producer, newer or older, leads the mod to fall back to `task status`. A new blocking task still raises exactly one notification after the first answer is adopted.
11. **Visibility.** `daemon status` shows the waiter's coverage (full or degraded, and why), the oldest unprocessed fact, and any repair in progress. An injected overflow shows as degraded and then returns to full.
12. **The gate.** `sminos-idle` in `.github/ci-kit.yml` judges items 2 and 4 on a reduced fleet instead of calls in a band. Its proof of liveness is a synthetic change reaching the stand-in endpoint within the latency bound.

**Verification call.** One architectural spec review (`doperpowers:adversarial-reviewer`, since this spec is invariant-heavy). Each milestone's PR gets `doperpowers:review-code` at medium. M1, M2, M3, M4, M5, M6 and M7 get high (M7's as ruled by the design session (sminos-dianosis): its reads sit on the delivery and upload paths, where a read that misses a change loses or duplicates delivery or upload): they carry the waiter, the projection's equivalence, the first switch (local delivery and every irreversible effect onto the projection; M3's raised as ruled by the design session (sminos-dianosis)), the uplink's switch, the dialog-bound terminal observation (M5's raised as ruled by the design session (sminos-dianosis): an observation applied to the wrong dialog answers a permission prompt) and the thin CLI's freshness rule, where a defect silently loses or misroutes delivery or a decision. The finished initiative is accepted by items 1–12 on both platforms.

## Plan of Work

Each milestone lands on `main` as its own PR. New paths sit behind today's behavior until their acceptance items pass on the **switched** path. A shadow comparison or component check is a milestone's exit criterion, never the end-to-end proof: while the old path still delivers an event, that is not evidence its replacement works. A consumer switches only in the milestone that proves it, and its predecessor is removed only after that. When a switch makes an implementation-bound check fail, that check (the `sminos-idle` gate included) is replaced in the same milestone by one that proves the same guarantee (item 5). Milestones run in order. M5's Task Board part and M6 may start once M2's projection serves queries.

### M0 — the fleet benchmark and today's baseline
**Goal:** acceptance item 1, with today's numbers recorded. Every later claim becomes a measurement.
**Scope boundary:** benchmark and test code only. It changes no shipped behavior.

### M1 — the waiter, inputs and recovery, with the projection's session layer
**Goal:** the waiter (E2) on both platforms; pokes from this version's writers; process-exit watches; recovery (E6); the projection's session layer (incarnations, records, presence facts); `daemon status` coverage.
**Exit criteria (component and shadow):** item 5's recovery cases on the waiter, item 11, and presence facts matching today's reader in shadow, with today's paths still driving everything.
**Exposes:** the poke datagram (E8); the session layer's query interface.

### M2 — the projection's members, cursors and equivalence
**Goal:** member rows, bindings, addresses and departures from per-writer cursors (E3), plus the golden equivalence comparison (item 8). No consumer switches until it passes.
**Exposes:** the projection's query interface for members and addresses.

### M3 — `daemon run` on the projection
**Goal:** the tick is replaced by facts, obligations (E5) and deadlines. Reconciliation runs only for what changed. Delivery, `publish_state`, the thread sweep, release and channels read the projection.
**Proves, on the switched path:** item 9's daemon-owned parts (delivery retries and outage recovery, the first state at once and `STATE_HOLD`, restart reconstruction of wakes and asks, durable effects only on positive absence), and the `daemon run` share of items 2–3 and of item 4's local delivery.
**Also in this milestone:** M3 replaces the query-time local inputs of M2's member rows (seats, live records, forks: today's `seats()`, `_local_sessions` and `peer_records`, read machine-wide at each query) with the session layer's per-session facts, so a project's query no longer walks machine-wide inputs. Item 3's flatness under fleet growth depends on it.

### M4 — the uplink on baseline and deltas
**Goal:** the uplink consumes the projection (E4, E8), stops reconciling, and sends uploads, host messages, outcomes, member frames and presence when facts name them. It runs standalone over its own read-only projection when no provider answers. Its passes and `POLL` loop retire, and the `sminos-idle` gate is replaced in this milestone (item 12's measures on a reduced fleet).
**Proves, on the switched path:** item 4's endpoint legs (own events, presence, prompts and questions, inbound imports, desk subscriptions); item 5's rebaseline case; item 9's upload-window reconstruction; the uplink's share of items 2–3. This milestone carries the highest risk of silently lost delivery, so its review is at high.
**Also in this milestone:** the uplink exposes when it defers an upload at its window. Item 1's saturation scenario then checks that the window really filled and drained. Today that scenario only shows a backlog: M0 found no signal to observe.
**Carried from M1:** On macOS, an older copy's unannounced append to a cold writer is found only at the coverage pass (E6). M4 decides from its endpoint legs whether its consumers need it sooner, for instance a shorter pass over writer files alone.

### M5 — bridges and the Task Board
**Goal:**
- The bridge child's idle wakeups go. Its terminal-decision observation becomes dialog-scoped and bound to its dialog (E4).
- The bridge status line is pushed (E8), with probes kept for older bridges and for post-operation evidence.
- The Task Board's per-session status files and producer mark, and the mod reading them (E4, E8).

**Proves:** item 10, and item 2's per-session residual measured with the integrated bridges and mods.

### M6 — the thin CLI
**Goal:** E7, proved by item 7 and item 4's `say` leg.
**Scope boundary:** the common verbs only (`say`, address resolution, `who`, `list`, the hooks' `record`). The others keep today's path.

### M7 — the residue: reads that grow with history or fleet
**Goal:** the known places where a change's cost, or a pass's cost, still grows with log history or with the fleet are fixed, each proved flat at component level (a component test shows the path's cost within 1.5× as the history or fleet it used to grow with goes up 10×), with no behaviour change (an equivalence test against the old read, or the existing suite's cases for that path) and no path that can leave work undone with no deadline (dirty until clean, `sminos.deferred()`'s docstring, and the rolling backstop hold). An item found already flat, or not where the cost is, is recorded with its measurement. A fix that replaces a read on the delivery or upload path keeps the old read reachable behind an environment lever until M8's soak.
**Why split from M8 (the design session's ruling, 2026-12-15):** so that the VM run validates these fixes rather than discovers them, and VM time is spent once.
**No VM.** Component tests over synthetic histories and project counts; Linux is CI's Ubuntu runners (every `SMINOS_PART`).
- (from M3) The rolling reconciliation's full turn reads the whole log through `ensure_record` → `publish_owners` → `_lineage_scan` (about 94 ms a turn at a 10,000-event log): a cost that grows with history, in the catch-all rather than on any change's path. Key that read by the member layer.
- (from M3) `holder_push` reads the recipient's own writer whole on each push (`_own_events`, older than M3), growing with that writer's history. Serve it from the member layer's per-writer cursors, the addressed index, or a read keyed the same way.
- (from M4) `HubLog.uploads` reads a hot writer whole on each upload pass (older than M4): key the read by offset.
- (from M3) The coverage pass itself, about 56 ms at 300 projects, is mostly `refresh_known` re-resolving every root each pass: key it by stat.
- (from M3) The waiter's sweep and rescan (about 0.175 CPU-s a pass at 1,000 projects): skip unchanged directories by their own key wherever the platform allows it soundly. E6's coverage guarantees bind: an older copy's append to a cold writer on macOS is still found within one pass.
- (from M3) A start's member-layer drain: after a cold start the first delivery comes 5–8.5 s later, against the tick loop's 1.65 s, and a restart in place (every plugin update) 4.8–5.3 s against 3.3 s. E1 allows a saved cache, used as a cache and never as truth, or a narrower first slice.
- (from M6) The executor's re-warm after a burst (`known_logs` and `seats`) and its RSS at 1,000 projects, and a qualified say's name index (`Queries._names`: every seat's launch directory and `resolution_sig` per ask) with the fleet's seats: measured on synthetic projects (projects are files), fixed where not flat.
- (from M4, M5, M6) The waiter, projection, feed, uplink, bridge child, Task Board producer and thin-CLI tests on Python 3.10 (a local 3.10 interpreter or colima).

### M8 — scale acceptance on both platforms
**Goal:** items 1–6 and 9–11 run at full scale (300 sessions, 1,000 projects) on the MacBook and on the Linux host, the remote trace is taken, and the levers the measurements decide are tuned, each keeping a rollback lever that `service_env` carries. Retiring the old paths is M9's, after a soak.
**Where:** the full-scale runs, and the 300-session and Linux baselines of today's code (`origin/main` at M0's merge, `7e2e9d67a`), run on the Linux host (the Acceptance preamble: GitHub-hosted runners while devcloud cannot make a VM). macOS runs up to 30 sessions, on the macOS runner and the MacBook's live-3 fleets. There is no 300-session macOS run, by the owner's ruling of 2026-12-19 (the Acceptance preamble says why).
**First (the M7 residue, ruled by the design session):** the uplink's `_membership_in_effect` bounded by a candidate set; `notice_former_writers`'s whole read when a former-name writer's late events are the hub's; the executor's lines carrying a path that is not UTF-8.
**Also in this milestone (from M3):**
- Every 30-session figure from M3 on is the VM's (the Acceptance preamble): M3's live-30 delivery and flip figures, taken on the MacBook under load, are confirmed there, and a flip's cost is measured from 30 to 300 live.
- The bench grows a recipient's own writer too, so that item 3 measures `holder_push`'s read of the recipient's events at fleet scale (M7 fixes and proves it at component level).
- The rolling full reconciliation (E5) scales with the projects that have local evidence here, so it grows with the fleet. If it pushes the 300-session quiet machine past item 2's 1%, M8 trades the fraction against the bound (for instance 1/20 of them a pass, for 20 minutes).
- The coverage pass and the waiter's sweep at 300 sessions, after M7's fixes; a mirror's quiet fetch every 20 s with mirrored projects in the fleet.
**Also in this milestone (from M4):**
- Item 3's uplink share: `bench_fleet.py --scenarios upload` (remote `say`s through `nudge_daemon`) at 100 and 1,000 projects, cost per change within 1.5× and the fan-outs it took; and item 1's saturation scenario with the upload window's figures. The MacBook's load never fell under 15 during M4.
- The quiet uplink's react rate on the full fleet (about 7 a second at the gate's 15 live, cheap; Outcomes, M4), once M5 removes the bridge probes.
- A subscription or RPC for a row the feed lacks waits for its sync on the RL10 dispatch thread, up to 5 s while the provider is away (M4's review, recorded); defer it by sync id if the VM's traces show it.
- The waiter, projection, feed and uplink tests on the VM's Linux (M4's Linux run was CI's Ubuntu runners).
**Also in this milestone (from M5):**
- Item 2's per-session residual at 30 and 300 on the VM, and on Linux (M5 measured it at live 3 on the MacBook only; Outcomes, M5). At live 3 a bridge is 0.010% of a core, so 300 bridges would be about 3% of a core: against item 2's 1% for the whole machine, the bridges' share is M8's to settle.
- The bridge mod's heartbeat is now most of a quiet bridge's cost (Outcomes, M5: about 0.6 ms of the child's CPU and 9 context switches each, every 5 s). If the fleet puts it past item 2's share, slowing the heartbeat that is posted is the lever, not the mod's `beat()` callback around it: that callback also catches a missed session switch, rechecks an unknown turn state and refreshes agents and the catalog, which must keep their pace. On the receiving side, the status line's lease and the uplink's expiry depend on the posted heartbeat's timing.
- The uplink's requests reader still takes every line of each bridge's unfiltered stream, the heartbeat-driven ones included. `only=` would narrow it, but the scripted endpoint of `fake_session` refuses a query path; measure the reader's share at 300 before narrowing it.
- A store change rewrites every session's file (E8: the store's `seq` is in each answer), about 100 ms at 300 sessions (Outcomes, M5). Measure how often the fleet changes the store; this only matters if changes are frequent.
- The bridge child, the producer and the mod's stand-in on the VM's Linux (M5's Linux run was CI's Ubuntu runners).
**Also in this milestone (from M6):**
- Item 4's `say` leg on the fleet: `bench_fleet.py --scenarios active` at live 3 and at 30 and 300 on the VM, with `--daemon-env SMINOS_THIN=0` beside it for today's path. M6 measured it only in `test_thin.py`'s home, 20 sequential calls between two sessions (Outcomes, M6): item 4's p95 under 100 ms under active contention, on both platforms, is proved here. No window with the MacBook's 1-minute load under 15 long enough for a bench run came while M6 was open.
- The executor's RSS and `sync_now`'s hold on the fleet, after M7's component figures (M7 could not read RSS on the loaded MacBook; its new kept caches hold 2 MB at 1,000 projects by tracemalloc).
- A qualified say's name index (from M7, as the design session ruled): about 77 µs per distinct seat directory a name-index ask (`resolution_sig`, E7's freshness over inputs nothing watches; `_names` 0.97 → 7.3 ms from 10 to 100 seats at 1,000 projects), about 10 ms of CPU at 300 seats with about 100 distinct directories. A `say @project/alias` asks twice (`names_channel`'s `channel`, then `_resolve_tag`'s `resolve`); M7 checks the seats once a call (on the call's own connection, `Queries.checked`: E7's freshness is against every write completed before the call, which the first ask's check saw), so a qualified send pays it once, against item 4's 100 ms. M8 measures the whole qualified send at the fleet's real distinct directories (`bench_fleet.py`'s `@alias#short` probe takes neither ask), and weighs keeping seat signatures fresh by watch (T13's privacy prompts) only if it is larger.
- The start's joins before the baseline (from M7): until the baseline is read, each join on sight (`moved_here`) reads every project: one recipient's cold-home start took 0.019 → 0.100 s to its first delivery from 100 to 1,000 projects. A start with several unjoined local sessions (a fresh home, or a restart with new sessions) pays it per join.
- The thin path on the VM's Linux (M6's Linux run was CI's Ubuntu runners).
**Levers the measurements decide:** the bridge heartbeat's pace, the rolling reconcile's fraction, narrowing the requests reader with `?only=`, the store-rewrite frequency, `sync_now`'s hold, a mirror's fetch cost, a qualified say's per-seat-directory `resolution_sig` check, the start's per-join cost before the baseline, the executor's RSS. A lever changed keeps a rollback lever in `service_env`.
**Retiring the old paths** is M9's (below), not M8's: removing a rollback lever needs the soak first.

### M9 — retire the old paths
**Goal:** the polling paths and their rollback levers go, once each replacement has proven itself at scale (M8) and through a soak of at least one week on the owner's Mac in which no rollback lever was used.
**Starts when:** M8 has landed and the soak has run. The design session (or the owner) confirms that no lever was used, from the levers set in the service's environment (`service_env`) and in sessions' environments over that week. The owner cut the week to 6.2 days on 2026-12-23. *Why:* the soak tests the event paths, which had run clean throughout; its last 18 hours would not have tested the removal itself.
**Inherits:**
- the rollback levers to remove, with the paths they keep: `SMINOS_DAEMON_LOOP=tick` (the tick's loop; also the bench's A/B), `SMINOS_UPLINK_LOOP=poll` (the polling uplink), `SMINOS_BRIDGE_PUSH=0` (the bridge probes as the only status source), `SMINOS_TASKS_STATUS=0` and `SMINOS_TASKS_FILES=0` (the mod's `task status` as the only source), `SMINOS_BRIDGE_WATCH=0`, `SMINOS_THIN=0`, M7's read levers (`SMINOS_OWN_READ`, `SMINOS_UPLOAD_READ`, `SMINOS_SWEEP_RELIST`, `SMINOS_START_AHEAD`, `SMINOS_GUESS_SCAN`, `SMINOS_ORG_REREAD`, `SMINOS_MIGRATE_REREAD`), and whatever levers M8 added (its Outcomes name them);
- the checks bound to those paths, each replaced by a check of the same guarantee, never dropped (item 5): the rollback-path runs of the uplink suites (`SMINOS_UPLINK_LOOP=poll`), the bench's `--daemon-loop tick`, and the fixtures that set a lever;
- what stays for older copies while they are supported (N5): the bridge probes for a silent stream, the nudge's touch and the uplink's bare-nudge fan-out, the mod's fallback to `task status` (an incompatible or stalled producer);
- what M8 records as not proved (its Outcomes), for M9 to settle first or carry on.
**Scope boundary:** removal and its check replacements only; no new behavior.
**The design session's rulings (2026-12-22):**
- **The levers to remove, as the code holds them:** besides those above, M8's `SMINOS_REQUESTS_ONLY`, `SMINOS_BRIDGE_BEAT` (also set in sessions' environments) and `SMINOS_PEER_REREAD`. M5's and M10's producers withdraw their marks under the tick's loop, and those withdrawals go with it. Tuning knobs (`SMINOS_SWEEP_EVERY`, `SMINOS_MIRROR_EVERY`, `SMINOS_THREADS_MARK_EVERY`, `SMINOS_THREADS_ROLL_EVERY`) are not levers and stay. The removal is complete when no lever named here or in M8's Outcomes is read anywhere.
- **A service installed before M9** may still carry a lever in its environment. It starts normally on the events path, with a line in `daemon.log` naming what it no longer reads.
- **`daemon tick`, the one-shot verb, stays.** It is not a lever, the suites drive the daemon through it, and N1 names it among the writers. Removing the tick's loop removes one caller of its delivery, not the delivery.
- **The waiter's failure keeps the tick loop's guarantee.** The tick's loop was also where `daemon run` fell when its waiter failed or was not ready within `READY_WAIT`: delivery went on, slower. That guarantee survives the loop's removal through the design's degraded mode. A waiter whose kernel interface failed puts coverage in the degraded state, and `daemon status` says so and why. The loop then runs on its passes alone, at a cadence that keeps delivery close to the tick's (about 5 s), and retries the waiter. A setup still running past `READY_WAIT` is shown as "not ready", degraded, and nothing is delivered until it finishes. The design session accepted this limit on 2026-12-22: the setup's work is the baseline read of the logs, which the tick's loop made too, so the tick never covered a hang there. Coverage returns to full when the waiter comes up. `daemon run` exits for its service manager only when the projection itself cannot start. *Why:* a persistent failure, such as a kernel limit or the descriptor budget, would otherwise become a crash loop that delivers nothing. Proved by an injected waiter failure at start: status reads degraded, a say is still delivered within the pass cadence, and status returns to full once the waiter recovers.

### M10 — the threads status file
**Goal:** the threads mod reads a file `daemon run` keeps instead of running `list --spawned --json` on a timer. The producer is the E8 row "per-spawner threads status file". The mod side (swapping its read for the file, as `tasks.tsx`'s `statusDir` does) belongs to the session that built the pane (`agent-thread-spawn`), once the producer lands.
**Independent of M9:** it can land before or after M9. It adds no rollback lever, so M9 has nothing of it to remove.
**Inherits:**
- `sminos_spawned.py` and `list --spawned --json` from #922 (branch `threads-view`; row function final at `7582248`, merging on the owner's word). Build on that function, and change it only with that session's agreement: the command's output is the file's contract.
- M5's producer (`sminos_task_status.py`) as the pattern for the mark, the epoch, the removal rules and the tick-loop withdrawal.
- E5's rule: every unfinished obligation keeps a reason to run again. A failed pass stamps nothing and makes the next one whole.
- E7's freshness rule: the warm rows `daemon run` computes must be fresh against writes completed before the pass. M10 establishes which of sminos's in-process caches the row function crosses, and whether each one is validated against its file.
**Proves:**
- **Equality:** after each step of a fixture, a spawner's file `status` equals `list --spawned --json`'s answer for that spawner. The steps are: a spawn started; a local thread working, then idle, then stopped and ended; a thread with former ids; a remote thread; a say each way, including through a `~digest` audience stream; a thread retired; the spawner stopping.
- **Latency:** a change that moves a local row reaches the file in under 1 s p95. A remote thread's row reaches it within one beat (20 s).
- **Removal:** a spawner that stops, or that has no thread rows left, has no file within one beat, and a session that spawned nothing never has one.
- **The beat (narrowed by the design session's ruling of 2026-12-20):** it re-derives only the spawners with a row no local fact covers: a thread on another machine, or a row from its spawn record alone (state null). Local rows are moved by facts, and their backstop is the coverage pass (E6), as everywhere else in the loop. The mark is still stamped every 20 s while clean. *Why:* a beat re-deriving every spawner measured 337–466 ms of the loop's CPU at 10 spawners of 10 threads, about 2% of a core.
- **The rolling pass (the design session's ruling of 2026-12-20, after three review rounds each found an input of `rows()` that no fact named):** every spawner is re-derived at least once every 300 s, spread across the beats in batches of a third of the spawners, so that no single beat re-derives everyone. Batching was accepted by the design session on 2026-12-20, after the bench showed that drawing a project's view is most of a computation's cost: a spawner a beat drew a view for each, and a batch shares one run's views. Any input no fact names is then stale for at most 300 s. The fast-path fields keep the latency bar above: a thread's state, the exchange, a thread appearing or ending. *Why:* the producer does not own the row function, so it cannot enumerate every input of it, and E5 has every producer keep a rolling backstop.
- **Cost:** with nothing changing, the producer's only work is the 20 s beat and the rolling pass's share of it. The two are measured together at 10 spawners of 10 threads each (target: about 0.05% of one core with every thread local), and each part is recorded. The cost of one recompute driven by a fact is reported per spawner and per change.
- **Mixed versions (N5):** a `daemon run` without the producer leaves no mark, and an older mod meeting a newer mark version falls back to the command.
**Scope boundary:** the producer, its contract and its checks. No mod change, and no change to the command's output beyond what equality needs (agreed with that session).

## Outcomes & Retrospective

### Baseline (M0)

Today's code is the scripts at `738889d25`. The bench is `bench_fleet.py` as of `35ff8cc75`, which has the review's fixes. Runs were on the owner's MacBook (10-core M1 Max, macOS 27.2) on 2026-12-13, 19:09–21:03. The machine: 1,000 projects (100 hub with a checkout, 500 followed, 100 retired and unopened, 298 local, 2 machine projects), 60 long histories, one log of 100,000 events.

- **Why 30 and 100 sessions.** The MacBook is the owner's working machine, with about 35 live sessions whose jobs held its load at 20–240 through the evening. The 300-session run was moved to M7 by the dispatching session, so today's per-session slope comes from two points. One 300-session run was made anyway. It took the machine from load 20 to 245 (its own start-up, plus another session's filesystem crawl) and its windows ran at load 135–245, so it is an indication only, not a baseline. Full-scale runs now go to a devcloud VM (the Acceptance preamble).
- **What holds under load.** CPU is the CPU-seconds the fleet's processes consumed. It held: quiet CPU agreed within 8% between runs at load 20 and load 240. Launches, wakeups and descriptors held too. RSS did not: quiet RSS at 30 sessions was 1.1 GB in one run and 0.8 GB in another. Latency is wall time, which does not hold under load. Load is sampled only at each window's two ends (each window's JSON has both), and a latency leg is quoted only from windows that read under about 32 at both. Latency legs have n = 1–5 per window, so a p95 is a tail sample, not a percentile. M7's controlled VM run is the latency baseline that later milestones should compare against.
- **Two bench versions.** v1 is before the review's fixes: active traffic reached about 0.25 sends/s rather than 1/s, sends ran `sminos.py` directly rather than the launcher, and probes matched loosely. v2 is after them. Each number below says which it came from. The 100-session scenario runs exist only in v1, because v2 never found load under 30 for them. v2's 30-session long-log run applied every event it sent, and its CPU per append matched v1's within 1%. That validates v1's long-log CPU and nothing else: the v1-only churn, blocked and unannounced figures at 100 sessions are indications.
- **Kept.** Every run's JSON and text output are in `~/.local/share/sminos-uplink-events/` on the MacBook (`m30-a.json`, `m30-a-v1.json`, …), not in the repository.

**Quiet, per window of 60 s** (% of one core; figures per second; process figures at the window's end). v2 runs; the 300 column is the indication only.

| | 30 sessions | 100 sessions | 300 (contended) |
|---|---|---|---|
| sminos, whole machine | 47.8% | 83.9% | 190% |
| `daemon run` | 23.6% (a tick is about 1.4 s of CPU every 5 s) | 32.0% (1.5 s) | 29% (tick wall 9 s, past its 5 s interval) |
| uplink | 14.6%; 33 threads, 35 fds | 18.5%; 103 threads, 105 fds | 23%; 305 threads, 305 fds |
| bridges | 2.1% (0.071% each) | 9.4% (0.094% each) | 39% |
| mods (the `task status` the Task Board mod starts) | 7.4% (0.25% a session) | 24.0% (0.24% a session) | 99% |
| context switches / wakeups | 1,454 / 423 | 3,202 / 1,302 | 12,072 / 4,125 |
| process launches | 1.50, all the mods' (each `task status` is three: the launcher's `readlink` and `dirname`, then Python) | 5.00, all the mods' | 5.4 (v1: Python starts only) |
| RSS / threads / fds | 0.8–1.1 GB / 185 / 189 | 2.2 GB / 605 / 609 | 4.0 GB / 1,810 / 1,819 |
| kernel watches | none (no kqueue); vnode fds 68 | 208 | 615 |

What the table shows:
- **The quiet slope is about 0.5% of a core per session.** Each session adds a bridge child (about 12.7 wakeups/s, 17 MB, 5 threads, 0.07–0.09% CPU). It also adds one `sminos task status` a minute: three process launches, about 150 ms of CPU.
- **The fixed cost is about 38% of a core at 30 sessions.** That is the daemon and the uplink re-reading 1,000 projects.
- **The uplink holds one descriptor per bridged session: 35 at 30 sessions, 105 at 100, 305 at 300.** At 300 that is past the soft limit of 256 that launchd gives `daemon run` and its uplink. This is a real failure at that scale, not a cost: an uplink under launchd would hit `EMFILE` past about 250 bridged sessions. The bench raises its own limit, so it shows only as a count. The fix is the raised `RLIMIT_NOFILE` that E2 commits the daemon to.

**Active.** The traffic is a peer `say` due every second across 8 hub checkouts, at most 8 in flight, plus the probes. Today's CLI cannot sustain that rate:
- At 1,000 projects one send costs 6.2 CPU-s at 30 sessions and 6.4 at 100 (v2, through the launcher, at load 130–210), because the CLI reads and reconciles every project. v1, which ran `sminos.py` at load 12–18, measured 4.5.
- With 8 in flight, v2 completed 16 traffic sends in its 73 s window at 30 sessions (0.22/s) and 19 in 86 s at 100 (0.22/s). It admitted 0.33/s and 0.29/s, and skipped the rest. The sends that completed in the window used 1.5 cores of CLI; sends still in flight at the window's end add to that.
- The fleet's own sminos CPU under that traffic was 47% at 30 sessions and 78% at 100 (v2). v1, under its lighter traffic at load 12–18, measured 55% and 92%.

Latency, p50 / p95 in ms, from the v1 windows at load 12–18, under v1's lighter traffic:

| leg | 30 | 100 |
|---|---|---|
| `say`, invoked → inbox (v1 ran `sminos.py`; the launcher saves its compile) | 4,323 / 6,052 | 4,937 / 6,249 |
| local, event written → inbox | 31 / 68 | 41 / 109 |
| own event → endpoint | 418 / 554 | 402 / 552 |
| engine record → presence at endpoint | 2,661 / 10,268 | 2,458 / 9,062 |
| transcript append → desk subscription | 2,495 / 2,582 | 2,243 / 2,424 |
| prompt, bridge → endpoint | 6 / 45 | 8 / 40 |
| inbound, endpoint → inbox | 237 / 330 | 260 / 363 |

**Scenarios**, 30 s windows, 30 / 100 sessions. 30 is from v2 unless marked; 100 is from v1.

- **Long log.** Another machine's writer is appended once a second through the endpoint. On the 100,000-event log, sminos spends 1,652 ms of CPU per applied append at 30 sessions and 1,831 ms per sent append at 100. On a short log it spends 1,307 and 1,594 ms. Each import nudges a whole `daemon run` tick: the daemon runs at 82–99% of a core, the uplink at 59–64% on the long log and 24–33% on the short.
- **Churn.** One unrelated `claude -p` record a second, each living 4 s, raises the uplink from 15% to 74% of a core at 30 sessions (89% in v1), and to 59% at 100. This is T3: every project is re-read on each process start and exit.
- **Blocked recipient.** With one recipient's inbox hung, the unrelated legs hold (p50): local 49 ms at 30 sessions and 50 ms at 100, inbound 423 ms and 279 ms.
- **Saturation** (30 sessions; the window's load rose from 32 to 79, so its times are contended). This is a backlog test: nothing observed the uplink refusing at its window, because today's uplink exposes no such signal. With the endpoint not reading for 10 s, 77 events (4.6 MB, more than the uplink's 4 MiB upload window) were written to cold writers. One frame was already in flight when the reading stopped. All 77 were up 9.1 s after reading resumed. After a dropped connection, the uplink's next hello came 20.4 s later, and an event written after the drop reached the endpoint 23.1 s after its write. At 100 sessions (v1, ten small messages, load 21–24): the backlog drained at once, the hello came 4.3 s after the drop, and the event took 9.3 s from write to endpoint.
- **Unannounced writes.** One append to a cold writer reached the endpoint in 0.20 s at 30 sessions (v1, load under 25) and 2.9 s at 100. A burst of 50 across 50 writers took p50 3.0 s and 8.4 s, p95 5.1 s and 17.0 s.

**What the Linux run (M8) needs:**
- a devcloud VM with Python 3.11 or newer (the bench uses `Popen`'s `process_group`) and `ps` from procps;
- no root;
- about 3 GB of free memory at 100 sessions and about 6 GB at 300;
- `ulimit -n` of at least 4,096;
- inotify use read from `/proc` by the bench (instances, watches). The default `max_user_instances` of 128 matters only once a design holds a watch per process.

### M1 — the waiter, inputs, recovery and the session layer (shadow)

What landed. None of it drives a behavior yet: today's tick does every duty.
- `sminos_waiter.py`, the waiter: kqueue on macOS; on Linux, epoll holding one inotify fd and a pidfd per process.
- `sminos_poke.py`, the poke datagram (E8's shape above), sent by `_append`, `_write_record` (seats, session records), thread records, the words store and `nudge_daemon`.
- `sminos_projection.py`:
  - coverage and recovery (E6);
  - the session layer: incarnations, records, presence facts. Its query interface is `live()`, `presence(sid)` (`running`, `absent` only on positive evidence, `uncertain`), `holders(sid)`, `generation` and `subscribe(fn)`;
  - the waiter thread in `daemon run`, the status file `daemon/waiter.json`, and the presence shadow.
- `daemon status` shows the waiter's lines.
- `daemon run` raises `RLIMIT_NOFILE` to 65,536 (capped at the hard limit), and the uplink inherits it.

What it proved, on macOS 27.2 and Linux (colima, kernel 6.8, Python 3.12; the waiter and pokes also on 3.10), as `sminos/tests/test_waiter.py` and `sminos/tests/test_projection.py`:
- **Item 5's recovery cases on the waiter.** Each was found within one coverage pass: a dropped poke, an older copy's append to a cold writer (on macOS only the pass sees it; on Linux the directory's watch reports it by name), an injected overflow (a write made while the repair held was kept), and a dead watch (a log directory replaced while hints were lost: the pass found the path's inode moved and armed it again). A burst of 50 overflows was one repair, plus at most one trailing repair. A real inotify overflow (17,000 events) is reported as one on Linux.
- **Item 11.** On a real `daemon run`, started at launchd's 256 descriptors, `daemon status` shows `coverage full` and the limit raised. An injected overflow shows `coverage degraded (repair in progress (injected overflow))`, then full again.
- **Presence facts match today's reader** (`sminos_plane.Records.scan`, read afresh) across a start, a status change, a death by kill (said by the exit watch within milliseconds), a reused pid, a same-pid `/clear`, two holders of one session, a torn record, a spare, a registered config dir, and a clean exit. The one difference is the expected one: a zombie, which the exit hint ends and today's `kill(0)` still counts as running. The shadow counts it as `expected`, not as a mismatch.

Facts learned that later milestones build on:
- An exit hint usually arrives before the parent reaps the process, so revalidation sees a zombie. Taking "gone, a zombie, or another process" as the end of the incarnation was needed (the dispatching session agreed). Otherwise every exit waits for a re-check.
- The waiter cannot rewrite its status file while it repairs, so it writes the file as a repair starts.
- On macOS a cold writer found by the pass is made hot (its own watch), since an older copy that wrote once tends to write again.

- Without an exit watch to be had (Linux's descriptor budget, or an error), an incarnation's identity is still read, coverage says degraded, and the pass finds its exit. A directory replaced under its watch has its descendants' watches dropped and armed again: a watch holds an inode, not a path. A directory that cannot be listed is not an empty one: what it held stands, and coverage says degraded until a pass reads it. The branch review at high found these and seven others (finding 10 is the bench's own timing, fixed in `sc_overflow`). Each has a regression test in `ReviewedTest`, which fails on the pre-fix code.

**The shadow's cost**, measured on a synthetic home of 1,000 projects (2,105 directories, 4,454 tracked files: 750 session records, 167 thread records, 103 seats):

| | macOS (kqueue) | Linux (inotify, colima) |
|---|---|---|
| baseline at start | 163 ms CPU | 55 ms |
| idle, 20 s | 0.0 ms CPU | 1.0 ms |
| one coverage pass | 102 ms (0.17% of a core at `SWEEP_EVERY` 60 s) | 59 ms (0.10%) |
| descriptors | 2,105 (one a directory; the raised limit holds them) | none for directories (one inotify fd) |

The presence comparison runs at most every 10 s, over the engine's records (about 3 ms at 35 records). An engine-record fact recomputes only its own session.

**The fleet bench at 30 sessions, `overflow` only** (macOS, 22:20, load 25 to 23). The run is kept as `~/.local/share/sminos-uplink-events/m1-fleet-30-overflow.{json,txt}`.
- `daemon run` held 2,213 descriptors (2,208 vnodes), which is the waiter's directory watches over 1,000 projects. Its CPU was 26% of a core through the scenario. M0's quiet window had 23.6%. That figure includes the injected repair and is not a quiet window, so it says nothing more.
- Today's path still delivered every write to the endpoint: one append in 0.71 s, and a burst of 50 at p50 2.8 s. After the injected overflow, the repair found the next write in 0.165 s.
- This run's waiter timing sampled the trace only once, at the moment each write reached the endpoint, so its waiter figures came back empty. The bench now waits for each fact on its own, up to one pass plus a margin (`sc_overflow`).
- **Re-run with that fix** (22:52, load 10.5; `m1-fleet-30-overflow-v2.{json,txt}`), with the waiter at its default `SWEEP_EVERY` of 60 s. On macOS the waiter found every unannounced append to a cold writer within one pass, none missed: one append at 61 s, and a burst of 50 at p50 47 s, p95 47 s. After the injected overflow, with every poke dropped, the repair found the next append in 0.30 s, and the burst after it fell to the next pass (p50 59.7 s, none missed). Today's path delivered them all meanwhile (a burst at p50 2.5 s). `daemon run` held 2,262 descriptors and ran at 27% of a core in a window that includes its tick at 1.16 s a tick. That is today's tick, unchanged; the waiter's own part is the table above.
- So on macOS an older copy's unannounced append to a cold writer is found by the pass, not at once. The latency budget for that case is `SWEEP_EVERY`, as E6 says. M4 decides whether its consumers need it sooner (for instance a shorter `SWEEP_EVERY` over writer files alone).

### M2 — the member layer from per-writer cursors, and equivalence with `view_of` (shadow)

What landed. Nothing switches: today's tick still draws every member from `view_of`.
- `sminos_members.py`:
  - **Cursors (E3).** Each writer file of each project's log has a cursor: its stat key, the bytes folded through the last newline, a guard (the 32 bytes before that point) and a provisional tail (a last line with no newline that parses, which today's reader takes too). A file that grew, with its guard and tail intact, is read from the cursor on. Any other change is a reset of that file alone: another inode, a shrink, the same size under a moved mtime, or a guard or tail that differs. A file that is gone holds nothing; one that cannot be read keeps what it held.
  - **Rows.** Each session's row is `_projection`'s row of it, folded from its own events alone. An appended event that sorts after every event of its session (a later (ts, writer), a higher seq of its writer) is folded on; any other folds that one session again. Cross-writer append order is never assumed. Each project's rows are an `Info`: a dict in the log's order of first appearance, keeping its thread index.
  - **Queries** (`Members`), for M3's duties, M4's uplink and M6's CLI: `view(project)` (members, seat rows, retired, ended, info, generation), `members`, `member(project, sid)`, `match_members` (sminos's rule over these rows), `addresses(project)` (every name a member answers to, as a resolver's candidate index), `bindings(sid)` (each project whose log holds its membership, current and previous, with its threads), `here` and `departures(project)` (the plane's tombstones), `generation` and `subscribe`. Every query drains first; `fresh=True` also re-reads the project's files by stat key, which is fresh against writes nobody announced (E7's rule, for M6).
  - **Threads.** The waiter thread only notes a writer file's path (`Logs.note`). Folding and queries run on one owner thread, the tick's in `daemon run`, because member rows touch sminos's caches.
  - The member shadow (`Shadow`), on the tick's thread. It compares each project's view that the tick drew (through `sminos.VIEW_TAP`) with the projection's, only when the projection's files are the ones that view read (its signature). So the two sides read the same bytes, and any difference is a real one. `daemon status` shows its line.
- `sminos.py`: `_projection` is split into `projection_step` (one event moves its own session's row, nothing else) and `projection_finish` (`continues`, `status`). `view_of`'s assembly after reconciliation is `view_parts`, which the projection calls too: one rule for member rows, with no second copy to drift. `thread_sessions` reads a kept index when its info has one. `match_members` takes `members_of`.

What it proved, on macOS 27.2 and Linux (colima, kernel 6.8, Python 3.12; the module imports and folds on 3.10), as `sminos/tests/test_members.py` and `sminos/tests/test_members_golden.py`:
- **Rows from cursors equal `_projection` of the whole merged log** after every kind of change. A fuzz of 400 seeds × 150 operations checks this after each step, and the suite runs 40 × 60. The operations are appends across writers and streams in any cross-writer ts order, late imports, another machine's writer, torn lines completed, shrinks, atomic replacements, rewrites in place, and deletions. The thread index is checked too, as is the order of first appearance.
- **Item 8, the golden comparison.** Each comparison runs `view_of` first (it reconciles, as the tick does), then reads the projection fresh. Equal means: the member rows (every field but the ages), seat rows, retired and ended rows, every session's row, `match_members` for every name a member answers to under each of its modes, and the plane's `here` and `left` (`Plane.refresh`). 80 comparisons were equal over 39 case runs:
  - **A session moving between projects.** The dual membership of one tick, then the move's retirement. `bindings` shows the destination as current and the origin as previous, reason `moved`.
  - **Hand-offs written by earlier versions.** Each copy (1.27.10, 1.51.0, 1.95.7 and this code) wrote the `retired continued` itself, and the job's row `continues` the old session.
  - **A restart over an older store.** A projection built from the files alone, after each copy wrote joins, a charge, a status, an end and a rename. It is equal to `view_of` and to the projection kept from facts across the same writes.
  - **A seat, a vacant seat and a fork** (this code, 1.51.0, 1.95.7; 1.27.10 has no such seat verbs).
  - **Appends queued for their writer head.** Under a new enrolment, a person's status and charge lines for a member wait in `queued/`, in no log file, and neither side shows them. The endpoint's `have` releases them above the head with the ts they were said at, after a later write of the member's own. Both sides then show the charge, and the member's own later status. A session's `joined` never waits (`waits_for_head`), so the E1 case is stated now as the appends that do.
  - **A seat handed off** (this code, 1.51.0, 1.95.7). The job holds the seat, and `bindings` names the seat as the job's and the old session's membership as previous, reason `continued`.
  - **A sender whose notification arrives after its upload.** Another machine's `say` is imported before its `joined`, which carries an earlier ts. The projection is told late, and is equal once told. A write never announced is folded by the coverage pass's sync.
  - **On a real `daemon run`**, the member shadow compared the tick's views through a join, a status, a move and a charge: 0 mismatches.
- **Where they could differ.** No E1 case differs. One shape could still differ: a writer whose events span two files, with its clock gone back. Ranks (below) are kept per file, so a session's events there could be ordered otherwise than the whole log's merge orders them. Each writer's seq order, the authority, is the same either way. A `view_of` holding an append of its own reconciliation that waits for its writer's head (seq None) would show what no file holds yet. Today no reconciliation appends through a writer that waits; the shadow passes such a view by, and the projection, which holds what the files hold (N1), is right.
- **Merge order is kept exactly, even where a writer's clock went back.** `_merge` takes the next event from the stream whose head has the least (ts, writer). So an event's place in the merged log is (its rank, its writer, its seq), where its rank is the highest ts of its writer up to it, over every event of the writer, `say`s included. The member layer merges each session's events by that rank. The fuzz includes writers whose clocks go back, with `say`s between, and shuffled replacements; the rows and the order of first appearance are equal throughout.

**Cost.** Per-writer cursors make an append cost what was appended (`~/.local/share/sminos-uplink-events/m2-cost.txt`, macOS, one project of 300 sessions):

| events in the log | baseline (all files read once) | today's re-read and projection after one append | one append folded, p50 / p95 |
|---|---|---|---|
| 10,000 | 0.04 s | 28 ms | 0.042 / 0.105 ms |
| 100,000 | 0.33 s | 253 ms | 0.046 / 0.130 ms |
| 400,000 | 1.38 s | 1,150 ms | 0.040 / 0.090 ms |

After round 1's ranks (`m2-cost-r1.txt`), the baseline is about 15% slower (1.65 s at 400,000 events) and an append is unchanged (0.044 / 0.064 ms). An append to a 3,000-event history read the appended event and the cursor's two guards (under 850 bytes) and folded no session again; a late event folds only its own session. A query's assembly (`view_parts`) is still O(the sessions the project's log has ever held) for its filters, and O(machine) for its local inputs (M3's line above).

**The fleet bench at 30 sessions, quiet and active** (macOS, 23:52, load 5 to 32; `~/.local/share/sminos-uplink-events/m2-fleet-30-a.{json,out}`). `daemon run` with the waiter and the member shadow ran at 22.3% of a core in the quiet window (M0: 24.3%; M1's overflow runs: 26–27%), at a tick of 1.11 s CPU, unchanged. Its RSS was 334 MB against about 270 MB in M1's runs. The difference is the member layer's lifecycle events, held beside today's caches of every event while both run; M3's switch retires those caches.

Facts learned that later milestones build on:
- The member rows' local inputs come from today's readers, called machine-wide at each query (see M3's added line).
- `sminos status` and `sminos charge` take the member as their first argument.
- **Bindings** (`bindings(sid)`) leave out channels' logs (an older copy's `joined` there binds no one). Each project's entry names the seats its joins named, and `seat` is the seat of this machine that holds the session now.
- **Review (high), round 1:** 7 findings, all taken:
  - merge order across a writer's clock going back (above);
  - a failed read is read again at each drain, and a view names the project's unread files (`unread`), for a caller that must be fresh;
  - a file a fact said was removed is read whole;
  - a cursor checks the file's first 512 bytes and its birth time;
  - the queued case proved on the real writer, and its E1 statement corrected;
  - channels left out of bindings, and seats added to them;
  - the shadow compares with the tick's own seat read and title mode, and checks the files after drawing its view.

  Each has a test in `ReviewedTest` (or the golden file) that fails on the reviewed head.
- **Review (high), round 2:** 2 findings and 2 nits, all taken. An unreadable `projects/` keeps the baseline owed, retried at each drain. The birth time is checked before the stat key's shortcut. The guards' bytes are counted in the cost. The queued case's fixture stays in the test's own home. A same-key rewrite is stated as out of contract (above) rather than as recovered. The closing check found one more case, also taken: a project named by `sync` is read even while the root cannot be listed.
- A same-size rewrite in place within one tick of a coarse clock (Linux's timestamps) keeps a file's stat key (T4's racy key). The coverage pass re-reads racy keys only for files written in place (engine records), so neither the cursor nor today's reader, which is keyed the same, sees such a rewrite of a writer file. Writers only append, so it is out of their contract.

### M3 — `daemon run` on the projection (switched)

What landed. `daemon run`'s tick is gone from its default path. `SMINOS_DAEMON_LOOP=tick` keeps it as the rollback and the bench's A/B; the service install carries the variable (`service_env`), and M7 retires it. The uplink and the one-shot `daemon tick` still run today's code until M4.
- `sminos_loop.py`, the loop on `daemon run`'s main thread (its module docstring is the design as built):
  - **Turns from facts and deadlines.** A project's turn is `full` (reconciled, then every duty) when its rows, its local evidence or a deadline of its own moved; `state` for a record or a held word; `log` for a `say` (delivery and the release listing). Reconciliation reads the member layer's memberships (`Logs.memberships`), never the whole log.
  - **A flip is its session's alone.** A busy/idle change of an engine record gives a STATE turn scoped to that session (`Loop.state_turn`: its row through `Members.rows_of`, its candidate, its `STATE_HOLD` deadline, `publish_state(only=)`). The word it publishes moves no row listener and gives no turn (`Logs.words_only`). The live thread stores are read once while they hold still (`sminos_threads._live_threads`).
  - **Local inputs from the session layer** (`Inputs`, given to sminos as `LOCAL_SESSIONS` and `PEER_RECORDS`): a project's query no longer reads `seats()`, `_local_sessions` or `peer_records` machine-wide.
  - **Delivery off the loop's thread** (`Deliveries`, 16 workers, one pass a recipient at a time), each pass reading the member layer's addressed index (`Delivery`, `ProjectedLog`, `DeliveryLog`) instead of the whole log. A failed push runs again only at its retry deadline: a hint never counts an attempt (`deliver_next`'s `paced`). Locks met on the loop's own thread are bounded (`sminos.bound_locks`); a lock not had defers the work.
  - **Dirty until clean, and the backstop** (E5's new rule). Every scope stays owed until a run reports it clean (`sminos.deferred` marks work left undone, `sminos.due_at` work owed at a known moment); each coverage pass reruns what is owed and reconstructs from the files what still is; and a rolling full reconciliation turns every project with local evidence here at least once every `RESOLVE_WHOLE` passes (10 min).
  - **A side thread** for what pushes or waits on the network: the words door's replies and channels first, then a mirror's sync, an archive, the slow duties.
  - **Durations instead of tick counts**: `STATE_HOLD`, `STOP_GRACE`, `ABSENT_GRACE`, each an env override, each defaulting to the old tick counts' wall time at the given `--interval`.
  - **The coverage pass** (`SWEEP_EVERY`) looks at T1 inputs by stat key (`resolution_sig`, protected targets never followed; every `RESOLVE_WHOLE` = 10th pass resolves all of them), titles only where a member's transcript title moved, and runs no subprocess for a quiet project.
  - **The start** takes its backlog in 0.2 s slices: a log turn (delivery) for each project with members here first, then the full turns, projects whose log addresses a session here first; a fact's turn goes ahead of the backlog.
  - **Older copies' nudge-only sends**: a touch of `daemon/nudge` that no poke of this version accounts for starts the waiter's writer pass over every writer file's stat key.
- **E2 at the effect boundary** (`sminos.absent_now`, `absence_now`: a fresh read, then a strict scan of every record with each matching process's start read afresh; uncertain is never absence): a thread's stop and each question it closes (`close_questions(still=)`, checked after the writer locks), an end, a closed member's retirement, an older copy's lane B `ended`, a release's settlement (bound to the release mark still in force) and an expired release. The CLI's reconciliation takes the same check, so it too is conservative on a torn record now.
- **Publishing asks the files at its boundary** (`Link.withdrawn`, in today's uplink; written into E8's baseline-and-deltas row as binding for M4): nothing of a hub project goes up once its current registration, or its registered root's `.smns`, no longer names a hub of this org or names another project, checked before each enqueue by stat key. A full turn registers only a binding read from the checkout now (`Loop.binding_now`), so no kept resolution re-authorizes a withdrawn project.
- `daemon run` no longer keeps `_LOG_FILES`, `_MERGED`, `_PROJECTED` or `_MEMOS` past a batch. The presence and member shadows run only on the tick's loop.
- Mirrors: a local append pushes at once; a pull runs an interval after a sync that found something, doubling while quiet, up to `SMINOS_MIRROR_EVERY` (20 s): the core suite's 30 s cross-machine bound for git-mirrored projects. A project that becomes mirrored is synced at once.

What it proved, on the switched path (`sminos/tests/test_loop.py`, 75 tests, and `test_loop_refused.py`, against a real `daemon run`; macOS 27.2 and Linux, Python 3.12; CI's gates on Ubuntu):
- **Item 4, local delivery:** an appended `say` to its recipient's inbox p50 4–8 ms, p95 7–12 ms (macOS; Linux p50 4.5 ms, p95 8.1 ms). M0's local leg was p50 31 ms, p95 68 ms. An unrelated delivery while another recipient's push hangs: p50 5.5–6.6 ms, max 6.8 ms, asserted under 50 ms.
- **Item 6's nudge-only send** (a raw line on an existing writer file and a touch of the nudge, no poke): p50 7 ms, max 13 ms.
- **Item 9:** a blocked recipient delays no other delivery (above); 60 and more turns and nudges against a refusing recipient spend at most 9 attempts and give nothing up, and once it answers the message lands (without `paced` the test fails); a SIGKILL'd `daemon run` restarted reconstructs a failed delivery and completes it once, a failed wake's backoff (no launch before its due time, then one), a starting wake's grace (none during it, then counted failed and backed off), an ask the endpoint left unanswered (asked again 0.6–0.7 s after the start, settled once when answered) and a reply owed to a session that retired while no daemon ran; the first state is published at once and a later one only after `STATE_HOLD`, a held word surviving a SIGKILL; a kept refusal reaches `failed` in about 9 ms in a project with no further traffic; and no durable stop, end or retirement follows a resume within the grace, overlapping holders, an unreaped zombie, a torn record replaced through the grace, or a same-pid `/clear`. Every reason to run again added in review has a unit test that fails without it (`Units`).
- **Every existing behavioral guarantee** (item 5): every `SMINOS_PART` and CI gate passes (ci-gate on the head), as does `tests/test-older-cli.sh` (470 passed). Checks bound to the tick were replaced by checks of the same guarantee: `test-uplink.sh`'s hung fetch now proves a local delivery goes on while the fetch hangs, and `test-sync.sh`, `test-join.sh` and `test-uplink.sh` set a short `SMINOS_SWEEP_EVERY` where a T1 input moves. The `sminos-idle` gate judges the uplink, which M3 leaves on today's path; with the withdrawal check it measures at main's level (32.3k Python calls a second against main's 32.0k and the gate's 33.6k).

**The fleet bench** (`bench_fleet.py --scenarios deliver`, M3's scenario: a helper appends addressed `say`s through `_append`, so `daemon run` is the only deliverer; macOS, 60 s windows, 1,000 projects unless noted; the head's figures are `~/.local/share/sminos-uplink-events/m3/g0c31-*`, the tick's `g8bd6-*-tick`). The windows ran at load 10–35 on the owner's working machine; CPU-seconds hold under load, wall-time tails do not.

| | projection loop | tick loop (today's) |
|---|---|---|
| CPU per delivered change, short log | 16.1 ms (live 3), 22.6 ms (live 30), 18.9 ms (100 projects) | 14.2 ms |
| CPU per delivered change, 100,000-event log | 15.4 ms (live 3), 23.4 ms (live 30), 22.4 ms (100 projects) | 100.7 ms |
| local latency p50 / p95 | 14.9–15.6 / 21.8–23.9 ms (live 3); 22.6–25.7 / 73–95 ms (live 30, windows at load 26–32) | 2.5–2.8 s / 4.5–4.9 s |
| quiet `daemon run` CPU per 60 s, one coverage pass and its rolling reconciliation included | 0.28–0.48 s (0.5–0.8% of a core); 0.11–0.13 s at 100 projects | 12.9–14.7 s |
| quiet loop turns per 60 s | 9, 7 of them the rolled full turns | every project every 5 s |
| first local delivery, restart in place | 4.8–5.3 s | 3.3 s |
| first local delivery, cold start (a fresh home) | 5.2 s (live 30); 8.5 s (live 3, every start phase doubled under load; 4.5 s on the commit before) | 1.65 s |

- **Item 3, the daemon's share:** as the hot log grows from about 300 events to 100,000, cost per delivered change moves 0.96× (live 3), 1.04× (live 30) and 1.19× (100 projects), where today's grows 7×: per-change cost is not O(history). As live sessions grow 3 to 30 it rose 1.40× (short log) and 1.52× (long log), with the live-30 windows at about twice the load (26–32 against 10–14); that comparison is inconclusive on this machine, and the 3-to-30 and 30-to-300 confirmations are M7's controlled runs on the VM.
- **Item 2, the daemon's share:** quiet `daemon run` fell from 23.6% of a core (M0, 30 sessions) to 0.5–0.8%, its coverage pass and rolling reconciliation included. In a test fleet of 300 projects with 30 live sessions a pass costs about 68 ms, of which the rolling reconciliation is about 10 ms (3.5 ms a full turn) and `refresh_known`'s re-resolution most of the rest.
- **E3 for a busy/idle flip:** **met at M3.** A flip makes no full turn and no whole-log read, and the word it publishes gives no turn. Per flip, at 1,000 projects, every live session flipped in rotation, its project's log grown by 1k and by 10k events: 9.5 and 11.2 ms at live 30 (1.18× for the 10× log), 0.3–2.4 ms at live 3; before, 37 ms at live 30 (35829f4d3's profile, logs unchanged) and 18.6 ms at live 3 (03f4811ca, 10k). Before, a flip was about one full reconciliation with a whole-log read; now about 1.5 STATE turns scoped to its session and no delivery pass, and the window's full turns (+8) are the rolling reconciliation's own rate when nothing flips. What a flip still costs (live 30, 10k log, profiled): the scoped turns, 0.6 of 1.07 CPU-s for 60 flips (`publish_state` keeping the daemon record, `rows_of`), and the waiter's routing of the facts. The live-30 figures were taken on the MacBook at load up to 30; M7 confirms them on the VM.
- **The start**, 1,000 projects: projection ready at about 0.25–0.55 s, the member layer's baseline drain done at 3.3–3.9 s (6.0 s in the loaded cold run), the first slice at 4.4–4.7 s, the whole backlog at 6.0–6.8 s after a restart (16–17 s before the review rounds) and 24–25 s cold. A restart's first delivery comes 1.5–2 s after the tick's, most of it the drain; E1's saved cache, never as truth, is M7's option.

Facts learned that later milestones build on:
- **T1 latency is the pass.** A `.smns` edit, a remote change, a relocation, and the title of an idle member are seen within `SWEEP_EVERY` (60 s), as E6 states, instead of today's 5 s. A say made in a checkout that just left the hub is withheld at once by the upload boundary, not at the pass.
- **A missed retry is a bounded delay, by structure.** Three review rounds found the same class again and again: the tick retried everything every 5 s implicitly, and each place the loop arms a retry by hand is one a change can forget. Dirty-until-clean and the rolling reconciliation make such a miss a delay of at most `RESOLVE_WHOLE` passes, not a loss; M4 builds on the same rule.
- **A mirror costs one quiet `git fetch` every 20 s.** The bench has no mirrored projects; M7 measures the cost with some.
- **Who delivers at a start.** On a cut-over machine today's uplink also delivers; at a start either may deliver first, and a delivery lock serialises them. M4's switch makes the daemon the only local deliverer.
- **Per change, what remains** is the push itself (`holder_push`, about half) and the thread lookups around it: flat in history, linear in seats. M7 measures them at 300.
- **`holder_push` reads the recipient's own writer whole** on each push (`_own_events`, older than M3). The bench's long log is another machine's writer, so item 3 has not measured that history; M7's bench grows it (logged in issue #89).
- **Review (high), three rounds and a convergence pass.** Round 1: 26 findings, all fixed in M3 but `_own_events` (M7); the busy/idle flip cost was first deferred, then fixed here when its profile showed 37 ms a flip. Round 2: 24, 22 fixed; two recorded (a stop or exec proceeds after `QUIESCE_WAIT` even with a git child or a handoff in flight, a redelivery and not a loss; a separate executor for git, so channels and replies progress while a fetch blocks). Round 3 (the lens: anything that can stay undone with no deadline and no backstop): 17, all fixed, with dirty-until-clean and the rolling reconciliation as the structural answer. The convergence review of round 3's commit: 6, 5 fixed; one recorded (a paced channel writer's deadline can slip one interval when another writer on its thread fails, bounded by the pass). The convergence review of those fixes: 4, 3 fixed (a failed admission's retry re-resolves before it writes, a dropped resolution rebuilds the seat index, a satisfied admission's debt is cleared); one recorded: a withdrawal made in the registration alone, with the checkout's `.smns` unchanged, is registered again by the next full turn, as the tick did every 5 s (the checkout is the owner's declaration; issue #89). Under load, test-sync also showed a title published twice: a full turn drew its view before the member layer had read back a title the pass had just appended (the tick read the log whole each time); a turn that publishes now reads its own appends back before the next draw. A final review of those last fixes found two more in a failed admission's retry (the checkout's other sessions kept a stale resolution; a retry failing again kept no backoff), both fixed.

### M4 — the uplink on the projection's baseline and deltas (switched)

What landed. The uplink no longer polls and no longer reconciles. `SMINOS_UPLINK_LOOP=poll` (or `SMINOS_DAEMON_LOOP=tick`, which implies it) keeps the polling uplink as the rollback; `service_env` carries both variables, and M7 retires them.
- **The feed** (`sminos_feed.py`, its module docstring is the design as built; E8's row has the shape): `daemon run` serves `daemon/feed.sock`, owner-only, refusing another uid and another protocol; the uplink takes a baseline cut at a generation and gap-free deltas (`live`, `rows`, `touch`, `synced`), and a gap, an epoch change or a fallen-behind subscriber is a new baseline. With no provider answering at its start the uplink runs a read-only projection of its own (`Local`, the same code), which never reconciles either; `sminos.RECONCILES` counts reconciling reads, and `daemon/uplink-status.json` says it is 0 in both modes, with the feed's counters, the upload window and the figures below.
- **Work from facts** (`Link.react`, `Link.touched`): a log touch is that project's upload and words passes, a host or outcomes touch its upload pass, a record or thread the members and a words ask, a registration or the org a scan, the policy the machine presence and a `policy-set`; a frame naming a project wants that project's passes. Every scope stays owed until a run reports it clean (E5's dirty-until-clean, `defer`/`rerun`), and a rolling backstop every `min(SWEEP_EVERY, LEAVE_STEP_MAX)` runs every pass over the feed's rows and the files, never `view_of`.
- **The words and reach passes read the member layer's addressed index** (`words_log`, `ProjectedLog`, `DeliveryLog`), never the whole log (E3 for the uplink).
- **Who delivers.** In provider mode `daemon run` is the only local deliverer; the uplink carries out only an endpoint verdict's words and reach. Standalone, the uplink delivers each import once from its own projection's rows, after reading the import's files (`Logs.sync`: the waiter's note may lag), and owns no retries: in production the uplink is `daemon run`'s child, and that daemon, on either loop, delivers what stays owed from the import's log poke, with its own pacing. (Two review rounds added a standalone retry machinery, a backlog pass, per-head pacing and bound locks; each round found more in it, and it was removed for this rule.)
- **The nudge.** A nudge naming a project is that project's passes. A bare one fans out to every project only when no specific fact (a feed touch, a named poke) comes within `NUDGE_QUIET` (0.5 s) either side, coalesced to one a `FANOUT_EVERY` (1 s), counted (`figures`: `nudges`, `nudges, a project`, `fan-outs`). Run over the uplink's suites with the fan-out switched off, no verb of this version needed it: each of the about 35 `nudge_daemon()` callers follows a write the projection already sees as a fact. What still needs it is an unannounced write beside a bare nudge (an older copy's shape; test_reach_gate's in-place record rewrite).
- **New poke kinds**, `outcomes` (an append to `outcomes.jsonl`) and `delivered` (a delivery record moved, which wakes the words pass: the projection never watches those files).
- **Negative evidence is bound to its read.** A sync's answer that a sender has no member here holds only for the sessions it was asked for and while their writer files' stat keys are those taken at the ask; a sync is answered only after a whole, strictly resolved read (E5: unread is never absence).
- **Kept periodic:** the bridge mode probe every `BRIDGE_RECHECK` (2 s) per bridged session (P5 O9, `Bridges.due`), the one wake a quiet uplink with live bridged sessions keeps; M5's pushed status line removes it.
- **The upload window** is exposed (`window` in the status file: deferrals, waiting, since, last deferred and drained), and `bench_fleet.py`'s saturation scenario reads it.
- **The gate** (`sminos-idle`, item 12, replaced): on the projection, `bench_scale.py --idle-gate` judges the quiet uplink's Python-function calls under 8,000 a second (the polling uplink's were 33.6k, so a 0.25 s loop brought back fails), `daemon run` and the uplink each under 4% of a core in the quiet window, 20 synthetic own events at the stand-in with p95 under 50 ms and each under 0.5 s, no reconciliation in the uplink, and no failure in `daemon.log`. Its first CI run caught a real reconciliation on the fed path (238 in a window: a project with no joins here and the former-name rejoin), fixed in the review.

What it proved, on the switched path (`sminos/tests/test_uplink_events.py` against a real `daemon run` and endpoint stand-in, `test_feed.py`; macOS 27.2, and CI's Ubuntu runners, which run every sminos suite and so are M4's Linux run, inotify and pidfd included):
- **Item 4's endpoint legs** (n = 20 each; the MacBook's 1-minute load was 165–170 for the run below, 30–80 for the earlier one):

| leg | M4 p50 / p95 / max, load 165–170 | M4 p50 / max, load 30–80 (n = 10) | M0 p50 |
|---|---|---|---|
| own event → endpoint | 14.8 / 56.8 / 110.9 ms | 3.1 / 3.7 ms | 418 ms |
| engine record → presence | 16.4 / 39.2 / 42.4 ms | 3.0 / 3.7 ms | 2,661 ms |
| transcript append → desk subscription | 12.0 / 81.0 / 85.2 ms | 2.8 / 3.0 ms | 2,495 ms |
| prompt (bridge) → frame | 7.0 / 15.5 / 46.2 ms | 3.2 / 3.4 ms | 6 ms |
| inbound import → inbox | 106 / 192 / 277 ms | 10.4 / 214.6 ms | 237 ms |
| an older copy's nudge-only say → endpoint (n = 5) | 24.0 / 53.9 / 53.9 ms | 3.7 / 6.3 ms | not measured |

  On CI's runner the gate's own-event leg (n = 20) was p50 5.5–6.9 ms, p95 6.0–9.4 ms. The p95 budget of 50 ms is met at ordinary load and missed only in the run at load 170 (the owner's builds), where the inbound leg's p95 is the import, the daemon's delivery and the inbox push queued behind 17 cores of other work; M7's VM confirms the tails under the active scenario's contention.
- **Item 5's rebaseline:** a feed gap while a member departs and an upload waits: the uplink takes a new baseline on the same RL10 connection, withdraws the departed member (`gone`) and sends the upload. No reconciliation across a backstop and a rebaseline (`reconciles` 0).
- **Item 9's upload window:** the window filled, `daemon run` SIGKILLed, and the replacement's uplink uploaded everything owed from the files.
- **Items 2–3, the uplink's share, component evidence only.** Quiet: the uplink and `daemon run` 0.9–1.3% of a core each on CI's gate shape (M0's quiet uplink 14.6% at 30 sessions), 3,586 Python-function calls a second against the polling uplink's 33.6k, and 3 reacts in 3 quiet seconds in the test (a 0.25 s poll is 12). Active: on a log 3,000 events long, ten inbound words-gated events left the words index's whole-log reads unchanged (`logs.whole` in the status file; test e2), so the words and reach passes do not grow with history. **Not proven:** item 3's uplink run (`bench_fleet.py --scenarios upload`, remote `say`s, cost per change flat within 1.5× from 100 to 1,000 projects, with the fan-outs it took) needs the MacBook's load under 15, which it was not for the whole milestone (50–190 from the owner's builds); it moves to M7.
- **Item 6:** an older copy's nudge-only send reaches the endpoint through `daemon run`'s writer pass in milliseconds (above). **M1's carried decision:** nothing sooner than the coverage pass is needed for an older copy's appends to cold writers, since an older copy nudges on every send and the writer pass finds the append; only a raw append with no nudge waits for the pass (E6).
- **Every existing behavioral guarantee** (item 5): every `SMINOS_PART` passes on CI, as do `tests/test-older-cli.sh` (470 passed), the mod suite, and `rl10_conformance`. Fixtures that ran a standalone `daemon uplink` and relied on its reconciliation now run under `daemon run` or reconcile first, as a one-shot tick before a standalone uplink would. The rollback path passes the uplink suites (`SMINOS_UPLINK_LOOP=poll`: test_session_plane's and test_policy_requests' UplinkOnRl10).

Facts learned that later milestones build on:
- **Acting once on a fact must read the files the act depends on, not the waiter's notes.** A standalone delivery that drew from the index lost the race with the waiter under load and nothing ran it again before the backstop; the same shape was in the sync answer (answered after an incomplete read). `Logs.sync` is the fresh read, and a sync is answered only after a whole read and its rows.
- **What the tick did implicitly every 0.25 s is a reason to run again that each path now names.** The high review found fourteen places that relied on it (a channel request's retry, a kept word's end, an RPC deadline on another clock, a departed channel's write, work asked during a react, an audience word, a machine change behind a full lane); each is a deadline or a fact now, and the backstop bounds a miss.
- **A bare nudge is redundant in this version.** M6's thin CLI can stop sending it once the older copies it serves are gone; until then the fan-out is the older copies' path.
- **`HubLog.uploads` re-reads a hot writer whole on each upload pass** (`read_events`, then a filter on `seq > sent`), as the polling uplink did every tick: older than M4 (`edfa3c7b6`). Item 3's outbound share grows with that writer's history; M7's bench measures it and keys the read by offset where it is not flat.
- **Review (high).** Round 1: 18 findings, 17 fixed (the gate's among them: it now judges p95 and both processes' CPU); one recorded: a subscription or RPC for a row the feed lacks waits for its sync on the RL10 dispatch thread, up to 5 s while the provider is away or slow, delaying unrelated frames (the polling uplink reconciled on the same thread). Round 2, on round 1's fixes: 10, all fixed; four were spins or stalls the fixes had made (an owed scope no pass cleared, a sync no step would answer, an expired ask behind a full lane, a standalone delivery waiting on a recipient's lock), so an owed scope that is rerun and never cleared now backs off instead of staying due. Round 3, on round 2's: 9; the standalone retry machinery was removed (above), and the other four fixed (negative evidence keyed at the ask, checkout debt retired only by a fresh read, strict resolution of cached projects, a backoff that advanced twice a pass). Round 4: 5; two were changes made to lower the quiet react rate that did not lower it and had faults of their own, both reverted; two are recorded as the polling uplink's shape kept (a standalone import's delivery tries every owed head of its project, unpaced, with blocking recipient locks on the dispatch thread, as `HubLog.deliver` did on every import), and a fifth went with the reverts.
- **The quiet uplink reacts about 7 times a second on the gate's shape** (15 live sessions, 12 bridges), each react cheap: its Python calls (3.4–3.7k a second) and CPU (1.0–1.3% of a core) stayed flat across the review rounds while the count rose from 0.8, because the reacts that took many facts at once used to be slow (a reconciliation in each) and now come one per fact. About a fifth are bridge probes falling due out of step, the rest feed rows deltas, channel request retry deadlines and single-file touches; the figure is noisy on CI (0.8 to 7.1 on the same code). M5's pushed bridge status removes the probes; the rest is M7's to measure at 300.

### M5 — bridges and the Task Board (switched)

What landed. Each new path has a lever back to the old one:
- `SMINOS_BRIDGE_PUSH=0` (the uplink probes every bridge, as in M4);
- `SMINOS_TASKS_STATUS=0` (no producer, so every mod runs `task status`); `service_env` carries both;
- `SMINOS_TASKS_FILES=0` (the mod ignores the files);
- `SMINOS_BRIDGE_WATCH=0` (the child polls its record while a dialog is drawn), both in a session's environment.

What was built:
- **The bridge child waits** (`sminos_bridge.Idle`). Its main thread is one kernel queue (`sminos_waiter`) holding:
  - the listening socket;
  - the parent's exit (an exit watch; a 1 s look only where none can be had);
  - the socket path's lease, looked at once at the start and then every 60 s, because a newer child says so at once (`POST /superseded`);
  - a dialog's window and observation, and nothing else.
  
  The watchdog thread, the server's poll loop, the export queue's and the streams' timed waits are gone. They now block on their own queues with a sentinel at close. A stream with nothing to say looks once a minute whether its subscriber is still there (a lease, so a subscriber that left a silent stream does not hold its thread). At idle the waiter holds no inotify instance: `lazy_inotify`, taken only while a dialog is drawn and closed when its last watch goes.
- **The terminal observation is bound to its dialog** (E4):
  - A read takes a generation (`obs_gen`) before it reads the engine's record, and it applies only to dialogs drawn before that generation (`drawn`). A read begun before a dialog opened never touches it.
  - `waiting`, once seen during a dialog, is kept across torn reads and another session's record. A later non-waiting state closes the dialog.
  - While a dialog is drawn, the child watches its own record (`watch_own_file`) and reads it at once when the dialog opens or its window starts. With no watch, it reads every 0.25 s, only while drawn. `decide` binds the same way.
- **The status line is pushed** (E8's row has the shape). The uplink's `StatusStreams` follows every bridged session's `GET /events?only=status` on one thread. `Bridges.due` skips a followed session unless a pending reload names it (`Rpcs.evidence`). A silent stream (an older bridge), an expired one or an ended one falls back to the M4 probe. A line, an end or a probe from a subscription the session's socket replaced is not believed. `daemon/uplink-status.json` carries the counts (`bridges`: probes, subscriptions, pushed, stream ends, silent).
- **The Task Board's status** (`sminos_task_status.Producer`, on `sminos_loop`): the per-session files and the mark of E8's row. The producer works from facts and deadlines (its docstring's list):
  - the store, through its watched directory and the new `tasks` poke;
  - the boards' registrations;
  - a board's pid exit, through `Projection.watch_pids`, so a surface pid's end is a fact;
  - the earliest heartbeat going stale;
  - midnight;
  - thread records;
  - the live set, looked at only for the sessions a batch's facts name (an engine record's busy/idle flip costs a lookup of that session).
  
  Nothing is triggered per session by MAWS's 10 s registration rewrite: a rewrite reads the board again and recomputes answers only when the board's address moved. Recovery is dirty-until-clean (a failed pass makes the next one whole, held to its retry pace, and leaves the mark unstamped), plus a rolling whole pass every 300 s. The board's address is kept for both kinds of asker: `status` holds a local session's, and `remoteBoard` holds the one for a session over SSH, whose mod takes it. The mark is stamped every 20 s while clean, apart from any computation. `tasks.tsx` stats the mark and the session's file every 5 s and reads each only when its stat moved. It trusts the file under E8's three conditions (a fresh pass means at most 60 s old). Otherwise it runs `task status` as before, forcing one read when the files stop being trusted.

What it proved, against M0 (macOS, under a 1-minute load of 140 to 850; CPU-seconds and switches held under load in M0, wall-clock latencies do not):
- **A quiet bridge child.** M0 measured about 12.7 wakeups a second and 0.07–0.09% of a core, with no mod heartbeat in the bench. M5 measures 0.85 context switches a second with no heartbeat (`~/.local/share/sminos-uplink-events/m5/measure_bridge.{py,txt}`: one child with a status subscriber, 60 s). Of those, the 0.52 a second macOS counts as timer wakeups match the lane relay's 2 s retry. That retry is older than M5, runs in the first minute of a session whose sminos record does not yet hold its lane, and stops once it does.
  - With the real mod's heartbeat every 5 s, the child takes 5.0 switches a second. Each heartbeat costs about 0.6 ms of the child's CPU and 9 switches, so heartbeats are about 0.012% of a core per session: around 3.6% of a core at 300 sessions, the largest per-session residual left.
  - `test_bridge_events.IdleTest` holds a quiet child to at most 4 switches in 3 s, and to no inotify instance on Linux.
- **The Task Board mod.** M0: 0.25% of a core per session, three process launches per session per minute (1.5 a second at 30 sessions). M5 makes no launch while the files are trusted. A quiet hour reads the mark 180 times (its 20 s stamp) and the session's file never (`tasks.test.ts`).
  - The producer's quiet pass (nothing written; `~/.local/share/sminos-uplink-events/m5/measure_tasks.{py,txt}`) costs 0.7 / 1.7 / 5.6 ms at 300 sessions with 0 / 10 / 50 open tasks, and 2.4 / 5.4 / 20 ms at 1,000.
  - A pass that rewrites every file (a store change, which E8 makes rewrite every answer through `seq`, or a producer start) costs 84–103 ms at 300 sessions and about 300 ms at 1,000. Store changes are the Task Board's own writes, rare next to session churn.
  - At 300 sessions the producer's quiet cost is therefore a 20 s mark stamp plus the rolling whole pass of under 6 ms every 300 s, against M0's 99% of a core extrapolated for the mods.
- **The uplink's bridge probes**: M4's one probe per bridged session every 2 s becomes none for an M5 bridge. In `test_l`, the probe count does not move over three `BRIDGE_RECHECK`s, and a permission-mode switch reaches presence in under 1.5 s. The scripted (older) bridge is found silent and stays probed.
- **Item 10**, on the switched paths:
  - `test_a_racing_remote_decision_and_the_terminal_never_both_win` (12 trials, one winner each);
  - `test_a_read_begun_before_a_dialog_was_drawn_never_applies_to_it`, `test_decide_reads_bound_the_same_way`;
  - the Task Board line through a quiet hour, a same-pid restart in place (`test_task_status` E: a new epoch with the same pid; the mod refuses the other epoch's file), and a stalled producer while a task changes (SIGSTOP; the mod falls back with one forced read and returns);
  - a newer or older mark's protocol makes the mod fall back;
  - one notification for a new blocking task whichever source told it.
  
  The producer follows a board's pid exit in under 3 s and a stale heartbeat within its deadline (`test_task_status` B).

**A stated limit (agreed with the design session).** One engine record serves all of a session's dialogs. With two dialogs drawn at once, a terminal flip of waiting, then busy, then waiting closes both. Closing withdraws the remote offer only: no command or decision reaches the mod, and the request stays pending for the terminal (`test_two_dialogs_a_flip_between_them_withdraws_only_the_offer`).

**Item 2's per-session residual, on the bench** (`bench_fleet.py --live 3 --scenarios quiet`, 60 s window, macOS, both copies run one after the other in a quiet window at a 1-minute load of 4.7 to 6.8; `~/.local/share/sminos-uplink-events/m5/bench-{m5,base}-3.{out,json}`). `tests/fleet_session.py` now reads the producer's files as tasks.tsx does and posts the bridge mod's heartbeat every 5 s, so both copies carry both.

| per session, quiet | origin/main (M4) | M5 |
|---|---|---|
| bridge CPU | 0.071% | 0.010% |
| bridge context switches | 18.1/s | 2.2/s |
| bridge RSS, threads | 54.3 MB, 5 | 34.5 MB, 4 |
| mod CPU (the `task status` it starts) | 0.194% | 0.000% |
| mod launches | 0.050/s | 0 |

For the whole machine at live 3, sminos fell from 2.86% to 1.74% of a core and from 96.8 to 27.5 context switches a second (daemon run 1.44% to 1.27%, the uplink 0.63% to 0.44% with 27.0 to 11.2 switches a second, its bridge probes gone). The residual per session is now the bridge child at about 0.010% of a core, most of it the mod's heartbeat, and the mod's in-process stats (not measurable on the bench: the stand-in runs outside the engine).

**Review.** `doperpowers:review-code` at high, six rounds until one found nothing. The first round's nine findings shaped what is described above: the Linux waiter's drain once a lazy instance closed, a status subscription believed only while it is the session's current one, the address for a session over SSH, a failed run made whole and held to its pace, a mark stamped by the busy batch's work, presence looked at per session, a subscriber's lease, the race test. The later rounds narrowed one thing: which probe's end answers for a session whose socket was replaced. The answer is the probe in flight, named by its socket's inode and number. CI's first run caught three more: `find_library` running `ldconfig` at import, the uplink tests' stubs, and the idle gate's fake bridges answering the status path with no stream, which had the uplink resubscribing in a loop. Later runs caught a daemon recreating a removed home through the producer's `makedirs` (it now makes only its own directory), the manager loading the waiter's platform half under a faked macOS (the child alone imports the waiter now), and a local `import ctypes.util` shadowing `ctypes` on Linux.

Not proven here:
- The per-session residual at 30 and 300, and on Linux (M7). Linux ran on CI's Ubuntu runners only, and Python 3.10 nowhere.

### M6 — the thin CLI (served)

What landed. `say`, `who`, `list` and the hooks' `record` go first to an executor `daemon run` keeps (`sminos_executor.py`): a child that imported sminos once and forks one process per call, which runs today's `sminos.main` in the caller's context (its descriptors 0–2 passed over the socket, its directory, environment, `sys.argv`, `sys.executable`, and its pid from the socket's peer credentials). The client (`sminos_thin.py`, imported by `sminos_cli.py`) imports nothing of `sminos.py`. A served say asks `daemon run`'s loop for its two O(fleet) reads: the tag's resolution, over the member layer's rows fresh against every write before the ask (a waiter barrier, then the candidate projects' writers re-read by stat key, and the name index's seats checked by the loop's own signature), and the recipient's delivery pass, run by the loop's workers as the sender's own (`due`, unpaced), answered by the pass that settled the event or by one made after the ask, within 10 s. Anything short of one member or one answer is today's code in the child. E8's thin-client row has the shape; E7 states the one intended difference (no reconciliation of a served call's own, within `ABSENT_GRACE`), agreed with the design session.

What it proved (macOS, `test_thin.py`, 31 cases; Linux on CI's Ubuntu runners):
- **Item 4's `say` leg**, through `bin/sminos` as a session runs it, from the process's start to the recipient's inbox: served p50 70 ms, p95 83 ms (20 calls), against today's path in the same home p50 123 ms, at a 1-minute load of 11. Inside the forked child the verb takes 15–18 ms (resolution about 1.3 ms, delivery 4–5 ms); the rest is the launcher, Python's start and the client. M0's figure for a peer say was p50 4.3 s and p95 6.1 s at 30 live sessions (v1, under load); the fleet bench's leg is M7's.
- **Item 7**: with no daemon, with the lever pulled in the daemon's environment, with another interpreter setting, and with other code, the CLI runs today's path, whole, with today's output; a byte-identical copy of the scripts elsewhere is served. A session's and a person's say, `who` and `list` (seven forms, with and without a session) give today's output; each say appends today's event. Eight interleaved callers each append once and are delivered once. The /clear pair (test_tasks' own cases) and a spawned child's launch claim (test_threads' own cases), through the served `record` under a non-default config directory, keep their order and record the caller's directory. A member by its host's mark (`SMNS_MEMBER`, the engine's parent) records and says as today. **Freshness:** an older copy's rename of a third session to `beta`, appended to its cold writer with no poke, makes the next served `say @beta` refuse as today's does (exit 4, nothing appended); with the barrier's `fresh=True` removed it sends uniquely (checked on macOS). A seat checkout's `.smns` edit is in the next ask's name index. **Acceptance:** the child killed after `go` is an unknown outcome (exit 4), never sent again; a caller killed after `go` ends its child before it acts further. A stalled inbox answers with today's pending line within today's bound.
- **The executor's idle cost** (test home): no CPU while idle (0.27 CPU-s at its start, unchanged after 20 s), one re-warm after a burst of calls (0.6 ms), RSS about 100 MB beside `daemon run`'s 115 MB.

**Review.** `doperpowers:review-code` at high, seven rounds, the last finding nothing. The first's findings shaped the loop's side: answers written by each child's own writer thread (never from the loop, never a timeout on the reader's socket) carrying no message body; an ask answered only by a pass made after it, numbered when it takes its snapshot of the log; a hold or a failed push answering only from the sender's own pass; the name index's seats checked by signature and a move given to the loop (`drop_resolutions`); a sender in a channel sent to today's code with no roster swept on the loop; the caller's descriptors read before its socket takes a number; a peer whose uid cannot be read refused. One finding was dismissed: a candidate log the daemon cannot read goes to today's code in the child, whose reader skips it exactly as today's CLI does. CI's test-sync caught one more, reviewed in the last two rounds: an operator's words on a cut-over machine, gated by daemon run's pass for the call and settled on the endpoint's verdict before the child looked, were told as settled by another delivery. A pass that gated an event now answers its sender's ask, and deliver_say says the words line for this very event gated before it looks at the settlement (for today's path too, where the same race is narrower). The tests caught a child's watch that killed `os.getpid()` after `_context` had made it the caller's pid; the rule (a pid meaning the running process takes the child's own) is in `_context`'s docstring, and a static guard lists where code signals, waits on or inspects its own pid.

Not proven here:
- Item 4's `say` leg under active contention, on the fleet bench and on Linux (M7). The test-home figures are 20 sequential calls between two sessions; the suite asserts only that the served median beats today's. The 1-minute load dipped to 11 while those ran and otherwise stayed between 20 and 130 through M6's last hours; when it next fell under 13 (05:00 PST), swap was 14% free and `bench_fleet.py --live 3` refused to start under its 15% floor (the Acceptance preamble's rule).
- The executor's cost at 1,000 projects and the name index's with the fleet's seats (M7).

### M7 — the reads that grow with history or fleet (component proofs)

What landed (sminos 1.102.0). Each fix keeps today's answer: it is checked by an equivalence test against the old read, or by the existing suite's cases for its path. Each fix on the delivery or upload path has a lever back to the old read, carried by `service_env`, until M8's soak. Figures are CPU time from component harnesses over synthetic homes, at a 1-minute load of 40–260; wall time is not quoted. The scripts and their raw output are in `~/.local/share/sminos-uplink-events/m7/` on the MacBook.

| item | before, 1× → 10× (→ 100×) | after | flat? |
|---|---|---|---|
| rolling full turn, local member current (1k → 10k → 100k-event log; quiet / after another writer's append) | 7.6 → 10.3 → 24.6 ms / 7.7 → 16.3 → 94.9 ms; 1 whole read a turn | 7.2 → 7.8 → 5.6 ms / 7.3 → 7.2 → 5.7 ms; 0 whole reads | yes (1.0×) |
| a push's own-membership read (1k → 10k → 100k events in the recipient's writer) | 2.45 → 20.9 → 220 ms; the file whole | 0.11 → 0.14 → 0.18 ms; about 1 KB | yes (bytes 1.00×) |
| an upload draw (1k → 10k → 100k events of the hot writer's history) | 2.35 → 19.0 → 207 ms; the file whole | 0.27 → 0.28 → 0.27 ms; about 1 KB | yes |
| an echo's `present` look (same) | 2.2 → 20.5 → 195 ms | 0.23 → 0.24 → 0.23 ms | yes |
| a quiet coverage pass's `refresh_known` and resolutions (100 → 1,000 projects) | 7.8–8.6 → 78–84 ms; no root re-resolved | 4.7–6.0 → 50–55 ms | per project yes (it was already) |
| the waiter's quiet coverage pass (100 → 1,000 projects) | 8.6–9.2 → 85–91 ms | 2.7–3.4 → 37–40 ms | no: one stat per known directory and file, inherent |
| the start, begin → the first delivery pass, recipient a member (100 → 1,000 projects) | 0.104 → 0.989 s | 0.003 → 0.003 s | yes |
| the same, a cold home (recipient joined by the start's turn) | 0.21 → 1.52 s | 0.019 → 0.100 s | no: the join's look before the baseline (below) |
| a join's look where it came from (`moved_here`, warm, 100 → 1,000 projects) | 1.39 → 14.2 ms | 0.064 → 0.052 ms | yes |
| the executor's re-warm (100 → 1,000 projects; 10 / 300 seats; measured before it also warmed migrate's reads, which add one listing and one stat a seat record) | 5.9 → 59.0 ms / 20.7 → 112 ms | 2.2 → 19.9 ms / 15.8 → 31.8 ms | per project only: about 20 µs a registration revalidated |
| a qualified ask's names and tiers (10 seats; 100 → 1,000 projects) | 0.96 → 1.43 ms | 0.89 → 0.97 ms | yes |
| `migrate()` before a verb, a served one too (30 → 300 seats) | 2.05 → 12.8 ms; every seat record parsed | 0.94 → 3.52 ms; one stat each | per seat only: a stat a record |

- **Item 1: the rolling full turn.** The whole read came from `_lineage_index(view.events)`: on a projected log, even its `len()` read the log whole.
  - The member layer now keeps each project's lineage index per generation (`Logs.lineage`, `ProjectedLog.lineage`). `conts` comes from each session's accepted `continued` retirements, kept with their (rank, writer, seq), so the latest in the whole log's merge order wins, as `_lineage_scan` decides. `published` is each row's `owned`.
  - The member fuzz checks `lineage == _lineage_scan` of the merged log after every change.
  - A hub project's look for writers under a former name reads the log only when such a writer has a late event not yet said (`Logs.writer_latest`, from the cursors).
  - Whole reads remain only where an action is taken (an unstamped adoption, an end, a join on sight, a former-name rejoin, an owed restatement, a publication not current), and in one case that takes none: a hub project with a writer under a former name whose late events all came from the hub (they carry `mac`), which no warning ever says, is read whole at each of its full turns.
- **Item 2: a push's own-membership read.** `sminos.own_membership` serves seven delivery-path sites (`holder_push`, `push_event`, `held_owed`, `wake_member`).
  - It is still a read of the files at the effect boundary (N1), made incremental: a cache per writer file keyed by its stat key, birth time, first bytes and the last line read, which reads only appended bytes. Any other change reads the file whole.
  - It keeps each file's membership events from its last `joined` on, with their rank. The rank merge equals `heapq.merge` by ts, a clock gone back included; a 2,000-case check proves it.
  - Lever: `SMINOS_OWN_READ=whole`.
- **Item 3: the upload read and the echo look.** A writer is read from the latest checkpoint before which every seq is at or below what was sent (`indexed_read`, `UploadIndex`). That is exact by construction, for any `sent`, a resend's included.
  - The echo's `present` look takes the same index. The hub sends a machine nothing of its own in steady state (MAWS's `fanOut` excludes the sender), so `present` is an edge case anyway.
  - Lever: `SMINOS_UPLOAD_READ=whole`. The uploads-level test draws identical frames with and without it.
- **Item 4: `refresh_known` (a correction of M3's figure).** A quiet pass already re-resolved no root: kept resolutions drop only when their `resolution_sig` moves, and registrations are read by stat key. M3's "about 56 ms at 300 projects, mostly re-resolution" was the signatures.
  - M7 cut the per-project cost: the protected folders are kept per HOME, and the org and identity files are stat'd once a pass. The RESOLVE_WHOLE pass resolves every root by design: 218 ms at 1,000 projects, once every 10 passes.
- **Item 5: the waiter's coverage pass.**
  - A directory is listed again only when its own key (device, inode, mtime, ctime, link count, size) moved since a listing it can trust: one begun at least `RACY_S` after the directory's mtime, that tracked every entry its rule covers.
  - Every directory is still listed at least every 10 passes, in a fixed slot.
  - Every known file is still stat'd every pass, on both platforms: on macOS that stat is what finds an older copy's append to a cold writer (E6).
  - What is left is one stat per known directory and file, about 6 µs each (6,503 at 1,000 projects). That cost is inherent, and acceptance item 2 reports it on its own.
  - Lever: `SMINOS_SWEEP_RELIST=1`.
- **Item 6: the start.** A narrower first slice, not a saved cache (agreed with the design session).
  - `Loop.start_ahead` reads the local evidence first (seats, live records), reads only the projects it names (`Logs.read_ahead`), and gives them their log turns and, within `START_SLICE`, the full turns the `start_owed` rule asks for. Then the baseline drain and the rest of the start run as before.
  - Nothing in that window asks the member layer about a project not yet read; `StartFlat` instruments it.
  - A cold home still grows, from a join's look before the baseline (below).
  - Lever: `SMINOS_START_AHEAD=0`. The loop's figures gain `aheadMs` and `ahead`; `drainMs` is the drain alone.
- **A join's look (found while measuring item 6, fixed at the design session's ask).** `moved_here`, run on every join on sight, read the session's own files in every project known here.
  - Under `daemon run` it now reads only the logs the member layer says may hold an event of the session's own (`Loop.session_homes`: drained first, on the loop's thread alone): every log with a writer file of the session's own (read from its name) or a row of it, and every project whose read failed; no answer before the baseline. Each is read afresh, so an unannounced append to a known file is seen.
  - The one window left is a writer file of the session's not yet observed at all (a new file whose directory fact has not arrived and whose poke was lost, by any copy): a join in it labels its `by` `""` instead of `move`. E6's pass finds the file, not the label already written.
- **Item 7: the executor and the name index.**
  - A guessed seat's project lookup (`_holding_projects`) listed every project's log directory each cache generation, and `_registered_at` globbed and parsed every registration. Both are now kept under the stat key of the very file or directory read (taken through its descriptor; a racy listing is not kept; a failed read is kept for no generation).
  - `org_directory` is kept by org.json's key.
  - `Queries._names` signs each distinct directory once an ask, and draws a qualified name's logs from an index of the registrations.
  - A qualified say asks the name index twice; the seats' directories are checked once a call (`Queries.checked`: kept on the call's own connection, only once a check finished whole, never across calls, void when the loop reads its seats again or past `CALL_KEEP`), at the design session's ask: E7's freshness is against every write completed before the call.
  - Levers: `SMINOS_GUESS_SCAN=1`, `SMINOS_ORG_REREAD=1`.
  - What still scales: a re-warm and a served `list` revalidate every registration (about 20 µs a project), and the name index scales with seats (about 15 µs a seat plus about 77 µs per distinct seat directory: the freshness rule).
  - The new kept caches hold 2 MB at 1,000 projects (tracemalloc); the executor's RSS could not be read reliably on the loaded machine.
- **`migrate()`'s input (found by item 7, fixed at the design session's ask).** `main` runs migrate before most verbs, the served path included, and it parsed every seat record each call: about 13 ms of a 20 ms served say child at 300 seats. Its rules are untouched; its reads go through `migrate_record_json`, kept by each file's stat key (a read kept only once the file held still `REGISTRY_RACY_NS`), warmed in the executor, so a forked child stats each record and parses only what moved. `test_migrate_reads.py` checks migrate leaves the same files either way, through rewrites, replacements, removals and a torn record completed. Lever: `SMINOS_MIGRATE_REREAD=1`.
- **Item 8: Python 3.10.** On 3.10.20 (uv), waiter, projection, members and their golden, feed, own-membership, upload read, uplink events, loop, loop refused, bridge events, Task Board status and thin all pass. Three thin cases timed out waiting for their daemon's start during the full run at load 110 and passed alone: noise from the machine's load, not 3.10. Every sminos module and test parses at 3.10's grammar.

What stays scaling, as the design session ruled (2026-12-16): inherent — a registration's stat at an executor's re-warm or a served `list` (about 20 µs a project) and a known file's stat at the waiter's pass (item 5): the price of freshness without trusting notifications (N2, E6), each reported on its own; inherent to E7 for now, M8 to measure — a qualified say's check of each distinct seat directory; M8's — the start's joins before the baseline and the executor's RSS (M8's list has the figures).

What M7 did not prove, and why:
- **Whole-machine figures on a fleet.** These are component proofs; the fleet bench at 30 and 300 and on Linux is M8's.
- **The cold home's first delivery.** It still grows with the fleet (0.1 s at 1,000 projects, one recipient): before the baseline, each join's look reads every project, so a start with several unjoined local sessions pays it per join.
- **The executor's RSS.**
- **Linux.** The Linux run is CI's Ubuntu gates (every `SMINOS_PART`).

**Review** (`doperpowers:review-code` at high, with the lens: a read keyed by cursor, offset or stat that misses a change, and lost or duplicated delivery or upload). Round 1: 7 findings. Four fixed: a join's candidate logs widened to every log with a writer file of the session's own; a name that is not UTF-8 hashed by its bytes; the start's full turn ahead taken once; the former-name test fixture put in force. Three recorded as older than M7 (issue #89): an unreadable own file read as missing on the delivery path, as today's read does; the executor's name index drawn from a partial registration read; a failed writer-head read kept as empty by the upload pass. Round 2: migrate's kept reads decoded bytes (a BOM record) and judged the racy window after the read, and a host's `~` was taken as a stream's: fixed; three spec statements made exact. Reviews of the once-a-call check: a check kept before it finished, checks kept past their seats' generation (memory), and a seat whose comparison failed after its kept project was taken (the loop now takes it again): fixed. Round 3: the migration tests made to exercise kept reads and a read crossing the racy window (each fails on a mutant now), a qualified send's two asks and the start's per-join cost stated.

Facts later milestones build on:
- **Item 4's correction.** The pass's remaining cost per project is the resolution signatures' stats.
- **`migrate()` still stats every seat record each call** (about 12 µs a seat); its parse is kept (above).
- **`_membership_in_effect` grows with projects.** It reads a session's own files in every project, as `moved_here` did. The uplink reaches it through `member_project_now` (`senders_before`, `ask_messages`).
- **The barrier's `coverage()`** is O(watched directories): about 15 ns each, 31 µs at 1,000 projects.
- **Caches that outlive `forget_caches`.** `_LOG_KEPT`, `_HOLDERS`, `_ROOT_OF`, `_ORG_KEPT` and the own-file and upload indexes do; each is validated by stat at every use, and a forked child inherits them.
- **Not seen by these reads, as by the member layer's cursors.** A rewrite in place that kept its stat key, or that grew while keeping both its first bytes and its last line read. sminos writers only append.

Earlier milestones' Outcomes name M7 for work that today's Plan of Work splits between M7 (the reads that grow with history or fleet) and M8 (scale acceptance); each item there keeps its origin.

### M8 — scale acceptance (Linux at full scale; macOS up to 30 sessions)

What landed (sminos 1.103.0 → 1.109.0). Every figure below comes from `bench_fleet.py` on GitHub-hosted runners through `.github/workflows/sminos-bench.yml`, unless it says otherwise. Linux runs were on `ubuntu-latest` (4 vCPU, 16 GB, one VM per run); the macOS pre-runs were on `macos-latest` (3 cores, 7 GB). Windows were 60 s for `a` and 30 s for `b`. The final figures are round 5's, at 70cd4c122; the review waves after it changed no quiet or delivery path's cost. The raw output of rounds 1–5, the MacBook's live-3 runs and the diagnosis scripts are in `~/.local/share/sminos-uplink-events/m8/` on the MacBook. The runs' branches and artifacts are deleted.

**Today's code at 300 (the baseline M0 left to M8: `7e2e9d67a` on Linux).**

| | quiet, % of a core | active, % of a core | say p95 | local p95 | inbound p95 |
|---|---|---|---|---|---|
| today's code, 30 live | 69 | 83 | 25 s | 181 ms | 1.6 s |
| today's code, 300 live | 253 | 191 | 36 s | 430 ms | missed |
| M8, 30 live | 0.90 | 59 | 269 ms | 51 ms | 64 ms |
| M8, 300 live | 2.12 (2.80 in a second run) | 67 | 273 ms | 66 ms | 65 ms |

Today's code launched 15 processes a second at 300 live. M8 launches none while quiet.

**Each item, per platform.** On macOS, "proved" means the macOS runner, the MacBook's live-3 runs, or the suites. macOS has no 300-session run, by the owner's ruling of 2026-12-19 (the Acceptance preamble).

- **Item 1 (the bench, and baselines at 300 and on Linux): proved on Linux.** The 300-session and Linux baselines of today's code are in the table above.
  - On macOS, M0's 30 and 100 stand. There is no macOS 300 baseline: the runner cannot hold 300 (7 GB), and the MacBook is not run at 300 (the owner's ruling).
  - The bench grew these:
    - the recipient's own writer, grown 100k events in `deliver`'s long placement;
    - the `@project/alias` leg (`say-q`, `local-q`);
    - a channel leg (`--channel-legs`: a 10-member channel's upload and its `say --in`);
    - the transcript probe posting the mod's row-seen notice (round 1's 2 s transcript figure was the plane's `UNNAMED_WAIT`, a bench artifact);
    - stand-ins that post as the mod does (`--beat-post`);
    - `--profile` (pstats of `daemon run` and the uplink through a window, figures discarded);
    - `--bridge-profile`;
    - the loop's and the uplink's figures as deltas over each window;
    - the executor as its own role, its child's CPU counted once.
- **Item 2 (quiet): met on Linux under the bar as the owner restated it (2026-12-17; Acceptance, item 2). Under the 1% it replaced, it was not met at 300.** The fixed part, `daemon run` plus the uplink, was 1.20% of a core in round 5's first run and 1.50% in its second, which is at the bar rather than under it. The mean is 1.35%. The spread comes mostly from whether one or two coverage passes fell in the 60 s window, and the amortized pass is one per 60 s, so the mean is the fair figure. The per-session residual is 0.003–0.004% on Linux, against 0.005%.
  - **Whole machine at 300 live, 1,000 projects: 2.12% of a core** (`daemon run` 0.52, uplink 0.68, bridges 0.92). A second run measured 2.80% (0.75 / 0.75 / 1.30), and round 2 measured 2.77%. The spread is about ±0.4, mostly from whether one or two coverage passes fall in the window. The bar is 1%.
  - At 30 live: 0.90% (0.42 / 0.35 / 0.13). With M8's levers off, 300 live was 8.1%.
  - **Hot path: does not grow from 30 to 300.**
    - `daemon run`'s profile over 45 s with no pass in it is about 0.2% of a core at 300.
    - The rest is the pass, once every 60 s: the coverage pass, `refresh_known`, the backstop and the feed's rows.
    - The uplink's quiet react rate is about 0.57 a second at 300 (34 in 60 s; M4 measured about 7 a second at 15 live before M5). Its profile has no dominant function.
  - **Coverage pass, reported on its own:** about 0.3% of a core at 300 (0.52 less the hot path's 0.2), of which the waiter's stats are about 40 ms a pass at 1,000 projects (M7, inherent).
    - Its pace (`SMINOS_SWEEP_EVERY`, 60 s) is unchanged. 120 s would halve this share, but it would double item 5's bound for an older copy's unannounced append on macOS.
    - The rolling reconcile's fraction is unchanged too: the profile did not name it.
  - **Per session.** A bridge is 0.003–0.004% of a core on Linux (0.9–1.3% at 300) and 30 MB RSS (9 GB at 300). On macOS it is 0.008–0.010% on the MacBook at live 3 (12.6–14.5 MB) and 0.032% on the macOS runner's VM at 30 (28.7 MB). The mods' share is 0.
    - A quiet bridge child profiled whole spends about 0.1 s of Python time in 190 s, almost all of it start-up imports.
    - What remains is the process's idle cost: four threads, the heartbeat post (now at most every 25 s), its leases, and the path check every 60 s. It is inherent to one Python child per session, so it is not a lever (residue: a shared bridge host).
  - **macOS:**
    - the MacBook at live 3: 0.61% (`daemon run` 0.44);
    - the macOS runner at 30 (round 2): 3.71%, on a VM whose idle load reads 90–136;
    - the macOS runner at 30 (2026-12-19): 2.28% (`daemon run` 0.86, uplink 0.61, bridges 0.81), so the fixed part is 1.47%, and a bridge is 0.027%;
    - 300: not measured (the owner's ruling).
  - The bar as restated (the owner, 2026-12-17): `daemon run` plus the uplink under 1.5% of one core, with the pass's share reported on its own, plus a per-session residual of at most 0.005% of a core on Linux and 0.012% on macOS. The MacBook's live-3 bridges (0.008–0.010%) are within the macOS residual; its fixed part at 300 is not measured (the owner's ruling).
- **Item 3 (active): proved on Linux. On macOS at 30, the hot log is at the bar.** CPU per delivered change at 1,000 projects (round 5):
  - fleet 30 → 300 live: `daemon run` 22.7 → 28.2 ms on the short log (1.24×) and 27.5 → 36.6 ms on the long log (1.33×). All of sminos: 28.7 → 38.3 (1.34×) and 33.5 → 47.7 (1.42×).
  - hot log 10×, short → long: 1.21× at 30 and 1.30× at 300.
  - The uplink's upload share, 100 → 1,000 projects: 3.25 → 4.25 ms per change (1.31×), with 60 of 60 written uploaded in the window and no deferral.
  - Round 1's 1.71× on the short log came from the qualified-say child (below), which also loaded the window.
  - Tail latency and backlog under contention are item 4's and item 9's rows.
  - **macOS** (the macOS runner, 30 live, 2026-12-19; branch `bench/sminos/m8-mac30`, raw figures in `~/.local/share/sminos-uplink-events/m8/r6-mac/`). Fleet growth to 300 is not measured (the owner's ruling).
    - Hot log 10×, short → long, `daemon run` per delivered change at 1,000 projects: 29.4 → 50.4, 34.9 → 51.1 and 36.2 → 51.6 ms in three runs (1.71×, 1.46×, 1.42×; mean 1.52×, at the bar). The long log adds about 17 ms a change here, against about 5 ms on Linux, and local delivery's max on the long log reached 0.65–1.2 s. Residue: #916.
    - The uplink's upload share, 100 → 1,000 projects: 6.78 → 8.26 ms per change (1.22×), with 60 of 60 uploaded in the window and no deferral.
- **Item 4 (latency): measured on Linux. Local, inbound and say do not meet their bars. The owner kept the bars as goals (2026-12-17): they are recorded as not met, and the redesigns that would close them are tickets: a resident CLI (#901), delivery off the single loop (#902), seat directories kept fresh by watch (#903).** p95 under the active scenario, with a 10-member channel beside it (round 5):

  | leg (bar) | 30 live, p50 / p95 | 300 live, p50 / p95 |
  |---|---|---|
  | local (50 ms) | 21 / 51 | 28 / 66 |
  | own event (50 ms) | 2.5 / 3.6 | 2.7 / 4.4 |
  | own event from a channel sender (50 ms) | 37 / 45.5 | 37 / 45 |
  | presence (100 ms) | 5.8 / 24 | 11 / 23 |
  | transcript (100 ms) | 2.2 / 3.4 | 3.0 / 3.8 |
  | prompt (50 ms) | 14 / 23 | 16.5 / 25 |
  | inbound (50 ms) | 24 / 64 | 35 / 65 |
  | `say @alias#short` (100 ms) | 141 / 269 | 165 / 273 |
  | `say @project/alias` | 133 / 231 | 154 / 262 |
  | `say --in` a channel | 176 / 195 | 188 / 217 |

  - **Local and inbound: queueing behind the loop under the scenario's own load, not fleet scaling.** The p95 is about the same at 30 and 300. `daemon run` is at 33–46% of a core in the window (about 2,500 batches a minute). In `b`'s blocked window, with lighter traffic, local is 26 ms at 30 and 52.5 ms at 300.
    - M8 removed the per-delivery costs the active profile named: `hold_now`'s parse of every engine record (now kept by stat key) and thread-record copies.
    - What is left is a single-threaded loop under the GIL (residue: parallel delivery off it).
  - **say: a fixed floor plus E7's per-call check.** The p50 is made of:
    - Python's start through the launcher, about 32 ms on the MacBook and more on the runner;
    - the fork;
    - `_names`' check of every seat directory, 10–20 ms: a transcript-index refresh over about 1,650 engine project directories. E7 requires it, and `@alias#short` pays it since review round 1;
    - contention on top.

    Residue: a resident CLI, and seat directories kept fresh by watch.
  - **macOS runner, 30 live (round 2):** say 223, local 63, inbound 65, own event 7.1, presence 24, transcript 7.5, prompt 13.5 ms p95.
  - **macOS runner, 30 live (2026-12-19):** say 216, local 53, inbound 42, own event 6.1, presence 20, transcript 5.8, prompt 11.9 ms p95.
  - **The remote trace: not proved** (below).
- **Item 5 (loss and recovery): proved on Linux at 300, on the macOS runner at 30, and in the suites on both platforms.**
  - At 300 (round 5's `b`): injected overflow with every poke dropped, burst of 50, p95 603 ms, missed 0. Unannounced cold appends: burst p95 330 ms; the waiter's own fact p95 8 ms, missed 0. Saturation: 10 s stalled, drained 0.09 s after release; reconnect hello 1.2 s.
  - On the macOS runner at 30 (2026-12-19), the waiter found every unannounced cold append, and every write after an injected overflow, within one pass (p95 60.5 and 59.9 s). On macOS that append is the pass's to find (E6).
    - At the endpoint, with a 90 s probe, both bursts of 50 arrived with none missed (p95 6.3 and 6.0 s). With the bench's default 30 s probe, 47 of the 50 unannounced appends were not seen within it.
    - Saturation: 10 s stalled. Its appends to cold writers, unannounced, did not fill the upload window before the pass found them, and the backlog drained 21.6 s after release.
  - Every `SMINOS_PART` and `mods/run.sh` passed in ci-gate on Linux. On macOS, every part passed on the macOS runner except assertions bound to that environment (item 6).
- **Item 6 (older copies): proved on both platforms.** `test-older-cli.sh` passes in CI on Linux and on the macOS runner (470 assertions).
  - The macOS runner's other failures are not M8's (issue #89): three tests whose `bridge_standin` socket path under macOS's `$TMPDIR` exceeds 103 bytes (they fail on the MacBook too; no M8 change touches them), and two rate floors that the 3-core VM misses and that pass on the MacBook and on Linux.
- **Item 9 (obligations): proved on Linux at 300, and by the suites.** A blocked recipient at 300: local 52.5 ms and inbound 52.7 ms p95, at the bar, with say and the rest unaffected. The rest of item 9 is the suites' (`test_loop.py`'s obligations and effects), which pass on Linux and the MacBook; on the macOS runner one of its rate floors missed (item 6).
- **Item 10 (bridges and the Task Board): proved by the suites on both platforms.** No bridge or mod test regressed.
  - With the heartbeat lever, a quiet bridge posts at most every 25 s, under the status lease and the uplink's 75 s expiry.
  - The mod's beat keeps its 5 s pace, and a change posts at the beat that sees it.
- **Item 11 (visibility): proved by the suites on both platforms** (`daemon status`'s coverage, degraded and returning). The bench does not read status at 300.

**The levers (each with its rollback, carried by `service_env` or, for the mod, the session's environment):**
- **The requests readers subscribe with `?only=`** the types they take, so a bridge writes them no heartbeat or chunk. Rollback: `SMINOS_REQUESTS_ONLY=0`.
- **The bridge mod posts an unchanged heartbeat at most every 25 s** (`HEARTBEAT_POST_MS`). A moved state posts at the beat that sees it, and a mode switch posts at once. Rollback: `SMINOS_BRIDGE_BEAT=every`, in the session's environment; `launch_env` carries it to the sessions the service launches.
  - At 300 the posts had been most of the bridges' 4.8%.
- **A fresh read of the engine records parses a record again only once its file's key moves** (`sminos._peer_file`). The key is device, inode, size, mtime and ctime, from the descriptor parsed, and nothing written within `REGISTRY_RACY_NS` is kept. This covers `running_now`, every delivery's `hold_now` and the uplink's asks. Rollback: `SMINOS_PEER_REREAD=1`.
- **Taken without a lever** (no change of freshness or answer):
  - the feed's rows drawn over one read of the seats per flush, at the flush (before M8, one read per project);
  - a reconciliation's and a fresh thread lookup's uncopied read of the human-opened records;
  - the start's ahead order (`ahead_order`, under `SMINOS_START_AHEAD`'s existing rollback).
- **Measured and left as they are:**
  - `SMINOS_SWEEP_EVERY` (above).
  - A mirror's quiet fetch: 41 ms of CPU on the MacBook, about 0.2% of a core per mirror at 20 s (`SMINOS_MIRROR_EVERY`).
  - `sync_now`'s hold: no sync waited in any window (`syncsWaited` never moved).
  - The executor's RSS: 51 MB at 30 and at 300, 87 MB after `b`'s windows.
  - A qualified say's per-seat-directory check: 10–20 ms of the say leg, so neither under nor dominant over item 4's 100 ms. The floor dominates, so the watch was not taken.

**M7's residue, fixed first:**
- **`notice_former_writers`** keys its check by a mark of each former-name writer's cursors (`Logs.writer_marks`), so a writer whose late events are all the hub's is read whole once, and again only once its file moves.
- **The executor's lines are ASCII** (`ensure_ascii`), so a path that is not UTF-8 round-trips exactly (tested unskipped on Ubuntu).
- **`_membership_in_effect` keeps its full scan.** The candidate set M8 first built from the feed was not an authoritative superset: a session's own file in a project the feed had not yet named was missed. The uplink was reverted to reading every project, as the design session ruled. This is a known residual:
  - It costs about 25 ms of CPU per call at 1,000 projects and 3 ms at 100: each upload with channel senders, and each reach ask's sender.
  - The channel sender's own event still meets its bar: p95 45 ms at 300.
  - The design that would remove it: the feed's baseline carries each session's own-file projects, and a loop barrier makes the feed current before the uplink answers.
  - A listing-only superset was measured at 30 ms, no cheaper.

**The thin CLI's address forms (audit; E7):**
- **Served by the loop:** `@alias`, `@<pid>/<short>`, `@project/alias`, `@machine/alias`. Since M8 also `@alias#short`, a bare `@short`, and `@project/alias#short`, through `Queries.org_ids`. Round 1 timed that form at 5–8 CPU-s in the child at 1,000 projects.
  - `org_ids` runs the call's `_names` seat check first.
  - It walks `sminos.org_scope()` in today's order, over the candidate projects: those holding a row of a session whose id starts so, or a writer file of its own (`Logs.short_homes`). Each is read afresh by stat key after the waiter's barrier.
  - It serves only an answer by a session's own id; a match by another id or a former alias goes to today's code.
- **Today's code in the child, bounded:** `@channel/alias` and `say --in` (`channels.speak`, bounded by the roster: about 200 ms p95).
- **Today's code in the child, unbounded:** a refused typo, or a bare name with no project. Each reads every project's view cold: 180–320 ms at 1,000 small projects, seconds with long histories. That is today's behaviour, and the refusal is correct (residue: an alias index).

**The start at 300 live** (`deliver`, 1,000 projects, round 5):
- **A restart in place:** first delivery 1.9 s after spawn, 4.9 s in round 3. `ahead_order` reads first a project whose log may owe a local session, then the smaller logs.
- **A cold home:** 8.8 s at 300 and 6.2 s at 30 (5.6 s at 300 in round 3).
  - With no delivered record anywhere, every project ranks first, so the order falls back to log size, and the first delivery waits for the smaller logs before its own.
  - The whole start phase was slower on round 5's runner too: `readyMs` 500 against 225.
  - The breakdown at 300: ready 0.5 s, ahead 7.6 s (100 projects with local evidence read, long histories among them), drain 3.5 s, inputs 11.2 s, first delivery 13.1 s from the loop's start, whole start 98 s.
  - Residue: a start that reads the here-projects incrementally rather than whole.

**The remote trace (item 4's last sentence): not proved.**
- **The plan.** MAWS's scripted remote client (`apps/desk-hub/deploy/endpoint-remote.ts`) runs over the staging hub with an admin device's keys. Its scenes (`reach-acceptance --vm-setup --vm <vm> --sminos <sha>`) run real `mawsd`, this branch's sminos and terminal claude on a stub model. A `deploy/remote-trace.ts` would time:
  - open, stream, prompt and answer, and reply, in both directions;
  - each round trip on the client's clock, and each dwell on the VM's clock, split at the RL10 frames into sminos and MAWS parts;
  - network time as RTT less dwell, relayed against direct carriers.
- **Its two prerequisites:**
  - a devcloud VM: the scenes need systemd and `runuser`, and devcloud is blocked by the owner's board t89;
  - the owner, once, running `cloudflared access login` for the staging hub. A Cloudflare service token cannot replace it: it maps to a machine principal, not the user identity the hub's Access policy admits.
- Running it on the MacBook would put this branch's sminos in the owner's live home against the production hub, which M8 does not do.

**Not proved, and why:**
- **macOS at 300 sessions** (items 1–4): not measured, by the owner's ruling of 2026-12-19 (the Acceptance preamble says why).
- **The remote trace:** above.
- **Item 4's local, inbound and say bars on Linux:** not met. The owner kept them as goals (2026-12-17), and their redesigns are tickets #901–#903.
- **A flip's cost from 30 to 300 live, and the store-rewrite frequency:** not measured. No window or profile pointed at either.

**Review** (`doperpowers:review-code`, high, three rounds, then medium on the last wave).
- **Round 1**, the critical finding: the feed-built candidate set for `_membership_in_effect` was not a superset. It was reverted (above), as ruled. Also fixed:
  - `org_ids` skipped the call's seat check and did not keep `org_scope`'s order;
  - a project directory named `*.tmp` was excluded from the waiter's rule;
  - `former_checked` was keyed by ts;
  - `SMINOS_BRIDGE_BEAT` was missing from `service_env`;
  - the bench double-counted the executor's child.
- **Round 2**, fixed:
  - a feed sync answered over stale seats;
  - the peer cache admitted a record by a timing taken after its stat;
  - a malformed seat id aborted the start's `ahead_order`;
  - bench nits.
- **Round 3:** a later flush could undo a sync's seats. That kind of finding had recurred, so the cause was removed: seats are read once per flush, at the flush. The peer cache now times ctime as well as mtime.
- **The medium round:** the peer cache's ctime test now holds on a coarse clock.
- Six findings older than M8 (rounds 2 and 3) are in issue #89, beside the macOS runner's environment-bound tests.

**Facts M9 builds on:**
- **The levers M8 added:** `SMINOS_REQUESTS_ONLY`, `SMINOS_BRIDGE_BEAT`, `SMINOS_PEER_REREAD`. `SMINOS_BRIDGE_BEAT` lives in sessions' environments, not only `service_env`, so the soak's check must read both.
- **Item 2's and item 4's bars** are settled by the owner (2026-12-17). Item 2 is restated; item 4's bars are kept as goals and recorded as not met. M9 removes paths, not bars.
- **What M8 records as not proved** (above) is M9's to settle first or carry on.
- **The bench workflow stays for re-runs:** push to `bench/sminos/<name>` with a matrix in `sminos/tests/bench-matrix.json`. It never runs on a PR. Its artifacts are public, synthetic figures only.

### M9 — the old paths retired

What landed (sminos 1.131.0). Every rollback lever is gone, with the path only it kept. `git grep` reads none of them anywhere; the only mention left is `sminos_daemon.RETIRED_LEVERS`, the tuple behind the log line below, and its test. The soak ran from 2026-12-16T20:07Z to 2026-12-23T01:55Z with no lever set in the service's environment or any session's, no traceback in `daemon.log`, every delivery pass succeeding, and the daemon restarting in place onto each merge (the design session's check). Its live figures on the owner's MacBook, CPU time from `ps` over 300 s windows for `daemon run` and the uplink, are the macOS item 2 figures the Acceptance preamble points to:

| when (Z) | `daemon run` | uplink | context |
|---|---|---|---|
| 12-19 15:00 | 2.83%, 2.30% | 1.55%, 1.31% | two windows |
| 12-19 18:47 | 2.80% | 1.54% | |
| 12-20 20:26 | 6.53% | 3.98% | load 34, about 3× the usual activity; the uplink rose in step |
| 12-21 18:47 | 1.10% | 0.93% | load 5–9 |
| 12-22 06:00 | 3.70% | 3.36% | load 280–315, 28 sessions open; sminos was not what loaded the machine |
| 12-22 18:47 | 4.33% | 2.63% | load 31–42 |
| 12-23 01:50 | 5.67% | 3.45% | load 316–436 |

**The levers, each with what replaced the checks bound to its path:**
- **`SMINOS_DAEMON_LOOP=tick`**: `daemon run`'s tick loop, the M1/M2 live shadows that ran only beside it (`sminos_projection.Shadow`, `sminos_members.Shadow`, `sminos.VIEW_TAP`), and the M5/M10 producers' withdrawals under it.
  - The shadow's guarantee (item 8) is held by `test_members_golden`'s golden cases, by `WaiterFed` (a real waiter feeding the member layer from facts alone, compared with `view_of` through a join, a status, a move and a charge; it fails with the waiter stopped) and by `test_members`' fuzz.
  - The children reaped after a restart in place: `test_daemon_children`, on the loop.
  - `sheet.json` at the start, the stop and the restart in place: `test_sheet_moved::TheDaemonsFile`, on `run_loop`.
  - A producer that stops leaves its mark to age, and the mod falls back (`test_threads_status::Stopped`, the mod's stalled-producer cases).
  - The one-shot `daemon tick` stays (the rulings above).
- **`SMINOS_UPLINK_LOOP=poll`**: the polling uplink (`Link.tick`, its member read, the plane's periodic presence and member reads) and, with it, the hub log's hot-writer look and its polling delivery (`HubLog.deliver`, `rejoin_former`).
  - M4's rollback-path runs, by hand, are replaced by the same suites on the events path, in every `SMINOS_PART` on CI (`test_session_plane`, `test_policy_requests`' `UplinkOnRl10`).
  - The in-process fixtures that built a `Link` with no feed now run on a standalone feed (`tests/fed_link.py`).
  - `wire_scene`'s comparison keeps the merge base's polling uplink as its oracle, and WireSameAsBase passes.
  - `bench_scale`'s polling call-count gate goes; the `sminos-idle` gate already judges the projection.
- **`SMINOS_BRIDGE_PUSH=0`** (probes alone). The probes stay, for a silent stream (N5), at `BRIDGE_RECHECK`, and the RW2 RPC's reload evidence still rests on them.
- **`SMINOS_TASKS_STATUS=0`** and **`SMINOS_TASKS_FILES=0`**. The mod's fallback to `task status` for an incompatible or stalled producer stays (N5), held by the mod's stalled, other-protocol and other-epoch cases.
- **`SMINOS_BRIDGE_WATCH=0`**. A watch that cannot be had still falls to the 0.25 s read: `test_bridge_events` now reaches it through an injected watch failure.
- **`SMINOS_THIN=0`**, client and daemon side. Today's path with no compatible daemon stays (item 7: `test_thin`'s no-daemon, other-code and interpreter cases). A comparison against today's path beside a live daemon runs it as `sminos_cli.py` does past the thin client (`import sminos; sminos.main()`). The tests that set the lever with no daemon running lost nothing; RW2's profiles run no `daemon run`.
- **M7's reads** (`SMINOS_OWN_READ`, `SMINOS_UPLOAD_READ`, `SMINOS_SWEEP_RELIST`, `SMINOS_START_AHEAD`, `SMINOS_GUESS_SCAN`, `SMINOS_ORG_REREAD`, `SMINOS_MIGRATE_REREAD`) and **M8's** (`SMINOS_REQUESTS_ONLY`, `SMINOS_BRIDGE_BEAT`, `SMINOS_PEER_REREAD`). Each equivalence test keeps its comparison against the old read, now computed by the test: the old function called directly where production still has it (`_own_events`, a whole `append_verbatim`), otherwise a copy of the old read in the test file. The requests reader is tested on a bridge that ignores `?only=`, as one older than M5 does.
- A case whose only subject was a lever went: `test_own_membership::test_lever`, `test_thin`'s lever-in-the-daemon case, the mods' `SMINOS_TASKS_FILES=0` and `SMINOS_BRIDGE_BEAT=every` cases, and `test_loop`'s start-ahead lever case. The per-case list, with what now holds each, is in the PR.

**What changed beside removal, as the design session ruled (the rulings above):**
- `daemon run` started with a retired lever in its environment writes one line naming it as no longer read, and runs on the events path (`test_loop::RetiredLevers`). `service_env` passes no lever.
- The waiter's failure. When the kernel interface cannot be had, the waiter thread runs on `sminos_projection.Blind`: deadlines, the wake pipe and the poke socket through poll(2), every watch refused. Coverage is degraded, `daemon status` says why, the coverage pass runs every 5 s (`BLIND_EVERY`), and each pass tries the kernel again. Once it works, `daemon run` restarts in place onto it and coverage is full. A blind standalone uplink ends the same way, for its supervisor to start it again on a real waiter.
  - Proved by `test_loop::WaiterWithoutKernel`: degraded; a say with no poke and no nudge delivered in 0.6–4.0 s; full after the restart in place, same pid. `test_uplink_events::BlindStandalone` covers the uplink, and `test_waiter::KernelRetry` shows retries leak no descriptor.
  - A setup still running past `READY_WAIT` is shown as "not ready", degraded (`test_projection::NotReadyMidScan`), and nothing is delivered until it finishes: the limit the design session accepted.
  - `daemon run` exits for its service manager only when the projection's setup fails otherwise.
- One `daemon profile` look per feed take that holds a nudge, where a nudge's poke and its touch had made two (`test_daemon_profile`).

**The bench after removal** (GitHub-hosted runners, `bench/sminos/m9*`; head d96a57d90 against base 300e9ffed, the scripts before M9). Linux at 300 live was run four times each, since single runs differ by more than the change:
- Quiet, the medians: `daemon run` 0.59% → 0.55%, uplink 0.73% → 0.65%, so the fixed part is 1.32% → 1.20% against item 2's 1.5%. Bridges 0.95% → 1.01%.
- Active, the medians: `daemon run` 40.4% → 40.3%, uplink 30.3% → 30.6%; CPU per send 64.9 → 65.2 ms; p95 local 90.7 → 81.9 ms, say 288.6 → 295.1 ms, inbound 70.0 → 62.6 ms, own event 7.7 → 7.8 ms, presence 23.4 → 20.2 ms, prompt 29.2 → 30.2 ms. Every run missed nothing.
- The 300-session `b` scenarios and the 30-session `a` run once each, within the same spread.
- The macOS runner at 30 live (one run each; the hosted runner's load figure is no bar there, so `--max-load` was lifted for it). In `a`, quiet `daemon run` was 0.81% → 0.46% and the uplink 0.66% → 0.41%. Active p95 latencies were at or under base's, and nothing was missed. In head's `b`, every scenario was valid, overflow's recovery included. Base's `b` was cancelled by the runner and not run again: the Linux pairs and head's own validity carry that comparison.
- The review fixes that followed (the not-ready snapshot, the descriptor unwind, the blind uplink's end, one profile look a take) touch no quiet or delivery path's cost.

**M8's not proved, settled or carried on:**
- macOS at 300 sessions: carried on, by the owner's ruling (2026-12-19).
- The remote trace: carried on. It waits on a devcloud VM (the owner's t89) and the owner's one `cloudflared access login`.
- Item 4's local, inbound and say bars on Linux: carried on as goals, by the owner's ruling (2026-12-17); the redesigns are #901–#903.
- A flip's cost from 30 to 300 live, and the store-rewrite frequency: carried on, not measured. The bench has no flip scenario, and building one is new bench work outside M9's scope.

**Review.** `doperpowers:review-code` at high, three rounds. The last round's verdict was correct, with nits only.
- **Round 1** (two reviewers, the daemon side and the uplink side) fixed six findings:
  - the not-ready status, written as a minimal snapshot and never by walking the waiter's tables from another thread;
  - a refused waiter's wake pipe, which leaked at every retry;
  - a blind standalone uplink, which never recovered;
  - the requests reader on a bridge that ignores `?only=`;
  - one profile look for each nudge;
  - a member's state checked at an incremental look, not after a forced refresh.
- **Round 1 dismissed** a finding that a setup which hangs should deliver: that is the limit above, which the design session accepted.
- **Round 2** fixed:
  - a waiter thread that ends before its ready event is set, which now ends the run, where before it waited forever;
  - a pid reused between two looks, now proved on the projection, not on the test's copy of the old reader.
- **Round 2 logged** in #89 a refused auxiliary watch in the uplink's setup. It has been there since M4; the poll lever was manual and never a fallback.
- **Round 3** logged its two remaining nits in #89.

### M10 — the threads status file (producer)

What landed: `daemon run` keeps each spawner's threads status for the threads mod, in the shape of E8's row. The files and the mark live under `daemon/threads-status/`. The producer is `sminos_threads_status.Producer` on `sminos_loop`; the module docstring lists what moves a row and the rules it keeps. The tick loop withdrew the mark until M9 removed that loop. There is no lever. The mod's swap to the file belongs to agent-thread-spawn.

`status` is built by the command's own `sminos_spawned.rows` under `no_reconcile`, with these changes:
- **The row function**, each agreed with agent-thread-spawn through the design session. The command's answer is unchanged, held in process by `test_list_spawned.Memos`.
  - `rows(caller, cwd=None)` takes the caller's project from the caller's launch directory, not from the process's own.
  - Spawn requests and the exchange's tails are memoised, keyed on the stat identity of the file read. Both memos are bounded: pruned requests are dropped, and the says are capped at `SAYS_KEPT`. A `None` answer is kept too, and a failed read never is.
  - The log directories' listings are taken once per call (`log_listings`), not once per row.
- **`sminos.no_reconcile` is per thread.** It was a process global: the producer sets it on the loop's thread while the side thread and the delivery workers reconcile as before.
  - Audit of its users: `list --spawned`, `registry -`, `env`, `find --read-only` and the producer. The first four are single-threaded CLI verbs, served in the executor's forked children. None of the five starts threads that reach `view_of` or `reconcile`: the thread-starting modules (plane, rpc, holder, control, tui, the Task Board's copier) are not reached from those verbs.
- **`sminos.VIEW_SERVED`** is set around the producer's rows alone. There, `view_of` takes the view the member layer draws, after `Logs.sync` has read the project's files by stat key. A View drawn is kept across one run's slices while the project's generation holds.
- **The projection watches `spawns/`** (class `spawn`).

E7's freshness: what the row function crosses, and how each read is validated:
- spawn requests and tails: by stat identity (the memos);
- a project's log: through the member layer after `Logs.sync`;
- seats and registrations: by stat key (`_SEAT_FILES`, the loop's signatures);
- transcripts: through the transcript index, and the beat checks which copy each local row's session has and its stat key;
- where a directory resolves: the loop's kept resolution, revalidated at its pass. What a resolution read again changes (a project renamed, a remote moved) reaches the files by the rolling pass, within 300 s. A session the engine relocated owes every spawner at once.
- anything else `rows()` reads that no fact names: the rolling pass, within 300 s (the design session's ruling of 2026-12-20).

What it proved (`test_threads_status.py`, 28 cases; Linux on CI's runners):
- **Equality.** After every step, the file equals both the direct `list --spawned --json` and the served one, the served path confirmed by the thin trace. The steps:
  - a spawn;
  - busy and idle;
  - a say each way, including through a `~digest` stream;
  - an append by the thread in charge that nothing announced;
  - a rename;
  - a stop, reaching the file within 4 s of its exit;
  - `sminos retire`;
  - a remote thread;
  - the spawner stopping.
  
  A second case covers a thread continued under another session, live and then ended, kept by its former id.
- **Latency.** A local row's change reaches the file in 11–16 ms over 10 changes (the largest 16 ms), with no beat in the window, at a 1-minute load of 17–26 on the MacBook. A remote row moves within one beat.
- **Removal.**
  - A spawner that stops, or whose requests are all pruned, loses its file.
  - A bystander never has one.
  - A request whose spawner is not a whole session id names no file.
- **Writes.** A file is written only when its answer moved.
- **The beat** (narrowed by the design session's ruling of 2026-12-20). It recomputes only the spawners with a remote row or a row from its request alone. With nothing moving there is no beat recompute and no transcript recompute (`Lifecycle`, `ProducerSteps`). With the waiter deaf, the coverage pass finds a request (`Coverage`).
- **The rolling pass** (the design session's ruling of 2026-12-20). Every live spawner, and every one holding a file, is computed again within 300 s, in batches of a third of them (accepted by the design session the same day). A fake-clock case holds the bound at the default periods with facts landing off the beat (1, 2, 10 and 13 spawners), and holds the share to a fraction of the fleet per beat.
- **E5.** A failed run stamps nothing, is retried whole at its pace, and stamps once it is current.
- **Restart in place.** A new epoch, with every file written again.
- **Mixed versions.** The tick loop leaves no mark (`TickLoop`). An older mod meeting a newer mark is the mod's side: not tested here, since M10 changes no mod.

**Cost.** `tests/bench_threads_status.py`, 10 spawners of 10 threads, 200 events, a quiet window and then 20 fact-driven changes, on GitHub runners (`bench/sminos/m10-beat`). "Local" means every thread is on this machine; "remote" means every thread is on another, the worst case for the beat. The store also holds 50 old requests of sessions that are gone.

**Final, as landed** (f10a607a3: the narrowed beat plus the rolling pass in batches of a third; a 300 s window, one rolling cycle; run 50595893982). The narrowed beat's own share is the "head" row of the table below, so the rolling pass's share is the difference:

| run | quiet cost, all | of it, the narrowed beat | of it, the rolling pass | one fact-driven recompute |
|---|---|---|---|---|
| Linux local | 0.058% | 0.016% | about 0.042% (10 computations) | 14.1 ms |
| macOS local | 0.045% | 0.011% | about 0.034% (10) | 9.5 ms |
| Linux remote | 0.227% | 0.213% | about 0.014% (8) | 17.8 ms |
| macOS remote | 0.233% | 0.197% | about 0.036% (8) | 14.4 ms |

On a 300 s window of one cycle the runners varied by about half between runs of the same code (Linux local 0.033% and 0.051% for one earlier build), so these are the order of the cost, not its third digit. The design session's bar for the two parts together was about 0.05% at 10×10 local; macOS is under it, Linux slightly over. Taking the rolling share one spawner a beat measured 0.072% and 0.108% (local): each computation drew its project's view alone, and that draw is most of its cost. Batches let a run's computations share it. Further cost belongs to #926, by the design session's word.

**The narrowed beat alone** (a 120 s window; run 50583034112). "Before" is 66e45d748, the beat recomputing every spawner; "head" is the narrowed beat, with no rolling pass.

| run | per beat | share of a core | one fact-driven recompute |
|---|---|---|---|
| Linux local, before | 120.9 ms | 0.604% | 14.9 ms |
| Linux local, head | 3.2 ms | 0.016% | 10.5 ms |
| macOS local, before | 147.5 ms | 0.736% | 18.7 ms |
| macOS local, head | 2.1 ms | 0.011% | 8.9 ms |
| Linux remote, before | 90.0 ms | 0.450% | 15.0 ms |
| Linux remote, head | 42.6 ms | 0.213% | 17.6 ms |
| macOS remote, before | 235.4 ms | 1.175% | 27.2 ms |
| macOS remote, head | 39.4 ms | 0.197% | 14.2 ms |

On the MacBook (1-minute load 12–14), the full beat measured 466 ms before the memos and 337 ms after, about 2.3% and 1.7% of a core; that is what led to the narrowing.
- **The all-remote fleet costs 0.20–0.23%**, its beat recomputing every spawner that shows a remote row. The design session ruled to land with that figure recorded; the restructure that removes it is #926.
- **A fact-driven recompute costs 9–18 ms** and runs in the loop's slices, between batches, never in a delivery. A slice is checked between spawners, so one step can run past SLICE (the bench's longest, 54 ms, a rolling batch). It scales with the members of the projects it draws, not with the spawner's threads: `rows()` draws whole project views to find a handful of rows. That is #926 too.

**Review** (`doperpowers:review-code`, high).
- **Round 1** (nine findings, all fixed):
  - a lingering dead peer shown live;
  - the shared `_VIEWS` written by the producer's views;
  - transcript titles moved by no fact (now the beat's);
  - an unreadable request taken as absent;
  - the lineage's sessions missing from what a row reads;
  - the CPU figure leaving out the stamp;
  - the rig's requests rewritten by the duty;
  - the bench's remote writer;
  - one recompute's cost, left as #926 by ruling.
- **Round 2** (eight findings, six fixed):
  - the spawner-id check;
  - an origin-only child that left and came back;
  - the owed spawners as a FIFO across slices;
  - the beat following which transcript copy is chosen;
  - resolutions read again owing every spawner;
  - a run's seat reads dropped from `_SEAT_PIDS`.
  
  Recorded rather than fixed:
  - a read error inside `rows()` reads as absence (issue #89: rare, and a strict mode of the row function);
  - one spawner's recompute reading every member's titles past the slice (added to #926).
- **Round 3** (three findings, two fixed):
  - a title served from a view kept across slices is now compared, at the beat, with the transcript read it came from (`Producer.titled`). Only a row whose line is its title, or none, is watched by its transcript's size, so a working thread with a line of its own costs no beat recompute;
  - a session the engine relocated owes every spawner.
  
  Recorded rather than fixed: the beat's transcript lookup can answer from an index up to 5 s old, so a transcript copy can arrive one beat later (issue #89).
  
  All three rounds found the same kind of thing: an input of `rows()` that no fact names. The producer does not own that function, so it cannot list all its inputs. The design session ruled the rolling pass in (E5's rolling backstop, as the Task Board's): such an input is now a bounded delay of 300 s at most, recorded in #89 unless it is a field on the pane's fast path. With the pass in, round 2's fix that owed every spawner when a resolution was read again was withdrawn, and a relocation alone still owes them.
- **The rolling pass, medium** (one finding, fixed): the share's rounding, or a fact landing off the beat, could stretch the gap to 319 s. Each beat now also takes any spawner the next beat would find late, with a beat of headroom. The bench's per-reason counts are labelled as overlapping.
- **The last two changes, medium** (withdrawing round 2's resolution hook; rolling only live spawners and files): correct, with one nit fixed. The test now asks `rolling()` itself which spawners it takes. The batching that followed was measured on the bench and checked by the fake-clock case, and not reviewed again.

**An observation on the loop's resolutions** (one instrumented quiet run, `bench/sminos/m10-resolve`, run 50590676215).
- An early bench count showed every spawner owed "by resolution" once in the window. The trace logged one event in 300 s: the designed whole revalidation at the tenth pass (`RESOLVE_WHOLE`). Nothing was dropped by signature and nothing was relocated, so the quiet loop wastes nothing. The count was that one revalidation times the 60 spawners the store named, 50 of them other sessions' old requests. That count also showed the rolling pass computing those 50 non-live spawners; it now takes only live spawners and ones holding a file.
- What a quiet bench cannot show: `resolution_sig` keys a folder's `.git` by its stat key, mtime included, and git creates and removes `index.lock` there for most commands. On a working machine a checkout in use likely drops its resolution at every sweep, and each drop rereads every seat's and live session's evidence. This is read from the code, not measured; spike #927.

Not proved, and limits:
- **One recompute is not bounded by the slice** (#926). The slice is checked between spawners.
- **A spawner launched in a folder macOS protects from the daemon.** The loop resolves the folder by what it may read (`read_refused`), while the session's own command reads it, so the two can name different projects. Equality is not checked there.
- **The command's log listing asks `project_path` once per project and cache generation.** That makes sure the project's log directory exists and reads its registration, as the command does. It is a per-batch stat on the loop's thread, left as it is.

### After the milestones: the listings (#934)

`sminos list` and AgentRegistry (`registry -`) read every log they showed whole, in a fresh process, on each call. For a session in a channel that is every project: a bare alias is also looked up in its channels' rosters, whose rows can be in any project's log. `list` was served, but its child started with no parsed log, and `registry -` was not served at all.

**What changed.** The executor keeps a member layer of its own (`sminos_executor.Layer`, over `sminos_members.Logs`), and a forked child inherits it. The child stats each project's files, reads on from the cursors of those that moved, and draws each view by `view_of`'s own rule. `registry` joined the served verbs. A bare alias said by a sender in channels, which the loop leaves to "today's code", is resolved in the child from the same layer.

- **Freshness (E7)** is by stat key, checked in the child after the call began, so it rests on no fact and on no earlier read by the executor. The layer only saves reading again what has not moved.
- **No reconciliation (E7's intended difference)** now holds for a served `list` and `who` too; until #934 a served `list` still reconciled. A session that has not joined yet, or one that just ended, shows as the log has it until `daemon run` writes the change.
- **What a say may resolve without reconciling.** The child resolves only on the loop's own word that the sender's channels are why it did not answer. That word comes under full coverage, so `daemon run` is reconciling. No answer, degraded coverage or an unread file is today's path, which reconciles. A match by a name held before, or by an id a session continues, is today's path too, whoever found it: it is right only if nothing holds the name now, and a running session that has not joined yet is in no log.
- **A return within the grace is the loop's to see.** A thread retired as its process ended, then reopened before `ABSENT_GRACE` was over, only looked restated to the loop, so nothing owed its project a reconciliation and it never rejoined. A `sminos list` used to hide this by reconciling. The loop now takes a session held by another process as evidence moved (`Inputs._set`).
- **A child lists the transcript directories itself.** The index it inherits can be up to 5 s old, which a long-lived process may believe and a fresh one never has.
- **`no_reconcile` is one look:** the seats and registrations are read once in it. A row's address asked for them again for each candidate tag, which was most of an org-wide `registry -` once the logs were warm.
- **Alternative not taken: views served by the loop over `query.sock`.** Every listing would then run on the thread that delivers messages, and a row also needs the caller's own reads (what macOS lets that process look at, its environment). The layer costs memory in a second process instead.

**Measured** on the owner's Mac (158 projects, 2,458 writer files, 2,102 rows; 1-minute load 230–350, so CPU seconds are the figure, and wall time is not evidence of the goal). Each column is the forked call alone; output equal line for line in all six cases, ages aside:

| call | logs read whole | from the layer |
|---|---|---|
| `list`, a session in no channel | 0.37 | 0.16 |
| `registry -`, the same | 0.40 | 0.15–0.21 |
| `registry -` with `scope: org` | 2.9 | 0.40–0.45 |
| `list --org` | 2.6 | 0.31–0.40 |
| `list`, a session in a channel | 2.6 | 0.31 |
| `registry -`, the same | 3.0 | 0.34–0.43 |

The first column already has the warm interpreter and the one-look seats; the installed 1.133.1 `registry -`, a process of its own, took 1.1 CPU s for the first session and 4.2 for the one in a channel.

**Live** on the same Mac, the command timed whole (seconds of wall time, 2026-12-23, 1-minute load 375–490, minutes apart; one run of 1.133.1, three of 1.134.0):

| call | 1.133.1 | 1.134.0 |
|---|---|---|
| `registry -`, a session in no channel | 12.5 | 0.35–1.0 |
| `list`, the same | 0.84 | 0.27–0.70 |
| `registry -`, a session in a channel | 32.4 | 0.46–0.89 |
| `list`, the same | 3.6 | 0.41–0.55 |

A quiet machine was not measured.

**Costs.** The first read is about 2.5 CPU s at each start of `daemon run`, in steps between which the socket is looked at (the longest step 0.3 s: one 5.8 MB file). Later reads are about 0.12–0.15 CPU s, at most one a minute and only after a listing. The layer holds about 100 MB.

### After the milestones: whether a push arrived (1.143.0)

A push is settled at the hand-over to a session's inbox, and the engine says nothing of what it does with the message. On 2026-12-26 one session read no peer message for two hours: about 55 waited, the next five were dropped, and sminos had all of them as delivered. `sminos_arrival` keeps what follows the hand-over; its docstring has the rules. The commitments above stand: the watcher is a thread of `daemon run` that posts to the loop, it reads a transcript by offset from where it ended at the push, it runs only while a ledger is open, and what it finds lost becomes an owed position in the delivery record, so E5 and E6 carry it like any other debt.

**Measured, on the owner's MacBook (engine 2.1.289 to 2.1.358).**

- 41,374 arrivals of sminos's messages in 132 transcripts: none came before one handed over 5 s or more earlier. The queue is first in, first out, so a later arrival proves an earlier loss.
- Of 27,976 messages read during a turn, each whose transcript already held a queue row has an `enqueue` row within 0.5 s of its own time (the 232 without one came with a fork's history). Queue rows are written in time order (385,893 rows; 4 out of order, by 2 s).
- The engine keeps 50 unread peer messages. Its rate limit counts all of one process's pushes together, whatever name they carry: about 30 at once, then one each 2 s. A drop notice is written once, and further drops of the next minute or so are silent.
- A replay of the module over 38,782 messages of eight days' transcripts finds 41 lost and calls none lost that arrived. 35 are the known full queues of 22 and 26 December, 6 had no notice; the ones looked at were waiting when their session's process was replaced.
- A message waited 15 minutes or more in 57 stretches over the last eight days, 40 of them while a single step ran.

**The engine takes a message up late (1.145.1).** It closes the connection at once and queues the message, or drops it, afterwards: within 2 s as a rule, and up to seven minutes later in a session that stood still on 26 December. The first version asked for a queue row within 15 s before it counted a message as unread; three in four had none, so it counted 13 of 45, and the queue ran full. It also took a missing row for a drop. Now a message counts as unread from its hand-over until it arrives, 30 unread of any origin hold sminos back too, and a drop is told by the sender the engine's notice names. The order holds however late the engine is: of 28,621 arrivals, none came before one handed over 5 s or more earlier.

**Choices.** 20 unread at most (a session's own subagents share the 50); 25 pushes at once and one each 2 s after, under the engine's 30; three resends; the owner's task after 15 minutes and three model steps without a read, or after an hour (1.144.2; at first after 15 minutes alone, which one long step meets). Nothing is owed again for a session that has no process: a loss wakes nobody. A person's words, which go through the bridge, and messages for a subagent are not watched.

Retrospective: pending, at the initiative's end.
