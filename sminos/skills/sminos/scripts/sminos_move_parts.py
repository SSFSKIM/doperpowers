#!/usr/bin/env python3
"""sminos_move_parts — the parts of a session's move as the worker calls them
(sminos_move_worker; contracts X2 to X4 of
docs/doperpowers/specs/2026-12-26-session-move-design.md), and where each is
bound to the module that does it:

    rest   sminos_move_rest    the session at work brought to rest and stopped
    gate   sminos_move_gate    the session started again, held until the decision
    cargo  sminos_move_cargo   its files and worktrees
    home   sminos_home         what sminos keeps of it, and where it lives
    check  sminos_move_check   whether it can move
    engine (here)              its process: what runs, its start, its end
    tell, account  sminos_move  the asker told; what did not come, for the session to read

A part's function not named here passes as it is; the ones written out turn a
part's answer into what the worker rests on. A part this sminos does not have
is `Missing`: a refusal to the worker, and "cannot move sessions yet" to the
check. Everything of the engine's runs inside the session's own move
(sminos_home.at_work), which its marker keeps every other caller out of.
Tests put a module of their own in this one's place (SMINOS_MOVE_PARTS).
"""
import contextlib
import importlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos_move_journal as J  # noqa: E402
from sminos_move_journal import Refused  # noqa: E402

END_WAIT = 30.0          # an engine told to stop, before its process is ended


class Missing(Refused, NotImplementedError):
    """A part this sminos does not have."""


def _module(name):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as e:
        if e.name != name:
            raise
        raise Missing(name)


def _S():
    return _module("sminos")


class _Part(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        fn = getattr(_module(cls.module), name, None)
        if fn is None:
            raise Missing("%s.%s" % (cls.module, name))
        return fn


# ------------------------------------------------------------ A: at rest, and stopped


def options_of(who, flags):
    """The model, effort and permission mode in effect: what the bridge says of the session, and for an effort nobody
    chose in it, the one it was launched with."""
    override = who.get("override") or {}
    flags = [f for f in flags or () if isinstance(f, str)]
    got = {"model": who.get("model"), "permission_mode": who.get("permissionMode"),
           "effort": who.get("effort") or override.get("effort") or flag_of(flags, "--effort")}
    return {k: v for k, v in got.items() if isinstance(v, str) and v}


class rest(metaclass=_Part):
    module = "sminos_move_rest"

    @staticmethod
    def facts(session):
        got = _module("sminos_move_rest").facts(session)
        got["options"] = options_of(got.get("who") or {}, (got.get("job") or {}).get("flags"))
        return got

    @staticmethod
    def options(session):
        got = rest.facts(session)
        if not got["can_rest"]:
            raise Refused(got["why"] or "the session cannot be brought to rest")
        return got["options"]

    @staticmethod
    def longest(session):
        """How long the oldest call under way has run, in seconds."""
        loops = ((_module("sminos_move_rest").facts(session).get("who") or {}).get("loops")) or []
        since = [c["since"] for lo in loops for c in lo.get("calls") or () if c.get("begun") and c.get("since")]
        return time.time() - min(since) / 1000.0 if since else 0.0

    @staticmethod
    def hold(session, op, to, limit_s, ttl_s):
        return _module("sminos_move_rest").hold(session, op, to, limit_s=limit_s, lease_s=ttl_s)

    @staticmethod
    def stop(session, op):
        with engine.at_work(session):
            got = _module("sminos_move_rest").stop(session, op)
        main = next(x for x in got["rest"]["loops"] if x["id"] == "main")
        return {**got, "last": main.get("disk_row") or main.get("last_row")}

    @staticmethod
    def thaw(session, op):
        with engine.at_work(session):
            return _module("sminos_move_rest").thaw(session, op)["process"]


# ------------------------------------------------------------ the gate


class gate(metaclass=_Part):
    module = "sminos_move_gate"

    @staticmethod
    def write(session, op, plan):
        reach = plan.get("reach") or (["/bin/bash", "-c"] if plan.get("undone") else None)
        return _module("sminos_move_gate").write(session, op, {**plan, "undone": bool(plan.get("undone")), "reach": reach})

    @staticmethod
    def age(session):
        return _module("sminos_move_gate").age_transcripts(_S().transcript_now(session))

    @staticmethod
    def proof(session, op):
        """{holds, session, last, options}; {open: true} once this move's gate was opened; {why} while it says neither."""
        g = _module("sminos_move_gate")
        try:
            got = g.proof(session, op)
        except Exception as e:  # noqa: BLE001 — a bridge that is not up yet is no error here: asked again
            state = {}
            with contextlib.suppress(Exception):
                state = g.revival(session, op)
            return {"open": True} if state.get("open") and state.get("running") else {"holds": False, "why": str(e)}
        row = _S().sibling_module("sminos_wake").row_of(session) or {}
        last = J.get(os.path.join(g.folder(session), "last.json")) or {}
        return {"holds": True, "session": got["who"].get("session"), "last": last.get("main"),
                "options": options_of(got["who"], row.get("respawnFlags")), "process": got.get("process")}


# ------------------------------------------------------------ files


class cargo(metaclass=_Part):
    module = "sminos_move_cargo"

    @staticmethod
    def copy(session, op, link, cancelled):
        got = _module("sminos_move_cargo").copy(session, op, link, cancelled=cancelled)
        return {**got, "bytes": got.get("sent") or 0}

    @staticmethod
    def fence(session, op):
        """The conversation and the job record set aside; where they lie, for who compares what was read (home.export)."""
        moved = _module("sminos_move_cargo").fence(session, op)["moved"]
        src, main = next((m for m in moved if os.path.basename(m[0]) == session + ".jsonl"), (None, None))
        agents = os.path.join(os.path.dirname(src or ""), session, "subagents")
        return {"main": main, "agents": agents if src and os.path.isdir(agents) else None}

    @staticmethod
    def fresh(session, op):
        """The conversation (and at B the job record) as it was at the stop, whatever a start that failed made of it."""
        if J.read(op)["side"] == J.DESTINATION:
            return _module("sminos_move_cargo").fresh(op)
        path, kept = _S().transcript_now(session), J.files(op, "main.jsonl")
        if not path:
            raise Refused("the conversation is not back in its place")
        if not os.path.exists(kept):
            _clone(path, kept)
        else:
            _clone(kept, path)

    @staticmethod
    def verify(op):
        got = _module("sminos_move_cargo").verify(op)
        return {"equal": bool(got["equal"]), "differs": ["%s %s" % tuple(d) for d in (got.get("differences") or [])[:20]]}

    @staticmethod
    def changed_since(op):
        return [c["path"] for c in _module("sminos_move_cargo").changed_since(op)]

    @staticmethod
    def take_back(op):
        c = _module("sminos_move_cargo")
        c.take_back(op)
        c.clean(op)

    @staticmethod
    def far(argv):
        sys.exit(_module("sminos_move_cargo").main(argv))


def _clone(src, dst):
    """A copy that shares its blocks where the disk can (a transcript is up to hundreds of megabytes)."""
    tmp = dst + ".tmp-%d" % os.getpid()
    if sys.platform != "darwin" or subprocess.run(["/bin/cp", "-c", "-p", src, tmp], stderr=subprocess.DEVNULL).returncode:
        shutil.copy2(src, tmp)
    os.replace(tmp, dst)


class home(metaclass=_Part):
    module = "sminos_home"


class check(metaclass=_Part):
    module = "sminos_move_check"


def tell(rec, kind, text):
    return _module("sminos_move").tell(rec, kind, text)


def account(rec):
    return _module("sminos_move").account(rec)


# ------------------------------------------------------------ the engine


def flag_of(flags, name):
    """The value a launch flag has among argv tokens, "" for none."""
    return _S().sibling_module("sminos_wake").option(flags, name)


def with_flag(flags, name, value):
    """`flags` with `name` at `value` once, in place of every form it had."""
    out, skip = [], False
    for i, tok in enumerate(flags):
        if skip:
            skip = False
        elif tok == name:
            skip = i + 1 < len(flags) and not flags[i + 1].startswith("-")
        elif not tok.startswith(name + "="):
            out.append(tok)
    return out + [name, value]


class engine:
    @staticmethod
    @contextlib.contextmanager
    def at_work(session):
        with _module("sminos_home").at_work(session):
            yield

    @staticmethod
    def running(session):
        """The process that has the session, {pid, start}, or None."""
        rec = _S().running_now(session)
        return {"pid": rec.get("pid"), "start": rec.get("procStart") or rec.get("startedAt")} if rec else None

    @staticmethod
    def _row(session):
        row = _S().sibling_module("sminos_wake").row_of(session)
        if not isinstance(row, dict):
            raise Refused("the engine keeps no readable record of this session's launch")
        return row

    @staticmethod
    def launch(session):
        """How the engine starts it again: the folder, and the settings file its flags name."""
        row = engine._row(session)
        return {"cwd": row.get("cwd") or "", "settings": flag_of(row.get("respawnFlags") or [], "--settings")}

    @staticmethod
    def options(session, options):
        """The options in effect at the stop stated in the record the engine starts it from: what a machine's own
        defaults would fill in differs from one to the next."""
        if not options:
            return
        row = engine._row(session)
        flags = list(row.get("respawnFlags") or [])
        for name, key in (("--model", "model"), ("--effort", "effort"), ("--permission-mode", "permission_mode")):
            if options.get(key):
                flags = with_flag(flags, name, options[key])
        if flags != row.get("respawnFlags"):
            _S().write_json(os.path.join(_S().session_config_dir(session), "jobs", session[:8], "state.json"),
                            {**row, "respawnFlags": flags}, durable=True)

    @staticmethod
    def hold_wake(thread, session):
        """The thread's wake lock, which keeps sminos's own wakes and idle-restart off it. Its `release()` ends it."""
        with engine.at_work(session):
            hold, why = _S().launch_hold(thread)
        if hold is None:
            raise Refused("something else is starting the session (%s)" % why)
        return hold

    @staticmethod
    def start(session, cwd, settings):
        """The engine started with the session's id and nothing else: with any option beside it, or while a process has
        the session, it starts a copy under a new id, which is stopped."""
        s = _S()
        with engine.at_work(session):
            short, banner = s.run_claude_bg(["--bg", "--resume", session], cwd, settings)
            if isinstance(banner, s.NoLaunchDir):
                raise Refused("its folder %s is not there" % (cwd or "(unknown)"))
            if not short and engine.running(session) is None:
                raise Refused("the engine did not start it: %s" % (s.engine_said(banner) or "no reason given"))
            if short and (s.copy_note(banner, session, short) is not None or s._wake_wait(session, short) == "copy"):
                s.claude_stop(short)   # stopped, never removed: `claude rm` removes a worktree with its job
                return {"session": "", "short": short}
            if engine.running(session) is None:
                raise Refused("the engine's process of it ended before it came up")
        return {"session": session, "short": short}

    @staticmethod
    def end(session):
        """The session's process here ended: one this move started, which holds no work."""
        s = _S()
        rec = s.running_now(session)
        if rec is None:
            return
        with engine.at_work(session):
            s.claude_stop(str(rec.get("jobId") or session[:8]))
        until = time.monotonic() + END_WAIT
        while s.running_now(session) is not None:
            if time.monotonic() > until:
                if not s.same_process(rec, fresh=True):
                    return
                with contextlib.suppress(ProcessLookupError):
                    os.kill(int(rec["pid"]), signal.SIGKILL)
                time.sleep(1)
                if s.running_now(session) is not None:
                    raise Refused("the session's process here does not end")
                return
            time.sleep(0.2)


if __name__ == "__main__":
    print(json.dumps({p.__name__: p.module for p in (rest, gate, cargo, home, check)}))
