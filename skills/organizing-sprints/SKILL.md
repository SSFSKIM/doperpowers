---
name: organizing-sprints
description: Use when a pile of raw observations or half-formed ideas — an ideadump, a walkthrough, a meeting transcript — needs to become the next sprint of work, especially when the notes may misread the code. A single idea is doperpowers:brainstorming; a deliberate goal that needs dividing is doperpowers:decomposing.
disable-model-invocation: true
---

# Organizing Sprints

## Overview

Turn a raw multi-observation note into one **umbrella sprint spec**, then
materialize that spec onto the issue board as tickets with typed edges.
The note is testimony; the codebase is truth. Every observation is grounded
in code reality before it becomes work, every open question is landed by
grilling BEFORE the spec is authored, and the spec — not the board — is the
primary artifact: tickets, dependency edges, downstream execution, and the next
milestone's reservations all flow from it, and the spec stays current at
architectural altitude through to retrospective.

<HARD-GATE>
MULTIPLE observations only. A single idea — however fuzzy — goes to
doperpowers:brainstorming. One observation has nothing to cluster or cut.
</HARD-GATE>

<HARD-GATE>
The materialize phase is gated on the human approving the written spec.
Registering a sprint's worth of GitHub issues is an outward-facing batch
action — do not touch the board until the spec document is approved.
</HARD-GATE>

## The pipeline

Create a task per phase; complete them in order.

1. **Ingest & atomize** — parse the note into discrete atomic observations.
   Lose none; merge none silently. When the note is itself a digest of
   richer primary material (a transcript, a recording), atomize from the
   primary material — a summary is someone else's lossy atomization. Where
   each observation came from (who said it, seeing what) rides along — it
   becomes the epic's context line. For ideas and proposals, two more
   things ride along: the concrete shape they were pitched in (the
   sketched interaction, the worked example — the form is part of the
   idea, not packaging around it) and their conversational status
   (endorsed, rejected, floated in passing, illustrative). Status is
   testimony too — record it; don't adjudicate it silently.
2. **Ground every observation in code** — fan out parallel explorations by
   area (native subagents) and classify each
   observation against code reality (see The verification table below).
3. **Tentative decomposition** — cut streams and epics. An epic is an
   independently shippable purpose-unit; two observations share an epic
   only if they share a problem or outcome, not merely a topic or a page.
   Unsure whether two observations are one epic or two? Ask — over-merging
   hides independent shippables; over-splitting loses coherence. Present
   the tentative map and get a reaction BEFORE deep grilling.
4. **Grill until every question lands** — batched frontier rounds, recording
   landed decisions with their rejected alternatives beside the epics or
   sprint-wide decisions they shape (see The grill below). Milestone boundaries
   are grill questions too: work that outgrows this sprint is landed as a
   named reservation for the next milestone, not silently absorbed or
   dropped.
5. **Author the umbrella spec** — per `references/sprint-spec-template.md`,
   born landed: v1 already carries the grill's decisions. Acceptance
   criteria are observable behavior. No per-epic implementation steps —
   most epics execute directly from their section, applicable sprint-wide
   decisions and interface contracts, and the live codebase; an epic derives
   its own concise spec when its remaining work meets doperpowers:execspec's
   bar for a durable document.
6. **Self-review, then the human gate** — scan for placeholders,
   contradictions, and untraceable observations (every atomized observation
   maps to an epic, a maintenance bundle, a deferral, or an explicit park).
   Commit the spec; ask the human to review it. Only their approval opens
   phase 7.
7. **Materialize onto the board** — see Materialization below. Often a
   separate session: the spec's tracking-map section is the handoff
   contract.
8. **Hand off, keep the spec current** — show the board; tickets are taken
   per the board's skill (`task:tickets`), named by your human partner or
   picked up when ready to build. During the sprint, keep Progress and
   Tracking map current; rewrite affected epic, decision, or contract
   sections in place only when a binding decision, shared contract, or
   acceptance criterion changes (git carries the revision history — do not
   maintain append-only Decision Log or Surprises sections on new sprint
   specs; an in-flight sprint spec that already keeps them continues in its
   existing format until it closes so citations stay consistent). Outcomes &
   Retrospective closes the sprint; its Deferred section seeds the next
   organizing run.

```dot
digraph organizing_sprints {
    "Atomize the note" [shape=box];
    "Ground in code (verification table)" [shape=box];
    "Tentative streams/epics, get reaction" [shape=box];
    "Grill in batched rounds" [shape=box];
    "Every question landed or owner-assigned?" [shape=diamond];
    "Author umbrella spec (born landed)" [shape=box];
    "Human approves spec?" [shape=diamond];
    "Materialize onto board + lint" [shape=box];
    "Sprint runs; spec stays current" [shape=doublecircle];

    "Atomize the note" -> "Ground in code (verification table)";
    "Ground in code (verification table)" -> "Tentative streams/epics, get reaction";
    "Tentative streams/epics, get reaction" -> "Grill in batched rounds";
    "Grill in batched rounds" -> "Every question landed or owner-assigned?";
    "Every question landed or owner-assigned?" -> "Grill in batched rounds" [label="no / re-cut epics"];
    "Every question landed or owner-assigned?" -> "Author umbrella spec (born landed)" [label="yes"];
    "Author umbrella spec (born landed)" -> "Human approves spec?";
    "Human approves spec?" -> "Author umbrella spec (born landed)" [label="changes"];
    "Human approves spec?" -> "Materialize onto board + lint" [label="yes"];
    "Materialize onto board + lint" -> "Sprint runs; spec stays current";
}
```

## The verification table

The heart of the grounding phase and the section the rest of the spec
builds on. Classify EVERY observation:

| class | meaning | what it demands |
|---|---|---|
| `[BUG]` | confirmed real defect | a diagnosis — cause, not just symptom — with evidence at the depth the claim needs (a surprising or contested row cites file:line; an obvious one doesn't) |
| `[MISREAD]` | observation contradicts code reality | correct the record AND extract the real requirement hiding under the misread — a wrong observation usually points at a real want, stated wrongly |
| `[BUILT]` / `[PARTIAL]` | already exists, fully or partly | no work, or the delta only — name where it lives |
| `[NOT-BUILT]` | absent | the sprint's real work |

Why this is non-negotiable: a misread trusted as written ships the reverse
of the actual requirement, and a feature assumed built but never checked
becomes invisible sprint scope.

## The grill

The interview protocol, adapted from doperpowers:brainstorming's grill:

- Batched frontier rounds per doperpowers:brainstorming's grill, each
  question with your recommended answer: multiple-choice questions ride
  AskUserQuestion where the options are enumerable; open-ended is fine
  as prose.
- A question the codebase can answer is answered by reading, never asked.
- Sharpen fuzzy terms; stress-test with concrete scenarios; cross-reference
  the human's claims about current behavior with the code.
- Triage: grill what is fuzzy or important; don't grind already-clear notes
  to death across a large dump.

Three moves specific to this skill:

- **Auto-landed decisions** — when grounding dissolves every alternative,
  record the decision as `[DECIDED-AUTO]` with the code fact that killed
  the alternatives, beside the epic or sprint-wide decision it settles,
  without spending a question on it.
- **Externally-owned questions** — a question only a specific person can
  answer (copy sign-off, business input) does not block authoring: record
  it in Open Questions with owner + deadline and keep moving.
- **Ambiguous-status ideas** — an idea the source neither adopted nor
  killed (a sketch, an aside, an example that might be a requirement) is a
  grill question: present it with its context and your recommended
  disposition, and let the human rule it in, out, or deferred. Dropping it
  during atomization or grounding is a silent drop.

Every landed decision is recorded in place with its rejected alternatives
and why each lost.

## Materialization

Runs only after the human approves the spec; often in a fresh session (the
spec is self-contained).

- The board is the repository's backlog, the longer view that outlives
  the sprint (`task:tickets`). Its skill says what its labels and edges
  express: ordering, what waits on your human partner, what is reserved
  for a later milestone. What of the sprint goes on it, and as how many
  tickets, is yours to judge.
- Ticket bodies are fleshed to the pre-spec bar: self-contained, so a
  fresh-context session can take it from the body alone. Carry the epic's
  decisions, applicable sprint-wide decisions and interface contracts, and
  acceptance criteria INTO the body, and cite the spec's epic section (path
  + epic id) for surrounding context — the citation is context, not a
  substitute for self-containment.
- **Disposition every pre-existing open ticket the sprint touches** —
  absorb into an epic, defer with a note, re-cut milestone/labels, or flag
  as a close candidate. A sprint that only adds tickets leaves the board
  lying.
- A Deferred-section reservation kept on the board outlives the sprint:
  a later session finds it there, marked as work for a later milestone.
- Write the record (issue numbers, edges, dispositions) back into the
  spec's tracking-map section.

## Common mistakes

| Mistake | Fix |
|---|---|
| Building from the note | The verification table is truth; the note is testimony. A misread built as-written ships the reverse of what was wanted. |
| Authoring the spec, then grilling | Born-landed beats revised: land the grill first, author once. |
| Treating the whole dump as one project | It is usually several independent shippables. Cut streams and epics first. |
| Per-epic implementation plans in the umbrella | The umbrella stops at observable acceptance criteria and shared contracts; most epics execute directly from their section, applicable sprint-wide decisions and interface contracts, and live code, and an epic derives a concise child spec when its remaining work meets `execspec`'s bar. |
| Silent drops or merges | Every atomized observation traceable to an epic, a bundle, a deferral, or an explicit park. |
| Re-running this skill on already-materialized tickets | Duplicate process. Targeted reinforcement instead: answer on the tickets, register only the deltas. |
| Absorbing next-milestone ideas "while we're here" | Wrong milestoning is scope creep. Reserve them in the Deferred section, and on the board where they must outlive the sprint. |
| Skipping existing-ticket disposition | The board must reflect the sprint, not accumulate parallel truths. |

## Scale

The dump sets the scale — a handful of loose observations or a quarter's
worth of accumulated notes both run the same phases; only the artifacts
compress or grow. Epic count, ticket count, and document length are
outputs of the shape rules (purpose-unit epics, gate-passing tickets),
never targets: no floor, no ceiling. Never dropped, at any scale: the
verification table, observable acceptance criteria, landed decisions with
rejected alternatives, the tracking map, and the Deferred section.
