# Execution report: sminos in the harness's agent tools (2026-12-12/13)

Spec: [2026-12-12-sminos-agent-tools-design.md](2026-12-12-sminos-agent-tools-design.md),
approved at `819f3a7d8`. The design session's folds and rulings before dispatch
run through `b9c3f8f89`. Branch `worktree-sminos-agent-tools`.

The spec was executed through subagent-driven execution, in the order M1, M2,
M4, M3. Each milestone had a fresh executor (opus/high) and its own frontier
reviewer, which re-reviewed every fix round. The whole-branch review was
`doperpowers:reviewer-high`, followed by one fix wave.

## What was built

| Milestone | Commits | What |
|---|---|---|
| M1, addresses and SendMessage | `19ae70ad7..f33904ae2` | `say --to` / `--from-agent`; the agent address `@<log>/<session uuid>.<agentId>`; `send.tsx`, which rewrites an `@` `to` into a full-width `＠` carrier at `tool.call` and claims it at `tool.run`; the bridge's `peer-tell` (kept out of DX5's OPS list); per-recipient outcomes (exit 5 for partial or not known, `nothing was sent` as the last line); a two-line reply line, SendMessage's form first, then Bash's unchanged |
| M2, threads and TaskStop | `4ff173769..662006695` | `spawn --thread`, with its durable request protocol (locks handed to a detached worker, outcomes told once by message); `thread.tsx` (Agent `sminos:thread`, the host as a type suffix, a `completed`-shaped result); `sminos halt --own` behind TaskStop; B8's doctrine paragraph and the executors' sentence; seat worktrees made by sminos (`sminos_worktrees.py`), so a stopped worktree thread wakes in its worktree; retire removes a worktree only on clean, whole-ownership evidence; fill restores it |
| M4, threads on VMs | `b78e7fdd1..cbf39c27b` | `sminos:thread@<vm>` through `spawn --on <vm>`, and `isolation: "remote"` through `spawn --on new`; B10's refusals; slow devcloud discovery moved into the worker; VM threads given a session-pinned address; the Mac route ticketed as #871 |
| M3, listing, guide, public face | `086119158..14d4a3546` | `ListSessions` (`sminos listing -`) in ListAgents' place; a machine view built on the VM driver's own eligibility checks; a guide that teaches the tools where the mod marks the SessionStart payload; skill, README and `whats-inside` rows; sminos 1.96.0, doperpowers 7.253.1 |
| Final review fixes | `b22eeaefe..8f5e6d6ff` | nine findings from the whole-branch review, a deterministic version of a flaky channel test, and two regressions the re-review found in fixes 4 and 9 |

origin/main was merged in twice (`caf4f8e3f`, `393243d5e`). The only conflict
was the sminos version, kept at 1.96.0, above main's 1.95.7.

## Spec revisions during execution (all in the spec's history)

- **U1 and U4 resolved against the spec** (`8955d67e0`, `6996a250c`). The engine
  refuses an `@` in SendMessage's `to`, in Agent's `name` and in TaskStop's
  `task_id` before `tool.run`. B1 gained the carrier paragraph. The design
  session added two conditions: addresses handed out use a plain `@`, and a `＠`
  the mod did not write is never claimed. U2 (revival after a restart) holds.
- **B6's permission gate** (`f2c0052cb`). The engine's classifier cannot be
  reached from a hook (`$.tool.judge` is absent at runtime), so TaskStop stops
  only threads this session or its subagents started. Any other `@` task_id is
  sent to the CLI.
- **The host as a type suffix** (`5a3be2d43`). Agent's `name` is shown to the
  model only under agent teams. The design session chose
  `sminos:thread@<machine>` in the owner's place, keeping per-host types as the
  fallback.
- **Worktree seats** (`aca12e9d8`, `e0a0754e2`). The pre-existing #89 wake bug
  is fixed at spawn, for every caller, by the design session's ruling. The rules
  for retire and fill come out of M2's review rounds.
- **Where the mod loads** (`a4d7d3ec4`). On 2.1.346, `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS`
  does not gate plugin mods; an engine rollout flag does. The Terms and the
  A4/A9/A10 wording now say "where the mod is not loaded". The no-mod case is
  proved with a copy of the plugin that has no hooks module.
- **Attribution** (`5bc3f677c`). Progress records five changes the design
  session folded from the architectural reviews, reported to the owner and not
  yet confirmed: the B2/A2 refusal of mixed lists, A3's audience, B5/A6's
  accepted-request answer, B5/A7's `by_agent` publication, and B6's limit to
  this session's own threads.

## Verification

Hermetic suites (final head): test_say_to 34, test_agent_threads 47,
test_worktrees 30, test_listing 15, every test_channels_* file, test_wake 100,
test_wake_delivery 71, test-on.sh 227, test-guide.sh 191, the mod tests (send,
thread, list, bridge) 492 in the final run (1372 in `claude plugin test sminos`
at M3's head). Typecheck is clean, and `claude plugin validate sminos` passes
with warnings that predate this branch.

Live checks, run in real sessions on this Mac (engine 2.1.346, an isolated HOME
and SMINOS_HOME, a throwaway project, none of the owner's sessions touched):

- `live-agent-tools-check.py` 10/10 (A1, A2, A4, A5): the carrier, native
  refusal, peer-tell into a running and into a finished subagent, two subagents
  each getting their own message, the reply back into the subagent, and U2.
- `live-thread-check.py` 15/15 (A6, A7, A8): t1 from the main loop with teams
  off, t2 from a subagent with `isolation: "worktree"`, and TaskStop then a wake
  in its worktree.
- `live-worktree-check.py` 16/16: the same base, sparse checkout, links and
  config as the engine's `--worktree` under `baseRef: fresh`, `sparsePaths` and
  `symlinkDirectories`; then retire, restore and retire again.
- `live-thread-hosts-check.py` 8/8 (A12's refusals): mini, a retired machine, an
  unknown machine, and a host together with remote. Nothing ran on mini.
- `live-listing-check.py` 11/11 (A9, A10).

ci-gate: GREEN 12/12 on the final code head `8f5e6d6ff`
(https://github.com/SSFSKIM/doperpowers/actions/runs/49233386943), and earlier
on `393243d5e` (https://github.com/SSFSKIM/doperpowers/actions/runs/49225184385).

The whole-branch review (`doperpowers:reviewer-high`) on `888fd55bd..393243d5e`
found one Critical issue (a channel message for an earlier occupant's
subagent delivered to the new occupant's main loop) and nine Important ones.
Nine were fixed, each with a test that failed before its fix. One was already
logged on #89 (half-created worktree reuse). The attribution finding was
resolved in Progress. The re-review found two regressions in the fixes; both
were fixed, and the final confirmation was "correct, no material findings".

### Not run, and why

- **A12's first item, and the `isolation: "remote"` items of A6 and A12.** GCP
  billing is disabled on the devcloud project (the owner's task t89), and no VM
  is live, so no VM was made. `sminos/tests/mods/live-thread-vm-check.py --remote`
  is ready. The design session runs it once t89 is resolved, on the one VM the
  owner approved, deleted after.
- **A5's cross-machine case.** mini runs the released sminos. The design session
  runs it after release.
- **A5's stopped seat woken, then its agent revived.** The live harness builds no
  seats. It is covered by a hermetic test plus U2's live probe (revival after
  `--resume`).
- **ListSessions' `question` (find's model call) and the machine view against a
  real devcloud.** Hermetic only.

## Known limits

- A VM running the released sminos ignores the new `thread` key, so a subagent's
  VM thread reports to its session's main loop until the VM updates.
- mini (and any session running the released sminos) delivers agent-addressed
  messages labelled to the main loop.
- MAWS-held (lane B) sessions get agent messages labelled in the main loop, by
  design (`peer-tell` is refused there).
- Worktree seats spawned before this change keep the old wake bug (#89).
- A spawn with a WorktreeCreate hook keeps the engine's `--worktree`, and with
  it the #89 wake limit. The result says so.
- Agents get the host only through the type suffix. `name` is the alias, and the
  engine accepts it even where the model isn't shown it.

## Residue (for tickets)

- **MAWS's desk should strip both reply lines.** The reply line is now two lines
  (SendMessage's, then Bash's). MAWS's regex strips only the last, so the desk
  shows the SendMessage line as body text. MAWS's change; nothing breaks
  meanwhile.
- **The function-hooks gate claim in other docs.** `hooks/CLAUDE.md`,
  `hooks/hooks.json`, `hooks/mods/README.md`, `docs/whats-inside.md:60`,
  `docs/INSTALL-doperpowers.md`, devcloud and antigravity still say
  `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1` gates mods. On 2.1.346 a rollout flag
  does. Whether the variable still turns mods on where the flag is off is
  unmeasured.
- **The worktree gaps on #89** (each with its reason there): the VM path drops
  the WorktreeCreate note; a half-created worktree (failed sparse setup) gets
  reused; a stale, prunable registration with a plain directory is accepted.
- **The Mac route, #871** (already registered): threads on another Mac need a
  spec coordinated with MAWS, carrying B10's five requirements.

## Friction

- Partway through, the design session's `cd` into the shared checkout moved this
  session's working directory, and every Bash call was refused until it entered
  the worktree again. File tools kept working.
- Executors that had background work still running when they handed back left
  their final text undelivered. Resuming them with SendMessage recovered it.
- A local full-suite run takes about an hour on this machine. ci-gate was the
  verifier from M1's fix rounds on.
