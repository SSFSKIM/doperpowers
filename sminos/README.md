# sminos

The project family as a Claude Code plugin: every session working in a
project is a member that sees the others, messages them (a stopped one is
woken in the background to read it) and its human, hands work between them,
and spans machines through a git mirror or a desk hub (reached through the
machine's MAWS endpoint). A channel gathers threads of several projects: a
session speaks in it (`sminos say --to @<channel>/<alias>`, `--broadcast --in <channel>`, or `--log --in <channel>`), a member
session's message carries a reply line back through the channel (a
non-member's names its own project; a person's post or a machine notice has
none), a bare `list` adds the channels the caller belongs to, with their
members, and the owner may name a lead (`sminos channel lead`), the thread a
person's untagged post there goes to.
The plugin carries the `sminos` CLI (on every session's PATH, from its `bin/`) and skill, the shell hooks that join a
session to its project and record what it sent its human, and the function
hooks (mods) that make a session reachable from outside it: the bridge, the dedicated thread/messaging tools (`SpawnThread`, `MessageAgent`, `AgentRegistry`, `ListEnv`, `SearchThreads`, `StopThread`), the threads a session spawned shown to its person (a line above the prompt, `/threads`), the
async question tool `mcp__sminos__AskUserQuestion` (or, where a surface to
answer on is alive and `SMINOS_QUESTION_SHEET` is not off, the session's
question sheet: up to twenty questions a call, revised and withdrawn,
answered in any order and delivered together), the session's
`Sminos-Session` address in commits and PRs, and the guard that keeps the
shell from running a backtick in a message's text. It also keeps the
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

In a terminal on each machine (macOS or Linux with systemd):

```sh
claude plugin marketplace add SSFSKIM/doperpowers && claude plugin install sminos@doperpowers && ~/.claude/plugins/marketplaces/doperpowers/sminos/bin/sminos setup
```

If you use `CLAUDE_CONFIG_DIR`, substitute that folder for `~/.claude`.
Setup finds Python 3.10+ or says how to install it. Review its changes and
confirm once: it enables function hooks for installed plugins, puts the
bridge outside secrets guards so it sees only scrubbed results, and starts
your daemon. Open a new Claude Code session. Run just the last command
again to finish an interrupted setup; `setup --help` explains how to undo it.

## Where things are

- [`skills/sminos/SKILL.md`](skills/sminos/SKILL.md) — what the tools and
  the session-start text leave out: a thread's lifecycle, held messages,
  reach, refused remote spawns, and the CLI-only verbs.
- [`skills/sminos/references/setup.md`](skills/sminos/references/setup.md) —
  a machine's one-time work: a project and its mirror, its place at the desk
  hub, the daemon, the policy, and what moving a session between two machines needs.
- [`hooks/mods/README.md`](hooks/mods/README.md) — the bridge, the ask, the
  question sheet, the task board's side, the spawned threads' view, the address, the name and the backtick guard, and the contract other plugins read
  ([`types/sminos.d.ts`](types/sminos.d.ts)).
- [`skills/sminos/scripts/sminos_tasks.py`](skills/sminos/scripts/sminos_tasks.py) — the task board: its
  store, its door (the human's acts, `sminos task act`) and its notice, each stated in its docstrings, with its
  files' copies, staging and sweep in `sminos_task_files.py` and the reading of a text's links to files in
  `sminos_task_links.py`;
  [`types/tasks/`](types/tasks/) is its published set, which MAWS pins.
- `tests/run-sminos-tests.sh` (the CLI and shell hooks) and
  `tests/mods/run.sh` (the mods).
