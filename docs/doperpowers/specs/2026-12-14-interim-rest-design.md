# Interim filter: the main session rests through a park instead of holding its text (#885)

## Goal

An agent that ends its turn while its own background work still runs
"parks", and the engine reports that park to a loop: an interim
notification. Each one that starts a turn costs that loop a model call with
nothing to do. Since 7.254.0 the filter (`hooks/mods/interim.ts`) absorbs only
the engine's content-free placeholder (the hand-back contract's park, auto
mode); a park that carries the agent's own words (bypassPermissions and
default mode, and a fork in any mode) wakes the loop's model.

The owner's bar (2026-12-14): **no legitimate report or message may be
dropped.** A park's text can be the agent's real report ("Status: DONE …"
beside a keepalive `sleep` or a `tail -f` monitor, with no later report).

This redesign makes text parks stop costing main-session model calls where
the session will be woken again anyway, never takes or holds the text, and
bounds how long a parked text can wait unread.

## What the engine does (2.1.347, live probes 2026-12-14)

Probes: `tests/mods/live-interim-check.py`, scenarios `sibling-bypass`,
`fork-sibling-auto`, `fork-sibling-shell-auto`, with the hook logging every
`agent.report`, `turn.start` and first `turn.step`.

1. A `turn.step` hook that answers without `next` (an empty `end_turn`
   response) sends no request. On the main loop the rested turn stores
   nothing: the notification row stays, no assistant row follows, and the next
   turn's model reads the rested notification together with what woke it
   (sibling-bypass, twice).
2. `turn.start`'s `text` on the main loop is the notification as the engine
   built it, envelope first. In a subagent's loop it is wrapped
   ("[SYSTEM NOTIFICATION - NOT USER INPUT] …").
3. A background subagent that ends its turn with only agents of its own
   running (no shell or monitor) completes, its text its final report, in
   auto and bypass alike. Its children's reports then land at main.
4. Where a report lands is not where `agent.report`'s `parentAgentId` points:
   that names the spawner. With the spawner completed, or parked on a
   `sleep` shell of its own, the reports went to main. In a real session the
   same day (81a586f2, a plan-executor parked on its own monitor), a fork's
   interim report woke the plan-executor itself. The rule that decides is
   not visible to a hook.
5. A main-session wake carries, besides its prompt, the session's
   attachments and hook context (the to-human style's reminder on every
   prompt), so "the request holds nothing but the notification" is not a
   test a hook can make by row shape.

## Measured (this Mac's transcripts)

Since 2026-12-12, roughly the current engine: 225 interim notifications
carried agent text; 64 were delivered into a running turn (no cost), 76
started a main-session turn, and 122 woke a subagent loop (a fork's park
waking its parked parent, mostly). Over the longer window since Dec 1 (an
older engine, where non-fork agents parked with text too): 2,450 text parks,
86% while another agent of the same parent was running; 9 parked agents
never reported again (their park was their report), 6 of them while a
sibling ran; the agent's own next report came within 5 minutes for 56% and
within 10 for 73%. `~/.local/share/interim-audit/` has the scripts.

## Why not hold the text (the #885 direction as first written)

The first direction kept the text in `$.state` and delivered it into the
parent's next turn. Every gap the reviews of 7.246–7.253 found comes from
the module being the text's keeper or deciding interim from final without
the engine's word: a final consumed as an interim at `agent.report` (nothing
tells them apart there outside the hand-back contract) ends a parent that
waited on that agent alone; a reload, `/clear`, an in-process resume, a
`/resume-agent` clone or a send that was only queued each lose or misroute
held text unless fenced. Custody can be made correct only by fencing every
one of those, and the module stays the report's sole keeper.

## The design

The engine keeps every parked text: the interim notification is delivered
as with no filter and stored in the conversation. The filter decides only
whether a main-session turn that it starts calls the model, and keeps, in
the session's state, the one thing it must not lose: that main owes itself a
read.

### The obligation (`$.state`, kept with the transcript)

`{ plugin: "doperpowers", key: "interimUnread" }`: `null`, or since when main
has rested with parked text unread and which agents' texts (task id, label,
a fingerprint of the text to find its row). It is written before a turn
rests (a write that does not land, or a read that fails, and the model runs
instead), and cleared only on evidence of a read: a main request whose
response came from the model (`turn.step`'s result with `usage`), begun while
the obligation stood. A synthetic answer (another plugin's, an API error
row) is no such evidence. Kept with `lasts: "transcript"`: a hot reload, a
restart and a resume bring it back, a rewind puts back what stood, `/clear`
starts without it (the conversation it speaks of is gone).

### Rest (main loop, interactive sessions)

A main turn whose prompt is exactly one interim notification carrying agent
text (`readInterim` on `turn.start`'s `text`) rests when:

- the session is interactive (`session.start`'s `isInteractive`): a headless
  run exits once only waiting agents remain, before any later wake or nudge;
- no row since main's last answer carries a sminos delivery receipt marker
  (`[sminos receipt …]`): the bridge, outside this hook, counts a request's
  receipts as admitted before calling `next`, so a rested request would
  settle a delivery the model never read;
- another agent of the session runs: `pending` or `running`, `kind:
  local_agent`, not spawned by a plugin (a sminos manager fork's answer never
  enters main), and neither the reporter nor any agent whose report a hook
  of this module saw in the last 2 s (its status flips 100 to 300 ms after
  the report);
- the obligation is recorded.

Then the first request is answered with an empty `end_turn`, no model call.
The runner is a reason to expect a wake soon, not the guarantee: the
obligation and the nudge are.

### The last runner's placeholder (`agent.report`, `prompt.submit` backstop)

A placeholder is absorbed unless the obligation stands and no other agent
runs (by the same reading): then it passes and wakes main. A state read that
fails keeps the placeholder.

### Nudge (the bound)

A tick started at `session.start` in an interactive session (`$.clock.every`,
one minute) reads the obligation; once it has stood `NUDGE_AFTER` (10
minutes), it submits one prompt (waiting for idle) naming the parked agents
whose texts wait above, and moves the obligation's time on, so a nudge that
did not lead to a read is repeated a whole wait later, never every tick. The
obligation's time is in the state, so a reload does not restart the wait,
and each module start checks at once.

### Compaction (`session.compact`, main)

While the obligation stands (or cannot be read: it is read before core
compacts), a compaction of main keeps what main has not read whole, by the
engine's handle and in transcript order: every row from the first unread one
on (the rested notifications and whatever rode their turns in, a sminos ask's
answer among them). That span opens after the last answer before the earliest
owed notification (found by task id and fingerprint, counting back from the
end as many copies as rested, so an older copy already read stays out), not
after the last answer: a plugin can write an answer row with no model read
(sminos's Read of an attachment), and since a read clears the obligation, no
read follows an owed notification. A tool result in the span keeps its call,
matched by id, whatever rows a plugin added between them. When the obligation
cannot be read, the span is what follows the last answer. A row core kept
stays where it is; a missing one goes before the first kept row that came
after it.

### Why this cannot lose text

- The text is never taken: it is a stored row of main's conversation before
  the hook decides anything, kept whole through a compaction.
- The decision rests on the engine's own words: the `<note>` the engine
  writes into an interim notification. A final report never carries it.
- What the module must not lose is a flag, kept by the host across reloads
  and restarts, written before a rest and cleared only by a read.
- Every failure (a state write that does not land, a read denied, a reload
  between `turn.start` and the first request, a hook that throws) falls back
  to the model running: 7.254.0's behavior.
- What rides a rested request (attachments, hook context, a plugin's row
  waiting for main's next request) stays in the conversation and reaches the
  model with the next request, at most `NUDGE_AFTER` later; a request
  carrying a sminos delivery receipt never rests.

## Scope

- Subagent loops are not rested: their model runs for every text park, as in
  7.254.0. A subagent woken by a park is parked on work of its own, and where
  its other children's reports land is the engine's undisclosed choice
  (fact 4), so "another child runs" does not promise it a later wake. Resting
  them needs that routing pinned first (a probe matrix: auto and bypass,
  shell and monitor, fork and non-fork child), then the same rules with a
  `$.session.send` nudge: #887.
- A park with no other agent running still wakes main at once: a rest there
  would trade a model call for up to `NUDGE_AFTER` of delay on what may be
  the agent's report.
- Main's own background shells are not counted as something that will wake
  it: a keepalive never would.
- Headless runs (`-p`, the SDK) are not rested: nothing after their exit can
  read for them.

## Done when

- Unit tests (`tests/mods/interim.test.ts`): rest only for one text interim
  in an interactive main turn with another agent running, the read recorded
  first; the reporter, a plugin's agent, a teammate and a just-reported agent
  not counted; every read or write failure, a receipt, a headless run: the
  model runs; a model-answered request clears the read, a synthetic one does
  not; the last runner's placeholder passes while a read is owed; the nudge
  after its wait and not before, dropped if the read came meanwhile; the
  compaction keeps owed rows whole.
- `tests/mods/live-interim-check.py`: the five earlier scenarios pass, and
  rest-bypass, never-bypass, nudge-reload-bypass.
- The audit after a few days of use shows main-session text parks with
  another agent running no longer starting model turns.
