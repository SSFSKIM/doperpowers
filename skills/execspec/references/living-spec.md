# Living Specs

The spec doperpowers:execspec writes (`docs/doperpowers/specs/YYYY-MM-DD-<topic>-design.md`)
is a concise **Architecture & Acceptance Spec** — not an English transcription of the
implementation. Its length is an output of what must be bound, never a target.

**The bar:** a fresh session with no conversation history can pick up the spec and continue
the work against the live codebase — purpose, binding commitments and contracts with their
reasoning, scope boundaries, observable acceptance, and current state included. Reference
repo common knowledge instead of duplicating it.

## What goes in, and what stays out

Apply one inclusion filter to every sentence: *would an Opus-class executor reading the real
codebase make a costly, hard-to-reverse mistake — or lose significant time to a non-obvious
trap — without this sentence?*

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
- **Omitted:** internal helper or module signatures, file-by-file change lists, step-by-step
  procedures, internal error catalogs, unit-test enumerations, and fine milestone slices.
  Code appears only where the code itself is a binding contract (a schema, wire shape, public
  signature, state table, or exact user-facing or agent-facing copy such as decided skill or
  prompt wording).

**No placeholders on binding decisions.** Leaving a binding product, architectural, or
contract call as `TBD` is a defect. Leaving reversible local implementation choices open for
execution is intentional, not a placeholder.

## Core sections

Form fits the problem (tables for state machines, JSON for schemas, prose for concepts),
with five parts every spec carries because downstream readers look for them:

1. **`## Purpose`** — user-visible outcome first: what someone can do after this change that
   they could not before, and how to see it working. Define non-ordinary terms of art in plain
   language where they first appear, with repo-relative paths where useful.
2. **`## Progress`** — right after Purpose: a coarse checkbox ledger recording events that
   leave no diff (your human partner's approval commit and any condition on it, spec review
   completed) and major phases or milestones done. Not commit-by-commit bookkeeping — but if
   a unit stops partway (compaction, pause, or handoff), split its item into what is done and
   what remains so a recovering session sees the true state.

       - [x] (2026-12-06) Approved baseline (<sha7>); architectural spec review folded.
       - [ ] Core implementation and whole-branch review.

3. **`## Design` (or `## Architecture & Binding Commitments`)** — core architecture,
   non-negotiables, and cross-boundary contracts, with reasoning beside each decision (why
   this over what a reader with the code would otherwise pick; a seriously weighed rejected
   alternative in a clause; a product/taste call stated directly as a product requirement and
   what it is for). Include optional short `### Architectural Notes / Pitfalls` (explicitly
   provisional) and `### Empirical Unknowns` (naming the spike or experiment that resolves
   each) when helpful.
4. **`## Acceptance & Verification`** — end-to-end observable behavior a person or test harness
   can verify (commands and expected output where non-obvious, never internal struct names),
   plus the verification call: architectural spec review and the `doperpowers:review-code`
   rung the finished branch gets at PR time. The finishing executor runs build-verifiable
   acceptance checks as written before review, verifies review-, CI-, or deployment-dependent
   items at their stated stage before closing, and states explicitly any check the
   environment cannot run.
5. **`## Outcomes & Retrospective`** — one line (`Pending`) until finish; after whole-branch
   review, summarize what was achieved against Purpose, what remains, and lessons learned.

## Optional: coarse milestones (only when needed)

Most specs execute directly in one continuous pass and omit `## Plan of Work`. Add coarse
milestones (`### M1 — <title>`, `### M2 — …`, typically 2–3) **only** when the branch
genuinely exceeds one executing context or requires auditing an irreversible foundation
(such as a schema or protocol cutover) before downstream work builds on it.

Each coarse milestone states only:
- **Goal and observable result** (plus which acceptance items it proves),
- **Shared interfaces** it exposes to or consumes from other milestones (if any),
- **Scope boundary** (what it does not touch) and any **binding constraints** specific to it.

Fold setup, scaffolding, configuration, and docs into the milestone that needs them. Keep
parts together when splitting creates an invalid intermediate state or neither part is
verifiable alone.

**Spike milestones** (when an empirical unknown blocks design): deliverable is knowledge, not
shipped code — state the question, minimal experiment, and promote-or-discard criteria; write
the verdict back where the spec posed the question.

**Migrations** go additive first, then subtract with tests passing; state how both paths are
validated and how the old one retires.

## Executing against a spec

The executor builds continuously without pausing to ask your human partner for next steps.
Gaps and local mechanics are resolved against the live codebase in the spirit of the spec's
purpose and binding reasons; advisory notes may be revised or dropped when the code shows a
cleaner approach. Before review, the finishing executor runs build-verifiable acceptance checks as written (in
addition to the test suite), verifies review-, CI-, or deployment-dependent items at their
stated stage before closing, and names any check that cannot run in this environment.

Stop and return to the spec's author (and from there to your human partner when only they can
decide) for only two things:
1. An uncovered product, taste, or substantive design decision, or
2. A binding rule whose letter would defeat the spec's own purpose.

When a spec has coarse milestones running under `doperpowers:plan-executor` and
doperpowers:subagent-driven-execution, the controller is the spec's one writer.

## A child spec (escalated composite child)

Most children of a composite spec execute directly from their composite section and the live
codebase with no standalone document (doperpowers:decomposing). Only a child explicitly marked
`spec` — genuinely large, novel, or architecturally tricky — writes a concise child
Architecture & Acceptance Spec (same shape as above, under `docs/doperpowers/specs/`
or `docs/doperpowers/plans/`), opening with the composite's path, child id, and
dispatched composite commit SHA copied verbatim from its dispatch. It settles
only the child's own internal architecture, invariants, and non-obvious pitfalls without
restating the composite. Any binding contradiction or cross-child contract change goes
directly to the composite's writer (and is noted in the PR).

## Keeping the spec current

**The code in git is the as-built record for implementation details.** Do not rewrite the spec
between milestones or after review fixes to mirror helper names, internal interfaces, or unit
tests that already live in committed code.

Update the spec **only** when:
- A **binding decision, cross-boundary contract, or acceptance criterion** changes (including
  a false assumption or measured behavior that changes a binding decision's reason),
- A non-code environment or operational constraint is discovered that later work or recovery
  depends on,
- An empirical unknown resolves with a verdict that changes direction, or
- A coarse Progress item (or partial-stop checkpoint) or `## Outcomes & Retrospective` updates.

Record accepted limits in the repository's tech-debt tracker rather than the spec. When a
review finding is dismissed and a later reviewer would raise it again, answer it in the
reason of the decision it questioned.

When a binding section does change, rewrite every section it touches so the document reads
as if it had always said this: the rule and its reason, with nothing in it that a reader
who never saw the earlier text could tell had changed. Commit that change apart from code —
git commits carry who ruled, when, in whose words, and what the text said before
(`git log -- <spec>`, `git diff --word-diff <approved-commit> -- <spec>`). A statement about
the system's stages — what holds between two releases, what a later milestone builds, what
the code on the branch still does — is design, not history, and stays. Do not append a
Decision Log or Surprises section: measured across 65 historical specs in this repo,
append-only logs grew to 36% of the text and left overturned rulings asserted above the
entries that replaced them. Keep decision ids (`C5`, `X8`) stable across rewrites when code
or other docs cite them, and never reuse a withdrawn id.

A legacy spec that already keeps a `Decision Log` and `Surprises & Discoveries` continues in
its own form until it closes, so existing citations stay consistent.
