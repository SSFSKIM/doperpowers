#!/usr/bin/env python3
"""Live check of the compact mod against what comes between a compact call and its resume prompt.

Real terminal sessions of the installed engine, one per scenario, with the
plugin and a scripted model: a local server answers every model request from
the script a prompt names (`@@name`), so the check spends no model call,
needs no key, and decides how long a summary takes, which is the time the
races need. What only a running engine shows, pinned:

- quiet: nothing else happens: the call's turn ends, the conversation
  compacts, and the resume prompt starts the next turn at once;
- waiting, notification: a prompt, or a background command's end, that
  arrives during the compaction starts the first turn after it. That turn's
  first request carries the resume prompt, once, and none is queued behind it;
- chain: that turn compacts again at once: the second compaction runs at its
  end, and nothing of the first starts a turn ahead of it;
- reload: a /reload-plugins that replaces the plugin and waits for the
  call's turn outruns the compaction; the new module makes it;
- before, during, after: the process is killed before the compaction, while
  it runs, or as the resume prompt starts its turn, and another resumes the
  session: it goes on from there;
- late, fork: the same, but the session is resumed an hour later, or as a
  fork: nothing happens;
- stop, clear: Esc on the compaction, or a /clear typed over it, ends the
  request: no resume prompt comes, and a process that resumes the
  conversation takes nothing up;
- starting: a plugin update that comes due while a prompt's settings hook
  still runs, before the engine says the turn started, reloads after that
  turn and is not queued behind it.

Everything is in a temporary HOME, removed at the end with the sessions, a
tmux server of its own and the model. About five minutes.

    tests/mods/live-compact-owed-check.py [--only NAME[,NAME]] [--repo DIR] [--keep]

--repo runs another checkout of the plugin, for contrast (`git archive
v7.270.0`: only quiet passes of the first seven, and clear and starting fail).
"""

import glob
import http.server
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
PARTS = (".claude-plugin", "hooks", "skills", "agents", "output-styles")
COMPACT = "mcp__doperpowers__compact"
ROW = "doperpowers.compactOwed"
RESUME, SECOND = "GO ON WITH M3 @@resume", "GO ON WITH M4 @@resume"

# Runs what the check writes to its ops file: a prompt or a command of a plugin's, queued as theirs are.
DRIVER = """export function register(on) {
  on('session.start', async ($, e, next) => {
    const dir = await $.env.get('CHECK_OPS')
    let done = (await $.fs.read(dir).catch(() => '')).split('\\n').filter(Boolean).length
    $.clock.every(100, async () => {
      const lines = (await $.fs.read(dir).catch(() => '')).split('\\n').filter(Boolean)
      while (done < lines.length) {
        const op = JSON.parse(lines[done++])
        void (op.command ? $.command.run({ command: op.command }) : $.prompt.submit({ text: op.text })).catch(() => undefined)
      }
    })
    return next(e)
  })
}
"""


def texts(message):
    content = message.get("content")
    return [content] if isinstance(content, str) else [b.get("text", "") for b in content or [] if b.get("type") == "text"]


class Model:
    """The scripted model: each script a list of steps, `(delay, text)` or `(delay, tool, input)`, one per request of
    the turn whose prompt names it."""

    def __init__(self):
        self.scripts, self.summary_seconds, self.log = {}, 4, []
        model = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_HEAD(self):
                self.send_response(200)
                self.end_headers()

            do_GET = do_HEAD

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                try:
                    if "count_tokens" in self.path or "/messages" not in self.path:
                        self.plain({"input_tokens": 1000})
                    elif body.get("stream"):
                        self.stream(body, model.step(body))
                    else:
                        self.plain(model.response(body, model.step(body)))
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def plain(self, value):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(value).encode())

            def stream(self, body, step):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()

                def event(kind, **fields):
                    self.wfile.write(("event: %s\ndata: %s\n\n" % (kind, json.dumps(dict(fields, type=kind)))).encode())
                    self.wfile.flush()

                response = model.response(body, step)
                event("message_start", message=dict(response, content=[], stop_reason=None))
                end = time.time() + step[0]
                while time.time() < end:
                    event("ping")
                    time.sleep(0.2)
                block = response["content"][0]
                if block["type"] == "text":
                    event("content_block_start", index=0, content_block={"type": "text", "text": ""})
                    event("content_block_delta", index=0, delta={"type": "text_delta", "text": block["text"]})
                else:
                    event("content_block_start", index=0, content_block=dict(block, input={}))
                    event("content_block_delta", index=0,
                          delta={"type": "input_json_delta", "partial_json": json.dumps(block["input"])})
                event("content_block_stop", index=0)
                event("message_delta", delta={"stop_reason": response["stop_reason"], "stop_sequence": None},
                      usage={"output_tokens": 20})
                event("message_stop")

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]

    def response(self, body, step):
        block = {"type": "text", "text": step[1]} if len(step) == 2 else \
            {"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex[:20], "name": step[1], "input": step[2]}
        return {"id": "msg_" + uuid.uuid4().hex[:20], "type": "message", "role": "assistant", "model": body.get("model"),
                "content": [block], "stop_reason": "end_turn" if len(step) == 2 else "tool_use", "stop_sequence": None,
                "usage": {"input_tokens": 1000, "output_tokens": 20, "cache_read_input_tokens": 0,
                          "cache_creation_input_tokens": 0}}

    def step(self, body):
        messages = body.get("messages", [])
        entry = {"t": time.time(), "kind": "side", "text": json.dumps(messages, ensure_ascii=False)}
        self.log.append(entry)
        if any("detailed summary" in t for m in messages[-3:] for t in texts(m)):
            entry["kind"] = "summary"
            return self.summary_seconds, "<summary>THE SUMMARY</summary>"
        if not body.get("tools"):
            return 0, "ok"
        entry["kind"], calls = "main", 0
        for message in reversed(messages):
            if message["role"] == "assistant":
                calls += any(b.get("type") == "tool_use" for b in message["content"] if isinstance(b, dict))
                continue
            named = re.findall(r"@@(\w+)", "\n".join(t for t in texts(message) if "THE SUMMARY" not in t and "additional context" not in t))
            if named:
                entry["script"] = named[0]
                steps = self.scripts[named[0]]
                return steps[min(calls, len(steps) - 1)]
        return 0, "ok"


class Session:
    """One throwaway conversation, in the processes started on it."""

    def __init__(self, repo, hooks=None, update=False):
        self.root = tempfile.mkdtemp(prefix="cow.", dir="/tmp")
        self.home, self.work, self.ops = (os.path.join(self.root, n) for n in ("home", "work", "ops"))
        self.cfg, self.plugin, self.driver = os.path.join(self.home, ".claude"), self.root + "/doperpowers", self.root + "/driver"
        self.id, self.runs, self.model = str(uuid.uuid4()), 0, Model()
        self.tmux = ["tmux", "-L", os.path.basename(self.root), "-f", "/dev/null"]
        for path in (self.cfg, self.work, self.driver + "/.claude-plugin", self.driver + "/hooks"):
            os.makedirs(path)
        for part in PARTS:
            shutil.copytree(os.path.join(repo, part), os.path.join(self.plugin, part),
                            ignore=shutil.ignore_patterns("__pycache__", "node_modules", "types"))
        self.write(self.driver + "/.claude-plugin/plugin.json", json.dumps({"name": "driver", "version": "0.0.1"}))
        self.write(self.driver + "/hooks/hooks.json", json.dumps({"modules": ["./driver.ts"]}))
        self.write(self.driver + "/hooks/driver.ts", DRIVER)
        trusted = {"hasTrustDialogAccepted": True}
        self.write(self.cfg + "/.claude.json", json.dumps({
            "hasCompletedOnboarding": True, "projects": {self.work: trusted, os.path.realpath(self.work): trusted}}))
        shell = {name: [{"hooks": [{"type": "command", "command": command}]}] for name, command in (hooks or {}).items()}
        self.write(self.cfg + "/settings.json", json.dumps({
            "permissions": {"allow": [COMPACT, "Bash"]}, "hooks": shell, "enabledPlugins": {"other@here": True} if update else {}}))
        if update:
            self.install("1.0.0")
        subprocess.run(["git", "init", "-q", self.work], check=True)
        self.env = {k: os.environ[k] for k in ("PATH", "TERM", "LANG", "USER", "LOGNAME", "SHELL", "TMPDIR") if k in os.environ}
        self.env.update(HOME=self.home, CLAUDE_CONFIG_DIR=self.cfg, SMINOS_HOME=self.root + "/s", CHECK_OPS=self.ops,
                        ANTHROPIC_BASE_URL=self.model.url, ANTHROPIC_AUTH_TOKEN="scripted", ENABLE_TOOL_SEARCH="false",
                        CLAUDE_CODE_ENABLE_FUNCTION_HOOKS="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
                        # Only a /reload-plugins loads a changed plugin, as with an installed one.
                        CLAUDE_CODE_PLUGIN_DIR_WATCH="0", DISABLE_AUTOUPDATER="1")

    def write(self, path, text):
        with open(path, "w") as f:
            f.write(text)

    def install(self, version):
        """A record of the plugin `other` at `version`, as another process's `claude plugin update` leaves it."""
        path = "%s/plugins/cache/here/other/%s" % (self.cfg, version)
        os.makedirs(path + "/.claude-plugin", exist_ok=True)
        self.write(path + "/.claude-plugin/plugin.json", json.dumps({"name": "other", "version": version}))
        self.write(self.cfg + "/plugins/installed_plugins.json", json.dumps(
            {"version": 2, "plugins": {"other@here": [{"scope": "user", "installPath": path, "version": version}]}}))

    def start(self, *args):
        self.runs += 1
        self.debug = "%s/debug%d.log" % (self.root, self.runs)
        command = ["claude", "--model", "haiku", "--debug-file", self.debug, "--plugin-dir", self.plugin, "--plugin-dir", self.driver]
        command += list(args) or ["--session-id", self.id]
        line = "cd %s; exec env -i %s %s" % (shlex.quote(self.work), " ".join(shlex.quote("%s=%s" % kv) for kv in self.env.items()),
                                             " ".join(map(shlex.quote, command)))
        subprocess.run(self.tmux + ["new-session", "-d", "-s", self.pane(), "-x", "180", "-y", "50", line], check=True)
        self.wait("the prompt", lambda: "❯" in self.screen(), 90)
        time.sleep(2)

    def pane(self):
        return "run%d" % self.runs

    def screen(self):
        return subprocess.run(self.tmux + ["capture-pane", "-p", "-t", self.pane()], capture_output=True, text=True).stdout

    def keys(self, *keys):
        subprocess.run(self.tmux + ["send-keys", "-t", self.pane(), *keys], check=True)

    def type(self, text):
        self.keys("-l", text)
        time.sleep(0.3)
        self.keys("Enter")

    def op(self, **op):
        with open(self.ops, "a") as f:
            f.write(json.dumps(op) + "\n")

    def kill(self):
        pid = int(subprocess.run(self.tmux + ["list-panes", "-t", self.pane(), "-F", "#{pane_pid}"], capture_output=True,
                                 text=True, check=True).stdout)
        os.kill(pid, signal.SIGKILL)
        time.sleep(1)

    def wait(self, what, seen, seconds=60):
        end = time.time() + seconds
        while time.time() < end:
            found = seen()
            if found:
                return found
            time.sleep(0.05)
        raise TimeoutError("no %s in %d s\n%s" % (what, seconds, self.screen()))

    def rows(self):
        found = []
        for path in glob.glob("%s/projects/*/%s.jsonl" % (self.cfg, self.id)):
            with open(path) as f:
                for line in f:
                    try:
                        found.append(json.loads(line))
                    except ValueError:
                        pass
        return found

    def requests(self, kind=None):
        return [r for r in self.model.log if kind is None or r["kind"] == kind]

    def after_summary(self, n=1):
        """The main loop's requests after the nth summary."""
        summaries = self.requests("summary")
        return [r for r in self.requests("main") if len(summaries) >= n and r["t"] > summaries[n - 1]["t"]]

    def sent(self, text):
        """The prompts of the plugin's own that carry `text`."""
        return [r for r in self.rows() if r.get("type") == "user" and (r.get("origin") or {}).get("name") == "doperpowers"
                and text in json.dumps(r["message"])]

    def called(self):
        return any(b.get("type") == "tool_result" for r in self.rows() if r.get("type") == "user"
                   for b in r["message"]["content"] if isinstance(b, dict))

    def compacting(self):
        self.wait("the summary's request", lambda: self.requests("summary"))
        time.sleep(1)

    def settled(self, seconds=9):
        """Waits `seconds`, more than the mod's timers take."""
        time.sleep(seconds)

    def close(self, keep):
        subprocess.run(self.tmux + ["kill-server"], capture_output=True)
        time.sleep(0.5)
        for pid in subprocess.run(["pgrep", "-f", self.root], capture_output=True, text=True).stdout.split():
            if int(pid) != os.getpid():
                try:
                    os.kill(int(pid), signal.SIGKILL)
                except OSError:
                    pass
        self.model.server.shutdown()
        try:
            os.unlink("/private/tmp/tmux-%d/%s" % (os.getuid(), os.path.basename(self.root)))
        except OSError:
            pass
        if keep:
            print("  kept: %s" % self.root)
        else:
            shutil.rmtree(self.root, ignore_errors=True)


SCRIPTS = {"hello": [(0, "hello")], "resume": [(0.3, "resumed")], "other": [(0.5, "answered")],
           "ask": [(0.2, COMPACT, {"resume": RESUME}), (0.2, "asked")],
           "again": [(0.2, COMPACT, {"resume": SECOND}), (0.2, "asked")],
           "shell": [(0.2, "Bash", {"command": "sleep 6", "run_in_background": True}), (0.2, COMPACT, {"resume": RESUME})]}


def begun(s, ask="Work @@ask"):
    s.model.scripts = SCRIPTS
    s.start()
    s.type("Hi @@hello")
    s.wait("the first turn", lambda: any(r.get("subtype") == "turn_duration" for r in s.rows()))
    time.sleep(0.5)
    s.type(ask)
    return s


def one_turn(s, compactions=1, resume=RESUME):
    """The first request after the last compaction carries the resume prompt, and the conversation holds it once."""
    later = s.after_summary(compactions)
    return len(s.requests("summary")) == compactions and len(later) > 0 and later[0]["text"].count(resume) == 1 \
        and later[-1]["text"].count(resume) == 1


def seen(s):
    return "%d summaries, then %s" % (len(s.requests("summary")), [
        (r.get("script"), "%.1f s" % (r["t"] - s.requests("summary")[-1]["t"]), r["text"].count(RESUME)) for r in s.after_summary()])


def quiet(s):
    begun(s).settled(12)
    return one_turn(s) and len(s.sent(RESUME)) == 1 and s.after_summary()[0]["t"] - s.requests("summary")[0]["t"] < 6


def waiting(s):
    begun(s).compacting()
    s.op(text="A peer's message @@other")
    s.settled(12)
    return one_turn(s) and s.after_summary()[0]["script"] == "other" and not s.sent(RESUME)


def notification(s):
    s.model.summary_seconds = 8
    begun(s, "Work @@shell").settled(20)
    return one_turn(s) and "<task-notification>" in s.after_summary()[0]["text"] and not s.sent(RESUME)


def chain(s):
    begun(s).compacting()
    s.op(text="A peer's message @@again")
    s.settled(16)
    found = s.requests("summary")
    asked = s.after_summary()[0]
    return one_turn(s, 2, SECOND) and asked["text"].count(RESUME) == 1 and not s.sent(RESUME) and found[1]["t"] - asked["t"] < 3


def reload(s):
    begun(s)
    s.wait("the call", s.called)
    path = s.plugin + "/hooks/mods/compact.tsx"
    with open(path, "a") as f:
        f.write("\nexport const changed = true\n")
    s.op(command="reload-plugins")
    s.settled(20)
    return one_turn(s) and any("<command-name>/reload-plugins" in json.dumps(r) for r in s.rows())


def before(s):
    begun(s)
    s.wait("the call", s.called)
    time.sleep(1)
    s.kill()
    held = not s.requests("summary")
    s.start("--resume", s.id)
    s.settled(16)
    return held and one_turn(s)


def during(s):
    begun(s).compacting()
    s.kill()
    s.start("--resume", s.id)
    s.settled(16)
    return one_turn(s, 2)


def after(s):
    begun(s).compacting()
    s.wait("the outcome", lambda: any((r.get("pluginRow") or {}).get("data", {}).get("stage") == "stood" for r in s.rows()))
    time.sleep(1)
    s.kill()
    unread = not s.after_summary()
    s.start("--resume", s.id)
    s.settled(14)
    return unread and one_turn(s)


def late(s):
    begun(s).compacting()
    s.kill()
    for path in glob.glob("%s/projects/*/%s.jsonl" % (s.cfg, s.id)):
        with open(path) as f:
            text = f.read()
        s.write(path, re.sub(r'"at":(\d{13})', lambda m: '"at":%d' % (int(m.group(1)) - 3_600_000), text))
    s.start("--resume", s.id)
    s.settled()
    return len(s.requests("summary")) == 1 and not s.after_summary()


def fork(s):
    begun(s).compacting()
    s.kill()
    s.start("--resume", s.id, "--fork-session")
    s.settled()
    return len(s.requests("summary")) == 1 and not s.after_summary()


def stop(s):
    begun(s).compacting()
    s.keys("Escape")
    s.settled()
    held = not s.after_summary()
    s.kill()
    s.start("--resume", s.id)
    s.settled()
    return held and len(s.requests("summary")) == 1 and not s.after_summary()


def clear(s):
    begun(s).compacting()
    s.type("/clear")
    s.settled()
    held = not s.after_summary()
    s.kill()
    s.start("--resume", s.id)
    s.settled()
    return held and len(s.requests("summary")) == 1 and not s.after_summary()


def starting(s):
    # The mod looks every 15 s, and acts a look after the one that found the change.
    s.model.scripts = SCRIPTS
    s.start()
    time.sleep(3)
    s.install("1.1.0")
    s.type("Hi @@hello")
    s.wait("the turn's end", lambda: any(r.get("subtype") == "turn_duration" for r in s.rows()), 90)
    stamp = next(r["timestamp"] for r in s.rows() if r.get("subtype") == "turn_duration")
    queued = [r for r in s.rows() if r.get("type") == "queue-operation" and r["operation"] == "enqueue"]
    s.wait("the reload", lambda: any("Reloaded" in line for line in open(s.debug, errors="replace")), 60)
    return not [r for r in queued if r["timestamp"] < stamp]


SCENARIOS = {
    "quiet": (quiet, {}), "waiting": (waiting, {}), "notification": (notification, {}), "chain": (chain, {}),
    "reload": (reload, {"hooks": {"Stop": "sleep 3"}}), "before": (before, {"hooks": {"Stop": "sleep 5"}}), "during": (during, {}),
    "after": (after, {"hooks": {"UserPromptSubmit": "sleep 3"}}), "late": (late, {}), "fork": (fork, {}), "stop": (stop, {}),
    "clear": (clear, {}), "starting": (starting, {"hooks": {"UserPromptSubmit": "sleep 40"}, "update": True})}


def main():
    argument = lambda name, default: sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default
    names = argument("--only", ",".join(SCENARIOS)).split(",")
    repo, failed = os.path.abspath(argument("--repo", REPO)), []
    print("live compact-owed check of %s, engine %s" % (repo, subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip()))
    for name in names:
        run, options = SCENARIOS[name]
        session = Session(repo, **options)
        try:
            ok, detail = run(session), seen(session) if session.requests("summary") else ""
        except Exception as e:  # noqa: BLE001 — a scenario that cannot go on has failed
            ok, detail = False, "%s: %s" % (type(e).__name__, e)
        finally:
            session.close("--keep" in sys.argv)
        print("  %s %s%s" % ("ok  " if ok else "FAIL", name, " (%s)" % detail if detail else ""), flush=True)
        failed += [] if ok else [name]
    print("FAILED: %s" % ", ".join(failed) if failed else "passed: %d scenarios" % len(names))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
