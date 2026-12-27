#!/usr/bin/env python3
"""sminos_marker: where a session that has moved lives, as one file says it
(docs/doperpowers/specs/2026-12-26-session-move-design.md, D6 to D8, X2).

    $SMINOS_HOME/moved/<session>.json   0600, written whole, by rename
    {"v": 1, "session", "op", "state", "home", "machine": {"name", "ref"},
     "project", "thread", "address": "<project's name>/<alias>" as a person reads it, "at", "cut"?, ...}      what else it holds is sminos_home's

`state`:
  moving  (the source, from the hold until it is let go of or gone) nothing
          is handed to the session and nothing wakes, sweeps, ends or
          restarts it. Its process works on until its stop. With `cut` the
          process is gone and its records have been taken for the move: one
          started before the release is silent, and after `back` (the move
          is undone, its records are its own again) while its gate is shut
          ($SMINOS_HOME/gate/<session>/closed, the bridge mod's).
  gated   (the destination, until the source's commit is heard) its home is
          `machine` still: here it is no member, and nothing speaks for it.
  away    (the source, after the commit) it lives on `machine`.
  here    it lives here, `home` its number; `mail` false while what is
          written to it waits still (its agents are being revived).
No file: a session that never moved, `home` 0.

`home` is the number of the home this machine speaks for: in `away` the one
at `machine`. The standard library alone, and no sminos: a hook reads this
before anything else is loaded. sminos_home is the one writer.

    read(session)     the marker, {} for none; Unreadable where one is there and does not read
    held(session)     "", or why nothing is handed to it here (no delivery, no wake)
    moving(session)   "", or the state in which no verb, sweep or duty here changes it (moving, gated, away)
    elsewhere(session), all_elsewhere()   whether it is no session of this machine's now (gated, away)
    silent(session)   "" when a process of it may act and speak here, else a sentence why not
"""

import json
import os
import re
import time

DIR = "moved"
STATES = ("moving", "gated", "away", "here")
_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_READ = {}   # path → (its stat key, the marker read there)


class Unreadable(OSError):
    """A marker is there and does not read: where the session lives is not known, so nothing is done for it."""


def root():
    return os.environ.get("SMINOS_HOME") or os.environ.get("DAEMON_HOME") \
        or os.path.join(os.path.expanduser("~"), ".claude", "sminos")


def folder(home=None):
    return os.path.join(home or root(), DIR)


def path_of(session, home=None):
    return os.path.join(folder(home), "%s.json" % session)


def whole(m, session):
    return (isinstance(m, dict) and m.get("session") == session and m.get("state") in STATES
            and type(m.get("home")) is int and m["home"] >= 0 and isinstance(m.get("machine"), dict))


def read(session, home=None):
    """The session's marker, {} for none: one stat where nothing moved. A copy shared between calls: never change it."""
    if not (isinstance(session, str) and _ID.fullmatch(session)):
        return {}
    path = path_of(session, home)
    try:
        st = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        _READ.pop(path, None)
        return {}
    except OSError as e:
        raise Unreadable("%s cannot be looked at: %s" % (path, e))
    key = (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    kept = _READ.get(path)
    if kept is not None and kept[0] == key:
        return kept[1]
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Unreadable("%s cannot be read: %s" % (path, e))
    if not whole(m, session):
        raise Unreadable("%s is no marker of session %s" % (path, session[:8]))
    _READ[path] = (key, m)
    return m


def _state(session, home=None):
    """The marker, or one that says `unknown` where it cannot be read."""
    try:
        return read(session, home)
    except Unreadable:
        return {"state": "unknown", "machine": {}, "home": 0}


def held(session, home=None):
    """Why nothing is handed to the session here and nothing wakes it: moving()'s states, or `mail` while it is home
    and what is written to it waits; "" for a session that is as any other."""
    m = _state(session, home)
    state = m.get("state") or ""
    if state == "here":
        return "mail" if m.get("mail") is False else ""
    return state


def moving(session, home=None):
    """The state in which nothing here sweeps, ends, restarts or changes the session: its marker's, unless it is
    `here`; `unknown` where the marker does not read; "" for none."""
    state = _state(session, home).get("state") or ""
    return "" if state == "here" else state


def elsewhere(session, home=None):
    """Whether the session is no session of this machine's now, whatever process or record of it is here."""
    return _state(session, home).get("state") in ("gated", "away", "unknown")


def silent(session, home=None):
    """"" where a process of the session may act and speak here; else a sentence saying why it may not."""
    m = _state(session, home)
    state, there = m.get("state"), str((m.get("machine") or {}).get("name") or "another machine")
    if state == "away":
        return "this session lives on %s since it was moved: continue it there (sminos send reaches it from here)" \
            % there
    if state == "gated":
        return "this session is being moved here from %s, and may not act yet" % there
    if state == "moving" and m.get("cut") and (not m.get("back") or os.path.lexists(
            os.path.join(home or root(), "gate", session, "closed"))):
        return "this session is being moved to %s, and may not act until the move is done or taken back" % there
    if state == "unknown":
        return "where this session lives cannot be read (%s): it does nothing here" % path_of(session, home)
    return ""


_AWAY = {}   # the folder → (its stat key, the sessions elsewhere() answers for)
_RACY_NS = 1_000_000_000   # a listing is kept once its folder held still this long before it (a coarse clock)


def all_elsewhere(home=None):
    """The sessions elsewhere() answers for, whole: one stat where no marker moved (each is written by a rename)."""
    d = folder(home)
    before = time.time_ns()
    try:
        st = os.stat(d)
    except OSError:
        return frozenset()
    key = (st.st_ino, st.st_mtime_ns)
    kept = _AWAY.get(d)
    if kept is not None and kept[0] == key:
        return kept[1]
    got = frozenset(s for s in any_here(home) if elsewhere(s, home))
    if before - st.st_mtime_ns >= _RACY_NS:
        _AWAY[d] = (key, got)
    return got


def generation(home=None):
    """Another value once a marker was written, for whatever is kept of a listing that leaves sessions out by them:
    the folder's (inode, mtime in ns), or None."""
    try:
        st = os.stat(folder(home))
    except OSError:
        return None
    return st.st_ino, st.st_mtime_ns


def any_here(home=None):
    """The sessions that have a marker here, in no order; [] for none."""
    try:
        names = os.listdir(folder(home))
    except OSError:
        return []
    return [n[:-5] for n in names if n.endswith(".json") and _ID.fullmatch(n[:-5])]


def main(argv):
    """`python3 sminos_marker.py silent <session>`: a shell hook's question. The sentence, exit 3; nothing, exit 0."""
    if len(argv) == 2 and argv[0] == "silent":
        why = silent(argv[1])
        if why:
            print(why)
            return 3
        return 0
    return 2


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
