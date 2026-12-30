"""One machine's setup. Plan from reads alone, then apply after one answer.

The two launchers share a Python pin beside settings.json: a session's PATH
need not be the installing terminal's. The service pins the same interpreter
itself (daemon install). Neither service-manager output nor settings values
are safe to show. Run before migration: even a migration lock is a write.
"""

import json
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys
import time
from xml.parsers.expat import ExpatError

import sminos
import sminos_daemon as daemon
import sminos_move_machine as machine
import sminos_thin as thin

HOOKS = "CLAUDE_CODE_ENABLE_FUNCTION_HOOKS"
ORDER = ["to-human@doperpowers", "sminos@doperpowers", "doperpowers@doperpowers"]
UNIT = daemon.UNIT
DOMAIN = "gui/%d" % os.getuid()
JOB = DOMAIN + "/" + daemon.LABEL


def fail(message):
    sminos.die("setup: " + message, 1)


def read(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def invalid(_):
    raise ValueError


def settings(path, data):
    if data is None:
        return {}
    try:
        value = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=invalid)
        if isinstance(value, dict) and isinstance(value.get("env", {}), dict):
            order = value.get("prependPlugins", [])
            if isinstance(order, list) and all(isinstance(k, str) for k in order):
                return value
    except (ValueError, RecursionError):
        pass
    fail(f"fix {path} and rerun setup; expected a JSON object with unique keys, env an object and prependPlugins a list of names.")


def put(text, key, value):
    """Replace one value or insert one member in a validated JSON object.
    Leave unrelated spelling, spacing and even number literals untouched."""
    decoder = json.JSONDecoder()
    pos = text.index("{") + 1
    space = re.compile(r"\s*")
    gap = space.match(text, pos).group()
    at = pos + len(gap)
    while text[at] != "}":
        name, end = decoder.raw_decode(text, at)
        start = space.match(text, text.index(":", end) + 1).end()
        _, pos = decoder.raw_decode(text, start)
        if name == key:
            return text[:start] + (value(text[start:pos]) if callable(value) else value) + text[pos:]
        at = space.match(text, pos).end()
        if text[at] == ",":
            at = space.match(text, at + 1).end()
    prefix = "" if text[pos - 1] == "{" else "," + (gap or " ")
    return text[:pos] + prefix + json.dumps(key) + ": " + value + text[pos:]


def changes(path, raw, plan):
    user = settings(path, raw)
    policy = {}
    for file in machine.managed_files():
        layer = settings(file, read(Path(file)))
        if "env" in layer:
            layer["env"] = {**policy.get("env", {}), **layer["env"]}
        policy.update(layer)

    env = user.get("env", {})
    managed = policy.get("env", {})
    add_hooks = HOOKS not in env and HOOKS not in managed
    if HOOKS in managed:
        print(f"Managed settings control env.{HOOKS}.")
        if managed[HOOKS] != "1":
            fail(f"ask your administrator to set env.{HOOKS} to \"1\" in managed settings.")
    elif HOOKS in env and env[HOOKS] != "1":
        fail(f"{path} sets env.{HOOKS} differently; set it to \"1\" yourself to enable function hooks.")
    if os.environ.get(HOOKS, "1") != "1":
        fail(f"your shell sets {HOOKS} differently; unset it or set it to 1 and rerun setup.")

    # Any nonempty managed policy seats the plugins, even if it omits the
    # tier list (sminos plugin design §4). Don't write an ignored user list.
    order = (policy or user).get("prependPlugins", [])
    if policy:
        print("Managed settings control prependPlugins.")
        if order[:1] != ORDER[1:2] and order[:2] != ORDER[:2]:
            fail("ask your administrator to put sminos@doperpowers first in managed prependPlugins, after to-human if used.")
    wanted = ORDER + [k for k in order if k not in ORDER]
    add_order = not policy and wanted != order
    if not add_hooks and not add_order:
        return None
    target = path.resolve()
    plan.append(f"Update {path}" + (f" (through to {target})" if target != path else "") + ":")
    text = raw.decode() if raw is not None else "{}"
    if add_hooks:
        plan.append(f'  Set env.{HOOKS} to "1".')
        # Insert within env rather than serializing the other variables.
        if "env" in user:
            text = put(text, "env", lambda old: put(old, HOOKS, '"1"'))
        else:
            text = put(text, "env", json.dumps({HOOKS: "1"}))
    if add_order:
        plan.append("  Put " + ", ".join(ORDER) + " first in prependPlugins, keeping the other entries.")
        text = put(text, "prependPlugins", json.dumps(wanted))
    if raw is None:
        text = json.dumps(json.loads(text), indent=2) + "\n"
    return text.encode()


def manager(*args, required=False):
    """Only the outcome leaves here, never diagnostics or launchctl print's environment."""
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12)
        if not p.returncode:
            return p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    if required:
        hint = "log in to the Mac desktop" if args[0] == "launchctl" else "check that systemd --user is running"
        fail(f"{' '.join(args[:3])} failed; {hint} and rerun setup.")
    return None


def answers():
    """An empty request gets the executor's protocol reply, without sending
    any environment, passing descriptors or starting a verb."""
    import socket
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(0.5)
            sock.connect(os.path.join(sminos.root(), "daemon", thin.SOCKET))
            sock.sendall(b"{}\n")
            reply = thin._Lines(sock).next(timeout=0.5)
            return bool(reply and reply.get("t") == "refuse" and reply.get("v") == thin.PROTOCOL)
    except OSError:
        return False


def installed(path, mac, python, cli):
    """(current, previous environment). A repair should not drop a route
    or machine name just because it isn't set in this particular shell."""
    data = read(path)
    if not data:
        return False, None
    private = stat.S_IMODE(path.stat().st_mode) == 0o600
    if mac:
        try:
            plist = plistlib.loads(data)
        except (ValueError, ExpatError, plistlib.InvalidFileException):
            return False, None  # interrupted older in-place installer
        env = plist.get("EnvironmentVariables") if isinstance(plist, dict) else None
        if not isinstance(env, dict) or not all(isinstance(v, str) for v in env.values()):
            return False, None
        correct = (plist.get("ProgramArguments") == [python, cli, "daemon", "run"]
                   and plist.get("Label") == daemon.LABEL and plist.get("KeepAlive"))
    else:
        lines = data.splitlines()
        command = "ExecStart=%s %s daemon run" % (daemon.unit_word(python), daemon.unit_word(cli, argument=True))
        correct = command.encode() in lines and b"WantedBy=default.target" in lines
        env = {}
        for line in lines:
            if line.startswith(b"Environment="):
                # unit_word emits a single JSON-compatible quoted string with
                # percent specifiers doubled. Don't guess at other unit syntax.
                word = line[len(b"Environment="):]
                try:
                    value = json.loads(word, strict=False).replace("%%", "%")
                    if daemon.unit_word(value).encode() != word:
                        raise ValueError
                    key, value = value.split("=", 1)
                except (ValueError, AttributeError):
                    fail(f"cannot preserve the environment in {path}; run sminos daemon install with the original environment first.")
                env[key] = value
    same = env.get("SMINOS_HOME") == sminos.root()
    return private and correct and same, env if same and env.get("PATH") else None


def launchd_stale(info, python, cli, environment):
    """A manual daemon install can leave an earlier job loaded. Compare
    the job's own environment, not the default or inherited one above it."""
    if not info:
        return False
    lines = [line.strip() for line in info.splitlines()]
    if b"arguments = {" in lines:
        at = lines.index(b"arguments = {") + 1
        if lines[at:at + 2] != [os.fsencode(python), os.fsencode(cli)]:
            return True
    if environment and b"environment = {" in lines:
        at = lines.index(b"environment = {") + 1
        loaded = {}
        for line in lines[at:]:
            if line == b"}":
                break
            key, _, value = line.partition(b" => ")
            loaded[key] = value
        return any(loaded.get(os.fsencode(k)) != os.fsencode(v) for k, v in environment.items())
    return False


def setup(yes):
    config = Path(sminos.config_dir())
    path = config / "settings.json"
    target = path.resolve()
    raw = read(target)
    plan = []
    updated = changes(path, raw, plan)
    if updated is not None and raw is not None:
        backup = config / "settings.json.sminos.bak"
        n = 1
        while os.path.lexists(backup):
            n += 1
            backup = config / f"settings.json.sminos.bak.{n}"
        plan.append(f"Keep the original in {backup}.")

    python = daemon.interpreter()
    pin = config / "sminos-python"
    pinned = os.fsencode(python) + b"\n"
    save = read(pin) != pinned
    if save:
        plan.append(f"Save {python} in {pin} for later calls to sminos.")

    mac = daemon.service() == "launchd"
    service = Path(daemon.plist_path() if mac else daemon.unit_path())
    cli = daemon.installed_cli()
    current, environment = installed(service, mac, python, cli)
    install = not current
    if mac:
        info = manager("launchctl", "print", JOB)
        loaded = info is not None
        stale = launchd_stale(info, python, cli, environment)
        enabled, linger = True, True
    else:
        loaded = manager("systemctl", "--user", "is-active", UNIT) is not None
        stale = loaded and manager("systemctl", "--user", "show", UNIT, "-p", "NeedDaemonReload", "--value") == b"yes"
        enabled = manager("systemctl", "--user", "is-enabled", UNIT) == b"enabled"
        linger = manager("loginctl", "show-user", str(os.getuid()), "-p", "Linger", "--value") == b"yes"
    start = install or stale or not loaded or not answers()
    if install:
        plan.append(f"Write {service} for Python {python} (private; may include gateway credentials).")
    if start or not enabled:
        action = "Restart" if loaded and start else "Start" if start else "Enable"
        how = "launchd" if mac else "systemd --user (enable at login)"
        plan.append(f"{action} the sminos daemon with {how}; state and logs go under {sminos.root()}.")
    if not linger:
        plan.append("Enable lingering for your account (loginctl enable-linger) so user services run after logout.")
    if not plan:
        print("Nothing to do: the sminos daemon is running and Claude Code is configured for new sessions.")
        return
    print("Function hooks run code from installed plugins inside Claude Code.")
    for line in plan:
        print("  " + line)
    sys.stdout.flush()
    if not yes:
        if not sys.stdin.isatty():
            fail("no terminal; nothing changed. Run in a terminal or pass --yes.")
        if input("Apply these changes? [y/N] ").strip().lower() not in ("y", "yes"):
            fail("nothing changed.")

    if updated is not None:
        if path.resolve() != target or read(target) != raw:
            fail(f"{path} changed during setup; rerun to review it.")
        mode = 0o600
        if raw is not None:
            mode = stat.S_IMODE(target.stat().st_mode)
            with backup.open("xb") as f:
                f.write(raw)
        daemon.install_file(target, updated, mode)
    if save:
        daemon.install_file(pin, pinned)

    # Unload before replacing: a retry after an interruption must never
    # mistake an old loaded definition for the newly written file.
    if start:
        os.makedirs(sminos.root(), mode=0o700, exist_ok=True)  # managers open daemon.out before exec
    # systemd forgets NeedDaemonReload as soon as daemon-reload returns,
    # even when the old process survives it. Leave a stopped job on interruption.
    # launchctl kickstart can wait out the job's full 60-second throttle;
    # unloading and bootstrapping also picks up its latest environment.
    if loaded and start and (mac or install or stale):
        if mac:
            manager("launchctl", "bootout", JOB, required=True)
        else:
            manager("systemctl", "--user", "stop", UNIT, required=True)
        loaded = False
    if install:
        daemon.cmd_install(None, quiet=True, environment=environment)
    if mac and start:
        # launchd can return error 5 for several seconds after bootout.
        for delay in (0, 1, 2, 3):
            time.sleep(delay)
            if manager("launchctl", "bootstrap", DOMAIN, str(service), required=delay == 3) is not None:
                break
    if not mac and (start or not enabled):
        manager("systemctl", "--user", "daemon-reload", required=True)
        manager("systemctl", "--user", "enable", "--now", UNIT, required=True)
        if start and loaded:
            manager("systemctl", "--user", "restart", UNIT, required=True)
    if not linger and manager("loginctl", "enable-linger", "--no-ask-password") is None:
        print(f"User services can stop at logout. Ask an administrator to run: sudo loginctl enable-linger {os.getuid()}")
    until = time.monotonic() + 15
    while not answers():
        if time.monotonic() >= until:
            fail(f"the daemon did not answer; check {sminos.root()}/daemon.out and rerun setup.")
        time.sleep(0.2)
    print("The sminos daemon is running. Open a new Claude Code session to use sminos.")


def run(yes):
    try:
        setup(yes)
    except (EOFError, KeyboardInterrupt):
        fail("interrupted; rerun setup to finish.")
    except OSError as e:
        fail(f"{e.filename or 'file operation'}: {e.strerror}; check access and rerun setup.")
