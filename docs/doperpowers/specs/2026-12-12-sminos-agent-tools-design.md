# sminos in the harness's agent tools (2026-12-12)

## Purpose

Agents start helpers and talk to them through two vocabularies today: the
harness's own tools (Agent, SendMessage, ListAgents, TaskStop) for subagents,
and the `sminos` CLI in Bash for sessions. The decision "subagent or session?"
is made at the Agent tool, where the session option is invisible. Messages to
sessions go through a shell, where quoting eats text (the reason
`sminos/hooks/mods/backticks.tsx` exists) and long messages need heredocs. A
subagent cannot be reached by a session at all, so a session that a subagent
needed can only answer to that subagent's main loop.

After this change the four agent tools are one surface for subagents and
sessions alike:

- **Agent** with `subagent_type: "sminos:thread"` starts a *thread*, a
  persistent background Claude session that sminos spawns (a "seat"), instead
  of a subagent. Pick it when the work will need back-and-forth with the
  human, or must outlive the task that started it. The human can open the
  thread from the desk and talk to it directly. It reports to whoever started
  it by message. The main loop and any subagent can start one, on this
  machine, on a devcloud VM, or on a new VM. Another Mac follows in a
  spec coordinated with MAWS (B10).
- **SendMessage** reaches anyone: this session's subagents as today, any
  sminos session or channel member, a subagent of *another* session, several
  recipients at once, a broadcast to an org, project or machine scope, or a
  note in the project log.
- **A sminos listing tool** replaces ListAgents. It lists this session's
  subagents and the org's sessions across projects, machines and channels,
  with the CLI's filters, and finds sessions by question.
- **TaskStop** on a thread stops its process. The thread keeps its seat and
  wakes on its next message.

How to see it working: from a subagent, start a thread with the Agent tool.
The thread's first message arrives in that subagent, not in the main loop.
Send it a reply with SendMessage, and its next message revives the subagent
even after it has finished.

Terms. A *thread* is a sminos member session (`sminos/skills/sminos/SKILL.md`).
The *bridge* is the sminos mod running inside each session
(`sminos/hooks/mods/bridge.tsx`), with a control socket the CLI posts ops to.
The *mod* below means the sminos plugin's function hooks
(`sminos/hooks/mods/`). Where they load is the engine's choice: on 2.1.346 an
engine rollout flag gates them, not `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS` (M3
measured the mod loading with it unset). "Where the mod is not loaded" below
covers every such case; the checks prove it with a copy of the plugin that has
no hooks module.

## Progress

- [x] (2026-12-12) Design approved by the owner in conversation (session
  `agent-thread-spawn`), including: all four tools, everything `sminos say`
  does through SendMessage (several recipients, broadcasts, log notes), a
  message to an ended subagent revives it, spec executors relay human needs up
  the chain rather than starting threads, and a new listing tool in place of
  ListAgents.
- [x] (2026-12-12) Architectural spec review of 819f3a7d8 and of the B10
  addition folded (ef0671a80 and the commit after it).
- [x] (2026-12-12) Folded by the design session on the architectural reviews'
  findings, and reported to the owner the same day, not yet confirmed by
  them: the B2/A2 refusal of mixed native and `@` lists, A3's audience by
  `say`'s eligibility, B5/A6's accepted-request answer, B5/A7's agent address
  published only where the spawner reference is (`by_agent`), and B6's limit
  to this session's own threads. The owner confirms or overturns them in
  their review of the PR.
- [x] (2026-12-12) M1: addresses and SendMessage routing, reviewed clean
  (19ae70ad7..f33904ae2). Not run live: a stopped seat woken then its agent
  revived, and the cross-machine case (mini runs the released copy).
- [x] (2026-12-13) M2: threads through Agent, and TaskStop, reviewed clean
  (4ff173769..662006695), with the worktree wake fixed at spawn (B6) and
  four review rounds on it; the gaps left are on #89.
- [x] (2026-12-12) The owner added threads on any host (B10, M4), the host
  named as `alias@machine`. The review of that addition (fdcde51b9) showed
  the Mac route needs hub and MAWS support. By the fallback the owner
  approved, this branch builds the VM routes, and the Mac route goes to a
  coordinated spec, ticketed with its requirements.
- [x] (2026-12-12) The host moved from `name` to a type suffix
  (`sminos:thread@<machine>`): `name` is shown to the model only under agent
  teams (M2's measurement). The design session decided it in the owner's
  place (B10, "Where the host is named").
- [x] (2026-12-13) M3: the listing tool (`ListSessions`), the doctrine and
  the guide, reviewed clean (086119158..14d4a3546).
- [x] (2026-12-13) M4: threads on VMs, reviewed clean (b78e7fdd1..cbf39c27b);
  the Mac route ticketed as #871. Not run live: the VM routes (GCP billing
  disabled, the owner's task t89); no VM was made.
- [x] (2026-12-13) Whole-branch review (`doperpowers:reviewer-high`) and its
  fix wave (b22eeaefe..8f5e6d6ff), converged; ci-gate green on 8f5e6d6ff. PR
  opened for the owner's review.

## Architecture & Binding Commitments

### B1. The mod rides the native tools; nothing native changes

The integration is the sminos plugin's mod hooking the native tools at
`tool.run`, the pattern `antigravity/hooks/mods/register.tsx` proves for Agent,
SendMessage and TaskStop. At `tool.run`, the engine's permission checks, the
auto-mode classifier and PreToolUse hooks have already run. The mod claims
only what is spelled as sminos's (B2, B5, B6) and passes everything else to
`next` untouched. So bare subagent names, `main`, teammates, the engine's own
local peer messaging and other plugins' agents (antigravity's `agy-neon-…`
ids) behave exactly as before. Where the mod is not loaded, every tool behaves
exactly as before.

**The `@` reaches `tool.run` through a carrier (U1, measured on 2.1.346).**
The engine's input validation runs between `tool.call` and `tool.run` and
refuses an `@` anywhere in SendMessage's `to`, in Agent's `name` (schema
`^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$`) and, by looking the task up, in
TaskStop's `task_id`. So:
- **SendMessage:** sminos's `tool.call` hook rewrites a `to` whose first
  character is `@` into an `@`-free carrier (each token's leading `@` as the
  full-width `＠`, U+FF20; a `to` already holding `＠` is refused there, so the
  carrier is lossless) and remembers the call's `tool_use_id`. Its
  `tool.run` hook claims exactly the remembered calls; anything else, a
  model-typed carrier included, goes to `next`. Agents keep typing `@`, and
  the permission check, the classifier and PreToolUse still run before
  anything is sent; they, and hooks inside sminos's, read `＠`. The `＠`
  lives only between sminos's own `tool.call` and `tool.run`: every address
  sminos hands out (results, listing rows, reply lines, opening briefs) is
  spelled with a plain `@`, and a `＠` the mod did not write is never
  claimed (it goes native, and the engine refuses it).
- **Agent:** the type `sminos:thread` marks the claim. A type of
  `sminos:thread@<machine>` (unlisted) is split at `tool.call` (the host
  remembered by `tool_use_id`, the type rewritten to `sminos:thread`), and
  the spawn is claimed at `tool.run`, so a thread on any host still passes
  the permission checks. Measured on 2.1.346 (M2): an unlisted type reaches
  `tool.call` as sent and, rewritten, is claimed at `tool.run`; nothing
  refuses it between the two.
- **TaskStop:** a carrier cannot pass (validation looks the task up), so an
  `@` `task_id` is claimed at `tool.call` (B6). Where the hook can have the
  engine's permission check run on the call first, it does; the executor
  measures whether it can.

*Why native names rather than custom tools:* a mod can rewrite a tool's
description but cannot add parameters to it. SendMessage was nonetheless kept
because the engine's own texts, the models' habits and all subagent traffic
already point at it, and its `to` field takes any single line of text (the
engine checks only "must be a single-line recipient name or address", read
from the 2.1.346 binary). That one line is enough to carry everything (B2).
Replacing SendMessage with a custom tool was weighed and rejected: the
engine's texts would keep sending agents to a tool that no longer exists.
ListAgents is the opposite case (B7).

**Whose act it is.** A CLI call the mod makes runs outside the session's
environment: `$.process.run` and `spawn` set none of the session's variables
(engine 2.1.346). The CLI treats a call with no session as the operator's:
- `say` would record the message as the human's words (`kind=human`);
- `spawn_provenance` would give a thread the machine's default owners and
  policy instead of its spawner's.

So:
- Every CLI action the mod takes names the initiating session explicitly, by
  its whole id. This includes an action carried out later by another process
  (B5's pending outcomes).
- A mod call that cannot name its session is refused. It never falls back to
  the operator.
- A thread spawned from a session gets its spawner's owners and private
  policy, exactly as a spawn from that session's own shell does.
- The session a reply goes back to is the event's writer, as the log
  records it. It is never read from a sender address in the text. Only the
  agent part of a sender address is a claim (B4).

**Failing closed.** Once the mod has claimed a call (a `to` or `task_id`
that is sminos's, a thread type), a failure in its hook refuses the call
with the reason. It never falls through to the native tool, which after a
partial delivery would send a second time by another route.

### B2. One address language, and `@` means sminos

The first character of a SendMessage `to` decides whose it is:

- **Not `@`: the engine's.** The whole string goes to `next` untouched,
  including any pin it carries (`name [ref]`) and any spaces in the name.
  Nothing is split. A native agent whose name begins with `@` is reached by
  its id.
- **`@`: sminos's.** The whole `to` is a list of sminos tokens separated by
  spaces. A token with a space in it is quoted (`@"a b"`), as `say` takes it.
  The tokens are:
  - every tag `sminos say` already accepts (`@alias`, `@"a b"`,
    `@alias#short`, `@short`, `@project/alias`, `@channel/alias`, `@all`, a
    channel's `@all`);
  - the **agent address** (B3);
  - the **scope tokens**, which reach whom `say` with the matching `--org`,
    `--project`, `--machine`, `--here` and `--state` flags reaches (every
    live session of that scope but the sender), and combine as those flags
    combine;
  - the **log token**: a note recorded in the project's log, or in a
    channel's log when written with that channel (the untagged `say` and
    `say --in <channel>`), that prompts no one.

  Any other token refuses the whole call before anything is sent.

A list cannot mix native names with sminos tokens. To include this session's
own subagent in a sminos list, use its agent address (B3), which the listing
tool hands out; it then travels the sminos path and is logged. *Why:*
`tool.run` takes one `next` with its input pinned, and `$.session.send` runs
no other plugin's SendMessage hook and sends as the plugin, not the loop. A
mixed list would either lose the native pin or change the sender the
recipient sees. Splitting the whole `to` on spaces was weighed and rejected:
native names may hold spaces and pins.

**`to` is the whole audience; the body is opaque.** The CLI receives the
recipients and the body as separate inputs. No part of the body is read as
an address on any path that parses an audience today (`cmd_say`'s scan for
leading tags, `sminos_audience`'s split): not leading tags, not `@all`, not
blank lines, not malformed tags. A log note whose text begins with `@all`
prompts no one. Message text reaches the CLI on stdin, never on a command
line.

Every address any of the four tools hands out (an Agent result, a listing row,
a reply line, a thread's opening brief) is spelled exactly as `to` takes it,
so no agent ever composes an address. When the engine refuses a bare name
that sminos knows, the mod adds one line to the refusal naming the `@` form.
*Why the `@` rule rather than resolving any name sminos knows:* it makes
routing decidable from the text alone, and it composes with the engine's own
growing cross-session SendMessage and with other plugins' names.

The spelling of the new tokens is the executor's, under two constraints. They
must be unambiguous against existing tag forms and existing aliases: check
the live seats, and refuse the new words as aliases from then on. And the tool
description documents them. Suggested: `@org`, `@project:<p>`,
`@machine:<m>`, `@here`, `@state:<w>`, `@log`.

**Outcomes per recipient.** The result reports each recipient's outcome:
delivered, held and why, woken, refused and why, or **not known**. Not known
means the message was handed on but no answer says whether it arrived. It is
kept apart from both refusal and success. A partial delivery is never
reported as success, or as failure, of the whole.

### B3. The agent address: a subagent of a session

There is a sminos address form that names **one subagent of one session**.
Only sminos composes it; it reaches agents through B2's handouts. Its
spelling is the executor's, under two constraints:
- It parses unambiguously beside `@project/alias` and `@channel/alias`.
- It binds the **original session**, by an identity that resolves only to
  that session and its verified continuations (the same conversation going on
  in a successor). `@short` alone cannot be that identity, because it also
  follows a seat refill. A refill is a fresh launch with its own owners
  and reach, not a continuation, and a message for an agent of the earlier
  occupant is refused as stale.

**One delivery, one owner.** The agent target is part of the message's
event. The one deliverer that settles that event for the target session
makes the last hop into the agent, through the session's bridge. That
deliverer is the existing path (`deliver_next`), under its policy, hold,
wake and receipt rules. Delivery state is kept per loop, so two subagents of
one session are two recipients. No second deliverer runs beside it, such as
a direct `tell` added next to an ordinary `say`.

**Labelled by construction.** The event's text carries a label naming the
intended subagent. An older sminos copy sharing the log, which does not know
agent targets, still delivers a labelled message to the main loop, never an
unlabelled one.

Delivery to an agent address:

1. **Into that agent's queue.** The bridge uses the engine call the desk's
   `tell` already uses (`$.session.send({ to: { agentId } })`,
   `sminos/hooks/mods/bridge-agent-ops.tsx`). The text arrives in peer form
   (sender named, reply line, B4), not under the desk's `TELL_LINE`.
2. **An ended agent is revived** by the message, from its transcript, as
   native SendMessage revives one (the owner's ruling: the subagent that asked
   is the one that knows why). The existing `tell` refuses ended agents on
   purpose, for the desk. The peer delivery is a distinct mode, and the
   desk's `tell` keeps refusing. An agent **the person stopped**
   (`stoppedByUser`, `hooks/mods/resume-agent.ts`) is not revived: the
   engine refuses, and that refusal is rule 4's definite non-delivery.
3. **A stopped session is woken first**, as `sminos say` wakes one and under
   the same hold rules. The message then reaches the agent, not the main
   loop.
4. **Definite non-delivery goes to the main loop.** When delivery into the
   agent definitely did not happen, the message goes to that session's main
   loop, under the label, so the main loop can relay it with SendMessage.
   Definite means one of: no bridge (the mod not loaded); the bridge
   refused; the agent is unknown to the session; the person stopped the
   agent. A lost or timed-out bridge answer is **not known**, not a
   refusal: the bridge may already have queued the message (it emits before
   it waits, and a 504 cancels nothing). Such a message is reported as not
   known, and no second handoff follows unless a deduplicated check proves
   the first did not happen. Nothing is dropped silently, and the sender's
   result says which path was taken.

**Reach.** Agent addresses reach a subagent on this machine. Delivery to a
subagent of a session on another machine is in scope only if the existing
cross-machine message path carries the agent target **without a change to a
contract MAWS or the hub pins**. Otherwise such a message is delivered
labelled to that session's main loop, and the limit is logged in the
tech-debt tracker. *Why:* the hub and MAWS contracts are shared with another
repository, and this initiative must not move them.

`sminos/skills/sminos/scripts/sminos_tasks.py`'s `tell_agent` shows how a
bridge `tell` is posted. Its fallback, which treats a missing socket and a
lost answer alike, is **not** the rule here: rule 4 is. The Task Board's own
delivery is out of scope.

### B4. Replies go back to the loop that sent

- A SendMessage the mod routes through sminos **from a subagent** carries
  that subagent's agent address as its sender. The session part comes from
  the event's writer (B1); only the agent id is the sender's claim, made over
  a same-user channel like `from-name` today. It is shown, never used as a
  guard.
- The recipient's **reply line** names that address, so the reply goes back
  into the subagent and not to the main loop. A reply line for a message
  said in a channel keeps the channel: the reply is said in that channel,
  with member and outsider handled as `say --in` handles them today.
- The reply line (`reply_line` in `sminos/skills/sminos/scripts/sminos.py`)
  names the SendMessage form first. It keeps the Bash form for a recipient
  whose session has no mod: the sender cannot know which kind of session it
  is writing to, so the line must work for both.

### B5. Threads through Agent

- The mod registers a placeholder agent type (`$.agent.register`, as
  antigravity registers `neon`) that lists as `sminos:thread`. Its listing
  description states the choice criterion: the work will need back-and-forth
  with the human, or must outlive this task. It also states what the agent gets
  back: an answer at once, no completion notice, and messages by
  SendMessage.
- A `tool.run` hook on Agent turns a call naming that type into
  **`sminos spawn`**. *Why the CLI:* `spawn` is the one place that launches,
  records, logs `joined`, renders the opening brief and places channels; the
  mod never re-implements it.
  - The Agent call's fields map onto spawn: `name` → alias (when absent,
    derived from `description`); `subagent_type: "sminos:thread@<machine>"`
    names the host (B10); `prompt` → the task; `description` → the brief;
    `model`/`effort` → `--model`/`--effort`; `isolation: "worktree"` →
    `--worktree <alias>` on whichever host; `isolation: "remote"` → a new
    devcloud VM (B10).
  - The Agent call **returns at once, with what is known**:
    - If the spawn is confirmed within the call, the result is the thread's
      address and how to reach it, and it says no completion notice will
      come.
    - Otherwise the result is an **accepted request**: its id and the alias
      asked for. It is not yet a usable address. The launch may still be
      refused (an alias taken in the meantime), may take minutes (a new VM;
      enrollment alone can wait 660 s, `sminos_on.py`), or may end with an
      outcome that is not known (`sminos_on.py` tells an unknown outcome
      after launch apart from a refusal).
  - A pending spawn's outcome reaches the requesting loop by message (B3/B4:
    into the subagent that asked). The outcome is one of three: the address;
    the refusal with its reason; or "not known", with where to look before
    trying again.
  - The message is sent by an owner that outlives the hook. A process stream
    begun in a hook ends when that dispatch is aborted or the module unloads,
    so the hook cannot be that owner. Nothing retries a spawn blindly.
  - A spawn the CLI refuses within the call (for example, a live seat under
    that alias) is the call's refusal, with the CLI's reason.
- **Who may start one:** the main loop and any subagent. When a subagent
  starts one, spawn is told the subagent's agent address (a new spawn input).
  The thread's opening brief names that address as the one to report to.
  The agent address is kept apart from the record's authoritative origin.
  It is published (in `by`, in `joined` events, in listings across the org)
  only where the spawning session's own reference may be published: where
  `sminos_audience` withholds `origin.spawnerSession`, the agent address is
  withheld too. Today `member_json` passes `by` through unchanged, so this is
  new work, not existing behavior.
- **Refused:** in plan mode (a thread acts with its own permissions, which
  plan mode exists to prevent); from a workflow's agents and from a plugin's
  direct `agent.spawn` of the type (neither can be addressed back); and where
  the session is not interactive and has no daemon to keep the thread
  reachable, if that case exists (the executor checks).
- **The spec executors** (`agents/plan-executor.md`,
  `agents/task-executor.md`) keep relaying what they need from the human up
  the dispatch chain. Their definitions say a thread is not a way around that
  (the owner's ruling). *Why:* they act for the design session, which holds
  the human's context. This is a sentence in the definitions, not a hard
  block.

### B10. Threads on any host

The owner's ruling: an agent may start a thread on any machine of the org,
not only on this one. This branch builds the devcloud VM routes. The route to
another Mac waits on a coordinated spec with MAWS (below). That is the
fallback the owner approved for this case: the architectural review showed
that a Mac route over sminos's own log transport could not be made safe.

**Where a thread can go:**

| Host the call names | How it starts |
|---|---|
| none, or this machine | here, as B5 says |
| `@<machine>` that is a live devcloud VM | the existing `sminos spawn --on <vm>` (`sminos_on.py`), with all of its checks |
| `isolation: "remote"` | a new devcloud VM, by the existing `spawn --on new`; refused where devcloud is not installed |
| `@<machine>` together with `isolation: "remote"` | refused before anything is made: they name different destinations, and one of them is a billable new VM |
| `@<machine>` that is another Mac | refused in this version, saying so, and how to start a thread there by hand (from a session on that Mac, or from the desk) |
| any other `@<machine>` (retired, unknown, offline) | refused, saying why |

- **The VM routes keep the VM driver's own rules.** It runs only from a Mac,
  and it refuses a session whose reach is not the machine's default. It
  gives the thread the spawner's address through `--asked-from`. It also
  tells an outcome that is not known apart from a refusal. B5's pending
  answer carries these outcomes, including "not known: look before trying
  again".
- **Where the host is named.** As a suffix of the type,
  `subagent_type: "sminos:thread@<machine>"`, split at `tool.call` (B1's
  carrier paragraph). Only `sminos:thread` is listed; its listing
  description teaches the suffix, and the listing tool's machine view gives
  the hosts. *Why not `name`:* the owner first chose `alias@machine` in
  `name`, but Agent's `name` is shown to the model only where agent teams
  are on (M2, 2.1.346: hidden from the schema the model sees, though the
  engine still accepts it), so it cannot be what agents are taught. The type
  suffix keeps the `@machine` form with one listing line, which removes what
  the owner weighed against one listed type per host (a line per host,
  changing as VMs come and go). The design session made this call in the
  owner's place on 2026-12-12; per-host types stay the fallback.
- **The listing tool's machine view** (B7) tells the hosts a thread can be
  started on from this session apart from the rest of the directory. The
  directory (`sminos machines`) includes retired hosts and carries no live
  presence.

**The Mac route: requirements for the coordinated spec.** sminos reaches a VM
over `devcloud vm ssh`. A Mac cannot be reached that way: an ssh session
cannot open the Mac's login keychain, which claude needs (`sminos_on.py`, at
`is_org_machine`). What can start a session on a Mac is that machine's
daemon, which runs inside the owner's login. Getting a request to that
daemon safely needs things the hub and MAWS do not provide today, so the
route is designed with MAWS (MAWS is a separate repository). Whatever that
spec builds must meet these five requirements, which the review drew from
the code:

1. **A distinct authority.** An agent starting sessions on another machine
   is an authority of its own. It is not the desk's: the desk's spawn RPC
   needs the owner's device and a step-up, and machine grants exist for it
   (MAWS `src/endpoint/grades.ts`, `step-up.ts`). The target accepts a
   request only on evidence it trusts, all of it present and current:
   - the endpoint-attested owners of the requesting session's own event,
     equal to the target machine's current owners (exact equality,
     co-owners included);
   - a signer that is active;
   - an authenticated writer.

   Evidence that is missing, stale, withdrawn or partial refuses the
   request. A request that merely travelled is not evidence. Today's data
   does not provide this: `sminos_audience.machine_owners` reads a cached
   local resolution, and the welcome identity carries no owners.
2. **Confidentiality.** The task, the reply address and the result reach the
   target machine and the requester, and no one else. A log event from a
   listed session is readable across the org (`sminos_audience`; the
   endpoint computes an audience from session references, not machine
   names). Naming the target machine on an event is therefore not a
   visibility filter.
3. **Provenance.** The thread's provenance names the verified remote writer.
   It never names the local operator, a desk act, or a local parent invented
   to stand in. The thread's policy is no wider than the requester's.
4. **At most once, with a recoverable answer.** The spawn is one immutable
   operation, bound to the verified requester, the target, the project and
   the payload, so a conflicting replay is refused:
   - it is durably claimed before the launch;
   - it expires before its deduplication history can be dropped;
   - the same answer is replayed to the same requester after a restart;
   - a launch left unresolved is "not known", never a refusal that invites
     a retry;
   - the slow launch runs off the delivery pass.

   `sminos_rpc`'s ledger is the model for all of this.
5. **The outcome as a notice.** Every outcome, including a refusal made
   before any session exists, goes to the authenticated requester and
   request as a non-human notice. A session address the request merely
   supplies is never treated as authority.

This branch records that spec as a ticket on the board, with these
requirements and the review that produced them (commit `fdcde51b9`'s review
in this spec's history).

### B6. TaskStop on a thread

A TaskStop whose `task_id` begins with `@` is sminos's, claimed at
`tool.call` (B1's carrier paragraph says why `tool.run` cannot see it).

**The permission gate (the design session's condition; 6996a250c's message called it the owner's).** If the hook can have the
engine's permission checks and the auto-mode classifier judge the call before
it acts, it does, and no further limit applies. If it cannot, an `@` `task_id`
is claimed only for a thread this session or one of its subagents started
(that spawn already passed the checks), and every other `@` `task_id` is
refused, saying to stop it from the CLI, where the classifier sees it. Which
case held is recorded here: **the second (M2, measured on 2.1.346).** A
native TaskStop never reaches the classifier (its own check allows it), and
`$.tool.judge` is typed but absent at run time. The mod runs `$.tool.check`
(rules, mode, hooks), then stops only a thread whose record names this
session as its spawner; any other `@` `task_id` is refused, naming the CLI
command to run in Bash.

- **What it stops:** a thread that is a background session of this machine.
  It stops that session's process.
- **How:** a new operation, made under the thread's lifecycle coordination
  and confirming that the stop happened, as `stop_background_turn` does for a
  background job. The existing `sminos stop` verb, which stops a shell or
  monitor task inside a session, is left as it is.
- **After:** the seat stays, and the next message wakes the session under
  the usual hold rules. The result says so.
- **Refused, with the reason:**
  - a session its human opened;
  - a thread on another machine (in this version: the stop is that machine's
    CLI's; the limit is logged in the tech-debt tracker);
  - scope tokens and agent addresses.
- Retiring a thread stays a CLI verb. Any other `task_id` goes to the engine.

**A worktree seat wakes in its worktree (the design session's ruling, M2).**
`sminos spawn --worktree` used to run `claude --bg --worktree`, whose job row
records the main checkout, so a wake respawned the seat there (#89); a
wake-side repair made the engine delete the worktree it owned. So, for every
caller of `spawn --worktree`:
- sminos creates the worktree itself and launches the seat inside it,
  without the engine's `--worktree`. The path, the branch name and the base
  the branch is cut from match what the engine's `--worktree` gives
  (`worktree.baseRef`); an existing branch (a refilled seat) is reused, never
  recreated or reset.
- `retire` removes a worktree's directory only when `git status --porcelain
  --untracked-files=all --ignored=matching` is empty, never deletes the
  branch, and leaves a worktree that is not clean in place with a line saying
  so. This is the one existing verb whose behavior B9 lets change.
- Retire removes the directory only when, beyond a clean status, the
  checkout is the seat's own (its expected path, on its expected branch, not
  detached, not registered to another seat) and the seat's process is
  confirmed stopped; anything else is kept with a line saying why. A refill
  (`fill`, fresh or `--resume`) of a seat whose clean worktree was removed
  restores the checkout from the kept branch first. Repair of a stale
  registration touches only that registration (no repository-wide prune).
- The engine's other worktree settings (`worktree.symlinkDirectories`,
  `worktree.sparsePaths`) are reproduced. Where a WorktreeCreate hook is
  configured, sminos cannot run it, so that spawn keeps the engine's
  `--worktree` and the result says the #89 wake limit applies to it.
- Seats spawned before the change keep the old wake and are a known limit on
  #89.

### B7. A listing tool replaces ListAgents

ListAgents cannot be extended. Its `q` and `channel` parameters are described
to the model as "Not available in this build; leave unset", a text no hook
can change. It also has no scope field. And it is rarely used: 141 calls in the
owner's transcripts, 15 of them since `sminos list --subagents` replaced it
on 2026-10-24, all from main loops.

- The mod adds a tool of its own (by `tool.list` addition or
  `$.tool.register`, the executor's choice) whose schema carries what
  `sminos list`, `list --subagents`, `find` and `who` take: scope (project or
  projects, org, machine or machines, here, channel), states, words, the
  subagent view (own or a member's, `done`, `depth`, `all`), a question for
  `find` (its description says it spends one small-model call), an
  address for `who`, and the machine view: the hosts a thread can be started
  on from this session, told apart from the rest of the directory (B10).
- Every row carries the address in B2's spelling.
- In every loop where this tool is present, `tool.list` removes ListAgents.
- Name: the executor's. It must not collide with a built-in name in any
  spelling (the engine refuses such names), and ToolSearch must find it for
  "list agents" and for "sessions".

### B8. The doctrine and what sessions are told

**`sminos/skills/sminos/SKILL.md`, "What gets a session"** is replaced
by this text (the owner's ruling softened the absolute "a bounded task,
however large, is not a session"):

> **What gets a session.** A session is for work that has to persist, or that
> the human will talk with: a separable standing area of work, which outlives
> the task that revealed it and is kept by whichever session works on it, not
> by whoever started it; or work that needs a running conversation with the
> human — rounds of their judgment or taste — which a subagent cannot hold,
> since nothing a subagent writes reaches them and it ends with its report.
> Sessions divide work so that each keeps one area's details in its context;
> that gives no session authority over its area, and no one needs its consent
> to change it. Other bounded work usually runs best in the session that takes
> it on, with subagents for its depth: a session is one more seat to tend and
> a context that idles. Work for later belongs in the project's backlog, where
> it keeps one, rather than in a session spawned to wait for it: whoever takes
> it up runs it. A spawned session idles between messages: nothing wakes it
> unless a member, the human, or a schedule sends it something.

The skill and the session-start guide (`guide_text` in `sminos.py`) both
teach the four tools first. The CLI remains the route for what the tools do
not cover: channels, watch, steer, the sheet, retire and the rest. The guide
teaches the tools only where the mod is loaded; elsewhere it teaches the CLI
as today. The skill's line "SendMessage is the harness's: it reaches your own
subagents…" becomes the unified surface. Agent-facing wording follows
`doperpowers:writing-skills`. Apart from the quoted paragraph, the wording is
the executor's.

### B9. Scope boundaries

Not touched:
- MAWS and hub wire contracts, and the published sets under `sminos/types/`.
- The Task Board's delivery.
- The desk's `tell` semantics.
- The antigravity plugin.
- Every CLI verb's existing behavior, but for B6's worktree ruling (spawn's
  worktree made by sminos, retire's clean-only removal). The CLI gains inputs
  (B3's sender, B5's spawner) but changes no existing output a script reads.

### Architectural Notes / Pitfalls (provisional)

- **Hook order.** sminos sits outside doperpowers and every user-tier plugin
  (`prependPlugins`), so its SendMessage/TaskStop/Agent hooks run before
  antigravity's. Passing non-sminos input through `next` unchanged is what
  keeps antigravity's names working. `doperpowers`' `resume-agent.ts` rewrites
  `session.send` addresses of resumed agents, and B3's `$.session.send`
  passes through it, which is wanted.
- **Hook budget and dispatch abort.** A `tool.run` hook has the engine's 10 s
  budget, and only `$` calls stop that clock. A spawn or a multi-recipient
  `say` that may take longer waits in `$` calls (`$.process`), never on a bare
  promise (`hooks/mods/CLAUDE.md`, `sminos/hooks/mods/CLAUDE.md` "Work that
  must outlive a hook").
- **Prompt submission.** The host refuses `$.prompt.submit` from a tool hook.
  Anything that must reach the spawner later (a `--on new` outcome) goes as a
  sminos message, or through a `session.start` timer as antigravity does.
- **`$` only in top-level functions of the same file** (the validator's rule).
- **A thread's alias is also its engine name** (`spawn_fresh`'s docstring), so
  a bare-name SendMessage to a local seat may be delivered by the engine's own
  peer path, unlogged. B2's `@` rule leaves that as is; the guide teaches `@`.

### Empirical Unknowns

- **U1, recipient resolution before `tool.run`: resolved (M1, 2.1.346).**
  Validation refuses an `@` in `to` before `tool.run`; `tool.call` hears it
  and may rewrite or answer the call. B1's carrier paragraph is the result.
- **U2, revival after a restart: holds (M1, 2.1.346).** After the session's
  process restarted (`--resume`), `$.session.send({ to: { agentId } })`
  revived a finished subagent and it answered; B3 rule 2 needs no fallback
  for that case.
- **U4, `@` in Agent's `name`: refused by the schema (M1, 2.1.346).** And
  `name` is shown to the model only under agent teams (M2). The host rides
  as a type suffix instead (B1, B10); `name`, where given, is the alias.
- **U3, the Agent result shape.** Does the engine accept a hook-made Agent
  result that is no subagent, without expecting a later notification?
  Antigravity's `async_launched` precedent suggests yes; confirm in M2.

## Plan of Work

The branch spans the CLI (`sminos.py`, 23k lines), the bridge, the daemon
paths and the mod, more than one executing context holds. Addresses come
first because threads and the listing tool hand them out. Threads on VMs
(M4) build on M2's thread spawn.

### M1 — Addresses and SendMessage routing

- **Goal:** B2, B3 and B4. SendMessage reaches sessions, several recipients,
  scopes, the log, and a subagent of a session (into its queue, reviving it
  if ended, waking its session), and replies return to the sending
  subagent.
- **Proves:** acceptance A1–A5. Resolved U1 and U2 first (and measured U4).
- **Exposes:** the agent address and the sender input, which M2 and M3 hand
  out.

### M2 — Threads through Agent, and TaskStop

- **Goal:** B5 and B6, plus B8's doctrine paragraph and the executor
  definitions' sentence.
- **Proves:** A6–A8. Resolves U3.
- **Consumes:** M1's agent address, given to spawn as the spawner.

### M4 — Threads on VMs

- **Goal:** B10's table. Threads on an existing VM and on a new VM, through
  the VM driver. Every other host refused with its reason. The Mac route's
  ticket registered on the board (`task:tickets`), carrying B10's
  requirements.
- **Proves:** A12.
- **Consumes:** M2's thread spawn and its pending answer.
- **Order:** after M2. It may land before or after M3.

### M3 — The listing tool, the guide, and the public face

- **Goal:** B7 and the rest of B8 (skill, guide, reply line wording).
  Also: `docs/whats-inside.md` and the sminos README rows, and version bumps
  (`scripts/bump-version.sh --plugin sminos`; `doperpowers` for the
  `agents/` edit).
- **Proves:** A9–A10, and A11 across the branch.

## Acceptance & Verification

Interactive checks run in real sessions on the Mac with the mod loaded.
Each is also covered by a hermetic test where the logic can be exercised
without a model (`bash sminos/tests/run-sminos-tests.sh`,
`sminos/tests/mods/run.sh`). The engine-dependent ones get a by-hand
`live-*-check` beside the existing ones in `sminos/tests/mods/`.

- **A1, sessions.** From a main loop, `SendMessage({to: "@<alias>",
  message})` to a live seat delivers it.
  - `sminos chat` shows it in the project log as this session's peer
    message, never as the human's words.
  - The recipient sees a reply line naming `SendMessage` to the sender's `@`
    address.
  - A stopped seat is woken by it.
  - A mod call with no session to name is refused (hermetic test).
- **A2, several recipients.** `to: "@a @b"` reaches both, and the result
  lists each one's outcome. With one recipient retired, the other is still
  delivered, and the result says which one failed and why. A session's own
  subagent, given by its agent address in such a list, receives the message
  too.
  - Native `to` values pass through untouched: `worker`, `name [ref]`, and a
    name with spaces.
  - A list that mixes native names with `@` tokens is refused before
    anything is sent.
- **A3, scopes, the log, and the body.**
  - A scope token reaches exactly the sessions `say` with the same filters
    reaches: every live session of the scope but the sender. That is not
    `list`'s rows, which include ended sessions and non-members.
  - The log token records a note in the project log, and, with a channel,
    in the channel's log. Either way it prompts no session.
  - A log note whose body begins with `@all` prompts no one. A body that
    begins with `@b`, sent to `@a`, reaches `@a` only.
- **A4, unchanged native behavior.** A bare subagent name, an agent id,
  `main` from a subagent, and an `antigravity:neon` agent id or name behave
  exactly as on `main` today. A claimed call whose hook fails is refused, not
  run natively. Where the mod is not loaded, SendMessage, Agent, TaskStop and
  ListAgents are unchanged.
- **A5, subagents of a session.** A seat sends to the agent address of a
  running subagent:
  - The message appears in that subagent's transcript.
  - The subagent's reply (SendMessage to the sender's `@` address, from
    inside the subagent) reaches the seat, with the subagent's address as
    the sender.
  - Two subagents of one session, each sent its own message, each receive
    exactly theirs.
  - Sent after the subagent finished, the message revives it.
  - Sent while its session was stopped, the message wakes the session and
    revives the agent (if U2 failed, it lands in the main loop, labelled).
  - With no bridge, or for an agent the person stopped, the message lands in
    the main loop with the label.
  - A bridge answer delayed past the timeout is reported as not known, and
    the message is delivered once (hermetic).
  - A message for an agent of a seat's earlier occupant, after a refill, is
    refused as stale.
  - An older sminos copy delivering the event delivers it labelled
    (hermetic).
  - A reply to a message said in a channel is said in that channel, both
    when the subagent's session is a member and when it is an outsider.
- **A6, a thread from the main loop.** `Agent({subagent_type:
  "sminos:thread", name: "t1", description, prompt})` returns at once,
  either with `@t1`'s address or with an accepted request that is followed
  by a message giving the address.
  - `sminos list` shows `t1` with this session as `by`, and with this
    session's owners and policy.
  - The thread's first message arrives in the main loop.
  - `isolation: "worktree"` gives it `.claude/worktrees/t1`.
  - Hermetic tests show three things: a launch interrupted after it was
    accepted, and a lost outcome, each reach the requester as "not known"
    with where to look; and neither is retried.
  - `isolation: "remote"` is refused where devcloud is not installed. With
    devcloud it opens the thread on a new VM, which costs money, so that
    check runs by hand only with the owner's yes; otherwise the PR names it
    as not run.
- **A7, a thread from a subagent.** The same call from a subagent gives a
  thread that reports to the subagent's address; its messages land in that
  subagent (A5's paths). Where the spawner's session reference is withheld
  from an audience, the agent address is withheld from that audience too:
  from `by`, from `joined`, and from listings across the org. In plan mode,
  and from a workflow agent, the call is refused with its reason.
- **A8, TaskStop.** `TaskStop({task_id: "@t1"})` stops t1's process, and the
  result confirms the stop. `sminos list` shows t1 stopped, with its seat
  kept. The next SendMessage to `@t1` wakes it. TaskStop is refused, with its
  reason, for a session its human opened, for a thread on another machine,
  and for a scope or agent address. `sminos stop <member> <task>` behaves as
  before.
- **A9, the listing tool.** It lists this session's subagents and the
  project's sessions in one call. Its filters select other projects, the org,
  another machine and a channel, matching `sminos list` with the same filters.
  A question returns `find`'s answer. Every row's address works as a
  SendMessage `to`. ListAgents is absent from the tool list (main and
  subagent loops) where the mod is loaded, and present where it is not.
- **A10, what sessions are told.** A new session's start guide names the
  tools as the way to spawn, message, list and stop, and the CLI for the
  rest. Where the mod is not loaded, the guide teaches the CLI as today. The
  skill's "What gets a session" reads as B8 quotes it. Both spec executors'
  definitions say what they need from the human goes up the chain, not into
  a thread.
- **A12, threads on other hosts.**
  - `subagent_type: "sminos:thread@<live vm>"`, `name: "t3"`, starts the
    thread on that VM: the call returns at once, and the outcome follows by message. `sminos list --org` shows `t3`
    there, with `by` as A7 qualifies it.
  - `subagent_type: "sminos:thread@mini"` is refused, saying Macs are not supported yet and how
    to start a thread there by hand.
  - A retired or unknown machine is refused, saying why.
  - `subagent_type: "sminos:thread@<vm>"` with `isolation: "remote"` is refused before anything
    is made.
  - `isolation: "remote"` alone (a new VM, which costs money) runs by hand
    only with the owner's yes; otherwise the PR names it as not run.
  - The Mac route's ticket exists on the board.
- **A11, gates.** `bash sminos/tests/run-sminos-tests.sh`,
  `sminos/tests/mods/run.sh`, `tests/mods/typecheck.sh`, and
  `claude plugin validate sminos` pass; `ci-gate` is green on the branch head.

**Verification call:** one architectural spec review
(`doperpowers:adversarial-reviewer`) before execution. At PR time, the
finished branch gets `doperpowers:review-code` at **high**: the change
crosses the CLI, the bridge and the mod, and decides where messages go.
Interactive checks the executing environment cannot run are named in the PR
as not run. `mini` is enrolled and live, so A5's cross-machine case can
run.

## Outcomes & Retrospective

**Shipped (2026-12-13).** All four tools reach sessions where the mod is
loaded: SendMessage to `@` addresses (sessions, scopes, the log, and a
subagent of any session on this machine, reviving it when it has ended);
Agent `sminos:thread` (here, on a live devcloud VM, on a new VM); TaskStop on
this session's own local threads; and ListSessions in ListAgents' place. The
execution account, with what did not run live and why, is
[the execution report](2026-12-12-sminos-agent-tools-execution-report.md).

**What the engine changed in the design.** Every bet the spec made on the
engine's input path failed in the same way: validation runs between
`tool.call` and `tool.run` and refuses an `@` in all three tools (U1, U4),
`name` is hidden without agent teams, the classifier cannot be reached from a
hook, and `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS` no longer gates mods. Each was
measured before anything was built on it. The fixes (the `＠` carrier, the
type suffix for the host, TaskStop limited to this session's own threads)
kept B1's intent. *Lesson:* a spec that rides an engine's tools should list,
as unknowns, every field it puts text into, and the first milestone should
probe them all at once. One probe plugin settled U1, U4 and the TaskStop case
in M1's first hour.

**Where the cost went.** The pre-existing worktree wake bug (#89) took four
review rounds once the fix moved worktree creation into sminos. A clean `git
status` turned out not to mean disposable (detached commits, shared seats, a
live process, a later resume), and each round found the next way to lose
work. *Lesson:* taking over a resource's lifecycle from the engine means
taking over every invariant the engine kept without saying so. Enumerate them
before the first line (who else uses it, what refers to it, what restores
it), not one review round at a time.

**The whole-branch read earned its cost.** Every milestone was reviewed clean
at its frontier, yet the high-rung whole-branch review still found a
misdelivery across a seat refill, a reply route that refused itself, and
peer-tell answers that could hand a message off twice. All three sit on seams
between milestones, which no frontier reviewer saw whole.

**Open.** The VM routes' live run waits on the owner's GCP billing (t89). The
Mac route is #871. Five folds the design session made from the architectural
reviews await the owner's confirmation in the PR (Progress).
