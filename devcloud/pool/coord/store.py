"""One writer, including when the administrator runs beside the service.

The two writes outside SQLite are monotone. A commit's objects precede the job; log bytes precede
acknowledgement. Losing the answer to either write just means that the next call finds it done.
"""

import dataclasses
import hmac
import json
import math
import os
import pathlib
import re
import sqlite3
import tempfile
import threading
import time
import urllib.parse
from contextlib import closing, contextmanager
from functools import partial

from .. import wire
from . import fleet, hosts
from .cache import leave
from .fleet import encode, fail
from .plan import eligible, plan
from .plan_api import Decision, History, Job, Machine
from .source import Sources


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=FULL;
CREATE TABLE IF NOT EXISTS meta(generation INTEGER, disk_id TEXT, signing_key TEXT, next_id INTEGER, copied REAL);
CREATE TABLE IF NOT EXISTS tokens(role TEXT, name TEXT, digest TEXT UNIQUE, PRIMARY KEY(role, name));
CREATE TABLE IF NOT EXISTS machines(
 name TEXT PRIMARY KEY, config JSON, incarnation TEXT, seq INTEGER, heard REAL, facts JSON, load JSON,
 workspaces JSON, waiting INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS retired(machine TEXT, incarnation TEXT, PRIMARY KEY(machine, incarnation));
CREATE TABLE IF NOT EXISTS backups(started INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS pending_admission(machine TEXT PRIMARY KEY, change TEXT);
CREATE TABLE IF NOT EXISTS jobs(
 id INTEGER PRIMARY KEY, key TEXT UNIQUE, submission JSON, submitted REAL, state TEXT, attempt INTEGER DEFAULT 0,
 cancelled INTEGER DEFAULT 0, ended REAL, why TEXT DEFAULT '', reason JSON, estimate JSON,
 missing INTEGER DEFAULT 0, priority INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS live ON jobs(state, submitted);
CREATE INDEX IF NOT EXISTS submitted ON jobs(submitted);
CREATE TABLE IF NOT EXISTS aliases(id INTEGER PRIMARY KEY, job INTEGER);
CREATE TABLE IF NOT EXISTS before_recovery(job INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS missing_reports(machine TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS attempts(
 job INTEGER, attempt INTEGER, machine TEXT, incarnation TEXT, generation INTEGER, granted REAL,
 grant_body JSON, state TEXT, report JSON, use JSON, end JSON, PRIMARY KEY(job, attempt));
CREATE INDEX IF NOT EXISTS owned ON attempts(machine, state);
CREATE INDEX IF NOT EXISTS begun ON attempts(machine, granted);
CREATE TABLE IF NOT EXISTS keeps(job INTEGER, path TEXT, until REAL, PRIMARY KEY(job, path));
CREATE TABLE IF NOT EXISTS projects(project TEXT PRIMARY KEY, pool_toml TEXT);
CREATE TABLE IF NOT EXISTS first_windows(project TEXT, until REAL, why TEXT, by TEXT);
CREATE TABLE IF NOT EXISTS first_jobs(job INTEGER PRIMARY KEY, turn INTEGER, at REAL, why TEXT, by TEXT);
CREATE TABLE IF NOT EXISTS use_history(
 job INTEGER PRIMARY KEY, project TEXT, name TEXT, seconds REAL, machine TEXT, cores REAL, gb REAL, gpu REAL, gpu_gb REAL);
CREATE TABLE IF NOT EXISTS decisions(made REAL, job INTEGER, decision JSON);
CREATE INDEX IF NOT EXISTS decided ON decisions(job);
CREATE TABLE IF NOT EXISTS samples(machine TEXT, minute INTEGER, sample JSON, PRIMARY KEY(machine, minute));
"""

# The previous refusal belongs to the attempt, not to the queued job.
_CURRENT = """SELECT j.*, a.machine, a.granted, a.generation, a.grant_body, a.report, a.use, a.end,
 a.state AS phase, m.heard FROM jobs j LEFT JOIN attempts a ON j.id=a.job AND j.attempt=a.attempt
 AND j.state!='queued' LEFT JOIN machines m ON m.name=a.machine """
# Outputs that somebody asked to have kept, where they are or will be. Read at every wait of every machine: in one go, and CROSS, which
# has SQLite begin with the few that are kept: by itself it began with all that ever ran on the machine.
_KEPT_FOR = ("FROM keeps k CROSS JOIN jobs j ON j.id=coalesce((SELECT job FROM aliases WHERE id=k.job),k.job) "
             "CROSS JOIN attempts a ON a.job=j.id AND a.attempt=j.attempt AND j.state!='queued' WHERE k.until>? AND NOT EXISTS(SELECT 1 FROM json_each(a.report,'$.not_kept') WHERE key=k.path) ")
_LIVE = "j.state IN ('queued','granted','running')"
_ACTIVE = "j.state IN ('granted','running')"

sqlite3.register_converter("JSON", json.loads)


def reason(kind, text, machine=None, holders=()):
    return dict(kind=kind, text=text, machine=machine, holders=list(holders), until=None)


def _known_of(attempt):
    """What the queue goes by, of an attempt."""
    r, u = attempt and attempt["report"] or {}, attempt and attempt["use"] or {}
    return attempt and (attempt["state"], r.get("outputs"), r.get("not_kept"), u.get("kept_gb"), u.get("kept_gpu_gb"))


def reachable(heard, now):
    return heard is not None and now - heard < wire.UNHEARD_S


def positive(n):
    return type(n) in (int, float) and math.isfinite(n) and n > 0


def output_path(path):
    if not isinstance(path, str) or any(p in ("", ".", "..") for p in path.split("/")) or "\0" in path:
        raise ValueError("expected a relative output path")
    return path


def check_submission(body):
    """A deferred job must be safe for the planner before it can wait for anything."""
    if not re.fullmatch("[a-f0-9]{32}", body["key"]) or not body["project"] or not body["command"]:
        raise ValueError("expected a key, project and command")
    needs = body["needs"]
    if not isinstance(needs, dict):
        raise ValueError("expected resource figures")
    for field in ("project", "worktree", "command", "name", "on"):
        if field in ("name", "on") and body.get(field) is None:
            continue
        if not isinstance(body[field], str):
            raise ValueError(f"expected text for {field}")
    for record, fields in ((body, ("background", "once")), (needs, ("gpu", "alone", "risky"))):
        for field in fields:
            if field in record and not isinstance(record[field], bool):
                raise ValueError(f"expected true or false for {field}")
    if needs.get("os") is not None and not isinstance(needs["os"], str):
        raise ValueError("expected an operating system name")
    if body.get("limit_s") is not None and not positive(body["limit_s"]):
        raise ValueError("expected positive seconds or null")
    if not isinstance(body.get("after", []), list) or not isinstance(body.get("out", []), list):
        raise ValueError("expected a list of dependencies and a list of outputs")
    for path in body.get("out", []):
        output_path(path)
    for dep in body.get("after", []):
        if type(dep["job"]) is not int:
            raise ValueError("expected a job number")
        if dep.get("path") is not None:
            output_path(dep["path"])
            if body.get("in") is not None:
                raise ValueError("cannot copy inputs into a continuation's workspace")
    if body.get("in") is not None and (type(body["in"]) is not int or body["in"] <= 0):
        raise ValueError("expected a workspace's job number")


def _kept(row, what="gb"):
    """The memory kept for a job that was granted, or "gpu_gb", a card's: as its machine says, else as the grant does. None: all it asked for."""
    said = (row["use"] or {}).get("kept_" + what) if row["phase"] == "running" else None
    return (row["grant_body"] or {}).get("reserve_" + what) if said is None else said


def check_report(body):
    """Bad measurements must not enter a later planning call for the whole pool."""
    def figures(record, *keys):
        for key in keys:
            n = record.get(key)
            if type(n) not in (int, float) or not math.isfinite(n) or n < 0:
                raise ValueError(f"bad {key} measurement")

    facts, live = body["facts"], body["now"]
    figures(facts, "gb", "reserve_gb", "cores")
    if not facts["cores"] or not facts.get("os") or not isinstance(live.get("open"), bool):
        raise ValueError("missing machine capabilities")
    figures(live, "busy_cores", "pool_cores", "free_gb", "disk_free_gb")
    for key in ("load_cores", "aside_cores", "disk_wanted_gb", "disk_coming_gb", "sent_gb"):
        if key in live:
            figures(live, key)
    if {g["index"] for g in facts["gpus"]} != {g["index"] for g in live["gpus"]}:
        raise ValueError("missing card measurements")
    for g in facts["gpus"]:
        figures(g, "index", "gb")
    for g in live["gpus"]:
        figures(g, "index", "use", "used_gb", "pool_gb")
    for w in body["workspaces"]:
        if not all(isinstance(w.get(k), str) for k in ("id", "project", "worktree")) or not all(
                k in w for k in ("job", "attempt", "busy")):
            raise ValueError("invalid workspace")
    for a in body["attempts"]:
        if type(a["job"]) is not int or type(a["attempt"]) is not int:
            raise ValueError("invalid attempt")
        if a.get("began") is not None:
            figures(a, "began")
        if a.get("workspace") and not isinstance(a["workspace"]["id"], str):
            raise ValueError("invalid workspace")
        if gb := a.get("outputs_gb"):
            figures(gb, *gb)
        for key in ("cores", "gb", "gpu", "gpu_gb", "kept_gb", "kept_gpu_gb", "short"):
            if (a.get("use") or {}).get(key) is not None:
                figures(a["use"], key)


LOG_PIECE = 1 << 20
CACHE_S = 14 * 86400         # how long a job may read and write what jobs compiled: longer than one runs
ROOM = {"cores", "memory", "gpu", "gpu-memory", "alone"}      # a wait goes from one of these to another at almost every report
SAID_S = 300                 # a wait whose kind stays the same is written down so often, however its holders change
DECISIONS_S = 7 * 86400      # how long what was decided is known
AWAY = ("out", "gone")       # a machine that is taken out for a time, and one that is not there any more


class Store(fleet.Fleet):
    CURRENT, ACTIVE, DECISIONS_S = _CURRENT, _ACTIVE, DECISIONS_S

    def __init__(self, path, planner=None, clock=time.time):
        self.planner, self.clock = planner or plan, clock
        lock = threading.RLock()
        self.changed, self.logged = threading.Condition(lock), threading.Condition(lock)     # who waits for a machine's word, and who follows a job
        self.tell, self.said = (), {}
        self.copying, self.copies = threading.Lock(), {}
        self.path = pathlib.Path(path)
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.sources = Sources(self.path)
        self.logs = self.path / "logs"
        self.logs.mkdir(exist_ok=True)
        self.db = sqlite3.connect(self.path / "record.sqlite", detect_types=sqlite3.PARSE_DECLTYPES,
                                  isolation_level=None, check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA + fleet.SCHEMA + hosts.SCHEMA)
        for table, column, kind in fleet.COLUMNS:
            if column not in {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
                if column.startswith("asked_"):
                    self.db.execute(f"UPDATE use_history SET {column}=(SELECT json_extract(submission,'$.{'asked' if column == 'asked_gpu_gb' else 'needs'}.{column[6:]}') FROM jobs WHERE id=job)")
                elif column == "exit":
                    self.db.execute("UPDATE use_history SET exit=(SELECT json_extract(a.end,'$.exit') FROM attempts a JOIN jobs j ON j.id=a.job "
                                    "AND j.attempt=a.attempt WHERE a.job=use_history.job)")
        self.kept = self.path / "kept"
        self.gone = self.kept / ".gone"
        self.gone.mkdir(parents=True, exist_ok=True)
        self.url = None         # where the outputs kept here are served
        self.cache = None       # and what jobs compiled, by cache.py
        self.login_ca = None    # whose logins the machines let in (login.py)
        with self._tx():
            disk = self.path / "disk_id"
            if not disk.exists():
                wire.write_durably(disk, wire.token())
            identity = disk.read_text()
            if not self._meta():
                self._run("INSERT INTO meta VALUES(1,?,?,1,?)", identity, wire.token(), self.clock())
            elif self._meta()["disk_id"] != identity:
                self._recover(identity)

    def close(self):
        self.db.close()

    @contextmanager
    def _tx(self, write=True):
        with self.changed:
            self.tell = (self.changed, self.logged) if write else ()        # less, where the body knows better: each wakes a hundred that ask anew
            with self.db:
                self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield
            for waiting in self.tell:
                waiting.notify_all()

    def _run(self, sql, *args):
        return self.db.execute(sql, args)

    def _one(self, sql, *args):
        return self._run(sql, *args).fetchone()

    def _meta(self):
        return self._one("SELECT * FROM meta")

    def _row(self, job):
        row = self._one(_CURRENT + "WHERE j.id=coalesce((SELECT job FROM aliases WHERE id=?),?)", job, job)
        if not row:
            fail(404, "not-known", f"Job {job} is not known.")
        return row

    def _machine(self, name):
        row = self._one("SELECT * FROM machines WHERE name=?", name)
        if not row:
            fail(404, "not-known", f"Machine {name} is not known.")
        return row

    def authenticate(self, token, role):
        with self._tx(False):
            row = self._one("SELECT * FROM tokens WHERE digest=?", wire.digest(token))
            if not row:
                fail(401, "unauthorized", "A valid token is required.")
            if row["role"] != role:
                fail(403, "forbidden", "That token cannot do this.")
            return row["name"]

    def _runner(self, machine, token):
        # A token can change while receiving a body or holding a wait open.
        if token is not None and not self._one(
                "SELECT 1 FROM tokens WHERE role='runner' AND name=? AND digest=?", machine, wire.digest(token)):
            fail(401, "unauthorized", "The machine's token was renewed.")

    def _token(self, role, name):
        token = wire.token()
        self._run("INSERT OR REPLACE INTO tokens VALUES(?,?,?)", role, name, wire.digest(token))
        return token

    def token(self, role, name):
        with self._tx():
            if role == "runner":
                self._renew(self._machine(name))
                self._plan()
            return self._token(role, name)

    def _admit(self, name):
        if self._one("SELECT 1 FROM backups"):
            self._run("INSERT OR REPLACE INTO pending_admission VALUES(?,?)", name, wire.token())

    def _renew(self, m):
        name = m["name"]
        busy = self._one(_CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", name)
        lost = self._one("SELECT 1 FROM missing_reports WHERE machine=?", name)
        recent = m["config"]["state"] not in AWAY and reachable(m["heard"], self.clock())
        if m["waiting"] or (busy and not lost) or recent:
            fail(409, "machine-in-use", f"{name} is in use. Drain it and take it out before renewing its token.")
        self._run("UPDATE machines SET heard=NULL,incarnation=NULL,seq=NULL,facts=NULL,load=NULL,workspaces=NULL "
                  "WHERE name=?", name)
        self._run("DELETE FROM retired WHERE machine=?", name)
        self._admit(name)

    def machine(self, fields, name=None):
        with self._tx():
            adding = name is None
            name = name or fields["name"]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
                raise ValueError("invalid machine name")
            current = self._one("SELECT * FROM machines WHERE name=?", name)
            # a machine that comes back to its record, restored at another address, still has the token
            holds = current and fields.get("holds") and self._one(
                "SELECT 1 FROM tokens WHERE role='runner' AND name=? AND digest=?", name, fields["holds"])
            renew = adding and (not current or fields.get("renew") and not holds)
            if not current and not adding:
                self._machine(name)
            if current and renew:
                self._renew(current)
            cfg = current["config"].copy() if current else dict(name=name, state="open", projects=[],
                                                               permissions={}, ssh=None, owner=None, kind=None)
            for key in ("state", "projects", "permissions", "ssh", "owner", "kind", "cloud"):
                if key in fields:
                    cfg[key] = fields[key]
            if cfg.get("cloud") and not all(isinstance(cfg["cloud"].get(k), str) for k in ("account", "place", "name")):
                raise ValueError("a machine's cloud is its account, its place and its name there")
            if cfg["state"] not in ("open", "draining", *AWAY):
                raise ValueError("invalid machine state")
            if cfg["state"] == "gone" and current and (current["waiting"] or self._one(
                    _CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", name)):
                fail(409, "machine-in-use", f"{name} has jobs, or a report of them is due.")
            if cfg["projects"] != "all" and not isinstance(cfg["projects"], list):
                raise ValueError("projects must be a list or all")
            cfg["permissions"] = dict(start=False, stop=False, delete=False) | cfg["permissions"]
            self._run("INSERT INTO machines(name,config) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET "
                      "config=excluded.config", name, encode(cfg))
            if not current or not renew and current["config"]["state"] in AWAY and cfg["state"] not in AWAY:
                self._admit(name)
            if (self._waiting() and cfg["state"] not in AWAY and (not current or current["heard"] is None)):
                self._run("UPDATE machines SET waiting=1 WHERE name=?", name)
            token = self._token("runner", name) if renew else None
            self._plan()
            return {"token": token} if token else cfg

    def project(self, body):
        """What stands in for `devenv/pool.toml` in this project's checkouts that have none; null: nothing."""
        with self._tx():
            if body["pool_toml"] is None:
                self._run("DELETE FROM projects WHERE project=?", body["project"])
            elif isinstance(body["pool_toml"], str) and isinstance(body["project"], str):
                self._run("INSERT OR REPLACE INTO projects VALUES(?,?)", body["project"], body["pool_toml"])
            else:
                raise ValueError("expected a project and a text")
        return {}

    def first(self, body):
        with self._tx():
            now = self.clock()
            if not body["why"].strip():
                raise ValueError("give the reason")
            if "jobs" in body:
                return self._first_jobs(body, now)
            if not positive(body["seconds"]):
                raise ValueError("give the duration")
            old = self._one("SELECT * FROM first_windows WHERE project=? AND until>?", body["project"], now)
            if old:
                fail(409, "first", f"{old['by']} has this window until {old['until']}: {old['why']}", **dict(old))
            args = body["project"], now + body["seconds"], body["why"], body["by"]
            self._run("INSERT INTO first_windows VALUES(?,?,?,?)", *args)
            self._plan()
            return dict(zip(("project", "until", "why", "by"), args))

    def _first_jobs(self, body, now):
        """These before all others, in this order, and right before each what it still waits for. One put first earlier keeps its turn."""
        order = []

        def visit(job):
            row = self._row(job)
            if row["state"] in wire.FINAL or row["id"] in order:
                return
            s = row["submission"]
            for earlier in (*([s["in"]] if s.get("in") else ()), *(dep["job"] for dep in s.get("after", []))):
                visit(earlier)
            order.append(row["id"])

        for job in body["jobs"]:
            visit(job)
        if not order:
            fail(409, "first", "These jobs have ended.")
        turn = self._one("SELECT coalesce(max(turn),0) FROM first_jobs")[0]
        for i, job in enumerate(order, 1):
            self._run("INSERT OR IGNORE INTO first_jobs VALUES(?,?,?,?,?)", job, turn + i, now, body["why"], body["by"])
        self._plan()
        order = [r[0] for r in self._run("SELECT f.job FROM first_jobs f JOIN jobs j ON j.id=f.job WHERE j.ended IS NULL ORDER BY f.turn") if r[0] in order]
        return {"jobs": order, "why": body["why"], "by": body["by"]}

    def _windows(self, now):
        return {r["project"]: dict(r) for r in self._run("SELECT * FROM first_windows WHERE until>?", now)}

    def _view(self, row, now, windows):
        s = row["submission"]
        job = {k: s.get(k) for k in ("project", "worktree", "commit", "dirty", "name", "command", "by", "asked",
                                      "needs", "limit_s", "background", "once", "on", "after", "in", "out")}
        if "asked_in" in s:
            job["in"] = s["asked_in"]
        job.update({k: row[k] for k in ("id", "state", "submitted", "attempt", "machine", "granted", "ended",
                                        "why", "reason", "estimate", "end")})
        r = row["report"] or {}
        unknown = row["state"] in ("granted", "running") and not reachable(row["heard"], now)
        if unknown:
            job["state"] = "unknown"
        job.update(first=s["project"] in windows or bool(self._one("SELECT 1 FROM first_jobs WHERE job=?", row["id"])), began=r.get("began"), doing=r.get("doing", ""),
                   use=row["use"] or {}, workspace=r.get("workspace"), turn=r.get("turn"), outputs=r.get("outputs", []) + self._held_here(row, r, now), outputs_gb=r.get("outputs_gb") or {},
                   rerun_of_unknown_end=bool(row["reruns"]), reruns=row["reruns"], unknown=unknown)
        return job

    def _held_here(self, row, report, now):
        """Its outputs that its machine has sent here to have room, and has no more."""
        gone = report.get("not_kept") or {}
        return [r[0] for r in self._run("SELECT path FROM kept WHERE job=? AND attempt=? AND until>? ORDER BY path", row["id"], row["attempt"], now)
                if r[0] in gone] if gone else []

    def _job(self, job):
        now = self.clock()
        return self._view(self._row(job), now, self._windows(now))

    def job(self, job):
        with self._tx(False):
            return self._job(job)

    def jobs(self, state=None, project=None, limit=None):
        with self._tx(False):
            now = self.clock()
            windows = self._windows(now)
            result = []
            for row in self._run(_CURRENT + "ORDER BY j.submitted DESC, j.id DESC"):
                if limit is not None and len(result) >= limit:
                    break
                job = self._view(row, now, windows)
                if (not project or job["project"] == project) and (not state or job["state"] == state):
                    result.append(job)
            return result

    def _machines(self, now):
        for m in self._run("SELECT * FROM machines ORDER BY name"):
            view = dict(m["config"], heard=m["heard"], reachable=reachable(m["heard"], now), facts=m["facts"] or {},
                        now=m["load"] or {}, running=[], granted=[], power=m["power"])
            for r in self._run(_CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", m["name"]):
                view[r["state"]].append(r["id"])
            yield view

    def machines(self):
        with self._tx(False):
            return list(self._machines(self.clock()))

    def to_log_in(self, name):
        """The machine's facts, and whom it lets in: a name comes round again, a runner's store doesn't."""
        with self._tx(False):
            m = self._machine(name)
            return m["facts"] or {}, f"{name}/{(m['incarnation'] or '/').split('/')[1]}"

    def _waiting(self):
        return [r[0] for r in self._run("SELECT name FROM machines WHERE waiting ORDER BY name")] + [
            f"the list of {r[0]}'s machines" for r in self._run("SELECT account FROM due_accounts")]

    def top(self):
        with self._tx(False):
            now = self.clock()
            windows = self._windows(now)
            waiting = self._waiting()
            jobs = self._run(_CURRENT + "WHERE " + _LIVE + " ORDER BY j.priority,j.submitted,j.id")
            recent = self._run(_CURRENT + "WHERE j.ended IS NOT NULL ORDER BY j.ended DESC LIMIT 10")
            changes = [dict(r) for r in self._run(
                "SELECT id,machine,what,made,why,by,state,ended,error FROM changes WHERE state='open' OR id IN "
                "(SELECT id FROM changes WHERE state!='open' ORDER BY ended DESC LIMIT 10) ORDER BY id")]
            named = [dict(r) for r in self._run("SELECT f.* FROM first_jobs f JOIN jobs j ON j.id=f.job WHERE j.ended IS NULL ORDER BY f.turn")]
            kinds = [dict(name=r["name"], projects=r["spec"]["projects"], error=r["error"], paused_until=r["paused"] if r["paused"] > now else None)
                     for r in self._run("SELECT * FROM kinds ORDER BY name")]
            return dict(now=now, kinds=kinds, changes=changes, generation=self._meta()["generation"], first=list(windows.values()), first_jobs=named,
                        recover={"waiting_for": waiting} if waiting else None, copied=self._copied(), machines=list(self._machines(now)),
                        jobs=[self._view(r, now, windows) for r in jobs],
                        recent=[self._view(r, now, windows) for r in recent])

    def _copied(self):
        """When the record was last copied elsewhere, or None."""
        row = self._one("SELECT started FROM backups")
        return row["started"] if row and row["started"] > 1 else None

    def _history(self):
        return [History(**dict(r)) for r in self._run(
            "SELECT project,name,seconds,machine,cores,gb,gpu,gpu_gb,asked_cores,asked_gb,asked_gpu_gb,exit FROM use_history ORDER BY rowid DESC LIMIT 5000")]

    def _fill(self, body):
        needs = body["needs"].copy()
        name = body.get("name") or body["command"]
        recent = list(self._run("SELECT * FROM use_history WHERE project=? AND name=? ORDER BY rowid DESC LIMIT 10",
                                body["project"], name))
        for key, default in (("cores", 2), ("gb", 4), ("gpu_gb", 4 if needs.get("gpu") else 0)):
            if needs.get(key) is None:
                peak = max((r[key] for r in recent), default=0)
                needs[key] = math.ceil(peak * 1.2) if peak and default else default
            if not positive(needs[key]) and not (key == "gpu_gb" and not needs.get("gpu")
                                                 and type(needs[key]) in (int, float) and needs[key] == 0):
                raise ValueError(f"expected a positive {key} figure")
        # The client says "linux" of a job that says nothing. One that goes on in another's checkout, or names its machine, has said it by that.
        if body.get("in") and (before := self._one("SELECT submission FROM jobs WHERE id=?", body["in"])):
            needs["os"] = before["submission"]["needs"].get("os")
        elif body.get("on") and (there := self._one("SELECT facts FROM machines WHERE name=?", body["on"])) and there["facts"]:
            needs["os"] = there["facts"]["os"]
        return dict(body, asked=body["needs"], needs=needs)

    def _known(self, body):
        row = self._one("SELECT id,submission FROM jobs WHERE key=?", body["key"])
        if row:
            original = row["submission"]
            original["needs"] = original.pop("asked")
            if "asked_in" in original:
                original["in"] = original.pop("asked_in")
            if original != body:
                fail(409, "key-reused", "This key belongs to another submission.", id=row["id"])
            return self._job(row["id"])

    def submit(self, body, pack):
        body = {k: v for k, v in body.items() if k not in ("asked", "asked_in")}
        with self._tx(False):
            known = self._known(body)
            if known:
                return known
            check_submission(body)
            _, why = eligible(self._fill(body), None, [*self._places({}), *self._kind_places()])     # before a history is sent for nothing
            if why and why["kind"] in ("none-fits", "project"):
                fail(409, "none-fits", why["text"], reason=why)
        # Index packs without holding up reports. Two concurrent submissions may have the same key.
        if not body.get("in"):
            self.sources.receive(body["project"], body["commit"], pack)
        with self._tx():
            known = self._known(body)
            if known:
                return known
            s = self._fill(body)
            for dep in s.get("after", []):
                self._row(dep["job"])
            prev = self._row(s["in"]) if s.get("in") else None
            required = prev["machine"] if prev and prev["state"] not in ("queued", "granted") else None
            _, why = eligible(s, required, [*self._places({}), *self._kind_places()])
            if why and why["kind"] in ("none-fits", "project"):       # neither ends by itself
                fail(409, "none-fits", why["text"], reason=why)
            job = self._meta()["next_id"]
            self._run("UPDATE meta SET next_id=next_id+1")
            self._run("INSERT INTO jobs(id,key,submission,submitted,state) VALUES(?,?,?,?,'queued')",
                      job, s["key"], encode(s), self.clock())
            self._plan()
            return self._job(job)

    def tidy_sources(self):
        with self._tx(False):
            needed = {r["submission"]["commit"] for r in self._run(_CURRENT + "WHERE " + _LIVE) if r["submission"].get("commit")}
        self.sources.tidy(needed)

    def source(self, machine, project, commit, have, token=None, gone=lambda: False):
        with self._tx(False):
            self._runner(machine, token)
            if not any(r["submission"]["project"] == project and r["submission"]["commit"] == commit
                       for r in self._run(_CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", machine)):
                fail(403, "forbidden", "No grant for this source state.")
        return self.sources.pack(project, commit, have, gone)

    def _finish(self, job, state, why="", ended=None):
        self._run("UPDATE jobs SET state=?,ended=?,why=?,reason=NULL,estimate=NULL WHERE id=?",
                  state, ended if ended is not None else self.clock(), why, job)

    def cancel(self, job):
        with self._tx():
            row = self._row(job)
            if row["state"] not in wire.FINAL:
                self._run("UPDATE jobs SET cancelled=1 WHERE id=?", row["id"])
                if row["state"] == "queued" and not self._waiting():
                    self._finish(row["id"], "cancelled", "Cancelled before a grant.")
                self._plan()
            return self._job(job)

    def backup(self):
        with self.backup_file() as (target, copy):
            data = target.read_bytes()
        self.copy_is_safe(copy)
        return data

    def copy_is_safe(self, copy):
        """Whoever took it has it on disk. That lets the machines in it have work: a restore of it would know them."""
        copied, pending = self.copies.get(copy) or fail(404, "not-known", "No such copy; take another.")
        with self._tx():
            self._run("UPDATE backups SET started=?", int(copied))
            if pending:
                self.db.executemany("DELETE FROM pending_admission WHERE machine=? AND change=?", pending)
                self._plan()

    @contextmanager
    def backup_file(self):
        """(a file, the name of this copy). A separate WAL reader lets reports commit during the copy."""
        with self.copying, tempfile.TemporaryDirectory(dir=self.path) as folder:
            with self._tx():
                self._run("INSERT INTO backups SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM backups)")
            target = pathlib.Path(folder) / "copy"
            with closing(sqlite3.connect(self.path / "record.sqlite")) as reader, closing(sqlite3.connect(target)) as dest:
                copied = self.clock()
                reader.backup(dest)
                pending = list(dest.execute("SELECT machine,change FROM pending_admission"))
                with dest:
                    dest.execute("DELETE FROM pending_admission")
                    dest.execute("UPDATE meta SET disk_id='', copied=?", (copied,))
            name = wire.token()
            self.copies = dict([*self.copies.items(), (name, (copied, pending))][-8:])
            yield target, name

    def recover(self):
        with self._tx():
            self._recover(self._meta()["disk_id"])

    def _recover(self, identity):
        meta = self._meta()
        now = self.clock()
        generation = max(meta["generation"] + 1, int(now * 1_000_000))
        self._run("UPDATE meta SET generation=?,disk_id=?,next_id=next_id+?,copied=?",
                  generation, identity, 100000 + max(0, int(now - meta["copied"])), now)
        for m in list(self._run("SELECT * FROM machines")):
            busy = self._one(_CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", m["name"])
            self._run("UPDATE machines SET waiting=?,heard=NULL WHERE name=?",
                      m["waiting"] or m["config"]["state"] not in AWAY or bool(busy), m["name"])
        for a in {m["config"]["cloud"]["account"] for m in self._run("SELECT config FROM machines") if m["config"].get("cloud") and (
                m["config"]["state"] != "gone")} | {
                k["spec"]["account"] for k in self._run("SELECT spec FROM kinds")}:
            self._run("INSERT OR IGNORE INTO due_accounts VALUES(?,?)", a, meta["copied"])
        self._forget_leaving(meta["copied"])
        # Wait for imports before ending even a queued job: the old writer may already have granted it.
        known = {}
        for r in list(self._run(_CURRENT + "WHERE " + _LIVE)):
            self._run("INSERT OR IGNORE INTO before_recovery VALUES(?)", r["id"])
            s = r["submission"]
            if s["project"] not in known:
                known[s["project"]] = set(self.sources.have(s["project"]))
            self._run("UPDATE jobs SET missing=? WHERE id=?",
                      not s.get("in") and s["commit"] not in known[s["project"]], r["id"])
        self._plan()

    def lost(self, machine, plan=True):
        """End what the machine ran, and give it no more. `plan` is False outside the server, which alone knows the address that a grant names;
        it plans at the next report."""
        with self._tx():
            m = self._machine(machine)
            cfg = dict(m["config"], state="out")
            self._run("UPDATE machines SET waiting=0,heard=NULL,config=?,workspaces='[]' WHERE name=?",
                      encode(cfg), machine)
            if m["waiting"]:
                self._run("INSERT OR IGNORE INTO missing_reports VALUES(?)", machine)
            else:
                self._lost_attempts(machine)
            if plan:
                self._plan()
            elif not self._waiting():
                self._reconciled()

    def _lost_attempts(self, machine):
        for row in list(self._run(_CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", machine)):
            self._finish(row["id"], "cancelled" if row["cancelled"] else "lost", "Machine declared lost.")

    def _reconciled(self):
        # A refusal after the copy may have been followed by a grant elsewhere. Resolve losses *last*.
        missing = list(self._run("SELECT machine FROM missing_reports"))
        for machine, in missing:
            self._lost_attempts(machine)
        if missing:
            for job, in list(self._run("SELECT id FROM jobs WHERE state='queued' AND cancelled=0 "
                                       "AND id IN (SELECT job FROM before_recovery)")):
                self._finish(job, "lost", "A lost machine may have run it since the last copy.")
            self._run("DELETE FROM missing_reports")
        self._run("DELETE FROM before_recovery")
        for job, in list(self._run("SELECT id FROM jobs WHERE state='queued' AND cancelled")):
            self._finish(job, "cancelled", "Cancelled before launch.")

    def cache_key(self):
        with self._tx(False):
            return self._cache_key()

    def _cache_key(self):
        return hmac.digest(self._meta()["signing_key"].encode(), b"cache", "sha256").hex()

    def _signature(self, machine, grant):
        data = encode([machine, grant]).encode()
        return hmac.digest(self._meta()["signing_key"].encode(), data, "sha256").hex()

    def _record_grant(self, machine, grant):
        job, n = grant["job"], grant["attempt"]
        self._run("INSERT INTO attempts(job,attempt,machine,incarnation,generation,granted,grant_body,state) "
                  "VALUES(?,?,?,?,?,?,?,'granted')", job, n, machine, grant["incarnation"], grant["generation"],
                  grant["granted"], encode(grant))
        if (before := self._row(job)["before"]) and before[-1][1] is None:      # what comes of that log from now on is not shown
            self._run("UPDATE jobs SET before=? WHERE id=?", encode([*before[:-1], [before[-1][0], self._size(job, before[-1][0]), before[-1][2]]]), job)
        # A signed result may arrive after the machine was declared lost.
        self._run("UPDATE jobs SET state=CASE WHEN ended IS NULL THEN 'granted' ELSE state END,"
                  "attempt=?,reason=NULL,estimate=NULL WHERE id=? AND attempt<?", n, job, n)

    def _import(self, machine, item):
        # The runner can speak only for its machine, never introduce a command or change its figures.
        grant = dict(item.get("grant") or {})
        proof = grant.pop("signature", "")
        job, n = item["job"], item["attempt"]
        if ((job, n) != (grant.get("job"), grant.get("attempt")) or
                not hmac.compare_digest(proof, self._signature(machine, grant))):
            fail(403, "grant", "The record did not issue this grant to this machine.")
        grant["signature"] = proof
        s = grant["submission"]
        known = self._one("SELECT * FROM jobs WHERE id=?", job)
        if known and known["key"] != s["key"]:
            fail(409, "collision", "Two recovered jobs have the same id.")
        if not known:
            other = self._one("SELECT * FROM jobs WHERE key=?", s["key"])
            if other:
                if other["attempt"]:
                    fail(409, "collision", "Two granted jobs have the same key.")
                self._run("INSERT INTO aliases VALUES(?,?)", other["id"], job)
                self._run("UPDATE aliases SET job=? WHERE job=?", job, other["id"])
                self._run("UPDATE OR REPLACE first_jobs SET job=? WHERE job=?", job, other["id"])
                self._run("DELETE FROM jobs WHERE id=?", other["id"])
            missing = not s.get("in") and s["commit"] not in self.sources.have(s["project"])
            self._run("INSERT INTO jobs(id,key,submission,submitted,state,missing,cancelled) "
                      "VALUES(?,?,?,?,'queued',?,?)", job, s["key"], encode(s), grant["submitted"], missing,
                      bool(other and other["cancelled"]))
            self._run("UPDATE meta SET next_id=max(next_id,?)", job + 1)
        self._record_grant(machine, grant)
        if grant.get("again") is False and not (s.get("once") or s.get("in") or s["needs"].get("alone")):
            self._run("UPDATE jobs SET reruns=max(reruns,1) WHERE id=?", job)       # it had been run again already, which the backup doesn't know
        self._run("INSERT OR IGNORE INTO before_recovery VALUES(?)", job)

    def _attempt(self, machine, job, n):
        a = self._one("SELECT * FROM attempts WHERE job=? AND attempt=?", job, n)
        if a and a["machine"] != machine:
            fail(403, "attempt", "This attempt belongs to another machine.")
        return a

    def _refused(self, row):
        # A later grant could be in the very same full report. Settle cancellation in _reconciled.
        self._run("UPDATE jobs SET state='queued' WHERE id=?", row["id"])

    def _failures(self, j, now):
        """Job faults count toward a final refusal. Machine faults cool only that placement."""
        faults, delays = [], {}
        for machine, report in self._run("SELECT machine, report FROM attempts WHERE job=? AND state='refused' "
                                         "ORDER BY attempt", j.id):
            if report.get("job_fault"):
                faults.append(report)
            elif "refused_at" in report:
                delays[machine] = min(600, delays.get(machine, 30) * 2)
                until = report["refused_at"] + delays[machine]
                if until > now:
                    why = report.get("why") or "machine refused the job"
                    j.refusals[machine] = dict(reason("local-rule", f"{machine}: {why}; waiting to retry.", machine),
                                               until=until)
        # Where its machine ran short of memory it would be the next to end again, for as long as others hold it there.
        delays = {}
        for machine, end in self._run("SELECT machine, end FROM attempts WHERE job=? AND state='ended' ORDER BY attempt", j.id):
            if end["why"] in ("room", "machine-memory", "disk-room"):
                delays[machine] = min(600, delays.get(machine, 60) * 2)
                if (until := end["ended"] + delays[machine]) > now:
                    j.refusals[machine] = dict(reason("memory", f"{machine}: it ran short of {'disk' if end['why'] == 'disk-room' else 'memory'}; waiting to retry.", machine), until=until)
        if len(faults) >= 3:
            return faults[-1].get("why") or "Three refusals for a reason of the job's own."

    def _ended(self, row, item, attempt, rebooted):
        end = item["end"]
        if not re.fullmatch("[a-z-]{1,40}", str(end["why"])) or not isinstance(end["log_bytes"], int) or end["log_bytes"] < 0:
            raise ValueError("invalid end")
        if row["state"] not in wire.FINAL:
            if why := dict(room="Its machine ran short of memory: now all that it asked for is kept for it", **{
                    "disk-room": "Its machine's disk was all but full", "still": "It stood still for ten minutes while its machine's owner needed the processors", "machine-memory": "Others on its machine took the memory that was kept for it"}).get(end["why"]):
                return self._again(row, why) if row["state"] != "queued" else None
            state = {"interrupted": "lost", "cancelled": "cancelled"}.get(end["why"], "finished")
            if state == "lost" and rebooted:
                return self._again(row, "The machine restarted under it") if row["state"] != "queued" else None
            if row["cancelled"] and state == "lost":
                state = "cancelled"
            self._finish(row["id"], state, end["why"] if state != "finished" else "", end["ended"])
        if end["why"] in ("exit", "limit"):
            s, u = row["submission"], attempt["report"]["peak"]
            seconds = max(.001, end["ended"] - end["began"])
            self._run("INSERT OR IGNORE INTO use_history VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      row["id"], s["project"], s.get("name") or s["command"], seconds, attempt["machine"],
                      max(u.get("cores") or 0, (end.get("cpu_s") or 0) / seconds), end.get("peak_gb") or 0,
                      min(1, end["gpu_s"] / seconds) if end.get("gpu_s") is not None else u.get("gpu") or 0, end.get("gpu_gb") or 0,
                      s["needs"]["cores"], s["needs"]["gb"], end.get("exit"),
                      (s.get("asked") or {}).get("gpu_gb"))         # none where the figure came from earlier runs already

    def _observe(self, machine, item, full):
        job, n, phase = item["job"], item["attempt"], item["state"]
        if phase not in ("preparing", "running", "refused", "ended"):
            raise ValueError("invalid attempt state")
        old = self._attempt(machine, job, n)
        if not old:
            if not full:
                return
            if phase == "refused" and not item.get("grant"):
                return  # a stop which arrived before its grant
            self._import(machine, item)
            old = self._attempt(machine, job, n)
        if old["state"] == "refused" or old["state"] == "running" and phase in ("preparing", "refused"):
            return
        if old["state"] == "ended":
            if phase == "ended":  # outputs may change, the end cannot
                report = dict(old["report"], outputs=item.get("outputs", []), not_kept=item.get("not_kept", {}), outputs_gb=item.get("outputs_gb") or {})
                self._run("UPDATE attempts SET report=? WHERE job=? AND attempt=?", encode(report), job, n)
            return
        report = {k: v for k, v in item.items() if k not in ("grant", "refused_at")}
        if phase == "refused" and not item.get("job_fault") and old["generation"] == self._meta()["generation"]:
            report["refused_at"] = self.clock()
        peak = (old["report"] or {}).get("peak", {})
        report["peak"] = {k: max(peak.get(k, 0), (item.get("use") or {}).get(k) or 0)
                          for k in ("cores", "gb", "gpu", "gpu_gb")}
        self._run("UPDATE attempts SET state=?,report=?,use=?,end=? WHERE job=? AND attempt=?",
                  phase, encode(report), encode(item.get("use") or {}),
                  encode(item["end"]) if phase == "ended" else None, job, n)
        row = self._row(job)
        if row["attempt"] != n:
            return
        rebooted = old["incarnation"] != self._machine(machine)["incarnation"]
        if phase == "ended":
            self._ended(row, item, self._attempt(machine, job, n), rebooted)
        elif row["state"] not in wire.FINAL:
            if phase == "refused":
                self._refused(row)
            elif phase == "preparing" and row["state"] == "queued" and not rebooted:      # said to be down, and is not
                self._run("UPDATE jobs SET state='granted' WHERE id=?", job)
            elif phase == "running":
                self._run("UPDATE jobs SET state='running' WHERE id=?", job)

    def report(self, machine, body, token=None):
        with self._tx():
            self._runner(machine, token)
            m = self._machine(machine)
            generation = self._meta()["generation"]
            reply = dict(generation=generation, acked=[], gaps=[])
            inc, seq, full = body["incarnation"], body["seq"], body["full"]
            if not isinstance(inc, str) or inc.count("/") != 1 or not all(inc.split("/")):
                raise ValueError("expected a boot id and a store id")
            if type(seq) is not int or seq < 0 or type(full) is not bool:
                raise ValueError("expected a report sequence and a full-report flag")
            if m["incarnation"] and inc.split("/")[1] != m["incarnation"].split("/")[1]:
                fail(409, "machine-changed", f"{machine} has a different runner store. Renew its token first.")
            changed = inc != m["incarnation"]
            if body["generation"] != generation or (changed or m["waiting"]) and not full:
                return reply
            if self._one("SELECT 1 FROM retired WHERE machine=? AND incarnation=?", machine, inc):
                return reply
            if m["seq"] is not None and seq <= m["seq"]:
                return reply
            check_report(body)
            if changed and m["incarnation"]:
                self._run("INSERT INTO retired VALUES(?,?)", machine, m["incarnation"])
            now, was, moved = self.clock(), self._standing(m), changed
            self._run("UPDATE machines SET incarnation=?,seq=?,heard=?,facts=?,load=?,workspaces=?,waiting=0 "
                      "WHERE name=?", inc, seq, now, encode(body["facts"]), encode(body["now"]),
                      encode(body["workspaces"]), machine)
            self._run("INSERT OR REPLACE INTO samples VALUES(?,?,?)", machine, int(now // 60), encode(dict(
                body["now"], pool_gb=round(sum((a.get("use") or {}).get("gb") or 0 for a in body["attempts"] if a.get("state") == "running"), 1),
                state=m["config"]["state"] if self._is(m) == "on" else self._is(m))))
            seen = set()
            for item in body["attempts"]:
                job, n = item["job"], item["attempt"]
                if "state" not in item and "not_kept" in item:
                    # A keep for an attempt already forgotten: not an end or an acknowledgement.
                    a = self._attempt(machine, job, n)
                    if a and a["state"] == "ended":
                        moved, r = True, a["report"]
                        r.setdefault("not_kept", {}).update(item["not_kept"])
                        r["outputs"] = [path for path in r.get("outputs", []) if path not in r["not_kept"]]
                        self._run("UPDATE attempts SET report=? WHERE job=? AND attempt=?", encode(r), job, n)
                    continue
                before = _known_of(self._attempt(machine, job, n))
                self._observe(machine, item, full)
                seen.add((job, n))
                a = self._attempt(machine, job, n)
                moved |= _known_of(a) != before
                if not a:
                    if item["state"] == "refused" and not item.get("grant"):     # of a grant this record never made
                        reply["acked"].append([job, n])
                    continue
                size = self._size(job, n)
                if size < (a["end"] or item).get("log_bytes", 0):
                    reply["gaps"].append(dict(job=job, attempt=n, at=size))
                elif a["state"] in ("ended", "refused"):
                    reply["acked"].append([job, n])
            self._arrived(self._machine(machine))
            if "leaving" in body:
                self._leaving(self._machine(machine), body["leaving"])
            if changed:
                for row in list(self._run(_CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", machine)):
                    if (row["id"], row["attempt"]) not in seen:
                        if row["state"] == "granted":
                            self._refused(row)
                        else:
                            self._again(row, "The machine restarted without the running attempt")
            # Every machine says every few seconds how loaded it is: tick() goes by that. To plan at each such word, and to wake all who wait,
            # was all that this process did (18 machines, 200 jobs).
            if moved or self._standing(self._machine(machine)) != was:
                self._plan()
            else:
                self.tell = ()
            return reply

    def _standing(self, m):
        return m["config"], m["facts"], m["power"], m["waiting"], (m["load"] or {}).get("open"), m["heard"] is not None and reachable(m["heard"], self.clock())

    def _workspace(self, row):
        """Only the actual owner of an idle workspace may name its previous contents."""
        if row["machine"]:
            for w in self._machine(row["machine"])["workspaces"] or []:
                if (w["job"], w["attempt"]) == (row["id"], row["attempt"]):
                    return w["id"]

    def _ticket(self, row, path):
        job, n, machine = row["id"], row["attempt"], row["machine"]
        expires = int(self.clock()) + wire.TICKET_S
        self._run("INSERT OR REPLACE INTO keeps VALUES(?,?,?)", job, path, expires)
        if row["state"] not in wire.FINAL:
            return None
        report = row["report"] or {}
        output = f"{job}-{n}/{path}"
        m = self._machine(machine) if machine else None
        down = m and (self._is(m) not in ("on", "leaving") or m["config"]["state"] in AWAY)
        if (down or path in report.get("not_kept", {})) and self._kept(job, path):
            return dict(job=job, attempt=n, path=path, machine=None, url=self.url + "/out/" + urllib.parse.quote(output),
                        ticket=wire.ticket(wire.digest(self._meta()["signing_key"]), output, expires))
        if path in report.get("not_kept", {}):
            why = report["not_kept"][path]
            early = why.startswith("kept until 2") and why[11:27] > time.strftime("%Y-%m-%d %H:%M", time.gmtime(self.clock()))
            fail(410, "gone", f"{path} of job {job} " + (f"was to be {why}, but is not there any more (a full disk, mostly); make it again" if early else
                                                         f"was {why}; make it again" if why.startswith("kept until 2") else f"is not kept: {why}"))
        if path not in report.get("outputs", []) and not self._workspace(row):
            fail(410, "gone", f"Job {job} no longer has {path} or its workspace.")
        serve = (m["facts"] or {}).get("serve")
        if m["config"]["state"] not in AWAY and self._is(m) in ("off", "starting"):
            if self._is(m) == "off":
                if not m["config"]["permissions"].get("start") or m["config"]["cloud"]["account"] not in self.accounts:
                    fail(410, "gone", f"{path} is on {machine}, which is switched off and which the pool may not start.")
                paused = (m["power"] or {}).get("paused", 0)
                if paused > self.clock():
                    return f"{machine} has {path} and could not be started: {m['power'].get('error', '')[:200]}. It is tried again"
                if not self._waiting():
                    self._start(m, f"for {path} of job {job}")
            return "starting"
        if (not serve or m["config"]["state"] in AWAY or
                m["incarnation"].split("/")[1] != row["grant_body"]["incarnation"].split("/")[1]):
            fail(410, "gone", f"{machine} is not serving outputs.")
        if path not in report.get("outputs", []):
            return None
        key = self._one("SELECT digest FROM tokens WHERE role='runner' AND name=?", machine)[0]
        return dict(job=job, attempt=n, path=path, machine=machine, url=serve.rstrip("/") + "/out/" + urllib.parse.quote(output),
                    ticket=wire.ticket(key, output, expires))

    def ticket(self, job, path):
        with self._tx():
            return self._ticket(self._row(job), output_path(path))

    def _dependencies(self, j):
        s = j.submission
        waiting = None
        if s.get("in"):
            prev = self._row(s["in"])
            if prev["state"] not in wire.FINAL:
                waiting = reason("workspace", "Waiting for its workspace.", prev["machine"], [prev["id"]])
            else:
                j.machine, j.workspace = prev["machine"], self._workspace(prev)
                if prev["submission"]["project"] != s["project"]:
                    fail(410, "gone", f"Job {prev['id']} is another project's.")
                if not j.workspace:
                    fail(410, "gone", f"A later job works in job {prev['id']}'s checkout by now. Run without --in; name what this job needs of it with --after.")
        # Claim *all* the named outputs now. Another predecessor may take longer than their retention.
        for dep in s.get("after", []):
            prev = self._row(dep["job"])
            if prev["state"] not in wire.FINAL:
                waiting = waiting or reason("input", "Waiting for the earlier job.", prev["machine"], [prev["id"]])
            elif prev["state"] != "finished" or prev["end"]["exit"] != 0:
                fail(410, "gone", f"Job {prev['id']} did not succeed.")
            if dep.get("path") is not None:
                ticket = self._ticket(prev, dep["path"])
                if not isinstance(ticket, dict):
                    text = (f"Keeping {dep['path']}." if not ticket else ticket + "." if ticket != "starting" else
                            f"Starting {prev['machine']}, which has {dep['path']}.")
                    waiting = waiting or reason("input", text, prev["machine"], [prev["id"]])
                    continue
                there = ticket["machine"] and self._machine(ticket["machine"])
                j.inputs.append(dict(machine=ticket["machine"], job=prev["id"], path=dep["path"], **({"from": there["facts"] or {}} if there else {}),
                                     gb=((prev["report"] or {}).get("outputs_gb") or {}).get(dep["path"])))
        return waiting

    def _holds(self):
        """A queued continuation and a requested copy both claim the workspace until it is safe to reuse."""
        pending = {}
        for r in self._run("SELECT DISTINCT j.id,j.attempt,a.machine " + _KEPT_FOR +
                           "AND NOT EXISTS(SELECT 1 FROM json_each(a.report,'$.outputs') WHERE value=k.path)", self.clock()):
            if ws := self._workspace(r):
                pending[r["machine"], ws] = None
        for (prev,) in self._run("SELECT DISTINCT json_extract(submission,'$.in') FROM jobs WHERE state='queued' AND json_extract(submission,'$.in') IS NOT NULL"):
            row = self._row(prev)
            if ws := self._workspace(row):
                # Reserved for a continuation, not any particular one. The planner
                # chooses among them by the same priority as other jobs.
                pending.setdefault((row["machine"], ws), "continuation")
        return pending

    def wait(self, machine, incarnation, token=None):
        with self._tx(False):
            self._runner(machine, token)
            m = self._machine(machine)
            generation = self._meta()["generation"]
            reply = dict(generation=generation, grants=[], stop=[], keep=[], reserved=[], login_ca=self.login_ca)
            if m["incarnation"] == incarnation and not m["waiting"]:
                for row in self._run(_CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", machine):
                    stale = row["generation"] < generation
                    # 'preparing' may already have begun. The runner fences unlaunched
                    # work on learning the generation; only withdraw unseen grants.
                    if row["cancelled"] or stale and row["phase"] == "granted":
                        reply["stop"].append([row["id"], row["attempt"]])
                    elif row["phase"] == "granted" and not self._waiting():
                        reply["grants"].append(row["grant_body"])
                # Said to be down, given to another machine since, and here it is after all.
                reply["stop"] += [[r["job"], r["attempt"]] for r in self._run(
                    "SELECT a.job, a.attempt FROM attempts a JOIN jobs j ON j.id=a.job WHERE a.machine=? AND "
                    "a.state IN ('granted','preparing','running') AND j.attempt>a.attempt", machine)]
                if leave := self._leave_word(m):
                    reply["leave"] = leave
                reply["keep"] = [dict(r) for r in self._run(
                    "SELECT DISTINCT j.id AS job,j.attempt,k.path " + _KEPT_FOR + "AND a.machine=? ORDER BY j.id,k.path", self.clock(), machine)]
                reserved = {ws for host, ws in self._holds() if host == machine}
                reserved.update(r["grant_body"]["workspace"] for r in self._run(
                    _CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", machine) if r["submission"].get("in"))
                reply["reserved"] = sorted(reserved)
            # A content version also survives process restarts and lost answers.
            return dict(reply, n=int(wire.digest(encode(reply))[:13], 16))

    def _block(self, row, j, d, m, held, now):
        host = d.machine
        if self._one("SELECT 1 FROM pending_admission WHERE machine=?", host):
            return reason("recover", "Waiting for a backup that includes this machine.", host)
        if host in j.refusals:
            return j.refusals[host]
        if not m or not reachable(m["heard"], now):
            return reason("unreachable", "No recent report.", host)
        cfg, facts, s = m["config"], m["facts"], row["submission"]
        needs = s["needs"]
        if self._is(m) != "on":
            return reason("off", "It is being switched off or on.", host)
        if cfg["state"] != "open" or not m["load"]["open"]:
            return reason("local-rule", m["load"].get("why") or "Machine not open.", host)
        if cfg["projects"] != "all" and s["project"] not in cfg["projects"]:
            return reason("project", "Project not allowed.", host)
        if (s.get("on") and s["on"] not in (host, cfg["kind"]) or
                needs.get("os") and needs["os"] != facts["os"] or needs["cores"] > facts["cores"]):
            return reason("none-fits", "Wrong kind, OS or processor count.", host)
        if j.workspace and (j.machine, j.workspace) != (host, d.workspace):
            return reason("workspace", "A continuation must use its own workspace.", j.machine)
        active = list(self._run(_CURRENT + "WHERE " + _ACTIVE + " AND a.machine=?", host))
        if d.workspace:
            reserved = (host, d.workspace) in held and (not j.workspace or not held[host, d.workspace])
            available = any(w["id"] == d.workspace and w["project"] == s["project"] and not w["busy"]
                            for w in m["workspaces"])
            if not available or reserved or any(self._assigned(r) == d.workspace for r in active):
                return reason("workspace", "Workspace not free.", host)
        if facts.get("line"):
            return None
        limits = [r["submission"]["needs"] for r in active]
        ids = [r["id"] for r in active]
        if active and (needs.get("alone") or any(n.get("alone") for n in limits)):
            return reason("alone", "Exclusive use.", host, ids)
        if len(active) >= ((facts.get("share") or {}).get("jobs") or math.inf):
            return reason("alone", "The pool's part of the machine has as many jobs as it may.", host, ids)
        kept = [needs["gb"] if d.reserve_gb is None else d.reserve_gb, *(
            n["gb"] if (g := _kept(r)) is None else g for r, n in zip(active, limits))]
        if sum(kept) > facts["gb"] - facts["reserve_gb"]:
            return reason("memory", "Memory reserved.", host, ids)
        if needs.get("gpu"):
            card = next((g for g in facts["gpus"] if g["index"] == d.gpu), None)
            there = [r for r in active if r["grant_body"]["gpu"] == d.gpu]
            if not card:
                return reason("gpu", "GPU unavailable.", host, ids)
            most = [n["gpu_gb"] for n in (needs, *(r["submission"]["needs"] for r in there))]
            kept = [m if g is None else g for m, g in zip(most, (d.reserve_gpu_gb, *(_kept(r, "gpu_gb") for r in there)))]
            part = 1 if j.full or not all(r["grant_body"].get("again") for r in there) else facts.get("gpu_room", 1)
            if most[0] > card["gb"] or sum(kept) + part * max(m - k for m, k in zip(most, kept)) > card["gb"] + 1e-6:
                return reason("gpu-memory", "GPU memory reserved.", host, ids)

    def _assigned(self, row):
        workspace = (row["report"] or {}).get("workspace")
        return workspace["id"] if workspace else (row["grant_body"] or {}).get("workspace")

    def _decision(self, d):
        said = dataclasses.asdict(d)
        if not d.machine:       # of one that waits, only where it could have gone: with all of it these were four fifths of the record
            said["alternatives"] = [{"machine": a["machine"]} for a in d.alternatives]
        self._run("INSERT INTO decisions VALUES(?,?,?)", self.clock(), d.job, encode(said))
        self.said[d.job] = self.clock()
        if d.machine:
            self.said.pop(d.job)

    def _hold(self, row, d):
        why, old = d.reason, row["reason"]
        if not old or why["kind"] != old["kind"] and not {why["kind"], old["kind"]} <= ROOM or self.clock() - self.said.get(d.job, 0) >= SAID_S and (
                any(why[k] != old[k] for k in ("kind", "machine", "holders"))):
            self._decision(d)
        self._run("UPDATE jobs SET reason=?,estimate=? WHERE id=? AND state='queued'",
                  encode(why), encode(dict(start=why.get("until"), end=d.finish)), d.job)

    def _places(self, held):
        for m in self._run("SELECT m.*, p.change FROM machines m LEFT JOIN pending_admission p ON p.machine=m.name"):
            cfg = m["config"]
            if cfg["state"] == "gone" and cfg.get("cloud"):
                continue
            facts, ready, away = self._outlook(m, self.clock())
            projects = ["*"] if cfg["projects"] == "all" else cfg["projects"]
            workspaces = [dict(w, busy=True) if held.get((m["name"], w["id"]), 0) is None else w
                          for w in m["workspaces"] or []]
            yield Machine(m["name"], facts, m["load"] or {}, projects, cfg["state"],
                          m["heard"], workspaces, cfg["kind"], awaiting_copy=bool(m["change"]),
                          reserved={ws for host, ws in held if host == m["name"]}, ready=ready, away=away,
                          goes=bool(cfg.get("cloud") and (cfg["permissions"].get("stop") or cfg["permissions"].get("delete"))))

    def tick(self):
        with self._tx():
            self._plan()

    def _plan(self):
        if waiting := self._waiting():
            why = reason("recover", "Waiting for full reports from " + ", ".join(waiting) + ".")
            for row in list(self._run("SELECT id,reason FROM jobs WHERE state='queued'")):
                self._hold(row, Decision(row["id"], reason=why))
            return
        self._reconciled()
        self.planned = None
        if not self._one("SELECT 1 FROM jobs WHERE state='queued'"):
            return
        now, jobs, queue = self.clock(), [], {}
        windows = self._windows(now)
        turns = dict(tuple(r) for r in self._run("SELECT f.job,f.turn FROM first_jobs f JOIN jobs j ON j.id=f.job WHERE j.ended IS NULL"))
        for r in list(self._run(_CURRENT + "WHERE " + _LIVE + " ORDER BY j.submitted,j.id")):
            s = r["submission"]
            j = Job(r["id"], s, r["submitted"], r["state"], s["project"] in windows, turns.get(r["id"]),
                    r["machine"], self._assigned(r), (r["grant_body"] or {}).get("gpu"),
                    (r["report"] or {}).get("began"), r["use"] or {}, head=r["head"],
                    stay=(r["reason"] or {}).get("machine") if r["head"] else None, reserve_gb=_kept(r), reserve_gpu_gb=_kept(r, "gpu_gb"),
                    full=bool(s.get("once") or s.get("in") or s["needs"].get("alone") or r["reruns"]),      # not to be started twice, or was
                    again=bool((r["grant_body"] or {}).get("again")))       # its supervisor knows of it only if its grant said so
            if r["state"] == "queued":
                if r["attempt"] and (why := self._failures(j, now)):
                    self._finish(j.id, "lost", why)
                    continue
                if r["missing"]:
                    self._finish(j.id, "lost", "Its source state was not in the copy; submit it again.")
                    continue
                try:
                    if why := self._dependencies(j):
                        self._hold(r, Decision(j.id, reason=why))
                        continue
                except wire.WireError as e:
                    self._finish(j.id, "lost", str(e) if r["attempt"] else f"Not started: {e}")
                    continue
                queue[j.id] = j
            jobs.append(j)
        if not queue:
            return
        held = self._holds()
        machines = list(self._places(held))
        self.planned = now, jobs, machines
        for rank, d in enumerate(self.planner(now, jobs, machines, self._history())):
            if d.job not in queue:
                continue
            j = queue.pop(d.job)
            if d.head and j.head is None:
                self._run("UPDATE jobs SET head=? WHERE id=?", now, j.id)
            row = self._row(j.id)
            if row["state"] != "queued":
                continue
            self._run("UPDATE jobs SET priority=? WHERE id=?", rank, j.id)
            why = d.reason
            if why and why["kind"] in ("none-fits", "project"):
                d.reason = why = self._to_come(row["submission"], now) or why
            if d.machine is not None:
                m = self._one("SELECT * FROM machines WHERE name=?", d.machine)
                why = self._block(row, j, d, m, held, now)
            if why:
                self._hold(row, d if d.reason else Decision(j.id, reason=why))
            elif d.machine:
                self._decision(d)
                inputs = [self._ticket(self._row(i["job"]), i["path"]) for i in j.inputs]
                grant = dict(job=j.id, attempt=row["attempt"] + 1, generation=self._meta()["generation"],
                             incarnation=m["incarnation"], submission=row["submission"], inputs=inputs,
                             workspace=d.workspace, gpu=d.gpu, reserve_gb=d.reserve_gb, reserve_gpu_gb=d.reserve_gpu_gb, again=not j.full, elsewhere=bool(d.alternatives) and not j.full, submitted=row["submitted"], granted=now)
                if known := self._one("SELECT pool_toml FROM projects WHERE project=?", row["submission"]["project"]):
                    grant["pool_toml"] = known["pool_toml"]
                if self.cache:
                    project = row["submission"]["project"]
                    grant["cache"] = dict(url=f"{self.cache}/{project}", token=leave(self._cache_key(), project, int(now) + CACHE_S))
                if s_in := row["submission"].get("in"):
                    canonical = self._row(s_in)["id"]
                    if canonical != s_in:
                        # Import can then use the workspace even without this generation's aliases.
                        grant["submission"] = row["submission"] | {"in": canonical, "asked_in": s_in}
                grant["signature"] = self._signature(d.machine, grant)
                self._record_grant(d.machine, grant)

    def _size(self, job, n):
        try:
            return (self.logs / f"{job}-{n}").stat().st_size
        except FileNotFoundError:
            return 0

    def append(self, machine, job, n, at, data, token=None):
        with self._tx():
            self._runner(machine, token)
            attempt = self._attempt(machine, job, n)
            if not attempt:
                fail(404, "not-known", "Attempt not known; send a full report.")
            size = self._size(job, n)
            if at > size:
                fail(409, "gap", "A piece of the log is missing.", at=size)
            data = data[size - at:]
            self.tell = (self.logged,)
            if data:
                with open(self.logs / f"{job}-{n}", "ab") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                if not size:
                    wire.sync_dir(self.logs)
            return {"at": size + len(data)}

    def log(self, job, start):
        """(the job, bytes of its log, the place after them, how long the log is or will be). What earlier attempts printed before
        their machine went down comes first. A place in the log stays what it is: where bytes are missing, as in a restored record
        until their machine has sent them again, a line says so and the reader goes on after them."""
        with self._tx(False):
            row = self._row(job)
            view = self._job(job)
            parts = []          # (its length, its bytes from a place on)
            for n, size, why in row["before"] or []:
                if n < row["attempt"]:
                    text = f"\n[devcloud: {why}; the job runs again]\n".encode()
                    parts += [(size, partial(self._piece, view["id"], n)), (len(text), lambda at, most, text=text: text[at:at + most])]
            if row["attempt"]:
                parts.append((self._size(view["id"], row["attempt"]), partial(self._piece, view["id"], row["attempt"])))
            data, at, total = b"", start, 0
            for size, read in parts:
                while total <= at < total + size and len(data) < LOG_PIECE:
                    piece = read(at - total, min(LOG_PIECE - len(data), total + size - at))
                    if not piece:
                        data += f"\n[devcloud: {total + size - at} bytes of the log are not here]\n".encode()
                        at = total + size
                    data += piece
                    at += len(piece)
                total += size
            if view["state"] in wire.FINAL and view["end"] and parts:       # its runner may still be sending the last of it
                total += max(0, view["end"].get("log_bytes", 0) - parts[-1][0])
            return view, data, at, total

    def _piece(self, job, n, at, most):
        try:
            with open(self.logs / f"{job}-{n}", "rb") as f:
                f.seek(at)
                return f.read(most)
        except FileNotFoundError:
            return b""
