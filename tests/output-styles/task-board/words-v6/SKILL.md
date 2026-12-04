---
name: human-tasks
description: The human's task board, where everything you want your human partner to do goes — any act, from a login, a permission or a purchase to a review, a merge or a check on their phone; what is not on it is not guaranteed to be done soon. What a task is, its classes, the `task` verbs that assign and change one, and how what they did comes back. For work that needs the human to do anything, and for a task you assigned that they completed, declined or commented on.
---

# The human's task board

A task is one thing a session asks its human partner to do: log in, grant
a permission, rotate a key, buy, review and merge a pull request, try
something on their phone, or any other act. It is their to-do, listed on
this machine's board with every other session's until they close it; the
session that assigned it is where the outcome is sent. A decision or an
answer you need from them is a question, not a task; a judgment is a task
only when giving it is itself an act in another system (approving a pull
request).

Everything you want the human to do goes on the board, even when no work
waits on it. What is not on the board is not guaranteed to be done soon: a
message scrolls past, and the board is the list they work from. The task is
the whole ask, so a message to the human names it in a line ("t12 is on
your board: rotate the deploy key") and does not repeat its steps.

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
- "Done" is the human's word about their step. `task reopen t<n> --comment
  "..."` puts a done task back on the board.
- A task and a comment carry images and video (`--attach`), and the human
  attaches them to what they do. The body places a file where its Markdown
  names it, `![the console](console.png)`; `sminos task show t<n>` prints
  the path of each file's copy, the human's among them.
- A block of HTML in the body is drawn in a frame on the task's card, where
  scripts run and reach the public internet over https. `task --help` says
  what a frame is given.
