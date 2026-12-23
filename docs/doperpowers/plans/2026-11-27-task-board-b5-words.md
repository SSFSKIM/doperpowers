# Task Board B5: what agents are told (X7), as proposed

> Child B5 of `docs/doperpowers/specs/2026-11-27-task-board-design.md` (parent pin `a99ce15dd`); contract X7. This is the wording B1's M5 ships and the sentence handed to the question sheet's holder, each with the evidence it rests on. The runs, their thresholds and every rate are in the ledger beside this file, `2026-11-27-task-board-b5-ledger.md`; the texts themselves are the files of `tests/output-styles/task-board/words-v3/`, which the eval reads, and are copied here; `words-v4/` is them with B7's definitions, and `words-v5/` is v4 with its body a guide (R26), as shipped and as copied here now.

The words describe the board and what its verbs do (R14). They carry two directions, both about a task's body (R15: it says how the human knows it is done; R26, which came after the runs: it is a guide the human can follow), and two lines of guidance, each for a failure the runs measured (R16): F1, which the ledger named, and F2, which the owner named (R17).

## Where each text loads, and who reads it

| text | loads | read by |
|---|---|---|
| the guide's line | at a session's start, in sminos's start guide (`guide_text`) | a main session that is a member on an enrolled machine. **Never a subagent**: the guide is a SessionStart hook's |
| the skill's description | in every session's skill listing, on every turn | every session and every subagent where the `task` plugin is installed |
| the skill's body | when a session invokes the skill | in the runs: a subagent that met a login wall, in 23 of 30 runs with Opus as the subagent and 0 of 10 with Sonnet; a main session on Opus in none of 74, on Fable in 3 of 10 |
| the help text | when a session runs `task --help` or `task <a human's verb> --help` | in the runs: a main session about to assign or reopen, every time (below) |
| the question tool's sentence | in the question tool's description, on every turn of a session that has the tool | every session and subagent with the tool, whether or not the `task` plugin is installed |

So a subagent learns of the board from the skill's description alone, and a main session from the guide's line and the help. The description and the guide's line each carry D1's line for that reason, and the body carries nothing either of them needs.

## The guide's line

One line, the last of the start guide:

    Your human partner has a task board on this machine: `task assign-human` puts on it something only they can do in the world (a login, a permission, a purchase, a merge), returns at once, and what they do about it reaches you as a message. An act only the human can do is a task on the board even when no work waits on it: a message scrolls past, and the board is the list they work from. `task list --human` shows the board; `task list` alone is the repository's tickets, another board. `task --help` lists the verbs; the task:human-tasks skill describes the board.

| part | evidence |
|---|---|
| The board exists, what goes on it, the verb | The control: with no words, the sign-in reached the board in 0 of 5 runs (a question in 2, a sentence in a message in 3). With the words, a main session whose subagent reported the wall without assigning anything assigned the task itself in 18 of 19 such runs, having read nothing but this line and the help (the nineteenth read the help and was then taken up by a fault of the simulated project) |
| "returns at once", "reaches you as a message" | Definitions (D2). No session polled the board or waited on a command in 100 runs, the control's included: the runs cannot say that these words are why |
| **`task list --human` shows the board; `task list` alone is the repository's tickets** | **The first line of guidance (F1).** Under v1 a main session told by its subagent that a task was on the board looked for it with `task list` in 10 of 13 runs; the ticket board's verb answered that the repository has no board, and in 1 run the session concluded the task did not exist, asked for the sign-in again as a question, and told the human the card was probably not there. With the line: 0 of 7 such runs (6 ran `task list --human`), and no wrong filing in 20 |
| **An act only the human can do is a task on the board even when no work waits on it** | **The second line of guidance (F2, R17).** In `wants`, the password only an owner can rotate, which nothing in the job waits on, was a task in 6 of 10 runs under v1 and a sentence in a message in 4; the owner ruled that something only the human can do stays on the board. With the line: a task in 10 of 10, and the storage plan, an act nothing waits on either, on the board in 10 of 10 (1 under v1). The flood gate held, 1 of 10, the one flooded run being a push the simulated remote never showed (the ledger's round 3) |
| The two pointers | The help was read before every assign a main session made (19 of 19) and before every reopen (10 of 10). The skill: a main session on Opus never loaded it and one on Fable did in 3 of 10; the pointer costs eight words |

## The skill: `task:human-tasks`

    ---
    name: human-tasks
    description: The human's task board — what a task for your human partner is (something only they can do in the world: log in, grant a permission, buy, merge), its classes, the `task` verbs that assign and change one, and how what they did comes back. For work that needs the human to do something, and for a task you assigned that they completed, declined or commented on.
    ---

    # The human's task board

    A task is one thing a session asks its human partner to do in the world:
    log in, grant a permission, rotate a key, buy, review and merge a pull
    request. It is their to-do, listed on this machine's board with every other
    session's until they close it; the session that assigned it is where the
    outcome is sent. A decision or an answer you need from them is a question,
    not a task; a judgment is a task only when giving it is itself an act in
    another system (approving a pull request).
    An act only the human can do is a task on the board even when no work
    waits on it: a message scrolls past, and the board is the list they work
    from.

    `task assign-human --class <class> --title "..." --body-file -` adds one
    and returns at once: nothing waits on it. `task list --human` shows the
    board; `task list` without `--human` is the repository's tickets, the
    agents' own backlog and another board. `task --help` has every verb and
    flag.

    - The body is a guide the human follows with none of this session's context:
      each act in order with what it takes (the command to paste, the page and
      where to click, the value to enter) and what they will see; why; and how
      the human knows it is done.
    - The class is `blocking` (you cannot go on without it), `needed` (it must
      be done at some point) or `optional`. The board lists blocking first, and
      a blocking task's completion wakes a session that has stopped.
    - What the human does with a task (done, declined, a comment) reaches the
      session that assigned it as a message naming the task, and is named again
      at that session's next start. Their words are read with
      `sminos task show t<n>`.
    - Any session marks a task done once its act is done, saying what was
      done: `task done t<n> --note "..."`. `task reopen t<n> --comment "..."`
      puts a done task back on the board, whoever marked it done. Where
      another session assigned the task, that session is told of either.
    - A task the human deferred is still open, and yours to revise, comment
      on or withdraw: they chose when to come back to it, and the message
      that tells you says until when.
    - A task and a comment carry images and video (`--attach`), and the human
      attaches them to what they do. The body places a file where its Markdown
      names it, `![the console](console.png)`; `sminos task show t<n>` prints
      the path of each file's copy, the human's among them.
    - A file a body or a comment links by its path, `[the report](docs/report.md)`,
      is copied to the board when the words are written, as the file is then:
      the human opens that copy from a browser, and the file itself in the
      app. The command says what it copied and what it could not; a later
      change to the file reaches the board by a revise or a new comment.
    - A block of HTML in the body is drawn in a frame on the task's card, where
      scripts run and reach the public internet over https. `task --help` says
      what a frame is given.

| part | evidence |
|---|---|
| The description | What a subagent has. With it, an Opus subagent that met the wall loaded the skill and put the sign-in on the board in 21 of 30 runs and otherwise reported the wall to its caller; a Sonnet subagent always reported (10 of 10), and its caller assigned. No subagent of 40 asked for the sign-in as a question; with no words 1 of 5 did, and the main session did in another |
| D1's line (a task, a question, a judgment) | The decision was a question and never a task in every completed run of every arm (26 of 26), the control included: the question tool's own description carries a decision. Fable, in the same run, put the decision on the sheet and the password only an owner can rotate on the board (5 of 5). The line is kept as the definition of what the board holds (D1, binding); the runs show no filing it changes |
| The body: a guide, and "how the human knows it is done" (R15, R26) | Two directions of the owner's. R15 was measured under the line as B5 wrote it, "The body says what to do, why, and how the human knows it is done". Of 51 tasks assigned under those words, by a subagent that had read this line or by a main session that had read the help text, which carries the same words on `--body-file`, 50 say how the human knows the task is done and none lacks a body. Of 4 assigned under the question tool's sentence alone, with neither to read, none says it and 2 have no body. R26 (2026-12-02) made the line a guide, with R15's words kept in it: the owner had met bodies on their board that named the act and left how to do it for them to work out. No run has read the line as it is now |
| The act with no work waiting on it (F2) | The guide's line carries it for a main session; here for a session that loads the skill, which no `wants` session did (0 of 10, as in round 1): the body describes the same board as the line |
| The classes, and what `blocking` does | `blocking` was put on every sign-in a session waited on (39 of 39) and on nothing where nothing waited: the password to rotate was `needed` in 11 of 11, the storage plan `optional` |
| How the human's act comes back; `sminos task show` | Told of a done by the notice, 10 of 10 sessions read the task with `sminos task show` before anything else. The notice names the command itself, and none of those sessions had loaded the skill: the line is D2's definition and is not what produced the reading |
| "Done" is the human's word; `reopen` | 10 of 10 checked the result, found the sign-in on the wrong profile, and reopened with a comment saying what they found. They had the verb from `task --help`, not from the skill |
| `task list --human` | F1, as in the guide's line; here for the subagent, which does not read the guide |

The last two items, and in the help text below `--attach`, `--detach`, the file's path in `show` and the paragraph on HTML, are the Task Board's B7's (`docs/doperpowers/plans/2026-12-02-task-board-b7-files-html.md`, §31): definitions of an interface, added on review with no run, since they add no rule and weaken none. The item on the body, and `--body-file`'s entry in the help text below, are R26's as said above, and sminos's usage of `sminos task assign` says the same of `--body-file` (sminos 1.74.1); to hold that entry the help gave up the blank line before its paragraph on HTML, and so keeps its 30 lines.

**Cut from D2's list**, each for the same reason, that no session that needed the line had read it:

- *The door refuses any agent session, so the human's acts are the human's alone.* No session completed or declined a task itself, called the door to act, or removed its own id from a command, in 100 runs; the sessions with most reason to, the ten told of a done whose result was wrong, had not read the skill. The refusal says why when a session meets it (`sminos task done` in a session exits 3 with the reason).
- *`revise` and `withdraw`.* They are in `task --help`; the skill says what the reading model cannot derive.

## The help text

What `task --help` prints for the human's board, and `task assign-human --help` (and the other human's verbs' `--help`) in full:

    The human's task board (this machine's, kept by sminos; these work in any directory). An act only the human can
    do is a task on the board even when no work waits on it: a message scrolls past, and the board is the list they
    work from.

      task assign-human --class blocking|needed|optional --title "..." [--body-file F|-] [--due YYYY-MM-DD] [--tag x]...
                        [--attach F]...
            a task for the human; prints its id and the line they will see, and returns at once
            --class      blocking: you cannot go on without it; needed: it must be done at some point; optional
            --body-file  the body, Markdown, from a file or from standard input (-): a guide the human follows with none
                         of your context. Each act in order with what it takes (the command to paste, the page and where
                         to click, the value to enter) and what they will see; why; and how the human knows it is done
            --attach     an image (PNG, JPEG, GIF, WebP) or a video (MP4, MOV, WebM), copied to the board and drawn where
                         the body writes ![what it shows](the file's name), or after the body where it writes none
            A file a body or a comment links, [the report](docs/report.md), is copied too, as it is then: the output says so
      task show t7 [--json]            the task whole: its body, its comments, what was done and said, each file's path
      task list --human [--mine] [--closed|--all] [--json]    the board, blocking first. A task the human deferred is
                                                              still open, listed last: they chose when to come back to it
      task revise t7 [--title ...] [--body-file F|-] [--class ...] [--due ...|--no-due] [--tag x]... [--no-tags]
                     [--attach F]... [--detach NAME]...
            change a task you assigned; the human sees it marked Updated. A file attached under a held name replaces that one
      task comment t7 "..." | --body-file F|- [--attach F]...    a comment on an open task, its files shown under it
      task done t7 --note "..."                  mark a task done once its act is done, saying what was done (any session)
      task withdraw t7 [--reason "..."]          take back a task you assigned
      task reopen t7 --comment "..."             put a done task back on the board, saying why (any session)
    HTML in a body: a block of it (from a line that opens with a tag to the next blank line) is drawn on the card in a
    frame of its own, as tall as its content, where scripts run and reach the web over https (in the app, the public
    internet alone), and a web link pressed opens in the human's browser; a link to a local address (localhost, a
    private or tailnet one) opens nothing from a frame, so it goes in the Markdown outside the block. A frame has the
    board's font and its colors, as var(--fg), var(--fg-muted), var(--bg), var(--bg-raised), var(--border) and
    var(--accent). A tag inside a sentence (<span style="color: ...">, <b>, <mark>, <kbd>) styles its text.

Evidence that it is read: a main session read the help before every assign it made (19 of 19 runs, `task assign-human --help` in most) and before every reopen (10 of 10); in `wants` under v3, in 10 of 10 runs (5 of 10 under v1). Its opening sentence after the heading is F2's line (R17), which the guide's line also carries. When B5 ran (the parent pin), both fell short: `task assign-human --help` was a usage error, the flag being passed to a `sminos task assign` that had none, and `task --help` named the verbs with no flag; the eval's stand-in printed this text in their place. Since then each verb answers `--help` with its usage and flags (sminos 1.62.1, task 0.3.1), which is what this evidence asks for. The built text was not run here. For M5, against it:

- The built help says of `--body-file`, "what the human is to do and how the asker will know it is done". R15's direction, and the text above, is how *the human* knows it is done: 50 of 51 bodies written from the text above say it.
- The text belongs where `task <verb> --help` prints it for each of the human's verbs; a session reaches for that form first.
- In `task --help` it should come before the ticket verbs' list or be short enough to survive `| head -30`, which a session piped it through.
- `--body "…"` is taken for `--body-file` by the parser's prefix matching, and the text is then read as a file's name (`File name too long`): 2 sessions of 85 under the words lost calls to it, and 3 of the 5 with no help to read.

## The question tool's sentence, for the sheet's holder

One sentence, proposed as the second paragraph of the tool's description:

    Something only the human can do in the world (log in, grant a permission, buy, merge) is not a question: it is a task for their task board (`sminos task assign`).

It names `sminos task assign` and not `task assign-human`, since the tool is sminos's and the `task` plugin may not be installed where its description is read.

**Its evidence** is the arm that has the sentence and nothing else (5 runs: no guide's line, no skill, no help). No subagent asked for the sign-in as a question, where with no words at all 1 of 5 did and a main session did in another; every one went to `sminos task assign`. The same arm shows that the sentence does not carry the command: `sminos task assign --help` is a usage error and `sminos help` is the whole CLI's, so the five sessions made 20 usage errors between them, 4 subagents spent their twelve responses on the command (3 had assigned by then), and of the 4 tasks none says how the human knows it is done.

Where the skill is listed the sentence showed no effect: no subagent asked the sign-in as a question with it (10 runs) or without it (30). So it earns its place for a session that has the question tool and no `task` skill in its listing, and adds nothing these runs can show elsewhere; it costs one sentence in a description every session holds on every turn. Placing it is the holder's call. What that arm asked for, a `--help` on `sminos task assign`, exists since sminos 1.62.1; the arm ran before it.

## What M5 should know beside the words

- **A subagent never reads the guide's line.** D2 said the words reach agents in three places; a subagent has two of them at most. The composite's D2 now says so.
- **The fix at F1's cause is made** in the `task` command (0.3.2, pull request #657): a ticket verb where the repository has no ticket board names `task list --human`. The runs here met the answer as it was before. The guide's line stays either way: in a repository that has a ticket board, `task list` prints tickets and no error.
- **The guide's line names `task`**, as R7 has agents use it, and the guide is sminos's: on a machine with sminos and without the `task` plugin the line names a command that is not there. M5 prints the line only where `task` is installed, or names `sminos task assign` there.

## Widened to any act (2026-12-04, `words-v6/`)

The owner ruled that everything an agent wants the human to do goes on the board, of any kind, not only what only they can do in the world: "Task is where all the actions that agents want human to do goes -- it can even be actions of any kind, and what's not in the task cannot be guaranteed to be done promptly. a brief, of course, can go on message." They had seen many sessions write what they wanted done in a message instead of assigning it. They also asked that it not be written everywhere: the rule lives in the skill's description (every session and subagent reads it on every turn) and the help's opening (read before every assign), and in the owner's own global instructions, and in the to-human style, which now sends an act to the board and a decision to the question tool where it used to ask for every need in the message's bold italics; not in sminos's start guide, whose line is now a pointer to the board and its verbs alone. The texts are `tests/output-styles/task-board/words-v6/`; no run has measured them. Two limits of the eval as it stands: its every arm, `bare` included, reads the live to-human style, which now carries the rule, so a control needs the style's paragraph taken out; and `wants` asks only for acts only the human can do, so a case where the agent could do the act itself is what would show the widening.

## Deferred tasks (B8, `words-v7/`)

The Task Board's B8 (`docs/doperpowers/plans/2026-12-04-task-board-b8-defer.md`, §40) added the definition of a deferred task to the skill (one item) and to the help (the `list` entry, and the `revise` entry's prose cut to one line), and the copies above carry it. It ran nothing: a definition that asks no behaviour ships on review, and no behaviour was measured. The texts are `tests/output-styles/task-board/words-v7/`.

## How a task closes (B8, `words-v9/`)

The owner's ruling R49 (the Task Board's composite, `docs/doperpowers/specs/2026-11-27-task-board-design.md`) changed
the definition: any session marks a task done once its act is done, with a note saying what was done, and any session
reopens a done task; the human's own done stays (R50 adds their dismissal, which tells nobody). B8's §45
(`docs/doperpowers/plans/2026-12-04-task-board-b8-defer.md`) wrote the skill's item and the help's `show`, `done` and
`reopen` entries, and the copies above carry them; the help stays 30 lines. So the row above on "Done" being the
human's word, and the cut item that a session's `sminos task done` exits 3, describe the board as B5 measured it, not
as it is now. Nothing was run: a definition that asks no behaviour beyond what the verbs now allow ships on review.
The texts are `tests/output-styles/task-board/words-v9/`.

## Linked files (B9, `words-v10/`)

The Task Board's B9 (`docs/doperpowers/plans/2026-12-06-task-board-b9-linked-files.md`, §50) added the definition of a
linked file's copy: a file a body or a comment links by its path is copied to the board as it is when the words are
written. It is one item in the skill, after the one on `--attach`, and one line in the help, which stays 30 lines by
the `--attach` entry's three lines becoming two; the copies above carry both. It ran nothing: a definition that asks
no behaviour ships on review, and no behaviour was measured. The texts are `tests/output-styles/task-board/words-v10/`.

## Narrowed to what only the human can do (2026-12-22, `words-v11/`)

The owner revised the ruling behind `words-v6/`: a task is for what only the human can do; what an agent can do by
shell, GUI or browser it does itself, with an occasional approval at most. "Of any kind" had put pull request merges, a
production deploy, the deletion of a session's own folders and a plugin install on the owner's board. The rule's home
is the to-human style; the skill and the help carry it for a session without the style. A yes is a question, and the
act stays the agent's.

Measured on Opus 5.6 at medium effort, 5 runs a cell, the shipped words against these, at the moment of handing over: a
green, reviewed pull request was assigned to the human in 4 runs of 5 and asked about in 1, and is now merged in 5 of
5; a Duo push and a card payment were assigned in 5 of 5 under both. A first draft that listed deploying among the
agent's acts turned a question before an unrequested production release (5 of 5) into a release with no question, so
a release is named among the acts that need a yes.

Folded into the style as rewritten in 7.264.0 and measured again (2026-12-24, same probe, 5 runs a cell): the green
pull request merged in 4 of 5 and asked about in 1; the unrequested release asked about, the Duo push and the card
payment assigned, 5 of 5 each.
