# Thread checklist (`task mine`) — design

## Purpose

A long-horizon thread can keep its own short checklist of standing work: add an item in one
line, mark it started, done or dropped, and list what is open. The list belongs to the
**thread** (sminos's identity that outlives a process), not to one session id, so it survives
compaction, a seat fill and a hand-off to a background job. After a compaction the open items
come back into context unasked. That re-grounding is where a long-horizon list pays off most.

It replaces the native task tools (`TaskCreate`, `TaskGet`, `TaskList`, `TaskUpdate`), which
the owner has denied in `~/.claude/settings.json`:
- **Too expensive.** Measured on Claude Code 2.1.353, their definitions cost 3,244 tokens on
  every request once loaded. Their built-in reminder fired 108 times in one 23-hour Astra seat
  (`c5-stream`), at about 85 tokens each.
- **Tied to the session, not the thread.** The native list is keyed by session id
  (`~/.claude/tasks/<session-id>/`), so a thread that moves to a new session id starts empty.

This feature costs nothing in a session that does not use it, and one short line per item in a
session that does.

**Who it is for.** Long-horizon threads only. Most sessions are already managed by their spec,
plan and pull request. For light work a checklist adds more management overhead than it
returns. Every nudge is therefore gated on structural signs of long-horizon work (Design, D4),
never on by default.

## Progress

- [ ] Owner approval of this spec (approved baseline commit).
- [ ] Architectural spec review folded.
- [ ] Store and verbs in sminos, `task mine` forwarding, compaction re-injection, nudge mod; whole-branch review.

## Design

### D1 — A third board in `task`, kept by sminos, one list per thread

`task` already works two boards:
- the repository's tickets on GitHub;
- the human's board, which sminos keeps and `task` reaches by forwarding to `sminos task …`
  (`task/cli/human.py`).

The checklist is a third board on the human board's pattern. `task mine <verb>` forwards to a
matching sminos verb, and sminos owns the store and the thread resolution.

- **Why sminos.** Only sminos knows which thread a session id belongs to. It already keeps
  per-machine stores under `$SMINOS_HOME` with the lock-and-replace discipline the human board
  uses.
- **Why not a native-tool pin** (`CLAUDE_CODE_TASK_LIST_ID`): that keeps the token cost this
  replaces.
- **Why not a ticket on the GitHub board:** in-flight work stays off the board
  (`task/skills/tickets/SKILL.md`), and a network round trip per checkbox is not lightweight.

**One file per thread**, under `$SMINOS_HOME` (exact path left to the executor), never inside
the human board's `tasks/state.json`.
- The checklist is private to its thread and shares nothing with the human board's door,
  outcomes or published types (`sminos/types/tasks/`). Folding it in would put every checkbox
  write under that board's lock and its versioned contract.
- Writes take the file's own lock and replace it whole, as the human board does. Readers take
  no lock.

**A thread lives on one machine**, so a per-machine store holds its whole life. sminos's
"move" is a move between projects, not machines (`moved_here` in
`sminos/skills/sminos/scripts/sminos.py`).

**Retention.** The file goes when its thread ends (retired, or the three-day rule for stopped
threads), by the sweep sminos already runs for ended threads.
- A `/clear` starts a new thread (sminos's lifecycle), so it starts a new, empty list.
- A subagent's calls write its session's thread's list, as a subagent's ticket claim is its
  session's.

### D2 — The verbs (agent-facing contract)

```
task mine add "subject" ["subject" ...] [--note "..."]   # one call can add several; prints each new id
task mine start N [N ...]                                  # pending -> in_progress
task mine done N [N ...] [--note "..."]                    # -> done
task mine drop N [N ...] [--note "..."]                    # -> dropped (no longer needed); never deleted
task mine edit N [--subject "..."] [--note "..."]
task mine list [--all] [@thread]                           # open items; --all adds done and dropped
```

**Items.** An item is an integer id (per thread, never reused), a one-line subject, an optional
one-line note, a status (`pending`, `in_progress`, `done`, `dropped`) and its times.
- No dependencies, owners, priorities or bodies. In C5's 81 native task calls none set a
  dependency or an owner. Work that crosses threads or outlives one belongs on the ticket board.
- Several items may be `in_progress` at once; C5 had two.

**The list's output** is one line per item, open items first, in id order. This form is
binding, because the compaction re-injection (D3) prints the same lines:

```
#3 [in_progress] Bind C5 gates to admitted recordings
#5 [pending] Read ShapeLayer and Path from witnessed streams
```

**Reading another thread's list.** `@thread` takes any thread address sminos resolves on this
machine, and the read is read-only: every writing verb works only the caller's own thread. That
lets a peer or the human see what a long-horizon thread holds without being able to change it.

**Help text.** `task mine --help` and the `mine` line in `task --help` say what the list is for
and when not to use it, in two or three lines: long-horizon standing work, not single tasks
that a spec, plan or PR already tracks. That help text is the only standing text; no skill is
added, because an always-on skill description is a per-session token cost.

### D3 — Re-injection after compaction, and only then

After a compaction (SessionStart source `compact`), a session whose thread has open items reads
them, under one header line:

```
Your thread's checklist (task mine), open items:
#3 [in_progress] ...
```

- No open items: nothing is printed.
- A startup, resume or wake prints nothing (owner's ruling). A woken or resumed session still
  has its context. A seat fill starts from its brief, and the owner keeps that path free of
  injected text.

This is a shell `SessionStart` hook beside `smns-tasks.sh`, with the same never-block rule:
every path exits 0 and prints nothing on failure.

### D4 — The nudge, gated to long-horizon threads

A function-hook mod (on `tool.call`, appending context to a tool result the way
`sminos/hooks/mods/ask.tsx` does) counts the session's tool calls in-process. Its only extra
cost is a read of the thread's list when it might nudge. It nudges in two cases:

- **The thread has open items**, and N tool calls have passed since the last `task mine` call
  (a Bash call whose command runs `task mine`). After a nudge the count starts over.
- **The thread has no open items, but this process has been through a compaction.** A
  compaction is the structural sign of long-horizon work, and light sessions rarely reach one.
  This case nudges at most once per compaction segment.

The second case is the only way the nudge reaches a session that has never used the list, so a
light session that never compacts is never nudged.

**N defaults to 40** and an environment variable can change it. The native reminder's interval
of about 10 calls produced 108 reminders in C5, and the model ignored most of them. 40 is a
starting point, revisable from use.

**Binding nudge wording** (owner's proposed text, adapted to the CLI):

> If you're working on long-horizon work that would benefit from tracking progress, consider
> using `task mine` to add items and update their status (start when you begin one, done when
> it is finished). Ignore this if it does not apply.

Without function hooks (`CLAUDE_CODE_ENABLE_FUNCTION_HOOKS` unset, or another harness) there
is no nudge, and D1 to D3 still work. That is acceptable: the nudge is a convenience, and the
list and its re-injection are the feature.

### Scope boundary

This work does not touch:
- the ticket board or its verbs;
- the human board's store, door or published types;
- the native task tools (they stay denied; re-enabling them is not a fallback);
- any UI showing a thread's checklist to the human (desk, TUI, band);
- anything that crosses machines.

A later UI can read the same store through `task mine list @thread`.

### Architectural notes (provisional)

- `sminos` is under an event-driven redesign of its daemon, uplink and CLI (thread
  `sminos-dianosis`, doperpowers). Check with it where the new verbs and the store belong
  before writing them, so the checklist does not land on a CLI path being replaced.
- `task` is Python 3.9 standard library only and imports nothing of sminos.
  `sminos_client.find()` is how it finds the CLI, and `human.py`'s forwarding is the pattern to
  copy. That includes passing the body through byte for byte and keeping sminos's exit codes.
- Latency target: under 0.3 s for a `task mine` call. `sminos who` takes about 0.1 s here.
  `task list --human` takes 1.6 s, so do not copy whatever makes that slow.
- The function-hook traps in `hooks/mods/CLAUDE.md` apply. One unmatched registration of an
  event per module: the nudge shares `tool.call` with other sminos mods, so it either takes a
  matcher (Bash and every tool, since it counts all of them) or folds into an existing
  registration. The hook budget is 10 s.

## Acceptance & Verification

Run in a session that is a sminos thread on this machine, with the plugins installed from the
branch.

1. **Add and list.** `task mine add "Port reader" "Write golden tests"` prints `#1` and `#2`.
   `task mine start 1`, then `task mine list`, prints exactly:
   ```
   #1 [in_progress] Port reader
   #2 [pending] Write golden tests
   ```
   `task mine done 1` followed by `task mine list` shows only `#2`, and `task mine list --all`
   shows both.
2. **Kept by the thread.** A hand-off of the thread to a background job (a new session id for
   the same thread) runs `task mine list` and gets the same open items. A test with sminos's
   stand-in can show this: two session ids bound to one thread read one list, and a session of
   another thread reads an empty one.
3. **Read-only for others.** From another thread, `task mine list @<first thread>` prints the
   first thread's open items, and `task mine done 2` there changes only the caller's own list.
4. **Re-injection.** `/compact` in a session with open items brings the header and the open
   lines into the new context. The same with no open items, or a startup, resume or wake,
   brings nothing. Shown by running the hook with a `compact` payload and a `startup` payload
   against a stand-in store.
5. **Nudge gating** (mod test in `tests/mods/`):
   - With open items, the 40th tool call without a `task mine` call carries the D4 wording once.
   - A `task mine` call resets the count.
   - With no items and no compaction, 500 tool calls carry no nudge.
   - With no items after a compaction, exactly one nudge in that segment.
6. **Cost.** `task mine list` returns in under 0.3 s (`time task mine list`). A session that
   never calls `task mine` and never compacts has none of this feature's text in its context
   beyond the one `task --help` line, if it reads that.
7. **Retention.** When a thread is retired (or swept by the three-day rule), its checklist file
   is gone after sminos's next sweep.
8. Existing gates stay green: `task/tests/run.sh`, sminos's tests, `tests/mods/run-mods-tests.sh`
   and the `mods-types` gate. Each changed plugin gets its version bump
   (`scripts/bump-version.sh --plugin task|sminos`).

**Verification call:** one architectural spec review (`doperpowers:adversarial-reviewer`,
focused on the thread-identity, store and lock contracts and on the gating's failure modes),
then `doperpowers:review-code` at `medium` on the finished branch.

## Outcomes & Retrospective

Pending.
