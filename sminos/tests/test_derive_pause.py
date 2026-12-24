#!/usr/bin/env python3
"""derive's forks when the engine stalls (ticket #911): a usage limit made
every headless fork hang to its timeout for days, two a run, each line in
daemon.log saying only that it timed out.

- A fork killed at its timeout says what its engine said on its stream-json
  stdout: a retry and its HTTP status, a limit and its reset, a turn that
  started with nothing after it, or nothing printed at all.
- Forks of DERIVE_PAUSE_AFTER different members that stall in a row pause
  `derive --all`: said once in daemon.log, no fork started after it, one
  probe fork once DERIVE_RETRY has passed, and the forks' lines after it say
  "possibly a usage limit" when nothing else is known.
- A fork that answers ends the pause at once: the same run forks the rest;
  a member's own derive is not held by the pause, and its answer ends it.
  A fork that failed otherwise (its own session's trouble) neither counts
  toward the row nor breaks it, nor ends a pause.
- A limit the engine reported with its reset pauses at once and holds every
  fork until the reset, then probes at once.

Hermetic: test_threads.Machine's temporary HOME and SMINOS_HOME, live
members whose sessions are `sleep`s, and the real headless fork running a
`claude` stand-in (ENGINE, first on PATH) that answers, fails on a limit, or
hangs after printing what a stalled engine prints, per member
($FAKE_ENGINE_STATE/modes.json).
Run: python3 -B sminos/tests/test_derive_pause.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import BASE, sminos  # noqa: E402
import test_summary  # noqa: E402

THREE = test_summary.THREE

# The `claude` stand-in: a headless fork (`-p --resume <session>`) does what modes.json says for its session ("*"
# for any other): `answer` (its turn's frames, its result, and a frame after the result, as the engine may print),
# `limit` (a rejected rate_limit_event resetting at modes.json's "resets", then the error result, exit 1),
# `error` (an error result of no limit, exit 1), `retry` (its turn started, a retry of a 429, then a hang),
# `started` (its turn started, then a hang), `silent` (a hang, nothing printed). Each call's session goes to
# calls.log.
ENGINE_BIN = os.path.join(BASE, "engine-bin")
os.makedirs(ENGINE_BIN, exist_ok=True)
with open(os.path.join(ENGINE_BIN, "claude"), "w") as _f:
    _f.write(r'''#!/usr/bin/env python3
import json, os, sys, time
argv = sys.argv[1:]
state = os.environ["FAKE_ENGINE_STATE"]
session = argv[argv.index("--resume") + 1] if "--resume" in argv else ""
with open(os.path.join(state, "calls.log"), "a") as f:
    f.write(session + "\n")
with open(os.path.join(state, "modes.json")) as f:
    modes = json.load(f)
mode = modes.get(session) or modes.get("*") or "answer"
fork = argv[argv.index("--session-id") + 1] if "--session-id" in argv else ""


def say(**frame):
    print(json.dumps({**frame, "session_id": fork}), flush=True)


if mode != "silent":
    say(type="system", subtype="init", model="haiku")
if mode == "answer":
    say(type="assistant", message={"role": "assistant", "content": [{"type": "text", "text": modes["answer"]}]})
    say(type="result", subtype="success", is_error=False, result=modes["answer"],
        usage={"input_tokens": 5, "output_tokens": 7})
    say(type="system", subtype="session_state_changed", state="idle")
    sys.exit(0)
if mode == "limit":
    say(type="rate_limit_event", rate_limit_info={"status": "rejected", "resetsAt": modes["resets"],
                                                  "rateLimitType": "five_hour"})
    say(type="result", subtype="success", is_error=True, api_error_status=429,
        result="You've hit your limit")
    sys.exit(1)
if mode == "error":
    say(type="result", subtype="success", is_error=True, api_error_status=500, result="API Error: 500")
    sys.exit(1)
if mode == "retry":
    say(type="system", subtype="api_retry", attempt=3, max_retries=15, retry_delay_ms=4000, error_status=429,
        error="rate_limit")
time.sleep(60)
''')
os.chmod(os.path.join(ENGINE_BIN, "claude"), 0o755)

PAUSED_LINE = "derive --all starts no fork until one answers"
POSSIBLY = "possibly a usage limit (every fork timing out)"


class Stalls(test_summary.Deriving):
    def setUp(self):
        super().setUp()
        self.state = os.path.join(self.home, "engine")
        os.makedirs(self.state)
        self.modes({})
        saved = {k: os.environ.get(k) for k in ("PATH", "FAKE_ENGINE_STATE", "SMINOS_DERIVE_TIMEOUT")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        os.environ.update(PATH=ENGINE_BIN + os.pathsep + os.environ["PATH"], FAKE_ENGINE_STATE=self.state,
                          SMINOS_DERIVE_TIMEOUT="1")

    def modes(self, modes, answer="Owns the parser.\n" + THREE):
        with open(os.path.join(self.state, "modes.json"), "w") as f:
            json.dump({"answer": answer, **modes}, f)

    def calls(self):
        try:
            with open(os.path.join(self.state, "calls.log")) as f:
                return f.read().split()
        except FileNotFoundError:
            return []

    def members(self, n):
        """`n` live members, each with its tool calls, in the order derive --all asks them (no line yet)."""
        sids = [self.live()[0] for _ in range(n)]
        sminos.forget_caches()
        order = [m.session for _, m, _ in sminos.derive_order([(self.p, m) for m in sminos.members(self.p)])]
        return [s for s in order if s in sids]

    def all(self):
        """`derive --all --changes`, as the daemon runs it: (exit, output, the sessions it forked)."""
        before = len(self.calls())
        code, out = self.cli("derive", "--all", "--changes")
        return code, out, self.calls()[before:]

    def daemon_log(self):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon.log")) as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def pause(self):
        return sminos.derive_pause_read()

    def age_pause(self, seconds, **fields):
        """The pause as kept, its times moved `seconds` back, then `fields` set."""
        d = self.pause()
        for k in ("since", "probe", "until"):
            if k in d:
                d[k] -= seconds
        d.update(fields)
        sminos.write_json(sminos.derive_pause_path(), d)

    def alias(self, sid):
        return self.member(sid).alias


class Reasons(Stalls):
    """(1): a fork killed at its timeout says what its engine said."""

    def test_a_retry_its_engine_reported_is_the_reason(self):
        sid, = self.members(1)
        self.modes({"*": "retry"})
        code, out = self.cli("derive", sid)
        self.assertEqual(code, 1, out)
        self.assertIn("derive %s failed: the fork timed out after 1s: the engine was retrying its request "
                      "(HTTP 429 rate_limit, attempt 3 of 15); nothing recorded" % self.alias(sid), out)

    def test_a_turn_that_started_and_one_that_never_did_are_told_apart(self):
        sid, = self.members(1)
        self.modes({"*": "started"})
        _, out = self.cli("derive", sid)
        self.assertIn("the fork timed out after 1s: the engine started its turn and reported no reply, retry or "
                      "limit; nothing recorded", out)
        self.modes({"*": "silent"})
        _, out = self.cli("derive", sid)
        self.assertIn("the fork timed out after 1s: the engine printed nothing: its turn never started; nothing "
                      "recorded", out)
        self.assertNotIn(POSSIBLY, out, "one member's forks pause nothing")
        self.assertEqual(self.pause().get("since"), None)

    def test_an_answer_is_its_result_line_whatever_the_engine_prints_after_it(self):
        sid, = self.members(1)
        code, out = self.cli("derive", sid)
        self.assertEqual(code, 0, out)
        self.assertIn("%s: Owns the parser." % self.alias(sid), out)


class Pause(Stalls):
    """(2): forks of three members stalling in a row pause derive --all until one answers."""

    def stall_three(self, n):
        sids = self.members(n)
        self.modes({"*": "silent"})
        code, out, forked = self.all()
        self.assertEqual(forked, sids[:3], "three forks, then none: %s" % out)
        return sids, out

    def test_three_stalled_members_pause_derive_all_said_once(self):
        sids, out = self.stall_three(4)
        a, b, c, d = (self.alias(s) for s in sids)
        self.assertNotIn(POSSIBLY, out.split("derive %s failed" % c)[0], "the first two: the pause was not on")
        self.assertIn("derive %s failed: the fork timed out after 1s: the engine printed nothing: its turn never "
                      "started; %s; nothing recorded" % (c, POSSIBLY), out)
        log = self.daemon_log()
        self.assertEqual(log.count(PAUSED_LINE), 1, log)
        self.assertIn("derive: the forks of 3 members in a row stalled (%s, %s, %s): %s; %s, with one probe fork an "
                      "hour" % (a, b, c, POSSIBLY, PAUSED_LINE), log)
        self.assertNotIn(d, out, "the fourth member is held quietly: the log said why once")
        self.assertTrue(os.path.exists(sminos.derive_pause_path()))
        self.assertTrue(sminos.derive_pause_path().startswith(os.path.join(os.environ["SMINOS_HOME"], "daemon", "")))
        # The next runs start nothing, and say nothing more.
        for _ in range(2):
            _, _, forked = self.all()
            self.assertEqual(forked, [])
        self.assertEqual(self.daemon_log().count(PAUSED_LINE), 1)
        # A run by hand says why it holds a member.
        _, out = self.cli("derive", "--all")
        self.assertIn("%s: not derived — forks are paused since " % d, out)
        self.assertIn("the next probe in ", out)

    def test_one_probe_an_hour_until_a_fork_answers(self):
        sids, _ = self.stall_three(4)
        self.age_pause(sminos.DERIVE_RETRY + 1)
        _, out, forked = self.all()
        self.assertEqual(forked, [sids[3]], "one probe, of the member not held out by its own failure")
        self.assertIn("%s; nothing recorded" % POSSIBLY, out)
        _, _, forked = self.all()
        self.assertEqual(forked, [], "the next probe an hour after this one")
        self.assertIsNotNone(self.pause().get("since"), "still paused")

    def test_a_probe_that_answers_ends_the_pause_and_the_run_forks_the_rest(self):
        sids, _ = self.stall_three(5)
        self.modes({"*": "answer"})
        self.age_pause(sminos.DERIVE_RETRY + 1)
        code, out, forked = self.all()
        self.assertEqual(code, 0, out)
        self.assertEqual(forked, sids[3:], "the probe answered, and the next member was forked at once")
        self.assertIn("derive: the fork of %s answered: derive --all forks again (paused since " % self.alias(sids[3]),
                      self.daemon_log())
        self.assertEqual(self.pause(), {}, "nothing kept")
        self.assertIn("%s: Owns the parser." % self.alias(sids[4]), out)

    def test_a_members_own_derive_is_not_held_and_its_answer_ends_the_pause(self):
        sids, _ = self.stall_three(4)
        self.assertNotEqual(self.pause(), {})
        self.modes({"*": "answer"})
        code, out = self.cli("derive", sids[0])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.calls()[-1], sids[0], "forked though paused")
        self.assertEqual(self.pause(), {})
        _, _, forked = self.all()
        self.assertEqual(forked, [sids[3]], "derive --all forks again at once")

    def test_a_failure_that_is_no_stall_neither_counts_nor_breaks_the_row(self):
        """A fork that failed on something of its own session's (an error result of no limit) says nothing of
        the account: the row runs on past it, and it is no answer to end a pause."""
        sids = self.members(5)
        self.modes({"*": "silent", sids[1]: "error"})
        _, out, forked = self.all()
        self.assertEqual(forked, sids[:4], "four forks, the error among them: %s" % out)
        self.assertEqual([x["session"] for x in self.pause()["streak"]], [sids[0], sids[2], sids[3]])
        self.assertIn(PAUSED_LINE, self.daemon_log())
        self.modes({"*": "error"})
        self.age_pause(sminos.DERIVE_RETRY + 1)
        _, _, forked = self.all()
        self.assertEqual(forked, [sids[4]], "the probe")
        self.assertIsNotNone(self.pause().get("since"), "an error is no answer: still paused")

    def an_hour_on(self):
        """An hour passes: the pause's times and every failed member's stamp move back."""
        self.age_pause(sminos.DERIVE_RETRY + 1)
        stamps = os.path.join(os.environ["SMINOS_HOME"], "derive-failed")
        for name in os.listdir(stamps) if os.path.isdir(stamps) else []:
            t = os.path.getmtime(os.path.join(stamps, name)) - sminos.DERIVE_RETRY - 1
            os.utime(os.path.join(stamps, name), (t, t))

    def test_the_probes_go_round_the_members(self):
        """A member whose every fork times out keeps its place in derive's order, and its hold ends as the next
        probe falls due: the probe goes to the member probed longest ago, never to it every hour."""
        sids, _ = self.stall_three(5)
        probes = []
        for _ in range(4):
            self.an_hour_on()
            _, _, forked = self.all()
            probes += forked
        self.assertEqual(probes, sids[:4], "one probe an hour, each to the member probed longest ago, or never")
        self.modes({"*": "answer"})
        self.an_hour_on()
        _, _, forked = self.all()
        self.assertEqual(forked[0], sids[4], "the fifth hour's probe is the member not yet probed")
        self.assertEqual(self.pause(), {}, "it answered")

    def test_a_probe_whose_fork_never_started_is_handed_back(self):
        """A probe for a member whose fork may not start (refused where it works, held) tested nothing: the next
        member probes in the same run."""
        sids, _ = self.stall_three(5)
        self.modes({"*": "answer"})
        self.age_pause(sminos.DERIVE_RETRY + 1)
        real = sminos.derive_line

        def derive_line(project, m, prompt, **kw):
            if m.session == sids[3]:
                raise sminos.DeriveSkipped("a protected folder")
            return real(project, m, prompt, **kw)
        with mock.patch.object(sminos, "derive_line", derive_line):
            _, out, forked = self.all()
        self.assertEqual(forked, [sids[4]], "the probe passed to the next member, which answered: %s" % out)
        self.assertEqual(self.pause(), {})

    def test_a_probe_whose_engine_could_not_start_is_handed_back(self):
        """The same for a fork whose engine never ran (its member's directory gone, say)."""
        sids, _ = self.stall_three(5)
        self.modes({"*": "answer"})
        self.age_pause(sminos.DERIVE_RETRY + 1)
        fork = sminos.sibling_module("sminos_fork")
        real, started = fork.subprocess.Popen, []

        def popen(*a, **kw):
            started.append(1)
            if len(started) == 1:
                raise FileNotFoundError(2, "No such file or directory", kw.get("cwd"))
            return real(*a, **kw)
        with mock.patch.object(fork.subprocess, "Popen", popen):
            _, out, forked = self.all()
        self.assertIn("the fork did not start", out)
        self.assertEqual(forked, [sids[4]], "the next member probed, and answered: %s" % out)
        self.assertEqual(self.pause(), {})

    def test_another_config_dirs_forks_neither_start_nor_end_this_pause(self):
        """Forks run on their config dir's login: a limit met under another dir pauses that dir's forks alone."""
        sids = self.members(2)
        other = os.path.join(self.home, "other-config")
        member = self.member(sids[0])
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": other}):
            self.assertTrue(sminos.derive_pause_note(member, True, {"resets": time.time() + 3600, "kind": "five_hour"}))
            theirs = sminos.derive_pause_path()
        self.assertNotEqual(sminos.derive_pause_path(), theirs)
        self.assertEqual(self.pause(), {}, "this dir's forks are not paused")
        _, _, forked = self.all()
        self.assertEqual(forked, sids)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": other}):
            self.assertIsNotNone(self.pause().get("since"), "nor did their answers end the other's")

    def test_a_fork_that_answers_between_stalls_breaks_the_row(self):
        sids = self.members(3)
        self.modes({"*": "silent", sids[1]: "answer"})
        _, _, forked = self.all()
        self.assertEqual(forked, sids)
        self.assertEqual([x["session"] for x in self.pause().get("streak")], [sids[2]])
        self.assertNotIn(PAUSED_LINE, self.daemon_log())


class Limit(Stalls):
    """(3): a limit reported with its reset holds the forks until then."""

    def test_a_reported_reset_pauses_at_once_and_holds_until_it_passes(self):
        sids = self.members(3)
        resets = int(time.time()) + 7200
        self.modes({"*": "limit", "resets": resets})
        code, out, forked = self.all()
        self.assertEqual(forked, sids[:1], "one fork, failed fast on the limit: %s" % out)
        self.assertIn("the fork failed (exit 1): You've hit your limit; nothing recorded", out)
        until = time.strftime("%Y-%m-%d %H:%MZ", time.gmtime(resets))
        self.assertIn("derive: the fork of %s met a usage limit (five_hour) until %s: derive --all starts no fork "
                      "until then" % (self.alias(sids[0]), until), self.daemon_log())
        self.assertEqual(self.pause()["until"], resets)
        # An hour on, the reset still ahead: no probe.
        self.age_pause(sminos.DERIVE_RETRY + 1, until=resets)
        _, _, forked = self.all()
        self.assertEqual(forked, [])
        _, out = self.cli("derive", "--all")
        self.assertIn("forks are paused until %s: the engine reported a usage limit" % until, out)
        # The reset passed: a probe at once.
        self.age_pause(0, until=time.time() - 1, since=time.time() - 60)
        self.modes({"*": "answer"})
        _, _, forked = self.all()
        self.assertEqual(forked, sids[1:], "the probe answered, the rest forked")
        self.assertEqual(self.pause(), {})


if __name__ == "__main__":
    unittest.main()
