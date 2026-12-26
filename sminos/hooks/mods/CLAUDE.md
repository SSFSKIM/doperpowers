# sminos/hooks/mods/ — the sminos plugin's function hooks

A path here is named from `sminos/` when it is the plugin's own file; `docs/`, `sminos/…` and `to-human/…` paths are the repository's.

The plugin's one hooks module, `register.tsx` (named by `hooks/hooks.json` under `modules`), and the mods it registers. The engine loads it where function hooks are enabled (`CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`); the shell hooks in `hooks/` run without it. `README.md` here is the manual, a section per mod, with its known limits; a module's header comment is its contract. The bridge's wire protocol is DX5 in `docs/doperpowers/plans/2026-10-15-arkho-desk-c2-bridge.md`; its child is `skills/sminos/scripts/sminos_bridge.py`.

## Modules

- `register.tsx`: registers, in this order, the tasks' attribution, the move, the bridge, the move's hold on calls, the backtick guard, the sminos tools, the sheet's band, the tasks' band, the threads' band, the ask's band, the question sheet, the tasks' reads, the threads' reads, the ask, the address, the name.
- `ask.tsx`: `mcp__sminos__AskUserQuestion`, blocking (the engine's dialog via `$.ui.ask`, widened by its own `tool.call` hook) or async (`[ answer ]`/`[ dismiss ]`, the `N open questions` band, delivery by result, idle prompt or next prompt); withdraws the built-in.
- `sheet.tsx`: the question sheet, the ask's second form: the start choice, the tool under the sheet's schema, a call staged and ordered as one `sminos sheet step`, the delivery routes, a moved conversation's adoption, seam and fence, the band and a call's row, the `ask` snapshot and the project-log projection.
- `sheet-model.tsx`: the sheet's parts that take no `$` (description, schema, the start-choice table, validation, result texts, views' order, a video's evidence and the engine builds it holds for).
- `question-row.tsx`: a question call's transcript row, drawn by both forms in place of the engine's raw input.
- `tools.tsx`, `tools-schema.tsx`: dedicated top-level sminos tools (`SpawnThread`, `MessageAgent`, `AgentRegistry` replacing `ListAgents`, `ListEnv`, `SearchThreads`, `StopThread`), native `SendMessage` in no subagent's list via `tool.offer` (the main conversation's keeps it for `stopped.tsx`; a model's call of it still runs, but one to an @ address or several recipients is refused with the MessageAgent call to make), `Agent`'s and `SendMessage`'s text via `tool.describe`, and `sminos_tools` `classic.SessionStart` mark; `message-row.tsx`, MessageAgent's row (who it went to, each one's outcome), whose recipient names to-human's fold line repeats (`recipientName` in to-human's `folds.tsx`); `spawn-row.tsx`, SpawnThread's row (the thread, its model and effort, its machine, its outcome).
- `stopped.tsx`: MessageAgent after a person's Stop: whether they have written since, and the ways the engine then leaves open.
- `run.tsx`: `runCli`, `$.process.run` for the CLI, started again elsewhere when the session's directory is gone; every module's CLI run goes through it but the bridge's child, a process kept for the session.
- `backticks.tsx`: refuses a Bash call that hands `sminos` a backtick the shell would run, by lexing the command; gives up (lets it run) on syntax it does not model.
- `tasks.tsx`, `tasks-model.tsx`: the Task Board's side: a subagent's `task assign-human` attributed (the flag put after the verb, through the backtick guard's lexer), the open tasks' line above the prompt, a new blocking task's notification; reads the status `daemon run` keeps (`daemon/tasks-status/`), else `sminos task status`.
- `threads.tsx`, `threads-model.tsx`: the threads this session spawned, for its person: the line above the prompt while any is not retired, the `/threads` pane (opened by a press on the line too) with message, halt, retire, transcript and watch; reads the per-spawner status `daemon run` keeps (`daemon/threads-status/`), else `sminos list --spawned --json` on triggers and a bounded interval, never from a hook's own time.
- `address.tsx`: appends `Sminos-Session: …` to the engine's attribution text, from `sminos who --session <id>`, kept with a TTL.
- `name.tsx`: applies a pending charge name from `$SMINOS_HOME/names/<session>.json` with the engine's `/rename`, on a 15 s idle tick, after `sminos name-due`.
- `move.tsx`: a session's move to another machine (X3 of `docs/doperpowers/specs/2026-12-26-session-move-design.md`), from inside: its hooks and the bridge's `move-…` ops. `move-state.tsx`, the table of the session's loops, kept in every session; `move-rest.tsx`, the hold before the stop; `move-gate.tsx`, the gate a started session holds behind, the guard of one that lives elsewhere, and the agents taken up with evidence of each. The other side is `skills/sminos/scripts/sminos_move_rest.py`, `sminos_move_gate.py` and `sminos_move_follow.py`.
- `bridge.tsx`: the hooks and the bridge's own code that takes `$`: the session start, the child (`sminos bridge --session <id>`), control ops, the wait for a decision, the guard reads, lane B, launch id.
- `bridge-place.tsx`: the rule judging the bridge's place among the secrets guards from `next.trace`, and its seat (whose plugin, which tier).
- `bridge-state.tsx`: the one state object, shared types, helpers, `resetBridge`; `sheet.tsx` takes its `isUnbound` too.
- `bridge-stream.tsx`: the mod's copy of the live state a `resync` carries, the poster loop, body-size caps, the permission-mode fields.
- `bridge-requests.tsx`: permissions and questions raised to the desk, and their one `settled`.
- `bridge-rows.tsx`: each kept row's notice (`block-row`/`row-seen`), a compaction's rows from the transcript, the export to the project log, a delivery's row, a desk command's readback.
- `bridge-agents.tsx`: agents the module did not see spawn, learned from `$.agent.list()`.
- `bridge-routes.tsx`: the desk's slash-command route table as data, generated (below).
- `bridge-commands.tsx`: routing a command by that table (`routeOf`), and the refusals' words.
- `bridge-controls.tsx`: `capabilities.controls`, each desk control's key with whether this bridge can do it.
- `bridge-catalog.tsx`, `bridge-reads.tsx`: the desk's `read` catalog and its `usage`/`config`/`settings`/`mcp`, with the fields likeliest to hold a credential left out (`bridge-reads.tsx`'s header names them).
- `bridge-btw.tsx`: the desk's side question, one `$.model.fork`.
- `bridge-ask.tsx`: the owner's manager's question, a read-only fork agent with a tail of the running turn.
- `bridge-agent-ops.tsx`: `stop-agent` and `tell`, one subagent stopped or told.
- `bridge-media.tsx`: a desk upload read into the conversation by a synthetic native Read at a main-loop step.
- `bridge-holder.tsx`: a MAWS lane B observer's part in the host's release fence, turn origins, and the receipts' reports and releases.
- `bridge-receipts.tsx`: which delivery receipts a main-loop request carried.
- `bridge-moved.tsx`: a session ← moved to the background host: said on the stream (`session` `moved`, with the successor sminos names), each delivery refused with where it went.

## Where to stop and read first

Each entry names an area where a plausible change breaks something across modules, and where its rule is stated exactly.

- **Registration order**: `register.tsx` (its order sets which hooks are outermost); across plugins, the owner's `prependPlugins` (`sminos/CLAUDE.md`).
- **The bridge's place among secrets guards**: `bridge-place.tsx`'s header, including what it cannot detect, and the paragraph on it in `bridge.tsx`'s header. The detection is a backstop, not a check that a placement is supported.
- **Module reloads**: what survives a reload of sminos itself is kept in `$.state` and reconciled by the next instance; a reload of another plugin can leave this module running. Read `bridge.tsx`'s header, `bridge-place.tsx` (why a surviving bridge is judged again) and the 409 handling in `bridge-stream.tsx`.
- **`$.state`'s `ask` snapshot**: another plugin reads it (`types/sminos.d.ts`); `ask.tsx` and `sheet.tsx` both write it.
- **The ask's two forms**: the start choice in `sheet-model.tsx` and `ask.tsx`'s `yieldAsk`; check a change to the ask against both, and against a switch between them in one process (an in-process `/resume`, `chooseAgain` in `sheet.tsx`). A stored call's form does not say which of the two answered it: either answers both (`fromToday`, `fromSheet`), and the result tells.
- **The bridge's module graph and `$`**: `bridge.tsx`'s header lists the modules in import order and says which take `$`; keep it true when adding a module or an import.
- **A session that is held or shut** (its move: `isHeld`, `shutReason`, `movingRefusal`): a hook or timer that starts a turn, runs the CLI for the session or takes something in for it asks one of them first, or it acts behind a closed gate. A new event that can start work needs a hook in `move.tsx` that reads the gate before it passes (`known`).
- **The words the engine writes** that the move goes by (`NOT_REPORTED`, a task notification's XML, `SubagentHandback`, the synthetic row on load): `move-rest.tsx`, `move-gate.tsx` and `sminos_move_gate.py` name each where it is read; an engine that rewords one leaves an agent unheard rather than failing a test.
- **Work that must outlive a hook**: a fetch begun inside a hook is aborted with that dispatch (an Esc, an interrupt). Read the poster loop in `bridge-stream.tsx`, the sheet's `$.clock.after(0)` routes, and `bridge-holder.tsx`'s `waitAtFence`, which keeps its calls inside the dispatch on purpose.
- **Whose a call is**: `next.origin` names this plugin for every call the model makes in an agent the plugin started by a message (MessageAgent, the move's revival), not only for the plugin's own; `isOwn` in `move.tsx` tells them apart by the call's id.
- **What a plugin hears of itself**: `$.command.run`, the plugin's own appends, a fork agent from the command listener, and `$.ui.ask` each skip some of the plugin's own hooks. `bridge-commands.tsx`'s header, the comments on the plugin's own append in `bridge.tsx`, `bridge-ask.tsx`'s header and `ask.tsx`'s comment on its widened dialog say which.
- **The mod–child protocol**: `sminos_bridge.py`, `sminos_holder.py` and `CONTROL_OPS` in `bridge.tsx` (lane B refusals); a change on one side needs the other and both gates.
- **Generated fixtures**: `bridge-routes.tsx` and `tests/mods/gate-fixture.ts` are written from JSON by the commands below; a check fails while they differ.
- **A Read call raised by this plugin**: the sheet tells Read's own refusal of a recording by what its hook on Read sees of the one Read of the plugin's in flight (`observedRead` and `readsOwnRefusal`, C9's Track V). A module that raises a `$.tool.call` of Read outside that queue makes the evidence unreliable; route it through the queue or say why not in `sheet.tsx`.
- **Engine behavior**: comments say on which engine a behavior was measured (`measured on 2.1.3xx`); a new claim of that kind gets a live check (`tests/mods/live-*-check.py`).
- **Internal forks** (`SMNS_INTERNAL`): `bridge.tsx`, `address.tsx`, `name.tsx`, `tasks.tsx`, `threads.tsx` and `sheet-model.tsx`'s start choice read the marker; `backticks.tsx` does not.

## Commands and tests

```
sminos/tests/mods/run.sh               # the sminos-mods gate: claude plugin test + validate, then the ask's search and the sheet's step
tests/mods/typecheck.sh                # the repository's plugins' mods, typechecked (repository root); --lay has the engine lay the types
bash sminos/tests/run-sminos-tests.sh  # the hermetic suite, the bridge's child side (test-bridge*.sh, test_holder*.py) and the route check among it
python3 sminos/tests/routes_check.py --write sminos/tests/routes-*.json   # regenerate bridge-routes.tsx after editing a routes fixture
python3 -B sminos/tests/test_holder.py --write-gate-ts                    # regenerate tests/mods/gate-fixture.ts from p5-o16-gate.jsonl
claude --plugin-dir sminos --debug     # the plugin from this checkout, hot reload on save
```

The mods' tests are `tests/mods/*.test.ts`; the bridge's share `bridge-harness.ts`, the sheet's `sheet-harness.ts`, and the seat tests (`bridge-seat-*.test.ts`, one tier each through `bridge-seat-kit.ts`) load the real module so the engine's tier rule decides. `tests/mods/live-*-check.py` run real sessions and spend model calls: run them by hand, after a change that rests on engine behavior.
