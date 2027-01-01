# mods

Function hooks of the sminos plugin: one module (`register.tsx`, named by
`hooks/hooks.json` under `modules`) that registers the bridge, the backtick guard, the sminos tools (`tools.tsx`), the
sheet's band, the tasks' band, the threads' band, the ask's band, the question sheet, the tasks' and threads' reads, the ask, the address and the name, in that order. The engine loads it only where
`CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1` is set and ignores it elsewhere; the
shell hooks beside this folder (`smns-record.sh`, `smns-guide.sh`) run
everywhere. A session's move has its hooks around the bridge's: those that hold what comes in before it, those that hold calls just inside it.

Across plugins, the order is the owner's settings': `prependPlugins` in
`~/.claude/settings.json` names `to-human@doperpowers`, `sminos@doperpowers`
and `doperpowers@doperpowers`, which seats this module outside doperpowers'
and outside every user-tier plugin's, devcloud's secrets guard and cua's
among them, so the bridge sees a call's input with its handles and its
result scrubbed. The plugin declares no dependency: the engine's only
dependency rule puts a dependent outside its dependency and pushes the
depended-upon behind every plugin nobody depends on, so no declaration
gives a standalone plugin the outer place (the design's §4,
`docs/doperpowers/specs/2026-10-19-sminos-plugin-design.md`).

What other plugins read of this one is its contract, `types/sminos.d.ts`:
the ask's snapshot in `$.state` (`{ plugin: 'sminos', key: 'ask' }`), which
doperpowers' appeal and reload read and observe.

## ask (`ask.tsx`)

Where a session's start chose today's tool (the sheet's start choice,
below), the model asks the human through one tool, `mcp__sminos__AskUserQuestion`:
the built-in AskUserQuestion's questions plus `async`, which is true unless
the call says false (the built-in's `metadata`, an analytics field, is no
parameter of it: a call that passes it is refused as one with any other
unknown key is). A blocking ask (`async` false) is AskUserQuestion: Claude
Code's own dialog opens at once,
with the tab bar across the questions, notes with `n`, "Type
something", "Chat about this" and the review page, and the call returns the
engine's own answer text, byte for byte what the built-in returns for the same
answers. The built-in is withdrawn while the tool exists: it waits behind tool
search, its name alone in the model's view, and a call of it is refused with a
sentence naming the new tool. An async ask (`async` true or absent) returns at once and
the model works on; the questions wait in the transcript behind an `[ answer ]`
button, and pressing it opens the same dialog.

The tool offers option previews when the built-in describes its preview
feature. For a call from an older prompt or a pending ask opened on another
surface, a dialog without previews shows the comparison in the option's
description instead. Multi-select questions always use that inline form.

A plugin cannot call AskUserQuestion; it reaches the dialog through
`$.ui.ask`, which takes one question and raises an AskUserQuestion call that
every hook of the plugin but the calling one sees. The tool's hook raises it
with the first question and a token unique in the session as the header; the
mod's own `tool.call` hook on AskUserQuestion claims the call whose one header
is a pending token, only when the dispatch's origin is this plugin (an origin
the host sets and no plugin can write), and widens it to the whole question
set before the engine draws it. What that call's `next` resolves (the answer
text, or the refusal) is the tool's outcome. A guard beneath (devcloud's or
cua's secrets guard, once its scrub changed the record) can return its own
result, which carries no text: the mod then words the record's answers,
previews and notes as the engine would, or, with no record it can word (none,
or an AFK or follow-up one), tells the model the answer arrived without its
text and to ask again. A "Chat about this" such a guard turned into a deny is
still read as one. Every other AskUserQuestion call
from the model, or a stray one from this plugin, is refused; another plugin's
own `$.ui.ask` passes.

The tool's description is the built-in's own, as the engine computes it for
its `tool.describe` while the session starts, less its "Plan mode note:"
paragraph (through the next blank line; a text without one is left as it
is); what `async` does is the parameter's own description, which says when to
set it false. `$.tool.list()` gives only a tool's first 300 characters, which
stand in should the built-in not have been described yet. The tool is
registered at `session.start` of an interactive session and kept inline with a
`tool.describe` answer of `isDeferred: false`; the built-in's `tool.describe`
answers `isDeferred: true` with the withdrawal sentence, from the moment such
a session starts (the engine describes the built-in then, and caches the
answer for the session), and the built-in is put back should the tool fail to
register. A headless session gets neither, and neither does a MAWS launch
(`MAWS_NATIVE_TO_HUMAN` set), whatever its kind: MAWS offers its own ask tool,
`mcp__maws__ask`, and withholds the built-in on its launch line.

Every ask is validated before any dialog against the built-in's rules (1–4
questions, 2–4 options, the required strings, unique question texts and option
labels; never the header length, which the built-in does not check), and a
broken one gets the error the built-in's own validation would print, steer
for a lone option included; the engine does not check a plugin tool's input
against its schema, so this is the error the model reads. A subagent's call is
refused (subagents never have the built-in), and the agent definitions under
`agents/` withhold the tool.

Declining a blocking ask ends the model's turn, as declining the built-in's
does. Esc, Cancel on the review page, or Enter on an empty "Type something"
returns the engine's refusal as the call's error result; the rest of the turn's
model calls (one queued behind the ask in its batch, a second ask) are refused
before they run with `Not run: the human declined the question asked in this
turn.`, and the turn's next model request is not sent: a `turn.step` hook
aborts the turn there (`$.turn.abort`), which records nothing and draws
nothing beyond the call's row. "Chat about this" returns its refusal, with
what the human answered so far, and the turn goes on. The next turn starts
clear.

Pictures pasted into "Type something" reach the model as images. The engine
writes each paste into the session's pasted-image store
(`<temp root>/<project slug>/<session id>/images/<n>.png`, the folder prompt
pastes use) and marks the answer `(Image attached)`; the mod lists that
folder before and after the dialog. The store keeps a paste the human then
removed in the dialog, so the files alone do not say what was kept: the
engine's marks do, at least one picture per marked answer. When the marked
answers account for every new file, all were kept, and the tool returns the
engine's text block followed by one base64 image block per file, in number
order; when they do not (a picture removed, or two kept in one answer), which
were kept is unknown and none is sent, with a debug-log line. "Chat about
this" keeps its refusal, which is text, and appends one `[Image source:
<path>]` line per kept picture (the file's real path) for the model to Read.
The temp root is `claude-<uid>` under `CLAUDE_CODE_TMPDIR` or `/tmp`, found
as the one such folder this process can read; the slug and session id come
from the classic `SessionStart` payload.

Every call of the tool draws in the transcript as the engine draws the
built-in's: nothing while a blocking dialog is up, `⏺ User answered Claude's
questions:` with one `· <question> → <answer>` row per answer once answered,
`⏺ User declined to answer questions` with each question and its options once
refused. (The engine's own row is out of reach: a `ToolUse` rewrite to the
built-in's name draws a generic `AskUserQuestion(…)` line, and a `ToolResult`
rewrite of the tool draws nothing; so the mod draws the same lines itself,
reading the answers back from the engine's result text.) An open async ask,
which the built-in never has, draws `⏺ Claude asked (answer when ready):`, one
`· <header> — <question>` row per question and `[ answer ]`; once answered it
draws the answers, with `not delivered yet` under them until the answer has
reached the model. Above the prompt, while any ask is open, `2 open questions ·
[ answer ] [ dismiss ]` acts on the oldest, since the ask's own row scrolls
away while the model works. That line is registered before the to-human view, whose band
draws without passing on, so it draws above it; the rows are registered after
the view, which keeps a question in the report.

`[ dismiss ]`, beside every open ask's `[ answer ]`, closes a question gone
stale without a dialog: the row draws `⏺ User dismissed Claude's questions:`,
and the model is told, in the delivery's form, that no answer will come
(`DISMISSED`). That delivery is quiet: it wakes no idle session and never
makes a turn's end submit a prompt, but rides the next route another opens
(the model's next result, the human's next prompt, or a prompt an answer
submits). Nothing for an ask whose dialog is up. The bridge settles the
question withdrawn by `terminal` (by the client, for a dismissal from outside,
below), and a resumed session reads the dismissal
back from the delivery as it reads an answer.

Answering an async ask runs the blocking path from the press: the dialog is
raised inside the `ui.press` dispatch, as `$.ui.ask` requires, and queues
behind any dialog already up. Esc there means "not now": nothing is delivered
and the ask stays open. An answer, or "Chat about this" (its refusal text, the
human asking to talk the questions over), closes the ask and is delivered as
`The human responded to your async AskUserQuestion (call <id>): <the text the
blocking call would have returned>`, with one `[Image source: <path>]` line per
kept picture, since no route carries image bytes. While the session is idle it
goes as a prompt of the plugin's at once (`$.prompt.submit`), which the model
reads framed as the plugin's message. While a main-conversation turn runs it is
held, and every held answer goes out together, once, by the first of: the
result of the model's next call in the main loop (as `context`, which the model
reads right after the result; never a plugin's own call, whose context the
model never reads, nor a deny, nor a call the human's interrupt cut, whose
context the engine drops); the turn's end when the model answered (one prompt
carrying them all). A turn the human stopped (an interrupt, or a declined
blocking ask, which ends the turn with reason `aborted`) or that an error ended
keeps them: they ride with the human's next prompt as context, so a stop is not
undone by a prompt the mod submits. Each route takes the held answers in one
step; one that fails (a submission dropped or refused, the human's prompt
dropped beneath) puts them back ahead of any answered meanwhile, toasts why, and
leaves the next route to try.

The person is told of each ask as the model asks it: the tool's hook raises
`$.ui.notify` with the first question (`(+N more)` when the ask carries
more), a blocking ask's as its dialog is raised, an async ask's as it opens,
and their `Notification` hooks read it as `plugin_notification` before their
notification channel writes. No settings hook hears the model's call itself,
which the tool answers. The dialog the mod raises (a blocking ask's, or the
one a press opens) reaches the PreToolUse and PermissionRequest hooks with
`metadata.source` `sminos-ask` (`DIALOG_SOURCE`), so a hook that announces a
question's dialog can pass over one already announced, or opened by the
person's own press; and while it stands, the engine's reminder that a dialog
has waited (`permission_prompt`, in the generic words it gives an
AskUserQuestion dialog, `DIALOG_REMINDER`) is kept from the `Notification`
hooks beneath (`classic.Notification`), though the channel still writes. A
tool's permission dialog shares those words, so one queued beside the ask's
dialog loses its reminder to the hooks too (the ask has said the session
waits, and the PermissionRequest hooks still hear that dialog); a reminder
that names what waits (network access, a plan) passes. Live
check `tests/mods/live-ask-notify-check.py` (`--from main` runs it against
the code before).

An async ask can also be answered from outside the terminal (`sminos answer`,
later the web): the bridge hands the answers to `answerAsync`, which refuses
one already answered or whose dialog is up, and otherwise delivers them by the
same routes as a press's. It can be dismissed from outside too: the bridge
hands a client's dismissal to `dismissAsync`, which makes the `[ dismiss ]`
press's own dismissal (the same row, the same quiet delivery, nothing counted
as an answer), tells the observer who dismissed it, and refuses, saying why,
where the press does nothing: an ask already answered or dismissed, or whose
dialog is up.

A resumed session rebuilds its async asks from the transcript (the classic
`SessionStart` payload's path). Without a rewind every row of the file is
the conversation. Once the human rewound (the engine records it), only the
conversation the engine resumes counts, rebuilt as the engine rebuilds it:
back from its leaf parent by parent, across a compaction by the boundary's
logical parent, with the rows the engine restores beside that chain (the
results of a response's earlier calls, parented to their own call, and the
attachments under them); a branch the human rewound past, which stays in the
file, is left out. Every call of the tool with `async` not false whose
result is the async one and whose input is valid (a `metadata` it carries,
taken until the tool dropped it, aside) is an ask. The result is what tells
an async call from a blocking one: a call written before `async` defaulted to
true carries no key whether it blocked or not, and a blocking call's result
is the engine's answer or its refusal. An ask reads answered
when a row the model read names its call in a delivery (a context attachment,
a prompt the plugin submitted, known by the engine's framing; never the
human's own prompt quoting one), else open. A transcript over the 4 MiB a
read takes is searched for the stored forms resume reads, by one `perl` pass
(macOS's `grep` slows with each pattern: 7 s against 0.3 s on a transcript of
144 MiB), or by `grep` where perl does not start; a search that fails, or
whose output is cut at the same 4 MiB, rebuilds nothing, with a debug-log
line. `/clear` forgets the asks; a compaction keeps them.

A copy of a session (`--fork-session`, a `--bg --resume` while another
process holds the session, `/branch`; the payload's source `fork`) starts
under an id of its own, its transcript unwritten until its first row, and
nothing a module reaches names the session it copied. Its asks are rebuilt
from the conversation the engine holds: the calls and their results from
`$.session.messages()`, and an answer given as a tool result's context, which
is no row there, from the model's form (`{ as: "api" }`), inside that result.
That conversation starts at the last compaction, and each form keeps its
newest 4096 messages, so an ask from before either is not rebuilt in the copy;
the original keeps it. `/branch` writes the copy's transcript whole before the
session starts, and that file is read as a resumed session's is.

Known limits: a tool already running in parallel with the ask when the human
declines it finishes, where the built-in's abort would cut it; the refusal
reaches the model inside `<tool_use_error>`, the form every hook refusal takes,
where the built-in's is bare text; an image sits inside the tool result, where
the built-in puts it beside it, which reads the same to the model; a store that
cannot be placed leaves the answer text only, with a debug-log line; two
pictures kept in one answer, or a picture on a multi-select question (whose
answer the engine does not mark), are not sent; a reload of the plugin
takes up the asks, the undelivered answers and the store from `$.state`, and
an answer on its way to the model at the reload is held again, so it may
reach the model twice but is never lost; an answer held when the session
ends is lost with the process, and its ask reads open on resume (a dismissal
too, which is held until another route opens: dismissed in an idle session
that then ends, the question is open again on resume, and raised again to
the bridge's clients); an async picture reaches the model as a path it has to Read,
and the store is the engine's temp directory, cleaned with old sessions, so a
path delivered long after can be gone; the row reads its answers back from the
engine's text, so a question text that also appears inside an earlier answer
can misplace a row; the lines a search of a transcript over 4 MiB finds carry
no ancestry, so there a branch the human rewound past counts as the
conversation (its asks come back, its deliveries close theirs); and a rewind
inside a running session raises no event a hook sees, so the asks of the
branch it left stay in the row's and the band's view until the session is
resumed.

## sheet (`sheet.tsx`, `sheet-model.tsx`)

The question sheet is the tool's second form. Under it,
`mcp__sminos__AskUserQuestion` puts up to twenty questions on the session's
sheet in one call (the sheet holds up to 500 open) and returns at once; the
agent later revises or withdraws what it asked; the human answers any of
them, in any order, on a surface, and the answers reach the agent as one
message. Design: MAWS's
composite `docs/doperpowers/specs/2026-11-23-question-sheet-design.md`,
child C2; plan `docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md`,
whose I1 to I13 this section names. What another repository reads (the
record's files, the inbox line, the reader's model, the envelope, the
result's first line) is the published set, `types/sheet/`, frozen: a change
is a ruling of the composite's writer and a new manifest `version`.

**The setting and the start choice.** At its first `session.start` a
process chooses how the session asks, and keeps the choice in `$.state`
(`{plugin: 'sminos', key: 'sheet'}`, `SheetKept` in `types/sminos.d.ts`), so
a reload, a `/clear` and a `/branch` keep it. A `/resume` typed in a running terminal
brings another session, whose questions may be in the other tool: the engine
raises no `session.start` for it, so the choice is made again at its
SessionStart, by the same order below the kept choice, and the process switches in place (`chooseAgain`: the tool registered
again under the other schema, the ask yielding or serving again). In order: a kept choice; a kept `ask`
snapshot and no kept choice (a module before this one served the ask) is
today's tool; `SMNS_INTERNAL` is none; `MAWS_QUESTION_SHEET` of `2:` and this
session's id is the sheet with MAWS as runner (the launch contract MAWS's
C5 sets on the launches it gives the sheet; 2 is the delivery's form,
`MAWS_FORM`: the tool delivers and MAWS rings; any other value, another
session's id as a `claude -p` started inside one inherits it, another form,
or the bare id of no form, is ignored with a debug line saying which);
`MAWS_NATIVE_TO_HUMAN` is
none; a session that is not interactive is none; a session that is a
predecessor of its record (another session keeps it, or the conversation
moved on) or whose place on it could not be read is today's tool (none under
MAWS's proof without a terminal), with the reason in the debug line; a fork
or a resume whose transcript lies beside another record's keeper's asks the
probe for a move (`--move`, a fork waiting up to 3 s for the row) and is the
sheet where adoption is due; a record that holds an
open question, a pending outcome or a queued
line is the sheet (by whichever probe answered, the one after the setting
too); under MAWS's proof a resume beside another record's keeper's looks for a move too, once,
and adopts as a terminal's does (a fork MAWS starts is a copy and looks for none); then
`SMINOS_QUESTION_SHEET` (on for `1`, `true`, `on`, `yes`, off for `0`,
`false`, `off`, `no`, in any case; unset, or any other word, is on,
`SHEET_DEFAULT`) with a
surface alive that suits is the sheet, but for a background worker that
starts as a fork with no move found and whose conversation holds an open ask of today's tool
(or could not be read for one): it may be a move's successor whose
predecessor asked there, and since a fork's record never imports, today's tool keeps
the question, which a later start under the sheet moves onto it
(`heldByToday`; a terminal's `--fork-session` takes the sheet); anything else is today's
tool. A surface is a registration under `$SMINOS_HOME/sheet/surfaces/`
(MAWS's daemon writes `mawsd.json`, version 1 and `local`; its endpoint
writes `mawsd-cards.json`, version 2: the machine's cards address in the
phone's web app and the projects it relays; `tests/sheet_surface.py` is a
stand-in of either), alive while its heartbeat is at most 30 s old and its
pid runs. A version-1 registration suits a session not under
`SSH_CONNECTION`; a version-2 one, under `SSH_CONNECTION` or not, only one
it reaches: the session is not private and its project's id is one it
names, as `sminos sheet probe --cwd <dir> [--launch <id>]` reads them
(`reach_facts` in `sminos_sheet.py`, read only when a version-2
registration is the next candidate; what cannot be read is today's tool);
a `local` one is taken before a `remote` one. The choice and its
reason are a debug line (`sheet: sheet (terminal): the surface standin is
alive and suits`; under SSH, `sheet: today: no remote surface is alive`,
`... this session's project or privacy could not be read`, `... this
session is private` or `... no alive remote surface names this session's
project`). The line above the prompt judges a version-2 registration by
the facts the latest probe or step gave, kept in the module. Under the sheet the ask yields (`yieldAsk`: no tool, no
band, nothing held; it still draws its own stored calls), the tool is
registered under C1's description (`tests/output-styles/question-sheet/description-v5.md`,
word for word, `DESCRIPTION`) and the published input schema with C1's
field descriptions, and the built-in is withdrawn (`Withdrawn in this
session: ask through mcp__sminos__AskUserQuestion, …`). Otherwise the
sheet's hooks pass everything on and the ask is as above.

**A call in the other form.** The engine offers a resumed conversation the
tool as it recorded it, its schema included, not as it stands registered
(measured on 2.1.355), and it does not check a call against the registered
schema. So a session begun on today's tool, whether it had asked or not, and resumed under
the sheet may go on calling with `questions`, and one that goes the other
way with `ask`. Whichever tool serves answers a whole call of the other's
form as the same questions in its own (`fromToday` and `fromSheet` in
`sheet-model.tsx`), told apart by the call's fields alone; a call with
fields of both (an `id` on a question of today's form too), or whole in neither form, is refused in the words of the
one that serves. On the sheet, each question is an entry; a text past its
field's bound, and a preview of a multi-select question, go into the
entry's `context`; the result is the sheet's own and then a line saying
where the questions went, that the call returned at once (one with `async`
false reads that it did not wait) and what had no place. Under today's
tool, the new questions are one async ask: `context` and the references'
paths stand above the question in its text, the recommended option's label
ends in ` (Recommended)`; the result is an async ask's and then lines
naming what it could not do: a question without two to four options, one
past four in a call, an HTML preview, a revise and a withdrawal (a call
with nothing to ask reads `Nothing asked.`). The conversation keeps the
call as the model made it, so a reader takes who answered from the result,
not from the input's form: the rows, the ask's rebuild from a transcript
(`asksIn`), the project log and the manager's window do.

**A call.** The input is `{ask, withdraw}`, at least one of them
non-empty and an id at most once across both: `ask` takes 1 to 20 entries (a
question; a header; up to twelve options of a label, a description, a
preview (Markdown; one HTML document where `previewFormat` is `html`,
which the record keeps and `sminos sheet show` marks) and `recommended`;
`multiSelect`; `context`; up to eight
`references` of a path and an optional `[first, last]` line range), an
entry with `id` revising that open question, and the ids to withdraw. The
mod validates the whole call (more than twenty entries, a broken bound, an
empty call or a repeated id: the whole call is refused, as the engine's
error in the words today's tool uses), then each entry alone (unique labels, a preview only on a
single-select question, a `previewFormat` only with a preview, `multiSelect` only with options, lines in
order, a Markdown preview at most 8,000 characters where the schema holds an HTML one to 20,000: an
entry that breaks one is refused alone and the rest apply). Each reference
is read through the engine as the agent's own Read would be
(`$.tool.check`, then on `allow` a `$.tool.call` of Read), so the
permission rules and the other plugins' guards apply, a guard's scrubbing
included; a refused or failed read refuses its entry. A text or an image
is placed by the engine's permission decision alone (the check's `ask`
is refused, as for a path outside the session's working directories); the
folder confinement below is a video's. A recording (MP4,
MOV or WebM, at most 64 MB), which Read itself refuses by its name as a
file it cannot read, is kept whole instead (C9's Track V; plan
`docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md`, V1 to V3,
V18, §S3): only on an engine build the probe proved (`VIDEO_ROUTE_BUILDS`
in `sheet-model.tsx`, 2.1.337, 2.1.346, 2.1.355, 2.1.357 and 2.1.358; on any other a recording is
refused until the probe is run on it and a release names it); only where the sheet's
own `tool.call` hook on Read shows the refusal to be the built-in Read's
own, of the path asked (`readsOwnRefusal`: every Read the sheet raises
goes one at a time, so the dispatch that hook sees is that Read's); for a
with no line range; only inside the folder the session was launched in
or a directory its settings add, resolved (the check's `allow` is the
session's permission, not a place; a path, a launch folder or a directory
with no absolute resolved path counts as none; a directory added while
the session runs is refused); and for a link, judged by that place first,
then only where its resolved path is under a recording's name (`.mp4`,
`.mov` or `.webm`, as Read refuses them) and gets the check's `allow` and
Read's own refusal too, so the route raises no Read that could succeed
unless another plugin's link redirects it, as such a link can any Read.
The staging names it by its resolved path and Read's words for the path
asked, and the step copies it into the record's `videos/` and
judges its bytes (`sminos_sheet.py`'s docstring); that step is given
60 s. A settings PreToolUse hook on Read guards no video: the engine runs
it for no Read it refuses by the name, the limit the owner accepted on
2026-12-06 (TECH-DEBT row 78). A guard that scrubs secrets out of
what Read returns has no say over a video either: it scrubs text, and a
recording carries none. The call is staged
under `$SMINOS_HOME/sheet/.staging/<session>/<call id>/` and ordered as one
`sminos sheet step`, whose answer is the model's result. Its first line is
`Added q1, q2.`, `Revised q2 (revision 2).`, `Withdrew q3.` (in that
order; when anything in the call was refused, each added or revised id
carries its entry, `q4 (entry 3)`, `q2 (entry 1, revision 2)`, and a
withdrawn id stays bare: `grammar/result.md` in the set), `Nothing done.`,
or `Outcome not known yet.`; a `Not done:` line names each refusal,
and a last line says when no surface can show the questions now. A step
that gives no answer is settled up to three times; if none answers, the
model reads `Outcome not known yet.` and a notice later says what the call
did. A subagent asks on the same sheet, as its asker: only the asker
revises a question, and the asker or the main conversation withdraws it.
A call that adds raises `$.ui.notify` with its first question.

**The record.** One directory a session, `$SMINOS_HOME/sheet/<session>/`
(`state.json`, `inbox.jsonl`, `press.jsonl` for a press's lines (C10),
`refs/` for captured bodies, `videos/` for the recordings open questions
name, `uploads/`, `texts/`, `closed/<id>.json` for each question whole as it
stood when it closed, with its answer (C11)), its lock beside it;
written only by the command (the plan's K1: a hook can neither lock nor
replace a file) and read by every surface. The mod holds no copy of the
sheet: it orders steps and keeps the last view one answered, adopted in the
record's order (`seq`). A surface appends lines to the inbox, or to the
press file, through the door (`sminos sheet put`), which tells the session's
bridge (its `sheet` op); a drain applies them: at each start, at the
bridge's nudge, when the bridge's child says hello, at a subagent's stop,
and when a check finds the inbox or the press file
grown (one `$.fs.stat` of each at every tool call, prompt and turn's end the mod
sees, and on a 5 s timer). The record outlives the process: a stopped
session's sheet is read and answered, and what was accepted leaves at its
resume. A `/clear` removes the record it leaves (at `session.end`, again at
the new session's start, and by the daemon's sweep, which a `/clear`'s note
permits but does not guarantee). The mod's removals name the record as it
was witnessed at the clear (`sminos sheet witness`, its identity kept for
every retry) and this process (`--clearing`, its engine's pid): under the
record's lock the command removes that record only, not once it has been
started since (a resume, even one that has stopped again), and not while a
process other than this one runs the session (a resume elsewhere); with neither
known, or either check not answered, the record stays. The daemon's sweep removes a stopped
session's record only once its `state.json` has been unchanged for an hour
and the transcript's own path is confirmed missing, checked again under the
record's lock: any doubt keeps the record.
A spare is a session the engine's background host starts ahead of time so a
later task starts fast; the host kills it if no task comes. The engine marks
it in the environment (`CLAUDE_CODE_SESSION_KIND` `bg` and `CLAUDE_BG_SOURCE`
`spare`, measured on 2.1.335). A spare makes its choice like any session but
orders no start, so it has no record until its first prompt or main turn
uses it. A spare killed unused leaves nothing behind (doperpowers#710). A
move's worker is not a spare (its source is `slash`) and starts at once.
The command's side is in `skills/sminos/scripts/sminos_sheet.py`'s docstrings.

**Delivery** (I9). Each view holds the envelope ready for each recipient:
`[sheet v1] The human answered questions on your sheet.`, a line an answer
(its id, the question, the picked labels, the human's text, `[Image source:
<path>]` for each picture), and a `<sheet-delivery>` block
the readers read. In a terminal session the main conversation's envelope
goes by the first route that opens: as this plugin's prompt when no main
turn runs and it holds an answer (handed to the engine from a
`$.clock.after(0)` hop, never inside a dispatch; a prompt that enters first
takes it instead); as context on the result of the model's next main-loop
call that returned (not a denied or aborted one, nor a plugin's own call);
or as context on the next prompt that enters (not a slash command). An
answer owed across a stop (marked with its times) starts a turn too.
For a terminal with a record, if the probe gives no answer twice, the
mod checks the keeper, transcript and held work on disk before choosing
the older question tool. A dismissal goes by none:
the step closes the question and the agent is not told, so it learns of one
where it revises or withdraws the question (`q3 is not open (dismissed at
…)`). One that a sminos before 1.140.0 left pending in a record is still
delivered, once: `Dismissed: …` after an envelope's answers, or an envelope of
its own, by a route that opens for something else. A large Send leaves in
envelopes of at most 60,000 UTF-16 units and 200 keys, a long text carried
by its head and its file, each but the last saying `More follows.`. A
running subagent's answer goes to it by `$.session.send`, opening with a
line that says it comes from the human; one that ended, or a send not
delivered, goes to the main conversation naming the asker. A send the
engine accepts only queues it (the engine can cut the agent's request
before it reads it, as at ←), so the outcome is marked sent to that agent
(a `sent` step), is never sent to it again (what a reload must take up is
kept as prepared, and the write acknowledged, before the send, then as
accepted on the engine's receipt; unkept, nothing is sent and the answer
goes to the main conversation; a reload searches for a prepared one once
and gives it to the main conversation if that finds nothing), and lands only when
the agent's own transcript, searched from that send on for the send's own
row (`sentSearchArgs`), holds it: looked for a second after the agent's
turn ends or it stops, and when a row of the agent's names the key. An
agent the engine no longer lists running, at a read and again at one a
second or more after it (the engine lists an agent not running before it
hands it a message queued meanwhile), gets no message later, nor does
one whose request it cut while the key waited (the cut is kept with the
key, and the agent's stop too, across a reload; the agent is handed
nothing more until a turn of its own starts): what the search did not
find, a failed search's too,
goes to the main conversation. An envelope
lands when the `session.append` hook finds its block in a row of the
routes' kinds as stored (a `landed` step); one a turn ended without is
looked for in the conversation at the end of the turn it belongs to, and
what is not found is ready again. A start reconciles what an earlier
process may have delivered without recording it: for the keys pending
before the start's drain, it searches the transcript for blocks that landed
(`landedSearchArgs`) and lands those it finds; the rest go again, owed
across a stop. It returns the start's context as the SessionStart's
`additionalContext`: after a
resume or a compaction, the open questions with their options and what is
not yet delivered; in a fork, that its sheet starts empty; then `New ids
continue from q<n>.`. Where the SessionStart came before the choice was
made, or the step (a start's or a compaction's) gave it no context in time,
the context goes instead on the next result or prompt route, once. When the floor can be read (the highest
id the conversation holds, read by `floorSearchArgs`'s perl pass over a
transcript past 4 MiB), a fork's or a lost record's first id is past it. A subagent that stops with questions open is
named to the main conversation once, on the next route.

**A MAWS-run session** (runner `maws`; MAWS's question-sheet C5, F8, F33,
F34). The tool delivers there as in a terminal session by every route but
the idle one: the result and prompt routes carry the main conversation's
envelope, the notices and a context, a route's row lands its keys, a start
searches the transcript, and a running subagent's answer goes by a send.
It submits no prompt of its own (a plugin's prompt carries no context of
its own, and a Stop in MAWS does not withdraw it). When the session is idle
and an answer is owed, MAWS writes its ring instead: a prompt of the
composer's whose whole text is `The human answered questions on your
sheet.` and one U+2060 WORD JOINER, its mark (`RING`, compared exactly and
nothing normalised: the engine trims a message's text blocks, so the mark
is on the ring and a person, who types none, is never taken for one). The
prompt hook fills a ring with the ready envelope when
that envelope's own block names an answer (`ringHasAnswer`), and otherwise
drops it with `nothing is ready on the sheet` (`RING_DROP`, which MAWS reads)
before taking anything or ordering a step, so a notice or a context that waits still waits; it
awaits nothing first, the engine giving a prompt's hooks ten seconds in all.
The plain sentence, without the mark, in any form and beside any block, the
marked one under another origin or in a terminal session, and any text one
character off are a prompt like any other. The step packs that
conversation's envelope with the batches that hold an answer first (in a
cut batch its answers first), so a ring finds an answer while one is
pending. Each ring's fate is a debug line (`sheet: a ring is filled: …`,
`sheet: a ring is dropped: …`). A marked ring that comes while a reload's
`session.start` has not yet restored the choice is known by its mark and
dropped. In both runners a main turn that ends aborted (a Stop) sets
`stoppedAt` in the kept choice, at once, from the mod's clock (not when a
later main turn had already begun, running still or ended: a message
preempted it), and lets go an idle reservation not yet handed to the
engine, so the next delivery reserves from the view as it then is; a reload of the
same session takes it up, a fork and a `/clear` start without it, and the
next main turn's start clears it, whatever began that turn (the person's
prompt, the mod's own idle prompt, a scheduled prompt, a task notification),
never a prompt's admission: a prompt folded into the running turn, a prompt
dropped beneath and a slash command start no turn and clear nothing, and a
Stop of the idle prompt's own turn is set after that turn's start, so its
submit's late acknowledgement cannot clear it. A main turn that starts while
a reload restores the choice keeps the Stop from being taken up. While it is set the idle route opens only when the
view's `mainAcceptedAt`, the latest time the step accepted an answer still
owed to the main conversation, is later than it (the same millisecond is
held); that envelope carries everything as ever. The step reads its clock
once it holds the record's lock, so an answer it accepts after waiting on
the lock is stamped after a Stop taken in the wait.
A reroute or a `landed` retry changes no answer's time and
opens nothing. A ring orders no step.

**A moved conversation** (MAWS's composite §3, child C8; plan
`docs/doperpowers/plans/2026-12-02-question-sheet-c8-moved-conversation.md`).
When ← or `/background` moves a conversation to a new session, the record
moves with it: the start of a fork or a resume asks the step for the move,
which adopts the predecessor's record (`effects.start.adopted`), and the mod
works on under that record, naming it and its keeper generation in every
later step so a view of another record is never taken. What was held at the
move is the seam (`effects.seam`): the landing search, stopped at the row that
moved the conversation (`--end`), lands the keys delivered before it and
clears the rest to be owed here, once retried after 30 s when it could not
run. A fork whose row was not yet written keeps probing (3 s, then 5, 15
and 60 s, and after each call that settles; so does a resume MAWS runs whose
one look found a move it could not settle) and, once the move is due, adopts
by a start ordered again or falls back (`sminos sheet fallback`: the
predecessor's questions withdrawn, its owed outcomes marked not delivered),
a choice of today's tool writing `sheet/.today/<session>` first. The
predecessor, refused by the step (`not-keeper`, `fell-back`) or no longer
bound, is fenced: it drains and hands over nothing, and its tool answers
that the sheet is kept by the session that continues it.

**The terminal's drawing** (§8.3 of the composite). `registerSheetBand`,
registered outside the ask's band, draws one line above the to-human band in
a terminal session whose start has answered, while it has open questions or
answers owed across a stop, and not while a survey holds the band: `3
open questions · <surface url>/s/<session> · 2 answers awaiting delivery`, or `the page is unreachable: sminos sheet show <first 8>` when
no surface suits. Between steps it refreshes the link from the
registrations' heartbeats alone (every third tick); a step's view is the
full rule. A call of the sheet's form draws, in every session, what it did
(`Asked 2 questions, withdrew q4`; `Asking 2 questions…` while it runs) in
place of its raw input, and one line a question it added or revised (`q7
Auth method — <the question's first sentence ending in "?", else its first
sentence>`); each line becomes its receipt once the question left the sheet
(`→ OAuth`, `· Dismissed`, `· Withdrawn`, `· Revised below`), read from the
view, else from the delivery blocks the conversation holds. ctrl+o shows the
engine's own row.

**Today's asks, moved.** A resume's open asks of today's tool move onto the
sheet once, at the first start under the sheet: the start reads them as the
ask does (`readTodayAsks`) and the step imports each question as it was
asked, marked `importedFrom`, and says so in its context. A read that was
not definite (the search failed or was cut) imports nothing and the next
start reads again; so does a definite read when the floor is not known and
the record has assigned no id (`nextId` 1), since its ids could repeat the
conversation's; a copy's first start under the sheet records that it
never imports.

**The other readers** (§11). Under the sheet the mod writes the `ask` key
of `$.state` the ask writes elsewhere, still `shape: 2`, so doperpowers'
appeal and reload read it unchanged: the 32 questions answered last as
answered asks (`sheet:<id>`, the answer as the envelope words it), the
count of answered questions as `answered` (a dismissal is none), the open
ones and what is owed under `sheet`. Each question and its closing reach
the project's log as a `question` and an `answered` event (`src`
`sheet:<session>:<id>`), projected from the record by `sminos sheet log`,
which the mod orders after a step that owes it, the Stop hook's `sminos
record` runs, and a removal runs, closing what was still open (`removed
with its sheet`).

**The command's verbs** (`sminos help`; a stopped session's sheet too,
named by its member or `--session <id>`; where no member matches, also by
the first eight or more characters of its id when exactly one record's
session begins with them):

    sminos sheet show <who> [--json]           # the open questions, each by its handle (q7, q7@2 after a revise)
    sminos sheet answer <who> q7@2 --pick 1 --text "…" [--image F]   # a bare q7 only at revision 1
    sminos sheet dismiss <who> q8 q9           # one batch
    sminos sheet retract <who> <key>           # a line not yet applied
    sminos sheet remove <who>                  # a stopped session's sheet
    sminos sheet surfaces [--json]             # the registrations, and which are alive
    sminos sheet put <who>                     # the door: JSON lines on stdin

`answer`, `dismiss`, `retract` and `put` append, then (unless `put
--no-wait`) ask the running session for a verdict and print each line's
state once: its verdict (`applied`, `stale` with the current revision,
`closed`, `retracted`, `too-late`), or `queued` when this invocation got
none (a stopped session, no answer in time). `queued` says nothing more:
the line may be applied already, and the printed reply never changes;
`show --json` (`--keys k,…` for some lines) reads its state now. They exit
0 once appended, whatever the verdict; 2 for a line refused before anything
was appended (an `answer` naming a revision no longer current is refused
there, at once, where a line `put` at an old revision is appended and reads
`stale`), 3 for no sheet, 75 for a sheet busy past 10 s (try again), 1 for
a write the file refused. `show` exits 3 for no sheet and 75 when the
record kept changing under its three reads (read again). The exits are
stated in `skills/sminos/scripts/sminos_sheet.py`'s docstring. A session cannot answer, dismiss or
retract on its own sheet. `step`, `probe` and `log` are the tool's own.

Known limits (`docs/doperpowers/TECH-DEBT.md`, rows 37 to 59 and 78 to 83): a door
killed inside its write can leave part of a batch, which the resend
completes, and the parts may reach the agent in two envelopes; a session
resumed in two terminals delivers what is pending in both; a row is taken
as a landing by what the engine says of it and, where it says nothing of
authorship, by its form, so a tool's output that carries a route's exact
framing and a block with pending keys lands them; a reload between handing
an envelope over and its landing can deliver it twice; across a process
death, or when its agent's transcript cannot be searched as the agent
ends, an answer sent to a subagent can also reach the main conversation; a
captured file enters the session's read state, so after a compaction the
engine attaches it to the model's context as a file the model read (a
recording does not: Read refused it, M0's compaction); a
rewind past a delivered envelope leaves the answer delivered on the record
and gone from the conversation; a notice that misses every route waits for
the next tool result or a prompt from another origin; where the host's perl
lacks JSON::XS, a very long history's floor search can outlast the step's
20 s, and the import waits for a later start; and a record made again for a
session whose floor is not known starts at q1, so the log keeps the first
`q1`'s question line and drops the new one. Of a recording: a settings
PreToolUse hook on Read guards none; an engine update refuses every
recording until the probe has run on the new build and a release names it;
a recording under a directory added while the session runs is refused; a
sminos before version 6 of the set that closes a question with a video
leaves its file under `videos/` until a later writer steps; the bound on a
record's videos together is judged before the copy, so a revise counts
what it drops and a refused entry's copy counts until its step ends; and a
step killed while it copies leaves a temporary file until the next.

`sheet-model.tsx` holds what takes no `$` (the schema and its validation,
the start choice, the result texts and their parser, the floor, the block's
parser and the rows that land one, the notices, the band's and the row's
lines, the snapshot, a video's evidence, builds and places); `sheet.tsx`
the hooks. Tests `tests/mods/sheet-model.test.ts`, `tests/mods/sheet.test.ts`,
`tests/mods/sheet-start.test.ts` (the starts and the in-process `/resume` above),
`tests/mods/sheet-forms.test.ts` (a call in the other form),
`tests/mods/sheet-delivery.test.ts`, `tests/mods/sheet-drawing.test.ts`,
`tests/mods/sheet-video.test.ts` (on `tests/mods/sheet-harness.ts`, whose
recorded Reads are M0's, `tests/mods/sheet-video-reads.ts`, written by
`sheet-video-reads.gen.py` from MAWS's fixtures) and
`tests/mods/test-sheet-step.sh` against the real step; live check `tests/mods/live-sheet-check.py` (it spends model
calls but in its no-model cases, `today-move` and `resume-inside` among them; `--guard-plugin <dir>` loads the owner's secrets guard for its
`secret` case).

## bridge (`bridge.tsx`)

The session, reachable from outside it on this machine: its live stream for
a reader, and its control for a client, through an endpoint of its own. At
`session.start` the mod spawns a child for the session's life, `sminos
bridge --session <id>` (`skills/sminos/scripts/sminos_bridge.py`), which
serves HTTP on `$SMINOS_HOME/bridge/<id>.sock`; the socket answering is the
session's bridge presence. The mod posts the session's events to it and
reads commands from the child's stdout, one JSON line each. The protocol,
routes, events and their fields are DX5, in
`docs/doperpowers/plans/2026-10-15-arkho-desk-c2-bridge.md`. It registers
first in `register.tsx`, so its hooks are the plugin's outermost, and the
plugin is seated outside every other but to-human (`prependPlugins`, above):
what it reports is what the session showed and kept, after every other mod. Never in a session
with `SMNS_INTERNAL` set (derive's headless fork).

`bridge.tsx` holds the hooks and the code that takes `$`: the session start,
the child and the session it serves, control, the wait for a decision, and
the reads of which secrets guard is loaded. The rest sits beside it in
modules that take no `$`, each importing only the ones listed before it:
`bridge-place.tsx` (the rule that judges the bridge's place among the
guards), `bridge-state.tsx` (the one state object, its types,
and `resetBridge`), `bridge-stream.tsx` (the mod's copy of the live state and
the poster), `bridge-requests.tsx` (requests from outside and their
settlement), and `bridge-rows.tsx` (each kept row's notice, a compaction's
rows read from the transcript, and the export to the host).

- **Its place among the guards.** Placement is what keeps the bridge outside
  the guards; this check turns a misplaced bridge off rather than let it
  stream what a guard restored. After every `tool.call` and
  `session.append` settles, the bridge reads `next.trace`, the plugins
  beneath its hook. If the guard loaded now is not among them, the bridge is
  inside it. devcloud's guard counts as loaded when its marker reads live
  (the answer at state version 0). Otherwise cua's copy counts when the user
  settings enable `cua@cua` (the managed settings' seat of cua, for a
  bridge the organization seats in `prepend`; below). A dispatch that lacks the loaded guard's link
  says `off` only when its trace reaches the engine and the guard's own
  plugin did not raise it: a trace cut short (a link answered the call
  itself) still says `safe` when it names the guard or no guard is loaded,
  and otherwise settles nothing; so does a read that fails, said once as a
  toast. Until the first verdict, tool events wait in the post queue with
  everything behind them, and a permission's input is left to the terminal
  (a native question is raised). `safe` posts what waited. `off` drops it,
  stops the child, and raises nothing, questions included; a toast and a
  debug line opening `sminos: the bridge is off` name the `prependPlugins`
  setting. The live state is still kept, and a later dispatch that began
  after the off and sees a loaded guard beneath the bridge (never the reads'
  "no guard" alone, since cua's leg reads the settings' intent) turns it
  back on, toasting so: a new child, as a reload starts one, with a nonce of
  its own, whose hello resyncs it. A guard truly removed leaves the bridge
  off until sminos reloads. Nothing else starts a child while off, a
  `/clear` included. A dispatch that began before the last transition and
  reads `off` changes nothing and posts nothing of its own.
  Off is not final because the trace and the reads are taken at different
  moments, and cua's leg reads the settings' intent: a guard enabled before
  its module loads, or one loaded while a call was in flight, reads `off`
  until the reload that seats it beneath. The check runs on every dispatch
  because `/reload-plugins` replaces only the modules that changed: a guard
  enabled mid-session can load outside a bridge that lives on, or inside it.
  A row's notice goes out before its dispatch is judged, so the reads never
  reorder the notices; a guard has scrubbed the row whichever side of the
  bridge it sits. One window stays open, and is accepted: a call
  whose input is posted before its own dispatch settles, right after a
  guard loaded outside the bridge with no row appended in between. It needs
  an unplaced machine.
- **Its seat.** Whose plugin sminos is, and in which tier, decides how it
  reads the guards. It learns its tier once per module instance from a
  call to its own `state.get` hook (`next.origin.tier` there is the
  plugin's own), and, outside `user`, reads the managed settings: on a
  machine that has them, `prepend` and `append` are theirs alone and every
  plugin a person enables loads in `user`. A person's sminos reads as
  above. Seated by the organization in `prepend`, it is outside every
  plugin a person installs, and a person's devcloud does not hear its
  marker read: no guard of a person's turns it off, and a guard the
  organization seats ahead of it is judged as above: a cua counts where
  the managed settings enable it and declare its marketplace (ids
  case-folded), and a `cua` link beneath it is a guard beneath it. cua's
  missing link decides only on the dispatches that run a person's hooks;
  one an organization's mod raised drops its own call and result and
  leaves the place as it was. Seated by the
  organization anywhere else, it is inside every plugin a person installs
  and cannot read a person's devcloud, so it turns off at its first check
  unless both guards are beneath it. Either way its off line names the
  managed settings' `prependPlugins`. `bridge-place.tsx`'s header lists
  what this does not cover.
- **The stream.** Each chunk of every model request, the main loop's and
  every subagent's (tagged with its turn, loop and index), tool calls and
  results, turns, subagents, usage, a heartbeat (the turn's state, and the
  permission mode the engine last reported), and the requests below.
  Every row the session keeps is named once, as it is written (so in write
  order): a response row by its `block-row` (which settles its block), any
  other by `row-seen`, and a step's end follows every `block-row` of its step
  (held, a second at most, for a row the engine appends after the request's
  result); each loop's last notice is the snapshot's `cut`, so a reader
  joining the transcript on disk with the stream knows which rows are
  accounted for. A manual compaction's rows (the person's `/compact`, the
  bridge's `compact`, the compact tool's) pass no `session.append`: once the
  compaction stands, a hold in the post queue keeps everything later back
  while the child reads them from the transcript (`GET /rows`, past the
  loop's cut, until the summary row the compaction's result names is on
  disk), and their `row-seen`s take its place. A loop older than the module (a reload, a resume, a
  subagent running at load) is cut first at its transcript's tail, which the
  module's first child reads (its hello's `seed`), and a model request of it
  begun before that hello streams to nobody: its rows reach a reader through
  the transcript. A loop the module saw from its first row is cut by its
  notices alone. The mod keeps its own copy of the live state and opens
  every new child, and every post after a lost one, with a `resync`; the
  child ends every subscription when a later one comes, and a subscriber
  starts over from a fresh snapshot. Posts run from one loop started at
  `session.start`: a fetch begun inside a hook dies with that hook's
  dispatch (an Esc, an interrupt). Each carries the nonce the child's hello
  named: a reload's old module, still posting to the session's path, is
  turned away (409) and stops.
- **Control.** `steer` appends a user row the loop reads at its next request,
  the owner's words under the line `[sminos steer from human]`, by which a
  reader of the transcript tells it from the bridge's other rows (the running
  tool goes on; a turn that answers before reading it is woken once);
  `interrupt` aborts the turn (one naming its `turn`, that turn alone: with
  another running, or none, it is refused `turn-ended` and aborts nothing;
  `controls['interrupt.turn']` says a bridge checks it) and stops each Bash
  call the abort moved to the background, then appends user rows telling the model so (a
  plugin's abort leaves no marker of its own, and the moved call's result
  says it runs on), and a row with the reply the abort cut off (a plugin's
  abort drops the text still streaming, which Esc keeps), holding the turn's Bash calls until the row is in, since
  a queued next turn takes its messages before it waits for any hook;
  `model` rewrites the main loop's requests (never
  `$.config.set`, which is the user's default); `compact` runs at once, or at
  the end of a running turn; `deliver` submits a log event as the human's
  words, once per `(writer, seq)`. A verb whose own call to the engine broke
  is refused `unconfirmed`: its effect may be in.
- **Requests from outside.** A permission prompt or a question the engine
  puts to its dialog is raised, and its `PermissionRequest` hook long-polls
  the child for a decision while the terminal's dialog stays up. Each raise
  carries a fresh `appearance`, since a call asked again comes back under its
  id with the same input: a decision naming another raise's is refused, and
  each poll is handed its own raise's alone. An async
  question of the ask mod is raised as it opens, or as the bridge starts when
  it was open before (a resumed session's, which the ask mod reads back while
  the session is still starting; a reloaded module's), and answered through
  the ask mod's external path (`answerAsync`), or dismissed through it
  (`dismissAsync`, below). Each ends with one `settled` naming its raise and
  the side whose answer the engine used, read from the engine's
  `tool_decision` record of the call (raised to the mod through
  `telemetry.log`), else the transcript's mark of a hook's decision.
  A permission is raised with its call as the bridge's own `tool.call` hook
  was handed it, never the input the engine's check and dialog hold: those
  come after every `tool.call` hook beneath, where devcloud's secrets guard
  restores its handles to the values, and an allow hands an input back to
  the engine alone, so the values stay on the machine and the request's
  digest is over the handle form end to end. That holds with sminos seated
  outside devcloud (`prependPlugins`). Seated inside it, the bridge would be
  handed the restored call, so the check above turns it off. A permission for a call
  the bridge did not see stays the terminal's, as does one raised before the
  bridge knows its place. A question is raised as
  the engine gave it (the ask mod widens its dialog's beneath the bridge).
  An allow carries an input only where the engine takes none without one:
  a question's, its questions with the answers; `ExitPlanMode`'s, the
  hook's own input, whole (the raised copy is capped, and a cut plan would
  be approved and saved). Any other goes bare: an input, even the call's
  own, has the engine check the call again first, and ask again one an ask
  rule or a safety check put to the dialog.
  The engine's `permission_suggestions` (a rule, a directory, a mode) are
  made from its own input, after the hooks beneath, so a Bash rule can
  carry the whole restored command: a permission carries them (`raised`'s
  `suggestions`, verbatim) only when that input is exactly, whole, the call
  the bridge's `tool.call` hook saw, and only within the bound the hub
  admits (at most 8, each at most 2,048 bytes of canonical UTF-8 JSON); past
  it the request is raised without them. An allow from outside may add
  rules (`updatedPermissions`: the daemon resolves one of those suggestions,
  never a rule a client wrote), still with no input but a question's or a
  plan's; measured on 2.1.310, such an allow on a call an ask rule put to
  the dialog adds the rule and runs the call.
  An async question is answered or dismissed, never denied. Its dismissal
  is the decision `{behavior: "dismiss", by}` on `POST
  /requests/<id>/decision`, with no message, answers or rules: what the
  terminal's own `[ dismiss ]` does, asked by a client. The child relays it
  to the mod as op `dismiss` (`{request, by}`, answered `{dismissed: true}`),
  the ask mod closes the question, and it settles `withdrawn` by that `by`
  (winner `web` for a member, `other` for `cli`), where the terminal's own
  settles by `terminal`. The answers: 200 `{accepted: true, request}`; 409
  with `settled` for a question already settled, however it ended; 404 for a
  request the session does not hold; 400 for one that is not an async
  question (a question in the dialog is declined with a deny, a permission
  allowed or denied) or for a body that carries more; 409 with the ask mod's
  reason when the terminal has the question's dialog up, the question left
  pending; the route's other refusals as for any decision (`lane-b`,
  `launch`, a 504 when the session did not answer in 5 s). A client tells a
  bridge that carries it from one that does not by `GET /status`:
  `capabilities.controls["decide.dismiss"]` is `{available: true}` (an
  observer's `{available: false, reason}`; a bridge from before the
  dismissal names no such key), and `capabilities.ops` lists `dismiss`.
- **Messages to the host.** The main loop's rows that may carry one — a text
  row with a mark, an async ask with its result, a row that may answer one
  (the ask mod's delivery, as its prompt row or a context attachment; a MAWS
  steer, as the human's prompt or taken into a running turn) — go to the
  child in the shape the transcript keeps them (an attachment's payload read
  back from its rendering, all the hook is handed of it, by stripping the
  engine's exact framing; one not so framed, or holding the engine's `&lt;`
  escape, is left to the Stop hook), and the child appends their
  `message`, `question` and `answered` events to the project's log through
  `sminos record`'s own writer and `(kind, src)` keys, so they reach the log
  as they are written and the Stop hook's export finds them there.

From another terminal: `sminos watch|steer|interrupt|model|compact|decide|answer
<member>`. Live checks under `tests/mods/live-*-check.py` run real sessions
(they spend model calls; run by hand).

Known limits: a module reload kills the child and starts the module's state
empty, so no response streaming at that moment, nor one begun before the new
child's hello, is streamed (its rows are named as they are written, and a
reader takes them from the transcript); a turn running across a reload is
taken back at its next model request (interrupt, steer and compact act on it
from there, and the stream gets its start marked `recovered`); until then, or
until the turn completes or the session's engine record says idle, the module
does not know whether a turn runs, and those three verbs are refused with
"turn state unknown since the bridge reloaded; retry after the next model
request" (exit 1), never answered as idle; calls begun before the reload are
not the new module's (an interrupt's abort stops them, but none the abort
moved to the background is stopped after it); a text row or an answer past 65,536 characters is left to the Stop hook's export;
a `--bg` job starts in permission mode `auto`, where most calls raise no
request; the plugin's own append passes no hook of the plugin's, so the
steer's row is named from the append's answer, after it is written; a
compaction's rows whose summary row is not on disk within 1.5 seconds are
named by none, and a reader emits them unnamed, on the next notice of their
loop or after 2 seconds; a hook's success with nothing to say is raised to
the hook but never written, so it is named by none.

## address (`address.tsx`)

Every commit and pull request a session writes carries its sminos address, so
whoever reads the artifact later — the owner, another session — reaches the
session that made it in one step: `sminos who <commit|PR>` reads the line back
and says who that session is now and how to reach or resume it. The engine
composes the attribution text the model is told to end a commit message and a
PR body with (the settings' `attribution`, and its own `Claude-Session:`
trailer for a remote or bridged session) and passes each through
`attribution.text`; the mod adds `Sminos-Session: <alias>#<short> (<project>
on <machine>)` — to a commit as a git trailer (in the trailer block when the
text ends in one, a paragraph of its own otherwise), to a PR body as its last
line. With the settings' attribution empty the line stands alone, and the
engine still tells the model to write it: the reminder is built whenever the
composed text is non-empty (checked live on 2.1.303, in an interactive
session, a `--bg` job and `claude -p`, the main loop and a subagent alike).

The line is the CLI's, `sminos who --session <id>`, which composes it where
the identity lives (the alias the session's own `say` signs with, its project,
the machine's enrolled name; the short alone, `Sminos-Session: <short>
(<project> on <machine>)`, for a session with no name fit for a line, such
as a `claude --bg "<prompt>"` job that joined under its prompt) and prints
nothing for a session in no project,
an internal fork (`SMNS_INTERNAL`), or one that is no member (a headless run
its host did not mark). The engine asks before every model request of every
loop, twice (commit, then pr), and each ask of the CLI is a Python start: the
mod keeps the line and asks the CLI again only for a new session id (a
session sent to the background goes on as a new one; a module loaded afresh
holds none), after a compaction, or once the kept line is ten minutes old
(an alias renamed mid-session, a `sminos join`); no line (none yet, or a CLI
that cannot run, which keeps the line it had) is asked for again a minute
on. A request waits only for a session's first line: one past its time is
used while the CLI is asked in the background. No file's change stands in
for the ten minutes: what the line is composed from (the engine's record of
the session, the session's own log file, the project's log, the transcript)
is rewritten at every turn or message for reasons of its own, so watching
it would ask about once a turn. A subagent's request reads the
parent's session id, so a subagent's commits carry the session someone can
reach. The engine re-sends its reminder only when the text changes.

## name (`name.tsx`)

A session with a generated name is renamed after what it works on
(`docs/doperpowers/specs/2026-10-20-sminos-charge-names-design.md`).
`sminos derive` proposes the name with the session's in-charge line and,
when the engine name it replaces is still the session's, hands it over as a
pending file, `<sminos home>/names/<session>.json`. The mod applies it with
the engine's own `/rename`, `$.command.run({ command: 'rename', args })`,
between turns: every 15 s a timer reads the file, and at the first tick
that finds no main turn running and no ask's dialog up (the ask mod's own
state, read synchronously) it runs the check and then the command. The
engine registers the name as any `/rename` (`user`), writes the transcript's
`custom-title` and `agent-name`, and tells the model itself (a meta row, or
in an SDK session the command's own rows), so the mod adds nothing. The
command starts no model turn. Interactive sessions, `--bg` jobs and SDK
sessions all take it while idle (measured on 2.1.306), so the timer runs in
every session but an internal fork (`SMNS_INTERNAL`), which reads nothing.
The session id is read at each tick, so after a `/clear` the new session's
file is the one read.

The CLI owns the check, `sminos name-due --session <id>`: the name is due
when the session's running engine record still holds the name the file
replaces (no owner's `/rename`, no resume under a new name since), the
session is still one sminos may name, its record does not hold the name
already, and the name is still free in the project and on the machine. The
mod runs it once per pending file's text, whatever comes of it (a CLI that
hangs or fails is not tried again: the next derive rewrites the file, and
that is the retry), so a tick with nothing new pays one failed read. The
one exception is an attempt something overtook: the tick takes the turn
count and the count of ended sessions before its first await, and after its
last await (the session id, read again) judges, with nothing awaited until
the command, a dialog up, a main turn running or started, a session ended
(a `/clear`, a resume) and the id moved; any of them drops the answer and
leaves the file for the next idle tick. A command the engine refuses goes
to the debug log.
`sminos/tests/mods/live-name-check.py` pins the engine facts it rests on.

## backtick guard (`backticks.tsx`)

A Bash call that would hand `sminos` a live backtick is refused before it
runs (`tool.call` on Bash, `{ deny }`). Inside double quotes, or bare, the
shell runs the text between backticks as a command on this machine and puts
its output, or nothing, in its place: a message quoting code arrives changed,
and the code ran. The reason names the span the shell would have run and the
form that carries any text verbatim, `-` with a quoted heredoc
(`sminos say - <<'EOF'`).

The command is lexed as a shell reads it: quotes, escapes, comments, `$(…)`,
`${…}`, heredocs and their delimiters, here-strings, lists and pipelines. Live
is a backtick in a word after the sminos word of its simple command, or in
the body of an unquoted-delimiter heredoc or a here-string on that command or
on one piped into it. Single quotes, `$'…'`, an escaped backtick, a quoted
delimiter's body and a comment are not live, and the inside of `$(…)` is
opaque, since sessions interpolate on purpose. A sminos call is a word whose
last path part is `sminos` or `sminos.py`, as the command or followed by one
of the CLI's verbs, so a call reached through another command
(`devcloud vm ssh box -- sminos say "…"`) counts, and a mention inside
another command's string or heredoc does not. A heredoc's delimiter takes
quote removal alone (`$END` is literal, `$'EOF'` quoted), and an unquoted
body's lines are joined at a backslash-newline before its terminator is
looked for, as both shells do; a sminos call in a substitution inside an
unquoted heredoc body (another command's included) is judged like any
other. A refusal is only ever over a backtick, so a command holding no
backtick, or no `sminos`, is not lexed at all: almost every sminos call.
Where the lexer meets syntax it does not model (a `case` inside `$(…)`, a
`$"…"` delimiter, which bash and zsh read apart, a `$'…'` delimiter with an
escape in it, a delimiter holding a backtick or a `$(`, a substitution that never closes) or spends its work
bound (32 steps a character, at least 4,096, each primitive charged for
the characters it reads), it gives up and the call runs: a miss leaves the shell's behaviour as
it was, a wrong refusal stops a session's work. The guard has no `.catch`:
one that throws is skipped and the call runs too. Registered right after the bridge, inside it, so the
bridge reports the refusal as the session saw it (a denied call's trace
gives the bridge's place rule no verdict). Tests `tests/mods/backticks.test.ts`.

## tasks (`tasks.tsx`, `tasks-model.tsx`)

The Task Board's side in a session (the board itself, its store, door and
notice, is `sminos task`'s: `skills/sminos/scripts/sminos_tasks.py`; design
`docs/doperpowers/specs/2026-11-27-task-board-design.md`, child B1, its plan's
§6 and M4). Three things, none of which writes the store:

- **A subagent's task names the subagent.** A subagent's shell carries its
  parent's session id and no agent id, so the store alone records the
  session's thread as the asker. A `tool.call` hook on Bash, registered first
  in `register.tsx` so every hook after it (the bridge's included) and the
  person approving the call see the command as it will run, puts
  `--asker-agent <id> --asker-name <word>` directly after the verb of each
  simple command that is `task assign-human` or `sminos task assign`, when
  the call carries an `agentId` whole by `[A-Za-z0-9_.@-]{1,128}` (not
  beginning with `-`). The command is read with the backtick guard's lexer,
  which keeps where a literal word stands: the verb must be a literal word of
  the command itself, so a verb with a quote, escape, expansion or
  continuation in it, one inside `$( … )` or a heredoc body, words inside a
  `(` that opens no subshell (an array's `a=(…)`, an extglob `@(…)`), a
  command word that is not literal itself (`$prefix/task`, `"task"`, a glob
  or a brace in it), a command holding such a data `(…)` (the words after its
  `)` are its arguments), a
  command reached through another (`env task …`, `ssh host task …`), a command the lexer gives
  up on, one with a numbered redirect before the verb (`task 2>x assign-human`,
  whose `2` the lexer reads as a word), and one that already carries `--asker-agent` (or a prefix the
  command's parser takes for it) are left as written. Reserved words that
  begin a command (`if`, `then`, `do`, `time`, `!`, …) and assignments may
  stand before the command word. The name is the agent's description, else
  its type, from `$.agent.list()` at the call, reduced to `[A-Za-z0-9_.-]`
  (any other run a `-`, none at either end, at most 64), the id alone when
  nothing remains or the list cannot be read. The hook's `.catch` passes the
  call on unchanged: a failure never stops a command. What a permission rule,
  a classic `PreToolUse` hook and the dialog make of the changed command is
  the live check's (`live-tasks-check.py attributed`), not promised here.
- **The line above the prompt**, beneath the sheet's: `2 tasks for the human
  (1 blocking) · <the board>`, counting the open tasks whose target is this
  session (the blocking part left out at none), the board a live surface's
  address (`tasks/surfaces/`, X4) or `sminos task list`; nothing with none
  open, nor while a survey holds the band.
- **A notification on the machine** (`$.ui.notify`, to the human and no
  agent) for each blocking task this session assigned after the process's
  first answer, once a task: `A blocking task for you: <title>`.

All three take `sminos task status --session <id> --json`'s answer. Where
`daemon run` keeps it (`daemon/tasks-status/<session>.json`, under its mark
`mark.json`: sminos_task_status.py, the events spec's M5), each look stats
the two in-process and reads a file only when its stat moved, trusting it
while the mark names a protocol the mod reads, its epoch is the file's and its
last pass is at most 60 s old; no process starts. Otherwise it runs the
command (a reader: no lock, no write, no migration), forced once as the files stop being trusted: at the start, then at each tool call, prompt and
turn's end and on a 5 s timer when one `$.fs.stat` of `tasks/state.json` (or
the session id, after a `/clear`) differs from the last read that answered,
and every twelfth tick regardless, since a registration changes without the
store changing. One read at a time; a failed one is tried again at the next
look. Where function hooks are off none of this runs, and a session marked
`SMNS_INTERNAL` registers none of it. Tests `tests/mods/tasks-model.test.ts`,
`tasks-attribution.test.ts`, `tasks.test.ts`; `test_tasks.py`'s `Status` for
the command.

## threads (`threads.tsx`, `threads-model.tsx`)

The threads this session spawned, for the person at it. The model's own tools
(MessageAgent, StopThread) are untouched; everything here is the person's
choice.

- **Which threads.** `sminos list --spawned --json`
  (`skills/sminos/scripts/sminos_spawned.py`): those whose spawn request
  (`$SMINOS_HOME/spawns/<rid>.json`, written by `spawn --thread`, SpawnThread's
  and a subagent's of this session alike) names this session as its spawner,
  settled `started` (read under `no_reconcile`: a display's read writes
  nothing); and, in the projects those are in and the session's own,
  a member whose record's `origin.spawnerSession` is this session (a `sminos
  spawn` from its shell, or a thread whose request was pruned, seven days after
  it settled). A peer the session only talked to, or a channel member, is none
  of them. Each row is the member row `list --json` gives (the state word
  AgentRegistry shows; a retired thread from the view's ended rows) and the
  latest `say` between the session and the thread, either way, from the tails
  of the two writers' files, their audience streams in a hub project included
  (256 KiB each).
- **The line above the prompt**, beneath the tasks': `threads: reviewer busy ·
  mini/builder idle · 1 stopped`: each waiting, busy or idle thread by name
  (its machine first when it is not this one; four at most, then `n more
  running`), then how many are stopped and unreachable. `vacant` reads as
  stopped; `gone`, and a thread no view here holds yet (another machine's
  whose events have not arrived), as unreachable. Nothing while every thread
  is retired or none was spawned, nor while a survey holds the band. A press
  on it opens the pane.
- **The pane**, `/threads` (runs mid-turn) or the line: a row a thread not
  retired (alias, machine, state, address, what it works on, the last
  exchange and how long ago), then how many are retired. Its actions run as
  this session, as the model's tools would, and name the thread by its
  session in full (`@<uuid>`), so an alias another session takes since never
  receives them; a thread nothing reaches (its spawn said so) offers none: **message** focuses a field whose
  text goes by `sminos say --json --to @<uuid>`, the pane saying what sminos
  said of the recipient (sent, held, pending, uncertain), and whenever a write
  was accepted the model reads what was sent with its next prompt (a
  `prompt.submit` context entry), so the thread's reply is no surprise; **via Claude** puts `Message <alias> (MessageAgent to
  @<uuid>): ` in the prompt instead; **halt** (not on a stopped thread) and **retire**
  (`sminos stop-thread`) each ask for a second press; a thread on this
  machine offers its transcript (a `file:` link on the terminal; its path
  copied on a surface that draws only `https:` links) and **watch**, which
  copies `sminos watch <session>` for a terminal. The outcome of the last
  action heads the pane, sminos's own words where it refused.
- **The status `daemon run` keeps** is the answer first (the events spec's
  M10, E8's row "per-spawner threads status file"; its producer
  `sminos_threads_status.py`): each look stats
  `$SMINOS_HOME/daemon/threads-status/mark.json` and this session's
  `<session>.json` in-process, reads either only when its stat moved, and
  takes the file's `status` (the command's answer, built by the command's
  own function) while the mark names a protocol the mod reads, the file's
  `v` and `epoch` are the mark's, its `spawner` is this session and the
  mark's `pass` is at most 60 s old. No file under such a mark is no
  threads, unless a spawn request of this session's is in the store (a spawn
  the producer has not written yet, or a session it does not hold live): the
  command answers then. While the files hold, the timer's look is theirs
  every 5 s and no process starts: the producer keeps a local thread's state
  and the exchange within a second, a remote thread's within its 20 s beat.
  `SMINOS_THREADS_FILES=0` keeps the command alone.
- **When it reads the command** (the files not trusted, or switched off),
  never inside a hook's own time: at once as the files stop being trusted;
  at the start; on a 5 s timer when a spawn request of this session's was
  written or settled (one `$.fs.stat` of `$SMINOS_HOME/spawns`; when it
  moved, the listing compared and each file not seen before read once for
  its spawner, since the store is every session's), and when the session
  changed (a `/clear`: the old session's rows, a pending press, a draft and
  its notes are dropped, a read begun before it is discarded, and a press
  before the next read is refused); at once after this session's
  SpawnThread, StopThread or MessageAgent returns, after a Bash call naming
  a sminos verb that spawns, says or stops, at the pane's opening and after
  its own actions; while a thread is not retired, when a message from
  another session reaches this one (a prompt whose origin is a delivery: a
  thread's report), at most every 10 s, and on the timer every 10 s while
  the pane is open, else every 3 min. One read at a time; a failure keeps
  the last answer and holds the timer for a doubling number of ticks, up to
  five minutes, after which it is read again whatever else holds.

The command costs 0.3–0.45 s in the verb (the project's view, view_of, most
of it) and about 0.5 s on the CLI's own path, measured on a machine with
~100 members in the caller's project; a `list` call, `daemon run`'s executor
serves it where its code is the CLI's. With the producer's files trusted a
session reads none of it, its start included. Where function hooks are off none of this
runs, and a session marked `SMNS_INTERNAL` registers none of it. Known
limit: what the person sent waits for the model's next prompt in the
module's memory, so a reload of sminos between the send and that prompt
loses the note (the message itself was sent). Tests
`tests/mods/threads.test.ts`; `tests/test_list_spawned.py` for the verb; the
producer's equality with the command, `tests/test_threads_status.py`.

## move (`move.tsx`, `move-state.tsx`, `move-rest.tsx`, `move-gate.tsx`)

What a session does while it is moved to another machine, whatever it was
doing (`docs/doperpowers/specs/2026-12-26-session-move-design.md`, D3, D8, D9). In every
session the module keeps a table of its loops (main, each subagent and fork at any
depth, a workflow's agents): what phase each is in, its calls, the last row
it kept, and what it was given and has not read. It asks for nothing until a
mover does.

**The hold** (`move-rest` over the bridge). Each loop stops before its next
model request, which waits inside the hook with no budget running; a call
not begun is answered as not run (one put to the person has not; one of an MCP tool else has, since a hook may
do its work before the engine runs anything) and one that runs goes on until the limit,
then is answered as ended, so that no transcript holds an open call. A loop is at
rest once every call of its last answer has its result in a row: it need not have come to
its next request, which the engine makes up for a minute and more on a busy machine with a
person's plugins, and makes up again after the move. What it was given and no row holds yet
(a message, a hand-back, a queued end) is named to the mover and given after the move. A script of
Astra's code tool that a call left open (`Script running with cell ID …`) would end with the process, its
command's output with it: its loop may make up to three more requests and that tool's `wait`, nothing else, and is told after the
move of one that was open still.
The hold is a lease: a mover that goes silent
loses it and everything goes on. Prompts, messages and compactions that come
meanwhile are refused to a sender that reads the refusal (the bridge answers
`moving`) and kept on disk where none does, each until it is taken in. The engine
writes main's last rows only as it draws the conversation's next one, which a held
session may not do for minutes: a mover that finds them unwritten has the module
put a line in the log, which brings them out.

**The gate.** A session started again by a move does nothing while
`$SMINOS_HOME/gate/<session>/closed` exists: no request, call, agent, compaction,
bridge delivery, sheet start or shell hook. Opened, the module starts the agents that were at
work or waiting, siblings side by side and each by its own parent so that its
report goes where it would have gone, lets main go on as soon as each has begun a turn, starts a stand-in where a background
command still runs on the machine left, puts an agent that only waited back
to waiting without a model request, lets one that worked go on once those above it wait, and tells each what changed. A prompt the session had scheduled whose time came while
no process of it ran is given once, with what was caught: the engine drops it without a word. An agent that shows no
response is tried again, once by another way, and is otherwise named missing to
main. Main's own word to go on is given again for some ten minutes where it is not taken in; the
revival is done once it is in, or given up (`main: "failed"`), and then the session's next process gives it.
`revival.json` is the word of one engine process and names it (`pid`): a process that finds another's starts
again every agent that had not reported, since all that ran, whatever it had shown, ended with that one
(until the mover has heard `done`, which leaves `settled`: from then on a new process is any other), and
gives a report or a command's end again only where the loop that waited for it had not read it (`read`). A gate or a marker that is there and cannot be read is a closed one,
read again until it can.

**The guard.** A session whose marker (`$SMINOS_HOME/moved/<session>.json`) says it lives on
another machine takes no prompt and makes no request here, and says where it is.

Known limits:

- A stand-in is a background command of the agent's: when the process it runs in ends, the
  engine names it to nobody, as with any background command of a subagent's.
- `/reload-plugins` is refused during a hold. A reload by any other route starts the module
  without its table; the hold is taken up again from `$.state`, but loops at work
  before it count as unknown, so the session does not come to rest and the mover gives the move up.
- A prompt another plugin submits during a hold is dropped and not kept: the plugin reads the drop.
- Code Mode's `REPL` tool is matched by the name the types give it; it was not in use on 2.1.358 to try.

## Developing

```
claude --plugin-dir sminos --debug                      # the plugin from this checkout, hot reload on save
claude plugin validate sminos/.claude-plugin/plugin.json
sminos/tests/mods/run.sh                                # the mods' tests, then the ask's search and the sheet's step run for real
bash sminos/tests/run-sminos-tests.sh                   # the CLI's suite, the shell hooks' among it
tests/mods/typecheck.sh                                 # every plugin's mods and tests, typechecked (from the repository root)
```

Typechecking reads the declarations the engine lays in the plugin's
`.claude-plugin/types/` (gitignored) as a session loads it from a folder it
watches, `claude --plugin-dir`; `tests/mods/typecheck.sh --lay` has the
installed engine lay every plugin's headless in a throwaway HOME, as the
`mods-types` gate does.
Their MCP tools are those connected at that load, so a mod's own registered
tool is known once a session has loaded the plugin.

## tools (`tools.tsx`, `tools-schema.tsx`, `message-row.tsx`, `spawn-row.tsx`)

Adds six top-level non-MCP tools in `tool.list` (`MessageAgent` and `AgentRegistry`
eager; `SpawnThread`, `ListEnv`, `SearchThreads`, and `StopThread` deferred,
removing built-in `ListAgents` atomically), lists native `SendMessage` in no
subagent's loop (`tool.offer` for `list`; the main conversation finds it through
ToolSearch, for the case below) while delegating local subagent/teammate
deliveries through `$.agent.call({ tool: 'SendMessage' })` to preserve
sender attribution and ended-subagent revival, and still runs a SendMessage
call a model makes (`for: 'call'`: a loop whose list predates the hiding
lists it, and refusing it stranded one), hides `SpawnThread` and
`StopThread` from `Explore`/`Plan`, names `MessageAgent` where the engine's
`Agent` text names `SendMessage` (`tool.describe`), and sets `sminos_tools: true` on
`classic.SessionStart` for `sminos guide`. Every CLI run of the plugin's mods
goes through `run.tsx`'s `runCli`, which starts one again in the session's
root when the session's directory is gone; the bridge's child, a process kept
for the session, is started as before.

A send to @ addresses answers within the time the call has: `runMessageAgent`
gives `sminos say --to --json` the moment to answer by (`SMINOS_SAY_BY`, 100 s
on), and the CLI then says of each address what was recorded (`daemon run`
goes on with its delivery) and what was not, which never will be and is to be
sent again (`sminos.py`'s `SayBound`). The 120 s limit on the process is for
one that could not say even that: then the outcome is uncertain. Known limit:
a broadcast has no such answer.

**After a Stop** (`stopped.tsx`): the engine refuses a plugin's messages inside
a session its person stopped (Esc) until their input starts a turn, and what
they write into a running turn does not count, unless they send it with the
send-now key (Ctrl+X Ctrl+S), which no hook can do for them. So when a message
to an ended subagent is held after they wrote, a line by the prompt names that
key to them; and the first prompt of theirs that starts a turn tells a model
that was sent to its own SendMessage that MessageAgent works again. The module notes the last Stop
and the person's words since. Until they have written, MessageAgent's refusal
says to wait. Once they have, a subagent's message to the main conversation
goes through the session's inbox, one to an ended subagent is handed to the
main conversation that way, and the main model is told to wake a subagent with
its own SendMessage, which the engine does not refuse; until they have written,
`tool.call` refuses that one too, but to a subagent at work. A subagent still
running is reached as ever. Known limits: a conversation whose tool list was made while
SendMessage was withheld from it finds none until it compacts or starts again
(the text then says which message of the person's lifts the refusal); a Stop from before the module loaded reads as not written since; while a
Stop holds, the main model's own send to the old id of an agent `/resume-agent`
cloned is refused though the clone runs; the
owner's words sent through the bridge are not counted; an inbox message is not
sent again if the engine's full queue drops it, so its sender is told that its
arrival is not confirmed. Live check:
`tests/mods/live-stopped-check.py`.

A message to a subagent the session left behind when it was moved to the
background (`/bg`, ←) is sent twice at most: the engine answers the first with
`No transcript found for agent ID`, `sminos left-behind link <id>` links the
transcript in from the session it was moved from, and the same message goes
again, so the call reads as an ordinary resume. Whichever loop sends it, the
main one or the subagent that started the other. Where there is nothing to
link, or the subagent may be at work in another running session, the engine's
answer stands (`sminos_left_behind.py`, which also writes the notice such a
session starts with, and the one of a session whose process was restarted
under the same id, where the engine finds the transcript itself). Known limits: an agent id alone is looked for, not a
name; a link is made from the session moved from, not from one further back;
and the original session, opened again after a link was made, can resume the
same subagent on its own.

`MessageAgent`'s call draws its own row (`message-row.tsx`): `Message → <who>`
with what each recipient is (a thread and its project or channel, a
subagent by its own name and task, a broadcast, a log note in an old row), each one's
outcome from the result, and the body's first line; its result row draws
nothing beside it, and ctrl+o draws the call as the engine does. The
outcomes are the call's own record, made as it ran (who each local recipient
is, sminos' verdict for the @ addresses and, from `sminos say --to --json`, each
address's own entry, by its place among the tags), kept for this process only. A row drawn after a reload or a resume reads the
result text instead and names a local recipient from the agents the process
knows as it draws. Known limits: such a row leaves out an outcome it cannot
attribute to one recipient, and names as written a subagent the process does
not know (after a resume) and `parent`, whose calling loop the row does not
carry.

`SpawnThread`'s call draws its own row too (`spawn-row.tsx`): `Spawn thread →
<name>` with the model, the effort and the machine it was given (`default
model`, `on this machine` where it was given none), what became of the call,
and the task's first line; its result row draws nothing beside it, and ctrl+o
draws the call as the engine does. The outcome is read from the result text,
so a resumed row says the same. Known limit: a launch that outlasted the call
stays `launching`; its outcome is the message that comes later.
