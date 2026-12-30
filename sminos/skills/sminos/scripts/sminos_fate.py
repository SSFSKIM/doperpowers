"""sminos_fate — what became of a message, for each of its recipients (X11: MAWS's
docs/doperpowers/specs/2026-12-30-rw10-g7-message-fate-design.md, whose table says what each step means and proves).

`kept < left < there, held < handed < entered < answered`, or `undelivered`; `unknown` where nothing proves one.

**At the recipient's machine** each thing that happens to a message is noted as it happens (`note`), in
`projects/<id>/fates/<session>.json`: what the hand-over made of it (sminos._conclude), that it entered the conversation
or was lost (sminos_arrival), that its session ended (sminos_outcomes). It is evidence only: a refusal because the
session is not the sender's to reach is never noted, and nor is an uncertain hand-over. The uplink tells the sender's
machine what stood long enough (`publish`), as an event in the log that holds the message, under the recipient session's
own writer for the audience the two sessions share:

    {"kind": "fate", "session": <the sender's>, "of": [{"writer", "seq", "n", "step", "why"?, "at"}]}

`n` is the recipient's place in the message's `to`, so that the recipient is named by nothing an audience check would
miss; there is no `to`, which every version of sminos would deliver by. It goes by the choice every message goes by
(sminos.streams_for): where that session could not write to the sender now, nothing is written.

**At the sender's machine** `fates` puts together what the log, the hub's answers and, for a session of this machine,
the evidence itself say. A report counts only from the recipient or a session that continues it, signed by a machine
whose snapshots of that session the hub took (`_spoken_by`). Everything the recipient's side said is dropped for a
session this one could not write to now (`tellable`), so that one which was closed, one that is gone and one that never
answered read alike. The sender's session is told, unasked, only of a message that did not arrive or is held (`owed`):
by the uplink's notice (HubLog.show_notices), else at its next start (`start_lines`). `sminos fate` asks.

`$SMINOS_HOME/fates/<session>.json` is the listing MAWS follows (types/fates/), written by the uplink (`refresh`);
`fates/told/<session>.json` holds what the session was told.
"""

import contextlib
import glob
import json
import os
import re
import sys
import time

import sminos as S

V = 1
KEPT = 14 * 86400.0      # s evidence is kept, as the arrival ledger keeps its own
MOST = 512               # messages of one session and log
GIVEN_UP = 2000          # and of those given up on, kept past both: a move must never owe one again
LISTED = 200             # messages of one sender in its listing
SOON, LATER = 5.0, 30.0  # s an arrival or an end stands before it is told, and any other step
ASK, ASK_MOST = 20.0, 300.0   # s a message is `kept` before the hub is asked what it holds, and at most between two asks:
#                          it says so of itself only as a stream opens
AT_START, NOTICED = 3, 10   # lines a start says, and one notice
STEPS = ("unknown", "kept", "left", "there", "held", "handed", "entered", "answered", "undelivered")
ENDS = ("entered", "undelivered")
WHYS = ("read-only", "ended", "lost", "failed", "not-reachable")


def _rel(project, session):
    return os.path.join(project.home, "fates", S.reader_key(session) + ".json")


def _load(path):
    try:
        d = S.json_at(path)
    except (OSError, ValueError):
        return {}
    m = d.get("m") if isinstance(d, dict) and d.get("v") == V else None
    return {k: v for k, v in m.items() if isinstance(v, dict) and v.get("step") in STEPS} if isinstance(m, dict) else {}


def _write(path, m):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    S.write_json(path, {"v": V, "m": m})


def _locked(path, wait=2.0):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    return S.flocked(path[:-len(".json")] + ".lock", lock_until=time.time() + wait)


def iso(at):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + ".%03dZ" % (at % 1 * 1000)


# ------------------------------------------------------------------ the evidence, at the recipient's machine


def place(e, session):
    """The recipient's place in the message's `to`; None where the event has no fate to tell: no message of another
    session's to this one, or one for whoever is live."""
    if e.get("kind") != "say" or e.get("wake") or "copy" in e or S.reply_event(e) or not S.writer_session(e["writer"]) \
            or not isinstance(e.get("to"), list):
        return None
    source = S.recipient(e, session)
    return next((i for i, r in enumerate(e["to"]) if isinstance(r, dict) and r.get("session") == source), None)


def of_outcome(outcome, admitted=False, written=False):
    """(step, why) of what a delivery made of a message (sminos.push_event's words and their kin); None where that
    proves nothing, or may not be told. `admitted`, `written`: what its receipt says, where it has one."""
    if admitted:
        return "entered", ""
    if outcome in ("sent", "woken"):
        return "handed", ""
    if outcome in ("sent?", "woken?"):
        return "unknown", ""
    if outcome == S.HOLDER_AWAITING:
        return ("handed" if written else "there"), ""
    if outcome == "recorded":
        return "undelivered", "ended"
    if outcome == "refused-read-only":
        return "undelivered", "read-only"
    if outcome.startswith("failed"):
        return "undelivered", "failed"
    why = S.hold_why(outcome)
    if why:
        return ("held" if why in S.HOLD_WORDS and why != "lane" else "there"), ""
    if outcome.startswith("held:") and S.sibling_module("sminos_arrival").CUT_OFF not in outcome \
            and not outcome.startswith("held:reach"):
        return "there", ""
    return None


def note(project, session, e, step, why="", at=None):
    """What is known now of a message to a session of this machine."""
    _keep(project, session, [(e["writer"], e["seq"], place(e, session), step, why, at, S.position(e))])


def note_at(project, session, writer, seq, n, step, why="", at=None):
    """note, for one whose event is not at hand: `n` its place."""
    _keep(project, session, [(writer, seq, n, step, why, at, writer)])


def _keep(project, session, notes):
    """Never in a delivery's way: what cannot be kept is a line in daemon.log, and reads as not known."""
    def new(m):
        return [x for x in notes if x[2] is not None and (was := m.get("%s %d" % x[:2]) or {}).get("step") != "entered"
                and (was.get("step"), was.get("why", "")) != x[3:5]]
    try:
        path = _rel(project, session)
        if not new(_load(path)):
            return
        with _locked(path):
            m, now = _load(path), time.time()
            for writer, seq, n, step, why, at, slot in new(m):
                key = "%s %d" % (writer, seq)
                m[key] = dict(m.get(key) or {}, step=step, why=why, n=n, at=at or iso(now), t=now,
                              **({"slot": slot} if slot != writer else {}))
            lost = {k: v for k, v in m.items() if v["step"] == "undelivered"}
            m = {k: v for k, v in m.items() if k not in lost and now - v.get("t", 0) < KEPT}
            for kept, most in ((m, MOST), (lost, GIVEN_UP)):
                for k in sorted(kept, key=lambda k: kept[k]["t"])[:-most]:
                    del kept[k]
            m.update(lost)
            _write(path, m)
        S.poked(path)   # the uplink tells the sender's machine
    except Exception as err:  # noqa: BLE001
        S.daemon_log("fate: what became of %d messages for %s could not be noted: %r" % (len(notes), session, err))


def note_outcome(project, session, e, outcome, owing=None):
    """note, of what a delivery made of the message (of_outcome); `outcome` a word or a function giving it. Before the
    settlement: what is `undelivered` is told only once it is settled (publish)."""
    if place(e, session) is None:
        return
    hd, of = S.holder_module(), (project.id, session, e, *([] if owing is None else [owing.thread]))
    try:
        word, at = outcome() if callable(outcome) else outcome, None
        admitted = word in ("sent", "woken") and hd.admitted(*of)
        if admitted:
            at = hd.admitted_at(*of)
        if word == S.HOLDER_AWAITING and hd.unsure(*of):
            word = "sent?"
        got = of_outcome(word, admitted, word == S.HOLDER_AWAITING and hd.written(*of))
    except Exception as err:  # noqa: BLE001
        S.daemon_log("fate: %s for %s could not be told: %r" % (S.event_ref(e), session, err))
        return
    if got is not None:
        note(project, session, e, *got, at=at)


def note_behind(project, session, queue, outcome):
    """What the same writer wrote after a message that is still owed waits behind it."""
    got = of_outcome(outcome)
    if queue and got is not None:
        step = "held" if got[0] == "held" else "there"
        _keep(project, session, [(e["writer"], e["seq"], place(e, session), step, "", None, S.position(e))
                                 for e in queue[:MOST]])


def noted(project, session, writer, seq):
    """The evidence kept of one message: {"step", "why", "at", …}, or None."""
    return _load(_rel(project, session)).get("%s %d" % (writer, seq))


def given_up(project, session):
    """{(writer, seq)} given up on: nothing owes one again, a move of the session included."""
    return {(k.rpartition(" ")[0], int(k.rpartition(" ")[2])) for k, x in _load(_rel(project, session)).items()
            if x["step"] == "undelivered"}


# ------------------------------------------------------------------ telling the sender's machine


def _settled(project, session, writer, seq, x):
    """Whether the delivery of an entry's message is settled: until then what is `undelivered` may be tried again."""
    return seq <= S._delivery(S.delivered_load(project, session), x.get("slot") or writer)["settled"]


def due_at(x):
    """When an entry's step is told, None where it was."""
    return None if x.get("said") == [x["step"], x.get("why", "")] else x["t"] + (SOON if x["step"] in ENDS else LATER)


_NEXT = {}   # a ledger's path → (its stat key as last looked at, when the next of it is due, None for never)


def publish(project, now=None):
    """(when the next is due, None for none; the senders of this machine whose message did not arrive), once what
    stood long enough is told in the project's log. The uplink's alone, while it holds the project open, so a machine
    with no link writes nothing meanwhile and then its last word."""
    now, nexts, local = time.time() if now is None else now, [], set()
    if S.is_channel_id(project.id):
        return None, local
    for path in glob.glob(os.path.join(glob.escape(project.home), "fates", "*.json")):
        try:
            st = os.stat(path)
        except OSError:
            continue
        key = st.st_ino, st.st_size, st.st_mtime_ns
        held = _NEXT.get(path)
        if held is None or held[0] != key or held[1] is not None and held[1] <= now:
            due, mine = _publish(project, path, now)
            local |= mine
            held = _NEXT[path] = (key, due)
        if held[1] is not None:
            nexts.append(held[1])
    return min(nexts) if nexts else None, local


def _publish(project, path, now):
    session, m = os.path.basename(path)[:-5], _load(path)
    outside, au = S.sibling_module("sminos_policy").outside_origin, S.audience_module()
    told, groups, nexts, local = {}, {}, [], set()
    due = {key: at for key, x in m.items() if (at := due_at(x)) is not None}
    if any(at <= now for at in due.values()):   # the arrivals since go along: one report for a run of messages
        due.update({key: now for key in due if m[key]["step"] == "entered"})
    for key, at in due.items():
        x = m[key]
        writer, _, seq = key.rpartition(" ")
        sender, seq = S.writer_session(writer), int(seq)
        if at <= now and x["step"] == "undelivered" and not _settled(project, session, writer, seq, x):
            at = now + LATER   # noted, and its settlement not made yet
        if at > now:
            nexts.append(at)
        elif au.is_local(sender) or not outside({"writer": writer}):
            told[key] = [x["step"], x.get("why", "")]   # it reads the evidence itself
            if x["step"] == "undelivered":
                local.add(sender)
        else:
            groups.setdefault((sender, writer if S.is_stream(writer) else ""), []).append((key, writer, seq, x))
    for (sender, stream), owed in sorted(groups.items()):
        try:
            if _tell(project, session, sender, stream, owed):
                told.update({key: [x["step"], x.get("why", "")] for key, _, _, x in owed})
            else:
                nexts.append(now + LATER)
        except (OSError, S.LogWriteFailed) as err:
            nexts.append(now + LATER)
            S.daemon_log("fate: %s could not be told what became of its messages: %r" % (sender[:8], err))
    if told:
        try:
            with _locked(path):
                m = _load(path)
                for key, said in told.items():
                    if key in m:
                        m[key]["said"] = said
                _write(path, m)
        except S.LockBusy:
            nexts.append(now)   # told once more: a reader takes the last of one step as the first
    return min(nexts) if nexts else None, local


def _tell(project, session, sender, stream, owed):
    """One event for what became of a sender's messages. False where it cannot be told yet; True once told, or where
    it may not be: the session could not write to the sender now, or the messages had an audience and the report's
    would be another."""
    au = S.audience_module()
    if not au.is_local(session):
        return True   # its record is gone: whose it may be shown to is not known any more
    try:
        [(writer, audience, _, _)] = S.streams_for(project, session, [{"session": sender, "alias": sender[:8]}])
    except au.Unreachable:
        return True
    except au.StreamUnknown:
        return False
    if stream and S.stream_of(stream)[1] != S.stream_of(writer)[1]:
        return True
    S.keep_stream(project, writer, audience)
    of = [dict({"writer": w, "seq": seq, "n": x["n"], "step": x["step"], "at": x["at"]},
               **({"why": x["why"]} if x.get("why") in WHYS else {})) for _, w, seq, x in owed]
    for i in range(0, len(of), 50):
        S.log_append(project, writer, "fate", session=sender, of=of[i:i + 50])
    return True


# ------------------------------------------------------------------ what the sender's machine knows


def _own(home, session):
    """The events of a session's own writers in one project's log, by time: only its own files are read."""
    out = []
    for path in glob.glob(os.path.join(glob.escape(home), "log", "*.%s*.jsonl" % session)):
        out += [e for e in S._log_file_events(path) if S.writer_session(e["writer"]) == session]
    return sorted(out, key=lambda e: (e["ts"], e["seq"]))


class Recipient:
    """One recipient as its own events in a project's log show it, and each session that continues it, in turn
    (`parts`). Each speaks for itself: what one of them said is read by its own reach and its own signers."""

    def __init__(self, project, session):
        self.session, self.local, self.parts = session, S.audience_module().is_local(session), []
        while session and all(session != p.session for p in self.parts) and len(self.parts) < 20:
            part = _Part(project, session)
            self.parts.append(part)
            to = next((e.get("to") for e in reversed(part.events)
                       if e["kind"] == "retired" and e.get("reason") == "continued"), "")
            session = to if isinstance(to, str) and S.UUID_RE.fullmatch(to) else ""

    def spoken(self, project, reader):
        """Those whose word may be told to `reader` now; none where the one the message went to is not among them."""
        got = [p for p in self.parts if tellable(project, reader, p)]
        return got if got and got[0] is self.parts[0] else []


class _Part:
    def __init__(self, project, session):
        self.session, self.events = session, _own(project.home, session)
        snapshots = [e for e in self.events if e["kind"] in ("joined", "state", "moved")]
        self.signers = {_signer(e) for e in snapshots} - {None}
        self.machine = next((str(e.get("machine") or e["writer"].partition("/")[0]) for e in reversed(snapshots)
                             if e["kind"] == "joined"), "")
        self.present = any(e["kind"] == "joined" for e in self.events)
        rev = lambda kinds: max([e.get("policyRev") for e in self.events  # noqa: E731
                                 if e["kind"] in kinds and type(e.get("policyRev")) is int] or [0])
        self.unlisted = not S.audience_module().is_local(session) and rev(("unlisted",)) > rev(("joined", "state"))

    def said(self, *kinds):
        """Its own events of these kinds, by a machine whose word of it the hub took."""
        return [e for e in self.events if e["kind"] in kinds and _signer(e) in self.signers]

    def why_held(self):
        """Why it is held, as its machine publishes it now, or "": sminos.HOLD_WORDS' code."""
        last = next((e for e in reversed(self.events) if e["kind"] == "state"), None) or {}
        why = last.get("why") if last.get("wake") == "held" else ""
        return why if why in S.HOLD_WORDS else ""


def _signer(e):
    """Who an event is by, for one that says something of a session: the machine that signed it, or where nothing
    signs (a git mirror's log), the machine its writer names."""
    signer = (e.get("verified") or {}).get("signer") if isinstance(e.get("verified"), dict) else None
    if isinstance(signer, dict):
        return ("ref", signer["ref"]) if signer.get("kind") == "machine" and isinstance(signer.get("ref"), str) else None
    return "name", e["writer"].partition("/")[0]


def _reports(parts, writer, seq, n):
    """(what the recipient's side said of one message, by which part of it), oldest first."""
    for p in parts:
        for e in p.said("fate"):
            for x in e["of"] if isinstance(e.get("of"), list) else ():
                if isinstance(x, dict) and (x.get("writer"), x.get("seq"), x.get("n")) == (writer, seq, n) \
                        and x.get("step") in ("unknown", "there", "held", "handed", "entered", "undelivered"):
                    yield dict(x, at=x["at"] if isinstance(x.get("at"), str) else e["ts"]), p


def _answer(parts, sender, after):
    """(when, by which ref) the recipient's side first wrote to the sender after `after`, or None. One whose sender is
    of another project stands in that project's log, and here as its copy (sminos.record_copy)."""
    for p in parts:
        for e in p.said("say"):
            to = next((t for t in e.get("to") if isinstance(t, dict) and t.get("session") == sender), None) \
                if e["ts"] > after and isinstance(e.get("to"), list) else None
            if to is None:
                continue
            of = e.get("copy")
            for ref in [of] if isinstance(of, str) else of if isinstance(of, list) else ():
                pid, _, at = str(ref).partition(":")
                writer, _, seq = at.rpartition(":")
                if pid == to.get("project") and seq.isdigit():
                    return e["ts"], S.event_ref({"writer": writer, "seq": int(seq)})
            return e["ts"], S.event_ref(e)
    return None


def tellable(project, reader, r):
    """Whether what a session of the recipient's side said may be told to `reader` now: it could write to it
    (sminos_audience.stream_for, the choice each message goes by), and sees it."""
    if not r.present or r.unlisted:
        return False
    try:
        S.streams_for(project, reader, [{"session": r.session, "alias": ""}])
        return True
    except (S.audience_module().Unreachable, S.audience_module().StreamUnknown):
        return False


def _one_owner(reader, r):
    """Whether both sessions are one owner's: who may read why the other one is held. Where nothing decides reach the
    log is one person's."""
    return not S.audience_module().reach_capable() or S.owners_meet(reader, r.session)


class Hub:
    """What the hub said it holds of this machine's writers in a project (its last `have`), and what it withheld. An
    event the hub brought here was written elsewhere, and left there (the sender moved since)."""

    def __init__(self, project):
        try:
            d = S.json_at(os.path.join(project.home, S.UPLINK_STATE))
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        have = d.get("archive_have") if isinstance(d.get("archive_have"), dict) else {}
        self.have = have.get("have") if isinstance(have.get("have"), dict) else {}
        part = lambda k: d[k] if isinstance(d.get(k), dict) else {}  # noqa: E731
        self.withheld, self.voided, self.dead = part("withheld"), part("voided"), part("dead")
        try:
            taken = S.json_at(os.path.join(project.home, "uplink-taken.json"))
        except (OSError, ValueError):
            taken = {}
        conflicts = taken.get("conflicts") if isinstance(taken, dict) else None
        self.conflicts = conflicts if isinstance(conflicts, dict) else {}

    def step(self, e):
        w, n = e["writer"], e["seq"]
        dead = self.dead.get(w)
        # Withheld by the hub; or refused for its audience, a void standing in its place there (HubLog.revive).
        if n in (self.withheld.get(w) or ()) or n in (self.voided.get(w) or ()) \
                or isinstance(dead, dict) and n in (dead.get("at") or ()):
            return {"step": "undelivered", "why": "not-reachable", "at": e["ts"]}
        held, bad = self.have.get(w), self.conflicts.get(w)
        took = type(held) is int and held >= n and not (type(bad) is int and n >= bad)   # another event stands there
        return {"step": "left" if took or "verified" in e else "kept", "at": e["ts"]}


def _latest(project, parts, e):
    """(what this machine kept of a message for a session of its own, by which part of it): that it entered one
    conversation stands, else the last thing that happened."""
    got, by = None, None
    for p in parts:
        x = noted(project, p.session, e["writer"], e["seq"])
        if x is None or got is not None and (got["step"] == "entered" or x["step"] != "entered" and x["t"] < got["t"]):
            continue
        if x["step"] == "undelivered" and not _settled(project, p.session, e["writer"], e["seq"], x):
            x = dict(x, step="there", why="")
        got, by = x, p
    return got, by


def fate(project, e, n, r, hub, now, reader):
    """What is known of one message for one recipient, as `reader` may be told it: {"step", "why"?, "at"?, "ref"?,
    "machine"?}, `ref` the answer's. The machine is named only beside what it said: with the rest it would tell a session that was closed
    from one that is gone."""
    base = {"step": "there", "at": e["ts"]} if r.local else hub.step(e)
    if base["step"] == "undelivered":
        return base
    sender = S.writer_session(e["writer"])
    parts, got, by = r.spoken(project, reader), None, None
    if r.local:
        got, by = _latest(project, parts, e)
        if not parts:
            base = {"step": "kept", "at": e["ts"]}
    else:
        for x, p in _reports(parts, e["writer"], e["seq"], n):
            if got is None or got["step"] != "entered":
                got, by = x, p
    if not got:
        old = now - (S._ts_epoch(e["ts"]) or now) > KEPT
        return {"step": "unknown", "at": e["ts"]} if old else base
    out = {"step": got["step"], "at": got["at"], "machine": by.machine}
    if got.get("why") in WHYS:
        out["why"] = got["why"]
    if out["step"] == "held" and _one_owner(reader, parts[-1]) and parts[-1].why_held():
        out["why"] = parts[-1].why_held()
    if out["step"] == "entered":
        answer = _answer(parts, sender, out["at"])
        if answer is not None:
            out.update(step="answered", at=answer[0], ref=answer[1])
    return out


def fates(session, projects=None, since=0.0, ref="", remote=False, reader=""):
    """What became of the session's messages, oldest first: [{"id", "project", "ref", "at", "text", "from_agent",
    "to": [{"n", "session", "alias", "agent"?, "local", "chain", …fate}]}]. `projects`: those logs alone, else every one here.
    `ref`: those it names alone. `remote`: only those with a recipient on another machine. `reader`: who is to be told,
    where that is not the session (one that continues it): by its reach and its owner."""
    now, out, seen = time.time(), [], {}
    for p in S.known_logs() if projects is None else projects:
        hub = None
        for e in _own(p.home, session):
            to = e.get("to")
            if e["kind"] != "say" or e.get("wake") or "copy" in e or not isinstance(to, list) \
                    or (S._ts_epoch(e["ts"]) or 0) < since or ref and S.event_ref(e) != ref:
                continue
            hub = hub or Hub(p)
            rows = []
            for n, t in enumerate(to):
                sid = t.get("session") if isinstance(t, dict) else None
                if not isinstance(sid, str) or not S.UUID_RE.fullmatch(sid) or sid == session:
                    continue
                r = seen.get((p.id, sid)) or seen.setdefault((p.id, sid), Recipient(p, sid))
                rows.append(dict({"n": n, "session": sid, "alias": str(t.get("alias") or sid[:8]), "local": r.local,
                                  "chain": [p.session for p in r.parts]},
                                 **({"agent": t["agent"]} if isinstance(t.get("agent"), str) else {}),
                                 **fate(p, e, n, r, hub, now, reader or session)))
            if rows and not (remote and all(x["local"] for x in rows)):
                out.append({"id": "%s/%s:%d" % (p.id, e["writer"], e["seq"]), "project": p.name, "ref": S.event_ref(e),
                            "at": e["ts"], "text": str(e.get("text") or ""), "from_agent": S.from_agent_of(e) or "",
                            "to": rows})
    return sorted(out, key=lambda m: m["at"])


# ------------------------------------------------------------------ the listing, and what is told unasked


def home():
    return os.path.join(S.root(), "fates")


def listing_path(session):
    return os.path.join(home(), S.reader_key(session) + ".json")


def listing(session):
    """The messages its listing holds."""
    try:
        d = S.json_at(listing_path(session))
    except (OSError, ValueError):
        return []
    ms = d.get("messages") if isinstance(d, dict) and d.get("v") == V else None
    return [m for m in ms if isinstance(m, dict) and isinstance(m.get("id"), str) and isinstance(m.get("to"), list)] \
        if isinstance(ms, list) else []


def refresh(project, session):
    """The session's listing brought up to what is known now of its messages in one log, those to other machines.
    Its messages in that log, the ones within this machine too."""
    since = time.time() - KEPT
    got = fates(session, [project], since=since)
    was = listing(session)
    shown = [dict({k: m[k] for k in ("id", "project", "ref", "at")},
                  to=[{k: r[k] for k in ("n", "session", "alias", "agent", "machine", "step", "why", "at") if k in r}
                      for r in m["to"] if not r["local"]]) for m in got]
    new = sorted([m for m in was if not m["id"].startswith(project.id + "/") and (S._ts_epoch(m.get("at")) or 0) > since]
                 + [m for m in shown if m["to"]], key=lambda m: m["at"])[-LISTED:]
    if new != was:
        path = listing_path(session)
        if new:
            os.makedirs(home(), mode=0o700, exist_ok=True)
            S.write_json(path, {"v": V, "session": session, "messages": new})
        else:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path)
    return got


def listed():
    """The sessions with a listing."""
    try:
        return [n[:-5] for n in os.listdir(home()) if n.endswith(".json")]
    except OSError:
        return []


def _told_path(session):
    return os.path.join(home(), "told", S.reader_key(session) + ".json")


def _name(m, r):
    return "%s#%d" % (m["id"], r["n"])


def told(session):
    return {k: v.get("step") for k, v in _told(_told_path(session)).items()}


def _told(path):
    try:
        d = S.json_at(path)
    except (OSError, ValueError):
        return {}
    m = d.get("told") if isinstance(d, dict) else None
    return {k: v for k, v in m.items() if isinstance(v, dict)} if isinstance(m, dict) else {}


def tell(session, names):
    """That the session was told these ({name: step})."""
    path, now = _told_path(session), time.time()
    with _locked(path):
        m = {k: v for k, v in _told(path).items() if now - v.get("t", 0) < KEPT + 86400.0}
        m.update({k: {"step": step, "t": now} for k, step in names.items()})
        S.write_json(path, {"v": V, "told": m})


def began():
    """When this machine began to keep fates, 0.0 before that: a refusal from before it was told by the copy that ran
    then."""
    try:
        with open(os.path.join(home(), ".since")) as f:
            return float(f.read())
    except (OSError, ValueError):
        return 0.0


def owed(session, messages, since=None):
    """What the session is to be told unasked: [(message, recipient)] of what did not arrive, or is held, and was not
    told yet (`say` tells of a hold it knows of). A refusal by the hub of a message from before `since` (began) was
    told already."""
    said, since = told(session), began() if since is None else since
    return [(m, r) for m in messages for r in m["to"]
            if r["step"] in ("undelivered", "held") and said.get(_name(m, r)) != r["step"]
            and not (r.get("why") == "not-reachable" and (S._ts_epoch(m["at"]) or 0) < since)]


# ------------------------------------------------------------------ the words


WHY_WORDS = {
    "read-only": "%s takes nothing from another machine",
    "ended": "its session ended first",
    "lost": "it was given to the session several times and never taken in",
    "failed": "it could not be handed over",
    "not-reachable": "no session you can reach there goes by that name",
}


def _clock(at):
    t = S._ts_epoch(at or "")
    if not t:
        return ""
    then, now = time.localtime(t), time.localtime()
    return time.strftime("%H:%M" if then[:3] == now[:3] else "%m-%d %H:%M", then)


def why_words(r):
    words = WHY_WORDS.get(r.get("why") or "") or S.HOLD_WORDS.get(r.get("why") or "") or ""
    return words % (r.get("machine") or "its machine") if "%s" in words else words


AGAIN = "Sent again it may arrive twice"
ENDED = "If the session runs again, send it again: nothing else will"


def step_words(r):
    """What is known of a message for one recipient, and what the sender can do."""
    at, where, step = _clock(r.get("at")), r.get("machine") or "its machine", r["step"]
    if step == "kept":
        return "written here %s; nothing says yet that it left this machine. It goes by itself; do not send it again" % at
    if step == "left":
        return "left this machine; nothing is known since. %s" % AGAIN
    if step == "there":
        return "on %s since %s, not handed over yet; that machine hands it over by itself" % (where, at)
    if step == "held":
        why = why_words(r)
        return "held on %s since %s%s. It is handed over once the session runs again; sent again it arrives twice" % (
            where, at, ": %s" % why if why else "")
    if step == "handed":
        return "given to the session %s, not seen in its conversation yet: it reads messages between its steps" % at
    if step == "entered":
        return "in its conversation since %s, not answered" % at
    if step == "answered":
        return "it wrote to you at %s (%s), with your message in its conversation" % (at, r.get("ref"))
    if step == "undelivered":
        return "not delivered: %s. %s" % (why_words(r) or "it was given up", ENDED if r.get("why") == "ended"
                                          else "Nothing tries again")
    return "not known. %s" % AGAIN


def label(r):
    return "%s%s%s" % (r["alias"], ".%s" % r["agent"] if r.get("agent") else "",
                       " on %s" % r["machine"] if r.get("machine") and not r.get("local") else "")


def notice_words(m, r, to):
    """The unasked line of one message for the recipients `to`, with no bracket around it."""
    whose = "your subagent %s's message" % m["from_agent"] if m["from_agent"] else "your message"
    if r["step"] == "held":
        why = why_words(r)
        return "%s %s/%s to %s is held%s; it is handed over once the session runs again" % (
            whose, m["project"], m["ref"], to, ": %s" % why if why else "")
    return "%s %s/%s to %s was not delivered: %s%s" % (
        whose, m["project"], m["ref"], to, why_words(r) or "it was given up",
        ". %s" % ENDED if r.get("why") == "ended" else "")


def told_now(project, e, session, step):
    """That the sender was told, as it sent the message, that it did not arrive or is held (`step`)."""
    n, sender = place(e, session), S.writer_session(e["writer"])
    if n is not None and step in ("undelivered", "held") and S.UUID_RE.fullmatch(sender):
        with contextlib.suppress(OSError, S.LockBusy):
            tell(sender, {"%s/%s:%d#%d" % (project.id, e["writer"], e["seq"], n): step})


def names(pairs):
    """What `tell` keeps of them once they were said."""
    return {_name(m, r): r["step"] for m, r in pairs}


def _lines(pairs, most):
    """A line for each message and what became of it, the recipients it became of together."""
    said = {}
    for m, r in pairs:
        said.setdefault((m["id"], r["step"], why_words(r)), (m, r, []))[2].append(label(r))
    out = [notice_words(m, r, ", ".join(to)) for m, r, to in said.values()]
    return out[:most] + (["%d more: `sminos fate` lists them" % (len(out) - most)] if len(out) > most else [])


def notice(pairs):
    """The frame of what is owed to one session."""
    return "[sminos: %s]" % "\n".join(_lines(pairs, NOTICED))


def start_lines(session):
    """(what the session is told at its start of messages that did not arrive while nothing could tell it, the names
    to `tell` once it was said). Its listing says whether there is any, so that most starts read nothing more; what
    is said is read afresh, since who may be told of whom may be another by now. A hold is the uplink's to tell."""
    since = time.time() - KEPT

    def lost(messages):
        return [(m, r) for m, r in owed(session, messages) if r["step"] == "undelivered"]
    shown = {m["id"] for m, _ in lost([dict(m, from_agent="") for m in listing(session)
                                       if (S._ts_epoch(m.get("at")) or 0) > since])}
    projects = [p for p in map(S.known_project, sorted({i.partition("/")[0] for i in shown})) if p is not None]
    late = lost([m for m in fates(session, projects, since=since) if m["id"] in shown]) if projects else []
    if not late:
        return "", {}
    return "sminos: of what this session sent before:\n" + "\n".join(
        "- " + line for line in _lines(late[::-1], AT_START)), names(late)


def hint(refs):
    """The line under a call's recipients, `refs` the messages it wrote to other machines as `<project>/<ref>`."""
    return "note: `sminos fate %s` says what became of it; you are told if it is known not to have arrived" % refs[0] \
        if len(refs) == 1 else "note: `sminos fate <ref>` says what became of each (%s); you are told if one is known " \
        "not to have arrived" % ", ".join(refs[:6])


REF_RE = re.compile(r"(?:(?P<project>[^\s/][^/\n]*)/)?(?P<ref>[^\s:/]+:[1-9][0-9]*)")


def cmd_fate(a):
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not S.UUID_RE.fullmatch(session):
        S.die("fate: whose messages? It answers the session it runs in")
    m = REF_RE.fullmatch((a.ref or "").strip().lstrip("@")) if a.ref else None
    if a.ref and m is None:
        S.die("fate: %r is no message ref (`<project>/<writer>:<seq>`, as the tool that sent it named it)" % a.ref)
    since, today = 0.0 if m else time.time() - KEPT, time.time() - 86400.0
    named = m.group("project") if m else ""
    got = fates(session, [p for p in S.known_logs() if named in (p.name, p.id)] if named else None, since=since,
                ref=m.group("ref") if m else "")
    if not m:
        # What did not arrive as far back as it is known, since a notice may name only the first of them.
        got = [x for x in got if any(r["step"] in ("undelivered", "held") or r["step"] not in ("entered", "answered")
                                     and (S._ts_epoch(x["at"]) or 0) > today for r in x["to"])]
    if a.json:
        print(json.dumps({"v": V, "session": session, "messages": [
            dict({k: x[k] for k in ("id", "project", "ref", "at")},
                 to=[{k: v for k, v in r.items() if k not in ("local", "chain")} for r in x["to"]]) for x in got]},
            ensure_ascii=False))
        return
    if not got:
        if m:
            S.die("fate: no message of yours goes by %s" % a.ref, S.EXIT_UNKNOWN)
        print("no message of yours of the last day is on its way: each entered its conversation, or you sent none")
        return
    for x in got:
        print("%s/%s, %s: %s" % (x["project"], x["ref"], _clock(x["at"]), json.dumps(
            " ".join(x["text"].split())[:60], ensure_ascii=False)))
        for r in x["to"]:
            print("  %s: %s" % (label(r), step_words(r)))
    with contextlib.suppress(OSError, S.LockBusy):
        tell(session, names([(x, r) for x in got for r in x["to"] if r["step"] in ("undelivered", "held")]))
    sys.stdout.flush()


# ------------------------------------------------------------------ the uplink's


class Book:
    """What the uplink does about fates, on its own thread, a project's turn at a time: tells the senders' machines
    (publish), and keeps the listings and the notices of this machine's own senders as the log, the hub's answers and
    the sessions' audiences move. Nothing of it runs while none of those does. `ask(project id)` asks the hub what it
    holds, which it says of itself only as a stream opens."""

    def __init__(self, uplink_log, ask=lambda pid: None):
        self.log, self.ask = uplink_log, ask
        self.asks = {}     # project id → [when the hub is asked next (monotonic), the s until the one after]
        self.due = {}      # (project id, sender) → when its listing is looked at again (monotonic)
        self.of = {}       # recipient → {(project id, sender)} of what may still move
        self.kept = set()  # (project id, sender) with a message the hub has not said it holds
        self.met = set()   # projects looked over since this process began
        self.next = {}     # project id → when its turn is next due (monotonic): the uplink's wait
        self.swept = self.seen = 0.0
        try:   # when nothing was left to look at: what was written since is looked at as each project is met
            self.last = os.stat(os.path.join(home(), ".seen")).st_mtime - 60.0
        except OSError:
            self.last = time.time() - KEPT

    def stir(self, pid, session, after=1.0):
        if S.audience_module().is_local(session):
            at = time.monotonic() + after
            self.due[pid, session] = min(self.due.get((pid, session), at), at)
            self.next[pid] = min(self.next.get(pid, at), at)

    def heard(self, project, events):
        """Events that came to the project's log, or went up from it."""
        for e in events:
            writer, kind = S.writer_session(e.get("writer")), e.get("kind")
            if kind == "fate":
                self.stir(project.id, str(e.get("session") or ""))
            elif kind == "say" and isinstance(e.get("to"), list) or kind == "moved":
                self.stir(project.id, writer)   # one that moved here has its listing made here
            if kind in ("say", "joined", "retired", "moved", "unlisted") or kind == "state" and "wake" in e:
                for key in [k for k in self.of.get(writer, ()) if k[0] == project.id]:
                    self.stir(*key)

    def answered(self, pid):
        """The hub said what it holds."""
        for key in [k for k in self.kept if k[0] == pid]:
            self.stir(*key)

    def ripe(self, opened):
        """The open projects whose turn is due, each said once: its turn, or whatever holds that back, sets the next."""
        mono = time.monotonic()
        got = {pid for pid, at in self.next.items() if at <= mono and pid in opened}
        for pid in got:
            del self.next[pid]
        return got

    def moved(self, session):
        """The session's audience, or who it is shared with, is another now."""
        for r, keys in self.of.items():
            for key in keys:
                if session in (r, key[1]):
                    self.stir(*key)

    def meet(self, project):
        """A project open for the first time in this process: what may have moved while none looked. The listings that
        name a machine (what it said may be another's to read by now), are not at their end or whose recipients wrote
        since the last look (`.seen`), and the senders that did."""
        self.met.add(project.id)
        os.makedirs(home(), mode=0o700, exist_ok=True)
        since = os.path.join(home(), ".since")
        if not os.path.exists(since):
            with open(since, "w") as f:
                f.write(repr(time.time()))
        wrote = set()
        with contextlib.suppress(OSError), os.scandir(os.path.join(project.home, "log")) as found:
            for f in found:
                sid = UUID_IN.search(f.name)
                with contextlib.suppress(OSError):
                    if sid and f.stat().st_mtime > self.last:
                        wrote.add(sid.group(1))
        for session in {s for s in wrote if S.audience_module().is_local(s)} | set(listed()):
            mine = [m for m in listing(session) if m["id"].startswith(project.id + "/")]
            self._index(project, session, mine)
            if session in wrote or any(r.get("machine") or r.get("step") != "undelivered" or r.get("session") in wrote
                                       for m in mine for r in m["to"]):
                self.stir(project.id, session, 0.0)

    def _index(self, project, session, messages):
        key = project.id, session
        for r in {s for m in messages for r in m["to"] for s in r.get("chain") or [r.get("session")]}:
            self.of.setdefault(r, set()).add(key)
        (self.kept.add if any(r.get("step") == "kept" for m in messages for r in m["to"]) else self.kept.discard)(key)

    def turn(self, hl, telling=True):
        """One project's: `hl` its HubLog. `telling` False: nothing of it may go up now."""
        project, mono = hl.project, time.monotonic()
        nexts = []
        try:
            if project.id not in self.met:
                self.meet(project)
            while hl.refused_now:
                self.stir(project.id, S.writer_session(hl.refused_now.pop()), 0.0)
            if telling:
                at, local = publish(project)
                nexts += [mono + max(0.0, at - time.time())] if at is not None else []
                for session in local:
                    self.stir(project.id, session, 0.0)
            ready = sorted((at, k) for k, at in self.due.items() if k[0] == project.id and at <= time.monotonic())
            for _, key in ready[:AT_ONCE]:
                got = refresh(project, key[1])
                self._index(project, key[1], [dict(m, to=[r for r in m["to"] if not r["local"]]) for m in got])
                if not S.is_channel_id(project.id):   # a channel's refusals are its sending thread's (show_notices)
                    hl.owe_notices(key[1], owed(key[1], got))
                del self.due[key]
            if telling and any(k[0] == project.id for k in self.kept):
                at, wait = self.asks.get(project.id) or (mono + ASK, ASK)
                if at <= mono:
                    self.ask(project.id)
                    wait = min(2 * wait, ASK_MOST)
                    at = mono + wait
                self.asks[project.id] = at, wait
                nexts.append(at)
            else:
                self.asks.pop(project.id, None)
            if not self.due and mono - self.seen > 60.0:
                self.seen = mono
                with open(os.path.join(home(), ".seen"), "w"):
                    pass
            if mono - self.swept > 86400.0 or not self.swept:
                self.swept = mono
                sweep()
        except Exception as err:  # noqa: BLE001 — a word about a message is in the way of none
            self.log("what became of messages in %s could not be looked at: %r" % (project.name, err))
            self.due.update({k: mono + 60.0 for k in self.due if k[0] == project.id})
            nexts.append(mono + 60.0)
        nexts += [at for k, at in self.due.items() if k[0] == project.id]
        self.next.pop(project.id, None)
        if nexts:
            self.next[project.id] = min(nexts)


UUID_IN = re.compile(r"\.([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})[^/]*\.jsonl$")   # a session's writer file
AT_ONCE = 8   # senders one turn looks at: the loop is the uplink's


def sweep():
    """What is past its keeping, gone."""
    since = time.time() - KEPT - 86400.0
    for path in glob.glob(os.path.join(glob.escape(home()), "*.json")) + glob.glob(
            os.path.join(glob.escape(home()), "told", "*")):
        with contextlib.suppress(OSError):
            if os.stat(path).st_mtime < since:
                os.unlink(path)
