#!/usr/bin/env python3
"""sminos_release — a lane B session MAWS released to save memory
(doperpowers#711; T2's Decision Log, 2026-12-04): its mark, the verb MAWS
calls, the hold it gives what is addressed to it, and the listing of what is
held, as a verb and as one file MAWS watches.

MAWS stops an idle session's engine process to save memory while the
session stays open in the app, and runs it again later. It says so first:
`sminos release <session>` marks the session's record (`released {at, id}`,
sminos_records.set_released). While the mark stands and no process runs the
session:

- it stays a member, `stopped`, where a lane B session whose process ends
  is otherwise retired (sminos.end_closed; T1's row 13 for one that was a
  thread, sminos.end_lane_b_seat and end_closed);
- what is addressed to it is held, `held:lane` (sminos_threads.hold_of):
  owed, no attempt counted, nothing pushed, and nothing woken: sminos never
  starts a lane B session, MAWS does, on the listing below;
- the three-day rule does not end it (sminos_daemon.sweep_threads), and
  `retire` and `remove` refuse it (sminos.release_refused, FV3's words). Only MAWS ends it, with
  `release --end` when the person closes or archives the session in MAWS;
  as a backstop for a MAWS that is gone, the daemon does after END_AFTER
  (30 days) released (project_pass). Either way the mark goes, what is held
  is settled `recorded`, and today's rule retires the session.

The hold lasts until a process of the session answers at its inbox
(answering), in either lane (holding), so nothing reaches a process still
starting up as `recorded`. What is owed is then delivered by the ordinary
pass, once, whichever opened it: MAWS, or a person's `claude --resume` in a
terminal (lane A then, a thread); the daemon's pass takes the mark off once
nothing addressed to the session is owed, for a process started after the
mark (a reply owed to the session keeps it too). A hold of a session that is no thread leaves no
mark on the event (sminos.delivered_held), so the thread it becomes
delivers it; a thread's hold is marked for it, as any thread's is. The hold keeps no copy of anything: the event stays in the
log, owed, and the push reads it whole from there.

The listing (LISTING_V), one entry per event held for a released session of
this machine, and per reply the words door holds for one (sminos_words, H6's
§5: `key` its event's, `kind` `say`, `owed` when the door recorded it), and
never the text:

    {"v": 1, "held": [{"session": <engine session id>, "project": <project id>,
                       "key": "<writer>:<seq>", "kind": "say" | "send", "owed": <the event's ts>}]}

sorted by `owed`, then `session`, then `key`. `sminos owed --lane --json`
prints it afresh, reading only. The daemon keeps it in held_path()
($SMINOS_HOME/released/held.json), written whole by a rename whenever it
changes; a sender's hold nudges the daemon, so the file changes at the tick
that follows. No file is an empty listing. types/released/ publishes the
shape.
"""
import json
import os
import sys
import time

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import sminos  # noqa: E402

LISTING_V = 1
END_AFTER = 30 * 86400   # seconds released before the daemon ends a release MAWS never ended
HELD_DIR = "released"
HELD_FILE = "held.json"


def end_after():
    """END_AFTER, or SMINOS_RELEASE_END_AFTER (seconds; a test sets it short)."""
    try:
        v = float(os.environ.get("SMINOS_RELEASE_END_AFTER", END_AFTER))
    except ValueError:
        return float(END_AFTER)
    return v if v > 0 else float(END_AFTER)


def held_path():
    return os.path.join(sminos.root(), HELD_DIR, HELD_FILE)


# A process is not a MAWS session. The endpoint publishes the active app/engine
# pairs beside rl10.json. This carries no rights: the local session record
# remains the sole source, and a different controller always wins. One read
# per cache generation, one parse per replacement; the last check under a
# lifecycle or delivery lock looks again even within the same generation.
_APP = [None, None, {}]
APP_HOLDS = {"stop": "app-stop", "fault": "app-fault", "ended": "app"}


def apps(fresh=False):
    gen = sminos._GENERATION[0]
    if fresh or gen != _APP[0]:
        path = os.path.join(os.path.dirname(sminos.sibling_module("sminos_rl10").path()), "app-sessions.json")
        try:
            data = sminos.file_bytes(path)
        except OSError:
            data = None
        if data is not _APP[1]:
            try:
                raw = json.loads(data) if data else {}
                rows = raw.get("sessions") if isinstance(raw, dict) and raw.get("version") == 1 else None
                kept = {}
                seen = set()
                for sid, row in (rows or {}).items():
                    if not isinstance(row, dict) or not sminos.UUID_RE.fullmatch(sid) or not all(
                            isinstance(row.get(k), str) and row[k] for k in ("app", "project", "reason")) or \
                            row["reason"] not in APP_HOLDS or row["app"] in seen:
                        raise ValueError
                    seen.add(row["app"])
                    kept[sid] = row
            except (AttributeError, ValueError, RecursionError):
                kept = {}
            _APP[:] = [gen, data, kept]
        else:
            _APP[0] = gen
    return _APP[2]


def _app_record(sid, project, fresh):
    row = apps(fresh).get(sid)
    if row is None or project is not None and row["project"] != project.id:
        return None, ""
    records = sminos.records_module()
    rec = records.read(sid)
    if not rec or rec.get("session") != sid or records.lane_of(rec) != "B" or sminos.frozen(sid):
        return None, ""
    return rec, APP_HOLDS[row["reason"]]


def app_hold(sid, project=None, fresh=False):
    return _app_record(sid, project, fresh)[1]


def keeps(project, sid, fresh=False):
    return mark_of(sid) is not None or bool(app_hold(sid, project, fresh))


def mark_of(session):
    """The session's release mark (sminos_records.released: a lane B
    record's), or None."""
    records = sminos.records_module()
    return records.released(records.read(session)) if session else None


def holding(session):
    """The mark as the hold reads it, in either lane: a terminal's
    `--resume` turns the session lane A before its inbox answers, and what
    is held stays held through that start (sminos_threads.hold_of)."""
    mark = (sminos.records_module().read(session) or {}).get("released") if session else None
    return mark if isinstance(mark, dict) and isinstance(mark.get("at"), str) else None


def answering(session, fresh=False):
    """Whether a process of the session answers at its inbox (`fresh`: the
    engine's records read afresh, as a push asks): what ends the hold of a
    released session, the push then reaching it."""
    if fresh:
        sminos.running_now(session)   # the records read again, which peer_for_session reads
    return sminos.peer_for_session(session) is not None


def _outlived(mark, peer):
    started_at, at = sminos.process_started(peer or {}), sminos._ts_epoch(mark.get("at"))
    return started_at is not None and at is not None and started_at > at


def _expired(mark, now=None):
    at = sminos._ts_epoch(mark.get("at"))
    return at is not None and (now or time.time()) - at > end_after()


# ------------------------------------------------------------------ the listing


def kind_of(e):
    """A held event's kind as the listing names it: a `send` carries its
    `msg_id`; everything else addressed is a `say`."""
    return "send" if "msg_id" in e else "say"


def entry(project, session, e):
    return {"session": session, "project": project.id, "key": "%s:%d" % (e["writer"], e["seq"]),
            "kind": kind_of(e), "owed": str(e.get("ts") or "")}


def owed_to(project, session, to):
    """What `to` (sminos.addressees) holds for the session still owed by its
    delivery record, but an event for the live alone (`wake`), which is
    never held."""
    owed = sminos._owed(to.get(session, ()), session, sminos.delivered_load(project, session))
    return [e for e in owed if not e.get("wake")]


def replies_now(fresh=False):
    """The words door's store as the listing reads it (sminos_words.Snapshot): in a daemon tick what its reply
    pass found (sminos_words.last, no look at the disk), else (`fresh`, or no look taken yet) looked for now;
    None where it cannot be read, that pass's look included: no snapshot taken before it stands for it, and None
    is never read as nothing owed (the release mark stays)."""
    words = sminos.words_module()
    try:
        snap = None if fresh else words.last()
        return snap if snap is not None else words.seen()
    except words.Unreadable:
        return None


def replies_to(snap, project_id, session):
    """The listing's entries for the replies owed to the session in that project (the words door's store, H6's
    §5), of the store's Snapshot `snap`: `key` the reply's event's, `kind` `say`, `owed` when the door recorded it;
    no text. None where the store cannot be read (`snap` None): what is owed cannot be told."""
    if snap is None:
        return None
    return [{"session": session, "project": project_id, "key": "%s:%d" % (r["event"]["writer"], r["event"]["seq"]),
             "kind": "say", "owed": r["at"]} for r in snap.owed.get((project_id, session), ())]


def document(entries):
    return {"v": LISTING_V, "held": sorted(entries, key=lambda x: (x["owed"], x["session"], x["key"]))}


def listing():
    """The listing as the logs and records say now, every project known
    here read without reconciling (it only reads)."""
    records = sminos.records_module()
    out, snap = [], replies_now(fresh=True)
    for p in sminos.known_projects(all_seats=[]):
        events, to = sminos.log_read(p), None
        for sid, r in sminos._projection(events).items():
            latest, joined = r.get("latest"), r.get("joined") or {}
            if not (latest and latest["kind"] == "joined" and sminos.is_self(str(joined.get("machine") or ""), sid)):
                continue
            if records.released(records.read(sid)) is None or answering(sid) or app_hold(sid, p) == "app-stop":
                continue
            to = sminos.delivery_addressees(p, events) if to is None else to
            out += [entry(p, sid, e) for e in owed_to(p, sid, to)] + (replies_to(snap, p.id, sid) or [])
    return document(out)


def cmd_owed(a):
    """`sminos owed --lane [--json]`: what is held for the sessions MAWS
    released (the listing), as JSON or a line each. Reads only."""
    if not a.lane:
        sminos.die("usage: sminos owed --lane [--json]  (what is held for sessions MAWS released; `sminos daemon "
                   "owed` counts the rest)")
    doc = listing()
    if a.json:
        print(sminos.json.dumps(doc))
        return
    if not doc["held"]:
        print("nothing held for a released session")
        return
    for x in doc["held"]:
        at = sminos._ts_epoch(x["owed"])
        print("%s  %s  %s  %s  owed %s" % (x["session"][:8], x["project"], x["key"], x["kind"],
                                          sminos.short_age(max(0, time.time() - at)) if at is not None else "?"))


# ------------------------------------------------------------------ the daemon's pass and its file

_STATE = {}   # {"root": the sminos root it is for, "held": {project id: [entry]}, "written": the file's document}


def _state():
    root = sminos.root()
    if _STATE.get("root") != root:
        _STATE.clear()
        _STATE.update(root=root, held={}, written=None)
        try:
            doc = sminos.json_at(held_path())
        except (OSError, ValueError):
            doc = None
        held = doc.get("held") if isinstance(doc, dict) and doc.get("v") == LISTING_V else None
        if isinstance(held, list):
            # What an earlier daemon wrote stands for a project until this one passes it.
            for x in held:
                if isinstance(x, dict) and isinstance(x.get("project"), str):
                    _STATE["held"].setdefault(x["project"], []).append(x)
            _STATE["written"] = doc
        else:
            _STATE["written"] = document([])
    return _STATE


def project_pass(project, view):
    """The daemon's turn for one project, after its delivery (sminos_daemon.
    tick), for each local member with a release mark: the mark taken off once
    a process started after it answers at its inbox and nothing addressed
    to the session is owed any more (the pass delivered what was held: an
    answering inbox alone does not say so); a release older than
    end_after() ended (end); what is held for a lane B one that answers
    nowhere listed, a process starting included. Reads no log and no
    delivery record while no member is released. False when an end it owes
    was not made (its absence not told, its lock busy): the caller asks
    again."""
    records = sminos.records_module()
    entries, to, snap, clean = [], None, None, True
    for m in view.members:
        raw = (m.record or {}).get("released") if m.local and m.session else None
        if not isinstance(raw, dict):
            continue
        to = sminos.delivery_addressees(project, view.events) if to is None else to
        snap = replies_now() if snap is None else snap
        peer = sminos.peer_for_session(m.session)
        if peer is not None:
            if _outlived(raw, peer) and not owed_to(project, m.session, to) \
                    and replies_to(snap, project.id, m.session) == []:
                _answered(project, m.session, raw)
            continue
        mark = records.released(m.record)
        if mark is None or app_hold(m.session, project) == "app-stop":
            continue   # a terminal's start or an explicit stop supersedes an old release
        if _expired(mark):
            if sminos.absent_now(m.session):
                sminos.daemon_log("release: %s was released %s ago and MAWS never ended it: ended" % (
                    m.session[:8], sminos.short_age(end_after())))
                if end(project, m.session, expect=mark) is True:
                    continue
            clean = False   # an end owed and not made: asked again (the caller keeps the project dirty)
        entries += [entry(project, m.session, e) for e in owed_to(project, m.session, to)]
        entries += replies_to(snap, project.id, m.session) or []
    held = _state()["held"]
    if entries:
        held[project.id] = entries
    else:
        held.pop(project.id, None)
    publish()
    return clean


def _answered(project, session, mark):
    """The release mark `mark` taken off a session whose process answers, once no reply is owed to it, decided under
    its delivery lock (the one the words door publishes a reply under, sminos_words.publish) on the store read
    afresh there: the snapshot the pass lists from may be older than a reply published since, which keeps the mark.
    A store that cannot be read keeps it too."""
    words = sminos.words_module()
    with words.delivery_lock(project, session):
        try:
            if words.owed(project.id, session):
                return
        except words.Unreadable:
            return
        sminos.records_module().set_released(session, False, expect=mark)


def prune(known):
    """The listing kept for the projects `known` (their ids) alone."""
    held = _state()["held"]
    for pid in [p for p in held if p not in known]:
        del held[pid]
    publish()


def publish():
    """The file written whole when the listing differs from what it holds."""
    st = _state()
    doc = document([x for xs in st["held"].values() for x in xs])
    if doc == st["written"]:
        return
    path = held_path()
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        sminos.write_json(path, doc)
    except OSError as e:
        sminos.daemon_log("release: the listing of what is held could not be written: %s" % e)
        return
    st["written"] = doc


# ------------------------------------------------------------------ the verb MAWS calls


def end(project, session, expect):
    """A release ended (`release --end`, or the daemon's backstop), `expect`
    the mark it ends, read again first (a release made since stands, and
    nothing is settled under it). While no process runs the session, what is
    owed to it is settled `recorded` (sminos_outcomes.settle_ended), the
    mark still holding it; then the mark taken off, only while it is still
    `expect`, and the project reconciled, which retires the session as
    today's rule retires a lane B session whose process ended. True when it
    ended; "running" when a process runs the session, which then retires
    with its process as before, nothing settled; False when the settlement
    could not be made (its delivery lock busy, or absence could not be told:
    a torn record is no running process), the mark left for the end to be
    asked again."""
    records = sminos.records_module()
    if (records.read(session) or {}).get("released") != expect:
        return True   # superseded or gone: nothing of this release is left to end
    running = sminos.running_now(session) is not None
    if project is not None and not running:
        # The mark and absence asked again under the delivery lock, after what is owed was read, right before
        # anything is settled (E2): a release made meanwhile is not this one's to settle; a scan that could not
        # tell leaves the mark, the end asked again.
        settled = sminos.sibling_module("sminos_outcomes").settle_ended(project, session, absent=True,
                                                                        release=expect)
        if settled == "running":
            running = True
        elif settled == "superseded":
            return True
        elif settled is not True:
            return False
    records.set_released(session, False, expect=expect)
    if project is not None:
        sminos.reconcile(project)
    return "running" if running else True


def recovery_record(project, session, end):
    """The current record for a late declaration, or None. Both the uplink
    asking for its audience and the join under lock must still see the
    exact automatic end the projection saw, not a later retirement or a
    membership elsewhere. Only these rare recoveries scan the other logs."""
    if sminos.under_move(session) or sminos.running_now(session) is not None:
        return None
    best, unread = sminos.membership_in_effect_strictly(session)
    if unread or not best or best[0].id != project.id:
        return None
    e = best[1]
    if e["kind"] != "retired" or e.get("reason") != "ended" or e.get("by") or \
            (e["writer"], e["seq"]) != (end["writer"], end["seq"]):
        return None
    threads = sminos.threads_module()
    if threads.stamped(e):
        # A terminal MAWS took over may have ended its old thread too.
        # The app rejoins as itself, never by reopening an ended thread.
        old = threads.thread_of(session, fresh=True)
        if not old or old["thread"] != e["thread"] or old["current"] != session or old.get("pending") or \
                (old.get("ended") or {}).get("reason") != "ended" or old["opened"] != "human":
            return None
    return _app_record(session, project, fresh=True)[0]


def rejoin(project, session, app_end=None):
    """Undo an automatic end that preceded a release (unstamped only) or
    an app declaration (`app_end`: the retirement in the projection).
    A changed record invalidates the stream choice: try again next pass."""
    threads = sminos.threads_module()
    own = sminos._own_events(project, session)
    e = threads.in_effect(own)
    if e is None or e["kind"] != "retired" or e.get("reason") != "ended" or e.get("by"):
        return []
    rec = recovery_record(project, session, app_end) if app_end is not None else None
    if (app_end is not None and rec is None) or (app_end is None and threads.stamped(e)):
        return []
    fields = sminos.joined_again(own, session)
    if fields is None or sminos.session_running(session) is not None:
        return []

    def guard(evs):
        now = threads.in_effect(evs)
        return now is not None and (now.get("writer"), now.get("seq")) == (e.get("writer"), e.get("seq")) \
            and sminos.session_running(session) is None \
            and (app_end is None or recovery_record(project, session, app_end) == rec)
    return sminos.lifecycle(project, session, "joined", guard=guard, required=False, **fields)


def cmd_release(a):
    """`sminos release <session> [--end]`, MAWS's verb (the module's
    docstring). Refused inside a session: an agent neither keeps nor ends
    what MAWS runs."""
    if os.environ.get("CLAUDE_CODE_SESSION_ID"):
        sminos.die("release is MAWS's verb, for a session it stops to save memory and runs again: nothing was "
                   "changed", 1)
    sid = str(a.session or "").lower()
    if not sminos.UUID_RE.fullmatch(sid):
        sminos.die("usage: sminos release <engine session id> [--end]")
    records = sminos.records_module()
    rec = records.read(sid)
    if rec is None:
        sminos.die("session %s has no record on this machine: nothing was changed" % sid[:8], sminos.EXIT_UNKNOWN)
    project = sminos.last_project(sid)
    if a.end:
        mark = records.released(rec)
        if mark is None:
            print("no release to end for %s: nothing was changed" % sid[:8])
            return
        ended = end(project, sid, mark)
        if not ended:
            sminos.die("the release of %s was not ended: what is held for it could not be settled just now (its "
                       "delivery lock is busy); run it again" % sid[:8], 1)
        if ended == "running":
            print("ended the release of %s: a process of it runs, so nothing was settled; it is retired when that "
                  "process ends, as before" % sid[:8])
            return
        print("ended the release of %s: it is retired, and what was held for it is settled, recorded" % sid[:8])
        return
    if records.lane_of(rec) != "B":
        # Exit 1, not 4: sminos holds this record and wakes the session itself (a lane A thread's resume), so the
        # caller must keep its process; 4 tells MAWS nothing of sminos addresses it (MAWS#1099)
        sminos.die("session %s is not one MAWS runs (lane A): nothing was released; sminos wakes it itself when a "
                   "message comes, so keep its process running" % sid[:8], 1)
    t = sminos.threads_module().thread_of(sid)
    if t is not None and t["current"] == sid and sminos.threads_module().record_ended(t):
        sminos.die("session %s's thread has ended (its process ended before the release): nothing was released; "
                   "MAWS releases a session before it stops its process" % sid[:8], sminos.EXIT_UNKNOWN)
    records.set_released(sid, True)
    if project is not None:
        rejoin(project, sid)
    sminos.nudge_daemon()
    print("released %s: it stays a member, stopped, and what is said to it is held until MAWS runs it again"
          % sid[:8])
