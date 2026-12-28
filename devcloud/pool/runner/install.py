"""The runner as a service of the machine's ordinary user."""

import getpass
import json
import os
import pathlib
import plistlib
import shutil
import signal
import subprocess
import sys
import time

from . import gpu, hold, launch, login, procs, record

RUNNER, LOCK = "devcloud-pool-runner.service", hold.UNIT
WHERE = pathlib.Path.home() / ".config/systemd/user"
DELEGATION = ("/etc/systemd/system/user@.service.d/devcloud-pool.conf",
              "# lets a user's services share the processors by weight\n[Service]\nDelegate=cpu cpuset io memory pids\n")
WINDOWS = ("/etc/sysctl.d/91-devcloud-pool-tcp.conf",
           "# devcloud pool: machines of other continents are 140 ms and more away, where Linux's usual 6 MB are 20 MB/s\n"
           "net.ipv4.tcp_rmem = 4096 131072 67108864\nnet.ipv4.tcp_wmem = 4096 65536 67108864\n")

AGENT = "com.doperpowers.devcloud-pool-runner"           # macOS's name for the service
AGENTS = pathlib.Path.home() / "Library/LaunchAgents"

DELIVER_S = 60


def units(config_path, app=launch.APP, python=sys.executable):
    """{file name: text} of the user units that the config asks for."""
    config_path = pathlib.Path(config_path).resolve()
    config = json.loads(config_path.read_bytes())
    found = {RUNNER: f"""[Unit]
Description=devcloud pool runner
StartLimitIntervalSec=0

[Service]
WorkingDirectory={app}
ExecStart={python} -m pool.runner --config {config_path}
Restart=always
RestartSec=1
# jobs have units of their own; where they have not, they outlive the runner all the same
KillMode=process
OOMPolicy=continue
CPUWeight=200

[Install]
WantedBy=default.target
"""}
    if config.get("lock"):
        found[LOCK] = f"""[Unit]
Description=keeps this machine's older queue from starting work beside the devcloud pool
StartLimitIntervalSec=0

[Service]
WorkingDirectory={app}
# which lock, it reads in a file there that the runner writes, so that another one is taken only when nothing runs
ExecStart={python} -m pool.runner.hold {config_path.parent}
Restart=on-failure
RestartSec=1

[Install]
WantedBy=default.target
"""
    return found


def tell(argv, data=None):
    return subprocess.run(argv, env=launch.user_bus(), input=data, capture_output=True, text=True)


def install(config_path):
    """Installs or updates the service and starts it on this code. (exit status, one sentence)."""
    config_path = pathlib.Path(config_path).resolve()
    config = json.loads(config_path.read_bytes())
    os.chmod(config_path, 0o600)
    if not procs.LINUX and config.get("systemd") is not False:
        return agent(config_path)
    if config.get("systemd") is False or not launch.has_systemd():
        return plain(config_path)
    user, notes = getpass.getuser(), []
    if not pathlib.Path("/var/lib/systemd/linger", user).exists():
        if tell(["loginctl", "enable-linger", user]).returncode and tell(["sudo", "-n", "loginctl", "enable-linger", user]).returncode:
            return 1, (f"lingering is off for {user} and could not be turned on, so jobs would end with the last login: "
                       f"run `sudo loginctl enable-linger {user}` there")
    if "cpu" not in controllers():
        path, text = DELEGATION
        done = tell(["sudo", "-n", "sh", "-c", f"mkdir -p {os.path.dirname(path)} && cat > {path} && systemctl daemon-reload"], text)
        if done.returncode:
            notes.append(f"processors are not shared by weight here, which needs root to write {path}")
    path, text = WINDOWS
    if not (pathlib.Path(path).exists() and pathlib.Path(path).read_text() == text) and tell(
            ["sudo", "-n", "sh", "-c", f"cat > {path} && sysctl -q -p {path}"], text).returncode:
        notes.append(f"outputs from far machines come slowly, which needs root to write {path}")
    wanted = units(config_path)
    try:
        WHERE.mkdir(parents=True, exist_ok=True)
    except PermissionError:           # a ~/.config that whoever set the machine up made as root
        if tell(["sudo", "-n", "install", "-d", "-o", user, str(WHERE.parent), str(WHERE)]).returncode:
            return 1, f"{WHERE} cannot be made, since a directory above it is not {user}'s: change its owner there"
    for name in wanted:
        (WHERE / name).write_text(wanted[name])
    remove({RUNNER, LOCK} - set(wanted), config_path)
    # a manager that was running when it was given the processors learns it only by starting over, which its units outlive
    tell(["systemctl", "--user", "daemon-reload" if "cpu" in controllers("subtree_control") else "daemon-reexec"])
    if LOCK in wanted:
        tell(["systemctl", "--user", "enable", "--now", LOCK])     # started, not restarted: the lock is never let go
    tell(["systemctl", "--user", "enable", RUNNER])
    stop_plain(config_path)
    started = tell(["systemctl", "--user", "restart", RUNNER])
    time.sleep(1.5)
    if started.returncode or tell(["systemctl", "--user", "is-active", RUNNER]).stdout.strip() != "active":
        said = tell(["journalctl", "--user", "-u", RUNNER, "-n", "3", "-o", "cat"]).stdout.strip() or started.stderr.strip()
        return 1, f"the runner does not stay up: {said}"
    if shutil.which("nvidia-smi") and not gpu.log_followers():
        notes.append(gpu.BLIND)
    return 0, "; ".join([f"the runner of {config.get('name')} runs as {RUNNER}", *notes])


def uninstall(config_path):
    """Takes back what `install` did outside this directory, for a machine that has no job left. Lingering stays on: whether
    somebody else needs it by now cannot be told."""
    config_path, notes = pathlib.Path(config_path).resolve(), []
    until = time.monotonic() + DELIVER_S
    while left := undelivered(config_path.parent / "store/attempts"):
        if time.monotonic() > until:
            return 1, f"the runner stays: the coordinator does not have everything yet of {', '.join(left)}. Run it again in a while"
        time.sleep(0.5)
    if runs_as_agent(config_path):
        quit_agent()
        (AGENTS / f"{AGENT}.plist").unlink()
    if launch.has_systemd():
        for name in (RUNNER, LOCK):
            if (WHERE / name).exists():
                tell(["systemctl", "--user", "disable", "--now", name])
                (WHERE / name).unlink()
        tell(["systemctl", "--user", "daemon-reload"])
        for path, text in (DELEGATION, WINDOWS):
            if pathlib.Path(path).exists() and pathlib.Path(path).read_text() == text and tell(
                    ["sudo", "-n", "sh", "-c", f"rm {path} && systemctl daemon-reload"]).returncode:
                notes.append(f"{path} is still there: it needs root")
    stop_plain(config_path)
    until = time.monotonic() + 20
    while record.locked(config_path.parent / "store/lock"):
        if time.monotonic() > until:
            return 1, "the runner does not end"
        time.sleep(0.1)
    if (claim := json.loads(config_path.read_bytes()).get("claim")) and claim.get("release"):
        gave = subprocess.run(["bash", "-c", claim["release"]], cwd=config_path.parent, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if gave.returncode:
            notes.append(f"its claim is not released: {(gave.stdout + gave.stderr).strip()[:300]}")
    (config_path.parent / "hold").write_text("")        # and the older queue's lock, where a process of its own has it
    while record.locked(config_path.parent / "holder"):
        if time.monotonic() > until:
            return 1, "the machine's older queue is still locked"
        time.sleep(0.1)
    try:
        login.forget(config_path.parent)
    except OSError as error:
        notes.append(f"~/{login.FILE} may still let the pool's hosts in: {error}")
    return 0, "; ".join(["the runner is gone", *notes])


def undelivered(attempts):
    """The attempts that run here, or whose end or log the coordinator there is now does not have."""
    try:
        generation = int((attempts.parent / "generation").read_text())
    except (OSError, ValueError):
        return []
    return sorted(at.name for at in attempts.glob("*") if (at / "grant.json").exists() and not (at / "refused.json").exists()
                  and (record.read(at / "acked") or {}).get("generation") != generation)


def remove(names, config_path):
    for name in names:
        if name == LOCK and record.locked(config_path.parent / "holding"):
            continue        # it ends by itself when the runner has given the lock back, which it does when nothing runs
        if (WHERE / name).exists():
            tell(["systemctl", "--user", "disable", "--now", name])
            (WHERE / name).unlink()


def controllers(what="controllers"):
    """What this user's systemd was given to share out, or with "subtree_control" what it does share out."""
    try:
        return pathlib.Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/cgroup.{what}").read_text().split()
    except OSError:
        return []


def stop_plain(config_path):
    """Ends the runner that works from this directory; its jobs go on."""
    lock = config_path.parent / "store/lock"
    if record.locked(lock):
        try:
            os.kill(int(lock.read_text()), signal.SIGTERM)
        except (ValueError, ProcessLookupError):
            pass


def agent(config_path):
    """macOS: launchd keeps it, from this user's login on. (A Mac that nobody is to log in to by hand needs automatic login.)"""
    path = AGENTS / f"{AGENT}.plist"
    path.parent.mkdir(parents=True, exist_ok=True)
    log = str(config_path.parent / "runner.log")
    path.write_bytes(plistlib.dumps({
        "Label": AGENT, "ProgramArguments": [sys.executable, "-m", "pool.runner", "--config", str(config_path)], "WorkingDirectory": str(launch.APP),
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 2, "StandardOutPath": log, "StandardErrorPath": log,
        "ProcessType": "Interactive",           # else its jobs, which inherit it, get slow processors and disks
        "AbandonProcessGroup": True,            # jobs outlive the runner
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"}}))
    quit_agent()
    stop_plain(config_path)
    until = time.monotonic() + 20
    while record.locked(lock := config_path.parent / "store/lock"):
        if time.monotonic() > until:
            return 1, "the runner that is there does not end"
        time.sleep(.1)
    said = ""
    for domain in DOMAINS:
        for _ in range(10):         # one that was just taken out is still there for a moment
            ran = tell(["launchctl", "bootstrap", f"{domain}/{os.getuid()}", str(path)])
            if not ran.returncode:
                break
            time.sleep(.5)
        said = ran.stderr.strip()
        if not ran.returncode:
            break
    else:
        return 1, f"launchd does not take the runner: {said}"
    until = time.monotonic() + 10
    while not record.locked(lock):
        if time.monotonic() > until:
            last = (pathlib.Path(log).read_text(errors="replace").strip().splitlines() or [""])[-1]
            return 1, f"the runner does not stay up: {last}"
        time.sleep(.2)
    return 0, f"the runner of {json.loads(config_path.read_bytes()).get('name')} runs as {AGENT}"


DOMAINS = ("gui", "user")        # somebody's session at the screen, or without one


def runs_as_agent(config_path):
    try:
        return str(config_path) in plistlib.loads((AGENTS / f"{AGENT}.plist").read_bytes())["ProgramArguments"]
    except (OSError, plistlib.InvalidFileException):
        return False


def quit_agent():
    for domain in DOMAINS:
        tell(["launchctl", "bootout", f"{domain}/{os.getuid()}/{AGENT}"])


def plain(config_path):
    """Without the user's systemd: a process of its own, which the next boot does not bring back."""
    remove({RUNNER, LOCK}, config_path)         # of a time when it was to use systemd
    stop_plain(config_path)
    with open(config_path.parent / "runner.log", "ab") as log:
        runner = subprocess.Popen([sys.executable, "-m", "pool.runner", "--config", str(config_path)], cwd=launch.APP,
                                  stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    time.sleep(1.5)
    if runner.poll() is not None:
        said = (config_path.parent / "runner.log").read_text().strip().splitlines() or [""]
        return 1, f"the runner does not stay up: {said[-1]}"
    return 0, f"the runner runs as process {runner.pid}; there is no systemd here to start it again after a boot"
