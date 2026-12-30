"""Exercise the fixture through the real bridge socket, not its mod handlers."""
import http.client
import json
import os
from pathlib import Path
import queue
import socket
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

from contract import record
from terminal import Terminal


class TerminalTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.env = dict(HOME=str(self.root), SMINOS_HOME=str(self.root / "s"),
                        CLAUDE_CONFIG_DIR=str(self.root / "engine"), PATH=os.environ["PATH"])
        self.events = queue.Queue()

    def start(self, size="small", hold=None):
        t = Terminal(self.env, str(self.root), str(uuid.uuid4()), 17, size,
                     lambda name, facts: self.events.put((name, facts)))
        self.addCleanup(t.close)
        if hold:
            t.arm(hold)
        t.start()
        return t

    def event(self, name, facts=None):
        self.assertEqual(self.events.get(timeout=5), (name, facts or {}))

    def request(self, t, url, body=None):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(10)
            s.connect(t.sock)
            c = http.client.HTTPConnection("bridge")
            c.sock = s
            c.request("GET" if body is None else "POST", url, body=json.dumps(body) if body else None)
            res = c.getresponse()
            if url.startswith("/events"):
                self.assertEqual(res.status, 200)
                self.addCleanup(res.close)
                return res
            with res:
                return res.status, json.loads(res.read())

    def command(self, t, **body):
        status, result = self.request(t, "/command?wait=8000", {"launch": t.launch, **body})
        self.assertEqual(status, 200)
        return result

    def snapshot(self, t):
        return json.loads(self.request(t, "/events").readline())

    def test_sized_transcript_cuts_and_following_update(self):
        for size, count in (("small", 32), ("long", 32768)):
            t = self.start(size)
            with open(t.path) as f:
                for j in range(count):
                    row = json.loads(next(f))
                    text = row["message"]["content"]
                    self.assertEqual(text if isinstance(text, str) else text[0]["text"], record(17, j))
                self.assertIsNone(next(f, None))
            stream = self.request(t, "/events")
            self.assertEqual(json.loads(stream.readline())["cut"], {"main": row["uuid"]})
            t.update()
            self.event("update")
            with open(t.path, "rb") as f:
                f.seek(-2048, os.SEEK_END)
                last = json.loads(f.readlines()[-1])
            text = last["message"]["content"]
            self.assertEqual(text if isinstance(text, str) else text[0]["text"], record(17, count))
            self.assertEqual(json.loads(stream.readline())["uuid"], last["uuid"])

    def test_first_resync_not_inferred_from_a_live_socket(self):
        t = self.start(hold="snapshot")
        self.assertFalse(self.request(t, "/status")[1]["ready"])
        rid = t.request()
        t.release()
        self.assertTrue(self.request(t, "/status")[1]["ready"])
        snap = self.snapshot(t)
        self.assertIn("main", snap["cut"])
        self.assertEqual([r["request"] for r in snap["pending"]], [rid])

    def test_unopened_client_can_decide_exact_pending_request_once(self):
        t = self.start()
        t.request()
        self.event("raised")
        self.assertEqual(self.request(t, "/status")[1]["subscribers"], 0)
        raised, = self.request(t, "/requests")[1]["pending"]
        self.assertEqual((raised["tool"], raised["input"]), ("Bash", {"command": record(17, 0)}))
        body = {"by": "cli", "behavior": "allow", "launch": t.launch}
        self.assertEqual(self.request(t, "/requests/other/decision", body)[0], 404)
        route = "/requests/" + raised["request"] + "/decision"
        self.assertEqual(self.request(t, route, body)[0], 200)
        self.event("answered")
        self.assertEqual(self.request(t, route, body)[0], 409)
        snap = self.snapshot(t)
        self.assertFalse(snap["pending"])
        settled, = snap["settled"]
        self.assertEqual((settled["request"], settled["outcome"], settled["by"]), (raised["request"], "allow", "cli"))

    def test_hold_only_the_reply_after_real_delivery_and_no_second_entry_for_repeat(self):
        pool = ThreadPoolExecutor()
        self.addCleanup(pool.shutdown)
        t = self.start()
        key = {"writer": "rl10-send", "seq": 1}
        cmd = {"op": "deliver", "text": record(17, 0), "key": key, "rpc": "trial"}
        stream = self.request(t, "/events?only=delivered")
        stream.readline()
        t.arm("reply")
        reply = pool.submit(self.command, t, **cmd)
        self.event("admitted")
        self.event("entered", {"action": "send", "normalized": False})
        self.event("held")
        delivered = [json.loads(stream.readline()) for _ in range(2)]
        self.assertEqual([(e["key"], e["outcome"]) for e in delivered], [(key, "submitted"), (key, "entered")])
        rows = Path(t.path).read_text().splitlines()
        last = json.loads(rows[-1])
        self.assertEqual((last["uuid"], last["message"]), (delivered[1]["uuid"],
                         {"role": "user", "content": cmd["text"]}))
        self.assertFalse(reply.done())
        t.release()
        self.assertTrue(reply.result(5)["result"]["submitted"])
        self.assertTrue(self.command(t, **cmd)["result"]["duplicate"])
        self.assertEqual(len(Path(t.path).read_text().splitlines()), len(rows))
        self.assertTrue(self.events.empty())

    def test_stream_cuts_over_from_chunks_to_one_identical_transcript_row(self):
        t = self.start()
        stream = self.request(t, "/events?only=chunk,block-row")
        seed = json.loads(stream.readline())["cut"]["main"]
        t.arm("stream")
        for gap in (0, 2):
            with self.assertRaises(ValueError):
                t.chunk(gap)
        expected = ""
        for index in range(4):
            if index:
                t.chunk(index)
            self.event("chunk", {"index": index})
            chunk = json.loads(stream.readline())
            text = "00000017%08d" % index
            self.assertEqual((chunk["chunkIndex"], chunk["chunk"]["text"]), (index, text))
            expected += text
        self.assertEqual(self.snapshot(t)["streaming"][0]["blocks"][0]["text"], expected)
        t.end_stream()
        with self.assertRaises(ValueError):
            t.chunk(4)
        block = json.loads(stream.readline())
        rows = Path(t.path).read_text().splitlines()
        self.assertEqual(len(rows), 33)
        last = json.loads(rows[-1])
        self.assertEqual((last["parentUuid"], last["uuid"]), (seed, block["uuid"]))
        self.assertEqual(last["message"]["content"], [{"type": "text", "text": expected}])
        final = self.snapshot(t)
        self.assertEqual((final["streaming"], final["turns"], final["cut"]), ([], [], {"main": last["uuid"]}))

    def test_peer_key_cannot_witness_a_human_delivery(self):
        t = self.start()
        for key in ({"writer": "peer/" + str(uuid.uuid4()), "seq": 1}, {}, {"writer": "rl10-send", "seq": True}):
            self.assertFalse(self.command(t, op="deliver", key=key, text=record(17, 0))["ok"])
        self.assertTrue(self.events.empty())
        self.assertTrue(self.command(t, op="ping")["result"]["pong"])

    def test_closing_one_terminal_with_open_approval_keeps_the_other_present(self):
        a, b = self.start(), self.start()
        a.request()
        a.close()
        self.assertFalse(Path(a.sock).exists())
        sessions = self.root / "engine" / "sessions"
        only, = sessions.glob("*.json")
        self.assertEqual(json.loads(only.read_text())["pid"], self.snapshot(b)["pid"])

    def test_steer_only_while_streaming_and_interrupt_ends_the_target_turn(self):
        t = self.start()
        steer = {"op": "steer", "text": record(17, 0)[:-1]}
        self.assertFalse(self.command(t, **steer)["ok"])
        t.arm("stream")
        self.event("chunk", {"index": 0})
        running = self.snapshot(t)["streaming"]
        self.assertTrue(running[0]["blocks"][0]["text"])
        self.assertFalse(self.command(t, op="steer", text=steer["text"] + " ")["ok"])
        answer = self.command(t, **steer)
        self.event("admitted")
        self.event("entered", {"action": "steer", "normalized": True})
        last = json.loads(Path(t.path).read_text().splitlines()[-1])
        self.assertEqual(last["uuid"], answer["result"]["row"])
        self.assertEqual(last["message"]["content"][0]["text"], "[sminos steer from human]\n" + steer["text"])
        self.assertEqual(self.command(t, op="interrupt", turn="another")["code"], "turn-ended")
        stop = self.command(t, op="interrupt")
        self.event("admitted")
        self.event("interrupted")
        self.assertEqual(stop["result"]["turnId"], running[0]["turnId"])
        self.assertEqual(self.snapshot(t)["streaming"], [])
        self.assertIsNone(self.command(t, op="interrupt")["result"]["turnId"])
        self.assertTrue(self.events.empty())


if __name__ == "__main__":
    unittest.main()
