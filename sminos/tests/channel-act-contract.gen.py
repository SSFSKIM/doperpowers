#!/usr/bin/env python3
"""Writes sminos/types/channel-act/: the published set of `sminos channel act`, the door of the owner's channel acts
(contract V4 of docs/doperpowers/specs/2026-11-28-fleet-view-design.md; FV3's execution document
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, §1, §2 and §7). FV2 builds against it in another
repository, against a door it cannot read.

Every schema, line and verdict here is written by hand from that document, never from the door's output: the set
is what the door is held to (the house rule of tasks-contract.gen.py). What the generator computes is bookkeeping:
the files' SHA-256 and the manifest. It is deterministic.

    python3 -B channel-act-contract.gen.py               # writes the set in place (sminos/types/channel-act/)
    python3 -B channel-act-contract.gen.py --check       # the committed set is this generator's, byte for byte

Each prints `channel-act-contract: digest <sha256>`.
"""

import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
SET = os.path.join(os.path.dirname(HERE), "types", "channel-act")
SET_VERSION = 3   # set 2: `add`, `remove` and `create` carry `session`; set 3: their requests skipped below set 3
FILES = {}


def dump(obj):
    return (json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=False) + "\n").encode()


def jline(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def put(path, data):
    FILES[path] = data if isinstance(data, bytes) else data.encode()


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


# ------------------------------------------------------------------ schemas (the sheet's subset)

ACTS = ["add", "remove", "pin", "unpin", "retire", "create"]
V1 = {"type": "integer", "const": 1}
UUID = {"type": "string", "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"}
CHANNEL = {"type": "string", "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-8[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"}
MACHINE = {"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$"}
NAME = {"type": "string", "minLength": 1, "maxLength": 64}
REQUEST = {"type": "string", "pattern": "^[0-9a-f]{32}$"}
WORDS = {"type": "string"}


def ref(name):
    return {"$ref": "#/$defs/" + name}


def closed(props, required):
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def const(v):
    return {"type": "string", "const": v}


def enum(vs):
    return {"type": "string", "enum": list(vs)}


LINE_FIELDS = {"add": ("channel", "thread", "session"), "remove": ("channel", "thread", "session"),
               "pin": ("channel", "machine"), "unpin": ("channel", "machine"), "retire": ("thread", "session"),
               "create": ("name", "thread", "session")}
FIELD_REFS = {"channel": ref("channel"), "thread": ref("uuid"), "session": ref("uuid"), "machine": ref("machine"),
              "name": ref("name")}


def act_line(act):
    fields = LINE_FIELDS[act]
    return closed({"v": V1, "key": ref("uuid"), "act": const(act), **{f: FIELD_REFS[f] for f in fields}},
                  ["v", "key", "act"] + list(fields))


HEAD = {"v": V1, "key": ref("uuid")}


def verdict(acts, word, fields, required):
    act = const(acts[0]) if len(acts) == 1 else enum(acts)
    return closed({**HEAD, "act": act, "verdict": const(word), **fields, "words": WORDS},
                  ["v", "key", "act", "verdict"] + required + ["words"])


VERDICT = {"oneOf": [
    verdict(["add", "remove", "create"], "applied", {"channel": ref("channel"), "request": ref("request")},
            ["channel", "request"]),
    verdict(["pin", "unpin"], "applied", {"channel": ref("channel")}, ["channel"]),
    verdict(["retire"], "applied", {}, []),
    verdict(["add", "remove", "create"], "pending", {"channel": ref("channel"), "request": ref("request")},
            ["channel", "request"]),
    verdict(ACTS, "refused", {}, []),
    verdict(ACTS, "refused", {"reason": const("key-reused")}, ["reason"]),
    closed({"v": V1, "door": const("channel-act"), "set": {"type": "integer", "const": SET_VERSION},
            "acts": {"type": "array", "const": ACTS}},
           ["v", "door", "set", "acts"]),
]}
DEFS = {"uuid": UUID, "channel": CHANNEL, "machine": MACHINE, "name": NAME, "request": REQUEST}


def schema(title, body, names):
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": title, **body,
            "$defs": {n: DEFS[n] for n in sorted(names)}}


put("schema/act-line.schema.json", dump(schema("A line of sminos channel act (FV3's §1)",
                                               {"oneOf": [act_line(a) for a in ACTS]},
                                               ["uuid", "channel", "machine", "name"])))
put("schema/verdict.schema.json", dump(schema("A verdict of sminos channel act, or what --set prints (FV3's §2)",
                                              VERDICT, ["uuid", "channel", "request"])))

# ------------------------------------------------------------------ examples

CH = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1c"
THREAD = "0b7e2a44-91c3-4d5e-8f60-1a2b3c4d5e6f"
SESSION = "6a1f0c2e-3b4d-4e5f-8a6b-7c8d9e0f1a2b"
REQ = "9f8e7d6c5b4a39281706f5e4d3c2b1a0"


def key(n):
    return "c4a70000-0000-4000-8000-%012x" % n


LINES = [
    {"v": 1, "key": key(1), "act": "add", "channel": CH, "thread": THREAD, "session": SESSION},
    {"v": 1, "key": key(2), "act": "remove", "channel": CH, "thread": THREAD, "session": SESSION},
    {"v": 1, "key": key(3), "act": "pin", "channel": CH, "machine": "mini"},
    {"v": 1, "key": key(4), "act": "unpin", "channel": CH, "machine": "mini"},
    {"v": 1, "key": key(5), "act": "retire", "thread": THREAD, "session": SESSION},
    {"v": 1, "key": key(6), "act": "create", "name": "launch", "thread": THREAD, "session": SESSION},
]
put("examples/lines.json", dump(LINES))

VERDICTS = [
    {"v": 1, "key": key(1), "act": "add", "verdict": "applied", "channel": CH, "request": REQ, "words": "in desk"},
    {"v": 1, "key": key(1), "act": "add", "verdict": "pending", "channel": CH, "request": REQ,
     "words": "asked; pending on mini: its machine carries it out when its daemon reads the request"},
    {"v": 1, "key": key(3), "act": "pin", "verdict": "applied", "channel": CH,
     "words": "mini is in the pool of desk, added by hand"},
    {"v": 1, "key": key(5), "act": "retire", "verdict": "applied", "words": "retired w#6a1f0c2e"},
    {"v": 1, "key": key(2), "act": "remove", "verdict": "refused",
     "words": "refused: its machine does not let you message it"},
    {"v": 1, "key": key(1), "act": "add", "verdict": "refused", "reason": "key-reused",
     "words": "this key was sent before with another line: nothing was applied; a new act takes a new key"},
    {"v": 1, "door": "channel-act", "set": SET_VERSION, "acts": ACTS},
]
put("examples/verdicts.json", dump(VERDICTS))


def text(obj):
    return json.dumps(obj, separators=(",", ":"))


INVALID = [
    ("no key", '{"v":1,"act":"add","channel":"%s","thread":"%s","session":"%s"}' % (CH, THREAD, SESSION)),
    ("an upper-case key", text({**LINES[0], "key": key(1).upper()})),
    ("v true", text({**LINES[0], "v": True})),
    ("v 2", text({**LINES[0], "v": 2})),
    ("an act the door has not", text({**LINES[0], "act": "lead"})),
    ("a field its act does not list", text({**LINES[0], "machine": "mini"})),
    ("a pin with a thread", text({**LINES[2], "thread": THREAD})),
    ("a project's id for a channel", text({**LINES[0], "channel": "0123abcd-4567-4abc-8123-456789abcdef"})),
    ("a short thread id", text({**LINES[0], "thread": THREAD[:8]})),
    ("a machine name with a slash", text({**LINES[2], "machine": "mini/human"})),
    ("an empty name", text({**LINES[5], "name": ""})),
    ("a name of 65 characters", text({**LINES[5], "name": "n" * 65})),
    ("a retire with no session", text({k: v for k, v in LINES[4].items() if k != "session"})),
    ("an add with no session (set 1's line)", text({k: v for k, v in LINES[0].items() if k != "session"})),
    ("a remove with no session (set 1's line)", text({k: v for k, v in LINES[1].items() if k != "session"})),
    ("a create with no session (set 1's line)", text({k: v for k, v in LINES[5].items() if k != "session"})),
    ("an add whose session is a short id", text({**LINES[0], "session": SESSION[:8]})),
    ("no object", "[]"),
]
put("examples/invalid.json", dump([{"why": w, "line": ln} for w, ln in INVALID]))

# What the schema's subset cannot say (the README's "What the schema does not say"): JSON Schema reads 1.0 as the
# integer 1, and counts a lone surrogate as a character.
REJECTED = [
    ("v written 1.0", text(LINES[2]).replace('"v":1,', '"v":1.0,')),
    ("a name holding a lone surrogate", text({**LINES[5], "name": "launch"}).replace('"launch"', '"la\\ud800unch"')),
]
put("examples/rejected.json", dump([{"why": w, "line": ln} for w, ln in REJECTED]))

# ------------------------------------------------------------------ README

README = """# The channel door's published set

What a second repository reads of `sminos channel act`, the door through which the owner's channel acts reach a
machine (contract V4 of `docs/doperpowers/specs/2026-11-28-fleet-view-design.md`; FV3's execution document
`docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md`, §1, §2 and §7). Every file here is written by
`sminos/tests/channel-act-contract.gen.py`, by hand from those documents, never by the door;
`sminos/tests/test_channel_act_contract.py` and `test_channel_act.py` hold sminos to it. A change after the set is
published raises `set` in what `--set` prints and `version` in `MANIFEST.json`.

## Files

| path | what it is |
|---|---|
| `MANIFEST.json` | `{v, version, files: {path: sha256}, digest}`; `digest` is the SHA-256 of the lines `<sha256>  <path>\\n` of every other file, sorted by path |
| `schema/act-line.schema.json` | one line of the door, one closed object an act |
| `schema/verdict.schema.json` | one verdict the door prints, and the one line `--set` prints |
| `examples/lines.json` | one line of each act |
| `examples/verdicts.json` | one verdict of each shape, and `--set`'s line |
| `examples/invalid.json` | lines the schema refuses, each as the JSON text sent; the door refuses a call holding one (exit 2, nothing applied) |
| `examples/rejected.json` | lines the schema takes and the door refuses (exit 2, nothing applied), in the same shape: what the schema does not say |

The schemas are JSON Schema 2020-12 held to the question sheet's subset (`sminos/tests/sheet_schema.py`); a
`pattern` is ECMA-262 with no flags, anchored `^...$`.

### What the schema does not say

The door refuses two things the schema takes, and a surface must not send them:

- `v` written as `1.0`. JSON Schema reads `1.0` as the integer 1; the door takes only the JSON integer `1`.
- A `name` holding a lone surrogate (a `\\ud800` to `\\udfff` escape with no partner). JSON Schema counts it as a
  character; the door takes only a name of whole characters.

`examples/rejected.json` holds one line of each.

## The door

Run with `CLAUDE_CODE_SESSION_ID` unset, as the person at the machine: `sminos channel act` reads standard input,
one JSON object a line (UTF-8, blank lines skipped, 1 to 50 lines a call), and prints one verdict line for each on
standard output, in the lines' order, and nothing else there. Every line is checked before any is applied: one that
is no line refuses the whole call.

A line has exactly the fields of its act:

| `act` | fields | what it asks |
|---|---|---|
| `add` | `v`, `key`, `act`, `channel`, `thread`, `session` | the thread placed in the channel, only while `session` is its current session |
| `remove` | `v`, `key`, `act`, `channel`, `thread`, `session` | the thread out of it, only while `session` is its current session; nothing is retired |
| `pin` | `v`, `key`, `act`, `channel`, `machine` | the machine added to the channel's pool by hand |
| `unpin` | `v`, `key`, `act`, `channel`, `machine` | no longer in the pool by hand |
| `retire` | `v`, `key`, `act`, `thread`, `session` | the thread ended, only while `session` is its current session and no process runs it |
| `create` | `v`, `key`, `act`, `name`, `thread`, `session` | a channel of that name, the thread its first member, only while `session` is its current session |

`v` is the integer 1. `key` is a lower-case UUID the surface makes for that one act. `channel` is a channel's id,
`thread` a thread's id as `sminos list --json` gives it in a row's `thread` (never an alias), `session` a session's
id, `machine` a machine's name as the org's directory lists it, `name` a string of 1 to 64 characters with no lone
surrogate, whose being a channel's name is the door's to refuse as a verdict. `v` is the JSON integer `1`, never
`1.0`.

`session` is the act's bound: the thread's session as the owner was shown it, a row's `session` in
`sminos list --json`. A seat refilled since, or a thread that went on in another session, has another, and the act
is `refused` with nothing written (for a `create`, nothing but a channel registered with no member, where the
session changed while it was made). The request an `add`, a `remove` or a `create` writes is bound to that
session, and no sminos carries it out for another: a request answered `pending` whose thread goes on in another
session before it is carried never places the session the thread went on in, whichever sminos carries it. A sminos
at set 3 or later refuses it; one before set 3 (an older daemon not restarted, a session's hooks running the copy
the session started with) does not read it as a request at all, and it waits `pending` until one at set 3 or later
does. Where the request reaches that check it settles refused, its `reason` `bound`, in
`sminos channel show <channel> --json`'s `requests`, where a page reads what became of a `pending` (its kept verdict
stays `pending`); a request from outside the thread's machine may first meet that machine's own rules, and stay
`pending` (its endpoint serves no channels) or settle refused `read-only`. Requests for one thread in one channel
take effect in their order: a carrier before set 3 that carried a later one past the request it skipped leaves that
request to be refused `superseded`, never carried after it.

A request has a lifetime, seven days from its own `ts` by default. Past it no sminos carries the request any more:
one a carrier at set 3 or later never read in that time (the thread's machine ran only older copies) is never
settled, and the key's kept `pending` stays as it was. `channel show --json`'s `requests` stops listing an expired
request whatever became of it, so its absence proves nothing about the act's outcome: an act applied and then
expired looks the same as one never carried. A caller holding a `pending` whose request is no longer listed, or
is past its lifetime, takes the act's outcome as unknown: it reads the thread's membership where it needs to know,
and presses again (under a new key) where it wants the effect. A line of the key delivered again after an
interrupted call answers `refused` with sminos's words for an expired request only where no statement answers the
request; one that does answers what it says.

A refusal for a session that moved, of any of the four acts, names only what the line carried, the thread's and the session's ids (`thread 0b7e2a44 went on in another session since
session 6a1f0c2e, which the add was asked for: nothing was written`), never the session the thread went on in.

Set 1 had `session` on `retire` alone; set 2 requires it on `add`, `remove` and `create` too, and a line of set 1
for those acts is no line (exit 2). Set 3 takes set 2's lines unchanged and writes their requests in the form a
sminos before set 3 skips; at set 2 an older carrier could carry one for the session the thread went on in. A
caller that needs the guarantee above requires set 3.

A key is applied once. The same line again answers the verdict kept for it; another line under a key already used
is refused `key-reused`, which is kept nowhere. A key is remembered for 45 days.

A verdict's keys come in this order: `v`, `key`, `act`, `verdict`, `channel`, `request`, `reason`, `words`.

| `verdict` | further fields | when |
|---|---|---|
| `applied` | `words`; `channel` for every act but `retire`; `request` where the act wrote a request | the act took effect |
| `pending` | `channel`, `request`, `words` | a request is written and nothing has answered it yet: its thread runs on another machine, or this machine has not carried it out yet. What becomes of it is in `sminos channel show <channel> --json`'s `requests`, under the same `id` |
| `refused` | `words`; `reason` only for `key-reused` | sminos refused the act |

`words` is what sminos says of the act, in its own words. A verdict's identity is every field but `words`: a line
delivered again after an interrupted call answers the same verdict, channel and request, with words for the state
found.

`sminos channel act --set` reads nothing, changes nothing, takes any caller, and prints
`@SET_LINE@`. A sminos with no
door exits 2 for it.

## Exits

| exit | when |
|---|---|
| 0 | every line was answered, whatever the verdicts |
| 2 | input that is no line: nothing applied |
| 3 | the caller is a session (`CLAUDE_CODE_SESSION_ID` set): standard input is not read |
| 75 | the door's lock was not had: another call holds it; send the lines again |
| 1 | no answer for a line: the lines before it are answered, the ones after it are not started, and its key is left as it was; send it again |

## Pinning

A consumer copies this directory whole into its tree beside a provenance note naming the doperpowers merge commit,
the sminos version and `digest`, and recomputes the digest over its copy.
"""
put("README.md", README.replace("@SET_LINE@", jline(VERDICTS[-1])))


def manifest():
    files = {p: sha(d) for p, d in sorted(FILES.items()) if p != "MANIFEST.json"}
    dig = sha("".join("%s  %s\n" % (h, p) for p, h in sorted(files.items())))
    FILES["MANIFEST.json"] = dump({"v": 1, "version": SET_VERSION, "files": files, "digest": dig})
    return dig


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
    said = "channel-act-contract: digest %s" % dig
    if "--check" in argv:
        have = listing(SET) if os.path.isdir(SET) else {}
        wrong = sorted(p for p in set(have) | set(FILES) if have.get(p) != FILES.get(p))
        print(said)
        if wrong:
            for p in wrong:
                print("  differs: %s" % p, file=sys.stderr)
            print("channel-act-contract: the committed set is not this generator's (%d files)" % len(wrong),
                  file=sys.stderr)
            return 1
        return 0
    if os.path.isdir(SET):
        shutil.rmtree(SET)
    for path, data in FILES.items():
        full = os.path.join(SET, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(data)
    print(said)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
