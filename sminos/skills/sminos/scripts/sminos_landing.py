#!/usr/bin/env python3
"""sminos_landing: what of the messages handed to a session its conversations
hold (docs/doperpowers/specs/2026-12-26-session-move-design.md, D6), read once
its process is gone and nothing more is written to them.

A message counts as settled when it is handed to the session's process. The
process may end with it unread, and then only the transcript tells: a message
a conversation holds stands in it as a frame, at the start of a row the engine
made of a push (sminos._delivered_text) or after another frame in one push.

`Conversations(main, agents)` answers for a set of events which are held:
main's transcript is read once, line by line, whatever its size, and a
subagent's only where a message was for that subagent.

A frame names its event by the sender's short id and number, or by the
message's own id; the text under it tells two events of one name apart (each
audience stream of a writer, and each log, numbers its own). `compare` makes
of a delivery record and that answer the record as the conversations have it.
"""

import contextlib
import glob
import os
import re

import sminos as S

FRAME_RE = re.compile(r"(?:\A|\n\n)\[sminos (?:chat (.+?) ([^\s:]+:\d+) from [^\n]*|message from [^\n]* id=([^\s\]]+))\]"
                      r"(?:\n|\Z)")
KEPT = 14 * 86400.0      # s: nothing older is ever owed again, as the arrival ledger keeps its entries
UNKNOWN_START = 3 * 86400.0   # s looked back where the process's start is not known


def key_of(e):
    """What an event's frame names it by."""
    return "id=%s" % e["msg_id"] if e.get("msg_id") and not S.notice_of(e) else S.event_ref(e)


def _same(text):
    """A text as it is compared: the engine escapes its own closing tags in what a peer sends, and trims the end."""
    return S.CLOSING_TAG_RE.sub("<\\\\", text).rstrip()


def frame_name(text):
    """What a text that reached the engine names the event by that it opens with (key_of), however the push was wrapped;
    "" for none. A person's reply (sminos.reply_event) is none: no log holds one, and its text is gone from sminos once
    it was handed over. A text that quotes a frame at its start has a name too: only a name that is owed
    (sminos_home.owed_again) says that sminos gives it again."""
    opened = re.match(r"(?:[^\n<]*\n)?<%s[^>\n]*>\n" % S.PEER_TAG, text)
    text = text[opened.end():] if opened else text
    marked = S.DELIVERED_MARKER_RE.match(text)
    frame = FRAME_RE.match(text[marked.end():] if marked else text)
    if not frame or (frame.group(2) or "").rpartition(":")[0].endswith("/press"):
        return ""
    return "id=%s" % frame.group(3) if frame.group(3) else frame.group(2)


def is_frame(text):
    """Whether it opens as a message a log holds (frame_name)."""
    return bool(frame_name(text))


def _agent_text(row):
    """The text a subagent's row delivers when sminos handed it over (sminos_control.deliver_agent), else ""."""
    queued = row.get("attachment") if row.get("type") == "attachment" else None
    if isinstance(queued, dict) and queued.get("type") == "queued_command":
        row = {"type": "user", "message": {"content": queued.get("prompt")}, "origin": queued.get("origin")}
    origin = row.get("origin") if isinstance(row.get("origin"), dict) else {}
    if origin.get("kind") not in ("coordinator", "peer", "plugin"):
        return ""
    text = S._prompt_text(row) or ""
    if not text.startswith("[sminos "):   # the engine's line above what a coordinator says mid-turn
        first, _, rest = text.partition("\n")
        text = rest if first.endswith(":") else ""
    return text


def frames(path, text_of):
    """[row: [(a frame's name, the log's name or "", its first line, the text under it)]] of a transcript, in the order
    read, what looks like a frame inside a message's text among them; a row that does not open with one is no push of
    sminos's, whatever it quotes. OSError where it cannot be read."""
    out = []
    with open(path, "rb") as f:
        for line in f:
            if b"[sminos " not in line or b'"origin"' not in line:
                continue
            row = S._record(line)
            text = text_of(row) if row else ""
            if not FRAME_RE.match(text):
                continue
            row = [("id=%s" % m.group(3) if m.group(3) else m.group(2), m.group(1) or "", m.group(0).strip("\n"),
                    _same(text[m.end():])) for m in FRAME_RE.finditer(text)]
            if row:
                out.append(row)
    return out


class Conversations:
    """A session's transcripts, main's and its subagents', each read at most once."""

    def __init__(self, main, agents=None):
        self.main, self.agents, self.read = main, agents, {}

    def _frames(self, agent=""):
        if agent not in self.read:
            path = self._agent_path(agent) if agent else self.main
            self.read[agent] = frames(path, _agent_text if agent else S._delivered_text) if path else []
        return self.read[agent]

    def _agent_path(self, agent):
        """A subagent's transcript: in the folder itself, or in one below it (a workflow's agents). Links are
        followed: a session moved to a job reads its earlier agents through them."""
        if not self.agents:
            return ""
        name = "agent-%s.jsonl" % agent
        direct = os.path.join(self.agents, name)
        if os.path.exists(direct):
            return direct
        hits = glob.glob(os.path.join(glob.escape(self.agents), "**", glob.escape(name)), recursive=True)
        return max(hits, key=S._mtime) if hits else ""

    def held(self, events):
        """Of [(log name, event, subagent id or "")], the indexes of those a conversation they were meant for holds: a
        subagent's in its own, or in main's, where one the subagent could not be given goes instead."""
        got = set()
        for agent in sorted({a for _, _, a in events} | {""}):
            mine = [(i, name, e, a) for i, (name, e, a) in enumerate(events) if a == agent or not agent and i not in got]
            got |= _matched(self._frames(agent) if mine else (), mine)
        return got


def _matched(rows, events):
    """The indexes of the events the rows deliver. A row opens with a frame, and another follows where one ends: what
    stands in the text of the message before it is that message's quote, not a delivery. Where that message is none
    known here, what follows is its quote too, but for another of the same sender's: one push holds no other."""
    named = {}
    for i, name, e, agent in events:
        text = str(e.get("text") or "")
        texts = {_same(S.sender_text(text))} | ({_same(S.sender_text(S.agent_body(text, agent)))} if agent else set())
        named.setdefault(key_of(e), []).append((i, name, texts))
    got = set()
    for row in rows:
        before = ()   # the texts the frame before may hold; None where it is no message known here
        for at, (key, name, head, body) in enumerate(row):
            if before and any(head in t for t in before) \
                    or before is None and _sender(key) != _sender(row[at - 1][0]):
                continue
            mine = named.get(key, ())
            bounded, before = before is not None, [t for _, _, texts in mine for t in texts] or None
            fits = [(max(len(t) for t in texts if _opens(body, t)), i, log) for i, log, texts in mine
                    if any(_opens(body, t) for t in texts)]
            if not fits:
                if bounded and len(mine) == 1 and key.startswith("id="):
                    got.add(mine[0][0])   # a message's own id names it alone, however its text was worded; a short
                    #                       reference may be another's (each audience stream numbers its own)
                continue
            longest = max(n for n, _, _ in fits)
            fits = [(i, log) for n, i, log in fits if n == longest]
            fits = [i for i, log in fits if log == name] or [i for i, _ in fits]
            got.add(next((i for i in fits if i not in got), fits[0]))
    return got


def _sender(key):
    return "id=" if key.startswith("id=") else key.rpartition(":")[0]


def _opens(body, text):
    return body.startswith(text) and body[len(text):len(text) + 1] in ("", "\n")


def compare(record, session, addressed, held, handed, lost):
    """(the delivery record as the conversations have it, [the events owed]) of one reader in one log.

    `addressed`: [event] every event of the log that is for it, in the log's order, a carried one (CarriedEvent) as
    itself. `held(i)`: whether a conversation holds the i-th. `handed(e)`: whether there is evidence it was handed
    over (a note or the arrival ledger's). `lost(e)`: whether one the record says is settled, and no conversation
    holds, is owed again though no note names it.

    Per writer the settled position becomes the highest a conversation holds, or the record's own; what lies at or
    below it and is held nowhere gets a carried position of its own (sminos.carry_slot), and what lies above stays
    owed as it was. Attempts, hand-over marks and pending positions are the old process's, and are gone."""
    was = {w: dict(v) for w, v in record.items()}
    owed, top, slots, seen = [], {}, {}, {}
    for i, e in enumerate(addressed):
        w, n = e["writer"], e["seq"]
        entry = S._delivery(was, w)
        slot = S.position(e) if isinstance(e, S.CarriedEvent) else S.carry_slot(session, e)
        carried = was.get(slot)
        foreign = isinstance(e, S.CarriedEvent) and e.source != session
        if n in entry.get("revoked", ()) and not carried:
            continue
        open_ = carried is not None and carried["pending"] is not None
        settled = not open_ and (foreign or n <= entry["settled"])
        if held(i) or settled and not (handed(e) or lost(e)):
            if open_:
                slots[slot] = S._entry(n)
            if not foreign and n > entry["settled"]:
                top[w] = max(top.get(w, 0), n)
            continue
        owed.append(e)
        seen[slot] = (w, n, foreign or open_ or n <= entry["settled"])
    out = {}
    for w, v in was.items():
        if w.startswith("!carry:"):
            out[w] = slots.get(w) or (S._entry(0, v["pending"]) if w in seen and v["pending"] is not None else dict(v))
        elif w.startswith("!fork:"):
            out[w] = S._entry(max(1, v["settled"]))   # what a job inherited is told by this comparison now
        else:
            at = max(v["settled"], top.get(w, 0))
            out[w] = S._entry(at, None, 0, v.get("revoked", ()), held=v.get("held", ()))
    for w, n in top.items():
        if w not in was:
            out[w] = S._entry(n)
    for slot, (w, n, below) in seen.items():
        if below or n <= S._delivery(out, w)["settled"]:
            out[slot] = S._entry(0, n)
    return out, owed


def handed_over(project, key, session):
    """{(writer, seq)} there is a note of having been handed to a process of the session: the pushes noted
    (sminos_handoff) and what the arrival ledger still watches. OSError where either cannot be read."""
    got = S.sibling_module("sminos_handoff").handed(project, session)
    with contextlib.suppress(FileNotFoundError), open(S.sibling_module("sminos_arrival")._path(session), "rb"):
        pass   # `load` takes one it cannot open for none
    for x in S.sibling_module("sminos_arrival").load(session)["sent"]:
        if x.get("project") == project.id and (x.get("thread") or session) == key:
            got.add((x["writer"], x["seq"]))
    return got


def dumps(record):
    """A delivery record as its file holds it (sminos._delivered_write's form)."""
    return {w: (dict(v, held=sorted([s, t] for s, t in v["held"].items())) if isinstance(v.get("held"), dict) else dict(v))
            for w, v in record.items()}
