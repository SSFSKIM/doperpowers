# sminos

The project family as a Claude Code plugin: every session working in a
project is a member that sees the others, messages them (a stopped one is
woken in the background to read it) and its human, hands work between them,
and spans machines through a git mirror or a desk hub (reached through the
machine's MAWS endpoint). A channel gathers threads of several projects: a
session speaks in it (`sminos say --in <channel>`, or `@<channel>/<alias>`;
`sminos say --in <channel> "@all …"` reaches its live members), a member
session's message carries a reply line back through the channel (a
non-member's names its own project; a person's post or a machine notice has
none), a bare `list` adds the channels the caller belongs to, with their
members, and the owner may name a lead (`sminos channel lead`), the thread a
person's untagged post there goes to.
The plugin carries the `sminos` CLI (on every session's PATH, from its `bin/`) and skill, the shell hooks that join a
session to its project and record what it sent its human, and the function
hooks (mods) that make a session reachable from outside it: the bridge, the
async question tool `mcp__sminos__AskUserQuestion` (or, with
`SMINOS_QUESTION_SHEET` on and a surface to answer on, the session's
question sheet: up to twenty questions a call, revised and withdrawn,
answered in any order and delivered together), the session's
`Sminos-Session` address in commits and PRs, the guard that keeps the
shell from running a backtick in a message's text, and the agent tools as
one surface for subagents and sessions: SendMessage to an `@` address
reaches sessions, a subagent of another session, several at once, a scope
or the log; an Agent call of type `sminos:thread` starts a thread (a
persistent background session that reports by message, on this machine or
a devcloud VM) in place of a subagent; TaskStop on `@<thread>` stops its
process; and ListSessions, in place of ListAgents, lists the sessions and
subagents with the address each is reached by. It also keeps the
machine's task board for the human (`sminos task`; the `task` plugin's
`task assign-human` and its other verbs run it): a session assigns its human
anything it wants them to do and goes on, the human completes, declines or
comments on it (`sminos task done`, `decline`, `comment`), and the act
reaches the session that assigned it as a notice carrying the human's words,
and is named again at its next start; `sminos task show` says what became of
each notice (delivered, with the time, still owed, or not delivered). A task and a comment carry pictures and
video (`--attach`), and the human attaches them to what they do; the asker
reads each by the path `sminos task show` prints. A file a session's body or
comment links by a path is copied to the board as it is then, beside those.
The human can also reopen a
closed task (`sminos task reopen`), which tells nobody, and put an open task
off to a day or with no date (`sminos task defer`): it stays open, its asker
is told without being woken, and it is back among the open tasks on its day.
A session that has done a task's act itself marks it done with a note
(`sminos task done t7 --note "..."`, any session), and any session reopens a
done task with a comment; where another session asked the task, that session
is told. The human dismisses a task that is done already, telling nobody
(`sminos task dismiss`).
It stands alone: nothing of doperpowers' is needed for it to run.

## Install

From the doperpowers marketplace:

```text
/plugin marketplace add SSFSKIM/doperpowers
/plugin install sminos@doperpowers
```

Its hooks must sit outside every other plugin's but to-human's, so the bridge
sees a call's input as the model wrote it and its result after any secrets
guard scrubbed it. A dependency cannot place it there; the settings' order
does. In `~/.claude/settings.json` (a host's managed settings carry the same
list):

```json
"prependPlugins": ["to-human@doperpowers", "sminos@doperpowers", "doperpowers@doperpowers"]
```

The mods load where the engine loads function hooks. On engine 2.1.346 that is
decided by an engine rollout flag, not by `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS`.

## Where things are

- [`skills/sminos/SKILL.md`](skills/sminos/SKILL.md) — what a member does:
  find, message and reach the other sessions, in its project and its
  channels, spawn and retire them.
- [`skills/sminos/references/setup.md`](skills/sminos/references/setup.md) —
  a machine's one-time work: a project and its mirror, its place at the desk
  hub, the daemon, the policy.
- [`hooks/mods/README.md`](hooks/mods/README.md) — the bridge, the ask, the
  question sheet, the task board's side, the address, the name and the backtick guard, and the contract other plugins read
  ([`types/sminos.d.ts`](types/sminos.d.ts)).
- [`skills/sminos/scripts/sminos_tasks.py`](skills/sminos/scripts/sminos_tasks.py) — the task board: its
  store, its door (the human's acts, `sminos task act`) and its notice, each stated in its docstrings, with its
  files' copies, staging and sweep in `sminos_task_files.py` and the reading of a text's links to files in
  `sminos_task_links.py`;
  [`types/tasks/`](types/tasks/) is its published set, which MAWS pins.
- `tests/run-sminos-tests.sh` (the CLI and shell hooks) and
  `tests/mods/run.sh` (the mods).
