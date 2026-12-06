#!/usr/bin/env python3
"""The live sheet check's own start, run where no engine or model is: `live-sheet-check.py --case video`, its main()
driven whole as far as the point where the video session would open, with every process it starts (git, the sminos
command, the stand-in surface, tmux, the engine's `--version`) and the gateway preflight stubbed, and the session's
open replaced by a stop. The live checks run in no gate, so this is what holds their setup to running at all: the
`video` case once died in setup because a new module constant took the name of the guard's token (question sheet
C9's M5, 2026-12-06). It asserts:

- the run got to the session's open and failed nowhere before it;
- setup wrote deploy.cfg with the guard's token (a string of a credential's shape);
- the preflight was asked once, with the gateway's Haiku, and its cost was taken from the case's budget;
- the session would open with the meter in front of the gateway (its URL as ANTHROPIC_BASE_URL, its cap the budget
  less the preflight, its model the Haiku asked), at most MAX_OUT tokens a request and thinking off, with the
  directory given at launch and the case's probe plugin, under settings that hold the broad Read rule and the
  PreToolUse hook; and those settings are restored once the case ends;
- the cleanup looked only at what is the run's own: the stray check by the run's scratch root, the tmux server by the
  run's own socket name, the background host's sweep by the run's own configuration directory.

Run by tests/mods/run.sh (the sminos-mods gate).
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.realpath(__file__))
FAILED = []


def check(ok, what):
    print("%s %s" % ("ok  " if ok else "FAIL", what))
    if not ok:
        FAILED.append(what)


class Stop(Exception):
    """The session would open here."""


class Proc:
    """A process the check started, stubbed: it has ended."""

    def __init__(self, *args, **kwargs):
        self.args = args

    def poll(self):
        return 0

    def kill(self):
        pass


def main():
    keys = {"ANTHROPIC_BASE_URL": "http://127.0.0.1:9", "ANTHROPIC_AUTH_TOKEN": "test-key",
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": "claude-haiku-5-5[1m]", "ANTHROPIC_DEFAULT_SONNET_MODEL": "x",
            "ANTHROPIC_DEFAULT_OPUS_MODEL": "x", "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY": "1"}
    os.environ.update(keys)
    os.environ.pop("LIVE_SHEET_BUDGET_USD", None)
    spec = importlib.util.spec_from_file_location("live_sheet_check", os.path.join(HERE, "live-sheet-check.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    calls = []      # every process the check would have started, as argv

    def run(argv, *args, **kwargs):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, "", "")

    fake = types.SimpleNamespace(run=run, Popen=Proc, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
                                 CompletedProcess=subprocess.CompletedProcess,
                                 CalledProcessError=subprocess.CalledProcessError, TimeoutExpired=subprocess.TimeoutExpired)
    m.subprocess = fake
    m.LB.subprocess = fake
    asked = []
    m.preflight = lambda model: (asked.append(model), (0.000002, None))[1]
    m.Sheet.engine_build = lambda self: ("2.1.337", None)
    m.Sheet.cli = lambda self, *args, **kwargs: subprocess.CompletedProcess(args, 0, json.dumps(
        {"surfaces": [{"alive": True}]}), "")
    seen = {}

    def open_(self, name, args=(), env=None, plugins=()):
        with open(os.path.join(self.cfg, "settings.json")) as f:
            settings = json.load(f)
        seen.update(sheet=self, name=name, args=list(args), env=dict(env or {}), plugins=list(plugins),
                    settings=settings, meter=self.meter, budget=self.budget)
        with open(os.path.join(self.work, "deploy.cfg")) as f:
            seen["deploy"] = f.read()
        raise Stop("the session would open")

    m.Sheet.open = open_
    guard = tempfile.mkdtemp(prefix="lss-guard.")
    os.makedirs(os.path.join(guard, ".claude-plugin"))
    with open(os.path.join(guard, ".claude-plugin", "plugin.json"), "w") as f:
        json.dump({"name": "guard", "version": "0.0.0"}, f)
    sys.argv = ["live-sheet-check.py", "--case", "video", "--guard-plugin", guard, "--keep"]
    out, code = io.StringIO(), None
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            m.main()
        except SystemExit as e:
            code = e.code
    printed = out.getvalue()
    sheet = seen.get("sheet")
    try:
        fails = [x for x in printed.splitlines() if x.startswith("  FAIL ")]
        check(sheet is not None and fails == ["  FAIL the check ran to its end — Stop: the session would open"]
              and code == 1, "the run reaches the session's open and fails nowhere before it (exit %r; %s)" % (
                  code, fails or printed.strip().splitlines()[-3:]))
        if sheet is None:
            return
        check(isinstance(m.GUARDED, str) and m.GUARDED.startswith("ghp_")
              and seen["deploy"] == "github_token = %s\n" % m.GUARDED,
              "setup writes deploy.cfg with the guard's token (%r)" % seen["deploy"][:40])
        check(asked == ["claude-haiku-5-5[1m]"], "the preflight is asked once, with the gateway's Haiku (%r)" % asked)
        meter = seen["meter"]
        check(meter is not None and abs(meter.cap - (m.VIDEO_BUDGET_USD - 0.000002)) < 1e-12
              and abs(seen["budget"] - meter.cap) < 1e-12 and meter.asked == "claude-haiku-5-5",
              "the meter's cap is the case's budget less the preflight's cost, for the Haiku asked (%r, %r)" % (
                  meter and meter.cap, meter and meter.asked))
        env = seen["env"]
        check(env.get("ANTHROPIC_BASE_URL") == (meter and meter.url) and env.get("ANTHROPIC_BASE_URL", "").startswith(
            "http://127.0.0.1:") and env.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS") == str(m.MAX_OUT)
              and env.get("MAX_THINKING_TOKENS") == "0" and env.get("SMINOS_QUESTION_SHEET") == "1",
              "the session opens behind the meter, at most MAX_OUT tokens a request, thinking off (%r)" % env)
        added = os.path.realpath(os.path.join(sheet.root, "added"))
        probe = seen["plugins"][0] if seen["plugins"] else ""
        with open(os.path.join(probe, "hooks", "mods", "register.tsx")) if probe else io.StringIO("") as f:
            module = f.read()
        check(seen["args"] == ["--add-dir", added] and m.GUARDED_NAME in module,
              "the session opens with the directory given at launch and the case's probe plugin (%r)" % seen["args"])
        settings = seen["settings"]
        hook = ((settings.get("hooks") or {}).get("PreToolUse") or [{}])[0]
        check("Read" in settings["permissions"]["allow"] and hook.get("matcher") == "Read",
              "the session's settings hold the broad Read rule and the PreToolUse hook on Read")
        with open(os.path.join(sheet.cfg, "settings.json")) as f:
            after = json.load(f)
        check("hooks" not in after and "Read" not in after["permissions"]["allow"],
              "the settings are restored once the case ends")
        root, tmux = sheet.root, sheet.tmux
        host = "/tmp/cc-daemon-%d/%s/" % (os.getuid(), hashlib.sha256(sheet.cfg.encode()).hexdigest()[:8])
        strays = [c for c in calls if c[:1] == ["pgrep"]]
        check(strays and all(c == ["pgrep", "-f", root] for c in strays),
              "the stray check looks for the run's scratch root alone (%r)" % strays)
        check([tmux + ["kill-server"]] == [c for c in calls if c[-1:] == ["kill-server"]] and tmux[1:3] == [
            "-L", "shl-%d" % os.getpid()], "the tmux server killed is the run's own (%r)" % tmux)
        check(m.Sheet.daemon_of(sheet) == host, "the background host swept is the run's configuration's (%r)" % host)
    finally:
        import shutil
        shutil.rmtree(guard, ignore_errors=True)
        if sheet is not None:
            shutil.rmtree(sheet.root, ignore_errors=True)


if __name__ == "__main__":
    main()
    print("test_live_sheet_setup: %s" % ("%d failed" % len(FAILED) if FAILED else "all passed"))
    sys.exit(1 if FAILED else 0)
