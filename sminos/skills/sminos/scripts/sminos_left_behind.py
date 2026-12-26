"""The subagents a session leaves behind when it is moved to the background
(/bg, or ← in the terminal) or its process is restarted, behind the private
verb `sminos left-behind`: `notice` names them for the main agent, once, at
the session's next start; `link <agent id>` puts one within the session's reach when a message to it
found no transcript (MessageAgent, hooks/mods/tools.tsx).

The move starts a new process under a new session id, forked from the old
transcript, whose last word is a `continued-in` row naming the new one. The
engine carries the old session's subagents by a symlink to each transcript
(`<session>/subagents/agent-<id>.jsonl`, its `.meta.json` beside it): those
at work first, before the new session's SessionStart hooks run, and the
finished ones after, for minutes in a session of hundreds (measured on
2.1.358). It leaves out one it cannot vouch for, says so for a direct child
by the end of its id alone, and says nothing of a finished agent's child. A
message to an agent with no link fails: no transcript found.

A process restarted under the same id (`claude respawn`, a resume) leaves the
transcripts where they are, so a message alone brings a subagent back. The
engine starts those of the main loop again, or reports them, going by the
launches in the conversation it loads: it says nothing of one launched before
the last compaction (`Before.in_sight`), whether or not it was sent a message
or brought back since, and nothing of one whose parent had ended its turn to
wait for it (measured on 2.1.358, `claude respawn`). So after a restart the
notice names those alone: at work, and out of the engine's sight, under a
parent that was not at work, or under one so named (`cut_off`).

What a subagent at work is, read as of the move (`at_work`): its meta is not
`finished` (the engine writes that at each turn's end, a turn that waits on
a child or a background command included; of an agent revived since, the
transcript decides) and neither a person nor the loop that started it
stopped it; its last conversation row leaves the turn open, or is the
interruption the move itself made; that row is of the process that was
moved, since a session closed and opened again ran none of its subagents on;
and it is under a day old.

A link is made only for an agent that runs nowhere (`busy`): the session's
own engine has just said it has no transcript, the process moved from runs
none once the conversation left it, and any other running session that
reaches the same transcript must show it at rest, and not have linked it just
now. The link is made first and that asked again, so of two sessions moved
from one, each asked for the same subagent at once, at most one keeps its
link. sminos writes nothing in the old session's folder (the subagent brought
back writes on in its own transcript, as every one the engine carries does),
and a file the engine put meanwhile stays.
"""
import contextlib
import json
import os
import re
import shutil
import sys
import time

import sminos as S
import sminos_subagents as A

AGENT_ID = re.compile(r"a[0-9a-f]{16}")
INTERRUPTED = "[Request interrupted by user"
# An interruption or a process's end this close before the move is the move's own: the engine wrote them 0 to 24 s
# before the `continued-in` row.
MOVE_SECONDS = 60
SILENT_SECONDS = 86400   # an open turn with no row for this long is taken for one that was abandoned
TAIL = 1 << 20           # how far from a transcript's end the notice looks for the move, which was a moment ago
STOP_SECONDS = 120       # a stopped subagent writes its interruption at most this long after the TaskStop (76 s seen)
CLAIM_SECONDS = 300      # another session's link this new is a claim: its engine may be resuming the subagent now
RECENT = 86400           # the transcripts it looks in were written this lately
SETTLE_SECONDS = 4       # how long the notice waits for a link the engine may still be making
ENDED_PROCESS = b'{"type":"cost-state"'   # a row the engine writes as a process leaves the session, no time on it
SESSION_START = b'"hookEvent":"SessionStart"'
COMPACTED = re.compile(rb'"subtype":"compact_boundary"')
TOOL_USE = b'"type":"tool_use"'
ROW_ID = re.compile(rb'"uuid":"([^"]+)"')
EVERY = object()         # a conversation no compaction cut: each launch is in it


def _folder(transcript):
    return os.path.join(transcript[:-len(".jsonl")], "subagents")


def _file(folder, agent, kind=".jsonl"):
    return os.path.join(folder, "agent-%s%s" % (agent, kind))


def _projects(session):
    return os.path.join(S.session_config_dir(session), "projects")


def _transcripts(session):
    """(path, session id, mtime) of each session's transcript on this machine, one path a file."""
    seen = set()
    for folder in _dirs(_projects(session)):
        with contextlib.suppress(OSError), os.scandir(folder) as entries:
            for e in entries:
                name = e.name[:-len(".jsonl")] if e.name.endswith(".jsonl") else ""
                if S.UUID_RE.fullmatch(name):
                    with contextlib.suppress(OSError):
                        st = e.stat()
                        if (st.st_dev, st.st_ino) not in seen:
                            seen.add((st.st_dev, st.st_ino))
                            yield e.path, name, st.st_mtime


def _dirs(path):
    try:
        with os.scandir(path) as entries:
            return sorted(e.path for e in entries if e.is_dir())
    except OSError:
        return []


def _move(transcript, session):
    """When the session of `transcript` moved to `session`, by its last `continued-in` row naming it: (epoch, the
    row's offset), or None."""
    try:
        row = S.sibling_module("sminos_sheet").moved_to(transcript, to=session)
        if row is None:
            return None
        with open(transcript, "rb") as f:
            f.seek(row["at"])
            at = A._epoch((S._record(f.readline()) or {}).get("timestamp"))
    except OSError:
        return None
    return None if at is None else (at, row["at"])


def moved_from(session, transcript):
    """The transcript `session` was moved from a moment ago, or "": the one, of those written lately, that names it
    near its end; the session's own project folder first."""
    needle, now, own = b'"continuedInSessionId":"%s"' % session.encode(), time.time(), os.path.dirname(transcript)
    found = [(os.path.dirname(p) != own, -at, p) for p, sid, at in _transcripts(session)
             if sid != session and now - at < RECENT]
    for _, _, path in sorted(found):
        with contextlib.suppress(OSError), open(path, "rb") as f:
            f.seek(max(0, f.seek(0, os.SEEK_END) - TAIL))
            if needle in f.read() and _move(path, session):
                return path
    return ""


def _meta(folder, agent):
    try:
        with open(_file(folder, agent, ".meta.json"), "rb") as f:
            meta = json.loads(f.read())
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) else None


def _last_row(path, until=float("inf")):
    """(the last conversation row of a subagent's transcript written by `until`, its message, its time), or None."""
    mm = A._open_map(path)
    if mm is None:
        return None
    try:
        for row, _ in A._rows_back(mm):
            msg, at = A._message(row), A._epoch(row.get("timestamp"))
            if msg is not None and at is not None and at <= until:
                return row, msg, at
        return None
    finally:
        mm.close()


def _finished(meta):
    """Whether the engine's own word on the subagent is that its turn ended. Its `finished` can stand while a revived
    one runs, so for one ever revived it says nothing."""
    return meta.get("finished") is True and not meta.get("revivedAt")


def _interrupted(row, msg):
    content = msg.get("content")
    texts = [content] if isinstance(content, str) else \
        [b.get("text") for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    return row.get("type") == "user" and any(isinstance(t, str) and t.startswith(INTERRUPTED) for t in texts)


class Before:
    """What the loops' transcripts of a session say up to a move or a restart at `moved`, each read once for every
    subagent asked about: `offset` is where the main one's rows from before it end."""

    def __init__(self, transcript, moved, offset):
        self.transcript, self.moved, self.offset = transcript, moved, offset
        self._stops, self._processes, self._calls = {}, None, None

    def stopped(self, loop, agent, since):
        """Whether the loop whose transcript is `loop` stopped the subagent (TaskStop) after `since`."""
        stops = self._stops.setdefault(loop, A.LoopStops(loop)).reach(since).stops
        return any(at is not None and since <= at <= self.moved for at in stops.get(agent, ()))

    def in_sight(self, meta):
        """Whether the engine, as it loads the conversation, finds the main loop's launch of the subagent there: after
        the last compaction, or among the rows that one kept. One whose launch is not known counts as found."""
        call = meta.get("toolUseId")
        if not isinstance(call, str) or not call:
            return True
        if self._calls is None:
            self._calls = self._loaded_calls()
        return self._calls is EVERY or call in self._calls

    def _loaded_calls(self):
        """The main loop's calls in the conversation as the engine loads it; EVERY where no compaction cut it."""
        mm = A._open_map(self.transcript)
        if mm is None:
            return EVERY
        with contextlib.closing(mm):
            for m in reversed(list(COMPACTED.finditer(mm, 0, self.offset))):
                end, after = mm.rfind(b"\n", 0, m.start()) + 1, mm.find(b"\n", m.end())
                boundary = A._row(mm, (end, after if after > 0 else len(mm))) or {}
                if boundary.get("subtype") == "compact_boundary":
                    break
            else:
                return EVERY
            spans = A._lines_holding(mm, TOOL_USE, m.end(), self.offset)
            kept = {u.encode() for u in _kept(boundary)}
            while kept and end > 0:   # what it kept stands right before it: back until each is met
                start = mm.rfind(b"\n", 0, end - 1) + 1
                met = kept.intersection(m[1] for m in ROW_ID.finditer(mm, start, end))
                kept -= met
                spans += [(start, end)] if met else []
                end = start
            calls = set()
            for at in spans:
                message = (A._row(mm, at) or {}).get("message")
                blocks = message.get("content") if isinstance(message, dict) else None
                calls.update(b["id"] for b in (blocks if isinstance(blocks, list) else ())
                             if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str))
            return calls

    def process_since(self, since, until):
        """Whether another process took the session up between the two times (no further back than SILENT_SECONDS)."""
        if self._processes is None:
            self._processes = list(self._read_processes())
        return any(since < at < until for at in self._processes)

    def _read_processes(self):
        mm = A._open_map(self.transcript)
        if mm is None:
            return
        try:
            start = A.offset_since(mm, self.moved - SILENT_SECONDS - A.EVIDENCE_MARGIN)
            for span in A._lines_holding(mm, SESSION_START, start, self.offset):
                row = A._row(mm, span) or {}
                hook = row.get("attachment") if isinstance(row.get("attachment"), dict) else {}
                at = A._epoch(row.get("timestamp"))
                if hook.get("hookEvent") == "SessionStart" and hook.get("hookName") != "SessionStart:compact" \
                        and at is not None:
                    yield at
            for s, _ in A._lines_holding(mm, ENDED_PROCESS, start, self.offset):
                if mm[s:s + len(ENDED_PROCESS)] != ENDED_PROCESS:
                    continue
                at, nxt = None, mm.find(b"\n", s) + 1      # it was written before the first row after it with a time
                while at is None and 0 < nxt < self.offset:
                    eol = mm.find(b"\n", nxt)
                    at = A._epoch((S._record(mm[nxt:eol]) or {}).get("timestamp"))
                    nxt = eol + 1
                if at is not None:
                    yield at
        finally:
            mm.close()


def at_work(before, agent, restart=False):
    """The meta of a subagent that was at work when the session moved, else None. With `restart`, the time is when
    the process that runs it now took it up: an interruption is then no sign of work, since how long before that the
    old process ended is not known."""
    moved, folder = before.moved, _folder(before.transcript)
    meta = _meta(folder, agent)
    if meta is None or _finished(meta) or meta.get("stoppedByUser") is True:
        return None
    grace = 0 if restart else MOVE_SECONDS
    last = _last_row(_file(folder, agent), until=moved + grace)
    if last is None:
        return None
    row, msg, at = last
    cut = _interrupted(row, msg)
    if A._closes(row, msg) or at < moved - SILENT_SECONDS or cut and (restart or at < moved - MOVE_SECONDS):
        return None
    if before.stopped(_loop(before.transcript, meta), agent, at - (STOP_SECONDS if cut else 0)) \
            or before.process_since(at, moved - grace):
        return None
    return meta


def _kept(boundary):
    """The rows a compaction kept beside its summary, by its boundary row."""
    about = boundary.get("compactMetadata")
    kept = about.get("preservedMessages") if isinstance(about, dict) else None
    rows = [kept.get(k) for k in ("allUuids", "uuids")] if isinstance(kept, dict) else []
    return [u for r in rows if isinstance(r, list) for u in r if isinstance(u, str)]


def _parent(meta):
    parent = meta.get("parentAgentId")
    return parent if isinstance(parent, str) and AGENT_ID.fullmatch(parent) else ""


def _loop(transcript, meta):
    """The transcript of the loop that started the subagent."""
    return _file(_folder(transcript), _parent(meta)) if _parent(meta) else transcript


def _agents(folder):
    with contextlib.suppress(OSError):
        return [n[len("agent-"):-len(".jsonl")] for n in sorted(os.listdir(folder))
                if n.startswith("agent-") and n.endswith(".jsonl") and AGENT_ID.fullmatch(n[len("agent-"):-len(".jsonl")])]
    return []


def cut_off(transcript, since):
    """[(agent id, meta)] of the subagents the process that took the session of `transcript` up at `since` neither
    started again nor told of."""
    folder, before = _folder(transcript), Before(transcript, since, os.path.getsize(transcript))
    working = {}

    def left(agent, seen=()):
        """Its meta where it was at work and the engine speaks neither for it nor for a loop above it: one of the main
        loop's out of its sight, or one whose parent was not at work, or is itself left."""
        if agent not in working:
            working[agent] = at_work(before, agent, restart=True)
        meta = working[agent]
        parent = _parent(meta) if meta else ""
        if meta is None or agent in seen:
            return None
        if not parent:
            return None if meta.get("parentAgentId") or before.in_sight(meta) else meta
        if parent not in working:
            working[parent] = at_work(before, parent, restart=True)
        return meta if working[parent] is None or left(parent, (*seen, agent)) else None
    lost = [(a, m) for a in _agents(folder) if (m := left(a))]
    return [(a, m) for a, m in lost if (_last_row(_file(folder, a)) or (0, 0, 0))[2] <= since
            and not _told(transcript, a, since)]


def _told(transcript, agent, since):
    """Whether the engine queued a notification of the subagent since then."""
    mm = A._open_map(transcript)
    if mm is None:
        return False
    try:
        for span in A._lines_holding(mm, b"<task-id>%s</task-id>" % agent.encode(), A.offset_since(mm, since)):
            row = S._record(mm[span[0]:span[1]]) or {}
            if A.jobs.queued_notice(row) is not None and (A._epoch(row.get("timestamp")) or 0) >= since:
                return True
        return False
    finally:
        mm.close()


def left_behind(session, own, transcript, move):
    """[(agent id, meta)] of the subagents at work at the move that `own`, the moved session's folder, does not hold."""
    folder, before = _folder(transcript), Before(transcript, *move)
    return [(agent, meta) for agent in _agents(folder) if not os.path.lexists(_file(own, agent))
            and (meta := at_work(before, agent)) is not None
            and busy(session, os.path.realpath(_file(folder, agent)), agent) in ("", UNREAD)]


UNREAD = "?"


def busy(session, source, agent):
    """The id of another running session where the subagent whose transcript is `source` may be at work, or "";
    UNREAD where the record of a live process could not be read, so that it may be one. A process whose conversation
    left it runs none, unless it wrote the transcript since; one that opened the session again after the move may."""
    with S.fresh_records():
        # The read just made's: a record being replaced, mostly. Its name is its process's id.
        unread = [n for n in S._PEERS_UNREAD if not n[:-len(".json")].isdigit() or S.pid_alive(int(n[:-len(".json")]))]
        for rec in S.peer_records():
            sid = rec.get("sessionId")
            if not isinstance(sid, str) or sid == session or not S.UUID_RE.fullmatch(sid) or not S.peer_running(rec):
                continue
            transcript = S.transcript_now(sid)
            entry = _file(_folder(transcript), agent) if transcript else ""
            if not os.path.exists(entry) or os.path.realpath(entry) != source:
                continue
            last = _last_row(source)
            to = S.continued_in(sid)
            move = _move(transcript, to) if to else None
            if move and _since(rec) <= move[0] and (last is None or last[0].get("sessionId") != sid or last[2] <= move[0] + MOVE_SECONDS):
                continue
            claimed = os.path.islink(entry) and time.time() - os.lstat(entry).st_mtime < CLAIM_SECONDS
            if not claimed and (_finished(_meta(_folder(transcript), agent) or {})
                                or last and (A._closes(*last[:2]) or _interrupted(*last[:2]))):
                continue
            return sid
    return UNREAD if unread else ""


def _source(session, agent):
    """The transcript of `agent` in the folder of the session `session` was moved from, resolved, with that folder;
    ("", "") for none."""
    for path, sid, _ in _transcripts(session):
        entry = _file(_folder(path), agent)
        if sid != session and os.path.isfile(entry) and _move(path, session):
            source = os.path.realpath(entry)
            if os.path.basename(source) == os.path.basename(entry) \
                    and os.path.basename(os.path.dirname(source)) == "subagents":
                return source, os.path.dirname(entry)
    return "", ""


def link(session, agent):
    """(whether the session now holds the subagent's transcript, why not). "" for why: it is no subagent of the
    session this one was moved from, and there is nothing to add to the engine's own answer."""
    transcript = S.transcript_now(session)
    if not AGENT_ID.fullmatch(agent) or not transcript:
        return False, ""
    own = _folder(transcript)
    here = _file(own, agent)
    if os.path.exists(here):
        return True, ""            # the engine carried it since it answered
    source, folder = _source(session, agent)
    if not source or os.path.lexists(here):
        return False, ""
    other = busy(session, source, agent)
    if not other:
        os.makedirs(own, exist_ok=True)
        details = _file(own, agent, ".meta.json")
        made = _bring_meta(_file(folder, agent, ".meta.json"), details)
        try:
            os.symlink(source, here)
        except FileExistsError:
            return os.path.exists(here), ""
        except OSError as e:
            if made:
                os.unlink(details)
            return False, "its transcript could not be linked: %s" % e
        other = busy(session, source, agent)
        if not other:
            return True, ""
        for path in (here, details) if made else (here,):
            os.unlink(path)
    if other == UNREAD:
        return False, "whether another running session has it at work could not be read just now: send the message " \
                      "again (`sminos list` names the engine's record it cannot read, should that last)"
    return False, "its transcript is in session %s, which is running and may have it at work" % other[:8]


def _bring_meta(theirs, mine):
    """A copy of the subagent's details, whole or not at all, where the session has none: whether one was made. A
    copy, not a link: the engine writes this session's own word on the agent there."""
    tmp = "%s.%d.tmp" % (mine, os.getpid())
    try:
        shutil.copy2(theirs, tmp)
        os.link(tmp, mine)
        return True
    except OSError:
        return False
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def _said(meta):
    text = " ".join(str(meta.get("description") or "").split())
    return '"%s"' % (text[:99] + "…" if len(text) > 100 else text) if text else "(no description)"


def notice_text(what, end, folder, lost):
    """What the main agent reads of the subagents `lost`: `what` happened to its session, and what the engine did not
    do for them (`end`)."""
    lines = []
    for agent, meta in lost:
        parent = _parent(meta)
        whose = "started by subagent %s %s" % (parent, _said(_meta(folder, parent) or {})) if parent else \
            "started by another subagent" if meta.get("parentAgentId") else "yours"
        lines.append("- %s %s (%s)" % (agent, _said(meta), whose))
    n = len(lost)
    return ("sminos: this session%s, and %s at work then %s not %s:\n%s\n"
            "%s running now. MessageAgent to an id brings that subagent back with its context, from you or from the "
            "subagent that started it; say in the message what to go on with, since its last step was cut off. "
            "Nothing was restarted for you, and what is no longer wanted can be left."
            % (what, "a subagent" if n == 1 else "%d subagents" % n, "was" if n == 1 else "were", end,
               "\n".join(lines), "It is not" if n == 1 else "None of them is"))


def _since(rec):
    """When the process of an engine record took its session up; never, for a record that does not say."""
    at = rec.get("sessionSince") or rec.get("startedAt")
    return at / 1000 if isinstance(at, (int, float)) else float("inf")


def _taken_up(session):
    """When the one process that runs the session took it up; None where none is recorded, or another runs it too."""
    recs = [r for r in S.peer_records() if r.get("sessionId") == session and S.peer_running(r)]
    return _since(recs[0]) if len(recs) == 1 and _since(recs[0]) < float("inf") else None


def notice(payload):
    """The notice for a SessionStart payload, "" for none: a session neither moved nor taken up again, or one that
    left none behind."""
    session, transcript, source = payload.get("session_id"), payload.get("transcript_path"), payload.get("source")
    if source not in ("fork", "resume") or payload.get(S.TOOLS_MARK) is not True \
            or not isinstance(session, str) or not S.UUID_RE.fullmatch(session) \
            or not isinstance(transcript, str) or os.path.basename(transcript) != session + ".jsonl":
        return ""
    if source == "resume":
        since = _taken_up(session)
        lost = cut_off(transcript, since) if since and os.path.isfile(transcript) else []
        return notice_text("'s process was restarted", "started again", _folder(transcript), lost) if lost else ""
    old = moved_from(session, transcript)
    move = _move(old, session) if old else None
    if move is None:
        return ""
    own, end = _folder(transcript), time.monotonic() + SETTLE_SECONDS
    lost = left_behind(session, own, old, move)
    while lost and time.monotonic() < end:
        time.sleep(0.5)
        lost = [(a, m) for a, m in lost if not os.path.lexists(_file(own, a))]
    return notice_text(" was moved to the background from %s" % os.path.basename(old)[:8], "carried over",
                       _folder(old), lost) if lost else ""


def cmd_left_behind(a):
    if a.op == "link":
        try:
            linked, why = link(os.environ.get("CLAUDE_CODE_SESSION_ID") or "", a.agent or "")
        except OSError as e:
            linked, why = False, "its transcript could not be linked: %s" % e
        print(json.dumps({"linked": linked, "why": why}))
        return
    if os.environ.get("SMNS_INTERNAL") or sys.stdin.isatty():
        return
    try:
        payload = json.load(sys.stdin)
        text = notice(payload) if isinstance(payload, dict) else ""
    except Exception as e:  # noqa: BLE001 — as the guide's: a failure must never fail the session's start
        with contextlib.suppress(OSError):
            S.daemon_log("left-behind: %s: %s" % (type(e).__name__, e))
        return
    if text:
        print(text)
