"""How much of the disk the jobs that run here will still take, by what those before them took: what is free now says nothing of a build
that has only begun."""

import os
import subprocess
import threading

from . import record

OF_A_NAME, OF_A_PROJECT, ENOUGH = 3, 40, 5      # runs remembered of a job's name and of its project, and from how many on the project's say something


def taken(*paths):
    """GB on the disk below these, or None where that can't be said in time."""
    there = [str(p) for p in paths if os.path.lexists(p)]
    if not there:
        return 0.0
    try:
        ran = subprocess.run(["du", "-sk", *there], capture_output=True, timeout=120)       # what goes away meanwhile is no matter
        sizes = [int(line.split()[0]) for line in ran.stdout.splitlines()]
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None
    return sum(sizes) * 1024 / 1e9 if len(sizes) == len(there) else None


class Growth:
    def __init__(self, path):
        self.path, self.lock, self.runs = path, threading.Lock(), record.read(path) or {}

    @staticmethod
    def keys(asked, fresh):
        """A new checkout grows by a whole build, one that was used before by what changed. Jobs on a card mostly bring what they need."""
        project = f"{asked['project']} {'new' if fresh else 'used'}{' card' if asked['needs'].get('gpu') else ''}"
        return f"{project} {asked.get('name') or asked['command']}"[:300], project

    def learn(self, asked, fresh, gb):
        with self.lock:
            for key, most in zip(self.keys(asked, fresh), (OF_A_NAME, OF_A_PROJECT)):
                self.runs[key] = [*self.runs.pop(key, ()), round(gb, 2)][-most:]
            self.runs = dict(list(self.runs.items())[-2000:])
            record.replace(self.path, self.runs)

    def expect(self, asked, fresh):
        """The most that the last runs of the name took, else the mean of its project's, since what counts is the sum of several jobs."""
        name, project = self.keys(asked, fresh)
        with self.lock:
            if known := self.runs.get(name):
                return max(known)
            runs = self.runs.get(project, ())
            return sum(runs) / len(runs) if len(runs) >= ENOUGH else 0.0
