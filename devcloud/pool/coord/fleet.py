"""Machines that come and go: what the record knows of their power, and every change to it. The other half of the store.

A change is committed before the cloud hears of it, and a machine has at most one open. Whoever carries it out (clouds.py) works
outside these transactions and tells what the cloud said. Two things follow. What isn't known stays open and is asked for again
under the same name, so nothing is made twice. And a machine that is asked to go gets no grant from that commit on, so nothing
with work is switched off.

A machine's disk may hold what nobody else has: an end not told, an output still in its days. So it is deleted only on its runner's
word (`consent`), which holds until the machine is on again; one that went down without it is started to give it."""

import contextlib
import functools
import hmac
import json
import math
import re
import secrets

from .. import wire
from .grow import Option, grow
from .plan import eligible
from .plan_api import Machine

SCHEMA = """
CREATE TABLE IF NOT EXISTS kinds(name TEXT PRIMARY KEY, spec JSON, fails INTEGER DEFAULT 0, paused REAL DEFAULT 0, error TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS changes(
 id INTEGER PRIMARY KEY, machine TEXT, what TEXT, made REAL, why TEXT, by TEXT, state TEXT DEFAULT 'open', step JSON,
 next REAL, ended REAL, error TEXT DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS one_open_change ON changes(machine) WHERE state='open';
CREATE TABLE IF NOT EXISTS power_spans(machine TEXT, since REAL, until REAL, "is" TEXT, price JSON);
CREATE TABLE IF NOT EXISTS unpaid(cloud TEXT PRIMARY KEY, at REAL);
CREATE TABLE IF NOT EXISTS due_accounts(account TEXT PRIMARY KEY, copied REAL);
CREATE TABLE IF NOT EXISTS kept(job INTEGER, attempt INTEGER, path TEXT, until REAL, bytes INTEGER, mode TEXT, tar INTEGER,
 PRIMARY KEY(job, attempt, path));
"""
COLUMNS = (("machines", "power", "JSON"), ("jobs", "reruns", "INTEGER DEFAULT 0"), ("jobs", "before", "JSON"),
           ("use_history", "asked_cores", "REAL"), ("use_history", "asked_gb", "REAL"), ("use_history", "exit", "INTEGER"),
           ("use_history", "asked_gpu_gb", "REAL"), ("jobs", "head", "REAL"))

ZIPPED = 2              # beside the 1 of a directory in the `tar` of an output kept here: its bytes are compressed
POOL, KIND, CHANGE = "devcloud-pool", "devcloud-kind", "devcloud-change"
UP_S = {"create": 240, "start": 90}     # until a kind or a machine has shown its own
OVERDUE_S = 900         # never up after this, or three times the usual
AGAIN_S = 15            # between two looks that confirm each other
QUIET_S = 600           # silent this long though its cloud says it is up: looked at seldom from then on. One taken back is still "stopping" at first
ANSWER_S = 600          # for a runner to say whether it can go
IDLE_S, DELETE_S = 900, 86400
RERUNS = 3
UNPAID_S = 6 * 3600     # how long after a cloud's last such refusal nothing there is let go, nor tried
ASK_AGAIN_S = 3600      # and how long no start of its bill is asked for on a job's behalf
LATE_LIST_S = 300       # how far a cloud's list may be behind its deletions
HOUR_END_S = 300        # of a started hour that is paid: when an idle machine goes
NEVER = 1e18


class Fleet:
    """Mixed into Store: `_tx`, `_run`, `_one`, `_plan` and the job's side are there."""

    accounts = frozenset()      # those whose secrets are here
    providers = {}              # account -> whose cloud it is, and which bill's there
    rates = {}                  # kind -> {place: what an hour of it costs there}, of those whose price is known
    planned = None              # the planner's last question: (now, jobs, machines)

    # --- small things ---------------------------------------------------------

    @functools.cached_property
    def pool(self):
        """What this pool's machines are labelled with: the same after a restore, and another for another pool."""
        return "p" + wire.digest(self._meta()["signing_key"])[:12]

    def _derived_token(self, name):
        """A machine's token comes from its name, so that a record restored without the machine knows it again."""
        return hmac.digest(self._meta()["signing_key"].encode(), f"runner {name}".encode(), "sha256").hex()

    def _next_id(self):
        n = self._meta()["next_id"]
        self._run("UPDATE meta SET next_id=next_id+1")
        return n

    def _change(self, machine):
        return self._one("SELECT * FROM changes WHERE machine=? AND state='open'", machine)

    def _begin(self, machine, what, why, by=None, step=None, at=None, change=None):
        now, change = self.clock(), change or self._next_id()
        self._run("INSERT INTO changes(id,machine,what,made,why,by,step,next) VALUES(?,?,?,?,?,?,?,?)",
                  change, machine, what, now, why, by, encode(step or {}), now if at is None else at)
        return change

    def _step(self, change, next=None, error="", **fields):
        self._run("UPDATE changes SET step=?,next=?,error=? WHERE id=?", encode({**change["step"], **fields}),
                  self.clock() if next is None else next, error, change["id"])

    def _over(self, change, state="done", error=""):
        self._run("UPDATE changes SET state=?,ended=?,error=? WHERE id=?", state, self.clock(), error, change["id"])

    def _power(self, m, to=None, price=None, **fields):
        """Sets what is known of a machine's power, and its bill's next line where the price changes."""
        now, old = self.clock(), m["power"] or {}
        new = {"is": "on", "since": now, **old, **fields}
        if to == "on":          # it may have work from here on: what its runner agreed to is over
            new.update(consent=None, agreed=False)
        if to and to != old.get("is"):
            new.update({"is": to, "since": now})
        if price:
            new["price"] = price
        self._run("UPDATE machines SET power=? WHERE name=?", encode(new), m["name"])
        line = self._one("SELECT rowid,* FROM power_spans WHERE machine=? AND until IS NULL", m["name"])
        billed = {"off": "off", "deleting": line and line["is"], "gone": None}.get(new["is"], "on" if new.get("found") else None)
        if (line and (line["is"], line["price"])) != (billed and (billed, new.get("price"))):
            if line:
                self._run("UPDATE power_spans SET until=? WHERE rowid=?", now, line["rowid"])
            if billed:
                self._run("INSERT INTO power_spans VALUES(?,?,NULL,?,?)", m["name"], new["found"] if billed == "on" and not line and new.get(
                    "found") else now, billed, encode(new.get("price")))
        return new

    def _is(self, m):
        return (m["power"] or {}).get("is", "on")

    # --- the profile ------------------------------------------------------------

    def profile(self, kinds):
        """The kinds of machines there are to be had. One that is no longer named keeps what it has until that is idle."""
        for k in kinds:
            if not re.fullmatch("[a-z][a-z0-9-]{0,29}", k["name"]):
                raise ValueError(f"a kind's name is short, of a-z, 0-9 and -: {k['name']!r}")
            for figure in ("cores", "gb"):
                if type(k[figure]) not in (int, float) or not k[figure] > 0:
                    raise ValueError(f"kind {k['name']}: expected {figure}")
            if k.get("spot", False) not in (True, False, "only"):
                raise ValueError(f"kind {k['name']}: spot is true, false or \"only\"")
            if not k["places"] or not k["type"] or k["projects"] != "all" and not isinstance(k["projects"], list):
                raise ValueError(f"kind {k['name']}: expected places, a type and projects")
        with self._tx():
            old = {r["name"]: r for r in self._run("SELECT * FROM kinds")}
            self._run("DELETE FROM kinds")
            for k in kinds:
                same = old.get(k["name"])
                self._run("INSERT INTO kinds(name,spec,fails,paused,error) VALUES(?,?,?,?,?)", k["name"], encode(k),
                          *((same["fails"], same["paused"], same["error"]) if same and same["spec"] == k else (0, 0, "")))
            self._plan()

    def _failed(self, table, name, error):
        """After the n-th failure in a row nothing is tried for 2^n minutes, an hour at most. A machine whose zone is full is
        asked for every minute for half an hour, and every ten from then on: room there comes and is taken within minutes."""
        now = self.clock()
        if table == "kinds":
            if row := self._one("SELECT * FROM kinds WHERE name=?", name):
                self._run("UPDATE kinds SET fails=fails+1,paused=?,error=? WHERE name=?",
                          now + 60 * min(60, 2 ** (row["fails"] + 1)), error, name)
        else:
            m = self._machine(name)
            fails = (m["power"] or {}).get("fails", 0) + 1
            minutes = (1 if fails <= 30 else 10) if error.startswith("unavailable:") else min(60, 2 ** fails)
            self._power(m, fails=fails, paused=now + 60 * minutes, error=error)

    def _up_time(self, what, m=None, kind=None):
        """What it took before from the commit to the first report."""
        name = m["config"].get("kind") if m else kind
        took = [r["ended"] - r["made"] for r in self._run(
            "SELECT c.* FROM changes c JOIN machines m ON m.name=c.machine WHERE c.what=? AND c.state='done' AND "
            "(c.machine=? OR json_extract(m.config,'$.kind')=?) ORDER BY c.id DESC LIMIT 5", what, m and m["name"], name)]
        return sorted(took)[len(took) // 2] if took else UP_S[what]

    def _kind_facts(self, spec):
        """As a machine of the kind last reported them; until then as the profile has them."""
        row = self._one("SELECT facts FROM machines WHERE json_extract(config,'$.kind')=? AND "
                        "json_extract(config,'$.cloud.type')=? AND facts IS NOT NULL ORDER BY heard DESC", spec["name"], spec["type"])
        cards = [dict(index=i, gb=g["gb"], name=g.get("name", "")) for i, g in enumerate(spec.get("gpus") or [])]
        if row and row["facts"]:        # a card that one machine failed to find is no lack of the kind
            return dict(row["facts"], gpus=row["facts"]["gpus"] or cards)
        return dict(os="linux", arch=spec.get("arch", "x86_64"), cores=spec["cores"], gb=spec["gb"], disk_gb=spec.get("disk_gb") or 100,
                    reserve_gb=max(2, spec["gb"] / 16), reserves=True, gpu_reserves=True, gpu_room=wire.CARD_ROOM,
                    gpus=cards)

    # --- as the planner sees them -----------------------------------------------

    def _outlook(self, m, now):
        """(facts, ready, away) for the planner: nothing special of a machine that is on."""
        power, what = m["power"] or {}, self._is(m)
        facts = m["facts"] or {}
        if what == "starting":
            change = self._change(m["name"])
            if not facts and (kind := self._one("SELECT spec FROM kinds WHERE name=?", m["config"].get("kind"))):
                facts = self._kind_facts(kind["spec"])
            if change and facts and change["what"] in UP_S:
                return facts, max(change["made"] + self._up_time(change["what"], m), now + 30), None
            return facts, None, ("it is starting up", False)
        if what == "off":
            may = m["config"]["permissions"].get("start")
            text = " and starts when work needs it" if may else ""
            error = may and power.get("fails") and power.get("error") or ""
            if error.startswith("unpaid:") or may and self._unpaid(m):
                text = ", and can't be started until its cloud account is paid again, which may take days"
            elif error:
                text = f", and could not be started: {error[:120]}. The pool keeps trying"
            return facts, None, ("it is switched off" + text, bool(may))
        if what in ("leaving", "stopping", "deleting", "gone"):
            return facts, None, ("it is being switched off", what == "leaving")
        return facts, None, None

    def _kind_places(self):
        """One made-up machine for each kind, for the question whether anything could ever take a job."""
        for r in self._run("SELECT * FROM kinds"):
            k = r["spec"]
            yield Machine(k["name"], self._kind_facts(k), {}, ["*"] if k["projects"] == "all" else k["projects"], kind=k["name"])

    def _to_come(self, submission, now):
        """Why a job waits that no machine there is can take, but one of a kind could."""
        could = {m.name for m in eligible(submission, None, self._kind_places())[0]}
        kinds = [r for r in self._run("SELECT * FROM kinds ORDER BY paused") if r["name"] in could]
        if not kinds:
            return None
        kinds = [r for r in kinds if not self._refuses(self._bill(r["spec"]["account"]), now)]
        if not kinds:
            return dict(kind="starting", machine=None, holders=[], until=None, text="no machine is there that can take it, and none can be made "
                        "until its cloud account is paid again, which may take days")
        if kinds[0]["paused"] > now:
            return dict(kind="starting", machine=None, holders=[], until=kinds[0]["paused"],
                        text=f"no machine can take it, and no {kinds[0]['name']} was to be had: {kinds[0]['error'][:200]}. Tried again")
        return dict(kind="starting", machine=None, holders=[], until=None, text=f"no machine is there that can take it; one of kind {kinds[0]['name']} is about to be made")

    def _options(self, now):
        found = []
        for r in self._run("SELECT * FROM kinds WHERE paused<=?", now):
            k = r["spec"]
            there = self._one("SELECT count(*) FROM machines WHERE json_extract(config,'$.kind')=? AND "
                              "json_extract(config,'$.cloud') IS NOT NULL AND json_extract(power,'$.is')!='gone'", k["name"])[0]
            if k["account"] in self.accounts and there < (k.get("most") or NEVER) and not self._refuses(self._bill(k["account"]), now):
                facts = self._kind_facts(k)
                place = Machine(k["name"], facts, {}, ["*"] if k["projects"] == "all" else k["projects"], kind=k["name"], goes=True,
                                ready=now + self._up_time("create", kind=k["name"]))
                price = k.get("price") or min(self.rates.get(k["name"], {}).values(), default=facts["cores"] * .01)
                found.append(Option("create", k["name"], place, price * (k.get("slow") or 1), (k.get("most") or 1 << 30) - there, k.get("make_after") or 0))
        for m in self._run("SELECT * FROM machines WHERE json_extract(power,'$.is') IN ('off','leaving')"):
            cfg, power = m["config"], m["power"]
            change = self._change(m["name"])
            stays = power["is"] == "leaving" and change and not change["step"].get("sent") and not change["step"].get("unheard")
            starts = power["is"] == "off" and not change and cfg["permissions"].get("start") and (
                power.get("paused", 0) <= now) and cfg["cloud"]["account"] in self.accounts and not self._refuses(self._cloud(m), now)
            if cfg["state"] == "open" and m["facts"] and (stays or starts):
                place = Machine(m["name"], m["facts"], {}, ["*"] if cfg["projects"] == "all" else cfg["projects"], "open", m["heard"],
                                m["workspaces"] or [], cfg.get("kind"), ready=now + (5 if stays else self._up_time("start", m)))
                found.append(Option("start", m["name"], place, 0 if stays else (power.get("price") or {}).get("on") or 0))
        return found

    # --- growing ----------------------------------------------------------------

    def shape(self):
        """Starts what waiting work needs, lets go what stands idle. Called by one thread; the plan is made outside the lock."""
        with self._tx(False):
            if self._waiting():
                return
            seen, history = self.planned, self._history()
            options = self._options(self.clock()) if seen else []
            # One that stands without a job doesn't count: what waits needs another kind, and that one may be waiting to hand over its output.
            aside = not any(self._is(m) == "starting" or self._is(m) == "on" and self._one(
                self.CURRENT + "WHERE " + self.ACTIVE + " AND a.machine=?", m["name"])
                for m in self._run("SELECT * FROM machines WHERE json_extract(power,'$.background')"))
        found = grow(*seen, history, options, self.planner) if options else []
        background = not found and aside and bool(options)
        for option, jobs in found or (grow(*seen, history, options, self.planner, True) if background else ()):
            why = "for job" + "s" * (len(jobs) > 1) + " " + ", ".join(map(str, sorted(jobs)))
            with self._tx():
                # Made outside the lock: the jobs may be gone since, or the machine, or the leave to make one.
                if self._waiting():
                    return
                if not any(self._row(j)["state"] == "queued" for j in jobs) or (option.what, option.name) not in {
                        (o.what, o.name) for o in self._options(self.clock())}:
                    continue
                if option.what == "create":
                    self._create(option.name, why, background=background)
                else:
                    self._start(self._machine(option.name), why, background=background)
                self._plan()
        with self._tx():
            self._let_go()

    def _create(self, kind, why, by=None, background=False):
        spec = (self._one("SELECT * FROM kinds WHERE name=?", kind) or fail(404, "not-known", f"There is no kind {kind}."))["spec"]
        change = self._next_id()
        name = f"dcp-{kind}-{change}"
        # The cheapest place first, those without a known price last; among equals the profile's order.
        rates = self.rates.get(kind, {})
        places = sorted(spec["places"], key=lambda place: rates.get(place, math.inf))
        offers = [[place, spot] for spot in {"only": [True], True: [True, False]}.get(spec.get("spot"), [False]) for place in places]
        cloud = dict(account=spec["account"], place=offers[0][0], spot=offers[0][1], name=name, kind=kind, type=spec["type"])
        self._enter(name, spec, cloud)
        self._power(self._machine(name), "starting", background=background)
        self._begin(name, "create", why, by, dict(offers=offers, at=0), change=change)
        return name

    def _enter(self, name, spec, cloud, state="open"):
        cfg = dict(name=name, state=state, projects=spec["projects"], permissions=dict(start=True, stop=True, delete=True),
                   ssh=None, owner=None, kind=spec["name"], cloud=cloud)
        self._run("INSERT INTO machines(name,config) VALUES(?,?)", name, encode(cfg))
        self._run("INSERT OR REPLACE INTO tokens VALUES('runner',?,?)", name, wire.digest(self._derived_token(name)))

    def _start(self, m, why, by=None, background=False):
        """A stopped machine is started; one that was only asked to go is told that it stays."""
        change = self._change(m["name"])
        if self._is(m) == "leaving" and change and not change["step"].get("sent"):
            self._over(change, "dropped", why)
            self._power(m, "on", idle=None, background=background)
        elif self._is(m) == "off" and not change:
            self._begin(m["name"], "start", why, by)
            self._power(m, "starting", found=None, background=background)

    def _config(self, m, **cloud):
        cfg = m["config"]
        cfg["cloud"] = cfg["cloud"] | cloud
        self._run("UPDATE machines SET config=? WHERE name=?", encode(cfg), m["name"])

    # --- what the cloud said ------------------------------------------------------

    def due(self, account):
        """The open changes of an account whose turn has come: [(change, the machine's row)]."""
        with self._tx(False):
            if self._waiting():
                return []
            return [(dict(c), dict(self._machine(c["machine"]))) for c in list(self._run(
                "SELECT c.* FROM changes c JOIN machines m ON m.name=c.machine WHERE c.state='open' AND c.next<=? AND "
                "json_extract(m.config,'$.cloud.account')=? ORDER BY c.id", self.clock(), account))]

    def sending(self, change, place, there=None):
        """Committed before a request that can't be taken back; `there`: how the cloud has just shown the machine. False: it isn't
        wanted any more, or is not the request it was."""
        with self._tx():
            now = self._one("SELECT * FROM changes WHERE id=? AND state='open'", change["id"])
            if not now or self._waiting():
                return False
            m, step = self._machine(now["machine"]), now["step"]
            if m["config"]["cloud"]["place"] != place:
                return False
            if now["what"] in ("stop", "delete") and not step.get("sent"):
                why, back = None, step.get("was")
                if not now["by"] and self._unpaid(m):
                    if step.get("unheard"):
                        self._step(now, self.clock() + ANSWER_S, now["error"])
                        return False
                    why = "nobody pays its cloud: it would not come back"
                if why:
                    pass
                elif not m["config"]["permissions"].get(now["what"]):
                    why = f"the pool may not {now['what']} it any more"
                elif back == "off" and there and there != "off":
                    why, back = "somebody started it", "on"
                elif back == "off" and not step.get("force"):
                    why = self._disk_holds(m)
                elif back == "on" and (step.get("unheard") and m["heard"] and m["heard"] > now["made"]):
                    why = "it reported after all"
                elif back == "on" and not step.get("unheard"):
                    why = self._needed(m, self._holds(), self.clock())           # since the runner's yes
                if why:
                    self._over(now, "dropped", why)
                    self._power(m, back, idle=None, **(dict(found=self.clock()) if back == "on" and step.get("was") == "off" else {}))
                    self._plan()
                    return False
            if not now["step"].get("sent"):
                self._step(now, now["next"], now["error"], sent=self.clock())
                if now["what"] in ("stop", "delete"):
                    self._power(m, "stopping" if now["what"] == "stop" else "deleting", agreed=now["what"] == "delete")
            return True

    def answered(self, change, seen=None, price=None, refused=None, unclear=None):
        """What became of a change's request."""
        with self._tx():
            c = self._one("SELECT * FROM changes WHERE id=? AND state='open'", change["id"])
            if not c:
                return
            m, now, step = self._machine(c["machine"]), self.clock(), c["step"]
            if refused and refused.startswith("unpaid:"):
                self._run("INSERT INTO unpaid VALUES(?,?) ON CONFLICT(cloud) DO UPDATE SET at=max(at,excluded.at)", self._cloud(m), now)
            elif not refused and not unclear and c["what"] in ("create", "start"):
                self._paid(self._cloud(m), now)
            if unclear:
                tries = step.get("tries", 0) + 1
                self._step(c, now + min(60, 5 * 2 ** min(tries, 5)), unclear, tries=tries)
            elif refused and c["what"] == "create":
                self._next_offer(c, m, refused)
            elif refused:
                self._over(c, "failed", refused)
                # A start that failed leaves it off. A stop or a deletion the cloud refuses is tried again after the pause.
                self._power(m, "off" if c["what"] == "start" or step.get("was") == "off" else "on", idle=None)
                self._failed("machines", m["name"], refused)
            else:
                self._step(c, NEVER, tries=0, asked=now)       # from here on `look` follows it
                if c["what"] in ("create", "start"):
                    if seen:
                        self._config(m, place=seen["place"], spot=seen["spot"])
                        m = self._machine(m["name"])
                    self._power(m, price=price, found=(m["power"] or {}).get("found") or now,
                                made=(m["power"] or {}).get("made") or (seen or {}).get("made") or now)
            self._plan()

    def _next_offer(self, c, m, error):
        step, at = c["step"], c["step"]["at"] + 1
        if at < len(step["offers"]):
            place, spot = step["offers"][at]
            self._config(m, place=place, spot=spot)
            self._power(self._machine(m["name"]), found=None)
            return self._step(c, error=error, at=at, tries=0, asked=None)
        self._over(c, "failed", error)
        self._leave_record(m)
        self._failed("kinds", m["config"]["kind"], error)

    def _leave_record(self, m):
        cfg = dict(m["config"], state="gone")
        self._run("UPDATE machines SET config=?,waiting=0,workspaces='[]' WHERE name=?", encode(cfg), m["name"])
        self._power(self._machine(m["name"]), "gone")

    def look(self, account):
        """The machines of an account that the cloud should be asked about now: [(name, its name there, place)]."""
        with self._tx(False):
            now, found = self.clock(), []
            for m in self._run("SELECT * FROM machines WHERE json_extract(config,'$.cloud.account')=?", account):
                power, what = m["power"] or {}, self._is(m)
                heard = m["heard"] is not None and now - m["heard"] < wire.UNHEARD_S
                change = self._change(m["name"])
                if what == "gone" or what == "on" and heard and m["config"]["cloud"].get("type") and power.get("made") or what == "starting" and not (
                        power.get("found") or m["waiting"]):
                    continue
                if m["waiting"] and self._one("SELECT 1 FROM due_accounts WHERE account=?", account):
                    continue            # the list comes first: it may be in another place than the copy says
                every = AGAIN_S if change or m["waiting"] or what == "on" and not (
                    power.get("quiet") and (m["heard"] is None or now - m["heard"] >= QUIET_S)) else 300
                if now - power.get("looked", 0) >= every - 1:
                    found.append((m["name"], m["config"]["cloud"]["name"], m["config"]["cloud"]["place"]))
            return found

    def seen(self, name, seen, place=None):
        """The cloud's word about one machine: a Seen as a dict, or None for none there."""
        with self._tx():
            m = self._machine(name)
            if place in (None, m["config"]["cloud"]["place"]):
                self._seen(m, seen)
                self._plan()

    def _seen(self, m, seen):
        now, power, what = self.clock(), m["power"] or {}, self._is(m)
        heard = m["heard"] is not None and now - m["heard"] < wire.UNHEARD_S
        down = seen is None or seen["power"] == "off"
        c = self._change(m["name"])
        # Twice the same word, a while apart, before anything unexpected is believed.
        word = "gone" if seen is None else seen["power"]
        since = power.get("said_since", now) if word == power.get("said") else now
        sure = now - since >= AGAIN_S - 1
        self._power(m, looked=now, said=word, said_since=since, made=(seen or power).get("made"),
                    quiet=not down and what == "on" and (m["heard"] is None or now - m["heard"] >= QUIET_S))
        m = self._machine(m["name"])
        if seen and (seen["type"], seen["spot"]) != (m["config"]["cloud"].get("type"), m["config"]["cloud"].get("spot")):
            self._config(m, type=seen["type"], spot=seen["spot"])
            m = self._machine(m["name"])
        if m["waiting"]:        # recovery: only a report, or the cloud's word that it is down, says what it did since the copy
            if down and sure:
                self._down_since_the_copy(m, seen)
            return
        if what in ("stopping", "deleting"):
            if down and sure and (seen is None or what == "stopping"):
                self._confirmed_down(m, "gone" if seen is None else "off")
                if c:
                    self._over(c)
            elif not down and c and now - c["step"].get("asked", 0) > 60 or what == "deleting" and down and seen and c:
                self._step(c)                       # asked again; a repeated request does no harm
        elif what == "starting" and c and power.get("found"):
            self._coming(m, c, seen, sure)
        elif what in ("on", "leaving") and down and sure and not heard:
            if c:
                self._over(c, "dropped", "it went down by itself")
            self._confirmed_down(m, "gone" if seen is None else "off")
        elif what == "off":
            if seen is None and sure:
                self._confirmed_down(m, "gone")
            elif word == "on" and sure and not c:
                self._power(m, "on", found=now, idle=None)       # somebody else started it

    def _over_again(self, m):
        """A machine that was said to be gone is there. If it had agreed to go it got nothing since; else it may have work."""
        if (m["power"] or {}).get("agreed"):
            self._power(m, "deleting", said=None)
            self._begin(m["name"], "delete", "it is still there", step=dict(yes=True, was="on", sent=self.clock()))
        else:
            self._run("UPDATE machines SET config=? WHERE name=?", encode(dict(m["config"], state="open")), m["name"])
            self._power(self._machine(m["name"]), "on", said=None, idle=None, found=self.clock())

    def _coming(self, m, c, seen, sure):
        """A machine the cloud has shown, that has not reported yet."""
        now, late = self.clock(), max(OVERDUE_S, 3 * self._up_time(c["what"], m))
        if c["what"] == "create" and seen is None:
            if sure:            # not a refusal: the same request again, which answers either the machine or why there is none
                self._power(m, found=None, said=None)
                self._step(c, error="it was gone again before it had come up")
        elif c["what"] == "create" and (seen["power"] == "off" and sure or now - c["made"] > late):
            self._over(c, "failed", "it was taken away before it had come up" if seen["power"] == "off" else c["error"] or "it never reported")
            self._failed("kinds", m["config"]["kind"], self._one("SELECT error FROM changes WHERE id=?", c["id"])[0])
            self._power(m, "leaving")          # nothing was ever granted there, and nothing is now
            self._begin(m["name"], "delete", "it never came up", step=dict(yes=True, was="on", unheard=True))
        elif c["what"] == "start" and seen is None:
            if sure:
                self._over(c, "failed", "it is not there any more")
                self._confirmed_down(m, "gone")
        elif c["what"] == "start" and (seen["power"] == "off" and now - c["step"].get("asked", 0) > 60 or now - c["made"] > late):
            if now - c["made"] <= late:
                return self._step(c)                # the start had no effect, or it was taken away again
            self._over(c, "failed", "it was started and never reported")
            goes = seen["power"] != "off" and m["config"]["permissions"].get("stop") and self._made_here(m)
            self._power(m, "off" if seen["power"] == "off" else "leaving" if goes else "on", idle=None)
            self._failed("machines", m["name"], "it was started and never reported")
            if goes:
                self._begin(m["name"], "stop", "it never came up", step=dict(yes=True, was="on", unheard=True))

    def _made_here(self, m):
        return m["config"]["cloud"]["name"].startswith("dcp-")

    def _confirmed_down(self, m, to):
        """The cloud's word that the machine is off or gone: what ran there runs no more."""
        if c := self._change(m["name"]):
            self._over(c, "dropped", "it went down")
        for row in list(self._run(self.CURRENT + "WHERE " + self.ACTIVE + " AND a.machine=?", m["name"])) if not m["waiting"] else ():
            self._again(row, f"{m['name']} went down")
        self._run("DELETE FROM pending_admission WHERE machine=?", m["name"])
        if to == "gone":
            self._leave_record(m)
        else:
            power = m["power"] or {}        # its unused day begins now, unless it was idle or up only to hand over
            busy = self._is(m) in ("on", "leaving") and not power.get("idle") and not power.get("handing")
            self._power(m, to, idle=None, **(dict(worked=self.clock()) if busy or "worked" not in power else {}))

    def _down_since_the_copy(self, m, seen):
        """In recovery: one that is off or gone can't report. One that was off in the copy, and was not started since, has nothing to."""
        power, c = m["power"] or {}, self._change(m["name"])
        quiet_since = power.get("copied", 0) if self._is(m) == "off" else c["made"] if c and c["what"] == "start" else 0
        self._unwait(m, missing=not (seen and seen["started"] and seen["started"] < quiet_since))
        if c and c["what"] == "create" and not seen:
            return              # asked for again under its name, once recovery is over
        if self._is(m) != "off" or not seen:
            self._confirmed_down(m, "off" if seen else "gone")

    def _unwait(self, m, missing=True):
        """Recovery waits for no report of it any more. What it did since the copy, if anything, is then not known."""
        self._run("UPDATE machines SET waiting=0 WHERE name=?", m["name"])
        if missing:
            self._run("INSERT OR IGNORE INTO missing_reports VALUES(?)", m["name"])

    def _again(self, row, why):
        """The machine went down under a job: it runs again elsewhere, unless it was to run once or lived in a workspace there."""
        self._run("UPDATE attempts SET state='lost' WHERE job=? AND attempt=? AND state!='ended'", row["id"], row["attempt"])
        s, before = row["submission"], row["before"] or []
        again = bool(before) and before[-1][0] == row["attempt"]        # said of this attempt already, and it had come back since
        if row["cancelled"]:
            self._finish(row["id"], "cancelled", why + ".")
        elif s.get("once") or s.get("in") or row["reruns"] >= RERUNS and not again:
            self._finish(row["id"], "lost", why + (" for the fourth time" if row["reruns"] >= RERUNS else "") + ".")
        else:
            # What it printed so far stays the beginning of its log, whose bytes a reader counts.
            if not again:
                before = [*before, [row["attempt"], None, why]]             # how much that is, is settled by the next grant
            self._run("UPDATE jobs SET state='queued',reruns=reruns+?,reason=NULL,estimate=NULL,head=NULL,before=? WHERE id=?", int(not again), encode(before), row["id"])

    # --- the listing: machines the record doesn't know -------------------------------

    def listed(self, account, machines):
        """All of an account's machines with this pool's label. One the record lacks was made after the copy it comes from."""
        with self._tx():
            for seen in machines:
                if seen["labels"].get(POOL) != self.pool or seen["labels"].get("devcloud-role") != "worker":
                    continue
                m = self._one("SELECT * FROM machines WHERE name=?", seen["name"])
                if not m:
                    self._adopt(account, seen)
                elif self._is(m) != "gone":
                    self._found_elsewhere(m, seen)
                elif self.clock() - m["power"]["since"] > LATE_LIST_S and not self._change(m["name"]):
                    self._config(m, place=seen["place"], spot=seen["spot"])
                    self._over_again(self._machine(m["name"]))
            if self._one("SELECT 1 FROM due_accounts WHERE account=?", account):
                self._run("DELETE FROM due_accounts WHERE account=?", account)     # those the copy knew are asked for by name, twice
            self._plan()

    def _found_elsewhere(self, m, seen):
        """A create that went on to another place after the copy was made. Its machine may have reported before this list came."""
        c, at = self._change(m["name"]), [seen["place"], seen["spot"]]
        if (m["waiting"] or self._one("SELECT 1 FROM due_accounts WHERE account=?", m["config"]["cloud"]["account"])) and seen["place"] != m["config"]["cloud"]["place"]:
            self._config(m, place=seen["place"], spot=seen["spot"])
            if c and c["what"] == "create" and at in c["step"]["offers"]:
                self._step(c, NEVER, at=c["step"]["offers"].index(at), asked=self.clock())
                self._power(self._machine(m["name"]), found=self.clock(), made=seen["made"])

    def _forget_leaving(self, copied):
        """A yes of before the copy: the machine may have been started since, and be at work. And the outputs sent away then are not
        in a copy of the record."""
        for m in list(self._run("SELECT * FROM machines WHERE json_extract(config,'$.cloud') IS NOT NULL")):
            self._power(m, consent=None, copied=copied, said=None, looked=0)
        for c in list(self._run("SELECT * FROM changes WHERE state='open' AND what IN ('stop','delete')")):
            m = self._machine(c["machine"])
            self._over(c, "dropped", "the coordinator's record was restored")
            self._power(m, "off" if c["step"].get("was") == "off" else "on", idle=None)

    def _adopt(self, account, seen):
        kind = self._one("SELECT * FROM kinds WHERE name=?", seen["labels"].get(KIND))
        spec = kind["spec"] if kind else dict(name=seen["labels"].get(KIND) or "unknown", projects=[])
        cloud = dict(account=account, place=seen["place"], spot=seen["spot"], name=seen["name"], kind=spec["name"], type=seen["type"])
        self._enter(seen["name"], spec, cloud, "open" if kind else "draining")
        self._power(self._machine(seen["name"]), "off" if seen["power"] == "off" else "on", found=self.clock(), made=seen["made"])
        self._run("UPDATE machines SET waiting=1 WHERE name=? AND EXISTS (SELECT 1 FROM due_accounts)", seen["name"])

    # --- letting go -------------------------------------------------------------------

    def _needed(self, m, held, now, outputs=True):
        """Why a machine that is on is not idle, or None. Without `outputs`, those that jobs wait for don't count: a machine that is to be
        deleted sends them to the coordinator before it goes, and the jobs may wait long for something else, a GPU say."""
        name, load = m["name"], m["load"] or {}
        if self._one(self.CURRENT + "WHERE " + self.ACTIVE + " AND a.machine=?", name):
            return "jobs"
        if any(host == name for host, _ in held):
            return "a workspace that is waited for"
        if outputs and self._waited_output(name):
            return "an output that is waited for"
        for r in self._run("SELECT a.grant_body FROM attempts a JOIN jobs j ON j.id=a.job AND j.attempt=a.attempt WHERE "
                           "j.state='granted' AND a.state IN ('granted','preparing')"):
            if any(i.get("machine") == name for i in r["grant_body"].get("inputs") or []):
                return "an output that a job is fetching"
        if load.get("people"):
            return "somebody is connected"
        if load.get("ruled"):       # a landing's gate, say, between two of its steps
            return "its own rule keeps it for somebody"
        if any(g["use"] > .1 or g["used_gb"] - g["pool_gb"] > 1 for g in load.get("gpus") or []):
            return "work from outside the pool on its GPU"
        if load.get("load_cores", load.get("busy_cores", 0) - load.get("pool_cores", 0)) > .5:
            return "work from outside the pool"
        return None

    def _waited_output(self, name):
        """The first queued job that needs an output only this machine has."""
        for r in self._run("SELECT id,submission FROM jobs WHERE state='queued' ORDER BY id"):
            for dep in r["submission"].get("after") or []:
                if dep.get("path") is not None and self._row(dep["job"])["machine"] == name and not self._kept(dep["job"], dep["path"]):
                    return r["id"]

    def _let_go(self):
        now = self.clock()
        held = None
        for m in list(self._run("SELECT * FROM machines WHERE json_extract(config,'$.cloud') IS NOT NULL")):
            power, cfg, what = m["power"] or {}, m["config"], self._is(m)
            may, change = cfg["permissions"], self._change(m["name"])
            spec = (self._one("SELECT spec FROM kinds WHERE name=?", cfg.get("kind")) or {"spec": {}})["spec"]
            ours = cfg["state"] in ("open", "draining")         # one taken out of the pool is a person's
            if what == "off" and ours and may.get("delete") and not change and power.get("paused", 0) <= now:
                if not self._unpaid(m) and now - power.get("worked", power["since"]) >= (spec.get("delete_after") or DELETE_S):
                    if not self._disk_holds(m):
                        if self._pays(m):
                            self._begin(m["name"], "delete", "unused", step=dict(yes=True, was="off"))
                    elif (not power.get("consent") or self._waited_output(m["name"])) and may.get("start") and account_there(m, self.accounts) and (
                            may.get("stop") or (power.get("price") or {}).get("stops") is False):       # else it would stay on
                        self._start(m, "to hand over what is on its disk before it is deleted")
                        self._power(self._machine(m["name"]), handing=True)
                continue
            if what == "leaving" and change and not change["step"].get("yes") and now - max(change["made"], power.get("busy", 0)) > ANSWER_S:
                self._over(change, "dropped", "its runner did not answer")
                self._power(m, "on", idle=None)
                continue
            if what != "on" or not ours or change or m["heard"] is None or now - m["heard"] >= wire.UNHEARD_S:
                continue
            held = self._holds() if held is None else held
            if self._needed(m, held, now, outputs=not may.get("delete") or (power.get("price") or {}).get("stops") is not False):
                if power.get("idle") or power.get("handing"):
                    self._power(m, idle=None, handing=False)
                continue
            if not power.get("idle"):
                self._power(m, idle=now, **({} if power.get("handing") else dict(worked=now)))
                continue
            price = power.get("price") or {}
            if "stops" not in price:        # what its cloud bills for is not known yet
                continue
            if not (m["facts"] or {}).get("leaves") or power.get("paused", 0) > now or now - power["idle"] < (spec.get("idle") or IDLE_S):
                continue
            if price.get("hourly") and (now - power.get("made", now)) % 3600 < 3600 - HOUR_END_S:
                continue
            how = "delete" if may.get("delete") and price.get("stops") is False else "stop" if may.get("stop") else None
            if how and (how == "delete" or price.get("stops") is not False) and self._pays(m):
                self._ask_to_go(m, how, "idle")

    def _bill(self, account):
        return self.providers.get(account, account)

    def _cloud(self, m):
        return self._bill(m["config"]["cloud"]["account"])

    def _refuses(self, bill, now):
        """Whether to ask for nothing on this bill: a start on it was refused within the hour because nobody pays, which goes for every machine of
        it (asked one after the other, seven of them kept a job waiting for a minute), or a person said so ahead."""
        return self._one("SELECT 1 FROM unpaid WHERE cloud=? AND at>?", bill, now - ASK_AGAIN_S)

    def _paid(self, bill, when):
        """One started, asked for at `when`: whatever this bill's others were refused for lack of payment may be tried at once."""
        if self._run("DELETE FROM unpaid WHERE cloud=? AND at<=?", bill, when).rowcount:        # not one a person set ahead
            for m in list(self._run("SELECT * FROM machines WHERE json_extract(power,'$.is')='off' AND json_extract(power,'$.error') LIKE 'unpaid:%'")):
                if m["config"].get("cloud") and self._cloud(m) == bill:
                    self._power(m, paused=0, fails=0, error="")

    def _unpaid(self, m):
        """Its cloud refused to start anything within the last six hours because nobody pays: a machine that goes doesn't come back then, and
        nothing else says so (Google's project still reads as paid)."""
        return self._one("SELECT 1 FROM unpaid WHERE cloud=? AND at>?", self._cloud(m), self.clock() - UNPAID_S)

    def _pays(self, m):
        """Whether this machine may go: could it come back? Time alone doesn't say so. Once the last refusal is old, one that is off is started to
        see. Where none can be tried (none off, or a quota that those that run fill), one goes in six hours: that is what a cloud still closed
        can cost, and a paid one is never stuck."""
        cloud, now = self._cloud(m), self.clock()
        if not self._one("SELECT 1 FROM unpaid WHERE cloud=?", cloud):
            return True
        there = [x for x in self._run("SELECT * FROM machines WHERE json_extract(config,'$.cloud') IS NOT NULL") if self._cloud(x) == cloud]
        if self._unpaid(m) or any(self._change(x["name"]) for x in there):
            return False
        off = [x for x in there if self._is(x) == "off" and x["power"].get("paused", 0) <= now and x["config"]["state"] in ("open", "draining")
               and x["config"]["permissions"].get("start") and x["config"]["permissions"].get("stop") and account_there(x, self.accounts)]
        if off:
            self._start(min(off, key=lambda x: ((x["power"].get("price") or {}).get("on") or 9e9, x["name"])), "to see whether its cloud is paid again")
            return False
        went = cloud + ", one let go"
        if self._one("SELECT 1 FROM unpaid WHERE cloud=? AND at>?", went, now - UNPAID_S):
            return False
        self._run("INSERT OR REPLACE INTO unpaid VALUES(?,?)", went, now)
        return True

    def _disk_holds(self, m):
        """Why a machine that is off can't be deleted yet, or None."""
        consent = (m["power"] or {}).get("consent")
        if not consent:
            return "it went down without handing over what is on its disk"
        if job := self._waited_output(m["name"]):
            return f"job {job} waits for an output that is only on its disk"
        if (consent["kept_until"] or 0) > self.clock():
            return "outputs that are still in their days are only on its disk"

    def _ask_to_go(self, m, how, why, by=None):
        self._begin(m["name"], how, why, by, dict(was="on"), at=NEVER)
        self._power(m, "leaving")

    def _leaving(self, m, said):
        """The runner's answer. It has refused every grant since its yes."""
        change = self._change(m["name"])
        if not said and self._is(m) == "leaving" and self.clock() - (m["power"].get("busy") or 0) > 60:
            self._power(m, busy=self.clock())           # it is still at it: sending outputs may take long
        if not change or not said or said.get("change") != change["id"] or change["step"].get("yes") or self._is(m) != "leaving":
            return
        if said["ok"]:
            self._power(m, consent=dict(kept_until=said.get("kept_until")))
            self._step(change, yes=True)
        else:
            self._over(change, "dropped", str(said.get("why") or "")[:300])
            self._power(m, "on", idle=None)

    def _leave_word(self, m):
        change = self._change(m["name"])
        if self._is(m) in ("leaving", "stopping", "deleting") and change and change["what"] in ("stop", "delete"):
            return dict(change=change["id"], how=change["what"])

    def _arrived(self, m):
        """A machine reports. Whatever was thought of its power, it is on."""
        power, what, now = m["power"] or {}, self._is(m), self.clock()
        change = self._change(m["name"])
        if change and change["step"].get("unheard") and not change["step"].get("sent"):
            self._over(change, "dropped", "it reported after all")
            self._power(m, "on", idle=None)
        elif what == "starting":
            if change:
                self._over(change)
                if m["config"].get("cloud"):        # its report can be here before the cloud's answer
                    self._paid(self._cloud(m), change["made"])
            self._power(m, "on", found=power.get("found") or now, made=power.get("made") or change and change["made"] or now, fails=0, paused=0, error="", idle=None, said=None)
            kind = self._one("SELECT * FROM kinds WHERE name=?", m["config"].get("kind"))
            lacks = len(kind["spec"].get("gpus") or []) - len((m["facts"] or {}).get("gpus") or []) if kind else 0
            if lacks > 0:       # not one to be made again and again for the job it can't take
                self._failed("kinds", kind["name"], f"{m['name']} came up without its GPU: does the image or the setup script install the driver?")
            elif kind:
                self._run("UPDATE kinds SET fails=0,paused=0,error='' WHERE name=?", kind["name"])
        elif what == "off":
            self._power(m, "on", found=now, idle=None, said=None)
            if change:
                self._over(change, "dropped", "somebody else started it")
        elif what == "gone" and not power.get("agreed") and m["config"].get("cloud"):
            self._over_again(m)
        elif not power.get("found") and m["config"].get("cloud"):
            self._power(m, "on", found=now, made=power.get("made") or now)
        elif power.get("said") not in (None, "on") and what in ("on", "leaving"):
            self._power(m, said=None)
        if m["config"].get("cloud") and (not m["config"].get("ssh") or self._made_here(m)) and (serve := (m["facts"] or {}).get("serve")):
            address = serve.split("//")[-1].rpartition(":")[0]
            if m["config"].get("ssh") != f"dev@{address}":
                self._run("UPDATE machines SET config=json_set(config,'$.ssh',?) WHERE name=?", f"dev@{address}", m["name"])

    def trouble(self, machine, text, token=None):
        """What a new machine says went wrong while it set itself up."""
        with self._tx():
            self._runner(machine, token)
            if change := self._change(machine):
                self._step(change, change["next"], str(text)[-2000:])

    # --- by hand ------------------------------------------------------------------------

    def by_hand(self, what, name, body):
        with self._tx():
            if self._waiting():
                fail(409, "recover", "The coordinator recovers; it starts and stops nothing until that is over.")
            by = body.get("by")
            if what == "kind":
                kind = self._one("SELECT * FROM kinds WHERE name=?", name) or fail(404, "not-known", f"There is no kind {name}.")
                if kind["spec"]["account"] not in self.accounts:
                    fail(409, "account", "The coordinator has no key for that kind's account. Run: devcloud pool profile")
                name = self._create(name, "asked for", by)
            else:
                m = self._machine(name)
                if not m["config"].get("cloud"):
                    fail(409, "not-managed", f"The pool doesn't switch {name}: it knows no cloud account for it.")
                if what == "up":
                    if self._is(m) not in ("off", "leaving"):
                        fail(409, "power", f"{name} is {self._is(m)}.")
                    if not m["config"]["permissions"].get("start"):
                        fail(409, "permission", f"The pool may not start {name}.")
                    self._start(m, "asked for", by)
                else:
                    how = body.get("how") or "stop"
                    if not m["config"]["permissions"].get(how):
                        fail(409, "permission", f"The pool may not {how} {name}.")
                    if self._is(m) == "off" and how == "delete" and not self._change(name):
                        if (why := self._disk_holds(m)) and not body.get("force"):
                            fail(409, "holds", f"{name} stays: {why}. To delete it with that: devcloud down {name} --delete --force")
                        self._begin(name, "delete", "asked for", by, dict(yes=True, was="off", force=bool(body.get("force"))))
                    elif self._is(m) != "on" or self._change(name):
                        fail(409, "power", f"{name} is {self._is(m)}.")
                    elif why := self._needed(m, self._holds(), self.clock(), outputs=how != "delete"):
                        fail(409, "in-use", f"{name} is in use: {why}.")
                    else:
                        self._ask_to_go(m, how, "asked for", by)
            self._plan()
            return next(m for m in self._machines(self.clock()) if m["name"] == name)

    # --- for whoever carries it out -----------------------------------------------------------

    def spec(self, kind):
        with self._tx(False):
            row = self._one("SELECT spec FROM kinds WHERE name=?", kind)
            return row and row["spec"]

    def kinds_in(self, account):
        with self._tx(False):
            return [r["spec"] for r in self._run("SELECT spec FROM kinds") if r["spec"]["account"] == account]

    def machines_of(self, accounts):
        with self._tx(False):
            return [m["name"] for m in self._run("SELECT * FROM machines") if (m["config"].get("cloud") or {}).get("account") in accounts
                    and self._is(m) != "gone" and m["config"]["state"] != "gone"]

    def runner_token(self, machine):
        with self._tx(False):
            return self._derived_token(machine)

    def unpriced(self, account):
        """Machines of an account that are there and whose price isn't known for the place they are in: [(name, what they are)]."""
        with self._tx(False):
            found = []
            for m in self._run("SELECT * FROM machines WHERE json_extract(config,'$.cloud.account')=?", account):
                c, power = m["config"]["cloud"], m["power"] or {}
                now = [c.get("type"), c["place"], c.get("spot")]
                if power.get("found") and c.get("type") and power["is"] != "gone" and power.get("priced") != now and power.get("ask_price", 0) <= self.clock():
                    kind = self._one("SELECT spec FROM kinds WHERE name=?", c.get("kind"))
                    spec = kind["spec"] if kind else {}
                    found.append((m["name"], dict(type=c["type"], place=c["place"], spot=c.get("spot"), disk_gb=spec.get("disk_gb") or c.get("disk_gb") or (m["facts"] or {}).get("disk_gb"),
                                                  own=spec.get("price"))))
            return found

    def priced(self, name, price):
        with self._tx():
            m = self._machine(name)
            c = m["config"]["cloud"]
            known = price["on"] is not None
            if known:       # the line begun before the price was known is of that price too
                self._run("UPDATE power_spans SET price=? WHERE machine=? AND json_extract(price,'$.on') IS NULL", encode(price), name)
            self._power(m, price=price, ask_price=self.clock() + 3600, **(
                dict(priced=[c.get("type"), c["place"], c.get("spot")]) if known else {}))

    def kept_path(self, job, attempt, path, zipped=False):
        """The two forms of an output have names of their own: the record says which one there is, and changes after the file."""
        return self.kept / f"{job}-{attempt}" / (wire.digest(path)[:32] + ".zst" * bool(zipped))

    # --- outputs that outlive their machine ------------------------------------------------

    def _kept(self, job, path):
        row = self._row(job)
        there = self._one("SELECT * FROM kept WHERE job=? AND attempt=? AND path=? AND until>?", row["id"], row["attempt"], path, self.clock())
        return there if there and self.kept_path(row["id"], row["attempt"], path, there["tar"] & ZIPPED).exists() else None       # a restored record has no files

    def keep(self, machine, job, attempt, path, until, size, mode, tar, token, publish):
        """An output's bytes are on this disk, and get their name with the record."""
        with self._tx():
            self._runner(machine, token)
            if not self._attempt(machine, job, attempt):
                fail(404, "not-known", "Attempt not known.")
            self._run("INSERT OR REPLACE INTO kept VALUES(?,?,?,?,?,?,?)", job, attempt, path, until, size, mode, tar)
            publish()

    def kept_output(self, output, ticket):
        with self._tx(False):
            attempt, _, path = output.partition("/")
            job, _, n = attempt.partition("-")
            row = job.isdigit() and n.isdigit() and self._one("SELECT * FROM kept WHERE job=? AND attempt=? AND path=? AND until>?",
                                                              int(job), int(n), path, self.clock())
            if not wire.ticket_holds(wire.digest(self._meta()["signing_key"]), output, ticket, self.clock()):
                fail(403, "ticket", "No leave to read that, or no longer.")
            if not row:
                fail(410, "gone", "It is not kept any more.")
            return row, self.kept_path(job, n, path, row["tar"] & ZIPPED)

    def _inputs(self):
        """(job, path) of every output that a job names which has not ended: it may run again."""
        named = {(dep["job"], dep["path"]) for r in self._run("SELECT submission FROM jobs WHERE state IN ('queued','granted','running')")
                 for dep in r["submission"].get("after") or [] if dep.get("path") is not None}
        other = dict(tuple(r) for r in self._run("SELECT id,job FROM aliases"))
        return {(other.get(job, job), path) for job, path in named}

    def _forget_kept(self, rows):
        """The files are out of the way with the record, so that the same output may come again, and deleted from `gone`, whenever that is."""
        for r in rows:
            self._run("DELETE FROM kept WHERE job=? AND attempt=? AND path=?", r["job"], r["attempt"], r["path"])
            for zipped in (False, True):
                with contextlib.suppress(FileNotFoundError):
                    self.kept_path(r["job"], r["attempt"], r["path"], zipped).rename(self.gone / f"{r['job']}-{r['attempt']}-{secrets.token_hex(8)}")
        return [(r["job"], r["path"]) for r in rows]

    def expired(self):
        """Lets go of the outputs past their time."""
        with self._tx():
            for job, path in self._inputs():
                # Also at its machine, while whoever reads it is still on its way or may run again.
                self._run("INSERT INTO keeps VALUES(?,?,?) ON CONFLICT(job,path) DO UPDATE SET until=excluded.until WHERE until<excluded.until-?",
                          job, path, int(self.clock()) + wire.TICKET_S, wire.TICKET_S // 2)
                self._run("UPDATE kept SET until=max(until,?) WHERE job=? AND path=?", self.clock() + 3600, job, path)
            old = self._forget_kept(list(self._run("SELECT * FROM kept WHERE until<=?", self.clock())))
            # In the order they were made: this reads no more than it deletes.
            self._run("DELETE FROM decisions WHERE rowid<coalesce((SELECT rowid FROM decisions WHERE made>=? ORDER BY rowid LIMIT 1),1<<62)", self.clock() - self.DECISIONS_S)
        return old

    def evicted(self, short):
        """And of others that nobody has asked for, while the disk is `short` of that many bytes: the largest and oldest first, since a twentieth of them
        takes three quarters of the room, while a small one that many jobs begin with costs none. None that was made or that a job named in
        the last twelve hours: nine in ten jobs that name one do so within six."""
        if short <= 0:
            return []
        gone, now, there = [], self.clock(), []
        with self._tx():
            wanted, other = self._inputs(), dict(tuple(r) for r in self._run("SELECT id,job FROM aliases"))
            named = {other.get(r[0], r[0]) for r in self._run("SELECT DISTINCT json_extract(a.value,'$.job') FROM jobs j, json_each(j.submission,'$.after') a "
                                                             "WHERE j.submitted>? AND j.state!='cancelled'", now - 12 * 3600)}
            for r in self._run("SELECT k.*,j.ended FROM kept k JOIN jobs j ON j.id=k.job WHERE j.ended<? AND NOT EXISTS("
                               "SELECT 1 FROM keeps w WHERE w.job=k.job AND w.path=k.path AND w.until>?)", now - 12 * 3600, now):
                if r["job"] not in named and (r["job"], r["path"]) not in wanted:
                    file = self.kept_path(r["job"], r["attempt"], r["path"], r["tar"] & ZIPPED)
                    there.append((r, file.stat().st_blocks * 512 if file.exists() else 0))
            for r, size in sorted(there, key=lambda x: x[1] * (now - x[0]["ended"]), reverse=True):
                if short <= 0:
                    break
                short -= size
                gone.append(r)
            return self._forget_kept(gone)


def account_there(m, accounts):
    return m["config"]["cloud"]["account"] in accounts


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fail(status, code, message, **extra):
    raise wire.WireError(status, dict(code=code, error=message, **extra))
