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
  written `1.0` as `1`), `"` and `\` escaped by a backslash, U+0008, U+0009, U+000A, U+000C and U+000D as `\b`,
  `\t`, `\n`, `\f` and `\r`, every other character below U+0020 as `\u00xx` in lowercase hex, every other character as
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
