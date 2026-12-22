#!/usr/bin/env python3
"""Writes sminos/types/tasks/: the Task Board's published set (contracts X1, X2, X3 and X6 of
docs/doperpowers/specs/2026-11-27-task-board-design.md; its child B1's execution document
docs/doperpowers/plans/2026-11-27-task-board-b1.md, §1 to §3 and §5, gate G1; from version 6, its child B6's
docs/doperpowers/plans/2026-12-01-task-board-b6-times-reopen-sort.md, §23 and §24; from version 7, its child B7's
docs/doperpowers/plans/2026-12-02-task-board-b7-files-html.md, §29 and §30; from version 8, its child B8's
docs/doperpowers/plans/2026-12-04-task-board-b8-defer.md, §38 and §39; from version 9, the same document's §43 and §44;
from version 10, its child B10's docs/doperpowers/plans/2026-12-06-task-board-b10-delivered.md, §53; from version 11,
its child B9's docs/doperpowers/plans/2026-12-06-task-board-b9-linked-files.md, §48 and §49; from version 12, the
composite's D4 and X1 to X3 themselves, for the hosted store's H6, this repository's #723).
MAWS's children pin a copy.

Every store, every `after`, every verdict, every reader's answer and every text here is written by hand from the
composite and the execution document, never computed by sminos_tasks or any command: the set is what the commands
are held to, not their output (the house rule of sheet-contract.gen.py and dx4-jobs.gen.py). What the generator
does compute is bookkeeping a hand would only get wrong: a line's digest, a file's SHA-256 (the set's own files', and
a fixture file's id and size, from its bytes written here), the manifest. It is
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
SET_VERSION = 12         # the set's publication (README, "Versions"); the store's own version stays 1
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
    """`applied[key].digest`: the SHA-256 of the line as canonical JSON (keys sorted, compact, UTF-8), without its
    `press` (version 12)."""
    return sha(json.dumps({k: v for k, v in line.items() if k != "press"}, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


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
T_SET = {"type": "integer", "minimum": 7}      # the set a reader implements: this one, or a later
T_STR = {"type": "string"}
NULL = {"type": "null"}
STATES = ["open", "done", "declined", "withdrawn"]
CLASSES = ["blocking", "needed", "optional"]
TOLD = ["now", "wake", "next-start", "ended", "maws"]
ACTS = ["done", "decline", "comment", "seen", "shown", "tell", "reopen", "defer", "undefer", "dismiss"]
WHY_NONE = ["not-addressable", "no-writer", "log-refused"]
KINDS = ["image/png", "image/jpeg", "image/gif", "image/webp", "video/quicktime", "video/mp4", "video/webm"]
LINKED_KINDS = KINDS + ["text/plain", "application/octet-stream"]     # version 11: a linked copy's
EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp",
              "video/quicktime": "mov", "video/mp4": "mp4", "video/webm": "webm"}
# A file's name (B7's Y5): 1 to 100 code points, no / or \, no control character, not . or .. (a lone surrogate is
# the door's to refuse, as in a text).
T_NAME = {"type": "string", "minLength": 1, "maxLength": 100,
          "pattern": "^(?!\\.\\.?$)[^/\\\\\\x00-\\x1f\\x7f-\\x9f]+$"}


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
# Version 12 (H6): when an act was pressed. On a line and in a reader's answer exactly `at`; in the store beside the `at`
# of each record the act made, absent where the line said nothing.
PRESS = obj({"at": ref("time")}, ["at"])
STORED_PRESS = open_obj({"at": ref("time")}, ["at"])
READER_PRESS = one_of(PRESS, NULL)
ASKER = open_obj({"thread": one_of(ref("uuid"), NULL), "session": ref("uuid"), "alias": one_of(T_STR, NULL),
                  "agent": one_of(ref("agent"), NULL)}, ["thread", "session", "alias", "agent"])
BY_AGENT = open_obj({"session": ref("uuid"), "alias": one_of(T_STR, NULL), "agent": one_of(ref("agent"), NULL)},
                    ["session", "alias", "agent"])
# Version 7: a file's record, on a task (at most 20), an agent's comment and an outcome (at most 8 each); the member
# absent or non-empty in the store, always given by a reader. A human's comment with files and no words keeps a
# text of the board's own, marked `wordless` (Y13): a comment's text is never empty.
FILE = open_obj({"id": T_SHA, "name": T_NAME, "kind": {"type": "string", "enum": KINDS}, "bytes": T_INT0},
                ["id", "name", "kind", "bytes"])
FILES8 = arr(ref("file"), minItems=1, maxItems=8)
# Version 11 (B9's §48): a linked copy's record, on a task (at most 20) and an agent's comment (at most 8); the member
# absent or non-empty in the store, always given by a reader (a human's comment `[]`). A linked copy is no file: its
# kinds are the seven and text and other, and no `files` list names it.
LINK = open_obj({"path": {"type": "string", "minLength": 1, "maxLength": 1024,
                          "pattern": "^[^\\x00-\\x1f\\x7f-\\x9f]+$"},
                 "id": T_SHA, "kind": {"type": "string", "enum": LINKED_KINDS}, "bytes": T_INT0, "at": ref("time")},
                ["path", "id", "kind", "bytes", "at"])
COMMENT_PROPS = {"n": T_INT1, "seq": T_INT1, "by": one_of({"type": "string", "const": "human"}, BY_AGENT),
                 "at": ref("time"), "text": {"type": "string", "minLength": 1, "maxLength": 10000},
                 "outcome": one_of(ref("outcomeKey"), NULL), "files": FILES8,
                 "wordless": {"type": "boolean", "const": True},
                 "links": arr(ref("link"), minItems=1, maxItems=8), "press": STORED_PRESS}
COMMENT_REQ = ["n", "seq", "by", "at", "text", "outcome"]
COMMENT = open_obj(COMMENT_PROPS, COMMENT_REQ)
READER_COMMENT = open_obj(dict(COMMENT_PROPS, files=arr(ref("file"), maxItems=8), links=arr(ref("link"), maxItems=8),
                               press=READER_PRESS), COMMENT_REQ + ["files", "links", "press"])
# Version 9 (B8's §43): who closed a task. A closer is a session, as a session's done or reopen records it; a closing
# with no `by` is the human's. A dismissal is a done's closing marked `dismissed`, its note the human's.
CLOSER = open_obj({"thread": one_of(ref("uuid"), NULL), "session": ref("uuid"), "alias": one_of(T_STR, NULL),
                   "project": one_of(T_STR, NULL)}, ["thread", "session", "alias", "project"])
CLOSED = open_obj({"how": {"type": "string", "enum": ["done", "declined", "withdrawn"]}, "seq": T_INT1,
                   "at": ref("time"), "text": {"type": "string", "maxLength": 10000}, "by": ref("closer"),
                   "dismissed": {"type": "boolean", "const": True}, "press": STORED_PRESS},
                  ["how", "seq", "at", "text"])
# A reader's entry of `closings` (closing_entry): a dismissal, or a session's done, and nothing else of it.
CLOSING_HEAD = {"how": {"type": "string", "const": "done"}, "seq": T_INT1, "at": ref("time"),
                "text": {"type": "string", "maxLength": 10000}}
READER_CLOSING = one_of(
    obj(dict(CLOSING_HEAD, dismissed={"type": "boolean", "const": True}, press=PRESS), ["how", "seq", "at", "text", "dismissed"]),
    obj(dict(CLOSING_HEAD, by=ref("closer")), ["how", "seq", "at", "text", "by"]))
SEND = one_of(
    NULL,
    open_obj({"state": {"type": "string", "const": "due"}, "since": ref("time"), "seq": T_INT1}, ["state", "since"]),
    open_obj({"state": {"type": "string", "const": "sent"}, "how": {"type": "string", "enum": ["tell", "notice"]},
              "at": ref("time"), "session": ref("uuid"), "agent": one_of(T_STR, NULL), "liveOnly": {"type": "boolean"},
              "project": one_of(T_STR, NULL), "answer": T_STR,
              # Version 10 (B10's T1): the event of the project's log a notice is, where sminos gave it a sequence.
              "event": open_obj({"writer": T_STR, "seq": T_INT1}, ["writer", "seq"])},
             ["state", "how", "at", "session", "agent", "liveOnly", "project", "answer"]),
    open_obj({"state": {"type": "string", "const": "none"}, "at": ref("time"),
              "why": {"type": "string", "enum": WHY_NONE}}, ["state", "at", "why"]))
SHOWN = one_of(NULL, open_obj({"at": ref("time"), "session": ref("uuid")}, ["at", "session"]))
OUTCOME_PROPS = {"key": ref("outcomeKey"), "seq": T_INT1,
                 "kind": {"type": "string", "enum": ["done", "declined", "comment"]}, "at": ref("time"),
                 "revision": T_INT1, "text": {"type": "string", "maxLength": 10000}, "wake": {"type": "boolean"},
                 "shown": SHOWN, "send": ref("send"), "endedLine": one_of(ref("time"), NULL),
                 "retold": one_of(ref("time"), NULL), "form": T_INT1, "files": FILES8,
                 # Version 8: a deferral's outcome says so by its own `deferred`, its kind a comment's (B8's L2).
                 "deferred": one_of(open_obj({"until": one_of(T_DATE, NULL)}, ["until"]), NULL),
                 # Version 9: the session that made it, another session's done (form 5) or reopen (form 6).
                 "by": one_of(ref("closer"), NULL), "press": STORED_PRESS}
OUTCOME_REQ = ["key", "seq", "kind", "at", "revision", "text", "wake", "shown", "send", "endedLine"]
# `retold` only once set, `form` (version 6) only from a door that writes it: a store of an earlier sminos lacks both
OUTCOME = open_obj(OUTCOME_PROPS, OUTCOME_REQ)
# Version 10 (B10's §53): what became of a sent notice, judged at the read and never stored; null where nothing was
# sent as a notice, or where this machine cannot judge it.
DELIVERY_STATES = ["delivered", "woken", "owed", "not-delivered", "unknown"]
DELIVERY = one_of(NULL, obj({"state": {"type": "string", "enum": DELIVERY_STATES}, "at": one_of(ref("time"), NULL),
                             "answer": one_of(T_STR, NULL)}, ["state", "at", "answer"]))
READER_OUTCOME = open_obj(dict(OUTCOME_PROPS, files=arr(ref("file"), maxItems=8), delivery=DELIVERY,
                               press=READER_PRESS),
                          OUTCOME_REQ + ["retold", "form", "files", "deferred", "by", "delivery", "press"])   # always given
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
TASK_PROPS["files"] = arr(ref("file"), minItems=1, maxItems=20)     # version 7
# Version 8: the human's deferral, optional in the store; a reader gives the one that stands at the read, or null.
TASK_PROPS["deferred"] = one_of(ref("deferral"), NULL)
# Version 9: the closings that made no outcome (a session's own done, a dismissal), each as `closed` stood, oldest
# first; optional in the store, never changed by a reopen; a reader gives the entries that read, `[]` where none.
TASK_PROPS["closings"] = arr(ref("closed"))
TASK_PROPS["links"] = arr(ref("link"), minItems=1, maxItems=20)     # version 11
DEFERRAL = open_obj({"seq": T_INT1, "at": ref("time"), "until": one_of(T_DATE, NULL),
                     "text": {"type": "string", "maxLength": 10000}, "outcome": ref("outcomeKey"),
                     "press": STORED_PRESS}, ["seq", "at", "until", "text", "outcome"])
TASK = open_obj(TASK_PROPS, TASK_REQ)
REOPEN = open_obj({"seq": T_INT1, "at": ref("time"), "text": {"type": "string", "maxLength": 10000},
                   "was": ref("closed"), "press": STORED_PRESS}, ["seq", "at", "text", "was"])
TARGET = obj({"session": ref("uuid"), "thread": one_of(ref("uuid"), NULL), "project": one_of(T_STR, NULL),
              "project_name": one_of(T_STR, NULL),
              "state": {"type": "string", "enum": ["running", "stopped", "ended", "gone", "unknown"]},
              "runner": {"type": "string", "enum": ["terminal", "maws"]},
              "wake": one_of({"type": "string", "enum": ["woken", "held"]}, NULL), "why": T_STR,
              "via": {"type": "string", "enum": ["self", "cleared"]}},
             ["session", "thread", "project", "project_name", "state", "runner", "wake", "why", "via"])
READER_TASK = open_obj({**TASK_PROPS, "outcomes": arr(ref("readerOutcome")), "comments": arr(ref("readerComment")),
                        "files": arr(ref("file"), maxItems=20), "closings": arr(ref("readerClosing")),
                        "links": arr(ref("link"), maxItems=20),
                        "project_name": one_of(T_STR, NULL), "target": ref("target"), "updated": {"type": "boolean"}},
                       TASK_REQ + ["updatedAt", "reopens", "files", "deferred", "closings", "links", "project_name",
                                   "target", "updated"])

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
    verdict(["defer"], "applied",
            {**REOPENED_TRS, "outcome": ref("outcomeKey"), "told": {"type": "string", "enum": TOLD}},
            ["task", "revision", "state", "outcome", "told"]),
    verdict(["reopen", "undefer"], "applied", REOPENED_TRS, ["task", "revision", "state"]),
    verdict(["dismiss"], "applied", {**TRS, "state": {"type": "string", "const": "done"}}, ["task", "revision", "state"]),
    verdict(["reopen", "undefer"], "open", REOPENED_TRS, ["task", "revision", "state"]),
    verdict(["done", "decline"], "stale", TRS, ["task", "revision", "state"]),
    verdict(["defer", "undefer", "dismiss"], "stale", REOPENED_TRS, ["task", "revision", "state"]),
    verdict(["reopen"], "stale", {**TRS, "state": {"type": "string", "enum": CLOSED_STATES}},
            ["task", "revision", "state"]),
    verdict(["done", "decline", "comment"], "closed", TRS, ["task", "revision", "state"]),
    verdict(["defer", "undefer", "dismiss"], "closed", {**TRS, "state": {"type": "string", "enum": CLOSED_STATES}},
            ["task", "revision", "state"]),
    verdict(ACTS, "unknown", {"task": ref("taskId")}, ["task"]),
    verdict(ACTS, "refused", {"reason": {"type": "string", "enum": ["key-reused"]}}, ["reason"]),
    verdict(["tell"], "refused", {"reason": {"type": "string", "enum": ["not-target", "not-running", "not-addressable"]}}, ["reason"]),
    verdict(["reopen"], "refused", {"reason": {"type": "string", "enum": ["too-many-open"]}}, ["reason"]),
    verdict(["done", "decline", "comment"], "refused", {"reason": {"type": "string", "const": "file-missing"}},
            ["reason"]),
    verdict(["defer"], "refused", {"reason": {"type": "string", "const": "until-past"}}, ["reason"]))
# Version 12 (H6): what `sminos task kept` prints for a line, the verdict the door keeps for it or, where it keeps none
# under the line's key, a word that is no verdict of the door's.
KEPT = one_of(ref("verdict"), verdict(ACTS, "not-kept", {}, []))
APPLIED = open_obj({"task": ref("taskId"), "at": ref("time"), "digest": T_SHA, "verdict": ref("verdict")},
                   ["task", "at", "digest", "verdict"])
SUCCESSOR = open_obj({"session": ref("uuid"), "thread": one_of(ref("uuid"), NULL), "at": ref("time")},
                     ["session", "thread", "at"])
WAKE_CHOICE = one_of({"type": "boolean"}, NULL)
TEXT = {"type": "string", "maxLength": 10000}
SAID = {"type": "string", "minLength": 1, "maxLength": 10000}


def line(act, fields, optional=None):
    if act not in ("shown", "tell"):    # version 12: each of the human's lines may say when it was pressed
        optional = dict(optional or {}, press=PRESS)
    return obj({**HEAD, "act": {"type": "string", "const": act}, "task": ref("taskId"), **fields, **(optional or {})},
               ["v", "key", "act", "task"] + list(fields))


# Version 7: a done, a decline and a comment may name files the human staged, 1 to 8, each exactly an id and a name
# (B7's §29); their names distinct, which the subset cannot say (examples/rejected.json). A comment's text may be
# empty where it names files, and only there.
LINE_FILES = arr(obj({"id": T_SHA, "name": T_NAME}, ["id", "name"]), minItems=1, maxItems=8)
# Version 12 (H6): the deferral a defer or an undefer was drawn over, by its outcome's key, or null for none.
LINE_DEFERRAL = {"deferral": one_of(ref("outcomeKey"), NULL)}
LINE = one_of(
    line("done", {"revision": T_INT1, "text": TEXT, "wake": WAKE_CHOICE}, {"files": LINE_FILES}),
    line("decline", {"revision": T_INT1, "text": SAID, "wake": WAKE_CHOICE}, {"files": LINE_FILES}),
    line("comment", {"text": SAID, "wake": WAKE_CHOICE}),
    line("comment", {"text": TEXT, "wake": WAKE_CHOICE, "files": LINE_FILES}),
    line("seen", {"seq": T_INT0}),
    line("shown", {"session": ref("uuid"), "keys": arr(ref("outcomeKey"), minItems=1, maxItems=1000)}),
    line("tell", {"session": ref("uuid"), "keys": arr(ref("outcomeKey"), minItems=1, maxItems=1000)}),
    line("reopen", {"revision": T_INT1, "text": TEXT}),
    # Version 8 (B8's §38): the human's deferral, to a day or with no date (null), and its undoing.
    line("defer", {"revision": T_INT1, "text": TEXT, "until": one_of(T_DATE, NULL), "wake": WAKE_CHOICE},
         LINE_DEFERRAL),
    line("undefer", {}, LINE_DEFERRAL),
    # Version 9 (B8's §43): the human's dismissal, a done that tells nobody.
    line("dismiss", {"revision": T_INT1, "text": TEXT}))
WAITING_ROW = obj({"key": ref("outcomeKey"), "task": ref("taskId"), "state": {"type": "string", "enum": STATES},
                   "kind": {"type": "string", "enum": ["done", "declined", "comment"]}, "seq": T_INT1,
                   "at": ref("time"), "wake": {"type": "boolean"}, "shown": SHOWN, "send": ref("send"),
                   "retold": one_of(ref("time"), NULL), "form": T_INT1,
                   "deferred": one_of(obj({"until": one_of(T_DATE, NULL)}, ["until"]), NULL),
                   "by": one_of(ref("closer"), NULL), "press": READER_PRESS, "target": ref("target")},
                  ["key", "task", "state", "kind", "seq", "at", "wake", "shown", "send", "retold", "form", "deferred",
                   "by", "press", "target"])

DEFS = {"time": T_TIME, "uuid": T_UUID, "taskId": T_TASK, "outcomeKey": T_OKEY, "agent": AGENT, "asker": ASKER,
        "comment": COMMENT, "closed": CLOSED, "send": SEND, "outcome": OUTCOME, "task": TASK, "verdict": VERDICT,
        "target": TARGET, "readerTask": READER_TASK,
        "readerOutcome": READER_OUTCOME, "reopen": REOPEN, "file": FILE, "readerComment": READER_COMMENT,
        "deferral": DEFERRAL, "closer": CLOSER, "readerClosing": READER_CLOSING, "link": LINK}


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
KEPT_SCHEMA = schema("One line sminos task kept prints (version 12)", KEPT, [])
STAGE_SCHEMA = schema("sminos task stage (B7's §29): the file copied into the store",
                      obj({"v": V1, "set": T_SET, "file": obj({"id": T_SHA, "kind": {"type": "string", "enum": KINDS},
                                                               "bytes": T_INT0}, ["id", "kind", "bytes"])},
                          ["v", "set", "file"]), [])
WAITING_SCHEMA = schema("sminos task waiting --json (X3; §3)",
                        obj({"v": V1, "set": T_SET, "seq": T_INT0, "waiting": arr(WAITING_ROW)},
                            ["v", "set", "seq", "waiting"]),
                        ["target", "send", "outcomeKey", "taskId", "time", "closer"])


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
         threads=None, records=None, world=None, held=(), held_after=None, src=None, stdin_file=None):
    """One step: `before` and `after` are a $SMINOS_HOME each (`tasks/state.json`, and the thread records and
    session records the step reads, which no step changes); None for no store. `world`: what the replay stands in
    for sminos beyond the home (README, "Reading the fixtures"), None for nothing. Version 7: `held` the files under
    the `before` home's `tasks/files/` and `held_after` the `after`'s (the same where not given), each a fixture
    file (fx); `src` the files of the directory the command runs in (`cwd`, `src/`), by name; `stdin_file` the bytes
    of the command's standard input (`stdinFile`), `stdin` then null."""
    CASES.append(name)
    base = "fixtures/%s/" % name
    c = {"name": name, "covers": covers, "now": now, "session": session, "argv": argv, "stdin": stdin,
         "world": world, "exit": exit_, "stdout": stdout, "stderr": stderr}
    if src is not None:
        c["cwd"] = "src"
        for n, f in sorted(src.items()):
            put(base + "src/" + n, f["data"])
    if stdin_file is not None:
        c["stdinFile"] = "stdin.bin"
        put(base + "stdin.bin", stdin_file["data"])
    put(base + "case.json", dump(c))
    for side, fs in (("before", held), ("after", held if held_after is None else held_after)):
        for f in fs:
            put(base + side + "/tasks/files/" + f["stored"], f["data"])
    for side, st in (("before", before), ("after", after)):
        if st is not None:
            put(base + side + "/tasks/state.json", dump(st))
        for t in threads or ():
            put(base + side + "/threads/%s.json" % t["thread"], dump(t))
        for sid_, rec in sorted((records or {}).items()):
            put(base + side + "/session-records/%s.json" % sid_, dump(rec))


def act(line_):
    return ["task", "act"], jline(line_) + "\n"


SIGNATURES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff\xe0",
              "video/quicktime": b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00",
              "video/mp4": b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00"}


def fx(kind, label):
    """A fixture's file: its kind's signature and a few bytes more, never a picture of anything; its id the SHA-256
    of those bytes, its name in the store the id and its kind's extension."""
    data = SIGNATURES[kind] + b"\x00 fixture: " + label.encode()
    return {"kind": kind, "data": data, "id": sha(data), "stored": "%s.%s" % (sha(data), EXTENSIONS[kind])}


def rec(f, name):
    """A file's record, as a task, a comment or an outcome holds it."""
    return {"id": f["id"], "name": name, "kind": f["kind"], "bytes": len(f["data"])}


def named(f, name):
    """A file as the door's line names it."""
    return {"id": f["id"], "name": name}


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
            "shown": {"at": at(2), "session": S3}, "send": None, "retold": None, "form": 1, "deferred": None, "by": None, "press": None,
            "target": {"session": S3, "thread": None, "project": None, "state": "gone", "runner": "maws",
                       "wake": None, "why": "", "via": "self", "project_name": None}}
case("waiting-owed-after-shown", "waiting --json after a launch's start hook marked two acts shown and its deliverer "
     "was cut off before its tell: the one whose act asked for a wake and was sent nothing is still owed a telling and "
     "listed, its row's shown set; the no-wake one is not", at(3), ["task", "waiting", "--json"], CUT_OFF, CUT_OFF,
     jline({"v": 1, "set": SET_VERSION, "seq": 5, "waiting": [OWED_ROW]}) + "\n", records=MAWS_REC)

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


# ------------------------------------------------------------------ files (version 7; B7's §29 and §30)

CONSOLE, CONSOLE2 = fx("image/png", "the console"), fx("image/png", "the console, after step 2")
RUN, PROOF, CLIP = fx("video/mp4", "the run"), fx("image/png", "the proof"), fx("video/quicktime", "the clip")
# t1 as an assign with two files writes it, from a version 7 store on.
T1_F = wrote(task("t1", "blocking", TITLE1, 1, at(0), body=BODY1,
                  files=[rec(CONSOLE, "console.png"), rec(RUN, "run.mp4")]), at(0))
A1F = store(1, 2, [T1_F])
HELD = [CONSOLE, RUN]

case("assign-with-files", "an assign with two files, each copied into tasks/files/ under its SHA-256 and its kind's "
     "extension, and recorded on the task by the name it was attached under (the path's last part), its kind read "
     "from its bytes and its size", at(1),
     ["task", "assign", "--class", "needed", "--title", TITLE2, "--attach", "console.png", "--attach", "run.mp4"],
     A1, store(2, 3, [T1_NEW, wrote(task("t2", "needed", TITLE2, 2, at(1),
                                         files=[rec(CONSOLE, "console.png"), rec(RUN, "run.mp4")]), at(1))]),
     't2 needed "Rotate the signing key"\n', session=S1, held_after=HELD,
     src={"console.png": CONSOLE, "run.mp4": RUN})

case("revise-files", "a revise that attaches a file under a name the task holds, which replaces that record in its "
     "place, and detaches another (detached first, then attached): revision + 1, agentSeq, updatedAt; the copies "
     "stay in tasks/files/ until the hourly duty removes what no task names", at(1),
     ["task", "revise", "t1", "--attach", "console.png", "--detach", "run.mp4"], A1F,
     store(2, 2, [dict(T1_F, revision=2, agentSeq=2, updatedAt=at(1), files=[rec(CONSOLE2, "console.png")])]),
     "t1 revision 2\n", session=S1, held=HELD, held_after=HELD + [CONSOLE2], src={"console.png": CONSOLE2})

case("comment-with-a-file", "an agent's comment with a file: the file's record on the comment; bytes the store "
     "holds already are not copied twice", at(1),
     ["task", "comment", "t1", "the page after step 2", "--attach", "console.png"], A1F,
     store(2, 2, [dict(T1_F, agentSeq=2, updatedAt=at(1), comments=[
         {"n": 1, "seq": 2, "by": {"session": S1, "alias": None, "agent": None}, "at": at(1),
          "text": "the page after step 2", "outcome": None, "files": [rec(CONSOLE, "console.png")]}])]),
     "t1 comment 1\n", session=S1, held=HELD, src={"console.png": CONSOLE})

case("stage", "sminos task stage: the bytes on standard input copied into tasks/files/ and the file's id, kind and "
     "size printed; it changes no task and makes no store", at(1), ["task", "stage"], None, None,
     jline({"v": 1, "set": SET_VERSION, "file": {"id": PROOF["id"], "kind": "image/png",
                                                 "bytes": len(PROOF["data"])}}) + "\n",
     held_after=[PROOF], stdin_file=PROOF)

F_DONE_LINE = {"v": 1, "key": key(70), "act": "done", "task": "t1", "revision": 1, "text": "rotated", "wake": None,
               "files": [named(PROOF, "proof.png")]}
F_DONE_V = {"v": 1, "key": key(70), "act": "done", "verdict": "applied", "task": "t1", "revision": 1,
            "state": "done", "outcome": "t1.1", "told": "next-start"}
F_DONE_O = dict(outcome("t1.1", 2, "done", at(2), 1, "rotated", True, form=3), files=[rec(PROOF, "proof.png")])
F_DONE = store(2, 2, [dict(T1_F, state="done", acts=1, updatedAt=at(2),
                           closed={"how": "done", "seq": 2, "at": at(2), "text": "rotated"}, outcomes=[F_DONE_O])],
               applied=applied(F_DONE_LINE, "t1", at(2), F_DONE_V))
argv, stdin = act(F_DONE_LINE)
case("done-with-a-staged-file", "a done whose line names a file staged before it: found in the store in the act's "
     "own step, its record (the name the line gives, the kind and size read from the copy) on the outcome, marked "
     "form 3", at(2), argv, A1F, F_DONE, jline(F_DONE_V) + "\n", stdin=stdin, held=HELD + [PROOF])

argv, stdin = act(F_DONE_LINE)
case("same-line-twice-with-files", "the same line with files again under its key: the first verdict, and nothing "
     "changes", at(3), argv, F_DONE, F_DONE, jline(F_DONE_V) + "\n", stdin=stdin, held=HELD + [PROOF])

F_MISSING_LINE = dict(F_DONE_LINE, key=key(71))
F_MISSING_V = {"v": 1, "key": key(71), "act": "done", "verdict": "refused", "reason": "file-missing"}
argv, stdin = act(F_MISSING_LINE)
case("file-missing", "a done naming a file the store does not hold (a staging more than a day old, swept): refused, "
     "file-missing, kept by its key as any first verdict; the task is untouched", at(2), argv, A1F,
     store(2, 2, [T1_F], applied=applied(F_MISSING_LINE, "t1", at(2), F_MISSING_V)),
     jline(F_MISSING_V) + "\n", stdin=stdin, held=HELD)


def human_comment(n, text, entry_text, wordless=False):
    line_ = {"v": 1, "key": key(n), "act": "comment", "task": "t1", "text": text, "wake": None,
             "files": [named(PROOF, "shot.png")]}
    v = {"v": 1, "key": key(n), "act": "comment", "verdict": "applied", "task": "t1", "revision": 1,
         "state": "open", "outcome": "t1.1", "told": "next-start"}
    entry = {"n": 1, "seq": 2, "by": "human", "at": at(2), "text": entry_text, "outcome": "t1.1"}
    if wordless:
        entry["wordless"] = True
    o = dict(outcome("t1.1", 2, "comment", at(2), 1, text, True, form=3), files=[rec(PROOF, "shot.png")])
    after = store(2, 2, [dict(T1_F, acts=1, updatedAt=at(2), comments=[entry], outcomes=[o])],
                  applied=applied(line_, "t1", at(2), v))
    return line_, v, after


F_COMMENT_LINE, F_COMMENT_V, F_COMMENTED = human_comment(72, "this is what I see", "this is what I see")
argv, stdin = act(F_COMMENT_LINE)
case("comment-by-the-human-with-a-file", "the human's comment with words and a file: the comment as it was, the "
     "file on its outcome, form 3", at(2), argv, A1F, F_COMMENTED, jline(F_COMMENT_V) + "\n", stdin=stdin,
     held=HELD + [PROOF])

F_WORDLESS_LINE, F_WORDLESS_V, F_WORDLESS = human_comment(73, "", "(1 file)", wordless=True)
argv, stdin = act(F_WORDLESS_LINE)
case("comment-by-the-human-wordless", "the human's comment with a file and no words: applied; the comment is stored "
     "with the board's own text, (1 file), marked wordless, for a reader that reads a comment's text as never empty; "
     "its outcome's text is empty, so no notice quotes it", at(2), argv, A1F, F_WORDLESS,
     jline(F_WORDLESS_V) + "\n", stdin=stdin, held=HELD + [PROOF])

# A tell of an outcome with files, made by a door of version 7: its notice is the third form.
CLIP_LINE = dict(MD_LINE, key=key(74), text=NOTE1, files=[named(CLIP, "proof.mov")])
CLIP_VERDICT = dict(MD_VERDICT, key=key(74))
M_T1_DONE7 = dict(M_T1, state="done", acts=1, closed={"how": "done", "seq": 3, "at": at(1), "text": NOTE1},
                  outcomes=[dict(outcome("t1.1", 3, "done", at(1), 1, NOTE1, True, form=3),
                                 files=[rec(CLIP, "proof.mov")])], updatedAt=at(1))
M_DONE7 = store(3, 3, [M_T1_DONE7, M_T2], applied=applied(CLIP_LINE, "t1", at(1), CLIP_VERDICT))
TELL11, TELL11_VERDICT = tell_line(75), tell_verdict(75, ["t1.1"])
T1_TOLD7 = copy.deepcopy(M_T1_DONE7)
T1_TOLD7["outcomes"][0].update(send=SENT_NOTICE, retold=at(2))
NOTICE_T1_V3 = ('[tasks v3] The human marked t1 done, a task you assigned: "logged in with account B". They '
                'attached 1 file. The task whole: sminos task show t1')
argv, stdin = act(TELL11)
case("tell-form-3", "a tell of an outcome with files (form 3): the notice is the third form, the human's words and "
     "how many files they attached, none named", at(2), argv, M_DONE7,
     store(5, 3, [T1_TOLD7, M_T2], applied={**M_DONE7["applied"], **applied(TELL11, "t1", at(2), TELL11_VERDICT)}),
     jline(TELL11_VERDICT) + "\n", stdin=stdin, records=MAWS_REC, held=[CLIP],
     world=dict(RUNNING, notices=[{"session": S3, "project": PROJECT, "text": NOTICE_T1_V3, "liveOnly": False,
                                   "answer": "sent"}]))


# ------------------------------------------------------------------ deferring (version 8; B8's §38 and §39)

# A deferral that is to stand names a day in 2099; one whose day has come names one before the fixture's clock, so
# the set reads alike in every zone and on a real clock for as long as it is pinned (§38, "The days the set names").
LATER, LATER2, PAST = "2099-12-10", "2099-12-24", "2026-11-20"
NOTE_D, NOTE_D2 = "after the release", "after the holidays"


def deferral(key_, seq, at_, revision, text, wake, until, send=None, shown=None):
    """A deferral's outcome (B8's L2): a comment's kind, `form` 4, and its own `deferred` holding the day it named."""
    return dict(outcome(key_, seq, "comment", at_, revision, text, wake, shown=shown, send=send, form=4),
                deferred={"until": until})


def deferred_rec(seq, at_, until, text, okey):
    """A task's `deferred`: the step's seq and time, the day or null, the note, the key of its outcome."""
    return {"seq": seq, "at": at_, "until": until, "text": text, "outcome": okey}


def defer_line(n, task_, revision, text="", until=LATER, wake=None):
    return {"v": 1, "key": key(n), "act": "defer", "task": task_, "revision": revision, "text": text,
            "until": until, "wake": wake}


def undefer_line(n, task_):
    return {"v": 1, "key": key(n), "act": "undefer", "task": task_}


def defer_verdict(n, verdict_, act_="defer", **f):
    return {"v": 1, "key": key(n), "act": act_, "verdict": verdict_, **f}


# Both tasks asked from the thread T1, whose session S1 no process holds: a stopped target, a member of PROJECT.
DF_T1 = wrote(task("t1", "blocking", TITLE1, 1, at(0), body=BODY1, askers=[asker(thread=T1)]), at(0))
DF_T2 = wrote(task("t2", "needed", TITLE2, 2, at(1), due="2027-01-05", tags=["keys"], askers=[asker(thread=T1)]),
              at(1))
DF = store(2, 3, [DF_T1, DF_T2])
STOPPED = {"running": [], "members": {S1: {"project": PROJECT, "alias": "alpha"}}, "notices": []}


def deferred_task(t, seq, at_, until, text, wake=False, send=None):
    """The open task `t` as a `defer` applied in the step `seq` leaves it: one more act, the deferral's outcome,
    its record, its time; nothing else of it touched."""
    t = copy.deepcopy(t)
    t["acts"] += 1
    okey = "%s.%d" % (t["id"], t["acts"])
    t["outcomes"].append(deferral(okey, seq, at_, t["revision"], text, wake, until, send=send))
    t.update(deferred=deferred_rec(seq, at_, until, text, okey), updatedAt=at_)
    return t


DEF1 = defer_line(80, "t2", 1, NOTE_D)
DEF1_V = defer_verdict(80, "applied", task="t2", revision=1, state="open", outcome="t2.1", told="next-start")
DF_T2_DEF = deferred_task(DF_T2, 3, at(2), LATER, NOTE_D)
DEFERRED = store(3, 3, [DF_T1, DF_T2_DEF], applied=applied(DEF1, "t2", at(2), DEF1_V))
argv, stdin = act(DEF1)
case("defer-to-a-day", "the human defers a needed task to a day with a note, its asker stopped: applied; the task "
     "stays open at its revision and carries the deferral; its outcome has a comment's kind, form 4 and its own "
     "deferred, and no comment entry is written; its wake false, so the stopped asker reads it at its next start",
     at(2), argv, DF, DEFERRED, jline(DEF1_V) + "\n", stdin=stdin, threads=[TH1], world=STOPPED)

DEF2 = defer_line(81, "t2", 1, until=None)
DEF2_V = defer_verdict(81, "applied", task="t2", revision=1, state="open", outcome="t2.1", told="next-start")
argv, stdin = act(DEF2)
case("defer-no-date", "a deferral with no date and no note: until null, the note empty", at(2), argv, DF,
     store(3, 3, [DF_T1, deferred_task(DF_T2, 3, at(2), None, "")], applied=applied(DEF2, "t2", at(2), DEF2_V)),
     jline(DEF2_V) + "\n", stdin=stdin, threads=[TH1], world=STOPPED)

DEF3 = defer_line(82, "t1", 1)
DEF3_V = defer_verdict(82, "applied", task="t1", revision=1, state="open", outcome="t1.1", told="next-start")
argv, stdin = act(DEF3)
case("defer-blocking-wake-null", "a deferral of a blocking task whose line leaves the wake to the board: the "
     "outcome's wake is false, never the class's, so its stopped asker (a member of a project) is told next-start "
     "where a done's would be wake", at(2), argv, DF,
     store(3, 3, [deferred_task(DF_T1, 3, at(2), LATER, ""), DF_T2], applied=applied(DEF3, "t1", at(2), DEF3_V)),
     jline(DEF3_V) + "\n", stdin=stdin, threads=[TH1], world=STOPPED)

NOTE_Q = "not this quarter"
DEF4 = defer_line(83, "t2", 1, NOTE_Q, wake=True)
DEF4_V = defer_verdict(83, "applied", task="t2", revision=1, state="open", outcome="t2.1", told="maws")
M_T2_DEF = deferred_task(M_T2, 3, at(1), LATER, NOTE_Q, wake=True)
M_DEFERRED = store(3, 3, [M_T1, M_T2_DEF], applied=applied(DEF4, "t2", at(1), DEF4_V))
argv, stdin = act(DEF4)
case("defer-wake-maws", "a deferral whose line asks for the wake, its asker a session MAWS runs whose process is "
     "gone: the outcome's wake true, told maws, nothing sent", at(1), argv, M_OPEN, M_DEFERRED,
     jline(DEF4_V) + "\n", stdin=stdin, records=MAWS_REC)

DEF5 = defer_line(84, "t2", 1, NOTE_D2, until=LATER2)
DEF5_V = defer_verdict(84, "applied", task="t2", revision=1, state="open", outcome="t2.2", told="next-start")
argv, stdin = act(DEF5)
case("defer-again", "a deferral of a task already deferred, to another day: the record is the second's, a second "
     "outcome is made, and the first outcome is as it was", at(3), argv, DEFERRED,
     store(4, 3, [DF_T1, deferred_task(DF_T2_DEF, 4, at(3), LATER2, NOTE_D2)],
           applied={**DEFERRED["applied"], **applied(DEF5, "t2", at(3), DEF5_V)}),
     jline(DEF5_V) + "\n", stdin=stdin, threads=[TH1], world=STOPPED)

argv, stdin = act(DEF1)
case("defer-same-line-twice", "the same deferral again under its key: the first verdict, and nothing changes", at(3),
     argv, DEFERRED, DEFERRED, jline(DEF1_V) + "\n", stdin=stdin, threads=[TH1])

for n, name, covers, line_, before, v in (
        (85, "defer-stale", "a deferral naming a revision the task is not at: stale, with its revision and state",
         defer_line(85, "t1", 2), DF, defer_verdict(85, "stale", task="t1", revision=1, state="open")),
        (86, "defer-closed", "a deferral of a task no longer open: closed, with its revision and state",
         defer_line(86, "t1", 2), DONE6, defer_verdict(86, "closed", task="t1", revision=2, state="done")),
        (87, "defer-unknown", "a deferral of an id the store does not hold: unknown", defer_line(87, "t9", 1), DF,
         defer_verdict(87, "unknown", task="t9")),
        (88, "defer-until-past", "a deferral whose day is not after the machine's date: refused, until-past, kept by "
         "its key as any first verdict (whether a day has come depends on when the line is applied)",
         defer_line(88, "t1", 1, until="2026-11-26"), DF, defer_verdict(88, "refused", reason="until-past")),
        (89, "undefer-closed", "an undefer of a task no longer open: closed", undefer_line(89, "t1"), DONE6,
         defer_verdict(89, "closed", "undefer", task="t1", revision=2, state="done"))):
    argv, stdin = act(line_)
    case(name, covers + "; nothing changes but the kept verdict", at(3), argv, before,
         store(before["seq"] + 1, before["nextId"], list(before["tasks"].values()),
               applied={**before["applied"], **applied(line_, line_["task"], at(3), v)}),
         jline(v) + "\n", stdin=stdin)

UNDEF = undefer_line(90, "t2")
UNDEF_V = defer_verdict(90, "applied", "undefer", task="t2", revision=1, state="open")
argv, stdin = act(UNDEF)
case("undefer", "an undefer of a deferred task: deferred null and the step's time its last change, and nothing "
     "else: no outcome, nothing due, nobody told; the deferral's outcome is as it was", at(3), argv, DEFERRED,
     store(4, 3, [DF_T1, dict(DF_T2_DEF, deferred=None, updatedAt=at(3))],
           applied={**DEFERRED["applied"], **applied(UNDEF, "t2", at(3), UNDEF_V)}),
     jline(UNDEF_V) + "\n", stdin=stdin, threads=[TH1])

UNDEF_OPEN = undefer_line(91, "t1")
UNDEF_OPEN_V = defer_verdict(91, "open", "undefer", task="t1", revision=1, state="open")
argv, stdin = act(UNDEF_OPEN)
case("undefer-never-deferred", "an undefer of an open task never deferred: open, the reopen's word for already "
     "there; nothing changes but the kept verdict", at(3), argv, DF,
     store(3, 3, [DF_T1, DF_T2], applied=applied(UNDEF_OPEN, "t1", at(3), UNDEF_OPEN_V)),
     jline(UNDEF_OPEN_V) + "\n", stdin=stdin)

# t1, assigned weeks before the fixture's clock, deferred until a day before it: the day has come, its record stored.
LONG_AGO, EARLIER = "2026-11-01T09:00:00.000Z", "2026-11-10T09:00:00.000Z"
DEF_EARLY = defer_line(92, "t1", 1, until=PAST)
DEF_EARLY_V = defer_verdict(92, "applied", task="t1", revision=1, state="open", outcome="t1.1", told="next-start")
CAME_T1 = deferred_task(wrote(task("t1", "needed", TITLE1, 1, LONG_AGO), LONG_AGO), 2, EARLIER, PAST, "")
CAME = store(2, 2, [CAME_T1], applied=applied(DEF_EARLY, "t1", EARLIER, DEF_EARLY_V))
UNDEF_CAME = undefer_line(93, "t1")
UNDEF_CAME_V = defer_verdict(93, "open", "undefer", task="t1", revision=1, state="open")
argv, stdin = act(UNDEF_CAME)
case("undefer-day-come", "an undefer of a task whose deferral's day has come: the deferral no longer stands, so open; "
     "the record stays in the store, nothing written when the day came, nothing now but the kept verdict", at(3),
     argv, CAME, store(3, 2, [CAME_T1], applied={**CAME["applied"], **applied(UNDEF_CAME, "t1", at(3), UNDEF_CAME_V)}),
     jline(UNDEF_CAME_V) + "\n", stdin=stdin)

DD_LINE = {"v": 1, "key": key(94), "act": "done", "task": "t2", "revision": 1, "text": "rotated", "wake": None}
DD_V = {"v": 1, "key": key(94), "act": "done", "verdict": "applied", "task": "t2", "revision": 1, "state": "done",
        "outcome": "t2.2", "told": "next-start"}
DF_T2_DONE = copy.deepcopy(DF_T2_DEF)
DF_T2_DONE.update(state="done", acts=2, deferred=None, updatedAt=at(3),
                  closed={"how": "done", "seq": 4, "at": at(3), "text": "rotated"})
DF_T2_DONE["outcomes"].append(outcome("t2.2", 4, "done", at(3), 1, "rotated", False, form=2))
argv, stdin = act(DD_LINE)
case("done-on-a-deferred", "a done on a deferred task: closed as from the open tasks, and its deferral ended in the "
     "same step (deferred null)", at(3), argv, DEFERRED,
     store(4, 3, [DF_T1, DF_T2_DONE], applied={**DEFERRED["applied"], **applied(DD_LINE, "t2", at(3), DD_V)}),
     jline(DD_V) + "\n", stdin=stdin, threads=[TH1], world=STOPPED)

# A tell of a deferral's outcome, made by a door of version 8: its notice is the fourth form.
TELL12, TELL12_VERDICT = tell_line(95, keys=["t2.1"], task_="t2"), tell_verdict(95, ["t2.1"], "t2", "open")
M_T2_TOLD = copy.deepcopy(M_T2_DEF)
M_T2_TOLD["outcomes"][0].update(send=SENT_NOTICE, retold=at(2))
NOTICE_T2_V4 = ('[tasks v4] The human deferred t2 until 2099-12-10, a task you assigned: "not this quarter". It '
                'stays open. The task whole: sminos task show t2')
argv, stdin = act(TELL12)
case("tell-form-4", "a tell of a deferral's outcome (form 4), its act having asked for the wake: the notice is the "
     "fourth form, the day in its word, the human's words, and that the task stays open", at(2), argv, M_DEFERRED,
     store(5, 3, [M_T1, M_T2_TOLD], applied={**M_DEFERRED["applied"], **applied(TELL12, "t2", at(2), TELL12_VERDICT)}),
     jline(TELL12_VERDICT) + "\n", stdin=stdin, records=MAWS_REC,
     world=dict(RUNNING, notices=[{"session": S3, "project": PROJECT, "text": NOTICE_T2_V4, "liveOnly": False,
                                   "answer": "sent"}]))

DEF_CLI = defer_line(96, "t1", 1, NOTE_D)
DEF_CLI_V = defer_verdict(96, "applied", task="t1", revision=1, state="open", outcome="t1.1", told="next-start")
DF_CLI = store(3, 3, [deferred_task(DF_T1, 3, at(2), LATER, NOTE_D), DF_T2],
               applied=applied(DEF_CLI, "t1", at(2), DEF_CLI_V))
case("defer-from-a-terminal", "sminos task defer from a terminal that is no session: the door's defer line made for "
     "the human, its key printed on standard error first", at(2),
     ["task", "defer", "t1@1", "--until", LATER, "--note", NOTE_D, "--key", key(96)], DF, DF_CLI,
     jline(DEF_CLI_V) + "\n", stderr="key %s\n" % key(96), threads=[TH1], world=STOPPED)

UNDEF_CLI = undefer_line(97, "t1")
UNDEF_CLI_V = defer_verdict(97, "applied", "undefer", task="t1", revision=1, state="open")
DF_CLI_T1 = dict(DF_CLI["tasks"]["t1"], deferred=None, updatedAt=at(3))
case("undefer-from-a-terminal", "sminos task undefer from a terminal that is no session: the door's undefer line "
     "made for the human, its key printed on standard error first", at(3),
     ["task", "undefer", "t1", "--key", key(97)], DF_CLI,
     store(4, 3, [DF_CLI_T1, DF_T2], applied={**DF_CLI["applied"], **applied(UNDEF_CLI, "t1", at(3), UNDEF_CLI_V)}),
     jline(UNDEF_CLI_V) + "\n", stderr="key %s\n" % key(97), threads=[TH1])

# A start line naming a deferral: t1 marked done, then t2 deferred, both unshown; S1, no thread, is their target.
RD_LINE = defer_line(98, "t2", 1, NOTE_D)
RD_V = defer_verdict(98, "applied", task="t2", revision=1, state="open", outcome="t2.1", told="next-start")
RD_BEFORE = store(4, 3, [R_T1, deferred_task(T2_NEW, 4, at(3), LATER, NOTE_D)],
                  applied={**R_APPLIED, **applied(RD_LINE, "t2", at(3), RD_V)})
case("remind-deferred", "the start line names a deferral by its word and no day (deferred t2), among the other acts; "
     "the deferred task is still counted open", at(4), ["task", "remind", "--session", S1, "--source", "startup"],
     RD_BEFORE, RD_BEFORE,
     "t1.1 t2.1\nTasks you assigned to the human: 1 open (0 blocking).\n"
     "The human acted on tasks you assigned: marked t1 done; deferred t2. Read one: sminos task show t1\n",
     session=S1)

# What the readers give: t1's day has come (CAME's t1); t2's deferral stands; t3 was deferred, then marked done and
# reopened by an older sminos, which left the record: a done's outcome and a reopen came after it, so it is passed
# over. Only t2 is given a deferral. Every step is in the order of its seq and of its time.
OLD_DONE = {"v": 1, "key": key(99), "act": "done", "task": "t3", "revision": 1, "text": "", "wake": None}
OLD_DONE_V = {"v": 1, "key": key(99), "act": "done", "verdict": "applied", "task": "t3", "revision": 1,
              "state": "done", "outcome": "t3.2", "told": "next-start"}
LT_DEF2 = defer_line(102, "t2", 1, NOTE_D)
LT_DEF2_V = defer_verdict(102, "applied", task="t2", revision=1, state="open", outcome="t2.1", told="next-start")
LT_DEF3 = defer_line(100, "t3", 1)
LT_DEF3_V = defer_verdict(100, "applied", task="t3", revision=1, state="open", outcome="t3.1", told="next-start")
LT_REOPEN = reopen_line(101, "t3", 1)
LT_REOPEN_V = reopen_verdict(101, "applied", "t3", 2, "open")
LT_T2 = deferred_task(wrote(task("t2", "blocking", TITLE2, 3, at(0)), at(0)), 5, at(1), LATER, NOTE_D)
LT_T3 = deferred_task(wrote(task("t3", "optional", "Approve the invoice", 4, at(0)), at(0)), 6, at(1), LATER, "")
LT_T3["outcomes"].append(outcome("t3.2", 7, "done", at(2), 1, "", False, form=2))
LT_T3.update(acts=2, state="done", closed={"how": "done", "seq": 7, "at": at(2), "text": ""}, updatedAt=at(2))
LT_T3 = reopened(LT_T3, 8, at(3))
LT = store(8, 4, [CAME_T1, LT_T2, LT_T3], applied={
    **CAME["applied"], **applied(LT_DEF2, "t2", at(1), LT_DEF2_V), **applied(LT_DEF3, "t3", at(1), LT_DEF3_V),
    **applied(OLD_DONE, "t3", at(2), OLD_DONE_V), **applied(LT_REOPEN, "t3", at(3), LT_REOPEN_V)})
TARGET_GONE = {"session": S1, "thread": None, "project": None, "state": "gone", "runner": "terminal", "wake": None,
               "why": "", "via": "self", "project_name": None}


def own_delivery(o):
    """An outcome's `delivery` where no receipt stands for it and nothing is asked of a delivery record (B10's §53):
    a sent notice whose own answer was a push is delivered, or woken, as of the sending; null for anything else."""
    send = o.get("send") or {}
    state = {"sent": "delivered", "sent?": "delivered", "woken": "woken", "woken?": "woken"}.get(send.get("answer"))
    if send.get("state") != "sent" or send.get("how") != "notice" or state is None:
        return None
    return {"state": state, "at": send["at"], "answer": send["answer"]}


def read_as(t, deferred, delivery=None):
    """A task as `list --json` prints it, its members in the order the reader writes them: the stored task's (its
    file's, sorted), with `deferred`, `files`, `reopens`, `closings`, `project_name`, `target` and `updated` in place
    or after them; each outcome likewise with `retold`, `form`, `files`, `deferred`, `by`, `delivery` and
    `press`. Its
    `deferred` is the one that stands. Every `by` and entry of `closings` the fixtures write reads, so each is given
    as stored. `delivery`: {outcome key: its delivery} where the step's world judges one; else own_delivery's."""
    r = json.loads(dump(t))
    r["deferred"] = json.loads(dump(deferred)) if deferred is not None else None
    r["outcomes"] = [dict(o, retold=o.get("retold"), form=o.get("form", 1), files=[], deferred=o.get("deferred"),
                          by=o.get("by"), delivery=(delivery or {}).get(o["key"], own_delivery(o)),
                          press=o.get("press"))
                     for o in r["outcomes"]]
    r["comments"] = [dict(c, files=[], links=c.get("links", []) if c["by"] != "human" else [], press=c.get("press"))
                     for c in r["comments"]]
    # An entry of `closings` as closing_entry gives it: how, seq, at, text, then `dismissed` (and `press`) or `by`.
    closings = [{k: c[k] for k in ("how", "seq", "at", "text", "dismissed" if c.get("dismissed") else "by", "press")
                 if k in c}
                for c in r.get("closings", [])]
    r.update(files=[], links=r.get("links", []), reopens=r.get("reopens", []), closings=closings,
             updatedAt=t["updatedAt"],
             project_name=None, target=dict(TARGET_GONE), updated=t["agentSeq"] > t["seenSeq"])
    return r


case("list-deferrals", "list --json over a deferral whose day has come, one that stands, and one an older sminos "
     "left on a task it marked done that was then reopened: every task carries deferred, the stored record for the "
     "one that stands alone, null for the others; every outcome carries its own; nothing is written", at(5),
     ["task", "list", "--json"], LT, LT,
     jline({"v": 1, "set": SET_VERSION, "seq": 8, "tasks": [read_as(CAME_T1, None), read_as(LT_T2, LT_T2["deferred"]),
                                                            read_as(LT_T3, None)]}) + "\n")


# ------------------------------------------------------------------ how a task closes (version 9; B8's §43 and §44)

# S2 is a session that did not ask t1 or t2 (both asked from the thread T1, whose session is S1): the closer. Where a
# fixture's `world` names it, it is a member of PROJECT under the alias relay-fix; else it is a member of nothing.
NOTE_S = "ran the migration"
CLOSER_S2 = {"thread": None, "session": S2, "alias": "relay-fix", "project": PROJECT}
BARE_S2 = {"thread": None, "session": S2, "alias": None, "project": None}
OWN_S1 = {"thread": T1, "session": S1, "alias": None, "project": None}
MEMBERS = {S1: {"project": PROJECT, "alias": "alpha"}, S2: {"project": PROJECT, "alias": "relay-fix"}}


def running_s1(*notices):
    return {"running": [S1], "members": MEMBERS, "notices": list(notices)}


def note_v5(id_, clause="a task you assigned"):
    return "[tasks v5] Another session marked %s done, %s. Its note is in the task: sminos task show %s" % (
        id_, clause, id_)


def note_v6(id_, clause="a task you assigned"):
    return "[tasks v6] Another session reopened %s, %s. Its comment is in the task: sminos task show %s" % (
        id_, clause, id_)


def notice_to(session, text, live_only):
    return {"session": session, "project": PROJECT, "text": text, "liveOnly": live_only, "answer": "sent"}


def sent_to(session, at_, live_only):
    return {"state": "sent", "how": "notice", "at": at_, "session": session, "agent": None, "liveOnly": live_only,
            "project": PROJECT, "answer": "sent"}


def session_done(t, seq, at_, note, closer, own=False, send=None):
    """The open task `t` as a session's done in the step `seq` leaves it (§43): done, its closing with `by`, a
    deferral ended. Its own (`own`): the same closing appended to `closings`, nothing else. Another session's: one
    act more and the outcome of kind done marked form 5 with the closer, its wake the class's default."""
    t = copy.deepcopy(t)
    closing = {"how": "done", "seq": seq, "at": at_, "text": note, "by": closer}
    t.update(state="done", closed=closing, updatedAt=at_)
    if t.get("deferred") is not None:
        t["deferred"] = None
    if own:
        t["closings"] = t.get("closings", []) + [dict(closing)]
        return t
    t["acts"] += 1
    t["outcomes"].append(dict(outcome("%s.%d" % (t["id"], t["acts"]), seq, "done", at_, t["revision"], note,
                                      t["class"] == "blocking", send=send, form=5), by=closer))
    return t


def session_reopen(t, seq, at_, text, session, alias, closer=None, send=None):
    """The done task `t` as a session's reopen in the step `seq` leaves it: open at the next revision, `closed` null,
    the comment; `closings` as it was. Another session's (`closer` given): one act more and the outcome of a
    comment's kind with no words and no wake, marked form 6 with the closer, which the comment names."""
    t = copy.deepcopy(t)
    t.update(state="open", closed=None, revision=t["revision"] + 1, agentSeq=seq, updatedAt=at_)
    c = {"n": len(t["comments"]) + 1, "seq": seq, "by": {"session": session, "alias": alias, "agent": None},
         "at": at_, "text": text, "outcome": None}
    if closer is not None:
        t["acts"] += 1
        c["outcome"] = "%s.%d" % (t["id"], t["acts"])
        t["outcomes"].append(dict(outcome(c["outcome"], seq, "comment", at_, t["revision"], "", False, send=send,
                                          form=6), by=closer))
    t["comments"] = t["comments"] + [c]
    return t


def dismissed(t, seq, at_, note):
    """The open task `t` as a dismissal in the step `seq` leaves it (L32): done, its closing marked dismissed, the
    same appended to `closings`, a deferral ended; nothing else."""
    t = copy.deepcopy(t)
    closing = {"how": "done", "seq": seq, "at": at_, "text": note, "dismissed": True}
    t.update(state="done", closed=closing, updatedAt=at_, closings=t.get("closings", []) + [dict(closing)])
    if t.get("deferred") is not None:
        t["deferred"] = None
    return t


def dismiss_line(n, task_, revision, text=""):
    return {"v": 1, "key": key(n), "act": "dismiss", "task": task_, "revision": revision, "text": text}


def dismiss_verdict(n, verdict_, **f):
    return {"v": 1, "key": key(n), "act": "dismiss", "verdict": verdict_, **f}


def refused(name, covers, now, argv, before, exit_, verb, message, session=None, threads=None, world=None):
    case(name, covers + "; the store as it was", now, argv, before, before, "", exit_=exit_, session=session,
         stderr="sminos: task %s: %s\n" % (verb, message), threads=threads, world=world)


DONE_S = ["task", "done", "t1", "--note", NOTE_S]
SD_T1 = session_done(DF_T1, 3, at(2), NOTE_S, CLOSER_S2, send=sent_to(S1, at(2), False))
case("session-done-blocking", "a session's done of a blocking task another session asked, that asker running: done, "
     "its closing's by the closer; the outcome of kind done, form 5, its by the closer and its wake true (the class's "
     "default), made due in the step and sent after it in a step of its own: one notice in the fifth form, which "
     "quotes nothing of the note and may wake", at(2), DONE_S, DF, store(4, 3, [SD_T1, DF_T2]), "t1 done\n",
     session=S2, threads=[TH1], world=running_s1(notice_to(S1, note_v5("t1"), False)))

case("session-done-needed", "the same of a needed task: the outcome's wake false, so the notice is for the live alone",
     at(2), ["task", "done", "t2", "--note", NOTE_S], DF,
     store(4, 3, [DF_T1, session_done(DF_T2, 3, at(2), NOTE_S, CLOSER_S2, send=sent_to(S1, at(2), True))]),
     "t2 done\n", session=S2, threads=[TH1], world=running_s1(notice_to(S1, note_v5("t2"), True)))

SD_STOPPED = store(3, 3, [session_done(DF_T1, 3, at(2), NOTE_S, BARE_S2), DF_T2])
case("session-done-asker-stopped", "a session's done of a blocking task whose asker no process holds and that is a "
     "member of no project: the outcome made, its wake true and its send null (told at the next start), nothing "
     "sent; the closer a member of nothing, its alias and project null", at(2), DONE_S, DF, SD_STOPPED, "t1 done\n",
     session=S2, threads=[TH1])

SA_T1 = wrote(task("t1", "needed", TITLE1, 1, at(0), askers=[asker(thread=T1, agent={"id": AGENT_ID,
                                                                                     "name": "reviewer"})]), at(0))
SA = store(1, 2, [SA_T1])
case("session-done-subagents-task", "a session's done of a task a subagent of another session assigned, that "
     "session running with no bridge to tell the subagent through: the notice in the subagent's clause", at(2),
     DONE_S, SA, store(3, 2, [session_done(SA_T1, 2, at(2), NOTE_S, CLOSER_S2, send=sent_to(S1, at(2), True))]),
     "t1 done\n", session=S2, threads=[TH1],
     world=running_s1(notice_to(S1, note_v5("t1", "a task your subagent %s assigned" % AGENT_ID), True)))

OWN = store(3, 3, [session_done(DF_T1, 3, at(2), NOTE_S, OWN_S1, own=True), DF_T2])
case("session-done-own", "a session's done of its own task: the closing with by (its thread, no membership), the same "
     "record in closings; acts as it was and no outcome, so nobody is told", at(2),
     DONE_S, DF, OWN, "t1 done\n", session=S1, threads=[TH1])

case("session-done-deferred", "a session's done of a deferred task: closed, deferred null; the deferral's outcome as "
     "it was, and the done's the second", at(3), ["task", "done", "t2", "--note", NOTE_S], DEFERRED,
     store(4, 3, [DF_T1, session_done(DF_T2_DEF, 4, at(3), NOTE_S, BARE_S2)], applied=DEFERRED["applied"]),
     "t2 done\n", session=S2, threads=[TH1])

refused("session-done-no-note", "a session's done with no --note", at(2), ["task", "done", "t1"], DF, 2, "done",
        "a session's done says what was done: --note \"…\"", session=S2, threads=[TH1])
refused("session-done-key", "a session's done with --key, the human's", at(2), DONE_S + ["--key", key(110)], DF, 2,
        "done", "a revision, --key, --wake and --attach are the human's, at a terminal that is no session",
        session=S2, threads=[TH1])
refused("session-done-closed", "a session's done of a task that is not open", at(5), DONE_S, DONE6, 3, "done",
        "t1 is done: only an open task is marked done", session=S2)

# t1 marked done by the human while its asker was stopped; then reopened by S2, which did not ask it.
HD_LINE = {"v": 1, "key": key(111), "act": "done", "task": "t1", "revision": 1, "text": "logged in", "wake": None}
HD_V = {"v": 1, "key": key(111), "act": "done", "verdict": "applied", "task": "t1", "revision": 1, "state": "done",
        "outcome": "t1.1", "told": "next-start"}
HD_T1 = copy.deepcopy(DF_T1)
HD_T1.update(state="done", acts=1, closed={"how": "done", "seq": 3, "at": at(2), "text": "logged in"},
             updatedAt=at(2), outcomes=[outcome("t1.1", 3, "done", at(2), 1, "logged in", True, form=2)])
HD = store(3, 3, [HD_T1, DF_T2], applied=applied(HD_LINE, "t1", at(2), HD_V))
REOPEN_S = ["task", "reopen", "t1", "--comment", REASON]
case("session-reopen-another", "a reopen, by a session that did not ask it, of a task the human marked done, its "
     "asker running: open at the next revision; one act more and the outcome of a comment's kind, no words, wake "
     "false, form 6 and by the closer, which the comment names; sent after the step: one notice in the sixth form, "
     "for the live alone, that quotes nothing of the comment", at(4), REOPEN_S, HD,
     store(5, 3, [session_reopen(HD_T1, 4, at(4), REASON, S2, "relay-fix", CLOSER_S2, send=sent_to(S1, at(4), True)),
                  DF_T2], applied=HD["applied"]),
     "t1 reopened: revision 2\n", session=S2, threads=[TH1], world=running_s1(notice_to(S1, note_v6("t1"), True)))

case("session-reopen-asker-stopped", "the same, the asker stopped and the task blocking: the outcome's wake false and "
     "its send null, nothing sent", at(4), REOPEN_S, HD,
     store(4, 3, [session_reopen(HD_T1, 4, at(4), REASON, S2, None, BARE_S2), DF_T2], applied=HD["applied"]),
     "t1 reopened: revision 2\n", session=S2, threads=[TH1])

case("session-reopen-own", "a session's reopen of its own task, which another session had marked done: no outcome, "
     "the comment's outcome null; the other session's outcome as it was", at(4), REOPEN_S, SD_STOPPED,
     store(4, 3, [session_reopen(SD_STOPPED["tasks"]["t1"], 4, at(4), REASON, S1, None), DF_T2]),
     "t1 reopened: revision 2\n", session=S1, threads=[TH1])

case("session-reopen-own-done", "a session's reopen of a task its own session marked done: closed null, closings as "
     "it was", at(4), REOPEN_S, OWN, store(4, 3, [session_reopen(OWN["tasks"]["t1"], 4, at(4), REASON, S1, None),
                                                   DF_T2]),
     "t1 reopened: revision 2\n", session=S1, threads=[TH1])

DM1 = dismiss_line(120, "t1", 1, "already merged")
DM1_V = dismiss_verdict(120, "applied", task="t1", revision=1, state="done")
DISMISSED = store(3, 3, [dismissed(DF_T1, 3, at(2), "already merged"), DF_T2], applied=applied(DM1, "t1", at(2), DM1_V))
argv, stdin = act(DM1)
case("dismiss", "the human's dismissal with a note: done, the closing a done's marked dismissed with the note, the "
     "same record in closings; no outcome, acts, comments, revision, agentSeq and seenSeq as they were: nobody is "
     "told", at(2), argv, DF, DISMISSED, jline(DM1_V) + "\n", stdin=stdin, threads=[TH1], world=STOPPED)

case("session-reopen-dismissed", "a reopen of a dismissed task by a session that did not ask it: closed null, "
     "closings as it was, and the outcome of the sixth form's shape", at(4), REOPEN_S, DISMISSED,
     store(4, 3, [session_reopen(DISMISSED["tasks"]["t1"], 4, at(4), REASON, S2, None, BARE_S2), DF_T2],
           applied=DISMISSED["applied"]),
     "t1 reopened: revision 2\n", session=S2, threads=[TH1])

refused("session-reopen-declined", "a session's reopen of a declined task", at(5),
        ["task", "reopen", "t2", "--comment", REASON], DECLINED6, 3, "reopen",
        "t2 is declined: only a done task is reopened", session=S2)
for verb, argv_ in (("revise", ["task", "revise", "t1", "--title", "Log in again"]),
                    ("withdraw", ["task", "withdraw", "t1"])):
    refused("session-%s-not-the-askers" % verb, "a %s by a session that did not ask the task" % verb, at(2), argv_,
            DF, 3, verb, "t1 is not this session's to %s: only the session that asked (or the one that took its "
            "place at a /clear) does" % verb, session=S2, threads=[TH1])

DM2 = dismiss_line(121, "t2", 1)
DM2_V = dismiss_verdict(121, "applied", task="t2", revision=1, state="done")
argv, stdin = act(DM2)
case("dismiss-no-note", "a dismissal with no note: the closing's text empty", at(2), argv, DF,
     store(3, 3, [DF_T1, dismissed(DF_T2, 3, at(2), "")], applied=applied(DM2, "t2", at(2), DM2_V)),
     jline(DM2_V) + "\n", stdin=stdin)

DM3 = dismiss_line(122, "t2", 1, "already merged")
DM3_V = dismiss_verdict(122, "applied", task="t2", revision=1, state="done")
argv, stdin = act(DM3)
case("dismiss-deferred", "a dismissal of a deferred task: deferred null, its deferral's outcome as it was", at(3),
     argv, DEFERRED, store(4, 3, [DF_T1, dismissed(DF_T2_DEF, 4, at(3), "already merged")],
                           applied={**DEFERRED["applied"], **applied(DM3, "t2", at(3), DM3_V)}),
     jline(DM3_V) + "\n", stdin=stdin)

for n, name, covers, line_, before, v in (
        (123, "dismiss-stale", "a dismissal naming a revision the task is not at: stale, with its revision and state",
         dismiss_line(123, "t1", 2), DF, dismiss_verdict(123, "stale", task="t1", revision=1, state="open")),
        (124, "dismiss-closed", "a dismissal of a task no longer open: closed, with its revision and state",
         dismiss_line(124, "t1", 2), DONE6, dismiss_verdict(124, "closed", task="t1", revision=2, state="done")),
        (125, "dismiss-unknown", "a dismissal of an id the store does not hold: unknown", dismiss_line(125, "t9", 1),
         DF, dismiss_verdict(125, "unknown", task="t9"))):
    argv, stdin = act(line_)
    case(name, covers + "; nothing changes but the kept verdict", at(3), argv, before,
         store(before["seq"] + 1, before["nextId"], list(before["tasks"].values()),
               applied={**before["applied"], **applied(line_, line_["task"], at(3), v)}),
         jline(v) + "\n", stdin=stdin)

argv, stdin = act(DM1)
case("dismiss-same-line-twice", "the same dismissal again under its key: the first verdict, and nothing changes",
     at(3), argv, DISMISSED, DISMISSED, jline(DM1_V) + "\n", stdin=stdin)
argv, stdin = act(dict(DM2, key=key(120)))
case("dismiss-key-reused", "another dismissal under a key already used: refused, key-reused, not kept, and nothing "
     "changes", at(3), argv, DISMISSED, DISMISSED, jline(dismiss_verdict(120, "refused", reason="key-reused")) + "\n",
     stdin=stdin)

RD1, RD1_V = reopen_line(126, "t1", 1), reopen_verdict(126, "applied", "t1", 2, "open")
argv, stdin = act(RD1)
case("reopen-a-dismissed", "the human's reopen of a dismissed task: the reopen's was holds the dismissal, "
     "dismissed included, and closings is as it was", at(4), argv, DISMISSED,
     store(4, 3, [reopened(DISMISSED["tasks"]["t1"], 4, at(4)), DF_T2],
           applied={**DISMISSED["applied"], **applied(RD1, "t1", at(4), RD1_V)}),
     jline(RD1_V) + "\n", stdin=stdin)

DM_CLI = dismiss_line(127, "t1", 1, "already merged")
DM_CLI_V = dismiss_verdict(127, "applied", task="t1", revision=1, state="done")
case("dismiss-from-a-terminal", "sminos task dismiss from a terminal that is no session: the door's dismiss line made "
     "for the human, its key printed on standard error first", at(2),
     ["task", "dismiss", "t1@1", "--note", "already merged", "--key", key(127)], DF,
     store(3, 3, [dismissed(DF_T1, 3, at(2), "already merged"), DF_T2], applied=applied(DM_CLI, "t1", at(2), DM_CLI_V)),
     jline(DM_CLI_V) + "\n", stderr="key %s\n" % key(127))
refused("dismiss-in-a-session", "sminos task dismiss inside a session: the human's act, refused", at(2),
        ["task", "dismiss", "t1"], DF, 3, "dismiss",
        "this act is the human's, and an agent's session does not make it for them: the human acts from a terminal "
        "that is no session, or from a surface (CLAUDE_CODE_SESSION_ID is set here). A session that has done a task's "
        "act marks it done with: sminos task done <id> --note \"what was done\"", session=S1)

# A tell from the deliverer that brought S3 up (MAWS-run, its process gone at the steps before): t1 was marked done
# by S2 (form 5, wake true: told maws, nothing sent); t2 marked done by the human, then reopened by S2 (form 6, wake
# false: nothing owed).
TC_T1 = session_done(M_T1, 2, at(1), NOTE_S, CLOSER_S2)
TC_LINE = {"v": 1, "key": key(128), "act": "done", "task": "t2", "revision": 1, "text": "", "wake": None}
TC_V = {"v": 1, "key": key(128), "act": "done", "verdict": "applied", "task": "t2", "revision": 1, "state": "done",
        "outcome": "t2.1", "told": "next-start"}
TC_T2 = dict(copy.deepcopy(M_T2), state="done", acts=1, closed={"how": "done", "seq": 3, "at": at(1), "text": ""},
             updatedAt=at(1), outcomes=[outcome("t2.1", 3, "done", at(1), 1, "", False, form=2)])
TC_T2 = session_reopen(TC_T2, 4, at(1), REASON, S2, "relay-fix", CLOSER_S2)
TC = store(4, 3, [TC_T1, TC_T2], applied=applied(TC_LINE, "t2", at(1), TC_V))
TELL13, TELL13_V = tell_line(129), tell_verdict(129, ["t1.1"])
TC_T1_TOLD = copy.deepcopy(TC_T1)
TC_T1_TOLD["outcomes"][0].update(send=dict(SENT_NOTICE, at=at(2)), retold=at(2))
argv, stdin = act(TELL13)
case("tell-form-5", "a tell of another session's done (form 5), its wake true and nothing sent: made due and sent in "
     "the fifth form, which may wake", at(2), argv, TC,
     store(6, 3, [TC_T1_TOLD, TC_T2], applied={**TC["applied"], **applied(TELL13, "t1", at(2), TELL13_V)}),
     jline(TELL13_V) + "\n", stdin=stdin, records=MAWS_REC,
     world=dict(RUNNING, notices=[{"session": S3, "project": PROJECT, "text": note_v5("t1"), "liveOnly": False,
                                   "answer": "sent"}]))
TELL14 = tell_line(130, keys=["t2.2"], task_="t2")
TELL14_V = {"v": 1, "key": key(130), "act": "tell", "verdict": "applied", "task": "t2", "revision": 2,
            "state": "open", "told": "now", "keys": []}
argv, stdin = act(TELL14)
case("tell-passes-over-a-reopen", "a tell naming another session's reopen (form 6): its wake is false, so its null "
     "send is the board's own choice, and it is passed over; nothing is sent", at(2), argv, TC,
     store(5, 3, [TC_T1, TC_T2], applied={**TC["applied"], **applied(TELL14, "t2", at(2), TELL14_V)}),
     jline(TELL14_V) + "\n", stdin=stdin, records=MAWS_REC, world=dict(RUNNING, notices=[]))

# The start line, its target S1 (no thread): t1 marked done by the human; t2 by S2; t3 marked done by the human (that
# shown) and reopened by S2. Then a store where another session's done is all that waits.
RS_T2 = session_done(wrote(T2_NEW, at(1)), 4, at(3), NOTE_S, CLOSER_S2)
RS_T3_LINE = {"v": 1, "key": key(131), "act": "done", "task": "t3", "revision": 1, "text": "", "wake": None}
RS_T3_V = {"v": 1, "key": key(131), "act": "done", "verdict": "applied", "task": "t3", "revision": 1,
           "state": "done", "outcome": "t3.1", "told": "next-start"}
RS_T3 = wrote(task("t3", "optional", "Approve the invoice", 4, at(0)), at(0))
RS_T3.update(state="done", acts=1, closed={"how": "done", "seq": 5, "at": at(3), "text": ""}, updatedAt=at(3),
             outcomes=[outcome("t3.1", 5, "done", at(3), 1, "", False, form=2, shown={"at": at(3), "session": S1})])
RS_T3 = session_reopen(RS_T3, 6, at(4), REASON, S2, "relay-fix", CLOSER_S2)
RS = store(6, 4, [R_T1, RS_T2, RS_T3], applied={**R_APPLIED, **applied(RS_T3_LINE, "t3", at(3), RS_T3_V)})
case("remind-other-sessions", "the start line with an act of the human's, another session's done and another "
     "session's reopen waiting: the human's sentence as it was, then one for the other sessions' dones and one for "
     "their reopens; the reopened task counted open", at(5), ["task", "remind", "--session", S1, "--source",
                                                              "startup"], RS, RS,
     "t1.1 t2.1 t3.2\nTasks you assigned to the human: 1 open (0 blocking).\n"
     "The human acted on tasks you assigned: marked t1 done. Read one: sminos task show t1\n"
     "Other sessions marked tasks you assigned done: t2. Read one: sminos task show t2\n"
     "Other sessions reopened tasks you assigned: t3. Read one: sminos task show t3\n", session=S1)
RS_ALONE = store(4, 3, [wrote(T1_NEW, at(0)), RS_T2])
case("remind-another-sessions-done", "the start line with another session's done alone waiting: the count and the "
     "other sessions' sentence", at(5), ["task", "remind", "--session", S1, "--source", "startup"], RS_ALONE,
     RS_ALONE, "t2.1\nTasks you assigned to the human: 1 open (1 blocking).\n"
               "Other sessions marked tasks you assigned done: t2. Read one: sminos task show t2\n", session=S1)

# What the readers give over the three closings: t1 marked done by S2; t2 by its own session S1 (no thread), which
# was then reopened by S1 and dismissed by the human, so its closings hold both; t3 dismissed.
CL_T1 = session_done(wrote(T1_REV, at(2)), 4, at(3), NOTE_S, CLOSER_S2)
CL_OWN = {"thread": None, "session": S1, "alias": None, "project": None}
CL_T2 = session_done(wrote(T2_NEW, at(1)), 5, at(3), NOTE_S, CL_OWN, own=True)
CL_T2 = dismissed(session_reopen(CL_T2, 6, at(4), REASON, S1, None), 7, at(4), "already merged")
CL_LINE2, CL_LINE3 = dismiss_line(132, "t2", 2, "already merged"), dismiss_line(133, "t3", 1)
CL_V2 = dismiss_verdict(132, "applied", task="t2", revision=2, state="done")
CL_V3 = dismiss_verdict(133, "applied", task="t3", revision=1, state="done")
CL_T3 = dismissed(wrote(task("t3", "optional", "Approve the invoice", 3, at(0)), at(0)), 8, at(4), "")
CL = store(8, 4, [CL_T1, CL_T2, CL_T3], applied={**applied(CL_LINE2, "t2", at(4), CL_V2),
                                                **applied(CL_LINE3, "t3", at(4), CL_V3)})
case("list-closings", "list --closed --json over the three closings: another session's done (closed with by, the "
     "outcome's by the closer, closings empty), a task its own session marked done, reopened and the human then "
     "dismissed (closings holds both, oldest first; closed the dismissal), and a dismissal; nothing is written",
     at(5), ["task", "list", "--closed", "--json"], CL, CL,
     jline({"v": 1, "set": SET_VERSION, "seq": 8, "tasks": [read_as(t, None) for t in (CL_T1, CL_T2, CL_T3)]}) +
     "\n")
case("show-closings", "show --json of a task whose closings hold a session's own done and a dismissal", at(5),
     ["task", "show", "t2", "--json"], CL, CL,
     jline({"v": 1, "set": SET_VERSION, "seq": 8, "task": read_as(CL_T2, None)}) + "\n")



# ------------------------------------------------------------------ what became of a notice (version 10; B10's §53)

# A session's done of t2 (needed, its asker S1 running): the notice sminos appended and answered `owed`, naming the
# event it is, a stream's suffix kept as sminos gave it; and one whose event waited for its writer's head, so sminos
# gave it no sequence: the record names none.
STREAM_W = "testhost/human~0123456789abcdef"
OWED_EVENT = {"writer": STREAM_W, "seq": 412}
case("done-owed-with-its-event", "a session's done whose notice sminos answers owed and names the event it appended: "
     "the sent record carries `event` as sminos gave it, a stream's suffix kept, and is otherwise what it was",
     at(2), ["task", "done", "t2", "--note", NOTE_S], DF,
     store(4, 3, [DF_T1, session_done(DF_T2, 3, at(2), NOTE_S, CLOSER_S2,
                                      send=dict(sent_to(S1, at(2), True), answer="owed", event=OWED_EVENT))]),
     "t2 done\n", session=S2, threads=[TH1],
     world=running_s1(dict(notice_to(S1, note_v5("t2"), True), answer="owed", event=OWED_EVENT)))
case("done-event-with-no-sequence", "a session's done whose notice's event waited for its writer's head, so sminos "
     "named none: the sent record carries no `event`", at(2), ["task", "done", "t2", "--note", NOTE_S], DF,
     store(4, 3, [DF_T1, session_done(DF_T2, 3, at(2), NOTE_S, CLOSER_S2,
                                      send=dict(sent_to(S1, at(2), True), answer="owed"))]),
     "t2 done\n", session=S2, threads=[TH1],
     world=running_s1(dict(notice_to(S1, note_v5("t2"), True), answer="owed")))

# The reader's `delivery`, row by row of §53's table, over one store: t1's nine comments of the human, each told by a
# notice to S1 (but the eighth, to S9, and the ninth, a tell), answered as the row needs. The world's `delivery`
# holds S1's receipts and settled prefix; S9 is a session it does not hold, which this machine cannot judge.
DW = "testhost/human"
DELIVERY_ROWS = [   # (the comment, the sending's answer, its event's seq or None, its session, its delivery)
    ("a receipt sent", "owed", 401, S1, {"state": "delivered", "at": at(6), "answer": "sent"}),
    ("a receipt woken", "owed", 402, S1, {"state": "woken", "at": at(6), "answer": "woken"}),
    ("a receipt recorded", "owed", 403, S1, {"state": "not-delivered", "at": at(6), "answer": "recorded"}),
    ("an answer sent, no receipt", "sent", 404, S1, {"state": "delivered", "at": at(1), "answer": "sent"}),
    ("an answer owed, no event", "owed", None, S1, None),
    ("an event settled, no receipt", "owed", 406, S1, {"state": "unknown", "at": None, "answer": None}),
    ("an event not settled", "owed", 407, S1, {"state": "owed", "at": None, "answer": "owed"}),
    ("a session the world does not hold", "owed", 408, S9, None),
    ("a tell", "queued", None, S1, None)]


def delivery_sending(answer, seq, session):
    if answer == "queued":
        return {"state": "sent", "how": "tell", "at": at(1), "session": session, "agent": AGENT_ID, "liveOnly": True,
                "project": None, "answer": "queued"}
    sent = dict(sent_to(session, at(1), True), answer=answer)
    if seq is not None:
        sent["event"] = {"writer": DW, "seq": seq}
    return sent


DV_T1 = wrote(task("t1", "needed", TITLE1, 1, at(0), acts=len(DELIVERY_ROWS), comments=[
    {"n": n, "seq": 1 + n, "by": "human", "at": at(1), "text": text, "outcome": "t1.%d" % n}
    for n, (text, _, _, _, _) in enumerate(DELIVERY_ROWS, 1)], outcomes=[
    outcome("t1.%d" % n, 1 + n, "comment", at(1), 1, text, False, send=delivery_sending(answer, seq, session), form=2)
    for n, (text, answer, seq, session, _) in enumerate(DELIVERY_ROWS, 1)]), at(1))
DV_LINES = [({"v": 1, "key": key(230 + n), "act": "comment", "task": "t1", "text": text, "wake": None},
             {"v": 1, "key": key(230 + n), "act": "comment", "verdict": "applied", "task": "t1", "revision": 1,
              "state": "open", "outcome": "t1.%d" % n, "told": "now"})
            for n, (text, _, _, _, _) in enumerate(DELIVERY_ROWS, 1)]
DV = store(1 + len(DELIVERY_ROWS), 2, [DV_T1],
           applied={k: v for line_, verdict_ in DV_LINES for k, v in applied(line_, "t1", at(1), verdict_).items()})
DV_WORLD = {"running": [], "members": {}, "notices": [], "delivery": {S1: {
    "settled": {DW: 406},
    "receipts": {DW: {"401": {"outcome": "sent", "at": at(6)}, "402": {"outcome": "woken", "at": at(6)},
                      "403": {"outcome": "recorded", "at": at(6)}}}}}}
case("show-delivery", "show --json over one store whose outcomes give each row of the readers' delivery: a receipt "
     "sent, woken and recorded; a sending's own answer sent with no receipt; an answer owed with no event; an event "
     "settled with no receipt; one not settled; one of a session this machine cannot judge; a tell's record. "
     "Nothing is written", at(7), ["task", "show", "t1", "--json"], DV, DV,
     jline({"v": 1, "set": SET_VERSION, "seq": DV["seq"], "task": read_as(DV_T1, None, delivery={
         "t1.%d" % n: d for n, (_, _, _, _, d) in enumerate(DELIVERY_ROWS, 1)})}) + "\n", world=DV_WORLD)

# ------------------------------------------------------------------ linked copies (version 11; B9's §48 and §49)

# The table of the writer's reading (N6): each case a text and every link the writer reads in it, in order, written
# here by hand from §48's six sentences and the reading's rules beyond them (sminos_task_links' docstring), before
# the reading was. MAWS holds one direction of each: where the writer gives a path, its own reading gives it too.


def L(path, written=None, image=False):
    return {"path": path, "written": path if written is None else written, "image": image}


LONG = "a/" * 510 + "b.md"     # 1,024 characters: read; one more is not
LINKS_TABLE = [
    # what is read, and how its path is written
    ("[the report](docs/report.md)", [L("docs/report.md")], "a relative path"),
    ("[the log](/var/log/build.log)", [L("/var/log/build.log")], "an absolute path"),
    ("[the notes](~/notes/a.md)", [L("~/notes/a.md")], "a path under the home, written as it stands"),
    ("[a](./a.md) and [b](../b.md)", [L("./a.md"), L("../b.md")], "`./` and `../` kept as written: the card compares "
     "a path exactly, and normalizes nothing"),
    ("[my notes](<notes/my notes.md>)", [L("notes/my notes.md")], "a destination in angle brackets, with a space"),
    ("[where](src/door.py#L42)", [L("src/door.py", "src/door.py#L42")], "a line suffix `#L42` read off the path"),
    ("[where](src/door.py#L42-L50)", [L("src/door.py", "src/door.py#L42-L50")], "`#L42-L50` read off"),
    ("[where](src/door.py#L42C3)", [L("src/door.py", "src/door.py#L42C3")], "`#L42C3` read off"),
    ("[where](src/door.py:42)", [L("src/door.py", "src/door.py:42")], "`:42` read off"),
    ("[where](src/door.py:42:3)", [L("src/door.py", "src/door.py:42:3")], "`:42:3` read off"),
    ("[r](file:///work/out/report.md)", [L("/work/out/report.md")], "a `file:` URL with an empty host: its rest"),
    ("[r](file://localhost/work/out/report.md)", [L("/work/out/report.md")], "`file://localhost`: its rest"),
    ("[r](FILE:///work/a.md) [s](file://LOCALHOST/work/b.md)", [L("/work/a.md"), L("/work/b.md")],
     "the scheme and `localhost` in any letter case"),
    ("![the console](shots/console.png)", [L("shots/console.png", image=True)], "an image"),
    ("[it](src/x.ts:42)", [L("src/x.ts", "src/x.ts:42")], "a path with a line, its first part no scheme"),
    ("[it](src/x:\u0663)", [L("src/x:\u0663")], "a digit of another script is no line: the path whole, read as a "
     "path (the window's pattern matches ASCII digits alone)"),
    ("[a](docs/../x.md) [b](~/a/../b.md)", [L("docs/../x.md"), L("~/a/../b.md")], "a relative path and one under "
     "`~/` reach the card as written, whatever parts they hold"),
    ('[a](a.md "the title") [b](b.md \'the title\') [c](c.md (the title))', [L("a.md"), L("b.md"), L("c.md")],
     "a title in each of its three forms"),
    ('[a](a.md "a)b")', [L("a.md")], "a title holding a closing parenthesis in quotes"),
    ("- parent\n    - [child](child.md)\n  - [sibling](sibling.md)", [L("child.md"), L("sibling.md")],
     "a nested list item written directly under its parent"),
    ("`x` and [a](a.md)", [L("a.md")], "a link after a code span closed on the same line"),
    ("[a](a.md) and [again](a.md)", [L("a.md"), L("a.md")], "the same path twice: given twice, in order"),
    ("[a [b] c](a.md)", [L("a.md")], "a link whose text holds brackets that balance"),
    ("[\ubcf4\uace0\uc11c](docs/\ubcf4\uace0\uc11c.md) [\u00e9t\u00e9](\u00e9t\u00e9.md)",
     [L("docs/\ubcf4\uace0\uc11c.md"), L("\u00e9t\u00e9.md")], "letters of other scripts in a path"),
    ("[k](vault/key,backup) [e](a=b@c+d~e.md)", [L("vault/key,backup"), L("a=b@c+d~e.md")],
     "`,`, `=`, `@`, `+` and `~` are plain"),
    ("> quoted [a](a.md)", [L("a.md")], "a link in a quote"),
    ("# see [a](a.md)", [L("a.md")], "a link in a heading"),
    ("**[a](a.md)**", [L("a.md")], "a link inside emphasis"),
    ("| a | b |\n|---|---|\n| [a](a.md) | x |", [L("a.md")], "a link in a table's cell"),
    ("| a | b |\n|---|---|\n| x | y | [a](a.md) |", [], "a row's cell past the header's count is not drawn"),
    ("| a |\n|---|\n| [a](a.md) | [b](b.md) |", [], "a row with more cells than its header is read for none"),
    ("A | B\n--- | ---\nx | y | [a](a.md)", [], "a delimiter row with no pipe at its ends, its hyphens no list's "
     "marker: the third cell is past the header's count"),
    ("A | B\n- | -\n- | x | [a](a.md)", [], "a delimiter of single hyphens, and a row that begins with one"),
    ("A | B\n--- | ---\n1 | [read](report.md)", [L("report.md")], "a table with no pipe at its ends: its second "
     "cell is within the header's count"),
    ("| a | b |\n|---|---|\n~~~text|x|y\n[a](a.md)\n~~~", [], "a fence whose info string holds `|`, right after a "
     "table's rows: a fence, not a row"),
    ("> | a | b |\n> |---|---|\n>\n> ```sh | notes | more\n> [a](a.md)\n> ```", [], "in a quote, a quoted blank line "
     "ends the table, and a fence with `|` in its info string opens"),
    ("[a <b>bold</b>](a.md)", [L("a.md")], "a link whose text holds an inline tag"),
    ("see\n[a](a.md)", [L("a.md")], "a link on a paragraph's second line"),
    ("[" + "x" + "](" + LONG + ")", [L(LONG)], "a destination of 1,024 characters"),
    # what is not read
    ("[a](file:a.md) [b](file://host/a.md) <file:///a.md>", [], "`file:` without `//`, with a host, and an autolink"),
    ("[it](x.ts:42)", [], "`x.ts:` is a scheme by the window's pattern"),
    ("[w](https://example.com/a.md) [m](mailto:me@example.com) [d](data:text/plain,x)", [], "a web link, mailto and "
     "data"),
    ("[a](my%20notes.md)", [], "a percent-escape"),
    ("[a](a.md?x=1) [b](a&amp;b.md)", [], "a query, and a character reference"),
    ("[a](notes#1.md)", [], "a `#` that opens no line suffix"),
    ("[a](a(1).md)", [], "a parenthesis"),
    ("[a](//work/a.md) [b](file:////work/b.md)", [], "a destination beginning `//`, so read as a host"),
    ("[" + "x" + "](" + LONG + "x)", [], "a destination of 1,025 characters"),
    ("[a](/work/tmp/../out/a.md) [b](/work/./b.md) [c](file:///work/../c.md)", [], "an absolute path with a `..` or a "
     "`.` part: the card's URL stage rewrites it"),
    ("[r][ref]\n\n[ref]: docs/r.md", [], "a reference link and its definition"),
    ('[ref]: /from "[label](report.md)"', [], "a reference definition's title is literal text on the card"),
    ('[ref]: /from\n"[label](report.md)"', [], "a definition's title on its next line"),
    ('[ref]: /from "a\n[label](report.md)"', [], "a definition's title running onto a second line"),
    ('[ref]: /from\n| [label](report.md) |', [], "a line after a definition, to the next blank line, reads nothing"),
    ("```\n[a](a.md)\n```", [], "a link in a backtick fence"),
    ("~~~\n[a](a.md)\n~~~", [], "in a tilde fence"),
    ("$$\n[a](a.md)\n$$", [], "in a math fence"),
    ("```\n[a](a.md)", [], "in a fence left open"),
    ("`[a](a.md)`", [], "in a code span"),
    ("<div>\n[a](a.md)\n</div>", [], "in a block of HTML"),
    ("text\n\n    [a](a.md)", [], "on an indented line after a blank one"),
    ("    [a](a.md)", [], "on an indented line at the text's start"),
    ("text\n\n \t[a](a.md)", [], "a space and then a tab reach column 4: an indented line, counted with tab stops of 4"),
    ("text\n\n  \t[a](a.md)", [], "two spaces and a tab likewise"),
    ("- ~~~\n  [a](a.md)\n  ~~~", [], "a fence inside a list item"),
    ("> ```\n> [a](a.md)\n> ```", [], "a fence inside a quote"),
    ("~~~\n- ~~~\n[a](a.md)\n~~~", [], "a tilde fence whose code holds a line `- ~~~`: the fence is still open"),
    ("<script>\nx\n\n[a](a.md)\n</script>", [], "a `<script>` block runs past a blank line to its closing tag"),
    ("<pre>\nx\n\n[a](a.md)\n</pre>", [], "a `<pre>` block likewise"),
    ("<!--\nx\n\n[a](a.md)\n-->", [], "a comment likewise"),
    ("\ufeff~~~\n[a](a.md)\n~~~", [], "a fence after a byte order mark"),
    ("\\[x](y.md)", [], "a paragraph with a backslash"),
    ("a\\_b [x](y.md)", [], "a backslash anywhere in the paragraph"),
    ("``x [a](a.md)", [], "a run of backticks that nothing closes: the rest of the paragraph"),
    ("![a [b](b.md) c](c.png)", [], "a link inside an image's alternative text, and the image"),
    ("[![s](shot.png)](report.md)", [], "an image inside a link, and the link"),
    ("[a [b](b.md) c](c.md)", [], "a link inside another's text, and the other"),
    ("line one\rline two [a](a.md)", [], "a carriage return not followed by a line feed"),
    ("[a](\na.md)", [], "a destination on the next line: only spaces are read before it"),
    ("[a](a.md\n\"t\")", [], "a title on the next line"),
    ("[a]()", [], "an empty destination"),
    ("[a](< a.md>)", [], "a space first in angle brackets"),
    # beyond the six sentences: where a parser could read the brackets otherwise
    ("[a|b](a.md)", [], "a `|` in a link: a table's cell would split it"),
    ("[x][a](a.md)", [], "a link whose `[` follows a `]`: a reference's form"),
    ("[^1](a.md)", [], "a text beginning `^`: a footnote's form"),
    ("[a [b] c](a.md)\n\n[b]: b.md", [], "where a definition stands, a link whose text holds a bracket"),
    ("https://example.com/[a](a.md) www.example.com[b](b.md)", [], "directly after a literal URL"),
    ('<span title="[a](a.md)">x</span>', [], "inside an HTML tag"),
    ("$x [a](a.md) y$", [], "inside inline math"),
    ("costs $5 [a](a.md)", [], "after a dollar that nothing closes"),
    ("> [a\nb](a.md)", [], "a link across a quote and a lazy line"),
    ("a [x\n- y](a.md)", [], "a link across a list item's start"),
    ("```\nx\n```\n    [a](a.md)", [], "an indented line after a fence"),
    ("-     [a](a.md)", [], "four columns after a list marker: code"),
]
for text, _, why in LINKS_TABLE:
    assert "\n" not in why, why
put("examples/links.json", dump([{"text": text, "links": links_, "why": why} for text, links_, why in LINKS_TABLE]))


def lfx(kind, data):
    """A fixture's linked copy: its bytes, the kind §48 reads of them (written here by hand), its id their SHA-256,
    its name in the store the id and `.linked`."""
    return {"kind": kind, "data": data, "id": sha(data), "stored": "%s.linked" % sha(data)}


def lrec(f, path, at_):
    return {"path": path, "id": f["id"], "kind": f["kind"], "bytes": len(f["data"]), "at": at_}


def lfile(data):
    return {"data": data}


def linked_line(path, why):
    return "linked: not copied, %s: %s. Its link opens in the MAWS app only\n" % (path, why)


def size(f):
    return "%d bytes" % len(f["data"])


NOTES = lfx("text/plain", "# The notes\n\nThe build failed at step 3.\n".encode())
DUMP = lfx("application/octet-stream", b"\xff\xfe a dump, no UTF-8 \x80\x81\n")
RUNLOG = lfx("text/plain", "run 1: ok\nrun 2: failed, exit 3\n".encode())
OLDNOTE = lfx("text/plain", "the old note, as it was\n".encode())
NEWNOTE = lfx("text/plain", "the new note\n".encode())
SHOTL = lfx("image/png", SIGNATURES["image/png"] + b"\x00 fixture: the shot, linked")
MISSING = "it could not be read (No such file or directory)"

LB_BODY = "Read [the notes](notes.md#L3) and [the dump](dump.bin), then [the old run](gone.md)."
case("assign-with-links", "an assign whose body links two files of its directory, one text and one that is no UTF-8, "
     "and one that is not there: each copy under tasks/files/ as <sha256>.linked, its kind read from its bytes (text, "
     "other); a record each on the task in the links' order, its path the link's with its line suffix off, `at` the "
     "step's time; standard error names the copies and says the missing file's link opens in the app only; standard "
     "output what it was", at(1),
     ["task", "assign", "--class", "needed", "--title", TITLE2, "--body-file", "body.md"], A1,
     store(2, 3, [T1_NEW, wrote(task("t2", "needed", TITLE2, 2, at(1), body=LB_BODY,
                                     links=[lrec(NOTES, "notes.md", at(1)), lrec(DUMP, "dump.bin", at(1))]), at(1))]),
     't2 needed "Rotate the signing key"\n', session=S1, held_after=[NOTES, DUMP],
     src={"body.md": lfile((LB_BODY + "\n").encode()), "notes.md": NOTES, "dump.bin": DUMP},
     stderr="linked: copied notes.md (%s), dump.bin (%s)\n" % (size(NOTES), size(DUMP)) + linked_line("gone.md", MISSING))

LP_BODY = "Open the console.\n\n![the console](console.png)"
case("assign-a-placed-file", "an assign with --attach shots/console.png whose body writes ![the console](console.png): "
     "the image names an attached file, so its path, which names no file of the directory, is copied by nothing and "
     "said by nothing (the card opens the attached file); the file attached as any", at(1),
     ["task", "assign", "--class", "needed", "--title", TITLE2, "--attach", "shots/console.png", "--body-file",
      "body.md"], A1,
     store(2, 3, [T1_NEW, wrote(task("t2", "needed", TITLE2, 2, at(1), body=LP_BODY,
                                     files=[rec(CONSOLE, "console.png")]), at(1))]),
     't2 needed "Rotate the signing key"\n', session=S1, held_after=[CONSOLE],
     src={"body.md": lfile((LP_BODY + "\n").encode()), "shots/console.png": CONSOLE})

LT1 = wrote(task("t1", "needed", TITLE1, 1, at(0), body=BODY1), at(0))
LC_TEXT = "the run's log: [run](run.log)"
case("comment-with-a-link", "an agent's comment that links a file: its copy, and the record on the comment's entry",
     at(1), ["task", "comment", "t1", LC_TEXT], store(1, 2, [LT1]),
     store(2, 2, [dict(LT1, agentSeq=2, updatedAt=at(1), comments=[
         {"n": 1, "seq": 2, "by": {"session": S1, "alias": None, "agent": None}, "at": at(1), "text": LC_TEXT,
          "outcome": None, "links": [lrec(RUNLOG, "run.log", at(1))]}])]),
     "t1 comment 1\n", session=S1, held_after=[RUNLOG], src={"run.log": RUNLOG},
     stderr="linked: copied run.log (%s)\n" % size(RUNLOG))

LR_OLD_BODY = "See [the note](note.md)."
LR_BODY = "See [the note](note.md) and [the new one](new.md)."
LR_T1 = wrote(task("t1", "needed", TITLE1, 1, at(0), body=LR_OLD_BODY, links=[lrec(OLDNOTE, "note.md", at(0))]), at(0))
LR = store(1, 2, [LR_T1])
case("revise-keeps-a-link", "a revise that gives a body linking one file as before, whose file is gone from the "
     "directory, and one new file: the task's links are this write's, the new copy's record and the kept record of "
     "the path whose file could not be read now, with its earlier `at`, in the links' order; standard error names "
     "the copy and says the earlier copy was kept, its time in the machine's zone (UTC in the replay)", at(1),
     ["task", "revise", "t1", "--body-file", "body.md"], LR,
     store(2, 2, [dict(LR_T1, body=LR_BODY, revision=2, agentSeq=2, updatedAt=at(1),
                       links=[lrec(OLDNOTE, "note.md", at(0)), lrec(NEWNOTE, "new.md", at(1))])]),
     "t1 revision 2\n", session=S1, held=[OLDNOTE], held_after=[OLDNOTE, NEWNOTE],
     src={"body.md": lfile((LR_BODY + "\n").encode()), "new.md": NEWNOTE},
     stderr="linked: copied new.md (%s)\n" % size(NEWNOTE) +
     "linked: kept the copy of note.md made 2026-11-27 16:00: the file could not be read now (No such file or "
     "directory)\n")

case("revise-title-keeps-links", "a revise that changes the title alone: links as they were, nothing copied or said",
     at(1), ["task", "revise", "t1", "--title", "Read the notes"], LR,
     store(2, 2, [dict(LR_T1, title="Read the notes", revision=2, agentSeq=2, updatedAt=at(1))]),
     "t1 revision 2\n", session=S1, held=[OLDNOTE])

RL_TEXT = "it fails again: [the log](run.log)"
RL_T1 = session_reopen(OWN["tasks"]["t1"], 4, at(4), RL_TEXT, S1, None)
RL_T1["comments"][-1]["links"] = [lrec(RUNLOG, "run.log", at(4))]
case("reopen-with-a-link", "a session's reopen of its own done task whose comment links a file: the record on the "
     "reopen's comment entry", at(4), ["task", "reopen", "t1", "--comment", RL_TEXT], OWN,
     store(4, 3, [RL_T1, DF_T2]), "t1 reopened: revision 2\n", session=S1, threads=[TH1], held_after=[RUNLOG],
     src={"run.log": RUNLOG}, stderr="linked: copied run.log (%s)\n" % size(RUNLOG))

DN_NOTE = "logged in: [the shot](shots/shot.png)"
case("done-note-with-a-link", "a session's done of its own task whose note links a file: no copy and no record; "
     "standard error says a note carries none", at(2), ["task", "done", "t1", "--note", DN_NOTE], DF,
     store(3, 3, [session_done(DF_T1, 3, at(2), DN_NOTE, OWN_S1, own=True), DF_T2]), "t1 done\n",
     session=S1, threads=[TH1], src={"shots/shot.png": SHOTL},
     stderr="linked: a note carries no copy of shots/shot.png: a file the human should open goes in a comment\n")

LS_T1 = wrote(task("t1", "needed", TITLE1, 1, at(0), body="Read [the notes](notes.md), see ![the shot](shot.png).",
                   links=[lrec(NOTES, "notes.md", at(0)), lrec(SHOTL, "shot.png", at(0))], agentSeq=2, comments=[
                       {"n": 1, "seq": 2, "by": {"session": S1, "alias": None, "agent": None}, "at": at(1),
                        "text": LC_TEXT, "outcome": None, "links": [lrec(RUNLOG, "run.log", at(1))]}]), at(1))
LS = store(2, 2, [LS_T1])
case("show-links", "show --json over a task and an agent's comment that carry linked copies: `links` on each as "
     "stored, the readers' `set` the links version. Nothing is written", at(2), ["task", "show", "t1", "--json"], LS,
     LS, jline({"v": 1, "set": SET_VERSION, "seq": 2, "task": read_as(LS_T1, None)}) + "\n",
     held=[NOTES, SHOTL, RUNLOG])


# ------------------------------------------------------------------ a press (version 12; the composite's D4, H6)

# Acts pressed at 16:07 where t1's and t2's machine could not be reached, and applied there at 16:45: `at`, `seq`,
# `updatedAt` and the key's entry are the step's, and `press` stands beside the `at` of each record the act made. A
# line's digest has no `press`.
PRESSED, APPLIED_AT = "2026-11-27T16:07:30.250Z", at(9)


def pressed(line_, when=PRESSED):
    return dict(line_, press={"at": when})


def drawn_over(line_, okey):
    """A defer or an undefer naming the deferral it was drawn over: its outcome's key, or null for none."""
    return dict(line_, deferral=okey)


def press_on(t, *fields, when=PRESSED):
    """The task with `press` on each record its last act made: its last outcome, comment, reopen or entry of
    `closings` (a list), its `closed` or its `deferred`."""
    t = copy.deepcopy(t)
    for f in fields:
        (t[f][-1] if isinstance(t[f], list) else t[f])["press"] = {"at": when}
    return t


def door(name, covers, line_, before, verdict_, changed=None, now=APPLIED_AT, world=STOPPED):
    """One line at the door over `before`: `changed` the task as it left it (None: none but the kept verdict)."""
    left = [changed if changed is not None and t["id"] == changed["id"] else t for t in before["tasks"].values()]
    argv_, stdin_ = act(line_)
    case(name, covers, now, argv_, before,
         store(before["seq"] + 1, before["nextId"], left,
               applied={**before["applied"], **applied(line_, line_["task"], now, verdict_)}),
         jline(verdict_) + "\n", stdin=stdin_, threads=[TH1], world=world)


def on(n, act_, task_, **f):
    return {"v": 1, "key": key(n), "act": act_, "task": task_, **f}


def says(n, act_, verdict_, task_=None, state="open", revision=1, **f):
    where = {"task": task_, "revision": revision, "state": state} if task_ is not None else {}
    return {"v": 1, "key": key(n), "act": act_, "verdict": verdict_, **where, **f}


PR_DONE = pressed(on(300, "done", "t2", revision=1, text="rotated", wake=None))
PR_DONE_V = says(300, "done", "applied", "t2", "done", outcome="t2.1", told="next-start")
PR_T2 = press_on(dict(wrote(DF_T2, APPLIED_AT), state="done", acts=1,
                      closed={"how": "done", "seq": 3, "at": APPLIED_AT, "text": "rotated"},
                      outcomes=[outcome("t2.1", 3, "done", APPLIED_AT, 1, "rotated", False, form=2)]),
                 "closed", "outcomes")
PR_STORE = store(3, 3, [DF_T1, PR_T2], applied=applied(PR_DONE, "t2", APPLIED_AT, PR_DONE_V))
door("press-done", "a done pressed at 16:07 and applied at 16:45: the closing and the outcome keep `press` beside the "
     "step's `at`, and seq, updatedAt and the key's entry are the step's", PR_DONE, DF, PR_DONE_V, PR_T2)

PR_DECLINE = pressed(on(301, "decline", "t2", revision=1, text="not mine to rotate", wake=None))
door("press-decline", "the same of a decline", PR_DECLINE, DF,
     says(301, "decline", "applied", "t2", "declined", outcome="t2.1", told="next-start"),
     press_on(dict(wrote(DF_T2, APPLIED_AT), state="declined", acts=1,
                   closed={"how": "declined", "seq": 3, "at": APPLIED_AT, "text": "not mine to rotate"},
                   outcomes=[outcome("t2.1", 3, "declined", APPLIED_AT, 1, "not mine to rotate", False, form=2)]),
              "closed", "outcomes"))

PR_COMMENT = pressed(on(302, "comment", "t2", text="which key?", wake=None))
door("press-comment", "the same of the human's comment: on the comment and on its outcome", PR_COMMENT, DF,
     says(302, "comment", "applied", "t2", outcome="t2.1", told="next-start"),
     press_on(dict(wrote(DF_T2, APPLIED_AT), acts=1,
                   comments=[{"n": 1, "seq": 3, "by": "human", "at": APPLIED_AT, "text": "which key?",
                              "outcome": "t2.1"}],
                   outcomes=[outcome("t2.1", 3, "comment", APPLIED_AT, 1, "which key?", False, form=2)]),
              "comments", "outcomes"))

PR_REOPEN = pressed(reopen_line(303, "t1", 2, REASON), "2026-11-27T16:20:00.000Z")
door("press-reopen", "the same of a reopen: on the reopen's record, the closing it undid as it was", PR_REOPEN, DONE6,
     reopen_verdict(303, "applied", "t1", 3, "open"),
     press_on(reopened(T1_DONE6, 5, APPLIED_AT, REASON), "reopens", when="2026-11-27T16:20:00.000Z"))

PR_DISMISS = pressed(dismiss_line(304, "t2", 1, "already merged"))
door("press-dismiss", "the same of a dismissal: on the closing, and on the same record in closings", PR_DISMISS, DF,
     dismiss_verdict(304, "applied", task="t2", revision=1, state="done"),
     press_on(dismissed(DF_T2, 3, APPLIED_AT, "already merged"), "closed", "closings"))

PR_DEFER = pressed(drawn_over(defer_line(305, "t2", 1, NOTE_D), None))
PR_DEFER_V = defer_verdict(305, "applied", task="t2", revision=1, state="open", outcome="t2.1", told="next-start")
PR_T2_DEF = press_on(deferred_task(DF_T2, 3, APPLIED_AT, LATER, NOTE_D), "deferred", "outcomes")
door("press-defer", "a deferral pressed over a task that showed none (deferral null), which still has none: applied; "
     "`press` on the outcome and on the task's deferral", PR_DEFER, DF, PR_DEFER_V, PR_T2_DEF)

PR_UNDEFER = pressed(drawn_over(undefer_line(306, "t2"), "t2.1"))
door("press-undefer", "an undefer pressed over the deferral that stands (deferral its outcome's key): applied; it makes "
     "no record, so when it was pressed is kept nowhere, and updatedAt is the step's", PR_UNDEFER, DEFERRED,
     defer_verdict(306, "applied", "undefer", task="t2", revision=1, state="open"),
     dict(DF_T2_DEF, deferred=None, updatedAt=APPLIED_AT))

PR_SEEN = pressed(on(307, "seen", "t2", seq=2))
door("press-seen", "a seen that says when: taken as any seen, which records no time", PR_SEEN, DF,
     says(307, "seen", "applied", "t2"))

AHEAD = "2026-11-27T18:00:00.000Z"
PR_AHEAD = pressed(on(308, "done", "t2", revision=1, text="rotated", wake=None), AHEAD)
door("press-ahead-of-the-clock", "a time later than the machine's clock, another clock's error: the act is applied, and "
     "`press` is the step's own time", PR_AHEAD, DF,
     says(308, "done", "applied", "t2", "done", outcome="t2.1", told="next-start"),
     press_on(dict(wrote(DF_T2, APPLIED_AT), state="done", acts=1,
                   closed={"how": "done", "seq": 3, "at": APPLIED_AT, "text": "rotated"},
                   outcomes=[outcome("t2.1", 3, "done", APPLIED_AT, 1, "rotated", False, form=2)]),
              "closed", "outcomes", when=APPLIED_AT))

PR_OLD_DAY = pressed(defer_line(309, "t2", 1, until="2026-11-27"), "2026-11-26T09:00:00.000Z")
door("press-defer-until-past", "a deferral to a day that was ahead when it was pressed and has come when it is applied: "
     "refused, until-past, the day judged by the step's date", PR_OLD_DAY,
     store(2, 3, [DF_T1, dict(DF_T2, createdAt="2026-11-26T08:00:00.000Z")]),
     defer_verdict(309, "refused", reason="until-past"))

for name, covers, line_, before in (
        ("press-same-line-with-a-time", "a line applied with no time, by a door of before version 12, handed again with "
         "one: the same press, so the first verdict, and nothing changes, no `press` added", pressed(DONE_LINE), DONE),
        ("press-same-line-another-time", "a pressed line handed again with another time: the first verdict, and nothing "
         "changes, the time first given kept", pressed(PR_DONE, "2026-11-27T16:09:00.000Z"), PR_STORE),
        ("press-same-line-no-time", "a pressed line handed again with none: the first verdict, and nothing changes",
         {k: v for k, v in PR_DONE.items() if k != "press"}, PR_STORE)):
    argv, stdin = act(line_)
    case(name, covers, at(10), argv, before, before,
         jline(DONE_VERDICT if before is DONE else PR_DONE_V) + "\n", stdin=stdin)

# The deferral a line was drawn over (L6's `undefer` names no revision, and a deferral moves none).
TWICE = store(4, 3, [DF_T1, deferred_task(DF_T2_DEF, 4, at(3), LATER2, NOTE_D2)],
              applied={**DEFERRED["applied"], **applied(DEF5, "t2", at(3), DEF5_V)})
for n, name, covers, line_, before, v in (
        (310, "undefer-another-deferral", "an undefer drawn over the first deferral, where the human has since deferred "
         "the task to another day: stale, and the newer deferral stands", drawn_over(undefer_line(310, "t2"), "t2.1"),
         TWICE, defer_verdict(310, "stale", "undefer", task="t2", revision=1, state="open")),
        (311, "undefer-deferral-gone", "an undefer drawn over a deferral that was undone meanwhile: stale, where a line "
         "that names none is answered open", drawn_over(undefer_line(311, "t2"), "t2.1"),
         store(4, 3, [DF_T1, dict(DF_T2_DEF, deferred=None, updatedAt=at(3))],
               applied={**DEFERRED["applied"], **applied(UNDEF, "t2", at(3), UNDEF_V)}),
         defer_verdict(311, "stale", "undefer", task="t2", revision=1, state="open")),
        (312, "undefer-none-shown", "an undefer drawn over no deferral, where none stands: open",
         drawn_over(undefer_line(312, "t2"), None), DF,
         defer_verdict(312, "open", "undefer", task="t2", revision=1, state="open")),
        (313, "undefer-day-come-named", "an undefer naming the deferral whose day has come: it is that task's last, so "
         "not stale, and no longer stands, so open", drawn_over(undefer_line(313, "t1"), "t1.1"), CAME,
         defer_verdict(313, "open", "undefer", task="t1", revision=1, state="open")),
        (314, "defer-over-none-shown", "a deferral drawn over a task that showed none, where the human has deferred it "
         "since: stale, and the newer deferral stands", drawn_over(defer_line(314, "t2", 1), None), DEFERRED,
         defer_verdict(314, "stale", task="t2", revision=1, state="open")),
        (315, "defer-over-another-deferral", "a deferral drawn over the first deferral, where another stands: stale",
         drawn_over(defer_line(315, "t2", 1), "t2.1"), TWICE,
         defer_verdict(315, "stale", task="t2", revision=1, state="open")),
        (316, "defer-stale-before-until-past", "a deferral drawn over none, to a day that has come, where another "
         "stands: stale, judged before the day", drawn_over(defer_line(316, "t2", 1, until=PAST), None), DEFERRED,
         defer_verdict(316, "stale", task="t2", revision=1, state="open"))):
    door(name, covers + "; nothing changes but the kept verdict", line_, before, v)

DO_OVER = drawn_over(defer_line(317, "t2", 1, NOTE_D2, until=LATER2), "t2.1")
door("defer-over-the-one-named", "a deferral drawn over the one that stands: applied, replacing it", DO_OVER, DEFERRED,
     defer_verdict(317, "applied", task="t2", revision=1, state="open", outcome="t2.2", told="next-start"),
     deferred_task(DF_T2_DEF, 4, APPLIED_AT, LATER2, NOTE_D2))
for n, name, okey, how in ((318, "defer-day-come-named", "t1.1", "by its key"),
                           (319, "defer-day-come-none-shown", None, "as none")):
    door(name, "a deferral drawn over one whose day has come, named %s: that one is no decision any more, so applied"
         % how, drawn_over(defer_line(n, "t1", 1), okey), CAME,
         defer_verdict(n, "applied", task="t1", revision=1, state="open", outcome="t1.2", told="next-start"),
         deferred_task(CAME_T1, 3, APPLIED_AT, LATER, ""), world=None)

DO_KEPT = drawn_over(undefer_line(320, "t2"), "t2.1")
DO_KEPT_V = defer_verdict(320, "applied", "undefer", task="t2", revision=1, state="open")
DO_STORE = store(4, 3, [DF_T1, dict(DF_T2_DEF, deferred=None, updatedAt=at(3))],
                 applied={**DEFERRED["applied"], **applied(DO_KEPT, "t2", at(3), DO_KEPT_V)})
argv, stdin = act(DO_KEPT)
case("undefer-named-twice", "an undefer that named its deferral, handed again once that is gone: the key is looked at "
     "first, so the first verdict, and nothing changes", APPLIED_AT, argv, DO_STORE, DO_STORE,
     jline(DO_KEPT_V) + "\n", stdin=stdin)
argv, stdin = act(undefer_line(320, "t2"))
case("undefer-named-key-reused", "the same undefer naming no deferral, under the same key: what a line names is part of "
     "it, so another line: refused, key-reused", APPLIED_AT, argv, DO_STORE, DO_STORE,
     jline(defer_verdict(320, "refused", "undefer", reason="key-reused")) + "\n", stdin=stdin)

# What the door keeps, asked and not applied.
KEPT_FILE = dict(on(321, "comment", "t1", text="see this", wake=None), files=[named(PROOF, "shot.png")])


def not_kept(line_):
    return {"v": 1, "key": line_["key"], "act": line_["act"], "verdict": "not-kept"}


KEPT_LINES = [pressed(PR_DONE, "2026-11-27T16:09:00.000Z"), dict(PR_DONE, text="rotated twice"), KEPT_FILE,
              dismiss_line(322, "t9", 1)]
KEPT_SAID = [PR_DONE_V, says(300, "done", "refused", reason="key-reused"), not_kept(KEPT_FILE), not_kept(KEPT_LINES[3])]
case("kept", "what the door keeps for four lines: the verdict first given to this line, whatever time it carries now; "
     "key-reused for another line under that key; not-kept for one it has not met, whose file is not staged, and for "
     "one of a task it does not hold. Nothing is applied, kept or sent", at(10), ["task", "kept"], PR_STORE, PR_STORE,
     "".join(jline(v) + "\n" for v in KEPT_SAID), stdin="".join(jline(x) + "\n" for x in KEPT_LINES))
KEPT_STALE = store(3, 3, [DF_T1, DF_T2], applied=applied(dismiss_line(123, "t1", 2), "t1", at(3), dismiss_verdict(
    123, "stale", task="t1", revision=1, state="open")))
case("kept-a-refusal", "a kept verdict that applied nothing (stale) is given like any other", at(10), ["task", "kept"],
     KEPT_STALE, KEPT_STALE, jline(KEPT_STALE["applied"][key(123)]["verdict"]) + "\n",
     stdin=jline(dismiss_line(123, "t1", 2)) + "\n")
case("kept-no-store", "no store: not-kept, and none is made", at(10), ["task", "kept"], None, None,
     jline(not_kept(KEPT_FILE)) + "\n", stdin=jline(KEPT_FILE) + "\n")
case("kept-a-bad-line", "a line that is no line of the door's refuses the whole call, as the door does, and no line is "
     "answered", at(10), ["task", "kept"], PR_STORE, PR_STORE, "", exit_=2,
     stdin=jline(PR_DONE) + "\n" + jline(on(322, "undefer", "t1", revision=1)) + "\n",
     stderr="sminos: task kept: line 2: a undefer line has no field revision\n")
refused("kept-in-a-session", "sminos task kept inside a session: refused as the door is", at(10), ["task", "kept"],
        PR_STORE, 3, "kept",
        "this act is the human's, and an agent's session does not make it for them: the human acts from a terminal "
        "that is no session, or from a surface (CLAUDE_CODE_SESSION_ID is set here). A session that has done a task's "
        "act marks it done with: sminos task done <id> --note \"what was done\"", session=S1)

# The readers over pressed acts: a deferral that stands and a dismissal later reopened, each `press` on its record.
SP_DISMISS = pressed(dismiss_line(323, "t2", 1, "already merged"))
SP_REOPEN = pressed(reopen_line(324, "t2", 1, REASON), "2026-11-27T16:12:00.000Z")
SP_DEFER = pressed(drawn_over(defer_line(325, "t2", 2, NOTE_D), None), "2026-11-27T16:14:00.000Z")
SP_T2 = press_on(dismissed(wrote(T2_NEW, at(1)), 3, at(4), "already merged"), "closed", "closings")
SP_T2 = press_on(reopened(SP_T2, 4, at(5), REASON), "reopens", when="2026-11-27T16:12:00.000Z")
SP_T2 = press_on(deferred_task(SP_T2, 5, at(6), LATER, NOTE_D), "deferred", "outcomes",
                 when="2026-11-27T16:14:00.000Z")
SP = store(5, 3, [wrote(T1_NEW, at(0)), SP_T2], applied={
    **applied(SP_DISMISS, "t2", at(4), dismiss_verdict(323, "applied", task="t2", revision=1, state="done")),
    **applied(SP_REOPEN, "t2", at(5), reopen_verdict(324, "applied", "t2", 2, "open")),
    **applied(SP_DEFER, "t2", at(6), defer_verdict(325, "applied", task="t2", revision=2, state="open", outcome="t2.1",
                                                   told="next-start"))})
case("show-press", "show --json of a task dismissed, reopened and deferred by presses: `press` on the outcome, the "
     "entry of closings, the reopen and the closing in its `was`, and the deferral that stands, whose `outcome` is the "
     "key a defer or an undefer names it by; updatedAt the last step's", at(7), ["task", "show", "t2", "--json"], SP, SP,
     jline({"v": 1, "set": SET_VERSION, "seq": 5, "task": read_as(SP_T2, SP_T2["deferred"])}) + "\n")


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
    # Version 10: a notice that names the event it is (B10's T1).
    sent_wake = dict(sent_live, liveOnly=False, answer="woken", event={"writer": "testhost/human", "seq": 412})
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
        if live_only:      # version 7: this done names a file the human staged
            line_["files"] = [named(PROOF, "proof.png")]
        v = {"v": 1, "key": key(100 + n), "act": "done", "verdict": "applied", "task": "t%d" % n, "revision": 1,
             "state": "done", "outcome": k, "told": told}
        applied_.update(applied(line_, "t%d" % n, at(3), v))
        tasks.append(task("t%d" % n, "blocking", "Task %d" % n, n, at(0), project=PROJECT, askers=[who],
                          state="done", acts=1, closed={"how": "done", "seq": 20 + n, "at": at(3), "text": ""},
                          outcomes=[outcome(k, 20 + n, "done", at(3), 1, "", not live_only, send=send,
                                            ended_line=ended_line,
                                            shown={"at": at(5), "session": S1} if live_only else None,
                                            form=3 if live_only else 2)],
                          updatedAt=at(3)))
        if live_only:
            tasks[-1]["outcomes"][0]["files"] = [rec(PROOF, "proof.png")]
    # Version 7: t1 carries a file, and an agent's comment on it another. Version 11: t1's body links a file and its
    # comment another, each with its linked copy.
    tasks[0].update(files=[rec(CONSOLE, "console.png")], agentSeq=13, body="See [the notes](notes.md).",
                    links=[lrec(NOTES, "notes.md", at(0))], comments=[
        {"n": 1, "seq": 13, "by": {"session": S1, "alias": "alpha", "agent": None}, "at": at(2),
         "text": "the page after step 2, and [the dump](dump.bin)", "outcome": None,
         "files": [rec(CONSOLE2, "console.png")], "links": [lrec(DUMP, "dump.bin", at(2))]}])
    last = tasks[-1]
    # Version 8: an open task the human deferred until a day in 2099, with a note; its outcome a comment's kind of
    # form 4 with its own `deferred`, its asker's thread running, so it is told now, for the live alone.
    n = len(combos) + 1
    dline = {"v": 1, "key": key(100 + n), "act": "defer", "task": "t%d" % n, "revision": 1, "text": "after the release",
             "until": "2099-12-10", "wake": None, "press": {"at": PRESSED}}     # version 12: pressed, then applied
    applied_.update(applied(dline, "t%d" % n, at(3), {"v": 1, "key": key(100 + n), "act": "defer",
                                                       "verdict": "applied", "task": "t%d" % n, "revision": 1,
                                                       "state": "open", "outcome": "t%d.1" % n, "told": "now"}))
    o = dict(outcome("t%d.1" % n, 20 + n, "comment", at(3), 1, "after the release", False,
                     send=dict(sent_live, project=PROJECT), form=4), deferred={"until": "2099-12-10"},
             press={"at": PRESSED})
    tasks.append(task("t%d" % n, "needed", "Task %d" % n, n, at(0), project=PROJECT, askers=[in_t1], acts=1,
                      outcomes=[o], updatedAt=at(3),
                      deferred={"seq": 20 + n, "at": at(3), "until": "2099-12-10", "text": "after the release",
                                "outcome": "t%d.1" % n, "press": {"at": PRESSED}}))
    # Version 9 (B8's §43): t14 marked done by another session (form 5, its outcome's `by` the closer, told now and
    # sent for the live alone); t15 marked done by its own session, then reopened by another (form 6), so its
    # `closings` hold a closing a reopen undid; t16 dismissed by the human. No door line made form 5 or 6: no verdict
    # names them.
    closer = {"thread": T2, "session": S2, "alias": "relay-fix", "project": PROJECT}
    own = {"thread": T1, "session": S1, "alias": "alpha", "project": PROJECT}
    n = len(combos) + 2
    t14 = task("t%d" % n, "needed", "Task %d" % n, n, at(0), project=PROJECT, askers=[in_t1], state="done", acts=1,
               closed={"how": "done", "seq": 20 + n, "at": at(3), "text": "ran the migration", "by": closer},
               outcomes=[dict(outcome("t%d.1" % n, 20 + n, "done", at(3), 1, "ran the migration", False,
                                      send=dict(sent_live, project=PROJECT), form=5), by=closer)],
               updatedAt=at(3))
    n += 1
    own_done = {"how": "done", "seq": 20 + n, "at": at(3), "text": "merged it myself", "by": own}
    t15 = task("t%d" % n, "blocking", "Task %d" % n, n, at(0), project=PROJECT, askers=[in_t1], revision=2, acts=1,
               agentSeq=21 + n, closings=[own_done], updatedAt=at(4),
               comments=[{"n": 1, "seq": 21 + n, "by": {"session": S2, "alias": "relay-fix", "agent": None},
                          "at": at(4), "text": "the migration did not run", "outcome": "t%d.1" % n}],
               outcomes=[dict(outcome("t%d.1" % n, 21 + n, "comment", at(4), 2, "", False, form=6), by=closer)])
    n += 1
    dline = {"v": 1, "key": key(100 + n), "act": "dismiss", "task": "t%d" % n, "revision": 1,
             "text": "already merged", "press": {"at": PRESSED}}
    applied_.update(applied(dline, "t%d" % n, at(4), {"v": 1, "key": key(100 + n), "act": "dismiss",
                                                       "verdict": "applied", "task": "t%d" % n, "revision": 1,
                                                       "state": "done"}))
    gone = {"how": "done", "seq": 22 + n, "at": at(4), "text": "already merged", "dismissed": True,
            "press": {"at": PRESSED}}
    tasks += [t14, t15, task("t%d" % n, "optional", "Task %d" % n, n, at(0), project=PROJECT, askers=[in_t1],
                             state="done", closed=gone, closings=[dict(gone)], updatedAt=at(4))]
    last["outcomes"][0]["retold"] = at(4)
    tell = {"v": 1, "key": key(150), "act": "tell", "task": last["id"], "session": S3, "keys": [k]}
    applied_.update(applied(tell, last["id"], at(4), {"v": 1, "key": key(150), "act": "tell", "verdict": "applied",
                                                      "task": last["id"], "revision": 1, "state": "done",
                                                      "told": "now", "keys": [k]}))
    # The store's seq: its last act's, then the tell's step and its sending's, and one more for the start that marked
    # the live notice's outcome shown.
    seq = max(o["seq"] for t in tasks for o in t["outcomes"]) + 3
    # The two shapes of a /clear's pair, bound and not yet, each left by a session no task here names.
    return store(seq, n + 1, tasks, applied=applied_,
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
# Version 7: every reader's task, comment and outcome carries `files`, [] where the store has none.
# Version 8: every reader's task carries `deferred`, the deferral that stands or null, and every outcome its own; t4
# is deferred until a day in 2099, the human's note on it, its outcome a comment's kind of form 4.
T4_DEFERRED = deferred_task(wrote(task("t4", "needed", "Renew the domain", 6, at(3), project=PROJECT), at(3)), 7,
                            at(4), LATER, NOTE_D)
T4_DEFERRED["outcomes"] = [dict(o, retold=None, files=[], by=None, delivery=None, press=None) for o in T4_DEFERRED["outcomes"]]
# Version 9: every reader's task carries `closings` and every outcome `by`; t5 was marked done by another session.
T5_CLOSER = {"thread": None, "session": S2, "alias": "relay-fix", "project": PROJECT}
T5_SESSION_DONE = dict(task("t5", "needed", "Sign the release", 8, at(4), project=PROJECT), state="done", acts=1,
                       updatedAt=at(5), closed={"how": "done", "seq": 9, "at": at(5), "text": "signed it",
                                                "by": T5_CLOSER},
                       outcomes=[dict(outcome("t5.1", 9, "done", at(5), 1, "signed it", False, form=5),
                                      retold=None, files=[], deferred=None, by=T5_CLOSER, delivery=None,
                                      press=None)])
# Version 10 (B10's §53): every reader's outcome carries `delivery`; t6 holds five comments of the human, each told by
# a notice that sminos answered `owed` but one, which woke its session at once, and each of the five states of what
# became of it: delivered and not delivered by a receipt's word and time, woken by the sending's own answer, owed,
# and no longer owed with no receipt kept.
T6_SAID = [("the March one", "owed", {"state": "delivered", "at": at(8), "answer": "sent"}),
           ("the April one", "woken", {"state": "woken", "at": at(6), "answer": "woken"}),
           ("either", "owed", {"state": "owed", "at": None, "answer": "owed"}),
           ("neither", "owed", {"state": "not-delivered", "at": at(8), "answer": "recorded"}),
           ("both", "owed", {"state": "unknown", "at": None, "answer": None})]
T6_TOLD = task("t6", "needed", "Pick the account", 10, at(5), project=PROJECT, acts=5, updatedAt=at(7), comments=[
    {"n": n, "seq": 10 + n, "by": "human", "at": at(5 + n // 3), "text": text, "outcome": "t6.%d" % n, "files": [],
     "links": [], "press": None}
    for n, (text, _, _) in enumerate(T6_SAID, 1)], outcomes=[
    dict(outcome("t6.%d" % n, 10 + n, "comment", at(5 + n // 3), 1, text, False, form=2,
                 send={"state": "sent", "how": "notice", "at": at(5 + n // 3), "session": S1, "agent": None,
                       "liveOnly": answer != "woken", "project": PROJECT, "answer": answer,
                       "event": {"writer": "testhost/human", "seq": 400 + n}}),
         wake=answer == "woken", retold=None, files=[], deferred=None, by=None, delivery=d,
         press=None)
    for n, (text, answer, d) in enumerate(T6_SAID, 1)])
put("examples/list.json", dump({"v": 1, "set": SET_VERSION, "seq": 15, "tasks": [
    dict(wrote(T1_REV, at(2)), reopens=[], files=[], links=[], deferred=None, closings=[], project=PROJECT,
         project_name=PROJECT_NAME, target=dict(TARGET_RUNNING, thread=None), updated=True),
    dict(wrote(T2_NEW, at(1)), reopens=[], files=[], links=[], deferred=None, closings=[], project=UNKNOWN_PROJECT,
         project_name=None, askers=[asker(session=S9, thread=T9)], target=TARGET_HELD, updated=False),
    dict(T3_REOPENED, files=[], links=[], deferred=None, closings=[], project_name=PROJECT_NAME,
         target=dict(TARGET_RUNNING, thread=None), updated=False),
    dict(T4_DEFERRED, reopens=[], files=[], links=[], closings=[], project_name=PROJECT_NAME,
         target=dict(TARGET_RUNNING, thread=None), updated=False),
    dict(T5_SESSION_DONE, reopens=[], files=[], links=[], deferred=None, closings=[], project_name=PROJECT_NAME,
         target=dict(TARGET_RUNNING, thread=None), updated=False),
    dict(T6_TOLD, reopens=[], files=[], links=[], deferred=None, closings=[], project_name=PROJECT_NAME,
         target=dict(TARGET_RUNNING, thread=None), updated=False)]}))
# A task with a file, an agent's comment with one, a human's comment of a file and no words (its files those of its
# outcome, its stored text the board's own) and a done with a video: what the readers give a surface.
SHOW_WORDLESS = dict(outcome("t1.1", 3, "comment", at(2), 1, "", False, form=3), retold=None,
                     files=[rec(PROOF, "shot.png")], deferred=None, by=None, delivery=None, press=None)
SHOW_DONE = dict(outcome("t1.2", 4, "done", at(3), 1, "rotated", False, form=3), retold=None,
                 files=[rec(CLIP, "proof.mov")], deferred=None, by=None, delivery=None, press=None)
# Version 11: a task whose body links a file and an agent's comment that links another, each with its linked copy.
put("examples/show.json", dump({"v": 1, "set": SET_VERSION, "seq": 4, "task": dict(
    task("t1", "needed", TITLE1, 1, at(0),
         body="Step 1, as [the notes](notes.md#L3) say.\n\n![the console](console.png)\n\nStep 2.",
         askers=[asker(session=S3)], state="done", acts=2, agentSeq=2, updatedAt=at(3),
         files=[rec(CONSOLE, "console.png")], links=[lrec(NOTES, "notes.md", at(0))],
         comments=[{"n": 1, "seq": 2, "by": {"session": S3, "alias": None, "agent": None}, "at": at(1),
                    "text": "the page after step 2, and [the log](run.log)", "outcome": None,
                    "files": [rec(CONSOLE2, "console.png")], "links": [lrec(RUNLOG, "run.log", at(1))], "press": None},
                   {"n": 2, "seq": 3, "by": "human", "at": at(2), "text": "(1 file)", "wordless": True,
                    "outcome": "t1.1", "files": [rec(PROOF, "shot.png")], "links": [],
                    "press": None}],
         closed={"how": "done", "seq": 4, "at": at(3), "text": "rotated"}, outcomes=[SHOW_WORDLESS, SHOW_DONE]),
    reopens=[], deferred=None, closings=[], project_name=None, target=TARGET_MAWS, updated=True)}))
WAITING_TARGET = {T1: TARGET_RUNNING, T3: TARGET_ENDED, None: TARGET_MAWS}
put("examples/waiting.json", dump({"v": 1, "set": SET_VERSION, "seq": EVERY["seq"], "waiting": [
    {"key": o["key"], "task": t["id"], "state": t["state"], "kind": o["kind"], "seq": o["seq"], "at": o["at"],
     "wake": o["wake"], "shown": o["shown"], "send": o["send"], "retold": o.get("retold"), "form": o["form"],
     "deferred": o.get("deferred"), "by": o.get("by"), "press": o.get("press"),
     "target": WAITING_TARGET[t["askers"][0]["thread"]]}
    for t in EVERY["tasks"].values() for o in t["outcomes"] if o["shown"] is None]}))
put("examples/lines.json", dump([DONE_LINE, DECLINE_LINE, COMMENT_LINE, SEEN_LINE, SHOWN_LINE, TELL1,
                                 dict(DONE_LINE, key=key(9), wake=True), dict(COMMENT_LINE, key=key(10), wake=False),
                                 RO_DONE, RO_DECLINED, F_DONE_LINE,
                                 dict(DECLINE_LINE, key=key(76), files=[named(CLIP, "why.mov")]),
                                 F_COMMENT_LINE, F_WORDLESS_LINE,
                                 dict(F_DONE_LINE, key=key(77), files=[named(PROOF, "a.png"), named(CLIP, "b.mov")]),
                                 DEF1, DEF2, DEF4, UNDEF, DM1, DM2,
                                 # version 12: each of the human's lines pressed, and a deferral named
                                 PR_DONE, PR_DECLINE, PR_COMMENT, pressed(F_COMMENT_LINE), PR_REOPEN, PR_DISMISS,
                                 PR_DEFER, PR_UNDEFER, PR_SEEN, DO_OVER, drawn_over(undefer_line(312, "t2"), None)]))
put("examples/kept.json", dump(KEPT_SAID + [DEF1_V, not_kept(TELL1)]))
put("examples/stage.json", dump({"v": 1, "set": SET_VERSION, "file": {"id": CLIP["id"], "kind": "video/quicktime",
                                                                      "bytes": len(CLIP["data"])}}))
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
    ("a lone surrogate in a reopen's reason", '"text":"\\ud83d"', "reopen"),
    ("a done whose files name one name twice (version 7)", None, "files"),
    ("a defer whose until is a day the calendar does not have (version 8)", '"until":"2026-02-30"', "defer"),
    ("a defer whose revision is written with a fraction (version 8)", '"revision":2.0', "defer"),
    ("a dismiss whose revision is written with a fraction (version 9)", '"revision":2.0', "dismiss"),
    ("a done pressed at a time the clock does not have (version 12)", "2026-11-27T25:00:00.000Z", "press"),
    ("a done pressed on a day the calendar does not have (version 12)", "2026-02-30T09:00:00.000Z", "press")]


def rejected():
    out = []
    for n, (why, field, form) in enumerate(REJECTED):
        k = key(200 + n)
        if form == "done":
            text = '{"v":1,"key":"%s","act":"done","task":"t1",%s,"text":"","wake":null}' % (k, field)
        elif form == "v":
            text = '{"v":1.0,"key":"%s","act":"done","task":"t1","revision":2,"text":"","wake":null}' % k
        elif form == "files":
            text = ('{"v":1,"key":"%s","act":"done","task":"t1","revision":2,"text":"","wake":null,"files":'
                    '[{"id":"%s","name":"a.png"},{"id":"%s","name":"a.png"}]}' % (k, PROOF["id"], CLIP["id"]))
        elif form == "press":
            text = jline(dict(DONE_LINE, key=k, press={"at": field}))
        elif form == "seen":
            text = '{"v":1,"key":"%s","act":"seen","task":"t1","seq":2.0}' % k
        elif form == "comment":
            text = '{"v":1,"key":"%s","act":"comment","task":"t1",%s,"wake":null}' % (k, field)
        elif form == "defer":
            parts = {"revision": '"revision":2', "until": '"until":"2099-12-10"'}
            parts[field.split(":")[0].strip('"')] = field
            text = '{"v":1,"key":"%s","act":"defer","task":"t1",%s,"text":"",%s,"wake":null}' % (
                k, parts["revision"], parts["until"])
        elif form == "dismiss":
            text = '{"v":1,"key":"%s","act":"dismiss","task":"t1",%s,"text":"already merged"}' % (k, field)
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
     "line": '{"v":1,"key":"%s","act":"reopen","task":"t1","text":""}' % key(211)}] + [
    # Version 7: a line's files (B7's §29).
    {"why": why, "home": "fixtures/done-current/after", "line": jline(dict(
        {"v": 1, "key": key(212 + i), "act": act_, "task": "t2", **({} if act_ == "comment" else {"revision": 1}),
         "text": "", "wake": None}, **more))}
    for i, (why, act_, more) in enumerate((
        ("a done with files empty", "done", {"files": []}),
        ("a done with nine files", "done", {"files": [named(PROOF, "%d.png" % n) for n in range(9)]}),
        ("a done whose file entry has more than an id and a name", "done",
         {"files": [dict(named(PROOF, "a.png"), kind="image/png")]}),
        ("a done whose file's id is not 64 lower-case hex", "done", {"files": [{"id": "A" * 64, "name": "a.png"}]}),
        ("a done whose file's name has a slash", "done", {"files": [named(PROOF, "a/b.png")]}),
        ("a comment with no words and no files", "comment", {}),
        ("a decline with no words and a file", "decline", {"files": [named(PROOF, "a.png")]})))] + [
    {"why": "a reopen with files", "home": "fixtures/done-current/after",
     "line": jline({"v": 1, "key": key(220), "act": "reopen", "task": "t1", "revision": 2, "text": "",
                    "files": [named(PROOF, "a.png")]})},
    {"why": "a seen with files", "home": "fixtures/done-current/after",
     "line": jline({"v": 1, "key": key(221), "act": "seen", "task": "t1", "seq": 1,
                    "files": [named(PROOF, "a.png")]})}] + [
    # Version 8: the two lines of B8's §38, each with a field its act does not list or without one it does.
    {"why": "a defer with files", "home": "fixtures/revise/after",
     "line": jline(dict(defer_line(222, "t1", 2), files=[named(PROOF, "a.png")]))},
    {"why": "a defer with no until", "home": "fixtures/revise/after",
     "line": jline({k: v for k, v in defer_line(223, "t1", 2).items() if k != "until"})},
    {"why": "an undefer with a revision", "home": "fixtures/revise/after",
     "line": jline(dict(undefer_line(224, "t1"), revision=2))}] + [
    # Version 9: the dismiss line of B8's §43, with a field it does not list or without one it does.
    {"why": "a dismiss with a wake", "home": "fixtures/revise/after",
     "line": jline(dict(dismiss_line(225, "t1", 2), wake=None))},
    {"why": "a dismiss with files", "home": "fixtures/revise/after",
     "line": jline(dict(dismiss_line(226, "t1", 2), files=[named(PROOF, "a.png")]))},
    {"why": "a dismiss with no revision", "home": "fixtures/revise/after",
     "line": jline({k: v for k, v in dismiss_line(227, "t1", 2).items() if k != "revision"})}] + [
    # Version 12: when a line was pressed, and the deferral it was drawn over.
    {"why": why, "home": "fixtures/revise/after", "line": jline(dict(line_, key=key(330 + i), **more))}
    for i, (why, line_, more) in enumerate((
        ("a done whose press is a bare time", DONE_LINE, {"press": PRESSED}),
        ("a done whose press is null", DONE_LINE, {"press": None}),
        ("a done whose press has no at", DONE_LINE, {"press": {}}),
        ("a done whose press has more than at", DONE_LINE, {"press": {"at": PRESSED, "proof": "x"}}),
        ("a done pressed at a time with no milliseconds", DONE_LINE, {"press": {"at": "2026-11-27T16:07:30Z"}}),
        ("a shown with a press", SHOWN_LINE, {"press": {"at": PRESSED}}),
        ("a tell with a press", TELL1, {"press": {"at": PRESSED}}),
        ("a done that names a deferral", DONE_LINE, {"deferral": None}),
        ("a dismiss that names a deferral", DM1, {"deferral": "t1.1"}),
        ("a defer whose deferral is no outcome's key", DEF1, {"deferral": "t2"}),
        ("an undefer whose deferral is an object", UNDEF, {"deferral": {"outcome": "t2.1"}})))]))
put("examples/verdicts.json", dump(
    [DONE_VERDICT, DECLINE_VERDICT, COMMENT_VERDICT, SEEN_VERDICT, SHOWN_VERDICT, TELL1_VERDICT, TELL2_VERDICT] +
    [dict(DONE_VERDICT, key=key(11 + i), told=t) for i, t in enumerate(TOLD)] +
    [{"v": 1, "key": key(2), "act": "done", "verdict": "stale", "task": "t1", "revision": 2, "state": "open"},
     {"v": 1, "key": key(7), "act": "done", "verdict": "closed", "task": "t1", "revision": 2, "state": "done"},
     {"v": 1, "key": key(8), "act": "done", "verdict": "unknown", "task": "t99"},
     {"v": 1, "key": key(1), "act": "decline", "verdict": "refused", "reason": "key-reused"},
     TELL3_VERDICT, TELL4_VERDICT, TELL8_VERDICT,
     RO_DONE_V, RO_OPEN_V, RO_STALE_V, RO_UNKNOWN_V, reopen_verdict(67, "refused", reason="too-many-open"),
     reopen_verdict(60, "refused", reason="key-reused"), F_MISSING_V, F_DONE_V] +
    # Version 8: a defer's verdicts and an undefer's.
    [DEF1_V, DEF4_V, defer_verdict(85, "stale", task="t1", revision=2, state="open"),
     defer_verdict(86, "closed", task="t1", revision=2, state="done"), defer_verdict(87, "unknown", task="t9"),
     defer_verdict(88, "refused", reason="until-past"), defer_verdict(80, "refused", reason="key-reused"),
     UNDEF_V, UNDEF_OPEN_V, defer_verdict(89, "closed", "undefer", task="t1", revision=2, state="done"),
     defer_verdict(103, "unknown", "undefer", task="t9"), defer_verdict(90, "refused", "undefer",
                                                                        reason="key-reused")] +
    # Version 9: a dismiss's verdicts.
    [DM1_V, dismiss_verdict(123, "stale", task="t1", revision=1, state="open"),
     dismiss_verdict(124, "closed", task="t1", revision=2, state="declined"), dismiss_verdict(125, "unknown", task="t9"),
     dismiss_verdict(120, "refused", reason="key-reused")] +
    # Version 12: an undefer that names a deferral which does not stand.
    [defer_verdict(310, "stale", "undefer", task="t2", revision=1, state="open")]))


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
# The third form (B7's §30), written out by hand: its five examples, a comment with no words among them, which the
# third form alone has. A third-form example carries `attached`, how many files its outcome holds.
for clause, kind, id_, agent, words, attached, text in (
        ("asker", "done", "t8", None, "the console looks like this now", 1,
         '[tasks v3] The human marked t8 done, a task you assigned: "the console looks like this now". They attached '
         '1 file. The task whole: sminos task show t8'),
        ("asker", "done", "t8", None, "", 2,
         "[tasks v3] The human marked t8 done, a task you assigned. They attached 2 files. The task whole: sminos "
         "task show t8"),
        ("subagent", "comment", "t4", AGENT_ID, "this is what I see", 1,
         '[tasks v3] The human commented on t4, a task your subagent a1b2c3d4e5f60718 assigned: "this is what I see". '
         'They attached 1 file. The task whole: sminos task show t4'),
        ("asker", "comment", "t4", None, "", 1,
         "[tasks v3] The human commented on t4, a task you assigned. They attached 1 file. The task whole: sminos "
         "task show t4"),
        ("successor", "declined", "t9", None, LONG, 1,
         '[tasks v3] The human declined t9, a task assigned by the conversation this one replaced at a /clear: "The '
         'console asked for a code; ' + "x" * 1469 + '…". They attached 1 file. Their words are cut here; the rest '
         'is in the task: sminos task show t9'),
        ("asker", "done", "t8", None, "", 8,
         "[tasks v3] The human marked t8 done, a task you assigned. They attached 8 files. The task whole: sminos "
         "task show t8")):
    EXAMPLES.append({"form": "notice", "clause": clause, "kind": kind, "task": id_, "agent": agent, "words": words,
                     "outcomeForm": 3, "attached": attached, "text": text})
# The fourth form (B8's §39), written out by hand: §39's four examples, one with no note, and one whose words are cut.
# A fourth-form example's kind is the outcome's, a comment's, and it carries `until`, the day its `deferred` names.
for clause, id_, agent, words, until, text in (
        ("asker", "t9", None, "after the release", "2026-12-10",
         '[tasks v4] The human deferred t9 until 2026-12-10, a task you assigned: "after the release". It stays open. '
         'The task whole: sminos task show t9'),
        ("asker", "t6", None, "", None,
         "[tasks v4] The human deferred t6 with no date, a task you assigned. It stays open. The task whole: sminos "
         "task show t6"),
        ("subagent", "t9", AGENT_ID, "after the release", "2026-12-10",
         '[tasks v4] The human deferred t9 until 2026-12-10, a task your subagent a1b2c3d4e5f60718 assigned: "after '
         'the release". It stays open. The task whole: sminos task show t9'),
        ("successor", "t4", None, "not this quarter", None,
         '[tasks v4] The human deferred t4 with no date, a task assigned by the conversation this one replaced at a '
         '/clear: "not this quarter". It stays open. The task whole: sminos task show t4'),
        ("asker", "t2", None, "", "2099-12-24",
         "[tasks v4] The human deferred t2 until 2099-12-24, a task you assigned. It stays open. The task whole: "
         "sminos task show t2"),
        ("asker", "t4", None, LONG, "2026-12-10",
         '[tasks v4] The human deferred t4 until 2026-12-10, a task you assigned: "The console asked for a code; ' +
         "x" * 1469 + '…". It stays open. Their words are cut here; the rest is in the task: sminos task show t4')):
    EXAMPLES.append({"form": "notice", "clause": clause, "kind": "comment", "task": id_, "agent": agent,
                     "words": words, "outcomeForm": 4, "until": until, "text": text})
# The fifth and the sixth form (B8's §44), written out by hand: §44's three examples of each. Such an example names the
# outcome's `by` (a closer that reads), and its words are the outcome's text, which neither form quotes.
CLOSER_EX = {"thread": None, "session": "5eed0000-0000-4000-8000-0000000000a2", "alias": "relay-fix",
             "project": PROJECT}
for form, kind, words, text in (
        (5, "done", "ran the migration", "[tasks v5] Another session marked %s done, %s. Its note is in the task: "
                                         "sminos task show %s"),
        (6, "comment", "", "[tasks v6] Another session reopened %s, %s. Its comment is in the task: sminos task "
                           "show %s")):
    for clause, id_, agent, says in (("asker", "t7", None, "a task you assigned"),
                                     ("subagent", "t7", AGENT_ID, "a task your subagent %s assigned" % AGENT_ID),
                                     ("successor", "t4", None,
                                      "a task assigned by the conversation this one replaced at a /clear")):
        EXAMPLES.append({"form": "notice", "clause": clause, "kind": kind, "task": id_, "agent": agent,
                         "words": words, "outcomeForm": form, "by": CLOSER_EX, "text": text % (id_, says, id_)})
for kind, how in (("done", "completed"), ("declined", "declined"), ("comment", "commented on"),
                  ("deferred", "deferred"), ("session-done", "completed"), ("session-reopen", "reopened")):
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
        (0, 0, [], 0, ""),
        # Version 8: a deferral is named by its word, `deferred`, and no day; its task is still counted open.
        (1, 0, [("done", "t7"), ("deferred", "t9")], 0,
         "Tasks you assigned to the human: 1 open (0 blocking).\n"
         "The human acted on tasks you assigned: marked t7 done; deferred t9. Read one: sminos task show t7"),
        (1, 1, [("deferred", "t9")], 0,
         "Tasks you assigned to the human: 1 open (1 blocking).\n"
         "The human acted on tasks you assigned: deferred t9. Read one: sminos task show t9"),
        # Version 9: other sessions' dones and reopens, each in a sentence of its own after the human's.
        (1, 0, [("declined", "t9"), ("session-done", "t7"), ("session-done", "t12"), ("session-reopen", "t3")], 0,
         "Tasks you assigned to the human: 1 open (0 blocking).\n"
         "The human acted on tasks you assigned: declined t9. Read one: sminos task show t9\n"
         "Other sessions marked tasks you assigned done: t7; t12. Read one: sminos task show t7\n"
         "Other sessions reopened tasks you assigned: t3. Read one: sminos task show t3"),
        (0, 0, [("session-done", "t7")], 0,
         "Other sessions marked tasks you assigned done: t7. Read one: sminos task show t7"),
        (1, 0, [("session-reopen", "t3")], 0,
         "Tasks you assigned to the human: 1 open (0 blocking).\n"
         "Other sessions reopened tasks you assigned: t3. Read one: sminos task show t3"),
        (0, 0, [("done", "t1"), ("session-done", "t2")], 1,
         "The human acted on tasks you assigned: marked t1 done. Read one: sminos task show t1\n"
         "Other sessions marked tasks you assigned done: t2 (and 1 more: sminos task waiting --mine). Read one: "
         "sminos task show t2")):
    EXAMPLES.append({"form": "start", "open": open_, "blocking": blocking,
                     "outcomes": [{"kind": k, "task": t} for k, t in words], "more": more, "text": text})
EXAMPLES.append({"form": "fork", "text": FORK})
put("grammar/texts.examples.json", dump(EXAMPLES))
# Texts close to a second- or third-form notice that no form's pattern reads (the contract's test holds each to them).
# The second form's pattern for a reader (B6's §24), and the third's (B7's §30): the second's, with the sentence of
# files after `said`, and a comment taken with no words.
V2_PATTERN = r'^\[tasks v2\] The human (?=(?:marked|declined|commented on) (t[1-9][0-9]*)[ ,])(?:marked \1 done, a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)\. The task whole|(?:marked \1 done|declined \1|commented on \1), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned): "(?:(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})+"\. The task whole|(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})*\u2026"\. Their words are cut here; the rest is in the task)): sminos task show \1$'
# The count is the second group, read by a lookahead whose greedy `.*` takes the last such sentence: the words can
# hold one, the sentence the notice adds after them is always the last.
V3_PATTERN = (V2_PATTERN.replace(r"^\[tasks v2\]", r"^\[tasks v3\]")
              .replace(r"[ ,])", r"[ ,])(?=.*\. They attached ([1-8]) files?\. )", 1)
              .replace(r"(?:marked \1 done, a task (?:", r"(?:(?:marked \1 done|commented on \1), a task (?:")
              .replace(r"\. The task whole", r"\. They attached (?:1 file|[2-8] files)\. The task whole")
              .replace(r'"\. Their words are cut', r'"\. They attached (?:1 file|[2-8] files)\. Their words are cut'))
# The fourth form's (B8's §39): the second's clause, said and tail, with the day in its word and "It stays open."
# after the words. Its first group is the task's id, its second the day, absent for a deferral with no date.
V2_QCHAR = (r'(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e'
            r'\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})')
assert V2_QCHAR + "+" in V2_PATTERN, "the fourth form quotes as the second does"
V2_CLAUSE = (r"a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent "
             r"[A-Za-z0-9_.@-]{1,128} assigned)")
assert V2_CLAUSE in V2_PATTERN
V4_PATTERN = (r"^\[tasks v4\] The human deferred (t[1-9][0-9]*) (?:until ([0-9]{4}-[0-9]{2}-[0-9]{2})|with no date), "
              + V2_CLAUSE + r"(?:\. It stays open\. The task whole|: \"" + V2_QCHAR + r"+\"\. It stays open\. The task "
              r"whole|: \"" + V2_QCHAR + r"*\u2026\"\. It stays open\. Their words are cut here; the rest is in the "
              r"task): sminos task show \1$")
# The fifth form's and the sixth's (B8's §44): the second form's clause between fixed words; one group, the id.
V5_PATTERN = (r"^\[tasks v5\] Another session marked (t[1-9][0-9]*) done, " + V2_CLAUSE +
              r"\. Its note is in the task: sminos task show \1$")
V6_PATTERN = (r"^\[tasks v6\] Another session reopened (t[1-9][0-9]*), " + V2_CLAUSE +
              r"\. Its comment is in the task: sminos task show \1$")
V2_HEAD, V3_HEAD, V4_HEAD = "[tasks v2] The human ", "[tasks v3] The human ", "[tasks v4] The human "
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
     V2_HEAD + "marked t3 done, a task you assigned. Read it: sminos task show t3"),
    # Version 7: texts close to a third-form notice.
    ("a count of 0", V3_HEAD + "marked t8 done, a task you assigned. They attached 0 files. The task whole: sminos "
                               "task show t8"),
    ("a count of 9", V3_HEAD + "marked t8 done, a task you assigned. They attached 9 files. The task whole: sminos "
                               "task show t8"),
    ("1 files", V3_HEAD + "marked t8 done, a task you assigned. They attached 1 files. The task whole: sminos task "
                          "show t8"),
    ("2 file", V3_HEAD + "marked t8 done, a task you assigned. They attached 2 file. The task whole: sminos task "
                         "show t8"),
    ("the sentence after the tail", V3_HEAD + "marked t8 done, a task you assigned. The task whole: sminos task show "
                                              "t8 They attached 1 file."),
    ("no sentence of files under the third form's label",
     V3_HEAD + 'marked t8 done, a task you assigned: "rotated". The task whole: sminos task show t8'),
    ("a decline with no words", V3_HEAD + "declined t9, a task you assigned. They attached 1 file. The task whole: "
                                          "sminos task show t9"),
    ("the sentence of files under the second form's label",
     V2_HEAD + "marked t8 done, a task you assigned. They attached 1 file. The task whole: sminos task show t8"),
    # Version 8: texts close to a fourth-form notice.
    ("a deferral with no It stays open.", V4_HEAD + 'deferred t9 until 2026-12-10, a task you assigned: "after the '
                                                    'release". The task whole: sminos task show t9'),
    ("a day that is no date", V4_HEAD + 'deferred t9 until next week, a task you assigned: "after the release". It '
                                        'stays open. The task whole: sminos task show t9'),
    ("a day written short", V4_HEAD + "deferred t9 until 2026-12-1, a task you assigned. It stays open. The task "
                                      "whole: sminos task show t9"),
    ("the tail naming another task than the word", V4_HEAD + 'deferred t9 until 2026-12-10, a task you assigned: '
                                                             '"after the release". It stays open. The task whole: '
                                                             'sminos task show t19'),
    ("neither a day nor no date", V4_HEAD + "deferred t9, a task you assigned. It stays open. The task whole: sminos "
                                            "task show t9"),
    ("an empty quotation", V4_HEAD + 'deferred t9 with no date, a task you assigned: "". It stays open. The task '
                                     'whole: sminos task show t9'),
    ("the second form's word under the fourth form's label",
     V4_HEAD + 'commented on t9, a task you assigned: "after the release". It stays open. The task whole: sminos task '
               'show t9'),
    ("a deferral under the second form's label",
     V2_HEAD + 'deferred t9 until 2026-12-10, a task you assigned: "after the release". It stays open. The task '
               'whole: sminos task show t9'),
    # Version 9: texts close to a fifth- or a sixth-form notice.
    ("the fifth form's tail after the human's word",
     "[tasks v5] The human marked t7 done, a task you assigned. Its note is in the task: sminos task show t7"),
    ("the fifth form quoting words after the clause",
     '[tasks v5] Another session marked t7 done, a task you assigned: "ran the migration". Its note is in the task: '
     'sminos task show t7'),
    ("the fifth form's two ids differing",
     "[tasks v5] Another session marked t7 done, a task you assigned. Its note is in the task: sminos task show t17"),
    ("the sixth form's tail after the human's word",
     "[tasks v6] The human reopened t7, a task you assigned. Its comment is in the task: sminos task show t7"),
    ("the sixth form quoting words after the clause",
     '[tasks v6] Another session reopened t7, a task you assigned: "it still fails". Its comment is in the task: '
     'sminos task show t7'),
    ("the sixth form's two ids differing",
     "[tasks v6] Another session reopened t7, a task you assigned. Its comment is in the task: sminos task show t70"),
    ("a done under the sixth form's label",
     "[tasks v6] Another session marked t7 done, a task you assigned. Its comment is in the task: sminos task show "
     "t7"))]))

put("grammar/texts.md", r"""# The texts (X6; the execution document's §5; from version 6, B6's §24; from version 7, B7's §30; from version
8, B8's §39; from version 9, B8's §44)

Every text the board writes for an agent is built from these fixed words, a task's id, the outcome's word, a
subagent's id, in the notice's second and third forms the human's own words for the act, and in the third how many
files they attached, and nothing else: no title, no body, no agent's comment, no subagent's name, no alias, no
file's name (D5). Nothing a session wrote, its note on a done or its comment on a reopen, is in any text.
`texts.examples.json` holds an example of each form, with the fields it was built from (a notice's: the outcome's
kind, its text as `words`, the form its door marked as `outcomeForm`, null where it marked none, and for the third
form `attached`, how many files the outcome holds, for the fourth `until`, the day its `deferred` names, null for
none; for the fifth and the sixth `by`, the closer the outcome names).

    id      = "t" pos
    pos     = %x31-39 *DIGIT                       ; a positive integer, no leading zero, no cap
    word    = "marked " id " done" / "declined " id / "commented on " id
    agent   = 1*128( ALPHA / DIGIT / "_" / "." / "@" / "-" )

## The notice (from the program `tasks`)

A notice takes the form its outcome carries: the fifth for an outcome whose `form` is 5, whose `kind` is `done` and
whose `by` reads as a closer, which a door of version 9 on makes for a done another session made; the sixth for one
whose `form` is 6, whose `kind` is `comment` and whose `by` reads, made for a reopen another session made; one marked
5 or 6 that fails either is told in the first form, in its kind's words. Else the fourth for an outcome whose
`form` is 4, which every door of the set's version 8 on marks on the outcome of a deferral, where its `deferred` is
`{"until": ...}`, a date or null (one marked 4 whose `deferred` does not read is told in the first form, in its kind's words); the third for an outcome
whose `form` is 3, which every door of the
set's version 7 on marks on the outcome of an act that carries files, where its `files` are a list of 1 to 8
records (one marked 3 whose files do not read is told in the second); the second for an outcome whose `form` is 2,
which every door of version 6 on marks on any other outcome it makes; the first for any other, an outcome a door
before version 6 made, when a note stayed on the machine, whoever sends it and whenever (a sending left due across an
upgrade, the daemon's hourly duty, a `tell`). A sender of a version before 7 tells an outcome of form 3 in the first
form, and one before 8 an outcome of form 4 likewise, as a comment; one before 9 an outcome of form 5 as the
human's done and one of form 6 as the human's comment, in the first form: less, never more.

### The fifth and the sixth form (`[tasks v5]`, `[tasks v6]`)

    notice-5  = "[tasks v5] Another session marked " id " done, " clause ". Its note is in the task: sminos task show " id
    notice-6  = "[tasks v6] Another session reopened " id ", " clause ". Its comment is in the task: sminos task show " id
    clause: the second form's (below)

Neither quotes anything a session wrote nor names the session: a notice is written with the machine's reach, not the
closing session's, and a subagent is handed it under the desk's line (the composite's D5). The note and the comment
are read in the task. A reader recognizes each (as the second's, below; its one group is the task's id):

    """ + V5_PATTERN + r"""

    """ + V6_PATTERN + r"""

### The fourth form (`[tasks v4]`)

    notice-4  = "[tasks v4] The human " word-4 ", " clause said " It stays open." tail
    word-4    = "deferred " id " until " day  /  "deferred " id " with no date"
    day       = 4DIGIT "-" 2DIGIT "-" 2DIGIT                ; the outcome's `deferred.until`, as stored
    clause, said, tail, words: the second form's (below)

The day is written as the line carried it: the composer has no locale. "It stays open." follows the words, since a
deferral could otherwise pass for a refusal. A reader recognizes one of the fourth form (as the second's, below; its
first group is the task's id, its second the day, absent for a deferral with no date):

    """ + V4_PATTERN + r"""

The pattern cannot say that the day is one the calendar has: a reader that relies on the day checks it after the
match, as it checks the words (below). The composer writes none that is not (an outcome whose day does not read is
told in the first form).

### The third form (`[tasks v3]`)

    notice-3  = "[tasks v3] The human " word ", " clause said attached tail
    attached  = " They attached 1 file."  /  " They attached " n " files."      ; n from 2 to 8: the outcome's files
    clause, said, tail, words: the second form's (below)

The third form names no file and says nothing of one but how many; a file's name stays in the store. A comment with
a file and no words (the store's `wordless` comment, its outcome's text empty) has no quotation: `said` is ".", which
the third form alone takes for a comment; the text the store keeps on such a comment, `(1 file)`, is never `words`.
A reader recognizes one of the third form (as the second's, below; its first group is the task's id, its second
how many files):

    """ + V3_PATTERN + r"""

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

### Every form

The message to a running subagent takes the asker's clause, in its outcome's form. The bridge sends it after a
first line of its own, which every message the desk sends an agent carries, and the engine frames the whole as a
message to the subagent; neither is the board's text, so a reader of a subagent's conversation matches the
notice's own line.

Which clause a notice takes: the target reached through a successor's pair (`via: "cleared"`), the successor's,
whether or not a subagent assigned the task; else, for a task that names a subagent, the subagent's; else the
asker's. The id after `show` is the word's.

A reader recognizes one of the second form (ECMAScript and Python `re` alike, whole; its one group is the
task's id, which the word and the tail name alike):

    """ + V2_PATTERN + r"""

and one of the first:

    ^\[tasks v1\] The human (?:marked (t[1-9][0-9]*) done|declined (t[1-9][0-9]*)|commented on (t[1-9][0-9]*)), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)\. Read it: sminos task show (t[1-9][0-9]*)$

The second form's pattern takes a done with or without words, a decline and a comment only with words, and the
cut tail only after words that end in "…"; the third's the same but for a comment, which it takes with or without
words, and a count of 1 to 8. `texts.near-misses.json` holds texts close to a notice that no pattern reads. The fourth form's takes a deferral with
or without words, to a day or with none. The words of a second-form notice are the JSON string's own: a reader takes the text between
`: ` and the `.` before the tail and decodes it as JSON. What the pattern cannot say, a reader that relies on it
checks after decoding: the words are at most 1,500 code points, exactly 1,500 where the tail says they were cut,
and hold no lone surrogate (the composer writes none; the pattern lets any `\u` escape through).

## The ended line (to the log of the ended thread's project, looked up when it is written; no addressee)

    ended = "tasks: " id " was " ( "completed" / "declined" / "commented on" / "deferred" / "reopened" )
            "; the conversation that assigned it has ended. It is on the board: sminos task show " id

Another session's done is `completed`, as the human's is; another session's reopen is `reopened` (version 9).

## The start line (the SessionStart hook's, from the store)

    start      = [ count ] [ LF ] [ acted ] [ LF ] [ others ] [ LF ] [ reopened ]
                                                     ; each part when it has something to say; LF only
                                                     ; between two parts that are there
    count      = "Tasks you assigned to the human: " n " open (" n " blocking)."
    acted      = "The human acted on tasks you assigned: " named *( "; " named ) [ more ] ". Read one: sminos"
                 " task show " id
    named      = word / "deferred " id                ; "deferred" from version 8
    others     = "Other sessions marked tasks you assigned done: " id *( "; " id ) [ more ] ". Read one: sminos"
                 " task show " id                     ; from version 9
    reopened   = "Other sessions reopened tasks you assigned: " id *( "; " id ) [ more ] ". Read one: sminos"
                 " task show " id                     ; from version 9
    more       = " (and " n " more: sminos task waiting --mine)"
    n          = 1*DIGIT

The start line names the first twenty waiting outcomes of the target's tasks by the store's `seq`, and `more`
counts the rest, once, in the last sentence printed. `acted` names the human's acts among them, `others` the dones
other sessions made (form 5) and `reopened` their reopens (form 6), each by its task's id, in that order; the id
after a sentence's `Read one` is its own first. A deferral is named `deferred` and its id, with no day (version 8);
its task is open, and counted in `count`. With no part the start line is empty.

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
                   ("list", LIST_SCHEMA), ("show", SHOW_SCHEMA), ("waiting", WAITING_SCHEMA),
                   ("stage", STAGE_SCHEMA), ("kept", KEPT_SCHEMA)):
    put("schema/%s.schema.json" % name, dump(body))

put("README.md", """# The Task Board's published set

What a second repository reads of the Task Board, frozen at one revision of doperpowers (contracts X1, X2, X3 and
X6 of `docs/doperpowers/specs/2026-11-27-task-board-design.md`; its child B1's execution document
`docs/doperpowers/plans/2026-11-27-task-board-b1.md`, §1 to §3 and §5, gate G1; from version 6 its child B6's,
`docs/doperpowers/plans/2026-12-01-task-board-b6-times-reopen-sort.md`, §23 and §24; from version 7 its child B7's,
`docs/doperpowers/plans/2026-12-02-task-board-b7-files-html.md`, §29 and §30; from version 8 its child B8's,
`docs/doperpowers/plans/2026-12-04-task-board-b8-defer.md`, §38 and §39, and from version 9 §43 and §44; from version
10 its child B10's, `docs/doperpowers/plans/2026-12-06-task-board-b10-delivered.md`, §53; from version 11 its child
B9's, `docs/doperpowers/plans/2026-12-06-task-board-b9-linked-files.md`, §48 and §49; from version 12 the
composite's own D4 and X1 to X3, for the hosted store's H6, this repository's #723). Every file here is
written by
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
| `schema/stage.schema.json` | what `sminos task stage` prints (version 7) |
| `schema/kept.schema.json` | one line `sminos task kept` prints (version 12): a verdict, or `not-kept` |
| `examples/state.json` | a store holding an outcome for each value of `send` and a verdict for each `told` |
| `examples/lines.json`, `verdicts.json`, `list.json`, `show.json`, `waiting.json`, `stage.json`, `kept.json` | one of each shape |
| `examples/rejected.json` | lines the schema takes and the door refuses (exit 2, nothing applied), each as the JSON text sent, with the home it is sent to |
| `examples/links.json` | the table of the writer's reading (version 11): `[{text, links: [{path, written, image}], why}]`, `links` every link the writer reads in `text`, in order |
| `examples/invalid.json` | lines the schema refuses, and the door with them (exit 2, nothing applied), in the same shape |
| `grammar/texts.md` | the notice, the ended line, the start line and what `remind` prints: their grammar and the pattern a reader matches |
| `grammar/texts.examples.json` | each form with the fields it was built from |
| `grammar/texts.near-misses.json` | texts close to a notice of the second form or a later one that no form's pattern reads |
| `fixtures/<case>/` | one step: `case.json` `{name, covers, now, session, argv, stdin, world, exit, stdout, stderr}` and, where the step needs them, `cwd` and `stdinFile`; `before/` and `after/` (each a `$SMINOS_HOME`); `src/` and `stdin.bin` where `case.json` names them |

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
  `{session, project, text, liveOnly, answer}`, `answer` what sminos's delivery gives, which the set does not cover,
  and from version 10 `event` where sminos named the event it appended, which the sending records).
  A replay sends exactly those notices and no other. From version 10 `world` may also hold `delivery`, what sminos's
  delivery keeps of each session this machine can judge, `{session: {settled: {writer: n}, receipts: {writer:
  {"<seq>": {outcome, at}}}}}`, with `revoked: {writer: [seq, …]}` beside them where a mark is wanted: a reader's
  receipts for a sending are its session's `receipts`; its event is settled where its seq is at most the writer's
  `settled` (0 for a writer not named) or among its `revoked`, and owed otherwise; a session `delivery` does not hold
  is one this machine cannot judge. A fixture with no `world` stands in nothing, and its readers find no receipt and
  judge no debt (its home knows no project's delivery).
- `after/` equals `before/` where the step changed nothing: nothing is replaced and `seq` stays.
- **Files** (version 7). A home's `tasks/files/` holds the copies (below). `cwd`, where `case.json` has it, is a
  directory of the fixture (`src`) that the replay copies and runs the command in, so an `--attach console.png` in
  `argv` names `src/console.png`; `stdinFile` is a file of the fixture whose bytes are the command's standard input,
  `stdin` then null (a file's bytes are not text). A replay compares `tasks/files/` too: the names under the home's
  are exactly those under `after/tasks/files/`, none more, and each file's bytes are equal (a temporary file left
  behind is one more name). A fixture's file is its kind's signature and a few bytes more, never a picture of
  anything; an id in an `after` is the SHA-256 of those bytes. A side with no `tasks/files/` has no file. From
  version 11 a home's `tasks/files/` may hold linked copies, `<id>.linked`, each its bytes, its kind what the readings
  below say of them; a fixture's `src/` holds the files its words link, and `stderr` what the step says of them.
- A replay runs with the machine's time zone UTC: a line that names a time (a kept linked copy's) says it there.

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
    none, or failed, once the notice was appended. From version 10 `event`, `{writer, seq}`, names the event of the
    project's log the notice is, as sminos gave it (the writer with a stream's suffix where it has one), where sminos
    gave it a sequence; absent where it did not (the event waited for its writer's head) and on every record an
    older sminos wrote.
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
- **Files** (version 7; B7's §29). A file is one of seven kinds, read from its bytes and never from a name or
  what a caller states:

  | kind | extension | its bytes | at most |
  |---|---|---|---|
  | `image/png` | `png` | `89 50 4E 47 0D 0A 1A 0A` at 0 | 16 MiB |
  | `image/jpeg` | `jpg` | `FF D8 FF` at 0 | 16 MiB |
  | `image/gif` | `gif` | `GIF87a` or `GIF89a` at 0 | 16 MiB |
  | `image/webp` | `webp` | `RIFF` at 0 and `WEBP` at 8 | 16 MiB |
  | `video/quicktime` | `mov` | `ftyp` at 4 and the brand `qt  ` at 8 | 64 MiB |
  | `video/mp4` | `mp4` | `ftyp` at 4 and at 8 a brand that is neither `qt  ` nor an image's (`avif`, `avis`, `heic`, `heix`, `heim`, `heis`, `hevc`, `hevx`, `mif1`, `msf1`) | 64 MiB |
  | `video/webm` | `webm` | `1A 45 DF A3` at 0 and `webm` within the first 64 bytes | 64 MiB |

  A copy lies at `$SMINOS_HOME/tasks/files/<id>.<extension>`, `<id>` the SHA-256 of its bytes in 64 lower-case hex,
  mode 0600 in a directory of 0700, never changed after it is written; equal bytes are one copy. The directory holds
  at most 2 GiB together, checked when a copy is made. A task holds at most 20 files, an agent's comment and an act
  of the human's at most 8. A record is `{id, name, kind, bytes}`: the name it was attached under (1 to 100
  characters, no `/` or `\\`, no control character, not `.` or `..`, distinct within its list; a Markdown image
  in the body whose last path segment is that name places the file), its kind and its size. `files` is on a task,
  on an agent's comment and on an outcome, absent or non-empty in the store; a reader gives it on every task,
  comment and outcome, `[]` where there is none, and gives a human's comment the files of the outcome it names. A
  copy no kept task names is removed by the daemon's hourly duty once it is a day old (a file staged and never named,
  one a revise replaced, a removed task's), and no other.
- **The human's files** (version 7). A surface stages each file first: `sminos task stage [F|-]` copies the bytes
  (from F, or standard input by default) and prints `{"v":1,"set":7,"file":{"id","kind","bytes"}}`
  (`schema/stage.schema.json`); exit 2 for bytes of no kind or past the bound (the message then says "larger than"),
  3 where the directory is full, 1 where the copy cannot be written. Staging is no act: it changes no task and tells
  nobody, and any caller may do it. A `done`, a `decline` and a `comment` line may then carry `files`, after `wake`:
  1 to 8 entries, each exactly `{"id", "name"}`, the names distinct (which the subset cannot say:
  `examples/rejected.json`); never an empty list, so a line with no files is byte for byte, and digest for digest,
  the line it was before version 7. Any other act with `files` refuses the whole call (exit 2). The door finds each
  named file in the store in the act's own step, after its other checks: the key; an unknown id; `closed`; `stale`;
  then `refused` with `file-missing` where a named file is not there (or is no regular file of its kind within its
  bound), kept by its key as any first verdict, nothing applied; so the same line again answers `file-missing` even
  once the file is staged again, and the surface acts again under a new key. Applied, the outcome carries the
  records (the name the line gave, the kind and size read from the copy) and `form` 3; a human's comment entry is as
  it was, its files on its outcome. A `comment` line with files may have the text `""`: its entry is then stored with
  the text `(1 file)`, or `(n files)` for more, and `wordless: true`, and its outcome's text is `""`, so a comment's
  text is never empty and no notice quotes it. A comment with no text and no files, and a decline with no text,
  refuse the whole call as before. `sminos task file <id>` prints a held file's bytes and nothing else (exit 2 for
  an id that is not one, 3 for no such file); the text form of `sminos task show` prints each file's name, kind,
  size and the path of its copy, after the body and under the comment or act that carries it. From a terminal
  that is no session, `sminos task done|decline <id> --attach F` and the human's `sminos task comment <id> --attach
  F` stage each file and name it in the line they make. A door before version 7 refuses a whole call that holds a
  line with `files` (exit 2): a surface sends one only where a reader on the same connection says `set` 7 or more.
- **Deferring** (version 8; B8's §38). The human's `defer` puts an open task off, to a day or with no date. Its line
  is `{"v","key","act":"defer","task","revision","text","until","wake"}`: `until` null or a `YYYY-MM-DD` the calendar
  has (`2026-02-30` is refused whole, exit 2: `examples/rejected.json`), `text` the note, 0 to 10,000 characters, and
  no `files`. After the key's check, its order: an unknown id; a task not open, `closed`; another revision, `stale`;
  a day not after the machine's date (the local date of the machine the store is on, read when the line is
  applied), `refused` with `until-past`, kept by its key. Applied: the task stays open at its revision; `acts` + 1;
  an outcome of the kind `comment` (an outcome's `kind` stays one of three, so every reader before this version
  reads it, as a comment), `form` 4 and its own `deferred`, `{"until"}`, and no entry in `comments`; the task's
  `deferred` is `{seq, at, until, text, outcome}`, replacing one that stood; `updatedAt`; `state`, `revision`,
  `closed`, `comments`, `agentSeq` and `seenSeq` untouched. Its wake is the line's, false where the line gives none,
  whatever the class, and a running target is told `now` whatever the class; otherwise the telling is any act's.
  `undefer` (`{"v","key","act":"undefer","task"}`) answers `unknown`, `closed`, `open` for an open task with no
  deferral standing, or `applied`: `deferred` null and `updatedAt`, and nothing else: no outcome, nothing sent.
  A done, a decline, a withdrawal and either reopen set `deferred` to null in their own step; a revise and a
  comment leave it. **A deferral stands** where the task is open, no outcome of a done or a decline and no reopen
  has a `seq` above the record's (an older sminos closes a deferred task and leaves the record), and the day is null
  or after the machine's date; nothing is written when the day comes. The readers give every task `deferred`, the
  record that stands at the read or null, and every outcome and `waiting` row its `deferred`, null but on a
  deferral's. The text form of `list` prints every open task, those whose deferral stands after the others, each
  ending `deferred until <day>` or `deferred, no date`; `show` says the same under its times and prints each
  deferral in the history; `status` (the tasks' mod's read) counts no task whose deferral stands. `sminos task defer
  <id>[@<revision>] [--until D] [--note N] [--wake|--no-wake] [--key K]` and `sminos task undefer <id> [--key K]`,
  from a terminal that is no session, are the two lines made for the human, as `done` is. A door before version 8
  refuses a whole call that holds either line (exit 2). A deferral that is to stand in this set names a day in 2099,
  so the set reads alike on any clock while it is pinned.
- **How a task closes** (version 9; B8's §43). Any session marks an open task done once its act is done:
  `sminos task done <id> --note N` inside a session, the note required, no revision, key, wake or file. The task is
  done and its `closed` carries `by`, the closer `{thread, session, alias, project}` (the session, its thread or
  null, its alias and project in the membership it had, each null where none). Where the session is the task's
  target the done is its own: the same closing is appended to the task's `closings`, and nothing else changes; nobody
  is told. Else it is another session's: `acts` + 1 and an outcome of kind `done`, its text the note, its wake true
  for a blocking task and false otherwise, `form` 5 and `by` the closer, told as the human's done with no wake choice
  would be, in the notice's fifth form. Any session reopens a done task with `sminos task reopen <id> --comment C`,
  open at the next revision, `closed` null, the comment entered; where it is not the task's target, `acts` + 1 and an
  outcome of kind `comment` with no words, wake false, `form` 6 and `by` the closer, which the comment's `outcome`
  names, told in the sixth form and never woken for. No door line makes a form-5 or form-6 outcome, so no verdict
  names one. The human's `dismiss` (`{"v","key","act":"dismiss","task","revision","text"}`, no `wake`, no `files`)
  answers `unknown`, `closed`, `stale` or `applied` (state `done`): the closing `{how: "done", seq, at, text,
  dismissed: true}`, the same appended to `closings`, a deferral ended, `updatedAt`, and nothing else: no outcome,
  nobody told. `closings` is optional in the store, never changed by a reopen of any sminos, so a closing that made
  no outcome is not lost when an older one reopens the task; a human's reopen keeps `dismissed` and `by` in its
  `was`. The readers give every outcome and `waiting` row `by`, the closer where it reads and null otherwise (the
  human's acts among them); every task `closings`, `[]` where none, each entry a dismissal (given without `by`) or a
  session's done (given without `dismissed`), the others passed over; and `closed` as stored but with `by` only where
  it reads and `dismissed` only where it is true. A closing or an outcome with no `by` that reads is the human's.
  `sminos task dismiss <id>[@<revision>] [--note N] [--key K]`, from a terminal that is no session, is the line made
  for the human. A door before version 9 refuses a whole call that holds a `dismiss` line (exit 2), and tells an
  outcome of form 5 or 6 in the first form as the human's done or comment.
- **What became of a notice** (version 10; B10's §53). The sending is recorded once, at the sending, and nothing of
  a delivery writes the store: its `seq` does not move when a notice is delivered later. sminos keeps, wherever its
  delivery settles a notice of the board's for a session, a **receipt**: a file of its own beside that session's
  delivery record (`projects/<id>/delivered/<session>.notices.json`), no part of the store or of this set,
  `{"v": 1, "notices": {writer: {"<seq>": {"outcome", "at"}}}}`, the outcome sminos's own word for the settlement
  (a push: `sent`, `woken`, or `sent?` and `woken?` where it could not confirm its write; else `recorded`, a
  refusal such as `refused-read-only` or `refused-revoked`, or a failure given up, `failed:…`) and `at` when it was
  settled (for a session MAWS runs, when a model request took it). It holds the last 512 notices of a session.
  Every reader's outcome carries `delivery`, judged at the read and never stored: null where nothing was sent as a
  notice (no sending, one `due`, a `none`, a `tell`'s, whose `queued` nothing later confirms); else, in this order,
  the receipt for the sending's `event`, in the sending's own `project` and `session` (never the task's target as it
  now stands): `delivered` or `woken` for a push, `not-delivered` for any other word, its time and its word as
  `answer`; else the sending's own `answer` where it was a push, `delivered` or `woken` as of the sending's `at`;
  else, for a sending that names an event, what sminos's delivery record of that session says of it: `unknown`
  (`at` and `answer` null) where it is no longer owed and no receipt was kept (an older sminos delivered it, or its
  receipt was dropped or lost), `owed` (`answer` the sending's) where this machine judges it still owed, which it
  does only for a session whose row in that project is its own; null where it cannot judge (a project not known
  here, a session of another machine or of none, a delivery record that does not read) and for a sending that names
  no event. A surface draws what it drew before wherever `delivery` is null. `waiting`'s rows carry none.
  `sminos task show` prints a sent notice's line with what became of it: `delivered <time>`, `woken <time>`, either
  with sminos's word in brackets where it is `sent?` or `woken?`, `owed`, `not delivered (<word>) <time>`, or `no
  longer owed; what became of it was not kept`; the sending's own answer, as before, where `delivery` is null.
- **Linked copies** (version 11; B9's §48 and §49). A body, and an agent's comment, link files as Markdown does.
  `sminos task assign`, a `revise` that gives `--body-file`, an agent's `comment` and a session's `reopen` copy each
  file their words link, as the writer reads links (below), as the file is at that moment, into
  `tasks/files/<sha256>.linked`, whatever its kind: in the files' directory under the one 2 GiB bound, written,
  published, read and swept as a file is, beneath directory descriptors, and published on its own, so a copy that
  cannot be kept costs its link alone. Its name is its own so that no sminos of before this version takes it for a
  file. Its kind is read from its bytes at each read, never from its link: one of the seven by its signature; else
  `text/plain`, where the whole decodes as UTF-8 and holds no NUL byte; else `application/octet-stream`. An image
  is at most 16 MiB and a video 64 MiB, as a file; text and any other kind 16 MiB. A task (at most 20) and an agent's
  comment (at most 8) name their linked copies in `links`, each record `{path, id, kind, bytes, at}`: the link's
  path, the copy's id and kind and size, and the step's time. `links` is absent or non-empty in the store; the
  readers give it on every task and comment, the records that read, `[]` where none, and a human's comment `[]`. A
  linked copy is no file: no `files` list names it, and the `files` lists keep their seven kinds. The hourly duty
  keeps a linked copy while a `links` list names it, and a file while a `files` list does, each by its own list.
  `sminos task file <id>` prints a linked copy's bytes where no file of that id is held; `show`'s text prints each
  record with the path of its copy, after the task's files and under the comment that carries it.

  **The writer's reading** (`examples/links.json` holds its cases). An inline link or an inline image, in a
  paragraph, a heading or a table's cell, outside every code span, inline math and HTML tag; never in a fence
  (backticks, tildes or dollars, inside a list item or a quote too, closed only by a line whose leading run is the
  opening line's), a block of HTML (to the next blank line, or for `<script>`, `<pre>`, `<style>`, `<textarea>`, a
  comment, a processing instruction or a declaration, to the line that closes it), an indented line read as code
  (columns counted with tab stops of 4), a paragraph that holds a backslash, or anything after a backtick, a dollar
  or a tag that nothing closes, or after a paragraph's start of `[` that holds `]:` (a reference definition, whose
  title is text), to the next blank line; nor in a table's row with more cells than its header. Not a link inside
  another's text, nor the other; not a reference link; not one whose source
  holds a `|`, whose `[` follows a `]`, whose text begins `^`, or, where the text holds `]:`, whose text holds a
  bracket; not one directly after a word holding `://`, `www.` or `@`. A text holding a carriage return not followed
  by a line feed holds none. The destination is read only where it is plain: at most 1,024 characters; spaces
  alone around it and around a title, which holds no line ending; every character a letter, a mark or a digit of
  any script, one of `/ . _ - ~ + @ , = :`, a space inside angle brackets (neither first nor last), or the one `#`
  that opens a line suffix. `file://` or `file://localhost` (any case) before a `/` is taken off; any other scheme
  (`[a-zA-Z][a-zA-Z0-9+.-]*:` at the start, matched in ASCII) is no path; nor is a destination beginning `//`, or an
  absolute one with a `.` or `..` part. The path is the destination with its angle brackets, that prefix and one
  line suffix (`#L42`, `#L42-L50`, `#L42C3`, `:42`, `:42:3`, matched in ASCII) off, and nothing else changed;
  `written` is the same with the suffix on. The writer reads fewer links than a surface draws, never more.

  **What the command says**, on standard error after the step and its own line: `linked: copied <path> (<size>),
  …` for the copies the step recorded, then a line for each other path in the order the links stand, `linked: not
  copied, <path>: <why>. Its link opens in the MAWS app only`, the why one of: it is a folder; it could not be read
  (the error); it is no regular file; it is larger than the bound for its kind; the board never copies from there
  (the credential places under the home and under the account's own, a devcloud host's `/etc/devcloud` and
  `/var/lib/devcloud`, the sminos home but `tasks/files/`, and the names of keys, credentials and environment files,
  each held by name and by identity); it is in a folder macOS protects, which this session does not work in; copy
  it into the project, or attach it with --attach if it is a picture or a video; the board's files are full; the copying ran out of time (15 s from the command's start); a body carries
  at most 20 copies, a comment 8; its copy could not be kept. A path that could not be read says nothing where every
  use of it names a file attached to the same task or comment, which the card opens instead. The command's own
  output and exit are what they would be with no link: a copy never refuses the write. A revise that gives a body
  keeps the record of a path whose file could not be read now (its earlier `at`), saying `linked: kept the copy of
  <path> made <time>: the file could not be read now (<why>)`; one that gives no body leaves `links` as it was. A
  step whose replace fails for want of room is made once more with no linked copy, each link then not kept. A
  session's `done` note and `withdraw` reason copy nothing: `linked: a note carries no copy of <path>: a file the
  human should open goes in a comment`. The human's words link nothing.
- **When an act was pressed** (version 12; the composite's D4). An act pressed where the task's machine cannot be
  reached waits, for days at most, and is then handed to the door. Any of the human's lines (`done`, `decline`,
  `comment`, `reopen`, `defer`, `undefer`, `dismiss`, and a surface's `seen`) may carry `press`, exactly
  `{"at": "<time>"}`, the time it was pressed in the set's one form (`YYYY-MM-DDTHH:MM:SS.mmmZ`), a time the calendar
  and the clock have (`examples/rejected.json`). A `shown` or a `tell` that holds one, or a `press` of any other
  shape, refuses the whole call (exit 2).
  - *It is no part of the line's digest*, which is taken over the line without it. The same line under its key with a
    time, with none or with another time is one press: it is answered the first verdict and changes nothing, the time
    first given kept. So is one a door of before version 12 applied with no time.
  - *What the store keeps.* Each record the act makes keeps `press: {at}` beside its own `at`: the outcome and, with
    it, the human's comment, the closing or the deferral; a reopen's record; a dismissal's closing and its entry of
    `closings`. A line with no `press` leaves none. A time later than the step's own, another machine's clock running
    ahead, is not believed: `press.at` is then the step's, so `press.at` is never after the `at` beside it. An
    `undefer` and a `seen` make no record that names a time, so theirs is kept nowhere.
  - *`at` stays the time the board recorded the act*, the step's, and so do `seq`, `updatedAt`, a sending's `since`
    and the time under the key. Whatever orders or ends by a time reads those and never `press`: the history's order
    (`seq`), the 30 days a closed task is kept and listed, the days an outcome that asked for a wake keeps its session,
    whether a sending is overdue. A deferral's day is judged by the machine's date when the line is applied
    (`until-past`), whenever it was pressed.
  - *The act's time is `press.at` where there is one, else `at`*, and that is what a surface draws. The readers give
    `press` on every outcome, every comment and every `waiting` row, null where there is none, and on a closing, an
    entry of `closings`, a reopen and a deferral where they hold one. `sminos task show` and the text form of `waiting`
    print the pressed time, with `(applied <time>)` after it where the two differ to the minute. The notices, the start
    line and the ended line name no time.

  A door before version 12 refuses a whole call that holds a line with `press` or `deferral` (exit 2): a machine sends
  either only to a door whose reader says `set` 12 or more, and to an older one hands the line without its `press`.
  An older sminos keeps the member in a store it writes, and reads the act at its `at`.
- **The deferral a line was drawn over** (version 12). A deferral moves no revision, and an `undefer` names none, so
  a line that waited could undo a deferral made since. A `defer` and an `undefer` may carry `deferral`: the key of the
  outcome of the deferral the surface showed (a reader's task gives it, `deferred.outcome`), or null where the task
  showed none. The door judges it in the act's own step, after the key, an unknown id, `closed` and a `defer`'s
  revision, and before `until-past` and an undefer's `open`: `stale`, with the task's revision and state as they
  stand, where the deferral that stands is not the one named, another or none, and nothing changes. A deferral whose
  day has come is no decision any more: until another act takes its place it matches its own key and null alike, so a
  `defer` naming either applies and an `undefer` naming either answers `open`. A line without the member is judged as
  before version 12. It is part of the line and of its digest: the same act naming another deferral, or none, under
  the same key is `key-reused`. A `stale` whose `revision` is the line's own is one the deferral decided.
- **What the door keeps for a line** (version 12). `sminos task kept` reads lines as `sminos task act` does, at most
  50, each checked alike, and prints one object a line, in their order: the verdict kept under the line's key where the
  kept digest is the line's, as the door printed it; `refused`, `key-reused`, where it is another line's; and
  `{"v":1,"key","act","verdict":"not-kept"}` where nothing is kept under the key. `not-kept` is no verdict: no store
  holds it and the door never answers it. It applies nothing, keeps nothing, sends nothing, takes no lock and makes no
  store; a file a line names is not looked for, so a surface that must fetch a press's files asks before it stages
  them. Its exits are the door's: 0 when every line was answered, 2 for a line that is no line of the door's (nothing
  is answered), 3 for a caller that is a session, 1 for a store that cannot be read or is of a newer version than the
  door writes. An answer is of the store as it stood: a line handed to the door meanwhile is answered by the door, by
  its key, all the same. A sminos before version 12 has no such verb (exit 2).
- **What `remind` prints** is `grammar/texts.md`'s `remind`: the keys line is empty when nothing waits, and a
  start line with no part prints nothing after it.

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

- **7** (2026-12-02, the Task Board's child B7): files. A record's shape and the seven kinds; `files` on a task, an
  agent's comment and an outcome, optional in the store and always given by a reader (a human's comment given its
  outcome's); a comment's `wordless`; a line's `files` on `done`, `decline` and `comment`, a comment's text empty
  only with them; the verdict `refused` with `file-missing`; `sminos task stage` and its schema; the notice's third
  form `[tasks v3]` with its pattern, examples (which carry `attached`) and near-misses; `set` 7, the schemas' `set`
  an integer of at least 7. A fixture's `case.json` may carry `cwd` and `stdinFile`, and a home `tasks/files/`,
  which a replay compares by name and byte. New fixtures: an assign with two files, a revise that replaces one by
  name and detaches another, an agent's comment with a file, `stage`, a done with a staged file, the human's comment
  with a file and words and with one and none, `file-missing`, the same line with files twice, and a `tell` of a
  third-form outcome. `examples/state.json` holds a task, an agent's comment and an outcome with files;
  `examples/show.json` a wordless comment; `examples/invalid.json` and `rejected.json` lines with files. Every
  existing fixture's `before` and `after` are as they were; a reader's answer in one says `set` 7. The store's
  `version` stays 1.
- **8** (2026-12-04, the Task Board's child B8): deferring. A task's `deferred`, optional in the store and given by
  every reader as the deferral that stands or null; an outcome's `deferred` and `form` 4, given always (null but on
  a deferral's), on a reader's outcome and a `waiting` row; the door's `defer` (its verdicts `applied`, `stale`,
  `closed`, `unknown`, `refused` with `until-past` or `key-reused`) and `undefer` (`applied`, `open`, `closed`,
  `unknown`, `refused` with `key-reused`); `sminos task defer` and `undefer`; the notice's fourth form `[tasks v4]`
  with its pattern, examples (which carry `until`) and near-misses, and the word `deferred` in the start line and
  the ended line; `set` 8 (the schemas' `set` stays an integer of at least 7). An outcome's `kind` keeps its three values.
  New fixtures: a defer to a day with a note, with no date, of a blocking task with no wake asked, with the wake
  asked of a MAWS-run asker, of a task already deferred, the same line twice, `stale`, `closed`, `unknown`,
  `until-past`; an undefer, one `open` for a task never deferred and one for a task whose day has come, one
  `closed`; a done on a deferred task; `list --json` over a deferral that stands, one whose day has come and one an
  older sminos left; a `tell` of a deferral's outcome in the fourth form; `defer` and `undefer` from a terminal; and a
  `remind` naming a deferral. Every existing fixture's `before` and `after` are as they were; a reader's answer in
  one says `set` 8 and gives `deferred`. The store's `version` stays 1.
- **9** (2026-12-05, the Task Board's child B8, its owner's rulings R49 and R50): how a task closes. A closing's
  `by` and `dismissed`, and a task's `closings`, optional in the store; an outcome's `by` and `form` 5 and 6, an
  agent's comment's `outcome` naming another session's reopen; the door's `dismiss` (its verdicts `applied`, `stale`,
  `closed`, `unknown`, `refused` with `key-reused`); a session's `done` and any session's `reopen`; `sminos task
  dismiss`; on the readers `by` on every outcome and `waiting` row and `closings` on every task, required, and a
  closing's two members, optional; the notice's fifth form `[tasks v5]` and sixth `[tasks v6]` with their patterns,
  examples (which carry `by`) and near-misses, the start line's sentences `others` and `reopened`, and the ended
  line's word `reopened`; `set` 9 (the schemas' `set` stays an integer of at least 7). An outcome's `kind`, a task's
  `state` and a closing's `how` keep their values. New fixtures: a session's done of a blocking and of a needed task
  another session asked, running; of one whose asker is stopped; of a subagent's task; of its own task; of a
  deferred task; with no note, with `--key`, and of a closed task; a reopen by a session that did not ask, its asker
  running and stopped; a session's reopen of its own task another session marked done, of one it marked done itself
  and of a dismissed one; a session's reopen of a declined task, and a `revise` and a `withdraw` by a session that
  did not ask; a `dismiss` with a note, with none and of a deferred task, `stale`, `closed`, `unknown`, the same
  line twice and another under its key; the human's reopen of a dismissed task; `sminos task dismiss` from a
  terminal and inside a session; a `tell` of a fifth-form outcome and one naming a reopen's outcome; two `remind`s
  with other sessions' acts; and `list --closed --json` and `show --json` over the three closings. Every existing
  fixture's `before` and `after` are as they were; a reader's answer in one says `set` 9 and gives `by` and
  `closings`. The store's `version` stays 1.
- **10** (2026-12-06, the Task Board's child B10, its owner's ruling R53): what became of a notice. A sent notice's
  `event`, optional in the store; on the readers `delivery` on every outcome, required, an object of `state` (one of
  `delivered`, `woken`, `owed`, `not-delivered`, `unknown`), `at` and `answer`, or null; sminos's receipt beside its
  delivery record, which is no part of the set; `show`'s line for a sent notice; `set` 10 (the schemas' `set` stays
  an integer of at least 7). A fixture's `world` may name a notice's `event` and hold `delivery`. New fixtures: a
  session's done whose notice sminos answers `owed` with its event, a stream's suffix kept, and one whose event had
  no sequence; and `show --json` over one store giving each row of the readers' rule. `examples/state.json` holds a
  sending with `event`, `examples/list.json` an outcome of each state. Every existing fixture's `before` and `after`
  are as they were; a reader's answer in one says `set` 10 and gives `delivery`. The store's `version` stays 1.
- **11** (2026-12-06, the Task Board's child B9, its owner's ruling R52): linked copies. A link's record and a task's
  and an agent's comment's `links`, optional in the store and required on the readers' tasks and comments; the
  linked copy `tasks/files/<sha256>.linked` and its kinds and bounds; `examples/links.json`, the table of the
  writer's reading; `sminos task file` for a linked copy; `set` 11 (the schemas' `set` stays an integer of at least
  7). A fixture's home may hold `.linked` copies and its `stderr` the command's lines; a replay runs in UTC. New
  fixtures: an assign whose body links a text file, a file that is no UTF-8 and a file not there; an assign whose
  body places an attached file; an agent's comment that links a file; a revise that keeps a record and copies a new
  one; a revise of the title alone; a session's reopen whose comment links a file; a session's done whose note links
  one; and `show --json` over a task and a comment with linked copies. `examples/state.json` and `show.json` hold
  linked copies. Every existing fixture's `before` and `after` are as they were; a reader's answer in one says
  `set` 11 and gives `links`. The store's `version` stays 1.
- **12** (2026-12-22, the tasks gate of the hosted store's H6): an act pressed while its machine could not be reached. A
  line's `press` on every act of the human's and on `seen`, outside the line's digest; `press` on an outcome, a human's
  comment, a closing, an entry of `closings`, a reopen and a deferral, optional in the store; on the readers `press` on
  every outcome, comment and `waiting` row, required, null where none, and optional on the others; `show` and `waiting`
  print it. A `defer`'s and an `undefer`'s `deferral`, and an undefer's verdict `stale`. `sminos task kept` with
  `schema/kept.schema.json` and `examples/kept.json`. `set` 12 (the schemas' `set` stays an integer of at least 7). No
  notice, start line or ended line changes. New fixtures: a done, a decline, a comment, a reopen, a dismissal, a
  deferral, an undefer and a `seen`, each pressed; a time ahead of the machine's clock; a day that came while its press
  waited; the same line with a time, with another and with none; an undefer and a defer naming a deferral another has
  replaced, one undone, none, and one whose day has come; an undefer that named its deferral twice, and one naming none
  under its key; `kept` over four lines, over a refusal, with no store, with a line the door refuses and inside a
  session; and `show --json` over pressed acts. `examples/state.json` holds a pressed deferral and a pressed dismissal;
  `examples/invalid.json` and `rejected.json` lines with either member. Every existing fixture's `before` and `after`
  are as they were; a reader's answer in one says `set` 12 and gives `press`. The store's `version` stays 1.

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
