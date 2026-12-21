"""sminos_mine — a thread's own checklist (`sminos mine`, which the task plugin's `task mine` runs): the store, its
verbs, the compaction's re-injection (`remind`), the nudge mod's read (`status`) and the hourly duty. Design and why:
docs/doperpowers/specs/2026-12-21-thread-checklist-design.md (D1 to D4).

The store. One file a thread, $SMINOS_HOME/checklists/<thread>.json, outside the directories daemon run's
projection watches (sminos_projection._HOME_DIRS), so a checkbox wakes no loop. A write takes the file's own lock
(<thread>.lock beside it, an exclusive flock, LOCK_WAIT), checks under it that the thread's record still exists
(the duty deletes under the same lock, so a writer that resolved the thread before a purge resurrects nothing),
reads the file, changes it, and replaces it whole (sminos.write_json, durable). A reader takes no lock: a replace is
whole, so one read is one state. A file that is there and does not read is an error, never an empty list. Ids
are the file's `next`, never reused within its life, so a transcript's old `done 1` cannot close new work.

Who writes (D1). A write resolves CLAUDE_CODE_SESSION_ID to the thread it is the current, settled occupant of
(writer), afresh each call (a hand-off changes a session's thread, so nothing is cached), and checks it again under
the file's lock (_still_writer). Refused, exit 3, nothing written: no session; a session of no thread (lane B, one
MAWS launched); a former session of a thread; a hand-off or absorption of the thread still open (unsettled); a
record an absorption holds (reservation); and a provisional occupant (provisional): a background job's own record, made at
its join, that the thread it continues has not absorbed yet, whose list would be orphaned by the absorption and
whose ids would collide with the other list's. A read (`list`) needs no settled occupant, and `list @thread` reads
any thread this machine resolves, read-only: every writing verb works the caller's own list.

Retention (D1). A file lives as long as its thread's record does, ended or set aside included (an end is
reversible). The hourly duty (hourly, from sminos_daemon.sweep_checklists beside sweep_tasks) deletes a file only
once its record is gone for good, read strictly (sminos_threads.get_strictly): a record that is there and does not
read keeps the file. It rechecks under the file's lock before it deletes.

Exits: 0 done; 1 failed (a store that does not read, or of a newer version); 2 usage; 3 refused (above, or no such
item); 4 no thread answers an @name; 75 the file's lock not had in LOCK_WAIT.
"""
import argparse
import datetime
import json
import os
import sys
import time

import sminos

V = 1
DIR = "checklists"
LOCK_WAIT = 10.0
TMP_STALE = 3600            # a writer's temporary file older than this is a dead writer's (the duty removes it)
EXIT_FAIL, EXIT_USAGE, EXIT_REFUSED, EXIT_UNKNOWN, EXIT_BUSY = 1, 2, 3, 4, 75
OPEN = ("pending", "in_progress")
CLOSED = ("done", "dropped")
HEADER = "Your thread's checklist (task mine), open items:"
# The line breaks str.splitlines knows: a subject or a note is one line.
_BREAKS = "\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"
# The provisional rule's slack between a job's process start and the record its join made (clocks, seconds).
CREATED_SLACK = 5.0


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def threads():
    return sminos.threads_module()


def store_dir():
    return os.path.join(sminos.root(), DIR)


def path_of(tid):
    return os.path.join(store_dir(), tid + ".json")


def lock_of(tid):
    return os.path.join(store_dir(), tid + ".lock")


# ------------------------------------------------------------ the store


def new_list(tid):
    return {"v": V, "thread": tid, "next": 1, "items": []}


def _shaped(s):
    return (isinstance(s, dict) and type(s.get("v")) is int and type(s.get("next")) is int
            and isinstance(s.get("items"), list)
            and all(isinstance(i, dict) and type(i.get("id")) is int and isinstance(i.get("subject"), str)
                    and i.get("status") in OPEN + CLOSED for i in s["items"]))


def read_list(tid):
    """The thread's list as its file holds it; None where there is no file; Refused (1) for one that does not read."""
    try:
        with open(path_of(tid), "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Refused(EXIT_FAIL, "the checklist of thread %s could not be read: %s" % (tid[:8], e))
    try:
        s = json.loads(raw.decode("utf-8"))
    except ValueError:
        s = None
    if not _shaped(s):
        raise Refused(EXIT_FAIL, "the checklist of thread %s (%s) is not a checklist's JSON" % (tid[:8], path_of(tid)))
    return s


def _still_writer(tid, session):
    """Under the file's lock: the thread's record read again, and `session` still its settled occupant (a hand-off
    or a refill while the call waited for the lock moves the list to another session); Refused otherwise, (1) for
    a record that is there and does not read, (3) for one gone (the duty deletes under this lock, so a writer that
    resolved the thread before a purge resurrects nothing)."""
    t = threads()
    if t.get(tid) is None:
        if t.unreadable(tid):
            raise Refused(EXIT_FAIL, "thread %s's record cannot be read: nothing written" % tid[:8])
        raise Refused(EXIT_REFUSED, "thread %s's record is gone: its checklist is no longer kept" % tid[:8])
    # The session's thread resolved again, as writer() did: an absorption begun meanwhile makes another record
    # the one thread_of selects (its open entry), before the job's own record is marked reserved.
    rec = t.thread_of(session, fresh=True)
    if rec is None or rec["thread"] != tid:
        raise Refused(EXIT_REFUSED, "this session's thread changed while it waited for the checklist's lock: "
                                    "nothing written; run it again")
    why = unsettled(rec, session)
    if why:
        raise Refused(EXIT_REFUSED, why)


def change(tid, session, mutate):
    """mutate(list) under the file's lock, the file replaced after; what mutate returns. Refused when `session` is
    no longer the thread's settled occupant by then (_still_writer), (1) for a file of a newer version, (75) past
    LOCK_WAIT."""
    os.makedirs(store_dir(), mode=0o700, exist_ok=True)
    try:
        with sminos.flocked(lock_of(tid), lock_until=time.time() + LOCK_WAIT):
            _still_writer(tid, session)
            s = read_list(tid)
            if s is not None and s["v"] > V:
                raise Refused(EXIT_FAIL, "the checklist of thread %s is of version %d, newer than this sminos "
                                         "writes (%d): update the sminos plugin" % (tid[:8], s["v"], V))
            s = s if s is not None else new_list(tid)
            answer = mutate(s)
            sminos.write_json(path_of(tid), s, durable=True)
            return answer
    except sminos.LockBusy:
        raise Refused(EXIT_BUSY, "the checklist's lock (%s) was not had in %d s" % (lock_of(tid), LOCK_WAIT))


# ------------------------------------------------------------ whose list


def _epoch(stamp):
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return datetime.datetime.strptime(str(stamp), fmt).replace(tzinfo=datetime.timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def handed_on(session):
    """Whether another live thread's current session hands `session` on (its transcript's continued-in names it:
    sminos.continued_in): a hand-off the reconciliation has still to record, whatever became of that session's
    process (running, exiting or gone), so its absorption of `session`'s own record is still to come."""
    t = threads()
    for rec in t.all_threads():
        cur = rec["current"]
        if cur and cur != session and not t.record_ended(rec) and sminos.continued_in(cur) == session:
            return True
    return False


def provisional(record, session):
    """Whether `session` is a provisional occupant of `record`: the record a background job got of its own at its
    join (sminos_threads.absorbable: human-opened, not ended, that one session, no open entry), made for this very
    process (not older than its start: a woken thread's record is), while the thread it continues may still absorb
    it: another thread's session hands it on (handed_on, read every time, never aged out), or the process is
    younger than the bound a late hand-off record is waited for (sminos_threads.spawner_bound, as awaits_seat waits
    for a spawn's child). Past that bound a job no transcript names is a thread of its own."""
    t = threads()
    if not t.absorbable(record, session):
        return False
    peer = sminos.session_running(session)
    if peer is None or str(peer.get("kind") or "") != "bg":
        return False
    started, created = sminos.process_started(peer), _epoch(record.get("created"))
    if started is not None and created is not None and created < started - CREATED_SLACK:
        return False
    if handed_on(session):
        return True
    return started is not None and time.time() - started < t.spawner_bound()


# The open entries that change whose a thread is: until finished (and an absorption can still be undone, finish),
# the session they make current is not settled.
UNSETTLING = ("advance", "absorb")


def unsettled(rec, session):
    """Why `session` is not the settled occupant of the thread `rec`, "" when it is: a former session; a record an
    absorption holds (a reservation); a hand-off or absorption of the thread still open; a provisional occupant."""
    t = threads()
    if rec["current"] != session:
        return ("this session is a former session of thread %s, which went on in %s: only its current session "
                "writes its checklist" % (rec["thread"][:8], rec["current"][:8] or "none"))
    if (rec.get("pending") or {}).get("op") in UNSETTLING:
        return "a hand-off of thread %s is still being recorded: try again in a moment" % rec["thread"][:8]
    if t.reservation(rec) or provisional(rec, session):
        return ("this session is a background job not yet absorbed into the thread it continues, whose checklist "
                "it will write: try again in a minute")
    return ""


def writer(session):
    """The record of the thread `session` is the current, settled occupant of; Refused (3) with why not."""
    if not session:
        raise Refused(EXIT_REFUSED, "no session (CLAUDE_CODE_SESSION_ID is unset): a checklist is a thread's, "
                                    "written by that thread's session")
    t = threads()
    rec = t.thread_of(session, fresh=True)
    if rec is None:
        raise Refused(EXIT_REFUSED, "this session is no thread of this machine (a session sminos does not keep "
                                    "as a thread, such as one MAWS launched): it has no checklist")
    why = unsettled(rec, session)
    if why:
        raise Refused(EXIT_REFUSED, why)
    return rec


def own_thread(session):
    """The thread id a read of `session`'s own list reads (no settled occupant needed): the thread whose current
    session it is, else the one it was a session of (thread_of's lookup); "" for none."""
    if not session:
        return ""
    rec = threads().thread_of(session)
    return rec["thread"] if rec is not None else ""


def named_thread(name):
    """The thread id an @name names on this machine, as `who --thread` resolves it (find_target, then an ended
    thread its human opened, ended_target), or a thread's own id; Refused (4) for none, (3) for another
    machine's."""
    q = name[1:] if name.startswith("@") else name
    if not q:
        raise Refused(EXIT_USAGE, "an empty thread name")
    t = threads()
    if t.get(q) is not None:
        return q
    target = sminos.find_target(q)
    if target[0] == "none":
        target = sminos.ended_target(q) or target
    if target[0] == "none":
        raise Refused(EXIT_UNKNOWN, "no thread matching '%s'" % name)
    if target[0] == "seat":
        s = target[1]
        bound = sminos.resolved_thread(s)
        rec = t.get(bound) if bound else sminos.seat_ending(s)[1]
        if rec is None:
            raise Refused(EXIT_UNKNOWN, "'%s' names a seat that is no thread" % name)
        return rec["thread"]
    m = target[2]
    if not m.local:
        raise Refused(EXIT_REFUSED, "'%s' is a thread of %s: its checklist is kept there" % (name, m.machine))
    if not m.thread:
        raise Refused(EXIT_UNKNOWN, "'%s' names a session that is no thread" % name)
    return m.thread


# ------------------------------------------------------------ reading


def line(item, notes=False):
    """An item as the list and the re-injection print it (D2's binding form)."""
    out = "#%d [%s] %s" % (item["id"], item["status"], item["subject"])
    note = item.get("note") or ""
    return out + (" \u2014 " + note if notes and note else "")


def ordered(items, everything=False):
    """Open items first, then (with `everything`) done and dropped, each in id order."""
    by_id = sorted(items, key=lambda i: i["id"])
    return [i for i in by_id if i["status"] in OPEN] + ([i for i in by_id if i["status"] in CLOSED] if everything
                                                        else [])


def open_items(tid):
    s = read_list(tid) if tid else None
    return ordered(s["items"]) if s is not None else []


# ------------------------------------------------------------ the verbs


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused(EXIT_USAGE, message)


def _one_line(value, what):
    if not value.strip() or any(c in value for c in _BREAKS):
        raise Refused(EXIT_USAGE, "%s must be one line of text, not empty" % what)
    return value


def _number(text):
    t = text[1:] if text.startswith("#") else text
    if not t.isdigit() or int(t) < 1:
        raise argparse.ArgumentTypeError("%r is no item number (#N, or N)" % text)
    return int(t)


def _parser(verb):
    p = _Parser(prog="sminos mine " + verb, add_help=False)
    if verb == "add":
        p.add_argument("subjects", nargs="+")
        p.add_argument("--note")
    elif verb in ("start", "done", "drop"):
        p.add_argument("ids", nargs="+", type=_number)
        if verb != "start":
            p.add_argument("--note")
    elif verb == "edit":
        p.add_argument("id", type=_number)
        p.add_argument("--subject")
        p.add_argument("--note")
    elif verb == "list":
        p.add_argument("target", nargs="?")
        p.add_argument("--all", action="store_true")
        p.add_argument("--notes", action="store_true")
    elif verb in ("remind", "status"):
        p.add_argument("--session", required=True)
        p.add_argument("--json", action="store_true")
    return p


VERBS = ("add", "start", "done", "drop", "edit", "list", "remind", "status")
STATUS_OF = {"start": "in_progress", "done": "done", "drop": "dropped"}


def needs_registry(argv):
    """Whether the call resolves a name through the registry (`list @name`), which runs after the migration as
    `who --thread` does; every other form runs ahead of it."""
    return argv[:1] == ["list"] and any(not a.startswith("-") for a in argv[1:])


def _add(a, session):
    subjects = [_one_line(s, "a subject") for s in a.subjects]
    note = _one_line(a.note, "a note") if a.note is not None else ""
    rec = writer(session)

    def mutate(s):
        at, made = sminos.now(), []
        for subject in subjects:
            item = {"id": s["next"], "subject": subject, "note": note, "status": "pending", "created": at,
                    "updated": at}
            s["next"] += 1
            s["items"].append(item)
            made.append(item)
        return made
    return change(rec["thread"], session, mutate)


def _set(a, session, verb):
    note = _one_line(a.note, "a note") if getattr(a, "note", None) is not None else None
    rec = writer(session)

    def mutate(s):
        by_id = {i["id"]: i for i in s["items"]}
        missing = [n for n in a.ids if n not in by_id]
        if missing:
            raise Refused(EXIT_REFUSED, "no item %s in this thread's checklist" % ", ".join("#%d" % n for n in missing))
        closed = [n for n in a.ids if verb == "start" and by_id[n]["status"] in CLOSED]
        if closed:
            raise Refused(EXIT_REFUSED, "%s %s closed (done or dropped), so not started again; add it anew if the "
                                        "work is back" % (", ".join("#%d" % n for n in closed),
                                                          "is" if len(closed) == 1 else "are"))
        at, done = sminos.now(), []
        for n in dict.fromkeys(a.ids):
            item = by_id[n]
            item["status"] = STATUS_OF[verb]
            if note is not None:
                item["note"] = note
            item["updated"] = at
            done.append(item)
        return done
    return change(rec["thread"], session, mutate)


def _edit(a, session):
    if a.subject is None and a.note is None:
        raise Refused(EXIT_USAGE, "edit changes --subject, --note or both")
    subject = _one_line(a.subject, "a subject") if a.subject is not None else None
    note = a.note
    if note:   # "" clears the note
        _one_line(note, "a note")
    rec = writer(session)

    def mutate(s):
        item = next((i for i in s["items"] if i["id"] == a.id), None)
        if item is None:
            raise Refused(EXIT_REFUSED, "no item #%d in this thread's checklist" % a.id)
        if subject is not None:
            item["subject"] = subject
        if note is not None:
            item["note"] = note
        item["updated"] = sminos.now()
        return [item]
    return change(rec["thread"], session, mutate)


def _list(a, session):
    if a.target is not None:
        tid = named_thread(a.target)
    else:
        if not session:
            raise Refused(EXIT_REFUSED, "no session (CLAUDE_CODE_SESSION_ID is unset): name a thread, "
                                        "`sminos mine list @<thread>`")
        tid = own_thread(session)
    s = read_list(tid) if tid else None
    return ordered(s["items"], a.all) if s is not None else []


def remind(session):
    """D3's text for a session after its compaction: the header and its thread's open items, "" for none (or no
    thread whose current session it is)."""
    rec = threads().thread_of(session) if session else None
    if rec is None or rec["current"] != session:
        return ""
    items = open_items(rec["thread"])
    return "\n".join([HEADER] + [line(i) for i in items]) if items else ""


def status(session):
    """The nudge mod's read (D4): whether the session is its thread's settled occupant, the thread's open items,
    and whether a task CLI with `mine` is installed for it."""
    try:
        rec = writer(session)
    except Refused:
        return {"v": 1, "settled": False, "open": 0, "cli": False}
    launch = sminos.launch_cwd(session, fallback=os.getcwd())
    return {"v": 1, "settled": True, "open": len(open_items(rec["thread"])), "cli": task_mine_installed(launch)}


def task_mine_installed(launch):
    """Whether the task plugin the engine loads for a session launched in `launch` (sminos.task_plugin_path, the
    guide's check) is a copy that has `mine` and whose launcher (`bin/task`, what the engine puts on the Bash
    tool's PATH) runs. The Bash tool's own PATH cannot be read from here (a hook's or a mod's is not it)."""
    root = sminos.task_plugin_path(launch)
    return bool(root) and os.path.isfile(os.path.join(root, "cli", "mine.py")) and os.access(
        os.path.join(root, "bin", "task"), os.X_OK)


def run(argv):
    """`sminos mine <verb> …`: what it prints, then its exit."""
    if not argv or argv[0] not in VERBS:
        raise Refused(EXIT_USAGE, "usage: sminos mine add|start|done|drop|edit|list ... (sminos mine --help)")
    verb = argv[0]
    a = _parser(verb).parse_args(argv[1:])
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if verb == "remind":
        text = remind(a.session)
        if text:
            print(text)
        return 0
    if verb == "status":
        print(json.dumps(status(a.session)))
        return 0
    if verb == "add":
        items = _add(a, session)
    elif verb in STATUS_OF:
        items = _set(a, session, verb)
    elif verb == "edit":
        items = _edit(a, session)
    else:
        items = _list(a, session)
        for i in items:
            print(line(i, a.notes))
        return 0
    for i in items:
        print(line(i))
    return 0


def cmd_mine(a):
    argv = list(getattr(a, "argv", None) or [])
    try:
        code = run(argv)
    except Refused as e:
        sys.stdout.flush()
        sys.stderr.write("sminos: mine%s: %s\n" % (" " + argv[0] if argv else "", e.message))
        sys.exit(e.code)
    except OSError as e:
        sys.stdout.flush()
        sys.stderr.write("sminos: mine%s: the checklist could not be written: %s\n" % (" " + argv[0] if argv else "", e))
        sys.exit(EXIT_FAIL)
    sys.stdout.flush()
    if code:
        sys.exit(code)


# ------------------------------------------------------------ the hourly duty


def _gone(tid):
    """Whether the thread's record is gone for good, read strictly: PositionsUnread for one that is there and does
    not read (never taken for a purge)."""
    return threads().get_strictly(tid, lanes=True) is None


def hourly(now=None):
    """The daemon's hourly duty: each file whose thread's record is gone (purged, or an absorbed job's), deleted
    with its lock, the record read again under that lock; a dead writer's temporary file removed. The problems,
    each a line for daemon.log."""
    d = store_dir()
    try:
        names = os.listdir(d)
    except FileNotFoundError:
        return []
    except OSError as e:
        return ["checklists: %s could not be listed: %s" % (d, e)]
    now = time.time() if now is None else now
    problems = []
    tids = set()
    for n in names:
        if n.startswith(".tmp-"):
            try:
                if now - os.stat(os.path.join(d, n)).st_mtime > TMP_STALE:
                    os.unlink(os.path.join(d, n))
            except OSError:
                pass
        elif n.endswith(".json") or n.endswith(".lock"):
            tid = n.rsplit(".", 1)[0]
            if sminos.valid_name(tid):
                tids.add(tid)
    for tid in sorted(tids):
        try:
            if not _gone(tid):
                continue
            with sminos.flocked(lock_of(tid), lock_until=time.time() + LOCK_WAIT):
                if not _gone(tid):
                    continue
                for p in (path_of(tid), lock_of(tid)):
                    try:
                        os.unlink(p)
                    except FileNotFoundError:
                        pass
            sminos.daemon_log("checklists: thread %s's record is gone: its checklist deleted" % tid[:8])
        except sminos.PositionsUnread as e:
            problems.append("checklists: thread %s's checklist kept: %s" % (tid[:8], e))
        except sminos.LockBusy:
            problems.append("checklists: thread %s's checklist lock was not had: tried again next hour" % tid[:8])
        except OSError as e:
            problems.append("checklists: thread %s's checklist: %s" % (tid[:8], e))
    return problems
