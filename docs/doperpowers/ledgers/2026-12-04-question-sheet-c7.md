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
- [x] (2026-12-04) sminos 1.80.0 (`5fbb7b46b`).
- [ ] Decision 9, the fork's wait: measured with no model spend; reported to the dispatcher before any fix.

## Decisions

- **The prestart's record is held in sminos, marked by MAWS.** The dispatch placed it in MAWS's pull request. No MAWS-only route keeps the record from being made: the record is sminos's, written at the session's start, and the engine's environment is fixed at spawn, while an adoption requires the prestart's spec to equal Send's. MAWS removing the record itself would break the record's one writer (the composite's §3). So the route is the one doperpowers#710 took for the engine's spare: the module holds the start until the session is used. Two ways to know a session is a prestart were weighed. Holding every new session under MAWS's proof that has no transcript yet needs no new contract, but changes when every MAWS new chat's record is made and every MAWS-run suite's setup. A mark MAWS sets only on a hidden launch, outside the spec an adoption compares, changes nothing else; that one was taken. With an earlier sminos the mark is inert, and an earlier MAWS sets none, so either half lands alone.
- **The retry's bound counts time spent, not a deadline on the clock.** The probe's own time is read on the clock around each ask and the pauses are added; the module's test harness keeps a clock that does not move, and a deadline on it would retry forever there. The first ask keeps its old process bound (the step's 20 s), so a first probe that hangs is not made worse; only the asks again are stopped at what is left of the 3 s.

## Gate runs

## Reviews

## Live runs

- 2026-12-04, the second Mac, engine 2.1.336, this branch at `0021828e7`: `live-sheet-check.py --case prestart`, no model (every model variable a closed loopback port or a placeholder; nothing spent). 4 passed: an engine under MAWS's proof with `MAWS_PRESTART=1` chose MAWS's sheet and held its start (nothing under `sheet/` named it); its first prompt made its record; a second, stopped unused, left nothing under `sheet/`.

## Logged instead of fixed
