---
name: sminos
description: What sminos's tools and session-start text leave out — a thread's lifecycle, held messages, who may reach a session, why a remote spawn or stop is refused — and the CLI-only verbs (log history, channels, watching and steering another session, question sheets, project join, reach). Routine coordination uses MessageAgent, AgentRegistry, SpawnThread, ListEnv, SearchThreads and StopThread directly.
---

# Sminos

`sminos <verb> --help` prints a verb's usage; `sminos help`, every verb.
Prose with backticks, `$`, quotes or several lines goes to `say`, `steer`
or `compact` as `-` with a quoted heredoc (`<<'EOF'`), so the shell runs
nothing in it.

## Threads and their messages

- A thread stopped for three days ends, unless a devcloud VM it owns
  remains (or devcloud cannot tell). A session MAWS launched is a member
  but not a thread: it ends with its process and is never woken. After a
  `/clear` the new session takes the alias.
- A message to a thread its machine will not wake now (released by MAWS to
  save memory, its directory gone, a mode that asks for approval, a failed
  wake)
  is recorded and held, and the result says why. It is delivered when the
  thread runs again: resending adds a duplicate. Only MAWS ends a session
  it released; `retire` refuses it.
- A remote spawn or stop refused, or a cross-machine message that never
  arrives: check the target machine's `sminos daemon policy` (`--read-only
  on`, `--peer-rpc off`, a `--ceiling` below `auto`). Those settings are
  the owner's: report them to your human partner rather than changing them
  (`references/setup.md`, "The machine's policy").

## Reach

`sminos access <member> private|listed|org-view|org-converse` and `sminos
share <member> <person> list|view|converse|approve|none` set who may reach
a session (listed by default). Narrowing works from any shell; widening is
refused inside a session, as it belongs to your human partner (MAWS's Share
sheet or a terminal): tell them rather than working around it.

## CLI-only verbs

| Verb | For |
|---|---|
| `chat [<project>\|<channel>]` | a log's history from your cursor (`-n N` tails); `chat <log> <ref>` one message again, for one a compaction dropped (a message to you arrives by itself); `chat --host`, what sessions sent your human partner |
| `channel create\|add\|remove\|show` | a cross-project channel: its roster, pending adds on other machines, machine pool; adding wakes no one, and a channel is never `join`ed |
| `join <project>` / `join --cwd` | once, when your launch directory files you in the wrong project; visiting another repository is not a reason |
| `watch`, `steer`, `interrupt`, `stop`, `model`, `compact` | another session on this machine: its live stream, redirecting a busy turn (`MessageAgent` waits for its next tool round), stopping a turn or one background task, its next model, compacting it |
| `decide`, `answer` | settle a permission prompt or question a waiting session raised (`watch` shows the request id) |
| `sheet show\|answer\|dismiss\|retract` | a session's question sheet for your human partner, even while it is stopped: `sheet answer <member> <handle> --pick <n\|label> [--text "…"]`, the handle as `show` prints it now; answer only when your human partner asked you to |
| `who <commit\|PR>` | the session behind a commit or PR |

## Setup

A project's `.smns`, hub enrollment, the daemon and machine policy:
`references/setup.md`.
