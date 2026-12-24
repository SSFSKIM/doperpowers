"""The question sheet's step, as a pure function, and what leaves the record composed from it (the plan
docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md: "The state machine", I5, I6, I7 and I10).

    apply(state, data, event, now, session, surface) -> (state, effects, writes, moves)

takes a record's `state.json` (None for a session with none: only a `start` makes one), the inbox's bytes from the
recorded offset, an event already read whole (the shell, `sminos_sheet.run_step`, resolves what the mod staged into
the inline form below), the step's clock, the session's id and the surface that suits it (None for none: a call's
result then says no surface can show the questions, except under the event's runner `maws`, whose app shows them). It
returns the new state (a copy: the input is not touched), the step's effects (I5), the files the step owes the
record before its replace ({path under the record: bytes}: `refs/` bodies, `texts/` files and `closed/` questions)
and the videos it keeps ({"videos/<sha256>": the copy's temporary file under videos/}, renamed before the replace). It
reads no file and writes none: the lock, the staging, the copies, the replace and the answer are the shell's.

A normalized event is I5's `in` with `call` holding the call's body: {callId, floor?, asker, entries, withdraw},
each entry {"refused": "<clause after 'entry <n>, '>"} or {"entry": <the tool's entry>, "captures": [Capture with
`body` bytes in place of its file, or for a video its copy's facts and temporary file]}; and `start.today.asks`
holding the asks themselves.

The composers read a state and write nothing: `view` (I5's View), `envelope` (I7: one recipient's next envelope),
`context` (I10). Times a model reads are the machine's local time unless a zone is given.

A conversation that moves (MAWS's docs/doperpowers/plans/2026-12-02-question-sheet-c8-moved-conversation.md, §T1 and
§T3; the composite's §3). A record is one conversation's across the engine's moves: its directory, `session` (its
storage session) and `.incarnation` never change. `keeper` names the session that keeps it now, `keeperGen` how many
times that changed, `formerKeepers` the keepers before the current one (never the storage session); a record naming
no keeper is its storage session's at generation 0. Only the keeper steps; the shell checks it under the record's
lock and hands `apply` the storage session, which names the log's `src`. The session S that orders a step is, to the
record it resolves to (sminos_sheet.resolve_record: its pointer, else its own directory), its keeper (the session the
record names so), a predecessor (the record's storage session once another keeps it, or a former keeper), or nothing
(no record and no pointer). The record is unmoved (no keeper named), kept (a keeper named) or fell back (`fallback`).
A start with `move` and `fallback` act first on the candidate, a record another session keeps whose keeper's
transcript's last continued-in row names S (sminos_sheet.find_move); what is due of it is decided of S's own record
(sminos_sheet.due), and nothing is done while a writer that cannot be fenced may act on it (sminos_sheet.waits).

    S is the record's   keeper        keeper        keeper        predecessor   predecessor   none
    the record is       unmoved       kept          fell back     kept          fell back     (no record)
    start               start         start         fell-back     not-keeper    not-keeper    start, a new record
    start, move         adopt¹        start²        fell-back²    not-keeper²   not-keeper²   adopt¹
    drain               drain³        drain³        fell-back     not-keeper    not-keeper    no-record
    call, settle        call³         call³         fell-back     not-keeper    not-keeper    no-record
    landed, reroute     as today³     as today³     fell-back     not-keeper    not-keeper    no-record
    sent                marks sent³   marks sent³   fell-back     not-keeper    not-keeper    no-record
    cleared             drain³        marks off³    fell-back     not-keeper    not-keeper    no-record
    fallback            fall back⁴    kept          no-move       no-move       no-move       not-due⁴

    ¹ The candidate is adopted where adoption is due (S's own record holds nothing: none, or empty and unmoved) and
      nothing waits; otherwise, and where there is no candidate, the start goes on as `start` in S's column.
    ² No candidate: a record S keeps is not one to adopt, and none names a predecessor. As `start`.
    ³ `stale` where the event carries `record` and `keeperGen` (the view its module holds) and they are not the
      record's; a start, and an event with neither (a shell's), is judged by the session alone.
    ⁴ The candidate's: `not-due` where adoption is due, `waits` while a writer may act, `not-covered` where a key
      accepted by `readAt` was not searched, otherwise it falls back (`asked`: S's own record holds a question, an
      outcome or a closed entry; `today`: S's start chose today's tool); ordered again, the same answer. `no-move`
      where no record's keeper names S. A predecessor's or a fallen-back keeper's own record is never adopted onto.

Each refusal changes nothing. A refusal of a session the record does not name its keeper is `not-keeper`, and comes
before `fell-back`. Adoption (`start.adopt`, set by the shell) is a start: S keeps the record at the next generation,
the keeper before joins `formerKeepers` where it is not the storage session, every pending outcome becomes the main
conversation's and is held (`seam`, the new generation), the calls are forgotten, and only then is the inbox drained;
`import`, `nextId` and the log's destinations are as they were. A held outcome, and one the fallback marked
`notDelivered`, is in no envelope and in no `mainAcceptedAt`; `cleared` takes the current generation's mark off.

A send to a subagent (C8's N29). The engine answers a send `isDelivered` once the message is queued for the agent, and
a queued message is lost where the engine cuts the agent's request (at a move, the rig's sheet-agent set). So `sent`
marks an outcome the send handed over: its subagent recipient stays and `taken` turns false, which no other step
writes for a subagent's outcome. A sent outcome is pending, in no envelope (never sent to that agent again) and in no
`mainAcceptedAt`, until its landing in the agent's own transcript (`landed`), or a move to the main conversation:
`reroute` (its agent ended with no landing found), the `agents` rule (an agent no longer running that the module does
not answer for), a start, an adoption (held at the seam as any outcome); the fallback marks it not delivered, `sent`.

A press (C10; doperpowers' docs/doperpowers/plans/2026-12-03-question-sheet-c10-press.md, §W1 to §W4). A press's line
carries `press` ({at}: when it was pressed) and, for an answer or a dismissal, `bound` ({id, revision, digest}: what the
person was shown); it waits in the record's `press.jsonl`, which a step of before this version never opens, and is
given to `apply` as `press`, the press file's bytes from its cursor (`state.press.offset`). A drain reads the inbox's
unread lines, then the press file's, as one sequence, and adds these rows to §4.2's table:

    line                    sheet state                                   verdict, and where it is kept
    any, either file        its key has a verdict (in either map)         the first verdict again, never judged again
    a press's retract       as today's retract, over the whole sequence   as today's, in `verdicts`
    a press's answer, dism. question not open                             `closed`, in `verdicts`
    a press's answer, dism. open; bound.revision or bound.digest is not   `stale` (current: the revision now), nothing
                            the question's (sminos_sheet.question_digest) applied: an answer's in `verdicts`, a
                                                                          dismissal's in `laterVerdicts`
    a press's answer        bound holds; a pick no label, or two on a     not valid: skipped, no verdict
                            single-select question
    a press's answer, dism. bound holds                                   applied as today's; its outcome keeps `press`

A key's verdict is looked up in `laterVerdicts`, then in `verdicts`. `press` ({offset, skipped}) and `laterVerdicts`
are written only where they hold something, so a record no press touched is what version 3 writes.

An option's HTML preview (C9's Track H; doperpowers' docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md,
V9 and §S4). An entry's option may carry `previewFormat`, "markdown" (the default) or "html"; one with no `preview` is
refused, alone (`an option's previewFormat needs a preview`). The record keeps the member only where it is "html"
(option_of), so a record no HTML touched is what version 4 writes. A preview's bounds, 8,000 characters in Markdown and
20,000 marked html, are the input's, checked by the module: a record states structure. Nothing here reads a preview.

A video on a question (C9's Track V; the same document, V4 to V8 and §S1 to §S4). A reference whose file Read refused
as one it cannot read, and whose bytes are a video's, is copied whole by the shell into the record's `videos/`, under
the record's lock, in the step that applies its call (sminos_sheet._video); `apply` is handed the copy's facts and
keeps the video in the question's `videos` with its `place` among the entry's references, never in `references`, and
answers the rename (`moves`). The question carries `videos` only where it holds one, so a record no video touched is
what version 5 writes. A revise replaces a question whole, its videos those of the new entry. What no open question
names any more leaves `videos/` by the shell's reclaim (sminos_sheet.reclaim), which every locked writer runs; `apply`
and `fall_back` decide nothing about a file. The digest (sminos_sheet.bound_value) and every composer here read no
video, so what the model is told of a question is the same with its videos as without (V13).

A closed question is kept whole (C11; MAWS's composite, §3). Whatever closes a question here (`accept`, a call's
withdrawal, `fall_back`) closes it through `close`: the short form in the state's `closed`, as before, and among the
step's writes `closed/<id>.json`, the question as the record held it and, for an answer, the answer. The file is the
readers' alone: nothing here reads it, and the state says nothing of it, so the state is what version 6 writes.
"""

import copy
import datetime
import hashlib
import json
import re

import sminos_sheet as SH

OPEN_MAX = 500                # U7
TEXT_FILE_PAST = 2000         # a text longer than this has a file under texts/ (I7)
ANSWER_KEPT = 32              # Closed.answer is kept on the questions answered last (I2, I13)
BUDGET = 60000                # an envelope's, and the context's, UTF-16 code units (I7)
ENVELOPE_KEYS = 200           # what one `delivered` line can name (I3)
BLOCK_TEXT = 500              # the block's text, and a filed text's head in the prose (I7)
PROSE_CUT = 200               # a question, a label, a name in the envelope's prose
VIEW_PENDING, VIEW_CLOSED, VIEW_READY = 200, 500, 4
BEFORE_KEYS = 200             # effects.start.before: the first of what was pending, beside its count
IMPORT_BUDGET = 10000         # the context's import summary, in UTF-16 units, inside the context's own budget
CUT_VIEW_QUESTION, CUT_VIEW_HEADER, CUT_VIEW_RECEIPT = 300, 60, 200
CLAUSE_PATH, CLAUSE_REASON, CLAUSE_MOD = 200, 500, 500     # a refusal clause's free text: a path, a reason, the mod's
NOT_DONE_MAX = 32000          # a result's `Not done:` line: every entry's clause, then the withdrawals' while they fit
RESULT_MAX = 40000            # what that makes a call's result at most, in characters (I6): 20 entries, 500 withdrawn
CONTEXT_QUESTION, CONTEXT_LABEL = 300, 80
# An option's members (I6), and the values of its `previewFormat` (version 5; C9's Track H, V9).
OPTION_FIELDS = frozenset(("label", "description", "preview", "previewFormat", "recommended"))
PREVIEW_FORMATS = ("markdown", "html")
EVENTS = ("start", "drain", "call", "settle", "landed", "reroute", "cleared", "fallback", "sent")
SOURCES = ("startup", "resume", "fork", "clear")

NO_SURFACE = "No surface can show these questions right now; they wait on the sheet and show when one returns."
SUBAGENT_OPENING = ("From the human, through the question tool, not from your coordinator: answers to questions "
                    "you put on the sheet.")
HEAD_ANSWERED = "[sheet v1] The human answered questions on your sheet."
HEAD_DISMISSED = "[sheet v1] The human dismissed questions on your sheet; no answer will come for them."
MORE = " More follows."
FORK_LINE = ("[sheet v1] This conversation is a copy: its question sheet starts empty. Questions asked before the "
             "copy belong to the conversation it was copied from, and their answers will not come here; ask again "
             "what you still need.")
MOVED_AFTER = "this conversation moved to a new session"    # the context's head after an adoption (§T3)
LOST_LINE = ("[sheet v1] The question sheet's record was not found, so the sheet starts empty; questions asked "
             "earlier are no longer open.")


class BadEvent(Exception):
    pass


# ------------------------------------------------------------------ small parts


def jstr(s):
    return json.dumps(s, ensure_ascii=False)


def units(text):
    """UTF-16 code units: the larger of the ways to count a string (K5)."""
    return len(text.encode("utf-16-le")) // 2


def mark(s, n):
    """The prose's cut: the first n characters and `…` (I7)."""
    return s[:n] + "…" if len(s) > n else s


def idnum(i):
    return int(i[1:])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def same(a, b):
    """Two askers or recipients are one: both the main conversation, or both the agent with one id."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.get("agentId") == b.get("agentId")
    return a == b == "main"


def when(iso):
    return datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc)


def local(iso, tz, fmt):
    """A record's UTC time in the machine's zone (tz None) or the one given, as a model reads it. A stored time the
    line's pattern let through that is no calendar time (2026-02-30) is written as it was stored: no composer fails
    on a record's time."""
    try:
        t = when(iso)
        return (t.astimezone(tz) if tz is not None else t.astimezone()).strftime(fmt)
    except (ValueError, OverflowError, OSError):
        return iso


def defuse(v):
    """A value with every lone UTF-16 surrogate written as U+FFFD: what an import keeps (M2)."""
    return SH.printable(v)


def snapshot(q):
    """An outcome's copy of its question at the revision it answered (I2)."""
    s = {"asker": q["asker"], "question": q["question"], "options": [o["label"] for o in q["options"]],
         "multiSelect": q["multiSelect"], "askedAt": q["askedAt"]}
    if "header" in q:
        s["header"] = q["header"]
    return s


def said(snap, picks, text):
    """I7's line after the id, in its full-text form (no asker, no times): what Closed.answer (its first 2,000) and
    the log's `answered` event (whole) keep of an answer."""
    head = jstr(mark(snap["question"], PROSE_CUT)) + " → "
    labels = [mark(p, PROSE_CUT) for p in picks]
    if labels:
        return head + ", ".join(labels) + "." + (" Their text: " + jstr(text) if text else "")
    return head + "their text: " + jstr(text)


def places(snap, picks):
    labels = snap["options"]
    return [labels.index(p) + 1 for p in picks if p in labels]


def owe(st, entry):
    st["log"]["owed"].append(dict({"n": st["log"]["next"]}, **entry))
    st["log"]["next"] += 1


def src(session, id_):
    return "sheet:%s:%s" % (session, id_)


def owe_question(st, session, q):
    owe(st, {"kind": "question", "src": src(session, q["id"]), "text": [q["question"]],
             "choices": [o["label"] for o in q["options"]]})


def owe_closing(st, session, id_, how):
    owe(st, {"kind": "answered", "src": src(session, id_), "text": how, "closed": how})


def closed_base(q, how, now):
    c = {"how": how, "at": now, "revision": q["revision"], "asker": q["asker"], "question": q["question"][:200]}
    if "header" in q:
        c["header"] = q["header"]
    return c


def close(st, q, short, writes, o=None):
    """`q` closes (C11): `short`, its short form, under the state's `closed`, and the whole of it, which the step
    writes before its replace, over whatever a step that died before its own replace left. `o`: the outcome of the
    answer that closed it; its `at` there is when the person gave it (answered_at)."""
    st["closed"][q["id"]] = short
    whole = {"v": 1, "id": q["id"], "how": short["how"], "at": short["at"]}
    if "reason" in short:
        whole["reason"] = short["reason"]
    whole["question"] = q
    if o is not None:
        whole["answer"] = {"key": o["key"], "picks": o["picks"], "text": o["text"], "images": o["images"],
                           "at": answered_at(o), "by": o["by"]}
    writes["closed/%s.json" % q["id"]] = SH._dumps(whole).encode()


def closed_order(st):
    """The closed questions' ids, oldest closing first: by when, then in the order they closed, which the record's
    `closed` keeps (a step adds a closing at its end and writes the object in order; a record written by another
    hand, sorted by key, breaks ties by that order instead)."""
    pos = {i: n for n, i in enumerate(st["closed"])}
    return sorted(st["closed"], key=lambda i: (st["closed"][i]["at"], pos[i]))


def find_open(st, id_):
    return next((q for q in st["questions"] if q["id"] == id_), None)


def keeper_of(st):
    """The session that keeps a record: the one it names, else its storage session."""
    return st.get("keeper") or st["session"]


def generation(st):
    return st.get("keeperGen", 0)


def held(o):
    """An outcome no envelope carries: held at a keeper change until its delivery before it is settled, or closed
    by the fallback as not delivered."""
    return "seam" in o or "notDelivered" in o


def adopt(st, keeper):
    """The keeper change (§T3), in the record's one replace: `keeper` keeps it at the next generation; every pending
    outcome is the main conversation's, owed across a stop as at any start, and held since this generation; the calls
    are forgotten. What it adopted."""
    before, gen = keeper_of(st), generation(st) + 1
    st["keeper"], st["keeperGen"] = keeper, gen
    if before != st["session"]:
        st["formerKeepers"] = list(st.get("formerKeepers") or []) + [before]
    for o in st["pending"]:
        o.update(recipient="main", taken=False, acrossStop=True, seam=gen)
    st["calls"] = []
    return {"record": st["session"], "from": before, "keeperGen": gen}


def empty_record(session):
    return {"v": 1, "session": session, "seq": 0, "nextId": 1, "inbox": {"offset": 0, "skipped": 0},
            "questions": [], "pending": [], "closed": {}, "verdicts": {}, "calls": [],
            "log": {"next": 1, "owed": [], "projects": {}}, "import": {"never": False, "calls": {}}}


# ------------------------------------------------------------------ the drain (§4.2, in the plan's order)


def raws_of(data):
    """The whole lines of a file's unread bytes, and how far they reach: just past the last newline, since what
    follows it is a write not finished."""
    end = data.rfind(b"\n")
    return (data[:end].split(b"\n"), end + 1) if end >= 0 else ([], 0)


def bound_holds(line, q):
    """Whether a press's bound names the open question `q` as it stands: its revision and its digest (§W4, 5b)."""
    b = line["bound"]
    return b["revision"] == q["revision"] and b["digest"] == SH.question_digest(q)


def drain(st, data, event, now, session, fx, writes, answered_now, press=b""):
    inbox_raws, inbox_read = raws_of(data)
    press_raws, press_read = raws_of(press)
    if not inbox_read and not press_read:
        return
    st["inbox"]["offset"] += inbox_read
    if press_read:
        st["press"] = dict(st.get("press") or {"offset": 0, "skipped": 0})
        st["press"]["offset"] += press_read
    asked = list(st["questions"])         # picks are judged as a reader judges them: against the questions read
    verdicts = st["verdicts"]
    later = dict(st.get("laterVerdicts") or {})
    seen, remaining, skipped, press_skipped = set(), [], 0, 0
    # 1. not valid: skipped (U2), a press's line by its own rules (§W2); 2. a key known or met: set aside. One
    # sequence, the inbox's lines first (J8).
    for raw, pressed in [(r, False) for r in inbox_raws] + [(r, True) for r in press_raws]:
        try:
            line = SH.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            line = None
        if line is None or (SH.press_error(line, True) if pressed else
                            (SH.line_error(line) or SH.pick_error(line, asked))):
            if pressed:
                press_skipped += 1
            else:
                skipped += 1
            continue
        if line["key"] in verdicts or line["key"] in later or line["key"] in seen:
            seen.add(line["key"])
            continue
        seen.add(line["key"])
        remaining.append(line)

    by_key = {x["key"]: x for x in remaining}
    cancelled = set()
    for r in remaining:                   # 3. retracts, before anything is applied, a press's among them
        if r["kind"] != "retract":
            continue
        k = r["target"]
        if k in verdicts or k in later or by_key.get(k, {}).get("kind") in ("retract", "delivered"):
            verdicts[r["key"]] = {"verdict": "too-late", "kind": "retract", "at": now, "target": k}
        elif k in by_key:
            cancelled.add(k)
            verdicts[k] = {"verdict": "retracted", "kind": by_key[k]["kind"], "at": now, "id": by_key[k]["id"]}
            verdicts[r["key"]] = {"verdict": "retracted", "kind": "retract", "at": now, "target": k}
        else:                             # U1: cancelled in advance, should it arrive
            verdicts[k] = {"verdict": "retracted", "kind": "unseen", "at": now, "by": r["key"]}
            verdicts[r["key"]] = {"verdict": "retracted", "kind": "retract", "at": now, "target": k}

    for line in remaining:                # 4. what remains, in file order
        if line["kind"] == "retract" or line["key"] in cancelled:
            continue
        key, kind = line["key"], line["kind"]
        if kind == "delivered":
            for k in line["keys"]:
                deliver(st, k, now)
            verdicts[key] = {"verdict": "applied", "kind": "delivered", "at": now}
            continue
        id_ = line["id"]
        q = find_open(st, id_)
        if q is None:
            how = st["closed"][id_]["how"] if id_ in st["closed"] else "unknown"
            verdicts[key] = {"verdict": "closed", "kind": kind, "at": now, "id": id_, "how": how}
        elif "press" in line and not bound_holds(line, q):
            stale = {"verdict": "stale", "kind": kind, "at": now, "id": id_, "current": q["revision"]}
            (verdicts if kind == "answer" else later)[key] = stale     # a dismissal's: a shape version 3 lacks
        elif kind == "answer" and q["revision"] != line["revision"]:
            verdicts[key] = {"verdict": "stale", "kind": "answer", "at": now, "id": id_, "current": q["revision"]}
        elif "press" in line and SH.pick_error(line, [q]):
            press_skipped += 1            # 5c: the door refuses it against this question; it did not come through
        else:
            accept(st, q, line, event, now, session, fx, writes, answered_now)
            verdicts[key] = {"verdict": "applied", "kind": kind, "at": now, "id": id_}
    st["inbox"]["skipped"] += skipped
    if press_skipped:
        st["press"]["skipped"] += press_skipped
    fx["skipped"] += skipped + press_skipped
    if later:
        st["laterVerdicts"] = later


def verdict_of(st, key):
    """A key's verdict (§W1): `laterVerdicts`' first, then `verdicts`', or None."""
    return (st.get("laterVerdicts") or {}).get(key) or st["verdicts"].get(key)


def recipient_of(q, event):
    """A subagent asker running and reachable directly takes its own outcome; anything else is the main
    conversation's."""
    agents = event.get("agents") or {}
    a = q["asker"]
    if isinstance(a, dict) and agents.get("direct") and a["agentId"] in (agents.get("running") or []):
        return {"agentId": a["agentId"]}, True
    return "main", False


def accept(st, q, line, event, now, session, fx, writes, answered_now):
    snap = snapshot(q)
    recipient, taken = recipient_of(q, event)
    o = {"key": line["key"], "kind": line["kind"], "id": q["id"], "revision": q["revision"], "by": line["by"],
         "at": line.get("at", now), "acceptedAt": now, "recipient": recipient, "taken": taken,
         "acrossStop": event["event"] == "start", "question": snap}
    if "batch" in line:
        o["batch"] = line["batch"]
    if "press" in line:
        o["press"] = dict(line["press"])
    st["questions"].remove(q)
    if line["kind"] == "answer":
        picks, text = list(line.get("picks") or []), line.get("text") or ""
        o.update(picks=picks, text=text, images=list(line.get("images") or []))
        if len(text) > TEXT_FILE_PAST:
            o["textFile"] = "texts/%s.txt" % sha(text.encode())
            writes[o["textFile"]] = text.encode()
        line_after = said(snap, picks, text)
        c = closed_base(q, "answered", now)
        c.update(receipt=", ".join(picks) if picks else text[:80], places=places(snap, picks), key=line["key"],
                 answer=line_after[:2000])
        close(st, q, c, writes, o)
        answered_now.append(q["id"])
        owe(st, {"kind": "answered", "src": src(session, q["id"]), "text": line_after})
    else:
        close(st, q, dict(closed_base(q, "dismissed", now), key=line["key"]), writes)
        owe_closing(st, session, q["id"], "dismissed")
    st["pending"].append(o)
    fx["applied"].append(line["key"])


def deliver(st, key, now):
    o = next((x for x in st["pending"] if x["key"] == key), None)
    if o is None:
        return
    st["pending"].remove(o)
    if o["id"] in st["closed"]:
        st["closed"][o["id"]]["deliveredAt"] = now


def keep_answers(st, answered_now):
    """The answer's line stays on the 32 questions answered last; the oldest of more lose it (I2)."""
    holders = [i for i in closed_order(st) if "answer" in st["closed"][i] and i not in answered_now] + answered_now
    for i in holders[:max(0, len(holders) - ANSWER_KEPT)]:
        del st["closed"][i]["answer"]


# ------------------------------------------------------------------ a call (I6)


def entry_problem(e):
    """An entry's own refusal (U14), as the clause after `entry <n>, `, or None."""
    if SH._surrogate(e):
        return "a string holds a lone UTF-16 surrogate"
    labels = [o["label"] for o in e.get("options") or []]
    seen = set()
    for label in labels:
        if label in seen:
            return 'two options share the label "%s"' % label[:200]
        seen.add(label)
    if e.get("multiSelect") and any("preview" in o for o in e.get("options") or []):
        return "an option's preview needs a single-select question"
    if any("previewFormat" in o and "preview" not in o for o in e.get("options") or []):
        return "an option's previewFormat needs a preview"
    if e.get("multiSelect") and not labels:
        return "multiSelect needs options"
    for r in e.get("references") or []:
        if "lines" in r and not (1 <= r["lines"][0] <= r["lines"][1]):
            return "lines must be [a, b] with 1 <= a <= b"
    return None


def _str(v):
    return isinstance(v, str)


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _int(v, least=0):
    return is_int(v) and v >= least


def entry_shape_error(e):
    """Why an entry is not the tool's entry in structure (the mod validated the whole call; a shell's inline call
    meets this instead), or None. Bounds are the input's, checked by the mod (I6): a record states structure."""
    if not isinstance(e, dict):
        return "an entry is an object"
    extra = set(e) - {"id", "question", "header", "options", "multiSelect", "context", "references"}
    if extra:
        return "an entry has no field %s" % sorted(extra)[0]
    if "id" in e and not (_str(e["id"]) and SH.ID_RE.fullmatch(e["id"])):
        return "an entry's id is q<n>"
    if not (_str(e.get("question")) and e["question"]):
        return "an entry has a question"
    for f in ("header", "context"):
        if f in e and not _str(e[f]):
            return "an entry's %s is a string" % f
    if "multiSelect" in e and not isinstance(e["multiSelect"], bool):
        return "multiSelect is a boolean"
    opts = e.get("options", [])
    if not isinstance(opts, list):
        return "options are a list"
    for o in opts:
        if not (isinstance(o, dict) and _str(o.get("label")) and set(o) <= OPTION_FIELDS
                and all(_str(o[f]) for f in ("description", "preview") if f in o)
                and o.get("previewFormat", "markdown") in PREVIEW_FORMATS
                and isinstance(o.get("recommended", False), bool)):
            return "an option is {label, description?, preview?, previewFormat?, recommended?}"
    refs = e.get("references", [])
    if not isinstance(refs, list):
        return "references are a list"
    for r in refs:
        if not (isinstance(r, dict) and _str(r.get("path")) and r["path"] and set(r) <= {"path", "lines"}):
            return "a reference is {path, lines?}"
        if "lines" in r and not (isinstance(r["lines"], list) and len(r["lines"]) == 2
                                 and all(isinstance(n, int) and not isinstance(n, bool) for n in r["lines"])):
            return "a reference's lines are two integers"
    return None


VIDEO_TYPES = ("video/mp4", "video/quicktime", "video/webm")


def capture_error(c):
    if not isinstance(c, dict):
        return "a capture is an object"
    if c.get("ok") is False:
        return None if _str(c.get("reason")) else "a refused capture names its reason"
    if c.get("kind") == "video":
        # As the shell hands it on once copied (sminos_sheet._video): its facts and its temporary file under videos/.
        if not (_str(c.get("abs")) and c["abs"] and _str(c.get("sha256")) and SH.DIGEST_RE.fullmatch(c["sha256"])
                and _int(c.get("bytes"), 1) and _int(c.get("size")) and is_int(c.get("mtimeMs"))
                and c.get("mediaType") in VIDEO_TYPES and _str(c.get("tmp")) and c["tmp"].startswith(".tmp-")):
            return "a video capture is {ok, kind, abs, sha256, bytes, mediaType, size, mtimeMs, tmp}"
        return None
    if not (_str(c.get("abs")) and c["abs"] and c.get("kind") in ("text", "image") and isinstance(c.get("body"), bytes)
            and isinstance(c.get("size"), (int, float)) and isinstance(c.get("mtimeMs"), (int, float))):
        return "a capture is {ok, abs, kind, body, size, mtimeMs}"
    if c["kind"] == "text" and not all(_int(c.get(f), 0) for f in ("startLine", "numLines", "totalLines")):
        return "a text capture has startLine, numLines and totalLines"
    if c["kind"] == "image" and not _str(c.get("mediaType")):
        return "an image capture has mediaType"
    return None


def asker_name(a):
    return "the main conversation" if a == "main" else "the subagent %s" % mark(a.get("name", a.get("agentId")),
                                                                              PROSE_CUT)


def not_open(st, id_, tz):
    c = st["closed"].get(id_)
    if c is None:
        return "%s is not open (never asked)" % id_
    return "%s is not open (%s at %s)" % (id_, c["how"], local(c["at"], tz, "%H:%M"))


def reference(ref, cap, writes):
    body = cap["body"]
    h = sha(body)
    writes["refs/" + h] = body
    r = {"path": ref["path"], "abs": cap["abs"], "sha256": h, "bytes": len(body), "kind": cap["kind"],
         "size": int(cap["size"]), "mtimeMs": int(cap["mtimeMs"])}
    if "lines" in ref:
        r["lines"] = list(ref["lines"])
    if cap["kind"] == "text":
        r.update(startLine=cap["startLine"], numLines=cap["numLines"], totalLines=cap["totalLines"])
    else:
        r["mediaType"] = cap["mediaType"]
    return r


def video(ref, cap, place, moves):
    """A video as the record keeps it (C9's Track V, V5, §S1): in the question's `videos`, at its place among the
    entry's references; its bytes are the copy's temporary file, which the shell renames to `videos/<sha256>`."""
    moves["videos/" + cap["sha256"]] = cap["tmp"]
    return {"place": place, "path": ref["path"], "abs": cap["abs"], "sha256": cap["sha256"], "bytes": cap["bytes"],
            "kind": "video", "mediaType": cap["mediaType"], "size": cap["size"], "mtimeMs": cap["mtimeMs"]}


def option_of(o):
    """An option as the record keeps it: the marker only where it is "html" (V9), so a record no HTML touched is what
    a step before version 5 writes."""
    kept = {f: o[f] for f in ("label", "description", "preview", "recommended") if f in o}
    if o.get("previewFormat") == "html":
        kept["previewFormat"] = "html"
    return kept


def question_of(e, id_, revision, asker, now, call_id, refs, videos=()):
    q = {"id": id_, "revision": revision, "asker": asker, "question": e["question"],
         "options": [option_of(o) for o in e.get("options") or []],
         "multiSelect": bool(e.get("multiSelect", False)), "references": refs, "askedAt": now, "callId": call_id}
    if videos:
        q["videos"] = list(videos)        # only where it holds one: a record no video touched is version 5's
    for f in ("header", "context"):
        if f in e:
            q[f] = e[f]
    return q


def run_call(st, call, now, session, shown, tz, fx, writes, moves):
    call_id, asker = call["callId"], call["asker"]
    if not st["questions"] and not st["closed"] and call.get("floor") is not None:
        st["nextId"] = max(st["nextId"], call["floor"] + 1)     # the conversation's ids are not used again
    added, revised, withdrew, clauses, refusals = [], [], [], [], []
    for n, item in enumerate(call["entries"], 1):
        if "refused" in item:
            clauses.append("entry %d, %s" % (n, mark(item["refused"], CLAUSE_MOD)))
            continue
        e, caps = item["entry"], item["captures"]
        # The reference that failed: the one the shell names (`failed`, its own bookkeeping), else the first refused.
        refs = e.get("references") or []
        failed = item.get("failed", next((i for i, c in enumerate(caps) if c.get("ok") is False), None))
        why = entry_problem(e) or (None if failed is None else "the reference %s could not be read: %s"
                                   % (mark(refs[failed]["path"], CLAUSE_PATH),
                                      mark(caps[failed]["reason"], CLAUSE_REASON)))
        if why is None and "id" in e:
            q = find_open(st, e["id"])
            if q is None:
                why = not_open(st, e["id"], tz)
            elif not same(q["asker"], asker):
                why = "%s was asked by %s; only its asker revises it" % (e["id"], asker_name(q["asker"]))
        elif why is None and len(st["questions"]) >= OPEN_MAX:
            why = "the sheet holds %d open questions" % OPEN_MAX
        if why is not None:
            clauses.append("entry %d, %s" % (n, why))
            continue
        refs, videos = [], []
        for place, (r, c) in enumerate(zip(e.get("references") or [], caps), 1):
            if c["kind"] == "video":
                videos.append(video(r, c, place, moves))
            else:
                refs.append(reference(r, c, writes))
        if "id" in e:
            q = find_open(st, e["id"])
            new = question_of(e, q["id"], q["revision"] + 1, q["asker"], now, call_id, refs, videos)
            st["questions"][st["questions"].index(q)] = new
            revised.append((new["id"], n, new["revision"]))
        else:
            new = question_of(e, "q%d" % st["nextId"], 1, asker, now, call_id, refs, videos)
            st["nextId"] += 1
            st["questions"].append(new)
            owe_question(st, session, new)
            added.append((new["id"], n))
    for id_ in call.get("withdraw") or []:
        q = find_open(st, id_)
        if q is None:
            refusals.append(not_open(st, id_, tz))
        elif not (same(q["asker"], asker) or asker == "main"):
            refusals.append("%s was asked by %s; only its asker or the main conversation withdraws it"
                            % (id_, asker_name(q["asker"])))
        else:
            st["questions"].remove(q)
            close(st, q, closed_base(q, "withdrawn", now), writes)
            owe_closing(st, session, id_, "withdrawn")
            withdrew.append(id_)
    numbered = bool(clauses or refusals)
    sentences = []
    if added:
        sentences.append("Added %s." % ", ".join(i + (" (entry %d)" % n if numbered else "") for i, n in added))
    if revised:
        sentences.append("Revised %s." % ", ".join("%s (%srevision %d)" % (i, "entry %d, " % n if numbered else "", r)
                                                   for i, n, r in revised))
    if withdrew:
        sentences.append("Withdrew %s." % ", ".join(withdrew))
    lines = [" ".join(sentences) or "Nothing done."]
    if clauses or refusals:
        # Every entry's clause, each bounded; then the withdrawals' while the line holds, and how many more.
        line = "Not done: " + " ".join(c + "." for c in clauses)
        k = 0
        while k < len(refusals) and len(line) + 2 + len(refusals[k]) <= NOT_DONE_MAX:
            line += (" " if clauses or k else "") + refusals[k] + "."
            k += 1
        if k < len(refusals):
            line += " And %d more withdrawals not done." % (len(refusals) - k)
        lines.append(line)
    if not shown:
        lines.append(NO_SURFACE)
    result = "\n".join(lines)
    st["calls"].append({"callId": call_id, "result": result})
    return result


def recorded(st, call_id):
    return next((c for c in st["calls"] if c["callId"] == call_id), None)


def call_effects(fx, c):
    if c.get("foreclosed"):
        fx["foreclosed"] = True
    else:
        fx["result"] = c["result"]


# ------------------------------------------------------------------ a start (and today's asks)


def import_asks(st, asks, session, fx):
    for ask in asks:
        call_id = ask["callId"]
        if call_id in st["import"]["calls"]:
            continue
        ids = []
        for i, x in enumerate(ask.get("questions") or []):
            x = defuse(x)
            q = {"id": "q%d" % st["nextId"], "revision": 1, "asker": "main", "question": str(x.get("question", "")),
                 "options": [{f: o[f] for f in ("label", "description", "preview", "recommended") if f in o}
                             for o in x.get("options") or [] if isinstance(o, dict) and _str(o.get("label"))],
                 "multiSelect": bool(x.get("multiSelect", False)), "references": [],
                 "askedAt": ask["askedAt"], "callId": call_id, "importedFrom": {"callId": call_id, "index": i}}
            if _str(x.get("header")):
                q["header"] = x["header"]
            st["nextId"] += 1
            st["questions"].append(q)
            owe_question(st, session, q)
            ids.append(q["id"])
        st["import"]["calls"][call_id] = ids
        fx["start"]["imported"].append({"callId": call_id, "ids": ids})


def run_start(st, start, new, session, fx):
    floor = start.get("floor")
    if floor is not None and not st["questions"] and not st["closed"]:
        st["nextId"] = max(st["nextId"], floor + 1)
    if new and start["source"] == "fork":
        st["import"]["never"] = True
    if new and start["source"] == "fork":
        fx["start"]["empty"] = "fork"
    elif new and start["source"] == "resume" and floor:
        fx["start"]["empty"] = "lost"
    st["calls"] = []
    for o in st["pending"]:
        o.update(acrossStop=True, recipient="main", taken=False)
    today = start.get("today") or {}
    # With the conversation's ids unknown (the mod's floor search failed: `floorUnknown`, which no published event
    # carries), an import goes only into a record whose next id is past them, one that has assigned an id; otherwise
    # nothing is imported or recorded, and the next start reads again.
    if today.get("definite") and not st["import"]["never"] and not (today.get("floorUnknown") and st["nextId"] == 1):
        import_asks(st, today.get("asks") or [], session, fx)
    again = start.get("again")
    if again is not None:
        # The same start ordered again (its nonce is the receipt's): what the record cannot say again comes from the
        # receipt, the empty sheet the first found and what it imported, where the record still holds those ids.
        # What this attempt imported itself (the first's replace never landed) stands; `before` is never the receipt's.
        fx["start"]["empty"] = again["empty"]
        mine = {x["callId"] for x in fx["start"]["imported"]}
        fx["start"]["imported"] += [x for x in again["imported"] if x["callId"] not in mine
                                    and st["import"]["calls"].get(x["callId"]) == x["ids"]]


# ------------------------------------------------------------------ the step


def apply(state, data, event, now, session, surface=None, tz=None, press=b""):
    """One step of the record whose storage session is `session` (C8: the record's, not the stepping session's).
    `press`: the press file's bytes from its cursor (C10)."""
    name = event["event"]
    new = state is None
    st = empty_record(session) if new else copy.deepcopy(state)
    fx = {"applied": [], "skipped": 0, "verdicts": {}}
    writes, moves, answered_now = {}, {}, []
    moved = False
    if name == "start":
        before = [o["key"] for o in st["pending"]]
        fx["start"] = {"empty": None, "before": before[:BEFORE_KEYS], "beforeCount": len(before), "imported": []}
        s = event["start"]
        if "adopt" in s:
            # The transition before the drain: what the drain accepts after it is not held (§T3). The verdicts the
            # adopter's own record gave go with it, where the record has none of its own under those keys.
            fx["start"]["adopted"], moved = adopt(st, s["adopt"]["keeper"]), True
            for k, v in (s["adopt"].get("verdicts") or {}).items():
                if verdict_of(st, k) is None:
                    st["verdicts"][k] = v
        elif "adopted" in (s.get("again") or {}):
            # The adopting start ordered again under its nonce: the adoption answered again, and nothing a start
            # does is done again (a subagent's answer accepted since stays its subagent's).
            fx["start"]["adopted"], moved = s["again"]["adopted"], True
    drain(st, data, event, now, session, fx, writes, answered_now, press)
    keep_answers(st, answered_now)
    acked = set(event.get("acked") or [])
    st["calls"] = [c for c in st["calls"] if c["callId"] not in acked]
    keys = event.get("keys") or []
    if name == "call":
        c = recorded(st, event["call"]["callId"])
        if c is not None:
            call_effects(fx, c)
        else:
            # A MAWS-run session's sheet is shown by the app that runs it (the composite's §7), whatever registration
            # suits: only a terminal session's call is told no surface can show its questions (C7).
            shown = surface is not None or event.get("runner") == "maws"
            fx["result"] = run_call(st, event["call"], now, session, shown, tz, fx, writes, moves)
    elif name == "settle":
        call_id = event["call"]["callId"]
        c = recorded(st, call_id)
        if c is None:
            c = {"callId": call_id, "foreclosed": True}
            st["calls"].append(c)
        call_effects(fx, c)
    elif name == "landed":
        for k in keys:
            deliver(st, k, now)
    elif name == "reroute":
        for o in st["pending"]:
            if o["key"] in keys:
                o.update(recipient="main", taken=False)
    elif name == "sent":
        for o in st["pending"]:
            if o["key"] in keys and isinstance(o["recipient"], dict) and o["taken"]:
                o["taken"] = False
    elif name == "cleared":
        gen = generation(st)
        for o in st["pending"]:
            if o["key"] in keys and gen > 0 and o.get("seam") == gen:
                del o["seam"]
    elif name == "start" and not moved:
        run_start(st, event["start"], new, session, fx)
    if "agents" in event:
        running = set(event["agents"].get("running") or [])
        for o in st["pending"]:
            if isinstance(o["recipient"], dict) and o["recipient"]["agentId"] not in running:
                o.update(recipient="main", taken=False)
    fx["verdicts"] = {k: verdict_of(st, k) for k in keys if verdict_of(st, k) is not None}
    fx["owed"] = len(st["log"]["owed"])
    return st, fx, writes, moves


def fall_back(state, data, event, now, session, successor, why, press=b""):
    """The fallback (§T3, N13), of the record whose storage session is `session`, by `successor`: the inbox drained;
    then, where every outcome accepted by `readAt` was searched for, each `landed` key delivered, every open question
    withdrawn (`reason` moved, its closing owed), every other outcome marked not delivered (`sent` where it had been a
    subagent's: its receipt is not known) and no longer held, and `fallback` written. (record, writes), or (None,
    None) where a key accepted by `readAt` was not searched (`not-covered`: nothing is written)."""
    st = copy.deepcopy(state)
    fx = {"applied": [], "skipped": 0, "verdicts": {}}
    writes, answered_now = {}, []
    drain(st, data, event, now, session, fx, writes, answered_now, press)
    keep_answers(st, answered_now)
    searched = set(event["searched"])
    if any(o["acceptedAt"] <= event["readAt"] and o["key"] not in searched for o in st["pending"]):
        return None, None
    for k in event["landed"]:
        deliver(st, k, now)
    for q in st["questions"]:
        close(st, q, dict(closed_base(q, "withdrawn", now), reason="moved"), writes)
        owe_closing(st, session, q["id"], "withdrawn")
    st["questions"] = []
    for o in st["pending"]:
        o.pop("seam", None)
        o["notDelivered"] = {"at": now, "successor": successor}
        if isinstance(o["recipient"], dict):
            o["notDelivered"]["sent"] = True
    st["fallback"] = {"successor": successor, "at": now, "why": why}
    return st, writes


# ------------------------------------------------------------------ the envelope (I7)


def sent(o):
    """An outcome a send handed its subagent's queue (N29): its recipient kept, no longer taken for a send. It waits
    for its landing, or a move to the main conversation, in no envelope: never sent to that agent again."""
    return isinstance(o["recipient"], dict) and not o["taken"]


def mine(st, recipient):
    """What is pending for one recipient and may go: an outcome held at a keeper change, not delivered, or sent to a
    subagent already, may not."""
    return [o for o in st["pending"] if same(o["recipient"], recipient) and not held(o) and not sent(o)]


def wakes(o):
    return o["kind"] == "answer" and not o["acrossStop"]


def is_answer(o):
    return o["kind"] == "answer"


def batches(outs, answers_first=False):
    """What is pending for one recipient as batches (an outcome with no batch is one alone), those that hold an
    outcome that wakes first, or with `answers_first` those that hold an answer, each group in the order accepted."""
    groups, order = {}, []
    for o in outs:
        b = o.get("batch") or ("\0" + o["key"])
        if b not in groups:
            groups[b] = []
            order.append(b)
        groups[b].append(o)
    out = [groups[b] for b in order]
    leads = is_answer if answers_first else wakes
    return [g for g in out if any(leads(o) for o in g)] + [g for g in out if not any(leads(o) for o in g)]


def block(obj):
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    for ch, esc in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), (" ", "\\u2028"),
                    (" ", "\\u2029")):
        text = text.replace(ch, esc)
    return "<sheet-delivery>" + text + "</sheet-delivery>"


def answered_at(o):
    """When an answer was given, as its envelope says it (§W7): the time it was pressed where its line was a press's,
    unless that is after the outcome's own `at` (a hub's clock ahead of the Mac's); else `at`. Compared as the strings
    they are, which in the line's form is the order of the instants."""
    pressed = (o.get("press") or {}).get("at")
    return pressed if isinstance(pressed, str) and pressed <= o["at"] else o["at"]


def answer_line(o, recipient, filed, where, tz, running):
    s = o["id"]
    q = o["question"]
    a = q["asker"]
    if recipient == "main" and isinstance(a, dict):
        s += " (from the subagent %s, %s, %s)" % (mark(str(a.get("name", "")), PROSE_CUT), a["agentId"],
                                                  "which could not be sent it" if a["agentId"] in running
                                                  else "which has ended")
    if o["acrossStop"]:
        s += " (asked %s, answered %s, while this session was stopped)" % (
            local(q["askedAt"], tz, "%Y-%m-%d %H:%M"), local(answered_at(o), tz, "%Y-%m-%d %H:%M"))
    labels = [mark(p, PROSE_CUT) for p in o["picks"]]
    text = o["text"]
    if o["key"] in filed:
        tail = "their text, {:,} characters, is in {} and begins: {}".format(
            len(text), where + "/" + o["textFile"], jstr(text[:BLOCK_TEXT] + "…"))
        body = ", ".join(labels) + ". T" + tail[1:] if labels else tail
    elif labels:
        body = ", ".join(labels) + "." + (" Their text: " + jstr(text) if text else "")
    else:
        body = "their text: " + jstr(text)
    return "%s %s → %s" % (s, jstr(mark(q["question"], PROSE_CUT)), body)


def envelope_text(outs, filed, recipient, more, where, tz, running):
    ans = sorted((o for o in outs if o["kind"] == "answer"), key=lambda o: idnum(o["id"]))
    dis = sorted((o for o in outs if o["kind"] == "dismiss"), key=lambda o: idnum(o["id"]))
    lines = [] if recipient == "main" else [SUBAGENT_OPENING]
    lines.append((HEAD_ANSWERED if ans else HEAD_DISMISSED) + (MORE if more else ""))
    answered = []
    for o in ans:
        lines.append(answer_line(o, recipient, filed, where, tz, running))
        images = [where + "/" + i for i in o["images"]]
        lines += ["[Image source: %s]" % i for i in images]
        b = {"id": o["id"], "revision": o["revision"], "picks": places(o["question"], o["picks"]),
             "text": o["text"][:BLOCK_TEXT]}
        if len(o["text"]) > BLOCK_TEXT:
            b["textCut"] = True
        if "textFile" in o:
            b["textFile"] = where + "/" + o["textFile"]
        b["images"] = images
        answered.append(b)
    if dis:
        lines.append("Dismissed: %s." % ", ".join(o["id"] for o in dis))
    blk = {"v": 1, "keys": [o["key"] for o in ans] + [o["key"] for o in dis], "answered": answered,
           "dismissed": [o["id"] for o in dis]}
    if more:
        blk["more"] = True
    lines.append(block(blk))
    return "\n".join(lines)


def envelope(st, recipient, where, tz=None, running=(), answers_first=False):
    """The next envelope for one recipient (I7), packed from what is pending for it, or None: {recipient, keys, text,
    wakes, more}. `where` is the record's absolute path, which names its texts and images. `answers_first` packs the
    batches that hold an answer first, and a first batch that has to be cut its answers before its dismissals: what
    a MAWS-run session's main conversation is given (MAWS's C5, F33), so its envelope names an answer while one is
    pending, which is what fills MAWS's ring; nothing else asks for it."""
    outs = mine(st, recipient)
    if not outs:
        return None
    running = set(running)
    total = len(outs)

    def fits(chosen, filed):
        more = len(chosen) < total
        text = envelope_text(chosen, filed, recipient, more, where, tz, running)
        return text if units(text) <= BUDGET and len(chosen) <= ENVELOPE_KEYS else None

    chosen, filed, text = [], set(), None
    for i, b in enumerate(batches(outs, answers_first)):
        t = fits(chosen + b, filed)
        if t is not None:
            chosen, text = chosen + b, t
            continue
        if i == 0:
            # 2. the first batch does not fit whole: its longest texts that have a file go by head and file
            for o in sorted((o for o in b if "textFile" in o), key=lambda o: -len(o["text"])):
                filed.add(o["key"])
                t = fits(b, filed)
                if t is not None:
                    chosen, text = b, t
                    break
            else:
                # 3. still not: the batch's outcomes in order while they fit (one always does), its answers first where
                # they are to lead
                for o in (sorted(b, key=lambda o: not is_answer(o)) if answers_first else b):
                    t = fits(chosen + [o], filed)
                    if t is None and chosen:
                        break
                    chosen, text = chosen + [o], t
                if text is None:
                    text = envelope_text(chosen, filed, recipient, len(chosen) < total, where, tz, running)
        break
    ans = sorted((o for o in chosen if o["kind"] == "answer"), key=lambda o: idnum(o["id"]))
    dis = sorted((o for o in chosen if o["kind"] == "dismiss"), key=lambda o: idnum(o["id"]))
    return {"recipient": recipient, "keys": [o["key"] for o in ans + dis], "text": text,
            "wakes": any(wakes(o) for o in chosen), "more": len(chosen) < total}


def ready(st, runner, where, tz=None, running=()):
    """The ready envelopes: the main conversation's, then each subagent's that has outcomes taken; at most four
    recipients. In both runners the tool delivers (MAWS's C5, F8); under runner `maws` the main conversation's
    envelope leads with its answers (F33)."""
    recipients = ["main"]
    for o in st["pending"]:
        r = o["recipient"]
        if isinstance(r, dict) and o["taken"] and not any(same(r, x) for x in recipients):
            recipients.append({"agentId": r["agentId"]})
    out = []
    for r in recipients:
        if len(out) == VIEW_READY:
            break
        e = envelope(st, r, where, tz, running, answers_first=runner == "maws" and r == "main")
        if e is not None:
            out.append(e)
    return out


# ------------------------------------------------------------------ the view (I5)


NOT_READ = object()       # the view's `facts` when the step did not read them (C6.4's §S3)


def view(st, runner, where, surface, alive, tz=None, running=(), facts=NOT_READ):
    def asker(a):
        return a if a == "main" else {"agentId": a["agentId"], "name": str(a.get("name", ""))[:200]}

    opened = []
    for q in st["questions"]:
        v = {"id": q["id"], "revision": q["revision"], "asker": asker(q["asker"]),
             "question": q["question"][:CUT_VIEW_QUESTION], "askedAt": q["askedAt"]}
        if "header" in q:
            v["header"] = q["header"][:CUT_VIEW_HEADER]
        opened.append(v)
    order = closed_order(st)
    closed = {}
    for i in order[-VIEW_CLOSED:]:
        c = st["closed"][i]
        v = {"how": c["how"], "revision": c["revision"]}
        if "header" in c:
            v["header"] = c["header"][:CUT_VIEW_HEADER]
        if "receipt" in c:
            v["receipt"] = c["receipt"][:CUT_VIEW_RECEIPT]
        closed[i] = v
    answered = []
    for i in [i for i in order if "answer" in st["closed"][i]][-ANSWER_KEPT:]:
        c = st["closed"][i]
        v = {"id": i, "question": c["question"][:CUT_VIEW_QUESTION], "answer": c["answer"]}
        if "header" in c:
            v["header"] = c["header"][:CUT_VIEW_HEADER]
        answered.append(v)
    def pending(o):
        v = {"key": o["key"], "id": o["id"], "kind": o["kind"], "recipient": o["recipient"], "taken": o["taken"],
             "acrossStop": o["acrossStop"]}
        if held(o):
            v["held"] = True
        return v
    out = {"seq": st["seq"], "offset": st["inbox"]["offset"], "nextId": st["nextId"], "open": opened,
            "record": st["session"], "keeperGen": generation(st),
            "pending": [pending(o) for o in st["pending"][:VIEW_PENDING]],
            "pendingCount": len(st["pending"]),
            "owedAcrossStop": sum(1 for o in st["pending"] if o["acrossStop"]),
            "closed": closed, "answered": answered,
            "answeredCount": sum(1 for c in st["closed"].values() if c["how"] == "answered"),
            "ready": ready(st, runner, where, tz, running),
            "surface": None if surface is None else {f: surface[f] for f in ("name", "url", "reach")},
            "surfaces": alive}
    if "press" in st:
        out["pressOffset"] = st["press"]["offset"]   # the press file's cursor (C10, §W8), only where a press came
    if facts is not NOT_READ:
        out["facts"] = facts   # the session's project and privacy as this step read them, None where it could not
    # The latest time the step accepted an answer still owed to the main conversation, over the whole of `pending`:
    # what the mod compares with the time of a Stop (MAWS's C5, F34). A reroute and a start keep an outcome's time.
    times = [o["acceptedAt"] for o in st["pending"] if o["kind"] == "answer" and o["recipient"] == "main"
             and not held(o)]
    if times:
        out["mainAcceptedAt"] = max(times)
    return out


# ------------------------------------------------------------------ an envelope and a result, read back


BLOCK_LINE = re.compile(r"<sheet-delivery>(.*)</sheet-delivery>")
ID_RE = re.compile(r"q[1-9][0-9]{0,8}")
# An answer's line up to its body, as answer_line opens it: the id, who asked and the times where they are said, and
# the question, a JSON string.
ANSWER_HEAD = re.compile(r'(q[1-9][0-9]{0,8})'
                         r'(?: \(from the subagent [\s\S]{0,410}?, [^\s,()]+, which (?:has ended|could not be sent it)\))?'
                         r'(?: \(asked [^()\n]*, answered [^()\n]*, while this session was stopped\))?'
                         r' ("(?:[^"\\\n]|\\.)*") → ')


def _strings(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def read_block(line):
    """The `<sheet-delivery>` block a line is, checked against its published shape (I7), or None.

    Read too, though nothing writes it yet, is the short block, version 2: `{"v":2,"answered":{"q7":"<key>"},
    "dismissed":{"q9":"<key>"}}`, an empty member left out, `more` as in version 1. It says what was delivered and
    leaves the words to the prose, which already holds them. A writer uses it only where the prose reads back to the
    same words and every question was answered at its first revision, and only once every reader takes it (MAWS's
    does not): an older sminos sees no delivery in it, and would deliver the answers again."""
    m = BLOCK_LINE.fullmatch(line)
    try:
        b = json.loads(m.group(1)) if m else None
    except ValueError:
        return None
    if isinstance(b, dict) and type(b.get("v")) is int and b["v"] == 2:
        ans, dis = b.get("answered", {}), b.get("dismissed", {})
        if not isinstance(ans, dict) or not isinstance(dis, dict) or not 1 <= len(ans) + len(dis) <= ENVELOPE_KEYS \
                or not all(ID_RE.fullmatch(i) and isinstance(k, str) for d in (ans, dis) for i, k in d.items()):
            return None
        return {"v": 2, "keys": [*ans.values(), *dis.values()], "answered": [{"id": i} for i in ans],
                "dismissed": list(dis), "more": b.get("more") is True}
    if not isinstance(b, dict) or type(b.get("v")) is not int or b["v"] != 1 or not _strings(b.get("keys")) \
            or not _strings(b.get("dismissed")) or not isinstance(b.get("answered"), list):
        return None
    for a in b["answered"]:
        if not (isinstance(a, dict) and isinstance(a.get("id"), str) and ID_RE.fullmatch(a["id"])
                and isinstance(a.get("picks"), list) and all(type(n) is int for n in a["picks"])
                and isinstance(a.get("text"), str) and _strings(a.get("images"))
                and isinstance(a.get("textFile", ""), str)):
            return None
    if not all(ID_RE.fullmatch(i) for i in b["dismissed"]) \
            or not 1 <= len(b["keys"]) <= ENVELOPE_KEYS or len(b["keys"]) != len(b["answered"]) + len(b["dismissed"]):
        return None
    return b


def _segments(own, at, blk):
    """Each answer's line of the envelope whose block starts at `at` in `own`, by id; {} where the prose can be read
    more than one way. A label is written as it was asked, new lines and all, so one can hold what looks like the
    envelope's head or another answer's line: then nothing of the prose is taken."""
    head = (HEAD_ANSWERED if blk["answered"] else HEAD_DISMISSED) + (MORE if blk.get("more") is True else "") + "\n"
    heads = [m.start() for m in re.finditer(re.escape(head), own[:at])
             if m.start() == 0 or own[:m.start()].endswith("\n\n")]
    if not heads:
        return None
    prose = own[heads[0] + len(head):at]
    if blk["dismissed"]:
        tail = "Dismissed: %s.\n" % ", ".join(blk["dismissed"])
        if not prose.endswith(tail):
            return {}
        prose = prose[:-len(tail)]
    if len(heads) > 1:
        return {}
    starts, by_id = {}, {a["id"]: a for a in blk["answered"]}
    for m in re.finditer(r"(?m)^(?=q[1-9])", prose):
        got = ANSWER_HEAD.match(prose, m.start())
        if got and got.group(1) in by_id:
            if got.group(1) in starts:
                return {}
            starts[got.group(1)] = got
    order = [starts.get(a["id"]) for a in blk["answered"]]
    if None in order or [m.start() for m in order] != sorted(m.start() for m in order):
        return {}
    ends = [m.start() for m in order[1:]] + [len(prose)]
    return {m.group(1): (json.loads(m.group(2)), prose[m.end():end].removesuffix("\n")) for m, end in zip(order, ends)}


def _said(body, a):
    """(labels, text) of an answer's body in the prose, where it agrees with the block's entry `a`, else None. The
    labels are one string, joined as the envelope joins them."""
    for i in reversed(a["images"]):
        if not body.endswith("\n[Image source: %s]" % i):
            return None
        body = body[:-len("\n[Image source: %s]" % i)]
    if a["picks"] and not a["text"]:
        return (body[:-1], "") if body.endswith(".") else None
    lead = ". Their text" if a["picks"] else "their text"
    if a.get("textFile"):
        filed = re.search(r"%s, [0-9,]+ characters, is in %s and begins: \"" % (re.escape(lead), re.escape(a["textFile"])), body)
        if filed and (a["picks"] or filed.start() == 0):
            return body[:filed.start()], a["text"]
    i = body.rfind(lead + ': "')      # a note's own quotes are escaped, so none of its text is this
    try:
        text = json.loads(body[i + len(lead) + 2:]) if i >= 0 else None
    except ValueError:
        return None
    if not isinstance(text, str) or text[:BLOCK_TEXT] != a["text"] or (i > 0 and not a["picks"]):
        return None
    return body[:i], text


# What ends an answer's body in the prose: its images' lines, and before them its text, inline or by its file.
IMAGE_LINES = re.compile(r"(?:\n\[Image source: [^\n]*\])+\Z")
INLINE_TEXT = re.compile(r'(?:\A|\. )[tT]heir text: ("(?:[^"\\\n]|\\.)*")\Z')
FILED_TEXT = re.compile(r'(?:\A|\. )[tT]heir text, [0-9,]+ characters, is in ([^\n]+) and begins: ("(?:[^"\\\n]|\\.)*")\Z')


def _said_alone(body):
    """An answer's body read with no block to check it against (version 2): {labels, text, cut, file, images}, or None
    where it is not as `answer_line` writes one."""
    pictures = IMAGE_LINES.search(body)
    images = pictures.group(0).count("\n") if pictures else 0
    body = body[:pictures.start()] if pictures else body
    for pattern in (FILED_TEXT, INLINE_TEXT):
        m = pattern.search(body)
        if m is None:
            continue
        try:
            text = json.loads(m.group(m.lastindex))
        except ValueError:
            return None
        filed = pattern is FILED_TEXT
        return {"labels": body[:m.start()], "text": text.removesuffix("…") if filed else text, "cut": filed,
                "file": m.group(1) if filed else None, "images": images}
    return {"labels": body[:-1], "text": "", "cut": False, "file": None, "images": images} if body.endswith(".") else None


def read_envelope(text):
    """{"answered": [{id, question, labels, picks, text, cut, file, images}], "dismissed": [ids], "keys"} of a text one
    of the sheet's routes carried to the main conversation (the caller knows the row it came in is a route's), or
    None where it is no envelope: the text opens with an item of the sheet's, and its last line is the block.

    The person's own words come from the block, or from the prose where it holds more of the same text; `cut` says the
    text is only its beginning, `file` where the whole is. `question` and `labels` stand in the prose alone and are
    the asker's words; they are None where the prose can be read more than one way. A version 2 block holds neither
    places nor text: `picks` is None, and `text` is None too where the prose cannot be read."""
    own = text.rstrip()
    at = own.rfind("\n") + 1
    blk = read_block(own[at:]) if own.startswith("[sheet v1] ") else None
    segments = _segments(own, at, blk) if blk else None
    if segments is None:
        return None
    answered = []
    for a in blk["answered"]:
        question, body = segments.get(a["id"], (None, None))
        if blk["v"] == 2:
            said = _said_alone(body) if body is not None else None
            said = said or {"labels": None, "text": None, "cut": False, "file": None, "images": 0}
            answered.append({"id": a["id"], "question": question, "picks": None, **said})
            continue
        labels, whole = (_said(body, a) if body is not None else None) or (None, a["text"])
        answered.append({"id": a["id"], "question": question, "labels": labels, "picks": a["picks"], "text": whole,
                         "cut": a.get("textCut") is True and len(whole) <= BLOCK_TEXT, "file": a.get("textFile"),
                         "images": len(a["images"])})
    return {"answered": answered, "dismissed": blk["dismissed"], "keys": blk["keys"]}


_ADDED = r"q[0-9]+(?: \(entry [0-9]+\))?"
_REVISED = r"q[0-9]+ \((?:entry [0-9]+, )?revision [0-9]+\)"
RESULT_LINE = re.compile(r"(?=.)(?:Added (?P<added>{0}(?:, {0})*)\.(?: |\Z))?(?:Revised (?P<revised>{1}(?:, {1})*)\.(?: |\Z))?"
                         r"(?:Withdrew (?P<withdrew>q[0-9]+(?:, q[0-9]+)*)\.)?".format(_ADDED, _REVISED))


def read_result(text):
    """A call's result by its first line (X7, types/sheet/grammar/result.md), as `result.examples.json` words it
    parsed: its form, and for sentences what was added, revised and withdrawn. None for any other text."""
    first = text.split("\n", 1)[0]
    if first in ("Nothing done.", "Outcome not known yet."):
        return {"form": "nothing" if first == "Nothing done." else "unknown"}
    m = RESULT_LINE.fullmatch(first)
    if not m or first.endswith(" "):
        return None

    def items(group):
        out = []
        for i, entry, revision in re.findall(r"(q[0-9]+)(?: \((?:entry ([0-9]+))?(?:, )?(?:revision ([0-9]+))?\))?", m.group(group) or ""):
            out.append({"id": i, **({"entry": int(entry)} if entry else {}), **({"revision": int(revision)} if revision else {})})
        return out
    return {"form": "sentences", "added": items("added"), "revised": items("revised"),
            "withdrew": [x["id"] for x in items("withdrew")]}


# ------------------------------------------------------------------ the context at a start (I10)


def question_line(lead, id_, revision, asker, header, question, labels, qcut=None, lcut=None):
    s = "%s %s (revision %d)" % (lead, id_, revision)
    if isinstance(asker, dict):
        s += ", asked by the subagent %s (%s)" % (mark(str(asker.get("name", "")), PROSE_CUT), asker["agentId"])
    if header is not None:
        s += " " + jstr(header)
    s += " — " + jstr(mark(question, qcut) if qcut else question)
    if labels:
        s += " Options: %s." % "; ".join("%d. %s" % (n, mark(x, lcut) if lcut else x) for n, x in enumerate(labels, 1))
    else:
        s += " No options: answered in text."
    return s


def moved(qs, session):
    """The import's summary line, at most IMPORT_BUDGET units: each question while they fit, then how many more and
    where they are read."""
    lead = "Moved onto the sheet from the earlier question tool: "
    items = ["%s %s (call %s, question %d)" % (q["id"], jstr(mark(q["question"], PROSE_CUT)),
                                               q["importedFrom"]["callId"], q["importedFrom"]["index"] + 1) for q in qs]
    whole = lead + ", ".join(items) + "."
    if units(whole) <= IMPORT_BUDGET:
        return whole

    def rest(k):
        left = qs[k:]
        span = left[0]["id"] if len(left) == 1 else "%s to %s" % (left[0]["id"], left[-1]["id"])
        return "and %d more, %s: sminos sheet show --session %s prints them." % (len(left), span, session)

    k, used = 0, units(lead)             # the whole did not fit, so the last item never ends the list: something is left
    while k + 1 < len(items) and used + units(items[k]) + 2 + units(rest(k + 1)) <= IMPORT_BUDGET:
        used += units(items[k]) + 2
        k += 1
    return lead + "".join(x + ", " for x in items[:k]) + rest(k)


def context(st, session, after, empty=None, floor_known=False, imported=()):
    """I10's text for the main conversation at a start (`after`: "a resume", "a compaction", "a start", MOVED_AFTER),
    or "" when the sheet has nothing to say. An outcome held at a keeper change, or not delivered, is not listed: the
    conversation may hold it already, and is told nothing of it (C8, N4). `session` is the session that steps, which
    `sminos sheet show --session` takes for the record whatever its role."""
    pend = [o for o in st["pending"] if o["recipient"] == "main" and not held(o)]
    if not st["questions"] and not pend:
        if empty == "fork":
            return FORK_LINE + (" New ids start at q%d." % st["nextId"] if floor_known else "")
        if empty == "lost":
            return LOST_LINE + " New ids start at q%d." % st["nextId"]
        return ""

    def items(qcut=None, lcut=None):
        out = []
        for q in st["questions"]:
            out.append((q["id"], question_line("Open:", q["id"], q["revision"], q["asker"], q.get("header"),
                                               q["question"], [o["label"] for o in q["options"]], qcut, lcut)))
        for o in pend:
            s = o["question"]
            lead = ("Answered, the answer not yet delivered to you:" if o["kind"] == "answer"
                    else "Dismissed, not yet told to you:")
            out.append((o["id"], question_line(lead, o["id"], o["revision"], s["asker"], s.get("header"),
                                               s["question"], s["options"], qcut, lcut)))
        return out

    head = "[sheet v1] Your question sheet, after %s." % after
    foot = []
    if imported:
        foot.append(moved([q for q in st["questions"] if q.get("importedFrom", {}).get("callId") in imported],
                          session))
    foot.append("New ids continue from q%d." % st["nextId"])
    whole = "\n".join([head] + [x for _, x in items()] + foot)
    if units(whole) <= BUDGET:
        return whole
    cut = items(CONTEXT_QUESTION, CONTEXT_LABEL)
    whole = "\n".join([head] + [x for _, x in cut] + foot)
    if units(whole) <= BUDGET:
        return whole
    # past the budget even cut: the list stops where the budget does, and says what it left out
    def more(rest):
        span = rest[0][0] if len(rest) == 1 else "%s to %s" % (rest[0][0], rest[-1][0])
        return "and %d more open, %s: sminos sheet show --session %s prints them." % (len(rest), span, session)

    fixed = units(head) + sum(units(x) + 1 for x in foot)
    sizes = [units(x) + 1 for _, x in cut]
    k, acc = len(cut), sum(sizes)
    while k > 0:
        k -= 1
        acc -= sizes[k]
        if fixed + acc + units(more(cut[k:])) + 1 <= BUDGET:
            break
    return "\n".join([head] + [x for _, x in cut[:k]] + [more(cut[k:])] + foot)
