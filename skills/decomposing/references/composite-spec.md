# Composite Specs

A composite spec is a living spec
([../../execspec/references/living-spec.md](../../execspec/references/living-spec.md))
whose work is divided into children. This file says what the people and agents
who use one must be able to find in it, then offers patterns for laying it
out. Sections, order and headings follow the goal: use a pattern where it
helps, combine or invent others, and leave out what this goal has no need of.
An empty or dutiful section costs every child that reads the document.

## What must be findable

A child is dispatched with this document's path and its id, usually with no
document of its own, and Recomposition later checks the whole against it. So,
in whatever form:

- **The whole:** the purpose, and an observable acceptance for the unit
  itself rather than the sum of its children's. Where it claims quality or
  generality over an open-ended range, the evidence is a sample (living-spec,
  "What every spec answers"), part of it drawn at Recomposition so that no
  child was built against it. If it is part of a larger tree, its parent's path and child id.
- **Each child, under a stable id** (`C1`, `C2`) that PRs and other documents
  cite: what decomposing's Child Routes section fixes for it (purpose,
  acceptance, edges, contracts, inherited design, grain), and whether the
  unit can close without it.
- **What binds more than one child:** shared decisions marked
  `[binding — <joint-view reason>]`, and contracts with an id and an owner.
  State the exact shape where it is settled; otherwise name the child that
  will settle it. Unmarked text is advisory.
- **How children are verified:** the `doperpowers:review-code` rung a child's
  branch gets, a default with any exceptions. A `direct` child has no other
  document to name it.
- **Where each child stands:** not started and what it waits for, in flight,
  landed, or parked; the composite's commit when it was dispatched
  (`Base SHA`, or `pre-cut` if it landed before the composite existed), which
  the lineage check reads; and its PR or findings. The approved baseline
  commit sits with these. By convention this is the `Tracking Map`.
- **The close:** `Outcomes & Retrospective`, pending until Recomposition.

## Patterns

**Laying out the children**

- *A section per child:* children that differ in kind or carry real joint
  reasoning each.
- *One table:* many small, similar children, a line or two each.
- *Core first, the rest as intent:* the active phase cut into children, later
  phases a paragraph each until the core proves out.
- *Grouped by seam or by owner:* several tracks running in parallel, each
  group with the contracts it shares.

**Showing order**

- *Edges on each child* are enough when few exist.
- *A short dependency map* when the critical path or the parallel sets are
  not obvious from the edges.
- *Gates inside a child* (`C2.G1`) when a sibling can start on part of its
  result.

**Holding shared design**

- *Inline*, when the joint design is what the children need to read together.
- *A linked architecture spec*, when it is long and most children need only
  part of it: each child names the parts it inherits. Binding decisions stay
  in the composite, since the lineage check reads only this file's history;
  the link carries their reasoning and the advisory design.
- *An interface ledger beside the composite*, when parallel children extend
  one contract before landing.

**Worth a place when they exist**

- The measured starting state an acceptance is relative to.
- Conditional children, with the condition and what its failure triggers.
- Named unknowns, each with the spike or child that resolves it.
- Hazards and lessons siblings need before the unit closes.
- What is deferred and may return, and what is out of scope.
- Contracts meant to outlive the unit, marked to move to the parent at close.
