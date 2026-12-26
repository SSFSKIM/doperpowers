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
- [ ] Architectural spec review folded.
- [ ] M1 MAWS: a session's binding can be transferred (hub, endpoint).
- [ ] M2 sminos: a session's home, its transfer and its fence.
- [ ] M3 sminos: cargo and worktrees.
- [ ] M4 sminos: rest, gate, notice and revival.
- [ ] M5 sminos: the mover, its journal, preflight and recovery.
- [ ] Stage 1 proven on disposable sessions, both directions; independent review.
- [ ] Stage 1 installed on both Macs; the owner's chosen session moved.
- [ ] Stage 2: Linux.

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
| `stopped` | the process is gone, the last of the cargo goes over | start it here again |
| `offered` | B has everything and is asked to bring it up, gated | tell B it is off (or let B learn it), start it here again |
| `committed` | B is the home | go on: tell B until it has heard, fence A |
| `done` | A's copy is fenced and kept | – |
| `undone` | the session runs on A again, the owner was told why | – |

| B | What holds |
|---|---|
| `receiving` | cargo lands beside its place, visible to nothing |
| `ready` | the session's process is up at B and **gated**: no model request, no tool call, no delivery, no event of its own in a log |
| `live` | A's `committed` was heard: the gate opens, messages flow, agents are revived |
| `dropped` | A undid the move, or never committed: the process is stopped and what B put in place is taken back, whatever was there before restored |

[binding] B comes up gated *before* the commit, because the failures to expect at B (an untrusted folder, a
missing plugin, another model route, a copy started under a new id, no memory) are only seen by starting it. What
B must show before A commits: the same session id, the conversation's last row the one A stopped at, the options
in effect, every worktree clean against A's manifest, and the gate holding.

[binding] B learns the decision from A's word over ssh, from asking A, or from the `moved` event (X1) in its copy
of the project's log. A gated B with no word for `READY_WAIT` stops its process, keeps the cargo, and goes on
asking; it never decides by itself.

[binding] A move belongs to its journal, not to a process. The mover runs detached under a lock; `daemon run` on
each side takes up a journal whose mover is gone, and each step can be repeated.

### D2 · The way over, and who starts the session

- Bytes and the mover's control messages go over **ssh** (`sminos` verbs at B, JSON on stdin). The hub's peer RPC
  carries small frames of fixed shapes and would need MAWS changes for no gain; ssh is needed anyway for files.
- [binding] The session's process at B is started by B's `sminos daemon run`, never by the shell ssh opened: on
  macOS a Claude daemon first started over ssh runs without the login keychain, so `gh` and `git push` would fail.
- [binding] B's owner sets what may arrive: a `read_only` machine, or a permission mode above its ceiling, is
  refused in the check, before anything is copied.

### D3 · Rest: nothing cut in the middle

To be completed from the bridge probes.

[binding] A session waiting for its human at an open permission prompt or dialog cannot be brought to rest; the
move is not made, and says so.

[binding] What cannot travel is settled before the stop, or the move is undone and names it: device commands
taken by A and not yet answered, hosted replies and sheet presses not yet applied, a spawn still being launched.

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

[binding] The mover never overwrites a file at B that it did not put there itself, or that changed since. It says so in
the check. Shared places (`~/.local/share`, `/tmp`, a main checkout) are other sessions' too.

[binding] Rows, their order and their bytes are kept as they are; modification times are kept, except that a file so
old that a nightly job would compress it gets a time that is neither that old nor recent enough to look at work.

### D5 · Worktrees

[binding] A worktree arrives with its branch, commits that are on no remote, index, uncommitted, untracked and ignored
files, and a merge or rebase under way. A's worktree stays where it is, untouched.

- Objects go as a pack of what B lacks, the index's blobs included; files and the worktree's own git folder go as cargo;
  B's index is refreshed. B's result is compared with A's: `HEAD`, the branch, `git status --porcelain=v2`, the staged tree.
- Each clone gets the other as a git remote named after its machine, over ssh. Sessions in one clone read each other's
  local-only branches (785 such branches in Palladion's); with it `git fetch macbook` and `macbook/<branch>` serve the
  moved session, and `git fetch mini` its former neighbours.
- A branch that B has at another commit, or a worktree at that path the mover did not put there, or changed since, is a
  refusal in the check, never a merge or an overwrite.
- A main checkout is shared and is not carried. A session that works in one is told both commits and what is uncommitted there.
- A lock file inside one clone (Palladion's landing lock) excludes nobody in another clone. The check says it for a
  repository that is known to have one; the lasting fix belongs to that repository.

### D6 · Messages: heard once, in order

Every message to the session is an event in a log both machines hold; what decides is each writer's settled position
(`delivered/<session>.json`). So a move is exactly once if one machine at a time settles, and if what was settled but
never read is owed again.

[binding] The order is: A holds the thread back (`held:move`, owed, no attempt counted) → rest → stop → **A reads its own
transcripts to the end and owes again every event it had handed over that no conversation of the session holds**, main's
and each subagent's → the delivery records travel, with no record of arrivals (their offsets and process are A's) → B puts
them in place before the session exists there → B delivers only once it is live.
A transcript is the session's memory: an event absent from it is unknown to the session at B, however far it had got.

[binding] An agent's finished report that its parent had not read is owed in the same way.

[binding] A message to the session or `<session>.<agent>` keeps its address. The senders' machines route by the session's
home (D7), so nothing needs to be told to them.

### D7 · The home in the log

[binding, X1] A move is an event of A's under the session's own writer:

```json
{"kind": "moved", "session": "<id>", "thread": "<thread>", "home": 3,
 "to": {"machine": "<enrolled name>", "ref": "<machine ref>"}, "op": "<move id>"}
```

with `audience` and `policyRev` where the session's `state` events carry them. `home` counts the session's homes: absent is
0, each move adds one, and `joined` and `state` after a move carry it.

- **In sminos**, a session is where its highest `home` says. A `joined`, `state` or `retired` of a lower home changes nothing.
  Clocks of two machines cannot order this, a counter can.
- **At the hub**, a session id is bound to the first machine that shows it, so that no machine can take over another's session.
  That stays; the one thing that moves a binding is a `moved` event uploaded by the machine it is bound to. Without it the hub
  refuses every `joined` and `state` from B (*measured* in the hand-made move: 15 events refused).
- A writes it right after `committed`; it is also how a third machine, and B if ssh is down, learn of the move. B writes nothing
  of the session's until it has seen it in its own copy of the log, since the hub refuses what comes before it.

[binding] What sminos keeps of the session (thread or seat record, session record, sheet, names, bridge marks, channel positions,
join override) lives at its home alone: it leaves A in the step that fences it and is in place at B before the process starts.

[binding] The human's tasks stay on the board where they were assigned, which is that machine's store. A response reaches the
session through the log, as to any asker on another machine, and the notice names the open ones and how to read them.

### D8 · The fence

[binding] After the commit A's transcript and its job record are renamed into `$SMINOS_HOME/moved/<session>/<op>/`. Either alone lets
the engine start the session (*read*); without both, `claude --resume`, `attach`, `respawn`, the agents view, MAWS and `idle-restart`
find nothing. The subagents' folder and the rest stay in place: other sessions link into it, and it makes the way back short. The
rename is the first thing after the commit, and the wake lock is held from the stop until then.

[binding] Beside the files, `moved/<session>.json` says where the session lives. A session that starts on a machine whose marker says it
lives elsewhere does nothing and says where to find it: the last defence for a transcript somebody put back.

[binding] Nothing on A is deleted by a move. `sminos moves clean <op>` removes a kept copy once its session has lived elsewhere for a week.

### D9 · The session is told

To be completed from the bridge probes: how each loop gets the notice, and how agents at work start again.

[binding] The notice states facts, in this order: that the session moved, from where to where and when; which call was held or cut and
whether it ran; what of this agent's own did not come (background commands with their logs, monitors); what differs here (tools, hosts it
used that cannot be reached, versions); how to reach files on the old machine and that they are only there while it is awake; where the full
list is. Each agent gets its own part once, whether it goes on by itself, is started again, or is written to days later.

### D10 · The check

`--check` reads everything a move depends on and changes nothing: engine, plugin and model-route versions at both ends; the hub's and both
endpoints' knowledge of `moved`; B's policy, disk and memory; whether A and B reach each other by ssh; every item of cargo with its size;
clones and conflicts (D5); ssh hosts the session has used, tried from B; running background commands; lane, access and openness.

[binding] Refused, with the reason: a session MAWS runs (lane B, a released one included: MAWS owns its process); one open in a terminal (send it to
the background first); one whose access or shares are not the default (their proofs name the machine); a project without a hub (its log is on
one machine); a session already moving.

A move that starts has passed the check. What the check could only warn of is in the notice.

### Boundaries

- No change to how sessions run, deliver or restart when no move is under way, except the one below.
- **Included beyond the move:** the part that finds agents at work and starts them again also serves a plain restart. The engine restarts only
  subagents whose launch is in the conversation it loads, that is, since the last compaction (*read*, and it fits a real loss on the
  MacBook), so today older ones stay stopped and nothing says so.
- Not part of it: moving sessions MAWS runs, load balancing, a move of a session whose machine is off, copying logins.
- Unreachable for ordinary use until stage 1 is proven: the verb answers only where `SMINOS_MOVE_PREVIEW=1` is set.

## Contracts between the parts

**X1 (M1 owns; M2 consumes).** The `moved` event of D7, and:

1. *Hub:* taken from the machine the session is bound to, in its order within the upload batch, it binds the session to `to.ref`, an active
   machine of the org; from any other machine it is withheld as a foreign snapshot is. The policy row (audience, `policyRev`) stays.
2. *Endpoint:* the policy cache moves an entry on the same event from the entry's machine, live and on a rebuild, and two machines joined by such
   events are not "unbound"; the source's endpoint forgets what it remembered of the session as its own.
3. *Capability:* the hub says it takes `moved`, the endpoint passes that on to sminos beside its own, and sminos's check refuses a move where any of
   the three does not. An older reader ignores the kind.
4. *App:* a spawner or child shown on exactly one machine is found there whatever machine its origin names; messages the session sent its human before
   the move stay in the hosted inbox.

**X2 (M2 owns; M5 consumes).** The home's sminos state as one bundle: `hold`, `export` (after the stop, landings reconciled), `install` (at B, before the
process), `retake` (at A after a failed move), `fence`. Each idempotent by `op`.

**X3 (M4 owns; M5 consumes).** At A: `rest` and `release` for a session, and the list of its loops with id, parent, state, what each waits for, and the calls
held or cut. At B and at A after a failure: `gate` before the start, `open`, then the revival of a given list, answered per agent by evidence (new rows in
its transcript), not by the engine's word.

**X4 (M3 owns; M5 consumes).** `plan` (what, how large, conflicts), `copy` (repeatable, each pass smaller), `verify`, `place` at B, `take back`.

## Acceptance & Verification

Pending the review: the matrix of stage 1 (both directions; depth 1 to 3, forks, a waiting parent, long and background commands; several worktrees with
every kind of change; real sizes; peers writing throughout, counted; an open question and a task answered during the move; the network cut, the disk
filled and the mover killed in each state; the way back; a second move).

## Outcomes & Retrospective

Pending.
