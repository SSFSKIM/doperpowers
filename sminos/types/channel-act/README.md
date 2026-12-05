# The channel door's published set

What a second repository reads of `sminos channel act`, the door through which the owner's channel acts reach a
machine (contract V4 of `docs/doperpowers/specs/2026-11-28-fleet-view-design.md`; FV3's execution document
`docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md`, §1, §2 and §7). Every file here is written by
`sminos/tests/channel-act-contract.gen.py`, by hand from those documents, never by the door;
`sminos/tests/test_channel_act_contract.py` and `test_channel_act.py` hold sminos to it. A change after the set is
published raises `set` in what `--set` prints and `version` in `MANIFEST.json`.

## Files

| path | what it is |
|---|---|
| `MANIFEST.json` | `{v, version, files: {path: sha256}, digest}`; `digest` is the SHA-256 of the lines `<sha256>  <path>\n` of every other file, sorted by path |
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
- A `name` holding a lone surrogate (a `\ud800` to `\udfff` escape with no partner). JSON Schema counts it as a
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
`{"v":1,"door":"channel-act","set":3,"acts":["add","remove","pin","unpin","retire","create"]}`. A sminos with no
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
