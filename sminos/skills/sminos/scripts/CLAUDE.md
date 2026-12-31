# sminos/skills/sminos/scripts/ — the sminos CLI, the daemon and its uplink

Paths are named from `sminos/`. A module's docstring states how it works and the rules that bind it; the spec it cites says why. This file names the places that bite and where their rules are written.

## Modules

- `sminos` — launcher of `sminos.py`, through `sminos_cli.py`, which imports it so its bytecode is cached (its docstring says why; `daemon run` and its uplink run through it too, `sminos.run_imported`).
- `lib.sh` — sourced shell half: registry root and host/boot identity for the board's dispatchers.
- `sminos.py` — the CLI and core: projects, members, seats, the log, delivery, derive, find.
- `sminos_daemon.py` — `daemon` verbs: `daemon run` (its loop is `sminos_loop`), the one-shot `daemon tick`, git mirror, duties, sweeps, the service.
- `sminos_doors.py` — a keyed door's ledger under `$SMINOS_HOME/doors/<door>/`: each key applied once, its lock and K2's table (FV3), shared by the channel and words doors.
- `sminos_agent_threads.py` — detached worker for `SpawnThread` (`spawn --thread`, `thread-worker`, two-phase `thread-ack`, `duty()` sweep) and `sminos env` (`ListEnv`).
- `sminos_registry.py` — read-only `sminos registry -` CLI door (`all`, `threads`, `subagents`, `channels`, `who`) under `sminos.LISTING`.
- `sminos_arrival.py` — whether a message written to a session's inbox entered its conversation: a ledger a session under `$SMINOS_HOME/arrivals/`, the evidence of a loss, the resend, the hold-back and the owner's notice of a queue nobody empties.
- `sminos_archive.py` — a hub project's log archived to its git remote by the designated machine.
- `sminos_audience.py` — which writer stream an event goes under, from the endpoint's audience frames.
- `sminos_bridge.py` — the bridge mod's child serving a session's endpoint socket, and `sminos watch`. The child is one per session for its life, so it runs without sminos.py: `work_done` hands what needs it to the executor, in a form (`WORK_V`) that older children and newer daemons must agree on.
- `sminos_light.py` — the few functions of sminos.py the child runs on, any other name importing sminos.py; a function changed in one is changed in the other.
- `sminos_home.py` — a session's move, contract X2: what sminos keeps of the session taken out at one machine and put in place at the other, step by step, and who asks after one that left. The one writer of its marker.
- `sminos_marker.py` — that marker (`$SMINOS_HOME/moved/<session>.json`): where the session lives, read by anything, hooks included, with the standard library alone.
- `sminos_landing.py` — which of the messages handed to a session its conversations hold, and its delivery record made to say so.
- `sminos_http.py` — the request handler of the child's servers, http.server's interface without its 4 MB of imports.
- `sminos_channels.py` — declared channels: registry, roster, placement, delivery, the `channel` verbs.
- `sminos_channel_act.py` — `sminos channel act`, the door of the owner's channel acts from a surface; its docstring states how each act finds its own effect again.
- `sminos_chart.py` — the project families drawn as boxes, pure.
- `sminos_codes.py` — canonical JSON and base64url, byte for byte as the desk writes them.
- `sminos_control.py` — the control verbs (steer, interrupt, decide, answer, …) and a delivery's last hop.
- `sminos_fork.py` — forks of a session (btw, fork agent, headless) and find's fresh model call; no verb.
- `sminos_handoff.py` — delivery across a background fork: the journal’s transfer and the evidence of a push the job missed. A carried event’s local delivery position (`sminos.position`) is not its log writer: the signed event and the address named in outcomes stay as written.
- `sminos_holder.py` — the bridge child's gate client on MAWS lane B's holder socket, relaying to the mod.
- `sminos_holder_deliveries.py` — per-process gate/legacy mode and durable delivery receipts.
- `sminos_hub.py` — `hub` verbs: this machine's org identity as its endpoint gave it.
- `sminos_hublog.py` — one hub project's log plane over RL10: hello vectors, uploads, intake.
- `sminos_jobs.py` — subagents, background jobs and MCP status, from transcript rows and the bridge's and engine's facts.
- `sminos_marks.py` — Python port of to-human's `<message>` parser (`tests/marks_parity.py`).
- `sminos_media.py` — a desk upload's files, written link-safely under the session's directory.
- `sminos_move.py` — `sminos move` and `moves`, and the telling of whoever asked (`docs/doperpowers/specs/2026-12-26-session-move-design.md`).
- `sminos_move_journal.py` — a move's journal under `$SMINOS_HOME/moves/`, one an end: its states, the one lock of its worker, the words others leave it, and its fault points. Read its docstring before adding a state or a step.
- `sminos_move_worker.py` — the process that carries a move at each end, started by `daemon run` (`sminos_daemon.move_starts`) and by nothing else; its docstring says what each end may rest on. `tests/test_move_worker.py` cuts it at every fault point.
- `sminos_move_parts.py` — the parts as the worker calls them, each bound to its module; a test puts its own in its place (`SMINOS_MOVE_PARTS`).
- `sminos_move_link.py`, `sminos_move_far.py` — one end's calls to the other over ssh, and what a machine answers there (`$SMINOS_HOME/moves/far`, which `daemon run` writes).
- `sminos_move_check.py` — what `sminos move --check` looks at and says, and the destination's answer about itself; its docstring says why ssh's configuration is read here and never run.
- `sminos_move_machine.py` — what a machine gives a session beside its files, asked at both ends by the check: the settings in force (an administrator's over the user's), whether a model answers from it, its shell, what a login's end takes with it on Linux.
- `sminos_move_process.py` — which process one is, for everything a move does to one: whatever signals, ends or notes a process there goes by a name of this module's, never by a pid or by `same_process`, which guesses. Standard library only, Python 3.9.
- `sminos_move_carriers.py` — the door for what other programs of a machine keep for a session: executables its owner puts at `$SMINOS_HOME/moves/carriers/<name>`, asked to `export` and `import` when the session moves. Its docstring is their contract; nothing here knows what they carry, and their bytes never touch a disk.
- `sminos_move_rest.py` — a session's move, contract X3 before the stop: a working session brought to rest over its bridge, and its process ended without the engine's own shutdown, so that its background commands run on. Its docstring says why, and what a mover that died in `stop` calls.
- `sminos_move_gate.py` — X3 after the start: the gate and its plan, the proof, what became of each agent, `prove` for the check.
- `sminos_move_follow.py` — a stand-in: an agent's background Bash that follows a command left on the other machine. Standard library only, run by path; its docstring holds the order's format and what silence means.
- `sminos_peer.py` — peer-machine RL2 RPC client (`rl10.json` `peer-hello` door, `spawn --on <host>`, remote `halt`/`retire`, `peer-query` + atomic `peer-tombstone` recovery) and isolated target executors (`--exec-spawn`, `--exec-stop`).
- `sminos_move_cargo.py` — a session's move (`docs/doperpowers/specs/2026-12-26-session-move-design.md`), contract X4: plan, copy, fence, final and what follows, and the copier's source end. Its docstring lists the functions the mover calls. It and the four below import nothing of sminos.py and run on Python 3.9.
- `sminos_move_find.py` — what a session is made of on this machine: the units of the cargo, its worktrees, the folders its calls name.
- `sminos_move_git.py` — a worktree's git side when its session moves: commits the other clone lacks, branches, the two states compared.
- `sminos_move_landing.py` — the destination's end (`sminos move-cargo`, private): the stage, what may be replaced (`judge`), and the placing that is whole or undone. Read its docstring before changing what a step does or when an entry counts as proved.
- `sminos_move_wire.py` — both ends' frames, how a file is known, what of a folder never travels (`left_out`).
- `sminos_fate.py` — what became of a message, for each recipient (X11): the evidence kept at the recipient's machine, the `fate` event that carries it back, what the sender may be told of it, `sminos fate`, the notices, and the listing MAWS follows (`types/fates/`).
- `sminos_undelivered.py` — the listing of the person's own messages given up on, which MAWS watches (`types/undelivered/`).
- `sminos_outcomes.py` — outcomes of delivering events written outside this machine, recorded for the hub.
- `sminos_owed.py` — versioned files of what the uplink still owes the hub across restarts.
- `sminos_plane.py` — the session plane: presence, subscriptions, transcript indexes and their warmer.
- `sminos_point.py` — where a conversation stands (`{name, mark}`), read from its transcript, for a device that compares it with what it was told before (MAWS's RW6); its docstring says what moves each and what is not said.
- `sminos_projection.py` — `daemon run`'s projection of the machine kept from facts (the events spec, `docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md`): coverage and recovery, the session layer, the waiter thread, `daemon/waiter.json`, the nudge's writer pass.
- `sminos_members.py` — the projection's member layer (the events spec's M2): per-writer cursors over every project's log, each session's `_projection` row kept from them, member rows through `sminos.view_parts` (view_of's own rule), the addressed index delivery reads (`Delivery`, `ProjectedLog`), addresses, bindings and departures.
- `sminos_loop.py` — `daemon run`'s loop on the projection (the events spec's M3): facts, obligations and deadlines instead of the tick, delivery on worker threads, git and the slow passes on a side thread. The one-shot `daemon tick` runs the tick.
- `sminos_feed.py` — the projection's baseline and deltas from `daemon run` to the uplink over `daemon/feed.sock` (the events spec's M4, E8), and the uplink's own read-only projection when no provider answers; its docstring states the contract.
- `sminos_thin.py` — the CLI's half of the thin path (the events spec's M6, E7): `say`, `who`, `list`, `registry` and `record` handed to `daemon run`'s executor over `daemon/cli.sock`, today's path when refused; imports nothing of sminos.py.
- `sminos_executor.py` — the thin path's server: the forkserver `daemon run` keeps (one child per call runs today's `sminos.main` in the caller's context), its `Layer` (the member layer kept read, which a child's listing draws every view from), and `Served` / `Queries`, a served say's resolution and delivery asked of the loop over `daemon/query.sock`. Its docstring states the acceptance boundary (`go`), what a child refuses, and the one intended difference (no reconciliation of its own).
- `sminos_poke.py` — a writer's hint about its own write (the events spec's poke datagram, E8): its shape, a reader's rules, sending that never blocks.
- `sminos_policy.py` — the machine's policy (read_only, ceiling, auto_trust, check_arrival) and its known checkouts.
- `sminos_profile.py` — `daemon profile`: a live loop profiles itself on request.
- `sminos_records.py` — each session's machine-held record: owners, origin, inference, access.
- `sminos_release.py` — a lane B session MAWS released to save memory: `release`, `owed --lane`, its hold and the listing file MAWS watches.
- `sminos_requests.py` — sessions' permission prompts and questions relayed to the hub as raised and settled.
- `sminos_rl10.py` — the local endpoint (RL10): discovery, connection, cutover identity, revocations.
- `sminos_rpc.py` — RPCs from members' devices: ordered checks, ledger, execution, outcomes.
- `sminos_sheet.py` — the question sheet's record: its door, reader, step shell and `sheet` verbs.
- `sminos_sheet_step.py` — the question sheet's state machine as a pure function.
- `sminos_spawned.py` — `list --spawned --json`: the threads the calling session spawned (its spawn requests, and members whose origin names it), each with its member row's state and the latest say between the two; the threads mod's read.
- `sminos_subagents.py` — `list --subagents`: each subagent's lifecycle from the bridge, else from disk.
- `sminos_tasks.py` — the Task Board (`sminos task`): one store a machine under `$SMINOS_HOME/tasks/`, its door, its verbs and the start line. Its module docstring states the store's step and lock rules; read it before adding a writer. Its `keeps` is the three-day rule's exemption (D7), asked by `sweep_threads` and `end_by_rule`. Its `send` tells the asker through `sminos.board_notice_event` or the bridge's `tell`, its readers' `delivery_of` says what became of a notice from sminos's receipt, and its `hourly` is the daemon's duty for the store; the docstrings say when each runs.
- `sminos_task_status.py` — the Task Board's per-session status `daemon run` keeps for the mods (`daemon/tasks-status/`, the events spec's M5): the answer `task status` prints, kept current from facts and deadlines, and its producer mark.
- `sminos_threads_status.py` — each spawner's threads `daemon run` keeps for the threads mod (`daemon/threads-status/`, the events spec's M10): `list --spawned --json`'s answer from `sminos_spawned.rows`, kept current from facts and the mark's beat, and its producer mark.
- `sminos_task_files.py` — the Task Board's files: the kinds, the copies beside the store, staging, a file's read and the hourly sweep, every reach beneath directory descriptors; its docstring states which lock each takes.
- `sminos_task_links.py` — the Task Board's writer's reading: the links to files a text holds, held to `types/tasks/examples/links.json`, and the places and names never copied.
- `sminos_left_behind.py` — the subagents a session's move to the background, or its process's restart, left behind: the notice at the next start, and the link a message to one asks for (`left-behind notice`, `left-behind link <id>`, private). Its docstring says what the engine carries, how one at work is told, and when a transcript may be linked.
- `sminos_threads.py` — lane A thread records, the lifecycle stamp, the membership reducer and its journal.
- `sminos_trust.py` — a folder Claude Code was not told to trust, trusted for a spawn: the owner's limits, what a folder brings against its project's main checkout, and the one key changed in `~/.claude.json`.
- `sminos_tui.py` — the org chart as a terminal screen.
- `sminos_uplink.py` — `daemon uplink`: the endpoint connection, its writer lanes, the main-thread pump; on the projection's feed it reacts to facts and owes per scope (its docstring's "On the projection").
- `sminos_visibility.py` — `access` and `share`: who may reach a session, as its owner sets it.
- `sminos_waiter.py` — one kernel queue for a process's hints and deadlines: kqueue on macOS, epoll with inotify and pidfds on Linux.
- `sminos_wake.py` — what waking a stopped thread reads and says, with no effects of its own.
- `sminos_words_act.py` — `sminos words act`, the door of the owner's replies from a surface: a reply recorded once a key, its session resolved by strict reads; its docstring states how the apply finds its own effect.
- `sminos_worktrees.py` — sminos-managed git worktrees for `spawn --worktree` and clean locked removal on `retire`.
- `sminos_words.py` — the words door's reply store (the hosted store's H6, G-words): one file a reply under `doors/words/replies/`, never in a log; `sminos.deliver_reply` is its one deliverer, on the endpoint's word.

## Where to stop and read first

Each entry names an area where a plausible change breaks something across modules, and where its rule is stated exactly. Read that before changing the area.

- **`sminos help`**: it is `sminos.py`'s module docstring, which sessions read. Put developer notes at the function.
- **The state root and migration**: `main` migrates the root before most verbs, one way; some verbs dispatch first. Read `migrate`'s docstring and the head of `main`. Try a working copy under a temporary `HOME` and `SMINOS_HOME`, as `tests/run-sminos-tests.sh` does.
- **Older copies on one machine**: they share the store and the log. Read the comment in `record_files` before adding a file at the `$SMINOS_HOME` root, and run `tests/test-older-cli.sh` (it needs the network) after a change of shape.
- **Whose words an event is**: `words_route`, `WordsGate` and `notice_of`. Read them before adding a deliverer or changing what counts as a person's words. A reply's event (`reply_event`) is no log's and is pushed only under its delivery's mark (the comment above `words_module`, `hand_over`).
- **Settling an event for a session**: every place that moves a session's settled prefix past an event, or marks it revoked, calls `notice_receipt` right after (the comment above `RECEIPTS_MAX`): a new one that does not leaves a notice of the board's reading as unknown.
- **What a push's `sent` means**: written to the inbox, no more; a settled event can be owed again (a carried position of the session's own). `sminos_arrival`'s docstring has the evidence a loss needs and why an absence is none; read it before changing `send_frame`, a frame's first line or how a peer's row is read (`_delivered_text`). A hand-over is marked before it is made (`Handover.mark`; a receipt's `opening`), so an owed event may already be in the conversation: a new deliverer asks `sminos_arrival.cut_off` (a receipt's `look`) before it pushes.
- **What a sender may be told**: `sminos_fate`'s docstring. A refusal because a session is not the sender's to reach is noted nowhere; what a recipient's side said is dropped once the sender could not write to it now (`tellable`), so that closed, gone and silent read alike. A new outcome of a delivery goes through `of_outcome`, which says what of it is evidence.
- **Reach and who may push**: `sminos_audience.reach_capable`, `audience_of`, `deliver_reach` and the comment above `_REACH_PERMITS`. Read them before changing a push path.
- **A session's policy**: `sminos_records.set_policy` and `add_owner` (both move `policyRev`, which the endpoint's audiences are matched by). Read the module docstring before writing a record.
- **The uplink's consumer thread and channel verdicts**: `Link.on_reach`, `keep_channel_word` and `sminos_channels.carry_words`. A blocked consumer stalls the stream; read them before adding work there.
- **`~/.claude.json`**: `sminos_trust.change` is its one writer here, under Claude Code's own lock; the module docstring says how that lock was established and when nothing is written. It holds the owner's sign-in, so no test names the real one.
- **Remote RPCs**: the `sminos_rpc` module docstring (ordered checks, the `opId` ledger). Add an RPC there.
- **Cutover and enrollment**: the `sminos_rl10` docstring and `sminos_daemon.UplinkSupervisor` (how to undo a cutover). A hub project's git remote is its archive: `sminos_archive`'s docstring.
- **Thread records**: `sminos_threads`' module docstring, `Fold`, `begin` / `finish`, `set_channels`, and the lock order at `claim_holds` and `claims_held`. Read them before changing membership, a record or a lock.
- **A session that moves**: it is one machine's at a time, and `sminos_marker`'s docstring says which and what each state forbids. A new path that hands something to a session, starts, ends or sweeps it, or writes a record of it asks `held`, `moving` or `silent` there (`sminos.under_move`, `sminos.frozen`; the move's own work passes inside `sminos_home.at_work`); a new file kept under a session's or thread's id is named in `sminos_home._records` (it travels) or `_here_only` (it does not). Membership goes by the number of the home before anything else (`sminos_threads.Fold`).
- **Waking a session**: `sminos.wake`, which `tests/test_wake_seat.py` holds to its `--resume` call.
- **Channels**: the `sminos_channels` module docstring, `known_projects`, `speak`, `record_in_pools`, and `sminos_holder_deliveries.key_hash` (a receipt's key includes the session; a channel's debt is the thread's, `sminos_channels.owed`). `tests/channel_wire.py` and `test_channels_say.py`'s `SameAsBase` hold the wire and the project path.
- **Engine files**: the comment block on the engine's config dirs in `sminos.py`, `session_config_dir`, `speaks_for`, `engine_spare`.
- **Caches**: `forget_caches` and `file_bytes`. Read both before adding a cache or a file read through it.
- **The waiter thread in `daemon run`** (`sminos_projection`) shares the process with the loop, which owns those caches: it calls only the sminos functions its module docstring names. The member layer (`sminos_members`) is folded and queried on the loop's thread; the waiter only notes paths for it. A new writer of a file under `$SMINOS_HOME` that a later consumer reads pokes it (`sminos.poked`). `sminos_loop`'s docstring states which work runs on which of its threads and what each obligation's reason to run again is; an irreversible effect (an end, a stop, a release) asks `sminos.absent_now` at its boundary (E2).
- **A served CLI call** runs in a fork of the executor, which imported sminos once: a module global computed at import from the environment, the process or its location is the executor's unless `sminos_executor._context` carries it (the environment read at import is checked, IMPORT_ENV; paths named from SCRIPT_DIR are rerooted; `os.getpid` names the caller). A new such global, a verb's read of its own ancestry, or a module that loads Objective-C or CoreFoundation at import (FORK_UNSAFE) breaks the served path; `tests/test_thin.py` holds each.
- **`no_reconcile` is one look**: inside it the seats, the registrations and each project's view are read once and shared (`_look`, `_view_cache`), so nothing in it writes a record, changes a seat it read, or expects to see its own append.
- **A session's row in the log's projection** is folded per session (`sminos.projection_step` moves only its own session's row) and finished per project (`projection_finish`); `sminos_members` relies on both, and `tests/test_members.py` holds its rows equal to `_projection`'s. A change to either keeps that so.
- **macOS protected folders**: the section comment in `sminos.py`, `read_refused`, `git_refused`, and `launch_refused` (for a child sminos starts on its own). A wrong read blocks the daemon on a privacy dialog.
- **A directory's project**: the section comment on the project rule in `sminos.py` and `decision`; MAWS applies the same rule, held by vendored vectors.
- **Contracts with other plugins**: devcloud reads a host's `say` exit codes (`devcloud/boot/devcloudlib/notices.py`, the comments in `cmd_say`) and `who --thread` / `vm owned-by` (`sminos_threads.owned_by`). sminos calls the `task` plugin's `held` and `settle` (the ticket board spec's §9, frozen on the plugin's side) through `sminos_threads.ask_task` alone, from the guide (`board_line`), after a retire or a remove (`board_after_end`) and in the ending pass (`sminos_daemon.start_board_settle`); the plugin asks `who --thread` while it runs, so no call is made under a thread's lock or inside `thread_transition`. The tests reach its stand-in, `tests/task_standin.py`, through `SMINOS_TASK`, which when set is the only place looked at: a test that strips the `SMINOS_*` variables keeps it, or it runs this tree's plugin against GitHub.
- **Globs over the home**: the existing calls wrap the root in `glob.escape`, since a `[` in the path breaks a pattern.

## Pinned files and commands

- `tests/vectors/maws/*.json` and their pins are written by `tests/vectors/maws/sync.sh <MAWS checkout> <commit> [<file>]`; `tests/rl10-conversation.json` is MAWS's fixture, its source in `tests/rl10-conversation.source.json`. Re-copy them; an edit breaks parity with MAWS.
- `bash sminos/tests/run-sminos-tests.sh` (from the repository root) runs the hermetic suite, its files side by side; `SMINOS_PART=K/N` runs a CI gate's share of it, `SMINOS_PART=<section>` one section of that file's own cases (`SECTIONS`). While iterating, run the one file. A test that stops an in-process uplink wakes it too (`uplink.WAKES`), or its join waits its whole timeout out.
- `python3 -B sminos/tests/rl10_conformance.py sminos/skills/sminos/scripts sminos/tests/rl10-conversation.json` replays the RL10 conversation.
- `sminos/tests/bench_scale.py` (`run`, `tick`, `opens`, `verbs`, each given the scripts directory) measures the daemon's idle cost; `.github/ci-kit.yml`'s `sminos-idle` has the gate's arguments.
