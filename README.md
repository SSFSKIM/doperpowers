<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
    <img alt="doperpowers" src="docs/assets/banner-light.png" width="840">
  </picture>
</p>

<p align="center">
  <b>Claude Code plugins for building software with agents.</b><br>
  <code>doperpowers</code> takes a change from a rough idea to a reviewed, merged branch.<br>
  <code>sminos</code> makes your sessions, on one machine or many, work as a team.
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="docs/whats-inside.md">What's inside</a> ·
  <a href="#what-to-expect">What to expect</a>
</p>

---

## doperpowers: one method for every change

```mermaid
flowchart LR
    grill["<b>brainstorming</b><br/>a design you approve"]
    grill -- "well scoped" --> here["built in<br/>the session"]
    grill -- "needs a spec" --> spec["<b>execspec</b><br/>concise architecture spec"]
    spec -- "coupled / empirical" --> direct["direct build<br/>in the session"]
    spec -- "settled / parallel tracks" --> executor["<b>plan-executor</b><br/>autonomous track owner"]
    here --> review["<b>review-code</b><br/>another model family"]
    direct --> review
    executor --> review
    review --> merged([merged])
```

- **It asks before it builds.** `brainstorming` explores what the work should be and grills you in batched rounds until nothing is silently assumed, then presents the design. Nothing that commits a product or design decision is built before you approve it.
- **One concise architecture spec, when the work needs one.** `execspec` writes a short Architecture & Acceptance Spec carrying purpose, binding commitments and cross-boundary contracts with their reasoning, and observable acceptance — leaving reversible local mechanics open to the builder. One focused architectural review checks the locked layer; the code in git stays the as-built record, and the spec updates only when binding decisions change.
- **The shape follows the coupling and size.** A well-scoped change is built in the session. An empirical or architecture-coupled spec stays direct in the design session so measurements feed straight back into the design; a settled track or parallel child runs in an autonomous `plan-executor` (which builds directly and fans out opportunistic parallel or context-shielded workers as needed). Work too large for one accountable track splits into child PRs via `decomposing`. Long-horizon work whose route is still open starts from a living spec that holds its root objective and roadmap, and grows into a team of persistent peer sessions when one agent is not enough.
- **Review by a different model.** `review-code` sends the finished branch to an independent reviewer from another model family, sized by the stakes: one reviewer for a focused diff, a multi-lens panel with a binding verifier for a large one — catching both bugs and high-bar structural design issues.
- **It keeps going.** Between your approval and the merge the agent doesn't stop to ask what's next. It comes back when it meets a decision the design didn't cover.

You don't call any of this by hand: every skill says when it applies, and the agent checks before it starts.

## sminos: your sessions, as a team

Run more than a couple of Claude Code sessions and they start stepping on each other: two of them edit the same file, one waits on a fact another already found, and you become the message bus. sminos makes every session in a project a member that knows the others.

```text
$ sminos list
api
  parser  [7a11ce01]  interactive  busy  @macbook  api@parser  works on: the new parser
  ci      [a45b97a3]  interactive  idle  @mini     api@main    works on: CI and releases
  e2e     [2b52e44a]  seat         busy  @macbook  api@e2e     works on: the flaky e2e suite
you: parser [7a11ce01]

$ sminos say "@ci the parser rewrite renames the tokens table; hold the release"
```

```mermaid
flowchart LR
    you((you))
    subgraph macbook
        parser["parser"]
        e2e["e2e (a spawned seat)"]
    end
    subgraph mini
        ci["ci"]
    end
    parser <-- "say @ci" --> ci
    parser -- "spawn, watch, steer" --> e2e
    parser -. "a report, and questions<br/>that don't block" .-> you
```

- **Who's here, and what they work on.** `sminos list` shows every session in the project: its machine, branch, state and the line it works on. A project is every clone and worktree of one repository, on every enrolled machine.
- **Messages instead of copy-paste.** `sminos say "@parser …"` reaches that session wherever it runs; `@all`, a machine, or the whole org work too.
- **Spawn and drive.** `sminos spawn` starts a background session (a seat) on a task, on this machine or, with `--on`, on a devcloud VM; `watch`, `steer`, `interrupt`, `answer` and `decide` reach into one that is running on the same machine. Messages cross machines; these controls don't.
- **Move a session while it works.** `sminos move <session> --to <machine>` sends one to another of your machines with its subagents at every depth, its files and worktrees and its waiting messages. It is copied while it works, stands still for the last part only, and goes on there; messages to it follow.
- **Every commit names its author session.** Commits and PRs end with a `Sminos-Session:` line, and `sminos who <commit|PR>` finds that session and how to reach it.
- **Questions that don't block.** A session asks you through an async question tool and keeps working until you answer.
- **Catch up in one read.** The `manager` skill follows the sessions you name and tells you what they need from you and what you missed.

`to-human` comes with it: a session writes you a report, message by message, and the terminal folds its working record (tool calls, scratch notes) behind a button, so you read what the session says to you instead of its transcript.

## Install

In Claude Code:

```text
/plugin marketplace add SSFSKIM/doperpowers
/plugin install doperpowers@doperpowers
/plugin install sminos@doperpowers
/plugin install to-human@doperpowers
/plugin install task@doperpowers
```

Then, in `~/.claude/settings.json`, turn on function hooks (sminos's bridge and question tool, and the to-human view, are built on them) and put the plugins' hooks in order:

```json
{
  "env": { "CLAUDE_CODE_ENABLE_FUNCTION_HOOKS": "1" },
  "prependPlugins": ["to-human@doperpowers", "sminos@doperpowers", "doperpowers@doperpowers"],
  "outputStyle": "doperpowers:to-human"
}
```

`outputStyle` is optional: leave it out to keep reading the transcript. Spanning machines takes one more step, a git mirror or a desk hub reached through the machine's MAWS endpoint: see [sminos's setup guide](sminos/skills/sminos/references/setup.md). Updating, and how this coexists with other marketplaces: [`docs/INSTALL-doperpowers.md`](docs/INSTALL-doperpowers.md).

## What to expect

This is one person's daily setup, published as it runs. It moves fast (the plugin version is past 7.200) and is shaped by how its maintainer works, so a few things are worth knowing up front:

- **Some agents are pinned to models served through a local gateway.** The `review-code` reviewers and a few others run on another model family (`sol`, `astra`). Without that gateway, point the `model:` lines in [`agents/`](agents/) at models you have, and do the same for the `LADDER` in the `review-code` panel workflow ([`code-review.js`](skills/review-code/workflows/code-review.js)), which pins them itself; its `deriverModel`, `finderModel` and `verifierModel` arguments override a lane per call.
- **Built for Claude Code.** sminos, to-human and the hooks are Claude Code plugins. The skills also ship as a local [Codex plugin](.codex-plugin/), with [ports of the review agents](codex/agents/README.md); upstream's other harness adapters were dropped.
- **The board is a backlog.** Deferred work is kept as GitHub issues, which a session takes when you name one or, when a ticket is ready to build, on its own initiative. The `task` plugin is the board: its `task` command and its `tickets` skill. The unattended pipeline that once dispatched agents onto tickets [is dormant](docs/doperpowers/specs/2026-10-18-board-dispatch-dormant.md): a session working with you proved faster and more reliable.

Every skill, agent and hook is listed in [What's inside](docs/whats-inside.md).

## Credits

doperpowers started as a fork of [obra/superpowers](https://github.com/obra/superpowers) by Jesse Vincent and has since been rebuilt around the living spec, cross-model review and multi-session work. The brainstorming skill's grill comes from Matt Pocock's [grill-me](https://github.com/mattpocock/skills/tree/main/skills/productivity/grill-me). This repository carries no license of its own; [`NOTICE`](NOTICE) reproduces the MIT notices of both projects.

Skills here are behavior-shaping code, not prose: changing one changes what the agent does, so changes go through the `writing-skills` skill and get tested. Issues and ideas: [github.com/SSFSKIM/doperpowers/issues](https://github.com/SSFSKIM/doperpowers/issues).
