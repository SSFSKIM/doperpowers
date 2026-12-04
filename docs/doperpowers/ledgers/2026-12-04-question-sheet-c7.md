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

## Decisions

## Gate runs

## Reviews

## Live runs

## Logged instead of fixed
