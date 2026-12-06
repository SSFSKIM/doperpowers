# Question sheet, C9 — a video on a question, HTML in an option's preview: the sminos side (2026-12-06)

> **Composite:** `docs/doperpowers/specs/2026-11-23-question-sheet-design.md` in the MAWS repository, child **C9** (A video on a question, HTML in an option's preview). **Parent pin:** MAWS master `8cc53e0a4141f5434793128f2f0dda7f6dcd704f`, where the composite's SHA-256 is `dce55649f1c001ddacdd0062e85560a68e39bd841ce6c6839979f95d51cc49c8`. **Ticket:** none yet (the composite's C9 says "to come"). The child's section in the composite ("### C9: A video on a question, HTML in an option's preview") is its spec. Its design is the composite's §1 ("What C9 adds"), §2.3 ("A video" and its four rules, binding), §5.3 and §5.5, §8 ("Files and HTML on a card"), §8.2, §8.4, Acceptance 21 and the entries of X1, X5 and X7 that name C9. This document carries the constraints, the decisions the composite left to this child, the interfaces and the milestones of the sminos side, and nothing of the design.
>
> **Two tracks** (the composite's holder's direction of 2026-12-06). The child is built as two, in this document and in the MAWS side's. **Track H**, the HTML preview, is first and waits on nothing of the video's: the option's marker, its bound, its descriptions, `show`'s mark and the set at version 5, with a release and a live scene of its own (M1, M2). **Track V**, the video, is second. Its probe (M0) has run and spent nothing: outcome B on engine build 2.1.337, which the owner ruled on 2026-12-06 (V1). The capture, the set at version 6 and the release (M3 to M5) are built on that ruling, and what this document says of the video's storage is revised to it and to the code.
>
> **Paid live runs: two, estimated at US$0.08 together, under the owner's cap.** One new case of the live check a track (`sminos/tests/mods/live-sheet-check.py --case html-preview` in M2, `--case video` in M5), each on a real engine with Haiku. The owner approved **US$0.50 for all of this child's live runs together** (V16); with the MAWS side's two live runs (estimated US$0.18) they are estimated at US$0.26. M0's probe runs a real engine against a scripted model and spends nothing.
>
> **Two documents, two repositories.** This one is doperpowers': the capture of a video, its copy in the record, the option's marker, `show`'s print, the tool's field descriptions, the set at versions 5 and 6, and the two releases. The MAWS side (`docs/doperpowers/plans/2026-12-06-question-sheet-c9.md` in MAWS, branch `question-sheet-c9`) pins each released set and draws. A path that begins `src/`, `apps/`, `e2e/`, `test/`, `spikes/` or `scripts/ci-gate.sh` is MAWS's; every other path is this repository's. "The order the two land in" is at the end of Concrete Steps.
>
> **Written against:** doperpowers `origin/main` at `377e897ce` (sminos 1.90.0; the set at version 4, digest `70170b29…6994`) and MAWS master at `8cc53e0a4`; and, for the door, doperpowers #784 as merged at `3cc2887b5` (sminos 1.91.0, the set unedited). Every fact below about what exists was read there and names its file and symbol.
>
> **Read before M1:** `sminos/types/sheet/README.md`; `sminos/CLAUDE.md` and `sminos/skills/sminos/scripts/CLAUDE.md`; `entry_problem`, `entry_shape_error`, `question_of` and `apply` in `sminos/skills/sminos/scripts/sminos_sheet_step.py`, and `model`, `text`, `put`, `append` and `cmd_sheet` in `sminos_sheet.py` with the diff of #784; the head of `sminos/tests/sheet-contract.gen.py`; `FIELD_DESCRIPTIONS`, `INPUT_SCHEMA`, `check` and `entryProblem` in `sminos/hooks/mods/sheet-model.tsx`; `tests/output-styles/question_sheet.py`; `pinned` in `sminos/tests/test-older-cli.sh`. **Before M0:** the composite's §2.3 whole; `spikes/protocol-probe/findings-qsheet-c0.txt`, its "Method" and "P3", and the fixture `fixtures/qsheet/qsheet-p3-capture.jsonl`; `scenarios/pass3/qsheet-c0.mjs`, `qsheet-c0-terminal.mjs` and the two mods under `qsheet-c0-mods/`; `scenarios/pass3/qsheet-c7.mjs` for the launch; `devcloud/hooks/mods/secrets.tsx`'s `tool.call` hook and `sminos/hooks/mods/bridge-place.tsx`'s head. **Before M3:** M0's findings; the opening comments of `sminos_sheet.py` and `sminos_sheet_step.py`, and `_capture`, `_normalize`, `_step_locked`, `_fallback`, `_sweep`, `_open_regular`, `resolve_record` and `Lock` in the first; `kind_of`, `read_source` and `VIDEO_MAX` in `sminos_task_files.py`. **Before M4:** `sminos/hooks/mods/CLAUDE.md`; `capture`, `askCall` and `portOf` in `sminos/hooks/mods/sheet.tsx`; `capturedOf`, `checkRefusal` and `readInput` in `sheet-model.tsx`.

After Track H an agent can give an option a rendered mockup: it marks the option's `preview` as HTML, and the preview is then one HTML document that a surface runs in a sealed frame. Today a preview of 8,001 characters is refused whatever it holds, and HTML in one is drawn as its text.

After Track V an agent can put a screen recording on a question. It names the file among the question's `references`, as it names any file, and the sheet keeps the recording whole, so the human sees what the agent saw even after the file is gone. Today a video reference is refused, because Read opens no video. A video is copied only where a Read of its path would have been let through to the file, and only where its bytes are a video's; a file that carries a video's name and holds something else is never copied raw.

Nothing in use changes. A reference to a text or to an image is captured byte for byte as before. A sheet with no video and no HTML reads, draws and delivers as it does today, under a sminos or a MAWS of the version before. The model is told nothing new about a question it asked: the envelope and the start context are unchanged (V13).

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite; the clauses that are this side's are cut under "The acceptance, by clause".

## Progress

- [x] (2026-12-06) This document written against doperpowers `377e897ce` and MAWS `8cc53e0a4`. Three HTML mockups measured for V10 (MAWS, `test/fixtures/sheet/html-previews/`).
- [x] (2026-12-06) The buildability review of this document, run by the composite's holder on `6c42dcd38`: six P1 and two P2, verdict not to dispatch M0 yet. All eight taken. The route rests on evidence of the module's own, has a third outcome that leaves it off, and is on only for an engine build the probe proved (V1, V18, §S9; findings 1 to 3). The module confines the resolved path itself (V3; finding 4). Room is reserved under the lock before a byte is staged (V7, §S2; finding 5). Every staged video has a disposition in the step that applies its call (V8, §S4; finding 6). The rollback's rows run on a mixed record, a copy an act (§S7, §S8; finding 7). A video's bytes are in a directory of their own, so nothing is told by its first bytes (V6; finding 8).
- [x] (2026-12-06) The owner approved the cap: US$0.50 for the child's live runs together (V16). The dispatcher allowed the two generators to be run in place.
- [x] (2026-12-06) The second review, on `e8b49b682`: five P1 and three P2. The composite's holder changed course on it the same day, and this document is rewritten to that direction. The child is two tracks, the HTML preview first. The probe's correlation and its results are rewritten so that it can run as written (findings 1, 2 and 8). The video's storage is cut back to one starting point, a copy under the storage record's lock straight into `videos/`, which Track V revises after M0; the staging and the reservations that findings 3 to 6 were races in are gone. Finding 7, a release with the marker alone, is Track H's own release. Track H's set also takes what doperpowers #784 left owed (TECH-DEBT row 74).
- [ ] The composite's writer rules the last section's entries; those marked *before M1* hold M1, and those marked *before M3* hold M3.
- [ ] **Track H.** M1 — sminos: the option's marker, its bound, the descriptions, `show`'s mark; the set at version 5; the earlier copy beside this version.
- [ ] **Track H.** M2 — the live case, the pull request, MAWS's rehearsal on its head, the branch review, the release.
- [x] (2026-12-06) **Track V.** M0 — the probe, on engine build 2.1.337, both kinds of session, the scripted model, nothing spent: authorization no, provenance pass, compaction pass, which is outcome B. Findings: MAWS `spikes/protocol-probe/findings-qsheet-c9.txt` with `fixtures/qsheet/qsheet-c9-*` (MAWS #1086). Read refuses a recording by its name in its own input validation, ahead of a settings PreToolUse hook; another plugin's `tool.call` link runs first and its denial is what the call answers; the check honors the other plugins' `tool.check` hooks and the settings' rules.
- [x] (2026-12-06) **Track V.** The owner ruled the stop (async, on entries 1 and 26): "Accept, state the limit", so a video is copied under every decision the engine gives a Read of its path, and a settings PreToolUse hook on Read guards no video; and "Off until reprobed", so V18 stands. Outcomes C and D did not arise.
- [x] (2026-12-06) **Track V.** The storage revised against M0's findings and the code (V1, V3, V4, V6 to V8, V18, §S2 to §S4, §S9's rerun, M3 to M5). The copy is the step's own, under the record's lock, so no file is in `videos/` before the step that names it; the verb, the flight time and the refusal of a missing video are gone with the interval they guarded.
- [x] (2026-12-06) **Track V.** The one narrow buildability review of that revision, by the composite's holder, on `844130273`: five P1 and six P2, the copy in the step found buildable. Ten taken and one shipped as a stated limit (a refused entry's copy counts against a sibling's room, V7). The copy opens the resolved path by a traversal that follows no link and holds it to what the module saw of it when it decided (§S2; finding 1, as the holder narrowed it). Every Read the sheet raises is made in one queue, and the evidence's fourth condition is stated literally (§S3; finding 2). A call the record holds an outcome for is answered from the record before anything of it is read, and one reclaim under the lock, before admission and after the replace, takes orphans and temporary files alike, which live under `videos/` (V8, §S2, §S4; findings 3, 4 and 6). The rerun certifies nothing unless both halves ran whole (§S9; finding 5). A snapshot is exactly the measured bytes (finding 8); the lock's hold is sized by count as well as by bytes (finding 9); a directory given at launch counts only where the settings name it (V3; finding 10); and a refusal is proven by what must be absent, not by a tree that must not change (A8; finding 11). No further review of this document follows: the next is the branch's, at high.
- [ ] **Track V.** M3 — sminos: the step copies a video into the record; the record's videos; the set at version 6.
- [ ] **Track V.** M4 — sminos: the module captures a video; the earlier copy beside this version.
- [ ] **Track V.** M5 — the live case, the pull request, MAWS's rehearsal on its head, the branch review, the release.

## Words this document adds

- **The module, the step, the command.** `sminos/hooks/mods/sheet.tsx`, which runs inside the engine's process and holds the tool; `sminos sheet step` (`_step_locked` in `sminos_sheet.py`, `apply` in `sminos_sheet_step.py`), the record's one writer; `sminos`, the plugin's command, which the module starts as a process (`port.run`).
- **The set.** `sminos/types/sheet/`, the published contract MAWS pins as `test/fixtures/sheet/set/`. Track H publishes its version 5 and Track V its version 6.
- **Earlier, and the earlier copy.** For a track, an *earlier* step, module or reader is one of before that track's release. Track H's earlier copy is sminos 1.91.0 as committed at `3cc2887b5`; Track V's is the plugin Track H released, at its merge commit. Each is extracted in a test by `git archive`, as `pinned` does in `sminos/tests/test-older-cli.sh`.
- **A decision, a decider.** A decision is one answer the engine gives about a Read of a path: the check's (`$.tool.check`, which runs the other plugins' `tool.check` hooks and the settings' rules), and each thing that runs only for a call (`$.tool.call`: the other plugins' `tool.call` hooks, a settings PreToolUse hook on Read, Read's own validation). A decider is what gives one: a rule, a hook.
- **A link.** One plugin's `tool.call` hook in the chain a call passes through on its way to the engine's own tool, which each link can hand on changed and answer for.
- **A forgery.** One of the probe's guards that make a call look like what it is not: one hands the engine another path, one answers in the engine's place (§S9). **The evidence** is what the module's own hook observes of one call, by which it tells Read's own refusal, for the path it asked, from every forgery (§S3's step 4).
- **The video route.** What the module does with a reference once Read itself has refused the file as one it cannot read: §S3's steps 4 to 8.
- **The copy.** The step's read of a video file into the record's `videos/`, under the record's lock (§S2).
- **The marker.** An option's member `previewFormat` (V9).
- **The storage record.** The record a session's step writes, whose directory is named for one session and never changes; in a moved conversation it is another session's than the keeper's. `resolve_record` finds it, and its lock (`Lock`) is the one every writer of the record takes.
- **The second Mac.** A Mac that is not the owner's laptop, where anything that starts an engine runs, under the host alias the dispatch brief names.

## Verification

- This document and the MAWS side's: two adversarial reviews of the execution sections' buildability with nothing but the documents and the code (`doperpowers:adversarial-reviewer`), run by the composite's holder; both are done (Progress). Track H is dispatched on them. Track V's storage, revised to M0's outcome and the owner's ruling, is reviewed once more, narrowly, before M3.
- Each milestone: the task review of doperpowers:subagent-driven-execution at its boundary. M3 is reviewed before M4 starts (M4's module orders M3's command and step).
- **Track H's branch** (M1, one pull request): doperpowers:review-code at **medium**. It adds one member to an option and one bound. The lens: that sminos reads no Markdown for HTML anywhere; that a record no marker touched is byte for byte version 4's; that the schema, the module's model and C1's stub state one input; and that what the set now says of `put --storage` and `putStorage` is what #784's door does.
- **Track V's branch** (M3 and M4, one pull request): doperpowers:review-code at **high**. A fault here copies a file that a guard denied into a record, and from H4 to the hub. The lens: every path from an agent's `references` entry to a byte under `sheet/`, and whether each is gated by both decisions of both paths (V3), by the module's own confinement, by evidence of whose refusal it was, by the traversal and the witness of §S2 and by the signature of the bytes actually read; whether a refusal at any point, the step's among them, leaves a byte under `sheet/`; whether the bound holds across two calls; and whether a reference to a text or to an image goes through one line of code that it did not go through before.
- A fix made after the branch review is reviewed at the same rung, once, narrowly.
- The live cases are what only a running engine with a real model shows: a model, told what `preview` and `previewFormat` take, writes a marked option (M2); and a model, told what `references` takes, names a recording, and the real guards of the second Mac decide (M5).

## Constraints on every milestone

**Before the first command, in every brief made from this document.** The machine an executor works on is kept clean, and a brief says so in its first lines, above the task: nothing is installed there, nothing is built there, and no test runner, Electron app, daemon, engine or `claude plugin test` is started there (the owner's rule). doperpowers' gates run through its ci-kit (`ci-gate` from the worktree, on the pushed head; a throwaway commit for RED). MAWS's run through `scripts/ci-gate.sh <worktree> --gates static,unit,probes` from MAWS's main checkout. The set's generator (`sminos/tests/sheet-contract.gen.py`, write and `--check`) and the vectors' (`sminos/tests/sheet-vectors.gen.py`) write files and start nothing; they are run in place with `python3 -I` (the dispatcher's allowance of 2026-12-06, as for C8 and C10). Anything that starts an engine (M0's probe, M2's and M5's live cases) goes to the second Mac.

**Paid runs.** The two live cases are the only ones. Each runs under the owner's cap (V16), and its guard stops it at what is left.

**The tracks.** Track H is built, released and landed without anything of Track V's: no `videos` member, no copy, no clause of a video's, no description of one. M0 touches no file of sminos and runs beside it. Track V starts from what Track H released, cuts its set's version from Track H's, and is built on the owner's ruling of M0's outcome (V1).

**Binding inheritance.**

- §2.3, "A video": a video is captured outside Read, under every decision a Read of its path would get, and its four rules. *Every decision a Read call would get*; *the file the decision was for* (the path as written and the path resolved, both; no link followed at the copy; the open file held to what the module saw of it when it decided, which is the composite's holder's disposition of 2026-12-06 in the place of a match of device and inode: entry 32); *by its bytes, and those bytes kept* (one bounded snapshot, judged and kept); *a bound on the whole* (the record's video bytes, kept and in flight, together). Whatever cannot be established refuses the entry, and nothing of the file is left in the record.
- §2.3's capture of everything else: through the engine's own Read, check first and the call only on allow. This child changes no line of it.
- §8's "HTML runs only in an option's preview, and only in a frame": sminos stores the marker and never reads Markdown for HTML.
- X1's additive representation: a reader of an earlier build reads and answers a sheet that holds a video or a marked option. X7: the first line's grammar does not change.
- §3's one writer: every change to `state.json`, and every file put under `refs/` and put under or taken from `videos/`, is a writer of the record under its lock.
- The engine is unmodified (MAWS's charter, D-1). What this child claims of the engine is M0's outcome, for the build it was reached on, and nothing else.
- Nothing in use changes. Each milestone's "Proves" says which existing suites show it.

**The repositories' rules.**

- **Both repositories are public.** No file, test, fixture, document or commit message carries a path under a person's home, a machine's name, an account, a hostname or a socket path. Fixtures use invented paths (`/Users/me/…`) and invented ids.
- doperpowers (`sminos/CLAUDE.md` and the two beside it): every file of `sminos/types/sheet/` is written by `sminos/tests/sheet-contract.gen.py` and checked byte for byte; the plugin's version rises once for the pull request (`scripts/bump-version.sh --plugin sminos`; the `version-bump` gate); an id, name or key read from a file or a line is checked whole (`fullmatch`). Track H works in the worktree `.claude/worktrees/question-sheet-c9`, branch `question-sheet-c9`, which holds this document; Track V in one cut from `main` after Track H's release.
- M0's files are MAWS's (`spikes/protocol-probe/`), committed on a branch of their own there and merged as a spike's findings, as C0's and C7's were.

**Edges.**

- *The Task Board's B7* has landed whole in MAWS (#1039, #1065, #1068), and its sminos half is on `main` here: `sminos_task_files.py` holds the kinds' table this child reads (`kind_of`, `VIDEO_MAX`). The edge the composite names is met.
- *The set's number.* `main` holds the set at version 4 and no open pull request raises it, so Track H's version is **5**, cut from 4, and Track V's is **6**, cut from 5. If another child publishes between, the track that follows takes the next number and restates its mixes (X1).
- *What Track H builds on.* doperpowers `main` at or after `3cc2887b5`, which holds #784: `sminos sheet put --storage <id>` and `putStorage` in what `sheet version` prints. #784 left the set unedited and logged the text it owes as TECH-DEBT row 74; M1 writes it into version 5 and closes the row.
- *The plugin's version.* sminos is at 1.91.0. Other work moves it, the Task Board's B10 soon: whichever of a track's release and another lands second merges `main` and runs `scripts/bump-version.sh` again.
- *The hosted store's H4* takes a video only once this child has landed (the store design, H4's edges). Nothing here waits for it, and nothing here sends a byte to the hub.

**Facts of the code at the pins.**

- **A capture is two calls and a stat.** `capture` (`sheet.tsx`) asks `port.check` (`$.tool.check({tool: 'Read', input})`), refuses unless it answers `allow` (`checkRefusal`), then `port.readFile` (`$.tool.call`), reads the answer with `capturedOf`, and takes `abs`, `size` and `mtimeMs` from `port.stat` (`$.fs.stat(path, {resolve: true})`, whose `realPath` is the only resolving the module does). Confinement to the working directories is the check's alone: a path outside them answers `ask`, which is refused.
- **`capturedOf` keeps a text or an image and refuses the rest.** A guard's denial arrives as `deny`; a failed Read as `isError: true` with its text; anything else is `Read returned a <type> result, which the sheet does not keep`.
- **The module writes text, at most 4 MiB a file.** `port.write` is `$.fs.write(path, text)`; `STAGED_MAX` is that bound, applied to an image's base64. The module has no binary write and no delete. It starts the command with `port.run` (`$.process.run`, `STEP_TIMEOUT_MS` = 20 s, at most 4 MiB of the child's output).
- **A call is staged, then ordered.** `askCall` runs a call's entries in order and an entry's references in order, stops an entry at its first refused reference, and stages only an entry none of whose references was refused: each body as `<staging>/<callId>/ref-<n>-<m>`, the entry as `entry-<n>.json`, and `call.json` last. The staging is `sheet/.staging/<session>/`, under the sheet's directory.
- **The step reads the staging under the record's lock.** `_normalize` reads `call.json`, `_capture` reads each staged body whole into memory, `capture_error` admits the kinds `text` and `image`, `reference` names a body by its SHA-256 and hands it back in `writes`, and `_step_locked` writes each through `_write_file` (a temporary file, synced, replaced into place) before it replaces `state.json`. `apply` reads no file.
- **Nothing removes a body, and a call's staging outlives its step.** A file under `refs/` stays for the record's life. `_sweep` removes `.tmp-` files in the record and staged files older than a day (`STAGED_AGE_S`). `_step_locked` hides a call's staging directory when the call is acknowledged, which a later step's `acked` says, and at a start; until then every file staged for the call stays, a refused entry's among them.
- **The step keeps an option by a list of four names.** `entry_shape_error` refuses an option with a member outside `label`, `description`, `preview`, `recommended`, and `question_of` copies those four. The module's `check` walker denies the whole call for any member the schema does not list.
- **The bounds are the schema's, inline.** `preview` and `context` carry `maxLength: 8000` in `INPUT_SCHEMA`, counted in code points by `check`; a call that fails the schema is denied whole. `entryProblem` holds the rules that refuse one entry alone.
- **The set's schemas are closed, and MAWS's reader is not.** `state.schema.json` and `show.schema.json` state a stored reference as one of two closed shapes (`kind` `text` or `image`) and an option as a closed object. To MAWS a stored reference is a discriminated union of the same two kinds inside loose objects (`StoredReferenceSchema` in `src/shared/sheet/model.ts`): a third kind fails the whole record (`UNREADABLE.schema`), and a member it does not know on a question or an option is taken.
- **The digest's value names four members of an option and seven of a reference.** `bound_value` (`sminos_sheet.py`) and `boundQuestion` (`src/shared/sheet/bind.ts`) project an option as `label`, `description`, `preview`, `recommended` and a reference as `sha256`, `path`, `kind`, `lines`, `startLine`, `numLines`, `mediaType`. A new member of an option or of a question is outside it.
- **`show` prints no preview and no kind.** `text` prints an option as its place, its label and `(recommended)`, and a reference as `file: <path>[:a-b]` with `(changed since asked)`. `model` (`--json`) copies the stored question whole and adds `changed` to each reference.
- **What the model is told of a question it asked names no preview and no reference.** `answer_line` composes an envelope's line from the picked labels and the human's text; `question_line` composes a start context's from the id, the revision, the asker, the header, the question and the option labels.
- **C1's stub is held to the module in a gate, and its own suite is not.** `sminos/tests/mods/test-sheet-step.sh` (the `sminos-mods` gate) holds `INPUT_SCHEMA` equal to the set's `tool-input.schema.json` and each field description equal to the stub's (`FIELD_DESCRIPTIONS` in `tests/output-styles/question_sheet.py`). `tests/output-styles/test-question-sheet-logic.py` runs in no gate.
- **A link of another plugin wraps a call, and can change both ends of it.** A `tool.call` hook is handed the call and a `next`. devcloud's secrets guard (`devcloud/hooks/mods/secrets.tsx`) hands `next` another input where it restores a handle into an argument, and answers in `next`'s place where it scrubs: a Read's failure that carries the guard's notes comes back as `deny`. A hook's `next.trace` names the plugin of every link beneath it and shows whether the dispatch reached the engine (`sminos/hooks/mods/bridge-place.tsx`), and a plugin's own hooks do not run on a dispatch that plugin raised (the modules' `README.md`). What `$.tool.call` answers beside `deny`, `isError`, `result` and `text` is recorded nowhere.
- **The check's `allow` is the session's permission, not a place.** It is answered from the rules and the mode in force. P3 saw `ask` for a path outside the project in the default and the auto mode, and tried no broad allow rule, no bypass mode and no added working directory. Of the session's directories the module reads its working folder (`port.cwd`, `$.session.cwd()`); the bridge reads `permissions.additionalDirectories` from the settings' files, which its own comment calls a projection of the files and not the live session's rules (`settingsCut` in `bridge-reads.tsx`).
- **The module can read the engine's build** (`$.session.version()`, as `bridge.tsx` does).
- **An answer takes its question off the record, and three writers change the open questions.** `accept` removes the question, and what is kept of it (`closed_base`) is how it closed, when, its revision, its asker, 200 characters of its text and its header. The writers are the step (`apply`), the fallback (`fall_back`, performed by `_fallback`), which withdraws every open question at once, and a record's removal (`remove_record`).
- **A record's directories are a fixed list.** `RECORD_KINDS` names `refs`, `texts` and `uploads`, and `record_problem` refuses a record where one of them is a link. An earlier step and MAWS's reader look at no other name in a record.
- **The door takes a storage session, since #784.** `sminos sheet put --storage <id>` names the record whose directory is that session and no other: no pointer is read and no address resolved, it goes alone (beside a member or `--session` it is a usage error, nothing appended), and it takes an engine session's id. The bridge is asked for verdicts only where the record's keeper's own address names that record; otherwise the lines read `queued`. `sminos sheet version` prints `"putStorage": true` beside `set`, with a session and without; an earlier door refuses `--storage` with its usage error. Both run ahead of the migration. The set does not state either, and `test_version_prints_its_examples` no longer compares the version's examples whole.
- **A standalone check carries no call id.** In C0's fixture `qsheet-p3-capture.jsonl` a decider's log for a `$.tool.check` has no `tool_use_id`; one for a `$.tool.call` has an id of the form `toolu_plugin_…`. A settings deny rule runs no hook: what shows it is the `rule` in the check's answer.
- **The probes' gate holds the sheet's fixtures by prefix, and C7's scenario is the second Mac's method.** `spikes/protocol-probe/fixtures.test.mjs` has a block for `qsheet-c5-m1-` and one for `qsheet-c7-`, each asserting its journals ordered, their replies correlated, contained under `/tmp`, with nothing left running and no path or socket of the machine. `scenarios/pass3/qsheet-c7.mjs` names the engine's binary and the feature-gate cache by knobs (`QC7_ENGINE`, `QC7_FEATURES`; function hooks need the gate `tengu_plugin_hooks_modules` and `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`), keeps every launch's work folder, home and configuration directory under one scratch root in `/tmp`, refuses a work folder under the invoking account's home, and routes the engine to the scripted model on loopback. A bare `claude` on the path is whatever engine that machine installed.
- **What C0's P3 showed** (engine 2.1.331; `findings-qsheet-c0.txt`): the check runs the other plugins' `tool.check` hooks and the settings' deny rules; the call runs them again, the other plugins' `tool.call` hooks and a settings PreToolUse hook on Read, which never runs for a check; a plugin's Read enters the session's read state, and a compaction attaches what it read to the model's context. Nothing in either repository records what Read answers for a video.

## Decisions settled at authoring

A decision keeps its number. V9 to V13 and V19 are Track H's, V11 and V12 naming Track V's part of the same thing; V1 to V8, V14 and V18 are Track V's; V15 to V17 are both's.

### Track H

**V9 · The marker is `previewFormat`, which takes `"markdown"` or `"html"`.** An option says how its `preview` is read by a member that names the format. The composite's writer ruled a member of the option's own and left its name. A name that says what it describes, with the default spelled as a value, is chosen over a bare flag (`html: true`) for the model's sake: the schema is what the model reads, and a model that writes the default out must not have its whole call denied for it. The record keeps the member only where it is `"html"`, so a record no HTML touched is byte for byte version 4's, and a reader has one test (`previewFormat == "html"`). A marker with no `preview` is refused for that entry alone. Markdown is never read for HTML, in sminos or anywhere: the marker is the one way.

**V10 · A preview marked HTML is at most 20,000 characters; a Markdown preview keeps its 8,000.** Three mockups were written for this document as an agent writes them to compare directions for an interface, each one whole document with its style and its script inline, none trimmed and none padded, and measured (MAWS, `test/fixtures/sheet/html-previews/`):

  | mockup | what it is | characters | UTF-8 bytes | as a JSON string |
  |---|---|---|---|---|
  | `settings-tabs.html` | settings as tabs and cards, saving as it goes | 7,341 | 7,343 | 7,515 |
  | `settings-sidebar.html` | the same settings behind a sidebar, with Save and Discard | 9,222 | 9,222 | 9,477 |
  | `usage-dashboard.html` | tiles, a bar chart drawn by script, a sortable table | 11,341 | 11,345 | 11,641 |

  Two of the three are past 8,000, so today's bound refuses real mockups. All three are under 20,000 with at least 43% to spare. So B7's figure for a task's body fits, and an agent learns one figure for both surfaces. It also holds from above. A frame's document is at most 256 KiB (`SEALED_DOCUMENT_MAX`), and 20,000 characters are at most 80 KB. An entry is one staged file of at most 4 MiB, and twelve options at the bound are under 1 MB of it. And a question whose twelve options each carry a preview at the bound, in ASCII, encodes to about 270 KB, under a page of MAWS's remote view (512 KiB less 4 KiB) and under the hub's record (512 KiB); at 40,000 it would not, so 20,000 is also the largest round figure that keeps a full question whole on every surface. A question heavy in other scripts can still pass those two and arrives as a stub there, as any oversized item does.

  The schema's `preview` rises to `maxLength: 20000`, and the 8,000 for a Markdown preview becomes a rule of the entry (`entryProblem`), which refuses that entry alone and says why. Stating it in the schema would take a `oneOf` of two option shapes, whose failure the model reads as a denial of its whole call with no sentence that names the bound. One behaviour moves with it and is accepted: a Markdown preview of 8,001 to 20,000 characters was a denial of the whole call and is now a refusal of its entry alone, with the reason, while the call's other entries apply.

**V11 · `show` says what a thing is and prints none of it.** The human print gains a mark for each track and nothing else. Track H: an option whose preview is HTML ends `  (HTML preview)`, after `(recommended)` where it has both. Track V: a video prints as `  video: <path>` in its place among the `file:` lines, with `(changed since asked)` as a file has. `--json` carries the stored question as it is, `previewFormat` and, from Track V, `videos` among it, with `changed` on each video as on each reference. Videos are not folded into `references` there, for V5's reason: `show.*.json` is what a reader's model is held to.

**V12 · The field descriptions say what the interface takes.** Each sentence in use stays word for word, and definitions are added after it (§S5). Track H's state the two values of the marker, the bound on an HTML preview, and what a frame is and is given, in B7's words for the same frame. Track V's state the three types and the bound for a video and how a Markdown image places a reference. None says when to use any of it, so no behaviour run is asked for them (X7), and C1's stub takes the same texts with each track.

**V13 · The model sees nothing new.** Confirmed in the code: an envelope names the picked labels and the human's text (`answer_line`), its block names picks by place, and a start context lists the id, the revision, the header, the question and the labels (`question_line`). Neither reads a preview, a reference or a video, so neither changes, and the set's examples hold it (§S7). What the model does see is the tool's schema and descriptions (V12) and, in a call's result, the reason an entry was refused. For Track V a third thing is M0's to show: that the Read call the video route makes leaves nothing for a compaction to attach.

**V19 · Track H's set states the door's storage address.** doperpowers #784 gave the door `put --storage <id>` and `sheet version` its `putStorage`, and held their text for the set's next version (Edges; TECH-DEBT row 74). Version 5 is that version, so M1 writes both into the set as the door does them (§S7), puts `putStorage` into the version's two examples, has `test_version_prints_its_examples` compare them whole again, and closes the row. Nothing of the door changes here.

### Track V

**V1 · The route is a real Read call, read by evidence of the module's own, under the decisions the engine gives it.** The composite's first rule starts, as advice, from a real Read call: copy only when the call's sole refusal is Read's own refusal of a file it cannot read, reached after every decision that runs only for a call. A refusal that reads like Read's proves less than that. A link of another plugin wraps the call (Facts): it can hand the engine another path than the one asked for, and it can answer in the engine's place. So three things had to be established, and none of them from the answer's wording: whose answer the refusal is, for which path the engine gave it, and which deciders ran before it.

M0 established them on engine build 2.1.337, in both kinds of session (MAWS, `spikes/protocol-probe/findings-qsheet-c9.txt`, with the fixtures it cites):

- *Authorization: no.* A Read call runs, in this order: the other plugins' `tool.call` links; then Read's own input validation, which refuses an MP4, a QuickTime and a WebM file by its name; and only for a file validation lets through, the other plugins' `tool.check` hooks as a call runs them again, and the settings' PreToolUse hooks. So for a recording's call a link runs and its denial is what the call answers, and a settings PreToolUse hook on Read never runs. Nothing a plugin can raise asks that hook: it runs for no check either. The standalone check runs the other plugins' `tool.check` hooks and the settings' rules for a recording's path as for any path, and a settings deny rule binds there and nowhere else, since `$.tool.call` reads a text that a deny rule covers.
- *Provenance: pass.* The module's own `tool.call` hook on Read is dispatched for a Read call the module raises from inside a dispatch of its own, and sees the path it was handed; its `next.trace` ends, for a call that reached the engine, at the engine's own entry, with what the engine received and what it returned. Every forgery shows there, or is turned by the host into an error of its own that is no refusal of Read's.
- *Compaction: pass.* The model's request after a compaction that follows the three recordings' calls holds nothing of them.

That is outcome B. The owner ruled it on 2026-12-06 (entry 1: "Accept, state the limit"): **a video is copied under every decision the engine gives a Read of that path, which are the check's and each decision the engine runs for the call itself. A settings PreToolUse hook on Read guards no video, and that is a stated limit.** So the route is on, for the builds V18 names, and a video is copied only where all of these hold:

1. the check answers `allow`, for the path as written and for the resolved path (V3): the other plugins' `tool.check` hooks and the settings' rules, a deny rule among them;
2. the call, for each of the two paths, is denied by no link: another plugin's `tool.call` hook that denies is what the call answers, and refuses the video;
3. the call's answer is, by the evidence of §S3's step 4, the built-in Read's own refusal, of the path the module asked;
4. the module's own confinement holds (V3), and the bytes are a video's (V2).

The limit is written where a person and an agent meet it: in the tracker, in the capture's paragraph of the modules' `README.md`, and in `sminos help` (M4). Outcomes C and D did not arise.

A route that asks the check alone was weighed and lost in the composite (P3: a settings PreToolUse hook never runs for a check); on this engine it would ask the same deciders but one, another plugin's `tool.call` link, which the real call does ask. A route that reads the settings' files to learn whether any hook on Read exists, and refuses a video where one does, was weighed and lost: the files are a projection and not the live session, and a plugin's hooks are not in them (the bridge's own words for its read of them), so "none exists" cannot be established.

**V2 · What sends a reference down the video route is Read's own refusal, and on that route the bytes decide.** The input has no marker for a video and the module reads no extension. A reference goes through Read as every reference does. Where Read answers a text or an image, it is captured as today, whatever the file is called and whatever it holds: a recording under a name Read reads as text is kept as Read gave it, or refused by Read's own bound. Where Read itself refuses the file as one it cannot read, which V1's evidence shows and the answer's text alone never does, the reference is a video candidate, and the step then judges the bytes it read: a video's signature keeps it, anything else is refused with Read's own reason. So a name can decide that a file is *not* copied (Read read it) and never that it *is*: a `.env` renamed `demo.mp4` is refused by Read as a binary file and then refused by its bytes. M0 saw both halves on the engine: Read decides by the name alone, so a recording under a `.txt` name is read to the model as text, and a text under a `.mp4` name is refused as a binary file.

**V3 · Both paths get both decisions, the module confines the resolved path itself, and a video takes no range.** For a video candidate the module resolves the path (`port.stat`'s `realPath`). The engine decides a link on its name as written: M0 saw a guard handed the link's name and never the target's, a link to a denied recording allowed, and a denied name that leads to an allowed recording denied. So where the resolved path differs from the path as written, the check and the call are made again for the resolved path: the check must answer `allow`, and the call must end in the same refusal of Read's own, under the same evidence. Where it does not, because a guard denies the resolved path or because Read reads the resolved file as text, the entry is refused.

  The check's `allow` is not confinement. It is the session's permission: M0 saw `allow` for a recording outside the project under a broad allow rule for Read and in the bypass mode, and `$.tool.call` itself reads outside whatever the check said. §2.3 binds that a video outside the session's working directories is refused, judged on the resolved path, so the module judges that itself, against what M0 found a module can establish:

  - the session's launch folder, `$.session.root()`, which does not move (`$.session.cwd()` follows the shell and is not used for this);
  - each directory the settings' files add, as `$.settings.read()` names them.

  The resolved path must lie inside one of those, each compared resolved, and a path equal to a directory's own is not inside it. A directory added while the session runs is not among them, and a video under it is refused though the check allows it: one the host adds over the wire raises nothing a module hears, and a terminal's `/add-dir` reaches a hook only as it happens, so a module loaded afterwards has missed it. A directory given at launch (`--add-dir`) counts only where `$.settings.read()` names it. M0 did not observe whether it does, so M5's live case and the probe's rerun each record it (§S9), and until one shows it named, a video under such a directory is refused. One that cannot be established is not one. Hearing the terminal's addition was weighed and lost: it would count a terminal session's added directory and never a MAWS-run session's, and would not survive a reload of the plugin. Where the module cannot read the launch folder, every video is refused. An agent whose recording lies elsewhere copies it into the project, as the clause tells it. A text and an image are confined as they are today, by the check: Read reads them, and its own permission is the rule for what it reads.

  A reference to a video that names `lines` is refused: a range has no meaning for a recording.

**V4 · The copy is the step's, under the storage record's lock, straight into the record.** The module cannot write bytes or delete a file (Facts), and a video is up to 64 MiB, so the copy is the command's. It is the step's own act and not a verb of its own: the step that applies a call reads each video the call names from its resolved path, under the record's lock, and puts it in the record's `videos/` in the same pass that writes the question naming it (§S2). So no file is in `videos/` before the step that names it, and what follows from that is most of the design: nothing waits between a copy and its naming, so no rule is needed for a copy whose step never came, for a step whose copy is gone, or for how old a file must be before it may go.

  A verb of its own, which the module would order before the step and which would copy under the same lock, was weighed and lost for two reasons the code gives. A file it had copied would lie in `videos/`, named by nothing, until its step; reclaiming such files safely needs their age, and an age is read from the filesystem's clock, which the set's fixtures and the vectors cannot fix as they fix the step's `now`, so no `after/` tree could say what a reclaim leaves. And every rule that form still needed (the flight time, a step refusing an entry whose video is gone, a refusing step taking another call's file) was a rule about that interval. Copying into the session's staging, with room reserved there, and moving the file at the step lost for the same kind of reason, with a second count beside the record.

  Two things are settled against the code. *Who makes the record's directory:* a call's step is refused where the session has no record (`no-record`: "only a start makes one", `_step_locked`), so a copy is only ever made into a record a start has made. *How long the lock is held:* for the copies of one call. Two things size it, the bytes, which the bound (V7) holds to 256 MiB, and the count, since a call can name 160 files and each is opened, synced and renamed. M3 measures both beside a door that is waiting (§S2), and the result is a sizing: it says whether one call needs a limit of its own, and guarantees no wait. A door that waits past its ten seconds (`LOCK_WAIT_S`) answers busy and its caller asks again, as today. The step's own bound in the module is raised for a call that names a video (M4), since twenty seconds was set for a step that copies nothing.

**V5 · A video is kept in a member of its own, `videos`, and never in `references`.** X1 binds that an earlier reader still reads the sheet. To MAWS at every earlier pin a reference of a third kind fails the whole record (Facts), so a video in `references` would blank a sheet for one recording. A question is a loose object to that reader, so a member beside `references` passes it. Three more things follow from the same choice and are why it is this one and not a `kind: "image"` with a video's media type, which was weighed and lost. No entrance of an earlier MAWS can serve a video's body, since each resolves a hash against `references` alone. The digest of a question is the same with its video as without (Facts), so an earlier phone's Send is not refused for a digest that does not meet. And a record no video touched is byte for byte what version 5 writes. A video carries its `place` among the entry's references as written, from 1, so a reader lays the two lists out as the agent ordered them.

**V6 · A video's bytes are in a directory of their own, `videos/`, each file named by its hash.** The name is the SHA-256 of the bytes, so the same recording named by two questions is one file, and a copy repeated is the same rename again. `apply` still reads no file: it is handed the copy's facts and answers a move (§S4).

  The directory is new, and is not `refs/`, because of who may remove what. A body under `refs/` is never removed, and a video's must be (V8). Kept among the bodies, a video could be told from them only by its first bytes, and a writer that removed whatever looked like a video would one day remove a text that Read had captured from a file beginning like one. Under `videos/` ownership is by place: every file there is a video's, written and removed by the record's writers alone, and `refs/` is never listed. An earlier step and an earlier reader look at no name they do not know (Facts), so the directory does not exist for them. `RECORD_KINDS` gains it, so a record whose `videos` is a link is refused as one whose `refs` is.

**V7 · A record's videos are bounded at 256 MiB together, as the bytes on disk in `videos/`, judged by the step before it copies.** `VIDEOS_MAX = 256 * 2**20`, beside `VIDEO_MAX` (64 MiB a file, B7's and the hub's bound for one). It is four recordings at the bound for one file and dozens of ordinary ones; it is an eighth of what B7 allows a whole machine's board, because a record is one session's and every byte of it is also the hub's under R26. Before it copies a video, the step adds the sizes of everything in `videos/`, its own temporary files of this call among it, and the video's own size, and where that passes the bound the video's entry is refused alone. What an earlier step left behind is not in that sum: the reclaim has run first (V8). The step holds the lock from the sum to the write, so two calls cannot both pass.

  Two costs of judging before a byte is written, where judging after would copy first; both are stated limits and go in the tracker. The sum is taken before the call's own changes, so a revise that drops a large recording and names another is judged with both, and near the bound is refused, and says how much the sheet holds. And a video the step has copied counts until the step ends, also where its entry is then refused for a reason of its own (a revise of a question that has closed): at a full sheet such an entry can take the room of a sound entry later in the same call, which is refused and asked again.

**V8 · A video leaves when no open question names it, by one reclaim that every locked writer runs.** The reclaim is one function: under the record's lock, given the state as it was read or written under that lock, it removes everything in `videos/` that no open question of that state names, a temporary file among it. It reads the state and the directory and nothing else, takes no account of a file's age, and running it again only finishes it. It is safe because nothing is in `videos/` that a step did not put there under the same lock (V4).

  It runs twice in a writer. *Before admission:* before a step copies anything, with the state it read, so what an earlier step left (a temporary file of a copy that died, a file moved in whose question was never written) is gone before the bound is summed and cannot be counted. *After the replace:* with the state the writer wrote. The writers are every step, one that changed nothing among them, since it skips its replace and must still finish what an earlier one left; a start; and the fallback under its lock. Two things are not writers for this and reclaim nothing: the fallback's answer for a record that had already fallen back, which is read outside the lock, and the log's projection (`_project_once`), which changes no open question.

  A surface serves a file's bytes only for an open question, so once a question is answered, dismissed, withdrawn or revised without the recording, nothing can ask for those bytes again. A file two questions name stays until neither does. A record's removal takes the directory with the record. This is also the hub's rule for the same bytes (the store design, section 7: served through their question while it is on the sheet).

  A video the step refuses is never a file under its hash: its bytes are in a temporary file under `videos/` while they are judged, and that file is removed in the same step, whatever became of the entry.

**V14 · A video is copied whole.** No derivative of the pictures and the sound is made. The composite's reasons stand against the code: a file that is a video by its bytes and also holds a secret's value has to be made by something that already held the value; what a recording shows is the larger exposure, and the owner accepted it (R26); and a derivative needs a transcoder on every machine that captures, where the plugin today needs Python's standard library and nothing else. One thing the code adds: the hub names a video by the SHA-256 of its bytes and the Mac serves the same bytes under the same name, which a derivative made on each machine would not give.

**V18 · The route is on only for an engine build the probe proved, and a rerun of the probe is how a build is added.** The order a call's decisions run in is a fact of one build of the engine, and the engine changes weekly. The module holds the builds the probe's facts were shown on (`VIDEO_ROUTE_BUILDS` in `sheet-model.tsx`; its first entry is `2.1.337`, each entry with the date and the run it rests on) and reads its own engine's (`$.session.version()`'s `version`). On any other build a video candidate is refused, with a clause that says the build is not one the sheet has verified. The owner ruled that this stands (2026-12-06, entry 26: "Off until reprobed"): after an engine update a video is refused until the probe has been run on the new build and a release of the plugin names it. A route left on across builds would rest a binding rule on an order nobody had looked at. The rerun is one command, run in the second Mac's weekly live round, and what its answer becomes is §S9's "The rerun".

### Both tracks

**V15 · X1's rule is published as files, and the earlier copy is pinned by commit.** Each fixture new in a version holds `earlier.before.json` and `earlier.after.json`, the model a reader of the version before computes from the same record, as C10's J10 set the form. That model is not the question with the new members taken out. An earlier reader copies a stored question whole (`model` here, `modelOf` in MAWS), so `previewFormat`, and in version 6 `videos`, are in it as stored, a video with no `changed`; what an earlier build lacks is the drawing, which is MAWS's to show. The earlier copy's `sminos sheet show --json` is held to what §S8 says of it here, and MAWS's reader as it stands is held to the files there, so the same bytes state the rule and prove it in both repositories. Each version has one fixture that is the acceptance's own sheet, on which every mix is run: `mixed` in version 5 (a question with marked options and one with neither) and `mixed-video` in version 6 (those two and a question with a video). The earlier copies are named under Words; each is run as a process through its own launcher.

**V16 · One live case a track, under the owner's cap of US$0.50 for the child.** `live-sheet-check.py` gains two cases, each on the second Mac, on Haiku. `html-preview` (M2): the model is asked for a question with two options whose previews are small HTML documents, and the record is read for the marker. Estimate US$0.03. `video` (M5): a handful of short turns in which the model is asked to put a question with a recording, with the owner's secrets guard loaded (`--guard-plugin`) and a settings PreToolUse hook on Read. Estimate US$0.05. The MAWS side's two live runs are estimated at US$0.18. Earlier children spent between US$0.01 and US$0.12 of caps of US$0.25 to US$0.50, and the owner approved **US$0.50 for all of this child's live runs together** (2026-12-06). Track H's runs, here and in MAWS, are given at most US$0.20 of it, so that Track V's are left at least US$0.30; each rig's guard holds what it is given. The refusals that need no model are proven by the suites and by M0, not live.

**V17 · The plugin's version rises once a pull request.** Each track's pull request changes shipped files, and the `version-bump` gate compares the head with its base: M1 raises it for Track H and M3 for Track V. Each is a minor rise, since the tool's input gains a member or a kind of file. Where another change lands first, the bump is run again on the merge (Edges).

## Interfaces and Dependencies

### §S1 · The record's new members and directory (M1 publishes the marker; M3 the videos; MAWS reads both)

An option gains one optional member in Track H, and a question one in Track V with a directory beside it. Each is written only where it holds something, so a record the track's addition did not touch is byte for byte what the version before writes.

    option."previewFormat": "html"                                            absent for Markdown                       (version 5)

    question."videos": [ { "place": <int ≥ 1>, "path": "<as the agent wrote it>", "abs": "<the resolved path>",
                           "sha256": "<64 hex>", "bytes": <int ≥ 1>, "kind": "video",
                           "mediaType": "video/mp4" | "video/quicktime" | "video/webm",
                           "size": <int>, "mtimeMs": <number> } … ]          ordered by place; absent where none       (version 6)
    videos/<sha256>      in the record's directory: a video's bytes, whole; made at the record's first video

`place` is the reference's place in the entry's `references` as written, from 1; the entry's other references keep their order in `references`. `bytes` is the length of the bytes kept and `size` the file's size when it was read; they are equal, and both are kept because a reference has both and "changed since asked" reads `size` and `mtimeMs`.

A call's staging is as today. A video is not staged by the module: `call.json` names it in its entry's `captures`, in the references' order, by where it is and by what Read said of it, and the step copies it (§S2):

    { "ok": true, "kind": "video", "path": "<the resolved absolute path>", "size": <int>, "mtimeMs": <number>,
      "readRefusal": "<Read's own text for the file>" }

`path`, `size` and `mtimeMs` are what `port.stat` gave the module for the file when it decided (its `realPath`, its size, its time): the witness the copy holds the file to (§S2).

### §S2 · The copy, in the step (M3)

The step that applies a call copies the videos it names, under the record's lock, while it reads the call's staging (`_normalize`, `_capture`).

*A call the record holds an outcome for is never read again.* That is asked first, before anything of the event is normalized, whether the call's body is staged or given inline: such a call is answered from the record and nothing of it is opened or copied. A call with no recorded outcome runs anew, from the paths and the witnesses its staging holds, with no promise that it meets what an earlier try met. The module comes to those two by one road each: where a step did not answer, it settles the call, and a settle answers the recorded outcome where the step had committed, and forecloses the call where it had not, so that the agent calls again under a new call and new decisions. Only a caller that orders the same call again by hand runs it anew.

*Before the first copy*, the reclaim runs with the state the step read (V8). Then, for each video capture, in the call's order:

1. The path is opened by a traversal that follows no link: from the root, each directory by its name under the one before it (`O_NOFOLLOW | O_DIRECTORY`, `dir_fd`), and the last name as a file, read-only, without following a link and without blocking. The path must be absolute and hold no `.` or `..`. A name on the way that is a link or no directory, and a last name that is a link or no regular file, refuses the video: the module handed over the resolved path, so a link anywhere on it means it changed since the decision.
2. The open file is held to the witness: its size and its modification time (`fstat`, the time compared in whole milliseconds) must be what the capture says the module saw. Either differing refuses the video, and the agent is told to call again, since a recording still being written is the usual cause.
3. The size past `VIDEO_MAX` is refused with the bound, and nothing of it is read.
4. The sizes of everything in the record's `videos/` and this size are summed; past `VIDEOS_MAX` the video is refused (V7).
5. One snapshot is read from the open file and written, as it is read, to a temporary file in the record's `videos/` (`.tmp-<random>`, mode 0600, exclusive), its SHA-256 taken on the way and the file synced. The snapshot is exactly the measured bytes followed by the end of the file: fewer, or one more, means the file changed under the read, and is refused. The first 64 bytes are a video's by `kind_of` (`sminos_task_files.py`, the one signature table; its images are not this step's), or the video is refused with `readRefusal`, Read's own words for the file.

A video that passes is handed to `apply` with its facts (§S1's members: `abs` the path, `size` and `mtimeMs` the open file's, `bytes` the snapshot's length, which is the size) and its temporary file. A video refused at any of the five is handed on as a refused capture with its clause, and its entry is refused as an entry with any refused reference is; whatever of it was written is removed at once.

At the write: each applied entry's temporary file is renamed to `videos/<sha256>`, over a file of that name where there is one, before `state.json` is replaced; the temporary files of every entry `apply` refused are removed; and after the replace the reclaim runs again, with the state written. `videos/` is made where it is not there (mode 0700), by the first step that copies.

*What the traversal and the witness do not tell.* Every decision the module took was of a path, as the owner's ruling has it, and the copy shows that the file at that path, reached through no link, has the size and the time the module saw. A different regular file put at the same path meanwhile, with the same size and the same time, is copied as that path's file. That is a stated limit, for the tracker.

A fixture and a vector give a step its event inline. There a video capture holds its bytes inline, as an image's does, with its facts, and the step writes them under `videos/<sha256>` as it writes a body. The set's contract is proven on those; the traversal, the witness and the snapshot are proven on real files (M3).

*The lock's hold.* A test in the suites' third part (`run_suites_c`) measures, on the gate's runner and beside a door that is waiting on the same record, how long that door waits while a step copies: once at the most bytes one call can copy (256 MiB in four files), and once at the most files (160 small recordings in one call). It prints both figures and asserts nothing of them, and they are written into Progress. Where either is over half the door's wait (five seconds), one call's videos are limited by a constant, in bytes or in number as the figure says, and an entry past it is refused alone (`this call copies more video than one call may; ask it in a call of its own`). The result is a sizing on one runner, not a promise about a wait, and the copy is not taken out from under the lock, where its bytes would be on disk and uncounted.

### §S3 · The module's capture (M4)

`capture` gains nothing for a text or an image: steps 1 to 3 are today's, and a reference that Read answers leaves the function where it does now.

1. `readInput`, then the check: anything but `allow` refuses (today's).
2. The Read call (today's).
3. `capturedOf`: a text or an image is the capture (today's), whatever path a link handed the engine, as it is today. A denial or any other failure refuses with its reason (today's): a link's denial is such a denial, and the host's own error for a link that answered in the engine's place is such a failure.
4. *Only where the call's answer is Read's own refusal of a file it cannot read, shown by the evidence.* The evidence is what a `tool.call` hook of the module's own on Read observed of this one call, and all four must hold (M0's findings state them, and the test is written from them and from nothing else):
   1. the module raised the call from inside a dispatch of its own, and its hook ran exactly once, with the module's plugin named as the one that raised it (`next.origin`), while the call was awaited. Every Read the sheet's module raises is made in one queue, one at a time, a text's and an image's first Read as much as a candidate's second, across every call of the tool in flight: two of the sheet's Reads in flight together would both be dispatches the plugin raised, the same path among them, and the hook could not say which was which;
   2. the path the hook was handed (`e.file_path`) is the path the module asked;
   3. the hook's `next.trace` ends at the engine's own entry (`{plugin: "engine", tier: "core"}`), and the path that entry `received` is the path the module asked;
   4. what that entry `returned` is exactly `{isError: true, ref, result, text}`, its `result` and `text` Read's refusal of a binary file as the fixtures hold them, the extension aside; and what `$.tool.call` answered the module is exactly `{isError: true, result, text}` with the same `result` and `text`: the engine's answer less its `ref`, and nothing beside.

   The first two catch a link outside the module, which skips the hook or hands it another path; the last two a link beneath it. A hook that ran twice for the call, which a link calling `next` twice would cause, fails the first. The test is one exported function of `sheet-model.tsx` that takes the answer and what the hook observed; an answer worded as the refusal without all four is no candidate, and the entry is refused with the clause that says its refusal could not be shown to be Read's own. On an engine build that is not in `VIDEO_ROUTE_BUILDS` the reference is refused with that clause instead, and the hook's observations are not consulted (V18). Otherwise it is a video candidate. One that names `lines` is refused (V3).
5. `port.stat` for the resolved path. Where it differs from the path as written, the check and the call are made for it, and must answer `allow` and the same refusal under the same evidence (V3).
6. The resolved path must lie inside the session's launch folder or a directory the settings' files add, each compared resolved; otherwise the entry is refused (V3).
7. The candidate's capture is its resolved path, the size and the time `port.stat` gave at step 5, and Read's own text from step 2 (§S1). Nothing of it is read or written by the module.
8. The entry is staged as today, each video named in `captures` in its place. The step ordered for a call that names a video is given a longer wait than `STEP_TIMEOUT_MS` (a named constant, 60 s), since it copies.

Bytes that are no video's are refused by the step in Read's own words, so an agent reads the sentence it would read from Read.

### §S4 · The step and the record's other writers (M1 for the marker; M3 for the videos)

*Track H.* `entry_shape_error` admits `previewFormat` on an option, one of the two values; `entry_problem` refuses one without a `preview`; `question_of` keeps it only where it is `"html"`. The preview's bounds are the input's and are not the step's (the record states structure).

*Track V.* `capture_error` admits a third kind, `video`: `{ok, kind, path, size, mtimeMs, readRefusal}` from the module, or with its bytes inline. `_normalize` asks first whether the record holds the call's outcome, for a staged call and an inline one alike, and reads nothing of one it does (§S2). `_capture` makes the copy and hands `apply` the facts or a refused capture. `apply` reads no file; it keeps a video in the question's `videos` with its `place`, and answers one thing beside `writes`:

    moves:  { "videos/<sha256>": "<the temporary file's name under videos/>" }      performed before state.json is replaced

The reclaim (V8) is one function, called under `Lock(storage)` with the state read or written there. `_step_locked` calls it before a call's copies and again at its end, after the moves and the replace, and also where the step changed nothing and replaced nothing. `_fallback` calls it under its lock after its replace, and not on the path that answers, outside the lock, for a record that had already fallen back. A start is a step and calls it as one. `_project_once` does not. None of them lists `refs/` or reads a file's bytes to decide. `RECORD_KINDS` gains `videos`, a directory. A revise replaces a question whole, as today: its videos are those of the new entry, copied again, and where the bytes are the same the rename lands on the file that is there.

### §S5 · The tool's input, its descriptions and its clauses (M1; M3)

*Track H.* `INPUT_SCHEMA`'s option, and the set's `tool-input.schema.json` at version 5:

    preview:       { type: 'string', maxLength: 20000 }
    previewFormat: { type: 'string', enum: ['markdown', 'html'] }

`entryProblem` gains, each refusing its entry alone: a `previewFormat` on an option with no `preview` (`an option's previewFormat needs a preview`); and a preview longer than 8,000 characters on an option whose `previewFormat` is not `"html"` (`a Markdown preview is at most 8,000 characters`). The rule that a preview needs a single-select question covers both formats, unchanged. Both clauses are listed in `grammar/result.md`. `FIELD_DESCRIPTIONS`, and the stub's, word for word (the first sentence of `preview` is today's):

    preview:       Optional Markdown shown beside the focused option (single-select only). At most 8,000 characters. With previewFormat "html" it is one HTML document instead, at most 20,000 characters, drawn in a frame of its own, as tall as its content, where scripts run and reach the web over https (in the app, the public internet alone), and a web link pressed opens in the human's browser. The frame has the surface's font and its colors, as var(--fg), var(--fg-muted), var(--bg), var(--bg-raised), var(--border) and var(--accent).
    previewFormat: Optional: "markdown" (the default) or "html": how preview is read. A tag in Markdown is shown as its text.

C1's stub (`tests/output-styles/question_sheet.py`) takes the same: `FIELD_DESCRIPTIONS`, the option schema's two properties, `OPTION_KEYS`, `LIMITS` (a second figure for an HTML preview) and `entry_fault`'s two rules.

*As built (M1).* The module's schema walker (`check`) knew no `enum` and now does, with zod's wording (`Invalid option: expected one of "markdown"|"html"`). The step answers a value outside the two as any malformed option, so an inline call carrying one is `bad-event` whole; the module denies such a call before a step sees it. In the step, the module and the stub, "previewFormat needs a preview" comes after the rule that a preview needs a single-select question, so a marked preview on a multi-select question is refused as any preview there; the Markdown bound is the module's and the stub's, never the step's.

*Track V.* The schema does not change: a video is a reference like any other. Two descriptions gain a definition each, in the module and in the stub (the first sentence of each is today's):

    context:       Optional Markdown: what the human needs to judge the question. An image in it whose destination is one of the references, by its path or by its file name, draws that image or that video there.
    references:    Optional: up to eight files the question is about, captured as they are now; each a path and an optional [first, last] line range. A file may be a video (MP4, MOV or WebM, at most 64 MB), which is kept whole and takes no line range.

The clauses a refused entry gains, each after `the reference <path> could not be read: `, and each listed in `grammar/result.md`; the first six are the module's and the last five the step's (a sixth, for one call's own limit, is defined in §S2 and used only where M3's measurement asks for it):

    a video takes no line range
    it is a link, and a Read of the file it leads to was not let through: <the reason given>
    this engine build is not one the sheet has verified for a video
    Read's refusal of it could not be shown to be Read's own
    it is outside the session's folder and the directories its settings add; copy it into the project
    the session's folder could not be read
    a link is on its path, or it is not a regular file
    the file changed since it was checked; call again
    the file changed while it was being read; call again
    the video is <size>, past the 64 MB the sheet keeps for one
    the sheet's videos would be past 256 MB together (it holds <size>)

The stub's `capture` stays a text's: the stub captures no video. In neither track does the first line's grammar change.

### §S6 · `show` (M1; M3)

As V11 states: the option's mark with Track H; with Track V the video's line, `model` adding `changed` to each video by the function that adds it to a reference, and `text` printing a question's files in the entry's order, laying `videos` into `references` by `place`.

### §S7 · The set at version 5 (M1) and at version 6 (M3)

Written by the generator, by hand from §S1 to §S6, never by the step. For each version `MANIFEST.json`'s `version` and `SET` move together, and the version before is frozen as its predecessors are (`sminos/tests/sheet-set-v4.MANIFEST.json` and `sheet-vectors-v4.MANIFEST.json` in M1; the two for version 5 in M3).

**Version 5, Track H.**

- **Schemas.** `state.schema.json` and `show.schema.json`: an option's `previewFormat` (the constant `html`). `tool-input.schema.json`: §S5. No other schema moves.
- **Fixtures**, each with `earlier.before.json` and `earlier.after.json` (V15):
  - `html-preview`: a call adds one question whose first two options carry a preview with `previewFormat: "html"` and a script, and whose third carries a Markdown preview with a block of HTML in it; the record keeps the marker on two options and not on the third.
  - `mixed`: a record of two open questions, one whose options carry the marker and one with neither, on which a queued answer to the second is applied; the first is byte for byte what it was.
  - *As built (M1).* `html-preview`'s event is a call given inline (I5's form, as the vectors use), the first published fixture whose event is a call; its third option names `"markdown"`, so the fixture also shows the default taken and not kept. Each new fixture's `earlier.*.json` equals its `show.*.json`, since an earlier reader copies the marker through. The set's digest at M1 is `9921c3bc…7a8a` (41 cases, 9 examples); version 4 is frozen in `sminos/tests/sheet-set-v4.MANIFEST.json`, the 113 vectors in `sheet-vectors-v4.MANIFEST.json`.
- **Stored calls.** `grammar/result.examples.json` gains the call of `html-preview` with its result's first line. A reader draws its row as it draws any (labels alone).
- **Examples.** The envelope of an answer to `html-preview`'s question, byte for byte what the same question without the marker composes (V13).
- **The digest.** `digest/vectors.json` gains one vector: a question whose option carries `previewFormat`, with the digest of the same question without it.
- **The door's storage address** (V19). "Readings fixed with the set" gains the reading of `sminos sheet put --storage <id>` beside the door's exits: the record whose directory is that session and no other, no pointer read and no address resolved; alone, never beside a member or `--session`; an engine session's id; the lines read `queued` where the record's keeper's own address does not name that record, since no bridge is then asked. The reading of `sminos sheet version` gains `putStorage`: `true` in both forms from a door that takes `--storage`, absent from an earlier one, which refuses `--storage` with its usage error. `examples/door/version.json` and `version-session.json` gain `"putStorage": true`.
- **The README** gains "What version 5 adds" (the marker; that a reader tests the one value and draws every other preview as Markdown; the two bounds, as the input's), "What a mix does (version 5)" (§S8's rows 1 to 8), and what an earlier reader computes for each new fixture.

**Version 6, Track V.**

- **Schemas.** `state.schema.json` and `show.schema.json`: a question's `videos` (a closed object a video, `changed` required in `show`). The tool's input does not move.
- **Fixtures**, each with `earlier.*.json`:
  - `video`: a call adds one question that references a text, an MP4, a QuickTime file, an image and a WebM file, in that order, with a `context` that places the image and one video; the record after holds two references, three videos at places 2, 3 and 5, two bodies under `refs/` and three files under `videos/`.
  - `video-revised`: a revise of that question that names the text alone; the record after names no video, its `videos/` holds no file, and the text's body is kept.
  - `video-closed`: an answer applied to a question with a video; the outcome is pending, the question is closed and its file under `videos/` is gone.
  - `mixed-video`: `mixed`'s two questions and a third with a video, on which a queued answer to the one with neither is applied; the other two are byte for byte what they were.
  A video's bytes in a fixture are a few dozen that carry the type's signature and nothing playable; the README says so. A playable recording is MAWS's own fixture. A fixture's event holds a video's bytes inline (§S2), and its `after/` tree is exact: `videos/` holds the files the open questions name and no other.
- **Stored calls and examples.** The call of `video` with its result's first line; the envelope of an answer to `video`'s question, byte for byte what the same question without its videos composes.
- **The digest.** One vector: a question with `videos`, with the digest of the same question without them.
- **The README** gains "What version 6 adds" (§S1; that a video is never in `references` and its bytes never under `refs/`, and why; that a reader lays the two lists out by `place`; that a member of `videos` a reader cannot read is passed over, never a reason to refuse the record; that a video with no `changed` is one an earlier build sent, and reads as not known), "What a mix does (version 6)" (§S8's rows 9 to 17), and what an earlier reader computes for each new fixture.

### §S8 · What each mix does (M1 and M3 publish; M1, M4 and MAWS observe)

Track H's rows are run on `mixed`, Track V's on `mixed-video`, so that what an affected question does and what the question beside it does are both seen.

| | the mix | what happens |
|---|---|---|
| | **Track H, version 5** | |
| 1 | a record of version 5, read by MAWS's reader at the pin of version 4, locally | it reads the record. `previewFormat` is in its model as stored, and it draws an HTML preview as its text. Both questions are answered as any question. |
| 2 | the same record, as an earlier app on another Mac and an earlier phone page are sent it | as row 1. A question's digest is what it is without the marker, so the bound an earlier phone computes is the bound the machine computes, and its Send is not refused for a digest that does not meet. |
| 3 | the earlier copy's `show --json` on a record of version 5 | it prints the stored questions whole, `previewFormat` among them. Its human print names none. |
| 4 | the earlier copy's step applies an answer to the question with neither (a rollback) | the verdict and the pending outcome are as on any record, and the marked question is byte for byte what it was. |
| 5 | the earlier copy's step applies a revise of the marked question, on another copy of the record | the question is written from four option members: the marker is gone and the question is answerable (the loss X1 accepts, and the revised question's alone). The other question is byte for byte what it was. |
| 6 | the earlier copy's module | it denies a call whose option names `previewFormat`, whole, as a parameter it does not know. |
| 7 | a put in the shape MAWS writes today (its line's members, `--keeper`, `--keeper-gen`), for each of the two questions, through this version's door | appended and applied as before this track. |
| 8 | a record of version 4 under a step of version 5 | byte for byte what version 4 leaves. |
| | **Track V, version 6** | |
| 9 | a record of version 6, read by MAWS's reader at the pin of version 5, locally | it reads the record. `videos` is in its model as stored, and it draws no recording: a Markdown image that names one is a path link. Each of the three questions is answered as any question. |
| 10 | the same record, as an earlier app on another Mac and an earlier phone page are sent it | as row 9, and as row 2 for the digest. |
| 11 | no entrance of an earlier MAWS serves a video's bytes | each resolves a hash against `references` and opens a file under `refs/`; a video is in neither (V5, V6). |
| 12 | the earlier copy's `show --json` on a record of version 6 | it prints the stored questions whole, `videos` among them, with no `changed` on a video. Its human print names no video. |
| 13 | the earlier copy's step applies an answer to the question with the video (a rollback) | the verdict and the pending outcome are as on any record. The question leaves the open list, as every answered question does, and nothing of its video is in what is kept of it. The two other questions are byte for byte what they were. The file under `videos/` stays: the earlier step removes none. |
| 14 | the earlier copy's module | it refuses a reference to a video with Read's reason, as today. |
| 15 | a put in the shape MAWS writes today, for the question with the video, through this version's door | appended and applied as before this track. |
| 16 | a record of version 5 under a step of version 6 | byte for byte what version 5 leaves, with no `videos` directory made. |
| 17 | a writer of version 6 comes to the record row 13 left | it removes the file under `videos/` that no open question names, at its first replace or its start (V8). |

### §S9 · The probe (M0)

A scenario of MAWS's probe runner, built from C0's for what it asks and from C7's for how it is launched: `spikes/protocol-probe/scenarios/pass3/qsheet-c9.mjs` (MAWS-run sessions, over the wire) and `qsheet-c9-terminal.mjs` (a terminal session under tmux), with two mods under `qsheet-c9-mods/`. One makes a check or a call on command, one command an act, and logs everything it can observe of it: `$.tool.check`'s and `$.tool.call`'s answers whole, and, from a `tool.call` hook of its own on Read, whether that hook was dispatched for a call the mod raised, its arguments, `next.trace`, who raised the dispatch, and what `next` returned. The other is a guard that stands in for another plugin's: a `tool.check` hook and a `tool.call` hook, each of which logs the path it was handed and the call's id where it has one, and can be told to allow, to deny, to redirect or to answer in the engine's place. The files are one small real recording of each type, made for the probe (a second of a plain colour, nothing of a screen), and texts beside them.

**The launch**, as C7's (Facts), and never a bare `claude`: the engine's binary and the feature-gate cache are named by knobs (`QC9_ENGINE`, `QC9_FEATURES`), with function hooks on; every launch's work folder, home and configuration directory are under one scratch root in `/tmp`; and the model is the runner's scripted stand-in on loopback, so nothing is spent. Before any cell runs, a preflight refuses the run unless: tmux is there (the terminal half); the engine lists both mods as loaded; and the launch's environment holds no model route but the stand-in's loopback address, so that no launch can fall back to a paid one. The engine's build, as `--version` gives it and as `$.session.version()` gives it to a mod, opens the findings and is in every fixture's provenance.

**How a result is tied to what produced it.** The engine does not give one way, so the probe uses three, and never the order of lines in a journal:

- *A standalone check* carries no call id in a decider's log (Facts). So each is made in an arm of its own, with nothing else dispatched in it, on a file that arm alone names. A decider's entry for that path can be no other act's.
- *A decider that runs inside a call* (another plugin's `tool.check` as the call runs it again, its `tool.call` hook, a settings PreToolUse hook) logs the call's own id, and is tied by it.
- *A settings deny rule* runs no hook. It is shown by the `rule` the verdict names, with two controls: a readable text under the same rule, which must be denied under that rule, and a text outside it, which must be read.
- The call that is being examined is dispatched as a command of its own, apart from any check of the same file, so a check's entries and a call's are never one burst.

**What it records**, for each of MP4, QuickTime and WebM, in both kinds of session:

- *Authorization.* For each decider in turn (the guard's `tool.check` denying the name; the guard's `tool.check` allowing and its `tool.call` hook denying; a settings PreToolUse hook on Read that logs, and one that denies; a settings deny rule on the path), a pair: the act on a readable text, which is the control, and the same act on the recording. For each: what matched, whether it ran, in what order with Read's refusal, and what the call answered, a denial that ran and was not what the call answered among the things looked for.
- *Provenance: whose answer, for which path.* Everything the first mod observed of the plain call of a recording, beside the same for each forgery. *The redirect*: the guard's `tool.call` hook hands `next` the path of a second recording. *The stand-in answer*: the guard's hook answers a refusal worded as Read's own, once without calling `next` and once after calling it and discarding what it returned. For each: what, if anything, among the things a module can observe differs from the plain call.
- *The text route under a redirect.* The guard's hook hands `next` the path of a text, for a call that named a recording: the engine returns the text. That is no forgery of a video's refusal. It is recorded to show what the module does today with any call a link redirects, which this child does not change: what Read returned is what is captured, and the video route is never entered.
- *The name against the bytes.* A recording under a `.txt` name, and a text under `.mp4`: what Read answers for each.
- *A link.* `link.mp4` leading to a recording, and to one a guard denies: the check's and the call's answers for the path as written and for the resolved path, and what `$.fs.stat(path, {resolve: true})` gives.
- *The working directories.* The check's answer for a recording outside the project: in the default mode; under a broad allow rule for Read; after a switch to the bypass mode; and for a directory added to the session, by the settings' files and while it runs. Beside each, what a mod can read of the session's directories: `$.session.cwd()` at the start and after the model changed directory, and any live read of an added directory.
- *Compaction.* One compaction after the model itself read a text, which must attach that text: the control that a compaction attaches at all. Then one after a recording's call: the model's next request whole, searched for the file's path, for an attachment and for any byte of the recording.

**The three results**, each stated on its own in the findings, as a pass, a no, or invalid:

| result | a pass | a no | invalid |
|---|---|---|---|
| authorization | for every type and both kinds of session, each decider is shown to have run for the recording's act before Read's refusal, and where it denies, the call answers its denial | with its control valid, some decider did not run for the recording, or ran, denied and was not what the call answered | a decider's control did not show it running for the text; the deny rule's controls did not hold |
| provenance | for each forgery, something a module can observe differs from the plain call | some forgery leaves everything a module can observe as the plain call's | the guard's log does not show the forgery was applied |
| compaction | the request after the recording's compaction holds nothing of the file | it holds the path, an attachment or bytes | the control compaction attached nothing |

Three passes are outcome A, and the findings then name the evidence, exactly as §S3's step 4 is to read it, the build, and what a module can establish of the working directories. A no in authorization is B, in provenance C, in compaction D; where more than one is a no, each is reported and the stop names all of them. An invalid result is none of these: that part is run again, and nothing else is. No other outcome exists: a run is complete when each of the three results is a pass or a no.

The findings are `spikes/protocol-probe/findings-qsheet-c9.txt`, with the fixtures under `spikes/protocol-probe/fixtures/qsheet/` (`qsheet-c9-*.jsonl` for the journals, `.ndjson` for the terminal's records, as C0 named them). `fixtures.test.mjs` gains a block for the `qsheet-c9-` journals, as it has one for C5's and one for C7's. The outcome is then written into V1 here, with the evidence and the build, and the directories into V3.

**As run** (2026-12-06, engine build 2.1.337, both kinds of session): authorization no, provenance pass, compaction pass, with every control valid. That is outcome B, which the owner ruled (V1). The findings write out the order of a call's decisions, the four conditions of the evidence and what a module reads of the session's directories, and V1, V3 and §S3's step 4 are written from them. Two things the run met that M4 keeps to: the engine reads `on("<event>", hook)` literally where it is called and refuses to load a mod that registers its hooks through a helper; and a module's own hook on Read is dispatched for a call the module raises from inside a dispatch of its own, never for one raised from a timer.

**The rerun.** A new build of the engine is proved by running the probe on it, and the probe is one command for that, so the second Mac's weekly live round can run it unattended:

    QC9_ENGINE=<the engine's binary> QC9_FEATURES=<the feature-gate cache's JSON> node spikes/protocol-probe/qsheet-c9-reprobe.mjs

It makes one scratch output root and gives it to both halves of the scenario, the wire's and the terminal's, so neither writes into the repository's fixtures and both are read from one place. Before it says anything of the build it validates the run itself, from both kinds of record (`.jsonl` and `.ndjson`):

- every cell of both halves is there and ran to its end, a cell that threw or was cut short counting as absent (the terminal half today swallows a cell's error, which the command must not);
- every control held, by §S9's table, in both halves;
- the engine every cell ran is one build, and it is the build of `QC9_ENGINE`;
- each cell's provenance row is there.

Only then does it hold what was recorded to the facts the route rests on, the same assertions `fixtures.test.mjs` holds the committed fixtures to and their counterparts for the terminal's records, as one function that the test and the command share and that is given the directory to read. It prints one line: `{"build", "builtAt", "valid", "authorization", "provenance", "compaction", "addDirAtLaunch", "same"}`. `same` is true, and the exit 0, only where the run is valid in both halves and every fact is what it was on the build already proved: the order of a call's decisions, each forgery showing in the evidence, the compaction carrying nothing, and what a module reads of the directories. `addDirAtLaunch` records whether `$.settings.read()` names a directory given with `--add-dir` (V3); it is recorded and does not bear on `same`. The command spends nothing.

- *The same.* Whoever ran the round opens a pull request here that adds the build to `VIDEO_ROUTE_BUILDS`, with the date and the run's line beside it, and raises the plugin's version by a patch. It changes nothing else. Its gate is the suites'; its review is the task's own, since the entry is the evidence. The composite's holder merges it, and the merge is the release that turns the route on for that build.
- *Not the same, or not valid.* Nothing is added and nothing released: the route stays off on that build. The line and the scratch records go to the composite's holder as a new M0's findings would, for a ruling, a pass that has become a no among them and also a no that has become a pass, since the stated limit of V1 would then be a sentence to take back.
- A build that was never run is a build not in the list.

The command is MAWS's, and lands there by a pull request of its own (M4), merged before the first round that runs it. Track V's own release does not rest on it: its one build is M0's. The first release that does is the first build a rerun adds.


## The acceptance, by clause

The child's acceptance is the composite's Acceptance 21 and the list beside it. These are the clauses that are this side's, each under the track that closes it; a clause both tracks bear on has a row for each. The MAWS side's document holds the rest.

| | the clause | track | proven in |
|---|---|---|---|
| A1 | a reference to an MP4, a QuickTime and a WebM file inside the session's working directories is kept whole in the record, with its type, its size and its time | V | M3 (the step's copy, on real files); M4 (the module, against the real step); M5 (live) |
| A2 | one outside them, and one that a deny rule or a guard refuses, is refused with the reason | V | M0 (the check denies under a deny rule and under a guard's `tool.check`, and allows outside the project under a broad rule and in the bypass mode); M4 (the module's own confinement, with the check answering `allow` for a recording outside); M5 (the owner's guard) |
| A3 | a guard that allows the check of a video's path and denies the call refuses the video; a settings PreToolUse hook on Read is asked for no video, which is the limit the owner accepted (V1) | V | M0 (a link's denial is what the recording's call answers; the settings hook's log has no line for it); M4 (the harness answering M0's recorded calls, the forgeries among them); M5 (the owner's guard denying at the call; and the limit seen as it is, a settings hook that denies every Read not refusing the recording) |
| A4 | a link swapped in at the path after the decision is refused, and so is a name a guard denies that links to a recording it allows | V | M0 (a link is decided on its name); M3 (a directory on the path, and the file itself, made a link at each of the copy's seams); M4 (the second pair of decisions) |
| A5 | a file rewritten in place meanwhile is kept as the bytes then read | V | changed by entry 32: a file whose size or time moved between the decision and the copy is refused, and the agent calls again. M3 (the leaf replaced by another file, and the same file rewritten, each refused; a rewrite that leaves size and time as they were is copied as it then is, the stated limit) |
| A6 | a `.env` given a video's name is captured as Read gives it, scrubbed where a guard scrubs, or is refused, and is never copied raw | V | M0 (a text under `.mp4` is refused by Read by its name); M3 (bytes that are no video's are refused by the step, in Read's words); M4; M5 |
| A7 | a video past its bound is refused with the bound, and one that would take the record past its bound for all its videos is refused alone while the call's other entries apply | V | M3 (the bounds lowered: the step's refusal before a byte is read or written, two calls one after the other, the entry refused alone) |
| A8 | after each refusal nothing of the file is under the sheet's directory | V | M3 and M4: after every refusal case, the module's and the step's, no file under `sheet/` holds the refused file's bytes (every file there is hashed), no temporary file is left under `videos/` or in the staging, and the state shows exactly the changes the call's other entries made. The set's own cases prove the same on inline bytes |
| A9 | a reference to a text or to an image is captured byte for byte as before this child | V | every existing suite, unchanged; every fixture of version 5 replays byte for byte |
| A10 | `sminos sheet show` says that an option's preview is HTML, and prints none of it | H | M1 |
| A10 | `sminos sheet show` says that a reference is a video, and prints none of it | V | M3 |
| A11 | the set's next version is published with a fixture of a stored call whose option marks its preview as HTML; the field descriptions say what `preview` and the marker take and give no guidance; C1's stub and the pinned input accept the same marked option | H | M1 (`test-sheet-step.sh`, in the `sminos-mods` gate, holds the stub to the schema and to the stored call) |
| A11 | the set's version after it is published with fixtures of a record that holds a video reference; the field descriptions say what `references` and `context` take and give no guidance | V | M3 |
| A12 | the sminos before this track reads and answers a sheet that holds a marked option; where it writes the record, the marker may be gone and the question is still answered | H | M1, with the earlier copy, on `mixed` (§S8's rows 3 to 7) |
| A12 | the same for a video | V | M4, with the earlier copy, on `mixed-video` (§S8's rows 12 to 15 and 17) |
| A13 | a sheet with no HTML reads and delivers as before, under a sminos of the version before | H | every existing suite; §S8's row 8 |
| A13 | a sheet with no video reads and delivers as before | V | every existing suite; §S8's row 16 |
| A14 | the model sees nothing new | H | M1 (the example) |
| A14 | the same for a video | V | M3 (the example); M0 (the compaction) |

## Plan of Work

Track H is M1 and M2, one pull request, and is dispatched now. Track V is M0, which is a spike whose files are MAWS's and runs now, and then M3 to M5, one pull request, after M0's outcome.

### M1 — Track H, sminos: the option's marker, its bound, the descriptions, `show`'s mark; the set at version 5; the earlier copy beside this version

**At its end.** An option's `previewFormat` is taken, checked and kept, and a preview marked HTML may be 20,000 characters. `show` marks it. The tool's schema and descriptions are §S5's Track H, in the module's model and in C1's stub. The set is at version 5, and states the door's storage address. Each row of §S8 that names the earlier copy has been run with it. What the plugin says of itself is true again. Nothing of a video is in it.

**Touches.** `sminos/tests/sheet-contract.gen.py` and what it writes under `sminos/types/sheet/`; `sminos/tests/test_sheet_contract.py` (`test_version_prints_its_examples` among it) and `sminos/tests/sheet-set-v4.MANIFEST.json` (new); `sminos/tests/sheet-vectors.gen.py`, its vectors and `sminos/tests/sheet-vectors-v4.MANIFEST.json` (new); `sminos/skills/sminos/scripts/sminos_sheet.py` (`SET`, `text`) and `sminos_sheet_step.py` (`entry_problem`, `entry_shape_error`, `question_of`, the docstring); `sminos/hooks/mods/sheet-model.tsx` (`FIELD_DESCRIPTIONS`, `INPUT_SCHEMA`, `Option`, `entryProblem`); `tests/output-styles/question_sheet.py` and `test-question-sheet-logic.py`; the suites beside them (`test_sheet_step.py`, a new `sminos/tests/test_sheet_preview.py` in the part `test_sheet_press.py` runs in, `sminos/tests/mods/sheet-model.test.ts`, `test-sheet-step.sh`); every statement this track makes false in `sminos/CLAUDE.md`, the scripts' `CLAUDE.md`, the module docstrings (which are `sminos help`) and the skill's references, found by search; `docs/doperpowers/TECH-DEBT.md` (row 74 closed; a row for §S8's row 5). The plugin's version, raised once (V17).

**Interfaces.** Exposes §S1's marker, §S4's and §S5's Track H, §S6's mark, §S7's version 5 and §S8's rows 1 to 8. Consumes nothing.

**Decisions.**

- V9 to V13, V15, V17, V19.
- It is built on `main` at or after `3cc2887b5` (Edges).
- The two generators are edited first and their files written; no file of the set is edited by hand. Every `after/`, `show.*.json`, `earlier.*.json` and envelope is written by hand from §S1 to §S6, never computed by the step or a composer.
- A record no marker touched must leave a step of this version byte for byte as version 4 leaves it: `previewFormat` is never written as `"markdown"`.
- The set's text for `--storage` and `putStorage` is written from #784's door as it is on `main`, sentence by sentence against `put`, `append`, `told` and `cmd_sheet`; where a sentence and the door differ, the door is the fact and the sentence is fixed.
- The earlier copy is run as a process, through its own launcher, on a scratch home the test made with this version; no function of it is imported.
  *As built:* the earlier command is run so (§S8's rows 3, 4, 5 and 7). Row 6's earlier copy is a module and has no launcher of its own: `test-sheet-step.sh` extracts the 1.91.0 `sheet-model.tsx` from git and imports its `validateCall` alone into the gate's bun, which is the function that denies the call; nothing of this version's is mixed into it.
- `sminos help` says of `show` what it marks.

**Does not touch.** `capture`, `askCall` and `capturedOf`; `references` and `context` and their descriptions; the door, the inbox line, the delivery's block, the registrations; the first line's grammar; the daemon; anything of a video.

**Proves.** A10 to A14, each its Track H row. Behaviours its tests pin, beyond those:

- every fixture of version 4 replays byte for byte; every existing vector does with `"set": 5` taken out of its receipt; each new fixture's state, with `previewFormat` taken out, validates against version 4's state schema: version 5 only adds;
- the marker: `"html"` with a preview is kept; `"markdown"` is taken and not kept; either with no preview refuses the entry alone; a third value denies the call; a Markdown preview of 8,001 characters refuses its entry alone and one of 20,001 denies the call; an HTML preview of 20,000 is kept whole; a marked option on a multi-select question is refused as any preview there;
- `show`: the mark, after `(recommended)` where an option has both; `--json` holds the marker; neither prints a byte of a preview;
- the envelope and the start context of each new fixture's question equal those of the same question without the marker;
- the stub: `test-sheet-step.sh` holds its option schema and its descriptions to the module's, and its `validate` takes the set's stored call of `html-preview`;
- the door's storage address: `sheet version` prints both examples whole, `putStorage` among them, with a session and without;
- on `mixed`, a copy of the record an act: row 3, the earlier copy's `show --json` prints the two questions as §S8 says; row 4, after its answer the verdict is `applied`, the outcome is pending and the marked question is byte for byte what it was; row 5, after its revise the marker is gone, `show` reads the question and the other is byte for byte what it was; row 6, its module denies a marked option's call; row 7, a put in MAWS's shape for each question is appended and applied by this version.

**Gate.** doperpowers' gates on the pushed head: `shell-lint`, `version-bump`, `sminos`, `sminos-suites-a`, `sminos-suites-b`, `sminos-suites-c`, `sminos-channels`, `sminos-mods`, `mods`, `mods-types`, and whichever others its paths select. Then the task review and the pull request.

### M2 — Track H: the live case, the pull request's review, the release

**At its end.** The `html-preview` case has passed on the second Mac against the pull request's head. MAWS's rehearsal (the MAWS side's M1) has read the set at that head. The branch review at medium is clean. The dispatcher has merged the pull request, which is the release: the marketplace installs by the plugin's number, and a session takes the new tool at its next start. The composite's writer has the merge commit, the sminos version and the set's digest for X1 and for MAWS's pin.

**Touches.** `sminos/tests/mods/live-sheet-check.py` (the case `html-preview`, and its line in the head's list of cases); this document's Progress and Outcomes.

**Interfaces.** Consumes M1.

**Decisions.**

- The case, in one terminal session: the model is asked for one question with three options, two whose previews are HTML documents of a few hundred characters given in the prompt and one in Markdown. The record is then read for the marker on the two and its absence on the third, `show` for its mark, and the stored call for the member. A second turn asks for a preview past 8,000 characters in Markdown and reads the entry's refusal.
- This gate asks nothing of a video: no recording, no `VIDEO_ROUTE_BUILDS`, no outcome of M0.
- The spend is read from the gateway's ledger and written into Progress; the case is given its share of the owner's cap (V16) and stops before a request that would pass it.
- A set that moves after the rehearsal is rehearsed again before the merge, as C10's was.

**Does not touch.** Anything shipped.

**Proves.** A11 and A14 live, for the marker. Track H's rows of "The acceptance, by clause" are read once more against Progress, and each either names its proof or is said not verified with its reason.

**Gate.** doperpowers' gates on the head; the live case; the branch review (medium); the merge by the dispatcher.

### M0 — Track V, the probe: authorization, provenance and compaction; the working directories

**The question.** Whether a real Read call carries every decision that runs only for a call, for a file Read itself refuses; whether a module can tell, by evidence of its own, that the refusal it read is the built-in Read's and was for the path it asked; whether such a call leaves the file in the session's read state; and what a module can establish of the session's working directories.

**At its end.** §S9's findings file exists, with the fixtures it cites, and states each of the three results as a pass or a no, none invalid, with the engine's build. V1 here states the outcome. On A, §S3's step 4 names the evidence it reads, `VIDEO_ROUTE_BUILDS` has its first build, and V3 says which directories a module can establish. On B, C or D, Track V has stopped at this milestone and the composite's holder has the findings with the entry the stop names, for a ruling.

**Touches.** In MAWS, on a branch of its own cut from master (`question-sheet-c9-probe`): `spikes/protocol-probe/scenarios/pass3/qsheet-c9.mjs`, `qsheet-c9-terminal.mjs`, `qsheet-c9-mods/`, the small recordings and texts beside them, `spikes/protocol-probe/fixtures/qsheet/qsheet-c9-*`, `spikes/protocol-probe/fixtures.test.mjs` (its block), `spikes/protocol-probe/findings-qsheet-c9.txt`. Here: V1, V3, V18 and §S3's step 4.

**Decisions.**

- It is run on the second Mac, launched as §S9 says: the engine's binary named, never the one a bare `claude` finds; the feature-gate cache named; function hooks on; the scripted model on loopback and no other route. The preflight is part of the scenario and runs before the first cell.
- A result is tied to what produced it as §S9 says, by an arm's own file, by a call's id or by the rule a verdict names, and each result has its control. An arm without a valid control has no result.
- A valid no is not run again in the hope of a pass. It is a stop.
- The probe's mods are a prototype and are labelled as one. Nothing of them is promoted: M4 writes the module's change from the findings.
- The fixtures are held by a block of their own in `fixtures.test.mjs`, as C5's and C7's are: ordered, their replies correlated, contained under `/tmp`, nothing left running, no path or socket of the machine.
- Its files merge as a spike's, by a pull request of their own in MAWS, whatever the outcome; nothing waits for that merge.

**Does not touch.** Any file of sminos. The engine. Track H.

**Proves.** A2, A3, A6 and A14, each as far as §S9 says. **Promote** the route on three passes, for the build they were reached on. **Stop** on any no.

**As it ended.** Outcome B on build 2.1.337 (§S9, "As run"), stopped, and ruled by the owner the same day (V1). Track V goes on from the ruling.

**Gate.** `scripts/ci-gate.sh <worktree> --gates probes` on the probe's branch in MAWS.

### M3 — Track V, sminos: the step copies a video into the record; the record's videos; the set at version 6

**Not started before** the composite's holder's one review of the revision (Progress), and Track H's release, which it is cut from.

**At its end.** A step given a call that names a video copies it from its resolved path into the record's `videos/` under the lock, keeps it in the question's `videos`, and refuses alone the entry of each case §S2 names. Every writer of the record removes what no open question names. `show` names a video. The two descriptions are §S5's. The set is at version 6. The module does not yet send a reference down the video route, so nothing reaches the copy but a test's own call.

**Touches.** The generators and what they write, with the two manifests that freeze version 5; `sminos/skills/sminos/scripts/sminos_sheet.py` (`SET`, `RECORD_KINDS`, `_capture`, `_normalize`, `_step_locked`, `_fallback`, `model`, `text`) and `sminos_sheet_step.py` (`capture_error`, a video's `reference`, `question_of`, `apply`, `fall_back`, the docstring); `sminos/hooks/mods/sheet-model.tsx` and the stub, for the two descriptions; the suites beside them, with a new `sminos/tests/test_sheet_video.py`. The plugin's version, raised once.

**Interfaces.** Exposes §S1's videos, §S2, §S4's and §S5's Track V, §S6's line, §S7's version 6 and §S8's rows 9 to 17. Consumes Track H's release as what it is cut from.

**Decisions.**

- V4 to V8, V14, V15, V17.
- The copy has seams a test can stand at, as `sminos_task_files.py`'s `_seam` gives the board's copy: before the traversal, after the open, before the read, during the read, before the rename, after the moves. A4, A5, A7 and A8 are proven at them.
- `kind_of` and `VIDEO_MAX` are read from `sminos_task_files.py` (`S.sibling_module`), not written again: one signature table in the plugin. `VIDEOS_MAX` is the sheet's, and both are constants a test lowers. No fixture of the set states a size its file does not have.
- A snapshot is streamed to its temporary file and never held whole in the step's memory, and `apply` is handed facts and a name, not bytes: the answer the step prints stays under its bound whatever a call copied.
- The witness's time is compared in whole milliseconds: the module's is a number of milliseconds and the file's is nanoseconds, and a comparison finer than the coarser of the two would refuse every file.
- The recorded outcome is asked before any normalizing, for an inline call as for a staged one: today `_normalize` reads an inline call's entries before it looks for the call in the record.
- The reclaim is one function, and every place that holds the record's lock to write is found by search and calls it or is shown not to be a writer for it (V8 names the two that are not). Every place that reads a question's `references` or opens a file under `refs/` is found by search too, and reads `videos` or is shown not to need it. `bound_value` is among them and does not change.
- A record no video touched must leave a step of this version byte for byte as version 5 leaves it: `videos` is never written empty, and no `videos/` is made.
- The lock's hold is measured as §S2 says, by a test registered in `run_suites_c` that prints its two figures and asserts nothing of them; the figures, and the limit they lead to or do not, are written into Progress.

**Does not touch.** `capture` and `askCall` in `sheet.tsx` (M4's); the inbox line, the delivery's block, the door, the registrations; the first line's grammar; a reference to a text or an image on any path; the option's marker; the daemon.

**Proves.** A1 (its half), A4, A5, A6 (its half), A7, A8 (its half), A9, and the Track V rows of A10, A11, A13 and A14. Behaviours its tests pin, beyond those:

- every fixture of version 5 replays byte for byte; each new fixture's state, with `videos` taken out, validates against version 5's state schema; each new fixture's `after/` tree is exact, `videos/` among it, on the bytes its event holds inline;
- the copy, on real files: a recording of each type is in `videos/` under its hash, with its length and its type, and no temporary file is left; a directory on the path made a link, the file itself made a link, a directory, a device and a missing file each refuse their entry with nothing kept, at each seam before the open; the file replaced by another of another size or time, and the same file rewritten, each refuse it by the witness; a rewrite that leaves the size and the time as they were is copied as it then is (the limit); a file cut short or grown under the read is refused, and one whose bytes run exactly to the measured size is taken; bytes of a text, of a PNG and of an HEIC file under a `.mp4` name are each refused with the capture's `readRefusal`; 64 MiB and one byte is refused with nothing of it read; an entry with two recordings whose second is no video keeps neither, and the call's other entry applies; the same recording named by two entries is one file;
- the bound, with it lowered: an entry that would pass it is refused before a byte of its video is read, while the call's other entry applies; a second call whose video would pass it with the first's is refused; a revise that drops one recording and names another is judged with both; a sheet at its bound that holds an orphan and a temporary file of a step that died takes a new recording of their size, since the reclaim ran first; and the limit of V7, a refused entry's copy counting against the entry after it, is pinned as it is;
- a call the record holds: with its staging there, and given inline, and with its source file removed, replaced and at a full sheet, it is answered from the record, opens no file and copies nothing, which is what a lost answer after a commit meets; a settle of a call whose step died before its replace forecloses it, and the files that step left are gone at the next locked writer; the same call ordered again by hand with no outcome recorded runs anew, from the staging's paths, and is refused by the witness where the source has changed;
- the reclaim: an answer, a dismissal, a withdrawal and a revise that leave no open question naming a hash each end with its file gone, in the same step, and one that leaves another question naming it does not; a step that changes nothing, on a record that holds an orphan, removes it though it replaces nothing; a fallback of a record with two recordings ends with `videos/` empty; a fallback that died between its replace and its removals is finished by the next locked writer, and the fallback's answer for a record already fallen back, read outside the lock, removes nothing; the log's projection removes nothing; and a body under `refs/` whose first bytes are a video's signature, captured as a text, is there after every one of these;
- a call's step for a session with no record is refused as it is today and copies nothing; a record with a `videos` that is a link, or a file, is refused as one with such a `refs` is;
- `show`: the video's line in the entry's order; `--json` holds `videos` with `changed` and holds no video in `references`; neither prints a byte of a recording;
- the envelope and the start context of each new fixture's question equal those of the same question without its videos.

**Gate.** As M1's. Then the task review.

### M4 — Track V, sminos: the module captures a video; the earlier copy beside this version

**At its end.** An agent's reference to a recording inside the session's folder is on the sheet's record whole, through §S3, on an engine build of the list. Every refusal the acceptance names is answered with its reason and leaves nothing under `sheet/`. Each row of §S8's Track V that names the earlier copy has been run with it. What the plugin says of itself is true again, the limit of V1 among it. The probe is one command, for the rerun.

**Touches.** `sminos/hooks/mods/sheet.tsx` (`Capture`, `capture`, `askCall`, `Port`, the module's `tool.call` hook on Read) and `sheet-model.tsx` (`capturedOf`, the one function that tells Read's own refusal, `VIDEO_ROUTE_BUILDS`, the confinement); `sminos/tests/mods/sheet.test.ts`, `sheet-model.test.ts`, `sheet-harness.ts` and `test-sheet-step.sh`; `sminos/tests/test_sheet_video.py` (the earlier copy's rows); every statement this track makes false in `sminos/CLAUDE.md`, `sminos/hooks/mods/CLAUDE.md` and `README.md` (the capture's paragraph and P3's), the scripts' `CLAUDE.md`, the module docstrings and the skill's references, found by search; `docs/doperpowers/TECH-DEBT.md` (below). The plugin's version is M3's. In MAWS, on a branch of its own and by a pull request of its own, merged before the first weekly round that runs it: `spikes/protocol-probe/qsheet-c9-reprobe.mjs`, the function it shares with `fixtures.test.mjs`, and in the two scenario files the one output root both take and a terminal cell's error no longer swallowed (§S9, "The rerun").

**Interfaces.** Consumes §S1, §S2, §S4 and M0's findings. Exposes §S3 and the rerun's command.

**Decisions.**

- V1 to V3, V18.
- The harness's Read answers what M0 recorded, byte for byte from the findings' fixtures, with what the module's hook observed of each call: for a video of each type, for each decider's denial, for a text under `.mp4`, for each forgery, and for the redirect to a text. No answer in a test is written from memory of the engine.
- The hook is registered as the engine reads one, `on("tool.call", …)` written out where it is called (§S9, "As run"). It hands every call on unchanged and returns what `next` returned; it records only for the one call the module has in flight, and costs a Read of the model's own nothing but the dispatch. `sminos/hooks/mods/bridge.tsx` has a `tool.call` hook already and judges the bridge's place from the same trace (`bridge-place.tsx`): the executor reads both before adding one, and adds none where the bridge's dispatch can hand the sheet what it observed.
- The function that tells Read's own refusal takes the answer and what the hook observed, and needs all four conditions. An answer it does not know, and one whose evidence is missing or is a forgery's, is not a candidate: the entry is refused, so nothing is copied on a refusal's wording.
- Every Read the sheet's module raises goes through one queue, one at a time, across every call of the tool in flight, the main conversation's and a subagent's alike, and the hook's window is one such Read. Any other module of the plugin that raises a Read is found by search: it carries the same `next.origin`, so it goes through the queue too, or the first condition cannot be relied on and that is said before the hook is written.
- The engine's build is read once a session and its `version` compared whole with `VIDEO_ROUTE_BUILDS`; a build that cannot be read is no build of the list.
- The session's folder and the settings' directories are read at each capture and not once a session; the resolved path and each directory are compared resolved, and a path equal to a directory's own is not inside it. A directory given at launch is in no list of its own: it counts where the settings' read names it and nowhere else (V3).
- A video candidate's second pair of decisions is made only where the path resolves elsewhere, so a recording that is no link costs the two calls it costs today.
- The step ordered for a call that names a video is given the longer wait (§S3's step 8). Where it runs out, the call is settled as any call whose step did not answer is today: the settle answers its recorded outcome or forecloses it (§S2), and what the step left is gone at the record's next locked writer.
- The tracker gains its rows at the landing: that a settings PreToolUse hook on Read guards no video (V1, the owner's ruling); the engine builds the route is on for, and that an update of the engine turns it off until the probe is run again (V18); that a video under a directory added while the session runs is refused (V3); §S8's row 13 (a rollback's step keeps a video's file the record no longer names, until a writer of this version comes or the record goes); that a different regular file put at a decided path, with the same size and time, is copied as that path's file (§S2); V7's two limits, a revise judged with what it drops and a refused entry's copy counting against the entry after it; and that a step killed during a copy leaves a temporary file under `videos/` until the record's next locked writer.

**Does not touch.** The step's rules (M3's); the bridge's own behaviour; the start choice; the delivery routes; `live-sheet-check.py` (M5's).

**Proves.** A1 (the module's half), A2, A3, A4 (its half), A6, A8 (its half), A12's Track V row, A9 and A13 (their halves). Behaviours its tests pin, beyond those:

- a reference that Read answers as a text or as an image makes exactly the calls it made before this child, in the module's suite's own count of them, and stages the bytes it staged;
- the evidence, each of the four conditions failing alone: the hook not dispatched; dispatched twice; handed another path; a trace that ends at a link; the engine's entry holding another path; the engine's `returned` not the refusal; `$.tool.call`'s answer differing from it. Each refuses the entry with the clause, and the capture of the entry never reaches the staging;
- a call a link redirected to a text is captured as that text, as today; a call redirected to another recording, one a link answered in the engine's place (the host's own error), and one a link denied, is refused;
- a candidate whose check for the resolved path answers `ask` or `deny`, and one whose call for the resolved path answers a text, is refused;
- on a build outside the list, and with the build unreadable, a recording that would pass everything else is refused with the clause;
- confinement: with the check answering `allow` for it, a recording outside the session's folder and the settings' directories is refused, and so are one reached through a link inside them that resolves outside, one under the folder the shell has moved to where that is outside, and one under a directory added while the session runs; one under a directory the settings add is taken; with the session's folder unreadable every video is refused; a text outside, which the check allows, is captured as today;
- overlapping Reads: two calls of the tool at once, each naming a recording, and two naming the same recording, and one naming a text while another names a recording: the sheet's Reads are made one after the other, the hook sees one dispatch in each window, and each is told by its own evidence;
- against the real command (`test-sheet-step.sh`): a call with a recording ends with the record's `videos`, the file under `videos/` equal to the recording, and `show` naming it; the same call under a lowered bound refuses that entry alone; an entry with a text, a recording and a second recording whose bytes are no video's is refused whole, with no file of it under `videos/` and no temporary file in the staging, and the call's other entry applies;
- on `mixed-video`, a copy of the record an act: row 12, the earlier copy's `show --json` prints the three questions as §S8 says; row 13, after its answer to the question with the video the verdict is `applied`, the outcome is pending, the two other questions are byte for byte what they were and the file under `videos/` is there; row 14, its module refuses a recording with Read's reason; row 15, a put in MAWS's shape is appended and applied by this version; row 17, a writer of this version removes the file;
- the rerun's command, on a copy of the committed records of both halves as its input: it prints the line for build 2.1.337 with `valid` and `same` true; with one fact of a copy changed, `same` false and a non-zero exit; and with a terminal cell missing, cut short, or recorded on another build, `valid` false, `same` false and a non-zero exit, whatever the wire's half holds.

**Gate.** As M1's; for the rerun's command, `scripts/ci-gate.sh <worktree> --gates probes` on its branch in MAWS. Then the pull request, MAWS's rehearsal (the MAWS side's M5) on its head, and M5.

### M5 — Track V: the live case, the pull request's review, the release

**At its end.** The `video` case has passed on the second Mac against the pull request's head, on an engine build of the list. MAWS's rehearsal has read the set at that head. The branch review at high is clean. The dispatcher has merged the pull request, which is the release. The composite's writer has the merge commit, the sminos version and the set's digest for X1 and for MAWS's pin.

**Touches.** `sminos/tests/mods/live-sheet-check.py` (the case `video`, and its line in the head's list of cases); this document's Progress and Outcomes.

**Interfaces.** Consumes everything of Track V above.

**Decisions.**

- The case, in one terminal session launched with one directory given by `--add-dir`, with a small real recording of each type in its launch folder: the model is asked to put one question that references a recording and places it in the context; the record is then read for `videos`, the files under `videos/` are compared with the recordings, and `show` is read for its line. Then, each a turn: a recording outside the session's folder, with a broad allow rule for Read in the session's settings; one that the guard loaded with `--guard-plugin` denies (SKIPPED, never passed, without the guard, as `secret` does); and a text under a `.mp4` name. After each: the record's state shows the changes that turn should make and no other, each file under `videos/` is the recording its name is the hash of, no file under `sheet/` holds the refused file's bytes, and no temporary file is left. The case also records, and judges nothing by, whether the settings' read names the directory given at launch, and whether a recording under it is taken (V3).
- The limit is seen as it is, once: with a settings PreToolUse hook on Read that denies every Read, a text is refused and a recording is taken. The case records it as the limit's observation, neither a pass nor a failure of the route, so a build on which the hook starts refusing a recording is noticed.
- It runs on an engine build of `VIDEO_ROUTE_BUILDS`, named in its output. On another build its first check fails, and the probe is run on that build first (§S9, "The rerun").
- The prompts name the files, so the model writes a few lines: the bounds are the suites' to prove.
- The spend is read from the gateway's ledger and written into Progress; the case is given what is left of the owner's cap and stops before a request that would pass it.
- A set that moves after the rehearsal is rehearsed again before the merge, as C10's was.

**Does not touch.** Anything shipped.

**Proves.** A1, A2, A3, A6 live. Track V's rows of "The acceptance, by clause" are read once more against Progress, and each either names its proof or is said not verified with its reason.

**Gate.** doperpowers' gates on the head; the live case; the branch review (high); the merge by the dispatcher.

## Concrete Steps

**Before any command:** the first two paragraphs of "Constraints on every milestone".

**M1 (Track H).** In doperpowers, in the worktree `.claude/worktrees/question-sheet-c9`, its branch brought up to `main` at or after `3cc2887b5`:

    python3 -I sminos/tests/sheet-contract.gen.py            # writes sminos/types/sheet/ (the dispatcher's allowance)
    python3 -I sminos/tests/sheet-contract.gen.py --check    # expect no difference, and the count of cases and examples it prints
    python3 -I sminos/tests/sheet-vectors.gen.py
    scripts/bump-version.sh --plugin sminos                  # once; again on the merge where another change landed first
    git push origin question-sheet-c9
    ci-gate                                                  # from the worktree, on the pushed head

Expect `GREEN` and one `PASS` line for each gate M1 names. A RED run is read from the failed gate's log, whose path the line gives; nothing is run in place to reproduce it.

To see it by hand, on the second Mac, in a scratch `$SMINOS_HOME` with the checkout's plugin loaded: ask a terminal session's agent for a question whose two options each have a small HTML page as a preview, then

    sminos sheet show --session <id>

and expect each of the two options' lines to end `(HTML preview)`, and `sminos sheet version` to print `"set": 5` and `"putStorage": true`.

**M2 (Track H).** On the second Mac, with the model gateway's keys in the environment and Track H's share of the cap:

    sminos/tests/mods/live-sheet-check.py --case html-preview

Expect every check of the case `ok` and the spend it prints under what it was given.

**M0 (Track V, now).** On the second Mac, in a checkout of MAWS's branch `question-sheet-c9-probe`, in `spikes/protocol-probe/`:

    QC9_ENGINE=<the engine's binary> QC9_FEATURES=<the feature-gate cache's JSON> node run-pass3.mjs qsheet-c9
    QC9_ENGINE=<the engine's binary> QC9_FEATURES=<the feature-gate cache's JSON> node run-pass3.mjs qsheet-c9-terminal

Each begins with its preflight and prints the engine's build, the two mods as loaded and the one model route, the stand-in's loopback address; a run that prints anything else there stops before its first cell. Each writes its fixtures under `fixtures/qsheet/`. The findings are written by hand from them, as C0's were, with the three results each stated, and committed with them. Then, from MAWS's main checkout:

    scripts/ci-gate.sh <worktree> --gates probes

Expect the run green, the new block of `fixtures.test.mjs` among it. V1's outcome, V3's directories, V18's build and §S3's step 4 are then written here and committed apart, with the findings' path in the message. A stop is reported to the composite's holder the same day, with the findings.

**M3 and M4 (Track V).** In doperpowers, in a worktree cut from `main` after Track H's release (branch `question-sheet-c9-video`), the same commands as M1's. M3's measurement of the lock's hold is read from the `sminos-suites-c` gate's log, where its test prints the two figures. The rerun's command is built in MAWS and held by `scripts/ci-gate.sh <worktree> --gates probes`; run for real it is §S9's line, on the second Mac. To see it by hand, on the second Mac: ask a terminal session's agent to put a question that references a recording in its working directory, then `sminos sheet show --session <id>`, and expect, under the question, a line `  video: <the path>`, and under `sheet/<id>/videos/` a file whose SHA-256 is its name and whose bytes are the recording's.

**M5 (Track V).** On the second Mac, on an engine build of `VIDEO_ROUTE_BUILDS`, with the model gateway's keys in the environment and what is left of the cap:

    sminos/tests/mods/live-sheet-check.py --case video --guard-plugin <the guard's directory>

Expect every check of the case `ok`, the guard's part not SKIPPED, and the spend it prints under the cap.

**The order the two repositories land in.**

1. *Now, side by side:* Track H's M1 here, and M0 on the second Mac. Neither waits for the other.
2. *Track H's release.* On the pull request's head MAWS's M1 rehearses the pin: the reader as it stands reads every record of version 5, so a record MAWS cannot read is found while the set can still change under the number 5. Then M2 and the merge here. From it the tool takes a marked option on every machine whose plugin updates, and until MAWS's Track H lands a surface draws such a preview as its text (§S8's rows 1 and 2).
3. *Track H in MAWS:* the pin, the card's frame, the owner's look at its pictures, and its landings, as the MAWS side's document says.
4. *Track V*, on the owner's ruling of M0's outcome and after the review of the revision: M3 and M4 here, MAWS's rehearsal of version 6 on their head, M5 and the merge; then MAWS's Track V. A MAWS that draws a video on a machine whose plugin is earlier finds none to draw.

Each doperpowers merge is safe alone: nothing an earlier MAWS reads changes shape (V5, V9), and no surface can fetch a video's bytes until MAWS's Track V serves one.

## Outcomes & Retrospective

Pending.

## For the composite's writer

Each entry is a sentence of the composite this side's work overturns or sharpens, with the replacement proposed and a line of evidence. An entry keeps its number: 11 to 22, 30 and 31 are the MAWS side's document's, and 23 to 29 and 32 are this document's again.

1. *Ruled by the owner, 2026-12-06: "Accept, state the limit".* **§2.3, the first rule [binding]:** "A video is copied only where a Read of that path would have been let through to the file: by the check, which runs the guards' and the settings' rules, and by what runs only for a call … where C9's plan cannot establish on the pinned engine that every pre-call decision was honored, a video is refused", and the acceptance's "a guard or a settings hook that allows the check of a video's path and denies the call refuses the video". **Final text proposed, for the rule:** "A video is copied only under every decision the engine gives a Read of that path: the check's, which runs the other plugins' checks and the settings' rules, and each decision the engine runs for the call itself, which on the probed engine is every other plugin's `tool.call` hook. A settings PreToolUse hook on Read is run by the engine for no Read of a path that Read refuses by its name, so it is asked for no video and guards none. That is a stated limit, which the owner accepted on 2026-12-06 (\"Accept, state the limit\")." **For the acceptance:** "a guard that allows the check of a video's path and denies the call refuses the video; a settings PreToolUse hook on Read is asked for no video (the stated limit)". **And where §2.3 says the probe is to settle "whether that refusal can be told from a guard's":** "It can: the module's own hook on the call sees the path the engine was handed and what the engine returned, and a hook that answers in the engine's place is turned by the host into an error of its own." **Evidence:** MAWS `spikes/protocol-probe/findings-qsheet-c9.txt` (engine build 2.1.337), "Authorization" and "Provenance"; its fixtures `qsheet-c9-auth` and `qsheet-c9-prov-a`, `-prov-b`.
2. *Before M1.* **X1 and X7:** "an option may carry the member that marks its preview as HTML (… its name is the plan's)". **Proposed:** the member is `previewFormat`, which the tool takes as `"markdown"` or `"html"` and the record keeps only as `"html"` (V9). **Evidence:** the module's `check` denies a whole call for a value outside an enumeration; an option is a loose object to MAWS's reader (`SheetOptionSchema`).
3. **X1:** "a captured reference may be a video, of one of three media types … The how is C9's plan's, by fields an earlier reader ignores … or by a version the two sides negotiate". **Final text proposed:** "a question may hold `videos`, a member beside `references`: each a captured video with its place among the entry's references, its media type, its hash, its length, and the size and time \"changed since asked\" reads. A video is never an entry of `references`, so a reader of an earlier build passes it over and no entrance of an earlier MAWS can resolve its hash. It is published as the set's version 6." (V5, §S1; where its bytes are kept is entry 24). **Evidence:** `StoredReferenceSchema` in `src/shared/sheet/model.ts` is a discriminated union of two kinds, and `readState` answers `UNREADABLE.schema` for a record that fails it; `bodyFrom` in `src/services/sheet/service.ts` resolves a hash against `references` alone.
4. *Before M1.* **§1's table and C9's "The bound on an HTML preview":** recommended 20,000, "once the plan has measured two or three real mockups against it". **Settled:** 20,000 characters for a preview marked HTML; 8,000 for Markdown (V10). **Evidence:** three mockups of 7,341, 9,222 and 11,341 characters; twelve at the bound encode to about 270 KB, under `SHEET_VIEW_PAGE_BYTES` (512 KiB) and the hub's 512 KiB record.
5. **§1:** "The lengths, the twelve options and the rule on previews are rules of the tool's input, checked at the call". **Sharpened:** the 8,000 of a Markdown preview becomes a rule that refuses its entry alone, where it denied the whole call; the schema states the larger bound (V10). **Evidence:** `INPUT_SCHEMA` states `preview` once for every option, and a call that fails the schema is denied whole (`check` in `sheet-model.tsx`).
6. **§2.3, the third rule:** "The file's name decides nothing." **Final text proposed:** "The file's name decides nothing about what is copied. A reference goes through Read as every reference does. Where Read reads it, as a text or as an image, it is captured as Read gave it or refused by Read's own bound, whatever the file holds: a recording under a text's name is such a file. Only where Read itself refuses the file, which it does by the name, is the file a candidate for a copy, and there the bytes decide: a video's signature keeps it, and anything else is refused in Read's own words and never copied raw." (V2). **Evidence:** the findings' "Name against bytes": a recording under `.txt` is read as text, and a text under `.mp4` is refused as a binary file, ahead of the settings hook.
7. **§2.3, the fourth rule:** "A record's video bytes, those it keeps and those of calls in flight, are bounded together, and an entry that would pass the bound is refused alone … The value and what reclaims room are the plan's". **Final text proposed:** "A record's video bytes are bounded together at 256 MiB, as the bytes on disk in the record's `videos/`. A video is copied by the step that applies its call, under the record's lock, so no call in flight has bytes anywhere else to count: the step adds what `videos/` holds and the video's own size before it copies, and refuses alone the entry that would pass the bound. Room comes back when a file is removed, by one reclaim that every step, every start and the fallback run under the lock, before a step admits a video and after a writer replaces the state: it removes whatever in `videos/` no open question names, a copy an earlier step left unfinished among it. A video the step refuses is never a file under its hash. Two limits are stated: a revise is judged with the recording it drops, and a refused entry's copy counts against the entry after it until the step ends." (V4, V7, V8). **Evidence:** a call's step is refused where no start made a record (`_step_locked`, `no-record`); nothing removes a body under `refs/` today (`_sweep`); `bodyFrom` serves a file's bytes only for an open question; the review of 2026-12-06, findings 3, 4, 6 and 7.
8. **§2.3's last paragraph and C9's "What of a video file goes to the hub":** "Whether to keep in its place a derivative … is open". **Settled:** the whole copy (V14). **Evidence:** the composite's three reasons; and that the hub and the Mac name the same bytes by one SHA-256.
9. **C9's "What the model sees":** recommended nothing new. **Confirmed** (V13). **Evidence:** `answer_line` and `question_line` in `sminos_sheet_step.py` read labels, the human's text and a question's own lines, and no preview, reference or video. What a compaction carries after the route's Read call is M0's.
10. **C9's Edges:** "this child's version is cut from the set as it stands at its first milestone, which since C8 is version 3"; "blocked-by: two landings of the Task Board's B7 in MAWS". **Replacement:** "which since C10 is version 4, so Track H publishes version 5 and Track V version 6" (entry 27); and B7 landed in three (MAWS #1039, #1065, #1068), all on master. **Evidence:** `sminos/types/sheet/MANIFEST.json`, `"version": 4`; X1's own last sentences.
23. **Does not arise.** It was for outcome C; M0's provenance is a pass (the findings' "Provenance").
24. **X1:** "a captured reference may be a video … its bytes kept under `refs/` as any body is". **Final text proposed:** "…its bytes kept under `videos/<sha256>`, a directory of the record that holds videos alone and that the record's writers alone write and empty. A body under `refs/` is never removed, and a video's is, once no open question names it." (V6, V8). It bears on the store's H4, which reads a question's video from that directory, and on MAWS's reader (the MAWS side's E3). **Evidence:** `RECORD_KINDS` and `record_problem` name a record's directories; an earlier step and MAWS's reader open named files and list nothing.
25. **§2.3, the first rule:** "A path outside the session's working directories is refused as before", and P3's verdict that such a path "gets `ask` from the check in every permission mode … and is therefore refused". **Final text proposed, for a video:** "The module confines a video itself, on its resolved path: it must lie inside the folder the session was launched in or inside a directory the settings name. The check's `allow` is the session's permission and not a place: under a broad allow rule or in the bypass mode it is given for a path anywhere. A directory added while the session runs, by the terminal's `/add-dir` or by the host, is not one a module can establish, and a directory given at launch counts only where the settings' read names it; a video under any other is refused, and the agent copies the recording into the project. That is a stated limit, which bears on a MAWS-run session whose folders the host added." A text and an image stay under the check alone, as Read reads them. (V3). **Evidence:** the findings' "The working directories": `$.session.root()` is the launch folder and `$.session.cwd()` follows the shell; `$.settings.read()` names the settings' directories and not one added live; a host's addition raises no event; a directory given with `--add-dir` at launch was not observed, and M5's live case and the rerun record it.
26. *Ruled by the owner, 2026-12-06: "Off until reprobed".* **§2.3, "on the pinned engine":** the composite speaks of one pinned engine, and the charter's D-1 has the product run whatever engine is installed. **Final text proposed:** "A video is captured only on an engine build on which the probe's facts were shown, which the plugin lists (`VIDEO_ROUTE_BUILDS`; first `2.1.337`). On any other build a reference to a video is refused, and says so. A build is added by running the probe on it, which is one command and spends nothing, in the second Mac's weekly live round: where the run is whole in both its halves and its facts are the proved build's, a patch release of sminos names the build; where the run is not whole or any fact differs, nothing is released and the run goes to this document's writer as a new probe's findings would." (V18, §S9's \"The rerun\"). **Evidence:** the order of a call's decisions is a fact of a build (the findings' "Authorization"); `$.session.version()` gives a module its build.
27. **The child is two tracks** (the composite's holder's direction of 2026-12-06). C9's section has one acceptance list, one set version and one look by the owner. **Proposed:** "C9 is built as two tracks. *Track H*, an option's HTML preview, is first: the marker, its bound and the set's version 5 in sminos, the frame on the card in MAWS, its own release, live run and landings, and the owner's look at its pictures (two HTML previews on a narrow and on a wide card) before its last landing. *Track V*, a video on a question, is second: its probe runs beside Track H; the capture, the set's version 6 and MAWS's reading and drawing of a video follow the probe's outcome, with the owner's look at pictures of a placed video before its last landing. Each clause of the acceptance is closed by the track that bears on it, and Track H's landing does not wait for Track V's." With it, three sentences change: "the set: its next version is published at this child's first milestone" becomes one version a track; "the owner has seen pictures of the built card … before the last landing" becomes one look a track; and Acceptance 21, whose one question holds a recording and two HTML previews, is observed in two parts, and whole once Track V has landed. **Evidence:** both documents' "The acceptance, by clause", which name a track for each clause.
28. **Does not arise.** It was for outcome D; M0's compaction is a pass (the findings' "Compaction").
29. **X1 and X2, the set's version 5.** doperpowers #784 (`3cc2887b5`, sminos 1.91.0) gave the door `put --storage <id>` and `sheet version` its `putStorage`, and left the set at version 4 with the text owed (TECH-DEBT row 74). **Proposed, where the composite lists what a version publishes:** "Version 5 also states the door's storage address and `putStorage`, as #784's door does them." (V19). **Evidence:** the row; `put`, `append` and `told` in `sminos_sheet.py`.
32. **§2.3, the second rule [binding], and the acceptance's "a file rewritten in place meanwhile is kept as the bytes then read":** "The copy opens the file without following a link and matches its identity, device and inode, to the resolved path's, so a link swapped in after the decision is refused. A rewrite of the same file between the decision and the copy is no breach: permission is on a path, and Read too would read the bytes as they are then." **Final text proposed:** "The copy opens the resolved path by a traversal that follows no link, directory by directory and then the file, so a link put anywhere on it after the decision is refused; and it holds the open file to what the module saw when it decided, its size and its time, and refuses one that differs, so a file replaced or still being written is asked again. Every decision is of a path, so a different regular file put at the same path meanwhile, with the same size and the same time, is copied as that path's file: a stated limit." **For the acceptance:** "a file whose size or time moved between the decision and the copy is refused, and the agent calls again". It is stricter than the sentence it replaces, in the safe direction, and is the composite's holder's disposition of the review's first finding (2026-12-06). **Evidence:** an identity taken at the copy alone compares the file with itself; `port.stat` gives the module `realPath`, `size` and `mtimeMs` when it decides (the findings' "Links").

**For the owner, through the writer:** nothing open. The cap is given (US$0.50, V16), and the owner ruled entries 1 and 26 on 2026-12-06. **For the dispatcher:** the rerun of the probe in the second Mac's weekly live round, once M4 has made it one command (§S9); and Track H's branch review, named at medium here where the brief named high for the sminos side before the tracks were cut (the capture, which that rung was for, is Track V's and stays at high).
