# Moving a working session to another machine

> Owner's task to the session `session-mover`, 2026-12-26. One initiative across two repositories: the
> `sminos` plugin here, and MAWS's hub, endpoint and app (contract X1). Evidence behind the statements marked
> *measured* or *read* is in the ledger `docs/doperpowers/ledgers/2026-12-26-session-move-findings.md`.

## Purpose

**A person can send a working Claude Code session to another of their machines, and it goes on there as if
nothing had happened.** `sminos move <thread> --to <machine>`: the main agent and every subagent, at any depth,
go on where they were with their whole context; their worktrees, uncommitted work included, are there; whoever
writes to the session writes to the same address and is heard once; nothing runs twice; and if anything fails
on the way, the session goes on where it was. The owner's MacBook holds about 40 sessions in 32 GB and every
agent on it is slowed by it; spreading them is the lasting fix.

Two stages, one design: between the owner's two Macs, then to a Linux machine.

What to look at to see it work: `sminos move <thread> --to mini --check` says what would come, what would not,
and what the session would miss; without `--check` the session's row in `sminos list` and in MAWS changes its
machine within minutes, its subagents' transcripts grow again at the new place, and a message sent during the
move is answered from there.

## Progress

- [x] (2026-12-26) Findings of five investigations gathered (ledger).
- [x] (2026-12-27) Architectural spec review folded.
- [x] M1 MAWS: a session's binding can be transferred (hub, endpoint, app): MAWS PRs 1298 and 1299, released.
- [x] M2 sminos: a session's home, its transfer and its fence.
- [x] M3 sminos: cargo and worktrees.
- [x] M4 sminos: rest, gate, notice and revival.
- [x] M5 sminos: the mover, its journal, preflight and recovery.
- [x] (2026-12-27) First whole moves committed between the two Macs on the live rig; most of A1 to A8 seen once.
- [x] (2026-12-28) The assembled branch's review at xhigh (65 findings, triaged) mended; every scenario of A1 to A11 passed at least twice, and once more on what sminos 1.152.0 releases.
- [x] (2026-12-28) Stage 1 on both Macs with all of the owner's plugins, both directions, on disposable sessions; then the session the owner chose.
- [x] (2026-12-28) Stage 2: a container, a small rented host and a large one (Linux, x86-64), there and back, from either Mac.
- [x] (2026-12-28) What real sessions on a starved machine found, mended: 1.153.0 to 1.155.1 (Outcomes).
- [x] (2026-12-29) The first eight real sessions on a Linux host, at work there (Outcomes); what their moves showed, mended: 1.157.1 to 1.157.3.
- [x] (2026-12-30) What another program keeps for a session comes along (carriers, 1.154.0): first shown with a stand-in, now with the model gateway's own export and import (Outcomes).
- [x] (2026-12-30) Astra agents move in the middle of their work: their reasoning, the ends of their background commands and the output of a command just over come along (1.158.1, Outcomes).

## Design

### Terms

**Home**: the one machine a session lives on. **Source** (A) and **destination** (B) of one move. **Mover**:
the detached process on A that carries a move out, and whatever takes it up after a crash. **Rest**: no loop of
the session is in a model response or a tool. **Cargo**: what is copied. **Fence**: what keeps the copy left on
A from ever running. **Agent at work**: a subagent, fork or nested child that had something still to do when the
session came to rest, one that had ended its turn to wait for a child or a background command included.

### D1 · One home at a time, decided in one place

[binding] Every move has one commit point: **A's journal records `committed`**, written durably. Before it, A is
the home and can bring the session back by itself without asking anyone. After it, B is the home and A never
starts the session again, whatever B answers. Nothing else decides, so no failure leaves two homes, and only a
link lost in the instant of the handover leaves the session waiting (for the word, not for a person).

| A (`$SMINOS_HOME/moves/<op>.json`) | What holds | A crash or failure here |
|---|---|---|
| `checking`, `copying` | the session works; A copies ahead | forget the move |
| `resting` | new steps are held, messages are held back | release the hold; nothing was cut |
| `stopping` | written before the stop, with the exact process it means (pid, start, launch) and the lease it holds | look for that process first: alive, release the hold; gone, as `stopped` |
| `stopped` | the process is gone and the **fence is up** (D8); the last of the cargo goes over | take the fence down, start it here again |
| `offered` | B has everything and is asked to bring it up, gated | tell B it is off (or let B learn it), take the fence down, start it here again |
| `committed` | B is the home | go on: tell B until it has heard |
| `done` | the hub took the transfer (D7); A's copy is kept | – |
| `undone` | the session runs on A again, the owner was told why | – |

| B | What holds |
|---|---|
| `receiving` | cargo lands beside its place, visible to nothing |
| `ready` | the session's process is up at B and **gated** (D9): no model request, no tool call, no delivery, no event of its own in a log |
| `live` | A's `committed` was heard: agents are revived, then messages flow |
| `dropped` | A undid the move, or never committed: the process is stopped and what B put in place is taken back, whatever was there before restored |

[binding] B comes up gated *before* the commit, because the failures to expect at B (an untrusted folder, a
missing plugin, another model route, a copy started under a new id, no memory) are only seen by starting it. What
B must show before A commits: the same session id, the conversation's last row the one A stopped at, the options
in effect, every worktree clean against A's manifest, and the gate holding.

[binding] B learns the decision from A's word over ssh, from asking A, or from the `moved` event (X1) in its copy
of the project's log. A gated B with no word for `READY_WAIT` stops its process, keeps the cargo, and goes on
asking; it never decides by itself. When the word comes after that, it starts the session again and proves it again before it opens it.

[binding] A move belongs to its journal, not to a process. On each side one worker at a time carries it, under a lock and always started by that
machine's `daemon run`, so that the first start and the recovery are one path. A worker that takes up a journal it did not begin undoes the move
before `committed` and finishes it from there on. The decision to undo is written into the journal like the commit, and like it is never taken back: a journal
holds one of the two. Each step, and each step of the way back, can be repeated, the latter also where its step never ran. What the check
established about owners, policy, lane and openness is established again at the cut.

[binding] What the journal notes was done; whether it still stands is asked again before anything rests on it, since a process can end, or somebody start one, between
two steps. A process of the session that the move did not start is never ended by it: it is named, and the move waits or is undone. At B the home's mark (X2), behind which
nothing works, is up before anything lands that a process could be started on, and on the way back goes only once all of that is gone. Whatever is opened at B, the process
A had the proof of or one started since, is held to what A stopped at; files that differ by then undo the move before the commit, and are named to the session and the asker after it.
A process is meant by its pid and its start as the kernel keeps it: on Linux the boot and the ticks since, since what `ps` says there moves when the clock is set.
An undone move starts the session at A with the same options it stopped with, its permission mode included.

[binding] What cannot be told is not taken for nothing: a record that does not read, a process that does not answer, a mode nobody names are waited for, refused, or kept, never read as "none", since what follows
would pull the ground from under a session. A session whose permission mode is not known does not move, and B holds what comes up to its own policy by the process's word for its mode, not by the flags it was started with.
Nothing is told to the other end that a power cut could still take back: a state it acts on is on the disk, its directory entry included, before it hears of it.

A does not wait for B before it starts the session again: a B without A's `committed` never opens. B's hearing that the move is off is owed until it has heard, however long it is
away, and A's journal stays for as long: a B that is `ready` and finds no decision has no other end.

### D2 · The way over, and who starts the session

- Bytes and the mover's control messages go over **ssh** (`sminos` verbs at B, JSON on stdin). The hub's peer RPC
  carries small frames of fixed shapes and would need MAWS changes for no gain; ssh is needed anyway for files.
- The way in at B is `$SMINOS_HOME/moves/far`, a script `daemon run` writes with its own interpreter, PATH and home: a shell opened by ssh finds
  neither a new enough Python nor `claude`. A verb there only answers or leaves a word in the journal's folder; B's worker does the work.
- [binding] The session's process at B is started by B's `sminos daemon run`, never by the shell ssh opened: on
  macOS a Claude daemon first started over ssh runs without the login keychain, so `gh` and `git push` would fail.
- [binding] B's owner sets what may arrive: a `read_only` machine, or a permission mode above its ceiling, is
  refused in the check, before anything is copied.

### D3 · Rest: nothing cut in the middle

The mover first copies while the session works. When little is left to copy and no long command is running (it waits a while for
such a moment), it asks the session's bridge to come to rest:

1. A tool call made from now on is answered at once: it was not run, the session is being moved, make it again. The answer stands
   in the conversation before the stop, true whether the move succeeds or not. A call that waits on a permission prompt or a hook and has not begun
   is answered the same way. An agent's hand-over of its report passes.
2. A call that has begun runs on, up to the limit (10 minutes unless the caller says otherwise); then it is ended with words that say it had begun.
3. Each loop's next model request waits. That is rest: a response is whole, its calls are answered by rows of the conversation, nothing is running. It need not have come to that request: the engine makes
   one up for a minute and more on a busy machine with a person's plugins (*measured*), and makes it up again at B. No compaction starts; one under way is waited for.
4. What a loop was given and has not read (a message, a child's report, the end of a command) is named to the mover and given at B. Only a row of the loop's says that it has read something: the engine takes
   things out of its queue well before the row that brings them. So a loop that is owed something and still makes its request up is waited for until it stands there.
   A script of Astra's code tool that a call left open is owed too, and is the process's alone: as a rule its command is over and its output comes with the next `wait` (*measured*: any foreground command of
   more than 30 s). So its loop may ask for that, three requests at most, and nothing else is run for it meanwhile. One that is
   open still ends with the process, and its loop is told so: undoing the move instead would let a script its model never asks for again keep a session where it is for good.
5. The sealed answer is the one word on how the session stood, and it is true or it does not count: once the process is frozen, any row that says or brings something and lies on disk after the one the answer
   names for its loop means that it is let run and sealed again, three times at most; then the move is undone, and says which loop kept it.

[binding] The hold is on the *request*, never a call left pending: at the stop the engine loses a pending call with its whole response on the main loop,
and writes it as the person's refusal on a subagent (*measured*).

[binding] From the hold on, nothing is handed to the process: words given to a held loop are lost at the stop though the engine answers "delivered"
(*measured*). The bridge refuses deliveries as moving, sminos holds them back (D6) and falls back to nothing, and what reaches the engine without
sminos is kept in the move's folder and given after the move.

[binding] If something is still unread at the limit, it is given again after the move where the mover holds its text (an event in a log, a report, a command's end); where it does not, the move is undone.

[binding] The hold is a lease the mover renews; a hold whose mover is gone lets go by itself. The stop follows only on a fresh answer that every loop is at rest and that each loop's last
row is on disk, and that answer seals the hold for as long as a stop may take, so that no loop is let go under it.

- A session waiting for its human at an open question or dialog of the engine is not a session at rest: such a call has not begun, so it is answered as
  not run and asked again after the move. Questions on the question sheet are not affected; they travel (D7).

[binding] The stop freezes the engine first (SIGSTOP), compares the last rows once more, has the daemon retire the job, and then ends the process without its own shutdown. An ordinary stop kills the background
commands of subagents, though not main's (*measured*), and writes interruptions that never were. What that shutdown would have done and is needed is done by the move: helpers that do not end by themselves (monitors, MCP
servers) are ended by exact process; no hand-over record exists, so A after an undone move uses the same stand-ins as B. A mover that dies between the two signals leaves a frozen session, which its journal names and recovery thaws.

**Background commands** outlive this stop on A, and many only wait for a job elsewhere. [binding] They are left to run there, their paths untouched. At B each gets a **stand-in**: a background
command of the same agent that follows the one on A over ssh, shows its log, ends when it ends, and then names the files it wrote on A since the copy. So the agent that waits for it goes on waiting, is woken
by its end, and its parents wait on, all by the engine's own rules. Whose a command is, the transcript of its agent says; one that a script of Astra's code tool started is no call of any row's, and is
the agent's whose result named its task first. The engine's record of the originals does not travel, or the session at B would be told they had completed. Monitors and workflows
end with the process; the notice says how to start each again.

[binding] What cannot travel is settled before the stop, or the move is undone and names it: device commands taken by A and not yet answered, a message bound to A's installation, hosted replies and
sheet presses not yet applied, a spawn still being launched.

### D4 · Cargo

[binding] Everything lands at the same absolute path. Transcripts, tool results and running agents name absolute
paths everywhere, and rewriting history would also lose the prompt cache; so both ends have the same home folder
path, on Linux too.

What comes, found afresh at each pass because a session's transcript changes folder when it changes directory:

- the session's transcript, its folder (subagents, tool results, workflows), and what links in `subagents/` point
  to in older sessions' folders, at their own paths (11 of the 40 sessions on the MacBook are such copies);
- its job folder, whole: `tmp/` there is the agents' working space (6.0 GB of 6.5 in the largest). Not sockets,
  locks, or `adopt.json*`, the engine's handover of detached processes on one host;
- `session-env`, `file-history`, `tasks`, image and paste caches it references, `/private/tmp/claude-<uid>/<slug>/<id>`;
- settings files its launch flags name; the options in effect at the stop, stated explicitly, since defaults differ
  per machine;
- its worktrees (D5), and folders outside them that it used, up to a size the check shows; the rest is named in the
  notice with the command that fetches it.

[binding] The mover overwrites a file at B only if B's copy is known: put there by a move, or left there when the session moved away, and in either case unchanged since, against the record kept at that time.
Anything else is a refusal in the check. So the way back finds A's old worktrees and updates them, however much was done at B, and stops where somebody worked in one meanwhile. Shared places (`~/.local/share`, `/tmp`, a main checkout) are other sessions' too.

[binding] Rows, their order and their bytes are kept as they are; modification times are kept, except that a file so
old that a nightly job would compress it gets a time that is neither that old nor recent enough to look at work.

[binding] What another program on the machine keeps for the session comes through a door that knows nothing of it: a carrier, an executable the machine's owner puts under the same name at both ends
(`$SMINOS_HOME/moves/carriers/<name>`), is asked for it once the session's process is gone at A and gives it to its namesake before one is started at B. A carrier that fails, or stays busy past the minute they all have,
undoes the move, since the owner wants nothing lost rather than a move at any price; one that is not there at one end is named by the check and stops nothing. What it gives is private: through memory and ssh, never to a
disk, a log, the journal or an argument. The contract is `sminos_move_carriers.py`'s docstring.

### D5 · Worktrees

[binding] A worktree arrives with its branch, commits that are on no remote, index, uncommitted, untracked and ignored
files, and a merge or rebase under way. A's worktree stays where it is, untouched.

- Objects go as a pack of what B lacks, the index's blobs included; files and the worktree's own git folder go as cargo;
  B's index is refreshed. B's result is compared with A's: `HEAD`, the branch, `git status --porcelain=v2`, the staged tree.
- Each clone gets the other as a git remote named after its machine, over ssh. Sessions in one clone read each other's
  local-only branches (785 such branches in Palladion's); with it `git fetch macbook` and `macbook/<branch>` serve the
  moved session, and `git fetch mini` its former neighbours.
- A branch that B has at another commit, or a worktree at that path, is a refusal unless it is as the last move left it (D4); never a merge or an overwrite. One exception: a branch B has checked out nowhere, at a commit that the session's own branch goes on from. It goes forward to the session's, as a fetch would take it, and an undone move puts it back.
- A command left running on A may write while the last pass reads. B must equal what the pass read, each file whole and git's own state consistent (no lock held); what is written later is A's, and the stand-in names it.
- A main checkout is shared and is not carried. A session that works in one is told both commits and what is uncommitted there.
- A lock file inside one clone (Palladion's landing lock) excludes nobody in another clone. The check says it for a
  repository that is known to have one; the lasting fix belongs to that repository.

### D6 · Messages: heard once, in order

Every message to the session is an event in a log both machines hold; what decides is each writer's settled position
(`delivered/<session>.json`). So a move is exactly once if one machine at a time settles, and if what was settled but
never read is owed again.

[binding] The order is: A holds the thread back (`held:move`, owed, no attempt counted) → rest → stop → **A compares what it handed over with its own transcripts, read to the end**: an event that the conversation
it was meant for (main's, or that subagent's) does not hold is owed again, one that it holds is settled, whatever the record said → the delivery records travel, with no record of arrivals (their offsets and
process are A's), and replace whatever B kept of an earlier stay → B puts them in place before the session exists there → B delivers once it is live and its agents are revived, and from each log (the
project's, each channel's) only once B holds all that A held of it at the cut, so that a log that lags cannot let a later message pass an earlier one.
A transcript is the session's memory: an event absent from it is unknown to the session at B, however far it had got. The same comparison is made when a move is undone.

[binding] An agent's finished report that its parent had not read is owed in the same way.

[binding] A message to the session or `<session>.<agent>` keeps its address. The senders' machines route by the session's
home (D7), so nothing needs to be told to them. One to a nested agent waits until its tree is revived: a message that starts it alone would send its report to the wrong agent (D9).

### D7 · The home in the log

[binding, X1] A move is an event of A's under the session's own writer:

```json
{"kind": "moved", "session": "<id>", "thread": "<thread>", "home": 3,
 "to": {"machine": "<enrolled name>", "ref": "<machine ref>"}, "op": "<move id>"}
```

in the writer stream its `state` events go to; the endpoint adds audience, `policyRev` and signature as it does there. `home` counts the session's homes: absent is
0, each move adds one, and every event of the session's own about its membership or state (`joined`, `state`, `retired`, `channels`) carries it after a move.

- **In sminos**, a session is where its highest `home` says. A `joined`, `state` or `retired` of a lower home changes nothing.
  Clocks of two machines cannot order this, a counter can, in whatever order the events arrive. B states the session's channels again after its `joined`, their boundaries kept.
- **At the hub**, a session id is bound to the first machine that shows it, so that no machine can take over another's session.
  That stays; the one thing that moves a binding is a `moved` event uploaded by the machine it is bound to, with a higher `home` than the
  hub has seen. Without it the hub refuses every `joined` and `state` from B (*measured* in the hand-made move: 15 events refused).
- A writes it right after `committed`; it is also how a third machine, and B if ssh is down, learn of the move. B's events under the session's writer are written at once but not uploaded until B
  has seen A's `moved` in its own copy of the log, since the hub refuses what comes before it.
- [binding] The hub is no part of the decision, so the check leaves it nothing to refuse: the session's latest `state` from A was taken (it is bound to A), B's `ref` is active, `home` is above every one seen.
  Should it refuse all the same, the session stays at B and works; A keeps its member row and its right to try again, and the owner is told that other machines show the old place.

[binding] What sminos keeps of the session (thread or seat record, session record, sheet, names, bridge marks, channel positions,
join override) lives at its home alone: from the stop A holds it still, it is in place at B before the process starts there, and it is set aside at A with the commit.

[binding] The human's tasks stay on the board where they were assigned, which is that machine's store, and that board follows its asker: a response given during or after a move is owed until it has reached the
session, or the subagent that asked, at its home, through the log; the task keeps the thread from expiring as before. The notice names the open tasks and how to read them.

[binding] What the human answers to something the session sent from A (a reply to an older message, from any device) is taken by A, which holds the message, and passed on to the session's home. An answer on the
question sheet goes to the sheet, which has moved; a press on its old card is refused in words that say where it is.

### D8 · The fence

[binding] Once the process is gone, before anything is offered to B, A's transcript and its job record are renamed into `$SMINOS_HOME/moved/<session>/<op>/`, and A looks once more that nothing holds the session.
Either file alone lets the engine start the session (*read*); without both, `claude --resume`, `attach`, `respawn`, the agents view, MAWS and `idle-restart` find nothing. An undone move renames them back; the commit makes it
stay. The wake lock is held over the whole time. The subagents' folder, the job's `tmp/` and the worktrees stay in place: commands still run in them, other sessions link into them, and they make the way back short.

[binding] Beside the files, `moved/<session>.json` says where the session lives. A session that starts on a machine whose marker says it
lives elsewhere does nothing and says where to find it: the last defence for a transcript somebody put back.

[binding] Nothing on A is deleted by a move. `sminos moves clean <op>` removes a kept copy once its session has lived elsewhere for a week, and only while it lives there by that very move and no other move of it is under way.

### D9 · Going on: gate, notice, revival

[binding] At B, and at A after an undone move, the session starts gated: the bridge holds the restart of agents, every model request and every tool call until the
decision (D1), and says that it holds. A process whose bridge does not say so is stopped.

[binding] The gate fails open where the plugin does not load, so a process without it must find nothing to do: what the engine would restart by itself (its hand-over record, and agents at work as it recognises them) is not
there for it to find, and the mover starts everyone itself. For the agents that is their transcripts' age: the engine passes over one untouched for 48 hours (*measured*), so before each start they
are given a time of 60 hours ago; rows an ungated process wrote are dropped with it, main's transcript being put in place afresh. The check proves at B, with a throwaway session in the same folder under the same options, that the gate holds there. The plugin's shell hooks say and write nothing
while a session is gated.

[binding] Then every agent that was at work goes on, whatever its depth, and each one's report goes to the agent that is waiting for it. The engine does neither on its own:
it restarts only main's direct children, only those whose launch is in the conversation it loads, and never continues main (*measured, read*); under a gate its own restarts are refused, so there is one way. The mover's list of loops taken at rest
(X3) decides who goes on, not the engine's.

- First the tree, then the mail: agents are live again under their real parents, and stand-ins run (D3), before a message is delivered.
- From the top down, siblings side by side: an agent whose descendant is at work is made live first, by a message from its own parent; its child is messaged *as that parent*, which makes the child's report
  go to it. Main goes on as soon as each of them has begun a turn and its own stand-ins run; its word of the move is the first thing it takes in, and a message to an agent still being brought back is refused with the word to send it again in a minute. One that had only been waiting has its turn ended without a model request, and is back where it was, waiting. Each that worked is
  let go once those above it wait. (*Measured* to depth 3.
  A message from main to a grandchild works too, but its report then goes to main and its parent waits for ever.) A parent of a custom type that may not send messages cannot do this: its child goes on under main, and the
  mover hands the report to the parent, which waits on a stand-in command.
- Main gets one prompt if it was in the middle of a turn, none if it was waiting or idle.
- A finished agent stays finished; its report that nobody had read is given to its parent (D6).
- [binding] Whether an agent goes on is told by its transcript, not by any answer of the engine: a model response after the revival for one that worked, a wait on something alive for one that waited. One that shows neither is
  tried once more and then named to its parent, and to the owner.

**The notice** states facts, in this order: the session moved, from where to where and when; what of this agent's own did not come (commands still running on A, monitors); what differs here
(tools, hosts it used that cannot be reached from here, versions, other neighbours in the clone); how to reach files on the old machine, and that they are there only while it is awake; where the
full list is. A call that was held or cut needs no word here: its answer says it. Each agent gets it once, with its own part: main and agents that go on with the first request after the move, a finished
one when somebody writes to it, days later or not. Costs no extra model request except where the engine offers no other way.

### D10 · The check

`--check` reads everything a move depends on and changes nothing: engine, plugin and model-route versions at both ends; the hub's and both
endpoints' knowledge of `moved`; B's policy, disk and memory; whether A and B reach each other by ssh; every item of cargo with its size;
clones and conflicts (D5); ssh hosts the session has used, tried from B; running background commands; schedules (one that comes due during the move fires after it, once); lane, owners, access and openness.

[binding] What a session cannot do without is asked of B itself, and its lack refuses: a model that answers there, by the settings in force (an administrator's over the user's), asked for its list of models, which costs
nothing; the session's own model, where only A's route has it; bash or zsh; git 2.36; on Linux, a daemon that outlives the user's last login. The trial session shows none of these: it makes no request. The model is asked for
again at the cut, since past the commit nobody could be told that none answers.

Between two kinds of machine, what whoever works in the session will find different is said before the move and in the notice, a sentence each: the other system's command-line tools, file names that differ in case alone, the
processor, folders with something compiled in them (they come, and are of no use until built anew), programs and models that are not there, a repository whose `devenv up` has not run, another shell.

[binding] A session does not leave a person's Mac for another kind of machine that could not send it home (no ssh from there, or this Mac's own policy against it): it would be out of their reach. Between two Macs, and on
the way home, that is told and does not refuse.

[binding] Refused, with the reason: a session MAWS runs (lane B, a released one included: MAWS owns its process); one open in a terminal (send it to
the background first); one whose access or shares are not the default, or whose owners would not be the same people at B (`@machine` means the machine's own); a project without a hub (its log is on
one machine); a session already moving.

A move that starts has passed the check. What the check could only warn of is in the notice.

### Boundaries

- No change to how sessions run, deliver or restart when no move is under way, except the one below.
- **Included beyond the move:** after a plain restart, sminos's notice of subagents left behind also names main's own that the engine did not start. The engine
  looks for launches only in the conversation it loads, that is, since the last compaction (*read*, and it fits a real loss), so today older ones stay stopped and nothing says so.
- Not part of it: moving sessions MAWS runs, load balancing, a move of a session whose machine is off, copying logins.
- Unreachable for ordinary use until stage 1 was proven: through 1.154.0 the verb answered only where `SMINOS_MOVE_PREVIEW=1` was set.

## Contracts between the parts

**X1 (M1 owns; M2 consumes).** The `moved` event of D7, and:

1. *Hub:* taken from the machine the session is bound to at the event's place in the upload batch, when `to.ref` is another active machine of the org and `home` is greater than every one
   recorded for the session; the binding becomes `to.ref`, audience and `policyRev` stay. Otherwise it is withheld as a foreign snapshot is (`refused not-reachable`, the position in `have.withheld`),
   and nothing changed: A may write another with the same `home`. Taken is: `have[writer]` has reached it and it is not withheld.
2. *Endpoint:* the policy cache moves an entry on the same event from the entry's machine, live and on a rebuild; the source's endpoint forgets the session as its own once the hub's `have` says the event was taken. For the rebuild,
   `snapshots` pages of a sminos that lists the capability carry every stored `moved` of the project, its own machine's included except withheld ones.
3. *Capability `moved`:* in sminos's hello; in the endpoint's welcome in answer to it; and `hub_takes_moved: true|false` in the `org` frame while the standing hub connection takes it. The check asks for all of it at
   both ends (B's over ssh). Anything absent is an older side: no move.
4. *Order at A:* `moved` is uploaded while the session is still among A's member rows; `gone` follows once the hub took it. The hub sends `have` only in answer to a project's `hello`, so A sends that hello again after the upload, until the `have` covers the event. A rebuild counts only transfers the hub took. B's snapshots go on from A's `policyRev`.
5. *App and inbox:* a spawner or child shown on exactly one machine is found there whatever machine its origin names; messages the session sent its human before the move stay in the hosted inbox and
   stay answerable: A's endpoint judges a reply by the owners the session left with and hands it to A's sminos, which asks `press?` there first (B's endpoint cannot judge a press made to A) and passes it on (D7). An answer on the
   old card of a question sheet is refused at once, naming the machine.

**X2 (M2 owns; M5 consumes).** The home's sminos state as one bundle: `hold`, `export` (after the stop, landings reconciled), `install` (at B, before the
process), `retake` (at A after an undone move), `transfer` (the `moved` event, the member row, what is set aside), and the marker of D8. Each idempotent by `op`.

**X3 (M4 owns; M5 consumes).** Bridge operations on a running session: come to rest (answers at once, is polled, a lease), let go, and the list of its loops with id, parent, type, depth, state, what each
waits for, last row, calls held or cut, commands and monitors each owns. A file the plugin reads before anything can run: the gate for this session, the list to revive, each loop's notice. Operations on a gated
session: what it is (session, last rows, options, that it holds), open, and the state of the revival per agent, by evidence.

**X4 (M3 owns; M5 consumes).** `plan` (what, how large, conflicts), `copy` (repeatable, each pass smaller), `verify`, `place` at B, `take back`.

## Acceptance & Verification

Everything on disposable sessions the mover's builder starts; never on anybody's running work. "Same" is judged by codewords said in the conversations, by counting messages, by the agents' own logs of what they
ran, and by comparing files; never by asking an agent for its reasoning.

| # | What is shown | Where |
|---|---|---|
| A1 | A session with main at work, a plain subagent, a fork, and a chain to depth 3 whose upper agents only wait, moves; every one goes on, each report wakes the agent that waits for it, no command runs twice or is lost, codewords from before the move are known, id, name, mode, model and effort are the same | mini → MacBook and MacBook → mini |
| A2 | Subagents launched before main's last compaction go on too | live |
| A3 | A command longer than the wait, one within it, a monitor, and a background command that writes files and ends after the move, on which a nested agent alone waits: each agent hears exactly what became of its own | live |
| A4 | Two worktrees and a subagent's own: branches with local-only commits, staged, unstaged, deleted, untracked, ignored files, a half-done merge: equal at both ends; a conflicting branch or path at B is refused in the check and nothing at B changed | live and hermetic |
| A5 | Two writers send numbered messages to main and to a subagent every few seconds from before the check until after the end, from A, B and through a channel: each arrives once, each sender's in order; so do messages, a child's report and a device's message queued just before the hold. An answer on the question sheet, a reply to a message sent from A and one to a task that a nested agent assigned, given during the move and after it, arrive once | live |
| A6 | A session as large as the real ones (main transcript over 100 MB, thousands of subagent files, links into an older session's folder, gigabytes in its job folder) moves; the time it stands still is measured and reported | live |
| A7 | In each state of D1 and between the durable writes of each step, one at a time: the mover killed or paused beyond its lease, the link cut, B's disk full, B refusing, B's process failing its proof, B's plugin missing, B's engine choosing another id, A's daemon restarted, the hub cut or refusing. Before the commit the session runs at A again with nothing missing and the owner is told why; after it, it runs at B. At no instant do two copies act, counted from both ends' records | hermetic, and live for the link, the disk and the kill |
| A8 | Moved back after new commits and uncommitted work at B; moved a second time before the logs have caught up; a worktree changed at A meanwhile is refused, not overwritten | live |
| A9 | On A from the stop on, and afterwards: `claude --resume`, `attach`, `respawn`, a message, the agents view and MAWS start nothing; the transcript put back by hand starts a session that says where it lives | live |
| A10 | `sminos list`, `who`, AgentRegistry from A, B and a third machine, StopThread from A, a spawner's and a channel's view, a scheduled prompt, MAWS's row, transcript and Peers tool are right after the move | live, on a hub with X1 |
| A11 | The model request after the move continues the last one before it, row for row, and reads the cache where both ends use one account; the cost is measured where they don't (each loop's whole prompt written once) | live |
| A12 | Stage 2: A1 to A9 with a Linux host at B, then back | container or free host, then the owner's |

Costs a person would feel are part of the result: how long the session stood still, how many extra model steps the move took, what was not carried.

Review: one architectural review of this document; each part's branch with doperpowers:review-code at `high` (they change delivery and ownership rules), the assembled stage 1 at `xhigh`. Gates run in CI. The first real session is the
owner's to choose, after A1 to A11.

## Outcomes & Retrospective

A session with agents at work at any depth goes from one machine to another and works on: the conversations, worktrees with
their uncommitted work, files, messages, questions, schedules and running commands of A1 to A9 come over, no command of
some thousands ran twice or was lost, and a move that fails leaves the session at work where it was.

**What a person feels.** The session works on while it is copied. It then stands still for 15 to 45 s between two Macs, one of them
at a load of 300 to 500; 17 to 38 s between a calm Mac and a Linux host; 110 to 440 s an agent off a Mac so busy that an ordinary step
takes minutes there. A command under way is waited for up to the limit (10 min unless said otherwise) and counts on top. 0 or 1 extra
model step for each agent. Copying goes at 2 to 4 MB/s; a second move sends only what changed (1.2 GB in 40,008 files: 7 min there,
2 min 20 s back).

**Astra's reasoning** is kept by the model gateway and not by the session. Until that had an export and an import, an agent lost its earlier reasoning once at
each move to another gateway. With the carrier it comes: one session with three Astra agents at work, main among them, went from the MacBook to the mini, on to Linux, back to the MacBook and
to Linux again, and the first request of each after every move held all the reasoning its transcript had (up to seven items; none removed in 134 requests, by both gateways' records).
Such agents run their commands from inside scripts of a code tool, which no earlier test had met in a move. A first session of that kind (two agents, each with a background command) had the subagent wait for an end that main was
told of. After 1.158.1 the same work went from a Mac to Linux and back: at each stop both agents had a command of 75 s under way and fetched its output in the hold, which cost one request each, and each was
told of its own background command within about a second of its end on the other machine.

**What does not come.** A compiled program between two kinds of machine. A plugin or program the other machine lacks: the check names it.

**What real sessions found that the rig had not.** All of it came from a source machine at a load of 200 and more, or from what other
people's tools do to a session, and each cost the session nothing but a move called off:

- a session's bridge can take over 20 s for one answer, and its process can stand still for a minute: a question may
  now take a minute and is asked again, and the hold outlasts two minutes without a renewal (1.154.0, 1.155.0);
- a plugin update makes an idle session load its plugins again, and the module, new, knows nothing of a main agent that waits for its
  agents. The mover then goes by what main's transcript says, for one look at a time (1.155.1). Shown live by updating the plugin under
  such a session and moving it: 51 s in all, 23 s of them for its agent;
- the check has to say what the session will miss at the other end in the words of its own work, or nobody reads it.

**The first evening of real sessions on a Linux host.** Eight sessions of a day's to a week's work went from two Macs to a rented machine of
8 cores and went on there; those that answered miss nothing they had been promised. The largest had 13 agents at work, more than 1000 folders and 13 GB.
They stood still about a minute, two of them 10 and 12 min, nearly all of it waiting for commands of their agents. What they found:

- **the home line decides, not the mover**: two Macs behind one Wi-Fi send about 2 MB/s each, so a session with 10 GB takes well over an hour, and the
  copies together with the model requests fill the line until name lookups fail. More copies at once bring nothing;
- **a clone at the destination that other sessions share changes during the copy**: a folder that another session's move put there
  meanwhile (1.157.1) and a branch that the destination has only at an older commit (1.157.3) undid moves after an hour of copying;
- **a session with a dozen agents is never still**: worktrees come and go under every look (1.157.3), and it has thousands of folders, more
  than a program may hold open files (1.157.2). The rig's sessions had one agent of each kind and a hundred folders;
- **a move that is undone late has to be cheap to try again**: the copy stays at the destination for a day now, and the next try goes on from it (1.157.2);
- **some of it is for the person to weigh, not the mover**: a session that mostly waits for other machines loads its Mac so little that
  moving it brings less than the copy costs. Asked, nine of ten said so.

**What was learned for the next such thing.** The rig with a home, hub and disk of its own, and agents that log every command, made
"exactly once" countable, and paid for itself in the first night. What it could not stand in for was an overloaded machine with everybody's plugins: a move is worth showing there early. A move is only as good as its undoing: of the
moves that failed on real sessions, none lost anything, and that is what made it possible to go on trying.
