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
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1]), str(HERE.parents[2] / "skills/sminos/scripts")]
import peer_guard
import sminos as s
import wake_engine


def launch_turn(sid, seat):
    # wake_engine starts listening independently of its launch turn. Read the
    # fixture transcript directly: this config may not yet be registered.
    path = Path(wake_engine.transcript_for(sid, seat["cwd"]))
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        try:
            with path.open() as rows:
                prompt, answer = rows.readline(), rows.readline()
        except FileNotFoundError:
            answer = ""
        if answer.endswith("\n"):
            first, second = json.loads(prompt), json.loads(answer)
            if not (first["sessionId"] == second["sessionId"] == sid
                    and first["type"] == "user" and first["message"]["content"] == seat["task"]
                    and second["type"] == "assistant" and second["requestId"] == "req_" + seat["short"] + "_1"
                    and second["message"]["content"] == [{"type": "text", "text": "reply to " + seat["task"][:60]}]):
                raise ValueError("wrong-launch-turn")
            return
        time.sleep(.02)
    raise ValueError("launch-turn-incomplete")


def checked_seat(sid, alias):
    project = s.resolve_project(os.getcwd(), fresh=True)
    seat = s.reload_seat(sid)
    if not (seat and seat["current"] == sid and seat["alias"] == alias and seat["cwd"] == os.getcwd()
            and project and s.seat_project_strictly(seat).id == project.id):
        raise ValueError("not-the-spawned-target")
    return seat, project.id


def check(sid, alias):
    seat, project = checked_seat(sid, alias)
    launch_turn(sid, seat)
    if "RW2_SOCKET" in os.environ:
        pin = peer_guard.target(Path(os.environ["RW2_ROOT"]))
        if project != pin["project"]:
            raise ValueError("wrong-target-project")
    # Both the turn and a live welcome can block. Re-read the seat after
    # them, before registering a new engine directory for this session.
    now, current = checked_seat(sid, alias)
    if current != project or now["task"] != seat["task"] or now["short"] != seat["short"]:
        raise ValueError("changed-seat")
    pid = wake_engine.owned_pid(sid)
    if not pid:
        raise ValueError("not-a-fixture-process")
    process = s.json_at(wake_engine.record_path(pid))
    socket = Path(wake_engine.state()) / ("s%d.sock" % pid)
    if not (process["sessionId"] == sid and process["pid"] == pid and process["cwd"] == seat["cwd"]
            and s.socket_path_of(process) == str(socket) and s.peer_live(process)):
        raise ValueError("not-the-spawned-inbox")
    s.record_config_dir(sid)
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


class TargetChanged(ValueError):
    """Positive evidence against a pinned target, not just a missing projection."""


def directory(machine, ref, cwd, project, halt=False):
    import sminos_peer as peer
    s.forget_caches()
    actual = peer.resolve_target_ref_hint(machine)
    if actual and actual != ref:
        raise TargetChanged("identity-changed")
    # The projection can disappear between name resolution and the checkout read.
    try:
        org = s.org_strictly()
    except s.PositionsUnread:
        return False
    if not org or org.get("hub_connected") is not True:
        return False
    targets = [m for m in org["machines"] if m.get("ref") == ref and not m.get("retired")]
    if len(targets) != 1:
        return False
    target = targets[0]
    ids = [c["id"] for c in target.get("checkouts", []) if c.get("path") == cwd]
    if target["name"] != machine or ids and ids != [project]:
        raise TargetChanged("checkout-changed")
    ready = (actual == ref and ids == [project] and target.get("online") and target.get("sminos_peer_rpc")
             and target.get("endpoint_peer_rpc") and any(p["id"] == project and not p.get("retired")
                                                         for p in org["projects"]))
    if ready and halt and not (target.get("ceiling") in ("auto", "dontAsk", "bypassPermissions")
                               and target.get("allow_peer_rpc") is True and target.get("read_only") is False
                               and target.get("owner_eligible") is True):
        raise SystemExit(78)  # the caller reports an ineligible halt setup, never a fallback
    return ready


def wait_ready(caller, machine, ref, cwd, project, halt=False):
    root = Path(os.environ["RW2_ROOT"])

    def ready(pin):
        return directory(machine, ref, cwd, project, halt) and peer_guard.published(root, caller, pin)

    deadline = time.monotonic() + 18
    while not ready(peer_guard.verify(root)):
        if time.monotonic() >= deadline:
            raise ValueError("directory-not-ready")
        time.sleep(.1)
    return ready


def on(caller, machine, ref, cwd, project, barrier=None):
    import sminos_peer as peer
    root = Path(os.environ["RW2_ROOT"])
    ready = wait_ready(caller, machine, ref, cwd, project, halt=barrier is not None)

    class PinnedDoor(peer.PeerDoorClient):
        def request(self, frame, timeout=None):
            # The client opens a new socket *after* preflight. Pin that
            # socket before the one irreversible request, not its reply.
            pin = peer_guard.welcome(root, self)
            if frame["t"] == "peer-rpc" and not ready(pin):
                raise ValueError("peer-no-longer-ready")
            return super().request(frame, timeout)

    peer.PeerDoorClient = PinnedDoor
    os.environ["CLAUDE_CODE_SESSION_ID"] = caller
    name = "probe-" + uuid.uuid4().hex[:8]
    mode = "auto" if barrier is not None else "default"
    args = s.build_parser().parse_args(["spawn", name, "Synthetic open.", "--on", machine, "--cwd", cwd,
                                        "--permission-mode", mode])
    s.normalize_spawn_args(args)
    with contextlib.redirect_stdout(io.StringIO()):
        track = {}
        out = peer.spawn_on(args, track=track, target_ref=ref)
    if (out["machine"], out["project"]["id"], out["cwd"], out["alias"]) != (machine, project, cwd, name):
        raise ValueError("wrong-spawn")
    # Keep the real setup claim here, never take an arbitrary query/stop
    # target from the controller. It belongs only to this connection.
    from observe import proof
    proof.write(root / ("issued-" + caller), dict(caller=caller, barrier=barrier, link=peer_guard.verify(root)["link"]["connection"],
                opId=track["op_id"], opCreated=track["op_created"], result=out))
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
    elif sys.argv[1] == "ready":
        wait_ready(*sys.argv[2:])
    elif sys.argv[1] == "on":
        print(json.dumps(on(*sys.argv[2:])))
    elif sys.argv[1] == "cleanup":
        wake_engine.stop_all(os.environ["WAKE_ENGINE_STATE"])
    elif sys.argv[1] == "spawn":
        print(json.dumps(run(sys.argv[2])))
    else:
        print(json.dumps(check(*sys.argv[2:])))
