#!/usr/bin/env python3
"""What a machine gives a session (sminos_move_machine): the settings in force, whether a model answers from it, asked of a server of
this test's, its shell, and what a login's end takes with it on Linux."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import http.server
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "skills", "sminos", "scripts"))
import sminos_move_machine as M  # noqa: E402


class Rig(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.managed = os.path.join(self.dir, "managed")
        kept = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE_")) and not k.lower().endswith("_proxy")}
        for p in (mock.patch.dict(os.environ, {**kept, "SMINOS_HOME": os.path.join(self.dir, "s")}, clear=True),
                  mock.patch.dict(M.MANAGED, {sys.platform: self.managed}), mock.patch.object(M, "ANSWERS_S", (0.5, 1))):
            p.start()
            self.addCleanup(p.stop)

    def write(self, rel, value):
        path = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(value if isinstance(value, str) else json.dumps(value))
        return path


class Settings(Rig):
    def test_the_machine_s_own_lie_over_the_user_s(self):
        self.assertEqual(M.settings(self.dir), ({}, []))
        self.write("settings.json", {"model": "a", "env": {"X": "user", "Y": "user"}, "enabledPlugins": {"p@m": True}})
        self.write("managed/managed-settings.json", {"env": {"X": "machine"}, "enabledPlugins": {"q@m": True}})
        self.write("managed/managed-settings.d/10-a.json", {"env": {"Z": "first"}})
        self.write("managed/managed-settings.d/20-b.json", {"env": {"Z": "last"}})
        self.write("managed/managed-settings.d/note.txt", "not one")
        self.assertEqual(M.settings(self.dir), ({"model": "a", "env": {"X": "machine", "Y": "user", "Z": "last"},
                                                 "enabledPlugins": {"p@m": True, "q@m": True}}, []))

    def test_one_that_does_not_read_is_named(self):
        self.write("settings.json", {"model": "a"})
        bad = self.write("managed/managed-settings.json", "{")
        self.assertEqual(M.settings(self.dir), ({"model": "a"}, [bad]))


class Route(Rig):
    """The way to a model, a server of the test's own: `self.says` is what it answers, (status, body)."""

    def setUp(self):
        super().setUp()
        self.says, self.heard, self.waits = (200, {"data": [{"id": "claude/one[1m]"}, {"id": "two"}]}), [], 0
        rig = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                rig.heard.append((self.path, dict(self.headers)))
                time.sleep(rig.waits)
                status, body = rig.says
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode() if not isinstance(body, bytes) else body)

            def log_message(self, *a):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.handle_error = lambda *a: None
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port
        self.env = {"ANTHROPIC_BASE_URL": "http://127.0.0.1:%d/base/" % self.port}

    def ask(self, **env):
        got = M.models({"env": {**self.env, **env}})
        for secret in ("hush", "sesame"):
            self.assertNotIn(secret, json.dumps(got))
        return got

    def test_it_answers_with_its_list(self):
        got = self.ask(ANTHROPIC_AUTH_TOKEN="sesame", ANTHROPIC_CUSTOM_HEADERS="X-Team: a: b\nnonsense")
        self.assertEqual(got, {"state": "answers", "at": "127.0.0.1", "names": ["claude/one[1m]", "two"], "why": ""})
        [(path, head)] = self.heard
        head = {k.lower(): v for k, v in head.items()}
        self.assertEqual((path, head["authorization"], head["x-team"], "x-api-key" in head),
                         ("/base/v1/models?limit=1000", "Bearer sesame", "a: b", False))
        self.assertEqual(self.ask(ANTHROPIC_BASE_URL="http://me:hush@127.0.0.1:%d" % self.port)["state"], "answers")
        self.assertEqual({k.lower(): v for k, v in self.heard[1][1].items()}["authorization"], "Basic bWU6aHVzaA==")

    def test_an_answer_is_one_whatever_it_says(self):
        for says, more, state in (((401, {}), {}, "answers"), ((404, {}), {"ANTHROPIC_API_KEY": "sesame"}, "answers"), ((200, b"<html>"), {}, "answers"),
                                  ((429, {}), {}, "answers"), ((403, {}), {"ANTHROPIC_API_KEY": "sesame"}, "answers"),
                                  ((401, {}), {"ANTHROPIC_API_KEY": "sesame"}, "refused")):
            with self.subTest(says):
                self.says = says
                got = self.ask(**more)
                self.assertEqual((got["state"], got["names"]), (state, None))

    def test_silence(self):
        self.says = (503, {})
        self.assertEqual((self.ask()["state"], self.ask()["why"]), ("silent", "it answered with error 503"))
        self.says, self.waits = (200, {"data": []}), 1.3
        got = self.ask()
        self.assertEqual((got["state"], got["why"]), ("silent", "no answer in time"))
        with socket.socket() as s:   # a port that nobody listens on
            s.bind(("127.0.0.1", 0))
            self.env["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:%d" % s.getsockname()[1]
            self.assertEqual(self.ask()["state"], "silent")
        self.env["ANTHROPIC_BASE_URL"] = "not an address"
        self.assertEqual(self.ask()["state"], "silent")

    def test_a_moment_s_silence_is_asked_again(self):
        self.waits = 0.8   # past the first patience, within the second
        self.assertEqual((self.ask()["state"], len(self.heard)), ("answers", 2))

    def test_the_proxy_that_the_settings_name(self):
        base, self.env["ANTHROPIC_BASE_URL"] = self.env["ANTHROPIC_BASE_URL"], "http://models.invalid"
        self.assertEqual(self.ask()["state"], "silent")
        self.assertEqual(self.ask(HTTP_PROXY=base.replace("/base/", ""))["state"], "answers")
        self.assertEqual(self.ask(HTTP_PROXY=base.replace("/base/", ""), NO_PROXY="models.invalid")["state"], "silent")

    def test_a_provider_asked_in_another_way(self):
        self.assertEqual((self.ask(CLAUDE_CODE_USE_BEDROCK="1")["state"], self.ask(CLAUDE_CODE_USE_BEDROCK="0")["state"]), ("unasked", "answers"))


class Shell(Rig):
    def test_the_engine_s_order(self):
        """Named, then the login's, then what is on PATH and where shells are kept, the login's kind first."""
        for name in ("bash", "zsh", "fish"):
            os.chmod(self.write("bin/" + name, "#!/bin/sh\n"), 0o755)
        at = lambda name: os.path.join(self.dir, "bin", name)  # noqa: E731
        for named, login, runs in ((at("bash"), at("zsh"), at("bash")), ("/nowhere/bash", at("zsh"), at("zsh")), ("", at("bash"), at("bash")),
                                   (at("fish"), at("fish"), at("zsh")), ("bash", at("zsh"), at("bash"))):
            with self.subTest((named, login)):
                got = M.shell({"env": {"CLAUDE_CODE_SHELL": named, "SHELL": login, "PATH": os.path.join(self.dir, "bin")}})
                self.assertEqual(got, {"named": named, "runs": runs})


class Login(Rig):
    def test_a_daemon_that_ends_with_the_last_login(self):
        proc, kept = os.path.join(self.dir, "proc"), os.path.join(self.dir, "linger")
        ask = lambda: M.ends_with_login(proc, kept)  # noqa: E731
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertIsNone(ask())
        with mock.patch.object(sys, "platform", "linux"):
            self.assertIsNone(ask(), "no daemon")
            self.write("s/daemon/run.lock", "pid 41 since then\n")
            self.assertIsNone(ask())
            os.makedirs(os.path.join(proc, "41", "cgroup"))   # there, and not to be read
            with self.assertRaises(OSError):
                ask()
            os.rmdir(os.path.join(proc, "41", "cgroup"))
            self.write("proc/41/cgroup", "0::/system.slice/ssh.service\n")
            self.assertIsNone(ask(), "it is no unit of the user's")
            self.write("proc/41/cgroup", "0::/user.slice/user-%d.slice/user@%d.service/app.slice/x.service\n" % (os.getuid(), os.getuid()))
            self.assertIs(ask(), True)
            self.write("linger/" + M.pwd.getpwuid(os.getuid()).pw_name, "")
            self.assertIs(ask(), False)


class SetUp(Rig):
    def test_a_repository_s_environment(self):
        self.write("r/devenv/setup.sh", "")
        repo = os.path.join(self.dir, "r")
        self.assertEqual((M.needs_set_up(repo), M.needs_set_up(self.dir), M.set_up([repo])), (True, False, {repo: False}))
        self.write("r/.devbox/.install-stamp", "x")
        self.assertEqual(M.set_up([repo]), {repo: True})


if __name__ == "__main__":
    unittest.main()
