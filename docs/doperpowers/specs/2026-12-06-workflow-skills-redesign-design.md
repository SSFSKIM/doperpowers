# Workflow Skills Redesign: Lighter Specs, Faster Execution (2026-12-06)

## Purpose

Make doperpowers' core development workflow (`brainstorming` → `decomposing` → `execspec` → execution & review) match the capability of today's frontier models (Fable 5.2, Opus 5.5, Astra) without sacrificing architectural rigor or long-horizon autonomy.

After this change, specs shrink from 130–330 KB English pre-implementations to short Architecture & Acceptance Specs (~5–15 KB); adversarial spec reviews stop looping on hypothetical local mechanics; composite children execute directly by default from their composite section + real code instead of generating 100 KB standalone plans; and execution defaults to one strong continuous session followed by one whole-branch code review (with a high-bar structural design check) instead of serialized per-milestone subagent/reviewer/doc-sync cycles.

## Progress

- [x] (2026-12-06) Approved design (`41e72360b`) — all six workflow changes approved by human partner.
- [x] (2026-12-06) Applied changes across skills, agent definitions, Codex ports, panel verifier, and public docs (`69dc68953`, `7.235.0`).
- [x] (2026-12-06) Independent high-rung code review converged clean (`424e57fd8`, `correct`, no material findings) and CI gates green.

## Architecture & Binding Commitments

1. **Cost-of-reversal boundary for specs (replaces "capture everything" + "no placeholders" + "zero-context buildability").**
   - **Binding (locked in the spec):** root purpose, taste/non-negotiables, observable acceptance, irreversible architectural bets, and cross-boundary contracts (schemas, wire protocols, trust boundaries, public APIs, shared seams across parallel work), each with its *why*.
   - **Optional short advisory notes (never requirements):** non-obvious architectural direction or codebase traps spotted with the whole picture in view, passing the inclusion filter: *would an Opus 5.5 executor reading the real codebase make a costly, hard-to-reverse mistake — or lose significant time to a non-obvious trap — without this sentence?*
   - **Omitted:** internal helper/module signatures, file-by-file change lists, step-by-step procedures, internal error catalogs, unit-test enumerations, and fine milestone slices.
   - *Why:* Writing tentative mechanics into prose feeds adversarial spec-review loops (measured in Palladion: 15h / ~20 commits with zero code; Hosted Store H5: 134 KB plan, 3 review rounds before code), burns ~75k tokens per cold-start reader, and triggers commit-by-commit doc mirroring (31%–44% of all commits across MAWS, doperpowers, and manim-master since Nov 25).

2. **The code in git is the as-built record for implementation details.**
   - Specs update mid-build only when a **binding decision, cross-boundary contract, or acceptance criterion** changes — plus coarse Progress and `Outcomes & Retrospective` at close. Never transcribe as-built helper signatures or review fixes back into prose.
   - *Why:* Once code lands, downstream agents read the actual files directly; rewriting specs to mirror code creates double-entry bookkeeping (Hosted Store H3: 34 of 57 commits were doc-only plan rewrites).

3. **Model economy split: frontier designs architecture, close-frontier executes continuously.**
   - `Fable 5.2` (or design session) settles purpose, invariants, cross-boundary seams, and optional high-leverage pitfalls.
   - `Opus 5.5` (current session, or `doperpowers:plan-executor` in direct continuous mode when handing off from a design session) executes directly against the live codebase, compiler, and tests in one continuous pass.
   - `doperpowers:subagent-driven-execution` (per-milestone `task-executor` + `task-reviewer`) is reserved strictly for branches genuinely too large for one context or where an irreversible foundation must be audited before several downstream pieces build on it — and uses coarse milestones (2–3), not 5–7 fine slices.
   - *Why:* Hosted Store H3 spent ~80% of its 6h 37m wall-clock time in plan reviews, per-milestone review/re-review loops, doc-sync commits, and whole-branch review rather than writing code.

4. **One focused review per layer, with clear boundaries.**
   - `doperpowers:critique` (`fable/xhigh`): only for genuinely novel or irreversible architecture, targeting framing and architectural blind spots.
   - `doperpowers:adversarial-reviewer` (`astra/high`): default **one** focused architectural review on a spec (no separate buildability review loop on execution plans; capped at one pass unless a finding forces a real architectural redesign), explicitly scoped to locked commitments, invariants, failure modes, and cross-boundary seams — never omitted reversible implementation details.
   - `doperpowers:review-code` (`reviewer-low`, `reviewer-medium`, `reviewer-high`, or panel): one whole-branch review at the PR boundary, now carrying one narrow high-bar structural design criterion alongside bug correctness — flagging structural choices where a materially simpler design eliminates significant complexity, wrong boundaries, or duplicated truth (only when a pragmatic engineer would refactor before merging; no style nits).

5. **Preserve validated contracts and repo invariants.**
   - Keep `doperpowers:test-driven-development` (1.8 KB, soft-gated, Sept 2026 micro-eval backed); remove only verbose TDD log transcription in `task-executor`/`task-reviewer`.
   - Keep the human approval gate for product, taste, and substantive design decisions.
   - Keep `"your human partner"` voice, `doperpowers:writing-skills` authoring principles (positive recipes, reasons with rules, remove causes instead of stacking prohibitions), exact Codex agent TOML parity (`tests/codex/test-native-agents.py`), cross-doc ref validity (`tests/skill-links/test-cross-doc-refs.sh`), and `doperpowers` plugin version bump (`7.235.0`).

## Component Changes

- **`skills/brainstorming/SKILL.md`:** Surgical trim. Keep purpose exploration and batched grill for human-owned forks. Remove *"every aspect"*, *"every branch"*, *"Answer everything the assembled picture can answer"*, and silent pre-resolution of reversible local mechanics. Distinguish binding commitments from open execution space in design presentation; restrict `critique` to novel/irreversible architecture.
- **`skills/decomposing/SKILL.md` & `references/composite-spec-template.md`:** Expose both cut patterns — **structural seams** (parallel subsystems) and **optional phasing by reversibility** (core/vertical slice first; additive capabilities as 1-paragraph intent in later phases). Replace mandatory standalone `plans/*.md`, `ledgers/*.md`, `parent-pin`, and `For the composite's writer` ceremony with a two-tier child model: **direct** by default (composite section + landed code → quick residue check for any unsettled product/contract fork → build directly) and **spec** (short 5–15 KB child Architecture & Acceptance Spec) only for genuinely huge or architecturally novel children, plus `spike` and `decomposing`.
- **`skills/execspec/SKILL.md` & `references/living-spec.md`:** Redefine the living spec as a concise Architecture & Acceptance Spec (Purpose, Progress, Architecture & Binding Commitments, optional Architectural Notes/Pitfalls, optional Empirical Unknowns, Observable Acceptance & Verification, optional coarse Milestones, Outcomes & Retrospective). Drop *"zero-context buildability"*, *"no placeholders"* for local details, buildability adversarial review loops, and as-built doc mirroring. Default execution to direct continuous build (in session or via `plan-executor` in direct mode); escalate to SDE only when explicitly needed.
- **`skills/subagent-driven-execution/SKILL.md`, `agents/plan-executor.md`, `agents/task-executor.md`, `agents/task-reviewer.md`:** Update `plan-executor` so direct continuous execution + single whole-branch review is the default and SDE is the multi-milestone escalation. Reposition SDE for genuinely large / foundational branches with coarse milestones and no mid-build doc-sync churn. Drop verbose RED/GREEN TDD evidence transcription from `task-executor`/`task-reviewer`; align `task-reviewer` Part 1 to binding commitments (not advisory notes) and add the high-bar structural design check to Part 2.
- **`agents/adversarial-reviewer.md`, `agents/critique.md`, `agents/reviewer-{low,medium,high}.md` & `codex/agents/*.toml`:** Scope `adversarial-reviewer` spec reviews to locked commitments/invariants (removing zero-context step hunting); tighten `critique` to architectural/irreversible blind spots; add the high-bar structural design criterion to `reviewer-{low,medium,high}`; sync all six `codex/agents/*.toml` ports.
- **Public docs & version:** Update `docs/whats-inside.md`, `README.md`, and root `CLAUDE.md` where wording becomes false; bump `doperpowers` to `7.235.0` via `scripts/bump-version.sh`.

## Observable Acceptance & Verification

- **Verification call:** Skip separate spec review (design converged and explicitly approved by human partner in session); run `doperpowers:review-code` at `high` rung on the finished branch plus all repo CI gates via `ci-gate`.
- **Checks:**
  1. `bash tests/skill-links/test-cross-doc-refs.sh` passes with 0 dangling references.
  2. `python3 tests/codex/test-native-agents.py` passes (every `codex/agents/*.toml` matches its source agent contract).
  3. `bash tests/codex/test-marketplace-manifest.sh`, `bash tests/version-bump/test-bump-version.sh`, `bash scripts/bump-version.sh --since origin/main`, and the `claude-code` hermetic tests (`test-worktree-path-policy.sh`, `test-sde-workspace.sh`, `test-kairos-hook.sh`, `test-to-human-stream-hook.sh`) all pass.
  4. `ci-gate` returns GREEN on the pushed branch, and `doperpowers:review-code` (high rung) converges with no remaining defects.

## Outcomes & Retrospective

All six approved workflow changes landed cleanly (net ~270 lines removed across 28 files, `doperpowers` bumped to `7.235.0`), practicing the new concise Architecture & Acceptance Spec format and direct continuous execution + single high-rung branch review end-to-end:

- **What worked well:** Writing a ~6 KB spec and executing directly in one session followed by a single high-rung independent review caught 11 genuine gaps in round 1 (including eval-backed rules in `purpose-first-grill-eval.md` and `plan-resolution-and-document-tree-design.md`, and the panel binding verifier in `skills/review-code/workflows/code-review.js`), resolved in two tight fix commits to a clean `correct` verdict.
- **What remains:**
  - Observe real velocity and defect rates on upcoming initiatives (Palladion, MAWS, sminos, manim-master) under the lighter workflow.
  - Optional future follow-up: run a 5-rep control-vs-variant eval on Opus 5.5 / Sonnet 5.5 if we later want to test whether `doperpowers:test-driven-development` is still needed.
  - Reconcile open PR #646 (`lean-design-chain`) with these redesigned skill semantics.
