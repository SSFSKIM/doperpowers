"""One isolated CLI or target operation for peer.py. No in-process home swapping."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid


def check(ok, what):
    if not ok:
        raise RuntimeError(what)


def wait_for(read):
    until = time.monotonic() + 10
    while not (result := read()):
        if time.monotonic() >= until:
            raise RuntimeError("missing-witness")
        time.sleep(.01)
    return result


def main(progress):
    # Loaded only by the isolated interpreter in a fresh scratch profile.
    import sminos as s
    import sminos_peer as peer
    import sminos_rpc as rpc
    import sminos_uplink as uplink
    import wake_engine as engine
    from peer import CALLER, TARGET, HUB, org, elapsed

    req = json.load(sys.stdin)
    verb = req["verb"]
    state = Path(os.environ["WAKE_ENGINE_STATE"])
    sid = req.get("sid")
    if req.get("caller"):
        os.environ["CLAUDE_CODE_SESSION_ID"] = req["caller"]
    if verb == "cleanup":
        engine.stop_all(str(state))
        return {}
    if verb == "setup":
        subprocess.run(["git", "init", "-q"], check=True)
        subprocess.run(["git", "remote", "add", "origin", "git@example.invalid:test/alpha.git"], check=True)
        project = {"project": "proj-alpha", "name": "alpha"}
        if req["remote"]:
            project["hub"] = HUB
            s.write_json(s.sibling_module("sminos_rl10").identity_path(), {
                "org": HUB["org"], "hub": HUB["url"], "name": req["machine"],
                "ref": CALLER if req["machine"] == "mac-a" else TARGET, "former": {},
                "enrolled": s.now(), "cutover": s.now(), "build": "fixture"})
            uplink.keep_org(org(), {"org": HUB["org"], "hub": HUB["url"]})
        s.write_json(".smns", project)
        s.sibling_module("sminos_policy").write({"ceiling": "auto"})
        return {}

    project = s.resolve_project(os.getcwd())
    check(project.id == "proj-alpha", "project")
    if verb == "directory":
        return {"hosts": s.sibling_module("sminos_agent_threads").hosts_view(req["caller"])}
    marks = []
    start = time.monotonic_ns()

    def mark(name):
        marks.append([name, elapsed(start)])
        if req.get("progress") or (verb == "delivery" and req["kind"] == "deliver"):
            # A worker can time out after admission or a verified effect.
            print(json.dumps(evidence()), file=progress, flush=True)

    def evidence(**more):
        return dict(barrier=req["barrier"], marks=marks, **more)

    if verb == "delivery" and req["kind"] != "held":
        mark("receive")
    for event in req.get("events", []):
        check(s.sibling_module("sminos_hublog").append_verbatim(project, event) == "appended", "mirror")
    if verb == "mirror":
        return {}

    def seat(session, stopped=False, ended=False):
        s.forget_caches()
        t = s.threads_module()
        record = t.thread_of_strictly(session)
        check(record and record["thread"] == session and t.record_ended(record) == ended, "thread")
        check(s.process_holds(session) == (not stopped, True), "process")
        if not stopped:
            check(s.live_now(session), "inbox")
        return {"live": not stopped, "ended": ended}

    if verb == "project":
        mark("receive")
        if req["remote"]:
            check(uplink.keep_org(req["org"], {"org": HUB["org"], "hub": HUB["url"]}), "projection")
            check(s.org_strictly()["machines"] == req["org"]["machines"], "presence")
        else:
            check(s.sibling_module("sminos_agent_threads").daemon_runs(), "local-presence")
        mark("snapshot")
        return evidence()

    if verb == "rpc":
        frame = req["frame"]
        check(frame["targetRef"] == TARGET, "target")
        op = frame["opId"]
        r = rpc.Rpcs("mac-b")
        mark("receive")
        if frame["t"] == "peer-rpc":
            # Observe the actual durable claim, not a relay acknowledgement.
            claim = r.ledger.claim

            def claimed(key, entry):
                ok = claim(key, entry)
                if ok and key == rpc.scope_op(op, CALLER):
                    mark("admit")
                return ok

            r.ledger.claim = claimed
            r.receive(dict(frame, peer=CALLER, machine="mac-b", created=s.now(ms=True),
                           nonce=uuid.uuid4().hex), None)

            def completed():
                r.take()
                view = r.query(op, peer=CALLER)
                return view if view["state"] != "in-progress" else None

            view = wait_for(completed)
        else:
            check(frame["t"] == "peer-query", "unexpected-query")
            view = r.query(op, peer=CALLER)
        check(view["state"] == "done", "rpc-result")
        result = view["outcome"]["result"]
        sid = result["session"]
        if frame["t"] == "peer-query":
            mark("snapshot")
            diag = {}
        else:
            mode = frame["args"].get("mode")
            check(result["machine"] == "mac-b" and result.get("mode") == mode, "wrong-machine")
            if mode:
                check(sid == frame["args"]["session"] == result["thread"], "wrong-stop")
            else:
                check(result["project"]["id"] == project.id and result["cwd"] == os.getcwd(), "wrong-spawn")
            diag = seat(sid, bool(mode), mode == "retire")
            mark("effect")
        reply = dict(view, t="peer-result", id=frame["id"], opId=op, targetRef=TARGET)
        return evidence(reply=reply, diag=diag)

    if verb == "spawn":
        parser = s.build_parser()
        a = parser.parse_args(["spawn", req["alias"], req["task"]])
        s.normalize_spawn_args(a)
        if req["remote"]:
            a.on = "mac-b"
            track = {}
            out = peer.spawn_on(a, track=track)
            check(out["machine"] == a.on and out["alias"] == a.alias, "spawn-response")
            return {"sid": out["session"], "claim": {k: track[k] for k in ("op_id", "op_created", "target_ref")}}
        mark("receive")
        # Local control: first actual launcher invocation, after preflight.
        launch = s.run_claude_bg

        def admitted(*args, **kwargs):
            mark("admit")
            return launch(*args, **kwargs)

        s.run_claude_bg = admitted
        sid = s.spawn_here(a)["session"]
        diag = seat(sid)
        mark("effect")
        return evidence(sid=sid, diag=diag)

    if verb == "joined":
        return {"events": [e for e in s.log_read(project) if s.writer_session(e["writer"]) == sid]}
    if verb == "stop":
        if not req["remote"]:
            mark("receive")
            fn = "_halt_pinned" if req["mode"] == "halt" else "_retire_one"
            stop = getattr(s, fn)

            def admitted(*args, **kwargs):
                mark("admit")
                return stop(*args, **kwargs)

            setattr(s, fn, admitted)
        s.main(["stop-thread", "--mode", req["mode"], "@" + sid[:8]])
        if req["remote"]:
            return {}
        diag = seat(sid, True, req["mode"] == "retire")
        mark("effect")
        return evidence(diag=diag)
    if verb == "query":
        if req["remote"]:
            status, view = peer.recover_peer_op(**req["claim"])
            check(status == "done" and view["result"]["session"] == sid, "query")
        else:
            mark("receive")
            view = s.reload_seat(sid)
            check(view and view["current"] == sid, "lookup")
            mark("snapshot")
        check(len(json.dumps(view).encode()) >= 256, "short-result")
        return evidence()

    if verb == "append":
        e = s.record_message(project, sid, "child", "caller", "", req["text"], req["mid"], deliver=False)
        check(e["seq"] and s.writer_session(e["writer"]) == req["caller"], "append")
        return {"event": e}
    if verb == "restart":
        previous = s.running_now(sid)["pid"]
        subprocess.run(["claude", "stop", sid[:8]], check=True, capture_output=True, timeout=10)
        check(s.process_holds(sid) == (False, True), "sender-still-running")
        subprocess.run(["claude", "--bg", "--resume", sid], check=True, capture_output=True, timeout=10)
        check(s.live_now(sid) and s.running_now(sid)["pid"] != previous, "sender-not-restarted")
        matches = [e for e in s.log_read(project) if e.get("msg_id") == req["mid"]]
        check(len(matches) == 1 and s.writer_session(matches[0]["writer"]) == sid, "missing-request")
        return {}
    if verb == "recover":
        matches = [e for e in s.log_read(project) if e.get("msg_id") == req["mid"]]
        check(len(matches) == 1 and s.writer_session(matches[0]["writer"]) == sid, "missing-reply")
        return {"reply": matches[0]}
    if verb == "release":
        s.records_module().set_controller(sid, "B")
        s.main(["release", sid])
        check(s.release_module().mark_of(sid), "missing-release")
        subprocess.run(["claude", "stop", sid[:8]], capture_output=True, check=True, timeout=10)
        check(s.process_holds(sid) == (False, True), "still-running")
        return {}
    if verb == "reacquire":
        release = s.release_module()
        s.deliver_next(project, s.member_row(project, sid))
        held = release.listing()["held"]
        check(len(held) == 1 and held[0]["session"] == sid and
              not s.reply_to(sid, req["mid"])[0] and not s.live_now(sid), "not-held-for-owner")
        subprocess.run(["claude", "--bg", "--resume", sid], capture_output=True, check=True, timeout=10)
        check(s.live_now(sid), "did-not-reacquire")
        for _ in range(2):
            s.deliver_next(project, s.member_row(project, sid))
            release.project_pass(project, s.view_of(project, titles=False))
        wait_for(lambda: s.reply_to(sid, req["mid"])[0])
        entries = (state / "inputs" / sid).read_bytes().count(req["mid"].encode())
        return dict(held=len(held), entries=entries, owedAfter=len(release.listing()["held"]),
                    cleared=release.holding(sid) is None)
    if verb == "delivery":
        kind, mid = req["kind"], req["mid"]
        held = kind == "held"
        if held:
            (state / "fail-job").touch()
        member = s.member_row(project, sid)
        check(member and member.local, "recipient")
        events = [e for e in s.log_read(project) if e.get("msg_id") == mid]
        check(len(events) == 1 and events[0]["to"][0]["session"] == sid, "wrong-event")
        event = events[0]
        if kind == "return":
            check(s.writer_session(event["writer"]) == req["responder"] and
                  event["text"] == "reply to " + req["original"], "uncorrelated-reply")
        push = s.holder_push

        def admitted(*args, **kwargs):
            if not held:
                mark("admit")
            return push(*args, **kwargs)

        s.holder_push = admitted
        result = s.deliver_next(project, member)
        if result.get("gated"):
            # The endpoint stand-in permits this exact synthetic pair. Use
            # the real reach gate's checks, single-use permit and settlement.
            check(result["gated"] == [event], "wrong-gate")
            delivered = s.deliver_reach(project, member, event, "deliver") in s.PUSHED
        else:
            delivered = result["delivered"] == 1
        if held:
            mark("audit")
            debt = s.delivered_load_strict(project, sid)[event["writer"]]
            check(debt.get("held") and not debt.get("attempts") and result["pending"] == 1, "not-owed")
            check(not s.reply_to(sid, mid)[0] and s.process_holds(sid) == (False, True), "entered-held")
            mark("verified")
            return evidence(diag={"owed": result["pending"], "entries": 0}, receipt=[mid, sid, "held"])

        check(delivered, "not-delivered")
        if kind == "deliver":
            mark("submitted")
        wait_for(lambda: s.reply_to(sid, mid)[0])
        inputs = (state / "inputs" / sid).read_bytes()
        entries = [r for r in s.transcript_rows(sid) if r.get("origin", {}).get("kind") == "peer"
                   and ("id=" + mid + "]") in str(r["message"]["content"])]
        check(len(entries) == 1 and event["text"] in entries[0]["message"]["content"], "wrong-entry")
        check(inputs.count(mid.encode()) == 1, "wrong-inbox")
        diag = {"entries": len(entries)}
        if kind == "wake":
            calls = [json.loads(line)["argv"] for line in (state / "calls.log").read_text().splitlines()]
            diag["resumes"] = sum(c == ["--bg", "--resume", sid] for c in calls)
            check(diag["resumes"] == 1 and s.live_now(sid), "wake-count")
        if kind == "deliver":
            mark("entered")
        elif kind != "return":
            mark("effect")
        if kind in ("return", "wake"):
            return evidence(diag=diag, inboxBytes=len(inputs), receipt=[mid, sid, "entered"])
        reply = wait_for(lambda: s.reply_to(sid, mid)[1])
        check(reply == "reply to " + mid, "wrong-answer")
        # A scripted peer explicitly sends the synthetic answer back. Transcript
        # output alone is not evidence the invoking peer received anything.
        os.environ["CLAUDE_CODE_SESSION_ID"] = sid
        answer = s.record_message(project, req["caller"], "caller", "child", "", reply, req["replyId"], deliver=False)
        if kind == "deliver":
            mark("effect")
        return evidence(diag=diag, reply=answer, inboxBytes=len(inputs))
    raise ValueError("unsupported-operation")


def isolated():
    progress = sys.stdout
    with contextlib.redirect_stdout(io.StringIO()):
        result = main(progress)
    print(json.dumps(result))
