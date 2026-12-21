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
- [x] (2026-12-21) Architectural spec review folded (adversarial-reviewer; sminos-dianosis on placement).
- [x] (2026-12-21) Store and verbs in sminos (`sminos_mine.py`), `task mine` forwarding, compaction re-injection
  (`smns-mine.sh`), nudge mod (`mine.tsx`), `mine` on the thin path, the hourly duty.
- [x] (2026-12-21) Whole-branch review (medium) folded.
- [x] (2026-12-21) Pull request: https://github.com/SSFSKIM/doperpowers/pull/943 (not merged).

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

**The sminos side is its own verb family**, `sminos mine …`, not part of `sminos task …`.
`sminos task` is the human's Task Board, and keeping the two apart keeps them distinct in help
text and in agents' heads.

**One file per thread**, at `$SMINOS_HOME/checklists/<thread>.json`, never inside the human
board's `tasks/state.json`.
- The checklist is private to its thread and shares nothing with the human board's door,
  outcomes or published types (`sminos/types/tasks/`). Folding it in would put every checkbox
  write under that board's lock and its versioned contract.
- The directory stays outside the ones daemon run's projection watches (`_HOME_DIRS` in
  `sminos_projection.py`). Otherwise every checkbox edit would wake the daemon's loop.
- Writes take the file's own lock and replace it whole, as the human board does. Readers take
  no lock.

**A thread lives on one machine**, so a per-machine store holds its whole life. sminos's
"move" is a move between projects, not machines (`moved_here` in
`sminos/skills/sminos/scripts/sminos.py`).

**Who may write.** A write resolves the caller's session to the thread it is the **current,
settled** occupant of (`sminos_threads.thread_of`, from `CLAUDE_CODE_SESSION_ID`). Each of the
following is refused with an exit and a one-line reason, and nothing is written:
- a provisional occupant, such as a background job that joined under its own id and has not yet
  been absorbed into the thread it continues;
- a former session of a thread;
- a session with no thread, such as a member MAWS launched.

sminos has no predicate named "provisional"; the one this feature uses is
`sminos_mine.provisional`: the session's own record is one an absorption could take
(`sminos_threads.absorbable`), its process is a background job, the record is no older than the
process (so a woken thread's own process is not provisional), and either another live thread's
session hands the job on in its transcript (read every call, never aged out, since the
reconciliation that absorbs it can come late) or the process is younger than `spawner_bound`
(the bound sminos already waits for a spawn's child, here for a late hand-off record). Past that,
a job no transcript names is a thread of its own. A thread with an open `advance` or `absorb`
entry is unsettled too, and every write checks its occupant again under the file's lock.

The reason: a provisional thread's file would be orphaned or collide when the hand-off absorbs
it (`sminos.py`'s absorption deletes the provisional record), and the next `done 1` would land
on the other list's `#1`. Reads (`list`) need no settled occupant.

There is no session-to-thread environment variable and no pointer file, because a hand-off
changes a session's thread and a cached pointer goes stale. Each call resolves the thread
afresh.

**Retention follows the thread record, not its end.** An end is reversible: returning a session
and refilling a seat lift the end on the same thread id.
- A thread's file is kept as long as its thread record exists, ended or not.
- The file is deleted only once the record is gone for good: purged, never merely ended or set
  aside as an archived human thread whose session can come back.
- The deleter is an hourly daemon duty beside `sweep_tasks` (`sminos_daemon.py`, via
  `override_duty`), not a hook in `sminos_threads.finish`, whose path is intricate. A missed
  purge costs at most an hour of a stale file.
- The duty takes the file's lock and rechecks the record under it before deleting. An
  unreadable record is never treated as a purge.
- Ids are never reused within a file's life, so a transcript's old `done 1` cannot close new
  work.

**Other cases.**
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
task mine list [--all] [--notes] [@thread]                 # open items; --all adds done and dropped
```

`--notes` appends each item's note to its line as ` — <note>`. That is the only way to read a
note, and it is how a checkpoint or a drop reason is recovered after a compaction or a
hand-off. The re-injection (D3) prints no notes, so injected lines stay short.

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
light session that never compacts is never nudged. A fresh occupant that inherits open items
(for example after a seat fill) falls under the first case and can be nudged without having
called `task mine` itself. That is intended: the open work is its thread's.

**The counter and the eligibility belong to the active main conversation, not to the process.**
- They are keyed by the session id the main loop is running. A `/clear` or an in-session
  `/resume` reuses the process with another conversation, and must start from zero with no
  compaction credited.
- They count only the main loop's own tool calls. Subagents and internal forks
  (`SMNS_INTERNAL`) don't count and are never nudged.
- A nudge counts as spent only when it is attached to a result the main model will see. An
  interrupted call, a denied call or a subagent's result does not spend the
  once-per-compaction nudge. `ask.tsx`'s delivery rule is the precedent.
- A cold restart of the process may forget the counter, but an in-process plugin reload keeps
  it.

**The nudge only names a command the session can run.** Before nudging, the mod confirms both:
- a `task` CLI that has `mine` is installed for the session (the sminos plugin is standalone).
  This is the guide's check for the task plugin (`sminos.task_plugin_path`: the engine's
  installed-plugins registry and `enabledPlugins`), plus `cli/mine.py` in that copy, read by
  `sminos mine status`. A PATH lookup cannot stand in: a hook's or a mod's PATH is not the Bash
  tool's, which alone carries the plugins' `bin/`;
- the session is the settled occupant of a thread on this machine.

An unavailable CLI, an unresolved thread, a timeout or a read error leaves it silent. A failure
is never read as "the list is empty".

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
  `sminos-dianosis`, doperpowers). That redesign's M9 removes only rollback levers and polling
  paths, so no verb family and no `$SMINOS_HOME` path used here collides with it (its answer of
  2026-12-21).
- `task` is Python 3.9 standard library only and imports nothing of sminos.
  `sminos_client.find()` is how it finds the CLI, and `human.py`'s forwarding is the pattern to
  copy. That includes passing the body through byte for byte and keeping sminos's exit codes.
- Latency target: under 0.3 s for a `task mine` call. On this Mac, importing sminos takes about
  185 ms and `thread_of` about 99 ms (it scans the live thread records), so a cold process is
  just over the target.
  - The route under it is the thin path: add the `mine` verbs to `sminos_thin.VERBS`, so daemon
    run's executor serves them from a child with sminos already imported, for about 40 ms plus
    the lookup.
  - That puts the verbs in E7's served set, so `test_thin.py`'s byte-for-byte case must cover
    them. Tell the sminos daemon redesign's thread (`sminos-dianosis`) when it lands.
  - `task list --human` takes 1.6 s, so don't copy its path.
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
2. **Kept by the thread, through a real hand-off.**
   - Exercise the job-joins-first lifecycle (`sminos/tests/test_threads.py`'s hand-off case), not
     only two static bindings.
   - While the job is a provisional occupant, `task mine add` is refused with its one-line
     reason and writes nothing.
   - Once the job is absorbed, `task mine list` shows the predecessor's open items unchanged,
     with notes readable by `--notes`, and `done 1` closes the predecessor's `#1`.
   - A session of another thread reads an empty list.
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
   - After a `/clear` or in-session `/resume` that follows a compaction, the new conversation
     gets no nudge.
   - A subagent's result or an interrupted call at the threshold neither carries nor spends
     the nudge.
   - With no `task` CLI that has `mine`, or no settled thread, there is no nudge even after
     compaction.
6. **Cost.** `task mine list` returns in under 0.3 s (`time task mine list`, on the thin path).
   A session whose thread has no items and that never compacts has none of this feature's text
   in its context, beyond the one `task --help` line if it reads that.
7. **Retention.**
   - An ended thread whose session returns, or whose seat is refilled, finds its list and its
     next id intact, both before and after the hourly duty has run.
   - A purged thread's file is gone after the next hourly duty.
   - A record that can't be read during the duty leaves the file in place.
8. Existing gates stay green: `task/tests/run.sh`, sminos's tests, `tests/mods/run-mods-tests.sh`
   and the `mods-types` gate. Each changed plugin gets its version bump
   (`scripts/bump-version.sh --plugin task|sminos`).

**Verification call:** one architectural spec review (`doperpowers:adversarial-reviewer`,
focused on the thread-identity, store and lock contracts and on the gating's failure modes),
then `doperpowers:review-code` at `medium` on the finished branch.

## Outcomes & Retrospective

Built as designed (2026-12-21), on branch `task-mine`:
- `sminos_mine.py` holds the store, the verbs, `remind` (D3), `status` (the nudge's read) and the
  hourly duty (`sminos_daemon.sweep_checklists`, beside `sweep_tasks`); `mine` is on the thin
  path. `task/cli/mine.py` forwards, reached through a fast path at the top of `main.py` that
  loads none of the ticket board's modules. `smns-mine.sh` re-injects; `mine.tsx` nudges.
- Measured: a served `sminos mine list` takes a median 0.071 s in a 31-thread test home
  (0.141 s on today's path); `task`'s front adds about 0.04 s. On this Mac, with the installed
  daemon still serving the older code, the branch's unserved `sminos mine list` takes 0.20 s and
  `task mine list` 0.29 to 0.38 s on a loaded machine. Item 6's served figure on the real
  machine waits for the plugins to be installed from the branch.
- Settled in execution: what "provisional occupant" means (D1); that the nudge's CLI check is the
  guide's installed-plugin check plus `mine` and a runnable `bin/task` (D4), since no hook or mod
  can read the Bash tool's PATH; that `start` refuses a done or dropped item (no reopen verb).
- The medium review found the writer's identity checked only before the lock, an open
  absorption read as settled, and the age bound standing in for a late reconciliation; all three
  are fixed and tested; a second round on the fixes found the under-lock check blind to an
  absorption begun meanwhile (the thread is now resolved again under the lock) and a throwing
  dispatch stranding the nudge's claim, both fixed and tested. Its call to restore the baseline's deletion at a thread's end was
  dismissed: the retention rule here is the design session's revision after the architectural
  review, not an execution change.
- The nudge's timing is pinned by mod tests against a stand-in engine only; no live session has
  exercised it (`tests/mods/live-*-check.py` would).
