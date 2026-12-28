"""What the client's commands share: their exit statuses and one error, this Mac's settings, who asks, and how a time
or a size is written."""

import datetime
import json
import os
import pathlib
import re
import time

# The tool's own endings, in a range no shell, signal or common tool uses, so that `run`'s status is the command's
# whenever it is not one of these.
REFUSED = 240       # nothing was submitted or changed: the request itself, the worktree, or the coordinator's no
UNREACHABLE = 241   # the coordinator did not answer: what became of the request is said, or that it isn't known
NO_STATUS = 242     # the job is over without a status of its command's: cancelled, lost, or ended over a limit
LEFT = 243          # the command that watched was stopped; the job goes on

NEXT = 'devcloud pool coordinator <ssh target>'


class ClientError(Exception):
    """Ends a command with `code`; the message is one or two sentences, the last saying what to do next."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Left(BaseException):
    """Ctrl-C, a SIGTERM or a closed output, raised where the client is."""


def settings_path():
    return pathlib.Path(os.environ.get("DEVCLOUD_POOL_FILE") or pathlib.Path.home() / ".config/devcloud/pool.json")


def settings():
    """(url, token) of the pool this Mac submits to."""
    path = settings_path()
    try:
        held = json.loads(path.read_text())
        return held["url"], held["token"]
    except FileNotFoundError:
        raise ClientError(REFUSED, f"this machine is not set up for a pool (no {path}). Set it up with: {NEXT}") from None
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ClientError(REFUSED, f"{path} can't be used ({type(error).__name__}: {error}). "
                                   f"Write it anew with: {NEXT}") from None


def cache():
    """Where the client keeps what it can make again."""
    return pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache") / "devcloud/pool"


def pending(key):
    """Where a submission is kept that got no answer. While it is, so is the store with its source (snapshot.py)."""
    return cache() / "pending" / f"{key}.json"


def session():
    """Who asks: `alias#short` of the calling session, its short id, or the user. The alias is read from sminos's own
    file, since asking its CLI would cost another program's start on every submission."""
    given = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", given):
        return os.environ.get("USER", "")
    home = os.environ.get("SMINOS_HOME") or os.path.expanduser("~/.claude/sminos")
    try:
        with open(os.path.join(home, f"{given}.json")) as f:
            alias = json.load(f).get("alias")
    except (OSError, ValueError, AttributeError):
        alias = None
    return f"{alias}#{given[:8]}" if isinstance(alias, str) and alias else given[:8]


def project_of(url):
    """owner/repo of git@host:owner/repo.git, ssh://…, https://… or a path; None of anything else. Only the path is looked
    at: a password can stand before it and a token behind it, and a project's name goes out with every job."""
    url = url.strip()
    _, sign, rest = url.partition("://")
    if sign:
        path = re.split(r"[?#]", rest)[0].partition("/")[2]
    else:       # as git reads one: a colon before the first slash ends the host's name
        scp = re.match(r"(?:[^/@]*@)?(?:\[[^\]]*\]|[^/:]*):(.*)", url)
        path = scp.group(1) if scp else url
    pair = path.strip("/").removesuffix(".git").split("/")[-2:]
    return "/".join(pair) if len(pair) == 2 and all(re.fullmatch(r"(?!\.+$)[\w.~+-]+", name) for name in pair) else None


# --- words -----------------------------------------------------------------------------------------------------------

UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def seconds(text):
    """`90s`, `20m`, `1h30m`, `2d`."""
    parts = re.findall(r"(\d+(?:\.\d+)?)([smhd])", text)
    if not parts or "".join(a + b for a, b in parts) != text or not (total := sum(float(a) * UNITS[b] for a, b in parts)):
        raise ClientError(REFUSED, f"{text!r} is not a duration: write it as 90s, 20m, 1h30m or 2d")
    return int(total) or 1


def span(value):
    """A length of time, two units at most: 4s, 2m10s, 1h05m, 3d4h."""
    value = max(0, value)
    if value < 10:
        return f"{value:.1f}s".replace(".0s", "s")
    value = round(value)
    if value < 60:
        return f"{value}s"
    if value < 3600:
        return f"{value // 60}m{value % 60:02d}s" if value % 60 else f"{value // 60}m"
    if value < 86400:
        return f"{value // 3600}h{value % 3600 // 60:02d}m"
    return f"{value // 86400}d{value % 86400 // 3600}h"


def clock(at, now=None):
    """A moment ahead or behind, in this machine's time: 14:05, and the day where it is not today's."""
    then, today = datetime.datetime.fromtimestamp(at), datetime.datetime.fromtimestamp(now or time.time())
    return then.strftime("%H:%M" if then.date() == today.date() else "%a %H:%M" if abs(at - today.timestamp()) < 6 * 86400
                         else "%Y-%m-%d %H:%M")


def number(value):
    """8, 5.2, 0.4: a figure without decimals that say nothing."""
    return "?" if value is None else f"{value:.0f}" if value >= 100 or value == int(value) else f"{value:.1f}"


def size(count):
    return f"{count / 1e9:.1f} GB" if count >= 1e9 else f"{count / 1e6:.1f} MB" if count >= 1e6 else \
        f"{count / 1e3:.0f} kB" if count >= 1000 else f"{count} bytes"


def short(text, width):
    """One line of `text`, at most `width` long."""
    text = " ".join(text.split())
    return text if len(text) <= width else text[:width - 1] + "…"


def table(rows, indent=""):
    """`rows` in columns; the last is not padded."""
    widths = [max(len(row[n]) for row in rows) for n in range(len(rows[0]) - 1)] if rows else []
    return "".join(indent + "  ".join([*(cell.ljust(width) for cell, width in zip(row, widths)), row[-1]]).rstrip() + "\n"
                   for row in rows)


SIGNS = {"USD": "$", "EUR": "€"}


def money(cost):
    """$41.20, or `$41.20 and €3.10`: currencies are not converted. Nothing where no price is known."""
    said = []
    for currency, amount in sorted(cost.items(), key=lambda c: -c[1]):
        amount = f"{amount:,.0f}" if amount >= 1000 else f"{amount:.2f}"
        said.append(SIGNS[currency] + amount if currency in SIGNS else f"{amount} {currency}")
    return " and ".join(said)
