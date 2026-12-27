"""python3 devcloud/tests/pool_growth.py [--seeds 1-20] [--jobs 40] [--calm]

The pool's machines against a cloud that lies: it drops answers, does what it was asked minutes later or not at all, says for a
moment that a machine isn't there or is off, runs out of room, and takes Spot machines away. The coordinator is the real one,
with its record; clouds and runners are played, on a clock of their own. It is killed now and then, and once restored from an
older copy. What must hold, whatever the cloud says:

- no two machines for one intent, and none left over in the end;
- nothing is switched off under a job, but by the cloud itself;
- a job never runs twice at the same time, nor again once its end is known;
- every job ends, and a day later everything is off or gone.
"""

import argparse
import dataclasses
import heapq
import itertools
import pathlib
import random
import subprocess
import sys
import tempfile
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pool import wire
from pool.coord.cloud import No, Seen
from pool.coord.clouds import Clouds
from pool.coord.store import Store


class Lost(Exception):
    """No answer."""


@dataclasses.dataclass
class There:
    name: str
    place: str
    spot: bool
    type: str
    labels: dict
    made: float
    since: float
    on: bool = True
    boots: int = 1
    off_at: float = 0       # when it was last seen on


class World:
    """Time, the machines there really are, and what runs on them."""

    def __init__(self, seed, calm=False):
        self.r, self.now, self.calm = random.Random(seed), 1_000_000.0, calm
        self.later, self.n = [], itertools.count()
        self.machines, self.runners = {}, {}
        self.created, self.ran = defaultdict(int), defaultdict(list)     # name -> times made; job -> [[machine, from, to, end known, granted]]
        self.wrong = []

    def at(self, delay, what):
        heapq.heappush(self.later, (self.now + delay, next(self.n), what))

    def advance(self, seconds):
        until = self.now + seconds
        while self.later and self.later[0][0] <= until:
            self.now, _, what = heapq.heappop(self.later)
            what()
        self.now = until


class Cloud:
    STOPS, BILLED_HOURLY, METADATA = True, False, True

    def __init__(self, world, full=.15):
        self.w, self.full, self.lies, self.pending = world, full, {}, defaultdict(int)     # requests that will still have their effect

    def _unsure(self, act, never=lambda: None, chance=.25):
        """Does it now, later or never, and answers or not."""
        w, r = self.w, self.w.r
        if w.calm or r.random() > chance:
            return act()
        fate = r.random()
        if fate < .4:
            act()
        elif fate < .8:
            w.at(r.uniform(1, 200), act)
        else:
            never()
        raise Lost("timed out")

    def create(self, name, place, type, spot, disk_gb, image, labels, user_data, metadata):
        w = self.w
        there = w.machines.get((name, place))
        if there:
            return self._seen(there)
        if not w.calm and w.r.random() < self.full and not self.pending[name]:
            raise No("unavailable", "no room")
        self.pending[name] += 1

        def never():
            self.pending[name] -= 1

        def act():
            never()
            if (name, place) not in w.machines:
                if any(n == name for n, _ in w.machines):
                    w.wrong.append(f"{name} is made in two places")
                w.machines[name, place] = There(name, place, spot, type, labels, w.now, w.now)
                w.created[name] += 1
        self._unsure(act, never)
        there = w.machines.get((name, place))
        if not there:
            raise Lost("not there yet")
        return self._seen(there)

    def _seen(self, m):
        w = self.w
        return Seen(name=m.name, place=m.place, power="on" if m.on else "off", labels=dict(m.labels), made=m.made, started=m.since, spot=m.spot,
                    type=m.type, address=None)

    def get(self, name, place):
        w, r = self.w, self.w.r
        m = w.machines.get((name, place))
        if not w.calm:
            if r.random() < .1:
                raise Lost("timed out")
            # A wrong answer now and then, but not one that is kept up: nobody could tell that from the truth.
            if m and r.random() < .1 and w.now - self.lies.get(name, -99) > 40:
                self.lies[name] = w.now
                return None if r.random() < .5 else dataclasses.replace(self._seen(m), power="off" if m.on else "on")
        return m and self._seen(m)

    def list(self, label, value):
        w, r = self.w, self.w.r
        if not w.calm and r.random() < .2:
            raise Lost("timed out")
        return [self._seen(m) for m in w.machines.values() if m.labels.get(label) == value]

    def start(self, name, place, metadata):
        w = self.w
        if not w.calm and w.r.random() < self.full:
            raise No("unavailable", "no room")

        def act():
            m = w.machines.get((name, place))
            if m and not m.on:
                m.on, m.since, m.boots = True, w.now, m.boots + 1
        self._unsure(act)

    def _off(self, name, place, delete, asked):
        w = self.w
        m = w.machines.get((name, place))
        if not m or m.since > asked:      # started again since: a request that is late has nothing to stop
            return
        if m.on and asked:
            runner = w.runners.get(name)
            if runner and runner.running(m):
                w.wrong.append(f"{name} is switched off under {runner.running(m)}")
        m.on = False
        if delete:
            del w.machines[name, place]
            w.runners.pop(name, None)

    def stop(self, name, place):
        asked = self.w.now
        self._unsure(lambda: self._off(name, place, False, asked))

    def delete(self, name, place):
        asked = self.w.now
        self._unsure(lambda: self._off(name, place, True, asked))

    def price(self, type, place, spot, disk_gb):
        return dict(on=.4 if spot else 1.2, off=.04, currency="USD")


class Runner:
    """What the real one does, as far as the coordinator can tell. Its attempts are its disk."""

    BOOT_S = 60

    def __init__(self, world, name):
        self.w, self.name = world, name
        self.attempts, self.seq, self.generation, self.boot, self.full = {}, 0, 0, 0, True
        self.cut_until, self.asked, self.agreed, self.acked = 0, None, None, set()

    def running(self, m):
        if self.boot != m.boots:
            return []
        return [k for k, a in self.attempts.items() if a["state"] == "running" and a["until"] > self.w.now]

    def step(self, m, store, token):
        w, now = self.w, self.w.now
        if now - m.since < self.BOOT_S:
            return
        if self.boot != m.boots:
            for key, a in self.attempts.items():
                if a["state"] == "running":
                    if a["until"] <= m.off_at:
                        a.update(state="ended", end=self.end(a, "exit"))
                    else:
                        a["run"][2] = min(a["run"][2], m.off_at)
                        a.update(state="ended", end=self.end(a, "interrupted"))
                elif a["state"] == "preparing":
                    a.update(state="refused", why="the machine restarted before the command was started")
            self.boot, self.full, self.agreed = m.boots, True, None
        inc = f"boot{self.boot}/{self.name}"
        for a in self.attempts.values():
            if a["state"] == "running" and a["until"] <= now:
                a.update(state="ended", end=self.end(a, "exit"))
            elif a["state"] == "preparing" and now >= a["ready"]:
                a.update(state="running", began=now, until=now + a["seconds"])
                a["run"] = [self.name, now, now + a["seconds"], None, a["granted"]]
                w.ran[a["job"]].append(a["run"])
        if now < self.cut_until:
            return
        if not w.calm and w.r.random() < .004:
            self.cut_until = now + w.r.choice([20, 100, 400])
            return
        leaving = None
        if self.asked:
            busy = any(a["state"] in ("preparing", "running") or k not in self.acked for k, a in self.attempts.items())
            ok = not busy and (w.calm or w.r.random() > .1)
            leaving = dict(change=self.asked["change"], ok=ok, **({"kept_until": None} if ok else {"why": "busy"}))
            self.agreed = self.asked["change"] if ok else None
        self.seq += 1
        cores = sum(a["cores"] for a in self.attempts.values() if a["state"] == "running")
        body = dict(incarnation=inc, seq=self.seq, full=self.full, generation=self.generation, leaving=leaving,
                    facts=dict(os="linux", arch="x86_64", cores=16, gb=64, reserve_gb=4, disk_gb=300, serve=f"http://{self.name}:8791", gpus=[], leaves=True),
                    now=dict(open=True, why="", busy_cores=cores, pool_cores=cores, free_gb=50, disk_free_gb=200, gpus=[], people=0),
                    workspaces=[], attempts=[self.entry(a) for k, a in self.attempts.items() if self.full or k not in self.acked])
        answer = store.report(self.name, body, token)
        if answer["generation"] > self.generation:
            self.generation, self.full, self.acked = answer["generation"], True, set()
            for a in self.attempts.values():
                if a["state"] == "preparing":
                    a.update(state="refused", why="granted by an earlier generation")
            return
        self.full = False
        self.acked |= {tuple(k) for k in answer["acked"]}
        for job, attempt in answer["acked"]:
            a = self.attempts.get((job, attempt))
            if a and a["state"] == "ended" and a["end"]["why"] == "exit":
                a["run"][3] = now
        told = store.wait(self.name, inc, token)
        self.asked = told.get("leave")
        if not self.asked:
            self.agreed = None
        for g in told["grants"]:
            key = g["job"], g["attempt"]
            if key not in self.attempts:
                a = self.attempts[key] = dict(job=g["job"], attempt=g["attempt"], grant=g, state="preparing", ready=now + 5, began=None,
                                              granted=now, cores=g["submission"]["needs"]["cores"], seconds=float(g["submission"]["env"]["S"]))
                if self.agreed or g["incarnation"] != inc:
                    a.update(state="refused", why="it is about to be switched off")
        for key in map(tuple, told["stop"]):
            a = self.attempts.get(key)
            if a and a["state"] == "running":
                a["until"] = a["run"][2] = now
                a.update(state="ended", end=self.end(a, "cancelled"))
            elif a and a["state"] == "preparing" or not a:
                self.attempts.setdefault(key, dict(job=key[0], attempt=key[1], grant=None, began=None, cores=0)).update(state="refused", why="stopped")

    def end(self, a, why):
        return dict(exit=0 if why == "exit" else None, signal=None, why=why, began=a["began"], ended=min(self.w.now, a["until"]), peak_gb=4,
                    cpu_s=a["seconds"], gpu_gb=0, log_bytes=0)

    def entry(self, a):
        return dict(job=a["job"], attempt=a["attempt"], state=a["state"], doing="", began=a.get("began"), use={"cores": a["cores"], "gb": 4},
                    why=a.get("why", ""), job_fault=False, end=a.get("end"), outputs=[], not_kept={}, log_bytes=0, workspace=None, grant=a["grant"])


def source():
    with tempfile.TemporaryDirectory() as folder:
        def git(*args, data=b""):
            return subprocess.run(["git", *args], cwd=folder, input=data, capture_output=True, check=True).stdout
        git("init", "-q")
        sha = git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit-tree", git("mktree").strip().decode(), "-m", "e").strip().decode()
        return sha, git("pack-objects", "--stdout", "--revs", data=(sha + "\n").encode())


KINDS = [dict(name="big", account="a", type="t16", places=["z1", "z2"], spot=True, cores=16, gb=64, projects="all", idle=300, delete_after=7200)]


class Play:
    def __init__(self, seed, folder, calm=False, step=5, kinds=KINDS):
        self.w, self.folder, self.step_s = World(seed, calm), pathlib.Path(folder), step
        self.cloud, self.kinds = Cloud(self.w), kinds
        self.sha, self.pack = source()
        self.copies, self.rounds = [], 0
        self.open(self.folder / "state0")
        self.clouds.set(dict(ssh_keys=[], tailnet="", accounts=[dict(name="a", provider="played", secret="")], kinds=kinds))
        self.submitted = []

    def open(self, path, profile=None):
        self.path = path
        self.store = Store(path, clock=lambda: self.w.now)
        self.store.url = "http://coordinator"
        if profile:
            (path / "clouds.json").write_text(profile)
        self.clouds = Clouds(self.store, lambda *a: self.cloud, lambda secret: "key", clock=lambda: self.w.now)
        self.clouds.unclear = lambda *a: None

    def submit(self, seconds, cores=8, **more):
        needs = dict(cores=cores, gb=cores * 3, gpu=False, gpu_gb=None, alone=False, risky=False, os="linux")
        body = dict(key=f"{self.w.r.getrandbits(128):032x}", project="example/p", worktree="w", commit=self.sha, base=self.sha, dirty=False, command="run",
                    cwd=".", name=f"j{seconds}", by="s", needs=needs, limit_s=seconds, background=self.w.r.random() < .15, once=False, on=None, after=[], out=[],
                    env={"S": str(seconds)}) | {"in": None} | more
        job = self.store.submit(body, self.pack)["id"]
        self.submitted.append(job)
        return job

    def step(self):
        w = self.w
        w.advance(self.step_s)
        self.rounds += 1
        for (name, _), m in list(w.machines.items()):
            if m.on and m.spot and not w.calm and w.r.random() < .0015:
                m.on, m.off_at = False, w.now
                for a in w.runners[name].attempts.values() if name in w.runners else ():
                    if a["state"] == "running":
                        a["run"][2] = min(a["run"][2], w.now)
            elif m.on:
                m.off_at = w.now - self.step_s
                runner = w.runners.setdefault(name, Runner(w, name))
                try:
                    runner.step(m, self.store, self.store.runner_token(name))
                except wire.WireError as error:
                    if error.code != "unauthorized":
                        raise
        self.store.tick()
        self.clouds.step("a")
        if w.calm or w.r.random() < .8:
            self.store.shape()
        if self.rounds % 12 == 0:
            self.copies = [*self.copies, self.store.backup()][-5:]

    def restart(self):
        self.store.close()
        self.open(self.path)

    def restore(self):
        profile = (self.path / "clouds.json").read_text()
        self.store.close()
        path = self.folder / f"state{self.w.r.getrandbits(40)}"
        path.mkdir()
        (path / "record.sqlite").write_bytes(self.copies[0])
        self.open(path, profile)

    def check(self, restored=False):
        w = self.w
        for job, runs in w.ran.items():
            runs = sorted(runs, key=lambda x: x[1])
            for a, b in zip(runs, runs[1:]):
                if b[1] < a[2]:
                    w.wrong.append(f"job {job} runs twice at a time: {a} {b}")
                if a[3] and b[4] > a[3]:
                    w.wrong.append(f"job {job} runs again after its end was known: {a} {b}")
        if w.wrong:
            raise AssertionError("; ".join(w.wrong[:5]))


def play(seed, jobs=40, calm=False, restore=False):
    with tempfile.TemporaryDirectory(dir="/dev/shm" if pathlib.Path("/dev/shm").exists() else None) as folder:
        p = Play(seed, folder, calm)
        r = p.w.r
        for _ in range(jobs):
            for _ in range(r.choice([0, 0, 1, 2, 8, 40, 200])):
                p.step()
            p.submit(r.choice([20, 90, 400, 1500]), r.choice([2, 4, 8, 14]))
            if not calm and r.random() < .1:
                p.restart()
            if restore and r.random() < .05 and p.copies:
                p.restore()
        for _ in range(20000):
            p.step()
            states = {j["state"] for j in p.store.top()["jobs"]}
            if not states:
                break
        else:
            raise AssertionError(f"jobs that never end: {[(j['id'], j['state'], j['reason']) for j in p.store.top()['jobs']]}")
        p.w.advance(0)
        for _ in range(9000):
            p.step()
            if not p.w.machines:
                break
        else:
            raise AssertionError(f"machines left over: {list(p.w.machines)} {[c for c in p.store.top()['changes']][-4:]} {[(m['name'], m['state'], m['power']) for m in p.store.machines() if m['name'] in {n for n, _ in p.w.machines}]}")
        p.check()
        done = [p.store.job(j)["state"] for j in p.submitted] if not restore else []
        made = sum(p.w.created.values())
        result = f"seed {seed}: {jobs} jobs, {made} machines, {sum(j['reruns'] for j in p.store.jobs())} reruns, lost {done.count('lost')}"
        p.store.close()
        return result


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--seeds", default="1-20")
    a.add_argument("--jobs", type=int, default=40)
    a.add_argument("--calm", action="store_true")
    a.add_argument("--restore", action="store_true")
    a = a.parse_args()
    first, _, last = a.seeds.partition("-")
    bad = 0
    for seed in range(int(first), int(last or first) + 1):
        try:
            print(play(seed, a.jobs, a.calm, a.restore), flush=True)
        except AssertionError as error:
            bad += 1
            print(f"seed {seed}: WRONG: {str(error)[:1500]}", flush=True)
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
