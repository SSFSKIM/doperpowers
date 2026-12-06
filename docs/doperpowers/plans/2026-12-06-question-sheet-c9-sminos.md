# Question sheet, C9 — a video on a question, HTML in an option's preview: the sminos side (2026-12-06)

> **Composite:** `docs/doperpowers/specs/2026-11-23-question-sheet-design.md` in the MAWS repository, child **C9** (A video on a question, HTML in an option's preview). **Parent pin:** MAWS master `8cc53e0a4141f5434793128f2f0dda7f6dcd704f`, where the composite's SHA-256 is `dce55649f1c001ddacdd0062e85560a68e39bd841ce6c6839979f95d51cc49c8`. **Ticket:** none yet (the composite's C9 says "to come"). The child's section in the composite ("### C9: A video on a question, HTML in an option's preview") is its spec. Its design is the composite's §1 ("What C9 adds"), §2.3 ("A video" and its four rules, binding), §5.3 and §5.5, §8 ("Files and HTML on a card"), §8.2, §8.4, Acceptance 21 and the entries of X1, X5 and X7 that name C9. This document carries the constraints, the decisions the composite left to this child, the interfaces and the milestones of the sminos side, and nothing of the design.
>
> **Paid live runs: one, estimated at US$0.05.** M3 runs one new case of the live check (`sminos/tests/mods/live-sheet-check.py --case video`) on a real engine with Haiku. With the MAWS side's live rig (estimated US$0.15) the child's live runs are estimated at **US$0.20 in all, and the cap asked of the owner is US$0.50** (V16). Nothing paid runs before the cap is given. M0's probe runs a real engine against a scripted model and spends nothing.
>
> **Two documents, two repositories.** This one is doperpowers': the capture of a video, its copy in the record, the option's marker, `show`'s print, the tool's field descriptions, the set at version 5 and the release. The MAWS side (`docs/doperpowers/plans/2026-12-06-question-sheet-c9.md` in MAWS, branch `question-sheet-c9`) pins the released set and draws. A path that begins `src/`, `apps/`, `e2e/`, `test/`, `spikes/` or `scripts/ci-gate.sh` is MAWS's; every other path is this repository's. "The order the two land in" is at the end of Concrete Steps.
>
> **Written against:** doperpowers `origin/main` at `377e897ce` (sminos 1.90.0; the set at version 4, digest `70170b29…6994`) and MAWS master at `8cc53e0a4`. Every fact below about what exists was read there and names its file and symbol.
>
> **Read before M0:** the composite's §2.3 whole; `spikes/protocol-probe/findings-qsheet-c0.txt`, its "Method" and "P3"; `spikes/protocol-probe/scenarios/pass3/qsheet-c0.mjs`, `qsheet-c0-terminal.mjs` and the two mods under `qsheet-c0-mods/`. **Before M1:** `sminos/types/sheet/README.md`; `sminos/CLAUDE.md` and `sminos/skills/sminos/scripts/CLAUDE.md`; the opening comments of `sminos/skills/sminos/scripts/sminos_sheet.py` and `sminos_sheet_step.py`, and `_capture`, `_normalize`, `_step_locked`, `_sweep`, `_write_file`, `_open_regular`, `model` and `text` in the first, `entry_problem`, `entry_shape_error`, `capture_error`, `reference`, `question_of` and `apply` in the second; `kind_of`, `read_source` and `VIDEO_MAX` in `sminos_task_files.py`; the head of `sminos/tests/sheet-contract.gen.py`; `FIELD_DESCRIPTIONS`, `INPUT_SCHEMA`, `check` and `entryProblem` in `sminos/hooks/mods/sheet-model.tsx`; `tests/output-styles/question_sheet.py`. **Before M2:** `sminos/hooks/mods/CLAUDE.md`; `capture`, `askCall` and `portOf` in `sminos/hooks/mods/sheet.tsx`; `capturedOf`, `checkRefusal` and `readInput` in `sheet-model.tsx`; `pinned` in `sminos/tests/test-older-cli.sh`.

After this child an agent can put a screen recording on a question. It names the file among the question's `references`, as it names any file, and the sheet keeps the recording whole, so the human sees what the agent saw even after the file is gone. An agent can also give an option a rendered mockup: it marks the option's `preview` as HTML, and the preview is then one HTML document that a surface runs in a sealed frame. Today a video reference is refused, because Read opens no video, and a preview of 8,001 characters is refused whatever it holds.

A video is copied only where a Read of its path would have been let through to the file, and only where its bytes are a video's. A file that carries a video's name and holds something else is never copied raw.

Nothing in use changes. A reference to a text or to an image is captured byte for byte as before. A sheet with no video and no HTML reads, draws and delivers as it does today, under a sminos or a MAWS of the version before. The model is told nothing new about a question it asked: the envelope and the start context are unchanged (V13).

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite; the clauses that are this side's are cut under "The acceptance, by clause".

## Progress

- [x] (2026-12-06) This document written against doperpowers `377e897ce` and MAWS `8cc53e0a4`. Three HTML mockups measured for V10 (MAWS, `test/fixtures/sheet/html-previews/`).
- [ ] The buildability review of this document and of the MAWS side's (Verification).
- [ ] The composite's writer rules the last section's entries; those marked *before M1* hold M1.
- [ ] The owner's cap for the live runs (V16).
- [ ] M0 — the probe: what a Read call answers for a video, in what order, and what a compaction carries afterwards.
- [ ] M1 — sminos: the copy's command, the step, the option's marker, `show`, the tool's input and its descriptions; the set at version 5.
- [ ] M2 — sminos: the module captures a video; the earlier copy beside this version; what the plugin says of itself.
- [ ] M3 — the live case, the pull request, MAWS's rehearsal on its head, the branch review, the release.

## Words this document adds

- **The module, the step, the command.** `sminos/hooks/mods/sheet.tsx`, which runs inside the engine's process and holds the tool; `sminos sheet step` (`_step_locked` in `sminos_sheet.py`, `apply` in `sminos_sheet_step.py`), the record's one writer; `sminos`, the plugin's command, which the module starts as a process (`port.run`).
- **The set.** `sminos/types/sheet/`, the published contract MAWS pins as `test/fixtures/sheet/set/`.
- **This version, earlier.** This version is the set's version 5 and the sminos that publishes it. An *earlier* step, module or reader is one of before it.
- **The earlier copy.** sminos 1.90.0 as committed at `377e897ce`, extracted in a test by `git archive` as `pinned` does in `sminos/tests/test-older-cli.sh`.
- **A decision.** One answer the engine gives about a Read of a path: the check's (`$.tool.check`, which runs the other plugins' `tool.check` hooks and the settings' rules), and each thing that runs only for a call (`$.tool.call`: the other plugins' `tool.call` hooks, a settings PreToolUse hook on Read, Read's own validation).
- **The video route.** What the module does with a reference once Read itself has refused the file as one it cannot read: §S3's steps 4 to 7.
- **The copy.** The command's read of a video file into the call's staging (§S2), and the step's move of it into the record (§S4).
- **The marker.** An option's member `previewFormat` (V9).
- **The second Mac.** A Mac that is not the owner's laptop, where anything that starts an engine runs, under the host alias the dispatch brief names.

## Verification

- This document and the MAWS side's: one adversarial review of the two execution sections' buildability with nothing but the documents and the code (`doperpowers:adversarial-reviewer`), run by the composite's holder before M0 is dispatched. Its lens for this document: whether any ordering of the decisions, a link and the copy keeps a byte of a file that a Read of its path would not have been let through to; and whether M0's two verdicts are told apart by what the probe can observe.
- Each milestone: the task review of doperpowers:subagent-driven-execution at its boundary. M1 is reviewed before M2 starts (M2's module orders M1's command and step).
- **The branch** (M1 and M2, one pull request): doperpowers:review-code at **high**. A fault here copies a file that a guard denied into a record, and from H4 to the hub. The lens: every path from an agent's `references` entry to a byte under `sheet/`, and whether each is gated by both decisions of both paths (V3), by the identity check and by the signature of the bytes actually read; whether a refusal at any point leaves a byte under `sheet/`; whether the bound holds across two calls in flight; and whether a reference to a text or to an image goes through one line of code that it did not go through before.
- A fix made after the branch review is reviewed at the same rung, once, narrowly.
- The live case (M3) is the one thing only a running engine with a real model shows: a model, told what `references` takes, names a recording, and the real guards of the second Mac decide.

## Constraints on every milestone

**Before the first command, in every brief made from this document.** The machine an executor works on is kept clean, and a brief says so in its first lines, above the task: nothing is installed there, nothing is built there, and no test runner, Electron app, daemon, engine or `claude plugin test` is started there (the owner's rule). doperpowers' gates run through its ci-kit (`ci-gate` from the worktree, on the pushed head; a throwaway commit for RED). MAWS's run through `scripts/ci-gate.sh <worktree> --gates static,unit,probes` from MAWS's main checkout. The set's generator (`sminos/tests/sheet-contract.gen.py`, write and `--check`) and the vectors' (`sminos/tests/sheet-vectors.gen.py`) write files and start nothing; they are run in place with `python3 -I` only on the dispatcher's allowance, as C10's were, and on CI otherwise. Anything that starts an engine (M0's probe, M3's live case) goes to the second Mac.

**Paid runs.** M3's live case is the only one. It is not run before the owner's cap (V16), and its guard stops it at the cap.

**Binding inheritance.**

- §2.3, "A video": a video is captured outside Read, under every decision a Read of its path would get, and its four rules. *Every decision a Read call would get*; *the file the decision was for* (the path as written and the path resolved, both; no link followed at the copy; device and inode matched); *by its bytes, and those bytes kept* (one bounded snapshot, judged and kept); *a bound on the whole* (the record's video bytes, kept and in flight, together). Whatever cannot be established refuses the entry, and nothing of the file is left in the record.
- §2.3's capture of everything else: through the engine's own Read, check first and the call only on allow. This child changes no line of it.
- §8's "HTML runs only in an option's preview, and only in a frame": sminos stores the marker and never reads Markdown for HTML.
- X1's additive representation: a reader of an earlier build reads and answers a sheet that holds a video or a marked option. X7: the first line's grammar does not change.
- §3's one writer: every change to `state.json`, and every file put under or taken from `refs/`, is a step under the record's lock.
- The engine is unmodified (MAWS's charter, D-1). What this child claims of the engine is M0's verdict and nothing else.
- Nothing in use changes. Each milestone's "Proves" says which existing suites show it.

**The repositories' rules.**

- **Both repositories are public.** No file, test, fixture, document or commit message carries a path under a person's home, a machine's name, an account, a hostname or a socket path. Fixtures use invented paths (`/Users/me/…`) and invented ids.
- doperpowers (`sminos/CLAUDE.md` and the two beside it): every file of `sminos/types/sheet/` is written by `sminos/tests/sheet-contract.gen.py` and checked byte for byte; the plugin's version rises once for the pull request (`scripts/bump-version.sh --plugin sminos`; the `version-bump` gate); an id, name or key read from a file or a line is checked whole (`fullmatch`). Work in the worktree `.claude/worktrees/question-sheet-c9`, branch `question-sheet-c9`, which holds this document.
- M0's files are MAWS's (`spikes/protocol-probe/`), committed on MAWS's branch `question-sheet-c9`; they land with MAWS's first pull request.

**Edges.**

- *The Task Board's B7* has landed whole in MAWS (#1039, #1065, #1068), and its sminos half is on `main` here: `sminos_task_files.py` holds the kinds' table this child reads (`kind_of`, `VIDEO_MAX`). The edge the composite names is met.
- *The set's number.* `main` holds the set at version 4 and no open pull request raises it, so this child's version is **5**, cut from 4. If another child publishes first, M1 takes the next number and restates its mixes (X1).
- *The plugin's version.* sminos is at 1.90.0. Other work moves it: whichever lands second merges `main` and takes the next number.
- *The hosted store's H4* takes a video only once this child has landed (the store design, H4's edges). Nothing here waits for it, and nothing here sends a byte to the hub.

**Facts of the code at the pins.**

- **A capture is two calls and a stat.** `capture` (`sheet.tsx`) asks `port.check` (`$.tool.check({tool: 'Read', input})`), refuses unless it answers `allow` (`checkRefusal`), then `port.readFile` (`$.tool.call`), reads the answer with `capturedOf`, and takes `abs`, `size` and `mtimeMs` from `port.stat` (`$.fs.stat(path, {resolve: true})`, whose `realPath` is the only resolving the module does). Confinement to the working directories is the check's alone: a path outside them answers `ask`, which is refused.
- **`capturedOf` keeps a text or an image and refuses the rest.** A guard's denial arrives as `deny`; a failed Read as `isError: true` with its text; anything else is `Read returned a <type> result, which the sheet does not keep`.
- **The module writes text, at most 4 MiB a file.** `port.write` is `$.fs.write(path, text)`; `STAGED_MAX` is that bound, applied to an image's base64. The module has no binary write and no delete. It starts the command with `port.run` (`$.process.run`, `STEP_TIMEOUT_MS` = 20 s, at most 4 MiB of the child's output).
- **A call is staged, then ordered.** `askCall` runs a call's entries in order and an entry's references in order, stops an entry at its first refused reference, and stages only an entry none of whose references was refused: each body as `<staging>/<callId>/ref-<n>-<m>`, the entry as `entry-<n>.json`, and `call.json` last. The staging is `sheet/.staging/<session>/`, under the sheet's directory.
- **The step reads the staging under the record's lock.** `_normalize` reads `call.json`, `_capture` reads each staged body whole into memory, `capture_error` admits the kinds `text` and `image`, `reference` names a body by its SHA-256 and hands it back in `writes`, and `_step_locked` writes each through `_write_file` (a temporary file, synced, replaced into place) before it replaces `state.json`. `apply` reads no file.
- **Nothing removes a body.** A file under `refs/` stays for the record's life. `_sweep` removes `.tmp-` files in the record and staged files older than a day (`STAGED_AGE_S`).
- **The step keeps an option by a list of four names.** `entry_shape_error` refuses an option with a member outside `label`, `description`, `preview`, `recommended`, and `question_of` copies those four. The module's `check` walker denies the whole call for any member the schema does not list.
- **The bounds are the schema's, inline.** `preview` and `context` carry `maxLength: 8000` in `INPUT_SCHEMA`, counted in code points by `check`; a call that fails the schema is denied whole. `entryProblem` holds the rules that refuse one entry alone.
- **The set's schemas are closed, and MAWS's reader is not.** `state.schema.json` and `show.schema.json` state a stored reference as one of two closed shapes (`kind` `text` or `image`) and an option as a closed object. To MAWS a stored reference is a discriminated union of the same two kinds inside loose objects (`StoredReferenceSchema` in `src/shared/sheet/model.ts`): a third kind fails the whole record (`UNREADABLE.schema`), and a member it does not know on a question or an option is taken.
- **The digest's value names four members of an option and seven of a reference.** `bound_value` (`sminos_sheet.py`) and `boundQuestion` (`src/shared/sheet/bind.ts`) project an option as `label`, `description`, `preview`, `recommended` and a reference as `sha256`, `path`, `kind`, `lines`, `startLine`, `numLines`, `mediaType`. A new member of an option or of a question is outside it.
- **`show` prints no preview and no kind.** `text` prints an option as its place, its label and `(recommended)`, and a reference as `file: <path>[:a-b]` with `(changed since asked)`. `model` (`--json`) copies the stored question whole and adds `changed` to each reference.
- **What the model is told of a question it asked names no preview and no reference.** `answer_line` composes an envelope's line from the picked labels and the human's text; `question_line` composes a start context's from the id, the revision, the asker, the header, the question and the option labels.
- **C1's stub is held to the module in a gate, and its own suite is not.** `sminos/tests/mods/test-sheet-step.sh` (the `sminos-mods` gate) holds `INPUT_SCHEMA` equal to the set's `tool-input.schema.json` and each field description equal to the stub's (`FIELD_DESCRIPTIONS` in `tests/output-styles/question_sheet.py`). `tests/output-styles/test-question-sheet-logic.py` runs in no gate.
- **What C0's P3 showed** (engine 2.1.331; `findings-qsheet-c0.txt`): the check runs the other plugins' `tool.check` hooks and the settings' deny rules; the call runs them again, the other plugins' `tool.call` hooks and a settings PreToolUse hook on Read, which never runs for a check; a plugin's Read enters the session's read state, and a compaction attaches what it read to the model's context. Nothing in either repository records what Read answers for a video.

## Decisions settled at authoring

**V1 · The route starts from a real Read call, and M0 decides whether it stands.** The composite's first rule starts, as advice, from this: make the real Read call, and copy only when the call's sole refusal is Read's own refusal of a file it cannot read, reached after every decision that runs only for a call. Whether the engine runs those decisions before Read refuses, and whether Read's refusal can be told from a guard's, is not recorded anywhere, so nothing of the capture is built before M0 has seen it. M0 has two verdicts, by §S9's criteria:

- **A, the route stands.** For each of the three types, every decider installed for the probe is seen to have run for the call before Read's own refusal, a denial by any of them is what the call answers, Read's own refusal is told from each of them by its shape, and a compaction afterwards attaches nothing of the file. M1 and M2 build §S3 as written.
- **B, it does not.** Any one of those fails. Then no Read call can carry the decisions that run only for a call, and the first rule's letter ("where C9's plan cannot establish on the pinned engine that every pre-call decision was honored, a video is refused") refuses every video on this engine. That defeats the owner's ruling, so the work stops there and returns to the composite's writer with the probe's findings and entry 1 of the last section, which proposes the reading to rule on. M1's capture of a video waits for the ruling. The marker's half (V9, V10) does not, and may be built meanwhile; the set is still published once, with what the ruling leaves in it.

  The author's reading of the engine, from memory and not verified on today's build, is that Read refuses a file by its extension while it validates its input, ahead of the hooks and the permission check. If that holds, the verdict is B. M0 is what decides, not this sentence.

A route that asks the check alone was weighed and lost in the composite (P3: a settings PreToolUse hook never runs for a check). A route that reads the settings' files to learn whether any hook on Read exists was weighed and lost here: a module cannot list every source of a hook (managed settings, another plugin's hooks, one added while the session runs), so "none exists" cannot be established either.

**V2 · What sends a reference down the video route is Read's own refusal, and on that route the bytes decide.** The input has no marker for a video and the module reads no extension. A reference goes through Read as every reference does. Where Read answers a text or an image, it is captured as today, whatever the file is called and whatever it holds: a recording under a name Read reads as text is kept as Read gave it, or refused by Read's own bound. Where Read itself refuses the file as one it cannot read (the exact answer is M0's to record), the reference is a video candidate, and the command then judges the bytes it read: a video's signature keeps it, anything else is refused with Read's own reason. So a name can decide that a file is *not* copied (Read read it) and never that it *is*: a `.env` renamed `demo.mp4` is refused by Read as a binary file and then refused by its bytes.

**V3 · Both paths get both decisions, and a video takes no range.** For a video candidate the module resolves the path (`port.stat`'s `realPath`). Where the resolved path differs from the path as written, the check and the call are made again for the resolved path: the check must answer `allow`, which is also what confines it to the working directories, and the call must end in the same refusal of Read's own. Where it does not, because a guard denies the resolved path or because Read reads the resolved file as text, the entry is refused. A reference to a video that names `lines` is refused: a range has no meaning for a recording.

**V4 · The copy is the command's, once an entry, all of an entry's videos or none.** The module cannot write bytes or delete a file (Facts), and a video is up to 64 MiB. So a new hidden verb, `sminos sheet video` (§S2), does the copy. It is ordered once for an entry, after every reference of that entry has passed its decisions, with the entry's video candidates together, and it stages all of them or leaves nothing: a second video that fails its signature takes the first out of the staging with it. One call an entry and not one a video, because a refusal must leave nothing under `sheet/` (the staging is under it), and the module has no way to take a staged file back.

**V5 · A video is kept in a member of its own, `videos`, and never in `references`.** X1 binds that an earlier reader still reads the sheet. To MAWS at every earlier pin a reference of a third kind fails the whole record (Facts), so a video in `references` would blank a sheet for one recording. A question is a loose object to that reader, so a member beside `references` passes it. Three more things follow from the same choice and are why it is this one and not a `kind: "image"` with a video's media type, which was weighed and lost. No entrance of an earlier MAWS can serve a video's body, since each resolves a hash against `references` alone. The digest of a question is the same with its video as without (Facts), so an earlier phone's Send is not refused for a digest that does not meet. And a record no video touched is byte for byte what version 4 writes. A video carries its `place` among the entry's references as written, from 1, so a reader lays the two lists out as the agent ordered them.

**V6 · A video's bytes are staged once and moved, never held in memory by the step.** The command writes the snapshot it read to a file in the call's staging and syncs it. The step, under the record's lock, reads that file through (its length, its SHA-256, its first bytes' signature against the capture's claims) and moves it to `refs/<sha256>` by a rename, before it replaces `state.json`. `refs/` and the staging are under one `sheet/` directory, so the rename is within one filesystem; a step that finds it is not refuses the entry and says so. `apply` still reads no file: it is handed the capture's facts and answers a move (§S4). Reading 64 MiB into the step's memory for each of up to eight references was the alternative; the rename also makes a video already under that name whole again without comparing it.

**V7 · A record's videos are bounded at 256 MiB together, counted once a distinct hash, judged twice.** `VIDEOS_MAX = 256 * 2**20`, beside `VIDEO_MAX` (64 MiB a file, B7's and the hub's bound for one). It is four recordings at the bound for one file and dozens of ordinary ones; it is an eighth of what B7 allows a whole machine's board, because a record is one session's and every byte of it is also the hub's under R26. What is counted is the videos the record's open questions name, with the videos staged by calls in flight (§S2), each distinct SHA-256 once, so a revise that names the same recording again costs nothing. The command judges it under the record's lock before it puts a staged file in place, so two calls in flight cannot both pass; the step judges it again as it applies, because the step is the record's writer and a staged file can outlive the count (below). An entry that would pass the bound is refused alone.

**V8 · A video's bytes leave when no open question names them.** A body under `refs/` stays for the record's life today (Facts), which a bound on the whole cannot live with. A surface serves a reference's body only for an open question, so once a question is answered, dismissed, withdrawn or revised without the recording, nothing can ask for those bytes again. The step that leaves no open question naming a hash removes `refs/<hash>` after it has replaced `state.json` (§S4), and a start removes any video under `refs/` that no open question names, which is what a step that died between the two leaves. A text's and an image's body stay as today. This is also the hub's rule for the same bytes (the store design, section 7: served through their question while it is on the sheet).

  *In flight* is bounded in time too: a staged video older than `VIDEO_FLIGHT_S` (600 s; a call lasts seconds, a step at most 20) is a dead call's, is not counted, and is removed by the next step's sweep. A step that then finds its own staged video gone refuses that entry with "call again".

**V9 · The marker is `previewFormat`, which takes `"markdown"` or `"html"`.** An option says how its `preview` is read by a member that names the format. The composite's writer ruled a member of the option's own and left its name. A name that says what it describes, with the default spelled as a value, is chosen over a bare flag (`html: true`) for the model's sake: the schema is what the model reads, and a model that writes the default out must not have its whole call denied for it. The record keeps the member only where it is `"html"`, so a record no HTML touched is byte for byte version 4's, and a reader has one test (`previewFormat == "html"`). A marker with no `preview` is refused for that entry alone. Markdown is never read for HTML, in sminos or anywhere: the marker is the one way.

**V10 · A preview marked HTML is at most 20,000 characters; a Markdown preview keeps its 8,000.** Three mockups were written for this document as an agent writes them to compare directions for an interface, each one whole document with its style and its script inline, none trimmed and none padded, and measured (MAWS, `test/fixtures/sheet/html-previews/`):

  | mockup | what it is | characters | UTF-8 bytes | as a JSON string |
  |---|---|---|---|---|
  | `settings-tabs.html` | settings as tabs and cards, saving as it goes | 7,341 | 7,343 | 7,515 |
  | `settings-sidebar.html` | the same settings behind a sidebar, with Save and Discard | 9,222 | 9,222 | 9,477 |
  | `usage-dashboard.html` | tiles, a bar chart drawn by script, a sortable table | 11,341 | 11,345 | 11,641 |

  Two of the three are past 8,000, so today's bound refuses real mockups. All three are under 20,000 with at least 43% to spare. So B7's figure for a task's body fits, and an agent learns one figure for both surfaces. It also holds from above. A frame's document is at most 256 KiB (`SEALED_DOCUMENT_MAX`), and 20,000 characters are at most 80 KB. An entry is one staged file of at most 4 MiB, and twelve options at the bound are under 1 MB of it. And a question whose twelve options each carry a preview at the bound, in ASCII, encodes to about 270 KB, under a page of MAWS's remote view (512 KiB less 4 KiB) and under the hub's record (512 KiB); at 40,000 it would not, so 20,000 is also the largest round figure that keeps a full question whole on every surface. A question heavy in other scripts can still pass those two and arrives as a stub there, as any oversized item does.

  The schema's `preview` rises to `maxLength: 20000`, and the 8,000 for a Markdown preview becomes a rule of the entry (`entryProblem`), which refuses that entry alone and says why. Stating it in the schema would take a `oneOf` of two option shapes, whose failure the model reads as a denial of its whole call with no sentence that names the bound. One behaviour moves with it and is accepted: a Markdown preview of 8,001 to 20,000 characters was a denial of the whole call and is now a refusal of its entry alone, with the reason, while the call's other entries apply.

**V11 · `show` says what a thing is and prints none of it.** The human print gains two marks and nothing else: an option whose preview is HTML ends `  (HTML preview)`, after `(recommended)` where it has both, and a video prints as `  video: <path>` in its place among the `file:` lines, with `(changed since asked)` as a file has. `--json` carries the stored question as it is, `previewFormat` and `videos` among it, with `changed` on each video as on each reference. Videos are not folded into `references` there, for V5's reason: `show.*.json` is what a reader's model is held to.

**V12 · The field descriptions say what the interface takes.** Each sentence in use stays word for word, and definitions are added after it (§S5). They state the three types and the bound for a video, how a Markdown image places a reference, the two values of the marker, the bound on an HTML preview, and what a frame is and is given, in B7's words for the same frame. None says when to use any of it, so no behaviour run is asked for them (X7), and C1's stub takes the same texts.

**V13 · The model sees nothing new.** Confirmed in the code: an envelope names the picked labels and the human's text (`answer_line`), its block names picks by place, and a start context lists the id, the revision, the header, the question and the labels (`question_line`). Neither reads a preview, a reference or a video, so neither changes, and the set's examples hold it (§S7). What the model does see is the tool's schema and descriptions (V12) and, in a call's result, the reason an entry was refused. The third thing is M0's to show: that the Read call the video route makes leaves nothing for a compaction to attach.

**V14 · A video is copied whole.** No derivative of the pictures and the sound is made. The composite's reasons stand against the code: a file that is a video by its bytes and also holds a secret's value has to be made by something that already held the value; what a recording shows is the larger exposure, and the owner accepted it (R26); and a derivative needs a transcoder on every machine that captures, where the plugin today needs Python's standard library and nothing else. One thing the code adds: the hub names a video by the SHA-256 of its bytes and the Mac serves the same bytes under the same name, which a derivative made on each machine would not give.

**V15 · X1's rule is published as files, and the earlier copy is pinned by commit.** Each fixture new in version 5 holds `earlier.before.json` and `earlier.after.json`, the model a reader of version 4 computes from the same record, as C10's J10 set the form. The earlier copy's `sminos sheet show --json` is held to what §S8 says of it here (M2), and MAWS's reader as it stands is held to the files there (MAWS's M1), so the same bytes state the rule and prove it in both repositories. The earlier copy is sminos 1.90.0 at `377e897ce`, run as a process through its own launcher.

**V16 · One live case, and a cap of US$0.50 for the child.** `live-sheet-check.py` gains the case `video` (M3), on the second Mac, on Haiku: a handful of short turns in which the model is asked to put a question with a recording, with the owner's secrets guard loaded (`--guard-plugin`) and a settings PreToolUse hook on Read. Its estimate is US$0.05. The MAWS side's live rig is estimated at US$0.15 (two kinds of session, two surfaces, up to three full runs). Earlier children spent between US$0.01 and US$0.12 of caps of US$0.25 to US$0.50; this one has more scenes than C8's US$0.12, so the cap asked is **US$0.50 for all of this child's live runs together**, held by each rig's guard with what is left. The refusals that need no model (a link swapped in, a rewrite, the bounds, a denial by a hook) are proven by the suites and by M0, not live.

**V17 · The plugin's version rises once, in M1.** M1 changes shipped files, and the `version-bump` gate compares the head with its base. It is a minor rise: the tool's input gains a member. M2 and M3 do not raise it again.

## Interfaces and Dependencies

### §S1 · The record's new members, and the staging (M1 publishes; M2 and MAWS read)

A question gains one optional member and an option one. Each is written only where it holds something, so a record no video and no HTML touched is byte for byte what version 4 writes.

    question."videos": [ { "place": <int ≥ 1>, "path": "<as the agent wrote it>", "abs": "<the resolved path>",
                           "sha256": "<64 hex>", "bytes": <int ≥ 1>, "kind": "video",
                           "mediaType": "video/mp4" | "video/quicktime" | "video/webm",
                           "size": <int>, "mtimeMs": <number> } … ]          ordered by place; absent where none
    option."previewFormat": "html"                                            absent for Markdown

`place` is the reference's place in the entry's `references` as written, from 1; the entry's other references keep their order in `references`. `bytes` is the length of the body kept and `size` the file's size when it was read; they are equal, and both are kept because a reference has both and "changed since asked" reads `size` and `mtimeMs`. The body is `refs/<sha256>`, as any body is.

The staging of a call that holds a video gains one file a video beside the bodies:

    <staging>/<callId>/vid-<n>-<m>         the snapshot's bytes, whole; n the entry's place, m the reference's
    <staging>/<callId>/.vid-<n>-<m>.part   the same while it is written, synced and judged; never counted, removed on any refusal

and `call.json` names it in the entry's `captures`, in the references' order, beside the text and image captures:

    { "ok": true, "kind": "video", "file": "vid-<n>-<m>", "abs": …, "mediaType": …, "sha256": …, "bytes": …, "size": …, "mtimeMs": … }

### §S2 · The command's verb (M1)

    sminos sheet video --session <id> --call <callId> --entry <n>          standard input: {"videos": [{"m": <int>, "path": "<resolved absolute path>"}, …]}
        standard output, exit 0:  {"ok": true,  "videos": [{"m", "file", "abs", "mediaType", "sha256", "bytes", "size", "mtimeMs"}, …]}
                                  {"ok": false, "m": <int>, "reason": "<a clause of §S5>"}        nothing staged, of any of them
                                  {"ok": false, "m": <int>, "notAVideo": true}                    the same, for bytes that are none of the three types
    sminos sheet video --session <id> --call <callId> --drop               removes every vid- file of the call; exit 0

It is hidden, as `step` and `probe` are, and is the module's to order. For each video, in order:

1. The path must be absolute and its own resolution (`os.path.realpath(path) == path`): the module hands over the resolved path, so a link anywhere on it now means it changed since the decision.
2. It is opened read-only without following a link and without blocking (`O_NOFOLLOW | O_NONBLOCK`, as `_open_regular` opens a record's file). The open file must be a regular file, and its device and inode must be those `os.lstat(path)` gives; the resolution is asked once more after the open and must still be the path.
3. One snapshot is read from the open file: the first 64 bytes, then the rest up to `VIDEO_MAX` and one byte (`read_source`'s shape in `sminos_task_files.py`, whose `kind_of` is the one signature table; its images are not this verb's). Bytes that are none of the three videos' are answered `notAVideo`, and the module then refuses the entry with Read's own text for that file; more than `VIDEO_MAX` is refused with the bound.
4. The snapshot is written to `.vid-<n>-<m>.part` (mode 0600, exclusive) and synced, and its SHA-256 taken. `size` and `mtimeMs` are the open file's (`fstat`), `bytes` the snapshot's length.

Then, once for the call, under the record's lock (the record the session's step would write; the lock's wait is the step's): the videos the record's open questions name and every `vid-` file in the session's staging younger than `VIDEO_FLIGHT_S` are summed, each distinct SHA-256 once, with these. Past `VIDEOS_MAX`, the video that passes it is the refusal. Otherwise each part is renamed to its `vid-` name. Any refusal, a lock not had in time among them, removes every part of this call's entry and prints `ok: false`; a death leaves parts, which are never counted and which the next step's sweep removes.

The verb appends nothing, changes no `state.json` and makes no record: where the session has no record yet, the count of what it keeps is zero.

### §S3 · The module's capture (M2)

`capture` gains nothing for a text or an image: steps 1 to 3 are today's, and a reference that Read answers leaves the function where it does now.

1. `readInput`, then the check: anything but `allow` refuses (today's).
2. The Read call (today's).
3. `capturedOf`: a text or an image is the capture (today's). A denial or any other failure refuses with its reason (today's).
4. *Only where the call's answer is Read's own refusal of a file it cannot read* (the test is one exported function of `sheet-model.tsx`, written from M0's recorded answers and from nothing else): the reference is a video candidate. One that names `lines` is refused (V3).
5. `port.stat` for the resolved path. Where it differs from the path as written, the check and the call are made for it, and must answer `allow` and the same refusal (V3).
6. Once every reference of the entry has passed, the entry's candidates go to §S2's verb in one call, as resolved paths. `ok: false` refuses the entry, with the verb's clause or, for `notAVideo`, with Read's own text from step 2; nothing is staged.
7. The entry is staged as today, each video's capture named in `captures` in its place (§S1). Where anything after step 6 fails before the step is ordered, the module orders `--drop` for the call and answers as it does today for a call that could not be staged.

Bytes that are no video's are refused in Read's own words, so an agent reads the sentence it would read from Read.

### §S4 · The step (M1)

`capture_error` admits a third kind, `video`, with §S1's members. `_capture` does not read a video's body: it opens the staged file as §S2's step 2 opens a source (no link, regular), reads it through for its length, its SHA-256 and the signature of its first 64 bytes, and refuses the entry where any differs from the capture's claim or the file is gone ("call again"). `apply` is handed the facts and answers two things beside `writes`:

    moves:  { "refs/<sha256>": "<the staged file, relative to the staging>" }        performed before state.json is replaced
    drops:  [ "refs/<sha256>", … ]                                                   performed after it

`_step_locked` performs a move by `os.replace` (V6) and a drop by `unlink`, a missing file being no error. `apply` computes `drops` as every hash a video of the state before named that no open question of the state after names; a hash named by `moves` in the same step is never dropped. It judges `VIDEOS_MAX` over the open questions of the state after, each distinct hash once, entry by entry in the call's order, and refuses alone the entry that passes it. A start step also lists `refs/`, and removes each file whose first 64 bytes are a video's and that no open question names (V8). `_sweep` removes `.vid-*.part` files whatever their age and `vid-` files older than `VIDEO_FLIGHT_S`.

A revise replaces a question whole, as today: its videos are those of the new entry, captured again.

`entry_shape_error` admits `previewFormat` on an option, one of the two values; `entry_problem` refuses one without a `preview`; `question_of` keeps it only where it is `"html"`. The preview's bounds are the input's and are not the step's (the record states structure).

### §S5 · The tool's input, its descriptions and its clauses (M1)

`INPUT_SCHEMA`'s option, and the set's `tool-input.schema.json`:

    preview:       { type: 'string', maxLength: 20000 }
    previewFormat: { type: 'string', enum: ['markdown', 'html'] }

`entryProblem` gains, each refusing its entry alone: a `previewFormat` on an option with no `preview`; and a preview longer than 8,000 characters on an option whose `previewFormat` is not `"html"`. The rule that a preview needs a single-select question covers both formats, unchanged.

`FIELD_DESCRIPTIONS`, and the stub's, word for word (the first sentence of each is today's):

    preview:       Optional Markdown shown beside the focused option (single-select only). At most 8,000 characters. With previewFormat "html" it is one HTML document instead, at most 20,000 characters, drawn in a frame of its own, as tall as its content, where scripts run and reach the web over https (in the app, the public internet alone), and a web link pressed opens in the human's browser. The frame has the surface's font and its colors, as var(--fg), var(--fg-muted), var(--bg), var(--bg-raised), var(--border) and var(--accent).
    previewFormat: Optional: "markdown" (the default) or "html": how preview is read. A tag in Markdown is shown as its text.
    context:       Optional Markdown: what the human needs to judge the question. An image in it whose destination is one of the references, by its path or by its file name, draws that image or that video there.
    references:    Optional: up to eight files the question is about, captured as they are now; each a path and an optional [first, last] line range. A file may be a video (MP4, MOV or WebM, at most 64 MB), which is kept whole and takes no line range.

The clauses a refused entry gains, each after `the reference <path> could not be read: ` where it is a reference's, and each listed in `grammar/result.md`:

    a video takes no line range
    it is a link, and a Read of the file it leads to was not let through: <the reason given>
    the file changed place while it was being read
    it is not a regular file
    the video is <size>, past the 64 MB the sheet keeps for one
    the sheet's videos would be past 256 MB together (it holds <size>)
    its staged copy is gone; call again
    the sheet is busy; call again

and, an entry's own: `an option's previewFormat needs a preview`; `a Markdown preview is at most 8,000 characters`. The first line's grammar does not change.

C1's stub (`tests/output-styles/question_sheet.py`) takes the same: `FIELD_DESCRIPTIONS`, the option schema's two properties, `OPTION_KEYS`, `LIMITS` (a second figure for an HTML preview) and `entry_fault`'s two rules. Its `capture` stays a text's: the stub captures no video.

### §S6 · `show` (M1)

As V11 states. `model` adds `changed` to each video by the function that adds it to a reference. `text` prints a question's files in the entry's order, laying `videos` into `references` by `place`.

### §S7 · The set at version 5 (M1)

Written by the generator, by hand from §S1 to §S6, never by the step. `MANIFEST.json`'s `version` is 5 and `SET` is 5; `sminos/tests/sheet-set-v4.MANIFEST.json` and `sheet-vectors-v4.MANIFEST.json` freeze version 4 as their predecessors freeze theirs.

- **Schemas.** `state.schema.json` and `show.schema.json`: a question's `videos` (a closed object a video, `changed` required in `show`), an option's `previewFormat` (the constant `html`). `tool-input.schema.json`: §S5. No other schema moves.
- **Fixtures**, each with `earlier.before.json` and `earlier.after.json` (V15):
  - `video`: a call adds one question that references a text, an MP4, a QuickTime file, an image and a WebM file, in that order, with a `context` that places the image and one video; the record after holds two references, three videos at places 2, 3 and 5, and five bodies.
  - `video-revised`: a revise of that question that names the text alone; the three videos' bodies are gone after it and the text's is kept.
  - `video-closed`: an answer applied to a question with a video; the outcome is pending, the question is closed and the video's body is gone.
  - `html-preview`: a call adds one question whose first two options carry a preview with `previewFormat: "html"` and a script, and whose third carries a Markdown preview with a block of HTML in it; the record keeps the marker on two options and not on the third.
  A video's body in a fixture is a few dozen bytes that carry the type's signature and nothing playable; the README says so. A playable recording is MAWS's own fixture.
- **Stored calls.** `grammar/result.examples.json` gains two: the call of `html-preview`, and the call of `video` with its result's first line. A reader draws both rows as it draws any (labels alone).
- **Examples.** `examples/video/`: the envelope of an answer to `html-preview`'s question, and one to `video`'s, each byte for byte what the same question without the marker and without the videos composes (V13).
- **The digest.** `digest/vectors.json` gains two vectors: a question with `videos`, and one whose option carries `previewFormat`, each with the digest of the same question without the member.
- **The README** gains "What version 5 adds" (§S1; that a video is never in `references`, and why; that a reader lays the two lists out by `place`; that a member of `videos` a reader cannot read is passed over, never a reason to refuse the record), "What a mix does (version 5)" (§S8), and what an earlier reader computes for each new fixture.

### §S8 · What each mix does (M1 publishes it; M2 and MAWS's M1 observe it)

| | the mix | what happens |
|---|---|---|
| 1 | a record of this version, read by MAWS's reader at the pin of version 4, locally | it reads the record. `videos` and `previewFormat` are passed over. The question is drawn without its recording, a Markdown image that names it is a path link, and an HTML preview is drawn as its text. It is answered as any question. |
| 2 | the same record, as an earlier app on another Mac and an earlier phone page are sent it | as row 1. The question's digest is what it is without the two members, so a Send is not refused for a digest that does not meet. |
| 3 | no entrance of an earlier MAWS serves a video's body | each resolves a hash against `references`, where no video is (V5). |
| 4 | the earlier copy's `show --json` on a record of this version | it prints the stored question whole, `previewFormat` and `videos` among it, with no `changed` on a video. Its human print names neither. |
| 5 | the earlier copy's step on a record of this version (a rollback) | it applies an answer, a dismissal and a withdrawal as it does, and both members survive its replace, since it writes the record whole from a copy. A revise by it writes the question from four option members and its own references: the marker and the videos are gone and the question is answerable (the loss X1 accepts). It removes no video's body: those stay until the record goes. |
| 6 | the earlier copy's module | it denies a call whose option names `previewFormat`, whole, as a parameter it does not know, and refuses a reference to a video with Read's reason, as today. |
| 7 | a record of version 4 under a step of this version | byte for byte what version 4 leaves. |
| 8 | a step of this version starts on a record where the earlier copy left a video's body that no open question names | the start removes it (V8). |

### §S9 · The probe (M0)

A scenario of MAWS's probe runner, beside C0's and built from it: `spikes/protocol-probe/scenarios/pass3/qsheet-c9.mjs` (MAWS-run sessions, over the wire) and `qsheet-c9-terminal.mjs` (a terminal session under tmux), with two mods under `qsheet-c9-mods/`: one that makes the calls on command and logs every answer whole, and a guard that stands in for another plugin's (a `tool.check` hook and a `tool.call` hook, each of which logs that it ran and can be told to deny). The model is the runner's scripted stand-in, so nothing is spent. Each launch has a scratch configuration directory, as C0's had. The files are one small real recording of each type, made for the probe (a second of a plain colour, nothing of a screen) and committed with it.

What it records, for each of MP4, QuickTime and WebM, in both kinds of session:

- *The answers.* What `$.tool.check` answers for the file, and what `$.tool.call` of Read answers, whole: the fields and the text.
- *The order.* With each decider installed in turn (the guard's `tool.check` denying the name; the guard's `tool.check` allowing and its `tool.call` hook denying; a settings PreToolUse hook on Read that logs, and one that denies; a settings deny rule on the path), whether that decider's own log shows it ran for the call, and what the call then answered.
- *Telling them apart.* Read's own refusal beside each decider's denial: which fields differ.
- *The name against the bytes.* A recording under a `.txt` name, and a text under `.mp4`: what Read answers for each.
- *A link.* `link.mp4` leading to a recording, and to one a guard denies: the check's and the call's answers for the path as written and for the resolved path, and what `$.fs.stat(path, {resolve: true})` gives.
- *Outside the working directories.* The check's answer.
- *The read state.* After such a call, one compaction: the model's next request whole, searched for the file's path, for an attachment and for any byte of the recording.

**Verdict A** needs all of: for every type and both kinds of session, each decider's log shows it ran for the call, and where it denies, the call answers its denial; Read's own refusal differs from every decider's denial in a field the module reads (`deny` against `isError`, or a text no decider wrote); the request after the compaction holds nothing of the file. **Verdict B** is anything else, and says which part failed. The findings are `spikes/protocol-probe/findings-qsheet-c9.txt`, with the engine's version in its first lines and the fixtures under `spikes/protocol-probe/fixtures/qsheet/` (`qsheet-c9-*.jsonl` for the journals, `.ndjson` for the terminal's records, as C0 named them). The verdict is then written into V1 here, with the exact answer §S3's step 4 matches.

## The acceptance, by clause

The child's acceptance is the composite's Acceptance 21 and the list beside it. These are the clauses that are this side's; the MAWS side's document holds the rest.

| | the clause | proven in |
|---|---|---|
| A1 | a reference to an MP4, a QuickTime and a WebM file inside the session's working directories is kept whole in the record, with its type, its size and its time | M1 (the command and the step, on real files); M2 (the module, against the real command); M3 (live) |
| A2 | one outside them, and one that a deny rule or a guard refuses, is refused with the reason | M0 (the check's answers); M2; M3 (the owner's guard) |
| A3 | a guard or a settings hook that allows the check of a video's path and denies the call refuses the video | M0, under verdict A; M2 (the harness answering M0's recorded shapes); M3 (a settings hook, live). Under verdict B this clause is what entry 1 asks the writer to rule on |
| A4 | a link swapped in at the path after the decision is refused, and so is a name a guard denies that links to a recording it allows | M1 (a link made at each of the verb's seams); M2 (the second pair of decisions) |
| A5 | a file rewritten in place meanwhile is kept as the bytes then read | M1 (a rewrite at the seam before the read: the record holds the later bytes, and its hash is theirs) |
| A6 | a `.env` given a video's name is captured as Read gives it, scrubbed where a guard scrubs, or is refused, and is never copied raw | M0 (what Read answers for a text under `.mp4`); M1 (bytes that are no video's are refused by the verb); M2; M3 |
| A7 | a video past its bound is refused with the bound, and one that would take the record past its bound for all its videos is refused alone while the call's other entries apply | M1 |
| A8 | after each refusal nothing of the file is under the sheet's directory | M1 and M2: after every refusal case, the tree under `sheet/`, the staging included, is compared with the tree before the call |
| A9 | a reference to a text or to an image is captured byte for byte as before this child | every existing suite, unchanged; every fixture of version 4 replays byte for byte |
| A10 | `sminos sheet show` says that a reference is a video and that an option's preview is HTML, and prints none of it | M1 |
| A11 | the set's next version is published with fixtures of a record that holds a video reference and of a stored call whose option marks its preview as HTML; the field descriptions say what `references`, `context`, `preview` and the marker take and give no guidance; C1's stub and the pinned input accept the same marked option | M1 (`test-sheet-step.sh`, in the `sminos-mods` gate, holds the stub to the schema and to the stored call) |
| A12 | the sminos before this child reads and answers a sheet that holds a video and a marked option; where it writes the record, the video and the marker may be gone and the question is still answered | M2, with the earlier copy (§S8's rows 4 to 6 and 8) |
| A13 | a sheet with no video and no HTML reads and delivers as before, under a sminos of the version before | every existing suite; §S8's row 7 |
| A14 | the model sees nothing new | M1 (the examples); M0 (the compaction) |

## Plan of Work

M0 is a spike whose files are MAWS's. M1 and M2 are in doperpowers, one pull request. M3 closes it.

### M0 — the probe: what a Read call answers for a video, in what order, and what a compaction carries afterwards

**The question.** Whether a real Read call can carry every decision that runs only for a call, for a file Read itself refuses; whether Read's refusal can be told from a decider's; and whether such a call leaves the file in the session's read state.

**At its end.** §S9's findings file exists, with the fixtures it cites, and V1 states verdict A or B with the evidence beside it. Under A, §S3's step 4 names the exact answer it matches. Under B, the work has stopped at this milestone and the composite's writer holds the findings and entry 1.

**Touches.** In MAWS, on branch `question-sheet-c9`: `spikes/protocol-probe/scenarios/pass3/qsheet-c9.mjs`, `qsheet-c9-terminal.mjs`, `qsheet-c9-mods/`, three small recordings beside them, `spikes/protocol-probe/fixtures/qsheet/qsheet-c9-*`, `spikes/protocol-probe/findings-qsheet-c9.txt`. Here: V1 and §S3's step 4.

**Decisions.**

- It is run on the second Mac, on the engine installed there, and the findings name that version. C0's method stands: the scripted model, a scratch configuration directory, the mods loaded with `--plugin-dir`.
- The probe's mods are a prototype and are labelled as one. Nothing of them is promoted: M2 writes the module's change from the findings.
- A fixture is a journal the probes' gate reads (`fixtures.test.mjs` takes every `.jsonl` under `fixtures/` for one), so each is recorded in the runner's form.

**Does not touch.** Any file of sminos. The engine.

**Proves.** A2, A3, A6 and A14, each as far as §S9 says. **Promote** the route on verdict A. **Stop** on verdict B.

**Gate.** `scripts/ci-gate.sh <worktree> --gates probes` on MAWS's branch (the fixtures parse).

### M1 — sminos: the copy's command, the step, the option's marker, `show`, the tool's input and its descriptions; the set at version 5

**At its end.** `sminos sheet video` copies an entry's recordings into a call's staging or leaves nothing, and refuses each case §S2 names. A step given a staged call that holds a video keeps it in `videos`, moves its body under `refs/`, judges the bound and removes a body no open question names. An option's `previewFormat` is taken, checked and kept. `show` says what each is. The tool's schema and descriptions are §S5's, in the module's model and in C1's stub. The set is at version 5. The module does not yet send a reference down the video route: a video is still refused with Read's reason, and an HTML preview works whole.

**Touches.** `sminos/tests/sheet-contract.gen.py` and what it writes under `sminos/types/sheet/`; `sminos/tests/test_sheet_contract.py` and `sminos/tests/sheet-set-v4.MANIFEST.json` (new); `sminos/tests/sheet-vectors.gen.py`, its vectors and `sminos/tests/sheet-vectors-v4.MANIFEST.json` (new); `sminos/skills/sminos/scripts/sminos_sheet.py` (`SET`, `cmd_sheet`, the new verb, `_capture`, `_normalize`, `_step_locked`, `_sweep`, `model`, `text`) and `sminos_sheet_step.py` (`entry_problem`, `entry_shape_error`, `capture_error`, a video's `reference`, `question_of`, `apply`'s answer, the docstring); `sminos.py` for the parser's verb; `sminos/hooks/mods/sheet-model.tsx` (`FIELD_DESCRIPTIONS`, `INPUT_SCHEMA`, `Option`, `entryProblem`); `tests/output-styles/question_sheet.py` and `test-question-sheet-logic.py`; the suites beside them (`test_sheet_step.py`, a new `sminos/tests/test_sheet_video.py` in the part `test_sheet_press.py` runs in, `sminos/tests/mods/sheet-model.test.ts`, `test-sheet-step.sh`). The plugin's version, raised once, here (V17).

**Interfaces.** Exposes §S1, §S2, §S4 to §S8. Consumes nothing of M0: the verb and the step are the same under either verdict.

**Decisions.**

- V4 to V15, V17.
- The two generators are edited first and their files written; no file of the set is edited by hand. Every `after/`, `show.*.json`, `earlier.*.json` and envelope is written by hand from §S1 to §S6, never computed by the step or a composer.
- The verb has seams a test can stand at, as `sminos_task_files.py`'s `_seam` gives the board's copy: after the resolution is checked, after the open, after the read, before the lock. A4, A5 and A8 are proven at them.
- `kind_of` and `VIDEO_MAX` are read from `sminos_task_files.py` (`S.sibling_module`), not written again: one signature table in the plugin. `VIDEOS_MAX` and `VIDEO_FLIGHT_S` are the sheet's.
- The bounds are constants a test lowers. No fixture of the set states a size its body does not have.
- A record no video and no marker touched must leave a step of this version byte for byte as version 4 leaves it: `videos` is never written empty and `previewFormat` never as `"markdown"`.
- Every place that reads a question's `references` or lists `refs/` is found by search, not from the list under Touches, and reads `videos` too or is shown not to need it. `bound_value` is among them and does not change.
- `sminos help` says of `show` what it marks, and nothing of the hidden verb.

**Does not touch.** `capture` and `askCall` in `sheet.tsx` (M2's); the inbox line, the delivery's block, the door, the registrations; the first line's grammar; a reference to a text or an image on any path; the daemon; C8's and C10's rules.

**Proves.** A1 (its half), A4, A5, A6 (its half), A7, A8 (its half), A9, A10, A11, A13, A14 (its half). Behaviours its tests pin, beyond those:

- every fixture of version 4 replays byte for byte; every existing vector does with `"set": 5` taken out of its receipt; each new fixture's state, with `videos` and `previewFormat` taken out, validates against version 4's state schema: version 5 only adds;
- the verb: a recording of each type is staged with its hash, its length and its type, and the part is gone; a path that is a link, a path through a linked directory, a directory, a device and a missing file are each refused with nothing staged; a link put at the path at each seam is refused; a file renamed over the path before the open is read as it then is; bytes of a text, of a PNG and of an HEIC file under a `.mp4` name are each answered `notAVideo`; 64 MiB and one byte is refused without the whole file being read; two recordings in one call where the second is no video leave neither; `--drop` removes a call's staged videos and no other call's;
- the bound, with it lowered: a call that would pass it is refused at the lock with nothing staged; two calls in flight whose sum passes it, the second is refused; the same recording named twice is counted once; a staged video older than the flight time is not counted and is removed by the next step's sweep, and the step ordered for its call refuses that entry and applies the others;
- the step: a video's staged file whose bytes differ from the capture's hash, whose length differs, or whose first bytes are no video's, refuses the entry and leaves no body; a move is made before the state's replace and a drop after it, shown by a death at each point and the start that follows; an answer, a dismissal, a withdrawal and a revise that leave no open question naming a hash each remove its body, and one that leaves another question naming it does not; a text's and an image's body are never removed;
- the marker: `"html"` with a preview is kept; `"markdown"` is taken and not kept; either with no preview refuses the entry alone; a third value denies the call; a Markdown preview of 8,001 characters refuses its entry alone and one of 20,001 denies the call; an HTML preview of 20,000 is kept whole; a marked option on a multi-select question is refused as any preview there;
- `show`: the two marks, in the entry's order; `--json` holds `videos` with `changed` and holds no video in `references`; neither prints a byte of a preview or of a recording;
- the envelope and the start context of each new fixture's question equal those of the same question without the two members;
- the stub: `test-sheet-step.sh` holds its option schema and its descriptions to the module's, and its `validate` takes the set's stored call of `html-preview`.

**Gate.** doperpowers' gates on the pushed head: `shell-lint`, `version-bump`, `sminos`, `sminos-suites-a`, `sminos-suites-b`, `sminos-suites-c`, `sminos-channels`, `sminos-mods`, `mods`, `mods-types`, and whichever others its paths select. Then the task review.

### M2 — sminos: the module captures a video; the earlier copy beside this version; what the plugin says of itself

**Not started before** M0's verdict is A, or the writer has ruled entry 1.

**At its end.** An agent's reference to a recording inside the working directories is on the sheet's record whole, through §S3. Every refusal the acceptance names is answered with its reason and leaves nothing under `sheet/`. Each row of §S8 that names the earlier copy has been run with it. What the plugin says of itself is true again.

**Touches.** `sminos/hooks/mods/sheet.tsx` (`Capture`, `capture`, `askCall`, `Port`) and `sheet-model.tsx` (`capturedOf` and the one function that tells Read's own refusal); `sminos/tests/mods/sheet.test.ts`, `sheet-model.test.ts`, `sheet-harness.ts` and `test-sheet-step.sh`; `sminos/tests/test_sheet_video.py` (the earlier copy's rows); every statement this child makes false in `sminos/CLAUDE.md`, `sminos/hooks/mods/CLAUDE.md` and `README.md` (the capture's paragraph and P3's), the scripts' `CLAUDE.md`, the module docstrings and the skill's references, found by search; `docs/doperpowers/TECH-DEBT.md` (below). The plugin's version is M1's.

**Interfaces.** Consumes §S1, §S2, §S4 and M0's verdict. Exposes §S3.

**Decisions.**

- V1 to V3.
- The harness's Read answers what M0 recorded, byte for byte from the findings' fixtures, for a video of each type, for each decider's denial and for a text under `.mp4`. No answer in a test is written from memory of the engine.
- The function that tells Read's own refusal matches the recorded answer whole. An answer it does not know is not a candidate: the entry is refused as today, so an engine that words the refusal anew refuses videos and copies nothing.
- A video candidate's second pair of decisions is made only where the path resolves elsewhere, so a recording that is no link costs the two calls it costs today and one process.
- The verb's call has its own timeout, a named constant beside `STEP_TIMEOUT_MS`, and a timeout is a refusal of the entry followed by `--drop`.
- The tracker gains its rows at the landing: §S8's row 5 (a rollback's step keeps a video's body the record no longer shows; it goes with the record or at the next start of this version); the day a part can lie in a staging after a death (it is never counted, and the next step removes it); and, under verdict B as the writer rules it, the limit that ruling states.

**Does not touch.** The verb's rules and the step's (M1's); the bridge; the start choice; the delivery routes; `live-sheet-check.py` (M3's).

**Proves.** A1 (the module's half), A2, A3, A4 (its half), A6, A8 (its half), A12, A9 and A13 (their halves). Behaviours its tests pin, beyond those:

- a reference that Read answers as a text or as an image makes exactly the calls it made before this child, in the module's suite's own count of them, and stages the bytes it staged;
- a candidate whose check for the resolved path answers `ask` or `deny`, and one whose call for the resolved path answers a text, is refused, and the verb is never started;
- an entry with a text, a recording and a second recording whose bytes are no video's is refused whole: no `ref-`, no `vid-`, no part and no `entry-` file of it is in the staging, and the call's other entry applies;
- a failure to stage after the verb answered orders `--drop`, and the staging holds no `vid-` file of the call;
- against the real command (`test-sheet-step.sh`): a call with a recording ends with the record's `videos`, the body under `refs/` equal to the file, and `show` naming it; the same call under a lowered bound refuses that entry alone;
- row 4: the earlier copy's `show --json` on each new fixture's record prints what §S8 says; row 5: after its answer the two members are in `state.json` byte for byte, and after its revise they are gone and `show` reads the question; row 6: its module denies a marked option's call; row 8: a start of this version after it removes the orphan.

**Gate.** As M1's. Then the pull request, MAWS's rehearsal (the MAWS side's M1) on its head, and M3.

### M3 — the live case, the pull request's review, the release

**Not started before** the owner's cap (V16).

**At its end.** The `video` case has passed on the second Mac against the pull request's head. MAWS's rehearsal has read the set at that head. The branch review at high is clean. The dispatcher has merged the pull request, which is the release: the marketplace installs by the plugin's number, and a session takes the new tool at its next start. The composite's writer has the merge commit, the sminos version and the set's digest for X1 and for MAWS's pin.

**Touches.** `sminos/tests/mods/live-sheet-check.py` (the case `video`, and its line in the head's list of cases); this document's Progress and Outcomes.

**Interfaces.** Consumes everything above.

**Decisions.**

- The case, in one terminal session with a small real recording of each type in its working directory: the model is asked to put one question that references a recording and places it in the context, and gives two options an HTML preview; the record is then read for `videos`, the bodies under `refs/` are compared with the files, and `show` is read for its two marks. Then, each a turn: a recording outside the working directory; one that the guard loaded with `--guard-plugin` denies (SKIPPED, never passed, without the guard, as `secret` does); one under a settings PreToolUse hook on Read that denies; and a text under a `.mp4` name. After each, the tree under `sheet/` is compared with the tree before.
- The prompts name the files and give the previews' text, so the model writes a few hundred characters and not a mockup: the bound is the suites' to prove.
- The spend is read from the gateway's ledger and written into Progress; the case stops at what is left of the cap.
- A set that moves after the rehearsal is rehearsed again before the merge, as C10's was.

**Does not touch.** Anything shipped.

**Proves.** A1, A2, A3, A6 live. The whole of "The acceptance, by clause" is read once more against Progress, and each clause either names its proof or is said not verified with its reason.

**Gate.** doperpowers' gates on the head; the live case; the branch review (high); the merge by the dispatcher.

## Concrete Steps

**Before any command:** the first two paragraphs of "Constraints on every milestone".

**M0.** On the second Mac, in a checkout of MAWS's branch `question-sheet-c9`, in `spikes/protocol-probe/`:

    node run-pass3.mjs qsheet-c9
    node run-pass3.mjs qsheet-c9-terminal

Each writes its fixtures under `fixtures/qsheet/`. The findings are written by hand from them, as C0's were, and committed with them. Then, from MAWS's main checkout:

    scripts/ci-gate.sh <worktree> --gates probes

Expect the run green. V1 and §S3's step 4 are then written here and committed apart, with the findings' path in the message.

**M1 and M2.** In doperpowers, in the worktree `.claude/worktrees/question-sheet-c9`:

    python3 -I sminos/tests/sheet-contract.gen.py            # writes sminos/types/sheet/ (the dispatcher's allowance; on CI otherwise)
    python3 -I sminos/tests/sheet-contract.gen.py --check    # expect no difference, and the count of cases and examples it prints
    python3 -I sminos/tests/sheet-vectors.gen.py
    scripts/bump-version.sh --plugin sminos                  # once, in M1
    git push origin question-sheet-c9
    ci-gate                                                  # from the worktree, on the pushed head

Expect `GREEN` and one `PASS` line for each gate M1 names. A RED run is read from the failed gate's log, whose path the line gives; nothing is run in place to reproduce it.

To see the feature by hand, on the second Mac, in a scratch `$SMINOS_HOME` with the checkout's plugin loaded: ask a terminal session's agent to put a question that references a recording in its working directory, then

    sminos sheet show --session <id>

and expect, under the question, a line `  video: <the path>`, and under `sheet/<id>/refs/` a file whose SHA-256 is its name and whose bytes are the recording's.

**M3.** On the second Mac, with the model gateway's keys in the environment and what is left of the cap:

    sminos/tests/mods/live-sheet-check.py --case video --guard-plugin <the guard's directory>

Expect every check of the case `ok`, the guard's part not SKIPPED, and the spend it prints under the cap.

**The order the two repositories land in.**

1. M0's findings are committed on MAWS's branch; they merge with MAWS's first pull request, and nothing waits for that merge.
2. M1 and M2, one pull request here. On its head MAWS's M1 rehearses the pin (the reader as it stands reads every record of version 5); a record MAWS cannot read is found while the set can still change under the number 5.
3. M3, and the merge here. From it the tool takes a video and a marked option on every machine whose plugin updates. Until MAWS's landings a surface draws such a question as §S8's rows 1 and 2 say: without its recording, the preview as its text, and answerable.
4. MAWS's first landing (the pin, the reader, the service), then its second (the card), each as the MAWS side's document says. A MAWS that draws a video on a machine whose plugin is earlier finds none to draw.

The doperpowers merge is safe alone: nothing an earlier MAWS reads changes shape (V5), and no surface can fetch a video's body until MAWS's first landing serves one.

## Outcomes & Retrospective

Pending.

## For the composite's writer

Each entry is a sentence of the composite this side's work overturns or sharpens, with the replacement proposed and a line of evidence. Entries of the MAWS side's document continue the numbers from 11.

1. *Before M2, and only if M0's verdict is B.* **§2.3, the first rule [binding]:** "where C9's plan cannot establish on the pinned engine that every pre-call decision was honored, a video is refused", and the acceptance's "a guard or a settings hook that allows the check of a video's path and denies the call refuses the video". If the engine refuses a video in Read's own validation before it runs what runs only for a call, no route can run those decisions for that path, and the letter refuses every video. **Proposed:** "A video is copied only under every decision the engine gives a Read of that path: the check's, and each decision the engine runs for the call itself. A decision the engine runs for no Read of a path Read itself refuses, which on the probed engine is a settings PreToolUse hook, is not asked, and that is a stated limit: such a hook guards no video." It is the heading's own sentence ("every decision a Read of its path would get") taken at its word, and it narrows the safety statement, so it is the owner's to accept with the writer. The other reading keeps the letter and delivers no video on this engine. **Evidence:** M0's findings, when they exist; today only that C0's P3 saw a settings PreToolUse hook run for a call and never for a check, and that nothing records what Read answers for a video.
2. *Before M1.* **X1 and X7:** "an option may carry the member that marks its preview as HTML (… its name is the plan's)". **Proposed:** the member is `previewFormat`, which the tool takes as `"markdown"` or `"html"` and the record keeps only as `"html"` (V9). **Evidence:** the module's `check` denies a whole call for a value outside an enumeration; an option is a loose object to MAWS's reader (`SheetOptionSchema`).
3. *Before M1.* **X1:** "a captured reference may be a video, of one of three media types … The how is C9's plan's, by fields an earlier reader ignores … or by a version the two sides negotiate". **Proposed:** "a question may hold `videos`, a member beside `references`: each a captured video with its place among the entry's references, its bytes under `refs/` as any body is. A video is never an entry of `references`." (V5, §S1). **Evidence:** `StoredReferenceSchema` in `src/shared/sheet/model.ts` is a discriminated union of two kinds, and `readState` answers `UNREADABLE.schema` for a record that fails it; `bodyFrom` in `src/services/sheet/service.ts` resolves a hash against `references` alone.
4. *Before M1.* **§1's table and C9's "The bound on an HTML preview":** recommended 20,000, "once the plan has measured two or three real mockups against it". **Settled:** 20,000 characters for a preview marked HTML; 8,000 for Markdown (V10). **Evidence:** three mockups of 7,341, 9,222 and 11,341 characters; twelve at the bound encode to about 270 KB, under `SHEET_VIEW_PAGE_BYTES` (512 KiB) and the hub's 512 KiB record.
5. **§1:** "The lengths, the twelve options and the rule on previews are rules of the tool's input, checked at the call". **Sharpened:** the 8,000 of a Markdown preview becomes a rule that refuses its entry alone, where it denied the whole call; the schema states the larger bound (V10). **Evidence:** `INPUT_SCHEMA` states `preview` once for every option, and a call that fails the schema is denied whole (`check` in `sheet-model.tsx`).
6. **§2.3, the third rule:** "The file's name decides nothing." **Sharpened:** "The file's name decides nothing about what is copied: a reference goes down the video route only where Read itself refused the file, and there the bytes decide. A recording under a name Read reads as text is captured as Read gives it, or refused by Read's bound, as any file." (V2). **Evidence:** `capturedOf` keeps what Read answers as a text; the input has no marker for a video.
7. **§2.3, the fourth rule:** "The value and what reclaims room are the plan's". **Settled:** 256 MiB a record, each distinct hash once, with the videos staged by calls in flight for at most ten minutes; a video's bytes are removed by the step that leaves no open question naming them (V7, V8). **Evidence:** nothing removes a body under `refs/` today (`_sweep`); `bodyFrom` serves a reference's body only for an open question.
8. **§2.3's last paragraph and C9's "What of a video file goes to the hub":** "Whether to keep in its place a derivative … is open". **Settled:** the whole copy (V14). **Evidence:** the composite's three reasons; and that the hub and the Mac name the same bytes by one SHA-256.
9. **C9's "What the model sees":** recommended nothing new. **Confirmed** (V13). **Evidence:** `answer_line` and `question_line` in `sminos_sheet_step.py` read labels, the human's text and a question's own lines, and no preview, reference or video. What a compaction carries after the route's Read call is M0's.
10. **C9's Edges:** "this child's version is cut from the set as it stands at its first milestone, which since C8 is version 3"; "blocked-by: two landings of the Task Board's B7 in MAWS". **Replacement:** "which since C10 is version 4, so this child publishes version 5"; and B7 landed in three (MAWS #1039, #1065, #1068), all on master. **Evidence:** `sminos/types/sheet/MANIFEST.json`, `"version": 4`; X1's own last sentences.

**For the owner, through the writer:** the cap of US$0.50 for the child's live runs (V16); and entry 1, if M0's verdict is B. **For the dispatcher:** the allowance to run the two generators in place; the second Mac's host alias for M0 and M3.
