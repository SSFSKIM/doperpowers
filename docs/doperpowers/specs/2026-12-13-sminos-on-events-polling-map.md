# sminos daemon: map of what the polling loops poll for

Code: `origin/main` at `14b16bbdc` (#857). All paths are under `sminos/skills/sminos/scripts/`; line numbers are at that commit.
Machine: the owner's MacBook, 2026-12-13. Scale at measurement time: 156 registered logs (123 hub projects, 0 git-mirrored, 0 channels), 2,182 writer files under `projects/*/log/`, 103 seat records, 167 live thread records (`threads/*.json`), 749 session records (`session-records/`), 22 bridge sockets, 21–25 engine session records (`~/.claude/sessions/*.json`), ~156 member rows published.

Profiles (`sminos daemon profile`, cProfile inside the live process; it inflates CPU and garbles caller edges across threads, so shares below are approximate):

| window | process | CPU under profiler | calls/s | stat/s |
|---|---|---|---|---|
| 10:12:19Z, 60 s | uplink (pid 75321) | 11.6 s = 19.3% of a core | 429,525 | 6,082 (also listdir 37/s, scandir 55/s, open 32/s) |
| 10:13:20Z, 60 s | daemon run (pid 38143) | 21.0 s = 35.1% | 1,289,970 | 7,058 (listdir 63/s, open 42/s) |
| 09:26:40Z, 90 s (an earlier request, same pids) | uplink / run | 16.5 s = 18.3% / 37.0 s = 41% | | |

The `.prof` files are in `~/.claude/sminos/daemon/profile-{uplink,run}-<id>.prof`. Function line numbers in them match `origin/main`. At 10:14:52Z `daemon run` restarted in place on new code (a marketplace update to `14b16bb`, not caused by the profiling); the uplink is now **pid 60236** (75321 is gone). Unprofiled CPU after the restart: see the last section.

---

## 1. Process and thread inventory: what wakes, how often

| process / thread | where | wait primitive | wakes | per wake |
|---|---|---|---|---|
| `daemon run` main loop | `sminos_daemon.py:3112 cmd_run` | `time.sleep(0.05)` until `--interval` (5 s, `sminos.py:23851`) passed or `daemon/nudge` mtime moved | 20/s idle (713 sleeps in the 60 s window) | 1 stat of `daemon/nudge` (`nudged_at`, :2912) |
| ↳ tick | `tick_all` :1352 | — | every 5 s, or at once on a nudge | the whole duty list (§2); ~1.47 s wall per tick under the profiler (12 ticks/60 s; 18/90 s earlier) |
| ↳ code watch | `own_code` :2848 | after every tick | every tick | listdir of the scripts dir + stat of ~47 `.py` (sha256 only when mtime/size moved) |
| `uplink-supervisor` thread (in `daemon run`) | `UplinkSupervisor.run` :3041 | `halt.wait(0.2)` | 5/s | `uplink_wanted` (:2929): `lexists(daemon/identity.json)` + `lstat(rl10.json)` (`sminos_rl10.check` :103, re-read only on identity change); `proc.poll()` |
| uplink main thread | `sminos_uplink.py:2963 serve_link` | `stream.items.get(timeout=POLL=0.25)` | ~3.2/s idle (191 ticks/60 s = 1/(0.25 s + tick length)), plus once per batch of frames/wakes | `Link.tick` (§3) |
| uplink RL10 reader | `sminos_rl10.py:309 Reader` | socket recv with `READ_POLL = 0.25` timeout | 4/s + each frame | looks for a close from this end |
| uplink `SocketLane` writer | `sminos_uplink.py:280` (`run` :327) | `cv.wait(POLL)` | 4/s + each send | checks `ended()` |
| uplink `requests-reader` × bridged session (22) | `sminos_requests.py:200 Reader` | blocking `readline` on the bridge's `GET /events` (no timeout) | each line the bridge streams (chunks included; only lines holding a WANTED word wake the main thread) | already event-driven |
| uplink `plane-probe` threads | `sminos_plane.py:2522 Bridges.answers` → `probe` | one short-lived thread per probe, `GET /status` over the bridge socket, 1 s timeout | each bridged member every `BRIDGE_RECHECK = 2 s` → ~8 probes/s (493/60 s) | thread start + HTTP round trip; wakes the main thread when the answer changed |
| uplink `plane-transcript` workers (one per held transcript) | `sminos_plane.py:702 Transcript`, jobs from `Warmer` (:951) | job queue | warm round every `WARM_EVERY = 2 s`, ≤ `WARM_PARALLEL = 2` at once → ~8 jobs/s (490/60 s) | `Index.extend`: stat + read of bytes appended since |
| uplink plane `BridgeReader` × open desk subscription | `sminos_plane.py:1435` | blocking stream read | each bridge event | event-driven |
| uplink rpc workers, diff/read threads | `sminos_rpc.py`, `sminos_plane.py` | on demand | on RPC/desk request | not periodic |
| children of `daemon run` | `derive --all` (5 min), census / board settle (hourly), `daemon probe` (pre-cutover) | — | — | `derive --all` spawns headless `claude -p` forks (see §6, trap T3) |

Out of scope but same pattern: each session's bridge child (`sminos_bridge.py`) polls the session's engine record every 0.25 s while a dialog may be open (`PRESENCE_EVERY`, :180) and runs a 0.5 s watchdog (:177); 22 of them run here.

---

## 2. `daemon run`: the tick (`tick_all`, `sminos_daemon.py:1352`)

Cadence for every row: every 5 s, and at once when `daemon/nudge`'s mtime moved (checked every 50 ms). Each tick begins with `forget_caches()` (`sminos.py:15029`), so every stat-keyed cache is re-validated by a stat each tick. Cost share = of `tick_all`'s 17.7 s wall in the 60 s window (21 CPU-s); the 90 s window agrees within a few points.

| # | duty (file:function) | reads | detects | acts | latency served / who perceives | file-event trigger? | cost share |
|---|---|---|---|---|---|---|---|
| D0 | seat read `sminos.seats` (:773) | stat of every `$SMINOS_HOME/*.json` but `*.reply.json` (103) | a seat written (rename) | shared input of every project's view | — | yes: entry created/renamed in `$SMINOS_HOME/` (rename-written by `write_json`, `sminos.py:2570`) | 0.5% |
| D1 | `map_sessions` :1891 | `peer_records()` **opens and parses every engine record each tick** (`sminos.py:15312`, ~23 opens/tick), `pid_alive`, `record_project` (decides the cwd's project: `.smns`, git files, join override, launch cache) | a live session in a project not registered yet (a `.smns` committed under a live session) | registers the project (`project.json`) so it is ticked this tick | "the session moves within one interval" (module docstring, :45–47) | partly: engine record created (dir entry in `~/.claude/sessions/`); a `.smns` or git remote change in an arbitrary checkout is not under any watched root | 3.5% |
| D2 | `known_kinds` (`sminos.py:2817`) | listdir `projects/`, stat each `project.json` | a project registered/retired | the tick's project list | — | yes: dir entries in `projects/`, `projects/<id>/project.json` renamed | 3% |
| D3 | `reply_pass` :1418 | `sminos_words.seen()` (one stat of the words store, generation) | the store changed; a nudge with owed first replies; or `REPLY_PASS_EVERY = 60 s` | `deliver_reply(key, None)` for ends with no word (G14 `ended`/`expired`), removes settled receipts, forgets replies past `sminos_doors.KEPT` | a desk/phone reply to a session ending or expiring | store change: yes (`doors/words/replies/`); the 60 s pass and `past_kept` are **clock deadlines** | ~0 |
| D4 | per project: `resolve_project(p.root)` | `.smns` / git files of the checkout (`decision`, `sminos.py:1808`; `_smns_in` is among the top stat callers) | a checkout's `.smns` or remote changed | the project ticked as it is now | — | only by watching every checkout root (user repos) | in D5 |
| D5 | per project: `sminos.view_of(..., titles=False)` → `_reconcile` (`sminos.py:8225`, `:6196`) | the project's `log/*.jsonl` (stat each, `_log_file_held` :4262), all 167 thread records (`sminos_threads.human_threads` :385 → `_human_at` :273, **a `copy.deepcopy` of each record per project per tick**), seats, engine records + `pid_alive`/`same_process`, `internal/`, session records, transcripts' tails (`continued_in` :7256 for background hand-offs), join overrides, launch caches, `.smns`/git of launch dirs | a live session not joined (join on sight); a seat-less member whose **process died** (`retired ended`); a member whose **project changed** (`moved`); a background hand-off (`continued-in` row appended to the old transcript); an open thread transition whose process died (`finish_thread`) | appends `joined`/`retired`/`moved`/hand-off events to this machine's writer files | the hub's and other machines' membership view; peer addressing. No spec latency beyond "within one interval" | mostly no: process death and spawn are **process liveness**; log/thread/seat changes are file events; `.smns`/override/git are files outside `$SMINOS_HOME` | **85–95%** (view_of 17.3 s of 17.7 s; `human_threads` alone 13.9 s ≈ 79%, of which `deepcopy` 11.7 s; 9.8 M deepcopy calls/60 s) |
| D6 | `rejoin_former`, `notice_former_writers` :760, :822 (hub projects) | view, `daemon.json` | a member joined under a former machine name | re-joins under the current name | hub view | follows D5's view | ~1% |
| D7 | `publish_state` :625 (shared projects) | each local member's state word (from its engine record `status`/`waitingFor`) vs the last published `state`; candidates in `projects/<id>/daemon.json` | a word **held for two consecutive ticks** (first word at once) | appends `state` | other machines and the hub's offline view of a member (busy/idle/waiting) | engine record in-place write; the "two ticks" debounce is **tick-count semantics** (trap T5) | 4% |
| D8 | `publish_titles` :718 | `transcript_titles` (`sminos.py:12703`): stat + backward read of each local member's transcript | `custom-title`/`ai-title` changed (the engine re-appends them "thousands of times a session") | appends `titled` | names on the desk/other machines | transcript append (another program's file) | 0.3% |
| D9 | `publish_renames` :669 | view | a seat-less member's alias moved | appends `renamed` | names | follows D5 | ~0 |
| D10 | `restate_withheld` :1193 (hub) | `projects/<id>/` restatement file | a withheld own snapshot owed again | rewrites `joined`/`state` | hub policy registry | yes (own file; writer `owe_restatement` already nudges) | 0.4% |
| D11 | `deliver_owed` :970 | per local member addressed: delivery record (`delivered/<reader>.json`), holder receipts, `revoked.json`, `policy.json`, the wake hold's inputs (`sminos_wake.hold_key`: record, transcript, row, dir, ceiling) and `due_at` | events owed to a local member (a peer's `say`, imports); a held session whose hold changed; **a failed wake falling due** | `deliver_next` → push over the session's bridge socket / wake a stopped thread; outcome reports | **peer message delivery** to a session; senders nudge, so typical latency is ≤ 50 ms + tick. "Delivery within 1 s while a derivation runs or a fetch hangs" was a test of the old uplink child (`docs/doperpowers/specs/2026-11-07-sminos-phase1-removal-map.md:265`, listed among tests with no RL10 twin); I found no current test asserting it. Channel pushes on a `deliver` answer are held to < 1 s (`tests/test_channels_wire.py:1903`, :2078). `nudge_daemon` docstring: "a message to another machine's member is pushed at once" (`sminos.py:8418`) | log append is a file event; wake due-times and the hold's retries are **clock deadlines**; whether a pushed session answers is a socket | 7% |
| D12 | `sminos_release.project_pass` (`sminos_release.py:227`), `prune`/`publish` | members' records with a `released` mark, peer records | a released (lane B) session's process came up, or a release older than `end_after()` | removes the mark / ends it; rewrites `released/held.json` (MAWS watches that file) | MAWS lane B memory release | record/peer events + **clock** (end_after) | ~1% |
| D13 | mirror `sync_in`/`sync_out` :500 (mirrored projects only; none here) | `git fetch` of the remote **every tick** | remote moved | commit, merge, push | other machines' git mirror | **network**; not a file event | 0 here |
| D14 | archive `sminos_archive.duty` (`sminos_archive.py:105`) | `daemon.json`, the hub's designation | due by `ARCHIVE_EVERY = 900 s` (half-period) | git commit+push of the archive clone | archive freshness | **clock** + network | ~0 |
| D15 | `channel_pass` :1485 | per channel: view, requests, kept words, deliveries | channel requests/words/debts | carries them out | channel message delivery | as D5/D11 | 0.1% (no channels here) |
| D16 | `sweep_threads` :1552 (every tick) | `peer_records` running check, all thread records, `daemon/threads.json`, resume locks, `census_tick` (one stat of `daemon/census-run.json`) | a thread whose session **no process holds for two consecutive passes** → `stopped`; held again → clears it; a wake's grace passed; ending pass every `THREAD_END_EVERY = 3600 s` (stopped > 3 days, `THREAD_END_AFTER`) or when a census landed | thread record updates, closes open questions, starts a census child, `start_board_settle` (task plugin) | stop marks: the desk/hub view of a thread; ending: nobody waits | process liveness + **two-pass rule** (T5) + **clock** (hourly, 3-day age) | 1% |
| D17 | `derive_duty` :2365 | `daemon/state.json` under `derive.lock` | `DERIVE_EVERY = 300 s` since the last start | spawns `derive --all --refreshes 2` (forks `claude -p` per member due) | a member's first line/name within ~5 min of its tenth tool call (comment :88–95) | **clock** | 0 (child's cost is its own) |
| D18 | `bridge_duty` :2402 (hourly) | `bridge/` listing, transcript mtimes, `session_running` | a bridge socket nobody listens on; a kept file quiet > 24 h; desk uploads quiet > 24 h | unlinks | nobody | **clock** (ages) + liveness | 0 |
| D19 | `override_duty` :2477 (hourly): `sweep_sheets`, `sweep_overrides`, `sweep_launches`, `sweep_holder_deliveries`, `sweep_cleared`, `sweep_tasks` (Task Board `hourly`) | sheets, overrides (30-day quiet), launch caches, receipts, cleared notes, task store | ages past their keep | unlinks / task sendings resolved | nobody (Task Board sendings: its asker) | **clock** | 0 |
| D20 | `mark_tick` :1861 | — | — | `utime(daemon/ticked)` | `daemon status`, tests waiting on the loop | it is a heartbeat; readers would need another liveness signal | 0 |

Idle `daemon run` therefore spends almost all of its CPU re-reconciling ~139 projects whose inputs did not change: `forget_caches` + full `view_of` each tick, dominated by the per-project deep copy of every thread record. The per-tick `view_of` also stat-walks each project's log files (5,023 `_log_file_held` stats/60 s window) and checkout files.

---

## 3. Uplink main thread: `Link.tick` (`sminos_uplink.py:2824`) and the plane

Every row runs on the main thread inside one tick; ticks come ~3.2/s idle (each `items.get` timeout of 0.25 s plus the tick) and after every batch of frames or wakes. Shares are of the 60 s window's 11.6 CPU-s (cumulative wall, so overlapping; the 90 s window in brackets).

| # | duty | cadence | reads | detects | acts | latency served / who | file-event trigger? | share |
|---|---|---|---|---|---|---|---|---|
| U0 | nudge look `daemon.nudged_at` (in `tick` :2824) | every tick | stat `daemon/nudge` | a sender's nudge | `forget_caches`, scan now, whole upload look, words pass | same as D11 for cross-machine sends (a `say` to another machine's member) | yes: the nudge file's mtime (or replace with a real signal) | <1% |
| U1 | plane engine-record scan `Records.scan` (`sminos_plane.py:2443`) in `Plane.tick` :3011 | `PRESENCE_EVERY = 0.2 s` (effectively every tick: 186 scans/191 ticks) | glob `<config dir>/sessions/*.json` for every config dir (`engine_record_paths` `sminos.py:15220`), stat each, re-read on (mtime, size) change; `pid_alive` per record each scan; `same_process` every `IDENTITY_EVERY = 10 s` | a session's `status`/`waitingFor`/`needs` changed; a session started/ended | `self.live` → presence (U3) and the live set (U2) | **hub presence**: the person on the desk/phone sees busy/idle/"waiting for permission". Tests require it: a record change reaches the hub "within a second" (`tests/test_session_plane.py:4972 test_a_presence_within_a_second`; :5017 the same while three bridges stall), and an ended session is "said not running within a second" (:5128). No spec gives a reason for 0.2 s, which is inherited from the carve-out (`edfa3c7b6`) | in-place write of another program's file (§6 "engine files") + process liveness | ~2% (scan 0.18 s) |
| U2 | members re-read: `Plane.tick` → `stale`/`reread` (:2735, :2779) for **open** projects; `Link.members` (:2002) → `plane.stale`/`reread` for projects known but not open | when the **live set changed** (any engine process anywhere started/ended): every project (whole); else every `MEMBERS_EVERY = 10 s` those whose inputs moved; every `MEMBERS_WHOLE = 60 s` all | `stale` → `inputs` (:2753): scandir of each project's `log/` with stat of every `*.jsonl`; stat of every seat file; `threads.store_key()` (stat of all 167 thread records); `internal/`; each member's engine record and session record. `reread` → `refresh` (:2707) → **`sminos.view_of` → `_reconcile`** (the same reconcile as D5, writes included) | a member joined/left/renamed/retired; a session's project moved; titles | member rows → member frames (U4), presence membership | the hub's member list and presence | log/seat/thread/record changes are file events; the live-set trigger is process liveness of every engine process; the 60 s whole read is a **safety net** for inputs `inputs()` does not model (T1) | **45–50%** [52%]: 385 rereads (214 from `Plane.tick`, 170 from `members`) = ~2.5 passes over 156 logs in 60 s; `human_threads`+`deepcopy` ≈ 60% of it |
| U3 | presence `Plane.presence` (:2809) per open project | every tick | `bridge_socks()` (one scandir of `bridge/`), `Bridges.answers` per member (cached probe answer; starts a probe when 2 s old or the socket inode changed) | presence body changed (record fields, bridge answering, capabilities, launch, mode) | DX4 `presence` up the session lane | hub presence, as U1 | bridge socket created/removed: dir entry; answers come from probes (socket I/O); body from U1 | ~10% (presence 0.32 + answers 0.46 + bridge_socks 0.28, shared with U4) |
| U4 | `publish_members` (:2038) → `fresh_frame` (:2096) | **twice every tick** (`members` is called twice in `tick_passes`) for every member row (~156) | stat of `session-records/<sid>.json` per member (rebuilt only when stat, row fields, launch, visibility or channel set moved); `published_spawn` re-worked for records naming a spawner; `bridge_socks` | a member frame differs from the last sent | RL10 `member` / `gone` frames | the endpoint's attestation of uploads and `words?`; the hub's member list | yes: session records are rename-written by sminos (`sminos_records`), row changes come from U2 | **~20%** [22%]: 70,675 `fresh_frame` calls/60 s = 1,178/s |
| U5 | `upload_pass` (:1745) per open project (123) | `UPLOAD_EVERY = 0.5 s`, at a nudge, at a words pass; whole look at every scan, hot look between | `hl.state()` (stat `uplink.json`); `HubLog.writers(own, live)` (`sminos_hublog.py:533`): stat of the log dir (`own_paths` :581, relisted on mtime change, kept only after 1 s quiet, `RACY_NS`), stat of each **hot** own writer file (`hot` :639: session ran here within `HOT_FOR = 600 s`, or changed within it); read the new tail | this machine's writers appended events the hub lacks | `events` frames up the log lane | other machines/hub see this machine's log events: say/state/joined/titled... ≤ 0.5 s (or at once on a nudge) | yes: writer files are **appended in place** by `sminos._append` (`sminos.py:3952`), the dir changes when a writer file is created | **~15%** [23%] (uploads 0.9 s, writers 0.63 s) |
| U5a | `deliveries` (:1790) | with U5 | `os.path.getsize(projects/<id>/outcomes.jsonl)` (`Outbox.waiting`) | delivery outcomes waiting | DX4 `delivery` | hub's record of what became of a remote event | yes: append to `outcomes.jsonl` | <1% |
| U5b | `show_notices` | with U5 | `uplink.json` notices | a withheld message's notice owed to its sender | tells the sending session | the sender session | own file | ~0 |
| U5c | `host_pass` (:1817) | with U5 | stat of `projects/<id>/host/` (`host_paths` :609, inode+ctime+mtime), `_log_file_held` of each host writer file | a session wrote a to-human message (`append_host`, `sminos.py:13153`) past the cursor | sub-less `host` messages up the session lane | **the person's notification** of a session's message to them (the endpoint derives `wrote` from these, O10 M3) | yes: append in place to `host/<writer>.jsonl` by the session's own process (CLI/hook/mod) | ~5% (0.56 s) |
| U6 | scan (`tick_passes` :2845) | `SCAN_EVERY = 2 s`, and at a nudge | `sync_policy` (policy file), `register_own`, `hub_projects` (:394: registrations + org.json), `leave_pass` (:1570), `machine_presence` (:1909: checkouts every `CHECKOUTS_EVERY = 10 s` or on policy change) | a hub project to open/close; policy changed; a followed project's leave clock (`LEAVE_AFTER_S = 86400` of connected time); checkouts/holding changed | `hello`/`machine` frames; opens projects; ends the stream when one left | hub fan-out to this machine; machine presence | registrations/org/policy: file events; leave clock: **clock**; checkouts: derived from sessions' launch dirs | ~7% (hub_projects 0.5 + leave 0.1 + machine 0.12 + policy 0.09) |
| U7 | archive re-hello | `ARCHIVE_EVERY = 900 s` | — | — | `hello` per opened project | archive designation never older than a period | **clock** | ~0 |
| U8 | `complete_transitions` (:1219) | every tick | `sminos_visibility.complete` (pending policy transitions) | an audience the endpoint gave written | uploads | session visibility changes | own files | <1% |
| U9 | `relay_requests` (:1968) | every tick | `bridge_socks`, `Requests.follow/take/due` (readers' queue) | new raises/settlements read by U-reader threads | `raised`/`settled`/`pending` frames | **a permission prompt or question shown on the desk/phone** (person answers remotely) | already push (reader threads + wake); the per-tick part is the bridge listing to start readers for new sockets | ~1.5% (real; the 3.8 s cumulative in the profile is a cross-thread artifact) |
| U10 | `relay_rpcs` (:1989) | every tick; `Rpcs.reconcile` every `RECONCILE_EVERY = 1 s` (`sminos_rpc.py:257`) | worker results, compaction/op progress, `plane.bridges.answering` for `/reload-plugins` | results to send; stopped claims to answer | `rpc-result` frames | the person who pressed a desk control | worker results: in-process queue; reconcile: **clock** + bridge probe answers | <1% |
| U11 | words pass `ask_words`/`ask_requests`/`ask_messages`/`ask_presses` (:2276, :2648, :2744) | when due (`words_now` :2816): an import, a nudge, a verdict, a welcome, an ask's `WORDS_WAIT = 10 s` deadline passed, or `WORDS_EVERY = 10 s` | every project's log for each local member's first owed event of each words-gated writer | owed person's words / peer pushes needing `words?`/`reach?`/`press?` | asks the endpoint; on the answer, delivers (`on_words`, `deliver_verdict`) | **a person's words typed on the desk/phone reaching the session**: one tick + endpoint round trip after the import | imports and own appends are events; deadlines are **clock**; verdicts are **network** | ~2% (5 passes, 0.27 s) |
| U12 | `mark_revoked` (:2245) | when `revoked_due` (a revocation frame) | owed events | revoked signers | marks owed events | — | **network**-driven already | 0 |
| U13 | `deliver_imports` (:1475) | after every batch | — | events imported from the endpoint | `hl.deliver()` per project, then **touches `daemon/nudge`** (and takes its own nudge as seen) | inbound remote messages to local sessions | **network**-driven already | 0 idle |
| U14 | `Warmer.tick` (:983) | every tick; a round every `WARM_EVERY = 2 s` | `sminos.transcript_now` per live member (located once), then on workers `Index.extend` (stat + read of new bytes) | a live member's transcript grew | extends the saved index; saves under `daemon/plane/` every `SAVE_GROWTH = 16 MiB` | the **first open of a session on the desk** is warm (open-fast: "the page is there under a second", `docs/doperpowers/specs/2026-10-20-desk-open-fast-design.md:24`) | yes: transcript append (another program's file) | ~1% (+ worker threads) |
| U15 | open subscriptions `Subscription.pump` (:1720) | every tick per open desk subscription | `Tail.read` (opens the transcript, fstat, reads from offset), disk facts every `METAS_EVERY = 0.5 s` (subagent metas/transcripts), locate every `LOCATE_EVERY = 1 s`; deadlines `UNNAMED_WAIT = 2 s`, `NOTICE_WAIT = 5 s`, `END_GRACE = 1 s`, `OPEN_WAIT = 20 s` | rows flushed to disk; subagent tree changed; notices due | `row`/`chunk`/`subagents`/`end` messages | **a person watching a session live on the desk**: each chunk within 1 s of its stamp (desk-open-fast acceptance, `…desk-open-fast-design.md:349`); the plane is pumped "every 0.25 s (`POLL`)" (same doc :83, :151) | transcript append + subagent dir entries are file events; the bridge stream is a socket already; the waits are **clock** deadlines | 0 at idle unless the desk has a session open |

---

## 4. Cost summary

**Uplink** (pid 75321 before the restart; ~19% of a core under the profiler, 11.6 CPU-s/60 s):

| share | what | driver |
|---|---|---|
| 45–52% | U2 rereads = `view_of`/`_reconcile` of every log | live-set churn (any engine process start/exit), the 60 s whole read, input staleness at 10 s |
| ~20% | U4 member frames (two passes a tick × 156 members) | per tick |
| 15–23% | U5 upload pass incl. host pass (123 projects × 2/s) | `UPLOAD_EVERY` |
| ~10% | U1+U3 presence (record scan, bridge listing, answers) | per tick |
| ~7% | U6 scan | `SCAN_EVERY` |
| ~3% | U-probe threads (bridge `/status` every 2 s per member) | `BRIDGE_RECHECK` |
| ~2% each | words pass; warmer | 10 s / 2 s |

Only ~50% of the uplink's idle work is per-tick stat polling (U1, U3, U4, U5, U6); the other half is U2, which is **change-triggered already** but by a trigger far too coarse (any process anywhere → reconcile everything). During the 81 s I sampled `~/.claude/sessions/`, the record set changed 5 times (headless `claude -p --resume … --fork-session` processes in `~/.cache/query-transcript/work`, and `derive`'s forks). `Records.scan` (U1) excludes spares but not internal or unrelated forks, so each such process start and exit triggers a whole reread.

**daemon run** (35–41% under the profiler): 85–95% `view_of`/`_reconcile` per project per tick (D5), ~79% of the tick in `human_threads`' deep copies; deliver_owed ~7%; publish_state ~4%; map_sessions + known_kinds ~6.5%; the 50 ms nudge stat and the supervisor's 0.2 s loop cost ~0 CPU but are 25 wakeups/s.

**Unprofiled CPU, both on `14b16bb` just after the restart:** see the end of this file.

---

## 5. Cross-process signals that exist today

| signal | writer(s) | reader(s) | reusable as |
|---|---|---|---|
| `$SMINOS_HOME/daemon/nudge`, touched (`open(a)` + `utime`, mtime only) by `sminos.nudge_daemon` (`sminos.py:8418`) | CLI senders: `deliver_say`, `deliver_sent`, `send_to_member`, `verb_delivered`, `board_notice_event`, `held_send`, `woken_peer`, `remote_held_wait`, `recorded_owed`; `sminos_channels` (append/place/decide/carry_out/change…); `owe_restatement`; `release_heads`; `cmd_policy`; `cmd_release`; visibility `_changed`; words door `stands`; holder receipts `_report`; profile verb; **the uplink itself** (`deliver_imports`, `keep_channel_word`) | `daemon run` (stat every 50 ms), the uplink (stat every tick) | the one existing wake channel. Senders already call it at the points where latency matters. It carries no payload (a reader cannot tell what changed, so it rescans everything), and touches coalesce |
| `daemon/ticked` mtime | `mark_tick` | `daemon status`, tests | heartbeat |
| `daemon/profile-<of>.request` + nudge | profile verb | both loops (`Watch.look`, read only after a new nudge) | example of "a request file looked at only on a nudge" |
| bridge sockets `$SMINOS_HOME/bridge/<sid>.sock` (HTTP over unix): `GET /status`, `GET /events` (DX5 stream: `raised`, `settled`, `resync`, `row-seen`, `block-row`, `step`, `agent`, chunks, heartbeat) | each session's bridge child (the bridge mod's) | uplink requests readers (stream), plane probes (`/status` every 2 s), plane subscriptions (stream), `sminos watch` | **a push stream per session already exists**: it can carry status/mode changes now learnt by 2 s probes, and the session's step/turn boundaries (a fresher presence source than polling the engine record) |
| RL10 endpoint socket (MAWS `mawsd`), path from `rl10.json` | endpoint | uplink reader | network push; the uplink's `stream.items` queue already takes `("wake",)` items from in-process threads |
| uplink in-process wake (`serve` :2944 `wake()`) | requests readers, plane probes (on a changed answer) | main thread | the place a file watcher thread would post into |
| `released/held.json` | `sminos_release.publish` | **MAWS watches it** | an external consumer that relies on a rewrite |
| holder socket (MAWS lane B) | MAWS | bridge child (`sminos_holder.py`) | — |
| log writer files (`_append`) and the host store (`append_host`) | every CLI/hook/mod process of every sminos version | uplink upload/host pass, daemon reconcile | the writes that matter most for latency; `_append` already takes the writer file's lock, so a notification there would be cheap. Today it notifies only on the delivery paths listed above (a `state`/`joined`/`titled`/`retired` append or a host event does not nudge, so they wait for U5's 0.5 s) |

Places where our own code writes and could notify cheaply instead of being found by polling: `sminos._append` (all log/host appends), `write_json` callers for seats (`$SMINOS_HOME/*.json`), thread records (`sminos_threads.update`), session records (`sminos_records`), `uplink.json`/`daemon.json`/`project.json`, `outcomes.jsonl` (`Outbox`), the words/doors store, policy (`cmd_policy` already nudges), the hooks (`smns-record.sh` at SessionStart/Stop, `smns-cleared.sh` at SessionEnd: they mark session start/stop of sessions running this plugin, giving liveness edges for those sessions), the bridge child (session start, its exit, status). **Not ours:** the engine's records (`<config dir>/sessions/<pid>.json`), transcripts (`<config dir>/projects/<dir>/<sid>.jsonl`, subagent files), `.smns`/git files in checkouts, `rl10.json`/the endpoint, and any older sminos copy's writes (T6).

---

## 6. Engine files: observed write patterns

- **Engine session records** `~/.claude/sessions/<pid>.json` (and each recorded `CLAUDE_CONFIG_DIR`'s `sessions/`): sampled once a second for 81 s: 0 inode changes, 4 same-inode size/mtime changes, so they are **rewritten in place** (not atomic rename; a reader can see a torn file, which `Records.scan`/`peer_records` already tolerate as unreadable). Entries are created at process start and **removed at a clean exit** (2 removals seen); a killed process leaves its record ("Records of dead sessions linger", `peer_records` docstring), so death is detected only by `pid_alive`/`same_process` (`IDENTITY_EVERY = 10 s` guards pid reuse). `<pid>.<hash>.key` files sit beside them (not read). An in-place rewrite of the same size within one mtime tick is invisible to the `(mtime_ns, size)` key `Records.scan` uses.
- **Transcripts**: JSONL appended by the engine. The harness "re-appends title records thousands of times a session" (`publish_titles` docstring); background hand-off appends a `continued-in` row to the old transcript (`continued_in` docstring). Readers guard against replacement and shrink (`Tail.read` raises `Reset` on an inode change or size < offset; `Index.check`), so treat replacement as possible. Their location is resolved through a transcript index (`TranscriptIndex`, `sminos.py:16226`) refreshed by listing `projects/` dirs.
- Spares (2.1.330) write a record with `"spare": true` until claimed; readers skip them. Internal forks (`SMNS_INTERNAL`, `internal/<pid>`) and unrelated `claude -p` runs **do** create ordinary records.

---

## 7. Traps: correctness that silently depends on polling

T1. **Safety-net rereads.** `MEMBERS_WHOLE = 60 s` (plane) and the daemon's unconditional per-tick `view_of` of every project catch inputs no cache key models: a `.smns` added or removed under a launch dir, a git remote change, a join override (`sminos join`), the engine relocating a session's transcript or cwd, a seat's directory resolving elsewhere, `continued-in` hand-offs, titles. `_reconcile`'s docstring (`sminos.py:6196`) lists these "move" causes. An event design that triggers reconcile only on `$SMINOS_HOME` changes loses them unless each gets a watch (checkout roots, `.git/config`, `~/.claude/projects/**`) or a slow timer remains.

T2. **Process death is not a file event.** Join-on-sight, `retired ended`, `stopped` marks, hand-off detection, `finish_thread` replays and wake-lapse counting (D5, D16, `sweep_threads`) all rest on `pid_alive`/`same_process`. A killed engine leaves its record behind, so a directory watch alone misses the death.

T3. **The live-set trigger fires on processes unrelated to sminos.** `Plane.tick`/`Link.members` reread every log when the set of running engine records changes (`sminos_plane.py:3011`, `sminos_uplink.py:2002`); headless `claude -p` forks from query-transcript and the daemon's own `derive --all` (every 5 min) create and remove records. Event-driving the record directory without narrowing what a change invalidates keeps this cost.

T4. **Racy-mtime rules assume a later re-look.** `own_paths`/`host_paths` keep a listing only once the directory held still `RACY_NS = 1 s`; `_registry` uses `REGISTRY_RACY_NS = 1 s`; every `(ino, size, mtime)` cache trusts that a same-size, same-mtime rewrite is caught later by another key change. Today the next poll provides the re-look; an event that arrives once must either be acted on with a fresh read or be followed by a delayed re-check.

T5. **Tick-count semantics.** `publish_state` publishes a word that "has held for two consecutive ticks" (debounce ≈ 5–10 s, "drops the flip inside a tool round"); `sweep_threads` marks `stopped` after "two consecutive passes" with no process, and never while a resume lock is held ("one pass between them must not read as the session having stopped"). With events these need explicit timers (a hold duration), or both rules change meaning.

T6. **Older copies and versions share one `$SMINOS_HOME`.** Sessions run the CLI, hooks and bridge of their own plugin version (cache holds 1.91.0–1.95.2); they append to the same logs, seats and records (`scripts/CLAUDE.md`, "Older copies on one machine"; `record_files` comment, `sminos.py:718`; `tests/test-older-cli.sh`). Any writer-side notification is absent from older writers, so their writes must still be discovered (by file events, or a fallback timer). Older bridges also behave differently (plane docstring: bridges without `namedBlocks`). One `daemon run` per home (`daemon/run.lock`) and one uplink (`daemon/uplink.lock`), but a one-shot `daemon tick` may run beside the loop (`derive.lock` comment "across every process that ticks here").

T7. **Restart in place depends on polling the scripts.** `own_code` after each tick compares content digests because a marketplace update **re-clones and swaps the whole directory** (`own_code` docstring). A watch on the old directory's inode/fd sees the directory replaced, not file edits. A path-based watch (FSEvents) or re-arming after a swap is needed. Separately, `restart_in_place` keeps unreaped children across `exec`: 27 `<defunct>` children of pid 38143, roughly hourly from Dec 1–6 (census/board children of earlier images), never reaped.

T8. **The idle CI gate presumes polling.** `sminos-idle` (`.github/ci-kit.yml:89`, `tests/bench_scale.py:1204–1217`) judges Python calls/s against `IDLE_GATE_PYTHON = 33570` but also **fails a count under 60% of the limit** (`IDLE_GATE_FLOOR`, "an uplink doing less than an idle one does has stopped doing its work") and refuses to judge a run outside **3.0–4.0 uplink ticks a second** (`IDLE_GATE_TICKS`). An event-driven uplink would fail or be unjudgeable under it as written; the gate's liveness proxy needs replacing. Headroom history: about 3% before CH1 (`2026-11-21-sminos-channels-ch-design.md`, Surprises 2026-11-22 and 2026-11-23).

T9. **Deliveries that retry on time.** Failed wakes fall due (`sminos_wake.due_at`, `_fell_due`); `words?`/`reach?`/`press?` asks expire after 10 s and are re-asked; requests retry (`request_retry`, `WORDS_EVERY`); a held session's pass is skipped only while `held_reads` are equal, and that key includes the wake's due time. These need a timer wheel, not file events.

T10. **The uplink's nudge is shared with the daemon and with itself.** `deliver_imports` touches the nudge and takes it as seen only if no sender's nudge was pending (`seen` comparison on mtime_ns). Two touches inside one mtime tick are one nudge, and a profile verb re-nudges because "an uplink's own nudge swallowed" it (`RENUDGE_AT`). Anything that replaces the nudge with events must keep "a sender's nudge is answered with a scan" while not rescanning on the uplink's own.

T11. **Blocking on the consumer thread.** `Plane.refresh` → `view_of` → `_reconcile` → `finish_thread` runs with no deadline on the uplink's main thread (`2026-11-21-sminos-channels-ch-design.md`, Surprises 2026-11-22). Moving reconcile onto event triggers does not remove that wait, and more frequent triggers make it more likely.

T12. **Ordering between duties.** Within a uplink tick the member set must be fully queued before uploads, host messages and words asks (`held` gate in `tick_passes`; `members_before`); words asks go behind the upload pass so an own event is up before its `words?`; `restated` only after the whole restatement. Within a daemon tick: reply pass before projects (the release listing reads replies as settled), reconcile before publish before deliver, channel deliver last, the sheet sweep before the overrides sweep. An event design that runs duties separately per trigger must keep these orders.

T13. **macOS protected folders.** Reads under protected folders can block the daemon on a privacy dialog (`read_refused`, `git_refused`, the section comment in `sminos.py`). A watcher placed on checkout roots for T1 must respect the same refusal list. I have not verified whether FSEvents or kqueue registration alone triggers a TCC prompt.

---

## 8. Per duty: what an event trigger would need

| duty | trigger it would need | residual timer |
|---|---|---|
| D0/D2/D4 seats, registrations | dir events on `$SMINOS_HOME/` (`*.json` renames), `projects/` and `projects/*/project.json` | none |
| D1, D5, U2 reconcile/members | per-project dirty marks from: that project's `log/` appends and creates; thread-record/seat/session-record renames mapped to the sessions they name; engine record create/modify/remove mapped to its session's project; **pid death** (kqueue `EVFILT_PROC NOTE_EXIT` / Linux pidfd) for every live engine pid; the checkout and `.git/config` watches of T1, or a slow sweep | the safety net of T1 unless every input is watched |
| D3 reply pass | `doors/words/replies/` events | `KEPT` expiry, G14 expiries |
| D7 publish_state | engine record modify for the member | hold-duration timer (T5) |
| D8 titles | transcript append of each local member (another program's file) | — |
| D10, D11, D15 delivery | log append events of addressed writers, receipts/delivered/revoked/policy renames, the nudge's successor | wake due-times, ask deadlines (T9) |
| D12 release | record changes, peer start | `end_after()` |
| D13/D14 mirror/archive | — | **network** and 900 s period stay timers |
| D16 thread sweep | pid death and engine record changes | two-pass rule as a timer; hourly ending pass, 3-day age |
| D17–D19 derive, sweeps | — | 5 min / hourly timers (cheap) |
| U0 | the nudge's successor (socket/pipe or a watched file) | — |
| U1, U3 presence | engine record modify/create/remove; `bridge/` socket create/remove; bridge `/status` changes pushed on the DX5 stream instead of 2 s probes | pid death, `IDENTITY_EVERY` pid-reuse check |
| U4 member frames | session-record renames, row changes from U2, launch/visibility changes | — |
| U5/U5a/U5c uploads, outcomes, host | in-place append and create in `log/` (own writers), `outcomes.jsonl`, `host/` | none (the hot/whole split and `RACY_NS` exist only for polling) |
| U6 scan | registrations/org/policy file events, U2's membership changes | leave clock (`LEAVE_AFTER_S`, counted in connected time) |
| U7 archive hello, U10 rpc reconcile, U11 words pass | endpoint frames, in-process queues | 900 s, 1 s, 10 s deadlines |
| U14 warmer, U15 subscriptions | transcript appends of live members / subscribed sessions; subagent dir entries; bridge streams already push | `UNNAMED_WAIT`/`NOTICE_WAIT`/`END_GRACE`/`OPEN_WAIT` deadlines |
| supervisor / code watch | `identity.json`, `rl10.json` (outside `$SMINOS_HOME`: MAWS's `~/Library/Application Support/MAWS/mawsd/endpoint/`), the child's exit (waitpid/SIGCHLD); scripts dir by path (T7) | backoff timers |

---

## Unprofiled CPU (ps TIME deltas)

Both processes ran `14b16bb` (= the `origin/main` read here). The uplink was pid 60236, started 10:14:55Z.

| window | daemon run | uplink |
|---|---|---|
| ~10:17–10:19Z, 120 s (uplink 2–4 min old) | 13.2% of a core | 11.7% |
| ~10:25–10:27Z, 120 s (uplink ~10 min old) | 13.4% | 11.5% |

Profiler overhead is therefore about 1.6–2.6× for `daemon run` (35–41% profiled) and about 1.6× for the uplink (18–19% profiled). The shares in §2–§4 are of profiled time and carry over roughly. The uplink's 18–30% reported earlier on this machine came from more churn or from older code: today's figure is one sample at the activity level of a Sunday morning.
