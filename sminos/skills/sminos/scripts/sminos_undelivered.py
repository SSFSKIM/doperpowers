"""sminos_undelivered — the listing of the person's own messages this machine gave up on (doperpowers#1050).

A person's reply to a session is answered, on the surface they pressed it, with how the session stood when it was
taken: the delivery comes later, and one that ends with nothing handed over was said in daemon.log alone. The listing
tells that surface:

    $SMINOS_HOME/undelivered/undelivered.json
    {"v": 1, "undelivered": [{"session", "key" | "id", "outcome", "why", "at"}]}

`key` names a reply of the words door, by its line's own; `id` a message `sminos send` recorded, by the `id:` it
printed. `outcome`: `failed` (given up after both delivery bounds, or lost past its last copy), `ended` (the session's
thread ended first, or it was gone when the message came to be delivered), `expired` (never deliverable in the days a reply is kept) or `refused` (this machine's endpoint
or its reach refused it). `why` is a fixed or a delivery's own reason, never the message's text.

Only what is known not to have arrived is listed: an uncertain hand-over (`sent?`, a reply marked as handed over
whatever ended it, a receipt nothing admitted) is not, since asking the person to
send it again could say it twice. Written before the settlement it tells of, so a crash between the two leaves an
entry too early and never a silence; an entry is upserted by its name. Kept KEPT, at most MOST of them, the newest.
types/undelivered/ publishes the shape; MAWS watches the directory.
"""

import os

import sminos as S
import sminos_doors as doors

V = 1
DIR = "undelivered"
FILE = "undelivered.json"
KEPT = doors.KEPT
MOST = 1000
WHY_MAX = 300
WHY = {
    "ended": "the session's thread ended before it could be delivered",
    "expired": "it could not be delivered in the days it was kept",
    "refused": "this machine refused it",
}


def path():
    return os.path.join(S.root(), DIR, FILE)


def of(outcome):
    """The listing's outcome for a delivery's or a settlement's, or None where it isn't known not to have arrived."""
    if outcome.startswith("failed"):
        return "failed"
    if outcome.startswith("refused"):
        return "refused"
    return outcome if outcome in ("ended", "expired") else None


def entries():
    """The entries of the file as it stands; none where there is no file or it does not read."""
    try:
        doc = S.json_at(path())
    except (OSError, ValueError):
        return []
    got = doc.get("undelivered") if isinstance(doc, dict) and doc.get("v") == V else None
    return [x for x in got if isinstance(x, dict)] if isinstance(got, list) else []


def note(session, outcome, why="", key=None, msg_id=None):
    """One message listed, by its reply's `key` or its `msg_id`; nothing for an outcome that isn't listed. Best
    effort: what cannot be written is said in daemon.log, and the settlement goes on."""
    known = of(outcome)
    if known is None or (key or msg_id) is None:
        return
    name = {"key": key} if key is not None else {"id": msg_id}
    entry = dict(name, session=session, outcome=known, why=str(why or WHY.get(known, ""))[:WHY_MAX], at=S.now(ms=True))
    try:
        os.makedirs(os.path.dirname(path()), mode=0o700, exist_ok=True)
        with S.flocked(path() + ".lock"):
            since = doors.clock() - KEPT
            rest = [x for x in entries() if any(x.get(k) != v for k, v in name.items())
                    and (doors.epoch(x.get("at")) or 0) > since]
            S.write_json(path(), {"v": V, "undelivered": (rest + [entry])[-MOST:]})
    except (OSError, ValueError, S.LockBusy) as err:
        S.daemon_log("the undelivered message %s could not be listed: %s" % (key or msg_id, err))


def note_reply(r, outcome, why=""):
    """note() for a reply of the words door as it stands before `outcome` settles it: nothing once a hand-over of it
    was marked, since its text may have reached the session whatever ended it."""
    if not r.get("handing"):
        note(r["session"], outcome, why, key=r["key"])


def note_event(project, e, session, outcome, why=""):
    """note() for a log's event about to be settled, where it is a message of this machine's own person that `sminos
    send` named, as its append receipt bears out. `outcome` as deliver_next has it, or a function giving it, asked of
    such a message alone; `recorded` is an end there: the session was gone, and nothing pushes the event again."""
    msg_id = e.get("msg_id")
    if not (isinstance(msg_id, str) and msg_id and S.own_operator_event(e) and S.receipted(project, e)):
        return
    outcome = str(outcome() if callable(outcome) else outcome)
    note(session, "ended" if outcome == "recorded" else outcome, why, msg_id=msg_id)
