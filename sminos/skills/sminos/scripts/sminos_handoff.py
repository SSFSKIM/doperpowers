"""Delivery across an engine fork. Only the address changes, never a log event.

The ordinary delivery frontier cannot express "also this older position": the
job may already have joined independently, addressed and settled later events
of the very same writer. Give each transferred position its own local slot
in the job's delivery record (sminos.carry_slot), under the job's usual lock.
No log append, second body, change of signer, or new outcome identity. Older
copies preserve these as ordinary entries of writers no log has. A settled
slot fences a replay even after the job has delivered the event.

The journal's carry runs before membership is published. Both delivery locks
are held, in id order and with a bound (a sender can hold one and want the
seat); the new obligation is durable before the old one is discharged.
A late append for a retired id takes the same path while that retirement
stands. A new episode of that id inherits no slot.
"""
import contextlib
import time

import sminos as S


def _tail(session):
    path = S.transcript_now(session)
    if not path:
        return
    try:
        with open(path, "rb") as f:
            for _, line in S._lines_backward(f, S._complete_end(f), 4 << 20):
                if b'"continued-in"' in line or b'"queue-operation"' in line or b'[sminos ' in line:
                    row = S._record(line)
                    if row:
                        yield row
    except OSError:
        return


def _evidence(old, new):
    """The terminal's fork and any still queued input around it. The peer
    enqueue has *no* content or id. Never treat one as a delivered prompt,
    nor a dequeue as evidence of which event reached the conversation."""
    fork, waiting, removed, texts = None, [], 0, []
    for row in _tail(old):
        if row.get("type") == "continued-in":
            if fork is not None or row.get("continuedInSessionId") != new:
                break
            fork = S._ts_epoch(row.get("timestamp"))
        elif row.get("type") == "queue-operation":
            op = row.get("operation")
            if op in ("dequeue", "remove"):
                removed += 1
            elif op == "enqueue":
                if removed:
                    removed -= 1
                elif (at := S._ts_epoch(row.get("timestamp"))) is not None:
                    waiting.append(at)
        elif (text := S._delivered_text(row)):
            texts.append(text)
    return fork, waiting, texts


def _frame(log, event, texts):
    # Most events awaiting the move were never pushed. Only a matching
    # reference calls for the log-wide ambiguity check in frame_probe.
    needle = "id=%s]" % event["msg_id"] if event.get("msg_id") and not S.notice_of(event) \
        else " %s from " % S.event_ref(event)
    probe = None
    for text in texts:
        if needle in text.partition("\n")[0]:
            probe = probe or S.frame_probe(log, event)
            if probe and probe[1](text):
                return True
    return False


def in_fork(log, session, event):
    """Also checked at delivery: the job's transcript need not exist when
    the move is journaled. Only an engine delivery row counts, not a quote."""
    return _frame(log, event, (S._delivered_text(row) for row in _tail(session)))


def _lost(fork, waiting, e):
    # Compatibility with a sender which crossed the fork and already settled.
    # With no per-event settlement time in that version, a nearby outstanding
    # enqueue and the event time together bound the ambiguity. Older messages
    # missing from a compacted transcript are not evidence of a missed push.
    at = S._ts_epoch(e.get("ts"))
    return fork is not None and at is not None and any(
        stamp >= fork - 5 and at >= fork - 5 and -1 <= stamp - at <= 10 for stamp in waiting)


def _plan(log, old, new, src, dst, events, evidence, thread=None):
    """(source debts to close, admissions). Add only obligations the job
    doesn't have to its own record. A broadcast can address both processes."""
    fork, waiting, texts = evidence
    owed = S._owed(events, old, src)
    close, admitted = [], {}
    candidates = list(owed)
    if waiting:
        candidates += [e for e in S._owed(events, old, {}) if e["seq"] <= S._delivery(src, e["writer"])["settled"]
                       and _lost(fork, waiting, e)]
    if candidates:
        texts = texts + [S._delivered_text(row) for row in _tail(new)]
    for e in candidates:
        w, seq = S.position(e), e["seq"]
        entry = S._delivery(src, w)
        if seq > entry["settled"]:
            close.append(e)
        origin = S.recipient(e, old)
        # A subagent's address is local to that process, never the job's main loop.
        if S.agent_of(e, origin) or entry.get("held", {}).get(seq, thread) != thread:
            continue
        if S.addressed_to(e, new):
            continue   # the very same event already belongs to the job's ordinary stream
        recovered = seq <= entry["settled"] or getattr(e, "recovered", False)
        slot = S.carry_slot(origin, e, recovered)
        if slot in dst or S.carry_slot(origin, e, not recovered) in dst:
            continue
        if S.holder_module().admitted(log.id, old, e) or _frame(log, e, texts):
            admitted[w, seq] = "sent"
            continue
        noted = entry.get("pushed")
        if noted and noted[0] == seq and not _lost(fork, waiting, e):
            admitted[w, seq] = noted[1]
            continue
        dst[slot] = S._entry(0, seq, held={seq: thread} if thread else {})
    return close, admitted


def _move(project, old, new, thread, evidence, deadline, end):
    with contextlib.ExitStack() as stack:
        for sid in sorted({old, new}):
            stack.enter_context(S.flocked(S.project_path(project, "delivered", S.reader_key(sid) + ".lock"),
                                           lock_until=deadline))
        src, dst = S._writable(project, old), S._writable(project, new)
        events = S._store_whole(project, "log", shared=True)[1]
        if end is not None and S.threads_module().in_effect(S._own_events(project, old)) != end:
            return True
        before = len(dst)
        close, admitted = _plan(project, old, new, src, dst, events, evidence, thread)
        if len(dst) != before:
            S._delivered_write(project, new, dst, durable=True)
        outcomes = S.sibling_module("sminos_outcomes")
        for e in close:
            word = admitted.get((S.position(e), e["seq"]))
            if word and S.sibling_module("sminos_policy").outside_origin(e) and not outcomes.record(
                    project, e, S.recipient(e, old), word, None):
                return False
        if close:
            for e in close:
                key = S.position(e)
                src[key] = S._entry(e["seq"], revoked=S._delivery(src, key).get("revoked", ()))
            S._delivered_write(project, old, src, durable=True)
            for e in close:
                if (word := admitted.get((S.position(e), e["seq"]))):
                    S.notice_receipt(project, S.recipient(e, old), e, word)
                S.holder_module().settled(project.id, old, e)
    return True


def _channels(old, new, thread, evidence, deadline):
    """Ordinary channel debt already belongs to the thread. Only a
    *settled* enqueue an older deliverer missed needs a recovery slot."""
    fork, waiting, texts = evidence
    if not thread or not waiting or fork is None:
        return
    t = S.threads_module().get(thread)
    if not t:
        return
    channels = S.channels_module()
    for cid in S.threads_module().held_set(t):
        log = S.known_project(cid)
        d = channels.debt(log, t) if log else None
        if not d:
            continue
        events = S._store_whole(log, "log", shared=True)[1]
        suspects = [e for e in channels.owed(d, events, {}) if _lost(fork, waiting, e)
                    and not S.agent_target(e, thread)]
        if not suspects:
            continue
        with S.flocked(S.project_path(log, "delivered", thread + ".lock"), lock_until=deadline):
            record = S._writable(log, thread)
            before = len(record)
            for e in suspects:
                if e["seq"] <= S._delivery(record, e["writer"])["settled"] and not _frame(log, e, texts) \
                        and not in_fork(log, new, e) and not S.holder_module().admitted(cid, old, e, thread):
                    record.setdefault(S.carry_slot(old, e, True), S._entry(0, e["seq"]))
            if len(record) != before:
                S._delivered_write(log, thread, record, durable=True)


def transfer(project, old, new, thread=None, end=None):
    """Replaying the carry or forwarding a late arrival (end: the retired
    event that must still stand). A failed write leaves the journal open."""
    if old == new:
        return False
    deadline = S._RECORD_DEADLINE or S.lock_bound()
    if deadline is None:
        deadline = time.time() + S.sibling_module("sminos_outcomes").SETTLE_WAIT
    try:
        evidence = _evidence(old, new) if end is None else (None, [], [])
        _channels(old, new, thread, evidence, deadline)
        return _move(project, old, new, thread, evidence, deadline, end)
    except (S.LockBusy, OSError, S.PositionsUnread) as err:
        S.deferred("carrying delivery for %s: %s" % (old[:8], err))
        return False
