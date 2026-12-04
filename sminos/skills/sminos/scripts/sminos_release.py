#!/usr/bin/env python3
"""sminos_release — a lane B session MAWS released to save memory
(doperpowers#711; T2's Decision Log, 2026-12-04): its mark, the verb MAWS
calls, the hold it gives what is addressed to it, and the listing of what is
held, as a verb and as one file MAWS watches.

MAWS stops an idle session's engine process to save memory while the
session stays open in the app, and runs it again later. It says so first:
`sminos release <session>` marks the session's record (`released {at}`,
sminos_records.set_released). While the mark stands and no process runs the
session:

- it stays a member, `stopped`, where a lane B session whose process ends
  is otherwise retired (sminos.end_closed; T1's row 13 for one that was a
  thread, sminos.end_lane_b_seat and end_closed);
- what is addressed to it is held, `held:lane` (sminos_threads.hold_of):
  owed, no attempt counted, nothing pushed, and nothing woken: sminos never
  starts a lane B session, MAWS does, on the listing below;
- the three-day rule does not end it (sminos_daemon.sweep_threads), and
  `retire` and `remove` refuse it (refusal). Only MAWS ends it, with
  `release --end` when the person closes or archives the session in MAWS;
  as a backstop for a MAWS that is gone, the daemon does after END_AFTER
  (30 days) released (project_pass). Either way the mark goes, what is held
  is settled `recorded`, and today's rule retires the session.

The hold lasts until a process of the session answers at its inbox
(answering), so nothing reaches a process still starting up as `recorded`.
What is owed is then delivered by the ordinary pass, once, whichever opened
it: MAWS, or a person's `claude --resume` in a terminal (lane A then, a
thread); the daemon's pass takes the mark off after it, for a process
started after the mark. A hold of a session that is no thread leaves no
mark on the event (sminos.delivered_held), so the thread it becomes
delivers it; a thread's hold is marked for it, as any thread's is. The hold keeps no copy of anything: the event stays in the
log, owed, and the push reads it whole from there.

The listing (LISTING_V), one entry per event held for a released session of
this machine, and never the event's text:

    {"v": 1, "held": [{"session": <engine session id>, "project": <project id>,
                       "key": "<writer>:<seq>", "kind": "say" | "send", "owed": <the event's ts>}]}

sorted by `owed`, then `session`, then `key`. `sminos owed --lane --json`
prints it afresh, reading only. The daemon keeps it in held_path()
($SMINOS_HOME/released/held.json), written whole by a rename whenever it
changes; a sender's hold nudges the daemon, so the file changes at the tick
that follows. No file is an empty listing. types/released/ publishes the
shape.
"""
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
REFUSAL = "MAWS runs it; close it in MAWS"


def end_after():
    """END_AFTER, or SMINOS_RELEASE_END_AFTER (seconds; a test sets it short)."""
    try:
        v = float(os.environ.get("SMINOS_RELEASE_END_AFTER", END_AFTER))
    except ValueError:
        return float(END_AFTER)
    return v if v > 0 else float(END_AFTER)


def held_path():
    return os.path.join(sminos.root(), HELD_DIR, HELD_FILE)


def mark_of(session):
    """The session's release mark (sminos_records.released: a lane B
    record's), or None."""
    records = sminos.records_module()
    return records.released(records.read(session)) if session else None


def answering(session, fresh=False):
    """Whether a process of the session answers at its inbox (`fresh`: the
    engine's records read afresh, as a push asks): what ends the hold of a
    released session, the push then reaching it."""
    if fresh:
        sminos.running_now(session)   # the records read again, which peer_for_session reads
    return sminos.peer_for_session(session) is not None


def refusal(session):
    """What `retire` and `remove` say of a released session, else ""."""
    return REFUSAL if mark_of(session) is not None else ""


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


def document(entries):
    return {"v": LISTING_V, "held": sorted(entries, key=lambda x: (x["owed"], x["session"], x["key"]))}


def listing():
    """The listing as the logs and records say now, every project known
    here read without reconciling (it only reads)."""
    records = sminos.records_module()
    out = []
    for p in sminos.known_projects(all_seats=[]):
        events, to = sminos.log_read(p), None
        for sid, r in sminos._projection(events).items():
            latest, joined = r.get("latest"), r.get("joined") or {}
            if not (latest and latest["kind"] == "joined" and sminos.is_self(str(joined.get("machine") or ""), sid)):
                continue
            if records.released(records.read(sid)) is None or sminos.session_running(sid) is not None:
                continue
            to = sminos.addressees(events) if to is None else to
            out += [entry(p, sid, e) for e in owed_to(p, sid, to)]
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
    tick): for each local member with a release mark, a mark older than the
    process that holds the session now is ended (the hook's missed); a
    release older than end_after() is ended (end); what is owed to the rest
    is listed. Reads no log and no delivery record while no member is
    released."""
    records = sminos.records_module()
    entries, to = [], None
    for m in view.members:
        raw = (m.record or {}).get("released") if m.local and m.session else None
        if not isinstance(raw, dict):
            continue
        peer = sminos.peer_for_session(m.session)
        if peer is not None:
            # A process started after the release answers at its inbox, in either lane (a terminal's `--resume`
            # is lane A): the release is over once the pass above has pushed what was held to it.
            if _outlived(raw, peer):
                records.set_released(m.session, False, expect=raw)
            continue
        mark = records.released(m.record)
        if mark is None or sminos.session_running(m.session) is not None:
            continue   # lane A now, or a process starting: nothing listed, nothing ended
        if _expired(mark):
            sminos.daemon_log("release: %s was released %s ago and MAWS never ended it: ended" % (
                m.session[:8], sminos.short_age(end_after())))
            end(project, m.session, expect=mark)
            continue
        to = sminos.addressees(view.events) if to is None else to
        entries += [entry(project, m.session, e) for e in owed_to(project, m.session, to)]
    held = _state()["held"]
    if entries:
        held[project.id] = entries
    else:
        held.pop(project.id, None)
    publish()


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
    the mark it ends: while no process runs the session, what is owed to it
    settled `recorded` first (sminos_outcomes.settle_ended), the mark still
    holding it; then the mark taken off, only while it is still `expect`
    (a release made since stands), and the project reconciled, which retires
    the session as today's rule retires a lane B session whose process
    ended. Whether it ended: a settlement that could not be made (its
    delivery lock busy) leaves the mark, for the end to be asked again."""
    records = sminos.records_module()
    if project is not None and sminos.running_now(session) is None \
            and not sminos.sibling_module("sminos_outcomes").settle_ended(project, session):
        return False
    records.set_released(session, False, expect=expect)
    if project is not None:
        sminos.reconcile(project)
    return True


def rejoin(project, session):
    """A lane B session that is no thread, retired with its process (an
    unstamped `retired` `ended` of this machine) before MAWS's mark came, is
    a member again, joined as it was (sminos.joined_again), so the mark
    keeps it as it keeps one marked first. Nothing when it is a member, or
    a process runs it (its reconciliation joins it)."""
    threads = sminos.threads_module()
    own = sminos._own_events(project, session)
    e = threads.in_effect(own)
    if e is None or e["kind"] != "retired" or e.get("reason") != "ended" or threads.stamped(e):
        return []
    fields = sminos.joined_again(own, session)
    if fields is None or sminos.session_running(session) is not None:
        return []

    def guard(evs):
        now = threads.in_effect(evs)
        return now is not None and (now.get("writer"), now.get("seq")) == (e.get("writer"), e.get("seq")) \
            and sminos.session_running(session) is None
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
        if not end(project, sid, mark):
            sminos.die("the release of %s was not ended: what is held for it could not be settled just now (its "
                       "delivery lock is busy); run it again" % sid[:8], 1)
        print("ended the release of %s: it is retired once no process runs it, and what was held for it is settled, "
              "recorded" % sid[:8])
        return
    if records.lane_of(rec) != "B":
        sminos.die("session %s is not one MAWS runs (lane A): nothing was released" % sid[:8], sminos.EXIT_UNKNOWN)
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
