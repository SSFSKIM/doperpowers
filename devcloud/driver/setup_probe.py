"""What a new Claude Code session gets on the machine this runs on, as one
line `SETUP {json}`: run on a Mac by the driver and on a host over SSH, by
`compare.py`, which explains it. Standard library alone, Python 3.9 on.

stdin holds {"programs": [...], "preferences": [...], "check": "<shell>"}, or
argv[1] does where stdin is this file. The session is a real one, given a
command of Claude Code's own instead of a prompt, so no model is called. No
setting's value under `env`, and none whose name says it is a secret, is ever
printed: a digest."""

import hashlib
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import tempfile
import time

HOME = pathlib.Path.home()
CONFIG = HOME / ".claude"
MANAGED = ("/etc/claude-code/managed-settings.json", "/Library/Application Support/ClaudeCode/managed-settings.json")
SECRET = re.compile(r"token|secret|password|credential|key$", re.I)
SESSION_WAIT = 90
ORDERED = ("prependPlugins",)     # lists whose order counts and whose managed value stands alone


def load(path):
    try:
        value = json.loads(pathlib.Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def digest(data):
    return "#" + hashlib.sha256(data if isinstance(data, bytes) else str(data).encode()).hexdigest()[:8]


def merged(under, over):
    """Settings as the engine lays one file over another: tables key by key,
    lists joined, anything else replaced."""
    out = dict(under)
    for key, value in over.items():
        have = out.get(key)
        if isinstance(value, dict) and isinstance(have, dict):
            out[key] = merged(have, value)
        elif isinstance(value, list) and isinstance(have, list) and key not in ORDERED:
            out[key] = have + [v for v in value if v not in have]
        else:
            out[key] = value
    return out


def flat(value, name=""):
    if isinstance(value, dict) and value:
        for key, inner in value.items():
            yield from flat(inner, f"{name}.{key}" if name else str(key))
    elif isinstance(value, list):
        yield name, json.dumps(value if name in ORDERED else sorted(json.dumps(v, sort_keys=True) for v in value))
    else:
        yield name, value if isinstance(value, (str, int, float, bool)) or value is None else json.dumps(value)


def settings():
    out = load(CONFIG / "settings.json")
    for path in MANAGED:
        over = load(path)
        # A managed declaration of a marketplace replaces the person's whole.
        markets = over.pop("extraKnownMarketplaces", {})
        out = merged(out, over)
        out.setdefault("extraKnownMarketplaces", {}).update(markets)
    # `env` values may be anything; the plugins' own state is the session's to say.
    out.pop("enabledPlugins", None)
    # The same shell is at another path on a host, which its boot says in its managed settings.
    env = out.get("env") or {}
    if isinstance(env.get("CLAUDE_CODE_SHELL"), str):
        env["CLAUDE_CODE_SHELL"] = os.path.basename(env["CLAUDE_CODE_SHELL"])
    return {f"setting {name}": digest(value) if name.startswith("env.") else shown(name, value)
            for name, value in flat(out)}


def shown(name, value):
    """`value` as it may be printed: a secret's, or a table's that may hold one, as a digest."""
    if value is not None and (SECRET.search(name) or isinstance(value, (dict, list))):
        return digest(json.dumps(value, sort_keys=True))
    return value


def session():
    """The `init` line of a new session. `/cost` is answered by Claude Code itself."""
    with tempfile.TemporaryDirectory() as empty, open(os.devnull) as nothing:
        proc = subprocess.Popen(["claude", "-p", "/cost", "--output-format", "stream-json", "--verbose",
                                 "--no-session-persistence"], cwd=empty, stdin=nothing, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, start_new_session=True)
        signal.signal(signal.SIGALRM, lambda *_: os.killpg(proc.pid, signal.SIGKILL))
        signal.alarm(SESSION_WAIT)
        try:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict) and event.get("type") == "system" and event.get("subtype") == "init":
                    return event
            return None
        finally:
            signal.alarm(0)
            for sent in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sent)
                except (ProcessLookupError, PermissionError):
                    break
                try:
                    proc.wait(10)
                    break
                except subprocess.TimeoutExpired:
                    continue


def loaded(init):
    out = {"Claude Code": init.get("claude_code_version"), "model": init.get("model"),
           "permission mode": init.get("permissionMode"), "output style": init.get("output_style")}
    names = lambda key: [x.get("name") if isinstance(x, dict) else x for x in init.get(key) or []]
    for kind, key in (("tool", "tools"), ("skill", "skills"), ("agent", "agents"), ("command", "slash_commands")):
        out.update({f"{kind} {name}": "" for name in names(key)})
    for command in names("skills"):
        out.pop(f"command {command}", None)
    out.update({f"plugin {p.get('name')}": p.get("version") or "" for p in init.get("plugins") or []})
    # A server still connecting when the session starts is not one that failed.
    out.update({f"server {s.get('name')}": "" if s.get("status") in ("connected", "pending") else s.get("status")
                for s in init.get("mcp_servers") or []})
    return out


def files():
    out = {}
    for path in [CONFIG / "CLAUDE.md", CONFIG / "keybindings.json", *(CONFIG / "hooks").glob("*"),
                 *(CONFIG / "agents").glob("**/*.md"), *(CONFIG / "output-styles").glob("*")]:
        if path.is_file() and not path.name.startswith("."):
            out[f"file {path.relative_to(CONFIG)}"] = digest(path.read_bytes())
    return out


def main():
    asked = json.loads(sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read() or "{}")
    facts, problems = {}, []
    init = session()
    if init is None:
        problems.append("a new session did not start")
    else:
        facts.update(loaded(init))
    facts.update(settings())
    facts.update(files())
    state = load(HOME / ".claude.json")
    facts.update({f"preference {name}": shown(name, state.get(name)) for name in asked.get("preferences") or []})
    facts["time zone"] = time.strftime("%z")
    shell = "for p in \"$@\"; do command -v \"$p\" >/dev/null 2>&1 && echo \"$p\"; done"
    found = subprocess.run(["bash", "-lc", shell, "bash", *(asked.get("programs") or [])], capture_output=True,
                           text=True, stdin=subprocess.DEVNULL).stdout.split()
    problems += [f"{name} is not on a session's PATH" for name in asked.get("programs") or [] if name not in found]
    if asked.get("check"):
        try:
            done = subprocess.run(["bash", "-lc", asked["check"]], capture_output=True, text=True, timeout=120,
                                  stdin=subprocess.DEVNULL)
            problems += [line.strip() for line in done.stdout.splitlines() if line.strip()]
            if done.returncode and not done.stdout.strip():
                problems.append(f"the profile's check exited {done.returncode}")
        except subprocess.TimeoutExpired:
            problems.append("the profile's check did not end within 2 minutes")
    print("SETUP " + json.dumps({"facts": facts, "problems": problems}))


if __name__ == "__main__":
    main()
