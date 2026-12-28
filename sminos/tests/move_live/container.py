"""A Linux container on this machine as one machine of the rig (rig.py calls it for a machine whose entry has
`container`; README.md, "A Linux machine"). `linux/` is its image.

Both ways between the two go over ssh, as between two machines, with keys made for the rig alone under live/ssh: into the
container by a port on this machine's loopback, and back by an sshd of the rig's own here, run as this user on another
loopback port. Nobody's ~/.ssh is read into it or written to. The model route goes to the container's memory, through
ssh's standard input, and is in no image, argument, environment of docker's or file on a disk."""
import io
import json
import os
import pwd
import re
import shlex
import subprocess
import tarfile

import common as C

KEYS = os.path.join(C.LIVE, "ssh")
USER = pwd.getpwuid(os.getuid()).pw_name
OUTSIDE = "host.docker.internal"     # this machine, its loopback included, as a container names it


def options(m):
    return {"docker": "docker", "engine": None, "image": "sminos-move-rig", "memory": "3g", "cpus": 4, "port": 2222,
            "back_port": 2223, "back_timezone": "", "fs": "ext4", "timezone": os.path.realpath("/etc/localtime").partition("zoneinfo/")[2] or "UTC",
            **m.rec["container"]}


def docker(m, *args, check=True, stdin=None, timeout=120):
    p = subprocess.run([options(m)["docker"], *args], input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL,
                       capture_output=True, timeout=timeout)
    if check and p.returncode:
        raise RuntimeError("docker %s: %s" % (args[0], p.stderr.decode("utf-8", "replace").strip()[-1500:]))
    return p.stdout.decode("utf-8", "replace").strip() if p.returncode == 0 else ""


def name(m):
    return "%s-%s" % (options(m)["image"], m.key)


def is_up(m):
    try:
        return docker(m, "inspect", "-f", "{{.State.Running}}", name(m), check=False) == "true"
    except (OSError, subprocess.TimeoutExpired):
        return False


# ------------------------------------------------------------ keys and names


def key(which):
    """The path of a key pair of the rig's, made when it is first wanted."""
    path = os.path.join(KEYS, which)
    os.makedirs(KEYS, mode=0o700, exist_ok=True)
    if not os.path.exists(path):
        subprocess.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "rig-" + which, "-f", path], check=True)
    return path


def public(which):
    with open(key(which) + ".pub", encoding="utf-8") as f:
        return " ".join(f.read().split()[:2])


def put(path, text):
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path + ".new", 0o600)
    os.replace(path + ".new", path)


def host(alias, address, port, identity):
    return ("Host %s\n  HostName %s\n  Port %d\n  User %s\n  IdentityFile %s\n  IdentitiesOnly yes\n  HostKeyAlias %s\n"
            "  UserKnownHostsFile %s\n  StrictHostKeyChecking yes\n" % (
                alias, address, port, USER, identity, alias, os.path.join(KEYS, "known")))


def names_here(m):
    """What this machine's ssh in the rig knows (common.ssh): the container, and all that this person's own knows."""
    put(os.path.join(KEYS, "known"), "%s %s\n" % (m.host, public("host-" + m.key)))
    put(os.path.join(KEYS, "config"), host(m.host, "127.0.0.1", options(m)["port"], key("in")) + "Match all\n  Include ~/.ssh/config\n")


def sshd_here(m):
    """The way back: an sshd of the rig's own, on this machine's loopback, for the one key the container has."""
    if C.running(C.LIVE, "sshd"):
        return
    path = os.path.join(KEYS, "sshd_config")
    public("back")
    put(path, "Port %d\nListenAddress 127.0.0.1\nHostKey %s\nAuthorizedKeysFile %s.pub\nAuthenticationMethods publickey\n"
              "AllowUsers %s\nUsePAM no\nPidFile none\nMaxSessions 100\nMaxStartups 100\n%s" % (
                  options(m)["back_port"], key("host-here"), key("back"), USER,
                  "SetEnv TZ=%s\n" % options(m)["back_timezone"] if options(m)["back_timezone"] else ""))
    subprocess.run(["/usr/sbin/sshd", "-t", "-f", path], check=True)
    C.spawn(C.LIVE, "sshd", ["/usr/sbin/sshd", "-D", "-e", "-f", path], dict(os.environ))


def route():
    """The model route as the container is to have it: this person's own, with this machine's loopback by its name there."""
    env = (C.read(os.path.join(C.REAL_HOME, ".claude", "settings.json"), {}) or {}).get("env") or {}
    said = {k: env[k] for k in C.ROUTE if isinstance(env.get(k), str)}
    if "ANTHROPIC_BASE_URL" in said:
        said["ANTHROPIC_BASE_URL"] = re.sub(r"//(127\.0\.0\.1|localhost|\[::1\])(?=[:/]|$)", "//" + OUTSIDE, said["ANTHROPIC_BASE_URL"])
    return {"env": said}


# ------------------------------------------------------------ up and down


def build(m):
    o = options(m)
    if not o["engine"]:
        raise RuntimeError("machines.json does not say which engine %s is to have (container.engine)" % m.name)
    args = {"RIG_USER": USER, "RIG_UID": os.getuid(), "RIG_HOME": C.REAL_HOME, "RIG_ENGINE": o["engine"]}
    docker(m, "build", "-t", o["image"], *[x for k, v in args.items() for x in ("--build-arg", "%s=%s" % (k, v))],
           os.path.join(C.HERE, "linux"), timeout=3600)


def run_args(m):
    o, uid = options(m), os.getuid()
    env = {"RIG_USER": USER, "RIG_ROOT": m.root, "RIG_GB": int(m.rec.get("disk_gb") or 8), "RIG_FS": o["fs"], "RIG_TZ": o["timezone"]}
    return ["run", "--detach", "--init", "--name", name(m), "--hostname", m.name,
            "--privileged",     # it mounts its root; the machine it is privileged on is docker's own
            "--memory", str(o["memory"]), "--memory-swap", str(o["memory"]), "--cpus", str(o["cpus"]),
            "--publish", "127.0.0.1:%d:22" % o["port"], "--volume", "%s:%s" % (name(m), C.REAL_HOME),
            "--tmpfs", "/run/rig:size=1m,mode=755", "--tmpfs", "%s:size=1m,mode=700,uid=%d,gid=%d" % (C.MEMORY, uid, uid),
            *[x for k, v in env.items() for x in ("--env", "%s=%s" % (k, v))], o["image"]]


def bundle(files):
    """{name: text} as a tar of root's own files."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for n, text in files.items():
            info = tarfile.TarInfo(n)
            info.size, info.mode = len(text.encode()), 0o600 if n == "host_key" else 0o644
            t.addfile(info, io.BytesIO(text.encode()))
    return buf.getvalue()


def up(m):
    if not docker(m, "info", "--format", "{{.ServerVersion}}", check=False):
        raise RuntimeError("docker does not answer: start it first, with its memory limited (README.md)")
    names_here(m)
    sshd_here(m)
    if not is_up(m):
        build(m)
        docker(m, "rm", "--force", name(m), check=False)
        docker(m, *run_args(m))
        with open(key("host-" + m.key), encoding="utf-8") as f:
            docker(m, "exec", "-i", name(m), "sh", "-c", "tar -xf - -C /run/rig && touch /run/rig/ready",
                   stdin=bundle({"host_key": f.read(), "authorized_keys": public("in") + "\n"}))
    if not C.until(lambda: m.sh("true", check=False).returncode == 0, 60, 1):
        raise RuntimeError("%s does not answer by ssh: %s" % (m.name, docker(m, "logs", "--tail", "20", name(m), check=False)[-800:]))
    keep = lambda path, text: m.sh("umask 077; mkdir -p %s; cat > %s" % (  # noqa: E731
        shlex.quote(os.path.dirname(path)), shlex.quote(path)), stdin=text)
    aliases = sorted(set((m.rec.get("hosts") or {}).values()))
    keep(os.path.join(KEYS, "known"), "".join("%s %s\n" % (a, public("host-here")) for a in aliases))
    keep(os.path.join(KEYS, "config"), "".join(
        host(a, OUTSIDE, options(m)["back_port"], os.path.join(C.MEMORY, "back")) for a in aliases))
    with open(key("back"), encoding="utf-8") as f:
        keep(os.path.join(C.MEMORY, "back"), f.read())
    keep(C.ROUTE_IN_MEMORY, json.dumps(route()))


def down(m, wipe):
    """The container gone, and with it all that was in its memory. Its home, the rig's root in it, stays for the next `up`
    unless `wipe`. What did not go is said in `failed`."""
    said = {"sshd": C.stop(C.LIVE, "sshd")}
    failed = ["the rig's sshd (%s)" % said["sshd"]] if said["sshd"] not in C.ENDED else []
    listed = lambda *what: name(m) in docker(m, *what).split()  # noqa: E731
    try:
        docker(m, "stop", "-t", "20", name(m), check=False)
        docker(m, "rm", "--force", name(m), check=False)
        if wipe:
            docker(m, "volume", "rm", name(m), check=False)
        box = listed("ps", "--all", "--format", "{{.Names}}")
        home = listed("volume", "ls", "--format", "{{.Name}}")
        said.update(container="there" if box else "gone", home="kept" if home else "gone")
        failed += ["the container"] * box + ["its home"] * (wipe and home)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:     # docker gives no answer
        failed.append("the container: %s" % e)
    return {**said, "failed": failed} if failed else said
