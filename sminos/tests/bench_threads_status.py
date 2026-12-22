#!/usr/bin/env python3
"""The threads status producer's cost in a real `daemon run` (M10 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md, its Cost item): the loop thread's CPU in the producer's
runs (the loop's `spawned.cpuMs` figure) over a quiet window of beats, then per fact-driven recompute (a thread's say
to its spawner), at S spawners of T threads each in one project whose members hold E events each.

The spawners are live `sleep`s with engine records (test_threads.Machine's rig); the threads are log rows with no
process: local ones (this machine's writer), or with M10_REMOTE=1 a thread on machine `mini` each (its joined and
state written under its machine's writer, as a mirror or the hub writes them), which the beat recomputes.
BENCH_SCRIPTS names another scripts directory for the daemon (a commit's, to compare); M10_PROFILE=1 profiles the
daemon for 45 s instead (sminos daemon profile) and copies the dump beside $OUT or this file.
On the owner's Mac: within its bench rule (a few spawners, under its load bar); bigger on a GitHub runner
(sminos/tests/bench-matrix.json). Synthetic data only.
usage: bench_threads_status.py [S] [T] [E] [window s]"""
import json, os, sys, time, uuid
tests = os.path.dirname(os.path.realpath(__file__))
S = int(sys.argv[1]) if len(sys.argv) > 1 else 10
T = int(sys.argv[2]) if len(sys.argv) > 2 else 10
E = int(sys.argv[3]) if len(sys.argv) > 3 else 200
WINDOW = float(sys.argv[4]) if len(sys.argv) > 4 else 120
sys.path.insert(0, tests)
sys.argv = sys.argv[:1]
import unittest
import test_threads_status as R
sminos = R.sminos

class Bench(R.Rig):
    extra = {"SMINOS_THREADS_MARK_EVERY": "20", "SMINOS_WAITER_INJECT": "1"}

    def figures(self):
        """The loop's figures as of now (a pass asked, which writes the status file: test_thin's way)."""
        st = os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")
        before = os.stat(st).st_mtime_ns
        sminos.sibling_module("sminos_projection").send_inject("sweep")
        R.wait_for(lambda: os.stat(st).st_mtime_ns != before, 10)
        return self.loop_figures().get("spawned", {})

    def test_beat(self):
        spawners, threads = [], []
        for i in range(S):
            sid, _ = self.live(name="lead%d" % i)
            self.transcript(sid)
            spawners.append(sid)
        self.reconcile()
        for i, sid in enumerate(spawners):
            for j in range(T):
                # A thread no process holds now (no `sleep` of its own): a member row from its log alone.
                t = str(uuid.uuid4())
                if os.environ.get("M10_REMOTE"):
                    # A thread on another machine: its log rows as they arrive here, under its machine's writer.
                    self.remote_events("mini", t, [dict(self.old_joined(t, alias="w%d-%d" % (i, j)), machine="mini"),
                                                   {"kind": "state", "state": "working"}])
                else:
                    self.transcript(t)
                    self.write_own(t, [self.old_joined(t, alias="w%d-%d" % (i, j))])
                threads.append((sid, t))
        all_ = spawners + [t for _, t in threads]
        for k, sid in enumerate(all_):   # history: states and says, as a long-lived project holds
            # Each session's own writer: a thread on another machine writes under that machine's.
            w = "mini/%s" % sid if os.environ.get("M10_REMOTE") and k >= S else sminos.writer_id(sid)
            path = sminos.writer_path(self.p, w)
            with open(path) as f:
                seq = max(json.loads(x)["seq"] for x in f if x.strip())
            with open(path, "a") as f:
                for n in range(E):
                    seq += 1
                    e = {"kind": "say", "from": "x", "to": [{"session": all_[(k + n) % len(all_)], "alias": "y"}],
                         "text": "hello " * 20} if n % 10 == 0 else {"kind": "state", "state": "idle"}
                    f.write(json.dumps({"ts": "2026-12-01T00:%02d:%02d.%03dZ" % (n // 60 % 60, n % 60, k % 1000),
                                        "writer": w, "seq": seq, "session": sid, **e}) + "\n")
        for sid, t in threads:
            self.spawn(sid, t, alias="t" + t[:4], machine="mini" if os.environ.get("M10_REMOTE") else None)
        for _ in range(50):   # others' requests, in the store too
            self.spawn(str(uuid.uuid4()), str(uuid.uuid4()))
        if os.environ.get("BENCH_SCRIPTS"):
            import test_loop
            from unittest import mock
            with mock.patch.object(test_loop, "CLI", os.path.join(os.environ["BENCH_SCRIPTS"], "sminos.py")):
                self.start_daemon()
        else:
            self.start_daemon()
        self.assertTrue(R.wait_for(lambda: all(self.file(s) for s in spawners), 120), self.daemon_log())
        time.sleep(25)
        if os.environ.get("M10_PROFILE"):
            r = R.subprocess.run([sys.executable, "-B", R.CLI, "daemon", "profile", "--of", "run", "--seconds", "45"],
                                 capture_output=True, text=True, timeout=200)
            print(r.stdout[-6000:], r.stderr[-2000:])
            import glob, pstats
            prof = sorted(glob.glob(os.path.join(os.environ["SMINOS_HOME"], "daemon", "profile-run-*.prof")))[-1]
            import shutil; shutil.copy(prof, os.path.join(os.environ.get("OUT") or tests, "threads-status.prof"))
            pstats.Stats(prof).sort_stats("cumulative").print_stats("sminos_threads_status|sminos_spawned|view_parts|sync|_member\\b", 40)
            return
        f0, t0 = self.figures(), time.time()
        time.sleep(WINDOW)
        f1, t1 = self.figures(), time.time()
        cpu = f1["cpuMs"] - f0["cpuMs"]
        beats = f1["marks"] - f0["marks"]
        # A recompute a fact drives: a say from one thread to its spawner, N times, spaced past a slice.
        N = 20
        g0 = self.figures()
        for n in range(N):
            self.append_say(threads[0][1], threads[0][0], "report %d" % n) if not os.environ.get("M10_REMOTE") else \
                self.remote_events("mini", threads[0][1], [{"kind": "say", "from": "w", "to": [{"session": threads[0][0]}],
                                                            "text": "report %d" % n}])
            time.sleep(0.5)
        g1 = self.figures()
        print("\nfact-driven: %d changes, producer CPU %.1f ms = %.2f ms per change; computed %d" % (
            N, g1["cpuMs"] - g0["cpuMs"], (g1["cpuMs"] - g0["cpuMs"]) / N, g1["computed"] - g0["computed"]))
        print("\nload %s | S=%d T=%d E=%d | window %.0f s: producer CPU %.1f ms over %d beats = %.2f ms/beat, "
              "%.4f%% of a core; computed %d, writes %d, lastMs %s, remote %s" % (
                  os.getloadavg(), S, T, E, t1 - t0, cpu, beats,
                  cpu / max(beats, 1), cpu / 1000 / (t1 - t0) * 100, f1["computed"] - f0["computed"],
                  f1["writes"] - f0["writes"], f1["lastMs"], bool(os.environ.get("M10_REMOTE"))))
        by = {k: f1["by"].get(k, 0) - f0["by"].get(k, 0) for k in set(f1["by"]) | set(f0["by"])}
        print("owed in the window, by reason (overlapping: one computation can answer several): %s" % ", ".join("%s %d" % kv for kv in sorted(by.items()) if kv[1]))

unittest.main(defaultTest="Bench", verbosity=1)
