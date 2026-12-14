#!/usr/bin/env python3
"""The listing tool's one call, `sminos listing -` (the sminos agent tools
spec, docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md, B7 and
acceptance A9), against the test engine:

- the default view: the project's sessions, then the caller's own
  subagents, in one call;
- every row opens with an address SendMessage's `to` takes, and each one
  reaches its session through `say --to` (the route SendMessage's `@` takes);
  no `@` in a row is a machine's;
- the filters pick the rows `sminos list` picks with the same filters;
- a question is `find`'s, an address `who`'s, whose reach names SendMessage;
- the machine view tells where a thread starts from this session apart from
  the rest of the directory, by the threads' own routes;
- an input that is no input of the tool, or two views at once, is refused
  before anything is read; a call with no session too.

Hermetic: test_say_to.Rig (test_wake.Engine: HOME, SMINOS_HOME and the
engine's state temporary). Run: python3 -B sminos/tests/test_listing.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import io
import json
import os
import re
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_say_to import AGENT, Rig  # noqa: E402
from test_subagents import Rows, Session  # noqa: E402
from test_wake_seat import sminos  # noqa: E402
import sminos_agent_threads as agent_threads  # noqa: E402

ROW = re.compile(r"^  (@\S+|@\"[^\"]+\")")


class Listing(Rig):
    def listing(self, sender, given=None):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sender}), \
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps(given or {}))):
            return self.cli("listing", "-")

    def addresses(self, out):
        return [m.group(1) for m in map(ROW.match, out.splitlines()) if m]

    def test_one_call_lists_the_projects_sessions_then_your_subagents(self):
        a = self.live_sender("sender-a")
        self.live("rover")
        self.live("scout")
        code, out = self.listing(a)
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(self.addresses(out)), ["@rover", "@scout", "@sender-a"], out)
        self.assertIn('you: sender-a [%s], reached as "@%s/%s"' % (a[:8], self.p.id, a[:8]), out)
        self.assertIn("your subagents", out)
        self.assertNotIn("sminos list --subagents", out, "the tool's own view replaces the summary line")
        for line in out.splitlines():
            if ROW.match(line):
                self.assertNotRegex(line.split(" ", 3)[-1], r"(^|\s)@%s\b" % re.escape(sminos.host_name()),
                                    "a machine is `on <machine>`, never an @")
                self.assertIn("on " + sminos.host_name(), line)

    def test_every_rows_address_reaches_its_session_as_sendmessages_to(self):
        a = self.live_sender("sender-a")
        boxes = dict((name, self.live(name)) for name in ("rover", "scout"))
        code, out = self.listing(a)
        self.assertEqual(code, 0, out)
        for name, (sid, box) in boxes.items():
            [to] = [t for t in self.addresses(out) if t == "@" + name]
            code, said = self.to(to, "hello %s" % name, a)
            self.assertEqual((code, self.lines(said)), (0, ["%s: sent" % name]), said)
            self.assertIn("hello %s" % name, self.received(box)[-1])

    def test_an_alias_two_sessions_answer_to_is_given_by_what_reaches_one(self):
        a = self.live_sender("sender-a")
        boxes = [self.live("twin")[1], self.live("twin")[1]]
        code, out = self.listing(a)
        self.assertEqual(code, 0, out)
        got = [t for t in self.addresses(out) if t not in ("@sender-a",)]
        self.assertEqual(len(got), 2, out)
        reached = []
        for to in got:
            code, said = self.to(to, "which one: %s" % to, a)
            self.assertEqual(code, 0, said)
            reached.append([i for i, box in enumerate(boxes) if any(to in f for f in self.received(box))])
        self.assertEqual(sorted(reached), [[0], [1]], "each address reaches its own row's session alone")

    def test_your_and_a_members_subagents_carry_agent_addresses_that_reach_them(self):
        a = self.live_sender("sender-a")
        rover, box = self.live("rover")
        now = time.time()
        Session(os.path.dirname(sminos.session_config_dir(rover)), session=rover).agent(
            AGENT, [Rows.prompt(now - 60), Rows.call(now - 30, "t1", "Bash")], now - 30,
            meta={"description": "probe the parser"})
        sminos._TINDEX.at = None
        sminos._TINDEXES.clear()
        sminos.forget_caches()
        address = sminos.agent_address(self.p.id, rover, AGENT)
        code, out = self.listing(rover, {"view": "subagents"})
        self.assertEqual(code, 0, out)
        [row] = [ln for ln in out.splitlines() if AGENT in ln]
        self.assertTrue(row.endswith(address), out)
        self.assertIn("one of yours is also reached by its id or name alone", out)
        code, out = self.listing(a, {"subagents_of": "rover"})
        self.assertEqual(code, 0, out)
        self.assertIn("subagents of rover", out)
        self.assertTrue([ln for ln in out.splitlines() if AGENT in ln][0].endswith(address), out)
        self.bridge[rover] = "ok"
        code, said = self.to(address, "for your helper", a)
        self.assertEqual((code, [(s, b["agentId"]) for s, b in self.told]), (0, [(rover, AGENT)]), said)

    def test_the_filters_pick_the_rows_list_picks(self):
        a = self.live_sender("sender-a")
        self.live("rover")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": a}):
            _, plain = self.cli("list", "--org", "--json")
        want = sorted(r["short"] for r in json.loads(plain))
        code, out = self.listing(a, {"org": True})
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(re.search(r"\[(\w{8})\]", ln).group(1) for ln in out.splitlines()
                                if ROW.match(ln)), want)
        code, out = self.listing(a, {"words": ["rover"]})
        self.assertEqual((code, self.addresses(out)), (0, ["@rover"]), out)
        code, out = self.listing(a, {"machines": ["no-such-machine"]})
        self.assertEqual((code, self.addresses(out)), (0, []), out)

    def test_a_question_is_finds_and_an_address_whos_with_sendmessage_named(self):
        a = self.live_sender("sender-a")
        rover, _ = self.live("rover")
        asked = []
        with mock.patch.object(sminos, "cmd_find", lambda ns: asked.append((ns.question, ns.all))):
            code, out = self.listing(a, {"question": "who knows the parser?"})
        self.assertEqual((code, asked), (0, [(["who knows the parser?"], False)]), out)
        code, out = self.listing(a, {"who": "@rover"})
        self.assertEqual(code, 0, out)
        self.assertIn('reach: SendMessage to "@rover"', out)
        code, out = self.listing(a, {"who": "rover"})
        self.assertEqual(code, sminos.EXIT_USAGE, out)

    def test_a_wrong_input_or_two_views_are_refused_before_anything_is_read(self):
        a = self.live_sender("sender-a")
        for given, why in (({"bogus": 1}, "bogus is no input"), ({"org": "yes"}, "org is a boolean"),
                           ({"projects": "p"}, "projects is a list"), ({"view": "everything"}, "view is one of"),
                           ({"question": "q", "who": "@x"}, "one view a call"),
                           ({"view": "machines", "subagents_of": "x"}, "one view a call")):
            with self.subTest(given=given):
                code, out = self.listing(a, given)
                self.assertEqual(code, sminos.EXIT_USAGE, out)
                self.assertIn(why, out)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        with mock.patch.object(sys, "stdin", io.StringIO("{}")):
            code, out = self.cli("listing", "-")
        self.assertEqual(code, sminos.EXIT_USAGE, out)
        self.assertIn("a session's", out)
        self.assertFalse(sminos.ADDRESSED, "a call leaves the plain rendering behind it")


class Argv(unittest.TestCase):
    """The input as list's flags: each filter the flag `sminos list` takes for it."""

    def test_each_filter_its_flag(self):
        L = sminos.sibling_module("sminos_listing")
        self.assertEqual(L.list_argv({"projects": ["a", "b"], "machines": ["mini"], "states": ["idle", "busy"],
                                      "channels": ["desk", "ops"], "here": True, "all": True, "words": ["x y"]}),
                         ["list", "--project", "a,b", "--here", "--machine", "mini", "--state", "idle,busy",
                          "--channel", "desk", "--channel", "ops", "--all", "--", "x y"])
        self.assertEqual(L.list_argv({"org": True}), ["list", "--org", "--"])
        self.assertEqual(L.list_argv({"words": ["parser"]}), ["list", "--org", "--", "parser"],
                         "words alone widen as any filter does, never read as a project's name")
        self.assertEqual(L.list_argv({}), ["list", "--"])
        self.assertEqual(L.subagents_argv({"done": 3, "depth": 2, "all": True}, "rover"),
                         ["list", "--subagents", "rover", "--done", "3", "--depth", "2", "--all"])


class Hosts(unittest.TestCase):
    """The machine view, by the routes route_now and locate take (B10)."""

    def view(self, hosts, names, retired=(), enrolled=True, devcloud=True):
        with mock.patch.object(sminos, "enrollment", lambda: {"machine": "macbook"} if enrolled else None), \
                mock.patch.object(sminos, "host_name", lambda: "macbook"), \
                mock.patch.object(sminos, "is_self", lambda n, *a, **k: n.lower() == "macbook"), \
                mock.patch.object(sminos, "machine_retired", lambda n: n in retired), \
                mock.patch.object(sminos.threads_module(), "find_devcloud",
                                  lambda: ("plugin", "/x/devcloud") if devcloud else (None, "nowhere")), \
                mock.patch.object(agent_threads, "devcloud_hosts", lambda: hosts), \
                mock.patch.object(agent_threads, "org_names",
                                  lambda: ({n.lower(): n for n in names}, "") if names is not None else (None, "unread")):
            rows, notes = agent_threads.hosts_view()
        return {r["machine"]: (r["start"], r.get("how") or r.get("why")) for r in rows}, notes

    def test_this_machine_live_vms_and_a_new_vm_start_one_and_the_rest_say_why_not(self):
        hosts = ({"dc-a": {"name": "dc-a", "state": "running"}, "dc-b": {"name": "dc-b", "state": "stopped"},
                  "dc-x": {"name": "dc-x", "state": "online"}}, "")
        got, notes = self.view(hosts, ["macbook", "mini", "dc-a", "dc-b", "dc-old"], retired=("dc-old",))
        self.assertEqual({m for m, (start, _) in got.items() if start}, {"macbook", "(a new VM)", "dc-a"})
        self.assertIn('subagent_type "sminos:thread@dc-a"', got["dc-a"][1])
        self.assertIn("another Mac", got["mini"][1])
        self.assertIn("not live (stopped)", got["dc-b"][1])
        self.assertIn("retired", got["dc-old"][1])
        self.assertIn("does not list", got["dc-x"][1], "a devcloud host outside the org's directory starts none")
        self.assertIn('isolation "remote"', got["(a new VM)"][1])
        self.assertTrue(any("reach" in n for n in notes))

    def test_where_devcloud_cannot_answer_a_machine_is_unknown_never_guessed(self):
        got, _ = self.view((None, "devcloud vm ls gave no answer"), ["macbook", "mini"])
        self.assertEqual(got["mini"][0], False)
        self.assertIn("not known whether it is a devcloud VM", got["mini"][1])

    def test_not_enrolled_or_without_devcloud_this_machine_alone(self):
        got, notes = self.view(({}, ""), ["mini"], enrolled=False, devcloud=False)
        self.assertEqual(list(got), ["macbook"])
        self.assertIn("not enrolled", notes[0])


if __name__ == "__main__":
    unittest.main()
