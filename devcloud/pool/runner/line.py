"""A place in the line that a machine had before the pool and keeps: other people's jobs stand in it too, and it alone says whose turn it is.

`line` in the config is a command that is run once for each job here. It takes a place in that line for what DEVCLOUD_LINE_NAME, _MINUTES, _CORES,
_GB, _GPU and _ALONE (1 or 0) say, makes the file DEVCLOUD_LINE_TURN when the job may begin, and holds the machine for it until a SIGTERM or the
end of its standard input. What it prints last is why the job still waits. DEVCLOUD_LINE_SINCE (Unix seconds) is when the job was submitted: one that
had to wait for another's checkout or output comes to this line only when that has ended, and should not wait twice.

Between it and the job stands this program, one process for each place. It holds `line.lock` for as long as the command runs, so whoever looks at
that knows whether the place is held, and gives the place back by what the attempt's record says: a runner may die at any moment, and a
whole machine would stand still for a place that nobody gives back. Should this one be killed, the command's standard input ends."""

import fcntl
import math
import os
import pathlib
import signal
import subprocess
import sys
import time

from . import launch, record

LOOK_S, GRACE_S = .5, 15


def environment(asked, turn):
    needs = asked["needs"]
    name = f"{asked.get('by') or 'pool'}: {asked.get('name') or asked['command']}".replace("#", " ").splitlines()[0][:100]
    return {"DEVCLOUD_LINE_NAME": name, "DEVCLOUD_LINE_TURN": str(turn), "DEVCLOUD_LINE_MINUTES": f"{math.ceil(asked['limit_s'] / 6) / 10:g}",
            "DEVCLOUD_LINE_CORES": f"{needs['cores']:g}", "DEVCLOUD_LINE_GB": f"{needs['gb']:g}", "DEVCLOUD_LINE_GPU": str(int(bool(needs.get("gpu")))),
            "DEVCLOUD_LINE_SINCE": f"{asked.get('submitted') or time.time():.0f}",
            "DEVCLOUD_LINE_ALONE": str(int(bool(needs.get("alone") or needs.get("risky"))))}


class Place:
    def __init__(self, at):
        self.at = pathlib.Path(at)
        self.lock, self.turn, self.log = self.at / "line.lock", self.at / "line.turn", self.at / "line.log"

    @property
    def held(self):
        """Its turn has come, and it has not been given back since."""
        return self.turn.exists() and self.kept

    @property
    def kept(self):
        return record.locked(self.lock)

    def came(self):
        """When its turn was."""
        return round(self.turn.stat().st_mtime, 1)

    def take(self, command, asked):
        """Stands in line; answers with nothing, since it may be hours until its turn."""
        self.turn.unlink(missing_ok=True)
        env = {**os.environ, **environment(asked, self.turn), "PYTHONPATH": str(launch.APP)}
        with open(self.log, "wb") as log:
            child = subprocess.Popen([sys.executable, "-m", "pool.runner.line", str(self.at), command], env=env, cwd=launch.APP, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=log, start_new_session=True)
        while child.poll() is None and not self.kept:
            time.sleep(.01)

    def said(self):
        try:
            lines = self.log.read_text(errors="replace").split("\n")
        except OSError:
            return ""
        return next((line.strip() for line in reversed(lines) if line.strip()), "")[:300]

    def over(self):
        """Whether nothing of the attempt runs or will: it was refused, or whoever ended it (its supervisor, else the runner) found nothing left."""
        return not self.at.exists() or (self.at / "refused.json").exists() or (self.at / "clean").exists()


def main(at, command):
    place, asked = Place(at), []
    signal.signal(signal.SIGTERM, lambda *_: asked.append(1))
    lock, until = os.open(place.lock, os.O_RDWR | os.O_CREAT, 0o600), time.monotonic() + 5
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:     # somebody looks, or another of these was started before
            if time.monotonic() > until:
                return
            time.sleep(.02)
    if place.over():        # this one comes late: only now, since from here on whoever ends the attempt is seen
        return
    child = subprocess.Popen(["bash", "-c", command], stdin=subprocess.PIPE, start_new_session=True)
    while child.poll() is None and not asked and not place.over():
        time.sleep(LOOK_S)
    for how, seconds in (signal.SIGTERM, GRACE_S), (signal.SIGKILL, 5):
        try:
            os.killpg(child.pid, how)
        except (ProcessLookupError, PermissionError):       # macOS says the latter of a group of none but the dead
            pass
        until = time.monotonic() + seconds
        while child.poll() is None and time.monotonic() < until:
            time.sleep(.05)


if __name__ == "__main__":
    main(*sys.argv[1:])
