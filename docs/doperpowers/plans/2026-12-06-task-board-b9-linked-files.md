# Task Board, B9 — a linked file opens everywhere: execution (2026-12-06)

> **Composite:** `docs/doperpowers/specs/2026-11-27-task-board-design.md`, child **B9**. **Parent pin:** `744d13b4d` (the composite with R52 ruled, B9's section written, and this document's two review rounds folded into it). The child's section in the composite ("### B9: …") is its spec; D1 to D3, D8 and D9 are its design, with D4's one door (which this child does not touch), D3's rules for a file's copy, the frame's seal as it bears on a copy, and "a copy never refuses the write" binding; X1, X3, X5, X7 and X8 are the contracts it changes in place. This document carries the constraints, the decisions the composite left to this child, the asks to other holders, the interfaces and the milestones, and nothing of the design.
>
> **Written against:** this repository's `main` at `3c1175424` (sminos 1.90.0, the `task` plugin 0.7.0, the published set at version 9). MAWS `master` at `17a06d038`, where B7 is landed whole, B7c among it; MAWS's branch `task-board-b8` at `2af906d34` (B8's M2 and M3, not merged) and its local branch `hosted-store-h3` at `f8aca407c` (H3, built and not merged), each read for what this child's work in MAWS will meet. That work starts after both have merged, and its executor reads the card, the model and the tasks kind as they stand then.
>
> **Read before M1:** the composite whole; B7's execution document `docs/doperpowers/plans/2026-12-02-task-board-b7-files-html.md`, §29 with its "As built", Y1 to Y9 and Y19, which this child extends; B8's `docs/doperpowers/plans/2026-12-04-task-board-b8-defer.md`, §43 (a session's reopen) and L12; `sminos/skills/sminos/scripts/sminos_task_files.py`'s head; `sminos/types/tasks/README.md`; `sminos/tests/tasks-contract.gen.py`'s head; `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`. **Before M2**, in MAWS: B7's document as landed (§32, §33, §35, its Y10 as B7c changed it, Y18, Y19, Y23), B8's as landed (§41, §46), `src/renderer/src/task-board/TaskLink.tsx`'s head, `src/shared/files/named.ts`'s head and `clickPath`, the hosted store's H3 as merged (`src/shared/task-store/records.ts`, `src/endpoint/tasks/kind.ts`), and `src/shared/ipc/wire.ts`'s head.

After this child a link an agent writes to a file opens wherever the owner reads the task. An agent writes `[the report](docs/report.md)` in a task's body, or links a log in a comment, as it always has. The command that writes those words now also copies each linked file to the board, as the file is at that moment, and says what it copied. In a browser, on the local page today and on the hosted site once tasks sync there, pressing the link opens that copy: a Markdown report is drawn as Markdown in a dialog over the board, a log as text, a picture at full size, a recording playing, and anything else is saved as a download. In the MAWS app the link still opens the file itself, as it is now, and a small control beside it opens the copy as it was. A picture an agent writes into a body as a Markdown image is drawn in place, with no `--attach` beside it.

Nothing in use today breaks on the way. The first milestone is sminos's and ships alone: a MAWS that has not caught up, and a session still on the sminos it started with, read a task with linked copies as any task and draw its links as they do today. The new MAWS over an older sminos draws every link as before this child. No line of the door, no verdict and no notice changes.

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-06) This document written against the composite at `05ab157b2`, this repository's `main` at `3c1175424` and MAWS `master` at `17a06d038`, and self-reviewed.
- [x] (2026-12-06) The independent review of this document's milestones by `doperpowers:adversarial-reviewer`: sixteen findings, all taken, none dismissed; it found the `.linked` name safe from every installed sminos, `sminos task file` free to answer a linked copy, N18 true for a picture and a recording, a session's own reopen unchanged where no link stands, and the neutral dialog buildable. What moved: the reading passes over a fence in any container, a paragraph with a backslash and every nested link, and matches its two patterns in ASCII (N3, N4); the copying runs under a deadline it can keep, in a worker the command abandons (N11); each linked copy is published on its own, under its own name, and fails alone (N26); devcloud's seed and the real places of the protected directories are never copied from (N12); no copy is withheld for an attached file, only a line that would call a placed file missing (N13); the card compares a link's path exactly (N21); a `file:` link keeps its path on the page for the lookup alone (N25); a card reads a copy only on the connection its read came from (N17); a placed linked picture is a mark of its own (N24); the page's request and the hub's byte source are named in J9 and J11; the pin moves only forward and the older sminos is the set's version before this child's, whatever it is (N16); the table is held one way; the rigs' steps show what A17 asks.
- [x] (2026-12-06) The review's second round, on the fold: eight findings, all taken. What moved: a fence closes only as its own opening allows, and a `<script>`, `<pre>`, `<style>` or `<textarea>` block runs to its closing tag (N4); an absolute destination with a `.` or `..` part is not read, since the card's URL stage rewrites it (N2), and the table meets the window's rendered click before M1 is released, not its scan alone (N6); the copying ends by a time counted from the command's start (N11); a body's 20 count the kept copies with the new (N13, N14); every use of a path decides whether its missing file is said (N13), and a copy that could not be written is not a file that could not be read (§49); a store's write that fails for want of room is made again without the copies (N26); the hub's held read keeps each file's reader (J11); `SET_LINKS` is the links version, never the pin's number. Review stops here: the milestones' task reviews, and N6's check before M1 merges, take it on.
- [x] (2026-12-05) J9 to J11 answered ("What B9 asks"): J11 approved by the composite's writer as its holder (H3 landed on MAWS master); J9 and J10 yes as written, from the question sheet's holder, with two points for J9 recorded under "Answers" there.
- [x] (2026-12-06) M1 — sminos and `task`: the writer's reading, the copy at `assign`, `revise`, `comment` and a session's `reopen`, the linked copies beside the files, the readers, the command's lines, what agents are told; the set's next version. Built in `44c34f8c9`. The task review and the branch's high review then ran four rounds, with fix waves in `7b1a7d4c5`, `5a1fa5df6`/`a8b9a7ada` and `d6ee05fc5`, and a last one-line fix by the controller. They took the protected places past N12 (devcloud's host trees, Claude's credential file by name and identity, both homes, firmlinks), the file read bound to the file checked, macOS privacy asked before any lookup, a resolver a part at a time in place of `realpath`, the reading held to the card at the table, the reference definition and the indent, and the lines made best-effort. One finding was recorded and not fixed: `count` after more than the count's worth of failed publishes. The set is version 11, 119 cases. N6 held at MAWS's master: 94 of 94. sminos 1.94.0, `task` 0.8.0.
- [x] (2026-12-07) M2 — MAWS: the pin, the model, the service's read of a linked copy, the wire, the page's route, the hub's copy; the table held. Built on MAWS branch `task-board-b9` (wire minor 83; B10 took 82). The task review and the branch's high review ran one fix wave (`ce8850022`, `559cfc284`): the hub's reader chosen by an entry's origin, a zero-byte copy served through one shared paging loop, an unconfirmed absence answered 503. Both came back clean; the tech-debt row's wording was corrected at `2db926525`.
- [x] (2026-12-07) Landing B9a (M2): MAWS PR #1118, merged by the architect as master `d3b214aea` at wire minor 84. B10 landed first and took 83. Before landing, B9a took master again and its gates ran again on the merged head (Linux 47755080874, Mac 47755076157, cross-build 47755145381).
- [x] (2026-12-07) M3 — MAWS: a link opens its copy, the dialog, a placed picture, the copy beside the file in the app; the pictures, the owner's look, the real door; the acceptance.
  - [x] (2026-12-07) Built and reviewed on MAWS branch `task-board-b9b`: built at `fb49fc46b`; then master `d3b214aea` merged in as `a95ce5a8c`, with no wire change; head `8841dc3af`. The diff passes a copy's web links to the host and saves a copy's bytes through an object URL, so under Verification it took the **high** branch review beside the task review. Two fix waves followed (`fcb02beb9`/`90ca33dea`, then `8841dc3af`), and both reviews came back clean. The first wave drew every fence in a copy as code, held a copy's web links without a destination, let the bytes choose the dialog, gave K65 and K64's time to placed media, and made the rigs' reconnect steps prove a fresh read. The second keyed the files' read by id and kind, and kept a dialog's trigger mounted across a change of kind. Hosted gates are green at `8841dc3af` (Linux 47772005367, its unit shards rerun green in 47775110139 after an unrelated flake; Mac 47772058524). The cross-build was green at `a95ce5a8c` (47759807747).
  - [x] (2026-12-07) The owner's look at the 19 pictures: marked done, "all good", with no changes. K60 to K67 stand as pictured.
  - [x] (2026-12-07) The page's and the app's dry runs on the Mac runner: green at `13fd7b99d` (run 47783154774; the page's 3m44s, the app's 20m00s). Before that run, the branch took master `cb2619b7e`, which carries the architect's fix of a unit flake, with no wire change; the gates were run again at that head: Linux 47783139510, Mac 47783167308. This was the rigs' first real run, and both passed.
- [x] (2026-12-07) Landing B9b (M3): MAWS PR #1126 at `13fd7b99d`, merged by the architect as master `17da84a8d`. The architect landed it through `c56702ebc`, the branch merged with master `757879134`: C9's Track H also edited `e2e/lane-a.spec.ts`. Static and lane-a passed at that merge (run 47789446146). The cross-build was green at `a95ce5a8c` (47759807747), and no later commit moves the wire, which stays at 84.

## Words this document adds

The composite's Terms (file, linked copy, "has a copy" among them), B1's words, B2's, B3's, B6's, B7's and B8's keep their meaning here. Added:

- **The writer**: sminos, where it reads the links out of words it is about to store (§48). **The card**: MAWS's drawing of the same words.
- **A link's path**: what a link names once its destination is read: the angle brackets, a `file:` prefix naming this machine and a line suffix taken off, and nothing else changed (§48). It is what a record's `path` holds and what the card compares.
- **Plain**: said of a destination the writer reads: every character of it is on §48's list.
- **A record**: here, a linked copy's entry in `links`: `{path, id, kind, bytes, at}`.
- **The links version**: the version of the published set this child's M1 publishes: the number after the one `main` holds when M1 merges. It is 12 where H6's tasks gate and B10's M1 have merged first, as the composite orders them (X1); wherever this document writes "the links version" the constant `SET`, the schemas' text and MAWS's `SET_LINKS` read that number.
- **An older sminos**: here, one whose readers give a `set` under the links version, or none. **A daemon of before this child**: a `mawsd` built before B9a, which a newer app can be connected to (N17).
- **CI-opt**, **the architect**: as B6's document names them.

Interface sections are §48 to §52, on from B8's §38 to §47. Decisions are N1 to N26. The asks to other holders are J9 to J11, on from B7's J1 to J8. The look's settlements go on from B8's K59 as K60 to K67. `S/` is `sminos/skills/sminos/scripts/`, `T/` is `sminos/tests/`, and in MAWS `R/` is `src/renderer/src/`.

## Verification

- This document: its design is the composite's section, which the owner's answer (R52) and the composite's writer's decisions under "Since the approval" cover; its milestones get one independent read for buildability by `doperpowers:adversarial-reviewer`, folded (Progress). It is reviewed no further: the milestones' task reviews take it from here.
- Each milestone: the task review of doperpowers:subagent-driven-execution at its boundary. M1 (the set M2 pins) and M2 (the model and the service M3 reads) are reviewed before anything consumes them.
- The branches, through doperpowers:review-code: M1's pull request at **high**; landing B9a at **high**; landing B9b at **medium**. M1 reads files an agent named off the disk and puts them in a store that is copied to the hub: a mistake in the never-copied places publishes a credential, and a mistake in the reach for a copy writes or reads outside the store's directory. B9a puts a route on the page server, a door into every session on the machine, and widens what the hub is sent. B9b draws bytes an agent chose as text and as Markdown through gates that exist; a diff of it that adds any path by which a copy's bytes become HTML, an address a browser navigates to, or a frame raises it to **high**.
- No gate calls a model, and no paid run is planned. What is therefore not seen before the child closes: whether an agent, given the one definition, writes links differently (the words describe an interface and ship on review, N15).
- The look: the owner's eye, on pictures of the built board at M3. No review by an agent stands in for it.

## How it lands

Three pull requests.

| landing | where | holds | waits on | what a user has after it |
|---|---|---|---|---|
| M1 | this repository, a worktree's branch from `main` | M1 | nothing: neither B8's work in MAWS, nor H3, nor H6's tasks gate, nor B10's M1 | from any session: a body's and a comment's linked files copied to the board and said so; `sminos task show` printing each copy's path; a MAWS not yet caught up draws every link as it did |
| B9a | MAWS, branch `task-board-b9` from master | M2 | M1 merged and released (the pin is cut from its merge commit); B8 landed whole; H3 merged; J9 to J11 answered | nothing new on screen: the board reads a sminos of either side of the links version, the service and the page server answer a linked copy's bytes, and a task's linked copies reach the hub with its files |
| B9b | MAWS, the same branch | M3 | B9a; the owner's look at the pictures | a link opens its copy on the page; the copy beside the file in the app; the dialog; a picture drawn in place |

In this repository: the pull request raises the sminos plugin's version and the `task` plugin's (`scripts/bump-version.sh --plugin sminos <new>`, `--plugin task <new>`, each checked with `--since origin/main`), in the commit that changes each; `ci-gate` is green on its head, its body ends with the session line, and it merges when its review is clean. In MAWS each landing follows B6's steps ("How it lands" there): its gates green on its head, its branch review clean, one line to the architect, and the architect merges. Where master moved under the branch, the branch takes master and the gates run again. The collisions known: the set's version number, which H6's tasks gate and B10's M1 also take (N16); the generator and `S/sminos_tasks.py`'s readers, which B10's M1 also edits; in MAWS the wire's minor, `src/endpoint/by-effect.ts` (J10's row) and `TASK_PROJECTION` (J11).

## Constraints on every milestone

**Binding inheritance** (the composite).

- **The door is not touched** (D4, X2). No line, no verdict, no outcome and no notice changes with this child. The human's words are plain text and link nothing; a human's act copies nothing.
- **A copy never refuses the write** (D2). Whatever becomes of a link's file, the assign, the revise, the comment or the reopen is applied as it would be with no link in it, exits as it would, and prints on standard output what it would. Only an error the command has without any link (a title too long, a task not open, the store's lock not had) refuses it.
- **A linked copy follows a file's rules in the store** (D3; B7's Y1, Y6, Y7, Y19): written under a temporary name and published under the store's lock, in the step that names it; removed by the hourly duty against the written store, a day after nothing names it; every reach beneath directory descriptors, following no link inside the store.
- **No list an installed reader holds closed gains a value** (D3). A linked copy is never an entry of a `files` list: MAWS holds a file's kind to the seven, and one other kind there makes the board unreadable to every MAWS installed.
- **The seal, as it bears on a copy** (D8, D9). No byte an agent linked is served under a type a browser would run, none is navigated to, and none is drawn as HTML in a document that holds a power of its surface. A text copy reaches the board's own document only as text, or through the Markdown gates the board already draws an agent's words through.
- **The writer reads fewer links than the card, never more** (D2): where the writer names a path for a destination, the card's reading of that destination is the same path.
- **The store's rules** stand as B1's document states them: the lock is a leaf, only the command writes, a writer keeps every field it does not know, and the store's own `version` stays 1.
- **The published set** is written by its generator by hand from this document's shapes, never by the commands; MAWS pins it by digest from its merge commit and never edits the copy.

**This repository's rules** (M1): those B6's document lists under the same heading (Python 3.9 and the standard library only, `fullmatch`, nothing of the question sheet's touched, the repository public, version bumps by the script, gates through `ci-gate`), and the root `CLAUDE.md`'s "Changing agent-facing text" for §50.

**MAWS's rules** (M2, M3): those B6's document lists under the same heading, with B7's and B8's additions, word for word: nothing of MAWS is built or run on the owner's MacBook; the hosted gates and CI-opt's Electron groups; landing through the architect; the six directories of another holder, from which B9 imports as they stand and in which it edits only what a J row grants; the page server and the page as their holder's, with `apps/sheet-page/src/board/` and the board's own specs and rigs B2's and so B9's to change; both repositories public, pictures kept outside both; tokens only, copy in `copy.ts`, dates by `@shared/app/date-format`; the neutral parts import nothing of the board or the sheet. The composite's R43 gave the local page no work of its own after B7; this child adds one data route there, by the composite's writer's decision under R52 ("Since the approval"), and nothing else of the page's own.

**Facts of the code**, each read at the pins above.

In this repository:

- **An agent's verb copies before its step and publishes inside it.** `cmd_assign`, `cmd_revise` and `cmd_comment` (`S/sminos_tasks.py`) call `attach_copies(paths, most)`, which reads each `--attach` path and makes its copy with no lock held (`files.copy`), then run one `step(change)` in which `files.publish(copies, held=True)` puts them under their names, and `discard(copies)` after. A refusal anywhere leaves no copy behind. A session's `reopen` writes its comment's entry in its own step (`cmd_reopen`) and takes no file.
- **A body is read once, before the step** (`body_from`): from `--body-file F`, or standard input for `-`, strictly UTF-8, at most `BODY_MAX` (20,000) characters; a comment's text at most `TEXT_MAX` (10,000). A revise changes the body only where `--body-file` is given.
- **A stored file is `<sha256>.<ext>` of one of seven extensions** (`S/sminos_task_files.py`): `STORED` matches those names alone; `find`, `read_file` and `_open_held` try the seven and hold a copy only where its bytes are its extension's kind within its bound. `_held` sums every regular file of the directory, whatever its name, against `FILES_MAX_BYTES` (2 GiB).
- **The sweep unlinks only a name `STORED` matches, or a temporary one** (`sweep`), a day old and named by no id; and `named_files(state)` collects the `id` of every entry of every list under a key `files`, anywhere beneath the store's `tasks`. So a name of another form in `tasks/files/` is never removed by a sminos installed today, and counts toward the bound for every version.
- **`task` runs sminos in the caller's directory with its standard error inherited** (`task/cli/human.py`, `run`: `subprocess.run([cli, "task"] + args, timeout=…)`, nothing captured), under `sminos_client.TIMEOUT`, 30 s, for every verb but `done` and `reopen` (`UNBOUNDED`). A command the front cuts off before its step has applied nothing.
- **A reader hands on what the store holds and adds what it always gives** (`reader_task`, `reader_comment`: `{**c, "files": files_of(c)}`); `show_text` prints a task's files after its body and a comment's under its line (`file_words`).
- **The help is 30 lines, and a test holds it there** (`task/cli/human_help.txt`; `task/tests/test_human.py`). The words in the harness are at `tests/output-styles/task-board/words-v9/` (`DEFAULT_WORDS` in `tests/output-styles/task_board.py`); B10's M1 changes none of them.
- **devcloud's guard names the account's credential files** (`devcloud/hooks/mods/secrets-sources.tsx`: `STORE_DIR` `.config/claude-secrets`, `CREDENTIAL_FILES`, `GCLOUD_DIR`), in TypeScript, for a mod. sminos imports nothing of it.
- **A fixture's step can run in a directory of the fixture and compare the store's files** (B7's §29: `case.json`'s `cwd` and `stdinFile`; the replay compares `tasks/files/` by name and byte). The replay compares standard output and standard error (`case.json`'s `stderr`, which the generator's `case` writes, empty by default). One test of the contract holds every stored file of a fixture to its id's bytes and to one of the seven extensions (`test_a_fixtures_file_is_its_ids_bytes_and_its_kinds`), and another holds both sides of every fixture to the store's schema (`test_every_fixtures_store_and_verdicts_validate`).
- **`publish` is one batch, and it raises** (`S/sminos_task_files.py`): it finds a standing copy by its kind's extension (`_open_held`) and lets a rename's, an unlink's or a `utime`'s error escape to the step. The 2 GiB bound is asked in `copy`, never at the publish.
- **devcloud keeps a service account's key outside every directory a cloud's own tools use**: `devcloud/driver/context.py`, `Paths.from_env`, puts its seed at `.config/devcloud/seed.json` under the home, or where `DEVCLOUD_SEED_FILE` says, and its Google provider activates it in a configuration of its own.

In MAWS:

- **The card reads a path link from the transcript's URL stage** (`R/transcript/view/markdown/sanitize.ts`, `remarkTranscriptSources`): an inline link whose destination has no scheme (`SCHEME = /^([a-zA-Z][a-zA-Z0-9+.-]*):/`) becomes `maws-path:<url>`; an inline `file:` link with an empty host or `localhost` becomes `maws-path:<its rest>` (`fileUrlRest`, `@shared/files/file-url`); an image that is not inline data becomes a chip `maws-image:<its source>`, a `file:` source read the same way. A reference link, an autolink and a link in code are none. So `x.ts:42` has a scheme by that pattern and is no path link, and `src/x.ts:42` is one.
- **The click reads the line off the path** (`R/transcript/view/markdown/Link.tsx`, `pathOf`): `decodeURI`, then `LINE = /(?:#L(\d+)(?:C\d+)?(?:-L?\d+(?:C\d+)?)?|:(\d+)(?::\d+)?(?:-\d+(?::\d+)?)?)$/`.
- **One reading says what path a destination's click asks for** (`@shared/files/named.ts`): `clickPath(destination)`, null for a destination it does not recognise, and `linkPaths(text)`, the paths of a text's links by a bounded scan that reads fewer links than the window where it cannot tell. `R/tools/code/named-links.test.tsx` holds the window's rendering to them, from an inline list of cases. The board's body is parsed with CommonMark's HTML constructs on (`html: 'constructs'`), which that scan does not model: a link inside an HTML block is drawn by no card.
- **`TaskLink` decides a link's opening in this order** (`R/task-board/TaskLink.tsx`): a path naming an attached file (`fileOfLink`: the path whole, percent-decoded, or after `./`) opens it through `AttachedFileLink`; else, where the host opens paths, the transcript's own path link; else refused, its title `W.opensInApp` ("Opens in the MAWS app") or `W.sessionNotHere`. The app's `openPath` returns nothing: the card is never told that an open failed.
- **`AttachedFileLink` and `AttachedFile` draw an image and a video and nothing else**, reading bytes through `AttachedFileHost.file(id, kind, signal)`; the dialog a picture opens in (`FullSizeDialog`) heads itself with the file's name and size alone.
- **A `file:` link is a path link in the window alone.** `R/App.tsx` calls `turnFileLinks(true)`; the local page never does, so there an inline `file:` link is not rewritten, and the URL gate then takes its destination away: `TaskLink` is handed nothing to read a path from.
- **A card is handed what its read allows, by the read's generation** (`@shared/task-board/reads.ts`, `cardOf`, `chosenOf`): `files` is true only where the read that won is of the connection's present generation. The app's page forwards a host's members one by one (`R/task-board-app/TaskBoardPage.tsx`, `withRead`), so a member it does not name is dropped.
- **The page's board host holds no credential**: it is given a slice of `BoardApi` (`apps/sheet-page/src/api.ts`, the page's holder's), which owns the pairing's proof and every authenticated request.
- **A placed file is drawn by its name**: `R/task-board/body-ink.ts`'s `drawMarks` writes a mark's file's name on its place (`dataAttachedName`), `TaskMarkdown.tsx`'s `TaskImage` finds the file by that name among the task's attached files, and `TaskCard.tsx`'s `Body` counts `file` marks to decide whether the row after the body is needed.
- **The app's rig sees a web link's opening and no file's**: its seam logs `openExternal`, and a path link's press (`openTaskPath`) opens the app's own viewer.
- **Every layer that carries a file's bytes holds them to the seven kinds**: the service (`src/services/task-board/files.ts`: bytes of no kind are `gone`), the wire (`BoardFileReadSchema`, `kind: z.enum(ATTACHED_KINDS)`), the app's reader, the page's route (`GET /api/tasks/files/<id>`, its `Content-Type` the kind) and the page's `api.file`. `BoardFileSchema`'s `kind` is the same closed list, and the service parses a whole board at once (`BoardSnapshotSchema.safeParse`).
- **MAWS parses what it reads openly**: a member the model does not name, `links` among them, is dropped, by a daemon of before this child too.
- **The board's components import no viewer of the app's** (the ESLint block for `R/task-board/**` refuses `tools/`, `stores/`, `ipc/` and the sheet's files but its index); the transcript's `Markdown` component, which takes a string, is one they import already.
- **The hosted store's tasks kind sends a task's record whole and its files by a walk of its own** (`src/shared/task-store/records.ts` on H3's branch): the record's body is the reader's task as printed, so a member the model does not know rides to the hub; `namedFiles(task, comments, outcomes)` gives the files to upload from the `files` lists alone, each as `{sha256, size, type}`, at most `STORE_RECORD_MAX_FILES` (64), one that fails `isStoreBytes` failing the whole read; `kind.open(sha256)` reads bytes through a `TaskSource` (`src/shared/task-store/source.ts`), which exposes `file` alone and which `src/mawsd/task-store-seam.ts` forwards to the board's service behind its guard of the sminos home; the reader's `set` is on the whole read (`readStoreTask`'s `whole.set`), not on a task; `TASK_PROJECTION` is raised with every change of what a record carries. The hub answers a file whose type is none of the seven as `application/octet-stream`, an attachment, under a sandbox policy (`apps/desk-hub/src/store-routes.ts`).

## What B9 asks, and of whom

Each row is an edit in a tree B9 does not hold. None is built before its holder says yes; a no, or a yes in another form, comes back to the composite's writer as a `BLOCKED` naming the row, and is never narrowed in silence.

| | holder | where | what is asked | why | before |
|---|---|---|---|---|---|
| J9 | the question sheet's (the page server) | `src/mawsd/sheet-page/checks.ts`, `handler.ts`; `board-routes.ts` (B2's own); `apps/sheet-page/src/api.ts` | one request of the page's own, `linked(id)`, made as its file request is, with the pairing's proof; and one data route of the board's, `GET /api/tasks/links/<id>` (the credential; another's Origin refused; the board on): a linked copy's bytes, always as `application/octet-stream` with `Content-Disposition: attachment`, under the standing headers. B7's J1 (a), "nothing else is served" than the seven kinds, stands for the files' route, which is not changed | the page reads a linked copy as data under its credential and judges its kind from the bytes itself; no copy comes back under a type a browser would run | M2 |
| J10 | the question sheet's (the endpoint table) | `src/endpoint/by-effect.ts`; `test/endpoint/by-effect.test.ts` | one `NO_RULE` row, `taskBoard.linked`, in B3's block, and the test's list | a wire command graded by effect needs its row; a remote caller stays refused | M2 |
| J11 | the hosted store's H3 (whoever holds `src/shared/task-store/` and `src/endpoint/tasks/` once H3 has merged; the composite's writer names them) | `src/shared/task-store/records.ts`, `source.ts`, `src/endpoint/tasks/kind.ts`, `src/mawsd/task-store-seam.ts` and their tests | `TaskSource` gains `linked`, forwarded by the seam behind the guard `file` has; the held read keeps, for each file it admits, which of the two reads it; `namedFiles` also gives a task's linked copies, the task's and then each comment's, after every file, each as `{sha256: id, size: bytes, type: kind}`; an entry of `links` that does not read is passed over and fails no read; `kind.open` reads a linked copy that is no picture and no recording through the source's `linked`, chosen once a held file and not at each page; `TASK_PROJECTION` is raised | a linked copy opens on the hosted page only if its bytes are on the hub (R52, R38) | M2 |

**Answers** (2026-12-05). J9 and J10: yes as written, from the question sheet's holder. J11: yes, from the composite's writer as its holder. The sheet's holder added two points on J9, which M2 builds unless the code shows a reason not to:
- (a) The linked route resolves an id the way B7's files route resolves an attached file's. Where that route serves only a file a listed task still names, this one does the same, so a copy kept for its day after nothing names it is not served by id during that day.
- (b) The page reads a copy whole into memory, so the route's read is capped at `LINKED_MAX`, or a video's bound for a recording, refusing one byte over, as B7's route does.

J10's row is `taskBoard.linked`, `NO_RULE`, in B3's block and the test's list; a remote caller stays refused.

**Where an answer is no.** J9: the local page opens no copy of text or of another kind, an image's and a video's still opening through the files' route (N18); that is less than the owner asked (R52) and is the composite's writer's to take to them. J10: no linked copy in the app but an image's and a video's. J11: a linked copy stays on its machine, and the hosted page draws its link as one with no copy; the composite's writer decides with the hosted store's holder.

## Decisions settled at authoring

Each is a choice the composite left to this child. Shapes, constants and exact strings are in §48 to §52.

**The writer's reading** (M1).

- **N1 · The writer reads an inline link and an inline image, and nothing else.** A reference link, an autolink (`<file:///x>`) and a bare path in a sentence are no path link on the card either (the facts above). The reading is one pure function of a text, `links_in` (§48), in a module of its own, `S/sminos_task_links.py`.
- **N2 · A destination is read only where it is plain.** Every character of it is a letter, a mark or a digit of any script, or one of `/ . _ - ~ + @ , = :`, or a space inside angle brackets, with one `#` allowed where it opens a line suffix. So no escape, no `%`, no `&`, no `?`, no bracket and no quote ever reaches the reading, and the three things the card does to a destination before it compares (Markdown's unescaping, the URL's percent-encoding and its decoding back) are each the identity on it. A destination that begins `//` is not read: the card's URL stage takes its first part for a host. Nor is one that begins `/` and holds a part that is `.` or `..`: that stage rewrites such a path (`/work/alias/../report.md` reaches the card as `/work/report.md`), and the record would be found by no link, or by another's. A relative path and one under `~/` reach the card as written, whatever parts they hold. The other way, mirroring `clickPath` line for line in Python, needs a URL parser the standard library does not have, to gain the links an agent writes with a `%20` or a parenthesis; such a link opens in the app as today.
- **N3 · The scheme and the line suffix are the window's own two patterns, copied character for character and matched in ASCII** (§48). JavaScript's `\d` is the ten ASCII digits and Python's is every script's, so each pattern is compiled with `re.ASCII`: `src/x:٣` names no line in the window, and none here. A destination with a scheme by `SCHEME` is no path, `x.ts:42` among them, as on the card; `file://` and `file://localhost`, in any letter case, followed by `/`, are read as their rest, as `fileUrlRest` reads them, and every other `file:` form is no path.
- **N4 · What the writer cannot tell holds no link** (§48). A fenced block, wherever it stands: a fence is looked for after a line's leading run of spaces, tabs, quote marks and list markers, since a fence inside a list item or a quote is code on the card; once a fence is open, a closing fence is looked for after spaces, tabs and quote marks alone, so that a line of the code that only looks like one (`- ~~~`) leaves the fence open. A block of HTML, to the next blank line, or for a `<script>`, `<pre>`, `<style>` or `<textarea>`, a comment, a declaration or a processing instruction, to the line that closes it, since a blank line does not end those. An indented line that follows a blank line, another such line, or nothing. A paragraph that holds a backslash anywhere: an escape can unmake a bracket, a backtick or a link, and a body rarely needs one. A code span; and where a run of backticks finds no closing run, everything after it in its paragraph. A link whose text holds another link or image, and every link inside it: an image's alternative text can hold link syntax that the card draws as text. A text that holds a carriage return not followed by a line feed holds none at all, as MAWS's own scan refuses one. Each is the side that reads fewer links: a link read here and drawn as code by the card would copy a file that the agent only quoted. A nested list item written directly under its parent, the common form, is read.
- **N5 · A link's path is its destination with three things taken off and nothing else changed**: the angle brackets, the `file:` prefix, and the line suffix, once. No `.` or `..` is collapsed and no `~` expanded in what is recorded, and the card compares a link's path with a record's exactly (N21), so no two languages need agree on a normal form.
- **N6 · The table is the bridge, held one way** (X1). `sminos/types/tasks/examples/links.json` holds cases, each a text and the links the writer reads in it, in order. `T/` holds `links_in` to every case. MAWS holds one direction to every case: where the writer gives a path, MAWS's own scan gives it too (M2: the path, lexically normal, is among `linkPaths(text)`), and the board's drawing of the text finds the record by it, a placed picture among the ways (M3). Where the writer gives none, nothing is asked of the card but that it offers no copy: the card may draw a link the writer passed over. **The table meets MAWS's scan before M1 is released**: before the pull request merges, the executor runs every case, at MAWS's master, in a throwaway test on a hosted gate of a MAWS branch that is never merged, and puts its output in the pull request. The test asks two things of each case: that every path the writer gave is among `linkPaths(text)`; and, rendering the text as `R/tools/code/named-links.test.tsx` does and pressing each chip, that the path each press asks for, as pressed and before anything normalizes it, equals the writer's `path` for that link character for character. A case that fails either is a fault of the reading, fixed before the set is published. M2's test is the same check, kept.

**The copy** (M1).

- **N7 · Where a path resolves.** A path that begins `/` is itself. `~` alone and `~/…` go under the account's home (`os.path.expanduser("~")`); `~name/…` is not expanded. Any other path is joined to the directory the command runs in (`os.getcwd()`, read once). The card resolves a relative path against the writing session's working folder (the composite's D8); where an agent has changed directory before it writes, the two can name different files, and the copy is of the one the command's directory names. That is the owner's rule for the copy (R52's brief: the caller's working directory), and the card says when a copy was made, never where it came from.
- **N8 · What is copied, and its bound.** A regular file, read after it is opened: opened for reading without blocking, following links (a path through `/tmp` or a linked worktree is ordinary), then `fstat`: a directory is a folder, anything else that is no regular file is refused. Its kind is read from its bytes: one of the seven by `kind_of`, held to `bound_of`; else `text/plain` where the whole decodes as UTF-8 and holds no NUL byte; else `application/octet-stream`; the last two held to `LINKED_MAX`, 16 MiB. It is read no further than its bound and one byte.
- **N9 · A linked copy is `tasks/files/<sha256>.linked`.** One name form for every kind, in the files' directory, so the directory's one bound, its descriptors and its lock serve it as they are. The other way, an image's linked copy stored as `<sha256>.png` beside the attached ones, is removed within a day by the hourly duty of any sminos installed today, which keeps only what a `files` list names (the facts above). Equal bytes linked twice are one copy. Its kind is read from its bytes at each read (§48, `linked_kind`), so no extension need say it.
- **N10 · The copies are made before the step and published inside it**, by one function beside `attach_copies` (§48, `linked_copies`). It runs after every check of the command's own arguments, so a command that is refused for its own reasons copies nothing. A link's failure is collected with its reason as a code (§49's table), never raised.
- **N11 · The copying has a deadline it can keep.** A check of the clock between two links cannot stop an `open` or a read that a dead mount holds, and `O_NONBLOCK` bounds only a FIFO. So the links are copied in a worker thread, made a daemon so that the process never waits for it, and the command waits for it until `LINK_BY` (15) seconds after the command itself began, however long its own work took before: where attaching has already used that, no link is copied. What the worker has finished by then is taken; then the command marks the work abandoned, under the one mutex the worker also takes before it hands a copy over, so a copy finished late is discarded by the worker and never published. Every link not finished is said to be out of time. The front cuts a verb off at 30 s, and a command cut off before its step has assigned nothing: counted from the command's start, the fifteen seconds leave the store's lock its ten and the step its own.
- **N12 · The never-copied places are one list, and a path is judged against each place's name and its real place** (§48). Places beneath the account's home, devcloud's seed among them; everything beneath the sminos home but `tasks/files/`, which holds the machine's keys and the org's state; and names, anywhere. Both the path as resolved and its real path (`os.path.realpath`) are tested, against each place as named and against that place's own real path, so neither a link into a key directory through a symbolic link nor a key directory that is itself a link elsewhere is missed. Every comparison is of case-folded text: the Macs' file system opens `.SSH` for `.ssh`. It is judged before the file is opened. It guards a mistake (the composite's D9).
- **N13 · The counts, and a link that names an attached file.** A body carries at most `TASK_FILES_MAX` (20) linked copies and a comment `ACT_FILES_MAX` (8), in the order their links stand; a link past the count is not copied and is said. The same path written twice is one copy, and every use of it is kept for what follows. The count is of the records the step writes: on a revise, the copies kept from before (N14) and the new ones together, in the order their links stand, the first 20; a copy made past it is discarded. No copy is withheld because a link names an attached file: the card opens the attached file first (the facts above), and a copy beside it is harmless. What is withheld is a line: `![the console](console.png)` beside `--attach shots/console.png` names no file of the command's directory, and saying that it could not be read would call a placed file missing. So in the step, with the task's files as the step leaves them (this command's `--attach` and `--detach` applied), a path that could not be read says nothing where the card would open an attached file for every use of it: in a body, an image whose destination's last part is a file's name (B7's Y8), or a link whose destination as written, before any line suffix is taken off, is a file's name whole or after `./`; in a comment, the second rule for a link and an image alike, against the comment's own files. A session's reopen has no files.
- **N14 · What a revise keeps.** A revise that gives a body replaces the task's `links` with the records of this write. One exception, decided in the step: for a link of the new body whose file could not be opened or read now (the reason `unreadable`, or out of time), where the task holds a record of the same `path`, that record is kept as it is, its `at` the earlier time. Nothing is kept for a link refused for any other reason (a place never copied from, a folder, past its bound): those are judgments of today's file. A revise that gives no body leaves `links` untouched.
- **N15 · What agents are told is §50, word for word, and ships on review.** One definition in the skill and one line in the help, which stays 30 lines by its `--attach` entry's three lines becoming two with nothing of them dropped. It adds no direction and no line for a failure, there being none observed (R14); the root `CLAUDE.md`'s rule asks a run only for removing or weakening a rule with an incident or an eval behind it, and none is touched.
- **N16 · The set's number, the set before it, and the pin.** M1 publishes the links version: the number after the one `main` holds when it merges. Whichever of M1, H6's tasks gate and B10's M1 merges later rebases its generator on the others' set, takes the next number and adds its part to the README's "Versions". Nothing of this child touches a line of the door, so H6's pressed time and B10's delivery meet it nowhere but in the readers' answers and the generator. The older sminos of Q.h and of the rigs is the commit `main` held just before M1's merge, whatever set it holds, named with its digest in the pull request. MAWS's pin moves only forward: M2 copies the set from M1's merge commit, or from a later commit of `main` where the pin already holds a version past it, and never replaces a newer set with an older. `SET_LINKS` is the links version itself, written once, and never the pin's manifest's number. Where the pin M2 cuts holds H6's pressed time and MAWS's model does not yet take it, M2 takes it on the pin's lines, as B8's M5 was told to.
- **N26 · Each linked copy is published on its own, under its own name.** `publish` is left to attached files, which refuse their command as they always have. A linked copy has a function of its own (§48, `publish_linked`), called in the step for each copy in turn: it looks at `<id>.linked` and nowhere else, so equal bytes held as an attached `<id>.png` do not stand in for it; and whatever it meets (a directory at the name, a rename refused, the disk full) it answers false for that copy and removes its temporary file, and the step records the others. A step never fails for a linked copy. One more case is the store's own: the step's replace of `state.json` can fail for want of room that the copies just took. Where a step that carried linked copies fails with an `OSError` and the store's file is what it was, the command removes the `.linked` files this attempt created (not one it only made young), and runs the step once more with no linked copy, each link then `kept-not`.

**MAWS reading** (M2).

- **N17 · A card reads a linked copy only on the connection its read came from, and only where both the reader and the service give them.** As B7's Y23 found for files, the app can be a build ahead of its daemon, and a daemon of before this child passes the reader's `set` on and drops every `links`. So a board read's answer says, beside the snapshot, that the service that made it reads linked copies (`links: true`). A copy is read by a request (a placed picture's as the card is drawn, a link's at its press), and a card kept on screen across a reconnection could send that request to a daemon that knows no such command. So `cardOf` and `chosenOf` hand a card `links: true` by the rule `files` has: the read that won carried the word and a `set` of the links version or more, and is of the connection's present generation. The board hands that to `TaskCard`, `withRead` forwards the host's two new members, and a reader that is open when the generation moves is closed.
- **N18 · An image's and a video's linked copy travels the file's own road.** `sminos task file <id>` prints a linked copy's bytes (§48), and every layer of the file's road in MAWS judges the kind from the bytes. So the service's `file()`, the wire's `taskBoard.file`, the page's files route and the hosted store's `open` each serve a linked picture or recording with no change, and the components that draw an attached file draw it. Only text and other kinds need a road of their own, `linked` (§51), because every layer of the file's road refuses bytes of no kind.
- **N19 · A linked copy's kind is judged from its bytes on each side, by one function a side** (`linked_kind` in sminos, `linkedKindOf` in MAWS, §48 and §51), and the record's `kind` is what a card may show before the bytes are read, never what decides how they are drawn. The two functions are held to the pin's fixture files.
- **N20 · `links` never makes a board unreadable.** A task's or a comment's `links` is optional where MAWS reads it, and an entry that does not parse is left out, where any other malformed member fails the board's parse (B8's L35, for a closing's maker).

**The drawn link** (M3).

- **N21 · The card finds a link's copy by its path, exactly, after an attached file and before the file itself.** `linkOf(path, links)` (§52): the link's path as the window's click reads it (percent-decoded, its line suffix off), equal character for character to a record's `path`. A plain destination comes through the card's own conversions unchanged (N2), so nothing need be normalized; and normalizing would be wrong, since `alias/../report.md` and `report.md` name different files where `alias` is a link, and the writer, which follows links, may hold a copy of each. `TaskLink`'s order becomes: a path naming an attached file opens it, as today; else a path that has a copy; else as today.
- **N22 · What a press opens** (the composite's D8): where the host opens no path, or the path is relative and its writer's session is not here, the copy; where the host opens the path, the file itself, with the copy's control beside the link (K61). A copy opens by the kind its bytes have: an image or a video through `AttachedFileLink`; text in the reader (K62); any other kind through the host's `save`, and where the host gives none, K63's sentence.
- **N23 · The reader draws text as text, and a Markdown file through the transcript's `Markdown` with its default parser**, HTML constructs off, so a tag in a copy is its text and nothing in a copy makes a frame; its links are drawn by a component of the board's that opens a web link through the host, with its host shown, and refuses every other; and its images by a component of the board's too, given through `Markdown`'s `image` prop, which draws an image's alternative text and loads nothing, an inline `data:` image among them, which the transcript's own component would draw. A copy is Markdown where the last part of its link's path ends `.md` or `.markdown`, in any letter case. Text past `COPY_SHOWN_MAX` (1 MiB) is not drawn: the reader offers the download alone. The reader is a neutral part, its body handed to it, so the sheet's holder can take it as they took the file's.
- **N24 · An image in a body is placed where its source has an image's or a video's copy, by a mark of its own** (the composite's D8). The body's one reading (`readBody`, B7's §35) gives a `linked` mark for such an image, after B7's own rule for an attached file, carrying the record. It is not a `file` mark: a placed file is found again by its name among the task's attached files, where two linked pictures may share a last name (`before/view.png`, `after/view.png`), and `file` marks are what the card counts to decide whether the row of unplaced files is needed. A `linked` mark is drawn from its record's id and counted in nothing; the body's ink is made again when the task's `links` change. In a comment no picture is placed (B7c): the chip opens the copy.
- **N25 · On the board a `file:` link keeps its path where it has a copy.** The window reads an inline `file:` link as a path link and the page does not (the facts above), so on the page such a link reaches `TaskLink` with nothing in it. The board's own remark stage, the first of its `decorate` pair, which a comment's words gain for this alone, rewrites an inline link or image whose destination is a `file:` address naming this machine, and whose rest `linkOf` finds a record for, to the path form the window makes of it. A `file:` link with no copy is left to the surface, as today: nothing here turns the window's reading on for the page.

## The look

The new parts follow the board's look as B2's, B6's, B7's and B8's documents settle it: today's tokens, shapes and type, the app's dialogs and controls from `R/ui/`, nothing styled for the board alone.

**The owner's words** (2026-12-06), verbatim: "What should be built ultimately would be link opening not only on MAWS app but also on browser, when clicked the link. (so when agent links file on their body or comment should it basically upload such file to url?)". And the answer: "Auto-attach at write (Recommended)", whose option read: "Path links in a body or comment are attached when written, up to the attachment size limit. They open everywhere, as the file was when linked. In the app, a link can still open the file as it is now. A link the CLI can't attach (too large, a folder, missing) stays app-only, and the CLI tells the agent so."

**Settled.** Every string below is this document's: it goes into `copy.ts` marked `own`, for the owner to see in the pictures.

| | what is settled | by |
|---|---|---|
| K60 | **A link that opens its copy** (a page; the app for a relative path whose writer is not here) is drawn as a link of the body is, pressable, where today it is refused. Its title: "Opens a copy made ‹Dec 6, 14:02›". | the owner (R52); the title by this document |
| K61 | **In the app, beside a link that opens the file itself**, a small glyph button directly after the link's text, named "Open the copy made ‹Dec 6, 14:02›". The link's own press and title are as today. | the owner ("can still open the file as it is now"); the control by this document |
| K62 | **The reader**: a dialog over the board, as K30's. Its head: the last part of the link's path, the copy's size, "Copied ‹Dec 6, 14:02›" and a button "Download". Its body: the text, preformatted and wrapped, in the code type; or, for a Markdown file, the Markdown drawn in the body's type. Escape, the close button and a press outside close it. Text past 1 MiB: "This copy is too long to show here." above the same button. | this document |
| K63 | **A copy of another kind** is saved as a download under the last part of its link's path. Where the surface cannot save one: the reader's dialog with "This copy can't be shown here." | this document |
| K64 | **A picture's and a recording's copy** opens as an attached one's does (K30, K31), its dialog's head saying "Copied ‹Dec 6, 14:02›". A Markdown image in a body whose source has such a copy is drawn in place as K29 and K31 draw a placed file. | the owner (R23, R52) |
| K65 | **A copy that cannot be read** (its bytes gone, or past the bound): the reader's dialog with "This copy is no longer held." | this document |
| K66 | **Inside a copy's Markdown** a web link opens as a body's does, its host shown; a link of any other kind is its text, its title "Links inside a copy don't open here."; an image is its alternative text, and nothing of it is loaded. | this document |
| K67 | **A link with no copy** is drawn as today (B7c): refused on a page with "Opens in the MAWS app", and in the app the transcript's own path link. | B7c |

**What the answer does not show.** How the glyph of K61 sits after a link that ends a line, and inside a table's cell; the dark theme and keyboard focus in the reader, which tokens and the components' own outline carry.

## Interfaces and Dependencies

Paths are from each repository's root. A name given here is the name that must exist at the end of the milestone that makes it; where an executor finds a better shape, it reports it and the controller rewrites this section.

### §48 · The writer's reading, the copy, the store and the readers at the links version (M1)

    S/sminos_task_links.py                             new: the reading and the never-copied places; reads no store
      links_in(text) -> [{"path": str, "written": str, "image": bool}]
                                                       N1 to N5: every link, in the order they stand, a path as often as it is written.
                                                       `written` is the destination with its angle brackets and any `file:` prefix off and
                                                       its line suffix on
      never_copied(path, real, home, sminos_home) -> bool   N12

    SCHEME = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:", re.ASCII)            matched at the destination's start (the window's)
    LINE   = re.compile(r"(?:#L(\d+)(?:C\d+)?(?:-L?\d+(?:C\d+)?)?|:(\d+)(?::\d+)?(?:-\d+(?::\d+)?)?)$", re.ASCII)      the window's, searched once
    FILE   = re.compile(r"file://(?:localhost)?(?=/)", re.ASCII | re.IGNORECASE)                matched at the start: the path is what follows
    PATH_MAX = 1024           a destination longer than this is not read

**The reading**, over the text as it will be stored, a byte order mark at its start set aside. Where a sentence leaves a text undecided, it holds no link there.

1. A text that holds a carriage return not followed by a line feed holds no link.
2. Lines that hold no link (N4). A line's content is what follows its leading run of spaces, tabs, `>`, and list markers (`-`, `*`, `+`, or digits and then `.` or `)`), in any order and number. A fence opens at a line whose content begins with three or more backticks, three or more tildes, or two or more dollars. It runs to the next line that, after its leading spaces, tabs and `>` alone, begins with at least as many of the same character and then holds only spaces and tabs, or to the text's end. A block of HTML opens at a line whose content begins with `<` and then a letter, `/`, `!` or `?`. Where it opens with `<script`, `<pre`, `<style` or `<textarea`, in any letter case, it runs to the line that holds that element's closing tag; with `<!--`, to the line that holds `-->`; with `<?`, to `?>`; with `<!` otherwise, to a line that holds `>`; each to the text's end where none does. Any other runs to the next blank line. An indented line, one that begins with a tab or four or more spaces, holds no link where the line before it is blank, is itself such a line, or is not there.
3. In what remains, a paragraph is a run of lines with no blank line between them. A paragraph that holds a backslash holds no link. In a paragraph a run of n backticks opens a code span that the next run of exactly n backticks closes, and what stands between holds no link; after a run that no run closes, the rest of the paragraph holds none.
4. A link is `[`, a text in which brackets balance, `](`, optional spaces, a destination, optionally spaces and a title (`"…"`, `'…'` or `(…)`, holding no line ending and not its own closing mark), optional spaces, `)`, all in one paragraph and outside every code span. With `!` directly before the `[` it is an image. A destination is `<…>` holding no `<`, `>` or line ending, or a run with no space. Where one such form stands inside the text of another, neither is read.
5. The destination is read only where it is plain (N2): at most `PATH_MAX` characters; not empty; not beginning `//` once any `FILE` prefix is off; where it then begins `/`, holding no part between slashes that is `.` or `..`; every character a letter, mark or digit (Unicode categories L, M, N), one of `/ . _ - ~ + @ , = :`, a space (inside `<…>` alone, and neither first nor last), or the one `#` that opens a suffix `LINE` matches at its end. Where `FILE` matches at its start the destination is the rest; else where `SCHEME` matches at its start it is no path.
6. `written` is that destination; `path` is `written` with any `LINE` suffix taken off, once. An empty path is no link.

    // a record (D1), on a task and on an agent's comment. `links` is absent or holds at least one record.
    "links": [{ "path": "docs/report.md", "id": "<64 hex>", "kind": "text/plain", "bytes": 12345, "at": "<time>" }]

    LINKED_KINDS = KINDS + ("text/plain", "application/octet-stream")
    LINKED_MAX = 16 * 2**20          text and other; an image and a video keep bound_of
    LINK_BY = 15                     N11: seconds after the command began

    $SMINOS_HOME/tasks/files/<id>.linked       a linked copy: its bytes, mode 0600; <id> the SHA-256 of the bytes

    S/sminos_task_files.py
      linked_kind(data) -> kind                  N8: kind_of(data[:HEAD]); else "text/plain" where data decodes as UTF-8 (strict) and
                                                 holds no NUL; else "application/octet-stream"
      linked_bound(kind) -> int                  bound_of for the seven, LINKED_MAX for the other two
      copy(data, kind, linked=False)             for a linked copy the standing name asked of the 2 GiB bound, and the Copy's final name,
                                                 are `<id>.linked`; everything else of copy as it is
      publish_linked(copy) -> bool               N26: under the store's lock, which its caller holds. Where `<id>.linked` is held (a regular
                                                 file of the copy's size within its kind's bound) it is made young and the temporary file
                                                 unlinked; else the temporary file is renamed to it. True where the copy then stands under
                                                 its name; false for anything else it meets, the temporary file removed where it can be.
                                                 It raises nothing. `publish` is not changed
      find_linked(id) -> (kind, size) | None     as find: beneath descriptors, a regular file within its kind's bound
      read_file(id)                              where none of the seven names holds it, the bytes of `<id>.linked` where that is held
      STORED                                     + `linked`
      sweep(named, now)                          `named()` gives two sets, the ids `files` lists name and the ids `links` lists name: a
                                                 name of the seven extensions is kept by the first alone, a `.linked` name by the second
      is_link_record(r) -> bool                  path: 1 to PATH_MAX characters, no control character, no lone surrogate; id: 64 hex;
                                                 kind: one of LINKED_KINDS; bytes: an integer from 0; at: a time in the store's form
    S/sminos_tasks.py
      linked_copies(text, most, began) -> [Linked]
                                                 N10, N11: for each path of links_in(text), once, in the order first written, in a worker
                                                 the caller waits for until `began` + LINK_BY, `began` the command's own start on the
                                                 monotonic clock. A Linked is the path with its uses (each `written` and `image`) and
                                                 either a Copy and its kind, or a reason, one of §49's codes. Past `most` copies made the
                                                 reason is `count`; not finished at the deadline, `time`. It raises nothing for a link
      named_files(state)                         the two sets `sweep` asks for: every `id` of every `files` list beneath `tasks`, and
                                                 every `id` of every `links` list
      links_of(x)                                a task's or a comment's `links` as the readers give them: the stored entries that
                                                 read (is_link_record), `[]` where none

**One link, in `linked_copies`' worker** (N7, N8, N12), each failure a reason and no exception: the path is resolved; `never_copied` is asked, of the resolved path and its real path (`never`); the file is opened for reading with `O_NONBLOCK`, following links (`unreadable` for any `OSError`, with its text); `fstat` says a directory (`folder`) or no regular file (`special`); the bytes are read to the bound and one, their kind judged from the head and, for no kind of the seven, from the whole (`large` past the bound; `unreadable` for an error of the read); `files.copy(data, kind, linked=True)` makes the copy (`full` where it refuses for the 2 GiB, `kept-not` for an `OSError` of the store's, which is no fault of the file's and keeps nothing under N14).

**The steps.** `cmd_assign`: `linked_copies(body, TASK_FILES_MAX)` after `attach_copies`. In the step, after the attached copies' `publish`, each linked copy is published by `publish_linked`; the task gains `links`, a record for each that answered true, in the links' order, and none where there is no record; one that answered false has the reason `kept-not` (§49). `cmd_revise`, where `--body-file` is given: the same over the new body; in the step, `links` becomes this write's records and those N14 keeps, in the order the links stand, the first `TASK_FILES_MAX` of them (N13: a copy past it is discarded and its link has `count`), or is removed where there are none. `cmd_comment` inside a session, and a session's `cmd_reopen`: `linked_copies(text, ACT_FILES_MAX)`; the comment's entry gains `links` where there is a record. A record's `at` is the step's time. The step also settles N13's silence, for each path against all its uses and the files it leaves on the task or the comment (none for a reopen), and hands back what §49 prints. Where the step fails for want of room it is made again without the copies (N26). `discard` follows every step, for every copy not published, the abandoned worker's among them. The human's `comment`, `done`, `decline` and every line of the door read no link. A session's `done` and `withdraw` copy nothing and print §49's last line where `links_in` finds a link in the note or the reason.

**The never-copied places** (N12). Each is tested against the path as resolved and against its real path, case-folded, and each place both as named here and as its own real path:

    beneath the account's home:
      .ssh/  .gnupg/  .aws/  .azure/  .kube/  .config/claude-secrets/  .config/gcloud/  .config/gh/  .config/hcloud/  .config/op/
      .config/devcloud/  Library/Keychains/  .docker/config.json  .codex/auth.json  .claude/.credentials.json
    the file DEVCLOUD_SEED_FILE names, where the command's environment sets it
    beneath the sminos home (sminos.root()): everything but tasks/files/
    by the file's own name, anywhere:
      .env   .env.*   .netrc   .pgpass   .git-credentials   .npmrc   *.pem   *.key   *.p12   *.pfx   *.keychain-db
      id_rsa   id_dsa   id_ecdsa   id_ed25519        (each also with any suffix but .pub)

The executor reads `devcloud/driver/providers/` for where its Google provider keeps the configuration it activates the seed in, and adds that place where it lies outside `.config/devcloud/` and `.config/gcloud/`.

    // the readers (X3): list, list --closed, list --all, show
    {"v":1,"set":<the links version>,"seq":31,"tasks":[ … ]}
    a reader's task:     "links" always (links_of; [] where the store has none)
    a reader's comment:  "links" always: an agent's own; a human's, []
    `waiting`'s rows carry `set` and no `links`

    sminos task show t7, as text: after the body and its `files`,
        linked
          docs/report.md  text/plain  12 KB  copied 2026-12-06 14:02  <the copy's full path>
    and in its history, under the line of a comment that carries linked copies, one line a copy:
            linked  run.log  text/plain  340 KB  copied 2026-12-06 14:05  <the copy's full path>

    sminos task file <id>        prints a linked copy's bytes as a file's (exit 3 where the store holds neither)

In the tasks' module `SET` is the links version. The published set (X1) at that version: the schemas for the store (a task's and a comment's `links`, the record) and the readers (`links` on a task and a comment, required; `set` as it is); the examples, a task and a comment with linked copies among them; a new `examples/links.json`, the table (N6): an array of `{"text", "links": [{"path", "written", "image"}], "why"}`, `links` every link in order, at least one case for each sentence of the reading above and each character rule, with the cases named in M1's Proves; the README's "Versions", where a linked copy lies, its kinds and bounds, the reading in words, and the readings (`links` absent or non-empty in the store; a linked copy is no file); and new fixtures, one step each, each run in a `cwd` of the fixture whose files its relative links name, its `stderr` §49's lines. The contract's test of a fixture's files takes a `.linked` name: its id is its bytes' SHA-256, and its kind is what `linked_kind` reads of them. Among the fixtures' linked copies are bytes of both new kinds, which M2 holds its own judging to.

- an assign whose body links two files of `src/`, one text and one that is no UTF-8, and one that is not there: both copies under `after/tasks/files/` as `.linked`, the two records, and §49's lines;
- an assign with `--attach shots/console.png` whose body writes `![the console](console.png)`: no record for it and no line;
- an agent's comment that links a file: the record on the comment's entry;
- a revise that gives a body linking one file as before, whose file is gone from `src/`, and one new file: the kept record with its earlier `at`, the new one, and the line that says it was kept;
- a revise that changes the title alone: `links` as it was;
- a session's reopen whose comment links a file;
- a session's done whose note links a file: no record, and §49's last line;
- a reader's answer over a store that holds a task and a comment with linked copies.

No fixture holds a path outside its own `cwd`, a home, an entry of `links` that does not read (a reader's passing one over is a unit test's, since every fixture's store is held to the schema), or `show`'s text with a path. The store's `version` stays 1.

**As built (M1).** The reading was held to the rule that settles every disagreement: where the card might draw something other than the writer's link, the writer reads nothing. Each of these is a case of `examples/links.json`, and the table met MAWS's scan at master (N6: 94 of 94 cases). Beyond the sentences above:

- **Destinations and link text.** None is read for:
  - a `|` in the destination;
  - a `[` directly after the `]` that closes a link's text;
  - a text beginning `^` (a footnote);
  - a link whose preceding word holds `://`, `www.` or `@`, since an autolink could swallow it.
- **Spans.** HTML tags and inline math `$…$` are masked as code spans are. An unclosed span, an unclosed tag or a backslash leaves the rest of the paragraph read for nothing, up to the next blank line.
- **Blocks.** Indentation is counted in columns, with tab stops of 4. A paragraph is split where its list marker or quote depth changes, and at a line that stands alone (an ATX heading, a `|` line, a setext underline). A fence closes only on the same character run, at the same column and the same `>` count, with no tab. An HTML block of type 5 ends at `]]>`.
- **Definitions and tables.** A paragraph that starts with `[` and holds `]:` (a reference definition, its title on any line) reads nothing up to the next blank line. A GFM table's body row with more cells than its header reads nothing. Cells are counted before and after a list marker is stripped: the header takes the fewer and a row the more, so `--- | ---` with no leading pipe is a delimiter; the table's width is the header's count that matches the delimiter's own, the fewer only where none matches. A fence, an HTML block's opener or a blank line (a quoted one too) ends a table before any row is measured.
- **The never-copied places** (N12) also hold:
  - Claude's credential file, `~/.claude/.credentials.json` and `$CLAUDE_CONFIG_DIR/.credentials.json`, held by identity under both homes as well as by name;
  - devcloud's host trees, `/etc/devcloud` (its `env` holds the profile's exported secret values), `/var/lib/devcloud`, `/var/lib/devcloud-adopt` and `/run/devcloud`;
  - devcloud's GCE gcloud configuration under `.local/state/devcloud`;
  - the name `.credentials.json` in any letter case, wherever it stands.
- **Where the places are looked for.** Each home place is looked for under `$HOME` and under the account's own home (`pwd.getpwuid(os.getuid()).pw_dir`) where they differ. A name is folded for letter case and for macOS's firmlink spelling (`/System/Volumes/Data/…`). Each place is also held by identity (`st_dev`, `st_ino`).
- **A link's path is resolved a part at a time**, never by `realpath`:
  - each part is `lstat`ed;
  - a symlink is read, and its destination is asked the privacy test before anything inside it is looked up;
  - at most 40 links are followed;
  - every part before the last must be a folder, so `absent/../a.md` fails as the system would;
  - a trailing slash is taken only on a folder.
  A never-copied name as written is refused before any of this.
- **The file read is the file checked.** The resolved file is reached from `/` one part at a time by `openat`, following no link, and the identity checks run on the descriptors opened. A link swapped in after the check fails the open.
- **macOS privacy.**
  - sminos's `read_refused` is asked of a link's whole path before any touch of it, then of each part before its lookup.
  - Its folders are looked for under both homes, as named and as resolved.
  - `read_refused` is unchanged for its other callers.
  - The guard's own setup makes no lookup of a place the test withholds; such a place keeps its name exclusion. The homes themselves are resolved under a test built from their written forms and the volume rule, and a home whose resolution is withheld keeps its written form alone.
- **Configured places are anchored as their owners read them.** A relative `SMINOS_HOME` (the store, and its files' exception), `DEVCLOUD_SEED_FILE` and `CLAUDE_CONFIG_DIR` are joined to the working directory with their parts as written, never collapsed lexically, and handed to the resolver, so a symlink followed by `..` names what devcloud's driver opens. The guard takes the working directory as an argument. A refusal has the reason `protected` (§49). On a revise it keeps an earlier record, as an unreadable file does.
- **A working directory that is gone** fails only the relative links, each with `unreadable`. A standard error that is absent or broken is passed over.
- **The count** (N13) is of the records published or kept. The worker prepares up to twice it, so a copy whose publish fails hands its place to the next. Left as it is: where more than the count's worth of prepared copies all fail to publish, a later link has the `count` line (contrived; recorded at review).
- **Interfaces beyond the names above:** `Copy.created` and `unpublish_created(copies)`, so a retry for room (N26) takes back exactly what its attempt published, after `discard()` has removed every unpublished temporary; `bound_words(kind)`; `files.stamp_reads`, a calendar check that a record's `at` must pass; and the step's `again=`, retried once and only while the store's `seq` is unmoved.
- **The contract's replay runs in UTC**, since the kept line prints a local time.

### §49 · What the command says (M1)

On standard error, after the step has been applied and the command's own line printed; a path is printed as the link wrote it (`written`'s path), through `safe()`. Nothing is printed where the words held no link. One `copied` line names every copy the step recorded; then each other link has its line, in the order the links stand.

    linked: copied docs/report.md (12 KB), ~/shots/console.png (48 KB)
    linked: kept the copy of docs/old.md made 2026-12-05 10:02: the file could not be read now (No such file or directory)

| reason | the line |
|---|---|
| `folder` | `linked: not copied, build/: it is a folder. Its link opens in the MAWS app only` |
| `unreadable` | `linked: not copied, notes/gone.md: it could not be read (No such file or directory). Its link opens in the MAWS app only` |
| `special` | `linked: not copied, dev/ttys000: it is no regular file. Its link opens in the MAWS app only` |
| `large` | `linked: not copied, big.mov: it is larger than 64 MB, the most for a video. Its link opens in the MAWS app only` |
| `never` | `linked: not copied, ~/.ssh/config: the board never copies from there. Its link opens in the MAWS app only` |
| `full` | `linked: not copied, docs/a.md: the board's files are full. Its link opens in the MAWS app only` |
| `time` | `linked: not copied, docs/a.md: the copying ran out of time. Its link opens in the MAWS app only` |
| `count` | `linked: not copied, docs/z.md: a body carries at most 20 copies. Its link opens in the MAWS app only` |
| `kept-not` | `linked: not copied, docs/a.md: its copy could not be kept. Its link opens in the MAWS app only` |
| `protected` | `linked: not copied, ~/Documents/a.md: it is in a folder macOS protects, which this session does not work in; copy it into the project, or attach it with --attach if it is a picture or a video. Its link opens in the MAWS app only` (the composite's writer asked that the reason be one an agent can act on) |

"the most for a video", "an image" or "a linked file" by the copy's kind; "a comment carries at most 8 copies" for a comment. A link N13 keeps silent has no line. A link N14 keeps has the `kept` line in its reason's place. A step that is refused prints none of them. The lines are best-effort: nothing is written where there is nothing to say, a failing standard error is swallowed, and a session's `done` and `reopen` print them after the notice's settlement, so no line can change a step's exit or keep its notice unsettled. A kept record for a `protected` path reads `…: the file could not be read now (it is in a folder macOS protects)`; the kept line for a `time` reason gives "the copying ran out of time" in the error's place. A session's `done` and `withdraw` print, for each link in their note or reason:

    linked: a note carries no copy of docs/a.md: a file the human should open goes in a comment

### §50 · What agents are told (M1)

`task/skills/human-tasks/SKILL.md` gains one item, after the item on `--attach`; its description is unchanged:

    - A file a body or a comment links by its path, `[the report](docs/report.md)`,
      is copied to the board when the words are written, as the file is then:
      the human opens that copy from a browser, and the file itself in the
      app. The command says what it copied and what it could not; a later
      change to the file reaches the board by a revise or a new comment.

`task/cli/human_help.txt` stays 30 lines. Its `--attach` entry's three lines become two, and one line follows them:

            --attach     an image (PNG, JPEG, GIF, WebP) or a video (MP4, MOV, WebM), copied to the board and drawn where
                         the body writes ![what it shows](the file's name), or after the body where it writes none
            A file a body or a comment links, [the report](docs/report.md), is copied too, as it is then: the output says so

`docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`'s copies of the skill and the help are brought to these texts, in a section of its own that says B9 added the definition and ran nothing; the harness gains the next `words-v<n>/` above what `main` holds, the shipped words with these edits, and `DEFAULT_WORDS` names it. `sminos task assign --help` and `revise --help` (argparse's) say of `--body-file`, after what they say today: "a file it links by a path is copied to the board"; `comment --help` says the same of its text. The start guide's line does not change.

### §51 · The model, the service, the wire, the page's route and the hub's copy in MAWS (M2)

    test/fixtures/task-board/set/, PROVENANCE.md      the set at the links version, copied from M1's merge commit; the digest the pin's test recomputes

    src/shared/attached-files/linked.ts               neutral: imports @shared/attached-files/kinds and nothing of the board or the sheet
      LINKED_KINDS, LinkedKind                        ATTACHED_KINDS and 'text/plain', 'application/octet-stream'
      linkedKindOf(bytes: Uint8Array): LinkedKind     §48's linked_kind: kindOfBytes of the head; else text where the whole decodes as
                                                      UTF-8 (fatal) and holds no NUL; else other
      linkedBoundOf(kind): number                     boundOf for the seven; LINKED_MAX (16 MiB) for the other two
      LINKED_MAX = 16 * 1024 * 1024
      LinkedCopy                                      { path: string; id: string; kind: LinkedKind; bytes: number; at: string }

    src/shared/task-board/model.ts
      SET_LINKS = <the links version: the number M1 published, written once (N16), whatever newer set the pin holds>; setTakesLinks(set)
      BoardLinkSchema                                 { path: 1 to 1,024 characters, id: 64 hex, kind: LinkedKind, bytes: integer from 0, at: a time }
      BoardTaskSchema, CommentSchema                  + links?: BoardLink[], an entry that does not parse left out (N20)
      BoardRead, TaskRead, their answered branches    + links?: true                              (N17)
      readTakesLinks(set, links): boolean             a `set` of SET_LINKS or more and the service's `links: true`
      BoardLinkedReadSchema                           { ok: true, kind: LinkedKind, bytes, content } | { ok: false, why: 'gone' | 'failed' }

    src/services/task-board/files.ts, service.ts
      linked(id, offset, length): Promise<BoardLinkedRead>
                                                      one run of `sminos task file <id>` a copy, held and paged as file() holds one (B7's
                                                      Y19), bounded at VIDEO_MAX and one byte; the kind is linkedKindOf of the held bytes;
                                                      `gone` where the command exits 2 or 3, or the bytes pass linkedBoundOf of their kind.
                                                      The held copies are one cache for both; file()'s own answer stays what it was, `gone`
                                                      for bytes of none of the seven
      board(), closed(), task()                       set `links: true` on what they answer; a task's and a comment's `links` pass as parsed

    the wire (src/shared/ipc/schema/task-board.ts and the eight places)
      'taskBoard.linked'   input { id, offset, length }     output BoardLinkedRead      grade { floor: 'view', byEffect: true }

    src/mawsd/sheet-page/board-routes.ts (J9)
      GET /api/tasks/links/<id>    the page's host; the credential; another's Origin refused; the board on
                                   200: the bytes, written in pages from the service's held copy; `Content-Type: application/octet-stream`,
                                   `Content-Disposition: attachment`, `Cache-Control: no-store`, the standing headers;
                                   404 for `gone` and for an id that is not 64 hex; 503 `{"why":"failed"}`

    apps/sheet-page/src/api.ts (J9)
      BoardApi.linked(id, signal)  GET /api/tasks/links/<id>, made as its file request is; the answer's bytes, or `gone` | `failed`

    src/shared/task-store/source.ts, records.ts, src/endpoint/tasks/kind.ts, src/mawsd/task-store-seam.ts (J11)
      TaskSource                   + linked(id, offset, length), which the seam forwards to the service's linked() behind the guard file() has
      namedFiles                   handed the whole read's `set` (readStoreTask's `whole.set`). After every file: the task's links, then each
                                   comment's, newest first as its comments are walked; each `{ sha256: id, size: bytes, type: kind }`, only
                                   where that `set` is SET_LINKS or more; an entry that is no BoardLink, or that fails isStoreBytes, is passed over
      TaskHeld.files               a map from a file's sha256 to how it is read (`file` or `linked`), where it is a set of ids today:
                                   filled in `project` from the envelope's files as admitted, after the cut at 64, a type of the seven
                                   read by `file` and any other by `linked`; membership and the generation checks as they are
      kind.open(sha256)            reads through the source's file() or linked() as that map says for the id
      TASK_PROJECTION              raised by one

    test/support/fake-sminos-board.mjs
      prints a task's and a comment's `links` as the pin's readers do; `file <id>` answers a `.linked` copy of its scratch home.
      Playing the version before the links version it is an older sminos as it reads: its `set`, `links` handed on as the
      store holds them, and `file <id>` exit 3 for a linked copy

`taskBoard.linked` has a `NO_RULE` row (J10) and the readers' budget in `src/services/command-budgets.ts`. A read that carries no `set`, one under `SET_LINKS`, or no `links: true` gives a card no linked copy, whatever its tasks carry (N17). The history's words for the wire's minor: "the Task Board's B9 (M2): taskBoard.linked, links on a task and a comment, and a read's links". The route's answer never carries the kind: the page judges it from the bytes with `linkedKindOf`.

**As built (M2).** The names above exist, with these beside them:
- **The page's route** also refuses, with 404, a copy that no listed task or comment names. It reads `board()` and `closed()`, and only from a read that takes links. This is J9's point (a). B7's files route checks no naming, so the check is the linked route's own; the files route's gap is a row in MAWS's tech-debt tracker.
- **The route refuses** a first page past its kind's bound before any byte is written, J9's point (b). It answers 503 where no list matched and a list could not be read.
- **The files and linked routes share one paging loop.** A zero-byte copy ends normally.
- **The hub reads through `linked`** only an id from a validated `links` record, of a kind outside the seven. A `files` entry always reads through `file`. `TaskHeld.files` is a `ReadonlyMap<string, 'file' | 'linked'>`. `TASK_PROJECTION` is 2.
- **Added exports:** `isAttachedKind` and `textJudge`, a page-by-page UTF-8 and NUL judge, in `linked.ts`; `readNamesLinked(read, id)` in `board-routes.ts`.
- **The pin** is `git archive 12430dd0b sminos/types/tasks`. MAWS's root `.gitignore` drops `*.log`, so a negation for the pin's directory keeps the set whole. A re-copy needs it, or `git add -f`.

### §52 · The drawn link (M3)

    src/shared/task-board/link.ts
      linkedPath(href: string): string               the path a path link's or an image chip's href names, as the window's click reads it:
                                                     decodeURI (the href as written where that throws), LINE's suffix off
      linkOf(path: string, links: readonly BoardLink[]): BoardLink | null
                                                     N21: the record whose `path` equals `path`, character for character
    src/shared/task-board/reads.ts
      cardOf, chosenOf                               + links: true by the rule `files` has (N17): readTakesLinks of the read that won, which is
                                                     of the connection's present generation
    src/shared/attached-files/host.ts                neutral
      LinkedCopyHost  { linked(id: string, signal: AbortSignal): Promise<{ ok: true; kind: LinkedKind; bytes: Uint8Array } | { ok: false; why: 'gone' | 'failed' }>;
                        save?(name: string, bytes: Uint8Array): void }
    R/attached-files/                                neutral
      CopyReader.tsx     props { name: string; bytes: number; made: string; state: 'loading' | 'text' | 'too-long' | 'unshown' | 'gone';
                                 children?: ReactNode; onSave?: () => void; words }                 K62, K63, K65: the dialog; its body is
                                                     `children`, which the surface makes (a <pre> of the text, or its Markdown)
      index.ts           exports it with its `words` type
    R/task-board/TaskLink.tsx                        LinkScope gains `links: readonly BoardLink[]`, `copyHost: LinkedCopyHost | null`.
                                                     The order of N21; what a press opens by N22; K60's title and K61's control
    R/attached-files/AttachedFile.tsx, AttachedFileLink.tsx, FullSize.tsx
                                                     one optional prop, `caption?: string`, drawn in the dialog's head after the size (K64);
                                                     a caller that gives none draws what it drew
    R/task-board/LinkedCopy.tsx                      new: opens one copy. An image's or a video's record becomes an AttachedFile
                                                     ({ id, name: the last part of its path, kind, bytes }) for AttachedFileLink, its caption
                                                     K64's; any
                                                     other reads copyHost.linked(id) once, on the press, and judges what it got with
                                                     linkedKindOf: text of at most COPY_SHOWN_MAX in CopyReader (a Markdown file through
                                                     the transcript's Markdown with a link component of K66's, N23); other, or a host with
                                                     no `linked`: save where the host gives it, else K63's sentence. Bytes are let go
                                                     when the dialog closes
      COPY_SHOWN_MAX = 1024 * 1024
    src/shared/task-board/body.ts                    readBody(tree, files, links?): an image node no attached file is named by, whose
                                                     source linkOf finds with a kind among ATTACHED_KINDS, is a mark of its own,
                                                     { kind: 'linked'; node; link: BoardLink } (N24); `unplaced` and the card's count of
                                                     `file` marks are what they were
    R/task-board/body-ink.ts                         draws a `linked` mark from its record (its id, not a name), and is made again when the
                                                     task's links change; its remark stage rewrites a `file:` link or image whose rest has a
                                                     record (N25), and TaskWords gains that stage for a comment's words
    R/task-board/TaskMarkdown.tsx, TaskCard.tsx, TaskBoard.tsx
                                                     hand a body its task's `links` and a comment its own, each only where the card was
                                                     handed `links: true` (N17); else none, and every link is drawn as before this child.
                                                     A reader open when that turns false is closed
    R/task-board-app/TaskBoardPage.tsx               withRead forwards the host's `linked` and `save`
    R/task-board/host.ts                             TaskBoardHost extends Partial<LinkedCopyHost>
    apps/sheet-page/src/board/host.ts                linked: GET /api/tasks/links/<id> with the credential, the answer's bytes;
                                                     save: an object URL of the bytes as `application/octet-stream`, pressed through an
                                                     `<a download>` of the name, then revoked
    R/task-board-app/host.ts                         linked: taskBoard.linked in pages until `bytes` are read; save: only where main lets a
                                                     renderer's download of an object URL through today, by the same anchor; else none
    R/task-board/copy.ts                             the words of K60 to K66, marked `own`

A name a copy is saved under is the last part of its link's path, held to B7's Y5 by `nameFor` (`@shared/attached-files/names`). The app's daemon's admission of a path (`src/services/task-board/texts.ts`) is not changed: a copy is read by its id and admits nothing.

**As built (M3).** The names above exist, with these differences:

- **The bytes choose the dialog.** A picture's or a recording's record first asks the files' road. If that road answers `gone`, the bytes are read whole through `linked`. Whatever the record says, bytes that are a picture or a recording open full size, and text opens in the reader. A text record whose bytes are another kind is saved. The record proposes the dialog, and the bytes decide it (N19). The dialog stays as it was across a close, so a dialog the bytes moved closes into its own trigger. The files' read is cached by id and kind (`FileLoads`), so a record naming an id under another kind is asked as that kind and never handed a URL judged for the first.
- **K65 for placed media.** A placed picture whose copy the files' road no longer holds says K65's line, with no second read. A link's press makes that read. A recording placed in a body plays where it stands, with K64's "Copied ‹time›" beneath it.
- **A copy's Markdown** goes through the transcript's `Markdown` with a new option, `fences: 'code'`: every fence, mermaid included, is drawn as its code. Math stays drawn, with KaTeX's `trust` off. A web link in a copy is an `<a role="link">` with no `href`. A press, Enter or a middle click opens it through the host. A path or mail link is text titled "Links inside a copy don't open here."
- **`CopyReader`** gains `trigger`, `open` and `onOpenChange`, and a `failed` state with its own words: "This copy couldn't be read just now. Open it again to try again." A failed read is not a copy gone. K62's Download for text too long to show stands under that sentence in the body. For shown text it is in the head.
- **`LinkedCopy`**'s props are `{ link, copyHost, fileHost, openLink, as: 'link' | 'control', children }`. A placed copy's `img` carries its record's index (`data-linked-place`), not an id: two records may share one id under two paths. The neutral directory gains `FullSizeHeld` and `FullSizeHolds`, and `AttachedFile` gains `gone?` and a `caption`. `AttachedFileLink` keeps B7c's props.
- **Saving.** One `saveBytes` (`R/attached-files/save.ts`) serves the page and the app: an object URL of the bytes as `application/octet-stream`, pressed through an `<a download>`, then revoked. Main has no `will-download` on the window's session, so a renderer's download reaches it and Electron asks where to save. The app's `save` is therefore unconditional, and K63's sentence is reachable on neither built surface: it stands in the unit tests, for a host with no `save` (composite entry 5 below).
- **The rigs.** On MAWS master after B10, the page rig's B9 steps are 47 to 54 and the app rig's are 40 to 48. Concrete Steps' step 8 keeps the card mounted through the daemon's restart: on the page the daemon is stopped and started again over the older sminos; in the app the door's sminos is switched (`doorSwitch`, its script constant and its files beside it) and the profile's `mawsd` restarted, not the app relaunched. While the card is away, `S` comments, and the comment must appear on the same card once it has read again, with no reload. A request for a copy is counted across the change. lane-a's reconnect test does the same with a retitle while the new connection's reads are held. The rigs share `agedSweep` for Concrete Steps' step 7.

## The acceptance, by clause

The composite's acceptance for this child, a clause a sentence, with the milestone whose proof covers it.

| | clause | proven in |
|---|---|---|
| Q.a | `assign`, a `revise` that gives a body, `comment` and a session's `reopen` copy each file their words link, as the writer reads links, into the store as a linked copy, and record it with its link's path, at most 20 a body and 8 a comment; a relative path resolves against the command's directory and `~/` against the home | M1 |
| Q.b | A folder, a missing or unreadable file, a file past its bound, a link past the count, a full store and a file in a never-copied place are each not copied, each said by its own line on standard error; the write is applied whatever became of its links, its standard output what it was | M1 |
| Q.c | A link that the card opens as an attached file is never said to be missing; a revise that gives a body copies again and keeps the held copy of a path whose file can no longer be read; one that gives none leaves `links`; a note carries no copy and the command says so | M1 |
| Q.d | The writer reads every case of the published table as the table says | M1 |
| Q.e | For each case of the table, MAWS's own reading of the text gives every path the writer gave, and the board's rendering draws a link the record is found by | M2 |
| Q.f | The readers give every task and agent's comment its `links`, `sminos task show` prints each with the path of its copy, and `sminos task file` prints a linked copy's bytes | M1 |
| Q.g | The hourly duty removes a linked copy that no task names once it is a day old, and no other, and an older sminos's duty removes none; every reach for a linked copy goes beneath directory descriptors | M1 |
| Q.h | An older sminos, over a store that holds linked copies, prints its `list`, its `show` and its start line with no failure, and its revise and comment leave `links` as they were | M1 |
| Q.i | What agents are told gains §50's definition and nothing else | M1 |
| Q.j | The board's service reads a linked copy through sminos, judges its kind from its bytes and says on every read that it does; the page answers a linked copy's bytes on its own route, under its credential, as plain bytes; the hosted store's tasks kind sends a task's linked copies with its files | M2 |
| Q.k | On both surfaces a link that has a copy opens it wherever the surface cannot open the file itself, and in the app the copy is offered beside a link that opens the file; a copy opens by its kind; a Markdown image in a body whose source has an image's or a video's copy is drawn in place; wherever a copy opens the surface says when it was made; a link with no copy is drawn as before | M3 |
| Q.l | Nothing an agent linked is run or drawn as HTML, and inside a copy's Markdown a web link opens and no other does | M3 |
| Q.m | A surface draws a linked copy only from a read whose `set` and whose service's word allow it; over an older sminos, and through a daemon of before this child, both surfaces work as before it; the wire's change is additive | M2, M3 |
| Q.n | The owner has seen pictures of the built links, the dialog and a placed picture before the last landing | M3 |
| A17 | the composite's Parent-Level Acceptance, on the page and on the app | M3; its command-line sentences M1 |

## Plan of Work

Three milestones in three landings. M1 is sminos's and waits on nothing. M2 pins what M1 published, carries a linked copy's bytes through MAWS's service, wire and page server and to the hub, holds the table, and draws nothing. M3 draws it on both surfaces, shows it to the owner and runs it against the real door.

### M1 — sminos and `task`: the writer's reading, the copy at the write, the linked copies, the readers, the command's lines, the words; the set's next version

**At its end.** Inside a session, `task assign-human … --body-file -` with a body that links `docs/report.md` assigns the task as before, and on standard error says `linked: copied docs/report.md (12 KB)`; the store holds the report's bytes as `tasks/files/<id>.linked` and the task's `links` names it by the path the link wrote. A link to a folder, to a file that is not there, to `~/.ssh/config` or to a file past its bound is said in a line of its own and the task is assigned all the same. `task comment` and `task reopen` do the same for their comment, and `task revise --body-file` for a new body, keeping the copy of a file that is gone. `sminos task show` prints each linked copy with the path of its copy, and `sminos task file <id>` its bytes. Every reader's JSON carries the links version and `links` on every task and comment. A linked copy that nothing names is gone a day and an hour later. `sminos/types/tasks/` is at the links version with a new digest and the table of the writer's reading, and the skill and the help say that a linked file is copied.

**Touches.** `S/sminos_task_links.py` (new), `S/sminos_task_files.py`, `S/sminos_tasks.py`, `S/sminos.py` where it prints the usage of `sminos task`, `S/CLAUDE.md` and `sminos/README.md` where they describe the board's verbs, the store or its files; `T/tasks-contract.gen.py` and the set it writes, `sminos/types/tasks/`; a new suite `T/test_task_links.py`, registered in `T/run-sminos-tests.sh` beside `test_task_files.py`; `T/test_task_files.py` (the sweep, `file`), `T/test_tasks.py`, `T/test_tasks_contract.py` (the replay's `stderr`, the table), `T/task_standin.py` if the new member reaches it; `task/cli/human_help.txt`, `task/skills/human-tasks/SKILL.md`, `task/tests/test_human.py` where it quotes the help; `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`, `tests/output-styles/task-board/` (the next words directory) and `tests/output-styles/task_board.py` (`DEFAULT_WORDS`); `docs/whats-inside.md` if its row for the skill names what a task carries; both plugins' manifests through `scripts/bump-version.sh`.

**Interfaces.** Exposes §48, §49 and §50: the set at the links version is what M2 pins.

**Decisions.** N1 to N16, N26. The reading is written from §48's six sentences and held to the table, which the generator's author writes by hand first; where a sentence and the table disagree while building, the side that reads fewer links is taken and this section corrected. The reading never fails: on any input `links_in` returns a list. `linked_copies` reads the directory, the home and the clock once; a test sets each. A copy's bytes are read once into memory, as an attached file's are. The human's commands, the door and `human_act` are not handed a text to read. The table's cases are written before the code, each with its `why`, and are run through MAWS's `linkPaths` before the pull request merges (N6); MAWS's own cases for its scan (`R/tools/code/named-links.test.tsx`, a byte order mark before a tilde fence and a link inside an image's alternative text among them) are read for texts the table should hold. The older sminos for Q.h, and for the sweep's proof, is the scripts of `main` at the commit this branch stands on when it merges, which hold the set's version before the links version, whatever that is (N16), taken by `git archive` as B8's M4 took version 8's; the case skips, saying why, where the checkout's history does not hold the commit, and before the pull request is handed to its review it is run once in a checkout that holds it, its output, the case named and not skipped, in the pull request.

**Does not touch.** `cmd_act`, `apply_line`, `human_act`, every line and verdict of the door; `send`, `_notice`, `told_of`, the start line, the ended line; `keeps` (D7); `attach_copies` and what `--attach` refuses; the seven kinds, their bounds and `find`; the store's `version`; the tasks' mod and the terminal's line; `task/cli/human.py`; the start guide's line and the skill's description.

**Proves.** Q.a to Q.d, Q.f to Q.i, and A17's command-line sentences. Behaviours its tests pin, one line each:

- **The table.** `links_in` gives each case of `examples/links.json` its `links`, in order. The cases hold at least: a relative path, an absolute one, `~/x`, `./x` and `../x`; a destination in angle brackets with a space; `#L42`, `#L42-L50`, `#L42C3`, `:42` and `:42:3`, each read off; `file:///a/b.md`, `file://localhost/a/b.md` and `FILE:///a` read as their rest, and `file:a`, `file://host/a` and an autolink `<file:///a>` not read; an image, and an image inside a link; `x.ts:42` (a scheme by the pattern) not read and `src/x.ts:42` read; `https://…`, `mailto:` and `data:` not read; a destination with `%20`, with a backslash, with `&amp;`, with `?`, with a `#` that opens no line suffix, with a parenthesis, beginning `//`, and one of 1,025 characters, each not read; an absolute path with a `..` part and one with a `.` part, and a `file:///a/../b.md`, each not read, and `docs/../x.md` and `~/a/../b.md` read as written; a title in each of its three forms; a reference link and its definition not read; a link in a fenced block of each of the three fences, in a fence left open, in a code span, in a block of HTML, and on an indented line after a blank one, each not read; a link on a nested list item directly under its parent read; a link after a closed code span on the same line read; the same path twice given twice, in order; a text with a lone carriage return giving none; a link whose text holds brackets; non-ASCII letters in a path read; a fence inside a list item (`- ~~~`, the link on its next line) and inside a quote, each not read; a tilde fence whose code holds a line `- ~~~` and then a link, not read; a `<script>` block with a blank line and then a link before its closing tag, not read, and the same for `<pre>` and for a comment; a fence after a byte order mark; an indented line at the text's start not read; a paragraph with a backslash anywhere (`\[x](y)`, `a\_b [x](y)`) giving none; a link after a run of backticks nothing closes not read; a link inside an image's alternative text, and that image, not read; `src/x:٣` read whole, as a path that names no line; a title that holds a closing parenthesis in quotes.
- A link of each kind is copied: the seven by their signatures as `<id>.linked`, a UTF-8 file as `text/plain`, bytes with a NUL and bytes that are no UTF-8 as `application/octet-stream`; an image of exactly its bound is taken and one byte more is not, and the same at `LINKED_MAX` for text, by reading no more than the bound and one. A linked copy's mode is 0600.
- **Where a path resolves** (N7): a relative link against the directory the command runs in, with the session's own folder elsewhere; `~/x` under the home the test sets; `~name/x` not expanded; an absolute path as it is; a link through a symbolic link to a file copied; a link to a symbolic link into `.ssh` not copied; a file under a home whose `.ssh` is itself a link to another directory, linked by that other directory's path, not copied; `.SSH/config` and `ID_RSA` not copied; devcloud's seed at its default place and at the place `DEVCLOUD_SEED_FILE` names, each not copied.
- **Each refusal has its line and changes nothing else** (Q.b): a folder, a missing file, a file with no read permission, a FIFO (opened without blocking, so the command does not hang), a file past its bound, a file in each of §48's places and under each of its names, the 21st and the 22nd link of a body, each with a line of its own, and the 9th of a comment, and a store whose files would pass 2 GiB. In each the task is assigned, the exit is 0, and standard output is byte for byte what the same command prints with the link removed from its words.
- An assign whose body links three files writes three records in the links' order, each `at` the step's time, and `links` is absent where the body links none. A refused assign (a title past its length) copies nothing and leaves no temporary file.
- **A placed file is never called missing** (N13). `--attach shots/console.png` with a body that writes `![the console](console.png)`: no line and no record. The same image in a comment whose attached file is `console.png`, written `![c](shots/console.png)` with no such file: its `unreadable` line, since a comment places nothing by a last part. A body link written `console.png#L3` beside the attached `console.png`, with no such file: its line, the card matching an attached file before it reads a line off. A revise that gives a body and `--detach console.png`: the link's line, the file being gone from the task. A link that names an attached file and can be read is copied and recorded as any.
- **A revise holds 20** (N13, N14). A task holding 20 records whose files are all gone, revised to a body that links those 20 paths and then one new readable file: `links` holds the 20 kept, the new copy is discarded and its link has the `count` line. With the new file linked first: it and the first 19 kept.
- **Every use decides the silence** (N13). `--attach shots/x.png` with a body `![placed](x.png) [download](x.png#L1)` and no file `x.png`: the path has its `unreadable` line, the second use being one the card opens no attached file for; with the image alone, none.
- **The store's own room** (N26). With the step's replace made to fail once with `ENOSPC` after two linked copies were published: the two `.linked` files this attempt created are gone, the task is assigned with no `links`, each link has `kept-not`, and the exit is 0; a `.linked` file that stood before the attempt and was only made young is still there. A destination's `OSError` at the making of a copy gives `kept-not`, and on a revise keeps no earlier record for it.
- **One link fails alone** (N26). Of three links, the second's publish made to fail (a directory standing at its `.linked` name): the first and third are recorded, the second has the `kept-not` line, the exit is 0 and the task is assigned. Bytes already held as an attached `<id>.png` and then linked are also held as `<id>.linked` after the step. A copy refused for the 2 GiB at its making has the `full` line.
- **The deadline holds** (N11). With a seam that stalls the first link's read for longer than the budget, set small by the test: the command returns once the budget, counted from its own start, has passed, the task is assigned with no record for that link or any after it, each has the `time` line, and a copy the stalled worker finishes afterwards is discarded and never under a `.linked` name. Run through the real `task` front with its bound at its 30 s, a first link stalled for 20 s still assigns the task; and with the command's own work before the links made to take the whole budget (a seam in `attach_copies`), no link is opened, each has the `time` line, and the task is assigned.
- **A revise** (N14): with a body, `links` is this write's; a link whose file is gone keeps the held record with its earlier `at`, and one refused as never copied does not; with a body that links nothing, `links` is removed; with no body, `links` is byte for byte what it was. Each moves the revision as any revise.
- An agent's comment and a session's reopening comment each carry their records on the comment's entry; a session's reopen of its own task still writes, where its comment links nothing, exactly the store B8's M4 writes. The human's `comment`, from a terminal that is no session, with a link in its text, copies nothing and prints no line.
- A session's `done` whose note links a file, and a `withdraw` whose reason does, write no record and print §49's last line.
- **The readers.** Every reader prints the links version; `links` on every task and comment, `[]` where none; an entry that does not read (a `kind` of none of the nine, a `path` of 1,025 characters, no `at`), in a store the test writes by hand, is left out by the readers and by `show`, and the store is not changed for it.
- `sminos task show` prints a task's linked copies after its files, and a comment's under its line, each with the copy's full path; `cmp` of that path and the linked file gives no difference.
- `sminos task file` prints a linked copy's bytes and nothing else; for an id held both as a file and as a linked copy, the bytes once; exit 3 for an id held as neither.
- **The sweep** (Q.g): with the clock moved, a linked copy named by a task's `links` and one named by a comment's each stay; one named by nothing and a day old goes, and one younger stays; a task removed by the same call of the duty takes its linked copies; a linked copy and a file of equal bytes are each kept by their own list: with the link revised away and the attached file kept, `<id>.linked` goes after its day and `<id>.png` stays, and the other way about. **An older daemon removes none**: the older module's `hourly()`, run over a store this branch wrote, its linked copies two days old and named by nothing, leaves every `.linked` file.
- **Beneath descriptors**: B7's three seams (`tasks/files` replaced by a link between the opening of the directory and of the file, in a read, in a publish and in the sweep) hold for a linked copy as for a file; `files` a link, a `.linked` name that is a link, and one that is a directory are each refused.
- **An older sminos is not broken** (Q.h). The older module (N16), over a store this branch wrote with a task and a comment that carry linked copies: its `list --json` and `show` print, its `remind` prints its start line, its revise of the body and its comment leave the task's `links` byte for byte, and its `show` prints nothing of them.
- The contract's replay runs each new fixture in its `cwd` and compares `tasks/files/` by name and byte and the step's standard error with the fixture's, as it compares every fixture's; the test of a fixture's files holds each `.linked` name to its bytes' SHA-256 and to the kind `linked_kind` reads.
- The generator's `--check` holds the committed set; each line of `examples/invalid.json` and `examples/rejected.json` is refused as before, none added: the door is not touched.
- `task --help`'s first 30 lines hold the human's help whole, with §50's line in it; the skill is §50's text.

**Gate.** `ci-gate` on the head, green, before the merge. **Review:** high (Verification).

### M2 — MAWS: the pin, the model, a linked copy's bytes, the wire, the page's route, the hub's copy; the table held

**At its end.** MAWS holds the set at the links version by its digest and reads a sminos of either side of it. The board's service reads a linked copy's bytes through sminos, judges its kind from them, and says on every read that it does. A paired browser can fetch a linked copy's bytes. A task's linked copies reach the hub with its files. MAWS's own reading of every case of the table gives what the writer gave. An app and a daemon one build apart still read each other. Nothing drawn has changed.

**Touches.** `test/fixtures/task-board/` (the set, its provenance); `src/shared/attached-files/linked.ts` and its test (new); `src/shared/task-board/model.ts`, `pin.test.ts` and their tests; `src/services/task-board/files.ts`, `service.ts`, `register.ts` and their tests; `test/support/fake-sminos-board.mjs` and its test; the eight places of the wire for one command (B3's list), `src/shared/ipc/wire.ts`, the generated `wire-manifest.json` and `routes.json`, `src/services/command-budgets.ts`; `src/endpoint/by-effect.ts` and `test/endpoint/by-effect.test.ts` (J10's row and nothing else there), `test/endpoint/task-board-remote.test.ts`; `src/mawsd/sheet-page/board-routes.ts`, `checks.ts`, `handler.ts`, `apps/sheet-page/src/api.ts` and their tests (J9); `src/shared/task-store/records.ts`, `source.ts`, `src/endpoint/tasks/kind.ts`, `src/mawsd/task-store-seam.ts` and their tests (J11); a new test beside `R/tools/code/named-links.test.tsx`, or a block in it, that reads the pin's `examples/links.json` (the file is the transcript's holder's: a new file of the board's beside the board's own tests is preferred, `R/task-board/links-table.test.tsx`).

**Interfaces.** Exposes §51. Consumes §48 through the pin.

**Decisions.** N6, N16 (the pin), N17 to N20. The set is copied by `git archive` into a directory emptied first, from M1's merge commit or from a later commit of `main` where the pin already holds a newer set (N16; Concrete Steps); `pin.test.ts` then takes every line and example of that set, a sibling child's among them. `linked()` shares `file()`'s held copies: one run of the command a copy, whichever asked first. The page's route hands on the bytes and no kind: the type it answers is fixed, so nothing an agent linked decides a header. The table's test renders each case's text through the board's own components, `TaskMarkdown` for a body and `TaskWords` for a comment, given the case's records as `links` once M3 has built `linkOf`; in M2 it holds the first half alone (each path the writer gave, lexically normal, is among `linkPaths(text)`), and M3 adds the second. It asks nothing of a case in which the writer gave none (N6).

**Does not touch.** Any component, store or host of the renderer. The files' route, `file()` and `BoardFileSchema`. Main. The waker and the watch. `src/services/task-board/texts.ts`. The frame host.

**Proves.** Q.e's first half, Q.j, and Q.m at the model. Its tests pin:

- The digest recomputed over the copy is the provenance's; every example and fixture of the pin parses under the model; a snapshot whose task or comment carries `links` keeps them, and one entry that does not parse is left out with the board still read.
- `linkedKindOf` over the pin's fixture files answers each one's kind, the two new kinds among them, and agrees with the kind each fixture's record holds.
- `linked` answers a copy's pages in order from one run of the stand-in's `file`, shared with `file()`'s held copy of the same id; `gone` for an id the stand-in holds none of and for bytes past their kind's bound; an id that is not 64 hex starts nothing. An image's linked copy is also answered by `file()`, unchanged, and `file()` still answers `gone` for a text copy's id.
- Every board read and task read this service answers carries `links: true`; `readTakesLinks` is false for a `set` under `SET_LINKS` and for a read without the word.
- **The route** (J9): each of the page's checks refuses it as B7's M3 lists them for the files' route (no credential 401, another's Origin 403, the wrong method 405, the board off); its answer's `Content-Type` is `application/octet-stream` and it carries `Content-Disposition: attachment`, for a copy that is HTML, SVG, a PNG and text alike, whatever the request's `Accept`; `gone` is 404.
- **The hub's copy** (J11): `namedFiles` over a task with two files, a linked copy and a comment with one of each gives the files first and then the linked copies; a `links` entry that does not read is passed over and the read still answers; with the record's `set` under `SET_LINKS` it gives no linked copy; `open` of a linked text copy's id answers its bytes, through the real seam and for a copy of more than one page, with one choice of reader for the file and no call of `file()` for it; `open` of a linked picture's goes by `file()` as an attached one's; the projection's number is one more.
- **The table** (Q.e, first half): for every case of the pin's `examples/links.json`, each `links[].path`, made lexically normal, is in `linkPaths(text)`.
- The wire's test classes the change as additive, the cross-build suite passes with either side a build older, and a remote caller is refused the command.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page`. The Electron groups: `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`. **Landing B9a's head**: the same. **Review:** high.

### M3 — MAWS: a link opens its copy, the dialog, a placed picture, the copy beside the file; the pictures, the owner's look, the real door; the acceptance

**At its end.** On the local page a link an agent wrote to a report opens the board's copy of it in a dialog, drawn as Markdown, with the time it was copied; a link to a log opens as text, to a picture at full size, to a recording playing, and to a PDF as a download. In the app the same links open the files themselves, as today, each with a control beside it that opens the copy. A Markdown image in a body is drawn in place from its copy. A link with no copy is drawn as it was. The owner has seen pictures of all of it and what they asked to change is changed. The built page and the built app have each opened copies the installed plugin made, on the Mac runner, and the composite's A17 is seen on both.

**Touches.** `src/shared/task-board/link.ts`, `body.ts` and their tests; `src/shared/attached-files/host.ts`; `R/attached-files/CopyReader.tsx`, `index.ts` and their tests; `R/task-board/TaskLink.tsx`, `LinkedCopy.tsx` (new), `TaskMarkdown.tsx`, `TaskCard.tsx`, `body-ink.ts`, `host.ts`, `copy.ts`, `index.ts` and their tests; `R/task-board/links-table.test.tsx` (its second half); `apps/sheet-page/src/board/host.ts`, `store.ts` and their tests; `R/task-board-app/host.ts`, `TaskBoardPage.tsx`, `R/stores/task-board.ts` and their tests; `src/shared/task-board/reads.ts` and its test; `R/attached-files/AttachedFile.tsx`, `AttachedFileLink.tsx`, `FullSize.tsx` (the caption); `apps/sheet-page/e2e/board-drawn.spec.ts` (the page's cases and pictures); `e2e/lane-a.spec.ts` (the app's); the page's rig and the app's, each gaining this child's steps in its dry mode, and `test/support/board-live.ts` where a later set is listed; `apps/desk-web/src/task-board-import.test.tsx` if the components' props reach it; MAWS's `docs/tech-debt-tracker.md` for a limit accepted; this document's Progress and Outcomes.

**Interfaces.** Exposes §52. Consumes §51.

**Decisions.** N17, N21 to N25; K60 to K67. Whether a card draws linked copies comes from its read, as files do (B7's §35, "As built"): the board hands `TaskCard` what `cardOf` gave (N17). A copy's bytes are read on the press and held by the dialog alone. The Markdown of a copy is drawn with `live={false}` and a link component of its own, not `TaskLink`: a copy has no session, no files and no links of its own. If main refuses a renderer's download today, the app gives no `save`, K63's sentence stands there, and the composite's D9 already says so; no edit of main's is made for it. The pictures are of both surfaces, each wide and narrow: a body with a link that opens its copy and one with none; K61's control in the app; the reader with a Markdown report, with a log, and with K62's too-long sentence; a picture drawn in place from its copy; a recording's copy playing; K63 and K65; a comment whose link opens its copy. They are kept outside both repositories and handed to the composite's writer, who asks the owner; what the owner asks changed is changed where it lives and the pictures taken again, and B9b is not handed to the architect before the owner has said the pictures stand. The rigs' steps need no model and start from B7's and B8's support: each rig runs them in its dry mode against the plugin installed from this repository's `main` at M1's merge commit or later, and a run whose installed `sminos task list --json` gives no `set` of the links version or more stops at its first step.

**Does not touch.** The door, the service, the wire, the page server. The acts of a card, the tabs, the counts and the mark. An attached file's drawing and its row. `src/services/task-board/texts.ts` and the daemon's admission. The transcript's `Markdown`, `Link.tsx` and `sanitize.ts`. `apps/sheet-page/src/views/` and every other file of the page's holder.

**Proves.** Q.e's second half, Q.k to Q.n and A17. In the shared modules' tests: `linkedPath` for an href with a percent-escape, with each line suffix, and one `decodeURI` cannot read; `linkOf` for a path equal to a record's, for `./docs/a.md` against a record `docs/a.md` (none: the writer records what was written), for `alias/../report.md` and `report.md` each finding its own record, for two records of one last name, and for a path no record holds; `readBody` over a body whose image names an attached file, one whose image's source has a picture's copy, one whose source has a text copy (no mark), and one with both rules matching (the attached file wins), a linked copy in `unplaced` in none; a body with `before/view.png` and `after/view.png`, each with a picture's copy of other bytes, and one attached file the body does not place: two `linked` marks each with its own record, and the attached file still in `unplaced` and in the row. In the table's test, run once as the window draws (file links turned on) and once as the page does: for every link the writer gave in a case, the board's rendering of the text as a body and as a comment, given a record for each, offers that record's copy: a link or a chip whose path `linkOf` finds it by, or, for an image in a body with a picture's copy, a `linked` mark. For a case in which the writer gave none, no copy is offered, whatever links the card draws. In the browser suite over the stand-in, and in `e2e:lane-a` for the app:

- On the page a body's link that has a text copy is pressable; pressed, one request for the copy's bytes is made, the reader opens with the file's name, its size and when it was copied, and its text is the copy's. A Markdown copy is drawn as Markdown. Escape closes it and focus returns to the link. No request for a copy is made before a press.
- On the page a link with no copy is refused with "Opens in the MAWS app", as before.
- **A `file:` link on the page** (N25): `[r](file:///scratch/report.md)` in a body and in a comment, and the same as an image, each with a record for `/scratch/report.md`, opens the copy on the page as built, with no file link turned on; with no record the link is drawn as the page draws it today.
- **In the app** a link that has a copy opens the file itself on its own press (the host's `openPath`, with its line), and K61's control opens the copy in the reader; a relative link of a writer whose session is not here opens the copy on its own press and has no second control.
- A picture's copy opens at full size and a recording's plays, each through the files' road: the request is the files' own, and none is made to the linked one.
- A Markdown image in a body whose source has a picture's copy is drawn in place at K29's size; in a comment the same image is a chip that opens the copy. Two such images of one last name draw their own pictures. A picture's dialog says "Copied" and the time.
- A copy of another kind is saved: on the page a download of the link's last name begins and no navigation happens; a host with no `save` draws K63.
- **Nothing runs** (Q.l). A linked copy that is an HTML document with a script, and one that is an SVG with a script, each opens as its text in the reader; the board's document holds no element, attribute or script of either, no frame is made, and no request leaves for anything the copy names. A Markdown copy that holds an HTML block, an image by a path, an image of inline `data:` and a path link draws the block as text, each image as its alternative text with no `img` element made, and the link as text with K66's title; its web link opens through the host.
- A copy whose bytes the stand-in has removed draws K65. Text one byte past `COPY_SHOWN_MAX` draws K62's sentence and the download.
- **Both must give linked copies** (N17): with the stand-in playing the version before the links version over a store whose tasks carry `links`, every link is drawn as before this child and no request for a copy is made; with reads that carry the links version and no `links: true` (a daemon of before this child), the same, in the app store's unit tests. **A card kept across a reconnection** (N17), on the page and in the app: a card drawn from a read that gave copies, the connection dropped and made again to a service that gives none: no link of the card offers a copy, a reader that was open is closed, a placed picture asks for no bytes, and no request for a copy leaves.
- A link whose path names an attached file still opens that file, with a record for the same path present.

On the Mac runner, each rig's dry run, its steps Concrete Steps'.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page,e2e:desk-web`. The Electron group: `e2e:lane-a`. **Landing B9b's head**: hosted `static,unit,probes,e2e:sheet-page,e2e:desk-web`; `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`; and on the Mac runner, through CI-opt's gate tool, the dry runs of `e2e:board-live` and `e2e:board-app-live`, each green on the same head. **Review:** medium (Verification).

## Concrete Steps

A gate tests the committed head. Nothing here builds or runs MAWS on the owner's MacBook. The transcripts are what the milestones' tests pin; the executor corrects this section to what was built.

**M1, in this repository**, from a worktree's root.

    python3 -B sminos/tests/tasks-contract.gen.py            # writes sminos/types/tasks/ at the links version
    python3 -B sminos/tests/tasks-contract.gen.py --check    # tasks-contract: <n> cases, digest <sha256>
    scripts/bump-version.sh --plugin sminos <new-version>    # the next version above main's
    scripts/bump-version.sh --plugin task <new-version>
    scripts/bump-version.sh --since origin/main --plugin sminos
    scripts/bump-version.sh --since origin/main --plugin task
    ci-gate                                                  # GREEN <run-url>

**What M1's commands answer**, over a scratch `SMINOS_HOME` and a scratch `HOME`, from a directory that holds `docs/report.md` (text), `shots/console.png` (a PNG), a folder `build/`, and under the scratch home `.ssh/config`. A command marked `S` runs with a stand-in session id in its environment (`CLAUDE_CODE_SESSION_ID=5eed0000-0000-4000-8000-000000000001`); the others from a terminal that is no session. `body.md` holds `See [the report](docs/report.md#L3), [the build](build/), [gone](notes/gone.md), [the key](~/.ssh/config) and ![the console](shots/console.png).`

    S  sminos task assign --class needed --title "Read the report" --body-file body.md
                                             stdout:  t1 needed "Read the report"
                                             stderr:  linked: copied docs/report.md (<size>), shots/console.png (<size>)
                                                      linked: not copied, build/: it is a folder. Its link opens in the MAWS app only
                                                      linked: not copied, notes/gone.md: it could not be read (No such file or directory). Its link opens in the MAWS app only
                                                      linked: not copied, ~/.ssh/config: the board never copies from there. Its link opens in the MAWS app only
       sminos task show t1 --json            {"v":1,"set":<the links version>,…,"task":{…,"links":[{"path":"docs/report.md","id":"<64 hex>","kind":"text/plain","bytes":<n>,"at":"<time>"},{"path":"shots/console.png",…,"kind":"image/png",…}],…}}
       sminos task show t1                   … linked / docs/report.md  text/plain  <size>  copied <time>  <home>/tasks/files/<id>.linked / shots/console.png  image/png  …
       cmp docs/report.md <the path show printed for it>         no output: the copy is the bytes
       sminos task file <the report's id> | cmp - docs/report.md no output
       echo changed >> docs/report.md ; sminos task file <the report's id> | cmp - docs/report.md       differ: the copy is the file as it was
    S  sminos task comment t1 "the log: [run](docs/report.md)"   stdout: t1 comment 1      stderr: linked: copied docs/report.md (<size>)
       rm docs/report.md
    S  sminos task revise t1 --body-file body.md                 stdout: t1 revision 2
                                             stderr:  linked: copied shots/console.png (<size>)
                                                      linked: kept the copy of docs/report.md made <time>: the file could not be read now (No such file or directory)
                                                      … the three lines for build/, notes/gone.md and ~/.ssh/config as before
       sminos task comment t1 "see [x](docs/report.md)"          (no session) the human's comment: applied; no `linked:` line, no record
    S  sminos task done t1 --note "see [it](shots/console.png)"  stdout: t1 done           stderr: linked: a note carries no copy of shots/console.png: a file the human should open goes in a comment
       ls <home>/tasks/files/                three `.linked` files: the report as assigned, the report as changed, the picture

**The pin (M2)**, run from the root of the MAWS worktree the milestone is built in, after checking that it is that worktree (`git rev-parse --show-toplevel`, and the branch `task-board-b9`). `<doperpowers>` is a checkout of this repository that holds M1's merge commit, named in full; it is only read.

    rm -rf test/fixtures/task-board/set && mkdir -p test/fixtures/task-board/set
    git -C <doperpowers> archive <the commit> sminos/types/tasks | tar -x --strip-components=3 -C test/fixtures/task-board/set
    # <the commit>: M1's merge commit, or a later commit of main where the pin already holds a set newer than M1's (N16)
    # then PROVENANCE.md: the commit, the sminos version, the set's version and its digest, which pin.test.ts recomputes

**MAWS's gates**, from the worktree's root. The Electron groups run where the composite's writer says at dispatch: GitHub's hosted Macs, or CI-opt's mini asked of the writer first.

    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes,e2e:sheet-page                  # M2; the head of B9a
    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes,e2e:sheet-page,e2e:desk-web     # M3; the head of B9b
    scripts/ci-gate.sh "$PWD" --runner macos --lane hosted --gates e2e:lane-a,e2e:supervisor-daemon      # M2, M3; e2e:cross-build where the wire's minor moved

**What M2's service and route answer**, as their tests ask them, `P` the page's origin:

    linked(<a text copy's id>, 0, 1048576)                 { ok: true, kind: 'text/plain', bytes: <n>, content: <base64> }
    linked(<a picture's copy's id>, 0, 1048576)            { ok: true, kind: 'image/png', … }; file(<the same id>, …) answers it too
    linked(<an id the store holds none of>, …)             { ok: false, why: 'gone' }
    board() over a sminos of the links version             { ok: true, board: { …, set: <the links version>, tasks: [{ …, links: [{ … }] }] }, links: true, … }
    GET P/api/tasks/links/<id>  (the credential)           200, the bytes; Content-Type: application/octet-stream; Content-Disposition: attachment
    GET P/api/tasks/links/<id>  (no credential)            401

**M3, on the Mac runner**, with the tree built from B9b's head. Two dry runs, launched as B8's were, through CI-opt's gate tool with `--evidence`: the page's (`--gates e2e:board-live --e2e-script e2e:board-live --e2e-env 'BOARD_LIVE_DRY=1'`) and the app's (the group `e2e:board-app-live` in its dry mode). In each, the daemon is the rig's private `mawsd` over its scratch homes with the installed plugin's `sminos`, `S` is the session id the rig made a member of the scratch project, and the rig's shell runs each command as `S` from a scratch directory it wrote: `docs/report.md` (Markdown, with a heading on its third line), `run.log`, `shots/console.png`, `clip.webm` (the app: `clip.mp4`), `paper.pdf`, a folder `build/`, and under the rig's scratch `HOME` a file `.ssh/config` and, in the directory, a file `.env`. Each step asserts what the store, the command and the surface show, and leaves one picture or text file as evidence.

On each surface, the page and then the app. In the app `S` is an app session the rig holds, the scratch directory is that session's working folder, and what the app's own viewer shows is read from the viewer's tab (its file, its line, its text): the rig's seam for openings logs a web link's and no file's.

1. The installed set passes the rig's guard, and the scratch's `sminos task list --json` carries a `set` of the links version or more. As `S`, one command assigns a needed task whose body links `docs/report.md#L3`, `notes/gone.md`, `build/`, `~/.ssh/config` and `.env`, and writes `![the console](shots/console.png)`. Its standard output is the id's line alone; its standard error holds the `copied` line naming the report and the picture, one line each for the missing file and the folder, and two saying that the board never copies from there. `sminos task show` prints both copies' paths, and each file there is byte for byte its source; `sminos task show --json` gives the task two records.
2. The rig appends a line to `docs/report.md`.
3. The card: the picture is drawn in the body where its image stands. On the page the report's link is pressed: the reader opens with the report drawn as Markdown, its heading a heading, without the appended line, and "Copied" with the assign's time. The links to the missing file, the folder, the key and `.env` are refused, their titles "Opens in the MAWS app". In the app the report's link is pressed: the viewer's tab shows `docs/report.md` at line 3, with the appended line in it; K61's control is pressed: the reader opens as on the page, without that line.
4. As `S`, a comment links the recording by its absolute path and `paper.pdf`: its standard error names both copies. On the page the recording's link plays the copy; the PDF's link is pressed and one download of `paper.pdf` begins, with no navigation. In the app each link opens the file itself and the control beside the recording's plays the copy.
5. The rig deletes `docs/report.md`. As `S`, `sminos task revise` with the same body: its standard error says the report's copy was kept; on the page the report's link still opens the copy.
6. In the app alone: a task assigned from the rig's shell as a second session, `S2`, a member of the scratch project that is no session of the app's, so that the app's host says its writer is not here. Its body links `run.log` by a relative path: the link's own press opens the copy in the reader, and no control stands beside it.
7. **The sweep, with something to remove.** As `S`, the first task's body is revised to one that no longer links the picture, so that the picture's copy is named by nothing, while the report's is still named. The rig sets the modification time of every `.linked` copy back by two days and runs the tasks' hourly duty once, as the daemon runs it, from the installed plugin: the picture's copy is gone, and the report's, the recording's and the PDF's are there. (That a task removed after its 30 days takes its copies, and that an older daemon removes none, are M1's tests'.)
8. **An older sminos over this store, on a card kept open.** With the first task's card open and its links offering copies, the rig restarts its `mawsd` with the command it is to run set to the sminos of the commit before M1's merge (N16), taken by `git archive`, over the same scratch home. Once the surface has read again: the board lists the tasks, every link of the open card and of every other is drawn as before this child, and no request for a copy is made. The rig then restores the released command.
9. The pictures of M3's Decisions.

## Outcomes & Retrospective

(2026-12-07, when B9b landed as MAWS `17da84a8d`.)

**Where a link an agent writes now opens.** When an agent links a file in a task's body, or in a comment, the board keeps a copy of that file as it was when the words were written. The sminos command that wrote them says what it copied and what it did not copy, and why.
- **In a browser** (the local page today, the hosted site once tasks sync there), pressing the link opens the copy over the board:
  - a Markdown report opens drawn as Markdown;
  - a log opens as text;
  - a picture opens at full size, and a recording plays;
  - anything else downloads.
- **In the app**, the link still opens the file itself, and a small control after it opens the copy as it was.
- **A picture or recording written into a body** is drawn in place from its copy.
- **The owner's look** (t79) kept every word and picture as photographed.

**What a copy is, and is not.** A copy is the file's bytes, named by their hash, kept beside the board's attached files and copied to the hub with them.
- The bytes decide how a copy opens; the record only proposes.
- A copy's contents are inert. HTML is shown as text, fences as code, and images as their words. Its file and mail links are refused, and its web links open through the host. Nothing in a copy becomes a frame or a navigated address.
- A copy is never made from the places that hold credentials or that macOS protects.
- A link that could not be copied opens in the app only, as before this child.

**What remains.**
- HTML and PDF copies are not drawn; they are saved. Drawing them in a sealed frame is the composite's Deferred list's.
- B7's files route serves any held file by id without checking that a listed task names it. This predates B9 and is logged in MAWS's tech-debt tracker.
- Recorded and not fixed:
  - M1: `count` after more than the count's worth of failed publishes;
  - B9a: `board.test.ts` past 1,000 lines, and the route's two-snapshot open/closed read.
- No gate calls a model, so whether agents, given the one definition, write links differently is not seen (Verification).

**What was learned.**
- **Two readers of one text.** The writer (Python, at write) and the card (remark, at draw) both read links. Holding them together through one table of cases (`examples/links.json`), checked from both sides, caught every disagreement before release. The rule that settled each one was that where the card might draw something else, the writer copies nothing.
- **A record proposes; bytes decide.** Each review round of M3 found another place where the record's kind was trusted: the dialog chosen, the cache, a placed picture. The finished rule is that bytes decide everywhere a copy is drawn.
- **Live proofs need a change to observe.** A reconnect check that waits for a log line or an HTTP 200 passes on a stale page. The proof that held was a change made while the card was away, required on the same card afterwards.
- **Rigs run in parallel with the look.** Sending the mini pair while the owner read the pictures found nothing to fix this time, and cost no wait.

## For the composite's writer

Each entry is a sentence of the composite this child's work makes false or incomplete, with the replacement proposed. The composite was written with this document, so what stands here is what a milestone has yet to produce, what the owner has yet to see, and what other documents the composite's writer holds need of this child.

1. **X1, "which gives 10, 11 and 12".** Proposed, when M1 merges: the pull request, the sminos and `task` versions, the set's number as it fell and its digest, in X1 and in the Tracking Map's row for B1's set.
2. **B9's Status and the Tracking Map's row**, at each landing: M1's pull request; MAWS's B9a and B9b.
3. **B9's Edges, "the consent of the holders"**: each of J9 to J11 as answered, and any that came back in another form, with what it changed in D8 or D9 (a no to J9 leaves the local page opening a picture's and a recording's copy alone, which is less than R52 and the owner's to accept).
4. **D8, K61's control and K62's reader.** Both are this document's, to be seen by the owner in M3's pictures. Proposed, after the look: D8 says what the owner kept. The owner kept both as pictured (t79, "all good", no changes).
5. **D9, "In the app a copy that is neither a picture, a video nor text may not be saved".** As found at M3: main has no `will-download` on the window's session, so a renderer's download of an object URL reaches it and the app saves a copy as the page does (§52's "As built"). Proposed: the sentence is removed, and K63's sentence stays a host's without `save`, which neither surface is.
6. **For the hosted store's document** (B4; the same writer). Three things its children need of this child, none of which changes its design. H3's tasks kind sends a task's linked copies with its files, by J11, and its projection number moves. H7's host gives the components a `linked` that fetches a copy from the hub, which answers it as plain bytes, an attachment, under its sandbox policy; the components judge the kind from the bytes and draw it themselves, so the hub's inline types need no eighth. And a linked copy counts toward a record's 64 files, after its attached ones, so a task with many files and links sends its files first and counts the rest in `more`.
7. **For B10's document.** Its M1 and this child's edit the readers and the generator; whichever merges second rebases on the other's set and takes the next number (N16). As fell: B10's M1 merged first with version 10; this child's M1 is version 11 on it.
9. **D3's never-copied places** grew at M1 by the composite's writer's yes ("no credential becomes board content"): §48's "As built" lists them, with macOS privacy asked before any lookup (its own line, `protected`). Proposed: D3 names the rule and points at §48.
8. **For Fleet View's FV6.** The app's Tasks place mounts the board's components as they stand, so a link's copy, its control and the reader come with them, through the host the place gives.

**Decisions a reviewer is likely to raise, each with its reason here so it is not raised twice.**

- *Why the words are not rewritten to point at the copy*: the composite's "Since the approval", first B9 entry.
- *Why the writer does not port MAWS's scan* (N2, N6): the standard library has no URL parser of the kind the card's last step is, and the table holds the two readings together where they overlap; what the writer passes over opens as it does today.
- *Why a linked picture is not stored as an attached one* (N9): an installed sminos's hourly duty removes it within a day.
- *Why a paragraph with a backslash is passed over whole* (N4): an escape can unmake any bracket of a link, and the writer that guessed wrong would copy a file the card draws as text.
- *Why the card does not normalize a path before it looks for its copy* (N21): `alias/../x` and `x` are different files where `alias` is a link, and a plain destination reaches the card unchanged.
- *Why a failure to copy does not refuse the command* (the composite's D2): a link is a sentence of the body, and the owner's answer says such a link stays app-only.
- *Why no content is scanned for secrets* (N12): sminos has no detector, and a place and a name are what a mistake looks like; the composite's D9 says what is not caught.
- *Why HTML and PDF copies are not drawn* (N23; the composite's "Since the approval"): a document an agent linked, rendered under the board's origin, holds the surface's powers; drawing one in a sealed frame is the Deferred list's.
