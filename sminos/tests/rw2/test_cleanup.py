"""Failure paths: ownership ends before scratch state disappears."""
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import types
import unittest
from unittest import mock

import producer
import runner
import test_producer


class Ownership(test_producer.Fixture):
    def test_wrong_machine_stops_daemon_before_reply(self):
        error = self.ask("start", fails=True, **{**self.args, "machine": "wrong-machine"})
        self.assertEqual(error["error"], "wrong-machine")
        self.assertFalse((self.home / "daemon/feed.sock").exists())

    def local(self):
        machine = producer.Producer()
        self.addCleanup(machine.close)
        machine.start(**{**self.args, "rl10Path": None, "member": None})
        return machine

    def test_failed_record_retires_bridge_before_return(self):
        machine = self.local()
        with mock.patch.object(producer, "CLI", [sys.executable, "-IBc", "raise SystemExit(1)"]):
            with self.assertRaises(subprocess.CalledProcessError):
                machine.terminal(2, "small")
        self.assertFalse(machine.terminals)
        self.assertFalse(list((self.config / "sessions").glob("*.json")))
        self.assertFalse(list((self.home / "bridge").glob("*.sock")))

    def test_bad_train_does_not_prevent_teardown(self):
        machine = self.local()
        engine = machine.terminal(2, "small")["engine"]
        terminal = machine.terminals[engine]
        root = machine.root

        def broken():
            raise OSError("train teardown")

        machine.trains[engine] = types.SimpleNamespace(close=broken)
        self.addCleanup(machine.trains.clear)
        with self.assertRaisesRegex(OSError, "train teardown"):
            machine.close()
        self.assertIsNotNone(terminal.proc.poll())
        self.assertFalse(root.exists())


class Shutdown(unittest.TestCase):
    def test_timeout_reaps_launcher_and_ends_hung_grandchild(self):
        # Similar to a no-banner launch: the worker's engine subprocess
        # holds a resource even after the worker itself has been killed.
        code = """
import os, signal, time
if os.fork():
    os.wait()
else:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    print(os.getppid(), flush=True)
    time.sleep(5)
"""
        reader, writer = socket.socketpair()
        with reader:
            reader.settimeout(1)
            with writer, self.assertRaises(subprocess.TimeoutExpired):
                runner.run([sys.executable, "-IBc", code], stdout=writer, timeout=1)
            pid = int(reader.recv(64))
            with self.assertRaises(ChildProcessError):
                os.waitpid(pid, os.WNOHANG)
            self.assertEqual(reader.recv(1), b"")  # Grandchild's last descriptor closed.

    def test_close_timeout_fails_only_after_reaping_fixture(self):
        # An in-progress request is not reading stdin. Shorten only the
        # initial EOF wait; the fixture must still finish the shutdown.
        fixture = test_producer.Fixture()
        code = f"""
import sys
sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
import runner
runner.install_shutdown()
runner.run([sys.executable, "-IBc", "import time; print('ready', flush=True); time.sleep(8)"], timeout=10)
"""
        with subprocess.Popen([sys.executable, "-IBc", code], start_new_session=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
            fixture.p = p
            try:
                self.assertTrue(select.select([p.stdout], [], [], 3)[0])
                self.assertEqual(p.stdout.readline(), b"ready\n")
                wait = p.wait

                def short_wait(timeout=None):
                    p.wait = wait
                    return wait(.01)

                p.wait = short_wait
                with os.fdopen(os.dup(p.stdout.fileno()), "rb") as output:
                    with self.assertRaises(subprocess.TimeoutExpired):
                        fixture.close()
                    self.assertIsNotNone(p.returncode)
                    self.assertTrue(select.select([output], [], [], 1)[0], "launcher still running")
                    self.assertEqual(output.read(1), b"")
            finally:
                if p.poll() is None:
                    p.kill()


if __name__ == "__main__":
    unittest.main()
