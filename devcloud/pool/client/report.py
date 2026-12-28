"""`devcloud report`: what the machines cost, for whom, and what was wasted. The coordinator works it out (coord/report.py); this
says it in half a minute's reading, with the machine and the job named, and leaves out what is nothing."""

import datetime
import re
import textwrap
import time

from .common import REFUSED, ClientError, clock, money, number, seconds, short, span, table
from .show import dump

WIDTH = 100
FEW = 5         # of a kind of trouble, the worst; --json has all
MACHINES = 10   # in the table, the dearest


def report(link, args):
    now = time.time()
    since = _since(args.since, now)
    found = link.call("GET", f"/v1/report?from={since}&to={now}", timeout=120.0)
    if args.project:
        found = _of(found, args.project)
    if args.json:
        return dump(found)
    print("\n".join(_project(found, args.project) if args.project else _brief(found) if args.brief else _pool(found)))
    return None


def _since(text, now):
    if text[:4].isdigit() and "-" in text:
        try:
            at = datetime.datetime.fromisoformat(text).timestamp()
        except ValueError:
            raise ClientError(REFUSED, f"{text!r} is not a date: write it as 2027-01-31") from None
    else:
        at = now - seconds(text)
    if at >= now:
        raise ClientError(REFUSED, f"{text} is not over yet")
    return at


def _of(found, project):
    mine = {part: [row for row in found[part] if row["project"] == project] for part in ("sessions", "waste", "asked", "cut_short", "first", "first_jobs") if part in found}
    return {"from": found["from"], "to": found["to"], "projects": [row for row in found["projects"] if row["name"] == project], **mine}


# --- words -------------------------------------------------------------------------------------------------------------


def _add(cost, more):
    for currency, amount in more.items():
        cost[currency] = cost.get(currency, 0) + amount


def _part(cost, name):
    return {currency: parts[name] for currency, parts in cost.items() if parts[name] >= .005}


def _h(hours):
    return re.sub(r"(?<=d)0h$|(?<=h)00m$", "", span(3600 * hours))


def _many(count, thing):
    return f"{count} {thing}{'' if count == 1 else 's'}"


def _line(text, indent=""):
    return textwrap.fill(text, WIDTH, initial_indent=indent, subsequent_indent=indent + "  ", break_long_words=False, break_on_hyphens=False)


def _most(rows, say, indent=""):
    lines = [_line(say(row), indent) for row in rows[:FEW]]
    return lines + ([f"{indent}and {len(rows) - FEW} more: --json has them all"] if len(rows) > FEW else [])


def _when(found):
    return f"in the {_h((found['to'] - found['from']) / 3600)} since {clock(found['from'])}"


# --- the pool -------------------------------------------------------------------------------------------------------------


def _brief(found):
    """What there is to know of a day at a glance: its cost, how much of what was paid for was used, and why each machine was made."""
    return (_spent(found) + _network(found) + _waiting(found)[:1] if found["machines"] else [f"no machine was on {_when(found)}"]) + _hosts(found)


def _spent(found):
    machines, cost, lines = found["machines"], found["cost"], []
    parts = [(money(_part(cost, name)), what) for name, what in (
        ("jobs", "while jobs ran"), ("idle", "while machines stood without one"), ("off", "for machines switched off"))]
    if cost:
        lines.append(_line(f"{money(_part(cost, 'total')) or money({c: 0 for c in cost})} {_when(found)}"
                           + (": " if any(p for p, _ in parts) else "") + ", ".join(f"{p} {what}" for p, what in parts if p)))
    bare = [m for m in machines if m["unpriced_h"]]
    if bare:
        on, busy = _h(sum(m["on_h"] for m in bare)), _h(sum(m["jobs_h"] for m in bare))
        lines.append(_line(f"{'not in it' if cost else 'no costs ' + _when(found)}: no price is known for {', '.join(found['unpriced'])} "
                           f"({on} on, {busy} of it with jobs)"))
    used = found.get("used") or {}
    if parts := [f"{used[key][0] / used[key][1]:.0%} of their {what}" for key, what in (("cores", "processors"), ("gb", "memory")) if (used.get(key) or [0, 0])[1]]:
        lines.append(_line(f"used of the {_h(sum(m['on_h'] for m in machines))} that machines were on: " + " and ".join(parts)))
    lines += _most(found.get("made") or [], lambda m: (
        f"{'made' if m['what'] == 'create' else 'switched on'}: {m['machine']} at {clock(m['at'])}, " + (
            "for " + ", ".join(f"{j['job']} {short(j['name'], 40)}" for j in m["jobs"][:3]) + (f" and {len(m['jobs']) - 3} more" if len(m["jobs"]) > 3 else "")
            if m["jobs"] else m["why"] or "the record doesn't say why")))
    return lines


def _worth(copied):
    return f", about {money({'USD': usd})}" if (usd := copied.get("usd") or 0) >= .01 else ""


def _network(found):
    """What left the machines, which their clouds bill beside them."""
    sent, copied = found.get("sent") or {}, found.get("copied") or {}
    if (sent.get("gb") or 0) < 10:
        return []
    return [_line(f"network, not in that sum: {number(round(sent['gb']))} GB left the clouds' machines, {money({'USD': sent['usd']})} at the most; "
                  f"{number(round(copied.get('billed_gb') or 0))} GB of it, about {money({'USD': copied.get('usd') or 0})}, outputs that jobs elsewhere read. Most left "
                  + ", ".join(f"{m['machine']} ({number(round(m['gb']))} GB)" for m in sent["most"][:3]))]


def _hosts(found):
    """The machines that agents live on, which are no part of the pool's sum."""
    hosts, cost = found.get("hosts") or [], {}
    if not hosts:
        return []
    for host in hosts:
        _add(cost, host["cost"])
    return [_line(f"agents' hosts, beside that: {money(cost) or 'no price is known'} for {_many(len(hosts), 'machine')}:")] + _most(hosts, lambda h: (
        f"{h['name']}{' (by ' + h['owner'] + ')' if h['owner'] else ''}: {money(h['cost']) or 'not known'}, " + " and ".join(
            [f"{_h(h['on_h'])} on"] * (h["on_h"] > 0) + [f"{_h(h['off_h'])} off"] * (h["off_h"] > 0)) + (", gone since" if h["gone"] else "")), "    ")


def _pool(found):
    machines = found["machines"]
    if not machines:
        return [f"no machine was on {_when(found)}", *_hosts(found), *_waiting(found), *_wasted(found)]
    lines = _spent(found) + _network(found) + _hosts(found) + _waiting(found) + _wasted(found)
    rows = [("machine", "on", "with jobs", "cores used", "cost", "without jobs", "switched off")]
    for m in machines[:MACHINES]:
        used, there = m["cores"]
        rows.append((m["name"], _h(m["on_h"]), _h(m["jobs_h"]) if m["jobs_h"] else "-", f"{number(used)}/{number(there)}" if used is not None else "-",
                     money(m["cost"]) or "not known", money(m["idle_cost"]) or _h(m["idle_h"]), _h(m["off_h"]) if m["off_h"] else "-"))
    lines += ["", _columns(rows)]
    if rest := machines[MACHINES:]:
        kinds = ", ".join(sorted({m["kind"] or m["name"] for m in rest}))
        cost = {}
        for m in rest:
            _add(cost, m["cost"])
        lines.append(_line(f"and {len(rest)} more ({kinds}), {_h(sum(m['on_h'] for m in rest))} on" + (f", {money(cost)}" if cost else "")))
    if len(found["projects"]) > 1:
        lines += ["", _columns([("project", "cost", "machine time", "jobs"), *map(_row, found["projects"][:10])])]
    elif found["projects"]:
        lines += ["", _all_of(found["projects"][0])]
    if len(found["sessions"]) > 1:
        lines += ["", _columns([("session", "cost", "machine time", "jobs", "project"),
                                *((*_row(s), s["project"]) for s in found["sessions"][:FEW])])]
        if len(found["sessions"]) > FEW:
            lines.append(f"and {len(found['sessions']) - FEW} more sessions: --json has them all")
    return lines


def _columns(rows):
    return table(rows).rstrip("\n")


def _row(row):
    return short(row["name"] or "?", 40), money(row["cost"]) or "not known", _h(row["h"]), str(row["jobs"])


def _all_of(row):
    return _line(f"{row['name']}: {_many(row['jobs'], 'job')}, {_h(row['h'])} of machine time" + (f", {money(row['cost'])}" if row["cost"] else "")
                 + (f" and what {_h(row['unpriced_h'])} on machines without a known price cost" if row["cost"] and row["unpriced_h"] >= .01 else ""))


def _project(found, project):
    if not found["projects"]:
        return [f"no job of {project} ran {_when(found)}"]
    lines = [f"{_when(found)}:".capitalize(), _all_of(found["projects"][0])]
    if found["waste"]:
        lines += _sooner(found["waste"], len(found["waste"]), sum(w["lost_s"] for w in found["waste"]))
    lines += _wasted(found)
    if len(found["sessions"]) > 1:
        lines += ["", _columns([("session", "cost", "machine time", "jobs"), *map(_row, found["sessions"][:10])])]
    return lines


# --- what was wasted ----------------------------------------------------------------------------------------------------------


def _waiting(found):
    waits = found["waits"]
    if not waits["waited"]:
        return []
    lines = [_line(f"waiting: {waits['waited']} of {_many(waits['jobs'], 'job')} waited over a minute, {span(waits['s'])} in all"
                   + (f"; {span(waits['starting_s'])} of it while their machine was starting" if waits["starting_s"] >= 1 else ""))]
    return lines + (_sooner(found["waste"], waits["wasted"], waits["wasted_s"]) if waits["wasted"] else [])


def _sooner(waste, count, lost):
    """Waits that room somewhere would have spared."""
    return [f"  {_many(count, 'job')} could have ended sooner, by {span(lost)} in all, in room that stood free:"] + _most(waste, lambda w: (
        f"{w['job']} {short(w['name'], 40)} ({w['by'] or w['project']}): {span(w['lost_s'])} sooner "
        + (f"on {w['better']}" if w["better"] != w["machine"] else f"on {w['better']} itself, which had room earlier") + f". {w['why']}"), "    ")


def _wasted(found):
    lines = _most(found.get("idle") or [], lambda g: (
        f"idle: {g['machine']} stood {_h(g['h'])} without a job{' (' + money(g['cost']) + ')' if g['cost'] else ''}, "
        "in stretches longer than it should wait: " + (g["why"] or "the record doesn't say why")))
    lines += _most([s for s in found.get("starts") or [] if s["waited_s"] >= 60], lambda s: (
        f"starting: {s['name']} {'was made' if s['what'] == 'create' else 'was switched on'} {_many(s['times'], 'time')} and took {span(s['took_s'])}"
        f"{'' if s['times'] == 1 else ' at the median'}; {_many(s['jobs'], 'job')} waited {span(s['waited_s'])} for that"))
    if (cards := found.get("cards")) and cards["off_h"] >= cards["h"] / 10:
        lines.append(_line(f"graphics cards: {_many(cards['jobs'], 'job')} had one for {_h(cards['h'])} in all and used {cards['used_h'] / cards['h']:.0%} of its time; "
                           f"for {_h(cards['off_h'])} nothing of theirs was on it (builds, mostly, which need none):"))
        lines += _most(cards["most"], lambda c: f"{c['job']} {short(c['name'], 40)} ({c['by'] or c['project']}): {_h(c['off_h'])} of {_h(c['h'])}", "    ")
    if (copied := found.get("copied")) and copied["gb"] >= 10:
        lines.append(_line(f"copied: {number(round(copied['gb']))} GB of outputs went from machine to machine for jobs{_worth(copied)}. "
                           "Name in --after only the files a job reads:"))
        lines += _most(copied["most"], lambda c: f"{short(c['name'], 40)} ({c['by'] or c['project']}): {number(round(c['gb'], 1))} GB in {_many(c['runs'], 'run')}{_worth(c)}", "    ")
    if (compiled := found.get("compiled")) and compiled["asked"]:
        lines.append(_line(f"compiled files: machines asked for {compiled['asked']:,} that they had not compiled themselves; {compiled['had'] / compiled['asked']:.0%} had been "
                           f"by another. {number(round((compiled['out'] + compiled['into']) / 1e9, 1))} GB went to and from their common store"))
    failed = {}
    for f in found.get("failed_starts") or []:
        failed.setdefault(f["name"], []).append(f)
    lines += _most(sorted(failed.items(), key=lambda f: -len(f[1])), lambda f: (
        f"failed: {f[0]} did not come up {_many(len(f[1]), 'time')}, the last {clock(f[1][-1]['at'])}: {short(f[1][-1]['error'] or 'no reason is known', 200)}"))
    lines += _most(found["asked"], lambda a: (
        f"asks for more than it uses: {short(a['name'], 40)} ({a['project']}): "
        + ", ".join(f"{number(a[f][0])} {unit}, uses {number(a[f][1])}" for f, unit in (("cores", "cores"), ("gb", "GB"), ("gpu_gb", "GB of GPU memory"))
                    if f in a) + f" (median of {a['runs']} runs)"))
    if cut := found["cut_short"]:
        cost = {}
        for c in cut:
            _add(cost, c["cost"])
        jobs = sorted({c["job"] for c in cut})
        lines.append(_line(f"cut short: {_many(len(cut), 'run')} ended when their machine went away, after {_h(sum(c['h'] for c in cut))} of machine time"
                           + (f" ({money(cost)})" if cost else "") + f": job{'' if len(jobs) == 1 else 's'} {', '.join(map(str, jobs[:10]))}{', …' if len(jobs) > 10 else ''}"))
    named = {}
    for row in found.get("first_jobs") or []:
        named.setdefault((row["why"], row["by"]), []).append(row["job"])
    lines += _most(list(named.items()), lambda n: f"put first: {', '.join(map(str, n[1][:10]))}{', …' if len(n[1]) > 10 else ''}, {n[0][0]} ({n[0][1]})")
    return lines + _most(found["first"], lambda w: f"put first until {clock(w['until'])}: {w['project']}, {w['why']} ({w['by']})")
