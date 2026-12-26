# Composite Specs

A composite spec is a living spec
([../../execspec/references/living-spec.md](../../execspec/references/living-spec.md))
whose work is divided into children. Sections, order, and headings follow the
goal: use the patterns below where they help, combine or invent others, and
leave out what this goal does not need. Skipping unused headings never means
compressing away joint design reasoning, edge conditions, or acceptance
specificity.

## What downstream agents expect to find

A child is dispatched with only this file's path and its id, and Recomposition
checks the whole against it:

- **The whole:** Purpose (generalized for open-ended domains, with prior art
  cited as a conceptual baseline rather than a parity goal, per living-spec),
  Parent-Level Acceptance (for open-ended quality or generality claims, sampled
  per living-spec with part drawn at Recomposition), explicit scope boundaries
  (what is out of scope — frontier executors widen scope where the edge is not
  drawn — and any deferred items that may return, distinguished from permanent
  exclusions), and parent link if part of a larger tree.
- **Cross-child commitments:** shared decisions marked
  `[binding — <joint-view reason>]` (unmarked text is advisory, carrying the
  design reasoning the session produced) and contracts with id, owner, and
  exact shape where settled (otherwise naming the child or gate that settles
  it).
- **Each child, under a stable id (`C1`, `C2`):** carries every field below
  (if laid out as a compact table for many small similar children, carry these
  as columns):

  ```markdown
  ### C1: [Child name] — [grain: direct | spec | spike | decomposing]

  - **Purpose:** [one paragraph — general capability or architectural seam; see `decomposing` Child Routes]
  - **Acceptance:** [observable behavior showing Purpose was reached, with any named instance a sample; may declare named gates flagged required or conditional (stating when a conditional gate becomes evaluable and what failure triggers)]
  - **Edges:** [blocked-by: — | C_n | C_n.G_k (gate-level) | external:<condition>; conditional-on: C_n's gate outcome | external:<condition>; blocks: C_m]
  - **Contracts:** [Cross-Child Contracts it participates in, by id]
  - **Design inheritance:** [Design sections/decisions that bear on this child; omit if Design is absent]
  - **Required:** [required | conditional — state the condition; per-gate when a child declares multiple gates]
  - **Status:** [not-dispatched (dispatchable now | blocked-by C_n | waiting-external | deliberately late) | conditional | in-flight | landed | parked]
  ```

- **Verification & tracking (conventionally `Tracking Map`) + `Outcomes & Retrospective`:**
  default `doperpowers:review-code` rung for `direct` children (with
  exceptions), the approved baseline commit, and per-child dispatch `Base SHA`
  (or `pre-cut`) for Recomposition's lineage check:

  ```markdown
  > **Approved baseline commit:** `<sha7>`
  > **Default `direct` review rung:** `<low | medium | high | xhigh | max>` (exceptions noted per child)

  | Child | Grain | Base SHA | Artifact / PR | Status | Notes |
  |---|---|---|---|---|---|
  | C1 | direct | — | — | not-dispatched | — |
  ```

## Patterns

- **Children layout:** a section per child (distinct/nuanced children); one
  table (many small similar children); active core cut with later phases as
  one-paragraph intent; or grouped by seam/owner.
- **Ordering:** edges on each child alone; a short dependency map when the
  critical path is non-obvious; or intra-child gates (`C2.G1`) when siblings
  can overlap.
- **Shared design:** inline; a linked architecture spec (keep binding decisions
  in the composite so Recomposition's lineage check over this file's history
  sees changes); or a companion interface ledger when parallel children extend
  one contract.
- **Include when relevant:** grounding baseline, conditional children and
  triggers, open unknowns with resolving child/spike, sibling hazards/lessons,
  and contracts marked for promotion to the parent at close.
