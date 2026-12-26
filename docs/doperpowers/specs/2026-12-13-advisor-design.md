# The advisor: an independent frontier agent for mid-work consulting

Status: shipped as a declared agent alone (`agents/advisor.md`, 2026-12-13).
It first shipped with a spawn hook (`hooks/mods/advisor.ts`) that pinned Fable,
refused callers not on Opus or Sonnet, forced foreground, and handed the
advisor text copies of the caller's transcript. The owner simplified it the
same day to a plain declared agent: Astra by default at high effort (with
`model: "fable"` override), open to any caller, background by default, and
brief-only with no transcript handoff.

## Why not the built-in advisor

Claude Code's advisor (`advisorModel`, the server tool `advisor_20260301`)
sends the advisor model the caller's whole transcript under Anthropic's own
prompt. It runs with no tools and no effort setting, and returns a short
plan. Four things capped it for this owner:

- **It cannot check.** It judges the caller's account of the code, not the code.
- **Its advice is unreadable.** A Fable advisor returns `advisor_redacted_result`,
  which is encrypted on disk, so neither the owner nor any tool can read or
  evaluate what it said.
- **It is uncached.** Each consult re-reads the whole transcript. On this
  owner's sessions that was 160k–590k input tokens per consult, $1.60–5.10 at
  Fable rates, billed to usage credits.
- **No plugin can change it.** Hooks see its calls (`serverToolUses`) but cannot
  refuse or rewrite them, and a plugin cannot register a tool named `advisor`.

Anthropic's measurement of an Opus 5.5 executor with a Fable advisor (+1.7
points for 2.1x cost on their coding benchmark) used Fable 5.1, which scores
below Opus 5.5 at high on that benchmark (85.7% against 88.4%). It does not
bound a Fable 5.2 advisor, which scores 93.5% alone.

## The design

- **Plain declared agent, no hook.** `agents/advisor.md` sets `model: astra`,
  `effort: high`, `autoCompactWindow: 500000`, and a read-only tool set.
  Because the `Agent` tool's `model` enum accepts `opus` (and overrides
  frontmatter) but cannot express `astra`, pinning `model: astra` lets one
  agent serve both frontier models: omit `model` for Astra (technically
  complex, analytic work with a well-defined problem), or pass `model: "opus"`
  for taste-heavy, open-ended, creative, original, or visual work. The override
  was `fable` until Opus 5.6 overtook Fable 5.2.
- **Open to all callers.** Fable and Astra loops are not blocked: cross-model
  perspective (Fable consulting Astra or vice versa) and fresh eyes on a stuck
  thread are both useful.
- **Background by default.** Waiting on one background subagent is trivial
  (`hooks/mods/interim.ts` already holds subagent parents until background
  children finish), and background allows parallel consults or non-committing
  reads while waiting.
- **Brief-only, no transcript copy.** The caller supplies a detailed brief of
  the goal, surrounding context, what it has found, its current thinking, and
  what it is unsure about (avoiding an emphasis on "constraints" so neither
  side over-attaches to soft assumptions). The advisor reads the repository
  and primary sources directly rather than inheriting the caller's transcript,
  which avoids anchoring into the caller's reasoning chain and eliminates the
  mod and temp-file machinery.
- **Mid-work consulting triggers, distinct from reviewers.** The description
  mirrors Claude Code's built-in Advisor tool triggers — after orientation
  before committing to an approach, interpretation, or assumption ("the
  advisor adds most of its value on the first call, before the approach
  crystallizes"), when stuck, or when weighing a change of approach, plus
  `SendMessage` to follow up or reconcile conflicting evidence — while
  deliberately omitting "before declaring done", which `review-code`,
  `adversarial-reviewer`, and `critique` already cover.

## The replay that informed the brief-and-tools model

Seven real built-in consult points were replayed before the initial build:
four in manim subagents on Dec 1, one in Palladion and two in this session on
Dec 13. Each point got two arms with the same agent definition and read-only
tools:

- **Brief:** the advisee's brief, reconstructed by resuming Opus at the cut,
  plus a transcript copy to search.
- **Transcript:** no brief, the transcript inline.

Data: `~/.local/share/advisor-design/replay/` on the owner's Mac.

| | Brief arm | Transcript arm |
|---|---|---|
| Cost per consult | $1.37–3.13 (mean $2.39) | $1.29–5.03 (mean $2.87) |
| Tool calls | 18–30 | 4–15 |
| Opened the transcript | 7 of 7 | n/a |

Both arms returned findings checked against the code at every point. For
example, a gate that still holds a run after narration, a deploy script aimed
at the wrong app copy, a storage change that would disable every effort rule,
and a host plan wrongly assuming narration needs no GCP. Almost every
concrete defect came from reading the repository and primary sources directly,
not from the transcript (the transcript caught intent drift against the
owner's wording in `p7` and an unsupported claim in `p1`, at the cost of
pulling the advisor into the caller's reasoning chain and maintaining a spawn
hook).

**Where the replay was not faithful:**
- Some runs read files as they are now rather than at the consult, and two
  points could see files written after their consult.
- The briefs were reconstructed.
- No project CLAUDE.md loaded.

Spend: $36.83 Fable, $8.65 Opus.

## Open

- **Effort.** High is the owner's pin. Medium may cut tool calls without
  losing findings; that is unmeasured.
- **Consult rate.** Anthropic saw Sonnet 5.5 consult on no GPQA question.
  Watch whether Opus and Sonnet loops call the advisor where it would help
  before adding any steering.
