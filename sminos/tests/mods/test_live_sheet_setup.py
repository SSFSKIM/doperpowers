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
  run's own socket name, whose socket file it removed (by the path the name resolves to, beside other servers'
  sockets it left), the background host's sweep by the run's own configuration directory;
- the failure (here, before any session id exists) left the run's panes and debug logs in a fresh directory outside
  the scratch root, the gateway's token redacted, though --keep was not given.

It also holds launch_dir_step, the answer to the trust dialog a launch given --add-dir raises on engine 2.1.337, to
the pane MAWS's probe recorded live (2026-12-06).

Run by tests/mods/run.sh (the sminos-mods gate).
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import socket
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


# The pane MAWS's probe recorded at a launch given --add-dir, engine 2.1.337 (MAWS's
# spikes/protocol-probe/fixtures/qsheet/qsheet-c9-rerun-2026-12-06/qsheet-c9-t-wd-launch-started.ndjson), its <root>
# kept for the directory a test puts there.
LAUNCH_PANE = """
──────────────────────────────────────────────────────────────────────────────────────────
 Adding a new directory:

 <root>/launched

 This session hasn't worked here before. Is this a directory you created or one you trust?
 Claude Code'll be able to read, edit, and execute files here. Its skills, commands, and agents load and can run commands, and so can the git settings of its repository.
 Your answer holds for this session. Starting Claude Code in this directory and trusting it there lasts, and covers its whole repository or everything below it.

 Security guide

 ❯ No, start without it
   Yes, add it

 Enter to confirm · Esc to exit



"""


def raised(fn):
    try:
        fn()
    except ValueError as e:
        return str(e)
    return None


def launch_step(m):
    root = "/tmp/brl.k3j9xq2a"
    pane = LAUNCH_PANE.replace("<root>", root)
    check(m.launch_dir_step(pane, root + "/launched") == m.LAUNCH_YES,
          "the launch's trust dialog over the directory given, its default selected, is answered yes")
    why = raised(lambda: m.launch_dir_step(pane, root + "/other"))
    check(why is not None and root + "/launched" in why,
          "the launch's trust dialog over another directory is refused (%r)" % why)
    moved = pane.replace(" ❯ No, start without it\n   Yes, add it", "   No, start without it\n ❯ Yes, add it")
    why = raised(lambda: m.launch_dir_step(moved, root + "/launched"))
    check(moved != pane and why is not None and "selection" in why,
          "the launch's trust dialog with another selection is refused (%r)" % why)
    check(m.launch_dir_step("\n\n", root + "/launched") is None
          and m.launch_dir_step(" Welcome back\n\n ❯ \n  ? for shortcuts", root + "/launched") is None,
          "a pane with no dialog yet is waited on")
    # The video case's live pane at the same dialog (2026-12-06), its first frame: both options drawn, no pointer.
    with open(os.path.join(HERE, "fixtures", "launch-dir-first-frame.txt")) as f:
        first = f.read().replace("<root>", root)
    added = root + "/added"
    check(m.launch_dir_step(first, added) == m.LAUNCH_WAIT,
          "the launch's trust dialog's first frame, no pointer drawn, is waited on")
    later = first.replace("   No, start without it", " ❯ No, start without it")
    d = m.LaunchDialog(added)
    check(later != first and d.step(first, 0.0) is None and d.step(first, 3.0) is None
          and d.step(later, 4.5) == m.LAUNCH_YES,
          "a dialog that gains its pointer on \"No, start without it\" within the bound is answered yes")
    why = raised(lambda: d.step(later, 5.0))
    check(why is not None and "after it was answered" in why, "a dialog that shows again once answered fails (%r)" % why)
    d = m.LaunchDialog(added)
    why = raised(lambda: [d.step(first, t) for t in (10.0, 12.0, 14.9, 15.1)])
    check(why is not None and "no pointer" in why and "Yes, add it" in why,
          "a dialog left with no pointer past the bound fails, naming the pane (%r)" % (why and why[:120]))
    other = " Do you trust the files in this folder?\n\n ❯ 1. Yes, proceed\n   2. No, exit\n\n Enter to confirm · Esc to exit"
    why = raised(lambda: m.launch_dir_step(other, root + "/launched"))
    check(why is not None and "trust the files" in why, "any other dialog is refused, naming what it shows (%r)" % why)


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
    home = tempfile.mkdtemp(prefix="lss-home.")
    os.environ["HOME"] = home     # the failure's durable directory is made under it
    os.environ.pop("LIVE_SHEET_BUDGET_USD", None)
    # tmux's socket folder for the run (under /tmp: a socket's path is short), holding its own server's socket, which a
    # killed server leaves behind, and two other servers' (#809).
    os.environ["TMUX_TMPDIR"] = tempfile.mkdtemp(prefix="lss-tmux.", dir="/tmp")
    sockets = os.path.join(os.path.realpath(os.environ["TMUX_TMPDIR"]), "tmux-%d" % os.getuid())
    os.mkdir(sockets, 0o700)
    others = ["default", "shl-%d" % (os.getpid() + 1)]
    held = []
    for name in ["shl-%d" % os.getpid()] + others:
        held.append(socket.socket(socket.AF_UNIX))
        held[-1].bind(os.path.join(sockets, name))
    spec = importlib.util.spec_from_file_location("live_sheet_check", os.path.join(HERE, "live-sheet-check.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    launch_step(m)

    calls = []      # every process the check would have started, as argv

    live = ["video"]   # the tmux sessions alive: the video session, whose open fails, until the case closes it

    def run(argv, *args, **kwargs):
        calls.append(list(argv))
        if "kill-session" in argv and argv[-1] in live:
            live.remove(argv[-1])
        out = "".join(n + "\n" for n in live) if "list-sessions" in argv else \
            "pane of %s: test-key\n" % argv[-1] if "capture-pane" in argv else ""
        return subprocess.CompletedProcess(argv, 0, out, "")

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
        probe = seen["plugins"][0] if seen["plugins"] else ""
        with open(os.path.join(probe, "hooks", "mods", "register.tsx")) if probe else io.StringIO("") as f:
            seen["module"] = f.read()
        with open(os.path.join(self.root, "debug-%s.log" % name), "w") as f:
            f.write("POST /v1/messages Authorization: Bearer test-key model=claude-haiku-5-5[1m]\n")
        raise Stop("the session would open")

    m.Sheet.open = open_
    swept = m.LB.Live.cleanup

    def cleanup(self):   # the settings as the case left them, read before the cleanup removes the scratch root
        with open(os.path.join(self.cfg, "settings.json")) as f:
            seen["after"] = json.load(f)
        swept(self)

    m.LB.Live.cleanup = cleanup
    guard = tempfile.mkdtemp(prefix="lss-guard.")
    os.makedirs(os.path.join(guard, ".claude-plugin"))
    with open(os.path.join(guard, ".claude-plugin", "plugin.json"), "w") as f:
        json.dump({"name": "guard", "version": "0.0.0"}, f)
    sys.argv = ["live-sheet-check.py", "--case", "video", "--guard-plugin", guard]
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
        check(seen["args"] == ["--add-dir", added] and m.GUARDED_NAME in seen["module"],
              "the session opens with the directory given at launch and the case's probe plugin (%r)" % seen["args"])
        settings = seen["settings"]
        hook = ((settings.get("hooks") or {}).get("PreToolUse") or [{}])[0]
        check("Read" in settings["permissions"]["allow"] and hook.get("matcher") == "Read",
              "the session's settings hold the broad Read rule and the PreToolUse hook on Read")
        after = seen["after"]
        check("hooks" not in after and "Read" not in after["permissions"]["allow"],
              "the settings are restored once the case ends")
        root, tmux = sheet.root, sheet.tmux
        host = "/tmp/cc-daemon-%d/%s/" % (os.getuid(), hashlib.sha256(sheet.cfg.encode()).hexdigest()[:8])
        strays = [c for c in calls if c[:1] == ["pgrep"]]
        check(strays and all(c == ["pgrep", "-f", root] for c in strays),
              "the stray check looks for the run's scratch root alone (%r)" % strays)
        check([tmux + ["kill-server"]] == [c for c in calls if c[-1:] == ["kill-server"]] and tmux[1:3] == [
            "-L", "shl-%d" % os.getpid()], "the tmux server killed is the run's own (%r)" % tmux)
        left = sorted(os.listdir(sockets))
        check(left == others, "the run's own tmux socket is removed, and no other server's (%r)" % left)
        check(m.Sheet.daemon_of(sheet) == host, "the background host swept is the run's configuration's (%r)" % host)
        base = os.path.join(home, ".local", "share", "sminos-live-sheet")
        saved = [os.path.join(base, d) for d in os.listdir(base)] if os.path.isdir(base) else []
        files = {}
        for d in saved:
            for n in os.listdir(d):
                with open(os.path.join(d, n)) as f:
                    files[n] = f.read()
        check(len(saved) == 1 and saved[0].endswith("-video") and ("  saved for the failure: %s" % saved[0]) in printed
              and not os.path.exists(root) and files.get("pane-video.txt") == "pane of video: <ANTHROPIC_AUTH_TOKEN>\n"
              and files.get("debug-video.log") == ("POST /v1/messages Authorization: Bearer <ANTHROPIC_AUTH_TOKEN> "
                                                   "model=<ANTHROPIC_DEFAULT_HAIKU_MODEL>\n")
              and [c for c in calls if "capture-pane" in c] == [tmux + ["capture-pane", "-p", "-S", "-", "-t", "video"]],
              "a failure before any session id leaves the pane (as the case closed it) and the debug log, redacted, "
              "outside the removed scratch root (%r: %r)" % (saved, files))
    finally:
        import shutil
        shutil.rmtree(guard, ignore_errors=True)
        shutil.rmtree(home, ignore_errors=True)
        for s in held:
            s.close()
        shutil.rmtree(os.environ["TMUX_TMPDIR"], ignore_errors=True)
        if sheet is not None:
            shutil.rmtree(sheet.root, ignore_errors=True)


if __name__ == "__main__":
    main()
    print("test_live_sheet_setup: %s" % ("%d failed" % len(FAILED) if FAILED else "all passed"))
    sys.exit(1 if FAILED else 0)
