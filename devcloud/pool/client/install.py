"""The commands that reach a machine over ssh: `add` puts the runner on a worker, `pool coordinator` the coordinator on
its machine and this Mac's token here, `ssh` opens a shell. The person's own ssh settings and keys are used.

Each installation is two connections: the package is put in place and the machine looked at, then its configuration
follows on stdin and the program installs itself, which knows its own system (`python3 -m pool.runner install`). A
token travels on stdin alone and is never printed."""

import io
import json
import os
import pathlib
import platform
import shlex
import subprocess
import sys
import tarfile
import time

from .. import wire
from .common import REFUSED, UNREACHABLE, ClientError, seconds, settings, settings_path
from .link import Link
from .run import say, shell_line
from .show import listed, one, permissions, projects

PORT = 8733
PACKAGE = pathlib.Path(__file__).resolve().parents[1]
RUNNER_DIR = ".local/share/devcloud-pool"
COORD_DIR = ".local/share/devcloud-pool-coord"
SSH = ("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=10", "-o", "LogLevel=ERROR",
       "-o", "StrictHostKeyChecking=accept-new")
# The machine's first Python that will do runs the program on its stdin: remote.py, its length first.
FIND = """for p in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
  "$p" -c "import sys; sys.exit(sys.version_info < (3, 10))" 2>/dev/null &&
    exec "$p" -c "import sys; exec(sys.stdin.buffer.read(int(sys.stdin.buffer.readline())))"
done
echo "it has no Python 3.10 or later; install one" >&2; exit 1"""


def package(part):
    """The pool's package as a machine needs it: what all share, and `part`."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for path in [PACKAGE / "__init__.py", PACKAGE / "wire.py", *sorted((PACKAGE / part).rglob("*"))]:
            if path.is_file() and "__pycache__" not in path.parts:
                info = tar.gettarinfo(path, arcname=f"pool/{path.relative_to(PACKAGE)}")
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                with open(path, "rb") as f:
                    tar.addfile(info, f)
    return out.getvalue()


def order(target, what, payload=b"", timeout=180, run=subprocess.run):
    """Has remote.py do `what` on `target`; its answer."""
    program = (pathlib.Path(__file__).parent / "remote.py").read_bytes()
    sent = str(len(program)).encode() + b"\n" + program + json.dumps(what).encode() + b"\n" + payload
    try:
        done = run([*SSH, "-T", "--", target, f"sh -c {shlex.quote(FIND)}"], input=sent, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ClientError(UNREACHABLE, f"{target} did not finish within {timeout} s. Running the same command again is safe") \
            from None
    said = done.stderr.decode(errors="replace").strip()
    if done.returncode == 255:
        raise ClientError(UNREACHABLE, f"ssh can't reach {target} ({said or 'no answer'}). Try: ssh {target}")
    try:
        answer = json.loads(done.stdout.decode().splitlines()[-1])
    except (ValueError, IndexError):
        answer = None
    if done.returncode or answer is None:
        raise ClientError(REFUSED, f"{target}: {said or f'the installation ended with {done.returncode}'}. Running the same "
                                   "command again is safe")
    return answer


def add(link, args):
    found = {machine["name"]: machine for machine in listed(link)}
    known = args.name in found
    if not known and not args.projects:
        raise ClientError(REFUSED, f"{args.name} is new: say whose jobs may go there, --projects <owner/repo,…> or "
                                   "--projects all")
    entry = {"name": args.name, "ssh": args.target}
    if args.projects:
        entry["projects"] = projects(args.projects)
    if args.may or not known:
        entry["permissions"] = permissions(args.may or "nothing")
    entry.update({name: value for name, value in (("owner", args.owner), ("kind", args.kind)) if value})
    say(f"copying the runner to {args.target}")
    there = order(args.target, {"do": "place", "dir": RUNNER_DIR}, package("runner"))
    if there["system"] != "Linux":
        raise ClientError(REFUSED, f"{args.target} runs {there['system']}; the runner is for Linux so far")
    config = there["config"]
    mine = config.get("name") == args.name and config.get("coordinator") == link.url and config.get("token")
    if config.get("name") not in (None, args.name) and config.get("coordinator") == link.url:
        raise ClientError(REFUSED, f"{args.target} is in the pool already as {config['name']}: use --name {config['name']}")
    if known and config.get("name") != args.name and not args.replace and found[args.name].get("state") != "out":
        raise ClientError(REFUSED, f"{args.name} is another machine: {args.target} has no runner of that name. Add it under a "
                                   f"name of its own. To put it in {args.name}'s place, take that one out first: devcloud "
                                   f"machines {args.name} --state out; if it is gone for good, add --replace instead")
    if known:
        entry["renew"] = bool(args.renew or args.replace or not mine)
    token = (link.call("POST", "/v1/machines", entry) or {}).get("token")
    config = {"coordinator": link.url, "name": args.name, **({"token": token} if token else {})}
    if not token and not mine:
        raise ClientError(REFUSED, f"the coordinator gave no token for {args.name}. Ask for a new one: add --renew")
    say("installing its service")
    said = order(args.target, {"do": "runner", "dir": RUNNER_DIR, "config": config}).get("said")
    if said:
        say(said)
    before = one(listed(link), args.name).get("heard")
    until = time.monotonic() + args.wait
    while time.monotonic() < until:
        machine = one(listed(link), args.name)
        if machine.get("heard") and machine["heard"] != before and machine.get("reachable", True):
            facts = machine.get("facts") or {}
            gpus = "".join(f", {gpu.get('name') or 'a GPU'}" for gpu in facts.get("gpus") or [])
            state = machine.get("state") or "open"
            print(f"{args.name} {'is up to date and ' if known else ''}"
                  f"{'takes jobs' if state == 'open' else 'reports'}: {facts.get('cores')} cores, {round(facts.get('gb') or 0)} "
                  f"GB{gpus}")
            if state != "open":
                say(f"it is {state} and takes no job until: devcloud machines {args.name} --state open")
            return 0
        time.sleep(1)
    raise ClientError(UNREACHABLE, f"the runner is installed on {args.name}, but no report of it came within {args.wait} s. Look at "
                                   f"it with: devcloud ssh {args.name} -- 'systemctl --user status \"devcloud*\"'. If its token "
                                   "was refused, run the same command with --renew")


def remove(link, args):
    """Nothing of the pool stays on the machine: its results that nobody fetched go too. Its jobs' record stays."""
    until = time.monotonic() + seconds(args.wait) if args.wait != "0s" else 0
    machine = one(listed(link), args.machine)
    if machine.get("state") != "out":
        link.call("POST", f"/v1/machines/{args.machine}", {"state": "out"})
    while open_jobs := [*(machine.get("running") or []), *(machine.get("granted") or [])]:
        if time.monotonic() > until:
            raise ClientError(REFUSED, f"{args.machine} takes nothing new now, and still has job{'s' * (len(open_jobs) > 1)} "
                                       f"{', '.join(map(str, open_jobs))}. Run this again when that is over, or with --wait 1h")
        time.sleep(3)
        machine = one(listed(link), args.machine)
    if not machine.get("ssh"):
        raise ClientError(REFUSED, f"{args.machine} is out, but the pool has no ssh address for it to clear it")
    say(order(machine["ssh"], {"do": "remove", "dir": RUNNER_DIR, "name": args.machine, "coordinator": link.url}, timeout=600)["said"])
    print(f"{args.machine} is out of the pool")


def coordinator(args):
    say(f"copying the coordinator to {args.target}")
    there = order(args.target, {"do": "place", "dir": COORD_DIR}, package("coord"))
    listen = args.listen or there["tailnet"] and f"{there['tailnet']}:{PORT}"
    if not listen:
        raise ClientError(REFUSED, f"{args.target} is not on the tailnet, so there is no address to listen on that only your "
                                   "machines reach. Join it, or name one with --listen <address>:<port>")
    url = f"http://{listen}"
    held = _works(url)
    say("installing its service")
    answer = order(args.target, {"do": "coord", "dir": COORD_DIR, "listen": listen,
                                 "client": None if held else platform.node().split(".")[0] or "client"})
    if not held:
        _write_settings({"url": url, "token": answer["token"]})
    link, until = Link(*settings()), time.monotonic() + 30
    while True:
        try:
            pool = link.call("GET", "/v1/top", timeout=10)
            break
        except ClientError as error:
            if error.code == REFUSED or time.monotonic() > until:
                raise ClientError(error.code, f"the coordinator is installed on {args.target}, but from here: {error}") from None
            time.sleep(1)
    names = [machine["name"] for machine in pool.get("machines") or []]
    print(f"the coordinator runs at {url} and this machine is set up for it; machines: {', '.join(names) or 'none yet'}")
    if not names:
        print("next: devcloud add <ssh target> --name <name> --projects <owner/repo|all>")
    return 0


def _works(url):
    """Whether this Mac's settings are for the coordinator at `url` and it takes their token. One that doesn't answer
    may just be stopped, and its token is then not thrown away."""
    try:
        mine, token = settings()
        if mine != url:
            return False
        Link(mine, token).ask("GET", "/v1/machines", timeout=10)
    except (ClientError, wire.WireError):
        return False
    except wire.Unreachable:
        return True
    return True


def _write_settings(held):
    path = settings_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists():
        os.replace(path, path.with_name(path.name + ".before"))
        say(f"this machine's earlier settings are kept in {path}.before")
    aside = path.with_name(f".{path.name}.{os.getpid()}")
    with open(aside, "w", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        json.dump(held, f)
    os.replace(aside, path)


def shell(link, name, command):
    machine = one(listed(link), name)
    if not machine.get("ssh"):
        raise ClientError(REFUSED, f"the pool has no ssh address for {name}. Give it one: devcloud add <ssh target> --name {name}")
    sys.stdout.flush()
    os.execvp("ssh", ["ssh", "--", machine["ssh"], *([shell_line(command)] if command else [])])
