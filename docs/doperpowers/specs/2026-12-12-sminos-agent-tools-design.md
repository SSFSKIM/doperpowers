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
  machine or on any enrolled machine of the org: a devcloud VM, a new VM, or
  another Mac.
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
(`sminos/hooks/mods/`), loaded only where `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`.

## Progress

- [x] (2026-12-12) Design approved by the owner in conversation (session
  `agent-thread-spawn`), including: all four tools, everything `sminos say`
  does through SendMessage (several recipients, broadcasts, log notes), a
  message to an ended subagent revives it, spec executors relay human needs up
  the chain rather than starting threads, and a new listing tool in place of
  ListAgents.
- [ ] Architectural spec review folded.
- [ ] M1: addresses and SendMessage routing.
- [ ] M2: threads through Agent, and TaskStop.
- [x] (2026-12-12) The owner added threads on any host (B10, M4): VMs and
  other enrolled Macs, the host named as `alias@machine`.
- [ ] M3: the listing tool, the doctrine and the guide.
- [ ] M4: threads on any host.
- [ ] Whole-branch review and PR.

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

*Why native names rather than custom tools:* a mod can rewrite a tool's
description but cannot add parameters to it. SendMessage was nonetheless kept
because the engine's own texts, the models' habits and all subagent traffic
already point at it, and its `to` field takes any single line of text (the
engine checks only "must be a single-line recipient name or address", read
from the 2.1.346 binary). That one line is enough to carry everything (B2).
Replacing SendMessage with a custom tool was weighed and rejected: the
engine's texts would keep sending agents to a tool that no longer exists.
ListAgents is the opposite case (B7).

### B2. One address language, and `@` means sminos

A SendMessage `to` is one line of space-separated recipient tokens:

- A token that begins with `@` is sminos's. It covers every tag `sminos say`
  already accepts (`@alias`, `@"a b"`, `@alias#short`, `@short`,
  `@project/alias`, `@channel/alias`, `@all`, a channel's `@all`), plus:
  - the **agent address** (B3),
  - the **scope tokens**, which do what `say`'s `--org`, `--project`, `--machine`,
    `--here` and `--state` flags do and combine with each other as those
    flags combine,
  - the **log token**: recorded in the project log, delivered to no one, the
    untagged `sminos say`.
- Any other token goes to the engine (`next` / `$.session.send`) as today.

Every address any of the four tools hands out (an Agent result, a listing row,
a reply line, a thread's opening brief) is spelled exactly as `to` takes it,
so no agent ever composes an address.

*Why the `@` rule rather than resolving any name sminos knows:* it makes
routing decidable from the text alone, and it composes with the engine's own
growing cross-session SendMessage and with other plugins' names. Without it,
a bare `parser` could mean a subagent, a local engine peer and a seat, with a
different delivery path for each. When the engine refuses a bare name that
sminos does know, the mod adds one line to the refusal naming the `@` form.

The spelling of the new tokens is the executor's, under two constraints. They
must be unambiguous against existing tag forms and existing aliases: check
the live seats and refuse the new words as aliases from then on. And they are
documented in the tool description. Suggested: `@org`, `@project:<p>`,
`@machine:<m>`, `@here`, `@state:<w>`, `@log`.

A `to` that mixes tokens is split: the sminos tokens go through the CLI (one
`say` per group the CLI can express in one call), the rest to the engine. The
result reports **each recipient group's outcome** (delivered, held and why,
woken, refused and why). Partial delivery is never reported as success or as
failure of the whole.

### B3. The agent address: a subagent of a session

There is a sminos address form that names **one subagent of one session**.
Only sminos composes it; it reaches agents through B2's handouts. Its
spelling is the executor's, but it must parse unambiguously beside
`@project/alias` and `@channel/alias`, and it must name the session in a form
that stays valid across that session's continuation (as `@short` does today).

Delivery to an agent address:

1. **Into that agent's queue**, through the session's bridge, by the engine
   call the desk's `tell` already uses (`$.session.send({ to: { agentId } })`,
   `sminos/hooks/mods/bridge-agent-ops.tsx`). The text arrives in the peer
   form (sender named, reply line, B4), not under the desk's `TELL_LINE`.
2. **An ended agent is revived** by the message, from its transcript, as
   native SendMessage revives one (the owner's ruling: the subagent that asked
   is the one that knows why). The existing `tell` refuses ended agents on
   purpose, for the desk. The peer delivery is a distinct mode, and the
   desk's `tell` keeps refusing.
3. **A stopped session is woken first**, as `sminos say` wakes one, and the
   message then reaches the agent, not the main loop.
4. **When delivery into the agent is impossible**, the message goes to that
   session's **main loop**, under a header naming the intended subagent and
   its id, so the main loop can relay it with SendMessage. Impossible means:
   no bridge (function hooks off), the bridge refuses, or the agent's id is
   unknown to the session. Nothing is dropped silently, and the sender's
   result says which path was taken.

**Reach.** Agent addresses reach a subagent on this machine. Delivery to a
subagent of a session on another machine is in scope only if the existing
cross-machine message path carries the agent target **without a change to a
contract MAWS or the hub pins**. Otherwise such a message takes rule 4's
path on the receiving machine, landing in the main loop with the header, and
the limit is logged in the tech-debt tracker. *Why:* the hub and MAWS
contracts are shared with another repository; this initiative must not move
them.

`sminos/skills/sminos/scripts/sminos_tasks.py`'s `tell_agent` and its
fallback to a notice are prior art for rules 1 and 4 (the Task Board delivers
a human's answer to the subagent that asked). Reuse or share its code at the
executor's discretion. The Task Board's own delivery is out of scope.

### B4. Replies go back to the loop that sent

- A SendMessage the mod routes through sminos **from a subagent** carries that
  subagent's agent address as its sender. The recipient's reply line names
  that address, so the reply goes back into the subagent and not to the main
  loop. The sender address is a claim made over a same-user channel, like
  `from-name` today: it is shown, never used as a guard.
- The **reply line** sminos appends to a peer message (`reply_line` in
  `sminos/skills/sminos/scripts/sminos.py`) names the SendMessage form first.
  It keeps the Bash form for a recipient whose session has no mod. The sender
  cannot know which kind of session it is writing to, so the line must work
  for both.
- Message text reaches the CLI on stdin, never on a command line, so no shell
  ever sees it.

### B5. Threads through Agent

- The mod registers a placeholder agent type (`$.agent.register`, as
  antigravity registers `neon`) that lists as `sminos:thread`. Its listing
  description states the choice criterion: the work will need back-and-forth
  with the human, or must outlive this task. It also states what the agent gets
  back: an address, at once; no completion notice; messages by SendMessage.
- A `tool.run` hook on Agent turns a call naming that type into
  **`sminos spawn`**. *Why the CLI:* `spawn` is the one place that launches,
  records, logs `joined`, renders the opening brief and places channels; the
  mod never re-implements it.
  - The Agent call's fields map onto spawn: `name` → alias (when absent,
    derived from `description`), and `name: "<alias>@<machine>"` names the
    host (B10); `prompt` → the task; `description` → the brief;
    `model`/`effort` → `--model`/`--effort`; `isolation: "worktree"` →
    `--worktree <alias>` on whichever host; `isolation: "remote"` → a new
    devcloud VM (B10).
  - The Agent call **returns at once**. Its result gives the thread's address,
    says no completion notice will come, and says how to reach the thread. A
    spawn on another host can take minutes (a new VM takes several): the call
    still returns at once, saying the thread is being started there, and the
    spawner learns the outcome by message.
  - A spawn the CLI refuses (for example, a live seat under that alias) is
    the call's refusal, with the CLI's reason.
- **Who may start one:** the main loop and any subagent. When a subagent
  starts one, spawn is told the subagent's agent address (a new spawn input).
  The thread's opening brief and its record then name that address as its
  spawner, and `list` shows it as `by`.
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

The owner's ruling: an agent may start a thread on any enrolled machine of
the org, not only on this one.

**Where a thread can go:**

| Host the call names | How it starts |
|---|---|
| none | here, as B5 says |
| `@<machine>` that is a devcloud VM | the existing `sminos spawn --on <vm>` (`sminos_on.py`) |
| `isolation: "remote"` | a new devcloud VM, the existing `spawn --on new`; refused where devcloud is not installed |
| `@<machine>` that is another enrolled machine (a Mac such as `mini`) | the **spawn request** below |
| `@<this machine>` | here |

The host is named in `name` (`alias@machine`). That is the form `sminos list`
already shows a session's machine in, and Agent has no free field for it.
If the engine refuses an `@` in `name` (U4), the fallback is one listed agent
type per reachable host (`sminos:thread@mini`). The owner weighed that
fallback as the alternative: it is easier for agents to see, but it costs a
listing line per host and changes the listing as VMs come and go. The
listing tool's machine view (B7) shows which machines a thread can go to.

**Why a new path for a Mac.** sminos reaches a VM over `devcloud vm ssh`. A
session cannot be opened on a Mac that way: an ssh session cannot open the
Mac's login keychain, which claude needs (`sminos_on.py`'s note at
`is_org_machine`). What does start a session on a Mac from elsewhere is that
machine's own **daemon**, which runs inside the owner's login. The desk's
spawn RPC (`sminos_rpc.spawn`) has the daemon run `sminos spawn` locally.
Today only the owner's own devices can send that RPC.

**The spawn request (binding):**
- **Who carries it out:** the target machine's daemon, running `sminos spawn`
  locally, as the RPC does. The target is the only judge: the requesting
  machine decides nothing on the target's behalf.
- **The target's own policy holds,** with the checks the RPC applies
  (`sminos_rpc`'s docstring, check 5): read-only refuses every request; the
  spawn runs only in a known checkout of the project; and the permission mode
  is no looser than the target's ceiling.
- **Who may ask:** a session whose owner is the target machine's owner. The
  target verifies this from data it trusts, never from the requester's claim.
  If no such data exists, that is a blocker to bring back to the spec's
  author, not something to approximate.
- **At most once:** each request carries an id, and the target never runs a
  request twice, however often it is delivered (as the RPC's `opId` ledger
  guarantees for RPCs).
- **The outcome goes back to the requester:** the thread's address or the
  refusal with its reason, by message to the requesting loop (B3/B4: a
  subagent that asked hears it in that subagent). The thread itself is
  spawned with the requester's address as its spawner, so its own messages
  reach the requester as a local thread's do.

**Transport.** The request travels the way sminos already carries one
machine's request for another to act on. A channel request is the
precedent: an event in a log the target reads, carried out by the target's
daemon pass, with the sender verified (`sminos_channels`' docstring,
"Requests" and "Across machines"). It travels **without changing any
contract the hub or MAWS pins** (B9). If the hub cannot carry it without such
a change (it validates event kinds, or requires a reach permit it does not
grant), the Mac part becomes a separate spec coordinated with MAWS (U5).
This branch then ships every other row of the table, and `@<mac>` is
refused, saying it is not supported yet and how to start a thread there by
hand.

*Why this trust step is acceptable:* agents already start processes on other
machines when they wake a stopped session there by messaging it. This adds
starting a new session in a checkout the target already knows, under the
target's own ceiling, for its owner's sessions only.

### B6. TaskStop on a thread

A TaskStop whose `task_id` begins with `@` is sminos's: it stops that
session's process (`sminos stop`). The seat stays, and the session's next
message wakes it. The result says so. Retiring a thread stays a CLI verb. Any
other `task_id` goes to the engine.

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
  address for `who`, and the machine view (`sminos machines`: which machines
  a thread can be started on, B10).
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
- Every CLI verb's existing behavior. The CLI gains inputs (B3's sender, B5's
  spawner) but changes no existing output a script reads.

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

- **U1, recipient resolution before `tool.run`.** Does SendMessage's
  validation resolve `to` before `tool.run`? If it did, an `@` token would be
  refused before the mod saw it. Antigravity's own names get through, which
  suggests not. Resolve with a live check first in M1. If it does resolve
  first, rewrite at an earlier event or route through `session.send`, and
  revise B1.
- **U2, revival after a restart.** Does `$.session.send({ to: { agentId } })`
  revive a finished subagent after its session's process restarted (woken by
  sminos)? Resolve with a live check in M1. If not, rule 4's main-loop
  path applies to that case, and B3 says so.
- **U4, `@` in Agent's `name`.** Does the engine accept `alias@machine` in
  Agent's `name`? Resolve with a live check in M2. If not, use B10's
  per-host agent types.
- **U5, the request over the hub.** Can the spawn request reach another
  machine without changing a contract the hub or MAWS pins? Resolve first in
  M4, by reading the hub plane's handling of event kinds
  (`sminos_hublog.py`, `sminos_audience.py`, the words gate) and by sending
  a live request to `mini`. If not, B10's fallback applies.
- **U3, the Agent result shape.** Does the engine accept a hook-made Agent
  result that is no subagent, without expecting a later notification?
  Antigravity's `async_launched` precedent suggests yes; confirm in M2.

## Plan of Work

The branch spans the CLI (`sminos.py`, 23k lines), the bridge, the daemon
paths and the mod, more than one executing context holds. Addresses come
first because threads and the listing tool hand them out. Threads on other
hosts (M4) build on M2's thread spawn.

### M1 — Addresses and SendMessage routing

- **Goal:** B2, B3 and B4. SendMessage reaches sessions, several recipients,
  scopes, the log, and a subagent of a session (into its queue, reviving it
  if ended, waking its session), and replies return to the sending
  subagent.
- **Proves:** acceptance A1–A5. Resolves U1 and U2 first.
- **Exposes:** the agent address and the sender input, which M2 and M3 hand
  out.

### M2 — Threads through Agent, and TaskStop

- **Goal:** B5 and B6, plus B8's doctrine paragraph and the executor
  definitions' sentence.
- **Proves:** A6–A8. Resolves U3.
- **Consumes:** M1's agent address, given to spawn as the spawner.

### M4 — Threads on any host

- **Goal:** B10. A thread can start on an existing VM, on a new VM, or on
  another enrolled Mac through the spawn request.
- **Proves:** A12. Resolves U5 first. If U5 fails, M4 ships the VM rows and
  the refusal for Macs, and the Mac spawn request is recorded as its own
  spec to write with MAWS.
- **Consumes:** M2's thread spawn and M1's addresses (the requester's
  address travels with the request).
- **Order:** after M2. It may land before or after M3.

### M3 — The listing tool, the guide, and the public face

- **Goal:** B7 and the rest of B8 (skill, guide, reply line wording).
  Also: `docs/whats-inside.md` and the sminos README rows, and version bumps
  (`scripts/bump-version.sh --plugin sminos`; `doperpowers` for the
  `agents/` edit).
- **Proves:** A9–A10, and A11 across the branch.

## Acceptance & Verification

Interactive checks run in real sessions on the Mac with function hooks on.
Each is also covered by a hermetic test where the logic can be exercised
without a model (`bash sminos/tests/run-sminos-tests.sh`,
`sminos/tests/mods/run.sh`). The engine-dependent ones get a by-hand
`live-*-check` beside the existing ones in `sminos/tests/mods/`.

- **A1, sessions.** From a main loop, `SendMessage({to: "@<alias>",
  message})` to a live seat delivers it. `sminos chat` shows it in the project
  log. The recipient sees a reply line naming `SendMessage` to the sender's
  `@` address. A stopped seat is woken by it.
- **A2, several recipients and mixed recipients.** `to: "@a @b worker"`
  (two seats and one of this session's subagents) reaches all three. The
  result lists each recipient's outcome. With one recipient retired, the
  others are still delivered and the result says which one failed and why.
- **A3, scopes and log.** A scope token delivers to exactly the sessions
  `sminos list` shows under the same filters (here, a project, a machine;
  `org` where an org exists). The log token appears in `sminos chat` and
  prompts no session.
- **A4, unchanged native behavior.** A bare subagent name, an agent id,
  `main` from a subagent, and an `antigravity:neon` agent id behave exactly
  as on `main` today. With function hooks off, SendMessage, Agent, TaskStop
  and ListAgents are unchanged.
- **A5, subagents of a session.** A seat sends to an agent address of a
  running subagent: the message appears in that subagent's transcript, and
  the subagent's reply (SendMessage to the sender's `@` address from inside the
  subagent) reaches the seat with the subagent's address as sender. The same
  send after the subagent finished revives it. After its session was stopped,
  the send wakes the session and revives the agent (or, if U2 failed, lands
  in the main loop with the header naming the agent). With no bridge, it
  lands in the main loop with that header.
- **A6, a thread from the main loop.** `Agent({subagent_type:
  "sminos:thread", name: "t1", description, prompt})` returns at once with
  `@t1`'s address and no completion pending. `sminos list` shows `t1` with
  this session as `by`. The thread's first message arrives in the main loop.
  `isolation: "worktree"` gives it `.claude/worktrees/t1`. `isolation: "remote"`
  is refused where devcloud is not installed. With devcloud it opens the thread
  on a new VM, which costs money, so that check runs by hand only with the
  owner's yes. Otherwise the PR names it as not run.
- **A7, a thread from a subagent.** The same call from a subagent gives a
  thread whose `by` is the subagent's address. Its messages land in that
  subagent (A5's paths). In plan mode, and from a workflow agent, the call
  is refused with its reason.
- **A8, TaskStop.** `TaskStop({task_id: "@t1"})` stops t1's process.
  `sminos list` shows it stopped with its seat kept. The next SendMessage to
  `@t1` wakes it.
- **A9, the listing tool.** It lists this session's subagents and the
  project's sessions in one call. Its filters select other projects, the org,
  another machine and a channel, matching `sminos list` with the same filters.
  A question returns `find`'s answer. Every row's address works as a
  SendMessage `to`. ListAgents is absent from the tool list (main and
  subagent loops) where the mod is loaded, and present where it is not.
- **A10, what sessions are told.** A new session's start guide names the
  tools as the way to spawn, message, list and stop, and the CLI for the
  rest. With function hooks off, the guide teaches the CLI as today. The
  skill's "What gets a session" reads as B8 quotes it. Both spec executors'
  definitions say what they need from the human goes up the chain, not into
  a thread.
- **A12, threads on other hosts.** From the macbook, `Agent({subagent_type:
  "sminos:thread", name: "t2@mini", …})` returns at once. `sminos list --org`
  shows `t2` running on `mini` with the caller as `by`. Its first message
  reaches the caller, which may be a subagent. The same call is refused, with
  the target's reason, while `mini` is read-only, and for a project `mini`
  has no checkout of. Hermetic tests show the target refusing a request whose
  owner is not its owner, and running a request delivered twice only once.
  `name: "t3@<existing vm>"` starts the thread on that VM. `isolation:
  "remote"` (a new VM, which costs money) runs by hand only with the owner's
  yes; otherwise the PR names it as not run. If U5 failed, `name: "t2@mini"`
  is refused, saying Macs are not supported yet.
- **A11, gates.** `bash sminos/tests/run-sminos-tests.sh`,
  `sminos/tests/mods/run.sh`, `tests/mods/typecheck.sh`, and
  `claude plugin validate sminos` pass; `ci-gate` is green on the branch head.

**Verification call:** one architectural spec review
(`doperpowers:adversarial-reviewer`) before execution. At PR time, the
finished branch gets `doperpowers:review-code` at **high**: the change
crosses the CLI, the bridge and the mod, and decides where messages go.
Interactive checks the executing environment cannot run are named in the PR
as not run. `mini` is enrolled and live, so A12's Mac check and A5's
cross-machine case can run.

## Outcomes & Retrospective

Pending.
