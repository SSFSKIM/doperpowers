"""The question sheet's record: its door, its reader, the step's shell and the command's verbs (contracts X1 and X2
of MAWS's docs/doperpowers/specs/2026-11-23-question-sheet-design.md; this repository's plan
docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md, I1 to I5).

One conversation's sheet is a directory, `$SMINOS_HOME/sheet/<session>/`, named by its storage session (the session
it began in): `state.json`, which only the tool's step writes (by atomic replace, under the record's lock), and
`inbox.jsonl`, to which every surface appends through one door. The lock is `$SMINOS_HOME/sheet/<session>.lock`
beside the record, `fcntl.flock`'d and never removed. Where the engine moved the conversation to another session
(MAWS's C8), the record stays where it is and names that session its `keeper`; a pointer,
`sheet/.keepers/<keeper>`, finds it from the keeper, and every verb resolves the session it is given to the record
(resolve_record): any session of the record names it.

    sminos sheet put  (<member> | --session <id> | --storage <id>) [--no-wait]    the door: JSON lines on stdin
    sminos sheet show (<member> | --session <id>) [--json [--keys <k,...>]]   the reader's model, or its text

From M2 (I3, I5):

    sminos sheet step  --session <id>              the tool's step: one JSON event on stdin, one answer on stdout
    sminos sheet probe --session <id> [--remote] [--cwd <dir>] [--launch <launch id>]
                       [--move [--wait <ms>] [--transcript <path>]]
                                                   what the start choice asks of a record, read without the lock
    sminos sheet answer|dismiss|retract|remove (<member> | --session <id>) ...    the command's acts on a sheet
    sminos sheet surfaces [--json]                 the registrations, and which are alive
    sminos sheet version [--session <id>]          the published set this door knows, and `putStorage` (this door
                                                   takes `--storage`); with a session, its keeper's process and the
                                                   set its last start knew (C10, §W5)

`<member>` is a member as the control verbs name one; where no member matches, a unique prefix (8 characters or
more) of a session that has a record names it, as the terminal's band prints it (`sminos sheet show <first 8>`).

The step's transitions and composers are sminos_sheet_step's pure function; this module is its shell (the lock,
the staging, the files, the replace).

`put` appends the lines whole or not at all, under the lock, then tells the session's bridge (`{"op": "sheet",
"keys": [...]}`) and prints one JSON object, `{session, results: [{key, state, ...verdict}]}`, `queued` for a key
no verdict came back for. Exits: 0 appended, 2 a line refused (nothing appended), 3 no record (`no sheet`), 5 the
record fell back (the conversation moved on; nothing appended), 6 with `--keeper K --keeper-gen n`, the record kept
by another keeper or generation than the put was judged for (nothing appended), 75 the lock not had in 10 s.
`--storage <id>` names the record whose directory is that session, exactly: no pointer or address redirects the
append, so a caller that judged a record by its storage session writes that record and no other (doperpowers #783,
MAWS #1072); the keeper's own address is still resolved, only to decide whether the bridge is asked. `--session`
still names the record the session has a role on. `show` takes no lock: it reads
`state.json`, the inbox past its offset up to the last newline (and the press file past its own, below), and
`state.json` again, starting over while `seq`, the inbox's size or the record's identity moves. The published set
(`sminos/types/sheet/`) is the contract both are held to.

A press (C10; doperpowers' docs/doperpowers/plans/2026-12-03-question-sheet-c10-press.md, §W1 to §W6): a line that
carries `press` (when the person pressed) and, for an answer or a dismissal, `bound` (what they were shown) goes to
`press.jsonl` beside the inbox, which a step of before the set's version 4 never opens. One call of the door holds a
press's lines or today's, never both; a press's call is taken only by a record that holds something (holds_nothing),
and what it prints is read from the record it appended to, never from the bridge. A reader takes the two files' tails
as one snapshot.

A video on a question (C9's Track V; docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md, V4 to V8 and §S2):
the step that applies a call copies each video it names into the record's `videos/<sha256>`, under the record's lock
(`_video`), and `reclaim` removes from `videos/` whatever no open question names, run by every locked writer of the
record. `RECORD_KINDS` holds `videos` to a directory. `show` names a video and prints none of it. Which references
reach the step as videos, and under which decisions, is the module's (hooks/mods/sheet.tsx, `videoOf`): one Read
refused as a file it cannot read, shown to be Read's own refusal, on an engine build the plugin lists, inside the
session's launch folder or a directory its settings add; a settings PreToolUse hook on Read guards none.

A closed question (C11): the step that closes one writes `closed/<id>.json` before its replace, the question whole with
its answer (sminos_sheet_step.close). It is for a surface that shows a session's previous questions; nothing in this
module reads or removes it, and it goes with the record's directory.
"""

import base64
import contextlib
import errno
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import signal
import stat
import sys
import threading
import time
import uuid

import sminos as S

LOCK_WAIT_S = 10
EXIT_NO_SHEET = 3
EXIT_BUSY = 75
DOOR_LINES = 50
KEYS_MAX = 50
# What a pending outcome carries in either form of `show --json`, each string at most (I4): an imported question
# has no input bounds, and the keyed form goes through a hook's process call.
CUT_QUESTION, CUT_LABEL, CUT_HEADER, CUT_NAME = 2000, 200, 60, 200
NUDGE_WAIT_MS = 10000
KEYED_TEXT = 500

KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
ID_RE = re.compile(r"^q[1-9][0-9]{0,8}$")       # an id names at most q999999999: bounded, never cut
TIME_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$")
UPLOAD_RE = re.compile(r"^uploads/[A-Za-z0-9._-]{1,250}\.(png|jpg|jpeg|gif|webp)$")
KINDS = ("answer", "dismiss", "retract", "delivered")
BYS = ("page", "maws", "desk", "cli")
FIELDS = ("v", "key", "kind", "id", "revision", "picks", "text", "images", "target", "keys", "batch", "by", "at")
# A press's line (§W2): today's fields with `press` and `bound`, in the order the door writes them.
PRESS_FIELDS = FIELDS[:-1] + ("press", "bound", "at")
PRESS = "press.jsonl"     # a record's press file (§W1)
SET = 8                   # the published set's version this code knows (MANIFEST.json's `version`; `sheet version`)
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
SAFE_INT = (1 << 53) - 1  # the digest's numbers: 0 to 2^53 - 1, which both languages hold exactly (§W3)


class Busy(Exception):
    pass


# ------------------------------------------------------------------ where the record is


def sheet_root():
    return os.path.join(S.root(), "sheet")


def record_dir(session):
    return os.path.join(sheet_root(), session)


def lock_path(session):
    return os.path.join(sheet_root(), session + ".lock")


class Lock:
    """The record's lock: an exclusive flock on the file beside it, waited for at most LOCK_WAIT_S. The file is
    never unlinked: a process may hold its inode while another makes a new file at the path. `kind` ".log" is the
    projection's own lock for the record (`<storage session>.log.lock`, N17), never the record's. The record of a
    session whose move to another machine has taken it is had by nobody but that move (Busy at once): what is
    written here now would be left behind."""

    def __init__(self, session, kind=""):
        self.path = os.path.join(sheet_root(), session + kind + ".lock")
        self.session, self.kind = session, kind
        self.fd = None

    def __enter__(self):
        self._have()
        if not self.kind and self.session not in _log_held() and _taken(self.session):
            self.__exit__()
            raise Busy()
        return self

    def _have(self):
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except OSError as e:
                if e.errno not in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
                    raise
            if time.monotonic() >= deadline:
                os.close(self.fd)
                raise Busy()
            time.sleep(0.02)

    def __exit__(self, *_):
        try:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)


def _taken(storage):
    """Whether the record at `storage` is with its keeper's move (sminos.frozen), whichever session's directory it is
    in and whichever address it was asked for by. A projection that began before the move took it is waited for
    (sminos_home, under its lock), and takes off what it wrote."""
    if not S.marker_module().any_here():
        return False
    try:
        keeper = keeper_of(_state_of(storage))
    except (Unreadable, KeyError, TypeError, AttributeError):
        keeper = storage   # no record, or none that reads: its own address's
    return S.frozen(keeper)


# ------------------------------------------------------------------ a line


def _count(v, least):
    """A JSON integer at least `least`: 1.0 is the integer 1, as JSON Schema counts it; a boolean, an infinity and
    NaN are none."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    return (isinstance(v, int) or (math.isfinite(v) and v == int(v))) and v >= least


def _no_constant(name):
    raise ValueError("%s is not JSON" % name)


def loads(text):
    """JSON as a line is read: NaN and the infinities, which Python's decoder takes, are refused, and so is a value
    nested past what the decoder can follow."""
    try:
        return json.loads(text, parse_constant=_no_constant)
    except RecursionError:
        raise ValueError("nested too deep")


def _surrogate(v):
    """Whether a decoded JSON value holds a lone UTF-16 surrogate (an escape like \\ud83d without its pair)."""
    if isinstance(v, str):
        return any("\ud800" <= c <= "\udfff" for c in v)
    if isinstance(v, list):
        return any(_surrogate(x) for x in v)
    if isinstance(v, dict):
        return any(_surrogate(k) or _surrogate(x) for k, x in v.items())
    return False


def line_error(line):
    """Why an inbox line fails its schema (inbox-line.schema.json), or None."""
    if not isinstance(line, dict):
        return "a line is a JSON object"
    extra = sorted(set(line) - set(FIELDS))
    if extra:
        return "unknown field %s" % extra[0]
    if not (_count(line.get("v"), 1) and line["v"] == 1):
        return "v is 1"
    for f in ("key", "kind", "by"):
        if f not in line:
            return "%s is required" % f
    if not isinstance(line["key"], str) or not KEY_RE.fullmatch(line["key"]):
        return "key is 8 to 128 of [A-Za-z0-9._:-]"
    if line["kind"] not in KINDS:
        return "kind is one of %s" % ", ".join(KINDS)
    if line["by"] not in BYS:
        return "by is one of %s" % ", ".join(BYS)
    if "at" in line and not (isinstance(line["at"], str) and TIME_RE.fullmatch(line["at"])):
        return "at is a UTC time with milliseconds"
    if "id" in line and not (isinstance(line["id"], str) and ID_RE.fullmatch(line["id"])):
        return "id is q<n>, n at most 999999999"
    if "revision" in line and not _count(line["revision"], 1):
        return "revision is an integer from 1"
    if "picks" in line and not (isinstance(line["picks"], list) and len(line["picks"]) <= 12
                                and all(isinstance(p, str) for p in line["picks"])):
        return "picks are at most 12 labels"
    if "text" in line and not (isinstance(line["text"], str) and len(line["text"]) <= 20000):
        return "text is at most 20,000 characters"
    if "images" in line and not (isinstance(line["images"], list) and len(line["images"]) <= 8
                                 and all(isinstance(i, str) and UPLOAD_RE.fullmatch(i) for i in line["images"])):
        return "images are at most 8 uploads/<name>.png|jpg|jpeg|gif|webp, its name before the final dot 1 to 250 characters"
    for f in ("target", "batch"):
        if f in line and not (isinstance(line[f], str) and KEY_RE.fullmatch(line[f])):
            return "%s is a key" % f
    if "keys" in line and not (isinstance(line["keys"], list) and 1 <= len(line["keys"]) <= 200
                               and all(isinstance(k, str) and KEY_RE.fullmatch(k) for k in line["keys"])):
        return "keys are 1 to 200 keys"
    if _surrogate(line):          # last: every field is known by now, each a string or a list of strings
        return "a string holds a lone UTF-16 surrogate"
    kind = line["kind"]
    if kind == "answer":
        if "id" not in line or "revision" not in line:
            return "an answer names id and revision"
        if not line.get("picks") and not line.get("text"):
            return "an answer has picks or text"
    if kind == "dismiss" and "id" not in line:
        return "a dismissal names id"
    if kind == "retract" and "target" not in line:
        return "a retract names target"
    if kind == "delivered" and "keys" not in line:
        return "a delivered line names keys"
    return None


def press_error(line, stamped):
    """Why a line is not a press's line (§W2), or None. `stamped`: a line of the press file, which carries the door's
    `at`; as a caller hands it, a press's line names none."""
    if not isinstance(line, dict):
        return "a line is a JSON object"
    rest = {k: v for k, v in line.items() if k not in ("press", "bound")}
    why = line_error(rest)
    if why:
        return why
    if line["kind"] not in ("answer", "dismiss", "retract"):
        return "a press's line is an answer, a dismissal or a retract"
    p = line.get("press")
    if not (isinstance(p, dict) and set(p) == {"at"} and isinstance(p["at"], str) and TIME_RE.fullmatch(p["at"])):
        return "press is {at}, a UTC time with milliseconds"
    if stamped and "at" not in line:
        return "a line of the press file carries the door's at"
    if not stamped and "at" in line:
        return "a press's line names no at: the door stamps its own"
    if line["kind"] == "retract":
        return "a press's retract names no bound" if "bound" in line else None
    b = line.get("bound")
    if not (isinstance(b, dict) and set(b) == {"id", "revision", "digest"}):
        return "a press's %s carries bound {id, revision, digest}" % line["kind"]
    if not (isinstance(b["id"], str) and ID_RE.fullmatch(b["id"]) and b["id"] == line["id"]):
        return "bound.id is the line's id"
    if not _count(b["revision"], 1):
        return "bound.revision is an integer from 1"
    if not (isinstance(b["digest"], str) and DIGEST_RE.fullmatch(b["digest"])):
        return "bound.digest is 64 lowercase hex digits"
    if line["kind"] == "answer" and b["revision"] != line["revision"]:
        return "an answer's bound.revision is the line's revision"
    return None


def _canonical(v):
    """RFC 8785's form of the digest's value (§W3), or ValueError for a number it does not hold."""
    if v is None or isinstance(v, bool):
        return {None: "null", True: "true", False: "false"}[v]
    if isinstance(v, (int, float)):
        if isinstance(v, float) and not (math.isfinite(v) and v == int(v)):
            raise ValueError("not an integer")
        if not 0 <= v <= SAFE_INT:
            raise ValueError("out of range")
        return str(int(v))
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ",".join(_canonical(x) for x in v) + "]"
    return "{" + ",".join(json.dumps(k) + ":" + _canonical(v[k]) for k in sorted(v)) + "}"


def bound_value(q):
    """The value a question's digest is taken over (§W3; MAWS's `boundQuestion`), from the question as the record
    holds it, each lone surrogate written as U+FFFD; None where it cannot be built (an agent asker with no name)."""
    q = printable(q)
    a = q.get("asker")
    if isinstance(a, dict) and "name" not in a:
        return None
    opt = lambda o: {"label": o.get("label"), "description": o.get("description"),  # noqa: E731
                     "preview": o.get("preview"), "recommended": o.get("recommended") is True}
    ref = lambda r: {f: r.get(f) for f in ("sha256", "path", "kind", "lines", "startLine", "numLines",  # noqa: E731
                                            "mediaType")}
    return {"id": q.get("id"), "revision": q.get("revision"),
            "asker": a if a == "main" else {"agentId": a.get("agentId"), "name": a.get("name")},
            "question": q.get("question"), "header": q.get("header"),
            "options": [opt(o) for o in q.get("options") or []], "multiSelect": q.get("multiSelect"),
            "context": q.get("context"), "askedAt": q.get("askedAt"), "callId": q.get("callId"),
            "references": [ref(r) for r in q.get("references") or []]}


def question_digest(question):
    """The lowercase hex SHA-256 of the canonical form of bound_value(question) (§W3), or None where the question has
    no digest: its value cannot be built, or holds a number that is not an integer from 0 to 2^53 - 1."""
    value = bound_value(question)
    if value is None:
        return None
    try:
        text_ = _canonical(value)
    except (ValueError, TypeError, AttributeError):
        return None
    return hashlib.sha256(text_.encode("utf-8")).hexdigest()


def bound_meets(line, questions):
    """The open question a press's line names, where its bound meets it, revision and digest; else None."""
    q = next((q for q in questions if q.get("id") == line.get("id")), None)
    b = line.get("bound") or {}
    if q is None or b.get("revision") != q.get("revision") or b.get("digest") != question_digest(q):
        return None
    return q


def pick_error(line, questions):
    """Why an answer's picks are no labels of the question it answers at its current revision, or more than one
    on a single-select question (U2), or None."""
    if line.get("kind") != "answer":
        return None
    q = next((q for q in questions if q.get("id") == line.get("id")), None)
    if q is None or q.get("revision") != line.get("revision"):
        return None
    labels = [o.get("label") for o in q.get("options") or []]
    for p in line.get("picks") or []:
        if p not in labels:
            return "%s has no option %s at revision %d" % (q["id"], json.dumps(p, ensure_ascii=False)[:210],
                                                          q["revision"])
    if len(line.get("picks") or []) > 1 and not q.get("multiSelect"):
        return "%s takes one pick" % q["id"]
    return None


# ------------------------------------------------------------------ the reader (I4)


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _open_regular(path):
    """A file of the record opened for reading as `_state_of` opens state.json: no link followed and nothing that can
    block (a FIFO, a device), so a reader never waits on what another process put at the path. FileNotFoundError
    where it is not there; Unreadable where it is not a regular file or cannot be opened."""
    name = os.path.basename(path)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise
    except OSError as e:
        raise Unreadable("the record's %s could not be opened: %s" % (name, e))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Unreadable("the record's %s is not a file" % name)
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _read_regular_json(path):
    with _open_regular(path) as f:
        return json.loads(f.read().decode("utf-8"))


def _size(path):
    try:
        return os.path.getsize(path)
    except FileNotFoundError:
        return 0


def _tail(rec, offset, name="inbox.jsonl"):
    """A file's lines from `offset` to its last newline (bytes after it are a write that did not finish), and its size
    when read. A file shorter than `offset` is read from its end, as the step reads it. Raises Unreadable where the
    path holds no regular file (_open_regular)."""
    try:
        with _open_regular(os.path.join(rec, name)) as f:
            size = os.fstat(f.fileno()).st_size
            f.seek(min(offset, size))
            data = f.read()
    except FileNotFoundError:
        return [], 0
    end = data.rfind(b"\n")
    return (data[:end].split(b"\n") if end >= 0 else []), size


def _press_offset(state):
    return int((state.get("press") or {}).get("offset", 0))


def snapshot(session):
    """(state, inbox tail, press tail) read as one (J16): the record's identity, state, the inbox's tail and its size,
    the press file's tail, the inbox's size again, state again, the identity again; over while the identity, `seq` or
    the inbox's size moved, four times at most, then Busy (the caller reads again). The inbox only grows, so where its
    size held, what was read is the record as it stood when the press file was read; the identity (record_identity,
    never minted here: a reader writes nothing) keeps a record made again at the path, whose `seq` and inbox size can
    be the old one's, from pairing its tail with the old one's. A record with no press file is read as before, with
    no second look at the inbox. None when the session has no record; Unreadable where one of its files is no regular
    file."""
    rec = record_dir(session)
    path = os.path.join(rec, "state.json")
    for _ in range(4):
        identity = record_identity(rec)
        try:
            first = _read_regular_json(path)
        except FileNotFoundError:
            return None
        tail, size = _tail(rec, int(first["inbox"]["offset"]))
        pressed = os.path.lexists(os.path.join(rec, PRESS))
        ptail = _tail(rec, _press_offset(first), PRESS)[0] if pressed else []
        held = not pressed or _size(os.path.join(rec, "inbox.jsonl")) == size
        try:
            state = _read_regular_json(path)
        except FileNotFoundError:
            return None
        if state.get("seq") == first.get("seq") and held and record_identity(rec) == identity:
            return state, tail, ptail
    raise Busy()


def known_verdict(state, key):
    """A key's verdict (§W1): `laterVerdicts`' first, then `verdicts`', or None."""
    return (state.get("laterVerdicts") or {}).get(key) or (state.get("verdicts") or {}).get(key)


def queued_lines(state, tail, ptail=()):
    """The tails' valid lines whose key has no verdict and did not occur earlier, the inbox's then the press file's,
    in §W4's order: a line's key is taken before a press's answer is held to the labels of the question its bound
    meets (5c), so a press's line the step will skip there still holds its key, and a later line under it is set
    aside, as the step sets it aside. One whose bound meets no question is queued, and reads stale once applied."""
    seen, out = set(state.get("verdicts") or {}) | set(state.get("laterVerdicts") or {}), []
    questions = state.get("questions") or []
    for raw, pressed in [(r, False) for r in tail] + [(r, True) for r in ptail]:
        try:
            line = loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        if press_error(line, True) if pressed else (line_error(line) or pick_error(line, questions)):
            continue
        if line["key"] in seen:
            continue
        seen.add(line["key"])
        if pressed and line["kind"] == "answer":
            q = bound_meets(line, questions)
            if q is not None and pick_error(line, [q]):
                continue                  # 5c: skipped by the step, its key held
        out.append(line)
    return out


def changed(ref):
    """Whether a reference's or a video's file is no longer what was kept of it. A file in a macOS protected folder
    this process may not look at (sminos.withheld) is not looked at: nothing is claimed of it, rather than a privacy
    dialog raised for a mark (the scripts' CLAUDE.md, "macOS protected folders")."""
    if S.withheld(ref.get("abs") or ""):
        return False
    try:
        st = os.stat(ref["abs"])
    except OSError:
        return True
    return st.st_size != ref.get("size") or st.st_mtime_ns // 1000000 != ref.get("mtimeMs")


def _asker(a):
    return dict(a, name=str(a.get("name", ""))[:CUT_NAME]) if isinstance(a, dict) else a


def bounded(outcome):
    """A pending outcome as `show --json` carries it (I4): an answer's picks also as `places`, integers from 1
    among the options of the answered revision, read from the whole snapshot before any label is cut, since two
    labels can share their first 200 characters; then each string cut, the question at 2,000, its header at 60,
    each label and each pick at 200, a subagent's name at 200."""
    o = dict(outcome)
    q = dict(o.get("question") or {})
    labels = [str(x) for x in q.get("options") or []]
    if o.get("kind") == "answer":
        o["places"] = [labels.index(p) + 1 for p in o.get("picks") or [] if p in labels]
        o["picks"] = [str(p)[:CUT_LABEL] for p in o.get("picks") or []]
    q["question"] = str(q.get("question", ""))[:CUT_QUESTION]
    if "header" in q:
        q["header"] = str(q["header"])[:CUT_HEADER]
    q["options"] = [x[:CUT_LABEL] for x in labels]
    q["asker"] = _asker(q.get("asker"))
    o["question"] = q
    return o


def keyed(outcome):
    """An outcome as the keyed form carries it: its text the first KEYED_TEXT characters, `textCut` when it was
    longer (the record's `textFile` names the whole where it has one), so fifty keys stay far under the 4 MiB a
    hook's process call returns."""
    o = dict(outcome)
    if len(o.get("text") or "") > KEYED_TEXT:
        o["text"], o["textCut"] = o["text"][:KEYED_TEXT], True
    return o


KEEPER_MEMBERS = ("keeper", "keeperGen", "formerKeepers", "fallback")


def model(session, keys=None):
    """What `show --json` prints (I4), or None for no record. `keys` holds `sent` and `pending` to those keys and
    leaves `open`, `hidden` and `closed` out. `session` is the record's storage session (storage_of an address); the
    record's keeper members (§T2) are printed where it holds them."""
    got = snapshot(session)
    if got is None:
        return None
    state, tail, ptail = got
    queued = queued_lines(state, tail, ptail)
    retracted = {x["target"] for x in queued if x["kind"] == "retract"}
    cancelled = {x["key"] for x in queued if x["kind"] in ("answer", "dismiss") and x["key"] in retracted}
    live = [x for x in queued if x["key"] not in cancelled]
    pending_keys = {o["key"] for o in state.get("pending") or []}
    verdicts = state.get("verdicts") or {}

    sent = []
    for key in sorted(set(verdicts) | set(state.get("laterVerdicts") or {})):
        v = known_verdict(state, key)
        if v.get("verdict") == "applied":
            st = "accepted" if key in pending_keys else "delivered"
        else:
            # laterVerdicts' verdict is the key's (§W1), also where an earlier step applied a line of today's under
            # the key since and its outcome is pending: the entry is that verdict's, as show's schema states it
            st = v.get("verdict")
        sent.append({"key": key, "state": st, **v})
    for x in queued:
        s = {"key": x["key"], "kind": x["kind"], "state": "queued"}
        # projected by kind, as show's schema tells the three apart: a line may carry a field of another kind's,
        # which the line's schema allows and no reader shows
        if x["kind"] in ("answer", "dismiss"):
            s["id"] = x["id"]
            if x["key"] in cancelled:
                s["cancelled"] = True
        elif x["kind"] == "retract":
            s["target"] = x["target"]
        sent.append(s)
    pending = [bounded(o) for o in state.get("pending") or []]
    out = {"v": 1, "session": state.get("session", session), "seq": state.get("seq")}
    out.update({f: state[f] for f in KEEPER_MEMBERS if f in state})
    if keys is not None:
        want = set(keys)
        out["sent"] = [s for s in sent if s["key"] in want]
        out["pending"] = [keyed(o) for o in pending if o["key"] in want]
        return out

    hidden, open_ = [], []
    for q in state.get("questions") or []:
        dismissal = next((x for x in live if x["kind"] == "dismiss" and x["id"] == q["id"]), None)
        if dismissal is not None:
            hidden.append({"id": q["id"], "key": dismissal["key"]})
            continue
        s = dict(q)
        s["references"] = [dict(r, changed=changed(r)) for r in q.get("references") or []]
        if "videos" in q:
            s["videos"] = [dict(v, changed=changed(v)) for v in q["videos"]]
        s["handle"] = q["id"] if q.get("revision") == 1 else "%s@%d" % (q["id"], q["revision"])
        ans = next((x for x in live if x["kind"] == "answer" and x["id"] == q["id"]), None)
        if ans is not None:
            s["queued"] = {"key": ans["key"], "kind": "answer", "picks": ans.get("picks", []),
                           "text": ans.get("text", ""), "images": ans.get("images", []),
                           "revision": ans["revision"], "by": ans["by"]}
            if "at" in ans:
                s["queued"]["at"] = ans["at"]
            if "press" in ans:
                s["queued"]["press"] = ans["press"]
        open_.append(s)
    closed = {k: {f: c[f] for f in ("how", "at", "revision", "asker", "header", "receipt", "places", "deliveredAt",
                                     "reason")
                  if f in c}
              for k, c in (state.get("closed") or {}).items()}
    out.update({"open": open_, "hidden": hidden, "sent": sent, "pending": pending, "closed": closed})
    return out


def printable(v):
    """A value as the reader prints it: a lone UTF-16 surrogate in any string written as U+FFFD, so a record's string
    never makes `show` fail (I4)."""
    if isinstance(v, str):
        return "".join("\ufffd" if "\ud800" <= c <= "\udfff" else c for c in v) if _surrogate(v) else v
    if isinstance(v, list):
        return [printable(x) for x in v]
    if isinstance(v, dict):
        return {printable(k): printable(x) for k, x in v.items()}
    return v


SPACED = re.compile("\r\n|[\t\n\x0b\x0c\r\x85\u2028\u2029]")   # sheet-model.tsx's terminalText, as written there
CONTROLS = re.compile("[\x00-\x1f\x7f-\x9f]")


def terminal_safe(v):
    """A string written by someone else as a terminal may print it, as the mod draws one (sheet-model.tsx's
    terminalText): CRLF one break, each line break and a tab a space, every other C0, DEL and C1 character (ESC
    among them, so no escape sequence) taken out. For a human-facing print only; what is stored, and every JSON
    output, keep the string as written."""
    return CONTROLS.sub("", SPACED.sub(" ", v))


def text(m, asked=None):
    """`show` without --json: a question a block, then what is hidden and what waits for delivery. What a model or a
    person wrote is printed terminal_safe, one line each, but for a question's own lines, kept and indented. Asked
    under an address that is not the keeper's (C8), it says first which session keeps the sheet; a sheet that fell
    back says so; an outcome held at the keeper change and one not delivered are each said in their own words. An
    option whose preview is HTML ends `(HTML preview)` (C9's Track H, V11): what it is, and no byte of any preview. A
    video is a `video: <path>` line in its place among the `file:` lines (C9's Track V, V11): its `place` is where it
    stood among the entry's references."""
    lines = []
    keeper = m.get("keeper") or m["session"]
    if asked is not None and asked != keeper:
        lines.append("kept by %s" % keeper)
    if m.get("fallback"):
        lines.append("the conversation moved on to %s; this sheet takes no more answers" % m["fallback"]["successor"])
    for q in m["open"]:
        head = q["handle"]
        if isinstance(q.get("asker"), dict):
            head += "  asked by the subagent %s (%s)" % (terminal_safe(q["asker"].get("name") or "?"),
                                                         terminal_safe(str(q["asker"].get("agentId"))))
        if q.get("header"):
            head += "  " + terminal_safe(q["header"])
        lines.append(head)
        # A question's own lines (LF) stay, where `show` is read in full; each after the first is indented under
        # it, so none can start a line that reads as a field or another question. A CR is dropped.
        first, *more = q["question"].replace("\r", "").split("\n")
        lines.append("  " + terminal_safe(first))
        lines += ["    " + terminal_safe(x) for x in more]
        for i, o in enumerate(q.get("options") or [], 1):
            lines.append("  %d. %s%s%s" % (i, terminal_safe(o["label"]),
                                           "  (recommended)" if o.get("recommended") else "",
                                           "  (HTML preview)" if o.get("previewFormat") == "html" else ""))
        if q.get("multiSelect"):
            lines.append("  (pick any number)")
        files = list(q["references"])
        for v in sorted(q.get("videos") or [], key=lambda v: v["place"]):
            files.insert(v["place"] - 1, v)
        for r in files:
            if r.get("kind") == "video":
                lines.append("  video: %s%s" % (terminal_safe(r["path"]),
                                                 "  (changed since asked)" if r.get("changed") else ""))
                continue
            where = r["path"] + (":%d-%d" % tuple(r["lines"]) if r.get("lines") else "")
            lines.append("  file: %s%s" % (terminal_safe(where), "  (changed since asked)" if r.get("changed") else ""))
        if q.get("queued"):
            x = q["queued"]
            said = ", ".join(terminal_safe(p) for p in x["picks"])
            if x["text"]:
                # Cleaned, then quoted: a line break is a space, never a literal \n.
                said += (" · " if said else "") + json.dumps(terminal_safe(x["text"]), ensure_ascii=False)
            lines.append("  queued (%s): %s" % (x["key"], said))
        lines.append("")
    if not m["open"]:
        lines += ["no open questions", ""]
    if m["hidden"]:
        lines.append("dismissed, not yet applied: %s" % ", ".join(h["id"] for h in m["hidden"]))
    for words, these in (
            ("accepted, not yet delivered", [o for o in m["pending"] if "seam" not in o and "notDelivered" not in o]),
            ("accepted, delivery before the move not confirmed", [o for o in m["pending"] if "seam" in o]),
            ("accepted, not delivered (the conversation moved on)", [o for o in m["pending"] if "notDelivered" in o])):
        if these:
            lines.append("%s: %s" % (words, ", ".join(o["id"] for o in these)))
    return "\n".join(lines).rstrip("\n")


# ------------------------------------------------------------------ a conversation that moves (MAWS's C8)
#
# A record is one conversation's across the engine's moves (sminos_sheet_step's docstring has the roles and the
# transitions): its directory and `session` never change, `keeper` names the session that keeps it once another
# does, and a pointer, `sheet/.keepers/<session>` (one line, the storage session's id), finds it from a session that
# is not its storage session. The record is the truth and the pointer an index: a pointer whose record does not name
# its session back, as keeper or former keeper, means nothing.

EXIT_FELL_BACK = 5            # put: the record fell back (§T5); nothing appended
EXIT_KEEPER_CHANGED = 6       # put --keeper: the keeper the put was judged for keeps it no more; nothing appended
KEEPERS = ".keepers"          # in sheet/: the pointers
TODAY = ".today"              # in sheet/: a fork's evidence that its start chose today's tool (N13)
ROW_TAG = b'"continued-in"'   # the bytes a line holds for the row's reader to decode it
ROW_BLOCK = 1 << 20           # the row's reader reads backward this much at a time
MOVE_POLL_S = 0.1             # the probe's `--wait`, polled
SEAM_KEYS = 200               # effects.seam.keys: the first of the held keys, beside their count
FALLBACK_KEYS = 5000          # a fallback event's `searched`, and `landed`, at most
POINTER_STALE_S = 3600        # a pointer no record names back, past this, is the sweep's to remove


def pointer_path(session):
    return os.path.join(sheet_root(), KEEPERS, session)


def today_path(session):
    return os.path.join(sheet_root(), TODAY, session)


def daemon_file():
    """`daemon/sheet.json`: written by a daemon of this version at its loop's start (sminos_daemon.cmd_run), so a
    transition can tell it from an earlier one (N9)."""
    return os.path.join(S.root(), "daemon", "sheet.json")


def keeper_of(state):
    return STEP().keeper_of(state)


def _sessions_of(state):
    """Every session the record names: its storage session, its former keepers, its keeper."""
    return [state["session"]] + list(state.get("formerKeepers") or []) + [keeper_of(state)]


def _pointed(session):
    """The storage session a session's pointer names, or None: a regular file (no link followed) holding one engine
    session id and a newline."""
    try:
        fd = os.open(pointer_path(session), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None                   # a FIFO, a device, a directory: no pointer, and nothing waited on
        raw = os.read(fd, 128)
    except OSError:
        return None
    finally:
        os.close(fd)
    text_ = raw.decode("ascii", "replace")
    text_ = text_[:-1] if text_.endswith("\n") else text_
    return text_ if S.UUID_RE.fullmatch(text_) and text_ != session else None


def _write_pointer(session, storage):
    """The pointer, whole or not at all, before the replace that makes it mean anything (N5)."""
    d = os.path.join(sheet_root(), KEEPERS)
    os.makedirs(d, mode=0o700, exist_ok=True)
    _write_file(d, session, (storage + "\n").encode())


def _unlink(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


class Unreadable(Exception):
    """A record that is there and cannot be read as one: not an absent record."""


def _state_of(storage):
    """The record's state, None where there is none (no directory, no state.json). Raises Unreadable where its
    directory or state.json is not of its kind (a link, a FIFO: checked before anything is opened, and opened so
    that nothing blocks) or does not read as a record."""
    rec = record_dir(storage)
    path = os.path.join(rec, "state.json")
    try:
        if not stat.S_ISDIR(os.lstat(rec).st_mode):
            raise Unreadable("the record %s is not a directory" % rec)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Unreadable("the record's state.json could not be opened: %s" % e)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Unreadable("the record's state.json is not a file")
        with os.fdopen(fd, "rb", closefd=False) as f:
            state = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        raise Unreadable("the record's state.json could not be read: %s" % e)
    finally:
        os.close(fd)
    if not (isinstance(state, dict) and isinstance(state.get("session"), str)):
        raise Unreadable("the record's state.json is no record's")
    return state


def resolve_record(session, exact=False):
    """The record a session has a role on (§T5): {storage, role, keeper, keeperGen, fallback}, or None. By its
    pointer first, verified against the record it names, then its own directory. `role` is `keeper` where the record
    names it so and has not fallen back, else `predecessor` (its storage session once another keeps it, a former
    keeper, or a keeper whose record fell back). A record that is there and cannot be read answers its storage
    session with `role` and `keeper` None and `unreadable` (why): never absent, so no caller takes it for none.
    `exact`: the session is a storage session, and only its own directory is read (`put --storage`)."""
    by_pointer = None if exact else _pointed(session)
    for storage in ([by_pointer] if by_pointer else []) + [session]:
        try:
            state = _state_of(storage)
        except Unreadable as e:
            return {"storage": storage, "role": None, "keeper": None, "keeperGen": 0, "fallback": None,
                    "unreadable": str(e)}
        if state is None:
            continue
        keeper = keeper_of(state)
        if storage != session and session != keeper and session not in (state.get("formerKeepers") or []):
            continue
        fb = state.get("fallback")
        return {"storage": storage, "role": "keeper" if keeper == session and not fb else "predecessor",
                "keeper": keeper, "keeperGen": state.get("keeperGen", 0), "fallback": fb}
    return None


def storage_of(session):
    """The storage session of the record an address names, the address itself where it names none."""
    r = resolve_record(session)
    return r["storage"] if r else session


def keeps_record(session):
    """Whether the session is the keeper of a record (its own, or another's by its pointer), fallen back or not:
    the session the cleanup judges a record by (N16)."""
    r = resolve_record(session)
    return r is not None and r["keeper"] == session


def holds_role(session):
    """Whether the session has a record directory or a pointer: what keeps the files the cleanup looks at."""
    return has_record(session) or os.path.lexists(pointer_path(session))


def _row(raw, own):
    try:
        r = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not (isinstance(r, dict) and r.get("type") == "continued-in" and r.get("sessionId") == own):
        return None
    to = r.get("continuedInSessionId")
    return to if isinstance(to, str) and S.UUID_RE.fullmatch(to) and to != own else None


def moved_to(path, to=None):
    """The last continued-in row of the transcript at `path` (N2): {to, at}, `at` the byte offset of the row's
    line, or None for none (and for no file). With `to`, the last row naming that session (the seam's: the row that
    names the keeper, whatever rows came after it). A row is a complete line that holds the row's tag and is an object of
    `type` continued-in whose `sessionId` is the file's own session (its name) and whose `continuedInSessionId` is
    another engine session id; anything else is passed over. The file is read backward in blocks, with no bound,
    and only a line holding the tag is decoded. A file that cannot be read raises OSError: not read, which is not
    "no row"."""
    try:
        f = open(path, "rb")
    except FileNotFoundError:
        return None
    with f:
        return _last_row_in(f, path, os.fstat(f.fileno()).st_size, 0, to)


def _own_of_path(path):
    own = os.path.basename(path)
    return own[:-len(".jsonl")] if own.endswith(".jsonl") else own


def _last_row_in(f, path, size, floor, to=None):
    """moved_to's search of the open file `f`, backward from `size` down to `floor` (a line's start)."""
    own = _own_of_path(path)
    pos = size
    head = b""                         # what follows the block: the start of a line that began before it
    while True:
        take = min(ROW_BLOCK, pos - floor)
        pos -= take
        f.seek(pos)
        block = f.read(take)
        if len(block) != take:
            raise OSError(errno.EIO, "%s changed while it was read" % path)
        data = block + head
        if pos > floor and b"\n" not in data:
            head = data
            continue
        first = 0 if pos == floor else data.index(b"\n") + 1     # the lines wholly in `data` start here
        hi = len(data)
        while True:
            i = data.rfind(ROW_TAG, first, hi)
            if i < 0:
                break
            start = data.rfind(b"\n", 0, i) + 1
            end = data.find(b"\n", i)
            if end >= 0:              # a line the file's end cut is no row
                named = _row(data[start:end], own)
                if named is not None and (to is None or named == to):
                    return {"to": named, "at": pos + start}
            hi = start
        if pos == floor:
            return None
        head = data[:first]


def _moved_to_since(path, seen):
    """moved_to(path) across one probe's polls (N11's wait): `seen` holds, for each file read, its identity, its size,
    where the line its end cut begins, and the row found. A file of the same identity is read again only from that
    line, and only once it grew; one replaced or cut short is read whole."""
    try:
        f = open(path, "rb")
    except FileNotFoundError:
        seen.pop(path, None)
        return None
    with f:
        st = os.fstat(f.fileno())
        ident, size = (st.st_dev, st.st_ino), st.st_size
        known = seen.get(path)
        if known is not None and known[0] == ident and known[1] <= size:
            if known[1] == size:
                return known[3]
            row = _last_row_in(f, path, size, known[2]) or known[3]
        else:
            row = _last_row_in(f, path, size, 0)
        seen[path] = (ident, size, _cut_line(f, size), row)
        return row


def _cut_line(f, size):
    """Where the line the file's end cuts begins: `size` for a file that ends with a newline (or is empty)."""
    pos = size
    while pos > 0:
        take = min(ROW_BLOCK, pos) if pos < size else 1
        pos -= take
        f.seek(pos)
        block = f.read(take)
        i = block.rfind(b"\n")
        if i >= 0:
            return pos + i + 1
    return 0


def _records():
    """The storage sessions that have a record under sheet/, in order: one whose state.json is there in any form,
    so discovery meets a record it cannot read (_state_of says so) and does not pass it over unseen."""
    root = sheet_root()
    try:
        names = os.listdir(root)
    except OSError:
        return []
    return sorted(n for n in names if S.UUID_RE.fullmatch(n) and os.path.lexists(os.path.join(root, n, "state.json")))


def _transcript_of(session, beside=""):
    """A session's transcript: `<session>.jsonl` beside `beside` where given and there, else as the index finds it,
    a miss looked for again as the directories are now (sminos.transcript_now), else ""."""
    if beside:
        path = os.path.join(os.path.dirname(beside), session + ".jsonl")
        if os.path.exists(path):
            return path
    return S.transcript_now(session)


def find_move(session, transcript="", seen=None):
    """The record a move hands to `session` (§T4): {storage, keeper, keeperGen, at, path}, or None. Of the records
    that name `session` in no role and have not fallen back (or fell back to it), the one whose keeper's transcript's
    last row names it; with `transcript` (the session's own), only keepers whose transcript is beside it are read.
    A record or a keeper's transcript that cannot be read, where no other names the session, raises OSError (not
    read): what could not be read might have named it, so "no move" is not known. `seen` (a dict, kept across one
    probe's polls): each keeper's transcript is read again only where it grew or was replaced (_moved_to_since)."""
    failed = None
    for storage in _records():
        try:
            state = _state_of(storage)
        except Unreadable as e:
            failed = OSError("the record of %s could not be read: %s" % (storage, e))
            continue                      # never adopted or fallen back from; and it may have been the one
        if state is None:
            continue
        fb = state.get("fallback")
        if session in _sessions_of(state) or fb and fb.get("successor") != session:
            continue
        keeper = keeper_of(state)
        path = os.path.join(os.path.dirname(transcript), keeper + ".jsonl") if transcript \
            else S.transcript_now(keeper)
        if not path:
            continue
        try:
            row = moved_to(path) if seen is None else _moved_to_since(path, seen)
        except OSError as e:
            failed = OSError("the transcript %s of %s, keeper of %s, could not be read: %s"
                             % (path, keeper, storage, e))
            continue
        if row is not None and row["to"] == session:
            return {"storage": storage, "keeper": keeper, "keeperGen": state.get("keeperGen", 0), "at": row["at"],
                    "path": path}
    if failed is not None:
        raise failed
    return None


def _row_holds(found, session):
    """Whether the row a move was found by is still the last of its keeper's transcript, naming `session` at the
    same offset: read again under the record's lock, just before a transition (a row written meanwhile supersedes
    it). Raises OSError where the transcript cannot be read."""
    row = moved_to(found["path"])
    return row is not None and row["to"] == session and row["at"] == found["at"]


def due(session):
    """What a move to `session` makes due (N12): ("adopt", None), or ("fallback", "asked" | "today"). Decided of the
    session's own record: one that holds a question, a pending outcome or a closed entry is `asked`; else
    `sheet/.today/<session>` is `today`; else adoption. A session that keeps another's record, is a predecessor, or
    whose own record fell back is `asked` too: a record is never adopted onto one with a role elsewhere, and none is
    deleted for it. A staged call and an inbox line are neither: an adopting start forgets the one, and the other can
    act only on a question the record holds. ("unknown", why) where the session's record (its own, or the one its
    pointer names) cannot be read: neither transition is made on what was not read."""
    r = resolve_record(session)
    if r is not None and "unreadable" in r:
        return "unknown", r["unreadable"]
    if r is not None and (r["storage"] != session or r["role"] != "keeper"):
        return "fallback", "asked"          # a role elsewhere, or a record that fell back
    try:
        own = _state_of(session) if r is not None else None
    except Unreadable as e:
        return "unknown", str(e)
    return _due_of(session, own)


def holds_nothing(state):
    """Whether a record holds no question, no pending outcome and no closed entry: the one record a move's adoption
    deletes (_due_of), and so the one a press's call is refused on (J14). A record that held one never stops: a
    closed entry is kept for its life. One predicate for both, so the two rules cannot drift apart."""
    return not (state and (state.get("questions") or state.get("pending") or state.get("closed")))


def _due_of(session, own):
    """due() of the session's own record `own` (None for none), as the adopting start has drained it."""
    if not holds_nothing(own):
        return "fallback", "asked"
    if os.path.lexists(today_path(session)):
        return "fallback", "today"
    return "adopt", None


def _earlier_daemon():
    """Whether a daemon runs (its run lock held) that `daemon/sheet.json` does not name: an earlier one (N9). The lock
    is tested shared and let go at once; nothing is created."""
    try:
        f = open(os.path.join(S.root(), "daemon", "run.lock"), "rb")
    except FileNotFoundError:
        return False
    with f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
            return False
        except OSError:
            pass
        held = f.read(200)
    m = re.match(rb"pid ([0-9]+)", held)
    try:
        d = _read_json(daemon_file())
    except (OSError, ValueError):
        return True
    return not (m and isinstance(d, dict) and d.get("keepers") == 1 and d.get("pid") == int(m.group(1)))


def _marker(name):
    """The pid a surface's `<name>.keepers` holds, or None (N27)."""
    try:
        with open(os.path.join(surfaces_dir(), name + ".keepers"), "rb") as f:
            raw = f.read(32)
    except OSError:
        return None
    m = re.fullmatch(rb"([0-9]{1,10})\n?", raw)
    return int(m.group(1)) if m else None


def waits(keeper, now=None):
    """Why neither transition may be made now (N8, N9, N27), or None: a module before C8 may act on the record (the
    keeper's start receipt lacks `fence` and the keeper runs), a daemon `daemon/sheet.json` does not name runs, or an
    alive registration has no marker naming its pid."""
    try:
        r = _read_json(os.path.join(staging_dir(keeper), RECEIPT))
    except (OSError, ValueError):
        r = None
    if not (isinstance(r, dict) and r.get("fence") == 1) and S.running_now(keeper):
        return "an earlier module runs %s" % keeper[:8]
    if _earlier_daemon():
        return "an earlier sminos daemon runs"
    for name, reg in _registrations(now):
        if reg["alive"] and _marker(name) != reg["pid"]:
            return "the surface %s does not read keepers" % name
    return None


# ------------------------------------------------------------------ the door (I3)


def _now_ms():
    return S.now(ms=True)


def read_lines(data):
    try:
        raw = data.decode("utf-8")
    except UnicodeDecodeError:
        S.die("sheet put: stdin is not UTF-8")
    lines = []
    for n, chunk in enumerate(raw.split("\n"), 1):     # JSON lines: LF alone ends one (U+2028 is text)
        if not chunk.strip():
            continue
        try:
            lines.append(loads(chunk))
        except ValueError as e:
            S.die("sheet put: line %d is not JSON: %s" % (n, e))
    if not lines:
        S.die("sheet put: no lines on stdin (one JSON object a line)")
    if len(lines) > DOOR_LINES:
        S.die("sheet put: %d lines; a call of the door takes at most %d" % (len(lines), DOOR_LINES))
    return lines


def _regular(path):
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


# What a record holds at each of its own paths: a link, or another kind of file, there would carry a write (a
# human's answer, the state, a reference's body) outside the record.
RECORD_KINDS = (("inbox.jsonl", stat.S_ISREG, "file"), (PRESS, stat.S_ISREG, "file"),
                ("state.json", stat.S_ISREG, "file"),
                ("refs", stat.S_ISDIR, "directory"), ("texts", stat.S_ISDIR, "directory"),
                ("uploads", stat.S_ISDIR, "directory"), ("videos", stat.S_ISDIR, "directory"),
                ("closed", stat.S_ISDIR, "directory"))


def record_problem(rec):
    """Why the record at `rec` cannot be written as one, by lstat (no link followed): the record directory, or a
    file or directory of it, is a link or another kind than the record keeps there. None when it is sound, or not
    there yet. Checked under the lock, before anything is written."""
    try:
        if not stat.S_ISDIR(os.lstat(rec).st_mode):
            return "the record %s is not a directory" % rec
    except FileNotFoundError:
        return None
    for rel, kind, name in RECORD_KINDS:
        try:
            mode = os.lstat(os.path.join(rec, rel)).st_mode
        except FileNotFoundError:
            continue
        if not kind(mode):
            return "the record's %s is not a %s" % (rel, name)
    return None


def append(session, lines, progress=None, judged=None, own=None, took=None, exact=False):
    """Appends the lines under the lock, whole or not at all. Returns the lines as written. `progress` (a dict), when
    given, holds `writing` True from the first byte written until the call is cut back again: a caller interrupted
    with it True cannot know whether the lines stay. `session` is the address the caller named, any session of a
    record (§T5); it is resolved again under the record's lock. `exact`: `session` is the storage session itself,
    resolved through nothing (`put --storage`). There a record whose keeper and generation are not `judged` (keeper,
    keeperGen), the pair a put was authorized for, takes nothing (exit 6, N28), nor, after that, does a record that
    fell back (exit 5); each prints its object on standard output. `own`: the verb of a CLI command its session may
    not order on its own sheet (U12), judged again by the state read under the lock, so an adoption since the
    command's first look is not appended to (C8, N15).

    A press's call (§W5: every line carries `press`) is judged by press_error, goes to the press file, and is taken
    only by a record that holds something (holds_nothing, J14); an answer's picks are checked only against the
    question its bound meets (J9). The record's nonce is minted before a press's line is written, and a call
    whose record cannot be given one is refused, nothing appended: a record that holds a press's line has a nonce.
    `took` (a dict), when given, is filled under the lock for what `put` prints (J15): `rec`, the record's `identity`
    and `verdicts`, each key's verdict as the record held it."""
    asked = session
    batch = uuid.uuid4().hex if len(lines) > 1 else None
    pressed = [isinstance(x, dict) and "press" in x for x in lines]
    press_call = all(pressed)
    if any(pressed) and not press_call:
        S.die("sheet put: a call holds a press's lines or lines of today's, never both; nothing appended")
    stamped = []
    for n, line in enumerate(lines, 1):
        why = press_error(line, False) if press_call else line_error(line)
        if why:
            S.die("sheet put: line %d refused: %s; nothing appended" % (n, why))
        line = dict(line)
        if press_call:
            line["at"] = _now_ms()        # the door's own clock on every press's line, beside press.at
            if "bound" in line:
                line["bound"] = dict(line["bound"], revision=int(line["bound"]["revision"]))
        else:
            line.setdefault("at", _now_ms())
        if "revision" in line:
            line["revision"] = int(line["revision"])
        if batch is not None:
            line["batch"] = batch
        stamped.append({f: line[f] for f in (PRESS_FIELDS if press_call else FIELDS) if f in line})
    try:
        for _ in range(3):
            # The record the address names, named again under its lock: an adoption or a removal between the two
            # moves it, and the lines go only to the record the address names while they are appended. A storage
            # named exactly never moves.
            storage = asked if exact else storage_of(asked)
            rec = record_dir(storage)
            with Lock(storage):
                if not exact and storage_of(asked) != storage:
                    continue
                why = record_problem(rec)
                if why:
                    S.die("sheet put: %s; nothing appended" % why, 1)
                try:
                    state = _read_json(os.path.join(rec, "state.json"))
                except FileNotFoundError:
                    S.die("no sheet: %s has no question sheet on this machine" % asked, EXIT_NO_SHEET)
                if own is not None:
                    _own_of(asked, state, own)
                # A put judged for another keeper or generation learns that first, and nothing of a successor: the
                # caller that judged it on an earlier keeper is told only that the keeper changed (N28).
                now_held = (keeper_of(state), state.get("keeperGen", 0))
                if judged is not None and tuple(judged) != now_held:
                    print(json.dumps({"session": asked, "keeper": now_held[0], "keeperGen": now_held[1]}), flush=True)
                    S.die("sheet put: %s's sheet is kept by %s at generation %d, not by the keeper the put was judged "
                          "for; nothing appended" % (asked, now_held[0], now_held[1]), EXIT_KEEPER_CHANGED)
                fb = state.get("fallback")
                if fb:
                    print(json.dumps({"session": asked, "fallback": {"successor": fb.get("successor"),
                                                                     "why": fb.get("why")}}), flush=True)
                    S.die("sheet put: %s's conversation moved on to %s; its sheet takes no more answers"
                          % (asked, fb.get("successor")), EXIT_FELL_BACK)
                if press_call and holds_nothing(state):
                    S.die("sheet put: %s's sheet holds no question, no outcome and nothing closed: a press names "
                          "something its person was shown; nothing appended" % asked)
                questions = state.get("questions") or []
                uploads = os.path.join(rec, "uploads")
                for n, line in enumerate(stamped, 1):
                    if press_call:
                        q = bound_meets(line, questions) if line["kind"] == "answer" else None
                        why = pick_error(line, [q]) if q is not None else None
                    else:
                        why = pick_error(line, questions)
                    if why is None and line.get("images") and os.path.islink(uploads):
                        why = "uploads/ is not a directory of the record"
                    for img in line.get("images") or []:
                        if why is None and not _regular(os.path.join(rec, img)):
                            why = "%s is not a file in the record" % img
                    if why:
                        S.die("sheet put: line %d refused: %s; nothing appended" % (n, why))
                identity = None
                if press_call:
                    # The record's nonce before any press's line is written, so every record that holds one has a
                    # nonce: what tells a reader's snapshot (J16) and what put prints (J15) the record from one made
                    # again at its path on the same inode. Not had: nothing appended, and a retry is safe.
                    try:
                        identity = record_identity(rec, mint=True)
                    except OSError as e:
                        S.die("sheet put: the record's identity could not be made (%s); nothing appended" % e, 1)
                    if not (identity and identity[2]):
                        S.die("sheet put: the record's identity could not be read; nothing appended", 1)
                data = "".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in stamped).encode()
                name, offset = (PRESS, _press_offset(state)) if press_call else \
                    ("inbox.jsonl", state["inbox"]["offset"])
                try:
                    fd = os.open(os.path.join(rec, name),
                                 os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
                except OSError as e:
                    S.die("sheet put: the %s could not be opened (%s); nothing appended"
                          % ("press file" if press_call else "inbox", e), 1)
                try:
                    st = os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode):
                        S.die("sheet put: the record's %s is not a file; nothing appended" % name, 1)
                    size = st.st_size
                    if size < offset:
                        # Shorter than the offset the step committed (an unclean stop kept its last appends from the
                        # disk, every one of them applied): the call goes at the offset, the bytes before it blank
                        # lines, so the step reads it, and only it.
                        data = b"\n" * (offset - size) + data
                    elif size > offset and os.pread(fd, 1, size - 1) != b"\n":
                        # What an unfinished write left becomes a line of its own. One below the offset (an inbox the
                        # step read from its cut end) is never read: the call goes at the offset as it is.
                        data = b"\n" + data
                    # One write; should it come back short, the rest follows while the lock is still held, so no drain
                    # sees part of the call. Should the file refuse more, it is cut back to its length before the call:
                    # nothing of the call stays, and the caller is told so.
                    done = 0
                    if progress is not None:
                        progress["writing"] = True
                    try:
                        while done < len(data):
                            n = os.write(fd, data[done:])
                            if n <= 0:
                                raise OSError(errno.EIO, "the inbox took no more bytes")
                            done += n
                        os.fsync(fd)
                    except OSError as e:
                        os.ftruncate(fd, size)
                        os.fsync(fd)
                        if progress is not None:
                            progress["writing"] = False
                        S.die("sheet put: the %s could not be written (%s); nothing appended"
                              % ("press file" if press_call else "inbox", e), 1)
                finally:
                    os.close(fd)
                if took is not None and press_call:
                    # What `put` prints is bound to this record (J15): its identity, and each key's verdict now.
                    took.update(rec=rec, identity=identity,
                                verdicts={x["key"]: known_verdict(state, x["key"]) for x in stamped
                                          if known_verdict(state, x["key"]) is not None})
            if any(x["kind"] == "answer" for x in stamped):
                # Outside the record lock. The hint only saves a scan for unrelated nudges; the files are the debt.
                with contextlib.suppress(OSError):
                    path = answer_hint()
                    with open(path, "a"):
                        pass
                    os.utime(path)
                S.nudge_daemon()
            return stamped
    except Busy:
        pass
    S.die("sheet put: %s's sheet is busy (its lock was not had in %d s, or it kept moving); send again"
          % (asked, LOCK_WAIT_S), EXIT_BUSY)


def answer_hint():
    return os.path.join(S.root(), "daemon", "sheet-answers")


def owed_answers(storage):
    """A keeper and the keys that need a turn, across both queues and the applied record. A retract in either
    queue cancels a queued key, never an applied one. Exclude a delivery already queued for the next step too."""
    if record_problem(record_dir(storage)):
        return None, set()
    got = snapshot(storage)
    if got is None:
        return None, set()
    state, tail, press = got
    if state.get("fallback") or state.get("session") != storage:
        return None, set()
    step = STEP()
    pending = {o["key"] for o in state["pending"] if step.is_answer(o) and not step.held(o) and not step.sent(o)}
    lines = queued_lines(state, tail, press)
    cancelled = {x["target"] for x in lines if x["kind"] == "retract"}
    delivered = {key for x in lines if x["kind"] == "delivered" for key in x["keys"]}
    queued = {x["key"] for x in lines if x["kind"] == "answer"}
    return keeper_of(state), (queued - cancelled) | (pending - delivered)


def nudge(session, keys):
    """The session's verdicts for `keys` from its bridge's `sheet` op: {key: Verdict}, empty when none came (no
    bridge, a bridge that does not know the op, a session not under the sheet, no answer in time). The bridge's
    client is imported only when a socket is there, so a stopped session's door imports neither."""
    sock = os.path.join(S.root(), "bridge", session + ".sock")
    if not os.path.exists(sock):
        return {}
    C = S.control_module()
    try:
        r = C.post_command(sock, {"op": "sheet", "keys": keys}, NUDGE_WAIT_MS)
    except C.Unanswered:
        return {}
    if r is None:
        return {}
    status, out = r
    if status != 200 or not isinstance(out, dict) or not out.get("ok"):
        return {}
    verdicts = (out.get("result") or {}).get("verdicts")
    return {k: v for k, v in verdicts.items() if isinstance(v, dict) and isinstance(v.get("verdict"), str)} \
        if isinstance(verdicts, dict) else {}


def put(session, data, wait=True, judged=None, own=None, exact=False):
    """The door under an address (§T5): the session asked, whatever its role on the record; with `exact`, the record
    whose directory `session` is, and no other (`--storage`)."""
    took = {}
    lines = append(session, read_lines(data), judged=judged, own=own, took=took, exact=exact)
    return told(session, lines, wait, took if "rec" in took else None, exact=exact)


def _verdicts_again(took, keys):
    """The verdicts for `keys` the record a press's lines were appended to holds now, read only while it is provably
    that record, before and after the read (J15); None where it is gone, replaced or cannot be told."""
    rec, identity = took["rec"], took["identity"]
    try:
        if same_record(record_identity(rec), identity) is not True:
            return None
        state = _read_regular_json(os.path.join(rec, "state.json"))
        if same_record(record_identity(rec), identity) is not True:
            return None
    except (OSError, ValueError, Unreadable):
        return None
    return {k: known_verdict(state, k) for k in keys if known_verdict(state, k) is not None}


def told(session, lines, wait=True, took=None, exact=False):
    """What `put` prints for lines the door appended: each key's verdict from the bridge of the session that keeps
    the record `session` names (C8; with `exact`, the record whose directory it is, and only where that keeper's own
    address names it), `queued` for one none came back for. For a press's lines (`took`, filled under the append's
    lock) the bridge only wakes the session: each key's verdict is read from the record the lines went to, else the
    one it held at the append, else `queued` (J15)."""
    keys = list(dict.fromkeys(x["key"] for x in lines))
    r = resolve_record(session, exact)
    keeper = (r or {}).get("keeper") or session
    if exact and not (S.UUID_RE.fullmatch(keeper) and storage_of(keeper) == session):
        # A bridge drains the record its own session resolves to: a keeper whose address names another record would
        # drain that one and answer for it, so no bridge is asked and the lines read queued (#783).
        wait = False
    verdicts = nudge(keeper, keys) if wait else {}
    if took is not None:
        verdicts = dict(took["verdicts"], **(_verdicts_again(took, keys) or {}))
    results = []
    for x in lines:
        v = verdicts.get(x["key"])
        results.append({"key": x["key"], "state": "queued"} if v is None
                       else {"key": x["key"], "state": v["verdict"], **v})
    return {"session": session, "results": results}


# ------------------------------------------------------------------ surfaces (X4; I8; C6.4)

SURFACE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
HEARTBEAT_S = 30
SURFACE_URL_MAX = 2000
# A version-2 registration's (the set's schema/surface.v2.schema.json): its url an address with no query, no fragment
# and no white space as ECMA-262's `\s` reads it (spelled out: Python's `\s` is another set), and its projects' ids.
REMOTE_URL_RE = re.compile(r"https?://[^\t\n\x0b\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff?#]+")
PROJECT_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")
SURFACE_PROJECTS = 256
SURFACE_V2 = frozenset(("v", "name", "pid", "url", "reach", "heartbeatAt", "projects"))


def surfaces_dir():
    return os.path.join(sheet_root(), "surfaces")


def _running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _registration(r):
    """A registration file's object as a reader takes it, or None: version 1 checked as it always was (a field it
    does not know ignored), version 2 whole (C6.4's §S1: every field, no other, each value checked whole); any other
    version passed over."""
    if not (isinstance(r, dict) and isinstance(r.get("name"), str) and SURFACE_NAME_RE.fullmatch(r["name"])
            and _count(r.get("pid"), 1) and isinstance(r.get("url"), str) and 0 < len(r["url"]) <= SURFACE_URL_MAX
            and isinstance(r.get("heartbeatAt"), str) and TIME_RE.fullmatch(r["heartbeatAt"])):
        return None
    if r.get("v") == 1:
        if r.get("reach") not in ("local", "remote"):
            return None
        return {f: r[f] for f in ("v", "name", "pid", "url", "reach", "heartbeatAt")}
    v = r.get("v")
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != 2:
        return None
    projects = r.get("projects")
    if not (set(r) == SURFACE_V2 and r["reach"] == "remote" and REMOTE_URL_RE.fullmatch(r["url"])
            and isinstance(projects, list) and len(projects) <= SURFACE_PROJECTS
            and all(isinstance(x, str) and PROJECT_ID_RE.fullmatch(x) for x in projects)):
        return None
    return dict({f: r[f] for f in ("name", "pid", "url", "reach", "heartbeatAt")}, v=2, projects=list(projects))


def surfaces(now=None):
    """Every well-formed registration, each with `alive`: its heartbeat at most 30 s old and its process running
    (I8, "Reading the registrations"). Only names ending in `.json` are read, so a writer's temporary file is not; a
    file that vanishes between the listing and the read, or is half-written, is passed over. A file's `v` says which
    schema holds it (_registration); a version-2 one keeps its `projects`. The order is fixed: `mawsd` first, then
    the others by name, then by file name, never the directory's. `url` has one trailing slash taken off, so a
    surface's link is `<url>/s/<session>`."""
    return [reg for _, reg in _registrations(now)]


def _registrations(now=None):
    """surfaces() with each registration's file name before `.json`, the name its marker goes by (N27)."""
    t = STEP().when(now or _now_ms())
    out = []
    try:
        names = sorted(os.listdir(surfaces_dir()))
    except OSError:
        return out
    for n in names:
        if not n.endswith(".json"):
            continue
        try:
            r = _read_json(os.path.join(surfaces_dir(), n))
        except (OSError, ValueError):     # gone since the listing, half-written, not JSON: not alive
            continue
        reg = _registration(r)
        if reg is None or (reg["v"] == 2 and n != reg["name"] + ".json"):
            continue                      # a version-2 file is `<name>.json` (§S1); version 1 as it always was
        if reg["url"].endswith("/") and len(reg["url"]) > 1:
            reg["url"] = reg["url"][:-1]
        try:                              # a well-shaped date that is no date, a pid the platform cannot hold
            age = (t - STEP().when(r["heartbeatAt"])).total_seconds()
            reg["alive"] = age <= HEARTBEAT_S and _running(int(r["pid"]))
        except (ValueError, OverflowError, OSError):
            reg["alive"] = False
        out.append((r["name"] != "mawsd", r["name"], n, reg))
    return [(x[2][:-len(".json")], x[-1]) for x in sorted(out, key=lambda x: x[:3])]


def reaches(reg, facts):
    """Whether a version-2 registration reaches a session of these facts (reach_facts): they are known, the session
    is not private and its project's id is one the registration names."""
    return facts is not None and not facts["private"] and facts["project"] is not None \
        and facts["project"] in reg["projects"]


def suiting(regs, remote, facts=None):
    """The first alive registration that suits the session, or None; and how many are alive (C6.4's §S3). In the
    order `local` before `remote`, then surfaces()' own: a version-1 registration suits a session not under
    SSH_CONNECTION, whatever its reach; a version-2 one, under SSH_CONNECTION or not, one it reaches. `facts` is a
    function giving the session's facts (reach_facts), called at most once and only when a version-2 registration is
    the next candidate; without it no version-2 registration suits."""
    alive = [r for r in regs if r["alive"]]
    held = []
    for r in sorted(alive, key=lambda r: r["reach"] != "local"):
        if r["v"] == 1:
            if not remote:
                return r, len(alive)
            continue
        if facts is None:
            continue
        if not held:
            held.append(facts())
        if reaches(r, held[0]):
            return r, len(alive)
    return None, len(alive)


# ------------------------------------------------------------------ the facts a reach is judged by (C6.4's R10)

REACH_FACTS_S = 5


class _FactsExpired(BaseException):
    """reach_facts' bound passed. A BaseException, as sminos.RecordTimeout is: the shared resolvers catch Exception
    around their own reads (peer_records), which would swallow it and spend the one alarm."""


class _Unknown(Exception):
    """A file reach_facts reads of its own is there and cannot be read: the facts are unknown."""


def reach_facts(session, cwd="", launch=""):
    """What sminos knows, in this process and at this moment, of a session's project and of whether it is private
    (C6.4's R10): {"project": <id> | None, "private": bool}, or None where either cannot be read. `project` is
    session_project's (a `sminos join` first, else the launch directory's: the transcript's, `cwd` until it names
    one), None for a session in no project. Privacy is the record's; for a session with no record yet, the access
    ensure_record would write at this moment by its own candidate rule (sminos.record_candidate): a pending launch's
    (the launch id the engine's environment holds, read only while that launch is bound to this session or to none
    yet), else its lineage's, else private where a stream of its own is catalogued, else the default. A session
    MAWS launched with MAWS_LAUNCHED_BY and no record yet is unknown (its hook binds the launch's app session, which
    this never does). Establishes nothing: no record, no binding, no claim, no join, no event; what sminos's
    resolvers write for any caller (the launch directory's cache, a warning said once) they write here too. Bounded
    by its own alarm at REACH_FACTS_S, past which the facts are unknown: the probe's caller kills the whole command
    at its limit, which would lose the answer the drain rule needs."""
    def expired(*_):
        raise _FactsExpired()
    try:
        previous = signal.signal(signal.SIGALRM, expired)
    except ValueError:                    # not the main thread: no alarm to bound it
        previous = None
    try:
        try:
            if previous is not None:
                signal.setitimer(signal.ITIMER_REAL, REACH_FACTS_S)
            return _reach_facts(session, cwd, launch)
        finally:
            if previous is not None:
                signal.setitimer(signal.ITIMER_REAL, 0)
    except (Exception, SystemExit, _FactsExpired):    # noqa: BLE001 — anything that throws, a resolver's exit, the bound
        return None
    finally:
        if previous is not None:
            signal.signal(signal.SIGALRM, previous)


def _reach_facts(session, cwd, launch):
    if not S.UUID_RE.fullmatch(str(session or "")):
        return None
    where = S.launch_cwd(session, fallback=cwd)
    # session_project, with "nothing tells" (UNREAD) kept apart from "no project".
    project = S._session_project(session, where)
    if project is S.UNREAD or (project is None and not where):
        return None                       # a launch directory that tells nothing
    return {"project": None if project is None else project.id, "private": _private(session, project, launch)}


def _present(path):
    """Whether a file reach_facts reads of its own is there: absent only where its stat says it does not exist
    (ENOENT); any other failure (a directory that cannot be searched) is unknown (_Unknown), never absent."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        raise _Unknown(path)
    return True


def _record(session):
    """The session's record, None where it has none; _Unknown where its file is there and cannot be read."""
    records = S.records_module()
    if not _present(records.record_path(session)):
        return None
    rec = records.read(session)
    if rec is None:
        raise _Unknown(records.record_path(session))
    return rec


def _bound(launch):
    """The session a launch is bound to, "" for none; _Unknown where the binding is there and cannot be read."""
    records = S.records_module()
    if not _present(records.binding_path(launch)):
        return ""
    bound = records.bound_to(launch)
    if not bound:
        raise _Unknown(records.binding_path(launch))
    return bound


def _pending(launch):
    """A pending launch's provenance, None where there is none (or a claim took it meanwhile); _Unknown where the
    file is there and is no provenance a claim would take whole."""
    records = S.records_module()
    path = records.pending_path(launch)
    if not _present(path):
        return None
    try:
        with open(path) as f:
            prov = json.load(f)
    except FileNotFoundError:
        # Claimed between the stat and the open, unless it is still there: a symlink to nothing fails its open the same
        # way, and is a file that cannot be read.
        if _present(path):
            raise _Unknown(path)
        return None
    except (OSError, ValueError):
        raise _Unknown(path)
    try:
        if not (isinstance(prov, dict) and all(k in prov for k in records.PROVENANCE)):
            raise ValueError("not a provenance")
        records.checked_owners(prov["owners"])
        records.policy_carried(prov)
    except ValueError:
        raise _Unknown(path)
    return prov


def _private(session, project, launch):
    """Whether the session is private (reach_facts); _Unknown, or any error, where that cannot be read. The reads of
    its own tell a file that is absent from one that cannot be reached (_present)."""
    records, audience = S.records_module(), S.audience_module()
    rec = _record(session)
    if rec is not None:
        return audience.policy_of(rec)[0] == "private"
    if launch and _bound(launch) in ("", session):
        prov = _pending(launch)
        if prov is not None:
            return audience.policy_of(prov)[0] == "private"
        # No pending launch: its claim (the session's own SessionStart, sminos.claim_launch) may have renamed it into
        # the record since the record was read. The record read again is the launch's.
        rec = _record(session)
        if rec is not None:
            return audience.policy_of(rec)[0] == "private"
    peer = None
    if project is not None:
        seen = S._on_sight(project, session)
        if seen is None:
            raise _Unknown("derive's own fork")    # no record is ever made for it
        peer = seen[1]
        if S.member_mark(peer) and records.launched_by() is not None:
            raise _Unknown("a MAWS launch")         # its hook binds the launch's app session (session_evidence)
    # The evidence a hook would add (hook_provenance) never carries a policy, so the candidate's access is the same
    # without it.
    prov = S.record_candidate(project, session, peer, own_stream=_own_stream)
    return audience.policy_of(prov)[0] == "private"


def _own_stream(sid):
    """sminos.has_own_stream, but a stream catalogue that is there and cannot be read is unknown (_Unknown), where
    sminos_audience.streams_of reads it as empty."""
    audience = S.audience_module()
    for p in S.known_logs(all_seats=[]):
        path = audience.streams_path(p)
        if _present(path):
            try:
                d = S.json_at(path)
            except (OSError, ValueError):
                raise _Unknown(path)
            if not isinstance(d, dict):
                raise _Unknown(path)
    return S.has_own_stream(sid)


# ------------------------------------------------------------------ the step's shell (I5)

STAGED_AGE_S = 86400
CALL_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,256}$")
EVENT_KEYS = 200
EVENT_CWD = 4096                      # an event's `cwd` (C6.4's §S3), and the probe's
RECEIPT = ".start-receipt.json"       # in the session's staging: what the last start found, for its retry
REMOVED = ".removed-"                 # in sheet/: a removed sheet detached, `.removed-<epoch s>-<uuid>`
REMOVED_AGE_S = 60                    # past this, a detached sheet no removal is deleting is deleted by the next
CALL_ENTRIES = 20                     # the tool's own limit (tool-input.schema.json), for a shell's inline call
GONE = ".gone-"                       # a staging directory made unavailable, deleted after the replace
VIDEOS = "videos"                     # in a record: each video an open question names, under its SHA-256 (C9, V6)
VIDEOS_MAX = 256 * 2 ** 20            # a record's videos together, the bytes on disk in videos/ (C9, V7)
COPY_CHUNK = 1 << 20                  # a video's copy reads and writes this much at a time
TEMP = ".tmp-"


def _call_id_ok(c):
    """A call id names a directory of the staging: never one of the names the staging keeps for itself."""
    return isinstance(c, str) and bool(CALL_ID_RE.fullmatch(c)) and not c.startswith((".", "start-"))


def STEP():
    return S.sibling_module("sminos_sheet_step")


def TF():
    """The Task Board's files: the one signature table (`kind_of`) and a video's bound (`VIDEO_MAX`)."""
    return S.sibling_module("sminos_task_files")


def staging_dir(session):
    return os.path.join(sheet_root(), ".staging", session)


class Gone(Exception):
    pass


def _bad(code, error):
    return {"ok": False, "code": code, "error": error}


def _write_file(rec, rel, data):
    """A file of the record, whole or not at all: a temporary file in the record, synced, then replaced into place.
    A `.tmp-` file a death leaves is removed by the next step."""
    path = os.path.join(rec, rel)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = os.path.join(rec, ".tmp-" + uuid.uuid4().hex)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def _holds(path, body):
    """Whether the file at `path` holds `body`, read whole (a body is a few MiB at most): a `refs/` or `texts/`
    file named by its digest is reused only when it is those bytes, since an unclean stop can leave one damaged
    at its full length; a `closed/` file, named by its question's id, is written over unless it is this closing's."""
    try:
        if os.path.getsize(path) != len(body):
            return False
        with open(path, "rb") as f:
            return f.read() == body
    except OSError:
        return False


def _sweep(rec, stage):
    """What a step that died left: `.tmp-` files in the record; staged files older than a day."""
    try:
        for n in os.listdir(rec):
            if n.startswith(".tmp-"):
                os.unlink(os.path.join(rec, n))
    except OSError:
        pass
    try:
        for n in os.listdir(stage):
            if n.startswith(GONE):
                _rmtree(os.path.join(stage, n))
    except OSError:
        pass
    cutoff = time.time() - STAGED_AGE_S
    for d, _, names in os.walk(stage):
        for n in names:
            if n == RECEIPT and d == stage:
                continue                  # the last start's receipt outlives the expiry: its count is a witness's
            p = os.path.join(d, n)
            try:
                if os.lstat(p).st_mtime < cutoff:
                    os.unlink(p)
            except OSError:
                pass


def reclaim(rec, state):
    """The one reclaim of a record's videos (C9's Track V, V8), run only under the record's lock with the state read or
    written under it: everything in videos/ that no open question of `state` names is removed, a temporary file of a
    copy that died and a file whose question was never written among them. It reads the state and the directory's
    names, never a file's bytes or age, and never lists refs/; run again, it only finishes. It is safe because nothing
    is in videos/ that a step did not put there under the same lock. Its writers: every step admitted or refused because
    the record fell back (before its copies, and an admitted one again after its replace, also where it replaced
    nothing), a start, the fallback after its replace."""
    if state is None:
        return
    named = {v.get("sha256") for q in state.get("questions") or [] for v in q.get("videos") or []
             if isinstance(v, dict)}
    try:
        fd = os.open(os.path.join(rec, VIDEOS), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return                            # none yet; any other failure to open it is raised, never absence
    try:
        for name in os.listdir(fd):
            if name not in named:
                try:
                    os.unlink(name, dir_fd=fd)
                except OSError:
                    # Left where it is: what no open question names is removed by the record's next locked writer,
                    # which runs this again (V8); before an admission it is counted, which only refuses sooner.
                    pass
    finally:
        os.close(fd)


def _reclaimed(rec, state):
    """The reclaim after a writer's replace: the state is committed, so a failure to read videos/ is left to the
    record's next locked writer, which reclaims again (V8)."""
    try:
        reclaim(rec, state)
    except OSError:
        pass


def _rmtree(path):
    shutil.rmtree(path, ignore_errors=True)


def _inside(base, rel):
    """A staged path named relative to `base`, refused when it leaves it."""
    if not isinstance(rel, str) or not rel or os.path.isabs(rel):
        raise ValueError("a staged file is named relative to the staging")
    path = os.path.normpath(os.path.join(base, rel))
    if not path.startswith(os.path.normpath(base) + os.sep):
        raise ValueError("a staged file stays in the staging")
    return path


def _staged_json(base, rel):
    with open(_inside(base, rel), encoding="utf-8") as f:
        return loads(f.read())


def _capture(c, base):
    """A capture as the pure step takes it: its body as bytes, read from its staged file (a text's content, an
    image's base64) or given inline (`content`, `base64`)."""
    if not isinstance(c, dict) or c.get("ok") is False:
        return c
    c = dict(c)
    if "file" in c:
        with open(_inside(base, c.pop("file")), "rb") as f:
            raw = f.read()
        body = raw if c.get("kind") == "text" else base64.b64decode(raw, validate=True)
    elif isinstance(c.get("content"), str):
        body = c.pop("content").encode()
    elif isinstance(c.get("base64"), str):
        body = base64.b64decode(c.pop("base64"), validate=True)
    else:
        raise ValueError("a capture names its body: a staged file, content or base64")
    if c.get("kind") == "text":
        body.decode("utf-8")
    c["body"] = body
    return c


# ------------------------------------------------------------------ a video's copy (C9's Track V: V4 to V8, §S2)
#
# A video is not staged: the module names it in its entry's `captures` by the path every decision was of (`realPath`,
# resolved) and by Read's own refusal of it, `{ok, kind: "video", path, readRefusal}`, and the step that applies the
# call copies it into the record's videos/, under the record's lock, while it reads the call's staging. A fixture's and
# a vector's event give its bytes inline instead, `{ok, kind: "video", abs, base64, size, mtimeMs, readRefusal}`, which
# are judged and written the same way. The path form is taken only from a call the module staged: a call given inline
# carries no decision of the module's (Read's, its evidence, the build, the confinement), so a path there is a call
# that is not the event's shape, as any malformed capture is. A path in a macOS protected folder this process may not
# look at is refused before anything of it is opened (PROTECTED). A video's copy is judged in this order, and refused alone at the first that
# fails, nothing of it left: its size past VIDEO_MAX; the record's videos/ with it past VIDEOS_MAX (what is there,
# this step's own temporary files among it, after the reclaim that ran first); its first bytes no video's by
# `kind_of` (refused in Read's own words); the bytes read not exactly the size measured. It passes as a temporary file
# under videos/, synced, which the write renames to its hash (`moves`) or removes.


def copy_seam(point):
    """A point a test can stand at in a video's copy: `traversal` (before each name of the path is opened), `opened`,
    `before-read`, `reading` (after each piece written), `before-rename`, `moved`; nothing here."""


class _Copies:
    """The videos one step copied: its temporary files under the record's videos/, each renamed to its hash at the
    write or removed by `close`, whatever became of the step."""

    def __init__(self, rec):
        self.rec, self.tmps, self.fd = rec, [], None

    def dir(self, create):
        """A descriptor of videos/, opened without following a link (made, mode 0700, where `create`), or None."""
        if self.fd is None:
            path = os.path.join(self.rec, VIDEOS)
            try:
                self.fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            except FileNotFoundError:
                if not create:
                    return None
                os.mkdir(path, 0o700)
                self.fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        return self.fd

    def held(self):
        """The bytes videos/ holds: its regular files, temporary ones among them."""
        fd = self.dir(False)
        if fd is None:
            return 0
        n = 0
        for name in os.listdir(fd):
            try:
                st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISREG(st.st_mode):
                n += st.st_size
        return n

    def drop(self, tmp):
        try:
            os.unlink(tmp, dir_fd=self.fd)
        except FileNotFoundError:
            pass
        if tmp in self.tmps:
            self.tmps.remove(tmp)

    def strays(self, moves):
        """The sources among `moves` that are no temporary file this step made: none may be renamed."""
        return [tmp for tmp in moves.values() if tmp not in self.tmps]

    def move(self, moves):
        """Each temporary file `apply` kept renamed to its name under videos/, over a file of that name; only a file
        this step made (`strays`), checked for all before any is renamed."""
        if self.strays(moves):
            raise ValueError("a video's move names no copy this step made: %s" % self.strays(moves)[0])
        for rel, tmp in moves.items():
            os.replace(tmp, rel.split("/", 1)[1], src_dir_fd=self.fd, dst_dir_fd=self.fd)
            self.tmps.remove(tmp)

    def close(self):
        for tmp in list(self.tmps):
            try:
                self.drop(tmp)
            except OSError:
                pass                      # the record's next locked writer reclaims it (V8)
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def _video_path_ok(path):
    """A path the module resolved: absolute, with no empty, `.` or `..` name and no NUL."""
    return isinstance(path, str) and path.startswith("/") and "\0" not in path \
        and all(n not in ("", ".", "..") for n in path[1:].split("/"))


def _open_video(path):
    """The file at `path` opened by a traversal that follows no link (§S2): from the root, each directory by its name
    under the one before it, and the last name read-only, without following a link and without blocking. The
    descriptor of a regular file, or None where a name on the way is a link or no directory, or the last is a link,
    no regular file or not there: the module handed over the resolved path, so a link anywhere on it means the path
    changed since its decision. A name is refused only where it is a link when it is opened, so once the file is open,
    before a byte is read, every name from the root to it is looked at again without following a link and must still
    be the directory or the file the walk holds (its device and inode): an ancestor renamed away after the walk passed
    it, and a link put in its place, would otherwise lead the walk through the displaced directory to a file the path
    no longer names."""
    names = path[1:].split("/")
    held = []                             # (device, inode) of each name the walk opened, in order
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for name in names[:-1]:
            copy_seam("traversal")
            nfd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nfd
            st = os.fstat(fd)
            held.append((st.st_dev, st.st_ino))
        copy_seam("traversal")
        ffd = os.open(names[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY, dir_fd=fd)
    except OSError:
        return None
    finally:
        os.close(fd)
    st = os.fstat(ffd)
    held.append((st.st_dev, st.st_ino))
    try:
        same = stat.S_ISREG(st.st_mode) and all(
            not stat.S_ISLNK(at.st_mode) and (at.st_dev, at.st_ino) == want
            for at, want in ((os.lstat("/" + "/".join(names[:i + 1])), want) for i, want in enumerate(held)))
    except OSError:
        same = False
    if not same:
        os.close(ffd)
        return None
    return ffd


def _read_upto(read, n):
    out = b""
    while len(out) < n:
        got = read(n - len(out))
        if not got:
            break
        out += got
    return out


class _SourceFailed(Exception):
    """A read of a video's source failed: the capture is refused as a file that changed, never the call."""


def _source_read(fd, n):
    try:
        return os.read(fd, n)
    except OSError as e:
        raise _SourceFailed(e)


def _judged(copies, read, size, refusal):
    """One snapshot of a video judged and written to a temporary file under videos/: (refusal clause, None), or
    (None, {sha256, bytes, mediaType, tmp}). `read(n)` reads the source onward, raising _SourceFailed where it fails;
    `size` is what was measured of it. A failure to read the source refuses this capture alone (CHANGED), its
    temporary file removed; a failure to write the record (videos/, the temporary file) is raised, the whole call's."""
    try:
        return _judging(copies, read, size, refusal)
    except _SourceFailed:
        return CHANGED, None


CHANGED = "the file changed while it was being read; call again"
PROTECTED = "it is in a folder macOS protects, which the sheet does not read from here; copy it into the project"


def _judging(copies, read, size, refusal):
    TF_ = TF()
    if size > TF_.VIDEO_MAX:
        return "the video is %s, past the %s the sheet keeps for one" % (TF_.size_words(size),
                                                                          TF_.size_words(TF_.VIDEO_MAX)), None
    held = copies.held()
    if held + size > VIDEOS_MAX:
        return "the sheet's videos would be past %s together (it holds %s)" % (TF_.size_words(VIDEOS_MAX),
                                                                              TF_.size_words(held)), None
    copy_seam("before-read")
    head = _read_upto(read, min(TF_.HEAD, size))
    if len(head) < min(TF_.HEAD, size):
        return CHANGED, None              # cut short below its first bytes: judged before the signature
    kind = TF_.kind_of(head)
    if kind is None or not kind.startswith("video/"):
        return refusal, None
    fd = copies.dir(True)
    tmp = TEMP + uuid.uuid4().hex
    out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    copies.tmps.append(tmp)
    h, n, piece = hashlib.sha256(), 0, head
    try:
        while piece:
            h.update(piece)
            view = memoryview(piece)
            while view:
                view = view[os.write(out, view):]
            n += len(piece)
            copy_seam("reading")
            piece = read(min(COPY_CHUNK, size - n)) if n < size else b""
        if n != size or read(1):
            copies.drop(tmp)
            return CHANGED, None
        os.fsync(out)
    except _SourceFailed:
        copies.drop(tmp)
        raise
    finally:
        os.close(out)
    return None, {"sha256": h.hexdigest(), "bytes": n, "mediaType": kind, "tmp": tmp}


def _video(c, ref, copies, inline):
    """A video capture as the pure step takes it, its copy made (§S2): the facts and the temporary file's name, or a
    refused capture with its clause. ValueError for one that is not a video capture's shape, a path form in a call
    given `inline` among them."""
    if not isinstance(c.get("readRefusal"), str) or not c["readRefusal"]:
        raise ValueError("a video capture names Read's refusal")
    refusal = c["readRefusal"]
    if "lines" in ref:
        return {"ok": False, "reason": "a video takes no line range"}
    if "base64" in c:
        if not (isinstance(c["base64"], str) and isinstance(c.get("abs"), str) and c["abs"]
                and STEP().is_int(c.get("mtimeMs"))):
            raise ValueError("a video given inline is {ok, kind, abs, base64, size, mtimeMs, readRefusal}")
        data = base64.b64decode(c["base64"], validate=True)
        if c.get("size") != len(data):
            raise ValueError("a video given inline has its bytes' length as its size")
        at = [0]

        def read(n):
            piece = data[at[0]:at[0] + n]
            at[0] += len(piece)
            return piece
        why, got = _judged(copies, read, len(data), refusal)
        facts = {"abs": c["abs"], "size": len(data), "mtimeMs": c["mtimeMs"]}
    else:
        if inline:
            raise ValueError("a video in a call given inline gives its bytes (abs, base64, size, mtimeMs); a path is "
                             "the module's, from its staging")
        if not _video_path_ok(c.get("path")):
            raise ValueError("a video capture's path is absolute and holds no empty, . or .. name")
        if S.read_refused(c["path"]):
            return {"ok": False, "reason": PROTECTED}
        fd = _open_video(c["path"])
        if fd is None:
            return {"ok": False, "reason": "it is not a regular file reached through no link"}
        try:
            copy_seam("opened")
            st = os.fstat(fd)
            why, got = _judged(copies, lambda n: _source_read(fd, n), st.st_size, refusal)
            facts = {"abs": c["path"], "size": st.st_size, "mtimeMs": st.st_mtime_ns // 1000000}
        finally:
            os.close(fd)
    if why is not None:
        return {"ok": False, "reason": why}
    return dict(ok=True, kind="video", **facts, **got)


def _entry(item, base, copies, inline):
    if isinstance(item, dict) and "refused" in item:
        if not isinstance(item["refused"], str) or not item["refused"]:
            raise ValueError("a refused entry names its clause")
        return {"refused": item["refused"]}
    if isinstance(item, dict) and "file" in item:
        e, caps = _staged_json(base, item["file"]), item.get("captures", [])
    elif isinstance(item, dict) and "entry" in item:
        e, caps = item["entry"], item.get("captures", [])
    else:
        e, caps = item, []
    STEP_ = STEP()
    why = STEP_.entry_shape_error(e)
    if why:
        raise ValueError(why)
    if not isinstance(caps, list) or len(caps) != len(e.get("references") or []):
        raise ValueError("an entry has one capture for each reference")
    # A refusal the module staged, or a shell gave, is taken as its clause and nothing else of it. An entry refused
    # whatever its videos hold copies none of them: its own rules, a reference the module refused, a video the step
    # refused before them; such a video is given that refusal, and `failed` names the reference that did fail, which
    # the pure step names. Once the step refuses one of an entry's videos, the copies it made of that entry's earlier
    # ones are removed at once, so they count against no later entry's room (V7).
    for c in caps:
        if isinstance(c, dict) and c.get("ok") is False and not (isinstance(c.get("reason"), str) and c["reason"]):
            raise ValueError("a refused capture names its reason")
    caps = [{"ok": False, "reason": c["reason"]} if isinstance(c, dict) and c.get("ok") is False else c for c in caps]
    failed = next((i for i, c in enumerate(caps) if isinstance(c, dict) and c.get("ok") is False), None)
    skip = STEP_.entry_problem(e) or (caps[failed]["reason"] if failed is not None else None)
    out, made = [], []
    for i, (r, c) in enumerate(zip(e.get("references") or [], caps)):
        if isinstance(c, dict) and c.get("ok") is not False and c.get("kind") == "video":
            if skip is not None:
                c = {"ok": False, "reason": skip}
            else:
                c = _video(c, r, copies, inline)
                if c.get("ok") is False:
                    skip, failed = c["reason"], i
                    for tmp in made:
                        copies.drop(tmp)
                else:
                    made.append(c["tmp"])
        else:
            c = _capture(c, base)
        out.append(c)
    for c in out:
        why = STEP_.capture_error(c)
        if why:
            raise ValueError(why)
    return dict({"entry": e, "captures": out}, **({"failed": failed} if failed is not None else {}))


def _asker_ok(a):
    return a == "main" or (isinstance(a, dict) and set(a) == {"agentId", "name"} and isinstance(a["agentId"], str)
                           and 0 < len(a["agentId"]) <= 128 and isinstance(a["name"], str))


def _call_body(call, base, copies, inline=False):
    if not _asker_ok(call.get("asker")):
        raise ValueError("a call's asker is \"main\" or {agentId, name}")
    entries, withdraw = call.get("entries", []), call.get("withdraw", [])
    if not isinstance(entries, list) or not isinstance(withdraw, list) \
            or not all(isinstance(i, str) and ID_RE.fullmatch(i) for i in withdraw):
        raise ValueError("a call's entries are a list, its withdraw a list of ids")
    if len(entries) > CALL_ENTRIES:
        raise ValueError("a call has at most %d entries" % CALL_ENTRIES)
    return {"asker": call["asker"], "entries": [_entry(x, base, copies, inline) for x in entries], "withdraw": withdraw}


def _event_error(e):
    STEP_ = STEP()
    if not isinstance(e, dict) or e.get("event") not in STEP_.EVENTS:
        return "event is one of %s" % ", ".join(STEP_.EVENTS)
    if e.get("runner", "terminal") not in ("terminal", "maws"):
        return "runner is terminal or maws"
    if not isinstance(e.get("remote", False), bool):
        return "remote is a boolean"
    if not (isinstance(e.get("cwd", ""), str) and len(e.get("cwd", "")) <= EVENT_CWD):
        return "cwd is a string of at most %d characters" % EVENT_CWD
    if "launch" in e and not (isinstance(e["launch"], str) and S.records_module().LAUNCH_RE.fullmatch(e["launch"])):
        return "launch is a launch id"
    for f in ("acked", "keys"):
        if not (isinstance(e.get(f, []), list) and all(isinstance(x, str) for x in e.get(f, []))):
            return "%s is a list of strings" % f
    if len(e.get("keys", [])) > EVENT_KEYS:
        return "keys are at most %d" % EVENT_KEYS
    if "agents" in e:
        a = e["agents"]
        if not (isinstance(a, dict) and isinstance(a.get("running", []), list)
                and all(isinstance(x, str) for x in a.get("running", [])) and isinstance(a.get("direct", False), bool)):
            return "agents is {running: [agentId], direct}"
    if "context" in e and e["context"] != "compact":
        return "context is compact"
    if e["event"] != "start" and ("record" in e or "keeperGen" in e):
        # The view the module holds (§T3's fence): both or neither.
        if not (isinstance(e.get("record"), str) and S.UUID_RE.fullmatch(e["record"]) and "keeperGen" in e
                and _count(e["keeperGen"], 0) and not isinstance(e["keeperGen"], float)):
            return "record and keeperGen go together: a session id and an integer from 0"
    if e["event"] == "fallback":
        lists = [e.get(f) for f in ("searched", "landed")]
        if not (isinstance(e.get("readAt"), str) and TIME_RE.fullmatch(e["readAt"])
                and all(isinstance(x, list) and len(x) <= FALLBACK_KEYS and all(isinstance(k, str) for k in x)
                        for x in lists)):
            return "fallback is {readAt, searched, landed}: a time and two lists of at most %d keys" % FALLBACK_KEYS
        if not set(lists[1]) <= set(lists[0]):
            return "landed is among searched"
        if any(f in e for f in BOUND) and not (all(f in e for f in BOUND) and isinstance(e["transcript"], str)
                                               and 0 < len(e["transcript"]) <= EVENT_CWD
                                               and _count(e["end"], 0) and not isinstance(e["end"], float)):
            return "a fallback's evidence is record, keeperGen, transcript and end together, as move.seam gave them"
    if e["event"] in ("call", "settle"):
        c = e.get("call")
        if not (isinstance(c, dict) and _call_id_ok(c.get("callId"))
                and (c.get("floor") is None or _count(c["floor"], 0))):
            return "call is {callId, floor?}"
        if c["callId"] in e.get("acked", []):
            return "a call is not acknowledged in its own step"
    if e["event"] == "start":
        s = e.get("start")
        if not (isinstance(s, dict) and s.get("source") in STEP_.SOURCES
                and (s.get("floor") is None or _count(s["floor"], 0))
                and ("nonce" not in s or _call_id_ok(s["nonce"]))
                and isinstance(s.get("move", False), bool) and "adopt" not in s
                and isinstance(s.get("adoptOnly", False), bool) and (not s.get("adoptOnly") or s.get("move") is True)
                and isinstance(s.get("transcript", ""), str) and len(s.get("transcript", "")) <= EVENT_CWD):
            return "start is {source, floor?, nonce?, today?, move?, adoptOnly? (with move), transcript?}"
        t = s.get("today", {})
        if not (isinstance(t, dict) and isinstance(t.get("definite", False), bool)
                and isinstance(t.get("asks", []), list) and isinstance(t.get("floorUnknown", False), bool)):
            return "today is {definite, asks, floorUnknown?}"
    return None


def _ask(x, stage):
    a = _staged_json(stage, x["file"]) if isinstance(x, dict) and "file" in x else x
    if not (isinstance(a, dict) and isinstance(a.get("callId"), str) and a["callId"]
            and isinstance(a.get("askedAt"), str) and TIME_RE.fullmatch(a["askedAt"])
            and isinstance(a.get("questions"), list) and all(isinstance(q, dict) for q in a["questions"])):
        raise ValueError("an ask is {callId, askedAt, questions}")
    return a


def _normalize(event, stage, state, copies):
    """The event with what the mod staged read in (I5), or given inline by a shell, each video it names copied
    (`copies`). Raises Gone for a call whose staging is gone (the mod acknowledged it, or a start cleared it),
    ValueError for input that is not the event's shape."""
    e = dict(event)
    if e["event"] in ("call", "settle"):
        e["call"] = dict(e["call"], floor=e["call"].get("floor"))
    if e["event"] == "call":
        c = e["call"]
        if state is not None and any(x["callId"] == c["callId"] for x in state["calls"]):
            # Its outcome is recorded: answered from the record, nothing of the call read, staged or inline, and no
            # file it names opened or copied (§S2).
            e["call"] = {"callId": c["callId"], "floor": c["floor"]}
        elif any(f in c for f in ("asker", "entries", "withdraw")):
            e["call"] = dict(c, **_call_body(c, stage, copies, inline=True))
        else:
            base = os.path.join(stage, c["callId"])
            if not os.path.isdir(base):
                raise Gone()
            e["call"] = dict(c, **_call_body(_staged_json(base, "call.json"), base, copies))
    if e["event"] == "start":
        s = dict(e["start"])
        t = dict(s.get("today") or {"definite": False, "asks": []})
        raw = t.get("asks") or []
        s["files"] = [x["file"] for x in raw if isinstance(x, dict) and isinstance(x.get("file"), str)]
        t["asks"] = [_ask(x, stage) for x in raw]
        s["today"] = t
        e["start"] = s
    return e


def _dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


ANSWER_MAX = 3 << 20


def _bounded(out):
    """An answer under 3 MiB as it is printed (I5): ready envelopes left out from the last recipient back, then
    closed entries from the oldest, then open questions from the newest, until it is. Each cut is estimated, then the
    whole is measured again."""
    v = out["view"]
    size = len(_dumps(out).encode())
    while size > ANSWER_MAX:
        over = size - ANSWER_MAX
        if v["ready"]:
            parts = [v["ready"]]
        elif v["closed"]:
            parts = [v["closed"]]
        elif v["open"]:
            parts = [v["open"]]
        elif v["answered"]:
            parts = [v["answered"]]
        else:
            break
        part = parts[0]
        while over > 0 and part:
            if isinstance(part, dict):
                k = next(iter(part))
                over -= len(_dumps({k: part.pop(k)}).encode())
            else:
                over -= len(_dumps(part.pop()).encode())
        size = len(_dumps(out).encode())
    # With the view gone, what is left has a hard maximum far under the bound: a call's result (RESULT_MAX), the
    # context (I7's budget), at most 200 keys in `before` and in `verdicts`, and what one drain applied.
    assert size <= ANSWER_MAX, "the effects alone are %d bytes" % size
    return out


def run_step(session, raw, now=None, tz=None):
    """One step (I5): the event's JSON in, the answer out. `now` and `tz` are the clock and the zone a test fixes;
    the command passes neither."""
    try:
        event = loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    except (ValueError, UnicodeDecodeError) as e:
        return _bad("bad-event", "the event is not JSON: %s" % e)
    why = _event_error(event)
    if why:
        return _bad("bad-event", why)
    try:
        if event["event"] == "fallback":
            return _fallback(session, event, now)
        held = None
        if event["event"] == "start" and event["start"].get("move"):
            why = []
            out = _adopting(session, event, now, tz, why)
            if out is not None:
                return out
            if event["start"].get("adoptOnly"):
                # A late pass's start (N11, N12) adopts or does nothing: in a session already running, a start would
                # reset its outcomes' recipients and forget its staged calls. Under the lock it is a drain, answered
                # with what held the adoption back, unless it replays an adoption that committed (_step_locked).
                held = why[0] if why else "no adoption is due to this session"
        # The record the session resolves to, read again under its lock: an adoption between the two moves it.
        for _ in range(3):
            storage = storage_of(session)
            with Lock(storage):
                if storage_of(session) != storage:
                    continue
                # The clock is read once the lock is had: an answer the door appended while this step waited is
                # accepted after anything the waiting saw, a Stop included (MAWS's C5, F34).
                return _step_locked(session, storage, event, now or _now_ms(), tz, held)
        raise Busy()
    except Busy:
        return _bad("busy", "the sheet's lock was not had in %d s" % LOCK_WAIT_S)


def _detach(path):
    """A directory taken out of reach by one rename inside sheet/, then deleted; a death between leaves a `.removed-`
    one, which finish_removed deletes."""
    if not os.path.lexists(path):
        return
    to = os.path.join(sheet_root(), "%s%d-%s" % (REMOVED, int(time.time()), uuid.uuid4().hex))
    os.rename(path, to)
    _rmtree(to)


def _adopting(session, event, now, tz, why=None):
    """A start that asks for a move (N12, §T3): the record a move hands to the session, adopted where adoption is
    due and nothing waits, under the record's lock and then the session's own (no path takes them in the other
    order). The session's own record is drained first, and what is due decided of it as drained; adopted, its
    verdicts go with the session to the adopted record (a line put to it still reads its verdict there), the record
    is detached, and the start forgets the staged calls as every start does. None where nothing is adopted: the
    start goes on as any, and `why` (a list) is given the reason. A keeper's transcript that cannot be read makes no
    transition."""
    why = why if why is not None else []
    try:
        found = find_move(session, event["start"].get("transcript") or "")
    except OSError as e:
        why.append("a keeper's transcript could not be read: %s" % e)
        return None
    if found is None:
        why.append("no record's keeper's transcript names this session")
        return None
    d = due(session)
    if d[0] != "adopt":
        why.append("adoption is not due: %s (%s)" % d)
        return None
    storage = found["storage"]
    with Lock(storage), Lock(session):
        now = now or _now_ms()
        try:
            state = _state_of(storage)
        except Unreadable as e:
            why.append("the record of %s could not be read: %s" % (storage, e))
            return None
        if not (state is not None and keeper_of(state) == found["keeper"] and "fallback" not in state
                and state.get("keeperGen", 0) == found["keeperGen"]) or record_problem(record_dir(storage)):
            why.append("the record of %s moved meanwhile" % storage)
            return None                   # it moved meanwhile: the start goes on, and finds the record as it is now
        try:
            if not _row_holds(found, session):
                why.append("a row written since supersedes the one the move was found by")
                return None
        except OSError as e:
            why.append("the keeper's transcript could not be read again: %s" % e)
            return None
        r = resolve_record(session)
        if r is not None and (r["storage"] != session or r["role"] != "keeper"):
            why.append("this session has a role on another record")
            return None
        own, own_state, drained = record_dir(session), None, {}
        if r is not None:
            if record_problem(own):
                why.append(record_problem(own))
                return None
            try:
                own_state = _state_of(session)
            except Unreadable as e:
                why.append("this session's own record could not be read: %s" % e)
                return None
            if own_state is not None:
                data, _ = _inbox_tail(own, own_state)
                own_state, _, _, _ = STEP().apply(own_state, data, {"event": "drain"}, now, session)
                drained = own_state["verdicts"]
        pressed = press_held(own_state, own)
        if pressed is not None:
            # J14: a successor's own record holds nothing a press can name, so the door took none; should one be
            # there all the same, nothing is adopted and nothing detached, so no press's line or verdict is lost.
            why.append("adoption is not made: %s" % pressed)
            return None
        if _due_of(session, own_state)[0] != "adopt":
            why.append("adoption is not due: %s (%s)" % _due_of(session, own_state))
            return None
        held = waits(found["keeper"], now)
        if held is not None:
            why.append("waits: %s" % held)
            return None
        _detach(own)
        # An adoption imports nothing (§T3): what today's tool asked is not read.
        start = {k: v for k, v in event["start"].items() if k != "today"}
        adopt = dict(event, start=dict(start, adopt={"keeper": session, "verdicts": drained}))
        return _step_locked(session, storage, adopt, now, tz)


def _fallen(st):
    """The fallback's answer, read from a record that fell back: its why, the questions it withdrew and the keys it
    marked not delivered."""
    withdrew = [i for i in STEP().closed_order(st)
                if st["closed"][i]["how"] == "withdrawn" and st["closed"][i].get("reason") == "moved"]
    return {"record": st["session"], "why": st["fallback"]["why"], "withdrew": withdrew,
            "notDelivered": [o["key"] for o in st["pending"] if "notDelivered" in o]}


BOUND = ("record", "keeperGen", "transcript", "end")   # a fallback event's evidence, as the probe's move.seam gave it


def _drifted(why):
    return _bad("drifted", "the evidence the fallback was ordered on is not the record's now (%s); nothing done" % why)


def _fallback(session, event, now):
    """The `fallback` event (§T3, N13): ordered by the session a record's keeper's last row names, where the fallback
    is due and nothing waits. A record that already fell back to it answers the same again. An event that carries
    the evidence it was ordered on (BOUND: the record, its generation, the keeper's transcript and the row's offset,
    as `probe --move` printed them in `move.seam`) is refused `drifted`, nothing written, where any of it is not so
    now; one that carries none (a shell's) is judged by the session alone."""
    bound = "record" in event
    for storage in _records():
        try:
            st = _state_of(storage)
        except Unreadable:
            continue
        if st is not None and (st.get("fallback") or {}).get("successor") == session:
            if bound and event["record"] != storage:
                return _drifted("the record that fell back to %s is %s" % (session, storage))
            return {"ok": True, "fallback": _fallen(st)}
    try:
        found = find_move(session, event["transcript"] if bound else "")
    except OSError as e:
        return _bad("not-read", "a keeper's transcript could not be read: %s" % e)
    if bound and (found is None or (found["storage"], found["keeperGen"], found["path"], found["at"])
                  != (event["record"], event["keeperGen"], event["transcript"], event["end"])):
        return _drifted("no row of the transcript named names %s at that offset of that record and generation"
                        % session if found is None else "the move found is %s at generation %d, its row at %d of %s"
                        % (found["storage"], found["keeperGen"], found["at"], found["path"]))
    if found is None:
        r = resolve_record(session)
        if r is not None and r["storage"] != session and r["keeper"] == session:
            return _bad("kept", "%s keeps the record of %s" % (session, r["storage"]))
        return _bad("no-move", "no record's keeper's transcript names %s" % session)
    storage = found["storage"]
    with Lock(storage):
        now = now or _now_ms()
        rec = record_dir(storage)
        why = record_problem(rec)
        if why:
            return _bad("bad-record", why)
        try:
            state = _state_of(storage)
        except Unreadable as e:
            return _bad("bad-record", str(e))
        if state is None:
            return _bad("no-move", "the record of %s is gone" % storage)
        if (state.get("fallback") or {}).get("successor") == session:
            return {"ok": True, "fallback": _fallen(state)}
        if state.get("fallback") or keeper_of(state) != found["keeper"] \
                or state.get("keeperGen", 0) != found["keeperGen"]:
            return _drifted("the record of %s moved on meanwhile" % storage) if bound else \
                _bad("no-move", "the record of %s moved on meanwhile" % storage)
        try:
            if not _row_holds(found, session):
                return _drifted("a row written in %s since supersedes the one the move was found by"
                                % found["path"])
        except OSError as e:
            return _bad("not-read", "the keeper's transcript could not be read again: %s" % e)
        what, reason = due(session)
        if what == "unknown":
            return _bad("not-read", "%s's own record could not be read (%s); nothing done" % (session, reason))
        if what != "fallback":
            return _bad("not-due", "%s holds nothing of its own: the record is adopted at its start" % session)
        held = waits(found["keeper"], now)
        if held is not None:
            return dict(_bad("waits", "the fallback waits: %s" % held), why=held)
        data, _ = _inbox_tail(rec, state)
        pdata, psize = _press_tail(rec, state)
        state = _shortened(state, None, psize)
        new, writes = STEP().fall_back(state, data, event, now, storage, session, reason, pdata)
        if new is None:
            return _bad("not-covered", "an outcome accepted by %s was not searched for" % event["readAt"])
        new["seq"] = state["seq"] + 1
        for rel, body in writes.items():
            if not _holds(os.path.join(rec, rel), body):
                _write_file(rec, rel, body)
        _write_file(rec, "state.json", _dumps(new).encode())
        _reclaimed(rec, new)              # every question withdrawn: no video is named any more (V8)
        return {"ok": True, "fallback": _fallen(new)}


def _inbox_tail(rec, state, name="inbox.jsonl"):
    """A file of the record from the state's offset for it (from its end where it is shorter than the offset: an
    unclean stop kept appends from the disk, every one of them applied), and its size. `name` PRESS: the press
    file, from `press.offset`."""
    try:
        with open(os.path.join(rec, name), "rb") as f:
            size = os.fstat(f.fileno()).st_size
            if state is None:
                return b"", size
            f.seek(min(state["inbox"]["offset"] if name != PRESS else _press_offset(state), size))
            return f.read(), size
    except FileNotFoundError:
        return b"", 0


def _press_tail(rec, state):
    """The press file from its cursor, and its size (C10)."""
    return _inbox_tail(rec, state, PRESS)


def _shortened(state, size, psize):
    """The state a step reads from: a cursor past its file's end (an unclean stop kept appends from the disk, every
    one of them applied) moved back to the end, so the file is read from there. `size` None: the inbox's left as
    it is (the fallback reads it as it did before C10)."""
    if state is not None and size is not None and state["inbox"]["offset"] > size:
        state = dict(state, inbox=dict(state["inbox"], offset=size))
    if state is not None and _press_offset(state) > psize:
        state = dict(state, press=dict(state["press"], offset=psize))
    return state


def press_held(state, rec):
    """Why an adopter's own record holds something of a press (J14), or None: a press file with a byte in it,
    `press` or `laterVerdicts`. Such a record is never adopted away."""
    if _size(os.path.join(rec, PRESS)) > 0:
        return "its own record holds a press's line"
    if state is not None and ("press" in state or "laterVerdicts" in state):
        return "its own record holds what a press left"
    return None


def _seam(st, transcript=""):
    """Where the evidence for what the record holds since its keeper changed is (§T3, N7), or None while it holds
    none: the transcript of the keeper before the current one and the offset of the last row in it that names the
    current keeper (rows after it, naming another session, change nothing). Where that row is not found, or the
    transcript not read, `transcript` is "": no evidence, so no search may settle a held key (`end` is then 0 and
    means nothing; a row can sit at byte 0)."""
    gen = st.get("keeperGen", 0)
    keys = [o["key"] for o in st["pending"] if gen and o.get("seam") == gen]
    if not keys:
        return None
    former = st.get("formerKeepers") or []
    path, end = _transcript_of(former[-1] if former else st["session"], transcript), 0
    try:
        row = moved_to(path, to=st.get("keeper")) if path else None
    except OSError:
        row = None
    if row is not None:
        end = row["at"]
    else:
        path = ""
    return {"transcript": path, "end": end, "keys": keys[:SEAM_KEYS], "count": len(keys)}


def _receipt(stage, event):
    """What the last start found that the record cannot give again (an empty sheet, what it imported), when this start
    is that start ordered again: its nonce is the receipt's. A start with no nonce (a shell's) is always new."""
    nonce = event["start"].get("nonce")
    if nonce is None:
        return None
    try:
        r = _read_json(os.path.join(stage, RECEIPT))
    except (OSError, ValueError):
        return None
    return r if isinstance(r, dict) and r.get("nonce") == nonce else None


def _hide(stage, name):
    """A staging directory made unavailable at once (renamed), to be deleted after the replace."""
    try:
        os.rename(os.path.join(stage, name), os.path.join(stage, GONE + uuid.uuid4().hex))
    except FileNotFoundError:
        pass


def _start_dirs(norm):
    """The start-<nonce> directories this start's asks were staged in: kept for its retry until the next start."""
    keep = {x.split("/", 1)[0] for x in norm["start"].get("files", [])}
    if "nonce" in norm["start"]:
        keep.add("start-" + norm["start"]["nonce"])
    return keep


def _fence(session, storage, state, event):
    """The step's refusal of a session the record does not let step (§T3), or None: `not-keeper` for a predecessor,
    `fell-back` for a record that fell back, `stale` for a keeper's event that names another record or
    generation. A start, and an event with neither member, is judged by the session alone."""
    keeper, gen = keeper_of(state), state.get("keeperGen", 0)
    if session != keeper:
        return dict(_bad("not-keeper", "%s's question sheet is kept by %s, the session that continues it; nothing "
                         "was done" % (storage, keeper)), keeper=keeper, keeperGen=gen)
    if state.get("fallback"):
        successor = state["fallback"].get("successor")
        return dict(_bad("fell-back", "%s's conversation moved on to %s; its sheet takes no more steps"
                         % (storage, successor)), successor=successor)
    if event["event"] != "start" and "record" in event and (event["record"], event["keeperGen"]) != (storage, gen):
        return dict(_bad("stale", "the view this step was ordered from is not the record's now"), record=storage,
                    keeperGen=gen)
    return None


def _step_locked(session, storage, event, now, tz, held=None):
    """One step under the record's lock. `storage`: the record's storage session (its directory, its lock, the log's
    `src`); `session`: the session that steps (its staging, its receipt). `held`: an adopt-only start's reason for
    adopting nothing (run_step): unless it replays an adoption the record confirms, the step is a drain, answered with
    the reason as `held`."""
    STEP_ = STEP()
    rec, stage = record_dir(storage), staging_dir(session)
    why = record_problem(rec)
    if why:
        # Nothing read through it, nothing written: the record is not one this step can keep.
        return _bad("bad-record", why)
    path = os.path.join(rec, "state.json")
    try:
        state = _read_json(path)
    except FileNotFoundError:
        state = None
    name = event["event"]
    adopting = name == "start" and "adopt" in event["start"]
    refused = None
    if state is not None and not adopting:
        refused = _fence(session, storage, state, event)
        if refused is not None and refused["code"] != "fell-back":
            return refused                # nothing read through, nothing written, videos/ included
    # Before anything is admitted, what an earlier writer left in videos/ that the state names no more (V8). A step
    # refused because the record fell back runs it too, so a fallback that died before its own reclaim is finished by
    # the next step ordered on the record; there it is the committed state's reclaim, whose failure is left to the
    # writer after (_reclaimed), and the answer stays the fence's. It changes nothing the state says.
    if refused is not None:
        _reclaimed(rec, state)
        return refused
    try:
        reclaim(rec, state)
    except OSError as e:
        return _bad("bad-event", "the record's videos/ could not be read: %s" % e)
    _sweep(rec, stage)
    if state is None and name != "start":
        return _bad("no-record", "%s has no question sheet: only a start makes one" % session)
    again = _receipt(stage, event) if name == "start" and not adopting else None
    if again is not None and "adopted" in again:
        got = again["adopted"]
        # The adopting start ordered again: so only while the record is still the one it adopted, at that
        # generation, kept by this session (a start that died before its replace adopts anew).
        if not (state is not None and isinstance(got, dict) and got.get("record") == storage
                and keeper_of(state) == session and got.get("keeperGen") == state.get("keeperGen", 0)):
            again = {k: v for k, v in again.items() if k != "adopted"}
    replayed = again is not None and "adopted" in again
    if held is not None and name == "start" and not replayed:
        # Decided by the record's own word, as the replay is: a receipt whose adoption never committed is no replay.
        event, name, again = dict({k: v for k, v in event.items() if k != "start"}, event="drain"), "drain", None
        if state is None:
            return _bad("no-record", "%s has no question sheet: only a start makes one" % session)
    else:
        held = None
    if replayed:
        # Recognized before anything of the retry is read: it drains and does nothing a start does (N12). Its acks,
        # its list of agents (stale: an answer a subagent took since stays the subagent's) and its staged input are
        # not applied.
        event = {k: v for k, v in event.items() if k not in ("acked", "agents")}
        norm = dict(event, start={"source": event["start"]["source"], "again": again})
    copies = _Copies(rec)
    try:
        if not replayed:
            try:
                norm = _normalize(event, stage, state, copies)
            except Gone:
                return _bad("gone", "call %s: its staging is gone (acknowledged, or cleared by a start)"
                            % event["call"]["callId"])
            except (OSError, ValueError) as e:
                return _bad("bad-event", str(e))
            if again is not None:
                norm["start"]["again"] = again
        return _stepped(session, storage, event, now, tz, held, state, norm, name, adopting, replayed, copies)
    finally:
        copies.close()                    # a copy no question kept, whatever became of the step (V8)


def _stepped(session, storage, event, now, tz, held, state, norm, name, adopting, replayed, copies):
    """_step_locked once the event is normalized and its videos copied: the pure step, the answer, the write."""
    STEP_ = STEP()
    rec, stage = record_dir(storage), staging_dir(session)
    read = state
    data, size = _inbox_tail(rec, state)
    pdata, psize = _press_tail(rec, state)
    # Everything below a committed offset was applied: a file shorter than it lost appends an unclean stop kept
    # from the disk, and is read from its end (the door appends from the offset).
    state = _shortened(state, size, psize)
    regs = surfaces(now)
    # The facts are read here, under the lock, only where a version-2 registration is the next candidate (R10).
    seen = {}

    def facts():
        seen["facts"] = reach_facts(session, event.get("cwd", ""), event.get("launch", ""))
        return seen["facts"]

    surface, alive = suiting(regs, event.get("remote", False), facts)
    new, fx, writes, moves = STEP_.apply(state, data, norm, now, storage, surface, tz, pdata)
    if copies.strays(moves):
        # Only a copy this step made is renamed into videos/: anything else is no event the step takes.
        return _bad("bad-event", "a video's move names no copy this step made: %s" % copies.strays(moves)[0])
    seam = _seam(new, (norm["start"].get("transcript") or "") if name == "start" else "")
    if seam is not None:
        fx["seam"] = seam
    if state is None:
        # The door never appends without a state: an inbox or a press file already there is what an earlier record
        # left, applied or not, and none of it is this record's.
        new["inbox"]["offset"] = size
        if psize:
            new["press"] = {"offset": psize, "skipped": 0}
    unchanged = read is not None and dict(new, seq=read["seq"]) == read
    new["seq"] = read["seq"] if unchanged else (read["seq"] if read is not None else 0) + 1

    # The whole answer is composed before anything is written: no composer's failure follows a committed state.
    running = (event.get("agents") or {}).get("running") or []
    where = os.path.abspath(rec)
    if name == "start" or event.get("context") == "compact":
        after = {"resume": "a resume"}.get(norm["start"]["source"], "a start") if name == "start" \
            else "a compaction"
        st = fx.get("start") or {}
        if "adopted" in st:
            after = STEP_.MOVED_AFTER
        fx["context"] = STEP_.context(new, session, after, st.get("empty"),
                                      floor_known=name == "start" and norm["start"].get("floor") is not None,
                                      imported=[x["callId"] for x in st.get("imported", [])])
    view = STEP_.view(new, event.get("runner", "terminal"), where, surface, alive, tz, running,
                      seen.get("facts", STEP_.NOT_READ))
    if held is not None:
        fx["held"] = held
    out = _bounded({"ok": True, "seq": new["seq"], "view": view, "effects": fx})

    # What the replace forgets is made unavailable first: an acknowledged call's staging, and at a start every call's.
    # A death between the two leaves the outcome in `calls`, which answers a late step of that call; after the
    # replace, a late step finds no staging and is gone.
    for call_id in event.get("acked") or []:
        if _call_id_ok(call_id):
            _hide(stage, call_id)
    if name == "start" and not replayed:
        # (The adopting start ordered again does nothing a start does: its receipt and the staging stay as they are.)
        keep = _start_dirs(norm)
        try:
            listed = os.listdir(stage)
        except FileNotFoundError:
            listed = []
        for n in listed:
            if n != RECEIPT and not n.startswith(GONE) and n not in keep:
                _hide(stage, n)
        # Every start is counted (`started`, past the last count and never below the start's time in ms, so a
        # receipt lost or unreadable starts above any count a witness took): a /clear's witness binds it (start_mark).
        # `fence`: this start's module is one a step can fence (N8).
        prior = _start_count(stage)
        counted = {"started": max((prior or 0) + 1, int(STEP_.when(now).timestamp() * 1000)), "fence": 1, "set": SET}
        if adopting:
            counted["adopted"] = fx["start"]["adopted"]
            # The pointer before the replace that makes it mean anything; the receipt that tells this start's retry
            # what it adopted before it too (N12).
            _write_pointer(session, storage)
        os.makedirs(stage, mode=0o700, exist_ok=True)
        if "nonce" in norm["start"]:
            _write_file(stage, RECEIPT, _dumps(dict({"nonce": norm["start"]["nonce"], "empty": fx["start"]["empty"],
                                                     "imported": fx["start"]["imported"]}, **counted)).encode())
        else:
            _write_file(stage, RECEIPT, _dumps(counted).encode())   # no nonce: no retry of it is known, only its count

    if state is None:
        os.makedirs(rec, mode=0o700, exist_ok=True)
        if not os.path.exists(os.path.join(rec, "inbox.jsonl")):
            _write_file(rec, "inbox.jsonl", b"")
    for rel, body in writes.items():
        if not _holds(os.path.join(rec, rel), body):
            _write_file(rec, rel, body)
    # Each video an applied entry names is renamed to its hash before the state that names it is replaced; the
    # temporary files of every entry `apply` refused are removed with the step (_Copies.close).
    if moves:
        copy_seam("before-rename")
        copies.move(moves)
        copy_seam("moved")
    if not unchanged:
        _write_file(rec, "state.json", _dumps(new).encode())
    _reclaimed(rec, new)
    try:
        for n in os.listdir(stage):
            if n.startswith(GONE):
                _rmtree(os.path.join(stage, n))
    except FileNotFoundError:
        pass
    return out


def probe(session, remote=False, cwd="", launch="", move=False, wait_ms=0, transcript=""):
    """What the start choice asks of a record (I5, I8; C6.4's §S3): a few hundred bytes whatever the record holds.
    The record is read first: one that holds open questions, owed outcomes or queued lines takes the sheet whatever
    the surfaces say, so the facts are not read for it (nothing optional stands before that answer) and no version-2
    registration suits it. `remotes` counts the alive version-2 registrations; `facts` is there only when they were
    read (reach_facts' answer, None where it could not be read).

    C8 (§T4): `role` (keeper or predecessor, absent for a session with no role) and `storage`, with `keeper` or
    `successor` for a predecessor; the counts are of the record the session keeps, so a predecessor's are none. A
    keeper whose own transcript (`transcript`, else the index's) ends in a row naming another session is a
    predecessor all the same (N14). Where that cannot be told (the transcript, or the record, not read), `role` is
    `unknown` and `unknown` says why: neither role is guessed, and no counts are read. `move` (with `move`):
    None, or the move to this session and what it makes due, looked for until one is found or `wait_ms` has passed;
    read without the locks (the step decides again). None with `moveUnread` (why) where a keeper's transcript, or
    the record a move names, could not be read: not "no move"."""
    out = {"record": False, "open": 0, "pending": 0, "queued": 0}
    r = resolve_record(session)
    role = None
    if r is not None:
        role = r["role"]
        out["storage"] = r["storage"]
        if "unreadable" in r:
            role, out["unknown"] = "unknown", r["unreadable"]
        elif role == "keeper":
            own = transcript or S.transcript_path(session)
            try:
                row = moved_to(own) if own else None
            except OSError as e:
                role, out["unknown"], row = "unknown", "its transcript %s could not be read: %s" % (own, e), None
            if row is not None:
                role, out["successor"] = "predecessor", row["to"]
        elif r["fallback"]:
            out["successor"] = r["fallback"].get("successor")
        else:
            out["keeper"] = r["keeper"]
        out["role"] = role
    try:
        got = snapshot(r["storage"]) if role == "keeper" else None
    except Unreadable as e:
        got, out["role"], out["unknown"] = None, "unknown", str(e)
    if got is not None:
        state, tail, ptail = got
        out.update(record=True, open=len(state.get("questions") or []), pending=len(state.get("pending") or []),
                   queued=len(queued_lines(state, tail, ptail)))
    seen = {}

    def facts():
        seen["facts"] = reach_facts(session, cwd, launch)
        return seen["facts"]

    regs = surfaces()
    holds = out["open"] + out["pending"] + out["queued"] > 0
    surface, alive = suiting(regs, remote, None if holds else facts)
    out.update(surface=None if surface is None else {f: surface[f] for f in ("name", "url", "reach")},
               surfaces=alive, remotes=sum(1 for r in regs if r["alive"] and r["v"] == 2))
    if "facts" in seen:
        out["facts"] = seen["facts"]
    if move:
        out["move"] = _probe_move(session, wait_ms, transcript, out)
    return out


def _probe_move(session, wait_ms, transcript, out):
    """§T4's `move`: the record a move hands to the session and what it makes due, or None; where what it rests on
    could not be read, None and `out["moveUnread"]`. `seam` (where the fallback is due) holds what a fallback event
    carries back as its evidence: `record`, `keeperGen`, `transcript` and `end`, with the keys and `readAt`."""
    deadline = time.monotonic() + max(0, wait_ms) / 1000.0
    seen = {}                             # the transcripts read so far, so a poll reads only what was added since
    while True:
        try:
            found = find_move(session, transcript, seen)
        except OSError as e:
            out["moveUnread"] = str(e)
            return None
        if found is not None or time.monotonic() >= deadline:
            break
        time.sleep(MOVE_POLL_S)
    if found is None:
        return None
    m = {f: found[f] for f in ("storage", "keeper", "keeperGen")}
    m["due"], why = due(session)
    if m["due"] == "unknown":
        m["unknown"] = why                # neither transition is made: the session's own record was not read
    elif why:
        m["why"] = why
    held = waits(found["keeper"])
    if held:
        m["waits"] = held
    if m["due"] == "fallback":
        read_at = _now_ms()             # the clock the step stamps `acceptedAt` with, read before the keys are
        try:
            state = _state_of(found["storage"])
        except Unreadable as e:
            out["moveUnread"] = "the record of %s could not be read: %s" % (found["storage"], e)
            return None
        m["seam"] = {"record": found["storage"], "keeperGen": found["keeperGen"], "transcript": found["path"],
                     "end": found["at"], "keys": [o["key"] for o in (state or {}).get("pending") or []],
                     "readAt": read_at}
    return m


# ------------------------------------------------------------------ the project log (I12)

LOG_REMOVED = "removed with its sheet"    # the closing a removal writes for a question still open


class LogFailed(Exception):
    """The project log refused what the projection gave it: what it took is no longer owed, the rest is."""


def has_record(session):
    return os.path.isfile(os.path.join(record_dir(session), "state.json"))


def _log_problem(rec):
    """Why the projection may not read and replace the record's state (no link followed), or None."""
    try:
        if not stat.S_ISDIR(os.lstat(rec).st_mode):
            return "the record %s is not a directory" % rec
        if not stat.S_ISREG(os.lstat(os.path.join(rec, "state.json")).st_mode):
            return "the record's state.json is not a file"
    except FileNotFoundError:
        return None
    return None


_LOG_HELD = threading.local()


def _log_held():
    return _LOG_HELD.__dict__.setdefault("storages", set())


@contextlib.contextmanager
def _log_lock(storage):
    """The projection's own lock for the record (N17), taken once per thread: a projection a removal makes inside
    another's append (the same thread, the same record) goes on under the lock it holds."""
    held = _log_held()
    if storage in held:
        yield
        return
    with Lock(storage, ".log"):
        held.add(storage)
        try:
            yield
        finally:
            held.discard(storage)


def _record_events(project, sessions):
    """Every event the record's sessions wrote in the project, in both stores (N17)."""
    for session in dict.fromkeys(sessions):
        for store in ("log", S.HOST_STORE):
            for e in S._own_events(project, session, store):
                yield e


def _question_from(project, sessions, src, here):
    """The `from` a question's later event carries: the question's own, as the log holds it under any session of the
    record (close_questions does the same), else the alias the writer (the last of `sessions`, the keeper) goes by
    where it is now, else its short id."""
    for e in _record_events(project, sessions):
        if e["kind"] == "question" and e.get("src") == src and e.get("from"):
            return e["from"]
    now = here()
    return now[1] if now is not None and now[0].id == project.id else sessions[-1][:8]


def _read_state(rec):
    try:
        return _read_json(os.path.join(rec, "state.json"))
    except FileNotFoundError:
        return None


INCARNATION = ".incarnation"
NONCE_RE = re.compile(rb"[0-9a-f]{32}\n?")   # what a minter writes: 32 hex digits and a newline
NONCE_READ = 64                               # bytes of `.incarnation` read: a minted one is 33


def record_identity(rec, mint=False):
    """Which record a path names, so a projection, a removal or a /clear's note acts on the record it began from and
    never on one made at the same path since: (st_dev, st_ino, nonce) of the record directory, or None for none
    there. A filesystem may give a new directory the inode of one just removed, so the nonce, `.incarnation` in the
    record (not in state.json, and no part of what a step writes), tells them apart: minted once, by the first
    reader that binds to the record (`mint`, and smns-cleared.sh), with a no-clobber link, so concurrent minters
    read one. The nonce is "" while none is minted, and None when `.incarnation` holds anything but the minted 32
    hex digits or cannot be read (an unclean stop can leave it empty, or another process put a FIFO there): not
    known, never an identity (same_record). At most NONCE_READ bytes are read, as bytes."""
    try:
        st = os.lstat(rec)
    except FileNotFoundError:
        return None
    path = os.path.join(rec, INCARNATION)
    if mint and stat.S_ISDIR(st.st_mode) and not os.path.lexists(path):
        tmp = os.path.join(rec, ".tmp-" + uuid.uuid4().hex)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(uuid.uuid4().hex + "\n")
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            pass
        finally:
            os.unlink(tmp)
    try:
        with _open_regular(path) as f:   # a FIFO there blocks no one, a door under the record's lock above all
            raw = f.read(NONCE_READ)
        nonce = raw[:32].decode("ascii") if NONCE_RE.fullmatch(raw) else None
    except FileNotFoundError:
        nonce = ""
    except (OSError, Unreadable):
        nonce = None
    return st.st_dev, st.st_ino, nonce


IDENTITY_RE = re.compile(r"([0-9]+):([0-9]+):([0-9a-f]{32})")


def identity_text(identity):
    """An identity as a witness writes it (`sheet witness`, smns-cleared.sh): `<st_dev>:<st_ino>:<nonce>`."""
    return "%d:%d:%s" % identity


def parse_identity(text):
    """A witness's identity, or None when the text is no identity (no minted nonce in it)."""
    m = IDENTITY_RE.fullmatch(text or "")
    return (int(m.group(1)), int(m.group(2)), m.group(3)) if m else None


WITNESS_RE = re.compile(r"([0-9]+):([0-9]+):([0-9a-f]{32}):([0-9]{0,20})")


def _start_count(stage):
    """How far the record's starts were counted (the receipt's `started`, which every start raises): 0 for no
    receipt, or one written before starts were counted; None when the receipt cannot be read."""
    try:
        r = _read_json(os.path.join(stage, RECEIPT))
    except FileNotFoundError:
        return 0
    except (OSError, ValueError):
        return None
    if not isinstance(r, dict):
        return None
    n = r.get("started", 0)
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else None


def start_mark(session):
    """Which start the session's record last had, as a /clear's witness binds it: the count of its starts, from the
    receipt in the staging (every start raises it, a replay of an earlier start's nonce included); "" for none
    counted; None when it cannot be read (not known: no witness, and a removal keeps)."""
    n = _start_count(staging_dir(session))
    return None if n is None else str(n) if n else ""


def witness_text(identity, start):
    """A /clear's witness as `sheet witness` prints it: the record's identity and the start it had,
    `<st_dev>:<st_ino>:<nonce>:<start count>`."""
    return "%s:%s" % (identity_text(identity), start)


def parse_witness(text):
    """A /clear's witness: (identity, start count), or None when the text is none."""
    m = WITNESS_RE.fullmatch(text or "")
    return ((int(m.group(1)), int(m.group(2)), m.group(3)), m.group(4)) if m else None


def same_record(identity, witnessed):
    """Whether the record whose identity is `identity` (record_identity, now) is the one `witnessed` was: True only
    when both hold a minted nonce and agree; False when it is known not to be (no record there, another directory,
    another nonce, or no nonce where the witnessed record had one: a nonce is never taken away); None when it
    cannot be told (a nonce not read, or neither minted: the inode alone tells nothing). Only True acts."""
    if identity is None:
        return False
    if not isinstance(witnessed, tuple) or len(witnessed) != 3:
        return None
    if tuple(identity[:2]) != tuple(witnessed[:2]):
        return False
    now, then = identity[2], witnessed[2]
    if now and then:
        return now == then
    if now == "" and then:
        return False
    return None


def project_log(session, here=None, closing=False, rec=None):
    """The projection (I12): what the record at `rec` (the session's own by default; a removal's, detached) owes the
    project log, appended under the session's writer through append_host, whose (kind, src) rule appends nothing
    twice, then taken off `log.owed` by a replace under the lock. Each question's destination is decided once and
    recorded before anything of it is appended (`log.projects`, first decision kept, under the lock): the project
    the session is in now and a member of (`here(session)`: (project, alias), or None while it is in none or no
    member: the question waits, and every later event of it), so a retry after a death, or a projection overlapping
    a move to another project, sends it and every later event of it to the same project. `closing` (a removal): a
    closing for each question still open goes after what is owed, and is owed nothing; a destination recorded but
    not known here any more is then a debt (LogFailed), where otherwise it waits. The lock is held to read and to
    replace, never while the log is written. Returns {written, owed}, None for no record; raises LogFailed when the
    log refused a project's events (the others are taken, after the replace) or the session's place could not be
    read. Each reread under the lock is of the record the projection began from (its directory's identity, a
    positive match; a detached record, whose path is never made again, also when it cannot be told): one removed
    meanwhile, one made at its path since, and one that cannot be told from such, are changed in nothing.

    C8 (N17): `session` is any address of the record (a detached record's is its storage session); `src` keeps the
    storage session, the writer is the record's keeper, and a new question is placed where the keeper is. Under the
    projection's own lock for the record, an event already in the project under any session of the record (an
    earlier keeper's projection cut between its append and its replace, or one running beside this) counts as
    written and is not appended again."""
    here_of = here or (lambda s: S.held_member(s))
    if rec is None:
        session = storage_of(session)
        rec = record_dir(session)
    detached = rec != record_dir(session)
    # The projection's own lock is held from the snapshot that names the writer to the replace that takes what was
    # written off `log.owed`: two projections of the record (an earlier keeper's and the new one's, around an
    # adoption) never both append what one snapshot owed.
    with _log_lock(session):
        if not detached and _taken(session):
            raise Busy()   # what it owes goes with its keeper's move, and is written where that ends
        for _ in range(PROJECT_TRIES):
            done = _project_once(session, rec, detached, here_of, closing)
            if done is not _MOVED:
                return done
    raise Busy()


PROJECT_TRIES = 3
_MOVED = object()   # the record's keeper changed between the snapshot and a question's placement: begin again


def _project_once(session, rec, detached, here_of, closing):
    """One pass of project_log under the projection's lock: _MOVED where the record's keeper is no longer the
    writer its snapshot named when a question is to be placed (it is placed where the keeper is, N17)."""
    def still(identity):
        # The record it began from: a positive match. A detached record's path is its own (`.removed-<epoch>-<uuid>`,
        # never made again), so there one whose nonce was never minted, or cannot be read, is still it.
        same = same_record(identity, began)
        return same is True or detached and same is None
    with Lock(session):
        why = _log_problem(rec)
        if why:
            raise LogFailed(why)
        began = record_identity(rec, mint=rec == record_dir(session))
        state = _read_state(rec)
        if state is None:
            return None
        sessions = _sessions_of(state)
        writer = sessions[-1]
        owed = [dict(e) for e in state["log"]["owed"]]
        projects = dict(state["log"]["projects"])
        if closing:
            owed += [{"kind": "answered", "src": STEP().src(session, q["id"]), "text": LOG_REMOVED,
                      "closed": "removed"} for q in state["questions"]]
    if not owed:
        return {"written": 0, "owed": 0}
    cache = []

    def now():
        if not cache:
            try:
                cache.append(here_of(writer))
            except (OSError, S.LockBusy) as e:
                raise LogFailed("where the session is could not be read: %s" % e)
        return cache[0]

    def id_of(e):
        return e["src"].rsplit(":", 1)[1]
    unplaced = [id_of(e) for e in owed if e["kind"] == "question" and id_of(e) not in projects]
    if unplaced and now() is not None:
        with Lock(session):
            state = _read_state(rec) if still(record_identity(rec)) else None
            if state is None:
                return None
            if keeper_of(state) != writer:
                return _MOVED
            kept = state["log"]["projects"]
            placed = {i: now()[0].id for i in unplaced if i not in kept}
            if placed:
                kept.update(placed)
                state["seq"] += 1
                _write_file(rec, "state.json", _dumps(state).encode())
            projects = dict(kept)
    batches, froms, failed, debts = {}, {}, [], []
    for e in owed:
        id_ = id_of(e)
        pid = projects.get(id_)
        if pid is None:
            continue   # its question has no destination yet: it, and every later event of it, waits
        project = S.known_project(pid)
        if project is None:
            debts.append("%s's project %s is not known here" % (id_, pid))
            continue
        if e["kind"] == "question":
            where = now()
            alias = where[1] if where is not None and where[0].id == pid else S.alias_in(project, writer)
            froms[e["src"]] = alias
            event = {"kind": "question", "from": alias, "to": "host", "text": e["text"], "choices": e["choices"],
                     "src": e["src"]}
        else:
            if e["src"] not in froms:
                froms[e["src"]] = _question_from(project, sessions, e["src"], now)
            event = {"kind": "answered", "from": froms[e["src"]], "src": e["src"], "text": e["text"]}
            if "closed" in e:
                event["closed"] = e["closed"]
        batches.setdefault(project.id, (project, []))[1].append((e.get("n"), event))
    written = set()
    for project, batch in batches.values():
        try:
            there = {(e["kind"], e.get("src")) for e in _record_events(project, sessions)}
            fresh = [event for _, event in batch if (event["kind"], event["src"]) not in there]
            if fresh:
                S.append_host(project, writer, fresh)
        except (OSError, S.LockBusy, S.LogWriteFailed) as e:
            failed.append("%s: %s" % (project.name, e))
            continue
        written |= {n for n, _ in batch if n is not None}
    left = len([e for e in owed if "n" in e])
    if written:
        with Lock(session):
            state = _read_state(rec) if still(record_identity(rec)) else None
            if state is not None:
                log = state["log"]
                log["owed"] = [e for e in log["owed"] if e["n"] not in written]
                state["seq"] += 1
                _write_file(rec, "state.json", _dumps(state).encode())
                left = len(log["owed"])
    if failed or (closing and debts):
        raise LogFailed("; ".join(failed + (debts if closing else [])))
    return {"written": len(written), "owed": left}


# ------------------------------------------------------------------ the command's acts on a sheet (I3)

HANDLE_RE = re.compile(r"^(q[1-9][0-9]{0,8})(?:@([1-9][0-9]*))?$")
IMAGE_EXTS = ("png", "jpg", "jpeg", "gif", "webp")


def _new_key():
    return "cli-" + uuid.uuid4().hex[:16]


def _own(session, verb):
    """U12: a session does not act on its own sheet; its human does, from a surface. Its own is the sheet of any
    record it has a role on, under any of the record's addresses (C8, N15)."""
    if not os.environ.get("CLAUDE_CODE_SESSION_ID"):
        return
    try:
        state = _read_state(record_dir(storage_of(session)))
    except (OSError, ValueError):
        state = None
    _own_of(session, state, verb)


def _own_of(session, state, verb):
    """_own's judgement of one read of the record's state: the first look, and again under the append's lock."""
    me = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not me:
        return
    names = {session}
    if isinstance(state, dict) and isinstance(state.get("session"), str):
        names.update(_sessions_of(state))
    if me in names:
        S.die("sheet %s: a session does not %s its own sheet; its human does, from a surface" % (verb, verb), 2)


def _model_or_die(session, verb):
    try:
        m = model(storage_of(session))
    except Busy:
        S.die("sheet %s: %s's record kept changing while it was read; try again" % (verb, session), EXIT_BUSY)
    except Unreadable as e:
        S.die("sheet %s: %s's sheet could not be read: %s" % (verb, session, e), 1)
    if m is None:
        S.die("no sheet: %s has no question sheet on this machine" % session, EXIT_NO_SHEET)
    return m


def _resolve_pick(q, word):
    """A pick as `answer` takes one: a place among the options (from 1), or a label: as written first, then the one
    label it names with surrounding whitespace forgiven, then in any case. Two labels a forgiving match names are
    neither."""
    labels = [o["label"] for o in q.get("options") or []]
    w = word.strip()
    if re.fullmatch(r"[0-9]+", w) and 1 <= int(w) <= len(labels):
        return labels[int(w) - 1]
    if word in labels:
        return word
    for same in (lambda x: x.strip() == w, lambda x: x.strip().lower() == w.lower()):
        found = [x for x in labels if same(x)]
        if found:
            return found[0] if len(found) == 1 else None
    return None


def cli_answer(session, handle, picks, text):
    """The line `answer` sends, read against what the human saw: a bare id only at revision 1, a handle's revision
    the current one."""
    m = _model_or_die(session, "answer")
    hm = HANDLE_RE.fullmatch(handle)
    if not hm:
        S.die("sheet answer: %s is no question's handle (q7, or q7@2 after a revise)" % handle, 2)
    id_, rev = hm.group(1), int(hm.group(2)) if hm.group(2) else 1
    q = next((x for x in m["open"] if x["id"] == id_), None)
    if q is None:
        hidden = any(h["id"] == id_ for h in m["hidden"])
        S.die("sheet answer: %s is not open%s" % (id_, " (a dismissal of it is queued)" if hidden else ""), 2)
    if rev != q["revision"]:
        S.die("sheet answer: %s is at revision %d: show it again, then answer %s@%d"
              % (id_, q["revision"], id_, q["revision"]), 2)
    labels = []
    for w in picks:
        label = _resolve_pick(q, w)
        if label is None:
            S.die("sheet answer: %s has no option %s at revision %d" % (q["handle"], json.dumps(w, ensure_ascii=False),
                                                                       q["revision"]), 2)
        labels.append(label)
    if len(labels) > 1 and not q.get("multiSelect"):
        S.die("sheet answer: %s takes one pick" % q["handle"], 2)
    if not labels and not text:
        S.die("sheet answer: give --pick or --text", 2)
    line = {"v": 1, "key": _new_key(), "kind": "answer", "id": id_, "revision": q["revision"]}
    if labels:
        line["picks"] = labels
    if text:
        line["text"] = text
    line["by"] = "cli"
    return line


def _upload_ext(src):
    """An image `answer` may copy: its extension, or the refusal."""
    ext = os.path.splitext(src)[1][1:].lower()
    if ext not in IMAGE_EXTS:
        S.die("sheet answer: --image takes a %s file" % ", ".join(IMAGE_EXTS), 2)
    if not os.path.isfile(src):
        S.die("sheet answer: %s is not a file" % src, 2)
    return ext


def copy_upload(session, src):
    """An image copied into the record's uploads/ under a name of its own, for an answer to name."""
    ext = _upload_ext(src)
    rec = record_dir(storage_of(session))
    why = record_problem(rec)
    if why:
        S.die("sheet answer: %s; nothing copied" % why, 1)
    if not os.path.isfile(os.path.join(rec, "state.json")):
        S.die("no sheet: %s has no question sheet on this machine" % session, EXIT_NO_SHEET)
    uploads = os.path.join(rec, "uploads")
    if os.path.islink(uploads):
        S.die("sheet answer: uploads/ is not a directory of the record", 2)
    os.makedirs(uploads, mode=0o700, exist_ok=True)
    name = "uploads/cli-%s.%s" % (uuid.uuid4().hex[:16], ext)
    tmp = os.path.join(uploads, ".tmp-" + uuid.uuid4().hex)
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, os.path.join(rec, name))
    except BaseException:
        try:
            os.unlink(tmp)                # a copy cut short (a full disk) leaves nothing behind
        except OSError:
            pass
        raise
    return name


def _send(session, lines, own=None):
    """Lines through the door, as one call: the door's own output, printed."""
    data = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines).encode()
    print(json.dumps(put(session, data, own=own), ensure_ascii=False))


def finish_removed(now_s=None):
    """What earlier removals left in sheet/ (a death, a deletion that failed, a record whose closings the log did not
    take), once older than a minute, so a removal in progress elsewhere keeps its own: a detached record's log is
    projected (what it owes, and its open questions closed), then it is deleted; one whose log the projection could
    not write stays for the next removal or sweep. Anything else is deleted. Returns what stays, as reasons."""
    root = sheet_root()
    now_s = time.time() if now_s is None else now_s
    try:
        names = os.listdir(root)
    except FileNotFoundError:
        return []
    stays = []
    for n in names:
        if not n.startswith(REMOVED):
            continue
        try:
            at = int(n[len(REMOVED):].split("-", 1)[0])
        except ValueError:
            at = 0
        if now_s - at <= REMOVED_AGE_S:
            continue
        path = os.path.join(root, n)
        why = _project_detached(path)
        if why:
            stays.append("%s: %s" % (path, why))
            continue
        shutil.rmtree(path, ignore_errors=True)
    return stays


def _project_detached(path):
    """A detached record's log written (project_log with `closing`), or why not, so it stays. None, to be deleted:
    no path, a staging or a record with no state.json (nothing it holds is owed), one whose state.json is a link
    (no state the sheet wrote). A state.json that cannot be read, or reads as no record's, is a why: a record whose
    debts cannot be known stays. Whatever else fails stays too, said; it fails for this one alone."""
    if not path:
        return None
    try:
        if _log_problem(path) is not None:
            return None
    except OSError as e:
        return "it could not be looked at: %s" % e
    try:
        state = _read_state(path)
    except (OSError, ValueError) as e:
        return "its state.json could not be read: %s" % e
    if state is None:
        return None
    session = state.get("session") if isinstance(state, dict) else None
    if not isinstance(session, str) or not S.UUID_RE.fullmatch(session):
        return "its state.json names no session"
    try:
        project_log(session, closing=True, rec=path)
    except LogFailed as e:
        return str(e)
    except Busy:
        return "its sheet's lock was busy"
    except Exception as e:  # noqa: BLE001 — one leftover's failure is not the others'
        return "%s: %s" % (type(e).__name__, e)
    return None


class _NoLock:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class Refused(Exception):
    """A removal refused or left unfinished: what to say, and the command's exit code."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def remove(session, cleared=False, witnessed=None, clearing=None, started=None):
    """remove_record for the command: a refusal is its exit."""
    try:
        remove_record(session, cleared, witnessed=witnessed, clearing=clearing, started=started)
    except Refused as e:
        S.die(str(e), e.code)


def remove_record(session, cleared=False, witnessed=None, touched=None, confirm=None, clearing=None, started=None):
    """A stopped session's record and its staging (I1, M2), and its log (I12, M6). Liveness is checked before the lock
    and again under it (a session resumed while this waited; not with `cleared`, the session a /clear left); under
    the lock the staging, then the record, are detached, each by one rename inside sheet/, so no reader or step sees
    part of a removal, and a record that cannot be detached gets its staging back. Only then, the removal decided, is
    the detached record's log projected: what it still owes, then a closing for each question still open; a refusal
    before it publishes nothing. A record whose log could not all be written stays detached (Refused, 1) and the next
    removal or the daemon's sweep finishes it (finish_removed); otherwise both are deleted, and what could not be is
    said. `witnessed` (the daemon's sweep, and a /clear's removal, which checks no liveness) and `touched` (the
    sweep): the record's identity (record_identity) and its state.json's st_mtime_ns the removal was decided on,
    looked at again under the lock; another record there, one that cannot be told from another (same_record), or
    one changed since, is refused (2); `confirm`, a check the removal rests on (the sweep's: the transcript gone,
    or what a /clear's note describes), is run again there, and anything but True, or a failure, refuses (2).
    `clearing` (a /clear's removal: the pid of the process that cleared): under the lock, a session another process
    runs (a resume of the session left) is refused (2), and so is one whose liveness cannot be told. `started` (with
    a /clear's witness): the start the record had then (start_mark); one started since (a resume, even one that
    has stopped again), or whose start cannot be read, is refused (2). The lock file stays.

    C8 (N16): `session` is an address; the record is judged on its keeper: the keeper's liveness, its other process
    and its start, under the storage session's lock and then the keeper's own. A /clear's removal (`cleared`) is
    the keeper's only. The stagings of every session the record names go with it, and the pointers after it."""
    r = resolve_record(session)
    if r is not None and "unreadable" in r:
        # Its keeper not known, nothing it rests on can be judged: refused, every path left as it was.
        raise Refused("sheet remove: %s; nothing removed" % r["unreadable"], 1)
    storage = r["storage"] if r else session
    keeper = (r or {}).get("keeper") or storage
    if cleared and keeper != session:
        raise Refused("sheet remove: %s does not keep the sheet it names (%s keeps it); nothing removed"
                      % (session, keeper), 2)
    if not cleared and S.session_running(keeper):
        raise Refused("sheet remove: %s runs; its sheet goes when it stops" % keeper if keeper == session else
                      "sheet remove: %s's sheet is kept by %s, which runs; it goes when that stops"
                      % (session, keeper), 2)
    finish_removed()
    detached, pointers = [], []
    try:
        with Lock(storage), (Lock(keeper) if keeper != storage else _NoLock()):
            rec = record_dir(storage)
            # The record directory itself a link (or not a directory): refused before anything is detached, every
            # path left as it was. A real one holding a link is removed: the removal unlinks the link, never what it
            # points to (rmtree follows no link).
            try:
                is_dir = stat.S_ISDIR(os.lstat(rec).st_mode)
            except FileNotFoundError:
                is_dir = True
            if not is_dir:
                raise Refused("sheet remove: the record %s is not a directory; nothing removed" % rec, 1)
            if not os.path.isfile(os.path.join(rec, "state.json")):
                raise Refused("no sheet: %s has no question sheet on this machine" % session, EXIT_NO_SHEET)
            try:
                state = _state_of(storage)
            except Unreadable as e:
                raise Refused("sheet remove: %s; nothing removed" % e, 1)
            names = _sessions_of(state) if state is not None else [storage]
            if names[-1] != keeper:
                raise Refused("sheet remove: %s's sheet changed keeper while this waited; it stays" % session, 2)
            session = keeper             # what follows is judged on the keeper
            if not cleared and S.running_now(session):
                raise Refused("sheet remove: %s started while this waited; its sheet stays" % session, 2)
            if clearing is not None:
                try:
                    other = S.running_elsewhere(session, clearing)
                except OSError as e:
                    raise Refused("sheet remove: whether another process runs %s could not be told (%s); its sheet "
                                  "stays" % (session, e), 2)
                if other is not None:
                    raise Refused("sheet remove: %s runs in another process (pid %s) since the /clear; its sheet "
                                  "stays" % (session, other.get("pid")), 2)
            if witnessed is not None:
                same = same_record(record_identity(rec), tuple(witnessed))
                if same is None:
                    raise Refused("sheet remove: whether %s's sheet is the record the removal was decided on could "
                                  "not be told (its .incarnation holds no nonce that can be read); it stays"
                                  % session, 2)
                if not same or touched is not None \
                        and os.stat(os.path.join(rec, "state.json")).st_mtime_ns != touched:
                    raise Refused("sheet remove: %s's sheet is not the record the removal was decided on, or changed "
                                  "since; it stays" % session, 2)
            if started is not None:
                now = start_mark(session)
                if now is None:
                    raise Refused("sheet remove: which start %s's sheet last had could not be told; it stays"
                                  % session, 2)
                if now != started:
                    raise Refused("sheet remove: %s's sheet was started since the /clear (a resume); it stays"
                                  % session, 2)
            if confirm is not None:
                try:
                    confirmed = confirm() is True
                except Exception as e:  # noqa: BLE001 — what it rests on not known: the sheet stays
                    raise Refused("sheet remove: what %s's removal rests on could not be looked at again (%s); it "
                                  "stays" % (session, e), 2)
                if not confirmed:
                    raise Refused("sheet remove: what %s's removal rests on holds no more; it stays" % session, 2)
            pointers = [pointer_path(n) for n in names if n != storage]
            for d in [staging_dir(n) for n in dict.fromkeys(names)] + [rec]:
                if os.path.exists(d):
                    to = os.path.join(sheet_root(), "%s%d-%s" % (REMOVED, int(time.time()), uuid.uuid4().hex))
                    try:
                        os.rename(d, to)
                    except OSError as e:
                        for back, was in reversed(detached):
                            os.rename(was, back)
                        raise Refused("sheet remove: %s could not be detached (%s); the sheet is still there"
                                      % (d, e), 1)
                    detached.append((d, to))
            for path in pointers:         # each meant nothing once its record was detached
                _unlink(path)
    except Busy:
        raise Refused("sheet remove: %s's sheet is busy; try again" % session, EXIT_BUSY)
    stays = _project_detached(dict(detached).get(rec, ""))
    left = []
    for d, to in detached:
        if d == rec and stays:
            continue
        try:
            shutil.rmtree(to)
        except OSError as e:
            left.append("%s (%s)" % (to, e))
    if stays:
        raise Refused("sheet remove: %s's sheet is removed, but its project log could not be written (%s); it is kept "
                      "aside, and the next removal or the daemon's sweep writes it" % (session, stays), 1)
    if left:
        raise Refused("sheet remove: %s's sheet is removed, but these could not be deleted (the next removal deletes "
                      "them): %s" % (session, "; ".join(left)), 1)


PREFIX_RE = re.compile(r"^[0-9a-f][0-9a-f-]{7,34}$")


def recorded(prefix):
    """The sessions with a record under sheet/, or a pointer to one (C8: a keeper's), whose id begins with `prefix`,
    in order."""
    try:
        names = os.listdir(sheet_root())
    except OSError:
        return []
    try:
        pointers = os.listdir(os.path.join(sheet_root(), KEEPERS))
    except OSError:
        pointers = []
    return sorted({n for n in names if n.startswith(prefix) and S.UUID_RE.fullmatch(n) and has_record(n)}
                  | {n for n in pointers if n.startswith(prefix) and S.UUID_RE.fullmatch(n)
                     and resolve_record(n) is not None})


def resolve(a, verb):
    """The session a verb names: --session as given (no registry read), else the member as the control verbs
    resolve one; where no member matches, a unique prefix of 8 characters or more of a session that has a record
    (what the band prints, `sminos sheet show <first 8>`, M5: a sheet's session need not be a member)."""
    if bool(a.member) == bool(a.session):
        S.die("usage: sminos sheet %s (<member> | --session <id>%s)"
              % (verb, " | --storage <id>" if verb == "put" else ""))
    if a.session:
        if not S.UUID_RE.fullmatch(a.session):
            S.die("sheet %s: --session takes an engine session id" % verb)
        return a.session
    target = None
    if PREFIX_RE.fullmatch(a.member):
        target = S.find_target(a.member)
        found = recorded(a.member) if target[0] == "none" else []
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            S.die("sheet %s: '%s' begins more than one sheet's session: %s; name it whole with --session"
                  % (verb, a.member, ", ".join(found)), S.EXIT_UNKNOWN)
    return S.bridge_module().watch_session(a.member, target)


def _split_who(a, verb):
    """For a verb whose other words follow the session (`dismiss`): the member is the first word unless --session
    names the session."""
    words = list(a.words)
    if not a.session:
        if not words:
            S.die("usage: sminos sheet %s (<member> | --session <id>) ..." % verb)
        a.member = words.pop(0)
    else:
        a.member = ""
    return resolve(a, verb), words


def cmd_sheet(a):
    op = getattr(a, "sheet_op", None)
    if op == "put":
        if a.storage is not None:
            # The record whose directory is this session, and no other: no member, no alias, no pointer (#783).
            if a.member is not None or a.session is not None:
                S.die("usage: sminos sheet put (<member> | --session <id> | --storage <id>): --storage goes alone; "
                      "nothing appended")
            if not S.UUID_RE.fullmatch(a.storage):
                S.die("sheet put: --storage takes an engine session id; nothing appended")
            session = a.storage
        else:
            session = resolve(a, "put")
        if (a.keeper is None) != (a.keeper_gen is None):
            S.die("sheet put: --keeper and --keeper-gen go together; nothing appended", 2)
        if a.keeper is not None and not (S.UUID_RE.fullmatch(a.keeper) and a.keeper_gen >= 0):
            S.die("sheet put: --keeper takes an engine session id and --keeper-gen an integer from 0; nothing "
                  "appended", 2)
        judged = None if a.keeper is None else (a.keeper, a.keeper_gen)
        print(json.dumps(put(session, sys.stdin.buffer.read(), wait=not a.no_wait, judged=judged,
                             exact=a.storage is not None), ensure_ascii=False))
        return
    if op == "show":
        session = resolve(a, "show")
        keys = None
        if a.keys is not None:
            if not a.json:
                S.die("sheet show: --keys goes with --json")
            keys = [k for k in a.keys.split(",") if k]
            if not keys or len(keys) > KEYS_MAX or not all(KEY_RE.fullmatch(k) for k in keys):
                S.die("sheet show: --keys takes 1 to %d keys, comma-separated" % KEYS_MAX)
        try:
            m = model(storage_of(session), keys)
        except Busy:
            S.die("sheet show: %s's record kept changing while it was read; read again" % session, EXIT_BUSY)
        except Unreadable as e:
            S.die("sheet show: %s's sheet could not be read: %s" % (session, e), 1)
        if m is None:
            S.die("no sheet: %s has no question sheet on this machine" % session, EXIT_NO_SHEET)
        m = printable(m)
        print(json.dumps(m, ensure_ascii=False) if a.json else text(m, asked=session))
        return
    if op == "answer":
        session = resolve(a, "answer")
        _own(session, "answer")
        if a.text and len(a.text) > 20000:
            S.die("sheet answer: --text is at most 20,000 characters", 2)
        if len(a.image) > 8:
            S.die("sheet answer: at most 8 images", 2)
        line = cli_answer(session, a.handle, a.pick, a.text or "")     # refused before anything is copied
        storage = storage_of(session)
        for f in a.image:
            _upload_ext(f)
        images, progress = [], {}
        try:
            for f in a.image:
                images.append(copy_upload(session, f))
            if images:
                by = line.pop("by")
                line.update(images=images, by=by)
            appended = append(session, [line], progress, own="answer")
        except BaseException:
            # Anything that stops this call before the door wrote (a refusal, a full disk, a copy that failed), or
            # after it cut its write back, takes its uploads back. Once the door began to write and was not cut
            # back (an interrupt at or after the write), the line may name them: they stay. Once appended, the
            # line names them: what fails after keeps them.
            if progress.get("writing"):
                raise
            for name in images:
                try:
                    os.unlink(os.path.join(record_dir(storage), name))
                except OSError:
                    pass
            raise
        print(json.dumps(told(session, appended), ensure_ascii=False))
        return
    if op == "dismiss":
        session, ids = _split_who(a, "dismiss")
        _own(session, "dismiss")
        if not ids:
            S.die("usage: sminos sheet dismiss (<member> | --session <id>) <q>...")
        m = _model_or_die(session, "dismiss")
        listed = {q["id"] for q in m["open"]} | {h["id"] for h in m["hidden"]}
        lines = []
        for w in ids:
            hm = HANDLE_RE.fullmatch(w)
            if not hm:
                S.die("sheet dismiss: %s is no question's id" % w, 2)
            if hm.group(1) not in listed:
                S.die("sheet dismiss: %s is not open" % hm.group(1), 2)
            lines.append({"v": 1, "key": _new_key(), "kind": "dismiss", "id": hm.group(1), "by": "cli"})
        _send(session, lines, own="dismiss")
        return
    if op == "retract":
        session = resolve(a, "retract")
        _own(session, "retract")
        if not KEY_RE.fullmatch(a.target):
            S.die("sheet retract: %s is no key" % a.target, 2)
        _send(session, [{"v": 1, "key": _new_key(), "kind": "retract", "target": a.target, "by": "cli"}], own="retract")
        return
    if op == "remove":
        session = resolve(a, "remove")
        witnessed = started = None
        if a.cleared:
            # What a /clear left goes with no liveness check (the clearing process may still be on record as running
            # it), so only the record witnessed at the clear may go: never one a resume of that session made since.
            # Nor while another process runs it (a resume during a retry): only the clearing process is excused.
            witness = parse_witness(a.witness)
            if witness is None:
                S.die("sheet remove: --cleared takes --witness, the record the /clear left as `sminos sheet witness` "
                      "printed it then; nothing removed", 2)
            witnessed, started = witness
            if a.clearing is None or a.clearing < 1:
                S.die("sheet remove: --cleared takes --clearing <pid>, the process that cleared; nothing removed", 2)
        elif a.witness is not None or a.clearing is not None:
            S.die("sheet remove: --witness and --clearing go with --cleared", 2)
        remove(session, cleared=a.cleared, witnessed=witnessed, clearing=a.clearing,
               started=started if a.cleared else None)
        print("removed %s's question sheet" % session)
        return
    if op == "surfaces":
        regs = surfaces()
        if a.json:
            print(json.dumps({"surfaces": regs}, ensure_ascii=False))
        else:
            print("\n".join("%s  %s  %s  %s" % (r["name"], terminal_safe(r["url"]), r["reach"],
                                                 "alive" if r["alive"] else "stale")
                            for r in regs) or "no surface registered")
        return
    if op == "version":
        # `putStorage`: this door takes `put --storage` (#783), which an earlier one refuses with its usage error, as
        # a malformed line would be; the set states it from version 5 (examples/door/version*.json).
        out = {"set": SET, "putStorage": True}
        if a.session is not None:
            if not S.UUID_RE.fullmatch(a.session):
                S.die("sheet version: --session takes an engine session id")    # exit 2: no session named
            r = resolve_record(a.session)
            if r is None:
                S.die("no sheet: %s has no question sheet on this machine" % a.session, EXIT_NO_SHEET)
            if "unreadable" in r:
                # Not "no sheet": a caller reads exit 3 as a session with none, and this one has a record.
                S.die("sheet version: %s's sheet could not be read: %s" % (a.session, r["unreadable"]), 1)
            keeper = r["keeper"]
            if not (isinstance(keeper, str) and S.UUID_RE.fullmatch(keeper)):
                # A record's own word, checked whole before it names a path (staging_dir).
                S.die("sheet version: %s's sheet could not be read: its keeper is no session id" % a.session, 1)
            try:
                receipt = _read_json(os.path.join(staging_dir(keeper), RECEIPT))
            except (OSError, ValueError):
                receipt = None
            start_set = receipt.get("set") if isinstance(receipt, dict) else None
            out.update(session=a.session, keeper=keeper, running=bool(S.running_now(keeper)),
                       startSet=start_set if isinstance(start_set, int) and not isinstance(start_set, bool) else None)
        print(json.dumps(out))
        return
    if op in ("step", "probe", "log", "witness"):
        if not a.session or not S.UUID_RE.fullmatch(a.session):
            S.die("sheet %s: the question sheet's own verb, not for people; --session takes an engine session id"
                  % op)
        if op == "witness":
            # The record's identity now, its nonce minted if none is (as smns-cleared.sh does): what the mod takes
            # at a /clear and hands each removal of the record left (`remove --cleared --witness`). The record the
            # session keeps (C8: its own, or another's by its pointer), with the session's own start count.
            r = resolve_record(a.session)
            rec = record_dir(r["storage"] if r else a.session)
            try:
                identity = record_identity(rec, mint=True) if r is not None and r["keeper"] == a.session \
                    and os.path.isfile(os.path.join(rec, "state.json")) else None
            except OSError as e:
                S.die("sheet witness: %s's sheet could not be looked at: %s" % (a.session, e), 1)
            if identity is None:
                S.die("no sheet: %s has no question sheet on this machine" % a.session, EXIT_NO_SHEET)
            if not identity[2]:
                S.die("sheet witness: %s's sheet holds no nonce that can be read; it has no identity" % a.session, 1)
            start = start_mark(a.session)
            if start is None:
                S.die("sheet witness: which start %s's sheet last had could not be read; it has no witness"
                      % a.session, 1)
            print(witness_text(identity, start))
        elif op == "step":
            print(_dumps(run_step(a.session, sys.stdin.buffer.read())))
        elif op == "log":
            try:
                out = project_log(a.session)
            except Busy:
                S.die("sheet log: %s's sheet is busy; the next projection writes it" % a.session, EXIT_BUSY)
            except LogFailed as e:
                S.die("sheet log: %s's project log could not be written: %s" % (a.session, e), 1)
            if out is None:
                S.die("no sheet: %s has no question sheet on this machine" % a.session, EXIT_NO_SHEET)
            print(json.dumps(dict({"session": a.session}, **out)))
        else:
            if a.launch and not S.records_module().LAUNCH_RE.fullmatch(a.launch):
                S.die("sheet probe: --launch takes a launch id (32 hex digits)")
            if len(a.cwd) > EVENT_CWD:
                S.die("sheet probe: --cwd is at most %d characters" % EVENT_CWD)
            if a.wait and not a.move:
                S.die("sheet probe: --wait goes with --move")
            if a.wait < 0 or a.wait > 60000:
                S.die("sheet probe: --wait is 0 to 60000 milliseconds")
            if len(a.transcript) > EVENT_CWD:
                S.die("sheet probe: --transcript is at most %d characters" % EVENT_CWD)
            try:
                out = probe(a.session, remote=a.remote, cwd=a.cwd, launch=a.launch, move=a.move, wait_ms=a.wait,
                            transcript=a.transcript)
            except Busy:
                S.die("sheet probe: %s's record kept changing while it was read" % a.session, EXIT_BUSY)
            print(json.dumps(out, ensure_ascii=False))
        return
    S.die("usage: sminos sheet show|answer|dismiss|retract|put|remove (<member> | --session <id>) ... | surfaces")
