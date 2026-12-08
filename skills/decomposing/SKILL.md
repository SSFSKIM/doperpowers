---
name: decomposing
description: Use when a goal is too big for one agent to own as one unit and must become child goals (a roadmap), or when tending a live goal tree as children land.
---

# Decomposing

## Overview

Work is a tree of goals. Every node is a goal — a purpose with observable
acceptance — whatever the project calls it: milestone, epic, phase, slice,
ticket. doperpowers:brainstorming defines one goal at a time, and for a goal
whose pieces interact matures the joint design before handing it here; this
skill divides a goal that fails the gate below into child goals one level
down, and tends the tree as children land.

The product of one run is a **composite spec** per
[references/composite-spec-template.md](references/composite-spec-template.md) —
the same concise Architecture & Acceptance species as any living spec
([../execspec/references/living-spec.md](../execspec/references/living-spec.md)):
joint architecture and binding contracts up top, children, edges, and tracking
map below; its length follows its children and the joint design. A composite's child can itself be a composite; decomposing yields
this spec, recomposition closes it.

This is the deliberate sibling of doperpowers:organizing-sprints. That skill
turns raw *testimony* (an ideadump that may misread the code) into a sprint;
this one divides trusted *intent*.

## The Gate

One criterion decides division, at every altitude — two checks:

- **WELL-DEFINED** — purpose, observable acceptance, and load-bearing
  architectural decisions are settled. Fails ⇒ what's missing is knowledge:
  grill it (doperpowers:brainstorming) when conversation can close it, or
  create a `spike` child whose deliverable is findings when it needs empirical
  work.
- **WELL-SCOPED** — one agent can reliably own it as one unit. "One agent"
  means one accountable context (including an executing session or
  `doperpowers:plan-executor` running a spec continuously, or escalating to
  coarse milestones under doperpowers:subagent-driven-execution). Fails ⇒
  divide into children.

A goal that passes the gate is a LEAF whatever its size — big-but-coherent
work that one Opus-class context can carry cleanly is one leaf, not a
composite. Depth is an output of the gate, never a target, and is asymmetric
by nature.

**Split signals:** parts with different state owners, invariants, failure
modes, or verification strategies; acceptance that chains unrelated behaviors;
independent parallel tracks. **Keep together:** splitting creates an invalid
intermediate state, parts must land in the same cutover, or neither part is
meaningful or verifiable alone.

## Cut patterns

Choose the cut pattern that fits the work — or combine them (phase first,
then cut only the active phase structurally):

- **Structural seams:** divide into parallelizable subsystems connected by
  explicit Cross-Child Contracts. Fits bounded multi-component cutovers where
  all pieces are required for one feature switchover.
- **Phasing by reversibility (optional):** put the indivisible core,
  load-bearing spikes, and end-to-end vertical slice in the active phase; keep
  additive capabilities that can be added or changed cheaply once the core
  runs un-cut as **one-paragraph intent** in later phases. Preserve already-
  approved cross-phase invariants and partner taste as binding commitments in
  Design, while keeping tentative non-mechanical ideas or insights about later
  phases as advisory prose. Fits greenfield or exploratory initiatives with
  major unknowns — do not spend design or review time hardening mechanisms for
  later phases before the core proves out.

## The Tree & The Frontier

- **Tree with typed edges:** every child has one parent (its reason to exist
  and flow-back address). Hoist a shared subgoal to the common ancestor as its
  own child. Dependencies are typed edges (`blocked-by`, `conditional-on`,
  `external:<condition>`), cross-branch allowed, acyclic.
- **No canonical level names, no new substrate:** Milestone, Epic, Phase,
  Sprint are project annotations only. The tree is the citation chain (each
  child's PR, spike findings, or child spec cites its composite path and child
  id), board edges, and the composite's
  Tracking Map — never a separate registry.
- **Root:** the project's standing purpose (CLAUDE.md's top-level goal or
  root spec).
- **No OR-branches:** record the chosen division; name a seriously weighed
  alternative cut with why it lost.
- **Cut near the frontier:** divide one level per run, and cut a branch only
  as it nears execution. Distant branches carry the grain `decomposing` and
  a paragraph of intent — never pre-hardened internal mechanics or binding cuts
  that will go stale before the branch starts. Capture is not commitment:
  decisions already approved for the whole initiative stay binding in Design,
  while tentative joint-view insights about a distant branch stay as advisory
  inheritance — uncaptured insight evaporates when the session ends, while
  advisory prose is cheap to revise at dispatch.

## Recomposition

All children green does not close a parent. The parent declares its own
observable **Parent-Level Acceptance** at cut time — the state of the whole
unit, not the sum of child acceptances — and closing the parent verifies that
acceptance across integration seams before writing `Outcomes & Retrospective`.

When every required child has landed and every conditional one is settled
(landed, or its condition resolved as not triggered), the session holding this
composite runs two checks before issuing the verdict:

1. **Child-impact sweep (child → parent):** run this first — and commit any
   folded binding or contract changes — before step 2 runs so the lineage
   `git log` reads the final committed composite. Verify that every `Parent impact:` or `Advisory overturned:` flag
   recorded in the Tracking Map's Notes or in each child's closing artifact
   (PR body for code children, committed findings for spikes, `Outcomes &
   Retrospective` for nested composites — a nested composite repeats any flag
   still affecting its parent in its `Outcomes & Retrospective`, and a
   multi-PR child either aggregates open flags in its final PR or lists every
   PR in its Tracking Map row) has been folded into the composite (or
   explicitly dispositioned), so async discoveries across multi-day or
   restarted sessions are never dropped at close.
2. **Lineage check (parent → child):** against the composite's final state
   (including anything folded in step 1), for each dispatched child, read
   every revision of this composite since the commit its Tracking Map row
   records (`git log -p <Base SHA>.. -- <composite>`) against what that child
   built — each binding or contract revision that landed after dispatch is
   accounted for as incorporated, explicitly irrelevant, or a corrective
   child, since nothing else catches a child built against a contract that
   moved after its dispatch. A child whose row records no dispatch commit —
   it landed before the composite existed (`pre-cut`), or was dispatched
   before this column was kept — is checked by its cited artifact directly
   against the final applicable contracts and acceptance.

Then issue the verdict. A non-code parent closes on its verification evidence
directly. A code-bearing parent whose children share an executable surface,
cross-child invariants, or multi-repo contracts (or a composite that marks
review required) runs a whole-unit **Scale Review**: when a single clean range
from the commit before the first child landed to the integrated head covers
only this unit's merges, run doperpowers:review-code over that explicit range
(since after children merge, the default `main..HEAD` range holds none of
them); otherwise — when unrelated PRs merged to `main` in between or children
landed across multiple repositories — run an explicitly scoped integration
review over this unit's commits and surfaces (passing the relevant range from
each repository; a panel's mandatory sweep reads one two-commit diff and cannot
be filtered by a brief). A clean Scale Review closes the parent; defects become
corrective children (the parent waits and recomposes again).

<HARD-GATE>
Materialization onto the issue board is gated on your human partner approving
the written composite spec. Registering a unit's worth of tickets is an
outward-facing batch action — do not touch the board before approval.
</HARD-GATE>

## Child Routes & Derivation Contract

Each child section fixes:
- **Purpose** — one paragraph, the child's reason to exist;
- **Acceptance** — observable behavior that closes the child;
- **Edges** — what blocks it, what it blocks;
- **Contracts** — Cross-Child Contracts it participates in, by id;
- **Design inheritance** — which parent Design sections/decisions bear on it;
- **Grain** (choose `direct` or `spec` from the child's remaining work — as
  capable agents own larger units coherently across 1–3 compactions, most
  children fit `direct`, while truly big work or work needing its own durable
  document takes `spec`):
  - **`direct`:** chosen when the child's composite section and live code
    already give clear enough goal, scope, and guidance for one executing
    agent (typically Opus) to build the child cleanly. The executor reads this composite's Design, its child section,
    and the live codebase, then runs a quick **residue check** against the
    code: read questions the approved composite already answers from it rather
    than re-asking; take ambiguities in the composite or cross-child contracts
    to this composite's writer; and grill, present as residue only, and get
    your human partner's approval on any uncovered product, taste, or
    substantive design decision (even inside this child alone) before
    building. Build directly in an isolated workspace
    ([../subagent-driven-execution/isolated-workspace.md](../subagent-driven-execution/isolated-workspace.md)),
    using doperpowers:test-driven-development for testable logic, run the
    child's observable acceptance checks as written, and verify with
    doperpowers:review-code at PR time: pass this composite path and child id
    in the review brief for single-reviewer rungs (`low`/`medium`/`high`), or
    — when the rung is the panel (`xhigh`/`max`, which subagents can invoke
    via `mcp__doperpowers__workflow` passing `repo` in a worktree, though it
    takes no brief) — verify the branch against the child's binding contracts
    and acceptance alongside the panel result. No standalone plan file and no
    ledger file — the PR cites this composite path and child id and carries
    the validation evidence. Keep dispatch-critical residue in the child's
    composite section or Tracking Map Notes (never only in session chat); if a
    `direct` child grows multiple PRs or multi-milestone staging of its own,
    promote it to `spec`.
  - **`spec`:** chosen when the child's remaining work benefits from its own
    contemplated architecture planning or meets doperpowers:execspec's bar for
    a durable document — a design-to-execution handoff (e.g., a design session
    handing off to `plan-executor`), multi-milestone or multi-session
    execution needing its own tracked progress or coarse-milestone SDE Plan of
    Work, or child-local architecture and invariants substantial enough to
    belong in their own document rather than crowding the composite. Goes through doperpowers:execspec for a
    concise child Architecture & Acceptance Spec
    ([../execspec/references/living-spec.md](../execspec/references/living-spec.md),
    "A child spec"). Legacy `plan` children route as `spec` (reusing their
    existing execution document as-is if already written).
  - **`spike`:** deliverable is committed findings with promote-or-discard
    verdict under `docs/doperpowers/ledgers/`, never a merge.
  - **`decomposing`:** runs this skill when the child nears dispatch.

Apply the same cost-of-reversal filter as living-spec.md to the composite's
Design section:

- **Binding** — what only the joint view could settle: purpose, acceptance,
  edges, cross-child contracts, and irreversible shared design decisions
  (marked `[binding — <joint-view reason>]`). A child never overrides a
  binding commitment: one its work contradicts stands until this composite's
  writer rules.
- **Advisory (default)** — the parent's full-picture thinking on matters local
  to one child: the reasoning the design session produced about its approach,
  and notes on non-obvious choices or pitfalls. Capture is not commitment: a
  parent that withholds this to "let the child figure it out" throws away
  thinking that was only possible with everything on the table. Children may
  revise or drop advisory notes freely on contact with the code without
  waiting for approval or reconciliation — flag what was replaced or dropped
  and why in one line to the composite's writer and in the child's closing
  artifact — PR body, spike findings, or nested composite Outcomes
  (`Advisory overturned:`) — so stale advice is updated or deleted in place
  and later siblings do not build on disproven notes.
- **Omit** child-local implementation mechanics, helper shapes, error catalogs,
  and unit-test enumerations from the composite spec.

**One writer and upward revision:** this composite has one writer (the session
running this skill) so parallel siblings never collide editing one file. At
dispatch, the writer records the composite's current commit SHA in the child's
Tracking Map row (`Base SHA`); Recomposition's lineage check reads it from
there, and the child carries nothing. Children revise or drop advisory notes
freely without waiting for approval, flagging the change in one line
(`Advisory overturned:`) so the writer cleans up stale prose. Three binding
events travel back to the composite's writer and are marked in the child's
closing artifact (`Parent impact:`): a discovery that contradicts a binding commitment,
cross-child contract, or parent acceptance; a newly approved product or design
ruling from the child's residue grill; or a hazard or environment lesson that
siblings need before close and cannot read from the code. The writer judges
materiality, updates the composite in place (recording any open, not-yet-folded
child impact in the Tracking Map Notes until folded; escalating purpose or
material acceptance changes to your human partner; placing a sibling's lesson
in Risks & Mitigations), alerts affected in-flight children, and checks
whether any already-landed child needs a corrective follow-up. When multiple
parallel children extend one shared contract before landing, open one
interface ledger beside the composite — every added name with its owner and
consumers, the shared files, and the order they land in — reconciled before
the first executor starts and kept current as children land, so parallel
siblings code against one agreed contract.

## The Pipeline

Intake has two shapes: a **coupled goal** arrives as an approved design spec
from doperpowers:brainstorming and is extended in place with the roadmap
sections; an **uncoupled bundle** arrives undesigned and defines its children
here with thin or absent Design sections.

1. **Ground the goal** — read the code and repo state it touches; check for
   already-built or partially-built reality before assuming greenfield.
2. **Propose the cut** — pick structural seams, optional phasing by
   reversibility, or both; derive children with grains (`direct` by default),
   edges, and binding vs. advisory marks. For an uncoupled bundle, confirm the
   tentative cut before grilling each piece.
3. **Grill the residue** — batched frontier rounds on child boundaries,
   phasing/deferrals, cross-child contracts, and edges. Do not re-grill
   settled architectural decisions from brainstorming.
4. **Author the composite spec** — per
   [references/composite-spec-template.md](references/composite-spec-template.md),
   extending the approved design spec in place for coupled goals.
5. **Self-review, independent cut review, and human gate** — first
   self-review for contradictions, missing observable acceptance, or missing
   contract owners, and run the traceability check: every load-bearing
   statement in the Design is carried by a child's section or a contract a
   child owns. Each child builds only what its own section names, so a
   statement none carries is never built; Parent-Level Acceptance verifies the
   whole and builds nothing. Commit the spec as baseline, then — whenever the
   composite carries cross-child contracts, shared executable surfaces, or
   coupled children (execspec step 3 ran before this cut existed) — dispatch
   one focused independent review (`doperpowers:adversarial-reviewer`) scoped
   to the cut, child boundaries, dependency edges, cross-child contracts,
   traceability, and codebase accuracy (fold surviving findings in a commit,
   and run a short delta check if round 1 rewrote binding contracts or
   invariants; a trivial uncoupled bundle with no cross-child contracts needs
   only self-review). Then get your human partner's approval, recording the
   approved commit SHA in the Tracking Map (for an already-approved
   brainstorming design, their eyes are needed only on the cut, phasing, and
   contracts).
6. **Board (optional)** — register tickets (`task:tickets`) pointing at this
   composite path + child id for work that outlives sessions (especially
   deferred items).
7. **Dispatch and tend** — dispatch children by grain; update the Tracking Map
   as children land, and rewrite Design or Cross-Child Contracts only when a
   binding commitment or shared contract actually changes, a child flags an
   overturned advisory note to update or remove, or a landed child leaves a
   lesson its siblings need (Risks & Mitigations). When every required
   child has landed and every conditional one is settled, run Recomposition and write `Outcomes & Retrospective`.

## Common Mistakes

| Mistake | Fix |
|---|---|
| Running on a goal one agent can own | That's a leaf — define it in doperpowers:brainstorming and execute directly or via doperpowers:execspec. |
| A cut that yields one child | A gate misfire: either the goal is already a leaf, or the cut found no real seam. Back to the gate. |
| Cutting a coupled goal undesigned | The interaction surface is designable only with everything in view — doperpowers:brainstorming matures it first. Early routing is for uncoupled bundles. |
| Running on a raw ungrounded ideadump | Use doperpowers:organizing-sprints to ground testimony first. |
| Writing a standalone plan for every child | Most children fit `direct` (composite section + real code + quick residue check, with no chat-only briefs). Use `spec` when the child's remaining work meets `execspec`'s bar (handoff, multi-milestone/multi-session execution, or substantial child-local architecture). |
| Binding child-local means | Advisory is the default grade; binding requires a joint-view reason. Over-binding turns routine child discoveries into reconciliation churn. |
| Hardening mechanisms for later phases upfront | Use phasing by reversibility: keep additive later phases un-cut as one-paragraph intent until the core runs. |
| Withholding joint-view insight about a distant phase or a child's approach | Capture is not commitment: do not pre-cut or harden mechanisms, keep already-approved cross-phase invariants and partner taste binding in Design, and keep the reasoning the design session produced as advisory prose so it does not evaporate. What stays out is transcription of child-local mechanics. |
| Mirroring child implementation details into the composite | The code in git is the as-built record; update the composite only when a binding commitment, shared contract, or Tracking Map status changes, or a landed child leaves a lesson its siblings cannot read from the code. |
| Child quietly diverging from the parent | Binding contradictions, residue product rulings, and sibling hazards flow back to the composite's writer — never silent divergence. |
| Closing a parent by flipping statuses | Recomposition runs the lineage check and child-impact sweep, then verifies Parent-Level Acceptance across integration seams. |
| Materializing board tickets before approval | Batch board writes wait for your human partner's approval of the composite spec. |
