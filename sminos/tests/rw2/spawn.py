"""Local spawn setup or attachment to an existing peer-spawned background job.

Runs with the machine's own closed environment. Never re-create a missing seat.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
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


def run(caller):
    os.environ["CLAUDE_CODE_SESSION_ID"] = caller
    name = "probe-" + uuid.uuid4().hex[:8]
    args = s.build_parser().parse_args(["spawn", name, "Synthetic open."])
    s.normalize_spawn_args(args)
    with contextlib.redirect_stdout(io.StringIO()):
        sid = s.spawn_here(args)["session"]
    return check(sid, name)


if __name__ == "__main__":
    if sys.argv[1] == "cleanup":
        wake_engine.stop_all(os.environ["WAKE_ENGINE_STATE"])
    elif sys.argv[1] == "spawn":
        print(json.dumps(run(sys.argv[2])))
    else:
        print(json.dumps(check(*sys.argv[2:])))
