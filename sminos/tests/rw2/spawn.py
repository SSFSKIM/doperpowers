"""Local spawn setup or attachment to an existing peer-spawned background job.

Runs with the machine's own closed environment. Never re-create a missing seat.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import time
import uuid

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[2] / "skills/sminos/scripts")]
import sminos as s
import wake_engine


def check(sid, alias):
    project = s.resolve_project(os.getcwd())
    seat = s.reload_seat(sid)
    if not wake_engine.owned_pid(sid):
        raise ValueError("not-a-fixture-process")
    s.record_config_dir(sid)
    s.forget_caches()
    if not (seat and seat["current"] == sid and seat["alias"] == alias
            and s.seat_project(seat).id == project.id and s.live_now(sid)):
        raise ValueError("not-the-spawned-target")
    return {"engine": sid, "alias": alias}


def halt(sid, alias):
    check(sid, alias)
    with contextlib.redirect_stdout(io.StringIO()):
        s.main(["halt", "@" + sid[:8]])
    s.forget_caches()
    threads = s.threads_module()
    record = threads.thread_of_strictly(sid)
    if not (record["current"] == sid and not threads.record_ended(record)
            and s.process_holds(sid) == (False, True)):
        raise ValueError("not-stopped")


def on(caller, machine, ref, cwd, project):
    import sminos_peer as peer
    # Readiness is a precondition, not part of the open interval. A
    # conflicting identity aborts immediately, even if it later disappears.
    deadline = time.monotonic() + 18
    while True:
        s.forget_caches()
        actual = peer.resolve_target_ref_hint(machine)
        if actual and actual != ref:
            raise ValueError("identity-changed")
        org = s.org_strictly()
        if actual and org and any(entry.get("id") == project and not entry.get("retired")
                                  for entry in org["projects"]):
            target, = (m for m in org["machines"] if m.get("ref") == ref and not m.get("retired"))
            if target.get("online") and target.get("sminos_peer_rpc") and target.get("endpoint_peer_rpc"):
                break
        if time.monotonic() >= deadline:
            raise ValueError("directory-not-ready")
        time.sleep(.1)
    os.environ["CLAUDE_CODE_SESSION_ID"] = caller
    name = "probe-" + uuid.uuid4().hex[:8]
    args = s.build_parser().parse_args(["spawn", name, "Synthetic open.", "--on", machine, "--cwd", cwd, "--permission-mode", "default"])
    s.normalize_spawn_args(args)
    with contextlib.redirect_stdout(io.StringIO()):
        out = peer.spawn_on(args, target_ref=ref)
    if (out["machine"], out["project"]["id"], out["cwd"], out["alias"]) != (machine, project, cwd, name):
        raise ValueError("wrong-spawn")
    return {"engine": out["session"], "alias": out["alias"]}


def run(caller):
    os.environ["CLAUDE_CODE_SESSION_ID"] = caller
    name = "probe-" + uuid.uuid4().hex[:8]
    args = s.build_parser().parse_args(["spawn", name, "Synthetic open."])
    s.normalize_spawn_args(args)
    with contextlib.redirect_stdout(io.StringIO()):
        sid = s.spawn_here(args)["session"]
    return check(sid, name)


if __name__ == "__main__":
    if not os.environ.get("WAKE_ENGINE_STATE") or not os.environ.get("SMINOS_HOME"):
        raise ValueError("not-a-fixture")
    if sys.argv[1] == "halt":
        halt(*sys.argv[2:])
    elif sys.argv[1] == "running":
        print(json.dumps({"running": bool(wake_engine.owned_pid(sys.argv[2]))}))
    elif sys.argv[1] == "on":
        print(json.dumps(on(*sys.argv[2:])))
    elif sys.argv[1] == "cleanup":
        wake_engine.stop_all(os.environ["WAKE_ENGINE_STATE"])
    elif sys.argv[1] == "spawn":
        print(json.dumps(run(sys.argv[2])))
    else:
        print(json.dumps(check(*sys.argv[2:])))
