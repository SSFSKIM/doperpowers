# Interim filter: a parked subagent rests through its children's parks (#887)

## Goal

7.255.0 (#885, `2026-12-14-interim-rest-design.md`) lets the main session
rest through an agent's interim notification (a "park": the agent ended its
turn while its own background work runs) when it will be woken again anyway.
It left subagent loops out, because where a parked subagent's children report
was unknown. Since then, that is where the cost is: in the 12 hours after
7.255.0 landed on this Mac, no main-session park qualified for a rest, while
36 parks woke a `plan-executor` loop. Each wake re-read about 266k tokens of
context, and 32 of the 36 answered "Waiting." and parked again.

This design lets a subagent rest through a child's park under the same bar
as main: **no report or message an agent wrote is dropped or held, and no
parked text waits unread without a bound.**

## What the engine does (2.1.347, probe 2026-12-15)

The probe: 16 sessions, a background general-purpose S parked on its own
300 s work and starting a child C, which parks with a number only it knows
and later reports. Only a logging plugin was loaded. The results and runner
are in `~/.local/share/interim-audit/routing-probe.md` and `routeprobe/`.

1. **Only an interactive session routes a parked subagent's children to it.**
   Headless (`-p`), all 12 cells sent C's park and final to main. Interactive,
   all 4 sent both to S: main's queue enqueued each and removed it with reason
   `delivered_to_agent`, the row standing in S's transcript. The real sessions
   with subagent wakes were interactive and show the same queue pattern.
   Engine 2.1.346 against .347, and a consumed placeholder, changed nothing.
2. `agent.report`'s `parentAgentId` names the spawner (S in all 16 cells),
   not the landing; `copiedTo` never appeared.
3. **A rested turn in a shell-parked S leaves S parked.** S's turn.step was
   answered at index 0 with an empty `end_turn`, `usage: null`. No request
   was made, and S was `waiting` again at once. C's final still woke S (94 s),
   and S's own shell's end still woke it (306 s). S's next model turn read the
   rested park: it echoed the number.
4. Right after a rest, the engine reports S's park again to S's parent: the
   auto-mode placeholder, at the same second.
5. `$.session.send({ to: { agentId: S }, text })` wakes a parked S
   (`isDelivered: true`); S reads it as "The coordinator sent a message while
   you were working: …". A send to a finished subagent resumes it.
6. **An auto-mode S parked only on a Monitor gets no rest.** At the rested
   turn the engine appended `[handback-send-enforce] Your report has not been
   delivered. Call SubagentHandback(…) now` and continued the same turn at
   indexes 1 to 3, so the model ran and handed back. Headless auto cells agree:
   a Monitor-parked S handed back by SubagentHandback, and a shell-parked one
   reported the placeholder.
7. In a subagent loop, `turn.start`'s text is the notification under the
   engine's frame: `[SYSTEM NOTIFICATION - NOT USER INPUT]` and three more
   lines, a blank line, then the envelope. The transcript row is the same
   framed text.
8. `$.session.messages({ agentId })` rows of a subagent carry no tool
   `result` records, only the `text` the model read (types, ToolUseSummary).

## Measured

Of 82 parks that woke a subagent loop on this Mac since 2026-12-14 09:00, 69
found the woken subagent with a background shell of its own still running.
The rest showed none in its transcript, and none was Monitor-only.

## Design

### Which subagent turns rest

A turn of a subagent loop S rests, with its first request (index 0) answered
by an empty `end_turn` and no model call, when all of these hold:

- the session is interactive, or the live check's knob is set. Headless,
  children report to main, whose own rest covers them;
- the turn's text is the engine's frame and exactly one interim notification
  whose result is agent text: not empty, not the placeholder. Anything riding
  along makes it a different text. Only a subagent's turn is read with the
  frame; main's notifications come bare, so a framed text in main was pasted
  and runs the model;
- S has a background shell of its own still running, the one configuration
  the probe saw stay parked through an empty turn (fact 3). The module learns
  S's shells from its own `Bash` calls (`tool.call`'s result carries
  `backgroundTaskId`). One is still running unless S's transcript shows
  either a terminal notification for it (`<status>` completed, failed,
  killed or stopped, at a turn start or folded into a tool result) or S's own
  `TaskStop` of it. The module retires a shell as it sees its end: in S's
  rows at a rest's decision, in the text of a turn S starts, and in the rows
  a compaction of S is about to fold into a summary, the last look at them.
  `$.session.messages` returns S's newest 4096 rows at most, so a full window,
  which may have lost an end notice off its old end, rests nothing. A Monitor
  does not count (fact 6), nor do child agents
  (a subagent with only children running completes on an empty turn). A shell
  the module did not see start (before a reload) does not count either, so a
  reload costs rests, never safety;
- the read S owes is recorded first (below).

The engine may continue a rested turn at index 1 (fact 6's enforcement). The
module rests index 0 only, so a continuation is an ordinary model request
that reads everything and clears what S owed.

### What S owes, and when it is read

`$.state` `{ plugin: 'doperpowers', key: 'interimUnreadAgents' }` maps each
owing subagent's id to `{ since, nudgedAt?, parks }`:
- `since` is when its first unread park rested, never moved;
- `nudgedAt` is the last nudge;
- each park is its task id, label, text fingerprint and copies, as main's.

It is written with `ifVersion`, `lasts: 'transcript'`, before the rest; a
write that misses means no rest. A step of S whose response carries `usage`,
with S's entry standing when the step began, removes S's entry, retrying the
compare-and-set a few times against other agents' writes. A rest cannot
happen while S's step is in flight, so the entry removed is the one the step
read. The cap of 32 parks per agent stands: a 33rd distinct park runs the
model. Neither does S rest once its oldest unread park is past the wait: from
then on, whatever wakes S runs its model.

### The bound: a nudge by message, then main

The tick that nudges main also walks the agents' entries, looking each S up
in `$.agent.list()`. Each job of the tick runs apart, guarded against itself
only: main's nudge waits for main to be idle, and must hold up no subagent's
nudge or read, nor the next tick.

- **S `waiting`**, and the wait has passed since `nudgedAt` (or `since`):
  record `nudgedAt` (compare-and-set), then send
  `$.session.send({ to: { agentId: S }, text })` naming the parked agents. S
  wakes and its model reads the rested rows (fact 5). A send goes only to a
  waiting S, never to a finished one, which it would resume.
- **S `running` or `pending`**: no nudge. A step under way, or the next one
  (no rest past the wait), reads the rows.
- **S not listed, or in any other status** (completed, failed, killed): S's
  run ended without reading them.
- **Twice the wait has passed since `since`**, whatever S's status: a nudge
  was refused, lost, or led to no read.

In the last two cases main reads in S's place. The module reads S's entry
afresh, then the owed rows from S's transcript (`$.session.messages({
agentId: S })`, by fingerprint), and submits them to main with
`$.prompt.submit({ wait: false })`, entering main's running turn rather than
waiting for main to be idle. The prompt names S and each parked agent, says S
did not read them, and quotes each text with the child's `.output` path. As
the prompt is admitted, it is dropped if S's entry has gone or been replaced
meanwhile: S read them. Once it has entered, the parks it carries are added
to main's own record (`interimUnread`), and only then leave S's entry, so at
no moment does neither owe them: main's next answered request clears them,
and main's nudge covers a turn cut short before its model answered. A
compaction of main keeps the prompt that brought them, found by the mark it
carries (S's id and the record's `since`), which each moved park records. The move lands just after the prompt entered, so the
request that reads it may have begun before it; that request's answer then
leaves the debt standing, and main is nudged once more a wait later: a second
read, never none. A nudge goes only to an S still `waiting` when looked up
again just before the send, since a send to one stopped meanwhile would resume
it; a stopped S's record stays for main to read. A submit
that fails, or a write to main's record that misses, leaves S's entry for the
next tick (a second copy at worst). This copies the stored row at the moment
the fallback is taken, and holds nothing before that. A text that cannot be
read from S's transcript is named by its agent and `.output` path, which
holds the child's own transcript. Main may then resume S itself: that is the
model's call, not the module's.

So a parked text waits at most twice the wait, plus a tick, before a model
reads it. Main's own nudge is unchanged.

### After a rest

S stays parked, and the engine reports S's park again to S's parent (fact 4).
The module adds no consumption for it. The engine's placeholder goes through
main's existing absorb rule unchanged, and anything else passes. A report
right after a rest cannot be proven to be engine-written: a fork's own words
may equal the placeholder, and a continuation may have run the model. So
passing it, at the cost of an extra wake, is the safe side.

If S's shell ended between the decision and the turn's end and the empty turn
completed S, S is no longer listed as waiting or running. The next tick finds
S's entry standing and has main read the texts. Nothing waits on a one-shot
timer, and a reload loses nothing: the entry lives in `$.state`. S's own work
was cut short in that case. That is the race this design accepts: the gap is
the few milliseconds of a turn with no request, against a shell's lifetime.
Main hears of it through its fallback prompt.

### Compaction of S's loop

`session.compact` with `agentId` S keeps what S has not read whole, by the
same rule as main's (`keepUnread`), against S's entry. A row read back, here
or for main's read in S's place, counts as a notification with the frame or
without: `$.session.messages` gave S's row without the frame its file holds.

## Why this cannot lose text

- The text is never taken. It is a row of S's conversation before any hook
  decides, and it is kept whole through a compaction of S.
- A rest needs a running shell of S's own, which keeps S parked and wakes it
  when it ends (fact 3). If an empty turn completes S anyway (a shell ended in
  the gap), the standing record has main read the texts at the next tick.
- What S owes is a host-kept record written before the rest, cleared only by
  a model request of S. It stands across reloads. A nudge wakes S after the
  wait; no rest follows past it. At twice the wait, or once S's run is over,
  main reads the texts instead, and they pass to main's record as they enter
  main, cleared only by a model request of main.
- No report is consumed that was not consumed before: the rest adds no
  absorb.
- Every failure (a state write that misses, a read that fails, an unknown
  shape) falls back to the model running.

## Scope

In: subagent loops of interactive sessions, through children's parks, with a
running shell of their own. Out:

- **Monitor-only subagents.** The engine's hand-back enforcement runs the
  model anyway (fact 6). Their share of the measured wakes is not known, and
  was none of the 82.
- **Headless sessions.** There, children's parks go to main, which already
  rests on them when it can.
- **Main-session rules** are unchanged.

## Done when

- `tests/mods/interim.test.ts` covers the subagent rest and its conditions,
  the per-agent record, the nudge by message, main's reading in S's place
  (S over, or the bound passed), and S's compaction.
- `tests/mods/live-interim-check.py` gains interactive subagent scenarios
  that pass:
  - a shell-parked S rests through C's park and reads C's number at C's final;
  - S reads it at the nudge when C never reports again;
  - a Monitor-only S's model runs at the park.
