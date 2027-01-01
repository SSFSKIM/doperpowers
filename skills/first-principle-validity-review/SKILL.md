---
name: first-principle-validity-review
description: Pre-lock validity review that questions both a proposed foundational architecture and the process, methodology, research, or experiments that derived it — how the derivation could mislead, what remains unanswered, and what else needs to be explored. For essential foundational architecture before committing.
---

# First-Principle Validity Review

Before establishing or locking an essential foundational architecture, question not only the result but the validity of the process and methodology that derived it. Unlike `doperpowers:critique` (design debate) or `doperpowers:adversarial-reviewer` (artifact risk review), this puts fresh eyes on the ground truth behind the conclusions without handing them a checklist or framing.

## Dispatch

Launch **two independent read-only reviewers from distinct model families** in parallel with the same brief — default: one `general-purpose` subagent (`model: opus`) and one `astra` subagent (pair two other distinct frontier families if `astra` is unavailable or your human partner names others). When a multi-subsystem foundation has too much primary material for one deep pass, split across natural validity surfaces so each pair inspects ground truth rather than skimming summaries. When running inside an agent without subagent dispatch, inspect the primary artifacts yourself against the same core questions.

- **Core questions you can dig in:**
  - How could the process, methodology, research, or experiments that derived this architecture be telling us the wrong thing?
  - What did we not fully answer or uncover that genuinely matters for the goal?
  - What else should be explored or tested to uncover what is still missing?
  - Any other questions that will effectively test the current architecture
