#!/usr/bin/env python3
"""sminos_move_link — the way from one end of a move to the other: ssh, and
the one script it runs there (D2 of
docs/doperpowers/specs/2026-12-26-session-move-design.md). Imports nothing of
sminos.py.

`Link(host).call(verb, obj)` runs `$SMINOS_HOME/moves/far <verb>` at the
other machine, `obj` as JSON on its standard input, and gives back the one
JSON object it printed. That script is written there by the machine's own
`sminos daemon run` (sminos_move_journal.write_far) with its interpreter, PATH
and home, since a shell opened by ssh finds neither a new enough Python nor
`claude`. The answers a caller must tell apart are exceptions:

- `NoRoute`: ssh did not get there, or the connection was lost, so whether
  the verb ran is unknown. Every far verb can be repeated; `call` does so
  `tries` times itself.
- `NoFar`: the machine answered and has no such script: an older sminos, or
  no daemon has run there.
- `Refused` (sminos_move_journal's): the verb's own refusal, its sentence.
- `Broken`: anything else in place of an answer.

`send(op, name, folder)` puts a folder at the other end's move folder, whole
or not at all: a tar with its length and digest ahead of it, taken apart
beside its place and renamed there. `carry` hands on what a program of this machine
keeps for the session (sminos_move_carriers), which touches no disk on the way.

One connection a host is kept for all of a move's calls (ControlMaster), its
socket in `moves/`, or for a home too deep for a Unix socket's name in a folder
of this user's in `/tmp` (`short`): a call costs a second over it, a new
connection to a machine short of memory was measured at 15 to 96. `afresh`
gives it up where it stands still, which it does without ending.
`SMINOS_MOVE_SSH` names a program run in ssh's place (tests), with the
host and the command as its last two arguments.

**Which ssh name reaches a machine** is nothing sminos knows: `reach` tries
the name given, the one that worked last (`moves/hosts.json`, by machine
ref) and the machine's enrolled name, and takes the first behind which the
wanted ref answers. The other way, `back` has the other end do the same with
the names this machine offers for itself (`own_names`).
"""
import contextlib
import hashlib
import json
import os
import shlex
import stat
import subprocess
import sys
import tarfile
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos_move_carriers as K  # noqa: E402
import sminos_move_journal as J  # noqa: E402
from sminos_move_process import Refused  # noqa: E402,F401 — a caller's `link.Refused`

FAR = '"${SMINOS_HOME:-${DAEMON_HOME:-$HOME/.claude/sminos}}"/moves/far'
CONNECT = 150         # seconds for a new connection (96 were measured to a machine at load 380, and 1 for a call over the kept one)
SOCKET_MAX = 103      # a Unix socket's name on macOS
MARK = "sminos-move: "    # ahead of the answer's line, so that a login shell's own words are not taken for it


class NoRoute(Exception):
    """The other machine was not reached, or was lost on the way."""


class NoFar(Exception):
    """The other machine has no far script."""


class Broken(Exception):
    """The other machine's answer is none."""


def short():
    """A folder for the sockets of a home whose path is too long for them, this user's alone; "" where that is not sure."""
    d = "/tmp/sminos-move-%d" % os.getuid()
    with contextlib.suppress(OSError):
        with contextlib.suppress(FileExistsError):
            os.mkdir(d, 0o700)
        st = os.lstat(d)
        if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077:
            return d
    return ""


class Link:
    def __init__(self, host, connect=CONNECT):
        if not host or host.startswith("-") or any(c.isspace() for c in host):
            raise Refused("%r is no ssh host" % (host,))
        self.host, self.connect, self.machine = host, connect, ""

    def argv(self, command):
        """The ssh command line that runs `command` (one string, for the shell there) over the kept connection."""
        stand_in = os.environ.get("SMINOS_MOVE_SSH")
        if stand_in:
            return [stand_in, self.host, command]
        options = ["BatchMode=yes", "ConnectTimeout=%d" % self.connect, "ServerAliveInterval=10",
                   "ServerAliveCountMax=6"]
        folder = J.folder() if len(J.folder()) + 4 + 40 + 17 <= SOCKET_MAX else short()   # %C is 40 characters; ssh first binds a name 17 longer
        if folder:
            options += ["ControlMaster=auto", "ControlPath=" + os.path.join(folder, "cm-%C"), "ControlPersist=600"]
        return ["ssh"] + [x for o in options for x in ("-o", o)] + ["--", self.host, command]

    def afresh(self):
        """The next call opens a connection of its own: the kept one takes no more, and what runs over it runs on."""
        argv = self.argv("")
        if any(x.startswith("ControlPath=") for x in argv):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                subprocess.run([*argv[:argv.index("--")], "-O", "stop", "--", self.host], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)

    def _run(self, verb, args, stdin, timeout):
        """`stdin`: a file, bytes, or None."""
        os.makedirs(J.folder(), mode=0o700, exist_ok=True)
        command = " ".join([FAR, shlex.quote(verb)] + [shlex.quote(a) for a in args])
        try:
            given = {"input": stdin} if isinstance(stdin, bytes) else {"stdin": stdin if stdin is not None else subprocess.DEVNULL}
            p = subprocess.run(self.argv(command), **given,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise NoRoute("%s did not answer within %d s" % (self.host, timeout))
        except OSError as e:
            raise NoRoute("ssh could not be run: %s" % e)
        said = p.stderr.decode("utf-8", "replace").strip()
        for line in reversed(p.stdout.decode("utf-8", "replace").splitlines()):
            if line.startswith(MARK):
                try:
                    got = json.loads(line[len(MARK):])
                except ValueError:
                    break
                if isinstance(got, dict):
                    if "refused" in got:
                        raise Refused(str(got["refused"]))
                    return got
                break
        if p.returncode in (126, 127):
            raise NoFar("%s has no way in for a move: its sminos is older, or its daemon has not run" % self.host)
        if p.returncode == 255 or p.returncode < 0:
            raise NoRoute("%s was not reached by ssh: %s" % (self.host, said.splitlines()[-1] if said else
                                                             "the connection was lost"))
        raise Broken("%s gave no answer to %s (exit %d): %s" % (self.host, verb, p.returncode, said[-300:]))

    def call(self, verb, obj=None, timeout=60, tries=3):
        body = json.dumps(obj if obj is not None else {}, ensure_ascii=False).encode()
        for left in range(tries - 1, -1, -1):
            with tempfile.TemporaryFile() as f:
                f.write(body)
                f.seek(0)
                try:
                    return self._run(verb, [], f, timeout)
                except NoRoute:
                    if not left:
                        raise
            time.sleep(min(2.0, timeout / 10.0))

    def send(self, op, name, folder, timeout=600, tries=3):
        """`folder`'s contents at `<op>/<name>` over there, replacing what lay there."""
        with tempfile.TemporaryFile() as body:
            with tarfile.open(fileobj=body, mode="w") as tar:
                tar.add(folder, arcname=".")
            size = body.tell()
            body.seek(0)
            digest = hashlib.sha256()
            while chunk := body.read(1 << 20):
                digest.update(chunk)
            for left in range(tries - 1, -1, -1):
                body.seek(0)
                try:
                    return self._run("put", [op, name, str(size), digest.hexdigest()], body, timeout)
                except NoRoute:
                    if not left:
                        raise

    def carry(self, op, name, data, seconds):
        """The bytes given to the carrier `name` over there, which has `seconds` to take them in."""
        return self._run("carry", [op, name, "%.1f" % seconds], K.frame(data), self.connect + seconds)


def answer(obj):
    """Print a far verb's answer (sminos_move_far)."""
    sys.stdout.write(MARK + json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


# ------------------------------------------------------------ which name reaches a machine


def _hosts():
    return os.path.join(J.folder(), "hosts.json")


def known(ref):
    with contextlib.suppress(Refused):
        return str((J.get(_hosts()) or {}).get(ref) or "")
    return ""


def remember(ref, host):
    if known(ref) == host:
        return
    os.makedirs(J.folder(), mode=0o700, exist_ok=True)
    try:
        held = J.get(_hosts()) or {}
    except Refused:
        held = {}
    J.put(_hosts(), {**held, ref: host}, durable=False)


def reach(ref, candidates, connect=CONNECT, timeout=180, within=None):
    """(Link, its hello) of the first name behind which machine `ref` answers, remembered; NoRoute with what each
    name came to. NoFar, or a refusal, only when no name did better. `within`: past so many seconds no further name is tried."""
    tried, better, began = [], None, time.monotonic()
    for host in dict.fromkeys(h for h in [*candidates[:1], known(ref), *candidates[1:]] if h):
        if within is not None and tried and time.monotonic() - began > within:
            tried.append("%s was not tried any more" % host)
            continue
        link = Link(host, connect)
        try:
            hello = link.call("hello", {}, timeout=timeout, tries=1)
        except (NoFar, Refused) as e:
            better = better or e
            tried.append("%s: %s" % (host, e))
            continue
        except (NoRoute, Broken) as e:
            tried.append("%s: %s" % (host, e))
            continue
        if hello.get("ref") != ref:
            tried.append("%s is another machine (%s)" % (host, hello.get("machine") or "not enrolled"))
            continue
        remember(ref, host)
        link.machine = str(hello.get("machine") or "")
        return link, hello
    if better is not None:
        raise better
    raise NoRoute("; ".join(tried) or "no ssh name for it is known; name one with --ssh")


def own_names(machine):
    """The names this machine may be reached by, as it knows them: the enrolled name, its own host name, tailscale's."""
    names = [machine]

    def out(argv):
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               timeout=5)
            if p.returncode == 0:
                return p.stdout.decode("utf-8", "replace").strip()
        return ""
    if sys.platform == "darwin":
        local = out(["/usr/sbin/scutil", "--get", "LocalHostName"])
        names += [local + ".local"] if local else []
    else:
        names.append(os.uname().nodename)
    for tool in ("tailscale", "/Applications/Tailscale.app/Contents/MacOS/Tailscale"):
        with contextlib.suppress(ValueError, AttributeError, TypeError):
            me = json.loads(out([tool, "status", "--self", "--json"]))["Self"]
            names += [str(me.get("DNSName") or "").rstrip(".")] + [str(ip) for ip in me.get("TailscaleIPs") or []]
            break
    return [n for n in dict.fromkeys(names) if n]


def back(link, ref, machine, given="", timeout=300):
    """The ssh name by which the other end reaches this machine, "" when none does: it tries the name given, then
    those this machine offers. Asked once: it comes to an end by itself within that time, and one asked again after it
    begins with the first name again."""
    got = link.call("back", {"ref": ref, "candidates": [given, *own_names(machine)]}, timeout=timeout, tries=1)   # "": the one that worked last comes first
    return str(got.get("host") or "")


# ------------------------------------------------------------ this end of the other's `send` and `back`


def take_in(op, name, size, digest, stream):
    """The far half of send."""
    if J.read(op) is None:
        raise Refused("no move %s is known here" % op)
    if not name.isidentifier():
        raise Refused("%r is no folder of a move" % name)
    d = tempfile.mkdtemp(dir=files_of(op), prefix=".in-")
    try:
        body = os.path.join(d, "tar")
        seen, had = hashlib.sha256(), 0
        with open(body, "wb") as f:
            while had < size and (chunk := stream.read(min(1 << 20, size - had))):
                seen.update(chunk)
                had += len(chunk)
                f.write(chunk)
        if had != size or seen.hexdigest() != digest:
            raise Refused("%s arrived cut short (%d of %d bytes)" % (name, had, size))
        whole = os.path.join(d, name)
        os.mkdir(whole, 0o700)
        with tarfile.open(body) as tar:
            tar.extractall(whole, filter="data") if hasattr(tarfile, "data_filter") else tar.extractall(whole)
        place, old = J.files(op, name), os.path.join(d, "old")
        if os.path.exists(place):
            os.rename(place, old)
        os.rename(whole, place)
    finally:
        J.shutil.rmtree(d, ignore_errors=True)


def files_of(op):
    return os.path.dirname(J.files(op, "x"))


def reached_back(ref, candidates):
    """The far half of back."""
    client = (os.environ.get("SSH_CONNECTION") or "").split(" ")[0]
    try:
        link, _ = reach(ref, [*candidates, client], timeout=170, within=100)
    except (NoRoute, NoFar, Broken, Refused) as e:
        return {"host": "", "why": str(e)}
    return {"host": link.host}
