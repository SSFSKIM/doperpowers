"""sminos_words — the reply store of the words door (the hosted store's H6, gate G-words:
docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md, G1, G6, G8, G13 to G15 and §3).

A reply is the owner's words for one session, pressed on a surface that is no terminal. It is kept here, one file
a reply, and never in a project's log: a log event addressed to a session is delivered by every copy of sminos on
the machine under that copy's rules, and no copy of before this store reads it (G1). Only sminos.deliver_reply
hands a reply over, and only on the endpoint's word for that one delivery (G4).

    $SMINOS_HOME/doors/words/replies/            0700
        <key>.json                               0600   one reply, named by its line's key
        next                                     0600   the counter: the number the next reply's event takes

    {"v": 1, "key", "project", "session", "thread": <id> | null, "at": <the door's time>,
     "press": {"at", "proof"},
     "event": {"kind": "human", "writer": "<machine>/press", "seq": <n>, "ts": <at>, "from": "human",
               "to": [{"session", "alias"}], "text", "press": {"key", "at"}},
     "taken": {"delivery": "running" | "waking" | "held", "hold": <why> (held alone), "words": <the verdict's>},
     "attempts": <n>, "firstFailure": <epoch seconds, once a push failed>,
     "handing": {"at", "route": "receipt" | "bridge" | "inbox"}    while a hand-over is marked (G13)
     "settled": {"at", "outcome"}}                                  once settled: `event.text`, `press.proof` gone

Every file is written whole and durably: a synced temporary file, a rename, the directory synced. The event is
made once, with the reply, and never built again: a receipt and the bridge's key name it as they name any event,
under a writer no log holds, so a rename of the machine or of the session's alias changes no receipt (G1). Its
number is the counter's, taken when the reply is published (G6), so a reply published late is always the newest.

Locks: publish is called under the door's lock (sminos_doors, the outermost), and takes the session's delivery
lock inside it; every other write is made by a caller holding that delivery lock and, inside it, the store's own
lock of the session (session_lock: sminos.deliver_reply), or that store lock alone (a reply whose project is
registered no more: sminos._reply_unregistered). A file that is there and cannot be read is Unreadable, never absent
(FV3's K10).
"""

import collections
import contextlib
import json
import os
import re
import tempfile
import time

import sminos as S
import sminos_doors as doors

V = 1
DOOR = "words"
COUNTER = "next"
KEY_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ROUTES = ("receipt", "bridge", "inbox")
# G8's words for a reply taken by a session that runs, and by a stopped one sminos wakes; a held one's are
# sminos.held_line's, with HELD_ENDING for a reason other than `lane` (a reply is in no log, G1).
HELD_ENDING = "else it is not delivered"
RUNNING_WORDS = "recorded: its session runs, and gets this once this machine's endpoint has passed it"
WAKING_WORDS = "recorded: its session is stopped, and is woken for this once this machine's endpoint has passed it"


class Unreadable(Exception):
    """A reply's file, or the counter, is there and cannot be read (or holds another key): not known."""


class Settled(Exception):
    """settle found the reply settled already: a settlement is made once."""


class Exists(Exception):
    """publish found a reply already there under its key: the caller's look for its own effect (K9) comes first."""


def replies_dir():
    return os.path.join(S.root(), "doors", DOOR, "replies")


def path_of(key):
    return os.path.join(replies_dir(), "%s.json" % key)


def delivery_lock(project, session):
    """The session's delivery lock, the one sminos.deliver_verdict takes: every write of a reply's file is made
    under it."""
    return S.flocked(S.project_path(project, "delivered", S.reader_key(session) + ".lock"))


def session_lock(session):
    """The store's own lock for one session's replies, under the store's directory (so taking it registers no
    project): held by a delivery inside its delivery lock for all it writes, and alone by what settles a reply whose
    project is registered here no more, which a delivery lock taken then would register again."""
    d = os.path.join(_made(), ".locks")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return S.flocked(os.path.join(d, S.reader_key(session) + ".lock"))


# ------------------------------------------------------------ the files


def _made():
    d = replies_dir()
    doors._made(d)
    return d


def _sync_dir(d):
    doors._sync_dir(d)


def _durable(path, data):
    """`data` at `path` whole: a synced temporary file in the same directory, renamed into place, the directory
    synced. Raises OSError when any step fails; a write that raised is no answer."""
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write((json.dumps(data, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise
    _sync_dir(d)
    S.poked(path)


def _load(path):
    """The JSON object at `path`; None where there is no file; Unreadable where one is there and does not read."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        if os.path.lexists(path):   # a dangling link: there, and not read
            raise Unreadable("%s cannot be read" % path)
        return None
    except OSError as e:
        raise Unreadable("%s cannot be read: %s" % (path, e))
    try:
        got = json.loads(data.decode("utf-8"))
    except ValueError as e:
        raise Unreadable("%s is not JSON: %s" % (path, e))
    if not isinstance(got, dict):
        raise Unreadable("%s is not a record" % path)
    return got


def _text(v):
    return isinstance(v, str) and v != ""


def _when(v):
    """A time of the log's form that names a real instant, or None: doors.epoch returns None for another form and
    raises for an impossible date of that form (2026-02-30)."""
    try:
        return doors.epoch(v)
    except ValueError:
        return None


def _whole(r):
    """Whether a reply's fields that decide its order, whether it may be pushed and whether it is settled hold
    their shapes: a malformed one is no reply (Unreadable), never one read with a default (a `handing` of `{}` read
    as no mark would allow a second hand-over; a missing number would sort first)."""
    e, taken, press = r.get("event"), r.get("taken"), r.get("press")
    if type(r.get("v")) is not int or r["v"] > V or not _text(r.get("session")) or not _text(r.get("project")) \
            or not (r.get("thread") is None or _text(r.get("thread"))) or _when(r.get("at")) is None:
        return False
    # The frozen event holds a reply's shape: a reply's event as sminos.reply_event knows one (the `press` writer,
    # the `press` member), or _routes would take it for a log's event and push it with no mark.
    if not S.reply_event(e) or type(e.get("seq")) is not int or e["seq"] < 1 or not isinstance(press, dict):
        return False
    # `taken` is what the door answers for the key on every later delivery (G8): each of its fields to its shape,
    # `hold` there exactly with `held`, or a recovered verdict would print what the published set refuses.
    if not isinstance(taken, dict) or taken.get("delivery") not in ("running", "waking", "held") \
            or not _text(taken.get("words")) or ("hold" in taken) != (taken["delivery"] == "held") \
            or ("hold" in taken and not (isinstance(taken["hold"], str) and taken["hold"] in S.HOLD_WORDS)) \
            or set(taken) - {"delivery", "hold", "words"}:
        return False
    if type(r.get("attempts")) is not int or r["attempts"] < 0:
        return False
    if "handing" in r and not (isinstance(r["handing"], dict) and r["handing"].get("route") in ROUTES):
        return False
    if "settled" in r:
        return isinstance(r["settled"], dict) and _text(r["settled"].get("outcome"))
    return isinstance(e.get("text"), str)


def read(key):
    """The reply recorded under `key`, read strictly: None only where no file of it is there; Unreadable where one
    is there and does not read as a reply of this key (K10)."""
    if not isinstance(key, str) or not KEY_RE.fullmatch(key):
        return None
    r = _load(path_of(key))
    if r is None:
        return None
    if r.get("key") != key or not _whole(r):
        raise Unreadable("%s holds no reply of key %s" % (path_of(key), key))
    return r


def listing():
    """Every reply of the store, each read strictly: one that cannot be read raises Unreadable (a listing with a
    hole in it could pass over a session's earlier reply)."""
    d = replies_dir()
    try:
        names = os.listdir(d)
    except FileNotFoundError:
        return []
    except OSError as e:   # there and not listed (not a directory, no permission): not known, never empty
        raise Unreadable("%s cannot be listed: %s" % (d, e))
    out = []
    for name in sorted(names):
        key = name[:-len(".json")] if name.endswith(".json") else ""
        if KEY_RE.fullmatch(key):
            r = read(key)
            if r is not None:
                out.append(r)
    return out


def owed(project_id, session):
    """The session's owed replies (no `settled`) in the order of their event's number, the first one delivered
    first (§3)."""
    got = [r for r in listing() if "settled" not in r and r["project"] == project_id and r["session"] == session]
    return sorted(got, key=lambda r: r["event"].get("seq", 0))


def first_owed(project_id, session):
    got = owed(project_id, session)
    return got[0] if got else None


RACY = 2.0   # seconds: a directory whose mtime is this close to when it was listed is listed again (seen)
_SEEN = {}   # replies_dir() → (the directory's stat key, when it was listed, its Snapshot)
_LAST = {}   # replies_dir() → what the last seen() of this process found: its Snapshot, or the Unreadable it raised


class Snapshot(collections.namedtuple("Snapshot", "generation replies firsts owed settled")):
    """The store as one listing read it, with what the passes derive from it, made once a listing: `firsts`
    {(project, session): the session's first owed reply} (§3's order), `owed` {(project, session): [its owed
    replies, in order]}, `settled` [the settled replies]. `generation` moves whenever a listing differs from the
    last, so a caller tells a changed store by it."""


def _snapshot(generation, replies):
    owed = {}
    for r in sorted(replies, key=lambda r: r["event"]["seq"]):
        if "settled" not in r:
            owed.setdefault((r["project"], r["session"]), []).append(r)
    return Snapshot(generation, replies, {k: v[0] for k, v in owed.items()}, owed,
                    [r for r in replies if "settled" in r])


def seen():
    """The store's Snapshot as a pass reads it: listed again only once the store's directory moved, so a pass over
    a store that has not changed costs one stat and nothing more (the idle gate). Every write here is a rename into
    that directory, which moves its mtime; a listing taken within RACY of the directory's mtime is not trusted,
    since a coarse clock can give a later write the same mtime. Unreadable as listing() raises it, or where the
    directory is there and cannot be looked at; nothing kept then."""
    d = replies_dir()
    try:
        _LAST[d] = snap = _seen(d)
    except Unreadable as e:
        _LAST[d] = e
        raise
    return snap


def _seen(d):
    try:
        st = os.stat(d)
        stamp = (st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size)
    except FileNotFoundError:
        stamp, st = None, None
    except OSError as e:
        raise Unreadable("%s cannot be looked at: %s" % (d, e))
    held = _SEEN.get(d)
    if held is not None and held[0] == stamp and (st is None or st.st_mtime < held[1] - RACY):
        return held[2]
    at = time.time()
    got = listing() if stamp is not None else []
    if held is not None and held[2].replies == got:
        snap = held[2]
    else:
        snap = _snapshot(held[2].generation + 1 if held is not None else 1, got)
    _SEEN[d] = (stamp, at, snap)
    return snap


def last():
    """What the last seen() of this process found of this store, with no look at the disk: its Snapshot; None
    before one; Unreadable raised again where that look could not read it, so a reader never takes an earlier
    snapshot for this one. For a reader the same pass's seen() has just looked for (the release's listing in a
    daemon tick)."""
    got = _LAST.get(replies_dir())
    if isinstance(got, Unreadable):
        raise got
    return got


def forget(keys):
    """The files of settled replies recorded more than sminos_doors.KEPT ago removed, each only once its key has
    left the door's ledger (G14): a key still there, begun or answered, is answered from it, and a begun one would
    otherwise be applied again with no file to find (K9). Under the door's lock, the outermost (K3): the caller
    holds no other. The keys removed; nothing where the door is busy or its ledger does not read."""
    gone = []
    try:
        with doors.Door(DOOR).held() as door:
            for key in keys:
                if door.entry(key) is not None:
                    continue
                try:
                    r = read(key)
                    if r is None or "settled" not in r or not past_kept(r):
                        continue
                    os.unlink(path_of(key))
                except (Unreadable, FileNotFoundError):
                    continue
                gone.append(key)
            if gone:
                _sync_dir(replies_dir())
    except doors.Refused:
        return gone
    return gone


def past_kept(r):
    """Whether the reply was recorded more than sminos_doors.KEPT ago (G14)."""
    at = doors.epoch(r.get("at"))
    return at is not None and doors.clock() - at > doors.KEPT


# ------------------------------------------------------------ publishing


def _counter_next():
    """The next number, given once: the counter written durably with the number after it before this one is used
    (G6). The caller holds the door's lock."""
    path = os.path.join(_made(), COUNTER)
    got = _load(path)
    n = got.get("next") if got is not None else 1
    if type(n) is not int or n < 1:
        raise Unreadable("%s holds no number" % path)
    _durable(path, {"v": V, "next": n + 1})
    return n


MOVED_WORDS = "Taken. This session lives on %s since it was moved; the reply is passed on to it there."


def look(session):
    """How the session stands for a reply recorded now (G8), in this order: held, for one of sminos.HOLD_WORDS'
    reasons; running, where a process holds it; else waking (a stopped thread sminos wakes, now or once a hold that
    passes on its own has passed). With the verdict's words, kept with the reply so a verdict once given never
    changes."""
    there = S.home_module().left_for(session)
    if there is not None:
        return {"delivery": "running", "words": MOVED_WORDS % there["machine"]["name"]}
    why = S.hold_now(session)
    if why in S.HOLD_WORDS:
        return {"delivery": "held", "hold": str(why), "words": held_words(str(why), session)}
    if S.running_now(session) is not None:
        return {"delivery": "running", "words": RUNNING_WORDS}
    return {"delivery": "waking", "words": WAKING_WORDS}


def held_words(why, session=""):
    """G8's words for a reply held for `why` (sminos.HOLD_WORDS' reasons): LANE_LINE word for word for `lane`;
    held_line's for the others, closing HELD_ENDING, since a reply is in no log."""
    return S.held_line(why, session=session) if why == "lane" else S.held_line(why, session=session,
                                                                                ending=HELD_ENDING)


def publish(project, session, key, text, press, alias="", thread=None, stands=None):
    """The reply published (G6, G8): under the session's delivery lock, the next number taken, its event made,
    the session looked at (`taken`), and the file written durably. The caller holds the door's lock and has found
    no reply under `key` (K9): one there raises Exists. `stands()`, called under the delivery lock before anything
    is written, gives (alias, thread) as they stand then, or raises, which propagates with nothing written: a
    caller's check that what it was asked still holds once no delivery can move the session under it. Raises
    OSError or Unreadable for a write or a read that failed, with nothing published that a later call would not
    find. The reply."""
    with delivery_lock(project, session):
        if stands is not None:
            alias, thread = stands()
        path = path_of(key)
        _made()
        if os.path.lexists(path):
            raise Exists(key)
        n = _counter_next()
        at = S.now(ms=True)
        event = {"kind": "human", "writer": "%s/press" % S.machine_name_now(), "seq": n, "ts": at, "from": "human",
                 "to": [{"session": session, "alias": alias}], "text": text,
                 "press": {"key": key, "at": press["at"]}}
        r = {"v": V, "key": key, "project": project.id, "session": session, "thread": thread, "at": at,
             "press": {"at": press["at"], "proof": press["proof"]}, "event": event, "taken": look(session),
             "attempts": 0}
        _durable(path, r)
    return r


# ------------------------------------------------------------ what a delivery writes (its caller holds the lock)


def _rewrite(key, change):
    r = read(key)
    if r is None:
        raise Unreadable("no reply of key %s" % key)
    change(r)
    _durable(path_of(key), r)
    return r


def mark(key, route):
    """A hand-over of the reply's text marked, durably, immediately before the write that carries it (G13)."""
    return _rewrite(key, lambda r: r.update(handing={"at": S.now(ms=True), "route": route}))


def unmark(key):
    """The mark taken off: a failure proved nothing reached the session. Nothing written where there is none."""
    r = read(key)
    if r is None or "handing" not in r:
        return r
    return _rewrite(key, lambda r: r.pop("handing", None))


def count_attempt(key):
    """One failed attempt counted, the mark off; the reply with its failure count and clock."""
    def change(r):
        r.pop("handing", None)
        r["attempts"] = int(r.get("attempts") or 0) + 1
        r["firstFailure"] = S.failure_since(r)
    return _rewrite(key, change)


def settle(key, outcome):
    """The reply settled (G15, G14): how, and when; its text and its proof erased (G2). Settled where it is settled
    already: a settlement is once, never written over."""
    def change(r):
        if "settled" in r:
            raise Settled("reply %s was settled %s already" % (key, r["settled"].get("outcome")))
        r.pop("handing", None)
        r["settled"] = {"at": S.now(ms=True), "outcome": outcome}
        r["event"].pop("text", None)
        r["press"].pop("proof", None)
    return _rewrite(key, change)
