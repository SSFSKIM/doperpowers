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
- A pid no longer the child that was found (reaped by its own reader, then
  reused by a child this image started) is never waited on: its exit is
  its handle's.

The settle child reaped as it ends, not at the next ending pass, is
test_board.py's.

Hermetic: test_threads.Machine's temporary HOME and SMINOS_HOME.
Run: python3 -B sminos/tests/test_daemon_children.py
"""
import os.path, runpy  # noqa: E401 — devcloud and the task plugin kept out first, from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import signal
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import SCRIPTS, Machine, sminos  # noqa: E402
from test_threads_stopped import wait_for  # noqa: E402
import sminos_daemon as daemon  # noqa: E402

CLI = os.path.join(SCRIPTS, "sminos.py")

# The image before a restart in place: two children that have exited, unreaped, and one still running, then an
# exec into `daemon run`, the pid kept as restart_in_place keeps it.
LAUNCH = r"""
import json, os, subprocess, sys, time
cli, out, interval = sys.argv[1:4]
ended = [os.posix_spawn("/bin/sh", ["sh", "-c", "exit 3"], dict(os.environ)) for _ in range(2)]
running = os.posix_spawn("/bin/sh", ["sh", "-c", "sleep 2"], dict(os.environ))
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
    def run_restarted(self, **env):
        out = os.path.join(self.home, "children.json")
        e = {**os.environ, "SMINOS_DERIVE_EVERY": "0", **env}
        if "SMINOS_DAEMON_LOOP" not in env:
            e.pop("SMINOS_DAEMON_LOOP", None)
        with open(os.path.join(self.home, "daemon.out"), "a") as log:
            proc = subprocess.Popen([sys.executable, "-B", "-c", LAUNCH, CLI, out, "0.5"], env=e, stdout=log,
                                    stderr=subprocess.STDOUT)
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

    def check_reaped(self, **env):
        proc, kids = self.run_restarted(**env)
        self.assertTrue(wait_for(lambda: all(gone(p) for p in kids["ended"]), 30),
                        "the ended children it inherited are reaped: %s" % self.daemon_log())
        self.assertTrue(wait_for(lambda: gone(kids["running"]), 30),
                        "the running one is reaped once it ends: %s" % self.daemon_log())
        self.assertIn("daemon run (pid %d): 3 children left by an image before a restart in place, 2 reaped now, the "
                      "rest once they end" % proc.pid, self.daemon_log())
        self.assertIsNone(proc.poll(), "daemon run goes on: %s" % self.daemon_log())

    def test_the_loop_on_the_projection_reaps_what_it_inherited(self):
        self.check_reaped()

    def test_the_ticks_loop_reaps_what_it_inherited(self):
        self.check_reaped(SMINOS_DAEMON_LOOP="tick")


class NeverAnothers(unittest.TestCase):
    def setUp(self):
        self.addCleanup(daemon._INHERITED.clear)

    def end(self, pid):
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)

    def test_a_pid_whose_start_is_not_the_one_found_is_left_to_its_own_handle(self):
        proc = subprocess.Popen(["/bin/sh", "-c", "exit 7"])
        self.assertTrue(wait_for(lambda: subprocess.run(["ps", "-o", "stat=", "-p", str(proc.pid)],
                                                        capture_output=True, text=True).stdout.strip()[:1] == "Z"))
        # As if the child found at the start was reaped by its own reader and its pid given to this one.
        daemon._INHERITED[proc.pid] = sminos._lstart_text(1)
        daemon.reap_inherited()
        self.assertNotIn(proc.pid, daemon._INHERITED, "no longer the child found: forgotten")
        self.assertEqual(proc.wait(10), 7, "its exit is still its handle's")

    def test_one_found_is_reaped_once_it_ends_and_one_still_running_is_left(self):
        sleeper = os.posix_spawn("/bin/sh", ["sh", "-c", "sleep 30"], dict(os.environ))
        self.addCleanup(self.end, sleeper)
        quick = os.posix_spawn("/bin/sh", ["sh", "-c", "exit 0"], dict(os.environ))
        for pid in (sleeper, quick):
            daemon._INHERITED[pid] = sminos.read_proc_start(pid)
        self.assertTrue(wait_for(lambda: subprocess.run(["ps", "-o", "stat=", "-p", str(quick)], capture_output=True,
                                                        text=True).stdout.strip()[:1] == "Z"))
        daemon.reap_inherited()
        self.assertTrue(gone(quick))
        self.assertEqual(set(daemon._INHERITED), {sleeper})
        self.assertFalse(gone(sleeper))


if __name__ == "__main__":
    unittest.main()
