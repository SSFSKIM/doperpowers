# Runs on the machine that install.py reaches: the program comes on stdin ahead of one line of JSON, the order, and
# what belongs to it. Its answer is the last line of stdout; a token is taken from the order and never printed but to
# the client that asked for its own, which reads it from this pipe. Python 3.10, standard library, nothing of the
# package: that is what it installs.
import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile

order = json.loads(sys.stdin.buffer.readline())
base = os.path.join(os.path.expanduser("~"), order["dir"])
app = os.path.join(base, "app")
config_path = os.path.join(base, "config.json")


def end(text):
    print(text, file=sys.stderr)
    sys.exit(1)


def held():
    try:
        with open(config_path) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError:
        end(config_path + " is not JSON; repair or remove it")


def program(*words):
    done = subprocess.run([sys.executable, "-m", *words], cwd=app, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if done.returncode:
        end(((done.stderr.strip() or done.stdout.strip()).splitlines() or [f"{words[0]} ended with {done.returncode}"])[-1])
    return done.stdout


def place():
    """The package beside the one in use, then in its place."""
    os.makedirs(base, mode=0o700, exist_ok=True)
    new, old = f"{app}.new", f"{app}.old"
    for path in (new, old):
        shutil.rmtree(path, ignore_errors=True)
    os.mkdir(new)
    with tarfile.open(fileobj=io.BytesIO(sys.stdin.buffer.read())) as tar:
        tar.extractall(new)
    if os.path.exists(app):
        os.rename(app, old)
    os.rename(new, app)
    shutil.rmtree(old, ignore_errors=True)
    config = held()
    try:
        tailnet = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=20).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        tailnet = []
    return {"system": platform.system(), "tailnet": tailnet[0] if tailnet else "",
            "config": {"name": config.get("name"), "coordinator": config.get("coordinator"), "token": bool(config.get("token")),
                       "digest": hashlib.sha256((config.get("token") or "").encode()).hexdigest()}}


def configure():
    """What the machine's owner put there (`lock`, `rule`, `awake`) stays."""
    aside = config_path + ".new"
    if os.path.exists(aside):
        os.unlink(aside)
    with os.fdopen(os.open(aside, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump({**held(), **order["config"]}, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(aside, config_path)


def remove():
    """The services, then the directory. Not where another pool's runner has taken this one's place."""
    config = held()
    if not os.path.isdir(base):
        return {"said": "nothing of the pool is there"}
    if config and (config.get("name"), config.get("coordinator")) != (order["name"], order["coordinator"]):
        end(f"{base} belongs to {config.get('name')} of {config.get('coordinator')} now")
    said = program("pool.runner", "uninstall").strip() if config and os.path.isdir(app) else "no runner was installed"
    for place, names, _ in os.walk(base):       # what a job made read-only
        for name in names:
            path = os.path.join(place, name)
            if not os.path.islink(path):
                os.chmod(path, 0o700)
    os.chdir("/")
    shutil.rmtree(base)
    return {"said": said}


if order["do"] == "remove":
    answer = remove()
elif order["do"] == "place":
    answer = place()
elif order["do"] == "runner":
    configure()
    answer = {"said": program("pool.runner", "install").strip()}
else:
    state = os.path.join(base, "state")
    program("pool.coord", "install", "--dir", state, "--listen", order["listen"],
            *(["--cache", str(order["cache"])] if order.get("cache") is not None else []))
    said = program("pool.coord", "admin", "--dir", state, "token", "client", order["client"]) if order["client"] else ""
    answer = {"token": (said.split() or [""])[-1]}
print(json.dumps(answer))
