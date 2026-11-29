# Fleet View: the owner's view of the agent fleet, by channel (2026-11-28)

> **Status:** a design in discussion with the owner, not approved for building. This document records the discussion of 2026-11-27 and 2026-11-28: what the owner ruled, what was proposed and not ruled, and what is open. The look and the layout are not settled. Nothing is cut into children yet, and no execution section is written. **Parent:** root, the project's standing purpose (`CLAUDE.md`: sminos as the family that lets many sessions work for one owner). **Builds on:** sminos's channels and threads (`docs/doperpowers/specs/2026-11-17-sminos-channels-and-threads-design.md`, closed); the question sheet (MAWS's composite `docs/doperpowers/specs/2026-11-23-question-sheet-design.md` and its child C6's `docs/doperpowers/specs/2026-11-28-question-sheet-c6-remote-design.md`); the Task Board (`docs/doperpowers/specs/2026-11-27-task-board-design.md`); session search (`docs/doperpowers/specs/2026-11-23-sminos-session-search-design.md`). It replaces MAWS's Overview and the session groups the UX wave left to a design round (MAWS `docs/doperpowers/specs/2026-11-12-ux-wave/U13-tabs-new-chat-groups.md`, "Groups"; MAWS ticket 596). **Home:** this repository, as the Task Board's is, since the unit spans sminos and MAWS and its nearest siblings live here; the UI is MAWS's, and MAWS-side children write their execution documents in MAWS.

## Purpose

The owner works with agents in two modes. In the **foreground**, the owner and an agent discuss an idea until it can be executed: the open-ended, architectural, taste- and judgment-heavy part of the work, done in a chat, sometimes with an HTML artifact or images beside it. It is intellectually the heaviest part but not the longest. In the **async** mode, a plan has been agreed, written down and handed to sessions that execute it, often by orchestrating others, for days, weeks or months. A spike, an experiment or a later cut brings the owner back to the foreground; the rest of the time the sessions know what to do and need the owner only now and then.

Only a few sessions can be held in the foreground at once, so the number of sessions that can run is set by how cheaply the owner can serve the async ones. The question sheet and the Task Board were built for that: a session's question and a task it needs the human to do wait in one place across sessions, instead of in a chat the owner would have to open. Channels gave the fleet a unit: a pod of threads working on one piece of work, across projects and machines (a channel is a way of thinking about coordination, not a wall: threads still talk across channels and machines).

**What the owner can do after this unit.** Open one view, Fleet View, and:

1. See the fleet by channel: each channel's threads with their state, what each is in charge of and doing, and the machines the channel runs on. In the owner's example, MAWS's pod is master-landing-architect, question-sheet-design, event-manager, ux-wave, channel-dev and extension-app-system-design; manim-master's is oc-orchestrator, pedagogist, visuals, animationalizers and visual-expression-engineering.
2. Give the fleet what it waits for, in three inboxes kept apart: the **messages** threads sent the owner, the **questions** on their sheets, and the **tasks** on the Task Board, each filterable by channel and by thread.
3. Manage the fleet by hand: make a channel, find a session and add it, drop a thread from a channel, retire one.

The same view is in the MAWS app, where it replaces the Overview, and at a hosted web address that serves every machine's sessions; a phone layout of the web view comes later.

**What it must not be.** Not the Overview with another grouping: the owner expects it to be "something fundamentally different from Overview". Not a monitor of the agents' talk among themselves (no channel pulse). Not a usage or quota meter (the gateway has that). Not a place to babysit a session: anything that needs a conversation goes to the foreground.

## Progress

- [x] (2026-11-27) The owner set the direction: one fleet control view joining channels and threads, the question sheet and the Task Board, "what 'group view' that was deferred on ux-wave, but sophisticated through concrete parts".
- [x] (2026-11-28) The owner's rulings R1 to R12 (below), over four rounds.
- [x] (2026-11-28) Two throwaway HTML prototypes, built independently on MAWS's tokens: the first by a sol worker with two layouts to compare (a channel rail with four full-width spaces; a pod column beside the three inboxes), the second by an Opus worker that had not seen the first (a board of channels beside a desk of the three inboxes, under one scope bar). The owner's verdict on both: "both seems a bit off". Both were discarded; what was off is not yet known (Open question 1).
- [x] (2026-11-28) This document: the discussion, grounded against the code and the sibling specs as they stand.
- [ ] A design round on the look and the layout (Open question 1), then the remaining open questions.
- [ ] The owner's approval of the design; the parent-level acceptance finalized; the cut into children (doperpowers:decomposing), with the in-flight siblings' children reconciled (Relation to other units).

## Terms

- **Thread**: a session sminos knows, whether its human opened it or sminos spawned it (a seat). It is a member while it runs and while it is stopped, and leaves when it ends (retired, or stopped for three days). sminos's channels spec, D1.
- **Channel**: a named set of threads from any projects and machines, with its own log, an optional lead, and a pool (`sminos channel create|add|remove|show|env|lead`). A thread may be in several channels.
- **Environment**: in this document, a machine a channel runs on, which is what `sminos channel show` calls its pool: the machines its members run on, any added by hand (`sminos channel env add|remove`), and for each devcloud host the thread that owns it, its age and its cost so far.
- **Fleet mode / foreground mode**: the two modes of the MAWS window under R4. Fleet mode is Fleet View on the whole window; foreground mode is today's chat with its sidebar and side column.
- **The project channel**: MAWS's existing tab of one project's log (`src/renderer/src/channel/`, P5 O8). It is not a sminos channel; the two words collide and the cut has to name them apart.
- **Fleet Web**: the hosted web view of R10, a new web app.

## What the owner ruled

Quoted where the owner's words are the ruling, with spelling normalized; the owner's hosted domain is kept out of this repository.

- **R1 (2026-11-27). The unit and its three needs.** See status by channel ("the unit of which agents coordinate"), manage the question sheets and the Task Board "so that I can provide agents with actions or inputs that I need to provide", and "additionally manage all working agents in effective way", what to add on top being left to the design.
- **R2 (2026-11-28). A message inbox.** "Messages that each session (threads) send to me can also work in asynchronous way … we can make message inbox for human that can be per-channel, per-thread inbox."
- **R3 (2026-11-28). Not now: a channel pulse, a quota view.** "I don't think channel pulse is needed right now." "Quota/account pressure doesn't need to be taken into account; its observable plan already exists in gateway."
- **R4 (2026-11-28). Fleet View replaces the Overview, and owns the window.** "Retiring Overview and making it into Fleet View is sound." Agreed: Fleet View takes the whole window and shares only the top tab strip with the foreground, so there are not two sidebars side by side.
- **R5 (2026-11-28). Questions and tasks stay apart; three inboxes.** "I want to separate Task and Questions — Tasks are often bigger, Questions often expects me to answer promptly."
- **R6 (2026-11-28). Membership by hand.** "What allows me to manually modify threads within channels, so that I can add, drop, retire sessions from given channels manually, session picker and session searcher."
- **R7 (2026-11-28). Channels are the team unit; U13's groups are dropped.** "U13 was very temporary idea, now that channel is much more concrete channel is right model."
- **R8 (2026-11-28). Environments.** Active devcloud VMs are shown as "environments" tied to a channel, the way the channel already knows which computers its threads can be spawned on; and a machine may be pinned to a channel by hand.
- **R9 (2026-11-28). Messages.** The foreground stays out of the unread inbox (a message that arrives while its session is the focused foreground tab counts as read). Messages are grouped per thread, and a reply wakes the thread: "queue reply to the session through sminos".
- **R10 (2026-11-28). A hosted web address, not local pages.** "Instead we should use hosted URL so that questions and tasks across machines can be managed centrally on web", a new web view rather than desk-web, which is frozen ("we basically have to remake web view"). A phone layout of it is wanted and "not highest priority".
- **R11 (2026-11-28). Live interrupts get a strip of their own.** "Live interrupts strip makes sense. I'm expecting that Claude Code engine has their own surface for this."
- **R12 (2026-11-28). One shared UI package in MAWS, not urgent.** "I don't need them immediately. Build them as one shared UI package in MAWS."

## What exists

Read on doperpowers `origin/main` at `10def2e7c` (sminos 1.66.2) and MAWS's `origin/master`, 2026-11-28.

**In sminos, most of the data and every membership act are already there:**

- *A channel and its members.* `sminos channel show <channel> [--json]` gives its members, each in its own project; its requests of the last seven days and what became of each; and its pool (the environments of R8), with devcloud hosts' owners, ages and costs. `sminos list` shows the caller's project and each channel it is in, stopped members included; an ended thread is not in a roster (channels spec D3, "Roster").
- *Pinning a machine is built.* `sminos channel env add|remove <channel> <machine>` adds an org machine to a channel's pool by hand. R8's pinning is a surface over it, not new data.
- *What a thread is doing.* Every thread carries an in-charge line and a three-line summary (`doing:`, `made:`, `next:`), refreshed at each derivation and compaction; `sminos who @<thread>` prints them, and `sminos find "<question>"` names the live or stopped sessions best placed to answer a question in plain words, from one call to a small model.
- *Membership acts.* `channel add` (a thread of another machine once its daemon reads the request), `channel remove` ("nothing is retired"), `retire <member> [--purge]` (ends a seat or a session its human opened; refused for a session that owns a devcloud host that still exists), `remove` (retire with purge).
- *What sminos refuses that a surface would meet.* The lead is "the owner's, at a terminal, confirmed there" by a typed yes, and refused where there is no terminal (channels spec D3, "The lead", binding). An ended thread that its human opened cannot be removed from a channel ("no seat or member matching"; `docs/doperpowers/TECH-DEBT.md`, "sminos channels").
- *What threads sent their human.* sminos records every message sent through a message tool (`mcp__to-human__message`, MAWS's `mcp__maws__message`) as a `message` event to the host in the thread's project log (`MESSAGE_TOOLS` and the records beside it in `sminos/skills/sminos/scripts/sminos.py`); `sminos chat [<project>] --host` lists them. There is no record of what the owner has read.
- *A message wakes a stopped thread.* A message addressed to a stopped session of either kind starts it again in the background under the same id and pushes the message, with a line saying it was woken and that its human is not watching; a session its machine does not wake (its directory gone, a protected folder, a mode that asks for approval, a capped or failed wake, and the other cases `sminos --help` lists) holds the message until a process of it runs, and the sender is told why.
- *Questions and tasks.* `sminos sheet show|answer|dismiss|retract|put` and `sminos task list|show|done|decline|comment` are the command-line surfaces; each machine holds its own sessions' sheets and its own board.

**In MAWS:**

- *The Overview* (`src/renderer/src/overview/`) groups session cards as Needs you, then one group per project, then one per machine (`overviewGroups` in `derive.ts`); the question sheet's components mount a session's sheet in its waiting cards (question sheet §8.1).
- *The project channel tab* (`src/renderer/src/channel/`) already draws one project's log: people's words, the agents' says folded into exchanges, and every machine's to-human entries (P5 O8 M7b, `ToHumanEntry.tsx`), with a composer for the owner's words. It is the nearest thing to a message inbox today, by project rather than by thread or channel.
- *The question sheet's components* are built once in MAWS's renderer (`src/renderer/src/sheet/`, `src/shared/sheet/`) and imported by the local page and by desk-web, which is the pattern R12 asks for.
- *The tab strip* is one strip across projects and machines (U13a, landed). Its rule 3: only a tab holds a session open, so opening a channel's twenty threads as tabs would hold twenty sessions open.
- *desk-web* (`apps/desk-web/`) is served by desk-hub's Worker behind an access gate. Only its cards, push and service worker are maintained; its grid, project, session and depth views, its org and key dialogs and its DX6 client are frozen (`apps/desk-web/CLAUDE.md`).
- *The remote layer's trust model* (MAWS `docs/doperpowers/specs/2026-10-26-remote-layer-design.md`, §5.10, as C6 restates it): a page whose code the hub serves is not trusted by a machine's endpoint; it holds a passkey, proves presence with a gesture per act, and reaches each machine over a sealed channel under the narrowest device class (the phone's `web-cards`). The MAWS app is a native device with a wider class.

**In the sibling units, as of 2026-11-28 (they moved during this discussion):**

- *Question sheet C6* (the phone and other machines) was cut into four children and approved by the owner on 2026-11-28; C6.1 (the endpoint carries the sheet: `sheet.view`, `sheet.lookup`, `sheet.body`, `sheet.put`, `sheet.list` and a `sheet` feed) is dispatched. C6.3 puts the sheet on desk-web's maintained cards; C6.4 registers a remote surface whose address is the phone web app's origin.
- *Task Board B2* (the local page) is dispatched, its first landing under way; *B3* (the MAWS app's board) has its execution document and waits on B2; *B4* (the phone and other machines) is not cut.
- *U13's groups* (MAWS ticket 596) wait for a design round that R7 replaces.

## Design, as discussed

Each section says what was ruled and what is proposed. Nothing here is binding until the owner approves the design; at the cut, what the joint view settled is graded binding and the rest advisory.

### D1. Two modes, one strip

The window has two modes (R4). **Fleet mode** is Fleet View on the whole window: no project sidebar beside it. **Foreground mode** is today's chat, sidebar and side column. Both share the top tab strip: a Fleet button at its start, then the one to three sessions the owner holds in the foreground. Choosing a session's tab goes to the foreground; "Open in foreground" on a thread, a message, a question or a task opens its session's tab there; closing a tab returns the session to the fleet, where it keeps running. *Why:* the foreground is where judgment happens and the fleet is where the owner serves sessions that need little; one strip keeps the handoff to one click without two navigations on screen. *Rejected:* Fleet View inside the main area beside the sidebar (two sidebars, and Fleet View is a different activity, not a page of the foreground).

### D2. The channel is the unit

Fleet View groups the fleet by sminos channel (R7). U13's session groups are not built: a group was "a named set of sessions that you open as tabs", kept on one Mac or in a new store, and a channel already crosses projects and machines, syncs through the hub, survives a stop and a resume, and carries a roster, a lead, a log and a pool. A thread in no channel is listed under **Unchanneled**, by project, so a quick foreground session never needs a channel. A thread in several channels is shown in each. The channels the owner sees are those `sminos list --org` and `channel show` read on the machine that serves the view (Fleet Web's source is open: Open question 3).

*Proposed, not ruled:* "Open a channel as tabs", the one part of U13's groups that is not a channel's (U13's rule 3 is its cost: every tab holds its session open, so it would open only the threads the owner chooses, or those working or waiting).

### D3. A channel: its threads and its environments

A channel shows its threads, live and stopped, each with its state, its alias, the lead's mark where there is one, its machine, its in-charge line and, on demand, its `doing / made / next` summary; and the counts of what it has in each inbox, which lead to that inbox filtered to it. An ended thread is not shown, as it is not in a roster.

A channel shows its environments (R8): the machines its threads run on, the devcloud hosts in its pool with their owner thread, age and cost, and machines pinned by hand, which stay listed with no thread on them. Pinning and unpinning are `sminos channel env add|remove`. *Proposed:* spawning a thread into the channel from an environment, where sminos can open one there (`sminos spawn --channel <channel> --on <vm>` takes a devcloud VM, adopted machines included); it was in both prototypes and was not discussed with the owner.

*Proposed, not ruled* (from the first round; the owner ruled out the pulse and the quota view, and said nothing of these): a thread's latest message headline on its row, a ⚠ Critical report marked there, and marks for a thread that is stuck (a long turn with no progress, a failed turn, stopped near the three-day end). Open question 6.

### D4. Managing a channel by hand

Make a channel; add a thread; drop a thread from a channel; retire a thread (R6). Adding goes through a **session picker and searcher** over every session the org's machines know, live and stopped: a plain-words search (`sminos find`) that says why each session fits, beside a list that filters by state, project, machine and channel (`sminos list --org`), each row with its summary and the channels it is already in. Every act is the sminos command of the same name, run on a machine that may run it, and the surface says what sminos answered: a request that waits for another machine's daemon is shown pending, as `channel show` shows it.

What sminos refuses, the surface refuses with sminos's reason: retiring a thread that owns a devcloud host, dropping an ended thread its human opened. The lead is set only at a terminal under the channels spec's binding rule; a surface offers it only if that rule changes, which is the owner's call (Open question 5).

### D5. Three inboxes, kept apart

The three hold different kinds of thing and are answered at different paces (R5), so each has its own place, its own count, and the same channel and thread filters.

- **Messages** (R2, R9): what threads sent the owner through a message tool, one conversation per thread, newest thread first, with an unread state per thread. A channel's messages are those of its current members. A message that arrives while its session is the focused foreground tab is read as it arrives, so the foreground never fills the inbox. The owner replies in place: the reply is a sminos message from the owner to the thread, so sminos's own rule wakes a stopped thread, or holds the message and says why, and the inbox shows which happened. *New:* the record of what the owner has read, one cursor per thread, the same on every surface (Open question 2).
- **Questions**: the question sheets of every session, grouped by session, drawn with the sheet's own components and its own rules (one Send per sheet, a rewritten question's draft kept, nothing blocking). Across machines it uses C6's carrier.
- **Tasks**: the Task Board, blocking first, then needed by due date, then optional, with each task's asker as its return address; done, declined and comments are the Task Board's acts. Across machines it needs B4's carrier, which is not cut.

*Rejected:* one inbox ordering all three by urgency (it was proposed in the first round): a question wants an answer in a minute and a task can take a day, and interleaving them makes the owner switch between the two kinds of attention item by item.

### D6. Live interrupts

A session stalled on the engine's live prompt (a tool's permission, the engine's built-in question, a plan to approve) is not async work, so it is not in any inbox: a slim strip across the top of Fleet View shows each such prompt with its session and lets the owner answer it or open the session in the foreground (R11). *Reading of R11's second sentence, to confirm:* the strip adds no new kind of request; it draws the prompts the engine already raises (MAWS's request cards for a session MAWS runs, the prompts `sminos watch` and `sminos decide` reach for a terminal session), and where the engine's own surface answers a prompt, the strip follows it.

### D7. One package, two hosts, the phone later

The view is one UI package in MAWS (R12), built the way the question sheet's components are: in MAWS's renderer, imported by every host, with a transport the host provides. The **MAWS app** mounts it as fleet mode and retires the Overview; whatever the Overview showed that the owner relies on (Needs you, the waiting cards) has its place in the inboxes and the strip. **Fleet Web** (R10) is a new web app at a hosted address under the owner's domain (kept in deployment configuration, never in this repository) that mounts the same package for every machine's sessions; it is not desk-web, whose views are frozen. A **phone** layout of Fleet Web comes after, at low priority. Neither host is needed soon (R12).

Fleet Web reaches machines through the remote layer, whose page code the endpoints do not trust (What exists). What Fleet Web may do there (read, reply, answer, act on a task, change a channel, retire) and under what gesture is the unit's security question, settled at its cut and reviewed at the high rung (Open question 3).

### D8. Left out

The agents' talk among themselves (R3); usage and quota (R3); the look of either prototype (discarded); an archive of answered questions or done tasks beyond what their own units keep.

## Open questions

Each with the recommendation as it stands; the owner's answer settles it.

1. **The look and the layout.** Both prototypes were "a bit off" and the owner did not say what. *Next:* ask what was off in each (the density, the split, the channel as a card or as a rail, the inboxes' shape), then draw frames against the answer, the way the question sheet's look was settled, before any building document.
2. **Where the owner's read state lives.** One cursor per thread, written when the owner reads, read by the MAWS app and Fleet Web alike. No store carries one person's interface state between machines today (U13 noted the same). *Options:* an event of the owner's in the thread's project log, which every machine already follows; or a small record on the hub. *Lean:* the hub, since read state is the owner's view and not the fleet's record, and a log event per read multiplies the logs' traffic.
3. **What Fleet Web may do, and from which source.** Which acts a hub-served page may make on a machine, under which device class and gesture, and whether it reads channels and messages through each machine's endpoint or from the logs the hub already relays. *Lean:* reads from what the hub relays where it already holds it; every act through the owning machine's endpoint under a class wider than the phone's and narrower than the app's, settled at the cut with a high-rung review.
4. **Does Fleet Web host a foreground chat?** R9's auto-read rule needs a foreground. *Lean:* no; Fleet Web serves the async mode, and "Open in foreground" there says where the session can be opened.
5. **The lead from a surface.** It is the owner's act at a terminal today, confirmed by a typed yes, by a binding rule. *Lean:* keep it at the terminal until Fleet View is built; a surface's confirmation can be designed then if the owner wants it.
6. **What a thread's row shows beyond its state** (D3's proposals). *Lean:* its latest message headline and a ⚠ Critical mark, which come from data that exists; stuck marks after the look round, since each needs a definition.
7. **The in-flight siblings.** Task Board B2 (a local page) and question sheet C6.3 (the sheet on desk-web's cards) and C6.4 (a remote registration whose address is the phone web app's origin) build what R10 would later replace. *Lean:* let them land as approved: they are what works until Fleet Web exists, the owner's rule for the question sheet is that nothing in use stops working at any step, and C6.1's carrier and the components are what Fleet View reuses. The cut of this unit then names which of their screens Fleet Web retires and where C6.4's address moves.

## Draft parent-level acceptance

Finalized at approval; each line observable.

1. With threads of two projects on two machines in one channel, one thread in a second channel too, and one thread in no channel, Fleet View shows both channels with their threads (stopped ones included), their states, in-charge lines and summaries, and Unchanneled with the third; the thread in two channels shows in both; an ended thread shows nowhere.
2. A channel's environments list the machines its threads run on, its devcloud hosts with owner, age and cost, and a machine pinned with no thread on it; unpinning it removes it, and `sminos channel show` agrees.
3. From the picker, a stopped session in another project found by a plain-words search is added to a channel, and shows there (pending until its machine states it); dropping it removes it from the channel without ending it; retiring a thread ends it; a refused act shows sminos's reason.
4. A message a background thread sends the owner shows unread under that thread and its channel; one sent while its session is the focused foreground tab does not; reading it in the MAWS app shows it read on Fleet Web.
5. A reply from Messages to a stopped thread wakes it and the thread answers; a reply to a thread its machine does not wake says it is held and why.
6. Questions shows every open sheet question of the channel, grouped by session, and an answer sent there reaches its session on another machine; Tasks shows the channel's open tasks blocking first, and marking one done tells its asker.
7. A permission prompt raised by a session shows in the strip and in no inbox, and answering it there unblocks the session.
8. The MAWS app has no Overview; everything it showed that the owner relies on is reachable in Fleet View.

## Relation to other units

Nothing in another unit's document is changed by this one. What would change, for each unit's writer to judge at this unit's cut:

- **Question sheet (MAWS):** Fleet View's Questions inbox mounts the sheet's components (§8) and uses C6's carrier; Fleet Web would later take the role C6.3 gives desk-web's cards and C6.4's remote address.
- **Task Board (this repository):** Fleet View's Tasks inbox is the board B3 builds for the MAWS app, drawn in fleet mode; Fleet Web would take B4's role, and the local page B2 builds would stay as the single-machine surface or be retired by Fleet Web.
- **UX wave U13 (MAWS):** the groups half (ticket 596, O-31's second half, O-42, O-24) is replaced by channels under R7; the design round it waits for does not run.
- **sminos channels (closed):** read as it stands. A read-state record (Open question 2) and a lead from a surface (Open question 5) would be sminos work at this unit's cut.

## Decision Log

- **2026-11-28. This document records a discussion; it is not an approved spec.** The owner asked to "write this discussion into spec" after discarding both prototypes. The cut and the execution section wait for the look and the open questions. *Rejected:* cutting now; the look is unsettled, two siblings' children moved during the discussion, and a distant cut goes stale.
- **2026-11-28. Its home is this repository.** The unit spans sminos (read state, possibly the lead) and MAWS (the package, both hosts), and the Task Board composite, which has the same shape, lives here. *Rejected:* MAWS, where most of the code will be; MAWS-side children write their own documents there.
- **2026-11-28. Both prototypes were discarded** on the owner's word ("both seems a bit off"). Neither layout is carried forward as a default; Open question 1 starts from what the owner says was off.
- **2026-11-28. Three inboxes, not one** (R5); one ordered inbox was the alternative and lost (D5).
- **2026-11-28. Channels replace U13's groups** (R7); keeping groups beside channels lost to having two grouping ideas that drift apart.
- **2026-11-28. Environments are derived and pinnable** (R8); derived only lost to keeping a machine visible as a place to spawn when nothing runs on it. The pinning exists in sminos already (`channel env`).
- **2026-11-28. Fleet mode owns the window** (R4, D1); Fleet View beside the sidebar lost.
- **2026-11-28. A hosted web view, not local pages and not desk-web** (R10); local pages lost to managing every machine's questions and tasks in one place, desk-web to being frozen.
- **2026-11-28. One shared UI package in MAWS** (R12); a separate web codebase lost to drawing the same views twice.

## Outcomes & Retrospective

Not yet: the unit has not started.
