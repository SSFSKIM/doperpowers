# The Task Board's published set

What a second repository reads of the Task Board, frozen at one revision of doperpowers (contracts X1, X2, X3 and
X6 of `docs/doperpowers/specs/2026-11-27-task-board-design.md`; its child B1's execution document
`docs/doperpowers/plans/2026-11-27-task-board-b1.md`, §1 to §3 and §5, gate G1). Every file here is written by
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
| `examples/state.json` | a store holding an outcome for each value of `send` and a verdict for each `told` |
| `examples/lines.json`, `verdicts.json`, `list.json`, `show.json`, `waiting.json` | one of each shape |
| `examples/rejected.json` | lines the schema takes and the door refuses (exit 2, nothing applied), each as the JSON text sent, with the home it is sent to |
| `grammar/texts.md` | the notice, the ended line, the start line and what `remind` prints: their grammar and the pattern a reader matches |
| `grammar/texts.examples.json` | each form with the fields it was built from |
| `fixtures/<case>/` | one step: `case.json` `{name, covers, now, session, argv, stdin, exit, stdout, stderr}`, `before/` and `after/` (each a `$SMINOS_HOME`) |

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
- `before/` and `after/` are a `$SMINOS_HOME` each, with the thread records the step reads (`threads/<id>.json`),
  which no step changes. A replay runs with that home, a `HOME` of its own with no engine records (no process holds
  any session) and the fixture's clock, and compares `tasks/state.json` after reading and serializing it again.
- `after/` equals `before/` where the step changed nothing: nothing is replaced and `seq` stays.

## Readings fixed with the set

- **Serialization.** A JSON document of the set is Python's `json.dumps(obj, sort_keys=True, indent=1,
  ensure_ascii=False)` and a newline. A line and a verdict are printed compact, their keys in §3's order.
- **Always present.** Every field of §1 is on every task and outcome, null where it has no value: `due`,
  `project`, `alias`, `agent`, `closed`, `shown`, `send`, `endedLine`. `body` is `""` when none was given, `tags`
  `[]`. An agent's `name` is null when none was given. An outcome's `text` is the note, the reason or the
  comment, `""` for a done with no note.
- **A new task** has `agentSeq` and `seenSeq` both at its `born`: it is not Updated.
- **Every line's first verdict is kept by its key**, whatever it was: `applied` (`seen` and `shown` too), `stale`,
  `closed` and `unknown`, each with the line's digest, and keeping it is one change of the store (`seq` + 1) even
  where nothing else changed. The same line again answers that verdict and changes nothing, whatever the store
  became since: a line refused `closed` stays refused after a reopen, one refused `unknown` after its id is made.
  An entry's `task` is the id the line named, held or not. `refused` (`key-reused`) answers a key already kept and
  is not kept itself. A door line where there is no store makes it, to keep its verdict. A human who wants to act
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
  unknown id; then a task no longer open (`closed`); then a revision that is not current (`stale`).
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
  `send: null` and keeps it.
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
  is not tried again. `send` reports the sending and never a reading, and does not change which outcomes a start
  line names: those are its target's waiting outcomes, the first twenty by `seq`, with a count of the rest
  (`grammar/texts.md`).
- **The ended line.** An outcome whose `told` is `ended` keeps `send: null`, and the call that applied the act
  writes the ended line (`grammar/texts.md`; no addressee). Its project is looked up when the line is written: the
  ended thread's seat's own project, else the last project its session's membership put it in, else the task's
  `project` when this machine knows it; so a session opened again in another project before then takes the line
  there. `endedLine` is the time the store recorded the successful append, not the log event's own time; null when
  nothing could be appended. A due sending whose target has ended since resolves to `none`, `not-addressable`, and
  writes the ended line when none was written. Neither is retried.
- **The fixtures send nothing.** A replay holds no process and no project, so every fixture verdict that carries
  `told` says `next-start`, and every fixture's outcomes keep `send: null`. `examples/state.json` holds each value
  of `told` and each value of `send`, each pair one a step can reach (a send only under `now` or `wake`); it is not
  every pair a step can reach.
- **The readers.** `list --json` gives the tasks in the order of their ids' numbers, `waiting --json` the outcomes
  by `seq`; the text forms order as §3 says. Beside each `project` of a reader's task and of a target stands
  `project_name`: the name this machine knows that project by when the reader runs, null where `project` is null,
  the project is unknown here or it has no name of its own. It is the name as registered, not made safe for a
  terminal: a surface escapes it as it shows it. `list --closed` is the closed tasks whose `closed.at` is within 30
  days, `--all` those and the open ones.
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

## Pinning

A consumer copies this directory whole into its tree beside a provenance note naming the doperpowers merge commit,
the sminos version and `digest`, and recomputes the digest over its copy.
