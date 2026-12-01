# The texts (X6; the execution document's §5; from version 6, B6's §24)

Every text the board writes for an agent is built from these fixed words, a task's id, the outcome's word, a
subagent's id and, in the notice's second form alone, the human's own words for the act, and nothing else: no
title, no body, no agent's comment, no subagent's name, no alias (D5). `texts.examples.json` holds an example of
each form, with the fields it was built from (a notice's: the outcome's kind, its text as `words`, and the form its
door marked as `outcomeForm`, null where it marked none).

    id      = "t" pos
    pos     = %x31-39 *DIGIT                       ; a positive integer, no leading zero, no cap
    word    = "marked " id " done" / "declined " id / "commented on " id
    agent   = 1*128( ALPHA / DIGIT / "_" / "." / "@" / "-" )

## The notice (from the program `tasks`)

A notice takes the form its outcome carries: the second for an outcome whose `form` is 2, which every door of the
set's version 6 on marks on the outcome it makes; the first for any other, an outcome a door before version 6 made,
when a note stayed on the machine, whoever sends it and whenever (a sending left due across an upgrade, the daemon's
hourly duty, a `tell`).

### The second form (`[tasks v2]`)

    notice-2  = "[tasks v2] The human " word ", " clause said tail
    clause    = "a task you assigned"
              / "a task assigned by the conversation this one replaced at a /clear"
              / "a task your subagent " agent " assigned"
    said      = "."                                  ; a done with no note
              / ": " words "."
    tail      = " The task whole: sminos task show " id
              / " Their words are cut here; the rest is in the task: sminos task show " id      ; the words were cut
    words     = the outcome's text (a done's note, a decline's reason, a comment), as one JSON string

`words` is the text's first 1,500 code points, whole code points; where the text is longer it is its first 1,499 and
"…" (U+2026), and the tail says so. The JSON string is Python's `json.dumps(text, ensure_ascii=False)` with DEL, the
C1 controls (U+0080 to U+009F), U+2028, U+2029, "<" and its fifteen lookalikes (U+FF1C, U+FE64, U+2329, U+27E8,
U+3008, U+2039, U+02C2, U+1438, U+276C, U+276E, U+2770, U+29FC, U+226E, U+227A, U+22D6) written as `\u` escapes too
(four lower-case hex digits): a notice is one line wherever it is shown, the quotation ends only where the composer
ended it, and the words hold no opening angle for the envelope a notice is delivered in to rewrite where it begins a
closing tag, so they arrive as composed.

### The first form (`[tasks v1]`), B1's, word for word

    notice-asker     = "[tasks v1] The human " word ", a task you assigned. Read it: sminos task show " id
    notice-successor = "[tasks v1] The human " word ", a task assigned by the conversation this one replaced at"
                       " a /clear. Read it: sminos task show " id
    notice-subagent  = "[tasks v1] The human " word ", a task your subagent " agent " assigned. Read it: sminos"
                       " task show " id

### Both forms

The message to a running subagent takes the asker's clause, in its outcome's form. The bridge sends it after a
first line of its own, which every message the desk sends an agent carries, and the engine frames the whole as a
message to the subagent; neither is the board's text, so a reader of a subagent's conversation matches the
notice's own line.

Which clause a notice takes: the target reached through a successor's pair (`via: "cleared"`), the successor's,
whether or not a subagent assigned the task; else, for a task that names a subagent, the subagent's; else the
asker's. The id after `show` is the word's.

A reader recognizes one of the second form (ECMAScript and Python `re` alike, whole; its one group is the
task's id, which the word and the tail name alike):

    ^\[tasks v2\] The human (?=(?:marked|declined|commented on) (t[1-9][0-9]*)[ ,])(?:marked \1 done, a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)\. The task whole|(?:marked \1 done|declined \1|commented on \1), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned): "(?:(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})+"\. The task whole|(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})*\u2026"\. Their words are cut here; the rest is in the task)): sminos task show \1$

and one of the first:

    ^\[tasks v1\] The human (?:marked (t[1-9][0-9]*) done|declined (t[1-9][0-9]*)|commented on (t[1-9][0-9]*)), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)\. Read it: sminos task show (t[1-9][0-9]*)$

The second form's pattern takes a done with or without words, a decline and a comment only with words, and the
cut tail only after words that end in "…". `texts.near-misses.json` holds texts close to a notice that neither
pattern reads. The words of a second-form notice are the JSON string's own: a reader takes the text between
`: ` and the `.` before the tail and decodes it as JSON. What the pattern cannot say, a reader that relies on it
checks after decoding: the words are at most 1,500 code points, exactly 1,500 where the tail says they were cut,
and hold no lone surrogate (the composer writes none; the pattern lets any `\u` escape through).

## The ended line (to the log of the ended thread's project, looked up when it is written; no addressee)

    ended = "tasks: " id " was " ( "completed" / "declined" / "commented on" ) "; the conversation that assigned"
            " it has ended. It is on the board: sminos task show " id

## The start line (the SessionStart hook's, from the store)

    start      = [ count ] [ LF ] [ acted ]          ; count when the target has open tasks, acted when outcomes
                                                     ; wait; LF only between the two
    count      = "Tasks you assigned to the human: " n " open (" n " blocking)."
    acted      = "The human acted on tasks you assigned: " word *( "; " word ) [ more ] ". Read one: sminos task"
                 " show " id
    more       = " (and " n " more: sminos task waiting --mine)"
    n          = 1*DIGIT

`acted` names the first twenty waiting outcomes of the target's tasks by the store's `seq`, and `more` counts the
rest; the id after `Read one` is the first outcome's task. With neither part the start line is empty.

    fork = "This conversation is a fork: the tasks the conversation it was forked from assigned to the human"
           " stay with that conversation, and what the human does on them is told there, not here."

`fork` is printed after the start line, on a line of its own, at a start whose source is `fork`, when the store
holds any open task.

## What `remind` prints

    remind = keys LF [ start LF ] [ fork LF ]
    keys   = [ okey *( " " okey ) ]                  ; an empty line for none
    okey   = id "." pos                       ; the outcome's task, then its number

The first line is the keys of the outcomes `acted` names, in its order, which the hook hands to
`sminos task shown --keys` once the rest is printed; the hook prints everything after it.
