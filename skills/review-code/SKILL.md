---
name: review-code
description: The routing for an independent code review of a committed change — cross-model review of a branch (bugs and high-bar structural design), by effort level, to a registered reviewer or a multi-lens panel.
---

# Review Code

## 1. Pin the target and pick the level

```bash
base=main; mb=$(git merge-base "$base" HEAD); head=$(git rev-parse HEAD)
git diff --stat "$mb" "$head" | tail -1
```

The review covers the committed range `mb..head`, so commit first (a
work-in-progress commit is fine). To review uncommitted work as it stands,
dispatch a reviewer agent on the working tree instead (staged, unstaged, and
untracked against HEAD `<head>`), and don't edit under it.

| Level | What runs | When |
|---|---|---|
| low | `doperpowers:reviewer-low` | a small, low-stakes diff |
| medium | `doperpowers:reviewer-medium` | the default for a focused diff |
| high | `doperpowers:reviewer-high` | a focused diff whose stakes warrant the frontier model |
| xhigh | the panel: derived lenses, parallel reviewers, verifier, gap sweep | ~20+ files or a couple thousand changed lines |
| max | the same panel with its lens deriver at xhigh | the largest or highest-stakes ranges |

An explicitly named level always wins; with none named, medium, or xhigh once
the diff is panel-sized. Each level pins its models and efforts, benchmarked
(the ladder in panel.md); a pin changes on your human partner's instruction —
the Agent call's `model` and `effort` for a single reviewer, the workflow's
per-lane overrides for the panel.

## 2. Run it

**low / medium / high** — dispatch the level's agent through the Agent tool
(from any session or subagent) with this brief:

> Review the code changes against the base branch '`<base>`'. The merge base
> commit for this comparison is `<mb>`; the reviewed head is `<head>`. Run
> `git diff <mb> <head>` to inspect the changes relative to `<base>`. Provide
> prioritized, actionable findings.

Append `Lens for this review: …` (two plain sentences at most) to point it at
one structural risk surface.

**xhigh / max** — the panel. A subagent has no Workflow tool: it makes the
same call through `mcp__doperpowers__workflow`, whose answer is the run's
result; one without that tool, or refused it as a foreground agent, hands the
pinned range and level up:

```
Workflow({ name: "doperpowers:code-review",
           args: { level: "<level>", base: "<base>", baseCommit: "<mb>", headCommit: "<head>" } })
```

Pass the name: a `scriptPath` into the plugin's cache is refused. The run is
in the background; don't commit to the branch under review while it is in
flight, and when it returns, re-resolve `mb` and `head` and read a moved pin as
`interrupted`.

[references/panel.md](references/panel.md) has the result contract, the
optional args (`repo` for a worktree, `lenses`, the per-lane overrides), the
isolation guarantee, and how to work with the findings.
