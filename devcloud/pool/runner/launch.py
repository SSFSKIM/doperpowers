"""Starting a supervisor so that it outlives the runner, and making sure that nothing of a job is left when it is over.

With the user's systemd each attempt is a transient unit; without it, a process of its own session."""

import functools
import os
import pathlib
import subprocess
import sys
import time

from . import machine, procs, record

APP = pathlib.Path(__file__).resolve().parents[2]       # what holds the package `pool`
SLICE = "devcloudpool.slice"          # beside the runner and the person's own services, sharing with them as equals
SUPERVISOR_GB = 0.125
OVER = 3            # times its claim: the most memory a job gets, where the machine has it to spare (loop.share_memory). Its own group holds it to less
SUPERVISE = [sys.executable, "-m", "pool.runner.supervise"]


def user_bus():
    """This process's environment, with the user's systemd findable from a plain login too."""
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return env


@functools.cache
def has_systemd():
    if not procs.LINUX or not pathlib.Path("/run/systemd/system").exists():
        return False
    try:
        return subprocess.run(["systemctl", "--user", "show", "--property=Version"], env=user_bus(), capture_output=True,
                              timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@functools.cache
def limits_memory():
    """Whether a job's memory can be held to less than its limit while it runs: this user's systemd was given that controller."""
    at = pathlib.Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/cgroup.controllers")
    try:
        return "memory" in at.read_text().split()
    except OSError:
        return False


def unit(store_id, key):
    return f"devcloud-job-{store_id[:8]}-{key}.service"


def weight(cores, background):
    """The share of the processors when they are short: 100 for each asked for, next to nothing for background work."""
    return 1 if background else min(10000, max(1, round(100 * cores)))


def hold_to(cores):
    """No more processors than the pool's part of the machine for all its jobs together; None: as many as there are."""
    quota = f"{100 * cores:g}%" if cores else ""
    try:
        subprocess.run(["systemctl", "--user", "set-property", SLICE, f"CPUQuota={quota}"], env=user_bus(), capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        pass


def start(at, unit_name, plan, background):
    """Starts a supervisor for the attempt's directory; more than one does no harm. A sentence when it failed."""
    program = [*SUPERVISE, str(at)]
    if unit_name:
        argv = ["systemd-run", "--user", "--quiet", "--collect", f"--unit={unit_name}", f"--slice={SLICE}",
                "--service-type=exec", f"--setenv=PYTHONPATH={APP}", f"--working-directory={APP}"]
        for setting in ("Delegate=yes", "KillMode=mixed", "TimeoutStopSec=20", "OOMPolicy=continue", "TasksMax=infinity",
                        f"MemoryMax={int((OVER * plan['gb'] + SUPERVISOR_GB) * procs.GB)}", "MemorySwapMax=0",
                        f"CPUWeight={weight(plan['cores'], background)}"):
            argv += ["-p", setting]
        ran = subprocess.run([*argv, "--", *program], env=user_bus(), capture_output=True, text=True)
        if ran.returncode and "already" not in ran.stderr:
            return (ran.stderr.strip().splitlines() or [f"systemd-run ended with {ran.returncode}"])[-1]
        return None
    ran = subprocess.run([*program, "--detach"], env={**os.environ, "PYTHONPATH": str(APP)}, cwd=APP,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return f"the supervisor ended with {ran.returncode}" if ran.returncode else None


def leave_nothing(at, plan):
    """Ends what an attempt's supervisor did not live to end. False when something is still there, or may be."""
    if (at / "clean").exists() or not plan or plan.get("boot", machine.boot_id()) != machine.boot_id():
        return True
    group = (record.read(at / "box.json") or {}).get("group")
    said = None
    if group:      # systemd ends what is left of a unit whose main process is gone
        group = pathlib.Path(group)
        begun = time.monotonic()
        while time.monotonic() - begun < 30:
            try:
                if not procs.populated(group):
                    return True
            except OSError as error:
                if str(error) != said:
                    print(f"{group}: {error}", file=sys.stderr, flush=True)
                said = str(error)
            if time.monotonic() - begun > 5:
                procs.kill_group(group)
            time.sleep(0.05)
        return False
    began = record.read(at / "began")
    return procs.Family(plan["mark"], began["at"], firsts=record.started(at)).end() if began else True
