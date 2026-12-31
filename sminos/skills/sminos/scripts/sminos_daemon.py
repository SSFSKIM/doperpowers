#!/usr/bin/env python3
"""sminos_daemon — the mirror and the daemon (§8 of the .smns design).

A project whose .smns names a remote, and no desk hub, keeps its log/ as a
git working tree of that remote: the MIRROR. A hub project syncs through its
hub alone (the uplink), never through git: two live transports writing the
same writer files would bring back the conflicts one writer per file
removed; its remote is only the log's archive, which the one machine the hub
designates writes from a clone of its own (sminos_archive.py). Every machine writes only files named after itself,
so integrating the remote never conflicts; `machines/<machine>.json` claims a
name for one instance (`$SMINOS_HOME/daemon/machine.json`), and a daemon that finds
its name claimed by another instance refuses to run.

The sync invariant: local events are committed before anything from the
remote is integrated. `log/.sync.lock` is taken shared by every appender and
exclusive here, for the phases that touch the working tree and for nothing
else — the fetch and the push wait on the network outside it, each bounded,
so an unreachable remote never stalls a `say` or a Stop export. The
integration phase commits whatever was appended during the fetch and merges
under one hold. One sync per project at a time (`log/.sync-op.lock`);
`project init --hub` takes the same lock to make a mirrored project a hub
project, and every git phase reads .smns again under it, so what is left of
a tick that began before the switch neither integrates nor pushes.

The daemon is one process per machine. `daemon tick` is one iteration over
every project known here, each in the order of §8:

  1. integrate   (mirrored projects) commit, fetch, merge — the daemon
                 attaches a mirror it has not seen before
  2. reconcile   as every reading verb does
  3. publish     (hub projects) a local member joined under a former name
                 of this machine joins again under its name now; (mirrored
                 and hub projects) `state` once a word has held for two
                 ticks, the first at once; (hub projects) an own snapshot
                 the hub withheld, restated once (restate_withheld);
                 (every project) `renamed` on a harness rename
  4. deliver     everything owed to a local member, through deliver_next
  5. push        (mirrored projects) commit what the tick appended, push
  6. archive     (hub projects with a remote, on the machine the hub
                 designates) copy the log into the archive clone, push
  7. derive      every five minutes, `derive --all --refreshes 2` as a child it does not wait on;
                 and the sweep of the bridges' files and of join overrides

Before the first, every running session of this machine is mapped to its
project (sminos.record_project), which registers a project not known here
yet — a .smns committed under a live session — so it is ticked this tick and
the session moves within one interval (§1a of the org directory's design).

`daemon run` runs the same duties on the projection (sminos_loop: facts,
obligations and deadlines instead of a tick of every project), and beside it
supervises the uplink to the machine's endpoint (`daemon uplink`,
sminos_uplink.py, over RL10) as a child process it restarts with backoff — a
process, not a thread, because sminos's caches are module globals the loop
clears, and so a hang or a crash of either side never stops the other.
Before the cutover it only probes the endpoint
(`daemon probe`). When its scripts change (a plugin update), it stops the
uplink and executes itself again in the same process, so the service manager
sees no exit and its restart throttle never holds the machine off its
endpoint. `install`
writes the machine's service, a launchd agent on macOS or a systemd user unit
on Linux (it loads nothing); `status` prints the last tick per project.
"""

import contextlib
import fcntl
import glob
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import uuid as uuidlib
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402
import sminos_profile as profile  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402

# The fetch and the push wait on the network, never under .sync.lock, each at
# most this long; SMINOS_GIT_TIMEOUT overrides it (tests).
GIT_TIMEOUT = 30
# A push the remote rejected because it moved is retried, after another fetch
# and integration, this many times.
PUSH_RETRIES = 3
# `derive --all` runs at most this often, so a member's first line (and name)
# comes within about this long of its model's tenth tool call: a run that
# refuses everyone costs about a second (measured on the owner's MacBook,
# 39 projects, 2026-10-21), and the six-hour spacing of a member's later
# derives is derive's own. SMINOS_DERIVE_EVERY overrides it in seconds, and a
# value of 0 or less turns derivation off.
DERIVE_EVERY = 300
# Each run forks at most this many members that already have a derived line
# (their lines are due only every six hours), so a run's forks, one after
# another and each up to two minutes, hold a first line back for minutes at
# most; first lines go before them and are not capped.
DERIVE_REFRESHES = 2
# The uplink is restarted after this many seconds, doubling from 1 while it
# keeps exiting within the bound; one that ran longer starts the count again.
UPLINK_BACKOFF_MAX = 60
# A stopped uplink has this long to end after SIGTERM before it is killed:
# its stream's close, then up to the plane's STOP_SAVE_SECONDS (5) saving the
# builds it holds, so the next uplink loads them rather than parsing.
UPLINK_STOP_GRACE = 8
# The pid of the `daemon run` that spawned an uplink, in the uplink's
# environment: it ends whenever its parent is another process.
UPLINK_PARENT_ENV = "SMINOS_UPLINK_PARENT"
# A change to the daemon's code is acted on once its scripts have held still
# this long (a git pull in progress finishes first), and at the latest this
# long after it was seen.
CODE_SETTLE = 1.0
CODE_SETTLE_MAX = 10.0
LABEL = "com.doperpowers.sminos-daemon"
PLIST_TEMPLATE = os.path.join(sminos.SCRIPT_DIR, "..", "references", "sminos-daemon.plist")
UNIT = "sminos-daemon.service"
UNIT_TEMPLATE = os.path.join(sminos.SCRIPT_DIR, "..", "references", UNIT)
REJECTED_RE = re.compile(r"\[rejected\]|non-fast-forward|fetch first|\[remote rejected\].*(?:stale|lock)")
_DERIVE = None  # the derivation child this process started, while it may run
_DERIVE_SEEN = [0.0]  # the latest derivation start this process knows of (derive_duty)
# A bridge's kept file outlives its session's end this long (Resume soon after
# keeps the session's model choice); the sweep runs at most this often.
BRIDGE_QUIET_S = 86400
BRIDGE_SWEEP_EVERY = 3600
_BRIDGE_SWEPT = 0.0  # when this process last swept the bridges' files
# A join override (and a launch directory cached) outlives its session's
# transcript's last change this long; the sweep runs at most this often.
OVERRIDE_QUIET_S = 30 * 86400
OVERRIDE_SWEEP_EVERY = 3600
_OVERRIDES_SWEPT = 0.0  # when this process last swept them
# A question sheet's record outlives its session's transcript while it was
# touched within this long (an index that misses a transcript for a moment
# must not cost a sheet); swept on the overrides' spacing.
SHEET_QUIET_S = 3600
# A /clear's note describes the sheet it witnessed (the record directory's
# identity, kept beside the note) while neither the record nor the session's
# transcript has been touched since the note, but this much: the session left
# writes its last as it ends.
CLEARED_TIE_S = 5


class SyncFailed(Exception):
    """A sync phase failed: logged, and the tick goes on with the stale mirror."""


class BecameHub(Exception):
    """The project's .smns names a hub now: git no longer syncs it."""


class MachineClaimed(Exception):
    """This machine's name is claimed by another instance: the daemon refuses
    to run (two machines under one name would write the same files)."""


def git_timeout():
    try:
        return float(os.environ.get("SMINOS_GIT_TIMEOUT") or GIT_TIMEOUT)
    except ValueError:
        return GIT_TIMEOUT


def git(log, *args, timeout=None):
    """git -C log …, never prompting, never signing. In its own process group:
    a timeout kills git and whatever transport it started (an ssh that hangs
    would otherwise hold the pipes open past the bound)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(k, None)
    p = subprocess.Popen(["git", "-c", "commit.gpgsign=false", "-C", log, *args], stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
                         start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        p.communicate()
        raise SyncFailed("git %s in %s timed out after %ds" % (args[0], log, timeout))
    return subprocess.CompletedProcess(p.args, p.returncode, out, err)


def said(p):
    return " ".join((p.stderr or p.stdout or "").split())[:300]


def git_ok(log, *args, timeout=None):
    """A git step the sync cannot go on without."""
    p = git(log, *args, timeout=timeout)
    if p.returncode != 0:
        raise SyncFailed("git %s in %s failed: %s" % (" ".join(args[:2]), log, said(p)))
    return p


def daemon_path(name):
    """A file of this machine's daemon, under $SMINOS_HOME/daemon/ — never at
    the root, whose *.json are the seat records (sminos and the board scripts
    glob them)."""
    d = os.path.join(sminos.root(), "daemon")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, name)


def log_dir(project):
    return os.path.dirname(sminos.writer_path(project, sminos.writer_id()))


def lock(log, name, exclusive=True):
    return sminos.flocked(os.path.join(log, name), exclusive)


@contextlib.contextmanager
def sync_op(log):
    """One sync of a project at a time (`log/.sync-op.lock`), the mirror's
    stale git locks cleared first."""
    with lock(log, ".sync-op.lock"):
        clear_stale_locks(log)
        yield


def clear_stale_locks(log):
    """Remove git's lock files in the mirror older than the git bound. The
    caller holds .sync-op.lock, so no git of ours runs in the mirror: such a
    lock was left by a git killed mid-step (the bound's own kill, a daemon
    killed in a commit), and every sync after it would fail on it — a stale
    index.lock stops the commit, a stale ref lock the fetch. A fresh one is
    left alone."""
    gitdir, bound = os.path.join(log, ".git"), git_timeout()
    for d, dirs, files in os.walk(gitdir):
        if d == gitdir and "objects" in dirs:
            dirs.remove("objects")  # git keeps no lock there worth a walk every tick
        for f in files:
            if not f.endswith(".lock"):
                continue
            path = os.path.join(d, f)
            try:
                age = time.time() - os.stat(path).st_mtime
                if age <= bound:
                    continue
                os.unlink(path)
            except OSError:
                continue
            sminos.daemon_log("removed %s, a git lock %ds old (past the %gs git bound) left by a git killed mid-step"
                              % (path, age, bound))


# ------------------------------------------------------------- the instance


def instance_id():
    """This machine's random instance id, written on first use
    ($SMINOS_HOME/daemon/machine.json)."""
    path = os.path.join(sminos.root(), "daemon", "machine.json")
    for _ in range(2):
        try:
            got = str(sminos.json_at(path).get("instance") or "")   # made once, never rewritten
            if got:
                return got
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError):
            break
        try:
            fd = os.open(daemon_path("machine.json"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        mine = str(uuidlib.uuid4())
        with os.fdopen(fd, "w") as f:
            json.dump({"instance": mine}, f)
            f.write("\n")
        return mine
    raise SyncFailed("%s is unreadable: fix or remove it" % path)


def claim_of(text):
    try:
        return str(json.loads(text).get("instance") or "")
    except (ValueError, AttributeError):
        return ""


def check_claim(log):
    """Refuse when the remote, or this log, holds this machine's name under
    another instance id."""
    name, mine = sminos.host_name(), instance_id()
    theirs = git(log, "show", "origin/main:machines/%s.json" % name)
    held = claim_of(theirs.stdout) if theirs.returncode == 0 else ""
    if not held:
        try:
            with open(os.path.join(log, "machines", name + ".json")) as f:
                held = claim_of(f.read())
        except OSError:
            pass
    if held and held != mine:
        raise MachineClaimed(
            "the machine name %s is claimed by another instance (%s) in %s — this daemon refuses to run. "
            "Events already written under this name cannot be published under another name. "
            "Choose a unique DAEMON_HOST before this registry's first say or attach. If this registry already holds "
            "events, keep the name and remove machines/%s.json from the remote only when the other machine is gone "
            "and pushed nothing under this name, or accept that the pre-attach events stay local"
            % (name, held[:8], log, name))


def write_claim(log):
    path = os.path.join(log, "machines", sminos.host_name() + ".json")
    data = {"machine": sminos.host_name(), "instance": instance_id()}
    try:
        with open(path) as f:
            if json.load(f) == data:
                return
    except (OSError, ValueError):
        pass
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    sminos.write_json(path, data)


# ------------------------------------------------------------- the mirror


def commit_log(log, message):
    """Commit whatever the appenders wrote; the caller holds `.sync.lock`
    exclusive. A first commit is made even with nothing to commit."""
    git_ok(log, "add", "-A")
    if git(log, "rev-parse", "--verify", "-q", "HEAD").returncode == 0 and \
            not git_ok(log, "status", "--porcelain").stdout.strip():
        return
    git_ok(log, "commit", "-q", "--allow-empty", "-m", message)


def attached(project, log):
    if not os.path.isdir(os.path.join(log, ".git")):
        return False
    url = git(log, "remote", "get-url", "origin")
    return url.returncode == 0 and url.stdout.strip() == project.remote


# The mirrors' state as their last sync left them — nothing to commit, nothing
# to push, the remote's main merged (sync_out) — keyed by log directory:
# (mirror_state, the remote it was attached to). A tick whose fetch finds the
# same state, and whose duties appended nothing, has nothing to integrate or
# push, and spends two git processes (the fetch, one look at the refs)
# instead of fourteen.
_SETTLED = {}
_LOOKED = {}   # log directory → the mirror_state this tick's sync_in took after its fetch, for its sync_out


def mirror_state(log, refs=None):
    """What a sync of the mirror reads, as it is now: the remote's main and
    the local branches (one git process, unless `refs` is the look this tick
    took after its fetch), HEAD itself, the work tree as `git add -A` sees
    it (every file but .git and the locks git ignores, by stat), the git
    config (its remote), and the machine's name and instance (the claim)."""
    if refs is None:
        look = git(log, "for-each-ref", "--format=%(refname) %(objectname)", "refs/remotes/origin/main", "refs/heads/")
        if look.returncode != 0:
            return None
        refs = look.stdout
    tree = []
    for d, dirs, files in os.walk(log):
        if d == log and ".git" in dirs:
            dirs.remove(".git")
        dirs.sort()
        for f in sorted(files):
            if f.endswith(".lock"):
                continue
            path = os.path.join(d, f)
            try:
                st = os.lstat(path)
            except OSError:
                return None
            tree.append((os.path.relpath(path, log), st.st_ino, st.st_size, st.st_mtime_ns))
    try:
        head = sminos.file_bytes(os.path.join(log, ".git", "HEAD"))
    except OSError:
        return None
    config = config_key(log)
    return None if config is None else (refs, head, tuple(tree), config, sminos.host_name(), instance_id())


def config_key(log):
    """The mirror's git config by stat (git rewrites it whole, by rename), or None."""
    try:
        st = os.stat(os.path.join(log, ".git", "config"))
    except OSError:
        return None
    return st.st_ino, st.st_size, st.st_mtime_ns


def level(state):
    """Whether a mirror_state's HEAD names a branch at the remote's main, by
    the refs it holds: nothing of it is left to push, whoever committed."""
    head = state[1].decode(errors="replace").strip()
    refs = dict(line.split(" ", 1) for line in state[0].splitlines() if " " in line)
    return head.startswith("ref: ") and bool(refs.get("refs/remotes/origin/main")) \
        and refs.get(head[len("ref: "):]) == refs["refs/remotes/origin/main"]


def settled(project, log, state):
    """Whether the mirror is as its last sync left it (`state`, mirror_state now)."""
    return state is not None and _SETTLED.get(log) == (state, project.remote)


def prepare(project, log):
    """Adopt log/ as a working tree of the remote: init when it is not yet a
    repository, the first commit, the remote. The caller holds .sync-op.lock."""
    with lock(log, ".sync.lock"):
        if not os.path.isdir(os.path.join(log, ".git")):
            git_ok(log, "init", "-q", "-b", "main")
        git_ok(log, "config", "user.name", "sminos")
        git_ok(log, "config", "user.email", "sminos@%s" % sminos.host_name())
        exclude = os.path.join(log, ".git", "info", "exclude")
        os.makedirs(os.path.dirname(exclude), exist_ok=True)
        with open(exclude, "w") as f:
            f.write("# locks are this machine's, never the mirror's\n*.lock\n")
        commit_log(log, "sminos: %s attaches %s" % (sminos.host_name(), project.name))
        if git(log, "remote", "get-url", "origin").returncode == 0:
            git_ok(log, "remote", "set-url", "origin", project.remote)
        else:
            git_ok(log, "remote", "add", "origin", project.remote)


def fetch(log):
    git_ok(log, "fetch", "-q", "origin", timeout=git_timeout())


def ensure_mirrored(project):
    """Raise BecameHub when the project names a hub now: the .smns of the
    checkout the tick read, or the project's registration (project.json) —
    the checkout the uplink reads, whose .smns is read as it is now, or the
    hub it recorded when that checkout is gone. Every checkout of a project
    shares its log, so a hub any of them names bars git (project_path keeps
    a hub checkout registered while it names one). A tick syncs the Project
    it read when it began; `project init --hub` rewrites .smns and registers
    it under .sync-op.lock, which every caller here holds, so a git phase
    that looks again under it never integrates or pushes a project that has
    become a hub project (an .smns changed by any other hand is caught at
    the next phase)."""
    reg = sminos.registration(project.id)
    root = str(reg.get("root") or "")
    for where in dict.fromkeys(r for r in (project.root, root) if r):
        if sminos.names_hub(where, project.id):   # None, a root not read here: the registration decides
            raise BecameHub("%s names a hub now: git no longer syncs %s" % (
                os.path.join(where, sminos.SMNS), project.name))
    # A root this process may not read (sminos.read_refused) is as good as gone: the registration's hub stands.
    if reg.get("hub") is not None and not (root and not sminos.read_refused(root) and os.path.isdir(root)):
        raise BecameHub("%s is registered as a hub project: git no longer syncs it" % project.name)


def integrate(project, log):
    """The integration phase, under one exclusive hold: the claim checked,
    what was appended during the fetch committed, then the remote merged —
    never releasing between the two, so the merge never meets an append."""
    ensure_mirrored(project)
    with lock(log, ".sync.lock"):
        check_claim(log)
        write_claim(log)
        commit_log(log, "sminos: %s" % sminos.host_name())
        if git(log, "rev-parse", "--verify", "-q", "origin/main").returncode != 0:
            return
        merge = git(log, "merge", "-q", "--no-edit", "--allow-unrelated-histories", "origin/main")
        if merge.returncode != 0:
            git(log, "merge", "--abort")
            raise SyncFailed("integrating %s into %s failed: %s" % (project.remote, log, said(merge)))


def ahead(log):
    if git(log, "rev-parse", "--verify", "-q", "HEAD").returncode != 0:
        return False
    if git(log, "rev-parse", "--verify", "-q", "origin/main").returncode != 0:
        return True
    count = git(log, "rev-list", "--count", "origin/main..HEAD")
    return count.returncode != 0 or count.stdout.strip() != "0"


def push(project, log):
    """Commit what was appended and push; a push the remote rejected because
    it moved is retried after another fetch and integration, PUSH_RETRIES
    times. True when something was pushed. The caller holds .sync-op.lock."""
    for attempt in range(PUSH_RETRIES + 1):
        ensure_mirrored(project)
        with lock(log, ".sync.lock"):
            commit_log(log, "sminos: %s" % sminos.host_name())
        if not ahead(log):
            return False
        p = git(log, "push", "-q", "origin", "HEAD:main", timeout=git_timeout())
        if p.returncode == 0:
            return True
        if not REJECTED_RE.search((p.stderr or "") + (p.stdout or "")):
            raise SyncFailed("git push in %s failed: %s" % (log, said(p)))
        if attempt == PUSH_RETRIES:
            raise SyncFailed("git push in %s was rejected %d times: the remote keeps moving" % (log, attempt + 1))
        fetch(log)
        integrate(project, log)
    return False


def sync_in(project):
    """Duty 1: attach on first sight, fetch, integrate. True when it
    integrated; False when the project turned out to be a hub project now
    (BecameHub), with nothing of the remote integrated."""
    log = log_dir(project)
    try:
        with sync_op(log):
            ensure_mirrored(project)
            # Attached as the last sync left it, its config untouched since: no git needed to tell.
            held = _SETTLED.get(log)
            if not (held and held[1] == project.remote and held[0][3] == config_key(log)) \
                    and not attached(project, log):
                prepare(project, log)
            fetch(log)
            # Nothing new from the remote, nothing appended here, the claim as
            # it was: the claim's check, the commit and the merge would each
            # find nothing to do.
            state = mirror_state(log)
            _LOOKED[log] = state
            if not settled(project, log, state):
                _SETTLED.pop(log, None)
                integrate(project, log)
    except BecameHub as e:
        _SETTLED.pop(log, None)
        sminos.daemon_log("sync %s: %s" % (project.name, e))
        return False
    except BaseException:
        _SETTLED.pop(log, None)
        raise
    return True


def sync_out(project):
    """Duty 5: commit what this tick appended and push it. Nothing is pushed
    once the project is a hub project (BecameHub)."""
    log = log_dir(project)
    try:
        with sync_op(log):
            # The refs as this tick's sync_in saw them after its fetch: no git
            # of ours ran since, and one of another process's (an attach, under
            # the same lock) is seen by the next tick's look.
            looked = _LOOKED.pop(log, None)
            if looked is not None and settled(project, log, mirror_state(log, refs=looked[0])):
                return False   # this tick appended nothing, and nothing was left to push
            _SETTLED.pop(log, None)
            pushed = push(project, log)
            if not pushed:
                # Committed, merged, nothing ahead of the remote's main: settled,
                # once the tree is seen clean under the appenders' lock, so what
                # is kept is the committed state and an append meanwhile is not
                # (push commits, then looks at the remote, without the lock).
                with lock(log, ".sync.lock"):
                    if not git_ok(log, "status", "--porcelain").stdout.strip():
                        state = mirror_state(log)
                        if state is not None and level(state):
                            _SETTLED[log] = (state, project.remote)
            return pushed
    except BecameHub as e:
        _SETTLED.pop(log, None)
        sminos.daemon_log("sync %s: %s" % (project.name, e))
        return False
    except BaseException:
        _SETTLED.pop(log, None)
        raise


def attach(project):
    """`sminos project attach`: adopt log/ as a working tree of the remote,
    fetch, integrate (unrelated histories expected on a first attach), and
    push this machine's claim. An unreachable remote ends it after the remote
    is set, leaving the first sync to the daemon."""
    log = log_dir(project)
    try:
        with sync_op(log):
            ensure_mirrored(project)
            prepare(project, log)
            try:
                fetch(log)
            except SyncFailed as e:
                print("attached %s to %s; the remote is unreachable for now (%s) — the daemon syncs once it "
                      "answers" % (project.name, project.remote, e))
                return
            integrate(project, log)
            try:
                push(project, log)
            except SyncFailed as e:
                print("attached %s to %s; the push did not land (%s) — the daemon pushes on its next tick" % (
                    project.name, project.remote, e))
                return
    except (SyncFailed, MachineClaimed, BecameHub) as e:
        sminos.die(str(e), 1)
    print("attached %s to %s" % (project.name, project.remote))


# ------------------------------------------------------------- the duties


def daemon_record(project):
    """This machine's own notes on a project, never mirrored: the last tick's
    result and error, what its duties keep between ticks (the members' words
    that differed from the published one, the former writers said, the
    archive's last run), and `tick`, when the record last changed (tick
    writes it only then; the loop's last tick is last_tick's)."""
    try:
        d = sminos.json_at(os.path.join(project.home, "daemon.json"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def record_changed(record, held):
    """Whether a project's record differs from the one read (`held`) in
    anything but its `tick`, as written (JSON: a tuple reads back a list)."""
    def body(d):
        return json.dumps({k: v for k, v in d.items() if k != "tick"}, sort_keys=True, ensure_ascii=False)
    return body(record) != body(held)


def keep_record(project, record, held):
    """The record written when it changed from `held`, stamped with when."""
    if record_changed(record, held):
        record["tick"] = sminos.now(ms=True)
        sminos.write_json(sminos.project_path(project, "daemon.json"), record)


def publish_state(project, view, record, hold=None, only=None):
    """Duty 3, for a project another machine reads (`shared`): for each local member, a `state` event
    once a word other than the last one published for it has held for two
    consecutive ticks (one tick of persistence drops the flip inside a tool
    round) — the first word at once, so another machine never waits on an
    unpublished member. The word each member was last seen holding while it
    differed (its candidate) is kept in `record` between ticks. Into the
    session's own file. Only another machine reads a published word (a local
    view computes it live), so a project with neither a remote nor a hub
    publishes none.
    A stopped thread's `state` says whether this machine wakes it, and why
    not (X3: `wake` and `why`, which sminos.lifecycle adds for each of its
    writers; a `gone` thread that has not ended says its hold the same way,
    sminos.state_wake); it is written again when either changes while the word does
    not (never when only a failed wake's schedule turns: `why` is `failed`
    due or not).
    `hold` (`daemon run` on the projection, E5's durations): a word is
    published once it has held that many seconds since it was first seen,
    not for two ticks; when each candidate was first seen is kept in
    `record` too (`since`), so a restart keeps its clock. `only` (a set of
    sessions: `daemon run`'s state turn for those alone, its view their
    rows): every other session's candidate is kept as it is.
    Returns how many events it appended."""
    before = record.get("candidates")
    before = before if isinstance(before, dict) else {}
    seen = record.get("since") if isinstance(record.get("since"), dict) else {}
    now = time.time()
    candidates, since, n = {}, {}, 0
    if only is not None:
        candidates = {sid: w for sid, w in before.items() if sid not in only}
        since = {sid: at for sid, at in seen.items() if sid not in only and sid in candidates}
    for m in view.members:
        if not (m.local and m.session) or only is not None and m.session not in only:
            continue
        published = (view.info.get(m.session) or {}).get("state") or {}
        last = published.get("state")
        if m.state == last:
            # For a session that is a thread now (its joined in effect names one; an adopted seat stopped
            # before its adoption included), whatever stamped the state before. Only when lifecycle will stamp
            # what it writes, and so add the value: a write that could not carry it is not made, every tick.
            if last in sminos.HELD_STATES and (m.thread and sminos.threads_module().stamp(m.session) or
                    last == "stopped" and sminos.release_module().app_hold(m.session, project)) and \
                    (published.get("wake") or None, published.get("why") or "") != sminos.state_wake(m.session, last):
                n += len(sminos.lifecycle(project, m.session, "state", required=False,
                                          state=m.state, machine=sminos.host_name()))
            continue
        first = _ts_float(seen.get(m.session)) if before.get(m.session) == m.state else 0.0
        if last is None or (hold is None and before.get(m.session) == m.state) \
                or (hold is not None and first and now - first >= hold):
            n += len(sminos.lifecycle(project, m.session, "state", required=False,
                                      state=m.state, machine=sminos.host_name()))
        else:
            candidates[m.session] = m.state
            if hold is not None:
                since[m.session] = first or now
    record.pop("differed", None)
    record["candidates"] = candidates
    if since:
        record["since"] = since
    else:
        record.pop("since", None)
    return n


def publish_renames(project, view):
    """Duty 3, for every project: a `renamed` when a seat-less local member's
    alias (or its source) moved from the last one the log holds. Rare, and
    the only record of a name change — a line derived from a name the human
    set leaves no `in-charge` of its own. The alias is the one the member goes
    by (sminos.held_alias), so a harness name that would shadow a seat or
    another current member is never published as its alias; a member that
    goes by its short id has the source it joined with (`derived`). Returns
    how many it appended."""
    n = 0
    for m in view.members:
        if not (m.local and m.session) or m.seat is not None:
            continue
        r = view.info.get(m.session) or {}
        known = r.get("renamed") or r.get("joined") or {}
        source = m.name_source or ("derived" if m.alias == m.short else "")
        if known and (m.alias, source) != (str(known.get("alias") or ""), str(known.get("name_source") or "")):
            n += len(sminos.lifecycle(project, m.session, "renamed", required=False, alias=m.alias,
                                      name_source=source, guard=rename_still_due(m.session, r.get("renamed"))))
    return n


def rename_still_due(session, seen):
    """The guard of a rename publish_renames chose from its view: under the
    writer file's lock, the session's latest own `renamed` is still the one
    the view read (`seen`, None for none: a `/clear`'s journaled release, or
    any rename since, is newer), and its record holds no `released` alias
    (sminos_threads.thread_of, read now). A rename chosen before a release
    never undoes it (T1's M3, §6 row 16)."""
    threads = sminos.threads_module()
    mark = (seen.get("writer"), seen.get("seq")) if seen else None

    def due(evs):
        last = next((e for e in reversed(evs) if e["kind"] == "renamed"), None)
        if ((last.get("writer"), last.get("seq")) if last else None) != mark:
            return False
        t = threads.thread_of(session, ended=False)
        return not (t is not None and t["current"] == session and t.get("released"))
    return due


# (project id, session, writer and seq of its `retired`): the retirements of
# this machine's sessions whose title this process has settled. A retired
# session's transcript stops changing, so one look per retirement keeps the
# tick from globbing for every session the project ever ended; a resume and
# a later retirement is another event, looked at again.
_TITLES_SETTLED = set()


def publish_titles(project, view):
    """Duty 3, for a project another machine reads (`shared`): a `titled`
    when the title of a session of this machine (sminos.transcript_title: its
    /rename name, else the harness's generated one) differs from the last one
    the log holds for it, into the session's own file — every tick for a
    local member, once per retirement for a session that has ended (one
    renamed and closed between two ticks is retired by this tick's
    reconciliation before it could be published; one that ended before this
    process ran was never its member). The desk and every other machine's
    views name the session by it, its ended sessions and an offline
    machine's included. The harness re-appends title records thousands of
    times a session, mostly unchanged; only a change is an event. A title
    that cannot be read says nothing, so "" is never published. Returns how
    many events it appended."""
    n = 0
    for m in view.members:
        if m.local and m.session:
            n += publish_title(project, m.session, view.info.get(m.session)) or 0
    for sid, r in view.info.items():
        last = r["latest"]
        if not (last and last["kind"] == "retired" and r["joined"]):
            continue
        key = (project.id, sid, last["writer"], last["seq"])
        if key in _TITLES_SETTLED or not sminos.is_self(str(r["joined"].get("machine") or ""), sid):
            continue
        got = publish_title(project, sid, r)
        if got is not None:
            n += got
            _TITLES_SETTLED.add(key)
    return n


def publish_title(project, session, r):
    """A `titled` for one session of this machine when its title is not
    empty and differs from the last one published (`r`: its _projection
    row). How many it appended; None when the append failed."""
    title = sminos.transcript_title(session)
    if not title or title == sminos.published_title(r):
        return 0
    return len(sminos.lifecycle(project, session, "titled", required=False, title=title)) or None


def rejoin_former(project, view=None):
    """Duty 3, for a hub project: each local member whose latest `joined`
    this machine wrote under a former name joins again under its name now,
    once: the hub takes only `<machine>/…` writers, so otherwise no other
    machine and no browser would see it. Its earlier history stays here — a
    rename or a state published under the former name included — so the new
    writer starts from what the member is now: its alias and name source in
    the `joined`, and its state after it (publish_renames and publish_state
    compare against those former events and would find nothing to say).
    The uplink runs it as it opens the project, so the vector and the upload
    carry it, and the tick runs it too: a former-named `joined` can come at
    any time while the stream is open, from a session whose Claude Code still
    runs a plugin from before the enrollment. Returns how many joined again."""
    if not sminos.machine_identity()[1]:
        return 0
    view = view or sminos.view_of(project, titles=False)
    n = 0
    for m in view.members:
        if not (m.local and m.session):
            continue
        j = (view.info.get(m.session) or {}).get("joined") or {}
        # A writer of its name now is its own, plain or one of its audience streams (P5 O18 D6).
        if not j or sminos.writer_base(str(j.get("writer") or "")) == sminos.writer_id(m.session):
            continue

        try:
            # It is adopted here (its thread record made), so the joined under its name now is stamped.
            sminos.threads_module().ensure(m.session, m.seat, project, view.events)
        except (OSError, sminos.LockBusy) as e:
            sminos.warn("the thread record of %s could not be made: %s" % (m.session[:8], e or "its lock is busy"))

        got = sminos.lifecycle(project, m.session, "joined", required=False,
                               guard=lambda evs, mine=sminos.writer_id(m.session): joined_elsewhere(evs, mine),
                               **sminos.joined_fields(m.alias, m.name_source, *(
                                   j.get(k, "") for k in ("cwd", "worktree", "role", "seat", "by")),
                                   session_kind=str(j.get("session_kind") or m.kind), session=m.session))
        if got:
            n += 1
            if m.state:
                sminos.lifecycle(project, m.session, "state", required=False, state=m.state,
                                 machine=sminos.host_name())
            sminos.daemon_log("%s in %s joined again as %s (it had joined as %s)"
                              % (m.alias, project.name, sminos.host_name(), j.get("machine")))
    return n


def joined_elsewhere(events, mine):
    """rejoin_former's guard: a session's membership in effect (the reducer,
    sminos_threads.in_effect) is a `joined` under another writer than
    `mine`, its writer under this machine's name now."""
    last = sminos.threads_module().in_effect(events)
    return last is not None and last["kind"] == "joined" and sminos.writer_base(last["writer"]) != mine


def enrolled_at():
    """When this machine enrolled at its hub (daemon/identity.json's
    `enrolled`, whole seconds), in epoch seconds; None when it is not
    known."""
    ident = rl10.cutover()
    return sminos._ts_epoch(ident.get("enrolled")) if ident is not None else None


def notice_former_writers(project, view, record):
    """For a hub project: says once in daemon.log, for each writer of a name
    this machine wrote under before it enrolled that appended here after the
    enrollment, whose it is and what moves it. The hub never takes such a
    writer, so what that session writes there — its messages to its human
    included — stays on this machine, and nothing the daemon does moves the
    writer: the process appending to it runs code from before the enrollment
    (most likely a Claude Code's plugin, whose hooks name the writer after
    the host), and only that session can load newer code. An event under a
    former name that carries a code came from the hub, from another machine
    enrolled under that name: no sign. The writers said are kept in
    `record`, and with the projection's cursors, so are those whose late
    events were all the hub's as of the mark of their files
    (`former_checked`: the log is read for one again only once one of its
    files moves, Logs.writer_marks, the events spec's M8)."""
    former = sminos.machine_identity()[1]
    since = enrolled_at() if former else None
    if since is None:
        return
    said = record.get("former_writers")
    said = [w for w in said if isinstance(w, str)] if isinstance(said, list) else []
    names = tuple(sorted(former))
    marks = view.events.writer_marks() if hasattr(view.events, "writer_marks") else None
    due = None
    if marks is not None:
        # The projection's cursors: a writer under a former name not said yet whose latest ts is a second past
        # the enrollment and whose files moved since the last read of it found its late events all the hub's,
        # or nothing of the log is read. Every rolling full turn of a hub project reached here (M7). A ts is a
        # fixed-width UTC string (sminos.now), so one past `after` sorts at or above it, and the writer's highest
        # sorts above that. The mark, not the ts, says whether anything of the writer's changed: a later event
        # may carry an earlier ts (a skewed clock, one millisecond).
        after = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(since + 1))
        checked = record.get("former_checked")
        checked = {w: t for w, t in checked.items() if isinstance(t, str)} if isinstance(checked, dict) else {}
        due = {w: mark for w, (ts, mark) in marks.items()
               if w.partition("/")[0] in former and w not in said and str(ts) >= after and mark != checked.get(w)}
        if not due:
            return
    late = sminos.log_memo(view.events, ("former writers", names, since),
                           lambda events: late_former_writers(events, names, since))
    late = {w: e for w, e in late.items() if w not in said}
    if due is not None:
        # Read, and late events of these none of this machine's (each carries `mac`: the hub's): not read for
        # again until the writer's files move. The record keeps only writers of the log's former names.
        for w, mark in due.items():
            if w not in late:
                checked[w] = mark
        record["former_checked"] = {w: t for w, t in checked.items() if w in marks}
    if not late:
        return
    me = sminos.host_name()
    aliases = {m.session: m.alias for m in view.members if m.session}
    for w, e in sorted(late.items()):
        sid = sminos.writer_session(w)
        sminos.daemon_log(
            "%s in %s still writes as %s, this machine's name before it enrolled as %s (%s at %s): the hub never "
            "takes that writer. That session runs sminos code from before the enrollment, most likely its Claude "
            "Code's plugin: /reload-plugins in it, or a restart, makes it write as %s"
            % (aliases.get(sid) or sid[:8] or w, project.name, w.partition("/")[0], me, sminos.event_ref(e),
               e.get("ts"), me))
        said.append(w)
    record["former_writers"] = said


def late_former_writers(events, former, since):
    """{writer: its latest event}: the writers under a former name (`former`)
    with an event of this machine's (no code: none came from the hub) a
    second past the enrollment (`since`, whole seconds)."""
    late = {}
    for e in events:
        w = e["writer"]
        if w.partition("/")[0] in former and "mac" not in e:
            t = sminos._ts_epoch(e.get("ts"))
            if t is not None and t >= since + 1:
                late[w] = e
    return late


# (project id, session), a channel's (channel id, thread) → what a delivery pass over a held session read
# (held_reads), when that pass found every writer's head held for a fact (a reason its thread is not woken, or a
# failed wake not due yet) and settled nothing: the tick passes the session by while it reads the same.
_HELD_PASSES = {}
# The holds a pass is remembered for (T2's M3): the reasons a thread is not woken, each a fact that stays until a
# file the memory's key holds changes, and `failed`, remembered until its wake falls due. What passes on its own
# (a process starting, a wake in flight, the sweep's moment, an open entry, a lock) changes no file and is never
# remembered.
REMEMBERED = ("config", "transcript", "cwd", "protected", "mode", "failed", "lane")


def _stat_key(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def held_reads(project, view, session):
    """What a delivery pass over a held session reads, as one value, from
    generations that already exist and without enumerating what is owed:
    the log as the view holds it (its merged list, one object until a file
    of the log moves), the session's delivery record, the stores of its
    receipts (an admission rewrites one), the revocation set and the
    machine's policy. The log is compared by identity (held, so never
    reused), the rest by stat."""
    # A projected log (sminos_members.ProjectedLog) by its key, which moves with any file of the log.
    return (getattr(view.events, "key", view.events),
            _stat_key(os.path.join(project.home, "delivered", sminos.reader_key(session) + ".json")),
            _stat_key(sminos.holder_module().home(create=False)), _stat_key(rl10.revoked_path()),
            _stat_key(sminos.sibling_module("sminos_policy").policy_path()), hold_inputs(session))


def hold_inputs(session):
    """Everything the hold of the session read (sminos_wake.hold_key: its
    record, transcript, row, directory and the ceiling's files) and when a
    failed wake falls due; None for a session that is no thread's."""
    t = sminos.threads_module().current_record(session)
    if t is None:
        return None
    wake = sminos.wake_module()
    return wake.hold_key(t, session), wake.due_at(t, session)


def _same_reads(a, b):
    return (a[0] is b[0] or isinstance(a[0], tuple) and a[0] == b[0]) and a[1:] == b[1:]


def _fell_due(reads):
    """Whether a failed wake the remembered pass held for has fallen due since."""
    held = reads[-1]
    return held is not None and held[1] is not None and time.time() >= held[1]


def channel_held_reads(channel, events, thread, session):
    """held_reads for a thread in a channel (CH2's M3): the channel's merged
    log (compared by identity), the thread's delivery record there, and the
    rest as a project's."""
    return (events, _stat_key(os.path.join(channel.home, "delivered", thread + ".json")),
            _stat_key(sminos.holder_module().home(create=False)), _stat_key(rl10.revoked_path()),
            _stat_key(sminos.sibling_module("sminos_policy").policy_path()), hold_inputs(session))


def held_pass_skips(key, reads):
    """Whether a held thread's pass is skipped on the memory of one that ran
    (_HELD_PASSES, `key` its log's id and its thread): what that pass read
    is read the same now (`reads`, None for a session not held) and no
    failed wake fell due since. A memory that does not hold is forgotten.
    The channels' pass asks it (sminos_channels.deliver), as deliver_owed
    asks the same of a project's member."""
    memory = _HELD_PASSES.get(key)
    if memory is not None and reads is not None and _same_reads(memory, reads) and not _fell_due(reads):
        return True
    _HELD_PASSES.pop(key, None)
    return False


def held_pass_keep(key, before, after):
    """Remember a pass that found everything held: what it read before it
    ran, with the delivery record as it left it (`after`)."""
    _HELD_PASSES[key] = before[:1] + after[1:2] + before[2:]


def held_pass_forget(log_id, present):
    """Forget the memories of a log's threads that are no longer passed."""
    for key in [k for k in _HELD_PASSES if k[0] == log_id and k not in present]:
        del _HELD_PASSES[key]


def all_held(result, owed):
    """Whether a delivery pass found every writer of `owed` held at its head
    and settled nothing."""
    outcomes = result["outcomes"]
    return bool(outcomes) and not result["delivered"] and all(sminos.hold_why(o) in REMEMBERED for _, o in outcomes) \
        and {e["writer"] for e, _ in outcomes} == {e["writer"] for e in owed}


def deliver_owed(project, view):
    """Duty 4: for each local member with anything owed to it, deliver_next —
    the same operation the sender's fast path calls — in writer order from
    its settled prefix. Returns (events delivered, the aliases reached).
    What reaches the log for a thread that has ended is settled `recorded`
    (sminos_outcomes.settle_ended_owed), as its end settled what was held
    for it. An event from outside owed to a closed terminal session that is no
    member is reported `recorded` once and stays owed
    (sminos_outcomes.report_closed); to a member this machine holds, once
    after its delivery pass, of what that pass left owed
    (sminos_outcomes.report_held). One a session's engine dropped after its
    bridge took it is reported `failed` once, after its delivery
    (sminos_outcomes.report_refused).

    A session this machine holds (a stopped thread not woken, or whose
    failed wake is not due: T2's §4) is passed by without a delivery pass
    only on the memory of one that ran: a pass in which every writer came
    out held for a fact (REMEMBERED) and nothing settled, while nothing that
    pass read has changed (held_reads, the hold's own inputs among them)
    and the session is still held; a failed wake's memory lasts until it
    falls due. A writer's head the skip passes by is so always an addressed event
    a full pass found nothing to settle for, and a held backlog costs a tick
    that one comparison: no read of the log, no enumeration of the backlog,
    no lock, no ask. The memory of a session that left the view goes."""
    outcomes = sminos.sibling_module("sminos_outcomes")
    try:
        # What reached the log for a thread after it ended is settled as its end settled what was held (M4).
        outcomes.settle_ended_owed(project, view)
    except OSError as e:
        sminos.daemon_log("delivery: what is owed to ended threads of %s could not be settled: %s" % (
            project.name, e))
    try:
        outcomes.report_closed(project, view)
    except OSError as e:
        sminos.daemon_log("delivery: what is owed to closed sessions of %s could not be reported: %s" % (
            project.name, e))
    total, reached = 0, []
    to = sminos.delivery_addressees(project, view.events)
    present = set()
    for m in view.members:
        if not (m.local and m.session) or m.session not in to:
            continue
        key = (project.id, m.session)
        present.add(key)
        held = sminos.hold_for(m.session)
        memory = _HELD_PASSES.get(key)
        reads = held_reads(project, view, m.session) if held else None
        if memory is not None and reads is not None and _same_reads(memory, reads) \
                and not _fell_due(reads):
            continue
        _HELD_PASSES.pop(key, None)
        owed = sminos._owed(to[m.session], m.session, sminos.delivered_load(project, m.session))
        if not owed:
            continue
        result = sminos.deliver_next(project, m)
        if held:
            try:
                outcomes.report_held(project, m.session, to[m.session])
            except OSError as e:
                sminos.daemon_log("delivery: what is held for %s in %s could not be reported: %s" % (
                    m.session[:8], project.name, e))
            # The snapshot taken before the pass, so what moved during it (a receipt admitted) is the next
            # pass's; kept only for a pass that settled nothing and left no outside report owed (one whose write
            # failed is tried again).
            if all_held(result, owed) and not outcomes.held_report_owed(project, m.session, to[m.session]):
                # The delivery record as the pass left it: its own write is the hold it decided (delivered_held),
                # which settles nothing and owes no new pass.
                _HELD_PASSES[key] = reads[:1] + held_reads(project, view, m.session)[1:2] + reads[2:]
        got = result["delivered"]
        if got:
            total += got
            reached.append(m.alias)
    for key in [k for k in _HELD_PASSES if k[0] == project.id and k not in present]:
        del _HELD_PASSES[key]
    try:
        outcomes.report_refused(project, view)
    except OSError as e:
        sminos.daemon_log("delivery: what the sessions of %s dropped could not be reported: %s" % (project.name, e))
    return total, reached


def mirrored(project):
    """Whether git syncs the project: it names a remote and no hub. A hub
    project syncs through its hub alone; its remote is the log's archive."""
    return bool(project.remote) and project.hub is None


# ------------------------------------------------------------- restating a withheld own snapshot
#
# P5 O18 D5 (MAWS #492). The hub's policy registry moves only on a session's
# own `joined` and `state` snapshots. One the hub withholds stays in its
# writer file (HubLog.withhold_own), and every publisher compares against
# that file, so without this the registry's row would stay where it was
# until the session's word or record next changed: for an idle session,
# never. withhold_own owes a restatement of that session and kind
# (owe_restatement), and the next tick writes it (restate_withheld), from
# the record as it is now. A restatement the hub withholds again owes
# nothing more: a cause that holds (a session bound to another machine) is
# not repaired by republishing, and the session's next natural snapshot is
# the next try, so each costs at most one extra position.
#
# RESTATE_FILE, in the project's home: {session: {kind: {writer, seq, ts,
# restating?, restated?}}}: the position withheld (owed), or the
# restatement written for it (`restated`, kept so its own withholding is
# told apart). One entry a session and kind, the latest position: it is
# written by the uplink and the tick under one lock, and the tick holds it
# across the restatement's append, so a refusal of a restatement is never
# taken for a natural snapshot's. A `restated` entry goes when its verdict
# is known, never by age: withheld, owe_restatement drops it; admitted, the
# hub's latest `have` (uplink.json's `archive_have`) holds its position and
# lists it nowhere withheld, and the tick drops it. Before its append the
# tick marks the entry `restating` on disk, and records the restatement as
# soon as it is appended, so a tick that died between the two leaves the
# intent: the next tick adopts the first own event of that kind past the
# withheld position as the restatement, or, with none, restates as usual;
# and a withholding past a `restating` entry's position is taken for the
# restatement's, which owes nothing (erring toward no loop).

RESTATE_FILE = "restate.json"
SNAPSHOT_KINDS = ("joined", "state")


def _restate_path(project):
    return sminos.project_path(project, RESTATE_FILE)


def _restate_held(path):
    try:
        d = sminos.json_at(path)
    except (OSError, ValueError):
        return {}
    out = {}
    for sid, kinds in (d.items() if isinstance(d, dict) else ()):
        for kind, at in (kinds.items() if isinstance(kinds, dict) else ()):
            if kind in SNAPSHOT_KINDS and isinstance(at, dict) and isinstance(at.get("writer"), str) \
                    and type(at.get("seq")) is int and isinstance(at.get("ts"), str):
                out.setdefault(sid, {})[kind] = at
    return out


@contextlib.contextmanager
def _restatements(project):
    """The project's restatements, {session: {kind: entry}}, for the block to
    change under their lock, and a save() that writes them at once, mid-block
    (a session with no entry left omitted); what the block changed since is
    written when it ends without raising."""
    path = _restate_path(project)
    with sminos.flocked(path + ".lock"):
        held = _restate_held(path)
        saved = [json.dumps(held, sort_keys=True)]

        def save():
            now = json.dumps(held, sort_keys=True)
            if now != saved[0]:
                sminos.write_json(path, {sid: kinds for sid, kinds in held.items() if kinds})
                saved[0] = now
        yield held, save
        save()


def _later(e, at):
    """Whether the event `e` sits after the position `at` (both {writer,
    seq, ts}): by seq in one writer, by ts across writers (a session's own
    events go under its streams and its machine's former names too)."""
    if e["writer"] == at["writer"]:
        return e["seq"] > at["seq"]
    return str(e.get("ts") or "") > at["ts"]


def _admitted(project):
    """Whether the hub's latest `have` admitted a position {writer, seq}, as
    uplink.json's `archive_have` keeps it ({have: {writer: seq}, withheld:
    {writer: [seq | [from, to], ...]}}, sminos_hublog.admitted_have): at or
    below its writer's head there and in none of its withheld runs. No
    `have` kept admits nothing."""
    try:
        with open(os.path.join(project.home, sminos.UPLINK_STATE)) as f:
            got = json.load(f)["archive_have"]
        have, withheld = got["have"], got.get("withheld") or {}
        if not (isinstance(have, dict) and isinstance(withheld, dict)):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return lambda at: False

    def admitted(at):
        head, runs, seq = have.get(at["writer"]), withheld.get(at["writer"]), at["seq"]
        if type(head) is not int or head < seq:
            return False
        for r in runs if isinstance(runs, list) else ():
            if r == seq or (isinstance(r, list) and len(r) == 2 and r[0] <= seq <= r[1]):
                return False
        return True
    return admitted


def owe_restatement(project, writer, seq, e):
    """withhold_own's side: the event `e` the hub withheld at writer:seq,
    when it is its writer's session's own `joined` or `state`, is owed a
    restatement — unless a later position of that session and kind is owed
    or restated already — and the daemon nudged. A restatement withheld
    again owes nothing: its entry is dropped (a `restated` one at that
    position, or a `restating` one before it). The same position owed again
    changes nothing, so a refusal seen again repairs a settlement that never
    landed. Returns "owed", "again" (the restatement was withheld) or None
    (nothing owed)."""
    sid = sminos.writer_session(writer)
    if not (sid and isinstance(e, dict) and e.get("kind") in SNAPSHOT_KINDS and e.get("session") == sid):
        return None
    at = {"writer": writer, "seq": seq, "ts": str(e.get("ts") or "")}
    with _restatements(project) as (held, _):
        entry = held.get(sid, {}).get(e["kind"])
        same = entry is not None and (entry["writer"], entry["seq"]) == (writer, seq)
        if entry is not None and (entry.get("restated") and same or entry.get("restating") and _later(at, entry)):
            del held[sid][e["kind"]]
            return "again"
        if entry is not None and _later(entry, at):
            return None
        if not same:
            held.setdefault(sid, {})[e["kind"]] = at
    sminos.nudge_daemon(project.id)
    return "owed"


def restate_withheld(project, view):
    """Duty 3, for a hub project: each snapshot owed a restatement
    (owe_restatement) written again through lifecycle, as the publishers
    write it, so its stream, audience, policyRev and redaction are the
    record's now — a `joined` with the fields of the session's last
    `joined` (sminos.joined_again), a `state` with the member's word now —
    provided the session is still a local member and no later own snapshot
    of that kind was written since (checked under its file's lock). One
    that is no longer owed is dropped; one whose append failed stays owed
    for the next tick; one left `restating` is recovered first (the section
    above); a `restated` one the hub's latest `have` admitted is dropped.
    Returns how many it appended."""
    path = _restate_path(project)
    if not any(_restate_held(path).values()):
        return 0
    members = {m.session: m for m in view.members if m.local and m.session}
    n, admitted = 0, None
    with _restatements(project) as (held, save):
        for sid, kinds in held.items():
            for kind, at in list(kinds.items()):
                if at.get("restated"):
                    admitted = admitted or _admitted(project)
                    if admitted(at):
                        del kinds[kind]
                    continue
                if at.get("restating"):
                    e = next((x for x in sminos.own_events_of(project, sid)
                              if x["kind"] == kind and _later(x, at)), None)
                    if e is not None:
                        kinds[kind] = {"writer": e["writer"], "seq": e["seq"], "ts": e["ts"], "restated": True}
                        save()
                        sminos.daemon_log("restate %s: the hub withheld %s:%d, session %s's %s; a tick that "
                                          "stopped short restated it at %s:%d, taken as its restatement"
                                          % (project.name, at["writer"], at["seq"], sid[:8], kind, e["writer"],
                                             e["seq"]))
                        continue
                m, why, fields = members.get(sid), {}, None
                if m is None:
                    why["no"] = "the session is no member here now"
                elif kind == "joined":
                    fields = sminos.joined_again(sminos.own_events_of(project, sid), sid)
                    if fields is None:
                        why["no"] = "the session's own events hold no joined"
                else:
                    fields = {"state": m.state, "machine": sminos.host_name()}

                def guard(evs, kind=kind, at=at, why=why):
                    if any(x["kind"] == kind and _later(x, at) for x in evs):
                        why["no"] = "a later one was written since"
                    elif kind == "joined" and sminos.latest_membership(evs) != "joined":
                        why["no"] = "the session is no member now"
                    return not why

                got = []
                if not why:
                    at["restating"] = True
                    save()
                    got = sminos.lifecycle(project, sid, kind, guard=guard, required=False, **fields)
                if got:
                    e = got[0]
                    kinds[kind] = {"writer": e["writer"], "seq": e["seq"], "ts": e["ts"], "restated": True}
                    save()
                    sminos.daemon_log("restate %s: the hub withheld %s:%d, session %s's %s; restated at %s:%d"
                                      % (project.name, at["writer"], at["seq"], sid[:8], kind, e["writer"], e["seq"]))
                    n += 1
                elif why:
                    del kinds[kind]
                    save()
                    sminos.daemon_log("restate %s: the hub withheld %s:%d, session %s's %s; not restated: %s"
                                      % (project.name, at["writer"], at["seq"], sid[:8], kind, why["no"]))
                else:
                    at.pop("restating", None)   # the append failed: owed, for the next tick
    return n


def shared(project):
    """Whether another machine reads the project's log, through git or a hub."""
    return bool(project.remote) or project.hub is not None


def tick(project, all_seats=None, record=None):
    """One tick of one project, its duties in §8's order. `all_seats` is the
    seat read the caller shares across projects; `record`, the project's
    record as the caller read it (daemon_record). The record is written only
    when the tick changed it: a quiet project's tick writes nothing."""
    out = {"integrated": False, "reconciled": 0, "published": 0, "delivered": 0, "pushed": False,
           "archived": False, "to": [], "error": ""}
    errors = []
    record = daemon_record(project) if record is None else record
    held = json.loads(json.dumps(record))
    if mirrored(project):
        try:
            out["integrated"] = sync_in(project)
        except SyncFailed as e:
            errors.append(str(e))
    view = sminos.view_of(project, all_seats, titles=False)
    out["reconciled"] = view.reconciled
    if project.hub is not None:
        rejoined = rejoin_former(project, view)
        if rejoined:
            # Read again, so what is published next compares against the joined just written.
            out["published"] = rejoined
            view = sminos.view_of(project, all_seats, titles=False)
        notice_former_writers(project, view, record)
    if shared(project):
        out["published"] += publish_state(project, view, record) + publish_titles(project, view)
    if project.hub is not None:
        out["published"] += restate_withheld(project, view)
    out["published"] += publish_renames(project, view)
    out["delivered"], out["to"] = deliver_owed(project, view)
    sminos.sibling_module("sminos_release").project_pass(project, view)   # what is held for a release, listed
    if out["integrated"]:
        try:
            out["pushed"] = sync_out(project)
        except SyncFailed as e:
            errors.append(str(e))
    if project.hub is not None and project.remote:
        out["archived"], error = sminos.sibling_module("sminos_archive").duty(project, record)
        if error:
            errors.append("archive: %s" % error)
    out["error"] = "; ".join(errors)
    if out["error"] and out["error"] != record.get("error"):
        # Logged when it changes: an unreachable remote is one line, not one a tick.
        sminos.daemon_log("sync %s: %s" % (project.name, out["error"]))
    record.update({"result": out, "error": out["error"]})
    # The project registered as this tick read it off its .smns (project.json,
    # written only when that moved): the uplink's hub_projects reads it, so a
    # checkout whose .smns leaves the hub is taken off the stream.
    sminos.project_path(project, "daemon.json")
    keep_record(project, record, held)
    return out


def tick_line(project, out):
    """A tick's outcome in one line: `<project>: synced · reconciled N ·
    published N · delivered N [to a, b] · pushed`."""
    bits = []
    if mirrored(project):
        bits.append("synced" if out.get("integrated") else "not synced")
    bits.append("reconciled %d" % (out.get("reconciled") or 0))
    if shared(project) or out.get("published"):
        bits.append("published %d" % (out.get("published") or 0))
    to = out.get("to") or []
    bits.append("delivered %d%s" % (out.get("delivered") or 0, (" to " + ", ".join(to)) if to else ""))
    if out.get("pushed"):
        bits.append("pushed")
    if out.get("archived"):
        bits.append("archived")
    if out.get("error"):
        bits.append("error: %s" % out["error"])
    return "%s: %s" % (project.name, " · ".join(bits))


def worth_saying(out, before):
    """For the loop's output: a tick that did something, or whose error is new."""
    return (out["reconciled"] or out["published"] or out["delivered"] or out["pushed"] or out["archived"]
            or (out["error"] and out["error"] != before))


def tick_all(quiet=False):
    """One tick over every project known here (the words door's replies
    first, reply_pass), then the channel pass over
    every channel (channel_pass): the caches forgotten first, one
    seat read and one harness-session read shared across the projects, then
    the derivation duty, daemon.log rotated when it grew past its bound
    (sminos.rotate_daemon_log), and the tick's end marked (mark_tick). A project
    whose tick fails is skipped, the failure kept as its record's error and
    said (daemon.log, and the loop's output) when it is a new one; a claimed
    machine name stops everything (MachineClaimed)."""
    sminos.forget_caches()
    all_seats = sminos.seats()
    map_sessions()
    projects = {}
    known, channels = sminos.known_kinds(all_seats)   # a channel is no project's tick: the channel pass's
    try:
        # Before the projects' turns, so the release's listing goes by the replies as settled now; a failure of the
        # reply store's is never the projects' deliveries'.
        reply_pass()
        _REPLY_FAILED[0] = ""
    except Exception as e:  # noqa: BLE001
        if _REPLY_FAILED[0] != repr(e):
            _REPLY_FAILED[0] = repr(e)
            sminos.daemon_log("replies: the pass failed: %r" % (e,))
    sminos.sibling_module("sminos_arrival").visit_all()   # what was lost is owed again before the turns deliver
    for p in known:
        # A project read off its .smns as it is now: the remote may have moved.
        # A root this process may not read is left as registered.
        fresh = sminos.resolve_project(p.root) if p.root and not sminos.read_refused(p.root) \
            and os.path.isdir(p.root) else None
        projects[p.id] = fresh if fresh is not None and fresh.id == p.id else p
    for p in sorted(projects.values(), key=lambda p: (p.name, p.id)):
        record = daemon_record(p)
        before = record.get("error", "")
        try:
            out = tick(p, all_seats, record)
        except MachineClaimed:
            raise
        except (Exception, SystemExit) as e:  # noqa: BLE001 — one project's failure is not the daemon's
            failed = "tick failed: %r" % (e,)
            if failed != before:
                sminos.daemon_log("tick %s failed: %r" % (p.name, e))
            if not quiet or failed != before:
                print("%s: tick failed: %s" % (p.name, e), file=sys.stderr)
            kept = daemon_record(p)
            try:
                keep_record(p, {**kept, "error": failed}, kept)
            except OSError:
                pass   # said again next tick
            continue
        if not quiet or worth_saying(out, before):
            print(("%s " % sminos.now() if quiet else "") + tick_line(p, out))
    sminos.sibling_module("sminos_release").prune(set(projects))
    channel_pass(channels, all_seats)
    sweep_threads()
    derive_duty()
    bridge_duty()
    override_duty()
    spawn_duty()
    if os.path.isdir(os.path.join(sminos.root(), "moves")):   # only `daemon run`, in the login session, starts what carries a move
        sminos.nudge_daemon()
    sminos.rotate_daemon_log()
    mark_tick()


_SHEETS = {}   # root → (last door hint, stat keys of records known to owe no answer), side thread alone
SHEET_WAKE_LIMIT = 3   # launches, including failed launches; one that starts a process spends the whole allowance


def sheet_pass(nudged=False):
    """At daemon start and each sweep, or at a nudge when the answer door moved. A quiet sheet costs only stats
    after the first look; a sheet with debt is reconsidered even if its files stand still (its process may stop,
    or a reason the thread cannot be woken may pass). The hint is read before the scan, so a racing put asks again."""
    sheet = sminos.sibling_module("sminos_sheet")
    root = sheet.sheet_root()
    before, quiet = _SHEETS.get(root, (None, {}))
    hint = _stat_key(sheet.answer_hint())
    if nudged and hint == before:
        return
    clean = {}
    for storage in sheet._records():
        try:
            rec = sheet.record_dir(storage)
            key = tuple(_stat_key(os.path.join(rec, name)) for name in ("state.json", "inbox.jsonl", sheet.PRESS))
            if quiet.get(storage) == key:
                clean[storage] = key
                continue
            sid, keys = sheet.owed_answers(storage)
            if not keys:
                clean[storage] = key
            elif isinstance(sid, str) and sminos.UUID_RE.fullmatch(sid):
                if _wake_sheet(sheet, storage, sid, keys):
                    clean[storage] = key
        except (sheet.Busy, sminos.LockBusy, sminos.ResumeRefused, sminos.PassLost):
            pass   # no longer ours, or another writer: the next pass looks again
        except Exception as e:  # noqa: BLE001 — one broken sheet must not keep the others asleep
            sminos.daemon_log("sheet: could not check %s for answers: %s" % (storage[:8], e))
    _SHEETS[root] = hint, clean


def _wake_sheet(sheet, storage, sid, owed):
    """Like wake_member but without a message to push. Delivery, seat (if any), then wake lock. W2 decides all
    ordinary refusals and the failure schedule. At W5 recheck the debt under the sheet lock and reserve the wake
    durably before launching; a crash cannot cause unlimited launches. The mark travels and dies with the record.
    The same key going from queued to pending, or one of several keys landing, never replenishes the allowance.
    True when all keys are spent: look again only if the record or queues change."""
    if sminos.under_move(sid) or sminos.running_now(sid) or sminos.release_module().mark_of(sid):
        return False
    if _clear_holds_wake(sid):
        return False
    path = os.path.join(sheet.record_dir(storage), ".answer-wakes.json")

    def last():
        try:
            mark = sheet._read_regular_json(path)
        except FileNotFoundError:
            return {}
        return mark if mark["keeper"] == sid else {}

    def spent(mark, keys):
        attempts = mark.get("attempts", {})
        if mark.get("launched"):
            return keys <= attempts.keys()
        return all(attempts.get(k, 0) >= SHEET_WAKE_LIMIT for k in keys)

    if spent(last(), owed):
        with sheet.Lock(storage):
            mark = last()
            if spent(mark, owed):
                if not mark.get("said"):
                    sminos.daemon_log("sheet: gave up waking %s for %d undelivered answers; new answers wake it again"
                                      % (sid[:8], len(owed)))
                    sminos.write_json(path, dict(mark, said=True), durable=True)
                return True
    project = sminos.member_project_strictly(sid)
    if project is None:
        return False
    reservation = None

    def check():
        nonlocal reservation
        if sminos.under_move(sid) or sminos.release_module().mark_of(sid) or not sminos.threads_module().lane_a(sid) \
                or sminos.latest_membership(sminos.own_membership(project, sid)) != "joined":
            raise sminos.PassLost()
        transcript = sminos.transcript_now(sid)
        if not transcript or sheet.moved_to(transcript) is not None:
            raise sminos.PassLost()
        # W4 wrote this launch's line under the wake lock. The sheet delivers its own envelope, so there is
        # no push to take that line: don't tell a later message's recipient it was woken by that message.
        threads, tid = sminos.threads_module(), thread["thread"]
        line = threads.waking(threads.get(tid), sid).get("line")
        if line and not threads.wake_line_sent(tid, sid, line["id"]):
            raise sminos.PassLost()
        with sheet.Lock(storage):
            keeper, keys = sheet.owed_answers(storage)
            if keeper != sid or not keys or sheet.storage_of(sid) != storage or _clear_holds_wake(sid):
                raise sminos.PassLost()
            mark = last()
            if mark == reservation:
                return   # W4's flagless retry is part of this wake
            if spent(mark, keys):
                raise sminos.PassLost()
            previous = mark.get("attempts", {})
            counts = {k: SHEET_WAKE_LIMIT if mark.get("launched") and k in previous else previous.get(k, 0) + 1
                      for k in keys}
            reservation = {"keeper": sid, "attempts": counts, "launched": True}
            sminos.write_json(path, reservation, durable=True)

    with sminos.words_module().delivery_lock(project, sid):
        thread = sminos.threads_module().current_record(sid, fresh=True)
        if thread is None or thread.get("pending"):
            return False
        if thread["opened"] == "spawned":
            seat = sminos.reload_seat(thread["thread"])
            if seat is None:
                return False
            locks = sminos.lock_seat(seat, refusal=sminos.ResumeRefused)
            try:
                seat = sminos.reload_seat(thread["thread"])
                if seat is None or seat["current"] != sid or seat["status"] == "retired":
                    return False
                result = sminos.resume_session(seat, locks, quiet=True, due=False, check=check)
            finally:
                sminos.unlock(locks)
        else:
            result = sminos.wake(thread, sid, check=check)
        if reservation is not None and not result.live and not result.short:
            # Only a definite failure returns any allowance. A launch still starting (or a crash) spends it.
            with sheet.Lock(storage):
                if last() == reservation:
                    sminos.write_json(path, dict(reservation, launched=False), durable=True)
    return False


REPLY_PASS_EVERY = 60.0   # seconds: how often the reply pass looks at owed replies when nothing changed (reply_pass)
_REPLY_FAILED = [""]   # the reply pass's failure as last said (tick_all), said once while it keeps failing
_REPLIES = {}   # the sminos root → what reply_pass last went by: the store's generation passed and cleaned, the
#                 nudge seen, when it is due again unasked, and what it said once


def reply_pass(nudge=None):
    """The words door's replies (the hosted store's H6, G14 and M1's leftovers), at a tick: each session's first
    owed reply given its ends with no word (sminos.deliver_reply(key, None): G14's `ended` and `expired`, a project
    registered here no more, a mark found, a receipt admitted), when the store changed, at a nudge (`nudge`, as
    the loop observed daemon/nudge: a bridge's admission nudges), and at least every REPLY_PASS_EVERY; nothing is
    asked or handed over here. Once for each store generation, until it succeeds: a settled reply's receipt still
    held (a death between the settlement and its removal) removed. On every pass that runs, whatever the
    generation (age and the ledger move without the store changing): a settled reply's file older than
    sminos_doors.KEPT removed once its key has left the door's ledger (sminos_words.forget). Between passes, a store
    that has not changed costs one stat (sminos_words.seen) and nothing derived from it again."""
    words = sminos.words_module()
    st = _REPLIES.setdefault(sminos.root(), {"generation": None, "clean": None, "nudge": None, "next": 0.0,
                                             "said": ""})
    try:
        snap = words.seen()
    except words.Unreadable as e:
        _reply_said(st, "the store cannot be read (%s): no reply is delivered or settled until it reads" % e)
        return
    now = time.time()
    nudged = nudge is not None and nudge != st["nudge"]
    if nudge is not None:
        st["nudge"] = nudge
    if not (snap.generation != st["generation"] or (nudged and snap.firsts) or now >= st["next"]
            or snap.generation != st["clean"]):
        return
    st.update(generation=snap.generation, next=now + REPLY_PASS_EVERY)
    wrote = False
    for r in snap.firsts.values():
        try:
            wrote = sminos.deliver_reply(r["key"], None) is not None or wrote
        except Exception as e:  # noqa: BLE001 — one reply's failure is not the pass's
            sminos.daemon_log("replies: reply %s could not be passed: %r" % (r["key"], e))
    if snap.generation != st["clean"]:
        failed = ""
        hd = sminos.holder_module()
        for r in snap.settled:
            try:
                hd.settled(r["project"], r["session"], r["event"])   # nothing where no receipt is held
            except OSError as e:
                failed = failed or "the receipt of reply %s could not be removed: %s" % (r["key"], e)
        if failed:
            _reply_said(st, "%s: tried again at the next tick" % failed)
        else:
            st["clean"] = snap.generation
            st["said"] = ""
    # Past KEPT is a matter of time and of the ledger, not of the store: looked at on every pass that runs.
    old = [r["key"] for r in snap.settled if words.past_kept(r)]
    try:
        wrote = bool(old and words.forget(old)) or wrote
    except OSError as e:
        _reply_said(st, "settled replies could not be removed: %s" % e)
    if wrote:
        try:
            words.seen()   # the snapshot the release's listing reads this tick (sminos_words.last) taken again
        except words.Unreadable:
            pass


def _reply_said(st, line):
    if st["said"] != line:
        st["said"] = line
        sminos.daemon_log("replies: %s" % line)


_CHANNEL_FAILED = {}   # channel id → the failure its pass last said, so a failure that keeps failing is said once


def channel_pass(channels, all_seats, unclean=None, paced=None, failed=None):
    """The channels' turn of a tick (CH1, Interfaces §6): no channel is
    ticked as a project (none of rejoin_former, publish_state,
    publish_titles, restate_withheld, publish_renames, deliver_owed, the
    mirror or the archive runs for one), and each known here has its view
    read, which reconciles its log (sminos.view_of: a `joined` an older copy
    wrote there retired `moved` while a process or a seat holds its session)
    and publishes nothing; then its requests are carried out
    (sminos_channels.carry_due), a request a command left or one imported
    from another machine, only trying each thread's wake lock (a wake in
    flight is the next pass's); then the endpoint's words the uplink kept
    for its messages are carried out (sminos_channels.carry_words, CH2's
    M6: the uplink asks and keeps, and pushes nothing itself); then what its
    log owes this machine's threads is delivered (sminos_channels.deliver,
    CH2's M3), last, so a request honoured in the tick has set its boundary
    first. `channels`:
    those known here (sminos.known_kinds' channels), a loop over nothing on
    a machine that knows none. A channel whose pass fails is said in
    daemon.log when the failure is a new one. `unclean` (a set), when
    given, gets the id of each channel whose pass failed or left something
    owed (sminos_channels.deliver's `left`). `paced(channel id)` gives
    deliver's `paced` for that channel; `failed` (a dict), when given, gets
    each channel's failed or paced heads (deliver's `failed`), by id."""
    for c in sorted(channels, key=lambda c: (c.name, c.id)):
        try:
            sminos.view_of(c, all_seats, titles=False)
            sminos.channels_module().carry_due(c, wake_until=time.time())
            sminos.channels_module().carry_words(c)
            left, heads = [], []
            sminos.channels_module().deliver(c, left=left, paced=paced(c.id) if paced is not None else None,
                                             failed=heads)
            if left and unclean is not None:
                unclean.add(c.id)
            if heads and failed is not None:
                failed[c.id] = heads
        except MachineClaimed:
            raise
        except (Exception, SystemExit) as e:  # noqa: BLE001 — one channel's failure is not the daemon's
            if unclean is not None:
                unclean.add(c.id)
            failed = repr(e)
            if _CHANNEL_FAILED.get(c.id) != failed:
                sminos.daemon_log("the pass of channel %s failed: %s" % (c.name, failed))
            _CHANNEL_FAILED[c.id] = failed
            continue
        _CHANNEL_FAILED.pop(c.id, None)


TICKED = "ticked"   # under daemon/: its mtime is when a tick last ended here
_TICKED_NS = [0]    # the last mark this process made


# ------------------------------------------------------------- the thread sweep (T1)

THREAD_SWEEP = "threads.json"   # under daemon/: the stop candidates one pass leaves for the next, the last ending
THREAD_END_AFTER = 3 * 86400    # a thread stopped longer than this is ended by the rule (D1); SMINOS_THREAD_END_AFTER
THREAD_END_EVERY = 3600         # seconds between the sweep's ending passes; SMINOS_THREAD_END_EVERY
_ENDING = [0.0]                 # when this process's sweep last ran its ending pass (epoch seconds)


def _seconds(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return float(default)


def thread_end_after():
    """How long a thread may stay stopped before the rule ends it: three
    days, or SMINOS_THREAD_END_AFTER (seconds; a test sets it short)."""
    return _seconds("SMINOS_THREAD_END_AFTER", THREAD_END_AFTER)


def thread_end_every():
    """The spacing of the sweep's ending pass: an hour, or
    SMINOS_THREAD_END_EVERY (seconds)."""
    return _seconds("SMINOS_THREAD_END_EVERY", THREAD_END_EVERY)


def sweep_threads(running=None, only=None, grace=None, absent=None, ending_ok=True, visit=None):
    """The thread sweep (Interfaces §8), called by the daemon's loop and by
    `daemon tick`, its stop pass at every call (§6, rows 7 and 8): a thread
    whose current session no process holds gets `stopped` (a time) in its
    record once that has held for two consecutive passes, and loses it, and
    `swept`, when a process holds the session again; a `released` alias
    (M3's `/clear`) is let go of once a process started after it holds the
    session. Two passes, and never while the thread's resume lock is held:
    a resume stops one process and starts another, and one pass between them
    must not read as the session having stopped. The candidates are kept
    between passes in daemon/threads.json (written only when they change), as
    publish_state keeps a word's. Every change goes through
    sminos_threads.update, under the record's lock, guarded by its current
    session. What it could not do is the next pass's.

    A thread whose record says `stopped`, and whose `swept` is not that same
    time, has its sessions' open asynchronous questions closed
    (sminos.close_questions), then `swept` set to it: a pass that dies
    between the two is finished by the next, a thread asked again that
    stops again is swept again, and a closing is final in the log.

    The ending pass (T1's M4 and M5; §6, row 10), on a spacing of its own
    (thread_end_every, the last kept in daemon/threads.json once a pass had
    a thread due), and as soon as a census has landed (census_tick, the
    quiet tick's one look: a stat): a thread whose `stopped` is older than
    the period (thread_end_after) is due, and is ended by the rule only on
    devcloud's answer that it owns no host, taken from the census (end_due);
    one the Task Board keeps (sminos_tasks.keeps, D7: the target of an
    open blocking task, or of a wake-asked outcome not yet shown and younger
    than the period) is not asked about, and is said once for each reason
    in daemon.log (leaves, holding's line); the pass's due threads share one
    reading of the store (sminos_tasks.Reading), and no store is no
    exemption.
    The clock is the record's stop mark, not the transcript's last write: a
    session reopened in between has its mark removed by the stop pass, and
    its clock starts again at its next stop. Nothing else ends a thread by
    the rule: no reading verb, no hook. Each ending pass ends by starting
    the ticket board's settle (start_board_settle), which it does not wait
    for.

    `daemon run` on the projection (sminos_loop) calls it with what it
    keeps from facts: `running` ({session: record}, the session layer's
    live()), `only` (the threads a fact or a deadline names; the others'
    candidates stand as they were), `grace` (STOP_GRACE: a candidate is
    marked once its process has been gone that long, not after two passes),
    `absent` (fn(session): the session layer's positive absence; an
    uncertain one is no candidate) and `ending_ok` (False: no ending pass
    now, whatever the spacing; the loop runs it on a deadline of its own). It returns the
    soonest time (epoch s) a candidate's grace ends, or a starting wake's, None for none; `visit` (a
    set), when given, gets the id of each thread whose grace it read, a starting wake's included, for the
    deadline's sweep to look at."""
    threads = sminos.threads_module()
    if running is None:
        running = {}
        for r in sminos.peer_records():
            sid = r.get("sessionId")
            if isinstance(sid, str) and sid and sid not in running and sminos.peer_running(r):
                running[sid] = r
    path = os.path.join(sminos.root(), "daemon", THREAD_SWEEP)
    try:
        held = sminos.json_at(path)
    except (OSError, ValueError):
        held = {}
    held = held if isinstance(held, dict) else {}
    before = held.get("candidates") if isinstance(held.get("candidates"), dict) else {}
    since_before = held.get("since") if isinstance(held.get("since"), dict) else {}
    noted = held.get("noted") if isinstance(held.get("noted"), dict) else {}
    ending = _ts_float(held.get("ending"))
    now, after = time.time(), thread_end_after()
    if not ending_ok:
        spaced = landed = False
    else:
        spaced = now - max(_ENDING[0], ending) >= thread_end_every() and now >= _CENSUS_RETRY["at"]
        landed = census_tick()   # a quiet tick's one stat; a recorded run supervised, a landing taken once
    ending_pass = spaced or landed
    candidates, due, kept = {}, [], {}
    since = {}
    if only is not None:
        # The threads not named keep their candidacy as it was.
        candidates = {k: v for k, v in before.items() if k not in only}
        since = {k: v for k, v in since_before.items() if k in candidates}
    soonest = None
    board = sminos.sibling_module("sminos_tasks").Reading()   # read at the first due thread, once for the pass
    if only is not None and not ending_pass:
        # The threads named alone, copied: the rest are passed by below, so not copied for it (a flip's sweep).
        live = [threads._json_copy(t) for t in threads._live_threads() if t["thread"] in only]
    else:
        live = threads.all_threads()
    for t in live:
        tid, cur = t["thread"], t["current"]
        if only is not None and tid not in only and not ending_pass:
            continue
        if not cur or t.get("pending") or threads.record_ended(t) or sminos.under_move(cur):
            continue   # nothing sweeps, marks or ends a thread under move (sminos_marker)
        try:
            if cur in running:
                if set(threads.LIVE_CLEARS) & set(threads.waking(t, cur)):
                    # A process holds it, however it came up (a wake, its human in a terminal, an older copy): a
                    # wake's failures and the job it accepted are past, as a wake that saw it live forgets them,
                    # read again under the wake lock (this pass's reading may be older than a wake's job: a busy
                    # lock is the next tick's).
                    with resume_lock_out(tid) as out:
                        if out and sminos.running_now(cur) is not None:
                            threads.wake_cleared(tid, cur)
                remove = [k for k in ("stopped", "swept") if t.get(k)]
                if t.get("released") and threads.release_outlived(t["released"], running[cur]):
                    remove.append("released")
                if remove:
                    threads.update(tid, {}, remove=remove, guard=lambda r, cur=cur: r["current"] == cur)
                continue
            job = sminos.wake_module().starting(t, cur)
            if job is not None:
                # A wake's job still starting (its grace not passed): neither marked nor ended; looked at again
                # once its grace ends.
                ends = (sminos._ts_epoch(job.get("at")) or now) + sminos.wake_module()._seconds(
                    "WAKE_GRACE", sminos.wake_module().WAKE_GRACE)
                soonest = ends if soonest is None else min(soonest, ends)
                if visit is not None:
                    visit.add(tid)
                continue
            if threads.waking(t, cur).get("job"):
                # Its grace passed and no process holds the session: that launch failed, counted under the wake
                # lock (a busy one is the next tick's), and the thread is swept as any other from here.
                with resume_lock_out(tid) as out:
                    if out:
                        sminos.wake_lapsed(tid, cur)
            if ending_pass and t.get("stopped") and now - (sminos._ts_epoch(t["stopped"]) or now) > after \
                    and (threads.thread_of(cur) or {}).get("thread") == tid \
                    and not sminos.release_module().keeps(None, cur):   # MAWS ends its own sessions
                # The session's canonical record alone is ended (thread_of); one the Task Board keeps (D7) is said
                # and never asked about.
                why = sminos.sibling_module("sminos_tasks").keeps(tid, after, now, board)
                if why:
                    kept[tid] = leaves(t, cur, why, noted.get(tid))
                else:
                    due.append((tid, cur, t["stopped"]))
            if t.get("stopped") and t.get("swept") == t["stopped"]:
                continue
            if not t.get("stopped") and absent is not None and not absent(cur):
                continue   # uncertain, never evidence of an end (E2): no candidate, and no stop
            if not t.get("stopped") and grace is not None:
                # Gone for STOP_GRACE (E5: a duration, not a count of passes), never while its wake lock is held.
                if resume_locked(tid):
                    continue
                first = _ts_float(since_before.get(tid)) if before.get(tid) == cur else 0.0
                first = first or now
                if now - first < grace:
                    candidates[tid], since[tid] = cur, first
                    soonest = first + grace if soonest is None else min(soonest, first + grace)
                    if visit is not None:
                        visit.add(tid)
                    continue
            elif not t.get("stopped") and before.get(tid) != cur:
                if not resume_locked(tid):
                    candidates[tid] = cur
                continue
            with resume_lock_out(tid) as out:
                if out:
                    stop_and_close(threads, tid, cur, t.get("stopped"))
                else:
                    sminos.deferred("the stop of %s: its wake lock is held" % tid)
        except (OSError, sminos.LockBusy) as e:
            sminos.daemon_log("the thread sweep could not mark %s: %s" % (tid, e or "its lock is busy"))
    said = noted
    if ending_pass:
        asked = True
        said = dict(kept)
        if due:
            by_census, asked = end_due(threads, due, noted, ask=spaced)
            said.update(by_census)
        if spaced and asked:   # a census that could not be published spends no spacing: retried after a backoff
            _ENDING[0] = now
            if due:
                ending = now   # kept for the next process (daemon tick): a pass with nothing due writes nothing
        start_board_settle()   # after the pass's ends: a thread it ended loses its claims in that settle
    else:
        board_tick()
    if candidates != before or ending != _ts_float(held.get("ending")) or said != noted or since != since_before:
        try:
            sminos.write_json(daemon_path(THREAD_SWEEP), {"candidates": candidates,
                                                          **({"since": since} if since else {}),
                                                          **({"ending": ending} if ending else {}),
                                                          **({"noted": said} if said else {})})
        except OSError as e:
            sminos.daemon_log("the thread sweep could not keep its candidates: %s" % e)
    return soonest


def _ts_float(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else 0.0


def end_due(threads, due, noted, ask=True):
    """The ending pass's threads due, (thread id, current session, the stop
    mark decided for). Each is ended by end_stopped only on devcloud's
    answer that it owns no host (T1's M5), read from the census for that
    very stop and current session, and no older than one spacing
    (census_answer); one whose answer is that it owns a host, or unknown, is
    left stopped and said in daemon.log when its answer changes (`noted`,
    each thread's last said, kept in daemon/threads.json); one with no such
    answer is asked about. With `ask` (a pass on its spacing, not one a
    landed census started) a census is started for every due thread not
    ended here, when none is in flight: one question for them all, which
    this pass does not wait for. Returns what is said now, and whether the
    pass did its asking (nothing left to ask, a census published or one in
    flight): one that could not publish a census leaves its threads due,
    asked again after a backoff (census_retry)."""
    census = census_read()
    said, left = {}, []
    for tid, cur, stopped in due:
        owned = census_answer(threads, census, tid, cur, stopped)
        if owned is None or owned.answer != "none":
            left.append(tid)
            if owned is not None:
                said[tid] = holding(threads, tid, cur, owned, noted.get(tid))
            elif tid in noted:
                said[tid] = noted[tid]
            continue
        try:
            with resume_lock_out(tid) as out:
                if out:
                    end_stopped(threads, tid, cur, stopped, owned.asked)
                else:
                    sminos.deferred("the end of %s: its wake lock is held" % tid)
        except (OSError, sminos.LockBusy, sminos.LogWriteFailed) as e:
            sminos.daemon_log("the thread sweep could not end %s: %s" % (tid, e or "its lock is busy"))
    if not (left and ask):
        return said, True
    try:
        started = start_census(left)
    except OSError as e:
        started = "it could not be started: %s" % e
    return said, census_retry(started)


def census_retry(started):
    """What start_census answered, kept for the next try: True when a census
    is published or in flight; else False, the next try a backoff away
    (CENSUS_BACKOFF, doubled at each failure in a row, to one spacing), and
    the failures said once in daemon.log when they reach CENSUS_STUCK."""
    if started in ("published", "in flight"):
        _CENSUS_RETRY.update(at=0.0, fails=0)
        return True
    fails = _CENSUS_RETRY["fails"] + 1
    wait = min(CENSUS_BACKOFF * 2 ** (fails - 1), thread_end_every())
    _CENSUS_RETRY.update(at=time.time() + wait, fails=fails)
    if fails == CENSUS_STUCK:
        sminos.daemon_log("the thread sweep's census could not be published %d times in a row (last: %s): the "
                          "threads due stay stopped, asked about again in %gs" % (fails, started, wait))
    return False


def holding(threads, tid, cur, owned, before):
    """A due thread devcloud's answer keeps stopped, said in daemon.log once
    for each answer it has (`before`, what was said last, is not said
    again). What is kept to compare."""
    return leaves(threads.get(tid) or {}, cur, threads.owned_words(owned), before)


def leaves(t, cur, words, before):
    """A due thread kept stopped, said in daemon.log when `words` are not
    what was said last (`before`). The words, kept to compare."""
    if words != before:
        sminos.daemon_log("the thread sweep leaves %s (session %s) stopped and not ended: %s" % (
            t.get("alias") or cur[:8], cur[:8], words))
    return words


def end_stopped(threads, tid, cur, stopped, asked=None):
    """One thread ended by the rule (§6, row 10), while its resume lock is
    held out (resume_lock_out): the end is written only for the stop it was
    decided for. The record is read again, and again under its store's lock
    as the end begins (sminos.end_by_rule's guard): `stopped` the very mark
    decided for, `current` the same session, no open entry, not ended, no
    process holding the session by the engine's records read afresh
    (sminos.running_now), not by the pass's copy of them, and every session
    the thread has had among the short ids devcloud was asked about
    (`asked`; sminos_threads.asked_all). The events appended."""
    t = threads.get(tid)
    if t is None or t["current"] != cur or t.get("pending") or threads.record_ended(t) \
            or t.get("stopped") != stopped or not threads.asked_all(t, asked) or not sminos.absent_now(cur) \
            or (threads.thread_of(cur) or {}).get("thread") != tid or sminos.wake_module().starting(t, cur):
        return []
    return sminos.end_by_rule(t, stopped, asked, period=thread_end_after())


def stop_and_close(threads, tid, cur, stopped):
    """The sweep's decision for one thread, made while its resume lock is
    held out (resume_lock_out): the record read again, and acted on only
    while its current session is still `cur`, no process holds it (the
    engine's records read afresh) and its stop mark is still the one the pass
    read (`stopped`, None for none yet): the stop marked when it has none,
    then its sessions' open questions closed and the stop marked swept
    (T1's M3). A retry — a stop marked by a pass that died before its
    closing — goes through the same lock and the same checks."""
    t = threads.get(tid)
    if t is None or t["current"] != cur or t.get("pending") or threads.record_ended(t) \
            or t.get("stopped") != stopped or not sminos.absent_now(cur) or sminos.wake_module().starting(t, cur):
        return
    if not stopped:
        stopped = sminos.now()
        # Absence asked again under the record's lock, where the mark is written (E2): a holder that resumed
        # while the lock was waited for gets no stop.
        if not threads.update(tid, {"stopped": stopped},
                              guard=lambda r: r["current"] == cur and not r.get("stopped") and sminos.absent_now(cur)):
            return
        t = dict(t, stopped=stopped)
    # What the thread's state publishes is what a wake would decide: its last turn read whole, once (M1; kept by
    # the transcript's stat, so no later tick reads it again).
    sminos.wake_module().last_turn(cur, whole=True)
    if t.get("swept") != stopped:
        # Asked again right before each closing append and once more under its writer's locks, after their
        # waits (E2): a process that started since keeps its questions open, the rest closing at a later sweep.
        # The record is read whole (it is replaced, never written in place), not under its lock: that lock is
        # taken before a writer's elsewhere (a transition's append), never after one.
        refused = []

        def still():
            r = threads.get(tid)
            ok = r is not None and r["current"] == cur and r.get("stopped") == stopped \
                and not r.get("pending") and sminos.absent_now(cur)
            if not ok:
                refused.append(True)
            return ok
        sminos.close_questions(t, still=still)
        if refused:
            return   # not swept: what stayed open is the next sweep's, asked again then
        threads.update(tid, {"swept": stopped}, guard=lambda r: r["current"] == cur and r.get("stopped") == stopped)


@contextlib.contextmanager
def resume_lock_out(thread_id):
    """The thread's wake lock (`<id>.resume.lock`, sminos.wake_lock, which a
    wake holds for the whole of its steps) held for the block, without
    waiting: yields whether it is held. The block is the sweep's decision
    and its append (stop_and_close, end_stopped): an end begun in it uses
    this hold (sminos.WakeHold), which ends at that begin, before anything
    is settled. While held the file names the sweep (sminos.SWEEP_HOLD), so
    a wake that meets it waits it out and finds it gone. The file is made
    when absent, for a record its human opened as for a seat (T2's M2), so
    that the sweep and a first wake meet on one file."""
    if sminos.wake_held(thread_id) is not None:
        yield True
        return
    try:
        f = open(sminos.wake_lock_path(thread_id), "a+")
    except OSError:
        yield False
        return
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        yield False
        return
    # Named as the sweep's, no launch's: a wake that meets it waits it out (sminos.SWEEP_HOLD).
    f.seek(0)
    f.truncate()
    f.write(sminos.SWEEP_HOLD)
    f.flush()
    hold = sminos.WakeHold(thread_id, f)
    try:
        yield True
    finally:
        hold.release()


def resume_locked(thread_id):
    """Whether a wake of the thread, or a transition, holds its wake lock
    now (`<thread id>.resume.lock`, sminos.wake_lock)."""
    path = sminos.wake_lock_path(thread_id)
    try:
        f = open(path)
    except OSError:
        return False
    with f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


def mark_tick():
    """The tick's end, as daemon/ticked's mtime: one utime a tick, the file
    made once, its content never written, so `daemon status` and anything
    waiting on the loop see it tick while a quiet tick writes nothing else.
    Each mark is later than this process's last, at the clock's whole
    resolution (a coarse file clock would give two quick ticks one mtime)."""
    path = os.path.join(sminos.root(), "daemon", TICKED)
    ns = _TICKED_NS[0] = max(time.time_ns(), _TICKED_NS[0] + 1)
    try:
        os.utime(path, ns=(ns, ns))
    except FileNotFoundError:
        try:
            with open(daemon_path(TICKED), "a"):
                pass
            os.utime(path, ns=(ns, ns))
        except OSError:
            pass
    except OSError:
        pass


def last_tick():
    """When a tick last ended here (daemon/ticked's mtime), in epoch
    seconds; None before the first."""
    try:
        return os.stat(os.path.join(sminos.root(), "daemon", TICKED)).st_mtime
    except OSError:
        return None


def map_sessions():
    """Every running engine session of this machine to its project, each
    project registered here (project_path writes its project.json), so
    known_projects lists a project that appeared under a live session this
    tick. Internal forks aside."""
    internal = sminos.internal_pids()
    for rec in sminos.peer_records():
        sid = rec.get("sessionId")
        if not (isinstance(sid, str) and sminos.UUID_RE.fullmatch(sid)) or str(rec.get("pid")) in internal \
                or not sminos.peer_running(rec):
            continue
        try:
            p = sminos.record_project(rec)
            if p is not None and not sminos.guessed(p):   # a project told is registered already
                sminos.project_path(p, "log")
        except OSError as e:
            sminos.daemon_log("tick: registering the project of %s failed: %s" % (sid[:8], e))

# ------------------------------------------------------------- the census (T1's M5)

CENSUS = "census.json"           # under daemon/: the census's answer, written whole (Interfaces §7)
CENSUS_RUN = "census-run.json"   # under daemon/: the census in flight (pid, start, started; its reaper once stopped)
CENSUS_LOCK = "census.lock"      # under daemon/: one census in flight on the machine
CENSUS_WAIT = 10                 # seconds a census child waits for its run to be published before giving up
_CENSUS = None                   # the census child this process started (its Popen), until reaped
_REAPER = None                   # the reaper child this process started (its Popen), until reaped
CENSUS_BACKOFF = 60              # seconds before a census that could not be published is tried again, doubled each
CENSUS_STUCK = 3                 # time to one spacing; failures in a row said once in daemon.log
_CENSUS_RETRY = {"at": 0.0, "fails": 0}   # this process's next try and its failures in a row


def _run_path():
    return os.path.join(sminos.root(), "daemon", CENSUS_RUN)


def census_tick():
    """Each tick's look at the census, its one cost on a quiet tick a stat
    of daemon/census-run.json, which exists only while a run is recorded
    and not reaped (whoever started it: this process, one before a restart
    in place, a `daemon tick`). When it exists the run is supervised
    (census_supervise). Returns whether a census has landed: its run ended
    and was reaped now, so a pass takes its answer up, once."""
    global _CENSUS, _REAPER
    if _CENSUS is not None and _CENSUS.poll() is not None:
        _CENSUS = None   # reaped: a zombie of ours would read as alive
    if _REAPER is not None and _REAPER.poll() is not None:
        _REAPER = None
    try:
        os.stat(_run_path())
    except OSError:
        return False
    return census_supervise()


def _census_run():
    try:
        d = sminos.json_at(_run_path())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _start_now(pid):
    """A process's start as sminos.read_proc_start gives it, never waiting:
    read from the kernel's table (macOS) or /proc (Linux) alone; "" for no
    such process; None when that cannot tell, where read_proc_start would
    run ps. What a tick reads."""
    started = sminos._darwin_start(pid) if sys.platform == "darwin" else sminos._linux_start(pid)
    if started is None:
        return None
    return sminos._lstart_text(started) if started else ""


def _identity(rec, start_of=_start_now):
    """Whether the process a record names ({pid, start}) is that very
    process now: True; False when it is not (no such process, another
    started at that pid, a record naming none: a pid that is no positive
    integer, no start); None when it cannot be told without waiting (on a
    tick: left to the next)."""
    pid = rec.get("pid") if isinstance(rec, dict) else None
    start = rec.get("start") if isinstance(rec, dict) else None
    if not (isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 and isinstance(start, str) and start):
        return False
    if not sminos.pid_alive(pid):
        return False
    now = start_of(pid)
    return None if now is None else now == start


def census_running(d):
    """Whether the census recorded in `d` (census-run.json) still runs, never
    waiting: the handle this process holds when it names the same pid, else
    the process the record names (_identity; a child of this process's
    without a handle reaped by wait_unheld); None when that cannot be told
    now."""
    global _CENSUS
    if _CENSUS is not None and _CENSUS.pid == d.get("pid"):
        if _CENSUS.poll() is None:
            return True
        _CENSUS = None
        return False
    same = _identity(d)
    if not same:
        return same
    try:
        return wait_unheld(int(d["pid"]))   # one a `daemon tick` started runs while it exists
    except (OSError, ValueError):
        return False


_UNREAPED = []   # run files this process could not remove, said once each


def census_supervise():
    """The recorded run, looked at without waiting: the census lock taken
    only if free, and a process whose identity cannot be told now left to
    the next tick. A run that has ended is reaped (its record removed, as
    the reaping is the one other writer of it): True, a census landed, only
    when this pass removed it. A run still going past twice the bound on its
    question is handed to a reaper child bound to that very run (`daemon
    census --reap <pid> <start>`), said once in daemon.log and started again
    only once another bound has passed: reading the process table and the
    grace before the kill are its, never a tick's."""
    global _REAPER
    try:
        with sminos.flocked(daemon_path(CENSUS_LOCK), lock_until=time.time()):
            d = _census_run()
            running = census_running(d)
            if running is None:
                return False
            if not running:   # ended, or a record naming no process: reaped
                try:
                    os.unlink(_run_path())
                except FileNotFoundError:
                    return False   # reaped by another process meanwhile: its landing
                except OSError as e:
                    if _run_path() not in _UNREAPED:
                        _UNREAPED.append(_run_path())
                        sminos.daemon_log("the census's ended run could not be removed (%s): %s" % (_run_path(), e))
                    return False
                return True
            threads = sminos.threads_module()
            now, bound = time.time(), 2 * threads.devcloud_timeout()
            reaper = d.get("reaper") if isinstance(d.get("reaper"), dict) else {}
            if now - _ts_float(d.get("started")) <= bound or _identity(reaper) is not False \
                    or now - _ts_float(reaper.get("at")) <= bound:
                return False   # within its bound, or a reaper at it now or lately
            with open(os.path.join(sminos.root(), "daemon.log"), "a") as out:
                _REAPER = subprocess.Popen([sys.executable, os.path.join(sminos.SCRIPT_DIR, "sminos.py"), "daemon",
                                            "census", "--reap", str(d["pid"]), d["start"]],
                                           stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                           start_new_session=True)
            sminos.write_json(_run_path(), {**d, "reaper": {"pid": _REAPER.pid, "at": now,
                                                            "start": _start_now(_REAPER.pid) or ""}})
            if not reaper:
                sminos.daemon_log("the census (pid %d) ran past twice its bound of %gs: stopping it; nothing ends by "
                                  "the three-day rule until a census answers" % (d["pid"], threads.devcloud_timeout()))
            return False
    except sminos.LockBusy:
        return False


def census_read():
    """The census's answer (Interfaces §7), {} for none."""
    try:
        d = sminos.json_at(os.path.join(sminos.root(), "daemon", CENSUS))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def census_answer(threads, census, tid, cur, stopped):
    """A thread's answer from the census (sminos_threads.Owned), or None:
    only for the stop and the current session it was asked about, and no
    older than one spacing of the ending pass (its `at` is when it asked).
    An answer there that is not of X9's form (x9_reply) holds the thread,
    named as malformed."""
    at = sminos._ts_epoch(census.get("at"))
    if at is None or time.time() - at > thread_end_every():
        return None
    if not (isinstance(census.get("threads"), list) and all(isinstance(z, dict) for z in census["threads"])):
        return None   # no usable answer: asked again
    for x in census["threads"]:
        if x.get("thread") == tid and x.get("current") == cur \
                and x.get("stopped") == stopped and isinstance(x.get("shorts"), list) \
                and all(isinstance(s, str) and s for s in x["shorts"]):
            asked = [y for z in census["threads"] if isinstance(z.get("shorts"), list) for y in z["shorts"]]
            if threads.x9_reply(census, asked, ours=True) is None:
                return threads.no_answer(x["shorts"], "the census's answer (daemon/census.json) is malformed")
            reply = threads.Owned(census["answer"], census["vms"], census["unknown"], [])
            return threads.owned_among(reply, x["shorts"])
    return None


def start_census(thread_ids):
    """The census started as a child process the pass does not wait for
    (`sminos daemon census <thread>...`, as derive_duty starts `derive
    --all`), when none is in flight on the machine: under daemon/census.lock,
    taken only if free, the check, the start and the run's record
    (census-run.json: the child's pid and start, read from it as soon as it
    exists) are one step, and the child asks nothing until it finds that
    record naming itself (census_published). The child does not inherit
    the lock. Returns "published", "in flight", or why neither."""
    global _CENSUS
    try:
        with sminos.flocked(daemon_path(CENSUS_LOCK), lock_until=time.time()):
            running = census_running(_census_run())
            if running:
                return "in flight"
            if running is None:
                return "the recorded run's process could not be told without waiting"
            with open(os.path.join(sminos.root(), "daemon.log"), "a") as out:
                proc = subprocess.Popen([sys.executable, os.path.join(sminos.SCRIPT_DIR, "sminos.py"), "daemon",
                                         "census"] + list(thread_ids),
                                        stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                        start_new_session=True)
            _CENSUS = proc
            start = _start_now(proc.pid)
            if not start:   # its identity cannot be published without waiting: it asks nothing, and is reaped
                proc.kill()
                return "its child's start could not be read without waiting"
            sminos.write_json(_run_path(), {"pid": proc.pid, "start": start, "started": time.time()})
            return "published"
    except sminos.LockBusy:
        return "the census lock was busy"


BOARD = "board.json"     # under daemon/: what the ending pass's settles last said (counts, unreachable boards, failure)
BOARD_LOCK = "board.lock"   # under daemon/: held by the settle child for its run, so that one runs on the machine
_BOARD = None            # the settle child this process started (its Popen), until reaped
_BOARD_AGAIN = [False]   # an ending pass found one in flight: one more is started once it is done


def start_board_settle():
    """The ticket board's settle, started at the end of each ending pass
    (the ticket board spec's D5 and M6) as the census is (start_census): a
    child process, `sminos daemon board`, that the tick does not wait for,
    and none while one runs: this process's own is polled, and one any
    other process started holds daemon/board.lock for its run. Two started
    together leave one to run: the child that cannot take the lock asks
    nothing. Nothing is started where no copy of the task plugin is found
    (a machine that does not use the board). Returns "started", "in
    flight", "no task plugin", or why neither. A pass that finds one in
    flight leaves one more owed (_BOARD_AGAIN), started by the first tick
    after it is done (board_tick): a thread that pass ended may have been
    asked about before its end."""
    global _BOARD
    _BOARD_AGAIN[0] = False
    if _BOARD is not None and _BOARD.poll() is None:
        _BOARD_AGAIN[0] = True
        return "in flight"
    _BOARD = None
    if sminos.threads_module().find_task()[0] is None:
        return "no task plugin"
    try:
        with sminos.flocked(daemon_path(BOARD_LOCK), lock_until=time.time()):
            pass
        with open(os.path.join(sminos.root(), "daemon.log"), "a") as out:
            # In the daemon's own process group, unlike the census: nothing of it needs to outlive the daemon (the
            # plugin's writes are safe against a kill at any step), and what stops the daemon's group stops it.
            _BOARD = subprocess.Popen([sys.executable, os.path.join(sminos.SCRIPT_DIR, "sminos.py"), "daemon",
                                       "board"], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
    except sminos.LockBusy:
        _BOARD_AGAIN[0] = True
        return "in flight"
    except OSError as e:
        sminos.daemon_log("the ticket board's settle could not be started: %s" % e)
        return "not started: %s" % e
    return "started"


def board_tick():
    """Each sweep that is no ending pass: this process's settle child reaped
    once it has ended, and the settle an ending pass left owed
    (start_board_settle) started once none is in flight; a poll while a
    child is held, a lock tried only while one is owed. Reaped here, not at
    the next ending pass an hour on: a restart in place in between took its
    handle and left its zombie for the life of the pid."""
    global _BOARD
    if _BOARD is not None and _BOARD.poll() is not None:
        _BOARD = None
    if _BOARD_AGAIN[0] and _BOARD is None:
        start_board_settle()


def cmd_board(_a):
    """`daemon board`, the child the ending pass starts (start_board_settle;
    no person runs it): under daemon/board.lock, taken only if free, one
    `task settle --json` (board_settle). A SIGTERM stops its call as its
    bound does. It creates no directory: a home removed since the pass
    started it (a test's machine, a reset) is left removed."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    here = os.path.join(sminos.root(), "daemon")
    if not os.path.isdir(here):
        return
    try:
        with sminos.flocked(os.path.join(here, BOARD_LOCK), lock_until=time.time()):
            board_settle(here)
    except (sminos.LockBusy, OSError):
        return


def board_settle(here=None):
    """One settle of every claim this machine's index holds, `task settle
    --json` bounded by TASK_PASS_TIMEOUT, a trigger that states no end (the
    plugin asks sminos about each thread as it runs), and what it said in
    daemon.log, against daemon/board.json, what the last one said: a line
    when the count of owed releases or of unknown rows (claims of threads
    sminos gave no usable answer about) changes, one naming what was
    released, and each failure (no answer, a board it could not reach) when
    it is not the one said last. A machine with no copy of the plugin logs
    nothing."""
    threads = sminos.threads_module()
    got = threads.ask_task(["settle", "--json"], threads.task_timeout(threads.TASK_PASS_TIMEOUT))
    if got.absent:
        return
    path = os.path.join(here, BOARD) if here else daemon_path(BOARD)
    try:
        kept = sminos.json_at(path)
    except (OSError, ValueError):
        kept = {}
    kept = kept if isinstance(kept, dict) else {}
    said = dict(kept)
    if got.answer is None:
        said["failed"] = got.why
        if kept.get("failed") != got.why:
            sminos.daemon_log("the ticket board's settle gave no answer: %s" % got.why)
    else:
        said.pop("failed", None)
        released = threads.task_rows(got.answer, "released")
        if released:
            sminos.daemon_log("the ticket board's settle released %s" % ", ".join(
                "%s#%d (%s)" % (r["repo"], r["number"], r.get("reason")) for r in released))
        owed = got.answer.get("owed")
        said["owed"] = owed if type(owed) is int else 0
        said["unknown"] = len(threads.task_rows(got.answer, "unknown"))
        if (said["owed"], said["unknown"]) != (kept.get("owed", 0), kept.get("unknown", 0)):
            sminos.daemon_log("the ticket board's settle: %d release%s owed, %d claim%s of threads sminos gave no "
                              "usable answer about (`task settle` names them)" % (
                                  said["owed"], "" if said["owed"] == 1 else "s", said["unknown"],
                                  "" if said["unknown"] == 1 else "s"))
        unreachable = sorted("%s: %s" % (r.get("repo"), r.get("said")) for r in got.answer.get("unreachable") or []
                             if isinstance(r, dict))
        said["unreachable"] = unreachable
        if unreachable and unreachable != kept.get("unreachable"):
            sminos.daemon_log("the ticket board's settle could not reach %s" % "; ".join(unreachable))
    if said != kept:
        try:
            sminos.write_json(path, said)
        except OSError as e:
            sminos.daemon_log("the ticket board's settle could not keep what it said: %s" % e)


def census_published():
    """Whether census-run.json names this process (its pid and start),
    waited for up to CENSUS_WAIT: a census whose run was never published
    asks nothing."""
    me = {"pid": os.getpid(), "start": sminos.read_proc_start(os.getpid())}
    end = time.monotonic() + CENSUS_WAIT
    while True:
        d = _census_run()
        if d.get("pid") == me["pid"] and d.get("start") == me["start"]:
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.05)


def census_reap(pid, start):
    """`daemon census --reap <pid> <start>`, the reaper a tick starts for
    the run that was past twice its bound (census_supervise), bound to that
    very run: stopped as a question is (sminos_threads.stop_tree), every
    signal sent only while census-run.json still publishes that pid and
    start, the process there is still it, and it is past twice its bound
    (overdue): SIGTERM, the grace, then a kill of it and of every process
    descended from it, read from the process table before the kill."""
    threads = sminos.threads_module()
    if not overdue(pid, start):
        return
    os.kill(pid, signal.SIGTERM)
    end = time.monotonic() + threads.DEVCLOUD_GRACE
    while time.monotonic() < end and overdue(pid, start) and not _zombie(pid):
        time.sleep(0.1)
    if overdue(pid, start) and not _zombie(pid):
        threads.kill_tree(pid, lambda: overdue(pid, start))


def overdue(pid, start):
    """Whether the run the reaper was given is the one published now, its
    process still it (read as long as it takes: the reaper is no tick), and
    past twice its bound."""
    d = _census_run()
    return isinstance(pid, int) and pid > 0 and bool(start) and d.get("pid") == pid and d.get("start") == start \
        and _identity(d, sminos.read_proc_start) is True \
        and time.time() - _ts_float(d.get("started")) > 2 * sminos.threads_module().devcloud_timeout()


def _zombie(pid):
    try:
        out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return out.strip().startswith("Z")


def cmd_census(a):
    """`daemon census <thread>...`, the child the ending pass starts (no
    person runs it): once its run is published (census_published), one
    question to devcloud for the named threads (census); `--reap`, the
    reaper of one past its bound (census_reap). A SIGTERM stops its
    question as its bound does."""
    if a.reap:
        try:
            pid, start = int(a.threads[0]), " ".join(a.threads[1:])
        except (IndexError, ValueError):
            return
        census_reap(pid, start)
        return
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    if not census_published():
        print("%s census (pid %d): its run was never recorded; asked nothing" % (sminos.now(), os.getpid()))
        return
    census(a.threads)


def census(thread_ids):
    """The census's question and its answer written (cmd_census)."""
    threads = sminos.threads_module()
    asked = []
    for tid in thread_ids:
        t = threads.get(tid)
        if t is None or not t["current"] or not t.get("stopped") or t.get("pending") or threads.record_ended(t):
            continue
        asked.append({"thread": tid, "current": t["current"], "stopped": t["stopped"],
                      "shorts": threads.shorts_of(threads.owner_sessions(t))})
    at = sminos.now()
    reply = threads.owned_by([s for x in asked for s in x["shorts"]])
    sminos.write_json(daemon_path(CENSUS), {"at": at, "threads": asked, "answer": reply.answer, "vms": reply.vms,
                                            "unknown": reply.unknown})


# ------------------------------------------------------------- derivation


def derive_every():
    try:
        return float(os.environ.get("SMINOS_DERIVE_EVERY") or DERIVE_EVERY)
    except ValueError:
        return DERIVE_EVERY


def machine_record():
    try:
        with open(daemon_path("state.json")) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def derive_running(d):
    """Whether the derivation child recorded in `d` still runs."""
    global _DERIVE
    if _DERIVE is not None:
        if _DERIVE.poll() is None:
            return True
        _DERIVE = None  # reaped: a zombie of ours would read as alive
    pid = d.get("pid")
    if not (pid and sminos.pid_alive(pid) and sminos.proc_start(pid) == d.get("start")):
        return False
    # A child of this process it holds no handle on (one started before
    # `daemon run` restarted in place, which keeps the pid and its children)
    # is reaped once it has ended, since its zombie reads as alive; another
    # process's derivation runs while it exists.
    return wait_unheld(int(pid))


def derive_duty():
    """Duty 6: every five minutes, `derive --all` as a child process this tick does
    not wait for, its output in daemon.log (--changes: a member's reason for
    not deriving it said when it changes) — a fork's model call can take minutes, and the delivery
    interval must not; one derivation in flight at a time, across every
    process that ticks here: the check, the start, and the record of the
    child's pid are one step under daemon/derive.lock, released at once (the
    child does not inherit it)."""
    global _DERIVE
    every = derive_every()
    if every <= 0:
        return
    if _DERIVE is not None and _DERIVE.poll() is not None:
        _DERIVE = None   # reaped as it ends, not when the next start is looked for
    # A start is due only `every` after the latest one, and the latest only
    # moves later: until then nothing is looked at.
    if time.time() - _DERIVE_SEEN[0] < every:
        return
    with sminos.flocked(daemon_path("derive.lock")):
        rec = machine_record()
        d = rec.get("derive") or {}
        _DERIVE_SEEN[0] = float(d.get("started") or 0)
        if derive_running(d) or time.time() - _DERIVE_SEEN[0] < every:
            return
        with open(os.path.join(sminos.root(), "daemon.log"), "a") as out:
            _DERIVE = subprocess.Popen([sys.executable, os.path.join(sminos.SCRIPT_DIR, "sminos.py"), "derive", "--all",
                                        "--refreshes", str(DERIVE_REFRESHES), "--changes"],
                                       stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                       start_new_session=True)
        rec["derive"] = {"pid": _DERIVE.pid, "start": sminos.proc_start(_DERIVE.pid), "started": time.time()}
        sminos.write_json(daemon_path("state.json"), rec)
        _DERIVE_SEEN[0] = rec["derive"]["started"]
    sminos.daemon_log("derive --all started (pid %d)" % _DERIVE.pid)


# ------------------------------------------------------------- the bridges' files


def bridge_duty():
    """The sweep of the bridges' files, at most once every BRIDGE_SWEEP_EVERY
    per loop (a one-shot tick sweeps each time)."""
    global _BRIDGE_SWEPT
    if time.time() - _BRIDGE_SWEPT < BRIDGE_SWEEP_EVERY:
        return
    _BRIDGE_SWEPT = time.time()
    sweep_bridges()
    sweep_uploads()


def mtime(path):
    try:
        return os.stat(path).st_mtime
    except (OSError, TypeError):
        return None


def _passing(sid):
    """Whether what lies here of the session is in its move's hands (sminos_home): its transcript is out of its place
    for a while, or its process gone, and no sweep takes that for its end."""
    return sminos.under_move(sid) not in ("", "away")


def sweep_bridges():
    """What the bridge leaves under `$SMINOS_HOME/bridge/` for a session no
    process of this machine runs any more (DC2 keeps them for its reloads,
    and nothing else removed them): its kept file (`<id>.json`: the model
    choice and the delivery keys) once the session has been quiet
    BRIDGE_QUIET_S, neither its transcript nor the file touched that long, so
    a Resume soon after the end keeps the choice; and its socket as soon as
    nobody listens on it, which the child removes itself unless it was
    killed. A delivery key the file forgets is an event the daemon settled
    when the bridge took it, which is never pushed again. Read through the
    main loop's caches, which tick_all has just forgotten, the transcripts
    as they are now (sminos.transcripts_now)."""
    bridge = sminos.sibling_module("sminos_bridge")
    d = bridge.bridge_dir()
    try:
        names = os.listdir(d)
    except OSError:
        return
    sminos.transcripts_now()
    now = time.time()
    for name in names:
        sid, ext = os.path.splitext(name)
        if ext not in (".json", ".sock") or not sminos.UUID_RE.fullmatch(sid) or sminos.session_running(sid) \
                or _passing(sid):
            continue
        path = os.path.join(d, name)
        if ext == ".sock":
            bridge.remove_stale(path)
            continue
        last = max([t for t in (mtime(sminos.transcript_path(sid)), mtime(path)) if t is not None], default=None)
        if last is None or now - last < BRIDGE_QUIET_S:
            continue
        try:
            os.unlink(path)
        except OSError:
            continue
        sminos.daemon_log("removed %s: its session has run nowhere here for %d h" % (path, (now - last) // 3600))


def sweep_uploads():
    """A desk upload's files (sminos_media) go by the bridge's kept file's
    rule: once their session runs nowhere here and neither its transcript nor
    its upload record has been touched for BRIDGE_QUIET_S, every root
    recorded for it is removed, never through a link, then the record."""
    media = sminos.sibling_module("sminos_media")
    sminos.transcripts_now()
    now = time.time()
    for sid in media.recorded():
        if sminos.session_running(sid) or _passing(sid):
            continue
        last = max([t for t in (mtime(sminos.transcript_path(sid)), mtime(media.record_path(sid))) if t is not None],
                   default=None)
        if last is None or now - last < BRIDGE_QUIET_S:
            continue
        media.sweep(sid)
        sminos.daemon_log("removed the desk uploads of %s: it has run nowhere here for %d h" % (sid, (now - last) // 3600))


def override_duty():
    """The sweep of join overrides, and of spawns' pending launches, at most
    once every OVERRIDE_SWEEP_EVERY per loop (a one-shot tick sweeps each
    time)."""
    global _OVERRIDES_SWEPT
    if time.time() - _OVERRIDES_SWEPT < OVERRIDE_SWEEP_EVERY:
        return
    _OVERRIDES_SWEPT = time.time()
    # The question sheets first: their sweep finds where a transcript was by the launch and config dir records the
    # overrides' sweep removes (it keeps them while a sheet stays), and a /clear's note names a record it removes.
    sweep_sheets()
    sweep_overrides()
    sweep_launches()
    sweep_holder_deliveries()
    sweep_cleared()
    sweep_tasks()


def spawn_duty():
    """Sweep detached SpawnThread workers, expired fast-return pending-acks,
    owed outcome messages, and expired spawn records (no-op when no spawns dir exists)."""
    if not os.path.isdir(os.path.join(sminos.root(), "spawns")):
        return
    sminos.sibling_module("sminos_agent_threads").duty()


def move_starts():
    """Each move of a session to or from this machine that has something to do now gets the process that carries it
    (sminos_move_worker.duty), and each trial start a move's check asked for (sminos_move_check.trials_due). One listing
    where there is none; waits for nothing."""
    try:
        names = os.listdir(os.path.join(sminos.root(), "moves"))
    except OSError:
        return
    if "trials" in names and os.listdir(os.path.join(sminos.root(), "moves", "trials")):
        sminos.sibling_module("sminos_move_check").trials_due(sminos.daemon_log)
    if any(len(n) == 21 and n.endswith(".json") for n in names):
        sminos.sibling_module("sminos_move_worker").duty(sminos.daemon_log)


def move_duty():
    """move_starts, what is over tidied away (sminos_move_worker.tidy), and what the moves done still owe here
    (sminos_home.owing)."""
    move_starts()
    if any(os.path.isdir(os.path.join(sminos.root(), d)) for d in ("moved", "moves")):
        sminos.sibling_module("sminos_move_worker").tidy(sminos.daemon_log)
    if os.path.isdir(os.path.join(sminos.root(), "moved")):
        sminos.home_module().owing()


def sweep_tasks():
    """The Task Board's hourly duty (sminos_tasks.hourly): its due sendings resolved, its pairs bound, its old
    closed tasks pruned. Each problem it reports, and any exception, is a line in daemon.log; nothing else of the
    daemon's touches the store."""
    try:
        problems = sminos.sibling_module("sminos_tasks").hourly()
    except Exception as e:   # the board's own failure is no other duty's
        problems = [getattr(e, "message", None) or "%s: %s" % (type(e).__name__, e)]
    for why in problems:
        sminos.daemon_log("tasks: %s" % why)


def _cleared_notes():
    """{session: (when its latest note was written, the identity of the record directory its notes witnessed)} for
    the sessions the `/clear` notes kept now name (smns-cleared.sh: the engine's SessionEnd payload, and
    `<pid>.sheet`, the `<st_dev>:<st_ino>:<nonce>` of the session's sheet record as the hook found it). The identity is None
    when a note witnessed no record, or the notes naming one session disagree on it: such a note authorizes no
    removal."""
    seen = {}
    for sid, at, witness in _clear_witnesses():
        ats, ids = seen.setdefault(sid, ([], set()))
        ats.append(at)
        ids.add(witness)
    return {sid: (max(ats), next(iter(ids)) if len(ids) == 1 and isinstance(next(iter(ids)), tuple) else None)
            for sid, (ats, ids) in seen.items()}


def _clear_holds_wake(session):
    """A /clear drops the old answers, even while removal waits. Unlike removal, which needs agreement,
    any witness that describes this record or cannot yet be resolved is reason to defer a launch."""
    return any(sid == session and (witness == WITNESS_UNKNOWN or _cleared_sheet(sid, at, witness) is not False)
               for sid, at, witness in _clear_witnesses())


def _clear_witnesses():
    d = os.path.join(sminos.root(), sminos.CLEARED)
    try:
        names = os.listdir(d)
    except OSError:
        return
    for name in names:
        if name.endswith(".json"):
            path = os.path.join(d, name)
            try:
                note, at = sminos.json_at(path), os.stat(path).st_mtime
            except (OSError, ValueError):
                continue
            sid = str(note.get("session_id") or "") if isinstance(note, dict) else ""
            if sminos.UUID_RE.fullmatch(sid):
                yield sid, at, _witnessed(path)


WITNESS_UNKNOWN = "unknown"   # a `/clear`'s witness that is there but could not be read: neither a record nor none


def _witnessed(note):
    """The identity (sminos_sheet.record_identity: st_dev, st_ino, nonce) of the sheet record a `/clear` note's hook
    found, from `<pid>.sheet` beside the note; None when there is none (the hook found no record); WITNESS_UNKNOWN
    when one is there and could not be read, or reads as no identity: no removal rests on it, and nothing is
    cleaned up on it either."""
    try:
        with open(os.path.splitext(note)[0] + ".sheet", "rb") as f:
            raw = f.read(256)   # <dev>:<ino>:<nonce>, under 100 bytes
        return sminos.sibling_module("sminos_sheet").parse_identity(raw.strip().decode("ascii")) or WITNESS_UNKNOWN
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return WITNESS_UNKNOWN


def _cleared_sheet(sid, note_at, witnessed):
    """Whether the question sheet of `sid` is the one a `/clear` note written at `note_at` describes: the record it
    `witnessed` (sminos_sheet.record_identity), and neither its record nor its transcript touched since
    (CLEARED_TIE_S), so not one a resume of the session left made or changed since. True; False, confirmed not (no
    witness, another record or none, one touched since); None, not known: a look that failed for another reason than
    absence, which neither removes the sheet nor lets the note go."""
    if not isinstance(witnessed, tuple):
        return False
    sheet = sminos.sibling_module("sminos_sheet")
    r = sheet.resolve_record(sid)
    if r is not None and r.get("unreadable"):
        return None    # its keeper not read: whether the session keeps it is not known
    if r is None or r["keeper"] != sid:
        return False   # a /clear's note binds the record its session keeps (C8, N16): none, or another's keeper
    rec = sheet.record_dir(r["storage"])
    try:
        same = sheet.same_record(sheet.record_identity(rec), witnessed)
        if same is not True:
            return same
        touched = os.stat(os.path.join(rec, "state.json")).st_mtime
    except FileNotFoundError:
        return False
    except OSError:
        return None
    if touched > note_at + CLEARED_TIE_S:
        return False
    try:
        said = sminos.transcript_written_at(sid)   # past the index: a listing that fails is no answer, not none
    except OSError:
        return None
    return said is None or said <= note_at + CLEARED_TIE_S


def sweep_sheets():
    """The question sheets of sessions that are gone (sminos_sheet; the plan
    docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md, M6): what
    earlier removals left is finished first (a detached record's log
    written, sminos_sheet.finish_removed); then a record whose session runs
    nowhere here is removed once its transcript is confirmed gone (the index
    and a direct look at the transcript's own path agree:
    sminos.transcript_confirmed_gone, so a listing that failed for a moment,
    or a path not known, removes nothing) and its state.json has not been
    touched for SHEET_QUIET_S, and at once when a /clear's note witnessed
    this record and describes it still (_cleared_sheet, its transcript read
    past the index; all of it looked at again under the lock). Every
    removal checks the session runs nowhere
    again under the record's lock (never `--cleared`); it writes
    the project log what the record owes and closes its open questions once
    it is detached (sminos_sheet.remove_record). One it refuses, or leaves
    detached, is said in daemon.log and finished at a later sweep. No lock
    file is removed."""
    sheet = sminos.sibling_module("sminos_sheet")
    for why in sheet.finish_removed():
        sminos.daemon_log("a removed question sheet is kept aside: %s" % why)
    root = sheet.sheet_root()
    try:
        names = os.listdir(root)
    except OSError:
        return
    sminos.transcripts_now()
    _sweep_moved(sheet)
    sessions = [n for n in names if sminos.UUID_RE.fullmatch(n) and sheet.has_record(n)]
    if not sessions:
        return
    notes = _cleared_notes()
    now = time.time()
    for storage in sessions:
        # A record is judged on its keeper (C8, N16): its liveness, its /clear's note, its transcript. The record
        # is the storage session's directory, and its lock.
        try:
            state = sheet._read_state(sheet.record_dir(storage))
            sid = sheet.keeper_of(state)
            if _passing(sid):
                continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if sminos.session_running(sid):
            continue
        # What the decision is about, read together under the lock: the record (its identity, a nonce minted when
        # it has none) and when its state was last written. The removal looks at both again under the lock.
        rec = sheet.record_dir(storage)
        try:
            with sheet.Lock(storage):
                identity = sheet.record_identity(rec, mint=True)
                touched_ns = os.stat(os.path.join(rec, "state.json")).st_mtime_ns
        except (sheet.Busy, OSError):
            continue
        if identity is None or not identity[2]:
            continue   # no record, or one whose nonce cannot be read: no identity, no removal
        touched = touched_ns / 1e9
        confirm = None
        if sid in notes and sheet.same_record(identity, notes[sid][1]) is True \
                and _cleared_sheet(sid, *notes[sid]) is True:
            # What the note describes is looked at again under the lock, as the record is detached: a resume of the
            # session left that wrote its transcript, or its sheet, meanwhile keeps the sheet.
            why, confirm = "a /clear left it", (lambda s=sid, n=notes[sid]: _cleared_sheet(s, *n) is True)
        elif now - touched < SHEET_QUIET_S or sminos.transcript_path(sid) or not sminos.transcript_confirmed_gone(sid):
            continue
        else:
            # Its transcript's absence is looked at again under the lock, as the record is detached: one restored
            # meanwhile keeps the sheet.
            why, confirm = "its transcript is gone", (lambda s=sid: sminos.transcript_confirmed_gone(s))
        try:
            sheet.remove_record(storage, witnessed=identity, touched=touched_ns, confirm=confirm)
        except sheet.Refused as e:
            if e.code != sheet.EXIT_NO_SHEET:
                sminos.daemon_log("the question sheet of %s was not removed: %s" % (sid[:8], e))
            continue
        except Exception as e:  # noqa: BLE001 — one sheet's removal is not the daemon's
            sminos.daemon_log("the question sheet of %s was not removed: %s: %s" % (sid[:8], type(e).__name__, e))
            continue
        sminos.daemon_log("removed the question sheet of %s: %s" % (sid[:8], why))


def _sweep_moved(sheet):
    """What a moved conversation leaves beside the records (C8): a fork's `.today/<session>` once its session's
    transcript is confirmed gone, and a pointer whose record does not name its session back (a start that died
    between the pointer and its replace) once an hour old."""
    for name in _listed(os.path.join(sheet.sheet_root(), sheet.TODAY)):
        if sminos.UUID_RE.fullmatch(name) and not _passing(name) and sminos.transcript_confirmed_gone(name):
            _unlink_quietly(sheet.today_path(name))
    for name in _listed(os.path.join(sheet.sheet_root(), sheet.KEEPERS)):
        if sminos.UUID_RE.fullmatch(name) and not _passing(name) and _pointer_old(sheet, name):
            try:
                with sheet.Lock(name):        # the lock its writer holds (an adoption's, N5): judged, then unlinked
                    if _pointer_stale(sheet, name) and _pointer_old(sheet, name):
                        _unlink_quietly(sheet.pointer_path(name))
            except (sheet.Busy, OSError):
                continue


def _pointer_old(sheet, name):
    try:
        return time.time() - os.lstat(sheet.pointer_path(name)).st_mtime > sheet.POINTER_STALE_S
    except OSError:
        return False


def _pointer_stale(sheet, name):
    """A pointer whose record is positively not its session's: the record it names is not there, or is there and
    names it nowhere. One that cannot be read as a pointer, or whose record cannot be read, is not known stale."""
    target = sheet._pointed(name)
    if target is None:
        return False
    try:
        state = sheet._state_of(target)
    except sheet.Unreadable:
        return False
    return state is None or name not in sheet._sessions_of(state)


def _listed(d):
    try:
        return os.listdir(d)
    except OSError:
        return []


def _unlink_quietly(path):
    try:
        os.unlink(path)
    except OSError:
        pass


def sweep_holder_deliveries():
    """The receipt layer's leftovers (O12 M4b, sminos_holder_deliveries.sweep):
    the delivery modes of processes that ended, and the receipts a crash
    left behind their settled events, said in daemon.log when there are any."""
    try:
        _, receipts = sminos.holder_module().sweep(sminos.known_project)
    except OSError as e:
        sminos.daemon_log("delivery: the holder's receipts could not be swept: %s" % e)
        return
    if receipts:
        sminos.daemon_log("removed %d receipt%s of settled deliveries" % (receipts, "" if receipts == 1 else "s"))


def sweep_cleared():
    """The note of a `/clear` (`$SMINOS_HOME/cleared/<pid>.json`, kept by
    smns-cleared.sh for the next session's hooks, sminos.cleared_from, with
    `<pid>.sheet` beside it) whose engine process runs no more is removed: it
    is believed for a minute, and only by that process. One that witnessed a
    question sheet it still describes stays until sweep_sheets has removed
    that sheet; one that could not be read, or whose witness could not be
    while its session has a sheet, stays for a later pass."""
    d = os.path.join(sminos.root(), sminos.CLEARED)
    try:
        names = os.listdir(d)
    except OSError:
        return
    running = {str(r.get("pid")) for r in sminos.peer_records() if sminos.peer_running(r)}
    sheet = sminos.sibling_module("sminos_sheet")
    for name in names:
        pid, ext = os.path.splitext(name)
        if not pid.isdigit() or pid in running:
            continue
        path = os.path.join(d, name)
        if ext == ".sheet" and pid + ".json" not in names:
            gone = [path]   # the note was never written, or is gone: what it would have witnessed goes too
        elif ext == ".json":
            try:
                note, at = sminos.json_at(path), os.stat(path).st_mtime
                sid = str(note.get("session_id") or "") if isinstance(note, dict) else ""
            except FileNotFoundError:
                continue
            except OSError:
                continue   # not read: what it names is not known, so it is kept for a later pass
            except ValueError:
                sid = ""
            witnessed = _witnessed(path) if sminos.UUID_RE.fullmatch(sid) else None
            if witnessed == WITNESS_UNKNOWN:
                r = sheet.resolve_record(sid)
                if r is not None and (r.get("unreadable") or r["keeper"] == sid):
                    # Its witness not read, or the record's keeper not read: whether it names this sheet is not
                    # known; both kept for a later pass.
                    continue
            if isinstance(witnessed, tuple) and _cleared_sheet(sid, at, witnessed) is not False:
                continue   # the sheet it witnessed is still to be removed (sweep_sheets), or not known not to be: kept
            gone = [os.path.join(d, pid + ".sheet"), path]
        else:
            continue
        for p in gone:
            try:
                os.unlink(p)
            except OSError:
                pass


def sweep_launches():
    """A spawn's pending provenance no session claimed within a day
    (sminos_records.PENDING_KEPT_S) is removed, a daemon.log line each: the
    launch it waited for never started, or never ran its hook."""
    for launch in sminos.records_module().sweep_pending():
        sminos.daemon_log("removed the unclaimed pending launch %s" % launch)


def sweep_overrides():
    """A join override (`$SMINOS_HOME/sessions/<id>.json`) whose session's
    transcript is gone or has not changed in OVERRIDE_QUIET_S, or whose
    target the session can no longer be in (not known here, or ineligible:
    sminos.join_refusal — a retired project), is removed, a daemon.log line
    naming the session and the target; the session itself already resolves
    as though it were absent (session_project). A cached launch directory
    (`launch/<id>.json`) and the kept states of a session's subagents
    (`subagents/<id>.json`, and its loops' ledgers in `subagents/<id>/`) go
    by the transcript's rule alone, and a recorded
    config dir (`config-dirs/<id>.json`, last: what is judged before it looks
    for the transcript there) once its session runs no more and its
    transcript is gone. A launch directory and a config dir stay while the
    session has a question sheet: they say where its transcript was, which
    the sheet's own sweep confirms gone before it removes the sheet."""
    sminos.transcripts_now()
    now = time.time()
    sheet = sminos.sibling_module("sminos_sheet")
    for sub in ("sessions", "launch", sminos.SUBAGENT_STATES, sminos.CONFIG_DIRS):
        d = os.path.join(sminos.root(), sub)
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for name in names:
            sid, ext = os.path.splitext(name)
            ledgers = sub == sminos.SUBAGENT_STATES and not ext and os.path.isdir(os.path.join(d, name))
            if not (ext == ".json" or ledgers) or not sminos.UUID_RE.fullmatch(sid) or _passing(sid):
                continue
            if sub in ("launch", sminos.CONFIG_DIRS) and sheet.holds_role(sid):
                continue   # where the sheet's sweep looks for the transcript (sweep_sheets), a keeper's too (C8)
            last = mtime(sminos.transcript_path(sid))
            if sub == sminos.CONFIG_DIRS and (last is not None or sminos.session_running(sid)):
                continue   # where its transcript is, however quiet, or where its engine writes one
            why = "its transcript is gone" if last is None else \
                "its transcript has not changed in %d days" % ((now - last) // 86400) \
                if now - last >= OVERRIDE_QUIET_S else ""
            pid = sminos.override_of(sid) if sub == "sessions" else ""
            if sub == "sessions" and not why:
                target = sminos.known_project(pid) if pid else None
                why = "it names no project" if not pid else "that project is not known here" if target is None \
                    else sminos.join_refusal(target)
            if not why:
                continue
            if ledgers:
                shutil.rmtree(os.path.join(d, name), ignore_errors=True)
                continue
            try:
                os.unlink(os.path.join(d, name))
            except OSError:
                continue
            if sub == "sessions":
                sminos.daemon_log("removed the join override of session %s (to %s): %s" % (sid, pid or "-", why))


# ------------------------------------------------------------- the verbs


def run_lock_path():
    return daemon_path("run.lock")


_digests = {}   # script name -> ((mtime_ns, size), sha-256 of its bytes)


def own_code():
    """Every script beside this one, with a digest of its bytes: what this
    loop and its uplink import, now or later, is among them, and a script
    added or removed changes the set. When it changes (a plugin update), the
    loop restarts in place on the new code (restart_in_place).

    By content, not mtime: a marketplace update re-clones the whole
    marketplace (Claude Code's refresh clones afresh and swaps the directory
    in), so every script gets a new mtime whether or not sminos changed. The
    stat is the cheap test each tick; a script is read again only when its
    mtime or size moved."""
    here = os.path.dirname(os.path.realpath(__file__))
    out = {}
    try:
        names = os.listdir(here)
    except OSError:
        return out
    for name in names:
        if not name.endswith(".py"):
            continue
        path = os.path.join(here, name)
        try:
            st = os.stat(path)
            sig = (st.st_mtime_ns, st.st_size)
            kept = _digests.get(name)
            if kept is None or kept[0] != sig:
                with open(path, "rb") as f:
                    kept = (sig, hashlib.sha256(f.read()).hexdigest())
                _digests[name] = kept
        except OSError:
            continue  # removed since the listing
        out[name] = kept[1]
    return out


def settle_code(seen, stop):
    """Waits until the scripts, `seen` when their change was noticed, have
    held still for CODE_SETTLE seconds, CODE_SETTLE_MAX at most, or until
    `stop` (SIGTERM) is set."""
    began = still = time.time()
    while not stop and time.time() - still < CODE_SETTLE and time.time() - began < CODE_SETTLE_MAX:
        time.sleep(0.1)
        now = own_code()
        if now != seen:
            seen, still = now, time.time()


def restart_in_place():
    """`daemon run` executed again in this process, on the code as it is now:
    the same interpreter with its options, script and arguments. The pid
    stays, so launchd or systemd sees no exit and applies no restart
    throttle. Across the exec go the pid, stdin, stdout and stderr (the
    service's log), the environment, the working directory and every child,
    running or ended and not yet reaped, whose handle stays behind (the new
    image reaps them: inherit_children); every other descriptor is closed,
    the run lock's with it, which the new image takes again; signal handlers
    fall back to their defaults until it sets them. The uplink is stopped
    before. Returns only when the exec failed (OSError): code that fails to
    import exits from the new image, and the service manager restarts it
    under its throttle."""
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable] + sys.orig_argv[1:])


_INHERITED = set()   # the children this image found at its start (inherit_children), until reaped
_INHERITED_LOCK = threading.Lock()   # held by their one waiter, wait_unheld, on whichever thread asks
_INHERITED_READ = [False]   # this process's children were read at its start: `daemon run`'s, once ps answered


def children_of(pid):
    """The pids whose parent is `pid` in the process table as `ps` reads it
    now, ended ones not yet reaped included, that ps's own left out; None
    when it cannot be read."""
    try:
        ps = subprocess.Popen(["ps", "-A", "-o", "pid=", "-o", "ppid="], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return None
    try:
        out, _ = ps.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        ps.kill()
        ps.communicate()
        return None
    if ps.returncode != 0:
        return None
    found = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1] == str(pid) and int(parts[0]) != ps.pid:
            found.append(int(parts[0]))
    return found


def inherit_children():
    """`daemon run`'s start, before its image starts a child: every child
    this process has now was started by an image before a restart in place
    (restart_in_place), whose handle on it went with that image: a settle,
    a census, a derivation, ended or still running. From here wait_unheld
    is their one waiter (reap_inherited, and the readers of a recorded
    child). Returns how many there are; none are kept when the table could
    not be read, and wait_unheld then waits as it did before."""
    found = children_of(os.getpid())
    if found is None:
        return 0
    with _INHERITED_LOCK:
        _INHERITED.update(found)
        _INHERITED_READ[0] = True
        return len(_INHERITED)


def wait_unheld(pid):
    """Whether a process this one holds no handle on still runs, never
    waiting, asked by reap_inherited and by a reader that has told the pid
    is the process its record names (census_running, derive_running). A
    child inherit_children found is waited on here alone, under one lock:
    False once it has ended (reaped now, and forgotten), True while it
    runs; its pid is reserved until then, so it is never another
    process's when waited on. Once `daemon run` has read its children, any
    other pid is never waited on: every child its image starts has a handle,
    whose own the exit is. Before that, or in any other verb, it is waited
    on as it was before this was kept: reaped once ended (a child of this
    process: False), and one that is no child of this process runs while
    it exists."""
    with _INHERITED_LOCK:
        if pid not in _INHERITED and _INHERITED_READ[0]:
            return sminos.pid_alive(pid)
        try:
            if os.waitpid(pid, os.WNOHANG)[0] == 0:
                return True
        except ChildProcessError:
            if pid not in _INHERITED:
                return sminos.pid_alive(pid)
        _INHERITED.discard(pid)
        return False


def reap_inherited():
    """The children inherit_children found that have ended, reaped
    (wait_unheld, each by its own pid: never any child); one still running
    is looked at again at the next call, and nothing is done once none is
    left. Called by `daemon run`'s loop after each tick or batch. Returns
    how many it reaped."""
    if not _INHERITED:
        return 0
    return sum(1 for pid in list(_INHERITED) if not wait_unheld(pid))


# `daemon run` raises its soft descriptor limit to this (at most its hard
# limit) at start, and its uplink inherits it: launchd gives a daemon 256,
# and the uplink holds one descriptor a bridged session (M0 of the events
# spec measured 305 at 300 sessions), the waiter one a watched directory on
# macOS.
NOFILE_WANT = 65536


def raise_nofile(want=NOFILE_WANT):
    """(before, now): the soft RLIMIT_NOFILE raised to `want`, or as near as
    the hard limit and the kernel allow; unchanged when already there or
    when nothing could be set."""
    import resource
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    target = want if hard == resource.RLIM_INFINITY else min(want, hard)
    if soft != resource.RLIM_INFINITY and soft >= target:
        return soft, soft
    if soft == resource.RLIM_INFINITY:
        return soft, soft
    for t in (target, 10240, 4096):
        if t <= soft:
            break
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (t, hard))
            return soft, t
        except (ValueError, OSError):
            continue
    return soft, soft


def start_projection():
    """The waiter thread (sminos_projection, M1 of the events spec), started;
    None when it could not start (logged: `daemon run` then exits)."""
    try:
        projection = sminos.sibling_module("sminos_projection")
        import resource
        soft = resource.getrlimit(resource.RLIMIT_NOFILE)[0]
        budget = None if soft == resource.RLIM_INFINITY else max(0, soft - projection.FD_RESERVE)
        p = projection.Projection(fd_budget=budget, log=sminos.daemon_log)
        p.start()
        return p
    except Exception as e:  # noqa: BLE001
        sminos.daemon_log("the waiter did not start: %r" % e)
        return None


def nudged_at():
    """When a sender last touched daemon/nudge (sminos.nudge_daemon); 0 if
    never. One stat, nothing made."""
    try:
        return os.stat(os.path.join(sminos.root(), "daemon", "nudge")).st_mtime_ns
    except OSError:
        return 0


ENDPOINT_DOWN = ("this machine is cut over to its endpoint, which is not running (no endpoint at %s): no uplink runs "
                 "until it does")
ENDPOINT_DOWN_EVERY = 3600


PROBE_TIMEOUT = 30   # a probe is the dial (5 s) and the welcome's wait (10 s): one past this is stopped


def uplink_wanted():
    """The uplink this machine runs, and what it runs on. A machine cut over
    to its endpoint (identity.json) runs ("rl10", the endpoint) while
    rl10.json names one, else ("waiting", None). A machine not cut over runs
    none, (None, None), a hub.json changing nothing: an endpoint there is only
    probed (UplinkSupervisor.probe), and only its complete welcome cuts
    over."""
    if rl10.cut_over():
        info = rl10.find()
        return ("rl10", info) if info is not None else ("waiting", None)
    return (None, None)


def uplink_change(was, now):
    """daemon.log's words for a change of what the uplink runs on, from a
    running one's (`was` is always "rl10"'s)."""
    if now[0] == "rl10":
        return "rl10.json changed; restarting it on the endpoint as it is now"
    if now[0] == "waiting":
        return "rl10.json is gone, and this machine is cut over: no uplink runs until the endpoint does"
    return "identity.json is gone, which undoes the cutover: no uplink runs until a probe's welcome cuts this " \
           "machine over again"


class UplinkSupervisor(threading.Thread):
    """`daemon run`'s keeper of the uplink: one `daemon uplink` child runs
    while there is something for it to connect to (uplink_wanted), restarted
    with backoff whenever it exits, and at once on what it should run on when
    that changes.

    Before the cutover no child runs, a hub.json changing nothing: an endpoint
    rl10.json names is probed (`daemon probe`, backing off from 1 s to a
    minute), and only a probe's complete welcome cuts the machine over
    (identity.json). A wrong token, a refusal, an endpoint not enrolled yet
    (a welcome without the identity) or one that does not answer leaves the
    machine as it is, with no uplink.

    From the cutover on the child speaks RL10 to the endpoint; while the
    endpoint is not running none does, said at once and every hour. Once
    identity.json is gone (the cutover undone) the child is stopped, and
    the machine is as before the cutover; undoing it takes the endpoint out
    first (rl10.json and its socket gone), then identity.json, since one
    removed while the endpoint serves is cut over again by the next probe.
    `stop` ends it (SIGTERM, then a
    kill). The children's output goes to daemon.log, but for a probe's,
    whose outcome is said there once while it stays the same."""

    def __init__(self):
        super().__init__(name="uplink-supervisor", daemon=True)
        self.halt = threading.Event()
        self.proc = None
        self.down_said = 0.0    # when the endpoint's absence was last said (ENDPOINT_DOWN_EVERY)
        self.prober = None      # the probe running, (process, started), or None
        self.probe_at = 0.0     # when the next probe may start (monotonic)
        self.probe_backoff = 1
        self.probe_said = None  # the last probe outcome said in daemon.log
        self.probe_info = None  # the endpoint rl10.json named at the last look

    def waiting(self):
        """No uplink to run: on a cut-over machine, said now and every hour."""
        if not rl10.cut_over():
            self.down_said = 0.0
            return
        if time.time() - self.down_said >= ENDPOINT_DOWN_EVERY:
            self.down_said = time.time()
            sminos.daemon_log("uplink: " + ENDPOINT_DOWN % rl10.path())

    def probe(self):
        """The endpoint probed, before the cutover, while no uplink runs: a
        `daemon probe` child at a time while rl10.json names an
        endpoint, the next one after a backoff (1 s, doubling to a minute,
        and from 1 s again when rl10.json names another) unless the last cut
        the machine over. Called every supervisor pass."""
        if self.prober is not None:
            proc, started = self.prober
            if proc.poll() is None:
                if time.monotonic() - started > PROBE_TIMEOUT:
                    proc.kill()
                    proc.wait()
                else:
                    return
            self.prober = None
            said = " ".join((proc.stdout.read() or "").split())[:300] or "exited with %s" % proc.returncode
            proc.stdout.close()
            if proc.returncode == 0:
                self.probe_backoff, self.probe_said = 1, None
            else:
                self.probe_at = time.monotonic() + self.probe_backoff
                self.probe_backoff = min(self.probe_backoff * 2, UPLINK_BACKOFF_MAX)
            if said != self.probe_said:
                self.probe_said = said
                sminos.daemon_log("uplink: the endpoint, probed: %s" % said)
            return
        info = None if rl10.cut_over() else rl10.find()
        if info != self.probe_info:
            # Another endpoint, or none: probed at once, from the first backoff.
            self.probe_info, self.probe_backoff, self.probe_at = info, 1, 0.0
        if info is None or time.monotonic() < self.probe_at:
            return
        self.prober = (subprocess.Popen(
            [sys.executable, os.path.join(sminos.SCRIPT_DIR, "sminos.py"), "daemon", "probe"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True), time.monotonic())

    def stop_probe(self):
        if self.prober is not None:
            proc = self.prober[0]
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            proc.stdout.close()
            self.prober = None

    def run(self):
        backoff = 1
        while not self.halt.is_set():
            self.probe()
            want = uplink_wanted()
            if want[0] != "rl10":
                self.waiting()
                self.halt.wait(0.2)
                continue
            self.down_said = 0.0
            started = time.time()
            with open(os.path.join(sminos.root(), "daemon.log"), "a") as out:
                # The child is told who spawned it: an uplink whose parent is
                # gone before it could look must not take the service
                # manager (its new parent) for it.
                # Through sminos_cli.py: run as the script, sminos.py costs its syntax tree for life (run_imported).
                self.proc = subprocess.Popen(
                    [sys.executable, os.path.join(sminos.SCRIPT_DIR, "sminos_cli.py"), "daemon", "uplink"],
                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                    env={**os.environ, UPLINK_PARENT_ENV: str(os.getpid())})
            while self.proc.poll() is None and not self.halt.wait(0.2):
                self.probe()
                now = uplink_wanted()
                if now != want:
                    sminos.daemon_log("uplink (pid %d): %s" % (self.proc.pid, uplink_change(want, now)))
                    self.stop_child()
                    backoff = 1
                    break
            else:
                if self.halt.is_set():
                    break
                rc = self.proc.returncode
                how = "on signal %d" % -rc if rc < 0 else "with %d" % rc
                now = uplink_wanted()
                if now != want:
                    # Changed while the child ended: nothing is restarted on
                    # what it ran on; the loop starts what is wanted now.
                    sminos.daemon_log("uplink (pid %d) exited %s; %s" % (self.proc.pid, how, uplink_change(want, now)))
                    backoff = 1
                    continue
                if time.time() - started > UPLINK_BACKOFF_MAX:
                    backoff = 1
                sminos.daemon_log("uplink (pid %d) exited %s; restarting in %ds" % (self.proc.pid, how, backoff))
                deadline = time.monotonic() + backoff
                while not self.halt.is_set() and time.monotonic() < deadline:
                    self.probe()
                    self.halt.wait(0.2)
                if self.halt.is_set():
                    break
                backoff = min(backoff * 2, UPLINK_BACKOFF_MAX)
        self.stop_probe()
        self.stop_child()

    def stop_child(self):
        p = self.proc
        if p is None or p.poll() is not None:
            return
        p.terminate()
        try:
            p.wait(UPLINK_STOP_GRACE)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()

    def stop(self):
        """Whether the child is gone once the supervisor ended (it is, unless
        the supervisor did not end in time)."""
        self.halt.set()
        self.join(UPLINK_STOP_GRACE + 2)
        return not self.is_alive() and (self.proc is None or self.proc.poll() is not None)


# The rollback levers the events spec's M9 retired: read by nothing now. A service installed before then can still
# carry one in its environment (service_env passed them through); `daemon run` says so once and runs as ever.
RETIRED_LEVERS = ("SMINOS_DAEMON_LOOP", "SMINOS_UPLINK_LOOP", "SMINOS_TASKS_STATUS", "SMINOS_TASKS_FILES",
                  "SMINOS_BRIDGE_PUSH", "SMINOS_BRIDGE_WATCH", "SMINOS_THIN", "SMINOS_OWN_READ", "SMINOS_UPLOAD_READ",
                  "SMINOS_SWEEP_RELIST", "SMINOS_START_AHEAD", "SMINOS_GUESS_SCAN", "SMINOS_ORG_REREAD",
                  "SMINOS_MIGRATE_REREAD", "SMINOS_REQUESTS_ONLY", "SMINOS_BRIDGE_BEAT", "SMINOS_PEER_REREAD")


def cmd_run(a):
    """The loop on the projection (run_loop: sminos_loop), the uplink beside
    it (UplinkSupervisor), the uplink's feed and the thin CLI's executor.
    SIGTERM ends it after the batch in hand, the uplink stopped with it. A
    change to its scripts, once they hold still, stops the uplink and
    restarts the loop in place on the new code (restart_in_place). Exits
    nonzero when the projection cannot start, for the service manager to
    start it again."""
    interval = a.interval
    if interval <= 0:
        sminos.die("--interval is a number of seconds above 0")
    lf = open(run_lock_path(), "a+")
    try:
        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lf.seek(0)
        sminos.die("a daemon already runs for %s (%s)" % (sminos.root(), lf.read().strip() or "pid unknown"), 1)
    lf.seek(0)
    lf.truncate()
    lf.write("pid %d since %s" % (os.getpid(), sminos.now()))
    lf.flush()
    sheet_file(True)
    stop = []
    # launchd's bootout, systemctl's stop and a plain kill send SIGTERM: the
    # batch in hand ends, then the loop.
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))
    sminos.daemon_log("daemon run started (pid %d, every %gs)" % (os.getpid(), interval))
    retired = [k for k in RETIRED_LEVERS if k in os.environ]
    if retired:
        sminos.daemon_log("daemon run (pid %d): %s in its environment, no longer read (retired levers): it runs as "
                          "it would without" % (os.getpid(), ", ".join(retired)))
    # Before this image starts a child: each child now is an earlier image's, ended ones reaped at once.
    kept = inherit_children()
    if kept:
        reaped = reap_inherited()
        sminos.daemon_log("daemon run (pid %d): %d child%s left by an image before a restart in place, %d reaped "
                          "now%s" % (os.getpid(), kept, "" if kept == 1 else "ren", reaped,
                                     ", the rest once they end" if _INHERITED else ""))
    before, now = raise_nofile()
    if now != before:
        sminos.daemon_log("daemon run (pid %d): descriptor limit raised from %s to %s" % (os.getpid(), before, now))
    code = own_code()
    try:
        sminos.sibling_module("sminos_move_journal").write_far()   # how another machine reaches this sminos by ssh
    except OSError as e:
        sminos.daemon_log("daemon run (pid %d): the way in for moved sessions could not be written: %s" % (os.getpid(), e))
    waiter = start_projection()
    if waiter is None:
        sheet_file(False)
        sminos.daemon_log("daemon run stopped (pid %d): its projection could not start; exiting for the service "
                          "manager to start it again" % os.getpid())
        sminos.die("daemon run: its projection could not start (daemon.log says why)", 1)
    feed = None
    # The uplink's baseline and deltas (sminos_feed, M4 of the events spec): bound before the uplink starts, so it
    # finds the provider it will be served by; served once the loop's first flush is made.
    try:
        feed = sminos.sibling_module("sminos_feed").Server().bind()
    except OSError as e:
        sminos.daemon_log("daemon run (pid %d): the uplink's feed could not be bound (%s): the uplink runs on a "
                          "projection of its own" % (os.getpid(), e))
    uplink = UplinkSupervisor()
    uplink.start()
    # The thin CLI's executor (sminos_executor, M6 of the events spec): today's verbs, warm, in each caller's context.
    executor = sminos.sibling_module("sminos_executor").Supervisor(sminos.daemon_log)
    executor.start()
    watch = profile.Watch("run")   # `daemon profile --of run`: looked for at a new nudge only
    try:
        if run_loop(waiter, interval, stop, watch, code, uplink, feed, executor) == "failed":
            sminos.die("daemon run: its waiter failed at its start (daemon.log says why)", 1)
    finally:
        uplink.stop()
        executor.stop()
        if feed is not None:
            feed.close()
        waiter.stop()
        sheet_file(False)
    sminos.daemon_log("daemon run stopped (pid %d)" % os.getpid())


def run_loop(waiter, interval, stop, watch, code, uplink, feed=None, executor=None):
    """`daemon run` on the projection (sminos_loop.Loop) until SIGTERM or a
    change of its code, which, once its scripts hold still, stops the
    uplink and restarts in place; the loop's own ask for a restart (its
    waiter stopped, or recovered its kernel interface) restarts in place
    too. Its code is looked at every `interval` (T7: a slow timer, not
    after every pass). True when the restart in place failed or was
    refused (the caller exits); "failed" when the loop never started (its
    waiter's setup failed: the caller exits nonzero)."""
    loop_mod = sminos.sibling_module("sminos_loop")
    loop = loop_mod.Loop(waiter, interval=interval, feed=feed, queries=executor is not None)
    loop.watch = watch
    looked = [time.time()]

    def between():
        reap_inherited()
        watch.after_pass()
        sys.stdout.flush()
        if time.time() - looked[0] < interval:
            return False
        looked[0] = time.time()
        return own_code() != code

    try:
        changed = loop.run(stop, between)
    except MachineClaimed as e:
        sminos.daemon_log("refused: %s" % e)
        sminos.die(str(e), 1)
    if changed == loop_mod.FAILED:
        return "failed"
    if not changed or stop:
        return False
    me = os.getpid()
    if own_code() != code:
        settle_code(own_code(), stop)
        if stop:
            return False
        sminos.daemon_log("daemon run (pid %d): its code changed; restarting in place on the new code" % me)
        print("%s its code changed: restarting in place on the new code" % sminos.now())
    else:
        sminos.daemon_log("daemon run (pid %d): restarting in place, as its loop asked" % me)
    if not uplink.stop():
        sminos.daemon_log("daemon run (pid %d): its uplink did not stop; exiting instead, for the service manager to "
                          "restart it" % me)
        return True
    if stop:
        return False
    sheet_file(False)
    if executor is not None:
        executor.stop()
    if feed is not None:
        feed.close()
    waiter.stop()
    try:
        restart_in_place()
    except OSError as e:
        sminos.daemon_log("daemon run (pid %d): could not restart in place (%s); exiting for the service manager to "
                          "restart it" % (me, e))
    return True


def sheet_file(write):
    """`daemon/sheet.json`, {"pid", "keepers": 1}: this daemon judges a moved question sheet by its keeper (C8, N9).
    Written at the loop's start, removed at its stop and before a restart in place. A failure is logged: with no
    file, a sheet's transition waits, which is safe."""
    path = daemon_path("sheet.json")
    try:
        if write:
            sminos.write_json(path, {"pid": os.getpid(), "keepers": 1})
        else:
            os.unlink(path)
    except FileNotFoundError:
        pass
    except OSError as e:
        sminos.daemon_log("daemon/sheet.json could not be %s: %s" % ("written" if write else "removed", e))


def cmd_tick(_a):
    try:
        tick_all()
    except MachineClaimed as e:
        sminos.daemon_log("refused: %s" % e)
        sminos.die(str(e), 1)


def service():
    """The service manager `install` writes for: launchd on macOS, a systemd
    user unit on Linux. SMINOS_SERVICE (launchd or systemd) overrides it
    (tests)."""
    forced = os.environ.get("SMINOS_SERVICE")
    if forced:
        if forced not in ("launchd", "systemd"):
            sminos.die("SMINOS_SERVICE is launchd or systemd, not %r" % forced)
        return forced
    if sys.platform == "darwin":
        return "launchd"
    if sys.platform.startswith("linux"):
        return "systemd"
    sminos.die("daemon install writes a launchd agent (macOS) or a systemd user unit (Linux); this is %s"
               % sys.platform, 1)


def plist_path():
    return os.path.join(sminos.home_dir(), "Library", "LaunchAgents", LABEL + ".plist")


def unit_path():
    """Where the systemd user manager looks for the user's own units."""
    config = os.environ.get("XDG_CONFIG_HOME") or ""
    if not os.path.isabs(config):
        config = os.path.join(sminos.home_dir(), ".config")
    return os.path.join(config, "systemd", "user", UNIT)


def service_env():
    """What a service-run sminos needs (launchd's or systemd's): its registry
    root, the PATH that finds `claude` and `git`, the machine name when it is
    set, and the gateway route (the transport keys the gateway settings name,
    as this environment sets them), since `derive` runs `claude`; and
    where devcloud finds its seed key and profile (DEVCLOUD_SEED_FILE,
    DEVCLOUD_PROFILE) when this environment sets them, since the census
    asks devcloud, whose exit 6 is only as good as the environment it was
    asked in (T1's M5)."""
    env = {"SMINOS_HOME": sminos.root(), "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    for k in ("DAEMON_HOST", "DEVCLOUD_SEED_FILE", "DEVCLOUD_PROFILE"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    for k in sminos.gateway_env_keys():
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def installed_cli():
    """The CLI the service runs, its sminos.py: a path that outlives plugin
    updates. A CLI running from the plugin cache lives under a versioned
    directory an update prunes, so the service runs the marketplace clone
    instead (its `installLocation` in ~/.claude/plugins/known_marketplaces.json,
    kept up to date by the harness; the CLI is the sminos plugin's, in the
    clone's `sminos/` folder), and with no usable clone the install is
    refused rather than pointed at a path the next update deletes. Anything
    else — a development checkout — is stable as it is, and runs itself."""
    here = os.path.join(sminos.SCRIPT_DIR, "sminos.py")
    plugins = os.path.join(sminos.config_dir(), "plugins")
    if not here.startswith(os.path.realpath(os.path.join(plugins, "cache")) + os.sep):
        return here
    known = os.path.join(plugins, "known_marketplaces.json")
    location = marketplace_clone()
    stable = os.path.join(location, "sminos", "skills", "sminos", "scripts", "sminos.py") if location else ""
    if stable and os.path.isfile(stable):
        return stable
    sminos.die("daemon install: this sminos runs from the versioned plugin cache (%s), which a plugin update "
               "deletes, and the doperpowers marketplace clone it would run instead is missing (%s) — restore it "
               "(claude plugin marketplace add, or update the doperpowers marketplace), or run the install "
               "from a checkout of doperpowers (its sminos/ folder)" % (here, stable or "no doperpowers entry in %s" % known), 1)


def marketplace_clone():
    """The doperpowers marketplace clone's directory, "" for none: its
    `installLocation` in ~/.claude/plugins/known_marketplaces.json, which
    the harness keeps up to date."""
    known = os.path.join(sminos.config_dir(), "plugins", "known_marketplaces.json")
    try:
        with open(known) as f:
            return str(((json.load(f) or {}).get("doperpowers") or {}).get("installLocation") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def interpreter():
    """The Python the service runs sminos on: the one running this install,
    which imports sminos (sminos.MIN_PYTHON), pinned. Run through the
    launcher, the service would take the first python3 its PATH finds, and
    the PATH an install records can lead to one too old (macOS's own)."""
    if not (sys.executable and os.path.isabs(sys.executable)):
        sminos.die("daemon install: this Python does not say where it is (sys.executable is %r), so the service "
                   "cannot be pointed at it — run the install with a python3 from PATH" % sys.executable, 1)
    return sys.executable


def cmd_install(_a, *, quiet=False, environment=None):
    """Write the machine's service. Only setup loads it; on repair it
    carries forward the service's route, PATH and other settings."""
    env = environment or service_env()
    if service() == "systemd":
        install_systemd(quiet, env)
    else:
        install_launchd(quiet, env)


def install_file(path, data, mode=0o600):
    """Atomic and private from its first byte: the service and settings can carry credentials."""
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)


def install_launchd(quiet, env):
    with open(PLIST_TEMPLATE) as f:
        text = f.read()
    entries = "\n".join("    <key>%s</key><string>%s</string>" % (escape(k), escape(v))
                        for k, v in sorted(env.items()))
    python, cli = interpreter(), installed_cli()
    for key, value in (("LABEL", escape(LABEL)), ("PYTHON", escape(python)), ("SMINOS_CLI", escape(cli)),
                       ("ENV", entries), ("LOG", escape(os.path.join(sminos.root(), "daemon.out")))):
        text = text.replace("{{%s}}" % key, value)
    # launchd opens daemon.out in the registry before the daemon runs: on a
    # first install nothing has made the registry yet.
    os.makedirs(sminos.root(), mode=0o700, exist_ok=True)
    path = plist_path()
    install_file(path, text.encode())
    if quiet:
        return
    print("wrote %s: it runs %s on %s (Python %d.%d)\nload it:   launchctl bootstrap gui/$(id -u) %s\n"
          "unload it: launchctl bootout gui/$(id -u)/%s"
          % ((path, cli, python) + tuple(sys.version_info[:2]) + (path, LABEL)))


def unit_word(value, argument=False):
    """`value` as one double-quoted word of a unit file: quoted words are
    C-unescaped (the backslash, the quote, a line break escaped), and `%`
    starts a specifier (`%%`). A `$` stays as it is where nothing expands
    variables, in Environment= and in ExecStart's program path; an
    `argument` of ExecStart's has its variables expanded, so a `$` there is
    written `$$`."""
    if argument:
        value = value.replace("$", "$$")
    return '"%s"' % value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("%", "%%")


def install_systemd(quiet, env):
    """The systemd user unit, under the launchd agent's contract: the stable
    CLI, the same environment, a 0600 file, the output in daemon.out."""
    if "\n" in sminos.root() or "\r" in sminos.root():
        sminos.die("the registry path holds a line break, which the unit's output line cannot carry: %r"
                   % sminos.root(), 1)
    with open(UNIT_TEMPLATE) as f:
        text = f.read()
    log = os.path.abspath(os.path.join(sminos.root(), "daemon.out"))
    entries = "\n".join("Environment=%s" % unit_word("%s=%s" % (k, v)) for k, v in sorted(env.items()))
    python, cli = interpreter(), installed_cli()
    for key, value in (("PYTHON", unit_word(python)), ("SMINOS_CLI", unit_word(cli, argument=True)),
                       ("ENV", entries), ("LOG", log.replace("%", "%%"))):
        text = text.replace("{{%s}}" % key, value)
    # systemd opens daemon.out before the daemon runs: on a first install
    # nothing has made the registry yet.
    os.makedirs(sminos.root(), mode=0o700, exist_ok=True)
    path = unit_path()
    install_file(path, text.encode())
    if quiet:
        return
    print("wrote %s: it runs %s on %s (Python %d.%d)\n"
          "load it:   systemctl --user daemon-reload && systemctl --user enable --now %s\n"
          "unload it: systemctl --user disable --now %s\n"
          "to keep it running with nobody logged in (and from boot), lingering, once per user:\n"
          "           loginctl enable-linger" % ((path, cli, python) + tuple(sys.version_info[:2]) + (UNIT, UNIT)))


def held_by(path):
    """What a lock file's holder wrote in it ("pid N since T"), or "" when no
    process holds it."""
    with open(path, "a+") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_SH | fcntl.LOCK_NB)
            fcntl.flock(lf, fcntl.LOCK_UN)
            return ""
        except OSError:
            lf.seek(0)
            return lf.read().strip() or "pid unknown"


def uplink_status():
    """`daemon status`'s uplink lines: on a machine cut over to its endpoint,
    RL10 (local-only) or the endpoint's absence; before, no uplink, and an
    endpoint rl10.json names that has not welcomed this machine yet."""
    info, why = rl10.check()
    if rl10.cut_over():
        if info is None:
            return ["uplink: cut over; the endpoint is not running (%s)" % (why or "no endpoint at %s" % rl10.path())]
        up = held_by(daemon_path("uplink.lock"))
        return ["uplink: RL10 (local-only), %s" % ("running (%s)" % up if up else "not running")]
    if info is not None:
        return ["endpoint: present at %s but not enrolled: no complete welcome yet, so this machine is not cut over"
                % rl10.path()]
    return []


def spent_positions(project):
    """How many positions of the project's log are spent: events refused for
    good, by the endpoint (RL10's `spent`) or on import here, never stored
    (sminos_hublog keeps them in the project's uplink.json)."""
    try:
        with open(os.path.join(project.home, sminos.UPLINK_STATE)) as f:
            spent = json.load(f).get("spent")
    except (OSError, ValueError, AttributeError):
        return 0
    if not isinstance(spent, dict):
        return 0
    return sum(len({s for s in seqs if type(s) is int}) for seqs in spent.values() if isinstance(seqs, list))


def waiter_status(run):
    """`daemon status`'s lines on the running loop's waiter (M1 of the events
    spec), from its daemon/waiter.json: coverage (full or degraded, and why),
    the oldest fact not yet processed, a repair in progress, and the loop's
    figures. Nothing when no loop runs; a loop of older code writes no file."""
    if not run:
        return []
    m = re.match(r"pid (\d+)", run)
    try:
        with open(daemon_path("waiter.json")) as f:
            s = json.load(f)
    except (OSError, ValueError):
        return ["waiter: none reported (a daemon of earlier code, or one starting)"]
    if not isinstance(s, dict) or not m or s.get("pid") != int(m.group(1)):
        return ["waiter: none reported by this daemon (a daemon of earlier code, or one starting)"]
    age = lambda t: sminos.short_age(max(0.0, time.time() - float(t)))  # noqa: E731
    w = s.get("watches") or {}
    lim = s.get("limits") or {}
    head = "waiter: %s, coverage %s" % (s.get("waiter"), s.get("coverage"))
    why = s.get("why") or []
    if why:
        head += " (%s)" % "; ".join(why)
    out = [head]
    parts = ["%d director%s and %d file%s watched, %d process%s" % (
        w.get("dirs", 0), "y" if w.get("dirs") == 1 else "ies", w.get("files", 0), "" if w.get("files") == 1 else "s",
        w.get("pids", 0), "" if w.get("pids") == 1 else "es")]
    if lim.get("nofile"):
        parts.append("descriptor limit %s" % lim["nofile"])
    if lim.get("inotifyWatches"):
        parts.append("inotify watches allowed %s, instances %s" % (lim["inotifyWatches"], lim.get("inotifyInstances")))
    out.append("  " + ", ".join(parts))
    p = s.get("pass") or {}
    pokes = s.get("pokes") or {}
    facts = s.get("facts") or {}
    out.append("  last pass %s ago (%s ms, by %s), every %gs; %d facts, %d recovered by a pass or repair; pokes %s"
               % (age(p["at"]) if p.get("at") else "never", p.get("ms", "-"), p.get("by", "-"),
                  float(s.get("sweepEvery") or 0), facts.get("facts", 0), facts.get("recovered", 0),
                  "received %d" % pokes.get("received", 0) if pokes.get("listening")
                  else "off (%s)" % (pokes.get("why") or "no socket")))
    if s.get("oldestPending"):
        out.append("  oldest unprocessed fact: %s old" % age(s["oldestPending"]))
    else:
        out.append("  no fact waiting")
    lp = s.get("loop") or {}
    if lp:
        d = lp.get("deliveries") or {}
        out.append("  loop: on the projection, %d batches, %d project turns (%d full), %d delivery passes "
                   "(%d failed, %d paced), %d pending, %d whole-log reads, started in %s ms"
                   % (lp.get("batches", 0), lp.get("turns", 0), lp.get("full", 0), d.get("passes", 0),
                      d.get("failed", 0), d.get("paced", 0), lp.get("pending", 0), lp.get("whole", 0),
                      lp.get("startMs", "?")))
    if time.time() - float(s.get("updated") or 0) > 3 * float(s.get("sweepEvery") or 60):
        out.append("  (its report is %s old: the waiter may be stuck)" % age(s.get("updated") or 0))
    return out


def cmd_status(_a):
    run = held_by(run_lock_path())
    ticked = last_tick()
    print(("daemon: running (%s)" % run if run else "daemon: not running here")
          + (", last tick %s ago" % sminos.short_age(max(0.0, time.time() - ticked)) if ticked else ""))
    for line in waiter_status(run):
        print(line)
    for line in uplink_status():
        print(line)
    projects = sorted(sminos.known_logs(), key=lambda p: (p.name, p.id))   # a channel's log is uploaded too
    if rl10.cut_over():
        # Each one is a line in daemon.log, with its writer, seq and reason.
        for p in projects:
            n = spent_positions(p)
            if n:
                print("%s: %d spent position%s (refused for good, never stored or delivered; daemon.log names each)"
                      % (p.name, n, "" if n == 1 else "s"))
    for p in projects:
        rec = daemon_record(p)
        if not rec.get("tick"):
            print("%s: never ticked" % p.name)
            continue
        # The record changes only with what a tick finds; every tick since
        # found the same (its result, or its failure, is the record's).
        changed = sminos._ts_epoch(rec["tick"])
        last = max(t for t in (changed, ticked, 0.0) if t is not None)
        print("%s: last tick %s ago — %s" % (p.name, sminos.short_age(max(0.0, time.time() - last)),
                                             tick_line(p, {**(rec.get("result") or {}), "error": rec.get("error")})
                                             .split(": ", 1)[1]))
    d = machine_record().get("derive") or {}
    if d.get("started"):
        print("derive: last started %s ago%s" % (sminos.short_age(max(0, time.time() - float(d["started"]))),
                                                 ", still running" if derive_running(d) else ""))
    pause = sminos.derive_pause_read()
    if pause.get("since"):
        try:
            until = float(pause.get("until") or 0)
            print("derive: forks paused since %s (daemon.log says why)%s" % (
                sminos._utc(float(pause["since"])), ", until %s" % sminos._utc(until) if until > time.time() else ""))
        except (TypeError, ValueError):
            pass


# `daemon owed`: what this machine still owes, read beside a running daemon
# from what it and its uplink keep on disk, never from their memory. Each
# kind, in the order a line names them:
#   deliveries  events owed to a member of this machine (a session joined
#               from here), from its delivery record's settled prefix
#               (delivered/<session>.json), the revoked marks left out
#   words       those of them a cut-over machine's endpoint decides (a
#               person's words, sminos.words_route "ask"), asked or not: an
#               ask out is the uplink's memory, the event owed is its record
#   upload      this machine's own events (the writers the uplink uploads)
#               past `taken` in the project's uplink-taken.json (sminos_hublog)
#   queued      its operator writer's appends that wait for the upstream's
#               head of it (projects/<id>/queued/, sminos.waits_for_head):
#               not in the log yet, so neither uploaded nor delivered
#   refused     the positions of those writers where the upstream holds
#               another event (its `conflicts`): no handshake resolves one,
#               so the owner looks at it before a cutover
#   kept        the settlements (requests-owed.json, but those relayed) and
#               the compaction and op messages (rpcs-owed.json) kept under
#               daemon/ (sminos_owed), by the project each names
#   host        a cut-over machine's host store past `host_sent`
#   outcomes    delivery outcomes not yet posted (outcomes.jsonl)
# Upload, refused, kept, host and outcomes only for a project of this
# machine's upstream (a hub project of the org it is enrolled in, or cut over
# to): with none, nothing is owed up. Queued is counted in any project: what
# waits after the machine left its upstream (its identity.json gone before
# the first `have`) has nothing to release it but an enrolment under its name again,
# and appending it here could take a seq the hub holds. Events owed to a
# closed terminal session (sminos_outcomes.closed_sessions: reported
# `recorded`, delivered if it comes back) are counted on their own line and
# owed by no one: they are in the log, which nothing loses.
OWED_KINDS = ("deliveries", "words", "upload", "queued", "refused", "kept", "host", "outcomes")
OWED_REFS = 3   # references printed per kind, at most


class Uninspectable(Exception):
    """A state file `daemon owed` reads is there and cannot be read as one:
    no evidence that nothing is owed (an absent file is, where absence means
    nothing is kept)."""

    def __init__(self, path, why):
        super().__init__("%s: %s" % (path, why))
        self.path, self.why = path, why


def inspected(path):
    """A JSON state file as written, or None when there is none; Uninspectable
    when it is there and unreadable or not JSON (the reason names no byte of
    it)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Uninspectable(path, "unreadable: %s" % (e.strerror or type(e).__name__))
    except ValueError:
        raise Uninspectable(path, "not JSON")


def readable(path):
    """Uninspectable unless the file can be opened to read (a log or host
    store file, which the readers would otherwise pass by as empty)."""
    try:
        with open(path, "rb"):
            pass
    except FileNotFoundError:
        pass
    except OSError as e:
        raise Uninspectable(path, "unreadable: %s" % (e.strerror or type(e).__name__))


def seq_vector(raw):
    return {w: s for w, s in raw.items() if isinstance(w, str) and type(s) is int} if isinstance(raw, dict) else {}


def file_age(path):
    """A kept file's last write (epoch s): its items are at least as old."""
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def kept_items(name):
    """The items of a file under daemon/ that sminos_owed keeps, [] when there
    is none; Uninspectable when it is there and is not one this version
    reads (sminos_owed.Kept passes such a file by: no evidence here)."""
    path = daemon_path(name)
    d = inspected(path)
    if d is None:
        return path, []
    version = sminos.sibling_module("sminos_owed").VERSION
    if not (isinstance(d, dict) and d.get("version") == version and isinstance(d.get("owed"), list)):
        raise Uninspectable(path, "not a version %d file of what is owed" % version)
    return path, d["owed"]


def owed_kept(failed):
    """{project id: [(at, ref)]} of the messages kept under daemon/ that no
    endpoint has taken yet; a file that cannot be inspected goes to
    `failed`."""
    out = {}
    reqs = sminos.sibling_module("sminos_requests")
    relayed = reqs.load_relayed()   # unreadable: none relayed, so more counted, never less
    try:
        path, items = kept_items(reqs.OWED_FILE)
        for item in items:
            if not (isinstance(item, dict) and isinstance(item.get("project"), str)):
                continue
            sid = str(item.get("session") or "")
            if (item.get("request"), item.get("t")) in relayed.get(sid, ()):
                continue   # done with: a restarted uplink passes it by
            out.setdefault(item["project"], []).append((file_age(path), "settled %s" % sid[:8]))
    except Uninspectable as e:
        failed.append(e)
    try:
        path, items = kept_items("rpcs-owed.json")   # sminos_rpc.OWED_FILE, not imported for a name
        for frame in items:
            m = frame.get("message") if isinstance(frame, dict) else None
            if isinstance(m, dict) and isinstance(m.get("project"), str):
                out.setdefault(m["project"], []).append(
                    (file_age(path), "%s %s" % (m.get("kind"), str(m.get("session") or "")[:8])))
    except Uninspectable as e:
        failed.append(e)
    return out


def store_files(project, store):
    return sorted(glob.glob(os.path.join(glob.escape(project.home), store, "*.jsonl")))


def member_owed(project, out, failed):
    """What a project's log owes its members joined from here, by each
    session's delivery record, into `out`'s `deliveries` and `words`; what
    waits for a closed or held session, returned."""
    outcomes = sminos.sibling_module("sminos_outcomes")
    events = sminos.log_read(project)
    info = sminos._projection(events)
    to = sminos.delivery_addressees(project, events)
    closed = outcomes.closed_sessions(types.SimpleNamespace(info=info))
    cut, gone = rl10.cut_over(), []
    for sid, r in sorted(info.items()):
        joined = r["joined"] or {}
        member = bool(r["latest"]) and r["latest"]["kind"] == "joined" \
            and sminos.is_self(str(joined.get("machine") or ""), sid)
        if sid not in to or not (member or sid in closed) or not sminos.valid_name(sid):
            continue
        try:
            record = inspected(os.path.join(project.home, "delivered", sid + ".json"))
            if record is not None and not isinstance(record, dict):
                raise Uninspectable(os.path.join(project.home, "delivered", sid + ".json"), "not a delivery record")
        except Uninspectable as e:
            failed.append(e)
            continue
        alias = str((r["renamed"] or joined).get("alias") or sid[:8])
        for e in sminos._owed(to[sid], sid, sminos.delivered_load(project, sid)):
            item = (sminos._ts_epoch(e.get("ts")), "%s → %s" % (sminos.event_ref(e), alias))
            if sid in closed or not member:   # a held member's (M3) waits for its reopening: no debt
                gone.append(item)
            elif cut and sminos.words_route(project, e) == "ask":
                out["words"].append(item)
            else:
                out["deliveries"].append(item)
    return gone


def channel_owed(channel, out, failed):
    """What a channel's log owes this machine's threads in it (CH2's M2:
    sminos_channels.owed_here, by each thread's own delivery record, never by
    a session), into `out`, under the thread's alias as its record has it;
    what waits for a thread this machine holds (stopped, not woken), as a
    project's held member's does, returned. A delivery record that cannot be
    read goes to `failed`; a thread whose own record cannot be read is not
    among the holders, and is named nowhere."""
    channels = sminos.channels_module()
    cut, gone = rl10.cut_over(), []
    for d, owed in channels.owed_here(channel):
        if owed is None:
            path = os.path.join(channel.home, "delivered", d.thread + ".json")
            try:
                # Absent to an open, though the strict reader found a file there: a link to no file.
                failed.append(Uninspectable(path, "not a delivery record" if inspected(path) is not None
                                            else "unreadable: it links to no file"))
            except Uninspectable as e:
                failed.append(e)
            continue
        record = sminos.threads_module().get(d.thread) or {}
        alias = str(record.get("alias") or d.thread[:8])
        held = bool(owed) and sminos.hold_for(d.session)
        for e in owed:
            item = (sminos._ts_epoch(e.get("ts")), "%s → %s" % (sminos.event_ref(e), alias))
            if held:
                gone.append(item)
            elif cut and sminos.words_route(channel, e) == "ask":
                out["words"].append(item)
            else:
                out["deliveries"].append(item)
    return gone


def owed_in(project, upstream, kept, failed):
    """({kind: [(at, ref)]}, [(at, ref)] owed to closed sessions) of one
    project; `upstream`, whether it is a project of this machine's upstream.
    A file it cannot inspect goes to `failed`, and what it holds is not
    counted."""
    outcomes = sminos.sibling_module("sminos_outcomes")
    out = {k: [] for k in OWED_KINDS}
    for path in store_files(project, "log") + store_files(project, sminos.HOST_STORE):
        try:
            readable(path)
        except Uninspectable as e:
            failed.append(e)
    if sminos.is_channel_id(project.id):
        gone = channel_owed(project, out, failed)
    else:
        gone = member_owed(project, out, failed)
    # With or without an upstream (the kinds above).
    for path in store_files(project, sminos.QUEUED):
        try:
            readable(path)
        except Uninspectable as e:
            failed.append(e)
            continue
        for e in sminos.queued_events(path):
            out["queued"].append((sminos._ts_epoch(e.get("ts")), "%s (%s)" % (
                e["writer"], "waits for its head" if upstream else "no upstream releases it")))
    if not upstream:
        return out, gone
    try:
        state = inspected(os.path.join(project.home, sminos.UPLINK_STATE))
        if state is not None and not isinstance(state, dict):
            raise Uninspectable(os.path.join(project.home, sminos.UPLINK_STATE), "not the uplink's state")
        state = state or {}   # none yet: nothing taken, nothing sent
    except Uninspectable as e:
        failed.append(e)   # its upload and host kinds are not counted
        state = None
    taken_path = os.path.join(project.home, sminos.sibling_module("sminos_hublog").TAKEN_FILE)
    try:
        taken = inspected(taken_path)
        if taken is not None and not isinstance(taken, dict):
            raise Uninspectable(taken_path, "not the uplink's record of what was taken")
        taken = taken or {}   # none: nothing taken, no conflict
    except Uninspectable as e:
        failed.append(e)   # its upload kind is not counted
        taken = None
    if taken is not None:
        for w, at in sorted(seq_vector(taken.get("conflicts")).items()):
            out["refused"].append((file_age(taken_path), sminos.event_ref({"writer": w, "seq": at})))
    if state is not None:
        me, former = sminos.machine_identity()
        # The uplink's own rules: it uploads this machine's writers under its
        # name now, and `legacy/` ones while the hub names it the archive
        # (HubLog.own; a former name's events are rejoined under the new
        # name, never uploaded), and sends a session's host events under its
        # name now or a former one (HubLog.is_own, host_pass).
        names = {me, *former}

        def uploads(w):
            return w.startswith(me + "/") or (state.get("archive") is True and w.startswith("legacy/"))

        def hosts(w):
            return w.split("/", 1)[0] in names and bool(sminos.writer_session(w))

        for store, sent, kind, own in (("log", seq_vector((taken or {}).get("taken")), "upload", uploads),
                                       (sminos.HOST_STORE, seq_vector(state.get("host_sent")), "host", hosts)):
            if kind == "upload" and taken is None:
                continue
            for path in store_files(project, store):
                for e in sminos._log_file_events(path):
                    if own(e["writer"]) and e["seq"] > sent.get(e["writer"], 0):
                        out[kind].append((sminos._ts_epoch(e.get("ts")), sminos.event_ref(e)))
    out["kept"] = list(kept.get(project.id, ()))
    box = outcomes.Outbox(project)
    try:
        with open(box.path, encoding="utf-8", errors="replace") as f:
            lines = f.read().split("\n")
    except FileNotFoundError:
        lines = []
    except OSError as e:
        failed.append(Uninspectable(box.path, "unreadable: %s" % (e.strerror or type(e).__name__)))
        lines = []
    for line in lines:
        try:
            rec = json.loads(line) if line.strip() else None
        except ValueError:
            continue   # the uplink passes such a line by too (Outbox.take)
        ev = rec.get("event") if isinstance(rec, dict) and isinstance(rec.get("event"), dict) else {}
        if isinstance(ev.get("writer"), str) and type(ev.get("seq")) is int:
            out["outcomes"].append((file_age(box.path), "%s → %s" % (sminos.event_ref(ev),
                                                                     str(rec.get("session") or "")[:8])))
    return out, gone


def owed_line(name, items, what):
    """`<project>: <what> N, oldest A — <kind> N [refs, …], …`: the counts
    and at most OWED_REFS references a kind, never a body."""
    ats = [at for got in items.values() for at, _ in got if at is not None]
    oldest = ", oldest %s" % sminos.short_age(max(0, time.time() - min(ats))) if ats else ""
    kinds = []
    for kind, got in items.items():
        if got:
            refs = [ref for _, ref in got[:OWED_REFS]] + (["…"] if len(got) > OWED_REFS else [])
            kinds.append("%s %d [%s]" % (kind, len(got), ", ".join(refs)))
    return "%s: %s %d%s — %s" % (name, what, sum(len(got) for got in items.values()), oldest, ", ".join(kinds))


def enrollment_inspected(failed):
    """sminos.enrollment(), once the file it is read from, identity.json, is
    inspected. One there that cannot be read as an identity goes to `failed`,
    and no upstream is read (sminos.enrollment would read it as none); only
    absence is "not enrolled"."""
    try:
        if rl10.cut_over():
            path = rl10.identity_path()
            if not rl10.valid_identity(inspected(path)):
                raise Uninspectable(path, "not an identity")
    except Uninspectable as e:
        failed.append(e)
        return None
    return sminos.enrollment()


def cmd_owed(_a):
    """`daemon owed`: a line per project that owes anything, one per project
    with events waiting for closed sessions, one per state file it could not
    inspect, "nothing owed" when none owes and every file was read; exit 1
    unless that, else 0. It only reads: no lock, no write, no migration
    (sminos.main routes it before one)."""
    failed = []
    for path in sorted(glob.glob(os.path.join(glob.escape(sminos.projects_root()), "*", "project.json"))):
        try:
            if not isinstance(inspected(path), dict):
                raise Uninspectable(path, "not a project's registration")
        except Uninspectable as e:
            failed.append(e)   # known_projects passes it by: its project is not read at all
    e = enrollment_inspected(failed)
    kept = owed_kept(failed) if e is not None else {}
    owing, names = False, {}
    for p in sorted(sminos.known_logs(all_seats=[]), key=lambda p: (p.name, p.id)):   # a channel's uploads too
        names[p.id] = p.name
        upstream = e is not None and isinstance(p.hub, dict) and p.hub.get("org") == e["org"] \
            and not sminos.org_retired(p.id)
        items, gone = owed_in(p, upstream, kept, failed)
        if upstream:
            kept.pop(p.id, None)
        if any(items.values()):
            owing = True
            print(owed_line(p.name, items, "owed"))
        if gone:
            print(owed_line(p.name, {"closed sessions": gone}, "waiting") +
                  " (in the log, delivered if they come back: not owed)")
    for pid, got in sorted(kept.items()):
        owing = True   # kept for a project not known here, or no longer an upstream one: still not taken
        print(owed_line(names.get(pid, pid), {"kept": got}, "owed"))
    for f in failed:
        print("%s: cannot be inspected (%s): what it holds is not counted" % (f.path, f.why))
    if not owing and not failed:
        print("nothing owed")
    sys.exit(1 if owing or failed else 0)


def cmd_daemon(a):
    # The daemon acts for the machine, never as a session: a `by`, a sender,
    # or a derivation fork must not take the identity of whoever started it.
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    if a.op == "uplink":
        sminos.sibling_module("sminos_uplink").cmd_uplink(a)
        return
    if a.op == "probe":
        sminos.sibling_module("sminos_uplink").cmd_probe(a)
        return
    if a.op == "policy":
        sminos.sibling_module("sminos_policy").cmd_policy(a)
        return
    if a.op == "profile":
        profile.cmd_profile(a)
        return
    {"run": cmd_run, "tick": cmd_tick, "install": cmd_install, "status": cmd_status,
     "owed": cmd_owed, "census": cmd_census, "board": cmd_board}[a.op](a)
