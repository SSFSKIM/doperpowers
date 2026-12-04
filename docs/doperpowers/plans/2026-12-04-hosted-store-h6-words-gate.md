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
- [ ] One narrow re-check of this fold, under FV3's stopping rule: a wrong effect is fixed; no answer, or a refusal the owner sees in a home broken on purpose, is recorded as a limit.
- [ ] M1 — the reply store, and a reply delivered on the endpoint's word.
- [ ] M2 — the asks: the uplink's `press?`, the passes, the listing for a released session.
- [ ] M3 — the door, `sminos words act`; its published set; the acceptance.
- [ ] The branch's review (doperpowers:review-code, high) and the merge.

## Words this document adds

- **The door**: `sminos words act`, in `sminos/skills/sminos/scripts/sminos_words_act.py`; its ledger is `sminos_doors`' under the name `words`. **A line**, **a verdict**, **a key**, **an intent** are FV3's words.
- **A press**: the owner's act as the hosted store keeps it at the hub (the composite's section 4). **The proof** is what the machine's endpoint needs to check, later and alone, that a listed device of the pressing member signed the press: sminos carries it and never reads it.
- **A reply**: one file of the door's store (§3), the owner's words for one session with their press. **Its event** is the object sminos's push primitives are handed for it (§3), which no log holds.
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
- **Version.** sminos is bumped once on the branch, to 1.82.0, with `scripts/bump-version.sh --plugin sminos 1.82.0` in the first commit that changes a shipped file; if `main` has taken the number by the merge, bump again.
- **Tests** are hermetic, under `sminos/tests/`, each new file added to `run-sminos-tests.sh` in the part that holds its nearest neighbour (`test_words.py`'s for M1 and M2, `test_channel_act.py`'s for M3), or no gate runs it. A cut is a patch that raises where the process would have died, never a seam in the shipped code. `sminos/tests/endpoint_standin.py` is sminos's own and learns `press?`; `sminos/tests/rl10-conversation.json` is MAWS's fixture and is not edited (its welcome lists no `press`, so its replay sends nothing new).
- **The idle gate.** `sminos-idle` bounds the daemon's Python calls a second and has little room (`docs/doperpowers/TECH-DEBT.md`, "The idle gate's margin"). A pass over the reply store costs one stat while the store has not changed.
- **Not touched by any milestone:** MAWS; the Task Board's and the sheet's doors; `sminos channel act`; what `say`, `send` and every log event's delivery do today (`deliver_next`, `deliver_verdict`, `words_due`, `_owed`); the wake (`sminos_wake.py`, `wake`, `resume_session`); the shapes of today's RL10 frames and sminos's hello; the shape of a delivery record and of a receipt.

## Decisions settled at authoring

Each is this gate's own. The composite delegates "how a reply is keyed in sminos, and for how long" (its section 17).

**G1. A reply is kept in a store of the door's own, and never in a project's log.** `$SMINOS_HOME/doors/words/replies/`, one file a reply (§3). Nothing of it is appended to any log. *Why:* a log event addressed to a session is delivered by every copy of sminos on the machine (`_owed` selects by `to`, whatever the kind), under the rules that copy has. A reply recorded as this machine's own `human` event is, to a copy of before this version, a terminal's words: it is pushed with no check on a machine that is not cut over (and undoing a cutover is supported), and on a cut-over one it is asked about by the rule for a terminal, which an endpoint of before H5 answers by the machine's owners with no signer read. A session's own hooks run the copy the session started with, so such copies run. A store no earlier copy reads is one no earlier copy can deliver from, or settle past. *What it costs:* a reply is not in the project's log, so `sminos chat` and what the hub carries of the project do not show it; the hub's own record of the press and the session's transcript do. *What it removes:* the proof in a log the hub and a git remote carry; the choice of an audience stream, and a writer that waits for its head.

sminos's push primitives are reused as they are, by handing them the reply's event (§3): an object in an event's shape, under a writer of its own (`<machine>/press`) and a number the store mints, so the session's delivery record, the bridge's key and a receipt each name the reply as they name any event, apart from every writer a log holds.

**G2. The proof travels with the reply, in its file,** from the door's write to the settlement, and is sent whole in every `press?`. It is erased, with the text, when the reply is settled.

**G3. The proof is an opaque string.** 1 to 524,288 characters of `[A-Za-z0-9+/=_.-]`, whatever the endpoint encodes in it; a press is at most 256 KiB (`STORE_PRESS_MAX_BYTES`), which fits in base64. A string of that alphabet passes through every JSON reader and writer byte for byte. sminos reads nothing in it.

**G4. The endpoint's word is asked for every hand-over, and carried out as given.** Before a reply's text is handed to a process, the uplink asks `press?` (§4) and sminos acts on the answer to that ask and no other: `words` hands it over as the owner's and wakes a stopped thread for it first; `peer` hands it over as a peer's frame; `refuse` hands over nothing, wakes nothing, and settles the reply `refused-words` with a line in `daemon.log`. A word is good for the one delivery it was asked for. In particular:

- *A receipt is the delivery's identity, never its permission.* A reply for which a receipt was prepared and not admitted, whose next step is a push (`holder_owed`'s `HOLDER_RETRY`: its process is gone, or the push never left), is asked about again, and the push goes under the new word. Today a receipt keeps the word it was prepared under and a retry pushes under it (`plan`'s `words`, `words_of`); for a reply's event the word given with the call replaces the kept one, and a `refuse` drops the receipt. A receipt that was admitted settles the reply as delivered, as today: its text reached the model.
- *No word, no hand-over.* A machine that is not cut over has no endpoint to ask, so a reply waits there; no code path delivers one on the writer's name or the machine's ownership.
- *A stopped thread is woken only after the word,* by the delivery that follows it, so a reply the endpoint refuses starts no process.

Which word the endpoint gives when the proof no longer holds is H5's rule. The owner was asked, and this document builds on the answer recommended to them, theirs to confirm: `refuse` where the signer is gone, `peer` where only the leave to converse was lost ("For the composite's writer", 2). sminos carries out either.

**G5. `press?` is a frame of its own, asked only on a link whose own welcome lists `press`.** *Why a frame of its own:* an endpoint of before H5 ignores a frame it does not know (`link.ts`, the `default` of its switch) and so can give no word; asked `words?` about the same reply it would answer by a rule that reads no proof. *Why the link's own welcome:* the capability must be the socket's that takes the ask. The welcome kept on disk can be an earlier link's (`welcomed_rl10` goes on when keeping it fails), so the uplink reads the bit from the welcome of the link it holds, as it reads `reach` (`self.reach`), where it chooses what to ask and again where it queues the ask. The door reads no welcome at all: a kept refusal must not rest on a file that can be stale either way. A reply no endpoint can be asked about waits, said once in `daemon.log`.

**G6. One reply a key, durable before its answer.** The intent is `{"seq": <n>, "project": <id>, "session": <id>, "thread": <id or null>}`. `seq` is minted at the plan from the store's counter, which is written durably before the number is used and never gives a number twice. The apply looks for its own effect (K9) by reading `replies/<seq>.json`: there and holding this key, the reply was recorded; not there, it was not (a reply's file is created whole, by a rename); there and unreadable, or holding another key, no answer (K10). The apply writes the file, syncs it and its directory, and only then returns the verdict for `sminos_doors` to keep. *Why durable here, where FV3 took an append as it is:* a channel act lost to a power cut is one the owner sees undone and presses again; a reply whose key answers `applied` for 45 days with nothing left to deliver is a lost message nobody is told of. The syncs are of the one file and its directory.

**G7. A line names a session, and the door addresses that session alone.** The endpoint judged the pressing member's leave to speak to the session the press names, and the proof binds that session. So the reply is for it and for no session that came after it. The plan resolves it on this machine's records, each read strictly (K10), and refuses, each a kept verdict in sminos's words and each a proven fact: a session no record and no row of this machine knows; one on another machine ("… is on …"); a thread that has ended; a session its thread has left ("its thread has gone on in another session: reply again from the page, which shows the one it holds now"); a session that is a member of no project; a session that is no thread, runs no process and is not released (MAWS runs it, sminos starts no such session, and nothing would ever deliver the reply).

A read that cannot tell is no answer, never a refusal: a record, a registration or a log's file that is there and unreadable, a lane that cannot be read. The door chooses no audience and reads no welcome, so neither can refuse a key for good.

Where a later delivery of the line finds its intent and no file, the apply writes only while the intent still stands (the session still its thread's current one, still a member of that project); otherwise it answers `refused` in the words above.

**G8. The answer is how the session stood when the reply was recorded, written with the reply.** Immediately before the file is written the apply looks, and writes what it saw into the file as `taken`, in the same durable write:

| `delivery` | when, in this order | `words` |
|---|---|---|
| `held` | `hold_now(session)` is one of `HOLD_WORDS`' reasons; `hold` names it | `held_line(why, session=…)`: for `lane`, `LANE_LINE` word for word |
| `running` | a process holds the session (`running_now`) | "recorded: its session runs, and gets this once this machine's endpoint has passed it" |
| `waking` | neither: a stopped thread that sminos wakes, now or once a hold that passes by itself has passed | "recorded: its session is stopped, and is woken for this once this machine's endpoint has passed it" |

The verdict is read from the file's `taken`, on the first delivery and on every later one. So a call that died after the write answers, when the line comes again, what it would have answered then, whatever has become of the reply since; and a verdict once kept never changes (K2). *Why "waking" and not "woken":* the wake follows the endpoint's word (G4), which comes after the door has answered.

**G9. The digest covers what the owner signed.** A line's digest (K2) is taken over the line without `press`. `press` is what the machine adds around the signed line (the hub's time, the proof's encoding); the same press handed again by a MAWS that encodes its proof otherwise must meet its first answer, not `key-reused`. `sminos_doors.serve` gains the one parameter this needs (§6).

**G10. The pressed time is said in the one closing note.** A delivered reply's text closes with one paragraph of sminos's own, one empty line after the owner's text, which is left as given:

    [sminos] A note from sminos on this machine, not from the sender above: the message above was written on 2026-12-04 at 09:00 UTC, and reached this session when it could be delivered.

Where the push also carries a wake's line, there is still one paragraph and one `[sminos] `: the wake's line as it is today, a space, and "The message above was written on 2026-12-04 at 09:00 UTC, and reached this session when it could be delivered." The time is `press.at` to the minute, in UTC; where `press.at` is after the time the door recorded the reply it is that time (the hub's clock ran ahead, and a note must not say words were written after they were recorded: C10's rule for an answer's age, the two compared as the strings they are). *Why a closing note:* the first line is matched whole by three readers (Constraints); `[sminos] ` at a line's start is sminos's alone (`sender_text`); `frame_landed` finds a frame by its first line with the text directly after it. *Why one paragraph:* MAWS reads exactly one closing `[sminos] ` paragraph as sminos's note (`peer-envelope.ts`, `SMINOS_NOTE`), and a second would be drawn as the sender's own text. *Why it does not say who wrote it:* the same text is handed over on the endpoint's `peer`. The note is composed where the wake's line is (`sminos_control.push_live`), which every route passes.

**G11. A `press?` that goes unanswered counts nothing.** The ask is dropped at its deadline and made again, as a `reach?` is (`expire_asks`), said once in `daemon.log`; no attempt is counted and the reply is never given up for silence. An endpoint answers nothing about a press until it has read the org's state afresh on its present link (the composite's section 5, rule 2), and a Mac that wakes off the network with a reply due must not lose it.

**G12. The verb, and the set.** `sminos words act` (`reply` is taken: `sminos reply` prints a seat's latest text). The line, the verdict and the `press?` frame are published as `sminos/types/words/` (§7), with `sminos words act --set` for a machine to tell a sminos with no door from a door that refused its lines.

**G13. Never twice.** A reply reaches a process by one of three routes, and by no other: under a receipt, to a process that takes them (durable: the receipt is admitted once); through the bridge's `deliver`, for `words` to any other process; as an inbox frame, for `peer` to any other process. The supervisor's `reply` is never used for a reply and `words` never falls back to the inbox: where the bridge declines or there is none, the hand-over failed before anything reached the session, and the reply stays owed, the attempt counted as any failed push is.

The bridge's key stops a repeat only within one process's life, and the inbox stops none. So a hand-over by either is marked in the reply's file, durably, before it is made (`handing`), and the mark is taken off only by the settlement, or by a failure that proves nothing reached the session. A delivery that finds the mark hands nothing over and settles the reply `sent?`: it may have arrived. *The cost:* a deliverer that dies after the mark and before the hand-over leaves a reply that did not arrive, settled as uncertain. The other choice delivers some replies twice, and the owner's rule for this gate is once.

**G14. A reply's end without a delivery.** A pass settles, with no ask and nothing handed over: a reply whose session is no longer a member, or no longer its thread's current session (`ended`: a retire, the three-day rule, a release ended, a thread that went on); and a reply recorded more than `sminos_doors.KEPT` ago (`expired`: its key is about to be forgotten, and the endpoint takes no press older than 30 days). A settled reply's file keeps its key, its `taken` and how it was settled, and loses its text and its proof; the same pass removes the file once it is older than `KEPT`, when its key has left the ledger.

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

`$SMINOS_HOME/doors/words/replies/<seq>.json`, mode 0600, created whole and replaced whole (a synced temporary file, a rename, the directory synced), and `replies/next`, the counter, written the same way under the door's lock. Every write of a reply's file is made under its session's delivery lock (the lock `deliver_verdict` takes), the door's first write and its look included; the door takes that lock inside its own, which stays the outermost (K3).

    {"v": 1, "seq": <n>, "key": "<the line's key>", "project": "<id>", "session": "<id>", "thread": "<id>" | null,
     "at": "<the door's time>", "text": "…", "press": {"at": "…", "proof": "…"},
     "taken": {"delivery": "running" | "waking" | "held", "hold": "<why>"},
     "handing": {"at": "…", "route": "bridge" | "inbox"},        only while a hand-over is marked (G13)
     "settled": {"at": "…", "outcome": "<a delivery's outcome>"}} once settled; `text` and `press.proof` are then gone

A reply is owed while it has no `settled`. Its event, handed to the push primitives and to the receipts, and held by no log:

    {"kind": "human", "writer": "<this machine's name>/press", "seq": <n>, "ts": "<the reply's at>",
     "from": "human", "to": [{"session": "<id>", "alias": "<its alias now>"}], "text": "…",
     "press": {"key": "…", "at": "…"}}

The session's delivery record, in its project, keeps the reply's attempts, its hold's mark and its settlement under that writer, as it keeps any writer's; where the record says settled and the file does not, the file follows the record. A session's replies are delivered in the order of `seq`, the first owed one at a time.

### §4 · `press?`, and what the endpoint must do (H5's side, stated for the set's README)

    sminos → endpoint   {"t": "press?", "id": "<an ask's id>", "project": "<id>", "session": "<id>",
                         "reply": {"key": "…", "text": "…", "at": "<press.at>", "proof": "…"}}
    endpoint → sminos   {"t": "press", "id": "<the ask's id>", "verdict": "words" | "peer" | "refuse"}

sent after the session's `member` frame, as a `words?` is. One ask is out for a session's reply at a time. An answer to no ask held, or naming no verdict, is no answer.

- The endpoint lists `press` among its welcome's capabilities once it answers `press?`.
- It answers from the proof and from the org's state as it is at that moment: the signature and the certificate, the device's listing, the member's leave to converse with `session`; that the proof's own line names this `key`, this `session` and this `text`. It gives no answer while it may not judge a press (the org's state not read afresh on this link).
- Its `peer` is also its admission of the text as a peer's message into that session (what `reach?` asks of an event): sminos asks nothing more before the frame.
- It runs the door with no session variable set, one line a reply, and takes each line of standard output as that line's receipt.

### §5 · What a released session's listing says

`sminos owed --lane --json` and `$SMINOS_HOME/released/held.json` (`sminos/types/released/`, version 1, unchanged in shape) gain one entry for each reply owed to a session MAWS released: `session`, `project`, `key` the reply's event's (`<machine>/press:<seq>`), `kind` `say`, `owed` the reply's `at`. MAWS runs a released session when something is listed for it, and a reply must be something.

### §6 · What the code gains

- A module for the store (`sminos_words.py`): a reply written, read strictly, listed; the counter; `taken`'s look; the reply's event; the marks and the settlement of §3.
- `sminos.py`: a reply delivered on the endpoint's word, `deliver_verdict`'s steps over a reply in place of a log's event (the delivery lock; the reply still owed and the first of its session; G14's ends; `holder_owed`; `refuse`; the hold, marked and left owed; G13's mark; `holder_push` under the word; `held_decided` and `_conclude`), with the reach permit for a `peer` (§4); the `words` verb's parser entry, usage line and help.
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

Written by `sminos/tests/words-contract.gen.py` from this document, never from the door's output (`--check` compares the committed set byte for byte); held by `sminos/tests/test_words_act_contract.py`. The schemas keep to the subset `sminos/tests/sheet_schema.py` reads.

## The acceptance, by clause

G-words' acceptance in the composite, each clause with what shows it; A5 to A8 are what this document adds to it. All run with no session, on a home cut over to sminos's endpoint stand-in, whose welcome lists `press`, with stand-ins for the bridge, a background job's supervisor and the inbox that count what they receive.

- **A1. Applies a key once.** The door run twice with one line: two equal verdict lines, one reply file, and a second run that writes nothing (the store's and the ledger's bytes equal). The door cut after the reply's write and before the verdict is kept, then run again: one reply, the same verdict, and the reply's file and its directory synced before the ledger's write that keeps the verdict.
- **A2. Remembers it longer than 30 days.** With the clock moved 31 days on, the same line answers the kept verdict and writes nothing.
- **A3. Answers whether the session ran, was woken, or holds the message and why.** Three sessions: one a process holds (`running`); a stopped thread sminos wakes (`waking`); a session MAWS released (`held`, `hold` `lane`, `words` equal to `LANE_LINE`). And a thread whose directory is gone: `held`, `cwd`, in `held_line`'s words. The door cut after the reply's write for the released session, the session then run again and the reply delivered, the same line sent again: `held`, `lane`.
- **A4. Carries the press's proof, so that held words are checked again at delivery.** A reply held for a released session, the session then run again: the stand-in is asked `press?` then and not before, with the proof the door was given. On `words` the reply reaches the session as the owner's; on `peer` as an inbox frame; on `refuse` nothing reaches it, the reply settles `refused-words`, and for a stopped thread no wake is launched. A stand-in that answers `words`, then, for a receipt prepared and not pushed (the delivery cut there), the session released and reopened in a terminal, `refuse`: asked again, nothing handed over, no wake.
- **A5. Never twice, across a hold.** A reply held `lane`, delivered when the session is run again as MAWS runs it (a process that takes receipts) and, in a second case, by a terminal's resume: the receiver counts one in each. The delivery cut after the bridge took the text and before the settlement: the next passes hand over nothing more, the receiver counts one, the reply is settled `sent?`. No case hands anything to the supervisor's stand-in. The same line sent to the door after any of these: the kept verdict, nothing written, asked or handed over.
- **A6. No copy of before this version, and no machine without an endpoint's word, delivers a reply.** With a reply owed: the copy of sminos at `7eb69d504` (extracted as `test_channels_say.extracted` extracts a revision) runs its delivery pass and its uplink against a stand-in that lists no `press` and answers `words` to every `words?`: the receiver counts none and the reply is still owed. The cutover undone (the identity file removed, as `sminos_rl10` undoes one), that copy's passes and this version's: none. This version's uplink reconnected to a stand-in whose welcome lists no `press`, with the kept welcome on disk still listing it and the write that would keep the new one failing: no `press?` is sent.
- **A7. The session reads when it was written.** The delivered text is the owner's text, then G10's paragraph, the time `press.at`'s; with `press.at` an hour after the door's time, the time is the door's. For a reply that woke its thread, delivered as an inbox frame with its reply line: read by a port of MAWS's `SMINOS_NOTE` and `SMINOS_REPLY_LINE` (the patterns copied into the test with their path and MAWS commit), the body is the owner's text exactly and the note holds both facts. The first line has its form, and `frame_landed` finds the frame.
- **A8. A caller that is a session is refused**, exit 3, standard input unread, nothing written.

## Plan of Work

### M1 — The reply store, and a reply delivered on the endpoint's word

**At its end:** sminos can keep a reply and, given the endpoint's word for it, hand it over by G13's routes with G10's note, mark and settle it, or leave it held. No door and no ask yet: the suite writes a reply through the store and calls the delivery with a word.

**Touches:** new `sminos_words.py`; `sminos.py` (the delivery); `sminos_control.py`; `sminos_holder_deliveries.py`; new `sminos/tests/test_words_reply.py`.

**Exposes:** §3; the delivery `(reply, word) -> outcome`; G10; G13.

**Decisions.**
- The delivery is `deliver_verdict`'s for a reply, step for step, and differs in four things: where the event comes from (the store); G14's ends before anything else; G13's mark before a hand-over that no receipt covers, and what finding the mark means; and no outcome kept for the hub (the event's writer is this machine's, as a terminal's is).
- The mark is written after the last check that can still stop the push without one (the hold, the peer bound) and before the hand-over. A `SendFailed("before")` and a hold that stops the push take it off; a `SendFailed("after")` settles `sent?` as today.
- `_routes` knows a reply's event by its `press` member under the `press` writer, and for it: a marker's path as today; `words` by `deliver` alone, a decline or no bridge raising `SendFailed("before")`; `peer` by the inbox. Today's guard stays in force for it: a `human` event with no word is pushed by nothing on a cut-over machine, and the delivery never calls without a word anywhere.
- For a `peer`, the delivery holds the reach permit for that one push (`reach_permit`), the endpoint's `peer` being its admission (§4).
- Pitfall: the event is built at each delivery from the file, its writer from the machine's name then. A rename between two deliveries gives the record a new writer's entry; the file's own `settled` and `handing` are what stop a second hand-over, never the record alone.
- Pitfall: a copy of before this version loads and rewrites a session's delivery record whole. M1 proves that its pass keeps an entry of a writer the log has no file of.
- Pitfall: `holder_wake`'s pointer frame and a receipt's retry go through `push_live` too; the note is composed there for each, the same every time.

**Does not touch:** `deliver_verdict`, `deliver_next` and what they do for a log's event; the supervisor's code; a receipt's shape.

**Proves:** A4's three words and its receipt case, A5's deliveries and its cut, A7, each with the delivery called directly. Beyond them, one line each: a `words` to a process with no bridge, and to one whose bridge declines, hands nothing to the inbox or the supervisor, counts an attempt and leaves the reply owed; a mark found with no settlement settles `sent?` and hands over nothing; a `peer` cut after the inbox took the frame hands over nothing more; a reply whose session is retired, and one whose thread went on, settle `ended` with nothing handed over; a settled reply's file holds no text and no proof; the second reply of a session waits for the first; a hold found at the delivery leaves the reply owed and marked, and no attempt counted; an ordinary `human` event of a terminal's is delivered as before, the supervisor and the inbox fallbacks included (the existing words, wake, release and delivery suites pass unchanged).

### M2 — The asks, the passes and the listing

**At its end:** a reply in the store is asked about when its session can take it, on a link that lists `press`, and delivered on the answer; an unanswered ask costs nothing; G14's ends are settled; a released session's reply is listed for MAWS.

**Touches:** `sminos_uplink.py`; `sminos_daemon.py`; `sminos_release.py`; `sminos/tests/endpoint_standin.py`; `sminos/types/released/README.md`; new `sminos/tests/test_words_asks.py`.

**Consumes:** M1's store and delivery. **Exposes:** §4, §5; G5, G11, G14.

**Decisions.**
- A reply is asked about when it is its session's first owed, the session is not held (`hold_for`, and again afresh before the ask is queued, as a `words?` is), and no receipt of it awaits its admission. A receipt whose next step is a push does not keep it from being asked (G4).
- `press` is the Link's, set from each welcome as `self.reach` is and false until one; it is read where the pass chooses and where it queues. What `sminos_audience` keeps on disk is not read for it.
- The answer's handler carries the word out at once, as `on_reach` does, and a reply no longer owed, or no longer the one asked about, is no delivery.
- The settling pass and the listing run in the daemon's tick, where the release's own listing is written, and read the store only when it changed (Constraints, the idle gate).

**Does not touch:** `ask_words` and `words?`; the hello; what the listing says of a log's events.

**Proves:** A4 and A5 through the asks, and A6. Beyond them: 61 unanswered asks leave the reply owed with no attempt in its record; a held session is asked about nothing, and is asked the moment its hold ends; an answer that names no verdict, and one to an ask no longer held, deliver nothing; a reply is not asked about while its receipt awaits admission, and is settled when the receipt is admitted; a reply for a released session is in `sminos owed --lane --json` and in `held.json`, valid against the released set's schema, and leaves both when it is settled; a reply older than `KEPT` is settled `expired`; `tests/rl10_conformance.py` replays MAWS's conversation as before.

### M3 — The door, its set, and the acceptance

**At its end:** `sminos words act` is served as §1 and §2 say, once a key through any interruption; the set is published; the acceptance is run as written.

**Touches:** new `sminos_words_act.py`; `sminos_doors.py` (`serve`'s `signed`); `sminos.py` (the verb, the help); the two `CLAUDE.md` files; new `sminos/tests/test_words_act.py`, `words-contract.gen.py`, `test_words_act_contract.py`; `sminos/types/words/`; `sminos/tests/test_doors.py` for `signed`; `docs/doperpowers/TECH-DEBT.md` ("Limits accepted").

**Consumes:** M1's store; M2's asks, for the acceptance.

**Decisions.**
- The apply's order is K9's: the file of the intent's `seq` first; found, its `taken` and nothing else; a proven absence, then G7's checks as they stand now, the look, the durable write, a nudge of the daemon.
- Every read that resolves the session is a strict one (`sminos_threads.get_strictly`, `sminos_records.read_strictly`, `sminos.membership_in_effect_strictly`, `last_project_strictly`, `known_project_strictly`, and the like FV3 left); where the thread that has had a session must be found, the tolerant `thread_of` is not used as it stands.
- A verb's refusal by `sminos.die` inside the door is a verdict, as `sminos_channel_act._said` makes it one; the door prints verdict lines alone on standard output.
- Pitfall: `test_channel_act*.py` hold `serve` to its present behaviour; `signed=None` must leave their ledgers byte for byte as they are.

**Does not touch:** `sminos channel act`'s acts; the Task Board's door.

**Proves:** A1, A2, A3 and A8; then the acceptance A1 to A8 through the door. Beyond it, one line each: cut after the intent and before the write, the second delivery writes once; cut after the counter's write and before the intent, the number is not used again; a reply file of the intent's `seq` that is there and unreadable, or holds another key, leaves the key begun, exit 1; the same line with another `press.proof` answers the kept verdict, and with another `text` answers `key-reused` with the ledger's bytes unchanged; a line for a session its thread has left is `refused` in G7's words, and nothing is written for the session the thread holds now, in the store or in any log; cut after the intent, the thread then gone on, the second delivery is `refused` and nothing is written; a session whose record is there and unreadable gives no answer, and the same key is applied once the record reads again; a session that is no thread, runs no process and is not released is `refused`; no project's log gains an event from any door call; every verdict the suite sees validates against the set's schema, every example line is taken and every invalid one refused; standard output holds verdict lines only.

## Limits accepted

M3 writes each into `docs/doperpowers/TECH-DEBT.md`, in that file's form.

- **At most once, and a narrow loss.** A deliverer that dies between marking a hand-over and making it leaves a reply that did not arrive, settled `sent?` (G13). Trigger: it is seen once.
- **A session with no bridge takes no reply as the owner's.** `words` goes by the bridge or under a receipt; a session that runs without the bridge mod counts failed attempts and the reply is given up after 60, as any push is.
- **A reply is not in the project's log** (G1): `sminos chat`, and what other machines read of the project, do not show it.
- **A held reply ends with its thread, and does not follow one that goes on.** A thread that cannot be woken ends after three days stopped; a thread that goes on in another session leaves the reply for the session it was signed for. Both settle `ended`, undelivered (G14), and the door has answered long before. A reply to a session MAWS released has no three-day end.
- **The door's answer is its first look, and no verb reads what came later.** The reply's file keeps how it was settled, and the endpoint's own answer to `press?` is the moment it was delivered or refused, which is where a page can learn it. Trigger: the owner wants the inbox to say more than the thread's next message does.
- **A home broken on purpose gives no answer.** An unreadable record, registration or reply file leaves a key begun until it reads again or the press expires.

## Concrete Steps

From the repository's root, on the branch `h6-words-gate`. While iterating, one file at a time, each printing unittest's `OK`:

    python3 -B sminos/tests/test_words_reply.py                  # M1
    python3 -B sminos/tests/test_words_asks.py                   # M2
    python3 -B sminos/tests/test_doors.py                        # M3: serve's `signed`
    python3 -B sminos/tests/words-contract.gen.py --check        # prints: words-contract: digest <sha256>
    python3 -B sminos/tests/test_words_act_contract.py
    python3 -B sminos/tests/test_words_act.py                    # M3; its class Acceptance is A1 to A8

Before a milestone's commit is called done:

    scripts/bump-version.sh --since origin/main                  # exit 0 once sminos is above 1.81.0
    git commit …
    ci-gate                                                      # ends GREEN <run-url>

The door by hand, on any machine, with a session of its own from `sminos list --json`. No endpoint of today answers `press?`, so the reply is recorded and waits, and is settled `expired` after 45 days; the hermetic suite is the proof, and this shows the door's own answers:

    K=$(uuidgen | tr A-Z a-z)
    L='{"v":1,"key":"'$K'","act":"reply","session":"<a session id>","text":"go on","press":{"at":"2026-12-04T09:00:00.000Z","proof":"AAAA"}}'
    printf '%s\n' "$L" | env -u CLAUDE_CODE_SESSION_ID sminos words act
    {"v":1,"key":"<K>","act":"reply","verdict":"applied","delivery":"running","words":"recorded: its session runs, and gets this once this machine's endpoint has passed it"}
    printf '%s\n' "$L" | env -u CLAUDE_CODE_SESSION_ID sminos words act       # the same line again: the same verdict
    ls ~/.claude/sminos/doors/words/replies/                                  # one reply, and the counter
    printf '%s\n' "$L" | CLAUDE_CODE_SESSION_ID=$K sminos words act; echo $?   # refused on standard error; 3
    sminos words act --set
    {"v":1,"door":"words","set":1,"acts":["reply"]}

## Outcomes & Retrospective

Pending: the gate has not started.

## For the composite's writer

Sentences of the hosted store's design that this gate makes false or incomplete, with the replacement proposed, and what H5 must know. None is edited from here. One reading of a binding sentence is taken as C10 took it: section 4's "a press is the owner's act, exactly as the door will take it" holds for the line the owner signs, and the machine adds `press` around it (the hub's time, the proof), which no signature covers and the door's digest leaves out (G9).

1. **Section 11, "A reply is a press": "its answer says whether the session was running, was woken, or holds the message and why".** The door answers before the wake, which follows the endpoint's word. *Proposed:* "its answer says whether the session runs, is woken for it, or holds the message and why (`delivery`: `running`, `waking`, `held` with `hold`; §2 of the words gate's execution document)".
2. **Section 5, "Words that are held": "checked again, as remote words are checked at delivery today".** The check is made on a frame of its own, `press?` (§4), which H5 answers and whose capability, `press`, it lists in its welcome; today's `words?` has no rule for a press and is not asked. **What a reply whose proof no longer holds becomes is the endpoint's word, and the owner's to rule.** They were asked, and this gate is built on the answer recommended, theirs to confirm: `refuse` where the signer is gone (the device removed or revoked, the member out of the org, a signature or a certificate that no longer verifies); `peer` where the device stands and the member only lost the leave to converse but may still message the session; no age limit of a day, since a press is good for the 30 days the composite gives it. sminos carries out either.
3. **Section 5, rule 2, at delivery.** An endpoint that has not read the org's state afresh gives no answer to `press?`; sminos asks again and counts nothing (G11).
4. **Section 4, "The time of an act".** For a reply the pressed time is kept with it and said to the session in the closing note (G10), capped at the machine's own time where the hub's ran ahead.
5. **Section 17, "How a reply is keyed in sminos, and for how long".** Settled: by its line's key, for 45 days (`sminos_doors`); the reply itself is kept in the door's store, not in a log (G1).
6. **Section 5, "the door" and "sminos holds the words"; H5.** A reply is never an event of a project's log, so nothing of it is uploaded, and the page's own record of the press is the only copy outside the machine. The `press?` frame and its answer are two new RL10 frames, sminos's side built here against its own stand-in; MAWS's fixture gains them with H5.
7. **Section 11, "a reply … wakes the thread"; Fleet View's R9.** A reply is for the session the press names and for no later session of its thread: the endpoint judged that session, and the proof binds it. A thread that has gone on answers a press for its earlier session with a refusal that says so, and the page should offer a reply to the session a thread holds now.
8. **H5, and section 4's "After the answer".** A reply changes no record of the store, so the copy's next sync does not show what became of a held reply, and the door keeps its first answer. The endpoint's own answer to `press?` is that moment, and Z3 has a part for it (a line's `verdict`, sent after the receipt).
9. **Section 5, rule 4, at delivery.** A machine set read-only after the door took a reply still delivers it on the endpoint's word. If the composite wants a held reply refused there, the endpoint's `press?` is where.
10. **H6's Status and the Tracking Map.** G-words: this document, `docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md` in doperpowers.
