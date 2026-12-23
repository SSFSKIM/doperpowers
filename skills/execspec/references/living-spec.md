# Living Specs

The spec doperpowers:execspec writes (`docs/doperpowers/specs/YYYY-MM-DD-<topic>-design.md`)
is a concise **Architecture & Acceptance Spec** — not an English transcription of the
implementation. Its length is an output of the design it holds, never a target.

**The bar:** a fresh session with no conversation history can pick up the spec and continue
the work against the live codebase — purpose, binding commitments and contracts with their
reasoning, scope boundaries, observable acceptance, the design reasoning the session
produced, and current state included. Reference repo common knowledge instead of duplicating
it.

## What goes in, and what stays out

Apply one inclusion filter to every sentence of implementation guidance you would add (what
the session already reasoned out is kept without it, third item below): *would an Opus-class
executor reading the real codebase make a costly, hard-to-reverse mistake — or lose
significant time to a non-obvious trap — without this sentence?*

- **Binding (lock in the spec):** root purpose, taste and non-negotiables, explicit scope
  boundaries (what this work does not touch — a frontier executor widens scope where the edge
  is not drawn), irreversible architectural choices, cross-boundary contracts (schemas, wire
  protocols, trust boundaries, public APIs, shared seams across parallel work), and observable
  acceptance — each with its *why*. For concurrency-shaped work, fix the events, states,
  transitions, and linearization points here so implicit state machines do not grow ad hoc.
- **Optional short advisory notes (never requirements):** high-leverage architectural
  direction, key library or algorithm picks, codebase pitfalls seen during design, or facts
  the code does not show (a deploy that follows `main` on its own, an external service's real
  behavior). Keep them brief, explicitly provisional, and revisable by the executor on contact
  with the code.
- **Design reasoning the session produced (advisory, kept):** what the brainstorm actually
  reasoned out about a later phase, a part's approach, or an alternative it weighed is
  written down as advisory text at the length it was produced, even where it is neither
  binding nor a trap. The conversation is not durable and the spec is the only memory this
  work has: a stale written note is detectably wrong later and gets revised, an uncaptured
  insight is silently gone. Capture is not commitment — none of it binds the executor.
- **Omitted:** transcription, which is what the author could only write by guessing at code
  the executor will have in view — internal helper or module signatures, file-by-file change
  lists, step-by-step procedures, internal error catalogs, unit-test enumerations, and fine
  milestone slices.
  Code appears only where the code itself is a binding contract (a schema, wire shape, public
  signature, state table, or exact user-facing or agent-facing copy such as decided skill or
  prompt wording).

**No placeholders on binding decisions.** Leaving a binding product, architectural, or
contract call as `TBD` is a defect. Leaving reversible local implementation choices open for
execution is intentional, not a placeholder.

## What every spec answers

Five things readers of any spec come looking for, whoever wrote it. The names are the usual
headings, which other skills and agents refer to; everything else about the form follows the
work: which sections exist beyond these, their order and depth, whether something is a table,
a state machine, a schema or prose. A small spec may answer several in one short passage.

1. **`## Purpose`** — user-visible outcome first: what someone can do after this change that
   they could not before, and how to see it working. What it delivers is behavior that can be
   demonstrated, not code changes that meet a definition: a feature described so narrowly by
   its letter that the code compiles and does nothing meaningful has missed. Define
   non-ordinary terms of art in plain language where they first appear, with repo-relative
   paths where useful.
2. **`## Progress`** — right after Purpose: a coarse checkbox ledger, **one line per item**,
   recording events that leave no diff (your human partner's approval commit and any
   condition on it, spec review completed) and major phases or PRs landed (with PR number or
   commit SHA). Not commit-by-commit bookkeeping, and never a timestamped log of cross-session
   messages, review rounds, intermediate timings, or rulings — those belong in commit
   messages and PR bodies (timestamped message logs in `Progress` alone have grown past
   100 KB on multi-day tracks). If a unit stops partway
   (pause or handoff), split its item into one line for what is done and one for
   what remains so a recovering session sees the true state.

       - [x] (2026-12-06) Approved baseline (<sha7>); architectural spec review folded.
       - [ ] Core implementation and whole-branch review.

3. **`## Design` (or `## Architecture & Binding Commitments`; `## Roadmap` when the route is
   open, below)** — core architecture,
   non-negotiables, and cross-boundary contracts, with reasoning beside each decision (why
   this over what a reader with the code would otherwise pick; a seriously weighed rejected
   alternative in a clause; a product/taste call stated directly as a product requirement and
   what it is for). Include optional short `### Architectural Notes / Pitfalls` (explicitly
   provisional) and `### Empirical Unknowns` (naming the spike or experiment that resolves
   each) when helpful.
4. **`## Acceptance & Verification`** — a legitimate end-to-end check of the feature, not a
   summary of it: what someone can do once the work has landed, the commands to run, and the
   output to expect. Each item is phrased as behavior a person can verify ("after starting the
   server, `GET /health` returns HTTP 200 with body `OK`"), not as an internal attribute
   ("added a HealthCheck struct"). For an internal change, say how its effect is demonstrated:
   a test that fails before and passes after, a scenario that uses the new behavior. Quote the
   commands so the executor needs nothing else.

   Everything else in the spec aims at the purpose and the root goal it serves; an acceptance
   instance (a scene, a workload, a brief) is representative evidence that the purpose was
   reached. When you set one, watch that the plan does not bend toward it: with another equally
   good instance in its place, the design and what the phases and children together build should
   come out the same, though which slice comes first may differ.

   For most features the checks show the behavior outright and nothing more is needed. A claim
   of quality or generality over an open-ended range (what agents can author with it, how a
   model behaves, how fast real work runs) needs more, because work converges on the cases it
   can see and does better there than elsewhere. Write the claim and its evidence apart
   ("agents can author narrated lessons across these subjects, shown by three made from briefs
   the implementers had not seen"). Pick samples that together represent the real range and
   would fail for different reasons, and leave some to be drawn once the work is built: the spec says how
   those are chosen, not what they are, and what result settles the claim. A late sample that
   led to a fix becomes a regression test and a new one of the same difficulty replaces it,
   until that result is met; what still misses within it goes in `Outcomes`.

   The section also names the verification call: architectural spec review and the `doperpowers:review-code`
   rung the finished branch gets at PR time. The finishing executor runs build-verifiable
   acceptance checks as written before review, verifies review-, CI-, or deployment-dependent
   items at their stated stage before closing, and states explicitly any check the
   environment cannot run.
5. **`## Outcomes & Retrospective`** — one line (`Pending`) until finish; after whole-branch
   review, a short close: what was achieved against Purpose, what remains, and lessons
   learned, with the few figures that show it. Per-milestone accounts and measurement tables
   go in the PR or a ledger it links; kept here, they become the largest part of the document.

## When the route is open

Some work has a clear end state and no known route to it: raising a performance or quality
ceiling, reworking an architecture, any effort whose next step depends on what the last one
found. Its spec is this same document. `Purpose` states the goal and the end state, and
`Acceptance` how reaching it is observed on the real system; both hold still, though a late
sample used for a fix is replaced. `## Roadmap` stands where a settled spec has its design,
and is rewritten as the work teaches. Plan it from the end state rather than from the
acceptance samples: a route planned to the samples arrives at the samples.

Its form follows the work. Whatever the form, someone choosing the next piece of work should
be able to see from it what stands between here and the end state, what is being tried and
why, and where to go when that finishes. Patterns to choose from, combine or replace:

- *Critical path:* the few things that block the end state, who has each, and whose answer
  releases anything on hold. Fits when much depends on a few pieces.
- *Opportunity map:* directions toward the goal with what each might buy, started or not.
  Fits raising a ceiling, where stopping early is the usual failure.
- *Open questions:* what must be learned, in the order the answers unlock each other. Fits
  research and architecture whose shape is unknown.
- *Ladder:* intermediate states of the real system, each usable and nearer the end state.
  Fits a long migration or a capability that grows.
- *Domains:* a standing area per owner, with its current attempt and next ones. Fits a team.

Three things are easily lost over a long effort, and worth writing down in any of these forms:

- **What a result would change.** For an attempt, the decision that hangs on it, the cheapest
  check that could rule it out, and the check on the real system that would confirm it.
  Without these, attempts drift toward whatever is easiest to measure.
- **What ends a temporary limit** (no hardware yet, private branch only), beside who set it
  and why. A limit written without its end is carried from summary to summary until it reads
  as the goal.
- **What was ruled out**, in a line with its reason and a link.

Architecture that is already binding keeps a `## Design` section, or a link to the spec that
holds it. A composite spec whose Tracking Map already answers what comes next is the roadmap
for its own work; an open effort beside it links to it.

Keep it short enough to read whole each time work is chosen, on a branch every participant
reads: on an experiment's branch it is lost when the work moves on. Reread it before choosing
or assigning work, after a compaction (the summary names its path), and when your human
partner asks what is next or why work stopped. Rewrite it when an attempt closes, a hold or
limit changes, or the direction does.

## Patterns: phasing and checkpoints (only when needed)

Most specs execute continuously without a phase split. Name optional coarse phases (`### Phase 1 — <title>`, `### M1 — <title>`, etc.) **only** when an irreversible foundation (such as a schema or protocol cutover) warrants an intermediate `doperpowers:review-code` checkpoint or separate landing before downstream work builds on it, or when disjoint parallel seams are worth calling out up front. Work too large for one accountable track belongs in `doperpowers:decomposing` as separate children.

Each named phase states only:
- **Goal and observable result** (plus which acceptance items it proves),
- **Shared interfaces** it exposes to or consumes from later phases (if any),
- **Scope boundary** (what it does not touch) and any **binding constraints** specific to it.

Fold setup, scaffolding, configuration, and docs into the phase that needs them. Keep
parts together when splitting creates an invalid intermediate state or neither part is
verifiable alone.

**Prune landed phases:** on a multi-PR track, once a phase merges to the base branch, its
committed code and tests are the record. Collapse that phase's detailed bullets down to its
checked `Progress` line (with PR/commit SHA) and keep only contracts or invariants that still
govern remaining phases.

**Spikes** (when an empirical unknown blocks design): deliverable is knowledge, not
shipped code — state the question, minimal experiment, and promote-or-discard criteria; write
the verdict back where the spec posed the question.

**Migrations** go additive first, then subtract with tests passing; state how both paths are
validated and how the old one retires.

## Executing against a spec

The executor builds continuously without pausing to ask your human partner for next steps.
It builds for the purpose: a failing acceptance check points to a class of cases to fix, not
one input to satisfy. A part of the purpose known to be missing, and not scoped out, is
unfinished work even when every check passes; a part the evidence did not reach is a limit to
state in `Outcomes`, not a reason to go on.
Gaps and local mechanics are resolved against the live codebase in the spirit of the spec's
purpose and binding reasons; advisory notes may be revised or dropped when the code shows a
cleaner approach. Before review, the finishing executor runs build-verifiable acceptance checks as written (in
addition to the test suite), verifies review-, CI-, or deployment-dependent items at their
stated stage before closing, and names any check that cannot run in this environment.

Stop and return to the spec's author (and from there to your human partner when only they can
decide) for only two things:
1. An uncovered product, taste, or substantive design decision, or
2. A binding rule whose letter would defeat the spec's own purpose.

When `doperpowers:plan-executor` runs a standalone or child spec and delegates bounded
sub-phases or parallel waves to workers, `doperpowers:plan-executor` applies spec updates
itself so concurrent workers do not race on the spec file.

## A child spec (escalated composite child)

Most children of a composite spec execute directly from their composite section and the live
codebase with no standalone document (doperpowers:decomposing). Only a child explicitly marked
`spec` — genuinely large, novel, or architecturally tricky — writes a concise child
Architecture & Acceptance Spec (same shape as above, under `docs/doperpowers/specs/`
or `docs/doperpowers/plans/`), opening with the composite's path and child id. It settles
only the child's own internal architecture, invariants, and non-obvious pitfalls without
restating the composite. Any binding contradiction or cross-child contract change is coordinated directly with
affected peers (escalating changes to purpose, material acceptance, or approved product,
taste, or substantive design decisions to your human partner), updated on the composite on
the base branch rather than inside the child's feature PR, and noted in the PR.

## Keeping the spec current

**The code in git is the as-built record for implementation details.** Do not rewrite the spec
between increments or after review fixes to mirror helper names, internal interfaces, or unit
tests that already live in committed code.

Update the spec **only** when:
- A **binding decision, cross-boundary contract, or acceptance criterion** changes (including
  a false assumption or measured behavior that changes a binding decision's reason),
- Something is learned while building that later work or recovery depends on and cannot read
  from the code — an environment or operational constraint, a service's real behavior,
- An empirical unknown resolves with a verdict that changes direction, or
- A coarse Progress item (or partial-stop checkpoint) or `## Outcomes & Retrospective` updates.

What is learned goes where it bears, in a line or two: a fact about the environment or a
service's real behavior, as an advisory note; the measured reason a decision changed, beside
the decision; a review finding that was dismissed and that a later reviewer would raise
again, in the reason of the decision it questioned. A limit accepted goes to the repository's
tech-debt tracker, a lesson to `## Outcomes & Retrospective`.

When course changes — a ruling, a review finding, a discovery — rewrite every section the
change touches so the document reads as if it had always said this: the rule and its reason,
with nothing in it that a reader who never saw the earlier text could tell had changed. Who
ruled, when, and what the text said before go in the commit message, the
change committed apart from code (`git log -- <spec>`,
`git diff --word-diff <approved-commit> -- <spec>`). Every executor and reviewer reads the
whole document, and a superseded statement left standing, or a sentence that tells its own
history, is one more thing each of them must reconcile. A statement about the system's
stages — what holds between two releases, what a later milestone builds, what the code on the
branch still does — is design, not history, and stays. Do not append a Decision Log or
Surprises section: measured across 65 historical specs in this repo, append-only logs grew to
36% of the text and left overturned rulings asserted above the entries that replaced them.
The same rule holds inside every section — do not accumulate chronological event, experiment,
or withdrawal narratives ("proposed X, second run showed Y, withdrew X, ruled Z") under
`Progress`, a decision entry, or an active phase's bullets. Keep only the rule that holds now
and its reason in a line or two (including any rejected alternative and its measured cause as
one clause so later sessions do not retry dead ends); put detailed benchmark tables and
measurement protocols in a ledger under `docs/doperpowers/ledgers/`, and leave the sequence of attempts and rulings to commit messages
and the PR.
An update also takes out what it leaves with nothing to govern: a landed phase's detail, a
resolved unknown, a status that describes finished work. A spec that only gains text ends up
too long for the readers it is for.
Keep decision ids (`C5`, `X8`) stable across rewrites when code or other docs cite them; a
withdrawn id is not reused.

A legacy spec that already keeps a `Decision Log` and `Surprises & Discoveries` continues in
its own form until it closes, so existing citations stay consistent.
