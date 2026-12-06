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
map below; its length follows its children and the joint design, not a single
spec's few pages. A composite's child can itself be a composite; decomposing yields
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
  runs as **one-paragraph intent** in later phases, beside whatever the design
  session already reasoned out about them, kept as advisory text. Fits greenfield or
  exploratory initiatives with major unknowns — do not spend design or review
  time hardening mechanisms for later phases before the core proves out.

## The Tree & The Frontier

- **Tree with typed edges:** every child has one parent (its reason to exist
  and flow-back address). Hoist a shared subgoal to the common ancestor as its
  own child. Dependencies are typed edges (`blocked-by`, `conditional-on`,
  `external:<condition>`), cross-branch allowed, acyclic.
- **No canonical level names, no new substrate:** Milestone, Epic, Phase,
  Sprint are project annotations only. The tree is the citation chain (each
  child's PR, spike findings, or child spec cites its composite path + child
  id), board edges, and the composite's Tracking Map — never a separate
  registry.
- **Root:** the project's standing purpose (CLAUDE.md's top-level goal or
  root spec).
- **Cut near the frontier:** divide one level per run, and cut a branch only
  as it nears execution. Distant branches carry the grain `decomposing` and
  a paragraph of intent — never pre-hardened internal mechanics that will go
  stale before the branch starts. The frontier governs commitment, not
  capture: design reasoning the joint view produced about a distant branch
  stays in the parent as advisory inheritance, at the depth it was produced —
  stale advisory text costs a rewrite, an uncaptured insight is unrecoverable.

## Recomposition

All children green does not close a parent. The parent declares its own
observable **Parent-Level Acceptance** at cut time — the state of the whole
unit, not the sum of child acceptances — and closing the parent verifies that
acceptance across integration seams before writing `Outcomes & Retrospective`.

When the last child lands, the session holding this composite issues the
verdict. A non-code parent closes on its verification evidence directly. A
code-bearing parent whose children share an executable surface, cross-child
invariants, or multi-repo contracts runs a whole-unit **Scale Review** (via
doperpowers:review-code over the explicit range from the commit before the
first child landed to the integrated head — since after children merge, the
default `main..HEAD` range holds none of them — or an explicit integration
review) whose defects become corrective children.

Before the verdict, run the lineage check: for each child, read what changed in
this composite's binding sections and contracts after that child landed or
closed (`git diff <the commit that recorded it landed in the Tracking Map> --
<composite>`: the child may have merged in another repository, and a spike
merges nowhere) against what the child delivered — incorporated, explicitly
irrelevant, or a corrective child. Nothing
else catches a child that landed before a contract it built against moved.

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
- **Grain:**
  - **`direct` (default — most children):** the executing agent (typically
    Opus) reads this composite's Design, its child section, and the live
    codebase, then runs a quick **residue check** against the code: this
    composite's writer resolves questions already answered by the approved
    composite or cross-child contracts, while any uncovered product, taste,
    or substantive design decision (even inside this child alone) goes to
    your human partner for approval before building. Build directly in an
    isolated workspace
    ([../subagent-driven-execution/isolated-workspace.md](../subagent-driven-execution/isolated-workspace.md)),
    using doperpowers:test-driven-development for testable logic, run the
    child's observable acceptance checks as written, and verify with
    doperpowers:review-code at PR time. No standalone plan file and no
    ledger file — the PR cites this composite path and child id and carries
    the validation evidence.
  - **`spec` (escalated):** reserved for genuinely huge, novel, or
    architecturally tricky children (e.g., where a frontier model settles
    internal architecture before close-frontier execution). Goes through
    doperpowers:execspec for a concise child Architecture & Acceptance Spec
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
  thinking that was only possible with everything on the table. Children may revise
  or drop advisory notes on contact with the code with no reconciliation
  ceremony — the code and PR carry what was built.
- **Omit** child-local implementation mechanics, helper shapes, error catalogs,
  and unit-test enumerations from the composite spec.

**One writer and upward revision:** this composite has one writer (the session
running this skill) so parallel siblings never collide editing one file. When
a child discovers something that contradicts a binding commitment, cross-child
contract, or parent acceptance, it notifies the composite's writer (and notes
it in its PR); the writer judges materiality, updates the composite in place
(escalating purpose or material acceptance changes to your human partner), and
alerts affected in-flight children. A lesson from a landed child that its
siblings need before the close and cannot read from the code, the writer adds
to Risks & Mitigations. When multiple parallel children extend one
shared contract before landing, keep one lightweight interface ledger beside
the composite so siblings code against one agreed contract.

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
5. **Self-review and human gate** — check for contradictions, missing
   observable acceptance, or missing contract owners, and run the traceability
   check: every load-bearing statement in the Design is carried by a child's
   section or a contract a child owns. Each child builds only what its own
   section names, so a statement none carries is never built; Parent-Level
   Acceptance verifies the whole and builds nothing. Commit
   the spec and get your human partner's approval (for an already-approved brainstorming design,
   their eyes are needed only on the cut, phasing, and contracts).
6. **Board (optional)** — register tickets (`task:tickets`) pointing at this
   composite path + child id for work that outlives sessions (especially
   deferred items).
7. **Dispatch and tend** — dispatch children by grain; update the Tracking Map
   as children land, and rewrite Design or Cross-Child Contracts only when a
   binding commitment or shared contract actually changes, or a landed child
   leaves a lesson its siblings need (Risks & Mitigations). When all required
   children land, run Recomposition and write `Outcomes & Retrospective`.

## Common Mistakes

| Mistake | Fix |
|---|---|
| Running on a goal one agent can own | That's a leaf — define it in doperpowers:brainstorming and execute directly or via doperpowers:execspec. |
| Running on a raw ungrounded ideadump | Use doperpowers:organizing-sprints to ground testimony first. |
| Writing a standalone plan for every child | Default is `direct` (composite section + real code + quick residue check). Use `spec` only for genuinely huge or architecturally novel children. |
| Hardening mechanisms for later phases upfront | Use phasing by reversibility: keep additive later phases to one paragraph of intent until the core runs. |
| Withholding design reasoning so the child can "figure it out" | Joint-view reasoning uncaptured is unrecoverable; keep it as advisory inheritance. What stays out is transcription of child-local mechanics. |
| Mirroring child implementation details into the composite | The code in git is the as-built record; update the composite only when a binding commitment, shared contract, or Tracking Map status changes, or a landed child leaves a lesson its siblings cannot read from the code. |
| Closing a parent by flipping statuses | Recomposition verifies Parent-Level Acceptance across integration seams. |
| Materializing board tickets before approval | Batch board writes wait for your human partner's approval of the composite spec. |
