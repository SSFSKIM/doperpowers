"""Conservative backfill. Rebuild a calendar per machine on each call; keep only
the grants. Each waiter takes its earliest useful finish on *one* calendar.
The places in the future are also the explanation and ETA sent to the client.
"""

import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from statistics import mean, median

from ..wire import UNHEARD_S, too_long
from .plan_api import Decision, Job, Machine

GPU_PRIOR = .22  # median shared card use; see tests/pool_sim.py
LEAST_SHARE = .05
ON_A_CARD = 16
SHORT_S = 120
BOOST_S = 180
DRAIN_S = 600
PATIENT_S = 2700    # once a machine has been kept free for a job so long, only what its limit ends before its turn starts there
QUICK = dict(limit_s=300, cores=4, gb=12, gpu_gb=7)     # who only takes a look and says so goes before the others, one job of a session at a time
STAY_S = 600    # a job for which a machine is kept free goes to another only if it ends so much sooner there
ASIDE_S = 7200  # a background job that has waited this long may cost a machine of its own
IN_LINE = .3    # of its time a thread waited for a processor: then a job uses less than it needs
KNOWN = 3       # runs that went well, from which on a name's own figures are believed
LAST = 10       # and of how many
COMMON = 20     # runs of a project, for what is usual there


# What a cloud that names itself in a machine's facts bills for a GB that goes to another machine, in dollars (Google, December 2026).
WITHIN, NEAR, FAR, OUT = .01, .02, .08, .12     # a region, a continent, the world, all of them in one network; and whatever else
COPY_S = 8                  # seconds that a GB takes
DOLLAR_S = 1200             # so much sooner has a job to end for each dollar that its inputs cost more to bring


def copy_price(facts, to):
    """Dollars for a GB from the machine of these facts to the other's."""
    here, there = facts.get("cloud"), to.get("cloud") or {}
    if not here:
        return 0
    if not here["network"] or here["name"] != there.get("name") or here["network"] != there["network"]:
        return OUT
    if here["zone"] == there["zone"]:
        return 0
    if here["zone"][:-2] == there["zone"][:-2]:
        return WITHIN
    land = {z.partition("-")[0].replace("northamerica", "us") for z in (here["zone"], there["zone"])}
    return NEAR if len(land) == 1 and land <= {"us", "europe"} else .05 if land == {"us", "europe"} else FAR


class _Forecast:
    def __init__(self, history):
        lengths, shares, wholes = defaultdict(list), defaultdict(list), set()
        for run in history:
            key = (run.project, run.name)
            # A project's jobs on a card are of another length than its builds. What failed at once is no measure of a run that does its work.
            whole = run.project, (run.project, bool(run.gpu or run.gpu_gb or run.asked_gpu_gb))
            wholes.update(whole)
            for k in () if run.exit and run.seconds < 5 else (*whole, key, (*key, run.machine)):
                lengths[k].append(run.seconds)
            if run.gpu or run.gpu_gb:
                shares[key].append(run.gpu)
        self.length = {k: max(1, median(v)) for k, v in lengths.items()}
        self.runs = {k: sorted(v) for k, v in lengths.items()}
        self.mean = {k: mean(lengths[k]) for k in wholes if len(lengths[k]) >= 3}
        # A single unusually busy run shouldn't make a job exclusive.
        # Give the prior the weight of three observations.
        self.used, self.usual, self.usual_card = {}, {}, {}
        names, projects, cards = defaultdict(list), defaultdict(list), defaultdict(list)
        for run in history:                 # the latest first
            names[run.project, run.name].append(run)
            if run.asked_gb and run.asked_cores and run.exit == 0 and run.seconds >= 5 and len(projects[run.project]) < 200:     # that did their work
                projects[run.project].append((run.gb / run.asked_gb, run.cores / run.asked_cores))
            if run.asked_gpu_gb and run.exit == 0 and run.seconds >= 5 and len(cards[run.project]) < 200:
                cards[run.project].append(run.gpu_gb / run.asked_gpu_gb)
        for key, runs in names.items():
            if sum(r.exit == 0 for r in runs) >= KNOWN:
                self.used[key] = max(r.gb for r in runs[:LAST]) * 1.25 + .25, median(r.cores for r in runs[:LAST]) * 1.2, max(r.gpu_gb for r in runs[:LAST]) * 1.25 + .25
        for project, ratios in projects.items():
            if len(ratios) >= COMMON:
                gb, cores = (sorted(x) for x in zip(*ratios))
                self.usual[project] = max(.05, gb[len(gb) * 9 // 10] * 1.1), cores[len(cores) * 3 // 4]
        # The median, not more: a program has its peak for a small part of its run (Palladion's: at one minute in six the card held half of what
        # those on it took at most), and for one of them there is always room to reach its claim.
        for project, ratios in cards.items():
            if len(ratios) >= COMMON:
                self.usual_card[project] = max(.05, median(ratios) * 1.1)
        usual = defaultdict(list)
        for run in history:
            if (run.gpu or run.gpu_gb) and len(usual[run.project]) < 200:
                usual[run.project].append(run.gpu)
        self.prior = {k: max(LEAST_SHARE, mean(v)) for k, v in usual.items() if len(v) >= COMMON}
        self.gpu = {k: (median(v) * len(v) + 3 * self.prior.get(k[0], GPU_PRIOR)) / (len(v) + 3) for k, v in shares.items()}

    def estimate(self, job):
        s = job.submission
        key = (s["project"], s.get("name") or s["command"])
        seconds, limit = self.length.get(key), s.get("limit_s")
        if not seconds:
            # A limit is there for the worst case: Palladion's were some twenty times what the jobs took. And of what isn't known the
            # mean, not the median: a few long ones are what a slow machine would cost.
            usual = self.mean.get((key[0], bool(s["needs"].get("gpu"))), self.mean.get(key[0]))
            seconds = min(usual, limit) if usual and limit else usual or limit or self.length.get(key[0], 120)
        # Limit only the forecast: even a finite time limit can round to an empty
        # span or overflow on a busy host when multiplied by the slowdown.
        seconds = min(2 ** 31, max(1, seconds))
        return _Request(job, s["needs"], key, seconds, self.gpu.get(key, self.prior.get(key[0])), *self.expected(job, key))

    def expected(self, job, key):
        """(GB, processors, GB of a card) to keep for it: what the runs before it used, not what it asks for. Its limit stays what it asks for; a job
        that outgrows this where there is no more is run again with all of it (`full`)."""
        needs = job.submission["needs"]
        most = needs.get("gpu_gb") or 4 if needs.get("gpu") else 0
        gb, cores, card = self.used.get(key) or (*(part * needs[k] for part, k in zip(self.usual.get(key[0], (1, 1)), ("gb", "cores"))),
                                                 self.usual_card.get(key[0], 1) * most)
        if job.state != "queued":
            gb = needs["gb"] if job.reserve_gb is None else job.reserve_gb
            card = most if job.reserve_gpu_gb is None else job.reserve_gpu_gb
        if job.full:
            gb, card = needs["gb"], most
        return min(needs["gb"], max(.25, gb)), min(needs["cores"], max(.25, cores)), min(most, max(.25, card))

    def left(self, q, machine, elapsed, beside=1):
        """How much longer a job runs that has run for `elapsed`: as those did that ran longer than that. Lengths are spread so widely
        that one past its median has more before it than behind it (Palladion's: 4 minutes at 2, 6 at 8). With `beside` jobs at once: when
        the last of so many ends, at the median."""
        def longer(key, least):
            runs = self.runs.get(key, ())
            i = bisect_right(runs, elapsed)
            n = len(runs) - i
            at = n * .5 ** (1 / beside)
            return (runs[i + math.ceil(at) - 1] + runs[min(i + math.floor(at), len(runs) - 1)]) / 2 - elapsed if n >= least else None
        left = longer((*q.key, machine), 1) or longer(q.key, 1)
        if left is None:
            left = longer((q.key[0], bool(q.needs.get("gpu"))), 3) or longer(q.key[0], 3) or (q.seconds - elapsed if q.seconds > elapsed else elapsed)
        limit = q.job.submission.get("limit_s")
        return max(10, min(left, limit - elapsed) if limit else left)


@dataclass(slots=True)
class _Request:
    job: Job
    needs: dict
    key: tuple
    seconds: float
    share: float | None
    gb: float
    cores: float
    gpu_gb: float
    quick: bool = False

    def looks(self):
        """Whether it is a look at something: small, over within minutes by its own limit, and beside others."""
        s, n = self.job.submission, self.needs
        return (isinstance(s.get("by"), str) and (s.get("limit_s") or math.inf) <= QUICK["limit_s"] and n["cores"] <= QUICK["cores"] and n["gb"] <= QUICK["gb"]
                and (n.get("gpu_gb") or 0) <= QUICK["gpu_gb"] and not (n.get("alone") or n.get("risky") or s.get("background")))

    def rank(self, now):
        """Looks before the others. But one after the other could keep a machine from ever being free for whom it is kept free, and one job
        after the other that has a machine alone keeps looks from it: so only a look that has waited goes before such a job, and none before
        one that has been the next for long."""
        if self.job.stay:
            return 0 if now - (self.job.head or now) >= PATIENT_S else 2
        return 4 if not self.quick else 1 if now - self.job.submitted >= DRAIN_S else 3

    def priority(self, now):
        # A bounded head start, not a separate short queue.
        return (self.job.turn is None, self.job.turn or 0, not self.job.first, self.job.submission.get("background", False),
                self.rank(now),
                self.job.submitted - (BOOST_S if self.seconds < SHORT_S else 0), self.job.id)

    def demand(self, now):
        j, n = self.job, self.needs
        cores, gb, gpu = self.cores, self.gb, self.share
        aside = j.submission.get("background", False)
        if aside:       # it is to have idle processors, not to share them with others that wait for them too: that is slower for all
            cores = n["cores"]
        if j.state == "running" and j.use.get("gb"):
            gb = max(gb, min(n["gb"], j.use["gb"] * 1.1), j.use["gb"])      # beyond its claim too: it may be while there is room
        if j.state == "running" and j.began is not None and now - j.began >= 20:
            if j.use.get("cores") is not None:
                # It needs no more than it uses, unless it stands in line for processors: many at once would each seem to need little.
                in_line = j.use.get("short", 1 if aside else 0) > IN_LINE
                cores = min(n["cores"], max(.25, j.use["cores"] * 1.2, cores if in_line else 0))
            if j.use.get("gpu") is not None:
                gpu = j.use["gpu"]
        most = n.get("gpu_gb") or 4
        card = max(self.gpu_gb, j.use.get("gpu_gb") or 0) if j.state == "running" else self.gpu_gb
        share = GPU_PRIOR if gpu is None else min(1, max(LEAST_SHARE, gpu * 1.15))
        return _Demand(j.id, cores, gb, share if n.get("gpu") else 0,
                       card, max(most, card), n.get("risky", False), n.get("alone", False), aside, j.full or j.state != "queued" and not j.again)


@dataclass(slots=True)
class _Demand:
    job: int
    cores: float
    gb: float
    gpu: float
    gpu_gb: float
    gpu_most: float         # what it may grow to
    risky: bool
    alone: bool
    aside: bool = False
    sure: bool = False      # it is not run again where a card has no memory for it


@dataclass(slots=True)
class _Span:
    """Free until the next change. A card holds (time free, GB free, occupants, GB that the one of them with the most to go may still grow by
    beyond what is kept for it, whether one of them could not run again)."""
    start: float
    cores: float
    gb: float
    cards: dict
    occupants: tuple = ()
    alone: bool = False
    most: float = math.inf  # jobs at a time, where the pool has only a part of the machine
    part: float = 1         # of what that one may still grow by, how much its runner wants kept free on a card
    aside: float = 0        # processors of background work, which its runner gives next to none when others want them

    def take(self, d, card):
        self.cores -= d.cores
        self.aside += d.cores * d.aside
        self.gb -= d.gb
        self.alone |= d.alone
        self.occupants += ((d, card),)
        # A card may have disappeared while its grant is still live.
        if card in self.cards:
            free, gb, count, grows, sure = self.cards[card]
            self.cards[card] = (free - d.gpu, gb - d.gpu_gb, count + 1, max(grows, d.gpu_most - d.gpu_gb), sure or d.sure)

    def room(self, d):
        return self.cores if d.aside else self.cores + self.aside

    def blocker(self, d, card):
        if self.alone or d.alone and self.occupants or len(self.occupants) >= self.most:
            return "alone"
        if d.gb > self.gb:
            return "memory"
        if d.cores > self.room(d) + 1e-8:
            return "cores"
        if card is not None:
            free, gb, count, grows, sure = self.cards[card]
            if d.gpu_gb + max(grows, d.gpu_most - d.gpu_gb) * (1 if sure or d.sure else self.part) > gb + 1e-8:
                return "gpu-memory"
            if count >= ON_A_CARD or d.gpu > free + 1e-8:
                return "gpu"
        return None

    def holders(self, kind, card, d):
        if kind in ("gpu-memory", "gpu"):
            return [u.job for u, c in self.occupants if c == card]
        if kind == "alone" and not d.alone:
            return [u.job for u, _ in self.occupants if u.alone or len(self.occupants) >= self.most]
        if kind == "cores" and not d.aside:
            return [u.job for u, _ in self.occupants if not u.aside]
        return [u.job for u, _ in self.occupants]


@dataclass(slots=True)
class _Place:
    host: "_Calendar"
    start: float
    finish: float
    gpu: int | None
    workspace: str | None
    block: tuple | None
    stretch: float
    demand: "_Demand"
    most: float         # it is over by then, if it keeps to its limit or its estimate
    toll: float = 0     # what bringing its inputs there costs, as seconds that it would have to end sooner for that

    def reason(self, d, now):
        if not self.block:
            return _reason(self.host.name, "starting", "it is starting up", until=self.start)
        kind, span = self.block
        holders = span.holders(kind, self.gpu, d)
        what = {"gpu-memory": "GPU memory", "gpu": "GPU time", "alone": "exclusive use"}.get(kind, kind)
        if kind.startswith("gpu"):
            what += f" on card {self.gpu}"
        verb = "reserved for" if span.start > now else "held by"
        text = "waiting to run alone after" if d.alone else f"{what} {verb}"
        return _reason(self.host.name, kind, text, holders, self.start)


def _reason(machine, kind, text, holders=(), until=None):
    if machine:
        text = f"{machine}: {text}"
    if holders:
        text += " " + ", ".join(f"#{n}" for n in holders)
    return dict(kind=kind, machine=machine, holders=list(holders), until=until, text=text)


def _heard(m, now):
    return m and m.heard is not None and now - m.heard < UNHEARD_S


def eligible(s, required, machines):
    """Hard constraints, even when a dependency or recovery prevents placement.
    A machine yet to report may fit. Project permission alone can change independently."""
    on, needs = s.get("on"), s["needs"]
    matches, denied, too_small, nearest = [], None, None, 0
    for m in machines:
        if required and required != m.name or on and on not in (m.name, m.kind):
            continue
        if m.state == "gone":
            continue
        if "*" not in m.projects and s["project"] not in m.projects:
            denied = _reason(m.name, "project", f"it takes no jobs of {s['project']}")
            continue
        f = m.facts
        if f and needs.get("os") and needs["os"] != f["os"]:
            told, text = 0, "wrong operating system"
        elif f and needs.get("gpu") and not f["gpus"]:
            told, text = 1, "machine too small"
        elif f and (needs["gb"] > f["gb"] - f["reserve_gb"] or needs["cores"] > f["cores"]
                    or needs.get("gpu") and not any(g["gb"] >= (needs.get("gpu_gb") or 4) for g in f["gpus"])):
            told, text = 2, "machine too small"
        elif f and f.get("share") and not f.get("line") and (needs.get("alone") or needs.get("risky")):
            told, text = 3, "the pool has only a part of it, where nothing runs --alone or --risky"
        elif f and f.get("line") and not s.get("limit_s"):
            told, text = 3, "its line goes by the time each job may take: give it a --limit"
        elif f and (long := too_long(f.get("share"), s)):
            told, text = 3, long
        else:
            matches.append(m)
            continue
        if told >= nearest:         # of the machine that comes nearest to taking it: what is to be changed for that
            nearest, too_small = told, _reason(m.name, "none-fits", text)
    return matches, None if matches else too_small or denied or _reason(required or on, "none-fits", "no eligible machine")


class _Calendar:
    def __init__(self, m: Machine, now, active, reserved, forecast):
        self.name, self.machine, self.now = m.name, m, now
        self.guards, self.strict = [], False
        self.empty = now    # when the last of what runs there ends: later than any one of them is expected to
        self.failure = None
        # Its own line, where others' jobs stand too, says when each begins: whatever may run there goes there at once.
        self.line = bool(m.facts and m.facts.get("line"))
        if m.away:
            self.failure = ("off", m.away[0])
        elif m.awaiting_copy and m.ready is None:
            self.failure = ("recover", "waiting for a backup that includes this machine")
        elif m.ready is not None:
            f = m.facts
            self.now = now = max(now + 1, m.ready)      # never at once: only a report shows that it is up
            self.outside = 0
            self.projects, self.pinned, self.busy = {w["project"] for w in m.workspaces}, {w["id"]: w for w in m.workspaces}, {}
            self.idle = {k: w for k, w in self.pinned.items() if k not in reserved | m.reserved}
            self.spans = [_Span(now, f["cores"], f["gb"] - f["reserve_gb"], {g["index"]: (1, g["gb"], 0, 0, False) for g in f["gpus"]}, part=f.get("gpu_room", 1))]
            return
        elif not _heard(m, now) or not m.facts:
            self.failure = ("unreachable", "no recent report")
        elif m.state != "open" or not m.now.get("open"):
            self.failure = ("local-rule", m.now.get("why") or f"machine is {m.state}")
        elif m.now["disk_free_gb"] < (threshold := m.now.get("disk_wanted_gb", 20) / 2):
            self.failure = ("disk", f"less than {threshold:g} GB free")
        elif m.now["disk_free_gb"] - m.now.get("disk_coming_gb", 0) < threshold / 2:
            self.failure = ("disk", f"{m.now['disk_free_gb']:g} GB free, of which its jobs will take about {m.now['disk_coming_gb']:g}")
        if self.failure:
            return

        # The runner reports *all* load. Take off outsiders once, then
        # account for the pool ourselves, including grants not yet seen.
        f, live = m.facts, m.now
        # A runnable thread outside the pool has no predicted end. It
        # slows a job down, but can't keep a whole machine off the market.
        self.outside = max(0, live.get("load_cores", live["busy_cores"] - live["pool_cores"]))
        cores = f["cores"]
        used = sum(q.job.use.get("gb") or 0 for q in active)
        gb = min(f["gb"] - f["reserve_gb"], live["free_gb"] + used)
        card_load = {g["index"]: g for g in live["gpus"]}
        cards = {}
        for g in f["gpus"]:
            i = g["index"]
            report = card_load[i]
            pool = sum(q.job.use.get("gpu") or 0 for q in active if q.job.gpu == i)
            free = 1 - max(0, report["use"] - pool)
            promised = sum(max(q.needs.get("gpu_gb") or 4, q.job.use.get("gpu_gb") or 0) for q in active if q.job.gpu == i)
            other = max(0, report["used_gb"] - min(promised, report["pool_gb"]))
            cards[i] = (free, g["gb"] - other, 0, 0, False)
        self.spans = [_Span(now, cores, gb, cards, most=(f.get("share") or {}).get("jobs") or math.inf, part=f.get("gpu_room", 1))]
        self.projects = {w["project"] for w in m.workspaces}
        reserved = reserved | m.reserved
        self.idle = {w["id"]: w for w in m.workspaces if not w["busy"] and w["id"] not in reserved}
        self.pinned = {w["id"]: w for w in m.workspaces}
        self.busy = {}
        for q in active:
            j = q.job
            # One that outlives every guess still holds the machine: it is
            # guessed anew at each report.
            elapsed = max(0, now - j.began) if j.began is not None else 0
            end = now + forecast.left(q, m.name, elapsed)
            self.empty = max(self.empty, end, now + forecast.left(q, m.name, elapsed, len(active)))
            self.book(now, end, q.demand(now), j.gpu)
            if j.workspace:
                self.idle.pop(j.workspace, None)
                self.busy[j.workspace] = (j.id, end)
        if self.empty > now:
            self.split(self.empty)

    def split(self, when):
        spans = self.spans
        i = bisect_left(spans, when, key=lambda s: s.start)
        if i == len(spans) or spans[i].start != when:
            s = spans[i - 1]
            spans.insert(i, _Span(when, s.cores, s.gb, s.cards.copy(), s.occupants, s.alone, s.most, s.part, s.aside))
        return i

    def book(self, start, end, d, card):
        a, b = self.split(start), self.split(end)
        for i in range(a, b):
            self.spans[i].take(d, card)

    def reserve(self, p, d, age, head, turn=None):
        if self.line:
            return self.busy.update({p.workspace: (d.job, p.finish)} if p.workspace else {})
        self.book(p.start, p.finish, d, p.gpu)
        for guard in self.guards:
            if p.finish <= guard < p.start + p.most:        # it may be there still: another beside it then would be one too many
                self.book(guard, guard + 1, d, p.gpu)
        if p.workspace:
            self.idle.pop(p.workspace, None)
            self.busy[p.workspace] = (d.job, p.finish)
        if (turn is not None or age >= DRAIN_S and not self.guards) and p.start > self.now:
            # Repeatedly underestimated backfills could postpone this
            # reservation forever. Require new work to fit *beside* it, or
            # to be over in time whatever happens.
            self.guards.append(p.start)
            self.strict = self.strict or turn is not None or head is not None and self.now - head >= PATIENT_S
            return True

    def blocked(self, d):
        if self.failure or self.line:
            return self.failure
        cores = self.machine.facts["cores"]
        if self.spans[0].occupants:     # what is measured beside them is theirs in part; it is looked at again once they are gone
            # But somebody's build beside them is no such error, and to empty the machine for a job that then can't start costs all the others.
            # On 28 December one GPU machine was emptied six times in 90 minutes for a timed run, and each time others took it.
            # (Where jobs have no control groups of their own, `reserves`, their threads can't be told from others' that well.)
            if d.alone and "load_cores" in self.machine.now and self.machine.facts.get("reserves") and self.outside >= max(2, cores / 8):
                return "cores", "processor load outside the pool"
            return
        if d.alone and self.outside >= max(.25, cores / 20):        # people connected and copies are never quite nothing
            return "cores", "processor load outside the pool"
        if d.alone and any(free < 1 for free, *_ in self.spans[-1].cards.values()):
            return "gpu", "card in use outside the pool"

    def place(self, q, d, forecast):
        """One possible placement, or why not. The last span (after all
        releases) accounts only for load outside the queue."""
        s, ws = q.job.submission, q.job.workspace
        if ws in self.busy:
            holder, end = self.busy[ws]
            return None, _reason(self.name, "workspace", "workspace held by", [holder], end)
        if ws:
            w = self.pinned.get(ws)
            if not w or w["project"] != s["project"]:
                return None, _reason(self.name, "workspace", "workspace unavailable")
            if w["busy"]:
                return None, _reason(self.name, "workspace", "workspace held by", [w["job"]])
        base = self.spans[-1]
        seconds = forecast.length.get((*q.key, self.name), q.seconds)
        if self.line:
            cards = [g["index"] for g in self.machine.facts["gpus"] if g["gb"] >= d.gpu_most] if d.gpu else [None]
            return _Place(self, self.now, self.now + seconds, cards[0], ws, None, 1.0, replace(d, gb=q.needs["gb"], gpu_gb=d.gpu_most), seconds), None
        if not ws:
            # The worktree's own latest, else the one left alone longest: a session may come back to a newer one with `--in`.
            ours = [w for w in self.idle.values() if w["project"] == s["project"]]
            same = [w for w in ours if w["worktree"] == s["worktree"]]
            if ours:
                ws = max(same, key=lambda w: w["job"] or 0)["id"] if same else min(ours, key=lambda w: w["job"] or 0)["id"]
        # A long parallel build can spend minutes bringing a toolchain
        # up cold; another checkout on a warm host costs about 14 s.
        if (not d.gpu and d.cores >= 2 and seconds >= SHORT_S and not q.job.inputs
                and (s.get("limit_s") or q.key in forecast.length)):
            if s["project"] not in self.projects:
                seconds += min(240, seconds)
            elif not ws or self.pinned[ws]["worktree"] != s["worktree"]:
                seconds += 14
        away = [item for item in q.job.inputs if item["machine"] != self.name]
        seconds += sum(10 + COPY_S * (item.get("gb") or 0) for item in away)
        if not self.machine.facts.get("reserves"):      # its runner holds jobs to their limits alone
            d = replace(d, gb=q.needs["gb"])
        if d.gpu and not self.machine.facts.get("gpu_reserves"):
            d = replace(d, gpu_gb=d.gpu_most, gpu=1 if d.risky else d.gpu)      # nor does it let one that is risky share a card
        best, why = None, None
        for card in [g["index"] for g in self.machine.facts["gpus"] if g["gb"] >= d.gpu_most] if d.gpu else (None,):
            if kind := base.blocker(d, card):
                why = _reason(self.name, kind, f"{kind} unavailable with the current load outside the pool")
                continue
            p = self.first_gap(d, card, seconds, ws, 60 + min(s.get("limit_s") or math.inf, math.inf if self.strict else seconds))
            if not best or p.finish < best.finish:
                best = p
        if best:
            best.toll = DOLLAR_S * sum(item["gb"] * copy_price(item["from"], self.machine.facts) for item in away if item.get("gb") and item.get("from"))
        return best, why

    def first_gap(self, d, card, seconds, ws, most):
        # A start need only be considered at a release. Cross a change
        # *inside* the proposed run only when the job fits on both sides.
        start, block, stretch = self.now, None, 1.0
        for i, span in enumerate(self.spans):
            if self.outside and span.start == start:
                capacity = self.machine.facts["cores"]
                stretch = max(1, (capacity - span.room(d) + self.outside + d.cores) / capacity)
            if span.start >= start + seconds * stretch and not any(span.start <= guard < start + most * stretch for guard in self.guards):
                break
            if d.alone and span.start < self.empty:
                block = ("alone", span if span.occupants or not block else block[1])
                start = self.spans[i + 1].start
            elif kind := span.blocker(d, card):
                block = (kind, span)
                start = self.spans[i + 1].start  # final span known to fit
        return _Place(self, start, start + seconds * stretch, card, ws, block, stretch, d, most * stretch)


def _candidates(q, d, calendars, by_name, now):
    j = q.job
    possible, reason = eligible(j.submission, j.machine, by_name.values())
    if not possible:
        return [], reason
    for item in j.inputs:
        if item["machine"] and not _heard(by_name.get(item["machine"]), now):        # None: the coordinator has it
            return [], _reason(item["machine"], "input", "cannot reach output of", [item["job"]])
    candidates = []
    for m in possible:
        h = calendars[m.name]
        if m.name in j.refusals:
            retry = j.refusals[m.name]
            if not reason or not reason["until"] or retry["until"] < reason["until"]:
                reason = retry
            continue
        why = h.blocked(d)
        if not why:
            candidates.append(h)
        elif not reason:
            reason = _reason(h.name, *why)
    return candidates, reason


def _choose(places, demand, scarce, now):
    # For close finishes take the machine others need least. Preserve
    # cards for GPU jobs even when none happens to be waiting right now.
    # Then what costs anyway, and of the machines that go when they are
    # idle the fullest: so the emptiest runs dry.
    # What an input costs to bring counts as time.
    best = min(p.finish + p.toll for p in places)
    cutoff = best + max((best - now) * .1, 5)

    def tie(p):
        f = p.host.machine.facts
        return (p.start > now, scarce[p.host.name], bool(f["gpus"]) and not demand.gpu,
                p.host.machine.goes, p.host.spans[0].cores if p.host.machine.goes else 0,
                p.finish + p.toll, f["gb"], f["cores"], p.host.name)

    return min((p for p in places if p.finish + p.toll <= cutoff), key=tie)


def plan(now, jobs, machines, history):
    """Return one Decision per queued job in priority order. No input is mutated."""
    forecast = _Forecast(history)
    active, reserved = defaultdict(list), defaultdict(set)
    waiting, by_name = [], {m.name: m for m in machines}
    for job in jobs:
        q = forecast.estimate(job)
        if job.state != "queued":
            active[job.machine].append(q)
        else:
            waiting.append(q)
            if job.workspace:
                reserved[job.machine].add(job.workspace)

    # One look of a session at a time: so work cut into pieces gains nothing, and who looks, changes a line and looks again never waits.
    looking = {q.job.submission["by"] for each in active.values() for q in each if q.looks()}
    for q in sorted(waiting, key=lambda q: (q.job.submitted, q.job.id)):
        if q.looks() and q.job.submission["by"] not in looking:
            looking.add(q.job.submission["by"])
            q.quick = True

    calendars = {m.name: _Calendar(m, now, active[m.name], reserved[m.name], forecast) for m in machines}
    queue, scarce = [], Counter()
    for q in waiting:
        d = q.demand(now)
        queue.append((q, d, *_candidates(q, d, calendars, by_name, now)))
    queue.sort(key=lambda e: e[0].priority(now))
    for _, _, candidates, _ in queue:
        if len(candidates) == 1:
            scarce[candidates[0].name] += 1

    decisions = []
    wanted = {h.name for _, d, candidates, _ in queue if d.gpu for h in candidates
              if any(not h.spans[-1].blocker(d, card) for card in h.spans[-1].cards)}
    for q, d, candidates, reason in queue:
        places = []
        for h in candidates:
            place, why = h.place(q, d, forecast)
            if place:
                places.append(place)
            else:
                reason = why
        if len(candidates) == 1:
            scarce[candidates[0].name] -= 1
        if not d.gpu:       # the processors beside a card are for those that wait for the card
            places = [p for p in places if p.host.name not in wanted] or places
        if places and d.aside and not q.job.machine and now - q.job.submitted < ASIDE_S:
            # It takes room beside work that somebody waits for, and holds no machine that could go.
            places = [p for p in places if not p.host.machine.goes or any(not u.aside for u, _ in p.host.spans[0].occupants)]
            if not places:
                reason = _reason(None, "aside", "a background job takes room beside other jobs, or a machine of its own once it has waited two hours",
                                 until=q.job.submitted + ASIDE_S)
        if not places:
            decisions.append(Decision(d.job, reason=reason))
            continue
        p = _choose(places, d, scarce, now)
        if q.job.stay and p.start > now:    # at each new estimate another machine would seem the soonest, and none would ever be free
            p = next((x for x in places if x.host.name == q.job.stay and x.finish < p.finish + STAY_S), p)
        d = p.demand
        head = bool(p.host.reserve(p, d, 0 if q.quick else now - q.job.submitted, q.job.head, q.job.turn))
        alternatives = [dict(machine=a.host.name, start=a.start, finish=a.finish, gpu=a.gpu, stretch=a.stretch)
                        for a in places if a is not p]
        start = p.start == now
        decisions.append(Decision(d.job, p.host.name if start else None, None if start else p.reason(d, now),
                                  p.workspace, p.gpu, p.finish, alternatives, d.gb, d.gpu_gb if d.gpu else None, head, p.stretch))
    return decisions
