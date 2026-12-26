---
name: decomposing
description: Use when a goal is too big for one agent to own as one unit and must become child goals (a roadmap of known parts), or when tending a live goal tree as children land.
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
[references/composite-spec.md](references/composite-spec.md) —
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
  means one accountable context (an executing session or a
  `doperpowers:plan-executor` track owner, delegating bounded work in parallel
  or for context shielding as needed). Fails ⇒ divide into children.

A goal that passes the gate is a LEAF whatever its size — big-but-coherent
work that one Opus-class context can carry cleanly is one leaf, not a
composite. Depth is an output of the gate, never a target, and is asymmetric
by nature. A cut that yields only one child is a gate misfire: either the goal
is already a leaf, or no real seam was found.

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
  additive later capabilities un-cut as **one-paragraph intent** until the core
  proves out (approved cross-phase invariants stay binding in Design; tentative
  ideas stay advisory prose).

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
  that will go stale before the branch starts. Defer the cut, not already-approved
  initiative-wide commitments (those stay binding in Design).

## Recomposition

All children green does not close a parent. The parent declares its own
observable **Parent-Level Acceptance** at cut time — the state of the whole
unit, not the sum of child acceptances — and closing the parent verifies that
acceptance across integration seams before writing `Outcomes & Retrospective`.

When every required child has landed and every conditional one is settled
(landed, or its condition resolved as not triggered), the session holding this
composite runs a **lineage check** first: for each dispatched child, read every
revision of this composite since the commit its Tracking Map row records
(`git log -p <Base SHA>.. -- <composite>`) against what that child built —
each binding or contract revision that landed after dispatch is accounted for
as incorporated, explicitly irrelevant, or a corrective child, since nothing
else catches a child built against a contract that moved after its dispatch.
A child whose row records no dispatch commit — it landed before the composite
existed (`pre-cut`), or was dispatched before this column was kept — is
checked by its cited artifact directly against the final applicable contracts
and acceptance. Then issue the verdict. A non-code parent closes on its verification evidence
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
- **Purpose** — one paragraph, the general capability or architectural seam
  this child owns (never a sample demo or prior-art parity list; see
  `living-spec.md`);
- **Acceptance** — observable behavior that shows the child's Purpose was
  reached; an instance named here is a sample of it;
- **Edges** — what blocks it, what it blocks;
- **Contracts** — Cross-Child Contracts it participates in, by id;
- **Design inheritance** — which parent Design sections/decisions bear on it;
- **Grain:**
  - **`direct` (default — most children):** the executing agent (typically
    Opus) reads this composite's Design, its child section, and the live
    codebase, then runs a quick **residue check** against the code: read
    questions the approved composite already answers from it rather than
    re-asking; resolve ambiguities in cross-child contracts directly with
    affected peers (or the orchestrator when unit-wide); and grill, present as residue only, and get your
    human partner's approval on any uncovered product, taste, or substantive
    design decision (even inside this child alone) before building. Build
    directly in an isolated workspace
    ([../execspec/references/isolated-workspace.md](../execspec/references/isolated-workspace.md)),
    using doperpowers:test-driven-development for testable logic, run the
    child's observable acceptance checks as written, and verify with
    doperpowers:review-code at PR time: pass this composite path and child id
    in the review brief for single-reviewer rungs (`low`/`medium`/`high`), or
    — when the rung is the panel (`xhigh`/`max`), which takes no brief —
    run it as doperpowers:review-code says for your seat and verify the
    branch against the child's binding contracts and acceptance beside its
    result; a subagent the relay refuses hands the pinned range, composite
    path and child id up, for the session that runs the panel to verify.
    No standalone
    plan file and no ledger file — the PR cites this composite path and child
    id and carries the validation evidence.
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
  (marked `[binding — <joint-view reason>]`). A child never silently overrides
  a binding commitment: when its work contradicts one, coordinate with
  affected peers (escalating changes to purpose, material acceptance, or
  approved product, taste, or substantive design decisions to your human
  partner) and update the composite on the base branch so every
  sibling sees the change.
- **Advisory (default)** — the parent's full-picture thinking on matters local
  to one child: the reasoning the design session produced about its approach,
  and notes on non-obvious choices or pitfalls. Capture is not commitment: a
  parent that withholds this to "let the child figure it out" throws away
  thinking that was only possible with everything on the table. Children may revise
  or drop advisory notes on contact with the code with no reconciliation
  ceremony — the code and PR carry what was built.
- **Omit** child-local implementation mechanics, helper shapes, error catalogs,
  and unit-test enumerations from the composite spec.

**Peer coordination and composite updates:** do not edit the shared composite
inside parallel child feature PRs — parallel branches editing one file cause
merge conflicts and overwrite sibling updates. Updates to the composite
(Tracking Map rows, contract revisions, sibling lessons) land on the base
branch cleanly, by whichever peer settled the change or the orchestrator. At
dispatch, record the composite's current commit SHA in the child's Tracking
Map row (`Base SHA`); Recomposition's lineage check reads it from there, and
the child carries nothing. Children revise advisory notes freely without
reconciliation ceremony. Three things trigger a composite update (and are
noted in the PR): a discovery that contradicts a binding commitment,
cross-child contract, or parent acceptance; a newly approved product or design
ruling from a child's residue grill; or a hazard or environment lesson that
siblings need before close and cannot read from the code. Coordinate those
directly with affected peers (escalating changes to purpose, material
acceptance, or approved product, taste, or substantive design decisions to
your human partner), update the composite in place on
the base branch (a sibling's lesson goes into Risks & Mitigations), notify
affected in-flight children, and check whether any already-landed child needs
a corrective follow-up. When multiple parallel children extend one shared
contract before landing, keep one lightweight interface ledger beside the
composite so siblings code against one agreed contract.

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
   [references/composite-spec.md](references/composite-spec.md),
   extending the approved design spec in place for coupled goals.
5. **Self-review and human gate** — check for contradictions, missing
   observable acceptance, missing contract owners, or missing mechanical fields
   (Approved baseline commit, Tracking Map `Base SHA` column, default `direct`
   `doperpowers:review-code` rung, `Required` flags), and run the traceability
   check: every capability the Purpose needs and every load-bearing statement
   in the Design is carried by a child's section or a contract a child owns.
   Cut from those, not from the parent's demonstrations or a prior-art tool's
   feature list: children that each build toward the same few examples — or
   mirror another tool's layout — leave the rest of the purpose unbuilt or
   inherit that tool's ceilings. Each child builds only what its own
   section names, so a statement none carries is never built; Parent-Level
   Acceptance verifies the whole and builds nothing. Commit the spec and get
   your human partner's approval, recording the approved commit SHA in the
   Tracking Map (for an already-approved brainstorming design, their eyes are
   needed only on the cut, phasing, and contracts).
6. **Board (optional)** — register tickets (`task:tickets`) pointing at this
   composite path + child id for work that outlives sessions (especially
   deferred items).
7. **Dispatch and tend** — dispatch children by grain (bounded
   single-track children run as subagents or `plan-executor`; give substantial
   multi-track or long-horizon children, such as `decomposing` subsystems, a
   persistent peer thread via `SpawnThread` against their contracts and
   acceptance, and retire finished tracks with `StopThread` `mode: "retire"`);
   update the Tracking Map as children land; and rewrite Design or Cross-Child Contracts only when a
   binding commitment or shared contract actually changes, or a landed child
   leaves a lesson its siblings need (Risks & Mitigations). When every required
   child has landed and every conditional one is settled, run Recomposition and write `Outcomes & Retrospective`.
