# The words door's published set

What a second repository reads of `sminos words act`, the door through which the owner's reply to a session reaches
the machine that runs it, and of `press?`, the question sminos asks the machine's endpoint before it hands a reply
over (the hosted store's H6, gate G-words: `docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md`, §1 to
§5 and §7, in doperpowers). Every file here is written by `sminos/tests/words-contract.gen.py`, by hand from that
document, never by the door; `sminos/tests/test_words_act_contract.py` and `test_words_act.py` hold sminos to it. A
change after the set is published raises `set` in what `--set` prints and `version` in `MANIFEST.json`.

## Files

| path | what it is |
|---|---|
| `MANIFEST.json` | `{v, version, files: {path: sha256}, digest}`; `digest` is the SHA-256 of the lines `<sha256>  <path>\n` of every other file, sorted by path |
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
takes only the JSON integer `1`); a `text` holding a lone surrogate (a `\ud800` to `\udfff` escape with no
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
