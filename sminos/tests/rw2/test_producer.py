"""X2 across the real process boundary. Endpoint is a stand-in, never the user's."""
import json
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


class Machine(unittest.TestCase):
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
                                  env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.close)
        self.seq = 0
        self.args = dict(version=contract.VERSION, catalog=contract.catalog(), userData=str(self.profile),
                         claudeConfigDir=str(self.config), sminosHome=str(self.home),
                         member="mem-1", machine="testhost", rl10Path=self.ep.rl10_path())

    def bind(self):
        self.ep = endpoint_standin.Endpoint(str(self.profile / "mawsd" / "endpoint"))
        self.ep.start()
        self.addCleanup(self.ep.stop)

    def close(self):
        self.p.stdin.close()
        try:
            self.assertEqual(self.p.wait(20), 0)
        finally:
            self.p.stdout.close()
        self.assertFalse(self.wrong.hellos)
        self.assertEqual([p.name for p in self.poison.iterdir()], ["endpoint"])

    def ask(self, op, fails=False, **fields):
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

    def arm(self, name, hold=None, path="macos/relay/quick"):
        self.barrier = uuid.uuid4().hex + ":A/" + name + ":" + path + "#2"
        self.ask("arm", barrier=self.barrier, engine=self.engine, hold=hold)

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

    def message(self, kind, sub=None):
        return self.ep.wait(lambda f: f["t"] == "session" and f["message"]["kind"] == kind
                            and f["message"].get("sub") == sub and f["message"]["session"] == self.engine,
                            timeout=20)["message"]

    def finish(self):
        answer = self.ask("finish", barrier=self.barrier)["executor"]
        self.assertEqual(answer["barrier"], self.barrier)
        self.assertNotIn(self.engine, json.dumps(answer))
        self.assertNotIn(contract.record(2, 0)[:-1], json.dumps(answer))
        return answer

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

    def test_reject_ambient_or_inconsistent_bindings(self):
        for extra in ({"catalog": {}}, {"version": "future"}, {"rl10Path": None},
                      {"sminosHome": str(self.poison)}, {"rl10Path": self.wrong.rl10_path()},
                      {"claudeConfigDir": str(self.poison)}):
            error = self.ask("start", fails=True, **{**self.args, **extra})
            self.assertRegex(error["error"], "^[a-z-]+$")
        self.assertFalse(self.ep.hellos)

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
