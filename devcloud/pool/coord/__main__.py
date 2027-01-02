"""Run, install, or administer this coordinator. The administrative commands use its record directly."""

import argparse
import fcntl
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing

from .. import wire
from .clouds import Clouds
from .server import Server
from .store import Store

TIDY_S = 600


def admin(argv):
    parser = argparse.ArgumentParser(prog="pool.coord admin")
    parser.add_argument("--dir", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    token = commands.add_parser("token")
    token.add_argument("role", choices=["client", "runner"])
    token.add_argument("name")
    commands.add_parser("lost").add_argument("machine")
    commands.add_parser("recover")
    a = parser.parse_args(argv)
    with closing(Store(a.dir)) as store:
        if a.command == "token":
            print(store.token(a.role, a.name))
        elif a.command == "lost":
            store.lost(a.machine, plan=False)
        else:
            store.recover()


def serve(path, address):
    with open(path / "service.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for left in path.glob("tmp*"):       # copies that an earlier life was making
            shutil.rmtree(left, ignore_errors=True)
        for left in path.glob("kept/*/*.part"):      # and outputs that were on their way to it
            left.unlink()
        for left in path.glob("repos/*.git/objects/pack/*tmp*"):     # packs that a git of it was writing
            left.unlink()
        with closing(Store(path)) as store:
            host = f"[{address[0]}]" if ":" in address[0] else address[0]
            store.url = f"http://{host}:{address[1]}"
            if (path / "cache.json").exists():      # its program was installed beside this one
                wire.write_durably(path / "cache.key", store.cache_key())
                store.cache = f"http://{host}:{address[1] + 1}"
            clouds = Clouds(store)
            with Server(address, store, clouds) as server:
                threading.Thread(target=clouds.run, daemon=True).start()
                threading.Thread(target=tidying, args=(store,), daemon=True).start()
                answer(path, server)


def tidying(store):
    while True:
        time.sleep(TIDY_S)
        try:
            store.tidy_sources()
        except Exception as error:      # the disk can wait for the next time, and jobs can't for this thread
            print(f"tidying: {error}", file=sys.stderr, flush=True)


def answer(path, server):
    if "POOL_SERVICE" not in os.environ:
        return server.serve_forever()
    # No process-name lookup or stale pid file. The installer replaces this instance's mark.
    mark = os.environ["POOL_SERVICE"]
    wire.write_durably(path / "ready", mark)
    server.timeout = .5
    while (path / "instance").read_text() == mark:
        server.handle_request()
        server.service_actions()


def unit_word(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def install(path, listen, cache=None):
    app = pathlib.Path.cwd()
    args = [sys.executable, "-m", "pool.coord", "--dir", str(path), "--listen", listen]
    if any("\n" in word or "\r" in word for word in [*args, str(app)]):
        raise ValueError("invalid service path or address")
    host, _, port = listen.rpartition(":")
    config = path / "cache.json"
    if cache:
        wire.write_durably(config, dict(gb=cache, listen=f"{host}:{int(port) + 1}"))
    elif cache == 0:
        config.unlink(missing_ok=True)
    if shutil.which("systemctl") and subprocess.run(
            ["systemctl", "--user", "show-environment"], capture_output=True).returncode == 0:
        # Hundreds of threads that wait, each with some of the memory it once used: malloc's many heaps came to 1.3 GB in two hours, most of
        # it swapped out, and answers that needed it back took longer than those who asked would wait.
        heaps = "Environment=MALLOC_ARENA_MAX=2\n"
        units = {# A git that took too much memory ends alone.
            "devcloud-coord.service": ("devcloud pool coordinator", args, heaps + "OOMPolicy=continue\n")}
        if config.exists():
            units["devcloud-cache.service"] = ("devcloud pool: what its machines compiled", [sys.executable, "-m", "pool.coord.cache", "--dir", str(path)],
                                               heaps + "Nice=5\nMemoryMax=700M\n")
        subprocess.run(["loginctl", "enable-linger"], check=True)
        for name, (what, argv, more) in units.items():
            unit = pathlib.Path.home() / ".config/systemd/user" / name
            unit.parent.mkdir(parents=True, exist_ok=True)
            wire.write_durably(unit, f"[Unit]\nDescription={what}\n"
                               f"[Service]\nWorkingDirectory={str(app).replace('%', '%%')}\n"
                               f"ExecStart={' '.join(map(unit_word, argv))}\nRestart=always\nRestartSec=3\n{more}"
                               "[Install]\nWantedBy=default.target\n")
        for command in (["daemon-reload"], ["enable", *units], ["restart", *units]):
            subprocess.run(["systemctl", "--user", *command], check=True)
        if cache == 0:
            subprocess.run(["systemctl", "--user", "disable", "--now", "devcloud-cache.service"], capture_output=True)
        return
    if config.exists():
        raise ValueError("the store of compiled files needs systemd: install without --cache, or with --cache 0")
    mark = wire.token()
    wire.write_durably(path / "instance", mark)
    deadline = time.monotonic() + 10
    with open(path / "service.lock", "a") as lock:
        while time.monotonic() < deadline:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(.1)
        else:
            raise ValueError("the old coordinator is still running")
    with open(path / "service.log", "ab") as log:
        child = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                                 env=dict(os.environ, POOL_SERVICE=mark))
    ready = path / "ready"
    while child.poll() is None and time.monotonic() < deadline:
        if ready.exists() and ready.read_text() == mark:
            return
        time.sleep(.1)
    raise ValueError(f"the coordinator did not start; see {path / 'service.log'}")


def main(argv):
    if argv[:1] == ["admin"]:
        return admin(argv[1:])
    parser = argparse.ArgumentParser(prog="pool.coord")
    parser.add_argument("install", nargs="?", choices=["install"])
    parser.add_argument("--dir", type=pathlib.Path, required=True)
    parser.add_argument("--listen", required=True)
    parser.add_argument("--cache", type=float)
    a = parser.parse_args(argv)
    host, port = a.listen.rsplit(":", 1)
    address = host.strip("[]"), int(port)
    path = a.dir.resolve()
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if a.install:
        install(path, a.listen, a.cache)
    else:
        serve(path, address)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, wire.WireError, sqlite3.Error, subprocess.SubprocessError) as e:
        sys.exit(f"pool.coord: {e}")
