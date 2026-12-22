"""Delivery across an engine fork. Only the address changes, never the event.

A settled push can still be queued when the engine forks. Under the delivery
locks compare the recent push notes (sminos.delivered_settle) and outstanding
events with what the conversation actually contains. A gate's proof instead
is its admission. Only old binaries need the anonymous queue heuristic.

A job which joined independently may have settled later events of the same
writer. Each transferred position therefore has its own local delivery slot
(sminos.carry_slot), an ordinary writer entry to older copies. No new log
event or change to the original signer, audience or outcome address.
"""
import contextlib
import time

import sminos as S


def _rows(session):
    path = S.transcript_now(session)
    if not path:
        return
    try:
        with open(path, "rb") as f:
            for line in f:
                if b'[sminos ' in line or b'"continued-in"' in line or b'"queue-operation"' in line:
                    row = S._record(line)
                    if row:
                        yield row
    except FileNotFoundError:
        return


def _evidence(old, new):
    """Only the prefix before the marker was forked. An enqueue, including
    one with content, isn't a prompt. The engine may copy neither it nor
    its command into the job when it interrupts a running tool."""
    frames, queue = [], []
    before = True
    for row in _rows(old):
        if row.get("type") == "continued-in" and row.get("continuedInSessionId") == new:
            before = False
        elif row.get("type") == "queue-operation":
            if row.get("operation") == "enqueue":
                queue.append(row)
            elif row.get("operation") in ("dequeue", "remove") and queue:
                queue.pop(0)
            elif row.get("operation") == "popAll":
                queue.clear()
        elif before and (text := S._delivered_text(row, include_receipts=False)):
            frames.append(text)
    frames.extend(text for row in _rows(new) if (text := S._delivered_text(row, include_receipts=False)))
    return frames, queue


def _key(e):
    return e["writer"], e["seq"]


def _present(log, events, frames):
    """Read a batch as the sender wrote it: whole frames from the start,
    separated by two newlines. Never search inside a message for a quote."""
    by_head = {}
    for e in events:
        body = S.frame_of(log, e)
        by_head.setdefault(body.partition("\n")[0], []).append((body, _key(e)))
    seen = set()
    for text in frames:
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
    return seen


def in_fork(log, session, event):
    """Check again just before retry: the job's transcript can appear
    after the journal has advanced the thread."""
    return bool(_present(log, [event], (S._delivered_text(row, include_receipts=False) for row in _rows(session))))


def _recover(log, old, new, record, events, owed):
    """What to retry of an old delivery, plus proof for any still owed.
    A recent note names the exact position, independent of both clocks.
    An older copy can only be recognized by an outstanding enqueue: match
    the envelope when present, else only nearby log times (no id or body
    in that engine version). A recovery is labeled as possibly seen."""
    frames, queue = _evidence(old, new)
    notes = {_key(n): n for n in getattr(record, "recent", ())}
    legacy = [S._ts_epoch(r.get("timestamp")) for r in queue if not r.get("content")]
    bodies = [r["content"] for r in queue if isinstance(r.get("content"), str)]
    retry = []
    for e in events:
        note = notes.get(_key(e))
        if note:
            if note["session"] == old and not note.get("admitted"):
                retry.append(e)
            continue
        # Compatibility only: no inferred timestamp decides a noted push.
        if not queue or e["seq"] > S._delivery(record, e["writer"])["settled"]:
            continue
        if (bodies and any(S.frame_of(log, e) in text for text in bodies)) or (legacy
                and (at := S._ts_epoch(e.get("ts"))) is not None
                and any(t is not None and -1 <= t - at <= 10 for t in legacy)):
            retry.append(e)
    seen = _present(log, owed + retry, frames)
    return [e for e in retry if _key(e) not in seen], seen


def _move(project, old, new, thread, deadline, end):
    # In id order, bounded: a sender may already hold one and want the seat.
    with contextlib.ExitStack() as locks:
        for sid in sorted({old, new}):
            locks.enter_context(S.flocked(S.project_path(project, "delivered", S.reader_key(sid) + ".lock"),
                                          lock_until=deadline))
        src, dst = S._writable(project, old), S._writable(project, new)
        events = S._store_whole(project, "log", shared=True)[1]
        if end is not None:
            threads = S.threads_module()
            if threads.in_effect(S._own_events(project, old)) != end:
                return True
            if thread and (threads.get(thread) or {}).get("current") != new:
                # Another move won the destination lock. Rediscover its
                # current session rather than leave a slot behind it.
                S.deferred("the destination of %s moved again" % old[:8])
                return False
        owed = S._owed(events, old, src)
        retry, seen = [], set()
        if end is None and (src or owed):
            # A previous carry may have arrived from a still earlier session.
            recent = {_key(n): n.get("source") for n in getattr(src, "recent", ())}
            mine = S._owed(events, old, {})
            mine.extend(S.CarriedEvent(e, recent[_key(e)], src) for e in events
                        if recent.get(_key(e)) and S.addressed_to(e, recent[_key(e)]))
            retry, seen = _recover(project, old, new, src, mine, owed)
        before, confirmed = len(dst), {}
        hd = S.holder_module()
        for e in owed + retry:
            entry = S._delivery(src, S.position(e))
            origin = S.recipient(e, old)
            if S.agent_of(e, origin) or entry.get("held", {}).get(e["seq"], thread) != thread:
                continue   # a process's subagent or a different thread is not the job
            if S.addressed_to(e, new) or any(S.carry_slot(origin, e, r) in dst for r in (True, False)):
                continue   # the job already has this position (or has settled it)
            if hd.admitted(project.id, old, e) or (_key(e) in seen and not hd.exists(project.id, old, e)):
                confirmed[_key(e)] = "sent"
                continue
            recovered = e["seq"] <= entry["settled"] or getattr(e, "recovered", False)
            dst[S.carry_slot(origin, e, recovered)] = S._entry(0, e["seq"], held={e["seq"]: thread} if thread else {})
        # A crash after the first rename leaves a slot whose very existence
        # fences the replay, even if the job has delivered it in the meantime.
        if len(dst) != before:
            S._delivered_write(project, new, dst, durable=True)
        outcomes = S.sibling_module("sminos_outcomes")
        for e in owed:
            if _key(e) in confirmed and S.sibling_module("sminos_policy").outside_origin(e) and not outcomes.record(
                    project, e, S.recipient(e, old), "sent", None):
                return False
            key = S.position(e)
            src[key] = S._entry(e["seq"], revoked=S._delivery(src, key).get("revoked", ()))
        if owed or getattr(src, "recent", ()):
            if isinstance(src, S.DeliveryRecord):
                src.recent.clear()
            S._delivered_write(project, old, src, durable=True)
            for e in owed:
                if _key(e) in confirmed:
                    S.notice_receipt(project, old, e, "sent")
                hd.settled(project.id, old, e)
    return True


def channel(o, events, record):
    """A channel's obligations already follow its thread. Check the old
    pushes once under that thread's delivery lock at its first pass on the
    job. The project journal never waits for a channel which may itself be
    waiting for that journal."""
    t = S.threads_module().get(o.thread)
    if not record or not t or t["current"] != o.session or len(t["sessions"]) < 2:
        return
    # Two moves may have completed between channel passes. Follow only
    # actual continuations back to the session this record last saw.
    successor = o.session
    mine = S.channels_module().owed(o, events, {})
    for old in reversed(t["sessions"][:-1]):
        move = S.threads_module().in_effect(S._own_events(o.project, old)) or {}
        if move.get("reason") != "continued" or move.get("to") != successor:
            continue
        retry, _ = _recover(o.channel, old, successor, record, mine, [])
        for e in retry:
            if not S.agent_target(e, o.thread) and not S.holder_module().admitted(o.channel.id, old, e, o.thread):
                record.setdefault(S.carry_slot(old, e, True), S._entry(0, e["seq"]))
        if old == record.checked:
            break
        successor = old
    record.recent = [n for n in record.recent if n["session"] == o.session]
    record.checked = o.session
    S._delivered_write(o.channel, o.thread, record, durable=True)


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
