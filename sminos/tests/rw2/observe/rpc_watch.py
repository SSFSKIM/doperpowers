"""Observe only the armed peer, on the exact provider connection. No frame injection."""
import time

import proof


def install(u, root):
    dispatch = u.Link.dispatch
    claim = u.rpc.Ledger.claim
    record = u.rpc.Rpcs.record
    query = u.rpc.Rpcs.query
    # One fresh controller and one armed target per slot. A prior setup
    # spawn is deliberately not a receive/admit mark for the priced action.
    operations = {}

    def stamp(slot, name, at=None):
        proof.mark(root, {"trace": slot["trace"]}, name, at=at)

    def observe(link, frame, stream):
        kind = frame.get("t")
        body = frame.get("rpc") if kind == "rpc" else frame if kind == "query" else None
        if isinstance(body, dict) and body.get("peer") and body.get("opId"):
            at = time.monotonic_ns()
            conn = stream.conn
            op = u.rpc.scope_op(body["opId"], body["peer"])
            args = body.get("args", {})
            if body.get("rpc") == "peer.spawn":
                # A later query may only concern an actual setup spawn
                # by this caller on this generation, not a supplied key.
                proof.write(root / ("from-" + proof.digest(op)), dict(
                    caller=(args.get("by") or {}).get("session"), created=body.get("opCreated"),
                    mode=args.get("permission_mode"), link=conn.source["connection"]), once=True)
            slot = proof.load(root / "rpc-arm")
            if slot and body["peer"] == slot["source"] and body["opId"] in (slot["opId"], slot["busyId"]):
                blocker = body["opId"] == slot["busyId"]
                action = "spawn" if blocker else slot["action"]
                if action != "busy-query" and kind == "query":
                    return dispatch(link, frame, stream)  # a recovery read is not another action
                valid = (conn.provider and conn.source["connection"] == slot["link"] and
                         body.get("opCreated") == slot["opCreated"])
                if action == "busy-query":
                    valid = valid and kind == "query"
                elif action == "spawn":
                    alias = slot["blocker"] if blocker else slot["alias"]
                    valid = (valid and body.get("rpc") == "peer.spawn" and args.get("alias") == alias
                             and args.get("cwd") == slot["cwd"] and args.get("permission_mode") == "default"
                             and (args.get("by") or {}).get("session") == slot["caller"])
                else:
                    valid = (valid and body.get("rpc") == "peer.stop" and body.get("project") == slot["project"]
                             and args == dict(mode=slot["mode"], session=slot["engine"], thread=slot["engine"]))
                if not valid or op in operations:
                    stamp(slot, "invalid")
                else:
                    operations[op] = slot, blocker
                    stamp(slot, "blocker" if blocker else "receive", at)
        return dispatch(link, frame, stream)

    def admitted(ledger, op, entry):
        took = claim(ledger, op, entry)
        if took and op in operations and not entry.get("tombstone"):
            slot, blocker = operations[op]
            stamp(slot, "busy-admit" if blocker else "admit")
        return took

    def completed(rpcs, op, outcome):
        # Taken before the result can go back up the link. The controller
        # separately audits the durable outcome and actual process/thread.
        if op in operations and outcome.get("state") == "done":
            slot, blocker = operations[op]
            stamp(slot, "busy-effect" if blocker else "effect")
        return record(rpcs, op, outcome)

    def lookup(rpcs, op, op_created=None, peer=None):
        answer = query(rpcs, op, op_created, peer)
        matched = operations.get(u.rpc.scope_op(op, peer))
        if matched and matched[0]["action"] == "busy-query" and not matched[1]:
            slot = matched[0]
            if answer.get("state") == "done" and answer.get("outcome") == slot["prior"]:
                stamp(slot, "snapshot")
        return answer

    u.Link.dispatch = observe
    u.rpc.Ledger.claim = admitted
    u.rpc.Rpcs.record = completed
    u.rpc.Rpcs.query = lookup
