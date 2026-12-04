"""`sminos channel act`: the door through which the owner's channel acts arrive from a surface that is no terminal
(FV3's execution document, docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, §1, §2, K6 to K10;
the composite's D12 and contract V4). One JSON line an act on standard input, one verdict line each on standard
output, each key applied once through sminos_doors' ledger, as the person at this machine (no session).

    cmd(a)                  the verb: `--set`, or the lines read and served
    check_line(obj, where)  §1's line, or the call's refusal (exit 2)
    plan(line), apply(line, intent, again)    the acts, for sminos_doors.serve

The acts (M2 serves add, remove, pin and unpin; create and retire are read and answered `refused`, kept nowhere,
until M3 serves them):

- `add`, `remove`: intent {"request": <id>}. The apply looks first for the request of that id this machine
  appended in the channel (sminos_channels.find_request); found, its verdict is read from what became of it
  (request_fate) and nothing is written. Only a proven absence goes on to the verb's checks as they stand now (the
  capability, the carried log for an add, the thread) and to `place` under the id, then the fate. A target refused
  before a request is written is `refused` in place's words.
- `pin`, `unpin`: intent {"event": <id>}. The apply looks first for the person's `channel-env` of that id
  (sminos_channels._person_env, every event of the channel's log); found, `applied`. Otherwise the capability and
  the carried log, then sminos_channels.env under the id, which writes the person's pin (FV3's §6).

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
SET = 1
ACTS = ("add", "remove", "pin", "unpin", "retire", "create")
FIELDS = {"add": ("v", "key", "act", "channel", "thread"), "remove": ("v", "key", "act", "channel", "thread"),
          "pin": ("v", "key", "act", "channel", "machine"), "unpin": ("v", "key", "act", "channel", "machine"),
          "retire": ("v", "key", "act", "thread", "session"), "create": ("v", "key", "act", "name", "thread")}
ORDER = ("v", "key", "act", "verdict", "channel", "request", "reason", "words")
NAME_MAX = 64
KEY_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")   # lower-case, as the task door's
IN_SESSION = ("an agent's session does not act on the person's channels: the person acts from a terminal that is no "
              "session, or from a surface (CLAUDE_CODE_SESSION_ID is set here)")
NOT_SERVED = "this sminos does not serve %s through the door yet: nothing was done"
NO_CHANNEL = "no channel '%s' is known on this machine"
NO_THREAD = "no thread %s is known on this machine: nothing was written"


def set_line():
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


def _checks(channel, act):
    """cmd_channel's checks before it dispatches (the capability; the carried log for an add and a pin), as a
    refusal's words, or None."""
    if not sminos.audience_module().advertised("channels"):
        return channels.CAPABILITY_REFUSAL
    doing = {"add": "add to", "pin": "change the pool of", "unpin": "change the pool of"}.get(act)
    if doing:
        _, _, refusal = _said(channels._refuse_uncarried, channel, doing)
        return refusal
    return None


# ------------------------------------------------------------ the plan and the apply


def plan(line):
    """The intent of a line whose key is new, or its refusal (kept), or Unkept for an act not served yet."""
    act = line["act"]
    if act in ("create", "retire"):
        raise doors.Unkept(_refused(NOT_SERVED % act))
    if _channel(line["channel"]) is None:
        return _refused(NO_CHANNEL % line["channel"])
    return {"request": uuid.uuid4().hex} if act in ("add", "remove") else {"event": uuid.uuid4().hex}


def apply(line, intent, again):
    """K9's apply: the act's effect looked for first, the verdict read from what it left."""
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
    appended = {}
    rows, _ = channels.place(channel, line["act"], [target], "", ids={target.thread: rid}, appended=appended)
    words = rows[0][2]
    if target.thread not in appended:
        return _refused(words)
    return _verdict(channel, appended[target.thread], words)


def _thread(tid):
    """The thread an id names (K6): a Target, or a refusal's words. This machine's record first (one there and
    unreadable is no answer), then the rows this machine reads; "no thread" only where the record store and every
    log known here were read (K10)."""
    threads = sminos.threads_module()
    if threads.unreadable(tid):
        raise doors.Unanswered("the record of thread %s is there and cannot be read" % tid[:8])
    record = threads.get(tid)
    if record is not None:
        return channels._local(record, record["current"] or "", "")
    row = channels._row_of(tid, "")
    if row is not None and row[1].thread == tid:
        m = row[1]
        return channels.Target(channels._label(m.alias, m.session), m.thread, m.session, m.alias, False, m.machine,
                               tuple(m.channels), "it has ended" if m.end else "")
    ended = channels._ended_row(tid, "")
    if ended is not None and ended[1].thread == tid:
        return "%s: refused: it has ended: nothing was written" % channels._label(ended[1].alias, ended[1].session)
    unread = channels.unread_registrations()
    for p in sminos.known_projects():
        channels._log_bytes(p, unread)
    if unread:
        raise doors.Unanswered("whether %s is a thread cannot be told: %s cannot be read"
                               % (tid, ", ".join(os.path.basename(u) for u in unread)))
    return NO_THREAD % tid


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
