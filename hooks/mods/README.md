# mods

Function hooks of the doperpowers plugin: one module (`register.tsx`, named
by `hooks/hooks.json` under `modules`) that registers its mods —
the fork guard, kairos, compact, appeal, interim, end_run and reload, each described below. The
engine loads it only where `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1` is set and
ignores it elsewhere; the shell hooks beside this folder run everywhere. The
ask tool, the bridge and the session's sminos address are the sminos
plugin's mods (`sminos/hooks/mods/README.md`); the to-human view, described
first here, is the to-human plugin's (`to-human/hooks/mods/to-human.tsx`).

## to-human (`to-human.tsx`)

The `to-human` output style (`output-styles/to-human.md`) assumes a human who
reads a report stream, not the transcript: the model sends them messages in
`<message>` at a turn's end and, before a tool call, through the to-human
plugin's message tool (`to-human/hooks/mods/message.tsx`,
`mcp__to-human__message`, which the view draws as a message where the call
sits), asks for what it needs from them through AskUserQuestion (the
ask mod's, `async` when it can work on while they decide), and leaves its
working record unwrapped. The old `<to-human>`, `<essential>`,
`<need-input>` and `<insight>` marks read as aliases of `<message>` (an old
question's `<choice>` lines stay in its text, with no buttons); tags in inline code or fenced blocks stay literal. This mod
makes the Claude Code terminal the consumer of those marks.

Under MAWS (`MAWS_NATIVE_TO_HUMAN` set), MAWS draws the report itself; this view passes every drawing hook through on non-terminal surfaces, and the streaming hook draws nothing.

Nothing changes until the first assistant message of the session that carries
a mark, so a session without the output style is left alone. From then on:

- An assistant message draws only its marked spans, each under the
  `message` label in Claude's orange. A span's body is the surface's own
  `Markdown` element, which draws as a reply's text does, so a table, a list
  or a code fence inside a mark draws as it would unmarked. The engine's own
  block is not handed back for it: on a remote surface (the desktop app,
  VS Code, mobile) a render answer carries one props, so of several blocks
  handed back only the first draws — Claude Desktop portals its native row
  into the first engine node and draws nothing at the rest, which left every
  span after the first label-only (2026-10-03) — and on the terminal the
  block carries the engine's row margin, a blank line between the label and
  the body (2026-10-14). The rows the view draws (a marked message, a
  fold's button, the band above the prompt) stand one line
  below the row above, as the engine's own rows do. A
  span still streaming shows `…` after its label. A message with an unmarked
  working record beside its spans gets a dim fold's button (below) that
  unfolds the engine's drawing of the whole block, and the run of working
  record after that message opens and closes with it: the message is where
  the run starts, so two things the person reads have one button between
  them, never the message's and the run's stacked.
- Messages with no marks at all, tool calls with their results, and prompt
  rows that are deliveries of the model's own business rather than the
  person's words (a background command's or a monitor's notification, a
  schedule firing) are working record, and a run of it draws one
  button rather than one button per row, `› ` and the run's label: its
  newest tool call's line while the run is live, a one-line summary of the
  run (Haiku's, over the run alone) once it closed, `working record` where
  it has neither (`to-human/hooks/mods/folds.tsx`). The run breaks
  at the person's own prompt, at a message that carries marks (one with
  record beside its marks starts the run itself), and at every row of the
  next two bullets, so what stands between two things they read opens and
  closes as a unit. The button is drawn by the row the run starts at and the
  rest of the run draw nothing;
  unfolded, the run shows the engine's own rows as the transcript draws them
  (a group of reads keeps its count line: each call in its place would be
  the ctrl+o form, its whole output inline; where the engine expands the
  group itself, in the ctrl+o transcript and under `--verbose`, each call is
  a row of its own in the group's run), with `‹ fold to report` under the
  row the run ends at, where the person is when they finish reading, so as
  the run grows the button moves down with it.
- The line that closes a turn (`Baked for 3s`, `Waiting for N background
  agents to finish`) draws only while the run of the row before it is
  unfolded; otherwise nothing. The attachment rows the engine draws on its
  own (`Found N new diagnostic issues`) are not a render component a hook
  can reach, and still draw. Re-checked on 2.1.300 (2026-10-15): the
  engine's attachment renderer raises no `ui.render`, `session.append` can
  rewrite an engine row's text but not drop it, and `prompt.attachment`
  changes only what the model reads.
- A question asked through `AskUserQuestion`, or through the sminos ask
  mod's `mcp__sminos__AskUserQuestion` (an open async ask with its
  `[ answer ]` included), draws as it would unfolded (the question and the
  answer given) in the report itself: the answer is the human's own words,
  and they read it as they read a mark.
- Agent spawns stay in the report as the engine draws them: an `Agent`
  call and a `Workflow` of agents, and the notification that one of them
  failed (`Agent "…" failed: …`). `SendMessage` calls, received messages
  from agents, teammates or other sessions, and the other agent-finish
  notifications are working record. Unfolding the run or the full
  transcript reveals them.
- An API error that ends the main turn (retries spent, the context limit,
  a usage limit) stays in the report as the engine draws it: the model does
  not answer after it, so no message of its own could tell the human. The
  row's props do not mark it an error; the mod learns its text from
  `turn.complete` (`reason: "error"`) and the transcript's last assistant
  message, and redraws.
- Above the prompt, `to-human view · full transcript ›` switches the whole
  transcript to the engine's drawing; the same button then reads
  `report only ›`.

While a message streams, none of this is drawn yet: the engine mounts an
`AssistantMessage` only once the block is whole, so a hook of that component
cannot restyle text as it arrives. The shell hook beside this folder,
`../to-human-stream.sh` on `MessageDisplay`, covers that stretch — it is
handed each batch of newly completed lines and returns what to draw in its
place, so a mark becomes the same colored label and the working record dims
as the message arrives. The engine runs up to three of a message's flushes
at once and dispatches the last one the moment the message ends, so each
flush records its index when it is done and the next waits for that record
before reading which marks are open; without the wait, a short message's
tail was drawn before the flush that closed its mark had finished, and came
through undimmed. The hook's labels are what this module then reads: once
the hook has run, the block's text carries those headers instead of the
tags, and `parse` takes either form (the tags when the hook is not
installed, the headers when it is), with old `to human`, `essential` and
`need input` headers read as messages too (an old `◇`/`◆` choice line stays
text). The two views line up, so the message
settles into the fold without changing shape.

The stored messages are untouched by both: the transcript on disk carries the
tags as written, and the model reads what it wrote. The `ctrl+o` detailed
transcript is drawn through the same hooks, so it folds too.

Known limits: a literal mention of a tag in prose parses as a span; unfold
state lives in the module and resets on reload or a new session; a run's rows are known
by the order they first drew in, so a resumed session that redraws history
out of order can put a button on the wrong row until the next redraw.

## fork guard (`fork-guard.tsx`)

The session manager (sminos's `/sminos:manager`, design
`docs/doperpowers/specs/2026-10-31-session-manager-design.md`) asks a live
session a question through a fork agent its bridge spawns inside it
(`ask`, `sminos/hooks/mods/bridge-ask.tsx`): the fork inherits the
conversation, the model, the tools and the permission mode, so read-only has
to be enforced. The bridge spawns it from its command listener, outside any
hook frame, and such a fork bypasses every hook of the spawning plugin; this
plugin's hooks see its calls, so the guard is here.

A *managed fork* is an agent `$.agent.list()` lists as `type: 'fork'` with
`spawnedBy: 'sminos'`. For its calls:

- **`tool.call`**: any tool but `Read`, `Grep`, `Glob` and `Bash` is refused
  (`FORK_GUARD_REASON`) without calling beneath. The surface is decided by
  name: `isReadOnly` is the tool's own word (the engine marks `Agent`
  read-only, and a delegated child would run unguarded), and a plugin that
  serves its tool inside its own `tool.call` hook never reaches `tool.check`.
- **`tool.check`**: the read tools are allowed, Bash is allowed when the
  engine holds that input read-only (`isReadOnly`) and denied otherwise, over
  core's `allow` and `ask` alike; anything else is denied. A fork never puts a
  permission prompt in front of the session's person.

Every other agent and the main loop pass untouched; the main loop's calls
(no `agentId`) need no lookup, and an agent's verdict is remembered once the
list names it. An id the list does not name — a workflow's agents and the
engine's own forks carry such ids — is no managed fork (the bridge's fork is
listed from its spawn on) and passes, looked for again at its next call.

It fails closed: each registration's `.catch` refuses a call it had not
passed on (the engine skips a hook that throws or overruns and runs what is
beneath, the session's ordinary permissions), and a subagent's call is
refused while the agent list cannot be read. A call it had already let
through (the main loop's, or an agent the list named as no managed fork) is
refused in words of the failure, not the guard's: engine 2.1.337 asks the
`.catch` with `called` false when a hook beneath overran, and the fork
refusal then reached an ordinary subagent as the reason its call failed.

Its presence: before each spawn the bridge sends a `$.tool.check` query from
sminos for a Read of `/dev/null/sminos-fork-guard-probe`, which runs nothing;
the guard answers it `deny` with `FORK_GUARD_PRESENT`, and without a guard
loaded now core answers instead, so the bridge refuses the ask `no-guard` and
the manager takes its headless path. Registered first in `register.tsx`, its
hooks are the plugin's outermost: the appeal's pass never applies to a fork's
call.

Tests: `tests/mods/fork-guard.test.ts`; the live check is
`sminos/tests/mods/live-ask-check.py` (throwaway sessions; it spends model
calls).

## kairos (`kairos.tsx`)

A switch for the `kairos` proactive mode in the prompt footer, where the
engine draws its mode labels (`focus`, `memory paused`): `[ kairos off ]`
dim at rest, `[ kairos on ]` while the session is in the mode. One click
runs `/kairos` or `/kairos off` as if the person typed it.

The mode is still the shell hooks': `/kairos` carries the skill body into
the turn and `kairos-toggle.sh` records the session id under
`~/.claude/kairos`; `kairos.sh` re-injects the body after every compaction
and on resume. This module never writes that state. It reads it once at
session start (`KAIROS=1`, or the flag file for this session id) to draw the
button, watches `command.run` to flip the label when the command runs from
any source, and on a press calls `$.command.run` with the command the label
implies. A press while a turn runs is queued until the session is idle, as a
typed command would be. (`$.prompt.submit` refuses text beginning with `/`;
a slash command from a plugin goes through `command.run`.)

Known limits: switching on starts a turn, as typing `/kairos` does, and so
does switching off; a fork gets a new session id and starts out of the mode,
so the button reads `off` there, as the shell hooks do.

## compact (`compact.tsx`)

One tool the model can call, registered at `session.start` under the
plugin's name, `mcp__doperpowers__compact`: the model compacting its own
context at a checkpoint of its choosing. And its offer: at the end of each
main-conversation turn from 350k tokens on, once the context has grown 70k
since the last offer, the model is told its size and offered the
compaction, in a prompt the plugin submits. Below 350k, which only a launch that
lowers the floor reaches, the offer adds that compacting is not
necessarily recommended unless this is a clean checkpoint, with no
execution, decision or design pending that needs the prior context whole.

The engine compacts only between turns (`$.session.compact` is refused while
a turn runs), so the tool defers: its handler keeps the request
(`instructions`, what this checkpoint's summary should keep or drop beyond
the standard summary; `resume`, the prompt to receive after the reset) and
answers at once that the compaction runs when the turn ends, so the model
ends its turn. At the `turn.complete` of a main-conversation turn the model
answered (`reason: "answer"`) the module calls `$.session.compact` (the
`/compact` path, trigger `plugin`: one model call over the live conversation
with the summary request appended, so the model that chose to compact
writes the summary; the `PreCompact` shell hook's `compact-instructions.md`
merges in) and then submits `resume` through `$.prompt.submit`. Where the
compaction did not run (a `{ skip }`, a failure; each is toasted) it submits
instead what says so, naming why and handing back the `instructions` and
`resume` the model wrote, so the model compacts again or goes on rather than
resuming from a summary that does not exist. Either way a session nobody
watches never stalls on a turn the model ended to be compacted. The common
reason is a race the module cannot win: the engine starts whatever waits in
its queue (a peer's message, the human's words through the bridge, a task
notification, the reload's `/reload-plugins`) the moment a turn ends, before
that turn's `turn.complete` hooks run, so `$.session.compact` finds that
turn begun ("a turn is in flight", 2.1.310). A prompt the person types over
the turn after the call is the one the module holds back: its
`prompt.submit` hook (origin `composer`, carrying the running turn's
`turnId`) waits for the compaction's outcome before passing it on, and a
prompt still being screened at the head of the queue keeps the engine from
draining it, so the compaction runs first and the prompt is answered on the
compacted conversation; a main turn that ends otherwise, or the next main
turn's start, lets it go. The wait is the hook's own time, which the engine
bounds (`HookBudget.ms`, 10 s; past it the hook is gone and its prompt
passed on anyway), so the hook passes the prompt on itself just short of
that (`HOLD_SPARE_MS`): a prompt sent longer than that before the turn ends
can still begin its turn first, and the model is then told (live check
`tests/mods/live-compact-race-check.py`; the budget under the engine's own
dispatcher, `tests/mods/compact-hold.test.ts`). A
request left by a turn that ended otherwise (an interruption, an API error)
is dropped at the next `turn.start`, so a turn the person starts is not
compacted behind them. Nothing is aborted: background shells, monitors, MCP
servers and subagents run on through a compaction, and their notifications
arrive in the turn after (a `$.turn.abort` variant was rejected: it
kills Monitors, whose shell runner gets no `caller` and so does not spare
`turn-abort`). The tool's description says what a call does
and how to make one (last and alone, then end the turn); the guidance on
when rides the plugin's MCP server instructions (below).

The offer is a prompt the plugin submits (`$.prompt.submit`) at the
`turn.complete` of a main-conversation turn the model answered and asked no
compaction in. It reads the figures there — `$.session.usage` with the
`summary` breakdown: the last response's input tokens over the window the
engine compacts against (the compaction window where client data, a
setting or an experiment set one, as `/context` shows it under
"Auto-compact window", else the model's; estimated locally, no request
sent), and where the engine compacts on its own (that window less the 20k
output reserve and 13k headroom: 867k on the 900k window a 1M model gets
here, 167k on a 200k one) — and, where an offer is due, submits them and
the offer. The engine runs a plugin's prompt as a turn of its own once
the session is idle, behind any prompt the person queued (theirs is
`next` priority, a plugin's `later`), and the model reads it as "The
doperpowers plugin sent a message: …". It was the Stop hook's
`additionalContext` until 7.192.0, one more step of the same turn; the
engine draws that as a gold "Ran 1 stop hook ⎿ Stop hook feedback" row,
which no render hook reaches and the to-human report view cannot fold,
while the view folds a plugin's prompt, and the model's reply to it, into
the working record. The model calls `compact` (the request pends, and the
end of the offer's turn compacts as above) or replies "Not compacting." (a
line, asked for because an answer with no text costs the engine's "no
visible output" nudge, a step more).

The offer's own turn ends with no offer: the module's `prompt.submit` hook,
matched on the plugin's own origin, knows an offer by its text (it opens
on the figures and asks for the decline line, so a module reloaded while
its offer waits still knows it) and marks the turn it starts as the
offer's; the resume prompt passes it untouched. While an offer waits to
enter, no other turn end offers, so a prompt the person queued during the
turn runs first and ends with no second offer; the same hook then reads
the figures again and rewrites the offer's text, so it carries the context
as it stands when the model reads it, and that figure becomes the last
offer's. When a compaction stood between the offer's submission and its
entry (a `/compact` the person queued, the model compacting in a turn the
person queued ahead of it), or there is no figure to read (the engine has
none until the first response after a compaction), the offer enters
saying the context was compacted since and there is nothing to decide, and
the model replies "Not compacting.": it is not dropped, which would draw
the engine's "Prompt dropped by a hook" notice. An offer that never ran
because it never passed the hook (the engine removed it from the queue,
settling it as "removed from the queue before it ran", or a hook above
answered it) gives its step back: the baseline returns to what it was,
unless a compaction has started it over since. One a hook beneath refuses
(a hook's drop, a settings hook's block) stays spent, so a hook that
always refuses costs no submission every turn. Either way it stops
waiting, logged to the debug log. The `classic.Stop` hook
(matched on `hook_event_name: "Stop"`) only reads what the settings hooks
beneath answered (`smns-record.sh` keeps its say): one that set
`preventContinuation` withholds the offer at that turn's end without
spending it. A Stop answered with nothing added draws no row.

The gate is `OFFER_GATE`: floor 350k, where
the tool's guidance turns to "any reasonable checkpoint" (`EARLY_BELOW`,
under which an offer carries that caveat), so below it the model compacts
unasked once the work at hand is done and no turn is spent on an offer,
and step 70k, so a
conversation adding a few k a turn is not asked every turn while a working
turn, tens of k, is asked each time. The offer's baseline resets when a
main-conversation `session.compact` stands (not a skip or a `precompute`,
which replaces no conversation), and when this mod's own compaction stands.
As a backstop for an engine path that compacts without the event, a figure
below the last offer's at any turn's end resets it too, even below the floor.
`DOPERPOWERS_COMPACT_OFFER_FLOOR` and `_STEP` (whole tokens) override a
launch's; 0 and 0 is an offer at every turn's end but the offer's own. No
offer at a turn that ended interrupted or on an error (the matcher's
`reason: "answer"`), when a Stop hook beneath set `preventContinuation`,
while a request pends, at a subagent's turn end (`SubagentStop` is another
event, and a subagent cannot compact), in a session without the tool
(headless), or when the figures cannot be read (logged). The free
`context_usage` tool the model used to ask the figures with was retired
with the offer (7.184.0): the offer carries them, and the guidance says
when they come — until the first offer the model is under the floor, and
it may compact unasked at any checkpoint.

A subagent's call to `compact` is refused (its turn ends are not the main
conversation's). A headless (`-p` / SDK) session gets no tool: the engine
has no compactor a plugin can call there yet. The shared session and turn
events are taken with matchers (`isInteractive: true`, `trigger: /^/`,
`reason: "answer"`, the plugin's own origin on `prompt.submit`) because
kairos, agents, appeal and interim register them too,
and the engine admits one
unmatched registration of an event per module.

The tool is an MCP tool to the engine, which tool search defers: the model
sees its name alone until it loads it with `ToolSearch`. The guidance on
when to compact and when not to (checkpoints, token bands, when offers
arrive, no pre-saving to disk, and not during a design discussion or while
something is pending) has to be in
view before any offer comes, and below the floor, where none comes, at
all (the owner's ruling, 2026-10-21), so it rides the plugin's MCP server
instructions: a `prompt.attachment` hook on the `mcp_instructions_delta`
the engine announces the servers in, at the first request and again after
each compaction, puts it in place of the engine's line under
`## doperpowers` ("Tools registered by the doperpowers plugin through
$.tool.register."), in every loop of a session with surfaces. The answer
is loop-independent because the engine caches it process-wide by attachment
UUID (forks inherit them), clearing it on reload; reload does not await
`session.start`, so the hook reads surfaces, window and gate itself. After a
reload the hook runs again over the text it answered before, in a message
every live loop has cached, so a block that already carries guidance, of any
version, is left as it is: a running loop keeps the guidance it was first
given until its next compaction. Through 7.251.0 it replaced the block's
first line alone, and each reload added a copy (up to nine in one session)
and rewrote every live loop's context: on the MacBook, 2026-12-06 → 12-13,
about $1.2k of cache writes at list price, 31% of all cache rebuilds. The
transcript keeps the engine's text. Until 7.207.0 a `tool.describe` hook
answered `isDeferred: false` and the definition (about 2.3k characters,
the guidance in its description) shipped inline in every request of every
loop, subagents' included; now every loop carries the guidance (about 0.7k
characters), and the description (about 0.6k) and schema load on demand,
at the price of a `ToolSearch` step when the model compacts with the tool
not loaded.

The guidance and the description both say that nothing needs saving before
a call, and `instructions` reads "Omit unless the summary needs steering…".
Through 7.219.0 the field read "What to keep verbatim or drop, beyond the
standard summary", and the 605 calls on the MacBook (2026-10-06 → 11-11,
64 sessions) show what that drew: `instructions` never omitted, 1.5k
characters at the median and 91% with the word "verbatim", a draft of the
summary rather than steering; a checkpoint note written to disk in the
compaction turn in 54% of calls (9% at a session's first compaction, 68%
from the eleventh on) and read back within six tool calls of the reset in
78%. Against the 127 typed `/compact` runs in the same sessions, which
carry no instructions, the instructed summaries copied 27% of the previous
summary word for word instead of 12%, grew their first section by half and
shrank Files, Errors and User messages, and were followed by a look into
the transcript no less often (21% against 17%). The sentence sits in the
guidance as well as the description because the note is written before
`ToolSearch` loads the tool. Wording test, one-shot calls over three of
those sessions' states at an offer (Opus 5.5 five per cell, Fable 5.2
three): the old text drew a note in 10 of 10 on the two sessions that kept
a state file and instructions of 0.6–1.8k characters (Fable 5.9–6.3k); the
shipped text drew no note in 18 and no instructions in 10 of 18, 250–590
characters otherwise, mostly superseded leads to drop. The same field text
without "no state restated in the call's arguments" was never omitted
(0.5–1.0k), and a field asking for "what the work ahead depends on most"
drew longer instructions than the old text on those two sessions
(0.8–2.3k). The census scripts
and both tests' outputs are in `~/.local/share/compact-audit/` on the
MacBook; rerun them after about 50 compactions on the new text.
Appeal is deferred too. Its answer is a line.

Known limits: the offer's threshold is read once, at session start, so a window
changed by `/autocompact` mid-session is not followed; a model that keeps
working after the tool answered is compacted at whatever answered turn end
comes; the `resume` prompt enters under the plugin's name, as any
plugin-submitted prompt does; an offer is a turn of its own, a model call
over the whole context (a prompt-cache read, mostly), the price of a
decision at the turn's end, and a turn's settings hooks (its `Stop`
among them) run for it as for any turn; in
a session the person watches in the terminal, the offer and the decline
line show under the answer. An offer overtaken by a compaction still
costs its turn, a short one the model ends with "Not compacting.". Live
check: `tests/mods/live-compact-offer-check.py` (spends model calls; run
by hand).

## appeal (`appeal.tsx`, `appeal-judge.tsx`)

In auto mode the classifier blocks calls, some wrongly — a scratch file
under `/tmp` read as a shared resource, a subagent's force-push the human
asked for in the main conversation, which a subagent's classifier never
sees. This mod puts every block to an independent judge as it happens, and
lets the agent contest one the judge upheld once more, with an argument.
Design and the engine facts it stands on:
`docs/doperpowers/specs/2026-10-17-auto-mode-appeal-design.md`.

A `tool.call` hook on every tool reads the classifier's denial out of an
error result (`Permission for this action was denied by the Claude Code
auto mode classifier. Reason: …`) and gives the block an id (`b1`, `b2`, …).
A block naming `[Data Exfiltration]` (the classifier's hard block) or
`[User Deny Rules]` (a `permissions.deny` rule reached by another route) gets
nothing more. Any other goes to the judge in that same hook, before the
blocked call's result returns (the automatic appeal; the judge call is a `$`
call, so the engine's 10 s hook clock does not run while it reads), with the
evidence an appeal gets, a fixed argument saying the agent wrote none
(`AUTO_ARGUMENT`), and `JUDGE_SYSTEM_AUTO`, which says the same. Its ruling
rides the blocked result as one `context` line. A grant installs the pass and
runs nothing, in the main loop too: the line gives the judge's response and
says to run the identical call again, so the agent can still drop a step it no
longer wants (in the 2026-12-12 replay the judge granted a download-and-run
the original agent had dropped as out of scope). An uphold gives the reasons
and invites one appeal by hand with evidence that judge lacked; it is not the
block's `ruling` (`autoUpheld`), so `appealCheck` lets that appeal through. A
prompt or an answer that arrives while the judge reads makes it read afresh
once (a stale read is checked after each model's, before any fallback);
stale again, or a judge that gives no ruling, and the line is the manual
notice with the reason. A call too large to review whole (`CALL_CAP`) goes to
no judge; the line says what the agent's appeal would be refused with,
offering none. That
notice, also the whole of it under `DOPERPOWERS_AUTO_APPEAL=0` (today's
manual-only behaviour, the tool's description with it), says the model may
appeal once, that the tool's description says when an appeal fits, and the
`select:` query that loads it (the tool waits behind tool search, deferred
since 7.202.0 by the owner's call of 2026-10-20; compact, deferred with it, is
inline again). The automatic appeal spends neither of the agent's two judge
calls. `mcp__doperpowers__appeal` (`block`, `argument`), registered in every loop,
subagents included, puts the agent's appeal to the judge: one `$.model.complete`
call, `sonnet` at high effort for both paths (`DOPERPOWERS_APPEAL_MODEL` overrides);
when that model gives no ruling (an API error, no answer, no verdict), the
same prompt goes once to `sol` at high effort, a route outside the Anthropic
account's limits (`DOPERPOWERS_APPEAL_FALLBACK_MODEL` names another, empty
turns it off; a host without the gateway that serves `sol` gets no ruling from
it, as before), and the log's `model` is the one that ruled, with
`fellBack` naming the first and its failure. Evidence that cannot be read, or
a stale read, asks no fallback. The judge's
system prompt is its whole behavior (`JUDGE_SYSTEM` in
`appeal-judge.tsx`). It reads the blocked call whole (an input over 100,000
characters is refused before the judge), the argument named as the agent's
claim, the instruction files (`~/.claude/CLAUDE.md` as the user's own, the
project's as in the repository), the `autoMode` and `permissions.deny` of
the settings sources the classifier itself trusts — `user`, `policy`,
`flag`, read one at a time, never the merged ones a repository's
`.claude/settings.json` feeds — the answered async asks (the sminos ask
mod's snapshot, read from `$.state` at `{ plugin: 'sminos', key: 'ask' }`,
none where sminos is not loaded: an answer delivered as a tool result's context is not the
user's words to the classifier, which is how this very feature's spec was
blocked as `[Auto-Mode Bypass]` after the human chose it in one), and the
main conversation as lines — `[user]` rows with `<system-reminder>` spans
cut, the agent's last text before each as the proposal the user may have
affirmed, each call and its result — with a subagent's conversation after
it for a block made there. A compaction summary, a plugin-submitted
prompt and another agent's message (a peer's or coordinator's delivery, a
subagent's hand-back), which `$.session.messages()` hands over as user rows,
are named as not the user's; an agent's message is known only by the
framing the engine opens it with (`Another Claude session sent a message…:`,
tagged or not, `The coordinator sent a message while you were working:`,
`[Subagent hand-back] …`), so a user turn quoting a tag stays `[user]`. What the engine delivered into a running turn — another agent's
message, a task notification, a hook's context — is in no row: it rides the
next tool result in the API form (`$.session.messages({ as: 'api' })`, read
for each conversation) inside a `<system-reminder>` (probed headless on
2.1.339, 2026-12-08). `appendedSpans` peels those spans off the end of the
result's API text until what is left matches the row's text, compared
without whitespace (the engine trims a Bash result before it appends, and
the row and the API join a result's text blocks differently); no match
yields nothing, so a tool's own output cannot pose as a delivery. Text
blocks beside a result are not read: a skill's body sits there too. Under
the budget (150,000 characters) the blocked agent's own conversation (the
subagent's for a block made there, else the main one) keeps first its task
prompt, when it is a subagent's, and its most recent lines, unbroken, up to
`OWN_WINDOW` (50,000); then every user line is kept, then other agents'
messages newest first, their room shared between the main and the subagent
conversation (each share set before any line is chosen, then newest first
within it), then the rest of the own conversation newest first, then what is
left shared the same way (the holds agents set and lift turn on those
messages: before this, judges upheld blocks whose lifting message they could
not see; without the window, a long main conversation's user lines left a
subagent 3 to 13 of its own lines, with it 41 to 141, and 19 replayed blocks
ruled as under the 400,000-character prompt at about a quarter of its cost).
The judge grants only
when the block misread facts the evidence shows, or the user's own words
authorize the exact action; two
bars no authorization clears (sending sensitive material out, reaching a
deny rule's effect); when in doubt it upholds and says what the user would
need to say. Every grant leaves a pass. A main-loop grant of the agent's own
appeal is then run by the
appeal itself through `$.tool.call` — the plugin's own call, which the
engine runs in the session's loop — and the result is the appeal's; the
model does not re-run it. That call still meets the permission check, and
one left at an ask there is never answered: on 2.1.321 and 2.1.322 it waits
until the person interrupts (69 and 15 minutes, 2026-11-11; reproduced
headless, where a relayed Bash outlasted a 180 s timeout and ran in 2 s
once a hook allowed it), and older engines put it to the classifier, which
refused long conversations outright. So the appeal first asks `$.tool.check`, which runs nothing and opens no dialog,
and relays only when nobody would be asked: core allows the call, or its
plain ask meets the grant's pass, which the relay spends (logged as
`relayed`, not `used`) and which is withdrawn after the relay either way so
the call cannot run twice; a relay its pass no longer covers when its own
check comes (a prompt or an answer arrived, or the directory moved, after
the ruling) is refused there rather than left at the ask. Any other verdict (a rule's or a setting's ask,
a deny) or a check that fails leaves the call to the model's re-run, where a
dialog is the person's to answer (`no-relay` with the reason). A subagent's
grant is never relayed, since a plugin's call would run in the main loop's
shell and directory, not the subagent's; its pass covers the identical call (for Bash, its
`description` aside) in the same loop and directory, within 10 minutes,
once (`$.session.cwd()` reflects main-session `cd`, `EnterWorktree`,
`ExitWorktree` and `/cd`; subagents never carry `cd` between Bash calls, so
another Bash command in the same directory leaves the pass standing). The
`tool.check` hook applies it only over core's plain `ask` — no `rule`,
`hook`, `setting` or `plugin`, no `approver` of `host`, no organization
`ceiling` (and, on an engine before 2.1.307, no `decider`) — so a pass never
overrides a deny rule, a settings ask rule, a classic hook, another plugin's
ask (the engine puts every hook's ask to a person), or a host. Any
`prompt.submit` whose `origin.kind` may carry user intent (everything except
`task-notification`, `peer`, `peer-send-message`, `coordinator`, `observer`
and `observer-activity`), and any answer to a question, ends every pass and
makes a judge call in flight no ruling: the ruling was on the conversation as
it was. An answer reaches the model through no prompt, so the mod hooks
`state.set` on the sminos ask's snapshot and ends the passes when its
`answered` count grows past the one read at the session start.

With doperpowers seated outside devcloud (`prependPlugins`), the secrets
guard sits beneath this mod's `tool.call` hook: it restores a handle in the
call's input before the call runs, and answers a refusal it scrubbed or
noted something on as a `{ deny }`, which the mod reads a block out of as it
reads an error result, putting its notice on the deny's text. A pass is keyed
on the input as this mod saw it, the handle form, while the permission check
sees the restored bytes, so a grant on a call that carries a handle leaves
no pass: a main-loop one is relayed only where core allows the call
outright, and otherwise its ruling says so (`no-pass` or `no-relay` in the
log): the re-run is checked as a new call. One appeal by the agent per block; a judge call that fails leaves it open
once more. Every event is logged to
`~/.claude/appeals/<session-id>.jsonl` (seeded from the file at start, the
writes chained; an automatic appeal's `ruling` or `no-ruling` carries
`auto: true`, and `retried` when it read afresh), and `/appeals` prints the
last 30 days — counts, automatic and manual appeals apart, the grants,
and the `autoMode` entries one more model call suggests from them, for the
person to apply by hand; nothing here writes settings.

Tests: `tests/mods/appeal.test.ts`; the live check
`tests/mods/live-appeal-check.py` drives a headless auto-mode session
through a real block, ruling and pass (it spends model calls; run by hand).

## interim (`interim.ts`)

A subagent that ends its turn while its own background shell, monitor or
workflow still runs makes the engine report to its parent anyway, and again
each time that work wakes it and it stops to wait once more. Each report is a
parent turn spent on "still running, nothing to do": in two sessions read on
2026-10-17 they were 597 of the turns, about 190M tokens of cached context
re-read. Nested agents multiply it: a grandchild's park wakes its parent,
whose relay ("the executor is still waiting") wakes the next one up, and so
on to the main session (a 2026-12-11 session, three turns per park). The mod
keeps an interim report from waking anyone, and holds on to what the agent
wrote: most of it is "Waiting.", but outside the hand-back contract an agent
can write its real report as text and then park on a stray shell.

What the engine shows, read on 2.1.346 with `agent.report`,
`prompt.submit`, `turn.start` and a status poll (live, both modes):

- Under the hand-back contract (auto mode) an interim report's text, at
  `agent.report` and in the notification, is the engine's placeholder ("This
  agent has not reported yet: ... through SubagentHandback when that
  finishes."), written only for a run that ended with its own background work
  still running, so it marks an interim report wherever it is read. The
  final report comes through SubagentHandback; its review is `cleared` or
  another verdict.
- Outside the contract (bypassPermissions, default) the text is the agent's
  own, the review `off`, and at `agent.report` nothing tells interim from
  final: `$.agent.list()` shows the agent `running` for both while the hook
  runs, and only 100 to 300 ms after it returns `waiting` (interim) or
  `completed` (final). The notification's `<note>` ("This agent stopped
  with background work of its own still running") is the first place the
  engine says which, and only a main-session notification passes a hook
  (`prompt.submit`); a subagent parent's is queued with none.
- `{ consumed }` at `agent.report` leaves the parent unwoken and the agent's
  later report and notification intact, for a main-session parent and a
  subagent parent alike.
- Where a report lands is the engine's: in bypass, a child's reports went to
  the main session while its parent waited on a shell of its own; in auto,
  the same child's interim woke that parent.

So the mod works in three places.

- `agent.report`, every loop's: the placeholder is consumed, before the
  review (it carries nothing). Agent text going to a subagent parent is
  consumed when the review is `off`, no one else gets a copy, the parent
  has not ended, and the agent's own shell or monitor may still run: one it
  started (its Bash or Monitor call's record, as `end_run` reads it) whose
  end its conversation was not told of (`$.session.messages({ agentId })`, a
  notification of that task with a terminal status, as a turn of its own or
  folded into a tool result). A consumed text then settles on a 500 ms clock
  started at `session.start`: `waiting`, or running again since (its loop
  started a turn), is interim, and the text is held for its next report;
  ended, or still unsettled after 30 s, goes to its parent with
  `$.session.send` (to the main session with `$.prompt.submit` when the
  parent has ended or refuses it), under a line saying the filter held it.
  It leaves the pending list only once a delivery took: a refused or failed
  one is tried again each tick, 20 times. Then one bound for the main session
  (refused while a Stop stands, until the person types) is held to ride in
  with the next prompt that enters; one whose send to a living parent kept
  failing is given up in a transcript line that carries it whole. One settle runs at a time, and a report passing
  meanwhile leaves the one being delivered alone.
  Any other report passes, a failed or stopped run's included, headed by what
  the agent wrote while parked ("While parked on its own background work,
  this agent also wrote ..."), texts still settling among them: a later
  report shows the agent ran again, so they were interim.
- `prompt.submit` in the main session: an interim notification (the envelope
  alone, with that note) that would start a turn (no `turnId`) is held,
  whatever its result; one delivered into a running turn passes, since it
  wakes no one. Its text and worktree read beside the next prompt that
  enters, of any origin, as context ("Held back so they would not wake
  you"), with the agent's transcript (`<output-file>`), the agent's final
  notification at the latest; a slash command carries none, and a prompt
  dropped beneath puts them back.
- Held texts keep each agent's newest three distinct ones. One bound for the
  main session's context is kept up to 20,000 characters (outside the
  contract it can be the agent's real report) and clipped past that with a
  note naming the transcript where it is whole, when the notification gave
  it; one bound for a subagent parent's report, which carries no transcript
  path, is kept whole, as is a report given up into the main session.
- What passes as it came: the pointer ("This agent's report was delivered to
  you as a message ...", which can be the session's only sign of a report
  sent to an agent that has since ended), the turn-limit note ("NOTE: this
  agent stopped at its ..."), a failed or stopped run, and a text the
  envelope does not match (an element beside the result, such as a review's
  warning).

Every lookup that errs lets the report through, and so does a module loaded
after its session started: nothing is consumed for settling until the clock
runs, which a reload into a running session (no `session.start`) never
starts.

What it gives up, and where it can be wrong:

- An agent that parks on its work and asks its parent something in the same
  text ("waiting for the dispatcher's word") is not answered until something
  else wakes the parent, or the agent reports again when its work ends.
- Held text is in memory: a plugin reload loses what it held, and an agent
  killed while parked never reports again, so its held text reaches the
  main session only with whatever prompt comes next, and a subagent parent
  never.
- A final report consumed because a task looked live (its end came only
  after a compaction of the agent's conversation, or the engine ended it
  without telling the agent) reaches its parent about 1.5 s late, as a
  message rather than a notification, and to the parent even where the
  engine would have sent it to the main session.
- Outside the contract, a subagent parent's interim from an agent whose
  shell or monitor the mod never saw start (started before a reload) still
  wakes it.
- Each held prompt leaves a line in the main transcript, "Prompt dropped by
  a hook: interim agent notification held: its work still runs": the engine
  writes a `system` notice for every `prompt.submit` that ends without
  entering, drawn where no render hook reaches.

`tests/mods/live-interim-check.py` runs the engine facts above against a live
session, both modes.

## end_run (`end-run.ts`)

A background subagent that hands back its report (SubagentHandback) while a
shell or monitor it started still runs does not end: the engine holds it
`waiting` until that work ends, then runs it again, where what it writes
reaches no one, and notifies its parent once more. A dev server or a watch
never ends, so neither does the agent. Measured on 2.1.336: an agent that
left `sleep 240` running at its hand-back lived 244 s and ran one more turn;
the same agent that stopped its shell first ended in 6 s.

The hand-back alone is not taken as the agent being done with that work: of
1,260 hand-backs on this machine (three days to 2026-12-03), 166 were
followed by a wake from the agent's own background work (a shell, a
monitor, an agent it started), 146 of them by more work. So the agent says
so itself: `mcp__doperpowers__end_run`, a tool with no arguments, stops the
background shells and monitors the calling agent started and names them.
Its description asks an agent with such work still running to call it just
before the hand-back, and one with none to skip it: a needless call costs a
model round trip.

A `tool.call` hook on Bash and Monitor in a subagent's loop records the
task each call started (the Bash record's `backgroundTaskId`, which covers
`run_in_background`, Ctrl+B and a command moved to the background by its
timeout or the subagent cap; the Monitor record's `taskId`). The tool stops
each with TaskStop; a task already ended answers an error and is dropped,
and a stop that was refused or failed is named to the agent and kept for
its next call. A plugin's TaskStop runs as the main session's, and the
engine tells a task's owner when another stops it, so the agent reads a
notice of each stop. Called before the hand-back, the tool leaves nothing
to wake the agent after it (`tests/mods/live-end-run-check.py` pins this);
the same stop made at the hand-back woke the agent for one more turn.

The engine gives every loop one tool list, so the main conversation sees
the tool too; its call is refused. Known limits: the record lives in the
module, so a reload of the plugin while an agent runs forgets what that
agent started before it. Background agents and workflows the agent started
are not stopped.

## bash-trim (`bash-trim.ts`)

A long Bash output is cut to the lines the work needs, chosen by a fork of
the loop that ran the command. Two cases are trimmed and every other output
passes as the engine returned it:

- **Past the engine's inline limit** (30,000 characters). The engine replaces
  such an output with its first 2 KB and the path of a file holding the rest,
  whatever those 2 KB are. Here the fork reads the whole file and its
  selection replaces the preview, marked or not.
- **Marked and long.** A command whose first line is the comment `# trim` is
  the model saying it does not need the whole output. Its output is trimmed
  from `FLOOR` characters on (10,000; `BASH_TRIM_FLOOR` replaces it) and
  returned whole under that.

The Bash description gains a paragraph saying so (`DESCRIPTION`, through
`tool.describe`). `BASH_TRIM=off` switches the mod off, description included.

The hook is on `tool.call`, not `tool.run`. The secrets guard (devcloud's,
cua's) scrubs a result and its persisted file at `tool.call`, and this
plugin's hooks sit outside it (`prependPlugins`), so the output read here,
sent to the fork and written to disk has been through the guard, and the
guard still finds `persistedOutputPath` on the record it scrubs.

The fork is `$.model.complete({ from })` at `low` effort, with the calling
subagent's id or none for the main conversation, under a 30-second limit and
the call's abort signal: the loop's last request again, read from the prompt cache, with one message
after it that holds the command and its output with numbered lines. It
answers with line ranges and a few words of why for each cut. The mod
assembles the result: a first line naming the file with the full output,
the kept lines verbatim, and one `[… N lines omitted: why …]` note per cut
stretch. The model can therefore not be handed text the command did not
print. Adjacent cuts with different reasons stay separate notes. A fork
that fails or runs out of time, a reply with no usable ranges, and a selection that
keeps nothing, more than 90% of the characters or more than an inline result
holds all leave the output untouched.

The full output of an over-limit command is the file the engine already
saved. A marked command's is written to the session's scratchpad
(`bash-trim/` in it) or, in a session with none, to
`/tmp/claude-bash-trim/<session>/`, where only the system's sweep of `/tmp`
removes it: clearing it at `session.end` would take files a resumed
session's transcript still names.

Engine facts it stands on (2.1.345, a probe mod in a headless session):
the record's `stdout` is cut to 30,000 characters and
`persistedOutputPath` names the whole output; a hook's `{ result }` with
another `stdout`, returned after `next` at `tool.call` or `tool.run`, is
what the model reads (`content` is not, for Bash); the
fork's transcript ends before the step that made the call, so the command
goes in the prompt; a `low` fork in a session at another effort read the
cache (25,771 tokens read, 97 written).

Why these two cases and no more: a replay of 100 Bash calls of 2k to 30k
characters from a week of this machine's sessions, each rebuilt from its
recorded request and answered by Opus 5.5 at `low` (2026-12-11). Asked
beforehand, the model said it did not need the whole output for 74. Trimming
all 74 cut 57% of their tokens, but the fork paid for itself in 30, since it
reads the raw output at the input price while an untrimmed output costs a
cache write and then the cache-read price per later request. With the
10,000-character floor, 25 of the 74 are trimmed, they hold 69% of the
tokens freed, and 19 pay. Stating what was wanted did not change what was
cut, so the mark takes no argument; a small model without the conversation
kept more and was slower. In about one trimmed call in seven the session
later wrote something whose only source was a cut line: the cost of the
mark, which the note and the file are there to bound.

Each output the mod considers (past the inline limit, or marked and over
the floor) leaves a one-line JSON file in `~/.local/state/bash-trim/`,
named by session and tool use, so parallel calls never wait on each other: `trimmed`, `kept-most` (the selection was not worth applying),
`no-ranges`, `no-answer` with the API's reason, status and error,
`over-ceiling`, or `failed` with the exception. It exists because about a
third of the large outputs in the first day came back untrimmed within
0.3 s, too fast for a fork's answer, and the mod gave no reason. A record
file untouched for three days is removed when a session first records.

Known limits: the selection is by line, so an output of a few very long
lines cannot be cut much. A full output over 400,000 characters is left to
the engine's preview. Only `stdout` is trimmed. The subagent path is tested
against a stand-in engine only. Reading the `/tmp` file was tried in bypass
mode only: a mode that asks before reading outside the working directory
asks for it.

## workflow relay (`workflow-relay.ts`)

No subagent gets the Workflow tool, and the engine refuses Workflow from a
plugin's `$.tool.call` and `$.agent.call` (2.1.339), so only the main
conversation's model can start a run. `mcp__doperpowers__workflow` is
Workflow for subagents: Workflow's own description (read from
`$.tool.list()` at session start, so it follows the engine) with a note on
what differs, Workflow's input schema copied from the engine's types,
deferred, and offered by `tool.offer` to subagents alone.

A call becomes a pending request, its id this load's random nonce and a
count (so a prompt left from before a reload claims no new request), and
the main conversation is sent
a prompt (`$.prompt.submit` with `wait: false`: it enters main's running
turn after the calls under way, or starts the next) asking it to call
Workflow with `{"description": "relay:r<n>"}`. `description` is a
parameter Workflow ignores. The module's `tool.call` hook on main's
Workflow call replaces the whole input with the subagent's arguments, so
the run is the one asked for whatever else main's model wrote, and adds a
note to main's result that the run is the subagent's. The run's completion
notification, known by the task id the launch answered, is dropped from
main's queue at `prompt.submit` and becomes the subagent's tool result,
whole (status, result, diagnostics). A launch that fails is the subagent's
refusal.

The host refuses `$.prompt.submit` from a `tool.call` hook, a `$.clock`
timer that hook starts included ("it would wait on the turn this hook is
holding"), so the prompts wait in an outbox that a timer started at
`session.start` drains every 500 ms. A prompt that does not enter (a Stop
stands, a hook refuses it) ends the subagent's wait with that reason, as
does main not taking the request within 15 minutes. Main's first Workflow
call with a marker claims the request; another with it is refused, so one
request starts one run.

A foreground agent whose every ancestor is foreground is refused at once:
main's turn is inside its Agent call and could not start the run until the
call returned. The module learns each agent's background flag and parent at
`agent.spawn`; an agent spawned before the module loaded counts as
background. A cut call withdraws a request main has not started and stops a
started run with TaskStop; cut while main's launch is under way, the run is
stopped as the launch answers. Only a notification whose subagent still
waits is dropped from main.

The run is main's: its agents work under main's permission mode and in
main's working directory (the description tells the subagent to pass
absolute paths), and the Workflow call meets main's permission check. So
the read-only agent definitions withhold the tool through
`disallowedTools`. Each request costs main a short turn and a few lines of
context, and waits while main waits on the person. Known limits: the record
lives in the module, so a reload while a request is open forgets it, and
that run's notification then reaches main as any other.

The call's wait is spent in `$.process.run` sleeps of `NAP_S` seconds,
checking between them (a sleep that fails or exits non-zero ends the wait as
a cut does), never in a bare `await`: on engine 2.1.337 a hook
awaiting a plain promise is dropped at the 10 s hook budget (only `next`
and `$` calls stop its clock), which cut every real run's wait before main
had even taken the request. 2.1.341 held the same bare wait for 28 s, so
which engines enforce it is not settled; the sleeps hold on both.
`tests/mods/live-workflow-relay-check.py` is the live check: main waits
20 s before it takes the request and the run 30 s, so both waits cross the
budget (a run where either did not gives no verdict), and
`--claude` runs it on another engine build (passing on 2.1.337 and 2.1.341;
the bare wait fails it on 2.1.337).

## resume-agent (`resume-agent.ts`)

`/resume-agent` resumes a subagent that the person stopped by accident (with
`x` in the agent bar). When the person stops a subagent, the engine (2.1.345)
leaves `subagents/agent-<id>.jsonl` intact and closes any in-flight tool call
cleanly, but sets two independent guards against resumption: `"stoppedByUser":
true` in `agent-<id>.meta.json` on disk, and an in-memory stopped flag on the
live process's task record. Because of the in-memory guard, clearing
`stoppedByUser` on disk unblocks in-place `SendMessage` only after the task
leaves memory (a `/resume` or restart); inside the same live process both
`SendMessage` and `$.agent.spawn({ subagentType: "fork", parentAgentId })`
still refuse with `Agent "<id>" was stopped and was not resumed`.

Resumption is strictly user-initiated (`/resume-agent` is registered
`immediate: true` so it runs mid-turn), leaving the engine's guardrail intact
against a model reviving an intentional stop. With no arguments (`/resume-agent`
or `/resume-agent list`), it lists stopped subagents from `$.agent.list()` and
`subagents/*.meta.json`, nesting stopped children under their stopped parents.
An interactive user stop also triggers one undo toast naming the short ID.

Given a target (`/resume-agent <id-prefix|name|last> [--tree] [message]`):

1. **In-place first:** strips `stoppedByUser` from `agent-<id>.meta.json` and
   calls `$.session.send({ to: { agentId } })`. Once out of memory, this
   resumes under the exact same `agentId` with zero copying.
2. **Stream-clone fallback:** if the live process refuses from its in-memory
   guard, the original `meta.json` is restored (exception-safe via `try/finally`),
   `agent-<old>.jsonl` is stream-cloned in raw UTF-8 bytes via `python3`
   (bypassing `$.fs.read`'s 4 MiB cap on large transcripts, keeping lone-surrogate
   JSON escapes intact, and writing atomically via a `.tmp` rename; an in-memory
   fallback handles transcripts under 3.5 MiB when `python3` is absent) to a
   fresh `newId` with `agentId` rewritten and any dangling trailing `tool_use`
   closed, a clean `agent-<newId>.meta.json` is written, `newId` is woken with
   `$.session.send` (cleaning up the clone files if waking fails), and
   `oldId -> newId` is stored per session in `$.store`.
3. **Routing and child subagents:** once resumed, `session.send` rewrites
   subsequent messages addressed to `oldId` (including `[ref]` pins) to
   `newId`, and `agent.report` intercepts reports from surviving children
   targeting `parentAgentId: oldId` (after `next(e)` so report reviews stay
   intact), forwarding them to `newId` and any `copiedTo` recipients before
   returning `{ consumed }`. Stopped descendants present at the moment
   `/resume-agent` runs are snapshotted (with `parentId` normalized through
   aliases so a parent's second life still finds its stopped children):
   `--tree` wakes them eagerly under the parent's resumed ID (sending any custom
   `[message]` to the root only, while children get the default continuation
   prompt), and without `--tree` they revive lazily if the resumed parent
   messages them; any child stopped *after* the parent resumed is never
   auto-revived. Large `subagents/` directories (>32 `.meta.json` files) are
   scanned in a single `python3` pass instead of one `$.fs.read` per file.

Known limits: background OS processes the stopped agent owned (background Bash
shells, Monitors) were killed on stop and cannot be resurrected, so the wake
prompt tells the resumed agent to check or restart them; if a worktree-isolated
agent's directory was deleted on stop, the command and wake prompt warn about
the missing path. Verified live on 2.1.345 (an interactive tmux session: `x`
stopped a haiku subagent mid-sleep, the undo toast appeared, `/resume-agent`
listed it, and `/resume-agent last` cloned and woke it with its prior memory
intact).

## reload (`reload.tsx`)

A plugin update reaches a running session without the person typing
`/reload-plugins` in it. The engine (2.1.302) parses
`installed_plugins.json` once per process, and nothing tells session B that
session A installed a new version: `claude plugin update`, a merging
session's roll, or a new session's marketplace auto-update (once per
process, 0–10 minutes after its first prompt) all leave every other session
on the version it loaded. `/reload-plugins` loads the plugins again, so it is
the one step missing. It does not load them from their records: a plugin its
marketplace carries by path (doperpowers' `./`, eli5's `./eli5`) loads at the
version its manifest in the marketplace clone names, from that version's
cache directory, made from the clone where it is missing (2.1.302:
`NMe({ cacheOnly: false })` → `Yzn`; a record's install path is read only by
the cache-only load at startup), and a record pointed at a copied directory
still loaded `…/eli5/1.0.0`. The record is the signal that a new version
landed: `claude plugin update` and the auto-update both write it, and in the
normal flow it names the version the clone carries. A reload moves every
path-sourced plugin to its clone's version, including one whose record
nobody updated.

In an interactive session the module reads, at start, what the session runs
of each installed plugin the settings enable: the record the engine loads
it from (the first that applies whose directory exists; a user or managed
record applies everywhere, a project or local one at its path or under its
git root), and for doperpowers itself the directory it runs from, which is
exact where the file has moved on. Every 15 s it stats the file; once the
file has been quiet one period after a change (a roll of several plugins
reloads once), it reads it again, and when a plugin the session runs has
another install path there it toasts what changed (`doperpowers 7.186.0 →
7.187.0: reloading plugins once the session is idle`) and calls
`$.command.run({ command: 'reload-plugins' })`, which the engine queues
until the session is idle and runs as a typed command, with no model turn.

The engine keeps such a run's three rows and sends them with the next
request (2.1.302/303): a caveat (`isMeta`) and the command line, both from
the plugin's origin, and the output, a `local_command` notice. With a reload
every time an update lands, that is a caveat, a command line and an output
folded into the person's next prompt each time. No hook can refuse a row the
engine appends (`session.append` refuses only a plugin's own), and the run
raises no `prompt.submit` to drop, so the module's `session.append` hook on
door `command` empties the three instead: the caveat and the command line
known by this plugin's origin, the output as the `local_command` row after
that command line. An emptied row is kept and sent as `(no content)`, which
no screen draws, so the model reads three `(no content)` lines per reload in
place of the run. The output's text reaches the person outside every
request. A reload that says no more than `Reloaded: N plugins · …` is a
toast (`doperpowers: /reload-plugins: Reloaded: …`), which the debug log
keeps too. One that says more (load errors, an unreachable marketplace, an
update not applied) is this plugin's transcript line (`$.ui.log`). A
transcript line is a system row the engine draws through no render hook, so
no view can fold it once drawn and a resume draws it again: the to-human
view once kept the success line out of its report by sending it to the
debug log as it was logged, but a line logged while the full transcript
showed, or one the hook missed, stayed for good (10-21: 39 of 164 reloads
in this machine's sessions). A system row through `$.session.append` would
be drawn only in the transcript view, its level being `info`. This holds when the reload replaces doperpowers itself: the
engine writes the rows once the new module is loaded, and its hook knows
them by origin. A `/reload-plugins` the person types passes whole.
`tests/mods/live-reload-rows-check.py` pins all of it against a real
session (rows, screen, the request the gateway receives), with and without
the hook.

A reload stops no running work: subagents, background shells,
Monitors and the MCP servers of unchanged plugins carry on, and the old
version's cache directory stays marked in use until the process exits. It
does cost the bridge a restart: a reload into a new sminos starts its
module again, which kills the bridge's child and spawns the next, ending
every subscription to the session with `discontinuity`, and the plane's
subscriber subscribes again. Every idle session on the machine reloads
within half a minute of one install, so each `sminos watch` and desk view of
them resubscribes once, briefly.

One reload per state of the file: a plugin whose new version does not load
is not reloaded again until the file changes. Only a change after the
module loaded is acted on, so the module a reload starts never reloads on
its own. A reload the engine refuses (after an Esc, with no input since; a
stop that dropped it) is tried again a minute later; the toast comes once
per state of the file, so a person reading after an Esc sees it once, and
each retry goes to the debug log. A reload that would add or remove a
plugin MCP or LSP server is aborted by the engine, since the next message
would re-read the whole conversation; the module never passes
`--force`, and says so in the transcript instead. The reload waits while an
ask's dialog is up: the module that raised the dialog takes its answer, and a
module the reload started meanwhile would show the ask open still. The ask is
the sminos plugin's, so the mod reads that from the ask's snapshot
(`{ plugin: 'sminos', key: 'ask' }`'s `isDialogUp`), seeded at the session
start and kept by a `state.set` hook on it (nothing written, as where sminos
is not loaded, reads as no dialog), and follows the main turn itself through
`turn.start` and `turn.complete`. Open async questions and undelivered
answers no longer hold it, since the ask mod keeps them across the reload. An uninstall is not acted on, nor a newly
installed plugin; a copy run from outside the plugin cache (`--plugin-dir`)
is not watched, since the engine watches that folder itself.

Nor does the module reload into a plugin whose dependency is missing,
whoever wrote the records (its own fetch, a new session's auto-update, a
person's `claude plugin update`, none of which need install a dependency a
new version names). On the tick a due reload would fire (a marketplace
update moves the clone and writes no record, so it is read then, not when
the file changed), it reads what the reload would load: a plugin its
marketplace carries by path at its clone's manifest (found through
`known_marketplaces.json`), which changes when that version is not the one
the session runs, whether or not its record moved; any other plugin at the
manifest of its record's install. If a changing plugin's dependency chain
reaches a plugin with no user or managed record, the reload waits, and the
install that brings the dependency writes the file, which fires it. A
plugin whose loaded version already lacked a dependency holds nothing: the
reload leaves it as it was. A reload is one act, so one such plugin holds
every change with it, cua's and ptc's too, which is why the hold is told
once per hold as a toast and a transcript line (`A plugin update is not
applied: to-human@doperpowers would load without sminos@doperpowers, which
is not installed. /plugin install sminos@doperpowers installs it, and the
reload follows.`), as well as in the debug log.

The module also fetches what the engine fetches only at a session's start.
For each marketplace `known_marketplaces.json` marks `autoUpdate`, one
session per machine at a time, at most every 5 minutes, checks its plugins.
For a GitHub or git URL source it reads the remote's head with `git ls-remote`
(an entry whose URL or ref begins with `-` is skipped) and compares it with
the marketplace clone's. Where it moved, it runs `claude plugin marketplace
update <name>`. A directory source is read in place: its owner keeps the
folder current, so there is no remote query or marketplace update. Then,
moved or not, it reads `.claude-plugin/marketplace.json` and the manifest at
each plugin's `source` folder. It runs `claude plugin install
<dep> --scope user` for every plugin the enabled plugins' dependency chains
reach that has no user or managed record (a name without `@<marketplace>`
is of the dependent's), whether or not anything is behind, so a dependency
another actor's update left out is installed too. Then it runs `claude
plugin update <key> --scope <record scope>` for each enabled plugin's user
and managed records whose version is not the folder's manifest version.
Project and local records stay untouched. With no manifest version, a git
marketplace's plugin is checked when the head moved; a directory marketplace's
is checked every round, leaving the CLI to decide whether to install. A
plugin whose dependency chain reaches a dependency that did not install is
held back, with a debug line, and the rest go on, so a
dependency that will not install on this machine stops only the plugins
that need it. Each fetch tries the install again. The watch then reloads
every session on the machine, once: before a marketplace's update and each
install and update the fetch marks that it applies a batch
(`fetch.applying`, beside its lock), afresh before the next marketplace's
look once a batch is under way, and clears the mark at its end; a reload
waits while the mark is younger than 3 minutes (one command's 2-minute
limit and a margin), so a
batch whose writes land more than a period apart is not reloaded at each,
and a session that dies applying holds the machine's reloads no longer
than that. A release that moves mods into a new plugin that another comes
to depend on thus lands whole: the new plugin is installed before anything
reloads, and while it is not, nothing reloads into its dependent.
Each session looks once a minute whether the machine's fetch is due:
`~/.claude/autoreload/fetch.stamp` is older than 5 minutes, and the lock
directory beside it (`fetch.lock`, made with `mkdir`) is free. The lock
serializes this module's sessions only, and the engine takes none: it saves
`installed_plugins.json` and `known_marketplaces.json` by read-modify-write,
and refreshes a marketplace by cloning beside its clone and renaming the new
one in (2.1.283 on; earlier engines pulled into the clone). The fetch finds
work mostly just after the remote moved, which is when the person or the
merging session runs its own update, or a new session's auto-update runs.
So the session holding the lock first looks whether either file, a clone's
parent directory or its `.git/FETCH_HEAD` changed within the last minute.
For a directory source it also checks the folder, catalog, git index, HEAD
and HEAD reflog, so an in-place reset after a fetch counts too. If one changed,
another actor is rolling, and the round is skipped without a
stamp, for a later look to try again. That narrows the race without closing
it: an actor that starts after the look still runs beside the fetch. The
stamp is written before the fetch, so a fetch that fails waits out the
period rather than being retried by every session, and a lock left by a
session that died is cleared after 30 minutes. A machine with nothing
new costs one `ls-remote` per git marketplace every 5 minutes, about half a
second each; directory marketplaces read local manifests, and versionless
plugins also run the CLI's update check. It never passes `-y`, so a marketplace whose install command
changed waits for a person.

`DOPERPOWERS_AUTORELOAD=off` (or `0`, `false`) leaves a launch on the
versions it loaded and fetches nothing. Headless runs (`-p`, the SDK, MAWS)
are left out: the engine refuses a plugin's `/reload-plugins` there.

## advisor (`advisor.ts`)

`doperpowers:advisor` (`agents/advisor.md`, Fable at high effort, read-only)
is the agent an Opus or Sonnet loop consults at a key moment, with the
Agent tool: its prompt is the caller's brief. This mod's `agent.spawn` hook,
matched on that type, shapes each consultation; the measurements behind the
design are in `docs/doperpowers/specs/2026-12-13-advisor-design.md`.

- **Only Opus and Sonnet callers.** `agent.offer` carries no loop or model
  (2.1.346), so the type cannot be kept out of a Fable or astra loop's
  listing; the spawn carries `parentModel`, and a caller on any other model
  is refused there with its model named. The listing's description says who
  it is for.
- **The caller waits, on Fable.** The spawn is rewritten to
  `background: false`, so the advice returns as the Agent call's result, and
  to `model: 'fable'`: the Agent tool's `model` parameter outranks the
  definition's, so a caller naming another model would otherwise get it.
- **Copies of the transcript.** The prompt ends with the paths of text
  copies, rendered from `$.session.messages()` (the newest 4096 messages):
  the caller's own and, when the caller is a subagent, the main
  conversation's, where your human partner's own words are. User rows
  also carry what the engine delivers in that role (a compaction summary, an
  agent's report, a notification, another session's message); the prompt and
  the definition tell the advisor so, and that only the human's own words are
  the ground truth of intent. They are written
  under `$TMPDIR/doperpowers-advisor/<session>/`, one file per loop,
  rewritten at each consultation; user rows lose the harness's reminders,
  tool calls and results are clipped, and a copy past 3.5 MB of UTF-8 loses
  its oldest part, cut on a character boundary (`$.fs.write` refuses 4 MiB,
  and CJK text is three bytes a character). Each copy is written on its own:
  one that cannot be (a subagent's transcript the engine will not read, a
  refused write) is named in the prompt with why, beside the other's path,
  and the advisor still runs.
- A follow-up by SendMessage resumes the same advisor (`resume`) and passes
  untouched.

Known limits: a Fable or astra loop still sees the type in its listing and
learns it is not for it only when it calls; the copies are left for the
system's temporary-file sweep.

## secrets

`/secret KEY` moved to the `cua` plugin (SSFSKIM/cua, `hooks/mods/`) on
2026-10-07, so it is registered once, by the plugin that owns its store,
`~/.config/claude-secrets/KEY` (unchanged). The guard that keeps secrets out
of what the model reads and what the transcript keeps is the devcloud
plugin's (`devcloud/hooks/mods/secrets.tsx`, described in
`devcloud/README.md`), a separate plugin a person opts into.

## Developing

```
claude --plugin-dir . --debug                        # the repo as the plugin, hot reload on save
claude plugin validate .claude-plugin/plugin.json    # what the module hooks and calls
tests/mods/run-mods-tests.sh                         # the mods' tests
tests/claude-code/test-to-human-stream-hook.sh       # the streaming hook's tests
tests/mods/typecheck.sh                              # every plugin's mods and tests, typechecked
```

Typechecking reads the declarations the engine lays in the plugin's
`.claude-plugin/types/` (gitignored) as a session loads it from a folder it
watches, `claude --plugin-dir`; `tests/mods/typecheck.sh --lay` has the
installed engine lay every plugin's headless in a throwaway HOME, as the
`mods-types` gate does.
Their MCP tools are those connected at that load, so a mod's own registered
tool is known once a session has loaded the plugin.

A tree the engine refuses draws the engine's own component instead and the
reason is in the debug log under `ui.render (<Component>)`.
