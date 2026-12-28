"""sminos_move_check — what `sminos move <thread> --to <machine> --check` looks
at and says (D10 of docs/doperpowers/specs/2026-12-26-session-move-design.md).

    run(session, to, link, parts, say=None, limit=120) the whole look, from the source; a report
    words(report)                                      the report as the verb prints it
    again(session, op, link, parts)                    what must still hold at the cut: refusals alone
    there(req)                                         the destination's answer (the far verb `facts`)

Nothing here changes either end. The report is JSON: `refusals` and
`warnings`, each `{"code", "text"}`; `differs`, finished sentences for the
notice the moved session reads; `cargo`; `facts`.

**A look that did not end is not a good one.** The looks run side by side,
each until the check's limit. One a move depends on (NEEDED) that failed, ran
out of time or whose part this sminos lacks is a refusal; any other is a
warning that says what was not looked at.

**No look runs what a person's ssh setup runs.** A connection by a host's
name can run a command first (`Match exec`, `ProxyCommand`), and such a
command may start a machine somebody pays for; `ssh -G` runs them too. So the
configuration is read here (`ssh_setup`), as ssh reads it but for those
commands, and a host is tried (`try_host`) with the options found spelled out
and no configuration at all. One whose setup runs a command is said not to
have been tried. A try accepts no new host key and writes no known one.

**What the session leaned on** is read from its own calls (`used`): each Bash
command of main and its subagents, the newest first, within SCAN_S. Of a
command only what the shell here runs counts (`bare`): text in quotes, a here
document's body and a comment are left out, so a host reached from another
host is not taken for one reached from here.
"""

import concurrent.futures
import contextlib
import datetime
import fnmatch
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import sminos  # noqa: E402
import sminos_move_machine as machine  # noqa: E402
import sminos_move_wire as wire  # noqa: E402

LIMIT = 400.0            # the whole check, a trial start at a busy machine and its end included (sminos_move_gate.PROVE_S)
TRIAL_TAKEN = 30.0       # for that machine's daemon to take the trial up
HELD_S = 900.0           # how long a trial that held says so of the next session like it: who looks first and then moves
                         # does not wait for a second one
SCAN_S = 15.0            # reading the session's own calls
SCAN_BYTES = 4 << 30     # and at most this much of them
AGAIN_S = 90.0           # at the cut, beside the coming to rest: no answer calls the move off, and a machine short of
                         # memory was measured to take over 30 s for one, more than once
SKEW_WARN, SKEW_REFUSE = 5.0, 60.0
GB = 10 ** 9
DISK_LEFT = 5 * GB       # what stays free there after the cargo, or a tenth of a disk smaller than 50 GB
DISK_LEFT_AGAIN = 2 * GB
RECENT_S = 7 * 86400     # a host or tool last used before that is no loss to name
FIRST_S, GIT_S = 10.0, 70.0   # git asked for a word, again and twice as long each time, in all: a machine at load 500 may take longer than the first
GIT = (2, 36)            # `worktree list -z`, which finding the session's worktrees rests on
SYSTEMS_OWN = ("/bin/", "/usr/bin/", "/sbin/", "/usr/sbin/")
LISTED = 8
ASKED = 200              # names of one kind sent to the other end
# The looks a move depends on, by what a person would call them.
NEEDED = {
    "home": "what sminos holds of the session",
    "rest": "what the session is doing",
    "there": "what the other machine is",
    "home_there": "what sminos at the other machine is",
    "cargo": "what would come along",
    "gate": "the trial start at the other machine",
    "git_there": "the git of the other machine",
}
# What the other machine is asked of itself, before the move and again at the cut. The questions are what its answer is held against
# (judge_answers): one that has none refuses, but for ONLY_SAID's.
ASKED_FIRST = ("identity", "move_v", "sminos", "claude", "signed_in", "settings", "config", "daemon", "ends_with_login", "policy", "disk", "memory",
               "sessions", "plugins", "route", "models", "mcp", "system", "shell")   # and git, where the session has a repository (run)
ASKED_AT_THE_CUT = ("settings", "policy", "disk", "daemon", "route", "models")
CALLED = {"identity": "its name", "move_v": "how its sminos moves sessions", "route": "its model route", "models": "whether a model answers there",
          "signed_in": "whether Claude Code is signed in", "ends_with_login": "whether its daemon outlives a login", "trust": "whether it trusts a folder", "disk": "how full a disk is",
          "set_up": "whether a repository is set up", "exist": "what is there already", "gh": "whether `gh` is signed in",
          "git": "which git it has"}
NONE_SAYS = ("signed_in", "ends_with_login", "gh")   # an answer: it cannot be told there, or there is no such thing
ONLY_SAID = {
    **dict.fromkeys(("sminos", "claude", "signed_in"), "the trial start there needs a session that comes up, and `move_v` says whether the two sminos fit"),
    **dict.fromkeys(("memory", "sessions", "plugins", "mcp", "set_up", "exist", "tools", "hosts", "secrets", "mounts", "gh"),
                    "whatever the answer, it is only said: what the session would miss there, or how busy it is"),
}
OPTIONAL = {
    "running": "which background commands of the session run",
    "used": "the machines and tools it uses",
    "kept": "what other programs here keep for it",
    "own_models": "which models this machine offers",
    "leaned": "which of the machines and tools it uses are there",
    "held": "which of its folders with something compiled in them are there already",
}


class Missing(Exception):
    """A part of the move this sminos does not have."""


class Late(Exception):
    """A look another one waits for did not end in time."""


# ------------------------------------------------------------------ the looks


class Looks:
    """The looks, each on a thread of its own, none waited for past the
    deadline. A look that needs another's answer asks for it (`value`)."""

    def __init__(self, limit, say=None):
        self.deadline = time.monotonic() + limit
        self.say = say or (lambda line: None)
        self.held, self.took = {}, {}   # name → (its future, when it began); name → when it ended

    def start(self, name, fn):
        fut = concurrent.futures.Future()
        self.held[name] = (fut, time.monotonic())
        fut.add_done_callback(lambda _: self.took.__setitem__(name, time.monotonic()))

        def go():
            try:
                fut.set_result(fn())
            except BaseException as e:  # noqa: BLE001 — a verb's SystemExit is an answer here too
                fut.set_exception(e if isinstance(e, Exception) else RuntimeError(str(e) or type(e).__name__))
        threading.Thread(target=go, name="move-check-" + name, daemon=True).start()

    def left(self):
        return max(0.0, self.deadline - time.monotonic())

    def under_way(self):
        """What is still looked at, by the names a person would call them."""
        return [what for name, what in {**NEEDED, **OPTIONAL}.items() if name in self.held and not self.held[name][0].done()]

    def value(self, name):
        try:
            return self.held[name][0].result(timeout=self.left())
        except concurrent.futures.TimeoutError:
            raise Late(name) from None

    def settle(self):
        """{name: ("ok", value, seconds) | ("failed", sentence, seconds) | ("missing", part) | ("late",)}."""
        out = {}
        for name, (fut, began) in self.held.items():
            try:
                got = ("ok", self.value(name))
            except Late:
                got = ("late",)
            except (Missing, NotImplementedError) as e:
                got = ("missing", str(e) or name)
            except Exception as e:  # noqa: BLE001 — each look's failure is its own
                got = ("failed", sentence(e))
            out[name] = got
            self.say("%s: %s (%.0f s)" % ({**NEEDED, **OPTIONAL}.get(name, name),
                                          {"ok": "looked at", "late": "not finished", "missing": "missing",
                                           "failed": "failed"}[got[0]], self.took.get(name, time.monotonic()) - began))
        return out


def sentence(e):
    """An exception as a person reads it: a part's own words, or the error's."""
    text = " ".join(str(e).split())
    if type(e).__name__ in ("Refused", "NoRoute", "NoFar", "Broken", "LinkLost", "RuntimeError") and text:
        return text
    return "%s%s" % (type(e).__name__, ": " + text if text else "")


def part_of(parts, name, verb):
    fn = getattr(getattr(parts, name, None), verb, None)
    if not callable(fn):
        raise Missing("%s.%s" % (name, verb))
    return fn


# ------------------------------------------------------------------ this end


def here(session):
    """What this machine holds of the session, read at once: its name, its
    engine's version, folders, options and memory, and where its transcript is."""
    rec = sminos.running_now(session) or {}
    row = sminos.wake_module().row_of(session) or {}
    path = sminos.transcript_path(session)
    dirs = [d for d in (rec.get("cwd"), row.get("worktreePath"), row.get("cwd")) if isinstance(d, str) and d]
    return {
        "name": str(rec.get("name") or row.get("name") or session[:8]),
        "machine": sminos.host_name(),
        "version": str(rec.get("version") or row.get("cliVersion") or ""),
        "pid": rec.get("pid"),
        "rss": rss_of([rec["pid"]]) if rec.get("pid") else 0,
        "transcript": path,
        "dirs": list(dict.fromkeys(dirs)),
        "home": sminos.home_dir(),
        "uid": os.getuid(),
        "context": context_size(path),
    }


def context_size(path, tail=4 << 20):
    """The tokens of main's last model request, 0 when the transcript's end holds none."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - tail))
            lines = f.read().split(b"\n")
    except OSError:
        return 0
    for line in reversed(lines):
        if b'"usage"' not in line or b'"assistant"' not in line:
            continue
        try:
            row = json.loads(line)
            u = row["message"]["usage"]
        except (ValueError, KeyError, TypeError):
            continue
        n = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if n and not row.get("isSidechain"):
            return n
    return 0


def trust_places(dirs):
    """([{path, top, main}] of the folders Claude Code must trust: a worktree
    is trusted through its main checkout too, and nothing above its own top is;
    whether one of them is in a repository, which is so too where git could not say that it is in none)."""
    out, in_git = [], False
    for d in dirs:
        top = main = ""
        if os.path.isdir(d):
            code, text, err = (None, "", "") if sminos.git_refused(d) else run_longer(
                ["git", "-C", d, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir"], GIT_S, env={**os.environ, "LC_ALL": "C"})
            lines = text.splitlines() if code == 0 else []
            if len(lines) == 2:
                top = lines[0]
                main = os.path.dirname(lines[1]) if os.path.basename(lines[1]) == ".git" else ""
            in_git = in_git or "not a git repository" not in err
        out.append({"path": d, "top": top, "main": main})
    return out, in_git


# ------------------------------------------------------------------ what the session leaned on

_WRAPS = frozenset("sudo nohup exec command time env setsid caffeinate nice timeout gtimeout xargs stdbuf".split())
_BUILTIN = frozenset("""cd echo printf test true false set unset export read local return exit wait kill trap shift
    source eval let declare typeset if then else elif fi for while until do done case esac in function select break
    continue pwd alias type hash ulimit umask jobs fg bg disown shopt getopts mapfile readarray break times""".split())
_OPENS = frozenset("! if then else elif do while until".split())
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*")
_ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n.*?(?:\n[\t ]*\2(?=\n|\)|$)|\Z)", re.S)
_HOST = re.compile(r"(?:([A-Za-z0-9_.-]+)@)?([A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9])?)")
_REMOTE_PATH = re.compile(r"(?:([A-Za-z0-9_.-]+)@)?([A-Za-z0-9][A-Za-z0-9_.-]*):(?!//)")
_SSH_VALUE = frozenset("BbcDEeFIiJLlmOoPpQRSWw")   # ssh's options that take a value
_SECRET = re.compile(r"claude-secrets/(?:[\w.-]+/)*([A-Za-z_][A-Za-z0-9_]{2,})")
_MOUNT = re.compile(r"(?<![\w.*])/(?:Volumes|mnt|media)/[^\s'\"/;|&)]+")


def bare(cmd):
    """The words of a command that this shell itself runs: quoted text, here
    documents and comments gone (a word they stood for is `?`), a command
    substitution kept as a line of its own, wherever it stands."""
    cmd = _HEREDOC.sub("\n", cmd)
    out, stack, i, n = [], [], 0, len(cmd)   # stack: "q" in double quotes, "(" in a parenthesis
    while i < n:
        c = cmd[i]
        quoted = bool(stack) and stack[-1] == "q"
        if c == "\\" and i + 1 < n:
            if not quoted:
                out.append(" " if cmd[i + 1] == "\n" else cmd[i + 1])
            i += 2
            continue
        if cmd.startswith("$((", i) and not quoted:
            end = cmd.find("))", i)
            out.append("?")
            i = end + 2 if end >= 0 else n
            continue
        if cmd.startswith("$(", i):
            stack.append("(")
            out.append("\n")
            i += 2
            continue
        if c == '"':
            if quoted:
                stack.pop()
            else:
                stack.append("q")
                out.append("?")
            i += 1
            continue
        if quoted:
            i += 1
            continue
        if c == "'":
            end = cmd.find("'", i + 1)
            out.append("?")
            i = end + 1 if end >= 0 else n
            continue
        if c == "#" and (i == 0 or cmd[i - 1] in " \t\n;"):
            end = cmd.find("\n", i)
            i = end if end >= 0 else n
            continue
        if c == "(":
            stack.append("(")
            out.append("\n")
        elif c == ")":
            if stack and stack[-1] == "(":
                stack.pop()
            out.append("\n")
        else:
            out.append("\n" if c in ";|&`{}" else c)
        i += 1
    return "".join(out)


def read_command(cmd):
    """(programs, hosts, secrets, mounts) one Bash command names: each program
    the shell runs, `(user, host)` of each ssh, scp, sftp or rsync."""
    programs, hosts = [], []
    for part in bare(cmd[:20000]).split("\n"):
        words = part.split()
        wrapped = False
        while words and (_ASSIGN.match(words[0]) or words[0] in _OPENS or words[0] in _WRAPS
                         or (wrapped and (words[0].startswith("-") or re.fullmatch(r"[\d.]+[smhd]?", words[0])))):
            wrapped = wrapped or words[0] in _WRAPS
            words = words[1:]
        if not words or not _NAME.fullmatch(words[0]):
            continue
        name = words[0]
        if name not in _BUILTIN:
            programs.append(name)
        if name in ("ssh", "sftp"):
            host = ssh_target(words[1:])
            if host:
                hosts.append(host)
        elif name in ("scp", "rsync"):
            hosts += [(m.group(1) or "", m.group(2)) for w in words[1:] if (m := _REMOTE_PATH.match(w))]
    return programs, hosts, _SECRET.findall(cmd) if "claude-secrets/" in cmd else [], \
        _MOUNT.findall(cmd) if ("/Volumes/" in cmd or "/mnt/" in cmd or "/media/" in cmd) else []


def ssh_target(words):
    """(user, host) of an ssh command's words, None when it names none plainly."""
    user, i = "", 0
    while i < len(words):
        w = words[i]
        if w == "--":
            i += 1
            break
        if not w.startswith("-") or w == "-":
            break
        # A cluster of flags, the last of which may take a value, in the word or the next.
        at = next((k for k, ch in enumerate(w[1:], 1) if ch in _SSH_VALUE), None)
        if at is not None:
            value = w[at + 1:] or (words[i + 1] if i + 1 < len(words) else "")
            if w[at] == "l":
                user = value
            if not w[at + 1:]:
                i += 1
        i += 1
    m = _HOST.fullmatch(words[i]) if i < len(words) else None
    return (m.group(1) or user, m.group(2)) if m else None


MODEL = re.compile(rb'"message":\{"model":"([^"\\]+)"')   # as the engine's rows have it (2.1.358)


def newest_lines(path, until, budget, wanted, block=8 << 20, models=None):
    """The lines of a file holding any of `wanted`, from its end backwards in
    blocks: (lines, bytes read, whether all of it was read). `models` is given
    {a model's name: the newest line it wrote}."""
    found, read, tail = [], 0, b""
    with open(path, "rb") as f:
        pos = f.seek(0, os.SEEK_END)
        while pos > 0:
            if time.monotonic() > until or read >= budget:
                return found, read, False
            size = min(block, pos)
            pos -= size
            f.seek(pos)
            data = f.read(size) + tail
            read += size
            if pos > 0:
                cut = data.find(b"\n")
                if cut < 0:
                    tail = data
                    continue
                tail, data = data[:cut + 1], data[cut + 1:]
            if models is not None:
                last = {m.group(1): m.start() for m in MODEL.finditer(data)}
                for name, at in last.items():
                    end = data.find(b"\n", at)
                    models.setdefault(name, data[data.rfind(b"\n", 0, at) + 1:len(data) if end < 0 else end])
            for want in wanted:
                at = data.find(want)
                while at >= 0:
                    start, end = data.rfind(b"\n", 0, at) + 1, data.find(b"\n", at)
                    end = len(data) if end < 0 else end
                    found.append(data[start:end])
                    at = data.find(want, end)
    return found, read, True


def used(session, seconds=SCAN_S, transcript=None):
    """What the session's own calls used, the newest first: `programs`,
    `hosts`, `secrets`, `mounts`, `mcp` and `models`, each {name: [times, last used]},
    with `read` of `total` bytes and whether that was the `whole`."""
    until = time.monotonic() + seconds
    main = sminos.transcript_path(session) if transcript is None else transcript
    files = [main] if main else []
    sub = []
    for base, _, names in os.walk(os.path.join(main[:-len(".jsonl")], "subagents")) if main else ():
        for n in names:
            if n.endswith(".jsonl"):
                p = os.path.join(base, n)
                try:
                    st = os.stat(p)   # through a link: an older session's agents the copy goes on using
                except OSError:
                    continue
                sub.append((st.st_mtime, st.st_size, p))
    sub.sort(reverse=True)
    sizes = {p: s for _, s, p in sub}
    if main:
        sizes[main] = os.path.getsize(main)
    out = {k: {} for k in ("programs", "hosts", "secrets", "mounts", "mcp", "models")}
    seen, read, commands, whole = set(), 0, 0, True

    def note(kind, name, at):
        got = out[kind].setdefault(name, [0, 0.0])
        got[0] += 1
        got[1] = max(got[1], at)

    for i, path in enumerate(files + [p for _, _, p in sub]):
        if time.monotonic() > until or read >= SCAN_BYTES:
            whole = False
            break
        # Main's share is half of the bound, so that a long main conversation does not hide its agents.
        budget = SCAN_BYTES // 2 if i == 0 else SCAN_BYTES - read
        bound = min(until, time.monotonic() + seconds / 2) if i == 0 else until
        spoke = {}
        try:
            lines, n, all_of_it = newest_lines(path, bound, budget, (b'"name":"Bash"', b'"name":"mcp__'), models=spoke)
        except OSError:
            whole = False
            continue
        read += n
        whole = whole and all_of_it
        for name, line in spoke.items():
            with contextlib.suppress(ValueError, UnicodeDecodeError, AttributeError):
                if name != b"<synthetic>":   # the engine's own words, no model's
                    note("models", name.decode(), stamp(json.loads(line).get("timestamp")))
        for line in lines:
            try:
                row = json.loads(line)
                content = row["message"]["content"]
            except (ValueError, KeyError, TypeError):
                continue
            at = stamp(row.get("timestamp"))
            for block in content if isinstance(content, list) else ():
                if not isinstance(block, dict) or block.get("type") != "tool_use" or block.get("id") in seen:
                    continue
                seen.add(block.get("id"))
                name = str(block.get("name") or "")
                if name.startswith("mcp__"):
                    note("mcp", name.split("__")[1], at)
                    continue
                cmd = (block.get("input") or {}).get("command")
                if name != "Bash" or not isinstance(cmd, str):
                    continue
                commands += 1
                programs, hosts, secrets, mounts = read_command(cmd)
                for x in set(programs):
                    note("programs", x, at)
                for user, host in set(hosts):
                    note("hosts", (user + "@" if user else "") + host, at)
                for x in set(secrets):
                    note("secrets", x, at)
                for x in set(mounts):
                    note("mounts", x, at)
    return {**out, "commands": commands, "read": read, "total": sum(sizes.values()), "whole": whole}


def stamp(text):
    try:
        return datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def written_so(path):
    """Whether that file's name stands on the disk as it is written here: a Mac's disk finds `head` for the HEAD of a git command."""
    try:
        return os.path.basename(path) in os.listdir(os.path.dirname(path))
    except OSError:
        return True


def leaned_on(use, now=None):
    """What of `used` is worth asking the other machine for: used in the last
    week, programs found here and used twice or more, git and gh at the first use.
    `own`: those of them that came with this system."""
    now = time.time() if now is None else now
    recent = {k: sorted((n for n, (_, at) in use[k].items() if now - at < RECENT_S), key=lambda n: -use[k][n][0])
              for k in ("programs", "hosts", "secrets", "mounts", "mcp", "models")}
    path = shell_path()
    tools, own, first = [], [], [n for n in ("git", "gh") if n in recent["programs"]]
    for n in first + [n for n in recent["programs"] if n not in first and use["programs"][n][0] > 1]:
        at = shutil.which(n, path=path)
        if at and "/plugins/" not in at and written_so(at):
            tools.append(n)
            if sys.platform == "darwin" and at.startswith(SYSTEMS_OWN):   # on Linux what a person installs is there too
                own.append(n)
    mounted = mounts_here()
    return {
        "tools": tools[:ASKED],
        "hosts": [h for h in recent["hosts"] if h.rpartition("@")[2] not in ("localhost", "127.0.0.1")][:ASKED],
        "secrets": [k for k in recent["secrets"] if secret_here(k)][:ASKED],
        "mounts": [m for m in recent["mounts"] if m in mounted][:ASKED],
        "mcp": recent["mcp"][:ASKED],
        "own": own,
        "models": recent["models"],
    }


# ------------------------------------------------------------------ ssh, without running what its setup runs


def ssh_setup(alias, path=None, system="/etc/ssh/ssh_config"):
    """What ssh's configuration on this machine says of a host, read without
    running anything: {named, options, runs}. `named`: a `Host` or `Match`
    pattern other than a bare `*` names it; `runs`: connecting runs a command
    (`Match exec`, `ProxyCommand`, `KnownHostsCommand`) or goes through a host
    that must be looked up the same way."""
    out = {"named": False, "options": {}, "runs": False}
    options = out["options"]

    def matches(patterns, value):
        hit = False
        for p in patterns:
            if p.startswith("!"):
                if fnmatch.fnmatchcase(value, p[1:]):
                    return False
            elif fnmatch.fnmatchcase(value, p):
                hit = True
        return hit

    def names(patterns):
        return any(p.strip("*") and not p.startswith("!") and fnmatch.fnmatchcase(alias, p) for p in patterns)

    def match(words):
        """(whether the block may apply, whether that turns on a command)."""
        asks, i = False, 0
        while i < len(words):
            key = words[i].lower()
            negated, key = key.startswith("!"), key.lstrip("!")
            if key in ("all", "canonical", "final"):
                i += 1
                if key != "all" and not negated:
                    return False, False
                continue
            value = words[i + 1] if i + 1 < len(words) else ""
            i += 2
            if key == "exec":
                asks = True
            elif key in ("host", "originalhost"):
                target = alias if key == "originalhost" else options.get("hostname", alias)
                if matches(value.split(","), target) == negated:
                    return False, False
                if not negated and names(value.split(",")):
                    out["named"] = True
            elif key == "localuser":
                if matches(value.split(","), os.environ.get("USER", "")) == negated:
                    return False, False
            else:   # user, localnetwork, tagged, version …: rare, and not told here
                return False, False
        return True, asks

    def read(file, depth, active):
        try:
            with open(file, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            return
        for line in lines:
            m = re.match(r"\s*([A-Za-z]+)(?:\s*=\s*|\s+)(.*?)\s*$", line)
            if not m or line.lstrip().startswith("#"):
                continue
            key, value = m.group(1).lower(), m.group(2)
            words = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', value)]
            if key == "host":
                active = matches(words, alias)
                if active and names(words):
                    out["named"] = True
            elif key == "match":
                active, asks = match(words)
                if active and asks:
                    out["runs"] = True
                    active = False   # what it sets holds only as its command answers
            elif not active:
                continue
            elif key == "include" and depth < 16:
                for w in words:
                    w = os.path.expanduser(w)
                    w = w if os.path.isabs(w) else os.path.join(sminos.home_dir(), ".ssh", w)
                    for name in sorted(glob.glob(w)):
                        read(name, depth + 1, active)
            elif key in ("identityfile", "certificatefile"):
                options.setdefault(key, []).append(value.strip('"'))
            else:
                options.setdefault(key, value.strip('"'))

    read(path or os.path.join(sminos.home_dir(), ".ssh", "config"), 0, True)
    if path is None:
        read(system, 0, True)
    if any(str(options.get(k, "none")).lower() != "none" for k in ("proxycommand", "proxyjump", "knownhostscommand")):
        out["runs"] = True
    return out


_SSH_KEPT = {"hostname": "HostName", "port": "Port", "user": "User", "identitiesonly": "IdentitiesOnly",
             "identityagent": "IdentityAgent", "hostkeyalias": "HostKeyAlias",
             "userknownhostsfile": "UserKnownHostsFile", "globalknownhostsfile": "GlobalKnownHostsFile",
             "hostkeyalgorithms": "HostKeyAlgorithms",
             "pubkeyacceptedalgorithms": "PubkeyAcceptedAlgorithms", "addressfamily": "AddressFamily",
             "kexalgorithms": "KexAlgorithms", "ciphers": "Ciphers", "macs": "MACs"}


def try_host(name, setup=ssh_setup, timeout=12):
    """How this machine reaches `[user@]host`, as {"state", "named"}: `ok`;
    `command` (its setup runs one: not tried); `unknown` (the name leads
    nowhere); `self` (it is this machine); `key` (it takes no key of this machine); `new` (its host key is
    not known here, so a session's ssh would stop at the question); `silent`."""
    user, _, host = name.rpartition("@")
    got = setup(host)
    options, named = got["options"], got["named"]
    if got["runs"]:
        return {"state": "command", "named": named}
    if is_here((options.get("hostname") or host).replace("%h", host)):
        return {"state": "self", "named": named}
    argv = ["ssh", "-F", "none", "-T", "-x", "-a"]
    for o in ("BatchMode=yes", "ConnectTimeout=5", "ConnectionAttempts=1", "StrictHostKeyChecking=yes",
              "UpdateHostKeys=no", "ControlPath=none", "ClearAllForwardings=yes"):
        argv += ["-o", o]
    for key, word in _SSH_KEPT.items():
        value = options.get(key)
        if key == "user" and user:
            value = user
        if key == "hostname" and value:
            value = value.replace("%h", host)
        if value:
            argv += ["-o", "%s=%s" % (word, value)]
    for key, word in (("identityfile", "IdentityFile"), ("certificatefile", "CertificateFile")):
        for value in options.get(key, ()):
            argv += ["-o", "%s=%s" % (word, value)]
    code, _, err = run_quiet(argv + ["--", host, "true"], timeout)
    if code != 255 and code is not None:
        return {"state": "ok", "named": named}
    low = err.lower()
    if "could not resolve" in low:
        state = "unknown"
    elif "host key verification failed" in low or "no matching host key" in low or "host key is known" in low:
        state = "ok" if options.get("stricthostkeychecking", "").lower() in ("accept-new", "no", "off") else "new"
    elif "permission denied" in low or "too many authentication" in low:
        state = "key"
    else:
        state = "silent"
    return {"state": state, "named": named}


def is_here(host):
    """Whether a host name's address is one of this machine's: an address of another cannot be bound."""
    try:
        found = socket.getaddrinfo(host, 22, type=socket.SOCK_DGRAM)
    except (OSError, UnicodeError):
        return False
    for family, kind, proto, _, addr in found[:4]:
        try:
            with socket.socket(family, kind, proto) as s:
                s.bind((addr[0], 0, *addr[2:]))
                return True
        except OSError:
            continue
    return False


def try_hosts(names, timeout=12):
    return dict(zip(names, each(lambda n: try_host(n, timeout=timeout), names, 24)))


def each(fn, items, workers):
    """fn of each item, `workers` at a time, on threads a process that ends does not wait for (a pool's it does)."""
    out, left, lock = [None] * len(items), iter(list(enumerate(items))), threading.Lock()

    def go():
        while True:
            with lock:
                i, item = next(left, (None, None))
            if i is None:
                return
            out[i] = fn(item)
    threads = [threading.Thread(target=go, daemon=True) for _ in range(min(workers, len(items)))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


# ------------------------------------------------------------------ a machine's facts, asked at both ends


def run_quiet(argv, timeout, cwd=None, env=None):
    """(exit code, stdout, stderr) of a command, None for one that did not end or start."""
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                           timeout=timeout, cwd=cwd, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        return None, "", str(e)
    return p.returncode, p.stdout, p.stderr


def run_longer(argv, seconds, env=None):
    """run_quiet, begun anew with twice the time while the command does not end, for `seconds` in all."""
    ends, wait = time.monotonic() + seconds, FIRST_S
    while True:
        began, wait = time.monotonic(), max(0.1, min(wait, ends - time.monotonic()))
        got = run_quiet(argv, wait, env=env)
        if got[0] is not None or time.monotonic() - began < wait or time.monotonic() >= ends:
            return got
        wait *= 2


def shell_path():
    """The PATH a session's Bash commands run with here: the newest shell
    snapshot's (the engine sources one before each command), this process's behind it."""
    path = os.environ.get("PATH", "")
    snaps = glob.glob(os.path.join(glob.escape(sminos.config_dir({})), "shell-snapshots", "*.sh"))
    for snap in sorted(snaps, key=lambda p: -(os.stat(p).st_mtime if os.path.exists(p) else 0))[:3]:
        try:
            with open(snap, encoding="utf-8", errors="replace") as f:
                found = re.findall(r"^export PATH=(.+)$", f.read(), re.M)
        except OSError:
            continue
        if found:
            first = found[-1].strip().strip("'\"").replace("\\", "")
            return first + os.pathsep + path
    return path


def rss_of(pids):
    if not pids:
        return 0
    _, out, _ = run_quiet(["ps", "-o", "rss=", "-p", ",".join(str(int(p)) for p in pids)], 10)
    return sum(int(x) for x in out.split() if x.isdigit()) * 1024


def memory():
    out = {"physical": 0, "swap_used": 0, "pressure": ""}
    if sys.platform == "darwin":
        _, text, _ = run_quiet(["sysctl", "-n", "hw.memsize", "kern.memorystatus_vm_pressure_level",
                                "vm.swapusage"], 10)
        lines = text.splitlines()
        if len(lines) >= 3:
            out["physical"] = int(lines[0])
            out["pressure"] = {"1": "", "2": "warning", "4": "critical"}.get(lines[1].strip(), "")
            m = re.search(r"used = ([\d.,]+)M", lines[2])
            out["swap_used"] = int(float(m.group(1).replace(",", ".")) * (1 << 20)) if m else 0
    else:
        with open("/proc/meminfo") as f:
            info = {k: int(v.split()[0]) * 1024 for k, v in (ln.split(":", 1) for ln in f if ":" in ln)}
        out["physical"] = info.get("MemTotal", 0)
        out["swap_used"] = info.get("SwapTotal", 0) - info.get("SwapFree", 0)
        if out["physical"] and info.get("MemAvailable", out["physical"]) < out["physical"] * 0.08:
            out["pressure"] = "warning"
    return out


def claude_sessions():
    pids = [r["pid"] for r in sminos.peer_records() if sminos.peer_running(r) and not sminos.engine_spare(r)]
    return {"count": len(pids), "rss": rss_of(pids)}


def disk_of(path):
    """Free and whole size of the disk a path is or would be on."""
    at = os.path.abspath(path)
    while not os.path.exists(at) and at != os.path.dirname(at):
        at = os.path.dirname(at)
    st = os.statvfs(at)
    return {"free": st.f_bavail * st.f_frsize, "size": st.f_blocks * st.f_frsize, "device": os.stat(at).st_dev}


def claude_config():
    """Claude Code's own config file, {} where it has never run."""
    trust = sminos.sibling_module("sminos_trust")
    path = trust.config_file({})
    return trust.read_config(path) if os.path.lexists(path) else {}


def trusted(place, projects):
    """Whether Claude Code was told to trust a folder, as it looks: the main
    checkout's entry, else the folder's own or one above it up to its top."""
    def yes(p):
        entry = projects.get(p)
        return isinstance(entry, dict) and entry.get("hasTrustDialogAccepted") is True
    for p in dict.fromkeys([place["path"], os.path.realpath(place["path"])]):
        top = place.get("top") or ""
        while True:
            if yes(p):
                return True
            if p == top or p == os.path.dirname(p):
                break
            p = os.path.dirname(p)
    main = place.get("main") or ""
    return bool(main) and (yes(main) or yes(os.path.realpath(main)))


def plugins(settings):
    """{plugin: version} of what the settings switch on for every session here."""
    enabled = settings.get("enabledPlugins") or {}
    try:
        held = sminos.json_at(os.path.join(sminos.config_dir({}), "plugins", "installed_plugins.json"))["plugins"]
    except (OSError, ValueError, KeyError, TypeError):
        held = {}
    out = {}
    for name, on in enabled.items():
        entries = [e for e in held.get(name) or () if isinstance(e, dict) and e.get("scope") in ("user", "managed")]
        if on is True and entries:
            out[name] = str(entries[-1].get("version") or "")
    return out


def route(settings, config):
    """How model requests leave this machine, no secret in it: `via` the
    host of a gateway (`this machine` for one on it) or the provider, and a hash of
    the account signed in, which tells two ends apart and nothing more."""
    env = machine.environment(settings)
    via = "Anthropic"
    m = re.match(r"[a-z]+://(?:[^/@]*@)?(\[[^\]]*\]|[^/:]+)", env.get("ANTHROPIC_BASE_URL") or "")
    if m:
        via = "this machine" if m.group(1) in ("127.0.0.1", "localhost", "[::1]") else m.group(1)
    for key, name in machine.ELSEWHERE.items():
        if machine.is_on(env.get(key)):
            via = name
    account = config.get("oauthAccount") if isinstance(config.get("oauthAccount"), dict) else {}
    ident = "%s/%s" % (account.get("accountUuid") or "", account.get("organizationUuid") or "")
    return {"via": via, "gateway": bool(m), "account":
            hashlib.sha256(("sminos-move:" + ident).encode()).hexdigest()[:16] if ident != "/" else ""}


def mcp_servers(config, dirs):
    names = set(config.get("mcpServers") or {})
    for d in dirs:
        names |= set(((config.get("projects") or {}).get(d) or {}).get("mcpServers") or {})
        try:
            names |= set(sminos.json_at(os.path.join(d, ".mcp.json")).get("mcpServers") or {})
        except (OSError, ValueError, AttributeError):
            pass
    return sorted(names)


def secret_here(key):
    base = os.path.join(sminos.home_dir(), ".config", "claude-secrets")
    return any(key in names for _, _, names in os.walk(base))


def mounts_here():
    _, out, _ = run_quiet(["mount"], 10)
    points = {m.group(1) for ln in out.splitlines() if (m := re.search(r" on (/.+?) (?:\(|type )", ln))}
    return {p for p in points if p.startswith(("/Volumes/", "/mnt/", "/media/"))}


def keychain_shut():
    """A shell opened by ssh on a Mac cannot open the login keychain, which a
    session there can: a sign-in kept in it reads as none."""
    return sys.platform == "darwin" and bool(os.environ.get("SSH_CONNECTION"))


def system_here():
    """What kind of machine it is: wire.system's {os, cpu, …}, and `folds`: whether names that differ in case alone are one name in the
    home folder."""
    return {**wire.system(), "folds": wire.folds(sminos.home_dir())}


def git_here():
    """The version of git here, "" where there is none."""
    path = shell_path()
    if not shutil.which("git", path=path):
        return ""
    code, text, _ = run_longer(["git", "--version"], GIT_S, env={**os.environ, "PATH": path})
    if code is None:
        raise RuntimeError("git there did not answer in time")
    return (re.search(r"\d[\d.]*", text) or [""])[0]


def gh_signed_in():
    """Whether `gh` has an account here; None where its token is in a keychain this shell cannot open."""
    if run_quiet(["gh", "auth", "status"], 20, env={**os.environ, "PATH": shell_path()})[0] == 0:
        return True
    try:
        base = os.environ.get("GH_CONFIG_DIR") or os.path.join(sminos.home_dir(), ".config", "gh")
        with open(os.path.join(base, "hosts.yml"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False
    kept_there = re.search(r"^\s+user:\s*\S", text, re.M) and "oauth_token:" not in text
    return None if keychain_shut() and kept_there else False


def sminos_version():
    return str(sminos.sibling_module("sminos_hublog").desk().get("sminos") or "")


def move_version():
    """The form of the journal and the far verbs, which both ends must share."""
    return sminos.sibling_module("sminos_move_journal").MOVE_V


def parts_here():
    return sminos.sibling_module("sminos_move_worker").load_parts()


def log_state(project):
    """The same settled positions as the uplink. A refusal leaves a tombstone (spent) on
    receiving machines and can leave the original event (withheld) on the writing one."""
    p = sminos.known_project_strictly(project)
    if p is None:
        raise ValueError("the project is not registered")
    log = sminos.sibling_module("sminos_hublog").HubLog(p, {"machine": sminos.host_name()})
    settled = log.spent()
    for writer, seqs in log.withheld().items():
        settled.setdefault(writer, set()).update(seqs)
    return p, settled


def log_tails(p, since=None, skip=None):
    """The last event of each writer, or with `since` back through the first older one. Use the
    project log itself, not the hub's acknowledgements or the files' local arrival times. A writer
    has one file per audience; neither the audience nor the writer is inferred from the file name."""
    folder = os.path.join(p.home, "log")
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return
    for name in names:
        if not name.endswith(".jsonl"):
            continue
        with open(os.path.join(folder, name), "rb") as f:
            for _, line in sminos._lines_backward(f, f.seek(0, os.SEEK_END)):
                e = sminos.parse_event(line.decode("utf-8", "replace"))
                if e is not None and not (skip and e["seq"] in skip.get(e["writer"], ())):
                    yield e
                    if since is None or e["ts"] < since:
                        break


def has_word_for(p, writer, after, session):
    """Whether any of a writer's events later than `after` is addressed to the session."""
    try:
        f = open(sminos.writer_path(p, writer), "rb")
    except FileNotFoundError:
        return False
    with f:
        for _, line in sminos._lines_backward(f, f.seek(0, os.SEEK_END)):
            e = sminos.parse_event(line.decode("utf-8", "replace"))
            if e is not None and e["seq"] <= after:
                return False
            if e is not None and sminos.addressed_to(e, session, carried=True):
                return True
    return False


def takes(facts):
    """Whether this machine can be the session's home, from what `home.check` found at its present one.
    The project writer heads travel with that answer: the same question is asked again at the cut."""
    try:
        answer = part_of(parts_here(), "home", "check_there")(facts)
    except (Missing, NotImplementedError) as e:
        return {"missing": str(e)}
    pid = (facts.get("project") or {}).get("id")
    if pid:
        try:
            p, settled = log_state(pid)
            heads = {e["writer"]: [e["seq"], e["ts"]] for e in log_tails(p)}
            frontier = sminos.sibling_module("sminos_hublog").frontier
            for writer, seqs in settled.items():
                # As in the uplink's hello vector, even a writer with no file may be caught up.
                # A tombstone has no event time, and never closes an earlier hole.
                seq = heads.get(writer, [0])[0]
                last = frontier(seq, seqs)
                if last > seq:
                    heads[writer] = [last, None]
            answer["heads"] = heads
        except (OSError, ValueError, sminos.PositionsUnread) as e:
            answer["heads_error"] = sentence(e)
    return answer


def kept(session):
    return sminos.sibling_module("sminos_move_carriers").kept(session)


def trial(req):
    """A throwaway session started and held here (`gate.prove`), for a caller at the other end of ssh: asked of this
    machine's `daemon run` and waited for, since a Claude daemon first started from ssh's shell would run without the
    login keychain (D2). It takes itself away whether or not somebody still waits. One of the same kind that held within
    HELD_S answers for it."""
    try:
        part_of(parts_here(), "gate", "prove")
    except Missing as e:
        return {"missing": str(e)}
    J = sminos.sibling_module("sminos_move_journal")
    folder, name, kind = trials(), os.urandom(8).hex(), trial_kind(req)
    since = time.time() - held_trials().get(kind, 0)
    if 0 <= since < HELD_S and not may_run(req.get("options")):
        return {"holds": True, "since": since}
    os.makedirs(folder, mode=0o700, exist_ok=True)
    J.put(os.path.join(folder, name + ".json"), {"req": req, "kind": kind, "at": time.time()}, durable=False)
    J.nudge()
    ends = time.monotonic() + LIMIT
    taken = time.monotonic() + TRIAL_TAKEN
    try:
        while time.monotonic() < ends:
            got = J.get(os.path.join(folder, name + ".said"))
            if got is not None:
                return got
            if time.monotonic() > taken and os.path.exists(os.path.join(folder, name + ".json")):
                return {"holds": False, "why": "the sminos daemon there did not take the trial up"}
            time.sleep(0.1)
        return {"holds": False, "why": "it did not end within %d s" % LIMIT}
    finally:
        for end in (".json", ".said"):
            with contextlib.suppress(OSError):
                os.unlink(os.path.join(folder, name + end))


def trial_folder(req):
    return next((d for d in req.get("cwds") or () if isinstance(d, str) and os.path.isdir(d)), None)


# What Claude Code's config says of a folder that a session's start there rests on: trust, and the answers to its .mcp.json.
STARTS = ("hasTrustDialogAccepted", "mcpServers", "enabledMcpjsonServers", "disabledMcpjsonServers", "enableAllProjectMcpServers")


def trial_kind(req):
    """What a trial's outcome rests on, as one word: the engine, sminos, the settings and plugins, the options, the folder,
    its .mcp.json (Claude Code reads those above it too) and what was answered to it. "" where that cannot be told: such a
    trial answers for no other."""
    claude = os.path.realpath(shutil.which("claude", path=shell_path()) or "")
    cwd, home = trial_folder(req) or "", sminos.config_dir({})
    said = [claude, sminos_version(), os.path.realpath(SCRIPT_DIR), cwd, req.get("options") or {}]
    folders = {}
    for d in req.get("cwds") or ():
        while isinstance(d, str) and d not in folders and os.path.isdir(d):
            folders[d], d = True, os.path.dirname(d)
    try:
        config = claude_config()
        projects = config.get("projects") or {}
        said += [[e.get(k) for k in STARTS] for e in (config, *(projects.get(d) or {} for d in folders))]
    except Exception:  # noqa: BLE001 — whatever is wrong with that file, the trial itself shows it
        return ""
    for path in (claude, *machine.managed_files(), *(os.path.join(home, *p) for p in (("settings.json",), ("settings.local.json",), ("plugins", "installed_plugins.json"))),
                 *(os.path.join(d, *n) for d in folders for n in ((".mcp.json",), (".claude", "settings.json"), (".claude", "settings.local.json")))):
        try:
            st = os.stat(path)
            said.append([st.st_ino, st.st_size, st.st_mtime_ns])
        except (FileNotFoundError, NotADirectoryError):
            said.append(None)
        except OSError:
            return ""
    return hashlib.sha256(json.dumps(said, sort_keys=True, default=str).encode()).hexdigest()[:32]


def held_trials():
    """moves/trials/held: {kind: when one of it held}."""
    J = sminos.sibling_module("sminos_move_journal")
    with contextlib.suppress(J.Refused):
        got = J.get(os.path.join(trials(), "held"))
        return {k: at for k, at in got.items() if isinstance(at, (int, float))} if isinstance(got, dict) else {}
    return {}


def trials():
    return os.path.join(sminos.root(), "moves", "trials")


def trials_due(say=None):
    """`daemon run`'s part of it: each trial asked for gets a process of its own, once. What was left there goes."""
    for name in sorted(os.listdir(trials())) if os.path.isdir(trials()) else ():
        path = os.path.join(trials(), name)
        with contextlib.suppress(OSError):
            if name != "held" and time.time() - os.stat(path).st_mtime > 600:
                os.unlink(path)
            elif name.endswith(".json"):
                os.rename(path, path[:-5] + ".taken")
                try:
                    subprocess.Popen([sys.executable, os.path.realpath(__file__), "trial", path[:-5]], start_new_session=True,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except OSError as e:
                    if say:
                        say("move: a trial session could not be started: %s" % e)


def tried(req):
    """The trial itself, in the first of `cwds` that is a folder here: the session's own comes with the move, so before
    it, its repository's main checkout."""
    cwd = trial_folder(req)
    if cwd is None:
        return {"holds": None, "why": "none of the session's folders is there yet"}
    barred = may_run(req.get("options"))   # nothing starts on a machine whose own policy does not let it
    if barred:
        return {"holds": None, "refusals": [{"code": "policy", "text": t} for t in barred]}
    try:
        return part_of(parts_here(), "gate", "prove")(cwd, req.get("options") or {})
    except Exception as e:  # noqa: BLE001 — the other end reads a sentence, whatever broke
        return {"holds": False, "why": sentence(e)}


def main(argv):
    """`trial <request>`: as trials_due starts it."""
    J = sminos.sibling_module("sminos_move_journal")
    asked = argv[1] + ".taken"
    got = J.get(asked) or {}
    said = tried(got.get("req") or {})
    if said.get("holds") is True and got.get("kind"):
        now = time.time()
        J.put(os.path.join(trials(), "held"), {**{k: at for k, at in held_trials().items() if 0 <= now - at < HELD_S}, got["kind"]: now},
              durable=False)
    os.unlink(asked)
    J.put(argv[1] + ".said", said, durable=False)


def there(req):
    """The destination's answer about itself: what it is always, unless
    `req["only"]` names parts, and what it was asked for: `paths` (free disk),
    `trust` ([{path, top, main}]), `hosts`, `tools`, `secrets`, `mounts`, `dirs` (their
    MCP servers), `set_up` (repositories whose own environment is asked after), `exist` (paths), `prove` (trial),
    `takes` (home.check's facts), `carriers` (the session: what programs there keep for it). A part that could not be read is named in `unread`."""
    began = time.time()
    req = req if isinstance(req, dict) else {}
    settings, broken = machine.settings(sminos.config_dir({}))
    config = {}
    out, no_config = {"unread": {}}, None
    try:
        config = claude_config()
    except Exception as e:  # noqa: BLE001 — its readers answer from what is left
        no_config = e

    def settings_read():
        if broken:
            raise RuntimeError("%s does not read" % some(broken))
        return True

    def config_read():
        if no_config:
            raise no_config
        return True
    policy = sminos.sibling_module("sminos_policy")
    paths = [p for p in req.get("paths") or () if isinstance(p, str)] or [sminos.home_dir()]
    path = shell_path()

    def signed_in():
        _, text, _ = run_quiet(["claude", "auth", "status"], 30, cwd=sminos.home_dir())
        try:
            yes = json.loads(text).get("loggedIn") is True
        except (ValueError, AttributeError):
            raise RuntimeError("`claude auth status` gave no answer")
        return True if yes else None if keychain_shut() and config.get("oauthAccount") else False

    def tools():
        return {t: bool(shutil.which(t, path=path)) for t in req["tools"][:ASKED] if isinstance(t, str)}

    def identity():
        ident = sminos.sibling_module("sminos_rl10").cutover() or {}
        return {"machine": sminos.host_name(), "ref": str(ident.get("ref") or ""), "org": str(ident.get("org") or "")}

    looks = {
        "identity": identity,
        "settings": settings_read,
        "config": config_read,
        "move_v": move_version,
        "sminos": sminos_version,
        "claude": lambda: (re.match(r"[\d.]+", run_quiet(["claude", "--version"], 30)[1]) or [""])[0],
        "signed_in": signed_in,
        "daemon": lambda: sminos.sibling_module("sminos_agent_threads").daemon_runs(),
        "policy": policy.machine_policy,
        "disk": lambda: {p: disk_of(p) for p in paths},
        "memory": memory,
        "sessions": claude_sessions,
        "plugins": lambda: plugins(settings),
        "route": lambda: route(settings, config),
        "models": lambda: machine.models(settings),
        "mcp": lambda: mcp_servers(config, [d for d in req.get("dirs") or () if isinstance(d, str)]),
        "system": system_here,
        "shell": lambda: machine.shell(settings),
        "git": git_here,
        "ends_with_login": machine.ends_with_login,
    }
    asked = {
        "trust": lambda: {t["path"]: trusted(t, config.get("projects") or {}) for t in req["trust"]},
        "hosts": lambda: try_hosts([h for h in req["hosts"][:ASKED] if isinstance(h, str)]),
        "tools": tools,
        "gh": gh_signed_in,
        "secrets": lambda: {k: secret_here(k) for k in req["secrets"][:ASKED] if isinstance(k, str)},
        "mounts": lambda: {m: m in mounts_here() for m in req["mounts"][:ASKED]},
        "set_up": lambda: machine.set_up([f for f in req["set_up"] if isinstance(f, str)]),
        "exist": lambda: {p: os.path.lexists(p) for p in req["exist"] if isinstance(p, str)},
        "prove": lambda: trial(req["prove"]),
        "takes": lambda: takes(req["takes"]),
        "carriers": lambda: kept(str(req["carriers"])),
    }
    only = req.get("only")
    wanted = {k: fn for k, fn in looks.items() if only is None or k in only}
    wanted.update((k, fn) for k, fn in asked.items() if req.get(k))
    names = list(wanted)

    def one(name):
        try:
            return "", wanted[name]()
        except Exception as e:  # noqa: BLE001 — each part's failure is its own
            return sentence(e), None
    for name, (why, value) in zip(names, each(one, names, 12)):
        if why:
            out["unread"][name] = why
        elif name == "identity":
            out.update(value)
        else:
            out[name] = value
    out.update(home=sminos.home_dir(), uid=os.getuid(), os=sys.platform, clock=[began, time.time()])
    return out


# ------------------------------------------------------------------ the judgement


class Findings:
    def __init__(self):
        self.refusals, self.warnings, self.differs = [], [], []

    def refuse(self, code, text):
        self._add(self.refusals, code, text)

    def warn(self, code, text):
        self._add(self.warnings, code, text)

    def differ(self, text):
        if text not in self.differs:
            self.differs.append(text)

    @staticmethod
    def _add(where, code, text):
        if not any(f["text"] == text for f in where):
            where.append({"code": code, "text": text})

    def fold(self, part, got):
        """A part's findings: sentences, or {"code", "text"}."""
        got = got if isinstance(got, dict) else {}
        for key, add in (("refusals", self.refuse), ("warnings", self.warn)):
            for f in got.get(key) or ():
                if isinstance(f, dict):
                    add(str(f.get("code") or part), str(f.get("text") or f.get("why") or f.get("code") or ""))
                else:
                    add(part, str(f))
        for text in got.get("differs") or ():
            self.differ(str(text))


def skew_of(began, ended, clock):
    """How far the other clock is from this one, as near 0 as what was seen
    allows: its two readings were taken between this one's two."""
    low, high = clock[1] - ended, clock[0] - began
    return low if low > 0 else high if high < 0 else 0.0


def with_log(to, facts, got):
    f = Findings()
    f.fold("home_there", got)
    judge_log(f, to, facts, got)
    return {**got, "refusals": f.refusals, "warnings": f.warnings}


def judge_log(f, to, facts, got):
    """D6: even a later message waits for mail its writer sent before the cut. Ignore the last
    five minutes (ordinary load can cost two and the clocks can differ by one). The preceding
    day includes peers a working session left overnight, without counting old, quiet writers
    against today's. A majority of recent correspondents without their mail, or of active writers
    absent altogether, means a session effectively out of touch; a smaller gap is worth a warning."""
    if got.get("heads_error"):
        return f.warn("project-log", "%s could not read the project's log: %s" % (to, got["heads_error"]))
    if "heads" not in got:   # an older sminos
        return
    now = time.time()

    def ago(seconds):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - seconds))
    grace, day = ago(5 * 60), ago(24 * 3600)
    writers, behind, own = set(), set(), set()
    recent, senders, missing = set(), set(), set()
    try:
        p, settled = log_state(facts["project"]["id"])
        for e in log_tails(p, day, skip=settled):
            if e["ts"] >= grace:
                continue
            w = e["writer"]
            seq = got["heads"].get(w, [0])[0]
            to_it = sminos.addressed_to(e, facts["session"], carried=True)
            if sminos.writer_session(w) == facts["session"]:
                own.add(w)
            elif e["ts"] >= day:
                recent.add(w)
                if to_it:
                    senders.add(w)
                    if seq < e["seq"]:
                        missing.add(w)
            elif not to_it and not (seq < e["seq"] and has_word_for(p, w, seq, facts["session"])):
                continue   # the session waits for nothing in it, and one from before the project's hub never leaves its machine
            writers.add(w)
            if seq < e["seq"]:
                behind.add(w)
    except (OSError, ValueError, sminos.PositionsUnread) as e:
        return f.warn("project-log", "This machine could not read the project's log: %s" % sentence(e))
    if not behind:
        return
    known = set(got["heads"])
    why = ("it does not know this session" if own and own.isdisjoint(known) else
           "it lacks messages from most of this session's recent senders" if 2 * len(missing) > len(senders) else
           "it does not know most of the project's recent writers" if 2 * len(recent - known) > len(recent) else "")
    (f.refuse if why else f.warn)("project-log", "%s is still taking in the project's messages: %d of the %d writer logs that matter to it caught up "
                                 "through five minutes ago%s. %s" % (to, len(writers - behind), len(writers), "; " + why if why else "",
                                 "Ask again in a few minutes." if why else "Messages may wait until it catches up."))


def judge_clock(f, to, there_, began, ended):
    if not there_.get("clock"):
        return
    skew = skew_of(began, ended, there_["clock"])
    if abs(skew) <= SKEW_WARN:
        return
    (f.refuse if abs(skew) > SKEW_REFUSE else f.warn)(
        "clock", "%s's clock is %s %s: messages of two machines are put in order by their clocks, so some would seem "
        "to come before what they answer. Set it by the network's time." % (
            to, span(abs(skew)), "ahead" if skew > 0 else "behind"))


def judge_disk(f, to, there_, need, left=DISK_LEFT):
    """Refused where a disk there would be left with less than `left`, or than a tenth of a small one, by what of the cargo
    comes to it: `need`, {its number, as text: bytes}."""
    for path, d in {str(v["device"]): (p, v) for p, v in reversed((there_.get("disk") or {}).items())}.values():
        floor, comes = min(left, d["size"] // 10), need.get(str(d["device"]), 0)
        if d["free"] - comes < floor:
            f.refuse("disk", "%s has %s free on the disk of %s, and the session needs %s there with %s to spare." % (
                to, size(d["free"]), path, size(comes), size(floor)))


def judge_policy(f, to, there_, mode=None):
    """`mode`: the session's; None where it is not asked about here, since who looked at the session says that it is not known."""
    policy = there_.get("policy")
    if not isinstance(policy, dict):
        return   # judge_answers says so
    if policy.get("read_only"):
        f.refuse("read-only", "%s takes nothing from other machines (its policy is read-only)." % to)
    modes = sminos.PERMISSION_MODES
    ceiling = policy.get("ceiling")
    if ceiling not in modes:
        f.refuse("ceiling", "Which permission mode %s allows from other machines at most could not be told (%s)." % (to, ceiling))
    elif mode is not None and mode not in modes:
        f.refuse("mode", "The session's permission mode (%s) is none that %s can hold to what it allows from other machines." % (
            mode or "unknown", to))
    elif mode is not None and modes.index(mode) > modes.index(ceiling):
        f.refuse("ceiling", "The session runs in %s mode, and %s allows at most %s from other machines." % (
            mode, to, ceiling))


def may_run(options):
    """At the destination, right before the engine is started: [sentence] on what this machine's policy, as it is now, does
    not let a session of these options do."""
    f = Findings()
    judge_policy(f, sminos.host_name(), {"policy": sminos.sibling_module("sminos_policy").machine_policy()},
                 (options or {}).get("permission_mode") or "")
    return [r["text"] for r in f.refusals]


def judge_there(f, to, mine, there_, options, host=""):
    """What the machine itself, whatever the session used, allows and changes."""
    if there_.get("move_v") != move_version():
        f.refuse("version", "The sminos on %s (%s) moves sessions in another way than this one (%s): update both." % (
            to, there_.get("sminos") or "unknown", sminos_version()))
    elif "system" not in there_ and "system" not in (there_.get("unread") or {}):
        f.refuse("version", "The sminos on %s (%s) is older than this one (%s) and cannot say all that a move is judged by: "
                 "update it." % (to, there_.get("sminos") or "unknown", sminos_version()))
    is_linux = there_.get("os") == "linux"
    fits = " A user that fits is made there with `sudo useradd -m -u %d -d %s <name>`." % (mine["uid"], shlex.quote(mine["home"])) if is_linux else ""
    if there_.get("home") != mine["home"]:
        f.refuse("home", "The home folder is %s here and %s on %s: a session names its files by their whole path.%s" % (
            mine["home"], there_.get("home"), to, fits))
    if there_.get("uid") != mine["uid"]:
        f.refuse("uid", "The user has another number on %s (%s, here %s), and Claude Code's temporary folder is named "
                 "by it.%s" % (to, there_.get("uid"), mine["uid"], fits))
    if there_.get("daemon") is False:
        f.refuse("daemon", "No sminos daemon runs on %s: `sminos daemon install` there." % to)
    if there_.get("ends_with_login"):
        f.refuse("login", "The sminos daemon on %s ends with the last login there, and nothing reaches the session after "
                 "that: `sudo loginctl enable-linger $USER` there." % to)
    if there_.get("signed_in") is False:   # None: a keychain this look could not open
        f.refuse("signed-in", "Claude Code is not signed in on %s." % to)
    for path, yes in (there_.get("trust") or {}).items():
        if not yes:
            f.refuse("trust", "Claude Code on %s was not told to trust %s: open it there once, in that folder or its "
                     "repository's main checkout, and say yes%s." % (to, short_path(path, mine["home"]),
                     " (`ssh -t %s %s` from here)" % (shlex.quote(host), shlex.quote("cd %s && claude" % remote_path(mine["mains"].get(path, path), mine["home"])))
                     if is_linux and host else ""))
    judge_policy(f, to, there_, options.get("permission_mode"))
    here_v, there_v = numbers(mine["version"]), numbers(there_.get("claude"))
    if there_v and here_v and there_v < here_v:
        f.warn("claude", "Claude Code on %s is older (%s, the session runs %s): update it first if you can." % (
            to, there_["claude"], mine["version"]))
    elif there_v and here_v and there_v > here_v:
        f.differ("Claude Code is %s here; the session ran under %s before." % (there_["claude"], mine["version"]))
    judge_git(f, to, there_)
    runs, ran = there_.get("shell") or {}, mine.get("shell") or {}
    if runs:
        judge_shell(f, to, runs, ran)
    judge_memory(f, to, there_, mine["rss"])


def judge_git(f, to, there_):
    git = numbers(there_.get("git"))
    if "git" in there_ and git < GIT:
        f.refuse("git", "%s: moving a session's folders takes %s or newer." % (
            "git on %s is too old (%s)" % (to, there_["git"]) if git else "%s has no git" % to, ".".join(map(str, GIT))))


def judge_shell(f, to, runs, ran):
    if not runs["runs"]:
        return f.refuse("shell", "%s has neither bash nor zsh, and Claude Code runs a session's commands in one of them." % to)
    kind, was = (os.path.basename(s.get("runs") or "") for s in (runs, ran))
    if runs["named"] and runs["named"] != runs["runs"]:
        f.warn("shell", "The shell that the settings on %s name is not there (%s): commands run in %s instead." % (to, runs["named"], runs["runs"]))
    if was and kind != was:
        f.differ("Commands run in %s here, and ran in %s before." % (kind, was))


def judge_kind(f, to, mine, there_, plan, held):
    """What another kind of machine changes for whoever works on it. `held`: which of the folders with something compiled in
    them are there already."""
    a, b = mine["system"], there_.get("system")
    if not b:
        return
    was, now = os_name(a["os"]), os_name(b["os"])
    if a["os"] != b["os"]:
        f.differ("This machine runs %s, the old one %s: the command-line tools here are %s, not %s, and take other options "
                 "(`sed -i`, `date`, `stat`)." % (now, was, *(("GNU's", "macOS's") if b["os"] == "linux" else ("macOS's", "GNU's"))))
    if a["folds"] != b["folds"]:
        f.differ("File names that differ in case alone are %s here." % ("one file" if b["folds"] else "different files"))
    if a["cpu"] != b["cpu"]:
        f.differ("The processor here is another kind (%s, before %s)." % (b["cpu"], a["cpu"]))
    built = plan.get("compiled") or ()
    if built:
        kind = "%s on %s" % (was, a["cpu"])
        show = lambda c: "%s (%s, %s)" % (short_path(c["path"], mine["home"]), c["what"], size(c["bytes"]))  # noqa: E731
        f.warn("compiled", "Built for %s, and of no use on %s until built anew there: %s. `--without <folder>` leaves one here." % (
            kind, to, some(map(show, built), 5)))
        its = [short_path(c["path"], mine["home"]) for c in built if held.get(c["path"])]
        if its:
            f.warn("compiled", "%s has its own %s, which what comes along would take the place of: leave %s here with `--without`." % (
                to, some(its, 5), "it" if len(its) == 1 else "them"))
        f.differ("Built for %s, and to be built anew here before use: %s." % (kind, some((short_path(c["path"], mine["home"]) for c in built), 5)))


def plain_model(name):
    """A model by the name a transcript has for it: a route may list `claude/<name>[1m]`."""
    return str(name or "").partition("[")[0].rpartition("/")[2]


def judge_models(f, to, there_, mine, model=None, used_=()):
    """The model route of that machine. A session that came to one without an answer would be there and never speak again. `mine`: this
    end's facts, for what its route offers more: a route lists what it adds to Anthropic's models, not always those too. Where this
    end's list is not known, a model that is no name of Anthropic's (a version in it, so no short name either) has to be on that one's."""
    route_, got = there_.get("route") or {}, there_.get("models")
    if not got:
        return
    at = "%s (%s)" % ("its gateway" if route_.get("gateway") else "the way to a model", got["at"]) if got["at"] else "the way to a model"
    if got["state"] == "silent":
        return f.refuse("model-route", "No model answers a session on %s: %s cannot be reached from there (%s). Mend that, or try again." % (
            to, at, got["why"] or "no answer"))
    if got["state"] == "refused":
        return f.refuse("model-route", "No model answers a session on %s: %s does not take the key that the settings there hold." % (to, at))
    if got["state"] == "unasked":
        f.warn("model-route", "Whether a model answers a session on %s was not tried: %s." % (to, got["why"]))
    elif got["names"] is None and route_.get("gateway"):
        f.warn("model-route", "%s on %s answers, and does not say which models it has." % (at[0].upper() + at[1:], to))
    via, was = route_.get("via"), (mine.get("route") or {}).get("via")
    if route_.get("gateway") and (route_.get("is_here") or via not in ("this machine", was)):   # one name at both ends may still be this machine's
        f.warn("model-route", "Model requests of a session on %s go through %s: it stands still whenever %s." % (
            to, "this machine" if route_.get("is_here") else via, "this machine is off, asleep or cut off" if route_.get("is_here") else
            "that machine is off or cannot be reached"))
    if got["names"] is None and (route_.get("gateway") or got["state"] != "answers"):
        return   # said above, or nothing known of it
    offered = (mine.get("models") or {}).get("names")
    if offered is None:
        offered = [m for m in (model,) if re.search(r"\d", plain_model(m))]
    lost = {plain_model(m) for m in offered} - {plain_model(m) for m in got["names"] or ()}
    lost = {m for m in lost if not m.startswith("claude-")}
    if plain_model(model) in lost:
        f.refuse("model", "The session runs on %s, which %s has no way to." % (plain_model(model), to))
    others = sorted({plain_model(m) for m in used_} & lost - {plain_model(model)})
    if others:
        f.warn("models", "Agents of the session run on models that %s has no way to: %s." % (to, some(others)))
        f.differ("Models the session's agents ran on that this machine has no way to: %s." % some(others))


def judge_answers(f, to, asked, got):
    """`got` held against what that machine was `asked`, down to each path or name: what it could not say, and what it says nothing of."""
    unread = got.get("unread") or {}
    names = [*(asked.get("only") or ()), *(n for n in asked if n != "only" and n != "paths" and asked[n])]
    is_older = any(r["code"] == "version" for r in f.refusals)   # it does not know all the questions, which is said
    for name in names:
        say = f.warn if name in ONLY_SAID else f.refuse
        called = CALLED.get(name) or "its " + name.replace("_", " ")
        said = got.get("machine" if name == "identity" else name)
        each_ = asked.get("paths" if name == "disk" else name)
        if name in unread:
            say("there", "%s could not say %s: %s" % (to, called, unread[name]) + end_of(unread[name]))
        elif said is None and not (name in got and name in NONE_SAYS):
            if not is_older:
                say("there", "%s did not say %s." % (to, called))
        elif isinstance(each_, (list, tuple)):
            keys = [x["path"] if isinstance(x, dict) else x for x in each_]
            left = [k for k in keys if not isinstance(said, dict) or k not in said]
            if left:
                say("there", "%s did not say %s: %s." % (to, called, some(left)))


def judge_memory(f, to, there_, rss):
    mem, running = there_.get("memory") or {}, there_.get("sessions") or {}
    physical = mem.get("physical") or 0
    tight = mem.get("pressure") or mem.get("swap_used", 0) > physical / 4 or \
        running.get("rss", 0) + rss > physical * 0.6
    if physical and tight:
        f.warn("memory", "%s is short of memory: %d Claude sessions use %s of its %s, %s is swapped out%s. This session "
               "takes about %s." % (to, running.get("count", 0), size(running.get("rss", 0)), size(physical, 1 << 30),
                              size(mem.get("swap_used", 0)),
                              ", and the system reports pressure (%s)" % mem["pressure"] if mem.get("pressure") else "",
                              size(rss or 300 * 10 ** 6)))


def judge_cache(f, to, mine, there_):
    """The prompt cache is kept for one account: what the first request may
    cost. Another system there changes nothing in it: the engine keeps the
    beginning of its requests with the session."""
    a, b = mine.get("route") or {}, there_.get("route") or {}
    if not mine["context"] or not a or not b:
        return
    if a["gateway"] or b["gateway"]:
        if a["gateway"] and b["gateway"] and (b.get("is_here") if a["via"] == "this machine" else a["via"] == b["via"]):
            return
        why = "the prompt cache is kept for one account, and which one the gateway there uses cannot be seen from here"
    elif a["via"] == b["via"] and a["account"] and a["account"] == b["account"]:
        return
    else:
        why = "the prompt cache is kept for one account, and the two machines use different ones"
    f.warn("cache", "Its first request there may be charged in full (about %s tokens), and that of each agent at work: "
           "%s." % ("{:,}".format(round(mine["context"], -3)), why))


def judge_plugins(f, to, mine, there_, use):
    a, b = mine.get("plugins") or {}, there_.get("plugins") or {}
    if there_.get("plugins") is None:
        return
    gone = sorted(n.split("@")[0] for n in a if n not in b)
    if gone:
        f.warn("plugins", "%s lacks %s the session has here: %s." % (
            to, "a plugin" if len(gone) == 1 else "plugins", some(gone)))
        f.differ("%s not installed here: %s." % ("A plugin the session had is" if len(gone) == 1 else
                                                 "Plugins the session had are", some(gone)))
    other = sorted("%s %s (was %s)" % (n.split("@")[0], b[n], a[n]) for n in a if n in b and a[n] != b[n])
    if other:
        f.differ("Plugins of another version here: %s." % some(other))
    lost = sorted(set(use.get("mcp") or ()) & set(mine.get("mcp") or ()) - set(there_.get("mcp") or ()))
    if lost:
        f.warn("mcp", "%s has not set up %s: %s." % (to, "an MCP server the session uses" if len(lost) == 1 else
                                                     "MCP servers the session uses", some(lost)))
        f.differ("MCP servers the session used that are not set up here: %s." % some(lost))


def judge_carriers(f, to, home, here_, far):
    """What the programs of this machine keep for the session (sminos_move_carriers.kept, at each end), and would not come. One
    that keeps nothing for it has nothing to lose."""
    there_, why = far.get("carriers"), (far.get("unread") or {}).get("carriers")
    if there_ is None:
        for name in [n for n, x in here_.items() if x["state"] != "nothing"]:
            f.refuse("carriers", "Whether %s takes what %s keeps for the session could not be told: %s" % (to, name, why) + end_of(why) if why else
                     "The sminos on %s is older than this one and does not take what %s keeps for the session: update it." % (to, name))
        return
    for name in sorted({*here_, *there_}):
        mine, theirs = here_.get(name), there_.get(name)
        if mine is None:
            f.warn("carriers", "What %s keeps for the session on %s, if anything, stays there: it is not set up as a carrier on %s." % (name, home, home))
        elif mine["state"] == "absent":
            f.warn("carriers", "What %s keeps for the session on %s, if anything, stays there: its program is not there to ask." % (name, home))
        elif mine["state"] != "nothing":
            if theirs is None or theirs["state"] == "absent":
                f.warn("carriers", "What %s keeps for the session stays on %s: %s on %s." % (
                    name, home, "it is not set up as a carrier" if theirs is None else "its program is not there", to))
                continue
            for x, where in ((mine, home), (theirs, to)):
                if x["state"] == "failed":
                    f.warn("carriers", "What %s keeps for the session is to come along, and it failed on %s just now: %s. A move is undone where it still does." % (
                        name, where, x["why"].rstrip(".")))


def judge_leaned(f, to, asked, got, use, local, gh_lost=False, link_host="", other=False):
    """What the session used and would miss there. `local`: this machine's
    own tries of the hosts that did not do there: what is no better here is
    no loss of the move's, and a host that merely does not answer there is one
    only if it answers here (it may be switched off). `other`: that machine runs another system."""
    tools = got.get("tools") or {}
    gone = [t for t in asked["tools"] if tools.get(t) is False]
    own = [t for t in gone if other and t in asked["own"]]
    if own:
        f.warn("tools", "Programs of macOS's own that the session uses, not on %s: %s." % (to, some(own)))
        f.differ("Programs of macOS's own that the session used, not on this machine: %s." % some(own))
    gone = [t for t in gone if t not in own]
    if gone:
        f.warn("tools", "Not installed on %s: %s." % (to, some(gone)))
        f.differ("Programs the session used that are not installed here: %s." % some(gone))
    if gh_lost:
        f.warn("gh", "`gh` is not signed in on %s, so pull requests and pushes over https fail there." % to)
        f.differ("`gh` is not signed in here.")
    kinds, itself = {"unknown": [], "key": [], "new": [], "silent": [], "command": []}, []
    for h, r in (got.get("hosts") or {}).items():
        state = r.get("state")
        host = h.rpartition("@")[2]
        if state == "ok":
            continue
        if state == "self" or (link_host and host == link_host.rpartition("@")[2]):
            itself.append(host)
            continue
        at_home = (local.get(h) or {}).get("state")
        if state != "command" and at_home == state or state == "silent" and at_home != "ok":
            continue
        kinds.setdefault(state, []).append(h)
    if itself:
        f.differ("%s means this machine: where such a command fails here, run it without ssh." % some("`ssh %s`" % h for h in itself))
    order = lambda names: some(sorted(names, key=lambda n: -use["hosts"].get(n, [0])[0]))  # noqa: E731
    for state, there_text, here_text in (
            ("unknown", "%s does not know these ssh hosts the session uses: %s.",
             "ssh hosts the session used that this machine does not know: %s."),
            ("key", "These ssh hosts take no key of %s: %s.", "ssh hosts that take no key of this machine: %s."),
            ("new", "%s has not met these ssh hosts, and its first connection stops at the host key: %s.",
             "ssh hosts whose key this machine does not know yet: %s."),
            ("silent", "These ssh hosts answer here and not from %s: %s.",
             "ssh hosts that answered the old machine and not this one: %s.")):
        if kinds[state]:
            f.warn("ssh", there_text % (to, order(kinds[state])))
            f.differ(here_text % order(kinds[state]))
    if kinds["command"]:
        f.warn("ssh-untried", "Not tried from %s, since connecting runs a command there that may start a machine: "
               "%s." % (to, order(kinds["command"])))
    for key, one, many in (("secrets", "a stored secret", "stored secrets"),
                           ("mounts", "a network folder", "network folders")):
        gone = [n for n, yes in (got.get(key) or {}).items() if not yes]
        if gone:
            f.warn(key, "%s lacks %s the session uses: %s." % (to, one if len(gone) == 1 else many, some(gone)))
            f.differ("%s the session used and this machine lacks: %s." % (many[0].upper() + many[1:], some(gone)))


# ------------------------------------------------------------------ the check


def judge_back(f, to, rest, looked, back, home, leaves=False):
    """What goes on running here needs a way back: it is followed from there. `looked`: the look at which commands do. And the session
    itself needs one to come home, and `home`, this machine, to take it in again. `leaves`: it goes from a person's Mac to another
    kind of machine, where not being able to return refuses."""
    policy, modes = sminos.sibling_module("sminos_policy").machine_policy(), sminos.PERMISSION_MODES
    mode, most = options_of(rest).get("permission_mode"), policy.get("ceiling")
    barred = "it takes nothing from other machines (its policy is read-only)" if policy.get("read_only") else \
        "it allows at most %s from other machines, and the session runs in %s mode" % (most, mode) \
        if mode in modes and most in modes and modes.index(mode) > modes.index(most) else ""
    if barred:
        (f.refuse if leaves else f.warn)("back", "The session could not come back to %s as things are: %s." % (home, barred))
    if back:
        return
    running = (looked[1] if looked[0] == "ok" else {}).get("commands") or ()
    if running:
        f.refuse("back", "%d background command%s of the session run%s here and would go on, and %s cannot reach this machine by ssh to "
                 "follow %s: %s. Let %s end first, or name a way back with `--ssh-back <host>`." % (
                     len(running), *(("", "s") if len(running) == 1 else ("s", "")), to, "it" if len(running) == 1 else "them",
                     some(("\u201c%s\u201d" % command_name(c) for c in running), 5), "it" if len(running) == 1 else "them"))
    elif looked[0] != "ok" and rest.get("can_rest"):
        f.refuse("back", "Which background commands of the session run here could not be told%s, and %s cannot reach this machine by "
                 "ssh to follow them: name a way back with `--ssh-back <host>`, or try again." % (
                     " (%s)" % looked[1].rstrip(".") if len(looked) > 1 else " in time", to))
    elif leaves:
        f.refuse("back", "%s cannot reach this machine by ssh, so the session could not come back: put the public key of the user there "
                 "into ~/.ssh/authorized_keys here and connect once from there by hand, or name a way with `--ssh-back <host>`." % to)
    else:
        f.warn("back", "%s cannot reach this machine by ssh: files that stay here cannot be read from there, the session can "
               "only move while no background command of its own runs, and it could not come back by itself. `--ssh-back <host>` names a "
               "way." % to)


def run(session, to, link, parts, say=None, limit=LIMIT, folders=None, back="", began=None):
    """`back`: the ssh name by which the other machine reaches this one, "" where none does. `began` is given the looks, for
    who says meanwhile what is still looked at."""
    looks = Looks(limit, say)
    if began:
        began(looks)
    f = Findings()
    mine = here(session)
    settings, _ = machine.settings(sminos.config_dir({}))
    try:
        config = claude_config()
    except Exception:  # noqa: BLE001 — only what it would have compared is lost
        config = {}
    places, in_git = trust_places(mine["dirs"])
    mine.update(route=route(settings, config), plugins=plugins(settings), mcp=mcp_servers(config, mine["dirs"]),
                system=system_here(), shell=machine.shell(settings),
                mains={p["path"]: p["main"] or p["top"] or p["path"] for p in places})
    repos = [r for r in dict.fromkeys(p["main"] or p["top"] for p in places) if r and machine.needs_set_up(r)]

    question = {"only": ASKED_FIRST + (("git",) if in_git else ()), "paths": [mine["home"], mine["system"]["temp"], *mine["dirs"]],
                "trust": places, "set_up": repos}

    def ask():
        began = time.time()
        got = link.call("facts", {**question, "dirs": mine["dirs"], "carriers": session}, looks.left())
        ended, way = time.time(), got.get("route") or {}
        way["is_here"] = bool(way.get("gateway")) and way["via"] != "this machine" and is_here(way["via"])
        return began, ended, got

    def git_there():
        """Asked once the cargo is known, where the session's own folders are in no repository and it worked in one elsewhere."""
        plan = {} if in_git else looks.value("cargo")
        asked = {"only": ["git"]}
        return (asked, link.call("facts", asked, looks.left())) if plan.get("worktrees") or plan.get("checkouts") else None

    def held():
        asked = {"only": [], "exist": [c["path"] for c in looks.value("cargo").get("compiled") or ()]}
        return asked, link.call("facts", asked, looks.left()) if asked["exist"] else {}

    def leaned():
        use = looks.value("used")
        asked = leaned_on(use)
        question = {"only": [], **{k: asked[k] for k in ("tools", "hosts", "secrets", "mounts")}, "gh": bool({"git", "gh"} & set(asked["tools"]))}
        got = link.call("facts", question, looks.left())
        odd = [h for h, r in (got.get("hosts") or {}).items() if r.get("state") not in ("ok", "command", "self")]
        local = try_hosts(odd, timeout=min(12, max(1, looks.left())))
        return asked, question, got, local, got.get("gh") is False and gh_signed_in() is not False

    def there_says(verb, req):
        got = link.call("facts", {"only": [], verb: req}, looks.left())
        said = got.get(verb)
        if not isinstance(said, dict):
            raise RuntimeError((got.get("unread") or {}).get(verb) or "no answer")
        if said.get("missing"):
            raise Missing("%s at %s" % (said["missing"], to))
        return said

    def gate():
        cwds = [d for p in places for d in (p["path"], p["main"]) if d]
        return there_says("prove", {"cwds": cwds, "options": options_of(looks.value("rest"))})

    def home_there():
        facts = looks.value("home").get("facts")
        return with_log(to, facts, there_says("takes", facts)) if facts else {}

    looks.start("there", ask)
    looks.start("home", lambda: part_of(parts, "home", "check")(session, to))
    looks.start("rest", lambda: part_of(parts, "rest", "facts")(session))
    looks.start("home_there", home_there)
    looks.start("cargo", lambda: part_of(parts, "cargo", "plan")(session, link, folders))
    looks.start("held", held)
    looks.start("git_there", git_there)
    looks.start("own_models", lambda: machine.models(settings))
    looks.start("gate", gate)
    looks.start("running", lambda: part_of(parts, "rest", "running")(session))
    looks.start("used", lambda: used(session, min(SCAN_S, limit / 3), mine["transcript"]))
    looks.start("leaned", leaned)
    looks.start("kept", lambda: kept(session))
    got = looks.settle()
    value = {n: g[1] for n, g in got.items() if g[0] == "ok"}

    for name, what in NEEDED.items():
        state = got[name]
        if name == "home_there" and got["home"][0] != "ok":
            continue   # it rests on that one, which is said
        if name == "git_there" and got["cargo"][0] != "ok" and not in_git:
            continue
        if state[0] == "missing":
            f.refuse("part", "This sminos cannot move sessions yet: %s." % state[1])
        elif state[0] == "failed":
            f.refuse(name, "%s could not be looked at: %s" % (what[0].upper() + what[1:], state[1]) + end_of(state[1]))
        elif state[0] == "late" and not (name in ("home_there", "gate") and got["there"][0] != "ok"):
            f.refuse(name, "%s was not looked at within %s: try again." % (what[0].upper() + what[1:], span(limit)))
    can_rest = (value.get("rest") or {}).get("can_rest")
    mine["models"] = value.get("own_models")
    for name, what in OPTIONAL.items():
        if got[name][0] != "ok" and not any(name == n and got[on][0] != "ok" for n, on in (("leaned", "used"), ("held", "cargo"))) and not (
                name == "running" and not (back and can_rest)):   # judge_back's, or said with what the session is doing
            f.warn(name, "It could not be told %s%s" % (
                what, " in time." if got[name][0] == "late" else ": %s" % got[name][1] + end_of(got[name][1])))

    for name in ("home", "home_there", "rest", "cargo", "gate"):
        f.fold(name, value.get(name))
    proved = value.get("gate")
    if isinstance(proved, dict) and proved.get("holds") is None and not proved.get("refusals"):
        # No refusal: the session itself is held to the same proof there before anything is decided.
        f.warn("gate", "No trial session could be started on %s: %s" % (to, proved.get("why") or "no reason given")
               + end_of(proved.get("why") or "given"))
    if isinstance(proved, dict) and proved.get("holds") is False and not proved.get("refusals"):
        f.refuse("gate", "A trial session on %s was not held back as a moved one must be: %s" % (
            to, proved.get("why") or "no reason given") + end_of(proved.get("why") or "given"))
    options = options_of(value.get("rest"))
    cargo = cargo_of(value.get("cargo"))
    facts = {"session": session, "name": mine["name"], "from": mine["machine"], "to": to, "here": mine,
             "seconds": round(limit - looks.left(), 1), "ssh": {"there": getattr(link, "host", ""), "back": back}, "rest": value.get("rest"), "running": value.get("running")}
    other = "there" in value and value["there"][2].get("os") != mine["system"]["os"]
    judge_back(f, to, value.get("rest") or {}, got["running"], back, mine["machine"], leaves=other and mine["system"]["os"] == "darwin")
    if "there" in value:
        began, ended, far = value["there"]
        facts["there"] = far_machine = far
        if "heads" in (value.get("home_there") or {}):
            far["heads"] = value["home_there"]["heads"]
        judge_kind(f, to, mine, far, value.get("cargo") or {}, (value["held"][1].get("exist") if "held" in value else None) or {})
        judge_there(f, to, mine, far, options, getattr(link, "host", ""))
        judge_models(f, to, far, mine, options.get("model"), (value.get("used") or {}).get("models") or ())
        judge_clock(f, to, far, began, ended)
        judge_disk(f, to, far, cargo["need"])
        judge_plugins(f, to, mine, far, value.get("used") or {})
        bare_ = [short_path(r, mine["home"]) for r, yes in (far.get("set_up") or {}).items() if not yes]
        if bare_:
            f.warn("set-up", "`devenv up` has not run on %s for %s: what building and running it takes may be missing there." % (to, some(bare_)))
            f.differ("`devenv up` has not run here for: %s." % some(bare_))
        judge_answers(f, to, question, far)
        judge_carriers(f, to, mine["machine"], value.get("kept") or {}, far)
    if value.get("git_there"):
        judge_git(f, to, value["git_there"][1])
        judge_answers(f, to, *value["git_there"])
    if "held" in value:
        judge_answers(f, to, *value["held"])
    if "used" in value:
        use = value["used"]
        facts["used"] = {k: use[k] for k in ("commands", "read", "total", "whole")}
        if not use["whole"] and use["commands"] < 1000:   # a few thousand of the newest tell what it uses
            facts["used_cut"] = "Only its newest %d commands were looked through." % use["commands"]
        if "leaned" in value:
            asked, asked_there, far, local, gh_lost = value["leaned"]
            judge_answers(f, to, asked_there, far)
            facts["leaned"] = {"asked": asked, "there": far, "here": local}
            judge_leaned(f, to, asked, far, use, local, gh_lost, getattr(link, "host", ""), other)
    if "there" in value:
        judge_cache(f, to, mine, far_machine)
    return {"refusals": f.refusals, "warnings": f.warnings, "differs": f.differs, "cargo": cargo, "facts": facts}


def options_of(rest):
    got = rest.get("options") if isinstance(rest, dict) else None
    return got if isinstance(got, dict) else {}


def cargo_of(plan):
    """The plan's items with their sizes, whichever words the part used, largest first."""
    plan = plan if isinstance(plan, dict) else {}
    items = []
    for it in plan.get("items") or ():
        if isinstance(it, dict):
            items.append({"what": str(it.get("what") or it.get("label") or it.get("kind") or it.get("path") or "files"),
                          "path": str(it.get("path") or ""), "bytes": int(it.get("bytes") or it.get("size") or 0),
                          "files": int(it.get("files") or 0)})
    total = plan.get("bytes") if isinstance(plan.get("bytes"), int) else sum(i["bytes"] for i in items)
    left = [str(x.get("text") or x.get("path") or x) if isinstance(x, dict) else str(x) for x in plan.get("left") or ()]
    return {"bytes": total, "files": sum(i["files"] for i in items),
            "items": sorted(items, key=lambda i: -i["bytes"]), "left": left, "large": plan.get("large") or [],
            "left_paths": [x["path"] for x in plan.get("left") or () if isinstance(x, dict) and x.get("path")],
            "need": plan.get("need") if isinstance(plan.get("need"), dict) else {},
            "seconds": plan.get("seconds") if isinstance(plan.get("seconds"), (int, float)) else None}


def insisted(link, body, looks):
    """The other machine's facts, asked for as long as the looks may take: a link that is gone for a moment is no answer."""
    while True:
        try:
            return link.call("facts", body, looks.left())
        except Exception as e:  # noqa: BLE001 — told by name: whose class it is depends on how this was loaded
            if type(e).__name__ != "NoRoute" or looks.left() < 5:
                raise
        time.sleep(2)


def again(session, op, link, parts):
    """What must be true once more at the cut, as refusals alone: the
    session's owners, access, lane and openness (home.check), and that the other
    machine still takes it, by the facts as they are now (home.check_there) and in
    the mode it is in now, has a model that answers and the one the session runs on now, and has room for what is still written. Asked first as
    the move begins, while the session works on and costs nothing by waiting: as
    long as the check itself, then, since a machine short of memory was measured
    to take half a minute for a new connection alone."""
    J = sminos.sibling_module("sminos_move_journal")
    rec = J.read(op) or {}
    looks = Looks(LIMIT if rec.get("state") == "checking" else AGAIN_S)
    f = Findings()
    to = (rec.get("peer") or {}).get("machine") or link.host
    looks.start("home", lambda: part_of(parts, "home", "check")(session, to, op))

    def home_there():
        facts = looks.value("home").get("facts")
        got = insisted(link, {"only": [], "takes": facts}, looks) if facts else {"takes": {}}
        if not isinstance(got.get("takes"), dict):
            raise RuntimeError((got.get("unread") or {}).get("takes") or "no answer")
        if got["takes"].get("missing"):
            raise Missing("%s at %s" % (got["takes"]["missing"], to))
        ref = (rec.get("peer") or {}).get("ref")
        if facts and ref and (facts.get("to") or {}).get("ref") != ref:
            raise RuntimeError("it is not the machine this move began with: its enrollment changed")
        return with_log(to, facts, got["takes"])
    looks.start("home_there", home_there)
    looks.start("there", lambda: insisted(link, {"only": ASKED_AT_THE_CUT}, looks))
    looks.start("rest", lambda: part_of(parts, "rest", "facts")(session))
    looks.start("own_models", lambda: machine.models(machine.settings(sminos.config_dir({}))[0]))
    got = looks.settle()
    for name, state in got.items():
        if name == "own_models":
            continue   # judge_models does without
        if name == "home_there" and got["home"][0] != "ok":
            continue   # it rests on that one, which is said
        if state[0] == "missing":
            f.refuse("part", "This sminos cannot move sessions yet: %s." % state[1])
        elif state[0] != "ok":
            f.refuse(name, "%s could not be looked at again before the cut%s." % (
                NEEDED[name][0].upper() + NEEDED[name][1:],
                ": " + state[1].rstrip(".") if state[0] == "failed" else ""))
    if got["home"][0] == "ok":
        f.fold("home", got["home"][1])
    if got["home_there"][0] == "ok":
        f.fold("home_there", got["home_there"][1])
    if got["rest"][0] == "ok":
        f.fold("rest", got["rest"][1])   # a session that says nothing names no model to judge
    if got["there"][0] == "ok":
        far = got["there"][1]
        judge_answers(f, to, {"only": ASKED_AT_THE_CUT}, far)
        options = options_of(got["rest"][1] if got["rest"][0] == "ok" else None)
        judge_policy(f, to, far, options.get("permission_mode"))
        judge_disk(f, to, far, {}, left=DISK_LEFT_AGAIN)
        judge_models(f, to, far, {"models": {"names": offered_here(op, got["own_models"][1] if got["own_models"][0] == "ok" else None)}},
                     options.get("model"))
        J.put(J.files(op, "model.json"), {"judged": options.get("model")}, durable=False)
        if far.get("daemon") is False:
            f.refuse("daemon", "The sminos daemon on %s no longer runs." % to)
    return f.refusals


def offered_here(op, got):
    """The models this machine's route offers, by the newest list it gave: `got`, its answer of now, or the last one of this move."""
    J = sminos.sibling_module("sminos_move_journal")
    path = J.files(op, "offered.json")
    if got and got.get("names") is not None:
        J.put(path, {"names": got["names"]}, durable=False)
        return got["names"]
    here_ = ((J.get(J.files(op, "check.json")) or {}).get("facts") or {}).get("here") or {}
    return (J.get(path) or here_.get("models") or {}).get("names")


def model(op, link, name):
    """Refusals of the model the session is to be started with there, asked for once the options are what they will be. The other machine is asked
    again only where that is not the model it was judged by (again)."""
    J, f = sminos.sibling_module("sminos_move_journal"), Findings()
    path = J.files(op, "model.json")
    if (J.get(path) or {}).get("judged") == name:
        return []
    to, asked = ((J.read(op) or {}).get("peer") or {}).get("machine") or link.host, {"only": ("settings", "route", "models")}
    try:
        far = insisted(link, asked, Looks(AGAIN_S))
    except Exception as e:  # noqa: BLE001 — no answer is no yes
        f.refuse("model", "Whether %s has a way to %s, which the session was switched to, could not be told: %s" % (to, name, sentence(e)) + end_of(sentence(e)))
        return f.refusals
    judge_answers(f, to, asked, far)
    judge_models(f, to, far, {"models": {"names": offered_here(op, None)}}, name)
    if not f.refusals:
        J.put(path, {"judged": name}, durable=False)
    return f.refusals


# ------------------------------------------------------------------ words


def words(report):
    """The report as the verb prints it: the verdict, what stands in the
    way, what comes and stays, what the session would miss."""
    facts, cargo = report["facts"], report["cargo"]
    name, to = facts["name"], facts["to"]
    out = []
    if report["refusals"]:
        out.append("%s cannot move to %s now:" % (name, to))
        out += ["  - " + r["text"] for r in report["refusals"]]
    else:
        out.append("%s can move to %s." % (name, to))
    ssh = facts.get("ssh") or {}
    if ssh.get("there"):
        out.append("By ssh %s is reached as `%s`%s." % (to, ssh["there"], ", and reaches %s as `%s`" % (
            facts["from"], ssh["back"]) if ssh.get("back") else ""))
    if cargo["items"] or cargo["bytes"]:
        disk = next(iter((facts.get("there") or {}).get("disk", {}).values()), None)
        room = " (%s is free there)" % size(disk["free"]) if disk else ""
        out += ["", "%s comes along%s:" % (size(cargo["bytes"]), room)]
        shown = [i for i in cargo["items"] if i["bytes"] >= max(cargo["bytes"] // 100, 1)][:LISTED]
        out += ["  %9s  %s" % (size(i["bytes"]), i["what"]) for i in shown]
        rest = cargo["bytes"] - sum(i["bytes"] for i in shown)
        if rest > 0 and len(shown) < len(cargo["items"]):
            out.append("  %9s  %d smaller things" % (size(rest), len(cargo["items"]) - len(shown)))
        if cargo["large"]:
            out.append("`--without <folder>` leaves one of the large ones: %s." % some(
                ("%s (%s)" % (path, size(n)) for path, n, _ in cargo["large"]), 5))
        if cargo["seconds"]:
            out.append("Most of it is copied while the session works on, in about %s." % span(cargo["seconds"]))
    stays = list(cargo["left"]) + commands_left(facts.get("running"))
    if stays:
        out += ["", "Stays on %s:" % facts["from"]] + ["  - " + s for s in stays[:LISTED]]
        if len(stays) > LISTED:
            out.append("  - and %d more" % (len(stays) - LISTED))
    if report["warnings"]:
        out += ["", "To know before:"] + ["  - " + w["text"] for w in report["warnings"]]
    if facts.get("used_cut"):
        out += ["", facts["used_cut"]]
    # A difference already said as something to know is not said twice.
    said = " ".join(w["text"] for w in report["warnings"])
    more = [d for d in report["differs"] if ":" not in d or d.split(": ", 1)[1].rstrip(".") not in said]
    more = [d for d in more if not (d.startswith("`gh`") and "`gh`" in said)]
    if more:
        out += ["", "Other than here:"] + ["  - " + from_here(d, to) for d in more]
    return "\n".join(out)


def from_here(text, to):
    """A sentence of the notice, which is read at the destination, as this end says it."""
    text = re.sub(r"\bthis machine\b", to, text, flags=re.I)
    return re.sub(r"\bhere\b", "there", text)


def command_name(c):
    return " ".join(str(c.get("description") or c.get("command") or c.get("task") or "").split())[:100]


def commands_left(running):
    """The commands that go on running at the source (rest.running), as the loops' owners named them."""
    return ["a running command, followed from there: %s" % command_name(c) for c in (running or {}).get("commands") or ()]


def size(n, unit=None):
    if unit:
        return "%d GB" % round(n / unit)
    if n >= GB:
        return "%.1f GB" % (n / GB)
    return "%d MB" % round(n / 10 ** 6) if n >= 10 ** 6 else "%d KB" % -(-n // 1000)


def span(seconds):
    return "%d s" % round(seconds) if seconds < 120 else "%d min" % round(seconds / 60) if seconds < 7200 \
        else "%d h" % round(seconds / 3600)


def some(names, most=LISTED):
    names = list(names)
    return ", ".join(names[:most]) + (" and %d more" % (len(names) - most) if len(names) > most else "")


def end_of(text):
    return "" if str(text).rstrip().endswith((".", "!", "?")) else "."


def short_path(path, home):
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def remote_path(path, home):
    """A path as a word of a shell there."""
    short = short_path(path, home)
    return "~/" + shlex.quote(short[2:]) if short.startswith("~/") else short if short == "~" else shlex.quote(path)


def numbers(version):
    return tuple(int(x) for x in re.findall(r"\d+", str(version or ""))[:3])


def os_name(platform):
    return {"darwin": "macOS", "linux": "Linux"}.get(platform, str(platform))


if __name__ == "__main__":
    main(sys.argv[1:])
