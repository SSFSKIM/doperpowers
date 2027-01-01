# What's inside

Everything the `doperpowers`, `sminos` and `to-human` plugins install, and the `task` plugin's skills, by what it is for. Skills trigger from their own descriptions; the ones marked *manual* run only when you type their slash command. The marketplace also carries `devcloud`, `web`, `task` (the `task` command, for tickets and for the human's tasks), `antigravity` and `ci-kit`, each documented in its own directory.

## doperpowers: skills

**Shape the work**

| Skill | What it does |
|---|---|
| [`brainstorming`](../skills/brainstorming/SKILL.md) | Before any creative work: explores what the work should be, grills you in batched rounds until nothing is silently assumed, presents the design, and routes it: built here, or handed to `execspec` |
| [`execspec`](../skills/execspec/SKILL.md) | Sets down the root objective and roadmap of long-horizon work; or turns an approved design into a concise Architecture & Acceptance Spec, reviews it at architectural altitude, and runs it — directly in the session for coupled/empirical work, or through `plan-executor` for settled tracks |
| [`decomposing`](../skills/decomposing/SKILL.md) | Splits a goal too big for one agent into child goals (by structural seams and optional reversibility phasing), dispatches children directly by default, and tends the tree as children land |
| [`organizing-sprints`](../skills/organizing-sprints/SKILL.md) | *Manual* (`/organizing-sprints`). Turns a pile of raw observations (an idea dump, a walkthrough, a meeting transcript) into the next sprint, checked against the code |
| [`transcribing-meeting-recordings`](../skills/transcribing-meeting-recordings/SKILL.md) | *Manual* (`/transcribing-meeting-recordings`). Turns meeting or screen recordings into a diarized, visually grounded transcript, the input of `organizing-sprints` |

**Build it**

| Skill | What it does |
|---|---|
| [`test-driven-development`](../skills/test-driven-development/SKILL.md) | Red, green, refactor for any testable logic: the failing test comes first |

**Check it**

| Skill | What it does |
|---|---|
| [`review-code`](../skills/review-code/SKILL.md) | Independent review of a committed branch by another model family, routed by effort: one reviewer (low, medium, high) or a multi-lens panel with one binding verifier (xhigh, max) |
| [`first-principle-validity-review`](../skills/first-principle-validity-review/SKILL.md) | Pre-lock validity review of a foundational architecture and the process, methodology, research, or experiments that derived it: thin, unanchored dual-family review over primary artifacts asking how the derivation could mislead, what remains unanswered, and what needs exploring next |
| [`present`](../skills/present/SKILL.md) | *Manual* (`/present`). An HTML explainer that leaves you understanding something end to end: work an agent shipped, a design, a spec, someone else's code |
| [`query-transcript`](../skills/query-transcript/SKILL.md) | A question put to a past session: the `query-transcript` command hands one segment of its transcript (the stretch between two compactions, or up to a chosen moment) to a haiku, which answers as an investigator of the record with quotes the command checks and stamps with their times |

**Keep the work going**

| Skill | What it does |
|---|---|
| [`kairos`](../skills/kairos/SKILL.md) | *Manual* (`/kairos`, `/kairos off`). Proactive mode: the agent takes the next sound step without waiting for a go, and stops only at a real fork |
| [`writing-skills`](../skills/writing-skills/SKILL.md) | The doctrine for text another agent will execute (a skill, an agent definition, a prompt for other agents): what it is for, where it loads, which form fits which failure, how hard to test it |

## doperpowers: agents

Registered as `doperpowers:<name>` and dispatched by the skills above, or by the model itself for the advisor; you rarely call them yourself.

| Agent | Model | Role |
|---|---|---|
| [`reviewer-low`](../agents/reviewer-low.md) | sol, high | `review-code`'s low rung: a small, low-stakes diff |
| [`reviewer-medium`](../agents/reviewer-medium.md) | astra, medium | The default rung for a focused diff |
| [`reviewer-high`](../agents/reviewer-high.md) | astra, high | A focused diff whose stakes warrant the frontier model |
| [`adversarial-reviewer`](../agents/adversarial-reviewer.md) | astra, high | Tries to break confidence in a design, spec or change along a named focus |
| [`critique`](../agents/critique.md) | astra, high | Attacks a matured design and its reasoning, then debates the session until the disagreement converges |
| [`plan-executor`](../agents/plan-executor.md) | opus, high | Autonomous track owner that runs a settled execspec spec (or composite child) on behalf of the design session, building directly and delegating bounded parallel or context-shielded workers as needed |
| [`advisor`](../agents/advisor.md) | astra, high (or opus) | Independent frontier advisor consulted mid-work (after orientation before an approach crystallizes, before a costly or hard-to-reverse decision, when stuck, or when weighing a change of approach): reads the repository and primary sources directly and returns a clear recommendation |

`sol` and `astra` are another model family, served to its maintainer through a local gateway; elsewhere, change the `model:` lines in the agent definitions and the `LADDER` in [`review-code`'s panel workflow](../skills/review-code/workflows/code-review.js), which pins them itself (its `deriverModel`, `finderModel` and `verifierModel` arguments override a lane per call). Reviewers are read-only and cannot start a review of their own.

## doperpowers: hooks

Shell hooks run everywhere. The function hooks (mods) load only under `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`; their design notes are in [`hooks/mods/README.md`](../hooks/mods/README.md).

| Hook | What it does |
|---|---|
| compact tool | `mcp__doperpowers__compact`: the model compacts its own context at a checkpoint it chooses, guided by the plugin's MCP server instructions and a passive context-size line from 150k tokens on |
| compaction note | Every compaction's summary is written as the note a reset self resumes from |
| kairos | The proactive mode's switch, kept across compaction and resume, with a button in the prompt footer |
| appeal | In auto mode, puts every block to an independent judge as it happens; the agent may contest an upheld one once more |
| interim filter | Absorbs the engine's content-free "not reported yet" notices a subagent sends while its own background work still runs, so they wake neither the main session nor a parent subagent; when an agent parks with its own text and its parent will be woken again anyway (the main session: other agents still run; a parent subagent: a shell of its own runs), the parent takes no model turn for it and reads it at its next wake; past 10 minutes the parent is nudged, and past 20 minutes, or once a parent subagent has ended, the main session reads it in that subagent's place |
| end_run tool | `mcp__doperpowers__end_run`: a finished subagent stops the background shells and monitors it started, so it ends when it reports instead of waiting on them |
| bash-trim | A Bash output past the size limit, or a long one from a command marked with a first-line `# trim` comment, comes back as the lines relevant to the work, verbatim, with each cut noted and the full output in a file |
| workflow relay | `mcp__doperpowers__workflow`: a background subagent's Workflow call, which the main session runs for it, with the run's result returned to the subagent |
| resume-agent | `/resume-agent`: lists and resumes user-stopped subagents from their intact transcripts, keeping `SendMessage` and child-agent report routing working |
| reload | Applies a plugin update another process installed to the running session once it is idle |
| restored-skills | After a compaction, the doperpowers skills invoked earlier come back with the installed version's text, not the version first invoked |
| fork guard | Keeps the read-only question forks the session manager asks through read-only |

## doperpowers: output style

[`to-human`](../output-styles/to-human.md), selected with `"outputStyle": "doperpowers:to-human"`, is for a session whose human reads a report instead of the transcript. The agent sends every message through `mcp__to-human__message`, opens with a critical notice when work was lost, degraded or blocked, explains its implementation choices briefly, and asks through the async question tool.

## sminos

The project family, standalone: nothing of doperpowers' is needed for it to run. Its [README](../sminos/README.md) covers installation and where everything lives.

| Part | What it does |
|---|---|
| [`sminos` skill and CLI](../sminos/skills/sminos/SKILL.md) | `sminos` on every session's PATH. Who is here (`list`, `find`, which asks a small model which sessions across the org are best placed to answer a question in plain words, `who`, whose `who @<session>` shows a session's summary of what it is doing, has made and waits on; `list` adds each channel the caller is in), speaking (`say`, which wakes a stopped session in the background; in a channel, `say --in <channel>`, `@<channel>/<alias>` or `say --in <channel> "@all …"`, a member's messages carrying a reply line through the channel, a non-member's through its own project, a person's post none), channels of threads from several projects (`channel create`, `add`, `show`, and `lead`, the thread a person's untagged post goes to), driving another session (`watch`, `steer`, `interrupt`, `answer`, `decide`, `model`, `compact`), spawning and retiring background sessions (`spawn`, on this machine or, with `--on`, on a devcloud VM), sending one with its work under way to another machine (`move`, `moves`), and a project's and machine's setup |
| [`manager` skill](../sminos/skills/manager/SKILL.md) | *Manual* (`/sminos:manager`). A read-only manager session: follows the sessions you name and tells you what they need from you and what you missed, in a ledger |
| bridge | Makes a session watchable and steerable from outside it: its live stream for a reader, its control for a client |
| mod tools | Top-level `SpawnThread`, `MessageAgent` (replacing native `SendMessage` across local subagents and sminos peers/channels), `AgentRegistry` (replacing `ListAgents`), `ListEnv`, `SearchThreads`, and `StopThread` tools when function hooks are enabled |
| subagents left behind | A session moved to the background, or whose process was restarted, starts by naming its subagents at work that Claude Code did not go on with; `MessageAgent` to one brings it back with its context |
| ask tool | `mcp__sminos__AskUserQuestion`: where a page or app to answer on is running (a registered surface), the session's question sheet, up to twenty questions a call that the human answers apart from the conversation, in any order, and the agent revises or withdraws; elsewhere, or with `SMINOS_QUESTION_SHEET` off, the built-in question tool plus `async`. Either way a session asks and keeps working |
| address | Ends every commit and PR a session writes with its `Sminos-Session:` line, which `sminos who` reads back |
| backtick guard | Refuses a Bash call that would hand `sminos` a backtick the shell runs (a code span in a double-quoted message), and says how to send the text verbatim on stdin |
| task board | `sminos task`: a session assigns the human a task (blocking, needed, optional) and goes on; the human lists, reads, comments, completes, declines or defers it from a terminal, and any session that has done a task's act marks it done or reopens it; of each such act the asker is told at once by a notice (a stopped thread woken as the human chose), and its next start names it again, a `/clear`'s successor included; the human's reopen and dismissal (a task closed as done already), and a session's done or reopen of its own task, tell nobody; a subagent's task names the subagent, and a session's terminal counts its open tasks above the prompt and raises a notification for a new blocking one |
| threads view | A session's person sees the threads it spawned: a line above the prompt (`threads: reviewer busy · mini/builder idle · 1 stopped`) while any is not retired, and `/threads` (or a press on the line) opens a pane with each one's machine, state, what it works on and its last exchange with the session, where the person messages, halts or retires it, or opens its transcript |
| clear | Records the session a `/clear` left, so the new session takes its alias and the one left goes by its short id |
| names | Renames a session with a generated name after what it is in charge of, its line (and its summary) derived again at every compaction |
| daemon | Syncs a project's log across machines, through a git mirror or the desk hub (over RL10, through the machine's MAWS endpoint) |

## task

The `task` command (`task/`): tickets on a repository's GitHub board, and the verbs of sminos's task board for the human (`task assign-human`, `task list --human`, …), which run `sminos task`.

| Skill | What it does |
|---|---|
| [`tickets`](../task/skills/tickets/SKILL.md) | The ticket board, a repository's backlog in its GitHub issues: what its labels, claims and record block mean, what the `task` verbs do and refuse, and what is trusted on a public board |
| [`human-tasks`](../task/skills/human-tasks/SKILL.md) | The human's task board: where an act only the human can do goes, its classes, the verbs that assign and change one, and how what they did comes back |

## to-human

The report view for sessions under the `to-human` output style; it installs `sminos` with it.

| Part | What it does |
|---|---|
| message tool | `mcp__to-human__message`: how a message reaches the human, mid-turn or at the turn's end; `final: true` ends the turn with no request after it. A subagent's message shows in the main session's report, headed by the subagent's task, and the main session's model never sees it |
| inbox | Opt-in unread tracking (off by default via `ENABLE_INBOX_READS=0`; set `ENABLE_INBOX_READS=1` or toggle per session with `/inbox [on|off|status]`): above the prompt, `N unread messages · [ read all ] [ next ]` (on an empty prompt, Enter and ctrl+L; next brings each unread one into view in turn); on each message, `[ read ]`; your next prompt reads the main session's messages before it. On a subagent's message, `[ reply ]` is always available and turns the prompt to that subagent (Enter sends, Esc cancels); a finished one is resumed with your reply |
| `/inbox` | Toggles or sets inbox unread tracking for the current session (`/inbox [on|off|status]`, persisted across reloads and `/resume`) |
| report view | Folds each response to its messages and the working record (tool calls, scratch notes, other sessions' messages) behind one button per stretch, which reads the newest tool call while the stretch runs and a one-line summary of it (by Haiku) once it closed; `TO_HUMAN_FOLD_SUMMARIES=off` in the settings' `env` stops new summaries |
| pictures | A message that links a local image file (`[shot](/abs/shot.png)` or `![shot](...)`) shows the picture under it, up to 60 columns wide, in a terminal that draws images (kitty, Ghostty, iTerm2 3.5+; tmux with `allow-passthrough`) and on the desktop. A format other than PNG is converted once by macOS's `sips` into `to-human/images/` in the configuration directory |
| `/to-human-dump` | Writes the report view's state (its rows' order, kinds and places, its unfolded runs, the versions) to a file under `to-human/dumps/` in the configuration directory, for a fold drawn wrong |
| edit folding | A run of file edits draws as one line, `Edited build.py +3 -1, created notes.md +12 ›`, unfolding on a click |
| spawn lines | In the report, subagents started one after another draw as one line naming their tasks, `∷ Spawned 2 subagents: Check the links, Draw the map ›`, and threads as another with each one's model, effort and machine, `∷ Spawned 1 thread: docs-audit · opus · high · mini ›`, unfolding on a click. Several subagents of one response keep Claude Code's own list |
| compaction line | A compaction draws as one line, `Compacted: 439k → 38k` |
| notifications | Each message raises a notification through your own notification hooks |
| reminder | Puts the rule for sending back in front of the model in long contexts |

## antigravity

Opt-in sibling plugin that runs Gemini 4 Neon through unmodified Google Antigravity ACP (`agy acp`): both as native `antigravity:neon` subagents (`Agent`, `SendMessage`, `TaskStop`, `isolation: "worktree"`, `-p` mode, nested subagents) and as a main-session `/model` option (`Gemini 4 Neon (ACP)`), using one unified `turn.step` bridge with a custom `--agent claude-host-neon` allowlist that hides competing built-in subagent/swarm/question/schedule tools while exposing Claude's `Bash` (`claude_bash`), `CLAUDE.md` (root + nested), and allowed Claude-host extensions (`Agent`, `SendMessage`, `TaskStop`, `ListAgents`, `Skill`, `Workflow`, `Monitor`, `Cron*`, `ScheduleWakeup`, `PushNotification`, `ReportFindings`, Plan-mode tools, `AskUserQuestion`, `to-human` message, and session `mcp__*` tools/resources) over a loopback HTTP MCP bridge with live ACP mid-turn steering and mid-turn auto-compaction. Requires `agy` on `PATH` and `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`; see [`antigravity/CLAUDE.md`](../antigravity/CLAUDE.md).

## Not loaded by any harness

- [`application-agents/triaging-feedback/`](../application-agents/triaging-feedback/): turns product feedback into grounded board tickets; deployed separately, none runs today.
- [`archive/`](../archive/): retired skills and agents, kept for reference with a note on where their surviving rules went.
- The old board scripts' skill, `issue-tracker`, with the board's automatic dispatch (the sweep, the dispatchers, the worker protocols), dormant since [2026-10-18](doperpowers/specs/2026-10-18-board-dispatch-dormant.md), is in [`archive/issue-tracker/`](../archive/issue-tracker/); the `task` plugin replaced it.
