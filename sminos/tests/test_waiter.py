#!/usr/bin/env python3
"""The waiter's kernel queue (sminos_waiter) and the poke datagram
(sminos_poke), M1 of docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md.
The same cases on macOS (kqueue) and Linux (inotify, pidfd, epoll): the
hints each write gives, a process that is not a child exiting, deadlines,
readers, the injection hooks; a poke's shape, the rules a reader keeps, and
a writer never blocked or failed by one.
Hermetic: its own HOME and SMINOS_HOME under /tmp.
Run: python3 -B sminos/tests/test_waiter.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "sminos" / "scripts"
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smw.", dir="/tmp"))
for var in ("SMINOS_RL10", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"))
sys.path.insert(0, str(SCRIPTS))

import sminos  # noqa: E402
import sminos_poke as poke  # noqa: E402
import sminos_waiter as W  # noqa: E402


def collect(w, until, seconds=1.0):
    """Hints until `until(hints)` holds or `seconds` pass."""
    got, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        got += w.wait(max(0.0, end - time.monotonic()))
        if until(got):
            break
    return got


def orphan():
    """A process that is not this one's child (its parent exited): its pid."""
    out = subprocess.run(["/bin/sh", "-c", "sleep 30 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True)
    return int(out.stdout)


class WaiterTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=BASE)
        self.w = W.Waiter()

    def tearDown(self):
        self.w.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_a_file_created_in_a_watched_directory_is_a_dir_hint(self):
        self.w.watch_dir(self.dir)
        open(os.path.join(self.dir, "a.jsonl"), "w").close()
        got = collect(self.w, lambda hs: any(h[0] == "dir" for h in hs))
        hint = next(h for h in got if h[0] == "dir")
        self.assertEqual(hint[1], self.dir)
        self.assertIn(hint[2], (None, "a.jsonl"), "the name on Linux, none on macOS")

    def test_an_append_through_a_held_descriptor_is_a_file_hint(self):
        path = os.path.join(self.dir, "w.jsonl")
        f = open(path, "a", buffering=1)
        self.w.watch_dir(self.dir)
        self.w.watch_file(path)
        collect(self.w, lambda hs: False, 0.05)
        f.write("x\n")
        got = collect(self.w, lambda hs: any(h[:2] == ("file", path) for h in hs))
        self.assertIn(("file", path, "write"), got)
        f.close()

    def test_files_need_a_watch_of_their_own_only_on_macos(self):
        self.assertEqual(self.w.files_need_watch, not W.LINUX)
        path = os.path.join(self.dir, "w.jsonl")
        open(path, "w").close()
        self.w.watch_dir(self.dir)
        collect(self.w, lambda hs: False, 0.05)
        with open(path, "a") as f:
            f.write("x\n")
        got = collect(self.w, lambda hs: any(h[0] == "file" for h in hs), 0.3)
        if W.LINUX:
            self.assertIn(("file", path, "write"), got, "a directory's watch reports its files' writes")
        else:
            self.assertFalse([h for h in got if h[0] == "file"], "a directory's descriptor never reports a write")

    def test_an_atomic_replacement_is_said_and_the_path_watched_again_is_the_new_file(self):
        path = os.path.join(self.dir, "seat.json")
        open(path, "w").close()
        self.w.watch_dir(self.dir)
        self.w.watch_file(path)
        tmp = os.path.join(self.dir, ".tmp-1")
        with open(tmp, "w") as f:
            f.write("{}")
        os.replace(tmp, path)
        got = collect(self.w, lambda hs: any(h[0] == "dir" for h in hs) and
                      (W.LINUX or any(h[:2] == ("gone", path) for h in hs)))
        self.assertTrue(any(h[0] == "dir" for h in got), got)
        if not W.LINUX:
            self.assertIn(("gone", path, None), got, "the old file's watch says it is gone")
            self.assertFalse(self.w.watching(path), "and is dropped")

    def test_a_watched_directory_removed_is_gone_once(self):
        sub = os.path.join(self.dir, "log")
        os.mkdir(sub)
        self.w.watch_dir(sub)
        os.rmdir(sub)
        got = collect(self.w, lambda hs: any(h[0] == "gone" for h in hs))
        self.assertEqual([h for h in got if h[0] == "gone"], [("gone", sub, None)])
        self.assertFalse(self.w.watching(sub))

    def test_a_watched_directory_moved_away_is_gone(self):
        sub = os.path.join(self.dir, "log")
        os.mkdir(sub)
        self.w.watch_dir(sub)
        os.rename(sub, sub + ".old")
        got = collect(self.w, lambda hs: any(h[0] == "gone" for h in hs))
        self.assertIn(("gone", sub, None), got)

    def test_a_process_not_ours_exiting_is_a_pid_hint(self):
        pid = orphan()
        self.assertTrue(self.w.watch_pid(pid))
        os.kill(pid, signal.SIGTERM)
        got = collect(self.w, lambda hs: any(h[0] == "pid" for h in hs), 5)
        self.assertIn(("pid", pid, None), got)
        self.assertNotIn(pid, self.w.pids(), "a watch fires once")

    def test_a_pid_already_gone_is_not_watched(self):
        p = subprocess.Popen(["true"])
        p.wait()
        self.assertFalse(self.w.watch_pid(p.pid))

    def test_process_state_tells_a_zombie_from_a_running_process(self):
        p = subprocess.Popen(["sleep", "30"])
        self.assertEqual(W.process_state(p.pid), "running")
        os.kill(p.pid, signal.SIGKILL)
        deadline = time.monotonic() + 5
        while W.process_state(p.pid) != "zombie" and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(W.process_state(p.pid), "zombie", "exited, not reaped")
        p.wait()
        self.assertEqual(W.process_state(p.pid), "gone")

    def test_deadlines_fall_due_in_order_and_a_cancelled_one_never(self):
        now = time.monotonic()
        self.w.call_at(now + 0.10, "b")
        self.w.call_at(now + 0.05, "a")
        self.w.call_at(now + 0.07, "c")
        self.w.cancel("c")
        got = collect(self.w, lambda hs: len(hs) >= 2, 1)
        self.assertEqual([h[1] for h in got], ["a", "b"])
        self.assertGreaterEqual(time.monotonic() - now, 0.1)

    def test_a_token_keeps_its_earlier_deadline(self):
        now = time.monotonic()
        self.w.call_at(now + 0.05, "t")
        self.w.call_at(now + 5, "t")
        self.assertEqual(self.w.due("t"), now + 0.05)
        got = collect(self.w, lambda hs: hs, 1)
        self.assertEqual(got, [("timer", "t", None)])

    def test_a_touch_is_a_hint_after_its_time_moved(self):
        """An older copy's nudge: the file opened and closed, then its time set. A reader quick enough to look between
        the two found nothing changed, and was told nothing more."""
        path = os.path.join(self.dir, "nudge")
        open(path, "w").close()
        self.w.watch_dir(self.dir)
        self.w.watch_file(path)
        with open(path, "a"):
            pass
        while self.w.wait(0.1):
            pass
        os.utime(path, (1, 1))
        self.assertIn(("file", path, "write"), collect(self.w, lambda hs: any(h[0] == "file" for h in hs)))

    def test_a_signal_ends_a_wait_whichever_thread_took_it(self):
        """One another thread takes interrupts nothing in this one, as one that arrives just before the kernel sleeps
        does not: the handler ran only once something else ended the wait, a stopped bridge child's up to a minute on."""
        ran = []
        before = signal.signal(signal.SIGUSR1, lambda *_: ran.append(time.monotonic()))
        self.addCleanup(signal.signal, signal.SIGUSR1, before)
        w = W.Waiter()
        w.wake_on_signals()
        sent = []

        def send():
            time.sleep(0.2)
            sent.append(time.monotonic())
            signal.pthread_kill(threading.get_ident(), signal.SIGUSR1)
            time.sleep(0.5)
        t = threading.Thread(target=send)
        t.start()
        w.wait(10)
        t.join()
        self.assertEqual(len(ran), 1)
        self.assertLess(ran[0] - sent[0], 2.0)
        w.close()
        self.assertEqual(signal.set_wakeup_fd(-1), -1, "put back as it was")

    def test_a_reader_and_a_wake_end_a_wait(self):
        a, b = socket.socketpair()
        self.w.add_reader(a.fileno(), "sock")
        b.send(b"x")
        self.assertEqual(collect(self.w, lambda hs: hs, 1), [("read", "sock", None)])
        a.recv(1)
        self.w.remove_reader(a.fileno())
        t = time.monotonic()
        self.w.wake()
        self.assertEqual(self.w.wait(5), [])
        self.assertLess(time.monotonic() - t, 1)
        a.close()
        b.close()

    def test_an_injected_overflow_is_said_as_the_kernel_says_one(self):
        self.w.inject_overflow()
        self.assertIn(("overflow", None, None), collect(self.w, lambda hs: hs, 1))

    def test_deaf_drops_file_hints_and_nothing_else(self):
        self.w.watch_dir(self.dir)
        self.w.inject_deaf(0.5)
        open(os.path.join(self.dir, "x"), "w").close()
        self.w.call_at(time.monotonic() + 0.1, "t")
        got = collect(self.w, lambda hs: any(h[0] == "timer" for h in hs), 1)
        self.assertEqual(got, [("timer", "t", None)])

    def test_an_idle_wait_costs_nothing(self):
        self.w.watch_dir(self.dir)
        c = time.process_time()
        self.w.wait(0.5)
        self.assertLess(time.process_time() - c, 0.02)

    @unittest.skipUnless(W.LINUX, "epoll's registration of a pidfd")
    def test_a_pidfd_epoll_refused_is_not_watched(self):
        import errno
        p = subprocess.Popen(["sleep", "30"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        real = self.w.sel.register

        def refused(*a, **k):
            raise OSError(errno.ENOSPC, "No space left on device")
        self.w.sel.register = refused
        with self.assertRaises(OSError):
            self.w.watch_pid(p.pid)
        self.w.sel.register = real
        self.assertFalse(self.w.watching_pid(p.pid), "published only once registered")
        self.assertTrue(self.w.watch_pid(p.pid))

    @unittest.skipUnless(W.LINUX, "inotify's overflow")
    def test_a_real_inotify_overflow_is_said(self):
        self.w.watch_dir(self.dir)
        for i in range(17000):
            open(os.path.join(self.dir, "f%d" % i), "w").close()
        self.assertIn(("overflow", None, None), self.w.wait(1))


class OwnFileTest(unittest.TestCase):
    """A file watched alone (watch_own_file, M5's bridge child: its own
    session record while a dialog is drawn): its in-place writes and its
    replacement said on both platforms; a lazy waiter holds no inotify
    instance but while such a watch stands."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=BASE)
        self.w = W.Waiter(lazy_inotify=True)

    def tearDown(self):
        self.w.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_an_in_place_write_and_a_replacement_are_said(self):
        path = os.path.join(self.dir, "123.json")
        with open(path, "w") as f:
            f.write('{"status": "busy"}')
        self.w.watch_own_file(path)
        with open(path, "r+") as f:
            f.write('{"status": "wait"}')
        got = collect(self.w, lambda hs: ("file", path, "write") in hs)
        self.assertIn(("file", path, "write"), got, "an in-place rewrite is a file hint")
        tmp = os.path.join(self.dir, ".t")
        with open(tmp, "w") as f:
            f.write("{}")
        os.replace(tmp, path)
        got = collect(self.w, lambda hs: ("gone", path, None) in hs)
        self.assertIn(("gone", path, None), got, "a replacement says the watched file is gone")
        self.assertFalse(self.w.watching(path), "and its watch is dropped: the path is another file")
        self.w.watch_own_file(path)
        with open(path, "a") as f:
            f.write(" ")
        got = collect(self.w, lambda hs: ("file", path, "write") in hs)
        self.assertIn(("file", path, "write"), got, "the path watched again is the new file")
        os.unlink(path)   # the lazy instance's last watch ends inside the buffer being read (Linux)
        got = collect(self.w, lambda hs: ("gone", path, None) in hs)
        self.assertIn(("gone", path, None), got, "a removal says it too, and the waiter goes on")
        self.assertEqual(self.w.wait(0), [])

    def test_a_lazy_waiter_holds_no_instance_at_idle(self):
        if not W.LINUX:
            self.skipTest("inotify instances are Linux's")
        self.assertEqual(self.w.counts()["instances"], 0, "none before a watch")
        path = os.path.join(self.dir, "1.json")
        open(path, "w").close()
        self.w.watch_own_file(path)
        self.assertEqual(self.w.counts()["instances"], 1)
        self.w.unwatch(path)
        self.assertEqual(self.w.counts()["instances"], 0, "closed with its last watch")
        with self.assertRaises(OSError):
            self.w.watch_own_file(os.path.join(self.dir, "missing.json"))
        self.assertEqual(self.w.counts()["instances"], 0, "a watch that failed leaves none")


class PokeTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.join(BASE, "s")
        os.makedirs(self.root, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(poke.poke_dir(self.root), ignore_errors=True)
        poke._LISTENING.clear()

    def test_the_datagram_shape(self):
        d = json.loads(poke.datagram("log", project="p", store="log", writer="m/s", path="projects/p/log/m.s.jsonl",
                                     entity=None))
        self.assertEqual(d, {"v": 1, "kind": "log", "project": "p", "store": "log", "writer": "m/s",
                             "path": "projects/p/log/m.s.jsonl"})
        self.assertEqual(json.loads(poke.datagram("log", writer="x" * 5000)), {"v": 1, "kind": "log"},
                         "past MAX_BYTES, its kind alone")

    def test_a_reader_drops_what_it_cannot_take_and_ignores_what_it_does_not_know(self):
        p = lambda raw: poke.parse(raw if isinstance(raw, bytes) else json.dumps(raw).encode(), self.root)  # noqa: E731
        self.assertIsNone(p(b"not json"))
        self.assertIsNone(p([1]))
        self.assertIsNone(p({"kind": "log"}), "no version")
        self.assertIsNone(p({"v": "1", "kind": "log"}))
        self.assertIsNone(p({"v": 2, "kind": "log"}), "a newer protocol")
        self.assertEqual(p({"v": 1, "kind": "later", "new": True}), {"v": 1, "kind": "later", "new": True})
        got = p({"v": 1, "kind": "seat", "path": "a.json"})
        self.assertEqual(got["path"], os.path.join(self.root, "a.json"))
        for bad in ("../x.json", "/etc/passwd", "projects/../../x", ""):
            self.assertNotIn("path", p({"v": 1, "kind": "seat", "path": bad}), bad)

    def test_where_a_file_is_tells_its_kind(self):
        c = poke.classify
        self.assertEqual(c("abc.json"), ("seat", {"entity": "abc"}))
        self.assertIsNone(c("abc.reply.json"))
        self.assertEqual(c("session-records/s1.json"), ("session-record", {"entity": "s1"}))
        self.assertEqual(c("threads/t1.json"), ("thread", {"entity": "t1"}))
        self.assertEqual(c("threads/ended/t1.json"), ("thread", {"entity": "t1"}))
        self.assertEqual(c("doors/words/replies/k1.json"), ("words", {"entity": "k1"}))
        self.assertEqual(c("projects/p/log/m.s.jsonl"), ("log", {"project": "p", "store": "log", "writer": "m.s"}))
        self.assertEqual(c("projects/p/host/m.s.jsonl")[1]["store"], "host")
        self.assertIsNone(c("projects/p/daemon.json"))
        self.assertIsNone(c("daemon/nudge"))

    def test_a_listener_hears_every_poke_sent(self):
        lst = poke.Listener("run", root=self.root)
        poke.wrote(os.path.join(self.root, "projects", "p", "log", "m.jsonl"), root=self.root)
        poke.send("nudge", root=self.root)
        time.sleep(0.05)
        got = lst.receive()
        lst.close()
        self.assertEqual([g["kind"] for g in got], ["log", "nudge"])
        self.assertEqual(got[0]["path"], os.path.join(self.root, "projects", "p", "log", "m.jsonl"))
        self.assertEqual(got[0]["pid"], os.getpid())

    def test_no_listener_a_gone_one_and_a_full_buffer_never_block_or_raise(self):
        poke.send("nudge", root=self.root)   # no directory at all
        lst = poke.Listener("run", root=self.root)
        stale = os.path.join(poke.poke_dir(self.root), "old.sock")
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        s.bind(stale)
        s.close()   # its file left behind
        t = time.monotonic()
        for _ in range(20000):   # far past any receive buffer, never read
            poke.send("log", root=self.root, path="projects/p/log/w.jsonl")
        self.assertLess(time.monotonic() - t, 10, "sending never waits on a reader")
        self.assertTrue(lst.receive(), "what fit was kept")
        lst.close()

    def test_this_versions_writers_poke(self):
        """_append, a seat, a session's record, a thread record, a reply in the
        words store and the nudge each send a poke naming what was written."""
        lst = poke.Listener("run", root=self.root)
        import sminos_records as records
        import sminos_threads as threads
        import sminos_words as words
        heard = []
        try:
            sminos.meta_set("seat1", {"alias": "a"})
            heard += lst.receive() or (time.sleep(0.05) or lst.receive())
            self.assertIn(("seat", "seat1"), [(h["kind"], h.get("entity")) for h in heard])
            sid = "11111111-2222-3333-4444-555555555555"
            os.makedirs(records.records_dir(), exist_ok=True)
            sminos._write_record(records.record_path(sid), {"session": sid})   # every record write goes through it
            time.sleep(0.05)
            heard = lst.receive()
            self.assertIn(("session-record", sid), [(h["kind"], h.get("entity")) for h in heard])
            os.makedirs(threads.store_dir(), exist_ok=True)
            threads._write_human("t-1", {"v": 1, "thread": "t-1"}, False)
            time.sleep(0.05)
            self.assertIn(("thread", "t-1"), [(h["kind"], h.get("entity")) for h in lst.receive()])
            sminos.nudge_daemon()
            time.sleep(0.05)
            self.assertIn("nudge", [h["kind"] for h in lst.receive()])
            d = words.replies_dir()
            os.makedirs(d, exist_ok=True)
            words._durable(os.path.join(d, "k1.json"), {"k": 1})
            time.sleep(0.05)
            self.assertIn(("words", "k1"), [(h["kind"], h.get("entity")) for h in lst.receive()])
        finally:
            lst.close()


class AppendPokeTest(unittest.TestCase):
    def test_an_append_pokes_its_writer_file(self):
        root = os.path.join(BASE, "s")
        lst = poke.Listener("run", root=root)
        try:
            project = sminos.make_project("6e000004-0000-4000-8000-000000000009", "pk", "", "", None)
            sminos.project_path(project, "log")
            sminos.log_append(project, "m/s1", "say", text="hi")
            time.sleep(0.05)
            got = [h for h in lst.receive() if h["kind"] == "log"]
            self.assertTrue(got, "the append poked")
            self.assertEqual(got[-1]["project"], project.id)
            self.assertTrue(os.path.exists(got[-1]["path"]), got[-1])
        finally:
            lst.close()


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(BASE, ignore_errors=True)
