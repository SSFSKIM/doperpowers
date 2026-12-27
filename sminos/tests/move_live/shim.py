"""The rig's `ssh` (bin/ssh)."""
import os
import shlex
import sys
import time

import common as C

WITH_VALUE = set("BbcDEeFIiJLlmOopQRSWw")


def main(args):
    root = os.environ["RIG_ROOT"]
    host_at, i = None, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            host_at = i + 1
            break
        if not a.startswith("-") or a == "-":
            host_at = i
            break
        # `-o X`, `-oX`, `-vT`: a cluster ends at the first letter that takes a value
        for j, ch in enumerate(a[1:], 1):
            if ch in WITH_VALUE:
                i += 0 if len(a) > j + 1 else 1
                break
        i += 1
    if host_at is None or host_at >= len(args):
        os.execv("/usr/bin/ssh", ["ssh"] + args)
    me = C.me(root)
    user, _, host = args[host_at].rpartition("@")
    opts, command = args[:host_at], args[host_at + 1:]
    # ssh takes options after the host too
    while command and command[0].startswith("-") and command[0] != "--":
        n = 2 if command[0][1:] and command[0][-1] in WITH_VALUE and len(command[0]) == 2 else 1
        opts, command = opts + command[:n], command[n:]
    real = (me.get("hosts") or {}).get(host)
    if real is None:
        os.execv("/usr/bin/ssh", ["ssh"] + opts + [args[host_at]] + command)
    if os.path.exists(os.path.join(root, "cut-ssh")):
        time.sleep(float(me.get("cut_wait", 3)))
        sys.stderr.write("ssh: connect to host %s port 22: Operation timed out\n" % host)
        sys.exit(255)
    notes = os.path.join(root, "run", "ssh")
    os.makedirs(notes, exist_ok=True)
    C.write(os.path.join(notes, str(os.getpid())), {"pid": os.getpid(), "start": C.started(os.getpid())})
    if "ServerAliveCountMax=6" in opts and not any(o.startswith("ControlPath=") for o in opts):
        # The mover keeps one connection for all its calls, but under a person's home alone: the rig's paths are too long for
        # a socket's name. Without it every question costs a new connection, 20 s and more to a machine at load 300.
        opts = ["-o", "ControlMaster=auto", "-o", "ControlPersist=600", "-o",
                "ControlPath=" + os.path.join(C.LIVE, "mx-%s-%s" % (os.path.basename(root), host))] + opts
    if command and "-O" not in opts:
        # ssh joins its words with spaces and gives the login shell the line: kept so, inside the rig's environment.
        r = shlex.quote(root)
        command = ["RIG_ROOT=%s RIG_LIVE=%s exec %s/bin/python3 -B %s/rig/local.py shell %s" % (
            r, shlex.quote(C.LIVE), r, r, shlex.quote(" ".join(command)))]
    os.execv("/usr/bin/ssh", ["ssh"] + opts + [("%s@" % user if user else "") + real] + command)


main(sys.argv[1:])
