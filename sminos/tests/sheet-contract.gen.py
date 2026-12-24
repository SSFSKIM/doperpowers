#!/usr/bin/env python3
"""Writes sminos/types/sheet/: the question sheet's published set (contracts X1, X2, X3, X4 and X7 of MAWS's
docs/doperpowers/specs/2026-11-23-question-sheet-design.md; this repository's plan
docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md, I1 to I7 and M1). MAWS pins a copy of the set.

Every record, every `after`, every `show.*.json` and every envelope here is written by hand from the composite's
§4.2 and the plan's tables and I7's rules, never computed by sminos_sheet or any composer: the set is the contract
the step (M2), sminos's reader and MAWS's reader are all held to, not the output of any of them (the house rule of
dx4-jobs.gen.py). What the generator does compute is bookkeeping a hand would only get wrong: a byte offset, a
file's SHA-256, the manifest. It is deterministic: fixed session ids, times and keys.

    python3 -B sheet-contract.gen.py                 # writes the set in place (sminos/types/sheet/)
    python3 -B sheet-contract.gen.py --out <dir>     # writes it into <dir> (made empty first)
    python3 -B sheet-contract.gen.py --check         # the committed set is this generator's, byte for byte

Each prints `sheet-contract: <n> cases, <m> examples, digest <sha256>`.
"""

import base64
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
SET = os.path.join(os.path.dirname(HERE), "types", "sheet")
HOME = "{HOME}"          # stands for $SMINOS_HOME in an envelope (I7)
PROJECT = "1c0de000-0000-5000-8000-0000000000aa"    # the project every question's `question` event went to
FILES = {}               # path in the set -> bytes
VERSION = 8              # MANIFEST.json's `version`: raised by a ruling of the composite's writer (README.md)


# ------------------------------------------------------------------ serialization


def dump(obj):
    """The generator's serialization of a JSON document: what M2's step output is compared in."""
    return (json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=False) + "\n").encode()


def jline(obj):
    """One inbox line as a surface writes it: compact, its keys in the order given."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def jstr(s):
    """A JSON string in an envelope's prose."""
    return json.dumps(s, ensure_ascii=False)


def block(obj):
    """The <sheet-delivery> block (I7): compact JSON, its keys as given, < > & U+2028 U+2029 escaped."""
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    for ch, esc in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), (" ", "\\u2028"), (" ", "\\u2029")):
        text = text.replace(ch, esc)
    return "<sheet-delivery>" + text + "</sheet-delivery>"


def put(path, data):
    FILES[path] = data if isinstance(data, bytes) else data.encode()


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


# A 1x1 white PNG: what a surface saves under uploads/ for a pasted image. Literal bytes, so no zlib build changes
# them; the suite checks each chunk's CRC and inflates its data.
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                    "0000000b4944415478da63f80f040009fb03fd68fa1ccc0000000049454e44ae426082")


# ------------------------------------------------------------------ schemas (I1: JSON Schema 2020-12, a subset)

T_TIME = {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\\.[0-9]{3}Z$"}
T_ID = {"type": "string", "pattern": "^q[1-9][0-9]{0,8}$"}
T_KEY = {"type": "string", "pattern": "^[A-Za-z0-9._:-]{8,128}$"}
T_UPLOAD = {"type": "string", "pattern": "^uploads/[A-Za-z0-9._-]{1,250}\\.(png|jpg|jpeg|gif|webp)$"}
T_SHA = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
T_BY = {"type": "string", "enum": ["page", "maws", "desk", "cli"]}
T_INT = {"type": "integer"}
T_INT0 = {"type": "integer", "minimum": 0}
T_INT1 = {"type": "integer", "minimum": 1}


def obj(props, required, extra=False):
    return {"type": "object", "properties": props, "required": required, "additionalProperties": extra}


def arr(items, **bounds):
    return {"type": "array", "items": items, **bounds}


T_AGENT = {"type": "string", "minLength": 1, "maxLength": 128}     # an agent id: the contract's bound, never cut
ASKER = {"oneOf": [{"type": "string", "const": "main"},
                   obj({"agentId": T_AGENT, "name": {"type": "string"}}, ["agentId", "name"])]}
RECIPIENT = {"oneOf": [{"type": "string", "const": "main"}, obj({"agentId": T_AGENT}, ["agentId"])]}
# An option's `previewFormat` (version 5; C9's Track H, V9): kept only as "html", so a record no HTML touched is what
# version 4 writes.
OPTION = obj({"label": {"type": "string"}, "description": {"type": "string"}, "preview": {"type": "string"},
              "previewFormat": {"type": "string", "const": "html"}, "recommended": {"type": "boolean"}}, ["label"])
REFERENCE_PROPS = {
    "path": {"type": "string", "minLength": 1}, "lines": arr(T_INT1, minItems=2, maxItems=2),
    "abs": {"type": "string", "minLength": 1}, "sha256": T_SHA, "bytes": T_INT0,
    "kind": {"type": "string", "enum": ["text", "image"]}, "mediaType": {"type": "string"},
    "startLine": T_INT1, "numLines": T_INT0, "totalLines": T_INT0, "size": T_INT0, "mtimeMs": T_INT0}
REFERENCE_REQ = ["path", "abs", "sha256", "bytes", "kind", "size", "mtimeMs"]
# A question's `videos` (version 6; C9's Track V, V5 and §S1): a captured video beside `references`, never in it, with
# its place among the entry's references as written; written only where the question holds one, so a record no video
# touched is what version 5 writes. Its bytes are the record's `videos/<sha256>`.
VIDEO_PROPS = {
    "place": T_INT1, "path": {"type": "string", "minLength": 1}, "abs": {"type": "string", "minLength": 1},
    "sha256": T_SHA, "bytes": T_INT1, "kind": {"type": "string", "const": "video"},
    "mediaType": {"type": "string", "enum": ["video/mp4", "video/quicktime", "video/webm"]},
    "size": T_INT0, "mtimeMs": T_INT}     # a file's time as the step read it, before 1970 negative
VIDEO_REQ = ["place", "path", "abs", "sha256", "bytes", "kind", "mediaType", "size", "mtimeMs"]
QUESTION_PROPS = {
    "id": {"$ref": "#/$defs/id"}, "revision": T_INT1, "asker": {"$ref": "#/$defs/asker"},
    "header": {"type": "string"}, "question": {"type": "string"}, "options": arr({"$ref": "#/$defs/option"}),
    "multiSelect": {"type": "boolean"}, "context": {"type": "string"},
    "references": arr({"$ref": "#/$defs/reference"}), "videos": arr({"$ref": "#/$defs/video"}, minItems=1),
    "askedAt": {"$ref": "#/$defs/time"}, "callId": {"type": "string", "minLength": 1},
    "importedFrom": obj({"callId": {"type": "string", "minLength": 1}, "index": T_INT0}, ["callId", "index"])}
QUESTION_REQ = ["id", "revision", "asker", "question", "options", "multiSelect", "references", "askedAt", "callId"]
SNAPSHOT = obj({"asker": {"$ref": "#/$defs/asker"}, "header": {"type": "string"}, "question": {"type": "string"},
                "options": arr({"type": "string"}), "multiSelect": {"type": "boolean"},
                "askedAt": {"$ref": "#/$defs/time"}}, ["asker", "question", "options", "multiSelect", "askedAt"])
def variants(common, required, shapes):
    """A discriminated shape: one closed object for each variant, the variant's own fields beside the common ones,
    so a field that belongs to another variant is refused."""
    return {"oneOf": [obj({**common, **extra}, required + extra_req) for extra, extra_req in shapes]}


T_SESSION = {"type": "string", "minLength": 1}      # an engine session id, as `session` is
# What a move adds to the record (version 3; MAWS's C8, §T1): an outcome held at a keeper change (`seam`, the
# generation it is held since) and one the fallback closed to its successor's account (`notDelivered`; `sent` where it
# had been a subagent's). Both stay in `pending`, so a reader of an earlier version reads the outcome accepted.
# What a press adds (version 4; C10, §W1): the mark a press's line carries, the time it was pressed, copied onto the
# outcome its line made; the press file's cursor; and a dismissal's `stale`, kept beside `verdicts` where a reader of
# version 3 does not look.
PRESSED = obj({"at": {"$ref": "#/$defs/time"}}, ["at"])
PRESS_CURSOR = obj({"offset": T_INT0, "skipped": T_INT0}, ["offset", "skipped"])
LATER_VERDICT = obj({"verdict": {"type": "string", "const": "stale"}, "kind": {"type": "string", "const": "dismiss"},
                     "at": {"$ref": "#/$defs/time"}, "id": {"$ref": "#/$defs/id"}, "current": T_INT1},
                    ["verdict", "kind", "at", "id", "current"])
NOT_DELIVERED = obj({"at": {"$ref": "#/$defs/time"}, "successor": T_SESSION, "sent": {"type": "boolean", "const": True}},
                    ["at", "successor"])
OUTCOME_COMMON = {
    "key": {"$ref": "#/$defs/key"}, "id": {"$ref": "#/$defs/id"}, "revision": T_INT1, "by": T_BY,
    "at": {"$ref": "#/$defs/time"}, "acceptedAt": {"$ref": "#/$defs/time"}, "batch": {"$ref": "#/$defs/key"},
    "recipient": {"$ref": "#/$defs/recipient"}, "taken": {"type": "boolean"}, "acrossStop": {"type": "boolean"},
    "question": {"$ref": "#/$defs/snapshot"}, "seam": T_INT1, "notDelivered": NOT_DELIVERED, "press": PRESSED}
OUTCOME_REQ = ["key", "kind", "id", "revision", "by", "at", "acceptedAt", "recipient", "taken", "acrossStop",
               "question"]
ANSWER_FIELDS = {"kind": {"type": "string", "const": "answer"}, "picks": arr({"type": "string"}),
                 "text": {"type": "string"}, "textFile": {"type": "string", "pattern": "^texts/[0-9a-f]{64}\\.txt$"},
                 "images": arr(T_UPLOAD)}
DISMISS_FIELDS = {"kind": {"type": "string", "const": "dismiss"}}
OUTCOME = variants(OUTCOME_COMMON, OUTCOME_REQ, [(ANSWER_FIELDS, ["picks", "text", "images"]), (DISMISS_FIELDS, [])])
# show's pending outcome: an answer's picks also as places, and in the keyed form a text cut to 500 (I4)
SHOW_OUTCOME = variants(OUTCOME_COMMON, OUTCOME_REQ, [
    ({**ANSWER_FIELDS, "picks": arr({"type": "string", "maxLength": 200}),
      "text": {"type": "string", "maxLength": 20000}, "places": arr(T_INT1),
      "textCut": {"type": "boolean", "const": True}}, ["picks", "text", "images", "places"]), (DISMISS_FIELDS, [])])
# ...and its question as the reader cuts it (I4, step 7): the state schema keeps the record's strings unbounded
CUT_ASKER = {"oneOf": [{"type": "string", "const": "main"},
                       obj({"agentId": T_AGENT, "name": {"type": "string", "maxLength": 200}}, ["agentId", "name"])]}
CUT_SNAPSHOT = obj({"asker": {"$ref": "#/$defs/cutAsker"}, "header": {"type": "string", "maxLength": 60},
                    "question": {"type": "string", "maxLength": 2000},
                    "options": arr({"type": "string", "maxLength": 200}), "multiSelect": {"type": "boolean"},
                    "askedAt": {"$ref": "#/$defs/time"}}, ["asker", "question", "options", "multiSelect", "askedAt"])
HOW = {"type": "string", "enum": ["answered", "dismissed", "withdrawn"]}
CLOSED_COMMON = {"at": {"$ref": "#/$defs/time"}, "revision": T_INT1, "asker": {"$ref": "#/$defs/asker"},
                 "header": {"type": "string"}, "question": {"type": "string"}}
DELIVERED_AT = {"deliveredAt": {"$ref": "#/$defs/time"}}      # an answer and a dismissal are delivered; no withdrawal
CLOSED = variants(CLOSED_COMMON, ["how", "at", "revision", "asker", "question"], [
    ({"how": {"type": "string", "const": "answered"}, "receipt": {"type": "string"}, "places": arr(T_INT1),
      "key": {"$ref": "#/$defs/key"}, "answer": {"type": "string"}, **DELIVERED_AT}, ["receipt", "places", "key"]),
    ({"how": {"type": "string", "const": "dismissed"}, "key": {"$ref": "#/$defs/key"}, **DELIVERED_AT}, ["key"]),
    ({"how": {"type": "string", "const": "withdrawn"}, "reason": {"type": "string"}}, [])])
SHOW_CLOSED = variants({k: v for k, v in CLOSED_COMMON.items() if k != "question"}, ["how", "at", "revision", "asker"], [
    ({"how": {"type": "string", "const": "answered"}, "receipt": {"type": "string"}, "places": arr(T_INT1),
      **DELIVERED_AT}, ["receipt", "places"]),
    ({"how": {"type": "string", "const": "dismissed"}, **DELIVERED_AT}, []),
    ({"how": {"type": "string", "const": "withdrawn"}, "reason": {"type": "string"}}, [])])
# A record's keeper (version 3; §T1): the session that keeps it, its generation, the keepers before (from the second
# keeper change), and the fallback. `show` prints each only where the record holds it.
KEEPER_PROPS = {"keeper": T_SESSION, "keeperGen": T_INT1, "formerKeepers": arr(T_SESSION, minItems=1),
                "fallback": obj({"successor": T_SESSION, "at": {"$ref": "#/$defs/time"},
                                 "why": {"type": "string", "enum": ["asked", "today"]}}, ["successor", "at", "why"])}


def verdict_shapes(extra=None, states=None):
    """The verdicts, one closed shape for each (verdict, kind) pair, its own fields required (I2): what a reader is
    owed for each refusal. `extra` adds fields to every shape; `states` maps a verdict to what `sent` reads."""
    one = lambda v, kinds, own, req: (  # noqa: E731
        {"verdict": {"type": "string", "const": v},
         "kind": {"type": "string", "enum": kinds} if len(kinds) > 1 else {"type": "string", "const": kinds[0]},
         **own, **({} if extra is None else extra),
         **({} if states is None else {"state": states.get((v, kinds[0]), states.get(v))})}, req)
    ID, KEYREF = {"id": {"$ref": "#/$defs/id"}}, {"$ref": "#/$defs/key"}
    return [one("applied", ["answer", "dismiss"], ID, ["id"]),
            one("applied", ["delivered"], {}, []),
            one("stale", ["answer"], {**ID, "current": T_INT1}, ["id", "current"]),
            one("closed", ["answer", "dismiss"],
                {**ID, "how": {"type": "string", "enum": ["answered", "dismissed", "withdrawn", "unknown"]}},
                ["id", "how"]),
            one("retracted", ["answer", "dismiss"], ID, ["id"]),
            one("retracted", ["retract"], {"target": KEYREF}, ["target"]),
            one("retracted", ["unseen"], {"by": KEYREF}, ["by"]),
            one("too-late", ["retract"], {"target": KEYREF}, ["target"])]


VERDICT = variants({"at": {"$ref": "#/$defs/time"}}, ["verdict", "kind", "at"], verdict_shapes())
QUEUED_STATE = {"state": {"type": "string", "const": "queued"}}
SENT = variants({"key": {"$ref": "#/$defs/key"}}, ["key", "kind", "state"], [
    # a queued line, by its kind: an answer or a dismissal names its question and may be cancelled; a retract names
    # its target; a delivered line names neither
    ({"kind": {"type": "string", "enum": ["answer", "dismiss"]}, "id": {"$ref": "#/$defs/id"},
      "cancelled": {"type": "boolean", "const": True}, **QUEUED_STATE}, ["id"]),
    ({"kind": {"type": "string", "const": "retract"}, "target": {"$ref": "#/$defs/key"}, **QUEUED_STATE}, ["target"]),
    ({"kind": {"type": "string", "const": "delivered"}, **QUEUED_STATE}, [])]
    + [(shape, req + ["verdict", "at"]) for shape, req in verdict_shapes(
        {"at": {"$ref": "#/$defs/time"}},
        {"applied": {"type": "string", "enum": ["accepted", "delivered"]},
         ("applied", "delivered"): {"type": "string", "const": "delivered"},     # its own key is never pending
         **{v: {"type": "string", "const": v} for v in ("stale", "closed", "retracted", "too-late")}})]
    # version 4: a dismissal's `stale`, which a key of `laterVerdicts` holds (C10, §W1)
    + [({k: v for k, v in LATER_VERDICT["properties"].items() if k != "at"} | {"at": {"$ref": "#/$defs/time"},
        "state": {"type": "string", "const": "stale"}}, ["id", "current", "verdict", "at"])])

COMMON_DEFS = {"time": T_TIME, "id": T_ID, "key": T_KEY, "asker": ASKER, "recipient": RECIPIENT, "option": OPTION,
               "snapshot": SNAPSHOT}


def schema(title, body, defs):
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": title, **body, "$defs": defs}


REFERENCE_KINDS = [{"properties": {"kind": {"const": "text"}}, "required": ["startLine", "numLines", "totalLines"]},
                   {"properties": {"kind": {"const": "image"}}, "required": ["mediaType"]}]
QUESTION_DEFS = {"reference": {**obj(REFERENCE_PROPS, REFERENCE_REQ), "oneOf": REFERENCE_KINDS},
                 "video": obj(VIDEO_PROPS, VIDEO_REQ), "question": obj(QUESTION_PROPS, QUESTION_REQ)}
STATE_SCHEMA = schema(
    "state.json: one session's sheet (plan I2). Structure, not the tool input's bounds.",
    obj({
        "v": {"type": "integer", "const": 1}, "session": {"type": "string", "minLength": 1}, "seq": T_INT0,
        "nextId": T_INT1, "inbox": obj({"offset": T_INT0, "skipped": T_INT0}, ["offset", "skipped"]),
        "questions": arr({"$ref": "#/$defs/question"}), "pending": arr({"$ref": "#/$defs/outcome"}),
        "closed": {"type": "object", "additionalProperties": {"$ref": "#/$defs/closed"}},
        "verdicts": {"type": "object", "additionalProperties": {"$ref": "#/$defs/verdict"}},
        "calls": arr({"oneOf": [obj({"callId": {"type": "string", "minLength": 1}, "result": {"type": "string"}},
                                    ["callId", "result"]),
                                obj({"callId": {"type": "string", "minLength": 1},
                                     "foreclosed": {"type": "boolean", "const": True}}, ["callId", "foreclosed"])]}),
        "log": obj({"next": T_INT1,
                    "owed": arr(obj({"n": T_INT1, "kind": {"type": "string", "enum": ["question", "answered"]},
                                     "src": {"type": "string", "pattern": "^sheet:[^:]+:q[1-9][0-9]{0,8}$"},
                                     "text": {"type": ["string", "array"], "items": {"type": "string"}},
                                     "choices": arr({"type": "string"}),
                                     "closed": {"type": "string", "enum": ["dismissed", "withdrawn", "removed"]}},
                                    ["n", "kind", "src", "text"])),
                    "projects": {"type": "object", "additionalProperties": {"type": "string"}}},
                   ["next", "owed", "projects"]),
        "import": obj({"never": {"type": "boolean"},
                       "calls": {"type": "object", "additionalProperties": arr({"$ref": "#/$defs/id"})}},
                      ["never", "calls"]),
        **KEEPER_PROPS, "press": PRESS_CURSOR,
        "laterVerdicts": {"type": "object", "additionalProperties": LATER_VERDICT}},
        ["v", "session", "seq", "nextId", "inbox", "questions", "pending", "closed", "verdicts", "calls", "log",
         "import"]),
    {**COMMON_DEFS, **QUESTION_DEFS, "outcome": OUTCOME, "closed": CLOSED, "verdict": VERDICT})

# A closed question kept whole (version 7; the composite's §3, C11): one closed shape for each way it closed, the
# question the state's own definition.
KEPT_COMMON = {"v": {"type": "integer", "const": 1}, "id": {"$ref": "#/$defs/id"}, "at": {"$ref": "#/$defs/time"},
               "question": {"$ref": "#/$defs/question"}}
KEPT_ANSWER = obj({"key": {"$ref": "#/$defs/key"}, "picks": arr({"type": "string"}), "text": {"type": "string"},
                   "images": arr(T_UPLOAD), "at": {"$ref": "#/$defs/time"}, "by": T_BY},
                  ["key", "picks", "text", "images", "at", "by"])
CLOSED_QUESTION_SCHEMA = schema(
    "closed/<id>.json: a question as it stood when it closed, with its answer (version 7)",
    variants(KEPT_COMMON, ["v", "id", "how", "at", "question"], [
        ({"how": {"type": "string", "const": "answered"}, "answer": KEPT_ANSWER}, ["answer"]),
        ({"how": {"type": "string", "const": "dismissed"}}, []),
        ({"how": {"type": "string", "const": "withdrawn"}, "reason": {"type": "string"}}, [])]),
    {"time": T_TIME, "id": T_ID, "key": T_KEY, "asker": ASKER, "option": OPTION, **QUESTION_DEFS})

LINE_PROPS = {
    "v": {"type": "integer", "const": 1}, "key": {"$ref": "#/$defs/key"},
    "kind": {"type": "string", "enum": ["answer", "dismiss", "retract", "delivered"]},
    "id": {"$ref": "#/$defs/id"}, "revision": T_INT1, "picks": arr({"type": "string"}, maxItems=12),
    "text": {"type": "string", "maxLength": 20000}, "images": arr(T_UPLOAD, maxItems=8),
    "target": {"$ref": "#/$defs/key"}, "keys": arr({"$ref": "#/$defs/key"}, minItems=1, maxItems=200),
    "batch": {"$ref": "#/$defs/key"}, "by": T_BY, "at": {"$ref": "#/$defs/time"}}
INBOX_SCHEMA = schema(
    "One inbox.jsonl line (composite §4.1; plan I3). The door takes at most 50 lines a call.",
    {"type": "object", "properties": LINE_PROPS, "required": ["v", "key", "kind", "by"],
     "additionalProperties": False,
     "oneOf": [
         {"properties": {"kind": {"const": "answer"}}, "required": ["id", "revision"],
          "oneOf": [{"properties": {"picks": {"minItems": 1}, "text": {"minLength": 1}}, "required": ["picks", "text"]},
                    {"properties": {"picks": {"minItems": 1}, "text": {"maxLength": 0}}, "required": ["picks"]},
                    {"properties": {"picks": {"maxItems": 0}, "text": {"minLength": 1}}, "required": ["text"]}]},
         {"properties": {"kind": {"const": "dismiss"}}, "required": ["id"]},
         {"properties": {"kind": {"const": "retract"}}, "required": ["target"]},
         {"properties": {"kind": {"const": "delivered"}}, "required": ["keys"]}]},
    {"time": T_TIME, "id": T_ID, "key": T_KEY})

# One line of press.jsonl (version 4; C10's §W2): today's fields with `press` and, for an answer or a dismissal,
# `bound`; the door's `at` on every one. A retract names no bound. bound.id equal to the line's id, and an answer's
# bound.revision equal to its revision, are the README's: these keywords cannot state them.
BOUND = obj({"id": {"$ref": "#/$defs/id"}, "revision": T_INT1, "digest": T_SHA}, ["id", "revision", "digest"])
PRESS_LINE_PROPS = {**LINE_PROPS,
                    "kind": {"type": "string", "enum": ["answer", "dismiss", "retract"]},
                    "press": PRESSED, "bound": BOUND}
PRESS_LINE_SCHEMA = schema(
    "One press.jsonl line (C10's §W2): a press's answer, dismissal or retract, as the door wrote it.",
    {"type": "object", "properties": PRESS_LINE_PROPS, "required": ["v", "key", "kind", "by", "press", "at"],
     "additionalProperties": False,
     "oneOf": [
         {"properties": {"kind": {"const": "answer"}}, "required": ["id", "revision", "bound"],
          "oneOf": [{"properties": {"picks": {"minItems": 1}, "text": {"minLength": 1}}, "required": ["picks", "text"]},
                    {"properties": {"picks": {"minItems": 1}, "text": {"maxLength": 0}}, "required": ["picks"]},
                    {"properties": {"picks": {"maxItems": 0}, "text": {"minLength": 1}}, "required": ["text"]}]},
         {"properties": {"kind": {"const": "dismiss"}}, "required": ["id", "bound"]},
         {"properties": {**{k: v for k, v in PRESS_LINE_PROPS.items() if k != "bound"},
                         "kind": {"const": "retract"}}, "required": ["target"], "additionalProperties": False}]},
    {"time": T_TIME, "id": T_ID, "key": T_KEY})

SHOW_REFERENCE = {**obj({**REFERENCE_PROPS, "changed": {"type": ["boolean", "null"]}}, REFERENCE_REQ + ["changed"]),
                  "oneOf": REFERENCE_KINDS}
SHOW_VIDEO = obj({**VIDEO_PROPS, "changed": {"type": ["boolean", "null"]}}, VIDEO_REQ + ["changed"])
QUEUED = obj({"key": {"$ref": "#/$defs/key"}, "kind": {"type": "string", "const": "answer"},
              "picks": arr({"type": "string"}), "text": {"type": "string"}, "images": arr(T_UPLOAD),
              "revision": T_INT1, "by": T_BY, "at": {"$ref": "#/$defs/time"}, "press": PRESSED},
             ["key", "kind", "picks", "text", "images", "revision", "by"])
SHOW_SCHEMA = schema(
    "What `sminos sheet show --json` prints (plan I4). With --keys, `open`, `hidden` and `closed` are left out and "
    "each pending outcome's `text` is its first 500 characters, with `textCut` when it was longer.",
    obj({
        "v": {"type": "integer", "const": 1}, "session": {"type": "string", "minLength": 1}, "seq": T_INT0,
        "open": arr(obj({**QUESTION_PROPS, "references": arr({"$ref": "#/$defs/reference"}),
                         "handle": {"type": "string", "pattern": "^q[1-9][0-9]{0,8}(@[1-9][0-9]*)?$"},
                         "queued": {"$ref": "#/$defs/queued"}}, QUESTION_REQ + ["handle"])),
        "hidden": arr(obj({"id": {"$ref": "#/$defs/id"}, "key": {"$ref": "#/$defs/key"}}, ["id", "key"])),
        "sent": arr({"$ref": "#/$defs/sent"}),
        "pending": arr({"$ref": "#/$defs/outcome"}),
        "closed": {"type": "object", "additionalProperties": {"$ref": "#/$defs/closed"}},
        **KEEPER_PROPS},
        ["v", "session", "seq", "sent", "pending"]),
    {**COMMON_DEFS, "reference": SHOW_REFERENCE, "queued": QUEUED, "outcome": SHOW_OUTCOME, "closed": SHOW_CLOSED,
     "sent": SENT, "snapshot": CUT_SNAPSHOT, "cutAsker": CUT_ASKER, "video": SHOW_VIDEO})

DELIVERY_SCHEMA = schema(
    "The <sheet-delivery> block (plan I7): the last line of an envelope.",
    obj({"v": {"type": "integer", "const": 1}, "keys": arr({"$ref": "#/$defs/key"}, maxItems=200),
         "answered": arr(obj({"id": {"$ref": "#/$defs/id"}, "revision": T_INT1, "picks": arr(T_INT1),
                              "text": {"type": "string", "maxLength": 500},
                              "textCut": {"type": "boolean", "const": True},
                              "textFile": {"type": "string", "minLength": 1},
                              "images": arr({"type": "string", "minLength": 1})},
                             ["id", "revision", "picks", "text", "images"])),
         "dismissed": arr({"$ref": "#/$defs/id"}), "more": {"type": "boolean", "const": True}},
        ["v", "keys", "answered", "dismissed"]),
    {"id": T_ID, "key": T_KEY})

SURFACE_SCHEMA = schema(
    "A surface's registration, $SMINOS_HOME/sheet/surfaces/<name>.json (composite §7; plan I8).",
    obj({"v": {"type": "integer", "const": 1}, "name": {"type": "string", "pattern": "^[A-Za-z0-9._-]{1,64}$"},
         "pid": T_INT1, "url": {"type": "string", "minLength": 1},
         "reach": {"type": "string", "enum": ["local", "remote"]}, "heartbeatAt": T_TIME},
        ["v", "name", "pid", "url", "reach", "heartbeatAt"]),
    {})

# The cards registration (C6.4's §S1): a machine whose endpoint carries sheets to the phone, with the projects it
# reaches. A version-1 reader passes it over by its `v`.
SURFACE_V2_SCHEMA = schema(
    "A surface's registration, version 2: a surface away from the machine, with the projects it reaches "
    "(composite §7; C6's section 7).",
    obj({"v": {"type": "integer", "const": 2}, "name": {"type": "string", "pattern": "^[A-Za-z0-9._-]{1,64}$"},
         "pid": T_INT1,
         "url": {"type": "string", "minLength": 1, "maxLength": 2000, "pattern": "^https?://[^\\s?#]+$"},
         "reach": {"type": "string", "const": "remote"}, "heartbeatAt": T_TIME,
         "projects": arr({"type": "string", "pattern": "^[A-Za-z0-9._-]{1,64}$"}, maxItems=256)},
        ["v", "name", "pid", "url", "reach", "heartbeatAt", "projects"]),
    {})

TOOL_INPUT_SCHEMA = schema(
    "The tool's input (composite §2.1 with §1's limits), without descriptions. Two rules of the whole call are "
    "not stated here: at least one of `ask` and `withdraw` non-empty, and an id at most once across both. An "
    "entry's own rules (U14: unique labels, a preview only without multiSelect, multiSelect only with options, "
    "lines in order; from version 5 a previewFormat only with a preview and a preview not marked html at most 8,000 "
    "characters) refuse that entry alone and are not stated here either (plan I6).",
    obj({"ask": arr({"$ref": "#/$defs/entry"}, minItems=1, maxItems=20),
         "withdraw": arr({"$ref": "#/$defs/id"}, minItems=1)}, []),
    {"id": T_ID,
     "entry": obj({"id": {"$ref": "#/$defs/id"}, "question": {"type": "string", "minLength": 1, "maxLength": 2000},
                   "header": {"type": "string", "maxLength": 60},
                   "options": arr({"$ref": "#/$defs/option"}, maxItems=12), "multiSelect": {"type": "boolean"},
                   "context": {"type": "string", "maxLength": 8000},
                   "references": arr({"$ref": "#/$defs/reference"}, maxItems=8)}, ["question"]),
     "option": obj({"label": {"type": "string", "minLength": 1, "maxLength": 200},
                    "description": {"type": "string", "maxLength": 500},
                    "preview": {"type": "string", "maxLength": 20000},
                    "previewFormat": {"type": "string", "enum": ["markdown", "html"]},
                    "recommended": {"type": "boolean"}}, ["label"]),
     "reference": obj({"path": {"type": "string", "minLength": 1},
                       "lines": arr({"type": "integer"}, minItems=2, maxItems=2)}, ["path"])})


# ------------------------------------------------------------------ the record's parts, written out


def session(n):
    return "5eed0000-0000-4000-8000-0000000000%02d" % n


def opt(label, description=None, recommended=False, preview=None):
    o = {"label": label}
    if description is not None:
        o["description"] = description
    if preview is not None:
        o["preview"] = preview
    if recommended:
        o["recommended"] = True
    return o


def question(id_, q, asked, call, options=(), header=None, revision=1, asker="main", multi=False, context=None,
             refs=(), imported=None):
    out = {"id": id_, "revision": revision, "asker": asker, "question": q, "options": list(options),
           "multiSelect": multi, "references": list(refs), "askedAt": asked, "callId": call}
    if header is not None:
        out["header"] = header
    if context is not None:
        out["context"] = context
    if imported is not None:
        out["importedFrom"] = imported
    return out


def snapshot(qn):
    """An outcome's copy of its question: the asker, header, text and labels at the answered revision."""
    s = {"asker": qn["asker"], "question": qn["question"], "options": [o["label"] for o in qn["options"]],
         "multiSelect": qn["multiSelect"], "askedAt": qn["askedAt"]}
    if "header" in qn:
        s["header"] = qn["header"]
    return s


def answer_out(line, qn, accepted, recipient="main", taken=False, across=False, text_file=None):
    o = {"key": line["key"], "kind": "answer", "id": qn["id"], "revision": line["revision"],
         "picks": line.get("picks", []), "text": line.get("text", ""), "images": line.get("images", []),
         "by": line["by"], "at": line["at"], "acceptedAt": accepted, "recipient": recipient, "taken": taken,
         "acrossStop": across, "question": snapshot(qn)}
    if "batch" in line:
        o["batch"] = line["batch"]
    if text_file is not None:
        o["textFile"] = text_file
    return o


def dismiss_out(line, qn, accepted, recipient="main", taken=False, across=False):
    """A dismissal's outcome, as a step of before version 8 left one pending: a record may hold it, no step makes it."""
    o = {"key": line["key"], "kind": "dismiss", "id": qn["id"], "revision": qn["revision"], "by": line["by"],
         "at": line["at"], "acceptedAt": accepted, "recipient": recipient, "taken": taken, "acrossStop": across,
         "question": snapshot(qn)}
    if "batch" in line:
        o["batch"] = line["batch"]
    return o


def said(qn, picks, text):
    """I7's line after the id, in its full-text form (no asker, no times): what Closed.answer (cut to 2,000) and the
    log's `answered` event (whole) keep of an answer."""
    head = jstr(qn["question"][:200] + ("…" if len(qn["question"]) > 200 else "")) + " → "
    labels = [p[:200] + ("…" if len(p) > 200 else "") for p in picks]
    if labels:
        return head + ", ".join(labels) + "." + (" Their text: " + jstr(text) if text else "")
    return head + "their text: " + jstr(text)


def closed_answered(qn, line, at):
    picks, text = line.get("picks", []), line.get("text", "")
    labels = [o["label"] for o in qn["options"]]
    c = {"how": "answered", "at": at, "revision": line["revision"], "asker": qn["asker"],
         "question": qn["question"][:200], "receipt": ", ".join(picks) if picks else text[:80],
         "places": [labels.index(p) + 1 for p in picks], "key": line["key"], "answer": said(qn, picks, text)[:2000]}
    if "header" in qn:
        c["header"] = qn["header"]
    return c


def closed_other(qn, how, at, key=None):
    c = {"how": how, "at": at, "revision": qn["revision"], "asker": qn["asker"], "question": qn["question"][:200]}
    if "header" in qn:
        c["header"] = qn["header"]
    if key is not None:
        c["key"] = key
    return c


def whole(qn, short, out=None):
    """`closed/<id>.json` (version 7): the question as the record held it, how and when it closed (its short form's)
    and, for an answer, the outcome's own words; its `at` is when the person gave it, a press's the time it was
    pressed unless that is after the outcome's."""
    doc = {"v": 1, "id": qn["id"], "how": short["how"], "at": short["at"], "question": qn}
    if "reason" in short:
        doc["reason"] = short["reason"]
    if short["how"] == "answered":
        pressed = out.get("press", {}).get("at", out["at"])
        doc["answer"] = {"key": out["key"], "picks": out["picks"], "text": out["text"], "images": out["images"],
                         "at": min(pressed, out["at"]), "by": out["by"]}
    return doc


def closings(before, after):
    """The `closed/<id>.json` a step leaves in a record (version 7), {id: document}, by the composite's rule: each
    question `before` holds open and `after` holds closed is kept whole. A case writes both states out by hand; this
    much follows from them, and is written for every case alike so none can lack it."""
    out = {}
    for id_, short in after["closed"].items():
        if id_ not in (before or {"closed": {}})["closed"]:
            qn = next(q for q in before["questions"] if q["id"] == id_)
            pending = next((o for o in after["pending"] if o["key"] == short.get("key")), None)
            out[id_] = whole(qn, short, pending)
    return out


def V(verdict, kind, at, **f):
    return {"verdict": verdict, "kind": kind, "at": at, **f}


def owed_question(n, sess, qn):
    return {"n": n, "kind": "question", "src": "sheet:%s:%s" % (sess, qn["id"]), "text": [qn["question"]],
            "choices": [o["label"] for o in qn["options"]]}


def owed_answered(n, sess, qn, line):
    return {"n": n, "kind": "answered", "src": "sheet:%s:%s" % (sess, qn["id"]),
            "text": said(qn, line.get("picks", []), line.get("text", ""))}


def owed_closed(n, sess, qn, how):
    return {"n": n, "kind": "answered", "src": "sheet:%s:%s" % (sess, qn["id"]), "text": how, "closed": how}


def record(sess, seq, next_id, offset, questions=(), pending=(), closed=None, verdicts=None, log_next=None,
           owed=(), projects=None, calls=(), skipped=0, never=False, imports=None, keeper=None, press=None, later=None):
    """A record's state.json. `keeper`: what a move added (version 3, §T1), {keeper, keeperGen, formerKeepers,
    fallback}, each member only where the record holds it. `press` ({offset, skipped}) and `later` (laterVerdicts):
    what a press added (version 4, C10's §W1), each only where the record holds it."""
    more = dict(keeper or {})
    if press is not None:
        more["press"] = press
    if later:
        more["laterVerdicts"] = dict(later)
    return {"v": 1, "session": sess, "seq": seq, "nextId": next_id, "inbox": {"offset": offset, "skipped": skipped},
            "questions": list(questions), "pending": list(pending), "closed": dict(closed or {}),
            "verdicts": dict(verdicts or {}), "calls": list(calls),
            "log": {"next": log_next if log_next is not None else next_id, "owed": list(owed),
                    "projects": dict(projects if projects is not None else
                                     {"q%d" % i: PROJECT for i in range(1, next_id)})},
            "import": {"never": never, "calls": dict(imports or {})}, **more}


def L(key, kind, by, at, **f):
    """An inbox line, its keys in the order a surface writes them."""
    out = {"v": 1, "key": key, "kind": kind}
    for k in ("id", "revision", "picks", "text", "images", "target", "keys", "batch"):
        if k in f:
            out[k] = f[k]
    out["by"], out["at"] = by, at
    return out


def inbox(lines):
    return "".join(x if isinstance(x, str) else jline(x) + "\n" for x in lines)


def P(key, kind, by, at, pressed, bound=None, **f):
    """A press's line as the door writes it into press.jsonl (version 4, C10's §W2): today's fields, then `press`,
    `bound` and the door's `at`."""
    out = {"v": 1, "key": key, "kind": kind}
    for k in ("id", "revision", "picks", "text", "images", "target", "keys", "batch"):
        if k in f:
            out[k] = f[k]
    out["by"], out["press"] = by, {"at": pressed}
    if bound is not None:
        out["bound"] = bound
    out["at"] = at
    return out


def bound_of(qn, revision=None, digest=None):
    """A bound naming a question: its id, the revision shown (the question's own unless given) and a digest (the
    question's own, by this generator's canonical writer, unless given)."""
    return {"id": qn["id"], "revision": qn["revision"] if revision is None else revision,
            "digest": question_digest(qn) if digest is None else digest}


# ------------------------------------------------------------------ the digest (version 4, C10's §W3)
#
# The generator's own canonical writer: RFC 8785 for the value §W3 names, written character by character, so the
# digests it gives are not the step's (sminos_sheet.question_digest) checked against itself.

MAX_SAFE = 9007199254740991


class NoDigest(Exception):
    pass


def canon(v):
    if v is None:
        return "null"
    if v is True or v is False:
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        if v != v or v in (float("inf"), float("-inf")) or v != int(v) or not 0 <= int(v) <= MAX_SAFE:
            raise NoDigest(v)
        return "%d" % int(v)
    if isinstance(v, str):
        short = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f",
                 "\r": "\\r"}
        return '"' + "".join(short.get(c) or ("\\u%04x" % ord(c) if ord(c) < 0x20 else c) for c in v) + '"'
    if isinstance(v, list):
        return "[" + ",".join(canon(x) for x in v) + "]"
    return "{" + ",".join(canon(k) + ":" + canon(v[k]) for k in sorted(v)) + "}"


def fffd(v):
    """Every lone UTF-16 surrogate in a value's strings written as U+FFFD."""
    if isinstance(v, str):
        return "".join("\ufffd" if 0xD800 <= ord(c) <= 0xDFFF else c for c in v)
    if isinstance(v, list):
        return [fffd(x) for x in v]
    if isinstance(v, dict):
        return {k: fffd(x) for k, x in v.items()}
    return v


def bound_value(qn):
    """§W3's value of a question as the record holds it."""
    qn = fffd(qn)
    a = qn["asker"]
    if a != "main" and "name" not in a:
        raise NoDigest("an agent asker with no name")
    return {"id": qn["id"], "revision": qn["revision"],
            "asker": "main" if a == "main" else {"agentId": a["agentId"], "name": a["name"]},
            "question": qn["question"], "header": qn.get("header"),
            "options": [{"label": o["label"], "description": o.get("description"), "preview": o.get("preview"),
                         "recommended": o.get("recommended") is True} for o in qn["options"]],
            "multiSelect": qn["multiSelect"], "context": qn.get("context"), "askedAt": qn["askedAt"],
            "callId": qn["callId"],
            "references": [{"sha256": r["sha256"], "path": r["path"], "kind": r["kind"], "lines": r.get("lines"),
                            "startLine": r.get("startLine"), "numLines": r.get("numLines"),
                            "mediaType": r.get("mediaType")} for r in qn["references"]]}


def canonical_of(qn):
    """The exact text a question's digest is taken over, or None where it has none."""
    try:
        return canon(bound_value(qn))
    except NoDigest:
        return None


def question_digest(qn):
    c = canonical_of(qn)
    return None if c is None else sha(c.encode("utf-8"))


def drain(keys, running=()):
    return {"event": "drain", "runner": "terminal", "remote": False,
            "agents": {"running": list(running), "direct": True}, "acked": [], "keys": list(keys)}


def start(source, asks=(), floor=None):
    s = {"source": source, "today": {"definite": True, "asks": list(asks)}}
    if floor is not None:
        s["floor"] = floor
    return {"event": "start", "runner": "terminal", "remote": False, "agents": {"running": [], "direct": True},
            "acked": [], "start": s}


# What `show --json` prints for one: written per case below, from these parts.

def shown(qn, queued=None):
    s = dict(qn)
    s["references"] = [dict(r, changed=True) for r in qn["references"]]    # the fixtures' files exist nowhere
    if "videos" in qn:
        s["videos"] = [dict(v, changed=True) for v in qn["videos"]]         # so do their recordings (version 6)
    s["handle"] = qn["id"] if qn["revision"] == 1 else "%s@%d" % (qn["id"], qn["revision"])
    if queued is not None:
        s["queued"] = {"key": queued["key"], "kind": "answer", "picks": queued.get("picks", []),
                       "text": queued.get("text", ""), "images": queued.get("images", []),
                       "revision": queued["revision"], "by": queued["by"]}
        if "at" in queued:
            s["queued"]["at"] = queued["at"]
        if "press" in queued:
            s["queued"]["press"] = queued["press"]
    return s


def q_sent(line, cancelled=False):
    s = {"key": line["key"], "kind": line["kind"], "state": "queued"}
    if "id" in line:
        s["id"] = line["id"]
    if "target" in line:
        s["target"] = line["target"]
    if cancelled:
        s["cancelled"] = True
    return s


def v_sent(key, state, verdict):
    return {"key": key, "state": state, **verdict}


def shown_closed(c):
    return {k: c[k] for k in ("how", "at", "revision", "asker", "header", "receipt", "places", "deliveredAt", "reason")
            if k in c}


def shown_pending(o):
    """A pending outcome as show prints it: an answer's picks also as places; each string under its cut (I4), which
    none of the fixtures' outcomes reaches."""
    s = dict(o)
    if o["kind"] == "answer":
        s["places"] = [o["question"]["options"].index(p) + 1 for p in o["picks"]]
    return s


def show(sess, seq, open_=(), hidden=(), sent=(), pending=(), closed=None, keeper=None):
    return {"v": 1, "session": sess, "seq": seq, "open": list(open_), "hidden": list(hidden),
            "sent": sorted([s for s in sent if s["state"] != "queued"], key=lambda s: s["key"])
            + [s for s in sent if s["state"] == "queued"],
            "pending": [shown_pending(o) for o in pending],
            "closed": {k: shown_closed(v) for k, v in (closed or {}).items()}, **(keeper or {})}


CASES = []


def case(name, covers, n, now, event, verdicts, before, after, show_before, show_after, as_=None, earlier=None):
    """One fixture. `before` and `after`: {path under sheet/<session>/: bytes or a document}, or None for a $SMINOS_HOME
    with no record; a path that begins `/` is under the $SMINOS_HOME's sheet/ instead (another record, a pointer).
    `after` gains what the step's closings leave (`closings`).
    `as_`: the stepping session, where it is not the record's storage session (version 3's `as`). `earlier`: (before,
    after), the models a reader of version 3 computes from each side (version 4's cases, C10's J10)."""
    sess = session(n)
    CASES.append(name)
    base = "fixtures/%s/" % name
    c = {"name": name, "covers": covers, "session": sess, "now": now, "event": event, "verdicts": verdicts}
    if as_ is not None:
        c["as"] = as_
    put(base + "case.json", dump(c))
    kept = closings((before or {}).get("state.json"), after["state.json"])
    after = {**after, **{"closed/%s.json" % i: doc for i, doc in kept.items()}}
    for side, files in (("before", before), ("after", after)):
        for path, data in sorted((files or {}).items()):
            where = "%s%s/sheet%s" % (base, side, path) if path.startswith("/") else \
                "%s%s/sheet/%s/%s" % (base, side, sess, path)
            put(where, dump(data) if isinstance(data, dict) else data)
    put(base + "show.before.json", dump(show_before))
    put(base + "show.after.json", dump(show_after))
    if earlier is not None:
        put(base + "earlier.before.json", dump(earlier[0]))
        put(base + "earlier.after.json", dump(earlier[1]))


def offset(*parts):
    return len(inbox(parts).encode())


# ------------------------------------------------------------------ the fixtures (plan M1's table)

AUTH = "Which auth method should the login use?"
AUTH_OPTS = [opt("OAuth", "The provider's flow; nothing stored here.", recommended=True),
             opt("Passkeys", "WebAuthn; needs a fallback on old devices."), opt("Magic link")]
SHIP = "Ship the migration today?"
YES_NO = [opt("Yes", recommended=True), opt("No")]
EMPTY_Q = "What should the empty state say?"
CACHE = "Should the cache key include the locale?"


def q_auth(n=1, revision=1, asker="main", multi=False):
    return question("q%d" % n, AUTH, "2026-11-23T09:01:00.000Z", "toolu_01Auth%04d" % n, AUTH_OPTS, "Auth method",
                    revision=revision, asker=asker, multi=multi)


def q_ship(n=2, revision=1, asker="main"):
    return question("q%d" % n, SHIP, "2026-11-23T09:02:00.000Z", "toolu_01Ship%04d" % n, YES_NO, "Migration",
                    revision=revision, asker=asker)


def q_empty(n=3, revision=1, asker="main"):
    return question("q%d" % n, EMPTY_Q, "2026-11-23T09:03:00.000Z", "toolu_01Empt%04d" % n, (), "Empty state",
                    revision=revision, asker=asker)


# 1 · empty
S = session(1)
NOW = "2026-11-23T09:00:00.000Z"
case("empty", "a new record: a start on a session with none", 1, NOW, start("startup"), {},
     None, {"state.json": record(S, 1, 1, 0), "inbox.jsonl": b""}, None,
     show(S, 1))

# 2 · answer-applied
S, NOW = session(2), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
a = L("page-0201a001", "answer", "page", "2026-11-23T09:59:58.120Z", id="q1", revision=1, picks=["OAuth"],
      text="OAuth first; passkeys later.", images=["uploads/sketch.png"])
off = offset(a)
before = {"state.json": record(S, 4, 3, 0, [q1, q2]), "inbox.jsonl": inbox([a]), "uploads/sketch.png": PNG}
out = answer_out(a, q1, NOW)
after = {"state.json": record(S, 5, 3, off, [q2], [out], {"q1": closed_answered(q1, a, NOW)},
                              {a["key"]: V("applied", "answer", NOW, id="q1")}, 4, [owed_answered(3, S, q1, a)]),
         "inbox.jsonl": inbox([a]), "uploads/sketch.png": PNG}
case("answer-applied", "§4.2 row 1: an answer to an open question at its revision, a pick with text and an image",
     2, NOW, drain([a["key"]]), {a["key"]: V("applied", "answer", NOW, id="q1")}, before, after,
     show(S, 4, [shown(q1, a), shown(q2)], sent=[q_sent(a)]),
     show(S, 5, [shown(q2)], sent=[v_sent(a["key"], "accepted", V("applied", "answer", NOW, id="q1"))],
          pending=[out], closed={"q1": closed_answered(q1, a, NOW)}))

# 3 · answer-stale
S, NOW = session(3), "2026-11-23T10:00:00.000Z"
q1 = question("q1", AUTH, "2026-11-23T09:30:00.000Z", "toolu_01Auth0003", AUTH_OPTS[:2], "Auth method", revision=2)
a = L("page-0301a001", "answer", "page", "2026-11-23T09:59:58.000Z", id="q1", revision=1, picks=["OAuth"])
before = {"state.json": record(S, 6, 2, 0, [q1]), "inbox.jsonl": inbox([a])}
vd = V("stale", "answer", NOW, id="q1", current=2)
after = {"state.json": record(S, 7, 2, offset(a), [q1], verdicts={a["key"]: vd}), "inbox.jsonl": inbox([a])}
case("answer-stale", "§4.2 row 2: an answer to revision 1 of a question at revision 2", 3, NOW, drain([a["key"]]),
     {a["key"]: vd}, before, after,
     show(S, 6, [shown(q1, a)], sent=[q_sent(a)]),
     show(S, 7, [shown(q1)], sent=[v_sent(a["key"], "stale", vd)]))

# 4 · two-surfaces
S, NOW = session(4), "2026-11-23T10:00:00.000Z"
q1 = q_ship(1)
a = L("page-0401a001", "answer", "page", "2026-11-23T09:59:50.000Z", id="q1", revision=1, picks=["Yes"])
b = L("cli-0401b002", "answer", "cli", "2026-11-23T09:59:55.000Z", id="q1", revision=1, picks=["No"],
      text="not before the review")
before = {"state.json": record(S, 2, 2, 0, [q1]), "inbox.jsonl": inbox([a, b])}
out = answer_out(a, q1, NOW)
va, vb = V("applied", "answer", NOW, id="q1"), V("closed", "answer", NOW, id="q1", how="answered")
after = {"state.json": record(S, 3, 2, offset(a, b), [], [out], {"q1": closed_answered(q1, a, NOW)},
                              {a["key"]: va, b["key"]: vb}, 3, [owed_answered(2, S, q1, a)]),
         "inbox.jsonl": inbox([a, b])}
case("two-surfaces", "§4.2 rows 1 and 3: two answers to one question in one tail, from page and cli; the first "
     "applied wins", 4, NOW, drain([a["key"], b["key"]]), {a["key"]: va, b["key"]: vb}, before, after,
     show(S, 2, [shown(q1, a)], sent=[q_sent(a), q_sent(b)]),
     show(S, 3, [], sent=[v_sent(a["key"], "accepted", va), v_sent(b["key"], "closed", vb)], pending=[out],
          closed={"q1": closed_answered(q1, a, NOW)}))

# 5 · closed-withdrawn
S, NOW = session(5), "2026-11-23T10:00:00.000Z"
q1, q2, q3 = q_auth(1), q_ship(2), q_empty(3)
cl = {"q2": closed_other(q2, "withdrawn", "2026-11-23T09:20:00.000Z"),
      "q3": closed_other(q3, "withdrawn", "2026-11-23T09:21:00.000Z")}
a = L("page-0501a001", "answer", "page", "2026-11-23T09:59:50.000Z", id="q2", revision=1, picks=["Yes"])
d = L("page-0501a002", "dismiss", "page", "2026-11-23T09:59:51.000Z", id="q2")
before = {"state.json": record(S, 5, 4, 0, [q1], closed=cl, log_next=6), "inbox.jsonl": inbox([a, d])}
va = V("closed", "answer", NOW, id="q2", how="withdrawn")
vd = V("closed", "dismiss", NOW, id="q2", how="withdrawn")
after = {"state.json": record(S, 6, 4, offset(a, d), [q1], closed=cl, verdicts={a["key"]: va, d["key"]: vd},
                              log_next=6),
         "inbox.jsonl": inbox([a, d])}
case("closed-withdrawn", "§4.2 row 3: an answer and a dismissal for a withdrawn question; show's closed reads "
     "withdrawn for q3, which no line ever touched", 5, NOW, drain([a["key"], d["key"]]),
     {a["key"]: va, d["key"]: vd}, before, after,
     show(S, 5, [shown(q1)], sent=[q_sent(a), q_sent(d)], closed=cl),
     show(S, 6, [shown(q1)], sent=[v_sent(a["key"], "closed", va), v_sent(d["key"], "closed", vd)], closed=cl))

# 6 · dismiss-applied
S, NOW = session(6), "2026-11-23T10:00:00.000Z"
q1 = question("q1", AUTH, "2026-11-23T09:30:00.000Z", "toolu_01Auth0006", AUTH_OPTS, "Auth method", revision=2)
q2 = q_ship(2)
d = L("page-0601d001", "dismiss", "page", "2026-11-23T09:59:58.000Z", id="q1")
before = {"state.json": record(S, 7, 3, 0, [q1, q2]), "inbox.jsonl": inbox([d])}
vd = V("applied", "dismiss", NOW, id="q1")
cl = {"q1": closed_other(q1, "dismissed", NOW, d["key"])}
after = {"state.json": record(S, 8, 3, offset(d), [q2], [], cl, {d["key"]: vd}, 4,
                              [owed_closed(3, S, q1, "dismissed")]),
         "inbox.jsonl": inbox([d])}
case("dismiss-applied", "§4.2 row 4: a dismissal of an open question, whatever its revision; hidden while queued, "
     "then closed with nothing pending (version 8)",
     6, NOW, drain([d["key"]]), {d["key"]: vd}, before, after,
     show(S, 7, [shown(q2)], [{"id": "q1", "key": d["key"]}], [q_sent(d)]),
     show(S, 8, [shown(q2)], sent=[v_sent(d["key"], "delivered", vd)], closed=cl))

# 7 · retract-queued
S, NOW = session(7), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
a1 = L("page-0701a001", "answer", "page", "2026-11-23T09:59:40.000Z", id="q1", revision=1, picks=["Passkeys"])
r1 = L("page-0701r002", "retract", "page", "2026-11-23T09:59:41.000Z", target=a1["key"])
a2 = L("page-0701a003", "answer", "page", "2026-11-23T09:59:42.000Z", id="q2", revision=1, picks=["Yes"])
r2 = L("page-0701r004", "retract", "page", "2026-11-23T09:59:43.000Z", target=a2["key"])
a3 = L("page-0701a005", "answer", "page", "2026-11-23T09:59:44.000Z", id="q2", revision=1, picks=["No"],
       text="after the freeze")
tail = [a1, r1, a2, r2, a3]
before = {"state.json": record(S, 3, 3, 0, [q1, q2]), "inbox.jsonl": inbox(tail)}
out = answer_out(a3, q2, NOW)
vs = {a1["key"]: V("retracted", "answer", NOW, id="q1"), r1["key"]: V("retracted", "retract", NOW, target=a1["key"]),
      a2["key"]: V("retracted", "answer", NOW, id="q2"), r2["key"]: V("retracted", "retract", NOW, target=a2["key"]),
      a3["key"]: V("applied", "answer", NOW, id="q2")}
cl = {"q2": closed_answered(q2, a3, NOW)}
after = {"state.json": record(S, 4, 3, offset(*tail), [q1], [out], cl, vs, 4, [owed_answered(3, S, q2, a3)]),
         "inbox.jsonl": inbox(tail)}
case("retract-queued", "§4.2 row 5: a retract after its target (cancelled before the step), and an edit (a retract "
     "and a new answer)", 7, NOW, drain([x["key"] for x in tail]), vs, before, after,
     show(S, 3, [shown(q1), shown(q2, a3)],
          sent=[q_sent(a1, True), q_sent(r1), q_sent(a2, True), q_sent(r2), q_sent(a3)]),
     show(S, 4, [shown(q1)], sent=[v_sent(k, "accepted" if k == a3["key"] else "retracted", v) for k, v in vs.items()],
          pending=[out], closed=cl))

# 8 · retract-too-late
S, NOW = session(8), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), question("q2", SHIP, "2026-11-23T09:30:00.000Z", "toolu_01Ship0008", YES_NO, "Migration",
                             revision=2)
T0 = "2026-11-23T09:40:00.000Z"
k1 = L("page-0801a001", "answer", "page", "2026-11-23T09:39:00.000Z", id="q1", revision=1, picks=["OAuth"])
k2 = L("page-0801a002", "answer", "page", "2026-11-23T09:39:10.000Z", id="q2", revision=1, picks=["Yes"])
r1 = L("page-0801r003", "retract", "page", "2026-11-23T09:59:40.000Z", target=k1["key"])
r2 = L("page-0801r004", "retract", "page", "2026-11-23T09:59:41.000Z", target=k2["key"])
dl = L("maws-0801d005", "delivered", "maws", "2026-11-23T09:59:42.000Z", keys=[k1["key"]])
r3 = L("page-0801r006", "retract", "page", "2026-11-23T09:59:43.000Z", target=dl["key"])
r4 = L("page-0801r007", "retract", "page", "2026-11-23T09:59:44.000Z", target=r1["key"])
tail = [r1, r2, dl, r3, r4]
out1 = answer_out(k1, q1, T0)
vk1, vk2 = V("applied", "answer", T0, id="q1"), V("stale", "answer", T0, id="q2", current=2)
cl0 = {"q1": closed_answered(q1, k1, T0)}
before = {"state.json": record(S, 9, 3, offset(k1, k2), [q2], [out1], cl0, {k1["key"]: vk1, k2["key"]: vk2}, 4),
          "inbox.jsonl": inbox([k1, k2] + tail)}
vs = {r1["key"]: V("too-late", "retract", NOW, target=k1["key"]),
      r2["key"]: V("too-late", "retract", NOW, target=k2["key"]),
      dl["key"]: V("applied", "delivered", NOW),
      r3["key"]: V("too-late", "retract", NOW, target=dl["key"]),
      r4["key"]: V("too-late", "retract", NOW, target=r1["key"])}
cl1 = {"q1": dict(closed_answered(q1, k1, T0), deliveredAt=NOW)}
after = {"state.json": record(S, 10, 3, offset(k1, k2, *tail), [q2], [], cl1,
                              {k1["key"]: vk1, k2["key"]: vk2, **vs}, 4),
         "inbox.jsonl": inbox([k1, k2] + tail)}
case("retract-too-late", "§4.2 row 6: a retract of a target an earlier step applied, and of one it refused as "
     "stale; a retract that names a retract, and one that names a delivered line, both too-late", 8, NOW,
     drain([x["key"] for x in tail]), vs, before, after,
     show(S, 9, [shown(q2)], sent=[v_sent(k1["key"], "accepted", vk1), v_sent(k2["key"], "stale", vk2)]
          + [q_sent(x) for x in tail], pending=[out1], closed=cl0),
     show(S, 10, [shown(q2)], sent=[v_sent(k1["key"], "delivered", vk1), v_sent(k2["key"], "stale", vk2)]
          + [v_sent(k, "delivered" if k == dl["key"] else "too-late", v) for k, v in vs.items()], closed=cl1))

# 9 · retract-unseen
S, NOW = session(9), "2026-11-23T10:00:00.000Z"
q1 = q_auth(1)
KX = "page-0901a0ff"
r = L("page-0901r001", "retract", "page", "2026-11-23T09:59:40.000Z", target=KX)
before = {"state.json": record(S, 2, 2, 0, [q1]), "inbox.jsonl": inbox([r])}
vs = {KX: V("retracted", "unseen", NOW, by=r["key"]), r["key"]: V("retracted", "retract", NOW, target=KX)}
after = {"state.json": record(S, 3, 2, offset(r), [q1], verdicts=vs), "inbox.jsonl": inbox([r])}
case("retract-unseen", "U1: a retract whose target no line carried cancels it in advance: the target's own "
     "verdict, kind unseen, and its entry in sent", 9, NOW, drain([r["key"], KX]), vs, before, after,
     show(S, 2, [shown(q1)], sent=[q_sent(r)]),
     show(S, 3, [shown(q1)], sent=[v_sent(k, "retracted", v) for k, v in vs.items()]))

# 10 · retract-unseen-late
S, NOW = session(10), "2026-11-23T10:05:00.000Z"
T0 = "2026-11-23T10:00:00.000Z"
q1 = q_auth(1)
KX = "page-1001a0ff"
r = L("page-1001r001", "retract", "page", "2026-11-23T09:59:40.000Z", target=KX)
x = L(KX, "answer", "page", "2026-11-23T09:59:30.000Z", id="q1", revision=1, picks=["OAuth"])
r2 = L("page-1001r002", "retract", "page", "2026-11-23T10:04:00.000Z", target=KX)
v0 = {KX: V("retracted", "unseen", T0, by=r["key"]), r["key"]: V("retracted", "retract", T0, target=KX)}
before = {"state.json": record(S, 3, 2, offset(r), [q1], verdicts=v0), "inbox.jsonl": inbox([r, x, r2])}
vr2 = V("too-late", "retract", NOW, target=KX)
after = {"state.json": record(S, 4, 2, offset(r, x, r2), [q1], verdicts={**v0, r2["key"]: vr2}),
         "inbox.jsonl": inbox([r, x, r2])}
case("retract-unseen-late", "U1, from the state retract-unseen leaves: the target's line arrives and is set aside, "
     "its verdict unchanged and its question still open; a second retract of it reads too-late", 10, NOW,
     drain([KX, r2["key"]]), {KX: v0[KX], r2["key"]: vr2}, before, after,
     show(S, 3, [shown(q1)], sent=[v_sent(k, "retracted", v) for k, v in v0.items()] + [q_sent(r2)]),
     show(S, 4, [shown(q1)], sent=[v_sent(k, "retracted", v) for k, v in v0.items()]
          + [v_sent(r2["key"], "too-late", vr2)]))

# 11 · delivered-mixed
S, NOW = session(11), "2026-11-23T10:00:00.000Z"
q1, q2, q3 = q_auth(1), q_ship(2), q_empty(3)
T1, T2 = "2026-11-23T09:30:00.000Z", "2026-11-23T09:35:00.000Z"
k1 = L("page-1101a001", "answer", "page", "2026-11-23T09:29:00.000Z", id="q1", revision=1, picks=["OAuth"])
k2 = L("page-1101a002", "answer", "page", "2026-11-23T09:29:30.000Z", id="q2", revision=1, picks=["Yes"])
dl = L("maws-1101d003", "delivered", "maws", "2026-11-23T09:59:50.000Z",
       keys=[k1["key"], k2["key"], "page-1101beef"])
out1 = answer_out(k1, q1, T1)
v0 = {k1["key"]: V("applied", "answer", T1, id="q1"), k2["key"]: V("applied", "answer", T1, id="q2")}
cl0 = {"q1": closed_answered(q1, k1, T1), "q2": dict(closed_answered(q2, k2, T1), deliveredAt=T2)}
before = {"state.json": record(S, 8, 4, offset(k1, k2), [q3], [out1], cl0, v0, 6),
          "inbox.jsonl": inbox([k1, k2, dl])}
vdl = V("applied", "delivered", NOW)
cl1 = {"q1": dict(cl0["q1"], deliveredAt=NOW), "q2": cl0["q2"]}
after = {"state.json": record(S, 9, 4, offset(k1, k2, dl), [q3], [], cl1, {**v0, dl["key"]: vdl}, 6),
         "inbox.jsonl": inbox([k1, k2, dl])}
case("delivered-mixed", "§4.2 row 7: a delivered line naming one key pending, one delivered before and one unknown; "
     "after it show's closed holds the delivered answer's receipt and pending holds it no longer", 11, NOW,
     drain([dl["key"]]), {dl["key"]: vdl}, before, after,
     show(S, 8, [shown(q3)], sent=[v_sent(k1["key"], "accepted", v0[k1["key"]]),
                                   v_sent(k2["key"], "delivered", v0[k2["key"]]), q_sent(dl)],
          pending=[out1], closed=cl0),
     show(S, 9, [shown(q3)], sent=[v_sent(k, "delivered", v) for k, v in {**v0, dl["key"]: vdl}.items()],
          closed=cl1))

# 12 · resent-key
S, NOW = session(12), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
T1 = "2026-11-23T09:30:00.000Z"
k = L("page-1201a001", "answer", "page", "2026-11-23T09:29:00.000Z", id="q1", revision=1, picks=["Passkeys"])
out = answer_out(k, q1, T1)
vk = V("applied", "answer", T1, id="q1")
cl = {"q1": closed_answered(q1, k, T1)}
before = {"state.json": record(S, 5, 3, offset(k), [q2], [out], cl, {k["key"]: vk}, 4), "inbox.jsonl": inbox([k, k])}
after = {"state.json": record(S, 6, 3, offset(k, k), [q2], [out], cl, {k["key"]: vk}, 4), "inbox.jsonl": inbox([k, k])}
case("resent-key", "§4.2 row 8: a resent copy of an applied line is set aside: the first verdict again", 12, NOW,
     drain([k["key"]]), {k["key"]: vk}, before, after,
     show(S, 5, [shown(q2)], sent=[v_sent(k["key"], "accepted", vk)], pending=[out], closed=cl),
     show(S, 6, [shown(q2)], sent=[v_sent(k["key"], "accepted", vk)], pending=[out], closed=cl))

# 13 · resent-then-retract
S, NOW = session(13), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
T1 = "2026-11-23T09:30:00.000Z"
k = L("page-1301a001", "answer", "page", "2026-11-23T09:29:00.000Z", id="q1", revision=1, picks=["OAuth"])
r = L("page-1301r002", "retract", "page", "2026-11-23T09:59:50.000Z", target=k["key"])
out = answer_out(k, q1, T1)
vk = V("applied", "answer", T1, id="q1")
cl = {"q1": closed_answered(q1, k, T1)}
before = {"state.json": record(S, 5, 3, offset(k), [q2], [out], cl, {k["key"]: vk}, 4),
          "inbox.jsonl": inbox([k, k, r])}
vr = V("too-late", "retract", NOW, target=k["key"])
after = {"state.json": record(S, 6, 3, offset(k, k, r), [q2], [out], cl, {k["key"]: vk, r["key"]: vr}, 4),
         "inbox.jsonl": inbox([k, k, r])}
case("resent-then-retract", "a resent copy of an applied line, then a retract of it: the copy set aside, the retract "
     "too-late, the answer still pending", 13, NOW, drain([k["key"], r["key"]]), {k["key"]: vk, r["key"]: vr},
     before, after,
     show(S, 5, [shown(q2)], sent=[v_sent(k["key"], "accepted", vk), q_sent(r)], pending=[out], closed=cl),
     show(S, 6, [shown(q2)], sent=[v_sent(k["key"], "accepted", vk), v_sent(r["key"], "too-late", vr)],
          pending=[out], closed=cl))

# 14 · batch
S, NOW = session(14), "2026-11-23T10:00:00.000Z"
REVIEWER = {"agentId": "a1b2c3", "name": "reviewer"}
q1, q2, q3 = q_auth(1), q_ship(2, asker=REVIEWER), q_empty(3)
B = "page-b1400001"
a1 = L("page-1401a001", "answer", "page", "2026-11-23T09:59:50.000Z", id="q1", revision=1, picks=["OAuth"], batch=B)
a2 = L("page-1401a002", "answer", "page", "2026-11-23T09:59:50.000Z", id="q2", revision=1, picks=["No"],
       text="wait for the backup", batch=B)
d3 = L("page-1401d003", "dismiss", "page", "2026-11-23T09:59:50.000Z", id="q3", batch=B)
tail = [a1, a2, d3]
before = {"state.json": record(S, 4, 4, 0, [q1, q2, q3]), "inbox.jsonl": inbox(tail)}
outs = [answer_out(a1, q1, NOW), answer_out(a2, q2, NOW, recipient={"agentId": "a1b2c3"}, taken=True)]
vs = {a1["key"]: V("applied", "answer", NOW, id="q1"), a2["key"]: V("applied", "answer", NOW, id="q2"),
      d3["key"]: V("applied", "dismiss", NOW, id="q3")}
cl = {"q1": closed_answered(q1, a1, NOW), "q2": closed_answered(q2, a2, NOW),
      "q3": closed_other(q3, "dismissed", NOW, d3["key"])}
after = {"state.json": record(S, 5, 4, offset(*tail), [], outs, cl, vs, 7,
                              [owed_answered(4, S, q1, a1), owed_answered(5, S, q2, a2),
                               owed_closed(6, S, q3, "dismissed")]),
         "inbox.jsonl": inbox(tail)}
case("batch", "one Send of three lines (two answers and a dismissal) applied whole: the main conversation's outcome "
     "and a running subagent's, taken; the dismissal pends nothing (version 8)", 14, NOW,
     drain([x["key"] for x in tail], running=["a1b2c3"]), vs, before, after,
     show(S, 4, [shown(q1, a1), shown(q2, a2)], [{"id": "q3", "key": d3["key"]}], [q_sent(x) for x in tail]),
     show(S, 5, [], sent=[v_sent(k, "delivered" if v["kind"] == "dismiss" else "accepted", v) for k, v in vs.items()],
          pending=outs, closed=cl))

# 15 · long-text
S, NOW = session(15), "2026-11-23T10:00:00.000Z"
q1 = question("q1", "What does the onboarding email need to say?", "2026-11-23T09:01:00.000Z", "toolu_01Mail0015",
              header="Onboarding")
PARA = ("The first message is the one people read. Say what the account is for, what happens next, and who to ask; "
        "keep the café example, it is what support sees most. ")
LONG = (PARA * 200)[:18214]
LONG_FILE = "texts/%s.txt" % sha(LONG)
a = L("page-1501a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q1", revision=1, text=LONG)
before = {"state.json": record(S, 2, 2, 0, [q1]), "inbox.jsonl": inbox([a])}
out = answer_out(a, q1, NOW, text_file=LONG_FILE)
va = V("applied", "answer", NOW, id="q1")
cl = {"q1": closed_answered(q1, a, NOW)}
after = {"state.json": record(S, 3, 2, offset(a), [], [out], cl, {a["key"]: va}, 3, [owed_answered(2, S, q1, a)]),
         "inbox.jsonl": inbox([a]), LONG_FILE: LONG}
case("long-text", "an answer of 18,214 characters: its outcome's textFile and the file under texts/, named by the "
     "hash of its UTF-8 bytes", 15, NOW, drain([a["key"]]), {a["key"]: va}, before, after,
     show(S, 2, [shown(q1, a)], sent=[q_sent(a)]),
     show(S, 3, [], sent=[v_sent(a["key"], "accepted", va)], pending=[out], closed=cl))

# 16 · stopped-queue
S, NOW = session(16), "2026-11-23T11:00:00.000Z"
T1 = "2026-11-23T09:30:00.000Z"
q1, q2, q3 = q_auth(1), q_ship(2), q_empty(3)
q4 = question("q4", CACHE, "2026-11-23T09:10:00.000Z", "toolu_01Cach0016", [opt("Yes"), opt("No")], "Cache key",
              asker=REVIEWER)
k4 = L("page-1601a000", "answer", "page", "2026-11-23T09:29:00.000Z", id="q4", revision=1, picks=["Yes"])
out4 = answer_out(k4, q4, T1, recipient={"agentId": "a1b2c3"}, taken=True)
v4 = V("applied", "answer", T1, id="q4")
a1 = L("page-1601a001", "answer", "page", "2026-11-23T10:20:00.000Z", id="q1", revision=1, picks=["OAuth"])
d2 = L("page-1601d002", "dismiss", "page", "2026-11-23T10:21:00.000Z", id="q2")
a3 = L("page-1601a003", "answer", "page", "2026-11-23T10:22:00.000Z", id="q3", revision=1,
       text="Nothing waiting for you.")
r3 = L("page-1601r004", "retract", "page", "2026-11-23T10:23:00.000Z", target=a3["key"])
tail = [a1, d2, a3, r3]
cl0 = {"q4": closed_answered(q4, k4, T1)}
before = {"state.json": record(S, 7, 5, offset(k4), [q1, q2, q3], [out4], cl0, {k4["key"]: v4}, 6,
                               calls=[{"callId": "toolu_01Empt0016", "result": "Added q3."}]),
          "inbox.jsonl": inbox([k4] + tail)}
outs = [dict(out4, recipient="main", taken=False, acrossStop=True), answer_out(a1, q1, NOW, across=True)]
vs = {a1["key"]: V("applied", "answer", NOW, id="q1"), d2["key"]: V("applied", "dismiss", NOW, id="q2"),
      a3["key"]: V("retracted", "answer", NOW, id="q3"), r3["key"]: V("retracted", "retract", NOW, target=a3["key"])}
cl1 = {**cl0, "q1": closed_answered(q1, a1, NOW), "q2": closed_other(q2, "dismissed", NOW, d2["key"])}
after = {"state.json": record(S, 8, 5, offset(k4, *tail), [q3], outs, cl1, {k4["key"]: v4, **vs}, 8,
                              [owed_answered(6, S, q1, a1), owed_closed(7, S, q2, "dismissed")]),
         "inbox.jsonl": inbox([k4] + tail)}
case("stopped-queue", "event start: what was queued while the session was stopped (an answer, a dismissal whose "
     "question is hidden, an answer retracted) is applied, the dismissal leaving nothing pending (version 8), every "
     "pending outcome owed across a stop and given to the main conversation, the unacknowledged calls forgotten", 16, NOW, start("resume"), vs, before, after,
     show(S, 7, [shown(q1, a1), shown(q3)], [{"id": "q2", "key": d2["key"]}],
          [v_sent(k4["key"], "accepted", v4), q_sent(a1), q_sent(d2), q_sent(a3, True), q_sent(r3)],
          [out4], cl0),
     show(S, 8, [shown(q3)], sent=[v_sent(k4["key"], "accepted", v4)]
          + [v_sent(k, "retracted" if v["verdict"] == "retracted" else "delivered" if v["kind"] == "dismiss" else
                    "accepted", v) for k, v in vs.items()],
          pending=outs, closed=cl1))

# 17 · imported-legacy
S, NOW = session(17), "2026-11-23T10:00:00.000Z"
LEGACY_Q = (("Which of the rollout plans in the design note should we follow, given everything listed below? " * 30)
            [:2001])
LEGACY_LABEL = ("Roll out to the internal org first, then to the beta cohort, then to everyone, each step gated on "
                "the error budget and on the support queue staying under its usual size for a whole week, no less, "
                "and no sooner")[:201]
assert len(LEGACY_Q) == 2001 and len(LEGACY_LABEL) == 201
ASK_CALL = "toolu_01Legacy00017"
ASK_AT = "2026-11-22T18:00:00.000Z"
legacy = [{"question": LEGACY_Q, "header": "Rollout",
           "options": [opt("As written", "The note's plan, step by step."), opt("Faster", "Skip the beta cohort.")],
           "multiSelect": False},
          {"question": "Which rollout gate?", "header": "Gate",
           "options": [opt(LEGACY_LABEL, "Every gate the note lists."), opt("No gate", "Ship to everyone at once.")],
           "multiSelect": False},
          {"question": "Which screens get the new layout?", "header": "Screens",
           "options": [opt("Home", "The landing screen.", preview="## Home\n\nThe new grid."),
                       opt("Settings", "The account screens.")], "multiSelect": True}]
ask = {"callId": ASK_CALL, "askedAt": ASK_AT, "questions": legacy}
imp = [question("q%d" % (i + 1), x["question"], ASK_AT, ASK_CALL, x["options"], x["header"], multi=x["multiSelect"],
                imported={"callId": ASK_CALL, "index": i}) for i, x in enumerate(legacy)]
after = {"state.json": record(S, 1, 4, 0, imp, log_next=4, owed=[owed_question(i + 1, S, x) for i, x in enumerate(imp)],
                              projects={}, imports={ASK_CALL: ["q1", "q2", "q3"]}),
         "inbox.jsonl": b""}
case("imported-legacy", "event start carrying an ask only today's tool accepts (a 2,001-character question, a "
     "201-character label, a preview on a multi-select question): the three kept as questions, unchanged, marked "
     "importedFrom", 17, NOW, start("resume", [ask]), {}, None, after, None,
     show(S, 1, [shown(x) for x in imp]))

# 18 · skipped-and-unknown
S, NOW = session(18), "2026-11-23T10:00:00.000Z"
q1 = q_ship(1)
bad = ["not json at all\n",
       jline({"v": 1, "kind": "dismiss", "id": "q1", "by": "page", "at": "2026-11-23T09:59:00.000Z"}) + "\n",
       jline(L("page-1801a003", "answer", "page", "2026-11-23T09:59:01.000Z", id="q1")) + "\n",
       jline(L("page-1801a004", "answer", "page", "2026-11-23T09:59:02.000Z", id="q1", revision=1,
               picks=["Maybe"])) + "\n",
       jline(L("page-1801a007", "answer", "page", "2026-11-23T09:59:02.500Z", id="q1", revision=1,
               text="half an emoji: \ud83d")).replace("\ud83d", "\\ud83d") + "\n",
       jline(L("page-1801a008", "answer", "page", "2026-11-23T09:59:02.700Z", id="q1", revision=1,
               picks=["Yes", "No"])) + "\n"]
u1 = L("page-1801a005", "answer", "page", "2026-11-23T09:59:03.000Z", id="q99", revision=1, text="whenever")
u2 = L("page-1801d006", "dismiss", "page", "2026-11-23T09:59:04.000Z", id="q42")
tail = bad + [u1, u2]
before = {"state.json": record(S, 2, 2, 0, [q1]), "inbox.jsonl": inbox(tail)}
vs = {u1["key"]: V("closed", "answer", NOW, id="q99", how="unknown"),
      u2["key"]: V("closed", "dismiss", NOW, id="q42", how="unknown")}
after = {"state.json": record(S, 3, 2, offset(*tail), [q1], verdicts=vs, skipped=6), "inbox.jsonl": inbox(tail)}
case("skipped-and-unknown", "U2: a line that is not JSON, one with no key, one that fails the line's schema, one "
     "that picks no label of its question, one whose text holds a lone UTF-16 surrogate and one with two picks on a "
     "single-select question are skipped with no verdict, inbox.skipped raised by six; U3: an answer "
     "and a dismissal naming ids the record never assigned read closed, how unknown", 18, NOW,
     drain([u1["key"], u2["key"]]), vs, before, after,
     show(S, 2, [shown(q1)], sent=[q_sent(u1), q_sent(u2)]),
     show(S, 3, [shown(q1)], sent=[v_sent(k, "closed", v) for k, v in vs.items()]))

# 19 · references
S, NOW = session(19), "2026-11-23T10:00:00.000Z"
AUTH_TS = "".join("export const line%d = %d;\n" % (n, n) for n in range(40, 81))
README = "# proj\n\nThe login service.\n"
refs = [{"path": "src/auth.ts", "lines": [40, 80], "abs": "/Users/me/work/proj/src/auth.ts", "sha256": sha(AUTH_TS),
         "bytes": len(AUTH_TS.encode()), "kind": "text", "startLine": 40, "numLines": 41, "totalLines": 212,
         "size": 6120, "mtimeMs": 1763888400000},
        {"path": "README.md", "abs": "/Users/me/work/proj/README.md", "sha256": sha(README),
         "bytes": len(README.encode()), "kind": "text", "startLine": 1, "numLines": 3, "totalLines": 3,
         "size": len(README.encode()), "mtimeMs": 1763888000000},
        {"path": "docs/login.png", "abs": "/Users/me/work/proj/docs/login.png", "sha256": sha(PNG), "bytes": len(PNG),
         "kind": "image", "mediaType": "image/png", "size": len(PNG), "mtimeMs": 1763887000000}]
q1 = question("q1", "Is the session check in these lines the one to keep?", "2026-11-23T09:01:00.000Z",
              "toolu_01Refs0019", YES_NO, "Session check", context="The two checks disagree on expiry.", refs=refs)
q2 = q_ship(2)
a = L("cli-1901a001", "answer", "cli", "2026-11-23T09:59:00.000Z", id="q2", revision=1, picks=["Yes"])
bodies = {"refs/" + sha(AUTH_TS): AUTH_TS, "refs/" + sha(README): README, "refs/" + sha(PNG): PNG}
before = {"state.json": record(S, 2, 3, 0, [q1, q2]), "inbox.jsonl": inbox([a]), **bodies}
out = answer_out(a, q2, NOW)
va = V("applied", "answer", NOW, id="q2")
cl = {"q2": closed_answered(q2, a, NOW)}
after = {"state.json": record(S, 3, 3, offset(a), [q1], [out], cl, {a["key"]: va}, 4, [owed_answered(3, S, q2, a)]),
         "inbox.jsonl": inbox([a]), **bodies}
case("references", "a text reference with lines, one without, an image: their bodies under refs/, named by their "
     "hash; a reader marks each changed where the file at abs is missing", 19, NOW, drain([a["key"]]),
     {a["key"]: va}, before, after,
     show(S, 2, [shown(q1), shown(q2, a)], sent=[q_sent(a)]),
     show(S, 3, [shown(q1)], sent=[v_sent(a["key"], "accepted", va)], pending=[out], closed=cl))

# 20 · torn-tail
S, NOW = session(20), "2026-11-23T10:00:00.000Z"
q1 = q_ship(1)
a = L("page-2001a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q1", revision=1, picks=["Yes"])
torn = jline(a)                       # a whole object, its newline never written
before = {"state.json": record(S, 2, 2, 0, [q1]), "inbox.jsonl": torn}
case("torn-tail", "an inbox that ends in bytes without a newline (a whole answer that lacks only it): no reader "
     "lists it, the drain applies nothing, the offset stays at the last newline and nothing is replaced", 20, NOW,
     drain([a["key"]]), {}, before, before,
     show(S, 2, [shown(q1)]), show(S, 2, [shown(q1)]))

# 21 · torn-tail-resent
S, NOW = session(21), "2026-11-23T10:00:00.000Z"
q1 = q_ship(1)
a = L("page-2101a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q1", revision=1, picks=["Yes"])
again = dict(a, at="2026-11-23T09:59:30.000Z")    # the resend, under the same key, stamped when it was sent
data = jline(a) + "\n" + jline(again) + "\n"  # the resend's door ended the fragment with a newline, then appended
before = {"state.json": record(S, 2, 2, 0, [q1]), "inbox.jsonl": data}
out = answer_out(a, q1, NOW)
va = V("applied", "answer", NOW, id="q1")
cl = {"q1": closed_answered(q1, a, NOW)}
after = {"state.json": record(S, 3, 2, len(data.encode()), [], [out], cl, {a["key"]: va}, 3,
                              [owed_answered(2, S, q1, a)]),
         "inbox.jsonl": data}
case("torn-tail-resent", "torn-tail after the surface sent again: a newline, then the answer under the same key; the "
     "first copy is applied, the second set aside, one verdict", 21, NOW, drain([a["key"]]), {a["key"]: va},
     before, after,
     show(S, 2, [shown(q1, a)], sent=[q_sent(a)]),
     show(S, 3, [], sent=[v_sent(a["key"], "accepted", va)], pending=[out], closed=cl))


# ------------------------------------------------------------------ a moved conversation (version 3; MAWS's C8)
#
# X is the record's storage session (`session`, its directory), Y the session the engine moved the conversation to,
# Z Y's own successor. A record that names no keeper is its storage session's. A pointer, sheet/.keepers/<keeper>,
# names the storage session of the record a session keeps; the step, the door and the reader find a record by it.
# The transcripts that name a move are the engine's, outside $SMINOS_HOME: a fixture's covers says which row it
# rests on, and a replay writes it.


def successor(n, hop=1):
    return "5eed0000-0000-4000-8000-000000000%d%02d" % (1 + hop, n)


def pointer(keeper, storage):
    return {"/.keepers/%s" % keeper: storage + "\n"}


def moved_start(source="fork"):
    e = start(source)
    e["start"]["move"] = True
    return e


def fenced(name, keys, rec, gen):
    """An event of a module that holds a view of record `rec` at generation `gen`."""
    return dict(drain(keys), event=name, record=rec, keeperGen=gen)


T_MOVE = "2026-11-23T09:50:00.000Z"      # when the keeper change before the step was made

# 22 · keeper-adopted
S, NOW = session(22), "2026-11-23T10:00:00.000Z"
Y = successor(22)
T1 = "2026-11-23T09:40:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
q3 = question("q3", CACHE, "2026-11-23T09:10:00.000Z", "toolu_01Cach0022", YES_NO, "Cache key", asker=REVIEWER)
k2 = L("page-2201a002", "answer", "page", "2026-11-23T09:39:00.000Z", id="q2", revision=1, picks=["Yes"])
k3 = L("page-2201a003", "answer", "page", "2026-11-23T09:39:30.000Z", id="q3", revision=1, picks=["No"])
o2, o3 = answer_out(k2, q2, T1), answer_out(k3, q3, T1, recipient={"agentId": "a1b2c3"}, taken=True)
v0 = {k2["key"]: V("applied", "answer", T1, id="q2"), k3["key"]: V("applied", "answer", T1, id="q3")}
cl = {"q2": closed_answered(q2, k2, T1), "q3": closed_answered(q3, k3, T1)}
before = {"state.json": record(S, 6, 4, offset(k2, k3), [q1], [o2, o3], cl, v0,
                               calls=[{"callId": "toolu_01Auth0001", "result": "Added q1."}]),
          "inbox.jsonl": inbox([k2, k3])}
held = [dict(o2, acrossStop=True, seam=1), dict(o3, recipient="main", taken=False, acrossStop=True, seam=1)]
KEPT = {"keeper": Y, "keeperGen": 1}
after = {"state.json": record(S, 7, 4, offset(k2, k3), [q1], held, cl, v0, keeper=KEPT),
         "inbox.jsonl": inbox([k2, k3]), **pointer(Y, S)}
sent = [v_sent(k, "accepted", v) for k, v in v0.items()]
case("keeper-adopted", "a start by Y, the session X's transcript's last continued-in row names, that asks for a move "
     "(start.move): Y keeps X's record at generation 1, every pending outcome (one for the main conversation, one "
     "for a subagent) the main conversation's and held at the seam, the calls forgotten; the pointer names X; no "
     "record of Y's", 22, NOW, moved_start(), {}, before, after,
     show(S, 6, [shown(q1)], sent=sent, pending=[o2, o3], closed=cl),
     show(S, 7, [shown(q1)], sent=sent, pending=held, closed=cl, keeper=KEPT), as_=Y)

# 23 · keeper-chain
S, NOW = session(23), "2026-11-23T11:00:00.000Z"
Y, Z = successor(23), successor(23, 2)
T2 = "2026-11-23T10:20:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
q3 = question("q3", CACHE, "2026-11-23T10:10:00.000Z", "toolu_01Cach0023", YES_NO, "Cache key", asker=REVIEWER)
k2 = L("page-2301a002", "answer", "page", "2026-11-23T10:19:00.000Z", id="q2", revision=1, picks=["No"])
k3 = L("page-2301a003", "answer", "page", "2026-11-23T10:19:30.000Z", id="q3", revision=1, picks=["Yes"])
o2, o3 = answer_out(k2, q2, T2), answer_out(k3, q3, T2, recipient={"agentId": "a1b2c3"}, taken=True)
v0 = {k2["key"]: V("applied", "answer", T2, id="q2"), k3["key"]: V("applied", "answer", T2, id="q3")}
cl = {"q2": closed_answered(q2, k2, T2), "q3": closed_answered(q3, k3, T2)}
KEPT = {"keeper": Y, "keeperGen": 1}
before = {"state.json": record(S, 9, 4, offset(k2, k3), [q1], [o2, o3], cl, v0, keeper=KEPT),
          "inbox.jsonl": inbox([k2, k3]), **pointer(Y, S)}
held = [dict(o2, acrossStop=True, seam=2), dict(o3, recipient="main", taken=False, acrossStop=True, seam=2)]
CHAIN = {"keeper": Z, "keeperGen": 2, "formerKeepers": [Y]}
after = {"state.json": record(S, 10, 4, offset(k2, k3), [q1], held, cl, v0, keeper=CHAIN),
         "inbox.jsonl": inbox([k2, k3]), **pointer(Y, S), **pointer(Z, S)}
sent = [v_sent(k, "accepted", v) for k, v in v0.items()]
case("keeper-chain", "keeper-adopted one move on: Y keeps X's record, Y's transcript's last continued-in row names Z, "
     "and Z's start that asks for a move takes it at generation 2, Y among the former keepers; both pointers name X",
     23, NOW, moved_start(), {}, before, after,
     show(S, 9, [shown(q1)], sent=sent, pending=[o2, o3], closed=cl, keeper=KEPT),
     show(S, 10, [shown(q1)], sent=sent, pending=held, closed=cl, keeper=CHAIN), as_=Z)

# 24 · seam-cleared, 25 · seam-landed: the two ways an outcome held at the seam is settled
for n, how in ((24, "cleared"), (25, "landed")):
    S, NOW = session(n), "2026-11-23T10:00:00.000Z"
    Y = successor(n)
    q2, q3 = q_ship(2), q_empty(3)
    k2 = L("page-%d01a002" % n, "answer", "page", "2026-11-23T09:39:00.000Z", id="q2", revision=1, picks=["Yes"])
    k3 = L("page-%d01d003" % n, "dismiss", "page", "2026-11-23T09:39:30.000Z", id="q3")
    o2 = dict(answer_out(k2, q2, T1, across=True), seam=1)
    o3 = dict(dismiss_out(k3, q3, T1, across=True), seam=1)      # a step of before version 8 left it
    v0 = {k2["key"]: V("applied", "answer", T1, id="q2"), k3["key"]: V("applied", "dismiss", T1, id="q3")}
    cl0 = {"q2": closed_answered(q2, k2, T1), "q3": closed_other(q3, "dismissed", T1, k3["key"])}
    KEPT = {"keeper": Y, "keeperGen": 1}
    before = {"state.json": record(S, 8, 4, offset(k2, k3), [q_auth(1)], [o2, o3], cl0, v0, keeper=KEPT),
              "inbox.jsonl": inbox([k2, k3]), **pointer(Y, S)}
    if how == "cleared":
        pend, cl1 = [{k: v for k, v in o2.items() if k != "seam"}, o3], cl0
        sent1 = [v_sent(k, "accepted", v) for k, v in v0.items()]
        covers = ("cleared by the keeper: the search of the predecessor's history before the row did not find the "
                  "key, so its mark is taken off and the outcome goes by the next route; the other stays held")
    else:
        pend, cl1 = [o3], dict(cl0, q2=dict(cl0["q2"], deliveredAt=NOW))
        sent1 = [v_sent(k2["key"], "delivered", v0[k2["key"]]), v_sent(k3["key"], "accepted", v0[k3["key"]])]
        covers = ("landed by the keeper: the search found the key in the predecessor's history before the row, so the "
                  "outcome leaves pending delivered; the other stays held")
    after = {"state.json": record(S, 9, 4, offset(k2, k3), [q_auth(1)], pend, cl1, v0, keeper=KEPT),
             "inbox.jsonl": inbox([k2, k3]), **pointer(Y, S)}
    case("seam-" + how, covers, n, NOW, fenced(how, [k2["key"]], S, 1), {k2["key"]: v0[k2["key"]]}, before, after,
         show(S, 8, [shown(q_auth(1))], sent=[v_sent(k, "accepted", v) for k, v in v0.items()], pending=[o2, o3],
              closed=cl0, keeper=KEPT),
         show(S, 9, [shown(q_auth(1))], sent=sent1, pending=pend, closed=cl1, keeper=KEPT), as_=Y)

# 26 · fallback-asked
S, NOW = session(26), "2026-11-23T10:00:00.000Z"
Y = successor(26)
READ = "2026-11-23T09:59:00.000Z"
q1, q2, q3 = q_auth(1), q_ship(2), q_empty(3)
q4 = question("q4", CACHE, "2026-11-23T09:10:00.000Z", "toolu_01Cach0026", YES_NO, "Cache key", asker=REVIEWER)
q5 = question("q5", "Keep the legacy export button?", "2026-11-23T09:20:00.000Z", "toolu_01Expo0026", YES_NO,
              "Export")
ka = L("page-2601a002", "answer", "page", "2026-11-23T09:38:00.000Z", id="q2", revision=1, picks=["Yes"])
kb = L("page-2601a003", "answer", "page", "2026-11-23T09:38:30.000Z", id="q3", revision=1,
       text="Nothing waiting for you.")
kc = L("page-2601a004", "answer", "page", "2026-11-23T09:39:00.000Z", id="q4", revision=1, picks=["No"])
kd = L("page-2601a005", "answer", "page", "2026-11-23T09:59:30.000Z", id="q5", revision=1, picks=["No"])
oa, ob = answer_out(ka, q2, T1), answer_out(kb, q3, T1)
oc = answer_out(kc, q4, T1, recipient={"agentId": "a1b2c3"}, taken=True)
v0 = {ka["key"]: V("applied", "answer", T1, id="q2"), kb["key"]: V("applied", "answer", T1, id="q3"),
      kc["key"]: V("applied", "answer", T1, id="q4")}
cl0 = {"q2": closed_answered(q2, ka, T1), "q3": closed_answered(q3, kb, T1), "q4": closed_answered(q4, kc, T1)}
before = {"state.json": record(S, 12, 6, offset(ka, kb, kc), [q1, q5], [oa, ob, oc], cl0, v0),
          "inbox.jsonl": inbox([ka, kb, kc, kd])}
gone = {"at": NOW, "successor": Y}
od = dict(answer_out(kd, q5, NOW), notDelivered=gone)
vd = V("applied", "answer", NOW, id="q5")
cl1 = dict(cl0, q2=dict(cl0["q2"], deliveredAt=NOW), q5=closed_answered(q5, kd, NOW),
           q1=dict(closed_other(q1, "withdrawn", NOW), reason="moved"))
FELL = {"fallback": {"successor": Y, "at": NOW, "why": "asked"}}
pend = [dict(ob, notDelivered=gone), dict(oc, notDelivered=dict(gone, sent=True)), od]
qy = question("q1", "Which branch should the fix go on?", "2026-11-23T09:58:00.000Z", "toolu_01Bran0026", YES_NO,
              "Branch")
OWN_Y = {"/%s/state.json" % Y: record(Y, 2, 2, 0, [qy], log_next=2, owed=[owed_question(1, Y, qy)], projects={}),
         "/%s/inbox.jsonl" % Y: b""}
before.update(OWN_Y)
after = {"state.json": record(S, 13, 6, offset(ka, kb, kc, kd), [], pend, cl1, {**v0, kd["key"]: vd}, 8,
                              [owed_answered(6, S, q5, kd), owed_closed(7, S, q1, "withdrawn")], keeper=FELL),
         "inbox.jsonl": inbox([ka, kb, kc, kd]), **OWN_Y}
case("fallback-asked", "the fallback, by Y, whose own record holds a question it asked before it found the row X's "
     "transcript ends in: q1 withdrawn with its reason; of the three answers pending at readAt, the one the search "
     "found landed is delivered, the one it did not find is not delivered, and the one that had been a subagent's is "
     "not delivered with sent; the answer queued in the inbox, applied first, was accepted after readAt and is "
     "marked too; the record names its successor and takes no more steps", 26, NOW,
     {"event": "fallback", "runner": "terminal", "remote": False, "acked": [], "readAt": READ,
      "searched": [ka["key"], kb["key"], kc["key"]], "landed": [ka["key"]]}, {kd["key"]: vd}, before, after,
     show(S, 12, [shown(q1), shown(q5, kd)], sent=[v_sent(k, "accepted", v) for k, v in v0.items()] + [q_sent(kd)],
          pending=[oa, ob, oc], closed=cl0),
     show(S, 13, [], sent=[v_sent(ka["key"], "delivered", v0[ka["key"]]), v_sent(kb["key"], "accepted", v0[kb["key"]]),
                           v_sent(kc["key"], "accepted", v0[kc["key"]]), v_sent(kd["key"], "accepted", vd)],
          pending=pend, closed=cl1, keeper=FELL), as_=Y)

# 27 · refused-not-keeper, 28 · refused-fell-back, 29 · refused-stale: each step refused, nothing changed
S, NOW = session(27), "2026-11-23T10:00:00.000Z"
Y = successor(27)
a = L("page-2701a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q1", revision=1, picks=["OAuth"])
KEPT = {"keeper": Y, "keeperGen": 1}
before = {"state.json": record(S, 5, 2, 0, [q_auth(1)], keeper=KEPT), "inbox.jsonl": inbox([a]), **pointer(Y, S)}
shown27 = show(S, 5, [shown(q_auth(1), a)], sent=[q_sent(a)], keeper=KEPT)
case("refused-not-keeper", "a drain ordered by X, the storage session of a record Y keeps (X's parked module, or X "
     "resumed under an earlier one): refused not-keeper, nothing read through and nothing written; the answer stays "
     "queued for Y", 27, NOW, drain([a["key"]]), {}, before, before, shown27, shown27)

S, NOW = session(28), "2026-11-23T10:00:00.000Z"
Y = successor(28)
q1, q2 = q_auth(1), q_ship(2)
k2 = L("page-2801a002", "answer", "page", "2026-11-23T09:38:00.000Z", id="q2", revision=1, picks=["Yes"])
d1 = L("page-2801d003", "dismiss", "page", "2026-11-23T09:59:40.000Z", id="q1")
T3 = "2026-11-23T09:50:00.000Z"
o2 = dict(answer_out(k2, q2, T1), notDelivered={"at": T3, "successor": Y})
v0 = {k2["key"]: V("applied", "answer", T1, id="q2")}
cl = {"q1": dict(closed_other(q1, "withdrawn", T3), reason="moved"), "q2": closed_answered(q2, k2, T1)}
FELL = {"fallback": {"successor": Y, "at": T3, "why": "today"}}
before = {"state.json": record(S, 7, 3, offset(k2), [], [o2], cl, v0, keeper=FELL),
          "inbox.jsonl": inbox([k2, d1])}
shown28 = show(S, 7, [], sent=[v_sent(k2["key"], "accepted", v0[k2["key"]]), q_sent(d1)], pending=[o2], closed=cl,
               keeper=FELL)
case("refused-fell-back", "a drain ordered by X on its record, which fell back to Y (Y's start took today's tool): "
     "refused fell-back, naming Y; the line put since stays queued and is never applied", 28, NOW, drain([d1["key"]]),
     {}, before, before, shown28, shown28)

S, NOW = session(29), "2026-11-23T10:00:00.000Z"
Y = successor(29)
a = L("page-2901a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q1", revision=1, picks=["Passkeys"])
KEPT = {"keeper": Y, "keeperGen": 1}
before = {"state.json": record(S, 5, 2, 0, [q_auth(1)], keeper=KEPT), "inbox.jsonl": inbox([a]), **pointer(Y, S)}
shown29 = show(S, 5, [shown(q_auth(1), a)], sent=[q_sent(a)], keeper=KEPT)
case("refused-stale", "a drain ordered by Y, X's record's keeper, from a view of the generation before Y's (a step "
     "of Y's module that answers late): refused stale, naming the record and its generation, nothing changed", 29, NOW,
     fenced("drain", [a["key"]], session(29), 0), {}, before, before, shown29, shown29, as_=Y)


# ------------------------------------------------------------------ a press (version 4; C10)
#
# A press's line (§W2) waits in the record's press.jsonl. A drain reads the inbox's unread lines, then the press file's,
# as one sequence; a key with a verdict is set aside first; a press's answer or dismissal is then judged by its bound,
# and a dismissal's `stale` is kept in `laterVerdicts`, which a reader of version 3 does not read (§W1, §W4). Each
# case's `earlier.<side>.json` is the model a reader of version 3 computes from that side: `state.json` and
# `inbox.jsonl` alone, `sent` from `verdicts` alone, each pending outcome whole with its `press` (§W6, J10).

PRESSED_AT = "2026-11-23T02:10:00.000Z"     # pressed at the hub hours before the door appended it


def cursor(*lines, skipped=0):
    return {"offset": offset(*lines), "skipped": skipped}


# 30 · press-answer-applied
S, NOW = session(30), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
a = P("desk-3001a001", "answer", "desk", "2026-11-23T09:58:00.000Z", PRESSED_AT, bound_of(q1), id="q1", revision=1,
      picks=["OAuth"], text="OAuth first; passkeys later.")
before = {"state.json": record(S, 4, 3, 0, [q1, q2]), "inbox.jsonl": b"", "press.jsonl": inbox([a])}
out = dict(answer_out(a, q1, NOW, across=True), press=a["press"])
va = V("applied", "answer", NOW, id="q1")
cl = {"q1": closed_answered(q1, a, NOW)}
after = {"state.json": record(S, 5, 3, 0, [q2], [out], cl, {a["key"]: va}, 4, [owed_answered(3, S, q1, a)],
                              press=cursor(a)),
         "inbox.jsonl": b"", "press.jsonl": inbox([a])}
shown_after = show(S, 5, [shown(q2)], sent=[v_sent(a["key"], "accepted", va)], pending=[out], closed=cl)
case("press-answer-applied", "a start on a stopped sheet where a press's answer waits in the press file, bound to the "
     "question as it stands: applied, its outcome pending with `press` and owed across the stop", 30, NOW,
     start("resume"), {a["key"]: va}, before, after,
     show(S, 4, [shown(q1, a), shown(q2)], sent=[q_sent(a)]), shown_after,
     earlier=(show(S, 4, [shown(q1), shown(q2)]), shown_after))

# 31 · press-dismiss-applied
S, NOW = session(31), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
d = P("desk-3101d001", "dismiss", "desk", "2026-11-23T09:58:00.000Z", PRESSED_AT, bound_of(q2), id="q2")
before = {"state.json": record(S, 4, 3, 0, [q1, q2]), "inbox.jsonl": b"", "press.jsonl": inbox([d])}
vd = V("applied", "dismiss", NOW, id="q2")
cl = {"q2": closed_other(q2, "dismissed", NOW, d["key"])}
after = {"state.json": record(S, 5, 3, 0, [q1], [], cl, {d["key"]: vd}, 4, [owed_closed(3, S, q2, "dismissed")],
                              press=cursor(d)),
         "inbox.jsonl": b"", "press.jsonl": inbox([d])}
shown_after = show(S, 5, [shown(q1)], sent=[v_sent(d["key"], "delivered", vd)], closed=cl)
case("press-dismiss-applied", "the same for a press's dismissal: hidden while queued, applied at the start, with "
     "nothing pending (version 8)", 31, NOW, start("resume"), {d["key"]: vd}, before, after,
     show(S, 4, [shown(q1)], [{"id": "q2", "key": d["key"]}], [q_sent(d)]), shown_after,
     earlier=(show(S, 4, [shown(q1), shown(q2)]), shown_after))

# 32 · press-stale
S, NOW = session(32), "2026-11-23T10:00:00.000Z"
q1 = question("q1", AUTH, "2026-11-23T09:30:00.000Z", "toolu_01Auth0032", AUTH_OPTS[:2], "Auth method", revision=2)
OTHER = question_digest(dict(q1, question="Which login should we build first?"))
SHOWN1, SHOWN2 = "2026-11-23T09:20:00.000Z", "2026-11-23T09:40:00.000Z"
a1 = P("desk-3201a001", "answer", "desk", "2026-11-23T09:59:00.000Z", SHOWN1, bound_of(q1, revision=1), id="q1",
       revision=1, picks=["OAuth"])
d1 = P("desk-3201d002", "dismiss", "desk", "2026-11-23T09:59:00.000Z", SHOWN1, bound_of(q1, revision=1), id="q1")
a2 = P("maws-3201a003", "answer", "maws", "2026-11-23T09:59:10.000Z", SHOWN2, bound_of(q1, digest=OTHER), id="q1",
       revision=2, picks=["Passkeys"])
d2 = P("maws-3201d004", "dismiss", "maws", "2026-11-23T09:59:10.000Z", SHOWN2, bound_of(q1, digest=OTHER), id="q1")
tail = [a1, d1, a2, d2]
vs = {x["key"]: V("stale", "answer", NOW, id="q1", current=2) for x in (a1, a2)}
later = {x["key"]: V("stale", "dismiss", NOW, id="q1", current=2) for x in (d1, d2)}
before = {"state.json": record(S, 6, 2, 0, [q1]), "inbox.jsonl": b"", "press.jsonl": inbox(tail)}
after = {"state.json": record(S, 7, 2, 0, [q1], verdicts=vs, press=cursor(*tail), later=later),
         "inbox.jsonl": b"", "press.jsonl": inbox(tail)}
case("press-stale", "§4.2's bound: against q1 at revision 2, an answer and a dismissal bound to revision 1 with q1's "
     "digest as it stands, and an answer and a dismissal bound to revision 2 with another digest; all four stale, "
     "nothing applied, the answers' in verdicts and the dismissals' in laterVerdicts", 32, NOW,
     drain([x["key"] for x in tail]), {**vs, **later}, before, after,
     show(S, 6, [], [{"id": "q1", "key": d1["key"]}], [q_sent(x) for x in tail]),
     show(S, 7, [shown(q1)], sent=[v_sent(k, "stale", v) for k, v in {**vs, **later}.items()]),
     earlier=(show(S, 6, [shown(q1)]),
              show(S, 7, [shown(q1)], sent=[v_sent(k, "stale", v) for k, v in vs.items()])))

# 33 · press-closed
S, NOW = session(33), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
q5 = question("q5", "Rename the settings page?", "2026-11-23T09:05:00.000Z", "toolu_01Name0033", YES_NO, "Naming")
T0 = "2026-11-23T09:30:00.000Z"
k0 = L("page-3301a000", "answer", "page", "2026-11-23T09:29:00.000Z", id="q1", revision=1, picks=["Passkeys"])
v0 = V("applied", "answer", T0, id="q1")
cl = {"q1": dict(closed_answered(q1, k0, T0), deliveredAt="2026-11-23T09:31:00.000Z")}
a = P("desk-3301a001", "answer", "desk", "2026-11-23T09:59:00.000Z", "2026-11-23T09:10:00.000Z", bound_of(q1), id="q1",
      revision=1, picks=["OAuth"])
d = P("desk-3301d002", "dismiss", "desk", "2026-11-23T09:59:00.000Z", "2026-11-23T09:10:00.000Z", bound_of(q5), id="q5")
va = V("closed", "answer", NOW, id="q1", how="answered")
vd = V("closed", "dismiss", NOW, id="q5", how="unknown")
before = {"state.json": record(S, 5, 3, offset(k0), [q2], closed=cl, verdicts={k0["key"]: v0}),
          "inbox.jsonl": inbox([k0]), "press.jsonl": inbox([a, d])}
after = {"state.json": record(S, 6, 3, offset(k0), [q2], closed=cl,
                              verdicts={k0["key"]: v0, a["key"]: va, d["key"]: vd}, press=cursor(a, d)),
         "inbox.jsonl": inbox([k0]), "press.jsonl": inbox([a, d])}
shown_after = show(S, 6, [shown(q2)], sent=[v_sent(k0["key"], "delivered", v0), v_sent(a["key"], "closed", va),
                                            v_sent(d["key"], "closed", vd)], closed=cl)
case("press-closed", "§4.2 row 3 for a press: an answer bound to q1, which a line of today's answered, and a "
     "dismissal bound to q5, never asked: closed, how answered and unknown", 33, NOW,
     drain([a["key"], d["key"]]), {a["key"]: va, d["key"]: vd}, before, after,
     show(S, 5, [shown(q2)], sent=[v_sent(k0["key"], "delivered", v0), q_sent(a), q_sent(d)], closed=cl),
     shown_after,
     earlier=(show(S, 5, [shown(q2)], sent=[v_sent(k0["key"], "delivered", v0)], closed=cl), shown_after))

# 34 · press-resent
S, NOW = session(34), "2026-11-23T10:00:00.000Z"
q1 = q_auth(1)
q2_shown = question("q2", "Ship the migration this week?", "2026-11-23T09:02:00.000Z", "toolu_01Ship0034", YES_NO,
                    "Migration")
q2 = question("q2", SHIP, "2026-11-23T09:30:00.000Z", "toolu_01Ship0034", YES_NO, "Migration", revision=2)
T0 = "2026-11-23T09:40:00.000Z"
a = P("desk-3401a001", "answer", "desk", "2026-11-23T09:39:00.000Z", "2026-11-23T08:00:00.000Z", bound_of(q1), id="q1",
      revision=1, picks=["OAuth"])
d = P("desk-3401d002", "dismiss", "desk", "2026-11-23T09:39:00.000Z", "2026-11-23T08:00:00.000Z", bound_of(q2_shown),
      id="q2")
again = [dict(a, at="2026-11-23T09:59:00.000Z"), dict(d, at="2026-11-23T09:59:00.000Z")]
out = dict(answer_out(a, q1, T0), press=a["press"])
va = V("applied", "answer", T0, id="q1")
vd = V("stale", "dismiss", T0, id="q2", current=2)
cl = {"q1": closed_answered(q1, a, T0)}
lines = [a, d] + again


def resent(seq, read):
    return record(S, seq, 3, 0, [q2], [out], cl, {a["key"]: va}, 4, press=cursor(*read), later={d["key"]: vd})


before = {"state.json": resent(8, [a, d]), "inbox.jsonl": b"", "press.jsonl": inbox(lines)}
after = {"state.json": resent(9, lines), "inbox.jsonl": b"", "press.jsonl": inbox(lines)}
sent34 = [v_sent(a["key"], "accepted", va), v_sent(d["key"], "stale", vd)]
case("press-resent", "§4.2's key first: a press's answer sent again under its key, its question closed by that very "
     "line, and a press's dismissal sent again under a key laterVerdicts holds: each answers its first verdict, "
     "nothing is judged again, and only the press file's cursor moves", 34, NOW, drain([a["key"], d["key"]]),
     {a["key"]: va, d["key"]: vd}, before, after,
     show(S, 8, [shown(q2)], sent=sent34, pending=[out], closed=cl),
     show(S, 9, [shown(q2)], sent=sent34, pending=[out], closed=cl),
     earlier=(show(S, 8, [shown(q2)], sent=sent34[:1], pending=[out], closed=cl),
              show(S, 9, [shown(q2)], sent=sent34[:1], pending=[out], closed=cl)))

# 35 · press-retract-queued
S, NOW = session(35), "2026-11-23T10:00:00.000Z"
q1 = q_auth(1)
a = P("desk-3501a001", "answer", "desk", "2026-11-23T09:58:00.000Z", "2026-11-23T09:40:00.000Z", bound_of(q1), id="q1",
      revision=1, picks=["Magic link"])
r = P("desk-3501r002", "retract", "desk", "2026-11-23T09:59:00.000Z", "2026-11-23T09:45:00.000Z", target=a["key"])
vs = {a["key"]: V("retracted", "answer", NOW, id="q1"), r["key"]: V("retracted", "retract", NOW, target=a["key"])}
before = {"state.json": record(S, 2, 2, 0, [q1]), "inbox.jsonl": b"", "press.jsonl": inbox([a, r])}
after = {"state.json": record(S, 3, 2, 0, [q1], verdicts=vs, press=cursor(a, r)), "inbox.jsonl": b"",
         "press.jsonl": inbox([a, r])}
shown_after = show(S, 3, [shown(q1)], sent=[v_sent(k, "retracted", v) for k, v in vs.items()])
case("press-retract-queued", "a press's retract, which names its target's key and no bound, after the press's answer "
     "it takes back: both retracted, the question open", 35, NOW, drain([a["key"], r["key"]]), vs, before, after,
     show(S, 2, [shown(q1)], sent=[q_sent(a, True), q_sent(r)]), shown_after,
     earlier=(show(S, 2, [shown(q1)]), shown_after))

# 36 · press-retract-too-late
S, NOW = session(36), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
T0 = "2026-11-23T09:40:00.000Z"
a = P("desk-3601a001", "answer", "desk", "2026-11-23T09:39:00.000Z", "2026-11-23T09:30:00.000Z", bound_of(q1), id="q1",
      revision=1, picks=["OAuth"])
r = P("desk-3601r002", "retract", "desk", "2026-11-23T09:59:00.000Z", "2026-11-23T09:58:00.000Z", target=a["key"])
out = dict(answer_out(a, q1, T0), press=a["press"])
va = V("applied", "answer", T0, id="q1")
vr = V("too-late", "retract", NOW, target=a["key"])
cl = {"q1": closed_answered(q1, a, T0)}
before = {"state.json": record(S, 5, 3, 0, [q2], [out], cl, {a["key"]: va}, 4, press=cursor(a)),
          "inbox.jsonl": b"", "press.jsonl": inbox([a, r])}
after = {"state.json": record(S, 6, 3, 0, [q2], [out], cl, {a["key"]: va, r["key"]: vr}, 4, press=cursor(a, r)),
         "inbox.jsonl": b"", "press.jsonl": inbox([a, r])}
shown_after = show(S, 6, [shown(q2)], sent=[v_sent(a["key"], "accepted", va), v_sent(r["key"], "too-late", vr)],
                   pending=[out], closed=cl)
case("press-retract-too-late", "a press's retract of a press's answer an earlier step applied: too-late", 36, NOW,
     drain([r["key"]]), {r["key"]: vr}, before, after,
     show(S, 5, [shown(q2)], sent=[v_sent(a["key"], "accepted", va), q_sent(r)], pending=[out], closed=cl),
     shown_after,
     earlier=(show(S, 5, [shown(q2)], sent=[v_sent(a["key"], "accepted", va)], pending=[out], closed=cl),
              shown_after))

# 37 · press-skipped
S, NOW = session(37), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
AT, PR = "2026-11-23T09:59:00.000Z", "2026-11-23T09:50:00.000Z"
bad = [P("desk-3701a001", "answer", "desk", AT, PR, id="q1", revision=1, picks=["OAuth"]),
       P("desk-3701d002", "dismiss", "desk", AT, PR, {"id": "q2", "revision": 1}, id="q2"),
       P("desk-3701a003", "answer", "desk", AT, PR, bound_of(q2), id="q1", revision=1, picks=["OAuth"]),
       P("desk-3701a004", "answer", "desk", AT, PR, bound_of(q1, revision=2), id="q1", revision=1, picks=["OAuth"]),
       P("maws-3701l005", "delivered", "maws", AT, PR, keys=["desk-3701a001"]),
       L("page-3701a006", "answer", "page", AT, id="q2", revision=1, picks=["Yes"])]
stray = P("page-3701d007", "dismiss", "page", AT, PR, bound_of(q2), id="q2")
before = {"state.json": record(S, 3, 3, 0, [q1, q2]), "inbox.jsonl": inbox([stray]), "press.jsonl": inbox(bad)}
after = {"state.json": record(S, 4, 3, offset(stray), [q1, q2], skipped=1, press=cursor(*bad, skipped=6)),
         "inbox.jsonl": inbox([stray]), "press.jsonl": inbox(bad)}
case("press-skipped", "lines no door of version 4 appends, each skipped with no verdict and counted in its file's "
     "skipped: in the press file an answer with no bound, a dismissal whose bound lacks its digest, an answer whose "
     "bound names another id, an answer whose bound names another revision, a delivered line with `press` and a line "
     "of today's; in the inbox a line that carries `press`", 37, NOW,
     drain([x["key"] for x in bad + [stray]]), {}, before, after,
     show(S, 3, [shown(q1), shown(q2)]), show(S, 4, [shown(q1), shown(q2)]),
     earlier=(show(S, 3, [shown(q1), shown(q2)]), show(S, 4, [shown(q1), shown(q2)])))

# 38 · today-beside-press
S, NOW = session(38), "2026-11-23T10:00:00.000Z"
q1, q2, q3 = q_auth(1), q_ship(2), q_empty(3)
q4 = question("q4", CACHE, "2026-11-23T09:04:00.000Z", "toolu_01Cach0038", YES_NO, "Cache key")
l1 = L("page-3801a001", "answer", "page", "2026-11-23T09:55:00.000Z", id="q1", revision=1, picks=["OAuth"])
l2 = L("maws-3801d002", "dismiss", "maws", "2026-11-23T09:56:00.000Z", id="q2")
l3 = L("desk-3801a003", "answer", "desk", "2026-11-23T09:57:00.000Z", id="q3", revision=1,
       text="Nothing waiting for you.")
l4 = L("cli-3801a004", "answer", "cli", "2026-11-23T09:58:00.000Z", id="q4", revision=1, picks=["No"])
p = P("desk-3801a005", "answer", "desk", "2026-11-23T09:59:00.000Z", "2026-11-23T09:50:00.000Z", bound_of(q1), id="q1",
      revision=1, picks=["Passkeys"])
today = [l1, l2, l3, l4]
outs = [answer_out(l1, q1, NOW), answer_out(l3, q3, NOW), answer_out(l4, q4, NOW)]
vs = {l1["key"]: V("applied", "answer", NOW, id="q1"), l2["key"]: V("applied", "dismiss", NOW, id="q2"),
      l3["key"]: V("applied", "answer", NOW, id="q3"), l4["key"]: V("applied", "answer", NOW, id="q4"),
      p["key"]: V("closed", "answer", NOW, id="q1", how="answered")}
cl = {"q1": closed_answered(q1, l1, NOW), "q2": closed_other(q2, "dismissed", NOW, l2["key"]),
      "q3": closed_answered(q3, l3, NOW), "q4": closed_answered(q4, l4, NOW)}
owed = [owed_answered(5, S, q1, l1), owed_closed(6, S, q2, "dismissed"), owed_answered(7, S, q3, l3),
        owed_answered(8, S, q4, l4)]
before = {"state.json": record(S, 5, 5, 0, [q1, q2, q3, q4]), "inbox.jsonl": inbox(today), "press.jsonl": inbox([p])}
after = {"state.json": record(S, 6, 5, offset(*today), [], outs, cl, vs, 9, owed, press=cursor(p)),
         "inbox.jsonl": inbox(today), "press.jsonl": inbox([p])}
shown_after = show(S, 6, [], sent=[v_sent(k, "closed" if k == p["key"] else "delivered" if v["kind"] == "dismiss" else
                                      "accepted", v) for k, v in vs.items()],
                   pending=outs, closed=cl)
shown_before = [shown(q1, l1), shown(q3, l3), shown(q4, l4)]
case("today-beside-press", "four lines of today's, one of each `by`, name no bound and are judged as before; a "
     "press's answer to the question one of them answers, unread with it, comes after the inbox and reads closed",
     38, NOW, drain([x["key"] for x in today + [p]]), vs, before, after,
     show(S, 5, shown_before, [{"id": "q2", "key": l2["key"]}], [q_sent(x) for x in today + [p]]), shown_after,
     earlier=(show(S, 5, shown_before, [{"id": "q2", "key": l2["key"]}], [q_sent(x) for x in today]), shown_after))

# 39 · press-after-earlier-step
S, NOW = session(39), "2026-11-23T10:00:00.000Z"
q1, q2 = q_auth(1), q_ship(2)
T0 = "2026-11-23T09:30:00.000Z"
k0 = L("page-3901a000", "answer", "page", "2026-11-23T09:29:00.000Z", id="q1", revision=1, picks=["OAuth"])
v0 = V("applied", "answer", T0, id="q1")
cl0 = {"q1": dict(closed_answered(q1, k0, T0), deliveredAt="2026-11-23T09:31:00.000Z")}
a = P("maws-3901a001", "answer", "maws", "2026-11-23T09:59:00.000Z", "2026-11-23T09:58:30.000Z", bound_of(q2), id="q2",
      revision=1, picks=["Yes"])
out = dict(answer_out(a, q2, NOW), press=a["press"])
va = V("applied", "answer", NOW, id="q2")
cl1 = {**cl0, "q2": closed_answered(q2, a, NOW)}
before = {"state.json": record(S, 6, 3, offset(k0), [q2], closed=cl0, verdicts={k0["key"]: v0}, log_next=4),
          "inbox.jsonl": inbox([k0]), "press.jsonl": inbox([a])}
after = {"state.json": record(S, 7, 3, offset(k0), [], [out], cl1, {k0["key"]: v0, a["key"]: va}, 5,
                              [owed_answered(4, S, q2, a)], press=cursor(a)),
         "inbox.jsonl": inbox([k0]), "press.jsonl": inbox([a])}
shown_after = show(S, 7, [], sent=[v_sent(k0["key"], "delivered", v0), v_sent(a["key"], "accepted", va)],
                   pending=[out], closed=cl1)
case("press-after-earlier-step", "a record as an earlier step left it (no `press` member, its inbox read to its end) "
     "beside a press file where a press's answer waits: a drain of version 4 reads the press file from 0 and applies "
     "it", 39, NOW, drain([a["key"]]), {a["key"]: va}, before, after,
     show(S, 6, [shown(q2, a)], sent=[v_sent(k0["key"], "delivered", v0), q_sent(a)], closed=cl0), shown_after,
     earlier=(show(S, 6, [shown(q2)], sent=[v_sent(k0["key"], "delivered", v0)], closed=cl0), shown_after))

# ------------------------------------------------------------------ an option's HTML preview (version 5; C9's Track H)
#
# An option may carry `previewFormat`, which the tool takes as "markdown" (the default) or "html" and the record keeps
# only as "html" (V9): a reader tests that one value, and draws every other preview, a block of HTML inside it
# included, as Markdown. Each case's `earlier.<side>.json` is the model a reader of version 4 computes from that side:
# it copies a stored question whole, so the marker is in it as stored, and it is the side's show (V15).

TABS_HTML = (
    '<!doctype html>\n<html><head><meta charset="utf-8"><style>\n'
    "body{margin:0;font:14px system-ui;color:var(--fg);background:var(--bg)}\n"
    "nav{display:flex;gap:4px;border-bottom:1px solid var(--border)}\n"
    "nav button{border:0;background:none;padding:8px 12px;color:var(--fg-muted)}\n"
    "nav button[aria-selected=true]{color:var(--fg);border-bottom:2px solid var(--accent)}\n"
    ".card{margin:12px;padding:12px;border:1px solid var(--border);border-radius:8px;background:var(--bg-raised)}\n"
    "</style></head><body>\n"
    '<nav><button aria-selected="true">General</button><button>Privacy</button><button>Billing</button></nav>\n'
    '<div class="card"><label><input type="checkbox" checked> Show the band</label><p id="saved">Saved.</p></div>\n'
    "<script>\n"
    'for (const b of document.querySelectorAll("nav button")) b.onclick = () => {\n'
    '  for (const o of document.querySelectorAll("nav button")) o.setAttribute("aria-selected", o === b)\n'
    "}\n"
    'document.querySelector("input").onchange = () => { document.getElementById("saved").textContent = "Saved just now." }\n'
    "</script></body></html>\n")
# MAWS's mockup test/fixtures/sheet/html-previews/settings-sidebar.html (V10's measure, 9,222 characters), whole: a
# preview marked html past a Markdown preview's 8,000, so every reader of the set meets one.
with open(os.path.join(HERE, "sheet-contract.settings-sidebar.html"), encoding="utf-8") as f_:
    SIDEBAR_HTML = f_.read()
assert len(SIDEBAR_HTML) == 9222, len(SIDEBAR_HTML)
MARKDOWN_PREVIEW = ("Today's page, its sections stacked in order.\n\n"
                    '<div class="note">\n  <b>General</b>, then <b>Privacy</b>, then <b>Billing</b>.\n</div>\n')
LAYOUT = "Which layout should the settings page take?"
LAYOUT_CONTEXT = "Both mockups draw in the app's own colors; the third option keeps today's page."
LAYOUT_OPTS = [{"label": "Sidebar", "description": "Sections in a sidebar, with Save and Discard.",
                "preview": SIDEBAR_HTML, "previewFormat": "html", "recommended": True},
               {"label": "Tabs", "description": "A tab a section; saved as you go.", "preview": TABS_HTML,
                "previewFormat": "html"},
               {"label": "One page", "description": "As today.", "preview": MARKDOWN_PREVIEW}]
# The entry as the agent wrote it: the third option names the default, which the record does not keep.
LAYOUT_ENTRY = {"question": LAYOUT, "header": "Settings layout", "context": LAYOUT_CONTEXT,
                "options": LAYOUT_OPTS[:2] + [dict(LAYOUT_OPTS[2], previewFormat="markdown")]}
NO_SURFACE_LINE = "No surface can show these questions right now; they wait on the sheet and show when one returns."
LAYOUT_RESULT = "Added q1.\n" + NO_SURFACE_LINE


def q_layout(n, asked, call):
    return question("q%d" % n, LAYOUT, asked, call, LAYOUT_OPTS, "Settings layout", context=LAYOUT_CONTEXT)


# 40 · html-preview
S, NOW = session(40), "2026-11-23T10:00:00.000Z"
CALL_H = "toolu_01Html0040"
qh = q_layout(1, NOW, CALL_H)
before = {"state.json": record(S, 1, 1, 0), "inbox.jsonl": b""}
after = {"state.json": record(S, 2, 2, 0, [qh], log_next=2, owed=[owed_question(1, S, qh)], projects={},
                              calls=[{"callId": CALL_H, "result": LAYOUT_RESULT}]),
         "inbox.jsonl": b""}
shown_before, shown_after = show(S, 1), show(S, 2, [shown(qh)])
case("html-preview", "a call, given inline, adds a question whose first two options mark their preview html, one "
     "whole HTML document with its style and its script (the first a real mockup of 9,222 characters, past a "
     "Markdown preview's 8,000), and whose third names the default, a Markdown preview "
     "holding a block of HTML: the record keeps the marker on the two and nothing on the third (V9)", 40, NOW,
     {"event": "call", "runner": "terminal", "remote": False, "acked": [],
      "call": {"callId": CALL_H, "asker": "main", "entries": [LAYOUT_ENTRY], "withdraw": []}},
     {}, before, after, shown_before, shown_after, earlier=(shown_before, shown_after))

# 41 · mixed
S, NOW = session(41), "2026-11-23T10:00:00.000Z"
q1, q2 = q_layout(1, "2026-11-23T09:01:00.000Z", "toolu_01Html0041"), q_ship(2)
a = L("page-4101a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q2", revision=1, picks=["Yes"])
before = {"state.json": record(S, 2, 3, 0, [q1, q2]), "inbox.jsonl": inbox([a])}
out = answer_out(a, q2, NOW)
va = V("applied", "answer", NOW, id="q2")
cl = {"q2": closed_answered(q2, a, NOW)}
after = {"state.json": record(S, 3, 3, offset(a), [q1], [out], cl, {a["key"]: va}, 4, [owed_answered(3, S, q2, a)]),
         "inbox.jsonl": inbox([a])}
shown_before = show(S, 2, [shown(q1), shown(q2, a)], sent=[q_sent(a)])
shown_after = show(S, 3, [shown(q1)], sent=[v_sent(a["key"], "accepted", va)], pending=[out], closed=cl)
case("mixed", "the acceptance's sheet for the marker: a question whose options mark their preview html beside one "
     "with neither; a queued answer to the second is applied and the first is byte for byte what it was (§S8's "
     "rows 1 to 8 are run on it)", 41, NOW, drain([a["key"]]), {a["key"]: va}, before, after,
     shown_before, shown_after, earlier=(shown_before, shown_after))

# ------------------------------------------------------------------ a video on a question (version 6; C9's Track V)
#
# A question may hold `videos` beside `references` (V5, §S1): each a captured video with its place among the entry's
# references as written, its bytes in the record's `videos/<sha256>` and never under `refs/`. A fixture's event holds
# a video's bytes inline, as an image's (§S2), and its `after/` tree holds exactly the files under `videos/` that the
# open questions name (V8). A fixture's recording is a few dozen bytes that carry its type's signature and nothing
# playable. Each case's `earlier.<side>.json` is the model a reader of version 5 computes from that side: it copies a
# stored question whole, so `videos` is in it as stored, with no `changed` on a video (V15).

MP4 = (b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41"
       b"\x00\x00\x00\x24free" b"MP4 fixture of the sheet's set; nothing to play")
MOV = (b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00qt  "
       b"\x00\x00\x00\x08wide" b"QuickTime fixture of the sheet's set; nothing to play")
WEBM = (b"\x1a\x45\xdf\xa3\xa3\x42\x86\x81\x01\x42\xf7\x81\x01\x42\xf2\x81\x04\x42\xf3\x81\x08\x42\x82\x84webm"
        b"\x42\x87\x81\x04\x42\x85\x81\x02" b"WebM fixture of the sheet's set; nothing to play")
VIDEO_TYPES = {"mp4": ("video/mp4", MP4), "mov": ("video/quicktime", MOV), "webm": ("video/webm", WEBM)}


def read_refusal(ext):
    """Read's own refusal of a recording by its name, as the engine (2.1.337) words it: what the module hands the step
    beside a video candidate, and what the step refuses bytes that are no video's with."""
    return ("This tool cannot read binary files. The file appears to be a binary .%s file. Use a skill for this file "
            "type if one is available, or a shell command or script that can read the format." % ext)


def video_ref(place, path, ext, mtime, data=None):
    """A video as the record keeps it (§S1)."""
    media, body = VIDEO_TYPES[ext]
    body = body if data is None else data
    return {"place": place, "path": path, "abs": "/Users/me/work/proj/" + path, "sha256": sha(body),
            "bytes": len(body), "kind": "video", "mediaType": media, "size": len(body), "mtimeMs": mtime}


def video_capture(ext, path, mtime, data=None):
    """A video capture given inline (§S2): its bytes, its facts and Read's own words for it."""
    body = VIDEO_TYPES[ext][1] if data is None else data
    return {"ok": True, "kind": "video", "abs": "/Users/me/work/proj/" + path,
            "base64": base64.b64encode(body).decode(), "size": len(body), "mtimeMs": mtime,
            "readRefusal": read_refusal(path.rsplit(".", 1)[1])}


def earlier_show(model):
    """A reader of version 5's model of a side: the side's show with no `changed` on a video (V15)."""
    model = json.loads(json.dumps(model))
    for q in model.get("open") or []:
        if "videos" in q:
            q["videos"] = [{k: v for k, v in x.items() if k != "changed"} for x in q["videos"]]
    return model


LOGIN_TS = "".join("export const step%d = %d;\n" % (n, n) for n in range(1, 13))
LOGIN_Q = "Does the login flow in these recordings match the design?"
LOGIN_CONTEXT = ("The design is the image; the first recording is the flow as built.\n\n"
                 "![the design](docs/login.png)\n\n![as built](recordings/login.mp4)\n")
LOGIN_REFS_IN = [{"path": "src/login.ts"}, {"path": "recordings/login.mp4"}, {"path": "recordings/login.mov"},
                 {"path": "docs/login.png"}, {"path": "recordings/login.webm"}]
LOGIN_ENTRY = {"question": LOGIN_Q, "header": "Login flow", "context": LOGIN_CONTEXT, "options": YES_NO,
               "references": LOGIN_REFS_IN}
LOGIN_TEXT_REF = {"path": "src/login.ts", "abs": "/Users/me/work/proj/src/login.ts", "sha256": sha(LOGIN_TS),
                  "bytes": len(LOGIN_TS.encode()), "kind": "text", "startLine": 1, "numLines": 12, "totalLines": 12,
                  "size": len(LOGIN_TS.encode()), "mtimeMs": 1763888100000}
LOGIN_IMAGE_REF = {"path": "docs/login.png", "abs": "/Users/me/work/proj/docs/login.png", "sha256": sha(PNG),
                   "bytes": len(PNG), "kind": "image", "mediaType": "image/png", "size": len(PNG),
                   "mtimeMs": 1763887000000}
LOGIN_VIDEOS = [video_ref(2, "recordings/login.mp4", "mp4", 1763888200000),
                video_ref(3, "recordings/login.mov", "mov", 1763888300000),
                video_ref(5, "recordings/login.webm", "webm", 1763888400000)]
LOGIN_CAPTURES = [
    {"ok": True, "abs": LOGIN_TEXT_REF["abs"], "kind": "text", "content": LOGIN_TS, "startLine": 1, "numLines": 12,
     "totalLines": 12, "size": LOGIN_TEXT_REF["size"], "mtimeMs": LOGIN_TEXT_REF["mtimeMs"]},
    video_capture("mp4", "recordings/login.mp4", 1763888200000),
    video_capture("mov", "recordings/login.mov", 1763888300000),
    {"ok": True, "abs": LOGIN_IMAGE_REF["abs"], "kind": "image", "base64": base64.b64encode(PNG).decode(),
     "mediaType": "image/png", "size": len(PNG), "mtimeMs": LOGIN_IMAGE_REF["mtimeMs"]},
    video_capture("webm", "recordings/login.webm", 1763888400000)]
LOGIN_BODIES = {"refs/" + sha(LOGIN_TS): LOGIN_TS, "refs/" + sha(PNG): PNG}
LOGIN_FILES = {"videos/" + sha(body): body for _, body in VIDEO_TYPES.values()}
LOGIN_RESULT = "Added q1.\n" + NO_SURFACE_LINE


def q_login(n, asked, call):
    q = question("q%d" % n, LOGIN_Q, asked, call, YES_NO, "Login flow", context=LOGIN_CONTEXT,
                 refs=[LOGIN_TEXT_REF, LOGIN_IMAGE_REF])
    q["videos"] = [dict(v) for v in LOGIN_VIDEOS]
    return q


def video_case(name, covers, n, now, event, verdicts, before, after, show_before, show_after):
    case(name, covers, n, now, event, verdicts, before, after, show_before, show_after,
         earlier=(earlier_show(show_before), earlier_show(show_after)))


# 42 · video
S, NOW = session(42), "2026-11-23T10:00:00.000Z"
CALL_V = "toolu_01Video0042"
qv = q_login(1, NOW, CALL_V)
before = {"state.json": record(S, 1, 1, 0), "inbox.jsonl": b""}
after = {"state.json": record(S, 2, 2, 0, [qv], log_next=2, owed=[owed_question(1, S, qv)], projects={},
                              calls=[{"callId": CALL_V, "result": LOGIN_RESULT}]),
         "inbox.jsonl": b"", **LOGIN_BODIES, **LOGIN_FILES}
video_case("video", "a call, given inline, adds a question that references a text, an MP4, a QuickTime file, an "
           "image and a WebM file, in that order, its context placing the image and the first recording: the record "
           "keeps the text and the image in references with their bodies under refs/, and the three recordings in "
           "videos at places 2, 3 and 5, their bytes under videos/ by their hash and never under refs/ (V5, V6)",
           42, NOW, {"event": "call", "runner": "terminal", "remote": False, "acked": [],
                     "call": {"callId": CALL_V, "asker": "main",
                              "entries": [{"entry": LOGIN_ENTRY, "captures": LOGIN_CAPTURES}], "withdraw": []}},
           {}, before, after, show(S, 1), show(S, 2, [shown(qv)]))

# 43 · video-revised
S, NOW = session(43), "2026-11-23T10:00:00.000Z"
qv = q_login(1, "2026-11-23T09:01:00.000Z", "toolu_01Video0043")
CALL_R = "toolu_01Vrev0043"
REVISED = {"id": "q1", "question": LOGIN_Q, "header": "Login flow", "options": YES_NO,
           "references": [{"path": "src/login.ts"}]}
qr = question("q1", LOGIN_Q, NOW, CALL_R, YES_NO, "Login flow", revision=2, refs=[LOGIN_TEXT_REF])
REVISED_RESULT = "Revised q1 (revision 2).\n" + NO_SURFACE_LINE
before = {"state.json": record(S, 2, 2, 0, [qv]), "inbox.jsonl": b"", **LOGIN_BODIES, **LOGIN_FILES}
after = {"state.json": record(S, 3, 2, 0, [qr], calls=[{"callId": CALL_R, "result": REVISED_RESULT}]),
         "inbox.jsonl": b"", **LOGIN_BODIES}
video_case("video-revised", "a revise, given inline, of the question with three recordings that names the text "
           "alone: the question holds no videos member, the step removes every file under videos/ no open question "
           "names, and the bodies under refs/ are kept (V8)", 43, NOW,
           {"event": "call", "runner": "terminal", "remote": False, "acked": [],
            "call": {"callId": CALL_R, "asker": "main", "withdraw": [],
                     "entries": [{"entry": REVISED, "captures": [LOGIN_CAPTURES[0]]}]}},
           {}, before, after, show(S, 2, [shown(qv)]), show(S, 3, [shown(qr)]))

# 44 · video-closed
S, NOW = session(44), "2026-11-23T10:00:00.000Z"
qv = q_login(1, "2026-11-23T09:01:00.000Z", "toolu_01Video0044")
a = L("page-4401a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q1", revision=1, picks=["Yes"])
before = {"state.json": record(S, 2, 2, 0, [qv]), "inbox.jsonl": inbox([a]), **LOGIN_BODIES, **LOGIN_FILES}
out = answer_out(a, qv, NOW)
va = V("applied", "answer", NOW, id="q1")
cl = {"q1": closed_answered(qv, a, NOW)}
after = {"state.json": record(S, 3, 2, offset(a), [], [out], cl, {a["key"]: va}, 3, [owed_answered(2, S, qv, a)]),
         "inbox.jsonl": inbox([a]), **LOGIN_BODIES}
video_case("video-closed", "an answer applied to the question with three recordings: the outcome is pending, the "
           "question closed with nothing of its videos kept, and its files under videos/ are gone in the same step, "
           "since no open question names them (V8)", 44, NOW, drain([a["key"]]), {a["key"]: va}, before, after,
           show(S, 2, [shown(qv, a)], sent=[q_sent(a)]),
           show(S, 3, [], sent=[v_sent(a["key"], "accepted", va)], pending=[out], closed=cl))

# 45 · mixed-video
S, NOW = session(45), "2026-11-23T10:00:00.000Z"
q1, q2 = q_layout(1, "2026-11-23T09:01:00.000Z", "toolu_01Html0045"), q_ship(2)
q3 = q_login(3, "2026-11-23T09:03:00.000Z", "toolu_01Video0045")
a = L("page-4501a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q2", revision=1, picks=["Yes"])
before = {"state.json": record(S, 2, 4, 0, [q1, q2, q3]), "inbox.jsonl": inbox([a]), **LOGIN_BODIES, **LOGIN_FILES}
out = answer_out(a, q2, NOW)
va = V("applied", "answer", NOW, id="q2")
cl = {"q2": closed_answered(q2, a, NOW)}
after = {"state.json": record(S, 3, 4, offset(a), [q1, q3], [out], cl, {a["key"]: va}, 5,
                              [owed_answered(4, S, q2, a)]),
         "inbox.jsonl": inbox([a]), **LOGIN_BODIES, **LOGIN_FILES}
video_case("mixed-video", "the acceptance's sheet for a video: mixed's question whose options mark their preview html, "
           "its question with neither, and a third with three recordings; a queued answer to the one with neither is "
           "applied, the other two are byte for byte what they were and the recordings' files stay (§S8's rows 9 to "
           "17 are run on it)", 45, NOW, drain([a["key"]]), {a["key"]: va}, before, after,
           show(S, 2, [shown(q1), shown(q2, a), shown(q3)], sent=[q_sent(a)]),
           show(S, 3, [shown(q1), shown(q3)], sent=[v_sent(a["key"], "accepted", va)], pending=[out], closed=cl))

# ------------------------------------------------------------------ a closed question kept whole (version 7; C11)
#
# Every case above whose step closes a question holds its `closed/<id>.json` in `after/` (`closings`): an answer, a
# press's answer, a dismissal, the fallback's withdrawal. This one is a call's withdrawal, on a record where a step
# died after it had written two answered questions' files and before its replace, and the person took both answers
# back before the next one.

# 46 · withdrawn
S, NOW = session(46), "2026-11-23T10:00:00.000Z"
CALL_W = "toolu_01Wdrw0046"
T0, T1 = "2026-11-23T09:40:00.000Z", "2026-11-23T09:41:00.000Z"
q1, q2 = q_auth(1), dict(q_login(2, "2026-11-23T09:30:00.000Z", "toolu_01Video0046"), revision=2, asker=REVIEWER)
a1 = L("page-4601a001", "answer", "page", "2026-11-23T09:39:58.000Z", id="q1", revision=1, picks=["Passkeys"])
a2 = L("page-4601a002", "answer", "page", "2026-11-23T09:39:58.000Z", id="q2", revision=2, picks=["No"])
r1 = L("page-4601r003", "retract", "page", "2026-11-23T09:40:30.000Z", target=a1["key"])
r2 = L("page-4601r004", "retract", "page", "2026-11-23T09:40:31.000Z", target=a2["key"])
tail = [a1, a2, r1, r2]
vs = {a1["key"]: V("retracted", "answer", T1, id="q1"), a2["key"]: V("retracted", "answer", T1, id="q2"),
      r1["key"]: V("retracted", "retract", T1, target=a1["key"]),
      r2["key"]: V("retracted", "retract", T1, target=a2["key"])}
LEFT = {"closed/q1.json": whole(q1, closed_answered(q1, a1, T0), answer_out(a1, q1, T0)),
        "closed/q2.json": whole(q2, closed_answered(q2, a2, T0), answer_out(a2, q2, T0))}
cl = {"q2": closed_other(q2, "withdrawn", NOW)}
before = {"state.json": record(S, 5, 3, offset(*tail), [q1, q2], verdicts=vs), "inbox.jsonl": inbox(tail),
          **LEFT, **LOGIN_BODIES, **LOGIN_FILES}
after = {"state.json": record(S, 6, 3, offset(*tail), [q1], closed=cl, verdicts=vs, log_next=4,
                              owed=[owed_closed(3, S, q2, "withdrawn")],
                              calls=[{"callId": CALL_W, "result": "Withdrew q2.\n" + NO_SURFACE_LINE}]),
         "inbox.jsonl": inbox(tail), **LEFT, **LOGIN_BODIES}
sent = [v_sent(k, "retracted", v) for k, v in vs.items()]
case("withdrawn", "a call, given inline, withdraws a subagent's question at revision 2 that has references and "
     "recordings: closed/q2.json is the question whole, its recordings named and their files under videos/ gone. The "
     "record holds, before, what a step that died before its replace left: a closed/q1.json and a closed/q2.json of "
     "answers taken back since. q2's is written over; q1 is still open, so its file stays and no reader shows it", 46,
     NOW, {"event": "call", "runner": "terminal", "remote": False, "acked": [],
           "call": {"callId": CALL_W, "asker": "main", "entries": [], "withdraw": ["q2"]}},
     {}, before, after, show(S, 5, [shown(q1), shown(q2)], sent=sent), show(S, 6, [shown(q1)], sent=sent, closed=cl))

# ------------------------------------------------------------------ the envelopes (I7), each with its record

EXAMPLES = []


def example(name, n, recipient, rec, extra, envelope, more=None, runner="terminal"):
    sess = "5eed0000-0000-4000-8000-0000000000e%d" % n
    EXAMPLES.append(name)
    base = "examples/%s/" % name
    put(base + "case.json", dump({"recipient": recipient, "runner": runner, "tz": "UTC"}))
    put("%sinput/sheet/%s/state.json" % (base, sess), dump(rec))
    for path, data in sorted(extra.items()):
        put("%sinput/sheet/%s/%s" % (base, sess, path), data)
    put(base + "envelope.txt", envelope)
    for path, data in (more or {}).items():
        put(base + path, data)


# terminal: the plan's own example
S = "5eed0000-0000-4000-8000-0000000000e1"
UP = "%s/sheet/%s/uploads/sketch.png" % (HOME, S)
q7 = question("q7", AUTH, "2026-11-23T15:10:00.000Z", "toolu_01Auth00e1", AUTH_OPTS, "Auth method", revision=2,
              multi=True)
q8 = question("q8", EMPTY_Q, "2026-11-23T14:02:11.000Z", "toolu_01Empt00e1", (), "Empty state")
q9 = question("q9", "Keep the legacy export button?", "2026-11-23T14:05:00.000Z", "toolu_01Expo00e1", YES_NO,
              "Export")
q10 = question("q10", "Which log level in production?", "2026-11-23T14:06:00.000Z", "toolu_01Logs00e1",
               [opt("info", recommended=True), opt("debug")], "Log level")
q11 = question("q11", "Rename the settings page?", "2026-11-23T14:07:00.000Z", "toolu_01Name00e1", YES_NO, "Naming")
q12 = question("q12", SHIP, "2026-11-23T15:30:00.000Z", "toolu_01Ship00e1", YES_NO, "Migration", asker=REVIEWER)
l8 = L("page-7f3a91c3", "answer", "page", "2026-11-23T16:40:05.000Z", id="q8", revision=1,
       text="Nothing waiting for you.")
BT = "page-b7f3a91c"
l7 = L("page-7f3a91c2", "answer", "page", "2026-11-23T17:09:58.000Z", id="q7", revision=2,
       picks=["OAuth", "Passkeys"], text="passkeys only on mobile", images=["uploads/sketch.png"], batch=BT)
l9 = L("page-7f3a91c4", "dismiss", "page", "2026-11-23T17:09:58.000Z", id="q9", batch=BT)
l12 = L("cli-20c41d07", "answer", "cli", "2026-11-23T17:12:00.000Z", id="q12", revision=1, picks=["Yes"])
l11 = L("page-7f3a91c5", "dismiss", "page", "2026-11-23T17:15:00.000Z", id="q11")
A8, A7, A12, A11 = ("2026-11-23T17:02:00.000Z", "2026-11-23T17:10:00.000Z", "2026-11-23T17:12:01.000Z",
                    "2026-11-23T17:15:01.000Z")
pend = [answer_out(l8, q8, A8, across=True), answer_out(l7, q7, A7), dismiss_out(l9, q9, A7),
        answer_out(l12, q12, A12), dismiss_out(l11, q11, A11)]
rec = record(S, 23, 13, 0, [q10], pend,
             {"q7": closed_answered(q7, l7, A7), "q8": closed_answered(q8, l8, A8),
              "q9": closed_other(q9, "dismissed", A7, l9["key"]), "q11": closed_other(q11, "dismissed", A11, l11["key"]),
              "q12": closed_answered(q12, l12, A12)},
             {l8["key"]: V("applied", "answer", A8, id="q8"), l7["key"]: V("applied", "answer", A7, id="q7"),
              l9["key"]: V("applied", "dismiss", A7, id="q9"), l12["key"]: V("applied", "answer", A12, id="q12"),
              l11["key"]: V("applied", "dismiss", A11, id="q11")}, 18)
KEYS = ["page-7f3a91c2", "page-7f3a91c3", "cli-20c41d07", "page-7f3a91c4", "page-7f3a91c5"]
BLK = block({"v": 1, "keys": KEYS, "answered": [
    {"id": "q7", "revision": 2, "picks": [1, 2], "text": "passkeys only on mobile", "images": [UP]},
    {"id": "q8", "revision": 1, "picks": [], "text": "Nothing waiting for you.", "images": []},
    {"id": "q12", "revision": 1, "picks": [1], "text": "", "images": []}], "dismissed": ["q9", "q11"]})
example("terminal", 1, "main", rec, {"uploads/sketch.png": PNG}, "\n".join([
    "[sheet v1] The human answered questions on your sheet.",
    'q7 "Which auth method should the login use?" → OAuth, Passkeys. Their text: "passkeys only on mobile"',
    "[Image source: %s]" % UP,
    'q8 (asked 2026-11-23 14:02, answered 2026-11-23 16:40, while this session was stopped) "What should the empty '
    'state say?" → their text: "Nothing waiting for you."',
    'q12 (from the subagent reviewer, a1b2c3, which has ended) "Ship the migration today?" → Yes.',
    "Dismissed: q9, q11.",
    BLK]))

# long: one Send of four answers of 20,000 characters
S = "5eed0000-0000-4000-8000-0000000000e2"
WORDS = ["alpha", "bravo", "charlie", "delta"]
LONGS = [(("Answer %d, about %s: the whole of it matters, every part of this text. " % (i + 1, w)) * 400)[:20000]
         for i, w in enumerate(WORDS)]
qs = [question("q%d" % (i + 1), "What should section %d of the guide cover?" % (i + 1), "2026-11-23T09:0%d:00.000Z" % i,
               "toolu_01Guid%04d" % i, header="Guide %d" % (i + 1)) for i in range(4)]
BL = "page-b2000001"
ls = [L("page-e2a0000%d" % (i + 1), "answer", "page", "2026-11-23T10:00:00.000Z", id="q%d" % (i + 1), revision=1,
        text=LONGS[i], batch=BL) for i in range(4)]
AC = "2026-11-23T10:00:01.000Z"
TF = ["texts/%s.txt" % sha(t) for t in LONGS]
rec = record(S, 5, 5, 0, [], [answer_out(ls[i], qs[i], AC, text_file=TF[i]) for i in range(4)],
             {"q%d" % (i + 1): closed_answered(qs[i], ls[i], AC) for i in range(4)},
             {ls[i]["key"]: V("applied", "answer", AC, id="q%d" % (i + 1)) for i in range(4)}, 9)
ABS = ["%s/sheet/%s/%s" % (HOME, S, f) for f in TF]
example("long", 2, "main", rec, {TF[i]: LONGS[i] for i in range(4)}, "\n".join([
    "[sheet v1] The human answered questions on your sheet.",
    'q1 "What should section 1 of the guide cover?" → their text, 20,000 characters, is in %s and begins: %s'
    % (ABS[0], jstr(LONGS[0][:500] + "…")),
    'q2 "What should section 2 of the guide cover?" → their text, 20,000 characters, is in %s and begins: %s'
    % (ABS[1], jstr(LONGS[1][:500] + "…")),
    'q3 "What should section 3 of the guide cover?" → their text: %s' % jstr(LONGS[2]),
    'q4 "What should section 4 of the guide cover?" → their text: %s' % jstr(LONGS[3]),
    block({"v": 1, "keys": [x["key"] for x in ls], "answered": [
        {"id": "q%d" % (i + 1), "revision": 1, "picks": [], "text": LONGS[i][:500], "textCut": True,
         "textFile": ABS[i], "images": []} for i in range(4)], "dismissed": []})]))

# more: five Sends of fifty dismissals
S = "5eed0000-0000-4000-8000-0000000000e3"
qs = [question("q%d" % n, "Keep test fixture %d?" % n, "2026-11-23T09:00:00.000Z", "toolu_01Fixt%04d" % ((n - 1) // 20),
               YES_NO) for n in range(1, 251)]
ds = [L("page-e3d%04d" % n, "dismiss", "page", "2026-11-23T10:0%d:00.000Z" % ((n - 1) // 50), id="q%d" % n,
        batch="page-b300000%d" % ((n - 1) // 50 + 1)) for n in range(1, 251)]
ACS = ["2026-11-23T10:0%d:01.000Z" % s for s in range(5)]
rec = record(S, 6, 251, 0, [], [dismiss_out(ds[n], qs[n], ACS[n // 50]) for n in range(250)],
             {"q%d" % (n + 1): closed_other(qs[n], "dismissed", ACS[n // 50], ds[n]["key"]) for n in range(250)},
             {ds[n]["key"]: V("applied", "dismiss", ACS[n // 50], id="q%d" % (n + 1)) for n in range(250)}, 501)
example("more", 3, "main", rec, {}, "\n".join([
    "[sheet v1] The human dismissed questions on your sheet; no answer will come for them. More follows.",
    "Dismissed: %s." % ", ".join("q%d" % n for n in range(1, 201)),
    block({"v": 1, "keys": [d["key"] for d in ds[:200]], "answered": [],
           "dismissed": ["q%d" % n for n in range(1, 201)], "more": True})]))

# imported: a pick of an imported question's 201-character label
S = "5eed0000-0000-4000-8000-0000000000e4"
TWIN_LABEL = LEGACY_LABEL[:200] + ", and a second look"     # shares its first 200 characters with LEGACY_LABEL
qi = question("q1", "Which rollout gate?", ASK_AT, ASK_CALL,
              [opt("No gate", "Ship to everyone at once."), opt(LEGACY_LABEL, "Every gate the note lists."),
               opt(TWIN_LABEL, "Every gate, then a review.")], "Gate", imported={"callId": ASK_CALL, "index": 0})
li = L("page-e4a00001", "answer", "page", "2026-11-23T10:00:00.000Z", id="q1", revision=1, picks=[TWIN_LABEL])
AC = "2026-11-23T10:00:01.000Z"
rec = record(S, 3, 2, 0, [], [answer_out(li, qi, AC)], {"q1": closed_answered(qi, li, AC)},
             {li["key"]: V("applied", "answer", AC, id="q1")}, 3, imports={ASK_CALL: ["q1"]})
example("imported", 4, "main", rec, {}, "\n".join([
    "[sheet v1] The human answered questions on your sheet.",
    'q1 "Which rollout gate?" → %s….' % TWIN_LABEL[:200],
    block({"v": 1, "keys": [li["key"]], "answered": [{"id": "q1", "revision": 1, "picks": [3], "text": "",
                                                     "images": []}], "dismissed": []})]))

# subagent: one answer for a running subagent, taken; the main conversation's own outcome is not its
S = "5eed0000-0000-4000-8000-0000000000e5"
EXPLORER = {"agentId": "a7c0ffee", "name": "explorer"}
q3 = question("q3", CACHE, "2026-11-23T09:40:00.000Z", "toolu_01Cach00e5", [opt("Yes"), opt("No")], "Cache key",
              asker=EXPLORER)
q4 = q_ship(4)
l3 = L("page-e5a00003", "answer", "page", "2026-11-23T10:00:00.000Z", id="q3", revision=1, picks=["Yes"],
       text="and the region")
l4 = L("page-e5a00004", "answer", "page", "2026-11-23T10:00:30.000Z", id="q4", revision=1, picks=["No"])
A3, A4 = "2026-11-23T10:00:01.000Z", "2026-11-23T10:00:31.000Z"
rec = record(S, 6, 5, 0, [], [answer_out(l3, q3, A3, recipient={"agentId": "a7c0ffee"}, taken=True),
                              answer_out(l4, q4, A4)],
             {"q3": closed_answered(q3, l3, A3), "q4": closed_answered(q4, l4, A4)},
             {l3["key"]: V("applied", "answer", A3, id="q3"), l4["key"]: V("applied", "answer", A4, id="q4")}, 7)
example("subagent", 5, {"agentId": "a7c0ffee"}, rec, {}, "\n".join([
    "From the human, through the question tool, not from your coordinator: answers to questions you put on the sheet.",
    "[sheet v1] The human answered questions on your sheet.",
    'q3 "Should the cache key include the locale?" → Yes. Their text: "and the region"',
    block({"v": 1, "keys": [l3["key"]], "answered": [{"id": "q3", "revision": 1, "picks": [1],
                                                     "text": "and the region", "images": []}], "dismissed": []})]))

# split: one Send that no file can shrink leaves in two envelopes. Forty answers of exactly 2,000 characters each
# (a text has a file only past 2,000, so packing rule 2 carries nothing), one call of the door; rule 3 takes the
# batch's outcomes in order while they fit: twenty-two, then, once those landed, the other eighteen.
S = "5eed0000-0000-4000-8000-0000000000e6"
SPLIT_FIRST = 22
qs = [question("q%d" % n, "Which wording for message %d?" % n, "2026-11-23T09:00:00.000Z", "toolu_01Word0006")
      for n in range(1, 41)]
WORDING = [(("Wording %d: say it plainly, once, and stop. " % n) * 100)[:2000] for n in range(1, 41)]
assert all(len(t) == 2000 for t in WORDING)
ls = [L("page-e6a%04d" % n, "answer", "page", "2026-11-23T10:00:00.000Z", id="q%d" % n, revision=1,
        text=WORDING[n - 1], batch="page-b6000001") for n in range(1, 41)]
AC, LANDED = "2026-11-23T10:00:01.000Z", "2026-11-23T10:00:05.000Z"
outs = [answer_out(ls[i], qs[i], AC) for i in range(40)]
vs = {x["key"]: V("applied", "answer", AC, id=x["id"]) for x in ls}
cl = {"q%d" % (i + 1): closed_answered(qs[i], ls[i], AC) for i in range(40)}
for i in range(8):                    # the 32 answered last keep their answer's line (I2): one replace accepted all 40
    del cl["q%d" % (i + 1)]["answer"]
rec = record(S, 2, 41, 0, [], outs, cl, vs, 81)
landed = record(S, 3, 41, 0, [], outs[SPLIT_FIRST:],
                {k: dict(c, deliveredAt=LANDED) if int(k[1:]) <= SPLIT_FIRST else c for k, c in cl.items()}, vs, 81)


def split_line(i):
    return "q%d %s → their text: %s" % (i + 1, jstr(qs[i]["question"]), jstr(WORDING[i]))


def split_block(span, more):
    return block({"v": 1, "keys": [ls[i]["key"] for i in span], "answered": [
        {"id": "q%d" % (i + 1), "revision": 1, "picks": [], "text": WORDING[i][:500], "textCut": True, "images": []}
        for i in span], "dismissed": [], **({"more": True} if more else {})})


def split_first(n):
    return "\n".join(["[sheet v1] The human answered questions on your sheet. More follows."]
                     + [split_line(i) for i in range(n)] + [split_block(range(n), True)])


def u16(text):
    return len(text.encode("utf-16-le")) // 2


assert u16(split_first(SPLIT_FIRST)) <= 60000 < u16(split_first(SPLIT_FIRST + 1)), "twenty-two fit, twenty-three do not"
second = "\n".join(["[sheet v1] The human answered questions on your sheet."]
                   + [split_line(i) for i in range(SPLIT_FIRST, 40)] + [split_block(range(SPLIT_FIRST, 40), False)])
example("split", 6, "main", rec, {}, split_first(SPLIT_FIRST), {
    "then/case.json": dump({"recipient": "main", "runner": "terminal", "tz": "UTC"}),
    "then/input/sheet/%s/state.json" % S: dump(landed),
    "then/envelope.txt": second})

# pressed, pressed-maws (version 4, §W7): an answer a press made, applied at a start hours after it was pressed, beside
# an answer of today's across the same stop and a press's answer a drain accepted; in each runner the same text
for name, n, runner in (("pressed", 7, "terminal"), ("pressed-maws", 8, "maws")):
    S = "5eed0000-0000-4000-8000-0000000000e%d" % n
    qa = question("q1", AUTH, "2026-11-22T18:00:00.000Z", "toolu_01Auth00e%d" % n, AUTH_OPTS, "Auth method")
    qb = question("q2", SHIP, "2026-11-22T18:05:00.000Z", "toolu_01Ship00e%d" % n, YES_NO, "Migration")
    qc = question("q3", EMPTY_Q, "2026-11-23T09:30:00.000Z", "toolu_01Empt00e%d" % n, (), "Empty state")
    la = P("desk-e%d00a001" % n, "answer", "desk", "2026-11-23T09:00:00.000Z", "2026-11-23T01:15:00.000Z", bound_of(qa),
           id="q1", revision=1, picks=["OAuth"])
    lb = L("page-e%d00a002" % n, "answer", "page", "2026-11-23T08:30:00.000Z", id="q2", revision=1, picks=["Yes"])
    lc = P("maws-e%d00a003" % n, "answer", "maws", "2026-11-23T09:40:00.000Z", "2026-11-23T03:00:00.000Z", bound_of(qc),
           id="q3", revision=1, text="Nothing waiting for you.")
    TA, TC = "2026-11-23T09:05:00.000Z", "2026-11-23T09:41:00.000Z"
    pend = [dict(answer_out(la, qa, TA, across=True), press=la["press"]), answer_out(lb, qb, TA, across=True),
            dict(answer_out(lc, qc, TC), press=lc["press"])]
    rec = record(S, 9, 4, offset(lb), [], pend,
                 {"q1": closed_answered(qa, la, TA), "q2": closed_answered(qb, lb, TA),
                  "q3": closed_answered(qc, lc, TC)},
                 {la["key"]: V("applied", "answer", TA, id="q1"), lb["key"]: V("applied", "answer", TA, id="q2"),
                  lc["key"]: V("applied", "answer", TC, id="q3")}, 7, press=cursor(la, lc))
    example(name, n, "main", rec, {}, "\n".join([
        "[sheet v1] The human answered questions on your sheet.",
        'q1 (asked 2026-11-22 18:00, answered 2026-11-23 01:15, while this session was stopped) "Which auth method '
        'should the login use?" → OAuth.',
        'q2 (asked 2026-11-22 18:05, answered 2026-11-23 08:30, while this session was stopped) "Ship the migration '
        'today?" → Yes.',
        'q3 "What should the empty state say?" → their text: "Nothing waiting for you."',
        block({"v": 1, "keys": [la["key"], lb["key"], lc["key"]], "answered": [
            {"id": "q1", "revision": 1, "picks": [1], "text": "", "images": []},
            {"id": "q2", "revision": 1, "picks": [1], "text": "", "images": []},
            {"id": "q3", "revision": 1, "picks": [], "text": "Nothing waiting for you.", "images": []}],
            "dismissed": []})]), runner=runner)

# html-preview (version 5, V13): an answer to the question whose options mark their preview html, beside an open question
# with a marked option. The envelope names the picked label alone: it is what the same record composes with every
# `previewFormat` taken out, byte for byte.
S = "5eed0000-0000-4000-8000-0000000000e9"
qa = q_layout(1, "2026-11-23T09:01:00.000Z", "toolu_01Html00e9")
qb = question("q2", "And the account page, in the same layout?", "2026-11-23T09:02:00.000Z", "toolu_01Acct00e9",
              [LAYOUT_OPTS[0], {"label": "Keep it"}], "Account layout")
la = L("page-e900a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q1", revision=1, picks=["Sidebar"])
TA = "2026-11-23T10:00:00.000Z"
rec = record(S, 4, 3, offset(la), [qb], [answer_out(la, qa, TA)], {"q1": closed_answered(qa, la, TA)},
             {la["key"]: V("applied", "answer", TA, id="q1")}, 4)
example("html-preview", 9, "main", rec, {}, "\n".join([
    "[sheet v1] The human answered questions on your sheet.",
    'q1 "Which layout should the settings page take?" → Sidebar.',
    block({"v": 1, "keys": [la["key"]], "answered": [
        {"id": "q1", "revision": 1, "picks": [1], "text": "", "images": []}], "dismissed": []})]))

# video (version 6, V13): an answer to the question with three recordings, beside an open question with a recording.
# The envelope names the picked label alone: it is what the same record composes with every `videos` taken out, byte
# for byte.
S = "5eed0000-0000-4000-8000-0000000000e7"
qa = q_login(1, "2026-11-23T09:01:00.000Z", "toolu_01Video00e7")
qb = question("q2", "And the sign-up flow in this one?", "2026-11-23T09:02:00.000Z", "toolu_01Sign00e7", YES_NO,
              "Sign-up flow")
qb["videos"] = [video_ref(1, "recordings/signup.mp4", "mp4", 1763888500000)]
la = L("page-e700a001", "answer", "page", "2026-11-23T09:59:00.000Z", id="q1", revision=1, picks=["Yes"])
TA = "2026-11-23T10:00:00.000Z"
rec = record(S, 4, 3, offset(la), [qb], [answer_out(la, qa, TA)], {"q1": closed_answered(qa, la, TA)},
             {la["key"]: V("applied", "answer", TA, id="q1")}, 4)
example("video", 7, "main", rec, {}, "\n".join([
    "[sheet v1] The human answered questions on your sheet.",
    'q1 "Does the login flow in these recordings match the design?" → Yes.',
    block({"v": 1, "keys": [la["key"]], "answered": [
        {"id": "q1", "revision": 1, "picks": [1], "text": "", "images": []}], "dismissed": []})]))

put("examples/surface.json", dump({"v": 1, "name": "mawsd", "pid": 4321, "url": "http://sheet.localhost:47590",
                                   "reach": "local", "heartbeatAt": "2026-11-23T10:00:00.000Z"}))
put("examples/surface.v2.json", dump({
    "v": 2, "name": "mawsd-cards", "pid": 4321, "url": "https://desk.example/cards/mref-0000000000000001",
    "reach": "remote", "heartbeatAt": "2026-12-01T10:00:00.000Z",
    "projects": ["5eed0000-0000-4000-8000-0000000000a1", "5eed0000-0000-4000-8000-0000000000a2"]}))


# ------------------------------------------------------------------ the result's grammar (I6, X7)

def call(input_, result, parsed):
    return {"input": input_, "result": result, "parsed": parsed}


def entry(q, **f):
    return {"question": q, **f}


NOSURFACE = "No surface can show these questions right now; they wait on the sheet and show when one returns."
RESULTS = [
    call({"ask": [entry("Which auth method should the login use?", header="Auth method",
                        options=[{"label": "OAuth", "recommended": True}, {"label": "Passkeys"}],
                        references=[{"path": "src/auth.ts", "lines": [40, 80]}])]
          + [entry("Question %d of the batch?" % n) for n in range(2, 9)]},
         "Added q1, q2, q3, q4, q5, q6, q7, q8.",
         {"form": "sentences", "added": [{"id": "q%d" % n} for n in range(1, 9)], "revised": [], "withdrew": []}),
    call({"ask": [entry("Which log level in production?"), entry("Ship the migration today?", id="q3"),
                  entry("Rename the settings page?")], "withdraw": ["q2"]},
         "Added q7, q8. Revised q3 (revision 2). Withdrew q2.\n" + NOSURFACE,
         {"form": "sentences", "added": [{"id": "q7"}, {"id": "q8"}], "revised": [{"id": "q3", "revision": 2}],
          "withdrew": ["q2"]}),
    call({"ask": [entry("Which log level in production?"), entry("Ship the migration today?", id="q3"),
                  entry("Is this check right?", references=[{"path": "src/x.ts"}]),
                  entry("Rename the settings page?")], "withdraw": ["q5"]},
         "Added q7 (entry 1), q8 (entry 4). Revised q3 (entry 2, revision 2).\n"
         "Not done: entry 3, the reference src/x.ts could not be read: permission denied. "
         "q5 is not open (answered at 14:05).",
         {"form": "sentences", "added": [{"id": "q7", "entry": 1}, {"id": "q8", "entry": 4}],
          "revised": [{"id": "q3", "entry": 2, "revision": 2}], "withdrew": []}),
    call({"ask": [entry("Keep the export?", options=[{"label": "Yes"}, {"label": "Yes"}]),
                  entry("Which log level in production?")]},
         'Added q4 (entry 2).\nNot done: entry 1, two options share the label "Yes".',
         {"form": "sentences", "added": [{"id": "q4", "entry": 2}], "revised": [], "withdrew": []}),
    call({"withdraw": ["q3"]},
         "Nothing done.\nNot done: q3 is not open (withdrawn at 09:12).",
         {"form": "nothing"}),
    call({"ask": [entry("Ship the migration today?")]},
         "Nothing done.\nNot done: the sheet could not be written (no step answered); call again.",
         {"form": "nothing"}),
    call({"ask": [entry("Ship the migration today?")]},
         "Outcome not known yet.\nThe sheet did not answer. Do not repeat this call: what it did will be told to you.",
         {"form": "unknown"}),    # html-preview's call (version 5): two options marked html, the third naming the default
    call({"ask": [LAYOUT_ENTRY]}, LAYOUT_RESULT,
         {"form": "sentences", "added": [{"id": "q1"}], "revised": [], "withdrew": []}),
    # video's call (version 6): a text, three recordings and an image among one entry's references
    call({"ask": [LOGIN_ENTRY]}, LOGIN_RESULT,
         {"form": "sentences", "added": [{"id": "q1"}], "revised": [], "withdrew": []}),
]
put("grammar/result.examples.json", dump(RESULTS))

ITEM = r"q[0-9]+(?: \(entry [0-9]+\))?"
RITEM = r"q[0-9]+ \((?:entry [0-9]+, )?revision [0-9]+\)"
WID = r"q[0-9]+"
ADDED, REVISED, WITHDREW = ("Added %s(?:, %s)*\\." % (ITEM, ITEM), "Revised %s(?:, %s)*\\." % (RITEM, RITEM),
                            "Withdrew %s(?:, %s)*\\." % (WID, WID))
FIRST_LINE = "^(?:Nothing done\\.|Outcome not known yet\\.|%s(?: %s)?(?: %s)?|%s(?: %s)?|%s)$" % (
    ADDED, REVISED, WITHDREW, REVISED, WITHDREW, WITHDREW)

put("grammar/result.md", """# A call's result (contract X7; plan I6)

The tool's result is text. Its first line has a fixed grammar, so a stored call is read from its input and this
line alone, long after the sheet's record is gone.

    first-line = sentences / "Nothing done." / "Outcome not known yet."
    sentences  = sentence *( " " sentence )
    sentence   = added / revised / withdrew              ; in this order, each at most once
    added      = "Added " item *( ", " item ) "."
    revised    = "Revised " ritem *( ", " ritem ) "."
    withdrew   = "Withdrew " id *( ", " id ) "."
    item       = id [ " (entry " n ")" ]
    ritem      = id " (" [ "entry " n ", " ] "revision " n ")"
    id         = "q" 1*DIGIT        n = 1*DIGIT

- The sentences: what a call changed. Ids stand in the order of the call's entries; `n` is an entry's place in
  `ask`, from 1, and every `item` and `ritem` carries it exactly when some entry or withdrawal of the call was
  refused.
- `Nothing done.`: every part of the call was refused, or the call was foreclosed. The sheet is as it was.
- `Outcome not known yet.`: neither the call's step nor its settling answered. The second line reads `The sheet
  did not answer. Do not repeat this call: what it did will be told to you.` A reader draws no ids for such a call
  and does not look for the notice that follows it.

A second line, present when anything was refused, reads `Not done: ` and one clause per refusal, each closed by a
period. A last line, when no surface can show the questions:
`%s`

A denial (the whole call refused before any step) is the engine's error result and has none of these lines.

## The pattern a reader matches

The first line, whole (ECMAScript and Python `re` alike):

    %s

Parsed, as `result.examples.json` holds it under `parsed`:

    { "form": "sentences", "added": [ { "id", "entry"? } ], "revised": [ { "id", "entry"?, "revision" } ],
      "withdrew": [ id ] }
    { "form": "nothing" }           { "form": "unknown" }

## The clauses of `Not done:`

    entry <n>, the reference <path> could not be read: <reason>
    entry <n>, two options share the label "<label>"
    entry <n>, an option's preview needs a single-select question
    entry <n>, an option's previewFormat needs a preview                (version 5)
    entry <n>, a Markdown preview is at most 8,000 characters          (version 5)
    entry <n>, multiSelect needs options
    entry <n>, lines must be [a, b] with 1 <= a <= b
    entry <n>, a string holds a lone UTF-16 surrogate
    entry <n>, <id> is not open (<how> at <HH:MM>)             how: answered, dismissed, withdrawn, never asked
    entry <n>, <id> was asked by <the main conversation | the subagent <name>>; only its asker revises it
    entry <n>, the sheet holds 500 open questions
    <id> is not open (<how> at <HH:MM>)
    <id> was asked by <...>; only its asker or the main conversation withdraws it
    the sheet could not be written (<why>); call again                 a foreclosed call's one clause

A label in a clause is cut at 200 characters; a time is the session machine's local time.

A video's reference (version 6) is refused with one of these reasons, each after `the reference <path> could not be
read: `. The module gives the first six, the step the last five; the module also gives the step's `it is not a
regular file reached through no link` for a video whose path does not resolve:

    a video takes no line range
    it is a link, and a Read of the file it leads to was not let through: <the reason given>
    this engine build is not one the sheet has verified for a video
    Read's refusal of it could not be shown to be Read's own
    it is outside the session's folder and the directories its settings add; copy it into the project
    the session's folder could not be read
    it is not a regular file reached through no link
    it is in a folder macOS protects, which the sheet does not read from here; copy it into the project
    the file changed while it was being read; call again
    the video is <size>, past the 64 MB the sheet keeps for one
    the sheet's videos would be past 256 MB together (it holds <size>)

`<size>` is a size as a person reads it (`12 KB`, `3.5 MB`, `64 MB`). A file Read refused by its name whose bytes are
no video's is refused with Read's own words for it (`This tool cannot read binary files. …`), as Read gave them.
""" % (NOSURFACE, FIRST_LINE))


# ------------------------------------------------------------------ the door's two refusals (version 3; §T5)
#
# What `sminos sheet put` prints on standard output with exit 5 (the record fell back) and exit 6 (the keeper a put
# was judged for no longer keeps it), each beside `<name>.case.json`: the fixture whose record it ran on (its `before`
# side), the command's arguments and the line on standard input. Nothing is appended in either.

S27, Y27 = session(27), successor(27)
S28, Y28 = session(28), successor(28)
put("examples/door/fell-back.json", dump({"session": S28, "fallback": {"successor": Y28, "why": "today"}}))
put("examples/door/fell-back.case.json", dump({
    "fixture": "refused-fell-back", "args": ["sheet", "put", "--session", S28, "--no-wait"], "exit": 5,
    "stdin": jline(L("page-2801a009", "answer", "page", "2026-11-23T10:01:00.000Z", id="q1", revision=1,
                     picks=["OAuth"])) + "\n"}))
put("examples/door/keeper-changed.json", dump({"session": S27, "keeper": Y27, "keeperGen": 1}))
put("examples/door/keeper-changed.case.json", dump({
    "fixture": "refused-not-keeper",
    "args": ["sheet", "put", "--session", S27, "--keeper", S27, "--keeper-gen", "0", "--no-wait"], "exit": 6,
    "stdin": jline(L("page-2701a009", "answer", "page", "2026-11-23T10:01:00.000Z", id="q1", revision=1,
                     picks=["OAuth"])) + "\n"}))


# ------------------------------------------------------------------ the door and a press (version 4; C10's §W5)
#
# `version.json` and `version-session.json`: what `sminos sheet version` prints in its two forms.
# `press-results.json`: what `put` prints for a press's lines once the session's step has judged every key, one of
# each verdict a press's line can have. And a call refused for each of §W2's rules, for a mixed call, for a press's
# call on a record that holds nothing and for a pick no label of the question its bound meets, each exit 2 with
# nothing on standard output and nothing appended; beside the last, the same pick under a bound that does not meet
# the question, exit 0.

# From version 5 with `putStorage` (V19): this door takes `put --storage` (doperpowers #783).
put("examples/door/version.json", dump({"set": VERSION, "putStorage": True}))
put("examples/door/version-session.json", dump({
    "set": VERSION, "putStorage": True, "session": session(30), "keeper": session(30), "running": False,
    "startSet": VERSION}))
T = "2026-11-23T10:00:00.000Z"
put("examples/door/press-results.json", dump({"session": session(30), "results": [
    {"key": "desk-p0000001", "state": "applied", "verdict": "applied", "kind": "answer", "at": T, "id": "q1"},
    {"key": "desk-p0000002", "state": "stale", "verdict": "stale", "kind": "answer", "at": T, "id": "q2",
     "current": 2},
    {"key": "desk-p0000003", "state": "stale", "verdict": "stale", "kind": "dismiss", "at": T, "id": "q3",
     "current": 3},
    {"key": "desk-p0000004", "state": "closed", "verdict": "closed", "kind": "dismiss", "at": T, "id": "q4",
     "how": "answered"},
    {"key": "desk-p0000005", "state": "retracted", "verdict": "retracted", "kind": "retract", "at": T,
     "target": "desk-p0000009"},
    {"key": "desk-p0000006", "state": "too-late", "verdict": "too-late", "kind": "retract", "at": T,
     "target": "desk-p0000001"}]}))


def handed(line):
    """A press's line as a caller hands it to the door: no `at`, which the door stamps."""
    return {k: v for k, v in line.items() if k != "at"}


S30 = session(30)
q1, q2 = q_auth(1), q_ship(2)
PR = "2026-11-23T09:50:00.000Z"
DOOR_PRESS = {
    "press-no-bound": [P("desk-d0000001", "answer", "desk", None, PR, id="q1", revision=1, picks=["OAuth"])],
    "press-bound-part": [P("desk-d0000002", "dismiss", "desk", None, PR, {"id": "q2", "revision": 1}, id="q2")],
    "press-bound-other-id": [P("desk-d0000003", "answer", "desk", None, PR, bound_of(q2), id="q1", revision=1,
                               picks=["OAuth"])],
    "press-bound-other-revision": [P("desk-d0000004", "answer", "desk", None, PR, bound_of(q1, revision=2), id="q1",
                                     revision=1, picks=["OAuth"])],
    "press-retract-bound": [P("desk-d0000005", "retract", "desk", None, PR, bound_of(q1), target="desk-d0000001")],
    "press-names-at": [P("desk-d0000006", "answer", "desk", "2026-11-23T09:59:00.000Z", PR, bound_of(q1), id="q1",
                         revision=1, picks=["OAuth"])],
    "press-no-time": [dict(P("desk-d0000007", "dismiss", "desk", None, PR, bound_of(q2), id="q2"), press={})],
    "press-delivered": [P("maws-d0000008", "delivered", "maws", None, PR, keys=["desk-d0000001"])],
    "bound-without-press": [dict(L("page-d0000009", "dismiss", "page", "2026-11-23T09:59:00.000Z", id="q2"),
                                 bound=bound_of(q2))],
    "press-mixed": [P("desk-d0000010", "answer", "desk", None, PR, bound_of(q1), id="q1", revision=1, picks=["OAuth"]),
                    L("page-d0000011", "dismiss", "page", "2026-11-23T09:59:00.000Z", id="q2")],
    "press-pick-no-label": [P("desk-d0000012", "answer", "desk", None, PR, bound_of(q1), id="q1", revision=1,
                              picks=["Maybe"])],
}
for name, lines in DOOR_PRESS.items():
    put("examples/door/%s.case.json" % name, dump({
        "fixture": "press-answer-applied", "args": ["sheet", "put", "--session", S30, "--no-wait"], "exit": 2,
        "stdin": "".join(jline({k: v for k, v in x.items() if v is not None}) + "\n" for x in lines)}))
put("examples/door/press-on-empty-record.case.json", dump({
    "fixture": "empty", "side": "after", "args": ["sheet", "put", "--session", session(1), "--no-wait"], "exit": 2,
    "stdin": jline(handed(P("desk-d0000013", "dismiss", "desk", None, PR, bound_of(q1), id="q1"))) + "\n"}))
SHOWN_MAYBE = question_digest(dict(q1, options=[opt("Maybe")]))     # q1 as another wording offered it
UNMET = P("desk-d0000014", "answer", "desk", None, PR, bound_of(q1, digest=SHOWN_MAYBE), id="q1", revision=1,
          picks=["Maybe"])
put("examples/door/press-pick-unbound.case.json", dump({
    "fixture": "press-answer-applied", "args": ["sheet", "put", "--session", S30, "--no-wait"], "exit": 0,
    "stdin": jline(handed(UNMET)) + "\n"}))
put("examples/door/press-pick-unbound.json", dump({"session": S30, "results": [{"key": UNMET["key"],
                                                                               "state": "queued"}]}))


# ------------------------------------------------------------------ the digest's vectors (version 4; C10's §W3)
#
# `digest/vectors.json`: [{name, question, canonical, digest}], `question` as state.json stores it, `canonical` the
# exact text hashed and `digest` its SHA-256, both null where the question has none. Computed by this generator's own
# writer (canon), never by sminos_sheet.question_digest. A lone surrogate is written as its \u escape, the one place a
# document of the set holds one: UTF-8 has no form for it.

TEXT_REF = {"path": "src/auth.ts", "abs": "/Users/me/work/proj/src/auth.ts", "sha256": sha(AUTH_TS),
            "bytes": len(AUTH_TS.encode()), "kind": "text", "startLine": 40, "numLines": 41, "totalLines": 212,
            "size": 6120, "mtimeMs": 1763888400000}
IMAGE_REF = {"path": "docs/login.png", "abs": "/Users/me/work/proj/docs/login.png", "sha256": sha(PNG),
             "bytes": len(PNG), "kind": "image", "mediaType": "image/png", "size": len(PNG), "mtimeMs": 1763887000000}
DQ = question("q7", AUTH, "2026-11-23T09:01:00.000Z", "toolu_01Dige0001", AUTH_OPTS, "Auth method",
              context="The two checks disagree on expiry.", refs=[dict(TEXT_REF, lines=[40, 80])])


def dq(**f):
    return dict(DQ, **f)


def opts_with(**f):
    return [dict(AUTH_OPTS[0], **f)] + AUTH_OPTS[1:]


VECTOR_QUESTIONS = [
    ("main asker", DQ),
    ("agent asker", dq(asker=REVIEWER)),
    ("header absent", {k: v for k, v in DQ.items() if k != "header"}),
    ("header empty", dq(header="")),
    ("context absent", {k: v for k, v in DQ.items() if k != "context"}),
    ("description absent", dq(options=[{k: v for k, v in AUTH_OPTS[0].items() if k != "description"}]
                              + AUTH_OPTS[1:])),
    ("description present", DQ),
    ("preview present", dq(options=opts_with(preview="```ts\nlogin()\n```"))),
    # An option's previewFormat (version 5) is outside the digest: the same question with it and without it.
    ("previewFormat html", dq(options=opts_with(preview="<p>Tabs</p>", previewFormat="html"))),
    ("previewFormat taken out", dq(options=opts_with(preview="<p>Tabs</p>"))),
    # A question's videos (version 6) are outside the digest: the same question with them and without them.
    ("videos", dq(videos=[video_ref(2, "recordings/login.mp4", "mp4", 1763888200000)])),
    ("recommended false", dq(options=AUTH_OPTS[:1] + [dict(AUTH_OPTS[1], recommended=False)] + AUTH_OPTS[2:])),
    ("recommended absent", DQ),
    ("recommended true absent", dq(options=[{k: v for k, v in AUTH_OPTS[0].items() if k != "recommended"}]
                                   + AUTH_OPTS[1:])),
    ("text reference with lines", DQ),
    ("text reference without lines", dq(references=[TEXT_REF])),
    ("image reference", dq(references=[IMAGE_REF])),
    ("image reference with lines", dq(references=[dict(IMAGE_REF, lines=[1, 1])])),
    ("no references", dq(references=[])),
    ("strings", dq(question='a "quote", a \\ backslash, \b\t\n\f\r, \x01\x1f\x7f,   , \U0001F600, é',
                   header="\U0001F600 é", options=[{"label": "\x00  "}])),
    # Each alone, so a writer in another language is held to these three one at a time: written as themselves, never
    # escaped (C6's scale review, 2026-12-03).
    ("string-del", dq(question="before\x7fafter")),
    ("string-u2028", dq(question="before\u2028after")),
    ("string-u2029", dq(question="before\u2029after")),
    ("lone surrogate", dq(question="half an emoji: \ud83d, then the rest")),
    ("lone surrogate as U+FFFD", dq(question="half an emoji: �, then the rest")),
    ("abs changed", dq(references=[dict(TEXT_REF, lines=[40, 80], abs="/Users/me/elsewhere/src/auth.ts")])),
    ("bytes changed", dq(references=[dict(TEXT_REF, lines=[40, 80], bytes=1)])),
    ("size changed", dq(references=[dict(TEXT_REF, lines=[40, 80], size=1)])),
    ("mtimeMs changed", dq(references=[dict(TEXT_REF, lines=[40, 80], mtimeMs=1)])),
    ("totalLines changed", dq(references=[dict(TEXT_REF, lines=[40, 80], totalLines=999)])),
    ("importedFrom added", dq(importedFrom={"callId": "toolu_01Dige0001", "index": 0})),
    ("revision 2", dq(revision=2)),
    ("revision 2^53 - 1", dq(revision=MAX_SAFE)),
    ("revision 1.0", dq(revision=1.0)),
    ("revision 2^53", dq(revision=MAX_SAFE + 1)),
    ("revision 1e21", dq(revision=1e21)),
    ("revision 1.5", dq(revision=1.5)),
    ("revision -1", dq(revision=-1)),
    ("agent asker with no name", dq(asker={"agentId": "a1b2c3"})),
]
DIGEST_VECTORS = [{"name": n, "question": qn, "canonical": canonical_of(qn), "digest": question_digest(qn)}
                  for n, qn in VECTOR_QUESTIONS]
_by = {v["name"]: v for v in DIGEST_VECTORS}
for a_, b_ in (("lone surrogate", "lone surrogate as U+FFFD"), ("main asker", "abs changed"),
               ("main asker", "bytes changed"), ("main asker", "size changed"), ("main asker", "mtimeMs changed"),
               ("main asker", "totalLines changed"), ("main asker", "importedFrom added"),
               ("main asker", "revision 1.0"), ("main asker", "recommended false"),
               ("previewFormat html", "previewFormat taken out"), ("main asker", "videos")):
    assert _by[a_]["digest"] == _by[b_]["digest"], (a_, b_)
for a_, b_ in (("header absent", "header empty"), ("main asker", "revision 2"), ("main asker", "agent asker"),
               ("main asker", "description absent"), ("main asker", "preview present"),
               ("main asker", "recommended true absent"), ("main asker", "text reference without lines"),
               ("main asker", "context absent")):
    assert _by[a_]["digest"] != _by[b_]["digest"], (a_, b_)
for n_, ch_ in (("string-del", "\x7f"), ("string-u2028", "\u2028"), ("string-u2029", "\u2029")):
    assert '"question":"before%safter"' % ch_ in _by[n_]["canonical"], n_
assert len({_by[n_]["digest"] for n_ in ("string-del", "string-u2028", "string-u2029", "main asker")}) == 4
assert [v["name"] for v in DIGEST_VECTORS if v["digest"] is None] == [
    "revision 2^53", "revision 1e21", "revision 1.5", "revision -1", "agent asker with no name"]


def escaped(data):
    """A document's bytes with each lone surrogate written as its \\u escape."""
    text_ = (json.dumps(data, sort_keys=True, indent=1, ensure_ascii=False) + "\n")
    return "".join("\\u%04x" % ord(c) if 0xD800 <= ord(c) <= 0xDFFF else c for c in text_).encode()


put("digest/vectors.json", escaped(DIGEST_VECTORS))


# ------------------------------------------------------------------ the schemas, the README, the manifest

for name, body in (("state", STATE_SCHEMA), ("closed-question", CLOSED_QUESTION_SCHEMA), ("inbox-line", INBOX_SCHEMA), ("press-line", PRESS_LINE_SCHEMA),
                   ("show", SHOW_SCHEMA),
                   ("delivery", DELIVERY_SCHEMA), ("surface", SURFACE_SCHEMA), ("surface.v2", SURFACE_V2_SCHEMA),
                   ("tool-input", TOOL_INPUT_SCHEMA)):
    put("schema/%s.schema.json" % name, dump(body))

put("README.md", """# The question sheet's published set

What a second repository reads of the question sheet, frozen at one revision of doperpowers (contracts X1, X2, X3,
X4 and X7 of MAWS's `docs/doperpowers/specs/2026-11-23-question-sheet-design.md`; the execution plan
`docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md` in this repository, I1 to I7). Every file here is
written by `sminos/tests/sheet-contract.gen.py`, by hand from the composite's §4.2 and the plan's tables, never by
an implementation; `sminos/tests/test_sheet_contract.py` holds sminos to it. A change after the set is published is a
ruling of the composite's writer, and raises `version` in `MANIFEST.json`.

## Files

| path | what it is |
|---|---|
| `MANIFEST.json` | `{v, version, files: {path: sha256}, digest}`; `digest` is the SHA-256 of the lines `<sha256>  <path>\\n` of every other file, sorted by path |
| `schema/state.schema.json` | a record's `state.json` (I2): structure, not the tool input's bounds |
| `schema/closed-question.schema.json` | one `closed/<id>.json` of a record: a question kept whole when it closed (version 7) |
| `schema/inbox-line.schema.json` | one line of `inbox.jsonl` (I3) |
| `schema/press-line.schema.json` | one line of a record's `press.jsonl`, a press's line (version 4) |
| `schema/show.schema.json` | what `sminos sheet show --json` prints (I4) |
| `schema/delivery.schema.json` | the `<sheet-delivery>` block (I7) |
| `schema/surface.schema.json` | a surface's registration, version 1 (composite §7) |
| `schema/surface.v2.schema.json` | a surface's registration, version 2: the cards registration of a machine whose endpoint carries sheets to the phone |
| `schema/tool-input.schema.json` | the tool's input (composite §2.1 with §1's limits), without descriptions |
| `examples/<name>/` | an envelope (`envelope.txt`) with the record it was composed from (`input/sheet/<session>/`) and `case.json` `{recipient, runner, tz}`; `split/then/` is the second envelope of `split`'s Send, composed from its record once the first envelope landed |
| `examples/surface.json` | a registration |
| `examples/surface.v2.json` | a version-2 registration |
| `grammar/result.md` | the first line of a call's result: its grammar and the pattern a reader matches |
| `grammar/result.examples.json` | stored calls, `[{input, result, parsed}]` |
| `examples/door/<name>.json` | what `sminos sheet put` prints on standard output with exit 5 (`fell-back`) and exit 6 (`keeper-changed`); `press-results.json`, what it prints for a press's lines once each key has a verdict, one of each verdict a press's line can have; `press-pick-unbound.json`, what it prints for the one press's call below that exits 0 |
| `examples/door/<name>.case.json` | `{fixture, side?, args, stdin, exit}`: the fixture whose `before` record (or `side`'s) the put ran on, its arguments and its lines; each `press-*` and `bound-without-press` case exits 2 with nothing on standard output and nothing appended, but `press-pick-unbound` |
| `examples/door/version.json`, `version-session.json` | what `sminos sheet version` prints, without and with `--session` (version 4; `putStorage` from version 5) |
| `digest/vectors.json` | `[{name, question, canonical, digest}]`: a question as `state.json` stores it, the exact text its digest is taken over and the digest, both null where it has none (version 4) |
| `fixtures/<case>/` | one step of the record: `case.json` `{name, covers, session, now, event, verdicts, as?}`, `before/` and `after/` (each a `$SMINOS_HOME`: `sheet/<session>/...`, and for a moved conversation `sheet/.keepers/<session>` and another session's record beside it), `show.before.json`, `show.after.json`; from version 4 a case may hold `earlier.before.json` and `earlier.after.json`, the model a reader of the version before the case's computes from that side (version 3's for a case of version 4, version 4's for one of version 5, version 5's for one of version 6) |
| `sheet/<session>/press.jsonl` | in a record, beside `inbox.jsonl`: a press's lines, appended by the door alone (version 4) |
| `sheet/<session>/videos/<sha256>` | in a record: a video's bytes, whole, named by their SHA-256; only the files an open question's `videos` names (version 6) |
| `sheet/<session>/closed/<id>.json` | in a record: a question whole as it stood when it closed, with its answer; written by the step that closed it (version 7) |

The schemas are JSON Schema 2020-12 held to `type`, `properties`, `required`, `additionalProperties`, `enum`,
`const`, `items`, `minItems`, `maxItems`, `minLength`, `maxLength`, `minimum`, `pattern`, `oneOf` and `$ref` into
the same file's `$defs` (lengths in code points); any validator takes them. A `pattern` is ECMA-262, as JSON Schema
says, with no flags: each is anchored `^...$` and `$` is the end of input, so a string with a newline after it does
not match. A Python reader matches the whole string (`re.fullmatch`, or `\\Z` for `$`); a Python JSON Schema
validator that reads `$` as Python does lets a value with a newline after it through (a known limit: the door checks
strictly). A verdict, an outcome and
a closed question are discriminated shapes: each variant is a closed object with its own fields required, so a field
that belongs to another variant is refused.

## Reading the fixtures

- `event` is the step's input (I5) given inline; `now` is the step's clock, which stamps `at` and `acceptedAt`.
  `verdicts` is the verdict each key of the tail ends with.
- `session` is always the record's storage session, its directory's name; `as`, where present, is the session that
  ordered the step (a successor, a keeper, a predecessor), which is another. The cases of a moved conversation rest on
  a `continued-in` row in the engine's transcript, outside `$SMINOS_HOME`: `covers` says which.
- A side with no record has no directory: `before/` is absent where the step makes the record (`empty`,
  `imported-legacy`), and its `show.before.json` is `null` (`sminos sheet show` exits 3, `no sheet`).
- `after/` equals `before/` where the step changed nothing (`torn-tail`): nothing is replaced and `seq` stays.
- A reference's file exists nowhere (`/Users/me/...`), so a reader on any machine reads `changed: true`; so does a
  video's (version 6).
- A video's bytes in a fixture (version 6) are a few dozen that carry the type's signature (an MP4's, a QuickTime
  file's, a WebM file's) and nothing playable; an event holds them inline, as an image's, and `after/` holds under
  `videos/` exactly the files its open questions name. A playable recording is MAWS's own fixture.

## Reading the examples

- `envelope.txt` holds the envelope exactly, with no newline after its block; `{HOME}` stands for the
  `$SMINOS_HOME` the composer runs with. Times are in the zone `case.json` names.
- An example's record holds what the composer reads; its inbox is left out.

## Readings fixed with the set

Where the plan's shapes left a choice, the set takes one, the same in the plan's interfaces:

- **Serialization** (I1). A JSON document of the set is Python's `json.dumps(obj, sort_keys=True, indent=1,
  ensure_ascii=False)` and a newline, and a step's output is compared after the same serialization. An inbox line
  is compact JSON, its keys in the order its writer gave them.
- **A fixture's clock** (I1). `case.json` carries `now`, the step's time, beside the five fields I1 lists.
- **Always present** (I2). `import` is always `{never, calls}` and `log` always `{next, owed, projects}`; `calls`
  is a list. An answer's outcome always carries `picks`, `text` and `images` (`[]`, `""`, `[]` when the line had
  none); a dismissal's carries none of the three, and its `revision` is the question's at the dismissal. A record
  a `start` makes has an empty `inbox.jsonl` beside `state.json`.
- **`Verdict.at`** (I2) is when the step gave the verdict, for every verdict. When a question closed is
  `closed[id].at`, which `show` prints.
- **Cuts.** The envelope's prose cuts "at N with `…`" as the first N characters and `…`. Every cut of data is the
  first N characters with no mark: `Closed.question` (200), the receipt's text (80), `Closed.answer` (2,000), and
  `show`'s pending question (2,000) and labels (200).
- **What an answer leaves** (I2, I12). `Closed.answer` and the `answered` event the log is owed hold I7's line
  after the id in its full-text form: the question, `→`, the labels and `Their text:`, with no asker and no times
  (those belong to a delivery). The log's is whole; `Closed.answer` is its first 2,000 characters. `receipt` is
  written for an answered question only. A closed question keeps the `key` of the line that closed it.
- **A `delivered` line** (I2) sets `closed[id].deliveredAt` for each key it takes out of `pending`, as `landed`
  does. Only an answered question has a `deliveredAt`, and a dismissed one a step of before version 8 dismissed: a
  withdrawal is delivered to nobody (U5), nor is a dismissal from version 8.
- **`sent`** (I4) lists the keys with a verdict, sorted by key, then the queued lines in inbox order. A queued
  retract carries its `target`. A `delivered` line's own key reads `delivered` (verdict `applied`, never pending).
- **A line a reader drops** (I4) is one a drain skips (U2): it is not JSON (NaN and the infinities are not), it
  fails the line's schema, a string in it holds a lone UTF-16 surrogate, or it answers an open question at its
  current revision with a pick that is no label of it, or with two picks on a single-select question.
- **The door** (I3) refuses each of those it can see, exit 2 with nothing appended. An upload's name has a stem, the
  part before its final dot, of 1 to 250 characters. Its one `write`, should it come back short, is completed while
  the lock is held (a reader that takes no lock can see the call's first lines in the instant between a short write
  and the rest, or a rollback: a known limit); a write the file
  refuses is cut back to the file's length before the call, and the door exits 1 with nothing appended.
- **Picks by place** (I2, I4). A closed answered question keeps `places`, its picks as integers from 1 among the
  options of the answered revision, as the block carries them. `show --json` carries `places` on each pending answer
  too, read from the whole snapshot before any label is cut: two imported labels can share their first 200
  characters (the `imported` example's do). The cut labels stay beside them for display; the inbox line keeps
  labels.
- **A reader that cannot pair** (I4). The reader reads `state.json`, the inbox, `state.json` again, at most four
  times; if `seq` moved every time it returns nothing unverified: `sminos sheet show` exits 75, and a reader reads
  again.
- **Cuts in `show`'s pending outcomes** (I4), in both forms: the question at 2,000 characters, its header at 60,
  each label and each pick at 200, a subagent's name at 200. An agent id is at most 128 characters, a bound of this
  contract (the engine's ids are far shorter), and is never cut; nor is a question's id, which is at most
  `q999999999`.
- **A reader never fails on a record's strings** (I4). A lone UTF-16 surrogate in anything `show` prints is written
  as U+FFFD. A writer keeps them out: the door refuses them in a line (I3), the step refuses an entry whose strings
  hold one (its own refusal, U14) and an import replaces each with U+FFFD.
- **`show`'s own limits** (I4). The show schema states the cuts the reader makes (a pending outcome's question,
  header, labels, picks and asker's name); the state schema keeps the record's strings unbounded. A queued `sent`
  entry is discriminated by kind: an answer or dismissal carries its `id`, a retract its `target`, a `delivered` line
  neither. A handle's pattern bounds the question's id, not its revision.
- **No record** (I4). `show` exits 3 (`no sheet`); a fixture writes that as `null`.
- **The keyed form** (I4). `show --json --keys` (at most 50 keys) carries each pending outcome under the cuts
  above and its `text` as its first 500 characters, with `textCut: true` when it was longer and the record's
  `textFile` where it has one: every string it carries is bounded, and a hook reads it through a process call that
  returns at most 4 MiB. The unkeyed form carries texts whole.
- **A start's asks** (I5), inline or staged: `{callId, askedAt, questions}`, `questions` today's tool's objects as
  it held them.
- **The input schema** (I6) states neither the call's two rules nor an entry's own (U14): a preview on a
  multi-select question passes the schema and is refused by the entry check, alone. From version 5 the schema bounds a
  preview at 20,000 characters, and two rules of an entry's own hold the rest: an option's `previewFormat` needs a
  `preview`, and a preview not marked `html` is at most 8,000 characters. Each refuses its entry alone, with its
  clause (`grammar/result.md`), while the call's other entries apply.
- **Inside an envelope** (I7), `answered` and `dismissed` each list their questions by the id's number (q8 before
  q12). Which outcomes an envelope carries is the packing's; their order is the ids'.
- **The block** (I7) places `textCut` and `textFile` after `text`, and `more` after `dismissed`, each present only
  when true or when the text has a file.
- **A registration's version.** A file's `v` says which schema holds it. A reader takes a version it knows and
  passes over any other without counting it alive. A version-1 registration suits a session that is not under
  `SSH_CONNECTION`. A version-2 registration suits a session, under `SSH_CONNECTION` or not, only where it reaches
  it: the session is not private and its project's id is one of `projects`. A session not under `SSH_CONNECTION`
  takes a `local` registration before a `remote` one.
- **A record's own file.** A record's directory may hold `.incarnation`, the writer's own: 32 hex digits and a
  newline, minted once, by which a removal or a late projection tells a record from one made at the same path
  since. No fixture or example holds it. A reader before version 4 does not read it; one of version 4 reads it for
  its snapshot (below). Every reader ignores any name in a record's directory that it does not know. `sheet/` may hold directories of the writer's own whose names begin with a dot (its
  staging, its pointers, the evidence of a start's choice), which a reader does not read.
- **A record's keeper** (version 3). A conversation the engine moves to another session keeps its one record: its
  directory, `session` and `.incarnation` never change. `keeper` names the session that keeps it now and `keeperGen`
  how many times it changed (from 1; the two are present together), `formerKeepers` the keepers before the current
  one, oldest first, from the second change on (never the storage session). A record that names no keeper is its
  storage session's, at generation 0. Only the keeper delivers. A pending outcome's `seam` holds it since the keeper
  change of that generation, until the keeper settles whether it was delivered before the move: it stays accepted,
  is in no envelope, and leaves `pending` delivered (`landed`) or loses the mark. A record that `fallback` names fell
  back to its `successor` (`why`: `asked`, the successor asked on a record of its own before it found the move;
  `today`, its start chose today's tool): it has no deliverer, its open questions closed `withdrawn` with `reason`
  `moved`, and each outcome still pending carries `notDelivered` (`sent` where it had been a subagent's, which may
  have received it): accepted, and never delivered. A reader of an earlier version takes each member as a field it
  does not know: the record reads as its storage session's sheet, an outcome held or not delivered reads accepted.
- **An address** (version 3). A session named to `put` or `show` may be the record's storage session, its keeper or
  a former keeper, and is the one record whichever it is. `show`'s `session` stays the storage session, with the
  members above beside it where the record holds them; a put's result names the session asked.
- **The door's exits** (version 3). 0, 1, 2, 3 and 75 as above; 5, the record fell back; 6, the put named the keeper
  and generation it was judged for (`--keeper`, `--keeper-gen`) and the record's are others. For both nothing is
  appended and one JSON object is on standard output (`examples/door/`); exit 5 also says on standard error where
  the conversation went.
- **The door's storage address** (version 5). `sminos sheet put --storage <id>` appends to the record whose directory
  is that session and no other: no pointer or address redirects the append. It goes alone: beside a member or
  `--session` it is the door's usage error, exit 2, nothing appended. It takes an engine session's id. Its exits are
  any put's: 3 where that directory holds no record, 5 and 6 as above. For lines of today's the bridge is asked for
  verdicts only where the record's keeper's own address names that record; that address is still resolved, its
  pointer followed as any session's, to decide whether the bridge is asked, and it decides nothing else. Otherwise no
  bridge is asked and the lines read `queued`. A press's lines print as any press's (below). `--session` still names
  the record the session has a role on. A door that does not take `--storage` refuses it with its usage error, exit 2,
  nothing appended.
- **A surface that reads keepers** (version 3). Beside its registration `<name>.json` such a surface keeps
  `<name>.keepers`, the pid its registration names and a newline, written before the registration's first write and
  removed after its last. A move is followed only where every alive registration has one; elsewhere the record stays
  its storage session's, as before version 3.
- **A press's line** (version 4). An answer, a dismissal or a retract a person pressed on another surface (the
  hosted page, the MAWS app on another Mac), handed to the door later, perhaps days later. It is marked by the member
  `press`, `{at}`, the time it was pressed, and keeps one of today's four `by` (`desk` from the hosted page, `maws`
  from the app); a fifth `by` would be copied onto the outcome, where a reader of version 3 holds four. An answer or a
  dismissal carries `bound`, `{id, revision, digest}`: the question it was shown, `bound.id` the line's id and an
  answer's `bound.revision` its revision. A retract carries none: its target's key is its bound. A caller names no
  `at`: the door stamps its own on every press's line. A line that names `bound` without `press` is no line, and
  a line of `inbox.jsonl` that carries either is not valid there.
- **The press file** (version 4). A press's lines go to `press.jsonl` beside the inbox, which a step of before version
  4 never opens: such a step cannot consume a press's line it cannot judge. `state.json`'s `press`, `{offset,
  skipped}`, is how far a step read it and how many of its lines were not valid; absent, both read 0. A drain reads the
  inbox's unread lines and then the press file's as one sequence, so where a line of today's and a press's line for
  one question are unread together, the act made at the Mac wins and the press's reads `closed`. The file's cursor is
  repaired as the inbox's: a file shorter than the cursor is read from its end, and a state made beside a press file
  that holds bytes starts its cursor at its size. `press` and `laterVerdicts` are written only where they hold
  something, so a record no press touched is what version 3 writes.
- **A bound** (version 4). Judged by the step, under the lock, after the key: a key with a verdict answers it again and
  is never judged again (an applied line has changed its own question). A question not open reads `closed`. An open
  question whose revision or digest is not the bound's, either alone, reads `stale` with `current` its revision now,
  and nothing is applied, for a dismissal as for an answer. A press's answer whose bound holds and whose pick is no
  label of the question is not valid, and skipped. A dismissal's `stale` has a shape version 3 does not state, where
  `stale` is an answer's alone, so it is kept in `laterVerdicts`, which a reader of version 3 does not read. A key's
  verdict is looked up in `laterVerdicts`, then in `verdicts`. Both hold a key K only after a rollback, where an
  earlier step, which reads `verdicts` alone, wrote K there although `laterVerdicts` held it: for a retract of today's
  whose target is K, which it answered `retracted` (the retract's own key has its own verdict), or for a line of
  today's whose own key is K, an answer or a dismissal, which it applied. Either way K's verdict is `laterVerdicts`'.
- **The digest** (version 4). The lowercase hex SHA-256 of the UTF-8 bytes of the RFC 8785 form of a value built from
  the question as the record holds it, each lone surrogate written as U+FFFD first: `id`, `revision`, `asker` (`main`,
  or `{agentId, name}`), `question`, `header` (null where none), `options` (each `{label, description, preview,
  recommended}`: `label` as the option holds it, `description` and `preview` each null where absent, `recommended`
  true only where the option says true), `multiSelect`,
  `context` (null where none), `askedAt`, `callId` and `references` (each `{sha256, path, kind, lines, startLine,
  numLines, mediaType}`, each null where absent). Nothing else enters it. For this value the form is: no whitespace,
  an object's members in the order of their names, a number an integer from 0 to 2^53 - 1 in decimal digits (one
  written `1.0` as `1`), `"` and `\\` escaped by a backslash, U+0008, U+0009, U+000A, U+000C and U+000D as `\\b`,
  `\\t`, `\\n`, `\\f` and `\\r`, every other character below U+0020 as `\\u00xx` in lowercase hex, every other character as
  itself. A question with a number outside that, or an agent asker with no name, has no digest, and no bound meets it.
  It is MAWS's `boundQuestion` and `questionDigest` as they stand; a later definition is a new member of the bound,
  never a change to this one. An option's `previewFormat` (version 5) is not in it: a question's digest is the same
  with the marker as without (the vectors `previewFormat html` and `previewFormat taken out`).
- **The pressed time in an envelope** (version 4). An answer's line across a stop says "(asked …, answered …, while
  this session was stopped)"; where its outcome carries `press`, "answered" is `press.at`, unless that is after the
  outcome's own `at` (a hub's clock ahead of the Mac's), when it is `at`. The two are compared as the strings they
  are. Nothing else of an envelope changes: its block, its sentences, and an answer a drain accepted, which gives no
  time however long it waited (`examples/pressed/`, `examples/pressed-maws/`).
- **What the door admits of a press, and what it prints** (version 4). A call whose lines all carry `press` is a
  press's, and goes to the press file; one with none is today's; one with both is refused, exit 2. A press's call is
  taken only by a record that holds a question, a pending outcome or a closed entry (exit 2 otherwise): the one
  record a move's adoption deletes holds none, so none ever holds a press's line. An answer's picks are checked only
  where its bound meets the question; under a bound that does not meet it the line is taken, and the step reads it
  `stale`. For a press's lines `put` prints each key's verdict as the record it appended to holds it, `laterVerdicts`
  before `verdicts`, read again after the session is nudged while that record is provably the same (its
  `.incarnation`), else as it was at the append, else `queued`. The bridge's answer only wakes the session.
- **`sminos sheet version`** (version 4). It appends nothing and runs before any migration. With no session it prints
  `{"set": <n>}`; with `--session` (any address of a record) also `session`, `keeper`, `running` (whether the keeper's
  process runs) and `startSet` (the `set` of the keeper's last start receipt, null where none). From version 5 both
  forms also carry `putStorage`: `true` from a door that takes `put --storage`, absent from one that does not, which
  refuses `--storage` with its usage error (a door whose `set` is 4 may print either). A caller asks the form
  with no session first, and reads it three ways: exit 0 with an object whose `set` is 4 or more is a door that takes a
  press; exit 2 with no object on standard output is an earlier door (its parser does not know the verb, and it
  refuses a press's line too); anything else, a timeout among them, is unknown, to be asked again. With a session,
  exit 3 is a session with no sheet and exit 2 an address that names none; neither is an earlier door. `startSet` is
  history: a reload of the plugin changes the step and keeps the receipt. It is for what a person is told, never a
  ground to judge a press safe: a press's line waits in the press file whatever it says.
- **A reader's snapshot** (version 4). A reader reads the record's identity (its directory's device and inode with the
  nonce in its `.incarnation`), `state.json`, the inbox's tail and its size, the press file's tail, the inbox's size
  again, `state.json` again and the identity again, and starts over while the identity, `seq` or the inbox's size
  moved, four times at most (`show` then exits 75). Read apart, the two tails can show a queue that never was; and a
  record made again at the path can hold the old one's `seq` and inbox size, so only its identity tells a read that
  spans the two. The door gives a record its nonce before it writes a press's line, and refuses the call, nothing
  appended, where it cannot: a record that holds a press's line always has a nonce. A record with no press file is
  read as before. In `show --json`, `sent` lists the keys of both maps sorted by key, a key both hold once with
  `laterVerdicts`' verdict, then the queued lines in the sequence's order; `open[n].queued` and `pending[n]` carry
  `press` where the line was a press's. A key's entry follows its verdict: only a key whose verdict is `applied`
  reads `accepted` or `delivered`, so a key `stale` in `laterVerdicts` reads `stale` even where an outcome under it is
  pending.
- **An option's HTML preview** (version 5). An option may carry `previewFormat`, which the tool takes as `"markdown"`
  (the default) or `"html"` and the record keeps only as `"html"`, so a record no HTML touched is what version 4
  writes. A reader tests the one value, `previewFormat == "html"`: such a preview is one HTML document, drawn whole in
  a frame of its own. Every other preview is Markdown, a block of HTML inside it included, and a tag in it is drawn as
  its text: nothing reads Markdown for HTML. The bounds are the input's, never the record's: a preview marked `html` is
  at most 20,000 characters and any other at most 8,000. `show` prints no preview: its human print ends a marked
  option's line `(HTML preview)`, after `(recommended)` where it has both, and `--json` carries the member as stored.
  What the model is told of a question it asked is unchanged: an envelope and a start context name labels, never a
  preview (`examples/html-preview/` is what its record composes with every `previewFormat` taken out).
- **A video on a question** (version 6). A question may hold `videos`, a member beside `references`, written only
  where it holds one, so a record no video touched is what version 5 writes. Each is `{place, path, abs, sha256,
  bytes, kind: "video", mediaType, size, mtimeMs}`: `place` is the reference's place in the entry's `references` as
  the agent wrote them, from 1, and `references` keeps the text and image references in their order, so a reader lays
  the two lists out by `place` as the agent ordered them; `mediaType` is `video/mp4`, `video/quicktime` or
  `video/webm`, read from the bytes; `bytes` is the length kept and `size` the file's when it was read, equal, both
  kept because "changed since asked" reads `size` and `mtimeMs`. Its bytes are the record's `videos/<sha256>`, whole,
  one file for a recording two questions name. A video is never an entry of `references`, and its bytes are never
  under `refs/`: a reader of an earlier build takes a reference of a third kind as a record it cannot read, and every
  entrance of an earlier MAWS resolves a body's hash against `references` and `refs/` alone, so it can serve no
  video's bytes; and a body under `refs/` is kept for the record's life while a video's is removed, which a directory
  of its own lets a writer do by place, never by a file's first bytes. A file under `videos/` is removed by the
  record's writers once no open question names it: an answer, a dismissal, a withdrawal, a revise without the
  recording and a fallback each end with it gone, and a record's removal takes the directory with the record. A
  question's `videos` is outside its digest, as `previewFormat` is. `show --json` carries `videos` as stored, with
  `changed` on each as on a reference; its human print names each among the question's files, `video: <path>`, in
  the entry's order, and prints none of it. A member of `videos` a reader cannot read is passed over, never a reason
  to refuse the record; a video with no `changed` is one an earlier build sent, and reads as not known. What the
  model is told of a question it asked is unchanged: an envelope and a start context name labels, never a reference
  or a video (`examples/video/` is what its record composes with every `videos` taken out). The tool's input does
  not move: a video is a reference like any other, and the clauses a refused one's entry gains are `grammar/result.md`'s.
- **A closed question, kept whole** (version 7). The step that closes a question writes `closed/<id>.json` before it
  replaces `state.json`: `{v: 1, id, how, at, reason?, question, answer?}`. `how`, `at` and `reason` are those of
  `state.json`'s `closed[id]`; `question` is the question as the record held it when it closed, every field of it; and
  an answered one has `answer`, `{key, picks, text, images, at, by}`: the labels picked, the whole text and the images
  (`[]`, `""` and `[]` where the line had none), who sent it, and `at`, when the person gave it: the outcome's `at`, or
  for a press the time it was pressed unless that is after it, as in an envelope. Every closing writes it (an answer
  or a dismissal from either file, a call's withdrawal, the fallback's), nothing writes it again, and it goes with the
  record's directory. `closed[id]` in `state.json` is the short form, as before version 7, and everything else there
  and everything a model is told is what version 6 gives. A reader takes a file only where `closed` names its id and
  the file's `at` is that entry's: a step that died before its replace leaves a file for a question still open
  (`withdrawn` holds one), and a sminos of before version 7 that then closes the question writes none over it. An id
  with no such file, or with one it cannot read, is shown from the short form, as every question closed before version
  7 is.
  The captured bodies under `refs/` and the images under `uploads/` are there for the record's life; a recording's
  bytes went when its question closed, so `question.videos` names it and no file holds it. A fixture's `before/` has
  no file for a question closed in it, as a record of before version 7 has none.
- **A dismissal is silent** (version 8). The step that applies a dismissal, from either file, closes the question as
  before (`closed[id]` with `how` `dismissed`, its `closed/<id>.json`, the line's verdict `applied`, the closing the
  project's log is owed) and leaves nothing in `pending`: no envelope and no start context names it, and nothing it
  does starts a turn, whoever asked. An agent learns of one where it acts on the question: a revise or a withdrawal is
  refused `<id> is not open (dismissed at …)` (`grammar/result.md`). So a dismissal's key reads `delivered` in `sent`
  from the step that applied it, by the rule of every applied key with nothing pending: it says nothing of the line is
  left to do, not that the agent was told, and its question's `closed` entry has no `deliveredAt`. Every shape stands,
  since a record may hold what a step of before version 8 left: a `pending` entry of kind `dismiss`, a `deliveredAt`
  on a dismissed question, a block that lists `dismissed`. Such a pending dismissal is delivered once, as before
  version 8, by the envelope or the start context that was to carry it (`examples/terminal/` and `examples/more/` are
  such records; `seam-cleared` and `seam-landed` hold one at the seam).
- **What a mix does** (version 8). A reader of version 7 reads a record of version 8 as it stands: a dismissed question
  is closed, and its key reads `delivered`. A step of version 7 that applies a dismissal pends it and tells the agent,
  on any record; a step of version 8 that comes to the record after delivers that one once and makes no other. An
  answer is in every mix what it was.
- **What a mix does** (version 7). A reader of version 6 ignores the directory: the models `show.<side>.json` holds are
  its own, so no case of version 7 has an `earlier` model. A step of version 6 that closes a question on a record of
  version 7 leaves no file, and that question is shown from its short form. A record of version 6 under a step of
  version 7 is what version 6 leaves, with `closed/<id>.json` beside it for each question the step closes.
- **What an earlier reader computes** (version 6). `earlier.<side>.json` of `video`, `video-revised`,
  `video-closed` and `mixed-video` is a version-5 reader's model of the side. Such a reader copies a stored question
  whole, so `videos` is in it as stored, with no `changed` on a video (it adds `changed` to references alone); what
  an earlier build lacks is the drawing, and it draws no recording.
- **What a mix does** (version 6), seen on `mixed-video`. MAWS's reader at the pin of version 5 reads a record of
  version 6, locally and as an earlier app on another Mac or an earlier phone page is sent it: `videos` is in its
  model as stored, it draws no recording (a Markdown image that names one is a path link), and each of the three
  questions is answered as any question; a question's digest is what it is without its videos, so an earlier phone's
  Send is not refused for a digest that does not meet. No entrance of an earlier MAWS serves a video's bytes: each
  resolves a hash against `references` and opens a file under `refs/`, and a video is in neither. The sminos before
  this version: its `show --json` prints the stored questions whole, `videos` among them, with no `changed` on a
  video, and its human print names no video; its step applies an answer to the question with the video as on any
  record, the question leaving the open list with nothing of its video in what is kept of it and the two other
  questions byte for byte, and the file under `videos/` stays, since that step removes none; its module refuses a
  reference to a video with Read's reason, as before. A put in the shape MAWS writes today, for the question with
  the video, through this door is appended and applied as before. A record of version 5 under a step of version 6 is
  what version 5 leaves, byte for byte, with no `videos/` made. A writer of version 6 that comes to the record such a
  rollback left removes the file no open question names, at its first step, start or fallback, whether or not it
  changes the record.
- **What an earlier reader computes** (version 5). `earlier.<side>.json` of `html-preview` and of `mixed` is a
  version-4 reader's model of the side. Such a reader copies a stored question whole, so `previewFormat` is in it as
  stored, and the model is the side's `show.<side>.json`; what an earlier build lacks is the drawing, and it draws an
  HTML preview as its text.
- **What a mix does** (version 5), seen on `mixed`. MAWS's reader at the pin of version 4 reads a record of version 5,
  locally and as an earlier app on another Mac or an earlier phone page is sent it: `previewFormat` is in its model as
  stored, it draws an HTML preview as its text, and both questions are answered as any question. A question's digest
  is what it is without the marker, so the bound an earlier phone computes is the machine's, and its Send is not
  refused for a digest that does not meet. The sminos before this version: its `show --json` prints the stored
  questions whole, `previewFormat` among them, and its human print names none; its step applies an answer to the
  question with neither as on any record, the marked question byte for byte as it was; its step applies a revise of
  the marked question from the four members of an option it knows, so the marker is gone and the revised question is
  answerable (the loss X1 accepts, and the revised question's alone), the other question byte for byte; its module
  denies, whole, a call whose option names `previewFormat`, as a parameter it does not know. A put in the shape MAWS
  writes today (its line's members, `--keeper`, `--keeper-gen`), for either question, through this door is appended
  and applied as before. A record of version 4 under a step of version 5 is what version 4 leaves, byte for byte.
- **What an earlier reader computes** (version 4). `earlier.<side>.json` is a version-3 reader's model of a side: from
  `state.json` and `inbox.jsonl` alone, `sent` from `verdicts` alone. A queued press's line is not listed and its
  question reads open; a dismissal's `stale` is not seen. Such a reader copies a pending outcome whole, so its model
  carries the outcome's `press`, which version 3's closed show schema does not state; both earlier readers copy it all
  the same.
- **What a mix does** (version 4). An earlier door refuses a press's line, exit 2, nothing appended, and answers
  `version` with its usage error. This door beside a session whose running process loaded an earlier step: the line
  waits in the press file and `put` prints `queued`; that step reads no press file, skips nothing and applies nothing
  of it, and a step of this version applies it once later. An earlier step resuming a stopped sheet where a press's
  line waits does the same. A rollback between steps of this version: the line is applied once, by the later one;
  closed meanwhile by a line of today's, it reads `closed`; a retract of today's naming its key before it,
  `retracted`; a key already `stale` in `laterVerdicts` stays so to every reader of this version, though the earlier
  step answers a retract of today's naming it `retracted` (a stated limit). A press's outcome this version accepted
  and an earlier step delivers has its age counted from the door's `at` (a stated limit). An earlier step falling back
  over a waiting press's line leaves it with no verdict, and its put sent again exits 5 (a stated limit). An earlier
  MAWS reads every record: a queued press's line is not listed, a pending press's outcome reads accepted, a
  dismissal's `stale` is not seen. A MAWS at H4 or later serving a remote client from before this version sends it no
  `sent` entry of the stale dismissal's shape, which that client's schema refuses. An adopting start of this version
  applies a press's line that waits in the record it adopts; an earlier adopter deletes its own record without reading
  a press file, which holds none; an adopter of this version whose own record holds anything of a press adopts
  nothing. A `/clear` removes the record with its press file. A line of today's does in every mix what it did before.
- **What a mix does** (version 3). sminos's module and step before the version that follows a move: the question
  stays on the record it was asked on, and the successor's sheet starts empty. An earlier module in the predecessor's
  process and this one in the successor's: the move is followed at once where the predecessor's process has exited
  (`/background`); where it is parked (←), both changes wait while it lives. An earlier sminos daemon running: both
  wait until it restarts. An earlier MAWS whose surface is alive: both wait. An earlier MAWS started after a change,
  or serving sheets with no registration alive: it reads the record as the storage session's sheet under that
  address, judges a remote caller on that session, reads an outcome held or not delivered as accepted and not
  delivered yet, and a refused put as one to send again. An earlier door (a command configured by hand): a put to the
  storage session is appended to the one record and the keeper finds it; one to the keeper is refused, no sheet;
  after a fallback its line stays queued; and it refuses every put that names `--keeper`. A session never moved does
  what it did in every mix.

## Pinning

MAWS copies this directory whole into its tree beside a provenance note naming the doperpowers merge commit, the
sminos version and `digest`, and recomputes the digest over its copy.
""")


def manifest():
    files = {p: sha(d) for p, d in sorted(FILES.items()) if p != "MANIFEST.json"}
    digest = sha("".join("%s  %s\n" % (h, p) for p, h in sorted(files.items())))
    FILES["MANIFEST.json"] = dump({"v": 1, "version": VERSION, "files": files, "digest": digest})
    return digest


def write(out):
    if os.path.isdir(out) and os.listdir(out):
        if os.path.realpath(out) != os.path.realpath(SET):
            sys.exit("sheet-contract: %s is not empty; --out takes a new or empty directory" % out)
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
    digest = manifest()
    line = "sheet-contract: %d cases, %d examples, digest %s" % (len(CASES), len(EXAMPLES), digest)
    if "--check" in argv:
        have = listing(SET) if os.path.isdir(SET) else {}
        wrong = sorted(p for p in set(have) | set(FILES) if have.get(p) != FILES.get(p))
        print(line)
        if wrong:
            for p in wrong[:20]:
                print("  differs: %s" % p, file=sys.stderr)
            print("sheet-contract: the committed set is not this generator's (%d files)" % len(wrong), file=sys.stderr)
            return 1
        return 0
    out = argv[argv.index("--out") + 1] if "--out" in argv else SET
    write(out)
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
