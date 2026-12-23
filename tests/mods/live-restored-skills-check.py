#!/usr/bin/env python3
"""Live check of the restored-skills mod: what a real session's model reads of a skill after a compaction.

A headless session of the worktree's plugin, installed at 1.0.0 with two probe
skills, invokes both; the plugin is then updated to 1.0.1, where one skill's
text has changed and the other is gone. What only a running engine shows:
- the engine asks `prompt.attachment` for `invoked_skills` after the
  compaction's `session.compact` has ended, with the text shape the mod reads;
- the model reads the installed text and not the first one, though the process
  still runs 1.0.0 (a headless session reloads no plugin);
- the transcript keeps the answer, so a resumed session reads it too.

It spends model calls (haiku, five short prompts, one compaction): run it by
hand with the model gateway's keys in the environment. A temporary HOME holds
the config, the plugin and its marketplace; `--keep` leaves it.

    tests/mods/live-restored-skills-check.py [--keep]
"""

import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
_spec = importlib.util.spec_from_file_location("live_reload_rows", os.path.join(HERE, "live-reload-rows-check.py"))
RR = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(RR)
LB, CLAUDE, MARKET, MARKET_URL = RR.LB, RR.CLAUDE, RR.MARKET, RR.MARKET_URL
QUESTION = ("Quote the lines under the restored doperpowers:word-probe and doperpowers:gone-probe skill headings in the "
            "reminder of earlier-invoked skills, as they stand there.")


class Check:
    def __init__(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="rsk.", dir="/tmp"))
        self.home, self.work = os.path.join(self.root, "home"), os.path.join(self.root, "work")
        self.market = os.path.join(self.root, "market")
        self.plugin = os.path.join(self.market, "doperpowers")
        os.makedirs(os.path.join(self.home, ".claude"))
        os.makedirs(self.work)
        self.failed = 0
        self.env = {k: os.environ[k] for k in LB.BASE_KEYS + LB.GATEWAY_KEYS if k in os.environ}
        self.env.update(HOME=self.home, CLAUDE_CODE_ENABLE_FUNCTION_HOOKS="1")

    def run(self, *argv):
        r = subprocess.run(argv, cwd=self.work, env=self.env, capture_output=True, text=True, timeout=180)
        if r.returncode:
            raise RuntimeError("%s: %s" % (" ".join(argv[:4]), (r.stderr or r.stdout)[-400:]))
        return r.stdout

    def publish(self, version, skills):
        for name in ("word-probe", "gone-probe"):
            shutil.rmtree(os.path.join(self.plugin, "skills", name), ignore_errors=True)
        for name, text in skills.items():
            os.makedirs(os.path.join(self.plugin, "skills", name))
            with open(os.path.join(self.plugin, "skills", name, "SKILL.md"), "w") as f:
                f.write("---\nname: %s\ndescription: A probe of the live check.\n---\n\n# %s\n\n%s\n" % (name, name, text))
        manifest = os.path.join(self.plugin, ".claude-plugin", "plugin.json")
        with open(manifest) as f:
            data = json.load(f)
        # The one plugin under check: what it depends on is not in this marketplace.
        data.pop("dependencies", None)
        with open(manifest, "w") as f:
            json.dump(dict(data, version=version), f)
        os.makedirs(os.path.join(self.market, ".claude-plugin"), exist_ok=True)
        with open(os.path.join(self.market, ".claude-plugin", "marketplace.json"), "w") as f:
            json.dump({"name": MARKET, "owner": {"name": "live-check"},
                       "plugins": [{"name": "doperpowers", "version": version, "source": "./doperpowers"}]}, f)
        self.run("git", "-C", self.market, "add", "-A")
        self.run("git", "-C", self.market, "commit", "-qm", version)
        self.run("git", "-C", self.market, "push", "-q", self.market + ".git", "HEAD:main")

    def setup(self):
        LB.stage(RR.REPO, self.plugin, RR.DOPERPOWERS_PARTS)
        os.unlink(os.path.join(self.plugin, ".claude-plugin", "marketplace.json"))
        for key, value in (("user.name", "live-check"), ("user.email", "check@rlcheck.invalid"),
                           ("url.file://%s.git.insteadOf" % self.market, MARKET_URL)):
            self.run("git", "config", "--file", os.path.join(self.home, ".gitconfig"), key, value)
        self.run("git", "-c", "init.defaultBranch=main", "init", "-q", self.market)
        self.run("git", "-c", "init.defaultBranch=main", "init", "-q", "--bare", self.market + ".git")
        self.publish("1.0.0", {"word-probe": "The code word is OLDWORD.", "gone-probe": "The retired rule is GONERULE."})
        self.run(CLAUDE, "plugin", "marketplace", "add", MARKET_URL)
        self.run(CLAUDE, "plugin", "install", "doperpowers@" + MARKET, "--scope", "user")

    def session(self):
        p = subprocess.Popen([CLAUDE, "-p", "--model", "haiku", "--input-format", "stream-json", "--output-format",
                              "stream-json", "--verbose"], cwd=self.work, env=self.env, text=True,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

        def ask(text):
            p.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
            p.stdin.flush()
            for line in p.stdout:
                row = json.loads(line)
                if row.get("type") == "result":
                    return row.get("result") or ""
            raise RuntimeError("the session ended before it answered %r" % text)
        ask("/doperpowers:word-probe keep this argument")
        ask("/doperpowers:gone-probe")
        self.publish("1.0.1", {"word-probe": "The code word is NEWWORD."})
        self.run(CLAUDE, "plugin", "marketplace", "update", MARKET)
        self.run(CLAUDE, "plugin", "update", "doperpowers@" + MARKET, "--scope", "user")
        ask("/compact")
        answer = ask(QUESTION)
        p.stdin.close()
        p.wait(timeout=60)
        return answer

    def check(self, name, ok, detail):
        self.failed += not ok
        print("  %s %s%s" % ("ok  " if ok else "FAIL", name, "" if ok else ": %s" % detail), flush=True)

    def restored(self):
        rows = []
        for path in glob.glob(os.path.join(self.home, ".claude", "projects", "*", "*.jsonl")):
            with open(path) as f:
                rows += [r for r in map(json.loads, f) if (r.get("attachment") or {}).get("type") == "invoked_skills"]
        return json.dumps(rows[-1].get("rendered")) if rows else ""

    def main(self):
        self.setup()
        answer = self.session()
        kept = self.restored()
        self.check("the transcript keeps the installed text, its directory, the update line and the argument",
                   all(t in kept for t in ("NEWWORD", "/1.0.1/skills/word-probe", "in place of 1.0.0's", "keep this argument"))
                   and "OLDWORD" not in kept, kept[-900:])
        self.check("the retired skill's text is gone from it",
                   "no longer part of doperpowers (1.0.1 is installed)" in kept and "GONERULE" not in kept, kept[-900:])
        self.check("the model reads them", "NEWWORD" in answer and "no longer part of" in answer, answer)
        resumed = self.run(CLAUDE, "-p", "-c", "--model", "haiku", QUESTION)
        self.check("a resumed session reads the same", "NEWWORD" in resumed and "no longer part of" in resumed, resumed)


if __name__ == "__main__":
    c = Check()
    print("live restored-skills check (%s):" % c.root, flush=True)
    try:
        c.main()
    except Exception as e:  # noqa: BLE001 — a check that cannot go on is a failed check
        c.check("the check ran to its end", False, "%s: %s" % (type(e).__name__, e))
    finally:
        if "--keep" not in sys.argv[1:]:
            shutil.rmtree(c.root, ignore_errors=True)
    sys.exit(1 if c.failed else 0)
