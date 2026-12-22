# The Task Board's published set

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
| `MANIFEST.json` | `{v, version, files: {path: sha256}, digest}`; `digest` is the SHA-256 of the lines `<sha256>  <path>\n` of every other file, sorted by path |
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
  is written without a fraction or exponent (`1`, never `1.0` or `1e0`). A text holds no lone surrogate (a `\ud800`
  to `\udfff` escape that pairs with nothing). A text that must say something is any string but `""`: whitespace is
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
  characters, no `/` or `\`, no control character, not `.` or `..`, distinct within its list; a Markdown image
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
