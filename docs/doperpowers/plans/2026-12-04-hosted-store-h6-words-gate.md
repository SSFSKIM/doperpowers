# Hosted store, H6 — the words gate (G-words): execution (2026-12-04)

> **Composite:** `docs/doperpowers/specs/2026-12-03-hosted-store-design.md` in the MAWS repository, child **H6**, gate **G-words**. **Parent pin:** MAWS `origin/master` at `c8ec32b44`, where the file's last commit is `80d1be63b` (the design as revised after H0 was built). The gate's line in the child's section ("### H6: …", *G-words*) is its spec. Its design is the composite's section 4 ("The time of an act", "Once"), section 5 (rule 3, and "Words that are held") and section 11 ("A reply is a press"); its contract is Z6, with Z2 (the press) and Z3 (the answer) as H0 built them (`apps/org-protocol/src/store-press.ts`, `store-answer.ts`). Ticket: doperpowers #723, which covers three gates; this document is G-words alone. G-sheet is the question sheet's C10 (doperpowers #724), and G-tasks is the Task Board's writer's.
>
> **Written against:** this repository's `main` at `7eb69d504` (sminos 1.81.0: FV3's door, #751, and the lane hold, #755, are landed). MAWS as pinned, read for the press and the answer (above), for the endpoint's `words?` gate and what it does with a frame it does not know (`src/endpoint/rl10/words.ts`, `link.ts`), and for the readers of a delivered frame (`src/shared/engine/peer-envelope.ts`, `apps/desk-web/src/conversation/tail.ts`).
>
> **Read before M1:** the composite's sections 4, 5 and 11, and H5 and H6; FV3's execution document `docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md`, K1 to K5, K9 and K10, which this door inherits and does not restate; `sminos_doors.py` whole and `sminos_channel_act.py`'s docstring; in `sminos.py`, the comment block above `WORDS_VERDICTS`, `deliver_verdict` whole (the delivery this gate's is modelled on) with `holder_owed`, `holder_push`, `holder_carry`, `held_decided` and `_conclude`, `push_member`, `frame_of`, `frame_landed`, and `HOLDS`, `HOLD_WORDS`, `LANE_LINE` and `held_line`; `sminos_control.py`'s `push_live` and `_routes`; `sminos_holder_deliveries.py`'s docstring and `plan`; `sminos_release.py`'s docstring and `sminos/types/released/README.md`; `sminos_uplink.py`'s `welcomed_rl10`, `ask_words`, `on_reach` and `expire_asks`.

After this gate, the owner's reply to a session can arrive from a surface that is no terminal: the hosted page on a phone, or the MAWS app on another Mac. The session's own machine hands sminos one JSON line, and sminos keeps the reply for the session once, however often the line is delivered. The answer says how the session takes it: its process runs, it is woken for it, or the reply is held, and why. A reply that waits (for a session MAWS stopped and will run again, or for a thread that cannot be woken) is delivered at most once, to whichever process runs the session next, and each time sminos is about to hand it over, the machine's endpoint first says again that the person who signed it still may speak to that session. The session reads when the reply was written, not when it arrived.

How to see it: with no session variable set, `sminos words act` reads lines on standard input and prints one verdict a line; run twice with the same line it prints the same verdict twice, and one reply is kept. Concrete Steps has the commands. What closes the gate is its acceptance, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-04) This document written against the composite at MAWS `c8ec32b44` and this repository's `main` at `7eb69d504`.
- [x] (2026-12-04) The document's buildability review of `ff750318b`: nine findings, all taken. What moved: a reply is kept in a store of the door's own and never in a project's log, so no deliverer of before this version can push it, and none delivers it without the endpoint's word, cut over or not (G1); the endpoint is asked afresh before every hand-over, a prepared receipt included, on a frame of its own that an endpoint of before H5 does not answer, and only on a link whose own welcome lists `press` (G4, G5); the reply and its first look are one durable write before the verdict is kept (G6, G8); the door addresses the signed session alone (G7); a hand-over with no durable receipt is marked first and never made twice (G13); a read that cannot tell is no answer, and the door chooses no audience (G7); one closing note (G10). The owner's answer on a reply whose proof no longer holds is built on as recommended and is theirs to confirm (G4).
- [x] (2026-12-04) The narrow re-check of `8970e5303`: eight of the nine closed, the reuse of the push primitives confirmed, and six new faults, each a wrong effect, all taken. What moved: every hand-over of a reply's text is marked first, one under a receipt included, and the text is never written twice (G13); a reply's event is frozen in its file when the reply is made, so a rename changes no receipt (G1, §3); a reply is found by its key and numbered when it is published, so an older intent recovered late is not passed over (G6); the directory's sync is finished before a found reply is answered for (G6); a delivery that handed nothing over leaves the reply owed (G15); the endpoint's word is leave to hand over and no report of an arrival, and nothing sminos publishes says a reply arrived (G4, §4). The document is not reviewed again: the milestones' reviews and the branch's take over.
- [x] (2026-12-04) M1 — the reply store, and a reply delivered on the endpoint's word. `7dcbfea9e`..`f801005f7`, sminos 1.83.0. Its task review took three rounds; what they fixed: a reply's recipient is bound again between the mark and the write (a `/clear` reusing the socket during the mark's sync); a receipt's process is judged gone by the engine's records, not by an inbox that does not answer; a pointer retry plans as a pointer only, writing no full attempt, and goes by `holder_carry`, so it wakes nothing; an admission between the two plans settles `sent`; the strict read holds every field that decides order, push or settlement, the event to a reply's shape and `at` to a real date, else `Unreadable`.
- [x] (2026-12-04) M2 — the asks: the uplink's `press?`, the passes, the listing for a released session. `d329051df`..`48d13c0e5`. Its task review took two rounds of fixes; what moved: with no word a due pointer stays owed; a `press` answer past its deadline is no answer, and an answer carries the `(writer, seq)` of the event asked about, checked under the delivery locks (a key forgotten and published again gets nothing from an old answer); `refuse` of a due pointer is terminal once an admission is ruled out; `press?` waits for a current `member` frame under the reply's project, skips G14's ends, and reads the hold last; a reply whose project is unregistered is settled under a per-session store lock (`sminos_words.session_lock`, taken inside the delivery lock) and a settlement is once (`Settled`); a store that cannot be read is `Unreadable`, isolated from the projects' turns, and never authorizes taking a release mark off; an unchanged store costs a tick one stat, and old settled files are removed on the periodic pass. Recorded, not fixed: a pointer refusal racing an admission labels an admitted reply `refused-words`, and `ended` can be recorded where `sent?` would be for a receipt whose lane-B process died unadmitted (labels only; nothing twice, nothing lost); a failed receipt cleanup before `forget` leaves an inert receipt file.
- [x] (2026-12-04) M3 — the door, `sminos words act`; its published set; the acceptance. `9634bccf2`..`43fffc164`. Its task review took two rounds; what moved: `words act` is dispatched before the migration, so a kept key's replay meets nothing unrelated; the session is resolved by strict, read-only reads alone (`sminos_threads.thread_of_strictly`, `thread_of`'s own rule as `_selected`; `sminos.member_project_strictly`, which counts a moved session a member of its destination, in the door and in G14's `reply_end`; `running_elsewhere(whole=True)`); a thread an absorption has reserved is no answer until the reservation resolves; `publish(stands=)` re-checks G7 and the intent under the delivery lock; `taken`'s `words` and `hold` are held to their shapes; G8's held words for a reply close "else it is not delivered" (`held_line(ending=)`, `sminos_words.held_words`); `press.at` must be a real datetime (the set's time pattern bounds each field). Recorded, not fixed: a remote session's refusal can say "ended" after a move on another machine (refused either way); a thread transition between `stands()` and the write publishes a reply that then settles `ended`, as a press just before the transition would; `delivery_lock`'s `project_path` can recreate a registration removed in the same instant; the membership scan's identity read takes an unreadable cutover identity as absent.
- [x] (2026-12-04) The branch's review (doperpowers:review-code, high): ten findings; five fixed (`6c14359b6`..`21ad10b9d`: a `peer` reply framed `from press`, which MAWS reads as a peer, not the owner; a release mark cleared only on a fresh read under the delivery lock; a receipt's release honoured before its push was noted; a marked receipt judged by a whole process lookup; a legacy seat's unreadable lane ends no reply), five recorded in TECH-DEBT under the stopping rule. One re-review of the fix range closed four of the five; the fifth's remaining path is the reconcile retiring a lane B session on an unreadable engine record, older than this gate and ruled out of it (doperpowers #760). `origin/main` merged last; sminos 1.86.0 (main took 1.83.0 and 1.84.0, #758 claims 1.85.0). The merge is the composite writer's.

## Words this document adds

- **The door**: `sminos words act`, in `sminos/skills/sminos/scripts/sminos_words_act.py`; its ledger is `sminos_doors`' under the name `words`. **A line**, **a verdict**, **a key**, **an intent** are FV3's words.
- **A press**: the owner's act as the hosted store keeps it at the hub (the composite's section 4). **The proof** is what the machine's endpoint needs to check, later and alone, that a listed device of the pressing member signed the press: sminos carries it and never reads it.
- **A reply**: one file of the door's store (§3), the owner's words for one session with their press. **Its event** is the object sminos's push primitives are handed for it (§3), made once with the reply and held by no log.
- **The endpoint's word**: its answer (`words`, `peer` or `refuse`) to `press?`, the question sminos's uplink asks about a reply before it is handed over (§4).
- **A hold**: sminos keeping something owed to a session and pushing nothing, for one of `HOLDS`' reasons; `held:lane` is the hold of a session MAWS stopped to save memory (`sminos_release.py`).
- **A hand-over**: the moment a reply's text is given to the session's process: the bridge's `deliver`, an inbox frame, or an inbox frame under a receipt (a process MAWS observes, `sminos_holder_deliveries.py`).

## Verification

- **This document:** one buildability review, done; one narrow re-check of its fold, under the stopping rule Progress states. No further round.
- **Each milestone:** the task review of doperpowers:subagent-driven-execution.
- **The branch:** doperpowers:review-code at *high*, by the composite's writer's word. A fault delivers words as the owner's that the owner did not write or may no longer speak, or delivers a reply twice. The lens: every ordering of a door call, a death, a hold, a release, a wake, a reconnect and the uplink's ask.
- **How it lands:** one pull request from `h6-words-gate` to `main`, verified by `ci-gate` on its head. MAWS's H5 (MAWS #1008) waits for the sminos version it ships in; nothing in MAWS changes here.

## Constraints on every milestone

- **Binding, from the composite.** Section 4: a key known is answered with what was first answered, before anything about the session as it now stands is read; the door remembers a key for longer than 30 days (`sminos_doors.KEPT`, 45 days). Section 5: the member's standing, the device's listing and the signature are the machine's endpoint's to check, before the door and again when held words are delivered; a reply reaches a session only on that check, "and never otherwise". sminos checks none of them and trusts no field of the proof.
- **Binding, from sminos's own designs.** A wake carries no one's words (the channels-and-threads design, D2), and sminos never starts a session MAWS runs. A release must be safe beside an older copy on the same machine and in the same org (that design's D7): here that means a copy of before this version can neither deliver a reply nor settle one.
- **FV3's K1 to K5, K9 and K10 hold as written there**, for this door as for that one: the intent before the effect; the key's states; one lock a door; what is a verdict and what is no answer; an apply looks for its own effect first and answers from what it finds; a negative read is believed only when it is whole.
- **No reply is handed over without the endpoint's word for that hand-over** (G4). No path delivers one by a rule of its own: not a machine that is not cut over, not a receipt prepared earlier, not a fallback route.
- **The door refuses a session and nothing else of its caller**, as `sminos channel act` does.
- **A delivered frame's first line keeps its form.** `[sminos chat <project> <ref> from <sender> → <target>[ | unread N]]` is matched whole by to-human's mod (`to-human/hooks/mods/to-human.tsx`, `SMINOS_FRAMES`) and by MAWS (`peer-envelope.ts`, `tail.ts`).
- **Version.** sminos is bumped once on the branch, to the next minor version `main` has not taken (1.83.0 when execution began: `main`'s 1.82.0 is the question sheet's C7, merged into the branch at its start), with `scripts/bump-version.sh --plugin sminos <version>` in the first commit that changes a shipped file; if `main` has taken the number by the merge, bump again. (By M2, `main` had taken 1.83.0 for Peers S1 and Peers' PR B had claimed 1.84.0: `origin/main` is merged last, before the pull request, and the bump goes to the next number free then, 1.85.0 at least.)
- **Tests** are hermetic, under `sminos/tests/`, each new file added to `run-sminos-tests.sh` in the part that holds its nearest neighbour (`test_words.py`'s for M1 and M2, `test_channel_act.py`'s for M3), or no gate runs it. A cut is a patch that raises where the process would have died, never a seam in the shipped code. `sminos/tests/endpoint_standin.py` is sminos's own and learns `press?`; `sminos/tests/rl10-conversation.json` is MAWS's fixture and is not edited (its welcome lists no `press`, so its replay sends nothing new).
- **The idle gate.** `sminos-idle` bounds the daemon's Python calls a second and has little room (`docs/doperpowers/TECH-DEBT.md`, "The idle gate's margin"). A pass over the reply store costs one stat while the store has not changed.
- **Not touched by any milestone:** MAWS; the Task Board's and the sheet's doors; `sminos channel act`; what `say`, `send` and every log event's delivery do today (`deliver_next`, `deliver_verdict`, `words_due`, `_owed`); the wake (`sminos_wake.py`, `wake`, `resume_session`); the shapes of today's RL10 frames and sminos's hello; a session's delivery record, which a reply's delivery neither reads nor writes for the reply; the shape of a receipt. *One departure, taken at the branch review and ruled by the composite's writer:* a receipt's release reported for an attempt whose push was never noted (its deliverer died after the inbox write) is honoured, for a log's event as for a reply, so a pointer goes where the body used to be written a second time: strictly fewer duplicates, and the inbox write it points to has completed (`sminos_holder_deliveries.plan`).

## Decisions settled at authoring

Each is this gate's own. The composite delegates "how a reply is keyed in sminos, and for how long" (its section 17).

**G1. A reply is kept in a store of the door's own, and never in a project's log.** `$SMINOS_HOME/doors/words/replies/`, one file a reply (§3). Nothing of it is appended to any log. *Why:* a log event addressed to a session is delivered by every copy of sminos on the machine (`_owed` selects by `to`, whatever the kind), under the rules that copy has. A reply recorded as this machine's own `human` event is, to a copy of before this version, a terminal's words: it is pushed with no check on a machine that is not cut over (and undoing a cutover is supported), and on a cut-over one it is asked about by the rule for a terminal, which an endpoint of before H5 answers by the machine's owners with no signer read. A session's own hooks run the copy the session started with, so such copies run. A store no earlier copy reads is one no earlier copy can deliver from, or settle past. *What it costs:* a reply is not in the project's log, so `sminos chat` and what the hub carries of the project do not show it; the hub's own record of the press and the session's transcript do. *What it removes:* the proof in a log the hub and a git remote carry; the choice of an audience stream, and a writer that waits for its head.

sminos's push primitives are reused as they are, by handing them the reply's event (§3): an object in an event's shape, under a writer of its own (`<machine>/press`) and a number the store gives it, so the bridge's key and a receipt each name the reply as they name any event, apart from every writer a log holds. The event is made once, when the reply is, and written whole into the reply's file; every delivery hands over that object and none builds it again. *Why frozen:* a receipt is found by the event's project, session, writer and number and is held to the event's hash, and the planner drops a receipt whose hash does not meet before it looks at whether it was admitted. An event built at delivery from the machine's name and the session's alias as they are then would, after either was renamed, turn an admitted receipt into a new delivery of the whole text.

What is owed, tried, held, handed over and settled of a reply is in its file alone (§3). A session's delivery record keeps a settled prefix a writer, which a later reply's number would move past an earlier one; nothing of a reply's state is read from it or written to it.

**G2. The proof travels with the reply, in its file,** from the door's write to the settlement, and is sent whole in every `press?`. It is erased, with the text, when the reply is settled.

**G3. The proof is an opaque string.** 1 to 524,288 characters of `[A-Za-z0-9+/=_.-]`, whatever the endpoint encodes in it; a press is at most 256 KiB (`STORE_PRESS_MAX_BYTES`), which fits in base64. A string of that alphabet passes through every JSON reader and writer byte for byte. sminos reads nothing in it.

**G4. The endpoint's word is asked for every hand-over, and carried out as given.** Before a reply's text is handed to a process, the uplink asks `press?` (§4) and sminos acts on the answer to that ask and no other: `words` hands it over as the owner's and wakes a stopped thread for it first; `peer` hands it over as a peer's frame; `refuse` hands over nothing, wakes nothing, and settles the reply `refused-words` with a line in `daemon.log`. A word is good for the one delivery it was asked for, and it is leave to hand over, never a report: after it sminos still reads the hold afresh, finds a route, and may hand nothing over. In particular:

- *A receipt is the delivery's identity, never its permission.* A reply for which a receipt was prepared and not admitted, whose next step is a push (`holder_owed`'s `HOLDER_RETRY`: its process is gone, or the push never left), is asked about again, and the push goes under the new word. Today a receipt keeps the word it was prepared under and a retry pushes under it (`plan`'s `words`, `words_of`); for a reply's event the word given with the call replaces the kept one, and a `refuse` drops the receipt. A receipt that was admitted settles the reply as delivered, as today: its text reached the model.
- *No word, no hand-over.* A machine that is not cut over has no endpoint to ask, so a reply waits there; no code path delivers one on the writer's name or the machine's ownership.
- *A stopped thread is woken only after the word,* by the delivery that follows it, so a reply the endpoint refuses starts no process.

Which word the endpoint gives when the proof no longer holds is H5's rule. The owner was asked, and this document builds on the answer recommended to them, theirs to confirm: `refuse` where the signer is gone, `peer` where only the leave to converse was lost ("For the composite's writer", 2). sminos carries out either.

**G5. `press?` is a frame of its own, asked only on a link whose own welcome lists `press`.** *Why a frame of its own:* an endpoint of before H5 ignores a frame it does not know (`link.ts`, the `default` of its switch) and so can give no word; asked `words?` about the same reply it would answer by a rule that reads no proof. *Why the link's own welcome:* the capability must be the socket's that takes the ask. The welcome kept on disk can be an earlier link's (`welcomed_rl10` goes on when keeping it fails), so the uplink reads the bit from the welcome of the link it holds, as it reads `reach` (`self.reach`), where it chooses what to ask and again where it queues the ask. The door reads no welcome at all: a kept refusal must not rest on a file that can be stale either way. A reply no endpoint can be asked about waits, said once in `daemon.log`.

**G6. One reply a key, found by its key, durable before its answer.** The intent is `{"project": <id>, "session": <id>, "thread": <id or null>}`. A reply's file is named by its key, `replies/<key>.json`, and the apply looks for its own effect (K9) by reading it: there and holding this key, the reply was recorded; not there, it was not (a reply's file is created whole, by a rename); there and unreadable, or holding another key, no answer (K10).

The reply's number is given when it is published, not when it is planned: under the door's lock the apply takes the next number from the store's counter (written durably before the number is used, and never giving one twice), makes the event with it, and writes the file. *Why then:* a number kept in an intent can be published after a later one. Key A reserves 1 and dies; key B publishes 2 and is delivered; A, recovered, would publish 1, which the bridge of that session's process takes for a repeat (a key at or below its mark for that writer is dropped unsubmitted), so A would be answered `applied` and never arrive. Numbered at the write, a recovered reply is always the newest.

Durable, in this order: the file written and synced, renamed into place, `replies/` synced; then the verdict returned for `sminos_doors` to keep. A reply found already there is answered for only after `replies/` has been synced again, under the lock: the first call may have died between its rename and that sync, and a readable file is not yet a durable one. A sync that fails is no answer. *Why durable here, where FV3 took an append as it is:* a channel act lost to a power cut is one the owner sees undone and presses again; a reply whose key answers `applied` for 45 days with nothing left to deliver is a lost message nobody is told of. The syncs are of the one file and its directory.

**G7. A line names a session, and the door addresses that session alone.** The endpoint judged the pressing member's leave to speak to the session the press names, and the proof binds that session. So the reply is for it and for no session that came after it. The plan resolves it on this machine's records, each read strictly (K10), and refuses, each a kept verdict in sminos's words and each a proven fact: a session no record and no row of this machine knows; one on another machine ("… is on …"); a thread that has ended; a session its thread has left ("its thread has gone on in another session: reply again from the page, which shows the one it holds now"); a session that is a member of no project; a session that is no thread, runs no process and is not released (MAWS runs it, sminos starts no such session, and nothing would ever deliver the reply).

A read that cannot tell is no answer, never a refusal: a record, a registration or a log's file that is there and unreadable, a lane that cannot be read. The door chooses no audience and reads no welcome, so neither can refuse a key for good.

Where a later delivery of the line finds its intent and no file, the apply writes only while the intent still stands (the session still its thread's current one, still a member of that project); otherwise it answers `refused` in the words above.

**G8. The answer is how the session stood when the reply was recorded, written with the reply.** Immediately before the file is written the apply looks, and writes what it saw into the file as `taken`, in the same durable write:

| `delivery` | when, in this order | `words` |
|---|---|---|
| `held` | `hold_now(session)` is one of `HOLD_WORDS`' reasons; `hold` names it | `held_line(why, session=…)`: for `lane`, `LANE_LINE` word for word; for any other reason its closing "else it stays in the log" is "else it is not delivered", since a reply is in no log (G1, G14) |
| `running` | a process holds the session (`running_now`) | "recorded: its session runs, and gets this once this machine's endpoint has passed it" |
| `waking` | neither: a stopped thread that sminos wakes, now or once a hold that passes by itself has passed | "recorded: its session is stopped, and is woken for this once this machine's endpoint has passed it" |

The verdict is read from the file's `taken`, on the first delivery and on every later one. So a call that died after the write answers, when the line comes again, what it would have answered then, whatever has become of the reply since; and a verdict once kept never changes (K2). *Why "waking" and not "woken":* the wake follows the endpoint's word (G4), which comes after the door has answered.

**G9. The digest covers what the owner signed.** A line's digest (K2) is taken over the line without `press`. `press` is what the machine adds around the signed line (the hub's time, the proof's encoding); the same press handed again by a MAWS that encodes its proof otherwise must meet its first answer, not `key-reused`. `sminos_doors.serve` gains the one parameter this needs (§6).

**G10. The pressed time is said only for a late reply.** A reply delivered in under five minutes is the owner's text as given, with the usual frame and any wake line. At five minutes or more the text closes with one paragraph of sminos's own, one empty line after the owner's text:

    [sminos] A note from sminos on this machine, not from the sender above: the message above was written on 2026-12-04 at 09:00 UTC, and reached this session when it could be delivered.

Where the push also carries a wake's line, there is still one paragraph and one `[sminos] `: the wake's line as it is today, a space, and "The message above was written on 2026-12-04 at 09:00 UTC, and reached this session when it could be delivered." The time is `press.at` to the minute, in UTC; where `press.at` is after the time the door recorded the reply it is that time (the hub's clock ran ahead, and a note must not say words were written after they were recorded: C10's rule for an answer's age, the two compared as the strings they are). *Why a closing note:* the first line is matched whole by three readers (Constraints); `[sminos] ` at a line's start is sminos's alone (`sender_text`); `frame_landed` finds a frame by its first line with the text directly after it. *Why one paragraph:* MAWS reads exactly one closing `[sminos] ` paragraph as sminos's note (`peer-envelope.ts`, `SMINOS_NOTE`), and a second would be drawn as the sender's own text. *Why it does not say who wrote it:* the same text is handed over on the endpoint's `peer`. The note is composed where the wake's line is (`sminos_control.push_live`), which every route passes.

**G11. A `press?` that goes unanswered counts nothing.** The ask is dropped at its deadline and made again, as a `reach?` is (`expire_asks`), said once in `daemon.log`; no attempt is counted and the reply is never given up for silence. An endpoint answers nothing about a press until it has read the org's state afresh on its present link (the composite's section 5, rule 2), and a Mac that wakes off the network with a reply due must not lose it.

**G12. The verb, and the set.** `sminos words act` (`reply` is taken: `sminos reply` prints a seat's latest text). The line, the verdict and the `press?` frame are published as `sminos/types/words/` (§7), with `sminos words act --set` for a machine to tell a sminos with no door from a door that refused its lines.

**G13. Never twice.** A reply reaches a process by one of three routes, and by no other: under a receipt, to a process that takes them; through the bridge's `deliver`, for `words` to any other process; as an inbox frame, for `peer` to any other process. The supervisor's `reply` is never used for a reply and `words` never falls back to the inbox: where the bridge declines or there is none, the hand-over failed before anything reached the session.

None of the three stops a second copy of the text by itself. The bridge's key stops a repeat only within one process's life; the inbox stops none; and a receipt is admitted once, but its frame can be written to the inbox twice (a deliverer that dies after the write and before it notes the push writes the same receipt and attempt again, and the session holds two rows). So every hand-over that carries the reply's text is marked in the reply's file, durably, immediately before the write (`handing`), whatever the route. The mark is taken off only by a failure that proves nothing reached the session (the push raised before it wrote), or it ends in a settlement. A delivery that finds the mark never writes the text again:

- with no receipt, it settles the reply `sent?`: it may have arrived;
- with a receipt, it reconciles the receipt and nothing else: admitted, the reply is settled delivered; not admitted while the process it was handed to still holds the session, it waits; a retry that carries no text (the receipt's pointer to a row the conversation already holds, `holder_wake`) goes as today; once that process is gone and the receipt was never admitted, the reply is settled `sent?`.

*The cost:* a deliverer that dies after the mark and before the write leaves a reply that did not arrive, settled as uncertain. The other choice delivers some replies twice, and the owner's rule for this gate is once.

**G14. A reply's end without a delivery.** A pass settles, with no ask and nothing handed over: a reply whose session is no longer a member, or no longer its thread's current session (`ended`: a retire, the three-day rule, a release ended, a thread that went on); and a reply recorded more than `sminos_doors.KEPT` ago (`expired`: its key is about to be forgotten, and the endpoint takes no press older than 30 days). A settled reply's file keeps its key, its `taken` and how it was settled, and loses its text and its proof; the same pass removes the file once it is older than `KEPT`, when its key has left the ledger.

**G15. A delivery that handed nothing over leaves the reply owed.** What a reply's delivery makes of what the push primitives return is this table's, and not `_conclude`'s, which settles a `recorded` for a log's event:

| the delivery | the reply |
|---|---|
| the endpoint's `refuse` | settled `refused-words` |
| its receipt admitted | settled `sent` |
| handed over (`sent`, `woken`) | settled so |
| handed over, no answer after the write (`sent?`, `woken?`) | settled `sent?` |
| under a receipt, awaiting its admission | owed, the mark kept (G13) |
| held (`held:<why>`) | owed, no attempt counted, the mark off |
| failed before anything was written | owed, the mark off, one attempt counted; settled `failed` only after at least 60 attempts and 10 minutes since the first failure; failed pushes are asked again after 1, 2, 4, 8, then 10 s |
| nothing handed over and no failure (`recorded`: no process answered, an inbox that was not there) | owed, the mark off, no attempt counted; asked again at the same pace as a failed push |

A reply is settled without a hand-over only by G14's ends, each read afresh, never because a push found no one. *Why:* a session MAWS runs has no hold while it is not released, so its inbox gone for a moment between the ask and the push comes back from `push_member` as `recorded` with nothing sent, and settling that would lose the reply in silence. The attempts are counted in the reply's file.

## Interfaces and Dependencies

### §1 · A line

Read as `sminos_doors.read_lines` reads one: UTF-8, one JSON object a line, 1 to 50 a call, every line checked before any is applied. Exactly these fields:

    {"v": 1, "key": "<lower-case UUID>", "act": "reply", "session": "<session id>", "text": "…",
     "press": {"at": "<YYYY-MM-DDTHH:MM:SS.mmmZ>", "proof": "<G3's string>"}}

`text` is 1 to 20,000 characters with no lone surrogate (the Task Board's bound for a body); it is taken as given, and a `@tag` in it addresses no one. `press` is an object of `at` and `proof` alone. The owner signs `v`, `key`, `act`, `session` and `text` as their press's line; the machine adds `press`, `at` being the time the hub recorded the press (`StoredPress.recorded`).

### §2 · A verdict, and the door's exits

One compact JSON object a line, its keys in this order: `v`, `key`, `act`, `verdict`, `delivery`, `hold`, `reason`, `words`.

| `verdict` | further fields | when |
|---|---|---|
| `applied` | `delivery` (G8), `hold` only with `held`, `words` | the reply is recorded for the session |
| `refused` | `words`; `reason` only for `key-reused`, `sminos_doors`' own, which is not kept | G7's refusals |

`sminos words act --set` reads nothing, takes any caller, and prints `{"v":1,"door":"words","set":1,"acts":["reply"]}`. Exits are `sminos channel act`'s: 0 when every line was answered; 2 for input that is no line; 3 for a caller that is a session, before standard input is read; 75 when the door's lock was not had; 1 for no answer (K4, K10, G7).

### §3 · A reply, and its event

`$SMINOS_HOME/doors/words/replies/<key>.json`, mode 0600, created whole and replaced whole (a synced temporary file, a rename, the directory synced), and `replies/next`, the counter, written the same way under the door's lock. Every write of a reply's file is made under its session's delivery lock (the lock `deliver_verdict` takes), the door's first write and its look included; the door takes that lock inside its own, which stays the outermost (K3).

    {"v": 1, "key": "<the line's key>", "project": "<id>", "session": "<id>", "thread": "<id>" | null,
     "at": "<the door's time>", "press": {"at": "…", "proof": "…"},
     "event": {"kind": "human", "writer": "<this machine's name then>/press", "seq": <n>, "ts": "<at>",
               "from": "human", "to": [{"session": "<id>", "alias": "<its alias then>"}], "text": "…",
               "press": {"key": "…", "at": "…"}},
     "taken": {"delivery": "running" | "waking" | "held", "hold": "<why>", "words": "<the verdict's words>"},
     "attempts": <n>, "firstFailure": <epoch seconds, once a push failed>,
     "handing": {"at": "…", "route": "receipt" | "bridge" | "inbox"},   only while a hand-over is marked (G13)
     "settled": {"at": "…", "outcome": "<G15's>"}}                      once settled; `event.text` and `press.proof` are then gone

A reply is owed while it has no `settled`. `event` is written once and never rebuilt (G1): what is handed to the push primitives and to the receipts is that object, whatever the machine and the session are named by then. A session's owed replies are delivered in the order of `event.seq`, the first one at a time.

*As built (M1):* `taken` keeps the verdict's `words` as well as `delivery` and `hold`, since `held_line` reads the machine's ceiling when it is called and a verdict rebuilt later could differ (K2); the door's verdict reads `taken.words`. The counter starts at 1 where `replies/next` is absent, and is `Unreadable` (no answer) where it is there and unreadable; `publish` refuses a key that already has a file. The delivery's G13 mark reaches the push primitives through a registry keyed by the event, as `reach_permit`'s is, and `_routes` refuses a reply's event with no mark registered. The store is read strictly and fails closed: one unreadable reply file stops every reply's delivery, said in `daemon.log` (a home broken on purpose, "Limits accepted"). The member handed to the primitives is the project view's, or one built from the reply where the view omits a session whose strict membership is still `joined` (after a machine rename, say).

### §4 · `press?`, and what the endpoint must do (H5's side, stated for the set's README)

    sminos → endpoint   {"t": "press?", "id": "<an ask's id>", "project": "<id>", "session": "<id>",
                         "reply": {"key": "…", "text": "…", "at": "<press.at>", "proof": "…"}}
    endpoint → sminos   {"t": "press", "id": "<the ask's id>", "verdict": "words" | "peer" | "refuse"}

sent after the session's `member` frame, as a `words?` is. One ask is out for a session's reply at a time. An answer to no ask held, or naming no verdict, is no answer.

- The endpoint lists `press` among its welcome's capabilities once it answers `press?`.
- It answers from the proof and from the org's state as it is at that moment: the signature and the certificate, the device's listing, the member's leave to converse with `session`; that the proof's own line names this `key`, this `session` and this `text`. It gives no answer while it may not judge a press (the org's state not read afresh on this link).
- Its `peer` is also its admission of the text as a peer's message into that session (what `reach?` asks of an event): sminos asks nothing more before the frame.
- **Its answer is authorization and nothing else.** After `words` sminos may still find the session held, find no bridge, or have the bridge refuse later; the bridge's own success says the text was submitted, not taken in. The endpoint must not show its answer, or the fact that it was asked, as the reply having arrived. What a page shows of a reply is the door's verdict (`running`, `waking`, or `held` and why) and nothing later.
- It runs the door with no session variable set, one line a reply, and takes each line of standard output as that line's receipt.

### §5 · What a released session's listing says

`sminos owed --lane --json` and `$SMINOS_HOME/released/held.json` (`sminos/types/released/`, version 1, unchanged in shape) gain one entry for each reply owed to a session MAWS released: `session`, `project`, `key` the reply's event's (`<writer>:<seq>`, as its file holds them), `kind` `say`, `owed` the reply's `at`. MAWS runs a released session when something is listed for it, and a reply must be something.

### §6 · What the code gains

- A module for the store (`sminos_words.py`): a reply published (the counter, the event, `taken`'s look, the durable write), read strictly, listed; the attempts, the mark and the settlement of §3.
- `sminos.py`: a reply delivered on the endpoint's word, in `deliver_verdict`'s order over a reply in place of a log's event (the delivery lock; the reply still owed and the first of its session; G14's ends; a mark found, G13; `holder_owed`; `refuse`; the hold read afresh; G13's mark; `holder_push` under the word; G15's table), with the reach permit for a `peer` (§4), and with nothing kept for the hub and nothing written to the session's delivery record; the `words` verb's parser entry, usage line and help.
- `sminos_control.py`: `_routes` keeps a reply's event to G13's routes; `push_live` composes G10's note with the wake's line.
- `sminos_holder_deliveries.py`: for a reply's event, `plan` takes the word given with the call over the one a receipt keeps (G4).
- `sminos_uplink.py`: `press` read from the link's own welcome; the pass that asks `press?`; its answer's handler; a deadline that counts nothing (G11).
- `sminos_daemon.py`, `sminos_release.py`: the pass that settles G14's ends; §5's entries.
- `sminos_doors.serve(door, lines, plan, apply, order, signed=None)`: `signed(line)` gives the part of a line its digest covers; None is the whole line, as today, and `sminos channel act` passes none.
- `sminos_words_act.py`: `cmd`, `check_line`, `plan`, `apply`, `set_line`, as `sminos_channel_act.py` has them.
- `sminos/CLAUDE.md`'s table, `sminos/skills/sminos/scripts/CLAUDE.md`'s module list and `sminos/types/released/README.md` (§5's sentence).

### §7 · The published set

    sminos/types/words/
      README.md                       what the set is; §1 to §5 as a reader of another repository needs them
      MANIFEST.json                   {v, version: 1, files: {path: sha256}, digest}, as sminos/types/channel-act/'s
      schema/act-line.schema.json     §1
      schema/verdict.schema.json      §2, and what --set prints
      schema/ask.schema.json          §4's two frames
      examples/lines.json, verdicts.json (one of each `delivery`, and a refusal), invalid.json, asks.json,
               note.json (G10's paragraph, alone and after a wake's line, each with what it was made from)

The version-1 set is pinned: its paragraph and examples describe the late note's form. G10 now determines whether that note appears. No change to the wire or the set number.

Written by `sminos/tests/words-contract.gen.py` from this document, never from the door's output (`--check` compares the committed set byte for byte); held by `sminos/tests/test_words_act_contract.py`. The schemas keep to the subset `sminos/tests/sheet_schema.py` reads.

## The acceptance, by clause

G-words' acceptance in the composite, each clause with what shows it; A5 to A8 are what this document adds to it. All run with no session, on a home cut over to sminos's endpoint stand-in, whose welcome lists `press`, with stand-ins for the bridge, a background job's supervisor and the inbox that count what they receive.

- **A1. Applies a key once.** The door run twice with one line: two equal verdict lines, one reply file, and a second run that writes nothing (the store's and the ledger's bytes equal). The door cut after the reply's write and before the verdict is kept, then run again: one reply, the same verdict, and the reply's file and its directory synced before the ledger's write that keeps the verdict. Cut between the file's rename and the directory's sync, then run again: the directory is synced before the verdict is printed, and with that sync failing there is no answer and the key stays begun.
- **A2. Remembers it longer than 30 days.** With the clock moved 31 days on, the same line answers the kept verdict and writes nothing.
- **A3. Answers whether the session ran, was woken, or holds the message and why.** Three sessions: one a process holds (`running`); a stopped thread sminos wakes (`waking`); a session MAWS released (`held`, `hold` `lane`, `words` equal to `LANE_LINE`). And a thread whose directory is gone: `held`, `cwd`, in `held_line`'s words. The door cut after the reply's write for the released session, the session then run again and the reply delivered, the same line sent again: `held`, `lane`.
- **A4. Carries the press's proof, so that held words are checked again at delivery.** A reply held for a released session, the session then run again: the stand-in is asked `press?` then and not before, with the proof the door was given. On `words` the reply reaches the session as the owner's; on `peer` as an inbox frame; on `refuse` nothing reaches it, the reply settles `refused-words`, and for a stopped thread no wake is launched. A stand-in that answers `words`, then, for a receipt prepared and not pushed (the delivery cut there), the session released and reopened in a terminal, `refuse`: asked again, nothing handed over, no wake.
- **A5. Never twice, across a hold.** A reply held `lane`, delivered when the session is run again as MAWS runs it (a process that takes receipts) and, in a second case, by a terminal's resume: the receiver counts one in each. The delivery cut after the bridge took the text and before the settlement: the next passes hand over nothing more, the receiver counts one, the reply is settled `sent?`. Under a receipt, the delivery cut after the inbox write and before the push is noted (the cut `test_holder_deliveries.py` makes for a log's event, where two frames are expected): the receiver counts one body, whatever admissions are reported, and the reply settles when the receipt is admitted, or `sent?` once its process is gone. No case hands anything to the supervisor's stand-in. The same line sent to the door after any of these: the kept verdict, nothing written, asked or handed over.
- **A6. No copy of before this version, and no machine without an endpoint's word, delivers a reply.** With a reply owed: the copy of sminos at `7eb69d504` (extracted as `test_channels_say.extracted` extracts a revision) runs its delivery pass and its uplink against a stand-in that lists no `press` and answers `words` to every `words?`: the receiver counts none and the reply is still owed. The cutover undone (the identity file removed, as `sminos_rl10` undoes one), that copy's passes and this version's: none. This version's uplink reconnected to a stand-in whose welcome lists no `press`, with the kept welcome on disk still listing it and the write that would keep the new one failing: no `press?` is sent.
- **A7. For a late reply the session reads when it was written.** The delivered text is the owner's text, then only if late G10's paragraph, the time `press.at`'s; with `press.at` an hour after the door's time, the time is the door's. For a reply that woke its thread, delivered as an inbox frame: read by a port of MAWS's `SMINOS_NOTE` and `SMINOS_REPLY_LINE` (the patterns copied into the test with their path and MAWS commit), the body is the owner's text exactly (the frame carries no reply line: `send_frame`'s names the sending session, and a reply, like every `<machine>/human` frame, has none; the ported `SMINOS_REPLY_LINE` finds nothing to cut); the owner's text is exact save that a line starting `[sminos] ` is escaped as every sender's is (`sender_text`), so the note stays sminos's alone and the note holds both facts. The first line has its form, and `frame_landed` finds the frame.
- **A8. A caller that is a session is refused**, exit 3, standard input unread, nothing written.
- **A9. Nothing sminos says reads as arrived.** `words`, then no bridge; and `words`, a hand-over, then the bridge's late refusal: the door's verdict for the key is what it was, no project's `outcomes.jsonl` gains a line, and the link's stand-in was sent nothing for the reply but `press?`.

## Plan of Work

### M1 — The reply store, and a reply delivered on the endpoint's word

**At its end:** sminos can keep a reply and, given the endpoint's word for it, hand it over by G13's routes with G10's note, mark and settle it, or leave it held. No door and no ask yet: the suite writes a reply through the store and calls the delivery with a word.

**Touches:** new `sminos_words.py`; `sminos.py` (the delivery); `sminos_control.py`; `sminos_holder_deliveries.py`; new `sminos/tests/test_words_reply.py`.

**Exposes:** §3; the delivery `(reply, word) -> outcome`; G10; G13.

**Decisions.**
- The delivery follows `deliver_verdict`'s order for a reply and differs in five things: where the event comes from (the reply's file, as frozen); G14's ends before anything else; G13's mark before every hand-over of the text, and what finding the mark means; G15's table in place of `held_decided` and `_conclude`; and no outcome kept for the hub.
- The mark is written after the last check that can still stop the push without one (the hold, the peer bound, a receipt's plan) and immediately before the write that carries the text, on every route. A `SendFailed("before")`, a hold that stops the push and a push that found no one take it off; a `SendFailed("after")` settles `sent?`. Where the primitives as they stand make that write deep inside (`holder_carry`'s under a receipt), the mark's write is given to them to call at that point; it is not made early by the caller, since a plan that only waits must leave no mark.
- `_routes` knows a reply's event by its `press` member under the `press` writer, and for it: a marker's path as today; `words` by `deliver` alone, a decline or no bridge raising `SendFailed("before")`; `peer` by the inbox. Today's guard stays in force for it: a `human` event with no word is pushed by nothing on a cut-over machine, and the delivery never calls without a word anywhere.
- For a `peer`, the delivery holds the reach permit for that one push (`reach_permit`), the endpoint's `peer` being its admission (§4).
- Pitfall: `wake_member`, `holder_owed` and `holder_push` read the session's membership, thread, reach and receipts, and nothing of a log for the event they are given; a primitive that writes a hold's mark into the session's delivery record under the event's writer is not called for a reply, or its write is kept out, so that record gains no entry for a reply (Constraints).
- Pitfall: `holder_wake`'s pointer frame and a receipt's retry go through `push_live` too; the age for the note is judged there for each push.

**Does not touch:** `deliver_verdict`, `deliver_next` and what they do for a log's event; the supervisor's code; a receipt's shape.

**Proves:** A4's three words and its receipt case, A5's deliveries and its cut, A7, each with the delivery called directly. Beyond them, one line each: the machine renamed, and in a second case the session's alias changed, between a receipt's admission and the next delivery: the reply settles delivered and no second frame is written; a `words` whose push finds the inbox gone (the peer removed after the word is given) leaves the reply owed with no attempt counted, and the next delivery hands it over once; a `words` to a process with no bridge, and to one whose bridge declines, hands nothing to the inbox or the supervisor, counts an attempt and leaves the reply owed; a mark found with no settlement and no receipt settles `sent?` and hands over nothing; a mark found with a receipt not admitted, its process alive, hands over nothing and waits; a `peer` cut after the inbox took the frame hands over nothing more; a reply whose session is retired, and one whose thread went on, settle `ended` with nothing handed over; a settled reply's file holds no text and no proof; the second reply of a session waits for the first; a hold found at the delivery leaves the reply owed with no `handing` mark (G15), nothing in the delivery record, and no attempt counted; an ordinary `human` event of a terminal's is delivered as before, the supervisor and the inbox fallbacks included (the existing words, wake, release and delivery suites pass unchanged).

### M2 — The asks, the passes and the listing

**At its end:** a reply in the store is asked about when its session can take it, on a link that lists `press`, and delivered on the answer; an unanswered ask costs nothing; G14's ends are settled; a released session's reply is listed for MAWS.

**Touches:** `sminos_uplink.py`; `sminos_daemon.py`; `sminos_release.py`; `sminos/tests/endpoint_standin.py`; `sminos/types/released/README.md`; new `sminos/tests/test_words_asks.py`.

**Consumes:** M1's store and delivery. **Exposes:** §4, §5; G5, G11, G14.

**Decisions.**
- A reply is asked about when it is its session's first owed, the session is not held (`hold_for`, and again afresh before the ask is queued, as a `words?` is), and no receipt of it awaits its admission. A receipt whose next step is a push does not keep it from being asked (G4).
- `press` is the Link's, set from each welcome as `self.reach` is and false until one; it is read where the pass chooses and where it queues. What `sminos_audience` keeps on disk is not read for it.
- The answer's handler carries the word out at once, as `on_reach` does, and a reply no longer owed, or no longer the one asked about, is no delivery.
- Left by M1 for this pass: a reply's receipt is removed only by the reply's settlement (`sminos_holder_deliveries.sweep` looks events up in the session's delivery record, which holds no `/press` writer), so a death between the settlement and the removal leaves an inert receipt that this pass removes; a receipt admitted is settled here, not by the log pass the bridge's `admit` nudges; and a reply whose project is no longer registered is no delivery in M1 and is settled here (`ended`, the project being gone).
- The settling pass and the listing run in the daemon's tick, where the release's own listing is written, and read the store only when it changed (Constraints, the idle gate).

*As built (M2):* the daemon's settling goes through M1's delivery with no word (`deliver_reply(key, None)`), which settles G14's ends and a found mark and never asks or hands over; a receipt's mark is asked about only when its next step is the pointer. The reply pass runs on a change of the store, on a nudge while a reply is owed, and every 60 s (its `ended` check reads every log, too much for each tick), so an expiry, an `ended` or an admission settles within a minute. The store's listing is cached on `replies/`'s stat, read again within 2 s of its mtime (a coarse clock). A reply whose project is no longer registered settles `ended` without the delivery lock, which would register the project again. A settled file older than `KEPT` is removed under the door's lock, and only when the ledger holds no entry for its key. A reply owed to a released session keeps the release mark. The stand-in answers `press?` only while it lists `press` and holds the session's `member` frame. A6 extracts `7eb69d504` from git as `test_channels_say.extracted` does. *For M3's rig:* a checkout with no `.smns` resolves, once cut over, to the machine's own project, so a rig re-reads its project after the cutover.

**Does not touch:** `ask_words` and `words?`; the hello; what the listing says of a log's events.

**Proves:** A4 and A5 through the asks, and A6. Beyond them: 61 unanswered asks leave the reply owed with no attempt in its file; a held session is asked about nothing, and is asked the moment its hold ends; an answer that names no verdict, and one to an ask no longer held, deliver nothing; a reply is not asked about while its receipt awaits admission, and is settled when the receipt is admitted; a reply for a released session is in `sminos owed --lane --json` and in `held.json`, valid against the released set's schema, and leaves both when it is settled; a reply older than `KEPT` is settled `expired`; `tests/rl10_conformance.py` replays MAWS's conversation as before.

### M3 — The door, its set, and the acceptance

**At its end:** `sminos words act` is served as §1 and §2 say, once a key through any interruption; the set is published; the acceptance is run as written.

**Touches:** new `sminos_words_act.py`; `sminos_doors.py` (`serve`'s `signed`); `sminos.py` (the verb, the help); the two `CLAUDE.md` files; new `sminos/tests/test_words_act.py`, `words-contract.gen.py`, `test_words_act_contract.py`; `sminos/types/words/`; `sminos/tests/test_doors.py` for `signed`; `docs/doperpowers/TECH-DEBT.md` ("Limits accepted").

**Consumes:** M1's store; M2's asks, for the acceptance.

**Decisions.**
- The apply's order is K9's: the key's file first; found, `replies/` synced and then its `taken`, nothing else; a proven absence, then G7's checks as they stand now, the number, the look, the durable write, a nudge of the daemon.
- Every read that resolves the session is a strict one (`sminos_threads.get_strictly`, `sminos_records.read_strictly`, `sminos.membership_in_effect_strictly`, `last_project_strictly`, `known_project_strictly`, and the like FV3 left); where the thread that has had a session must be found, the tolerant `thread_of` is not used as it stands.
- A verb's refusal by `sminos.die` inside the door is a verdict, as `sminos_channel_act._said` makes it one; the door prints verdict lines alone on standard output.
- Pitfall: `test_channel_act*.py` hold `serve` to its present behaviour; `signed=None` must leave their ledgers byte for byte as they are.

*As built (M3):* the apply runs G7's checks again on every delivery and writes only while the intent still holds (the project or the thread moved: refused in G7's words). The door resolves a thread by a strict lookup of its own (seats, live and set-aside records, each read strictly) in place of `thread_of`; "on another machine" uses `sminos channel act`'s row lookup, and "no session" is said only after a strict read of every registration and log (FV3's logged race applies here too). A `sminos.die` inside the resolution is a refusal verdict; one inside the publish leaves the key begun. G7's refusals other than "gone on" are worded in the door. A2's "the ledger's bytes" is the key's entry: the daily prune (K5) rewrites the ledger's `pruned` stamp. A4 to A7 run M1's and M2's classes with the reply recorded through the door. What a schema of `sheet_schema.py`'s subset cannot say (a `v` of `1.0`, a lone surrogate, an impossible date) is in the set's README and held by the contract test; every `press?` the uplink sends is held to the ask schema, and `note.json` to `sminos.reply_note`.

**Does not touch:** `sminos channel act`'s acts; the Task Board's door.

**Proves:** A1, A2, A3 and A8; then the acceptance A1 to A9 through the door. Beyond it, one line each: cut after the intent and before the write, the second delivery writes once; cut after the counter's write and before the file's, the number is not used again; key A cut after its intent, key B then recorded for the same session and delivered, A sent again: A's reply is published with a number above B's and is handed over once; a reply file of the key that is there and unreadable, or holds another key, leaves the key begun, exit 1; the same line with another `press.proof` answers the kept verdict, and with another `text` answers `key-reused` with the ledger's bytes unchanged; a line for a session its thread has left is `refused` in G7's words, and nothing is written for the session the thread holds now, in the store or in any log; cut after the intent, the thread then gone on, the second delivery is `refused` and nothing is written; a session whose record is there and unreadable gives no answer, and the same key is applied once the record reads again; a session that is no thread, runs no process and is not released is `refused`; no project's log gains an event from any door call; every verdict the suite sees validates against the set's schema, every example line is taken and every invalid one refused; standard output holds verdict lines only.

## Limits accepted

M3 writes each into `docs/doperpowers/TECH-DEBT.md`, in that file's form.

- **At most once, and a narrow loss.** A deliverer that dies between marking a hand-over and making it leaves a reply that did not arrive, settled `sent?`; so does a receipt's frame written to a process that ends before it admits it (G13). Trigger: it is seen once.
- **A session with no bridge takes no reply as the owner's.** `words` goes by the bridge or under a receipt; a session that runs without the bridge mod counts failed attempts and the reply is given up after 60, as any push is.
- **A reply is not in the project's log** (G1): `sminos chat`, and what other machines read of the project, do not show it.
- **A held reply ends with its thread, and does not follow one that goes on.** A thread that cannot be woken ends after three days stopped; a thread that goes on in another session leaves the reply for the session it was signed for. Both settle `ended`, undelivered (G14), and the door has answered long before. A reply to a session MAWS released has no three-day end.
- **Of what became of a reply after the door's answer, only that it never arrived is told** (since doperpowers#1050): sminos lists such a reply by its key in `$SMINOS_HOME/undelivered/undelivered.json` (`sminos/types/undelivered/`), which MAWS shows under the reply. A hand-over nothing answered (`sent?`) is not listed, since it may have arrived, and an arrival is not told either: the bridge's success is only that the text was submitted.
- **A home broken on purpose gives no answer.** An unreadable record, registration or reply file leaves a key begun until it reads again or the press expires.

## Concrete Steps

From the repository's root, on the branch `h6-words-gate`. While iterating, one file at a time, each printing unittest's `OK`:

    python3 -B sminos/tests/test_words_reply.py                  # M1
    python3 -B sminos/tests/test_words_asks.py                   # M2
    python3 -B sminos/tests/test_doors.py                        # M3: serve's `signed`
    python3 -B sminos/tests/words-contract.gen.py --check        # prints: words-contract: digest <sha256>
    python3 -B sminos/tests/test_words_act_contract.py
    python3 -B sminos/tests/test_words_act.py                    # M3; its class Acceptance is A1 to A9

Before a milestone's commit is called done:

    scripts/bump-version.sh --since origin/main                  # exit 0 once sminos is above main's
    git commit …
    ci-gate                                                      # ends GREEN <run-url>

The door by hand, on any machine, with a session of its own from `sminos list --json`. No endpoint of today answers `press?`, so the reply is recorded and waits, and is settled `expired` after 45 days; the hermetic suite is the proof, and this shows the door's own answers:

    K=$(uuidgen | tr A-Z a-z)
    L='{"v":1,"key":"'$K'","act":"reply","session":"<a session id>","text":"go on","press":{"at":"2026-12-04T09:00:00.000Z","proof":"AAAA"}}'
    printf '%s\n' "$L" | env -u CLAUDE_CODE_SESSION_ID sminos words act
    {"v":1,"key":"<K>","act":"reply","verdict":"applied","delivery":"running","words":"recorded: its session runs, and gets this once this machine's endpoint has passed it"}
    printf '%s\n' "$L" | env -u CLAUDE_CODE_SESSION_ID sminos words act       # the same line again: the same verdict
    ls ~/.claude/sminos/doors/words/replies/                                  # <K>.json, and the counter
    printf '%s\n' "$L" | CLAUDE_CODE_SESSION_ID=$K sminos words act; echo $?   # refused on standard error; 3
    sminos words act --set
    {"v":1,"door":"words","set":1,"acts":["reply"]}

## Outcomes & Retrospective

**What was built.** `sminos words act`, the door a machine hands a signed reply to, answering once a key (`running`, `waking`, `held` and why), with the reply kept in a store of its own (`sminos_words.py`) that no older copy of sminos reads; a reply handed over only on the machine's endpoint's `press?` answer for that hand-over, by the bridge, an inbox frame or a receipt, marked before every write of its text; the daemon's pass that settles G14's ends and lists a released session's replies for MAWS; and the published set `sminos/types/words/`. A1 to A9 run through the door in `test_words_act.py`'s `Acceptance`; the hermetic suites (`test_words_reply`, `test_words_asks`, `test_words_act`, `test_words_act_contract`) and the whole gate are the evidence (`ci-gate` green on the milestones' heads and on the landing head).

**Against the purpose.** The owner's reply from a surface that is no terminal reaches the session once, on the endpoint's fresh word, with the time it was written if late. What the gate does not do: tell the page what became of a reply after the door's answer (by ruling), carry a reply in the project's log, or follow a thread that goes on. A reply waits on every machine until an endpoint of H5 answers `press?`; no endpoint today does.

**What the reviews taught.** Each milestone's review found orderings the plan's prose did not reach, and nearly all were of one kind: a decision taken on a read that could not tell (an inbox that did not answer, an engine record skipped, a snapshot from before a publish, a membership read by its newest event) treated as proof. The plan's K10 named the rule; the code needed it applied at every read a settlement or a refusal rests on, not only at the door. The other kind was identity: a word, a receipt or a mark must be bound to the frozen event, not to a key or a process that can change under it. What remains of the first kind is the reconcile's, older than this gate (#760).

**Departures.** A7's reply line (a reply has no sending session); a hold at delivery leaves no mark (G15 over M1's Proves); `taken` keeps its words; held words for a reply close "else it is not delivered"; a `peer` frame's sender is `press`; and the receipt-release fix reaches a log's event too (Constraints).

## For the composite's writer

Sentences of the hosted store's design that this gate makes false or incomplete, with the replacement proposed, and what H5 must know. None is edited from here. One reading of a binding sentence is taken as C10 took it: section 4's "a press is the owner's act, exactly as the door will take it" holds for the line the owner signs, and the machine adds `press` around it (the hub's time, the proof), which no signature covers and the door's digest leaves out (G9).

1. **Section 11, "A reply is a press": "its answer says whether the session was running, was woken, or holds the message and why".** The door answers before the wake, which follows the endpoint's word. *Proposed:* "its answer says whether the session runs, is woken for it, or holds the message and why (`delivery`: `running`, `waking`, `held` with `hold`; §2 of the words gate's execution document)".
2. **Section 5, "Words that are held": "checked again, as remote words are checked at delivery today".** The check is made on a frame of its own, `press?` (§4), which H5 answers and whose capability, `press`, it lists in its welcome; today's `words?` has no rule for a press and is not asked. **What a reply whose proof no longer holds becomes is the endpoint's word, and the owner's to rule.** They were asked, and this gate is built on the answer recommended, theirs to confirm: `refuse` where the signer is gone (the device removed or revoked, the member out of the org, a signature or a certificate that no longer verifies); `peer` where the device stands and the member only lost the leave to converse but may still message the session; no age limit of a day, since a press is good for the 30 days the composite gives it. sminos carries out either.
3. **Section 5, rule 2, at delivery.** An endpoint that has not read the org's state afresh gives no answer to `press?`; sminos asks again and counts nothing (G11).
4. **Section 4, "The time of an act".** For a reply the pressed time is kept with it and, if late, said to the session in the closing note (G10), capped at the machine's own time where the hub's ran ahead.
5. **Section 17, "How a reply is keyed in sminos, and for how long".** Settled: by its line's key, for 45 days (`sminos_doors`); the reply itself is kept in the door's store, not in a log (G1).
6. **Section 5, "the door" and "sminos holds the words"; H5.** A reply is never an event of a project's log, so nothing of it is uploaded, and the page's own record of the press is the only copy outside the machine. The `press?` frame and its answer are two new RL10 frames, sminos's side built here against its own stand-in; MAWS's fixture gains them with H5.
7. **Section 11, "a reply … wakes the thread"; Fleet View's R9.** A reply is for the session the press names and for no later session of its thread: the endpoint judged that session, and the proof binds it. A thread that has gone on answers a press for its earlier session with a refusal that says so, and the page should offer a reply to the session a thread holds now.
8. **H5, and section 4's "After the answer".** A reply changes no record of the store, and nothing after the door's verdict is reported for it: the endpoint's answer to `press?` is leave to hand over and must not be shown as an arrival (§4). The page shows `running`, `waking`, or `held` and why, and then the thread's own next message. A delivery outcome by the reply's key is deferred ("Limits accepted").
9. **Section 5, rule 4, at delivery.** A machine set read-only after the door took a reply still delivers it on the endpoint's word. If the composite wants a held reply refused there, the endpoint's `press?` is where.
10. **H6's Status and the Tracking Map.** G-words: this document, `docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md` in doperpowers.
11. **H5: a reply's peer sender.** Under the endpoint's `peer`, the inbox frame says `from press` and its envelope's from-name is `press` (MAWS's `peerMessage` in `arrival.ts` reads `from human` as the owner's own); the frozen event keeps `from: human`. An answer to `press?` is bound sminos-side to the `(writer, seq)` of the event asked about; the frame's wire shape is §4's.
