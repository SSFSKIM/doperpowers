"""What the machines cost, for whom, and what was wasted, from the record alone.

Two rules decide what is counted. A cost is what the cloud bills, as far as the record knows the price; a machine without a
price has its hours and no cost. A wait is called waste only when some machine had room, by the measure the planner itself
goes by, that nobody used then or later: each job is moved alone into such room, all others stay where they really were, and
the room it takes is gone for the next. In doubt (how long it takes on another machine, whether that one was warm) the pool
is taken to have been right. So the seconds are the least that was lost, and they may be added up."""

import json
import math
import re
import sqlite3
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from statistics import median
from types import SimpleNamespace

from .. import wire
from . import hosts
from .fleet import IDLE_S
from .plan import OUT, SHORT_S, _Calendar, _Forecast, _Span, copy_price, eligible
from .plan_api import History, Job, Machine

LEAST_S = 60            # shorter waits and gains are not told
BEFORE_S = 3 * 86400    # of jobs that were over before the report's time, which tell what was warm and how long work takes
LOOK_S = 4 * 3600       # of its wait, in which room is looked for: a long queue must not make the report itself a load
RUNS = 3                # of the same name, before anything is said of what it asks for


@dataclass(slots=True, eq=False)
class _Run:
    """One attempt that had its place on a machine: from the grant, since the room is taken from then on."""
    job: SimpleNamespace
    attempt: int
    machine: str
    start: float
    end: float
    gpu: int | None
    cores: float | None     # used, on average, by the processor time at its end
    cut: bool               # the machine went away under it
    card: tuple | None      # of a job that had a card and is over: (seconds there, those with nothing of it on the card, of the card's time used)
    copied: float           # GB of outputs that were fetched from other machines for it, as they went over the line
    billed: float           # and those of them that left a cloud that bills for it
    toll: float             # dollars that this cost
    h: float = 0
    unpriced_h: float = 0
    cost: dict = field(default_factory=dict)


def report(store, since, until):
    until = min(until, store.clock())
    if not since < until:
        raise ValueError("expected a time before now, and an end after it")
    past = _read(store, since, until)
    machines = [_account(m, past) for m in past.machines.values()]
    machines = [m for m in machines if m["on_h"] or m["off_h"] or m["cost"]]
    waits, wasted = _waits(past)
    cost = defaultdict(lambda: dict(total=0, jobs=0, idle=0, off=0))
    for m in machines:
        for part, name in (("cost", "total"), ("idle_cost", "idle"), ("off_cost", "off")):
            for currency, amount in m[part].items():
                cost[currency][name] += amount
                cost[currency]["jobs"] += amount if part == "cost" else -amount
    idle = [gap for m in machines for gap in m.pop("gaps")]
    runs = [r for m in past.machines.values() for r in m.runs if r.h]
    found = {
        "from": since, "to": until, "cost": cost,
        "machines": sorted(machines, key=lambda m: (-sum(m["cost"].values()), -m["on_h"], m["name"])),
        "unpriced": sorted(m["name"] for m in machines if m["unpriced_h"]),
        "projects": _by(runs, "project"), "sessions": _by(runs, "project", "by"),
        "used": _used(past, machines), "made": _made(past), "waits": waits, "waste": wasted, "cards": _cards(runs), "copied": _copied(runs), "sent": _sent(past), "compiled": _compiled(store.path / "cache-use.json", since, until), "idle": sorted(idle, key=lambda g: -g["h"]), "asked": _asked(past),
        "starts": _starts(past), "failed_starts": _failed(past),
        "cut_short": [dict(job=r.job.id, name=r.job.name, project=r.job.project, machine=r.machine, h=r.h, cost=r.cost)
                      for r in runs if r.cut],
        "first": past.first, "first_jobs": [dict(r) for r in past.first_jobs], "hosts": hosts.costs(past.hosts, since, until)}
    return _rounded(found)


def _rounded(value):
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_rounded(v) for v in value]
    return round(value, 4) if isinstance(value, float) else value


def _add(cost, more):
    for currency, amount in more.items():
        cost[currency] = cost.get(currency, 0) + amount


# --- the record ---------------------------------------------------------------------------------------------------------


def _read(store, since, until):
    """In a reader of its own, as a copy of the record is made: reports and grants go on beside it."""
    with closing(sqlite3.connect(store.path / "record.sqlite", isolation_level=None)) as db:
        db.row_factory = sqlite3.Row

        def rows(sql, *args):
            return [dict(r) for r in db.execute(sql, args)]
        db.execute("BEGIN")
        db.execute("CREATE TEMP TABLE mine(id INTEGER PRIMARY KEY)")
        # Whatever was there in this time, however long ago it was submitted. A machine declared lost may tell an end after its job's.
        db.execute("INSERT INTO mine SELECT id FROM jobs WHERE submitted<? AND (ended>=? OR ended IS NULL)", (until, since))
        db.execute("INSERT OR IGNORE INTO mine SELECT a.job FROM attempts a JOIN jobs j ON j.id=a.job WHERE j.state IN ('lost','cancelled') "
                   "AND a.granted<? AND json_extract(a.end,'$.ended')>=?", (until, since))
        # What these waited for, and some history.
        db.execute("INSERT OR IGNORE INTO mine SELECT json_extract(dep.value,'$.job') FROM jobs j, json_each(j.submission,'$.after') dep "
                   "WHERE j.id IN (SELECT id FROM mine) AND dep.type='object'")
        states = "','".join(("queued", "granted", "running", *wire.FINAL))
        db.execute(f"INSERT OR IGNORE INTO mine SELECT id FROM jobs WHERE state IN ('{states}') AND submitted>=? AND submitted<?", (since - BEFORE_S, until))
        jobs = rows("SELECT id,submission,submitted,state,ended FROM jobs WHERE id IN (SELECT id FROM mine)")
        attempts = rows("SELECT a.job,a.attempt,a.machine,a.granted,a.state,a.end,json_extract(a.grant_body,'$.gpu') AS gpu,json_extract(a.report,'$.workspace.copied_gb') AS copied,json_extract(a.report,'$.workspace.copied_from') AS copied_from,json_extract(a.report,'$.began') AS began "
                        "FROM attempts a WHERE a.job IN (SELECT id FROM mine) ORDER BY a.job,a.attempt")
        used = rows("SELECT * FROM use_history WHERE job IN (SELECT id FROM mine)")
        before = rows("SELECT * FROM use_history WHERE job<(SELECT max(id) FROM mine) AND job NOT IN (SELECT id FROM mine) ORDER BY job DESC LIMIT 5000")
        machines = rows("SELECT name,config,facts,power FROM machines")
        spans = rows('SELECT machine,since,until,"is",price FROM power_spans WHERE since<? AND (until IS NULL OR until>?) ORDER BY since',
                     until, since)
        born = dict(tuple(r) for r in db.execute("SELECT machine,min(since) FROM power_spans GROUP BY machine"))
        changes = rows("SELECT machine,what,made,why,state,ended,error FROM changes WHERE made<? AND (ended IS NULL OR ended>=?) ORDER BY id",
                       until, since)
        kinds = {r["name"]: json.loads(r["spec"]) for r in rows("SELECT name,spec FROM kinds")}
        agents = rows("SELECT * FROM host_spans WHERE since<? AND (until IS NULL OR until>?) ORDER BY since", until, since)
        windows = rows("SELECT * FROM first_windows WHERE until>? ORDER BY until", since)
        named = rows("SELECT f.job,f.why,f.by,json_extract(j.submission,'$.project') project FROM first_jobs f JOIN jobs j ON j.id=f.job "
                     "WHERE f.at<? AND (j.ended IS NULL OR j.ended>?) ORDER BY f.turn", until, since)
        samples = {m["name"]: [tuple(r) for r in db.execute("SELECT minute,sample FROM samples WHERE machine=? AND minute BETWEEN ? AND ?",
                                                             (m["name"], int(since // 60) - 1, int(until // 60)))] for m in machines}
        db.execute("COMMIT")

    past = SimpleNamespace(store=store, since=since, until=until, first=windows, first_jobs=named, changes=changes, jobs={}, machines={}, used=used, hosts=agents,
                           before=before)
    for m in machines:
        config, power = json.loads(m["config"]), json.loads(m["power"] or "{}")
        kind = kinds.get(config.get("kind"), {})
        ours = (config.get("cloud") or {}).get("name", "").startswith("dcp-")
        # Paid from the moment it was made, which its first sign of life comes after. What a machine cost before somebody added it
        # is not the pool's.
        first = born.get(m["name"])
        past.machines[m["name"]] = SimpleNamespace(
            name=m["name"], config=config, power=power, facts=json.loads(m["facts"] or "{}"), born=first, made=first and (min(first, power.get("made") or first) if ours else first), ours=ours, runs=[], spans=[],
            samples={minute: json.loads(sample) for minute, sample in samples[m["name"]]}, idle=kind.get("idle") or IDLE_S)
    for s in spans:
        past.machines[s["machine"]].spans.append(SimpleNamespace(
            start=s["since"], end=s["until"] or until, open=s["until"] is None, on=s["is"] == "on", price=json.loads(s["price"] or "null") or {}))
    for j in jobs:
        s = json.loads(j["submission"])
        past.jobs[j["id"]] = SimpleNamespace(
            id=j["id"], submission=s, submitted=j["submitted"], state=j["state"], ended=j["ended"], project=s["project"], by=s.get("by") or "",
            name=s.get("name") or s["command"], needs=s["needs"], background=bool(s.get("background")), runs=[])
    _place_runs(past, attempts)
    return past


def _place_runs(past, attempts):
    for a, after in zip(attempts, [*attempts[1:], None]):
        job, m = past.jobs.get(a["job"]), past.machines.get(a["machine"])
        if not job or not m or a["state"] == "refused":
            continue
        end = json.loads(a["end"]) if a["end"] else None
        if end:
            ended = end["ended"]
        else:       # it never told its end: over at the latest when its job was, began again, or its machine went away
            ended = min([past.until, *([job.ended] if job.ended else []), *([after["granted"]] if after and after["job"] == a["job"] else []),
                         *next(([s.end] for s, more in zip(m.spans, [*m.spans[1:], None])
                                if s.on and s.end > a["granted"] and not (more and more.on and more.start == s.end)), [])])
        seconds = end and end["ended"] - end["began"]
        if m.facts.get("line"):         # until its turn in the machine's own line it keeps nobody from anything
            a["granted"] = min(ended, (end or {}).get("began") or a["began"] or past.until)
        billed = [(gb, past.machines[name].facts) for name, gb in json.loads(a["copied_from"] or "{}").items()
                  if name in past.machines and past.machines[name].facts.get("cloud")]
        run = _Run(job, a["attempt"], a["machine"], a["granted"], max(ended, a["granted"]), a["gpu"],
                   end["cpu_s"] / seconds if seconds and seconds > 0 and end.get("cpu_s") is not None else None,
                   a["state"] == "lost" or bool(end) and end["why"] == "interrupted" or not end and job.state == "lost",
                   (seconds, end["gpu_off_s"], end.get("gpu_s") or 0) if seconds and end.get("gpu_off_s") is not None else None, a["copied"] or 0,
                   sum(gb for gb, _ in billed), sum(gb * copy_price(facts, m.facts) for gb, facts in billed))
        job.runs.append(run)
        if run.end > past.since and run.start < past.until:
            m.runs.append(run)


# --- cost ---------------------------------------------------------------------------------------------------------------


def _share(needs, facts):
    """The largest part of the machine that the job's figures keep from others."""
    cards = facts.get("gpus") or []
    card = max((g["gb"] for g in cards), default=0)
    gpu = min(1, (needs.get("gpu_gb") or 4) / card) / len(cards) if card and needs.get("gpu") else 0
    return max(needs["cores"] / (facts.get("cores") or 1), needs["gb"] / (facts.get("gb") or 1), gpu)


def _stretches(m, past):
    """[(from, to, on, price)] of a machine, in order. One the pool doesn't switch is on in the minutes it reported in."""
    found = []
    for s in m.spans:
        start = s.start
        if s.on and start == m.born:
            start = m.made
        found.append((max(start, past.since), min(s.end, past.until), s.on, s.price))
    known = m.made or past.until
    seen = sorted([(minute * 60, minute * 60 + 60) for minute in m.samples] + [(r.start, r.end) for r in m.runs])
    before = []
    for start, end in seen if not (m.made and m.ours) else ():     # one the pool made has no time before it
        start, end = max(start, past.since), min(end, past.until, known)
        if start >= end:
            continue
        if before and start <= before[-1][1]:
            before[-1][1] = max(before[-1][1], end)
        else:
            before.append([start, end])
    return [(start, end, True, {}) for start, end in before] + found


def _account(m, past):
    """One machine's hours and cost, and its jobs' part of them."""
    row = dict(name=m.name, kind=m.config.get("kind"), on_h=0, jobs_h=0, background_h=0, idle_h=0, off_h=0, unpriced_h=0, cost={}, idle_cost={},
               off_cost={}, cores=[None, m.facts.get("cores")])
    stretches = _stretches(m, past)
    begins, ends, gaps = defaultdict(list), defaultdict(list), []
    for r in m.runs:
        if r.end > r.start:
            begins[max(r.start, past.since)].append(r)
            ends[r.end].append(r)
    times = sorted({*begins, *ends, *(t for s in stretches for t in s[:2])})
    shares = {r: _share(r.job.needs, m.facts) for r in m.runs}
    now, k = {}, 0
    for t, then in zip(times, times[1:]):
        for r in ends.get(t, ()):
            now.pop(r, None)
        now.update((r, shares[r]) for r in begins.get(t, ()))
        while k < len(stretches) and stretches[k][1] <= t:
            k += 1
        if k == len(stretches):
            break
        start, _, on, price = stretches[k]
        if start > t or t >= past.until:
            continue
        h, rate = (then - t) / 3600, price.get("on" if on else "off") if price.get("on") is not None else None
        cost = {} if rate is None else {price["currency"]: h * rate}
        _add(row["cost"], cost)
        if not on:
            row["off_h"] += h
            _add(row["off_cost"], cost)
            continue
        row["on_h"] += h
        row["unpriced_h"] += h * (rate is None)
        if not now:
            row["idle_h"] += h
            _add(row["idle_cost"], cost)
            if gaps and gaps[-1][1] == t:
                gaps[-1][1] = then
                _add(gaps[-1][2], cost)
            else:
                gaps.append([t, then, dict(cost)])
            continue
        row["jobs_h"] += h
        row["background_h"] += h * all(r.job.background for r in now)
        whole = sum(now.values())
        for r, share in now.items():
            part = share / whole
            r.h += h * part
            r.unpriced_h += h * part * (rate is None)
            _add(r.cost, {currency: amount * part for currency, amount in cost.items()})
    _hour_begun(m, past, row)
    used = sum(r.cores * (min(r.end, past.until) - max(r.start, past.since)) for r in m.runs if r.cores is not None)
    if row["jobs_h"] and used:
        row["cores"][0] = used / 3600 / row["jobs_h"]
    row["gaps"] = _gaps(m, past, gaps)
    return row


def _used(past, machines):
    """{"cores": [hours used, hours there], "gb": …} of the time the machines were on: by the pool's jobs and by whoever else."""
    found = {"cores": [0, 0], "gb": [0, 0]}
    for row in machines:
        m = past.machines[row["name"]]
        seen = [s for minute, s in m.samples.items() if past.since <= minute * 60 < past.until and s.get("state") not in ("off", "gone")]
        if not seen or not m.facts.get("cores"):
            continue
        for key, use in (("cores", lambda s: (s.get("pool_cores") or 0) + (s.get("aside_cores") or 0) + _others(s)),
                         ("gb", lambda s: m.facts["gb"] - s["free_gb"])):
            found[key][0] += row["on_h"] * sum(min(max(use(s), 0), m.facts[key]) for s in seen) / len(seen)
            found[key][1] += row["on_h"] * m.facts[key]
    return found


def _made(past):
    """The machines that were made or switched on, each with the jobs it was for."""
    found = []
    for c in past.changes:
        if c["what"] in ("create", "start") and c["state"] == "done" and past.since <= c["ended"] < past.until:
            jobs = [past.jobs[int(n)] for n in re.findall(r"\d+", c["why"] or "") if int(n) in past.jobs] if "job" in (c["why"] or "") else []
            found.append(dict(machine=c["machine"], what=c["what"], at=c["made"], why=c["why"],
                              jobs=[dict(job=j.id, name=j.name, project=j.project) for j in jobs]))
    return found


def _hour_begun(m, past, row):
    """Where every started hour is billed: the rest of the last one, at the machine's end."""
    last = m.spans[-1] if m.spans else None
    if not last or last.open or last.end > past.until or m.power.get("is") != "gone" or not last.price.get("hourly") or last.price.get("on") is None:
        return
    lived = (last.end - m.made) / 3600
    rest = {last.price["currency"]: (math.ceil(lived - 1e-6) - lived) * last.price["on"]}
    _add(row["cost"], rest)
    _add(row["idle_cost"], rest)


def _gaps(m, past, gaps):
    """Time without a job that is much longer than the rule for going, by what kept the machine. Only of a machine that costs
    something for it, or that the pool could switch off."""
    found = {}
    if not m.config.get("cloud"):
        return []
    hourly = any(s.price.get("hourly") for s in m.spans)
    for start, end, cost in gaps:
        if end - start < max(3600, m.idle + 3600 * hourly + 900):
            continue
        why = _kept_on(m, past, start, end)
        g = found.setdefault(why, dict(machine=m.name, h=0, cost={}, why=why))
        g["h"] += (end - start) / 3600
        _add(g["cost"], cost)
    return list(found.values())


def _kept_on(m, past, start, end):
    then = [m.samples[minute] for minute in range(math.ceil(start / 60), int(end // 60)) if minute in m.samples]
    if not then:
        return "it did not report"
    if 2 * sum(bool(s.get("people")) for s in then) >= len(then):
        return "somebody was connected"
    if 2 * sum(_others(s) > .5 for s in then) >= len(then):
        return "work from outside the pool ran there"
    may = m.config.get("permissions") or {}
    if not may.get("stop") and not may.get("delete"):
        return "the pool may not switch it off"
    if not m.facts.get("leaves"):
        return "its runner is too old to be asked whether it can go"
    said = [c["error"] for c in past.changes if c["machine"] == m.name and c["what"] in ("stop", "delete") and c["error"]
            and c["made"] < end and (c["ended"] or past.until) > start]
    return f"it was to go, but: {said[-1]}" if said else None


def _others(sample):
    """Processors' worth of load that is not the pool's, as the planner takes it."""
    return max(0, sample.get("load_cores", sample["busy_cores"] - sample["pool_cores"]))


def _by(runs, *keys):
    found = {}
    for r in runs:
        name = tuple(getattr(r.job, k) for k in keys)
        row = found.setdefault(name, dict(zip(("name",) if len(keys) == 1 else ("project", "name"), name), jobs=set(), h=0, unpriced_h=0, cost={}))
        row["jobs"].add(r.job.id)
        row["h"] += r.h
        row["unpriced_h"] += r.unpriced_h
        _add(row["cost"], r.cost)
    for row in found.values():
        row["jobs"] = len(row["jobs"])
    return sorted(found.values(), key=lambda r: (-sum(r["cost"].values()), -r["h"], r["name"]))


# --- waiting --------------------------------------------------------------------------------------------------------------


class _Past(_Calendar):
    """A machine's calendar of what really was: per minute its room without the pool's jobs, and the jobs booked for the time
    they had. A minute in which it took no jobs is one that somebody has alone; so is the first in which it did, since a sample is
    the last word of its minute."""

    def __init__(self, m, past, forecast):
        f = m.facts
        self.cores, self.spans, self.outside, same = f["cores"], [], {}, 0      # `outside`: by minute, in whole processors begun
        cards = f.get("gpus") or []
        booked, counted, asked = [], defaultdict(float), defaultdict(float)
        for r in m.runs:
            job = Job(r.job.id, r.job.submission, 0, "running", began=0, use={} if r.cores is None else {"cores": r.cores})
            d = forecast.estimate(job).demand(60)
            booked.append((r, d))
            for minute in range(int(max(r.start, past.since) // 60), int(min(r.end, past.until) // 60) + 1) if not r.job.background else ():
                counted[minute] += d.cores
                asked[minute] += r.job.needs["cores"]
        taking = {minute for minute, s in m.samples.items() if s["open"] and s.get("state", "open") == "open" and
                  s["disk_free_gb"] >= max(s.get("disk_wanted_gb", 20) / 2, s.get("disk_coming_gb", 0) + s.get("disk_wanted_gb", 20) / 4)}
        for minute in range(int(past.since // 60), int(past.until // 60) + 1):
            room = None
            if minute in taking and minute - 1 in taking:
                s = m.samples[minute]
                # By their averages the jobs are booked below; what they used beyond at this moment was no room either.
                peak = round(max(0, min(s["pool_cores"] * 1.2, asked[minute]) - counted[minute]))
                load = {g["index"]: g for g in s["gpus"]}
                # Whose use of a card it is isn't known by the minute: the pool's where a job of it has memory there.
                others = math.ceil(_others(s) - .25)        # below that the planner takes it for nothing
                room = (min(f["gb"] - f["reserve_gb"], int(s["free_gb"] + (s.get("pool_gb") or 0))), self.cores - peak,
                        others,
                        tuple((g["index"], 1 - math.ceil(load[g["index"]]["use"] * 10) / 10 * (not load[g["index"]]["pool_gb"]),
                               g["gb"] - round(max(0, load[g["index"]]["used_gb"] - load[g["index"]]["pool_gb"]), 1))
                              for g in cards if g["index"] in load))
                if others:
                    self.outside[minute] = others
            if room != same:
                same = room
                gb, cores, _, held = room or (0, 0, 0, ())
                self.spans.append(_Span(max(minute * 60, past.since), cores, gb, {i: (use, free, 0, 0, False) for i, use, free in held}, (), room is None))
        for r, d in booked:
            self.hold(r.start, r.end, d, r.gpu)

    def hold(self, start, end, d, card):
        start = max(start, self.spans[0].start)
        if start < end:
            self.book(start, end, d, card)

    def earliest(self, d, card, ready, seconds, before, own=None):
        """(from, to) of the first place that ends before a moment, or None. `own`: from then on the job had this machine."""
        start, end = ready, None        # of the place looked at; no end: none yet
        for i in range(max(0, bisect_right(self.spans, ready, key=lambda s: s.start) - 1), len(self.spans)):
            span = self.spans[i]
            if end is not None and span.start >= min(end, own or end):
                break
            others = self.outside.get(int(max(start, span.start) // 60), 0)
            fits = (card is None or card in span.cards) and not span.blocker(d, card) and not (
                d.alone and (others or any(free < 1 for free, *_ in span.cards.values())))
            if fits:        # as slow as at the worst moment of its run
                slower = max(1, (self.cores - span.cores + others + d.cores) / self.cores) if others else 1
                end = max(end or 0, start + seconds * slower)
            if not fits or end >= before:
                if i + 1 == len(self.spans):
                    return None
                start, end = self.spans[i + 1].start, None
                if start + seconds >= before or start > ready + LOOK_S:
                    return None
        return end and (start, end)


class _Warmth:
    """What a start costs beside the command, as the planner counts it, from who ran where before."""

    def __init__(self, past, forecast):
        self.forecast, self.since = forecast, {}
        for u in past.before:
            self.since[u["machine"], u["project"]] = 0
        for job in past.jobs.values():
            for r in job.runs:
                for key in ((r.machine, job.project), (r.machine, job.project, job.submission.get("worktree"))):
                    self.since[key] = min(self.since.get(key, r.end), r.end)

    def changes(self, job, machine, start, end):
        """When it became warmer for this job in that time."""
        known = (self.since.get(key, 0) for key in ((machine, job.project), (machine, job.project, job.submission.get("worktree"))))
        return sorted({at for at in known if start < at < end})

    def cost(self, job, q, machine, at, inputs):
        s, d = job.submission, job.needs
        copies = 10 * sum(there != machine for there in inputs)
        if d.get("gpu") or d["cores"] < 2 or q.seconds < SHORT_S or inputs or not (s.get("limit_s") or q.key in self.forecast.length):
            return copies
        if self.since.get((machine, job.project), math.inf) > at:
            return min(240, q.seconds)
        return 14 if self.since.get((machine, job.project, s.get("worktree")), math.inf) > at else 0


def _waits(past):
    forecast = _Forecast([History(**{k: u[k] for k in ("project", "name", "seconds", "machine", "cores", "gb", "gpu", "gpu_gb", "exit")})
                          for u in [*past.before, *past.used]])
    warmth, calendars, waited = _Warmth(past, forecast), {}, []
    jobs, starting = set(), 0
    for job in past.jobs.values():
        if job.background or not job.runs:
            continue
        inputs = [past.jobs.get(dep["job"]) for dep in job.submission.get("after") or []]
        ready = max([job.submitted, *(dep.ended for dep in inputs if dep and dep.ended)])
        for r in job.runs:
            since, ready = ready, r.end
            if not past.since <= r.start < past.until:
                continue
            jobs.add(job.id)
            if r.start - since > LEAST_S:
                waited.append((max(since, past.since), r, since))
    ups = defaultdict(list)
    for c in past.changes:
        if c["what"] in ("create", "start") and c["state"] == "done":
            ups[c["machine"]].append(c)
    wasted = []
    there = {m.name: Machine(m.name, m.facts, {}, ["*"] if m.config["projects"] == "all" else m.config["projects"], kind=m.config.get("kind"))
             for m in past.machines.values() if m.facts and m.samples}
    fitting = {}
    for ready, r, since in sorted(waited, key=lambda w: (w[0], w[1].job.id)):
        for c in ups[r.machine]:
            if (coming := min(c["ended"], r.start) - max(since, c["made"])) > 0:
                starting += coming
                c.setdefault("waited", defaultdict(float))[r.job.id] += coming
        job, s = r.job, r.job.submission
        length, before = r.end - r.start, r.end - LEAST_S
        if job.state != "finished" or r is not job.runs[-1] or r.end >= past.until or s.get("in") or ready + length >= before:
            continue
        q = forecast.estimate(Job(job.id, s, job.submitted, full=True))       # room for all it asks for: less is told, and that surely
        d = q.demand(0)
        key = s["project"], s.get("on"), json.dumps(s["needs"], sort_keys=True)
        if key not in fitting:
            fitting[key] = [m.name for m in eligible(s, None, there.values())[0]]
        inputs = [past.jobs[dep["job"]].runs[-1].machine for dep in s.get("after") or [] if dep.get("path") is not None and
                  dep["job"] in past.jobs and past.jobs[dep["job"]].runs]
        real, usual, best = warmth.cost(job, q, r.machine, r.start, inputs), forecast.length.get((*q.key, r.machine)), None
        for name in fitting[key]:
            if name not in calendars:
                calendars[name] = _Past(past.machines[name], past, forecast)
            own, there_usual = r.start if name == r.machine else None, forecast.length.get((*q.key, name))
            seconds = length * (max(1, there_usual / usual) if usual and there_usual else 1)
            for after in (ready, *warmth.changes(job, name, ready, min(r.start, ready + LOOK_S))):
                colder = max(0, warmth.cost(job, q, name, after, inputs) - real)
                for card in [g["index"] for g in there[name].facts["gpus"] if g["gb"] >= d.gpu_most] if d.gpu else [None]:
                    if place := calendars[name].earliest(d, card, after, seconds + colder, best[0] if best else before, own):
                        best = place[1], place[0], name, card
        if best:
            end, start, name, card = best
            calendars[name].hold(start, min(end, r.start) if name == r.machine else end, d, card)
            wasted.append((r, name, start, r.end - end, r.start - since))
    waits = dict(jobs=len(jobs), waited=len({r.job.id for _, r, _ in waited}), s=sum(r.start - since for _, r, since in waited), starting_s=starting,
                 wasted=len(wasted), wasted_s=sum(w[3] for w in wasted))
    return waits, _explained(past, wasted)


# --- why --------------------------------------------------------------------------------------------------------------------


def _explained(past, wasted):
    said, found = defaultdict(list), []
    if wasted:
        with closing(sqlite3.connect(past.store.path / "record.sqlite")) as db:
            for r, *_ in wasted:
                said[r.job.id] = [(made, json.loads(d)) for made, d in db.execute(
                    "SELECT made,decision FROM decisions WHERE job=? ORDER BY made", (r.job.id,))]
    for r, better, start, lost, waited in sorted(wasted, key=lambda w: -w[3]):
        then = [d for made, d in said[r.job.id] if made <= start + 10] or [d for _, d in said[r.job.id]][:1]
        cause, why = _why(past, r, better, then[-1]) if then else (None, "the record doesn't say why it waited")
        found.append(dict(job=r.job.id, name=r.job.name, by=r.job.by, project=r.job.project, machine=r.machine, better=better, at=start, lost_s=lost,
                          waited_s=waited, cause=cause, why=why))
    return found


def _why(past, r, better, d):
    """What the pool went by at that moment. It compares all machines that could take the job, so where it knew of this one, it
    was a length that came out otherwise; else something kept the job from it."""
    reason = d.get("reason")
    if d["machine"]:
        return "refused", f"{d['machine']} had it and gave it back"
    if d.get("finish") and (reason["machine"] == better or any(a["machine"] == better for a in d["alternatives"])):
        late = r.end - d["finish"]
        if late <= LEAST_S:
            return "forecast", f"{better} was not expected to have room so soon"
        text = f"{reason['machine']} was expected to end it {_minutes(late)} sooner than it did"
        over = [(h.end - reason["until"], job) for job in reason["holders"] if job in past.jobs and reason["until"]
                for h in past.jobs[job].runs if h.machine == reason["machine"]]
        if over and max(over)[0] > LEAST_S:
            text += f": job {max(over)[1]} ran {_minutes(max(over)[0])} longer there than expected"
        return "forecast", text
    return reason["kind"], reason["text"]


def _minutes(s):
    return f"{s / 60:.0f} min" if s < 5400 else f"{s / 3600:.1f} h"


# --- what else to change ------------------------------------------------------------------------------------------------------


def _asked(past):
    """Work that asks for at least twice what its runs took at their peak, at the median, the one that keeps most from others first."""
    runs = defaultdict(list)
    for u in past.used:
        job = past.jobs.get(u["job"])
        # A run that failed, or ended at once, says nothing of what the work takes.
        if job and job.runs and past.since < job.runs[-1].end <= past.until and u["exit"] == 0 and u["seconds"] >= 5:
            runs[job.project, job.name].append((job, u))
    found = []
    for (project, name), those in runs.items():
        row, spare = dict(project=project, name=name, runs=len(those)), 0
        for figure, least in (("cores", 2), ("gb", 4), ("gpu_gb", 4)):
            # A figure that the job didn't state came from its earlier runs already.
            stated = [(j.needs[figure], u[figure]) for j, u in those if (j.submission.get("asked") or j.needs).get(figure)]
            if len(stated) >= RUNS:
                asked, took = (median(side) for side in zip(*stated))
                if asked >= 2 * took and asked - took >= least:
                    row[figure] = [asked, took]
                    spare += (asked - took) / least * sum(u["seconds"] for _, u in those)
        if spare:
            found.append((spare, row))
    return [row for _, row in sorted(found, key=lambda f: -f[0])]


def _cards(runs):
    """What became of the graphics cards while jobs had them, and the jobs that did longest what needs no card."""
    had = [r for r in runs if r.card]
    if not had:
        return None
    ran, off, used = (sum(r.card[k] for r in had) / 3600 for k in range(3))
    return dict(jobs=len(had), h=ran, off_h=off, used_h=used, most=[
        dict(job=r.job.id, name=r.job.name, by=r.job.by, project=r.job.project, h=r.card[0] / 3600, off_h=r.card[1] / 3600)
        for r in sorted(had, key=lambda r: -r.card[1]) if r.card[1] >= max(120, r.card[0] / 4)][:20])


def _copied(runs):
    """What came from other machines for jobs, and the jobs, by name, for which most did."""
    by = defaultdict(lambda: [0, 0, 0, 0])
    for r in runs:
        if r.copied:
            found = by[r.job.project, r.job.name, r.job.by]
            found[0] += r.copied
            found[1] += 1
            found[2] += r.toll
            found[3] += r.billed
    return dict(gb=sum(b[0] for b in by.values()), usd=sum(b[2] for b in by.values()), billed_gb=sum(b[3] for b in by.values()), most=[
        dict(project=project, name=name, by=who, gb=gb, runs=n, usd=usd)
        for (project, name, who), (gb, n, usd, _) in sorted(by.items(), key=lambda b: (-b[1][2], -b[1][0]))[:20]])


def _sent(past):
    """GB that left the machines whose cloud bills for that, by their own count, which begins anew with each start: most first."""
    found = []
    for m in past.machines.values():
        said = [s["sent_gb"] for _, s in sorted(m.samples.items()) if s.get("sent_gb") is not None]     # from the minute before on
        if gb := sum(b - a if b >= a else b for a, b in zip(said, said[1:])):
            found.append(dict(machine=m.name, gb=gb))
    return dict(gb=sum(f["gb"] for f in found), usd=OUT * sum(f["gb"] for f in found), most=sorted(found, key=lambda f: -f["gb"])[:20])


def _compiled(at, since, until):
    """What the store of compiled files was asked for and had, from the hours it wrote down (cache.py)."""
    try:
        hours = json.loads(at.read_text())
    except (FileNotFoundError, ValueError):
        return None
    mine = [n for hour, n in hours.items() if since - 3600 < int(hour) < until]
    return {k: sum(n.get(k, 0) for n in mine) for k in ("asked", "had", "came", "out", "into")} if mine else None


def _named(past, change):
    """A machine that the pool made by its kind: it comes and goes, and what is said of it holds for the next one."""
    config = past.machines[change["machine"]].config
    return config["kind"] if (config.get("cloud") or {}).get("name", "").startswith("dcp-") else change["machine"]


def _starts(past):
    found = {}
    for c in past.changes:
        if c["what"] in ("create", "start") and c["state"] == "done" and past.since <= c["ended"] < past.until:
            row = found.setdefault((c["what"], _named(past, c)), dict(what=c["what"], name=_named(past, c), times=0, took=[], jobs=set(), waited_s=0))
            row["times"] += 1
            row["took"].append(c["ended"] - c["made"])
            row["jobs"].update(c.get("waited", ()))
            row["waited_s"] += sum(c.get("waited", {}).values())
    for row in found.values():
        row["took_s"], row["jobs"] = median(row.pop("took")), len(row["jobs"])
    return sorted(found.values(), key=lambda r: -r["waited_s"])


def _failed(past):
    return [dict(what=c["what"], name=_named(past, c), at=c["ended"], error=c["error"]) for c in past.changes
            if c["what"] in ("create", "start") and c["state"] == "failed" and past.since <= c["ended"] < past.until]
