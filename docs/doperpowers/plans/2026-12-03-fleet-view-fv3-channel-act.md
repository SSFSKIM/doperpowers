# Fleet View, FV3 — sminos takes the owner's channel acts: execution (2026-12-03)

> **Composite:** `docs/doperpowers/specs/2026-11-28-fleet-view-design.md`, child **FV3**. **Parent pin:** `origin/main` at `2a55ec637` (the composite approved by the owner, R29, with every entry of this document's "For the composite's writer" folded in; re-pinned from `b5401558b` at the start of execution and again after M2). The child's section in the composite ("### FV3: …") is its spec: purpose, acceptance, edges. Its design is D12 ("Threads and channels: a kind of the store, and the owner's acts", with the table of acts and the two binding paragraphs under it) and the contract V4; "How a channel view would reach MAWS" under "What exists" is its grounding. This document carries the constraints, the decisions the composite left to this child, the interfaces and the milestones, and nothing of the design. Ticket: doperpowers #730.
>
> **Written against:** this repository's `main` at `b5401558b` (sminos 1.77.1). MAWS `master` at `04a71b061`, read only for how it runs `sminos task act` (`src/services/task-board/service.ts`, `cli.ts`) and to confirm that nothing in it reads a `channel-env` event.
>
> **Read before M1:** the composite's Terms, D4, D12, FV3 and V4; `sminos/CLAUDE.md` and `sminos/skills/sminos/scripts/CLAUDE.md`; the module docstring of `sminos_channels.py` and its `place`, `_create`, `env`, `is_env`, `_by_hand`, `is_lead`, `lead`, `requests_of`, `judge` and `carry_due`; `sminos_tasks.py`'s module docstring, `check_line`, `read_lines`, `apply_line`, `cmd_act` and `refuse_session`, which is the door this one is modelled on; the channels designs' rules for the events (`docs/doperpowers/specs/2026-11-21-sminos-channels-ch-design.md`, C2 and Y2). The hosted store's design is MAWS's `docs/doperpowers/specs/2026-12-03-hosted-store-design.md`; its section 4 ("The road", "Once") and section 5 say how a press reaches a door and why a key is remembered for more than 30 days.

After this child, the owner's channel acts can arrive from a surface that is no terminal. A machine's endpoint hands sminos one JSON line an act (add a thread to a channel, drop one, pin or unpin a machine, retire a thread, make a channel), and sminos carries it out as the person at that machine, once, however often the line is delivered: the same line again is answered with what the first one was answered, and a line whose first delivery died after its effect makes no second effect. And the person at a machine can pin a machine to a channel, from a terminal or through the door, where today only a member's session can. So that FV2 can join what several machines say of one channel, `sminos channel show --json` also says which event the lead and each pin came from, and which requests its own machine wrote.

How to see it: with no session variable set, `sminos channel act` reads lines on standard input and prints one verdict a line; run twice with the same line, it prints the same verdict twice and `sminos channel show` shows one effect. Concrete Steps has the commands. What closes the child is its acceptance in the composite, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-03) This document written against the composite at `b5401558b` and the code there.
- [x] (2026-12-03) The document's buildability review: eight findings, six of them faults of the once-only path that a second delivery would have met, all taken. What moved: an apply looks for its own effect before any check of today's state and answers from what the effect left, never by judging again (K9); a lookup is negative only when its input held still and its authorship could be read (K10); a retire names the session the owner was shown and its end carries the key's id in the thread's journal (§1, M3); a create keeps the stream its plan chose and guards its name at the registration (M3); the launcher suite's pin case (M1).
- [x] (2026-12-03) The composite's writer ruled on "For the composite's writer": the reader's new fields are this child's, in M1 (§8, A6); the composite takes entries 1 to 5 as proposed.
- [x] (2026-12-03) A re-check of that fold, and the composite's writer's rulings on it, folded: from the door a retire acts only on a thread no process runs, so the door stops nothing (K11); the end's project is kept in the intent and the transition bound to it; the keyed retire tells its own entry from an end that already stood, under the verb's locks; K10 is one principle for every negative read; one limit is accepted and named ("Limits accepted"). The document is not reviewed again: the milestones' reviews and the branch's take over.
- [x] (2026-12-03 21:40Z) M1 — the person's pin: written under `<machine>/human`, honoured by every reader at this version, skipped by an older one; and `channel show --json`'s `lead_event`, `pins` and `requests[].mine`. Reviewed clean after two fix rounds, which made the keyed lookup read from disk, answer a match before weighing an unread file, and count a listed file it cannot open as unread; and made a refusal under the writer's lock leave no file behind.
- [x] (2026-12-04 03:10Z) M2 — the ledger, the door, and the acts whose effect is one event: add, remove, pin, unpin; the published set. Reviewed clean after three fix rounds, which made every negative read strict and uncached (the thread's own events, every registration, the request logs, the thread record) and made the door's first call work on a machine with no state root.
- [x] (2026-12-04 08:40Z) M3 — create and retire through the door; the acceptance. Reviewed clean after three fix rounds: the keyed retire looks for a process once, under the wake lock, and records none; recovery finishes only the key's own entry and proves it finished; create's emptiness and retire's project are read strictly, with the ordinary readers' own scan and fold (an `unread` list added to them, their behaviour unchanged without it), so an unreadable file or a registry that is no mapping is no answer.
- [x] (2026-12-04 14:30Z) The branch's review (doperpowers:review-code, high): thirteen findings, then four on the re-review of their fixes; fourteen fixed, two recorded in TECH-DEBT, one a reconciliation of K10 and M3 with the end's lookup as built. Stopped by the design owner's rule: after one re-review, a finding whose worst outcome is no answer or a visible refusal in a deliberately broken home is recorded, not fixed; one that makes a second effect, ends a running thread or keeps `applied` for a wrong effect is fixed.
- [ ] The merge (the dispatching session's).

## Words this document adds

- **The door**: `sminos channel act`, in `sminos/skills/sminos/scripts/sminos_channel_act.py`. **A line** is one JSON object on its standard input, one act of the owner's. **A verdict** is the one JSON object the door prints for a line.
- **A key**: the UUID a line carries, made by the surface for that one act. The door applies a key once.
- **The ledger**: the file in which a door keeps each key with its line's digest, its intent and its verdict (`$SMINOS_HOME/doors/<door>/ledger.json`), in `sminos_doors.py`, which the words gate of the store's H6 (doperpowers #723) will use too.
- **An intent**: what the ledger holds of a key before its effect is made: the ids the effect will carry and what the plan settled, so that a second run finds the first run's effect and makes no other.
- **A bound**: the store's word (its section 4) for what the owner was shown when they pressed; a press whose bound no longer holds is refused. A retire's bound is the thread's session.
- **The person at a machine**: sminos run with `CLAUDE_CODE_SESSION_ID` unset. It writes under `<machine>/human` (`sminos.writer_id()`), the writer `is_lead` honours for a lead.
- **A person's pin**: a `channel-env` event written under that writer, with no `thread` (§6).

## Verification

- **This document:** one buildability review by `doperpowers:adversarial-reviewer` before M1 starts.
- **Each milestone:** the task review of doperpowers:subagent-driven-execution.
- **The branch:** doperpowers:review-code at *high*, by the composite's writer's word when the document's review closed; the composite's Verification says medium.
- **How it lands:** one pull request from `fv3-channel-act` to `main`, verified by `ci-gate` on its head. FV2's acts (MAWS #1017) wait for the sminos version it ships in; nothing in MAWS changes here.

## Constraints on every milestone

- **Binding, from the composite.** D12: each act goes to one machine and through one keyed door, which writes as `<machine>/human`; the member's standing is checked by the machine's endpoint before the door (the store's section 5), never by sminos. V4: a line's fields are `v`, `key`, `act`, `channel`, `thread`, `machine` and `name`, and one this child adds, `session`, a retire's bound ("For the composite's writer", 7); an answer is applied, pending or refused with sminos's words.
- **Binding, from the channels designs.** The lead stays the owner's typed yes at a terminal: the door takes no `lead` act, and nothing here changes `lead`, which events `is_lead` honours, or what `lead_of` answers; M1 only reports the event `lead_of` already reads. Membership has one writer: the door adds and drops a thread by a request its machine carries out and states, exactly as `channel add` does, and never writes a statement itself. "Who may ask" is unchanged: a request under `<machine>/human` is honoured by `judge` as it is today. The pool still constrains nothing and chooses nothing. A release must be safe beside an older copy on the same machine and in the same org (the parent design's D7).
- **The door refuses a session and nothing else of its caller.** `CLAUDE_CODE_SESSION_ID` set is the only test, as at `sminos task act`. No member, device or signature reaches sminos.
- **Standard output is the contract.** The door prints verdict lines and nothing else on standard output; everything a verb it calls prints is caught and becomes the verdict's `words` or goes to standard error.
- **Version.** sminos is bumped once on the branch, to 1.78.0, with `scripts/bump-version.sh --plugin sminos 1.78.0` in the first commit that changes a shipped file; if `main` has taken the number by the merge, bump again. Main took 1.78.0 and 1.78.1 during M2: main was merged into the branch after M2 (`e64ea9cb7`) and sminos bumped to 1.79.0; main reached 1.79.0 too, so after M3 main was merged again and sminos bumped to 1.80.0; bump again at the PR if main moves past it. `scripts/bump-version.sh --since origin/main` checks it.
- **Tests** are hermetic and live under `sminos/tests/`; a new file is added to `run-sminos-tests.sh` in the part named in its milestone, or no gate runs it. Verify a commit with `ci-gate`; run one focused test file while iterating, not the gates.
- **House rules that bite here** (`sminos/CLAUDE.md`, the scripts' `CLAUDE.md`): an id or a name read from a line is checked with `fullmatch`; a new store goes in a directory of its own under `$SMINOS_HOME` (the comment in `record_files`), which older copies never read; `sminos help` is `sminos.py`'s module docstring, read by sessions, so a verb's line there states the interface and no more.
- **Not touched by any milestone:** MAWS; the `task` plugin; `sminos_tasks.py` and its door; the daemon, the uplink and the RPCs; `sminos_threads.py` but for the one parameter of `begin` §5 names, and nothing of what the journal does; the lead's verb and its rule.

## Decisions settled at authoring

Each is the child's own; the composite leaves "the sminos details" to FV3 (D12).

**K1. The tie between a key and its effect is an intent, written before the effect.** Before a line's effect is made, the ledger holds the key with the ids the effect will carry (a request's id, a new channel's id, a pin event's id, the id of the journal entry that ends a thread), made durable first. The effect is then made under those ids, by code that looks for an effect already carrying them and makes none where it finds one. A second delivery of a line whose key has an intent and no verdict runs that same code with the same ids. So "the effect happened and the answer was lost" and "nothing happened yet" are one path, and neither can make a second effect. The guarantee is against an interrupted process. The ledger's writes are synced, its directories into their parents included; the effect is written by sminos's own appends, which are not synced, and is as durable as any of them ("Limits accepted").

*Why not ids derived from the key* (a request id that is a hash of the key, with no intent): a key sent again with another line must be refused before a second effect, which the ledger's digest does and a derived id does not; an intent holds more than ids (a retire's bound, the stream a create chose for its first member), which no hash carries; and a request's id is copied into its target's project log, whose readers may be more than the request's, so sminos carries nothing there but a random value (`is_request`'s docstring), and a hash of a key the hub holds is not one. One mechanism for every act is also what the words gate needs, whose effect is a message.

**K2. A key's states and the door's transitions.** A key is absent, begun (an entry with a digest and maybe an intent, no verdict) or answered (an entry with a verdict). For each line, in the call's order, under the door's lock (K3):

| the key's entry | the line's digest | the door | leaves |
|---|---|---|---|
| none | — | plans the act (reads, the verb's own refusals, the ids minted). A refusal at the plan is kept as the verdict in one write. Otherwise the entry is written with the intent and made durable, the act is applied, and the verdict is kept | answered |
| begun | the same | applies the act again with the stored intent: no plan, no new id | answered |
| begun | another | prints `refused` (`key-reused`), kept nowhere | begun |
| answered | the same | prints the kept verdict; reads and writes nothing else | answered |
| answered | another | prints `refused` (`key-reused`), kept nowhere | answered |

The effect is linearized at its own write (the request's append under its writer's lock, the registration, the pin's append, the write of the thread record that begins its end), each found again by the intent (K9). The answer is linearized at the ledger's replace that stores the verdict. A process that dies anywhere leaves the key absent or begun, and the next delivery continues from there. "The first verdict" is the first one kept: a refusal that was decided and never kept was never answered, and the next delivery decides afresh.

**K3. One lock a door, held for a whole call.** `$SMINOS_HOME/doors/<door>/.lock`, an exclusive flock taken before the first line and let go after the last verdict, waited for 10 seconds, the file never unlinked. A machine that timed out on a door and tries again can therefore not run beside the first call. It is the outermost lock: the door takes it before any other lock of sminos's, and nothing that holds another lock calls the door. Acts on one machine are the owner's and few, so one lock for all keys costs nothing.

**K4. What is a verdict and what is no answer.** Everything sminos decides about an act is a verdict and is kept: applied, pending, and every refusal a verb makes (an unknown channel, a thread that is no thread, a log this machine does not carry, an endpoint that does not serve channels, a devcloud host). The owner who wants to try again after a refusal presses again, under a new key. No answer, with nothing kept and the key left as it was, is for what the door itself could not do: its lock busy (exit 75), its ledger unreadable or of a newer version (exit 1), an act whose own effect it cannot prove present or absent (K10), an end it found and could not finish, or an unexpected failure while applying (exit 1; the lines before it stay answered, the ones after it are not started). A ledger that is there and cannot be read is never read as empty: that would apply every key again.

**K5. A key is remembered for 45 days.** `KEPT = 45 * 86400` from the entry's first write. A machine refuses a press signed more than 30 days ago (the store's section 5), and an entry is written after its press was signed, so 30 days would do; the rest is for a clock that is wrong. The door prunes its own ledger, under its lock, at most once a day (the ledger's `pruned` stamp): entries older than `KEPT`, begun ones included. No daemon duty: a door that is never called grows no ledger.

**K6. A line names things by id.** `thread` is a thread id as `list --json` gives it in a row's `thread`, never an alias or a session id; `channel` is a channel id; `machine` is a machine's name as the org's directory lists it; `name` is a new channel's name; `session`, a retire's bound, is a session id. A press can wait for days, and an alias can come to name another thread meanwhile. The door resolves a thread id through the thread records (`sminos_threads.get`) for a thread of this machine, and through the rows this machine reads (`_row_of`) for one of another, never through `find_target`, which does not resolve the id of a thread its human opened.

**K7. No lookup that applies nothing, and no pressed time.** As at the task door, running the door is the lookup (the store's section 4, the road's second step). A line carries no time: V4 lists none, and an event's time is when its machine wrote it.

**K8. The published set.** V4's lines and verdicts are published as `sminos/types/channel-act/` (§7), written by hand from this document by a generator and held by a test, as the Task Board's set is, but small: two schemas and examples, no fixtures of whole homes. FV2 builds in another repository against a door it cannot read, and the repository's way of fixing such a contract is a published set. `sminos channel act --set` says the set's version without reading a line, so a machine can tell a sminos with no door (argparse's exit 2) from a door that refused its lines.

**K9. An apply looks for its own effect first, and answers from what the effect left.** Every apply, on a first delivery and on a second alike, begins by looking for an effect that carries its intent's id. Only a proven absence (K10) goes on to the verb's checks of the world as it is now: the capability, the carried log, the org's directory, whether the thread is still a thread, the name, the bound. A machine can be offline for days between two deliveries, and a check of today's state made first would refuse an act that was applied (a pin whose machine has since left the directory, an add whose thread has since ended).

The verdict is then read from what the effect left, by one function a kind of effect that both deliveries use, and never by deciding the act again:

| act | the intent | the effect carries | looked for in | the verdict, read from |
|---|---|---|---|---|
| `add`, `remove` | `request` | the `channel-request`'s `id` | the channel's ordered input (its log and this machine's queue) | the statement that answers that channel and id, wherever sminos reads one (the thread's open entry, its own events, the index `answer_of` reads): `applied`, or `refused` with the statement's reason. With no statement: `refused` once the request has expired by its own `ts` (`WORDS["expired"]`), else `pending` |
| `pin`, `unpin` | `event` | the `channel-env`'s `id` | every event of the channel's log, not only the pin that holds now | `applied` |
| `create` | `channel`, `request`, and the first member's stream, `writer` and `audience` | the registration under that id; the request as `add`'s | this machine's registrations; then as `add`, in that channel | as `add`, with the channel |
| `retire` | `end`, `session`, `project` | the journal entry of the end has `end` as its id, and the `retired` event carries it in `op`, as every journaled event carries its entry's | the thread record's open entry; then the intent's project's whole log, read strictly (K10), for a `retired` whose `op` it is (`_holds` reads tolerantly, so the door does not use it) | `applied`, once that entry is finished (M3) |

`judge` is not such a function: it answers what would happen to a request carried now, and for one that was carried it says `ignored`, `expired` once seven days have passed, or `not-here` once the thread has moved on, whatever the first carrying wrote. So the door maps no Outcome to a verdict. On a first delivery `place` carries a request for a thread of this machine as it does today; the verdict is read after that, by the table. On a second delivery the door carries nothing: a request it finds unanswered is the machine's own pass's to carry, and the answer is `pending`.

A verdict that is kept never changes: a `pending` that was answered stays `pending` when its request settles, and the page reads the request's later state from the copy, by its id. One case can answer more than a lost first observation: a first call that saw `pending` and died before keeping it, whose request was settled before the line came again, answers what the statement says. Nothing on disk tells a statement the door's own carrying wrote from one the machine's pass wrote a moment later, the parent's acceptance (A3) requires the first to be answered `applied`, and the lost `pending` was answered to no one.

**K10. A negative read is believed only when it is whole.** Every "there is none" that authorizes an effect or a verdict is concluded only from a read that could have seen one. A file that is there and cannot be read is never read as absent, and where the door cannot tell, the apply (or the plan) raises `Unanswered`: nothing is written, nothing is kept, and the key stays as it was. A second effect cannot be taken back, a wrong refusal is kept for good, and a line that is not answered is delivered again. The reads this binds, each with the tolerant reader it must not use as it stands:

- *A request of the intent's id.* `requests_of` gives the signature of the files it read; the uplink releases a queued append into the log under no lock of the door's, and a request that moves between the read of the log and the read of the queue is in neither. A read that finds none is believed only if `input_signature` still equals the signature it returned; otherwise it is read again, three times in all, as `carry_out` does. A request of the id is this key's when this machine appended it (`appended_here`: it is queued, or its append receipt names it). A request of the id that `appended_here` does not confirm is no answer, never "none": its receipt may be unreadable, and either way the id is taken, so writing under it again would break K1. No strict receipt reader is needed.
- *The statement that answers a request* (K9's fate). `_answer_of_record` answers None for a record or an own-events file it cannot read, and `_answer_index` keeps no word of what it could not read. "No statement" is concluded only where the thread's record, where it is this machine's, and every log the statement could be in were read.
- *A pin's event.* The channel's log read whole, every writer's file.
- *An end.* The thread's record (`sminos_threads.unreadable` tells one that is there and does not load from none) and the intent's project's whole log, every writer's file, read strictly: a `retired` of the key's `op` is looked for in all of them, since a rename or an audience stream can put the session's own events under more than one writer. An unreadable writer's file of that project, the session's or a peer's, therefore holds a door retire in it unanswered until it is mended, as an unreadable registration does for a thread's project.
- *Every log known here.* `known_projects` leaves out a project whose `project.json` cannot be read or names no project, and lists an unreadable directory as empty; the strict enumeration is `sminos_channels.known_logs_strictly()`, which answers `(logs, unread)`, every registration read from disk: any entry of `unread` makes a negative no answer.
- *A channel's emptiness, a thread's project.* `_memberless` and `held_channels` skip a record they cannot read, and `last_project` and `membership_here` skip an unreadable registration or log: the door's create reads membership with `held_strictly()` (`_memberless(strict=True)`), and its retire the session's project with `membership_in_effect_strictly` and `last_project_strictly`, at the plan and again under the verb's locks. Any unread file anywhere makes the conclusion no answer, since the newest membership may be in it; an unreadable registration therefore holds a human-opened thread's door retire unanswered until it is mended.
- *A process, a lane, a seat's project, the welcome, the org's directory.* From the branch review: the keyed retire's look for a process is `running_elsewhere(session, None, whole=True)`, at the plan and under the wake lock, where an unreadable engine record, or one naming the session and no `pid`, is no answer; the lane is read strictly at both; a seat's project is `seat_project_strictly`, read fresh under the locks, with `sminos.reads_whole()` carrying out of the resolution walk every `.smns` and transcript it met and could not read, and a folder the privacy guard bars is no answer before anything in it is looked at; the capability is read strictly on the door's paths; the keyed `env` reads the org's directory with `sminos.org_strictly`. A missing welcome or org file stays a real negative.
- *A thread, a channel, a name.* "This id names no thread of this machine", "this machine does not know that channel" and "no log known here answers to that name" are each concluded only from records and registrations that were all read. `sminos.registration` and `_registration_at` read a `project.json` they cannot read as none, and `known_logs` leaves its log out: taken as they stand, an unreadable registration would let a create register over it, or register a second id under its name.

`channel show` and its readers (`requests_shown`, `requests_of(whole=False)`, `_answer_index`) stay as tolerant as they are: they print what they could read and authorize nothing.

**K11. From the door, a retire acts only on a thread no process runs.** A thread whose session a process holds (busy, idle or waiting) is refused: it is running now, and it is retired at its machine, or once it has stopped. A press can wait for days, and a days-old press must not end work a session has begun since. And the door then stops nothing, on a first delivery or a second: there is no stop to bind to the right process (the harness can list several rows for one session, and a replay would have to find the one the end saw), and no end that stands with its stop failed. The keyed path ends the thread (its record, its `retired`, the settlement of what was held for it) and makes no stop. A process that starts after the end saw none returns the thread, by the rule sminos already has (`sminos_threads.returns`).

A lane B session (one MAWS runs) is refused whatever its state, in words that say MAWS runs it and to close it in MAWS. Today a lane B session ends with its process, so the door meets none; under doperpowers #711 (in flight) a lane B session MAWS releases for memory stays a stopped member, reason `released`, so MAWS can restart it, and the door must not end it. It is detected as `channel add` detects one (`records.lane_of(records.read(session)) == "B"`, `_local`).

## Interfaces and Dependencies

### §1 · A line

One JSON object a line of standard input, UTF-8, blank lines skipped, 1 to 50 lines a call. Every line is checked before any is applied; one bad line refuses the call (exit 2) with nothing applied and no key kept. A line has exactly the fields of its act:

| `act` | fields | what it asks |
|---|---|---|
| `add` | `v`, `key`, `act`, `channel`, `thread` | the thread placed in the channel |
| `remove` | `v`, `key`, `act`, `channel`, `thread` | the thread out of it; nothing is retired |
| `pin` | `v`, `key`, `act`, `channel`, `machine` | the machine added to the channel's pool by hand |
| `unpin` | `v`, `key`, `act`, `channel`, `machine` | no longer in the pool by hand |
| `retire` | `v`, `key`, `act`, `thread`, `session` | the thread ended, as `sminos retire` ends it (no purge, no `--owner-unknown`), only while `session` is its current session and no process runs it (K11) |
| `create` | `v`, `key`, `act`, `name`, `thread` | a channel of that name, the thread its first member |

`v` is the integer 1. `key` is a lower-case UUID, as the task door's. `channel` matches `sminos.CHANNEL_ID_RE`, `thread` and `session` `sminos.UUID_RE`, `machine` `sminos.NOTICE_MACHINE_RE`, each whole. `session` is a retire's bound: the thread's current session as the owner was shown it (a row's `session` in `list --json`). A seat that was refilled, a thread that went on in another session, has another, and the press loses. `name` is a string of 1 to 64 characters; whether it is a channel's name is the verb's to refuse (`valid_name`), as a verdict. A boolean is no integer. A line's digest is the SHA-256 of its canonical JSON, as `sminos_tasks.digest`.

### §2 · A verdict, and the door's exits

One compact JSON object a line, its keys in this order: `v`, `key`, `act`, `verdict`, `channel`, `request`, `reason`, `words`.

| `verdict` | further fields | when |
|---|---|---|
| `applied` | `words`; `channel` for every act but `retire` (for `create`, the id made or brought back); `request` where the act wrote a request | K9's table: a statement answers the request with `applied`; the pin's event is in the log; the key's end is recorded and its entry finished |
| `pending` | `channel`, `request`, `words` | the request is written, has not expired, and no statement answers it: its thread runs on another machine, or this machine has not carried it yet. What becomes of it is in `channel show --json`'s `requests`, under the same `id` |
| `refused` | `words`; `reason` only for `key-reused`, the door's own, which is not kept | sminos refused the act |

`words` is what sminos says of the act, in its own words and with no label before them: for a request, the target's line as `channel add` prints it after the label ("in maws", "already in maws", "asked; pending on mini: …", "refused: its machine does not let you message it"); for a refusal that a verb makes with `die`, its message without the `sminos: ` prefix; for the others what the verb prints, lines joined by a newline. A verdict's identity is every field but `words`: an act found again after an interrupted call (K2's second row) answers the same verdict, channel and request, read by K9's table, and words for the state as found (a second delivery cannot say "already in", or which of `judge`'s rows held a request back).

`sminos channel act --set` reads nothing, changes nothing, takes any caller, and prints `{"v":1,"door":"channel-act","set":1,"acts":["add","remove","pin","unpin","retire","create"]}`.

Exits, as `sminos task act`'s, which MAWS's service already reads: 0 when every line was answered, whatever the verdicts; 2 for input that is no line (nothing applied); 3 for a caller that is a session, before standard input is read, with words of `sminos_tasks.IN_SESSION`'s form; 75 when the door's lock was not had; 1 for K4's other cases.

### §3 · The ledger

`$SMINOS_HOME/doors/<door>/ledger.json`, replaced whole (a synced temporary file in the same directory, `os.replace`, the directory synced), as the Task Board's store is, mode 0600 in a directory of mode 0700:

    {"v": 1, "door": "channel-act", "pruned": "<time>",
     "keys": {"<key>": {"digest": "<sha256>", "at": "<time>", "intent": {…}, "verdict": {…}}}}

`intent` is absent for a key refused at its plan; `verdict` is absent while the key is begun. An intent's keys are K9's: `request`; `event`; `channel`, `request`, `writer` and `audience`; `end`, `session` and `project` (a project's id). Every id is 32 lower-case hex digits minted at the plan (`uuid4().hex`), but a channel's, which is a channel id. A reader keeps a field it does not know. A ledger whose `v` is above 1 is not written by this sminos (exit 1, "update the sminos plugin").

### §4 · `sminos_doors.py`, shared with the words gate

What both doors need and nothing of either's acts. Names may be bettered; the division may not: the ledger and K2's table live here once, and a door supplies its line check, its plan and its apply.

    KEPT = 45 * 86400; LINES_MAX = 50; LOCK_WAIT = 10.0
    read_lines(raw, check) -> [line]        # §1's reading; the call's refusal (exit 2) for any line `check` refuses
    digest(line) -> str
    refuse_session(words)                   # the call's refusal (exit 3) where CLAUDE_CODE_SESSION_ID is set
    Door(name)                              # .held(): the lock for one call (exit 75 when not had), the prune inside it
                                            # .entry(key), .begin(key, digest, intent), .keep(key, verdict): each write durable before it returns
    serve(door, lines, plan, apply, order)  # K2's table for each line; prints each verdict, its keys in `order`
        plan(line) -> a refusal's verdict fields, or the intent
        apply(line, intent, again) -> the verdict's fields; `again` is true on K2's second row
    Unanswered                              # raised by a plan or an apply that cannot tell (K10), or cannot finish an end it found (K4)
    Unkept                                  # raised by a plan: a refusal printed and kept nowhere (M2's "not served yet")

The channel code raises `sminos.PositionsUnread` where a strict read cannot tell, and never imports this module; the channel door's apply turns `PositionsUnread` and any `OSError` into `Unanswered`.

### §5 · What the verbs' code gains

The verbs' own behaviour, words and exits are unchanged for every caller they have today.

- A request can be looked for by its id: K10's lookup, in `sminos_channels.py`, answering the request this machine appended under that id, that there is none, or raising where it cannot tell. A request it finds that `appended_here` does not confirm raises (K10's first read).
- A request's fate can be read: K9's function for a request, from the statement that answers it and the request's own `ts`, with no write and no `judge`, and whole (K10): it raises where it cannot tell. `requests_shown` reads the same facts for `channel show` and stays tolerant; the two are not one function with a flag left to its caller's memory.
- `sminos_channels.place` takes the request id to write for a target, and writes the request under it. The id each target's request went under reaches the caller, for a target on another machine too (today the event is dropped there). With none given it mints one, as today. `place` does not look before it writes: the door calls it only after K10's lookup found none.
- Creating a channel is callable in two steps. A plan makes every check `_create` makes before it registers (the name, the first member, the limit, the enrollment, the stream chosen for the first member) and settles the channel's id (a new one from `mint_channel_id`, or the id of a memberless channel of that name, which is brought back) and the first member's stream. An apply registers and places, under one lock that every creation of a channel on the machine takes, the terminal's and a session's included: inside it, the last check that no other log known here answers to the name, then the registration. `_create` is those two.
- `sminos_channels.env` writes a person's pin where there is no session (§6), and takes the event's id.
- `sminos.py` gains a keyed retire: the thread a thread id names, ended under an entry id it is given, bound to a session and a project. It is the body of `cmd_retire` past its lookup, entered with the record `sminos_threads.get` gives, and it differs from the verb in four things, each decided under the locks the verb already takes for it and never from a read made before them:
  - *the bound.* The thread id is the `thread_id` that `retire_member` and `_retire_one` already bind, and the session the one each already refuses to act without (`locked_fresh`'s `session`; `retire_member`'s check of the record's current session). The project is the one the transition is begun in: a session whose membership in effect is not in that project is refused, nothing written (`end_human`'s guard already asks `membership_here` of the project it is given; a seat's is `seat_project`).
  - *no process.* Where the verb looks for the session's process, under the record's wake lock, a process seen is K11's refusal, nothing written.
  - *its own entry, or an end that stood.* It answers which of two things happened: its entry began (`began`, which `thread_transition` fills with the entry as written), or the record had ended already, which is refused in the verb's words for it ("was retired already") with nothing written. Today a repeated `sminos retire` of a seat does neither: `end_seat` returns silently over an ended record, `_retire_one` prints "retired" again, and `end_and_stop` then asks `end_saw` whether to stop the process the standing end recorded.
  - *no stop.* It never reaches the verb's stop (`stop_seen_turn`, `retire_member`'s `claude_stop`).

  `cmd_retire` keeps its lookup by name, passes none of this, and behaves as today.
- `sminos_threads.begin` takes the entry's id as a named parameter, and mints one where none is given. Today an `id` among its `**more` would replace the minted one by the order of a dict literal; the door's retire depends on it, so it is said on purpose. `thread_transition` hands it through as it hands every other key. Nothing else of the journal changes: every event an entry owes already carries the entry's id in `op`, and `_holds` already reads "the log holds this kind under this id".
- Registrations can be read strictly (K10): whether this machine knows a channel id, and which logs known here answer to a name, each raising for a `project.json` that is there and cannot be read.
- The checks `cmd_channel` makes before it dispatches (the `channels` capability, `_refuse_uncarried`) are reachable by the door as refusals of an act, in the verb's words.

### §6 · A person's pin

Written by `channel env add|remove <channel> <machine>` run with no session, and by the door's `pin` and `unpin`:

    {"kind": "channel-env", "op": "add" | "remove", "machine": "<name, as the org's directory lists it>", "id": "<32 lower-case hex>"}

under this machine's plain human writer, `sminos.writer_id()`. It has no `thread`.

A reader honours a `channel-env` in one of two forms. *A member's*, as today: `thread` a non-empty string, honoured when the roster holds a row of that thread that lists the writer's session. *A person's:* no `thread` key; its writer plain (no audience stream) and `<machine>/human` by the grammar `is_lead` holds a writer to (`NOTICE_MACHINE_RE`, never `hub` or `legacy`); honoured with no roster association, as `is_lead` honours that writer for a lead. `id` is the writer's and no reader requires it. The last honoured event of a machine by merge order holds, whichever form it has, so a person's unpin undoes a member's pin and the other way round.

An older copy takes `channel-env` only with a non-empty `thread` (`is_env` at the parent pin), so it skips a person's pin, as the acceptance asks. MAWS reads no `channel-env` at all (no mention of the kind at `04a71b061`).

### §7 · The published set

    sminos/types/channel-act/
      README.md                        what the set is, and §1 and §2 as a reader of another repository needs them
      MANIFEST.json                    {v, version: 1, files: {path: sha256}, digest}, as sminos/types/tasks/MANIFEST.json
      schema/act-line.schema.json      §1, one closed object an act
      schema/verdict.schema.json       §2, and what --set prints
      examples/lines.json              one line of each act
      examples/verdicts.json           one verdict of each shape of §2's table
      examples/invalid.json            lines the schema and the door both refuse (exit 2), each as the JSON text sent

Written by `sminos/tests/channel-act-contract.gen.py` (`--check` compares the committed set byte for byte) from this document, never from the door's output; held by `sminos/tests/test_channel_act_contract.py`. The schemas keep to the subset of JSON Schema the sheet's and the tasks' sets use (`sminos/tests/sheet_schema.py`).

### §8 · What `channel show --json` gains

Three additions to the object `show` prints, and nothing changed or removed: a reader of today's shape reads what it read. The text form of `channel show` is unchanged.

    "lead_event": {"thread": "<thread id>" | null, "writer": "<writer>", "seq": <n>, "ts": "<time>"}
    "pins": [{"machine": "<name>", "op": "add" | "remove", "writer": "<writer>", "seq": <n>, "ts": "<time>", "id": "<32 hex>"}, …]
    "requests": [{…today's fields…, "mine": true | false}, …]

- `lead_event` is the last lead event this reader honours (`is_lead`), by merge order, a clearing one (`thread` null) included, whether or not that thread has a row in the roster. It is absent where the log holds no such event, and where a writer's file of the log cannot be read whole (`lead_of`'s rule: the latest may lie in it). `lead` stays as it is: the thread id, only while the lead is in effect for this reader.
- `pins` is the last honoured `channel-env` of each machine (§6, either form), one entry a machine, sorted by the machine's name without regard to case; `id` only where the event carries one. An unpin is listed, with `op` `remove`. `pool[].by_hand` stays, and is true exactly for the machines whose entry here has `op` `add`.
- `mine` is whether this machine appended the request itself (`appended_here`: its receipt, or its own queue), never its writer's name.

A clearing lead and an unpin are listed because FV2 takes the lead and each pin from the copy whose event is newest (D12): a copy that showed only what holds would lose to a stale copy that still shows what was since cleared. A `writer` is given as the log has it. A member's pin's writer holds that member's session id, and a lead's `thread` can be a private thread's: what of these may leave the machine is FV2's cut (D12, "Private and unrelayed"), not this reader's, which prints to a caller that may already read the log.

## The acceptance, by clause

FV3's acceptance in the composite, each clause with what shows it, and A6, which the composite's writer added to this child. All are run with no session.

- **A1.** Each act of D12's table is applied once under its key, and the same line again answers the first verdict. *Shown by:* for each of the six acts (the retire's thread a stopped one, K11), the door run twice with one line: two equal verdict lines, one effect in the logs and records, and a second run that writes nothing (the ledger's and the logs' bytes equal).
- **A2.** A pin written under `<machine>/human` is honoured by every reader of the channel's log, and an older sminos ignores it as today. *Shown by:* `channel show`, `channel show --json` (`pool[].by_hand`) and `say --notice … --pools` at this version all taking the machine as pinned, on the writing machine and on a second home that only imported the event; and the copy of sminos at `b5401558b`, extracted as `test_channels_say.extracted` extracts a revision, printing a pool without it and failing at nothing.
- **A3.** A create and an add, each interrupted after its effect and before its answer is kept, then delivered again, make one effect and answer as the first time; the key is kept with the effect's ids durably. *Shown by:* the interruption made in process, by a patch that raises where the process would have died (after the apply returns and before the verdict is kept; for a create also after the registration and before the first member's request), never by a seam in the shipped code. After the second delivery: one channel of that name, one request of the intent's id in the channel's log, one statement, the verdict `applied` with that channel and request, and the ledger file on disk holding the intent before the effect's first write (asserted by reading the file inside the patched effect). The same again with the request aged past its seven days between the two deliveries (`SMINOS_CHANNEL_REQUEST_TTL`): the second verdict equals, field for field but `words`, the one the first call had in hand when it was cut.
- **A4.** A retire of a thread that owns a devcloud host is refused with sminos's reason. *Shown by:* the devcloud stand-in (`sminos/tests/devcloud_standin.py`) answering that a stopped thread owns a host: verdict `refused`, `words` equal to what `sminos retire` says of it, the thread not ended.
- **A5.** A caller that is a session is refused, as `task act` refuses one. *Shown by:* exit 3 with `CLAUDE_CODE_SESSION_ID` set, standard input unread, nothing written.
- **A6.** `channel show --json` says the event the lead came from, the event each pin and unpin came from, and of each request whether this machine wrote it, and every field it gave before is as it was. *Shown by:* a channel with a lead set and then cleared, a member's pin, a person's pin and a person's unpin, one request this machine wrote and one it imported: the output holds §8's three additions with those events' own `writer`, `seq` and `ts` (and the person's `id`), and the suite's existing assertions on `channel show --json` pass with no change to them.

## Plan of Work

### M1 — The person's pin, and what `channel show --json` says of the lead, the pins and the requests

**At its end:** `sminos channel env add <channel> <machine>`, typed at a terminal that is no session, pins the machine and says what a member's pin says; every reader at this version honours it; a member's `channel env` is as before. `channel show --json` carries §8's additions.

**Touches:** `sminos_channels.py` (`is_env`, `_by_hand`, `env`, `show`, `requests_shown`, the reading of the last lead event beside `lead_of`, the module docstring's lines on the pool); `sminos.py` (the help text's `channel env` line, which today ends "(a member's)", and `channel show`'s, for what `--json` adds); `sminos/tests/test_channels_roster.py`, where the pool's, `env`'s and `channel show`'s cases live and the person's form and §8's `pins` and `mine` join them; `sminos/tests/test_channels_lead.py` for `lead_event`.

**Exposes:** §6; §8, which FV2 reads; and `env`'s parameter for the event's id, which M2's `pin` passes.

**Decisions.**
- With no session, `env` keeps the checks that are not about the caller's membership (the machine is listed in the org's directory; the caller's are `cmd_channel`'s: the capability, the carried log) and adds the lead's two about the writer: a machine whose name no reader would honour the writer under is refused before anything is written (as `LEAD_UNMARKED`), and the append is made with the machine's name checked again under the writer's lock (`lead`'s `same_name` guard).
- The append does not queue (`_append(..., queue=False)`): while this machine's human writer waits for its head after an enrollment, the pin is refused in words of `LEAD_WAITS`'s form, nothing written. `_by_hand` reads the log and not the queue, so a queued pin would be answered as made and shown nowhere; the wait is short and once an enrollment, and a refusal is never wrong. *Weighed:* teaching `_by_hand` to read the queue as `requests_of` does, which is more reader code for the same rare moment.
- Given an id, `env` looks for a person's event of that id first, before any other check, among every event of the channel's log and not only the pin that holds now (K9). Where it finds one it appends nothing and says what it said. Only where the log, read whole, holds none (K10) does it go on to the checks above and the append. A pin replayed after someone's later unpin would undo that unpin, and a check made first would refuse a pin that was made, once its machine has left the directory. From a terminal the id is new and the look finds nothing.
- The readers' rule is §6's, whole. A `channel-env` with a `thread` under a human writer is a member's form and is honoured or not by the member's rule, as today (not).
- §8's fields come from the reads `show` already makes: `_by_hand` already walks every honoured event in merge order and keeps the last of each machine, and need only keep the event with it; `lead_of` already finds the last `is_lead` event before it looks for its row; `requests_shown` already holds each request in hand. No second pass over the log, and `pool` and `lead_of` answer their other callers as today.
- Pitfall: two suites pin that `channel env` from a terminal is refused, and both change with the rule. `test_channels_roster.py`: that case now succeeds; its case of an event with no `thread` under a session's writer stays ignored. `sminos/tests/test-channels.sh`, the launcher suite the `channels` gate runs: its "channel env from a terminal is refused" becomes a success that pins `beta`, and the sum of the logs its next two refusals are held to ("no log file changed") is taken after that pin, not before it. The member's pin of `beta` that follows still succeeds.

**As built (what M2 consumes).** `sminos_channels.env(channel, op, machine, session, event_id=None)`. With `event_id`, a log that cannot be read whole raises `sminos.PositionsUnread` (no `Unanswered` existed yet), and an I/O failure of the append itself raises its `OSError` rather than refusing (an exception there does not prove nothing reached the log): M2's door treats both as K4's and K10's no-answer, the key left as it was. A match of the id is returned before any unread file is weighed; only a miss needs the whole read, made from disk and never through the file cache. Its words are the constants `ENV_SAID`, `ENV_UNMARKED`, `ENV_WAITS` and `ENV_RENAMED`; its refusals end by `sminos.die`. Every person's event carries an `id`, a fresh one from a terminal.

**Does not touch:** any field `channel show --json` gives today, or its text form; what `pool` and `lead_of` return; the member's path of `env` (`_states`); who sets a lead and which lead event is honoured.

**Proves:** A2 and A6. Beyond them: `lead_event` is absent while a writer's file of the log cannot be read whole, and is present, naming the thread, for a lead whose thread has left the roster (where `lead` is absent); a machine pinned by a member and then unpinned by a person has one entry in `pins`, the unpin; a queued request of this machine's has `mine` true; a person's unpin after a member's pin leaves the machine out, and a member's pin after a person's unpin brings it back; a person's form under an audience stream, or under `hub/…`, is honoured by no reader; the refusals above write nothing (the logs' bytes equal).

### M2 — The ledger, the door, and add, remove, pin, unpin

**At its end:** `sminos channel act` exists. It refuses a session, reads lines, and for `add`, `remove`, `pin` and `unpin` answers as §2 says, once a key, through any interruption. `create` and `retire` are lines it reads and, until M3, answers `refused` ("not served yet") without keeping the key, so M3 replaces an answer no one kept; the branch lands whole, and no released sminos answers so. The published set is written.

**Touches:** new `sminos_doors.py` and `sminos_channel_act.py`; `sminos_channels.py` (`place`, the lookup and the fate of §5, the capability and carried-log checks as §5 says); `sminos.py` (the strict reading of an append receipt); `sminos.py` (the `act` entry of the `channel` parser with `--set`, the usage line, one line of help); `sminos/skills/sminos/scripts/CLAUDE.md`'s module list and `sminos/CLAUDE.md`'s table (the new modules, `types/channel-act/`); new `sminos/tests/test_doors.py` and `test_channel_act_contract.py` (one of the `suites` parts), `test_channel_act.py` (the `channels` part), `channel-act-contract.gen.py`; `sminos/types/channel-act/`.

**Consumes:** M1's `env`. **Exposes:** §1 to §4 and §7; `place`'s request id, the lookup and the fate, which M3's create uses.

**Decisions.**
- The intents: `add` and `remove` keep `{"request": <id>}`; `pin` and `unpin` keep `{"event": <id>}`.
- A request act's apply is K9's and K10's, in this order: the lookup; where it finds this key's request, the fate and nothing else; where it proves there is none, the verb's checks and `place` under the id, then the fate. A target `place` refuses before it writes anything (it is no thread, it has ended, the limit, a stream that cannot be chosen, an append that failed) is `refused` in that row's words, with no request. No Outcome is mapped to a verdict.
- The door never appends a request again because the first one is old. A thread's record forgets a request it answered once the request's `ts` is seven days old (`_answered_after`), so a second request of the same id with a new `ts` would be carried out as a new one. That is why K10 leaves a key begun where it cannot tell.
- Verbs called in process end by `sminos.die`, which writes to standard error and raises `SystemExit`: the door catches both around an act and makes the refusal's words of them, and calls `sminos.forget_caches()` before each line, since a refusal can leave a view read before a write.
- The door passes no session to `place`; with the variable unset, `stream_choice` and `log_append` write under the human writer or its audience stream, as `channel add` from a terminal does. A request may be queued behind the writer's head (`seq` None); `requests_of` reads the queue, and K10 covers the moment it moves into the log.
- The door resolves `channel` by id alone (`sminos.known_project`, refused in `find_channel`'s words where this machine knows none), never by name.

**As built (what M3 consumes).** In `sminos_channel_act.py`: the plan raises `Unkept` for `create` and `retire`, which M3 removes. `_thread(tid)` resolves a thread through `sminos_threads.unreadable`, `get` (`_local`, with `session=""`), `_row_of`, `_ended_row`, and only then "no thread", after every log and registration was read strictly. `_checks` makes the capability and carried-log refusals after a proven absence, in `cmd_channel`'s order, and `_said` takes a refusal's words from `die`. Strict reads go to disk, never through the stat-keyed caches (`_store_whole`, `_registration_at`, `_human_at`), which serve a file whose mode was cleared and which `forget_caches()` does not clear: `requests_of(..., fresh=True)`, `sminos_threads.get_strictly` (the one addition to that file besides §5's `begin` parameter), `known_logs_strictly()`. A request's statement is looked for first among the thread's own events under the sessions its record has held, as `_answer_of_record` does, and then by the index. `request_fate` reads the statement first and the expiry second; a `refused` from it has no `reason`, the statement's reason being in `words`. `main` answers `--set` and a session's call before standard input is read and before `migrate()`. The published verdict schema already holds `create`'s `applied` and `pending` shapes (with `channel` and `request`) and `retire`'s `applied` (no `channel`): M3 fits them, or raises the set's version.

**Does not touch:** `_create`, `cmd_retire`; `carry_out`, `judge`, `carry_due` and the daemon's pass; the hourly duty.

**Proves:** A5; A1 and A3 for `add`, and A1 for `remove`, `pin` and `unpin`. Beyond the acceptance, one line each, every interruption a patch that raises at the point named: `remove`, `pin` and `unpin` cut after the effect make one effect; a process that dies after the intent and before the effect makes the effect on the second delivery; an `add` cut after its request was carried, the request then aged past seven days, answers `applied` on the second delivery, equal field for field but `words` to the verdict the first call had in hand; an `add` answered `pending` and kept, its request then carried by the machine's pass, answers `pending` to the same line again; an `add` cut after a `pending` it never kept, its request then carried, answers what the statement says and appends nothing; an `add` cut after its append and before its carrying answers `pending` on the second delivery, which carries nothing; a queued request released into the log between the lookup's read of the log and its read of the queue (the release run from inside a patch on the queue's read) is found by the second read, and one request stands; a request of the key's id whose receipt file cannot be read (its mode cleared) leaves the key begun, exit 1, nothing appended; a request found, with the file its statement would be in unreadable (the thread's own events in its project, and in a second case its record), leaves the key begun and prints no `pending`; a `channel` whose `project.json` is there and unreadable is not refused as unknown: the key is left as it was; `channel show` over the same unreadable files still prints what it could read; a `pin` cut after its event, then an unpin by someone else and the machine dropped from the org's directory, answers `applied` on the second delivery, appends nothing and leaves the unpin in force; an `add` whose thread ended after it was applied and before the second delivery answers `applied`; a thread on another machine answers `pending` with the id of the one request in the channel's log, which `channel show --json` lists under that id with `mine` true; a key sent with another line answers `key-reused` and the ledger's bytes do not change; a call with one malformed line applies none and keeps no key; a ledger that is unreadable, or of `v` 2, exits 1 with nothing applied; a second call while the lock is held exits 75; an entry older than `KEPT` is pruned and a younger one, begun or answered, is not; standard output holds verdict lines only; every verdict the suite sees validates against the set's schema, every example line is taken, every invalid one refused; `place` with no id given is byte-for-byte today's (the existing `channels` suites pass unchanged).

### M3 — Create and retire through the door; the acceptance

**At its end:** all six acts are served, and the acceptance is run as written.

**Touches:** `sminos_channel_act.py`; `sminos_channels.py` (`_create` as §5's two steps, the creation lock); `sminos.py` (§5's keyed retire); `sminos_threads.py` (`begin`'s parameter); `sminos/tests/test_channel_act.py`, split once the cuts join it, and `test_threads.py` or its nearest suite for `begin`'s id; `docs/doperpowers/TECH-DEBT.md` ("Limits accepted").

**Consumes:** M2's door, ledger and `place`.

**Decisions.**
- `create`'s intent is `{"channel": <id>, "request": <id>, "writer": <writer>, "audience": <audience>}`: the channel's id as the plan settled it (a new one, or the memberless channel's that the name brings back) and the stream the plan chose for the first member's request, the two values `place` compares today (`choices`). A second delivery does not plan again.
- `create`'s apply, on every delivery, in this order. (1) Where this machine knows the intent's channel, K10's lookup for the intent's request in it; found, the answer is its fate (K9) and nothing is written. (2) Otherwise something is still to write, and it is written under the creation lock (§5), where the checks are made again as they stand now: a channel not known here is registered only if no other log known here answers to the name; a channel known here takes its first member only while it has none (`_memberless`). Either failing is `_create`'s refusal of a name that "already answers". (3) The request is appended only under the stream the intent holds: the choice is made again at the append, and one that refuses or differs in writer or audience writes nothing, on a first delivery and on every later one, in the words `place` has for it. The channel then stays registered with no member, as `channel create` leaves it today.
  - Why (2): two keys can plan the same name. One dies before it registers, the other creates the channel, and the first, delivered again, would register a second id under that name, since a registration is locked by its id and the door's lock was let go when the first process died. Why the terminal's create takes the lock too: the same race stands between a door and a terminal.
  - Why (3): `_create` chooses the stream before it registers so that a first member whose reach changes meanwhile gets no request under an audience it no longer has. A second delivery that chose afresh would write exactly that request.
- A channel registered with its first member refused or pending: the verdict is `refused` or `pending` by K9's table; the channel stays registered with no member.
- `retire`'s intent is `{"end": <id>, "session": <the line's session>, "project": <id>}`, the project being the one the session is a member of at the plan. Its plan resolves the thread among this machine's records (K10) and refuses, in words, a thread of another machine (`cmd_retire`'s "… is on …"), an id that names none, a thread whose current session is not the line's (it has gone on in another session, or holds none), and a thread a process runs (K11).
- `retire`'s apply, on every delivery, in this order. (1) It looks for this key's end (K9, K10): the record's open entry of that id, else a `retired` under that id in the intent's project's whole log, read strictly (K10). (2) Found: an entry still open is finished (`finish_thread`, which any process may do; one that cannot be finished now raises `Unanswered`), and the answer is `applied`. Nothing else is done, whatever the thread is now. (3) Not found: §5's keyed retire, under the intent's id, session and project. Its entry began: `applied`. It refused: `refused` in its words (an end already stood; a process runs it; it holds another session; it is in another project; devcloud's answer).
  - Why the project is kept: the lookup must read the log the end was written in. A thread its human opened can be ended in one project, reopened in the same session and moved to another; `last_project` then names the second, a whole read of it finds no end, and the reopened thread would be ended again.
  - Why the keyed retire says which of the two happened: a terminal can end the thread between the door's lookup and the verb's locks. That end is not this key's. It is answered as the retire of an ended thread, not `applied`.
  - So a seat refilled between two deliveries is answered `applied` from the first end's event and its new session is not touched; a thread reopened in the same session, moved or not, is answered `applied` and not ended again; and an end a terminal made while the key was begun, before the door looked or after, is never claimed.
  - The record's `ended` cannot carry the id for this: a refill or a return drops it. The journal's entry id is in the event, which stays.
- A lane B session is refused at the plan, and again by the keyed retire under its locks, whatever its state (K11's last paragraph), with one test of a lane B session's record.
- `create`'s strict reads by name ("no other log known here answers to the name") count `unread_registrations` as M2's do, and its apply turns `PositionsUnread` and `OSError` into `Unanswered`.
- Nothing asks at a terminal: `--owner-unknown` is never passed, so a thread whose devcloud answer is unknown is refused in sminos's words, which name the terminal command.

**As built.** `create`: the creation lock is `$SMINOS_HOME/locks/channel-create.lock`, waited for 30 seconds, with `place` inside it; the strict reader by name is `sminos_channels.logs_named(strict=True)`; the words are the first member's row line. `retire`: `sminos.retire_keyed(record, end, session, project)` enters `_retire_one` or `retire_member` with the key's entry, session and project; `keyed_bars` makes the lane B and running-process refusals where the verb looks for the process; `end_seat` answers `ended` or `already`, and with an entry refuses a seat it could end only by its unjournaled path; `begin`'s parameter is `entry_id`; the door then calls `board_after_end`, as `sminos retire` does. At the plan, a seat's project is `seat_project` and a human-opened thread's `last_project`; a session in no project is refused. The published set fits as M2 wrote it (set 1). The suite is `channel_act_rig.py` (fixtures) and `test_channel_act.py` (Acceptance and the contract cases), `test_channel_act_recovery.py`, `test_channel_act_create.py` and `test_channel_act_retire.py`, all in the `channels` part.

**Does not touch:** what `sminos retire` does for any caller it has today: `retire_member`, `_retire_one`, `end_human`, `end_seat` and `end_and_stop` change only on the keyed path (§5); `owner_guard`; the journal's own steps; `remove` and `retire --purge`.

**Proves:** A1 for `create` and `retire`; A3 for `create`; A4. Beyond the acceptance, each cut a patch that raises at the point named:
- *create.* Cut between the registration and the request, and cut after it brought a memberless channel back and placed its member: each ends with one channel and one request. Cut between the registration and the request, the first member's reach then changed (its session made private): the second delivery writes no request under either stream, answers `refused`, and the channel stands with no member. Key A cut after its intent and before its registration, key B then creating the same name whole, A delivered again: A is `refused`, one channel answers to the name, and `sminos channel show <name>` is not ambiguous. A terminal's `channel create` of a name while a door's create of it holds the creation lock waits for it and is refused. A name a project or another channel answers to is refused in `_create`'s words with nothing registered. A second delivery with the intent's channel's `project.json` there and unreadable leaves the key begun and the file as it was; a first delivery with another log's `project.json` unreadable leaves the key as it was and registers nothing. The expired and the settled-since cases of M2, for a create's first member.
- *retire.* Every thread here is stopped: no process holds its session. Cut after the write that begins the end and before its entry is finished: the second delivery finishes the entry (one `retired` in the log) and answers `applied`. Cut after the verb returns: `applied`, nothing more written. A seat refilled between the two deliveries: `applied`, the new session not ended. A thread its human reopened in the same session between the two: `applied`, not ended again. The same, reopened and then moved to another project: `applied`, not ended again, and no `retired` in the second project. Cut after the intent and before the end, the thread then retired from a terminal: `refused` as the retire of an ended thread. A terminal's retire run inside the keyed path, after the door's lookup found no end and before the verb takes its locks (from a patch on the taking of them), for a seat and for a thread its human opened: `refused` as already ended, one `retired` in the log, the terminal's, and no stop asked of the harness. A thread a process runs: `refused` in K11's words at the plan; and one a process takes between the plan and the end (the engine's record made from a patch before the verb's look): `refused`, nothing written. A line whose `session` is not the thread's current one: `refused`, nothing ended. A thread record that is there and does not load: the key is left as it was. No delivery in this list asks the harness to stop anything. `begin` given an id writes its entry and its events under it, and given none mints one as before. And `sminos retire` from a terminal, of a running seat and again over the ended one, does what it did (the existing suites pass unchanged).

Then the acceptance, A1 to A6, as "The acceptance, by clause" states it, by the commands of Concrete Steps, and the whole sminos suite through `ci-gate`.

## Limits accepted

M3 writes each into `docs/doperpowers/TECH-DEBT.md`, under "sminos channels", in that file's form, and beside them one that predates this branch: `channel lead`'s rename and head-wait refusals can leave an empty writer log file, as the person's pin did before M1 fixed it there (`_append` creates the file before its guard runs); harmless, an empty file reads as no events.

- **A host crash can lose an effect whose verdict was kept.** The guarantee of K1 and K2 is against an interrupted process. The ledger is synced; the effect goes through sminos's ordinary appends (the log, the queue, the receipt), which are not, so a power loss just after an act can leave `applied` kept with no effect. It is rare, the owner sees it on the page and presses again, and a terminal's `channel add` has the same exposure today; a whole-filesystem sync before each kept verdict can stall a Mac for seconds when much is dirty. Trigger to fix: it is seen once.
- **An older sminos's `channel create` and the door can give one name two ids.** A terminal's `channel create` run by a copy of sminos from before this version passes its name check, is held up, and goes on after the door has made a channel of that name: it registers a second id. The creation lock is this version's and no older binary takes it. It needs an older copy still on the machine, the same name, and the two inside one moment; the owner sees it at once (`sminos channel show <name>` refuses the name as ambiguous and names both), and mends it by hand (the channel with no member leaves the directory by itself; the ids still address each). Trigger to fix: it is seen once, or older copies stay installed beside this version longer than a release.

## Concrete Steps

From the repository's root, on the branch `fv3-channel-act`.

While iterating, one file at a time:

    python3 -B sminos/tests/test_channels_roster.py            # M1: the pool, env, and channel show --json's pins and mine
    python3 -B sminos/tests/test_channels_lead.py              # M1: lead_event
    bash sminos/tests/test-channels.sh                         # M1: the launcher suite, whose terminal pin now succeeds
    python3 -B sminos/tests/test_doors.py                      # M2: the ledger and K2's table
    python3 -B sminos/tests/channel-act-contract.gen.py --check    # prints: channel-act-contract: digest <sha256>
    python3 -B sminos/tests/test_channel_act_contract.py
    python3 -B sminos/tests/test_channel_act.py                # M2, M3: the door; its class Acceptance is A1, A3, A4 and A5 (A2 and A6 are the roster's and the lead's)
    python3 -B sminos/tests/test_channel_act_recovery.py       # M2: the cuts of the request acts
    python3 -B sminos/tests/test_channel_act_create.py         # M3: create's cuts and the creation lock
    python3 -B sminos/tests/test_channel_act_retire.py         # M3: retire's cuts, the bound, lane B, no stop

Each prints unittest's `OK`. Before a milestone's commit is called done:

    scripts/bump-version.sh --since origin/main                # exit 0, listing sminos at its new version; it fails, naming sminos, while the version is not above 1.77.1
    git commit …
    ci-gate                                                    # ends GREEN <run-url>; the gates that matter here are sminos, sminos-suites-a|b|c and sminos-channels

The door by hand, on a machine enrolled at a hub whose endpoint serves channels, with a channel this machine holds a member of (its id from `sminos channel show <name> --json`) and a machine the org's directory lists. It writes into that channel's real log; the hermetic suite is the proof, and this is how a person sees it:

    K=$(uuidgen | tr A-Z a-z)
    L='{"v":1,"key":"'$K'","act":"pin","channel":"<channel id>","machine":"<machine>"}'
    printf '%s\n' "$L" | env -u CLAUDE_CODE_SESSION_ID sminos channel act
    {"v":1,"key":"<K>","act":"pin","verdict":"applied","channel":"<channel id>","words":"<machine> is in the pool of <channel>, added by hand"}
    printf '%s\n' "$L" | env -u CLAUDE_CODE_SESSION_ID sminos channel act      # the same line again: the same verdict
    sminos channel show <channel id>                                           # the pool lists <machine>, by hand, once
    sminos channel show <channel id> --json                                    # "pins" holds one entry for <machine>: op add, writer <this machine>/human, its seq, ts and id
    printf '%s\n' "$L" | CLAUDE_CODE_SESSION_ID=$K sminos channel act; echo $?  # refused on standard error; 3
    sminos channel act --set
    {"v":1,"door":"channel-act","set":1,"acts":["add","remove","pin","unpin","retire","create"]}

Undo it with a line of `"act":"unpin"` under a new key.

## Outcomes & Retrospective

**What landed.** `sminos channel act`, a keyed door taking the owner's six channel acts as JSON lines from no session, each applied once a key and answered `applied`, `pending` or `refused` in sminos's words, with `--set` and the published set `sminos/types/channel-act/` for FV2; the person's pin, written under `<machine>/human` and skipped by an older copy; and `channel show --json`'s `lead_event`, `pins` and `requests[].mine`. The acceptance A1 to A6 is held by tests: the door's `Acceptance` class (A1, A3, A4, A5), the roster's and the lead's suites (A2, with the copy at `b5401558b`, and A6). sminos ships it as 1.80.0 (main took 1.78.x and 1.79.0 while the branch ran). CI was green at each milestone's merge point.

**Against the purpose.** FV2 can now press an act at a machine's door and read what became of it; FV3's purpose holds as the composite states it. Two narrowings, both the design owner's: the once-only guarantee is against an interrupted process, not a host crash ("Limits accepted"); and a retire reaches only a stopped, lane A thread that still holds the session the owner was shown.

**What the build taught.** Nearly every review finding, across three milestones and the branch, was one rule applied to one more reader: K10's "a negative is believed only when the read was whole". sminos's readers are tolerant by design (a terminal reruns; a daemon must not stall), and their caches outlive a file's readability, so the door could not reuse them as they stood. What held up was making strictness opt-in on the readers themselves (an `unread` list, `fresh=True`, `reads_whole()`), sharing their scan and fold, rather than writing parallel strict readers, which twice diverged from the ordinary rules (event order, the move rule). A later door (H6's words gate) should start from those opt-in readers and expect the same class of finding wherever it reads state another writer owns. The cost accepted with it: an unreadable file anywhere a negative depends on holds the door's answer until the file is mended.

**Left.** In TECH-DEBT under "sminos channels": the two limits accepted, two branch-review findings recorded (a second `retired` after a rename with an unreadable former writer; a permission flip inside one call keeping "no thread"), and two older faults found beside the work (`channel lead`'s empty writer file; `migrate()` stopping on a seat record that is no object). For a ticket: the task door's `read_lines` and `digest` duplicated in `sminos_doors`, since this plan kept `sminos_tasks.py` untouched.

## For the composite's writer

Sentences of `2026-11-28-fleet-view-design.md` that this child's work makes false or incomplete, with the replacement proposed. None is edited from here. At `2a55ec637` the composite has taken all nine entries this list held; none is open.
