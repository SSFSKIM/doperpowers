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
    calls, violations = [], []
    status = "failed"

    class Unconfirmed(Exception):
        pass

    def invalid(violation):
        nonlocal status
        status = "unknown"
        violations.append(violation)
        raise ValueError("invalid-peer-answer")

    def check_target(ok):
        if not ok:
            invalid("wrong-target")

    class Door(peer.PeerDoorClient):
        def _send(self, frame):
            if frame["t"] != "peer-hello":
                self.expected = frame["id"]
            return super()._send(frame)

        def request(self, frame, timeout=None):
            nonlocal status
            need(peer_guard.welcome(root, self) == pin)
            check_target(frame["targetRef"] == target)
            need(frame["opId"] == op and frame["opCreated"] == created)
            try:
                ready = spawn.directory(machine, target, cwd, project)
            except spawn.TargetChanged:
                invalid("wrong-target")
            # Don't send or count an unverified request. Losing readiness
            # before a query tells us nothing about the original invocation.
            if not ready or not peer_guard.published(root, caller, pin):
                raise Unconfirmed()
            first = "peer-query" if action == "busy-query" else "peer-rpc"
            if not calls and frame["t"] != first:
                invalid("false-state")
            if calls and frame["t"] not in ("peer-query", "peer-tombstone"):
                invalid("duplicate")
            calls.append(frame["t"])
            # Once dispatched, silence isn't a refusal. A recovery query
            # can later prove a terminal result; retain every actual call.
            status = "unknown"
            answer = super().request(frame, timeout)
            if answer.get("t") != "peer-result":
                invalid("false-state")
            if answer.get("id") != self.expected or answer.get("opId") != op:
                invalid("replay")
            check_target(answer.get("targetRef") == target)
            state = answer.get("state")
            outcome = answer.get("outcome")
            if isinstance(outcome, dict) and outcome.get("state") == "done" and state != "done":
                invalid("false-state")
            if state == "refused":
                status = "refused"
            elif state == "failed" or (state == "tombstoned" and answer.get("ok") is True):
                status = "failed"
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

    recover = peer.recover_peer_op

    def recovery(*args, **kwargs):
        nonlocal status
        response = recover(*args, **kwargs)
        # A failed operation and a failed attempt to learn its outcome
        # are different; trust the client's typed resolution, not stderr.
        state, body, *_ = response
        if state == "refused":
            status = "refused"
        elif state == "not-executed" or (state == "done" and body.get("state") == "failed"):
            status = "failed"
        elif state == "unknown":
            status = "unknown"
        return response

    peer.recover_peer_op = recovery

    class Deadline(BaseException):
        pass

    def expired(*_):
        raise Deadline()

    signal.signal(signal.SIGALRM, expired)
    seat, mark = None, None
    start = time.monotonic_ns()
    signal.setitimer(signal.ITIMER_REAL, 60)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            if action == "spawn":
                args = s.build_parser().parse_args(["spawn", alias, "Synthetic open.", "--on", machine,
                                                   "--cwd", cwd, "--permission-mode", "default"])
                s.normalize_spawn_args(args)
                out = peer.spawn_on(args, op_id=op, op_created=created, target_ref=target)
                check_target(out["machine"] == machine and out["project"]["id"] == project and out["cwd"] == cwd
                             and out["alias"] == alias and str(uuid.UUID(out["session"])) == out["session"]
                             and out["session"] == out["seat"] and out["session"] != caller)
                if out.get("not_carried"):
                    invalid("false-state")
                seat = dict(engine=out["session"], alias=alias)
            elif action == "busy-query":
                state, answer, *_ = peer.recover_peer_op(target, op, created)
                if state != "done" or answer.get("state") != "done":
                    raise Unconfirmed()
                check_target(answer == slot["prior"])
                if len(json.dumps(answer).encode()) < 256:
                    invalid("false-state")
            else:
                engine = slot["engine"]
                out = peer.stop_remote(machine, slot["mode"], engine, thread_id=engine, project=project,
                                       caller_session=caller)
                check_target(out["machine"] == machine and out["session"] == engine == out["thread"]
                             and out["alias"] == alias)
                if out["mode"] != slot["mode"] or out["purged"] is not False:
                    invalid("false-state")
        need(calls)
        # A successful recovery must be a read of this exact claim. A
        # tombstone race isn't the same workload, even if it finds a winner.
        if any(kind != "peer-query" for kind in calls[1:]):
            status = "unknown"
            raise Unconfirmed()
        mark, status = time.monotonic_ns(), "ok"
    except Deadline:
        status = "timeout"
    except (KeyError, TypeError, ValueError, AttributeError):
        if calls and not violations:
            violations.append("false-state")
            status = "unknown"
    except (OSError, peer.PeerDoorError, SystemExit, Unconfirmed):
        pass  # keep the last typed resolution, even if the CLI exits
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    elapsed = ((mark or time.monotonic_ns()) - start + 999999) // 1000000
    if elapsed >= 60000:
        status, mark = "timeout", None
    return dict(barrier=slot["barrier"], opId=op, end=elapsed, outcome=status, violations=violations,
                seat=seat if mark else None,
                contacted=bool(calls), retries=max(0, len(calls)-1))


if __name__ == "__main__":
    slot = proof.load(root / "rpc-arm")
    if sys.argv[1] == "audit":
        audit(slot, sys.argv[2])
    else:
        print(json.dumps(invoke(slot, sys.argv[1] == "busy")))
