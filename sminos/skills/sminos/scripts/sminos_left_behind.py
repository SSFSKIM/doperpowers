"""The subagents a session leaves behind when it is moved to the background
(/bg, or ← in the terminal), behind the private verb `sminos left-behind`:
`notice` names them for the main agent, once, at the moved session's start;
`link <agent id>` puts one within the session's reach when a message to it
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

What a subagent at work is, read as of the move (`at_work`): its meta is not
`finished` (the engine writes that at each turn's end, a turn that waits on
a child or a background command included, and takes it back when the agent
is resumed) and nobody stopped it; its last conversation row leaves the turn
open, or is the interruption the move itself made; that row is of the
process that was moved, since a session closed and opened again ran none of
its subagents on; and it is under a day old.

A link is made only for an agent that runs nowhere (`busy`): the session's
own engine has just said it has no transcript, the process moved from runs
none once the conversation left it, and any other running session that
reaches the same transcript must show it at rest. Nothing of the old
session's folder is written, and a file the engine put meanwhile stays.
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
RECENT = 86400           # the transcripts it looks in were written this lately
SETTLE_SECONDS = 4       # how long the notice waits for a link the engine may still be making
ENDED_PROCESS = b'{"type":"cost-state"'   # a row the engine writes as a process leaves the session, no time on it
SESSION_START = b'"hookEvent":"SessionStart"'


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


def _interrupted(row, msg):
    content = msg.get("content")
    texts = [content] if isinstance(content, str) else \
        [b.get("text") for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    return row.get("type") == "user" and any(isinstance(t, str) and t.startswith(INTERRUPTED) for t in texts)


def _process_since(transcript, end, since, moved):
    """Whether another process took the session up after `since`, before the move at `moved` (the offset `end`)."""
    mm = A._open_map(transcript)
    if mm is None:
        return False
    try:
        start = A.offset_since(mm, since - A.EVIDENCE_MARGIN)
        for span in A._lines_holding(mm, SESSION_START, start, end):
            row = A._row(mm, span) or {}
            hook = row.get("attachment") if isinstance(row.get("attachment"), dict) else {}
            at = A._epoch(row.get("timestamp"))
            if hook.get("hookEvent") == "SessionStart" and hook.get("hookName") != "SessionStart:compact" \
                    and at is not None and since < at:
                return True
        for s, _ in A._lines_holding(mm, ENDED_PROCESS, start, end):
            if mm[s:s + len(ENDED_PROCESS)] == ENDED_PROCESS:
                nxt, at = s, None      # it was written before the first row after it that has a time
                while nxt < end and at is None:
                    at, nxt = A._stamp(mm, nxt)
                if at is not None and since < at < moved - MOVE_SECONDS:
                    return True
        return False
    finally:
        mm.close()


def at_work(transcript, move, agent):
    """The meta of a subagent that was at work when the session of `transcript` moved, else None."""
    moved, offset = move
    folder = _folder(transcript)
    meta = _meta(folder, agent)
    if meta is None or meta.get("finished") is True or meta.get("stoppedByUser") is True:
        return None
    last = _last_row(_file(folder, agent), until=moved + MOVE_SECONDS)
    if last is None:
        return None
    row, msg, at = last
    if A._closes(row, msg) or at < moved - SILENT_SECONDS or _interrupted(row, msg) and at < moved - MOVE_SECONDS:
        return None
    return None if _process_since(transcript, offset, at, moved) else meta


def left_behind(session, own, transcript, move):
    """[(agent id, meta)] of the subagents at work at the move that `own`, the moved session's folder, does not hold."""
    out, folder = [], _folder(transcript)
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    for name in sorted(names):
        agent = name[len("agent-"):-len(".jsonl")] if name.startswith("agent-") and name.endswith(".jsonl") else ""
        if not AGENT_ID.fullmatch(agent) or os.path.lexists(_file(own, agent)):
            continue
        meta = at_work(transcript, move, agent)
        if meta is not None and not busy(session, os.path.realpath(_file(folder, agent)), agent):
            out.append((agent, meta))
    return out


def busy(session, source, agent):
    """The id of another running session where the subagent whose transcript is `source` may be at work, or "". A
    session whose conversation left it runs none, unless it wrote the transcript since."""
    with S.fresh_records():
        for rec in S.peer_records():
            sid = rec.get("sessionId")
            if not isinstance(sid, str) or sid == session or not S.UUID_RE.fullmatch(sid) or not S.peer_running(rec):
                continue
            transcript = S.transcript_now(sid)
            if not transcript or os.path.realpath(_file(_folder(transcript), agent)) != source \
                    or not os.path.exists(_file(_folder(transcript), agent)):
                continue
            last = _last_row(source)
            to = S.continued_in(sid)
            move = _move(transcript, to) if to else None
            if move and (last is None or last[0].get("sessionId") != sid or last[2] <= move[0] + MOVE_SECONDS):
                continue
            meta = _meta(_folder(transcript), agent) or {}
            if meta.get("finished") is True or last and (A._closes(*last[:2]) or _interrupted(*last[:2])):
                continue
            return sid
    return ""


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
    if other:
        return False, "its transcript is in session %s, which is running and may have it at work" % other[:8]
    os.makedirs(own, exist_ok=True)
    made = _bring_meta(_file(folder, agent, ".meta.json"), _file(own, agent, ".meta.json"))
    try:
        os.symlink(source, here)
    except FileExistsError:
        return os.path.exists(here), ""
    except OSError as e:
        if made:
            os.unlink(_file(own, agent, ".meta.json"))
        return False, "its transcript could not be linked: %s" % e
    return True, ""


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


def notice_text(old, folder, lost):
    """What the main agent reads of the subagents `lost`."""
    lines = []
    for agent, meta in lost:
        parent = meta.get("parentAgentId")
        whose = "yours" if not parent else "started by subagent %s %s" % (parent, _said(_meta(folder, parent) or {})) \
            if isinstance(parent, str) and AGENT_ID.fullmatch(parent) else "started by another subagent"
        lines.append("- %s %s (%s)" % (agent, _said(meta), whose))
    n = len(lost)
    return ("sminos: this session was moved to the background from %s, and %s at work then %s not carried over:\n%s\n"
            "%s running now. MessageAgent to an id brings that subagent back with its context, from you or from the "
            "subagent that started it; say in the message what to go on with, since the move cut off its last step. "
            "Nothing was restarted for you, and what is no longer wanted can be left."
            % (old[:8], "a subagent" if n == 1 else "%d subagents" % n, "was" if n == 1 else "were", "\n".join(lines),
               "It is not" if n == 1 else "None of them is"))


def notice(payload):
    """The notice for a SessionStart payload, "" for none: a session that was not moved, or left none behind."""
    session, transcript = payload.get("session_id"), payload.get("transcript_path")
    if payload.get("source") != "fork" or payload.get(S.TOOLS_MARK) is not True \
            or not isinstance(session, str) or not S.UUID_RE.fullmatch(session) \
            or not isinstance(transcript, str) or os.path.basename(transcript) != session + ".jsonl":
        return ""
    old = moved_from(session, transcript)
    move = _move(old, session) if old else None
    if move is None:
        return ""
    end = time.monotonic() + SETTLE_SECONDS
    while (lost := left_behind(session, _folder(transcript), old, move)) and time.monotonic() < end:
        time.sleep(0.5)
    return notice_text(os.path.basename(old)[:-len(".jsonl")], _folder(old), lost) if lost else ""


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
