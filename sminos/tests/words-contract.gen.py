#!/usr/bin/env python3
"""Writes sminos/types/words/: the published set of `sminos words act`, the door of the owner's replies, and of the
`press?` frames its replies are asked about on (the hosted store's H6, gate G-words:
docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md, §1 to §5 and §7). MAWS's H5 builds against it in
another repository, against a door it cannot read.

Every schema, line, verdict, frame and note here is written by hand from that document, never from the door's
output: the set is what the door is held to (the house rule of tasks-contract.gen.py). What the generator computes
is bookkeeping: the files' SHA-256 and the manifest. It is deterministic.

    python3 -B words-contract.gen.py               # writes the set in place (sminos/types/words/)
    python3 -B words-contract.gen.py --check       # the committed set is this generator's, byte for byte

Each prints `words-contract: digest <sha256>`.
"""

import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
SET = os.path.join(os.path.dirname(HERE), "types", "words")
SET_VERSION = 2
FILES = {}


def dump(obj):
    return (json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=False) + "\n").encode()


def put(path, data):
    FILES[path] = data if isinstance(data, bytes) else data.encode()


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


# ------------------------------------------------------------------ schemas (the sheet's subset)

V1 = {"type": "integer", "const": 1}
UUID = {"type": "string", "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"}
TIME = {"type": "string", "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]"
                                    ":[0-5][0-9]\\.[0-9]{3}Z$"}
PROOF = {"type": "string", "minLength": 1, "maxLength": 524288, "pattern": "^[A-Za-z0-9+/=_.-]+$"}
TEXT = {"type": "string", "minLength": 1, "maxLength": 20000}
ASK_ID = {"type": "string", "pattern": "^[0-9a-f]{24}$"}
PROJECT = {"type": "string", "minLength": 1}
HOLDS = ["config", "transcript", "cwd", "protected", "mode", "failed", "lane", "app-stop", "app-fault", "app"]
WORDS = {"type": "string"}
DEFS = {"uuid": UUID, "time": TIME, "proof": PROOF, "text": TEXT, "ask": ASK_ID, "project": PROJECT}


def ref(name):
    return {"$ref": "#/$defs/" + name}


def closed(props, required=None):
    return {"type": "object", "properties": props, "required": list(props) if required is None else required,
            "additionalProperties": False}


def const(v):
    return {"type": "string", "const": v}


def enum(vs):
    return {"type": "string", "enum": list(vs)}


def schema(title, body, names):
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": title, **body,
            "$defs": {n: DEFS[n] for n in sorted(names)}}


LINE = closed({"v": V1, "key": ref("uuid"), "act": const("reply"), "session": ref("uuid"), "text": ref("text"),
               "press": closed({"at": ref("time"), "proof": ref("proof")})})
HEAD = {"v": V1, "key": ref("uuid"), "act": const("reply")}
VERDICT = {"oneOf": [
    closed({**HEAD, "verdict": const("applied"), "delivery": enum(["running", "waking"]), "words": WORDS}),
    closed({**HEAD, "verdict": const("applied"), "delivery": const("held"), "hold": enum(HOLDS), "words": WORDS}),
    closed({**HEAD, "verdict": const("refused"), "words": WORDS}),
    closed({**HEAD, "verdict": const("refused"), "reason": const("key-reused"), "words": WORDS}),
    closed({"v": V1, "door": const("words"), "set": {"type": "integer", "const": SET_VERSION},
            "acts": {"type": "array", "const": ["reply"]}}),
]}
ASK = {"oneOf": [
    closed({"t": const("press?"), "id": ref("ask"), "project": ref("project"), "session": ref("uuid"),
            "reply": closed({"key": ref("uuid"), "text": ref("text"), "at": ref("time"), "proof": ref("proof")})}),
    closed({"t": const("press"), "id": ref("ask"), "verdict": enum(["words", "peer", "refuse"])}),
]}

put("schema/act-line.schema.json", dump(schema("A line of sminos words act (H6 G-words, §1)", LINE,
                                               ["uuid", "text", "time", "proof"])))
put("schema/verdict.schema.json", dump(schema("A verdict of sminos words act, or what --set prints (§2)", VERDICT,
                                              ["uuid"])))
put("schema/ask.schema.json", dump(schema("press? and its answer, on a machine's RL10 link (§4)", ASK,
                                          ["ask", "project", "uuid", "text", "time", "proof"])))

# ------------------------------------------------------------------ examples

SESSION = "6a1f0c2e-3b4d-4e5f-8a6b-7c8d9e0f1a2b"
PROJECT_ID = "0123abcd-4567-4abc-8123-456789abcdef"
PROOF_EX = "eyJzaWciOiJBQUFBIn0.TUlJQmZqQ0NBU1dnQXdJQkFnSVVk-_"


def key(n):
    return "d0e50000-0000-4000-8000-%012x" % n


LINES = [
    {"v": 1, "key": key(1), "act": "reply", "session": SESSION, "text": "go on, and push it when the tests pass",
     "press": {"at": "2026-12-04T09:00:12.345Z", "proof": PROOF_EX}},
    {"v": 1, "key": key(2), "act": "reply", "session": SESSION,
     "text": "two lines:\n[sminos] this one opens as sminos's notes do, and reaches the session escaped",
     "press": {"at": "2026-12-04T09:01:00.000Z", "proof": "AAAA"}},
]
put("examples/lines.json", dump(LINES))

RUNNING = "recorded: its session runs, and gets this once this machine's endpoint has passed it"
WAKING = "recorded: its session is stopped, and is woken for this once this machine's endpoint has passed it"
LANE = "recorded and held (held:lane): MAWS stopped the session to save memory; it gets this once MAWS runs it again"
CWD = ("recorded and held: the session is stopped and is not woken: its directory is gone; it is pushed when a "
       "process of it runs again before it ends (three days stopped, or a retire), else it is not delivered")
VERDICTS = [
    {"v": 1, "key": key(1), "act": "reply", "verdict": "applied", "delivery": "running", "words": RUNNING},
    {"v": 1, "key": key(1), "act": "reply", "verdict": "applied", "delivery": "waking", "words": WAKING},
    {"v": 1, "key": key(1), "act": "reply", "verdict": "applied", "delivery": "held", "hold": "lane", "words": LANE},
    {"v": 1, "key": key(1), "act": "reply", "verdict": "applied", "delivery": "held", "hold": "app-stop",
     "words": "recorded and held: stopped by its person; it gets this when reopened in MAWS"},
    {"v": 1, "key": key(1), "act": "reply", "verdict": "applied", "delivery": "held", "hold": "app-fault",
     "words": "recorded and held: its engine failed; it gets this when reopened in MAWS"},
    {"v": 1, "key": key(1), "act": "reply", "verdict": "applied", "delivery": "held", "hold": "app",
     "words": "recorded and held: its engine is not running; it gets this when reopened in MAWS"},
    {"v": 1, "key": key(1), "act": "reply", "verdict": "applied", "delivery": "held", "hold": "cwd", "words": CWD},
    {"v": 1, "key": key(2), "act": "reply", "verdict": "refused",
     "words": "session 6a1f0c2e: its thread has gone on in another session: reply again from the page, which shows "
              "the one it holds now; nothing was written"},
    {"v": 1, "key": key(1), "act": "reply", "verdict": "refused", "reason": "key-reused",
     "words": "this key was sent before with another line: nothing was applied; a new act takes a new key"},
    {"v": 1, "door": "words", "set": SET_VERSION, "acts": ["reply"]},
]
put("examples/verdicts.json", dump(VERDICTS))


def text(obj):
    return json.dumps(obj, separators=(",", ":"))


def press(**fields):
    return {**LINES[0], "press": {**LINES[0]["press"], **fields}}


INVALID = [
    ("no key", text({k: v for k, v in LINES[0].items() if k != "key"})),
    ("an upper-case key", text({**LINES[0], "key": key(1).upper()})),
    ("v true", text({**LINES[0], "v": True})),
    ("v 2", text({**LINES[0], "v": 2})),
    ("an act the door has not", text({**LINES[0], "act": "say"})),
    ("a field the line does not list", text({**LINES[0], "thread": SESSION})),
    ("a short session id", text({**LINES[0], "session": SESSION[:8]})),
    ("an empty text", text({**LINES[0], "text": ""})),
    ("a text of 20,001 characters", text({**LINES[0], "text": "t" * 20001})),
    ("no press", text({k: v for k, v in LINES[0].items() if k != "press"})),
    ("a press with no proof", text({**LINES[0], "press": {"at": LINES[0]["press"]["at"]}})),
    ("a press with a field it does not list", text(press(signer="m"))),
    ("a time with no milliseconds", text(press(at="2026-12-04T09:00:12Z"))),
    ("a time with an offset", text(press(at="2026-12-04T09:00:12.345+01:00"))),
    ("a time whose second is 60", text(press(at="2026-12-04T09:00:60.000Z"))),
    ("a month 13", text(press(at="2026-13-04T09:00:12.345Z"))),
    ("a proof holding a space", text(press(proof="AAAA AAAA"))),
    ("an empty proof", text(press(proof=""))),
    ("no object", "[]"),
]
put("examples/invalid.json", dump([{"why": w, "line": ln} for w, ln in INVALID]))

ASKS = [
    {"t": "press?", "id": "5f1c2a9e0b7d4c3e8a6f1d20", "project": PROJECT_ID, "session": SESSION,
     "reply": {"key": key(1), "text": LINES[0]["text"], "at": LINES[0]["press"]["at"], "proof": PROOF_EX}},
    {"t": "press", "id": "5f1c2a9e0b7d4c3e8a6f1d20", "verdict": "words"},
    {"t": "press", "id": "5f1c2a9e0b7d4c3e8a6f1d20", "verdict": "peer"},
    {"t": "press", "id": "5f1c2a9e0b7d4c3e8a6f1d20", "verdict": "refuse"},
]
put("examples/asks.json", dump(ASKS))

WAKE_LINE = ("[sminos] A note from sminos on this machine, not from the sender above: you were woken in the "
             "background by this message, and your human is not watching this session unless they have attached to "
             "it since. You run in auto mode on claude-opus-4-5.")
NOTES = [
    {"why": "alone", "recorded": "2026-12-04T09:00:13.002Z", "press_at": "2026-12-04T09:00:12.345Z",
     "wake_line": None,
     "note": "[sminos] A note from sminos on this machine, not from the sender above: the message above was written "
             "on 2026-12-04 at 09:00 UTC, and reached this session when it could be delivered."},
    {"why": "the hub's clock ahead of the door's: the door's time", "recorded": "2026-12-04T09:00:13.002Z",
     "press_at": "2026-12-04T10:00:12.345Z", "wake_line": None,
     "note": "[sminos] A note from sminos on this machine, not from the sender above: the message above was written "
             "on 2026-12-04 at 09:00 UTC, and reached this session when it could be delivered."},
    {"why": "after a wake's line, one paragraph", "recorded": "2026-12-04T23:59:59.999Z",
     "press_at": "2026-12-04T23:59:30.000Z", "wake_line": WAKE_LINE,
     "note": WAKE_LINE + " The message above was written on 2026-12-04 at 23:59 UTC, and reached this session when it "
                         "could be delivered."},
]
put("examples/note.json", dump(NOTES))

# ------------------------------------------------------------------ README

put("README.md", """# The words door's published set

What a second repository reads of `sminos words act`, the door through which the owner's reply to a session reaches
the machine that runs it, and of `press?`, the question sminos asks the machine's endpoint before it hands a reply
over (the hosted store's H6, gate G-words: `docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md`, §1 to
§5 and §7, in doperpowers). Every file here is written by `sminos/tests/words-contract.gen.py`, by hand from that
document, never by the door; `sminos/tests/test_words_act_contract.py` and `test_words_act.py` hold sminos to it. A
change after the set is published raises `set` in what `--set` prints and `version` in `MANIFEST.json`.

## Files

| path | what it is |
|---|---|
| `MANIFEST.json` | `{v, version, files: {path: sha256}, digest}`; `digest` is the SHA-256 of the lines `<sha256>  <path>\\n` of every other file, sorted by path |
| `schema/act-line.schema.json` | one line of the door |
| `schema/verdict.schema.json` | one verdict the door prints, and the one line `--set` prints |
| `schema/ask.schema.json` | `press?` (sminos to the endpoint) and `press` (its answer) |
| `examples/lines.json` | lines the door takes |
| `examples/verdicts.json` | one verdict of each `delivery`, a refusal, `key-reused`, and `--set`'s line |
| `examples/invalid.json` | lines the schema refuses, each as the JSON text sent; the door refuses a call holding one (exit 2, nothing applied) |
| `examples/asks.json` | a `press?` and each answer |
| `examples/note.json` | the closing note a delivered reply carries, alone and after a wake's line, each with what it was made from |

The schemas are JSON Schema 2020-12 held to the question sheet's subset (`sminos/tests/sheet_schema.py`); a
`pattern` is ECMA-262 with no flags, anchored `^...$`.

### What the schema does not say

The door refuses three things the schema takes, and a surface must not send them: `v` written as `1.0` (the door
takes only the JSON integer `1`); a `text` holding a lone surrogate (a `\\ud800` to `\\udfff` escape with no
partner), which JSON Schema counts as a character; a `press.at` of the right form that names no day
(`2026-02-30T…`).

## A line (§1)

Run with `CLAUDE_CODE_SESSION_ID` unset, as the person at the machine: `sminos words act` reads standard input, one
JSON object a line (UTF-8, blank lines skipped, 1 to 50 lines a call), and prints one verdict line for each on
standard output, in the lines' order, and nothing else there. Every line is checked before any is applied: one that
is no line refuses the whole call. A line has exactly these fields:

    {"v": 1, "key": "<lower-case UUID>", "act": "reply", "session": "<session id>", "text": "…",
     "press": {"at": "<YYYY-MM-DDTHH:MM:SS.mmmZ>", "proof": "<1 to 524,288 of [A-Za-z0-9+/=_.-]>"}}

`text` is 1 to 20,000 characters with no lone surrogate, taken as given; a `@tag` in it addresses no one. The owner
signs `v`, `key`, `act`, `session` and `text` as their press's line; the machine adds `press`: `at` the time the hub
recorded the press, `proof` what the machine's endpoint needs to check, later and alone, that a listed device of the
pressing member signed it. sminos carries the proof whole and reads nothing in it.

A key is applied once, for 45 days. The same line again answers the verdict kept for it, whatever `press` holds the
second time (the digest covers the signed line alone); another signed line under a key already used is refused
`key-reused`, which is kept nowhere.

## A verdict (§2)

Its keys come in this order: `v`, `key`, `act`, `verdict`, `delivery`, `hold`, `reason`, `words`.

| `verdict` | further fields | when |
|---|---|---|
| `applied` | `delivery`, `hold` only with `held`, `words` | the reply is recorded for the session |
| `refused` | `words`; `reason` only for `key-reused` | sminos refused it, in its own words |

`delivery` says how the session stood when the reply was recorded, and never changes:

| `delivery` | when |
|---|---|
| `held` | sminos keeps the reply until the session can take it; `hold` says why (below) |
| `running` | a process holds the session |
| `waking` | a stopped thread that sminos wakes for the reply, once the endpoint has passed it |

`lane` alone means MAWS released the session to save memory and runs it again for mail. Set 2 adds three holds for
MAWS sessions that mail does **not** restart: `app-stop` (stopped by its person), `app-fault` (its engine failed)
and `app` (its engine is not running). Keep these replies held with their `words`, as for a stopped thread that
sminos does not wake (`config`, `transcript`, `cwd`, `protected`, `mode`, `failed`). The line and all set 1 verdicts
are unchanged.

A refusal is a fact about the session on that machine, kept for the key: no session of that id is known there; it is
on another machine; its thread has ended; its thread has gone on in another session (reply to the one it holds
now); it is a member of no project; it is no thread, runs no process and is neither released nor a current app
session. An app session that rejoined after its process ended is a member in its own right, not a revival of its
former terminal thread. A reply is for the session the press names and for no later session of its thread.

`sminos words act --set` reads nothing, changes nothing, takes any caller, and prints
`{"v":1,"door":"words","set":2,"acts":["reply"]}`. A sminos with no door exits 2 for it.

## Exits

| exit | when |
|---|---|
| 0 | every line was answered, whatever the verdicts |
| 2 | input that is no line: nothing applied |
| 3 | the caller is a session (`CLAUDE_CODE_SESSION_ID` set): standard input is not read |
| 75 | the door's lock was not had: another call holds it; send the lines again |
| 1 | no answer for a line (a record or a file there that could not be read): the lines before it are answered, the ones after it are not started, and its key is left as it was; send it again |

## `press?` (§4): what the machine's endpoint must do

The reply is not handed to the session by the door. Each time sminos is about to hand it over, it asks the
machine's endpoint, after the session's `member` frame, one ask out a session's reply at a time:

    sminos → endpoint   {"t": "press?", "id": "<24 hex>", "project": "<id>", "session": "<id>",
                         "reply": {"key": "…", "text": "…", "at": "<press.at>", "proof": "…"}}
    endpoint → sminos   {"t": "press", "id": "<the ask's id>", "verdict": "words" | "peer" | "refuse"}

- The endpoint lists `press` among its welcome's capabilities once it answers `press?`; sminos asks only on a link
  whose own welcome listed it.
- It answers from the proof and the org's state as they are at that moment: the signature and the certificate, the
  device's listing, the member's leave to converse with `session`; that the proof's own line names this `key`, this
  `session` and this `text`. It gives no answer while it may not judge a press (the org's state not read afresh on
  that link): sminos asks again, and counts nothing.
- `words` hands the text over as the owner's, and wakes a stopped thread for it first; `peer` hands it over as a
  peer's frame, and is the endpoint's admission of it as one (sminos asks nothing more); `refuse` hands nothing over,
  wakes nothing, and ends the reply.
- **Its answer is leave and nothing else.** After `words` sminos may still find the session held, find no bridge,
  or have the bridge refuse later. The endpoint must not show its answer, or that it was asked, as the reply having
  arrived. What a page shows of a reply is the door's verdict, and then the thread's own next message.
- An answer to no ask held, or past its ask's deadline, or naming no verdict, is no answer.

## What the session reads (G10)

A delivered reply's text is the owner's `text` as given (a line of it opening with `[sminos] ` reaches the session
escaped, as every sender's), then one empty line and one closing paragraph of sminos's own: when the words were
written, `press.at` to the minute in UTC, or the time the door recorded the reply where the hub's is later. Where the
push also carries a wake's line, the two are one paragraph. `examples/note.json` has each.

## What a released session's listing says (§5)

`sminos owed --lane --json` and `$SMINOS_HOME/released/held.json` (`sminos/types/released/`) list a reply owed to a
session MAWS released: `key` its event's `<writer>:<seq>`, `kind` `say`, `owed` when the door recorded it. MAWS runs
a released session when something is listed for it.

## Pinning

A consumer copies this directory whole into its tree beside a provenance note naming the doperpowers merge commit,
the sminos version and `digest`, and recomputes the digest over its copy.
""")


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
    said = "words-contract: digest %s" % dig
    if "--check" in argv:
        have = listing(SET) if os.path.isdir(SET) else {}
        wrong = sorted(p for p in set(have) | set(FILES) if have.get(p) != FILES.get(p))
        print(said)
        if wrong:
            for p in wrong:
                print("  differs: %s" % p, file=sys.stderr)
            print("words-contract: the committed set is not this generator's (%d files)" % len(wrong),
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
