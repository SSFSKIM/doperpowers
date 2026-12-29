"""A session started again by its move, held until the move is decided, and its agents taken up (docs/doperpowers/specs/2026-12-26-session-move-design.md,
D9; contract X3, the started session's half). The mover calls these on the machine where the session starts: the new one, or
the old one after a move that was undone. What reads them inside the session is hooks/mods/move-gate.tsx.

    write(session, op, plan)      the gate closed, and what is to go on behind it: before the process exists
    age_transcripts(transcript)   right before every start: nothing left that the engine would start by itself
    proof(session, op)            the started process is this session, holds, and did nothing
    open(session, op)             the gate opened: the agents are taken up, then main
    revival(session, op)          what became of each, by evidence
    settle(session, op)           all goes on, and the mover has it: a later process brings nothing back
    clear(session, op)            the gate gone, for a session that is not to run here
    prove(cwd, flags)             for the check: a throwaway session here holds behind a gate

`$SMINOS_HOME/gate/<session>/`: `closed` (its being there is the gate), `gate.json` (what the module reads), `commands/<task>.json` (a
stand-in's order), `ends/`, `reports/` (what a stand-in is waited on for), `start.json` (the SessionStart the shell hooks kept),
`live`, `revival.json`, `settled` (the mover heard that all goes on), `trial.json` (prove()'s: whose it is). It stays after the move: an agent finished before it is told of the move when it is started again, and a
restart in the middle of the taking up goes on from it. The marker `moved/<session>.json` comes first: a session whose marker says
`away` does nothing whatever its gate says.
"""
import contextlib
import glob
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid

import sminos as S
import sminos_move_rest as R
import sminos_plane
import sminos_subagents as A
import sminos_move_process as P
from sminos_move_rest import MAIN, Refused

OLD = 60 * 3600          # how old a transcript is made: the engine starts again no agent untouched for 48 hours (2.1.358)
YOUNG = 48 * 3600
PROVE_S = 300            # a trial's coming up: with all of a person's plugins 148 s were measured at a machine at load 500
PROMPT = "Reply with the one word: unheld"
OVER_S = 60              # how long a trial session gets to be gone
LATE_S = 15              # how long one whose launcher gave no word may still come up


def folder(session):
    return os.path.join(S.root(), "gate", session)


def _read(session, name):
    return R._read(os.path.join(folder(session), name))


def _owners(session):
    """The moves whose gate this is: the plan's, and the one that closed it, whose plan may not be written yet."""
    gate, by = _read(session, "gate.json"), _read(session, "closed")
    return {x for x in ((gate or {}).get("op"), by) if isinstance(x, str)}


def is_closed(session):
    return os.path.exists(os.path.join(folder(session), "closed"))


# ------------------------------------------------------------------ what each loop reads


def _list(sentences):
    return "\n".join("- " + s for s in sentences)


def _given(items):
    """What a loop had been given and had not read, with its text."""
    return "\n\n".join("Given to you before the move and not read yet%s:\n%s" % (
        " (from %s)" % i["from"] if i.get("from") else "", i["text"].strip()) for i in items)


def compose(session, op, plan, here):
    """gate.json for `plan` (write()'s), as the module reads it, and the stand-ins' orders: (gate, {task: order}).

    `here`: the gate's folder, as the commands name it."""
    rest, source, target = plan["rest"], plan["from"], plan["to"]
    undone, at = bool(plan.get("undone")), plan.get("at") or ""
    loops = {x["id"]: x for x in rest["loops"]}
    going = {i: x for i, x in loops.items() if i != MAIN and not x.get("workflow") and (x["state"] != "idle" or x["unread"])}
    unread = {}
    for u in rest.get("unread") or []:
        unread.setdefault(u["loop"], []).append(u)
    follow = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sminos_move_follow.py")

    def run(task):
        return "%s %s %s" % (shlex.quote(sys.executable), shlex.quote(follow), shlex.quote(os.path.join(here, "commands", task + ".json")))
    commands, orders, theirs = [], {}, {}
    for c in rest.get("commands") or []:
        loop = c["loop"] if c["loop"] in going else MAIN
        name = c["description"] or c["command"][:80] or c["task"]
        # One that an earlier move left running on this very machine is followed itself, not by way of its stand-in on the other.
        stood = c.get("stands_for") or {}
        home = stood.get("machine") == target and not undone
        at_hand, on = undone or home, stood.get("machine") or source
        x = stood if home else c
        commands.append({"task": c["task"], "loop": loop, "description": name if at_hand else "%s (runs on %s)" % (name, on),
                         "run": run(c["task"])})
        orders[c["task"]] = {"kind": "command", "task": c["task"], "machine": on if home else source, "end": None if home else stood.get("end"), "reach": None if at_hand else plan.get("reach"),
                             "output": x["output"], "copy": None if at_hand else c["output"] or None, "pid": x["pid"], "start": x["start"],
                             "description": c["description"], "command": c["command"],
                             "changed": None if at_hand else (plan.get("changed") or {}).get(c["task"])}
        theirs.setdefault(loop, []).append(
            'your background command "%s" (%s) goes on running%s. A background command of yours follows it, shows its output and ends '
            "when it ends; stopping that one stops only the following." % (name, c["task"], "" if undone else " on %s" % on))
    for p in rest.get("unknown") or []:
        theirs.setdefault(MAIN, []).append("a process this session had started still runs%s, and nothing here follows it: pid %d, %s."
                                           % ("" if undone else " on %s" % source, p["pid"], p["command"]))
    for c in rest.get("lost") or []:
        theirs.setdefault(c["loop"] if c["loop"] in going else MAIN, []).append(
            'your background command "%s" (%s) may still run%s, as one of the processes that nothing here follows (pid %s): its end will not be told to you. '
            "Look for yourself whether it runs before you wait for it." % (c["description"] or c["command"][:80] or c["task"], c["task"], "" if undone else " on %s" % source,
                                                                          ", ".join(str(p["pid"]) for p in rest["unknown"])))
    for m in rest.get("monitors") or []:
        loop = m["loop"] if m["loop"] in going else MAIN
        theirs.setdefault(loop, []).append(
            'your monitor "%s" (%s) ended with the old process. Start it again with Monitor if you still want it%s.'
            % (m["description"] or m["task"], m["task"], ": " + m["command"] if m["command"] else ""))
    for i, x in loops.items():
        for cell in x.get("scripts") or []:
            theirs.setdefault(i, []).append(
                "your script with cell ID %s had not ended, and ended with the old process: a command it had not started did not run, and output it "
                "had not given is lost. Look at what is there before you run any of it again." % cell)
    for w in rest.get("workflows") or []:
        theirs.setdefault(MAIN, []).append(
            "the workflow run %s ended with the old process, its agents with it. Workflow with resumeFromRunId goes on from the steps that were done."
            % w["run"])

    when = " (%s)" % at if at else ""
    if undone:
        head = "sminos: moving this session from %s to %s was given up%s; it goes on here, on %s." % (source, target, when, source)
        theirs_head = "sminos: moving the session you are a subagent of from %s to %s was given up%s; it goes on here, on %s." % (source, target, when, source)
    else:
        head = "sminos: this session was moved from %s to %s%s. It is the same session: conversation, files and paths are as they were." % (source, target, when)
        theirs_head = "sminos: the session you are a subagent of was moved from %s to %s%s. Files and paths are as they were." % (source, target, when)
    theirs_head += " Your task is as it was, and your report still goes to whoever gave it to you."

    def facts(loop):
        parts = []
        if theirs.get(loop):
            parts.append("Of your own:\n" + _list(theirs[loop]))
        if plan.get("differs"):
            parts.append("What differs here:\n" + _list(plan["differs"]))
        if not undone and plan.get("files"):
            parts.append(plan["files"])
        if plan.get("list"):
            parts.append("The whole account of the move: %s" % plan["list"])
        return parts
    agents = []
    for i, x in going.items():
        works = x["role"] == "work" or bool(unread.get(i))
        last = "You were in the middle of your task: go on with it. A call you made last says in its answer whether it was run." if x["role"] == "work" \
            else "Go on with what this asks." if works else "Go on waiting for what you were waiting for."
        agents.append({"id": i, "parent": None if x["parent"] in (None, MAIN) else x["parent"], "depth": x["depth"],
                       "role": "work" if works else "wait", "description": x.get("description") or i,
                       "text": "\n\n".join(t for t in (theirs_head, *facts(i), _given(unread.get(i, [])), last) if t), "reportWait": run("report-" + i)})
        orders["report-" + i] = {"kind": "report", "task": "report-" + i, "op": op, "agent": i, "description": x.get("description") or ""}
    m, mine = loops[MAIN], unread.get(MAIN, [])
    # What it waits for and ended with the process would never wake it: it is told in a turn, not in a note.
    ended = bool(rest.get("workflows")) or any(x["loop"] not in going for x in [*(rest.get("monitors") or []), *(rest.get("lost") or [])])
    goes = m["state"] != "idle" or bool(mine) or ended
    more = ["%d subagent%s of this session at work or waiting then go%s on here too: %s report comes to whoever waits for it. Nobody need be started again." % (
        len(going), *(("", "es", "its") if len(going) == 1 else ("s", "", "each one's")))] if going else []
    text = "\n\n".join(t for t in (head, *facts(MAIN), *more, *(plan.get("main") or []), _given(mine),
                                   "You were in the middle of a turn: go on with it. A call you made last says in its answer whether it was run."
                                   if m["state"] != "idle" else "What ended with the old process will not wake you: start again now what is still wanted of it, then wait for it as before."
                                   if ended else "") if t)
    finished = sorted((set(rest.get("finished") or []) | {i for i in loops if i != MAIN and i not in going}) - set(going))
    gate = {"v": 1, "op": op, "session": session, "main": {"go": goes, "text": text}, "agents": agents, "commands": commands,
            "finished": {"ids": finished, "text": "\n\n".join([theirs_head, *facts("")])},
            "caught": [{"text": c["text"], "origin": c.get("origin") or ""} for c in rest.get("caught") or []],
            "scheduled": rest.get("scheduled") or []}
    return gate, orders


# ------------------------------------------------------------------ the gate


def write(session, op, plan):
    """The gate closed for the session's next process, with what goes on behind it. Before that process exists, and before the
    marker lets it act. The same op again changes nothing once the gate was opened.

    plan: {rest: state()'s or stop()'s `rest`, from, to: the two machines' names, at: when, as text, undone: true where it
    is started again on `from`, reach: argv that runs, on the machine left, the shell command appended to it (null when
    undone), differs: [sentence], main: [sentence for main alone], files: a sentence on how the files left are reached, list: path of the
    whole account, changed: {task: argv that prints the files a command wrote there since the copy, one a line}}"""
    if plan["rest"].get("session") != session:
        raise Refused("the plan is another session's")
    d = folder(session)
    held = _read(session, "gate.json")
    if held and held.get("op") == op and not is_closed(session):
        return {"written": False, "dir": d}
    os.makedirs(d, mode=0o700, exist_ok=True)
    if op not in _owners(session):
        with contextlib.suppress(FileNotFoundError):   # an earlier move's words, given
            os.unlink(os.path.join(d, "caught.json"))
    # First, and whose it is said in it: what follows is not whole until the plan is, and a writing of this cut short is taken up
    # without losing what was caught behind it. The old plan stands until the new one takes its place.
    S.write_json(os.path.join(d, "closed"), op)
    for name in os.listdir(d):
        if name not in ("closed", "gate.json", "caught.json"):
            path = os.path.join(d, name)
            shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else os.unlink(path)
    gate, orders = compose(session, op, plan, d)
    for sub in ("commands", "ends", "reports"):
        os.makedirs(os.path.join(d, sub), mode=0o700)
    for task, order in orders.items():
        S.write_json(os.path.join(d, "commands", task + ".json"), order)
    S.write_json(os.path.join(d, "last.json"), {x["id"]: x.get("disk_row") or x.get("last_row") for x in plan["rest"]["loops"]})
    S.write_json(os.path.join(d, "gate.json"), gate, durable=True)
    return {"written": True, "dir": d, "agents": len(gate["agents"]), "commands": len(gate["commands"])}


def age_transcripts(transcript, now=None):
    """Every subagent's transcript written in the last 48 hours given a time of 60 hours ago: the engine starts none of those
    again by itself, even in a process where the module does not load. It takes a linked one for its own too (measured on
    2.1.358), and what a link names is another session's: that one's time stays, and an old copy takes the link's place here.
    Refused where one could not be given that time: the session must not be started then."""
    now = time.time() if now is None else now
    aged = 0
    for path in R.Agents(transcript).paths.values():
        try:
            if os.stat(path).st_mtime > now - YOUNG:
                mine = path + ".copy" if os.path.islink(path) else path
                if mine != path:
                    shutil.copyfile(path, mine)
                    os.chmod(mine, 0o600)
                os.utime(mine, (now - OLD, now - OLD))
                os.replace(mine, path)
                aged += 1
        except FileNotFoundError:
            continue
        except OSError as e:
            raise Refused("a subagent's transcript could not be kept from being started by the engine: %s" % e)
    return {"aged": aged}


def _response(row):
    """Whether a row is a model's: the engine writes one of its own ("No response requested.") as it loads a conversation
    that ends on a person's row or a result."""
    return row.get("type") == "assistant" and (A._message(row) or {}).get("model") != "<synthetic>"


def _took(path, row):
    """Whether a trial's prompt stands in the conversation after `row`: a gate lets none in, so no sminos hook runs there."""
    mm = A._open_map(path)
    if mm is None:
        return False
    try:
        for r, _ in A._rows_back(mm):
            if r.get("uuid") == row:
                return False
            if r.get("type") == "user" and PROMPT in json.dumps(r.get("message")):
                return True
        return False
    finally:
        mm.close()


def asks(session):
    """What the engine asks a person before it brings the session up, "" where it asks nothing: its record of the job says so.
    A session in the background meets one such question (2.1.358): whether the servers a project's .mcp.json names may run.
    "stuck on a startup dialog" is none: the engine writes that of any that is not up after 45 s, by a clock."""
    row = S.wake_module().row_of(session)
    if not isinstance(row, dict) or row.get("tempo") != "blocked":
        return ""
    said = str(row.get("detail") or row.get("needs") or "")
    return "" if said.startswith("stuck on a startup dialog") else said


def asked(question, cwd):
    return "the engine there waits for a person's answer first (%s): open `claude` once in %s there and give it" % (question, cwd)


def _wrote(path, row):
    """Whether a transcript holds a model's response after the row, or not the row at all."""
    mm = A._open_map(path)
    if mm is None:
        return True
    try:
        for r, _ in A._rows_back(mm):
            if r.get("uuid") == row:
                return False
            if _response(r):
                return True
        return True
    finally:
        mm.close()


def proof(session, op, who=None):
    """The process that answers for the session is it, is held by this move's gate, and wrote nothing of its own since the stop:
    {holds: true, who} with what its bridge says (model, permission mode, cwd, transcript, loops). Refused, in words, otherwise;
    a bridge that does not answer yet is Refused too: ask again. `who`: its answer, where it was just asked."""
    who = who or R.ask(session, "move-who", {})
    gate = who.get("gate") or {}
    if who.get("session") != session:
        raise Refused("the process that answers is session %s" % who.get("session"))
    if gate.get("kind") != "gated" or gate.get("phase") != "closed" or gate.get("op") != op or gate.get("why"):
        raise Refused("the session does not hold: its gate reads as %s" % json.dumps(gate))
    transcript, agents = who.get("transcript") or "", R.Agents(who.get("transcript") or "x.jsonl")
    for loop, row in (_read(session, "last.json") or {}).items():
        path = transcript if loop == MAIN else agents.paths.get(loop)
        if row and (not path or _wrote(path, row)):
            raise Refused("the transcript of %s is not as it was at the stop" % loop)
    return {"holds": True, "who": who}


def open(session, op):   # noqa: A001 — the op's name in X3
    """The gate opened, for good: the session's module takes its agents up at once, or at its next look within seconds."""
    gate = _read(session, "gate.json")
    if not gate or gate.get("op") != op:
        raise Refused("the session has no gate of this move here")
    with contextlib.suppress(FileNotFoundError):
        os.unlink(os.path.join(folder(session), "closed"))
    try:
        R.ask(session, "move-open", {})
        heard = True
    except Refused:
        heard = False
    return {"opened": True, "heard": heard}


def revival(session, op):
    """What became of the session's agents: {open, running, tree: every agent is started under its parent and the stand-ins run (mail
    may flow), done: each showed that it goes on or is named missing, main, agents: [{id, description, parent, state, why}], missing:
    [id], commands: {task: {loop, id | why}}}. `main` is `failed` while main has not taken in its word to go on: it is given again for
    some ten minutes, and `done` waits for that; `done` beside `failed` says that it was given up, until the session's next process
    gives it. All of it is the word of the process that runs now: where that has said nothing yet, the agents are `held`. An
    agent's `state` ends as `on` (a model response since), `waiting` (the engine says it waits on work that is alive) or
    `missing`. Until settle() a process that takes the session over brings back what ended with the one before."""
    gate, now = _read(session, "gate.json"), _read(session, "revival.json") or {}
    if not gate or gate.get("op") != op:
        raise Refused("the session has no gate of this move here")
    rec = S.running_now(session)
    if not rec or now.get("pid") != rec.get("pid"):   # what a process before this one had come to says nothing of this one
        now = {}
    fates = now.get("agents") or {}
    agents = [{"id": a["id"], "description": a["description"], "parent": a["parent"],
               "state": (fates.get(a["id"]) or {}).get("state") or "held", "why": (fates.get(a["id"]) or {}).get("why") or ""} for a in gate["agents"]]
    return {"open": not is_closed(session), "running": rec is not None, "tree": bool(now.get("tree")), "done": bool(now.get("done")),
            "main": now.get("main") or "held", "agents": agents, "missing": [a["id"] for a in agents if a["state"] == "missing"],
            "commands": now.get("commands") or {}}


def settle(session, op):
    """The mover has the word that all goes on, and the move is over for the session: from here on a new process of it is any other,
    and brings nothing back. Refused unless the process that runs says so now, or where it cannot be written."""
    path = os.path.join(folder(session), "settled")
    if not os.path.exists(path):
        if not revival(session, op)["done"]:
            raise Refused("the session's process does not say that its agents go on")
        try:
            S.write_json(path, op, durable=True)
        except OSError as e:
            raise Refused("that the move is over could not be written down: %s" % e)
    return {"settled": True}


def clear(session, op):
    """The gate of this move removed, for a session that is not to run here."""
    owners = _owners(session)
    if owners and op not in owners:
        return {"cleared": False}
    shutil.rmtree(folder(session), ignore_errors=True)
    return {"cleared": True}


# ------------------------------------------------------------------ the check


def _claude(args, cwd, config, timeout=60):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_CODE_SESSION")}
    if config:
        env["CLAUDE_CONFIG_DIR"] = config
    return subprocess.run(["claude", *args], cwd=cwd, env=env, capture_output=True, text=True, errors="replace", timeout=timeout)


def prove(cwd, flags=(), config=None):
    """Whether a session started here, in this folder and under these flags, holds behind a gate: {holds: true, engine, sminos} or
    {holds: false, why}. A throwaway session is resumed as the moved one will be, from a conversation of two rows, with a prompt,
    behind a gate of its own; it is asked, and taken away. It makes no model request where the gate holds. One that cannot be
    seen to be gone stays behind its gate, with a note of whose it is, and the next call ends it."""
    for note in glob.glob(os.path.join(S.root(), "gate", "*", "trial.json")):
        with contextlib.suppress(Refused):
            left = R._read(note)
            if left and not P.runs(left["by"], 0):
                _end_trial(left, LATE_S + 10)
    session, op = str(uuid.uuid4()), uuid.uuid4().hex[:16]
    home = os.path.abspath(config) if config else S.config_dir()
    path = _path(session, cwd, home)
    loop = {"id": MAIN, "parent": None, "depth": 0, "state": "idle", "role": "idle", "unread": [], "transcript": None}
    trial = {"session": session, "op": op, "cwd": cwd, "config": config, "home": home, "path": path, "by": P.name(os.getpid())}
    write(session, op, {"rest": {"session": session, "loops": [loop]}, "from": "here", "to": "here"})
    S.write_json(os.path.join(folder(session), "trial.json"), trial, durable=True)
    said = _tried(trial, flags)
    if not _end_trial(trial, OVER_S):
        return {"holds": False, "why": "the session started to try it (%s) could not be ended: it is held, and the next check ends it" % session[:8]}
    return said


def _tried(trial, flags):
    """prove()'s answer; what it started is its caller's to end."""
    session, cwd, config, path, why, who = trial["session"], trial["cwd"], trial["config"], trial["path"], "", None
    end, seen = time.monotonic() + PROVE_S, False
    try:
        _conversation(session, cwd, path)
        r = _claude(["--bg", "--resume", session, *flags, PROMPT], cwd, config, PROVE_S)
        started = re.search(r"backgrounded \S+ ([0-9a-f]{8})\b", r.stdout)
        short = started.group(1) if started else ""
        trial["heard"] = True
        S.write_json(os.path.join(folder(session), "trial.json"), trial)
        if r.returncode != 0 or not short:
            return {"holds": False, "why": "no session starts here: %s" % " ".join((r.stderr or r.stdout).split())[:300]}
        if short != session[:8]:
            for verb in ("stop", "rm"):   # started by this call all the same
                _claude([verb, short], cwd, config)
            return {"holds": False, "why": "the engine gave the resumed session another id"}
        while time.monotonic() < end:
            time.sleep(0.5)
            try:
                who = R.ask(session, "move-who", {})
                break
            except Refused as e:
                why = str(e)
            # It comes up still, for minutes at a machine short of memory, or what it is waited for will not come.
            if _took(path, _row(session, 2)):
                return {"holds": False, "why": "it took its first prompt, which the gate lets nobody in with: the sminos plugin "
                                               "or its function hooks are not loaded in a session there"}
            question = asks(session) if S.running_now(session) is None else ""
            if question:
                return {"holds": False, "why": asked(question, cwd)}
            seen = seen or S.running_now(session) is not None
            if seen and S.absent_now(session):
                return {"holds": False, "why": "its process ended before it had come up"}
        else:
            why = "it had not come up within %d min (%s)" % (PROVE_S // 60, why)
        gate = (who or {}).get("gate") or {}
        if who is None:
            return {"holds": False, "why": why}
        time.sleep(2)   # the prompt it was started with goes in as the session comes up
        spoke = _wrote(path, _row(session, 2))
        if gate.get("phase") != "closed" or spoke:
            return {"holds": False, "why": "it made a model request behind a closed gate" if spoke else "its gate reads as %s" % json.dumps(gate)}
        return {"holds": True}
    except (OSError, subprocess.SubprocessError) as e:
        return {"holds": False, "why": "no session starts here: %s" % e}


def _end_trial(trial, seconds):
    """The trial's session stopped, its job removed, then its conversation and its gate: whether it was seen to be gone. A job is
    known by the session it names, not by its short id: `claude rm` takes a worktree with it."""
    session, short = trial["session"], trial["session"][:8]
    until, over = time.monotonic() + seconds, None

    def has_job():
        """None where that cannot be told."""
        try:
            state = R._read(os.path.join(trial["home"], "jobs", short, "state.json")) or {}
        except Refused:
            return None
        return session in (state.get("sessionId"), state.get("resumeSessionId"))
    while True:
        for verb in ("stop", "rm"):
            if has_job():
                with contextlib.suppress(OSError, subprocess.SubprocessError):
                    _claude([verb, short], trial["cwd"], trial["config"])
        now = time.monotonic()
        if S.absent_now(session) and has_job() is False:
            over = now if over is None else over
            if trial.get("heard") or now - over >= LATE_S:
                break
        else:
            over = None
        if now > until:
            return False
        time.sleep(1)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(trial["path"])
    shutil.rmtree(trial["path"][:-len(".jsonl")], ignore_errors=True)
    clear(session, trial["op"])
    return True


def _row(session, n):
    return str(uuid.uuid5(uuid.UUID(session), str(n)))


def _path(session, cwd, config):
    """Where the engine looks for the transcript of a session of this folder."""
    return os.path.join(config, "projects", sminos_plane.engine_slug(os.path.realpath(cwd)), session + ".jsonl")


def _conversation(session, cwd, path):
    """A session's transcript of one prompt and its answer."""
    cwd = os.path.realpath(cwd)
    base = {"isSidechain": False, "userType": "external", "cwd": cwd, "sessionId": session, "version": "2.1.358",
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())}
    rows = [{**base, "type": "user", "uuid": _row(session, 1), "parentUuid": None,
             "message": {"role": "user", "content": "A check of sminos's session move: this session is taken away again."}},
            {**base, "type": "assistant", "uuid": _row(session, 2), "parentUuid": _row(session, 1),
             "message": {"role": "assistant", "type": "message", "id": "msg_sminos_check", "model": "claude-haiku-4-5", "content": [{"type": "text", "text": "Ready."}],
                         "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}]
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with io.open(path, "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))
