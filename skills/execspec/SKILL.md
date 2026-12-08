---
name: execspec
description: Use to write, review, and execute the living Architecture & Acceptance Spec for a design your human partner approved through doperpowers:brainstorming, or to revise an existing spec.
---

# Execspec — the spec and its execution

You arrive with an approved design: doperpowers:brainstorming explored the purpose, grilled the initiative, and presented the design your human partner approved. This skill turns it into a concise Architecture & Acceptance Spec, reviews it at architectural altitude, and executes it. The document's shape and what it binds are in [references/living-spec.md](references/living-spec.md).

## The path

1. Write the spec
2. Self-review
3. Architectural spec review
4. Execute

Most children of a composite spec execute directly from their composite section and the real codebase without entering this skill (doperpowers:decomposing). A child marked `spec` — whose remaining work benefits from its own contemplated architecture planning or meets this skill's bar for a durable document (a design-to-execution handoff, multi-milestone or multi-session execution, or child-local architecture and invariants substantial enough not to crowd the composite) — comes here for a concise child Architecture & Acceptance Spec ([references/living-spec.md](references/living-spec.md), "A child spec"). Legacy `plan` children route here as `spec` (reusing their existing execution document as-is if already written).

## 1. Write the spec

Write the design to `docs/doperpowers/specs/YYYY-MM-DD-<topic>-design.md` in the shape [references/living-spec.md](references/living-spec.md) gives, and commit it as approved before any review alters it: that commit is the baseline every later change is read against.

Apply the cost-of-reversal filter to everything you write:

- **Bind:** root purpose, taste and non-negotiables, explicit scope boundaries (what this work does not touch), irreversible architectural choices, cross-boundary contracts (schemas, wire formats, trust boundaries, public APIs, shared seams), and observable acceptance — each decision with its *why* (and a seriously weighed alternative in a clause where helpful).
- **Optional short advisory notes:** include non-obvious architectural direction or codebase pitfalls only when an executing model reading the real codebase would otherwise make a costly, hard-to-reverse mistake or lose significant time. Label them explicitly provisional.
- **Keep, as advisory, the design reasoning the session produced:** what brainstorming actually reasoned out about a later phase, a part's approach, or a weighed alternative goes in at the length it was produced, even where it is neither binding nor a trap — the spec is the only durable memory this work has, and an uncaptured insight is silently gone where a stale written one is detectably wrong and gets revised.
- **Omit transcription:** internal helper signatures, file-by-file change lists, step-by-step instructions, internal error catalogs, unit-test enumerations, and fine milestone slices. An executing frontier model compiles design into code better against the live codebase than a spec can transcribe blind.

Name the verification call in the acceptance section so every reader sees the same bar: default is **one** focused architectural spec review (step 3) plus the `doperpowers:review-code` rung the finished branch gets at PR time. A `doperpowers:critique` debate belongs to brainstorming's presentation and runs when the design is novel or the cost of being wrong is high.

Choose the execution mode from the work's shape: one agent handles most specs continuously (including across 1–3 compactions — compaction alone is not a reason to split), while a `## Plan of Work` with coarse milestones (`### M1 — <title>`, as many as the seams earn, with no fixed count cap) fits genuinely big or foundational work where auditing an irreversible foundation before downstream increments build on it, separating distinct subsystems or verification strategies, or spanning more than one continuous agent reliably owns justifies each boundary's fresh orientation and frontier review.

## 2. Self-review

Reread the spec with fresh eyes: contradictions, ambiguous binding commitments, missing observable acceptance, Progress and Outcomes present, and unresolved `TBD`s on binding product or architectural calls. Check traceability: every load-bearing declaration or invariant in the design prose must have a concrete counterpart in Acceptance, contracts, or (when present) milestones — an orphaned binding declaration is a defect. Reversible local implementation details left open are intentional, not placeholders. Fix what you find inline and move on.

## 3. Architectural spec review

Report the committed spec path, then dispatch **one** focused independent spec review, routed by center of gravity: a technical or invariant-heavy spec goes to `doperpowers:adversarial-reviewer` with the spec path and its purpose; a design-heavy or still-open spec goes to a general-purpose subagent (`model: fable`) with brief context and the spec path.

Scope the brief strictly to **binding commitments, invariants, failure modes, security/data-loss/concurrency hazards, cross-boundary contracts, acceptance-to-purpose coverage, codebase accuracy, and (where the spec has a Plan of Work) milestone seams and invalid intermediate states** — never omitted local implementation details or reversible mechanisms. Do not run a separate buildability review loop on execution sections.

Evaluate the findings rather than accepting them wholesale and fold what survives in a commit stating what moved and why. Stop after one pass when the fixes are local; run a short delta check on the changed sections whenever round 1 rewrote binding contracts, invariants, or architecture (stopping once no actionable defect remains; reopen only if a fix alters another binding commitment). Escalate to your human partner only exceptions — an uncovered product or taste fork, a finding that contradicts approved design, or an unresolvable blocker.

When you are executing in this session, the review may run while you start building so you can absorb findings as they land; when handing off to a separate executor, fold findings before handoff.

## 4. Execute

Execute in an isolated workspace ([../subagent-driven-execution/isolated-workspace.md](../subagent-driven-execution/isolated-workspace.md)).

Choose between the two execution modes from whether the spec defines a `## Plan of Work`:

- **Single-agent continuous execution (no `## Plan of Work` — fits most specs):**
  - If this session is executing the work directly (e.g., an Opus session or straightforward build), implement continuously without stopping for next steps, using doperpowers:test-driven-development for testable logic and committing cleanly as increments land. Run build-verifiable acceptance checks as written (in addition to the test suite) before review, verify review-, CI-, or deployment-dependent items at their stated stage, and note any check the environment cannot run. Run whole-branch review through doperpowers:review-code at the named rung (brief naming the spec and its approved commit), fix qualifying findings, write `## Outcomes & Retrospective`, and integrate per isolated-workspace.md.
  - If this is a frontier design session (`fable`) handing execution off so close-frontier models build while this context stays the design session, dispatch one `doperpowers:plan-executor` subagent (`opus/high`) **in the background** (background dispatch is required so `mcp__doperpowers__workflow` can run `xhigh`/`max` panels through the main session without deadlocking), briefed with the spec path, its approved baseline commit, the branch, and a report file path under the spec's directory. Without a `## Plan of Work` milestone split, `doperpowers:plan-executor` builds the spec continuously (across compactions if needed), runs build-verifiable acceptance checks before review (and stage-dependent items at their stage), runs whole-branch `doperpowers:review-code` (directly via `mcp__doperpowers__workflow` on `xhigh`/`max`, passing `repo` in a worktree, or with the spec and approved baseline commit in the brief on single-reviewer rungs), writes `Outcomes & Retrospective`, and opens the PR.
- **Coarse-milestone execution (when the spec defines a `## Plan of Work`):** dispatch `doperpowers:plan-executor` **in the background** at its pin (`opus/high`, leaving `task-executor` at `opus/high` and `task-reviewer` at `sol/xhigh` unless your human partner says otherwise), passing the spec path, its approved baseline commit, the branch, and the report file path. It runs doperpowers:subagent-driven-execution in its own context.

While `doperpowers:plan-executor` runs, it returns on completion with the PR URL, on a `PENDING_PANEL` handoff if `mcp__doperpowers__workflow` was unavailable or refused in a foreground chain (run the panel against the `repo` and pinned commits it names if this session has native `Workflow`, forward the handoff up if this session is itself a subagent, or resolve it as `BLOCKED` if the top-level session lacks `Workflow`, then resume `plan-executor` via SendMessage with the result), or on a `BLOCKED` naming the spec text at issue (resolve or escalate to your human partner, then continue it via SendMessage). It also messages you without stopping when it needs a design check, an input, or a surprise other work depends on; reply via SendMessage when you have a correction or answer (it reads no reply as proceed). Before merging, check `git diff --word-diff <approved commit> -- <spec>` for any reduced acceptance or changed binding decision. Any residue in its return that deserves follow-up work goes on the repository's ticket board (`task:tickets`).

A coupled goal that fails doperpowers:decomposing's gate goes to that skill after step 3 instead of executing: it extends this same spec with the roadmap sections.

## Revising a spec

The code in git is the as-built record for implementation details. Update the spec only as [references/living-spec.md](references/living-spec.md), "Keeping the spec current", says: when something it binds changes or later work depends on a fact the code does not show, never to mirror the code. Rewrite touched sections in place so the spec states the design as it stands, and commit the change apart from code with who ruled and what changed in the commit message. A change to a product, taste, or substantive design decision your human partner approved goes back to them first.
