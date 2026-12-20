"""Inside the actor's scratch environment. No control-pipe time enters the peer clock."""
import contextlib
import io
import json
import os
from pathlib import Path
import signal
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import spawn
import peer_guard
import sminos_peer as peer
from observe import proof

s = spawn.s
root = Path(os.environ["RW2_ROOT"])


def need(ok):
    if not ok:
        raise ValueError("unmatched-operation")


def audit(slot, engine):
    """Confirmation independent of the RPC response, not a new effect timestamp."""
    pin = peer_guard.target(root)
    need(pin["link"]["connection"] == slot["link"] and pin["project"] == slot["project"])
    record = s.threads_module().thread_of_strictly(engine)
    need(record and record["thread"] == record["current"] == engine)
    ended = s.threads_module().record_ended(record)
    if slot["action"] in ("spawn", "busy-query"):
        need(not ended)
        spawn.check(engine, slot["alias"])
    else:
        need(ended == (slot["action"] == "retire") and s.process_holds(engine) == (False, True)
             and not spawn.wake_engine.owned_pid(engine))


def invoke(slot, blocker):
    caller, target = slot["caller"], slot["target"]
    cwd, project, machine = slot["cwd"], slot["project"], slot["machine"]
    op = slot["busyId"] if blocker else slot["opId"]
    alias = slot["blocker"] if blocker else slot["alias"]
    action = "spawn" if blocker else slot["action"]
    created = slot["opCreated"]
    os.environ["CLAUDE_CODE_SESSION_ID"] = caller
    pin = peer_guard.verify(root)
    need(pin["link"]["connection"] == slot["link"] and pin["identity"]["ref"] == slot["source"])
    calls = []

    class Door(peer.PeerDoorClient):
        def _send(self, frame):
            if frame["t"] != "peer-hello":
                self.expected = frame["id"]
            return super()._send(frame)

        def request(self, frame, timeout=None):
            need(peer_guard.welcome(root, self) == pin and frame["targetRef"] == target and frame["opId"] == op
                 and frame["opCreated"] == created and spawn.directory(machine, target, cwd, project)
                 and peer_guard.published(root, caller, pin))
            calls.append(frame["t"])
            answer = super().request(frame, timeout)
            need(answer.get("t") == "peer-result" and answer.get("id") == self.expected
                 and answer.get("opId") == op and answer.get("targetRef") == target)
            return answer

    peer.PeerDoorClient = Door
    dispatch = peer._dispatch

    def pinned_stop(name, args, pid, sid, identity, timeout):
        # stop_remote, unlike spawn_on, chooses its own id. Substitute only
        # that precommitted correlation tuple, never its resolved target.
        need(name == "peer.stop" and identity["target_ref"] == target and pid == project and sid == caller)
        return dispatch(name, args, pid, sid, dict(identity, op_id=op, op_created=created), timeout)

    if action in ("stop", "retire", "busy-stop"):
        peer._dispatch = pinned_stop

    class Deadline(BaseException):
        pass

    def expired(*_):
        raise Deadline()

    signal.signal(signal.SIGALRM, expired)
    seat, mark, status = None, None, "failed"
    start = time.monotonic_ns()
    signal.setitimer(signal.ITIMER_REAL, 60)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            if action == "spawn":
                args = s.build_parser().parse_args(["spawn", alias, "Synthetic open.", "--on", machine,
                                                   "--cwd", cwd, "--permission-mode", "default"])
                s.normalize_spawn_args(args)
                out = peer.spawn_on(args, op_id=op, op_created=created, target_ref=target)
                need(out["machine"] == machine and out["project"]["id"] == project and out["cwd"] == cwd
                     and out["alias"] == alias and str(uuid.UUID(out["session"])) == out["session"]
                     and out["session"] == out["seat"] and out["session"] != caller and not out.get("not_carried"))
                seat = dict(engine=out["session"], alias=alias)
            elif action == "busy-query":
                state, answer, *_ = peer.recover_peer_op(target, op, created)
                need(state == "done" and answer == slot["prior"] and len(json.dumps(answer).encode()) >= 256)
            else:
                engine = slot["engine"]
                out = peer.stop_remote(machine, slot["mode"], engine, thread_id=engine, project=project,
                                       caller_session=caller)
                need(out["machine"] == machine and out["session"] == engine == out["thread"]
                     and out["alias"] == alias and out["mode"] == slot["mode"] and out["purged"] is False)
        need(calls)
        mark, status = time.monotonic_ns(), "ok"
    except Deadline:
        status = "timeout"
    except (Exception, SystemExit):
        pass
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    elapsed = ((mark or time.monotonic_ns()) - start + 999999) // 1000000
    return dict(barrier=slot["barrier"], opId=op, end=elapsed, outcome=status, seat=seat if mark else None,
                contacted=bool(calls), retries=max(0, len(calls)-1))


if __name__ == "__main__":
    slot = proof.load(root / "rpc-arm")
    if sys.argv[1] == "audit":
        audit(slot, sys.argv[2])
    else:
        print(json.dumps(invoke(slot, sys.argv[1] == "busy")))
