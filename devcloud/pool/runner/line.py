"""A place in the line that a machine had before the pool and keeps: other people's jobs stand in it too, and it alone says whose turn it is.

`line` in the config is a command that is run once for each job here. It takes a place in that line for what DEVCLOUD_LINE_NAME, _MINUTES, _CORES,
_GB, _GPU and _ALONE (1 or 0) say, makes the file DEVCLOUD_LINE_TURN when the job may begin, and holds the machine for it until a SIGTERM. What it
prints last is why the job still waits. It outlives the runner, as the job's supervisor does: a runner that comes after finds the place kept."""

import fcntl
import math
import os
import pathlib
import signal
import subprocess
import sys
import time

from . import launch, record


def environment(asked, turn):
    needs = asked["needs"]
    name = f"{asked.get('by') or 'pool'}: {asked.get('name') or asked['command']}".replace("#", " ").splitlines()[0][:100]
    return {"DEVCLOUD_LINE_NAME": name, "DEVCLOUD_LINE_TURN": str(turn), "DEVCLOUD_LINE_MINUTES": f"{math.ceil(asked['limit_s'] / 6) / 10:g}",
            "DEVCLOUD_LINE_CORES": f"{needs['cores']:g}", "DEVCLOUD_LINE_GB": f"{needs['gb']:g}", "DEVCLOUD_LINE_GPU": str(int(bool(needs.get("gpu")))),
            "DEVCLOUD_LINE_ALONE": str(int(bool(needs.get("alone") or needs.get("risky"))))}


class Place:
    def __init__(self, at):
        self.at = pathlib.Path(at)
        self.lock, self.turn, self.log = self.at / "line.lock", self.at / "line.turn", self.at / "line.log"

    @property
    def kept(self):
        return record.locked(self.lock)

    @property
    def called(self):
        return self.turn.exists()

    def take(self, command, asked):
        """Stands in line; answers with nothing, since it may be hours until its turn."""
        self.turn.unlink(missing_ok=True)
        env = {**os.environ, **environment(asked, self.turn), "PYTHONPATH": str(launch.APP)}
        with open(self.log, "wb") as log:
            child = subprocess.Popen([sys.executable, "-m", "pool.runner.line", str(self.at), command], env=env, cwd=launch.APP, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=log, start_new_session=True)
        until = time.monotonic() + 20
        while child.poll() is None and not self.kept and time.monotonic() < until:
            time.sleep(.01)

    @property
    def stood(self):
        return round(time.time() - record.read(self.at / "line.json")["at"], 1)

    def said(self):
        try:
            lines = self.log.read_text(errors="replace").split("\n")
        except OSError:
            return ""
        return next((line.strip() for line in reversed(lines) if line.strip()), "")[:300]

    def leave(self, wait=30):
        """Gives the place back. False when what holds it does not go."""
        until = time.monotonic() + wait
        told = False
        while self.kept:
            pid = record.read(self.at / "line.json")
            if pid and not told:
                told = True
                try:
                    os.kill(pid["pid"], signal.SIGTERM)
                except ProcessLookupError:
                    pass
            if time.monotonic() > until:
                return False
            time.sleep(.05)
        return True


def main(at, command):
    """Becomes the command, which has the lock from here on: so one looks whether it lives, and no other process of its number is taken for it."""
    place = Place(at)
    lock = os.open(place.lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    record.replace(place.at / "line.json", {"pid": os.getpid(), "at": time.time()})
    os.set_inheritable(lock, True)
    os.execvp("bash", ["bash", "-c", command])


if __name__ == "__main__":
    main(*sys.argv[1:])
