"""The live rig's one command (README.md):

    rig.py up [a b c]              disks, folders, plugin, stand-ins and daemons; the relay between them
    rig.py down [a b c] [--wipe]   everything stopped by pid, the disks put away; --wipe removes them too
    rig.py status
    rig.py sync-plugin <commit>    another commit's sminos (and task) on every machine, daemons started again
    rig.py sync-rig                this directory again, on every machine
    rig.py cut|restore log [<machine>...]     the project log's way between the machines
    rig.py cut|restore ssh         ssh between the machines, as the mover and the sessions use it
    rig.py disk <machine> <MB left>|free      that machine's disk filled for real, or given back
    rig.py mcp on|off              real MCP servers in the sessions started from then on
    rig.py sh <machine> <command>  a shell line there, in the rig's environment
"""
import concurrent.futures
import io
import json
import os
import shlex
import subprocess
import sys
import tarfile
import tempfile
import uuid

import common as C
import container
import seed

REPO = os.path.realpath(os.path.join(C.HERE, "..", "..", ".."))
RUN = os.path.join(C.LIVE, "run")


def each(ms, fn):
    """fn over the machines at once: {name: answer}; the first failure raised after all have ended."""
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        got = {m.name: ex.submit(fn, m) for m in ms}
    return {k: f.result() for k, f in got.items()}


def chosen(names):
    ms = C.machines()
    return [ms[n] for n in (names or list(ms))]


def org(ms):
    mp = lambda n: str(uuid.uuid5(uuid.NAMESPACE_URL, "smns-machine:%s:%s" % (C.ORG, n.lower())))  # noqa: E731
    return {"projects": [{"id": C.APP, "name": "rig-app", "kind": "hub", "retired": False}] +
                        [{"id": mp(m.name), "name": m.name, "kind": "machine", "machine": m.name, "retired": False}
                         for m in ms],
            "machines": [{"name": m.name, "ref": "ref-%s" % m.name, "online": True, "retired": False,
                          "endpoint_peer_rpc": True, "sminos_peer_rpc": True, "read_only": False,
                          "allow_peer_rpc": True, "ceiling": "auto", "owner_eligible": True,
                          "checkouts": [{"project": C.APP, "path": os.path.join(m.root, "w", "app")}]} for m in ms],
            "hub_connected": True, "hub_takes_moved": True}


def put_rig(m):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        t.add(C.HERE, "rig", filter=lambda i: None if "__pycache__" in i.name else i)
        t.add(C.P.__file__, "rig/sminos_move_process.py")
        with tempfile.TemporaryDirectory() as d:
            seed.seed(d, os.path.join(m.root, "w"))
            s = io.BytesIO()
            with tarfile.open(fileobj=s, mode="w") as st:
                for n in sorted(os.listdir(d)):
                    st.add(os.path.join(d, n), n)
            info = tarfile.TarInfo("seed.tar")
            info.size = len(s.getvalue())
            t.addfile(info, io.BytesIO(s.getvalue()))
        me = {**m.rec, "org": org(list(C.machines().values()))}
        raw = json.dumps(me).encode()
        info = tarfile.TarInfo("me.json")
        info.size = len(raw)
        t.addfile(info, io.BytesIO(raw))
    m.sh("mkdir -p %s && /usr/bin/tar -xf - -C %s" % (shlex.quote(m.root), shlex.quote(m.root)),
         stdin=buf.getvalue(), binary=True)


def put_plugin(m, commit):
    ar = subprocess.run(["git", "-C", REPO, "archive", "--prefix=tree/", commit, ".claude-plugin", "sminos", "task"],
                        capture_output=True, check=True).stdout
    q = shlex.quote(m.root)
    # Moved aside first: a process of the old tree that ends late writes into its own.
    line = "cd %s && rm -rf tree.old; mv tree tree.old 2>/dev/null; /usr/bin/tar -xf - -C %s && (rm -rf tree.old || true)" % (q, q)
    try:
        m.sh(line, stdin=ar, binary=True)
    except RuntimeError:     # the kept connection is lost at times to a machine this busy
        m.sh(line, stdin=ar, binary=True)
    return m.local("plugin", timeout=600)


def up(ms, commit="HEAD"):
    def one(m):
        if m.rec.get("container"):
            container.up(m)
        m.sh("mkdir -p %s" % shlex.quote(m.live))
        gb = m.rec.get("disk_gb") if not m.rec.get("container") else None      # its root is a disk of its own already
        if gb:
            # local.py is not there before the disk is: it goes in through a pipe the first time
            boot = "import sys,types\n"
            for name, path in (("sminos_move_process", C.P.__file__), ("common", os.path.join(C.HERE, "common.py")), ("", os.path.join(C.HERE, "local.py"))):
                with open(path, encoding="utf-8") as f:
                    text = f.read()
                boot += "m=types.ModuleType(%r);m.__file__='%s/%s.py'\nsys.modules[%r]=m\nexec(compile(%r,%r,'exec'),m.__dict__)\n" % (
                    name, m.root, name, name, text, name) if name else text
            m.sh("RIG_ROOT=%s RIG_LIVE=%s %s -B - disk %s" % (shlex.quote(m.root), shlex.quote(m.live),
                                                             shlex.quote(m.python), int(gb)), stdin=boot)
        put_rig(m)
        said = m.local("init")
        if not os.environ.get("RIG_KEEP_PLUGIN") or m.sh("test -d %s/tree && echo yes || true" % shlex.quote(m.root)).strip() != "yes":
            said.update(put_plugin(m, commit))
        said.update(m.local("start"))
        return said
    out = each(ms, one)
    relay_start()
    return out


def relay_start():
    ms = C.machines()
    os.makedirs(RUN, exist_ok=True)
    dirs = []
    for m in ms.values():
        ep = os.path.join(m.root, "m", "mawsd", "endpoint")
        if m.host:
            here = os.path.join(C.LIVE, "ep-%s" % m.key)
            os.makedirs(here, exist_ok=True)
            if not C.running(C.LIVE, "tunnel-%s" % m.key):
                C.spawn(C.LIVE, "tunnel-%s" % m.key, [
                    *C.ssh(), "-N", "-o", "BatchMode=yes", "-o", "ConnectTimeout=40", "-o", "ControlPath=none",
                    "-o", "StreamLocalBindUnlink=yes", "-o", "ServerAliveInterval=15", "-o", "ExitOnForwardFailure=yes",
                    "-L", "%s/ctl.sock:%s/ctl.sock" % (here, ep), m.host], dict(os.environ))
            ep = here
        dirs.append("%s=%s" % (m.name, ep))
    if not C.running(C.LIVE, "relay"):
        a = ms["a"]
        C.write(os.path.join(RUN, "org.json"), org(list(ms.values())))
        C.spawn(C.LIVE, "relay", [os.path.join(a.root, "bin", "python3"), "-B", os.path.join(C.HERE, "relay.py"),
                                  os.path.join(a.root, "tree", "sminos", "tests"), *dirs],
                {**os.environ, "RIG_LIVE": C.LIVE})


def down(ms, wipe):
    left = {}
    if len(ms) == len(C.machines()):
        left = {name: C.stop(C.LIVE, name) for name in ["relay"] + ["tunnel-%s" % m.key for m in ms]}
        left = {name: said for name, said in left.items() if said not in C.ENDED}

    def boxed(m):
        """However far its `up` came, and whatever it answers now: the container and this machine's sshd go."""
        said, why = {}, ""
        try:
            if container.is_up(m) and m.sh("test -f %s/rig/local.py && echo yes || true" % shlex.quote(m.root)).strip() == "yes":
                said = m.local("stop", timeout=300)
        except Exception as e:  # noqa: BLE001 — said, and the rest is done
            why = "what runs in it did not stop by itself: %s" % (str(e).strip().splitlines() or [type(e).__name__])[-1][:300]
        gone = container.down(m, wipe)
        if gone.get("container") == "gone":
            said.pop("failed", None)     # what ran in it ended with it
        return {**said, **gone, **({"failed": failed} if (failed := [why] * bool(why) + said.get("failed", []) + gone.get("failed", [])) else {})}

    def one(m):
        if m.rec.get("container"):
            return boxed(m)
        if m.sh("test -f %s/rig/local.py && echo yes || true" % shlex.quote(m.root)).strip() != "yes":
            return {"not": "up"}
        said = m.local("stop", timeout=300)
        if m.rec.get("disk_gb"):
            q = shlex.quote(m.root)
            m.sh("cd / && for i in 1 2 3 4 5; do /usr/bin/hdiutil detach %s >/dev/null 2>&1 && break; sleep 2; done; "
                 "! /sbin/mount | grep -q %s" % (q, shlex.quote(" on %s " % m.root)))
            if wipe:
                m.sh("rm -f %s/disk.sparseimage && rmdir %s" % (shlex.quote(m.live), q))
            else:
                m.sh("/usr/bin/hdiutil compact -batteryallowed %s/disk.sparseimage >/dev/null 2>&1; true"
                     % shlex.quote(m.live), timeout=600)
        elif wipe:
            m.sh("rm -rf %s" % shlex.quote(m.root))
        return said
    out = each(ms, one)
    for m in ms:
        if m.host:
            if wipe and not m.rec.get("container"):
                m.sh("rmdir %s 2>/dev/null || true" % shlex.quote(m.live))
            subprocess.run(m.argv("")[:-2] + ["-O", "exit", m.host], capture_output=True)     # the kept connection
    return {**out, "here": {"failed": ["%s (%s)" % x for x in left.items()]}} if left else out


def status(ms):
    def one(m):
        try:
            return m.local("status")
        except RuntimeError as e:
            return {"down": str(e).splitlines()[-1][:200]}
    out = each(ms, one)
    out["relay"] = {**(C.read(os.path.join(RUN, "relay.json")) or {}), "pid": C.running(C.LIVE, "relay"),
                    "tunnels": {m.key: C.running(C.LIVE, "tunnel-%s" % m.key) for m in ms if m.host}}
    return out


def cut(what, names, on):
    if what == "log":
        path = os.path.join(RUN, "cut-log")
        if on:
            with open(path, "w", encoding="utf-8") as f:
                f.write(" ".join(C.machines()[n].name for n in names))
        elif os.path.exists(path):
            os.unlink(path)
        return {"log": "cut" if on else "whole"}
    each(C.machines().values(), lambda m: m.local("cut-ssh", "on" if on else "off"))
    return {"ssh": "cut" if on else "whole"}


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    verb, rest = a[0], a[1:]
    wipe = "--wipe" in rest
    rest = [x for x in rest if x != "--wipe"]
    ms = C.machines()
    if verb == "up":
        out = up(chosen(rest))
    elif verb == "down":
        out = down(chosen(rest), wipe)
    elif verb == "status":
        out = status(chosen(rest))
    elif verb == "sync-rig":
        out = each(ms.values(), lambda m: (put_rig(m), m.local("init"))[1])
    elif verb == "sync-plugin":
        def one(m):
            said = m.local("stop", timeout=300)
            if said.get("failed"):
                return said
            return {**put_plugin(m, rest[0]), **m.local("start")}
        out = each(ms.values(), one)
        C.stop(C.LIVE, "relay")
        relay_start()
    elif verb in ("cut", "restore"):
        out = cut(rest[0], rest[1:], verb == "cut")
    elif verb == "disk":
        out = ms[rest[0]].local("disk-free") if rest[1] == "free" else ms[rest[0]].local("disk-fill", rest[1])
    elif verb == "mcp":
        out = each([m for m in ms.values() if m.key != "c"], lambda m: m.local("mcp", rest[0]))
    elif verb == "sh":
        code, text = ms[rest[0]].run(["/bin/sh", "-c", rest[1]])
        print(text, end="")
        sys.exit(code)
    else:
        sys.exit(__doc__)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    sys.exit(any(isinstance(x, dict) and x.get("failed") for x in out.values()) if isinstance(out, dict) else 0)


if __name__ == "__main__":
    main()
