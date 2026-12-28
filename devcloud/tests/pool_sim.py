"""Run from the repository root: python3 devcloud/tests/pool_sim.py

Synthetic queue replay. Tune with --train [--prior .3]; the default seeds
are held out. --ordinary gives steady arrivals at 60% of the nominal
bottleneck, rather than bursts and overload. Not a trace of anyone's
commands, machines or arrival times.
A single process, with one run to completion per policy and seed.

FCFS: striped across capable machines on arrival, strict head of each line.
Greedy: one line, in order, first place free, skipping jobs that don't fit.
Both charge requests, including a third of a card, with no reservations.
All get the same workload, workspaces, contention and hard memory limits.

Room: seconds a waiting job could fit after dispatch (observed processor
and card load plus its request, memory by limit) AND a start there would
have beaten its actual finish. Includes gaps deliberately left for older
reservations. This is a hindsight opportunity, not additive capacity!
Slowdown: submit-to-finish / uncontended warm runtime. Starved: waited
>10 min and >5 warm runtimes; see also the separate starvation probe.
ETA misses: first estimate of start off by >60s among jobs made to wait.
Warm builds: avoided the 240s cold penalty (a workspace of the project
was on that host, our proxy for a warm compiler cache).
Use: fraction of all cores / cards doing pool work during the arrival period;
exclude the drain, which is dominated by the longest job in the sample.
"""

import argparse
import math
import pathlib
import random
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from statistics import mean

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pool.coord import plan as scheduler
from pool.coord.plan_api import Decision, History, Job, Machine


def machine(n, card=False, outside=0):
    gpus = [dict(index=0, gb=24)] if card else []
    facts = dict(cores=16, gb=64, reserve_gb=4, os="linux", disk_gb=250, gpus=gpus)
    return Machine(f"worker{n}", facts, dict(load_cores=outside))


def fleet():
    # A processor and a card machine still run work by hand.
    return [machine(n, n < 4, {0: 24, 4: 50}.get(n, 0)) for n in range(10)]


@dataclass
class Task:
    id: int
    at: float
    seconds: float
    cores: float
    gpu: float
    ask: int
    gb: int
    gpu_gb: int
    alone: bool = False
    name: str = "probe"
    project: str = "p"
    tree: str = "tree"
    build: bool = False
    job: Job = field(init=False)
    left: float = 0
    opportunities: list = field(default_factory=list)
    estimate: float | None = None

    def __post_init__(self):
        needs = dict(cores=self.ask, gb=self.gb, gpu=bool(self.gpu), gpu_gb=self.gpu_gb,
                     alone=self.alone, risky=False, os="linux")
        s = dict(project=self.project, worktree=self.tree, command="task", name=self.name,
                 needs=needs, on=None, limit_s=None, background=False)
        self.job = Job(self.id, s, self.at)

    def duration(self, m):
        if not self.build:
            return self.seconds
        local = [w for w in m.workspaces if w["project"] == self.project]
        if not local:
            return self.seconds + 240
        reuse = any(not w["busy"] and w["worktree"] == self.tree for w in local)
        return self.seconds if reuse else self.seconds + 14


def stream():
    """Keep one machine nonempty for 20 minutes, after an exclusive arrives."""
    tasks = [Task(0, 0, 40, 1, 0, 1, 1, 0), Task(1, 1, 150, 2, 0, 2, 2, 0, True, "large"),
             *(Task(i, i * 5, 40, 1, 0, 1, 1, 0) for i in range(2, 241))]
    for task in tasks:
        task.job.submission["limit_s"] = task.seconds
    return tasks


def workload(seed, count, bursty=True):
    # Rounded deciles of shared jobs with nonzero card use: 18, 30,
    # 36, 48, 72, 102, 120, 144, 600 seconds. Median card time .22,
    # mean .34. Nine in ten of the rest finish within half a minute.
    # Add parallel builds and bursty arrivals to exercise cold placement.
    r = random.Random(seed)
    at = 0
    tasks = []
    for n in range(count):
        at += r.expovariate(1 / (4 if n % 60 < 40 else 36)) if bursty else r.expovariate(1)
        card = r.random() < .55
        alone = r.random() < (.04 if card else .02)
        build = not card and r.random() < .13
        if card:
            mid = r.choice([14, 25, 33, 42, 60, 85, 110, 135, 290, 1300])
            gpu = r.choice([.02, .04, .07, .12, .19, .27, .4, .58, .8, .96])
            cores = r.choice([.1, .5, 1, 1, 1.5, 2, 3, 4, 6, 8])
        elif build:
            mid, gpu, cores = r.choice([120, 160, 240]), 0, r.uniform(4, 12)
        else:
            mid = r.choice([2, 3, 5, 6, 6, 8, 11, 14, 18, 60])
            gpu, cores = 0, r.choice([.1, .3, .9, 1, 1.5, 2, 3, 5])
        seconds = mid * r.uniform(.72, 1.28)
        ask = min(16, math.ceil(cores * r.uniform(1, 5)))
        gb = min(48, math.ceil(max(1, cores) * r.uniform(1.5, 5)))
        gpu_gb = r.choice([2, 4, 4, 6, 8]) if card else 0
        kind = "build" if build else "card" if card else "cpu"
        tasks.append(Task(n, at, seconds, cores, gpu, ask, gb, gpu_gb, alone, f"{kind}{mid}",
                          f"p{r.randrange(3)}", f"tree{r.randrange(8)}", build))
    return tasks


def ordinary(tasks, machines):
    """Scale arrivals only. Offered work is warm service at true processor
    and card use, memory by limit, exclusive time by the whole machine.
    Measure the dominant of cores, RAM, card time and card memory, before
    contention and load from outside. Count GPU-only needs on card hosts."""
    count = len(machines)
    cards = sum(bool(m.facts["gpus"]) for m in machines)
    if len(tasks) < 2 or not cards:
        raise ValueError("ordinary load needs at least two tasks and one card")

    def work(group, share):
        return sum(t.seconds * (1 if t.alone else share(t)) for t in group)

    gpu = [t for t in tasks if t.gpu]
    demand = max(work(group, share) / hosts for group, hosts in ((tasks, count), (gpu, cards))
                 for share in (lambda t: t.cores / 16, lambda t: t.gb / 60))
    demand = max(demand, work(gpu, lambda t: t.gpu) / cards, work(gpu, lambda t: t.gpu_gb / 24) / cards)
    scale = demand / .60 / (tasks[-1].at - tasks[0].at)
    for t in tasks:
        t.job.submitted = t.at = t.at * scale


@dataclass
class Scores:
    room: list = field(default_factory=list)
    slow: list = field(default_factory=list)
    wait: list = field(default_factory=list)
    exclusive: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warm: int = 0
    builds: int = 0
    starved: int = 0
    cpu: float = 0
    card: float = 0
    span: float = 0

    def end(self, t, now):
        wait = t.job.began - t.at
        self.wait.append(wait)
        self.slow.append((now - t.at) / t.seconds)
        self.room.append(sum(max(0, min(b, now - duration) - a) for a, b, duration in t.opportunities))
        if t.alone:
            self.exclusive.append(wait)
        if t.estimate is not None:
            self.errors.append(abs(t.estimate - t.job.began))
        self.starved += wait > max(600, 5 * t.seconds)


class Load:
    """The actual CPU and GPU work progresses proportionally if saturated."""

    def __init__(self, m, tasks):
        self.m, self.tasks = m, list(tasks)
        self.limit = m.facts["cores"]
        self.cards = int(bool(m.facts["gpus"]))
        self.outside = m.now["load_cores"]
        self.cores = sum(t.cores for t in tasks)
        self.gpu = sum(t.gpu for t in tasks)
        self.gb = m.facts["gb"] - m.facts["reserve_gb"] - sum(t.gb for t in tasks)
        self.video = self.cards * 24 - sum(t.gpu_gb for t in tasks)
        self.asked = sum(t.ask for t in tasks)
        self.count = sum(bool(t.gpu) for t in tasks)
        self.alone = any(t.alone for t in tasks)

    def rate(self, t):
        return 1 / max(1, (self.cores + self.outside) / self.limit, self.gpu if t.gpu else 0)

    def fits(self, t, measured=False):
        if self.alone or t.alone and (self.tasks or self.outside) or t.gb > self.gb or t.gpu_gb > self.video:
            return False
        if t.ask + (self.cores if measured else self.asked) > self.limit:
            return False
        if t.gpu:
            return self.count < 10 and (self.gpu if measured else self.count / 3) <= 2/3
        return True

    def report(self, now):
        for t in self.tasks:
            rate = self.rate(t)
            t.job.use = dict(cores=t.cores * rate, gb=t.gb / 2, gpu=t.gpu * rate, gpu_gb=t.gpu_gb / 2)
        cpu = sum(t.job.use["cores"] for t in self.tasks)
        gb = sum(t.job.use["gb"] for t in self.tasks)
        used = sum(t.job.use["gpu_gb"] for t in self.tasks)
        use = sum(t.job.use["gpu"] for t in self.tasks)
        gpus = [dict(index=0, use=use, used_gb=used, pool_gb=used)] if self.cards else []
        self.m.heard = now
        self.m.now = dict(open=True, why="", free_gb=self.m.facts["gb"] - gb, disk_free_gb=100,
                          busy_cores=min(self.limit, cpu + self.outside), pool_cores=cpu,
                          load_cores=self.outside, gpus=gpus)


def baseline(waiting, loads, policy):
    blocked = set()
    for t in waiting.values():
        pool = [n for n, load in loads.items() if (load.cards or not t.gpu) and not (load.outside and t.alone)]
        if policy == "fcfs":
            pool = [pool[t.id % len(pool)]]
        for n in pool:
            load = loads[n]
            if n not in blocked and load.fits(t):
                loads[n] = Load(load.m, load.tasks + [t])
                yield Decision(t.id, n, gpu=0 if t.gpu else None)
                break
            if policy == "fcfs":
                blocked.add(n)


def launch(t, m, decision, now, policy):
    j = t.job
    j.state, j.began, j.machine, j.gpu = "running", now, m.name, decision.gpu
    j.reserve_gpu_gb = decision.reserve_gpu_gb
    t.left = t.duration(m)
    ws = next((w for w in m.workspaces if w["id"] == decision.workspace), None)
    if policy != "plan":
        ws = next((w for w in m.workspaces if w["project"] == t.project and
                   w["worktree"] == t.tree and not w["busy"]), None)
    if not ws:
        ws = dict(id=f"ws{t.id}", project=t.project)
        m.workspaces.append(ws)
    assert not ws.get("busy")
    ws.update(busy=True, job=t.id, worktree=t.tree)
    j.workspace = ws["id"]


def replay(tasks, machines, policy):
    scores = Scores()
    now, arrival = tasks[0].at, 0
    waiting, running, history = {}, defaultdict(list), []
    by_name = {m.name: m for m in machines}
    while True:
        while arrival < len(tasks) and tasks[arrival].at <= now:
            t = tasks[arrival]
            waiting[t.id] = t
            arrival += 1
        loads = {m.name: Load(m, running[m.name]) for m in machines}
        if waiting:
            if policy == "plan":
                for load in loads.values():
                    load.report(now)
                jobs = [t.job for group in running.values() for t in group] + [t.job for t in waiting.values()]
                actions = scheduler.plan(now, jobs, machines, history)
            else:
                actions = baseline(waiting.copy(), loads, policy)
            for d in actions:
                if not d.machine:
                    t = waiting[d.job]
                    if d.head and t.job.head is None:
                        t.job.head = now
                    t.job.stay = d.reason["machine"] if t.job.head else None
                    if t.estimate is None:
                        t.estimate = d.reason["until"]
                    continue
                t = waiting.pop(d.job)
                launch(t, by_name[d.machine], d, now, policy)
                running[d.machine].append(t)
                if t.build:
                    scores.builds += 1
                    scores.warm += t.left < t.seconds + 240
            loads = {m.name: Load(m, running[m.name]) for m in machines}

        events = [now + t.left / load.rate(t) for load in loads.values() for t in load.tasks]
        if not events:
            assert not waiting
            if arrival == len(tasks):
                return scores
        if arrival < len(tasks):
            events.append(tasks[arrival].at)
        if waiting:
            events.append(now + 5)
        end = min(events)
        for t in waiting.values():
            duration = min((t.duration(l.m) * max(1, (l.cores + t.cores + l.outside) / l.limit,
                                                   l.gpu + t.gpu if t.gpu else 0)
                            for l in loads.values() if l.fits(t, True)), default=None)
            if duration is not None:
                t.opportunities.append((now, end, duration))
        if now < tasks[-1].at:
            scores.span += end - now
            scores.cpu += (end - now) * sum(t.cores * l.rate(t) for l in loads.values() for t in l.tasks) / sum(
                l.limit for l in loads.values())
            scores.card += (end - now) * sum(t.gpu * l.rate(t) for l in loads.values() for t in l.tasks) / max(
                1, sum(l.cards for l in loads.values()))
        for load in loads.values():
            for t in load.tasks:
                t.left -= (end - now) * load.rate(t)
                if t.left <= 1e-7:
                    running[load.m.name].remove(t)
                    next(w for w in load.m.workspaces if w["id"] == t.job.workspace)["busy"] = False
                    history.append(History(t.project, t.name, end - t.job.began, load.m.name, t.cores,
                                           t.gb / 2, t.gpu, t.gpu_gb / 2, asked_gpu_gb=t.gpu_gb, exit=0))
                    scores.end(t, end)
        now = end


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1] if values else 0


def show(policy, runs):
    def all_values(name):
        return [v for run in runs for v in getattr(run, name)]

    room, wait, errors = map(all_values, ("room", "wait", "errors"))
    span = sum(r.span for r in runs)
    cpu, card = sum(r.cpu for r in runs) / span, sum(r.card for r in runs) / span
    probe = max(replay(stream(), [machine(0)], policy).exclusive)
    eta = f"{sum(x > 60 for x in errors)}/{len(errors)}" if errors else "n/a"
    print(f"{policy:7} room {mean(room):6.1f}s/job ({sum(x > 60 for x in room)} >60s), "
          f"wait p95 {p95(wait):5.0f}s, slowdown p95 {p95(all_values('slow')):5.1f}x, "
          f"starved {sum(r.starved for r in runs)}, alone p95 {p95(all_values('exclusive')):4.0f}s, "
          f"ETA misses {eta}, warm builds {sum(r.warm for r in runs)}/{sum(r.builds for r in runs)}, "
          f"CPU/GPU {cpu:.1%}/{card:.1%}, stream exclusive {probe:.0f}s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", action="store_true")
    parser.add_argument("--ordinary", action="store_true")
    parser.add_argument("--jobs", type=int, default=250)
    parser.add_argument("--card-claims", action="store_true", help="keep of a card's memory all that a job asks for, not what its like used")
    parser.add_argument("--prior", type=float, default=scheduler.GPU_PRIOR)
    args = parser.parse_args()
    scheduler.GPU_PRIOR = args.prior
    seeds = (1, 2, 3) if args.train else (41, 77, 111)
    if args.ordinary and not args.train:
        seeds = (181, 211, 307)
    mode = "ordinary (60%)" if args.ordinary else "bursty"
    print(f"{mode}: {args.jobs} jobs x {seeds}, ten machines, four cards, planner prior {args.prior}")
    for policy in ("fcfs", "greedy", "plan"):
        runs = []
        for seed in seeds:
            tasks, machines = workload(seed, args.jobs, bursty=not args.ordinary), fleet()
            if args.ordinary:
                ordinary(tasks, machines)
            for m in machines:
                m.facts["gpu_reserves"] = not args.card_claims
            runs.append(replay(tasks, machines, policy))
        show(policy, runs)


if __name__ == "__main__":
    main()
