#!/usr/bin/env python3
"""Writes sminos/types/tasks/: the Task Board's published set (contracts X1, X2, X3 and X6 of
docs/doperpowers/specs/2026-11-27-task-board-design.md; its child B1's execution document
docs/doperpowers/plans/2026-11-27-task-board-b1.md, §1 to §3 and §5, gate G1; from version 6, its child B6's
docs/doperpowers/plans/2026-12-01-task-board-b6-times-reopen-sort.md, §23 and §24). MAWS's children pin a copy.

Every store, every `after`, every verdict, every reader's answer and every text here is written by hand from the
composite and the execution document, never computed by sminos_tasks or any command: the set is what the commands
are held to, not their output (the house rule of sheet-contract.gen.py and dx4-jobs.gen.py). What the generator
does compute is bookkeeping a hand would only get wrong: a line's digest, a file's SHA-256, the manifest. It is
deterministic: fixed session ids, thread ids, keys and times.

    python3 -B tasks-contract.gen.py                 # writes the set in place (sminos/types/tasks/)
    python3 -B tasks-contract.gen.py --out <dir>     # writes it into <dir> (made empty first)
    python3 -B tasks-contract.gen.py --check         # the committed set is this generator's, byte for byte

Each prints `tasks-contract: <n> cases, digest <sha256>`.
"""

import copy
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
SET = os.path.join(os.path.dirname(HERE), "types", "tasks")
SET_VERSION = 6          # the set's publication (README, "Versions"); the store's own version stays 1
FILES = {}               # path in the set -> bytes
CASES = []


# ------------------------------------------------------------------ serialization


def dump(obj):
    """The set's serialization of a JSON document, a store's state.json included: what a step's result is compared
    in once the command's own bytes are read and written again this way."""
    return (json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=False) + "\n").encode()


def jline(obj):
    """A door's line or a verdict as the commands print one: compact, its keys in the order given."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def digest(line):
    """`applied[key].digest`: the SHA-256 of the line as canonical JSON (keys sorted, compact, UTF-8)."""
    return sha(json.dumps(line, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def put(path, data):
    FILES[path] = data if isinstance(data, bytes) else data.encode()


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


# ------------------------------------------------------------------ schemas (JSON Schema 2020-12, the sheet's subset)

T_TIME = {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\\.[0-9]{3}Z$"}
T_UUID = {"type": "string", "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"}
T_TASK = {"type": "string", "pattern": "^t[1-9][0-9]*$"}
T_OKEY = {"type": "string", "pattern": "^t[1-9][0-9]*\\.[1-9][0-9]*$"}
T_DATE = {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"}
T_TAG = {"type": "string", "pattern": "^[a-z0-9-]{1,32}$"}
T_SHA = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
T_INT0 = {"type": "integer", "minimum": 0}
T_INT1 = {"type": "integer", "minimum": 1}
T_SET = {"type": "integer", "minimum": 6}      # the set a reader implements: this one, or a later
T_STR = {"type": "string"}
NULL = {"type": "null"}
STATES = ["open", "done", "declined", "withdrawn"]
CLASSES = ["blocking", "needed", "optional"]
TOLD = ["now", "wake", "next-start", "ended", "maws"]
ACTS = ["done", "decline", "comment", "seen", "shown", "tell", "reopen"]
WHY_NONE = ["not-addressable", "no-writer", "log-refused"]


def obj(props, required, extra=False):
    """A closed object, or (extra=None) one whose unknown fields are allowed: a store's objects keep every field
    they do not know (D3), so their schema refuses none."""
    out = {"type": "object", "properties": props, "required": required}
    if extra is not None:
        out["additionalProperties"] = extra
    return out


def open_obj(props, required):
    return obj(props, required, extra=None)


def arr(items, **bounds):
    return {"type": "array", "items": items, **bounds}


def one_of(*shapes):
    return {"oneOf": list(shapes)}


def ref(name):
    return {"$ref": "#/$defs/" + name}


AGENT = open_obj({"id": {"type": "string", "pattern": "^[A-Za-z0-9_.@-]{1,128}$"},
                  "name": one_of({"type": "string", "pattern": "^[A-Za-z0-9_.-]{1,64}$"}, NULL)}, ["id", "name"])
ASKER = open_obj({"thread": one_of(ref("uuid"), NULL), "session": ref("uuid"), "alias": one_of(T_STR, NULL),
                  "agent": one_of(ref("agent"), NULL)}, ["thread", "session", "alias", "agent"])
BY_AGENT = open_obj({"session": ref("uuid"), "alias": one_of(T_STR, NULL), "agent": one_of(ref("agent"), NULL)},
                    ["session", "alias", "agent"])
COMMENT = open_obj({"n": T_INT1, "seq": T_INT1, "by": one_of({"type": "string", "const": "human"}, BY_AGENT),
                    "at": ref("time"), "text": {"type": "string", "minLength": 1, "maxLength": 10000},
                    "outcome": one_of(ref("outcomeKey"), NULL)}, ["n", "seq", "by", "at", "text", "outcome"])
CLOSED = open_obj({"how": {"type": "string", "enum": ["done", "declined", "withdrawn"]}, "seq": T_INT1,
                   "at": ref("time"), "text": {"type": "string", "maxLength": 10000}}, ["how", "seq", "at", "text"])
SEND = one_of(
    NULL,
    open_obj({"state": {"type": "string", "const": "due"}, "since": ref("time"), "seq": T_INT1}, ["state", "since"]),
    open_obj({"state": {"type": "string", "const": "sent"}, "how": {"type": "string", "enum": ["tell", "notice"]},
              "at": ref("time"), "session": ref("uuid"), "agent": one_of(T_STR, NULL), "liveOnly": {"type": "boolean"},
              "project": one_of(T_STR, NULL), "answer": T_STR},
             ["state", "how", "at", "session", "agent", "liveOnly", "project", "answer"]),
    open_obj({"state": {"type": "string", "const": "none"}, "at": ref("time"),
              "why": {"type": "string", "enum": WHY_NONE}}, ["state", "at", "why"]))
SHOWN = one_of(NULL, open_obj({"at": ref("time"), "session": ref("uuid")}, ["at", "session"]))
OUTCOME_PROPS = {"key": ref("outcomeKey"), "seq": T_INT1,
                 "kind": {"type": "string", "enum": ["done", "declined", "comment"]}, "at": ref("time"),
                 "revision": T_INT1, "text": {"type": "string", "maxLength": 10000}, "wake": {"type": "boolean"},
                 "shown": SHOWN, "send": ref("send"), "endedLine": one_of(ref("time"), NULL),
                 "retold": one_of(ref("time"), NULL), "form": T_INT1}
OUTCOME_REQ = ["key", "seq", "kind", "at", "revision", "text", "wake", "shown", "send", "endedLine"]
# `retold` only once set, `form` (version 6) only from a door that writes it: a store of an earlier sminos lacks both
OUTCOME = open_obj(OUTCOME_PROPS, OUTCOME_REQ)
READER_OUTCOME = open_obj(OUTCOME_PROPS, OUTCOME_REQ + ["retold", "form"])   # a reader gives both always
TASK_PROPS = {
    "id": ref("taskId"), "revision": T_INT1, "state": {"type": "string", "enum": STATES},
    "class": {"type": "string", "enum": CLASSES},
    "title": {"type": "string", "minLength": 1, "maxLength": 200}, "body": {"type": "string", "maxLength": 20000},
    "due": one_of(T_DATE, NULL), "tags": arr(T_TAG, maxItems=8), "project": one_of(T_STR, NULL),
    "askers": arr(ref("asker"), minItems=1), "born": T_INT1, "createdAt": ref("time"), "agentSeq": T_INT1,
    "seenSeq": T_INT0, "comments": arr(ref("comment")), "closed": one_of(ref("closed"), NULL), "acts": T_INT0,
    "outcomes": arr(ref("outcome"))}
TASK_REQ = list(TASK_PROPS)
# Version 6: when the task last changed, and the human's reopens; optional in the store, which a sminos before
# version 6 writes without them, and always given by a reader.
TASK_PROPS.update({"updatedAt": ref("time"), "reopens": arr(ref("reopen"))})
TASK = open_obj(TASK_PROPS, TASK_REQ)
REOPEN = open_obj({"seq": T_INT1, "at": ref("time"), "text": {"type": "string", "maxLength": 10000},
                   "was": ref("closed")}, ["seq", "at", "text", "was"])
TARGET = obj({"session": ref("uuid"), "thread": one_of(ref("uuid"), NULL), "project": one_of(T_STR, NULL),
              "project_name": one_of(T_STR, NULL),
              "state": {"type": "string", "enum": ["running", "stopped", "ended", "gone", "unknown"]},
              "runner": {"type": "string", "enum": ["terminal", "maws"]},
              "wake": one_of({"type": "string", "enum": ["woken", "held"]}, NULL), "why": T_STR,
              "via": {"type": "string", "enum": ["self", "cleared"]}},
             ["session", "thread", "project", "project_name", "state", "runner", "wake", "why", "via"])
READER_TASK = open_obj({**TASK_PROPS, "outcomes": arr(ref("readerOutcome")), "project_name": one_of(T_STR, NULL),
                        "target": ref("target"), "updated": {"type": "boolean"}},
                       TASK_REQ + ["updatedAt", "reopens", "project_name", "target", "updated"])

V1 = {"type": "integer", "const": 1}
HEAD = {"v": V1, "key": ref("uuid")}


def verdict(acts, verdict_word, fields, required):
    act = {"type": "string", "const": acts[0]} if len(acts) == 1 else {"type": "string", "enum": acts}
    return obj({**HEAD, "act": act, "verdict": {"type": "string", "const": verdict_word}, **fields},
               ["v", "key", "act", "verdict"] + required)


TRS = {"task": ref("taskId"), "revision": T_INT1, "state": {"type": "string", "enum": STATES}}
CLOSED_STATES = [x for x in STATES if x != "open"]
# A reopen applied, or found open, leaves the task open; one found stale names a task still closed (at another revision).
REOPENED_TRS = {**TRS, "state": {"type": "string", "const": "open"}}
VERDICT = one_of(
    verdict(["done", "decline", "comment"], "applied",
            {**TRS, "outcome": ref("outcomeKey"), "told": {"type": "string", "enum": TOLD}},
            ["task", "revision", "state", "outcome", "told"]),
    verdict(["seen"], "applied", TRS, ["task", "revision", "state"]),
    verdict(["shown"], "applied", {**TRS, "keys": arr(ref("outcomeKey"))}, ["task", "revision", "state", "keys"]),
    verdict(["tell"], "applied", {**TRS, "told": {"type": "string", "const": "now"}, "keys": arr(ref("outcomeKey"))},
            ["task", "revision", "state", "told", "keys"]),
    verdict(["reopen"], "applied", REOPENED_TRS, ["task", "revision", "state"]),
    verdict(["reopen"], "open", REOPENED_TRS, ["task", "revision", "state"]),
    verdict(["done", "decline"], "stale", TRS, ["task", "revision", "state"]),
    verdict(["reopen"], "stale", {**TRS, "state": {"type": "string", "enum": CLOSED_STATES}},
            ["task", "revision", "state"]),
    verdict(["done", "decline", "comment"], "closed", TRS, ["task", "revision", "state"]),
    verdict(ACTS, "unknown", {"task": ref("taskId")}, ["task"]),
    verdict(ACTS, "refused", {"reason": {"type": "string", "enum": ["key-reused"]}}, ["reason"]),
    verdict(["tell"], "refused", {"reason": {"type": "string", "enum": ["not-target", "not-running", "not-addressable"]}}, ["reason"]),
    verdict(["reopen"], "refused", {"reason": {"type": "string", "enum": ["too-many-open"]}}, ["reason"]))
APPLIED = open_obj({"task": ref("taskId"), "at": ref("time"), "digest": T_SHA, "verdict": ref("verdict")},
                   ["task", "at", "digest", "verdict"])
SUCCESSOR = open_obj({"session": ref("uuid"), "thread": one_of(ref("uuid"), NULL), "at": ref("time")},
                     ["session", "thread", "at"])
WAKE_CHOICE = one_of({"type": "boolean"}, NULL)
TEXT = {"type": "string", "maxLength": 10000}
SAID = {"type": "string", "minLength": 1, "maxLength": 10000}


def line(act, fields):
    return obj({**HEAD, "act": {"type": "string", "const": act}, "task": ref("taskId"), **fields},
               ["v", "key", "act", "task"] + list(fields))


LINE = one_of(
    line("done", {"revision": T_INT1, "text": TEXT, "wake": WAKE_CHOICE}),
    line("decline", {"revision": T_INT1, "text": SAID, "wake": WAKE_CHOICE}),
    line("comment", {"text": SAID, "wake": WAKE_CHOICE}),
    line("seen", {"seq": T_INT0}),
    line("shown", {"session": ref("uuid"), "keys": arr(ref("outcomeKey"), minItems=1, maxItems=1000)}),
    line("tell", {"session": ref("uuid"), "keys": arr(ref("outcomeKey"), minItems=1, maxItems=1000)}),
    line("reopen", {"revision": T_INT1, "text": TEXT}))
WAITING_ROW = obj({"key": ref("outcomeKey"), "task": ref("taskId"), "state": {"type": "string", "enum": STATES},
                   "kind": {"type": "string", "enum": ["done", "declined", "comment"]}, "seq": T_INT1,
                   "at": ref("time"), "wake": {"type": "boolean"}, "shown": SHOWN, "send": ref("send"),
                   "retold": one_of(ref("time"), NULL), "form": T_INT1, "target": ref("target")},
                  ["key", "task", "state", "kind", "seq", "at", "wake", "shown", "send", "retold", "form", "target"])

DEFS = {"time": T_TIME, "uuid": T_UUID, "taskId": T_TASK, "outcomeKey": T_OKEY, "agent": AGENT, "asker": ASKER,
        "comment": COMMENT, "closed": CLOSED, "send": SEND, "outcome": OUTCOME, "task": TASK, "verdict": VERDICT,
        "target": TARGET, "readerTask": READER_TASK,
        "readerOutcome": READER_OUTCOME, "reopen": REOPEN}


def schema(title, body, names):
    defs = {}
    todo = list(names) + refs(body)
    while todo:     # the defs a schema reaches, and only those
        n = todo.pop()
        if n in defs:
            continue
        defs[n] = DEFS[n]
        todo += [r for r in refs(DEFS[n]) if r not in defs]
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": title, **body,
            "$defs": dict(sorted(defs.items()))}


def refs(node):
    if isinstance(node, dict):
        out = [node["$ref"][len("#/$defs/"):]] if "$ref" in node else []
        return out + [r for v in node.values() for r in refs(v)]
    if isinstance(node, list):
        return [r for v in node for r in refs(v)]
    return []


STATE_SCHEMA = schema("The Task Board's store, $SMINOS_HOME/tasks/state.json (X1; §1)", open_obj(
    {"v": V1, "version": V1, "seq": T_INT0, "nextId": T_INT1,
     "tasks": {"type": "object", "additionalProperties": ref("task")},
     "applied": {"type": "object", "additionalProperties": APPLIED},
     "successors": {"type": "object", "additionalProperties": SUCCESSOR}},
    ["v", "version", "seq", "nextId", "tasks", "applied", "successors"]), ["task", "verdict"])
LINE_SCHEMA = schema("One line of the door, sminos task act (X2; §3)", LINE, ["uuid"])
VERDICT_SCHEMA = schema("One verdict the door prints (X2; §3)", ref("verdict"), ["verdict"])
LIST_SCHEMA = schema("sminos task list --json (X3; §3)",
                     obj({"v": V1, "set": T_SET, "seq": T_INT0, "tasks": arr(ref("readerTask"))},
                         ["v", "set", "seq", "tasks"]),
                     ["readerTask"])
SHOW_SCHEMA = schema("sminos task show --json (X3; §3)",
                     obj({"v": V1, "set": T_SET, "seq": T_INT0, "task": ref("readerTask")},
                         ["v", "set", "seq", "task"]), ["readerTask"])
WAITING_SCHEMA = schema("sminos task waiting --json (X3; §3)",
                        obj({"v": V1, "set": T_SET, "seq": T_INT0, "waiting": arr(WAITING_ROW)},
                            ["v", "set", "seq", "waiting"]),
                        ["target", "send", "outcomeKey", "taskId", "time"])


# ------------------------------------------------------------------ the stand-ins

def sid(n):
    return "5eed0000-0000-4000-8000-0000000000%s" % n


def tid(n):
    return "7d000000-0000-4000-8000-0000000000%s" % n


def key(n):
    return "5eed0000-0000-4000-8000-00000000c%03d" % n


S1, S2, S3, S9 = sid("a1"), sid("a2"), sid("a3"), sid("a9")      # the asker, a successor, a third, another
T1, T2 = tid("b1"), tid("b2")                                      # the asker's thread, the successor's
PROJECT = "1c0de000-0000-5000-8000-0000000000aa"
PROJECT_NAME = "web-console"                                       # the name this machine knows PROJECT by
UNKNOWN_PROJECT = "1c0de000-0000-5000-8000-0000000000bb"           # a project this machine does not know
AGENT_ID = "a1b2c3d4e5f60718"
TIMES = ["2026-11-27T16:%02d:00.000Z" % m for m in range(0, 60, 5)]   # TIMES[i], one a step


def at(i):
    return TIMES[i]


BODY1 = "Open the console and sign in. Done when the dashboard loads."
TITLE1 = "Log in to the console"
TITLE2 = "Rotate the signing key"


def asker(session=S1, thread=None, alias=None, agent=None):
    return {"thread": thread, "session": session, "alias": alias, "agent": agent}


def task(id_, cls, title, born, created, body="", due=None, tags=(), project=None, askers=None, **f):
    t = {"id": id_, "revision": 1, "state": "open", "class": cls, "title": title, "body": body, "due": due,
         "tags": list(tags), "project": project, "askers": askers or [asker()], "born": born, "createdAt": created,
         "agentSeq": born, "seenSeq": born, "comments": [], "closed": None, "acts": 0, "outcomes": []}
    t.update(f)
    return t


def outcome(key_, seq, kind, at_, revision, text, wake, shown=None, send=None, ended_line=None, form=None):
    """An outcome as its door wrote it: `form` 2 from a door of version 6 on, none (None) from one before."""
    o = {"key": key_, "seq": seq, "kind": kind, "at": at_, "revision": revision, "text": text, "wake": wake,
         "shown": shown, "send": send, "endedLine": ended_line}
    if form is not None:
        o["form"] = form
    return o


def wrote(t, at_):
    """A task as a step of version 6 that changed it leaves it: its `updatedAt` the step's time (W1). A fixture's
    `before` keeps the stores the steps before it wrote as a sminos of version 5 wrote them, with no `updatedAt` and
    no `form`, so each `after` differs from them only by what its own step wrote."""
    return dict(copy.deepcopy(t), updatedAt=at_)


def formed(t):
    """The task with its last outcome marked as a door of version 6 marks the one it makes (`form` 2)."""
    t = copy.deepcopy(t)
    t["outcomes"][-1]["form"] = 2
    return t


def store(seq, next_id, tasks, applied=None, successors=None, **f):
    s = {"v": 1, "version": 1, "seq": seq, "nextId": next_id, "tasks": {t["id"]: t for t in tasks},
         "applied": applied or {}, "successors": successors or {}}
    s.update(f)
    return s


def applied(line_, task_id, at_, verdict_):
    return {line_["key"]: {"task": task_id, "at": at_, "digest": digest(line_), "verdict": verdict_}}


def thread_record(thread, current, sessions, ended=None):
    """A thread its human opened, as sminos_threads keeps it under $SMINOS_HOME/threads/ (the fields the store's
    reader asks of it: its current session, and whether it has ended)."""
    r = {"thread": thread, "opened": "human", "current": current, "sessions": list(sessions), "alias": "alpha",
         "launch": {"cwd": "{HOME}/work"}, "channels": [], "created": "2026-11-27T15:00:00Z",
         "updated": "2026-11-27T15:00:00Z"}
    if ended:
        r["ended"] = ended
    return r


def case(name, covers, now, argv, before, after, stdout, exit_=0, session=None, stdin=None, stderr="",
         threads=None, records=None, world=None):
    """One step: `before` and `after` are a $SMINOS_HOME each (`tasks/state.json`, and the thread records and
    session records the step reads, which no step changes); None for no store. `world`: what the replay stands in
    for sminos beyond the home (README, "Reading the fixtures"), None for nothing."""
    CASES.append(name)
    base = "fixtures/%s/" % name
    put(base + "case.json", dump({"name": name, "covers": covers, "now": now, "session": session, "argv": argv,
                                  "stdin": stdin, "world": world, "exit": exit_, "stdout": stdout,
                                  "stderr": stderr}))
    for side, st in (("before", before), ("after", after)):
        if st is not None:
            put(base + side + "/tasks/state.json", dump(st))
        for t in threads or ():
            put(base + side + "/threads/%s.json" % t["thread"], dump(t))
        for sid_, rec in sorted((records or {}).items()):
            put(base + side + "/session-records/%s.json" % sid_, dump(rec))


def act(line_):
    return ["task", "act"], jline(line_) + "\n"


# ------------------------------------------------------------------ the chain of the first fixtures

T1_NEW = task("t1", "blocking", TITLE1, 1, at(0), body=BODY1)
A1 = store(1, 2, [T1_NEW])
T2_NEW = task("t2", "needed", TITLE2, 2, at(1), due="2027-01-05", tags=["keys"])
A2 = store(2, 3, [T1_NEW, T2_NEW])
T1_REV = dict(T1_NEW, title="Log in to the cloud console", revision=2, agentSeq=3)
REV = store(3, 3, [T1_REV, T2_NEW])

case("assign-makes-the-store", "an assign that makes the store: t1, revision 1, open, born at seq 1, its updatedAt "
     "its createdAt", at(0),
     ["task", "assign", "--class", "blocking", "--title", TITLE1, "--body-file", "-"], None,
     store(1, 2, [wrote(T1_NEW, at(0))]),
     't1 blocking "Log in to the console"\n', session=S1, stdin=BODY1 + "\n")
case("assign-a-second", "a second assign: the next id, a due date and a tag", at(1),
     ["task", "assign", "--class", "needed", "--title", TITLE2, "--due", "2027-01-05", "--tag", "keys"], A1,
     store(2, 3, [T1_NEW, wrote(T2_NEW, at(1))]),
     't2 needed "Rotate the signing key"\n', session=S1)
case("revise", "the asker revises: the fields given, revision + 1, agentSeq, updatedAt", at(2),
     ["task", "revise", "t1", "--title", "Log in to the cloud console"], A2,
     store(3, 3, [wrote(T1_REV, at(2)), T2_NEW]), "t1 revision 2\n", session=S1)

DONE_LINE = {"v": 1, "key": key(1), "act": "done", "task": "t1", "revision": 2, "text": "logged in with account B",
             "wake": None}
DONE_VERDICT = {"v": 1, "key": key(1), "act": "done", "verdict": "applied", "task": "t1", "revision": 2,
                "state": "done", "outcome": "t1.1", "told": "next-start"}
T1_DONE = dict(T1_REV, state="done", acts=1,
               closed={"how": "done", "seq": 4, "at": at(3), "text": "logged in with account B"},
               outcomes=[outcome("t1.1", 4, "done", at(3), 2, "logged in with account B", True)])
DONE = store(4, 3, [T1_DONE, T2_NEW], applied=applied(DONE_LINE, "t1", at(3), DONE_VERDICT))
T1_DONE6 = wrote(formed(T1_DONE), at(3))
DONE6 = store(4, 3, [T1_DONE6, T2_NEW], applied=DONE["applied"])     # the same step's store, as version 6 writes it
argv, stdin = act(DONE_LINE)
case("done-current", "a done at the current revision: applied, its outcome waiting, its wake the blocking default, "
     "its form 2; its asker's session has no thread and no process holds it, so nothing is sent (told next-start, "
     "send null)", at(3), argv, REV, DONE6, jline(DONE_VERDICT) + "\n",
     stdin=stdin)

STALE_LINE = dict(DONE_LINE, key=key(2), revision=1)
STALE_VERDICT = {"v": 1, "key": key(2), "act": "done", "verdict": "stale", "task": "t1", "revision": 2,
                 "state": "open"}
argv, stdin = act(STALE_LINE)
case("done-stale", "a done at an old revision: stale, with the current revision; the task is untouched and the "
     "verdict kept by its key", at(3), argv, REV,
     store(4, 3, [T1_REV, T2_NEW], applied=applied(STALE_LINE, "t1", at(3), STALE_VERDICT)),
     jline(STALE_VERDICT) + "\n", stdin=stdin)

DECLINE_LINE = {"v": 1, "key": key(3), "act": "decline", "task": "t2", "revision": 1,
                "text": "the key is not mine to rotate", "wake": None}
DECLINE_VERDICT = {"v": 1, "key": key(3), "act": "decline", "verdict": "applied", "task": "t2", "revision": 1,
                   "state": "declined", "outcome": "t2.1", "told": "next-start"}
T2_DECLINED = dict(T2_NEW, state="declined", acts=1,
                   closed={"how": "declined", "seq": 4, "at": at(3), "text": "the key is not mine to rotate"},
                   outcomes=[outcome("t2.1", 4, "declined", at(3), 1, "the key is not mine to rotate", False)])
argv, stdin = act(DECLINE_LINE)
DECLINED6 = store(4, 3, [T1_REV, wrote(formed(T2_DECLINED), at(3))],
                  applied=applied(DECLINE_LINE, "t2", at(3), DECLINE_VERDICT))
case("decline", "a decline: its reason kept, its wake false for a task that is not blocking", at(3), argv, REV,
     DECLINED6,
     jline(DECLINE_VERDICT) + "\n", stdin=stdin)

COMMENT_LINE = {"v": 1, "key": key(4), "act": "comment", "task": "t1", "text": "which account?", "wake": None}
COMMENT_VERDICT = {"v": 1, "key": key(4), "act": "comment", "verdict": "applied", "task": "t1", "revision": 2,
                   "state": "open", "outcome": "t1.1", "told": "next-start"}
T1_COMMENTED = dict(T1_REV, acts=1,
                    comments=[{"n": 1, "seq": 4, "by": "human", "at": at(3), "text": "which account?",
                               "outcome": "t1.1"}],
                    outcomes=[outcome("t1.1", 4, "comment", at(3), 2, "which account?", True)])
argv, stdin = act(COMMENT_LINE)
case("comment-by-the-human", "the human's comment: a comment naming its outcome and the outcome, sharing one seq; "
     "the task stays open", at(3), argv, REV,
     store(4, 3, [wrote(formed(T1_COMMENTED), at(3)), T2_NEW],
           applied=applied(COMMENT_LINE, "t1", at(3), COMMENT_VERDICT)),
     jline(COMMENT_VERDICT) + "\n", stdin=stdin)

argv, stdin = act(DONE_LINE)
case("same-line-twice", "the same line again under its key: the first verdict, told included, and nothing changes",
     at(5), argv, DONE, DONE, jline(DONE_VERDICT) + "\n", stdin=stdin)

argv, stdin = act(dict(DECLINE_LINE, key=key(1)))
case("key-reused", "another line under a key already used: refused, key-reused, and nothing changes", at(5), argv,
     DONE, DONE, jline({"v": 1, "key": key(1), "act": "decline", "verdict": "refused", "reason": "key-reused"}) + "\n",
     stdin=stdin)

SEEN_LINE = {"v": 1, "key": key(5), "act": "seen", "task": "t1", "seq": 2}
SEEN_VERDICT = {"v": 1, "key": key(5), "act": "seen", "verdict": "applied", "task": "t1", "revision": 2,
                "state": "open"}
argv, stdin = act(SEEN_LINE)
case("seen-older", "a seen naming a snapshot older than a later revise: seenSeq rises to it, and the task stays "
     "Updated (agentSeq 3 above seenSeq 2)", at(3), argv, REV,
     store(4, 3, [dict(T1_REV, seenSeq=2), T2_NEW], applied=applied(SEEN_LINE, "t1", at(3), SEEN_VERDICT)),
     jline(SEEN_VERDICT) + "\n", stdin=stdin)

# The door's shown across a real change of target, every step of the store reachable: t1 asked from the thread T1
# (its current session S1); the human's comment t1.1 while S1 was the target, shown to S1 at its start; a witnessed
# /clear of S1 into S2, whose pair is bound to S2's thread T2 in the same step; then a comment t1.2 and a done t1.3,
# each kept by its key. A shown for S2 takes t1.2 and t1.3 and passes over t1.1, S1's.
D_T1, D_T2 = thread_record(T1, S1, [S1]), thread_record(T2, S2, [S2])
D_LINES = [{"v": 1, "key": key(20), "act": "comment", "task": "t1", "text": "which account?", "wake": None},
           {"v": 1, "key": key(21), "act": "comment", "task": "t1", "text": "the one with the hardware key",
            "wake": None},
           {"v": 1, "key": key(22), "act": "done", "task": "t1", "revision": 1, "text": "", "wake": None}]
D_VERDICTS = [{"v": 1, "key": key(20), "act": "comment", "verdict": "applied", "task": "t1", "revision": 1,
               "state": "open", "outcome": "t1.1", "told": "next-start"},
              {"v": 1, "key": key(21), "act": "comment", "verdict": "applied", "task": "t1", "revision": 1,
               "state": "open", "outcome": "t1.2", "told": "next-start"},
              {"v": 1, "key": key(22), "act": "done", "verdict": "applied", "task": "t1", "revision": 1,
               "state": "done", "outcome": "t1.3", "told": "next-start"}]
D_AT = [at(1), at(4), at(4)]
D_APPLIED = {}
for line_, v, when in zip(D_LINES, D_VERDICTS, D_AT):
    D_APPLIED.update(applied(line_, "t1", when, v))
D_TASK = task("t1", "blocking", TITLE1, 1, at(0), body=BODY1, askers=[asker(thread=T1)], acts=3, comments=[
    {"n": 1, "seq": 2, "by": "human", "at": at(1), "text": "which account?", "outcome": "t1.1"},
    {"n": 2, "seq": 5, "by": "human", "at": at(4), "text": "the one with the hardware key", "outcome": "t1.2"}],
    state="done", closed={"how": "done", "seq": 6, "at": at(4), "text": ""},
    outcomes=[outcome("t1.1", 2, "comment", at(1), 1, "which account?", True, shown={"at": at(2), "session": S1}),
              outcome("t1.2", 5, "comment", at(4), 1, "the one with the hardware key", True),
              outcome("t1.3", 6, "done", at(4), 1, "", True)])
D_PAIR = {S1: {"session": S2, "thread": T2, "at": at(3)}}
D_BEFORE = store(6, 2, [D_TASK], applied=D_APPLIED, successors=D_PAIR)
SHOWN_LINE = {"v": 1, "key": key(6), "act": "shown", "task": "t1", "session": S2, "keys": ["t1.1", "t1.2", "t1.3"]}
SHOWN_VERDICT = {"v": 1, "key": key(6), "act": "shown", "verdict": "applied", "task": "t1", "revision": 1,
                 "state": "done", "keys": ["t1.2", "t1.3"]}
D_TASK_SHOWN = copy.deepcopy(D_TASK)
for o in D_TASK_SHOWN["outcomes"][1:]:
    o["shown"] = {"at": at(5), "session": S2}
argv, stdin = act(SHOWN_LINE)
case("shown-by-a-deliverer", "the door's shown after a /clear moved the task's target: the keys whose target is "
     "the session told are marked, and one already shown to the session before the clear, another session's, is "
     "passed over", at(5), argv, D_BEFORE,
     store(7, 2, [D_TASK_SHOWN], applied={**D_APPLIED, **applied(SHOWN_LINE, "t1", at(5), SHOWN_VERDICT)},
           successors=D_PAIR),
     jline(SHOWN_VERDICT) + "\n", stdin=stdin, threads=[D_T1, D_T2])

T2_WITHDRAWN = wrote(dict(T2_NEW, state="withdrawn",
                           closed={"how": "withdrawn", "seq": 4, "at": at(3), "text": "not needed after all"}), at(3))
WITHDRAWN = store(4, 3, [T1_REV, T2_WITHDRAWN])
case("withdraw", "the asker withdraws: state withdrawn, closed with the reason", at(3),
     ["task", "withdraw", "t2", "--reason", "not needed after all"], REV, WITHDRAWN, "t2 withdrawn\n", session=S1)

T1_REOPENED = dict(T1_DONE, state="open", closed=None, revision=3, agentSeq=5, comments=[
    {"n": 1, "seq": 5, "by": {"session": S1, "alias": None, "agent": None}, "at": at(4),
     "text": "the console still asks for a login", "outcome": None}])
case("reopen", "the asker reopens a done task with a comment: open again, closed null, revision + 1; entered "
     "nowhere but its comments (reopens is the human's)", at(4),
     ["task", "reopen", "t1", "--comment", "the console still asks for a login"], DONE,
     store(5, 3, [wrote(T1_REOPENED, at(4)), T2_NEW], applied=DONE["applied"]), "t1 reopened: revision 3\n",
     session=S1)

LATE_LINE = dict(DONE_LINE, key=key(7))
LATE_VERDICT = {"v": 1, "key": key(7), "act": "done", "verdict": "closed", "task": "t1", "revision": 2,
                "state": "done"}
argv, stdin = act(LATE_LINE)
case("act-on-a-closed-task", "a done on a task no longer open: closed, with its state, the verdict kept by its key",
     at(5), argv, DONE, store(5, 3, [T1_DONE, T2_NEW], applied={**DONE["applied"],
                                                               **applied(LATE_LINE, "t1", at(5), LATE_VERDICT)}),
     jline(LATE_VERDICT) + "\n", stdin=stdin)
CLOSED_KEPT = store(5, 3, [T1_DONE, T2_NEW], applied={**DONE["applied"], **applied(LATE_LINE, "t1", at(5),
                                                                                  LATE_VERDICT)})
T1_REOPENED_LATE = dict(T1_DONE, state="open", closed=None, revision=3, agentSeq=6, comments=[
    {"n": 1, "seq": 6, "by": {"session": S1, "alias": None, "agent": None}, "at": at(6),
     "text": "the console still asks for a login", "outcome": None}])
REOPENED_LATE = store(6, 3, [T1_REOPENED_LATE, T2_NEW], applied=CLOSED_KEPT["applied"])
case("refused-then-reopened", "the same line refused closed, again after the asker reopened: the kept verdict, "
     "closed, and nothing applied", at(7), argv, REOPENED_LATE, REOPENED_LATE, jline(LATE_VERDICT) + "\n",
     stdin=stdin)

UNKNOWN_LINE = dict(DONE_LINE, key=key(8), task="t99")
UNKNOWN_VERDICT = {"v": 1, "key": key(8), "act": "done", "verdict": "unknown", "task": "t99"}
argv, stdin = act(UNKNOWN_LINE)
case("unknown-id", "an act on an id the store does not hold: unknown, kept by its key under the id it named",
     at(3), argv, REV, store(4, 3, [T1_REV, T2_NEW], applied=applied(UNKNOWN_LINE, "t99", at(3), UNKNOWN_VERDICT)),
     jline(UNKNOWN_VERDICT) + "\n", stdin=stdin)

FUTURE = store(3, 3, [dict(T1_REV, future=["kept"]), T2_NEW], future={"written by": "a later sminos"})
FUTURE_AFTER = store(4, 3, [dict(T1_REV, future=["kept"], agentSeq=4, updatedAt=at(3), comments=[
    {"n": 1, "seq": 4, "by": {"session": S1, "alias": None, "agent": None}, "at": at(3),
     "text": "checking the key too", "outcome": None}]), T2_NEW], future={"written by": "a later sminos"})
case("unknown-fields-kept", "a field this version does not know, at the top and on a task, kept through a write "
     "(an agent's comment)", at(3), ["task", "comment", "t1", "checking the key too"], FUTURE, FUTURE_AFTER,
     "t1 comment 1\n", session=S1)


# ------------------------------------------------------------------ the target: a thread, a /clear's pair

TH1 = thread_record(T1, S1, [S1])
B_OPEN = task("t1", "blocking", TITLE1, 1, at(0), body=BODY1, askers=[asker(thread=T1)])
UNBOUND = {S1: {"session": S2, "thread": None, "at": at(1)}}
BOUND = {S1: {"session": S2, "thread": T2, "at": at(1)}}
TH2 = thread_record(T2, S2, [S2])
TH2_ON = thread_record(T2, S3, [S2, S3])

case("successor-unbound-then-bound", "a /clear's pair not bound yet; the successor's remind binds it to the "
     "thread whose current session it is, and the task is the successor's: its start line counts it", at(2),
     ["task", "remind", "--session", S2], store(2, 2, [B_OPEN], successors=UNBOUND),
     store(3, 2, [B_OPEN], successors=BOUND), "\nTasks you assigned to the human: 1 open (1 blocking).\n",
     session=S2, threads=[TH1, TH2])
B_REVISED = dict(B_OPEN, revision=2, **{"class": "needed"}, agentSeq=3, updatedAt=at(2))
case("successor-bound", "a bound pair: the successor is the target, and may revise", at(2),
     ["task", "revise", "t1", "--class", "needed"], store(2, 2, [B_OPEN], successors=BOUND),
     store(3, 2, [B_REVISED], successors=BOUND), "t1 revision 2\n", session=S2, threads=[TH1, TH2])
case("successor-handed-off", "the successor's thread went on in a third session: that session is the target and "
     "may revise", at(2), ["task", "revise", "t1", "--class", "needed"], store(2, 2, [B_OPEN], successors=BOUND),
     store(3, 2, [B_REVISED], successors=BOUND), "t1 revision 2\n", session=S3, threads=[TH1, TH2_ON])
case("successor-purged", "a bound successor whose thread's record is gone (purged) is no target: the task falls "
     "back to the asker's thread", at(2), ["task", "remind", "--session", S1],
     store(2, 2, [B_OPEN], successors=BOUND), store(2, 2, [B_OPEN], successors=BOUND),
     "\nTasks you assigned to the human: 1 open (1 blocking).\n", session=S1, threads=[TH1])


# ------------------------------------------------------------------ the start line: remind, then shown --keys

R_T1 = dict(T1_NEW, state="done", acts=1, closed={"how": "done", "seq": 3, "at": at(2), "text": "logged in"},
            outcomes=[outcome("t1.1", 3, "done", at(2), 1, "logged in", True)])
R_LINE = {"v": 1, "key": key(14), "act": "done", "task": "t1", "revision": 1, "text": "logged in", "wake": None}
R_APPLIED = applied(R_LINE, "t1", at(2), dict(DONE_VERDICT, key=key(14), revision=1))
R_BEFORE = store(3, 3, [R_T1, T2_NEW], applied=R_APPLIED)
R_T1_SHOWN = copy.deepcopy(R_T1)
R_T1_SHOWN["outcomes"][0]["shown"] = {"at": at(3), "session": S1}
START = ("t1.1\nTasks you assigned to the human: 1 open (0 blocking).\n"
         "The human acted on tasks you assigned: marked t1 done. Read one: sminos task show t1\n")
case("remind", "the start hook's first call: the keys it is about to name, then the start line; it marks nothing",
     at(3), ["task", "remind", "--session", S1, "--source", "startup"], R_BEFORE, R_BEFORE, START, session=S1)
case("shown-keys", "the start hook's second call: exactly the keys remind named, marked shown to that session",
     at(3), ["task", "shown", "--session", S1, "--keys", "t1.1"], R_BEFORE, store(4, 3, [R_T1_SHOWN, T2_NEW], applied=R_APPLIED),
     "t1.1\n", session=S1)


# ------------------------------------------------------------------ a session MAWS runs, and the door's tell

# S3 is a session the MAWS app runs (its record's origin `maws`: lane B, no thread), whose process is gone at the act;
# a tell names the outcomes MAWS could not be sent once it brought S3 up itself.
MAWS_REC = {S3: {"owners": ["@machine"], "origin": {"kind": "maws"}, "source": "hook", "basis": "hook"}}
M_T1 = task("t1", "blocking", TITLE1, 1, at(0), body=BODY1, project=PROJECT, askers=[asker(session=S3)])
M_T2 = task("t2", "needed", TITLE2, 2, at(0), project=PROJECT, askers=[asker(session=S3)])
M_OPEN = store(2, 3, [M_T1, M_T2])

WF_LINE = {"v": 1, "key": key(40), "act": "done", "task": "t1", "revision": 1, "text": "", "wake": False}
WF_VERDICT = {"v": 1, "key": key(40), "act": "done", "verdict": "applied", "task": "t1", "revision": 1,
              "state": "done", "outcome": "t1.1", "told": "next-start"}
argv, stdin = act(WF_LINE)
case("done-blocking-no-wake", "a done on a blocking task whose line says wake false: the outcome's wake is the "
     "line's, false, not the blocking default; its asker, run by MAWS with its process gone, is MAWS's to bring up "
     "only for a wake, so told is next-start", at(1), argv, M_OPEN,
     store(3, 3, [dict(M_T1, state="done", acts=1, closed={"how": "done", "seq": 3, "at": at(1), "text": ""},
                       outcomes=[outcome("t1.1", 3, "done", at(1), 1, "", False, form=2)], updatedAt=at(1)), M_T2],
           applied=applied(WF_LINE, "t1", at(1), WF_VERDICT)),
     jline(WF_VERDICT) + "\n", stdin=stdin, records=MAWS_REC)

WT_LINE = {"v": 1, "key": key(41), "act": "decline", "task": "t2", "revision": 1, "text": "not this week",
           "wake": True}
WT_VERDICT = {"v": 1, "key": key(41), "act": "decline", "verdict": "applied", "task": "t2", "revision": 1,
              "state": "declined", "outcome": "t2.1", "told": "maws"}
argv, stdin = act(WT_LINE)
case("decline-needed-wake", "a decline of a needed task whose line says wake true: the outcome's wake is the "
     "line's, true, not the default; its asker, run by MAWS with its process gone, is MAWS's to bring up: told maws, "
     "nothing sent", at(1), argv, M_OPEN,
     store(3, 3, [M_T1, dict(M_T2, state="declined", acts=1,
                             closed={"how": "declined", "seq": 3, "at": at(1), "text": "not this week"},
                             outcomes=[outcome("t2.1", 3, "declined", at(1), 1, "not this week", True, form=2)],
                             updatedAt=at(1))],
           applied=applied(WT_LINE, "t2", at(1), WT_VERDICT)),
     jline(WT_VERDICT) + "\n", stdin=stdin, records=MAWS_REC)

# t1 done while S3's process was gone: told maws, nothing sent, waiting.
MD_LINE = {"v": 1, "key": key(42), "act": "done", "task": "t1", "revision": 1, "text": "", "wake": None}
MD_VERDICT = {"v": 1, "key": key(42), "act": "done", "verdict": "applied", "task": "t1", "revision": 1,
              "state": "done", "outcome": "t1.1", "told": "maws"}
M_T1_DONE = dict(M_T1, state="done", acts=1, closed={"how": "done", "seq": 3, "at": at(1), "text": ""},
                 outcomes=[outcome("t1.1", 3, "done", at(1), 1, "", True)])
M_DONE = store(3, 3, [M_T1_DONE, M_T2], applied=applied(MD_LINE, "t1", at(1), MD_VERDICT))
NOTICE_T1 = "[tasks v1] The human marked t1 done, a task you assigned. Read it: sminos task show t1"
RUNNING = {"running": [S3], "members": {S3: {"project": PROJECT, "alias": "alpha"}}}


def tell_line(n, session=S3, keys=("t1.1",), task_="t1"):
    return {"v": 1, "key": key(n), "act": "tell", "task": task_, "session": session, "keys": list(keys)}


def tell_verdict(n, keys, task_="t1", state="done"):
    return {"v": 1, "key": key(n), "act": "tell", "verdict": "applied", "task": task_, "revision": 1,
            "state": state, "told": "now", "keys": list(keys)}


TELL1, TELL1_VERDICT = tell_line(43), tell_verdict(43, ["t1.1"])
SENT_NOTICE = {"state": "sent", "how": "notice", "at": at(2), "session": S3, "agent": None, "liveOnly": False,
               "project": PROJECT, "answer": "sent"}
T1_TOLD = copy.deepcopy(M_T1_DONE)
T1_TOLD["outcomes"][0].update(send=SENT_NOTICE, retold=at(2))
argv, stdin = act(TELL1)
case("tell-sends-now", "a tell from the deliverer that brought up a MAWS-run session whose process was gone at the "
     "act: the outcome, not shown and with nothing sent, is made due again and marked retold in the tell's step, "
     "and the door sends the notice at once, against the target read now (running, a member of a project): one "
     "notice that may wake (the outcome's wake), recorded sent in a step of its own", at(2), argv, M_DONE,
     store(5, 3, [T1_TOLD, M_T2], applied={**M_DONE["applied"], **applied(TELL1, "t1", at(2), TELL1_VERDICT)}),
     jline(TELL1_VERDICT) + "\n", stdin=stdin, records=MAWS_REC,
     world=dict(RUNNING, notices=[{"session": S3, "project": PROJECT, "text": NOTICE_T1, "liveOnly": False,
                                   "answer": "sent"}]))

TELL1_STORE = store(5, 3, [T1_TOLD, M_T2], applied={**M_DONE["applied"], **applied(TELL1, "t1", at(2), TELL1_VERDICT)})
TELL2, TELL2_VERDICT = tell_line(44), tell_verdict(44, [])
argv, stdin = act(TELL2)
case("tell-again", "a second tell, under a new key, naming an outcome a first tell sent: nothing is reopened and "
     "nothing sent, so no tell appends a second notice; the verdict, keys empty, kept by its key", at(3), argv, TELL1_STORE,
     store(6, 3, [T1_TOLD, M_T2], applied={**TELL1_STORE["applied"], **applied(TELL2, "t1", at(3), TELL2_VERDICT)}),
     jline(TELL2_VERDICT) + "\n", stdin=stdin, records=MAWS_REC, world=dict(RUNNING, notices=[]))

# The first tell's sending found S3 gone again: `none`, nothing appended, retold. A later tell may reopen it.
T1_RETOLD = copy.deepcopy(M_T1_DONE)
T1_RETOLD["outcomes"][0].update(send={"state": "none", "at": at(2), "why": "not-addressable"}, retold=at(2))
RETOLD = store(5, 3, [T1_RETOLD, M_T2], applied={**M_DONE["applied"], **applied(TELL1, "t1", at(2), TELL1_VERDICT)})
TELL6, TELL6_VERDICT = tell_line(48), tell_verdict(48, ["t1.1"])
T1_RETOLD_SENT = copy.deepcopy(T1_RETOLD)
T1_RETOLD_SENT["outcomes"][0].update(send=dict(SENT_NOTICE, at=at(3)), retold=at(3))
argv, stdin = act(TELL6)
case("tell-after-none", "a tell naming an outcome a first tell reopened whose sending appended nothing (the session "
     "had gone again: none): reopened again and sent, `retold` the latest tell's time", at(3), argv, RETOLD,
     store(7, 3, [T1_RETOLD_SENT, M_T2], applied={**RETOLD["applied"], **applied(TELL6, "t1", at(3), TELL6_VERDICT)}),
     jline(TELL6_VERDICT) + "\n", stdin=stdin, records=MAWS_REC,
     world=dict(RUNNING, notices=[{"session": S3, "project": PROJECT, "text": NOTICE_T1, "liveOnly": False,
                                   "answer": "sent"}]))

# S3's start hook named t1.1 and marked it shown before MAWS's tell came: a start line starts no turn.
T1_SHOWN = copy.deepcopy(M_T1_DONE)
T1_SHOWN["outcomes"][0]["shown"] = {"at": at(2), "session": S3}
SHOWN_FIRST = store(4, 3, [T1_SHOWN, M_T2], applied=M_DONE["applied"])
TELL9, TELL9_VERDICT = tell_line(52), tell_verdict(52, ["t1.1"])
T1_SHOWN_SENT = copy.deepcopy(T1_SHOWN)
T1_SHOWN_SENT["outcomes"][0].update(send=dict(SENT_NOTICE, at=at(3)), retold=at(3))
argv, stdin = act(TELL9)
case("tell-after-shown", "a tell naming an outcome the session's start hook already marked shown (the start line "
     "is context and starts no turn): its act asked for a wake and nothing was sent, so it is reopened and the "
     "notice sent; `shown` stays as it was, and the session reads the act twice, as D9 allows", at(3), argv,
     SHOWN_FIRST,
     store(6, 3, [T1_SHOWN_SENT, M_T2], applied={**SHOWN_FIRST["applied"],
                                                 **applied(TELL9, "t1", at(3), TELL9_VERDICT)}),
     jline(TELL9_VERDICT) + "\n", stdin=stdin, records=MAWS_REC,
     world=dict(RUNNING, notices=[{"session": S3, "project": PROJECT, "text": NOTICE_T1, "liveOnly": False,
                                   "answer": "sent"}]))

# t2's decline asked no wake: its null `send` is the board's choice (next-start), not one MAWS could not make.
NW_LINE = {"v": 1, "key": key(49), "act": "decline", "task": "t2", "revision": 1, "text": "not this week",
           "wake": None}
NW_VERDICT = {"v": 1, "key": key(49), "act": "decline", "verdict": "applied", "task": "t2", "revision": 1,
              "state": "declined", "outcome": "t2.1", "told": "next-start"}
M_T2_DECLINED = dict(M_T2, state="declined", acts=1,
                     closed={"how": "declined", "seq": 4, "at": at(1), "text": "not this week"},
                     outcomes=[outcome("t2.1", 4, "declined", at(1), 1, "not this week", False)])
NO_WAKE = store(4, 3, [M_T1_DONE, M_T2_DECLINED],
                applied={**M_DONE["applied"], **applied(NW_LINE, "t2", at(1), NW_VERDICT)})
TELL7, TELL7_VERDICT = tell_line(50, keys=["t2.1"], task_="t2"), tell_verdict(50, [], "t2", "declined")
argv, stdin = act(TELL7)
case("tell-passes-over-no-wake", "a tell naming an outcome whose act asked no wake (a needed task's decline): its "
     "null send is the board's own choice, told at the next start, so it is passed over and nothing is sent", at(2),
     argv, NO_WAKE,
     store(5, 3, [M_T1_DONE, M_T2_DECLINED], applied={**NO_WAKE["applied"],
                                                      **applied(TELL7, "t2", at(2), TELL7_VERDICT)}),
     jline(TELL7_VERDICT) + "\n", stdin=stdin, records=MAWS_REC, world=dict(RUNNING, notices=[]))

# A launch's start hook marked both acts shown, and MAWS was cut off before its tell: t1.1 (a wake, nothing sent) is
# still owed a telling and stays in `waiting --json`; t2.1 (no wake) is not, and drops out as any shown outcome does.
CUT_OFF = store(5, 3, [copy.deepcopy(T1_SHOWN), dict(copy.deepcopy(M_T2_DECLINED))], applied=NO_WAKE["applied"])
CUT_OFF["tasks"]["t2"]["outcomes"][0]["shown"] = {"at": at(2), "session": S3}
OWED_ROW = {"key": "t1.1", "task": "t1", "state": "done", "kind": "done", "seq": 3, "at": at(1), "wake": True,
            "shown": {"at": at(2), "session": S3}, "send": None, "retold": None, "form": 1,
            "target": {"session": S3, "thread": None, "project": None, "state": "gone", "runner": "maws",
                       "wake": None, "why": "", "via": "self", "project_name": None}}
case("waiting-owed-after-shown", "waiting --json after a launch's start hook marked two acts shown and its deliverer "
     "was cut off before its tell: the one whose act asked for a wake and was sent nothing is still owed a telling and "
     "listed, its row's shown set; the no-wake one is not", at(3), ["task", "waiting", "--json"], CUT_OFF, CUT_OFF,
     jline({"v": 1, "set": 6, "seq": 5, "waiting": [OWED_ROW]}) + "\n", records=MAWS_REC)

TELL8 = tell_line(51)
TELL8_VERDICT = {"v": 1, "key": key(51), "act": "tell", "verdict": "refused", "reason": "not-addressable"}
argv, stdin = act(TELL8)
case("tell-not-addressable", "a tell for the target while it runs but is a member of no project yet: refused, "
     "not-addressable, kept by its key; no outcome changes, so the waker asks again under a new key once it has "
     "joined", at(2), argv, M_DONE,
     store(4, 3, [M_T1_DONE, M_T2], applied={**M_DONE["applied"], **applied(TELL8, "t1", at(2), TELL8_VERDICT)}),
     jline(TELL8_VERDICT) + "\n", stdin=stdin, records=MAWS_REC,
     world={"running": [S3], "members": {}, "notices": []})

TELL3 = tell_line(45, session=S9)
TELL3_VERDICT = {"v": 1, "key": key(45), "act": "tell", "verdict": "refused", "reason": "not-target"}
argv, stdin = act(TELL3)
case("tell-not-the-target", "a tell naming a session that is not the task's target: refused, not-target, kept by its "
     "key; no outcome changes", at(2), argv, M_DONE,
     store(4, 3, [M_T1_DONE, M_T2], applied={**M_DONE["applied"], **applied(TELL3, "t1", at(2), TELL3_VERDICT)}),
     jline(TELL3_VERDICT) + "\n", stdin=stdin, records=MAWS_REC)

TELL4 = tell_line(46)
TELL4_VERDICT = {"v": 1, "key": key(46), "act": "tell", "verdict": "refused", "reason": "not-running"}
NOT_RUNNING = store(4, 3, [M_T1_DONE, M_T2],
                    applied={**M_DONE["applied"], **applied(TELL4, "t1", at(2), TELL4_VERDICT)})
argv, stdin = act(TELL4)
case("tell-not-running", "a tell for the target while no process holds it: refused, not-running, kept by its key "
     "like every first verdict; no outcome changes, so the waker asks again under a new key", at(2), argv, M_DONE,
     NOT_RUNNING, jline(TELL4_VERDICT) + "\n", stdin=stdin, records=MAWS_REC)

TELL5, TELL5_VERDICT = tell_line(47), tell_verdict(47, ["t1.1"])
T1_TOLD_LATER = copy.deepcopy(M_T1_DONE)
T1_TOLD_LATER["outcomes"][0].update(send=dict(SENT_NOTICE, at=at(3)), retold=at(3))
argv, stdin = act(TELL5)
case("tell-new-key-after-not-running", "after a tell refused not-running, the waker asks again under a new key once "
     "the session runs: the refusal changed no outcome, so this one reopens it and the notice is sent", at(3), argv,
     NOT_RUNNING,
     store(6, 3, [T1_TOLD_LATER, M_T2], applied={**NOT_RUNNING["applied"],
                                                 **applied(TELL5, "t1", at(3), TELL5_VERDICT)}),
     jline(TELL5_VERDICT) + "\n", stdin=stdin, records=MAWS_REC,
     world=dict(RUNNING, notices=[{"session": S3, "project": PROJECT, "text": NOTICE_T1, "liveOnly": False,
                                   "answer": "sent"}]))


# ------------------------------------------------------------------ the human's reopen (version 6; B6's §23)

REASON = "the console still asks for a login"


def reopen_line(n, task_, revision, text=""):
    return {"v": 1, "key": key(n), "act": "reopen", "task": task_, "revision": revision, "text": text}


def reopen_verdict(n, verdict_, task_=None, revision=None, state=None, reason=None):
    v = {"v": 1, "key": key(n), "act": "reopen", "verdict": verdict_}
    if task_ is not None:
        v["task"] = task_
    if revision is not None:
        v.update(revision=revision, state=state)
    if reason is not None:
        v["reason"] = reason
    return v


def reopened(t, seq, at_, text=""):
    """A closed task the human reopened in the step `seq`: open at the next revision, `closed` as it stood kept in
    the reopen's record, the step's time its last change; nothing else of it touched (no outcome, agentSeq,
    seenSeq)."""
    t = copy.deepcopy(t)
    t["reopens"] = t.get("reopens", []) + [{"seq": seq, "at": at_, "text": text, "was": t["closed"]}]
    t.update(state="open", closed=None, revision=t["revision"] + 1, updatedAt=at_)
    return t


RO_DONE, RO_DONE_V = reopen_line(60, "t1", 2, REASON), reopen_verdict(60, "applied", "t1", 3, "open")
REOPENED = store(5, 3, [reopened(T1_DONE6, 5, at(5), REASON), T2_NEW],
                 applied={**DONE6["applied"], **applied(RO_DONE, "t1", at(5), RO_DONE_V)})
argv, stdin = act(RO_DONE)
case("reopen-a-done", "the human's reopen of a done task, with a reason: open at the next revision, the closing "
     "it undid kept in its reopens with the reason, its updatedAt the step's; no outcome is made and its outcome, "
     "agentSeq and seenSeq are as they were, so nothing is sent and the Updated badge is as it was (here still "
     "Updated: agentSeq 3 above seenSeq 1)", at(5), argv, DONE6, REOPENED,
     jline(RO_DONE_V) + "\n", stdin=stdin)

RO_DECLINED, RO_DECLINED_V = reopen_line(61, "t2", 1), reopen_verdict(61, "applied", "t2", 2, "open")
argv, stdin = act(RO_DECLINED)
case("reopen-a-declined", "the human's reopen of a declined task with no reason: the reason empty", at(5), argv,
     DECLINED6, store(5, 3, [T1_REV, reopened(DECLINED6["tasks"]["t2"], 5, at(5))],
                      applied={**DECLINED6["applied"], **applied(RO_DECLINED, "t2", at(5), RO_DECLINED_V)}),
     jline(RO_DECLINED_V) + "\n", stdin=stdin)

RO_WITHDRAWN, RO_WITHDRAWN_V = reopen_line(62, "t2", 1, "it is needed after all"), \
    reopen_verdict(62, "applied", "t2", 2, "open")
argv, stdin = act(RO_WITHDRAWN)
case("reopen-a-withdrawn", "the human's reopen of a task its asker withdrew: the withdrawal's reason, recorded "
     "nowhere else, kept in the reopen's `was`", at(5), argv, WITHDRAWN,
     store(5, 3, [T1_REV, reopened(T2_WITHDRAWN, 5, at(5), "it is needed after all")],
           applied=applied(RO_WITHDRAWN, "t2", at(5), RO_WITHDRAWN_V)),
     jline(RO_WITHDRAWN_V) + "\n", stdin=stdin)

argv, stdin = act(RO_DONE)
case("reopen-same-line-twice", "the same reopen again under its key: the first verdict, and nothing changes", at(6),
     argv, REOPENED, REOPENED, jline(RO_DONE_V) + "\n", stdin=stdin)

RO_OPEN, RO_OPEN_V = reopen_line(63, "t1", 3), reopen_verdict(63, "open", "t1", 3, "open")
argv, stdin = act(RO_OPEN)
case("reopen-open", "a reopen of a task that is open: open, with its revision and state; the verdict kept by its "
     "key and nothing else changed", at(6), argv, REOPENED,
     store(6, 3, list(REOPENED["tasks"].values()), applied={**REOPENED["applied"],
                                                            **applied(RO_OPEN, "t1", at(6), RO_OPEN_V)}),
     jline(RO_OPEN_V) + "\n", stdin=stdin)

RO_STALE, RO_STALE_V = reopen_line(64, "t1", 1), reopen_verdict(64, "stale", "t1", 2, "done")
argv, stdin = act(RO_STALE)
case("reopen-stale", "a reopen naming a revision the closed task is not at (it was reopened and closed again since "
     "the card was read): stale, with the current revision and state; nothing else changed", at(5), argv, DONE6,
     store(5, 3, [T1_DONE6, T2_NEW], applied={**DONE6["applied"], **applied(RO_STALE, "t1", at(5), RO_STALE_V)}),
     jline(RO_STALE_V) + "\n", stdin=stdin)

RO_UNKNOWN, RO_UNKNOWN_V = reopen_line(65, "t9", 1), reopen_verdict(65, "unknown", "t9")
argv, stdin = act(RO_UNKNOWN)
case("reopen-unknown", "a reopen of an id the store does not hold: unknown, kept under the id it named", at(5), argv,
     DONE6, store(5, 3, [T1_DONE6, T2_NEW], applied={**DONE6["applied"],
                                                     **applied(RO_UNKNOWN, "t9", at(5), RO_UNKNOWN_V)}),
     jline(RO_UNKNOWN_V) + "\n", stdin=stdin)

RO_CLI = reopen_line(66, "t1", 2, REASON)
RO_CLI_V = reopen_verdict(66, "applied", "t1", 3, "open")
case("reopen-from-a-terminal", "sminos task reopen from a terminal that is no session: the door's reopen line made "
     "for the human, its key printed on standard error first", at(5),
     ["task", "reopen", "t1@2", "--reason", REASON, "--key", key(66)], DONE6,
     store(5, 3, [reopened(T1_DONE6, 5, at(5), REASON), T2_NEW],
           applied={**DONE6["applied"], **applied(RO_CLI, "t1", at(5), RO_CLI_V)}),
     jline(RO_CLI_V) + "\n", stderr="key %s\n" % key(66))

# A tell of an outcome a door of version 6 made: its notice is the second form, the human's words in it.
NOTE1 = "logged in with account B"
MD6_LINE = dict(MD_LINE, key=key(53), text=NOTE1)
MD6_VERDICT = dict(MD_VERDICT, key=key(53))
M_T1_DONE6 = dict(M_T1, state="done", acts=1, closed={"how": "done", "seq": 3, "at": at(1), "text": NOTE1},
                  outcomes=[outcome("t1.1", 3, "done", at(1), 1, NOTE1, True, form=2)], updatedAt=at(1))
M_DONE6 = store(3, 3, [M_T1_DONE6, M_T2], applied=applied(MD6_LINE, "t1", at(1), MD6_VERDICT))
TELL10, TELL10_VERDICT = tell_line(54), tell_verdict(54, ["t1.1"])
T1_TOLD6 = copy.deepcopy(M_T1_DONE6)
T1_TOLD6["outcomes"][0].update(send=SENT_NOTICE, retold=at(2))
NOTICE_T1_V2 = ('[tasks v2] The human marked t1 done, a task you assigned: "logged in with account B". The task '
                'whole: sminos task show t1')
argv, stdin = act(TELL10)
case("tell-form-2", "a tell of an outcome a door of version 6 made (form 2): the notice is the second form, the "
     "human's words one JSON string in it; the tell and its sending move no updatedAt", at(2), argv, M_DONE6,
     store(5, 3, [T1_TOLD6, M_T2], applied={**M_DONE6["applied"], **applied(TELL10, "t1", at(2), TELL10_VERDICT)}),
     jline(TELL10_VERDICT) + "\n", stdin=stdin, records=MAWS_REC,
     world=dict(RUNNING, notices=[{"session": S3, "project": PROJECT, "text": NOTICE_T1_V2, "liveOnly": False,
                                   "answer": "sent"}]))


# ------------------------------------------------------------------ examples: every value, every shape

T3, T9 = tid("b3"), tid("b9")                                      # a thread that ended, a thread a /clear left
S4 = sid("a4")                                                     # the ended thread's last session
TARGET_RUNNING = {"session": S1, "thread": T1, "project": PROJECT, "project_name": PROJECT_NAME, "state": "running", "runner": "terminal",
                  "wake": None, "why": "", "via": "self"}
TARGET_ENDED = {"session": S4, "thread": T3, "project": PROJECT, "project_name": PROJECT_NAME, "state": "ended", "runner": "terminal",
                "wake": None, "why": "", "via": "self"}
TARGET_MAWS = {"session": S3, "thread": None, "project": None, "project_name": None, "state": "gone", "runner": "maws", "wake": None,
               "why": "", "via": "self"}
TARGET_HELD = {"session": S2, "thread": T2, "project": PROJECT, "project_name": PROJECT_NAME, "state": "stopped", "runner": "terminal",
               "wake": "held", "why": "mode", "via": "cleared"}


def every_value():
    """A store with an outcome for each `told` (in `applied`) and each value of `send` the sending writes: each pair of them one a step can reach (§3's table). A send is made only for `now` and `wake`: a
    tell, and a notice for a running target, are `now`, a notice that may wake (not live-only) is `wake`, a send
    still due is `now`, and one found to have no way is either; `next-start`, `ended` and `maws` send nothing, and
    an `ended` outcome's line is written or not yet. Each asker is what its `told` implies: the thread T1 running,
    the thread T3 ended, a MAWS session with no thread. The last outcome is `maws` and was then told again (`retold`):
    a deliverer's `tell` once MAWS had brought its session up, which sent a notice that may wake."""
    sent_tell = {"state": "sent", "how": "tell", "at": at(4), "session": S1, "agent": AGENT_ID, "liveOnly": True,
                 "project": None, "answer": "queued"}
    sent_live = {"state": "sent", "how": "notice", "at": at(4), "session": S1, "agent": None, "liveOnly": True,
                 "project": PROJECT, "answer": "sent"}
    sent_wake = dict(sent_live, liveOnly=False, answer="woken")
    none = {w: {"state": "none", "at": at(4), "why": w} for w in WHY_NONE}
    in_t1, in_t3, in_maws = asker(thread=T1, alias="alpha"), asker(session=S4, thread=T3, alias="gamma"), \
        asker(session=S3)
    combos = [   # (told, send, endedLine, the asker)
        ("next-start", None, None, in_t1),
        ("now", {"state": "due", "since": at(4), "seq": 20}, None, in_t1),
        ("now", sent_tell, None, dict(in_t1, agent={"id": AGENT_ID, "name": "reviewer"})),
        ("now", sent_live, None, in_t1),
        ("wake", sent_wake, None, in_t1),
        ("now", none["not-addressable"], None, in_t1),
        ("wake", none["no-writer"], None, in_t1),
        ("now", none["log-refused"], None, in_t1),
        ("ended", None, at(4), in_t3),
        ("ended", None, None, in_t3),
        ("maws", None, None, in_maws),
        ("maws", dict(sent_wake, session=S3), None, in_maws)]
    tasks, applied_ = [], {}
    for n, (told, send, ended_line, who) in enumerate(combos, 1):
        k = "t%d.1" % n
        # A notice for the live alone is what an outcome that may not wake gets: the human said so on the line.
        live_only = send is sent_live
        line_ = {"v": 1, "key": key(100 + n), "act": "done", "task": "t%d" % n, "revision": 1, "text": "",
                 "wake": False if live_only else None}
        v = {"v": 1, "key": key(100 + n), "act": "done", "verdict": "applied", "task": "t%d" % n, "revision": 1,
             "state": "done", "outcome": k, "told": told}
        applied_.update(applied(line_, "t%d" % n, at(3), v))
        tasks.append(task("t%d" % n, "blocking", "Task %d" % n, n, at(0), project=PROJECT, askers=[who],
                          state="done", acts=1, closed={"how": "done", "seq": 20 + n, "at": at(3), "text": ""},
                          outcomes=[outcome(k, 20 + n, "done", at(3), 1, "", not live_only, send=send,
                                            ended_line=ended_line,
                                            shown={"at": at(5), "session": S1} if live_only else None, form=2)],
                          updatedAt=at(3)))
    last = tasks[-1]
    last["outcomes"][0]["retold"] = at(4)
    tell = {"v": 1, "key": key(150), "act": "tell", "task": last["id"], "session": S3, "keys": [k]}
    applied_.update(applied(tell, last["id"], at(4), {"v": 1, "key": key(150), "act": "tell", "verdict": "applied",
                                                      "task": last["id"], "revision": 1, "state": "done",
                                                      "told": "now", "keys": [k]}))
    # The store's seq: its last act's, then the tell's step and its sending's, and one more for the start that marked
    # the live notice's outcome shown.
    seq = max(o["seq"] for t in tasks for o in t["outcomes"]) + 3
    # The two shapes of a /clear's pair, bound and not yet, each left by a session no task here names.
    return store(seq, len(combos) + 1, tasks, applied=applied_,
                 successors={S9: {"session": S2, "thread": T2, "at": at(1)},
                             sid("a5"): {"session": sid("a6"), "thread": None, "at": at(2)}})


EVERY = every_value()
put("examples/state.json", dump(EVERY))
# A reader's target, as §2 finds it: a task with no thread is its asker's session's; one whose thread a /clear left
# goes to the successor (S9's pair above, bound to T2). A project's name is the one this machine knows it by: t1's
# project is known here, t2's is not, and the shown task has none.
# Version 6: every reader's task carries `updatedAt` and `reopens` and every outcome its `form`. t3 was withdrawn by
# its asker and reopened by the human, with the reason; its reopen keeps the withdrawal it undid.
T3_REOPENED = reopened(dict(task("t3", "optional", "Approve the invoice", 3, at(0), project=PROJECT),
                            state="withdrawn", updatedAt=at(1),
                            closed={"how": "withdrawn", "seq": 4, "at": at(1), "text": "not needed after all"}),
                       5, at(2), "it is needed after all")
put("examples/list.json", dump({"v": 1, "set": 6, "seq": 5, "tasks": [
    dict(wrote(T1_REV, at(2)), reopens=[], project=PROJECT, project_name=PROJECT_NAME,
         target=dict(TARGET_RUNNING, thread=None), updated=True),
    dict(wrote(T2_NEW, at(1)), reopens=[], project=UNKNOWN_PROJECT, project_name=None,
         askers=[asker(session=S9, thread=T9)], target=TARGET_HELD, updated=False),
    dict(T3_REOPENED, project_name=PROJECT_NAME, target=dict(TARGET_RUNNING, thread=None), updated=False)]}))
put("examples/show.json", dump({"v": 1, "set": 6, "seq": 4, "task": dict(
    T1_DONE6, outcomes=[dict(o, retold=None) for o in T1_DONE6["outcomes"]], reopens=[], project_name=None,
    askers=[asker(session=S3)], target=TARGET_MAWS, updated=True)}))
WAITING_TARGET = {T1: TARGET_RUNNING, T3: TARGET_ENDED, None: TARGET_MAWS}
put("examples/waiting.json", dump({"v": 1, "set": 6, "seq": EVERY["seq"], "waiting": [
    {"key": o["key"], "task": t["id"], "state": t["state"], "kind": o["kind"], "seq": o["seq"], "at": o["at"],
     "wake": o["wake"], "shown": o["shown"], "send": o["send"], "retold": o.get("retold"), "form": o["form"],
     "target": WAITING_TARGET[t["askers"][0]["thread"]]}
    for t in EVERY["tasks"].values() for o in t["outcomes"] if o["shown"] is None]}))
put("examples/lines.json", dump([DONE_LINE, DECLINE_LINE, COMMENT_LINE, SEEN_LINE, SHOWN_LINE, TELL1,
                                 dict(DONE_LINE, key=key(9), wake=True), dict(COMMENT_LINE, key=key(10), wake=False),
                                 RO_DONE, RO_DECLINED]))
# Lines the schema takes and the door refuses (exit 2, nothing applied): its two wire rules the subset cannot say.
# Each is JSON text as a writer would send it, over the store `fixtures/revise/after/` holds (t1 at revision 2).
REJECTED = [
    ("an integer written with a fraction", '"revision":2.0', "done"),
    ("an integer written with an exponent", '"revision":2e0', "done"),
    ("v written with a fraction", None, "v"),
    ("a seq written with a fraction", None, "seen"),
    ("a lone high surrogate in a text", '"text":"logged in \\ud800"', "comment"),
    ("a lone low surrogate in a text", '"text":"\\udfff"', "decline"),
    ("a reopen's revision written with a fraction", '"revision":2.0', "reopen"),
    ("a lone surrogate in a reopen's reason", '"text":"\\ud83d"', "reopen")]


def rejected():
    out = []
    for n, (why, field, form) in enumerate(REJECTED):
        k = key(200 + n)
        if form == "done":
            text = '{"v":1,"key":"%s","act":"done","task":"t1",%s,"text":"","wake":null}' % (k, field)
        elif form == "v":
            text = '{"v":1.0,"key":"%s","act":"done","task":"t1","revision":2,"text":"","wake":null}' % k
        elif form == "seen":
            text = '{"v":1,"key":"%s","act":"seen","task":"t1","seq":2.0}' % k
        elif form == "comment":
            text = '{"v":1,"key":"%s","act":"comment","task":"t1",%s,"wake":null}' % (k, field)
        elif form == "reopen":
            parts = {"revision": '"revision":2', "text": '"text":""'}
            parts[field.split(":")[0].strip('"')] = field
            text = '{"v":1,"key":"%s","act":"reopen","task":"t1",%s,%s}' % (k, parts["revision"], parts["text"])
        else:
            text = '{"v":1,"key":"%s","act":"decline","task":"t1","revision":2,%s,"wake":null}' % (k, field)
        out.append({"why": why, "home": "fixtures/revise/after", "line": text})
    return out


put("examples/rejected.json", dump(rejected()))
# Lines the schema itself refuses, and the door with it (exit 2, nothing applied): a field the act does not list, one
# it lists missing. Each as JSON text sent, with the home it is sent to (README, "What the door checks").
put("examples/invalid.json", dump([
    {"why": "a reopen with a wake", "home": "fixtures/done-current/after",
     "line": '{"v":1,"key":"%s","act":"reopen","task":"t1","revision":2,"text":"","wake":null}' % key(210)},
    {"why": "a reopen with no revision", "home": "fixtures/done-current/after",
     "line": '{"v":1,"key":"%s","act":"reopen","task":"t1","text":""}' % key(211)}]))
put("examples/verdicts.json", dump(
    [DONE_VERDICT, DECLINE_VERDICT, COMMENT_VERDICT, SEEN_VERDICT, SHOWN_VERDICT, TELL1_VERDICT, TELL2_VERDICT] +
    [dict(DONE_VERDICT, key=key(11 + i), told=t) for i, t in enumerate(TOLD)] +
    [{"v": 1, "key": key(2), "act": "done", "verdict": "stale", "task": "t1", "revision": 2, "state": "open"},
     {"v": 1, "key": key(7), "act": "done", "verdict": "closed", "task": "t1", "revision": 2, "state": "done"},
     {"v": 1, "key": key(8), "act": "done", "verdict": "unknown", "task": "t99"},
     {"v": 1, "key": key(1), "act": "decline", "verdict": "refused", "reason": "key-reused"},
     TELL3_VERDICT, TELL4_VERDICT, TELL8_VERDICT,
     RO_DONE_V, RO_OPEN_V, RO_STALE_V, RO_UNKNOWN_V, reopen_verdict(67, "refused", reason="too-many-open"),
     reopen_verdict(60, "refused", reason="key-reused")]))


# ------------------------------------------------------------------ the texts (X6; §5), word for word

def word(kind, id_):
    return {"done": "marked %s done", "declined": "declined %s", "comment": "commented on %s"}[kind] % id_


NOTICE = {
    "asker": "[tasks v1] The human %s, a task you assigned. Read it: sminos task show %s",
    "successor": "[tasks v1] The human %s, a task assigned by the conversation this one replaced at a /clear. "
                 "Read it: sminos task show %s",
    "subagent": "[tasks v1] The human %s, a task your subagent %s assigned. Read it: sminos task show %s"}
ENDED = "tasks: %s was %s; the conversation that assigned it has ended. It is on the board: sminos task show %s"
FORK = ("This conversation is a fork: the tasks the conversation it was forked from assigned to the human stay "
        "with that conversation, and what the human does on them is told there, not here.")
# A notice's example names the outcome it was built from: its kind, its text (`words`, the human's: a done's note, a
# decline's reason, a comment) and the form its door marked (`outcomeForm`: 2 from version 6, null for an outcome a
# door before it made). The first form carries no words, whatever the outcome holds.
WORDS = {"done": "logged in with account B", "declined": "that key is not mine to rotate",
         "comment": "which one, March or April?"}
EXAMPLES = []
for kind, id_ in (("done", "t7"), ("declined", "t9"), ("comment", "t4")):
    EXAMPLES.append({"form": "notice", "clause": "asker", "kind": kind, "task": id_, "agent": None,
                     "words": WORDS[kind], "outcomeForm": None, "text": NOTICE["asker"] % (word(kind, id_), id_)})
EXAMPLES.append({"form": "notice", "clause": "successor", "kind": "done", "task": "t7", "agent": None,
                 "words": WORDS["done"], "outcomeForm": None, "text": NOTICE["successor"] % (word("done", "t7"), "t7")})
EXAMPLES.append({"form": "notice", "clause": "subagent", "kind": "comment", "task": "t4", "agent": AGENT_ID,
                 "words": WORDS["comment"], "outcomeForm": None,
                 "text": NOTICE["subagent"] % (word("comment", "t4"), AGENT_ID, "t4")})
EXAMPLES.append({"form": "notice", "clause": "asker", "kind": "done", "task": "t3", "agent": None, "words": "",
                 "outcomeForm": None, "text": "[tasks v1] The human marked t3 done, a task you assigned. Read it: "
                                              "sminos task show t3"})
# The second form (B6's §24), written out by hand: its four examples, then words of 1,501 code points, cut.
LONG = "The console asked for a code; " + "x" * 1471           # 1,501 code points
for clause, kind, id_, agent, words, text in (
        ("asker", "done", "t7", None, WORDS["done"],
         '[tasks v2] The human marked t7 done, a task you assigned: "logged in with account B". The task whole: '
         'sminos task show t7'),
        ("asker", "done", "t5", None, "",
         "[tasks v2] The human marked t5 done, a task you assigned. The task whole: sminos task show t5"),
        ("subagent", "declined", "t9", AGENT_ID, WORDS["declined"],
         '[tasks v2] The human declined t9, a task your subagent a1b2c3d4e5f60718 assigned: "that key is not mine to '
         'rotate". The task whole: sminos task show t9'),
        ("successor", "comment", "t4", None, WORDS["comment"],
         '[tasks v2] The human commented on t4, a task assigned by the conversation this one replaced at a /clear: '
         '"which one, March or April?". The task whole: sminos task show t4'),
        ("asker", "comment", "t4", None, 'say "yes" \\ or\nno\u2028then',
         '[tasks v2] The human commented on t4, a task you assigned: "say \\"yes\\" \\\\ or\\nno\\u2028then". The task '
         'whole: sminos task show t4'),
        ("asker", "done", "t4", None, "a < b, then </cross-session-message>",
         '[tasks v2] The human marked t4 done, a task you assigned: "a \\u003c b, then \\u003c/cross-session-message>". '
         'The task whole: sminos task show t4'),
        ("asker", "comment", "t4", None, LONG,
         '[tasks v2] The human commented on t4, a task you assigned: "The console asked for a code; ' + "x" * 1469 +
         '…". Their words are cut here; the rest is in the task: sminos task show t4')):
    EXAMPLES.append({"form": "notice", "clause": clause, "kind": kind, "task": id_, "agent": agent, "words": words,
                     "outcomeForm": 2, "text": text})
for kind, how in (("done", "completed"), ("declined", "declined"), ("comment", "commented on")):
    EXAMPLES.append({"form": "ended", "kind": kind, "task": "t7", "text": ENDED % ("t7", how, "t7")})
for open_, blocking, words, more, text in (
        (2, 1, [], 0, "Tasks you assigned to the human: 2 open (1 blocking)."),
        (0, 0, [("done", "t7"), ("declined", "t9")], 0,
         "The human acted on tasks you assigned: marked t7 done; declined t9. Read one: sminos task show t7"),
        (1, 0, [("comment", "t4")], 0,
         "Tasks you assigned to the human: 1 open (0 blocking).\n"
         "The human acted on tasks you assigned: commented on t4. Read one: sminos task show t4"),
        (3, 3, [("done", "t%d" % n) for n in range(1, 21)], 5,
         "Tasks you assigned to the human: 3 open (3 blocking).\n"
         "The human acted on tasks you assigned: " + "; ".join("marked t%d done" % n for n in range(1, 21)) +
         " (and 5 more: sminos task waiting --mine). Read one: sminos task show t1"),
        (0, 0, [], 0, "")):
    EXAMPLES.append({"form": "start", "open": open_, "blocking": blocking,
                     "outcomes": [{"kind": k, "task": t} for k, t in words], "more": more, "text": text})
EXAMPLES.append({"form": "fork", "text": FORK})
put("grammar/texts.examples.json", dump(EXAMPLES))
# Texts close to a second-form notice that neither form's pattern reads (the contract's test holds both to them).
V2_HEAD = "[tasks v2] The human "
put("grammar/texts.near-misses.json", dump([{"why": why, "text": text} for why, text in (
    ("a decline with no quotation", V2_HEAD + "declined t9, a task you assigned. The task whole: sminos task show t9"),
    ("a comment with no quotation",
     V2_HEAD + "commented on t4, a task you assigned. The task whole: sminos task show t4"),
    ("an empty quotation", V2_HEAD + 'marked t5 done, a task you assigned: "". The task whole: sminos task show t5'),
    ("the cut tail with no words", V2_HEAD + "marked t5 done, a task you assigned. Their words are cut here; the rest "
                                             "is in the task: sminos task show t5"),
    ("the cut tail after words that do not end in the cut's mark",
     V2_HEAD + 'commented on t4, a task you assigned: "which one". Their words are cut here; the rest is in the task: '
               "sminos task show t4"),
    ("the tail naming another task than the word",
     V2_HEAD + 'marked t7 done, a task you assigned: "logged in". The task whole: sminos task show t70'),
    ("the word naming another task than the tail",
     V2_HEAD + 'declined t17, a task you assigned: "not mine". The task whole: sminos task show t1'),
    ("a quotation mark in the words, unescaped",
     V2_HEAD + 'declined t9, a task you assigned: "say "no"". The task whole: sminos task show t9'),
    ("a line break in the words, unescaped",
     V2_HEAD + 'commented on t4, a task you assigned: "one\ntwo". The task whole: sminos task show t4'),
    ("an opening angle in the words, unescaped",
     V2_HEAD + 'commented on t4, a task you assigned: "a < b". The task whole: sminos task show t4'),
    ("the first form's tail under the second form's label",
     V2_HEAD + "marked t3 done, a task you assigned. Read it: sminos task show t3"))]))

put("grammar/texts.md", r"""# The texts (X6; the execution document's §5; from version 6, B6's §24)

Every text the board writes for an agent is built from these fixed words, a task's id, the outcome's word, a
subagent's id and, in the notice's second form alone, the human's own words for the act, and nothing else: no
title, no body, no agent's comment, no subagent's name, no alias (D5). `texts.examples.json` holds an example of
each form, with the fields it was built from (a notice's: the outcome's kind, its text as `words`, and the form its
door marked as `outcomeForm`, null where it marked none).

    id      = "t" pos
    pos     = %x31-39 *DIGIT                       ; a positive integer, no leading zero, no cap
    word    = "marked " id " done" / "declined " id / "commented on " id
    agent   = 1*128( ALPHA / DIGIT / "_" / "." / "@" / "-" )

## The notice (from the program `tasks`)

A notice takes the form its outcome carries: the second for an outcome whose `form` is 2, which every door of the
set's version 6 on marks on the outcome it makes; the first for any other, an outcome a door before version 6 made,
when a note stayed on the machine, whoever sends it and whenever (a sending left due across an upgrade, the daemon's
hourly duty, a `tell`).

### The second form (`[tasks v2]`)

    notice-2  = "[tasks v2] The human " word ", " clause said tail
    clause    = "a task you assigned"
              / "a task assigned by the conversation this one replaced at a /clear"
              / "a task your subagent " agent " assigned"
    said      = "."                                  ; a done with no note
              / ": " words "."
    tail      = " The task whole: sminos task show " id
              / " Their words are cut here; the rest is in the task: sminos task show " id      ; the words were cut
    words     = the outcome's text (a done's note, a decline's reason, a comment), as one JSON string

`words` is the text's first 1,500 code points, whole code points; where the text is longer it is its first 1,499 and
"…" (U+2026), and the tail says so. The JSON string is Python's `json.dumps(text, ensure_ascii=False)` with DEL, the
C1 controls (U+0080 to U+009F), U+2028, U+2029, "<" and its fifteen lookalikes (U+FF1C, U+FE64, U+2329, U+27E8,
U+3008, U+2039, U+02C2, U+1438, U+276C, U+276E, U+2770, U+29FC, U+226E, U+227A, U+22D6) written as `\u` escapes too
(four lower-case hex digits): a notice is one line wherever it is shown, the quotation ends only where the composer
ended it, and the words hold no opening angle for the envelope a notice is delivered in to rewrite where it begins a
closing tag, so they arrive as composed.

### The first form (`[tasks v1]`), B1's, word for word

    notice-asker     = "[tasks v1] The human " word ", a task you assigned. Read it: sminos task show " id
    notice-successor = "[tasks v1] The human " word ", a task assigned by the conversation this one replaced at"
                       " a /clear. Read it: sminos task show " id
    notice-subagent  = "[tasks v1] The human " word ", a task your subagent " agent " assigned. Read it: sminos"
                       " task show " id

### Both forms

The message to a running subagent takes the asker's clause, in its outcome's form. The bridge sends it after a
first line of its own, which every message the desk sends an agent carries, and the engine frames the whole as a
message to the subagent; neither is the board's text, so a reader of a subagent's conversation matches the
notice's own line.

Which clause a notice takes: the target reached through a successor's pair (`via: "cleared"`), the successor's,
whether or not a subagent assigned the task; else, for a task that names a subagent, the subagent's; else the
asker's. The id after `show` is the word's.

A reader recognizes one of the second form (ECMAScript and Python `re` alike, whole; its one group is the
task's id, which the word and the tail name alike):

    ^\[tasks v2\] The human (?=(?:marked|declined|commented on) (t[1-9][0-9]*)[ ,])(?:marked \1 done, a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)\. The task whole|(?:marked \1 done|declined \1|commented on \1), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned): "(?:(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})+"\. The task whole|(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})*\u2026"\. Their words are cut here; the rest is in the task)): sminos task show \1$

and one of the first:

    ^\[tasks v1\] The human (?:marked (t[1-9][0-9]*) done|declined (t[1-9][0-9]*)|commented on (t[1-9][0-9]*)), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)\. Read it: sminos task show (t[1-9][0-9]*)$

The second form's pattern takes a done with or without words, a decline and a comment only with words, and the
cut tail only after words that end in "…". `texts.near-misses.json` holds texts close to a notice that neither
pattern reads. The words of a second-form notice are the JSON string's own: a reader takes the text between
`: ` and the `.` before the tail and decodes it as JSON. What the pattern cannot say, a reader that relies on it
checks after decoding: the words are at most 1,500 code points, exactly 1,500 where the tail says they were cut,
and hold no lone surrogate (the composer writes none; the pattern lets any `\u` escape through).

## The ended line (to the log of the ended thread's project, looked up when it is written; no addressee)

    ended = "tasks: " id " was " ( "completed" / "declined" / "commented on" ) "; the conversation that assigned"
            " it has ended. It is on the board: sminos task show " id

## The start line (the SessionStart hook's, from the store)

    start      = [ count ] [ LF ] [ acted ]          ; count when the target has open tasks, acted when outcomes
                                                     ; wait; LF only between the two
    count      = "Tasks you assigned to the human: " n " open (" n " blocking)."
    acted      = "The human acted on tasks you assigned: " word *( "; " word ) [ more ] ". Read one: sminos task"
                 " show " id
    more       = " (and " n " more: sminos task waiting --mine)"
    n          = 1*DIGIT

`acted` names the first twenty waiting outcomes of the target's tasks by the store's `seq`, and `more` counts the
rest; the id after `Read one` is the first outcome's task. With neither part the start line is empty.

    fork = "This conversation is a fork: the tasks the conversation it was forked from assigned to the human"
           " stay with that conversation, and what the human does on them is told there, not here."

`fork` is printed after the start line, on a line of its own, at a start whose source is `fork`, when the store
holds any open task.

## What `remind` prints

    remind = keys LF [ start LF ] [ fork LF ]
    keys   = [ okey *( " " okey ) ]                  ; an empty line for none
    okey   = id "." pos                       ; the outcome's task, then its number

The first line is the keys of the outcomes `acted` names, in its order, which the hook hands to
`sminos task shown --keys` once the rest is printed; the hook prints everything after it.
""")


# ------------------------------------------------------------------ the schemas, the README, the manifest

for name, body in (("state", STATE_SCHEMA), ("act-line", LINE_SCHEMA), ("verdict", VERDICT_SCHEMA),
                   ("list", LIST_SCHEMA), ("show", SHOW_SCHEMA), ("waiting", WAITING_SCHEMA)):
    put("schema/%s.schema.json" % name, dump(body))

put("README.md", """# The Task Board's published set

What a second repository reads of the Task Board, frozen at one revision of doperpowers (contracts X1, X2, X3 and
X6 of `docs/doperpowers/specs/2026-11-27-task-board-design.md`; its child B1's execution document
`docs/doperpowers/plans/2026-11-27-task-board-b1.md`, §1 to §3 and §5, gate G1; from version 6 its child B6's,
`docs/doperpowers/plans/2026-12-01-task-board-b6-times-reopen-sort.md`, §23 and §24). Every file here is written by
`sminos/tests/tasks-contract.gen.py`, by hand from those documents, never by an implementation;
`sminos/tests/test_tasks_contract.py` holds sminos to it. A change after the set is published is a ruling of the
composite's writer, and raises `version` in `MANIFEST.json`.

## Files

| path | what it is |
|---|---|
| `MANIFEST.json` | `{v, version, files: {path: sha256}, digest}`; `digest` is the SHA-256 of the lines `<sha256>  <path>\\n` of every other file, sorted by path |
| `schema/state.schema.json` | the store, `$SMINOS_HOME/tasks/state.json` (§1) |
| `schema/act-line.schema.json` | one line of the door, `sminos task act` (§3) |
| `schema/verdict.schema.json` | one verdict the door prints, and `applied[key].verdict` (§3) |
| `schema/list.schema.json`, `show.schema.json`, `waiting.schema.json` | the readers' `--json` (§3) |
| `examples/state.json` | a store holding an outcome for each value of `send` and a verdict for each `told` |
| `examples/lines.json`, `verdicts.json`, `list.json`, `show.json`, `waiting.json` | one of each shape |
| `examples/rejected.json` | lines the schema takes and the door refuses (exit 2, nothing applied), each as the JSON text sent, with the home it is sent to |
| `examples/invalid.json` | lines the schema refuses, and the door with them (exit 2, nothing applied), in the same shape |
| `grammar/texts.md` | the notice, the ended line, the start line and what `remind` prints: their grammar and the pattern a reader matches |
| `grammar/texts.examples.json` | each form with the fields it was built from |
| `grammar/texts.near-misses.json` | texts close to a second-form notice that neither form's pattern reads |
| `fixtures/<case>/` | one step: `case.json` `{name, covers, now, session, argv, stdin, world, exit, stdout, stderr}`, `before/` and `after/` (each a `$SMINOS_HOME`) |

The schemas are JSON Schema 2020-12 held to the question sheet's subset (`type`, `properties`, `required`,
`additionalProperties`, `enum`, `const`, `items`, `minItems`, `maxItems`, `minLength`, `maxLength`, `minimum`,
`pattern`, `oneOf`, `$ref` into the same file's `$defs`; lengths in code points); a `pattern` is ECMA-262 with no
flags, anchored `^...$`, `$` the end of input. The store's objects leave `additionalProperties` unstated: every
writer keeps a field it does not know (D3), so a later version's field is no error. A line, a verdict, a target and
a reader's `waiting` row are closed; a line with a field its act does not list is refused.

## Reading the fixtures

- `argv` follows `sminos`; `session` is the caller's `CLAUDE_CODE_SESSION_ID` (null: none, a terminal that is no
  session); `stdin` what the command reads (null: nothing); `now` the step's clock, which stamps every `at`.
- A side with no store has no `tasks/state.json`: `before/` lacks it where the step makes the store.
- `before/` and `after/` are a `$SMINOS_HOME` each, with the thread records (`threads/<id>.json`) and session records
  (`session-records/<id>.json`; a record whose origin is `maws` makes its session one the MAWS app runs) the step
  reads, which no step changes. A replay runs with that home, a `HOME` of its own with no engine records (no process
  holds any session) and the fixture's clock, and compares `tasks/state.json` after reading and serializing it again.
- `world` is what the replay stands in for, beyond the home, where a step needs a session that runs: null for
  nothing; else `running` (the sessions a process holds during the step), `members` (each such session's project and
  alias, `{session: {project, alias}}`), and `notices` (each notice the step sends through sminos, in order, as
  `{session, project, text, liveOnly, answer}`, `answer` what sminos's delivery gives, which the set does not cover).
  A replay sends exactly those notices and no other.
- `after/` equals `before/` where the step changed nothing: nothing is replaced and `seq` stays.

## Readings fixed with the set

- **Serialization.** A JSON document of the set is Python's `json.dumps(obj, sort_keys=True, indent=1,
  ensure_ascii=False)` and a newline. A line and a verdict are printed compact, their keys in §3's order.
- **Always present.** Every field of §1 is on every task and outcome, null where it has no value (but `retold`,
  `updatedAt`, `reopens` and `form`, below): `due`,
  `project`, `alias`, `agent`, `closed`, `shown`, `send`, `endedLine`. `body` is `""` when none was given, `tags`
  `[]`. An agent's `name` is null when none was given. An outcome's `text` is the note, the reason or the
  comment, `""` for a done with no note.
- **A new task** has `agentSeq` and `seenSeq` both at its `born`: it is not Updated.
- **Every line's first verdict is kept by its key**, whatever it was: `applied` (`seen` and `shown` too), `stale`,
  `closed` and `unknown`, each with the line's digest, and keeping it is one change of the store (`seq` + 1) even
  where nothing else changed. The same line again answers that verdict and changes nothing, whatever the store
  became since: a line refused `closed` stays refused after a reopen, one refused `unknown` after its id is made.
  An entry's `task` is the id the line named, held or not. `refused` (`key-reused`) answers a key already kept and
  is not kept itself; a `tell`'s own refusals (`not-target`, `not-running`) are first verdicts and kept. A door line where there is no store makes it, to keep its verdict. A human who wants to act
  again after a refusal does so under a new key, which the convenience verbs (`done`, `decline`, the human's
  `comment`) mint by default: a surface retries under the same key only a line whose verdict it did not see.
- **What the door checks** is what the schema says, and no more loosely: a task's id is `t` and a positive integer
  with no leading zero and no cap (`^t[1-9][0-9]*$`), an outcome's key that id, `.` and another; a revision is a
  positive integer. A field is of its type exactly: a boolean is no integer, an integer no boolean, and an integer
  is written without a fraction or exponent (`1`, never `1.0` or `1e0`). A text holds no lone surrogate (a `\\ud800`
  to `\\udfff` escape that pairs with nothing). A text that must say something is any string but `""`: whitespace is
  text. A line that breaks any of it refuses the whole call (exit 2), and nothing is applied. The schema's subset
  cannot say the two wire rules (the fraction and the lone surrogate): `examples/rejected.json` holds lines it takes
  and the door refuses.
- **The order of the refusals.** A key already used comes first (the stored verdict, or `key-reused`); then an
  unknown id; then a task no longer open (`closed`); then a revision that is not current (`stale`). A `tell` is never
  `closed`: after an unknown id, a session that is not the target (`not-target`), then a target that does not run
  (`not-running`), then one that is a member of no project (`not-addressable`). A `reopen` is never `closed`: after
  an unknown id, a task that is open (`open`, with its revision and state), then a revision that is not the closed
  task's (`stale`), then a board that holds its 500 open tasks (`refused`, `too-many-open`, kept by its key).
- **When a task last changed** (version 6). `updatedAt` is written, the step's own time, by every step that changes
  a task: an assign (equal to `createdAt`), a revise, a comment by anyone, a done, a decline, a withdrawal and a
  reopen by anyone. A `seen`, a `shown`, a `tell`, a sending resolved, the ended line and a successor's pair write
  none: they record what the human looked at and whom the board told. It is optional in the store (a sminos before
  version 6 writes none), and a reader gives it always: the latest of the stored time, `createdAt`, each comment's,
  each outcome's and each reopen's `at`, and `closed.at`. So a task an older sminos wrote, or changed since, reads
  right, but for an older sminos's revise, which leaves no time. A fixture's `before` holds the stores the steps
  before it wrote as version 5 wrote them; its `after` differs only by what its own step wrote.
- **The human's reopen** (version 6, the door's `reopen`). A closed task, done, declined or withdrawn, at the
  revision the line names, is open again at the next revision; `closed` is null, and the closing as it stood is kept
  in the reopen's own record (`reopens[]`: `seq`, `at`, `text` the reason, `""` for none, and `was`), the only place
  a withdrawal's reason survives; `updatedAt` is the step's time. It makes no outcome: nothing is sent or made due,
  no start line names it, nothing sent or due for the closing is recalled, and `acts`, `agentSeq`, `seenSeq` and the
  outcomes are as they were (so a reopen does not change the Updated badge). Its verdict has no `outcome` and no `told`. The asker's own
  reopen (`sminos task reopen <id> --comment`, from its session) is a comment and is not entered in `reopens`.
  `sminos task reopen <id>[@<revision>] [--reason R] [--key K]` from a terminal that is no session is the door's
  line made for the human, as `done` is: its key on standard error, then the verdict; exit 0 for `applied`, 3
  otherwise.
- **The notice's form** (version 6). The door marks each outcome it makes `form: 2`, and the notice of such an
  outcome is the second form (`grammar/texts.md`), the human's words in it; an outcome with no `form` (an older
  door's) is told in the first form whoever sends it, the words never in it. In the store `form` is on an outcome only
  once a door of version 6 made it; the readers give it on every outcome and every `waiting` row, 1 where it is
  unset. The start line and the ended line are as in every version.
- **`seen`** raises `seenSeq` to the line's `seq`, never lowers it, and never past the store's `seq` before the
  step.
- **An outcome's `revision`** is the task's at the act; its key is `<id>.<acts>`, `acts` counted after the act.
- **A comment's `n`** counts the task's comments from 1, the human's and the agents' alike. The human's names its
  outcome; an agent's has `outcome: null`.
- **`wake`** is resolved at the act: the line's when it is not null, else whether the task is blocking.
- **The telling** (§3's table; the composite's D5). The door decides in the step that applies a `done`, a
  `decline` or a `comment`, from the task's target then: `now` for a running target and an urgent act (a done, a
  comment, a decline of a blocking task, or a line whose `wake` is true); `wake` for a stopped target that is a
  member of a project, when the outcome's `wake` is true; `maws` for a MAWS-run session whose process is gone, when
  the outcome's `wake` is true; `ended` for an ended target; `next-start` for every other. `now` and `wake` write
  `send` as `{"state": "due", "since": <the act's time>}` in that same replace; every other outcome is written with
  `send: null` and keeps it until a `tell` reopens it (below).
- **A due sending** is resolved with the store's lock let go: by the call that applied the act; failing that, by
  the next call of the door on the machine once it has been due a minute, or by the daemon's hourly duty. The act's
  own call sends to the target its decision read (the door's reading for the call, dropped when a /clear's pair was
  written since); a later resolution reads the target afresh. Either applies the table to that target and records
  its result only while `send` is still `due`; the verdict's `told` is the decision and never changes. The result
  is one of:
  - `sent`, `how: "tell"`: the task names a subagent, the target is the session that assigned it
    (`askers[0].session`) and runs in a terminal (`runner: "terminal"`), and that session's bridge queued the
    message for the subagent. `agent` is the subagent's id, `liveOnly` true, `answer` `queued`: queued, not read.
    The message is `notice-asker` (`grammar/texts.md`).
  - `sent`, `how: "notice"`: one notice from the program `tasks`, addressed to the target's session in the project
    it is a member of now (`project`), in the clause `grammar/texts.md` picks for that target. `agent` is null.
    `liveOnly` is true unless the outcome's `wake` is true, so a notice that did not ask for a wake starts nothing,
    however late it is pushed. `answer` is sminos's answer at the sending, as given; `owed` where its delivery gave
    none, or failed, once the notice was appended.
  - `none`, with `why`: `not-addressable` (the target is a member of no project, or is not one the table sends to
    as it stands then), `no-writer` (the machine's name is not one a notice is read under), `log-refused`. Nothing
    was appended.

  A tell refused or unanswered reads the target again, and the notice then follows the table and the grammar's
  clause precedence against that target: the subagent's clause where it is still the session that assigned the
  task, the successor's where a /clear moved it, `none` where it is no longer one the table sends to. An unanswered
  tell may have been queued, so the subagent and its thread can both be told.

  Each resolution appends at most one notice. Once `sent` is recorded nothing is appended again, and a delivery
  that fails after that is sminos's to retry; but a resolver that dies between its append and its record, or two
  resolving one due sending at once, leave a second resolution to append a second notice for the same act. A `none`
  is not tried again, except by a `tell` (below). `send` reports the sending and never a reading, and does not change which outcomes a start
  line names: those are its target's waiting outcomes, the first twenty by `seq`, with a count of the rest
  (`grammar/texts.md`).
- **The ended line.** An outcome whose `told` is `ended` keeps `send: null`, and the call that applied the act
  writes the ended line (`grammar/texts.md`; no addressee). Its project is looked up when the line is written: the
  ended thread's seat's own project, else the last project its session's membership put it in, else the task's
  `project` when this machine knows it; so a session opened again in another project before then takes the line
  there. `endedLine` is the time the store recorded the successful append, not the log event's own time; null when
  nothing could be appended. A due sending whose target has ended since resolves to `none`, `not-addressable`, and
  writes the ended line when none was written. Neither is retried.
- **Telling again** (the door's `tell`). A deliverer that brought the target up itself (MAWS, for a session it runs
  whose process was gone at the act) names outcomes of one task it could not be sent and the session it brought up.
  The target is resolved afresh in the tell's step, as a `shown`'s is, over the engine's records read then: a
  `session` that is not it is `not-target`, a target whose state is not `running` is `not-running`, and one that is
  a member of no project is `not-addressable`; each changes no outcome, and the waker asks again under a new key.
  Otherwise each named key of that task whose outcome's `wake` is true, and for which nothing was appended (`send`
  null, as `maws` leaves it, or `none`), has `send` made `due` (`since` the tell's time, `seq` its step's) and
  `retold` set to that time, in the tell's replace, whether or not a start has shown it. A key that is not the
  task's, or is `due` or `sent`, or whose `wake` is false, is passed over: a no-wake outcome's null `send` is the
  board's own choice, told at the next start. Being shown is no bar: `shown` says a start line named the outcome,
  which is context and starts no turn, while the notice is a turn; the start hook of the session MAWS brought up
  can mark the keys before MAWS's `tell` arrives, and the waker holds them from `waiting` read before the launch. So
  a session can read one act twice, in its start line and then in the notice, which the composite's D9 accepts ("An
  act is named twice to a session that was told by a notice"); `shown` itself is left as it was. The verdict is `applied`, `told: "now"`, `keys` the keys reopened (possibly none). The door then
  resolves each as any due sending (above), against the target read now: a running target is sent the notice of the
  outcome's clause and wake; one that stopped since resolves to `none`. `retold` stays set whatever the sending
  became, so a reader can tell that a telling again was made (MAWS wakes no more for it; the start line still names
  it); a `sent` or `due` sending is never reopened, so no tell appends a second notice, while a `none` may be, by a
  later tell, since nothing was appended. In the store an outcome has `retold` only once it is set (none written
  before version 4 has it, and the store's own `version` stays 1: every writer keeps a field it does not know, and
  only the `tell` reads it); the readers give it on every outcome and every `waiting` row, null where it is unset.
- **A sending's identity.** A `due` written from version 4 on carries `seq`, its step's, beside `since`; a
  resolution records its result only over the very `due` it read. So two resolvers of one sending, one of which
  recorded first and a tell then reopened it, leave the reopened sending to the tell. A sminos older than version 4
  of the set records over any `due`: where one resolves the first sending while a tell reopens it, its stale result
  can still overwrite the reopened one, a window as long as that resolution (a few seconds).
- **What the fixtures send.** A replay holds no process and no project but what `world` stands in, so a fixture
  with no `world` sends nothing: its verdicts' `told` is `next-start`, `maws` or the kept verdict's, and its outcomes
  keep `send: null`. Only a `tell` fixture's `world` has a session run and be sent its notice. `examples/state.json`
  holds each value of `told` and each value of `send`, each pair one a step can reach (a send only under `now` or
  `wake`, or on an outcome a `tell` reopened); it is not every pair a step can reach.
- **The readers.** `list --json` gives the tasks in the order of their ids' numbers, `waiting --json` the outcomes
  by `seq`; the text forms order as §3 says. Beside each `project` of a reader's task and of a target stands
  `project_name`: the name this machine knows that project by when the reader runs, null where `project` is null,
  the project is unknown here or it has no name of its own. It is the name as registered, not made safe for a
  terminal: a surface escapes it as it shows it. Each outcome of a reader's task, and each `waiting` row, has
  `retold` (above). `waiting --json` lists every outcome no start has shown and, beside them, each shown one still
  owed a telling: its `wake` true, `retold` null, and `send` null or `none` (a start line starts no turn, so a
  deliverer cut off between its session's start hook and its `tell` finds it on its next load). From version 6 each
  answer of `list`, `show` and `waiting` carries `set`, beside `v`: the version of this set the command implements,
  by which a surface knows what the door beside that reader takes (a door before version 6 refuses a whole call that
  holds a `reopen`, exit 2). A reader before version 6 hands on what a newer command stored, an `updatedAt` it did
  not keep current among it, with no `set`: a surface reads a task's times and reopens only from an answer that
  carries `set`, never from the fields' presence. Each reader's task carries `updatedAt` and `reopens` (`[]` where
  the store has none). Each row carries its
  `shown`, null or the mark, which tells the two apart; the rule reads no target, so a reader keeps only the rows
  whose target it is the deliverer for. The text form of `waiting`, which the start line's count points at, lists
  the unshown ones alone. `list --closed` is the closed tasks whose `closed.at` is within 30 days, `--all` those and the
  open ones.
- **What `remind` prints** is `grammar/texts.md`'s `remind`: the keys line is empty when nothing waits, and a
  start line with neither part prints nothing after it.

## Versions

- **1** (gate G1, 2026-11-28): the set as B1's M1 published it.
- **2** (2026-11-28): the readings rewritten for the sending M2 built (the telling, a due sending, the tell, the
  ended line, why the fixtures send nothing); the grammar's word on how a subagent's message arrives and where the
  ended line's project comes from; one fixture's `covers`. No schema, example, fixture step or rule of the grammar changed, so a reader of version 1 reads version
  2's files as it did. The store's own `version` (`state.json`) is 1 in both: the set's `version` counts the set's
  publications, not the store's format.
- **3** (2026-11-28): `project_name` beside `project` on a reader's task and on its target (list, show, waiting),
  required on both (a target stays closed); the readers' examples name a known project and an unknown one. The
  store, the door, its lines and verdicts, the fixtures and the grammar are as in version 2; the store's `version`
  stays 1.
- **4** (2026-11-28): the door's `tell` (its line, its verdicts `applied` with `told: "now"` and `keys`, and
  `refused` with `not-target`, `not-running` or `not-addressable`, kept by key; it reopens only an outcome whose
  `wake` is true) and the outcome's `retold`, optional in the store and
  always present, null when unset, on a reader's outcome and a `waiting` row. A fixture's `case.json` gains `world`
  (null in every fixture before this version) and a home may hold session records. New fixtures: a done on a blocking
  task with `wake: false`, a decline of a needed task with `wake: true` (both asked by a session MAWS runs, its
  process gone), and the `tell`: sent; a second under a new key reopening nothing sent; one after a `none`; a no-wake
  outcome passed over; `not-target`; `not-running`; `not-addressable`; and a new key after `not-running`. A `due`
  carries its step's `seq`, and a resolution records only over the `due` it read. `examples/state.json` holds an outcome a `tell` reopened. The store's `version` stays
  1; the grammar is as in version 3.
- **5** (2026-11-28): a `tell` reopens an outcome whether or not a start has shown it (version 4 passed over a
  shown one, so a MAWS start whose hook marked the keys first was never sent its notice); `waiting --json` also lists
  each shown outcome still owed a telling, and every row carries `shown` (required in the waiting schema). New
  fixtures: `tell-after-shown` (a shown, unsent outcome whose act asked for a wake, reopened and sent) and
  `waiting-owed-after-shown`. The store, the other schemas and the grammar are as in version 4.
- **6** (2026-12-01, the Task Board's child B6): a task's `updatedAt` and `reopens`, optional in the store and always
  given by a reader; the door's `reopen` with its verdicts (`applied`, `open`, `stale`, `unknown`, `refused` with
  `too-many-open` or `key-reused`); `set` beside `v` on every reader's answer; an outcome's `form`, written 2 by the
  door and given always by a reader, 1 where unset; the notice's second form `[tasks v2]`, the human's words in it,
  beside the first in the grammar, each with its pattern and examples (an example of a notice gains `words` and
  `outcomeForm`). Every fixture's `after` carries the `updatedAt` its step wrote and the `form` of an outcome its step
  made; `waiting-owed-after-shown` prints `set` and `form`. New fixtures: the human's reopen of a done, a declined
  and a withdrawn task, the same line twice, `open`, `stale`, `unknown`, `sminos task reopen` from a terminal, and a
  `tell` of an outcome of form 2 sent in the second form. `examples/rejected.json` gains two reopens; the new
  `examples/invalid.json` holds lines the schema refuses; `grammar/texts.near-misses.json` holds texts neither
  notice pattern reads. The store's `version` stays 1.

## Pinning

A consumer copies this directory whole into its tree beside a provenance note naming the doperpowers merge commit,
the sminos version and `digest`, and recomputes the digest over its copy.
""")


def manifest():
    files = {p: sha(d) for p, d in sorted(FILES.items()) if p != "MANIFEST.json"}
    dig = sha("".join("%s  %s\n" % (h, p) for p, h in sorted(files.items())))
    FILES["MANIFEST.json"] = dump({"v": 1, "version": SET_VERSION, "files": files, "digest": dig})
    return dig


def write(out):
    if os.path.isdir(out) and os.listdir(out):
        if os.path.realpath(out) != os.path.realpath(SET):
            sys.exit("tasks-contract: %s is not empty; --out takes a new or empty directory" % out)
        shutil.rmtree(out)
    for path, data in FILES.items():
        full = os.path.join(out, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(data)


def listing(root):
    out = {}
    for dirpath, _, names in os.walk(root):
        for n in names:
            full = os.path.join(dirpath, n)
            with open(full, "rb") as f:
                out[os.path.relpath(full, root)] = f.read()
    return out


def main(argv):
    dig = manifest()
    line_ = "tasks-contract: %d cases, digest %s" % (len(CASES), dig)
    if "--check" in argv:
        have = listing(SET) if os.path.isdir(SET) else {}
        wrong = sorted(p for p in set(have) | set(FILES) if have.get(p) != FILES.get(p))
        print(line_)
        if wrong:
            for p in wrong[:20]:
                print("  differs: %s" % p, file=sys.stderr)
            print("tasks-contract: the committed set is not this generator's (%d files)" % len(wrong), file=sys.stderr)
            return 1
        return 0
    out = argv[argv.index("--out") + 1] if "--out" in argv else SET
    write(out)
    print(line_)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
