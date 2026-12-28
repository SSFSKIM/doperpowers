#!/usr/bin/env python3
"""The check of a session's move (sminos_move_check; D10 of
docs/doperpowers/specs/2026-12-26-session-move-design.md).

- What a command names: the programs, hosts, stored secrets and network
  folders this shell itself uses, and nothing quoted, commented, in a here
  document or run on another host.
- The session's calls read from the end of its transcripts, main and its
  subagents (through links too), whole or cut short by time.
- ssh's configuration read as ssh reads it, and never run: a host whose
  setup has a command is not connected to, any other with its options
  spelled out and no configuration.
- The other machine's answer, each part's failure its own.
- The whole check: nothing in the way, each part missing, failed or late,
  each thing about the other machine that refuses a move or is only said,
  what the session would miss there, and what it says of it.

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test
(test_threads.Machine); `ssh`, `claude` and `gh` are stand-ins first on PATH.
Run: python3 -B sminos/tests/test_move_check.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import Machine, sminos  # noqa: E402
import sminos_move_check as check  # noqa: E402

SSH = """#!/bin/sh
echo "$@" >> "$HOME/ssh-calls"
for a in "$@"; do last2="$last"; last="$a"; done
case "$last2" in
  good*) exit 0 ;;
  git.*) echo "no shell for you"; exit 1 ;;
  nokey*) echo "me@nokey: Permission denied (publickey)." >&2; exit 255 ;;
  new*) echo "Host key verification failed." >&2; exit 255 ;;
  off*) echo "ssh: connect to host off port 22: Operation timed out" >&2; exit 255 ;;
  *) echo "ssh: Could not resolve hostname $last2: nodename nor servname provided" >&2; exit 255 ;;
esac
"""


def call(command, name="Bash", at=None, ident=None):
    at = time.time() if at is None else at
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + ".000Z"
    call.n += 1
    return {"type": "assistant", "timestamp": stamp, "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": ident or "toolu_%d" % call.n, "name": name,
         "input": {"command": command} if name == "Bash" else {}}]}}


call.n = 0


def names(cmd):
    programs, hosts, secrets, mounts = check.read_command(cmd)
    return programs, ["%s@%s" % h if h[0] else h[1] for h in hosts]


class Commands(unittest.TestCase):
    def test_programs_and_hosts(self):
        for cmd, programs, hosts in (
                ("ssh alpha uptime", ["ssh"], ["alpha"]),
                ("ssh -p 22 -i ~/.ssh/k -oBatchMode=yes me@alpha.example 'docker ps'", ["ssh"], ["me@alpha.example"]),
                ("ssh -l me -tt alpha", ["ssh"], ["me@alpha"]),
                ("ssh -NfL 80:x:80 alpha", ["ssh"], ["alpha"]),
                ("until ssh alpha 'grep -q done log'; do sleep 5; done", ["ssh", "sleep"], ["alpha"]),
                ("out=\"$(ssh alpha 'cat x' | jq .a)\"; echo \"$out\"", ["ssh", "jq"], ["alpha"]),
                ("ssh alpha 'ssh beta uptime'", ["ssh"], ["alpha"]),           # beta is alpha's way, not ours
                ("ssh \"$host\" uptime; ssh $h ls", ["ssh", "ssh"], []),
                ("ssh -O check alpha", ["ssh"], ["alpha"]),
                ("timeout 30 rsync -az -e 'ssh -p 1' ./a/ me@alpha:b/ && scp alpha:x beta:y .", ["rsync", "scp"],
                 ["me@alpha", "alpha", "beta"]),
                ("rsync rsync://mirror/x . ; curl http://a:80/", ["rsync", "curl"], []),
                ("sudo -n env A=1 nice -n 5 make -j4 | tee log", ["make", "tee"], []),
                ("cat <<'EOF' > run.sh\nssh gamma docker\nEOF\nbash run.sh", ["cat", "bash"], []),
                ("# ssh gamma\nls # ssh delta", ["ls"], []),
                ("if ! command -v uv; then echo no; fi; (cd x && cargo build)", ["uv", "cargo"], []),
                ("n=$((1 + 2)); ffmpeg -i a \\\n  b", ["ffmpeg"], []),
                ("git commit -m \"ssh alpha; it's done\" && docker ps", ["git", "docker"], [])):
            with self.subTest(cmd):
                got, at = names(cmd)
                self.assertEqual((got, at), (programs, hosts))

    def test_secrets_and_mounts(self):
        cmd = 'curl -H "$(cat ~/.config/claude-secrets/SOME_KEY)" x; ls /Volumes/share/a /System/Volumes/Data'
        self.assertEqual(check.read_command(cmd)[2:], (["SOME_KEY"], ["/Volumes/share"]))


class Scan(Machine):
    def transcript(self, rows, *parts):
        path = os.path.join(os.environ["HOME"], ".claude", "projects", "-w", *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.writelines(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
        return path

    def test_blocks(self):
        path = self.transcript([call("c%d %s" % (i, "x" * (i * 7 % 90))) for i in range(60)], "s.jsonl")
        with open(path, "rb") as f:
            whole = f.read().split(b"\n")[:-1]
        for block in (1, 13, 200, 1 << 20):
            lines, read, ended = check.newest_lines(path, time.monotonic() + 9, 1 << 30, (b'"name":"Bash"',), block)
            self.assertEqual((sorted(lines), read, ended), (sorted(whole), os.path.getsize(path), True), block)
        self.assertEqual(check.newest_lines(path, time.monotonic() - 1, 1 << 30, (b"x",))[1:], (0, False))

    def test_used(self):
        old = time.time() - 30 * 86400
        main = self.transcript([call("ssh longago ls", at=old), call("ssh alpha ls"), call("", name="mcp__plan__add"),
                                {"type": "user", "message": {"content": 'he said "name":"Bash"'}}], "s.jsonl")
        self.transcript([call("ssh beta ls; ssh alpha ls")], "s", "subagents", "agent-a.jsonl")
        elsewhere = self.transcript([call("ssh gamma ls", ident="same")], "older", "subagents", "agent-b.jsonl")
        os.symlink(elsewhere, main[:-6] + "/subagents/agent-b.jsonl")
        self.transcript([call("ssh gamma ls", ident="same")], "s", "subagents", "workflows", "w", "agent-c.jsonl")
        use = check.used("s", 9, main)
        self.assertEqual({h: n for h, (n, _) in use["hosts"].items()}, {"longago": 1, "alpha": 2, "beta": 1, "gamma": 1})
        self.assertEqual((list(use["mcp"]), use["whole"], use["read"]), (["plan"], True, use["total"]))
        self.assertEqual(check.leaned_on(use)["hosts"], ["alpha", "gamma", "beta"])   # longago is no loss
        self.assertEqual(check.leaned_on(use)["tools"], ["ssh"], "not gh, which it never ran")
        use["programs"]["SSH"] = (3, time.time())
        self.assertEqual(check.leaned_on(use)["tools"], ["ssh"], "a Mac's disk finds the same file for SSH")
        self.assertEqual(use["models"], {})
        said = [{"type": "assistant", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(at)), "message": {
            "model": model, "role": "assistant", "content": [{"type": "text", "text": 'it says "message":{"model":"quoted"}'}]}}
            for model, at in (("star", 1000), ("sun", 2000), ("star", 3000), ("<synthetic>", 4000))]
        self.transcript(said, "s", "subagents", "agent-e.jsonl")
        self.assertEqual({m: at for m, (_, at) in check.used("s", 9, main)["models"].items()}, {"star": 3000.0, "sun": 2000.0},
                         "of an agent that called neither Bash nor an MCP server too")
        self.assertFalse(check.used("s", 0, main)["whole"])
        self.assertEqual(check.used("s", 9, "")["commands"], 0)

    def test_context(self):
        row = {"type": "assistant", "message": {"usage": {"input_tokens": 3, "cache_read_input_tokens": 1000}}}
        path = self.transcript([row, {"type": "assistant", "isSidechain": True, "message": {
            "usage": {"input_tokens": 9}}}], "s.jsonl")
        self.assertEqual(check.context_size(path), 1003)
        self.assertEqual(check.context_size(""), 0)


class Stands(Machine):
    """ssh, claude and gh stand-ins first on PATH."""

    def setUp(self):
        super().setUp()
        self.bin = os.path.join(self.home, "bin")
        os.makedirs(self.bin)
        self.program("ssh", SSH)
        self.program("claude", "#!/bin/sh\n[ \"$1\" = auth ] && echo '{\"loggedIn\": true}' || echo '2.1.400 (Claude Code)'\n")
        self.program("gh", "#!/bin/sh\nexit 0\n")
        self.models = {"state": "answers", "at": "api.anthropic.com", "names": None, "why": ""}   # no test asks for a model outside
        for patch in (mock.patch.dict(os.environ, {"PATH": self.bin + ":/usr/bin:/bin:/usr/sbin:/sbin"}),
                      mock.patch.object(check.machine, "models", lambda settings: self.models),
                      mock.patch.dict(check.machine.MANAGED, {sys.platform: os.path.join(self.home, "managed")})):
            patch.start()
            self.addCleanup(patch.stop)
        for name in [k for k in os.environ if k == "SSH_CONNECTION" or k.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_"))]:
            del os.environ[name]

    def program(self, name, text):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, 0o755)

    def config(self, text, name="config"):
        d = os.path.join(os.environ["HOME"], ".ssh")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w") as f:
            f.write(text)

    def calls(self):
        try:
            with open(os.path.join(os.environ["HOME"], "ssh-calls")) as f:
                return f.read().splitlines()
        except FileNotFoundError:
            return []


class Ssh(Stands):
    def test_setup(self):
        ran = os.path.join(self.home, "ran")
        self.config("""
Include more/*.conf
Match originalhost paid exec "touch %s"
Match originalhost shut !exec "touch %s"
  ProxyCommand /usr/bin/false
Host good !goodbye
  HostName=good.example
  Port 443
  IdentityFile ~/.ssh/one
Host *
  User everyone
  Port 1
  IdentityFile ~/.ssh/two
Host through
  ProxyJump good
Host plain
  ProxyCommand none
""" % (ran, ran))
        os.makedirs(os.path.join(os.environ["HOME"], ".ssh", "more"))
        self.config("Host good\n  User included\n", "more/a.conf")
        got = check.ssh_setup("good")
        self.assertEqual((got["named"], got["runs"]), (True, False))
        ours = ("user", "hostname", "port", "identityfile")   # the rest is the system's own file, another on each
        self.assertEqual({k: got["options"].get(k) for k in ours}, {"user": "included", "hostname": "good.example", "port": "443",
                                                                    "identityfile": ["~/.ssh/one", "~/.ssh/two"]})
        self.assertEqual([check.ssh_setup(h)["runs"] for h in ("paid", "shut", "through", "plain", "other")],
                         [True, True, True, False, False])
        self.assertEqual((check.ssh_setup("other")["named"], check.ssh_setup("goodbye")["named"]), (False, False))
        self.assertEqual(check.try_host("paid"), {"state": "command", "named": True})
        self.assertFalse(os.path.exists(ran))
        self.assertEqual(self.calls(), [])

    def test_try(self):
        self.config("Host good\n  User u\n  HostName good.%h\nHost newer\n  StrictHostKeyChecking accept-new\n")
        self.assertEqual({h: r["state"] for h, r in check.try_hosts(
            ["me@good", "good", "git.example", "nokey", "new", "newer", "off", "nowhere", "localhost"]).items()},
            {"me@good": "ok", "good": "ok", "git.example": "ok", "nokey": "key", "new": "new", "newer": "ok",
             "off": "silent", "nowhere": "unknown", "localhost": "self"})
        for line in self.calls():
            self.assertTrue(line.startswith("-F none "), line)
            self.assertIn("StrictHostKeyChecking=yes", line)
            self.assertIn("ControlPath=none", line)
        self.assertEqual(sorted(line.split("User=")[1].split()[0] for line in self.calls() if "User=" in line), ["me", "u"])
        self.assertTrue(any("HostName=good.good" in line for line in self.calls()))


def recorded(project, writer, seq, age, kind="state", **fields):
    ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - age))
    path = sminos.writer_path(project, writer)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps(dict(writer=writer, seq=seq, ts=ts, kind=kind, **fields)) + "\n")
    return [seq, ts]


class There(Stands):
    def test_its_own_copy_of_the_project_log_not_the_hubs(self):
        writer = sminos.stream_writer("other/human", ["one"])
        tip = recorded(self.p, writer, 5, 300, text="not in the answer")
        with open(sminos.writer_path(self.p, writer), "a") as f:
            f.write('{"writer":')
        other = self.project_of(self.repo("elsewhere"))
        recorded(other, writer, 8, 0)
        parts = types.SimpleNamespace(home=types.SimpleNamespace(check_there=lambda facts: {}))
        with mock.patch.object(check, "parts_here", lambda: parts):
            got = check.there({"only": [], "takes": {"project": {"id": self.p.id}}})
        self.assertEqual(got["takes"].get("heads"), {writer: tip})
        self.assertNotIn("not in the answer", json.dumps(got))

    def test_spent_positions_advance_only_an_unbroken_prefix(self):
        w, empty = "other/human", "another/human"
        recorded(self.p, w, 1, 900)
        with open(os.path.join(self.p.home, sminos.UPLINK_STATE), "w") as f:
            json.dump({"spent": {w: [2, 3, 5], empty: [1]}}, f)
        parts = types.SimpleNamespace(home=types.SimpleNamespace(check_there=lambda facts: {}))
        with mock.patch.object(check, "parts_here", lambda: parts):
            got = check.there({"only": [], "takes": {"project": {"id": self.p.id}}})
        self.assertEqual({w: 3, empty: 1}, {k: v[0] for k, v in got["takes"]["heads"].items()})

    def test_answer(self):
        with open(os.path.join(os.environ["HOME"], ".claude.json"), "w") as f:
            json.dump({"projects": {self.root: {"hasTrustDialogAccepted": True}}, "mcpServers": {"plan": {}},
                       "oauthAccount": {"accountUuid": "acc", "organizationUuid": "org", "emailAddress": "who@example"}}, f)
        with open(os.path.join(os.environ["HOME"], ".claude", "settings.json"), "w") as f:
            json.dump({"enabledPlugins": {"p@m": True, "q@m": False}, "env": {
                "ANTHROPIC_BASE_URL": "http://user:pass@127.0.0.1:1/", "ANTHROPIC_AUTH_TOKEN": "sesame"}}, f)
        os.makedirs(os.path.join(os.environ["HOME"], ".claude", "plugins"))
        with open(os.path.join(os.environ["HOME"], ".claude", "plugins", "installed_plugins.json"), "w") as f:
            json.dump({"plugins": {"p@m": [{"scope": "user", "version": "1.2"}], "q@m": [{"scope": "user", "version": "3"}]}}, f)
        tree = os.path.join(self.root, ".claude", "worktrees", "t")
        parts = types.SimpleNamespace(home=types.SimpleNamespace(check_there=lambda facts: {"warnings": [facts["a"]]}))
        with mock.patch.object(check, "parts_here", lambda: parts):
            got = check.there({"paths": [tree], "trust": [{"path": tree, "top": tree, "main": self.root},
                                                          {"path": tree + "x", "top": tree + "x", "main": ""}],
                               "hosts": ["good", "nokey"], "tools": ["ssh", "nosuch"], "gh": True,
                               "mounts": ["/Volumes/none"], "secrets": ["K"], "takes": {"a": "b"}, "set_up": [self.root], "exist": [self.root, tree]})
        self.assertEqual(got["takes"], {"warnings": ["b"]})
        text = json.dumps(got)
        for secret in ("sesame", "user:pass", '"acc"', "who@example"):
            self.assertNotIn(secret, text)
        self.assertEqual(got["unread"], {})
        self.assertEqual((got["claude"], got["signed_in"], got["plugins"], got["mcp"], got["gh"], got["daemon"]),
                         ("2.1.400", True, {"p@m": "1.2"}, ["plan"], True, False))
        self.assertEqual((got["route"]["via"], got["route"]["gateway"], len(got["route"]["account"])), ("this machine", True, 16))
        self.assertEqual((got["tools"], got["secrets"], got["mounts"]),
                         ({"ssh": True, "nosuch": False}, {"K": False}, {"/Volumes/none": False}))
        self.assertEqual({h: r["state"] for h, r in got["hosts"].items()}, {"good": "ok", "nokey": "key"})
        self.assertEqual(got["trust"], {tree: True, tree + "x": False})
        self.assertGreater(got["disk"][tree]["free"], 0)
        self.assertGreater(got["memory"]["physical"], 0)
        self.assertEqual((got["set_up"], got["exist"]), ({self.root: False}, {self.root: True, tree: False}))
        self.assertEqual((got["os"], got["system"]["os"], got["system"]["folds"], got["models"]), (
            sys.platform, sys.platform, os.path.exists(os.environ["HOME"].swapcase()), self.models))
        self.assertGreaterEqual(check.numbers(got["git"]), (2,))
        self.assertTrue(os.access(got["shell"]["runs"], os.X_OK))
        self.assertEqual(got["move_v"], check.move_version())
        self.assertLessEqual(got["clock"][0], got["clock"][1])

    def test_the_machine_s_own_settings_count(self):
        """What an administrator set decides where model requests go, whatever the user's file says."""
        own = os.path.join(self.home, "managed", "managed-settings.json")
        check.sminos.write_json(os.path.join(os.environ["HOME"], ".claude", "settings.json"), {"env": {"ANTHROPIC_BASE_URL": "http://127.0.0.1:1"}})
        self.assertEqual(check.there({"only": ["route"]})["route"]["via"], "this machine")
        kind = check.trial_kind({"cwds": [self.root]})
        os.makedirs(os.path.dirname(own))
        check.sminos.write_json(own, {"env": {"ANTHROPIC_BASE_URL": "http://gate.example:8/"}})
        self.assertEqual(check.there({"only": ["route"]})["route"]["via"], "gate.example")
        self.assertNotEqual(check.trial_kind({"cwds": [self.root]}), kind)
        with open(own, "w") as f:
            f.write("{")
        self.assertIn("managed-settings.json does not read", check.there({"only": ["settings", "route"]})["unread"]["settings"])

    def test_trust(self):
        projects = {"/r": {"hasTrustDialogAccepted": True}, "/w/deep": {"hasTrustDialogAccepted": False}, "/": {}}
        for place, yes in (({"path": "/r/x", "top": "/r"}, True), ({"path": "/r/x", "top": "/r/x"}, False),
                           ({"path": "/r/x", "top": "/r/x", "main": "/r"}, True), ({"path": "/w/deep"}, False)):
            self.assertEqual(check.trusted(place, projects), yes, place)

    def test_a_part_that_fails_is_named(self):
        with mock.patch.object(check, "memory", side_effect=ValueError("no")), \
                mock.patch.object(check, "try_hosts", side_effect=OSError("gone")):
            got = check.there({"hosts": ["a"], "only": ["memory", "policy"]})
        self.assertEqual((sorted(got["unread"]), "memory" in got, "policy" in got, "disk" in got),
                         (["hosts", "memory"], False, True, False))

    def test_a_keychain_ssh_cannot_open(self):
        self.program("gh", "#!/bin/sh\nexit 1\n")
        base = os.path.join(os.environ["HOME"], ".config", "gh")
        os.makedirs(base)
        with open(os.path.join(base, "hosts.yml"), "w") as f:
            f.write("host:\n    user: someone\n")
        with mock.patch.object(check.sys, "platform", "darwin"):
            self.assertIs(check.gh_signed_in(), False)
            with mock.patch.dict(os.environ, {"SSH_CONNECTION": "1 2 3 4"}):
                self.assertIsNone(check.gh_signed_in())


class Link:
    host = "beta"

    def __init__(self, answers):
        self.answers = answers   # the first call's answer, then what was asked for

    def call(self, verb, obj, timeout):
        assert verb == "facts" and timeout > 0
        got = self.answers(obj)
        if isinstance(got, Exception):
            raise got
        return got


class Check(Stands):
    def setUp(self):
        super().setUp()
        self.sid, self.proc = self.session(kind="bg", name="worker")
        self.peer_set(self.proc, version="2.1.400")
        self.config("Host alpha beta\n  User u\n")
        path = os.path.join(os.environ["HOME"], ".claude", "projects", "-w", self.sid + ".jsonl")
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as f:
            for row in (call("ssh alpha ls; ssh beta ls"), call("sometool; ssh alpha ls"), call("sometool"),
                        call("cat ~/.config/claude-secrets/SOME_KEY")):
                f.write(json.dumps(row, separators=(",", ":")) + "\n")
        self.program("sometool", "#!/bin/sh\n")
        d = os.path.join(os.environ["HOME"], ".config", "claude-secrets")
        os.makedirs(d)
        with open(os.path.join(d, "SOME_KEY"), "w") as f:
            f.write("x")
        self.plan = {"items": [{"what": "the conversation", "bytes": 3 * 10 ** 6, "files": 2},
                               {"what": "a worktree", "bytes": 2 * 10 ** 9, "files": 9}], "left": ["~/big, 40 GB"]}
        self.parts = types.SimpleNamespace(
            home=types.SimpleNamespace(check=lambda s, to, op=None: {"facts": {"session": s}}),
            rest=types.SimpleNamespace(facts=lambda s: {"options": {"permission_mode": "auto"}, "can_rest": True}, running=lambda s: self.running),
            cargo=types.SimpleNamespace(plan=lambda s, link, folders=None: self.plan))
        self.far, self.leaned, self.proved, self.takes = {}, {}, lambda asked: {"holds": True}, lambda facts: {}
        self.asked, self.running, self.held = [], {"commands": []}, []
        policy = mock.patch.object(check.sminos.sibling_module("sminos_policy"), "machine_policy", lambda: {"read_only": False, "ceiling": "auto"})
        policy.start()
        self.addCleanup(policy.stop)

    def answers(self, obj):
        self.asked.append(obj)
        if "prove" in obj:
            return {"prove": self.proved(obj["prove"]), "unread": {}}
        if "takes" in obj:
            return {"takes": self.takes(obj["takes"]), "unread": {}}
        if "exist" in obj:
            return {"exist": {p: p in self.held for p in obj["exist"]}, "unread": {}}
        if obj.get("only") == []:
            got = {"tools": {t: True for t in obj["tools"]}, "hosts": {h: {"state": "ok", "named": True} for h in obj["hosts"]},
                   "secrets": {k: True for k in obj["secrets"]}, "mounts": {m: True for m in obj["mounts"]}, "unread": {}, **({"gh": True} if obj["gh"] else {})}
            return {**got, **{k: {**got[k], **v} if isinstance(v, dict) and k in got else v for k, v in self.leaned.items() if k != "gh" or obj["gh"]}}
        now = time.time()
        got = {"unread": {}, "machine": "beta", "move_v": check.move_version(), "sminos": "1.0", "claude": "2.1.400",
                "signed_in": True, "daemon": True, "policy": {"read_only": False, "ceiling": "auto"},
                "disk": {"/": {"free": 50 * check.GB, "size": 500 * check.GB, "device": 1}},
                "memory": {"physical": 64 * check.GB, "swap_used": 0, "pressure": ""}, "sessions": {"count": 2, "rss": check.GB},
                "plugins": {}, "route": check.route({}, {}), "mcp": [], "home": sminos.home_dir(), "uid": os.getuid(),
                "os": sys.platform, "trust": {t["path"]: True for t in obj.get("trust") or ()}, "clock": [now, now],
                "system": check.system_here(), "shell": check.machine.shell({}), "git": "2.36.1", "ends_with_login": None,
                "models": self.models, "set_up": {r: True for r in obj.get("set_up") or ()}, "settings": True, "config": True, **self.far}
        if "git" not in obj["only"]:
            got.pop("git")
        got["disk"] = {**dict.fromkeys(obj.get("paths") or (), next(iter(got["disk"].values()))), **got["disk"]}
        return got

    def run_check(self, limit=20, back="alpha"):
        return check.run(self.sid, "beta", Link(self.answers), self.parts, limit=limit, back=back)

    def refused(self, **kw):
        return sorted({f["code"] for f in self.run_check(**kw)["refusals"]})

    def test_nothing_in_the_way(self):
        report = self.run_check()
        self.assertEqual((report["refusals"], report["warnings"], report["differs"]), ([], [], []))
        self.assertEqual((report["cargo"]["bytes"], report["cargo"]["files"]), (2003 * 10 ** 6, 11))
        self.assertIn(self.root, [t["path"] for t in self.asked[0]["trust"]])
        text = check.words(report)
        self.assertTrue(text.startswith("worker can move to beta."), text)
        self.assertIn("~/big, 40 GB", text)
        self.assertIn("2.0 GB comes along (50.0 GB is free there):", text)
        json.dumps(report)

    def test_the_account_says_what_came_in_the_end(self):
        move = sminos.sibling_module("sminos_move")
        self.plan = {"items": [{"what": "folder /grew", "path": "/grew", "bytes": 10}],
                     "left": [{"path": "/made", "text": "/made is in the way"}]}
        rec = {"alias": "one", "op": "0" * 16, "self": {"machine": "first"}, "peer": {"machine": "second"},
               "dropped": [["/grew", "larger than the limit"]], "brought": ["/made"]}
        move.J.put(move.J.files(rec["op"], "check.json"), self.run_check())
        account = move.account(rec)
        self.assertNotIn("/made is in the way", account)
        self.assertNotIn("folder /grew", account)
        self.assertIn("/made", account)
        self.assertIn("/grew", account)
        self.assertIn("larger", account)

    def test_how_far_the_project_log_has_come(self):
        self.parts.home.check = lambda s, to, op=None: {"facts": {"session": s, "project": {"id": self.p.id}}}
        own = sminos.stream_writer(sminos.writer_id(self.sid), ["one"])
        peer = "sender/human"
        joined = recorded(self.p, own, 1, 3600, "joined", session=self.sid)
        before = recorded(self.p, peer, 1, 1800)
        sent = recorded(self.p, peer, 2, 600, "say", to=[{"session": self.sid}])
        recorded(self.p, peer, 3, 60)
        recorded(self.p, own, 2, 100, session=self.sid)
        old = recorded(self.p, "old/human", 1, 2 * 86400)
        self.assertEqual([], self.refused(), "an older sminos gave no heads")
        heads = {peer: sent, "old/human": old}
        self.takes = lambda facts: {"heads": dict(heads)}

        report = self.run_check()
        self.assertEqual(["project-log"], [r["code"] for r in report["refusals"]])
        self.assertIn("1 of the 2", check.words(report))
        self.assertIn("minutes", check.words(report))
        heads[own] = joined
        heads[peer] = before
        self.assertEqual(["project-log"], self.refused(), "a new tip must not hide missing older mail")
        again = check.again(self.sid, "0" * 16, Link(self.answers), self.parts)
        self.assertEqual(["project-log"], [r["code"] for r in again])

        heads[peer] = sent
        report = self.run_check()
        self.assertEqual(([], []), (report["refusals"], report["warnings"]), "only the last two minutes are missing")
        del heads["old/human"]
        report = self.run_check()
        self.assertEqual(([], []), (report["refusals"], report["warnings"]), "nobody waits for an old writer's log")
        recorded(self.p, "quiet/human", 1, 3 * 86400, "say", to=[{"session": self.sid}])
        recorded(self.p, "quiet/human", 2, 2 * 86400)
        self.assertEqual(["project-log"], [w["code"] for w in self.run_check()["warnings"]], "but what it wrote to the session, under later words")

    def test_a_message_the_hub_withheld_never_counts_as_missing_mail(self):
        self.parts.home.check = lambda s, to, op=None: {"facts": {"session": s, "project": {"id": self.p.id}}}
        w = "sender/human"
        tip = recorded(self.p, w, 1, 2 * 86400, "say", to=[{"session": self.sid}])
        recorded(self.p, w, 2, 900, "say", to=[{"session": self.sid}])
        with open(os.path.join(self.p.home, sminos.UPLINK_STATE), "w") as f:
            json.dump({"withheld": {w: [2]}}, f)
        self.takes = lambda facts: {"heads": {w: tip}}
        report = self.run_check()
        self.assertEqual(([], []), (report["refusals"], report["warnings"]))
        self.takes = lambda facts: {"heads": {}}
        report = self.run_check()
        self.assertEqual([], report["refusals"])
        self.assertEqual(["project-log"], [w["code"] for w in report["warnings"]])

    def test_a_minority_of_missing_active_writers_is_only_a_warning(self):
        self.parts.home.check = lambda s, to, op=None: {"facts": {"session": s, "project": {"id": self.p.id}}}
        heads = {w: recorded(self.p, w, 1, 900) for w in ("one/human", "two/human", "three/human")}
        self.takes = lambda facts: {"heads": dict(heads)}
        del heads["one/human"]
        report = self.run_check()
        self.assertFalse(report["refusals"])
        self.assertEqual(["project-log"], [w["code"] for w in report["warnings"]])
        del heads["two/human"]
        self.assertEqual(["project-log"], self.refused())

    def test_a_part_missing_failed_or_late(self):
        for part, verb in (("home", "check"), ("rest", "facts"), ("cargo", "plan")):
            held = getattr(getattr(self.parts, part), verb)
            with self.subTest(verb):
                delattr(getattr(self.parts, part), verb)
                self.assertIn("part", self.refused())

                def fails(*a):
                    raise check.sminos.sibling_module("sminos_move_journal").Refused("the reason")
                setattr(getattr(self.parts, part), verb, fails)
                self.assertTrue(any("the reason." in r["text"] for r in self.run_check()["refusals"]))
                setattr(getattr(self.parts, part), verb, lambda *a: time.sleep(5))
                began = time.monotonic()
                self.assertTrue(any("try again" in r["text"] for r in self.run_check(limit=1.5)["refusals"]))
                self.assertLess(time.monotonic() - began, 4)
            setattr(getattr(self.parts, part), verb, held)

    def test_a_part_s_findings(self):
        self.parts.home.check = lambda s, to: {"refusals": ["Not this one."], "warnings": [{"code": "w", "text": "Mind it."}],
                                               "facts": {"session": s}}
        self.takes = lambda facts: {"refusals": ["Not %s here." % facts["session"]]}
        self.proved = lambda asked: {"holds": False, "why": "the plugin did not load"}
        report = self.run_check()
        self.assertEqual([r["text"] for r in report["refusals"]], [
            "Not this one.", "Not %s here." % self.sid, "A trial session on beta was not held back as a moved one must be: the plugin did not load."])
        self.assertIn("Mind it.", [w["text"] for w in report["warnings"]])
        self.assertTrue(check.words(report).startswith("worker cannot move to beta now:\n  - Not this one."))

    def test_the_other_machine_refuses(self):
        now = time.time()
        for far, code in (
                ({"move_v": -1}, "version"), ({"git": "2.35.9"}, "git"), ({"git": ""}, "git"), ({"ends_with_login": True}, "login"),
                ({"shell": {"named": "", "runs": ""}}, "shell"), ({"home": "/elsewhere"}, "home"), ({"uid": -5}, "uid"), ({"daemon": False}, "daemon"),
                ({"signed_in": False}, "signed-in"), ({"trust": {self.root: False}}, "trust"),
                ({"policy": {"read_only": True, "ceiling": "auto"}}, "read-only"),
                ({"policy": {"read_only": False, "ceiling": "default"}}, "ceiling"),
                ({"policy": {"read_only": False}}, "ceiling"), ({"policy": None}, "there"),
                ({"disk": {"/": {"free": 4 * check.GB, "size": 500 * check.GB, "device": 1}}}, "disk"),
                ({"clock": [now + 300, now + 300]}, "clock"), ({"unread": {"policy": "ValueError"}}, "there")):
            with self.subTest(code):
                self.far = far
                self.assertEqual(self.refused(), [code])
        self.far = {"disk": {"/": {"free": 3 * check.GB, "size": 8 * check.GB, "device": 1}}}
        self.assertEqual(self.refused(), [])   # a tenth of a small disk stays free
        self.far = {"unread": {"plugins": "ValueError"}}
        report = self.run_check()
        self.assertEqual((report["refusals"], [w["text"] for w in report["warnings"]]), ([], ["beta could not say its plugins: ValueError."]))
        real = self.answers
        with mock.patch.object(self, "answers", lambda obj: {k: v for k, v in real(obj).items() if k != "system"}):
            self.assertEqual(self.refused(), ["version"], "an older sminos, which says less")
        with mock.patch.object(self, "answers", lambda obj: check.sminos.sibling_module("sminos_move_link").NoRoute("no way")):
            self.assertEqual(self.refused(), ["gate", "home_there", "there"])

    def test_each_disk_is_asked_for_what_comes_to_it(self):
        self.far = {"disk": {"/home": {"free": 40 * check.GB, "size": 500 * check.GB, "device": 7},
                             "/tmp": {"free": 6 * check.GB, "size": 100 * check.GB, "device": 9}}}
        self.plan["need"] = {"7": 30 * check.GB}
        self.assertEqual(self.refused(), [], "all of it comes to the home folder's disk")
        self.plan["need"]["9"] = 2 * check.GB
        [r] = self.run_check()["refusals"]
        self.assertEqual(r["text"], "beta has 6.0 GB free on the disk of /tmp, and the session needs 2.0 GB there with 5.0 GB to spare.")
        self.plan["need"]["7"] = 38 * check.GB
        self.assertEqual(len(self.run_check()["refusals"]), 2)

    def test_what_runs_on_here_needs_a_way_back(self):
        self.running = {"commands": [{"task": "b1", "loop": "main", "description": "watch the build", "command": "sleep 9"}]}
        report = self.run_check()
        self.assertEqual((report["refusals"], report["warnings"]), ([], []))
        self.assertIn("a running command, followed from there: watch the build", check.words(report))
        [r] = self.run_check(back="")["refusals"]
        self.assertIn("1 background command of the session runs here and would go on, and beta cannot reach this machine by ssh to "
                      "follow it: \u201cwatch the build\u201d.", r["text"])
        self.running = {"commands": []}
        report = self.run_check(back="")
        self.assertEqual((report["refusals"], [w["code"] for w in report["warnings"]]), ([], ["back"]))

        def fails(s):
            raise check.sminos.sibling_module("sminos_move_journal").Refused("the process table did not read")
        self.parts.rest.running = fails
        [r] = self.run_check(back="")["refusals"]
        self.assertIn("could not be told (the process table did not read)", r["text"])
        report = self.run_check()
        self.assertEqual((report["refusals"], [w["code"] for w in report["warnings"]]), ([], ["running"]))

    def test_the_trial_start(self):
        self.proved = lambda asked: {"missing": "gate.prove"}
        self.assertEqual([r["text"] for r in self.run_check()["refusals"]],
                         ["This sminos cannot move sessions yet: gate.prove at beta."])
        self.proved = lambda asked: None
        self.assertEqual(self.refused(), ["gate"])
        self.assertEqual(next(a for a in reversed(self.asked) if "prove" in a)["prove"]["options"],
                         {"permission_mode": "auto"})
        self.proved = lambda asked: {"holds": None, "why": "none of the session's folders is there yet"}
        report = self.run_check()   # the session is held to the same proof itself, before anything is decided
        self.assertEqual((report["refusals"], [w["text"] for w in report["warnings"]]), (
            [], ["No trial session could be started on beta: none of the session's folders is there yet."]))
        seen = []
        parts = types.SimpleNamespace(gate=types.SimpleNamespace(
            prove=lambda cwd, options: seen.append((cwd, options)) or {"holds": True}), home=types.SimpleNamespace())
        journal, started = check.sminos.sibling_module("sminos_move_journal"), []

        def start(argv, **_):   # the process daemon run starts for it
            started.append(argv[2])
            check.main(argv[2:])
        policy = {"read_only": False, "ceiling": "default"}
        with mock.patch.object(check, "parts_here", lambda: parts), mock.patch.object(journal, "nudge", check.trials_due), \
                mock.patch.object(check.subprocess, "Popen", start), \
                mock.patch.object(check.sminos.sibling_module("sminos_policy"), "machine_policy", lambda: policy):
            for mode, held in (("auto", policy), ("plan", {**policy, "read_only": True}), (None, policy)):
                policy = held
                got = check.there({"only": [], "prove": {"cwds": [self.root], "options": {"permission_mode": mode} if mode else {}}})
                self.assertEqual((got["prove"]["holds"], len(got["prove"]["refusals"]), seen), (None, 1, []), "nothing is started there")
            del started[:]
            policy = {"read_only": False, "ceiling": "default"}
            got = check.there({"only": [], "prove": {"cwds": ["/not/there", self.root], "options": {"permission_mode": "plan"}}})
            self.assertEqual((got["prove"], seen), ({"holds": True}, [(self.root, {"permission_mode": "plan"})]))
            again = {"only": [], "prove": {"cwds": [self.root], "options": {"permission_mode": "plan"}}}
            got = check.there(again)["prove"]   # one like it held a moment ago: a check, and then the move
            self.assertEqual((got["holds"], got["since"] < 60, len(started)), (True, True, 1))
            policy = {"read_only": True}
            self.assertIsNone(check.there(again)["prove"]["holds"], "the machine's policy is asked each time")
            policy = {"read_only": False, "ceiling": "default"}
            del started[1:], seen[1:]
            with mock.patch.object(check, "sminos_version", lambda: "another"):
                check.there(again)
            journal.put(os.path.join(check.trials(), "held"), {k: at - check.HELD_S for k, at in check.held_trials().items()})
            check.there(again)
            self.assertEqual((len(started), len(seen)), (3, 3), "another sminos, or a while ago")
            top, answers = os.path.dirname(self.root), {"projects": {self.root: {"lastCost": 1}}}
            with mock.patch.object(check, "claude_config", lambda: answers):
                self.assertEqual((check.there(again)["prove"]["holds"], len(started)), (True, 3), "what else is kept of the folder")
                for change in (lambda: check.sminos.write_json(os.path.join(top, ".mcp.json"), {"mcpServers": {"new": {}}}),
                               lambda: answers["projects"][self.root].update(disabledMcpjsonServers=["new"])):
                    change()
                    now = len(started)
                    check.there(again), check.there(again)
                    self.assertEqual(len(started), now + 1, "a server of the project's, and the answer to it")
            with mock.patch.object(check, "claude_config", side_effect=ValueError("broken")):
                now = len(started)
                check.there(again), check.there(again)
                self.assertEqual(len(started), now + 2, "what was answered cannot be told")
            os.unlink(os.path.join(top, ".mcp.json"))
            del started[1:]
            self.assertIsNone(check.there({"only": [], "prove": {"cwds": []}})["prove"]["holds"])
            self.assertEqual(check.there({"only": [], "takes": {"a": 1}})["takes"], {"missing": "home.check_there"})
            del parts.gate.prove
            self.assertEqual(check.there({"only": [], "prove": {"cwds": []}})["prove"], {"missing": "gate.prove"})
        self.assertEqual((started, os.listdir(check.trials())), (["trial"] * 2, ["held"]))
        parts.gate.prove = None
        with mock.patch.object(check, "part_of", lambda *a: None), mock.patch.object(check, "TRIAL_TAKEN", 0.2):
            self.assertFalse(check.there({"only": [], "prove": {"cwds": [self.root]}})["prove"]["holds"])   # no daemon there

    def test_clock(self):
        self.assertEqual(check.skew_of(100, 110, [103, 104]), 0)        # within what the way took
        self.assertEqual(check.skew_of(100, 110, [121, 122]), 12)
        self.assertEqual(check.skew_of(100, 110, [80, 81]), -20)
        self.far = {"clock": [time.time() + 30] * 2}
        self.assertIn("clock", [w["code"] for w in self.run_check()["warnings"]])

    def test_what_the_machine_changes(self):
        self.far = {"claude": "2.1.300", "memory": {"physical": 8 << 30, "swap_used": 3 << 30, "pressure": "warning"}}
        self.assertEqual([w["code"] for w in self.run_check()["warnings"]], ["claude", "memory"])
        self.far = {"claude": "2.1.401"}
        report = self.run_check()
        self.assertEqual(report["warnings"], [])
        self.assertIn("Claude Code is 2.1.401 here; the session ran under 2.1.400 before.", report["differs"])

    def test_plugins(self):
        f = check.Findings()
        check.judge_plugins(f, "beta", {"plugins": {"a@m": "1", "b@m": "1"}, "mcp": ["plan"]}, {"plugins": {"b@m": "2"}, "mcp": []},
                            {"mcp": {"plan": [1, 1], "sminos": [1, 1]}})
        self.assertEqual([w["text"] for w in f.warnings], ["beta lacks a plugin the session has here: a.",
                                                           "beta has not set up an MCP server the session uses: plan."])
        self.assertIn("Plugins of another version here: b 2 (was 1).", f.differs)

    def test_cache(self):
        for a, b, said in (
                ({"via": "Anthropic", "gateway": False, "account": "1"}, {"via": "Anthropic", "gateway": False, "account": "1"}, 0),
                ({"via": "Anthropic", "gateway": False, "account": "1"}, {"via": "Anthropic", "gateway": False, "account": "2"}, 1),
                ({"via": "this machine", "gateway": True, "account": "1"}, {"via": "this machine", "gateway": True, "account": "1"}, 1),
                ({"via": "this machine", "gateway": True, "account": "1"}, {"via": "host.example", "gateway": True, "account": "", "is_here": True}, 0),
                ({"via": "gw", "gateway": True, "account": ""}, {"via": "gw", "gateway": True, "account": "", "is_here": False}, 0),
                ({"via": "gw", "gateway": True, "account": ""}, {"via": "gw2", "gateway": True, "account": "", "is_here": False}, 1)):
            f = check.Findings()
            check.judge_cache(f, "beta", {"route": a, "context": 123456}, {"route": b})
            self.assertEqual(len(f.warnings), said, (a, b))

    def test_what_it_would_miss(self):
        self.program("gh", "#!/bin/sh\nexit 0\n")
        self.leaned = {"tools": {"sometool": False, "git": True}, "gh": False, "secrets": {"SOME_KEY": False},
                       "hosts": {"alpha": {"state": "unknown", "named": False}, "beta": {"state": "unknown", "named": False},
                                 "good": {"state": "silent", "named": True}, "off": {"state": "silent", "named": True},
                                 "nowhere": {"state": "unknown", "named": False},
                                 "good2": {"state": "unknown", "named": False}, "paid": {"state": "command", "named": True}}}
        self.assertNotIn("gh", [w["code"] for w in self.run_check()["warnings"]], "a session that uses neither gh nor git")
        with open(os.path.join(os.environ["HOME"], ".claude", "projects", "-w", self.sid + ".jsonl"), "a") as f:
            f.write(json.dumps(call("gh pr list"), separators=(",", ":")) + "\n")
        report = self.run_check()
        self.assertEqual({w["code"]: w["text"] for w in report["warnings"]}, {
            "tools": "Not installed on beta: sometool.",
            "gh": "`gh` is not signed in on beta, so pull requests and pushes over https fail there.",
            "ssh": "These ssh hosts answer here and not from beta: good.",   # the last of two; off answers nowhere: no loss
            "ssh-untried": "Not tried from beta, since connecting runs a command there that may start a machine: paid.",
            "secrets": "beta lacks a stored secret the session uses: SOME_KEY."})
        self.assertIn("beta does not know these ssh hosts the session uses: good2.", [w["text"] for w in report["warnings"]])
        self.assertIn("`ssh beta` means this machine: where such a command fails here, run it without ssh.", report["differs"])
        text = check.words(report)
        self.assertIn("`ssh beta` means beta: where such a command fails there, run it without ssh.", text)
        self.assertEqual(text.count("sometool"), 1)
        with mock.patch.object(check, "used", side_effect=OSError("cut")):
            report = self.run_check()
        self.assertEqual((report["refusals"], [w["code"] for w in report["warnings"]]), ([], ["used"]))

    def of(self, system):
        """The two ends as they are where they run: `here` and `there`, each "mac" or "linux"."""
        kinds = {"mac": {"os": "darwin", "cpu": "arm64", "folds": True}, "linux": {"os": "linux", "cpu": "x86_64", "folds": False}}
        here, there = (kinds[k] for k in system.split(" to "))
        self.far = {**self.far, "os": there["os"], "system": there}
        p = mock.patch.object(check, "system_here", lambda: {**here, "temp": "/private/tmp"})
        p.start()
        self.addCleanup(p.stop)

    def test_another_kind_of_machine(self):
        self.of("mac to linux")
        self.plan["compiled"] = [{"path": sminos.home_dir() + "/w/.venv", "what": "a Python environment", "bytes": 2 * 10 ** 9},
                                 {"path": "/x/target", "what": "a Rust build", "bytes": 5 * 10 ** 6}]
        self.held = ["/x/target"]
        report = self.run_check()
        self.assertEqual(report["refusals"], [])
        said = [w["text"] for w in report["warnings"] if w["code"] == "compiled"]
        self.assertEqual(said, [
            "Built for macOS on arm64, and of no use on beta until built anew there: ~/w/.venv (a Python environment, 2.0 GB), "
            "/x/target (a Rust build, 5 MB). `--without <folder>` leaves one here.",
            "beta has its own /x/target, which what comes along would take the place of: leave it here with `--without`."])
        self.assertEqual(report["differs"][:3], [
            "This machine runs Linux, the old one macOS: the command-line tools here are GNU's, not macOS's, and take other options "
            "(`sed -i`, `date`, `stat`).", "File names that differ in case alone are different files here.",
            "The processor here is another kind (x86_64, before arm64)."])
        self.assertIn("beta runs Linux, the old one macOS: the command-line tools there are GNU's", check.words(report))
        self.plan["compiled"], self.far = [], {}
        self.of("linux to mac")
        self.assertIn("the command-line tools here are macOS's, not GNU's", self.run_check()["differs"][0])
        self.assertIn("File names that differ in case alone are one file here.", self.run_check()["differs"])

    def test_programs_only_macos_has(self):
        """/usr/bin is macOS's own there; on Linux it holds what a person installed as well."""
        path = os.path.join(os.environ["HOME"], ".claude", "projects", "-w", self.sid + ".jsonl")
        with open(path, "a") as f:
            for _ in range(2):
                f.write(json.dumps(call("env -i; id; sometool"), separators=(",", ":")) + "\n")
        self.leaned = {"tools": {"sometool": False, "id": False}}
        with mock.patch.object(check, "SYSTEMS_OWN", (os.path.dirname(shutil.which("id")) + "/",)):
            for system, platform, said in (("mac to linux", "darwin", ["Programs of macOS's own that the session uses, not on beta: id.", "Not installed on beta: sometool."]),
                                           ("linux to mac", "linux", ["Not installed on beta: sometool, id."])):
                with mock.patch.object(check.sys, "platform", platform):
                    self.assertEqual([w["text"] for w in self.run_judged(system)["warnings"] if w["code"] == "tools"], said)

    def run_judged(self, system):
        """The check's report where the two ends run other systems than this one, what is read off this one kept."""
        self.of(system)
        with mock.patch.object(check, "memory", lambda: {}), mock.patch.object(check, "keychain_shut", lambda: False):
            return self.run_check()

    def test_what_other_programs_keep_for_it(self):
        self.assertEqual((self.run_check()["warnings"], self.asked[0]["carriers"]), ([], self.sid))
        with mock.patch.object(check, "kept", lambda session: {"keeper": {"state": "kept", "why": ""}}):
            self.assertEqual([r["code"] for r in self.run_check()["refusals"]], ["carriers"], "an older sminos there says nothing of them")
            self.far = {"carriers": {"keeper": {"state": "nothing", "why": ""}}}
            self.assertEqual((self.run_check()["refusals"], self.run_check()["warnings"]), ([], []))
            self.far = {"carriers": {}}
            report = self.run_check()
        self.assertEqual((report["refusals"], [w["text"] for w in report["warnings"]]), ([], [
            "What keeper keeps for the session stays on %s: it is not set up as a carrier on beta." % report["facts"]["from"]]))

    def test_the_way_to_a_model(self):
        for models, route, code, words in (
                ({"state": "silent", "why": "no answer in time"}, {}, "refused", "the way to a model (gate.example) cannot be reached from there (no answer in time)"),
                ({"state": "refused"}, {"gateway": True}, "refused", "its gateway (gate.example) does not take the key"),
                ({"state": "unasked", "why": "Bedrock is asked in another way"}, {}, "said", "was not tried: Bedrock is asked in another way."),
                ({"state": "answers"}, {"gateway": True}, "said", "Its gateway (gate.example) on beta answers, and does not say which models it has."),
                ({"state": "answers"}, {}, "", "")):
            with self.subTest(words):
                self.far = {"models": {"at": "gate.example", "names": None, "why": "", **models},
                            "route": {**check.route({}, {}), **route}}
                for report in (self.run_check(), {"refusals": check.again(self.sid, "0" * 16, Link(self.answers), self.parts), "warnings": None}):
                    said = {"refused": report["refusals"], "said": report["warnings"], "": []}[code]
                    if report["warnings"] is not None or code == "refused":
                        self.assertIn(words, " ".join(r["text"] for r in said if r["code"] == "model-route"))
                    self.assertEqual(bool(report["refusals"]), code == "refused")

    def test_models_that_only_this_machine_s_route_has(self):
        self.models = {**self.models, "names": ["claude/star[1m]", "claude/sun", "claude-opus-9"]}
        path = os.path.join(os.environ["HOME"], ".claude", "projects", "-w", self.sid + ".jsonl")
        rows = [call("ls"), call("ls")]
        for r, model in zip(rows, ("star", "claude-opus-9")):
            r["message"] = {"model": model, **r["message"]}
        with open(path, "a") as f:
            f.writelines(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
        direct = {"at": "x", "state": "answers", "names": None, "why": ""}
        for theirs, gateway, lost in ((["claude/star[1m]", "claude/sun"], True, False), (["sun"], True, True), (None, False, True), (None, True, False)):
            with self.subTest((theirs, gateway)):
                self.far = {"models": {**direct, "names": theirs}, "route": {**check.route({}, {}), "gateway": gateway}}
                self.parts.rest.facts = lambda s: {"options": {"permission_mode": "auto", "model": "claude-opus-9"}, "can_rest": True}
                report = self.run_check()
                self.assertEqual((report["refusals"], [w["text"] for w in report["warnings"] if w["code"] == "models"]),
                                 ([], ["Agents of the session run on models that beta has no way to: star."] if lost else []))
                self.parts.rest.facts = lambda s: {"options": {"permission_mode": "auto", "model": "claude/star[1m]"}, "can_rest": True}
                self.assertEqual([r["text"] for r in self.run_check()["refusals"]],
                                 ["The session runs on star, which beta has no way to."] if lost else [])

    def test_a_route_through_another_machine_is_told(self):
        for via, is_here, says in (("gate.example", False, "go through gate.example: it stands still whenever that machine is off"),
                                   ("gate.example", True, "go through this machine: it stands still whenever this machine is off, asleep"), ("this machine", False, "")):
            self.far = {"route": {"via": via, "gateway": True, "account": ""}, "models": {**self.models, "names": []}}
            with mock.patch.object(check, "is_here", lambda host: is_here):
                self.assertIn(says, " ".join(w["text"] for w in self.run_check()["warnings"] if w["code"] == "model-route"))
                if via != "this machine":   # and both ends' settings name it alike
                    with mock.patch.object(check, "route", lambda *_, via=via: {"via": via, "gateway": True, "account": ""}):
                        got = " ".join(w["text"] for w in self.run_check()["warnings"] if w["code"] == "model-route")
                        self.assertIn(says, got) if is_here else self.assertEqual(got, "")

    def test_git_is_asked_for_where_the_session_has_a_repository(self):
        asked = lambda: [o for o in self.asked if "git" in (o.get("only") or ())]  # noqa: E731
        self.far = {"git": "2.30.0"}
        self.assertEqual(self.refused(), ["git"])
        for words, holds in (("fatal: detected dubious ownership in repository", True), ("fatal: not a git repository (or any of the parent directories): .git", False)):
            with self.subTest(words):
                self.program("git", "#!/bin/sh\necho '%s' >&2; exit 128\n" % words)
                self.asked, self.plan = [], {**self.plan, "worktrees": []}
                self.assertEqual((self.refused(), len(asked())), (["git"], 1) if holds else ([], 0))
        for key in ("worktrees", "checkouts"):   # one it worked in, elsewhere than in its own folder
            self.asked, self.plan = [], {"items": [], key: [{"path": "/x"}]}
            self.assertEqual((self.refused(), len(asked())), (["git"], 1))
        self.far = {"unread": {"git": "git there did not answer in time"}}
        self.assertEqual([r["text"] for r in self.run_check()["refusals"]], ["beta could not say which git it has: git there did not answer in time."])

    def test_a_git_that_is_slow_is_asked_again_and_is_not_none(self):
        once = os.path.join(self.root, "asked")
        with mock.patch.object(check, "FIRST_S", 0.5, create=True), mock.patch.object(check, "GIT_S", 6, create=True):
            self.program("git", "#!/bin/sh\n[ -e '%s' ] || { touch '%s'; exec sleep 60; }\necho git version 2.40.1\n" % (once, once))
            self.assertEqual(check.there({"only": ["git"]})["git"], "2.40.1")
        with mock.patch.object(check, "FIRST_S", 0.2, create=True), mock.patch.object(check, "GIT_S", 0.5, create=True):
            self.program("git", "#!/bin/sh\nexec sleep 60\n")
            got = check.there({"only": ["git"]})
            self.assertEqual((got.get("git"), got["unread"]), (None, {"git": "git there did not answer in time"}))
        with mock.patch.object(check, "shell_path", lambda: "/nowhere"):
            self.assertEqual(check.there({"only": ["git"]})["git"], "")

    def test_the_shell(self):
        zsh = {"named": "", "runs": "/bin/zsh"}
        with mock.patch.object(check.machine, "shell", lambda settings: zsh):
            self.far = {"shell": {"named": "/opt/x/bash", "runs": "/usr/bin/bash"}}
            report = self.run_check()
        self.assertEqual([w["text"] for w in report["warnings"]], [
            "The shell that the settings on beta name is not there (/opt/x/bash): commands run in /usr/bin/bash instead."])
        self.assertIn("Commands run in bash here, and ran in zsh before.", report["differs"])

    def test_a_repository_s_environment(self):
        os.makedirs(os.path.join(self.root, "devenv"))
        with open(os.path.join(self.root, "devenv", "setup.sh"), "w"):
            pass
        self.assertEqual(self.run_check()["warnings"], [])
        self.assertEqual(self.asked[0]["set_up"], [self.root])
        self.far = {"set_up": {self.root: False}}
        report = self.run_check()
        self.assertEqual([w["code"] for w in report["warnings"]], ["set-up"])
        self.assertTrue(any(d.startswith("`devenv up` has not run here for: ") for d in report["differs"]))

    def test_a_session_that_could_not_come_back(self):
        policy = check.sminos.sibling_module("sminos_policy")
        for system, where in (("mac to linux", "refusals"), ("linux to mac", "warnings"), ("mac to mac", "warnings")):
            with self.subTest(system):
                self.of(system)
                self.assertEqual([r["code"] for r in self.run_check()["refusals"]], [])
                [r] = [r for r in self.run_check(back="")[where] if r["code"] == "back"]
                self.assertIn("could not come back", r["text"])
                for held, says in (({"read_only": True, "ceiling": "auto"}, "takes nothing from other machines"),
                                   ({"read_only": False, "ceiling": "default"}, "allows at most default from other machines, and the session runs in auto mode")):
                    with mock.patch.object(policy, "machine_policy", lambda: held):
                        [r] = [r for r in self.run_check()[where] if r["code"] == "back"]
                        self.assertIn(says, r["text"])

    def test_what_a_linux_machine_is_mended_with(self):
        self.of("mac to linux")
        self.far.update(home="/home/me", trust={self.root: False}, uid=-5)
        said = {r["code"]: r["text"] for r in self.run_check()["refusals"]}
        for code in ("home", "uid"):
            self.assertIn("`sudo useradd -m -u %d -d %s <name>`" % (os.getuid(), sminos.home_dir()), said[code])
        self.assertIn("(`ssh -t beta 'cd %s && claude'` from here)" % check.short_path(self.root, sminos.home_dir()), said["trust"])

    def test_the_commands_it_suggests_hold_whatever_a_path_is_called(self):
        home = "/Users/a b"
        mine = {"home": home, "uid": 501, "mains": {}, "version": "", "rss": 0}
        paths = [home + "/it's; rm -rf x", home + "/plain", "/srv/$(id)", home]
        f = check.Findings()
        check.judge_there(f, "beta", mine, {"os": "linux", "home": "/x", "uid": 501, "trust": dict.fromkeys(paths, False)}, {}, "beta")
        said = [r["text"] for r in f.refusals]
        [made] = [re.search(r"`(sudo useradd .*) <name>`", t).group(1) for t in said if "useradd" in t]
        self.assertEqual(shlex.split(made)[-2:], ["-d", home])
        for path, text in zip(paths, [t for t in said if "ssh -t" in t]):
            words = shlex.split(re.search(r"\(`(.*)` from here\)", text).group(1))
            self.assertEqual(words[:3], ["ssh", "-t", "beta"])
            got = subprocess.run(["/bin/sh", "-c", words[3].replace("cd ", "printf %s ", 1).replace("&& claude", "")], capture_output=True, text=True,
                                 env={"HOME": home, "PATH": os.environ["PATH"]}).stdout
            self.assertEqual((len(words), got), (4, path))

    def test_again(self):
        self.assertEqual(check.again(self.sid, "0" * 16, Link(self.answers), self.parts), [])
        self.assertEqual(self.asked[-1]["only"], check.ASKED_AT_THE_CUT)
        self.far = {"policy": {"read_only": True, "ceiling": "auto"}, "disk": {"/": {"free": check.GB, "size": 500 * check.GB, "device": 1}}}
        self.parts.home.check = lambda s, to, op: {"refusals": ["Its owners changed."], "warnings": ["Not said now."]}
        self.assertEqual([r["code"] for r in check.again(self.sid, "0" * 16, Link(self.answers), self.parts)],
                         ["home", "read-only", "disk"])
        self.parts.home.check = lambda s, to, op=None: {}
        self.far = {"policy": {"read_only": False, "ceiling": "default"}}   # lowered while the session was copied
        self.assertEqual([r["code"] for r in check.again(self.sid, "0" * 16, Link(self.answers), self.parts)], ["ceiling"])
        self.far = {"unread": {"policy": "it does not parse"}}
        self.assertEqual([r["text"] for r in check.again(self.sid, "0" * 16, Link(self.answers), self.parts)],
                         ["beta could not say its policy: it does not parse."])
        self.far = {}
        self.parts.home.check = lambda s, to, op: {"refusals": [], "facts": {"owners": "now", "op": op}}
        asked = []

        def takes(facts):
            asked.append(facts)
            return {"refusals": ["It belongs to other people."]}
        self.far = {}
        link = Link(self.answers)
        real = link.call
        link.call = lambda verb, body, *a, **kw: {"takes": takes(body["takes"])} if "takes" in body else real(
            verb, body, *a, **kw)
        self.assertEqual([r["code"] for r in check.again(self.sid, "0" * 16, link, self.parts)], ["home_there"])
        self.assertEqual(asked, [{"owners": "now", "op": "0" * 16}], "the facts of the cut, not the check's")
        J = check.sminos.sibling_module("sminos_move_journal")
        with mock.patch.object(J, "read", return_value={"peer": {"machine": "s", "ref": "other"}}):
            self.assertIn("its enrollment changed", check.again(self.sid, "0" * 16, link, self.parts)[0]["text"])
        link.call = lambda verb, body, *a, **kw: {"takes": {"missing": "home"}} if "takes" in body else real(
            verb, body, *a, **kw)
        self.assertEqual([r["code"] for r in check.again(self.sid, "0" * 16, link, self.parts)], ["part"])
        self.parts.home.check = lambda s, to, op: time.sleep(9)
        with mock.patch.object(check, "AGAIN_S", 0.5):
            self.assertEqual([r["code"] for r in check.again(self.sid, "0" * 16, Link(self.answers), self.parts)][0], "home")
            self.parts.home.check = lambda s, to, op: {}
            tries, link = [], Link(self.answers)
            found = link.call

            def gone(verb, body, left):
                tries.append(left)
                if len(tries) < 3:
                    raise type("NoRoute", (Exception,), {})("lost for a moment")
                return found(verb, body, left)
            link.call = gone
            with mock.patch.object(check, "AGAIN_S", 30), mock.patch.object(check.time, "sleep", lambda s: None):
                self.assertEqual(check.again(self.sid, "0" * 16, link, self.parts), [])
            self.parts.home.check = lambda s, to, op: time.sleep(1) or {}
            for state, said in (("checking", []), ("resting", ["home"])):     # a slow machine: waited for while nothing stands still
                with mock.patch.object(J, "read", return_value={"state": state, "peer": {"machine": "s"}}):
                    self.assertEqual([r["code"] for r in check.again(self.sid, "0" * 16, Link(self.answers), self.parts)], said, state)

    def test_the_model_is_asked_for_again_at_the_cut(self):
        """Lost there meanwhile, or switched to since: what is started again is what the session runs on now. What this machine offers is the
        newest list it gave: here at the cut, in the check before it, or never."""
        J = check.sminos.sibling_module("sminos_move_journal")
        gateway = {**check.route({}, {}), "gateway": True}
        ops = iter("%016x" % n for n in range(1, 99))
        star, sun = ["claude/star-2[1m]", "claude/sun", "astra"], ["claude/sun"]
        for before, ours, theirs, model, lost in (
                (sun, star, sun, "star-2", True), (star, star, sun, "sun", False), (star, star, sun, "claude-opus-9", False), (star, sun, sun, "star-2", False),
                (star, None, sun, "astra", True), (star, None, star, "astra", False), (None, star, sun, "astra", True),
                (None, None, sun, "star-2", True), (None, None, sun, "opus", False), (star, star, None, "star-2", False)):
            op = next(ops)
            J.put(J.files(op, "check.json"), {"facts": {"here": {"models": {"names": before}}}})
            with self.subTest((before, ours, theirs, model)), mock.patch.object(
                    check.machine, "models", lambda s: {"state": "answers" if ours else "silent", "at": "x", "names": ours, "why": ""}):
                self.far = {"models": {"at": "x", "state": "answers", "names": theirs, "why": ""}, "route": gateway}
                self.parts.rest.facts = lambda s: {"options": {"permission_mode": "auto", "model": model}, "can_rest": True}
                said = ["The session runs on %s, which beta has no way to." % model] if lost else []
                self.assertEqual([r["text"] for r in check.again(self.sid, op, Link(self.answers), self.parts)], said)
                now = len(self.asked)   # and what it is started with in the end
                self.assertEqual((check.model(op, Link(self.answers), model), len(self.asked)), ([], now), "judged by the answer that is there")
                again = [r["text"] for r in check.model(op, Link(self.answers), "claude-sonnet-9")]
                self.assertEqual((again, len(self.asked)), ([], now + 1), "another one is asked for")
                self.assertEqual([r["text"] for r in check.model(op, Link(self.answers), model)], said, "and so is one switched to after that")
        link = Link(lambda obj: RuntimeError("cut"))
        self.assertIn("could not be told: cut.", check.model(op, link, "other")[0]["text"])

        def gone(s):
            raise RuntimeError("its bridge gave no answer")
        self.far, self.parts.rest.facts = {}, gone
        again = lambda: [r["text"] for r in check.again(self.sid, op, Link(self.answers), self.parts)]  # noqa: E731
        self.assertEqual(again(), ["What the session is doing could not be looked at again before the cut: its bridge gave no answer."])
        why = "The session's bridge gave no answer."   # as the part has it: an answer, with no model in it
        self.parts.rest.facts = lambda s: {"options": {}, "can_rest": False, "refusals": [{"code": "rest", "text": why}]}
        self.assertEqual(again(), [why])

    def test_what_was_asked_and_has_no_answer_refuses(self):
        """Each question there is, by itself: one that could not be answered and one that nothing is said of, first and at the cut."""
        os.makedirs(os.path.join(self.root, "devenv"))
        with open(os.path.join(self.root, "devenv", "setup.sh"), "w"):
            pass
        self.run_check()
        first = self.asked[0]
        self.assertEqual(first["only"], check.ASKED_FIRST + ("git",))
        self.assertLessEqual(set(check.ASKED_AT_THE_CUT), set(check.ASKED_FIRST))
        self.assertEqual(set(first["only"]) - set(check.there({"only": first["only"]})) - {"identity"}, set(), "all of them are known there")
        for name in (*first["only"], "trust", "set_up"):
            for far in ({"unread": {name: "it broke"}}, {}):
                with self.subTest((name, far)):
                    def answers(obj, name=name, far=far):
                        got = {**self.answers(obj), **far}
                        got.pop("machine" if name == "identity" else name, None)
                        return got
                    called = check.CALLED.get(name) or "its " + name
                    says = "beta could not say %s: it broke." % called if far else "beta did not say %s." % called
                    if not far and name in ("system", "move_v"):   # another sminos, which does not know the rest
                        says = "The sminos on beta (1.0) "
                    link = Link(answers)
                    report = check.run(self.sid, "beta", link, self.parts, limit=20, back="alpha")
                    where, other = ("warnings", "refusals") if name in check.ONLY_SAID else ("refusals", "warnings")
                    self.assertTrue([r for r in report[where] if r["text"].startswith(says)], report)
                    self.assertEqual(report[other], [])
                    self.assertEqual([r["text"] for r in check.again(self.sid, "0" * 16, link, self.parts)], [says] if name in check.ASKED_AT_THE_CUT else [])
        for name in ("trust", "disk"):   # and each folder that was asked after
            def one_less(obj, name=name):
                got = self.answers(obj)
                if name in got and "only" in obj:
                    got[name] = {k: v for k, v in got[name].items() if k != self.root}
                return got
            [r] = check.run(self.sid, "beta", Link(one_less), self.parts, limit=20, back="alpha")["refusals"]
            self.assertEqual(r["text"], "beta did not say %s: %s." % (check.CALLED[name], self.root))

    def test_a_gateway_that_lists_no_models_still_runs_through_this_machine(self):
        self.far = {"models": {"at": "x", "state": "answers", "names": None, "why": ""}, "route": {**check.route({}, {}), "via": "alpha", "gateway": True}}
        with mock.patch.object(check, "is_here", lambda host: True):
            self.assertIn("it stands still whenever this machine is off", " ".join(w["text"] for w in self.run_check()["warnings"]))

    def test_what_this_machine_lets_run_right_before_the_start(self):
        policy = check.sminos.sibling_module("sminos_policy")
        for held, mode, says in (({"ceiling": "default"}, "auto", "at most default"), ({"ceiling": "auto"}, "auto", ""),
                                 ({"ceiling": "auto", "read_only": True}, "default", "read-only"), ({"ceiling": "bypassPermissions"}, "", "(unknown) is none"),
                                 ({"ceiling": "bypassPermissions"}, "new", "(new) is none"), ({"ceiling": None}, "default", "could not be told")):
            with mock.patch.object(policy, "machine_policy", lambda: {"read_only": False, **held}):
                got = " ".join(check.may_run({"permission_mode": mode} if mode else None))
                self.assertTrue(says in got if says else got == "", (held, mode, got))


if __name__ == "__main__":
    unittest.main()
