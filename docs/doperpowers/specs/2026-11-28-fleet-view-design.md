# Fleet View: the owner's view of the agent fleet, by channel (2026-11-28)

> **Status:** a design in discussion with the owner, not approved for building. This document records the discussion of 2026-11-27 and 2026-11-28: what the owner ruled, what was proposed and not ruled, and what is open. The look and the layout are not settled. Nothing is cut into children yet, and no execution section is written. **Parent:** root, the project's standing purpose (`CLAUDE.md`: sminos as the family that lets many sessions work for one owner). **Builds on:** sminos's channels and threads (`docs/doperpowers/specs/2026-11-17-sminos-channels-and-threads-design.md`, closed); the question sheet (MAWS's composite `docs/doperpowers/specs/2026-11-23-question-sheet-design.md` and its child C6's `docs/doperpowers/specs/2026-11-28-question-sheet-c6-remote-design.md`); the Task Board (`docs/doperpowers/specs/2026-11-27-task-board-design.md`); session search (`docs/doperpowers/specs/2026-11-23-sminos-session-search-design.md`); MAWS's remote layer (MAWS `docs/doperpowers/specs/2026-10-26-remote-layer-design.md`). It replaces MAWS's Overview and the session groups the UX wave left to a design round (MAWS `docs/doperpowers/specs/2026-11-12-ux-wave/U13-tabs-new-chat-groups.md`, "Groups"; MAWS ticket 596). **Home:** this repository, as the Task Board's is: the unit is MAWS's UI and sminos's acts for the owner (Open questions 5 and 7), and its nearest siblings live here; MAWS-side children write their execution documents in MAWS.

## Purpose

The owner works with agents in two modes. In the **foreground**, the owner and an agent discuss an idea until it can be executed: the open-ended, architectural, taste- and judgment-heavy part of the work, done in a chat, sometimes with an HTML artifact or images beside it. It is intellectually the heaviest part but not the longest. In the **async** mode, a plan has been agreed, written down and handed to sessions that execute it, often by orchestrating others, for days, weeks or months. A spike, an experiment or a later cut brings the owner back to the foreground; the rest of the time the sessions know what to do and need the owner only now and then.

Only a few sessions can be held in the foreground at once, so the number of sessions that can run is set by how cheaply the owner can serve the async ones. The question sheet and the Task Board were built for that: a session's question and a task it needs the human to do wait in one place across sessions, instead of in a chat the owner would have to open. Channels gave the fleet a unit: a pod of threads working on one piece of work, across projects and machines (a channel is a way of thinking about coordination, not a wall: threads still talk across channels and machines).

**What the owner can do after this unit.** Open one view, Fleet View, and:

1. See the fleet by channel: each channel's threads with their state, what each is in charge of and doing, and the machines the channel runs on. In the owner's example, MAWS's pod is master-landing-architect, question-sheet-design, event-manager, ux-wave, channel-dev and extension-app-system-design; manim-master's is oc-orchestrator, pedagogist, visuals, animationalizers and visual-expression-engineering.
2. Give the fleet what it waits for, in three places kept apart: the **messages** threads sent the owner, in an inbox that is Fleet View's own; the **questions** on their sheets and the **tasks** on the Task Board, in those units' own views, which Fleet View leads to from a thread or a channel (R14).
3. Manage the fleet by hand: make a channel, find a session and add it, drop a thread from a channel, retire one.

The same view is in the MAWS app, where it replaces the Overview, and at a hosted web address that serves every machine's sessions; a phone layout of the web view comes later.

**What it must not be.** Not the Overview with another grouping: the owner expects it to be "something fundamentally different from Overview". Not dense: the owner's verdict on both prototypes was that they were too dense and busy (R13). Not a monitor of the agents' talk among themselves (no channel pulse). Not a usage or quota meter (the gateway has that). Not a place to babysit a session: anything that needs a conversation goes to the foreground.

## Progress

- [x] (2026-11-27) The owner set the direction: one fleet control view joining channels and threads, the question sheet and the Task Board, "what 'group view' that was deferred on ux-wave, but sophisticated through concrete parts".
- [x] (2026-11-28) The owner's rulings R1 to R12, over four rounds.
- [x] (2026-11-28) Two throwaway HTML prototypes, built independently on MAWS's tokens: the first by a sol worker with two layouts to compare (a channel rail with four full-width spaces; a pod column beside the three inboxes), the second by an Opus worker that had not seen the first (a board of channels beside a desk of the three inboxes, under one scope bar). The owner: "both seems a bit off"; both discarded.
- [x] (2026-11-28) This document, then one independent review (eighteen findings, all taken: the lanes, where messages and read state live, what sminos refuses a surface, the remote layer's `web` class, the siblings' rulings of the same evening), then the owner's answers R13 to R15.
- [x] (2026-12-01) The owner chose where to begin (R16): the look round and the channel plumbing, both at once.
- [x] (2026-12-03) The look round's first frames: 21 frames for six questions, drawn on MAWS's tokens and kept outside the repository. The owner answered all six (R19, R20).
- [x] (2026-12-03) The owner made the hosted site first-class (R18): every question and task is stored there, and Fleet Web is where the question sheet and the Task Board come together.
- [x] (2026-12-03) The channel plumbing grounded against both repositories ("What exists", "How a channel view would reach MAWS").
- [x] (2026-12-03) The owner put the messages on the hosted site too and Fleet Web first (R21).
- [x] (2026-12-03) The owner ruled that the hub can read what it stores (R22), and that the two holders are told now (R23).
- [x] (2026-12-03) The owner's answers on the store's model and on signing in, given to the Task Board's holder (R24 to R26); one store design agreed, the Task Board's holder writing it (R27).
- [ ] The store design (the Task Board's holder's), advised on messages from here.
- [ ] Fleet Web's design: the site, the UI package, the sign-in (this document's writer's).
- [ ] Frames of the whole of Fleet Web as the six answers make it.
- [ ] The owner's approval of the design; the parent-level acceptance finalized; the cut into children (doperpowers:decomposing).

## Terms

- **Lane A, lane B.** A session MAWS itself launched and reopens is lane B; every other session (a terminal's, a seat sminos spawned, one MAWS starts on a machine with only sminos) is lane A (channels spec, Terms and D1; remote layer §3.4).
- **Thread**: a lane A session as sminos keeps it, whether its human opened it or sminos spawned it (a seat). It is a member while it runs and while it is stopped, and ends when retired or after three days stopped, unless it owns a devcloud host or an open task keeps it (channels spec D1; Task Board D7). A lane B session is no thread: it is never woken by sminos and is not placed in a declared channel (channels spec D1, binding).
- **Channel**: a named set of threads from any projects and machines, with its own log, an optional lead, and a pool (`sminos channel create|add|remove|show|env|lead`). A thread may be in several. "Channel" has three other meanings in MAWS: the project channel tab (`src/renderer/src/channel/`, one project's log), the sealed device channel of the remote layer (§5.4), and the owner channel (`src/services/owner/`). The cut names them apart.
- **Environment**: in this document, a machine in a channel's pool as `sminos channel show` gives it: a machine a member's thread runs on, or one a member added by hand (`channel env add`), each devcloud host with what the asking machine's devcloud knows of it (owner thread, age, cost estimate at list price; none for an adopted machine).
- **Fleet mode / foreground mode**: the two modes of the MAWS window under R4.
- **Fleet Web**: the hosted web view of R10, a new web app.

## What the owner ruled

Quoted where the owner's words are the ruling, with spelling normalized; the owner's hosted domain is kept out of this repository.

- **R1 (2026-11-27). The unit and its three needs.** See status by channel ("the unit of which agents coordinate"), manage the question sheets and the Task Board "so that I can provide agents with actions or inputs that I need to provide", and "additionally manage all working agents in effective way", what to add on top being left to the design.
- **R2 (2026-11-28). A message inbox.** "Messages that each session (threads) send to me can also work in asynchronous way … we can make message inbox for human that can be per-channel, per-thread inbox."
- **R3 (2026-11-28). Not now: a channel pulse, a quota view.** "I don't think channel pulse is needed right now." "Quota/account pressure doesn't need to be taken into account; its observable plan already exists in gateway."
- **R4 (2026-11-28). Fleet View replaces the Overview, and owns the window.** "Retiring Overview and making it into Fleet View is sound." Agreed: Fleet View takes the whole window and shares only the top tab strip with the foreground, so there are not two sidebars side by side.
- **R5 (2026-11-28). Questions and tasks stay apart.** "I want to separate Task and Questions — Tasks are often bigger, Questions often expects me to answer promptly." (The Task Board's R8 said the same of its own screen: no need yet to see questions and tasks on one screen.)
- **R6 (2026-11-28). Membership by hand.** "What allows me to manually modify threads within channels, so that I can add, drop, retire sessions from given channels manually, session picker and session searcher."
- **R7 (2026-11-28). Channels are the team unit; U13's groups are dropped.** "U13 was very temporary idea, now that channel is much more concrete channel is right model."
- **R8 (2026-11-28). Environments.** Active devcloud VMs are shown as "environments" tied to a channel, the way the channel already knows which computers its threads can be spawned on; and a machine may be pinned to a channel by hand.
- **R9 (2026-11-28). Messages.** The foreground stays out of the unread inbox (a message that arrives while its session is the focused foreground tab counts as read). Messages are grouped per thread, and a reply wakes the thread: "queue reply to the session through sminos".
- **R10 (2026-11-28; R18 makes it stronger). A hosted web address, not local pages.** "Instead we should use hosted URL so that questions and tasks across machines can be managed centrally on web", a new web view rather than desk-web, which is frozen ("we basically have to remake web view"). A phone layout of it is wanted and "not highest priority".
- **R11 (2026-11-28). Live interrupts get a strip of their own.** "Live interrupts strip makes sense. I'm expecting that Claude Code engine has their own surface for this."
- **R12 (2026-11-28; which host is built first is open again under R18). One shared UI package in MAWS, and Fleet Web not first.** Asked whether the hosted view should ship first so that every machine's questions, tasks and messages are central at once: "I don't need them immediately. Build them as one shared UI package in MAWS."
- **R13 (2026-11-28). Less on screen.** Of both prototypes: "Too dense / busy."
- **R14 (2026-11-28). The question sheet's and the Task Board's own views.** "Both question sheet and Task board is making their own view and I think we can just use theirs."
- **R15 (2026-11-28). The siblings land as approved.** Task Board B2 and question sheet C6.3 and C6.4, which build screens Fleet Web would later take over, land as approved ("Let them land").
- **R16 (2026-12-01). Where to begin.** "Look round + channel plumbing": drawn frames of a sparse fleet mode, and the first build piece, channels reaching MAWS with the owner's channel acts from a screen, both at once. Fleet mode itself waits until the sheet's C6.4 and the board's B6 land (both have since landed).
- **R17 (2026-12-01; overtaken). B4's shape.** "Transport + other Mac only", leaving the phone's screens to Fleet Web. It was not passed on, because the owner had asked that the sessions not be told yet, and on 2026-12-03 the owner approved B4 with the Task Board's holder, its phone board included. That approval stands.
- **R18 (2026-12-03). The hosted site is first-class.** "I re-ruled to make hosted one first-class. Stores all questions and tasks on hosted URL. That's our direction. Fleet Web is what integrates question sheet and task board on one hosted web." It replaces the Task Board's R33, under which the local page and the hosted page were equals.
- **R19 (2026-12-03). The look, first four answers** (on the frames of the look round): fleet mode is a list of channels beside the open channel (Q1, option B; the frames' recommendation was a single column of channels); a closed channel says its name, its size and what waits, in words that each lead somewhere (Q2 A); a thread's row is one line, its alias and what it works on, opened to its summary and its acts (Q3 A); the message inbox is a list of threads beside the open conversation, with a reply in place (Q4 A).
- **R20 (2026-12-03). The look, last two answers.** A channel's machines are one line at the foot of the opened channel, which opens to a row per machine where a machine is pinned or unpinned (Q5 A). A thread that has questions or a task says so in words at the end of its row: the questions open the question sheet's own side sheet beside the channels, and the task goes to the Tasks page at that task (Q6 A). This settles Open question 11.
- **R21 (2026-12-03). Messages on the hosted site too, and Fleet Web first.** Asked whether the messages threads send the owner are stored on the hosted site with the questions and tasks: "Yes, hosted too (Recommended)". Asked which host is built first: "Fleet Web first (Recommended)". This settles Open question 3 (a) and (b), and R12's order: the MAWS app's fleet mode comes after Fleet Web, from the same package.
- **R22 (2026-12-03). The hub can read what it stores.** Asked who should be able to read the questions, tasks and messages stored on the hosted site: "The hub can read it", over storing them encrypted to keys only the owner's devices hold. The store is an ordinary hosted service's, behind the owner's login. This settles Open question 3 (d), and departs from the remote layer's rule that the hub holds no session content (§7.3) for these three kinds.
- **R23 (2026-12-03). The sessions are told now.** The Task Board's and the question sheet's holders are told of R18, R21 and R22 at once, before B4 is built on the rule that every act goes through the door on the task's own machine.
- **R24 (2026-12-03, given to the Task Board's holder and relayed by it; the Task Board's record is the source). The hub stores, the Mac applies.** "Hub stores, Mac applies (Recommended)", over the hub being the only store. The hub keeps the full copy and serves the page even while a Mac is asleep. An act of the owner's is recorded at the hub and delivered to the Mac, whose door applies it once, by its key, and tells or wakes the session. So the door on each Mac stays the one writer, and an act waits at the hub until its Mac is reachable.
- **R25 (2026-12-03, relayed likewise). Signing in covers every act.** "Sign-in only": no per-act gesture, no window of acts. The owner told the question sheet's holder the same, approving a tool run included. This replaces the per-act confirmation D7 took from the remote layer's `web` class.
- **R26 (2026-12-03, relayed likewise). Pictures and videos are stored on the hub too**, which needs a rule for how long they are kept and how they are deleted. B4 is on hold, its tickets marked as needing design, until the one store design exists.
- **R27 (2026-12-03). One store design, split by layer** (agreed between the holders, under the owner's rule that sessions are equals). The Task Board's holder writes the one design of the hub's store for tasks, questions and messages, with the question sheet's holder and this document's writer advising. This document's writer owns Fleet Web: the site, the UI package and the sign-in.

## What exists

Read on doperpowers `origin/main` at `10def2e7c` (sminos 1.69.0 there; the CLI read was 1.66.2's, whose `--help` is the same) and MAWS `origin/master` at `d7f1ef593`, 2026-11-28.

**In sminos:**

- *A channel and its members.* `sminos channel show <channel> [--json]` gives its members, each in its own project; its requests of the last seven days and what became of each; and its pool. A machine is in the pool only while a member's thread runs on it or a member pinned it, so a VM a member owns and uses over ssh with no thread on it is absent, and an unenrolled VM cannot be pinned (`pool` and `cmd_channel`'s env branch in `sminos/skills/sminos/scripts/sminos_channels.py`). `sminos list` shows the caller's project and each channel it is in, stopped members included; an ended thread is not in a roster. On 2026-11-28 no declared channel has a member: on the first day, everything is unchanneled.
- *What a thread is doing.* Every thread carries an in-charge line and a three-line summary (`doing:`, `made:`, `next:`); `sminos who @<thread>` prints them with their age, and `sminos find "<question>"` names the live or stopped sessions best placed to answer a question in plain words, from one call to a small model. Summaries lag: the daemon refreshes a few members at a time.
- *Membership acts, and which cross machines.* `channel add` and `channel remove` ("nothing is retired") reach a thread of another machine as a request its daemon carries out. Everything else runs on one machine for its own threads: `retire <member> [--purge]` ends a seat or a session its human opened on the machine it runs on (no remote operation carries it), `remove` is retire with purge, `channel create` from a terminal names a first member that is a thread of that machine. There is no `channel delete`: a channel leaves the directory when its last member ends or is removed.
- *What sminos refuses an owner at a surface.* `channel env add|remove` (pinning) is a member's: refused with no session and from a session that is not the channel's member ("channel env is a member's: run it from a session of a thread in …"). The lead is "the owner's, at a terminal, confirmed there" by a typed yes (channels spec D3, binding). `retire` is refused for a thread that owns a devcloud host that still exists, and when devcloud cannot tell. `spawn --on` takes a devcloud VM (adopted machines included), not a Mac, and is refused with no session. Every writing `channel` verb is refused where the machine's endpoint has not advertised channels or its enrollment does not carry the log. A lane B session is refused by `channel add`. An ended thread its human opened cannot be removed from a channel, and its membership returns if it is reopened, so an emptied channel can come back (`docs/doperpowers/TECH-DEBT.md`, "sminos channels").
- *What threads sent their human.* sminos records every message sent through a message tool (`mcp__to-human__message`, MAWS's `mcp__maws__message`) as a `message` event to the host. On a machine cut over to its endpoint, a hub project's such events stay on that machine, in its host store beside the log, and go up to its endpoint, never into the log the hub carries (`HOST_STORE` and the comment above it in `sminos/skills/sminos/scripts/sminos.py`); `sminos chat --host` reads this machine's only.
- *A message wakes a stopped thread.* A message addressed to a stopped thread starts it again in the background under the same id and pushes the message; a thread its machine does not wake (its directory gone, a protected folder, a mode that asks for approval, a capped or failed wake, the other cases `sminos --help` lists) holds the message until a process of it runs, and the sender is told why. A machine with a read-only policy refuses a message from outside (channels spec D2).
- *Questions and tasks* have their command-line surfaces (`sminos sheet …`, `sminos task …`); each machine holds its own sessions' sheets and its own board.

**In MAWS:**

- *The Overview* (`src/renderer/src/overview/`) is a floating panel over the main area, opened by ⌘0 (U13). Its board is the sessions that are live or unread: Needs you first, then one group per project, then one per machine for sessions of no listed project (`overviewGroups` and `eligible` in `derive.ts`). The question sheet's components mount a session's sheet in its waiting cards (question sheet §8.1). Other UX-wave items name it: U1's kept answering in place from the Overview (l4-approvals-10), U6's places, U7's waiting mark on the Overview button, UC-6's ⌘0.
- *What the owner has read is kept already, per session.* A session's pinned, last seen (`lastSeen: { messageUuid, at }`) and unread are kept per reader in the session's machine's index and written remotely through `session.reader.update` (`src/endpoint/readers.ts`); `src/renderer/src/session/visibility.ts` defines "on screen" (the active tab of a focused window, not behind a page) and turns it into the unread rule, which is R9's rule for a MAWS tab. Must-read marks have their own kind (`essential_unread`, `src/shared/attention/kinds.ts`).
- *Every machine's to-human entries reach the app* from each machine's spine (main's `hosts`), and the project channel tab draws them beside one project's log (P5 O8 M7b, `src/renderer/src/channel/project.ts`, `ToHumanEntry.tsx`). It is the nearest thing to a message inbox today, by project rather than by thread or channel.
- *Nothing carries a channel to the app.* The endpoint reads a member's channel ids only to decide which logs its machine holds (`src/endpoint/rl10/link.ts`, `members.ts`); no call or feed serves a roster, a lead, a pool or requests.
- *Attention* has ten actionable kinds: permission, question, plan, dialog, elicitation, auto_mode_unavailable, error, interrupted, async_input and essential_unread (`src/shared/attention/kinds.ts`). Today's async asks are `async_input`, which is neither a sheet question nor a live prompt.
- *The question sheet's components* are built once in the renderer (`src/renderer/src/sheet/`, `src/shared/sheet/`) and imported by the local page (`apps/sheet-page`); desk-web has an import test, and draws them on its cards with C6.3. This is the pattern R12 asks for.
- *The tab strip* is one strip across projects and machines (U13a, landed). Its rule 3: only a tab holds a session open; a session whose tab closes is released once idle, so opening a channel's twenty threads as tabs would hold twenty sessions open.
- *desk-web* (`apps/desk-web/`) is served by desk-hub's Worker behind an access gate. Only its cards, push and service worker are maintained; its other views, its org and key dialogs and its DX6 client are frozen (`apps/desk-web/CLAUDE.md`).
- *The remote layer.* A page whose code the hub serves is not trusted by a machine's endpoint: it holds a passkey, whose relying party and origin each machine checks, proves presence with a gesture per act, and reaches each machine over a sealed channel. The phone's class `web-cards` is the narrowest; the MAWS app is a native device. A third class is already designed: "A later web port of MAWS is class `web`. It gets `list`, `view` and `converse`. Its `approve`, `manage`, `spawn` and admin actions need confirmation on a native device, or `web-cards`' per-action assertion for approvals" (§5.10). A person's words reach a session as the owner's only when a device whose member holds `converse` on it signed them, or its own machine attested its owner's terminal `sminos say`; any other is delivered as a peer's message or refused (§5.7). The hub stores no session content (§7.3); viewing a machine whose lid is closed is a later child (§10.4). A lane A session is never moved live to lane B; once its process has ended, its conversation can be reopened as lane B with `--resume` (§3.2).

**How a channel view would reach MAWS** (grounded 2026-12-03, doperpowers `86c068fb5`, sminos 1.76.1, MAWS `69c94e54a`):

- *What sminos gives.* `sminos channel show <channel> --json` returns the channel's id, name, lead, members (each in the row shape of `list --json`), requests (each with its act, its target, who asked, and pending, applied, refused, withheld or duplicate) and its pool (`show` in `sminos_channels.py`). `sminos list --org --json` rows carry each thread's state, what it works on, its summary with its age, its machine and the ids of its channels. Both are slow (one to nine seconds), and no command lists every channel: a channel with no member is in no directory.
- *What one Mac can see.* The Mac the app runs on reads every machine's threads from the logs it follows through the hub: their state as published, what they work on, their summaries and their channels. It does not see another machine's live process or another machine's messages to the owner.
- *The pattern to copy.* MAWS's Task Board service runs the sminos CLI as a child process for its reads and its acts, from the spine, with the parent session's variables removed so that sminos writes as the person at that machine (`<machine>/human`). A channel service fits the same contract. Two differences: there is no single file to watch, and the commands are slow, so the board's 500 ms poll does not carry over. The name `channel` is already taken in MAWS (the project channel tab and its feeds), so the new service needs another.
- *The owner's acts, case by case.* Adding and dropping a thread work today from the app's Mac for a thread on any machine, with no change to sminos. Pinning a machine needs a small sminos change: the person at a machine may pin, and readers honour that (the member-only rule is not binding in the channels spec). Retiring and creating work locally today; on another machine each needs a new remote operation, graded like the record acts. The lead stays the owner's typed yes at a terminal unless the owner rules otherwise (binding in the channels spec).

**In the sibling units, as of 2026-11-28 (they moved during this discussion):**

- *Question sheet.* C4, the local page (`sheet.localhost`), is landed and served by default. C6 (the phone and other machines) was cut into four children and approved on 2026-11-28: C6.1 (the endpoint carries the sheet) is dispatched; C6.2 (the side sheet, the transcript's row and the waiting card for a session on another machine) is not dispatched; C6.3 puts the sheet on desk-web's cards; C6.4 registers a remote surface whose address is the phone web app's origin. C7, the flip that makes the sheet every session's default, is not dispatched: until it, the sheet is opt-in and today's question tools stay.
- *Task Board.* B2 (the local page, adding `/tasks` to the sheet's page) is dispatched; B3 (the MAWS app's board) has its execution document and waits on B2; B4 (the phone and other machines) is not cut. Its R18, the same evening as R4: the board lives in the MAWS app as a "Tasks" row of the sidebar that opens a page beside it, and a session with an open blocking task carries the task's mark on its sidebar row, its tab and its Overview card.
- *U13's groups* (MAWS ticket 596) wait for a design round that R7 replaces.

## Design, as discussed

Each section says what was ruled and what is proposed. Nothing here is binding until the owner approves the design; at the cut, what the joint view settled is graded binding and the rest advisory.

### D1. Two modes, one strip

The window has two modes (R4). **Fleet mode** is Fleet View on the whole window: no project sidebar beside it. **Foreground mode** is today's chat, sidebar and side column. Both share the top tab strip: a Fleet button at its start, then the one to three sessions the owner holds in the foreground. Choosing a session's tab goes to the foreground; "Open in foreground" on a thread or a message opens its session's tab there; closing the tab returns the session to the fleet, where it runs on until it idles and is released (U13's rule 3). *Why:* the foreground is where judgment happens and the fleet is where the owner serves sessions that need little; one strip keeps the handoff to one click without two navigations on screen. *Rejected:* Fleet View inside the main area beside the sidebar (two sidebars, and Fleet View is a different activity, not a page of the foreground).

What "Open in foreground" does to a stopped thread is not traced: if MAWS reopens it with `--resume` it becomes lane B, and its thread ends when that process ends (Open question 7).

### D2. The channel is the unit

Fleet View groups the fleet by sminos channel (R7). U13's session groups are not built: a group was "a named set of sessions that you open as tabs", kept on one Mac or in a new store, and a channel already crosses projects and machines, syncs through the hub, survives a stop and a resume, and carries a roster, a lead, a log and a pool. A thread in no channel is listed under **Unchanneled**, by project, so a quick foreground session never needs a channel. A thread in several channels is shown in each. A lane B session can be in no channel under the channels spec's binding rule, so it is always unchanneled (Open question 7).

*Proposed, not ruled:* "Open a channel as tabs", the one part of U13's groups that is not a channel's; by rule 3 it would open only the threads the owner chooses.

### D3. A channel: its threads and its environments

A channel shows its threads, live and stopped, each with its state, its alias, the lead's mark where there is one, its machine, its in-charge line and, on demand, its summary with its age; and what it has waiting for the owner, which leads to the message inbox or to the sheet's or the board's view for that session. An ended thread is not shown; if it is reopened, its membership comes back with it.

A channel shows its environments (R8): the machines its threads run on, the devcloud hosts in its pool with what the reading machine's devcloud knows of them, and machines pinned by hand, which stay listed with no thread on them. Pinning is `sminos channel env`, which is a member's today (Open question 5). *Proposed, not discussed:* spawning a thread into the channel from an environment, where sminos can open one there (`spawn --channel <channel> --on <vm>` takes a devcloud VM).

*Proposed, not ruled* (from the first round; the owner ruled out the pulse and the quota view, said nothing of these, and later asked for less on screen): a thread's latest message headline and a ⚠ Critical mark on its row, and marks for a thread whose turn failed or was interrupted (attention's `error` and `interrupted`), that seems stuck, or that is stopped near the three-day end. Open question 6.

### D4. Managing a channel by hand

Make a channel; add a thread; drop a thread from a channel; retire a thread (R6). Adding goes through a **session picker and searcher** over every lane A session the org's machines know, live and stopped: a plain-words search (`sminos find`) that says why each session fits, beside a list that filters by state, project, machine and channel (`sminos list --org`), each row with its summary and the channels it is already in. A lane B session is listed and not offered, with the reason.

Add and drop reach another machine as sminos requests today, and the surface shows a request pending until the thread's machine states it, as `channel show` does. The other acts are one machine's for its own threads, or a member's, or the owner's at a terminal: an owner at Fleet View, especially on Fleet Web, has no path for pinning, setting the lead, retiring a thread on another machine or making a channel with no thread of the surface's machine. Those are sminos work for this unit (Open question 5). Where sminos refuses, the surface shows sminos's reason.

### D5. Three places, kept apart

The three hold different kinds of thing and are answered at different paces (R5).

- **Messages** (R2, R9), the one inbox Fleet View draws itself: what threads sent the owner through a message tool, one conversation per thread, newest first, with an unread state per thread. A channel's messages are those of its current members. A message that arrives while its session is on screen in the foreground, by MAWS's own rule (`visibility.ts`), is read as it arrives. The source is each machine's own: the host store on that machine, reaching the app and Fleet Web through that machine's endpoint, not through the hub. The owner replies in place; the reply is the owner's words to the thread, written on the thread's machine through its endpoint where it is another machine's (remote layer §5.7), so that sminos's own rule then wakes a stopped thread, or holds the message and says why, and the inbox shows which happened. Read state: Open question 2.
- **Questions** are the question sheet's own view (R14): its components, its rules (one Send per sheet, a rewritten question's draft kept, nothing blocking), and its remote carrier (C6.1, and C6.2 for the app). Fleet View leads to a session's sheet from its thread and its channel. Until the flip (C7) a session's questions are on its sheet only where it took the sheet; today's asks (`async_input`) stay where they are answered today (Open question 9).
- **Tasks** are the Task Board's own view (R14): the board B3 builds as a page of the MAWS app (Task Board R18), and B4's for other machines. Fleet View leads to it, filtered to a session or a channel if the board takes such a filter; the Task Board's R18 mark on a session (now on its sidebar row, tab and Overview card) moves to its thread's row in Fleet View.

*Rejected:* one inbox ordering all three by urgency (proposed in the first round): a question wants an answer in a minute and a task can take a day. *Rejected:* Fleet View's own drawing of questions and tasks, which both prototypes had (R14): the two units have their own views and their owners' rulings on them.

### D6. Live interrupts, and every other kind of waiting

A session stalled on the engine's live prompt is not async work, so it is in no inbox: a slim strip across the top of Fleet View shows each such prompt with its session and lets the owner answer it or open the session in the foreground (R11). *Reading of R11's second sentence, to confirm:* the strip adds no new kind of request; it draws what the engine already raises (MAWS's request cards for a lane B session, the prompts `sminos watch` and `sminos decide` reach for a lane A one), and where the engine's own surface answers a prompt, the strip follows it.

*Proposed:* where each actionable kind of attention goes, so that nothing the Overview's Needs you showed is left without a place.

| kind | place |
|---|---|
| `permission`, `question` (the engine's built-in), `plan`, `dialog`, `elicitation`, `auto_mode_unavailable` | the strip |
| `error`, `interrupted` | a mark on the thread's row (D3) |
| `async_input` (today's asks) | until C7, where it is answered today, with a mark on the thread's row; after C7, the sheet |
| `essential_unread` | Messages |
| a sheet question, a task | the sheet's and the board's views, with a count on the thread's row |

### D7. One package, the hosted site first-class, the phone later

The view is one UI package in MAWS (R12), built the way the question sheet's components are: in MAWS's renderer, imported by every host, with a transport the host provides.

**Fleet Web** is first-class (R18). It is the one hosted site where the question sheet and the Task Board come together, with the channels and the messages, for every machine. Every question and task is stored there, so the owner can answer one while the Mac that asked it is asleep or closed. This reverses a rule of MAWS's remote layer, that the hub stores no session content (§7.3), for questions and tasks; the sheet's and the board's stores and the doors on each machine change with it, and that design belongs to those units (Relation to other units). Fleet Web is a new web app at a hosted address under the owner's domain (kept in deployment configuration, never in this repository), not desk-web, whose views are frozen. Its device class starts from the remote layer's designed `web` class (it may list, view and converse; its approve, manage, spawn and admin acts need a native device's confirmation or a per-act assertion), and its origin is a new one for every machine's passkey checks (Open question 3).

The **MAWS app** mounts the same package as fleet mode and retires the Overview; the UX-wave items that name the Overview (What exists) are amended with it. A **phone** layout of Fleet Web comes after, at low priority. Which host is built first is open (Open question 3).

### D8. Left out

The agents' talk among themselves (R3); usage and quota (R3); the look of either prototype (discarded); drawing questions and tasks (R14); an archive of answered questions or done tasks beyond what their own units keep.

## Open questions

Each with the recommendation as it stands; the owner's answer settles it.

1. **The look of what Fleet View draws itself** (all six answered, R19 and R20; what is left is frames of the whole fleet mode as the answers make it): the channels with their threads and environments, the message inbox, the strip, and the leads to the sheet's and the board's views. R13 says less on screen. *Next:* drawn frames, the way the question sheet's and the board's looks were settled, starting from a channel's row that says little until it is opened.
2. **The owner's read state for messages.** One cursor per thread, the same in the app and on Fleet Web, and agreeing with the sidebar's unread so one session is not read in one place and unread in another. *Options:* MAWS's per-reader reading in the session's machine's index, extended to messages; an event in the thread's project log; a record on the hub. *Lean:* the machine's index, which already holds last seen and unread per reader, is written remotely, and is where the rest of a session's reading lives; the log multiplies traffic, and the hub keeps no session content.
3. **What R18 leaves open.** (a) and (b) are settled by R21: messages are stored on the hosted site too, and Fleet Web is built first. (c) is settled by R24 and R25: the hub stores and serves, each Mac's door applies the owner's acts, and signing in covers every act. (d) is settled by R22: the hub can read what it stores. What is left is the store's design, which R27 gives to the Task Board's holder.
4. **Does Fleet Web host a foreground chat?** R9's rule needs a foreground. *Lean:* no; Fleet Web serves the async mode, and "Open in foreground" there says where the session can be opened.
5. **The owner's acts that sminos refuses a surface today**: pinning (a member's), the lead (at a terminal, binding), retiring a thread on another machine (no remote operation), making a channel from a surface. *Lean:* each becomes an owner's request that the thread's machine carries out, as add and drop are, designed at the cut in sminos; the lead's confirmation from a surface is the owner's call on a binding rule, and until then it stays at the terminal.
6. **What a thread's row shows beyond its state** (D3's proposals). *Lean, under R13:* the failed and interrupted marks (data that exists, and something the owner must act on); a headline and a ⚠ Critical mark only if the look round finds room.
7. **Lane B sessions.** A session the MAWS app starts is no thread and can be in no channel (binding in the channels spec, because MAWS keeps its own record of those sessions). The owner works in MAWS too. *Lean:* first trace what MAWS does when it opens a stopped lane A thread (if it reopens it as lane B, the foreground round trip ends the thread, and that must change before Fleet View relies on it); then ask the owner whether MAWS-run sessions should be channel members, which reopens that binding rule.
8. **A foreground held in a terminal.** MAWS's on-screen rule sees MAWS's tabs only; a discussion in a terminal fills the inbox with messages the owner already read there. *Lean:* count as read a message whose session has a terminal attached when it is sent, if sminos can tell; otherwise accept it as a limit.
9. **Today's asks until the flip.** With the Overview retired, an `async_input` item needs a place (D6's table). *Lean:* a mark on the thread's row that opens the session; nothing more, since C7 retires them.
10. **Smaller items, each marked in the design:** D6's reading of R11; "Open a channel as tabs" (D2); spawning from an environment (D3).
11. **Where the sheet and the board open in fleet mode** (found while drawing). The sheet lives in a session's side column and the Tasks page beside the sidebar, and fleet mode has neither. Settled by R20: the sheet opens beside the channels, as a side column of fleet mode; the board takes the main area.
12. **Smaller gaps found while drawing.** A thread in two channels is shown in each, so the totals at the top must count it once. A stopped thread is drawn with the ✓ used for "done" and needs its own mark. The strip of live prompts shows one at a time ("1 of 2") when several sessions are stalled. A reply that is held has no next step but the foreground.

## Draft parent-level acceptance

Finalized at approval; each line observable.

1. With lane A threads of two projects on two machines in one channel, one thread in a second channel too, and one thread in no channel, Fleet View shows both channels with their threads (stopped ones included), their states, in-charge lines and summaries, and Unchanneled with the third; the thread in two channels shows in both; an ended thread shows nowhere.
2. A channel's environments, read on a machine with devcloud, list the machines its threads run on, its devcloud hosts with owner, age and cost (none for an adopted machine), and a machine pinned with no thread on it; unpinning it removes it, and `sminos channel show` on that machine agrees.
3. From the picker, a stopped lane A session in another project found by a plain-words search is added to a channel and shows there (pending until its machine states it); dropping it removes it without ending it; retiring a thread ends it; a lane B session is listed and not offered; a refused act shows sminos's reason.
4. A message a background thread sends the owner shows unread under that thread and its channel; one sent while its session is on screen in the foreground does not; reading it in the MAWS app shows it read on Fleet Web.
5. A reply from Messages to a stopped lane A thread on another machine wakes it and the thread answers; a reply to a thread its machine does not wake says it is held and why.
6. From a thread with open sheet questions, the sheet's own view opens at that session, and an answer sent there reaches it on another machine; from a thread with an open task, the Task Board's view opens at that task; a blocking task's mark is on the thread's row.
7. A permission prompt raised by a session shows in the strip and in no inbox, and answering it there unblocks the session.
8. The MAWS app has no Overview; every actionable kind of attention has the place D6's table gives it.

## Relation to other units

Nothing in another unit's document is changed by this one. What would change, for each unit's writer to judge at this unit's cut. R18 is the largest: the question sheet's and the Task Board's records move to the hosted site, which changes both units' stores and their doors, C6's rule that a reference's body stays off the hub, and B4's rule that every act goes through the door on the task's own machine.

- **Question sheet (MAWS):** Fleet View leads to the sheet's own view and adds none (R14); it relies on C6.1 and C6.2 for sessions on other machines. C4, C6.3 and C6.4 land as approved (R15); Fleet Web later takes over C6.3's cards and C6.4's remote address. Until C7, today's asks keep their place (D6).
- **Task Board (this repository):** Fleet View leads to the board B3 builds (R14, R18); R18's mark on a session's Overview card moves to the thread's row in Fleet View, and fleet mode has no sidebar, so how the "Tasks" row and its page are reached from fleet mode is settled with the board's writer at the cut. B2 lands as approved (R15); Fleet Web later takes B4's role.
- **UX wave (MAWS):** U13's groups half (ticket 596, O-31's second half, O-42, O-24) is replaced by channels (R7) and its design round does not run. The items that name the Overview are amended when it is retired: U13's floating panel and ⌘0, U1's answering in place from the Overview (l4-approvals-10), U6's places, U7's waiting mark on the Overview button, UC-6's ⌘0.
- **sminos channels (closed):** read as it stands. This unit's sminos work: the owner's acts from a surface (Open question 5), and, if the owner wants it, lane B membership (Open question 7), which reopens a binding rule.

## Decision Log

- **2026-11-28. This document records a discussion; it is not an approved spec.** The owner asked to "write this discussion into spec" after discarding both prototypes. The cut and the execution section wait for the look and the open questions. *Rejected:* cutting now; the look is unsettled, two siblings' children moved during the discussion, and a distant cut goes stale.
- **2026-11-28. Its home is this repository.** The unit is MAWS's UI and sminos's acts for the owner (Open questions 5 and 7), and the Task Board composite, which has the same shape, lives here. *Rejected:* MAWS, where most of the code will be; MAWS-side children write their own documents there.
- **2026-11-28. Both prototypes were discarded** on the owner's word; the owner then said they were too dense (R13) and drew views the sheet and the board already have (R14). Neither layout is carried forward.
- **2026-11-28. Three places, and two of them are not Fleet View's** (R5, R14). One ordered inbox lost (D5); Fleet View's own drawing of questions and tasks lost to the views their units already build.
- **2026-11-28. Channels replace U13's groups** (R7); keeping groups beside channels lost to two grouping ideas that drift apart. The cost found in review: a lane B session can be in no channel (Open question 7).
- **2026-11-28. Environments are derived and pinnable** (R8); derived only lost to keeping a machine visible as a place to spawn when nothing runs on it. The pinning exists in sminos, as a member's act; the owner's pinning from a surface is new (Open question 5).
- **2026-11-28. Fleet mode owns the window** (R4, D1); Fleet View beside the sidebar lost.
- **2026-11-28. A hosted web view, not local pages and not desk-web** (R10); local pages lost to managing every machine's questions and tasks in one place, desk-web to being frozen. The siblings' local page and phone cards land meanwhile (R15).
- **2026-11-28. One shared UI package in MAWS** (R12); a separate web codebase lost to drawing the same views twice.
- **2026-11-28. Messages are read from each machine, not the hub** (review): a hub project's to-human events stay in each cut-over machine's host store and the hub holds no session content, so the inbox reads through each machine's endpoint, and Fleet Web shows no inbox for a machine that is off.

- **2026-12-03. The hosted site is first-class** (R18). Questions and tasks are stored there; keeping a store on each Mac with two equal addresses (the Task Board's R33) lost to answering while the Mac is closed and to one place for every machine.
- **2026-12-03. Fleet mode is a list of channels beside the open channel** (R19, Q1 B). The frames recommended a single column of channels with three places at the top; the owner chose the shape with a list beside the open channel.

## Outcomes & Retrospective

Not yet: the unit has not started.
