# The texts (X6; the execution document's §5; from version 6, B6's §24; from version 7, B7's §30; from version
8, B8's §39; from version 9, B8's §44)

Every text the board writes for an agent is built from these fixed words, a task's id, the outcome's word, a
subagent's id, in the notice's second and third forms the human's own words for the act, and in the third how many
files they attached, and nothing else: no title, no body, no agent's comment, no subagent's name, no alias, no
file's name (D5). Nothing a session wrote, its note on a done or its comment on a reopen, is in any text.
`texts.examples.json` holds an example of each form, with the fields it was built from (a notice's: the outcome's
kind, its text as `words`, the form its door marked as `outcomeForm`, null where it marked none, and for the third
form `attached`, how many files the outcome holds, for the fourth `until`, the day its `deferred` names, null for
none; for the fifth and the sixth `by`, the closer the outcome names).

    id      = "t" pos
    pos     = %x31-39 *DIGIT                       ; a positive integer, no leading zero, no cap
    word    = "marked " id " done" / "declined " id / "commented on " id
    agent   = 1*128( ALPHA / DIGIT / "_" / "." / "@" / "-" )

## The notice (from the program `tasks`)

A notice takes the form its outcome carries: the fifth for an outcome whose `form` is 5, whose `kind` is `done` and
whose `by` reads as a closer, which a door of version 9 on makes for a done another session made; the sixth for one
whose `form` is 6, whose `kind` is `comment` and whose `by` reads, made for a reopen another session made; one marked
5 or 6 that fails either is told in the first form, in its kind's words. Else the fourth for an outcome whose
`form` is 4, which every door of the set's version 8 on marks on the outcome of a deferral, where its `deferred` is
`{"until": ...}`, a date or null (one marked 4 whose `deferred` does not read is told in the first form, in its kind's words); the third for an outcome
whose `form` is 3, which every door of the
set's version 7 on marks on the outcome of an act that carries files, where its `files` are a list of 1 to 8
records (one marked 3 whose files do not read is told in the second); the second for an outcome whose `form` is 2,
which every door of version 6 on marks on any other outcome it makes; the first for any other, an outcome a door
before version 6 made, when a note stayed on the machine, whoever sends it and whenever (a sending left due across an
upgrade, the daemon's hourly duty, a `tell`). A sender of a version before 7 tells an outcome of form 3 in the first
form, and one before 8 an outcome of form 4 likewise, as a comment; one before 9 an outcome of form 5 as the
human's done and one of form 6 as the human's comment, in the first form: less, never more.

### The fifth and the sixth form (`[tasks v5]`, `[tasks v6]`)

    notice-5  = "[tasks v5] Another session marked " id " done, " clause ". Its note is in the task: sminos task show " id
    notice-6  = "[tasks v6] Another session reopened " id ", " clause ". Its comment is in the task: sminos task show " id
    clause: the second form's (below)

Neither quotes anything a session wrote nor names the session: a notice is written with the machine's reach, not the
closing session's, and a subagent is handed it under the desk's line (the composite's D5). The note and the comment
are read in the task. A reader recognizes each (as the second's, below; its one group is the task's id):

    ^\[tasks v5\] Another session marked (t[1-9][0-9]*) done, a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)\. Its note is in the task: sminos task show \1$

    ^\[tasks v6\] Another session reopened (t[1-9][0-9]*), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)\. Its comment is in the task: sminos task show \1$

### The fourth form (`[tasks v4]`)

    notice-4  = "[tasks v4] The human " word-4 ", " clause said " It stays open." tail
    word-4    = "deferred " id " until " day  /  "deferred " id " with no date"
    day       = 4DIGIT "-" 2DIGIT "-" 2DIGIT                ; the outcome's `deferred.until`, as stored
    clause, said, tail, words: the second form's (below)

The day is written as the line carried it: the composer has no locale. "It stays open." follows the words, since a
deferral could otherwise pass for a refusal. A reader recognizes one of the fourth form (as the second's, below; its
first group is the task's id, its second the day, absent for a deferral with no date):

    ^\[tasks v4\] The human deferred (t[1-9][0-9]*) (?:until ([0-9]{4}-[0-9]{2}-[0-9]{2})|with no date), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)(?:\. It stays open\. The task whole|: \"(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})+\"\. It stays open\. The task whole|: \"(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})*\u2026\"\. It stays open\. Their words are cut here; the rest is in the task): sminos task show \1$

The pattern cannot say that the day is one the calendar has: a reader that relies on the day checks it after the
match, as it checks the words (below). The composer writes none that is not (an outcome whose day does not read is
told in the first form).

### The third form (`[tasks v3]`)

    notice-3  = "[tasks v3] The human " word ", " clause said attached tail
    attached  = " They attached 1 file."  /  " They attached " n " files."      ; n from 2 to 8: the outcome's files
    clause, said, tail, words: the second form's (below)

The third form names no file and says nothing of one but how many; a file's name stays in the store. A comment with
a file and no words (the store's `wordless` comment, its outcome's text empty) has no quotation: `said` is ".", which
the third form alone takes for a comment; the text the store keeps on such a comment, `(1 file)`, is never `words`.
A reader recognizes one of the third form (as the second's, below; its first group is the task's id, its second
how many files):

    ^\[tasks v3\] The human (?=(?:marked|declined|commented on) (t[1-9][0-9]*)[ ,])(?=.*\. They attached ([1-8]) files?\. )(?:(?:marked \1 done|commented on \1), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned)\. They attached (?:1 file|[2-8] files)\. The task whole|(?:marked \1 done|declined \1|commented on \1), a task (?:you assigned|assigned by the conversation this one replaced at a /clear|your subagent [A-Za-z0-9_.@-]{1,128} assigned): "(?:(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})+"\. They attached (?:1 file|[2-8] files)\. The task whole|(?:[^"\\\x00-\x1f\x7f-\x9f\u2028\u2029<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]|\\["\\/bfnrt]|\\u[0-9a-f]{4})*\u2026"\. They attached (?:1 file|[2-8] files)\. Their words are cut here; the rest is in the task)): sminos task show \1$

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

### Every form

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
cut tail only after words that end in "…"; the third's the same but for a comment, which it takes with or without
words, and a count of 1 to 8. `texts.near-misses.json` holds texts close to a notice that no pattern reads. The fourth form's takes a deferral with
or without words, to a day or with none. The words of a second-form notice are the JSON string's own: a reader takes the text between
`: ` and the `.` before the tail and decodes it as JSON. What the pattern cannot say, a reader that relies on it
checks after decoding: the words are at most 1,500 code points, exactly 1,500 where the tail says they were cut,
and hold no lone surrogate (the composer writes none; the pattern lets any `\u` escape through).

## The ended line (to the log of the ended thread's project, looked up when it is written; no addressee)

    ended = "tasks: " id " was " ( "completed" / "declined" / "commented on" / "deferred" / "reopened" )
            "; the conversation that assigned it has ended. It is on the board: sminos task show " id

Another session's done is `completed`, as the human's is; another session's reopen is `reopened` (version 9).

## The start line (the SessionStart hook's, from the store)

    start      = [ count ] [ LF ] [ acted ] [ LF ] [ others ] [ LF ] [ reopened ]
                                                     ; each part when it has something to say; LF only
                                                     ; between two parts that are there
    count      = "Tasks you assigned to the human: " n " open (" n " blocking)."
    acted      = "The human acted on tasks you assigned: " named *( "; " named ) [ more ] ". Read one: sminos"
                 " task show " id
    named      = word / "deferred " id                ; "deferred" from version 8
    others     = "Other sessions marked tasks you assigned done: " id *( "; " id ) [ more ] ". Read one: sminos"
                 " task show " id                     ; from version 9
    reopened   = "Other sessions reopened tasks you assigned: " id *( "; " id ) [ more ] ". Read one: sminos"
                 " task show " id                     ; from version 9
    more       = " (and " n " more: sminos task waiting --mine)"
    n          = 1*DIGIT

The start line names the first twenty waiting outcomes of the target's tasks by the store's `seq`, and `more`
counts the rest, once, in the last sentence printed. `acted` names the human's acts among them, `others` the dones
other sessions made (form 5) and `reopened` their reopens (form 6), each by its task's id, in that order; the id
after a sentence's `Read one` is its own first. A deferral is named `deferred` and its id, with no day (version 8);
its task is open, and counted in `count`. With no part the start line is empty.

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
