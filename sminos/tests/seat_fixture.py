#!/usr/bin/env python3
"""Test fixture helper replacing the retired `sminos seat add` CLI verb.

Seeds a seat record directly on disk (with optional session, thread record,
and project `joined` event) for tests of kept behavior (list, channels,
delivery, who, guide, sync, board, manager, retire, etc.). Supports both
in-process Python calls (`seed_seat(...)`) and CLI invocation from shell tests:

    python3 -B sminos/tests/seat_fixture.py <group> <alias> [--session SID] [--cwd DIR] [--brief B] [--role R]
"""
import argparse
import os
import sys
import uuid as uuidlib
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "sminos" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import sminos  # noqa: E402


def seed_seat(group, alias, session="", cwd=None, brief="", role="", status=None,
              short="", worktree="", worktree_managed=False, engine="", replace_existing=True):
    """Create (or update when `replace_existing` and same `(group, alias)` exists)
    a seat record on disk, ensuring its thread record and project `joined` event
    when `session` is given. Returns the `seat_id`."""
    cwd = os.path.abspath(cwd or os.getcwd())
    existing = next((s for s in sminos.seats(group) if s["alias"] == alias), None) if replace_existing else None
    if existing is not None:
        seat_id = existing["seat_id"]
        prev_cur = existing.get("current") or ""
        fields = {
            "current": session,
            "short": short or (session[:8] if session else existing.get("short") or ""),
            "cwd": cwd,
            "host": sminos.host_name(),
            "boot_id": sminos.boot_id(),
            "updated": sminos.now(),
        }
        if brief:
            fields["brief"] = brief
        if role:
            fields["role"] = role
        if status is not None:
            fields["status"] = status
        elif session:
            fields["status"] = "working"
        if worktree:
            fields["worktree"] = worktree
            fields["worktree_managed"] = bool(worktree_managed)
        if engine:
            fields["engine"] = engine
        sminos.meta_set(seat_id, fields)
        seat = sminos.reload_seat(seat_id)
        proj = sminos.seat_project(seat)
        if session and proj is not None:
            if prev_cur and prev_cur != session:
                try:
                    sminos.lifecycle(proj, prev_cur, "retired", by="", reason="replaced")
                except Exception:
                    pass
            sminos.threads_module().ensure(session, seat=seat, project=proj)
            try:
                sminos.lifecycle(proj, session, "joined",
                                 **sminos.joined_fields(alias, "seat", cwd, worktree, role, seat_id, "", "seat",
                                                        session=session))
            except Exception:
                pass
            if brief:
                try:
                    sminos.lifecycle(proj, session, "in-charge", text=brief, source="set")
                except Exception:
                    pass
        sminos.forget_caches()
        return seat_id

    seat_id = session if (session and sminos.UUID_RE.fullmatch(session)) else str(uuidlib.uuid4())
    st = status if status is not None else ("working" if session else "vacant")
    rec = {
        "uuid": seat_id,
        "current": session,
        "short": short or (session[:8] if session else ""),
        "name": alias,
        "alias": alias,
        "group": group,
        "role": role,
        "brief": brief,
        "now": "",
        "note": "",
        "task": "",
        "cwd": cwd,
        "worktree": worktree,
        "worktree_managed": bool(worktree_managed),
        "model": "",
        "settings": "",
        "effort": "",
        "status": st,
        "host": sminos.host_name(),
        "boot_id": sminos.boot_id(),
        "created": sminos.now(),
        "updated": sminos.now(),
        "turns": "1" if session else "0",
        "attempts": 1 if session else 0,
        "history": [],
    }
    if engine:
        rec["engine"] = engine
    sminos.meta_set(seat_id, rec)
    seat = sminos.reload_seat(seat_id)
    proj = sminos.seat_project(seat)
    if session and proj is not None:
        sminos.threads_module().ensure(session, seat=seat, project=proj)
        try:
            sminos.lifecycle(proj, session, "joined",
                             **sminos.joined_fields(alias, "seat", cwd, worktree, role, seat_id, "", "seat",
                                                    session=session))
        except Exception:
            pass
        if brief:
            try:
                sminos.lifecycle(proj, session, "in-charge", text=brief, source="set")
            except Exception:
                pass
    sminos.forget_caches()
    return seat_id


def main(argv=None):
    p = argparse.ArgumentParser(prog="seat_fixture")
    p.add_argument("group")
    p.add_argument("alias")
    p.add_argument("--session", default="")
    p.add_argument("--cwd", default=None)
    p.add_argument("--brief", default="")
    p.add_argument("--role", default="")
    p.add_argument("--status", default=None)
    p.add_argument("--worktree", default="")
    a = p.parse_args(argv)
    sid = seed_seat(a.group, a.alias, session=a.session, cwd=a.cwd, brief=a.brief, role=a.role,
                    status=a.status, worktree=a.worktree)
    print("seat added: %s/%s [%s]" % (a.group, a.alias, sid))


if __name__ == "__main__":
    main()
