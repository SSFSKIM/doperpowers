"""An isolated worker for a person's waking Send (MAWS RW10 G8).
It can start the exact session only; neither the text nor a way of
delivering it comes here. The caller keeps the op, asks the endpoint
again about this launch and hands the words to the bridge itself.
"""
import json
import sys
import time

import sminos as S
import sminos_bridge as bridge
import sminos_policy as policy
import sminos_threads as threads
import sminos_wake as wake


def stopped(record, sid):
    """What a plain Send must ask before it starts this stopped session.
    Agent correspondence keeps its own wake rules. A job still recorded
    running after its process died is not a deliberate stop."""
    row = wake.row_of(sid)
    if isinstance(row, dict):
        halt = threads.waking(record, sid).get("halt")
        if halt and halt == wake.job_stamp(sid):
            return None
        if row.get("state") == "stopped" and row.get("detail") == "stopped":
            return "stopped"
        if row.get("state") in ("working", "blocked", "failed"):
            return None
    return "ended-unexplained"


def refused(why, said=""):
    return {"step": "undelivered", "why": why, **({"said": said} if said else {})}


def start(project, sid, resume):
    record = threads.current_record(sid, fresh=True)
    if not record or record["current"] != sid:
        return refused("moved")
    tid = record["thread"]
    locks = []
    try:
        if record["opened"] == "spawned":
            seat = S.reload_seat(tid)
            if not seat:
                return refused("moved")
            locks = S.lock_seat(seat, refusal=S.ResumeRefused)
            seat = S.reload_seat(tid)
            if not seat or seat["current"] != sid or seat["engine"] != "claude":
                return refused("moved")
        else:
            seat = None
        hold, _ = S.launch_hold(tid)
        if not hold:
            return refused("busy")
        locks.append(hold)

        def still_here():
            return (not S.under_move(sid) and not policy.read_only()
                    and getattr(S.member_project_now(sid), "id", None) == project)

        def check():
            if not still_here() or not S.absent_now(sid):
                raise S.ResumeRefused("session moved")

        if not still_here():
            return refused("moved")
        current, why = S._wake_found(tid, sid, True, False, False)
        if current is not None and not resume:
            why = stopped(current, sid)
            if why:
                return refused(why)
        if current is None and why != "live":
            return refused(why if why in wake.REASONS else
                           "moved" if why in ("gone", "lane", "ended", "move") else "busy")
        if current is not None:
            got = S.resume_session(seat, locks=locks, quiet=True, check=check) if seat else \
                S.wake(current, sid, due=True, check=check)
            if not got.live:
                if got.why in wake.REASONS:
                    return refused(got.why)
                return refused("start-failed", got.said or S.wake_words(got.why))
        # Running is not ready. Only a bridge that names this conversation
        # and launch can accept it. The bridge checks the launch at delivery.
        until = time.monotonic() + 15
        while time.monotonic() < until:
            status = bridge.probe(bridge.endpoint(sid)) or {}
            if status.get("ready") and status.get("session") == sid:
                if status.get("lane") == "B" or not still_here():
                    return refused("moved")
                if not status.get("launch"):
                    return refused("no-wake")
                return {"launch": status["launch"]}
            time.sleep(0.05)
        return refused("start-failed", "the session’s bridge didn’t answer")
    except (S.ResumeRefused, S.LockBusy, OSError):
        return refused("busy")
    finally:
        S.unlock(locks)


if __name__ == "__main__":
    print(json.dumps(start(sys.argv[1], sys.argv[2], sys.argv[3] == "resume")))
