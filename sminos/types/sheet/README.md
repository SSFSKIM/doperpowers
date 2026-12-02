# The question sheet's published set

What a second repository reads of the question sheet, frozen at one revision of doperpowers (contracts X1, X2, X3,
X4 and X7 of MAWS's `docs/doperpowers/specs/2026-11-23-question-sheet-design.md`; the execution plan
`docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md` in this repository, I1 to I7). Every file here is
written by `sminos/tests/sheet-contract.gen.py`, by hand from the composite's §4.2 and the plan's tables, never by
an implementation; `sminos/tests/test_sheet_contract.py` holds sminos to it. A change after the set is published is a
ruling of the composite's writer, and raises `version` in `MANIFEST.json`.

## Files

| path | what it is |
|---|---|
| `MANIFEST.json` | `{v, version, files: {path: sha256}, digest}`; `digest` is the SHA-256 of the lines `<sha256>  <path>\n` of every other file, sorted by path |
| `schema/state.schema.json` | a record's `state.json` (I2): structure, not the tool input's bounds |
| `schema/inbox-line.schema.json` | one line of `inbox.jsonl` (I3) |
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
| `examples/door/<name>.json` | what `sminos sheet put` prints on standard output with exit 5 (`fell-back`) and exit 6 (`keeper-changed`) |
| `examples/door/<name>.case.json` | `{fixture, args, stdin, exit}`: the fixture whose `before` record the put ran on, its arguments and its line |
| `fixtures/<case>/` | one step of the record: `case.json` `{name, covers, session, now, event, verdicts, as?}`, `before/` and `after/` (each a `$SMINOS_HOME`: `sheet/<session>/...`, and for a moved conversation `sheet/.keepers/<session>` and another session's record beside it), `show.before.json`, `show.after.json` |

The schemas are JSON Schema 2020-12 held to `type`, `properties`, `required`, `additionalProperties`, `enum`,
`const`, `items`, `minItems`, `maxItems`, `minLength`, `maxLength`, `minimum`, `pattern`, `oneOf` and `$ref` into
the same file's `$defs` (lengths in code points); any validator takes them. A `pattern` is ECMA-262, as JSON Schema
says, with no flags: each is anchored `^...$` and `$` is the end of input, so a string with a newline after it does
not match. A Python reader matches the whole string (`re.fullmatch`, or `\Z` for `$`); a Python JSON Schema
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
- A reference's file exists nowhere (`/Users/me/...`), so a reader on any machine reads `changed: true`.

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
  does. Only an answered or a dismissed question has a `deliveredAt`: a withdrawal is delivered to nobody (U5).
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
  multi-select question passes the schema and is refused by the entry check, alone.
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
  since. No fixture or example holds it. A reader does not read it, and ignores any name in a record's directory
  that it does not know. `sheet/` may hold directories of the writer's own whose names begin with a dot (its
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
- **A surface that reads keepers** (version 3). Beside its registration `<name>.json` such a surface keeps
  `<name>.keepers`, the pid its registration names and a newline, written before the registration's first write and
  removed after its last. A move is followed only where every alive registration has one; elsewhere the record stays
  its storage session's, as before version 3.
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
