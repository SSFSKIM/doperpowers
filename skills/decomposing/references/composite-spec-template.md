# [Goal Name] (YYYY-MM-DD)

> **Parent:** [path + child id, or "root — the project's standing purpose" citing CLAUDE.md / root spec].
> **Level name:** [optional project annotation — "Phase 1", "Milestone 5"; delete if unused].
> **Consumes:** [optional existing upstream artifacts; delete if none].
> Children dispatch by grain (`direct` by default: composite section + live code + quick residue check; `spec` only for genuinely large or architecturally novel children). Each child's PR, spike findings, or child spec cites this document (`<path> — <child id>`). For a coupled goal this is doperpowers:brainstorming's approved design spec extended in place.

## Purpose

[User-visible outcome this unit buys, in the project's terms.]

## Parent-Level Acceptance

[Observable end-to-end state that closes this unit AS A WHOLE — not the sum of child acceptances.]

## Grounding Baseline *(optional — delete if not measured)*

[Measured starting state the acceptances are relative to.]

## Design *(thin or absent for an uncoupled bundle)*

[Core architecture, shared models, trust/failure invariants, and cross-boundary seams at architectural altitude — omit child-local implementation mechanics. Mark **[binding — <joint-view reason>]** on commitments only the joint view could settle; everything unmarked is advisory, and carries the reasoning the design session produced about a child's approach or a later phase at the length it was produced. Name empirical unknowns explicitly and assign each to the spike or child that resolves it.]

## Children

*(When phasing by reversibility fits, group into the active core phase and keep additive later phases as one-paragraph `decomposing` children — do not pre-specify later-phase mechanics; what the design session already reasoned out about them stays in Design, as advisory.)*

### C1: [Child name] — [grain: direct | spec | spike | decomposing]

- **Purpose:** [one paragraph — the child's reason to exist]
- **Acceptance:** [observable behavior that closes the child]
- **Edges:** [blocked-by: — | C_n | external:<condition>; conditional-on: …; blocks: C_m]
- **Contracts:** [Cross-Child Contracts it participates in, by id]
- **Design inheritance:** [Design sections/decisions that bear on this child; delete if Design is absent]
- **Required:** [required | conditional — state the condition]
- **Status:** [not-dispatched (dispatchable now | blocked-by C_n | waiting-external) | in-flight | landed | parked]

### C2: …

## Cross-Child Contracts

[X1, X2, … — shared interfaces, invariants, or ordering rules two or more children must agree on, with owner and exact shapes where already settled.]

## Ordering & Dependency Map

[Which children run in parallel, which sequence is forced, and why.]

## Verification

[Architectural review of this composite, whole-branch `doperpowers:review-code` rungs for children, and what verifies Recomposition.]

## Risks & Mitigations *(optional — delete if none)*

[Unit-level failure modes and their mitigations: those foreseen at the cut, and a lesson from a landed child that its siblings need before the close.]

## Deferred / Out of Scope

- **Deferred (may return):** [named reservations for later cuts; optionally linked to board tickets]
- **Out of scope:** [standing exclusions; cross-reference invariant id if applicable]

## Tracking Map

> **Approved baseline commit:** `<sha7>`

| Child | Grain | Artifact / PR | Status | Notes |
|---|---|---|---|---|
| C1 | direct | — | not-dispatched | — |

## Outcomes & Retrospective

Pending — written after Recomposition verifies Parent-Level Acceptance.
