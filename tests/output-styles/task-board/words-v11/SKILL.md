---
name: human-tasks
description: The human's task board — where an act only your human partner can do goes (a password or two-factor push, a purchase, a hand on hardware, a check by their own eyes); what you can do by shell, browser or GUI is yours to do. Task classes, task verbs for assigning/revising/closing tasks, attachments, and handling their responses.
---

# The human's task board

A task is one act that only your human partner can do: type a password or
approve a two-factor push, pay, plug something in, try something on their
phone, judge how something looks. It is their to-do, listed on this
machine's board with every other session's until they close it; the session
that assigned it is where the outcome is sent.

Before assigning one, try the act: the shell, the browser with their
sign-ins, a machine's GUI and ssh to their other machines reach most of what
looks like theirs, and each task handed over for convenience costs them the
attention the board exists to protect. Merging a pull request, installing,
deleting what you made and reading a console are acts of yours. Where one
needs their yes first (a production release, say), the yes is a question, and the act stays
yours once they give it; a call the permission check denied is appealed or
asked about in the same way. Where part of a job is theirs, do the rest and
assign that part.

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
