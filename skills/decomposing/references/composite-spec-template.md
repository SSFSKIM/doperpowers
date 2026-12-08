# [Goal Name] (YYYY-MM-DD)

> **Parent:** [path + child id, or "root — the project's standing purpose" citing CLAUDE.md / root spec].
> **Level name:** [optional project annotation — "Phase 1", "Milestone 5"; delete if unused].
> **Consumes:** [optional existing upstream artifacts; delete if none — an artifact of this unit's own that participates in its contracts or edges is a CHILD (possibly already landed, cited backward from its child section and Tracking Map with `Base SHA: pre-cut`), not a Consumes entry; another tree's deliverable stays an `external:` edge].
> Children dispatch by grain (`direct` when the child's section + live code give clear enough goal, scope, and guidance — most children, no chat-only briefs; `spec` when the child benefits from its own contemplated architecture planning or meets `execspec`'s bar for a durable document). The composite's writer records the composite's commit in the Tracking Map (`Base SHA`) when it dispatches a child; each child's PR, spike findings, or child spec cites this document (`<path> — <child id>`). For a coupled goal this is doperpowers:brainstorming's approved design spec extended in place.

## Purpose

[User-visible outcome this unit buys, in the project's terms.]

## Parent-Level Acceptance

[Observable end-to-end state that closes this unit AS A WHOLE — not the sum of child acceptances. May include disjunctions over child gates ("gate G2 passes OR the conditional spike's findings are recorded"); children's Required fields carry each side.]

## Grounding Baseline *(optional — delete if not measured)*

[Measured starting state the acceptances are relative to.]

## Design *(thin or absent for an uncoupled bundle)*

[Core architecture, shared models, trust/failure invariants, and cross-boundary seams at architectural altitude — omit child-local implementation mechanics. Mark **[binding — <joint-view reason>]** on commitments only the joint view could settle; everything unmarked is advisory, and carries the reasoning the design session produced about a child's approach or a later phase at the length it was produced (children may revise or drop advisory notes freely and flag the change in one line so stale notes are cleaned up). Name empirical unknowns explicitly and assign each to the spike or child that resolves it.]

## Children

*(When phasing by reversibility fits, group into the active core phase and keep additive later phases un-cut as one-paragraph `decomposing` children — keep already-approved cross-phase invariants and partner taste binding in Design, and keep tentative joint-view insights as advisory notes rather than pre-specifying later-phase mechanics.)*

### C1: [Child name] — [grain: direct | spec | spike | decomposing]

- **Purpose:** [one paragraph — the child's reason to exist]
- **Acceptance:** [observable behavior that closes the child; a child may declare multiple named gates flagged required or conditional (stating when a conditional gate becomes evaluable and what failure triggers)]
- **Edges:** [blocked-by: — | C_n | C_n.G_k (gate-level) | external:<condition> (start-time gate — child still runs); conditional-on: C_n's gate outcome | external:<condition> (whether it runs is contingent); blocks: C_m]
- **Contracts:** [Cross-Child Contracts it participates in, by id]
- **Design inheritance:** [Design sections/decisions that bear on this child; delete if Design is absent]
- **Required:** [required | conditional — state the condition; per-gate when a child declares multiple gates]
- **Status:** [not-dispatched (dispatchable now | blocked-by C_n | waiting-external | deliberately late — see Ordering) | conditional | in-flight | landed | parked]

### C2: …

## Cross-Child Contracts

[X1, X2, … — shared interfaces, invariants, or ordering rules two or more children must agree on. Land AUTHORITY here (who owns the contract and whom it binds); exact shapes are stated where settled or delegated to the owner child (name the owner and delivering gate) so mechanics are not pre-written blind. Mark any contract or clause written to outlive this unit for promotion to parent/root canon at close.]

## Ordering & Dependency Map

[Which children run in parallel, which sequence is forced, and why.]

## Verification

[Independent review of this composite's cut, edges, and cross-child contracts (plus short delta check if round 1 rewrites binding contracts), whole-branch `doperpowers:review-code` rungs for children, and what verifies Recomposition.]

## Risks & Mitigations *(optional — delete if none)*

[Unit-level failure modes and mitigations foreseen at cut time, plus hazards or environment lessons from landed children that siblings need before close.]

## Deferred / Out of Scope

- **Deferred (may return):** [named reservations for later cuts; optionally linked to board tickets]
- **Out of scope:** [standing exclusions; cross-reference invariant id if applicable]

## Tracking Map

> **Approved baseline commit:** `<sha7>`

| Child | Grain | Base SHA | Artifact / PR | Status | Notes |
|---|---|---|---|---|---|
| C1 | direct | — | — | not-dispatched | *(residue, multi-PR state, or open child impacts until folded)* |

## Outcomes & Retrospective

Pending — written after Recomposition verifies Parent-Level Acceptance.
