# Question sheet, C10 — the sheet takes a press: execution (2026-12-03)

> **Composite:** `docs/doperpowers/specs/2026-11-23-question-sheet-design.md` in the MAWS repository, child **C10** (The sheet takes a press). **Parent pin:** MAWS commit `f2b18e2fc`, the file's last commit (SHA-256 of its body `7004f7c9209bdce6b2a07b47b1322f6225e6788e420646bc9292c3fa3fa3a525`), read on MAWS master `3b9684d81`. **Ticket:** doperpowers #724, a child of #723 (the hosted store's H6). The child's section in the composite ("### C10: The sheet takes a press") is its spec. Its design is the composite's §4.1 ("A line from a press"), §4.2 ("A line that names its bound"), §4.3's first paragraph, §5.2, Acceptance 22 and the entries of X1, X2 and X3 that name C10, binding where they are marked; and the hosted store's design (MAWS, `docs/doperpowers/specs/2026-12-03-hosted-store-design.md`, approved baseline `62385ec88`), its sections 4 and 10, its H4 and H6 and its Z6. This document carries the constraints, the decisions the composite left to this child, the interfaces and the milestones, and nothing of the design.
>
> **Two repositories.** doperpowers (this one), whose `sminos/` plugin holds the sheet's record, its door, its step, its module and the published set; and MAWS, whose reader pins that set. A path that begins `src/`, `test/` or `scripts/ci-gate.sh` is MAWS's; every other path is this repository's.
>
> **Written against:** doperpowers `origin/main` at `821f522b2` (sminos 1.77.1; the set at version 3, digest `4810abe1…6318`) and MAWS master at `3b9684d81`. Every fact below about what exists was read there and names its file and symbol.
>
> **Read before M1:** the composite's passages named above; `sminos/types/sheet/README.md`; `sminos/CLAUDE.md` and `sminos/skills/sminos/scripts/CLAUDE.md`; the opening comments of `sminos/skills/sminos/scripts/sminos_sheet.py` and `sminos_sheet_step.py`, and `drain`, `accept`, `answer_line`, `append`, `told`, `model`, `_due_of`, `_adopting` and `_step_locked` in them; the head of `sminos/tests/sheet-contract.gen.py`. **Before M2:** `sminos/hooks/mods/CLAUDE.md`; `check`, `runDrain` and `step` in `sminos/hooks/mods/sheet.tsx`; `pinned` in `sminos/tests/test-older-cli.sh`. **Before M3:** MAWS's `test/fixtures/sheet/PROVENANCE.md`, `src/shared/sheet/model.ts`, `read.ts`, `bind.ts` and `view.ts`, and `src/services/sheet/door.ts`.

After this child, an answer or a dismissal that a person pressed on the hosted page can wait at the hub for days and still be safe to hand to the Mac that asked. The Mac's door (`sminos sheet put`) takes the line with what the person was shown, the session's step judges that under the record's lock, and an answer that waited through a stop tells the agent when it was pressed, not when it reached the machine. A dismissal pressed on a question the agent has since rewritten no longer lands on the new wording: it reads `stale`, and it reads `stale` again however often the machine hands it over. No press's line is ever lost to a session that still runs an older plugin, and a MAWS of before this child still reads every record.

Nothing in use changes. No surface sends such a line until the hosted store's H4 does. Every line of today is appended, applied and delivered as before, and each mix of an earlier and a later sminos and MAWS does what §W10 says.

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-03) This document written against doperpowers `821f522b2` and MAWS `3b9684d81`.
- [x] (2026-12-03) The buildability review of the execution section, run by the composite's holder on `92e31aa4b`: eleven findings, verdict not to dispatch M1 yet. All eleven taken, by rule: a press's call is admitted only to a record that holds something, and an adopter of this version fails closed (J14, finding 1); the door's pick check is owed only against the question the bound names (J9, finding 2); `put` prints a press's verdict from the record (J15, finding 3); `startSet` is history and the form with no session is asked first (J7, finding 4); one snapshot of the two tails (J16, finding 5); the recipe's retry (Concrete Steps, finding 6); the envelope's guard kept, as the writer ruled (§W7, finding 7); the vectors' receipts and the version's bump in M1 (§W9, finding 8); MAWS's fixture loader and the cards' body (§W11, finding 9); the rehearsal tied to the set that merges (finding 10); the digest's integers (§W3, finding 11).
- [x] (2026-12-03) The narrow re-check of the repair of findings 1 to 4: J14's guard and J9's pick check hold, and `startSet` is used for nothing but words. Two things found and taken: what `put` prints for a press is bound to the record the append was made to, by its incarnation, with the receipt known under the append's lock where that record is gone or replaced (J15); and a failed or timed-out `version` is capability unknown, never an earlier door, with both forms dispatched ahead of the migration (J7, §W5). It is the document's last review: the fixes it led to are checked by the milestones' task reviews and the branch reviews.
- [x] (2026-12-03) The composite's writer ruled the rest of the last section: entries 5 and 6 as amended, and 12, 13 and 14, all taken; the rollback limit entry 14 names is accepted as a stated limit. Every entry is ruled and M1 may freeze the set at version 4. The writer folds the rulings into the composite in MAWS; the parent pin moves past that rewrite when it lands.
- [x] (2026-12-03) The composite's writer ruled the eleven entries of the last section: 1 to 7, 9 and 10 taken as proposed, the two marked *before M1* among them; entry 8's sentence cut, so an envelope's line changes only in the time it gives (J6, §W7); entry 11's two limits accepted. The dispatcher allowed the two generators to be run in place. The writer folds the rulings into the composite in MAWS; the parent pin moves past that rewrite when it lands.
- [ ] M1 — sminos: the press's line, its file, the bound judged by the step, the pressed time in the envelope, the set at version 4.
- [ ] M2 — sminos: the module finds a waiting press's line; the earlier copy's door, step and reader beside this version; the acceptance on a real record; the pull request.
- [ ] M3's rehearsal on the pull request's head, then the doperpowers branch review (high) and the merge by the dispatcher.
- [ ] M3 — MAWS: the pin at version 4, read by the reader as it stands.
- [ ] The MAWS landing (one pull request).

## Words this document adds

- **A press.** The owner's act on the hosted page or in the MAWS app, as the hosted store keeps it at the hub and a machine hands it to the door (the store design, section 4). **A press's line** is an inbox line that carries the member `press`; **a line of today's** carries none.
- **The door, the step, the module.** `sminos sheet put` (`append` in `sminos_sheet.py`); `sminos sheet step` (`_step_locked` there, `apply` in `sminos_sheet_step.py`); `sminos/hooks/mods/sheet.tsx`, which orders steps from inside the engine's process.
- **The set.** `sminos/types/sheet/`, the published contract MAWS pins as `test/fixtures/sheet/set/`.
- **This version, earlier.** This version is the set's version 4 and the sminos that publishes it. An *earlier* door, step, module or reader is one of before it.
- **The earlier copy.** sminos 1.77.1 as committed at `821f522b2`, extracted in a test by `git archive` as `pinned` does in `sminos/tests/test-older-cli.sh`: the real door, step and reader of the version before this child.
- **The bound.** What a press's line says the person was shown: the question's id, its revision and its digest (§W3).
- **The press file.** `press.jsonl` in a record's directory (§W1).

## Verification

- This document: one adversarial review of the execution section's buildability with nothing but the document and the code (`doperpowers:adversarial-reviewer`), run by the composite's holder before M1 is dispatched, and one narrow re-check of the repair of its first four findings; both are done (Progress). What they led to is checked by the milestones' task reviews.
- Each milestone: the task review of doperpowers:subagent-driven-execution at its boundary. M1 is reviewed before M2 starts (M2's tests order M1's step and door).
- **The doperpowers branch** (M1 and M2, one pull request): doperpowers:review-code at **high**. A fault here loses the human's answer, applies it twice, or lands a dismissal on a question the person never saw. The lens: whether any ordering of a put, a step of this version, a step of the earlier copy, a death and a resume applies a press's line twice, skips it without a verdict, or applies it against a question other than the one its bound names; whether a key that has a verdict is ever judged again; and whether a line of today's is treated differently than before.
- **The MAWS branch** (M3): doperpowers:review-code at **medium**. It changes no file outside the copied set, its provenance and tests; the lens is whether each test observes the reader as it stands or was bent to pass.
- A fix made after either branch review is reviewed at the same rung, once, narrowly.

## Constraints on every milestone

**Before the first command, in every brief made from this document.** The machine an executor works on is kept clean, and a brief says so in its first lines, above the task: nothing is installed there, nothing is built there, and no test runner, Electron app, daemon, engine or `claude plugin test` is started there (the owner's rule). doperpowers' gates run through its ci-kit (`ci-gate` from the worktree, on the pushed head; a throwaway commit for RED). MAWS's run through `scripts/ci-gate.sh <worktree> --gates static,unit,probes --class1a pool`. The only programs run in place are the set's generator (`sminos/tests/sheet-contract.gen.py`, write and `--check`) and the vectors' (`sminos/tests/sheet-vectors.gen.py`), each with `python3 -I` (the dispatcher's allowance of 2026-12-03): they write files and start nothing, which is neither a build nor a test run. Every suite and every gate still runs on CI alone. Anything that needs a real engine goes to the second Mac, under the host alias the dispatch brief names; nothing in this child does (J11).

**No model call.** A paid live run is the owner's to approve. The acceptance is met by suites and by scripted runs on a scratch home; no `live-*` check is run and none gains a case.

**Binding inheritance.**

- §4.2's "A line that names its bound": the step judges the bound as it applies the line, under the record's lock; the key is looked up first and a key that has a verdict is never judged again; a mismatch of the revision or of the digest, either alone, reads `stale` with nothing applied, for a dismissal as for an answer; a question that is not open reads `closed`.
- §4.1's "A line from a press": no record that holds a press's line, queued or applied, or its outcome, is unreadable to MAWS of the version before; the pressed time is an answer's age; the bound is the id, the revision shown and the digest, and a press's retract is bound by its target's key alone.
- X1's three rules for a mix of versions; X2 (one door, one call a batch, the exits as published); X3 (the envelope's age). The store design's section 4, "The time of an act" and "Once", and section 10.
- §3's one writer: every change to `state.json` is a step under the record's lock, and every change from outside the tool is a line appended by the door under the same lock.
- The engine is unmodified (MAWS's charter, D-1). This child makes no claim about the engine's behaviour.
- Nothing in use changes. Each milestone's "Proves" says which existing suites show it.

**The repositories' rules.**

- **Both repositories are public.** No file, test, fixture, document or commit message carries a path under a person's home, a machine's name, an account, a hostname or a socket path. Fixtures use invented paths (`/Users/me/…`) and invented ids.
- doperpowers (`sminos/CLAUDE.md` and the two beside it): every file of `sminos/types/sheet/` is written by `sminos/tests/sheet-contract.gen.py` and checked byte for byte; the plugin's version rises once for the pull request (`scripts/bump-version.sh --plugin sminos`; the `version-bump` gate); an id, name or key read from a file or a line is checked whole (`fullmatch`). Work in the worktree `.claude/worktrees/question-sheet-c10`, branch `question-sheet-c10`, which holds this document.
- MAWS (`CLAUDE.md`): the pinned set under `test/fixtures/sheet/set/` is never edited; it is copied again whole by `PROVENANCE.md`'s procedure. Work in a worktree under its `.claude/worktrees/`, branch `question-sheet-c10`, from `origin/master`.

**Edges.**

- *The set's number.* doperpowers `main` holds the set at version 3 and no open pull request raises it, so this child's version is **4**. If C9 publishes first, M1 is cut from its version, takes the next number and restates its mixes (X1).
- *What this child builds on.* sminos 1.77.1 (`821f522b2`), which holds the spare worker's start (doperpowers #710, merged as #725) in `sminos/hooks/mods/sheet.tsx`. No open pull request touches `sminos/`. The Task Board's work moves the plugin's version from time to time: whichever lands second merges `main` and takes the next number.
- *The hosted store's H4* (MAWS #1007) consumes §W1 to §W6 and §W10. Nothing here waits for it, and nothing here builds what is H4's: the machine's refusal of a press before the door, the reader that lists a waiting press's line, and what the hosted page says.

**Facts of the code at the pins.**

- **A line is a strict object to every reader of today.** `line_error` (`sminos_sheet.py`) refuses a field outside `FIELDS` and a `by` outside `BYS`; the door refuses such a line with exit 2 and nothing appended; `drain` (`sminos_sheet_step.py`) skips it with no verdict, counts it in `inbox.skipped` and moves `inbox.offset` past it; `queued_lines` drops it. MAWS's `lineError` (`src/shared/sheet/read.ts`) is a port of the same check, so its reader drops such a line and still reads the record.
- **An outcome copies its line's `by` and `at`** (`accept`), and to MAWS a pending outcome's `by` is `SheetBySchema`, an enumeration of four inside `StoredOutcomeSchema` (`src/shared/sheet/model.ts`). A record whose `pending` holds a fifth value fails `SheetStateSchema` and reads `UNREADABLE.schema` (`src/services/sheet/reader.ts`). Every record-sourced shape there is a loose object: a member it does not know is taken.
- **A `stale` verdict is an answer's alone, in both repositories.** The set's `state.schema.json` and MAWS's `SheetVerdictSchema` each hold one `stale` variant, with `kind` the constant `answer`. A record whose `verdicts` holds a `stale` of kind `dismiss` fails MAWS's parse whole.
- **The step writes the record whole.** `apply` works on a deep copy of the state it read and `_step_locked` writes that copy, so a member an earlier step does not know survives its replace. A start writes `.start-receipt.json` in the stepping session's staging, with `fence: 1` since C8.
- **The module and the step are one build.** The module runs `<its plugin's root>/skills/sminos/scripts/sminos sheet step` (`port.run` in `sheet.tsx`), so a session's step is the plugin its engine loaded. MAWS finds its own `sminos` (X2), so a door and a step can differ.
- **The module's check** (`check`, `runDrain`) orders a drain when `inbox.jsonl` is longer than the view's `offset`, by one stat on a five-second timer and at its hook dispatches; a nudge from the door can be lost.
- **The door** stamps `at` where a line names none, assigns `batch`, appends to `inbox.jsonl` under the lock, pads an inbox shorter than the committed offset and puts a newline before its lines after an unfinished write. It does not look a key up: a line sent again is appended again, and the step answers its first verdict.
- **The envelope tells an age only across a stop.** `answer_line` writes "(asked …, answered …, while this session was stopped)" from the outcome's `at` where `acrossStop` is true, and no time otherwise. The `<sheet-delivery>` block carries no time. Nothing parses that parenthesis: MAWS's reader of arrivals reads the block.
- **The digest is MAWS's today.** `questionDigest` (`src/shared/sheet/bind.ts`) is the SHA-256 of the RFC 8785 canonical form (`canonicalize` in MAWS's `apps/org-protocol`) of `boundQuestion`'s value, taken over a question of the reader's model, whose strings `modelOf` has already written with each lone surrogate as U+FFFD. A remote line is stamped by the device's class (`byOf` in `src/services/sheet/service.ts`): `maws` for a native device, `desk` for the phone's page.
- **MAWS's reader opens named files** (`state.json`, `inbox.jsonl`) and never lists a record's directory. Its gated suites run no sminos: they read the pinned set.
- **`put` prints what the bridge answered.** `told` asks the keeper's bridge (`nudge`) and prints, for each key, the verdict that bridge's own step returned, which that step read from `verdicts`; or `queued`. A door and the bridge it asks can be of different builds.
- **The door checks an answer's picks against the question as it stands** (`pick_error` in `append`): where the question is open at the line's revision and a pick is no label of it, the whole call is refused, exit 2.
- **An adopting start deletes the successor's own record.** `_adopting` drains that record's inbox in memory and never writes the result; `_detach` removes the directory before the adopted record's replace carries the drained verdicts. Adoption is due only for a record that holds no question, no pending outcome and no closed entry (`_due_of`), decided under that record's own lock, which is the lock the door appends to it under. A closed entry is kept for a record's life, so a record that held a question never passes that test again.
- **The door lets go of the record before it prints.** `append` appends under the record's lock and returns the stamped lines; `told` then resolves the address again, nudges and prints, with no lock held. A `/clear`'s removal, a detach or a record made anew at the same path can come between. A record is told from one made at its path since by `record_identity` (the directory's device and inode with the nonce in `.incarnation`) and `same_record`, which only a True answer of may be acted on.
- **A verb with no session waits on the migration.** `main` (`sminos.py`) runs `cmd_sheet` ahead of `migrate()` only for a sheet verb given `--session`, and for `surfaces`; every other form runs after it, behind the registry's lock. A verb the parser does not know never gets there: the parse fails first, and `main` exits `EXIT_USAGE`, 2, with the parser's usage on standard error and nothing on standard output.
- **A reload keeps the module's start.** `sheet.kept.started` survives a reload of the plugin and no start is ordered again (`isStarted` in `sheet.tsx`), so the start receipt stays the one the plugin loaded before wrote.
- **The published fixtures hold no receipt**: a side is a record's `state.json` and `inbox.jsonl`. Fourteen of the internal vectors under `sminos/tests/sheet-vectors/` hold a start receipt in their `after`.
- **MAWS's component support parses every `show.*.json` at import** (`PIN_CASES` in `src/renderer/src/sheet/test-support/pin.ts`, through `SheetModelSchema`), and desk-web parses a card's body with `SheetCardsBodySchema` (`src/shared/sheet/cards.ts`).

## Decisions settled at authoring

**J1 · A press's line is marked by a member, `press`, and keeps one of today's four `by`.** A fifth value of `by` cannot meet X1: `accept` copies `by` into the pending outcome, where MAWS of the version before reads it through an enumeration of four and loses the whole record. A new member passes that reader, since an outcome is a loose object to it. `press` is an object, `{"at": "<the time it was pressed>"}`, so the mark and the pressed time are one member and a line cannot carry one without the other.

**J2 · The origin's name is "a press", and both pressing surfaces carry the same mark.** `by` goes on saying which surface it was, in today's words, as the machine side stamps it by the device's class today: `desk` for the hosted page, which takes desk-web's place, and `maws` for the MAWS app on another Mac. sminos does not read `by` on a press's line beyond its four values.

**J3 · A press's lines go to a file of their own, `press.jsonl`.** An earlier step opens `inbox.jsonl` and nothing else, so a press's line is out of its reach whichever step ran last and whichever runs next, with no guarantee to keep about a process the door cannot see. Keeping the lines in the inbox and letting a step of this version go back over what an earlier step skipped was weighed and lost: it makes an earlier step's skip load-bearing, it has the earlier step consume the line, which X1 forbids in so many words, and it falsifies the set's reading that a skipped line did not come through the door. A guarantee before the append lost because a stopped session's next plugin is not knowable: the rollback case defeats every form of it.

**J4 · A dismissal's `stale` is kept in a member of its own, `laterVerdicts`.** §4.2 binds the verdict's name and X1 binds that no record becomes unreadable; `verdicts` cannot hold a `stale` of kind `dismiss` and keep both (Facts, above). So a verdict whose shape version 3 does not state is kept beside `verdicts`, where earlier readers do not look, and the step looks a key up in both. Writing it as an answer's `stale` was weighed and lost: it would publish a `kind` that is not the line's. The composite's writer took it (entry 1 of the last section).

**J5 · The set takes `boundQuestion`'s definition as it stands.** One definition then serves the phone of today, MAWS's machine side and the step, so an earlier phone's Send cannot be refused for a digest that does not meet. It is reproducible in Python exactly, because of what the value is: every object key is a fixed ASCII name, every number is an integer both languages hold exactly (0 to 2^53 − 1), and for a string with no lone surrogate Python's `json.dumps(…, ensure_ascii=False)` and ECMAScript's `JSON.stringify` write the same bytes (the same seven short escapes, `\u00xx` in lowercase for the other controls, nothing else escaped). §W3 states the form without naming either language, and `digest/vectors.json` holds both sides to it. A later definition is a new member of the bound beside `digest`, never a change to this one.

**J6 · The envelope's block does not change, and its line changes only in the time it gives.** Where an answer's outcome carries `press`, "answered" in the parenthesis an answer has across a stop is the pressed time (§W7). No sentence is added. A press that waited at the hub while its session's process stayed up (a Mac asleep, a Mac off the network) is applied by a drain, not a start, and its line gives no time, as any answer's does there today. A sentence saying when such an answer reached the machine was weighed and lost: the agent already knows the answer is being delivered now, so that time is nothing it can act on, and a new sentence in the envelope is one more for C1's behaviour baseline to cover.

**J7 · What a caller reads to learn that a door can take a press is `sminos sheet version`, asked with no session first, and only one answer of it means an earlier door.** It appends nothing. An earlier door has no such verb, and says so in one known way: its parser's usage error, exit 2 with nothing on standard output, which it gives before it reads anything. A probe that failed any other way, or did not answer in time, proves nothing: the capability is unknown and the caller asks again, so that no person is told to update a Mac that is current. For the same reason both forms of the verb run ahead of the migration, as a verb given a session does today: behind it, a current door could wait on the registry's lock and look like no door. The form with a session also fails where that session has no sheet (exit 3), which is not an earlier door either. With a session it adds two facts for what the machine tells the person: whether the session's process runs, and `startSet`, the set that the step of its last start knew, read from the start receipt as C8 reads `fence`. `startSet` is history, not the running plugin's capability. A reload keeps the module's start and writes no receipt (Facts), so after a reload onto a later plugin it reads too low and after one onto an earlier plugin too high. Nothing rests on it for safety: J3 keeps the line safe whatever it says.

**J8 · One call of the door holds a press's lines or lines of today's, never both; and a drain reads the inbox's unread lines before the press file's.** A Send is one press, so a mixed call has no honest caller. The order makes two files one sequence for every reader. Where a line of today's and a press's line for one question are unread together, the act made at the Mac wins and the press's reads `closed`, which is the hub's own sentence for it ("Not applied: already answered at ‹Mac›").

**J9 · A bound goes with `press` and with nothing else, and the door never refuses a line because its bound no longer holds.** A line that names a bound without `press` is not valid. The door judges that a bound is complete and agrees with its line. It reads the record for one thing more: today's check of an answer's picks is owed only against the question the bound names, so the door makes it where the question is open and the bound meets it, revision and digest, and admits the line without it otherwise. A press shown option A whose question, under the same id and revision, now offers B is then queued and read `stale` by the step; today's check would refuse the whole Send at the door and leave the press with no verdict. Whether a bound holds when the line is applied is the step's alone, which is what makes a retry safe.

**J10 · X1's rule is published as files.** Each fixture new in version 4 holds `earlier.before.json` and `earlier.after.json`: the model a reader of version 3 computes from the same record. The earlier copy's `sminos sheet show --json` is held to them here (M2) and MAWS's reader as it stands is held to them there (M3), so the same bytes state the rule and prove it in both repositories. They are not named `show.*`: MAWS's component support globs that name. It also parses each `show.*` it finds at import, so M3 has it take a case's `earlier.*` in their place (§W11).

**J11 · No engine run and no live case.** The step, the door and the reader are exercised whole by the suites, on real records, with the earlier copy for the mixes. The module's change is one more stat and one more number in the view, held by the module's tests on its harness. The envelope reaches the model by the routes it has, which this child does not touch. If a milestone finds that it rests on engine behaviour after all, that goes to the second Mac with a scripted model and is recorded in this document first.

**J12 · A MAWS milestone is in this child.** X1's proof is that the reader of the version before reads every record of version 4, and only now is MAWS's master that reader: H4 changes it. M3 pins the set and changes no reader. Its rehearsal runs on the doperpowers pull request's head before the merge, so a record that MAWS cannot read is found while the set can still change under the number 4.

**J13 · The earlier copy is pinned by commit** (`821f522b2`, sminos 1.77.1), fetched by `git archive` as `pinned` does, so the gates run the real door, step and reader of the version before, not a stand-in.
**J14 · A press's call is admitted only to a record that holds a question, a pending outcome or a closed entry.** The one record a move deletes is a successor's own, at its adoption, and adoption is due only while that record holds none of the three (Facts). A record that holds one never stops holding one. So with this rule, decided under the record's lock by the predicate `_due_of` uses, no record an adoption can delete ever holds a press's line, whichever build the adopter runs: an earlier adopter, which would delete a press file unread, finds none. Nothing honest is refused: a press names a question or a key of a sheet the person was shown, and a sheet with nothing on it shows no card. An adopter of this version also fails closed: while its own record holds a press file with a byte in it, `press` or `laterVerdicts`, it adopts nothing, detaches nothing and says why, so no ordering of a death, the detach and the replace can lose a press's line or its verdict. Carrying such lines over to the adopted record before the detach was weighed and lost: a key the successor's record had already judged would be judged a second time there, against §4.2's first rule.

**J15 · What `put` prints for a press's line is read from the record the lines were appended to, never from the bridge.** The nudge only wakes the session. The bridge that answers can be an earlier module's, whose step reads `verdicts` alone, and after a rollback `verdicts` can hold a later word for a key whose first verdict is in `laterVerdicts` (§W1). So the door reads the record itself, in §W1's order. It lets go of the lock before the nudge (Facts), so the reading is bound to the record that took the append: under the append's lock the door takes the record's identity, its incarnation minted if none is, and the verdict the record already holds for each key of the call. After the nudge it reads `state.json` again only from that same incarnation, proven before and after the read, and takes from it the verdicts that have come since. Where the record is gone, was replaced at its path, or cannot be proven the same, the door prints what it knew under the lock: a key's verdict as it stood then, or `queued`, which is true of a line that was appended. A reading taken after the lock by the address alone was weighed and lost: it would read no file, or another conversation's record, and print `queued` for a key whose verdict the door had already seen. A call of today's prints what it prints today.

**J16 · A reader takes the two tails as one snapshot.** Read apart they can show a queue that never was: a line of today's appended after the inbox was read, and a press's line appended after that and before the press file was read. A reader reads `state.json`, the inbox's tail and its size, the press file's tail, the inbox's size again and `state.json` again, and starts over while `seq` or the inbox's size moved. The inbox only grows, so where its size held, what was read is the record as it stood when the press file was read. No lock is taken, as today, so MAWS's reader can do the same.

## Interfaces and Dependencies

### §W1 · The record's new file and members (M1 publishes; M2, M3 and H4 read)

A record's directory gains one file:

    press.jsonl    a press's lines; append-only, one JSON object a line; written by the door alone, made at its first press

`state.json` gains two top-level members, and an outcome one. Each is optional and is written only where it holds something, so a record no press touched is byte for byte what version 3 writes:

    "press":         { "offset": <int ≥ 0>, "skipped": <int ≥ 0> }     how far press.jsonl is read, and its lines not valid; absent reads 0 and 0
    "laterVerdicts": { "<key>": <a verdict whose shape version 3 does not state> }
    pending[n]."press": { "at": "<time>" }                             copied from the line that was applied

At version 4 `laterVerdicts` holds one shape: `{"verdict": "stale", "kind": "dismiss", "at": …, "id": …, "current": <the question's revision now>}`. Every other verdict of a press's line has a shape version 3 states and is kept in `verdicts`: an answer's `stale` among them, whose `current` is the question's revision now, equal to the bound's where only the digest differed.

**A key's verdict** is looked up in `laterVerdicts`, then in `verdicts`. A step of this version writes a key into one of them. Both can hold a key only where an earlier step met a retract of today's naming a key that `laterVerdicts` already held: that step writes the key into `verdicts` and answers the retract `retracted`, where a step of this version answers `too-late`. `laterVerdicts` came first, so the key's verdict is the one it holds, to every step, reader and door of this version; the retract keeps the verdict it was given.

`press.jsonl` is a file of the record: it is listed in `RECORD_KINDS`, stays in the record through a keeper change and is removed with the directory. Its cursor is repaired as the inbox's is: a file shorter than the committed offset is read from its end and the door pads it; the door puts a newline before its lines after an unfinished write; a state made beside a press file that already holds bytes starts its cursor at that file's size.

The start receipt gains `"set": 4` beside `fence`, written by every start of this version.

### §W2 · A press's line (M1)

    { "v": 1, "key": "…", "kind": "answer" | "dismiss" | "retract",
      "id": "q7", "revision": 2, "picks": ["OAuth"], "text": "…", "images": ["uploads/….png"],
      "target": "<the key a retract cancels>",
      "by": "page" | "maws" | "desk" | "cli",
      "press": { "at": "<the time it was pressed>" },
      "bound": { "id": "q7", "revision": 2, "digest": "<64 lowercase hex>" },
      "batch": "…", "at": "<the door's time>" }

It is valid when all of these hold; the door refuses any other with exit 2 and nothing appended, and a step skips one it finds in the press file (it did not come through the door):

- with `press` and `bound` taken out it is a valid line of today's, of kind `answer`, `dismiss` or `retract`;
- `press` is an object of `at` alone, a time in the line's form;
- an answer and a dismissal carry `bound`, an object of `id`, `revision` (an integer from 1) and `digest` alone; `bound.id` is the line's `id`, and an answer's `bound.revision` is the line's `revision`;
- a retract carries no `bound`;
- as a caller hands it, it names no `at`: the door stamps its own clock on every press's line, so `at` beside `press.at` is always the door's time. A line of the press file carries one, and a step skips one that does not.

A line of today's is what `inbox-line.schema.json` says, unchanged: one that carries `press` or `bound` is not valid there. The cross-field rules are the README's, since the set's schema keywords cannot state them.

### §W3 · The digest (M1 publishes; M3 holds MAWS's function to it)

The digest of a question is the lowercase hex SHA-256 of the UTF-8 bytes of the canonical form of this value, built from the question as the record holds it, after each lone UTF-16 surrogate in any of its strings is written as U+FFFD:

    { "id", "revision",
      "asker":      "main"  |  { "agentId", "name" },
      "question",
      "header":     <the string, or null where the question has none>,
      "options":    [ { "label", "description": <string or null>, "preview": <string or null>, "recommended": <true only where the option says true> } … ],
      "multiSelect",
      "context":    <string or null>,
      "askedAt", "callId",
      "references": [ { "sha256", "path", "kind", "lines": <the pair or null>, "startLine": <or null>, "numLines": <or null>, "mediaType": <or null> } … ] }

Nothing else of a question enters it: not a reference's `abs`, `bytes`, `size`, `mtimeMs` or `totalLines`, not `importedFrom`, not a member the list does not name.

The canonical form is RFC 8785's, which for this value is: no whitespace; an object's members in the order of their names, which are ASCII; a number, which is an integer from 0 to 9007199254740991 (2^53 − 1), in decimal digits, one written with a fraction of zero (`1.0`) as that integer; `true`, `false`, `null`; a string between quotes with `"` and `\` escaped by a backslash, U+0008, U+0009, U+000A, U+000C and U+000D as `\b`, `\t`, `\n`, `\f` and `\r`, every other character below U+0020 as `\u00xx` in lowercase hex, and every other character as itself.

A question the value cannot be built from has no digest, and no bound meets it: a number that is not integral or lies outside that range, or an agent asker with no name. In `sminos_sheet.py`:

    question_digest(question) -> str | None

`sminos/types/sheet/digest/vectors.json` is a list of `{name, question, canonical, digest}`: `question` as `state.json` stores it, `canonical` the exact text hashed, both null where the question has no digest. Its cases: a main asker and an agent's; a header absent and a header empty, which differ; an option's `description`, `preview` and `recommended` each absent and present, `recommended` false and absent, which are equal; a reference of each kind, with and without `lines`; strings holding a quote, a backslash, each short escape, U+0001, U+001F, U+007F, U+2028, U+2029, a character outside the basic plane and a combining sequence; a lone surrogate, equal to the same question with U+FFFD; a change to each member the value leaves out, which changes nothing; a revision that differs, which changes the digest; a revision of 9007199254740991, and one written `1.0`, equal to `1`; and, with no digest, a revision of 9007199254740992, of `1e21`, of 1.5 and of −1, and an agent asker with no name. The generator computes each digest with a canonical writer of its own, never with `question_digest`.

### §W4 · The step (M1)

`apply` is given the press file's bytes from its cursor beside the inbox's. A drain, in this order:

1. Each file is read to its last newline and its cursor moves there.
2. A line of the inbox is valid as today (a line that carries `press` or `bound` is not). A line of the press file is valid by §W2; its picks are judged at 5c. A line not valid is skipped with no verdict and counted in its file's `skipped`.
3. The unread lines are one sequence: the inbox's, then the press file's. A key that has a verdict, or that occurred earlier in the sequence, is set aside.
4. Retracts first, over the whole sequence and both maps, by §4.2's rows: a press's retract is a retract.
5. What remains, in the sequence's order. A line of today's by today's rows. A press's answer or dismissal:
   - a. its question is not open: `closed`, with how it closed;
   - b. its question is open and `bound.revision` is not the question's revision, or `bound.digest` is not `question_digest` of it: `stale`, `current` the question's revision, nothing applied (kept by §W1);
   - c. the bound holds and it is an answer whose picks are not labels of the question, or two on a single-select question: not valid, skipped (the door refuses such a line against the same question, so it did not come through the door);
   - d. otherwise applied, as today's answer or dismissal is, its outcome carrying the line's `press`.

The linearization point of every verdict is the replace of `state.json` under the record's lock, as today. A start, an adopting start and the fallback (C8) drain through the same function, so each reads both files of the record it steps. A successor's own record holds no press's line (J14), so `_adopting` drains it as today; where it finds there a press file with a byte in it, `press` or `laterVerdicts`, it adopts nothing and detaches nothing, and the start goes on as any other with that reason.

The view the step answers gains `pressOffset`, the press file's cursor, where the record's state holds `press`; absent reads 0.

### §W5 · The door and the command (M1)

`sminos sheet put` as today, with these additions. A call whose lines all carry `press` is a press's. A call none of whose lines carries it is today's, appended to `inbox.jsonl` as today. A call that holds both is refused (exit 2).

A press's call. Each line is judged by §W2 before the lock, as a line's schema is today. Under the record's lock, after the checks every call passes today in their order (the record's soundness, exit 3, exit 6, exit 5):

1. the record holds a question, a pending outcome or a closed entry; one that holds none takes no press (exit 2, nothing appended; J14), by the predicate `_due_of` reads;
2. an answer whose question is open and whose bound meets it, revision and digest, passes today's check of its picks or the call is refused (exit 2); an answer whose question is not open, or whose bound does not meet it, is admitted with no such check (J9);
3. the uploads' checks, as today;
4. the lines are appended to `press.jsonl` as one batch, each stamped with the door's `at`.

Under that same lock, before it is let go, the door takes two things for the result (J15): the record's identity (`record_identity`, the nonce minted if none is) and, for each key of the call, the verdict the record already holds, in §W1's order. Then the nudge, as today, and the result: the door reads `state.json` of that same directory again, taking it only where `same_record` answers True against the identity it took, both before and after the read, and prints for each line the verdict it now finds, else the one it took under the lock, else `queued`. Where the record is gone, replaced or not provably the same, it prints from what it took under the lock alone, and exits 0: the lines were appended. The exits, the result's shape, `--keeper` and `--keeper-gen` and the lock are unchanged.

    sminos sheet version                     prints {"set": 4} and exits 0
    sminos sheet version --session <id>      prints {"set": 4, "session": "<asked>", "keeper": "<session>", "running": <bool>, "startSet": <int or null>}

`--session` takes any address of a record, as `put` does; a session with no sheet is exit 3, `no sheet`. `running` is whether the keeper's process is on the engine's record (`running_now`). `startSet` is the `set` the keeper's last start receipt names, null where the receipt names none or there is none. `set` is a constant of the code, `SET` in `sminos_sheet.py`, held equal to the manifest's `version` by a test. Both forms are dispatched ahead of the migration (`main` in `sminos.py`): neither reads the registry or waits on its lock.

How a caller reads it, published with the set:

- The form with no session is asked first, and has three readings. *This version or later:* exit 0 and one JSON object on standard output whose `set` is an integer of 4 or more. *An earlier door:* exit 2 with no JSON object on standard output, the parser's answer to a verb it does not know; such a door also refuses a press's line (exit 2, nothing appended). *Unknown:* anything else, a command that could not be started, one that did not answer in time, another exit, or exit 0 without the object. A caller that reads unknown asks again and says nothing of an update.
- The form with a session is asked only of a door that passed the first. Its exit 3 is a session with no sheet, and its exit 2 an address that names no session; neither is an earlier door. Any other failure is unknown, as above.
- `startSet` says which set the step that last started the session knew. It is not what the session's process runs now: a reload of the plugin changes the step and leaves the receipt (J7). It is for what the machine tells the person about a line that waits, and nothing may rest on it for safety. A press's line is safe whatever it says: it waits in the press file for a step of this version.

`sminos sheet show` reads both files (§W6). `sminos sheet answer`, `dismiss` and `retract` write lines of today's.

### §W6 · The reader (M1)

`snapshot`, `queued_lines`, `model` and `probe` read the press file from its cursor beside the inbox, in §W4's sequence. The read is one snapshot (J16): `state.json`, the inbox's tail and its size, the press file's tail, the inbox's size again, `state.json` again; it starts over while `seq` or the inbox's size moved, at most four times, and then answers as a reader that cannot pair does today (`show` exits 75). A record with no press file is read as today, with no second look at the inbox.

In `show --json`: `sent` lists the keys of both maps sorted by key, a key that both hold once, with `laterVerdicts`' verdict; then the queued lines in the sequence's order, each queued entry as today. A question hidden by a queued dismissal or carrying a queued answer is so whichever file the line is in. `open[n].queued` and `pending[n]` carry `press` where the line was a press's. `show --json --keys` answers a press's keys like any other: it is how a caller that does not read the press file itself learns what became of one.

`earlier.<side>.json` (J10) is what a reader of version 3 computes from that side: the model from `state.json` and `inbox.jsonl` alone, `sent` from `verdicts` alone, each pending outcome whole with its `press`, since such a reader copies an outcome as it is.

### §W7 · The envelope (M1)

The block and `delivery.schema.json` do not change, and no sentence of the envelope's text is new. In an answer's line:

- across a stop the parenthesis is today's, `(asked …, answered …, while this session was stopped)`, and *answered* in it is `press.at` where the outcome carries `press`, except where `press.at` is after the outcome's own `at`: then it is `at`. A hub's clock that runs ahead of the Mac's must not make an envelope say an answer was given after it was applied. The two are compared as the strings they are, which in the line's form is the order of the instants;
- not across a stop the line gives no time, as today, for a press's answer as for any.

Times are written as today's are, and a stored time that is no calendar time is written as stored. A dismissal's line gives no time, as today. The rule holds for every recipient and in both runners.

### §W8 · The module (M2)

`View` (`sminos/hooks/mods/sheet-model.tsx`) gains `pressOffset`. `check` and `runDrain` (`sheet.tsx`) treat the press file as they treat the inbox: a drain is owed where `press.jsonl` is longer than `view.pressOffset` and its size is not the one the last answered drain saw. Nothing else of the module changes: a nudge, the fence, a spare's held start and the routes are as they are.

### §W9 · The set at version 4 (M1)

`MANIFEST.json`'s `version` is 4. Against version 3:

- **`schema/state.schema.json`, `schema/show.schema.json`:** §W1's and §W6's members, each optional; `show`'s `sent` gains the stale dismissal's variant. `required` does not move.
- **`schema/press-line.schema.json`** (new): one line of `press.jsonl`.
- **`digest/vectors.json`** (new): §W3.
- **`README.md`:** the table of files gains the rows for the new files, `earlier.<side>.json` and the record's `press.jsonl`. "Readings fixed with the set" gains: *a press's line* (§W2, J1, J2); *the press file* (§W1; a drain's sequence, J8); *a bound* (§W4's order, the key first; `laterVerdicts` and why); *the digest* (§W3; that a later definition is a new member); *the pressed time in an envelope* (§W7); *what the door admits of a press and what it prints* (§W5: the record that holds nothing, the picks, the verdict read from the record); *`sminos sheet version`* (§W5, with how a caller reads it); *a reader's snapshot* (§W6); *what an earlier reader computes* (§W6; such a model carries `press` on an outcome, which version 3's closed show schema does not state and both earlier readers copy all the same); and *what a mix does* (§W10).
- **`fixtures/`:** ten new cases, each with `before/`, `after/`, `show.*.json`, `earlier.*.json` and `case.json`:
  - `press-answer-applied`: a start on a stopped sheet where a press's answer waits; after: applied, its outcome pending with `press`, across a stop.
  - `press-dismiss-applied`: the same for a dismissal.
  - `press-stale`: four lines against one question at revision 2: an answer and a dismissal bound to revision 1 with the digest of the question as it now stands, and an answer and a dismissal bound to revision 2 with another digest; after: four `stale`, two in each map, the question open, nothing pending.
  - `press-closed`: an answer bound to a question already answered and a dismissal bound to an id never asked; after: `closed`, how `answered` and `unknown`.
  - `press-resent`: a press's answer under a key already `applied`, its question closed by that very line, and a dismissal under a key already in `laterVerdicts`; after: nothing but the cursor moved.
  - `press-retract-queued`: a press's answer and, after it, a press's retract naming its key; after: both `retracted`.
  - `press-retract-too-late`: a press's retract of a key already applied; after: `too-late`.
  - `press-skipped`: in the press file, an answer with no bound, a dismissal whose bound lacks its digest, an answer whose bound names another id, an answer whose bound names another revision, a `delivered` line with `press` and a line of today's; in the inbox, a line that carries `press`; after: both `skipped` counts, no verdict.
  - `today-beside-press`: four lines of today's, one of each `by`, in the inbox, and a press's answer to the question one of them answers; after: the four judged as today, the press's `closed`.
  - `press-after-earlier-step`: a record as an earlier step left it (no `press` member, the inbox read to its end) with a press's answer waiting; after: applied.
- **`examples/pressed/`, `examples/pressed-maws/`** (new): an envelope for the main conversation in each runner, composed from a record that holds a press's answer across a stop, pressed hours before the door appended it; an answer of today's across the same stop; and a press's answer a drain accepted, whose line gives no time.
- **`examples/door/`** (new files): `version.json` and `version-session.json`, what the verb's two forms print; `press-results.json`, an object `put` prints for a press where the session's bridge answered every key, one of each verdict a press's line can have among them (`applied`, an answer's `stale`, a dismissal's `stale`, `closed`, `retracted`, `too-late`); and a `case.json` with `exit` 2 and no output for each refusal of §W2, for a mixed call, for a press's call on a record that holds nothing, and for a press's answer whose bound meets its question and whose pick is no label of it; beside the last, one with `exit` 0 for the same pick under a bound that does not meet the question.
- **Unchanged, byte for byte:** every other file: the inbox line's, the delivery's, the tool input's and both surfaces' schemas, the grammar, every existing example and every existing fixture. M1's test holds this as C8's does for version 3: the paths whose hash differs from version 3's manifest are exactly `README.md`, `schema/state.schema.json` and `schema/show.schema.json`, and every other difference is a new path (the version-3 manifest is kept beside the test as `sminos/tests/sheet-set-v3.MANIFEST.json`). No published fixture holds a start receipt, so none moves.
- **Not the set: the internal vectors** (`sminos/tests/sheet-vectors/`). Fourteen of them hold a start receipt in their `after`, which gains `"set": 4`; nothing else of any existing vector moves. M1's test holds that with a manifest of the vectors as committed at the pin, `sminos/tests/sheet-vectors-v3.MANIFEST.json` (each file's SHA-256, written once from `821f522b2` before any edit): every existing vector, with `"set": 4` taken out of its receipt, has its pinned hash.

### §W10 · What each mix does (M1 publishes it; M2 and M3 observe it)

| | the door a caller runs | the step of the session's plugin | MAWS on the machine | what happens | observed |
|---|---|---|---|---|---|
| 1 | earlier | any | any | No press's line can be appended: the door refuses one (exit 2, nothing appended), and answers `version` with its parser's usage error (exit 2, no JSON), on which the machine refuses the press before the door. A probe that fails any other way is unknown, and the machine asks again. Every surface of today as before. | M2, the earlier copy's door. The machine's refusal: not verified, it is H4's. |
| 2 | this version | this version | any | The acceptance. | M1, M2. |
| 3 | this version | earlier, its process running | any | The line is appended to the press file and `put` answers `queued`. The earlier step reads no press file: nothing is skipped, nothing applied, and inbox lines are applied as before. The line waits for a step of this version. `version --session` says `running` true and, where the session started under the earlier plugin, `startSet` null: evidence for what the machine tells the person, never a ground to call the line unsafe. | M2, the earlier copy's step beside this door. What the machine says: not verified, H4's. |
| 4 | this version | earlier, resuming a stopped sheet on which a press's line waits | any | As row 3: the earlier start and its drains leave the press file, `press` and `laterVerdicts` as they were. | M2. |
| 5 | this version | this version, then earlier, then this version | any | The line is applied once, by the later step of this version. Where the earlier step closed its question meanwhile with a line of today's, it reads `closed`. Where the earlier step met a retract of today's naming its key, the key is `retracted` in advance and the line answers that. Where the key was already `stale` in `laterVerdicts`, the earlier step answers such a retract `retracted` and writes the key into `verdicts`; the key stays `stale` to every reader and door of this version, a resend through this door among them (§W1, J15). | M2, four cases. |
| 6 | this version | this version, then earlier | any | A press's outcome this version accepted and the earlier step delivers has its age counted from the door's `at`. A limit the composite's writer accepted, logged. | Not verified: read from `answer_line` at the pin, which reads `at`. |
| 7 | this version | this version | before this child, or put back to it over the record: its local reader | The record is read. A queued press's line is not listed: its question reads open and can be answered there, and the first line applied wins. A press's pending outcome reads accepted, by `desk` or `maws`. A dismissal's `stale` is not seen. | M3 (the reader as it stands equals `earlier.*.json`); M2 (the earlier copy's `show` equals the same). |
| 8 | this version | this version | before this child: its remote client, served by a MAWS before this child | As row 7, through the view. | M3: the view and the cards of each earlier model parse under the wire's schemas. No phone at an earlier build is run: no gated group runs a second build of the page, and those schemas are what such a page parses with. |
| 9 | this version | this version | a remote client before this child, served by a MAWS at H4 or later | H4's: it hands such a client no `sent` entry of the stale dismissal's shape, which that client's schema refuses. | Not verified: H4's. |
| 10 | this version | this version | any, through a surface of today | As before this child. | Every existing suite, unchanged; M2's put in the exact shape MAWS writes today. |
| 11 | this version | this version, on a record a move touched (C8) | any | An adopting start drains a press's line that waits in the adopted record after the keeper change, so its outcome is not held; a death at any point of the adoption leaves the line in that record's press file, and the start that completes it applies it once. The fallback's drain applies it and marks it not delivered. Exits 5 and 6 answer a press's call as any. The successor's own record never holds a press's line: the door takes none on a record that holds nothing (J14). | M1, vectors and the deaths. |
| 12 | this version | earlier, falling back over a waiting press's line | any | The line stays unread, with no verdict; its put sent again is answered exit 5. A limit the composite's writer accepted, logged. | Not verified: the earlier fallback needs a staged move, and the outcome follows from row 3. |
| 13 | this version | earlier, adopting: a successor that runs the earlier plugin | any | The earlier adopter deletes its own record without reading a press file; none is there (J14). A press's line that waits in the adopted record stays in its press file through that adoption and is applied by the next step of this version. | M2, a staged move with the earlier copy as the adopter. |
| 14 | this version | any, at a `/clear` | any | The record goes with its press file, as it goes with a queued line of today's: the conversation the answer was for is gone. Nothing of it reaches the session the `/clear` begins, whose record is new; a press sent again is answered exit 3. | M2. |

A line of today's does in every row what it does today.

### §W11 · MAWS (M3)

Nothing under `src/` changes but tests and their support, and no schema or reader is relaxed to make one pass. `test/fixtures/sheet/set/` is the set at version 4 and `PROVENANCE.md`'s row names the doperpowers merge commit, the sminos version, 4 and the digest. For a case that holds `earlier.<side>.json`, that file is the model of the reader of today, in two places:

- the suites that walk every case of the set (`src/shared/sheet/read.test.ts`, `src/services/sheet/reader.test.ts`, and any other a search for `fixtures/sheet/set` finds walking all of them) take it as the expected model;
- the components' loader (`src/renderer/src/sheet/test-support/pin.ts`, which the sheet's suites, the harness's page and desk-web's suite share) globs `earlier.*.json` beside `show.*.json` and, for such a case, parses the earlier file and never the `show` one. `press-stale`'s `show.after.json` holds the stale dismissal's entry, which `SheetSentSchema` refuses, so a loader that parsed it would fail every suite at import.

## The acceptance, by clause

The child's acceptance in the composite and Acceptance 22, cut into the clauses a milestone proves.

| clause | what it says | proven in |
|---|---|---|
| L1 | the set is at version 4 with §W9's changes and no other | M1 |
| L2 | with the session stopped, a press's answer and a press's dismissal that each name the question as shown are taken by `put`, read queued, and are applied at the start | M1 (fixtures); M2 (a real record) |
| L3 | after the agent rewrote a question, a dismissal bound to what was shown before is taken by `put` and reads queued; after the step its stored verdict is `stale`, the question is open at its new wording and no outcome is recorded; put again, it answers that verdict and records nothing else | M2 (a real record); M1 (`press-stale`, `press-resent`) |
| L4 | the same for an answer; and for a bound wrong in one part alone, the right digest with another revision and the right revision with another digest | M1; M2 |
| L5 | a line whose key was already applied, put again after its question changed, answers its first verdict and is not judged again; a retract of it reads `too-late` | M1; M2 |
| L6 | a press's line bound to a question that is not open reads `closed` | M1 |
| L7 | a press's answer or dismissal with no bound, with part of one, with a bound naming another id or, for an answer, another revision; a bound without `press`; a call that mixes the two kinds: each refused by the door, exit 2, nothing appended in either file | M1 |
| L8 | a press's retract names its target's key and no bound, and reads `retracted` where its target is not yet applied and `too-late` where it is | M1 |
| L9 | a line of each of today's four `by` values names no bound and is judged as before | M1 (`today-beside-press`; every version-3 fixture replays byte for byte, and every existing vector but for its receipt's `set`) |
| L10 | a line that carries a pressed time keeps it beside the door's `at`, and the envelope counts that answer's age from it, in a terminal session and in a MAWS-run one; a line that carries none reads as before | M1 (the two examples; the version-3 examples byte for byte) |
| L11 | a record that holds a press's line queued, and one that holds a press's outcome pending, are read, drawn and answered by MAWS's local reader and its remote client at the version before, also after a rollback to it | M3; M2 (the earlier copy's reader, and a put in MAWS's shape on such a record) |
| L12 | a new door beside a session that runs an earlier plugin; an earlier plugin resuming a stopped sheet on which a press's line waits; a rollback between two starts: in none is the line skipped, and in the third it is applied once, by the step of this version | M2, with the earlier copy |
| L13 | an earlier door handed a press's line refuses it, and is told apart from a door of this version without appending; a session with no sheet, and a probe that failed or did not answer, are each told apart from an earlier door | M1; M2 |
| L14 | nothing in use changes | every existing suite of both repositories, unchanged |
| L15 | the digest's definition is published, the step computes it, and MAWS's function gives the same value | M1 (the vectors); M3 |
| L16 | each row of §W10 is observed, or marked not verified with its reason | M2; M3 |
| L17 | a press's line whose nudge was lost is drained at the module's next check | M2 |
| L18 | no press's line the door took is lost to a move: an adoption by this version, at each point of a death; an adoption by the earlier copy; and a `/clear` removes the record and carries nothing into the next conversation | M1; M2 |
| L19 | a press whose question changed under the same id and revision is queued and read `stale`, in a Send of several lines too; a pick that is no label of the question its bound meets is refused at the door | M1 |
| L20 | what `put` prints for a press's line is the first verdict of the record the lines were appended to, also beside an earlier bridge, after a rollback, and where that record is removed or replaced before the door reads it again | M1; M2 |
| L21 | a reader shows no queue that did not exist | M1 |

## Plan of Work

M1 and M2 are in doperpowers, one pull request. M3 is in MAWS; its rehearsal runs before the doperpowers merge and its landing after.

### M1 — sminos: the press's line, its file, the bound judged by the step, the pressed time in the envelope, the set at version 4

**At its end.** The command holds a press's line with no module's help. `put` takes a press's lines into the press file, refuses each line §W2 names, takes none on a record that holds nothing, and prints what the record holds; a step judges a press's line key first and then by its bound, and stores what it found; `show` and `probe` read both files as one snapshot; an envelope tells a pressed answer's age; `sminos sheet version` answers; and the set is at version 4. No module orders a drain for the press file alone yet: a press's line is applied at the next step anything orders.

**Touches.** `sminos/tests/sheet-contract.gen.py` and what it writes under `sminos/types/sheet/`; `sminos/tests/test_sheet_contract.py` and `sminos/tests/sheet-set-v3.MANIFEST.json` (new); `sminos/tests/sheet-vectors.gen.py`, its vectors and `sminos/tests/sheet-vectors-v3.MANIFEST.json` (new); `sminos/skills/sminos/scripts/sminos_sheet.py` (the line's check, `question_digest`, `snapshot`, `queued_lines`, `model`, `probe`, `append`, `told`, `RECORD_KINDS`, `_inbox_tail`, `_step_locked` and its receipt, `_due_of`'s predicate, `_adopting`, `_fallback`, `cmd_sheet`) and `sminos_sheet_step.py` (`drain`, `accept`, `apply`, `fall_back`, `answer_line`, `view`, the docstring's table); `sminos.py` for the parser's new verb and, in `main`, its dispatch ahead of the migration in both forms, and nothing else; the suites beside them (`test_sheet_step.py`, `test_sheet_moved.py`, and a new `sminos/tests/test_sheet_press.py` in the suite part `test_sheet_moved.py` runs in). The plugin's version, raised once, here: M1 changes shipped files, and the `version-bump` gate compares the head with its base.

**Interfaces.** Exposes §W1 to §W7, §W9 and §W10. Consumes nothing.

**Decisions.**

- J1 to J10, J14 to J16.
- The generator and the vectors' generator are edited first and their files regenerated; no file of the set is edited by hand. Every `after/`, `show.*.json`, `earlier.*.json` and envelope is written by hand from §W1 to §W7, never computed by the step or a composer. The digests in the fixtures' bounds come from the generator's own canonical writer (§W3). The vectors' manifest is written from the pin before the vectors' generator is touched.
- §W4's order is fixed before any code: it goes into `sminos_sheet_step.py`'s docstring as the rows a press's line adds to §4.2's table, and the vectors hold each row.
- Every place that reads `inbox.jsonl` or `verdicts` is found by search, not from the list under Touches, and reads the press file and `laterVerdicts` too or is shown not to need them.
- A record no press touched must leave a step of this version byte for byte as version 3 leaves it: `press` and `laterVerdicts` are never written empty, and a view names `pressOffset` only for a record that holds `press`.
- The door and `_due_of` call one predicate for "holds nothing", so the rule that keeps a press out and the rule that lets an adoption delete cannot drift apart.
- `sminos help` gains the verb and one sentence on a press's line; nothing of `laterVerdicts`.

**Does not touch.** Any module; the inbox line's schema, the delivery's block, the tool's input, the registrations; a line of today's on any path, what `put` prints for one among it; the daemon; the start choice; C8's fence and transitions, the adopter's guard of J14 apart.

**Proves.** L1, L2 (fixtures), L4 to L10, L13 (its half), L15 (the vectors), L18 (this version's half), L19, L20 (its half), L21, L14 (its half). Behaviours its tests pin, beyond those:

- every version-3 fixture replays byte for byte; every existing vector does with `"set": 4` taken out of its receipt (§W9); each new fixture's state, with `press`, `laterVerdicts` and each outcome's `press` taken out, validates against version 3's state schema: version 4 only adds;
- the sequence: an answer of today's and a press's answer to one question, unread together, end `applied` and `closed`; a retract in either file cancels its target in the other; a retract of today's naming a key in `laterVerdicts` reads `too-late`; a key in both maps answers `laterVerdicts`', in a step, in `show` and in what `put` prints;
- 5c: a press's answer whose bound holds and whose pick is no label is skipped, counted, and given no verdict;
- a press's Send of three lines is one batch: applied whole and delivered together;
- the press file's cursor: shorter than its offset, an unfinished write at its end, a state made beside one that holds bytes;
- `question_digest` equals every vector's digest and answers none for each vector that has none; a bound against such a question reads `stale`;
- the envelope: the pressed time across a stop; a pressed time after the door's `at` reads the door's; a press's answer a drain accepted gives no time, however long it waited; an outcome with no `press` composes today's text byte for byte; the same for a subagent's envelope;
- the door's admission (L19), with real picks: a record whose q1, under its id and revision, offers B where the press was shown A takes the press's answer picking A, which reads `queued` and then `stale`; the same line inside a Send of three, whose other two are applied; a pick that is no label, under a bound that meets the question, is exit 2 with nothing of the Send appended; a press's line that names `at` is exit 2;
- J14: a press's call on a record that holds no question, no pending outcome and no closed entry is exit 2 with no press file made, a retract among them, and a call of today's there is appended as today; over every vector and fixture, a record that held one of the three before a step holds one after it;
- J15: with a stand-in bridge that answers another verdict for a key, or none, a press's `put` prints the record's; a key already in `laterVerdicts` sent again prints its `stale` before any step has read the new line; with the record removed while the bridge is asked, `put` exits 0 and prints `queued` for a new key and, for a key that had a verdict at the append, that verdict; with the record removed and another made at its path that holds another verdict for the key, it prints the same and nothing of the new record; with `.incarnation` unreadable, the same; a call of today's prints the bridge's, as today;
- J16: with an append to the inbox and then to the press file forced between the reader's two tail reads, `show --json --keys` starts over and answers a record that existed; four such rounds end in exit 75; a record with no press file is read with no second look;
- the door otherwise: a press's call writes `press.jsonl` alone and a call of today's `inbox.jsonl` alone; exits 3, 5, 6 and 75 answer a press's call as any, 6 and 5 before the rule of J14; a press's answer naming an upload is held to the uploads' checks;
- the reader: `probe`'s `queued` counts a press's line; `show --json --keys` answers a press's key queued, in `verdicts` and in `laterVerdicts`;
- `version`: the form with no session; with one, `startSet` null with no receipt, null with a receipt that names no `set`, and 4 after a start of this version; exit 3 for a session with no sheet; `SET` equals the manifest's `version`; both forms answer while another process holds the migration's lock, and a home that needs a migration is left as it was by either;
- a move (L18, row 11): with a press's line waiting in the record to be adopted, the adopting start killed after the successor's record is detached, after the pointer and after the replace, each leaves a state the next start completes, and the line is applied once; an adopter whose own record holds a planted press file adopts nothing and its directory stays; the fallback's drain.

**Gate.** doperpowers' gates on the pushed head: `shell-lint`, `version-bump`, `sminos`, `sminos-suites-a`, `sminos-suites-b`, `sminos-suites-c`, `sminos-channels`, `sminos-mods`, `mods`, `mods-types`, and whichever others its paths select. Then the task review.

### M2 — sminos: the module, the earlier copy beside this version, the acceptance on a real record

**At its end.** A press's line whose nudge was lost is applied within the module's next check. Each row of §W10 that names the earlier copy has been run with it. Acceptance 22 has been run as written, through the command alone. What the plugin says of itself is true again, and the pull request is open.

**Touches.** `sminos/hooks/mods/sheet.tsx` (`check`, `runDrain`, the file's path) and `sheet-model.tsx` (`View`); `sminos/tests/mods/sheet.test.ts` and `sheet-harness.ts`; `sminos/tests/test_sheet_press.py` and `test_sheet_moved.py`; every statement this child makes false in `sminos/CLAUDE.md`, the scripts' `CLAUDE.md`, the module docstrings (which are `sminos help`) and the skill's references, found by search; `docs/doperpowers/TECH-DEBT.md`, this repository's tracker (three rows at the landing: §W10's rows 6 and 12, and row 5's retract, which an earlier step answers `retracted` where this version answers `too-late`). The plugin's version is M1's: it is not raised again.

**Interfaces.** Consumes §W1, §W4 and §W5. Exposes §W8.

**Decisions.**

- J11, J13.
- The earlier copy is run as a process, through its own launcher, on a scratch home the test made with this version; no function of it is imported.
- The rollback cases seed a stale dismissal before the earlier step runs, so that `press`, `laterVerdicts` and a pending outcome's `press` are all on the record when it does, and hold them byte for byte across the earlier step's replace.
- A move is staged as `test_sheet_moved.py` stages one, on transcripts the test writes; the earlier copy is the adopter where a row says so.

**Does not touch.** The step's rules and the door's (M1's); `live-sheet-check.py`; the bridge; the start choice; the delivery routes.

**Proves.** L2 and L3 (a real record), L11 (its half), L12, L13, L16 (its rows), L17, L18 (its half), L20 (its half), L14 (its half). Behaviours its tests pin, beyond those:

- row 1: the earlier copy's `sheet version`, in both forms, exits 2 with nothing on standard output, also on a home whose migration's lock another process holds; a press's line on its standard input is exit 2 with neither file changed;
- row 3: after the earlier copy's start and call, this door's put of a press's answer reads `queued`; the earlier copy's drain leaves `verdicts` without the key, `press.jsonl` byte for byte, no `press` member and `inbox.skipped` as it was; with the session on the engine's record as running, `version --session` says `running` true and `startSet` null;
- `startSet` is history, both ways: a start of this version and then the earlier copy's drains leave it 4; the earlier copy's start and then this version's drains leave it null; and in the module's suite, a reloaded module that had started orders no start;
- row 4: the earlier copy's start on a stopped sheet where the line waits leaves the same; a start of this version then applies it, once;
- row 5: its four cases, each ending with one verdict for the press's key and at most one outcome. The fourth is the sequence in full: this version reads K `stale` into `laterVerdicts`; the earlier copy starts; a retract of today's naming K is put and the earlier copy's drain answers it `retracted`; K is sent again through this door beside a stand-in bridge that answers `retracted` for it, and `put` prints `stale`, as `show --json --keys` does, before and after a step of this version;
- row 7: for every new fixture and both sides, the earlier copy's `sminos sheet show --json` equals `earlier.<side>.json`;
- row 10: on a record that holds a queued press's line and a pending press's outcome, a put in the shape MAWS writes today (its line's members, `--keeper`, `--keeper-gen`) is appended to the inbox and applied as before;
- row 13: a staged move whose successor's start is the earlier copy's: before it, this door refuses a press's call addressed to the successor's own record, which holds nothing; the earlier copy adopts; the press's line that waited in the adopted record's press file is there byte for byte after it, and a step of this version applies it once;
- row 14: a `/clear`'s removal takes the record with its press file; the session that follows has a record with no press file, `press` or `laterVerdicts`; the press's line sent again is exit 3;
- the module: with the nudge dropped, a press's line appended to a running session's record is drained at the next check; an unfinished write at the press file's end orders one drain and not one a tick; a record with no press file orders none.

**Gate.** As M1's. Then the pull request, and M3's rehearsal before the branch review.

### M3 — MAWS: the pin at version 4, read by the reader as it stands

**At its end.** MAWS's pin is the set at version 4 from the doperpowers merge commit, and its gate shows that the reader, the remote view, the cards, the components and the door's client of the version before this child read, draw and answer every record of it. No reader, schema or component has changed.

**Touches.** `test/fixtures/sheet/set/` (copied again whole) and `PROVENANCE.md`; the suites that walk the set and the components' loader, `src/renderer/src/sheet/test-support/pin.ts` (§W11); new tests beside `src/shared/sheet/` and `src/renderer/src/sheet/`.

**Interfaces.** Consumes §W1, §W3, §W6, §W9 and §W10 as published.

**Decisions.**

- J12.
- The rehearsal: before the doperpowers branch review, the set is copied from the pull request's head commit onto a throwaway commit of the MAWS branch and class 1a is run. A red there is a finding against M1 or this document, taken back to the doperpowers branch; it is never a test to adjust, and no production schema is relaxed for it. The rehearsal is tied to the set that merges (Concrete Steps): what it read is named by the set's digest, and a set that moved after it is rehearsed again before the merge.
- After the merge the set is copied again from the merge commit itself (`git archive`, never a checkout's files) and the gate is run on that.
- These tests observe code that does not change, so none has a red of its own. The walkers' and the loader's one change is which file a case that holds `earlier.*` is read from.

**Does not touch.** `src/shared/sheet/model.ts`, `read.ts`, `view.ts`, `cards.ts`, `bind.ts`, the service, the door's client, the wire, the endpoint, any component. Reading the press file, listing a waiting press's line, sending a press and judging a machine's admission are H4's.

**Proves.** L11, L15 (MAWS's half), L16 (rows 7 and 8), L14 (its half). Behaviours its tests pin:

- for every case that holds `earlier.<side>.json`: `SheetStateSchema` parses the side's `state.json`; `modelOf` and `readRecord` in place answer that file exactly; it parses under `SheetModelSchema`;
- the loader: `PIN_CASES` loads with every case of version 4 in it, and its model of a case that holds `earlier.*` is that file's;
- for each such model: every item of `viewItems`, and every page cut from them, parses under the wire's schemas; and the cards' body built from it by `src/shared/sheet/cards.ts`, serialized and read back, parses under `SheetCardsBodySchema`, which is the parse desk-web makes of it;
- drawn and answered: the session's sheet rendered from `press-answer-applied`'s earlier models shows, before, the question open and answerable, its Send making a line `lineError` passes; and after, the outcome as accepted and not yet delivered;
- `canonicalize(boundQuestion(q))` and `questionDigest(q)` equal each vector's `canonical` and `digest`, with `q` the model's question of a state that holds the vector's; a vector that has no digest is one `SheetStateSchema` refuses in a state, so MAWS never takes a digest of it, and one it does not refuse is a finding against §W3;
- the door's client, given `examples/door/press-results.json` as the command's output, answers every result of it, the dismissal's `stale` among them.

**Gate.** `scripts/ci-gate.sh <worktree> --gates static,unit,probes --class1a pool` on the head. Then the branch review and the pull request.

## Concrete Steps

**Before any command:** the first two paragraphs of "Constraints on every milestone".

**M1 and M2.** In doperpowers, in the worktree `.claude/worktrees/question-sheet-c10`:

    git fetch origin && git merge origin/main
    python3 -I -B sminos/tests/sheet-contract.gen.py            # after editing it: writes the set
    python3 -I -B sminos/tests/sheet-contract.gen.py --check    # prints one line and exits 0
    python3 -I -B sminos/tests/sheet-vectors.gen.py             # after editing it: writes the step's vectors
    python3 -I -B sminos/tests/sheet-vectors.gen.py --check     # exits 0
    ci-gate --gates sminos,sminos-suites-a,sminos-suites-b,sminos-suites-c,sminos-channels,sminos-mods,mods,mods-types,version-bump,shell-lint

Expect the generator's one line with `39 cases` and `8 examples` (29 and 6 today: `sheet-contract: 29 cases, 6 examples, digest 4810abe1…6318` at the pin, under `-I`) and `GREEN <run-url>` from the gate; a `FAIL` names the gate and its log. RED first, on a throwaway commit holding only the tests: for M1 the replay of `press-stale` fails with nothing read from the press file where four `stale` verdicts are expected; for M2 the module's case fails with no drain ordered at the check. The vectors' manifest comes first of all:

    git show 821f522b2:sminos/tests/sheet-vectors/<name>.json | shasum -a 256     # for each vector; written into sheet-vectors-v3.MANIFEST.json

The acceptance as written is one case of `sminos/tests/test_sheet_press.py`, which drives the command alone on a scratch home and prints what it saw. Its steps, each a process of `sminos sheet …` with its input on standard input:

1. A start, then one call that asks five questions, q1 to q5, each with two options. No further step is ordered: the session is stopped.
2. One `put` of a press's Send of two lines, an answer to q1 and a dismissal of q2, each bound to its question as it stands: both print `"state": "queued"`. A start: `show --json --keys` reads both `accepted`, both outcomes are pending with `press`, and the main conversation's envelope in the start's view reads, for q1, `(asked …, answered <the pressed time>, while this session was stopped)`.
3. A call that revises q3 and q4. `put` of a press's dismissal bound to q3 at its first revision: `queued`. A drain: `show --json --keys <key>` reads `stale` with `current` 2; q3 is open at revision 2 with its new wording; `pending` holds the two outcomes of step 2 and no other; what the log is owed did not grow.
4. The same line put again: `put` prints `stale` at once, read from the record. A drain: the key's verdict is the object of step 3, its `at` unchanged; `questions`, `pending`, `closed`, `verdicts`, `laterVerdicts` and `log` are byte for byte as after step 3; the step applied nothing and delivered nothing. Only `press.offset` and `seq` moved: a duplicate that is read moves the cursor, and a moved cursor is a change.
5. Steps 3 and 4 with a press's answer bound to q4 at its first revision. Then one Send of four lines against q5, which stands at revision 1: an answer and a dismissal bound to revision 2 with q5's digest as it stands, and an answer and a dismissal bound to revision 1 with another digest. All four read `stale`; q5 is open; `pending` did not grow.
6. The answer of step 2 put again, its question closed by that very line: `put` prints `applied`, as first judged, and nothing is applied a second time; a press's retract naming its key reads `too-late`.
7. `sminos sheet version` prints `{"set": 4}`; with the session it prints `running` false and `startSet` 4; with a session that has no sheet it exits 3.

Then the pull request. Record in Progress: its number, the sminos version, and `digest` from `sminos/types/sheet/MANIFEST.json` at its head.

**M3's rehearsal, and M3.** In MAWS, in a worktree of `origin/master` on branch `question-sheet-c10`:

    rm -rf test/fixtures/sheet/set && T="$(mktemp -d)"
    git -C <doperpowers> archive <commit> sminos/types/sheet | tar -x -C "$T"
    cp -R "$T/sminos/types/sheet" test/fixtures/sheet/set

`<commit>` is the pull request's head for the rehearsal and the merge commit for the landing. Then the row in `PROVENANCE.md`, the walkers' and the loader's change and the tests, and:

    scripts/ci-gate.sh "$PWD" --gates static,unit,probes --class1a pool

Expect the run's conclusion `success`. The rehearsal is recorded in Progress as three values: the doperpowers commit the set was copied from, `digest` of `MANIFEST.json` at that commit, and the MAWS commit the gate ran on. Its commit is then thrown away.

The merge is tied to it. Before the doperpowers pull request is merged, `digest` at its head is compared with the rehearsed one:

    git -C <doperpowers> show <head>:sminos/types/sheet/MANIFEST.json     # its "digest" is the rehearsed digest, or the rehearsal is run again on <head>

A head whose digest moved (a fix of the branch review that touched the set) is rehearsed again before it merges. Then the doperpowers branch review (high), the merge by the dispatcher (`gh pr merge <n> --auto --merge --match-head-commit <sha>`), the copy again from the merge commit, whose manifest carries that same digest and whose copy `src/shared/sheet/pin.test.ts` recomputes to it, the gate, the MAWS branch review and its pull request. Record in Progress: the merge commit, the pull requests' numbers, the sminos version and the digest.

**The landing's order.** The doperpowers merge changes nothing on any machine until something sends a press's line, which is H4. A machine's plugin is at this version before the MAWS build that sends presses is: §W10's row 1 says what happens otherwise, and it loses nothing.

## Outcomes & Retrospective

Pending: written at the finish, after both branch reviews.

## For the composite's writer

State, like Progress: each sentence of the composite, read at the parent pin, that this child's document finds false or incomplete, with the replacement proposed. Every entry is ruled by the composite's writer, on 2026-12-03, each as its last line says, and the writer is folding them into the composite in MAWS. They stay here as the record of what was proposed until the parent pin moves past that rewrite. Entries 5 and 6 were amended, and 12 to 14 added, after the buildability review and its re-check; each reads as it was ruled last.

1. **§4.2, "the line is refused as `stale` and nothing is applied, for a dismissal as for an answer", with X1, "No record that holds a press's line, queued or applied, or its outcome is unreadable to MAWS of the version before"** (both binding; *before M1*). The two cannot both hold if the verdict is kept where verdicts are kept today. To MAWS of the version before, and in the set at version 3, a `stale` verdict is an answer's: `kind` is the constant `answer` (`SheetVerdictSchema` in `src/shared/sheet/model.ts`; `verdict` in `state.schema.json`). A record whose `verdicts` holds a `stale` of kind `dismiss` reads unreadable, whole, for its life, since a verdict is never dropped. Proposed for X1, after "under three rules": "A verdict of a shape the version before does not state, which at this version is a dismissal's `stale`, is kept in a member of its own (`laterVerdicts`), which earlier readers pass over; a key is looked up in both." Proposed for §3's paragraph on `state.json`: "…and the verdict of every inbox key (§4.3), in `verdicts`, or in `laterVerdicts` where its shape is newer than version 3's." X1's rule should also name the case: "…queued, applied or refused…". (J4.)
   *Ruled 2026-12-03: taken as proposed; a dismissal's `stale` is kept in `laterVerdicts`.*
2. **§4.1, "To that MAWS `by` is an enumeration of four in a queued line and in a pending outcome (`src/shared/sheet/model.ts`), and a record holding a value it does not know is unreadable to it whole"** (the reason given for a binding rule). Half of it is false. A queued line with a `by` that reader does not know is dropped by `lineError` before any schema reads it, and the record is read; it is the pending outcome, which copies the line's `by`, that loses the record. Proposed: "To that MAWS a pending outcome's `by` is an enumeration of four, and a record holding a value it does not know is unreadable to it whole; a queued line it cannot take is only not listed."
   *Ruled 2026-12-03: taken as proposed.*
3. **§4.1 and X1, "by a fifth value of `by` or by one of today's with a new optional member"**, and **the store design's "a fifth value of a line's `by`"** in its section 10, its H6 and its list for this document's writer (advisory; replaced here). The mark is a member, `press`, an object holding the pressed time, on a line whose `by` is one of today's four: `desk` from the hosted page and `maws` from the MAWS app, as the machine side stamps a device's class today. Both surfaces carry the same mark. H4's edge then reads "blocked-by H6's sheet gate for a line's `press` and its bound". (J1, J2.)
   *Ruled 2026-12-03: taken as proposed; the mark is the member `press`, and `by` stays one of four.*
4. **X1, "the line waits for a step that can apply it, or is refused before it is appended, with a reason that says to update"; Acceptance 22's last sentence; C10's acceptance, "a line that cannot be kept so is refused before it is appended, with a reason that says to update"** (binding; *before M1*). Under the file this child chose (J3), every line a door of this version takes is kept, so that door never refuses for the step's sake; and the door that does refuse is an earlier one, whose words cannot be changed. Proposed for X1: "…the line waits, in a file of its own beside the inbox (`press.jsonl`), for a step that can apply it. A door of before the version refuses it with nothing appended. The reason that says to update is the machine's, which reads `sminos sheet version` before the door (H4)." Proposed for Acceptance 22's last sentence: "A line handed to a door of before the version is refused with nothing appended." With it, §3's listing of a record gains `press.jsonl`; "Readers read the file" gains "and the press file's lines past its own offset"; and §4.2's "A drain reads every line not yet applied before it applies any" gains "of the inbox and then of the press file".
   *Ruled 2026-12-03: taken as proposed; the line waits in `press.jsonl`, and the reason to update comes from H4.*
5. **X2, "a caller can tell, without appending, whether a door knows that version"** (to complete). Proposed: "by `sminos sheet version`, asked with no session first. A door that knows the version prints the set's version it knows. An earlier door answers with its parser's usage error, exit 2 and nothing printed, and only that answer means an earlier door: a probe that failed otherwise or did not answer in time leaves the capability unknown, and the caller asks again. Asked with a session, it also says whether that session's process runs and which version the step of its last start knew; a session with no sheet is exit 3, which is never an earlier door. Both forms run ahead of the migration. One call of the door holds a press's lines or lines of today's, never both; its exits are unchanged." (J7, J8.)
   *Ruled 2026-12-03: taken, as amended after the buildability review (the form with no session first; exit 3 apart) and its re-check (the three readings; the dispatch ahead of the migration).*
6. **C10's Edges, "the door's version alone does not meet H4's admission rule"** (to complete, for H4; *before M1*). With the press file the door's version does meet it: a line a door of this version takes is safe whatever step runs. What is left is what the person is told, and for that `version --session` gives `running` and `startSet`. `startSet` is history: the set the step of the session's last start knew. A reload of the plugin changes the step and leaves the receipt, so it can read too low or too high, and H4 uses it for its words alone ("waits until the session starts again", "update"), never to judge a press safe or unsafe. Proposed for the Edges: "…the line is out of reach of a step that cannot apply it (X1), so a door that knows the version may always be handed a press. What `sminos sheet version` says of a session's last start is evidence for the machine's words and for nothing else." Four more things are H4's and are listed so they are not lost: its reader must read the press file and `laterVerdicts`, or ask `sminos sheet show --json --keys`, to find a press's key; it reads the two tails as one snapshot (J16); a record's change stamp must count `press.jsonl`; and a remote client of before H4 must be sent no `sent` entry of the stale dismissal's shape (§W10's row 9).
   *Ruled 2026-12-03: taken as amended. `startSet` is history, used only for H4's words, and H4's reader takes the two tails as one snapshot.*
7. **X1, "The digest a bound names is published with the set (C10's section)"**, and **X1's C9 passage, "the remote projection and the digest stay compatible as a pair"** (to complete). The set takes `boundQuestion`'s definition as it stands (J5, §W3). From this child the digest has a third party, the step, which computes it from the record at whatever build its session loaded. Proposed addition to the C9 passage: "From C10 the digest's definition is the set's, and a change to what it is taken over is a second definition under a new member of the bound, never a change to the first. C9's marker on an option is outside the definition as published; a change to it comes with a new revision, which the bound names." The store design's "A digest for each question, sent by the machine" then means `questionDigest`'s value.
   *Ruled 2026-12-03: taken as proposed.*
8. **X3, "Whether the block's shape changes for it is C10's plan's"**, and **§5.2** (advisory; settled). The block does not change. This document also proposed one new sentence for §5.2: that a press's answer which reached the machine five minutes or more after it was pressed, in a session that was not stopped, says when it reached the machine.
   *Ruled 2026-12-03: the sentence is cut. The block is unchanged and "answered" is the pressed time, nothing more: the agent already knows the answer is being delivered now, so the time it reached the machine is nothing it can act on, and a new sentence in the envelope would be one more for C1's behaviour baseline to cover. J6, §W7 and M1 say so.*
   *Ruled 2026-12-03, on the buildability review's finding 7, as an exception to the cut: the guard stays. "Answered" is `press.at`, except where `press.at` is after the outcome's own `at`; then it is `at`, so that a hub's clock running ahead cannot make an envelope say an answer came after it was applied (§W7).*
9. **§4.1, "A line that is not from a press names no bound and stays valid"** (to complete). Proposed addition: "A line that names a bound without the mark is not valid." (J9.)
   *Ruled 2026-12-03: taken as proposed.*
10. **C10's acceptance, "are each read, drawn and answered by MAWS's local reader and by its remote client at the version before this child"** (how it is met). The local reader is proven on MAWS's master as it stands. The remote client is proven by the schemas it parses with, over the view and the cards of the same models; no phone at an earlier build is run. The earlier reader does not list a waiting press's line, so "a record that holds a press's line queued" is read as its question open. Proposed, after that sentence: "To such a reader a queued press's line is not listed, and its question reads open."
    *Ruled 2026-12-03: taken as proposed.*
11. **Two limits, for the writer to accept or to rule otherwise** (§W10's rows 6 and 12). After a rollback, a press's outcome that this version accepted and an earlier step delivers has its age counted from the door's time. And an earlier step that falls back (C8) over a waiting press's line leaves it with no verdict; its put sent again is answered exit 5.
    *Ruled 2026-12-03: both accepted. They stay in §W10 as stated limits, and the executor logs them at the landing, one row each.*
12. **X1's C10 passage, "a press's line is out of reach of a step that cannot apply it", with §3, "A conversation that moves": "A Y that has already made a record adopts only when that record is empty with nothing staged"** (binding; new; *before M1*). Incomplete: a move deletes the successor's own record at its adoption, after draining it in memory, and an adopter of before this version deletes it without reading a press file at all. A press's line put there would be lost with a receipt already given. Proposed for X1, after the sentence on an older step: "A press's line is admitted only to a record that holds a question, a pending outcome or a closed entry. The record a move's adoption removes, a successor's own with nothing on it, therefore never holds one, whichever build adopts; and an adopter of this version adopts nothing while its own record holds anything of a press." Proposed for X2: "a press's call on a record that holds none of the three is refused, exit 2, nothing appended." (J14.)
    *Ruled 2026-12-03: taken. It agrees with C8: a successor whose record holds a question has asked, so it falls back and its record is never deleted.*
13. **X2, "a press's answer or dismissal whose bound is missing, incomplete or at odds with its line is refused", with §4.2, "the door refuses each of these it can see"** (binding; new; *before M1*). Incomplete, and as today's door stands it defeats §4.2's bound: the door's check of an answer's picks is made against the question as it stands, so a press shown option A, whose question under the same id and revision now offers B, is refused whole at the door and never reads `stale`. Proposed for X2: "The door checks a press's answer's picks only against the question its bound names: where the question is open and the bound meets it, a pick that is no label of it is refused; where the bound does not meet the question, the line is admitted, and the step reads it `stale`." (J9.)
    *Ruled 2026-12-03: taken.*
14. **X2, "`put`'s results are per line `{ key, state: 'queued' }` or the bridge's verdict under its own name"** (new). False for a press's line from this version: the bridge that answers can be an earlier module's, which reads `verdicts` alone, and after a rollback that map can hold a later word for a key whose first verdict is in `laterVerdicts`. Proposed addition: "For a press's line the door prints the verdict the record holds for the key, `laterVerdicts` before `verdicts`, read by the door itself from the record the lines were appended to, which it knows by its incarnation. Where that record is gone or was replaced before the door reads it again, the door prints what it knew under the append's lock: the key's verdict as it stood then, or `queued`. The bridge's answer only wakes the session." One limit of a rollback goes with it (§W10's row 5): an earlier step answers a retract of today's naming a key that `laterVerdicts` holds `retracted`, where this version answers `too-late`; the key's own verdict is unchanged. (J15.)
    *Ruled 2026-12-03: taken, the binding to the incarnation with it (the re-check's first item). The rollback limit is accepted as a stated limit, logged at the landing with rows 6 and 12.*

**For the owner:** nothing. **For the dispatcher:** nothing open: every entry is ruled, the generators' allowance is given (Constraints), and no run on the second Mac is planned.
