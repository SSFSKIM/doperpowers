"""`sminos words act`: the door through which the owner's reply to a session arrives from a surface that is no
terminal (the hosted store's H6, gate G-words: docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md, §1,
§2, G6 to G9 and G12). One JSON line a reply on standard input, one verdict line each on standard output, each key
applied once through sminos_doors' ledger (FV3's K1 to K5, K9 and K10, which this door inherits), as the person at
this machine (no session). The reply is kept in the words door's store (sminos_words), never in a log, and is
handed over later, only on the machine's endpoint's word (sminos.deliver_reply).

    cmd(a)                  the verb: `--set`, or the lines read and served
    check_line(obj, where)  §1's line, or the call's refusal (exit 2)
    plan(line), apply(line, intent, again)    for sminos_doors.serve; signed(line) the part its digest covers (G9)

The plan resolves the line's session on this machine's records, each read strictly (G7), and refuses, as a kept
verdict, a session no record and no row here knows, one on another machine, one whose thread has ended or has gone
on in another session, one that is a member of no project, and one that is no thread, runs no process and is not
released. Its intent is {"project", "session", "thread"}. The apply looks first for its own effect (K9): the
reply's file under the key, `replies/` then synced again before it is answered for (G6), its verdict read from the
file's `taken` (G8). Only a proven absence goes on: the same checks as they stand now, the intent still standing,
then sminos_words.publish (the number, the look, the durable write) and a nudge of the daemon. A read that cannot
tell is no answer (sminos_doors.Unanswered), never a refusal; the door reads no welcome and chooses no audience.
"""

import os
import re
import sys

import sminos

doors = sminos.sibling_module("sminos_doors")

DOOR = "words"
SET = 1
ACTS = ("reply",)
FIELDS = ("v", "key", "act", "session", "text", "press")
ORDER = ("v", "key", "act", "verdict", "delivery", "hold", "reason", "words")
TEXT_MAX = 20000
PROOF_MAX = 524288
KEY_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
PROOF_RE = re.compile(r"[A-Za-z0-9+/=_.-]+")
AT_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")
IN_SESSION = ("an agent's session does not reply as the person: the person's replies come from a surface, through "
              "this machine's endpoint (CLAUDE_CODE_SESSION_ID is set here)")
# G7's refusals, each a proven fact and a kept verdict.
NO_SESSION = "no session %s is known on this machine: nothing was written"
ELSEWHERE = "%s is on %s: nothing was written"
ENDED = "%s: its thread has ended: nothing was written"
GONE_ON = ("%s: its thread has gone on in another session: reply again from the page, which shows the one it holds "
           "now; nothing was written")
NO_PROJECT = "%s is a member of no project on this machine: nothing was written"
NOT_RUN = ("%s is no thread of this machine, runs no process and is not released: MAWS runs it, and sminos starts "
           "no such session; nothing was written")
MOVED = ("%s is no longer where this reply was taken for it (its project or its thread changed since): nothing was "
         "written; reply again from the page")


def set_line():
    return {"v": 1, "door": DOOR, "set": SET, "acts": list(ACTS)}


def signed(line):
    """What a line's digest covers (G9): the line the owner signed, without the `press` the machine adds around it,
    so the same press handed again with its proof encoded otherwise meets its first answer."""
    return {k: v for k, v in line.items() if k != "press"}


# ------------------------------------------------------------ §1: a line


def _whole_text(s):
    return not any("\ud800" <= c <= "\udfff" for c in s)


def check_line(obj, where="the line"):
    """§1's line when it is one, else the call's refusal (exit 2): exactly its fields, each of its type and form
    whole (a boolean is no integer; a time names a real instant)."""
    def bad(why):
        raise doors.Refused(doors.EXIT_USAGE, "%s: %s" % (where, why))
    if not isinstance(obj, dict):
        bad("not a JSON object")
    if obj.get("act") not in ACTS:
        bad("act is reply")
    extra = sorted(set(obj) - set(FIELDS))
    missing = [f for f in FIELDS if f not in obj]
    if extra or missing:
        bad("a reply line has %s" % ("no field %s" % ", ".join(extra) if extra else "a %s" % ", ".join(missing)))
    if type(obj["v"]) is not int or obj["v"] != 1:
        bad("v is 1")
    if not (isinstance(obj["key"], str) and KEY_RE.fullmatch(obj["key"])):
        bad("key is a lower-case UUID")
    if not (isinstance(obj["session"], str) and sminos.UUID_RE.fullmatch(obj["session"])):
        bad("session is a session's id")
    text = obj["text"]
    if not (isinstance(text, str) and 1 <= len(text) <= TEXT_MAX and _whole_text(text)):
        bad("text is a string of 1 to %d characters" % TEXT_MAX)
    press = obj["press"]
    if not (isinstance(press, dict) and set(press) == {"at", "proof"}):
        bad("press is an object of at and proof")
    at = press["at"]
    if not (isinstance(at, str) and AT_RE.fullmatch(at) and _instant(at)):
        bad("press.at is a time, YYYY-MM-DDTHH:MM:SS.mmmZ")
    proof = press["proof"]
    if not (isinstance(proof, str) and 1 <= len(proof) <= PROOF_MAX and PROOF_RE.fullmatch(proof)):
        bad("press.proof is a string of 1 to %d characters of [A-Za-z0-9+/=_.-]" % PROOF_MAX)
    return obj


def _instant(at):
    try:
        return doors.epoch(at) is not None
    except ValueError:   # a date of the form that names no day (2026-02-30)
        return False


# ------------------------------------------------------------ G7: the session, resolved strictly


def _refused(words):
    return {"verdict": "refused", "words": words}


def _threads_with(sid):
    """Every thread record of this machine that has had the session (its current one, or one of its sessions):
    the seats that are threads, and the records of threads their humans opened, live and set aside, each read from
    disk now and strictly (FV3's K10). sminos.PositionsUnread where any is there and cannot be read: a negative
    here is believed only when it is whole. A record both live and set aside is the live one (all_threads)."""
    threads, records = sminos.threads_module(), sminos.records_module()
    seats, unread = sminos.seats_strictly()
    if unread:
        raise sminos.PositionsUnread("whether session %s has a thread cannot be told: %s cannot be read"
                                     % (sid[:8], ", ".join(os.path.basename(u) for u in unread)))
    out = []
    for s in seats:
        # A seat with no thread keys is a thread by its session's lane (_is_thread), which a record that cannot be
        # read hides.
        if "opened" not in s and s.get("current") and records.unreadable(s["current"]):
            raise sminos.PositionsUnread("the lane of session %s cannot be read" % str(s["current"])[:8])
        if threads._is_thread(s):
            t = threads._of_seat(s)
            if t["current"] == sid or sid in t["sessions"]:
                out.append(t)
    ids = []
    for d in (threads.store_dir(), threads.aside_dir()):
        try:
            names = sorted(os.listdir(d))
        except FileNotFoundError:
            continue
        except OSError as e:
            raise sminos.PositionsUnread("%s cannot be listed: %s" % (d, e))
        ids += [n[:-5] for n in names if n.endswith(".json") and threads._ID_RE.fullmatch(n[:-5]) and n[:-5] not in ids]
    for tid in ids:
        t = threads.get_strictly(tid)
        if t is not None and t["opened"] == "human" and (t["current"] == sid or sid in t["sessions"]):
            out.append(t)
    return out


def _label(sid, alias=""):
    return "%s#%s" % (alias, sid[:8]) if alias else "session %s" % sid[:8]


def resolve(sid):
    """The session a line names, as this machine's records say now (G7): (project, thread record or None, alias),
    or a refusal's words. Each read strict: sminos.PositionsUnread where one that is there cannot be read."""
    threads = sminos.threads_module()
    records = sminos.records_module()
    rec = records.read_strictly(sid)
    had = _threads_with(sid)
    best, unread = sminos.membership_in_effect_strictly(sid)
    if unread:
        raise sminos.PositionsUnread("the project of session %s cannot be told: %s cannot be read"
                                     % (sid[:8], ", ".join(os.path.basename(u) for u in unread)))
    alias = str((best[1] if best else {}).get("alias") or "")
    label = _label(sid, alias)
    current = [t for t in had if t["current"] == sid]
    thread = next((t for t in current if not threads.record_ended(t)), None)
    if thread is None and current:
        return ENDED % label
    if thread is None and had:
        last = max(had, key=lambda t: t.get("updated") or "")
        return (ENDED if threads.record_ended(last) else GONE_ON) % label
    if best is None or best[1]["kind"] != "joined":
        if thread is None and rec is None:
            return _unknown(sid)
        return NO_PROJECT % label
    if thread is None and sminos.running_now(sid) is None and records.released(rec) is None:
        return NOT_RUN % label
    return best[0], thread, alias


def _unknown(sid):
    """A session no record or thread of this machine knows: on another machine where a row here says so; else none
    known, once every registration and every log known here was read (K10)."""
    channels = sminos.channels_module()
    row = channels._row_of("", sid) or channels._ended_row("", sid)
    if row is not None and not row[1].local:
        return ELSEWHERE % (_label(sid, row[1].alias), row[1].machine)
    projects, unread = channels.known_logs_strictly()
    for p in projects:
        channels._log_bytes(p, unread)
    if unread:
        raise sminos.PositionsUnread("whether session %s is known here cannot be told: %s cannot be read"
                                     % (sid[:8], ", ".join(os.path.basename(u) for u in unread)))
    return NO_SESSION % sid


def _resolved(sid):
    """resolve, a verb's refusal by sminos.die inside it a verdict's words (sminos_channel_act._said), a read that
    cannot tell no answer."""
    said = sminos.sibling_module("sminos_channel_act")._said
    try:
        got, _, refusal = said(resolve, sid)
    except sminos.PositionsUnread as e:
        raise doors.Unanswered(str(e))
    return refusal if refusal is not None else got


# ------------------------------------------------------------ the plan and the apply


def plan(line):
    """The intent of a line whose key is new, or its refusal (kept)."""
    got = _resolved(line["session"])
    if isinstance(got, str):
        return _refused(got)
    project, thread, _ = got
    return {"project": project.id, "session": line["session"], "thread": thread["thread"] if thread else None}


def _verdict(r):
    """The verdict of a recorded reply, read from its file's `taken` (G8): what it answered the first time."""
    taken = r["taken"]
    out = {"verdict": "applied", "delivery": taken["delivery"]}
    if taken["delivery"] == "held":
        out["hold"] = taken["hold"]
    out["words"] = taken["words"]
    return out


def apply(line, intent, again):
    """K9's apply: the reply's file looked for first; found, `replies/` synced and its `taken` answered, nothing
    else; a proven absence, G7's checks as they stand now, the intent still standing, then the reply published."""
    words = sminos.words_module()
    key = line["key"]
    try:
        r = words.read(key)
        if r is not None:
            # The first call may have died between its rename and the directory's sync: a readable file is not yet
            # a durable one (G6).
            words._sync_dir(words.replies_dir())
            return _verdict(r)
    except (words.Unreadable, OSError) as e:
        raise doors.Unanswered(str(e) or type(e).__name__)
    got = _resolved(line["session"])
    if isinstance(got, str):
        return _refused(got)
    project, thread, alias = got
    tid = thread["thread"] if thread else None
    if project.id != intent.get("project") or intent.get("thread") not in (None, tid):
        return _refused(MOVED % _label(line["session"], alias))
    try:
        r = words.publish(project, line["session"], key, line["text"], line["press"], alias, tid)
    except (words.Unreadable, words.Exists, OSError) as e:
        raise doors.Unanswered(str(e) or type(e).__name__)
    sminos.nudge_daemon()
    return _verdict(r)


# ------------------------------------------------------------ the verb


def cmd(a):
    """`sminos words act [--set]`: the exit, its refusal on standard error (§2's exits)."""
    if a.set:
        print(doors.jline(set_line(), ("v", "door", "set", "acts")))
        sys.exit(0)
    try:
        doors.refuse_session(IN_SESSION)
        lines = doors.read_lines(sys.stdin.buffer.read() if sys.stdin is not None else b"", check_line)
        door = doors.Door(DOOR)
        with door.held():
            doors.serve(door, lines, plan, apply, ORDER, signed=signed)
    except doors.Refused as e:
        sys.stdout.flush()
        sys.stderr.write("sminos: words act: %s\n" % e.message)
        sys.exit(e.code)
    except Exception as e:   # K4: an unexpected failure while applying; the key is left as it was
        sys.stdout.flush()
        sys.stderr.write("sminos: words act: no answer, and the key is left as it was: %s: %s\n"
                         % (type(e).__name__, e))
        sys.exit(doors.EXIT_FAIL)
    sys.exit(0)
