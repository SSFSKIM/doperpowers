# C9 sminos side, Track H: executor's report

The work of Track H's M1 and M2 in `2026-12-06-question-sheet-c9-sminos.md`. Track V (M3 to M5) was another executor's, and its account is in the plan's Outcomes.

**Status:** done. The branch `question-sheet-c9` merged as #787 (`b29c30b5f`): 19 commits, `95fbeb4af..bf64683ad`. The release is sminos 1.93.0; the set is at version 5, with digest `35ce991e702d894b31a8de70858f1c0b9492b8a05ce3e3c7e5c64e60e8f76a85`. MAWS pinned it in #1094.

## What was built

- The marker: `previewFormat` takes `"markdown"` or `"html"`, and the record keeps it only as `"html"`.
- The bounds: an HTML preview may run to 20,000 characters (the schema's `maxLength`). A Markdown preview past 8,000 characters is refused by an entry rule, and only that entry is refused.
- What `show` prints for a marked preview: `(HTML preview)`, with none of the preview itself.
- The envelope: what the model is told of a question it asked is the same with the marker as without.
- The set, cut at version 5 by `sminos/tests/sheet-contract.gen.py`:
  - it states `put --storage` and `putStorage` for the first time (V19, closing TECH-DEBT row 74);
  - its `html-preview` fixture carries a real 9,222-character mockup.
- The live case (M2): a real Haiku is told nothing but the tool's descriptions. It wrote the marker where the case meant it and not where it did not, in 5 of 5 cases.

## Evidence

- M1 gate: run 47614978258 green. After the review fixes, run 47618426528 green.
- M2 gate: run 47620560419 green.
- The live case passed 5/5 on `b84edaa`, with engine 2.1.337 and model `claude-haiku-5-5`, between 07:18Z and 07:20Z on 2026-12-06. It spent US$0.0090 against a share of US$0.20; the prices were checked against the Claude API's published table.
- The branch review (medium) on `95fbeb4..e2269be` came back incorrect, with three findings:
  - the stub accepted `recommended: null`;
  - row 5's revise was not one sminos 1.91.0 accepts;
  - the README overclaimed for `--storage`.
  All three were fixed at `4a2a52d`, and the second round came back correct with no findings.
- The task reviews, with their packages in the run's ledger:
  - M1: two Important, both fixed: stub parity on a null or empty preview, and the envelope proven through the real step.
  - M2: two Important, dismissed as rigor beyond the case's purpose, a hard spend cap and a `/cost` cross-check. The relaxation is written into the plan's M2 "As built".

## Recorded, not fixed

- TECH-DEBT row 75: a rolled-back revise loses the marker. X1 accepts this.
- TECH-DEBT row 76: the stub's other nulls. They predate this work.
- From M2's review, minor:
  - `--budget-usd` with no value;
  - a refusal compares ids only;
  - a missing usage is read as zero.

## Residue

- `test-question-sheet-logic.py` runs in no gate.
- The live case's spend guard is a reserve and not a hard cap; the plan's M2 "As built" says so.

## Friction

- The branch lacked #784 when the work began, so `main` was merged at `7c8e921f3`.
- `main` took sminos 1.92.0 for B10 while this branch held that number, so Track H shipped as 1.93.0.
