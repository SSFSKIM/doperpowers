# The advisor: a Fable agent that Opus and Sonnet loops consult

Status: shipped with `agents/advisor.md` and `hooks/mods/advisor.ts`
(2026-12-13). The owner set the shape: a registered agent type, pinned to
Fable at high effort, for Opus and Sonnet loops only, main sessions and
subagents both, replacing Claude Code's built-in advisor.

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

- **Agent, not tool.** The caller writes the brief as the Agent call's
  prompt. The definition pins the model, effort and read-only tool set.
  SendMessage continues the same advisor, with what it has read, for a
  dispute or a follow-up.
- **Context.** The brief is primary, plus text copies of the caller's
  transcript and, for a subagent, the main conversation's (the owner's own
  words). Both are files the advisor searches; they are not inlined.
- **Gate.** The refusal happens at spawn, by the caller's model, because
  `agent.offer` names no loop.
- **Foreground.** The caller waits for the advice.
- **The description says when it helps, not when to call it** (the owner's
  rule for agent-facing text, 2026-11-27): once oriented and before an
  approach sets, before a long task is called done, when an approach is not
  converging. Anthropic's measured consult-timing prompt is the reference if
  under-calling is observed.

## The replay that chose it

Seven real built-in consult points were replayed: four in manim subagents on
Dec 1, one in Palladion and two in this session on Dec 13. Each point got two
arms with the same agent definition and read-only tools:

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
and a host plan wrongly assuming narration needs no GCP. The arms found
different things, and neither dominated:

- **Brief arm:** pursued the advisee's stated doubts and found more concrete
  defects.
- **Transcript arm:** more often caught gaps between what the advisee claimed
  and its evidence.

At one point the brief arm caught a false premise that the built-in advisor
had endorsed at the same moment: the Fable 5.1 capability gap above.

**Where the replay was not faithful:**
- Some runs read files as they are now rather than at the consult, and two
  points could see files written after their consult.
- The briefs were reconstructed.
- No project CLAUDE.md loaded.

Spend: $36.83 Fable, $8.65 Opus.

## Open

- **Effort.** High is the owner's pin. Medium may cut the 18–30 tool calls
  without losing the findings; that is unmeasured.
- **Consult rate.** Anthropic saw Sonnet 5.5 consult on no GPQA question.
  Watch whether Opus and Sonnet loops call the advisor where it would help
  before adding any steering.
