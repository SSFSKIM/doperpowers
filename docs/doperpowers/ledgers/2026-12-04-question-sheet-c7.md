# C7: The flip, phase 1 (sminos) — ledger

> **Parent:** composite spec `docs/doperpowers/specs/2026-11-23-question-sheet-design.md` in the MAWS repository, child **C7** ("The flip"). **Parent pin:** MAWS branch `question-sheet` at `87f65d2dd47ad18c8c4a395bd13ee3d8ebe45c7b` (the composite's sha256 there `a29cbfac905989c685f629995b161aeaf1d27cdfa01f3266aa09b3a16ac9676c`). The child's section in that document is its spec. MAWS's half of the child keeps its own ledger, `docs/doperpowers/ledgers/2026-12-04-question-sheet-c7.md` in the MAWS repository, which also holds the entries for the composite's writer.

## Scope

Phase 1 only: the parts that change no default. Phase 2 (`SHEET_DEFAULT`, retiring `ask` in MAWS, the Settings row, the e2e seam) waits for the dispatcher's word that C6's recomposition closed. This pull request is phase 1's doperpowers one (pull request 1 of the dispatch).

## Rulings started from (the dispatcher's, 2026-12-04)

- Decision 3, the page-off sentence: closed at sminos's end. The step treats runner `maws` as a surface present and does not append "No surface can show these questions right now". The set does not change (its grammar says the line appears "when no surface can show the questions", which stays true).
- Decision 4, a failing probe: under MAWS's proof, a probe that gives no answer or answers role `unknown` is asked again within a fixed total of about 3 s, then the choice is `none` as today, with the reason logged. No new sentence. The floor is proven by one recording (MAWS's half).
- Decision 9, the costs of many records: measure a plain `/fork`'s start with a record near on a scripted model, no spend; if it waits about 3 s, stop and bring it to the dispatcher before fixing it. An unadopted prestart makes no record.
- Decision 10: phase 1 starts now.
- Spend: no paid live run until the dispatcher relays the owner's yes and its cap. Scripted-model and no-model runs only.

## Progress

- [x] (2026-12-04) Worktree `.claude/worktrees/qs-c7`, branch `question-sheet-c7` from `origin/main` `00b07ca83` (sminos 1.79.0).
- [x] (2026-12-04) Decision 3: the step does not append the no-surface sentence under runner `maws` (`ad368061f`); a step vector for each runner with no surface (`call-no-surface`, as before, and `call-no-surface-maws`, written by the generator, `fdc8be79b`). The published set is untouched.
- [x] (2026-12-04) Decision 4: under MAWS's proof a probe that gives no answer or reads no role is asked again after 250 ms pauses while the time spent stays under 3 s, each ask again stopped at what is left; then `none` as before, each retry logged (`a08ef5e04`). A terminal session's probe is asked once, as before.
- [x] (2026-12-04) Decision 9, the prestart: an engine MAWS starts ahead of use is held as the background host's spare is (doperpowers#710): no start step, so no record, until its first prompt, main turn or call (`a08ef5e04`, `902f56e95`). MAWS marks such an engine `MAWS_PRESTART=1` (MAWS's half). The live check's new no-model case `prestart` passed on the second Mac (below).
- [x] (2026-12-04) sminos 1.80.0 (`5fbb7b46b`); `origin/main` took 1.80.0 for Fleet View FV3 meanwhile, so after merging it (`e7a8b0a13`) this branch was sminos 1.81.0; main then took 1.81.0 too (#755, the lane hold), and after merging it again this branch is sminos 1.82.0.
- [x] (2026-12-04) Decision 9, the fork's wait, measured with no model (the live case `fork-near`, merged from `question-sheet-c7-forkwait`, `bd64b34f8` to `5aea0f573`; engine 2.1.336 on the second Mac, sminos `00b07ca83`): with another session's record in the folder and the sheet off, `claude --resume X --fork-session` took 3.73 to 3.77 s from its first line to its choice against 0.51 to 0.55 s with none near, `/fork` 4.06 to 4.22 s from its job's creation against 0.92 to 1.00 s; a plain start and `/branch` waited nothing; the 250 ms source wait never fired (the source came 1 to 3 ms after session.start). Reported to the dispatcher before any fix (4.9). The environment a new session's module reads: `/fork`, ← and `/background` all `CLAUDE_CODE_SESSION_KIND=bg`, `CLAUDE_BG_SOURCE=slash`; `--fork-session` and a plain start neither; only the background host's private job record told `/fork` from a move.
- [x] (2026-12-04) The dispatcher's ruling on the fork's wait: a start the engine did not make a background worker never waits (it looks once; N11's passes look again), built (`e6b21b836`); `/fork`, a background copy whose first request pays the wait and no person at a terminal does, keeps C8's bounded wait. `fork-near` asserts that (`8e8ab9726`): a terminal fork within 1 s of its control; `/fork` adopting nothing, within the 3 s wait and 1 s of its control; the environment readings printed, so an engine that comes to tell the two apart shows in the log.
- [x] (2026-12-04) The choice under the proof gives the last answered reason where the bound stopped the last ask (`11e8923c8`), from the floor's recording in MAWS.

## Decisions

- **The prestart's record is held in sminos, marked by MAWS.** The dispatch placed it in MAWS's pull request. No MAWS-only route keeps the record from being made: the record is sminos's, written at the session's start, and the engine's environment is fixed at spawn, while an adoption requires the prestart's spec to equal Send's. MAWS removing the record itself would break the record's one writer (the composite's §3). So the route is the one doperpowers#710 took for the engine's spare: the module holds the start until the session is used. Two ways to know a session is a prestart were weighed. Holding every new session under MAWS's proof that has no transcript yet needs no new contract, but changes when every MAWS new chat's record is made and every MAWS-run suite's setup. A mark MAWS sets only on a hidden launch, outside the spec an adoption compares, changes nothing else; that one was taken. With an earlier sminos the mark is inert, and an earlier MAWS sets none, so either half lands alone.
- **The retry's bound counts time spent, not a deadline on the clock.** The probe's own time is read on the clock around each ask and the pauses are added; the module's test harness keeps a clock that does not move, and a deadline on it would retry forever there. The first ask keeps its old process bound (the step's 20 s), so a first probe that hangs is not made worse; only the asks again are stopped at what is left of the 3 s.

## Gate runs

- `fdc8be79b`: RED 1/10, sminos-mods, https://github.com/SSFSKIM/doperpowers/actions/runs/47389795131. Two existing tests met the new retry: a choice test that pinned the result whole (the retry now adds its log) and a harness test whose start awaited the retry's pauses with no clock passed. The change's, fixed in `f52bfd4eb`.
- `41bfcffcb`: RED 1/10, sminos-mods, the same two tests, https://github.com/SSFSKIM/doperpowers/actions/runs/47391623164.
- `f52bfd4eb`: GREEN 10/10, https://github.com/SSFSKIM/doperpowers/actions/runs/47394151432.
- `1b3415224`: GREEN 10/10, https://github.com/SSFSKIM/doperpowers/actions/runs/47394571709.

## Reviews

- High, round 1, `00b07ca83..97e03552b`: four findings. Fixed: a late pause counted as it ran; the prestart mark held only at `1`; the live case's unused prestart passing only once its engine is gone. Logged (row 69): the first probe keeps the step's 20 s bound from before C7, by design. Dismissed: the live case should drive the stream-json launch MAWS uses (taken another way: the floor's MAWS wire recording drives it, cells `prestart` and `prestart-unused`).
- High, round 2, `97e03552b..f52bfd4eb`: three findings, fixed in `1b3415224`: the bound read from the first ask's clock with what is left read just before each ask; a retry logged only when it asks; the unused engine's pid waited for.
- High, round 3, `1b3415224`: two findings. Fixed: the live case waits on the pid whose presence names its session (`d705f7c11`). Logged (row 70): a wall clock stepped back during a pause can let the asks run up to the bound once more; rare, bounded, and the mod API has no monotonic clock. The rounds on the retry stopped there.

## Live runs

- 2026-12-04, the second Mac, engine 2.1.336, no model: `--case prestart --case fork-near` at `82b2e7b8a` (the production code as at `e6b21b836` and `11e8923c8`), 18 passed. Plain start near 0.51 to 0.74 s against 0.54 to 0.69 s; `--fork-session` near 0.90 to 1.22 s against 0.68 to 0.77 s (it looks once, no wait); `/fork` adopts nothing, shows its 3 s probe each time (3.30 to 3.41 s), near 4.50 to 5.02 s against 0.94 to 1.59 s; `/branch` near 0.39 to 0.61 s against 0.46 to 0.49 s; all six environment readings taken. `/fork`'s margin to its bound is the narrowest, about 0.5 s on a loaded Mac.
- 2026-12-04, the second Mac, engine 2.1.336, no model: the fork's wait before any fix, at sminos `00b07ca83` (above, in Progress).

- 2026-12-04, the second Mac, engine 2.1.336, this branch at `0021828e7`: `live-sheet-check.py --case prestart`, no model (every model variable a closed loopback port or a placeholder; nothing spent). 4 passed: an engine under MAWS's proof with `MAWS_PRESTART=1` chose MAWS's sheet and held its start (nothing under `sheet/` named it); its first prompt made its record; a second, stopped unused, left nothing under `sheet/`.

- High, the fork's wait and the merged live case (`1b3415224..8e8ab9726`): the production choice keeps a move's adoption, the background fork's 3 s probe and its later passes. Six findings, all in the live case, all fixed (`0812fcf80`, `82b2e7b8a`): earlier cases' records set aside so Z alone is near; a near `/fork` must show its `--move --wait 3000` probe; the choice tied to the copy's own log file, an ambiguous run counted unmeasured; a missing environment reading a failing check; only the two classifying variables printed by value, every other by name; `ssh-reach` among the no-model cases. The production code was not changed by the round, so the rounds stopped there.

## Logged instead of fixed

## Phase 2

> **Parent pin:** MAWS master `7044acf0c`, the composite's sha256 there `8c55046d60e7b5f2e24a1ffc07c7905b26601b4376044b9155e6ba9c85fac76d`; the composite was read at that pin ("C7: The flip" and §7). This is pull request 3 of the dispatch, phase 2's doperpowers one; MAWS's half keeps its own ledger.

### Rulings started from

- The flip of `SHEET_DEFAULT`: with `SMINOS_QUESTION_SHEET` unset, or a word that is neither on nor off, a terminal session takes the sheet where a live surface of suitable reach exists, and today's tool where none does. The choice table's logic does not change.
- Decision 1, the owner's ruling of 2026-12-04, "Flip them too, check first": MAWS's, carried by MAWS's half.
- Spend: the paid live run is approved with a US$1.00 cap for all of C7, run by the C7 executor. This half ran nothing on a Mac and no live check.

### Progress

- [x] (2026-12-04) Worktree `.claude/worktrees/qs-c7-flip`, branch `question-sheet-c7-flip` from `origin/main` `eb3f5b5ad` (sminos 1.87.0); main had moved to `0d1b8e18c` (sminos 1.88.0) before any work, taken by a fast-forward.
- [x] (2026-12-04) The flip (`6d5b80e94`, sminos 1.89.0): `SHEET_DEFAULT` is `true`, its comment says so. The words it made false: `sminos/CLAUDE.md`'s line on the sheet, `sminos/README.md`'s, `hooks/mods/README.md`'s "unset is off", `hooks/hooks.json`'s "off by default, opts a terminal session in". `output-styles/to-human.md` names the tool, which the flip does not change, so the to-human plugin is untouched.
- [x] (2026-12-04) Tests that meant the setting off by leaving it unset give it as `0` (`SHEET_OFF` in `sheet-harness.ts`, `OFF` in `sheet-model.test.ts`), so each keeps proving what its name says; those whose names speak of no setting and still hold under the default (today's tool where no surface is alive) are left unset. `settingOf`'s expectations take the default, on. New cases: the choice table with the setting unset (a surface that suits, the sheet; none, `no surface is alive`; under SSH with a local one only, `no remote surface is alive`; a cards registration that reaches the session, the sheet; a word neither on nor off, the sheet with its debug line), and the module with no setting given (the sheet with a surface; today's tool after the one probe without).
- [x] (2026-12-04) `origin/main` took sminos 1.89.0 meanwhile (#767, `sminos list`'s writers); after merging it (`1969332f8`) this branch is sminos 1.90.0.
- [x] (2026-12-04) The live check: `no-surface`'s "setting off" and `import`'s first session give `SMINOS_QUESTION_SHEET=0`; a new no-model case, `default`, opens a session with no setting given beside the stand-in alive (the sheet, its record made at its start) and stopped (today's tool, no record). Not run here: it is the C7 executor's to run, with no model (`--case default`).

### Gate runs

- `6d5b80e94`: GREEN 7/7 (sminos, sminos-suites-a, -b, -c, sminos-mods, version-bump, shell-lint), https://github.com/SSFSKIM/doperpowers/actions/runs/47458039109.
- `f1f282bc4` (round 1's fixes): GREEN 7/7, https://github.com/SSFSKIM/doperpowers/actions/runs/47463572757.
- `2c79e9cd5` (round 2's wording, `origin/main` `4f74c5f8b` merged, sminos 1.90.0): GREEN 7/7, https://github.com/SSFSKIM/doperpowers/actions/runs/47465264338. The commit after it adds this line alone.

### Reviews

- High, round 1, `0d1b8e18c..3723dc4bc`: verdict incorrect, five findings. Fixed: the live case `default` passed where a handler failed to register its tool, the choice being logged before the registration (it now fails on either handler's "the tool is not registered" line); the reload test, "whatever the setting says then", now reloads with the setting off; `docs/whats-inside.md`'s row named the tool as the built-in plus `async` alone. Logged (rows 71, 72), and brought to the C7 executor: the session manager's transcript window reads no sheet call or envelope, and the `to-human` view folds a sheet answer's idle-prompt envelope into working record. Both were there since C2 for a session that opted in, neither is among the readers the composite's §11 names, and each is work of its own (one in another plugin); the flip makes both every terminal session's.
- High, round 2, `0d1b8e18c..f1f282bc4`: one finding: the live case `default` still claimed a registration it cannot see, since a start can fail before either handler's failure line (`askStart`'s `$.tool.list()` rejecting). Its check now names only what it reads (the choice, the record, no failed registration logged; `077bac0d7`); observing the registered schema with no model is logged (row 73). The round's one fix is the check's wording, so the rounds stopped there.

### Live runs

- 2026-12-05, the second Mac, engine 2.1.337, this branch at `8430710e5`, Haiku through the Mac's gateway: `live-sheet-check.py --case default --case no-surface --case import`, 11 passed. `default`: with no setting given, the sheet beside the stand-in alive ("the surface standin is alive and suits", its record made at its start) and today's tool with it stopped ("no surface is alive", no record), no handler logging a failed registration. `no-surface`: the setting off, no registration and SSH with a local surface only each take today's tool with its dialog up and no record, for their three reasons. `import`: the first session's two asks of today's tool made with `SMINOS_QUESTION_SHEET=0`; resumed under the default with a read that cannot be whole, nothing imported; resumed with a whole read, each ask on the sheet once and the agent told once; again after two more resumes; a fork empty and marked never to import. Spend: US$0.0069, the gateway's ledger over the run's window (12 requests; every request in the window, so an upper bound). The C7 executor's run; the MAWS ledger holds C7's whole spend.

### Logged instead of fixed

- TECH-DEBT row 71: the session manager's transcript window and the sheet (fixed since, doperpowers #963).
- TECH-DEBT row 72: the `to-human` view and a sheet answer's envelope (fixed since, doperpowers #771).
- TECH-DEBT row 73: the live case `default` does not observe the registered schema.

### Refresh onto main (2026-12-22)

- `origin/main` merged at `9092d162e` (sminos 1.130.5; `2e1b495b9`), then at `bdc73ff55` (two design documents alone). This branch is sminos 1.131.0. Not merged: the merge is the release, and it waits for the dispatcher's word.
- Conflicts, six files: both manifests take the version above main's; TECH-DEBT keeps rows 71 to 73, which main left free (its next is 74), so no reference changed; `docs/whats-inside.md` and `sminos/README.md` keep main's new tools beside this branch's words for the ask tool; the live check's case list holds `default` beside main's `html-preview` and `video`.
- What main changed around the question tools, read against the flip: the ask's previews follow the built-in's description, and the hook that registers its tool again is reached only where the ask serves, so it never replaces the sheet's; the Antigravity bridge offers the sheet's schema where the tool's description names a question sheet, which the sheet's first sentence does; `to-human`'s output style names the tool and says nothing of its form; the internal forks carry `SMNS_INTERNAL`, so they take no sheet; main's new live check of the inbox runs in a sminos home of its own, with no surface. Nothing else needed a change. One cosmetic difference: `to-human` draws its unread count on the ask's line, found by its `[ answer ]`; the sheet's line has none, so under the sheet the count stands on the view's own line.
- Row 71 held at this merge: `manager_window.py`'s classifier, given a sheet call, its result and its envelope as an idle prompt and as a result's context, returns no entry, and an async answer of today's tool returns `answered`. The dispatcher ruled that it be fixed before the flip, and #963 did (below). Row 72 is fixed on main (#771): the answer's labels and note are drawn as the person's prompt, with only the envelope folded.
- Gates: `2e1b495b9` GREEN 13/13, https://github.com/SSFSKIM/doperpowers/actions/runs/51011985267. The head's run is in the pull request.
- Review: medium, what the merge changed (`9092d162e..2e1b495b9`): no findings.
- No live check ran on the refreshed branch; the last is the one at `8430710e5` above.
- `origin/main` merged again at `6099cce64` (#963, sminos 1.130.6: `manager transcript` reads the sheet's calls and envelopes, so the flip hides no question or answer from it). Three conflicts: both manifests keep 1.131.0, and TECH-DEBT takes main's struck row 71 beside this branch's 72 and 73. The merge brought no change to a file of the flip's own.

### Turned off again (2026-12-23)

- The owner: "Don't do it yet. Don't swap the default question tool yet." `SHEET_DEFAULT` is off from sminos 1.132.3; the flip was live from 1.131.0 (2026-12-22). It goes on again at the owner's word alone, by that constant, the documents' sentences beside it and the tests that pin it.
- Kept: `SMINOS_QUESTION_SHEET=1` opts a session in, a session whose record holds a question or an answer still takes the sheet at its next start, and #967's fixes stand. A session begun on the sheet and resumed on today's tool may still be offered the sheet's form, which today's tool answers.

### On again (2026-12-24)

- The owner: "I think we can flip default question tool to new one -- but be careful of current running session's cache breaking due to tool change though". `SHEET_DEFAULT` is on from sminos 1.135.0.
- A running session keeps the tool it chose at its start, a reload of the plugin included, and its description is unchanged, so nothing before its next message moves. A resumed one takes the sheet and is still offered the tools it recorded. Four of the owner's own sessions, resumed within the hour while the default was on (2026-12-22), took the sheet and read from the cache all that their last request had held (285,000 to 468,000 tokens each).
- Nine of the owner's sessions that were running when the default went on, when that release was updated, and when it went off again (2026-12-22): the first request after each change read back all of the one before, and every later drop in the fifty minutes after was a compaction.
- The live check's new case `cache` holds it with no model call: a request made after a reload, a resume and a fork under the new default repeats the one before it whole, with the engine's tool search on and off.
