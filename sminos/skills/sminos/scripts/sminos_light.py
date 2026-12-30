"""sminos_light — the few plain functions of sminos.py that a session's bridge child (sminos_bridge) runs on, and a
way to the rest.

Every session keeps a bridge child for its life, and importing sminos.py was a third of that child's memory (some
8 MB of 25) for a handful of small functions. The child takes this module in its place: what is defined here says
what sminos.py's own says, read by read and byte for byte where a file is written (tests/test_light_bridge.py holds
each pair equal), and any other name is sminos.py's, which is then imported and stays: what the child cannot do
lightly it does as it always did. What needs the whole of sminos.py on an ordinary day (an export to the log, the
session's lane on its record, a wake) the child asks of `daemon run`'s executor first (sminos_bridge.work_done).

It imports nothing of sminos and little of the standard library: tempfile, http and email alone are megabytes."""

import json
import os
import re
import subprocess
import sys

EXIT_USAGE, EXIT_UNKNOWN = 2, 4
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
MEMBER_MARK = "SMNS_MEMBER"


def __getattr__(name):
    """A name not defined here is sminos.py's."""
    if name.startswith("__"):
        raise AttributeError(name)
    import sminos
    return getattr(sminos, name)


def die(msg, code=EXIT_USAGE):
    sys.stderr.write("sminos: %s\n" % msg)
    sys.exit(code)


def warn(msg):
    sys.stderr.write("sminos: warning: %s\n" % msg)


def root():
    if os.environ.get("AGORA_HOME") is not None:
        die("AGORA_HOME is set, but the tool is now sminos — export SMINOS_HOME instead (and unset AGORA_HOME)")
    return os.environ.get("SMINOS_HOME") or os.environ.get("DAEMON_HOME") \
        or os.path.join(os.path.expanduser("~"), ".claude", "sminos")


def config_dir():
    return os.path.abspath(os.path.expanduser(
        os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")))


def json_at(path):
    with open(path, "rb") as f:
        return json.loads(f.read())


def write_json(path, data, mode=0o600):
    """Written whole beside the path and moved over it."""
    tmp = os.path.join(os.path.dirname(path), ".tmp-%d-%s" % (os.getpid(), os.urandom(6).hex()))
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(data, f, ensure_ascii=False)
            f.write("\n")
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _mtime(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return 0.0


def parent_pid(pid):
    try:
        out = subprocess.run(["ps", "-o", "ppid=", "-p", str(int(pid))], capture_output=True, text=True,
                             timeout=5).stdout.strip()
    except (TypeError, ValueError, OSError, subprocess.SubprocessError):
        return None
    return int(out) if out.isdigit() else None


def pid_alive(pid):
    try:
        pid = int(pid)
        if pid <= 0:   # kill would check a process group, not a process
            return False
        os.kill(pid, 0)
    except (ProcessLookupError, ValueError, TypeError, OverflowError):
        return False
    except PermissionError:
        return True
    return True


def engine_spare(rec):
    return rec.get("spare") is True


def session_lane(session):
    """What the session's record says of its controller, unvalidated: its lane, "" for a record that names none,
    None where there is no record to be read. A lane read here only saves the write that would say it again."""
    try:
        rec = json_at(os.path.join(root(), "session-records", session + ".json"))
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict):
        return None
    held = rec.get("controller")
    return str(held.get("lane") or "") if isinstance(held, dict) else ""
