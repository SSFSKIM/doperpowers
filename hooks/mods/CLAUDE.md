# hooks/mods/ — the doperpowers plugin's function hooks ("mods")

Bare file names are this directory's; other paths are the repository's. `register.tsx` registers the mods; `README.md` beside this file is their manual, one section per mod: how each works, the engine facts it stands on, its known limits. Read a mod's section before changing it.

| File | What it is |
|------|-----------|
| `fork-guard.tsx` | Holds the sminos bridge's fork agents (the session manager's `manager query`) to reading. Registered first in `register.tsx`, so its hooks are the plugin's outermost. |
| `kairos.tsx` | The `[ kairos off ]` / `[ kairos on ]` footer button; reads the mode's state from the shell hooks, never writes it. |
| `compact.tsx` | `mcp__doperpowers__compact`, the model compacting its own context; the guidance on when, placed in every loop's MCP server instructions; and the passive context-size line the model reads as its context grows. |
| `appeal.tsx`, `appeal-judge.tsx` | Every auto-mode classifier block put to an independent judge as it happens, and `mcp__doperpowers__appeal`, the agent's one appeal of an upheld block. `appeal-judge.tsx` is the logic that takes no `$`. |
| `interim.ts` | Keeps interim reports (an agent's run ended while its own background work still runs) from costing model calls without taking what an agent wrote: absorbs the content-free placeholder, and in an interactive session a loop rests through a parked text when it will be woken again (main: other agents run; a subagent: a shell of its own runs), the read it owes kept in `$.state` until a model request meets it or a nudge wakes the loop (`docs/doperpowers/specs/2026-12-14-interim-rest-design.md`, `2026-12-15-interim-subagent-rest-design.md`). |
| `end-run.ts` | `mcp__doperpowers__end_run`: a subagent stops the background shells and monitors it started, so it ends when it reports instead of waiting on them. |
| `bash-trim.ts` | Cuts a Bash output past the engine's inline limit, or a long one from a command marked `# trim`, to the lines a fork of the calling loop picks. |
| `workflow-relay.ts` | `mcp__doperpowers__workflow`: a subagent's Workflow call, started by the main session's model and answered with the run's result. |
| `resume-agent.ts` | `/resume-agent`: lists and resumes user-stopped subagents (in place when out of memory, else stream-cloned to a new ID with `session.send` and `agent.report` rerouting). |
| `reload.tsx` | Applies a plugin update another process installed, by `/reload-plugins`, and empties the rows that run leaves. |
| `restored-skills.ts` | Puts the installed version's text in place of the one first invoked, in the doperpowers skills a compaction gives back to the model. |

`/secret KEY` is the `cua` plugin's; the secrets guard is devcloud's (`devcloud/`).

## Traps

- The engine admits one unmatched registration of an event per module, and `$` may only be passed to functions in the same file, so a mod that shares an event with another takes it with a matcher rather than sharing a registration.
- The engine hands every subagent every MCP tool; a `tool.offer` hook hides a tool from one loop's model, but its children still inherit the tool, so the agent definitions withhold the session-only tools through `disallowedTools` (see the root `CLAUDE.md`).
- A `prompt.attachment` answer is cached process-wide by attachment UUID, which forks inherit: what it puts in place must read the same in every loop. A reload clears that cache and the hook then runs again over the text it answered before, in messages every live loop has cached, so an answer must leave its own earlier answer unchanged: any other text rewrites every loop's whole context at each reload.
- The engine compacts only between turns, and starts whatever waits in its queue before a turn's `turn.complete` hooks run; no hook can reorder that. So the next main turn may have started when one's end reaches a hook (compare `turnId`s, never a flag), and a prompt a mod queues to report a lost race loses the next one. It drains the queue the same way as a compaction lands, before the call that made it is answered.
- `turn.start` comes once the prompt is ready, seconds after the engine took it, and after the hooks of the last turn's end: a turn is on its way from its `prompt.submit` (`isMainTurnRunning`).
- A prompt a mod submits from a hook raises `prompt.submit` to the mod's own hook; one from a timer does not.
- Module memory ends at a reload that replaces the plugin and at a restart into a new engine version, both of which come at a turn's end. What must outlive them is a named row (`compact.tsx`'s `keep`), filed at once; a `$.state` value kept with `lasts` is filed only after the turn's `turn.complete` hooks.
- The host refuses `$.prompt.submit` made from a `tool.call` hook, a timer that hook starts included; a timer started at `session.start` may submit (`workflow-relay.ts`).
- A hook's own time is bounded by the engine's 10 s hook budget; past it the hook is gone and what it held passes on. Only `next` and `$` calls stop that clock, so a hook that must wait longer waits in `$` calls (`workflow-relay.ts`'s `waitOut`), never on a bare promise.
- The fork guard has to be another plugin's than sminos: the bridge spawns its fork outside every hook frame, which bypasses sminos's hooks. Its probe strings are spelled the same in `sminos/hooks/mods/bridge-ask.tsx`.

## Tests

`tests/mods/run-mods-tests.sh` runs the mods' tests (`tests/mods/<mod>.test.ts`); the `live-*-check.py` files there spend model calls and run by hand. `tests/mods/typecheck.sh` is the `mods-types` gate, against the declarations the engine lays in each plugin's gitignored `.claude-plugin/types/` as a session loads it (`--lay` has the installed engine do it headless).
