# Fleet View: the owner's view of the agent fleet, by channel (2026-11-28)

> **Status:** approved for building by the owner on 2026-12-03 (R29), with its cut into six children (FV1 to FV6), which are tickets now (Tracking Map). It records the discussion from 2026-11-27 on: what the owner ruled, what was proposed and not ruled, and what is still open. It holds Fleet Web's design (D9 to D12), the contracts Fleet Web shares with the hosted store (V1 to V6) and the cut. The look of the fleet and the inbox is not drawn yet; that is FV4's first step, put to the owner before FV4 builds. **Parent:** root, the project's standing purpose (`CLAUDE.md`: sminos as the family that lets many sessions work for one owner). **Builds on:** sminos's channels and threads (`docs/doperpowers/specs/2026-11-17-sminos-channels-and-threads-design.md`, closed); the question sheet (MAWS's composite `docs/doperpowers/specs/2026-11-23-question-sheet-design.md` and its child C6's `docs/doperpowers/specs/2026-11-28-question-sheet-c6-remote-design.md`); the Task Board (`docs/doperpowers/specs/2026-11-27-task-board-design.md`); session search (`docs/doperpowers/specs/2026-11-23-sminos-session-search-design.md`); MAWS's remote layer (MAWS `docs/doperpowers/specs/2026-10-26-remote-layer-design.md`); the hosted store (MAWS `docs/doperpowers/specs/2026-12-03-hosted-store-design.md`, approved on 2026-12-03, children H0 to H10; "the store" below). It replaces MAWS's Overview and the session groups the UX wave left to a design round (MAWS `docs/doperpowers/specs/2026-11-12-ux-wave/U13-tabs-new-chat-groups.md`, "Groups"; MAWS ticket 596). **Home:** this repository, as the Task Board's is: the unit is MAWS's UI and sminos's acts for the owner (Open questions 5 and 7), and its nearest siblings live here; MAWS-side children write their execution documents in MAWS.

## Purpose

The owner works with agents in two modes. In the **foreground**, the owner and an agent discuss an idea until it can be executed: the open-ended, architectural, taste- and judgment-heavy part of the work, done in a chat, sometimes with an HTML artifact or images beside it. It is intellectually the heaviest part but not the longest. In the **async** mode, a plan has been agreed, written down and handed to sessions that execute it, often by orchestrating others, for days, weeks or months. A spike, an experiment or a later cut brings the owner back to the foreground; the rest of the time the sessions know what to do and need the owner only now and then.

Only a few sessions can be held in the foreground at once, so the number of sessions that can run is set by how cheaply the owner can serve the async ones. The question sheet and the Task Board were built for that: a session's question and a task it needs the human to do wait in one place across sessions, instead of in a chat the owner would have to open. Channels gave the fleet a unit: a pod of threads working on one piece of work, across projects and machines (a channel is a way of thinking about coordination, not a wall: threads still talk across channels and machines).

**What the owner can do after this unit.** Open one view, Fleet View, and:

1. See the fleet by channel: each channel's threads with their state, what each is in charge of and doing, and the machines the channel runs on. In the owner's example, MAWS's pod is master-landing-architect, question-sheet-design, event-manager, ux-wave, channel-dev and extension-app-system-design; manim-master's is oc-orchestrator, pedagogist, visuals, animationalizers and visual-expression-engineering.
2. Give the fleet what it waits for, in three places kept apart: the **messages** threads sent the owner, in an inbox that is Fleet View's own; the **questions** on their sheets and the **tasks** on the Task Board, in those units' own views, which Fleet View leads to from a thread or a channel (R14).
3. Manage the fleet by hand: make a channel, find a session and add it, drop a thread from a channel, retire one.

The view is first a hosted site, Fleet Web, that serves every machine's sessions, a sleeping Mac's included (R18, R21). Its first part, the tasks and the questions, works on a phone; the channels and the inbox follow. The MAWS app then mounts the same view, where it replaces the Overview.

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
- [x] (2026-12-03) The store design, written by the Task Board's holder with this document's writer advising on messages and Fleet Web, approved by the owner with their answers to its seven questions (R28). Its children H0 to H10 are registered as tickets; H0's plan is being written.
- [x] (2026-12-03) Fleet Web's design (D9 to D12), its contracts with the store (V1 to V6) and the cut (FV1 to FV6), agreed point by point with the store's and the sheet's holders.
- [x] (2026-12-03) One independent review of this revision (twelve findings, all taken; Decision Log).
- [x] (2026-12-03) The owner approved the design and the cut, and chose the 30-day signing key (R29). The six children are tickets.
- [ ] Frames of the fleet and the inbox as the six answers make it (FV4's first step), put to the owner.

## Terms

- **Lane A, lane B.** A session MAWS itself launched and reopens is lane B; every other session (a terminal's, a seat sminos spawned, one MAWS starts on a machine with only sminos) is lane A (channels spec, Terms and D1; remote layer §3.4).
- **Thread**: a lane A session as sminos keeps it, whether its human opened it or sminos spawned it (a seat). It is a member while it runs and while it is stopped, and ends when retired or after three days stopped, unless it owns a devcloud host or an open task keeps it (channels spec D1; Task Board D7). A lane B session is no thread: it is never woken by sminos and is not placed in a declared channel (channels spec D1, binding).
- **Channel**: a named set of threads from any projects and machines, with its own log, an optional lead, and a pool (`sminos channel create|add|remove|show|env|lead`). A thread may be in several. "Channel" has three other meanings in MAWS: the project channel tab (`src/renderer/src/channel/`, one project's log), the sealed device channel of the remote layer (§5.4), and the owner channel (`src/services/owner/`). The cut names them apart.
- **Environment**: in this document, a machine in a channel's pool as `sminos channel show` gives it: a machine a member's thread runs on, or one a member added by hand (`channel env add`), each devcloud host with what the asking machine's devcloud knows of it (owner thread, age, cost estimate at list price; none for an adopted machine).
- **Fleet mode / foreground mode**: the two modes of the MAWS window under R4.
- **Fleet Web**: the hosted site of R10 and R18, a new web app on a host of its own under the owner's domain (D9).
- **The store, a copy, a press**: the store design's words. The hub keeps a **copy** of each machine's records. A **press** is one act of the owner's, signed in the browser and kept at the hub until the machine it is for applies it through its own door.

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
- **R28 (2026-12-03, the owner's answers on the store design; recorded there and relayed by its writer).** A browser can act once it is paired from one of the owner's Macs, once per browser; after that, signing in is all it takes ("Pair each browser once (Recommended)", the store's F1). The hub keeps things as long as the Macs do: closed tasks, their files and messages for 30 days, a question until it is answered, and a Mac silent for 30 days is removed (F2). A project a Mac does not relay is copied; a private session is not, and shows only as a count (F3). The waiting words are "Sent · waiting for ‹Mac›" and "Not applied: already answered at ‹Mac›" (F4). The local page stays, with no new work (F5). A notification shows the title and the Mac (F6). Live prompts become a kind of the store later, its H10, so Fleet Web's strip has one transport (F7). F3 settles the sheet's holder's question of whether "every question" includes projects a Mac does not relay: it does.
- **R29 (2026-12-03). The design and the cut are approved, and the 30-day signing key is taken.** "Approve (Recommended)", on the question that named Fleet Web's own address, pairing once at a Mac with no Face ID per act, threads and channels kept on the hub, each channel act sent to the Mac that can carry it out with the lead left at a terminal, and the six children in their order. And, on Open question 13: "30-day key (Recommended)". At sign-in, Face ID with the paired passkey signs a key that is good for up to 30 days, and that key signs the owner's acts. A browser whose storage was wiped, or another device holding the same synced passkey, signs in again with no Mac.
- **R30 (2026-12-03). In the MAWS app, Fleet View replaces the Tasks page too.** "Ultimately the structure will be that fleet view replaces task page, and where it has both task, questions, message inboxes. So it can also be placed on today's 'Task''s place." So the app's Fleet View holds Tasks, Questions and Messages as its places, as Fleet Web does, each still drawn by its own unit's components (R14), and it sits where the Tasks row is today. Clicking it opens fleet mode on the whole window: the row becomes "Fleet", fleet mode's own list (the channels, Tasks, Questions, Messages) takes the project sidebar's place, and the session tabs stay at the top ("Opens full-window (Recommended)", the same day, on Open question 14; R4 stands).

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
- *The remote layer.* A page whose code the hub serves is not trusted by a machine's endpoint: it holds a passkey, whose relying party and origin each machine checks, proves presence with a gesture per act, and reaches each machine over a sealed channel. The phone's class `web-cards` is the narrowest; the MAWS app is a native device. A third class is already designed: "A later web port of MAWS is class `web`. It gets `list`, `view` and `converse`. Its `approve`, `manage`, `spawn` and admin actions need confirmation on a native device, or `web-cards`' per-action assertion for approvals" (§5.10). A person's words reach a session as the owner's only when a device whose member holds `converse` on it signed them, or its own machine attested its owner's terminal `sminos say`; any other is delivered as a peer's message or refused (§5.7). The hub stores no session content (§7.3); viewing a machine whose lid is closed is a later child (§10.4). A lane A session is never moved live to lane B; once its process has ended, its conversation can be reopened as lane B with `--resume` (§3.2). *Since 2026-12-03:* R22, R24, R25 and R28 change this for the store's kinds. The hub keeps and reads a copy, and a Mac applies a press that a listed device signed, with no gesture (the store's section 5).

**How a channel view would reach MAWS** (grounded 2026-12-03, doperpowers `86c068fb5`, sminos 1.76.1, MAWS `69c94e54a`):

- *What sminos gives.* `sminos channel show <channel> --json` returns the channel's id, name, lead, members (each in the row shape of `list --json`), requests (each with its act, its target, who asked, and pending, applied, refused, withheld or duplicate) and its pool (`show` in `sminos_channels.py`). `sminos list --org --json` rows carry each thread's state, what it works on, its summary with its age, its machine and the ids of its channels. Both are slow (one to nine seconds), and no command lists every channel: a channel with no member is in no directory.
- *What one Mac can see.* The Mac the app runs on reads every machine's threads from the logs it follows through the hub: their state as published, what they work on, their summaries and their channels. It does not see another machine's live process or another machine's messages to the owner.
- *The pattern to copy.* MAWS's Task Board service runs the sminos CLI as a child process for its reads and its acts, from the spine, with the parent session's variables removed so that sminos writes as the person at that machine (`<machine>/human`). A channel service fits the same contract. Two differences: there is no single file to watch, and the commands are slow, so the board's 500 ms poll does not carry over. The name `channel` is already taken in MAWS (the project channel tab and its feeds), so the new service needs another.
- *The owner's acts, case by case.* Adding and dropping a thread work today from the app's Mac for a thread on any machine, with no change to sminos. Pinning a machine needs a small sminos change: the person at a machine may pin, and readers honour that (the CH design's C2 binds the event's shape for older readers; FV3 adds the person's form, which they skip). Retiring and creating work locally today; on another machine each needs a new remote operation, graded like the record acts. The lead stays the owner's typed yes at a terminal unless the owner rules otherwise (binding in the channels spec).

**In the sibling units, as of 2026-11-28 (they moved during this discussion):**

- *Question sheet.* C4, the local page (`sheet.localhost`), is landed and served by default. C6 (the phone and other machines) was cut into four children and approved on 2026-11-28: C6.1 (the endpoint carries the sheet) is dispatched; C6.2 (the side sheet, the transcript's row and the waiting card for a session on another machine) is not dispatched; C6.3 puts the sheet on desk-web's cards; C6.4 registers a remote surface whose address is the phone web app's origin. C7, the flip that makes the sheet every session's default, is not dispatched: until it, the sheet is opt-in and today's question tools stay.
- *Task Board.* B2 (the local page, adding `/tasks` to the sheet's page) is dispatched; B3 (the MAWS app's board) has its execution document and waits on B2; B4 (the phone and other machines) is not cut. Its R18, the same evening as R4: the board lives in the MAWS app as a "Tasks" row of the sidebar that opens a page beside it, and a session with an open blocking task carries the task's mark on its sidebar row, its tab and its Overview card.
- *U13's groups* (MAWS ticket 596) wait for a design round that R7 replaces.

## Design, as discussed

Each section says what was ruled and what is proposed. Nothing here is binding until the owner approves the design. D9 to D12 and the cut below mark what the joint view settled as **[binding: reason]**; everything unmarked is advisory, and a child may overturn it with evidence.

### D1. Two modes, one strip

The window has two modes (R4). **Fleet mode** is Fleet View on the whole window: no project sidebar beside it. **Foreground mode** is today's chat, sidebar and side column. Both share the top tab strip: a Fleet button at its start, then the one to three sessions the owner holds in the foreground. Choosing a session's tab goes to the foreground; "Open in foreground" on a thread or a message opens its session's tab there; closing the tab returns the session to the fleet, where it runs on until it idles and is released (U13's rule 3). *Why:* the foreground is where judgment happens and the fleet is where the owner serves sessions that need little; one strip keeps the handoff to one click without two navigations on screen. *Rejected:* Fleet View inside the main area beside the sidebar (two sidebars, and Fleet View is a different activity, not a page of the foreground).

What "Open in foreground" does to a stopped thread is not traced: if MAWS reopens it with `--resume` it becomes lane B, and its thread ends when that process ends (Open question 7).

### D2. The channel is the unit

Fleet View groups the fleet by sminos channel (R7). U13's session groups are not built: a group was "a named set of sessions that you open as tabs", kept on one Mac or in a new store, and a channel already crosses projects and machines, syncs through the hub, survives a stop and a resume, and carries a roster, a lead, a log and a pool. A thread in no channel is listed under **Unchanneled**, by project, so a quick foreground session never needs a channel. A thread in several channels is shown in each. A lane B session can be in no channel under the channels spec's binding rule, so it is always unchanneled (Open question 7).

*Proposed, not ruled:* "Open a channel as tabs", the one part of U13's groups that is not a channel's; by rule 3 it would open only the threads the owner chooses.

### D3. A channel: its threads and its environments

A channel shows its threads, live and stopped, each with its state, its alias, the lead's mark where there is one, its machine, its in-charge line and, on demand, its summary with its age; and what it has waiting for the owner, which leads to the message inbox or to the sheet's or the board's view for that session. An ended thread is not shown; if it is reopened, its membership comes back with it.

A channel shows its environments (R8): the machines its threads run on, the devcloud hosts in its pool with what the reading machine's devcloud knows of them, and machines pinned by hand, which stay listed with no thread on them. Pinning is `sminos channel env`, which is a member's today; D12 adds the owner's pin. *Proposed, not discussed:* spawning a thread into the channel from an environment, where sminos can open one there (`spawn --channel <channel> --on <vm>` takes a devcloud VM).

*Proposed, not ruled* (from the first round; the owner ruled out the pulse and the quota view, said nothing of these, and later asked for less on screen): a thread's latest message headline and a ⚠ Critical mark on its row, and marks for a thread whose turn failed or was interrupted (attention's `error` and `interrupted`), that seems stuck, or that is stopped near the three-day end. Open question 6.

### D4. Managing a channel by hand

Make a channel; add a thread; drop a thread from a channel; retire a thread (R6). Adding goes through a **session picker and searcher** over every lane A session the org's machines know, live and stopped: a plain-words search (`sminos find`) that says why each session fits (on Fleet Web a text search first, the plain-words one deferred: D12), beside a list that filters by state, project, machine and channel (`sminos list --org`), each row with its summary and the channels it is already in. A lane B session is listed and not offered, with the reason.

Add and drop reach another machine as sminos requests today, and the surface shows a request pending until the thread's machine states it, as `channel show` does. The other acts are one machine's for its own threads, or a member's, or the owner's at a terminal: an owner at Fleet View, especially on Fleet Web, has no path for pinning, setting the lead, retiring a thread on another machine or making a channel with no thread of the surface's machine. Those are sminos work for this unit: D12 gives every one of them but the lead a path (Open question 5). Where sminos refuses, the surface shows sminos's reason.

### D5. Three places, kept apart

The three hold different kinds of thing and are answered at different paces (R5).

- **Messages** (R2, R9), the one inbox Fleet View draws itself: what threads sent the owner through a message tool, one conversation per thread, newest first, with an unread state per thread. A channel's messages are those of its current members. A message that arrives while its session is on screen in the foreground, by MAWS's own rule (`visibility.ts`), is read as it arrives. The source is the store's copy (its messages kind, H5), so a sleeping Mac's messages are there too. The read mark is the hub's own: one per member and session, moving only forward, written by Fleet Web and by the MAWS app (the store's section 11; the app's write from `visibility.ts` is part of H5). The owner replies in place. The reply is a press whose door is a keyed entrance sminos gains for the owner's words (H6's words gate), so sminos's own rule then wakes a stopped thread, or holds the message and says why, and the inbox shows which happened.
- **Questions** are the question sheet's own view (R14): its components, its rules (one Send per sheet, a rewritten question's draft kept, nothing blocking), and, for a session on another machine, the store's copy (the store's H4: on Fleet Web, and in the app once H8 replaces C6.2's link). Fleet View leads to a session's sheet from its thread and its channel. Until the flip (C7) a session's questions are on its sheet only where it took the sheet; today's asks (`async_input`) stay where they are answered today (Open question 9).
- **Tasks** are the Task Board's own view (R14): the board B3 builds as a page of the MAWS app (Task Board R18), and, for other machines, the store's copy (the store's H3, which replaces B4). Fleet View leads to it, filtered to a session or a channel if the board takes such a filter; the Task Board's R18 mark on a session (now on its sidebar row, tab and Overview card) moves to its thread's row in Fleet View.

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

### D7. One package, Fleet Web first

The view is one UI package in MAWS (R12), built the way the question sheet's components are: in MAWS's renderer, imported by every host, with a transport the host provides. The package is `src/renderer/src/fleet/`, with its model in `src/shared/fleet/` (MAWS's name `channel` is taken); what it asks of a host is V5.

**Fleet Web** is first-class (R18) and built first (R21). It is the one hosted site where the question sheet and the Task Board come together, with the channels and the messages, for every machine, a sleeping one's included. It reads the store's copy and acts by presses (R24, R25). D9 to D12 are its design.

The **MAWS app** mounts the same package as fleet mode, after Fleet Web, and retires the Overview; the UX-wave items that name the Overview (What exists) are amended with it. For its own machine the app reads as it does today; for another machine it reads the store (the store's section 13, H8).

### D8. Left out

The agents' talk among themselves (R3); usage and quota (R3); the look of either prototype (discarded); drawing questions and tasks (R14); an archive of answered questions or done tasks beyond what their own units keep.

### D9. Fleet Web: its host, its server, and what its page may run

- **Its own host.** Fleet Web is a new web app, `apps/fleet-web/` in MAWS, on a host of its own under the owner's domain. The host's name lives in deployment settings only, never in a repository. The hub's store routes for members are served on that origin (the store's section 12). *Why:* the store's section 8 routes each notification by subscription, so a second origin no longer doubles a push; a fresh origin carries none of desk-web's frozen code or its old service worker; and the passkey's relying party is the owner's own domain. *Rejected:* Fleet Web on desk-web's origin, this writer's lean until 2026-12-03. It lost once the store's routing removed its one reason. desk-web stays as it is until the store's H9 retires its cards.
- **Its server.** *Lean (advisory):* a small Worker of its own serves the built page and hands a fixed list of the hub's routes to the hub's Worker through a service binding (`/api/store/` whole, and the four older routes pairing and push need before a session exists: who is signed in, the org's state for reading, the pending device, the push key; every other hub path answers `404` at the site), so deploying the page never touches the Worker the machines use. Access guards the host as a second destination of the hub's own Access application, so the token's audience and the email policy are the hub's (settled with the hub's holder on 2026-12-03; a second application lost because its people policy would have to be kept in step with the first). The Worker hands a request to the binding with its own URL and its `Cf-Access-Jwt-Assertion` unchanged: the hub checks that token itself, and checks a Chromium WebSocket's `Origin` against the URL's origin. The manifest and icons on Fleet Web's host need an Access bypass of their own, scoped to that host, since a browser fetches a manifest without the person's cookie; the hub's host stays first among the application's destinations. The site's deploy writes nothing until that destination and its bypass are read back exactly. A hub deploy adds a site's destination and never drops one: which hosts Access guards is kept apart from which hosts' passkeys may certify, and a destination is removed only after the site's domain is withdrawn. Without a valid Access assertion, verified by the site Worker itself, the site serves only its manifest and icons, so a lapse of Access exposes no page (FV1's plan names one accepted limit: a hub deploy racing a site's addition can drop that destination, which then costs availability, not exposure).
- **Two ways in, each proven** **[binding: the store's section 12 relies on it; without it a sibling site could send a cancel, a read mark or an upload with the owner's cookies]**. A browser's request to a member route is admitted only with its Fleet session (V1) and `Sec-Fetch-Site: same-origin`, reads included; its live feed's WebSocket only with Fleet Web's `Origin`. The MAWS app sends neither header, so it has its own path to the same routes: a request its own device key signs (the store's H8; H1 defines it in Z4). A missing browser header never puts a request on the app's path.
- **A frame host.** A block of HTML in a task runs in a frame served by a second small Worker, on a host that is a different site from Fleet Web (a `workers.dev` name). It serves one static document under B7's policy. The page hands the block to the frame in the browser; nothing of a record is sent to that host. The frame takes a block only from its parent at the site's origin, and the page gives one only to the frame it made for it, once. The owner makes both hosts for each deployment; staging's site is also a name under the owner's domain, since a `workers.dev` name would be the same site as its frame host.
- **What Fleet Web's page may run (V6)** **[binding: under R25, any code Fleet Web's origin serves can press as the owner, so that code is where the security boundary sits]**. The page runs scripts only from its own build's files, named by path in its content security policy: no inline script, no `eval`, and nothing under the path the store's files are served from, as a script, a worker or a service worker (the allowed paths serve only a file or a `404`, never a redirect, since a redirect drops a policy's path check). Inline styles are allowed, as on the local page. No third-party script, analytics or tag manager. No text an agent wrote is ever run or drawn as HTML on Fleet Web's origin; it goes to the frame host. No other site may frame Fleet Web's pages (`frame-ancestors 'none'`), so a sibling site cannot show a signed-in page and lead the owner to press a real button; Fleet Web itself may frame only the frame host. A change to the site's dependencies is reviewed as a security change. The board's and the sheet's components run on that origin too: a change to them, or to a package they import, that reaches Fleet Web's bundle is such a change, and their holders are told so.

### D10. Signing in

The owner's rule: a browser is paired once from a Mac, and after that signing in is all it takes, with no gesture per act (R25, R28). The design below adds one refinement, put to the owner on 2026-12-03 (Open question 13).

1. **Access first.** Cloudflare Access admits the owner's email to the host, as it does at the hub today (a 30-day session). Access alone opens nothing of the store.
2. **Pairing, once per browser.** On Fleet Web's pairing screen, the browser makes a passkey and a key it cannot export. The passkey's relying party is Fleet Web's exact host; it is discoverable and needs user verification. The browser posts both as a pending device, through Fleet Web's `/api`, to the hub's existing pending-devices route. The pairing code is checked against the hub Fleet Web is backed by, not against the page's own origin as desk-web's check does today; the code's MAC and the fingerprint comparison stay as they are (FV1). At a Mac, the owner compares the two fingerprints, and the Mac signs a new org state that lists the browser as a `web-cards` device. That Mac refuses, before it endorses or signs, a pairing that adds a passkey another device of the state already lists, by its credential id or its public key, because the store takes a certificate only from a passkey exactly one device lists. It is a rule of the writers alone, one helper in `apps/org-protocol` that the app and the admin command call. No verifier applies it, so a state already signed with a shared passkey still verifies, and such a head does not block an unrelated change.
3. **Signing in, about once a month.** The browser makes a fresh key it cannot export. Face ID with the passkey signs a certificate naming the org, the member, that key, and its start and end (at most 30 days apart). The browser then signs a one-time challenge from the hub with the new key. The hub checks all three and starts a session tied to that device and key, which ends when the certificate ends (V1).
4. **Each act.** A press is signed by the session's key, with no gesture, and carries the certificate. The page makes a fresh key for every press and never reuses one, since the hub takes each key once per machine. Every Mac checks the press itself (the store's section 5).
5. **A lost or wiped browser** signs in again with its passkey (step 3), with no Mac. Only a deleted passkey means pairing again at a Mac.
6. **Removing a browser.** At any Mac, the owner signs a new org state without it. Each Mac then refuses its presses, and the hub ends its sessions and its push subscription. What is removed is the passkey: every browser that signed in with it is signed out (see the costs below).

*No new class of device.* Fleet Web's browsers are listed as `web-cards`, today's phone class, and the store's press rule says what they may do. That class already describes such a browser: code the hub serves, a key in the browser, a passkey; never a root key, never endorsing another device, never signing a person's words in a log. *Rejected:* a new `web` class, the remote layer's plan. Every reader older than it would refuse the whole org state.

*Why a certified key, not the paired key alone* (this writer's refinement; Open question 13). Safari deletes a site's storage after seven days without a visit unless the site is on the home screen, and the paired key goes with it. The passkey survives in the owner's keychain, so a wiped browser signs in again with no Mac. The key that signs presses lives no longer than one sign-in, and the org state keeps its shape. *Costs:* Face ID about once a month; and another of the owner's devices that holds the same synced passkey can sign in without being paired. Removing the device at a Mac still stops all of them.

*Today's phone page.* Its passkeys belong to the hub's host, which is not in the store's `sites` list, so they cannot sign in to Fleet Web. A phone pairs again on Fleet Web.

### D11. The shell, and the order Fleet Web is built in

- **Its places, by address (V2).** The fleet (`/`, and a channel at `/channels/<id>`); Messages (`/messages`, and a thread's at `/machines/<ref>/messages/<session>`); Tasks (`/tasks`, and a task at `/machines/<ref>/tasks/<id>`); Questions (`/questions`, the sessions with open questions, drawn by the sheet's own overview component, and a session's sheet at `/machines/<ref>/s/<session>`).
- **Wide and narrow.** On a wide screen, the fleet is a list of channels beside the open channel (R19), and a session's sheet opens beside the channels (R20). On a narrow screen, one pane shows at a time, with a way back. Every place works narrow from its first build, because the owner's first use is a phone.
- **The two units' own views (R14).** Tasks are drawn by the Task Board's own components and a session's questions by the sheet's own, each mounted with a host that reads the store's copy and sends presses (the store's H7 and Z7). Fleet Web draws neither itself.
- **A machine that is asleep.** Its part shows the time of its last copy. A press for it reads "Sent · waiting for ‹Mac›" until it is applied (R28).
- **Push.** Fleet Web has its own service worker and one push subscription per browser at its origin, reading the store's notices (V3). iOS gives a web page push only once it is added to the home screen, so Fleet Web is an installable web app (a manifest and icons) and asks to be added before it offers pairing: an installed app has storage of its own, and a pairing made in a tab is not its. Being on the home screen also exempts it from Safari's seven-day storage deletion. A subscription for the store's notices is registered only under a Fleet session, which gives its member and device; one registered with Access alone, or at the hub's old origin, never gets them. A subscription says which kinds it reads, taken from the service worker that is active and cut to the places the page has, and Fleet Web adds a kind only once it has a place for it: tasks and questions with FV1, messages with FV4, prompts with FV5.
- **No foreground chat.** Fleet Web serves the async mode. Its "Open in foreground" says where the session can be opened (Open question 4).
- **The order** (R21, and the store's point that the owner's first use is a phone). First, tasks and questions on a phone, with sign-in and push (FV1). Then the fleet and the message inbox (FV4). Then the live-prompt strip, once the store carries prompts (FV5, after H10). The MAWS app's fleet mode comes last (FV6).

### D12. Threads and channels: a kind of the store, and the owner's acts

**The kind** **[binding: the store design gives this kind to Fleet View, and its five parts are what the store's engine (Z6) and the site both read]**. The store keeps no thread or channel itself (its section 11 and "Out of scope"); Fleet View adds them as a kind on the store's engine.

| | threads and channels |
|---|---|
| **a record is** | one session as its own machine's sminos lists it, under sminos's own field names: its alias, project, state and the state's age (with the released mark of doperpowers #711), what it works on, its summary and the summary's age, its channels, whether it is a thread, its owners; and every field MAWS's Peers panel needs to draw who spawned whom, as the field table in its spec's §11 lists them (MAWS `docs/doperpowers/specs/2026-12-04-peer-sessions-design.md`; that table is the authority, so a field it renames changes here with it), plus, for a session MAWS runs, its `appSessionId` from the endpoint's own join. And one record per channel the machine has a member in, holding only what that machine's copy of the channel's log says of the channel itself: its id and name; its lead and its pins, each with the event it came from; the requests that machine wrote, with their verdicts; and the devcloud hosts that machine knows. A thread is named only by its id |
| **its reader on the machine** | the rows marked `local` of the live listing (no `--all`, no history) that MAWS's Peers service keeps in process (`PeersListingService`; one `sminos list --org --json` run serves both); and `channel show <id> --json` from the sminos FV3 ships (sminos 1.78.0 or later) |
| **how it is kept current** | replaced whole |
| **its bytes** | none |
| **its door** | `sminos channel act`, a keyed door sminos gains (FV3) |
| **whose it is** | a session's record: that session's owners. A channel's record: the owners of the machine that sent it, which is why it names threads only by id |
| **when it lapses** | when the session ends, or the machine no longer lists the channel |

- **Private and unrelayed.** A private session is not sent, and the machine's own record of its privacy decides, not its listing: a session the machine keeps private is in no record, a channel's included (FV2). A project its machine does not relay is sent (R28). Two of `channel show`'s fields can name a session: a member's pin's `writer` holds that member's session id, and `lead_event.thread` can be a private thread. Both go through the same cut before a channel's record leaves the machine. The merge also needs the clearing lead and the unpin that `channel show` lists, so that "newest wins" can see when something was undone. `origin.spawnerSession` is already null where the spawner's audience withholds it, since sminos's listing does that at the source (MAWS's Peers spec, its S1), so FV2 uploads the field as given. The listing's cache is the whole machine's, so FV2 still applies the store's own audience rules (whose a record is) to every row.
- **Membership comes from each thread's own machine** **[binding: a stale copy from another machine must not bring back a thread the owner dropped]**. A thread is in a channel when its own session record says so; a channel's record never adds a member. The page shows a thread only through a session record the reader may read, so a private thread, or one with other owners, is in no channel on the page. A channel with members on three machines arrives as three channel records under one id. *Advisory, FV2's to settle:* the lead and each pin are taken from the record whose event for them is newest; requests are joined by their id, a settled verdict winning over pending; a devcloud host's details are kept from whichever machine has them. A thread in two channels shows in both and is counted once.
- **When it syncs.** sminos's reads take one to nine seconds, so the machine reads on the store's slow pass and when its own sminos writes a session's state, works-on line, summary or channel statement, never on a short timer. FV2 measures the cost and settles the trigger.
- *Why a kind and not the hub reading the project logs:* a project its machine does not relay has no log on the hub; reading the logs would copy sminos's rules for aliases, liveness and summaries into the hub; and whether a process runs is known only on its machine. *Rejected too:* asking each live Mac from the page, which shows nothing of a sleeping one.

**The owner's acts** are presses that name no record of the store's. Each goes to the one machine that can carry it out, whose sminos door writes it as `<machine>/human`, the person at that machine **[binding: one machine, one keyed door per act; the sminos details are FV3's]**.

| act | goes to | what the door does |
|---|---|---|
| add a thread; drop one | the thread's own machine | `channel add` or `remove`, unchanged for their callers; the door writes the request under an id it kept first, so a line delivered again finds it (FV3) |
| pin a machine; unpin it | the pinned machine if it carries the channel's log, otherwise a member's machine | `channel env add` or `remove` under `<machine>/human`, which sminos honours after FV3's change (the CH design's C2 binds the event's shape so that older readers can read it; FV3 adds a second form, the person's, which an older reader skips, on the owner's approval of this design, R29) |
| retire a thread | the thread's own machine | `sminos retire`, for a thread no process runs and that still holds the session the owner was shown; a running thread is refused, and so is one that owns a devcloud host, each with sminos's reason. *Why only a stopped thread:* a press can wait for days, and it must not end work the session has begun since |
| make a channel | its first member's machine | `channel create <name> <thread>` |
| set the lead | not from a surface | stays the owner's typed yes at a terminal (channels spec D3, binding). Fleet Web shows the lead and says where it is set |

No new remote operation is needed: sending a press to the right machine replaces the remote retire and create operations the grounding found missing. Where sminos refuses, the page shows sminos's words as the press's answer.

**Who may press each act** **[binding: the store's section 5 has the machine check the pressing member's standing, and `<machine>/human` stands for all of a machine's owners, not one member]**. Adding, dropping and retiring a thread need the member to own its session. Pinning a machine and making a channel need the member to own the machine whose door writes it, and making one also needs the first member's session. The machine checks this when the press arrives and again at the door, as for every kind.

- **The picker and the searcher (R6)** search the copy of every machine's sessions, live and stopped, in the browser: by text over alias, project, works-on line and summary, with filters for state, project, machine and channel. A session that is no thread (lane B) is listed and not offered, with the reason. *Deferred:* sminos's plain-words search (`sminos find`) on Fleet Web, which needs a model call on an awake machine.

## Open questions

Each with the recommendation as it stands; the owner's answer settles it.

1. **The look of what Fleet View draws itself** (all six answered, R19 and R20; what is left is frames of the whole fleet mode as the answers make it): the channels with their threads and environments, the message inbox, the strip, and the leads to the sheet's and the board's views. R13 says less on screen. *Next:* drawn frames, FV4's first step, the way the question sheet's and the board's looks were settled, starting from a channel's row that says little until it is opened.
2. **The owner's read state for messages.** Settled by the store design (its section 11): the mark is the hub's own, one per member and session, moving only forward, written by Fleet Web and by the MAWS app (D5).
3. **What R18 leaves open.** Settled. (a) and (b) by R21, (c) by R24 and R25, (d) by R22; the store's design is written and approved (R27, R28).
4. **Does Fleet Web host a foreground chat?** R9's rule needs a foreground. *Lean:* no; Fleet Web serves the async mode, and "Open in foreground" there says where the session can be opened.
5. **The owner's acts that sminos refuses a surface today**: pinning, retiring a thread on another machine, making a channel from a surface, the lead. Settled by D12 for all but the lead: each is a press to the one machine that can carry it out, whose sminos door writes it as the person at that machine. The lead stays the owner's typed yes at a terminal (binding in the channels spec); setting it from a surface is deferred, and is the owner's call if they want it.
6. **What a thread's row shows beyond its state** (D3's proposals). *Lean, under R13:* the failed and interrupted marks (data that exists, and something the owner must act on); a headline and a ⚠ Critical mark only if the look round finds room.
7. **Lane B sessions.** A session the MAWS app starts is no thread and can be in no channel (binding in the channels spec, because MAWS keeps its own record of those sessions). The owner works in MAWS too. *Lean:* first trace what MAWS does when it opens a stopped lane A thread (if it reopens it as lane B, the foreground round trip ends the thread, and that must change before Fleet View relies on it); then ask the owner whether MAWS-run sessions should be channel members, which reopens that binding rule.
8. **A foreground held in a terminal.** MAWS's on-screen rule sees MAWS's tabs only; a discussion in a terminal fills the inbox with messages the owner already read there. *Lean:* count as read a message whose session has a terminal attached when it is sent, if sminos can tell; otherwise accept it as a limit.
9. **Today's asks until the flip.** With the Overview retired, an `async_input` item needs a place (D6's table). *Lean:* a mark on the thread's row that opens the session; nothing more, since C7 retires them.
10. **Smaller items, each marked in the design:** D6's reading of R11; "Open a channel as tabs" (D2); spawning from an environment (D3).
11. **Where the sheet and the board open in fleet mode** (found while drawing). The sheet lives in a session's side column and the Tasks page beside the sidebar, and fleet mode has neither. Settled by R20: the sheet opens beside the channels, as a side column of fleet mode; the board takes the main area.
12. **Smaller gaps found while drawing.** A thread in two channels is shown in each, so the totals at the top must count it once. A stopped thread is drawn with the ✓ used for "done" and needs its own mark. The strip of live prompts shows one at a time ("1 of 2") when several sessions are stalled. A reply that is held has no next step but the foreground.
13. **Signing in with a key the passkey certifies** (D10). Settled by R29: the owner took the 30-day key.
14. **What clicking Fleet View in the app's sidebar does.** Settled by R30: fleet mode opens on the whole window.

## Parent-level acceptance

Each line observable, on Fleet Web unless it names the app, with the owner's Macs and phone. Final at the owner's approval.

1. With lane A threads of two projects on two machines in one channel, one thread in a second channel too, and one thread in no channel, Fleet View shows both channels with their threads (stopped ones included), their states, in-charge lines and summaries, and Unchanneled with the third; the thread in two channels shows in both; an ended thread shows nowhere.
2. A channel's environments, read on a machine with devcloud, list the machines its threads run on, its devcloud hosts with owner, age and cost (none for an adopted machine), and a machine pinned with no thread on it; unpinning it removes it, and `sminos channel show` on that machine agrees.
3. From the picker, a stopped lane A session in another project on another machine, found by searching its alias, project or works-on line, is added to a channel and shows there (pending until its machine states it); dropping it removes it without ending it; retiring a stopped thread ends it, and the row offers retire only for a stopped thread, saying why for a running one; a lane B session is listed and not offered; a refused act shows sminos's reason.
4. A message a background thread sends the owner shows unread under that thread and its channel; one sent while its session is on screen in the foreground does not; reading it in the MAWS app shows it read on Fleet Web.
5. A reply from Messages, pressed while the thread's machine is asleep or awake, to a stopped lane A thread on another machine wakes it and the thread answers; a reply to a thread its machine does not wake says it is held and why.
6. From a thread with open sheet questions, the sheet's own view opens at that session, and an answer sent there reaches it on another machine; from a thread with an open task, the Task Board's view opens at that task; a blocking task's mark is on the thread's row.
7. A permission prompt raised by a session shows in the strip and in no inbox, and answering it there unblocks the session.
8. The MAWS app has no Overview; every actionable kind of attention has the place D6's table gives it.
9. With a Mac asleep, Fleet Web shows its sessions, channels, tasks, questions and messages as of its last copy, with that time; an act pressed for it reads "Sent · waiting for ‹Mac›" and is applied when it wakes.
10. A browser that holds no passkey the org lists can read nothing of the store and press nothing, even with the owner's Access login, and its push subscription gets no store notice. Removing a device at a Mac signs out every browser that signed in with its passkey and refuses their presses. Another site cannot frame Fleet Web's pages, and a block of HTML from a task runs on the frame host, not on Fleet Web's origin.

## Relation to other units

Nothing in another unit's document is changed by this one. What would change, for each unit's writer to judge. Most of what R18 changed is now the hosted store's design, which lists, for each of the three composites, the entries it makes false (its last three sections).

- **The hosted store (MAWS):** Fleet Web reads its copy and acts by its presses. It consumes the store's Z2, Z4 and Z7, and owns its Z8 as V2 here. Fleet View adds the threads-and-channels kind on its engine (D12). The store's H6 words gate is the door a reply needs; its H10 is what the strip reads.
- **Question sheet (MAWS):** Fleet View leads to the sheet's own view and adds none (R14). On Fleet Web, the sheet's components draw from the store's copy (the store's H4 and H7). The notification's tag and address are V3 and V2, agreed with the sheet's holder. Until C7, today's asks keep their place (D6).
- **Task Board (this repository):** Fleet View leads to the board's own view (R14). On Fleet Web, the board's components draw from the store's copy (the store's H3 and H7), and the board's address (X4) becomes `<origin>/tasks` at the store's H9. In the app, Fleet View replaces the Tasks page and takes its place in the sidebar (R30): the board's components become fleet mode's Tasks place, and R18's mark moves from the Overview card to the thread's row in fleet mode. This retires the board's own page in the app at FV6, which the board's writer is told.
- **UX wave (MAWS):** U13's groups half (ticket 596, O-31's second half, O-42, O-24) is replaced by channels (R7) and its design round does not run. The items that name the Overview are amended when it is retired: U13's floating panel and ⌘0, U1's answering in place from the Overview (l4-approvals-10), U6's places, U7's waiting mark on the Overview button, UC-6's ⌘0.
- **sminos channels (closed):** read as it stands. This unit's sminos work: the owner's acts from a surface (Open question 5), and, if the owner wants it, lane B membership (Open question 7), which reopens a binding rule.

## Children

The cut follows the seams Fleet Web's design has: the site, the data the store does not carry yet, sminos's door, Fleet View's own drawing, the strip, and the app. The store's children (H0 to H10, MAWS) are not Fleet View's; they appear here only as edges.

### FV1: Fleet Web: the site, signing in, push, and tasks and questions on a phone (plan; MAWS, `apps/fleet-web/`)

- **Purpose:** the hosted site the owner opens on a phone: its host and its two Workers, pairing (the page, the code's check against the backing hub, and the approving Mac's refusal of a passkey already listed) and signing in, push, and its first two places, the Task Board and the question sheet, drawn by their own components from the store's copy.
- **Acceptance:** on the owner's phone, on staging and then production:
  - the browser is paired once at a Mac and signs in with Face ID;
  - Tasks shows every machine's open and closed tasks and Questions every session's open questions, a sleeping Mac's among them, with the time of its copy;
  - a done with a note, and an answer, pressed there read "Sent · waiting for ‹Mac›" and are applied when the Mac wakes;
  - a new blocking task and a new question each raise one notification, which opens its address;
  - pairing works with Fleet Web and the hub on different hosts, and a second approval of a passkey already listed is refused by the approving Mac;
  - with Access signed in and no Fleet Web session, no store route answers, and a push subscription registered that way, or at the hub's old origin, gets no store notice;
  - removing the device at a Mac signs out every browser that used its passkey, refuses their presses and stops their notifications;
  - a block of HTML in a task runs in the frame host, not on Fleet Web's origin, and another site cannot frame Fleet Web's pages;
  - a request to a member route from another site is refused, and one with no browser headers and no device signature is refused too.
- **Edges:** blocked-by H0 (the press and the certificate), H1 (the member routes Z4, and V1's hub half), H7 (the components take a store's host). It lands in two parts: the first (the site, pairing, signing in, push, the shell) needs H1 alone; the second (the two places) needs H7, H3 and H4, and its sitting a Mac running H2 and the sminos gates. External: the owner makes the two hosts and the Access application and runs the deploys. Blocks FV4, FV5 and the store's H9.
- **Contracts:** V1, V2, V3, V6; a consumer of Z2, Z4 and Z7.
- **Design inheritance:** D9, D10, D11 (binding where marked).
- **Required:** required.
- **Status:** not-dispatched; blocked-by H0, H1, H7.

### FV2: Threads and channels as a kind of the store (plan; MAWS, `src/endpoint/`, on H2's engine)

- **Purpose:** D12's kind on the machine: its reader through sminos, its records, when it syncs, and its acts handed to `sminos channel act`.
- **Acceptance:** with the store's scripted client against the hub's local runner and a real `mawsd`:
  - a machine's sessions, live and stopped, and its channels reach the hub, and a sleeping Mac's stay with their time;
  - a session that ends or turns private leaves the copy at the next sync;
  - a channel with members on two machines arrives as two records under one id;
  - after a session turns private, and for a session whose owners differ from its machine's, the bytes uploaded hold nothing of it, its channels' records included;
  - two machines with different copies of a channel, the stale one syncing last, do not bring back a thread the owner dropped;
  - each act of D12's table, pressed while the thread's machine is off, is applied once by its door when the machine returns, and a refused one carries sminos's words;
  - a press from a member without the act's standing, or whose standing changed while it waited, writes nothing on the machine;
  - the sync's cost is measured and stays under the bound FV2 states.
- **Edges:** blocked-by H2 (the engine); blocked-by FV3 for the acts (the reads need nothing of it). Blocks FV4.
- **Contracts:** V4; the store's Z6.
- **Design inheritance:** D12.
- **Required:** required.
- **Status:** not-dispatched; blocked-by H2.

### FV3: sminos takes the owner's channel acts (plan; doperpowers, `sminos/`)

- **Purpose:** the new fields D12's record needs in `channel show --json` (each lead's and pin's event, and which requests this machine wrote); and one keyed door, `sminos channel act`, that takes D12's acts as JSON lines from no session; applies each key once and remembers it longer than 30 days; and answers applied, pending (a request written and not yet carried out, with its id), or refused with sminos's words. A retire reaches only a stopped thread, and never a session MAWS runs ("MAWS runs it; close it in MAWS"). "Once" holds across an interrupted process; the effect itself is as durable as any sminos append, so a power loss in the instant after it can leave `applied` kept with no effect, which the owner sees and presses again. And the pin by the person at a machine.
- **Acceptance:** run with no session:
  - each act of D12's table is applied once under its key, and the same line again answers the first verdict;
  - a pin written under `<machine>/human` is honoured by every reader of the channel's log at this version or later, and an older sminos ignores it as today;
  - `channel show --json` gives, for the lead and for each pin, the event that holds it (writer, seq, time), and for each request whether this machine wrote it, so FV2 can merge one channel from several machines;
  - a create and an add, each interrupted after its effect and before its answer is kept, then delivered again, make one effect and answer as the first time (a `pending` that was never kept, and has settled since, answers as settled): the door keeps the key with the effect's ids durably;
  - a retire of a thread that owns a devcloud host is refused with sminos's reason;
  - a caller that is a session is refused, as `task act` refuses one.
- **Edges:** none; it can start at approval. Blocks FV2's acts. *Advisory:* it shares the keyed-door pattern with the words gate of the store's H6 (doperpowers #723), and one hand building both keeps them alike.
- **Contracts:** V4 (the door's lines and answers).
- **Design inheritance:** D12; "How a channel view would reach MAWS".
- **Required:** required.
- **Status:** landed (2026-12-04, PR #751, sminos 1.80.0).

### FV4: The fleet and the message inbox (plan; MAWS, `src/shared/fleet/` and `src/renderer/src/fleet/`, mounted in `apps/fleet-web/`)

- **Purpose:** what Fleet View draws itself, as one package with a host (V5): the channel list beside the open channel, a thread's row and summary, a channel's machines, the picker and the owner's acts, the message inbox with replies, and the leads to the sheet and the board. Its first step is drawn frames of all of it, put to the owner before anything is built (Open question 1).
- **Acceptance:** the owner approved the frames before the build; parent-level acceptance 1 to 6 hold on Fleet Web with a second Mac asleep; the package draws from fixtures with a host made for the test.
- **Edges:** blocked-by FV1 (the site), FV2 (threads and channels), H5 (messages) and H6's words gate (replies). Blocks FV5, FV6.
- **Contracts:** V2, V5; a consumer of V4, Z4 and Z7.
- **Design inheritance:** D2 to D5, D11, D12; R19 and R20.
- **Required:** required.
- **Status:** not-dispatched; blocked-by FV1, FV2.

### FV5: The live-prompt strip (brief; MAWS)

- **Purpose:** R11's strip on Fleet Web, reading the store's live prompts and answering each by a press; its subscription starts reading prompt notices, which land at the prompt's address (V2).
- **Acceptance:** parent-level acceptance 7 on Fleet Web: a prompt answered there unblocks its session.
- **Edges:** blocked-by H10, FV4.
- **Contracts:** V5.
- **Design inheritance:** D6.
- **Required:** required (R28: prompts become a kind of the store).
- **Status:** not-dispatched (deliberately late).

### FV6: The MAWS app's fleet mode (decomposing run at dispatch; MAWS, with ux-wave)

- **Purpose:** the app mounts the package as fleet mode, which owns the window (R4), at the Tasks row's place in the sidebar, and retires both the Overview and the Tasks page (R30). Its places are the channels, Tasks, Questions and Messages, as on Fleet Web. Tasks and Questions are drawn by the board's and the sheet's own components. Every kind of attention is placed as D6's table says.
- **Acceptance (coarse):** parent-level acceptance 8; the app has no Tasks page apart from fleet mode's Tasks place; the app's fleet mode shows another machine's threads, tasks, questions and messages from the store and its own machine's as today.
- **Edges:** blocked-by FV4, FV5 (the Overview's live prompts need the strip before the Overview goes) and the store's H8; after Fleet Web (R21).
- **Contracts:** V5.
- **Design inheritance:** D1, D6, D7.
- **Required:** required.
- **Status:** not-dispatched (deliberately late).

## Cross-Child Contracts

Contracts with the store's children are named V here and Z there; where one is the same contract, it says so.

- **V1 · Signing in.** The page asks the hub for a one-time challenge. It sends the certificate, the passkey's assertion over it, and the session key's signature over the challenge and Fleet Web's origin. The hub checks all three at the present time against the org state it holds and its `sites` list. It then sets a session cookie (HttpOnly, Secure, SameSite=Strict, host-only) that expires when the certificate does; the page writes its key before the cookie exists and, at each start, ends at the hub any session it holds no matching key for (a `401` naming another member's Access identity is not a sign-out: the page hides the store and says only that identity can end the session), and answers the device id the credential matched, which every press then names. Each press carries a key the page made for it alone. The hub checks the session on every member route beside Access, and ends it when the org state drops the device. The certificate's shape and its challenge are H0's (Z2). V1 is the browser's way in only: the MAWS app's way to the same routes is a request its device key signs, which H1 defines in Z4, and a missing browser header never selects it. *Owner:* FV1, with H1's plan writer; H1 builds the hub's half. *Binds:* FV1, H1.
- **V2 · Addresses** (the store's Z8, owned here). Under Fleet Web's origin, a machine named by its ref: `/tasks` (with `?machine=<ref>`) and `/machines/<ref>/tasks/<task id>`; `/machines/<ref>/s/<id>` (with `?q=<question id>`), where `<id>` is a storage session or its current keeper, resolved through the copy's keeper fields, and a former keeper once H4 copies them; `/messages` and `/machines/<ref>/messages/<session>`; `/machines/<ref>/prompts/<request id>` for a live prompt, once H10 and FV5 land. At H9, the sheet's registration names `<origin>/machines/<ref>`, to which sminos appends `/s/<session>` as it does today, and the board's (the Task Board's X4) names `<origin>/tasks`. Fleet Web's own places (`/`, `/channels/<id>`, `/questions`) are no one else's to name. *Consumers:* H1 (the push), H9, FV1, FV4.
- **V3 · The notification.** Fleet Web's service worker reads the store's push payload, whose shape is H1's (`StorePush` in its Z4), with a guard that refuses a key it does not know, as desk-web's does. The worker builds the tag: `task/<machine ref>/<task id>`; `question/<machine ref>/<storage session>` (read from the push's `record`, which H4 makes the storage session), never the keeper, so a move does not change it; and `message/<machine ref>/<session>`, so a thread's newer message replaces its older one. Every notice sets `renotify: true`: the hub pushes each notice once, so each push is a new one and should alert. Its `data.url` is the record's V2 address. A private session's notice is a count with its own rule: its tag is `private/<machine ref>`, its `data.url` is that machine's tasks or questions page, and nothing in it names a session, a record or a title (a tag is required wherever `renotify` is set). A subscription for store notices is registered only under a Fleet session and lists the kinds it reads (D11). *Owner:* FV1 for the worker, agreed with the sheet's holder on 2026-12-03; H1 for the payload.
- **V4 · The threads-and-channels kind.** D12's records, their fields and whose they are; the door's lines (`{v, key, act, channel, thread, session, machine, name}`; a retire's `session` is its bound, the thread's session as the page drew it, which FV2 sends and FV4's row presses with) and answers (applied, pending, refused with sminos's words), and also the door's own unkept refusal of a key reused with another line, no answer at all (the door busy or failing), and `sminos channel act --set`, by which a machine tells a sminos with no door; FV3's execution document fixes their shapes. A kind under the store's Z6. *Owners:* FV3 for the door's lines and answers, FV2 for the records. *Binds:* FV2, FV3, FV4.
- **V5 · The fleet package's host.** What `src/renderer/src/fleet/` asks of a host: the copy's sessions, channels and messages; the sheet's and the board's views to lead to; a press and its fate; the read mark; and, in the app only, opening a session in the foreground. *Owner:* FV4. *Consumers:* Fleet Web, FV5, FV6.
- **V6 · What Fleet Web's origin may run.** D9's last point. *Owner:* FV1. *Binds:* every change to Fleet Web's page, FV4's and FV5's included **[binding]**.

## Ordering & Dependency Map

    the store:  H0 ──> H1, H2 ──> H3, H4, H5;  H7 after B7;  H6 (sminos) ──> H3, H4, H5;  H10 late
    FV3 (sminos door) ── starts at approval ─────────────────┐
    H0 + H1 + H7 ──> FV1 (site, sign-in, push, tasks, questions)   [real data with H3, H4]
    H2 + FV3 ──────> FV2 (threads and channels) ───────────────┐
    FV1 + FV2 + H5 + H6's words gate ──> FV4 (fleet, inbox) ──> FV6 (app; after H8)
    FV4 + H10 ──> FV5 (strip) ──> FV6

FV3 needs nothing and starts first. FV1 starts once H0's shapes and H1's routes exist, and shows real tasks and questions once H3 and H4 land. FV4 comes last on Fleet Web, because it needs the threads, the messages and the replies. FV6 waits for the app's own reading of the store (H8), as R21 orders.

*Weighed and lost:* the site and the fleet as one child. The site is the security surface and wants a high review on its own, and the owner's first use, tasks and questions on a phone, would wait for the threads kind and messages it does not need.

## Verification

- **This revision:** one adversarial review of the design and the cut together, by `doperpowers:adversarial-reviewer`. Each plan child's execution document gets its own buildability review.
- **Branches,** through doperpowers:review-code: *high* for FV1 (signing in, and what the page may run, decide who can instruct the owner's agents); *high* for FV3 too (its once-only path decides whether an act happens twice); *medium* for FV2, FV4 and FV5; FV6 at the rung its cut names.
- **The owner's:** the frames before FV4 builds; a real phone for pairing, signing in, push and acting before the store's H9.
- **Recomposition:** parent-level acceptance 1 to 10 as written, on the owner's Macs and phone.

## Risks & Mitigations

- **Code Fleet Web serves can press as the owner** (R25). V6, and FV1's high review.
- **iOS gives push only to a home-screen web app, and Safari deletes storage after seven days otherwise.** Fleet Web installs to the home screen before it asks to notify; a wiped browser signs in again with its passkey (D10).
- **The threads kind reads slowly and often.** FV2 measures it and bounds it.
- **Fleet Web waits on another holder's children** (H0, H1, H7, then H3 to H5). FV1 builds against H1's local runner, and FV3 runs at once.
- **A passkey two devices list certifies nothing.** Pairing refuses a passkey any device in the org already lists (D10).

## Deferred / Out of Scope

**Deferred (may return):** sminos's plain-words search on Fleet Web (D12); spawning a thread from an environment (D3); "open a channel as tabs", the app's (D2); setting the lead from a surface (Open question 5); lane B sessions as channel members (Open question 7).

**Out of scope:** the hosted store, which is its own design's; drawing questions and tasks, which their units' views do (R14); a foreground chat on Fleet Web (Open question 4).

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
- **2026-12-03. Messages are read from the store, not from each machine** (R21, R22, the store design). This replaces the entry of 2026-11-28 above: the hub now keeps a copy of each machine's messages, so Fleet Web shows a sleeping Mac's messages too.
- **2026-12-03. Fleet Web on its own host, not desk-web's origin** (D9). This writer's lean until the store's section 8 routed each notification by subscription, which removed the one reason for sharing desk-web's origin (two pushes per ask). *Rejected:* desk-web's origin, which carries frozen code and an old service worker.
- **2026-12-03. A press of Fleet Web's is signed by a key the paired passkey certifies at sign-in** (D10; a refinement of the owner's F1, which the owner then took, R29). *Rejected:* the paired key alone, which a browser loses when Safari wipes its storage, and then only a Mac can pair it again.
- **2026-12-03. Fleet Web's browsers are listed as `web-cards`** (D10). *Rejected:* a new `web` class, which every older reader of the org state would refuse whole.
- **2026-12-03. Threads and channels are a kind of the store, Fleet View's** (D12). *Rejected:* the hub reading the project logs (no log for an unrelayed project, and sminos's rules copied into the hub); asking each live Mac from the page (nothing of a sleeping one).
- **2026-12-03. The owner's channel acts are presses to one machine's sminos door** (D12). *Rejected:* new remote operations for retire and create, which the grounding found missing; a press sent to the right machine does the same with no new RPC.
- **2026-12-03. The independent review, folded** (twelve findings, all taken). What each changed: a channel's record no longer carries members, so it cannot leak a private thread or one with other owners, and membership comes only from each thread's own machine, so a stale copy cannot bring back a dropped thread (D12); each channel act names the standing it needs, checked at the machine (D12); acceptance 10 now says what the certified key really guarantees, that removing a device signs out every browser that used its passkey (D10); the MAWS app gets its own signed way into the member routes, and a missing browser header never selects it (D9, V1); a store-notice subscription only under a Fleet session, by kind as places exist (D11, V3); a channel act interrupted mid-apply makes one effect (FV3); Fleet Web's pages refuse to be framed (D9); pairing checks its code against the backing hub, and the approving Mac refuses a passkey already listed (D10, FV1); the Overview waits for the strip, and prompts get an address (FV6, V2); a private notice gets a tag of its own, since `renotify` needs one (V3); acceptance 3 searches by text, since model search is deferred.
- **2026-12-03. FV3's execution document** (`docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md`). Its writer's decisions, taken: an act that is cut off halfway is made safe by writing the key with the ids its effect will carry before the effect, not by deriving ids from the key (a retire carries no id of the door's, and a key sent again with another line must be refused first); one lock per door for the whole call; every refusal sminos makes is kept as the key's answer, and only what the door itself could not do is no answer; keys kept 45 days, pruned by the door; a line names threads, channels and machines by id; the lines and answers published as a small set, `sminos/types/channel-act/`; the person's pin is a second form of `channel-env` that older readers skip, and a terminal with no session can now pin; the ledger, lock and retry loop live in one module shared with H6's words gate. The writer's six corrections to this document are taken. The CH design's binding C2 is changed by the person's pin, within its stated reason (older readers meet the shapes) and on R29. And FV3 gains the `channel show --json` fields D12's record needs, which no child had listed. *Rejected:* FV2 merging on what the reader gives today, which has no event to compare.
- **2026-12-03. FV3's buildability review, folded into its plan** (eight findings, all taken). Each delivery first looks for its own effect and answers from what that effect left, never by judging again; a lookup counts as negative only when it is whole and nothing moved while it read; a retire carries the session the owner was shown, so a refilled seat is never ended by an old press; and one creation lock guards a channel's name, a terminal's create included. Accepted residue: a `pending` that was never kept and has settled since answers as settled; nobody was ever told the lost answer, and the settled one matches the copy.
- **2026-12-03. From Fleet Web, retire reaches only a stopped thread** (this writer's, after FV3's second review). A press can wait for days and must not end work a session has begun since; and with no process to stop, the door never stops one, which removed the hardest of the review's findings. *Rejected:* retiring a running thread through a stop bound to the turn the end saw, which the review showed could stop the wrong job or answer applied when the stop failed.
- **2026-12-04. FV2's record serves MAWS's Peers panel too** (agreed with its spec's writer, MAWS `docs/doperpowers/specs/2026-12-04-peer-sessions-design.md` §11). The record carries the spawn edge and its lineage under sminos's names, and the spawner is nulled where its audience does not contain the session's. Both features read one listing run, which Peers' spine service owns. *Rejected:* each feature running `sminos list` itself on the same Mac.
- **2026-12-04. FV1's execution document, and what it changed here** (two reviews, fourteen findings, all but one taken; the one, a hub deploy racing a site's addition, accepted because the site's own Access check makes it cost availability, not exposure). The site forwards a fixed list of routes, not `/api/`; scripts run only from the build's paths; Access destinations are added and withdrawn by their own lifecycle; the passkey rule lives with the writers only; the page reconciles its key with the hub's session at each start; install comes before pairing; and FV1 lands in two parts. Taken from the plan's proposals, with the advice of the hub's holder, CI-opt, ux-wave and the Task Board's holder.
- **2026-12-03. The cut** (FV1 to FV6). Fleet Web's site, sign-in and first two places are one child, and the fleet and inbox another, so the owner's first use, tasks and questions on a phone, does not wait for the threads kind and messages. *Rejected:* the site and the fleet as one child.

## Tracking Map

**Approved by the owner on 2026-12-03 (R29).** The approved baseline is doperpowers `237713c19`, which this record follows; each child's ticket cites the spec at that commit.

| child | artifact | status |
|---|---|---|
| FV1 site, sign-in, push, tasks and questions | MAWS #1016; execution document `docs/doperpowers/plans/2026-12-04-fleet-view-fv1-fleet-web.md` on MAWS branch `fleet-web-fv1`, reviewed twice | not-dispatched; H0 landed; its first part waits for H1 on master, its second for H7, H3, H4 |
| FV2 threads and channels as a kind | MAWS #1017; its execution document in MAWS, at dispatch | not-dispatched; blocked-by H2 (FV3 landed) |
| FV3 sminos's channel-act door | doperpowers #730 (closed); execution document `docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md` and its report beside it, whose Outcomes section is the retrospective | landed 2026-12-04: PR #751, sminos 1.80.0; task reviews clean, branch review at high (17 findings: 14 fixed, 2 in TECH-DEBT, 1 settled by a spec correction) |
| FV4 the fleet and the inbox | MAWS #1018; its execution document in MAWS, after the owner's frames | not-dispatched; blocked-by FV1, FV2, H5, H6 |
| FV5 the live-prompt strip | MAWS #1019; its ledger in MAWS | not-dispatched (deliberately late); blocked-by H10, FV4 |
| FV6 the app's fleet mode | MAWS #1020; its own cut, at dispatch | not-dispatched (deliberately late); blocked-by FV4, FV5, H8 |

## Outcomes & Retrospective

Not yet: the unit has not started.
