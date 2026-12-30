#!/usr/bin/env python3
"""sminos_home: a session's home, and what sminos keeps of it, taken from one
machine to another (docs/doperpowers/specs/2026-12-26-session-move-design.md,
D6 to D8; contract X2). The mover calls it, step by step, each step under the
move's id (`op`) and repeatable: a step already done answers as it did, one cut
short is finished.

    at the source, A                              at the destination, B
    check(session, to)                            check_there(facts)
    hold(session, op, to)
    -- the stop --
    export(session, op)      the bundle ------->  install(session, op)
    -- `committed` --
    transfer(session, op)                         arrived(session, op, mail=False)
    transferred(session, op)                      -- its agents are revived --
                                                  arrived(session, op)
                                                  moved_seen(session, op) / let_up(session, op)
    undone instead:
    retake(session, op)                           uninstall(session, op)
    release(session, op)

Where the session lives is said by its marker (sminos_marker), whose one writer
this is. What is written here of the session while its marker keeps every other
writer away is written inside at_work(session).

**The bundle**, `$SMINOS_HOME/moves/<op>/home/`: `bundle.json`, and under
`files/` the session's own files by their paths under $SMINOS_HOME (FILES).
Its delivery records are in `bundle.json`, as the conversations have them
(sminos_landing.compare): nothing in them is an offset, a process or an attempt
of A's. What A puts aside once the session is gone lies in
`moves/<op>/aside/`, what B had of an earlier stay in `moves/<op>/replaced/`,
both by the same paths.

**The number of the home** (`home`; sminos_threads.Fold) is settled at the cut,
in the bundle, one more than the source's own: both ends speak with it.
"""

import contextlib
import json
import os
import shutil
import time

import sminos as S
import sminos_landing as landing
import sminos_marker as marker
from sminos_move_journal import Refused

LOCK_WAIT = 20.0          # s a step waits for a delivery in flight, or for another writer of the session's records
FRONTIER_WAIT = 30 * 60.0 # s B waits for its log to hold what A's held at the cut, before it delivers all the same
KEPT = ("awaits", "cuts", "late", "left", "instances", "tasks")   # what of one stay's marker the next one's still says
RELEASED = "released"     # moves/<op>/released: the session was let go of here
AGAIN = "again.json"      # moves/<op>/again.json: what is owed again after an undone move (owed_again)
HAVE_ASKED = ".have"      # moved/.have/<project>: the hub's word of what it holds is wanted (_ask_have)
HAVE_WAIT = 6.0           # s a check waits for that word
RECORD_WAIT = 2.0         # s an engine record that does not read may take to be whole again (_runs)
CARRY = ".carry"          # moved/.carry/<session>: it may hold carried positions of its own (carrying)


# ------------------------------------------------------------------ the marker, and who may write


@contextlib.contextmanager
def at_work(session):
    """The session's own move at work in this thread: what refuses such a session (its wake lock, its records, its
    lifecycle) lets this one through. Whatever starts or ends its process for the move does so inside it."""
    was = getattr(S._HOME_WRITING, "session", None)
    S._HOME_WRITING.session = session
    try:
        yield
    finally:
        S._HOME_WRITING.session = was


@contextlib.contextmanager
def _step(session, op, wait=LOCK_WAIT):
    """One step of a move: the session's steps one at a time, on caches read afresh, as the move's own. Refused where
    another one is not done within `wait` s."""
    if not (isinstance(op, str) and S.valid_name(op) and isinstance(session, str) and S.UUID_RE.fullmatch(session)):
        raise Refused("no session or no move is named")
    os.makedirs(marker.folder(), mode=0o700, exist_ok=True)
    try:
        with S.flocked(os.path.join(marker.folder(), session + ".lock"), lock_until=time.time() + wait), \
                at_work(session):
            S.forget_caches()
            yield marked(session)
    except S.LockBusy as e:
        raise Refused("another process is at work on what sminos keeps of the session (%s)" % (e or "a lock is busy"))
    finally:
        S.forget_caches()


def marked(session):
    """The session's marker, a copy to change; {} for none. Refused where one is there and does not read."""
    try:
        return json.loads(json.dumps(marker.read(session)))
    except marker.Unreadable as e:
        raise Refused(str(e))


def _mark(session, m):
    m = {"v": 1, "session": session, **m, "at": S.now()}
    assert marker.whole(m, session), "no marker: %r" % (m,)
    S.write_json(marker.path_of(session), m, durable=True)
    return m


def _unmark(session, before):
    """The marker as it was before the move, or none."""
    if before:
        S.write_json(marker.path_of(session), before, durable=True)
        return
    with contextlib.suppress(FileNotFoundError):
        os.unlink(marker.path_of(session))


def _of(m, op, *states):
    return bool(m) and m.get("op") == op and m.get("state") in states


def _where(m):
    return str((m.get("machine") or {}).get("name") or "another machine")


# ------------------------------------------------------------------ paths


def folder(op):
    return os.path.join(S.root(), "moves", op)


def bundle_dir(op):
    return os.path.join(folder(op), "home")


def bundle(op):
    """The move's bundle as it lies here; {} for none, or for one not whole. Refused where it cannot be read now."""
    try:
        with open(os.path.join(bundle_dir(op), "bundle.json"), encoding="utf-8") as f:
            b = json.load(f)
    except (FileNotFoundError, ValueError):
        return {}
    except OSError as e:
        raise Refused("the move's own copy of what sminos keeps of the session cannot be read: %s" % e)
    return b if isinstance(b, dict) and b.get("v") == 1 and b.get("op") == op else {}


def _rel(path):
    return os.path.relpath(path, S.root())


def _records(session, thread):
    """The paths (under $SMINOS_HOME) at which the session has a record of its own: what travels with it."""
    out = []
    for tid in {t for t in (thread, session) if t}:
        out += ["threads/%s.json" % tid, "threads/ended/%s.json" % tid]
        out += ["%s.json" % tid, "%s.reply.txt" % tid]
    out += ["%s/%s.json" % (d, session) for d in ("session-records", "names", "sessions", "bridge")]
    own = S.last_project(session)
    if own is not None:   # what became of messages to it, which its new machine tells on (sminos_fate)
        out.append("projects/%s/fates/%s.json" % (own.id, session))
    return out + ["fates/told/%s.json" % session] + _sheet(session)


def _sheet(session):
    """Its question sheet: the record it keeps, whichever session's directory that is in, and its pointers."""
    sheet = S.sibling_module("sminos_sheet")
    r = sheet.resolve_record(session)
    out = [_rel(sheet.pointer_path(session)), _rel(sheet.today_path(session))]
    if r is not None and (r["keeper"] == session or r["role"] is None and r["storage"] == session):
        out.append(_rel(sheet.record_dir(r["storage"])))
    return out


def _here_only(session, thread):
    """What is of this machine alone, and goes aside with the session: hand-over notes, the arrival ledger, a launch
    looked up, what was reported of it to the hub, the listing of its messages (made afresh where it goes). No bundle names them."""
    out = ["arrivals/%s.json" % session, "launch/%s.json" % session, "fates/%s.json" % session]
    for pid in _logs_here():
        out += ["projects/%s/pushes/%s%s" % (pid, session, ext) for ext in (".jsonl", ".agents.jsonl")]
        out.append("projects/%s/recorded/%s.json" % (pid, session))
        out.append("projects/%s/cursors/export/%s.json" % (pid, session))   # how far it exported: `export` travels
        out += ["projects/%s/delivered/%s.json" % (pid, k) for k in {session, thread} if k]
    return out


def _logs_here():
    return [os.path.basename(os.path.dirname(p)) for p in S.registration_paths()]


def _present(rels):
    return [r for r in rels if os.path.lexists(os.path.join(S.root(), r))]


def _place(src, dst):
    """A copy of src put in dst's place, whole or not at all: a file by rename; a folder by the rename of a copy made
    beside it, what stood there renamed away first. Modes and times are src's."""
    os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
    tmp = "%s.move-%d" % (dst, os.getpid())
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(src, tmp, symlinks=True)
        old = tmp + ".old"
        if os.path.lexists(dst):
            os.rename(dst, old)
        os.rename(tmp, dst)
        shutil.rmtree(old, ignore_errors=True)
        return
    shutil.copy2(src, tmp, follow_symlinks=False)
    os.replace(tmp, dst)


def _aside(rels, op, kind):
    """Each path moved to `moves/<op>/<kind>/`; one that lies there already stays as it lies."""
    base = os.path.join(folder(op), kind)
    for r in _present(rels):
        src, dst = os.path.join(S.root(), r), os.path.join(base, r)
        os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
        if os.path.lexists(dst):
            _remove(src)
        else:
            os.rename(src, dst)


def _remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)


def _back(op, kind):
    """What _aside moved away, moved back to where it was."""
    base = os.path.join(folder(op), kind)
    for r in _leaves(base):
        dst = os.path.join(S.root(), r)
        os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
        _remove(dst)
        os.rename(os.path.join(base, r), dst)
    shutil.rmtree(base, ignore_errors=True)


def _leaves(base):
    """The paths _aside put under `base`: its files, and a sheet's record as the one folder it is."""
    def unread(e):
        if not isinstance(e, FileNotFoundError):
            raise e   # its files would be taken for none, and go with the folder
    out = []
    for d, subs, files in os.walk(base, onerror=unread):
        r = os.path.relpath(d, base)
        if os.path.dirname(r) == "sheet" and S.UUID_RE.fullmatch(os.path.basename(r)):
            out.append(r)
            subs[:] = []
            continue
        out += [os.path.normpath(os.path.join(r, n)) for n in files]
    return out


# ------------------------------------------------------------------ the logs a session reads


class _Log:
    """One log the session reads: a project's under its own id, a channel's under its thread's."""

    def __init__(self, project, session, thread=None):
        self.p, self.session, self.thread = project, session, thread
        self.key = thread["thread"] if thread else session
        read, self.events = S._store_whole(project, "log", shared=True)
        unread = [os.path.basename(path) for path, key in read if key is None and os.path.lexists(path)]
        if unread:   # what is owed from it would be taken for read
            raise Refused("the log of %s cannot be read: %s" % (project.name, ", ".join(unread)))

    def lock(self):
        return S.flocked(S.project_path(self.p, "delivered", S.reader_key(self.key) + ".lock"),
                         lock_until=time.time() + LOCK_WAIT)

    def record(self):
        return S._writable(self.p, self.key)

    def addressed(self, record):
        """Every event of the log for the session, in the log's order, whatever the record says; a carried one under
        the address its sender knows."""
        carried = {}   # those of an earlier session it continues that are settled here too
        for k in record:
            parts = k.split(":", 3)
            if k.startswith("!carry:") and len(parts) == 4 and parts[2].isdigit():
                carried[parts[3], int(parts[2])] = parts[1]
        if self.thread:
            channels = S.channels_module()
            debt = channels.debt(self.p, self.thread)
            mine = {(e["writer"], e["seq"]) for e in (channels.owed(debt, self.events, {}) if debt else ())}
        else:
            mine = {(e["writer"], e["seq"]) for e in S._owed(self.events, self.session, {})}
        out = []
        for e in self.events:
            at = (e["writer"], e["seq"])
            source = carried.get(at)
            if source and source != self.session and (self.thread or S.addressed_to(e, source, carried=True)):
                out.append(S.CarriedEvent(e, source))
            elif at in mine:
                out.append(e)
        return out

    def agent(self, e):
        if self.thread:
            to = S.agent_target(e, self.thread["thread"])
            return to["agent"] if to and to.get("session") == self.session else ""
        return S.agent_of(e, self.session)


def _logs(session, thread):
    """The logs the session has a delivery record in, or is a member of: every project's, then its channels'."""
    out = []
    own = S.last_project(session)
    held = set(S.threads_module().held_set(thread)) if thread else set()
    for pid in _logs_here():
        channel = S.is_channel_id(pid)
        key = thread["thread"] if channel and thread else session
        if channel and pid not in held:
            continue
        if not channel and pid != getattr(own, "id", None) \
                and not os.path.exists(os.path.join(S.projects_root(), pid, "delivered", key + ".json")):
            continue
        p = S.known_project(pid)
        if p is not None:
            out.append(_Log(p, session, thread if channel else None))
    return out


def _compared(session, thread, m, transcripts):
    """[(log, the record as the conversations have it, [events owed])]: the comparison of D6, main's transcript and
    each addressed subagent's read once for all the logs. Nothing is written."""
    logs = _logs(session, thread)
    now = time.time()
    since = max(float(m.get("started") or now - landing.UNKNOWN_START), now - landing.KEPT)
    read_only = S.sibling_module("sminos_policy").read_only()
    talks = landing.Conversations(transcripts.get("main"), transcripts.get("agents"))
    work, asked = [], []
    for log in logs:
        record = log.record()
        events = log.addressed(record)
        work.append((log, record, events, len(asked)))
        asked += [(log.p.name, e, log.agent(e)) for e in events]
    try:
        held = talks.held(asked)
    except OSError as e:
        raise Refused("its transcript cannot be read (%s), so what it has read is not known" % e)
    out = []
    for log, record, events, at in work:
        try:
            noted = landing.handed_over(log.p, log.key, session)
        except OSError as e:
            raise Refused("what was handed to it cannot be read: %s" % e)

        def lost(e, log=log):
            when = S._ts_epoch(e.get("ts"))
            return when is not None and when >= since and not e.get("wake") \
                and not (read_only and S.sibling_module("sminos_policy").outside_origin(e))

        # One given up on stays so: its sender may have been told to send another (sminos_fate).
        ended = S.fate_module().given_up(log.p, session)
        new, owed = landing.compare(
            record, session, events, lambda i, at=at: at + i in held,
            lambda e, noted=noted, ended=ended: (e["writer"], e["seq"]) in noted - ended,
            lambda e, lost=lost, ended=ended: (e["writer"], e["seq"]) not in ended and lost(e))
        out.append((log, new, owed))
    return out


def _transcripts(session, op, given):
    """Where its transcripts lie: as the caller says, where the engine keeps them, or where the fence put them."""
    if given:
        return {"main": given.get("main"), "agents": given.get("agents")}
    main = S.transcript_now(session)
    if not main:
        d = os.path.join(marker.folder(), session, op)
        found = [os.path.join(r, session + ".jsonl") for r, _, names in os.walk(d) if session + ".jsonl" in names]
        main = found[0] if found else None
    if not main:
        raise Refused("no transcript of the session is on this machine")
    agents = os.path.join(os.path.dirname(main), session, "subagents")
    if not os.path.isdir(agents):
        d = S.session_config_dir(session)
        hits = [os.path.join(d, "projects", n, session, "subagents") for n in _listed(os.path.join(d, "projects"))]
        agents = next((h for h in hits if os.path.isdir(h)), None)
    return {"main": main, "agents": agents}


def _listed(d):
    try:
        return sorted(os.listdir(d))
    except OSError:
        return []


# ------------------------------------------------------------------ the check


def hub_takes_moved():
    """Whether a `moved` may go up now: the endpoint's last welcome listed it, and its org frame said the hub does."""
    if not S.audience_module().advertised("moved"):
        return False
    try:
        return S.json_at(S.org_path()).get("hub_takes_moved") is True
    except (OSError, ValueError, AttributeError):
        return False


def _capable(lasting=False):
    """[why] this machine's side cannot take a session's `moved`: its endpoint or, behind it, the hub is older. A link
    that is down now is no reason where only a `lasting` one counts."""
    out = []
    rl10 = S.sibling_module("sminos_rl10")
    if not rl10.cut_over():
        return ["it is not enrolled with a hub"]
    if not S.audience_module().advertised("moved"):
        out.append("its MAWS does not know how to move a session: it needs an update")
    try:
        org = S.json_at(S.org_path())
    except (OSError, ValueError):
        org = {}
    if org.get("hub_connected") is False and not lasting:
        out.append("it is not connected to the hub")
    elif org.get("hub_connected") is not False and org.get("hub_takes_moved") is not True:
        out.append("the hub does not take a session's move, or has not said so to it")
    return out


def _runs(session):
    """The record of the process that runs the session, None for none. Refused where that cannot be told: the record
    of a live process does not read, looked at for a moment, since the engine writes one in place."""
    until = time.monotonic() + RECORD_WAIT
    while True:
        with S.fresh_records():   # the names are the same read's
            unread = [n for n in S._PEERS_UNREAD if not n[:-len(".json")].isdigit() or S.pid_alive(int(n[:-len(".json")]))]
            peer = S.session_running(session)
        if peer is not None:
            return peer
        if not unread:
            return None
        if time.monotonic() > until:
            raise Refused("whether a process of the session runs cannot be told: the engine's record %s does not read"
                          % unread[0])
        time.sleep(0.1)


def check(session, to=None, op=None):
    """What of the session's sminos state keeps it from moving, read and nothing changed: {"refuse": [sentence],
    "warn": [sentence], "facts": what check_there needs}. `to`: {"machine", "ref"} of the destination. With `op` it is
    asked again at that move's cut, everything copied: only what lasts, or would be lost, refuses then."""
    refuse, warn, threads, records = [], [], S.threads_module(), S.records_module()
    S.forget_caches()
    try:
        m = marked(session)
    except Refused as e:
        return {"refuse": [str(e)], "warn": [], "facts": {}}
    to = dict(to or {})   # the machine meant, not only its name: one enrolled again under it is another
    to["ref"] = to.get("ref") or (_in_org("name", to.get("machine")) or {}).get("ref")
    if op and _of(m, op, "moving"):
        pass
    elif m and m["state"] != "here":
        refuse.append(marker.silent(session) or "another move of it is under way")
    elif m.get("mail") is False:
        refuse.append("its last move is not finished")
    refuse += ["this machine cannot move a session: %s" % why for why in _capable(lasting=bool(op))]
    thread = threads.thread_of(session, ended=False, fresh=True)
    rec = records.read(session)
    project = S.member_project_now(session)
    if rec is None:
        refuse.append("this machine's record of it cannot be read" if records.unreadable(session)
                      else "sminos has no record of it on this machine")
    elif thread is None or thread["current"] != session or threads.record_ended(thread):
        refuse.append("it is no thread of this machine now")
    elif thread.get("pending") and not op:
        refuse.append("a change of its thread's record is not finished: try again in a minute")
    try:
        peer = _runs(session)
    except Refused as e:
        peer = None
        refuse.append(str(e))
    if peer is not None and peer.get("kind") != "bg":
        refuse.append("it is open in a terminal: send it to the background first (/background)")
    if rec is not None:
        refuse += _not_plain(session, rec)
    if project is None:
        refuse.append("it is a member of no project")
    elif not project.hub:
        refuse.append("its project %s has no hub, so its messages are on this machine alone" % project.name)
    elif not refuse and not op and not _bound(project, session, m.get("home", 0)):
        refuse.append("the hub does not say yet that it knows the session as this machine's: try again in a minute")
    refuse += _unfinished(session)
    try:
        _tasks(session, thread, m)
    except Refused as e:
        refuse.append(str(e))
    if thread is not None and project is not None:
        owners = None
        with contextlib.suppress(Exception):
            owners = S.audience_module().machine_owners()
        ident = S.sibling_module("sminos_rl10").cutover() or {}
        facts = {"session": session, "thread": thread["thread"], "org": ident.get("org"), "home": m.get("home", 0),
                 "machine": {"name": S.host_name(), "ref": ident.get("ref")}, "to": to, "op": op,
                 "project": {"id": project.id, "name": project.name}, "owners": owners,
                 "includes_ours": (_in_org("ref", to["ref"]) or {}).get("owner_eligible"),
                 "channels": [{"id": c, "name": getattr(S.known_project(c), "name", c)}
                              for c in threads.held_set(thread)], "running": peer is not None}
    else:
        facts = {}
    return {"refuse": refuse, "warn": warn, "facts": facts}


def _in_org(key, value):
    """The org directory's row, as the endpoint keeps it here, of the machine with this `name` or `ref`; None for none.
    Its `owner_eligible`: whether everyone this machine belongs to is an owner of that one too."""
    try:
        rows = S.json_at(S.org_path()).get("machines")
    except (OSError, ValueError, AttributeError):
        return None
    return next((r for r in rows if isinstance(r, dict) and value and r.get(key) == value and not r.get("retired")),
                None) if isinstance(rows, list) else None


def _same_owners(facts, owners):
    """Whether this machine and the session's own belong to the same people; None where that cannot be told. By each
    end's directory, whether the other's owners include all of its own: both of them, and they are the same. Or by the
    owners each knows itself to have (`owners`, this one's)."""
    theirs, ref = facts.get("owners"), (facts.get("machine") or {}).get("ref")
    said = (facts.get("includes_ours"), (_in_org("ref", ref) or {}).get("owner_eligible"))
    if False in said or owners is not None and theirs is not None and sorted(owners) != sorted(theirs):
        return False
    return True if said == (True, True) or owners is not None and theirs is not None else None


def _bound(project, session, home):
    """Whether the hub holds the session as this machine's: of what it said here at this home, the last thing the hub
    has judged was taken. Its word is fetched, since it gives it only when it is asked."""
    said = [e for e in S._own_events(project, session) if e["kind"] in ("joined", "state")
            and S.threads_module().home_of(e) == home]

    def taken():
        return _judged(project, [e for e in said if _judged(project, [e]) != "waiting"][-1:]) == "taken"
    until = time.monotonic() + HAVE_WAIT
    asked = None
    while not taken():
        now = time.monotonic()
        if now >= until or not said:
            return False
        if asked is None or now - asked > HAVE_WAIT / 3:
            _ask_have(project)
            asked = now
        time.sleep(0.1)
        S.forget_caches()
    return True


def _ask_have(project):
    """This machine's uplink asked to have the hub say what it holds of the project (Link.confirm_moves)."""
    d = os.path.join(marker.folder(), HAVE_ASKED)
    with contextlib.suppress(OSError):
        os.makedirs(d, mode=0o700, exist_ok=True)
        with open(os.path.join(d, project.id), "w"):
            pass
        S.nudge_daemon(project.id)


def have_asked():
    """The projects a check waits to have the hub's word of, each given once."""
    d = os.path.join(marker.folder(), HAVE_ASKED)
    out = []
    for pid in _listed(d):
        with contextlib.suppress(OSError):
            os.unlink(os.path.join(d, pid))
            out.append(pid)
    return out


def _not_plain(session, rec):
    """[why] of who runs, owns or may reach the session by its record, which no move takes along."""
    out, audience, vis = [], S.audience_module(), S.sibling_module("sminos_visibility")
    if S.records_module().lane_of(rec) == "B" or S.release_module().holding(session) is not None:
        out.append("MAWS runs it (lane B): only a session that runs by itself can move")
    access, shares, _ = audience.policy_of(rec)
    if access != audience.DEFAULT_ACCESS or shares:
        out.append("who may reach it was changed from the default, and that does not move yet")
    if rec.get("owners") not in (None, [S.records_module().MACHINE]):
        out.append("it has owners of its own beside this machine's, and those do not move yet")
    try:
        S.json_at(vis.transitions_path())
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        out.append("whether a change of who may reach it is finished cannot be read: %s" % e)
    t = vis.transitions().get(session)
    if t and not t.get("done"):
        out.append("a change of who may reach it is not finished")
    return out


def _unfinished(session):
    """[why] of what this machine still owes an answer for the session, which cannot be given from another one."""
    out = []
    rpc = S.sibling_module("sminos_rpc")
    try:
        ledger = rpc.read_ledger(os.path.join(S.root(), "daemon", rpc.LEDGER_FILE))
    except (OSError, ValueError) as e:
        ledger = {}
        out.append("the commands devices sent this machine cannot be read: %s" % e)
    if any(e.get("session") == session and "outcome" not in e and "tombstone" not in e for e in ledger.values()):
        out.append("a command a device sent it is not answered yet")
    agents = S.sibling_module("sminos_agent_threads")
    for name in _listed(os.path.join(S.root(), agents.STORE)):
        rid, _, ext = name.partition(".")
        r = agents.read(rid) if ext == "json" and agents.REQUEST_RE.fullmatch(rid) else None
        if r and r.get("session") == session and (r.get("outcome") is None or r.get("answer") not in (None, "call")
                                                  and r.get("told") is None):
            out.append("a thread it asked for is still being started")
            break
    words = S.words_module()
    try:
        if any(sid == session for _, sid in words.seen().firsts):
            out.append("a reply of its person's has not reached it yet")
    except words.Unreadable:
        out.append("the replies waiting for it cannot be read")
    return out


def check_there(facts):
    """At the destination: what keeps the session of `facts` (check's) from living here. The same answer. Asked before
    anything is copied, and with the facts of the cut again."""
    refuse, warn = [], []
    S.forget_caches()
    session, me = str(facts.get("session") or ""), S.host_name()
    ident = S.sibling_module("sminos_rl10").cutover() or {}
    try:
        m = marked(session)
    except Refused as e:
        return {"refuse": [str(e)], "warn": []}
    if m and m["state"] != "away":
        refuse.append("%s has a move of it under way, or takes it for its own" % me)
    refuse += ["%s cannot take a session: %s" % (me, why) for why in _capable(lasting=bool(facts.get("op")))]
    if ident.get("org") != facts.get("org"):
        refuse.append("%s is in another organisation" % me)
    ref = (facts.get("to") or {}).get("ref")
    if ref and ident.get("ref") != ref:
        refuse.append("%s is not the machine that was asked for (its enrollment changed)" % me)
    if S.sibling_module("sminos_policy").read_only():
        refuse.append("%s takes nothing from other machines (its policy is read-only)" % me)
    project = facts.get("project") or {}
    p = S.known_project(str(project.get("id") or ""))
    if p is None or not p.hub:
        refuse.append("the project %s is not known on %s" % (project.get("name"), me))
    for c in facts.get("channels") or ():
        if S.known_project(str(c.get("id") or "")) is None:
            refuse.append("the channel %s is not known on %s" % (c.get("name"), me))
    if facts.get("channels") and not S.audience_module().advertised("channels"):
        refuse.append("%s's MAWS does not serve channels, and the session is in one" % me)
    owners = None
    with contextlib.suppress(Exception):
        owners = S.audience_module().machine_owners()
    same, there = _same_owners(facts, owners), (facts.get("machine") or {}).get("name")
    if same is not True:
        refuse.append(("%s belongs to other people than %s" if same is False else
                       "whether %s belongs to the same people as %s cannot be told, by the org's directory or their "
                       "sessions") % (me, there))
    try:
        if _runs(session) is not None:
            refuse.append("a process of the session runs on %s" % me)
    except Refused as e:
        refuse.append("on %s, %s" % (me, e))
    return {"refuse": refuse, "warn": warn}


# ------------------------------------------------------------------ at the source, before the commit


def hold(session, op, to):
    """The session held back: from the return of this call nothing is handed to its process, and nothing wakes,
    sweeps, ends or restarts it here. Its process works on. `to`: {"machine", "ref"} of the destination."""
    with _step(session, op) as m:
        if _of(m, op, "moving"):
            return _answer(m)
        if m and m["state"] != "here":
            raise Refused(marker.silent(session) or "another move of the session is under way")
        threads = S.threads_module()
        thread = threads.thread_of(session, ended=False, fresh=True)
        project = S.last_project(session)
        peer = S.session_running(session)
        kept = {k: m[k] for k in KEPT if k in m}
        alias = (_joined_args(project, session) or {}).get("alias") if project else None
        m = _mark(session, {
            "op": op, "state": "moving", "home": m.get("home", 0),
            "machine": {"name": str(to.get("machine") or ""), "ref": str(to.get("ref") or "")},
            "thread": thread["thread"] if thread else "", "project": project.id if project else "",
            "address": "%s/%s" % (project.name, alias) if alias else "",
            "started": S.sibling_module("sminos_arrival").took_up(peer) if peer else None, **kept,
            **({"before": {k: v for k, v in m.items() if k != "before"}} if m else {})})
        try:
            _barrier(session, thread)
            _readable(session, thread)
            if thread and thread.get("pending") and not S.finish_thread(thread["thread"], lock_until=time.time() + 5):
                raise Refused("a change of its thread's record is not finished")
        except (S.LockBusy, Refused) as e:
            _unmark(session, m.get("before"))
            raise e if isinstance(e, Refused) else Refused("a message is being handed to it, and that did not end")
        _tell(m)
        return _answer(m)


def _barrier(session, thread):
    """Each deliverer in flight waited for: it looked at the marker under the delivery lock, or looks at it now."""
    for log in _logs(session, thread):
        with log.lock():
            pass


def _readable(session, thread):
    """Refused where something the comparisons rest on does not read: found now, while its process still works, since
    an undone move needs it as well before the session starts again."""
    try:
        for log in _logs(session, thread):
            landing.handed_over(log.p, log.key, session)
        with contextlib.suppress(FileNotFoundError), open(os.path.join(S.root(), "bridge", session + ".json"), "rb"):
            pass
    except OSError as e:
        raise Refused("what was handed to it cannot be read: %s" % e)


def release(session, op):
    """The session let go of here: it is as any other again, and what is owed to it is delivered. With the marker
    alone this works; a cut one is retaken first."""
    with _step(session, op) as m:
        if not m or not _of(m, op, "moving"):
            return {"state": m.get("state", "")}
        if m.get("cut") and not m.get("back"):
            try:
                m = _retaken(session, op, m, None)
            except Refused as e:
                S.daemon_log("move: %s goes on here with its delivery records as they were: %s" % (session[:8], e))
        with contextlib.suppress(OSError):   # no folder where the move is forgotten: nobody asks again then
            with open(os.path.join(folder(op), RELEASED), "w"):
                pass
        _unmark(session, m.get("before"))
        _tell(m)
        return {"state": "released"}


def export(session, op, transcripts=None):
    """After the stop: what the session was handed compared with what its conversations hold, and everything sminos
    keeps of it written to the bundle. Nothing of its records changes here. The answer: {"dir", "bytes", "owed":
    [{"writer", "seq", "project", "agent"?}], "tasks": [id of a blocking one], "open_tasks": [{"id", "title", "on": the
    machine whose board it is on}], "counts"}."""
    with _step(session, op) as m:
        if not _of(m, op, "moving"):
            raise Refused("the session is not held for this move")
        b = bundle(op)
        if b and m.get("cut") and not m.get("back"):
            return b["answer"]
        if _runs(session):
            raise Refused("its process still runs")
        thread = S.threads_module().thread_of(session, ended=False, fresh=True)
        if thread and thread.get("pending"):
            raise Refused("a change of its thread's record is not finished")
        if not m.get("cut"):
            m = _mark(session, {**m, "cut": S.now(ms=True)})
        _barrier(session, thread)
        with S.threads_module().claims_held(time.time() + LOCK_WAIT):
            pass   # a writer of its records looked at the marker under this lock, or looks at it now
        with S.sibling_module("sminos_visibility").still(time.time() + LOCK_WAIT):
            try:   # what was written until then was not in the last check
                rec = S.records_module().read_strictly(session)
            except S.PositionsUnread as e:
                raise Refused(str(e))
            why = _not_plain(session, rec) if rec is not None else ["sminos has no record of it on this machine"]
            if why:
                raise Refused("; ".join(why))
        b = _bundled(session, op, m, thread, _transcripts(session, op, transcripts))
        S.nudge_daemon()
        return b["answer"]


def _bundled(session, op, m, thread, transcripts):
    d = bundle_dir(op)
    shutil.rmtree(d, ignore_errors=True)
    files = os.path.join(d, "files")
    os.makedirs(files, mode=0o700)
    logs, owed, again = {}, [], {}
    for log, record, mine in _compared(session, thread, m, transcripts):
        frontier = {}
        for e in mine:
            frontier[e["writer"]] = max(frontier.get(e["writer"], 0), e["seq"])
            agent = log.agent(e)
            owed.append({"project": log.p.id, "writer": e["writer"], "seq": e["seq"], "name": landing.key_of(e),
                         **({"agent": agent} if agent else {})})
        for w, n in _unmet(log, m.get("before") or {}).items():
            frontier[w] = max(frontier.get(w, 0), n)   # this machine never came to hold it: the next one waits too
        again.update(_again(log, record, mine))
        logs[log.p.id] = {"name": log.p.name, "channel": bool(log.thread), "record": landing.dumps(record),
                          "frontier": frontier}
    taken = _present(_records(session, m.get("thread")))
    sheet = S.sibling_module("sminos_sheet")
    try:
        storage = sheet.storage_of(session)
        with sheet._log_lock(storage), sheet.Lock(storage):   # a projection of it that has begun is waited for
            for r in taken:
                _place(os.path.join(S.root(), r), os.path.join(files, r))
    except sheet.Busy:
        raise Refused("its question sheet is being written by another process")
    _unhand(os.path.join(files, "bridge", session + ".json"), again)
    project = S.known_project(m["project"]) if m.get("project") else None
    joined = _joined_args(project, session) if project else None
    if joined is not None:
        # What it sent its human since its last turn's end (it is stopped in the middle of one) is sent from here, and
        # the position goes past it: by what was sent already only this machine can tell a second copy.
        try:
            S.export_host(project, session, transcripts["main"], joined["alias"])
        except (OSError, S.LockBusy, S.LogWriteFailed) as e:
            S.daemon_log("move: what %s sent its human last was not looked for: %s" % (session[:8], e))
    b = {"v": 1, "op": op, "session": session, "thread": m.get("thread") or "", "project": m.get("project") or "",
         "project_name": project.name if project else "", "home": _next(session, m, project), "cut": m["cut"],
         "machine": {"name": S.host_name(), "ref": str((S.sibling_module("sminos_rl10").cutover() or {}).get("ref")
                                                       or "")},
         "instances": sorted({*m.get("instances", []), S.instance_id()}),
         "joined": joined,
         "after": max((e["ts"] for e in S._own_events(project, session)), default="") if project else "",
         "tasks": _tasks(session, thread, m), "files": taken, "logs": logs, "export": S.position_furthest(session)}
    b["answer"] = {"dir": d, "bytes": _size(files), "owed": owed,
                   "tasks": [t["id"] for t in b["tasks"] if t.get("blocking", True)],
                   "open_tasks": [{k: t.get(k, "") for k in ("id", "title", "on")} for t in b["tasks"]],
                   "counts": {"files": len(taken), "logs": len(logs), "owed": len(owed)}}
    S.write_json(os.path.join(d, "bundle.json"), b, durable=True)
    return b


def _again(log, record, owed):
    """{the bridge's mark: the first seq owed again under it} (bridge.tsx, `delivered`: the last one of each writer it
    took from sminos, by which it drops a second copy)."""
    out, scope = {}, "%s#%s" % (log.p.id, log.key) if log.thread else log.p.id   # as sminos_control.deliver names it
    for e in owed:
        at = S.position(e) if isinstance(e, S.CarriedEvent) or e["seq"] > S._delivery(record, e["writer"])["settled"] \
            else S.carry_slot(log.session, e)
        mark = "%s/%s" % (scope, at)
        out[mark] = min(out.get(mark, e["seq"]), e["seq"])
    return out


def _unhand(path, again):
    """The bridge's kept state with nothing marked as taken that is owed again: the process it was given to is gone,
    and it would be dropped as a second copy."""
    try:
        with open(path, encoding="utf-8") as f:
            kept = json.load(f)
        marks = kept["delivered"]
        late = {k: n for k, n in again.items() if type(marks.get(k)) is int and marks[k] >= n}
    except (FileNotFoundError, ValueError, KeyError, TypeError, AttributeError):
        return   # as the bridge reads it: nothing is marked
    except OSError as e:
        raise Refused("what its bridge keeps cannot be read: %s" % e)
    if late:
        S.write_json(path, {**kept, "delivered": {**{k: n for k, n in marks.items() if k not in late},
                                                  **{k: n - 1 for k, n in late.items() if n > 1}}}, durable=True)


def _size(d):
    return sum(os.lstat(os.path.join(r, n)).st_size for r, _, names in os.walk(d) for n in names)


def _next(session, m, project):
    """The number of the home the session goes to: past its own here, and past any this machine has heard of."""
    seen = [S.threads_module().home_of(e) for e in (S.log_read(project) if project else ())
            if e.get("session") == session and e.get("kind") in S.MEMBERSHIP
            and S.writer_session(e["writer"]) == session]
    return 1 + max([m.get("home", 0)] + [h for h in seen if h])


def _joined_args(project, session):
    """What its `joined` at its new home says of it, but for what is that machine's: read off its own events here."""
    own = S.own_events_of(project, session, S.log_read(project))
    last = next((e for e in reversed(own) if e["kind"] == "joined"), None)
    if last is None:
        return None
    alias, source = S.own_alias(own, session)
    return {"alias": alias or str(last.get("alias") or session[:8]),
            "name_source": source or str(last.get("name_source") or "derived"),
            **{k: str(last.get(k) or "") for k in ("cwd", "worktree", "role", "seat", "session_kind")}}


def _tasks(session, thread, m):
    """[{"id", "title", "blocking", "on", "at"}]: the open tasks it asked for, on this machine's board and on those of
    the machines it lived on before. For a blocking one its thread is kept."""
    try:
        mine = S.sibling_module("sminos_tasks").asked_by(session, thread["thread"] if thread else "")
    except OSError as e:
        raise Refused(str(e))
    return _open_elsewhere(session, m, time.time()) + [{**t, "on": S.host_name(), "at": S.now(ms=True)} for t in mine]


def retake(session, op):
    """An undone move, before the session is started here again: its records are its own once more, its delivery
    positions as the conversations have them. The marker stays until `release`."""
    with _step(session, op) as m:
        if not _of(m, op, "moving"):
            if os.path.exists(os.path.join(folder(op), RELEASED)):
                return {"back": True}   # all of it was done, and the caller ended before it noted that
            raise Refused("the session is not held for this move")
        if not m.get("back"):
            m = _retaken(session, op, m, None)
        return {"back": True}


def _retaken(session, op, m, transcripts):
    thread = S.threads_module().thread_of(session, ended=False, fresh=True)
    if not m.get("cut"):
        m = _mark(session, {**m, "cut": S.now(ms=True)})
        _barrier(session, thread)
    carried, again, owed = False, {}, []
    for log, record, mine in _compared(session, thread, m, _transcripts(session, op, transcripts)):
        again.update(_again(log, record, mine))
        owed += [{"name": landing.key_of(e), "agent": log.agent(e)} for e in mine]
        with log.lock():
            S._delivered_write(log.p, log.key, record, durable=True)
        carried = carried or bool(S.carried_entries(record))
    if carried:
        _carry(session)
    _unhand(os.path.join(S.root(), "bridge", session + ".json"), again)
    _forget_arrivals(session)
    os.makedirs(folder(op), mode=0o700, exist_ok=True)
    S.write_json(os.path.join(folder(op), AGAIN), owed, durable=True)
    return _mark(session, {**m, "back": True})


def owed_again(session, op):
    """[{"name": how a push names it (sminos_landing.key_of), "agent": the subagent's id or ""}] of what will be handed
    to the session again after this move: at its new home once `install` is done, at the old one once `retake` is.
    Refused where that is not known."""
    try:
        with open(os.path.join(folder(op), AGAIN), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        raise Refused("what is owed to it again cannot be read: %s" % e)
    b = bundle(op)
    if not b or b.get("session") != session or marked(session).get("state") == "moving":
        raise Refused("what is owed to the session again is not known yet")
    return [{"name": x["name"], "agent": x.get("agent", "")} for x in b["answer"]["owed"]]


def _forget_arrivals(session):
    """What the arrival ledger watched was of the process that is gone, and the comparison has settled it."""
    arrival = S.sibling_module("sminos_arrival")
    arrival.untell(session, arrival.load(session)["told"])   # before the ledger that names its task is gone
    with contextlib.suppress(FileNotFoundError):
        os.unlink(os.path.join(arrival.home(), session + ".json"))


# ------------------------------------------------------------------ positions of its own that are carried


def _carry(session):
    d = os.path.join(marker.folder(), CARRY)
    os.makedirs(d, mode=0o700, exist_ok=True)
    with open(os.path.join(d, session), "w"):
        pass


def carrying():
    """The sessions a move left carried positions of their own: what delivery_addressees asks of beside the arrival
    ledger's. Forgotten once none is open (carried_out). One listing that fails, where nothing moved."""
    try:
        return [n for n in os.listdir(os.path.join(marker.folder(), CARRY)) if S.UUID_RE.fullmatch(n)]
    except OSError:
        return []


def carried_out(session):
    """None is open in the log just looked at: forgotten, once it is as old as anything that is owed again."""
    path = os.path.join(marker.folder(), CARRY, session)
    with contextlib.suppress(OSError):
        if time.time() - os.stat(path).st_mtime > landing.KEPT:
            os.unlink(path)


# ------------------------------------------------------------------ at the destination


def install(session, op):
    """The bundle's records in their places here, before the session exists on this machine; what an earlier stay
    left is put by. From now on its marker says `gated`: here it is no member, and nothing speaks for it."""
    with _step(session, op) as m:
        if _of(m, op, "here") or _of(m, op, "gated") and m.get("placed"):
            return _answer(m)
        b = bundle(op)
        if not b or b.get("session") != session:
            raise Refused("what sminos keeps of the session did not arrive whole")
        if m and not _of(m, op, "gated") and m["state"] != "away":
            raise Refused(marker.silent(session) or "the session lives on this machine already")
        if not _of(m, op, "gated") and _runs(session):
            raise Refused("a process of the session runs on this machine")
        for pid, log in b["logs"].items():
            if S.known_project(pid) is None and (log["channel"] or pid == b["project"]):
                raise Refused("%s %s is not known on this machine" % ("channel" if log["channel"] else "project",
                                                                     log["name"]))
        if not _of(m, op, "gated"):
            before = {k: v for k, v in m.items() if k != "before"}
            m = _mark(session, {
                "op": op, "state": "gated", "home": b["home"] - 1, "machine": b["machine"], "thread": b["thread"],
                "project": b["project"], "instances": b["instances"], "tasks": b["tasks"], "cut": b["cut"],
                "after": b["after"], **{k: m[k] for k in ("awaits", "cuts", "late") if m.get(k)},
                **({"left": _leavings(m)} if _leavings(m) else {}),
                "frontier": {pid: x["frontier"] for pid, x in b["logs"].items() if x["frontier"]},
                **({"before": before} if before else {})})
        put_by = os.path.join(folder(op), "replaced")
        if not os.path.exists(os.path.join(put_by, ".whole")):
            stale = _records(session, b["thread"]) + _here_only(session, b["thread"]) + b["files"]
            _aside(dict.fromkeys(stale), op, "replaced")
            os.makedirs(put_by, mode=0o700, exist_ok=True)
            with open(os.path.join(put_by, ".whole"), "w"):
                pass
        for r in b["files"]:
            dst = os.path.join(S.root(), r)
            _place(os.path.join(bundle_dir(op), "files", r), dst)
            if r == "session-records/%s.json" % session:
                with open(dst, encoding="utf-8") as f:
                    rec = json.load(f)
                S.write_json(dst, S.records_module().spawner_moved(rec, str(b["machine"].get("name") or "")),
                             durable=True)
            if r in ("%s.json" % b["thread"], "threads/%s.json" % b["thread"]):
                _rebind(dst)
        carried = False
        for pid, x in b["logs"].items():
            p = S.known_project(pid)
            if p is None:
                continue   # another project it once was in, not known here: nothing of it can be owed here
            key = b["thread"] if x["channel"] else session
            S.write_json(S.project_path(p, "delivered", S.reader_key(key) + ".json"), x["record"], durable=True)
            carried = carried or bool(S.carried_entries(S.delivered_entries(x["record"])))
        if carried:
            _carry(session)
        p = S.known_project(b["project"])
        if p is not None and b.get("export"):
            S.write_json(S._position_path(p, session), b["export"], durable=True)
        return _answer(_mark(session, {**m, "placed": True}))


def _rebind(path):
    """A thread's record made this machine's: its host and boot, and none of the marks a process of A's left."""
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    for k in ("stopped", "swept", "waking", "short"):
        rec.pop(k, None)
    if "host" in rec:
        rec.update(host=S.host_name(), boot_id=S.boot_id())
    S.write_json(path, rec, durable=True)


def uninstall(session, op):
    """The move is off, told to B: what `install` put here is taken away, and what it had put by is in its place."""
    with _step(session, op) as m:
        if _of(m, op, "here"):
            raise Refused("the session lives on this machine already")
        if not _of(m, op, "gated"):
            return {"state": m.get("state", "")}
        if not m.get("restoring"):   # once, and before anything an earlier stay left is back in its place
            if os.path.exists(os.path.join(folder(op), "replaced", ".whole")) or m.get("placed"):
                for r in _present(_records(session, m.get("thread")) + _here_only(session, m.get("thread"))):
                    _remove(os.path.join(S.root(), r))
            m = _mark(session, {**m, "restoring": True})
        with contextlib.suppress(FileNotFoundError):
            os.unlink(os.path.join(folder(op), "replaced", ".whole"))
        _back(op, "replaced")
        with contextlib.suppress(OSError):
            os.unlink(os.path.join(marker.folder(), CARRY, session))
        _unmark(session, m.get("before"))
        _tell(m)
        return {"state": "uninstalled"}


def arrived(session, op, mail=True):
    """The commit is heard: this is the session's home. It joins its project from here. With `mail` False what is
    written to it waits still (its agents are being revived); called again without, it is delivered. The answer's
    `behind` names the logs whose mail waits for what the source held at the cut (behind())."""
    with _step(session, op) as m:
        if not (_of(m, op, "gated") and m.get("placed") or _of(m, op, "here")):
            raise Refused("the session is not installed here for this move")
        if m["state"] == "gated":
            home = m["home"] + 1
            m = {k: v for k, v in m.items() if k not in ("before", "placed", "cut")}
            was = {}   # where each of its own streams stood before it wrote anything at this home (held_from)
            known = S.known_project(m["project"]) if m.get("project") else None
            for e in S._own_events(known, session) if known else ():
                was[e["writer"]] = max(was.get(e["writer"], 0), e["seq"])
            m = _mark(session, {**m, "state": "here", "home": home, "awaits": [*m.get("awaits", ()), home],
                                "cuts": {**m.get("cuts", {}), str(home): was},
                                "since": time.time(), "mail": bool(mail), "owes": ["children"]})
        elif mail and m.get("mail") is False:
            m = _mark(session, {**m, "mail": True})
        project = S.known_project(m["project"]) if m.get("project") else None
        joined = _joins(project, session, m, bundle(op).get("joined")) if project else []
        for r in ("session-records/%s.json" % session, "threads/%s.json" % m.get("thread"),
                  "%s.json" % m.get("thread")):
            _touch(os.path.join(S.root(), r))
        m = _give(session, m)
        _tell(m)
        late = [p.name for p in map(S.known_project, m.get("frontier") or ()) if p is not None and behind(p, session)]
        return {"state": "here", "home": m["home"], "joined": bool(joined), "behind": late}


def _children(session):
    """What it started and what lives here still publishes the machine it lives on now."""
    S.records_module().spawner_went(session)


def _asked(session):
    """What the task board here kept for its next start goes to it by the log: that start reads another board."""
    S.sibling_module("sminos_tasks").asker_moved(session, marker.read(session).get("thread"))


OWES = {"children": (_children, "what it started here says still that it lives where it did"),
        "board": (_asked, "what the task board kept for its next start could not be sent on")}


def _give(session, m):
    """What the marker says is owed since the session came or went (`owes`: OWES' names) done; what fails stays owed,
    said once, and is tried again by the daemon (owing)."""
    left = []
    for name in m.get("owes") or ():
        try:
            OWES[name][0](session)
        except Exception as e:  # noqa: BLE001 — no part of the move, whoever's it is
            left.append(name)
            if name not in m.get("said", ()):
                S.daemon_log("move: of %s, %s (tried again): %s" % (session[:8], OWES[name][1],
                                                                   getattr(e, "message", None) or e))
    return _mark(session, {**{k: v for k, v in m.items() if k not in ("owes", "said")},
                           **({"owes": left, "said": left} if left else {})})


def owing():
    """The daemon's look at what moves still owe here (_give). One read of each marker where nothing is."""
    for sid in marker.any_here():
        try:
            m = marker.read(sid)
            if m.get("owes"):
                with _step(sid, m["op"], 0.0) as m:
                    if m.get("owes") and m["state"] in ("away", "here"):
                        _give(sid, m)
        except (Refused, OSError):
            pass   # at the next look


def went_on(project, session, joined):
    """The reconciliation's look at a session that left this machine: where its log says it moved on since from the
    machine it went to, that is where it lives, and what it started here says so."""
    try:
        m = marker.read(session)
    except marker.Unreadable:
        return
    home, there = S.threads_module().home_of(joined), str(joined.get("machine") or "")
    if m.get("state") != "away" or m.get("project") != project.id or home <= m["home"] or not there \
            or S.is_self(there) or not m.get("taken") and _verdict(m, session) != "taken":
        return
    try:
        with _step(session, m["op"]) as m:
            if m.get("state") != "away" or home <= m["home"]:
                return
            if there != _where(m):
                m = {**m, "machine": {"name": there, "ref": ""}}
            _give(session, _mark(session, {**m, "home": home, "taken": True, "owes": _more(m, "children")}))
    except Refused as e:
        S.daemon_log("move: that %s lives on %s now is not noted yet: %s" % (session[:8], there, e))


def _more(m, name):
    return [*(n for n in m.get("owes") or () if n != name), name]


def _touch(path):
    """Said of a record that whoever keeps it by its file reads it, and the marker, afresh. What it holds is another
    writer's by now, and not written."""
    with contextlib.suppress(OSError):
        os.utime(path)
        S.poked(path)


def _joins(project, session, m, args):
    """Its `joined` at this home, once: [] when its own file holds one of this home already."""
    threads = S.threads_module()
    if args is None:
        args = _joined_args(project, session)
    if args is None:
        return []
    fields = S.joined_fields(args["alias"], args["name_source"], args["cwd"], args["worktree"], args["role"],
                             args["seat"], "", args["session_kind"], session=session)
    return S.lifecycle(project, session, "joined", required=False,
                       guard=lambda evs: not any(e["kind"] == "joined" and threads.home_of(e) >= m["home"]
                                                 for e in evs),
                       **fields, home=m["home"])


def rejoin(project, session, joined):
    """The reconciliation's look at a session that moved here: its own `joined` written where the log holds none of
    this home (`arrived` was cut short, or its append failed)."""
    try:
        m = marker.read(session)
    except marker.Unreadable:
        return []
    threads = S.threads_module()
    home = threads.home_of(joined)
    if m.get("state") != "here" or m.get("project") != project.id or home > m["home"]:
        return []
    if home == m["home"] and not isinstance(joined, threads.Moved):
        # A sminos from before moves goes by the time alone: said again once this machine's clock has passed the last
        # thing the session said at the machine it left (the check lets them be a minute apart).
        after = str(m.get("after") or "")
        last = _last_word(_lifecycle(project, session), home)
        if joined["ts"] > after or last is not None and "home" in last and last["ts"] > after:
            return []
        if S.now(ms=True) <= after:
            S.due_at((S._ts_epoch(after) or 0) + 1.0, "%s's joined, said again by this machine's clock" % session[:8])
            return []
        return _state_again(project, session, m) or []
    try:
        return _joins(project, session, m, bundle(m["op"]).get("joined"))
    except Refused as e:
        S.deferred("%s's joined here waits: %s" % (session[:8], e))
        return []


# ------------------------------------------------------------------ at the destination, until the logs have caught up


def _unmet(log, m):
    """{writer: seq} this machine never came to hold of what the session's last home had for it, by its marker `m`,
    whether its mail waits for that still or goes on without. By the log as it was read for the comparison: what came
    since is in neither."""
    want = (m.get("frontier") or {}).get(log.p.id) or {}
    held = {(e["writer"], e["seq"]) for e in log.events if e["writer"] in want}
    return {w: n for w, n in want.items() if (w, n) not in held}


_CAUGHT = {}   # (session, op, project) → when (monotonic) its log was found to hold what the source's held at the cut
CAUGHT_LATELY = 600.0  # s after that in which a log read before may still be in some deliverer's hand


def behind(project, session):
    """Whether the session's mail from this log waits: it moved here, and the log lacks an event the source held for
    it at the cut (D6: a later message must not pass it). FRONTIER_WAIT long, then it goes on without. Asked before
    the log is read that is delivered from (caught_lately): one read earlier may lack what this found."""
    try:
        m = marker.read(session)
    except marker.Unreadable:
        return True
    want = (m.get("frontier") or {}).get(project.id) if m.get("state") == "here" else None
    if not want or _CAUGHT.get((session, m["op"], project.id)):
        return False
    short = [w for w, n in want.items() if _last(project, w) < n]
    if short and time.time() - float(m.get("since") or 0) < FRONTIER_WAIT:
        S.due_at(float(m["since"]) + FRONTIER_WAIT, "what the source held for %s" % session[:8])
        return True
    _CAUGHT[session, m["op"], project.id] = time.monotonic()
    if short:
        S.daemon_log("move: the log of %s here never came to hold all that was written to %s before its move (%s): "
                     "its later messages are delivered without" % (project.name, session[:8], ", ".join(short)))
    return False


def caught_lately(project, session):
    """Whether a log of the project read before now may lack what `behind` just found there."""
    try:
        at = _CAUGHT.get((session, marker.read(session).get("op"), project.id)) if _CAUGHT else None
    except marker.Unreadable:
        return False
    return at is not None and time.monotonic() - at < CAUGHT_LATELY


def _last(project, writer):
    events = S._log_file_events(S.writer_path(project, writer))
    return max((e["seq"] for e in events), default=0)


def awaiting():
    """[(session, marker)] of those whose own events wait for the `moved` that made this machine their home."""
    out = []
    for sid in marker.any_here():
        with contextlib.suppress(OSError):
            m = marker.read(sid)
            if m.get("awaits") and m.get("project"):
                out.append((sid, m))
    return out


def heard(project, session, homes):
    """Whether this machine's log of the project holds the `moved` of one of these homes: another machine's word that
    it gave the session to this one."""
    events = S._store_whole(project, "log", shared=True)[1]
    got = S.log_memo(events, "moved", _moved_homes).get(session, {})
    return any(S.is_self(got.get(h, "")) for h in homes)


def _moved_homes(events):
    """{session: {the number of a home it went to: that machine}}."""
    out = {}
    for e in events:
        sid = e.get("session")
        if e["kind"] == "moved" and isinstance(sid, str) and S.writer_session(e["writer"]) == sid:
            to = e.get("to") if isinstance(e.get("to"), dict) else {}
            out.setdefault(sid, {})[S.threads_module().home_of(e)] = str(to.get("machine") or "")
    return out


def held_from(project, session):
    """{writer: the last seq that may go up} of the session's own streams, a stream it does not name at 0; None where
    all of it may: the hub knows the session as another machine's until that machine's `moved` is taken, and refuses
    its state (D7). What the session wrote at earlier homes here, its own `moved` among it, goes."""
    try:
        m = marker.read(session)
    except marker.Unreadable:
        return {}
    if not m.get("awaits") or m.get("project") != project.id:
        return None
    first = min((h for h in m["awaits"] if h not in m.get("late", ())), default=None)
    return None if first is None else m.get("cuts", {}).get(str(first), {})


def moved_seen(session, op=None, wait=LOCK_WAIT):
    """Whether this machine's log holds the `moved` that made it the session's home: another machine's own word, so it
    is A's commit too where B heard no other (`gated`). The wait for it ends there; what went up before it (`let_up`)
    and was refused is stated again."""
    with _step(session, op or marked(session).get("op") or "", wait) as m:
        project = S.known_project(m["project"]) if m.get("project") else None
        if project is None or op and m.get("op") != op or m["state"] == "moving" and not m.get("awaits"):
            return {"seen": False}
        if m["state"] == "gated":
            return {"seen": heard(project, session, [m["home"] + 1])}
        came = [h for h in m.get("awaits", ()) if heard(project, session, [h])]
        if came:
            if m["state"] == "here" and any(h in m.get("late", ()) for h in came):
                try:   # before the marker forgets that they were refused: what fails here is done at the next look
                    _state_again(project, session, m, state=True)
                except (S.LogWriteFailed, S.LockBusy, OSError) as e:
                    raise Refused("what the hub refused of it is not said again yet: %s" % e)
            m = {**m, "awaits": [h for h in m["awaits"] if h not in came],
                 "cuts": {h: at for h, at in m.get("cuts", {}).items() if int(h) not in came},
                 "late": [h for h in m.get("late", ()) if h not in came]}
            m = _mark(session, {k: v for k, v in m.items() if v or k not in ("awaits", "cuts", "late")})
            S.nudge_daemon(project.id)
        return {"seen": not m.get("awaits")}


def older_end(project, session, joined):
    """The reconciliation's look at a session that lives here since a move, and is `joined` by its log: a retirement
    that a sminos from before moves wrote here since (a command run in a session that started with that version) names
    no home, so every reader takes it for the word of the first one. It is said again, of this home."""
    threads = S.threads_module()
    try:
        m = marker.read(session)
    except marker.Unreadable:
        return []
    if m.get("state") != "here" or threads.home_of(joined) != m["home"]:
        return []

    e = _last_word(_lifecycle(project, session), m["home"])
    return _retired_again(project, session, m, e, required=False) \
        if e is not None and e["kind"] == "retired" and "home" not in e else []


def _last_word(own, home):
    """What the session's own events (`own`) say of its membership at this home last: its `joined` or `retired`
    there, a retirement a sminos from before moves wrote after that `joined`, with no number, among them (every
    reader takes that one for the first home's); None for nothing of this home, or where it has gone on from it."""
    threads = S.threads_module()
    own = [e for e in own if e["kind"] in S.MEMBERSHIP]
    there = [e for e in own if e["kind"] == "joined" and threads.home_of(e) == home]
    if there and own[-1]["kind"] == "retired" and "home" not in own[-1] and not threads.passed_by(own[-1], there[-1]):
        return own[-1]
    e = threads.in_effect(own)
    return e if e is not None and e["kind"] in ("joined", "retired") and threads.home_of(e) == home else None


def _said_still(home, e):
    """A guard under the writer's lock: `e` is the last word of this home still (_last_word)."""
    def guard(evs):
        last = _last_word(evs, home)
        return last is not None and (last["writer"], last["seq"]) == (e["writer"], e["seq"])
    return guard


def _retired_again(project, session, m, e, required):
    return S.lifecycle(project, session, "retired", required=required, thread=e.get("thread"),
                       guard=_said_still(m["home"], e),
                       **{k: e[k] for k in ("by", "reason", "to", "project", "pid") if k in e})


def _state_again(project, session, m, state=False):
    """The session's last word of this home said again as it is: `joined`, with `state` its state after it (its
    channels follow by the reconciliation: sminos._keep_sets), or its retirement, which nothing here takes back.
    With `state` a read or a write that fails raises; without, the next look does it."""
    unread = []
    own = S._own_events(project, session, unread=unread)
    if unread and state:
        raise OSError("its own events cannot be read: %s" % ", ".join(os.path.basename(p) for p in unread))
    e = None if unread else _last_word(own, m["home"])
    if e is None:
        return []
    if e["kind"] == "retired":
        return _retired_again(project, session, m, e, required=state)
    fields = S.joined_again(own, session)
    out = S.lifecycle(project, session, "joined", required=state, guard=_said_still(m["home"], e), **fields)
    said = next((x for x in reversed(own) if x["kind"] == "state"), None)
    if state and out and said is not None and S.threads_module().home_of(said) == m["home"]:
        S.lifecycle(project, session, "state", state=said.get("state"), machine=S.host_name())
    return out


def let_up(session, op):
    """The source could not have its `moved` taken: the session's events go up as they are, and are stated again once
    a `moved` of it is heard after all."""
    with _step(session, op) as m:
        if set(m.get("awaits", ())) - set(m.get("late", ())):
            m = _mark(session, {**m, "late": m["awaits"]})
            _tell(m)
        return {"up": True}


# ------------------------------------------------------------------ at the source, after the commit


def transfer(session, op):
    """`committed` is written: the session is the other machine's. Its `moved` is appended, the marker says `away`,
    and what sminos keeps of it here is put aside. Called again after `refused`, another `moved` is written."""
    with _step(session, op) as m:
        if _of(m, op, "moving") and not m.get("back"):
            b = bundle(op)
            home = b.get("home") or m["home"] + 1
            project = S.known_project(m["project"]) if m.get("project") else None
            if "member" not in m:   # kept before the `moved` is seen by anybody: the endpoint's frame stays this (untaken)
                m = _mark(session, {**m, "member": _member_frame(project, session)})
            at = _moves(project, session, m, home) if project else None
            m = _mark(session, {**{k: v for k, v in m.items() if k not in ("before", "cut", "started")},
                                "state": "away", "home": home, "moved": at,
                                "taken": project is None or not project.hub, "tasks": b.get("tasks") or [],
                                "owes": ["children", "board"]})
        elif not _of(m, op, "away"):
            raise Refused("the session is not held for this move")
        elif not m.get("taken") and _verdict(m, session) == "refused":
            m = _mark(session, {**m, "moved": _moves(S.known_project(m["project"]), session, m, m["home"])})
        _forget_arrivals(session)
        _aside(_records(session, m.get("thread")) + _here_only(session, m.get("thread")), op, "aside")
        m = _give(session, m)
        _tell(m)
        return _answer(m)


def _moves(project, session, m, home):
    """The `moved` of this home in the project's log: {writer, seq} of the last one there, else, or where the hub
    refused each of them, of one written now."""
    held = []

    def fresh(evs):
        held[:] = [e for e in evs if e["kind"] == "moved" and e.get("op") == m["op"]]
        return _judged(project, held) == "refused" if held else True

    out = S.lifecycle(project, session, "moved", guard=fresh, thread=m.get("thread") or None, home=home,
                      to={"machine": m["machine"]["name"], "ref": m["machine"].get("ref") or ""}, op=m["op"])
    e = (out or held)[-1]
    return {"writer": e["writer"], "seq": e["seq"]}


def _member_frame(project, session):
    """The session's member frame (sminos_uplink.member_frame) as it leaves: what the endpoint here is told of it
    until the hub has taken its move."""
    if project is None or not project.hub:
        return None
    row = S.member_row(project, session)
    if row is None:
        return None
    thread = S.threads_module().thread_of(session, ended=False, fresh=True)
    channels = S.channels_module().frame_channels(session, {session: thread}) if thread else ()
    return S.sibling_module("sminos_uplink").member_frame(
        project.id, row._replace(record=S.session_record(session)), None, True, channels)


def _judged(project, moves):
    """What the hub made of the `moved` events of one move, one written again after each refusal: `taken`, `refused`
    (every one of them), or `waiting`."""
    admitted = S.daemon_module()._admitted(project)
    if any(admitted(e) for e in moves):
        return "taken"
    withheld = S.sibling_module("sminos_hublog").withheld_of(project)
    return "refused" if moves and all(e["seq"] in withheld.get(e["writer"], ()) for e in moves) else "waiting"


def _verdict(x, session):
    """_judged for a leaving (_leavings), by what the project's log here holds of it."""
    project = S.known_project(x.get("project") or "")
    if x.get("taken") or project is None:
        return "taken"
    return _judged(project, _said(x, session))


def _said(x, session):
    """The `moved` events of a leaving the project's log holds, one for each time the hub refused it."""
    project = S.known_project(x.get("project") or "")
    return [e for e in _lifecycle(project, session) if e["kind"] == "moved" and e.get("op") == x["op"]] \
        if project else []


_LIFECYCLE = {}   # (project home, session) → (its writer files' stats, its membership events)


def _lifecycle(project, session):
    """The session's own membership events in the project's log here, its files read again only once one of them
    changed: every pass of the uplink and the reconciliation asks for those of each session that moved."""
    key = []
    for path in S._writer_paths(project, S.host_name(), session):
        with contextlib.suppress(OSError):
            st = os.stat(path)
            key.append((path, st.st_ino, st.st_size, st.st_mtime_ns))
    held = _LIFECYCLE.get((project.home, session))
    if held is None or held[0] != key:
        unread = []
        held = (key, [e for e in S._own_events(project, session, unread=unread) if e["kind"] in S.MEMBERSHIP])
        if not unread:
            _LIFECYCLE[project.home, session] = held
    return held[1]


def _leavings(m):
    """Each time the session left this machine and the hub is not known to have taken that: {"op", "home", "project",
    "member", "moved"?}. The present one, from just before its `moved` is written, and those before a return (`left`)."""
    out = list(m.get("left") or ())
    if m.get("state") == "away" and not m.get("taken") or m.get("state") == "moving" and "member" in m:
        out.append(_leaving(m))
    return out


def _leaving(m):
    return {k: m[k] for k in ("op", "home", "project", "member", "moved") if k in m}


def transferred(session, op):
    """What became of the `moved` at the hub: {"state": "taken" | "waiting" | "refused", "why"}. It never raises for
    a hub or an endpoint that is away: that is `waiting`."""
    with _step(session, op) as m:
        x = next((x for x in _leavings(m) if x["op"] == op), None)
        if x is None:
            if _of(m, op, "away"):
                return {"state": "taken", "why": ""}
            if _of(m, op, "moving") or not m:
                return {"state": "waiting", "why": "the session has not been handed over here"}
            x = {"op": op, "project": m.get("project")}   # it came back since, and this one was settled then
            return {"state": _verdict(x, session), "why": ""}
        state = _verdict(x, session) if x.get("moved") else "waiting"
        if state == "taken":
            _mark(session, {**m, "taken": True} if _of(m, op, "away") else
                  {**m, "left": [y for y in m["left"] if y["op"] != op]})
            _tell(m)
            return {"state": "taken", "why": ""}
        return {"state": state, "why": "the hub did not take the session's move" if state == "refused" else
                "the hub has not confirmed the session's move yet"}


def untaken():
    """[(session, leaving, whether it lives here again)] of the sessions that left this machine for another one the
    hub has not confirmed: they stay among this machine's members there until it has (X1). A leaving's `moved` is the
    last the log holds of it, one written again and not noted in the marker included."""
    out = []
    for sid in marker.any_here():
        with contextlib.suppress(OSError):
            m = marker.read(sid)
            for x in _leavings(m):
                if _verdict(x, sid) != "taken":
                    said = _said(x, sid)
                    out.append((sid, {**x, "moved": {k: said[-1][k] for k in ("writer", "seq")}} if said else x,
                                m["state"] == "here"))
    return out


# ------------------------------------------------------------------ who asks after it from this machine


def left_for(session):
    """The marker of a session that lives on another machine since it was moved from this one; None for any other."""
    try:
        m = marker.read(str(session or ""))
    except marker.Unreadable:
        return None
    return m if m.get("state") == "away" else None


def machine_of(session):
    """Where a session lives that was moved to this machine or from it: "" for here, the other machine's name; None
    for one no move of touched this machine, or whose marker does not read."""
    try:
        m = marker.read(str(session or ""))
    except marker.Unreadable:
        return None
    if not m or m["state"] == "moving" and not m["home"]:
        return None
    return _where(m) if m["state"] in ("away", "gated") else ""


PASSED = "passed_on"   # a log event's field: {"key", "at"} of the reply it carries to the machine its session moved to


def pass_on(project, r, word):
    """A person's reply taken here for a session that lives elsewhere, sent on to it by the log, under the endpoint's
    verdict on it here: their own words (`words`) as the person's message, which that machine's endpoint attests as it
    does any; else (`peer`) as a peer's. Once a reply: one the log holds is not sent again. `sent`, or why not. The
    caller (sminos.deliver_reply) holds the session's locks."""
    session, key = r["session"], r["key"]
    e = r["event"]
    if any(isinstance(x.get(PASSED), dict) and x[PASSED].get("key") == key
           and S.writer_base(x["writer"]) == S.writer_id() for x in S.log_read(project, kinds=("human", "say"))):
        return "sent"
    alias = str((e.get("to") or [{}])[0].get("alias") or "")   # to the session the press was signed for, no other
    kind, sender = ("human", "human") if word == "words" else ("say", S.REPLY_PEER_SENDER)
    au = S.audience_module()
    try:
        S.say_appends(project, "", kind, [{"session": session, "alias": alias}], e["text"], None, sender,
                      extra={PASSED: {"key": key, "at": r["press"]["at"]}})
    except (au.Unreachable, au.StreamUnknown, OSError) as err:
        return "held:it could not be passed on yet: %s" % (err or type(err).__name__)
    S.nudge_daemon()
    return "sent"


def member_there(project, session):
    """Whether a session that left this machine is a member still where it lives, by the project's log here: not once
    it was retired there, or its thread went on in another session. S.PositionsUnread where a file of the log that is
    there cannot be read: what it holds may be the answer."""
    unread, channels = [], S.channels_module()
    events = channels._events_of(channels._log_bytes(project, unread))
    if unread:
        raise S.PositionsUnread("where session %s lives cannot be told: %s cannot be read"
                                % (session[:8], ", ".join(os.path.basename(u) for u in unread)))
    e = S._memberships(events)[2].get(session)
    return e is not None and e["kind"] == "joined"


def now_at(session, thread=None):
    """The session the thread of one that left this machine fills now, where it lives: itself, or the one it went on
    in there, as its project's log here holds it; None for any that did not leave. With `thread`, also for one that
    went on in another session here, which then left with that thread."""
    m = left_for(session)
    if m is None and thread and S.threads_module().get(thread) is None:
        session = next((s for s in _left_of(thread) if left_for(s)), None)
        m = left_for(session)
    if m is None:
        return None
    project = S.known_project(m.get("project") or "")
    if project is None or not m.get("thread"):
        return session
    effect = S._memberships(S.log_read(project))[2]
    if session in effect and effect[session]["kind"] == "joined":
        return session
    on = [e for e in effect.values() if e["kind"] == "joined" and e.get("thread") == m["thread"]]
    return str(max(on, key=lambda e: str(e.get("ts") or ""))["session"]) if on else session


def target(session, thread=None):
    """What the Task Board says of a session that is being moved, or lives elsewhere since: its project and where it
    `lives`; None for any other."""
    for sid in (session, *(_left_of(thread) if thread else ())):
        try:
            m = marker.read(str(sid or ""))
        except marker.Unreadable:
            continue
        if m.get("state") in ("moving", "away"):
            return {"project": m.get("project") or None, "lives": _where(m)}
    return None


def _left_of(thread):
    """The sessions whose thread this was when they left this machine."""
    for sid in marker.all_elsewhere():
        with contextlib.suppress(marker.Unreadable):
            if marker.read(sid).get("thread") == thread:
                yield sid


TASKS_KEPT = 30 * 86400.0   # s a task on the board of a machine the session left keeps its thread here


def asked_elsewhere(thread, now=None):
    """Why the three-day rule does not end a thread that moved here (sminos_tasks.keeps): it waits for a blocking
    task that stays on the board it was assigned on, until that board's notice says it is closed."""
    now = time.time() if now is None else now
    for sid in marker.any_here():
        try:
            m = marker.read(sid)
        except marker.Unreadable:
            continue
        if m.get("thread") != thread or m.get("state") != "here":
            continue
        for t in (t for t in _open_elsewhere(sid, m, now) if t.get("blocking", True)):
            return "it is the target of %s, a blocking task open on the Task Board of %s" % (t["id"], t["on"])
    return None


def _open_elsewhere(session, m, now):
    """Of the tasks its moves brought along, those no notice here says are closed."""
    kept = [t for t in m.get("tasks") or () if now - (S._ts_epoch(t.get("at")) or 0) < TASKS_KEPT
            and not S.is_self(str(t.get("on") or ""))]   # one of this machine's own board is read there
    project = S.known_project(m.get("project") or "") if kept else None
    if project is None:
        return kept
    closed = set()
    for e in S.log_read(project, kinds=("human",)):
        t = e.get("task")
        if isinstance(t, dict) and t.get("kind") in ("done", "declined") and S.notice_of(e) == S.TASKS_NOTICE:
            closed.add((S.writer_base(e["writer"]).rpartition("/")[0], t.get("id")))
    return [t for t in kept if (t["on"], t["id"]) not in closed]


# ------------------------------------------------------------------ what is said


def _answer(m):
    return {k: m[k] for k in ("state", "home", "op") if k in m}


def _tell(m):
    """The daemon asked to look now, at everything and at the session's project."""
    S.nudge_daemon()
    if m.get("project"):
        S.nudge_daemon(m["project"])
