---
name: execspec
description: Use at the start of long-horizon work to set down its goal, end state and roadmap, or to write, review and execute the living Architecture & Acceptance Spec for an approved design; also to revise either.
---

# Execspec — the spec and its execution

A living spec holds what must outlive any one session: the goal, the end state and how reaching it is observed, what is binding, and where the work stands. Its shape and what it binds are in [references/living-spec.md](references/living-spec.md). Two situations bring you here, told apart by whether the route to the end state is known:

- **The design is approved** (usually through doperpowers:brainstorming): write it as a concise Architecture & Acceptance Spec, review it at architectural altitude, and execute it, by the path below.
- **Long-horizon work is starting and its route is still open** — each step depends on what the last one finds, or the work will outlast this context or spread over several agents: write the spec with a roadmap, by "Long-horizon work" below.

## The path

1. Write the spec
2. Self-review
3. Architectural spec review
4. Execute

Most children of a composite spec execute directly from their composite section and the real codebase without entering this skill (doperpowers:decomposing). Only a child explicitly marked `spec` — genuinely large, novel, or architecturally tricky — comes here for a concise child Architecture & Acceptance Spec ([references/living-spec.md](references/living-spec.md), "A child spec"). Legacy `plan` children route here as `spec` (reusing their existing execution document as-is if already written).

## 1. Write the spec

Write the design to `docs/doperpowers/specs/YYYY-MM-DD-<topic>-design.md` in the shape [references/living-spec.md](references/living-spec.md) gives, and commit it as approved before any review alters it: that commit is the baseline every later change is read against.

Apply the cost-of-reversal filter to everything you write:

- **Bind:** root purpose, taste and non-negotiables, explicit scope boundaries (what this work does not touch), irreversible architectural choices, cross-boundary contracts (schemas, wire formats, trust boundaries, public APIs, shared seams), and observable acceptance — each decision with its *why* (and a seriously weighed alternative in a clause where helpful).
- **Optional short advisory notes:** include non-obvious architectural direction or codebase pitfalls only when an executing model reading the real codebase would otherwise make a costly, hard-to-reverse mistake or lose significant time. Label them explicitly provisional.
- **Keep, as advisory, the design reasoning the session produced:** what brainstorming actually reasoned out about a later phase, a part's approach, or a weighed alternative goes in at the length it was produced, even where it is neither binding nor a trap — the spec is the only durable memory this work has, and an uncaptured insight is silently gone where a stale written one is detectably wrong and gets revised.
- **Omit transcription:** internal helper signatures, file-by-file change lists, step-by-step instructions, internal error catalogs, unit-test enumerations, and fine milestone slices. An executing frontier model compiles design into code better against the live codebase than a spec can transcribe blind.

Name the verification call in the acceptance section so every reader sees the same bar: default is **one** focused architectural spec review (step 3) plus the `doperpowers:review-code` rung the finished branch gets at PR time. A `doperpowers:critique` debate belongs to brainstorming's presentation and runs when the design is novel or the cost of being wrong is high.

Most specs need no phase split at all. Add optional coarse phases only when an irreversible foundation needs a `doperpowers:review-code` checkpoint (or its own landing) before downstream work builds on it, or when disjoint parallel seams are worth naming up front. Work too large for one accountable track goes to doperpowers:decomposing.

## 2. Self-review

Reread the spec with fresh eyes: contradictions, ambiguous binding commitments, missing observable acceptance or current state, and unresolved `TBD`s on binding product or architectural calls. Check traceability: every load-bearing declaration or invariant in the design prose must have a concrete counterpart in Acceptance, contracts, or (when present) phases — an orphaned binding declaration is a defect. Reversible local implementation details left open are intentional, not placeholders. Fix what you find inline and move on.

## 3. Architectural spec review

Report the committed spec path, then dispatch **one** focused independent spec review, routed by center of gravity: a technical or invariant-heavy spec goes to `doperpowers:adversarial-reviewer` with the spec path and its purpose; a design-heavy or still-open spec goes to a general-purpose subagent (`model: opus`) with brief context and the spec path.

Scope the brief strictly to **binding commitments, invariants, failure modes, security/data-loss/concurrency hazards, cross-boundary contracts, acceptance-to-purpose coverage (for a broad claim, whether the samples and the rule for choosing them are credible evidence, not whether they exhaust it), codebase accuracy, and (where the spec phases work) phase seams and invalid intermediate states** — never omitted local implementation details or reversible mechanisms. Do not run a separate buildability review loop on execution sections.

Evaluate the findings rather than accepting them wholesale, fold what survives in a commit stating what moved and why, and stop after one pass unless a finding forces a real architectural redesign. Escalate to your human partner only exceptions — an uncovered product or taste fork, a finding that contradicts approved design, or an unresolvable blocker.

When you are executing in this session, the review may run while you start building so you can absorb findings as they land; when handing off to a separate executor, fold findings before handoff.

## 4. Execute

Execute in an isolated workspace ([references/isolated-workspace.md](references/isolated-workspace.md)). Choose the execution seat by how coupled the build is to design discovery, not by model tier alone:

- **Direct in this session (default for well-scoped, empirical, or architecture-coupled work):** when compiler, test, or hardware feedback may reshape the design as you build — or when this session is already the right model for the work — implement continuously without stopping for next steps, using doperpowers:test-driven-development for testable logic and committing cleanly as increments land. Fan out opportunistic parallel workers (`Agent`) on file-disjoint helpers, harnesses, or fix waves when useful, and run an inline `doperpowers:review-code` checkpoint on an explicit `BASE..HEAD` range if an irreversible foundation should be audited before downstream work builds on it. Before final review, run build-verifiable acceptance checks as written (in addition to the test suite), verify review-, CI-, or deployment-dependent items at their stated stage, and note any check the environment cannot run. Run whole-branch review through doperpowers:review-code at the named rung — passing the spec path and its approved baseline commit in the brief for single-reviewer rungs (`low`/`medium`/`high`), or when the rung is the panel (`xhigh`/`max`, which takes no brief), reading `git diff --word-diff <approved commit> <head> -- <spec>` yourself beside its findings for any reduced acceptance or changed binding commitment — fix qualifying findings, write `## Outcomes & Retrospective`, and integrate per [references/isolated-workspace.md](references/isolated-workspace.md).
- **Hand off to `doperpowers:plan-executor` (for settled tracks or parallel orchestration):** when the architecture is settled and you want an autonomous track owner in its own context — offloading heavy implementation so a frontier design session stays clean, or driving multiple parallel child tracks under one orchestrator — dispatch one `doperpowers:plan-executor` briefed with the spec path, its approved baseline commit, the branch, and a report file path under the spec's directory. It runs at its pin (`opus/high`) unless your human partner overrides the model. Inside the track, `doperpowers:plan-executor` builds directly and delegates bounded sub-phases (for context shielding) or parallel disjoint worktrees as needed, gates intermediate foundations with `doperpowers:review-code`, runs build-verifiable acceptance checks before final review (and stage-dependent items at their stage), runs whole-branch `doperpowers:review-code` (carrying the spec and approved baseline commit into the brief, or reading the spec's word-diff itself when it runs the panel), writes `Outcomes & Retrospective`, and opens the PR.

While `doperpowers:plan-executor` runs, it returns on completion with the PR URL or on a `BLOCKED` naming the spec text at issue (resolve or escalate to your human partner, then continue it via MessageAgent or SendMessage). It also messages you without stopping when it needs a design check, an input, or a surprise other work depends on; reply via MessageAgent (or SendMessage) when you have a correction or answer (it reads no reply as proceed). Before merging, check `git diff --word-diff <approved commit> -- <spec>` for any reduced acceptance or changed binding decision, and draw and judge any acceptance sample the spec left until the work was built. Any residue in its return that deserves follow-up work goes on the repository's ticket board (`task:tickets`).

A coupled goal that fails doperpowers:decomposing's gate goes to that skill after step 3 instead of executing: it extends this same spec with the roadmap sections.

## Long-horizon work

Write the spec early, before the goal and the reasons behind the plan live only in a conversation, in the form [references/living-spec.md](references/living-spec.md) gives under "When the route is open". doperpowers:brainstorming comes first only when the goal itself is unclear or a product, taste or substantive design decision needs your human partner's approval.

Tell your human partner the goal and end state as you understand them, with the spec's path; those are theirs to correct. The roadmap is yours to revise as the work teaches. When the work is already authorized, start on it while they read. The architectural review of step 3 applies once the spec binds architecture; a roadmap alone does not need it.

Then work from the roadmap. Build a well-scoped item directly, in an isolated workspace and with the branch review step 4 describes (the roadmap itself stays open), and give one whose design is settled but warrants its own spec, or its own children (doperpowers:decomposing), that document, linked from the roadmap. When an attempt finishes, take the next one that bears on the end state: the work is done when the end state is reached, not when the current assignments run out. When the roadmap holds more standing parallel work than one agent can own, organize a team ([references/orchestrating-teams.md](references/orchestrating-teams.md)).

## Revising a spec

The code in git is the as-built record for implementation details. Update the spec only as [references/living-spec.md](references/living-spec.md), "Keeping the spec current", says: when something it binds changes or later work depends on a fact the code does not show, never to mirror the code. Rewrite touched sections in place so the spec states the design as it stands, and commit the change apart from code with who ruled and what changed in the commit message. A change to a product, taste, or substantive design decision your human partner approved goes back to them first.
