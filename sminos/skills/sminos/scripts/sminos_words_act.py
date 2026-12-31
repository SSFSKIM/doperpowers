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
on in another session, one that is a member of no project, and one that is no thread, runs no process and is neither
released nor a current MAWS app session. Its intent is {"project", "session", "thread"}. The apply looks first
for its own effect (K9): the reply's file under the key, `replies/` then synced again before it is answered for
(G6), its verdict read from the file's `taken` (G8). Only a proven absence goes on: under the session's delivery
lock sminos_words.publish repeats the checks and holds the intent to them, then takes the number, looks and
writes durably; then a nudge of the daemon. A read that cannot tell is no answer (sminos_doors.Unanswered), never a
refusal; no read of the door's writes anything, and the door reads no welcome and chooses no audience. The verb is
dispatched before the state root's migration (sminos.main), which reads and writes far more than the door does.
"""

import datetime
import os
import re
import sys

import sminos

doors = sminos.sibling_module("sminos_doors")

DOOR = "words"
SET = 2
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
    """Whether a time of AT_RE's form names a real instant: a day of its month, a second of 0 to 59 (strptime and
    timegm would take a 60th and 61st second, and carry it into the next minute)."""
    try:
        datetime.datetime.strptime(at, "%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError:
        return False
    return True


# ------------------------------------------------------------ G7: the session, resolved strictly


def _refused(words):
    return {"verdict": "refused", "words": words}


def _label(sid, alias=""):
    return "%s#%s" % (alias, sid[:8]) if alias else "session %s" % sid[:8]


def _alias(project, sid):
    """The alias the session's own `joined` in the project gave it, or ""."""
    last = sminos.threads_module().in_effect(sminos._own_events(project, sid))
    return str((last or {}).get("alias") or "")


def resolve(sid):
    """The session a line names, as this machine's records say now (G7): (project, thread record or None, alias),
    or a refusal's words. Every read is strict and none writes: sminos.PositionsUnread where one that is there
    cannot be read, or a process's engine record (OSError)."""
    threads, records = sminos.threads_module(), sminos.records_module()
    there = sminos.home_module().left_for(sid)   # it lives on another machine since a move: taken here, passed on
    if there is not None:
        project = sminos.known_project_strictly(there["project"])
        if project is None:
            return NO_PROJECT % _label(sid)
        alias = str((sminos.home_module()._joined_args(project, sid) or {}).get("alias") or "")
        if not sminos.home_module().member_there(project, sid):
            on = sminos.home_module().now_at(sid)
            return (ENDED if on == sid else GONE_ON) % _label(sid, alias)
        return project, None, alias
    if sminos.marker_module().moving(sid) in ("gated", "unknown"):
        raise sminos.PositionsUnread(sminos.marker_module().silent(sid))   # no answer until its move is done
    rec = records.read_strictly(sid)
    t = threads.thread_of_strictly(sid)   # thread_of's rule over strict reads
    project = sminos.member_project_strictly(sid)
    alias = _alias(project, sid) if project is not None else ""
    label = _label(sid, alias or str((t or {}).get("alias") or ""))
    app = project is not None and sminos.release_module().app_hold(sid, project, fresh=True)
    if threads.record_ended(t):
        # release.rejoin recovers the app's membership, not the former terminal thread. Binding a reply to
        # that thread would end it at once (reply_end). A retire, hand-off or pending transition still stands.
        if not app or t["current"] != sid or t["opened"] != "human" or t.get("pending") or \
                t["ended"].get("reason") != "ended":
            return ENDED % label
        t = None
    if t is not None:
        if t["current"] != sid:
            return GONE_ON % label
        if threads.reservation(t):
            # An absorption's mark: a decision under way (its finisher may yet release it), never proof that the
            # thread went on. No answer until it is resolved.
            raise sminos.PositionsUnread("thread %s is reserved by an absorption under way" % t["thread"][:8])
    if project is None:
        if t is None and rec is None:
            return _unknown(sid)
        return NO_PROJECT % label
    if t is None and records.released(rec) is None:
        try:
            running = sminos.running_elsewhere(sid, None, whole=True)
        except OSError as e:
            raise sminos.PositionsUnread(str(e))
        if running is None and not app:
            return NOT_RUN % label
    return project, t, alias


def _unknown(sid):
    """A session no record or thread of this machine knows, from one strict read that writes nothing: every log
    known here, each file read whole (K10). The membership a log of another machine holds for it: on that machine,
    or ended there; else no session of that id is known. sminos.PositionsUnread where anything that is there
    could not be read."""
    channels = sminos.channels_module()
    projects, unread = channels.known_logs_strictly()
    found = []
    for p in projects:
        events = channels._events_of(channels._log_bytes(p, unread))
        found += [e for e in events if e.get("kind") in ("joined", "retired") and e.get("session") == sid]
    if unread:
        raise sminos.PositionsUnread("whether session %s is known here cannot be told: %s cannot be read"
                                     % (sid[:8], ", ".join(os.path.basename(u) for u in unread)))
    if not found:
        return NO_SESSION % sid
    last = max(found, key=lambda e: str(e.get("ts") or ""))
    machine = str(last.get("machine") or sminos.writer_base(str(last.get("writer") or "")).split("/")[0])
    label = _label(sid, str(last.get("alias") or ""))
    return (ELSEWHERE % (label, machine)) if last["kind"] == "joined" else (ENDED % label)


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


class _Stale(Exception):
    """The intent no longer stands once the delivery lock is held: the refusal's words."""


def apply(line, intent, again):
    """K9's apply: the reply's file looked for first; found, `replies/` synced and its `taken` answered, nothing
    else; a proven absence, the reply published, G7's checks made as they stand once the session's delivery lock
    is held (sminos_words.publish's `stands`), the intent still standing then."""
    words = sminos.words_module()
    key, sid = line["key"], line["session"]
    try:
        r = words.read(key)
        if r is not None:
            # The first call may have died between its rename and the directory's sync: a readable file is not yet
            # a durable one (G6).
            words._sync_dir(words.replies_dir())
            return _verdict(r)
        project = sminos.known_project_strictly(intent.get("project"))
    except (words.Unreadable, OSError, sminos.PositionsUnread) as e:
        raise doors.Unanswered(str(e) or type(e).__name__)
    if project is None:
        return _refused(MOVED % _label(sid))

    def stands():
        got = _resolved(sid)
        if isinstance(got, str):
            raise _Stale(got)
        now, thread, alias = got
        tid = thread["thread"] if thread else None
        if now.id != project.id or intent.get("thread") not in (None, tid):
            raise _Stale(MOVED % _label(sid, alias))
        return alias, tid
    try:
        r = words.publish(project, sid, key, line["text"], line["press"], stands=stands)
    except _Stale as e:
        return _refused(str(e))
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
