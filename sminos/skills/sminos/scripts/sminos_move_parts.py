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
FLAGS = (("--model", "model"), ("--effort", "effort"), ("--permission-mode", "permission_mode"))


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


NO_MODE = ("Which permission mode the session is in could not be told: neither its bridge nor its launch names one. Switch its "
           "mode once, or send it a message, then try again.")


class rest(metaclass=_Part):
    module = "sminos_move_rest"

    @staticmethod
    def facts(session):
        got = _module("sminos_move_rest").facts(session)
        flags = (got.get("job") or {}).get("flags") or []
        got["options"] = options_of(got.get("who") or {}, flags)
        # The bridge hears of a mode with the first prompt or switch: where it has heard of none, the launch's still holds.
        mode = got["options"].get("permission_mode") or flag_of([f for f in flags if isinstance(f, str)], "--permission-mode")
        if mode:
            got["options"]["permission_mode"] = mode
        if not got["can_rest"]:
            why = got["why"] or "the session cannot be brought to rest"
            got["refusals"] = [{"code": "rest", "text": why[:1].upper() + why[1:] + "."}]
        elif not mode:
            got["refusals"] = [{"code": "mode", "text": NO_MODE}]
        return got

    @staticmethod
    def options(session):
        got = rest.facts(session)
        for r in got.get("refusals") or ():
            raise Refused(r["text"][:1].lower() + r["text"][1:].rstrip("."))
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
    def noted(session, op):
        """Whether a stop was begun, by the part's own note of it; Refused where one is there that does not read."""
        return bool(_module("sminos_move_rest")._note(session, op))

    @staticmethod
    def thaw(session, op):
        with engine.at_work(session):
            return _module("sminos_move_rest").thaw(session, op)["process"]


# ------------------------------------------------------------ the gate


class gate(metaclass=_Part):
    module = "sminos_move_gate"

    @staticmethod
    def write(session, op, plan):
        plan = {**plan, "rest": gate._not_sminos(session, op, plan["rest"]), "main": [*(plan.get("main") or ()), *gate._unanswered(session)]}
        reach = plan.get("reach") or (["/bin/bash", "-c"] if plan.get("undone") else None)
        return _module("sminos_move_gate").write(session, op, {**plan, "undone": bool(plan.get("undone")), "reach": reach})

    @staticmethod
    def _unanswered(session):
        """What main is told where the last thing in its conversation is a message it had only begun to read: the engine,
        loading that, answers it in the model's name ("No response requested."), and "go on" alone would let it lie."""
        A, _response = _module("sminos_subagents"), _module("sminos_move_gate")._response
        mm = A._open_map(_S().transcript_now(session) or "")
        if mm is None:
            return []
        with contextlib.closing(mm):
            for row, _ in A._rows_back(mm):
                if _response(row):
                    return []
                said = (A._message(row) or {}).get("content") if row.get("type") == "user" and not row.get("isMeta") else None
                if isinstance(said, list):
                    if any(b.get("type") == "tool_result" for b in said if isinstance(b, dict)):
                        return []
                    said = " ".join(b.get("text") or "" for b in said if isinstance(b, dict))
                if said:
                    return ["The last message above (\u201c%s\u201d) came as the session was being moved, and you have not acted "
                            "on it yet: a \u201cNo response requested.\u201d under it is the engine's word, not yours. Do so now."
                            % (" ".join(said.split())[:120])]
        return []

    @staticmethod
    def _not_sminos(session, op, rest):
        """`rest` without the messages of sminos's that reached the engine and that sminos hands over again, since no
        conversation holds them: they would be read twice. Which those are its delivery records say, by the event's name
        and the loop it was for (main also holds what a subagent could not be given); a text that only begins like one of
        them, as a report that quotes one does, is given."""
        name, again = _module("sminos_landing").frame_name, {}
        for o in home.owed_again(session, op):
            for loop in {o.get("agent") or "main", "main"}:
                again.setdefault(loop, set()).add(o["name"])

        def left(items, loop):
            return [i for i in items or () if name(i.get("text") or "") not in again.get(i.get(loop) or "main", ())]
        return {**rest, "caught": left(rest.get("caught"), "to"), "unread": left(rest.get("unread"), "loop"),
                "loops": [{**x, "unread": [i for i in x.get("unread") or () if name(i.get("text") or "") not in again.get(x["id"], ())]}
                          for x in rest["loops"]]}

    @staticmethod
    def prove(cwd, options):
        flags = [x for name, key in FLAGS if (options or {}).get(key) for x in (name, options[key])]
        return _module("sminos_move_gate").prove(cwd, flags)

    @staticmethod
    def age(session):
        return _module("sminos_move_gate").age_transcripts(_S().transcript_now(session))

    @staticmethod
    def proof(session, op):
        """The word of the process that runs now: {holds, session, last, options}; {open: true} once it goes on behind this
        move's gate; {holds: false, why} otherwise, `silent` where it gave no word at all."""
        g = _module("sminos_move_gate")
        try:
            who = _module("sminos_move_rest").ask(session, "move-who", {})
        except Exception as e:  # noqa: BLE001 — a bridge that is not up yet is no error here: asked again
            return {"holds": False, "silent": True, "why": str(e)}
        view = who.get("gate") or {}
        if view.get("kind") == "unread":
            return {"holds": False, "silent": True, "why": "the session has not read its gate yet"}
        if who.get("session") == session and view.get("kind") == "gated" and view.get("op") == op and \
                view.get("phase") in ("reviving", "live"):
            return {"open": True}
        try:
            got = g.proof(session, op, who)
        except Exception as e:  # noqa: BLE001
            return {"holds": False, "why": str(e)}
        row = _S().sibling_module("sminos_wake").row_of(session) or {}
        last = J.get(os.path.join(g.folder(session), "last.json")) or {}
        return {"holds": True, "session": got["who"].get("session"), "last": last.get("main"),
                "options": options_of(got["who"], row.get("respawnFlags")), "process": got.get("process")}


# ------------------------------------------------------------ files


class cargo(metaclass=_Part):
    module = "sminos_move_cargo"

    @staticmethod
    def plan(session, link, options=None):
        """The check's part of the cargo, its refusals and what it leaves as finished sentences."""
        got = _module("sminos_move_cargo").plan(session, link, options=options)

        def where(x):
            return ("%s %s" % (x.get("path") or "The other machine's disk", x["why"])).strip()
        refusals = [{"code": "cargo", "text": where(r) + (": `%s` mends it." % r["fix"] if r.get("fix") else ".")}
                    for r in got["refused"]]
        left = [{**x, "text": where(x)} for x in got["left"]]
        differs = []
        for c in got.get("checkouts") or ():
            here, there = c.get("here") or {}, c.get("there") or {}
            if here.get("commit") and here.get("commit") != there.get("commit"):
                differs.append("The checkout %s, which other sessions use too, did not come: it is at %s here and was at %s "
                               "there." % (c["path"], str(there.get("commit") or "no commit")[:9], here["commit"][:9]))
            if here.get("changed") or here.get("untracked"):
                differs.append("%d changed and %d untracked files of the checkout %s stayed on the old machine."
                               % (here.get("changed") or 0, here.get("untracked") or 0, c["path"]))
        items = [{**i, "what": "%s%s" % (KINDS.get(i["kind"], i["kind"]), " " + i["path"] if i["kind"] in SHOWN else "")}
                 for i in got["items"]]
        large = [f for i in got["items"] for f in i.get("large") or ()]
        return {**got, "items": items, "refusals": refusals, "left": left, "differs": differs,
                "large": sorted(large, key=lambda f: -f[1]), "warnings": [{"code": "cargo", "text": n[0].upper() + n[1:] + "."} for n in got.get("notes") or ()]}

    @staticmethod
    def copy(session, op, link, cancelled, folders, progress=None):
        got = _module("sminos_move_cargo").copy(session, op, link, options=folders, cancelled=cancelled, progress=progress)
        return {**got, "bytes": got.get("sent") or 0}

    @staticmethod
    def final(session, op, link, cancelled, leave=(), progress=None):
        return _module("sminos_move_cargo").final(session, op, link, cancelled=cancelled, leave=leave, progress=progress)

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
    def verify(op, again=False):
        """`again`: an engine has run here on it since, which writes in the session's own folders as it comes up: only
        what lies in its worktrees and the folders it worked in is asked about."""
        got = _module("sminos_move_cargo").verify(op)
        wrong = got["outside" if again else "differences"]
        return {"equal": not wrong, "differs": ["%s %s" % tuple(d) for d in wrong[:20]],
                "kept": ["%s %s" % tuple(n) for n in got.get("notes") or () if " kept at " in n[1]]}

    @staticmethod
    def changed_since(op):
        """What was written here after the last pass read it: of the cargo, and of the checkout the session works in where
        that is shared and stayed (by git's word on what is not as committed, and the time)."""
        c = _module("sminos_move_cargo")
        out = [x["path"] for x in c.changed_since(op)]
        source, last = c.departed(op)
        top = _git((J.read(op).get("launch") or {}).get("cwd") or "/", "rev-parse", "--show-toplevel").strip()
        top = top and _module("sminos_move_wire").real(top)
        if top and not any(top == u["path"] or top.startswith(u["path"] + "/") for u in source.kept["units"].values()):
            changed = _git(top, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", unknown=None)
            if changed is None:
                out.append("%s (what changed in it could not be told: git gave no answer)" % top)
            for rel in (changed or "").split("\0"):
                path = os.path.join(top, rel[3:])
                with contextlib.suppress(OSError):
                    if rel and os.lstat(path).st_mtime > last["when"] and path not in out:
                        out.append(path)
        return out

    @staticmethod
    def take_back(op):
        """What the move put down here taken back; a sentence on what had been made or changed there meanwhile, "" for nothing."""
        c = _module("sminos_move_cargo")
        got = c.take_back(op)
        c.clean(op)
        aside = got.get("aside") or ()
        return "made or changed here meanwhile, and kept: %s%s" % (
            "; ".join("%s at %s" % tuple(x) for x in aside[:3]), " and %d more there" % (len(aside) - 3) if len(aside) > 3 else "") if aside else ""

    @staticmethod
    def far(argv):
        sys.exit(_module("sminos_move_cargo").main(argv))


KINDS = {"transcript": "the conversation", "record": "its job record", "folder": "its agents' conversations and results",
         "job": "its working folder", "tmp": "its output files", "worktree": "worktree", "gitdir": "a worktree's own git folder",
         "outside": "folder", "tasks": "its tasks", "history": "its file history", "images": "its images", "pastes": "its pasted texts",
         "env": "its shell environment", "plans": "its plans", "linked": "agents' conversations of an older session it goes on from",
         "alias": "the names its agents go by", "launch": "a file its launch names", "rerere": "a clone's kept conflict answers"}
SHOWN = ("worktree", "outside", "launch")


def _git(cwd, *args, unknown=""):
    """What git says there, `unknown` where it is asked in vain."""
    p = subprocess.run(["git", "-C", cwd, "--no-optional-locks", *args], capture_output=True, stdin=subprocess.DEVNULL)
    return p.stdout.decode("utf-8", "surrogateescape") if p.returncode == 0 else unknown


def _clone(src, dst):
    """A copy that shares its blocks where the disk can (a transcript is up to hundreds of megabytes)."""
    tmp = dst + ".tmp-%d" % os.getpid()
    if sys.platform != "darwin" or subprocess.run(["/bin/cp", "-c", "-p", src, tmp], stderr=subprocess.DEVNULL).returncode:
        shutil.copy2(src, tmp)
    os.replace(tmp, dst)


class home(metaclass=_Part):
    module = "sminos_home"

    @staticmethod
    def check(session, to, op=None):
        """The check's part of it. `op`: asked again by this move, whose own mark is on the session by then."""
        got = _module("sminos_home").check(session, {"machine": to}, op=op)
        return {**home._said(got), "facts": got.get("facts") or {}}

    @staticmethod
    def check_there(facts):
        return home._said(_module("sminos_home").check_there(facts))

    @staticmethod
    def _said(got):
        return {key: [{"code": "home", "text": t[:1].upper() + t[1:].rstrip(".") + "."} for t in got.get(said) or ()]
                for key, said in (("refusals", "refuse"), ("warnings", "warn"))}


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
        """The process that has the session, or None: {pid, start: what names it beside its pid (rest.started, which holds the boot
        where a start is counted from it), "" where the engine's record and the process could not be matched, at: when it began, short: its
        job's id where it is a background job, run: the supervisor's mark of the launch it came from, "" where that is
        not known}. The supervisor's own second start of a job that died keeps the mark, and any other start has a new one
        (measured on 2.1.358: roster.json's `dispatch.nonce`)."""
        s = _S()
        rec = s.running_now(session)
        # Named before it is matched: a pid that changes hands in between has a name then that nothing answers to.
        name = _module("sminos_move_rest").started(rec.get("pid")) if rec else ""
        match = s.record_match(rec, fresh=True) if rec else False
        if match is False:
            return None
        short, run = str(rec.get("jobId") or session[:8]) if rec.get("kind") == "bg" else "", ""
        if short:
            with contextlib.suppress(OSError, ValueError, AttributeError):
                worker = (s.json_at(os.path.join(s.session_config_dir(session), "daemon", "roster.json")).get("workers") or {}).get(short) or {}
                run = str((worker.get("dispatch") or {}).get("nonce") or "") if worker.get("sessionId") == session else ""
        return {"pid": rec.get("pid"), "start": name if match else "", "at": (rec.get("startedAt") or 0) / 1000.0,
                "short": short, "run": run}

    @staticmethod
    def starting(session):
        """Whether a launcher of the session still runs: one outlives the worker that called it. Refused where the
        machine's processes could not be listed."""
        p = subprocess.run(["ps", "-axww", "-o", "command="], capture_output=True, text=True, errors="replace")
        if p.returncode or not p.stdout.strip():
            raise Refused("the processes of this machine could not be listed")
        return any("--bg --resume " + session in line for line in p.stdout.splitlines())

    @staticmethod
    def absent(session):
        """Whether it is established now that no process has the session (sminos.absent_now, E2)."""
        return _S().absent_now(session)

    @staticmethod
    def _row(session):
        row = _S().sibling_module("sminos_wake").row_of(session)
        if not isinstance(row, dict):
            raise Refused("the engine keeps no readable record of this session's launch")
        return row

    @staticmethod
    def flags(session):
        """The options as the engine's record of the job has them: it writes a switch of the mode there as it is made, also
        one made at the terminal of a session that stands still (measured on 2.1.327 and since)."""
        flags = [f for f in engine._row(session).get("respawnFlags") or [] if isinstance(f, str)]
        return {key: flag_of(flags, name) for name, key in FLAGS}

    @staticmethod
    def launch(session):
        """How the engine starts it again: the folder, the settings file its flags name, and the wakeup it is waiting for,
        whose file `claude stop` deletes."""
        row, wakeup = engine._row(session), None
        try:
            with open(engine._job(session, ".pending-wakeup"), encoding="utf-8") as f:
                wakeup = f.read()
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            raise Refused("the wakeup the session waits for could not be read (%s)" % e)
        return {"cwd": row.get("cwd") or "", "settings": flag_of(row.get("respawnFlags") or [], "--settings"),
                "wakeup": wakeup}

    @staticmethod
    def _job(session, name):
        return os.path.join(_S().session_config_dir(session), "jobs", session[:8], name)

    @staticmethod
    def prepare(session, options, wakeup):
        """The options in effect at the stop stated in the record the engine starts it from, since what a machine's own
        defaults would fill in differs from one to the next; and its pending wakeup back in its place."""
        if wakeup:
            with open(engine._job(session, ".pending-wakeup"), "w", encoding="utf-8") as f:
                f.write(wakeup)
        if not options:
            return
        row = engine._row(session)
        flags = list(row.get("respawnFlags") or [])
        for name, key in FLAGS:
            if options.get(key):
                flags = with_flag(flags, name, options[key])
        if flags != row.get("respawnFlags"):
            _S().write_json(engine._job(session, "state.json"), {**row, "respawnFlags": flags}, durable=True)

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
                g = _module("sminos_move_gate")
                question = g.asks(session)
                raise Refused(g.asked(question, cwd) if question else "the engine's process of it ended before it came up")
        return {"session": session, "short": short}

    @staticmethod
    def end(session, process):
        """`process` (running's word of one this move started, which holds no work) ended, and let go of by the engine's
        supervisor, which starts a copy under another id while it still counts it. Any other that has the session by now
        is left alone."""
        s, now = _S(), engine._still(session, process)
        if now is None:
            return
        engine._end(s, session, process)
        rest_, note = _module("sminos_move_rest"), {"short": now["short"] or session[:8], "config": s.session_config_dir(session)}
        until = time.monotonic() + 10
        while rest_._is_listed(note) and time.monotonic() < until:
            time.sleep(0.1)

    @staticmethod
    def _still(session, process):
        """running's word while that may be the process still: None once it is gone, or surely another has the session."""
        now = engine.running(session)
        return now if now and now["pid"] == process["pid"] and (not now["start"] or not process["start"] or now["start"] == process["start"]) else None

    @staticmethod
    def _end(s, session, process):
        with engine.at_work(session):
            s.claude_stop(process["short"] or session[:8])
        until = time.monotonic() + END_WAIT
        while engine._still(session, process) is not None:
            if time.monotonic() > until:
                _module("sminos_move_rest")._signal(process, signal.SIGKILL)   # only where it is surely that process
                time.sleep(1)
                if engine._still(session, process) is not None:
                    raise Refused("the session's process here does not end")
                return
            time.sleep(0.2)


if __name__ == "__main__":
    print(json.dumps({p.__name__: p.module for p in (rest, gate, cargo, home, check)}))
