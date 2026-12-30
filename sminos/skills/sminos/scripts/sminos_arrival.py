"""sminos_arrival — whether a message written to a session's inbox entered its
conversation, and what is done when it did not.

The engine answers nothing on an inbox socket, and drops a message when 50
peer messages already wait unread, when one sender sends too fast, and with
its process: the queue is memory only. A push is still settled at the
hand-over (sminos.deliver_next), as every older copy on the machine expects;
what follows the hand-over is kept here, one ledger a session,
`$SMINOS_HOME/arrivals/<session>.json`, opened by a push and removed once
nothing in it waits. A session that was pushed nothing since this shipped
has none, so nothing settled before is ever sent again.

**Arrived** is the frame's own head in a row the engine delivers a peer's
message in (sminos._delivered_text). The transcript is read from where it
ended at the first push, by offset, never whole.

**Lost** is only ever said on evidence, never on an absence alone (rows can
be written minutes late). Any of:

- `overtaken`: a message handed over after it (MARGIN later) has arrived. The
  queue is first in, first out, and rows are written in its order: over 41,374
  arrivals on the owner's Mac none came before an earlier one.
- `dropped`: the engine's own "Dropped a peer message" row names its sender,
  and it is the only one of that sender's it can mean, or the first of several
  none of which has a queue row yet (_dropped). The engine takes a message up
  in order, but as late as minutes after it closed the connection (7 seen in a
  session that stood still), so a missing `enqueue` row says nothing by
  itself, and a notice comes as late. Drops of the next minute go without a
  notice of their own: a later arrival proves those.
- `restarted`: another process runs the session than the one that took it.

A message found lost that has not arrived GRACE later (at the next look where its process is gone, whose
transcript grows no more) is owed again: a carried
position of the session's own (sminos.carry_slot) in its delivery record, which
every deliverer sends as it sends any other, ahead of what the same writer
wrote since. At most RESENDS times, then given up, said in daemon.log and as
the outcome `failed`. Nothing is owed again while no process runs the
session: a loss wakes nobody (`waits`).

**Held back.** The last hop (sminos_control) asks `Handover` first: a push is
`held:…`, owed with no attempt counted, while UNREAD_MAX of sminos's messages
wait unread there, while QUEUE_MAX messages of any origin do (a notice that
the queue is full says QUEUE_FULL), and past PACE_MAX pushes at once and one each PACE_S after (the engine's rate limit counts every push of
this machine as one sender's: about 30 at once, then one each 2 s). A lost message holds what its own writer
wrote since, until it is sent again; so does one that may be, for LAG.
A message counts as unread from its hand-over until it arrives. One older than
LAG counts only while the queue's own rows say that something waits, so
neither a drop nobody proved nor an engine that writes no rows holds for good.

**Stuck.** The owner gets one task on the board an episode where the oldest
unread message has waited STUCK_S while the session took STUCK_STEPS model
steps, or STUCK_LONG whatever the session does (one long step, a dialog open:
messages are read between steps). It is withdrawn once nothing has waited
STUCK_S (tell).

**Cut off.** A hand-over is marked before it is made (Handover.mark): an entry `open` here, and the delivery record's
`pushed` with `sent?`, which every copy obeys. Whoever died between the mark and the settlement left the event owed, and
a hand-over again would give the conversation a second copy where the first was written. So the next pass asks `cut_off`
first: it settles one that is in the conversation, or whose write was noted; one that was never written goes again, on a
loss's evidence with the transcript read to its end, once no process runs the session, or once the session is idle QUIET later with all of its transcript
read and this process looking since WATCHED (`never`; the last guards a machine that slept with the message on its
way); until then it is held. With no entry to look with (the check off, no daemon at
the push, an older copy's pass) the mark settles it as uncertain, and nothing sends it again.

All of it is the work of `daemon run`: a push made while none runs is watched and held back by nothing, as before.
The machine's policy turns all of it off (`sminos daemon policy
--check-arrival off`): the ledgers are then removed, and pushes go as before.

Locks: a push holds its project's delivery lock, then the ledger's; the
watcher takes the ledger's alone, or both in that order.
"""

import contextlib
import hashlib
import json
import os
import re
import threading
import time

import sminos as S

UNREAD_MAX = 20         # sminos's messages that may wait unread in a session: well under the engine's 50, which
#                         a session's own subagents fill too
QUEUE_FULL, QUEUE_MAX = 50, 30   # messages of any origin unread at which the engine drops, and at which none is added
PACE_MAX, PACE_S = 25, 2.0    # pushes to one session at once, and the s after which one more goes: the engine's
#                         bucket (30, one each 2 s) less a margin
RESENDS = 3             # times one message is sent again
MARGIN = 5.0            # s between two hand-overs past which the later one's arrival proves the earlier one lost
GRACE = 30.0            # s a loss stands before it is acted on
LAG = 900.0             # s after a hand-over in which the engine may still be about to queue the message, or to drop it
MS = 0.001              # a row's time is cut to the millisecond, on the clock hand-overs are timed by
RESTS = 60.0            # s a session has been idle when nothing waits in it any more
QUIET = WATCHED = LAG   # s after a hand-over that was cut off before an idle session proves that nothing was written: an
#                         engine that stands still takes a message up minutes late. `WATCHED` is on this process's own
#                         clock, which stands still while the machine sleeps
STUCK_S, STUCK_STEPS = 900.0, 3   # s the oldest unread message waits, and the model steps begun meanwhile, before
#                         the owner is told: one long step on a loaded machine is no stuck queue
STUCK_LONG = 3600.0     # s after which the owner is told whatever the session does
KEPT = 14 * 86400.0     # s an entry is kept: a session stopped over a week still gets what its last process lost
WAIT = 3.0              # s a hand-over waits for another one to the same session: the uplink's reader waits on it too
LOOK = 5.0              # s between the watcher's looks while a ledger is open
READ_MAX = 32 << 20     # bytes of a transcript one look reads
BIG = 64 << 20          # a transcript met for the first time past its start is read from its last part only

HEAD_RE = re.compile(r"\[sminos (?:chat (.+?) ([^\s:]+:\d+) from [^\n]*|message from [^\n]* id=([^\s\]]+))\]$")
REQUEST_RE = re.compile(rb'"id":"(msg_[^"]{1,80})"')
STAMP_RE = re.compile(rb'.*"timestamp":"([^"]{1,40})"', re.S)   # the row's own is its last
NOTICE_RE = re.compile(r"Dropped a peer message from @(.*?)(?: \([^()]*\))?: ")   # a long name cut, with a `…`
FULL_WORDS = "too many undelivered peer messages"


class Unread(S.PushHeld):
    """A push held back (Handover): nothing was handed over, the message is owed."""


def on():
    return S.sibling_module("sminos_policy").load().get("check_arrival", False)


def daemon_runs():
    return S.sibling_module("sminos_agent_threads").daemon_runs()


def home():
    return os.path.join(S.root(), "arrivals")


def _path(session, ext=".json"):
    return os.path.join(home(), S.reader_key(session) + ext)


def sessions():
    """The sessions with a ledger."""
    try:
        return sorted(n[:-5] for n in os.listdir(home()) if n.endswith(".json"))
    except OSError:
        return []


def _empty():
    return {"v": 1, "at": None, "sent": [], "again": {}, "held": {}, "pace": None, "notices": [], "requests": [],
            "queue": "", "left": [], "proc": "", "since": 0.0, "told": None, "came": {}}


def load(session):
    """The session's ledger, an empty one for none or for one that does not read (what it watched is then settled
    as it was before there was a ledger)."""
    try:
        d = S.json_at(_path(session))
    except (OSError, ValueError):
        d = None
    out = _empty()
    if isinstance(d, dict) and d.get("v") == 1:
        out.update((k, d[k]) for k in out if k in d)
        out["sent"] = sorted(out["sent"] + d.get("open", []), key=lambda x: x["t0"])
        if "queue" not in d:   # 1.143 to 1.144.2 kept a number, which could run short
            out["queue"] = "m" * len([x for x in out["sent"] if x.get("in")])
        if "notices" not in d:   # a copy of 1.143 to 1.145.0 kept it last, and may have read any entry's queue row
            for x in out["sent"]:
                x.setdefault("row", 0.0)
    return out


def _save(session, led, durable=False):
    """Written while anything in it waits, else removed."""
    now = time.time()
    led["pace"] = [_paced(led, now), now] if _paced(led, now) else None
    if led["sent"] or led["held"] or led["again"] or led["told"] or led["pace"] or led["came"] or _full(led):
        # `full`, and `in` in the entries: what a copy of 1.143 to 1.145.0, which a session keeps until it is restarted,
        # holds its own pushes back by. `open`: the hand-overs not known to have been made, apart from the others,
        # since a copy before 1.160.0 would send one again as lost; it drops them, and the mark alone then stands.
        S.write_json(_path(session), dict(led, full=now if _full(led) else 0.0,
                                          sent=[x for x in led["sent"] if "open" not in x],
                                          open=[x for x in led["sent"] if "open" in x]), durable=durable)
    else:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(_path(session))


def _paced(led, now):
    """How much of PACE_MAX the last pushes still take."""
    n, at = led["pace"] or (0.0, now)
    return max(0.0, n - max(0.0, now - at) / PACE_S)


def _lock(session, wait):
    os.makedirs(home(), mode=0o700, exist_ok=True)
    return S.flocked(_path(session, ".lock"), lock_until=time.time() + wait)


def key_of(pid, e):
    return "%s %s %d" % (pid, e["writer"], e["seq"])


def copy_note(session, pid, e):
    """What a resend's frame ends with, "" for an event sent for the first time. Each differs from the last,
    so the engine never takes one for a repeat of its sender's previous message."""
    got = load(session)["again"].get(key_of(pid, e))
    return "" if got is None else \
        "[sminos] Sent again (copy %d): the last one never reached this conversation; possibly repeated." % (got[0] + 1)


def head_of(text):
    """What tells a frame's row: its first line's reference, or its message id."""
    m = HEAD_RE.match(text.partition("\n")[0])
    return None if m is None else "id=" + m.group(3) if m.group(3) else "%s %s" % (m.group(1), m.group(2))


def _print(text):
    """What tells two frames of one head apart (each stream of a writer numbers its own events): the text's length
    and hash, as the engine is given it."""
    text = S.CLOSING_TAG_RE.sub("<\\\\", text)
    return [len(text), hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()]


def took_up(peer):
    """When the process took the session up: one the engine kept spare is older than that (`sessionSince`)."""
    return max(S.process_started(peer) or 0.0, (peer.get("sessionSince") or 0) / 1000.0)


def _in_process(led, peer):
    """The ledger told which process runs the session now: another one starts with an empty queue, and the rows the
    last one left say nothing of it (`since`)."""
    if peer is not None and led["proc"] != proc_of(peer):
        led.update(proc=proc_of(peer), since=took_up(peer), queue="", left=[], notices=[])


def proc_of(peer):
    return "%s/%s" % (peer.get("pid"), peer.get("procStart") or peer.get("startedAt") or "") if peer else ""


# ------------------------------------------------------------------ reading a transcript


def _start(session, led):
    """The ledger's place set at the transcript's end, for a ledger that watched nothing yet."""
    path = S.transcript_now(session)
    try:
        st = os.stat(path) if path else None
    except OSError:
        st = None
    led["at"] = [st.st_dev, st.st_ino, st.st_size] if st else None
    led["queue"], led["requests"] = "", []


def look(session, led):
    """The rows the transcript gained since the last look, taken into the ledger. (whether the ledger changed,
    whether the file was read to its end)."""
    path = S.transcript_now(session)
    if not path:
        return False, False
    try:
        with open(path, "rb") as f:
            st = os.fstat(f.fileno())
            at = led["at"]
            if at is None or list(at[:2]) != [st.st_dev, st.st_ino] or st.st_size < at[2]:
                at = [st.st_dev, st.st_ino, 0 if st.st_size < BIG else st.st_size - READ_MAX]
                if at[2]:
                    for x in led["sent"]:   # its row may stand in what is passed over: never said lost
                        x["blind"] = True
                        x.pop("lost", None)
            if st.st_size == at[2]:
                return False, True
            f.seek(at[2])
            block = f.read(min(READ_MAX, st.st_size - at[2]))
    except OSError:
        return False, False
    end = block.rfind(b"\n") + 1
    if not end and len(block) == READ_MAX:
        end = len(block)   # one line longer than a look: passed over
    for line in block[:end].split(b"\n"):
        _take(led, line)
    led["at"] = [at[0], at[1], at[2] + end]
    _tell_came(session, led)
    return True, at[2] + len(block) >= st.st_size


def _tell_came(session, led):
    """What entered the conversation, noted for its sender (sminos_fate), each once."""
    for key, came in led["came"].items():
        if len(came) > 3 and came[2] is not None:
            _fate(session, key, came[2], "entered", at=came[3])
            came[2] = None


def _fate(session, key, n, step, why="", at=None):
    """`n`: the session's place in the message's `to` (sminos_fate.place), None for one with no fate to tell."""
    pid, writer, seq = key.split(" ")
    p = S.known_project(pid) if n is not None else None
    if p is not None:
        fm = S.fate_module()
        fm.note_at(p, session, writer, int(seq), n, step, why, at and fm.iso(at))


def _take(led, line):
    if b'"queue-operation"' in line[:60]:
        row = S._record(line) or {}
        _operation(led, row, S._ts_epoch(row.get("timestamp")))
    elif b'"assistant"' in line and b'"isSidechain":true' not in line:
        m = REQUEST_RE.search(line)
        if m and led["sent"]:
            rid = m.group(1).decode("ascii", "replace")
            if all(rid != r[0] for r in led["requests"]):
                at = STAMP_RE.match(line)
                led["requests"] = (led["requests"] + [
                    [rid, at and S._ts_epoch(at.group(1).decode("ascii", "replace")) or time.time()]])[-50:]
    elif b"Dropped a peer message" in line and b'"informational"' in line:
        row = S._record(line) or {}
        said, ts = row.get("content"), S._ts_epoch(row.get("timestamp"))
        if row.get("type") == "system" and ts and isinstance(said, str) and said.startswith("Dropped a peer message"):
            name = NOTICE_RE.match(said)
            if name and ts >= led["since"]:
                led["notices"] = (led["notices"] + [[ts, name.group(1)]])[-50:]
            if FULL_WORDS in said and ts >= led["since"] and any(x["t0"] - MS <= ts for x in led["sent"]):
                # The notice's row may come after those of what left the queue since, which `left` has from the first
                # push on: an older notice may be of a queue read long ago.
                n = QUEUE_FULL - len([t for t in led["left"] if t > ts]) - led["queue"].count("m")
                led["queue"] = "m" * n + led["queue"]
    elif b"[sminos " in line and (b'"peer"' in line or b'"plugin"' in line):
        text = S._delivered_text(S._record(line) or {})
        head = head_of(text)
        if head:
            _arrived(led, head, text, S._ts_epoch((S._record(line) or {}).get("timestamp")))


def _operation(led, row, ts):
    """A row of the queue's own log: what it holds, and the first `enqueue` that could be of each push.
    `queue` is what waits, in order: `m` a message or prompt, `t` a task's notice. A row that says what it takes out
    takes the first of that kind, so a notice queued before the ledger began takes no message's place."""
    if not ts:
        return
    task = str(row.get("content") or "").startswith("<task-notification")
    mine = ts >= led["since"]   # a row of the process that runs it now
    if row.get("operation") != "enqueue":
        kind = "" if row.get("content") is None else "t" if task else "m"   # "" for the first of either
        if mine and not task:
            led["left"] = (led["left"] + [ts])[-QUEUE_FULL:]
        if mine and kind in led["queue"]:
            led["queue"] = led["queue"].replace(kind, "", 1) if kind else led["queue"][1:]
        return
    if mine:
        led["queue"] = (led["queue"] + ("t" if task else "m"))[-500:]
    if not task:
        may = [x for x in led["sent"] if x["t0"] - MS <= ts]
        for x in may:
            x.setdefault("row", ts)
        for x in [x for x in may if "in" not in x][:1]:
            x["in"] = ts   # for older copies (_save)


def _arrived(led, head, text, at=None):
    same = [x for x in led["sent"] if x["head"] == head]
    if not same:
        return
    exact = next((x for x in same if _print(text[:x["print"][0]]) == x["print"]), None)
    got = exact or same[0]
    for x in [x for x in led["sent"] if x["t0"] == got["t0"]]:
        led["sent"].remove(x)
        led["again"].pop(x["key"], None)
        led["came"][x["key"]] = [time.time(), x.get("thread"), x.get("n"), at]
    if exact is None:
        return   # another stream's of the same head, or a text the engine changed: it proves nothing of the others
    for x in led["sent"]:
        if x["t1"] + MARGIN < got["t0"] and not x.get("blind"):
            _prove(x, "overtaken", time.time())


# ------------------------------------------------------------------ what the ledger says


def _prove(x, why, now):
    """An entry said lost, from its first proof on. A notice's word (`dropped`), which later rows can take back, gives
    way to a proof that stands."""
    if x.get("lost", ["", "dropped"])[1] == "dropped":
        x["lost"] = [x["lost"][0] if "lost" in x else now, why]


def judge(led, peer, now):
    """Marks what the ledger proves lost. `peer`: the process that runs the session, or None."""
    proc, since = proc_of(peer), took_up(peer) if peer else 0.0
    for x in led["sent"]:
        if proc and x["proc"] != proc and since > x["t0"] and not x.get("blind"):
            _prove(x, "restarted", now)
        elif x.get("lost", ["", ""])[1] == "dropped" and x.get("notice") and x["notice"] not in led["notices"]:
            led["notices"].append(x["notice"])   # an older copy's save leaves the ledger's own list out
    led["notices"] = sorted(n for n in led["notices"] if any(_meant(n, x) for x in led["sent"]))
    dropped = _dropped(led)
    for x in led["sent"]:
        if x["key"] in dropped:
            _prove(x, "dropped", now)
            x["notice"] = dropped[x["key"]]
        elif x.get("lost", ["", ""])[1] == "dropped":
            del x["lost"]   # a row read since leaves it open again


def _meant(notice, x):
    """Whether a drop notice can mean the entry: its sender's name (None: noted by a copy of 1.143 to 1.145.0, which
    kept none), and a time at which the engine may have taken the entry up."""
    ts, name = notice
    mine = x.get("name")
    return x["t0"] - MS <= ts <= x["t0"] + LAG and (
        mine is None or name == mine or name.endswith("…") and mine.startswith(name[:-1]))


def _dropped(led):
    """The entries the drop notices are of, each key with its notice. A notice is one hand-over of its sender's (all
    the entries of one `t0`), so where several may be meant it says which only while none of them has a queue row: the
    first, since they are taken up in order."""
    out = {}
    for notice in led["notices"]:
        may = [x for x in led["sent"] if _meant(notice, x) and x["key"] not in out]
        if any(x.get("blind") or x.get("name") is None or x.get("lost", ["", "dropped"])[1] != "dropped" for x in may):
            continue   # whose it is cannot be told, or another proof found that one already
        if may and (len({x["t0"] for x in may}) == 1 or all(x.get("row", float("inf")) > notice[0] for x in may)):
            out.update((x["key"], notice) for x in may if x["t0"] == may[0]["t0"])
    return out


def _spend(led, x):
    """An entry taken off as lost: the notice that was of it says nothing of another."""
    notice = x.get("notice") or next((n for n in led["notices"] if _meant(n, x)), None)
    if notice in led["notices"]:
        led["notices"].remove(notice)


def _full(led):
    return led["queue"].count("m") >= QUEUE_MAX


def _idle(peer, now):
    """Whether the session has sat idle for RESTS: nothing waits in it, whatever the ledger made of its rows."""
    return peer.get("status") == "idle" and now - (peer.get("statusUpdatedAt") or 0) / 1000.0 > RESTS


def unread(led, peer, now):
    """The entries that wait unread in the process, oldest first: each handed over within LAG, whose queue row may be
    to come, and of the older ones no more than the queue holds."""
    if peer is None or _idle(peer, now):
        return []
    mine = [x for x in led["sent"] if x["proc"] == proc_of(peer) and "lost" not in x and "open" not in x]
    old = [x for x in mine if now - x["t1"] >= LAG]
    old = old[len(old) - min(len(old), led["queue"].count("m")):]
    return old + [x for x in mine if now - x["t1"] < LAG]


def waiting(session, peer):
    """Whether a message handed over to the process may still be on its way in, its queue row written or not. Of a
    machine that watches none (`on`) nothing is known. A session that has long sat idle is no answer for one handed over
    since (_idle)."""
    if peer is None or not os.path.exists(_path(session)):
        return False
    led, now = load(session), time.time()
    return bool(unread(led, peer, now)) or any(
        x["proc"] == proc_of(peer) and "lost" not in x and now - x["t1"] < LAG for x in led["sent"])


def refusal(led, peer, now, mine=None):
    """Why no push goes to the session now, or "". `mine`: (project id, writer) of the push."""
    n = len(unread(led, peer, now))
    if n >= UNREAD_MAX:
        return "%d messages wait unread in it; this one is sent as it reads them" % n
    before = [x for x in led["sent"] if (x["project"], x["writer"]) == mine]
    if any("lost" in x for x in before):
        return "an earlier message to it was lost, and is sent again first"
    if any(_meant(n, x) and now <= n[0] + LAG for n in led["notices"] for x in before):
        return "an earlier message to it may have been dropped; this one follows once that is known"
    if _full(led) and peer is not None and not _idle(peer, now):
        return "its queue of unread messages is nearly full; this one is sent as it reads them"
    if _paced(led, now) > PACE_MAX - 1:
        return "%d messages just went to it; this one follows shortly" % PACE_MAX
    return ""


# ------------------------------------------------------------------ the last hop


class Handover:
    """`with Handover(...) as h: h.ack = send_frame(...)`: a peer frame's write to an inbox, held back
    (Unread) or noted in the session's ledger. Under the ledger's lock, so pushes to one session are handed over one
    after the other. Nothing of its own that fails stops a push."""

    def __init__(self, session, peer, project, events, text, thread=None, sender="", home=None):
        self.home = home   # the project whose delivery record holds the events; None: none to mark
        self.marked = False
        self.session, self.peer, self.events, self.thread = session, peer, events, thread
        self.pid = str(getattr(project, "id", project) or "")
        self.head, self.print, self.name = head_of(text), _print(text), S.envelope_name(sender)
        self.ack, self.led, self.locked = False, None, contextlib.ExitStack()
        self.markable = bool(events and self.pid and self.head) and not any(S.reply_event(e) for e in events)
        # One to a subagent that comes here goes to the main loop in its place: marked, and not looked for.
        self.watched = self.markable and not any(S.agent_of(e, session) for e in events)

    def __enter__(self):
        try:
            if self.watched and on() and daemon_runs():
                self.locked.enter_context(_lock(self.session, WAIT))
                self.led = load(self.session)
        except S.LockBusy:
            raise Unread("another message is being handed to it") from None
        except Exception as e:  # noqa: BLE001 — a push goes as it did before there was a ledger
            S.daemon_log("arrival: the ledger of %s could not be opened: %r" % (self.session, e))
        self.t0 = time.time()
        if self.led is None:
            return self
        why = ""
        try:
            led = self.led
            _in_process(led, self.peer)
            if led["at"] is not None or led["sent"]:   # none yet: a transcript that began since its first push
                look(self.session, led)
            else:
                _start(self.session, led)
            judge(led, self.peer, self.t0)
            why = refusal(led, self.peer, self.t0, (self.pid, self.events[0]["writer"]))
            if why:
                led["held"][self.pid] = self.t0
                _save(self.session, led)
        except Exception as e:  # noqa: BLE001
            S.daemon_log("arrival: the ledger of %s could not be read: %r" % (self.session, e))
        if why:
            self.locked.close()
            raise Unread(why)
        return self

    def bound(self, peer):
        """The peer to write to: marked, then bound to its session afresh where this waited, read or wrote
        (S.bound_peer), since a `/clear` meanwhile gives the same pid and socket to another session."""
        self.t0 = time.time()
        self.mark()
        if self.led is not None or self.marked:
            peer = self.peer = S.bound_peer(peer, self.session)
        return peer

    def mark(self):
        """That this hand-over is about to be made, kept before the write, both durably: the ledger's entry, then the
        delivery record's mark (a batch's first event holds the rest of it back). In that order, since the mark with
        no entry reads as a push that nothing can look for. One that cannot be marked is not made: interrupted, it
        would be made twice."""
        if not self.markable or self.home is None:
            return
        try:
            if self.led is not None:
                self.note(done=False)
        except Exception as e:  # noqa: BLE001 — a ledger that cannot be kept holds no message; the mark stops a second
            S.daemon_log("arrival: a push to %s could not be opened: %r" % (self.session, e))
        e = self.events[0]
        try:
            S.delivered_handoff(self.home, self.thread or self.session, S.position(e), e["seq"])
        except (S.PositionsUnread, S.DeliveryUnreadable):
            raise
        except (OSError, ValueError) as err:
            raise S.SendFailed("before", "its hand-over could not be marked: %s" % err)
        self.marked = True

    def unmark(self):
        """Nothing was written: owed as it was. The mark goes first: alone, it would settle a message nobody got."""
        if self.marked:
            e = self.events[0]
            S.delivered_handoff_clear(self.home, self.thread or self.session, S.position(e), e["seq"])
        if self.led is not None:
            keys = {key_of(self.pid, e) for e in self.events}
            self.led["sent"] = [x for x in self.led["sent"] if not (x["key"] in keys and "open" in x)]
            _save(self.session, self.led)

    def __exit__(self, kind, err, _tb):
        try:
            if err is not None and getattr(err, "phase", "") == "before":
                self.unmark()
            elif self.led is not None and (err is None or getattr(err, "phase", "") == "after"):
                self.note()
        except Exception as e:  # noqa: BLE001
            S.daemon_log("arrival: a push to %s could not be noted: %r" % (self.session, e))
        finally:
            self.locked.close()
        return False

    def note(self, done=True):
        led, now = self.led, time.time()
        for e in self.events:   # one frame may carry several of a writer's: its first line is the head of them all
            key = key_of(self.pid, e)
            led["sent"] = [x for x in led["sent"] if x["key"] != key]
            led["sent"].append({"key": key, "project": self.pid, "writer": e["writer"], "seq": e["seq"],
                                "source": S.recipient(e, self.session), "thread": self.thread,
                                "n": S.fate_module().place(e, self.session),
                                "head": self.head, "print": self.print, "name": self.name,
                                "t0": self.t0, "t1": now, "ack": bool(self.ack), "proc": proc_of(self.peer),
                                "copy": (led["again"].get(key) or [0])[0] + 1, **({} if done else {"open": True})})
        if done:
            led["pace"] = [_paced(led, now) + 1, now]
        _save(self.session, led, durable=not done)


# ------------------------------------------------------------------ a hand-over that was cut off

CUT_OFF = "its hand-over was interrupted, and whether it reached the session is being looked at"
_LOOKED = {}   # (session, what was handed over) → when this process first looked for it, on the monotonic clock


def watched(session, what):
    """Whether this process has looked for it for WATCHED."""
    return time.monotonic() - _LOOKED.setdefault((session, what), time.monotonic()) >= WATCHED


def quiet(peer, t0, now):
    """Whether the process sits idle QUIET after a hand-over at `t0`: its queue holds nothing."""
    return _idle(peer, now) and now - t0 > QUIET


def _stands(x, now):
    """Whether what an entry was found lost by is acted on now: a drop's word may be taken back by rows to come."""
    return "lost" in x and (x["lost"][1] in ("restarted", "never") or now - x["lost"][0] >= GRACE)


def _registered(pid):
    """(the project, whether one may be registered under `pid`): one whose registration cannot be read may be."""
    try:
        p = S.known_project_strictly(pid)
    except S.PositionsUnread:
        return None, True
    return p, p is not None


def _owed(session, x):
    """Whether an entry's event is still owed at the place it was handed over from (read with no lock)."""
    p, there = _registered(x["project"])
    if p is None:
        return there
    record = S.delivered_load(p, x.get("thread") or session)
    slot = S._delivery(record, S.carry_slot(x["source"], x))
    return slot["pending"] == x["seq"] or x["seq"] > max(slot["settled"], S._delivery(record, x["writer"])["settled"])


def cut_off(project, session, e, thread=None, noted=None):
    """What to make of an owed event that may have been handed over by a pass that never settled it. None: no sign of
    one, it goes as any other. A push's word: settle it on that. `held:…`: not known yet, owed. "again": it never reached
    the session, its mark is gone, it goes now. `noted`: the outcome the delivery record's mark names. The caller holds
    the delivery lock."""
    if noted not in (None, "sent?") or not os.path.exists(_path(session)):
        return noted
    key = key_of(project.id, e)
    peer = S.peer_for_session(session)
    with _lock(session, WAIT):
        led = load(session)
        whole = False
        if any(x["key"] == key and "open" in x for x in led["sent"]):
            _in_process(led, peer)
            whole = look(session, led)[1]
            judge(led, peer, time.time())
            _save(session, led)
        if (led["came"].get(key) or [0, ""])[1] == thread:
            return "sent"
        x = next((x for x in led["sent"] if x["key"] == key and x.get("thread") == thread), None)
        if x is None:
            return noted
        if "open" not in x:
            return "sent" if noted is None or x["ack"] else noted   # the write was made and noted: watched from here on
        if x.get("blind"):
            return "sent?"   # its row may stand in what was passed over
        if not whole or not (_stands(x, time.time()) or peer is None and S.absent_now(session)):
            return "held:%s" % CUT_OFF
        if noted is not None:   # before its evidence goes: the mark alone would settle it as uncertain
            S.delivered_handoff_clear(project, thread or session, S.position(e), e["seq"])
        # The other messages of the same frame never reached it either: owed as they were, and in the way of none.
        for y in [y for y in led["sent"] if y is x or "open" in y and all(
                y.get(k) == x.get(k) for k in ("t0", "project", "writer", "thread", "print"))]:
            led["sent"].remove(y)
            _spend(led, y)
            _LOOKED.pop((session, y["key"]), None)
        _save(session, led)
    S.daemon_log("arrival: the hand-over of %s (%s) to %s was interrupted before it reached the session: handed over now" % (
        S.event_ref(e), project.name, session))
    return "again"


def _settled(session, key, thread):
    """Whether what came is settled in its delivery record (read with no lock: a settlement only grows)."""
    pid, writer, seq = key.split(" ")
    p, there = _registered(pid)
    if p is None:
        return not there
    return int(seq) <= S._delivery(S.delivered_load(p, thread or session), writer)["settled"]


# ------------------------------------------------------------------ the watcher


def owe_again(session, x):
    """An entry found lost taken off the ledger: owed again (its carried position opened in the delivery record),
    given up, or no longer this session's to be sent."""
    p = S.known_project_strictly(x["project"])   # PositionsUnread for one that does not read: the next look
    if p is None:
        with _lock(session, 2.0):
            led = load(session)
            led["sent"] = [y for y in led["sent"] if y["key"] != x["key"]]
            _save(session, led)
        return
    key = x["thread"] or session
    e = {"writer": x["writer"], "seq": x["seq"]}
    with S.flocked(S.project_path(p, "delivered", S.reader_key(key) + ".lock"), lock_until=time.time() + 2.0), \
            _lock(session, 2.0):
        led = load(session)
        now = next((y for y in led["sent"] if y["key"] == x["key"] and y["t0"] == x["t0"]), None)
        if now is None or "lost" not in now:
            return   # it arrived, or was sent again, meanwhile
        record = S._writable(p, key)
        w, slot = S._delivery(record, x["writer"]), S.carry_slot(x["source"], e)
        if any((at.get("pushed") or [None])[0] == x["seq"] for at in (w, S._delivery(record, slot))):
            return   # its hand-over is noted and not settled yet (its outcome not recorded): opened again after that
        led["sent"].remove(now)
        _spend(led, now)
        settled = x["seq"] <= w["settled"] if x["source"] == session else \
            x["seq"] <= max(w["settled"], S._delivery(record, slot)["settled"])
        unread = []
        member = x["thread"] is not None or S.latest_membership(S._own_events(p, session, unread=unread)) == "joined"
        if not member and unread:
            raise S.PositionsUnread("the session's membership in %s cannot be read" % p.name)
        if S.moving_to(session) or not member \
                or x["thread"] is not None and not S.thread_owed(session) or x["seq"] in w.get("revoked", ()):
            pass   # a fork carries it (sminos_handoff), or it is owed here no more
        elif x["copy"] > RESENDS:
            led["again"].pop(x["key"], None)
            S.daemon_log("arrival: %s (%s) to %s was lost %d times (%s): given up" % (
                S.event_ref(e), p.name, session, x["copy"], now["lost"][1]))
            _fate(session, x["key"], x.get("n"), "undelivered", "lost")
            _failed(p, session, x)
        elif settled:
            if S._delivery(record, slot)["pending"] is None:
                record[slot] = S._entry(0, x["seq"])
                S._delivered_write(p, key, record, durable=True)
            led["again"][x["key"]] = [x["copy"], time.time()]
            _fate(session, x["key"], x.get("n"), "there")
            S.daemon_log("arrival: %s (%s) never reached %s (%s): sent again" % (
                S.event_ref(e), p.name, session, now["lost"][1]))
        _save(session, led)


def waits(session, pid, e):
    """Whether the event is one sent again (its copies counted in the ledger), which wakes no stopped session: it was
    handed to a process that ran, and goes to the next one there is."""
    return key_of(pid, e) in load(session)["again"]


def none_wakes(session, pid, events):
    """Whether no event of these is one a stopped session is woken for: each sent again, or for the live alone."""
    events = [e for e in events if not e.get("wake")]
    again = load(session)["again"] if events else {}
    return all(key_of(pid, e) in again for e in events)


def _failed(p, session, x):
    """A message given up on: the outcome its sender's machine is told, as for a push that failed, and
    this machine's person where it was theirs."""
    why = "the session never took it in, after %d copies" % x["copy"]
    e = next((e for e in S.log_read(p) if (e["writer"], e["seq"]) == (x["writer"], x["seq"])), None)
    if e is not None:
        S.sibling_module("sminos_undelivered").note_event(p, e, session, "failed", why)
    if p.hub is None or S.is_channel_id(p.id):
        return
    e = {"writer": x["writer"], "seq": x["seq"]}
    if S.sibling_module("sminos_policy").outside_origin(e):
        S.sibling_module("sminos_outcomes").Outbox(p).record(
            e, x["source"], "failed", why)


def _ended(session, led):
    """What the last process of a session that ended had not taken in, its conversation read to its end: not delivered,
    and not again if the session returns, as what was still owed to it is settled (sminos_outcomes.settle_ended)."""
    ended = {}
    for x in [x for x in led["sent"] if "open" not in x and not x.get("blind") and x.get("n") is not None]:
        pid = x["project"]
        if pid not in ended:
            p = None if S.is_channel_id(pid) or S.moving_to(session) else S.known_project(pid)
            unread = []
            word = S.latest_membership(S._own_events(p, session, unread=unread)) if p is not None else "joined"
            ended[pid] = word not in (None, "joined") and not unread and S.absent_now(session)
        if ended[pid]:
            _fate(session, x["key"], x["n"], "undelivered", "ended")
            led["sent"].remove(x)


def _still_owed(session, key):
    """Whether a message owed again still is: its carried position open."""
    pid, writer, seq = key.split(" ")
    p, there = _registered(pid)
    if p is None:
        return there
    t = S.threads_module().current_record(session) if S.is_channel_id(pid) else None
    record = S.delivered_load(p, t["thread"] if t else session)
    return any((w, n) == (writer, int(seq)) for w, n in S.carried_entries(record))


def visit(session, now=None):
    """One look at a session's ledger: (the ids of the projects to deliver again, whether it is still open)."""
    now = time.time() if now is None else now
    if S.marker_module().silent(session):
        return set(), False   # its process is gone for good: its move settles what it had not read (sminos_home)
    if S.continued_in(session):
        # What waited here goes to the job it went on in, by the hand-off's own notes.
        with _lock(session, 0.5):
            told = load(session)["told"]
            with contextlib.suppress(FileNotFoundError):
                os.unlink(_path(session))
        untell(session, told)
        return set(), False
    peer = S.peer_for_session(session)
    with _lock(session, 0.5):
        led = load(session)
        was = json.dumps(led, sort_keys=True)
        _in_process(led, peer)
        if peer is None and not led["sent"] and not led["again"]:
            led["queue"] = ""
        whole = look(session, led)[1] if led["sent"] or led["at"] is not None else True
        if peer is not None and _idle(peer, now):
            led["queue"] = ""
        judge(led, peer, now)
        for x in [x for x in led["sent"] if "open" in x and "lost" not in x and not x.get("blind")]:
            if watched(session, x["key"]) and whole and peer is not None and quiet(peer, x["t0"], now):
                _prove(x, "never", now)
        for x in [x for x in led["sent"] if "open" in x and not _owed(session, x)]:
            # An older copy's pass found the mark alone and settled it as uncertain: nothing is sent again, and it
            # holds nothing else back.
            led["sent"].remove(x)
            _spend(led, x)
            _fate(session, x["key"], x.get("n"), "unknown")
        led["came"] = {k: v for k, v in led["came"].items() if now - v[0] < KEPT and not _settled(session, k, v[1])}
        led["sent"] = [x for x in led["sent"] if now - x["t1"] < KEPT]
        led["again"] = {k: v for k, v in led["again"].items() if now - v[1] < KEPT or _still_owed(session, k)}
        again = set()
        if led["held"] and (peer is None or not refusal(led, peer, now)):
            again, led["held"] = set(led["held"]), {}
        ripe = [dict(x) for x in led["sent"]
                if "open" not in x and _stands(x, now)] \
            if whole and peer is not None else []
        cut = {x["project"] for x in led["sent"] if "open" in x and _stands(x, now)} if whole else set()   # goes now
        if peer is None and whole and led["sent"]:
            _ended(session, led)
        waits, told = stuck(led, peer, now), led["told"]
        tells = bool(waits) and not told and held_up(led, waits, now)
        if tells:
            led["told"] = {"task": "", "at": now}
        elif told and not waits:
            led["told"] = None
        if json.dumps(led, sort_keys=True) != was:
            _save(session, led)
        elif not led["sent"] and not led["again"]:
            _save(session, led)   # nothing waits: removed once its pace is past
        left = peer is not None and os.path.exists(_path(session))   # one no process runs waits for a pass
    if tells:
        tell(session, led, waits, now, peer.get("status"))
    elif told and not waits:
        untell(session, told)
    for x in sorted(ripe, key=lambda x: x["t0"]):
        try:
            owe_again(session, x)
            again.add(x["project"])
        except S.LockBusy:
            pass   # a pass runs for the recipient: the next look
        except (OSError, S.PositionsUnread) as e:
            S.daemon_log("arrival: %s's lost message %s waits: %r" % (session[:8], x["key"], e))
    return again | cut, left or bool(ripe)


def visit_all():
    """Every open ledger once: (the projects to deliver again, whether any is still open). Off by policy: every
    ledger removed, but for what is owed again already (its carried positions are found by it: delivery_addressees)."""
    again, left = set(), False
    if not on():
        for sid in sessions():
            with contextlib.suppress(S.LockBusy, OSError), _lock(sid, 0.5):
                was = load(sid)
                again |= set(was["held"])
                led = dict(_empty(), again={k: v for k, v in was["again"].items() if _still_owed(sid, k)})
                _save(sid, led)
                untell(sid, was["told"])
        return again, False   # looked at again at each pass, for what is owed still
    for sid in sessions():
        try:
            pids, still = visit(sid)
            again |= pids
            left |= still
        except S.LockBusy:
            left = True
        except Exception as e:  # noqa: BLE001 — one session's ledger is no other's
            left = True
            S.daemon_log("arrival: the look at %s failed: %r" % (sid[:8], e))
    return again, left


class Watch:
    """`daemon run`'s watcher: visit_all on a thread of its own while a ledger is open, its answer posted to the
    loop (`("arrivals", projects)`), which runs their delivery. Kicked by a delivery and by every pass."""

    def __init__(self, loop):
        self.loop = loop
        self.thread = None

    def kick(self):
        """On the loop's thread."""
        if (self.thread is None or not self.thread.is_alive()) and sessions():
            self.thread = threading.Thread(target=self._run, name="arrivals", daemon=True)
            self.thread.start()

    def _run(self):
        again, left = set(), True
        try:
            again, left = visit_all()
        except Exception as e:  # noqa: BLE001
            S.daemon_log("arrival: the watcher's look failed: %r" % (e,))
        self.loop.post(("arrivals", again, left))


# ------------------------------------------------------------------ a queue nobody empties


def stuck(led, peer, now):
    """What waits unread, oldest first, where the oldest has waited STUCK_S; else nothing."""
    waits = unread(led, peer, now)
    return waits if waits and now - waits[0]["t1"] >= STUCK_S else []


def _steps(led, x):
    """The model steps the session began since the entry was handed over."""
    return len([1 for r in led["requests"] if r[1] > x["t1"]])


def held_up(led, waits, now):
    """Whether what waits is a queue that is held rather than a step that is long."""
    return now - waits[0]["t1"] >= STUCK_LONG or _steps(led, waits[0]) >= STUCK_STEPS


def tell(session, led, waits, now, status):
    """The owner's one task an episode (visit): made once (held_up), withdrawn once nothing has waited STUCK_S. The
    board's own lock is not waited for under the ledger's."""
    alias, project = _named(session)
    held = _held_count(session, led)
    n = len(waits)
    since = time.strftime("%H:%M", time.localtime(waits[0]["t1"]))
    steps = _steps(led, waits[0])
    cause = ("It has gone on working since (%d steps) without reading them, so something holds its queue: most "
             "often a prompt of yours that is still queued there." % steps if steps >= STUCK_STEPS else
             "It waits for you: a question or a permission prompt is open in its tab, and nothing is read until that is "
             "answered." if status == "waiting" else
             "Its current step has run all that time, and messages are read between steps.")
    body = ("**%s**%s has not read %d message%s other sessions sent it, the oldest since %s.%s\n\n%s\n\n"
            "In that session's tab:\n\n"
            "1. If a prompt of yours is queued there, press **↑**: it comes back to your input line, and what waited "
            "behind it is read.\n"
            "2. Otherwise **Esc** ends the turn, and the messages are read next.\n\n"
            "Nothing is lost if you leave it. This task goes away by itself once they are read. (session `%s`)") % (
        alias, " (%s)" % project if project else "", n, "" if n == 1 else "s", since,
        " sminos holds back %d more until it reads these." % held if held else "", cause, session[:8])
    title = "%s has not read its messages since %s" % (alias[:60], since)
    try:
        tid = S.sibling_module("sminos_tasks").assign_for(session, "needed", title, body)
    except Exception as e:  # noqa: BLE001 — the board full, or its lock not had: said, never tried again this episode
        S.daemon_log("arrival: the owner could not be told that %s reads nothing: %s" % (session[:8], e))
        return
    try:
        with _lock(session, WAIT):
            led = load(session)
            if led["told"]:
                led["told"]["task"] = tid
                _save(session, led)
                return
    except (S.LockBusy, OSError):
        pass
    untell(session, {"task": tid})   # nowhere to be found again: not left open


def untell(session, told):
    tid = (told or {}).get("task")
    if tid:
        try:
            S.sibling_module("sminos_tasks").withdraw_for(session, tid, "The messages were read.")
        except Exception as e:  # noqa: BLE001 — the owner closed it first, most often
            S.daemon_log("arrival: task %s was not withdrawn: %s" % (tid, e))


def _named(session):
    p = S.member_project_now(session)
    row = S.member_row(p, session) if p is not None else None
    return (row.alias if row is not None and row.alias else session[:8]), (p.name if p is not None else "")


def _held_count(session, led):
    n = 0
    for pid in led["held"]:
        p = S.known_project(pid)
        if p is not None and not S.is_channel_id(pid):
            n += len(S._owed(S.log_read(p), session, S.delivered_load(p, session)))
    return n
