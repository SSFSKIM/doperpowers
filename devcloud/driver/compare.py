"""`devcloud vm compare <name>`, and the lines `up` ends with: whether a
Claude Code session on a host gets what one on this Mac does. A host is made
from the same configuration, but programs, plugins and settings a Mac has may
have nothing behind them there, and nothing says so: a tool is just not
offered. So both machines start a session and say what it loaded
(setup_probe.py), and what differs is printed.

The profile's `compare.toml` (optional) says what is meant to differ, each
with its reason, and what else to look at:

    programs = ["gh"]               # commands a session on a host is to find
    preferences = ["copyOnSelect"]  # keys of ~/.claude.json
    [[expected]]
    match = ["tool mcp__x__*"]      # a difference's name; * and ? stand for anything
    why = "x drives this Mac's screen"

and its `check.sh` (optional), run on the host as the user, prints a line for
each thing wrong there that no comparison shows."""

import dataclasses
import fnmatch
import json
import pathlib
import shlex
import subprocess
import sys
import tomllib

from . import hostctl
from .errors import FAILED, USAGE, DriverError

PROBE = pathlib.Path(__file__).with_name("setup_probe.py")
WAIT = 260
SHOWN = 40


@dataclasses.dataclass(frozen=True)
class Asked:
    programs: tuple = ()
    preferences: tuple = ()
    expected: tuple = ()     # (patterns, why)
    check: str | None = None

    def request(self, host):
        """What the probe is asked. Programs and the profile's check are a host's alone."""
        return json.dumps({"programs": self.programs if host else (), "preferences": self.preferences,
                           "check": self.check if host else None})


def read(profile_dir):
    path = pathlib.Path(profile_dir) / "compare.toml"
    try:
        table = tomllib.loads(path.read_text()) if path.is_file() else {}
        names = {key: tuple(table.pop(key, ())) for key in ("programs", "preferences")}
        expected = tuple((tuple([e["match"]] if isinstance(e["match"], str) else e["match"]), str(e["why"]))
                         for e in table.pop("expected", ()))
        flat = [*names["programs"], *names["preferences"], *(p for patterns, _ in expected for p in patterns)]
        if table or not all(isinstance(value, str) for value in flat):
            raise ValueError(f"unknown {', '.join(table)}" if table else "names and patterns are strings")
    except (ValueError, KeyError, TypeError) as error:
        raise DriverError(USAGE, f"{path}: {error}") from None
    script = path.with_name("check.sh")
    return Asked(expected=expected, check=script.read_text() if script.is_file() else None, **names)


def parsed(stdout, where):
    for line in reversed(stdout.splitlines()):
        if line.startswith("SETUP "):
            return json.loads(line[len("SETUP "):])
    raise DriverError(FAILED, f"no answer from {where} about what a session there loads")


def here(ctx):
    """What a session on this Mac loads."""
    asked = read(ctx.paths.profile)
    try:
        done = subprocess.run([sys.executable, str(PROBE), asked.request(host=False)], capture_output=True, text=True,
                              timeout=WAIT, env=ctx.env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise DriverError(FAILED, f"a session on this Mac did not start within {WAIT} seconds") from None
    return parsed(done.stdout, "this Mac")


def there(ctx, host):
    state = hostctl.lifecycle(ctx, host)
    if state in hostctl.DEPARTURE_STARTED:
        raise DriverError(FAILED, f"{host.name}'s departure has started ({state}): no session is started there")
    asked = read(ctx.paths.profile)
    inner = f"python3 - {shlex.quote(asked.request(host=True))}"
    done = ctx.remote.run(host.name, host.alias, f"bash -lc {shlex.quote(inner)}", user=ctx.user(),
                          input=PROBE.read_bytes(), timeout=WAIT)
    return parsed(done.out, host.name)


@dataclasses.dataclass(frozen=True)
class Verdict:
    wrong: tuple      # lines: what differs and was not meant to
    meant: tuple      # (why, names)
    newer: tuple      # plugins of another version, which each machine updates by itself


def judge(mac, host, asked):
    a, b = mac["facts"], host["facts"]
    wrong, newer, meant = [f"on the host: {line}" for line in host["problems"]], [], {}
    wrong += [f"on this Mac: {line}" for line in mac["problems"]]
    for name in sorted(set(a) | set(b)):
        if name in a and name in b and a[name] == b[name]:
            continue
        why = next((why for patterns, why in asked.expected if any(fnmatch.fnmatchcase(name, p) for p in patterns)),
                   None)
        if why is not None:
            meant.setdefault(why, []).append(name)
        elif name not in b:
            wrong.append(f"{name}: only on this Mac")
        elif name not in a:
            wrong.append(f"{name}: only on the host")
        elif name.startswith("plugin "):
            newer.append(f"{name[len('plugin '):]} ({a[name]} here, {b[name]} there)")
        elif str(a[name]).startswith("#") or str(b[name]).startswith("#") or len(f"{a[name]}{b[name]}") > 160:
            wrong.append(f"{name}: another value on the host")
        else:
            wrong.append(f"{name}: {a[name] if a[name] != '' else 'ok'} here, {b[name] if b[name] != '' else 'ok'} "
                         "on the host")
    return Verdict(tuple(wrong), tuple((why, tuple(names)) for why, names in meant.items()), tuple(newer))


def lines(verdict, whole):
    """What to print; `whole` with what is meant to differ, else only that it is."""
    if verdict.wrong:
        out = [f"setup     {len(verdict.wrong)} difference{'' if len(verdict.wrong) == 1 else 's'} from this Mac's Claude Code that nothing explains:"]
        out += [f"  {line}" for line in verdict.wrong[:None if whole else SHOWN]]
        if not whole and len(verdict.wrong) > SHOWN:
            out.append(f"  and {len(verdict.wrong) - SHOWN} more (devcloud vm compare)")
    else:
        out = ["setup     a Claude Code session there loads what one on this Mac does"
               + (", but for what the profile means to differ" if verdict.meant else "")]
    if whole:
        out += [f"  meant     {why}: {', '.join(names)}" for why, names in verdict.meant]
        out += [f"  version   {line}" for line in verdict.newer]
    return out


def run(ctx, name):
    from . import adopt     # which imports context, and context this
    record = adopt.load(ctx, name)
    host = record.host if record else ctx.find(name).host
    verdict = judge(ctx.setup_here(), there(ctx, host), read(ctx.paths.profile))
    for line in lines(verdict, whole=True):
        ctx.say(line)
    return FAILED if verdict.wrong else 0
