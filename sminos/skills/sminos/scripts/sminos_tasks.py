"""The Task Board: the store of what sessions asked the human to do, its commands, the door, the start line
(child B1 of docs/doperpowers/specs/2026-11-27-task-board-design.md; execution document
docs/doperpowers/plans/2026-11-27-task-board-b1.md, §1 to §3 and §5, its M1; child B6's times, the human's reopen
and the notice's second form, docs/doperpowers/plans/2026-12-01-task-board-b6-times-reopen-sort.md, §23 and §24;
child B7's files and the notice's third form, docs/doperpowers/plans/2026-12-02-task-board-b7-files-html.md, §29
and §30, whose copies, bounds, staging and sweep are in sminos_task_files).

One store a machine, $SMINOS_HOME/tasks/state.json (X1), written only by the commands here, each change one step:
take tasks/.lock (an exclusive flock, 10 s, the file never unlinked), read the store, refuse a newer `version`,
change the parsed object in place, replace it whole (a synced temporary file in tasks/ and os.replace), let go;
`seq` + 1 when anything changed. The lock is a leaf: whoever holds it takes no other lock of sminos's, reads thread
records only through reads that write nothing (member_row and the threads' module's getters), and appends to no
log. A reader takes no lock and writes nothing. What another repository reads is the published set,
sminos/types/tasks/, written by sminos/tests/tasks-contract.gen.py and never by this module.

    asker_of(session, agent=None) -> {thread, session, alias, agent}
    target_of(store, task, memo=None) -> {session, thread, project, state, runner, wake, why, via}
    target_session(store, task, memo=None) -> session  # target_of's session alone, without its dear reads
    is_asker(store, task, session, memo=None) -> bool
    keeps(thread, period, now=None, store=None) -> str | None     # why the three-day rule leaves a thread (D7; child B1a)
    cleared(left, begun, wait=LOCK_WAIT) -> None      # a witnessed /clear's pair, before the alias is released
    bind(store, session) -> bool                      # in place: binds the pairs naming this session to its thread
    bind_step(session, wait=LOCK_WAIT) -> None        # the same as a step of its own, when one waits
    apply_line(line, memo=None) -> verdict            # one of the door's lines, checked, in a step of its own
    kept_answer(store, line) -> verdict | None        # what the door keeps for a line, applying nothing (`kept`)
    press_of(x), acted_at(x)                          # when the act a record is of was pressed, and its time as told
    settle_made(told, task id, key, target)           # the sending of an outcome a step just made (door_line's, B8)
    closer_of(session), closer_reads(x), closing_entry(x)   # who closed a task, and its one shape (B8's §43)
    notice_text(clause, task id, outcome, agent=None) # the notice, in the form its outcome carries (X6; B6's §24)
    ended_line, start_line                            # §5's texts, word for word (X6)
    changed_at(task) -> time                          # when the task last changed, as the readers give it (W1)
    delivery_of(outcome, memo=None) -> dict | None    # what became of its notice, judged at the read (B10's §53)
    send(task id, key, memo=None) -> bool             # resolves an outcome's due sending (M2)
    tell_agent(session, agent id, text) -> "queued" | "refused:<why>" | "unanswered"
    resolve_due(older=DUE_AFTER) -> [problem]         # every sending due longer than that, as any door call begins
    hourly() -> [problem]                             # the daemon's hourly duty: due sendings, pairs, the prune
    board_of(now=None) -> {"url"} | None              # the board's address, from tasks/surfaces/ (X4; M4)

Telling the asker (M2). The door decides in the step that applies an act (told, §3's table): where a sending is
decided the outcome's `send` is `due` in that same replace; then, with the lock let go, `send` tells a running
subagent or writes the notice (sminos.board_notice_event) and records what it sent, the event it appended among it
(B10), or the refusal, in a step that changes the outcome only while its `send` is still `due`. What becomes of the
notice after that is sminos's delivery's, which writes nothing here: it keeps a receipt beside its own delivery
record, and the readers judge `delivery` from it at each read (delivery_of). An ended target gets the ended line in its project's log
instead (`endedLine`). A door that dies between leaves `due`, resolved by whatever next calls the door on this
machine (resolve_due) or the daemon's hourly duty, so a wake that was asked is late, not lost; two that resolve one
together can both send, and neither can wake against the human's choice, which the notice's own mark carries.

Telling again (the door's `tell`). A deliverer that brought the target up itself (MAWS, for a session it runs whose
process was gone) names the outcomes it could not be sent: in one step, each named outcome whose act asked for a wake
and with nothing appended for it, shown or not, (`send` null or `none`) gets its sending made due again and `retold`
set; the door then sends for them as for an outcome its own step made, against the target read afresh (the engine's
records read again for the step and for the sending). A `sent` or `due` sending is never reopened, so no tell appends
a second notice; a `none` may be, since nothing was appended. Being shown is no bar: a start line is context and
starts no turn, and the start hook of the session MAWS brought up may mark the keys before the tell arrives. Only the task's target, while it runs and is a member
of a project, is told again: any other line is `refused` (`not-target`, `not-running`, `not-addressable`), kept by its
key like every first verdict, with no outcome changed, so a waker that came too early asks again under a new key. The
readers give every outcome its `retold`, null where none was (a store's outcome has the field only once it is set).

When a task last changed (B6's W1). Every step that changes a task writes its own time into the task's `updatedAt`:
an assign, a revise, a comment by anyone, a done, a decline, a withdrawal, and a reopen by anyone. A `seen`, a
`shown`, a `tell`, a sending resolved, the ended line and a successor's pair record what the human looked at and whom
the board told, and write none. The field is optional in the store (a sminos before the set's version 6 writes none),
so the readers give `changed_at`: the later of the stored time and every time the task carries.

The human's reopen (B6's W2 to W4) is a line of the door naming the revision the closed card showed. It makes no
outcome, so nothing is sent, nothing is due and no start line names it; nothing sent or due for the closing is
recalled. The closing it undid is kept in the reopen's own record (`reopens[].was`), the only place a withdrawal's
reason survives. `agentSeq` and `seenSeq` are left alone: "Updated" is for what an agent changed.

A due sending carries the `seq` of the step that made it due, and a resolution records its result only over the very
`due` it read (send), so a resolver that read a sending since resolved and reopened by a tell leaves the new one
alone. An older sminos records over any `due`: one resolving the first sending while a tell reopens it can still
write its stale result over the reopened one, within that resolution's own few seconds.

Files (B7's Y1 to Y16). A task, an agent's comment and an outcome hold `files`, a list of records `{id, name,
kind, bytes}`, absent or non-empty; the readers give it always, `[]` where none, and give a human's comment the files
of its outcome. An agent's verb that attaches copies each file with no lock held and publishes the copies in its own
step, under the store's lock, so what it names is there. The human's files are staged first (`stage`, a step of
the files' module) and named by the door's line (`files`: an id and a name each); the door finds each in the act's
own step, after its other checks, and answers `refused` (`file-missing`, kept by the key) where one is not there.
An outcome with files is marked `form` 3 and told in the third form. A human's comment with files and no words is
stored with a text of the board's own, `(1 file)` or `(n files)`, marked `wordless`, its outcome's text empty, so a
surface that reads a comment's text as never empty still reads it and no notice quotes it. The hourly duty's
sweep, a step of its own after the prune's, removes a copy no task names once it is a day old.

Deferring (child B8's L1 to L11, docs/doperpowers/plans/2026-12-04-task-board-b8-defer.md, §38 and §39). The human's
`defer` puts an open task off, to a day or with no date: the task stays open at its revision and carries one record,
`deferred` (the step's seq and time, the day or null, the note, the key of its outcome). Its outcome has a comment's
kind, so every older reader knows it, says what it is by its own `deferred` and is marked `form` 4, and no comment entry
is written for it. Its wake is the line's, false where the line says nothing, whatever the class; a running asker is
told at once. Whether a deferral stands is read, never written: deferred_of, by the machine's date (today), shared by
every reader, `status` and the `undefer`. A done, a decline, a withdrawal and either reopen set `deferred` to null in
their own step, and an older writer that closed a deferred task without doing so leaves an outcome or a reopen with a
later seq, by which deferred_of passes the record over. An `undefer` sets it to null and tells nobody.

Linked copies (child B9, docs/doperpowers/plans/2026-12-06-task-board-b9-linked-files.md, §48 and §49). A body,
and an agent's comment, link files as Markdown does; assign, a revise that gives a body, an agent's comment and a
session's reopen copy each file their words link (sminos_task_links.links_in, the writer's reading) as it is then:
read in a worker the command waits for at most LINK_BY seconds from its own start (linked_copies), copied with no
lock held, and published each on its own in the step that names them (files.publish_linked), the task or the comment
gaining `links`, a record `{path, id, kind, bytes, at}` a copy. A path is resolved one part at a time, each part
asked of the privacy test before it is looked at, so nothing in a folder macOS protects is touched (links.resolve,
_privacy); the never places are held by name and by identity on a walk beneath descriptors that follows no link, so
the file read is the file checked (_copy_link, links.Guard). A copy
never refuses the write: what became of each link is said on standard error after the step and any settlement, as a
diagnostic that cannot fail the command (Links.say), its own output what it was. A revise that gives a body keeps
the record of a path whose file could not be read now; one that gives none leaves `links`. A step that fails for
want of room the copies took is made once more without them or their temporary files (step's `again`). The human's words
link nothing, and a session's done and withdrawal copy nothing and say so. The readers give `links` on every task and
comment (links_of), and the hourly sweep keeps a linked copy for as long as a `links` list names it.

How a task closes (B8's L24 to L42, §43 and §44). Inside a session, `done` is that session's own verb, a step of its
own and no line of the door (the door still refuses every session): its note is required, and the closing records
the session (`closed.by`, closer_of). Whose done it is is decided in the step by the task's target: the target's own
makes no outcome, and is kept in the task's `closings` as well, since nothing else records it once a reopen has set
`closed` to null; any other session's makes an outcome of kind `done`, marked `form` 5 and naming the session (`by`),
told by told_of as of the human's done and sent by the command itself (settle_made, as door_line sends). Inside a
session `reopen` is any session's, no longer the asker's alone; another session's makes an outcome of a comment's
kind with no words and no wake, marked `form` 6, which its comment names. The human's `dismiss` closes an open task
as done with nobody told: `closed.dismissed`, the same record in `closings`, no outcome. A closing with no `by` is
the human's. Neither notice quotes the session's words: a notice is written with the machine's reach.

A press (the hosted store's H6, this repository's #723). An act pressed where the task's machine could not be reached
waits, for days at most, and is then handed to the door. Any of the human's lines may carry `press` ({at}: when it was
pressed), and each record the act makes (the outcome, the human's comment, the closing, the reopen, the deferral)
keeps it beside its own `at` (_acted), never later than that `at`: another machine's clock can run ahead of this
one's. `at` and `seq` stay the step's own, and everything ordered, counted or ended by a time rests on them
(changed_at, _holds, closed_lately, the hourly prune, a sending's `since`), so an old press moves nothing in the record
and shortens nothing; what a person or the asker reads as the act's time is the pressed one (acted_at). It is no part
of a line's digest: the same line with a time, with another or with none is one press. A `defer` or an `undefer` may
name the deferral it was drawn over (`deferral`: its outcome's key, or null for none), and is `stale` where another
stands (_another_deferral), so a press that waited undoes no newer deferral. `kept` says what the door keeps for each
line and applies nothing.
"""

import argparse
import calendar
import datetime
import hashlib
import json
import os
import pwd
import re
import stat
import sys
import tempfile
import threading
import time
import uuid

import sminos

files = sminos.sibling_module("sminos_task_files")
links = sminos.sibling_module("sminos_task_links")

V = 1
VERSION = 1                 # the store's contract version this module writes (X1)
SET = 12                    # the published set this module implements, which every reader's answer says (X3)
FORM = 2                    # the form of the notice an outcome this door makes takes (`form`; B6's W9)
FORM_FILES = 3              # ... where the act carries files (B7's Y16)
FORM_DEFER = 4              # ... where the act is a deferral (B8's L8)
FORM_SESSION = 5            # ... where another session marked the task done (B8's L29)
FORM_REOPEN = 6             # ... where another session reopened it (B8's L42)
LOCK_WAIT = 10.0            # the store's lock, as the sheet's door waits for its own
HOOK_LOCK_WAIT = 3.0        # remind's bind is skipped past this; only a /clear's pair waits the full LOCK_WAIT
OPEN_MAX = 500
KEPT = 30 * 86400           # a closed task is listed as closed for 30 days (D3)
START_NAMED = 20            # the outcomes a start line names; the rest are counted
DUE_AFTER = 60.0            # a sending due this long is any door call's, and the hourly duty's, to resolve
TELL_WAIT_MS = 5000         # the bridge's wait for a tell: post_command's whole call stays within 10 s
LINES_MAX = 50
NOTICE_WORDS_MAX = 1500     # the human's words a notice carries, in code points, the cut's own "…" among them
LINK_BY = 15                # a command's linked copies are made by this many seconds after it began (B9's N11)
TEXT_MAX, TITLE_MAX, BODY_MAX, TAGS_MAX = 10000, 200, 20000, 8
EXIT_FAIL, EXIT_USAGE, EXIT_REFUSED, EXIT_BUSY = 1, 2, 3, 75

TASK_ID = re.compile(r"t[1-9][0-9]*")              # D2's, uncapped, wherever an id is read
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")   # stamp()'s form (§1)
OUTCOME_KEY = re.compile(r"(t[1-9][0-9]*)\.[1-9][0-9]*")
HANDLE = re.compile(r"(t[1-9][0-9]*)(?:@([1-9][0-9]*))?")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
TAG = re.compile(r"[a-z0-9-]{1,32}")
AGENT_ID = re.compile(r"[A-Za-z0-9_.@-]{1,128}")
NAME_OUT = re.compile(r"[^A-Za-z0-9_.-]+")
CLASSES = ("blocking", "needed", "optional")
SPACED = re.compile("\r\n|[\t\n\x0b\x0c\r\x85  ]")
CONTROLS = re.compile("[\x00-\x1f\x7f-\x9f]")
LINE_FIELDS = {
    "done": ("v", "key", "act", "task", "revision", "text", "wake"),
    "decline": ("v", "key", "act", "task", "revision", "text", "wake"),
    "comment": ("v", "key", "act", "task", "text", "wake"),
    "seen": ("v", "key", "act", "task", "seq"),
    "shown": ("v", "key", "act", "task", "session", "keys"),
    "tell": ("v", "key", "act", "task", "session", "keys"),
    "reopen": ("v", "key", "act", "task", "revision", "text"),
    "defer": ("v", "key", "act", "task", "revision", "text", "until", "wake"),
    "undefer": ("v", "key", "act", "task"),
    "dismiss": ("v", "key", "act", "task", "revision", "text"),
}
KIND = {"done": "done", "decline": "declined", "comment": "comment"}
FILES_ACTS = ("done", "decline", "comment")     # the acts whose line may also carry `files` (B7's Y11)
OPTIONAL_FIELDS = {     # a field a line may carry or leave out -> the acts whose line may
    "files": FILES_ACTS,
    "press": tuple(act for act in LINE_FIELDS if act not in ("shown", "tell")),   # the human's: those are a deliverer's
    "deferral": ("defer", "undefer"),
}

NOTICE = {      # the first form, B1's, word for word: an outcome made before the set's version 6
    "asker": "[tasks v1] The human %s, a task you assigned. Read it: sminos task show %s",
    "successor": "[tasks v1] The human %s, a task assigned by the conversation this one replaced at a /clear. "
                 "Read it: sminos task show %s",
    "subagent": "[tasks v1] The human %s, a task your subagent %s assigned. Read it: sminos task show %s",
}
CLAUSE = {      # the second form's clauses (B6's §24)
    "asker": "a task you assigned",
    "successor": "a task assigned by the conversation this one replaced at a /clear",
    "subagent": "a task your subagent %s assigned",
}
WHOLE = " The task whole: sminos task show %s"
CUT = " Their words are cut here; the rest is in the task: sminos task show %s"
# json.dumps leaves these as they are; the quotation writes each \u escaped: DEL, the C1 controls, U+2028 and
# U+2029 so it is one line wherever it is shown, and every opening angle the peer envelope can rewrite
# (sminos.py's _OPEN, read by its CLOSING_TAG_RE) so delivery leaves the words as composed.
ESCAPED = re.compile("[\x7f-\x9f\u2028\u2029"
                     "<\uff1c\ufe64\u2329\u27e8\u3008\u2039\u02c2\u1438\u276c\u276e\u2770\u29fc\u226e\u227a\u22d6]")

ENDED = "tasks: %s was %s; the conversation that assigned it has ended. It is on the board: sminos task show %s"
FORK = ("This conversation is a fork: the tasks the conversation it was forked from assigned to the human stay "
        "with that conversation, and what the human does on them is told there, not here.")
IN_SESSION = ("this act is the human's, and an agent's session does not make it for them: the human acts from a "
              "terminal that is no session, or from a surface (CLAUDE_CODE_SESSION_ID is set here). A session that "
              "has done a task's act marks it done with: sminos task done <id> --note \"what was done\"")
NEWER = "the store is of version %d, newer than this sminos writes (%d): update the sminos plugin"
NEEDS_SESSION = "only a session assigns and changes a task for the human (CLAUDE_CODE_SESSION_ID is not set)"


Refused = files.Refused    # a command's refusal: its exit code and what it says; the files' module raises it too


def clock():
    """Now, in epoch seconds: every step's one reading (a fixture's replay sets it)."""
    return time.time()


def stamp(t):
    """ISO-8601 in UTC with milliseconds (§1), truncated as sminos.now(ms=True) is: one millisecond count gives
    both the seconds and their fraction."""
    ms = int(t * 1000)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ms // 1000)) + ".%03dZ" % (ms % 1000)


def epoch(ts):
    """A stored time in epoch seconds; None for one that does not read."""
    m = re.fullmatch(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,6}))?Z", str(ts or ""))
    if not m:
        return None
    whole = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S"))
    return whole + (int(m.group(2)) / 10 ** len(m.group(2)) if m.group(2) else 0)


def threads():
    return sminos.threads_module()


def records():
    return sminos.sibling_module("sminos_records")


# ------------------------------------------------------------ the store


def tasks_dir():
    return os.path.join(sminos.root(), "tasks")


def state_path():
    return os.path.join(tasks_dir(), "state.json")


def lock_path():
    return os.path.join(tasks_dir(), ".lock")


def new_state():
    return {"v": V, "version": VERSION, "seq": 0, "nextId": 1, "tasks": {}, "applied": {}, "successors": {}}


def _shaped(s):
    return (isinstance(s, dict) and type(s.get("seq")) is int and type(s.get("nextId")) is int
            and type(s.get("version")) is int and isinstance(s.get("tasks"), dict)
            and isinstance(s.get("applied"), dict) and isinstance(s.get("successors"), dict))


def read_state():
    """The store as its file holds it, or None when there is none; Refused (1) for one that cannot be read. A
    replace is whole, so one read is one state."""
    try:
        with open(state_path(), "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Refused(EXIT_FAIL, "the store could not be read: %s" % e)
    try:
        state = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise Refused(EXIT_FAIL, "the store, %s, is not a store's JSON" % state_path())
    if not _shaped(state):
        raise Refused(EXIT_FAIL, "the store, %s, is not a store's JSON" % state_path())
    return state


def newer(state):
    return state["version"] > VERSION


class Step:
    """One change of the store, under its lock: `seq` is the store's at this step (the one every history entry the
    step adds carries), `at` its time; `changed` set by whatever changed the state."""

    def __init__(self, state, now):
        self.state = state
        self.now = now
        self.at = stamp(now)
        self.seq = state["seq"] + 1
        self.changed = False


def step(change, create=False, wait=LOCK_WAIT, again=None):
    """change(Step) under the store's lock, or change(None) where there is no store (and `create` is false); the
    store replaced when the step changed it. What change returns is returned. `again`: where the replace fails with
    an OSError and the store's file is what it was, again() is called, still under the lock, and the step is made
    once more over the store as it is (B9's N26: a step whose linked copies took the room its replace needed)."""
    if not create and not os.path.exists(state_path()):
        return change(None)
    d = tasks_dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    try:
        with sminos.flocked(lock_path(), lock_until=time.time() + wait):
            _leftovers(d)
            state = read_state()
            if state is not None and newer(state):
                raise Refused(EXIT_FAIL, NEWER % (state["version"], VERSION))
            if state is None:
                if not create:
                    return change(None)
                state = new_state()
            st = Step(state, clock())
            answer = change(st)
            if st.changed:
                state["seq"] = st.seq
                try:
                    _replace(state)
                except OSError:
                    if again is None:
                        raise
                    was = read_state()
                    if was is not None and was["seq"] == st.seq:
                        raise       # replaced: only what followed the replace failed
                    again()
                    state = was if was is not None else new_state()
                    st = Step(state, clock())
                    answer = change(st)
                    if st.changed:
                        state["seq"] = st.seq
                        _replace(state)
            return answer
    except sminos.LockBusy:
        raise Refused(EXIT_BUSY, "the store's lock (%s) was not had in %d s" % (lock_path(), wait))


def _leftovers(d):
    """A temporary file a step that died left: only a step holding the lock writes one, so any is a dead one's."""
    for n in os.listdir(d):
        if n.startswith(".tmp-"):
            try:
                os.unlink(os.path.join(d, n))
            except FileNotFoundError:
                pass


def _replace(state):
    d = tasks_dir()
    data = (json.dumps(state, sort_keys=True, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, state_path())
        sminos.poked(state_path())   # daemon run's Task Board status (the events spec's M5) looks here
    except Exception:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise
    dfd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def open_count(state):
    return sum(1 for t in state["tasks"].values() if t.get("state") == "open")


def task_number(tid):
    return int(tid[1:]) if TASK_ID.fullmatch(str(tid)) else 0


# ------------------------------------------------------------ the asker and the target (§2)


def _fresh_engine():
    """The engine's records read once a call, then shared by every task of the call (session_running)."""
    sminos.running_now("")


def _running(session):
    return sminos.session_running(session) if session else None


def _membership(session):
    """(the project `session` is a member of now with a row there, its alias there), each None where none."""
    try:
        p = sminos.member_project_now(session)
        row = sminos.member_row(p, session) if p is not None else None
    except (OSError, ValueError):
        return None, None
    if row is None:
        return None, None
    return p.id, (row.alias or None)


def asker_of(session, agent=None, membership=None):
    """The asker an assign records: the session's thread (current_record, as sminos_channels._self reads it; none
    for a session with no record), the session, its alias in the project it is a member of now, and the agent."""
    t = threads().current_record(session, fresh=True)
    alias = (membership or _membership(session))[1]
    return {"thread": t["thread"] if t else None, "session": session, "alias": alias, "agent": agent}


def closer_of(session, membership=None):
    """The session a session's done or reopen records (B8's L25), read before the step as an assign reads its asker:
    its thread (as asker_of reads it), the session, and its project and alias from the membership it has now, each
    None where there is none."""
    t = threads().current_record(session, fresh=True)
    project, alias = membership or _membership(session)
    return {"thread": t["thread"] if t else None, "session": session, "alias": alias, "project": project}


def closer_reads(x):
    """Whether `x` is a closer's one shape (§43), which MAWS's model holds too: a session id, a thread id or null,
    an alias and a project each a string or null, every member there. A `by` that does not read is the human's."""
    return (isinstance(x, dict) and all(k in x for k in ("thread", "session", "alias", "project"))
            and isinstance(x["session"], str) and UUID.fullmatch(x["session"]) is not None
            and (x["thread"] is None or isinstance(x["thread"], str) and UUID.fullmatch(x["thread"]) is not None)
            and all(x[k] is None or isinstance(x[k], str) for k in ("alias", "project")))


def by_of(x):
    """An outcome's or a closing's `by` where it reads (closer_reads), else None."""
    by = x.get("by") if isinstance(x, dict) else None
    return by if closer_reads(by) else None


def _stamp_reads(ts):
    """Whether `ts` is a time in the store's form (stamp's: milliseconds, UTC) that the calendar has: datetime's
    parse, which takes no second past 59 (time.strptime takes 60 and 61)."""
    if not (isinstance(ts, str) and STAMP.fullmatch(ts)):
        return False
    try:
        datetime.datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return False
    return True


def press_of(x):
    """When the act `x` records was pressed, `{"at"}`, where its line said and it reads; else None: `x`'s own `at`."""
    p = x.get("press") if isinstance(x, dict) else None
    return {"at": p["at"]} if isinstance(p, dict) and _stamp_reads(p.get("at")) else None


def with_press(x):
    """A reopen's or a deferral's record as the readers give it: as stored, but its `press` only where it reads."""
    if not isinstance(x, dict) or "press" not in x:
        return x
    pressed = press_of(x)
    return {k: pressed if k == "press" else v for k, v in x.items() if k != "press" or pressed is not None}


def acted_at(x):
    """The time of the act `x` records, as a person and the asker are told it: when it was pressed, else its `at`."""
    pressed = press_of(x)
    return pressed["at"] if pressed is not None else x["at"]


def closing_entry(x):
    """An entry of a task's `closings` as every reader gives it (§43; MAWS's model reads it alike), or None: a done's
    closing with an integer `seq` from 1, an `at` in the store's form that is a real time (_stamp_reads) and a `text`
    of at most TEXT_MAX characters with no lone surrogate, that is a dismissal (`dismissed` true) or a session's done (`by` reads). A
    dismissal wins where both are there and is given without `by` (its note is the human's), with its `press` where that
    reads (press_of); a session's done without `dismissed`. Anything else is passed over, so the reader's schema takes
    every entry given and `show` prints it."""
    if not (isinstance(x, dict) and x.get("how") == "done" and type(x.get("seq")) is int and x["seq"] >= 1
            and _stamp_reads(x.get("at")) and isinstance(x.get("text"), str) and len(x["text"]) <= TEXT_MAX
            and _no_surrogate(x["text"])):
        return None
    out = {"how": "done", "seq": x["seq"], "at": x["at"], "text": x["text"]}
    if x.get("dismissed") is True:
        pressed = press_of(x)
        return dict(out, dismissed=True, **({"press": pressed} if pressed is not None else {}))
    by = by_of(x)
    return dict(out, by=by) if by is not None else None


def closings_of(t):
    """A task's `closings` as the readers give them: each stored entry that reads, as closing_entry gives it."""
    stored = t.get("closings") if isinstance(t, dict) else None
    return [e for e in (closing_entry(x) for x in (stored if isinstance(stored, list) else [])) if e is not None]


_PAIRS = "successors"    # a call's memo: the pairs its entries were resolved under (no asker's key is a string)


def _memo_for(store, memo):
    """The call's memo, for a step reading `store`: valid while the store's pairs are what they were when its
    entries were resolved, emptied when a step of the same call reads other pairs (a /clear between two lines).
    Thread and process state are not checked: the memo is one call's reading of them by design."""
    pairs = store.get("successors") or {}
    if memo.get(_PAIRS) != pairs:
        memo.clear()
        memo[_PAIRS] = json.loads(json.dumps(pairs))
    return memo


def target_of(store, task, memo=None):
    """Whom the task's outcomes go to now (§2), resolved once for each distinct asker of a call through `memo`. It
    reads with no lock and writes nothing."""
    a = task["askers"][0]
    k = (a.get("thread"), a.get("session"))
    if memo is not None and k in memo:
        return dict(memo[k])
    got = _target(store, a)
    if memo is not None:
        memo[k] = dict(got)
    return got


def target_session(store, task, memo=None):
    """The session target_of names, without describing it: for the readers that only compare it with a session
    (status, the start line, is_asker). _describe's project and wake reads cost a parse of the member's whole project
    log each, and status runs on every live session's timer. Shares target_of's memo."""
    a = task["askers"][0]
    k = (a.get("thread"), a.get("session"))
    if memo is not None and k in memo:
        return memo[k]["session"]
    sk = ("session",) + k
    if memo is not None and sk in memo:
        return memo[sk]
    got = _resolved(store, a)[0]
    if memo is not None:
        memo[sk] = got
    return got


def _target(store, a):
    return _describe(*_resolved(store, a))


def _resolved(store, a):
    """(session, thread id or None, via) of an asker's target: whom target_of describes, and what keeps() reads. One
    that lives on another machine since a move (sminos_home) is the session its thread fills there."""
    session, thread = a.get("session"), a.get("thread")
    there = sminos.home_module().now_at(session, thread)
    if there is not None:
        return there, thread, "self" if there == session else "cleared"
    if not thread:
        return session, None, "self"
    rec = threads().get(thread)
    first = rec["current"] if rec is not None and rec.get("current") else session
    pair = (store.get("successors") or {}).get(first)
    if isinstance(pair, dict) and not _opened_again(first, pair):
        last = _last_alive(store, first)
        if last is not None:
            return last[0], last[1], "cleared"
    return first, thread, "self"


def _opened_again(first, pair):
    """A process holds `first` that started after its pair was written: its human opened it again after the
    clear (the clearing process itself, still on record for it, started before)."""
    rec = _running(first)
    started = sminos.process_started(rec) if rec is not None else None
    at = epoch(pair.get("at"))
    return started is not None and at is not None and started > at


def _last_alive(store, first):
    """(session, thread id) of the last link of first's chain that is alive, or None. A session met twice ends the
    chain; no count cuts it short."""
    succ = store.get("successors") or {}
    seen, cur, last = {first}, first, None
    while True:
        pair = succ.get(cur)
        if not isinstance(pair, dict):
            return last
        nxt, tid, alive = _link(pair)
        if not nxt or nxt in seen:
            return last
        seen.add(nxt)
        if alive:
            last = (nxt, tid)
        cur = nxt


def _link(pair):
    """(the session a pair leads to, its thread id or None, whether that link is alive). A bound pair leads to its
    thread's current session; an unbound one to its session."""
    th = threads()
    s, tid = str(pair.get("session") or ""), pair.get("thread")
    if tid:
        rec = th.get(tid)
        there = sminos.home_module().now_at(s, tid) if rec is None else None
        if there is not None:
            return there, tid, _lives(there)
        if rec is None:
            # A record that cannot be read is not known to be gone: alive, and its target `unknown`, never sent to.
            return s, tid, th.unreadable(tid)
        return (rec.get("current") or s), tid, not th.record_ended(rec)
    if not s or _running(s) is None:
        return s, None, False
    p = sminos.last_project(s)
    return s, None, not (p is not None and sminos.retired_in_log(p, s))


def _lives(session):
    """Whether a session that left this machine is a member where it lives, or that cannot be told now."""
    home = sminos.home_module()
    project = sminos.known_project((home.left_for(session) or {}).get("project") or "")
    try:
        return project is None or home.member_there(project, session)
    except sminos.PositionsUnread:
        return True


def _describe(session, tid, via):
    out = {"session": session, "thread": tid, "project": None, "state": "gone", "runner": "terminal", "wake": None,
           "why": "", "via": via}
    moving = sminos.home_module().target(session, tid)
    if moving is not None:
        return {**out, "state": "running", **moving}   # what it is told goes by the log, whatever runs it there
    rs = records()
    if rs.unreadable(session):
        out["state"] = "unknown"
        return out
    th = threads()
    if rs.lane_of(rs.read(session)) == "B":
        out["runner"] = "maws"
        out["state"] = "running" if _running(session) else "gone"   # MAWS reopens its own sessions
    else:
        rec = th.get(tid) if tid else None
        if tid and rec is None and th.unreadable(tid):
            out["state"] = "unknown"
            return out
        if rec is not None and th.record_ended(rec):
            out["state"] = "ended"       # even while a process still holds it: an end is deliberate
        elif _running(session):
            out["state"] = "running"
        elif rec is not None:
            out["state"] = "stopped"     # whether or not the sweep has set its stop mark yet
    out["project"] = _membership(session)[0]
    if out["state"] == "stopped":
        out["wake"], out["why"] = sminos.wake_here(session)
    return out


class _Unread(Exception):
    """A field keeps() reads that does not read: the store has given no answer."""


class Reading:
    """The store as keeps() reads it, taken at the first question and held: a sweep pass makes one and asks it for
    every due thread, so the store is read at most once for the pass and not at all when none is due. read_state's
    refusal, and a row or field of what keeps() reads that is damaged, are kept as `error`."""

    def __init__(self):
        self.done = False
        self.store = None
        self.error = None
        self.ordered = []

    def load(self):
        if self.done:
            return self
        self.done = True
        try:
            self.store = read_state()
        except Refused as e:
            self.error = e.message
            return self
        rows = (self.store or {}).get("tasks", {}).values()
        if not all(isinstance(t, dict) and isinstance(t.get("id"), str) for t in rows):
            self.error = "a task of it is not a task's record"
            return self
        self.ordered = sorted(rows, key=lambda t: task_number(t["id"]))
        return self


def _holds(t, period, now):
    """Why the task keeps its target (keeps' words), or None. _Unread when a field it reads is damaged."""
    if t.get("state") == "open" and t.get("class") == "blocking":
        return "it is the target of %s, a blocking task open on the Task Board" % t["id"]
    outs = t.get("outcomes") or []
    if not isinstance(outs, list) or not all(isinstance(o, dict) for o in outs):
        raise _Unread("the outcomes of %s are not a list of records" % t["id"])
    for o in outs:
        if o.get("wake") is True and o.get("shown") is None:
            at = epoch(o.get("at"))
            if at is None:
                raise _Unread("an outcome of %s has no time that reads" % t["id"])
            if now - at < period:
                return "it is the target of %s, an outcome of the Task Board that asked for a wake and is not " \
                       "yet shown, until %s" % (o.get("key"), stamp(at + period))
    return None


def _asker(t):
    askers = t.get("askers")
    a = askers[0] if isinstance(askers, list) and askers else None
    if not (isinstance(a, dict) and all(a.get(k) is None or isinstance(a.get(k), str) for k in ("thread", "session"))):
        raise _Unread("%s has no asker that reads" % t["id"])
    return a


def keeps(thread, period, now=None, store=None):
    """Why the three-day rule does not end `thread` (D7), or None: it is the target of an open blocking task, or of
    an outcome whose act asked for a wake, not yet shown and less than `period` old, read from the act's own replace
    on. No store is no exemption; a store that cannot be read, or one with a field read here that does not, keeps
    it. Read with no lock, writing nothing; the target is target_of's, without the state it describes. `store` is
    a Reading a pass shares among its threads; none reads the store afresh. Asked in sweep_threads's test of what
    is due, before devcloud is asked, and again in sminos.end_by_rule's guard; one instant is left open by design,
    a change that would protect the thread landing after the guard's look and before the end (D7)."""
    why = sminos.home_module().asked_elsewhere(thread, now)
    if why is not None:
        return why
    r = (Reading() if store is None else store).load()
    if r.error is not None:
        return "the Task Board's store could not be read (%s)" % r.error
    if r.store is None:
        return None
    now = clock() if now is None else now
    resolved = {}
    try:
        for t in r.ordered:
            why = _holds(t, period, now)
            if why is None:
                continue
            a = _asker(t)
            k = (a.get("thread"), a.get("session"))
            if k not in resolved:
                resolved[k] = _resolved(r.store, a)[1]
            if resolved[k] == thread:
                return why
    except _Unread as e:
        return "the Task Board's store could not be read (%s)" % e
    return None


def asked_by(session, thread):
    """[{"id", "title", "blocking"}] of the open tasks here whose outcomes go to the session or its thread, which its
    move takes along (sminos_home): for the blocking ones keeps() keeps the thread. [] where there is no store;
    OSError where it does not read."""
    try:
        state = read_state()
        if state is None:
            return []
        out = []
        for t in state["tasks"].values():
            if isinstance(t, dict) and t.get("state") == "open":
                s, tid, _ = _resolved(state, _asker(t))
                if s == session or thread and tid == thread:
                    out.append({"id": t["id"], "title": str(t.get("title") or ""),
                                "blocking": t.get("class") == "blocking"})
        return sorted(out, key=lambda t: task_number(t["id"]))
    except (Refused, _Unread) as e:
        raise OSError("the tasks it asked for cannot be read: %s" % (getattr(e, "message", None) or e))


def asker_moved(session, thread):
    """The session went to another machine, whose next start of it reads another store: each outcome kept for that
    start is made due, and goes to it by the log now, or by resolve_due. The outcomes made due."""
    made = []

    def change(st):
        del made[:]

        def its(t):   # by the thread, which may fill another session there by now
            s, tid, _ = _resolved(st.state, _asker(t))
            return tid == thread if tid and thread else s == session
        for t in (st.state["tasks"].values() if st is not None else ()):
            for o in t.get("outcomes") or []:
                if o.get("shown") is None and not (isinstance(o.get("send"), dict)
                                                   and o["send"].get("state") in ("due", "sent")) \
                        and its(t):
                    o["send"] = {"state": "due", "since": st.at, "seq": st.seq}
                    made.append((t["id"], o["key"]))
        if made:
            st.changed = True
    step(change)
    for tid, key in made:
        try:
            send(tid, key)
        except Exception as e:  # noqa: BLE001 — it stays due
            sminos.daemon_log("tasks: the sending of %s is left due: %s" % (key, getattr(e, "message", None) or e))
    return made


def is_asker(store, task, session, memo=None):
    """Whether `session` may revise or withdraw the task: its target; or the current session of the
    asker's thread; or, for a task with no thread, the asker's session. Nothing else (D2)."""
    if not session:
        return False
    if target_session(store, task, memo) == session:
        return True
    a = task["askers"][0]
    if a.get("thread"):
        rec = threads().get(a["thread"])
        return rec is not None and rec.get("current") == session
    return a.get("session") == session


def bind(state, session):
    """§2's `bind(store, session)`, in place, inside a step the caller holds (M2's hourly duty calls it in its own):
    each pair whose successor is `session` and not bound yet, bound to the thread whose current session it is now,
    when a live record has it. Whether anything changed."""
    pending = [p for p in (state.get("successors") or {}).values()
               if isinstance(p, dict) and p.get("session") == session and not p.get("thread")]
    if not pending:
        return False
    rec = threads().current_record(session, fresh=True)
    if rec is None:
        return False
    for p in pending:
        p["thread"] = rec["thread"]
    return True


def unbound_for(state, session):
    """Whether a pair names `session` as its successor and is not bound yet."""
    return any(isinstance(p, dict) and p.get("session") == session and not p.get("thread")
               for p in (state.get("successors") or {}).values())


def bind_step(session, wait=LOCK_WAIT):
    """The session's own step that binds the pairs naming it (bind), taken only when one waits to be bound."""
    state = read_state()
    if state is None or not unbound_for(state, session):
        return

    def change(st):
        if st is not None and bind(st.state, session):
            st.changed = True
    step(change, wait=wait)


def cleared(left, begun, wait=LOCK_WAIT):
    """A witnessed /clear's pair, `successors[left]`, in a step of its own (no thread lock is held here), when the
    store exists. One clear has two writers naming the same begun session: a pair already naming `begun` is that
    clear's, kept as it is. A pair naming another is an earlier clear's, of a session its human opened again since:
    this clear's replaces it, unbound, at its own time. Called where the witness is whole: before the alias of the
    session left is released."""
    if not left or not begun or left == begun or not os.path.exists(state_path()):
        return

    def change(st):
        if st is None:
            return
        succ = st.state["successors"]
        pair = succ.get(left)
        if not (isinstance(pair, dict) and pair.get("session") == begun):
            succ[left] = {"session": begun, "thread": None, "at": st.at}
            st.changed = True
        if bind(st.state, begun):
            st.changed = True
    step(change, wait=wait)


# ------------------------------------------------------------ the texts (§5, X6)


def word(kind, task_id):
    return {"done": "marked %s done", "declined": "declined %s", "comment": "commented on %s",
            "deferred": "deferred %s", "session-done": "another session marked %s done",
            "session-reopen": "another session reopened %s"}[kind] % task_id


def told_kind(outcome):
    """The word an outcome is told by (B8's L9, L30): `deferred` for a deferral's (its `deferred` a record); where
    its `by` reads, `session-done` for a done's and `session-reopen` for a comment's (another session's); else its
    kind. Every caller of word and ended_line passes this."""
    if _until_reads(outcome.get("deferred")):
        return "deferred"
    if by_of(outcome) is not None and outcome["kind"] in ("done", "comment"):
        return "session-done" if outcome["kind"] == "done" else "session-reopen"
    return outcome["kind"]


def today(now=None):
    """The machine's date, YYYY-MM-DD: the local date of clock() (B8's L4), read at each read."""
    return time.strftime("%Y-%m-%d", time.localtime(clock() if now is None else now))


def _a_day(s):
    """Whether `s` is a YYYY-MM-DD the calendar has."""
    if not (isinstance(s, str) and DATE.fullmatch(s)):
        return False
    try:
        datetime.date(int(s[:4]), int(s[5:7]), int(s[8:]))
    except ValueError:
        return False
    return True


def deferred_of(task, day):
    """The deferral that stands on `task` on the date `day`, as stored, or None (B8's L3): the task's last one
    (last_deferral) where its day is null or after `day`. Nothing is written when the day comes."""
    d = last_deferral(task)
    return d if d is not None and (d["until"] is None or d["until"] > day) else None


def last_deferral(task):
    """The deferral the task's record holds, its day come or not, as stored, or None: the task is open, the record
    reads, and no outcome of a done or a decline and no reopen came after it (an older writer closes a deferred task
    and leaves the record)."""
    d = task.get("deferred") if isinstance(task, dict) else None
    if not (task.get("state") == "open" and isinstance(d, dict) and type(d.get("seq")) is int and "until" in d
            and isinstance(d.get("at"), str) and isinstance(d.get("text"), str)
            and isinstance(d.get("outcome"), str) and OUTCOME_KEY.fullmatch(d["outcome"])):
        return None
    until = d.get("until")
    if not (until is None or _a_day(until)):
        return None
    later = [o for o in task.get("outcomes") or [] if isinstance(o, dict) and o.get("kind") in ("done", "declined")]
    later += [r for r in task.get("reopens") or [] if isinstance(r, dict)]
    if any(type(x.get("seq")) is int and x["seq"] > d["seq"] for x in later):
        return None
    return d


def deferral_of(outcome):
    """An outcome's `deferred` as the readers give it: `{"until"}` where a deferral's outcome holds one that reads,
    else None; the stored record is left as it is."""
    d = outcome.get("deferred") if isinstance(outcome, dict) else None
    return {"until": d["until"]} if _until_reads(d) else None


def _until_reads(d):
    return isinstance(d, dict) and "until" in d and (d["until"] is None or _a_day(d["until"]))


def attached_count(outcome):
    """How many files an outcome carries where they read as a list of 1 to ACT_FILES_MAX records, each of a
    record's shape (sminos_task_files.is_record), else None."""
    fs = outcome.get("files")
    if isinstance(fs, list) and 1 <= len(fs) <= files.ACT_FILES_MAX and all(files.is_record(f) for f in fs):
        return len(fs)
    return None


def notice_text(clause, task_id, outcome, agent=None):
    """The one composer of a notice (X6): clause `asker`, `successor` or `subagent` (which names the subagent by
    its id), in the form the outcome carries. An outcome marked `form` 3 (this door's, for an act with files) whose
    files read as 1 to 8 records is told in the third form, the second's with how many files it carries and none of
    their names (B7's §30); one marked 3 whose files do not read, and one marked 2, in the second form, the human's
    words one JSON string cut at NOTICE_WORDS_MAX code points; any other, one an older door made when a note stayed
    on the machine, in the first form word for word, its words never told (B6's W9). One marked `form` 4 (this door's,
    for a deferral) whose `deferred` reads is told in the fourth form, the second's with the day in its word and "It
    stays open." after the words (B8's §39); one marked 4 whose `deferred` does not read, in the first form. One marked
    5 (another session's done) whose kind is `done` and whose `by` reads, and one marked 6 (another session's reopen)
    whose kind is `comment` and whose `by` reads, in the fifth and the sixth form, which quote nothing and name no
    alias (B8's §44); one marked 5 or 6 that fails either, in the first form."""
    kind = outcome["kind"]
    form = outcome.get("form")
    by = by_of(outcome) is not None
    if by and type(form) is int and (form, kind) in ((FORM_SESSION, "done"), (FORM_REOPEN, "comment")):
        says = CLAUSE[clause] % agent if clause == "subagent" else CLAUSE[clause]
        if form == FORM_SESSION:
            return "[tasks v5] Another session marked %s done, %s. Its note is in the task: sminos task show %s" % (
                task_id, says, task_id)
        return "[tasks v6] Another session reopened %s, %s. Its comment is in the task: sminos task show %s" % (
            task_id, says, task_id)
    count = attached_count(outcome) if type(form) is int and form == FORM_FILES else None
    deferred = type(form) is int and form == FORM_DEFER and _until_reads(outcome.get("deferred"))
    if not (type(form) is int and form in (FORM, FORM_FILES) or deferred):
        if clause == "subagent":
            return NOTICE["subagent"] % (word(kind, task_id), agent, task_id)
        return NOTICE[clause] % (word(kind, task_id), task_id)
    says = CLAUSE[clause] % agent if clause == "subagent" else CLAUSE[clause]
    text = outcome.get("text") or ""
    cut = len(text) > NOTICE_WORDS_MAX
    if cut:
        text = text[:NOTICE_WORDS_MAX - 1] + "\u2026"
    said = ": %s." % quoted(text) if text else "."
    if deferred:
        until = outcome["deferred"]["until"]
        says4 = "deferred %s %s" % (task_id, "until " + until if until else "with no date")
        return "[tasks v4] The human %s, %s%s It stays open.%s" % (says4, says, said, (CUT if cut else WHOLE) % task_id)
    if count is None:
        return "[tasks v2] The human %s, %s%s%s" % (word(kind, task_id), says, said, (CUT if cut else WHOLE) % task_id)
    attached = " They attached 1 file." if count == 1 else " They attached %d files." % count
    return "[tasks v3] The human %s, %s%s%s%s" % (word(kind, task_id), says, said, attached,
                                                 (CUT if cut else WHOLE) % task_id)


def quoted(text):
    """The human's words as one JSON string that is one line wherever it is shown and that delivery leaves as it is:
    json.dumps's escapes, and ESCAPED's characters written as \\u escapes too, so the quotation ends only where it is
    closed and no closing tag in it is rewritten on the way (§24)."""
    return ESCAPED.sub(lambda m: "\\u%04x" % ord(m.group()), json.dumps(text, ensure_ascii=False))


def ended_line(kind, task_id):
    how = {"done": "completed", "declined": "declined", "comment": "commented on", "deferred": "deferred",
           "session-done": "completed", "session-reopen": "reopened"}[kind]
    return ENDED % (task_id, how, task_id)


def start_line(open_, blocking, outcomes, more):
    """The start line: the count of the target's open tasks, then the outcomes named, `(kind, task id)` each, and
    how many more wait; each sentence only when it has something to say. The human's acts are named in one sentence,
    other sessions' dones and reopens each in a sentence of its own after it (B8's L30, §44), so the human's is byte
    for byte what it was; `more` stands once, in the last sentence printed."""
    acted = [(k, t) for k, t in outcomes if k not in ("session-done", "session-reopen")]
    others = [t for k, t in outcomes if k == "session-done"]
    reopened = [t for k, t in outcomes if k == "session-reopen"]
    said = []
    if acted:
        said.append(("The human acted on tasks you assigned: ", [word(k, t) for k, t in acted], acted[0][1]))
    if others:
        said.append(("Other sessions marked tasks you assigned done: ", others, others[0]))
    if reopened:
        said.append(("Other sessions reopened tasks you assigned: ", reopened, reopened[0]))
    parts = []
    if open_:
        parts.append("Tasks you assigned to the human: %d open (%d blocking)." % (open_, blocking))
    for i, (head, named, first) in enumerate(said):
        tail = " (and %d more: sminos task waiting --mine)" % more if more and i == len(said) - 1 else ""
        parts.append("%s%s%s. Read one: sminos task show %s" % (head, "; ".join(named), tail, first))
    return "\n".join(parts)


def start_of(state, session, memo=None):
    """(the keys the start line names, the start line) for `session` as its tasks' target."""
    memo = {} if memo is None else memo
    mine = [t for t in state["tasks"].values() if target_session(state, t, memo) == session]
    open_ = [t for t in mine if t.get("state") == "open"]
    waiting = sorted(((o, t) for t in mine for o in t.get("outcomes") or [] if o.get("shown") is None),
                     key=lambda x: (x[0]["seq"], x[0]["key"]))
    named = waiting[:START_NAMED]
    line = start_line(len(open_), sum(1 for t in open_ if t.get("class") == "blocking"),
                      [(told_kind(o), t["id"]) for o, t in named], len(waiting) - len(named))
    return [o["key"] for o, _ in named], line


# ------------------------------------------------------------ the door (§3, X2)


def _no_surrogate(s):
    return not any("\ud800" <= c <= "\udfff" for c in s)


def _refuse_constant(name):
    raise ValueError("%s is no JSON value" % name)


def check_line(obj, where="the line"):
    """The line when it is one of §3's, else Refused (2): every field its act lists and no other but those it may also
    carry (OPTIONAL_FIELDS), each of its type exactly (a boolean is no integer and an integer no boolean, as JSON
    Schema reads them). `files`: 1 to 8 entries, each exactly an id and a name, the names distinct (B7's §29); a
    comment's text may be empty where it carries them, and only there. `press`: exactly `at`, a time in the store's
    form. `deferral`: an outcome's key, or null."""
    def bad(why):
        raise Refused(EXIT_USAGE, "%s: %s" % (where, why))
    if not isinstance(obj, dict):
        bad("not a JSON object")
    act = obj.get("act")
    if not isinstance(act, str) or act not in LINE_FIELDS:
        bad("act is one of %s" % ", ".join(LINE_FIELDS))
    fields = LINE_FIELDS[act]
    extra = sorted(set(obj) - set(fields) - {f for f, acts in OPTIONAL_FIELDS.items() if act in acts})
    missing = [f for f in fields if f not in obj]
    if extra or missing:
        bad("a %s line has %s" % (act, "no field %s" % ", ".join(extra) if extra else "a %s" % ", ".join(missing)))
    if type(obj["v"]) is not int or obj["v"] != 1:
        bad("v is 1")
    if not (isinstance(obj["key"], str) and UUID.fullmatch(obj["key"])):
        bad("key is a UUID")
    if not (isinstance(obj["task"], str) and TASK_ID.fullmatch(obj["task"])):
        bad("task is an id, t<n>")
    if "revision" in obj and not (type(obj["revision"]) is int and obj["revision"] >= 1):
        bad("revision is an integer from 1")
    if "text" in obj:
        t = obj["text"]
        if not (isinstance(t, str) and len(t) <= TEXT_MAX and _no_surrogate(t)):
            bad("text is a string of at most %d characters" % TEXT_MAX)
        if not t and (act == "decline" or act == "comment" and "files" not in obj):
            bad("a %s's text is not empty" % act + (" unless it carries files" if act == "comment" else ""))
    if "files" in obj:
        fs = obj["files"]
        if not (isinstance(fs, list) and 1 <= len(fs) <= files.ACT_FILES_MAX and all(
                isinstance(f, dict) and set(f) == {"id", "name"} and isinstance(f["id"], str)
                and files.FILE_ID.fullmatch(f["id"]) for f in fs)):
            bad("files is a list of 1 to %d entries, each exactly an id (64 lower-case hex) and a name"
                % files.ACT_FILES_MAX)
        try:
            for f in fs:
                files.checked_name(f["name"])
        except Refused:
            bad("a file's name is 1 to %d characters, with no / or \\ or control character, and not . or .."
                % files.FILE_NAME_MAX)
        if len({f["name"] for f in fs}) != len(fs):
            bad("a file's name stands once in files")
    if "press" in obj and not (isinstance(obj["press"], dict) and set(obj["press"]) == {"at"}
                               and _stamp_reads(obj["press"]["at"])):
        bad("press is exactly {at}, a time that exists, YYYY-MM-DDTHH:MM:SS.mmmZ")
    if "deferral" in obj and not (obj["deferral"] is None or isinstance(obj["deferral"], str)
                                  and OUTCOME_KEY.fullmatch(obj["deferral"])):
        bad("deferral is null or an outcome's key, t<n>.<m>")
    if "until" in obj and not (obj["until"] is None or _a_day(obj["until"])):
        bad("until is null or a date, YYYY-MM-DD, that the calendar has")
    if "wake" in obj and not (obj["wake"] is None or type(obj["wake"]) is bool):
        bad("wake is true, false or null")
    if "seq" in obj and not (type(obj["seq"]) is int and obj["seq"] >= 0):
        bad("seq is an integer from 0")
    if "session" in obj and not (isinstance(obj["session"], str) and UUID.fullmatch(obj["session"])):
        bad("session is a session id")
    if "keys" in obj and not (isinstance(obj["keys"], list) and 1 <= len(obj["keys"]) <= 1000 and all(
            isinstance(k, str) and OUTCOME_KEY.fullmatch(k) for k in obj["keys"])):
        bad("keys is a list of outcome keys, t<n>.<m>")
    return obj


def read_lines(raw):
    """The door's lines, every one checked before any is applied."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(EXIT_USAGE, "standard input is not UTF-8")
    lines = [(i, s) for i, s in enumerate(text.split("\n"), 1) if s.strip()]
    if not lines:
        raise Refused(EXIT_USAGE, "no line on standard input")
    if len(lines) > LINES_MAX:
        raise Refused(EXIT_USAGE, "%d lines: at most %d a call" % (len(lines), LINES_MAX))
    out = []
    for i, s in lines:
        try:
            obj = json.loads(s, parse_constant=_refuse_constant)
        except ValueError:
            raise Refused(EXIT_USAGE, "line %d: not JSON" % i)
        out.append(check_line(obj, "line %d" % i))
    return out


def digest(line):
    """What makes two lines the same line under a key: the whole line but `press`. A press is handed again with a time
    the machine reads afresh, and one an older door applied had none; neither is another act."""
    said = {k: v for k, v in line.items() if k != "press"}
    return hashlib.sha256(json.dumps(said, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def kept_answer(state, line):
    """What the store's `applied` answers `line`, applying nothing: the verdict kept under its key where the kept
    digest is the line's, `refused` (key-reused) where it is another's, None where nothing is kept under the key."""
    prior = state["applied"].get(line["key"])
    if not isinstance(prior, dict):
        return None
    if prior.get("digest") == digest(line) and isinstance(prior.get("verdict"), dict):
        return prior["verdict"]
    return {"v": V, "key": line["key"], "act": line["act"], "verdict": "refused", "reason": "key-reused"}


MADE = []   # the sendings the last apply_line made due, (task id, key, the target that decided it) each


def told_of(target, task, line, outcome):
    """How the asker is told of an act just applied (§3's table, the composite's D5): `now` (a running target and
    an urgent act: a done, a comment, a deferral, a decline of a blocking task, or a line that asked for a wake),
    `wake` (a stopped one, addressable, the outcome's wake true), `maws` (MAWS's to bring up), `ended` (the ended line),
    else `next-start`. `now` and `wake` decide a sending, made due in the act's own step; `now` stands whether or
    not the target is addressable, since a tell needs no project and a refusal is the sending's to record."""
    state, wake = target["state"], outcome["wake"]
    if target.get("lives"):
        return "now"   # its next start reads no store of this machine's: every act goes to it by the log
    urgent = line["act"] in ("done", "comment", "defer") or task.get("class") == "blocking" or line["wake"] is True
    if state == "running":
        return "now" if urgent else "next-start"
    if state == "stopped":
        return "wake" if wake and target["project"] is not None else "next-start"
    if state == "gone" and target["runner"] == "maws" and wake:
        return "maws"
    if state == "ended":
        return "ended"
    return "next-start"


def apply_line(line, memo=None):
    """One checked line of the door in a step of its own: its verdict, whatever it is (applied, stale, closed,
    unknown), kept under its key in the replace that decides it, so the same line again answers the same, `told`
    included, and changes nothing; `refused` (key-reused) answers a key already kept and is not kept itself.
    `memo`: the call's targets, shared by every line of one call, so a task's target is resolved once for each
    distinct asker (§2). Nothing is sent from here: the outcome this very step made, or the sendings a `tell` reopened,
    (task id, key, target) each, are left in MADE for door_line, so only the call that made them sends for them at once,
    and a resend of the line, which answers the kept verdict, leaves a due sending to resolve_due."""
    memo = {} if memo is None else memo
    del MADE[:]
    key, act, tid = line["key"], line["act"], line["task"]
    head = {"v": V, "key": key, "act": act}

    def change(st):
        s = st.state
        _memo_for(s, memo)
        answer = kept_answer(s, line)
        if answer is not None:
            return answer       # a key-reused answers a key kept: it is not kept itself
        verdict = judged(st, s)
        # The first verdict, whatever it was, is the key's: the same line again answers it and changes nothing.
        s["applied"][key] = {"task": tid, "at": st.at, "digest": digest(line), "verdict": verdict}
        st.changed = True
        return verdict

    def judged(st, s):
        t = s["tasks"].get(tid)
        if not isinstance(t, dict):
            return dict(head, verdict="unknown", task=tid)
        where = {"task": tid, "revision": t["revision"], "state": t["state"]}
        if act == "reopen":
            return _reopen(st, t, line, head, where)
        if act == "undefer":
            return _undefer(st, t, line, head, where)
        if act == "dismiss":
            if t["state"] != "open":
                return dict(head, verdict="closed", **where)
            if line["revision"] != t["revision"]:
                return dict(head, verdict="stale", **where)
            return _dismiss(st, t, line, head)
        if act == "defer":
            if t["state"] != "open":
                return dict(head, verdict="closed", **where)
            if line["revision"] != t["revision"] or _another_deferral(t, line, today(st.now)):
                return dict(head, verdict="stale", **where)
            if line["until"] is not None and line["until"] <= today(st.now):
                return dict(head, verdict="refused", reason="until-past")
            target = target_of(s, t, memo)
            verdict = _defer(st, t, line, target, head)
            MADE.append((tid, verdict["outcome"], target))
            return verdict
        if act in ("done", "decline", "comment") and t["state"] != "open":
            return dict(head, verdict="closed", **where)
        if act in ("done", "decline") and line["revision"] != t["revision"]:
            return dict(head, verdict="stale", **where)
        records = None
        if line.get("files"):
            records = _found_files(line["files"])
            if records is None:
                return dict(head, verdict="refused", reason="file-missing")
        if act in KIND:
            target = target_of(s, t, memo)
            verdict = _act(st, t, line, KIND[act], target, head, records)
            MADE.append((tid, verdict["outcome"], target))
        elif act == "seen":
            t["seenSeq"] = max(t["seenSeq"], min(line["seq"], s["seq"]))
            verdict = dict(head, verdict="applied", **where)
        elif act == "tell":
            return _tell(st, t, line, head, where)
        else:
            # Whose an outcome is decides a mark: resolved afresh against this step's store and thread records, never
            # from the call's memo, since a hand-off or a /clear between two lines moves it (§2).
            marked = []
            target = target_of(s, t)
            for k in line["keys"]:
                o = _outcome(t, k)
                if (o is not None and o.get("shown") is None and k not in marked
                        and target["session"] == line["session"]):
                    o["shown"] = {"at": st.at, "session": line["session"]}
                    marked.append(k)
            verdict = dict(head, verdict="applied", **where, keys=marked)
        return verdict
    # A line where no store is yet makes it: its verdict (unknown) is kept like any other.
    return step(change, create=True)


def _outcome(t, k):
    m = OUTCOME_KEY.fullmatch(k)
    if not m or m.group(1) != t["id"]:
        return None
    return next((o for o in t.get("outcomes") or [] if o.get("key") == k), None)


def _acted(st, line):
    """The step's `seq` and time, as each record of the human's act begins, and where the line says when it was pressed
    that beside them, never later than the step: a time ahead of this machine's clock is another clock's error."""
    out = {"seq": st.seq, "at": st.at}
    if "press" in line:
        out["press"] = {"at": min(line["press"]["at"], st.at)}      # one form of a time: its strings order as times do
    return out


def _another_deferral(t, line, day):
    """Whether a `defer` or an `undefer` names, as the deferral it was drawn over, another than stands on `day` (none
    among them); False for a line that names nothing. One whose day has come is no decision any more: it answers to
    its own key and to null alike."""
    if "deferral" not in line:
        return False
    named, last = line["deferral"], last_deferral(t)
    if named is None:
        return deferred_of(t, day) is not None
    return last is None or last["outcome"] != named


def _reopen(st, t, line, head, where):
    """The human's `reopen` (B6's §23), its checks in the door's order after the key's: a task that is open answers
    `open`; one closed at another revision than the line's, `stale` (a closed task's revision moves only by a
    reopen); one the board's 500 open tasks leave no room for, `refused` (`too-many-open`), kept by its key as any
    first verdict. Applied: open at the next revision, `closed` as it stood kept in the reopen's record, its time
    the task's last change. No outcome, nothing due, nothing in MADE: it tells nobody; `agentSeq` and `seenSeq` are
    left alone."""
    if t["state"] == "open":
        return dict(head, verdict="open", **where)
    if line["revision"] != t["revision"]:
        return dict(head, verdict="stale", **where)
    if open_count(st.state) >= OPEN_MAX:
        return dict(head, verdict="refused", reason="too-many-open")
    was = t.get("closed")
    t["state"] = "open"
    t["closed"] = None
    t["revision"] += 1
    _ends_deferral(t)
    t["reopens"] = (t.get("reopens") if isinstance(t.get("reopens"), list) else []) + [
        {**_acted(st, line), "text": line["text"], "was": was}]
    t["updatedAt"] = st.at
    return dict(head, verdict="applied", task=t["id"], revision=t["revision"], state="open")


def _ends_deferral(t):
    """A done, a decline, a withdrawal and either reopen end a deferral in their own step (B8's L3)."""
    if t.get("deferred") is not None:
        t["deferred"] = None


def _defer(st, t, line, target, head):
    """The human's `defer` applied to the open task `t` at the line's revision, its day still to come (B8's §38): an
    outcome of a comment's kind marked `form` 4 with its own `deferred`, and no comment entry; its wake the line's, or
    false (L7); the task's `deferred` this step's record, replacing one that stood. `state`, `revision`, `closed`,
    `comments`, `agentSeq` and `seenSeq` are not touched."""
    t["acts"] = t["acts"] + 1
    okey = "%s.%d" % (t["id"], t["acts"])
    outcome = {"key": okey, **_acted(st, line), "kind": "comment", "revision": t["revision"],
               "text": line["text"], "wake": line["wake"] is True, "shown": None, "send": None, "endedLine": None,
               "form": FORM_DEFER, "deferred": {"until": line["until"]}}
    t["deferred"] = {**_acted(st, line), "until": line["until"], "text": line["text"], "outcome": okey}
    t["updatedAt"] = st.at
    told = told_of(target, t, line, outcome)
    if told in ("now", "wake"):
        outcome["send"] = {"state": "due", "since": st.at, "seq": st.seq}
    t["outcomes"].append(outcome)
    return dict(head, verdict="applied", task=t["id"], revision=t["revision"], state="open", outcome=okey, told=told)


def _undefer(st, t, line, head, where):
    """The human's `undefer` (B8's L6): `closed` for a task not open, `stale` for a line that names another deferral
    than stands, `open` for a task with none standing, else `deferred` set to null and the step's time its last change.
    No outcome, nothing due, nothing in MADE, and so no record that would keep a `press`."""
    if t["state"] != "open":
        return dict(head, verdict="closed", **where)
    if _another_deferral(t, line, today(st.now)):
        return dict(head, verdict="stale", **where)
    if deferred_of(t, today(st.now)) is None:
        return dict(head, verdict="open", **where)
    t["deferred"] = None
    t["updatedAt"] = st.at
    return dict(head, verdict="applied", **where)


def _dismiss(st, t, line, head):
    """The human's `dismiss` applied to the open task `t` at the line's revision (B8's L32, §43): done, its closing
    marked `dismissed` with the note and the same record appended to `closings`, a deferral ended. No outcome, nothing
    due, nothing in MADE: nobody is told. `acts`, `outcomes`, `comments`, `revision`, `agentSeq` and `seenSeq` are not
    touched."""
    closing = {"how": "done", **_acted(st, line), "text": line["text"], "dismissed": True}
    _closes(t, closing, kept=True)
    t["updatedAt"] = st.at
    return dict(head, verdict="applied", task=t["id"], revision=t["revision"], state="done")


def _closes(t, closing, kept):
    """`t` done with `closing`; `kept`: a closing that makes no outcome, appended to `closings` too, where a reopen,
    of whichever sminos, leaves it (B8's L31)."""
    t["state"] = "done"
    t["closed"] = closing
    if kept:
        t["closings"] = (t.get("closings") if isinstance(t.get("closings"), list) else []) + [dict(closing)]
    _ends_deferral(t)


def _tell(st, t, line, head, where):
    """The door's `tell`: the target, resolved afresh in this step as a `shown`'s is, over the engine's records read
    now (the call's own reading was taken before its lines were read), must be the line's session, run now and be a
    member of a project; each key named whose outcome asked for a wake (a no-wake outcome's null `send` is the
    board's own choice, told at the next start) and had nothing appended (`send` null or `none`) is made due again
    and marked `retold`, whether or not a start has shown it. A key that is not the task's, or is no-wake, due or sent,
    is passed over."""
    _fresh_engine()
    target = target_of(st.state, t)
    if target["session"] != line["session"]:
        return dict(head, verdict="refused", reason="not-target")
    if target["state"] != "running":
        return dict(head, verdict="refused", reason="not-running")
    if target["project"] is None:
        return dict(head, verdict="refused", reason="not-addressable")
    reopened = []
    for k in line["keys"]:
        o = _outcome(t, k)
        if o is None or k in reopened or o.get("wake") is not True:
            continue
        send = o.get("send")
        if send is not None and not (isinstance(send, dict) and send.get("state") == "none"):
            continue
        o["send"] = {"state": "due", "since": st.at, "seq": st.seq}
        o["retold"] = st.at
        reopened.append(k)
        MADE.append((t["id"], k, target))
    return dict(head, verdict="applied", **where, told="now", keys=reopened)


def _found_files(named):
    """The records of the files a line names, each found in the store's directory with its kind and size read from
    the copy (sminos_task_files.find, beneath descriptors), in the line's order; None where one is not there. Called
    in the act's own step, under the store's lock (B7's Y12)."""
    out = []
    for f in named:
        got = files.find(f["id"])
        if got is None:
            return None
        out.append({"id": f["id"], "name": f["name"], "kind": got[0], "bytes": got[1]})
    return out


def wordless_text(n):
    """The text a human's comment with files and no words is stored with, for a reader that needs one (Y13)."""
    return "(1 file)" if n == 1 else "(%d files)" % n


def _act(st, t, line, kind, target, head, records=None):
    """A done, a decline or a human's comment applied to the open task `t`: its outcome, and the verdict. Files
    the line named (`records`, found) go on the outcome, marked for the third form; a comment with them and no words
    is stored with the board's own text, marked `wordless`, its outcome's text empty (Y13)."""
    t["acts"] = t["acts"] + 1
    okey = "%s.%d" % (t["id"], t["acts"])
    wake = line["wake"] if line["wake"] is not None else t.get("class") == "blocking"
    if kind == "comment":
        entry = {"n": len(t["comments"]) + 1, **_acted(st, line), "by": "human", "text": line["text"],
                 "outcome": okey}
        if records and not line["text"]:
            entry.update(text=wordless_text(len(records)), wordless=True)
        t["comments"].append(entry)
    else:
        t["state"] = kind
        t["closed"] = {"how": kind, **_acted(st, line), "text": line["text"]}
        _ends_deferral(t)
    outcome = {"key": okey, **_acted(st, line), "kind": kind, "revision": t["revision"],
               "text": line["text"], "wake": wake, "shown": None, "send": None, "endedLine": None,
               "form": FORM_FILES if records else FORM}
    if records:
        outcome["files"] = records
    t["updatedAt"] = st.at
    told = told_of(target, t, line, outcome)
    if told in ("now", "wake"):
        outcome["send"] = {"state": "due", "since": st.at, "seq": st.seq}
    t["outcomes"].append(outcome)
    return dict(head, verdict="applied", task=t["id"], revision=t["revision"], state=t["state"], outcome=okey,
                told=told)


def jline(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


VERDICT_ORDER = ("v", "key", "act", "verdict", "task", "revision", "state", "outcome", "told", "keys", "reason")


def verdict_line(v):
    """A verdict as the door prints it, its keys in §3's order whatever order the store kept them in."""
    return jline({**{k: v[k] for k in VERDICT_ORDER if k in v}, **{k: x for k, x in v.items() if k not in
                                                                   VERDICT_ORDER}})


# ------------------------------------------------------------ the sending (§5, M2)


def _due(o):
    send = o.get("send") if isinstance(o, dict) else None
    return isinstance(send, dict) and send.get("state") == "due"


def tell_agent(session, agent, text):
    """The bridge's `tell` op on the session's socket, as sminos_sheet.nudge posts its op, bounded at 10 s:
    `queued` (the bridge answered ok: the message is in the subagent's queue, not read), `refused:<why>` (the agent
    ended or is unknown, the bridge is an observer's, or it answered otherwise), `unanswered` (no socket, no bridge
    listening, no answer in time: it may have been queued). No project is needed."""
    sock = os.path.join(sminos.root(), "bridge", session + ".sock")
    if not os.path.exists(sock):
        return "unanswered"
    C = sminos.control_module()
    try:
        r = C.post_command(sock, {"op": "tell", "agentId": agent, "resolvedAgentId": agent, "text": text},
                           TELL_WAIT_MS)
    except C.Unanswered:
        return "unanswered"
    if r is None:
        return "unanswered"
    status, out = r
    out = out if isinstance(out, dict) else {}
    if status == 504:
        return "unanswered"
    if status == 200 and out.get("ok") is True:
        return "queued"
    why = out.get("code") or out.get("error") or "status %d" % status
    return "refused:%s" % safe(why)[:200]


def _agent_of(task):
    a = task["askers"][0].get("agent")
    return a["id"] if isinstance(a, dict) and isinstance(a.get("id"), str) and AGENT_ID.fullmatch(a["id"]) else None


def _tells(task, target):
    """Whether a tell goes to the task's subagent: the task names one, the target is the very session that
    assigned it, and that session runs in a terminal. A subagent's id means something only in the session that
    dispatched it, so a successor, or a session a hand-off went on in, is never asked to tell one."""
    return (_agent_of(task) is not None and target["state"] == "running" and target["runner"] == "terminal"
            and not target.get("lives")
            and target["session"] == task["askers"][0].get("session"))


def _notice(task, o, target):
    """The sending as §3's table reads the target as it stands now: `send` as it then reads. A running target is
    sent the notice (for the live alone unless the outcome's wake is true); a stopped one only when the outcome's
    wake is true; every other (ended, gone, unknown, run by MAWS with its process gone, or stopped with no wake
    asked) is `none`, `not-addressable`, as is a target with no project. The form is §5's for how it was reached."""
    agent = _agent_of(task)
    lives = target.get("lives")
    to_agent = agent if lives and target["session"] == task["askers"][0].get("session") else None
    clause = "successor" if target["via"] == "cleared" else "subagent" if agent and not to_agent else "asker"
    text = notice_text(clause, task["id"], o, agent)
    if lives:   # it is owed there until it is read, by the subagent itself where one assigned the task
        text += " (on %s, whose board the task is on: ssh %s sminos task show %s)" % (
            sminos.host_name(), sminos.host_name(), task["id"])
    live_only = o.get("wake") is not True and not lives
    sendable = target["state"] == "running" or target["state"] == "stopped" and not live_only
    if not sendable or target["project"] is None:
        return {"state": "none", "at": stamp(clock()), "why": "not-addressable"}
    mark = {"id": task["id"], "kind": o["kind"], "outcome": o["key"]}
    how, answer, event = _noticed(target["project"], mark) if lives else (None, None, None)
    if how is None:
        how, answer, event = sminos.board_notice_event(target["session"], target["project"], text, live_only,
                                                       **({"agent": to_agent, "task": mark} if lives else {}))
    if how != "sent":
        if lives and (answer == "log-refused" or answer == "not-addressable" and _fresh(o)):
            return None   # its next start reads another board, so this is all that reaches it: tried again (resolve_due)
        return {"state": "none", "at": stamp(clock()), "why": answer}
    sent = {"state": "sent", "how": "notice", "at": stamp(clock()), "session": target["session"], "agent": None,
            "liveOnly": live_only, "project": target["project"], "answer": answer}
    if event is not None:
        sent["event"] = event   # B10's T1: the event of the log the notice is, which its receipt is found by
    return sent


def _fresh(o):
    """Whether the outcome came less than a day ago. Until then an asker that is no member where it lives may be on
    its way to another session there, whose own word has not come yet."""
    at = epoch(o.get("at"))
    return at is not None and clock() - at < 86400


def _noticed(project, mark):
    """board_notice_event's answer for a notice of this outcome the log holds already (one sent before its sending
    was recorded, or whose append failed after its line was written); (None, None, None) for none."""
    dest = sminos.known_project(project)
    for e in sminos.log_read(dest, kinds=("human",)) if dest is not None else ():
        if e.get("task") == mark and sminos.writer_base(e["writer"]) == sminos.writer_id():
            return "sent", "owed", {"writer": e["writer"], "seq": e["seq"]}
    return None, None, None


def _found(state, task_id, key):
    t = (state or {}).get("tasks", {}).get(task_id) if state is not None else None
    o = _outcome(t, key) if isinstance(t, dict) else None
    return (t, o) if o is not None else (None, None)


def _sendable_store(state):
    """The snapshot a sending is made from, refused when it is of a newer version than this sminos writes: an older
    copy never sends for a store it could not record the sending in (each try would append another notice)."""
    if state is not None and newer(state):
        raise Refused(EXIT_FAIL, "the store is of version %d, newer than this sminos writes (%d): nothing is sent; "
                                 "update the sminos plugin" % (state["version"], VERSION))
    return state


def send(task_id, key, memo=None):
    """Resolve the outcome's sending while it is `due`, with the store's lock not held: the target read as it
    stands now (target_of), so a late resolution goes to whom the outcome belongs to then; first a tell where
    _tells, then, where the tell was refused or unanswered (the target read again), the notice in §5's form, for
    the live alone unless the outcome's wake is true; a target that is not addressable is `none`, nothing tried.
    What it sent, or the refusal, is recorded in a step that changes the outcome only while its `send` is still
    `due`; a refusal is not tried again. How it is sent is §3's table against the target read now (_notice): a
    target that has ended since gets no addressed notice, but its ended line when none was written. The verdict is
    never touched. `memo`: the door's call's targets, for the sending the call's own step made due, held to the
    store read here (_memo_for: a /clear's pair written since empties it); a later resolution reads afresh. A store
    of a newer version is refused before anything is sent (_sendable_store). The result is recorded only over the very
    `due` read here (its `since` and `seq`): one resolved by another since, and reopened by a tell, is the tell's
    sending, not this one's. Whether this call recorded a result."""
    state = _sendable_store(read_state())
    t, o = _found(state, task_id, key)
    if o is None or not _due(o):
        return False
    due = o["send"]
    target = target_of(state, t, _memo_for(state, memo) if memo is not None else None)
    if sminos.marker_module().moving(target["session"]) == "unknown":
        return False   # where it lives cannot be read now: left due, since a `none` would be the last word there
    result = None
    if _tells(t, target):
        agent = _agent_of(t)
        got = tell_agent(target["session"], agent, notice_text("asker", task_id, o))
        if got == "queued":
            result = {"state": "sent", "how": "tell", "at": stamp(clock()), "session": target["session"],
                      "agent": agent, "liveOnly": True, "project": target["project"], "answer": got}
        else:
            _fresh_engine()
            state = _sendable_store(read_state())
            t, o = _found(state, task_id, key)
            if o is None or o.get("send") != due:
                return False
            target = target_of(state, t)
    if result is None:
        result = _notice(t, o, target)
        if result is None:
            return False

    def change(st):
        _, o2 = _found(st.state if st is not None else None, task_id, key)
        if o2 is None or o2.get("send") != due:
            return False
        o2["send"] = result
        st.changed = True
        return True
    recorded = step(change)
    if recorded and target["state"] == "ended":
        write_ended_line(task_id, key, target)   # the target that decided it, never one read again
    return recorded


def ended_project(target, task):
    """The project of the thread that ended, for its ended line: a seat's own, else the one its session's last
    membership event puts it in (last_project, as end_by_rule reads it); else the task's, when this machine knows
    it. A thread ended by the rule is a member of no project any more, so member_project_now has none."""
    s, tid = target["session"], target.get("thread")
    rec = threads().get(tid) if tid else None
    try:
        if rec is not None and rec.get("opened") == "spawned":
            seat = sminos.reload_seat(tid)
            p = sminos.seat_project(seat) if seat is not None else None
        else:
            p = sminos.last_project(s) if s else None
        if p is None and task.get("project"):
            p = sminos.known_project(task["project"])
    except (OSError, ValueError):
        return None
    return p.id if p is not None else None


def write_ended_line(task_id, key, target):
    """The ended line, once: by the call that applied the act, or by a late resolution that found the target
    ended (send). To nobody, in the log of the project the thread ended in, naming the task and no session;
    `endedLine` set only when something was appended. `target` is the ended one that decided the line (the act's,
    or the late resolution's): its thread's project is the line's, whatever the store's pairs say by now."""
    state = _sendable_store(read_state())
    t, o = _found(state, task_id, key)
    if o is None or o.get("endedLine") is not None:
        return False
    pid = ended_project(target, t)
    if pid is None:
        return False
    how, _ = sminos.board_notice(None, pid, ended_line(told_kind(o), task_id), False)
    if how != "sent":
        return False

    def change(st):
        _, o2 = _found(st.state if st is not None else None, task_id, key)
        if o2 is None or o2.get("endedLine") is not None:
            return False
        o2["endedLine"] = st.at
        st.changed = True
        return True
    return step(change)


def resolve_due(older=DUE_AFTER):
    """Every sending on this machine that has been due for longer than `older`, resolved (send), in the order of
    the outcomes' seq: what a call of the door does before its own lines, and the hourly duty. A sending that fails
    stays due and the rest go on; the problems, one line each."""
    state = read_state()
    if state is None:
        return []
    now, due = clock(), []
    for t in state["tasks"].values():
        for o in (t.get("outcomes") if isinstance(t, dict) else None) or []:
            since = epoch(o["send"].get("since")) if _due(o) else None
            if since is not None and now - since > older:
                due.append((o.get("seq") or 0, t["id"], o["key"]))
    problems = []
    for _, tid, key in sorted(due):
        try:
            send(tid, key)
        except Exception as e:   # one sending's failure is no other's
            problems.append("the sending of %s is left due: %s" % (key, getattr(e, "message", None) or e))
    return problems


def door_line(line, memo):
    """One line of the door: its verdict, printed; then, for the outcome this very step made, its sending or its
    ended line, and for each sending a `tell` reopened, its sending against the target read now (no memo). The verdict
    was kept before anything is sent, so a failure here changes it in nothing: it is said on standard error and the
    sending is left as it stands."""
    verdict = apply_line(line, memo)
    made = list(MADE)
    print(verdict_line(verdict), flush=True)
    if made and line["act"] == "tell":
        _fresh_engine()   # the target as it stands for the sending, not as the call's start read it
    for m in made:
        settle_made(verdict.get("told"), *m, memo=None if line["act"] == "tell" else memo)
    return verdict


def settle_made(told, task_id, key, target, memo=None):
    """The sending of an outcome a step just made, with the store's lock let go: send() where `told` is `now` or
    `wake`, the ended line where it is `ended` (to the project of the target that decided it). Called by door_line
    for a line's outcome and by a session's done and reopen for theirs (B8's L28). The step was kept before anything
    is sent, so a failure here changes it in nothing: it is said on standard error and the sending is left as it
    stands, for resolve_due and the hourly duty."""
    try:
        if told in ("now", "wake"):
            send(task_id, key, memo=memo)
        elif told == "ended":
            write_ended_line(task_id, key, target)
    except Exception as e:
        sys.stderr.write("sminos: task: the sending of %s is left as it stands: %s\n"
                         % (key, getattr(e, "message", None) or e))


def door_begins():
    """What every call of the door does before its own lines: the sendings due for more than a minute."""
    for why in resolve_due():
        sys.stderr.write("sminos: task: %s\n" % why)


def _chains(state):
    """The sessions some task's chain of pairs may pass through (§2's `first`, then each pair's successor and, for
    a bound one, its thread's current session), or None when a thread record of a task cannot be read: the prune of
    pairs then waits, since a chain it cannot read might need any of them."""
    th, succ = threads(), state.get("successors") or {}
    reach = set()
    for t in state["tasks"].values():
        a = (t.get("askers") or [{}])[0] if isinstance(t, dict) else {}
        if not isinstance(a, dict) or not a.get("thread"):
            continue
        rec = th.get(a["thread"])
        if rec is None and th.unreadable(a["thread"]):
            return None
        todo = [rec["current"] if rec is not None and rec.get("current") else a.get("session")]
        while todo:
            cur = todo.pop()
            if not cur or cur in reach:
                continue
            reach.add(cur)
            pair = succ.get(cur)
            if isinstance(pair, dict):
                todo.append(pair.get("session"))
                if pair.get("thread"):
                    r = th.get(pair["thread"])
                    if r is None and th.unreadable(pair["thread"]):
                        return None
                    todo.append(r.get("current") if r is not None else None)
    return reach


def _settled(t):
    """Whether nothing of a closed task is still owed: its outcomes read as a list of records, each shown and none
    with a sending still `due`. One that does not read stays, as keeps() reads it (no answer keeps a thread)."""
    outs = t.get("outcomes")
    return isinstance(outs, list) and all(isinstance(o, dict) and o.get("shown") is not None and not _due(o)
                                          for o in outs)


def hourly():
    """sminos_daemon's hourly duty (override_duty): each sending due for more than a minute resolved; then, in one
    step, each pair bound that can be (§2), each task removed whose state is not open, whose closing is more than
    30 days old and none of whose outcomes waits, with its `applied` keys; each `applied` key of an id that names
    no task (an `unknown` verdict) once 30 days old; and each successor pair in no task's chain. What keeps() reads
    as holding a thread is never removed: an open task, an outcome not shown, outcomes that do not read; nor a
    task with a sending still due. Then, in a step of its own once that replace has returned, and where there is no
    store at all, the files' sweep (sweep_files). The problems, one line each."""
    if not os.path.exists(state_path()):
        return sweep_files()
    try:
        _sendable_store(read_state())
    except Refused as e:
        return [e.message]   # an older sminos sends nothing and prunes nothing of a newer store
    _fresh_engine()
    problems = resolve_due()

    def change(st):
        if st is None:
            return
        s, now = st.state, st.now
        for p in list((s.get("successors") or {}).values()):
            if isinstance(p, dict) and p.get("session") and not p.get("thread") and bind(s, p["session"]):
                st.changed = True
        gone = [tid for tid, t in s["tasks"].items() if isinstance(t, dict) and t.get("state") != "open"
                and isinstance(t.get("closed"), dict) and epoch(t["closed"].get("at")) is not None
                and now - epoch(t["closed"]["at"]) > KEPT and _settled(t)]
        for tid in gone:
            del s["tasks"][tid]
        for k, v in list(s["applied"].items()):
            named = v.get("task") if isinstance(v, dict) else None
            old = isinstance(v, dict) and epoch(v.get("at")) is not None and now - epoch(v["at"]) > KEPT
            if named in gone or named not in s["tasks"] and old:
                del s["applied"][k]
                st.changed = True
        reach = _chains(s)
        if reach is not None:
            for left in [k for k in s["successors"] if k not in reach]:
                del s["successors"][left]
                st.changed = True
        if gone:
            st.changed = True
    try:
        step(change)
    except Refused as e:
        problems.append(e.message)
    except OSError as e:      # the replace failed: nothing of it is written, and the sweep reads what is
        problems.append("the store is not pruned: %s" % e)
    return problems + sweep_files()


def named_files(state):
    """The ids the store names, as the sweep asks for them: (every id in any `files` list, every id in any `links`
    list), of any task, on the task, a comment, an outcome or wherever a later version keeps one. A file is kept by
    the first alone and a linked copy by the second alone (B9)."""
    ids = {"files": set(), "links": set()}

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ids and isinstance(v, list):
                    ids[k].update(f["id"] for f in v if isinstance(f, dict) and isinstance(f.get("id"), str))
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk((state or {}).get("tasks"))
    return ids["files"], ids["links"]


def sweep_files():
    """The hourly duty's files step (B7's Y7): under the store's lock, against `state.json` as it is written (none:
    no file is named), each copy no task names and each temporary file a day old removed. Never part of the step
    that prunes, whose change runs before its replace; nothing is removed of a store that cannot be read or is of a
    newer version than this sminos writes."""
    def named():
        state = read_state()
        if state is not None and newer(state):
            raise Refused(EXIT_FAIL, "the store is of version %d, newer than this sminos writes (%d)"
                          % (state["version"], VERSION))
        return named_files(state)
    return files.sweep(named, clock())


# ------------------------------------------------------------ what a person reads


def safe(s):
    """Text someone else wrote, as a terminal prints it on one line (the sheet's `show` rule): CRLF one break, a
    line break or a tab a space, every other C0, DEL and C1 character out."""
    return CONTROLS.sub("", SPACED.sub(" ", str(s)))


def local_time(ts):
    t = epoch(ts)
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t is not None else str(ts)


def acted_words(x):
    """acted_at as a person reads it; where the board recorded the act at another minute, that beside it, since a
    task's history stands in the order the board recorded it."""
    said, recorded = local_time(acted_at(x)), local_time(x["at"])
    return said if said == recorded else "%s (applied %s)" % (said, recorded)


def project_name(pid):
    """The name of the project `pid` as this machine knows it, raw; None when it is unknown here or has no name of
    its own (a registration with none reads as its id)."""
    if not pid:
        return None
    try:
        p = sminos.known_project(pid)
    except (OSError, ValueError):
        p = None
    return p.name if p is not None and p.name and p.name != pid else None


def _project_name(pid):
    if not pid:
        return "—"
    name = project_name(pid)
    return safe(name) if name else pid


def _who(a):
    alias = a.get("alias")
    return safe(alias) if alias else "[%s]" % str(a.get("session") or "")[:8]


def state_words(target):
    if target["runner"] == "maws":
        return "run by MAWS"
    if target["state"] == "running" and target["why"]:
        return "running, %s" % target["why"]   # on another machine, since its move (reader_target)
    if target["state"] == "stopped":
        return "stopped, to be woken" if target["wake"] != "held" else "stopped, held: %s" % (target["why"] or "?")
    return target["state"]


def deferred_words(d):
    """A deferral that stands, as `list` and `show` print it (B8's L10)."""
    return "deferred until %s" % d["until"] if d.get("until") else "deferred, no date"


def row(t, target):
    """A reader's task as one line; one whose deferral stands ends with it."""
    cells = [t["id"], t["class"], '"%s"' % safe(t["title"]), _project_name(t.get("project")),
             "%s (%s)" % (_who(t["askers"][0]), state_words(target)), "due " + (t.get("due") or "—")]
    if t["agentSeq"] > t["seenSeq"]:
        cells.append("Updated")
    if isinstance(t.get("deferred"), dict):
        cells.append(deferred_words(t["deferred"]))
    return "  ".join(cells)


def board_order(t):
    rank = CLASSES.index(t["class"]) if t.get("class") in CLASSES else len(CLASSES)
    return rank, (t.get("due") or "9999-99-99") if t.get("class") == "needed" else "", task_number(t["id"])


def reader_target(state, t, memo):
    """target_of as the readers print it: with its project's name (`project_name`) beside the id."""
    target = target_of(state, t, memo)
    target["project_name"] = project_name(target["project"])
    lives = target.pop("lives", None)
    if lives:
        target["why"] = "it lives on %s" % lives
    return target


def form_of(o):
    """The form an outcome's notice takes, as the readers give it: the stored `form`, 1 where the store has none
    (one an older door made)."""
    return o.get("form", 1)


def files_of(x):
    """A task's, a comment's or an outcome's files as the readers give them: the list stored, `[]` where none."""
    fs = x.get("files") if isinstance(x, dict) else None
    return fs if isinstance(fs, list) else []


def links_of(x):
    """A task's or an agent's comment's linked copies as the readers give them (B9): the stored records that read
    (files.is_link_record), `[]` where none."""
    ls = x.get("links") if isinstance(x, dict) else None
    return [r for r in ls if files.is_link_record(r)] if isinstance(ls, list) else []


def reader_outcome(o, memo=None):
    """An outcome as the readers give it: `retold` always there, null where no tell reopened it (an outcome has the
    field in the store only once it is set, and none written before the tell existed has it), `form` always,
    `files` always, `deferred` always, null but on a deferral's, `by` always, the session that made it where it
    reads and null otherwise, the human's acts among them (B8), `delivery` always, what became of its notice
    (B10: delivery_of, through `memo`), and `press` always, when it was pressed or null (press_of)."""
    return {**o, "retold": o.get("retold"), "form": form_of(o), "files": files_of(o), "deferred": deferral_of(o),
            "by": by_of(o), "delivery": delivery_of(o, memo), "press": press_of(o)} if isinstance(o, dict) else o


PUSHED_AS = {"sent": "delivered", "sent?": "delivered", "woken": "woken", "woken?": "woken"}   # sminos's PUSHED
_DELIVERY = "delivery"   # a call's memo: what the readers asked sminos of the sendings' deliveries


def _sent_event(send):
    """(writer, seq) of the event a sending names, where it reads: a writer that is a string, a sequence that is an
    integer from 1; else None."""
    ev = send.get("event")
    if isinstance(ev, dict) and isinstance(ev.get("writer"), str) and type(ev.get("seq")) is int and ev["seq"] >= 1:
        return ev["writer"], ev["seq"]
    return None


def delivery_of(o, memo=None):
    """What became of an outcome's notice (B10: the execution document's §53 and T4 to T7), judged at the read and
    never stored: null where nothing was sent as a notice (no sending, a due one, a `none`, a `tell`'s, T7); else,
    in this order, the receipt sminos kept for the sending's event in the sending's own project and session
    (sminos.notice_receipts): `delivered` or `woken` for a push, its uncertain form among them (T5), `not-delivered`
    for any other settlement, at the receipt's time, its word as `answer`; the sending's own answer where it was a
    push, at the sending's time (T6); then, for a sending that names an event, what sminos's delivery record says of
    it (sminos.notice_debt): `unknown` where it is no longer owed and no receipt was kept, `owed` where this machine
    judges it still owed (`answer` the sending's); null where it cannot judge, and for a sending that names no event.
    It reads with no lock and writes nothing; `memo` (a call's) reads each session's receipts, delivery record and row
    once however many of its outcomes are asked about."""
    send = o.get("send") if isinstance(o, dict) else None
    if not isinstance(send, dict) or send.get("state") != "sent" or send.get("how") != "notice":
        return None
    asked = memo.setdefault(_DELIVERY, {}) if memo is not None else {}
    event = _sent_event(send)
    project, session = send.get("project"), send.get("session")
    if event is not None:
        k = ("receipts", project, session)
        if k not in asked:
            asked[k] = sminos.notice_receipts(project, session)
        r = (asked[k].get(event[0]) or {}).get(str(event[1]))
        if r is not None:
            return {"state": PUSHED_AS.get(r["outcome"], "not-delivered"), "at": r["at"], "answer": r["outcome"]}
    answer = send.get("answer")
    if answer in PUSHED_AS:
        return {"state": PUSHED_AS[answer], "at": send.get("at"), "answer": answer}
    if event is None:
        return None
    debt = sminos.notice_debt(project, session, *event, memo=asked)   # the record and the row read once a session
    if debt == "settled":
        return {"state": "unknown", "at": None, "answer": None}
    if debt == "owed":
        return {"state": "owed", "at": None, "answer": answer}
    return None


def reader_closed(c):
    """A task's `closed` as the readers give it (B8's §43): as stored, but its `by` and its `press` only where they
    read and its `dismissed` only where it is true."""
    if not isinstance(c, dict):
        return c
    drop = {"by"} if by_of(c) is None else set()
    if c.get("dismissed") is not True:
        drop.add("dismissed")
    return with_press({k: v for k, v in c.items() if k not in drop})


def reader_comment(c, outcomes):
    """A comment as the readers give it: `files` always, an agent's its own, a human's those of the outcome its
    `outcome` names (B7's Y4), so a surface joins nothing; `links` always, an agent's its own, a human's none (B9);
    `press` always, null but on a human's that was pressed."""
    if not isinstance(c, dict):
        return c
    if c.get("by") == "human":
        return {**c, "files": files_of(outcomes.get(c.get("outcome"))), "links": [], "press": press_of(c)}
    return {**c, "files": files_of(c), "links": links_of(c), "press": press_of(c)}


def changed_at(t):
    """When the task last changed (W1), as every reader gives it: the later of its stored `updatedAt` and every time
    it carries (its creation, each comment's, each outcome's and each reopen's, its closing's). So a task written
    before the set's version 6, or changed since by a sminos that writes no `updatedAt`, reads right but for such a
    sminos's revise, which leaves no time (D9). A time that does not read is passed over."""
    times = [t.get("updatedAt"), t.get("createdAt")]
    for field in ("comments", "outcomes", "reopens"):
        times += [x.get("at") for x in (t.get(field) if isinstance(t.get(field), list) else []) if isinstance(x, dict)]
    if isinstance(t.get("closed"), dict):
        times.append(t["closed"].get("at"))
    read = [(epoch(x), x) for x in times if isinstance(x, str) and epoch(x) is not None]
    return max(read)[1] if read else t.get("createdAt")


def reader_task(state, t, memo, day=None):
    """A task as the readers give it; its `deferred` the deferral that stands on `day` (the machine's date by
    default), or null (B8's L3)."""
    out = dict(t)
    out["deferred"] = with_press(deferred_of(t, today() if day is None else day))
    if isinstance(t.get("outcomes"), list):
        out["outcomes"] = [reader_outcome(o, memo) for o in t["outcomes"]]
    if isinstance(t.get("comments"), list):
        by_key = {o.get("key"): o for o in t.get("outcomes") or [] if isinstance(o, dict)}
        out["comments"] = [reader_comment(c, by_key) for c in t["comments"]]
    out["files"] = files_of(t)
    out["links"] = links_of(t)
    out["reopens"] = [with_press(r) for r in t.get("reopens")] if isinstance(t.get("reopens"), list) else []
    out["closed"] = reader_closed(t.get("closed"))
    out["closings"] = closings_of(t)
    out["updatedAt"] = changed_at(t)
    out["project_name"] = project_name(t.get("project"))
    out["target"] = reader_target(state, t, memo)
    out["updated"] = t["agentSeq"] > t["seenSeq"]
    return out


def closed_lately(t, now):
    c = t.get("closed")
    at = epoch(c.get("at")) if isinstance(c, dict) else None
    return t.get("state") != "open" and at is not None and now - at <= KEPT


def sent_words(o):
    """What was sent for an outcome (§5), as `show` prints it: a notice's line ends with what became of it, its
    `delivery` (B10: sminos's receipt or record, never a reading of what arrived; delivery_words), or with what sminos
    answered at the sending where that is null; a tell's with what the bridge answered; "" when nothing was to be
    sent."""
    send = o.get("send") if isinstance(o.get("send"), dict) else {}
    state = send.get("state")
    if state == "due":
        return "sending: due since %s" % local_time(send.get("since"))
    if state == "sent" and send.get("how") == "tell":
        return "told its subagent %s: %s" % (safe(send.get("agent")), safe(send.get("answer")))
    if state == "sent":
        d = o["delivery"] if "delivery" in o else delivery_of(o)
        return "a notice to [%s] %s: %s" % (str(send.get("session") or "")[:8],
                                            "for the live alone" if send.get("liveOnly") else "that may wake",
                                            delivery_words(d) if d else safe(send.get("answer")))
    if state == "none":
        return "not sent: %s" % safe(send.get("why"))
    if o.get("endedLine"):
        return "the ended line, in the log of the project the conversation ended in"
    return ""


def delivery_words(d):
    """What became of a notice as `show` prints it (B10's §53): delivered or woken with the time, sminos's word
    after it where the push could not be confirmed; owed; not delivered, with sminos's word and the time; or no
    longer owed with nothing kept."""
    state = d.get("state")
    if state in ("delivered", "woken"):
        unsure = " (%s)" % safe(d.get("answer")) if d.get("answer") in ("sent?", "woken?") else ""
        return "%s %s%s" % (state, local_time(d.get("at")), unsure)
    if state == "not-delivered":
        return "not delivered (%s) %s" % (safe(d.get("answer")), local_time(d.get("at")))
    if state == "unknown":
        return "no longer owed; what became of it was not kept"
    return "owed"


def file_words(f):
    """One file as `show` prints it: its name, its kind, its size and the path of its copy (B7's Y15)."""
    if not isinstance(f, dict):
        return "?"
    kind = f.get("kind") if f.get("kind") in files.EXTENSION else None
    path = os.path.join(files.files_dir(), files.stored_name(f["id"], kind)) if kind and isinstance(
        f.get("id"), str) and files.FILE_ID.fullmatch(f["id"]) else "?"
    size = files.size_words(f["bytes"]) if type(f.get("bytes")) is int else "?"
    return "%s  %s  %s  %s" % (safe(f.get("name")), safe(f.get("kind")), size, path)


def link_words(r):
    """One linked copy as `show` prints it: its link's path, its kind, its size, when it was copied and the path of
    its copy (B9's §48)."""
    return "%s  %s  %s  copied %s  %s" % (safe(r["path"]), r["kind"], files.size_words(r["bytes"]),
                                          local_time(r["at"]), os.path.join(files.files_dir(),
                                                                            files.linked_name(r["id"])))


def history(t):
    """A task's history by seq: each agent's comment, each act of the human with its word and its text, a
    withdrawal (the closing's, or one a reopen undid), the human's reopens with their reasons; a human's comment and
    its outcome are one line, and a deferral is its outcome's line with its day (B8). Who closed a task (B8's §43):
    another session's done and another session's reopen from their outcomes (`by` the session), a session's own done
    and a dismissal from `closings`, so each is one line whichever sminos reopened the task since; a `by` or an entry
    that does not read is the human's done, or passed over. Under a comment or an act that carries files, one line a
    file; under an agent's comment that carries linked copies, one line a copy (B9)."""
    lines = []
    for c in t.get("comments") or []:
        if c.get("by") == "human":
            continue
        by = c.get("by") or {}
        who = _who(by)
        agent = by.get("agent") if isinstance(by.get("agent"), dict) else None
        if agent:
            who += ", subagent %s" % safe(agent.get("id"))
        lines.append((c["seq"], "comment  %s  %s  \"%s\"" % (local_time(c["at"]), who, safe(c["text"]))))
        lines += [(c["seq"], "  file  " + file_words(f)) for f in files_of(c)]
        lines += [(c["seq"], "  linked  " + link_words(r)) for r in links_of(c)]
    for o in t.get("outcomes") or []:
        said = '  "%s"' % safe(o["text"]) if o.get("text") else ""
        kind = told_kind(o)
        if kind == "deferred":
            until = o["deferred"].get("until")
            lines.append((o["seq"], "deferred  %s  %s%s" % (acted_words(o), "until %s" % safe(until) if until
                                                           else "no date", said)))
        elif kind in ("session-done", "session-reopen"):
            lines.append((o["seq"], "%s  %s  by %s%s" % ("done" if kind == "session-done" else "reopened",
                                                         local_time(o["at"]), _who(o["by"]), said)))
        else:
            w = {"done": "done", "declined": "declined", "comment": "commented"}[o["kind"]]
            lines.append((o["seq"], "%s  %s%s" % (w, acted_words(o), said)))
        lines += [(o["seq"], "  file  " + file_words(f)) for f in files_of(o)]
        told = sent_words(o)
        if told:
            lines.append((o["seq"], "  " + told))
    for c in closings_of(t):
        said = '  "%s"' % safe(c["text"]) if c["text"] else ""
        if c.get("dismissed"):
            lines.append((c["seq"], "dismissed  %s%s" % (acted_words(c), said)))
        else:
            lines.append((c["seq"], "done  %s  by %s%s" % (local_time(c["at"]), _who(c["by"]), said)))
    reopens = [r for r in (t.get("reopens") or []) if isinstance(r, dict)]
    closings = [r.get("was") for r in reopens] + [t.get("closed")]
    for c in closings:     # a withdrawal is recorded nowhere else: the closing, or a reopen's record of it
        if isinstance(c, dict) and c.get("how") == "withdrawn":
            said = '  "%s"' % safe(c["text"]) if c.get("text") else ""
            lines.append((c["seq"], "withdrawn  %s%s" % (local_time(c["at"]), said)))
    for r in reopens:
        said = '  "%s"' % safe(r["text"]) if r.get("text") else ""
        lines.append((r["seq"], "reopened  %s%s" % (acted_words(r), said)))
    return [text for _, text in sorted(lines, key=lambda x: x[0])]


def closed_words(t):
    """The state as `show`'s second line ends it (B8's §43): for a done task, who marked it done (a session as an
    asker is written) or that the human dismissed it and nobody was told; else the state."""
    c = t.get("closed") if isinstance(t.get("closed"), dict) else {}
    if t.get("state") != "done":
        return t["state"]
    if c.get("dismissed") is True:
        return "done, dismissed by the human: nobody was told"
    by = by_of(c)
    return "done by %s" % _who(by) if by is not None else "done"


def show_text(t, target):
    a = t["askers"][0]
    out = [row(t, target)]
    asked = "asked by %s" % _who(a) + (" [%s]" % str(a.get("session"))[:8] if a.get("alias") else "")
    agent = a.get("agent") if isinstance(a.get("agent"), dict) else None
    if agent:
        asked += ", its subagent %s%s" % (safe(agent["id"]), " (%s)" % safe(agent["name"]) if agent.get("name") else "")
    out.append("  %s, at revision %d, %s" % (asked, t["revision"], closed_words(t)))
    changed = changed_at(t)
    out.append("  created %s" % local_time(t["createdAt"]) + (", changed %s" % local_time(changed)
                                                             if epoch(changed) != epoch(t["createdAt"]) else ""))
    if isinstance(t.get("deferred"), dict):
        out.append("  " + deferred_words(t["deferred"]))
    if target["session"] != a.get("session") or target["via"] == "cleared":
        out.append("  told now: [%s] (%s%s)" % (target["session"][:8], state_words(target),
                                               ", after a /clear" if target["via"] == "cleared" else ""))
    body = str(t.get("body") or "")
    if body:
        out.append("")
        for ln in body.replace("\r\n", "\n").split("\n"):
            out.append("    " + CONTROLS.sub("", ln.replace("\t", " ")))
    if files_of(t):
        out += ["", "  files"] + ["    " + file_words(f) for f in files_of(t)]
    if links_of(t):
        out += ["", "  linked"] + ["    " + link_words(r) for r in links_of(t)]
    hist = history(t)
    if hist:
        out.append("")
        out += ["  " + h for h in hist]
    return "\n".join(out)


# ------------------------------------------------------------ the commands


class _Parser(argparse.ArgumentParser):
    """The verbs' parser. A flag is taken whole, never by a prefix (allow_abbrev off): an agent's `--body "text"`
    is refused as unknown rather than read as `--body-file`, whose value would be taken for a file's name."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, **kwargs)

    def error(self, message):
        raise Refused(EXIT_USAGE, message)


LINKS_COPIED = "a file it links by a path is copied to the board"   # B9's §50
USAGE = ("usage: sminos task assign|revise|comment|withdraw|reopen|show|list|waiting|done|decline|defer|undefer|"
         "dismiss|act|kept|stage|file ... (sminos help)")


def parser():
    """The verbs' parser. Each verb answers `-h`/`--help` with its usage and what each flag gives (argparse's help,
    on standard output, exit 0), so `task <verb> --help`, which hands its arguments to these verbs, answers it too;
    an `id` is a task's (`t<n>`)."""
    p = _Parser(prog="sminos task", description="The Task Board: tasks agents give the human, kept on this "
                "machine. A verb's flags: sminos task <verb> --help.")
    sub = p.add_subparsers(dest="op", metavar="<verb>", parser_class=_Parser)

    def verb(name, help):
        return sub.add_parser(name, help=help, description=help)

    def wake(o, whose=""):
        o.add_argument("--wake", dest="wake", action="store_const", const=True, default=None,
                       help=whose + "the human's choice: wake the asker's conversation for this act if it "
                       "has stopped (a blocking task's default)")
        o.add_argument("--no-wake", dest="wake", action="store_const", const=False,
                       help=whose + "the human's choice: do not wake it; it reads the act at its next start (any other "
                       "task's default)")

    def body(o, what="the body", says="", linked=LINKS_COPIED):
        o.add_argument("--body-file", default=None, metavar="F|-", help="%s, read from the file F, or from "
                       "standard input for -%s; %s" % (what, says, linked))

    def due(o):
        o.add_argument("--due", default=None, metavar="YYYY-MM-DD", help="the date it is needed by")
        o.add_argument("--no-due", action="store_true", help="no date")

    def attach(o, whose=""):
        o.add_argument("--attach", action="append", default=[], metavar="F",
                       help=whose + "an image (PNG, JPEG, GIF, WebP) or a video (MP4, MOV, WebM) to copy to the "
                       "board (repeatable)")

    def key(o, whose=""):
        o.add_argument("--key", default=None, metavar="UUID", help=whose + "the act's key: the same command again "
                       "with it answers the first verdict and applies nothing (minted and printed on standard error "
                       "when not given)")

    o = verb("assign", "give the human a task, from a session; prints its id and its line")
    o.add_argument("--class", dest="cls", required=True, choices=CLASSES,
                   help="blocking: the asker is held up until it is done; needed: it is to be done at some point; "
                   "optional")
    o.add_argument("--title", required=True, help="one line the human reads first")
    # The words of `task`'s help (task/cli/human_help.txt), for a session sent here and not to `task`.
    body(o, says=": a guide the human follows with none of your context. Each act in order with what it takes (the "
         "command to paste, the page and where to click, the value to enter) and what they will see; why; and how "
         "the human knows it is done")
    due(o)
    o.add_argument("--tag", action="append", default=[], help="a tag (repeatable)")
    attach(o)
    o.add_argument("--asker-agent", default=None, metavar="ID", help="the subagent that assigns it")
    o.add_argument("--asker-name", default=None, metavar="N", help="that subagent's name")
    o = verb("revise", "change an open task this session is the asker of (it assigned it, or took its asker's "
             "place at a /clear); the fields given are replaced")
    o.add_argument("id")
    o.add_argument("--title", default=None, help="a new title")
    body(o, "a new body")
    o.add_argument("--class", dest="cls", default=None, choices=CLASSES, help="a new class")
    due(o)
    o.add_argument("--tag", action="append", default=[], help="the tags, replacing them (repeatable)")
    o.add_argument("--no-tags", action="store_true", help="no tags")
    attach(o)
    o.add_argument("--detach", action="append", default=[], metavar="NAME",
                   help="a file's name, to take it off the task (repeatable)")
    o = verb("comment", "add a comment to an open task; from a terminal that is no session, the human's comment")
    o.add_argument("id")
    o.add_argument("text", nargs="?", default=None, help="the comment, or give --body-file; from a session, %s"
                   % LINKS_COPIED)
    body(o, "the comment", linked="from a session, " + LINKS_COPIED)
    attach(o)
    key(o, "the human's comment only: ")
    wake(o, "the human's comment only: ")
    o = verb("withdraw", "close an open task this session is the asker of, as no longer needed")
    o.add_argument("id")
    o.add_argument("--reason", default="", help="why, shown to the human")
    o = verb("reopen", "from a terminal that is no session, the human's: put a closed task back on the board, telling "
             "nobody; from a session: open a done task again, saying why")
    o.add_argument("handle", metavar="id[@revision]", help="the task; the human's names the revision read (1 when "
                   "not given)")
    o.add_argument("--comment", default=None, help="a session's only, and needed: why it is not done")
    o.add_argument("--reason", default=None, help="the human's only: why, kept in the task's history (optional)")
    key(o, "the human's only: ")
    o = verb("show", "a task whole: its body and its history, the human's words included")
    o.add_argument("id")
    o.add_argument("--json", action="store_true", help="the task as stored, with its target")
    o = verb("list", "the open tasks, one line each")
    o.add_argument("--closed", action="store_true", help="the closed ones of the last 30 days instead")
    o.add_argument("--all", action="store_true", help="the open ones and those closed in the last 30 days")
    o.add_argument("--mine", action="store_true", help="only those that answer to this session")
    o.add_argument("--json", action="store_true", help="as JSON")
    o = verb("waiting", "the human's acts that no start of their asker has shown yet")
    o.add_argument("--mine", action="store_true", help="only those of this session's tasks")
    o.add_argument("--json", action="store_true", help="as JSON, with each shown act still owed a telling (its "
                   "row's `shown` set)")
    for op in ("done", "decline"):
        o = verb(op, "from a terminal that is no session, the human marks a task done; from a session, that session "
                 "marks it done, saying what was done" if op == "done" else "the human declines a task, saying why")
        whose = "the human's: " if op == "done" else ""
        o.add_argument("handle", metavar="id[@revision]", help="the task, at the revision read (1 when not given)%s"
                       % ("; a revision is the human's" if op == "done" else ""))
        if op == "done":
            o.add_argument("--note", dest="text", default=None, help="a note for the asker; from a session it is "
                           "required, and says what was done")
        else:
            o.add_argument("--reason", dest="text", required=True, help="why, for the asker (not empty)")
        attach(o, "the human's: ")
        key(o, whose)
        wake(o, whose)
    o = verb("defer", "the human's: put an open task off, to a day or with no date; it stays open and its asker is "
             "told")
    o.add_argument("handle", metavar="id[@revision]", help="the task, at the revision read (1 when not given)")
    o.add_argument("--until", default=None, metavar="YYYY-MM-DD", help="the day it returns to the open tasks "
                   "(YYYY-MM-DD); none: no date")
    o.add_argument("--note", dest="text", default=None, help="a note for the asker")
    key(o)
    o.add_argument("--wake", dest="wake", action="store_const", const=True, default=None,
                   help="the human's choice: wake the asker's conversation to tell it if it has stopped")
    o.add_argument("--no-wake", dest="wake", action="store_const", const=False,
                   help="the human's choice: do not wake it; it reads the deferral at its next start (the default)")
    o = verb("undefer", "the human's: move a deferred task back among the open ones")
    o.add_argument("id")
    key(o)
    o = verb("dismiss", "the human's: close an open task as done and tell nobody, for a task that is done already and "
             "whose asker knows it")
    o.add_argument("handle", metavar="id[@revision]", help="the task, at the revision read (1 when not given)")
    o.add_argument("--note", dest="text", default=None, help="a note, kept in the task's history; nobody is told")
    key(o)
    verb("act", "the door: acts as JSON lines on standard input (the human's done, decline, comment, reopen, defer, "
         "undefer and dismiss; a surface's seen; a deliverer's shown and tell), a verdict a line on standard output")
    verb("kept", "what the door keeps for lines given as act takes them, applying nothing: for each, the verdict first "
         "given to that line, refused (key-reused) where the key is another line's, or not-kept")
    o = verb("stage", "copy a file into the board's store and print its id; a surface's, before the human's act that "
             "names it")
    o.add_argument("source", nargs="?", default="-", metavar="F|-", help="the file, or standard input for - (the "
                   "default)")
    o = verb("file", "print a file's bytes; a surface's")
    o.add_argument("id", help="the file's id (64 lower-case hex)")
    o = verb("remind", "the start hook's: the keys it is about to name, then the session's start line")
    o.add_argument("--session", required=True)
    o.add_argument("--source", default="")
    o = verb("shown", "the start hook's: marks the keys named as shown to the session")
    o.add_argument("--session", required=True)
    o.add_argument("--keys", default="")
    o = sub.add_parser("status", add_help=False)    # the tasks' mod's own (§4), in no usage text
    o.add_argument("--session", required=True)
    o.add_argument("--json", action="store_true")
    return p


def caller():
    return os.environ.get("CLAUDE_CODE_SESSION_ID", "")


def need_session():
    s = caller()
    if not UUID.fullmatch(s):
        raise Refused(EXIT_REFUSED, NEEDS_SESSION)
    return s


def refuse_session():
    if caller():
        raise Refused(EXIT_REFUSED, IN_SESSION)


def session_arg(s):
    if not UUID.fullmatch(s or ""):
        raise Refused(EXIT_USAGE, "--session is a session id")
    return s


def task_arg(s):
    if not TASK_ID.fullmatch(s or ""):
        raise Refused(EXIT_USAGE, "%r is no task id (t<n>)" % s)
    return s


def checked_text(what, s, limit, empty=False):
    """Text for the store, held to the door's rule (check_line): empty means the empty string, nothing else."""
    if not isinstance(s, str) or not _no_surrogate(s):
        raise Refused(EXIT_USAGE, "%s is not text" % what)
    if not empty and not s:
        raise Refused(EXIT_USAGE, "%s is empty" % what)
    if len(s) > limit:
        raise Refused(EXIT_USAGE, "%s is longer than %d characters" % (what, limit))
    return s


def checked_title(s):
    checked_text("the title", s, TITLE_MAX)
    if not s.strip():
        raise Refused(EXIT_USAGE, "the title says nothing")
    if CONTROLS.search(s) or SPACED.search(s):
        raise Refused(EXIT_USAGE, "the title is one line, with no control character")
    return s


def checked_due(s):
    if not DATE.fullmatch(s or ""):
        raise Refused(EXIT_USAGE, "--due is a date, YYYY-MM-DD")
    try:
        datetime.date(int(s[:4]), int(s[5:7]), int(s[8:]))
    except ValueError:
        raise Refused(EXIT_USAGE, "--due %s is no date" % s)
    return s


def checked_tags(tags):
    if len(tags) > TAGS_MAX:
        raise Refused(EXIT_USAGE, "at most %d tags" % TAGS_MAX)
    for t in tags:
        if not TAG.fullmatch(t):
            raise Refused(EXIT_USAGE, "a tag is 1 to 32 of a-z, 0-9 and -: %r" % t)
    return list(dict.fromkeys(tags))


def body_from(source, what="the body"):
    """A body from `--body-file F`, or standard input for `-` (less one trailing line ending), strictly UTF-8."""
    try:
        if source == "-":
            if sys.stdin is None or sys.stdin.isatty():
                raise Refused(EXIT_USAGE, "%s -: standard input is a terminal; give it a heredoc or a file" % what)
            raw = sys.stdin.buffer.read()
        else:
            with open(source, "rb") as f:
                raw = f.read()
    except OSError as e:
        raise Refused(EXIT_USAGE, "%s could not be read: %s" % (what, e))
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(EXIT_USAGE, "%s is not UTF-8" % what)
    return text[:-2] if text.endswith("\r\n") else text[:-1] if text.endswith("\n") else text


def reduced_name(name):
    if not name:
        return None
    n = NAME_OUT.sub("-", name)[:64]
    return n or None


def _attached_names(paths, most):
    """The names `--attach` gives its paths (each its last part, Y5), at most `most`, none twice; Refused (2)."""
    if len(paths) > most:
        raise Refused(EXIT_USAGE, "%d files attached: at most %d" % (len(paths), most))
    names = []
    for p in paths:
        n = files.checked_name(os.path.basename(p))
        if n in names:
            raise Refused(EXIT_USAGE, "two files are attached as %s: a name stands once" % n)
        names.append(n)
    return names


def _source(path, read):
    """read(f, what) over the file at `path`, opened for reading; Refused (2) where it cannot be read."""
    try:
        f = open(path, "rb")
    except OSError as e:
        raise Refused(EXIT_USAGE, "%s could not be read: %s" % (path, e.strerror or e))
    with f:
        try:
            return read(f, path)
        except OSError as e:
            raise Refused(EXIT_USAGE, "%s could not be read: %s" % (path, e.strerror or e))


def attach_copies(paths, most):
    """An agent's `--attach`: (name, sminos_task_files.Copy) for each path, read, held to its kind and bound and
    copied with no lock held, in order; the step that names them publishes them (files.publish(held=True)). A
    refusal leaves no copy behind. Each file is read and copied before the next is read."""
    names = _attached_names(paths, most)
    out = []
    try:
        for p, n in zip(paths, names):
            kind, data = _source(p, files.read_source)
            out.append((n, files.copy(data, kind)))
    except BaseException:
        discard(out)
        raise
    return out


def discard(copies):
    for _, c in copies:
        c.discard()


def staged(paths):
    """The human's `--attach` from a terminal (Y14): each path staged (copied and published, sminos_task_files.stage)
    and named, as the door's line names a file; a refusal leaves what was staged before it for the sweep."""
    names = _attached_names(paths, files.ACT_FILES_MAX)
    return [{"id": files.stage(*_source(p, files.read_source))["id"], "name": n} for p, n in zip(paths, names)]


# ------------------------------------------------------------ linked copies (B9's §48 and §49)

BEGAN = [time.monotonic()]   # when the command began, on the monotonic clock: run() sets it (N11)
LINE_PREFIX = "linked: "
REASONS = {
    "folder": "it is a folder",
    "special": "it is no regular file",
    "never": "the board never copies from there",
    "protected": "it is in a folder macOS protects, which this session does not work in; copy it into the project, "
                 "or attach it with --attach if it is a picture or a video",
    "full": "the board's files are full",
    "time": "the copying ran out of time",
    "kept-not": "its copy could not be kept",
}
NOTE_LINE = "linked: a note carries no copy of %s: a file the human should open goes in a comment"


def _link_seam(point, path):
    """A point a test can stand at in a link's copying (`open`: before the file is opened, in the worker); nothing
    here."""


class Linked:
    """One path the words link, with its uses (each `written` and `image`, in order) and what became of it: a copy
    (files.Copy, its kind `kind`) or a reason (§49's code), `why` the error's text for `unreadable`, `kind` for
    `large`."""

    def __init__(self, path):
        self.path, self.uses = path, []
        self.copy = self.kind = self.reason = None
        self.why = ""


def _link_target(path, cwd, home):
    """Where a link's path names a file (N7): itself where it begins `/`; `~` and `~/…` under the home; any other
    joined to the command's directory (an OSError where that could not be read). Nothing is collapsed or expanded
    beyond that."""
    if path.startswith("/"):
        return path
    if path == "~" or path.startswith("~/"):
        return home + path[1:]
    if isinstance(cwd, OSError):
        raise cwd
    return os.path.join(cwd, path)


def _copy_link(lk, cwd, home, guard):
    """One link, in linked_copies' worker (N7, N8, N12): its copy made with no lock held, or its reason. The path is
    resolved one part at a time (links.resolve), each part asked of the privacy test before it is looked at, so a
    path into a folder macOS protects, through a link or not, is never touched there; the never places are held by
    name as written and as resolved, and by identity as the file is reached beneath descriptors, which is the file
    read. Raises nothing for the link."""
    try:
        target = _link_target(lk.path, cwd, home)
        if guard.named(target, target):
            lk.reason = "never"
            return
        real = links.resolve(target, guard.withheld)
        if guard.named(target, real):
            lk.reason = "never"
            return
        _link_seam("open", lk.path)
        fd = guard.open(real)
    except links.Never:
        lk.reason = "never"
        return
    except links.Withheld:
        lk.reason = "protected"
        return
    except (OSError, ValueError) as e:
        lk.reason, lk.why = "unreadable", getattr(e, "strerror", None) or str(e)
        return
    try:
        mode = os.fstat(fd).st_mode
        if stat.S_ISDIR(mode):
            lk.reason = "folder"
            return
        if not stat.S_ISREG(mode):
            lk.reason = "special"
            return
        with os.fdopen(fd, "rb") as f:
            fd = None
            head = files._read_upto(f, files.HEAD)
            bound = files.linked_bound(files.kind_of(head) or files.OTHER)
            data = head + files._read_upto(f, bound + 1 - len(head))
    except OSError as e:
        lk.reason, lk.why = "unreadable", e.strerror or str(e)
        return
    finally:
        if fd is not None:
            os.close(fd)
    if len(data) > bound:
        lk.reason, lk.kind = "large", files.kind_of(head) or files.OTHER
        return
    kind = files.linked_kind(data)
    try:
        lk.copy, lk.kind = files.copy(data, kind, linked=True), kind
    except files.Refused:
        lk.reason = "full"
    except OSError:
        lk.reason = "kept-not"


def _privacy(homes):
    """The privacy test a link's path, and each of its parts, is asked before it is looked at (TCC): sminos's
    read_refused, and the same of each home's protected folders (the account's own where $HOME is another), named
    and resolved, since a part is asked as resolved, with its exception for a process working inside the folder.
    read_refused itself is not changed for its other callers. A home is resolved under the test of the homes as
    named (and the volumes'), so a home inside a protected folder or behind a link into one is not looked up: it is
    kept as named."""
    def test(folders):
        def withheld(p):
            p = links.unaliased(p)
            if sminos.read_refused(p):
                return True
            if not folders:
                return False
            here = sminos._own_cwd()
            return any(sminos._under(p, f) and not (here and sminos._under(here, f)) for f in folders)
        return withheld

    def folders_of(forms):
        return [os.path.join(x, f) for x in forms for f in sminos.PROTECTED_IN_HOME] if sminos.TCC else []
    lexical = test(folders_of(homes))
    forms = list(homes)
    for h in homes:
        try:
            forms.append(links.resolve(h, lexical))     # a part is asked as resolved
        except (links.Withheld, OSError, ValueError):
            pass
    return test(folders_of(forms))


def _homes(home):
    """The home links resolve against, and the account's own where it is another (a session run with HOME set
    elsewhere still screens the account's credential places)."""
    out = [home]
    try:
        own = pwd.getpwuid(os.getuid()).pw_dir
    except (KeyError, OSError):
        own = None
    if own and own.rstrip("/") != home.rstrip("/"):
        out.append(own)
    return out


def linked_copies(text, most, began=None):
    """The copies of the files `text` links (N10, N11): for each path of links_in(text), once, in the order first
    written, a Linked holding its copy or its reason. Past twice `most` copies made, `count`: the step records at
    most `most` (Links.records), and a copy that fails to publish gives its place to the next, the reads still
    bounded. The places are screened under the home links resolve against ($HOME) and the account's own; a working
    directory that cannot be read is the reason only of the links that resolve against it. The links are copied in a
    worker thread, a daemon the command never waits for past `began` + LINK_BY (`began`: the command's start on the
    monotonic clock); what it has finished then is taken, and every link not finished is `time`. A copy the worker
    finishes after that is discarded by the worker itself, under the mutex it hands copies over by, and never
    published. Reads the directory, the home and the clock once. Raises nothing for a link."""
    order, by = [], {}
    for x in links.links_in(text):
        lk = by.get(x["path"])
        if lk is None:
            lk = by[x["path"]] = Linked(x["path"])
            order.append(lk)
        lk.uses.append((x["written"], x["image"]))
    if not order:
        return []
    began = BEGAN[0] if began is None else began
    try:
        cwd = os.getcwd()
    except OSError as e:
        cwd = e
    home, store = os.path.expanduser("~"), sminos.root()
    if not store.startswith("/") and not isinstance(cwd, OSError):
        store = os.path.join(cwd, store)     # a relative SMINOS_HOME is the store's from the working directory
    mutex, state = threading.Lock(), {"abandoned": False}

    def work():
        homes = _homes(home)
        guard = links.Guard(homes, store, _privacy(homes), None if isinstance(cwd, OSError) else cwd)
        made = 0
        for lk in order:
            got = Linked(lk.path)
            if made >= 2 * most:
                got.reason = "count"
            else:
                _copy_link(got, cwd, home, guard)
            with mutex:
                if state["abandoned"]:
                    if got.copy is not None:
                        got.copy.discard()
                    return
                lk.copy, lk.kind, lk.reason, lk.why = got.copy, got.kind, got.reason, got.why
                made += got.copy is not None

    left = began + LINK_BY - time.monotonic()
    if left > 0:
        worker = threading.Thread(target=work, name="linked-copies", daemon=True)
        worker.start()
        worker.join(left)
    with mutex:
        state["abandoned"] = True
        for lk in order:
            if lk.copy is None and lk.reason is None:
                lk.reason = "time"
    return order


def _opens_attached(lk, names, body):
    """Whether the card opens an attached file for every use of this path (N13): in a body, an image whose
    destination's last part is a file's name (B7's Y8), or any use whose destination as written is a file's name
    whole or after `./`; in a comment, the second rule alone."""
    if not names:
        return False
    for written, image in lk.uses:
        if body and image and written.rsplit("/", 1)[-1] in names:
            continue
        if written in names or written.startswith("./") and written[2:] in names:
            continue
        return False
    return True


class Links:
    """A command's linked copies across its step: the Linked of its words, the records the step wrote, and the lines
    it says after (§49). `held`: the records the task held before a revise (N14)."""

    def __init__(self, linked, most, what):
        self.linked, self.most, self.what = linked, most, what
        self.off = False             # a step made again for want of room: no copy is published (N26)
        self.said = []

    def copies(self):
        return [lk.copy for lk in self.linked if lk.copy is not None]

    def again(self):
        """A step made again for want of room (N26): the copies this attempt published are taken back and every other
        copy's temporary file removed, so the second attempt has the room they held."""
        files.unpublish_created(self.copies())
        self.discard()
        self.off = True

    def records(self, at, names, body, held=()):
        """In the step: each copy published on its own, and the records the step writes, in the order the links stand,
        the first `most` of this write's and those N14 keeps (`held`, a revise's); the lines to say kept for
        after."""
        kept = {r["path"]: r for r in held if files.is_link_record(r)}
        out, lines, copied = [], [], []
        for lk in self.linked:
            reason, record, full = lk.reason, None, len(out) >= self.most
            if lk.copy is not None:
                if full:
                    reason = "count"
                elif not self.off and files.publish_linked(lk.copy):
                    record = {"path": lk.path, "id": lk.copy.id, "kind": lk.kind, "bytes": lk.copy.bytes, "at": at}
                else:
                    reason = "kept-not"
            elif reason in ("unreadable", "protected", "time") and lk.path in kept:
                record, reason = (None, "count") if full else (kept[lk.path], "kept")
            if record is not None:
                out.append(record)
                if reason is None:
                    copied.append("%s (%s)" % (safe(lk.path), files.size_words(record["bytes"])))
                    continue
            if reason in ("unreadable", "protected", "kept") and _opens_attached(lk, names, body):
                continue
            lines.append(self.line(lk, reason, record))
        self.said = ([LINE_PREFIX + "copied " + ", ".join(copied)] if copied else []) + lines
        return out

    def line(self, lk, reason, record):
        path = safe(lk.path)
        if reason == "kept":
            why = {"time": "the copying ran out of time", "protected": "it is in a folder macOS protects"}.get(
                lk.reason, lk.why)
            return "%skept the copy of %s made %s: the file could not be read now (%s)" % (
                LINE_PREFIX, path, local_time(record["at"]), safe(why))
        if reason == "unreadable":
            said = "it could not be read (%s)" % safe(lk.why)
        elif reason == "large":
            said = "it is larger than %s" % files.bound_words(lk.kind)
        elif reason == "count":
            said = "%s carries at most %d copies" % (self.what, self.most)
        else:
            said = REASONS[reason]
        return "%snot copied, %s: %s. Its link opens in the MAWS app only" % (LINE_PREFIX, path, said)

    def say(self):
        _say_lines(self.said)

    def discard(self):
        for c in self.copies():
            c.discard()


def say_no_copy(text):
    """A session's done or withdrawal: a note carries no copy; each path its words link is said (§49)."""
    seen = []
    for x in links.links_in(text or ""):
        if x["path"] not in seen:
            seen.append(x["path"])
    _say_lines([NOTE_LINE % safe(p) for p in seen])


def _say_lines(lines):
    """§49's lines on standard error, where there are any, as diagnostics: a standard error that cannot be written
    changes nothing the step did, nor the command's exit."""
    if not lines or sys.stderr is None:      # fd 2 closed when the command began
        return
    try:
        sys.stderr.write("".join(x + "\n" for x in lines))
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


def _task_of(st, tid):
    if st is None or not isinstance(st.state["tasks"].get(tid), dict):
        raise Refused(EXIT_REFUSED, "no task %s on this machine's board" % tid)
    return st.state["tasks"][tid]


def _the_askers(st, t, session, verb):
    if not is_asker(st.state, t, session, {}):
        raise Refused(EXIT_REFUSED, "%s is not this session's to %s: only the session that asked (or the one that "
                                    "took its place at a /clear) does" % (t["id"], verb))


def _new_task(st, asker, project, cls, title, body, due=None, tags=()):
    """A task added in a step of the store: its id."""
    s = st.state
    n = open_count(s)
    if n >= OPEN_MAX:
        raise Refused(EXIT_REFUSED, "the board holds %d open tasks, its most: close some first" % n)
    tid = "t%d" % s["nextId"]
    s["nextId"] += 1
    s["tasks"][tid] = {
        "id": tid, "revision": 1, "state": "open", "class": cls, "title": title, "body": body, "due": due,
        "tags": list(tags), "project": project, "askers": [asker], "born": st.seq, "createdAt": st.at,
        "agentSeq": st.seq, "seenSeq": st.seq, "comments": [], "closed": None, "acts": 0, "outcomes": [],
        "updatedAt": st.at}
    st.changed = True
    return tid


def assign_for(session, cls, title, body, key=None):
    """A task sminos itself gives the human about a session (sminos_arrival), under that session's name, so its
    card leads there. Its id. `key` names what it is about: a second call under it makes no second task."""
    membership = _membership(session)
    asker = asker_of(session, None, membership)

    def change(st):
        made = next((t["id"] for t in st.state["tasks"].values() if key and t.get("key") == key), None)
        if made is None:
            made = _new_task(st, asker, membership[0], cls, title, body)
            if key:
                st.state["tasks"][made]["key"] = key
        return made
    return step(change, create=True)


def withdraw_for(session, tid, reason):
    """assign_for's task withdrawn; nothing where it is open no more."""
    def change(st):
        t = _task_of(st, tid)
        if t["state"] == "open" and is_asker(st.state, t, session, {}):
            _withdraw(st, t, reason)
    step(change)


def _withdraw(st, t, reason):
    t["state"] = "withdrawn"
    t["closed"] = {"how": "withdrawn", "seq": st.seq, "at": st.at, "text": reason}
    _ends_deferral(t)
    t["updatedAt"] = st.at
    st.changed = True


def cmd_assign(a):
    session = need_session()
    cls, title = a.cls, checked_title(a.title)
    body = checked_text("the body", body_from(a.body_file), BODY_MAX, empty=True) if a.body_file is not None else ""
    due = None if a.no_due or a.due is None else checked_due(a.due)
    tags = checked_tags(a.tag)
    agent = None
    if a.asker_agent is not None:
        if not AGENT_ID.fullmatch(a.asker_agent):
            raise Refused(EXIT_USAGE, "--asker-agent is 1 to 128 of A-Z, a-z, 0-9, _ . @ -")
        agent = {"id": a.asker_agent, "name": reduced_name(a.asker_name)}
    membership = _membership(session)
    asker = asker_of(session, agent, membership)
    copies = attach_copies(a.attach, files.TASK_FILES_MAX)
    try:
        lks = Links(linked_copies(body, files.TASK_FILES_MAX), files.TASK_FILES_MAX, "a body")
    except BaseException:
        discard(copies)
        raise

    def change(st):
        s = st.state
        if bind(s, session):
            st.changed = True
        if open_count(s) >= OPEN_MAX:   # before any copy is published
            raise Refused(EXIT_REFUSED, "the board holds %d open tasks, its most: close some first" % open_count(s))
        files.publish([c for _, c in copies], held=True)
        records = lks.records(st.at, [n for n, _ in copies], True)
        tid = _new_task(st, asker, membership[0], cls, title, body, due, tags)
        if copies:
            s["tasks"][tid]["files"] = [c.record(n) for n, c in copies]
        if records:
            s["tasks"][tid]["links"] = records
        return tid
    try:
        tid = step(change, create=True, again=lks.again if lks.copies() else None)
    finally:
        discard(copies)
        lks.discard()
    print("%s %s %s" % (tid, cls, json.dumps(title, ensure_ascii=False)), flush=True)
    lks.say()


def cmd_revise(a):
    session = need_session()
    tid = task_arg(a.id)
    fields = {}
    if a.title is not None:
        fields["title"] = checked_title(a.title)
    if a.body_file is not None:
        fields["body"] = checked_text("the body", body_from(a.body_file), BODY_MAX, empty=True)
    if a.cls is not None:
        fields["class"] = a.cls
    if a.no_due:
        fields["due"] = None
    elif a.due is not None:
        fields["due"] = checked_due(a.due)
    if a.no_tags:
        fields["tags"] = []
    elif a.tag:
        fields["tags"] = checked_tags(a.tag)
    if not fields and not a.attach and not a.detach:
        raise Refused(EXIT_USAGE, "revise %s: nothing to change (--title, --body-file, --class, --due, --tag, "
                                  "--attach, --detach)" % tid)
    copies = attach_copies(a.attach, files.TASK_FILES_MAX)
    try:
        lks = Links(linked_copies(fields["body"], files.TASK_FILES_MAX) if "body" in fields else [],
                    files.TASK_FILES_MAX, "a body")
    except BaseException:
        discard(copies)
        raise

    def change(st):
        t = _task_of(st, tid)
        if bind(st.state, session):
            st.changed = True
        _the_askers(st, t, session, "revise")
        if t["state"] != "open":
            raise Refused(EXIT_REFUSED, "%s is %s: only an open task is revised" % (tid, t["state"]))
        held = files_of(t)
        names = [r.get("name") if isinstance(r, dict) else None for r in held]
        for n in a.detach:
            if n not in names:
                raise Refused(EXIT_REFUSED, "%s holds no file named %s" % (tid, json.dumps(n, ensure_ascii=False)))
        # Detached first, then attached: a file attached under a name the task holds replaces that one in its place.
        held = [r for r, n in zip(held, names) if n not in a.detach]
        for n, c in copies:
            at = next((i for i, r in enumerate(held) if isinstance(r, dict) and r.get("name") == n), None)
            if at is None:
                held.append(c.record(n))
            else:
                held[at] = c.record(n)
        if len(held) > files.TASK_FILES_MAX:
            raise Refused(EXIT_REFUSED, "%s would hold %d files: a task holds at most %d"
                          % (tid, len(held), files.TASK_FILES_MAX))
        files.publish([c for _, c in copies], held=True)
        if "body" in fields:
            # N13, N14: this write's records, and those of a path whose file could not be read now.
            records = lks.records(st.at, [r.get("name") for r in held if isinstance(r, dict)], True, links_of(t))
            if records:
                t["links"] = records
            else:
                t.pop("links", None)
        t.update(fields)
        if a.attach or a.detach:
            if held:
                t["files"] = held
            else:
                t.pop("files", None)
        t["revision"] += 1
        t["agentSeq"] = st.seq
        t["updatedAt"] = st.at
        st.changed = True
        return t["revision"]
    try:
        revision = step(change, again=lks.again if lks.copies() else None)
    finally:
        discard(copies)
        lks.discard()
    print("%s revision %d" % (tid, revision), flush=True)
    lks.say()


def cmd_comment(a):
    tid = task_arg(a.id)
    if a.body_file is not None and a.text is not None:
        raise Refused(EXIT_USAGE, "comment %s: a text or --body-file, not both" % tid)
    text = body_from(a.body_file, "the comment") if a.body_file is not None else a.text
    session = caller()
    if text is None and not (a.attach and not session):
        raise Refused(EXIT_USAGE, "comment %s: no text (a last argument, or --body-file F|-)" % tid)
    if not session:
        # The human's comment is the door's line: the door's check is its only one. With files it needs no words.
        line = {"act": "comment", "task": tid, "text": text or "", "wake": a.wake}
        if a.attach:
            line["files"] = staged(a.attach)
        return human_act(line, a.key)
    need_session()
    checked_text("the comment", text, TEXT_MAX)
    if a.key is not None or a.wake is not None:
        raise Refused(EXIT_USAGE, "--key and --wake are the human's, at a terminal that is no session")
    alias = _membership(session)[1]
    copies = attach_copies(a.attach, files.ACT_FILES_MAX)
    try:
        lks = Links(linked_copies(text, files.ACT_FILES_MAX), files.ACT_FILES_MAX, "a comment")
    except BaseException:
        discard(copies)
        raise

    def change(st):
        t = _task_of(st, tid)
        if bind(st.state, session):
            st.changed = True
        if t["state"] != "open":
            raise Refused(EXIT_REFUSED, "%s is %s: a closed task takes no comment" % (tid, t["state"]))
        files.publish([c for _, c in copies], held=True)
        records = lks.records(st.at, [name for name, _ in copies], False)
        n = len(t["comments"]) + 1
        entry = {"n": n, "seq": st.seq, "by": {"session": session, "alias": alias, "agent": None}, "at": st.at,
                 "text": text, "outcome": None}
        if copies:
            entry["files"] = [c.record(name) for name, c in copies]
        if records:
            entry["links"] = records
        t["comments"].append(entry)
        t["agentSeq"] = st.seq
        t["updatedAt"] = st.at
        st.changed = True
        return n
    try:
        n = step(change, again=lks.again if lks.copies() else None)
    finally:
        discard(copies)
        lks.discard()
    print("%s comment %d" % (tid, n), flush=True)
    lks.say()


def cmd_withdraw(a):
    session = need_session()
    tid = task_arg(a.id)
    reason = checked_text("the reason", a.reason, TEXT_MAX, empty=True)

    def change(st):
        t = _task_of(st, tid)
        if bind(st.state, session):
            st.changed = True
        _the_askers(st, t, session, "withdraw")
        if t["state"] != "open":
            raise Refused(EXIT_REFUSED, "%s is %s: only an open task is withdrawn" % (tid, t["state"]))
        _withdraw(st, t, reason)
    step(change)
    print("%s withdrawn" % tid, flush=True)
    say_no_copy(reason)


def cmd_reopen(a):
    """`reopen` is two verbs by its caller, as `comment` is (B6's W6): from a terminal that is no session, the human's
    reopen of a closed task, the door's line; inside a session, any session's reopen of a done task, with a comment
    (B8's L31). Where the session is not the task's target, its reopen makes an outcome of a comment's kind with no
    words and no wake, marked `form` 6, which the comment names, and is told by told_of as a comment with no wake
    choice and sent once the step is applied (L42); its own makes nothing more than the asker's did. It reads and
    writes no `closings`."""
    if not caller():
        if a.comment is not None:
            raise Refused(EXIT_USAGE, "--comment is a session's, from inside one; the human's reopen takes --reason")
        m = HANDLE.fullmatch(a.handle or "")
        if not m:
            raise Refused(EXIT_USAGE, "%r is no task (t7, or t7@2 for the revision read)" % a.handle)
        # The door's line made for the caller: the door's check (check_line) is its only one.
        return human_act({"act": "reopen", "task": m.group(1), "revision": int(m.group(2) or 1),
                          "text": a.reason if a.reason is not None else ""}, a.key)
    session = need_session()
    if a.reason is not None or a.key is not None or "@" in (a.handle or ""):
        raise Refused(EXIT_USAGE, "--reason, --key and a revision are the human's, at a terminal that is no session")
    if a.comment is None:
        raise Refused(EXIT_USAGE, "the following arguments are required: --comment")
    tid = task_arg(a.handle)
    text = checked_text("the comment", a.comment, TEXT_MAX)
    membership = _membership(session)
    alias = membership[1]
    closer = closer_of(session, membership)
    lks = Links(linked_copies(text, files.ACT_FILES_MAX), files.ACT_FILES_MAX, "a comment")

    def change(st):
        if st is not None and bind(st.state, session):
            st.changed = True
        t = _task_of(st, tid)
        if t["state"] != "done":
            raise Refused(EXIT_REFUSED, "%s is %s: only a done task is reopened" % (tid, t["state"]))
        n = open_count(st.state)
        if n >= OPEN_MAX:
            raise Refused(EXIT_REFUSED, "the board holds %d open tasks, its most: close some first" % n)
        records = lks.records(st.at, [], False)
        target = target_of(st.state, t, {})
        t["state"] = "open"
        t["closed"] = None
        t["revision"] += 1
        _ends_deferral(t)
        comment = {"n": len(t["comments"]) + 1, "seq": st.seq, "by": {"session": session, "alias": alias,
                                                                       "agent": None}, "at": st.at, "text": text,
                   "outcome": None}
        if records:
            comment["links"] = records
        t["comments"].append(comment)
        t["agentSeq"] = st.seq
        t["updatedAt"] = st.at
        st.changed = True
        if target["session"] == session:
            return t["revision"], None
        # Another session's reopen (L42): its outcome, which its comment names; told as a comment with no wake.
        outcome = _session_outcome(st, t, "comment", "", False, FORM_REOPEN, closer)
        comment["outcome"] = outcome["key"]
        return t["revision"], _told(st, t, outcome, target, {"act": "comment", "wake": None})
    try:
        answer = step(_refusal_kept(change), again=lks.again if lks.copies() else None)
    finally:
        lks.discard()
    revision, made = _refused_after(answer)
    print("%s reopened: revision %d" % (tid, revision), flush=True)
    if made is not None:
        settle_made(*made)
    lks.say()


def _refusal_kept(change):
    """`change` with its refusal returned rather than raised, so the step still writes what it changed before the
    refusal: a /clear's pair it bound (§43: "nothing but a pair the step bound"). Each check of the session's done and
    reopen comes before anything else of the task is touched."""
    def kept(st):
        try:
            return change(st)
        except Refused as e:
            return e
    return kept


def _refused_after(answer):
    """The step's answer, or its refusal raised now that the step is over."""
    if isinstance(answer, Refused):
        raise answer
    return answer


def _session_outcome(st, t, kind, text, wake, form, closer):
    """The outcome another session's done or reopen makes (B8's §43): the next act's key, this step's seq and time,
    the task's revision now, the closer as its `by`, not shown and nothing sent yet."""
    t["acts"] = t["acts"] + 1
    outcome = {"key": "%s.%d" % (t["id"], t["acts"]), "seq": st.seq, "kind": kind, "at": st.at,
               "revision": t["revision"], "text": text, "wake": wake, "shown": None, "send": None, "endedLine": None,
               "form": form, "by": closer}
    t["outcomes"].append(outcome)
    return outcome


def _told(st, t, outcome, target, line):
    """How the target is told of an outcome a session's step made, by the door's own table (told_of) with the line a
    human's act with no wake choice would be; a sending made due in the same step where it is `now` or `wake`. What
    settle_made is handed once the step is applied."""
    told = told_of(target, t, line, outcome)
    if told in ("now", "wake"):
        outcome["send"] = {"state": "due", "since": st.at, "seq": st.seq}
    return told, t["id"], outcome["key"], target


def human_act(fields, key):
    """A door's line made for the caller (done, decline, the human's comment, reopen, defer, undefer, dismiss): its key
    printed on standard error before anything is applied, then the verdict; exit 0 for applied, 3 otherwise."""
    refuse_session()
    if key is None:
        key = str(uuid.uuid4())
    elif not UUID.fullmatch(key):
        raise Refused(EXIT_USAGE, "--key is a UUID")
    line = check_line({"v": V, "key": key, **fields})
    sys.stderr.write("key %s\n" % key)
    sys.stderr.flush()
    door_begins()
    verdict = door_line(line, {})
    return 0 if verdict["verdict"] == "applied" else EXIT_REFUSED


def cmd_done(a, act):
    """`done` is two verbs by its caller (B8's L24): from a terminal that is no session, the human's, the door's line;
    inside a session, that session's (_session_done). `decline` stays the human's alone."""
    if act == "done" and caller():
        return _session_done(a)
    refuse_session()
    m = HANDLE.fullmatch(a.handle or "")
    if not m:
        raise Refused(EXIT_USAGE, "%r is no task (t7, or t7@2 for the revision read)" % a.handle)
    # The door's line made for the caller: the door's check (check_line) is its only one. Its files, from a
    # terminal, are staged first and named in it (Y14); one refused applies nothing.
    line = {"act": act, "task": m.group(1), "revision": int(m.group(2) or 1), "text": a.text or "", "wake": a.wake}
    if a.attach:
        line["files"] = staged(a.attach)
    return human_act(line, a.key)


def cmd_defer(a):
    """`sminos task defer <id>[@revision] [--until D] [--note N] [--wake|--no-wake] [--key K]`: the door's line made
    for a caller that is no session (B8's L10). No `--until` is no date; one that is no date applies nothing (2)."""
    refuse_session()
    m = HANDLE.fullmatch(a.handle or "")
    if not m:
        raise Refused(EXIT_USAGE, "%r is no task (t7, or t7@2 for the revision read)" % a.handle)
    if a.until is not None and not _a_day(a.until):
        raise Refused(EXIT_USAGE, "--until %s is no date (YYYY-MM-DD)" % a.until)
    return human_act({"act": "defer", "task": m.group(1), "revision": int(m.group(2) or 1), "text": a.text or "",
                      "until": a.until, "wake": a.wake}, a.key)


SESSION_DONE_NOTE = "a session's done says what was done: --note \"\u2026\""
SESSION_DONE_HUMANS = "a revision, --key, --wake and --attach are the human's, at a terminal that is no session"


def _session_done(a):
    """`sminos task done <id> --note "..."` inside a session (B8's L24 to L28, §43): its arguments checked before the
    store is read (a note, 1 to 10,000 characters; none of the human's flags), the closer read, then one step. The
    task's target is read once in it: where it is the caller the done is its own, recorded on the closing and in
    `closings` and told to nobody; else another session's, with an outcome of kind `done` marked `form` 5, its wake
    the task's class's default, told by told_of as the human's done with no wake choice. `t7 done` is printed once the
    step is applied, and the sending made after it (settle_made), so a failed sending changes neither."""
    session = need_session()
    if not a.text:
        raise Refused(EXIT_USAGE, SESSION_DONE_NOTE)
    m = HANDLE.fullmatch(a.handle or "")
    if m and m.group(2) or a.key is not None or a.wake is not None or a.attach:
        raise Refused(EXIT_USAGE, SESSION_DONE_HUMANS)
    tid = task_arg(a.handle)
    note = checked_text("the note", a.text, TEXT_MAX)
    closer = closer_of(session)

    def change(st):
        if st is not None and bind(st.state, session):
            st.changed = True
        t = _task_of(st, tid)
        if t["state"] != "open":
            raise Refused(EXIT_REFUSED, "%s is %s: only an open task is marked done" % (tid, t["state"]))
        target = target_of(st.state, t, {})
        mine = target["session"] == session
        _closes(t, {"how": "done", "seq": st.seq, "at": st.at, "text": note, "by": closer}, kept=mine)
        t["updatedAt"] = st.at
        st.changed = True
        if mine:
            return None
        outcome = _session_outcome(st, t, "done", note, t.get("class") == "blocking", FORM_SESSION, closer)
        return _told(st, t, outcome, target, {"act": "done", "wake": None})
    made = _refused_after(step(_refusal_kept(change)))
    print("%s done" % tid, flush=True)
    if made is not None:
        settle_made(*made)
    say_no_copy(note)
    return 0


def cmd_dismiss(a):
    """`sminos task dismiss <id>[@revision] [--note N] [--key K]`: the door's line made for a caller that is no
    session (B8's L33); refused inside one."""
    refuse_session()
    m = HANDLE.fullmatch(a.handle or "")
    if not m:
        raise Refused(EXIT_USAGE, "%r is no task (t7, or t7@2 for the revision read)" % a.handle)
    return human_act({"act": "dismiss", "task": m.group(1), "revision": int(m.group(2) or 1), "text": a.text or ""},
                     a.key)


def cmd_undefer(a):
    """`sminos task undefer <id> [--key K]`: the door's line made for a caller that is no session (B8's L10)."""
    refuse_session()
    return human_act({"act": "undefer", "task": task_arg(a.id)}, a.key)


def cmd_stage(a):
    """`sminos task stage [F|-]`: the bytes copied into the board's store (Y11), its id, kind and size printed. Any
    caller: it changes no task, and a copy no act names is the sweep's a day later."""
    if a.source == "-":
        if sys.stdin is None or sys.stdin.isatty():
            raise Refused(EXIT_USAGE, "stage -: standard input is a terminal; give it a file or a pipe")
        try:
            kind, data = files.read_source(sys.stdin.buffer, "standard input")
        except OSError as e:
            raise Refused(EXIT_USAGE, "standard input could not be read: %s" % (e.strerror or e))
    else:
        kind, data = _source(a.source, files.read_source)
    got = files.stage(kind, data)
    print(jline({"v": V, "set": SET, "file": got}))
    return 0


def cmd_file(a):
    """`sminos task file <id>`: the file's bytes on standard output and nothing else (Y19), read beneath directory
    descriptors; exit 2 for an id that is not one, 3 where the store holds no such file."""
    if not files.FILE_ID.fullmatch(a.id or ""):
        raise Refused(EXIT_USAGE, "%r is no file's id (64 lower-case hex)" % a.id)
    data = files.read_file(a.id)
    if data is None:
        raise Refused(EXIT_REFUSED, "no file %s in the board's store" % a.id)
    sys.stdout.flush()
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
    return 0


def cmd_act(_a):
    refuse_session()
    lines = read_lines(sys.stdin.buffer.read() if sys.stdin is not None else b"")
    door_begins()
    memo = {}
    for line in lines:
        door_line(line, memo)
    return 0


def cmd_kept(_a):
    """`sminos task kept`: for each line on standard input, checked as the door checks it, what the door keeps for it
    (kept_answer), or `not-kept`. A surface that must fetch a press's files before it hands the line over asks this
    first, so a press already applied is answered and never made twice. It takes no lock, applies and keeps nothing,
    sends nothing, and looks for no file a line names. It answers for the door: a session is refused (3), and so is a
    store the door would refuse (1)."""
    refuse_session()
    lines = read_lines(sys.stdin.buffer.read() if sys.stdin is not None else b"")
    state = _reader_state()
    if newer(state):
        raise Refused(EXIT_FAIL, NEWER % (state["version"], VERSION))
    for line in lines:
        print(verdict_line(kept_answer(state, line)
                           or {"v": V, "key": line["key"], "act": line["act"], "verdict": "not-kept"}))
    return 0


def _reader_state():
    state = read_state()
    return state if state is not None else new_state()


def _mine(a):
    if not a.mine:
        return None
    return need_session()


def cmd_list(a):
    mine = _mine(a)
    state, now, memo = _reader_state(), clock(), {}
    tasks = sorted(state["tasks"].values(), key=lambda t: task_number(t["id"]))
    if a.all:
        tasks = [t for t in tasks if t.get("state") == "open" or closed_lately(t, now)]
    elif a.closed:
        tasks = [t for t in tasks if closed_lately(t, now)]
    else:
        tasks = [t for t in tasks if t.get("state") == "open"]
    day = today(now)
    rows = [reader_task(state, t, memo, day) for t in tasks]
    if mine is not None:
        rows = [r for r in rows if r["target"]["session"] == mine]
    if a.json:
        print(jline({"v": V, "set": SET, "seq": state["seq"], "tasks": rows}))
        return 0
    if not rows:
        print("no %s on this machine's board" % ("tasks" if a.all else "closed tasks" if a.closed else "open tasks"))
        return 0
    # Every open task is listed; those whose deferral stands after the others, in the board's order among themselves.
    for r in sorted(rows, key=lambda r: (isinstance(r.get("deferred"), dict), board_order(r))):
        print(row(r, r["target"]))
    return 0


def cmd_show(a):
    tid = task_arg(a.id)
    state = _reader_state()
    t = state["tasks"].get(tid)
    if not isinstance(t, dict):
        raise Refused(EXIT_REFUSED, "no task %s on this machine's board" % tid)
    r = reader_task(state, t, {})
    if a.json:
        print(jline({"v": V, "set": SET, "seq": state["seq"], "task": r}))
        return 0
    print(show_text(r, r["target"]), flush=True)
    if not caller():
        # The human read this snapshot: a `seen` for its seq, a step of its own after the print.
        try:
            apply_line({"v": V, "key": str(uuid.uuid4()), "act": "seen", "task": tid, "seq": state["seq"]})
        except (Refused, OSError) as e:
            sys.stderr.write("sminos: task show: what was read is not marked seen: %s\n"
                             % getattr(e, "message", e))
    return 0


def owed_telling(o):
    """Whether a shown outcome is still owed a telling: its act asked for a wake, no tell has reopened it, and nothing
    was appended for it (`send` null or `none`). A start line is context and starts no turn, so a deliverer that was
    cut off between its session's start hook and its `tell` still finds it in `waiting --json`."""
    send = o.get("send")
    return (o.get("wake") is True and o.get("retold") is None
            and (send is None or isinstance(send, dict) and send.get("state") == "none"))


def cmd_waiting(a):
    """The outcomes no start has shown; with --json, also each shown one still owed a telling (owed_telling), its
    row's `shown` telling the two apart. The text form, which the start line's count points at, is the first alone."""
    mine = _mine(a)
    state, memo = _reader_state(), {}
    rows = []
    for t in state["tasks"].values():
        target = None
        for o in t.get("outcomes") or []:
            if o.get("shown") is not None and not (a.json and owed_telling(o)):
                continue
            target = target or reader_target(state, t, memo)
            if mine is not None and target["session"] != mine:
                continue
            rows.append({"key": o["key"], "task": t["id"], "state": t["state"], "kind": o["kind"], "seq": o["seq"],
                         "at": o["at"], "wake": o["wake"], "shown": o.get("shown"), "send": o.get("send"),
                         "retold": o.get("retold"), "form": form_of(o), "deferred": deferral_of(o),
                         "by": by_of(o), "press": press_of(o), "target": target, "told_kind": told_kind(o)})
    rows.sort(key=lambda r: (r["seq"], r["key"]))
    said = [(r, r.pop("told_kind")) for r in rows]
    if a.json:
        print(jline({"v": V, "set": SET, "seq": state["seq"], "waiting": rows}))
        return 0
    for r, kind in said:
        print("%s  %s  %s" % (r["key"], word(kind, r["task"]), acted_words(r)))
    return 0


def cmd_remind(a):
    """The start hook's first call: a witnessed /clear's pair registered, this session's pairs bound, then the keys
    of the outcomes it is about to name on a line of their own, and the start line. It marks nothing."""
    session = session_arg(a.session)
    if not os.path.exists(state_path()):
        print("")
        return 0
    _fresh_engine()
    if a.source == "clear":
        try:
            left = sminos.cleared_witness(session, "clear")[0]
        except (OSError, ValueError):
            left = ""
        if left:
            try:
                cleared(left, session)       # the full wait: a pair not written here may be written nowhere
            except Refused as e:
                if e.code != EXIT_BUSY:
                    raise
    try:
        bind_step(session, wait=HOOK_LOCK_WAIT)
    except Refused as e:
        if e.code != EXIT_BUSY:
            raise
    state = _reader_state()
    keys, text = start_of(state, session)
    print(" ".join(keys))
    if text:
        print(text)
    if a.source == "fork" and open_count(state):
        print(FORK)
    return 0


def cmd_shown(a):
    """The start hook's second call: each key named that still waits and whose target is this session now, marked
    shown to it; nothing takes the place of one passed over. Its pairs bound in the same step."""
    session = session_arg(a.session)
    keys = [k for k in (a.keys or "").split(",") if k]
    for k in keys:
        if not OUTCOME_KEY.fullmatch(k):
            raise Refused(EXIT_USAGE, "--keys holds outcome keys, t<n>.<m>: %r" % k)
    if not keys:
        # An ordinary start's call with nothing to mark: the lock only when a pair waits to be bound.
        state = read_state()
        if state is None or not unbound_for(state, session):
            print("")
            return 0
    _fresh_engine()

    def change(st):
        if st is None:
            return []
        s, marked = st.state, []
        if bind(s, session):
            st.changed = True
        for k in keys:
            t = s["tasks"].get(k.split(".")[0])
            o = _outcome(t, k) if isinstance(t, dict) else None
            if o is not None and o.get("shown") is None and k not in marked \
                    and target_of(s, t)["session"] == session:   # afresh, as the door's shown (§2)
                o["shown"] = {"at": st.at, "session": session}
                marked.append(k)
        if marked:
            st.changed = True
        return marked
    print(" ".join(step(change)))
    return 0


MINE_MAX = 50      # the open blocking tasks `status` names a session as having assigned, newest first


def board_of(now=None):
    """The board's address for a session's line: `{"url"}` as registered (X4: the board's own complete address,
    not an origin) of the registration board_registrations chooses, or None."""
    chosen = next((r for r in board_registrations(now) if r["chosen"]), None)
    return {"url": chosen["url"]} if chosen else None


def board_registrations(now=None):
    """Every registration board_of reads, in its order, each {url, reach, alive, beat (epoch s or None), pid,
    chosen}; the rule is board_of's (below). daemon run's Task Board status (the events spec's M5) keeps its
    deadlines and its exit watches by these: a heartbeat going stale, a pid ending.

    The rule, for the board's address on a session's line (X4): the registrations under tasks/surfaces/ read by the rule the
    sheet's command read its own version-1 ones by (sminos_sheet.surfaces): only names ending in `.json`, the
    sheet's fields and bounds, alive while the heartbeat is at most 30 s old and the pid runs; `mawsd` first, then
    by name; a `local` one does not suit a session over SSH, a `remote` one does. The sheet's own suiting moved with
    its registration's version 2 (MAWS's C6.4: no version-1 registration suits a session over SSH there); the
    board's registration has no second version, so its rule is kept here as it was. One whose date or pid cannot be
    read is not alive, nor is one whose process ended and is not reaped yet: a signal still finds it, and its exit,
    told once, may have been told by then."""
    sheet, now = sminos.sheet_module(), clock() if now is None else now
    d = os.path.join(tasks_dir(), "surfaces")
    try:
        names = sorted(n for n in os.listdir(d) if n.endswith(".json"))
    except OSError:
        return []
    regs = []
    for n in names:
        try:
            with open(os.path.join(d, n), encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):        # gone since the listing, half-written, not JSON
            continue
        if not (isinstance(r, dict) and r.get("v") == 1 and isinstance(r.get("name"), str)
                and sheet.SURFACE_NAME_RE.fullmatch(r["name"]) and type(r.get("pid")) is int and r["pid"] >= 1
                and isinstance(r.get("url"), str) and 0 < len(r["url"]) <= sheet.SURFACE_URL_MAX
                and r.get("reach") in ("local", "remote") and isinstance(r.get("heartbeatAt"), str)
                and sheet.TIME_RE.fullmatch(r["heartbeatAt"])):
            continue
        try:                              # a well-shaped date that is no date, a pid the platform cannot hold
            beat = epoch(r["heartbeatAt"])
            alive = beat is not None and now - beat <= sheet.HEARTBEAT_S and sminos.pid_alive(r["pid"]) \
                and sminos.sibling_module("sminos_waiter").process_state(r["pid"]) not in ("gone", "zombie")
        except (ValueError, OverflowError, OSError):
            alive = False
        try:
            beat_at = epoch(r["heartbeatAt"])
        except (ValueError, OverflowError):
            beat_at = None
        regs.append((r["name"] != "mawsd", r["name"], n, {"url": r["url"], "reach": r["reach"], "alive": alive,
                                                           "beat": beat_at, "pid": r["pid"], "chosen": False}))
    out = [x[-1] for x in sorted(regs, key=lambda x: x[:3])]
    chosen = _chosen(out, bool(os.environ.get("SSH_CONNECTION")))
    if chosen is not None:
        chosen["chosen"] = True
    return out


def _chosen(regs, remote):
    return next((r for r in regs if r["alive"] and (r["reach"] == "remote" or not remote)), None)


def board_choice(regs, remote):
    """board_of's answer from board_registrations' list for a session local to this machine or (`remote`) one over
    SSH, whatever this process's own environment: daemon run's Task Board status keeps both, and each session's
    mod takes the one its own environment names."""
    chosen = _chosen(regs, remote)
    return {"url": chosen["url"]} if chosen else None


def cmd_status(a):
    """The tasks' mod's read (§4): this session's target's open tasks counted, the open blocking tasks it assigned
    itself (its own new ones raise the human's notification), and the board's address. A reader: no lock, no
    write, no pair bound, and no migration (sminos.main dispatches it ahead), since the mod runs it on a timer."""
    session = session_arg(a.session)
    if not a.json:
        raise Refused(EXIT_USAGE, "status answers --json only")
    print(jline(status_answer(session, _reader_state(), {}, today(), board_of())))
    return 0


def status_answer(session, state, memo, day, board):
    """`status`'s answer for `session` (§4), over a store read once, a call's memo (target_of's), the day and the
    board's address, which a caller answering many sessions (daemon run's Task Board status, the events spec's
    M5) shares across them."""
    open_ = [t for t in state["tasks"].values() if t.get("state") == "open"]
    # What waits on the human now: a task whose deferral stands is not counted (B8's L11); `mine` is as it was.
    target = [t for t in open_ if target_session(state, t, memo) == session and deferred_of(t, day) is None]
    mine = sorted((t for t in open_ if t.get("class") == "blocking" and (t.get("askers") or [{}])[0].get("session")
                   == session), key=lambda t: -t["born"])[:MINE_MAX]
    return {"v": V, "seq": state["seq"],
            "open": {"count": len(target), "blocking": sum(1 for t in target if t.get("class") == "blocking")},
            "mine": [{"id": t["id"], "title": t["title"], "born": t["born"]} for t in mine],
            "board": board}


VERBS = {"assign": cmd_assign, "revise": cmd_revise, "comment": cmd_comment, "withdraw": cmd_withdraw,
         "reopen": cmd_reopen, "show": cmd_show, "list": cmd_list, "waiting": cmd_waiting,
         "done": lambda a: cmd_done(a, "done"), "decline": lambda a: cmd_done(a, "decline"), "act": cmd_act,
         "kept": cmd_kept,
         "defer": cmd_defer, "undefer": cmd_undefer, "dismiss": cmd_dismiss,
         "remind": cmd_remind, "shown": cmd_shown, "status": cmd_status, "stage": cmd_stage, "file": cmd_file}


def run(argv):
    BEGAN[0] = time.monotonic()
    if not argv:
        raise Refused(EXIT_USAGE, USAGE)
    a = parser().parse_args(argv)
    if a.op not in VERBS:
        raise Refused(EXIT_USAGE, USAGE)
    if a.op not in ("remind", "shown", "stage", "file", "kept"):
        _fresh_engine()
    return VERBS[a.op](a) or 0


def cmd_task(a):
    """`sminos task …`: the verb's exit, or its refusal on standard error with its code."""
    argv = list(getattr(a, "argv", None) or [])
    try:
        code = run(argv)
    except Refused as e:
        sys.stdout.flush()
        sys.stderr.write("sminos: task%s: %s\n" % (" " + argv[0] if argv else "", e.message))
        sys.exit(e.code)
    except OSError as e:
        sys.stdout.flush()
        sys.stderr.write("sminos: task%s: the store could not be written: %s\n" % (" " + argv[0] if argv else "", e))
        sys.exit(EXIT_FAIL)
    sys.stdout.flush()
    if code:
        sys.exit(code)
