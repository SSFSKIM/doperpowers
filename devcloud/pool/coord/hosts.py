"""The agents' hosts (`devcloud vm`) in the pool's accounts: looked at, for the lists and the report, and never touched. They are the VM driver's, which
labels them `devcloud=vm`; the clouds alone say that there is one, what it is and since when."""

import json
import math

from .fleet import encode

SCHEMA = """
CREATE TABLE IF NOT EXISTS host_spans(
 account TEXT, name TEXT, made INTEGER, since REAL, until REAL, "is" TEXT, about JSON, price JSON);
CREATE INDEX IF NOT EXISTS hosted ON host_spans(until);
"""
LABEL = "devcloud", "vm"


def seen(store, account, there, prices):
    """All of an account's hosts, as `Seen`, and by name what an hour of each costs. A line in the record lasts while it is on, or off, at one price."""
    with store._tx():
        if account not in store.accounts:       # it left the profile while it was asked
            return
        now, open_ = store.clock(), {}
        for r in store._run("SELECT rowid,* FROM host_spans WHERE account=? AND until IS NULL", account):
            open_[r["name"], r["made"]] = r
        for s in there:
            line, is_ = open_.pop((s.name, s.made), None), "off" if s.power in ("off", "suspended") else "on"
            price = prices.get(s.name) or {}
            if line and price.get("on") is None:
                price = line["price"]
            about = dict(type=s.type, place=s.place, spot=s.spot, owner=s.labels.get("devcloud-creator"), expires=int(s.labels.get("devcloud-expires") or 0) or None)
            if line and line["is"] == is_ and (line["price"].get("on") is None or line["price"] == price):
                store._run("UPDATE host_spans SET about=?,price=? WHERE rowid=?", encode(about), encode(price), line["rowid"])
                continue
            since = now
            if line:
                store._run("UPDATE host_spans SET until=? WHERE rowid=?", now, line["rowid"])
            elif is_ == "on" and not store._one("SELECT 1 FROM host_spans WHERE account=? AND name=? AND made=?", account, s.name, s.made):
                since = min(now, s.started or s.made)       # it ran before the pool first looked
            store._run("INSERT INTO host_spans VALUES(?,?,?,?,NULL,?,?,?)", account, s.name, s.made, since, is_, encode(about), encode(price))
        for line in open_.values():
            store._run("UPDATE host_spans SET until=? WHERE rowid=?", now, line["rowid"])


def unseen(store):
    """Nobody looks at the hosts of an account that has left the profile: what they cost from now on isn't known here."""
    with store._tx():
        for account in {r["account"] for r in store._run("SELECT DISTINCT account FROM host_spans WHERE until IS NULL")} - store.accounts:
            store._run("UPDATE host_spans SET until=? WHERE account=? AND until IS NULL", store.clock(), account)


def listed(store):
    """Those there are now."""
    with store._tx(False):
        return [dict(name=r["name"], account=r["account"], made=r["made"], since=r["since"], price=r["price"], **{"is": r["is"]}, **r["about"])
                for r in store._run("SELECT * FROM host_spans WHERE until IS NULL ORDER BY made,name")]


def costs(rows, since, until):
    """Each host's hours and cost in that time, from the lines of the record that touch it."""
    found = {}
    for r in rows:
        about, price = json.loads(r["about"]), json.loads(r["price"])
        host = found.setdefault((r["account"], r["name"], r["made"]), dict(name=r["name"], account=r["account"], made=r["made"], on_h=0, off_h=0, unpriced_h=0, cost={}))
        host.update(owner=about["owner"], type=about["type"], gone=r["until"] is not None and r["until"] < until)
        h, on = (min(r["until"] or until, until) - max(r["since"], since)) / 3600, r["is"] == "on"
        host["on_h" if on else "off_h"] += h
        if price.get("on") is None:
            host["unpriced_h"] += h
            continue
        host["cost"][price["currency"]] = host["cost"].get(price["currency"], 0) + h * price["on" if on else "off"]
        host["last"] = r["until"], price
    for host in found.values():
        ended, price = host.pop("last", (None, {}))
        if price.get("hourly") and host["gone"]:        # a started hour is billed whole
            lived = (ended - host["made"]) / 3600
            host["cost"][price["currency"]] += (math.ceil(lived - 1e-6) - lived) * price["on"]
    return sorted(found.values(), key=lambda host: (-sum(host["cost"].values()), -host["on_h"], host["name"]))
