"""A fork moves delivery positions, never signed events. A job may already
have settled later events of the same writer, hence independent slots.
The old address remains the one the sender knows for outcomes.
"""
import collections
import contextlib
import json
import os
import time

import sminos as S


TAIL = 128   # whole socket pushes, not events
AGENTS_TAIL = 512   # messages to subagents


def _path(project, session):
    return S.project_path(project, "pushes", S.reader_key(session) + ".jsonl")


def _agents_path(project, session):
    return S.project_path(project, "pushes", S.reader_key(session) + ".agents.jsonl")


def note(project, session, events, uncertain=False):
    """Under the delivery lock, before settlement. One append for the
    entire batch. Outside moves only occasional compaction and a sender
    whose event another deliverer settled (pushed) read this file.
    `uncertain`: the hand-over may not have reached the process, said in a
    line of its own, which a copy older than it skips; it follows the batch,
    so no cut of the tail keeps the batch without it."""
    path = _path(project, session)
    batch = [[e["writer"], e["seq"], S.recipient(e, session)] for e in events]
    with open(path, "ab") as f:
        # Start, don't end, with the separator: a torn previous append
        # cannot swallow the next good batch.
        f.write(b"\n" + json.dumps(batch).encode() + (
            b"\n" + json.dumps({"uncertain": [[w, n] for w, n, _ in batch]}).encode() if uncertain else b""))
        if f.tell() < 65536:
            return
    with open(path, "rb") as f, open(path + ".tmp", "wb") as out:
        out.writelines(collections.deque(f, TAIL))
    os.replace(path + ".tmp", path)


def note_agent(project, session, e):
    """One the bridge took, or may have, for a subagent of the session: evidence for its move (sminos_landing) and
    nothing else, so in a file of its own, where it takes no place of the notes a hand-off reads."""
    path = _agents_path(project, session)
    with open(path, "ab") as f:
        f.write(b"\n" + json.dumps([e["writer"], e["seq"]]).encode())
        if f.tell() < 65536:
            return
    with open(path, "rb") as f, open(path + ".tmp", "wb") as out:
        out.writelines(collections.deque(f, AGENTS_TAIL))
    os.replace(path + ".tmp", path)


def handed(project, session):
    """{(writer, seq)} noted as handed to a process of the session, its subagents' included."""
    got = set(_recent(project, session))
    with contextlib.suppress(FileNotFoundError), open(_agents_path(project, session), "rb") as f:
        for line in f:
            with contextlib.suppress(ValueError, TypeError):
                writer, seq = json.loads(line)
                got.add((writer, seq))
    return got


def _notes(project, session):
    """The recent notes as written: (the batches, the uncertain marks)."""
    batches, marks = [], []
    try:
        with open(_path(project, session), "rb") as f:
            for line in collections.deque(f, TAIL):
                # A cut in an append precedes settlement, so its event
                # is still owed. Keep reading the other complete notes.
                with contextlib.suppress(ValueError):
                    row = json.loads(line)
                    (batches if isinstance(row, list) else marks).append(row)
    except FileNotFoundError:
        pass
    return batches, marks


def _recent(project, session):
    """The position and original addressee of each recent hand-over, an uncertain one's too."""
    return {(w, n): source for batch in _notes(project, session)[0] for w, n, source in batch}


def pushed(project, session, e):
    """Whether a deliverer noted handing the event to the session's process
    (#940). The note precedes the settlement, so a sender that finds its
    event settled needs no look at the transcript. False claims nothing: a
    receipt, a reply, a subagent's event and a push by a copy older than the
    notes leave none, and one marked uncertain may not have arrived. Nor is a
    note evidence once the session went on in a background job, whose fork
    drops what was queued behind a turn: the move owes that to the job
    (transfer)."""
    try:
        batches, marks = _notes(project, session)
    except OSError:
        return False
    at = [e["writer"], e["seq"]]
    return any(at == row[:2] for batch in batches for row in batch) \
        and not any(at in mark["uncertain"] for mark in marks) and not S.continued_in(session)


def _frames(session, successor=None):
    path = S.transcript_now(session)
    if not path:
        return
    with contextlib.suppress(OSError), open(path, "rb") as f:
        for line in f:
            if b'[sminos ' not in line and b'"continued-in"' not in line:
                continue
            row = S._record(line) or {}
            if successor and row.get("type") == "continued-in" and row.get("continuedInSessionId") == successor:
                break   # anything later was not forked
            if text := S._delivered_text(row, include_receipts=False):
                yield text


def inherited(project, member, events):
    """One unlocked scan when the job can take its first push. Match whole
    frames, including a batch's next frame, never a quote in the body."""
    by_head = {}
    for e in events:
        body = S.frame_of(project, e)
        by_head.setdefault(body.partition("\n")[0], []).append((body, (e["writer"], e["seq"])))
    seen = set()
    successor = None
    for session in (member.session, *getattr(member, "former", ())):
        for text in _frames(session, successor):
            while text:
                matches = [(body, key) for body, key in by_head.get(text.partition("\n")[0], ())
                           if text == body or text.startswith(body + "\n")]
                if len(matches) != 1:
                    break
                body, key = matches[0]
                seen.add(key)
                if not text.startswith("\n\n", len(body)):
                    break
                text = text[len(body) + 2:]
        successor = session
    return seen


def channel(o, events, record):
    """Channel debt already belongs to the thread. Add only its recent
    pushes, at the first pass under the channel lock (taking it inside the
    project journal would invert the locks)."""
    if not getattr(o.member, "former", ()):
        return
    mine = S.channels_module().owed(o, events, {})
    for old in o.member.former:
        notes = _recent(o.channel, old)
        for e in mine:
            if (e["writer"], e["seq"]) in notes and e["seq"] <= S._delivery(record, e["writer"])["settled"]:
                record.setdefault(S.carry_slot(old, e), S._entry(0, e["seq"]))
        if "!fork:" + old in record:
            break
    record["!fork:" + o.session] = S._entry(0)
    S._delivered_write(o.channel, o.thread, record, durable=True)


def _move(project, old, new, thread, deadline, end):
    with contextlib.ExitStack() as locks:
        for sid in sorted({old, new}):
            locks.enter_context(S.flocked(S.project_path(project, "delivered", S.reader_key(sid) + ".lock"),
                                          lock_until=deadline))
        if end is not None:
            threads = S.threads_module()
            if threads.in_effect(S._own_events(project, old)) != end:
                return True
            if thread and (threads.get(thread) or {}).get("current") != new:
                S.deferred("the destination of %s moved again" % old[:8])
                return False
        src, dst = S._writable(project, old), S._writable(project, new)
        events = S._store_whole(project, "log", shared=True)[1]
        owed = S._owed(events, old, src)
        notes = _recent(project, old) if end is None else {}
        hd = S.holder_module()
        before = len(dst)
        for e in owed:
            entry = S._delivery(src, S.position(e))
            if hd.admitted(project.id, old, e):
                outcomes = S.sibling_module("sminos_outcomes")
                if S.sibling_module("sminos_policy").outside_origin(e) and not outcomes.record(
                        project, e, S.recipient(e, old), "sent", None):
                    return False
                S.notice_receipt(project, old, e, "sent")
            elif not S.agent_of(e, old) and entry.get("held", {}).get(e["seq"], thread) == thread:
                notes[e["writer"], e["seq"]] = S.recipient(e, old)
        for e in events:
            source = notes.get((e["writer"], e["seq"]))
            if not source or not S.addressed_to(e, source, carried=True):
                continue
            # A prejoined job can be named too. Only its still-open
            # position suffices: a closed one may only mean “no inbox”.
            if S.addressed_to(e, new) and e["seq"] > S._delivery(dst, e["writer"])["settled"]:
                continue
            dst.setdefault(S.carry_slot(source, e), S._entry(0, e["seq"], held={e["seq"]: thread} if thread else {}))
        # Destination first. Even a settled slot fences a journal replay.
        if end is None and (notes or not S.peer_for_session(new)):
            dst.setdefault("!fork:" + new, S._entry(0))
        if len(dst) != before:
            S._delivered_write(project, new, dst, durable=True)
        if owed:
            for e in owed:
                key = S.position(e)
                src[key] = S._entry(e["seq"], revoked=S._delivery(src, key).get("revoked", ()))
            S._delivered_write(project, old, src, durable=True)
            for e in owed:
                hd.settled(project.id, old, e)
        if end is None:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(_path(project, old))
    return True


def transfer(project, old, new, thread=None, end=None):
    """Replay the carry or forward a late append while its retirement
    stands. A failed write leaves the journal open."""
    if old == new:
        return False
    deadline = S._RECORD_DEADLINE or S.lock_bound()
    if deadline is None:
        deadline = time.time() + S.sibling_module("sminos_outcomes").SETTLE_WAIT
    try:
        return _move(project, old, new, thread, deadline, end)
    except (S.LockBusy, OSError, S.PositionsUnread) as err:
        S.deferred("carrying delivery for %s: %s" % (old[:8], err))
        return False
