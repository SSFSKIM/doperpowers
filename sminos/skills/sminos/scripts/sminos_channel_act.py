"""`sminos channel act`: the door through which the owner's channel acts arrive from a surface that is no terminal
(FV3's execution document, docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, §1, §2, K6 to K10;
the composite's D12 and contract V4). One JSON line an act on standard input, one verdict line each on standard
output, each key applied once through sminos_doors' ledger, as the person at this machine (no session).

    cmd(a)                  the verb: `--set`, or the lines read and served
    check_line(obj, where)  §1's line, or the call's refusal (exit 2)
    plan(line), apply(line, intent, again)    the acts, for sminos_doors.serve

The acts:

- `add`, `remove`: intent {"request": <id>}. The apply looks first for the request of that id this machine
  appended in the channel (sminos_channels.find_request); found, its verdict is read from what became of it
  (request_fate) and nothing is written. Only a proven absence goes on to the verb's checks as they stand now (the
  capability, the carried log for an add, the thread, the line's `session`) and to `place` under the id, then the
  fate. A target refused before a request is written is `refused` in place's words.
- `pin`, `unpin`: intent {"event": <id>}. The apply looks first for the person's `channel-env` of that id
  (sminos_channels._person_env, every event of the channel's log); found, `applied`. Otherwise the capability and
  the carried log, then sminos_channels.env under the id, which writes the person's pin (FV3's §6).
- `create`: intent {"channel": <id>, "request": <id>, "writer": <writer>, "audience": <audience>}, the channel's id
  and the first member's stream as the plan settled them (sminos_channels.create_plan, its strict reads by name).
  The apply looks first, where this machine knows the channel, for the request of that id; found, its verdict is
  read from what became of it. Where it does not, the request found in the channel's directory all the same is
  an incomplete registration, and no answer. Otherwise, the first member still holding the line's `session`,
  sminos_channels.create_apply, under the creation lock, registers the channel only while no log known here
  answers to the name, or gives a channel known here its first member only while it has none, and places the first
  member under the intent's request id and only under its stream.
- `retire`: intent {"end": <id>, "session": <the line's session>, "project": <id>}. The plan refuses a thread of
  another machine, an id that names none, a thread whose current session is not the line's, one that ended, one
  MAWS runs (lane B) and one a process runs (K11). The apply looks first for this key's end: the record's open
  entry of that id, which it finishes, else a `retired` whose `op` is that id in the intent's project's log;
  found, `applied`. Otherwise sminos.retire_keyed, under the intent's id, session and project, which stops
  nothing, then the ticket board told as `sminos retire` tells it.

`session` (set 2) bounds `add`, `remove` and `create` as it bounds `retire`: the thread's session as the page drew
it, whose owner the endpoint checked the press against. A seat refilled meanwhile by a session of other owners must
not have its channels changed by that press, so where the thread's current session is another the act is refused in
NOT_CURRENT's words, which name only the line's ids, nothing written. The check is made with no lock first, before
anything is written (a create's registration included), then, for a thread of this machine, under both thread
stores' locks, which every change of a thread's session takes, held across the request's append (_at_append); a
thread of another machine is checked against the session its row names, all that can be read of it here. The
request is written bound to the line's session, in a form a sminos before set 3 skips (sminos_channels.is_request),
and a carry that finds the thread in another session refuses it (sminos_channels.judge): whichever sminos carries a
request left `pending`, none places a session the line was not for. A
retire whose session moved under the verb's locks is refused there structured (sminos.SessionMoved) and said in
NOT_CURRENT's words as well. Nothing of a row (its occupant's alias, its machine) is said before its session is
found the line's. A key whose request is found already is answered from it, unchecked.

A read that cannot tell whether an act's effect is there (sminos.PositionsUnread), and an append whose failure does
not prove that nothing reached the log (OSError), are no answer: the key is left as it was (sminos_doors.Unanswered).
A verb's refusal by sminos.die is a verdict, its message the verdict's words. The door names a thread by its id
alone (K6): this machine's records (sminos_threads.get), else the rows it reads (sminos_channels._row_of), never
find_target.
"""

import contextlib
import io
import os
import re
import sys
import uuid

import sminos

doors = sminos.sibling_module("sminos_doors")
channels = sminos.channels_module()

DOOR = "channel-act"
# Set 2: `add`, `remove` and `create` carry `session`, their bound. Set 3, the same lines: their requests are
# written in a form a sminos before set 3 skips, so the bound holds whichever sminos carries them.
SET = 3
ACTS = ("add", "remove", "pin", "unpin", "retire", "create")
FIELDS = {"add": ("v", "key", "act", "channel", "thread", "session"),
          "remove": ("v", "key", "act", "channel", "thread", "session"),
          "pin": ("v", "key", "act", "channel", "machine"), "unpin": ("v", "key", "act", "channel", "machine"),
          "retire": ("v", "key", "act", "thread", "session"),
          "create": ("v", "key", "act", "name", "thread", "session")}
ORDER = ("v", "key", "act", "verdict", "channel", "request", "reason", "words")
NAME_MAX = 64
KEY_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")   # lower-case, as the task door's
IN_SESSION = ("an agent's session does not act on the person's channels: the person acts from a terminal that is no "
              "session, or from a surface (CLAUDE_CODE_SESSION_ID is set here)")
NO_CHANNEL = "no channel '%s' is known on this machine"
NO_THREAD = "no thread %s is known on this machine: nothing was written"
# Set 2: in the line's own ids alone. A verdict's words reach the member who pressed, who may own nothing of the
# session the thread went on in, so they name neither it nor the thread's label.
NOT_CURRENT = "thread %s went on in another session since session %s, which the %s was asked for: %s"
NOTHING = "nothing was written"
NO_PROJECT = "%s's session is a member of no project known on this machine: nothing was written"
RETIRED = "retired thread %s (session %s)"   # what a later delivery says of the end it found


def set_line():
    """What `--set` prints: the set this door takes, which a caller reads before it sends a line."""
    return {"v": 1, "door": DOOR, "set": SET, "acts": list(ACTS)}


# ------------------------------------------------------------ §1: a line


def check_line(obj, where="the line"):
    """§1's line when it is one, else the call's refusal (exit 2): exactly its act's fields, each of its type and
    form whole (a boolean is no integer)."""
    def bad(why):
        raise doors.Refused(doors.EXIT_USAGE, "%s: %s" % (where, why))
    if not isinstance(obj, dict):
        bad("not a JSON object")
    act = obj.get("act")
    if not isinstance(act, str) or act not in FIELDS:
        bad("act is one of %s" % ", ".join(ACTS))
    fields = FIELDS[act]
    extra = sorted(set(obj) - set(fields))
    missing = [f for f in fields if f not in obj]
    if extra or missing:
        bad("a %s line has %s" % (act, "no field %s" % ", ".join(extra) if extra else "a %s" % ", ".join(missing)))
    if type(obj["v"]) is not int or obj["v"] != 1:
        bad("v is 1")
    forms = {"key": (KEY_RE, "a lower-case UUID"), "channel": (sminos.CHANNEL_ID_RE, "a channel's id"),
             "thread": (sminos.UUID_RE, "a thread's id"), "session": (sminos.UUID_RE, "a session's id"),
             "machine": (sminos.NOTICE_MACHINE_RE, "a machine's name")}
    for f in fields:
        if f in forms and not (isinstance(obj[f], str) and forms[f][0].fullmatch(obj[f])):
            bad("%s is %s" % (f, forms[f][1]))
    if "name" in obj and not (isinstance(obj["name"], str) and 1 <= len(obj["name"]) <= NAME_MAX
                              and not any("\ud800" <= c <= "\udfff" for c in obj["name"])):
        bad("name is a string of 1 to %d characters" % NAME_MAX)
    return obj


# ------------------------------------------------------------ what a verb says


def _said(fn, *args, **kwargs):
    """fn run as the door runs a verb: (what it returned or None, what it printed on standard output, its
    refusal's words or None). A refusal is sminos.die's SystemExit: its message, without the `sminos: ` prefix, is
    the words; any other line it wrote on standard error (a warning) goes on to standard error."""
    out, err = io.StringIO(), io.StringIO()
    got, refusal = None, None
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            got = fn(*args, **kwargs)
    except SystemExit as e:
        said = [x[len("sminos: "):] for x in err.getvalue().splitlines() if x.startswith("sminos: ")
                and not x.startswith(("sminos: warning: ", "sminos: note: "))]
        refusal = said[-1] if said else str(e.code)
    finally:
        rest = [x for x in err.getvalue().splitlines() if refusal is None or x != "sminos: " + refusal]
        if rest:
            sys.stderr.write("\n".join(rest) + "\n")
    return got, out.getvalue().strip(), refusal


def _refused(words):
    return {"verdict": "refused", "words": words}


def _channel(cid):
    """The channel of this id, read strictly (K10): None where no registration is there; Unanswered for one that
    is there and cannot be read."""
    try:
        return sminos.known_project_strictly(cid)
    except sminos.PositionsUnread as e:
        raise doors.Unanswered(str(e))


def _serves_channels():
    """Whether the endpoint's kept welcome advertises `channels`, read strictly (K10): a welcome there and
    unreadable raises sminos.PositionsUnread, never a refusal kept for good."""
    return sminos.audience_module().advertised("channels", strict=True)


def _checks(channel, act):
    """cmd_channel's checks before it dispatches (the capability; the carried log for an add and a pin), as a
    refusal's words, or None."""
    if not _serves_channels():
        return channels.CAPABILITY_REFUSAL
    doing = {"add": "add to", "pin": "change the pool of", "unpin": "change the pool of"}.get(act)
    if doing:
        _, _, refusal = _said(channels._refuse_uncarried, channel, doing)
        return refusal
    return None


# ------------------------------------------------------------ the plan and the apply


def plan(line):
    """The intent of a line whose key is new, or its refusal (kept)."""
    act = line["act"]
    try:
        if act == "create":
            return _plan_create(line)
        if act == "retire":
            return _plan_retire(line)
    except sminos.PositionsUnread as e:
        raise doors.Unanswered(str(e))
    if _channel(line["channel"]) is None:
        return _refused(NO_CHANNEL % line["channel"])
    return {"request": uuid.uuid4().hex} if act in ("add", "remove") else {"event": uuid.uuid4().hex}


def apply(line, intent, again):
    """K9's apply: the act's effect looked for first, the verdict read from what it left."""
    if line["act"] in ("create", "retire"):
        try:
            return (_create if line["act"] == "create" else _retire)(line, intent)
        except (sminos.PositionsUnread, OSError, sminos.LogWriteFailed) as e:
            raise doors.Unanswered(str(e) or type(e).__name__)
    channel = _channel(line["channel"])
    if channel is None:
        raise doors.Unanswered("the registration of channel %s is no longer here" % line["channel"])
    try:
        if line["act"] in ("add", "remove"):
            return _request(channel, line, intent["request"])
        return _pin(channel, line, intent["event"])
    except (sminos.PositionsUnread, OSError) as e:
        raise doors.Unanswered(str(e) or type(e).__name__)


def _verdict(channel, request, words=None):
    """A request's verdict, read from what became of it (request_fate); `words` the first delivery's line."""
    state, _, said = channels.request_fate(channel, request)
    if state == "refused":
        return _refused(words or said)
    return {"verdict": state, "channel": channel.id, "request": request["id"], "words": words or said}


def _request(channel, line, rid):
    found = channels.find_request(channel, rid)
    if found is not None:
        return _verdict(channel, found)
    refusal = _checks(channel, line["act"])
    if refusal:
        return _refused(refusal)
    target = _thread(line["thread"])
    if isinstance(target, str):
        return _refused(target)
    off = _bound(line, target)
    if off is not None:
        return _refused(off)
    target = target._replace(session=line["session"])   # the request names its bound, which the append checks
    appended = {}
    rows, _ = channels.place(channel, line["act"], [target], "", ids={target.thread: rid}, appended=appended,
                             held=lambda t: _at_append(line, t), bound=True)
    words = rows[0][2]
    if target.thread not in appended:
        return _refused(words)
    return _verdict(channel, appended[target.thread], words)


def _thread(tid):
    """The thread an id names (K6): a Target, or NO_THREAD's words. This machine's record first, read strictly (one
    there and unreadable is no answer), then the rows this machine reads, an ended row too (its Target refused "it
    has ended"); "no thread" only where the record store, every registration and every log known here were read
    (K10). A row's alias and session are its occupant's: nothing of them is said before _bound found that session
    the line's."""
    record = sminos.threads_module().get_strictly(tid)   # PositionsUnread for one there and unreadable
    if record is not None:
        return channels._local(record, record["current"] or "", "")
    row = channels._row_of(tid, "")
    if row is not None and row[1].thread == tid:
        m = row[1]
        return channels.Target(channels._label(m.alias, m.session), m.thread, m.session, m.alias, False, m.machine,
                               tuple(m.channels), "it has ended" if m.end else "")
    ended = channels._ended_row(tid, "")
    if ended is not None and ended[1].thread == tid:
        m = ended[1]
        return channels.Target(channels._label(m.alias, m.session), m.thread, m.session, m.alias, False, m.machine,
                               (), "it has ended")
    projects, unread = channels.known_logs_strictly()
    for p in projects:
        if not sminos.is_channel_id(p.id):
            channels._log_bytes(p, unread)
    if unread:
        raise doors.Unanswered("whether %s is a thread cannot be told: %s cannot be read"
                               % (tid, ", ".join(os.path.basename(u) for u in unread)))
    return NO_THREAD % tid


def _not_current(line, then=NOTHING):
    return NOT_CURRENT % (line["thread"][:8], line["session"][:8], line["act"], then)


def _bound(line, target, then=NOTHING):
    """The line's `session` against the thread's current session (set 2's bound, as retire's): None where they are
    one, else the refusal's words, NOT_CURRENT's. A thread of this machine is read from its record, now and strictly
    (PositionsUnread for one there and unreadable; one gone since is NO_THREAD); one of another machine by the
    session its row names, which is all this machine can read of it."""
    if not target.local:
        current = target.session
    else:
        record = sminos.threads_module().get_strictly(target.thread)   # from its files, uncached
        if record is None:
            return NO_THREAD % target.thread
        current = record["current"]
    return None if current == line["session"] else _not_current(line, then)


@contextlib.contextmanager
def _at_append(line, target, then=NOTHING):
    """place's `held` for a request of the door's: _bound's answer, which place appends only for None, read and
    held, for a thread of this machine, under both thread stores' locks (sminos_threads.claims_held). Every change
    of a thread's current session takes them (a seat's fill, refill or hand-off, a return, a record made, claimed or
    absorbed for a session), so none lands between the check and the append; the log's locks are taken inside
    them, claims_held's order. Let go before place carries the request, which takes the thread's own locks."""
    if not target.local:
        yield _bound(line, target, then)
        return
    with sminos.threads_module().claims_held():
        yield _bound(line, target, then)


def _pin(channel, line, eid):
    found = channels._person_env(channel, eid)
    if found is not None:
        return {"verdict": "applied", "channel": channel.id,
                "words": channels.ENV_SAID[found["op"]] % (found["machine"], channel.name)}
    refusal = _checks(channel, line["act"])
    if refusal:
        return _refused(refusal)
    op = "add" if line["act"] == "pin" else "remove"
    _, said, refusal = _said(channels.env, channel, op, line["machine"], "", event_id=eid)
    if refusal is not None:
        return _refused(refusal)
    return {"verdict": "applied", "channel": channel.id, "words": said}


# ------------------------------------------------------------ create


def _plan_create(line):
    """create_plan's checks, its reads by name strict, as the person at this machine; the intent, or a refusal."""
    if not _serves_channels():
        return _refused(channels.CAPABILITY_REFUSAL)
    first = _thread(line["thread"])
    if isinstance(first, str):
        return _refused(first)
    off = _bound(line, first)
    if off is not None:
        return _refused(off)
    c, _, refusal = _said(channels.create_plan, line["name"], line["thread"], "", first=first, strict=True)
    if refusal is not None:
        return _refused(refusal)
    writer, audience = c.choices[first.thread][0][0][:2]
    return {"channel": c.channel.id, "request": uuid.uuid4().hex, "writer": writer, "audience": audience}


def _create(line, intent):
    cid, rid, tid = intent["channel"], intent["request"], line["thread"]
    channel = _channel(cid)
    if channel is not None:
        found = channels.find_request(channel, rid)
        if found is not None:
            return _verdict(channel, found)
    else:
        _unregistered(cid, rid)
    # Something is still to write: the checks as they stand now, the id and the stream the plan's.
    if not _serves_channels():
        return _refused(channels.CAPABILITY_REFUSAL)
    if channel is not None:
        _, _, refusal = _said(channels._refuse_uncarried, channel, "add to")
        if refusal is not None:
            return _refused(refusal)
    first = _thread(tid)
    if isinstance(first, str):
        return _refused(first)
    off = _bound(line, first)   # before the registration: a bound that no longer holds writes nothing
    if off is not None:
        return _refused(off)
    # create_plan's refusals of the first member, made again before the registration (place would refuse it only
    # after): one that ended or holds no session since the plan, or whose only row now is another machine's.
    if first.refusal:
        return _refused("%s: refused: %s: nothing was written" % (first.label, first.refusal))
    if not first.local:
        return _refused("cannot create %s with %s: it runs on %s, and a channel's first member is a thread of this "
                        "machine: nothing was written" % (line["name"], first.label, first.machine))
    first = first._replace(session=line["session"])
    choices = {tid: ([(intent["writer"], intent["audience"], None, None)], None)}
    if channel is None:
        to, _, refusal = _said(channels.to_register, line["name"], cid)
        if refusal is not None:
            return _refused(refusal)
    else:
        to = channel
    c = channels.Creation(line["name"], to, channel is not None, first, choices)
    appended = {}
    # Lost at the append, the channel is there by then, with no member, as when the first member's reach changed.
    then = "nothing was recorded for it: %s stays registered with no member" % line["name"]
    got, _, refusal = _said(channels.create_apply, c, "", ids={tid: rid}, appended=appended, strict=True,
                            held=lambda t: _at_append(line, t, then), bound=True)
    if refusal is not None:
        return _refused(refusal)
    made, rows, _ = got
    words = rows[0][2]
    if tid not in appended:
        return _refused(words)
    return _verdict(made, appended[tid], words)


def _unregistered(cid, rid):
    """The intent's channel is not registered here: its directory, where it is there, looked through for the
    intent's request (its log and its queue, strictly, as find_request reads them). Found, the registration is
    incomplete (it was written, the request after it, and the registration then lost) and nothing is written
    again under the ids: Unanswered. sminos.PositionsUnread where the directory cannot tell."""
    bare = sminos.make_project(cid, cid, "", "")
    if os.path.lexists(bare.home) and channels.find_request(bare, rid) is not None:
        raise doors.Unanswered("channel %s's request %s is in its log, and its registration is not: nothing is "
                               "written again until the registration is mended" % (cid, rid))


# ------------------------------------------------------------ retire


def _label(record):
    seat = sminos.reload_seat(record["thread"]) if record["opened"] == "spawned" else None
    return "%s/%s" % (seat["group"], seat["alias"]) if seat else record.get("alias") or record["thread"][:8]


def _plan_retire(line):
    """The thread among this machine's records (K10), refused where the door does not end it (K11); the intent."""
    threads = sminos.threads_module()
    tid, sid = line["thread"], line["session"]
    record = threads.get_strictly(tid)
    if record is None:
        target = _thread(tid)   # "no thread" only once every record and log was read
        if isinstance(target, str):
            return _refused(target)
        off = _bound(line, target)   # before anything of the row (its occupant's alias, its machine) is said
        if off is not None:
            return _refused(off)
        if target.refusal:
            return _refused("%s: refused: %s: nothing was written" % (target.label, target.refusal))
        if not target.local:
            return _refused("%s is on %s" % (target.alias, target.machine))
        return _refused(NO_THREAD % tid)
    label = _label(record)
    if record["current"] != sid:
        return _refused(_not_current(line))
    if threads.record_ended(record):
        return _refused(sminos.RETIRE_ALREADY % label)
    _, _, refusal = _said(sminos.keyed_bars, sid, label)   # lane B, a process: read strictly, as under the lock
    if refusal is not None:
        return _refused(refusal)
    seat = sminos.reload_seat(tid) if record["opened"] == "spawned" else None
    # Read strictly (an unreadable registration, own file or .smns is no answer, never "in no project"): a thread
    # its human opened, by its membership; a seat, by its own record's directory.
    project = sminos.seat_project_strictly(seat) if seat is not None else sminos.last_project_strictly(sid)
    if project is None:
        return _refused(NO_PROJECT % label)
    return {"end": uuid.uuid4().hex, "session": sid, "project": project.id}


def _end_found(tid, intent):
    """This key's end (K9): "open" for the record's open entry of the intent's id, "logged" for a `retired` of that
    id (in its `op`) in the intent's project's log, None for none; Unanswered where the record or a file of that
    log is there and cannot be read (K10)."""
    record = sminos.threads_module().get_strictly(tid)
    if ((record or {}).get("pending") or {}).get("id") == intent["end"]:
        return "open"
    return "logged" if _logged(intent) else None


def _logged(intent):
    """Whether the intent's project's log, read whole and strictly, holds a `retired` whose `op` is the intent's
    end; Unanswered where it cannot tell."""
    unread = []
    files = channels._log_bytes(sminos.make_project(intent["project"], intent["project"], "", ""), unread)
    needle = intent["end"].encode()
    if any(needle in data for _, data in files):
        if any(e["kind"] == "retired" and e.get("op") == intent["end"] for e in channels._events_of(files)):
            return True
    if unread:
        raise doors.Unanswered("whether this key's end is recorded cannot be told: %s cannot be read"
                               % ", ".join(os.path.basename(u) for u in unread))
    return False


def _proved_finished(tid, intent):
    """This key's end proved finished by strict reads, on every delivery before `applied` is kept: its entry no
    longer open on the record, and its `retired` in the intent's project's log. The journal's finisher reads the
    record tolerantly (one unreadable reads as none, and as finished), so what it says is not taken for this.
    Unanswered otherwise, the key left begun for a later delivery to finish."""
    sminos.forget_caches()
    record = sminos.threads_module().get_strictly(tid)
    if ((record or {}).get("pending") or {}).get("id") == intent["end"] or not _logged(intent):
        raise doors.Unanswered("the end of thread %s is begun and could not be finished now" % tid[:8])


def _retire(line, intent):
    tid = line["thread"]
    found = _end_found(tid, intent)
    if found == "open":
        # This key's entry and no other (`only`): one committed in its place meanwhile is its own replay's; what it
        # left is proved by strict reads (_proved_finished).
        sminos.finish_thread(tid, project=sminos.known_project_strictly(intent["project"]), only=intent["end"])
        _proved_finished(tid, intent)
    if found is not None:
        return {"verdict": "applied", "words": RETIRED % (tid[:8], intent["session"][:8])}
    record = sminos.threads_module().get_strictly(tid)
    if record is None:
        return _refused(NO_THREAD % tid)
    if record["current"] != line["session"]:
        return _refused(_not_current(line))
    try:
        ended, said, refusal = _said(sminos.retire_keyed, record, intent["end"], intent["session"],
                                     intent["project"])
    except sminos.SessionMoved:   # found under the verb's locks, in place of words naming the new occupant
        return _refused(_not_current(line))
    if refusal is not None:
        return _refused(refusal)
    _proved_finished(tid, intent)   # the verb's own finish reads the record tolerantly, as recovery's does
    _, board, _ = _said(sminos.board_after_end, ended, "retired")
    return {"verdict": "applied", "words": "\n".join(x for x in (said, board) if x)}


# ------------------------------------------------------------ the verb


def cmd(a):
    """`sminos channel act [--set]`: the exit, its refusal on standard error (§2's exits)."""
    if a.set:
        print(doors.jline(set_line(), ("v", "door", "set", "acts")))
        sys.exit(0)
    try:
        doors.refuse_session(IN_SESSION)
        lines = doors.read_lines(sys.stdin.buffer.read() if sys.stdin is not None else b"", check_line)
        door = doors.Door(DOOR)
        with door.held():
            doors.serve(door, lines, plan, apply, ORDER)
    except doors.Refused as e:
        sys.stdout.flush()
        sys.stderr.write("sminos: channel act: %s\n" % e.message)
        sys.exit(e.code)
    except Exception as e:   # K4: an unexpected failure while applying; the key is left as it was
        sys.stdout.flush()
        sys.stderr.write("sminos: channel act: no answer, and the key is left as it was: %s: %s\n"
                         % (type(e).__name__, e))
        sys.exit(doors.EXIT_FAIL)
    sys.exit(0)
