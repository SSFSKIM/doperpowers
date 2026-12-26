#!/usr/bin/env python3
"""One small machine of a real account through the pool's provider: created twice, looked at, listed, stopped and started where stopping
saves money, priced, deleted twice. It costs a few cents. Run by hand, on a Mac that can read the account's secret.

    python3 tests/pool_cloud_live.py <provider> <file> <account's name> --place <zone> --type <type>
                                     [--spot] [--disk GB] [--image NAME]

<file> is a pool.toml, or any TOML file with the same form:

    [[account]]
    name = "a"; provider = "gce"; secret = "<Secret Manager id>"; vars = { project = "…" }

The machine carries the label devcloud-pool=trial-cloud. If this ends early, the last line says which machine to look for."""

import argparse
import os
import pathlib
import sys
import tempfile
import time
import tomllib

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "boot")]

from driver.context import Context, Paths  # noqa: E402
from pool.coord.cloud import No, NotKnown, open_account  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("provider")
    p.add_argument("file")
    p.add_argument("account")
    p.add_argument("--place", required=True)
    p.add_argument("--type", required=True)
    p.add_argument("--spot", action="store_true")
    p.add_argument("--disk", type=int)
    p.add_argument("--image")
    a = p.parse_args()
    account = next(x for x in tomllib.loads(pathlib.Path(a.file).read_text())["account"] if x["name"] == a.account)
    if account["provider"] != a.provider:
        sys.exit(f"{a.account} is an account at {account['provider']}")
    secret = Context(Paths.from_env(os.environ)).secrets.access(account["secret"])
    with tempfile.TemporaryDirectory() as state:
        run(open_account(a.provider, secret, account.get("vars"), state), a)


def say(what, value, began):
    print(f"{time.monotonic() - began:6.1f} s  {what}: {value}", flush=True)


def until(cloud, name, place, wanted):
    """The machine once it is `wanted` (a power, or None for gone)."""
    began, power = time.monotonic(), ""
    while True:
        try:
            seen = cloud.get(name, place)
            now = seen and seen.power
        except NotKnown as e:
            now = f"not known: {e}"
        if now != power:
            say(name, now, began)
            power = now
        if power == wanted:
            return
        if time.monotonic() - began > 300:
            sys.exit(f"{name} is not {wanted} after five minutes")
        time.sleep(2)


def repeated(act, *args):
    """As the coordinator does it: what is not known is asked again."""
    began = time.monotonic()
    while True:
        try:
            result = act(*args)
            say(act.__name__, result, began)
            return result
        except NotKnown as e:
            say(act.__name__, f"not known: {e}", began)
            if time.monotonic() - began > 600:
                raise
            time.sleep(2)


def run(cloud, a):
    change = f"{int(time.time()):x}"
    name = f"dcp-trial-{change}"
    labels = {"devcloud-pool": "trial-cloud", "devcloud-role": "worker", "devcloud-kind": "trial", "devcloud-change": change}
    pairs = {"devcloud-join": "first"} if cloud.METADATA else {}
    asked = (name, a.place, a.type, a.spot, a.disk, a.image, labels, "#!/bin/sh\ntouch /root/made\n", pairs)
    say("price", cloud.price(a.type, a.place, a.spot, a.disk), time.monotonic())
    assert cloud.get(name, a.place) is None
    try:
        made = repeated(cloud.create, *asked)
        assert repeated(cloud.create, *asked).made == made.made
        until(cloud, name, a.place, "on")
        assert [s.name for s in cloud.list("devcloud-change", change)] == [name]
        if cloud.STOPS:
            repeated(cloud.stop, name, a.place)
            until(cloud, name, a.place, "off")
            repeated(cloud.start, name, a.place, {"devcloud-join": "second"})
            until(cloud, name, a.place, "on")
        try:
            cloud.create(*asked[:6], {**labels, "devcloud-change": "another"}, *asked[7:])
            sys.exit("a name of another change was accepted")
        except No as e:
            say("another change", repr(e), time.monotonic())
    finally:
        print(f"deleting {name} in {a.place}", flush=True)
        repeated(cloud.delete, name, a.place)
        repeated(cloud.delete, name, a.place)
        until(cloud, name, a.place, None)
    assert cloud.list("devcloud-change", change) == []
    print("all as it should be")


if __name__ == "__main__":
    main()
