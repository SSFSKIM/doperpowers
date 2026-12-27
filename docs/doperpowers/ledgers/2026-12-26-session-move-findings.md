# Findings behind the session move (spec: `../specs/2026-12-26-session-move-design.md`)

Five investigations of 2026-12-26 on Claude Code 2.1.358 and sminos 1.144.3. **Run** = seen in disposable sessions on 2.1.358; **337** = read in 2.1.337, the last release
whose JavaScript is readable (later ones are compiled ahead of time), so a lead for 2.1.358 and not a proof; **code** = read in this repository or MAWS at `9f07c6b27`.

## The engine: what a session is on disk

- The conversation is `projects/<slug>/<id>.jsonl` with the folder `<id>/` beside it (`subagents/agent-<id>.jsonl` and `.meta.json`, `tool-results/`, `workflows/`). The slug is that of the session's
  present directory, so the file moves when the session changes directory (18 of 40 real sessions were not under the slug of the job's `cwd`). After a /bg, `subagents/` holds absolute links into the older
  session's folder (up to 3,426 in one).
- A background job is `jobs/<first 8>/`: `state.json` (cwd, `respawnFlags`, `resumeSessionId`, `linkScanPath`, provider profile, `fan` with agents, shells and monitors in flight), `.pending-wakeup`,
  `parent-transcript.jsonl` of a hand-off, `adopt.json` written at a stop (337, run), and `tmp/`, the agents' working space.
- `claude --bg --resume <id>` with a job record and **no other option** wakes the session with its saved options (run). Any extra launch option, a live holder of the id, or a record it cannot read starts a **copy under a
  new id** with only a line on the terminal (337). Without a job record the id is kept and the options are the caller's. A job record alone can start a fresh session from its saved intent; a transcript
  alone can be resumed (337). So a fence takes away both. Nothing checks for the same id on another machine.
- `claude stop` answers in about 0.5 s; the process is gone a little later. It removes `.pending-wakeup` (337). Its state may read `done` or `stopped` (run). It does not end background shells: they live on under
  pid 1, listed in `adopt.json`, and a resume on the same machine takes them up; with that list and no such process, main is told "completed (exit code -1)" (run).
- Prompt text and tool descriptions are kept in the transcript (`prompt_snapshot`) and used again at a resume; changes (instructions, environment, date) come as added rows. Two resumed agents read 42,382 and 28,968 tokens
  from the cache on the same host (run). So bytes and order of the rows matter, and old machine facts stay in the context until something corrects them.
- Queued input is lost: `queue-operation` rows carry no text and the loader ignores them (run). `CronCreate` jobs, session-only ones too, come back from the transcript with the same id (run).
- The slug rule: every UTF-16 unit outside `[A-Za-z0-9]` becomes `-`; over 200 characters it is cut and hashed (337).

## The engine: which agents go on after a resume

- Main never does by itself (run). An unanswered call becomes "outcome unknown" or an interruption, then "No response requested."
- Only main's direct children are considered, found by their launch in the conversation **as loaded**, that is, since the last compaction; more than 20 candidates and none is started, none untouched for 48 hours (337).
  It fits a real loss: two subagents launched before a session's last compaction did not come back after a restart and nothing said so.
- A child that had ended its turn to wait is reported as completed with a lost result, or started for nothing; nested agents are never started (run). `finished: true` in the meta says nothing about it: the engine writes it at each turn's end.
- A finished agent whose report nobody had read may be run again and report a second time (run).
- Who gets a report is decided by who messaged the agent, and only while that agent is alive in the process: a message from main to a grandchild makes it report to main and its parent waits on (run). Messages down the chain, each sent as the
  parent, make every report go up the chain (run, depth 3). The models themselves refused twice to relay such messages; the plugin's `$.agent.call({tool: "SendMessage", agentId: <parent>})` does it without them (run).

## The plugin's holds

- `tool.call` and `turn.step` see every loop with its agent id: main, nested subagents, forks, workflow agents (the last are missing from `$.agent.list()`). Code Mode's own tool needs its name in the matcher (`REPL`).
- A held `tool.call` fails open at 1200 s and the command runs; `turn.step` has no such limit (636 s held on main). A background subagent held at `turn.step` is ended by the stall timer (`CLAUDE_ASYNC_AGENT_STALL_TIMEOUT_MS`, 600 s unless set).
  The time a hook spends inside a `$` call does not count against its budget, `$.clock.sleep` does (run).
- A call left pending at the stop: on main the whole response is missing from the transcript, on a subagent it reads as the person's refusal (run). Answered "not run" and held at the next request, everything is on disk, and the stop adds
  one row, `[Request interrupted by user]`, to a direct subagent; without it the agent goes on and notices nothing (run).
- `$.session.send` to a held loop answers `isDelivered: true` and the text is lost at the stop; `$.session.append` rows are kept (run).
- At a resume, `agent.spawn` with `e.resume` comes before a restarted agent's first request and may wait. Holding `session.start` alone gates nothing. The gate fails open where the module does not load.
- A row appended in `turn.start` is in the agent's first request, one appended in `turn.step` in the one after (run).

## sminos and MAWS

- A session counts as this machine's while a seat or a process of it is here, or its last `joined` names this machine (`sminos._member`). There is no claim that only one machine holds it.
- A delivery is settled when it is written to the inbox, not when it is read. The record of arrivals reads the transcript by offset, device and inode; copied to another machine it takes outstanding messages of a transcript
  over 64 MB for unknowable and sends nothing again (`sminos_arrival`). Messages to subagents, replies and the bridge's direct hand-overs have no such record.
- Positions are per log and full writer; for one home at a time they carry over whole.
- The hub binds a session to the first machine that shows it and withholds every other machine's `joined`, `state` and `unlisted` for good (`apps/desk-hub/src/objects/policies.ts`, `project.ts`); in the hand-made move all 15 such events of the
  destination were refused. The endpoint's policy cache does the same. `say`s pass, which is why a message did arrive.
- The app shows two machines with one session id as two rows; the source's goes when its sminos sends `gone`. A transcript left under `projects/` can be started from the app.
- MAWS runs some sessions itself (lane B, `sminos_records.lane_of`); the mover leaves those alone.
- On macOS a Claude daemon started from an ssh session has no login keychain (inferred from how the security session works; to be shown in A1).

## Stage 2, before anything is built (27 December)

Read from the code, not run. The design holds for a Linux machine; no part has to be rebuilt. What needs work:

- The temporary folder has two names (`/private/tmp` on macOS, `/tmp` on Linux) and would silently stay behind at a Linux destination.
- A process's identity on Linux has to rest on the boot id and its start in ticks: `ps` derives the start from the clock, so a clock step makes a live process look gone. Command lines come from `/proc`.
- The check knows only another Mac: a model route that answers, programs that exist only on macOS, the kind of CPU, compiled folders and names a Mac cannot hold are not looked at.
- The way back makes Linux the source, which is where the unknowns are: whether background commands outlive the engine's SIGKILL there, and whether helpers write to sockets as the stop expects.
- A container with the same home, user and uid as the Macs, `/private/tmp` linked to `/tmp`, can be the rig's machine B for all but systemd, the real hub, x86-64 and distance.
- The same home path at both ends stays a requirement: paths stand inside transcripts, worktrees and settings, and a host made for this has the same home anyway.
