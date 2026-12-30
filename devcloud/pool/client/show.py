"""What the coordinator knows, as text a session reads: one line per thing, a wait with its reason."""

import json
import sys
import time

from .. import wire
from .common import REFUSED, ClientError, clock, money, number, seconds, session, short, span, table
from .link import refusal, unreachable
from .run import OVER, Follow, account, follow, outcome, say, standing, stands, why

WIDTH = 60          # of a command in a list
POWER = {"starting": "starting", "leaving": "going", "stopping": "going", "deleting": "going", "off": "off"}
COPY_LATE_S = 600    # copied every minute, a record older than this elsewhere has stopped being copied


def dump(value):
    print(json.dumps(value))


def _what(job, width=WIDTH):
    """A job by its name, and by its command where it has none."""
    return short(job.get("name") or job.get("command") or "", width)


def _took(job, now):
    began = job.get("began") or job.get("granted")
    if job["state"] == "queued":
        return f"for {span(now - (job.get('submitted') or now))}"
    return span((job.get("ended") or now) - began) if began else ""


def _state(job):
    if job["state"] in OVER:
        end = job.get("end") or {}
        return outcome(job) if end.get("why") == "exit" else {"memory": "over memory", "machine-memory": "no memory", "disk": "disk full", "disk-room": "disk full", "still": "stood still", "limit": "over limit"}.get(
            end.get("why"), "cancelled" if job["state"] == "cancelled" else "lost")
    return "unknown" if job.get("unknown") else "waits" if job["state"] == "queued" or (job.get("doing") or "").startswith("waits in the line") else "starts" \
        if job["state"] == "granted" else "stands still" if stands(job) else "runs"


def jobs(link, args, project):
    """`ps`: the jobs that aren't over, with what ended last, or one job whole."""
    if args.job:
        found = [link.call("GET", f"/v1/jobs/{job}") for job in args.job]
        if args.json:
            return dump(found)
        print("\n".join(_whole(job) for job in found), end="")
        return None
    ask = f"/v1/jobs?limit={args.limit}" + (f"&state={args.state}" if args.state else "") + (
        f"&project={project}" if project else "")
    found = link.call("GET", ask)
    found = found.get("jobs", []) if isinstance(found, dict) else found
    if args.json:
        return dump(found)
    if not found:
        say(f"no jobs{f' of {project}; every project: devcloud ps --all' if project else ''}")
        return None
    now = time.time()
    rows = [("job", "is", "on", "took", "what", "by")]
    for job in found:
        rows.append((str(job["id"]), _state(job), job.get("machine") or "-", _took(job, now), _what(job), job.get("by") or ""))
    print(table(rows), end="")
    waits = [job for job in found if job["state"] == "queued" or stands(job)]
    for job in waits:
        print(standing(job))
    return None


def _whole(job):
    now, needs = time.time(), job.get("needs") or {}
    asked = ", ".join([f"{number(needs.get('cores'))} cores", f"{number(needs.get('gb'))} GB"]
                      + ([f"a GPU{' with ' + number(needs['gpu_gb']) + ' GB' if needs.get('gpu_gb') else ''}"]
                         if needs.get("gpu") else [])
                      + [word for word in ("alone", "risky") if needs.get(word)])
    if job["state"] in OVER:
        lines = [account(job)]
    else:
        said = standing(job)
        doing = f", {job['doing']}" if job.get("doing") and job["doing"] not in said else ""
        lines = [said + doing + (f", for {_took(job, now)}" if job["state"] != "queued" else "")]
    rows = [("command", job.get("command") or ""),
            ("source", f"{job.get('project')} {job.get('worktree')} {(job.get('commit') or '')[:12]}"
                       + (" with uncommitted changes" if job.get("dirty") else "")),
            ("needs", asked)]
    use = job.get("use") or {}
    if use and job["state"] not in OVER:
        rows.append(("uses", f"{number(use.get('cores'))} cores, {number(use.get('gb'))} GB"
                     + (f", GPU {use.get('gpu', 0):.0%}, {number(use.get('gpu_gb'))} GB" if needs.get("gpu") else "")))
    if job.get("outputs"):
        rows.append(("outputs", " ".join(job["outputs"]) + f"  (devcloud get {job['id']}:<path>)"))
    rows.append(("by", f"{job.get('by') or '?'}, submitted {clock(job['submitted'])}" if job.get("submitted")
                 else job.get("by") or "?"))
    return lines[0] + "\n" + table(rows, "  ")


def _machine(machine, now):
    """One machine's row: size and load, in use of all there is."""
    facts, at = machine.get("facts") or {}, machine.get("now") or {}
    power, state = machine.get("power") or {}, machine.get("state") or "open"
    if (gone := state in ("out", "gone")) or power.get("is", "on") != "on":     # one that is taken out is seldom on, and nobody misses its reports
        state = "out of the pool for now" if state == "out" else "gone" if gone else POWER.get(power["is"], power["is"]) + f" since {clock(power['since'], now)}"
        return (machine["name"], state, *([f"{number(facts.get('cores'))} cores", f"{number(round(facts.get('gb') or 0))} GB"] if facts else ["", ""]), "", "")
    if not facts:
        return (machine["name"], "never reported", "", "", "", "")
    if not machine.get("reachable", True):
        state = f"not heard for {span(now - machine['heard'])}" if machine.get("heard") else "not heard"
    elif state == "open" and at.get("open") is False:
        state = f"takes none: {short(at.get('why') or 'its own rule', 50)}"
    gpus = [f"GPU {gpu.get('use') or 0:.0%} {number(gpu.get('used_gb'))}/{number(held.get('gb'))} GB"
            for gpu, held in zip(at.get("gpus") or [], facts.get("gpus") or [])]
    free, load = at.get("free_gb"), at.get("busy_cores")
    if load is not None:       # with background jobs, and on Linux what somebody started niced
        others = at.get("load_cores")
        load += at.get("aside_cores") or 0
        if others is not None:
            load = max(load, (at.get("pool_cores") or 0) + (at.get("aside_cores") or 0) + others)
        load = min(load, facts.get("cores") or load)
    return (machine["name"], state, f"{number(load)}/{number(facts.get('cores'))} cores",
            f"{number(None if free is None or facts.get('gb') is None else round(facts['gb'] - free))}/"
            f"{number(round(facts.get('gb') or 0))} GB", " ".join(gpus) or "-", f"{number(at.get('disk_free_gb'))} GB free")


def top(link, args):
    pool = link.call("GET", "/v1/top")
    if args.json:
        return dump(pool)
    now = pool.get("now") or time.time()
    machines, active = [m for m in pool.get("machines") or [] if m.get("state") != "gone"], pool.get("jobs") or []
    if pool.get("recover"):
        print("recovering: nothing is started until these have reported: "
              + ", ".join(pool["recover"].get("waiting_for") or []))
    if "copied" in pool and machines and (pool["copied"] or 0) < now - COPY_LATE_S:
        said = f"was last copied {clock(pool['copied'], now)}" if pool["copied"] else "has no copy anywhere"
        print(f"the coordinator's record {said}: on a Mac that is always on, devcloud pool backup --install")
    if not machines:
        print("no machines; add one: devcloud add <ssh target> --name <name> --projects <owner/repo|all>")
    rows = [_machine(machine, now) for machine in machines]
    heads = table(rows).splitlines()
    for machine, head in zip(machines, heads):
        print(head)
        here = [(str(job["id"]), _state(job), _took(job, now), _uses(job), _what(job), job.get("by") or "")
                for job in active if job.get("machine") == machine["name"] and job["state"] != "queued"]
        print(table(here, "  "), end="")
    for change in pool.get("changes") or []:
        if change["state"] == "open" and change["what"] in ("create", "start") and (change["why"] or change["error"]):
            print(f"{change['machine']} starts {change['why']}" + (f"; so far: {short(change['error'], 200)}" if change["error"] else ""))
    for kind in pool.get("kinds") or []:
        if kind.get("paused_until"):
            print(f"no more {kind['name']} until {clock(kind['paused_until'], now)}: {short(kind.get('error') or 'it failed', 200)}")
    waits = [job for job in active if job["state"] == "queued"]
    aside = sum(bool(job.get("background")) for job in waits)
    print(f"waiting: {len(waits) or 'nothing'}" + (f", {aside} of them in the background" if aside else ""))
    for job in waits:
        start = (job.get("estimate") or {}).get("start")
        when = f"; starts about {clock(start, now)}" if start and start > now + 60 else ""
        print(f"  {job['id']}  {_what(job)}  ({', '.join(filter(None, [job.get('by'), 'background' if job.get('background') else '', _took(job, now)]))})\n"
              f"      {why(job.get('reason'), now)}{when}")
    named = {}
    for row in pool.get("first_jobs") or []:
        named.setdefault((row["why"], row["by"]), []).append(row["job"])
    for (reason, by), ids in named.items():
        print(f"first: {', '.join(map(str, ids))}: {reason} ({by})")
    for window in pool.get("first") or []:
        print(f"first until {clock(window['until'], now)}: {window['project']}, {window.get('why')} ({window.get('by')})")
    return None


def _uses(job):
    """What a job uses of what it may."""
    use, needs = job.get("use") or {}, job.get("needs") or {}
    if job["state"] == "granted" or stands(job) or not use:
        return job.get("doing") or f"{number(needs.get('cores'))} cores, {number(needs.get('gb'))} GB"
    gpu = f", GPU {use.get('gpu') or 0:.0%}" if needs.get("gpu") else ""
    return f"{number(use.get('cores'))}/{number(needs.get('cores'))} cores, {number(use.get('gb'))}/" \
           f"{number(needs.get('gb'))} GB{gpu}"


def projects(text):
    return "all" if text == "all" else [name for name in text.split(",") if name]


def permissions(text):
    may = {name for name in text.split(",") if name} - {"nothing"}
    if may - {"start", "stop", "delete"}:
        raise ClientError(REFUSED, "--may takes start, stop and delete with commas between them, or nothing")
    return {name: name in may for name in ("start", "stop", "delete")}


def machines(link, args):
    change = {name: value for name, value in (("state", args.state), ("projects", args.projects and projects(args.projects)),
                                              ("permissions", args.may and permissions(args.may))) if value}
    if change and not args.name:
        raise ClientError(REFUSED, "name the machine to change: devcloud machines <name> --state open|draining|out")
    if change:
        link.call("POST", f"/v1/machines/{args.name}", change)
    found = listed(link)
    if args.name:
        found = [one(found, args.name)]
    if args.json:
        return dump(found)
    now, agents = time.time(), []
    if not args.name:
        found = [machine for machine in found if machine.get("state") != "gone"]
        agents = hosts(link)
    if not found:
        say("no machines; add one: devcloud add <ssh target> --name <name> --projects <owner/repo|all>")
    rows = [("machine", "is", "load", "memory", "gpu", "disk", "jobs", "projects")]
    for machine in found:
        running, may = len(machine.get("running") or []) + len(machine.get("granted") or []), machine.get("projects")
        rows.append((*_machine(machine, now), str(running), "all" if may in ("all", ["*"]) else " ".join(may or ["none"])))
    if found:
        print(table(rows) + "\n" * bool(agents), end="")
    if agents:
        print(table([("agents' host", "is", "type", "an hour", "made", "ends", "by"), *(_host(host, now) for host in agents)]), end="")
    return None


def hosts(link):
    """The machines that agents live on (`devcloud vm`), which take no jobs. An older coordinator knows of none."""
    try:
        return json.loads(link.ask("GET", "/v1/hosts")[1])
    except wire.WireError as error:
        if error.status == 404:
            return []
        raise refusal(error) from None
    except wire.Unreachable as error:
        raise unreachable(error) from None


def _host(host, now):
    price = host["price"]
    return (host["name"], "on" if host["is"] == "on" else f"off since {clock(host['since'], now)}", host["type"],
            money({price["currency"]: price[host["is"]]}) if price.get("on") is not None else "not known",
            f"{span(now - host['made'])} ago", clock(host["expires"], now) if host["expires"] else "-", host["owner"] or "-")


def listed(link):
    found = link.call("GET", "/v1/machines")
    return found.get("machines", []) if isinstance(found, dict) else found


def one(found, name):
    for machine in found:
        if machine["name"] == name:
            return machine
    raise ClientError(REFUSED, f"no machine {name!r}; there are: {', '.join(m['name'] for m in found) or 'none'}")


def cancel(link, args):
    done = [link.call("POST", f"/v1/jobs/{job}/cancel", {}) for job in args.job]
    if args.json:
        return dump(done)
    for job in done:
        if job["state"] in OVER:
            print(f"job {job['id']}: {outcome(job)}")
        else:
            print(f"job {job['id']}: {job.get('machine')} is told to end it; see it end with: devcloud ps {job['id']}")
    return None


def logs(link, args):
    """The output there is, and with `--follow` the rest of it, with the job's status as `run` gives it."""
    if args.follow and args.tail is None:
        return follow(link, args.job, at=args.start)
    held = _Tail(args.tail) if args.tail is not None else sys.stdout.buffer
    stream = Follow(link, args.job, args.start, held)
    before = -1
    try:
        while not stream.once(0) and stream.at != before:
            before = stream.at
    except wire.WireError as error:
        raise refusal(error) from None
    except wire.Unreachable as error:
        raise unreachable(error) from None
    if args.tail is not None:
        sys.stdout.buffer.write(held.lines())
        sys.stdout.buffer.flush()
    if args.follow:
        return follow(link, args.job, at=stream.at)
    if stream.end is None and stream.state != "queued":
        say(f"job {args.job} goes on at byte {stream.at}; follow it with: devcloud logs -f --from {stream.at} {args.job}")
    return None


class _Tail:
    """The last lines of what is written to it."""

    def __init__(self, count):
        self.count, self.held = count, b""

    def write(self, data):
        self.held = b"".join((self.held + data).splitlines(keepends=True)[-self.count:]) if self.count else b""

    def flush(self):
        pass

    def lines(self):
        return self.held


def first_jobs(link, args):
    done = link.call("POST", "/v1/first", {"jobs": [int(job) for job in args.what], "why": args.why, "by": session()})
    if args.json:
        return dump(done)
    print(f"{', '.join(map(str, done['jobs']))} {'go' if len(done['jobs']) > 1 else 'goes'} before all others")
    return None


def first(link, args, project):
    window = link.call("POST", "/v1/first", {"project": project, "seconds": seconds(args.what[0]), "why": args.why,
                                             "by": session()})
    if args.json:
        return dump(window)
    print(f"{project}'s jobs go first until {clock(window['until'])}")
    return None

