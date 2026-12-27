#!/usr/bin/env python3
"""sminos_point — where a session's conversation stands, read from its
transcript (MAWS's docs/doperpowers/specs/2026-12-27-rw6-operations-design.md,
"What a machine states about a session"; its contract X4): `{name, mark}`,
which a device compares with what it was told before, and with nothing else.

`name`, this branch of the conversation: new for another session (a /clear, a
fork, ← to the background host), after a rewind, and for another launch, since
nothing here can show that a process that ended lost nothing it had shown.
`mark`, the last row that reached the conversation, whoever wrote it. Two equal
points say that nothing was added between them. None for what cannot be said:
the mark while a turn runs or anything waits to enter, the name with no bridge.

What moves them on disk:
- a row that reaches the conversation (`reaches`) moves the mark. Those left out
  are the engine's own notes of a turn and the context it restates; a kind this
  list does not know counts, so a new one costs a question and hides nothing;
- a rewind: the engine writes a `last-prompt` record with `rewound` at once,
  before anything is sent after it. A prompt taken back with Esc writes none:
  the name stays, and the next prompt moves the mark;
- a move: `continued-in`, written within a second of ← or /background, long
  before the bridge's next read is refused. A row after it is the session's own
  again (it was resumed), and the move no longer counts.
The engine's queue is read too (`queue-operation`): what it holds has reached
the session and not yet the conversation, and no bridge sees all of it.

MAWS's `src/shared/sessions/point.ts` reads the same rows by the same rules for
the sessions it runs; the two are never compared with each other.
"""
import datetime
import hashlib
import json

RECORD_KEYS = (b'"last-prompt"', b'"continued-in"', b'"queue-operation"')

QUIET_SYSTEM = frozenset((
    "turn_duration", "stop_hook_summary", "away_summary", "api_error", "api_metrics", "informational",
    "scheduled_task_fire", "model_fallback", "permission_retry"))
QUIET_ATTACHMENTS = frozenset((
    "output_style", "output_style_instructions", "deferred_tools_record", "deferred_tools_delta", "environment",
    "prompt_snapshot", "date", "date_change", "model", "skill_listing", "mcp_instructions_delta", "instructions",
    "tool_offer_record", "session_context", "agent_listing_delta", "remote_session_change", "auto_mode",
    "auto_mode_rules", "auto_mode_exit", "secondary_reminder_sent", "task_reminder", "silent_turn_reminder",
    "critical_system_reminder", "thinking_stripped", "workflow_size_guideline_change", "advisor_tool",
    "command_permissions", "hook_success", "hook_cancelled"))


def reaches(row):
    """Whether a transcript row is something that reached the conversation."""
    kind = row.get("type")
    if row.get("isSidechain") is True or kind == "progress":
        return False
    if kind == "system":
        return row.get("subtype") not in QUIET_SYSTEM
    if kind == "attachment":
        a = row.get("attachment") if isinstance(row.get("attachment"), dict) else {}
        return a.get("type") not in QUIET_ATTACHMENTS and a.get("hookEvent") != "SessionStart"
    return True


def record(line):
    """The record on a line when it says a rewind, a move or a change of the engine's queue, else None (a cheap look
    first: most lines are none of them)."""
    if not any(key in line for key in RECORD_KEYS):
        return None
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    if not isinstance(rec, dict) or rec.get("uuid"):
        return None
    if rec.get("type") == "last-prompt":
        return rec if rec.get("rewound") is True else None
    if rec.get("type") == "continued-in":
        return rec if isinstance(rec.get("continuedInSessionId"), str) else None
    return rec if rec.get("type") == "queue-operation" else None


def epoch(stamp):
    try:
        return datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return float("inf")   # of no process that can be shown to have ended


class Point:
    """A transcript's rows and records, taken in the file's order."""

    def __init__(self):
        self.last = ""      # the last row that reached the conversation
        self.cut = ""       # the last rewind: where it went back to, and from which row
        self.moved = ""     # the session a move with no row after it names
        self.queued = []    # when each entry still in the engine's queue was put there

    def copy(self):
        p = Point()
        p.last, p.cut, p.moved, p.queued = self.last, self.cut, self.moved, list(self.queued)
        return p

    def add(self, row):
        if reaches(row):
            self.last, self.moved = row["uuid"], ""

    def record(self, rec):
        if rec["type"] == "continued-in":
            self.moved = rec["continuedInSessionId"]
        elif rec["type"] == "last-prompt":
            self.cut = "%s>%s" % (self.last, rec.get("leafUuid"))
        elif rec.get("operation") == "enqueue":
            self.queued.append(epoch(rec.get("timestamp")))
        elif rec.get("operation") == "popAll":
            self.queued = []
        elif self.queued:
            self.queued.pop()   # which one it took says nothing here; one a process that ended left is never taken

    def waits(self, since):
        """Whether the engine's queue holds something: `since()`, when the process that runs the session began (0
        where that cannot be told), since what an earlier one held went with it."""
        return bool(self.queued) and max(self.queued) >= since()

    def said(self, session, launch, rest):
        """`{name, mark}` of the session its bridge serves as `launch` (None: no bridge says), at `rest` or not."""
        if not launch:
            return {"name": None, "mark": None}
        name = hashlib.sha256("\n".join((session, launch, self.cut, self.moved)).encode()).hexdigest()[:32]
        return {"name": name, "mark": (self.last or "empty") if rest else None}
