"""The work repositories as every machine starts with them (`seed.py <empty folder>`): `origin/app.git`, the remote both
ends have, and `app`, its clone, the checkout of a hub project. The same bytes and commits on every machine."""
import json
import os
import subprocess
import sys

import common as C

ENV = {**os.environ, "GIT_AUTHOR_DATE": "2026-12-01T09:00:00Z", "GIT_COMMITTER_DATE": "2026-12-01T09:00:00Z",
       "GIT_AUTHOR_NAME": "Rig", "GIT_AUTHOR_EMAIL": "rig@example.invalid", "GIT_COMMITTER_NAME": "Rig",
       "GIT_COMMITTER_EMAIL": "rig@example.invalid", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}


def git(cwd, *args):
    return subprocess.run(["git", "-c", "init.defaultBranch=main", *args], cwd=cwd, env=ENV, check=True,
                          capture_output=True, text=True).stdout


def seed(dest, at):
    """`at`: the folder's path on the machines, which the clone names its remote by."""
    app = os.path.join(dest, "app")
    os.makedirs(os.path.join(app, "src"))
    git(app, "init", "-q")
    with open(os.path.join(app, ".smns"), "w", encoding="utf-8") as f:
        json.dump({"project": C.APP, "name": "rig-app", "remote": "", "hub": {"org": C.ORG}}, f, indent=2)
    for i in range(40):
        with open(os.path.join(app, "src", "part%02d.txt" % i), "w", encoding="utf-8") as f:
            f.write("part %d\n" % i * 20)
    with open(os.path.join(app, ".gitignore"), "w", encoding="utf-8") as f:
        f.write("ignored/\n*.tmp\n.claude/\n")
    git(app, "add", "-A")
    git(app, "commit", "-qm", "the rig's app")
    os.makedirs(os.path.join(dest, "origin"))
    git(dest, "clone", "-q", "--bare", app, "origin/app.git")
    git(os.path.join(dest, "origin", "app.git"), "remote", "remove", "origin")
    git(app, "remote", "add", "origin", os.path.join(dest, "origin", "app.git"))
    git(app, "fetch", "-q", "origin")
    git(app, "remote", "set-url", "origin", os.path.join(at, "origin", "app.git"))
    git(app, "branch", "-q", "--set-upstream-to=origin/main")


if __name__ == "__main__":
    seed(sys.argv[1], sys.argv[2])
