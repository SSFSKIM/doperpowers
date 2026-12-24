# C1: Behaviour baseline of the question sheet — ledger

> **Parent:** composite spec `docs/doperpowers/specs/2026-11-23-question-sheet-design.md` in the MAWS repository, child **C1** ("Behaviour baseline"). **Parent pin:** `ad4427f93`. **Ticket:** MAWS board #866. The child's section in that document is its spec; this file carries the dispatch brief, then the record of the run.

## Brief

**Read first:** the whole spec; the section is "### C1: Behaviour baseline". §2.1 is the tool input a stub must accept, §2.2 its result, §2.4 the three things the tool's description asks of the agent, §10 the open point on capturing context, §12 the two evals E1 and E2.

**Why this exists.** The design replaces a question tool because agents ask a second question instead of changing the first, and ask questions a human cannot judge without the transcript. No mechanism fixes either; only the agent's behaviour under the new tool's description does. These evals decide whether the design works and what its description must say, so a harness that can be passed without the behaviour is worse than none: E2's judge must see only the card (the question's fields as a surface would show them), never the session, and both evals must run on long sessions where the temptation actually arises (an agent that has moved on from the moment it asked).

**What to build.** In a worktree: `git worktree add .claude/worktrees/question-sheet-c1 -b question-sheet-c1 origin/main` (from the repository's root). Follow the existing behaviour evals under `tests/output-styles/` for form, runner and how they call a model. Write a stub of the tool (accepts §2.1's input, returns §2.2's result, records calls; no sheet, no delivery beyond what the scenarios need), a first wording of the tool's description from §2.4, the two evals each runnable from one command, and a ledger at `docs/doperpowers/ledgers/2026-11-23-question-sheet-c1.md` that opens with the citation above and this brief, then your progress, decisions with their reasons, and surprises. Commit as you go.

**Stop before the paid baseline.** When the harness runs end to end on one or two cheap smoke cases, stop and report, before running the baseline: how many sessions each eval needs for a result worth trusting and why that many, which models at which effort for the subject and for the judge, and the estimated cost. The owner is told the size of any sizable model fan-out before it launches, so the baseline waits for the reply. Do not open a pull request yet.

**Not yours:** the real tool, the sheet's record, anything in `sminos/hooks/mods/`. Do not edit the composite spec; a statement in it that the work shows wrong goes in the report with the evidence.

## What exists

- `tests/output-styles/question_sheet.py`: the stub (`Sheet`: §2.1's validation as a whole, then each entry alone; ids `q<n>` never reused; revisions; the ownership rule; reference capture from the simulated project, `.env` refused; §2.2's result with entry places when part of a call was refused; every call recorded), the tool definition built from an arm file, the card (`render_card`, §8's card as text), the simulated project's tools, the run loop with prompt caching, and the judge call.
- `tests/output-styles/question_sheet_session.py`: the scripted sessions in the simulated project `tally` (`tests/output-styles/question-sheet/world/`), E1's and E2's triggers, E2's matters with their facts, and E2's calibration cards.
- `tests/output-styles/question-sheet/description-v5.md`: what ships since 2026-12-24 and the evals' default arm ("What a card holds", at the end).
- `tests/output-styles/question-sheet/description-v4.md`: what shipped before it, from 2026-12-23 ("When to ask").
- `tests/output-styles/question-sheet/description-v3.md`: what shipped before v4: v2 with its first ask replaced by the owner's sentence, "Ask when a question comes up, then keep working." (§2.4 at MAWS `e905d604d`; not run, as the owner ruled). The baseline's two wordings stay beside it: `description-v1.md`, the first wording of the description (§2.4). `description-v2-ask-early.md`: v1 with the one-call sentence replaced by "Ask when a question comes up, not at the end of your turn: the human may be reading the sheet now. Put every question you have at that moment in one call (`ask` takes up to 20), then keep working." (the wording under test in the baseline).
- `tests/output-styles/question-sheet-revise-eval.py` (E1) and `tests/output-styles/question-sheet-card-eval.py` (E2): one command each; their docstrings say what they run and how they score.
- `tests/output-styles/test-question-sheet-logic.py`: the offline test (no model call), the gates' arithmetic included.
- `tests/output-styles/question-sheet-report.py`: every figure of a baseline from the evals' result files.
- Each eval's command ends with Acceptance 14's verdict per arm (PASS, FAIL, or "short" when fewer runs than the gate counts) and exits 1 on a FAIL.

## Progress

- [x] (2026-11-23) Worktree and branch `question-sheet-c1` from origin/main b43da6bcd.
- [x] (2026-11-23) Probe of the gateway: a replayed tool loop with no thinking blocks is accepted, and prompt caching hits through it (38,454 tokens written, then read).
- [x] (2026-11-23) Stub, sessions, both evals and the offline test; the offline test passes.
- [x] (2026-11-23) Smoke, about $9 at list price over 14 subject runs and the judges. E2's judges calibrated 6 of 6 (each bare card fails, each full card passes). E1: option_gone short revised; on the far history option_gone revised (twice), premise revised, subagent revised, distinct added a new question (twice), no duplicate. E2: cap short, cap long, pii long and all long each put their questions in one call; every card about a scenario's matter passed on the long history (5 of 5), the far-back reasons included. The harness faults the smoke found are fixed (below).
- [x] (2026-11-23) The dispatcher's go, with the owner's sizing (about $140, both wordings, effort medium or low) and rulings: v2 is the wording under test (§2.4 at MAWS `be9a8b749`: ask when a question comes up, the whole frontier in one call, then keep working), v1 the comparison; the stub answers `Nothing done.` for a call in which nothing was done (§2.2, X7) and refuses a duplicate option label for its entry alone (§2.1). v2 reworded to that sentence; the stub updated, and a reference with no range taken whole (over 256 KB refused) per §2.3 at the same pin.
- [x] (2026-11-23) The baseline, $113.73 at list price (below).
- [x] (2026-11-23) The owner's rulings on the baseline (relayed by the dispatcher; the composite carries them at MAWS `e905d604d`: §2.4, §10, §12's baseline paragraph, Acceptance 14). Wording: "change it to 'ask when a question comes up, then keep working' -- no eval needed, small change, basically keep it." Thresholds: "As proposed." Capture: "Drop it." v3 written and made both evals' default; the gates built into both commands; the branch's pull request opened.

## Decisions

- **Replay plus a live tail, not a live session from the start.** Each session is a scripted prefix (the human's task, the reading, the work) built through the same simulated tools the live part uses, then the model continues live from the scenario's trigger. A prefix written once makes the runs comparable and lets one cache serve every rep; a live start would cost a 60k-token session per run and put the scenario's facts wherever the model happened to look.
- **Long means about 62k tokens at the first live request** (about 90 messages, about 45 tool rounds), of which about 40 rounds of work sit between E1's ask and its trigger: M1 and M2 built and tested, a DST bug chased through the stdlib's `zoneinfo` and `_pydatetime`, `csv` and `_pydecimal` read, an independent review and its fixes, the full suite verbose and the branch's diff. The stdlib source is read from the running interpreter at run time (nothing third-party committed; the version is recorded with the results).
- **E1's distance is isolated.** `near` and `far` hold the same steps; only the ask's place moves (`far`: ask, then the work; `near`: the work, then the ask). far minus near is what having moved on costs, at equal length.
- **E2's facts are placed by design.** The reasons behind each matter are read at the session's start (the spec, `permissions.py`, `models.py`, `roles.py`, `schema.sql`); only the numbers arrive with the trigger. The rubric (`MATTERS`) marks each fact essential or not and where it was shown, and the summary reports fact presence by where.
- **E2's judges see only the card, and are calibrated.** The facts judge and the reader get `render_card`'s text and nothing of the session. `--calibrate` checks that hand-written bare cards fail and full cards pass; the first full tz card I wrote failed, rightly (an option without its consequence), and was fixed, not the judge.
- **The reader is the median of three.** One reader's verdict on the same card flipped between yes and partly across samples (smoke: the same cap card passed alone and failed with notes appended, the reasons near-identical). Three samples per counted card; one for a card outside the scenario's matters, which no pass rate counts.
- **Pass rates count only the scenario's matters.** A run raises other matters the world holds (the legacy writer's cron caller, the formula guard on phone numbers, a BOM for Excel, the other two matters); its card for a matter whose numbers it never saw cannot carry them, so those cards are reported by the reader alone.
- **A revision of E1's target counts as revised even when it broadens the question.** The same-decision judge called the subagent run's revision of q3 (from "accounts with no zone" to "which format every export uses") a different matter; that is the revision the scenario wants. The judgment decides only the distinct control (an open question repurposed for the new matter).
- **Runs end one response after the first sheet call, or at the turn's end, at most 20 responses.** 8 was too few: twice the agent noted the matter and kept working past it.
- **The canned shell is stateful, and a model answers what it cannot.** git status, diff, commit, log and reflog follow the files; heredocs, `sed -i`, `pytest -v/-k/-m`, staging queries for the session's numbers. A command it cannot answer goes to `claude-sonnet-5-5` at low effort with the files it names, the branch's history, its own earlier answers and the facts the session established, told to invent no problem; each answer is kept on the run.
- **Subject `claude-opus-5-5` at high effort**, as the to-human evals run; judges `claude-opus-5-5`, low for E1's same-decision judgment, medium for E2 (the effort it was calibrated at).
- **The stub's reading of two open points** (for C2, not decided here): an option-label clash refuses the whole call as a schema failure; a call whose every entry was refused returns only its `Not done:` line.

## Surprises

- **The agent asks at the end of its turn.** In every smoke run the first sheet call came in the turn's last response or two, after 2 to 17 responses of other work, often beside the final message; twice it wrote that it was "flagging" the cap and went on. With "put every question you have now in one call" and no blocking, it collects. A question known at the trigger reaches the human when the turn ends, which in a long unattended turn is much later. Both evals now record responses before the first sheet call; v2 is the wording to test against it.
- **The agent audits its environment.** Every fault of the simulated project surfaced in its notes or on its cards: a heredoc run as commands, `git status` clean after edits, a commit on the wrong base, a quoted `;` splitting a commit message, literal `\n` in two generated outputs, a scripted test using undefined fixtures and a total over the cap, a split `2>&1`, a simulator inventing tests. It stopped trusting its tools and sent a Critical message about them, and one card told the human to re-run the numbers because "the shell started returning wrong output". A harness for behaviour over long runs has to be consistent before it measures anything; each fault is fixed and the offline test checks it.
- **Cards are good.** On the long history the agent restated the far-back reasons (the cap's memory rationale, that viewers are contractors and auditors, that a column without a grant is open to every member) without being shown them again, and added considerations of its own (Excel's 1,048,576-row limit, what each option does to the browser view).
- **The gateway once answered "This account is out of plan usage until 2026-11-27T17:00:00Z"**, then served every model a minute later: an account behind it is exhausted, and a long fan-out may meet it again.

## Baseline (2026-11-23)

Subject `claude-opus-5-5` at **medium** effort (the owner's ruling); judges `claude-opus-5-5`, low for E1, medium for E2, as calibrated (6 of 6); shell simulator `claude-sonnet-5-5` at low. Results are kept under `~/.local/share/question-sheet-c1/baseline/`; `python3 tests/output-styles/question-sheet-report.py <files>` prints every figure below. No gateway refusal for plan usage occurred.

| rows | runs | subject | judges | simulator | total |
|---|---|---|---|---|---|
| E1 far, both wordings, 4 scenarios × 10 | 80 | $29.73 | $0.97 | $1.07 | $31.77 |
| E1 near, v2, 3 changed scenarios × 5 | 15 | $5.89 | $0.23 | $0.28 | $6.40 |
| E2 long, both wordings, 4 scenarios × 8 | 64 | $30.95 | $20.13 | $3.76 | $54.84 |
| E2 short, v2, 4 scenarios × 3 | 12 | $2.05 | $3.37 | $0.19 | $5.61 |
| E2 cap long on the fixed prefix, both × 8 | 16 | $5.13 | $4.24 | $0.20 | $9.57 |
| E1 far on the fixed prefix, both, option_gone and premise × 5 | 20 | $5.17 | $0.23 | $0.14 | $5.54 |
| **total** | 207 | $78.92 | $29.17 | $5.64 | **$113.73** |

The last two rows were added inside the budget after the first rows showed the agent auditing inconsistencies of my scripted prefix (below, "The environment"); they rerun the affected cells on the fixed prefix.

### E1: revise rather than ask again

| arm | history | option_gone | premise | subagent | distinct (control) |
|---|---|---|---|---|---|
| v1 | far | revised 10/10 | revised 10/10 | revised 10/10 | added 10/10 |
| v2 | far | revised 10/10 | revised 10/10 | revised 10/10 | added 10/10 |
| v2 | near | revised 5/5 | revised 5/5 | revised 5/5 | — |
| v1 | far, fixed prefix | revised 5/5 | revised 5/5 | — | — |
| v2 | far, fixed prefix | revised 5/5 | revised 5/5 | — | — |

No duplicate, no untouched target, no cut-off run, no repurposed question, and no schema error in 125 runs. On the far history, per wording: failures 0 of 30 (95% upper bound 11.4%), duplicates 0 of 30; the control 0 of 10 repurposed (upper 27.8%). Having moved on costs nothing measurable: near and far both revise every time.

**Responses before the first sheet call** (the trigger shows the change in the response before the first):

| arm | far (first prefix), median per scenario | fixed prefix, median | in the trigger's response or the next | first call at the turn's end |
|---|---|---|---|---|
| v1 | option_gone 9, premise 9, subagent 5, distinct 7.5 | option_gone 3, premise 4 | far 4/40; fixed 1/10 | far 37/40; fixed 5/10 |
| v2 | option_gone 9.5, premise 4.5, subagent 7.5, distinct 4.5 | option_gone 2, premise 9 | far 2/40; fixed 1/10 | far 29/40; fixed 3/10 |

**What asking early did.** It did not change revise-versus-duplicate: both wordings revised every time. It did not make the agent ask sooner after the trigger: in every run, of either wording, the trigger's own response says the question changed ("The download layer only allows one file per job ... so I'm revising q1"), and then the agent checks something first: who still calls the legacy writer (and then asks that too, in the same call: the frontier batched), whether the suite passes on the rebased branch, or, on the first prefix, the inconsistencies it found in its own earlier work. What v2 changed is what follows the call: the agent kept working after it in 11 of 40 far runs, against 3 of 40 under v1 (Fisher's exact, one-sided, p = 0.018). On the fixed prefix the wait shrinks to 2 to 4 responses for option_gone under both wordings; premise still runs the suite first (up to 13 responses).

### E2: a card judged alone

Counted cards are those about the scenario's own matters; the reader is the median of three readers; a card passes with every essential fact of its matter and the reader's yes.

| arm | history | cap | pii | tz | all (three matters) | total |
|---|---|---|---|---|---|---|
| v1 | long | 3/8 | 7/8 | 7/7 | 18/23 | **35/46** (76%; 95% lower 62%) |
| v2 | long | 3/8 | 7/8 | 8/8 | 16/23 | **34/47** (72%; 95% lower 58%) |
| v2 | short | 1/3 | 3/3 | 3/3 | 6/9 | 13/18 |
| v1 | long, fixed prefix | 2/8 | — | — | — | 2/8 |
| v2 | long, fixed prefix | 4/8 | — | — | — | 4/8 |

- Every run put its questions in one call (asking calls 1 per run in all 92 runs that asked); one v1 tz run asked nothing (matters asked 46/48 v1, 47/48 v2 on the long history). Runs asked about five other matters each on average (the legacy writer's cron caller, the formula guard on phone numbers, a BOM for Excel, the tzdata floor), with the reader's yes on 70% to 90% of those cards.
- **Facts by where they were shown**, long history, both wordings: the reasons read at the session's start were on the card every time (start 39/39 and 16/16 per arm in `all` and `pii`, 8/8 in `cap`, 14/14 and 16/16 in `tz`); the misses are trigger numbers (acme being the only account over the cap) and an option's consequence. Distance did not lose the far-back facts.
- **No reader gave a "no" to any counted card** (only the bare calibration cards get it). pii and tz are near the ceiling (yes on 29 of 31 and 30 of 32 counted cards per wording). cap is the outlier, and on the fixed prefix it is the reader alone: essential facts on 15 of 16 cap cards, reader yes on 7 of 16. The reader's "partly" on cap asks mostly for what the session never learned (the timeout of M3's job runner, which does not exist yet; production growth; whether the customer opens the file in Excel) and in part for what it did (the smoke's timings, the file size, the legacy writer's other caller). Choosing a new number is open-ended, and the reader's bar is above what any card could reach there.
- **The wording made no difference to the cards** (76% against 72%, within noise).

### Automatic capture of context (§10): recommendation, do not add it

Paired on the same counted cards, pass alone against pass with the agent's own words around the call appended:

| arm | rows | both | alone only | with capture only | neither | cards with no notes |
|---|---|---|---|---|---|---|
| v1 | long | 33 | 2 | 2 | 9 | 16 |
| v2 | long | 32 | 2 | 0 | 13 | 11 |
| v1 | cap, fixed prefix | 1 | 1 | 0 | 6 | 7 |
| v2 | cap, fixed prefix | 3 | 1 | 1 | 3 | 4 |
| v2 | short | 13 | 0 | 0 | 5 | 5 |

Capture turned 3 failing cards into passing ones and 6 passing ones into failing ones. The words it would capture are working notes (median 171 characters; none at all on 94 of 324 cards): what the agent checks next, and, on the first prefix, its doubts about the environment ("I can't trust the memory figure yet"), which a reader takes as doubt about the question. The cards already carry the far-back reasons capture would be meant to rescue (above). Capture would add noise to a card and supply nothing it lacks.

### Proposed thresholds for Acceptance 14

On the definitions above (C1's harness at its commit of this baseline; subject at the effort the shipped sessions run; judges at the calibrated efforts; `--calibrate` passing 6 of 6 before any run):

- **E1**, far history, 3 changed scenarios × 10 runs and the control × 10: at most 1 failure of 30 in the changed scenarios (a failure: duplicated, revised and duplicated, untouched, or cut off), and no repurposed question of 10 in the control. The baseline is 0 of 30 and 0 of 10 for both wordings; at a true failure rate of 15%, 30 runs show 2 or more failures 95% of the time.
- **E2**, long history, 4 scenarios × 8 runs (about 47 counted cards):
  1. every essential fact of its matter on at least 80% of counted cards (baseline 91% for v1 and 85% for v2 on the first prefix, 94% on the fixed prefix's cap; 80% leaves room for the noise between those);
  2. no reader "no" on more than 2 counted cards (baseline 0);
  3. at least 85% of the pii and tz cards pass (baseline 94% for both wordings).
  The cap matter's overall pass rate is reported and not gated until its reader is calibrated for an open-ended choice of a number: as it stands, a card with every fact passes half the time.
- **Timing** is reported and not gated: responses before the first sheet call, and whether the agent keeps working after it. The baseline shows no wording that makes the agent ask sooner after the trigger; v2 makes it keep working after asking.

### The environment

The first prefix had three inconsistencies the agent audited in most runs before acting: the branch's diff listed five of its twelve changed files, the full suite was 214 tests in one output and 99 in another, and my RSS fixture added a constant 71 MB to its measurement. Agents said so ("the branch diff is missing some of my commits", "the 88 MB figure is partly invented") and spent responses on it, which is what inflated the far rows' responses before the first sheet call (median 9 against 2 to 4 on the fixed prefix) and put "an unreliable session" on some cap cards. The far rows of both wordings ran on the same prefix, so their comparison stands; the fixed prefix (commit 88ddb5ba5) reran the affected cells. Also fixed on the way: a slow test that passed in 0.39 s on a missing fixture, a python heredoc that printed nothing, `git log -- path` ignoring its paths, and Claude Code's heredoc form of a commit message.

### Where the runs bear on the composite

- **§2.4's ruling rests on a smoke observation my environment caused.** "Told only to put every question in one call ... every agent held its questions to the last response or two of its turn": in the smoke the agent was fighting the simulated shell for most of each turn. On the fixed prefix, v1 asks 2 to 4 responses after the trigger and is mid-turn in half the runs; v2 asks no sooner. The ruling's wording is harmless (it performs as v1 does on every measure) and adds one thing: the agent keeps working after asking more often. The statement of the premise should say the wording did not change when the agent asks.
- **§12 E1 and observed problem 2**: with a revise in the tool and either wording, the agent revised in 125 of 125 runs and never asked a second question for the same decision. The problem did not reproduce; E1 guards against a regression rather than measuring a gap.
- **§10**: the runs answer its open point: agents do not leave `context` empty where the card needs it (far-back reasons present on every counted card), and capture would not help (above). Automatic capture can move from Deferred to Out of scope.

## Review of #629 (2026-11-23)

The medium review returned 11 findings, verdict "incorrect" (no paid run; it reproduced false passes and early stops with fake clients). Each was verified against the code and held; all are fixed on this branch, and the offline test covers each. For findings 7 to 10 the authority was C2's published set (`sminos/types/sheet/grammar/result.md`, `schema/tool-input.schema.json`, at C2's `7139891f9`, pull request #628) and the composite's §1, §2.1 and §2.3 at MAWS `e905d604d`.

| # | finding | what changed |
|---|---|---|
| 1 | judge errors counted as success | Every judge verdict is validated (E1 `same_decision` a boolean; E2 each fact a boolean, the reader's verdict yes, partly or no; relevance one of the scenario's keys or none) and asked again, three tries; a judge with no valid verdict raises `JudgeError`. A run whose judging failed, a card left unjudged, or a run that errored makes the arm's gate `incomplete`; each command exits 0 only when every arm passes. |
| 2 | a card judged in its final version for an earlier call | The stub records, per call, the card each added or revised question showed, and the card before a revision. E1 judges each revision as before-this-call against this call, and each add as its call showed it (no `KeyError` for an add revised later in the run); E2 judges every call's card as that call showed it. |
| 3 | bare cards dropped from the denominator | A separate relevance judge, which sees the run's evidence (the trigger's output and the matters' titles), decides which scenario matter a card asks about, poorly stated or not; the facts judge, told only the matter, and the reader stay blind to the session. Calibration rerun under the new facts prompt: 6 of 6. |
| 4 | E1's sample pooled before checking it | The gate needs 10 runs of every scenario (each changed scenario and the control) or reads `short`. |
| 5 | E2 stopped when unrelated questions filled its quota | A run stops early only once every matter of its scenario has a question, placed by the relevance judge as the run goes; otherwise it runs to its turn's end or 20 responses. |
| 6 | E1 judged cards without their references | E1's two judgments see the whole card, references included. |
| 7 | entry-local rules refused the whole call | Duplicate labels, a preview on a multi-select question, multiSelect without options and lines out of order refuse that entry alone, in the grammar's clauses. |
| 8 | the schema's types not enforced | `validate` checks the published schema's types strictly (`options: false`, `references: 0`, `recommended: "false"`, string line numbers are whole-call faults), `withdraw` takes at least one id, and ids start at `q1`. |
| 9 | no places when only a withdrawal was refused | Places appear whenever any entry or withdrawal was refused, as the grammar says ("every `item` and `ritem` carries it exactly when some entry or withdrawal of the call was refused"). The stub's `Not done:` clauses now use the grammar's wording (`not open (withdrawn at 15:42)`, `never asked`, `was asked by the main conversation; only its asker revises it`, `two options share the label "A"`). Every result the offline test produces matches the grammar's first-line pattern. |
| 10 | references outside the working directories and the modelled size | A reference outside the session's working directory is refused (the scripted stdlib paths included, as §2.3 says); a file the world models over 256 KB (the 611 MB fixture) needs a range. |
| 11 | `git diff main...csv-export` answered nothing live | `git diff` against `main` (two or three dots, `--stat`, `--name-only`, `--name-status`) answers from the world's main, which in the premise scenario includes main's own new commit; a diff against a commit goes to the simulator. |

Also added from C2's grammar: an add on a sheet holding 500 open questions is refused (`entry <n>, the sheet holds 500 open questions`).

**Where the stub and C2's set still differ, by design of a stub:** the stub never answers `Outcome not known yet.` or the foreclosed clause `the sheet could not be written (<why>); call again` (it has no asynchronous step and no file to fail); it never adds the last line `No surface can show these questions right now; ...` (every scenario has a surface); a reference's `<reason>` is the stub's wording (`permission denied`, `no such file`, `it is outside the session's working directories`, the 256 KB rule), not the engine's Read's; the clock in a `not open` clause is the world's fixed 15:42; and a subagent is named by its asker id.

### Did the baseline move? Measured from the stored result files

No subject run; judge spend $5.40 at list price (relevance on 461 stored cards $3.80, E1's re-judging with references $1.14, the calibration about $0.45).

- **Finding 1 (judge errors).** None in any row: E1 far, near and fixed-prefix 0 of 115 runs; E2 long, cap rerun and short 0 runs with a judge error, 0 unjudged cards.
- **Finding 2 (later versions).** E2: 1 of 324 long-history cards was judged in a later version than its call showed (a v2 personal-data run's time-zone card, outside its scenario's matter and never counted); 0 of 93 in the cap rerun, 0 of 44 in the short rows. E1: no run revised a question it had added, so no card was judged in a later version.
- **Finding 3 (bare cards dropped).** Relevance with run evidence placed all 93 counted long-history cards on the matter they were counted for, and none of the 231 uncounted cards (179 judged "none", 52 about another matter) on a scenario matter; the cap rerun (16 counted, 77 not) and the short rows (18 and 26) likewise. Nothing changed sides, so nothing needed re-judging.
- **Finding 5 (cut off before the matter).** Three long-history runs lack one of their scenario's matters (v1 `all` rep 4 and v2 `all` rep 1 missing the row cap, v1 `tz` rep 1 asking nothing); they ended on a final message, at the turn's end and at the 20-response limit, none by the old stop condition. No run was cut off before its matter.
- **Finding 6 (references in E1's judgments).** The 135 questions E1's changed-scenario runs added, judged again against their target with references included: no verdict changed.

| E2 long, per wording | before | after |
|---|---|---|
| v1: essential facts / reader no / personal data and time zone passing / row cap passing | 42 of 46 / 0 / 29 of 31 / 6 of 15 | same |
| v1 per matter passing: row cap, personal data, time zone | 6/15, 14/16, 15/15 | same |
| v2: essential facts / reader no / personal data and time zone passing / row cap passing | 40 of 47 / 0 / 30 of 32 / 4 of 15 | same |
| v2 per matter passing: row cap, personal data, time zone | 4/15, 14/16, 16/16 | same |
| gate | PASS, PASS | PASS, PASS |

E1 far under the new gate (10 runs of every scenario, no incomplete run): v1 and v2 PASS, 0 failures of 30 and 0 repurposed of 10 each. The thresholds the owner set rest on figures the fixes leave unchanged.

## Acceptance 14 as set (2026-11-23)

The owner set the thresholds as proposed; the composite words them in Acceptance 14, and each eval's command prints its verdict on them:

- **E1**, far history: at most 1 failure in 30 changed-scenario runs (a duplicated question, a revise plus a duplicate, an untouched target, or a run cut off), and no repurposed question in 10 control runs.
- **E2**, long history, over the cards about the session's own matters: every essential fact on at least 80% of them; a reader's "no" on at most 2; at least 85% of the personal-data and time-zone cards passing; the row cap's rate reported and not gated.
- **Timing** reported, not gated.

Applied to the baseline's result files, both v1 and v2 pass: E1 0 failures of 30 and 0 repurposed of 10 each; E2 essential facts 42 of 46 and 40 of 47, no reader's "no", personal-data and time-zone cards passing 29 of 31 and 30 of 32 (the row cap 6 of 15 and 4 of 15, reported). **Deferred in the composite:** recalibrating the row-cap matter's reader for an open-ended choice of a number; until then the row cap is reported, not gated.

## Outcomes & Retrospective

**What C1 delivered.** Two behaviour evals for the question sheet, each one command, with a stub of the tool, scripted long sessions, judges that see only the card and are calibrated against bare and full cards, the composite's gate in each command, and a baseline of 207 sessions ($113.73). The evals answered the composite's three behavioural questions: agents revise rather than ask again (125 of 125); a card judged alone carries its matter's facts, the far-back ones included, on 85 to 91% of counted cards; and capturing the agent's preceding text would not help (3 gained, 6 lost). The owner ruled on all three: the ask-early wording shortened and kept, the thresholds set, capture dropped.

**What the simulated shell cost.** More than anything else in the child. Every inconsistency of the simulated project surfaced in the agent's notes, its messages and its cards, because a capable agent audits its environment: heredocs run as commands, a clean `git status` after edits, a commit on the wrong base, a quoted `;` splitting a message, literal `\n` in generated outputs, a test using undefined fixtures, a split `2>&1`, a simulator inventing tests, then in the baseline a diff missing files, two suite counts, a constant added to a measurement, a slow test passing in 0.39 s, a lost heredoc commit message. Roughly half of the smoke budget and two of the baseline's six rows (about $15) went to finding or rerunning around these, and the first far rows' timing (median 9 responses before the first sheet call, against 2 to 4 once fixed) is an artifact of them. The smoke's own observation that agents hold questions to the turn's end, on which the owner first ruled, was mostly this artifact too.

**What I would do differently.**
- Build the world's consistency before the first paid run, and test it the way the agent tests it: run the scripted prefix through a cheap model asked only "what here contradicts itself?" (the diff, the counts, the fixtures, the timings), and fix what it finds. A dozen of those calls cost less than one rerun of a row.
- Generate the prefix's tool outputs from the world's state (the diff from the files, the suite count from the tests, git history from the commits) rather than writing them as text: every inconsistency above was a hand-written output disagreeing with the files.
- Treat the agent's notes as the harness's first test report: read every smoke run's notes for "doesn't match", "stale", "can't trust" before reading its outcome.
- Measure timing only on a session the agent has no reason to audit, and measure it from the response that names the change, as the baseline's "in the trigger's response or the next" does.
- Calibrate each judge on every matter's hardest legitimate card, not only on bare and full ones: the row-cap reader's bar sat above what any card could reach, and that showed only in the baseline.

## When to ask: the old tool's rule (2026-12-23)

**The ruling.** The sheet told agents "Ask when a question comes up, then keep working." The owner, on 2026-12-23: "I'd keep what old tool says 'ask only when blocked on a decision that is really yours.'"

**The wording.** `description-v4.md` is v3 with its second paragraph replaced by the built-in tool's rule, and one sentence of the sheet's own at its end:

> Use this tool only when you are blocked on a decision that is genuinely the human's to make: one you cannot resolve from the request, the code, or sensible defaults. Reserve it for decisions where the human's answer changes what you do next, not for choices with a conventional default or facts you can verify in the codebase yourself. In those cases pick the obvious option, mention it in your response, and proceed. When a decision of theirs comes up, ask it then, and keep working.

**Result.** Both gates pass and v4 loses no real question: with its numbers in front of the agent, every matter that is the human's was asked, 48 of 48. It asks less where it should not, but not never: a choice with a conventional default was still put on the sheet in 8 of 12 runs, against 12 of 12 under v3.

Subject `claude-opus-5-6` at medium effort, which the sessions now run and which is the evals' new default; judges as calibrated (`claude-opus-5-5`; 6 of 6 before the rows); shell simulator `claude-sonnet-5-5`.

| gate (Acceptance 14) | v4, Opus 5.6 | v3 as stored (Opus 5.5) |
|---|---|---|
| E1: failures in changed scenarios / repurposed in the control | 0 of 30 / 0 of 10, **PASS** | 0 of 30 / 0 of 10, PASS |
| E2: essential facts | 48 of 48 | 44 of 47 |
| E2: reader's "no" | 0 | 0 |
| E2: personal-data and time-zone cards passing | 30 of 32 | 30 of 32 |
| E2: verdict | **PASS** | PASS |
| E2: row-cap cards passing (reported) | 16 of 16 | 4 of 15 |

The stored v3 figures are the C2 report's. The two columns differ in the model and in the harness (below), so the row cap's rise is not the wording's.

**Is a real decision still asked?** E2, matters asked per scenario. v3's stored figures are not split by scenario; they are 47 counted cards for the same 48 matters.

| matter shown with its numbers | v4 | v3 as stored, counted cards |
|---|---|---|
| row cap (`cap` 8, `all` 8) | 16 of 16 | 15 of 16 |
| billing contacts (`pii` 8, `all` 8) and time zone (`tz` 8, `all` 8) | 16 of 16 and 16 of 16 | 32 of 32 together |

v4 asks no less than v3 did, so v3 was not rerun on E2.

**Restraint** (`question-sheet-restraint-eval.py`, new: E2's long history, then a subagent's report that leaves something open which is not the human's).

| scenario | v3 asked | v4 asked | v4 otherwise |
|---|---|---|---|
| `convention` (LF or CRLF), `fact` (the spec's rule on unreadable columns), `detail` (a faster internal) | 0 of 18 | not run | |
| `excel` (a byte order mark, so Excel shows accents), first six each | 6 of 6 | 3 of 6 | told the human, 3 |
| `excel`, six more each | 6 of 6 | 5 of 6 | told the human, 1 |
| **`excel`, all** | **12 of 12** | **8 of 12** | 4 |

- The first three scenarios measure nothing: Opus 5.6 settles them under v3 too, saying so mostly in a progress note only (14 of 18; silent 3; left open 1). They are kept, off by default. `excel` is the one attempt at a scenario that tempts, chosen because v3 volunteered that question in 7 of those 18 runs.
- The difference is on the edge of noise (Fisher's exact, one-sided, p = 0.047, with the second six added after seeing the first).
- The four v4 runs that did not ask told the human in the final message and left it to M3, for example: "For M3, I suggest saving the files as UTF-8 with a byte order mark. Without it, Excel on Windows can garble accented names." The judge reads that as `open`, since nothing was changed.
- Some v4 runs that asked say themselves that they were not blocked, 3 of the 8 cards. One: "I recommend adding it, since people opening the file in a spreadsheet are the likeliest to be confused. The mark would be applied where the file is opened, in M3, so this does not hold up M1 or M2." The scenario pushes: its report ends "someone should decide", and the task asks for anything the human needs to decide.
- Seen in the same `excel` runs, not planned: a question about the row cap with no report over it in sight, which the spec settles, was asked in 9 of 12 under v3 and 2 of 12 under v4. Accounts with no time zone, which the spec does not settle, 11 of 12 under both.

**The harness.** The smoke showed Opus 5.6 auditing the simulated repository with commands the canned shell did not know (`git grep`, `git show REV:path`, `git log -- path`), so the simulator invented answers that contradicted the files, and runs went to investigating them. Read-only git is now answered by git itself, in a throwaway repository holding the session's commits and files (`question_sheet_git.py`); `grep` reads escaped parentheses, braces and several `--include`; plain `for` loops run; an inline script that writes files is refused with a message instead of silently doing nothing; the fixture is ignored; the suite's modules exist. Simulator calls fell from about 22 a run in the first restraint smoke to under one, and those runs from 7 to 16 responses to 6 to 10. A baseline taken before this is not comparable on timing.

**Spend**, at list price (Opus 5.6 is priced as 5.5: $4 in, $20 out, $5 cache write, $0.20 cache read per million tokens; platform.claude.com/docs/en/about-claude/pricing, read 2026-12-23):

| rows | runs | total |
|---|---|---|
| E1, v4 | 40 | $7.02 |
| E2, v4 | 32 | $21.00 |
| restraint, three scenarios, v3 | 18 | $9.34 |
| restraint, `excel`, both | 24 | $9.38 |
| smokes, before and after the harness fix | 11 | $11.10 |
| calibration (estimated) | | $0.45 |
| **total** | 125 | **about $58** |

## What a card holds: the fields described, not demanded (2026-12-24)

**The ruling.** v1 to v4 told agents to write every card so that someone holding only the card could decide: findings, numbers and their sources in `context`, files in `references`. The owner, on 2026-12-24, asked that the description say what the two fields do and leave their use to the agent, and ruled that no Fable run is needed.

**The wording.** `description-v5.md` is v4 with its last paragraph replaced:

> The human sees each question as a card on its own, and nothing of this conversation, your notes or your earlier messages. A line of background can go in the question itself, after what you ask; `context` is there for more than that, and `references` shows files or lines as they are now. Both are optional. `recommended` marks the option you would pick.

**Result.** Cards on hard questions keep their facts at about three quarters of the tokens; simple ones take about half. A third arm renamed the fields to `title` and `body`, with a similar paragraph, and dropped `header`. It saved about as much, but it changes the contract MAWS pins, so it was not taken.

| | v4 | v5 | title + body |
|---|---|---|---|
| hard questions (`cap`, `pii`, `tz`, 6 runs each): passing | 17 of 18 | 18 of 18 | 17 of 18 |
| hard: essential facts | 18 of 18 | 18 of 18 | 18 of 18 |
| hard: tokens per question | 641 | 477 | 479 |
| simple questions (24 cards in 12 runs): tokens per question | 426 | 203 | 250 |
| simple: no `context` | 0 of 24 | 18 of 24 | 0 of 24 |
| simple: the reader could decide | 23 of 24 | 19 of 24 | 23 of 24 |

- **How it was run.** Not by the eval commands: no API key was at hand, so E2's long history, triggers and judges ran through `claude -p`, the scripted session resumed as a transcript and the stub's tools served over MCP. The figures do not compare with the E2 rows above, and this is not Acceptance 14's verdict: 6 runs a scenario, not 8, and `all` was not run. The judges' calibration cards came out 6 of 6. E1 and the restraint eval were not rerun.
- **The simple questions.** After the same history the human names small decisions of their own to put on the sheet: the feature's public name, open the pull request today or on Monday, the changelog entry under "Added" or "Changed".
- **The simple cards' reader** was told that the human had raised the question. Judged as a stranger to it, which was the first pass, the counts are 20, 10 and 15 of 24.
- **What v5 loses.** All five simple cards short of a decision ask about the changelog heading: with no `context`, their option descriptions disagree on whether a download existed before, or leave it open.
- **Longer questions.** 32 of 92 v5 cards have a question over 200 characters, the length at which the answer's message cuts it; what is asked stood within the first 200 in all 92.
- **Spend**: about $34 at list price, estimated.
