#!/usr/bin/env python3
"""`daemon run` reaps the children an image before a restart in place left.

A restart in place (sminos_daemon.restart_in_place) is an exec: the pid
stays, and so do its children, running or exited, while every handle that
would have reaped them goes with the old image. Each restart that came
while the ticket board's settle child had ended unreaped left one zombie
for the life of the pid (30 on one machine in 13 days).

- The children a `daemon run` image finds at its start, exited ones
  reaped at once and running ones once they end, in the loop on the
  projection and in the tick's (SMINOS_DAEMON_LOOP=tick).
- A child this image started is never waited on but by its own handle,
  and one found is waited on by one waiter (wait_unheld), whoever asks:
  the readers of a recorded census or derivation, or the loop.

The settle child reaped as it ends, not at the next ending pass, is
test_board.py's.

Hermetic: test_threads.Machine's temporary HOME and SMINOS_HOME.
Run: python3 -B sminos/tests/test_daemon_children.py
"""
import os.path, runpy  # noqa: E401 — devcloud and the task plugin kept out first, from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import signal
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import BASE, SCRIPTS, Machine, sminos  # noqa: E402
from test_threads_stopped import wait_for  # noqa: E402
import sminos_daemon as daemon  # noqa: E402

CLI = os.path.join(SCRIPTS, "sminos.py")

# The image before a restart in place: two children that have exited, unreaped, and one still running until the
# test makes its gate, then an exec into `daemon run`, the pid kept as restart_in_place keeps it.
LAUNCH = r"""
import json, os, subprocess, sys, time
cli, out, interval, gate = sys.argv[1:5]
ended = [os.posix_spawn("/bin/sh", ["sh", "-c", "exit 3"], dict(os.environ)) for _ in range(2)]
running = os.posix_spawn("/bin/sh", ["sh", "-c", 'while [ ! -e "$1" ]; do sleep 0.05; done', "sh", gate],
                         dict(os.environ))
def zombie(pid):
    return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()[:1] == "Z"
end = time.time() + 30
while time.time() < end and not all(zombie(p) for p in ended):
    time.sleep(0.02)
with open(out, "w") as f:
    json.dump({"ended": ended, "running": running, "zombies": all(zombie(p) for p in ended)}, f)
os.execv(sys.executable, [sys.executable, "-B", cli, "daemon", "run", "--interval", interval])
"""


def gone(pid):
    """Whether no process has this pid: a zombie still has one."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


class Inherited(Machine):
    def setUp(self):
        super().setUp()
        self.gate = os.path.join(self.home, "gate")
        self.addCleanup(lambda: open(self.gate, "a").close())   # the running child ends with the test

    def run_restarted(self, **env):
        out = os.path.join(self.home, "children.json")
        e = {**os.environ, "SMINOS_DERIVE_EVERY": "0", **env}
        if "SMINOS_DAEMON_LOOP" not in env:
            e.pop("SMINOS_DAEMON_LOOP", None)
        with open(os.path.join(self.home, "daemon.out"), "a") as log:
            proc = subprocess.Popen([sys.executable, "-B", "-c", LAUNCH, CLI, out, "0.5", self.gate], env=e,
                                    stdout=log, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop, proc)
        started = "daemon run started (pid %d," % proc.pid
        self.assertTrue(wait_for(lambda: started in self.daemon_log(), 60), self.daemon_log())
        with open(out) as f:
            kids = json.load(f)
        self.assertTrue(kids["zombies"], "the image before the exec left its ended children unreaped")
        return proc, kids

    def stop(self, proc):
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    def daemon_log(self):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon.log")) as f:
                return f.read()
        except OSError:
            return ""

    def check_reaped(self, looping, **env):
        proc, kids = self.run_restarted(**env)
        if looping:   # not the tick's loop it falls back to: the projection's, which reaps between batches
            self.assertTrue(wait_for(lambda: "daemon run on the projection: started" in self.daemon_log(), 30),
                            self.daemon_log())
        said = "daemon run (pid %d): 3 children left by an image before a restart in place, 2 reaped now, the rest " \
               "once they end" % proc.pid
        self.assertTrue(wait_for(lambda: said in self.daemon_log(), 30), self.daemon_log())
        self.assertTrue(all(gone(p) for p in kids["ended"]), "the ended children it inherited are reaped at once")
        self.assertFalse(gone(kids["running"]), "the running one is left running")
        open(self.gate, "a").close()
        self.assertTrue(wait_for(lambda: gone(kids["running"]), 30),
                        "the running one is reaped once it ends: %s" % self.daemon_log())
        self.assertIsNone(proc.poll(), "daemon run goes on: %s" % self.daemon_log())

    def test_the_loop_on_the_projection_reaps_what_it_inherited(self):
        self.check_reaped(True)

    def test_the_ticks_loop_reaps_what_it_inherited(self):
        self.check_reaped(False, SMINOS_DAEMON_LOOP="tick")


class OneWaiter(unittest.TestCase):
    """wait_unheld in this test process, as `daemon run` has it once it read its children."""

    def setUp(self):
        self.addCleanup(daemon._INHERITED.clear)
        self.addCleanup(daemon._INHERITED_READ.__setitem__, 0, False)
        daemon._INHERITED_READ[0] = True

    def ended(self, pid):
        return wait_for(lambda: subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True,
                                               text=True).stdout.strip()[:1] == "Z")

    def end(self, pid):
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)

    def test_a_child_not_found_at_the_start_is_never_waited_on(self):
        proc = subprocess.Popen(["/bin/sh", "-c", "exit 7"])
        self.assertTrue(self.ended(proc.pid))
        self.assertTrue(daemon.wait_unheld(proc.pid), "its zombie exists: read as running, not reaped")
        daemon.reap_inherited()
        self.assertEqual(proc.wait(10), 7, "its exit is still its handle's")

    def test_one_found_is_reaped_once_it_ends_and_one_still_running_is_left(self):
        sleeper = os.posix_spawn("/bin/sh", ["sh", "-c", "sleep 30"], dict(os.environ))
        self.addCleanup(self.end, sleeper)
        quick = os.posix_spawn("/bin/sh", ["sh", "-c", "exit 0"], dict(os.environ))
        daemon._INHERITED.update((sleeper, quick))
        self.assertTrue(self.ended(quick))
        self.assertEqual(daemon.reap_inherited(), 1)
        self.assertTrue(gone(quick))
        self.assertEqual(daemon._INHERITED, {sleeper})
        self.assertFalse(gone(sleeper))

    def test_a_recorded_derivation_found_at_the_start_is_reaped_by_its_reader_once(self):
        child = os.posix_spawn("/bin/sh", ["sh", "-c", "exit 0"], dict(os.environ))
        rec = {"pid": child, "start": sminos.read_proc_start(child)}
        daemon._INHERITED.add(child)
        self.assertTrue(self.ended(child))
        self.assertFalse(daemon.derive_running(rec), "ended: reaped by derive_running through the one waiter")
        self.assertTrue(gone(child))
        self.assertEqual(daemon._INHERITED, set(), "and forgotten, so nothing waits on its pid again")
        self.assertEqual(daemon.reap_inherited(), 0)


def tearDownModule():
    shutil.rmtree(BASE, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
