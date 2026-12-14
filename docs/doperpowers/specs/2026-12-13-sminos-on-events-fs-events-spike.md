# OS event mechanisms for the sminos daemon: empirical spike

Date: 2026-12-13. Scope: replace the daemon's stat-polling with OS events on macOS and Linux,
using Python 3.10+ stdlib only (ctypes allowed).

Test machines:
- **macOS**: MacBook M1 Max, macOS 27.2.1 (Darwin 27.2.0), Homebrew Python 3.11.16.
- **Linux**: Ubuntu 24.04.4 with kernel 6.8.0-117, running in the existing colima VM (4 GB RAM), in a
  `python:3.12` container (3.12.15), with the waiter also run on `python:3.10-slim`.

Spike code is in [spike/](2026-12-13-sminos-on-events-spike/). Every number below is from a run in this session unless it is
marked as sourced.

## Bottom line

1. **The kernel-direct mechanisms are the right foundation on both platforms.** On macOS that is kqueue
   (`select.kqueue`); on Linux it is inotify (ctypes) plus pidfd (`os.pidfd_open`). One thread
   waiting on one kqueue or one epoll covers files, directories, process exits, deadlines and
   sockets.
   - Write-to-wakeup latency is 0.1–0.8 ms at p50–p99 on both platforms.
   - Idle CPU is effectively zero.
   - [spike/waiter.py](2026-12-13-sminos-on-events-spike/waiter.py) is a working ~250-line prototype of that loop. It passes the
     same test on macOS and Linux.
2. **FSEvents can be driven from stdlib Python through ctypes**, and its normal latency is about
   11 ms. It carries two properties that matter for this daemon.
   - **It reports a content change only when the writing fd is closed** (XNU `vn_close`). An
     append through a long-held fd is never reported until close. This was measured, and the XNU
     source agrees.
   - **It is only as healthy as the shared `fseventsd`.** On this machine fseventsd saturates under
     heavy file churn. While saturated, our stream's latency went to p50 1.0 s / p99 2.9 s with
     misses, and machine-wide streams got `MustScanSubDirs|UserDropped`.

   Treat FSEvents as a whole-tree discovery and backstop stream on macOS, not the hot path.
3. **Process exits**: macOS `EVFILT_PROC/NOTE_EXIT` and Linux `pidfd_open` both work on pids we did
   not start, including root's processes, with no privilege. Measured latency is under 3.5 ms on
   macOS and under 0.2 ms on Linux.
4. **Every event is a hint.** A correct design re-reads state from disk on each event, rescans on
   overflow or drop, scans a directory right after adding its watch, and keeps a slow periodic
   reconciliation as a safety net. Mature watchers do the same (section 5).
5. **A compiled helper is not worth it.** Every mechanism needed is reachable from stdlib plus ctypes.
   The one ctypes hazard found (a crash at interpreter exit) has a two-line fix (section 1.6).

## 1. macOS FSEvents through ctypes

Implementation: [spike/fsev.py](2026-12-13-sminos-on-events-spike/fsev.py), about 150 lines.
- `FSEventStreamCreate` uses `kFSEventStreamCreateFlagFileEvents | NoDefer`, with `char**` paths.
- The stream is delivered on a private serial dispatch queue (`FSEventStreamSetDispatchQueue`). The
  run-loop scheduling API is deprecated since macOS 13 (SDK `FSEvents.h`:
  `API_DEPRECATED("Use FSEventStreamSetDispatchQueue instead.", macos(10.5, 13.0))`).
- The callback runs on a libdispatch worker thread. ctypes takes the GIL for it.
- The callback copies the batch into a deque and writes a byte to a self-pipe. Any selector or
  kqueue can wait on the pipe's read end.

### 1.1 What is reported ([spike/fsev_semantics.py](2026-12-13-sminos-on-events-spike/fsev_semantics.py), [spike/fsev_openfd.py](2026-12-13-sminos-on-events-spike/fsev_openfd.py))

| Operation | Events (path: flags) |
|---|---|
| create + write + close | file: `Created\|Modified\|XattrMod\|IsFile`. XattrMod is the provenance xattr Python's files get. |
| **append via a held-open fd** (os.write, line-buffered file, 5000 lines, fsync, F_FULLFSYNC) | **nothing** |
| close of that fd | `Modified\|IsFile`. The writes are reported now, as one event. |
| open/append/close | `Modified\|IsFile`. Five such appends 50 ms apart gave 5 events. |
| atomic tmp + rename (new dest) | tmp: `Created\|Renamed\|Modified`, dest: `Renamed` |
| atomic rename over an existing dest | tmp as above, and dest: `Renamed` twice |
| rename a→b | a: `Renamed` (plus stale bits), b: `Renamed` |
| unlink | `Removed\|Renamed` (the stale Renamed bit is from the earlier rename) |
| mkdir / rmdir | `Created\|IsDir` / `Created\|Removed\|IsDir` |
| O_CREAT + flock of a lock file | `Created\|IsFile`. flock itself is invisible. |
| create then unlink immediately | one event, `Created\|Removed`. The order cannot be recovered. |
| utime / chmod | `InodeMetaMod` / `InodeMetaMod\|ChangeOwner` |

- **Stale flags.** Every later event on a path still carried `Created` and earlier bits. For example,
  an append 1 s after creation was reported as `Created|Modified`. Flags are therefore hints: always
  `stat` the path.
  - Apple's docs are silent on this. notify-rs #147 ("Sticky Flags", reported by a maintainer) and
    atom/watcher's docs ("OR'ing together the bits") describe the same behavior.
  - Apple DTS (Quinn) on filesystem-dev, 2016: FSEvents "is designed to notify you ... so that you
    can then go look in the file system ... not ... to reconstruct how the file system got into its
    current state". [archive](https://web.archive.org/web/20191215153233/https://lists.apple.com/archives/filesystem-dev/2016/Mar/msg00004.html)
- **Held-open fd → no event until close.** This is structural, not a timing artifact.
  - In XNU `bsd/vfs/vfs_vnops.c` `vn_close()`, `if (flags & FWASWRITTEN) add_fsevent(FSE_CONTENT_MODIFIED, ...)`
    is the only local-filesystem emission of content-modified
    ([apple-oss-distributions/xnu](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/vfs/vfs_vnops.c)).
    The other emission, `create_fsevent_from_kevent` in `vfs_fsevents.c`, serves remote
    filesystems.
  - Apple does not document this. Independent reports: notify-rs #147 and #240 ("this event is only
    raised on file close", still open), and Bun PR #44067 (2026-09), which moved macOS file watches
    to kqueue for this reason.
  - **Consequence:** FSEvents sees appends only from writers that close after each write.
  - Claude Code's transcripts are written that way today. Over 30 s, all 148 live transcript writes
    seen by kqueue were also seen by FSEvents ([spike/dual_live.py](2026-12-13-sminos-on-events-spike/dual_live.py)).
  - `lsof` shows no `.jsonl` held open under `~/.claude/projects` or `~/.claude/sminos`.
  - Even so, this is an undocumented dependency on another program's write pattern.

### 1.2 Latency ([spike/fsev_latency.py](2026-12-13-sminos-on-events-spike/fsev_latency.py))

Each trial is open/append/close, then select() on the pipe until the path's event arrives.

| Condition | n | p50 | p90 | p99 | max | missed |
|---|---|---|---|---|---|---|
| latency=0, quiet machine | 150 | 11.4 ms | 12.2 | 14.0 | 14.1 | 0 |
| latency=0.01 | 150 | 11.4 | 11.9 | 16.0 | 19.7 | 0 |
| latency=0.05 | 150 | 11.6 | 26.5 | 30.3 | 30.7 | 0 |
| latency=0, busier machine (other sessions active) | 150 | 10.2 | 19.0 | 86.9 | 124 | 0 |
| latency=0, 4 unthrottled churn processes **outside** the watched root | 150 | 16.4 | 77.3 | 133 | 142 | 0 |
| latency=0, **fseventsd saturated** (after in-root churn) | 99 | **1017** | **1944** | **2915** | 2915 | 1 of 100 (no event within 3 s) |
| live transcripts, FSEvents arrival after kqueue saw the same write (healthy) | 148 | 11.7 | 15.4 | 30.2 | 30.2 | 0 |

- The floor is about 10–11 ms even at latency 0. The minimum seen was 0.3–1 ms, so the floor is
  fseventsd's own batching, not the stream's latency parameter.
- NoDefer versus defer at latency 0.05 made no difference for spaced writes.

### 1.3 Coalescing and bursts ([spike/fsev_burst.py](2026-12-13-sminos-on-events-spike/fsev_burst.py))

- 200 open/append/close cycles on one file, done in 14 ms, produced 2 events at latency 0 and 1 event
  at latency 0.05. Per-path coalescing is aggressive, so count nothing.
- 2000 new files produced all 2000 distinct paths: 171 callbacks at latency 0, 69 at latency 0.05.
  There were no drop flags.

### 1.4 Heavy churn and dropped events

- **Drops observed in the wild.** A stream on `/` received `MustScanSubDirs|UserDropped` with path `/`
  while fseventsd was loaded: 30 times in 15 s, and 241 times in 10 s. That is how the condition is
  signalled.
  - Per SDK `FSEvents.h`, the client must then rescan the whole watched tree. The dropped event's path
    "might be '/'".
  - Streams scoped to `~/.claude/{projects,sessions,sminos}` saw no drop flags in three 20–30 s
    observations, two of them while fseventsd was loaded.
- **Saturation.** My in-root stress test drove fseventsd to 100–150% CPU and 617 MB RSS. It stayed
  pinned for roughly 15–20 minutes after I stopped the test: started 02:16, still 100% at 02:28,
  0.3–2% by about 02:35.
  - The test was 4–8 unthrottled Python processes appending to and deleting files, far beyond any real
    workload.
  - During that window another session's churn (`manim-master/.claude`, about 900 events/s) was also
    running.
  - The machine-wide event rate when fseventsd was healthy was about 270 events/s
    ([spike/fsev_whole.py](2026-12-13-sminos-on-events-spike/fsev_whole.py)).
  - Takeaway: fseventsd load is driven by total filesystem churn on the machine, which the daemon does
    not control. While fseventsd is pinned, every FSEvents client gets seconds of latency.
  - kqueue, measured inside the same window, stayed at p50 0.18 ms / p99 0.82 ms (section 2.1).
- **watchman's documentation** recommends `sudo pkill -9 -x fseventsd` when it "gets into a bad state".
  It sets `fsevents_latency` to 0.01 and says to raise it on UserDropped.
  [meta.github.io/watchman/docs/troubleshooting](https://meta.github.io/watchman/docs/troubleshooting),
  [docs/config](https://meta.github.io/watchman/docs/config)

### 1.5 Cost

- **Our process** ([spike/fsev_robust.py](2026-12-13-sminos-on-events-spike/fsev_robust.py) `idle`):
  - Loading CoreServices through ctypes: +0.5 MB maxrss. One stream: +0.3 MB.
  - 30 s with a stream on a temp dir plus `~/.claude/sminos` (120 live events): 1.6 ms CPU.
  - Watching all three real trees for 20 s (875 events): 24 ms CPU, about 0.1%.
- **fseventsd A/B** ([spike/fseventsd_ab.py](2026-12-13-sminos-on-events-spike/fseventsd_ab.py)): 3 rounds of 30 s alternating
  without and with a FileEvents stream on all three `~/.claude` trees.
  - fseventsd used 1.1–3.4% CPU without our stream and 1.4–2.9% with it.
  - **There is no measurable effect from adding a stream.** fseventsd's cost is the machine's churn,
    not its client count.

### 1.6 GIL and thread safety

- **Busy thread.** With a pure-Python busy thread holding the GIL (5 ms switch interval), callback
  delivery went to p50 12.8 ms / p90 22.4 / max 63 ms, against about 11 ms without it. The callback
  needs the GIL; keep it tiny.
- **Close under churn.** 40 create/close cycles under concurrent churn: no failures.
- **Hazard found and fixed: crash at exit.**
  - If the interpreter finalizes while the dispatch thread is inside the Python callback, CPython's
    `PyThread_exit_thread` calls `pthread_exit` on the libdispatch worker. libdispatch traps on that:
    `EXC_BREAKPOINT`, SIGKILL, exit 137.
  - This happened in 3 of 30 runs with no close and 4 of 30 runs with close.
  - Fix: after `FSEventStreamStop` and `FSEventStreamInvalidate`, call
    `dispatch_sync_f(queue, NULL, free)`. `free(NULL)` is a no-op with the right C signature. ctypes
    drops the GIL during that call, so an in-flight callback can finish.
  - With the fix: 0 of 40 runs crashed. The fix is in `fsev.py` `close()`.
  - A daemon must call `close()` before exit, for example from its shutdown path or `atexit`.
  - I removed the seven crash reports these runs left in `~/Library/Logs/DiagnosticReports`.

## 2. kqueue on macOS ([spike/kq_semantics.py](2026-12-13-sminos-on-events-spike/kq_semantics.py), [spike/kq_fdcost.py](2026-12-13-sminos-on-events-spike/kq_fdcost.py))

### 2.1 What is reported (EV_CLEAR, fds opened with `os.O_EVTONLY`)

| Operation | Directory fd | File fd |
|---|---|---|
| append via held-open fd | – | `WRITE\|EXTEND` in 0.05 ms |
| append via open/append/close | – | `WRITE\|EXTEND` in 0.3 ms |
| create file in dir | `WRITE` | – |
| mkdir in dir | `WRITE\|LINK` | – |
| file created in a **subdirectory** | nothing (non-recursive), unless the subdir has its own fd | – |
| append to an unwatched file in a watched dir | **nothing** | – |
| rename a→b | `WRITE` | a's fd: `RENAME` |
| atomic tmp+rename onto a watched file | `WRITE` | old inode's fd: `DELETE`. The fd now refers to the replaced inode; reopen the path. |
| unlink | `WRITE` | `DELETE\|LINK` |
| chmod dir | `ATTRIB` | – |

- **Latency.** Single events took 0.03–0.7 ms.
- **Loop latency.** Through the waiter loop, open/append/close to event over 300 trials was
  p50 0.178 ms, p99 0.817, max 2.06. This was measured at about 02:27, while fseventsd was pinned
  at 100%: kqueue does not depend on it.
- **What a directory fd does and does not report.** It tells you that the entry list changed, not
  which entry, so list that one directory and diff it. It tells you nothing about writes to files
  inside, which need one fd per file.

### 2.2 fd cost

- **Measured cost.** Opening and registering existing files under `~/.claude/projects` (read-only)
  costs 23–27 µs per file. 50,000 files took 1.16 s and +1.2 MB RSS. Idle CPU while waiting was
  0.0 ms.
- **Limits that matter:**
  - `kern.maxfilesperproc` is 122,880 and `kern.maxfiles` is 245,760.
  - `launchctl limit maxfiles` gives a default soft limit of **256** for launchd-started processes. A
    daemon must raise it with `resource.setrlimit` (the hard limit is unlimited).
  - Each fd pins a vnode. `kern.maxvnodes` is 263,168, and `num_vnodes` already sits at that cap.
- **Tree sizes (counted read-only):**
  - `~/.claude/projects`: 132,661 files, 6,077 directories, 75 GB, 435 project dirs, depth up to 16.
  - `~/.claude/sminos`: 12,387 files.
  - `~/.claude/sessions`: 52 files.
- **Per-file kqueue over the whole projects tree is impossible.** It exceeds the per-process fd cap
  and would pin half the vnode cache. A **bounded live set** is cheap: live sessions' transcripts,
  their `subagents/` directories, the sessions directory, and the owned project directories, which
  comes to a few hundred fds. So is a per-directory watch of the whole tree, at about 6.1k fds.
- **What other libraries say.** Go fsnotify's README: "kqueue requires opening a file descriptor for
  every file that's being watched". watchdog's README: kqueue "is not a very scalable way to
  monitor".

### 2.3 EVFILT_PROC, EVFILT_TIMER and sockets in the same kqueue

- **Non-child exit.** For a pid that is not our child (a `sleep` reparented to launchd), `NOTE_EXIT`
  arrived 0.57–3.4 ms after SIGTERM, across three runs. That time includes signal delivery and
  teardown.
- **Other users' processes.** Registration succeeded on pid 1 (launchd, root), on fseventsd (root),
  and on WindowServer (`_windowserver`). A nonexistent pid fails at registration with
  `ESRCH (ProcessLookupError)`. Treat that as "already exited".
  - Per `man kqueue`: "If a process can normally see another process, it can attach an event to it."
    `NOTE_EXITSTATUS` is for children only.
- **Timers.**
  - `EVFILT_TIMER` with 150 ms fired at 153.5 ms.
  - A heap-driven kevent timeout of 50 ms fired at 51.4 ms.
  - One aside: a `time.sleep(0.07)` in another thread woke at 153 ms, apparently coalesced with the
    timer. macOS coalesces timers for background processes. Use `NOTE_CRITICAL` or `NOTE_LEEWAY` only
    if a deadline needs millisecond precision; tens of ms is fine without.
- **Sockets.** A socketpair readable event arrived in 0.03 ms. One `kqueue.control()` call waits on
  all of these.

## 3. Linux: inotify, pidfd, epoll

Measured in the Ubuntu 24.04 container ([spike/inotify_spike.py](2026-12-13-sminos-on-events-spike/inotify_spike.py),
[spike/inotify_overflow.py](2026-12-13-sminos-on-events-spike/inotify_overflow.py), [spike/waiter_test.py](2026-12-13-sminos-on-events-spike/waiter_test.py)).

### 3.1 inotify semantics (ctypes `inotify_init1(IN_NONBLOCK|IN_CLOEXEC)`, fd in `selectors`)

| Operation | Events on the directory watch |
|---|---|
| create + write + close | `CREATE`, `MODIFY`, `CLOSE_WRITE` (name = file) |
| append via held-open fd | `MODIFY` in 0.38 ms. **Unlike FSEvents, it is reported at write time.** |
| open/append/close | `MODIFY`, `CLOSE_WRITE` |
| atomic tmp+rename | tmp `CREATE`/`MODIFY`/`CLOSE_WRITE`/`MOVED_FROM`, dest `MOVED_TO` (paired by cookie) |
| mkdir | `CREATE\|ISDIR` |
| file created in a new subdirectory | **nothing** until the subdir gets its own watch (non-recursive) |
| rename / unlink / chmod | `MOVED_FROM`+`MOVED_TO` / `DELETE` / `ATTRIB` |

- **A directory watch reports its children's writes by name.** One watch per directory therefore
  covers both discovery and appends. Files need no watch of their own, unlike kqueue.
- **Latency over 200 trials:**
  - held-open fd: p50 0.109 ms, p99 0.75
  - open/append/close: p50 0.218, p99 0.71
  - through the waiter loop: p50 0.155, p99 0.49 on Python 3.12; p50 0.138, p99 0.65 on 3.10
- **Overflow.**
  - Leaving 16,884 distinct events unread gave back 16,384 events plus one `IN_Q_OVERFLOW` with
    wd = −1.
  - 1,000 unread identical appends to one file came back as **one** event. The kernel merges an event
    identical to the queue tail.
  - inotify(7): "Events in excess of this limit are dropped, but an IN_Q_OVERFLOW event is always
    generated", and an application "can't use inotify to reliably count file events".
    [man7.org inotify(7)](https://man7.org/linux/man-pages/man7/inotify.7.html)
- **Watch cost.** 5,000 directory watches took 15.3 ms, all on one fd.

### 3.2 Limits ([kernel source](https://github.com/torvalds/linux/blob/master/fs/notify/inotify/inotify_user.c), [commit 92890123749b](https://github.com/torvalds/linux/commit/92890123749bafc317bbfacbe0a62ce08d78efb7))

- **Defaults from the kernel source:**
  - `max_queued_events` 16384, `max_user_instances` 128.
  - `max_user_watches` = clamp(1% of RAM / `INOTIFY_WATCH_COST`, 8192, 1048576), since 5.11 and
    backported to 5.10-stable. The cost is one mark plus two `struct inode`, because each watch pins
    the inode.
  - My estimate: about 30k on a 4 GB box, and the 8,192 floor on about 1 GB. A 64-bit box needs about
    128 GB to reach the cap.
- **The VM's value.** The VM showed 1048576. That value comes from lima's provisioning
  (`sysctl -w fs.inotify.max_user_watches=1048576` in `/mnt/lima-cidata`), not the kernel default. A
  plain Ubuntu cloud box gets the formula's value.
- **Watches needed.** A per-directory watch of a projects tree like this Mac's needs about 6.1k
  watches. That fits everywhere above about 1 GB of RAM but grows with the tree. Read
  `/proc/sys/fs/inotify/max_user_watches` at startup and treat `ENOSPC` from `inotify_add_watch` as
  "degrade to the live set plus a polling backstop", which is what watchman's "poison" state is.
- **The race on new directories.** inotify(7) says "by the time you create a watch for the new
  subdirectory, new files ... may already exist inside". Scan a directory immediately after adding
  its watch.

### 3.3 Process exits

- **Measured.** A pidfd of a non-child (reparented) became readable 0.056 ms after kill in the spike
  and 0.17 ms through the waiter. As uid 65534, `os.pidfd_open(1)` on root's init succeeded.
- **Sources.**
  - pidfd_open(2): Linux 5.3. The fd "indicate[s] ... readable (EPOLLIN)" when the process becomes a
    zombie. [man7](https://man7.org/linux/man-pages/man2/pidfd_open.2.html)
  - The kernel's `pidfd_open` performs no credential check (kernel/pid.c), so it works for any pid
    visible in the namespace.
  - CPython has had `os.pidfd_open` since 3.9.
  - `waitid(P_PIDFD)` is for children only, but polling the fd needs no wait.
- **Fallback for kernels before 5.3**: a coarse `os.kill(pid, 0)` poll. That is not needed on current
  Ubuntu.

### 3.4 fanotify

fanotify is not a replacement for a non-root daemon. `FAN_MARK_FILESYSTEM` and `FAN_MARK_MOUNT`
need `CAP_SYS_ADMIN`. Unprivileged fanotify (5.13+) allows only inode marks, which is per-directory
like inotify with more complexity.
[fanotify_init(2)](https://man7.org/linux/man-pages/man2/fanotify_init.2.html),
[fanotify_mark(2)](https://man7.org/linux/man-pages/man2/fanotify_mark.2.html)

## 4. Correctness: what a robust design must do on each platform

| Hazard | macOS | Linux | Design response |
|---|---|---|---|
| Lost events | FSEvents: `MustScanSubDirs` with `UserDropped`/`KernelDropped`, path possibly `/` (observed). kqueue does not drop; EV_CLEAR only merges. | `IN_Q_OVERFLOW` with wd = −1 (measured) | Rescan every tracked root on that signal. |
| Coalescing / counting | FSEvents merges per path and its flags are sticky; kqueue EV_CLEAR merges until read | identical events merged at the queue tail | An event means "look here". Re-read state; never count events. |
| Appends | FSEvents only at close; kqueue at write | IN_MODIFY at write | Tail by `(dev, ino)` and offset: on a write hint, read from the offset to EOF. Size below the offset or a new inode means replaced or truncated, so restart. |
| Atomic saves (tmp + rename) | dir `WRITE`; a watched file's fd gets `DELETE` and is stale | `MOVED_FROM`/`MOVED_TO` cookie pair; a file-level watch would follow the old inode | Watch directories. Re-open by path on rename or delete (Go fsnotify README: "Watch the parent directory"). |
| New subdirectory or file before the watch exists | kqueue dir fds and inotify are both non-recursive | same | After adding a watch, scan that directory. After registering a file fd, read to EOF at once. watchdog's `_recursive_simulate` does exactly this. |
| Pid reuse | the pid may be reused between reading a session record and registering | same | Compare the process start time when registering. Session records carry `procStart`. |
| Already-exited pid | `ESRCH` at kevent registration | `ProcessLookupError` from `pidfd_open` | Treat as exited. |
| Network filesystems | FSEvents/kqueue see only local changes (`man kqueue` BUGS) | inotify(7): "does not catch remote events ... Applications must fall back to polling" | Detect the filesystem type and poll those roots. watchman refuses nfs/cifs/smb; watchdog, fsnotify and notify all need an explicit polling watcher. `~/.claude` is local on both targets. |
| Restart gap | FSEvents can replay from an event id, but watchman turned `fsevents_try_resync` off by default in Dec 2021 ("possible undiagnosed correctness issues") | none | Full scan at startup; don't rely on replay. |
| Watcher unhealthy (fseventsd saturated, ENOSPC) | measured: seconds of latency | ENOSPC on add_watch | A slow periodic reconciliation pass, such as stat'ing only the tracked set every 30–60 s, bounds the damage. Cookie files (watchman writes a file and waits to see it come back) prove the stream is live when that matters. |

Established practice, from the sources' code or docs, fetched 2026-12-13. Credibility is high:
mature projects' own source and docs.
- **watchman:**
  - Recrawls on `UserDropped`/`KernelDropped`/`MustScanSubDirs` and on `IN_Q_OVERFLOW`
    (`watcher/fsevents.cpp`, `watcher/inotify.cpp`).
  - Defaults to plain FSEvents on macOS. An opt-in "split" watcher uses kqueue for the root and its
    files and FSEvents for subdirectories, which "significantly reduce[s] the number of UserDropped
    events".
  - Uses a 20 ms settle and cookie files.
- **Python watchdog:**
  - The FSEvents backend is a C extension using the deprecated run-loop API. It falls back to kqueue
    and then to polling.
  - The inotify backend reconciles the tree on overflow and auto-adds watches for new subdirectories,
    with a simulated walk.
- **Go fsnotify:**
  - No recursion and no FSEvents: kqueue with one fd per file.
  - `ErrEventOverflow` on inotify.
- **Rust notify:**
  - FSEvents by default on macOS (kqueue behind a feature flag).
  - Maps drops and overflow to `Flag::Rescan`, with `need_rescan()` meaning "assume any file or folder
    might have been modified".
  - Its debouncer stitches renames using file IDs.

## 5. Recommendation

### (a) Trees the daemon owns (`~/.claude/sminos`: logs, thread records, locks)

- **macOS: kqueue.**
  - One `O_EVTONLY` fd per directory that matters: the project dirs, `log/`, and record dirs, about
    300 for 150 projects. Plus one fd per log file being tailed.
  - Raise `RLIMIT_NOFILE` from launchd's 256.
  - Rationale:
    - p50 0.18 ms, independent of fseventsd health (measured while it was pinned).
    - Sees appends even through held-open fds, so the writers' I/O pattern stays free.
    - Exact file identity.
- **Linux: inotify, one watch per directory.** Children's appends arrive by name, so no file watches
  are needed. p50 0.14–0.22 ms.
- **Better than either, for writes the daemon or its peers make on the same host: a direct poke over
  the daemon's socket after the write.** The filesystem event then becomes the backstop rather than
  the signal. This is optional; kqueue and inotify alone meet the tens-of-ms target with a margin of
  about 100×.

### (b) The other program's trees (`~/.claude/projects/**`, `~/.claude/sessions/`)

- **Linux: inotify watches on every directory in the projects tree** (about 6.1k today) plus
  `sessions/`.
  - This covers both discovery of new transcripts and appends, at sub-ms latency.
  - Check `max_user_watches` against the directory count at startup.
  - On `ENOSPC`, fall back to watching the live set only (below) plus a slow sweep.
- **macOS: kqueue for the live set, plus one FSEvents stream for discovery and backstop.**
  - **Hot path, kqueue:**
    - one fd on `~/.claude/sessions/`; records are rewritten in place, and the fd shows `WRITE` on
      create and delete
    - one fd per live session record
    - per live session: its transcript file fd plus its `<sessionId>/` and `subagents/` directory fds
  - That is a few hundred fds at most, at sub-ms latency, unaffected by fseventsd, and not dependent
    on the writer closing after each append.
  - **Discovery and backstop: one FSEvents stream** on `~/.claude/projects` (and `sessions/`) with
    `FileEvents`, latency about 0.01.
    - It costs no fds and covers the 75 GB, 6k-directory tree.
    - It has no measurable fseventsd cost and about 0.1% of our CPU under live traffic.
    - It catches transcripts the live-set logic didn't predict, such as a writer with no session
      record, or a layout change.
    - Rescan the tree on `MustScanSubDirs` or drop flags.
  - Its known weaknesses are close-only content events and seconds of latency when fseventsd is
    saturated. Both only delay discovery; the hot files are on kqueue.
  - **Simpler alternative if FSEvents is unwanted:** kqueue directory fds over the whole projects tree
    (about 6.1k fds, ~150 ms to set up). That is the same per-directory code path as Linux, but it
    costs 6k pinned vnodes and needs the fd limit raised.
  - Prefer FSEvents for discovery unless the ctypes CoreServices binding is judged too risky. Its one
    observed hazard is the exit-time crash, which is fixed.

### (c) Process exits

- **macOS:** `EVFILT_PROC` / `NOTE_EXIT` on the same kqueue. It works for non-child and other-user
  pids and fired in under 3.5 ms.
- **Linux:** `os.pidfd_open(pid)` registered in the same epoll. It works unprivileged on any visible
  pid and fired in under 0.2 ms. A `kill(pid, 0)` poll is the fallback for kernels before 5.3.
- **Both:** verify the process start time at registration to defeat pid reuse, and treat a
  registration failure for a gone pid as an exit.

### The abstraction ([spike/waiter.py](2026-12-13-sminos-on-events-spike/waiter.py), tested on macOS and Linux with 3.10–3.12)

**One waiter thread, one kernel queue:**
- kqueue on macOS; `selectors.DefaultSelector` (epoll) holding one inotify fd on Linux.
- Pids, sockets and the optional FSEvents self-pipe go into the same queue.
- Deadlines are a heap that sets the wait timeout.

**API:**
`watch_dir(path)`, `watch_file(path)`, `unwatch(path)`, `watch_pid(pid)`, `add_reader(sock)`,
`call_at(deadline, token)`, `wait(timeout) -> [events]`.

**Events are normalized to hints:**
- `("dir", path, name|None)`: rescan this directory. The name is known on Linux; it is None on macOS.
- `("file", path, "write"|"gone")`: content may have grown, or the file was deleted, renamed or
  replaced.
- `("pid", pid, None)`: the process exited.
- `("timer", token, None)`: the deadline was reached.
- `("read", obj, None)`: a registered socket or fd is readable.
- `("overflow", None, None)`: events were lost; rescan everything tracked.

**Consumer:**
- The consumer is platform-independent and owns all correctness. It tails by `(dev, ino, offset)`,
  diffs directory listings, scans after each new watch, rescans on overflow or drop, and runs a slow
  reconciliation pass.
- The platform difference reduces to one rule: on macOS the consumer calls `watch_file` for files it
  tails, while on Linux the directory watch already covers them. In the prototype, `watch_file` on
  Linux maps to watching the parent directory.

**Measured through this loop:**

| | open/append/close → event p50 | p99 | idle CPU per 5 s wait |
|---|---|---|---|
| macOS (kqueue) | 0.178 ms | 0.817 ms | 0.03 ms |
| Linux (inotify) | 0.155 ms | 0.489 ms | 0.08 ms |

pid-exit, socket and timer events arrive through the same `wait()`.

### Not recommended

- **A compiled helper.** Nothing needs it: kqueue and pidfd are stdlib, inotify and FSEvents are short
  ctypes bindings, and every latency target is met by 1–2 orders of magnitude.
- **fanotify.** It needs root for whole-tree marks.
- **Per-file kqueue across the whole projects tree.** That exceeds the fd and vnode limits.

## Caveats and what is not verified

- **The Linux numbers come from a VM.** They were measured on the colima VM, kernel 6.8, on the
  container's overlay filesystem, not on a real cloud box. Real boxes' `max_user_watches` follows the
  RAM formula, unlike the VM's provisioned value.
- **I did not test whether every transcript writer has a `~/.claude/sessions` record**, for example
  headless or `-p` runs. The FSEvents discovery stream on macOS and the full-tree inotify on Linux
  exist so the design doesn't depend on that.
- **The fseventsd saturation was triggered by my own deliberately pathological test.** Whether this
  machine's earlier high-CPU episodes have the same cause, churn from other sessions such as worktree
  checkouts, is a plausible reading, not established. Machine-wide churn of about 900 events/s from
  another session's `.claude` directory was present during the episode.
- **Network filesystems** were not tested; the behavior there is from documentation only.
