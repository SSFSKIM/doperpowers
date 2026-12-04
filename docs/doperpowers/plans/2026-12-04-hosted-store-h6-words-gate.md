# Hosted store, H6 — the words gate (G-words): execution (2026-12-04)

> **Composite:** `docs/doperpowers/specs/2026-12-03-hosted-store-design.md` in the MAWS repository, child **H6**, gate **G-words**. **Parent pin:** MAWS `origin/master` at `c8ec32b44`, where the file's last commit is `80d1be63b` (the design as revised after H0 was built). The gate's line in the child's section ("### H6: …", *G-words*) is its spec. Its design is the composite's section 4 ("The time of an act", "Once"), section 5 (rule 3, and "Words that are held") and section 11 ("A reply is a press"); its contract is Z6, with Z2 (the press) and Z3 (the answer) as H0 built them (`apps/org-protocol/src/store-press.ts`, `store-answer.ts`). Ticket: doperpowers #723, which covers three gates; this document is G-words alone. G-sheet is the question sheet's C10 (doperpowers #724), and G-tasks is the Task Board's writer's.
>
> **Written against:** this repository's `main` at `7eb69d504` (sminos 1.81.0: FV3's door, #751, and the lane hold, #755, are landed). MAWS as pinned, read for the press and the answer (above), for the endpoint's `words?` gate (`src/endpoint/rl10/words.ts`, `link.ts`) and for the readers of a frame's first line (`src/shared/engine/peer-envelope.ts`, `apps/desk-web/src/conversation/tail.ts`).
>
> **Read before M1:** the composite's sections 4, 5 and 11, and H5 and H6; FV3's execution document `docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md`, K1 to K5, K9 and K10, which this door inherits and does not restate; `sminos_doors.py` whole and `sminos_channel_act.py`'s docstring; in `sminos.py`, the comment block above `WORDS_VERDICTS` and `words_route`, `WordsGate`, `board_notice`, `say_appends`, `deliver_next`'s docstring, `deliver_verdict`, `words_due`, `words_unanswered`, `frame_of`, `frame_landed`, and `HOLDS`, `HOLD_WORDS`, `LANE_LINE` and `held_line`; `sminos_release.py`'s docstring and `sminos/types/released/README.md`; `sminos_uplink.py`'s `ask_words`, `on_words` and `expire_asks`.

After this gate, the owner's reply to a session can arrive from a surface that is no terminal: the hosted page on a phone, or the MAWS app on another Mac. The session's own machine hands sminos one JSON line, and sminos records the words for the session once, however often the line is delivered. The answer says how the session takes them: its process runs, it is woken for them, or the words are held, and why. A reply that waits (for a stopped session MAWS will run again, or for a thread that cannot be woken) is delivered once, to whichever process runs the session next, and before it is delivered the machine's endpoint checks again that the person who signed it still may speak to that session. The session reads when the reply was written, not when it arrived.

How to see it: with no session variable set, `sminos words act` reads lines on standard input and prints one verdict a line; run twice with the same line it prints the same verdict twice, and `sminos chat` shows the reply once. Concrete Steps has the commands. What closes the gate is its acceptance, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-04) This document written against the composite at MAWS `c8ec32b44` and this repository's `main` at `7eb69d504`.
- [ ] The document's buildability review (`doperpowers:adversarial-reviewer`), dispatched by its author's session, and its findings folded.
- [ ] M1 — a press's words in the log and on their way to a session: the event's `press`, the closing note, the endpoint's word asked under `press`.
- [ ] M2 — the door, `sminos words act`; its published set; the acceptance.
- [ ] The branch's review and the merge.

## Words this document adds

- **The door**: `sminos words act`, in `sminos/skills/sminos/scripts/sminos_words_act.py`; its ledger is `sminos_doors`' under the name `words`. **A line**, **a verdict**, **a key**, **an intent** are FV3's words.
- **A press**: the owner's act as the hosted store keeps it at the hub (the composite's section 4). **The proof** is what the machine's endpoint needs to check, later and alone, that a listed device of the pressing member signed the press: sminos carries it and never reads it.
- **A press's event**: the `human` event the door appends, which carries the member `press` (§3).
- **The endpoint's word**: the verdict (`words`, `peer` or `refuse`) the machine's endpoint gives when sminos's uplink asks `words?` about a person's words, before every delivery of them on a machine cut over to its endpoint (`sminos.py`, above `WORDS_VERDICTS`).
- **A hold**: sminos keeping an addressed event owed and pushing nothing, for one of `HOLDS`' reasons; `held:lane` is the hold of a session MAWS stopped to save memory (`sminos_release.py`).

## Verification

- **This document:** one buildability review by `doperpowers:adversarial-reviewer` before M1 starts.
- **Each milestone:** the task review of doperpowers:subagent-driven-execution.
- **The branch:** doperpowers:review-code. The composite leaves H6's rung to each gate's writer; *high* is proposed here, as C10 took for the sheet's gate: a fault delivers words as the owner's that the owner did not write or may no longer speak, or delivers a reply twice. The lens: every ordering of a door call, a death, a hold, a release, a wake and the uplink's ask.
- **How it lands:** one pull request from `h6-words-gate` to `main`, verified by `ci-gate` on its head. MAWS's H5 (MAWS #1008) waits for the sminos version it ships in; nothing in MAWS changes here.

## Constraints on every milestone

- **Binding, from the composite.** Section 4: a key known is answered with what was first answered, before anything about the session as it now stands is read; the door remembers a key for longer than 30 days (`sminos_doors.KEPT`, 45 days). Section 5: the member's standing, the device's listing and the signature are the machine's endpoint's to check, before the door and again when held words are delivered; sminos checks none of them and trusts no field of the proof.
- **Binding, from sminos's own designs.** A person's words reach a session as the owner's only on the endpoint's word (`words`); nothing here pushes a `human` event by another route. A wake carries no one's words and is made only by the delivery that follows the endpoint's word (the channels-and-threads design, D2). sminos never starts a session MAWS runs. A release must be safe beside an older copy on the same machine and in the same org (that design's D7).
- **FV3's K1 to K5, K9 and K10 hold as written there**, for this door as for that one: the intent before the effect; the key's states; one lock a door; what is a verdict and what is no answer; an apply looks for its own effect first and answers from what it finds; a negative read is believed only when it is whole.
- **The door refuses a session and nothing else of its caller**, as `sminos channel act` does. No member, device or signature is judged by sminos.
- **A frame's first line does not change.** `[sminos chat <project> <ref> from <sender> → <target>[ | unread N]]` is matched whole by to-human's mod (`to-human/hooks/mods/to-human.tsx`, `SMINOS_FRAMES`) and by MAWS (`peer-envelope.ts`, `tail.ts`).
- **Version.** sminos is bumped once on the branch, to 1.82.0, with `scripts/bump-version.sh --plugin sminos 1.82.0` in the first commit that changes a shipped file; if `main` has taken the number by the merge, bump again.
- **Tests** are hermetic, under `sminos/tests/`, each new file added to `run-sminos-tests.sh` in the part that holds its nearest neighbour (`test_words.py`'s for M1, `test_channel_act.py`'s for M2), or no gate runs it. `sminos/tests/endpoint_standin.py` is sminos's own and may learn `press`; `sminos/tests/rl10-conversation.json` is MAWS's fixture and is not edited.
- **Not touched by any milestone:** MAWS; the Task Board's and the sheet's doors; `sminos channel act`; what `say` and `send` do for any caller they have today; the wake (`sminos_wake.py`, `wake`, `resume_session`); the release (`sminos_release.py`); the RL10 frames' shapes and sminos's hello.

## Decisions settled at authoring

Each is this gate's own. The composite delegates "how a reply is keyed in sminos, and for how long" (its section 17).

**G1. The door is a keyed `say`: one event, and sminos's own delivery.** A reply is recorded as one `human` event under this machine's human writer, addressed to the session, in the session's own project's log, exactly as `sminos say @<session> …` typed at that machine's terminal records one, with one member more (`press`, §3). Everything after the append is the delivery sminos already has: the hold and its mark, the wake, the receipt of a process MAWS observes, the endpoint's word, the settlement. *Why:* each of those was built to deliver this very kind of event once, and a second road for words from a surface would have to earn every one of those guarantees again. The door's own work is then small: one event a key (G6), and an honest first answer (G8).

**G2. The proof travels in the event.** `press.proof` is in the log event, beside the pressed time and the key. *Why:* a hold keeps no copy of anything ("the event stays in the log, owed, and the push reads it whole from there", `sminos_release.py`); the uplink asks `words?` with the event exactly as stored; and every deliverer on the machine, an older copy's daemon included, hands that event on whole. So the proof reaches the endpoint at delivery by the path that exists, through any hold and whichever process delivers, with no second store to keep in step with the log. *Weighed and lost:* a file beside the ledger, named by the key, that the uplink attaches to its ask. It keeps the proof out of the log, at the cost of a lifetime to manage (a `held:lane` hold can outlast the ledger's 45 days), a new member on the `words?` frame, and an older daemon that asks without it. *Weighed and lost:* the endpoint keeping the press itself. It forgets an answered press a week after the hub confirms it (section 4), and the composite says the proof travels with the words. *The cost taken:* whoever may read the session's project log holds the proof. It is a signature and a public key, names a member and a device the hub already lists, and can apply nothing: a press is taken once a key, by the machine it names.

**G3. The proof is an opaque string.** 1 to 524,288 characters of `[A-Za-z0-9+/=_.-]`, whatever the endpoint encodes in it. *Why a string and that alphabet:* it passes through every JSON reader and writer byte for byte and never grows when escaped, so the event stays under the hub's bound for one event (1 MiB) whatever it holds. A press is at most 256 KiB (`STORE_PRESS_MAX_BYTES`), which fits in base64. sminos reads nothing in it.

**G4. Who checks again, and what sminos does with the answer.** The endpoint does, when the uplink asks `words?` about the press's event, which it does before every delivery of a person's words and never while the session is held. sminos carries out the endpoint's word as it does today: `words` delivers them as the owner's (the bridge, then a background job's supervisor) and wakes a stopped thread for them; `peer` delivers them as a peer's frame; `refuse` delivers nothing, wakes nothing, and settles the event `refused-words` with its line in `daemon.log`. So a stopped thread is woken only after the proof has been checked, and a reply whose proof no longer holds starts no process. Which word the endpoint gives for a proof that no longer holds is H5's rule; what this document proposes for it is in "For the composite's writer", 2.

**G5. A press's event is asked about only where the endpoint says it checks one.** The uplink asks `words?` about a press's event only while the last welcome kept lists the capability `press`, and the door refuses a line where it does not. Without it the event stays owed, unasked, with no attempt counted and one line in `daemon.log`. *Why:* an endpoint of before H5 judges this event by the rule for a terminal's words (`words` when the session's owners include the machine's), with no proof read. A reply held for days and a MAWS put back to an older build in between would then be delivered as the owner's with the check the composite binds never made. A capability the endpoint lists, read where the ask is made, makes the promise hold across that pairing. sminos's hello does not change.

**G6. One event a key.** The intent is `{"project": <id>, "session": <id>}`: the project whose log takes the event and the session it is addressed to, as the plan resolved them (G7). The event carries the line's key (`press.key`), so the apply looks for its own effect (K9) by reading the intent's project for a press's event of that key that this machine appended: in the log, under this machine's human writer and its audience streams, and among this machine's queued appends (an event waiting for its writer's head is this key's effect as one in the log is). The read is whole (K10): the log's files as one strict listing gives them, a writer's file or a queue that is there and unreadable is no answer, and so is an event of the key that this machine's append receipt does not bear out (`receipted`): it is neither this key's effect nor proof that there is none. *Why the key itself and no minted id:* the proof names the key already, and the endpoint ties the event to its press by it. *Why the project is kept:* a session can be moved to another project between two deliveries, and the lookup must read the log the first delivery wrote in.

Found, the apply appends nothing. Not found, it appends only while the intent still stands as the plan found it: the session is still a member of that project and still the one the reply resolves to. Otherwise it answers `refused` ("it has moved on since this reply was first taken: nothing was recorded"), which takes a process that died between its intent and its append and a session that moved before the line came again. The owner presses again.

**G7. A line names a session, and the reply follows its thread.** `session` is the session the owner replied to, as the message's record names it. The door resolves it on this machine's records alone (K10): to the current session of the thread that has had it, or, for a session that is no thread (one MAWS runs), to that session itself. *Why follow the thread:* the owner answers a conversation, and a thread that went on in another session is the same conversation; this is how every name of a thread resolves (the channels-and-threads design, D1). FV3's retire refuses a session that changed, because ending the wrong work cannot be taken back; words to the same thread are not that. The verdict says which session was addressed. The project is the session's own, read by the door; a line names none.

The plan refuses, each a kept verdict in sminos's words: no `press` in the welcome (G5); a session no record or row of this machine knows; one on another machine ("… is on …"); a thread that has ended; a session that is a member of no project; a session that is no thread, runs no process and is not released (MAWS runs it, and sminos starts no such session: recorded, the words would settle undelivered); a session out of this writer's reach (`say_appends`' `Unreachable` and `StreamUnknown`, in `say`'s words).

**G8. The answer is the door's first look at how the session takes the words.** After the append the door runs a sender's own pass for the event (`deliver_next(…, due=True)`, as `say` and `board_notice` do: it marks a hold, and on a cut-over machine pushes nothing), nudges the daemon, and reads the answer from the state then, by one function both a first delivery and a later one use:

| `delivery` | when, in this order | `words` |
|---|---|---|
| `settled` | the event is in its writer's settled prefix of the session's delivery record | `settled_words`' line |
| `held` | `hold_now(session)` is one of `HOLD_WORDS`' reasons; `hold` names it | `held_line(why, session=…)`: for `lane`, `LANE_LINE` word for word |
| `running` | a process holds the session (`running_now`) | `WORDS_RECORDED` |
| `waking` | none of those: a stopped thread that sminos wakes, now or once a hold that passes by itself has passed | "recorded: the session is stopped, and is woken for this once its endpoint has passed it" |

An event still queued behind its writer's head says `waits_line`'s words instead, under the same `delivery`.

`settled` is met only by a delivery that finds its event again after the first call died, or by a pass that settled between the append and the look. The verdict is kept and never changes (K2): the composite's page reads a kept `held` as held. *Why "waking" and not "woken":* the wake follows the endpoint's word (G4), which comes after the door has answered. The door says what sminos will do and has not seen it done.

**G9. The digest covers what the owner signed.** A line's digest (K2) is taken over the line without `press`. *Why:* `press` is what the machine adds around the signed line (the hub's time, the proof's encoding). The same press handed again by a MAWS that encodes its proof otherwise must meet its first answer, not `key-reused`, which the endpoint would send on as the door's refusal and end the press with. `sminos_doors.serve` gains the one parameter this needs (§5).

**G10. The pressed time is said in a closing note, and the first line is left alone.** A press's event's frame closes with one paragraph of sminos's own, one empty line after the text:

    [sminos] A note from sminos on this machine: the message above was written on 2026-12-04 at 09:00 UTC, and reached this session when it could be delivered.

The time is `press.at` to the minute, in UTC; where `press.at` is after the event's own `ts` it is `ts` (the hub's clock ran ahead of this machine's, and a note must not say words were written after they were recorded: C10's rule for an answer's age, the two compared as the strings they are). *Why a note and not the first line:* the first line is matched whole by three readers (Constraints). `[sminos] ` at a line's start is sminos's alone (`sender_text` gives a sender's line that opens so a leading space), and MAWS already reads a closing paragraph of that form as sminos's note. *Why after the text:* `frame_landed` finds a frame by its first line with the event's text directly after it. *Why always, and an absolute time:* one rule and one string whichever way and whenever the words arrive, the same at every attempt. *Why it does not say who wrote it:* the same frame is delivered on the endpoint's `peer`, where the endpoint did not vouch for the owner. A wake's own line, where one is due, follows as its own paragraph, as today (`push_live`).

**G11. A `words?` that goes unanswered about a press's event counts no attempt.** Today a `words?` past its deadline is a failed attempt, and 60 of them (ten minutes of silence) give the event up, settled undelivered. The endpoint answers nothing about a press until it has read the org's state afresh on its present link (the composite's section 5, rule 2), so a Mac that wakes off the network with a held reply due would lose the reply. For a press's event the ask is dropped and made again, as a `reach?` is (`expire_asks`), said once in `daemon.log`.

**G12. The verb, and the set.** `sminos words act` (`reply` is taken: `sminos reply` prints a seat's latest text). The line and the verdict are published as `sminos/types/words/` (§6), as FV3 published `channel-act`, with `sminos words act --set` for a machine to tell a sminos with no door from a door that refused its lines.

## Interfaces and Dependencies

### §1 · A line

Read as `sminos_doors.read_lines` reads one: UTF-8, one JSON object a line, 1 to 50 a call, every line checked before any is applied. Exactly these fields:

    {"v": 1, "key": "<lower-case UUID>", "act": "reply", "session": "<session id>", "text": "…",
     "press": {"at": "<YYYY-MM-DDTHH:MM:SS.mmmZ>", "proof": "<G3's string>"}}

`text` is 1 to 20,000 characters with no lone surrogate (the Task Board's bound for a body); it is taken as given, and a `@tag` in it addresses no one. `press` is an object of `at` and `proof` alone. The owner signs `v`, `key`, `act`, `session` and `text` as their press's line; the machine adds `press`, `at` being the time the hub recorded the press (`StoredPress.recorded`).

### §2 · A verdict, and the door's exits

One compact JSON object a line, its keys in this order: `v`, `key`, `act`, `verdict`, `session`, `delivery`, `hold`, `reason`, `words`.

| `verdict` | further fields | when |
|---|---|---|
| `applied` | `session` (the one addressed, G7), `delivery` (G8), `hold` only with `held`, `words` | the words are recorded for the session |
| `refused` | `words`; `reason` only for `key-reused`, `sminos_doors`' own, which is not kept | G6's and G7's refusals |

A verdict's identity is every field but `words`. `sminos words act --set` reads nothing, takes any caller, and prints `{"v":1,"door":"words","set":1,"acts":["reply"],"capability":"press"}`. Exits are `sminos channel act`'s: 0 when every line was answered; 2 for input that is no line; 3 for a caller that is a session, before standard input is read; 75 when the door's lock was not had; 1 for no answer (K4, K10: a record, a log or a welcome that is there and cannot be read; an append whose failure does not prove that nothing reached the log).

### §3 · A press's event

    {"kind": "human", "from": "human", "to": [{"session": "<id>", "alias": "<alias>"}], "text": "…",
     "press": {"key": "<the line's key>", "at": "<the line's press.at>", "proof": "<the line's press.proof>"}}

under the stream `streams_for` gives this machine's human writer for that one recipient (the plain writer, or its audience stream for a private session), with the receipt every `human` append of this machine gets. It carries no `wake`, so it is addressed and wakes a stopped thread, and no `notice`.

A reader takes an event as a press's when it is a `human` event of an operator writer (`operator_writer`) with no `notice`, whose `press` is an object with a string `key`, `at` and `proof`. `press` on any other event marks nothing. A copy of sminos from before this version does not know the member and delivers the event as it delivers any of this machine's own `human` events.

### §4 · What the endpoint must do (H5's side of the contract, stated for the set's README)

- It lists `press` among its welcome's capabilities once its `words?` judges a press's event by its proof.
- Asked `words?` about an event of this machine's own writer that carries `press`, it answers from the proof and never by the rule for a terminal's words: `event.press.proof` is what it handed the door, `event.press.key` and `event.text` are what to hold the proof's own line to, and `frame.session` is the session the words would reach, which may be a later session of the thread than the one the press named (G7).
- It runs the door with no session variable set, one line a reply, and takes each line of standard output as that line's receipt.

### §5 · What the code gains

- `sminos.py`: a press's words recorded, in `board_notice`'s form (no print, no exit, the recipient given and no tag read): the append through `say_appends` with `press` as its extra member, then the sender's pass; whether an event is a press's (§3); G6's lookup; G8's look; `frame_of`'s closing note (G10); `words_due` leaving a press's event unasked without the capability (G5), and the unanswered ask that counts nothing (G11, with `sminos_uplink.expire_asks`); the `words` verb's parser entry, its usage line and its lines of help.
- `sminos_doors.serve(door, lines, plan, apply, order, signed=None)`: `signed(line)` gives the part of a line its digest covers; None is the whole line, as today, and `sminos channel act` passes none.
- `sminos_words_act.py`: `cmd`, `check_line`, `plan`, `apply`, `set_line`, as `sminos_channel_act.py` has them.
- `sminos/CLAUDE.md`'s table and `sminos/skills/sminos/scripts/CLAUDE.md`'s module list gain the module and the set.

### §6 · The published set

    sminos/types/words/
      README.md                       what the set is; §1 to §4 as a reader of another repository needs them
      MANIFEST.json                   {v, version: 1, files: {path: sha256}, digest}, as sminos/types/channel-act/'s
      schema/act-line.schema.json     §1
      schema/verdict.schema.json      §2, and what --set prints
      schema/event-press.schema.json  §3's `press` member
      examples/lines.json, verdicts.json (one of each `delivery`, and a refusal), invalid.json, note.json (G10's paragraph with the event it was made from)

Written by `sminos/tests/words-contract.gen.py` from this document, never from the door's output (`--check` compares the committed set byte for byte); held by `sminos/tests/test_words_act_contract.py`. The schemas keep to the subset `sminos/tests/sheet_schema.py` reads.

## The acceptance, by clause

G-words' acceptance in the composite, each clause with what shows it; A5 to A7 are what this document adds to it. All run with no session, on a home cut over to sminos's endpoint stand-in, whose welcome lists `press`.

- **A1. Applies a key once.** The door run twice with one line: two equal verdict lines, one press's event in the session's project's log, and a second run that writes nothing (the ledger's and the logs' bytes equal). The door cut after its append and before its verdict is kept (a patch that raises there), then run again: one event, a verdict, and the ledger on disk holding the intent before the append's first write.
- **A2. Remembers it longer than 30 days.** With the clock moved 31 days on, the same line answers the kept verdict and appends nothing.
- **A3. Answers whether the session ran, was woken, or holds the message and why.** Three sessions: one a process holds (`running`); a stopped thread sminos wakes (`waking`); a session MAWS released (`held`, `hold` `lane`, `words` equal to `LANE_LINE`). And a thread whose directory is gone: `held`, `cwd`, in `held_line`'s words.
- **A4. Carries the press's proof, so that held words are checked again at delivery.** A reply held for a released session, the session then run again: the stand-in is asked `words?` once, and the event in the ask carries `press` equal to what the door was given. On its `words`, the reply reaches the session through the bridge stand-in; on `peer`, as an inbox frame and never through the bridge; on `refuse`, nothing reaches the session, the event settles, and for a stopped thread no wake is launched. With a welcome that lists no `press`, nothing is asked and nothing delivered, and the door refuses a new line.
- **A5. Once across a hold.** A reply held `lane`, delivered when the session is run again as MAWS runs it (a process recorded `gate`, by its receipt) and, in a second case, by a terminal's resume (a thread then): one delivery in each. The same line sent to the door again after that: the kept verdict, nothing appended, nothing asked, nothing delivered.
- **A6. The session reads when it was written.** The delivered text closes with G10's paragraph, the time `press.at`'s; with `press.at` an hour after the event's `ts`, the time is `ts`'s. The frame's first line is byte for byte what it is for the same event without `press`, and `frame_landed` finds the frame.
- **A7. A caller that is a session is refused**, exit 3, standard input unread, nothing written.

## Plan of Work

### M1 — A press's words in the log and on their way to a session

**At its end:** sminos can record a press's words for a session and deliver them by its own rules: the event carries `press` through every hold to the endpoint's ask, the frame closes with the note, and the ask is made only under `press`. There is no door yet; the suite calls the recording function in process.

**Touches:** `sminos.py` (§5's first bullet, but the lookup, the look and the verb, which are M2's); `sminos_uplink.py` (`expire_asks`); `sminos/tests/endpoint_standin.py` (a welcome that can list `press`); a new `sminos/tests/test_words_press.py`.

**Exposes:** §3; the recording function; G10's note; G5 and G11.

**Decisions.**
- The recording function appends and runs the sender's pass, and returns the event; it refuses nothing of G7's (the door's plan does) and reads no welcome (the door and `words_due` do).
- G5 lives in `words_due`, the one place an ask about a project's log begins. A press's event left unasked stops its writer there, as an event the revocation set cannot yet clear does: the writer's later events wait behind it, in order.
- G11 lives where a deadline is counted (`expire_asks`, `words_unanswered`): a press's event's ask counts nothing and writes nothing.
- Pitfall: `frame_of` is the one composer of a chat frame for every route (the bridge, a supervisor, the inbox, a receipt's retry), and a receipt's wake points at a body the conversation already holds; the note is part of the frame's text on each, composed the same every time.
- Pitfall: `deliver_next` and `deliver_verdict` settle an event of this machine's own writer with no outcome kept for the uplink, and that stays so: a press's event is not made an outside event.

**Does not touch:** which events `words_route` sends to the endpoint (a press's event is this machine's own, receipted, and is asked already); `push_live`'s routes; the delivery record's shape, which older copies on the machine share.

**Proves:** A4, A5's deliveries and A6, with the function in place of the door. Beyond them: an event with `press` on a `say` of a session's, or beside `notice`, is no press's event and gets no note; a `words?` about a press's event that goes unanswered 61 times leaves it owed with no attempt in the delivery record, and an ordinary `human` event's is given up as before; a held press's event is listed by `sminos owed --lane --json` as any held `say` is; the copy of sminos at `7eb69d504`, extracted as `test_channels_say.extracted` extracts a revision, prints the event in `chat` and fails at nothing; the existing words, wake, release and delivery suites pass unchanged.

### M2 — The door, its set, and the acceptance

**At its end:** `sminos words act` is served as §1 and §2 say, once a key through any interruption; the set is published; the acceptance is run as written.

**Touches:** new `sminos_words_act.py`; `sminos_doors.py` (`serve`'s `signed`); `sminos.py` (G6's lookup, G8's look, the verb, the help); the two `CLAUDE.md` files; new `sminos/tests/test_words_act.py`, `words-contract.gen.py`, `test_words_act_contract.py`; `sminos/types/words/`; `sminos/tests/test_doors.py` for `signed`; `docs/doperpowers/TECH-DEBT.md` ("Limits accepted").

**Consumes:** M1's recording function and §3.

**Decisions.**
- The apply's order is K9's: G6's lookup first; found, G8's look and nothing else; a proven absence, then G5's and G7's checks as they stand now and G6's condition, the append, the look.
- The welcome is read strictly for the door (`sminos_audience.advertised("press", strict=True)`, as the channel door reads `channels`): a refusal is kept for good, so a welcome that is there and unreadable is no answer.
- Every read that resolves the session is the strict one FV3 left (`sminos_threads.get_strictly`, `sminos_records.read_strictly`, `sminos.membership_in_effect_strictly`, `last_project_strictly`, `known_project_strictly`); where the thread that has had a session must be found, the tolerant `thread_of` is not used as it stands.
- A verb's refusal by `sminos.die` inside the door is a verdict, as `sminos_channel_act._said` makes it one; the door prints verdict lines alone on standard output.
- Pitfall: `test_channel_act*.py` hold `serve` to its present behaviour; `signed=None` must leave their ledgers byte for byte as they are.

**Does not touch:** `sminos channel act`'s acts; the Task Board's door (moving it onto `sminos_doors` is FV3's noted residue, not this gate's).

**Proves:** A1, A2, A3, A5's replay and A7; then the acceptance A1 to A7 through the door. Beyond it, one line each, every cut a patch that raises at the point named: cut after the intent and before the append, the second delivery appends once; cut after the append, the session then moved to another project, the second delivery finds the event in the intent's project and appends nothing; cut after the intent and before the append, the thread then gone on in another session, the second delivery is `refused` and nothing is appended; the same line with another `press.proof` answers the kept verdict, and with another `text` answers `key-reused` with the ledger's bytes unchanged; an event of the key queued behind its writer's head is found, and one event stands when it is released into the log between the lookup's read of the log and its read of the queue; a writer's file of the project's log that is there and unreadable leaves the key begun, exit 1; a reply to a session that a thread has left is addressed to the thread's current session, which the verdict names; a session that is no thread, runs no process and is not released is `refused` with nothing appended; every verdict the suite sees validates against the set's schema, every example line is taken and every invalid one refused; standard output holds verdict lines only.

## Limits accepted

M2 writes each into `docs/doperpowers/TECH-DEBT.md`, in that file's form.

- **The door's answer is its first look, and sminos says nothing later.** After `held`, what became of the reply (delivered, delivered as a peer's, refused, or never delivered because its thread ended) is not kept for this machine's own writer: a settled delivery keeps no outcome (`settled_already`'s docstring). The endpoint's own answer to `words?` about the event is the moment a held reply is delivered or refused, and is where a page can learn it. Trigger: the owner wants the inbox to say more than the thread's next message does.
- **A held reply dies with its thread.** A thread that cannot be woken ends after three days stopped, and what is held for it stays in the log, undelivered (`held_line` says so to every sender). A reply to a session MAWS released has no three-day end.
- **A held reply does not follow a continuation made while it is held.** The event names the session it was addressed to; the two existing entries ("A held event does not follow a continuation", "An addressed event that names a session its thread has left is not pushed") apply to a reply as to any message.
- **An older daemon beside an older endpoint.** G5's guard is this version's. A copy of sminos from before it, running the uplink on the same machine, asks `words?` about a press's event whatever the welcome lists, and an endpoint of before H5 then answers by the terminal's rule. It needs both put back after a reply was held.
- **The proof is in the log** (G2): a project mirrored to a git remote carries it there.
- **Once-only is against an interrupted process**, and the event is as durable as any sminos append, as FV3 states for its door.

## Concrete Steps

From the repository's root, on the branch `h6-words-gate`. While iterating, one file at a time, each printing unittest's `OK`:

    python3 -B sminos/tests/test_words_press.py                  # M1
    python3 -B sminos/tests/test_doors.py                        # M2: serve's `signed`
    python3 -B sminos/tests/words-contract.gen.py --check        # prints: words-contract: digest <sha256>
    python3 -B sminos/tests/test_words_act_contract.py
    python3 -B sminos/tests/test_words_act.py                    # M2; its class Acceptance is A1 to A7

Before a milestone's commit is called done:

    scripts/bump-version.sh --since origin/main                  # exit 0 once sminos is above 1.81.0
    git commit …
    ci-gate                                                      # ends GREEN <run-url>

The door by hand, on a machine cut over to an endpoint that lists `press` (`sminos words act --set` answers on any machine). A real endpoint refuses a made-up proof when it is asked, so by hand the reply is recorded and never delivered as the owner's; the hermetic suite is the proof, and this shows the door's own answers:

    K=$(uuidgen | tr A-Z a-z)
    L='{"v":1,"key":"'$K'","act":"reply","session":"<a session id from sminos list --json>","text":"go on","press":{"at":"2026-12-04T09:00:00.000Z","proof":"AAAA"}}'
    printf '%s\n' "$L" | env -u CLAUDE_CODE_SESSION_ID sminos words act
    {"v":1,"key":"<K>","act":"reply","verdict":"applied","session":"<id>","delivery":"running","words":"recorded; the endpoint decides its delivery"}
    printf '%s\n' "$L" | env -u CLAUDE_CODE_SESSION_ID sminos words act       # the same line again: the same verdict
    sminos chat <the session's project> -n 3                                  # the reply, once
    printf '%s\n' "$L" | CLAUDE_CODE_SESSION_ID=$K sminos words act; echo $?   # refused on standard error; 3
    sminos words act --set
    {"v":1,"door":"words","set":1,"acts":["reply"],"capability":"press"}

## Outcomes & Retrospective

Pending: the gate has not started.

## For the composite's writer

Sentences of the hosted store's design that this gate makes false or incomplete, with the replacement proposed, and what H5 must know. None is edited from here. One reading of a binding sentence is taken as C10 took it: section 4's "a press is the owner's act, exactly as the door will take it" holds for the line the owner signs, and the machine adds `press` around it (the hub's time, the proof), which no signature covers and the door's digest leaves out (G9).

1. **Section 11, "A reply is a press": "its answer says whether the session was running, was woken, or holds the message and why".** The door answers before the wake, which follows the endpoint's word. *Proposed:* "its answer says whether the session runs, is woken for it, or holds the message and why (`delivery`: `running`, `waking`, `held` with `hold`; §2 of the words gate's execution document), and names the session addressed, which is the thread's current one".
2. **Section 5, "Words that are held": "checked again, as remote words are checked at delivery today".** Today's `words?` has no rule for a press: a device's words signed more than a day ago are a peer's (`WORDS_MAX_AGE_MS`), and this machine's own writer is judged by the machine's owners with no signer read (`words.ts`). H5 adds the rule (§4 here) and lists `press` in the welcome; until it does, sminos asks nothing about a press's event and the door refuses (G5). **What a reply whose proof no longer holds becomes is the endpoint's word, and the owner should rule it.** sminos carries out either: `refuse` drops it (nothing delivered, no wake, a line in `daemon.log`), `peer` delivers it as a peer's message. *Proposed, as today's rule for a device's words reads:* `refuse` where the signer is gone (the device removed or revoked, the member out of the org, a signature or a certificate that no longer verifies); `peer` where the device stands and the member only lost the leave to converse but may still message the session; no age limit of a day, since a press is good for the 30 days the composite gives it.
3. **Section 5, rule 2, at delivery.** An endpoint that has not read the org's state afresh should give no answer to a `words?` about a press's event. sminos then keeps the reply owed and asks again, counting nothing (G11). A `peer` given there would deliver the owner's words for good as a peer's.
4. **Section 4, "The time of an act".** For words the pressed time is a member of the event and is said to the session in a closing note (G10), capped at the machine's own time where the hub's ran ahead. MAWS reads one closing `[sminos] ` paragraph as sminos's note (`peer-envelope.ts`, `SMINOS_NOTE`); a reply that also woke its thread closes with two, the written time and then the wake's line, and the first is drawn as text until that reader takes both.
5. **Section 17, "How a reply is keyed in sminos, and for how long".** Settled: by its line's key, for 45 days (`sminos_doors`), the event carrying the key.
6. **H5, and section 4's "After the answer".** A reply changes no record of the store, so the copy's next sync does not show what became of a held reply, and the door keeps its first answer. The endpoint's own answer to `words?` about the event is that moment, and Z3 has a part for it (a line's `verdict`, sent after the receipt). Not sminos work as planned here ("Limits accepted", first entry).
7. **Section 5, rule 4, at delivery.** A machine set read-only after the door took a reply still delivers it: the event is this machine's own writer's, and sminos's read-only rule is for events written outside it. If the composite wants a held reply refused there, the endpoint's `words?` is where.
8. **H6's Status and the Tracking Map.** G-words: this document, `docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md` in doperpowers.
