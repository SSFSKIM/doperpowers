"""The store of compiled files: a real server on this machine."""

import concurrent.futures
import http.client
import json
import os
import pathlib
import tempfile
import threading
import time
import unittest
from unittest import mock

import _path  # noqa: F401
from pool.coord import cache

KEY = "0123456789abcdef.o"


class Cache(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.path = pathlib.Path(place.name)
        (self.path / "cache.key").write_text("secret")
        self.start()

    def start(self, gb=1.0):
        self.server = cache.Server(("127.0.0.1", 0), self.path, gb)
        threading.Thread(target=self.server.serve_forever, args=(.05,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, key=KEY, body=None, project="a/b", token=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        try:
            token = cache.leave("secret", "a/b", int(time.time()) + 60) if token is None else token
            c.request(method, f"/{project}/{key}", body, {"Authorization": f"Bearer {token}", **headers})
            answer = c.getresponse()
            return answer.status, answer.read()
        finally:
            c.close()

    def test_what_one_machine_puts_the_others_get(self):
        self.assertEqual(self.ask("GET"), (404, b""))
        self.assertEqual(self.ask("PUT", body=b"x" * 3_000_000), (201, b""))
        self.assertEqual(self.ask("GET"), (200, b"x" * 3_000_000))
        self.assertEqual(self.ask("HEAD"), (200, b""))
        self.ask("PUT", body=b"new")
        self.assertEqual((self.ask("GET"), self.server.store.size), ((200, b"new"), 4096))
        with concurrent.futures.ThreadPoolExecutor(16) as many:
            self.assertEqual({s for s, _ in many.map(lambda n: self.ask("PUT", f"key-number-{n}", b"y" * n), range(200))}, {201})
            self.assertEqual([len(b) for _, b in many.map(lambda n: self.ask("GET", f"key-number-{n}"), range(200))], list(range(200)))
        self.server.tell()
        said = json.loads((self.path / "cache-use.json").read_text())
        self.assertEqual([sum(h[k] for h in said.values()) for k in ("asked", "had", "came")], [204, 203, 202])

    def test_a_token_opens_its_project_only(self):
        self.ask("PUT", body=b"x")
        self.assertEqual(self.ask("GET", project="a/other")[0], 403)
        self.assertEqual(self.ask("GET", token=cache.leave("secret", "a/b", int(time.time()) - 1))[0], 403)
        self.assertEqual(self.ask("GET", token="")[0], 403)
        for key in ("../../../cache.key", "short", "..%2F..%2Fcache.key"):
            self.assertEqual(self.ask("GET", key)[0], 404)
        self.assertEqual(self.ask("PUT", body=b"", **{"Content-Length": str(1 << 30)})[0], 413)
        (self.path / "cache.key").write_text("another")
        os.utime(self.path / "cache.key", (1, 1))
        self.assertEqual(self.ask("GET")[0], 403)

    def test_an_entry_cut_short_is_none(self):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        c.putrequest("PUT", f"/a/b/{KEY}")
        c.putheader("Authorization", f"Bearer {cache.leave('secret', 'a/b', int(time.time()) + 60)}")
        c.putheader("Content-Length", "100")
        c.endheaders(b"half")
        c.close()
        time.sleep(.3)
        self.assertEqual(self.ask("GET")[0], 404)
        self.assertEqual([p for p in (self.path / "kept/.cache").rglob("*") if p.is_file()], [])

    def test_the_least_recently_used_go_when_it_is_full(self):
        for n in range(10):
            self.ask("PUT", f"key-number-{n}", b"x" * 1000)
            os.utime(self.server.store.where("a/b", f"key-number-{n}"), (time.time() - 9e5 + 60 * n,) * 2)
        self.ask("GET", "key-number-0")
        self.server.shutdown()
        self.start(gb=8 * 4096e-9)           # counts what an earlier one left
        with mock.patch.object(cache, "FREE_GB", 0):
            self.server.store.empty()
        self.assertEqual([n for n in range(10) if self.ask("GET", f"key-number-{n}")[0] == 200], [0, 4, 5, 6, 7, 8, 9])
        self.assertEqual(self.server.store.size, 7 * 4096)


    def test_no_entry_takes_the_room_that_the_coordinator_needs(self):
        with mock.patch.object(cache.Store, "free", lambda _: 15.5e9):
            self.assertEqual(self.ask("PUT", body=b"x" * 1000)[0], 201)
            self.server.store.coming = int(5e8)
            self.assertEqual(self.ask("PUT", body=b"x" * 1000)[0], 507)
            self.assertEqual(self.server.store.coming, 5e8)

    def test_projects_never_share_a_directory(self):
        store = self.server.store
        self.assertEqual(len({store.where(p, KEY).parents[1] for p in ("x/y", "./x", "x/.", "x")}), 4)


if __name__ == "__main__":
    unittest.main()
