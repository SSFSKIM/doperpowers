#!/usr/bin/env python3
"""sminos_policy — the machine's policy (DC7 of the desk; DX6's policy, §6).

The daemon is the execution boundary: nothing from outside this machine runs,
and no message written elsewhere is delivered, unless the machine's policy
admits it. The policy is the owner's, kept in `daemon/policy.json` (mode
0600, written whole) and edited through `sminos daemon policy`; it is read at
every use, so an edit holds from the next delivery on, and the uplink
publishes it in DX4's `machine` presence.

    {"read_only": <bool>, "ceiling": <permission mode>, "auto_trust": <bool>,
     "check_arrival": <bool>}

- `read_only`: when set, nothing that came from outside the machine is
  delivered — an event whose writer is another machine's or the hub's
  (`hub/<member>`) is recorded in the log, settled undelivered, and reported
  `refused-read-only` — while events written on the machine itself deliver
  as before. Every RPC is refused too (sminos_rpc).
- `ceiling`: the loosest permission mode a session spawned from outside may
  run under (sminos_rpc). Absent, it is the mode the user's own settings give
  (`permissions.defaultMode` in ~/.claude/settings.json, read and never
  written; the engine's `default` when they name none).
- `auto_trust`: whether a spawn Claude Code refuses because it was not told
  to trust the folder has sminos tell it so, within sminos_trust's limits.
  Absent: yes. It is this machine's alone: no endpoint is told of it, and
  its word leaves it as it is.
- `check_arrival`: whether a message a session's engine dropped is sent
  again, and further ones held back while many wait unread there
  (sminos_arrival). Absent: yes. This machine's alone, as `auto_trust` is.

No file is the default policy: not read-only, the settings' ceiling. A file
that cannot be read as a policy is read as read-only — the owner meant
something, and the boundary fails closed — and said in daemon.log.

On a machine cut over to its endpoint (RL10, sminos_rl10) the endpoint's
policy is the machine's, and the file is its mirror: each `policy` the
endpoint sends is written whole (`take_endpoint`), with the endpoint's last
word kept beside it (`endpoint`). `sminos daemon policy` writes the file as
everywhere, and the uplink, finding it differs from that last word
(`unsent_change`), asks the endpoint (`policy-set`), whose answer writes the
file again. RL10 names the ceiling as O10 does (`wire_policy`): a mode, or
`settings` for the user's settings' defaultMode — a file naming no ceiling.

The known checkouts of a project (where a spawn from outside may run) are
the working directories its sessions joined from on this machine, the
project's own root, and the locations of it this machine declared (the
org frame's `locations`, kept in daemon/org.json).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402

POLICY_FILE = "policy.json"
HERE = ("auto_trust", "check_arrival")   # this machine's alone, on where the file says nothing: no endpoint knows them
MODES = sminos.PERMISSION_MODES  # least permissive first
FROM_SETTINGS = "settings"
_SAID = {"bad": None}


def policy_path():
    return os.path.join(sminos.root(), "daemon", POLICY_FILE)


def settings_mode():
    """The default mode the user's own settings give (§6): their
    `permissions.defaultMode` as written, else the engine's `default`
    (missing or malformed settings included, as the engine reads them)."""
    try:
        mode = ((sminos.json_at(os.path.join(sminos.home_dir(), ".claude", "settings.json")) or {})
                .get("permissions") or {}).get("defaultMode")
    except (OSError, ValueError, AttributeError):
        mode = None
    return mode if isinstance(mode, str) and mode else "default"


def stored():
    """The policy file as the owner left it: {} when there is none; None when
    it is no policy (unreadable, not JSON, or fields of the wrong kind)."""
    try:
        d = sminos.json_at(policy_path())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("read_only", False), bool) \
            or ("ceiling" in d and d["ceiling"] not in MODES) \
            or any(k in d and not isinstance(d[k], bool) for k in ("allow_peer_rpc", *HERE)):
        return None
    return d


def load():
    """The policy in force: {"read_only", "ceiling", "ceiling_from"} —
    `ceiling_from` "policy" or "settings". A file that is no policy reads as
    read-only (said once in daemon.log while it stays so)."""
    d = stored()
    if d is None:
        if _SAID["bad"] != policy_path():
            _SAID["bad"] = policy_path()
            sminos.daemon_log("policy: %s is not a policy the daemon can read; the machine is read-only until "
                              "`sminos daemon policy` writes it again" % policy_path())
        return {"read_only": True, "ceiling": settings_mode(), "ceiling_from": FROM_SETTINGS,
                "allow_peer_rpc": False, "allow_peer_rpc_set": False, **dict.fromkeys(HERE, False), "invalid": True}
    _SAID["bad"] = None
    extra = {"allow_peer_rpc": d.get("allow_peer_rpc", True), "allow_peer_rpc_set": "allow_peer_rpc" in d,
             **{k: d.get(k, True) for k in HERE}}
    if "ceiling" in d:
        return {"read_only": d.get("read_only", False), "ceiling": d["ceiling"], "ceiling_from": "policy", **extra}
    return {"read_only": d.get("read_only", False), "ceiling": settings_mode(), "ceiling_from": FROM_SETTINGS, **extra}


def machine_policy():
    """The policy in force with its ceiling resolved to a mode: {read_only,
    ceiling}. What goes up is `wire_policy`'s."""
    p = load()
    return {"read_only": p["read_only"], "ceiling": p["ceiling"]}


def wire_policy():
    """The policy as RL10 says it (O10's): the ceiling a permission mode, or
    `settings` while the file names none — the user's settings' defaultMode,
    which the endpoint reads as `settings` too, so a later change to them
    still holds."""
    p = load()
    out = {"read_only": p["read_only"], "ceiling": p["ceiling"] if p["ceiling_from"] == "policy" else FROM_SETTINGS}
    if p.get("allow_peer_rpc_set"):
        out["allow_peer_rpc"] = p["allow_peer_rpc"]
    return out


def allow_peer_rpc():
    """Whether this machine accepts peer-machine RPCs (defaults to True; fails closed on corrupt policy)."""
    p = load()
    return (not p["read_only"]) and bool(p.get("allow_peer_rpc", True))


def read_only():
    return load()["read_only"]


def outside_origin(e, fresh=False):
    """Whether a log event came from outside this machine: its writer is the
    hub's (`hub/<member>`), `legacy/…`, or another machine's. A writer this
    machine used under a former name, for a session it held then, is its own
    (sminos.is_self; `fresh`, by the identity its file holds now)."""
    head, _, _ = str(e.get("writer") or "").rpartition("/")
    return not (head and sminos.is_self(head, sminos.writer_session(e.get("writer") or ""), fresh))


_INSTALLS = {}


def plugin_installs():
    """Where the engine installs plugins on this machine: `plugins/` of the
    default config dir and of each config dir a session's hook recorded,
    each as written and as it resolves (a `plugins` that is a link
    included). Resolved once for a set of dirs: asked on every tick. A
    root in a protected folder (sminos.withheld) is not resolved: it is held
    as written alone."""
    dirs = tuple(sorted({sminos.config_dir({})} | {d for d in sminos.recorded_config_dirs().values() if d}))
    held = _INSTALLS.get(dirs)
    if held is None:
        roots = [os.path.join(os.path.abspath(d), "plugins") for d in dirs]
        held = list(dict.fromkeys(roots + [os.path.realpath(r) for r in roots if not sminos.withheld(r)]))
        _INSTALLS.clear()
        _INSTALLS[dirs] = held
    return held


def under_any(path, roots):
    """Whether `path`, as given (the caller resolves it where it holds the
    resolved form), is one of `roots` or beneath one."""
    return any(path == r or path.startswith(r + os.sep) for r in roots)


def plugin_install(path):
    """Whether `path`, as written, is under an engine config dir's
    `plugins/` on this machine (plugin_installs, which holds each root as
    written and as it resolves): never a checkout (known_checkouts says
    why), so never a declared location either (sminos.declared_here).
    Reads no file system: the path may be in a protected folder
    (sminos.read_refused), and a declared location's is already canonical."""
    return under_any(os.path.abspath(path), plugin_installs())


def install_shaped(path):
    """Whether another machine's `path` is under an engine config dir's
    `plugins/` as engines lay one out by default (`.claude/plugins/…`), or
    under one of this machine's (plugin_install's roots, as written): what
    this machine can tell of another's installs from a path alone, for a
    location that machine's directory record still lists (ListEnv)."""
    parts = os.path.normpath(path).split(os.sep)
    return any(a == ".claude" and b == "plugins" for a, b in zip(parts, parts[1:])) \
        or under_any(os.path.normpath(path), plugin_installs())


def known_checkouts(project, here=None, *, safe=None):
    """[{path, branch}]: the project's root while it is still a directory of
    the project (its .smns still names it), every working directory a
    session of the project joined from on this machine that is still a
    directory of this project, and every location of it this machine
    declared (org.json's `locations`, sminos.declared_here) that resolves
    to it — the checkouts a spawn from outside may run in (sminos_rpc), as
    DX4's `machine` presence offers them. A machine project's are its
    declared locations alone: a stray's directory resolves to it, and is no
    checkout. `here`: {session: the directory it joined from} of those
    sessions, as a reader that just read the project's view holds it (the
    uplink's session plane); else the view is read. Each directory is
    looked at once, however many sessions joined from it. A directory under
    an engine config dir's `plugins/` (a marketplace clone, the plugin
    cache) is none: an update replaces it whole, so a thread started there
    loses its directory, and its work would land in an installed plugin."""
    installs = plugin_installs()

    def usable(path):
        # The privacy guard first (safe, read_refused): the install check reads no file system.
        if not (safe(path) if safe else not sminos.read_refused(path) and os.path.isdir(path)):
            return False
        return not under_any(os.path.abspath(path), installs)

    paths = []
    if sminos.project_kind(project) != "machine":
        # A directory this process may not look at (sminos.read_refused) is
        # no checkout it can vouch for.
        if project.root and usable(project.root):
            root = sminos.resolve_project(project.root)
            if root is not None and root.id == project.id:
                paths.append(project.root)
        if here is None:
            here = {}
            for sid, r in sminos.view_of(project, titles=False).info.items():
                j = (r or {}).get("joined") or {}
                machine = str(j.get("machine") or "")
                if not machine or sminos.is_self(machine, sid):
                    here[sid] = str(j.get("cwd") or "")
        for cwd in dict.fromkeys(here.values()):
            if not cwd or not usable(cwd):
                continue
            p = sminos.resolve_project(cwd)
            if p is not None and p.id == project.id:
                paths.append(cwd)
    seen = {os.path.realpath(p) for p in paths}
    for loc in sminos.declared_here(project.id):
        if loc.path in seen or not usable(loc.path):
            continue
        p = sminos.resolve_project(loc.path)
        if p is not None and p.id == project.id:
            paths.append(loc.path)
            seen.add(loc.path)
    return [{"path": p, "branch": git_branch(p)} for p in dict.fromkeys(paths)]


def git_branch(path):
    """The branch checked out at `path`, read from git's HEAD without running
    git; "" when detached, not a checkout, or one whose metadata this
    process may not read (sminos.git_refused)."""
    d = os.path.abspath(path)
    if sminos.git_refused(d):
        return ""
    while True:
        dot = os.path.join(d, ".git")
        if os.path.exists(dot):
            break
        parent = os.path.dirname(d)
        if parent == d:
            return ""
        d = parent
    try:
        # Asked for every member each tick; git writes these files whole, by
        # rename, so a stat tells one unchanged (sminos.file_bytes).
        if os.path.isfile(dot):
            line = sminos.file_bytes(dot).decode().strip()
            dot = os.path.join(d, line[len("gitdir:"):].strip()) if line.startswith("gitdir:") else ""
        if sminos.read_refused(dot):
            return ""
        head = sminos.file_bytes(os.path.join(dot, "HEAD")).decode().strip()
    except OSError:
        return ""
    return head[len("ref: refs/heads/"):] if head.startswith("ref: refs/heads/") else ""


ENDPOINT = "endpoint"   # the policy file's record of the endpoint's last word (RL10)


def endpoint_policy(frame):
    """An endpoint's policy (a `policy` frame, a welcome's), checked:
    {read_only, ceiling, allow_peer_rpc?}, the ceiling a mode or `settings`;
    None when it is none."""
    if not (isinstance(frame, dict) and isinstance(frame.get("read_only"), bool)
            and frame.get("ceiling") in MODES + (FROM_SETTINGS,)):
        return None
    if "allow_peer_rpc" in frame and not isinstance(frame["allow_peer_rpc"], bool):
        return None
    out = {"read_only": frame["read_only"], "ceiling": frame["ceiling"]}
    if "allow_peer_rpc" in frame:
        out["allow_peer_rpc"] = frame["allow_peer_rpc"]
    return out


def changing():
    """Held by each reader that then writes the file whole (an `--auto-trust
    off` beside the endpoint's word would else be written over)."""
    os.makedirs(os.path.dirname(policy_path()), mode=0o700, exist_ok=True)
    return sminos.flocked(policy_path() + ".lock")


def take_endpoint(p):
    """The endpoint's policy written as the machine's, with its record: a
    ceiling of `settings` is the file naming none."""
    with changing():
        _take_endpoint(p)


def _take_endpoint(p):
    body = {"read_only": p["read_only"], **({} if p["ceiling"] == FROM_SETTINGS else {"ceiling": p["ceiling"]})}
    if "allow_peer_rpc" in p:
        body["allow_peer_rpc"] = p["allow_peer_rpc"]
    here = stored()   # the endpoint knows nothing of these; what a file that is no policy said of them is unknown
    for k in HERE:
        if here is None or k in here:
            body[k] = here is not None and here[k]
    body[ENDPOINT] = dict(p)
    write(body)


def unsent_change():
    """{field: value} of the policy in force where it differs from the
    endpoint's last word, which the file records: a change made here since;
    {} when there is none, when the endpoint never spoke, or when the file
    is no policy (the endpoint's next word writes it whole)."""
    d = stored()
    heard = endpoint_policy(d.get(ENDPOINT)) if d else None
    if heard is None:
        return {}
    now = wire_policy()
    diff = {k: now[k] for k in ("read_only", "ceiling") if now[k] != heard[k]}
    if now.get("allow_peer_rpc", True) != heard.get("allow_peer_rpc", True):
        diff["allow_peer_rpc"] = now.get("allow_peer_rpc", True)
    elif "allow_peer_rpc" in now and "allow_peer_rpc" not in heard:
        diff["allow_peer_rpc"] = now["allow_peer_rpc"]
    return diff


def write(d):
    path = policy_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    sminos.write_json(path, d)


def admit_peer_mode(requested, policy=None):
    """None if allowed, otherwise the refusal. Peer launches never exceed auto."""
    mode = "auto" if requested in (None, "") else requested
    p = load() if policy is None else policy
    ceiling = None if p.get("invalid") else p.get("ceiling")
    if ceiling not in MODES or mode not in MODES or MODES.index(mode) > min(MODES.index(ceiling), MODES.index("auto")):
        return "above-ceiling", "permission mode %r is not admitted (host ceiling %r, peer maximum auto)" % (mode, ceiling)
    return None


def peer_base():
    return os.environ.get("SMINOS_CHECKOUTS_DIR") or os.path.join(sminos.home_dir(), "Developer", "GitHub")


def unsafe_peer_path(path):
    """Why a spawn another machine asks for may not run in `path`, or "".
    All sources, including previously known roots, must stay in the home."""
    if not os.path.isabs(path):
        return "it is no absolute path (or ~/...)"
    asks = "macOS asks the person before anyone reads it"
    if sminos.read_refused(path):
        return asks
    real, home = os.path.realpath(path), os.path.realpath(sminos.home_dir())
    if not (real == home or real.startswith(home + os.sep)):
        return "it is outside the home folder"
    if sminos.read_refused(real):
        return asks
    if not os.path.isdir(real):
        return "there is no such folder"
    return "its repository is in a folder macOS asks the person about" if sminos.git_refused(real) else ""


def safe_peer_path(path):
    return not unsafe_peer_path(path)


def peer_checkouts_for(project):
    return peer_checkouts(project)


def peer_checkouts(project=None):
    """Known checkouts and fresh direct children, by canonical path and actual project.
    A directory that merely falls back to the machine project is not a checkout."""
    projects = [project] if project is not None else sminos.known_projects()
    paths = [item["path"] for proj in projects for item in known_checkouts(proj, safe=safe_peer_path)]
    base = peer_base()
    if safe_peer_path(base):
        try:
            paths.extend(os.path.join(base, n) for n in sorted(os.listdir(base)) if not n.startswith("."))
        except OSError:
            pass
    out, installs = {}, plugin_installs()
    for path in dict.fromkeys(paths):
        if not safe_peer_path(path):
            continue
        real = os.path.realpath(path)
        if under_any(real, installs):   # a base's child that links into a marketplace clone, say (known_checkouts)
            continue
        proj = sminos.resolve_project(real, fresh=True)
        if proj is None or sminos.guessed(proj) or (project is not None and proj.id != project.id):
            continue
        if sminos.project_kind(proj) == "machine" and not any(
                loc.hub and loc.path == real for loc in sminos.declared_here(proj.id)):
            continue
        if not sminos.hub_synced(proj.hub) or sminos.org_retired(proj.id):
            continue
        out[real] = {"real": real, "path": path, "branch": git_branch(real)}
    return list(out.values())


def describe(p):
    lines = [
        "read-only: %s" % ("yes — nothing written outside this machine is delivered" if p["read_only"] else "no"),
        "ceiling: %s (%s)" % (p["ceiling"], "set here" if p["ceiling_from"] == "policy" else "from your settings' defaultMode"),
    ]
    if p.get("allow_peer_rpc_set"):
        lines.append("peer-rpc: %s" % ("on (set here)" if p.get("allow_peer_rpc", True) else "off — peer-machine RPCs refused"))
    if not p["auto_trust"]:
        lines.append("auto-trust: off — a spawn into a folder Claude Code was not told to trust is refused")
    if not p["check_arrival"]:
        lines.append("check-arrival: off — a message a session's engine drops is not sent again, and none is held back")
    return "\n".join(lines)


def cmd_policy(a):
    """`sminos daemon policy [--read-only on|off] [--ceiling MODE|settings] [--peer-rpc on|off]
    [--auto-trust on|off] [--check-arrival on|off]`: shows the machine's policy, or changes it and shows the result. A change
    nudges the daemon, whose uplink publishes it at once."""
    peer_rpc = getattr(a, "peer_rpc", None)
    here = {k: getattr(a, k) for k in HERE if getattr(a, k, None) is not None}
    if a.read_only is None and a.ceiling is None and peer_rpc is None and not here:
        print(describe(load()))
        return
    if a.ceiling is not None and a.ceiling not in MODES + (FROM_SETTINGS,):
        sminos.die("the ceiling is one of %s, or `%s` for your settings' defaultMode" % (
            ", ".join(MODES), FROM_SETTINGS))
    try:
        with changing():
            _change(a, peer_rpc, here)
    except OSError as e:
        sminos.die("the policy could not be written to %s: %s" % (policy_path(), e), 1)
    sminos.nudge_daemon()
    print(describe(load()))
    if (a.read_only, a.ceiling, peer_rpc) != (None, None, None) and sminos.sibling_module("sminos_rl10").cut_over():
        print("This machine's policy is its endpoint's: the daemon's uplink asks the endpoint for this change, and "
              "the policy settles on its answer.")


def _change(a, peer_rpc, here):
    d = stored()
    if d is None:
        # A file that was no policy read as read-only, trusting no folder and checking no arrival: a change keeps
        # that unless it says.
        d = {"read_only": True, **dict.fromkeys(HERE, False)}
    if a.read_only is not None:
        d["read_only"] = a.read_only == "on"
    if a.ceiling == FROM_SETTINGS:
        d.pop("ceiling", None)
    elif a.ceiling is not None:
        d["ceiling"] = a.ceiling
    if peer_rpc is not None:
        d["allow_peer_rpc"] = peer_rpc == "on"
    d.update((k, v == "on") for k, v in here.items())
    d.setdefault("read_only", False)
    write(d)
