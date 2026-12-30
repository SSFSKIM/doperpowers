"""X2 across the real process boundary. Endpoint is a stand-in, never the user's."""
import hashlib
import json
import socket
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

import contract

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import endpoint_standin


class Fixture(unittest.TestCase):
    def setUp(self):
        def scratch(prefix):
            tmp = tempfile.TemporaryDirectory(prefix=prefix, dir="/tmp")
            self.addCleanup(tmp.cleanup)
            return Path(tmp.name).resolve()
        self.home, self.profile = scratch("mws-"), scratch("maws-rb-")
        self.config = self.profile / "claude-config"
        self.config.mkdir()
        self.poison = scratch("poison-")
        self.wrong = endpoint_standin.Endpoint(str(self.poison / "endpoint"))
        self.wrong.start()
        self.addCleanup(self.wrong.stop)
        self.bind()
        env = dict(PATH=os.environ["PATH"], SMINOS_RL10=self.wrong.rl10_path(),
                   GIT_DIR=str(self.poison / "git"))
        for k in ("HOME", "SMINOS_HOME", "DAEMON_HOME", "MAWS_USER_DATA", "CLAUDE_CONFIG_DIR"):
            env[k] = str(self.poison)
        self.p = subprocess.Popen([sys.executable, "-B", str(HERE / "producer.py")],
                                  env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, start_new_session=True)
        self.addCleanup(self.close)
        self.seq = 0
        self.args = dict(version=contract.VERSION, catalog=contract.catalog(), userData=str(self.profile),
                         claudeConfigDir=str(self.config), sminosHome=str(self.home),
                         member="mem-1", machine="testhost", rl10Path=self.ep.rl10_path())

    def bind(self):
        before = getattr(self, "ep", None)
        self.ep = endpoint_standin.Endpoint(str(self.profile / "mawsd" / "endpoint"))
        if before:
            self.ep.identity = dict(before.identity)  # restart, not re-enrollment
        self.ep.start()
        self.addCleanup(self.ep.stop)

    def close(self):
        import runner
        try:
            self.p.stdin.close()
            self.assertEqual(self.p.wait(20), 0)
        except BaseException:
            # EOF cannot interrupt a request. TERM lets the controller unwind
            # active launchers, then stop its daemon and detached engine jobs.
            runner.stop(self.p, timeout=40, group=True)
            raise
        finally:
            self.p.stdout.close()
        self.assertFalse(self.wrong.hellos)
        self.assertEqual([p.name for p in self.poison.iterdir()], ["endpoint"])

    def ask(self, op, fails=False, **fields):
        if op == "reconnected" or (op == "start" and fields.get("rl10Path")):
            fields.setdefault("endpoint", dict(pid=os.getpid(), build="endpoint-standin"))
        self.seq += 1
        self.p.stdin.write(json.dumps(dict(id=self.seq, op=op, **fields)) + "\n")
        self.p.stdin.flush()
        self.assertTrue(select.select([self.p.stdout], [], [], 35)[0], op)
        line = self.p.stdout.readline()
        self.assertTrue(line, op)
        reply = json.loads(line)
        self.assertEqual(reply.pop("id"), self.seq)
        self.assertEqual(reply.pop("ok"), not fails, (op, reply))
        return reply

    def terminal(self, size="small", remote=True):
        self.ask("start", **(self.args if remote else {**self.args, "rl10Path": None, "member": None}))
        ref = self.ask("terminal", ordinal=2, size=size)
        self.engine, self.project = ref["engine"], ref["project"]
        if remote:
            self.listed()

    def listed(self):
        self.ep.wait_until(lambda: self.ep.members.get(self.engine, {}).get("launch"), timeout=20)
        listing = self.ep.members[self.engine]
        self.assertEqual((listing["lane"], listing["project"]), ("A", self.project))

    def arm(self, name, hold=None, path="macos/relay/quick", fails=False, **sub):
        self.barrier = uuid.uuid4().hex + ":A/" + name + ":" + path + "#2"
        return self.ask("arm", barrier=self.barrier, engine=self.engine, hold=hold, fails=fails, **sub)

    def wait(self, condition):
        until = time.monotonic() + 12
        while time.monotonic() < until:
            info = self.ask("status", barrier=self.barrier)
            if condition(info):
                return info
            time.sleep(.02)
        self.fail(info)

    def subscribe(self):
        sub = endpoint_standin.b64url(os.urandom(16))
        self.ep.send({"t": "subscribe", "session": self.engine, "project": self.project,
                      "sub": sub, "agentId": None})
        return sub

    def unsubscribe(self, sub):
        self.ep.send({"t": "unsubscribe", "project": self.project, "sub": sub})

    def message(self, kind, sub=None):
        return self.ep.wait(lambda f: f["t"] == "session" and f["message"]["kind"] == kind
                            and f["message"].get("sub") == sub and f["message"]["session"] == self.engine,
                            timeout=20)["message"]

    def cursor(self, record):
        # A synthetic client that knows the requested cursor independently
        # of the producer's coverage witness.
        import itertools
        with next(self.config.glob(f"projects/*/{self.engine}.jsonl")).open("rb") as f:
            return json.loads(next(itertools.islice(f, record, None)))["uuid"]

    def finish(self):
        answer = self.ask("finish", barrier=self.barrier)["executor"]
        self.assertEqual(answer["barrier"], self.barrier)
        self.assertNotIn(self.engine, json.dumps(answer))
        self.assertNotIn(contract.record(2, 0)[:-1], json.dumps(answer))
        return answer


class Binding(unittest.TestCase):
    def test_display_build_is_additional_and_exact(self):
        from producer import Invalid, Producer
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            p = Producer()
            p.rl10 = Path(tmp).resolve() / "rl10.json"
            old = dict(pid=1234, build="a" * 16)
            current = dict(old, descriptor="1.2.3+af0bc2")
            def serve(build):
                p.rl10.write_text(json.dumps(dict(pid=1234, build=build, socket=str(p.rl10.with_suffix(".sock")))))
            serve(current["descriptor"])
            self.assertEqual(p.binding(current)["build"], current["descriptor"])
            for wrong in [old, dict(current, pid=1235), dict(current, build=""),
                          dict(current, descriptor="1.2.3+af0bc3"), dict(current, build="endpoint-standin")]:
                with self.assertRaises(Invalid):
                    p.binding(wrong)
            serve(old["build"])
            self.assertEqual(p.binding(old)["build"], old["build"])
            with self.assertRaises(Invalid):
                p.binding(current)


class Machine(Fixture):
    def test_snapshot_gated_separately_from_subscribe_and_send_recovery(self):
        self.terminal()
        self.arm("cold-small", "snapshot")
        sub = self.subscribe()
        self.assertEqual(self.wait(lambda s: s["held"])["snapshots"], 0)
        self.assertFalse(any(f["message"]["kind"] == "snapshot" for f in self.ep.frames("session")))
        self.ask("release", fails=True, barrier=self.barrier + "0")
        self.ask("release", barrier=self.barrier)
        rows = self.message("snapshot", sub)["body"]["rows"]
        self.assertEqual(len(rows), 32)
        self.ask("update", engine=self.engine)
        self.assertIn(contract.record(2, 32)[:-1], json.dumps(self.message("row", sub)))
        info = self.finish()
        self.assertEqual(info["result"], "observed")
        self.assertEqual((info["reads"], info["repeated"]), (1, 0))
        self.assertNotIn("wireBytes", info)
        self.assertEqual(info["hops"], dict(endpoint="standin", daemon="real", uplink="real",
                                            bridge="real", inbox="na"))
        marks = dict(info["marks"])
        for stage in ("receive", "dispatch", "bridgeConnect", "firstSnapshot", "build", "snapshot", "emit"):
            self.assertIn(stage, marks)
        self.assertEqual(list(marks.values()), sorted(marks.values()))
        self.ask("arm", fails=True, barrier=self.barrier, engine=self.engine, hold=None)
        self.arm("lost-reply", "reply")
        action = self.ep.rpc("send", self.project, {"session": self.engine, "text": contract.record(2, 0)})
        self.assertEqual(self.wait(lambda s: s["held"])["entered"], 1)
        self.assertFalse(self.ep.frames("rpc-result"))
        self.ep.stop()
        self.ask("release", barrier=self.barrier)
        self.bind()
        self.ask("reconnected", generation=1)
        self.listed()
        self.ep.send({"t": "rpc", "rpc": action})
        result = self.ep.wait(lambda f: f["t"] == "rpc-result" and f.get("opId") == action["opId"], timeout=15)
        self.assertIn("entered", json.dumps(result))
        self.assertEqual(self.ask("status", barrier=self.barrier)["entered"], 1)
        answer = self.finish()
        self.assertEqual(answer["result"], "entered")
        self.assertTrue({"receive", "admit", "effect"} <= set(dict(answer["marks"])))

    def test_local_only_bridge_bytes(self):
        self.terminal(remote=False)
        self.arm("cold-small", "snapshot", path="local")
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(10)
            sock.connect(str(self.home / "bridge" / (self.engine + ".sock")))
            request = (f"GET /events HTTP/1.1\r\nHost: fixture\r\nX-MAWS-RW-Watch: {uuid.uuid4()}\r\n"
                       "Connection: close\r\n\r\n").encode()
            sock.sendall(request)
            self.wait(lambda s: s["held"])
            self.ask("release", barrier=self.barrier)
            buf = b""
            deadline = time.monotonic() + 10
            while b"\n" not in buf.partition(b"\r\n\r\n")[2]:
                remaining = deadline - time.monotonic()
                self.assertGreater(remaining, 0, "snapshot read timed out")
                sock.settimeout(remaining)
                data = sock.recv(4096)
                self.assertTrue(data, "bridge closed before the snapshot")
                buf += data
            self.wait(lambda s: s["snapshots"])
            answer = self.finish()
            self.assertEqual(answer["wireBytes"], len(request) + len(buf))
            self.assertEqual(answer["hops"], dict(endpoint="na", daemon="na", bridge="real",
                                                   uplink="na", inbox="na"))
            self.assertEqual(answer["result"], "observed")
        self.assertFalse(self.ep.hellos)

    def test_actual_b_member_not_a_terminal(self):
        r = self.ask("start", **self.args)
        engine, app = str(uuid.uuid4()), "app-" + uuid.uuid4().hex
        self.ask("member", engine=engine, app=app, cwd=str(self.poison), fails=True)
        self.ask("member", engine=engine, app=app, cwd=r["cwd"], fails=True)
        sessions = self.config / "sessions"
        sessions.mkdir(exist_ok=True)
        path = sessions / (str(os.getpid()) + ".json")
        path.write_text(json.dumps(dict(pid=os.getpid(), cwd=r["cwd"], kind="interactive", sessionId=engine,
                                        entrypoint="sdk-ts", name=app, nameSource="user")))
        self.ask("member", engine=engine, app=app, cwd=r["cwd"])
        self.ep.wait_until(lambda: self.ep.members.get(engine, {}).get("lane") == "B", timeout=15)
        m = self.ep.members[engine]
        self.assertEqual((m["alias"], m["project"], m["owners"]), (app, r["project"], ["@machine"]))

    def test_unopened_attention_reaches_endpoint_then_settles(self):
        self.terminal()
        self.arm("notice")
        rid = self.ask("request", engine=self.engine)["request"]
        pending = self.message("raised")["body"]
        self.assertEqual((pending["request"], pending["input"]), (rid, {"command": contract.record(2, 0)}))
        info = self.finish()
        self.assertEqual(info["result"], "pending")
        self.assertNotIn("read", dict(info["marks"]))
        self.assertEqual(info["hops"]["daemon"], "real")
        digest = hashlib.sha256(json.dumps(pending["input"], separators=(",", ":")).encode()).hexdigest()
        args = dict(session=self.engine, decision="allow",
                    digest=dict(session=self.engine, request=rid, tool="Bash", input_sha256=digest))
        self.arm("answer")
        self.ep.rpc("decide", self.project, args, member="a"*32)
        settled = self.message("settled")
        self.assertEqual(settled["body"]["request"], rid)
        self.assertEqual(self.finish()["result"], "settled")
        self.assertFalse(any(f["message"]["kind"] == "snapshot" for f in self.ep.frames("session")))

    def test_long_latest_and_running_controls(self):
        self.terminal("long")
        self.arm("cold-long")
        sub = self.subscribe()
        body = self.message("snapshot", sub)["body"]
        self.assertTrue(body["more"])
        for j, row in enumerate(reversed(body["rows"][:32]), 32768-32):
            self.assertIn(contract.record(2, j)[:-1], json.dumps(row))
        self.assertEqual(self.finish()["result"], "observed")
        self.ask("stream", engine=self.engine)
        self.arm("steer")
        self.ep.rpc("steer", self.project, dict(session=self.engine, text=contract.record(2, 0)[:-1]))
        self.assertEqual(self.wait(lambda x: x["entered"])["normalized"], 1)
        self.assertEqual(self.finish()["result"], "steered")
        self.arm("stop")
        action = self.ep.rpc("interrupt", self.project, dict(session=self.engine))
        self.ep.wait(lambda f: f["t"] == "rpc-result" and f.get("opId") == action["opId"], timeout=10)
        self.assertEqual(self.finish()["result"], "interrupted")

    def test_warm_control_only_after_continuity_row(self):
        self.terminal()
        sub = self.subscribe()
        self.message("snapshot", sub)
        self.assertEqual(self.arm("switch", sub=sub), {"reader": "attached"})
        self.ask("update", engine=self.engine)
        self.assertIn(contract.record(2, 32)[:-1], json.dumps(self.message("row", sub)))
        evidence = self.finish()
        self.assertEqual(evidence["result"], "observed")
        self.assertEqual(evidence["reads"], 0)
        self.assertEqual(evidence["hops"]["bridge"], "real")
        self.assertEqual(evidence["hops"]["daemon"], "real")

    def test_open_only_the_spawned_listing(self):
        self.terminal()
        caller = self.engine
        peer = self.ask("peer", ordinal=2)
        self.engine = peer["engine"]
        self.assertNotEqual(self.engine, caller)
        self.listed()
        self.assertEqual(self.ep.members[self.engine]["alias"], peer["alias"])
        self.barrier = uuid.uuid4().hex + ":peer/open:macos/relay/quick#2"
        self.ask("arm", barrier=self.barrier, engine=caller, hold=None, fails=True)
        self.ask("arm", barrier=self.barrier, engine=self.engine, hold=None)
        rows = self.message("snapshot", self.subscribe())["body"]["rows"]
        self.assertEqual(rows[0]["sessionId"], self.engine)
        self.assertIn(contract.record(2,31)[:-1], json.dumps(rows[0]))
        result = self.finish()
        self.assertEqual((result["owner"], result["result"]), ("peer", "observed"))

    @unittest.skipUnless(os.environ.get("RW2_PACED") == "1", "real 53.6 s paced train")
    def test_paced_stream_across_existing_subscription(self):
        self.terminal()
        sub = self.subscribe()
        self.message("snapshot", sub)
        head = uuid.uuid4().hex + ":A/stream:macos/relay/quick#"
        barriers = [head + str(i) for i in range(20, 30)]
        self.ask("armStream", engine=self.engine, barriers=barriers)
        self.ask("emit", engine=self.engine)
        self.ep.wait(lambda f: f["t"] == "session" and f["message"]["kind"] == "row"
                     and f["message"]["sub"] == sub, timeout=75)
        observed = self.ask("finishStream", engine=self.engine)
        self.assertEqual((observed["count"], observed["verified"]), (5360, True))
        self.assertEqual(observed["reader"], sub)
        chunks = [f["message"]["body"]["chunk"]["text"] for f in self.ep.frames("session")
                  if f["message"]["kind"] == "chunk" and f["message"]["sub"] == sub]
        self.assertEqual(chunks, ["00000002%08d" % i for i in range(5360)])
        for expected, executor in zip(barriers, observed["executors"], strict=True):
            self.assertEqual((executor["barrier"], executor["result"]), (expected, "observed"))
            self.assertEqual(executor["hops"]["daemon"], "real")

    def test_reject_ambient_or_inconsistent_bindings(self):
        for extra in ({"catalog": {}}, {"version": "future"}, {"rl10Path": None},
                      {"sminosHome": str(self.poison)}, {"rl10Path": self.wrong.rl10_path()},
                      {"claudeConfigDir": str(self.poison)}):
            error = self.ask("start", fails=True, **{**self.args, **extra})
            self.assertRegex(error["error"], "^[a-z-]+$")
        self.assertFalse(self.ep.hellos)
        # An innocently named configuration root must not redirect new
        # transcripts, presence or the daemon's project registry elsewhere.
        (self.config / "projects").symlink_to(self.poison)
        self.ask("start", fails=True, **self.args)

    def test_supervised_feed_restart_and_eof(self):
        r = self.ask("start", **self.args)
        self.assertEqual(r["generation"], 1)
        self.ep.wait(lambda f: f["t"] == "restated", timeout=8)
        self.assertTrue((self.home / "daemon/feed.sock").is_socket())
        self.assertTrue(Path(r["cwd"]).is_dir())
        self.ep.stop()
        self.bind()
        self.assertEqual(self.ask("reconnected", generation=1), {"generation": 2})
        self.ep.wait(lambda f: f["t"] == "restated", timeout=8)
        self.p.stdin.close()
        self.assertEqual(self.p.wait(20), 0)
        self.assertFalse(Path(r["cwd"]).exists())
        self.assertFalse((self.home / "daemon/feed.sock").exists())


if __name__ == "__main__":
    unittest.main()
