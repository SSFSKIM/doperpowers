#!/usr/bin/env python3
"""Live check that a worktree seat starts as the engine's `--worktree` would
(the sminos agent tools spec, docs/doperpowers/specs/2026-12-12-sminos-agent-
tools-design.md, B6's worktree rules; sminos_worktrees): under the settings
the owner runs with (`worktree.baseRef: "fresh"`, `worktree.sparsePaths`) and
`worktree.symlinkDirectories`, `sminos spawn --worktree wa` and the engine's
own `claude --bg --worktree wb`, from the same checkout, give the same base
(origin's mainline, not the checkout's HEAD ahead of it), the same sparse
checkout and its config, the same links and the same files; the seat runs in
its worktree; its retire keeps the checkout its links show in, unlinking
nothing; and for a seat whose launch clears the links, a retire once its
process is down removes the clean checkout, its branch kept, and a fill
--resume checks it out again from that branch before the wake.

It starts three background sessions (haiku, asked to do nothing), so no suite
runs it: run it by hand with the model gateway's keys in the environment.
Isolation is live-control-check.py's (a temporary HOME whose .claude is the
config dir, a temporary SMINOS_HOME, the `--bg` supervisor that config's);
both jobs and the supervisor are stopped before it exits.

    sminos/tests/mods/live-worktree-check.py [--keep]
"""

import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LC = _load("live_control_check", os.path.join(HERE, "live-control-check.py"))
LB = LC.LB
wait_for = LB.wait_for
SETTINGS = {"baseRef": "fresh", "sparsePaths": ["src"], "symlinkDirectories": ["node_modules", "docs"]}
TASK = "Do nothing: answer with the single word ok."


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          capture_output=True, text=True).stdout.strip()


class Worktrees(LC.Control):
    def setup(self):
        super().setup()
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"allow": ["Bash"]}, "worktree": SETTINGS}, f)
        for rel in ("src/a/f", "docs/d", "top.txt"):
            os.makedirs(os.path.dirname(os.path.join(self.work, rel)), exist_ok=True)
            with open(os.path.join(self.work, rel), "w") as f:
                f.write(rel)
        with open(os.path.join(self.work, ".gitignore"), "w") as f:
            f.write("node_modules/\n.smns\n")
        os.makedirs(os.path.join(self.work, "node_modules"))
        with open(os.path.join(self.work, "node_modules", "dep"), "w") as f:
            f.write("dep")
        remote = os.path.join(self.root, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", remote], check=True)
        git(self.work, "add", "src", "docs", "top.txt", ".gitignore")
        git(self.work, "commit", "-q", "-m", "tree")
        git(self.work, "remote", "add", "origin", remote)
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "fetch", "-q", "origin")
        git(self.work, "commit", "-q", "--allow-empty", "-m", "ahead of origin")

    def env(self):
        env = self.local_env()
        env.update({k: os.environ[k] for k in LB.GATEWAY_KEYS})
        env["CLAUDE_CODE_DAEMON_COLD_START"] = "transient"
        return env

    def cli(self, *args, timeout=180):
        return subprocess.run([self.sminos(), *args], cwd=self.work, env=self.env(), capture_output=True, text=True,
                              timeout=timeout)

    def shape(self, path):
        """What the engine's --worktree decides of a checkout, as compared here."""
        gitdir = git(path, "rev-parse", "--absolute-git-dir")
        try:
            with open(os.path.join(gitdir, "CLAUDE_BASE")) as f:
                base = f.read().strip()
        except OSError:
            base = ""
        files, links = [], {}
        for d, dirs, names in os.walk(path):
            for n in list(dirs) + names:
                full = os.path.join(d, n)
                rel = os.path.relpath(full, path)
                if os.path.islink(full):
                    links[rel] = os.path.relpath(os.readlink(full), self.real)
                    if n in dirs:
                        dirs.remove(n)
                elif n in names and n != ".git":
                    files.append(rel)
        return {"tip": git(path, "rev-parse", "HEAD"), "base": base, "upstream": git(path, "rev-parse", "--abbrev-ref",
                                                                                    "@{upstream}"),
                "sparse": git(path, "sparse-checkout", "list"),
                "config": sorted(l for l in git(path, "config", "--worktree", "--list").splitlines() if "sparse" in l),
                "links": links, "files": sorted(files)}

    def run(self):
        self.setup()
        self.real = os.path.realpath(self.work)
        mainline, head = git(self.work, "rev-parse", "origin/main"), git(self.work, "rev-parse", "HEAD")
        r = self.cli("spawn", "wa", TASK, "--worktree", "wa", "--model", "haiku")
        m = re.search(r"\[([0-9a-f]{8}) /", r.stdout)
        self.jobs.append(m.group(1) if m else "")
        self.check("sminos spawn --worktree launches the seat", r.returncode == 0 and m is not None,
                   (r.stdout + r.stderr).strip()[-400:])
        e = self.claude(["--bg", "--worktree", "wb", "--model", "haiku", "-n", "wb", TASK])
        m = re.search(r"backgrounded · ([0-9a-f]+)", e.stdout + e.stderr)
        self.jobs.append(m.group(1) if m else "")
        self.check("the engine's --worktree launches its job", m is not None, (e.stdout + e.stderr).strip()[-400:])
        wa, wb = (os.path.join(self.real, ".claude", "worktrees", n) for n in ("wa", "wb"))
        wait_for("the engine's worktree to be checked out", 60,
                 lambda: os.path.isfile(os.path.join(wb, "src", "a", "f")))
        a, b = self.shape(wa), self.shape(wb)
        print("  sminos: %s\n  engine: %s" % (json.dumps(a), json.dumps(b)), flush=True)
        self.check("both cut from origin's mainline, not the checkout's HEAD ahead of it",
                   a["tip"] == b["tip"] == a["base"] == b["base"] == mainline != head, "%s %s" % (a["tip"], b["tip"]))
        for key in ("upstream", "sparse", "config", "links", "files"):
            self.check("the same %s" % key, a[key] == b[key], "%r vs %r" % (a[key], b[key]))
        self.check("the same repository config the sparse checkout needs",
                   git(self.work, "config", "extensions.worktreeConfig") == "true"
                   and git(self.work, "config", "claude.enabledWorktreeConfigExtension") == "true", "")
        cwd = self.cli("meta", "get", "wa", "cwd").stdout.strip()
        self.check("the seat runs in its worktree", os.path.realpath(cwd) == wa, cwd)
        r = self.cli("retire", "wa")
        self.check("its retire keeps the checkout its links show in, unlinking nothing, and says why",
                   "is not clean" in r.stdout and "symlinkDirectories" in r.stdout
                   and os.path.islink(os.path.join(wa, "node_modules")), (r.stdout + r.stderr).strip())
        self.check("its branch is kept", git(self.work, "rev-parse", "worktree-wa") == mainline, "")
        # A seat with no links (the launch's settings clear them): a clean retire removes it, a fill restores it.
        plain = os.path.join(self.root, "nolinks.json")
        with open(plain, "w") as f:
            json.dump({"worktree": {"symlinkDirectories": []}}, f)
        r = self.cli("spawn", "wc", TASK, "--worktree", "wc", "--model", "haiku", "--settings", plain)
        m = re.search(r"\[([0-9a-f]{8}) /", r.stdout)
        self.jobs.append(m.group(1) if m else "")
        wc = os.path.join(self.real, ".claude", "worktrees", "wc")
        c = self.shape(wc) if os.path.isdir(wc) else {}
        self.check("a seat whose launch clears the links is sparse and has none",
                   r.returncode == 0 and c.get("sparse") == "src" and c.get("links") == {}, (r.stdout + r.stderr)[-400:])
        r = self.cli("retire", "wc")
        self.check("its retire, its process down, removes the clean checkout",
                   "was clean and is removed" in r.stdout and not os.path.lexists(wc), (r.stdout + r.stderr).strip())
        r = self.cli("fill", "wc", "--resume", TASK)
        restored = self.shape(wc) if os.path.isdir(wc) else {}
        self.check("fill --resume checks it out again from its kept branch as it was, and wakes the seat",
                   r.returncode == 0 and {k: restored.get(k) for k in ("tip", "sparse", "links", "files")}
                   == {k: c.get(k) for k in ("tip", "sparse", "links", "files")}, (r.stdout + r.stderr).strip()[-400:])
        r = self.cli("retire", "wc")
        self.check("and retired again, it is removed again", "was clean and is removed" in r.stdout,
                   (r.stdout + r.stderr).strip())

def main():
    live = Worktrees("--keep" in sys.argv[1:])
    print("live worktree check (%s):" % live.root, flush=True)
    try:
        live.run()
    except Exception as e:  # noqa: BLE001 — a check that cannot go on is a failed check
        live.check("the check ran to its end", False, "%s: %s" % (type(e).__name__, e))
    finally:
        live.cleanup()
    failed = [r for r in live.results if not r[1]]
    print("%s: %d of %d checks passed" % ("FAILED" if failed else "passed", len(live.results) - len(failed),
                                          len(live.results)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
