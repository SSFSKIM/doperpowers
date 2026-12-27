"""sminos_move_machine — what a machine gives a session that no file of the session's does: the settings in force, a model
that answers, a shell, and that its processes outlive a login (docs/doperpowers/specs/2026-12-26-session-move-design.md, D10).

    settings(folder)      the settings Claude Code runs with here
    models(settings)      whether what model requests go to answers from here, and what it lists
    shell(settings)       the shell a session's commands run in here
    ends_with_login()     whether the sminos daemon here goes when its user's last login does
    set_up(folders)       in which of these repositories `devenv up` has run here

Looked at by sminos_move_check at both ends of a move, and judged there. Nothing here changes anything, starts a program or
says a secret.
"""
import base64
import http.client
import json
import os
import pwd
import re
import shutil
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import sminos

ANSWERS_S = (6, 15)      # how long the model route gets, then once more
MANAGED = {"darwin": "/Library/Application Support/ClaudeCode"}   # else /etc/claude-code (2.1.337)
ELSEWHERE = {"CLAUDE_CODE_USE_BEDROCK": "Bedrock", "CLAUDE_CODE_USE_VERTEX": "Vertex"}


# ------------------------------------------------------------------ settings


def managed_files():
    """The settings an administrator gives every session of this machine, in the order the engine lays them on."""
    base = MANAGED.get(sys.platform, "/etc/claude-code")
    try:
        more = sorted(n for n in os.listdir(os.path.join(base, "managed-settings.d")) if n.endswith(".json") and n[0] != ".")
    except OSError:
        more = []
    return [os.path.join(base, "managed-settings.json"), *(os.path.join(base, "managed-settings.d", n) for n in more)]


def settings(folder):
    """(what is in force, the files that are there and do not read): the user's settings.json, over it the machine's own."""
    out, unread = {}, []
    for path in (os.path.join(folder, "settings.json"), *managed_files()):
        try:
            got = sminos.json_at(path)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, ValueError):
            got = None
        if not isinstance(got, dict):
            unread.append(path)
            continue
        for key, value in got.items():
            out[key] = {**out[key], **value} if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out, unread


def environment(got):
    """What a session's process here finds of the variables that decide on its route and its shell: the settings', this process's
    beneath them."""
    given = got.get("env") if isinstance(got.get("env"), dict) else {}
    return {**os.environ, **{k: str(v) for k, v in given.items() if isinstance(v, (str, int, float))}}


# ------------------------------------------------------------------ the model route


def is_on(value):
    return value not in (None, "", "0", "false")


def models(got):
    """{state, at, names, why}: what model requests go to, asked for its list of models, which costs nothing. `at`: its host.
    `state`: `answers`; `silent` (no connection, no answer, or a server's error); `refused` (not the credentials that the settings
    hold for it); `unasked`. `names`: what it lists, None where it gives no list. A sign-in of Claude Code's own is not used here:
    an answer that asks for one is an answer."""
    env = environment(got)
    for key, name in ELSEWHERE.items():
        if is_on(env.get(key)):
            return {"state": "unasked", "at": name, "names": None, "why": "%s is asked in another way" % name}
    base = (env.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com").strip().rstrip("/")
    parts = urllib.parse.urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return {"state": "silent", "at": "", "names": None, "why": "ANTHROPIC_BASE_URL is no web address"}
    head = {"anthropic-version": "2023-06-01", "user-agent": "sminos"}
    for line in (env.get("ANTHROPIC_CUSTOM_HEADERS") or "").splitlines():
        name, sep, value = line.partition(":")
        if sep and re.fullmatch(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+", name.strip()):
            head[name.strip().lower()] = value.strip()
    if env.get("ANTHROPIC_AUTH_TOKEN"):
        head["authorization"] = "Bearer " + env["ANTHROPIC_AUTH_TOKEN"].strip()
    if env.get("ANTHROPIC_API_KEY"):
        head["x-api-key"] = env["ANTHROPIC_API_KEY"].strip()
    if "@" in parts.netloc:   # urllib takes no name and password there
        base = parts._replace(netloc=parts.netloc.rpartition("@")[2]).geturl()
        named = urllib.parse.unquote(parts.netloc.rpartition("@")[0])
        head.setdefault("authorization", "Basic " + base64.b64encode(named.encode()).decode())
    said = {"at": parts.hostname, "names": None, "why": ""}
    for wait in ANSWERS_S:
        try:
            state, names, why = _asked(base + "/v1/models?limit=1000", head, env, wait)
        except ssl.SSLCertVerificationError as e:   # Python's list of authorities may not be the engine's
            return {**said, "state": "unasked", "why": "its certificate could not be checked from here (%s)" % e.verify_message}
        if state != "silent":
            break
        time.sleep(0.5)
    return {**said, "state": state, "names": names, "why": why}


def _asked(url, head, env, wait):
    host = urllib.parse.urlsplit(url).hostname
    proxies = {k: v for k in ("http", "https") if (v := env.get(k + "_proxy") or env.get(k.upper() + "_PROXY"))}
    if urllib.request.proxy_bypass_environment(host, {"no": env.get("no_proxy") or env.get("NO_PROXY") or ""}):
        proxies = {}
    trust = ssl.create_default_context()
    if env.get("NODE_EXTRA_CA_CERTS"):
        try:
            trust.load_verify_locations(env["NODE_EXTRA_CA_CERTS"])
        except (OSError, ssl.SSLError):
            pass
    ask = urllib.request.build_opener(urllib.request.ProxyHandler(proxies), urllib.request.HTTPSHandler(context=trust)).open
    try:
        with ask(urllib.request.Request(url, headers=head), timeout=wait) as r:
            text = r.read(4 << 20)
    except urllib.error.HTTPError as e:
        e.close()
        if e.code == 407 or e.code >= 500:
            return "silent", None, "it answered with error %d" % e.code
        has_key = "authorization" in head or "x-api-key" in head
        return ("refused" if e.code == 401 and has_key else "answers"), None, ""
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            raise e.reason from None
        return "silent", None, _why(e.reason)
    except (OSError, http.client.HTTPException, ValueError) as e:
        return "silent", None, _why(e)
    try:
        return "answers", [str(m["id"]) for m in json.loads(text)["data"]], ""
    except (ValueError, KeyError, TypeError):
        return "answers", None, ""


def _why(e):
    if isinstance(e, TimeoutError) or "timed out" in str(e):
        return "no answer in time"
    return " ".join(str(getattr(e, "strerror", None) or e or type(e).__name__).split())


# ------------------------------------------------------------------ the shell


def shell(got):
    """{runs, named}: the shell a session's commands run in here, "" for none, by the engine's own order (2.1.337); `named`: the one the
    settings ask for."""
    env = environment(got)
    try:
        login = env.get("SHELL") or pwd.getpwuid(os.getuid()).pw_shell
    except KeyError:
        login = ""
    named = env.get("CLAUDE_CODE_SHELL") or ""
    kinds = ("bash", "zsh") if os.path.basename(login) == "bash" else ("zsh", "bash")
    tries = [s for s in (named, login) if "bash" in s or "zsh" in s] + [kinds[0]]
    tries += ["%s/%s" % (d, k) for k in kinds for d in ("/bin", "/usr/bin", "/usr/local/bin", "/opt/homebrew/bin")] + [kinds[1]]
    return {"named": named, "runs": next((at for s in tries if (at := shutil.which(s, path=env.get("PATH")))), "")}


# ------------------------------------------------------------------ Linux: what outlives a login


def ends_with_login(proc="/proc", kept="/var/lib/systemd/linger"):
    """Whether the sminos daemon here, a unit of the user's on Linux, stops with the user's last login. None: there is none, or it runs
    otherwise. What cannot be read raises: it is no word that all is well."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        with open(os.path.join(sminos.root(), "daemon", "run.lock")) as f:
            pid = re.match(r"pid (\d+)", f.read(100)).group(1)
        with open(os.path.join(proc, pid, "cgroup")) as f:
            groups = f.read()
    except (FileNotFoundError, ProcessLookupError, AttributeError):
        return None
    if "/user@%d.service/" % os.getuid() not in groups:
        return None
    return not os.path.exists(os.path.join(kept, pwd.getpwuid(os.getuid()).pw_name))


# ------------------------------------------------------------------ a repository's own environment


def needs_set_up(folder):
    return os.path.isfile(os.path.join(folder, "devenv", "setup.sh"))


def set_up(folders):
    """{folder: whether `devenv up` has run its setup here} (the devcloud plugin's devenv leaves that stamp)."""
    return {f: os.path.exists(os.path.join(f, ".devbox", ".install-stamp")) for f in folders}
