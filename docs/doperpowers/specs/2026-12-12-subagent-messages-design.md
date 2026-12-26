# Subagents message the human

The to-human plugin's message tool (`mcp__to-human__message`, design
`2026-10-20-to-human-message-tool-design.md`) refused every subagent's call,
and every agent definition withheld it, so a subagent reached the human only
up the dispatch chain. The human asked on 2026-12-12 that subagents use it
too, the message appearing in the main session's transcript for them to read,
headed by the subagent's task, and never seen by the main session's model.
This was SSFSKIM/doperpowers#310, held until the human picked it up.

## The design

- **Where it is kept.** A subagent's call appends one row to the *main*
  conversation through `$.session.append`: a `system` row named
  `to-human.relayed` (a plugin's named row, Claude Code 2.1.346). A `system`
  row is a notice no request carries, so the main model never reads it; the
  engine draws a named row by raising `ui.render` at the plugin's own site
  (`{ plugin: "to-human", component: "relayed" }`), so the view draws it as
  any message, and a resume draws it again from the file. Kept in main, not
  in the subagent's transcript, because that is where the human reads, and
  at the moment it is sent, so it lands at the bottom of the transcript even
  for a background agent spawned long before.
- **Its heading.** The subagent's task as its Agent call described it
  (`$.agent.list()`'s `description`). The row's text opens with
  `From subagent "<task>":` so an export or the engine's own dim line (where
  no hook draws) still says whose it is; the view draws the message alone
  under `message · from subagent "<task>"`. The notification is headed the
  same way.
- **What the subagent learns.** Its call returns a result of its own: sent,
  the dispatcher does not see it, its turn goes on and its report is still to
  write. A fork runs under main's style, whose rule ends a turn on a message;
  without this a fork could end on one and hand back an empty report.
  `final` ends nothing in a subagent.
- **Who gets the tool.** Every agent definition in `agents/` lifts it from
  `disallowedTools`; the tool's description says what a subagent's message
  does, since a subagent reads no style. Each subagent is also told so as it
  starts (`SUBAGENT_NOTE`, a `SubagentStart` context), on the human's request:
  its own instructions say its report is all its dispatcher sees, and a
  one-line description among many tools was judged too easy to read past. The executors' "Detached" sections
  keep their escalation channels (a decision still needs an answer, which only
  the chain carries) and now say what the tool reaches.
- **Where it is refused.** Under MAWS (`MAWS_NATIVE_TO_HUMAN` set), whose
  surface draws its sessions from its own reading of the transcript and knows
  no relayed row: the subagent is told to put it in its report, as before.
  Also when the append is refused.

## Left out, on purpose

- **The project log and the desk.** sminos exports a session's messages from
  its main transcript's assistant rows (`bridge-rows.tsx` live,
  `sminos.py`'s `host_events` at Stop); a relayed row is neither, so it does
  not reach the log or the phone. Teaching both readers the row is sminos
  work with its own parity tests: #852.
- **MAWS** draws relayed rows only once it reads them; until then its sessions
  refuse (above); also #852. Since to-human 0.17.0 a MAWS that draws the
  subagent's accepted call says so (`MAWS_SUBAGENT_MESSAGES=1`), and its
  sessions take the call.
- **The parent learning of the message.** The issue proposed telling the
  parent session; the human ruled the main model never sees it. A subagent
  that told the human something can say so in its report.
