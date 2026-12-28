#!/usr/bin/env python3
"""sminos_move — `sminos move`: a working session sent to another machine, and
what became of its moves (docs/doperpowers/specs/2026-12-26-session-move-design.md).

    sminos move <thread> --to <machine> [--check] [--limit 10m] [--ssh <host>] [--ssh-back <host>]
                [--with <folder>]... [--without <folder>]... [--wait] [--json]
    sminos moves [--json]
    sminos moves cancel <op>       undone where it has not been committed yet
    sminos moves clean <op>        the copy kept here removed, once the session has lived elsewhere for a week, or
                                   the files a move into this machine put aside

`move` looks (sminos_move_check) and says what it found; with nothing in the
way it writes the move's journal, and this machine's `sminos daemon run`
starts the worker that carries it (sminos_move_worker). The verb then ends,
or with `--wait` stays until the move does; ending it changes nothing. `--limit`
is what a call under way may still take once the session comes to rest;
`--with` and `--without` bring or leave a folder the check named.

The verbs answer only where `SMINOS_MOVE_PREVIEW=1` is set, until moving
sessions is ready for everybody; elsewhere they are verbs sminos does not
have. `move-far` is the other machine's.

**Telling** (`tell`, for the worker). Whoever asked for the move hears its
end: a session by a message in its project's log, once whatever crashed in
between (the log is searched for the telling's mark before it is written
again), and where no session asked, or it cannot be reached, the person by a
task on the board, for what they must know: a move that was undone, a session
that is down, an agent that did not go on, a hub that refused. A session that
moved itself reads it in the notice it goes on with.
"""
import contextlib
import json
import os
import re
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos_move_journal as J  # noqa: E402
import sminos_move_link as L  # noqa: E402
import sminos_move_worker as W  # noqa: E402
from sminos_move_process import Refused  # noqa: E402

BEGIN_WAIT = 15.0        # for the daemon's worker to take the move up
SILENCE = 20.0           # before, and between, the words that a look still goes on
KEEP_DAYS = 7            # how long A's copy stays
LIMIT = 600.0
UNIT = {"s": 1, "m": 60, "h": 3600}
SAID = {"checking": "about to start", "copying": "copied while it works", "resting": "coming to rest",
        "stopping": "being stopped", "stopped": "stopped, its last files on the way",
        "offered": "being started there", "committed": "there, going on", "done": "moved", "undone": "not moved",
        "receiving": "arriving", "ready": "here, held until the other machine lets go", "live": "here",
        "dropped": "came to nothing"}


def enabled():
    return os.environ.get("SMINOS_MOVE_PREVIEW") == "1"


def S():
    import sminos
    return sminos


def seconds(text):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smh]?)", text or "")
    if not m or not float(m.group(1)):
        raise Refused("--limit is a time such as 10m or 90s, not %r" % text)
    return float(m.group(1)) * UNIT[m.group(2) or "s"]


# ------------------------------------------------------------ who, and where to


def by_alias(s, name):
    """A name the caller's own project does not know, among all sessions of this machine: a move is asked for from anywhere,
    and is of what is here."""
    hits = {}
    for p in s.known_projects() if "/" not in name and "#" not in name else ():
        for m in s.members(p):
            if m.local and m.session and m.alias == name:
                hits.setdefault(m.session, (p, m))
    if len(hits) == 1:
        p, m = next(iter(hits.values()))
        return ("seat", m.seat, m.session) if m.seat else ("member", p, m)
    if hits:
        raise Refused("%d sessions of this machine are named %s: %s" % (
            len(hits), name, ", ".join(sorted("@%s/%s (%s)" % (p.name, m.alias, m.short) for p, m in hits.values()))))
    raise Refused("no session of this machine is named %r, in any project: name it by its alias, "
                  "its short id or @<project>/<alias> (`sminos list --org` shows them)" % name)


def subject(name):
    """The session a name means, on this machine: {session, thread, alias, project}."""
    s = S()
    here = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if name == "self":
        name = here
        if not s.UUID_RE.fullmatch(name):
            raise Refused("`self` is the session that runs this command, and none does")
    if name.startswith("@"):
        tags = s.parse_to_tags([name])
        if len(tags) != 1 or tags[0].get("agent"):
            raise Refused("a move takes one session, named by itself")
        found = ("member", *s.resolve_tag(s.caller_project(s.caller_seat()), tags[0]))
    else:
        found = s.find_target(name)
    if found[0] == "none":
        found = by_alias(s, name)
    if found[0] == "seat":
        seat, member = found[1], None
        session = found[2] or seat["current"]
        project = s.seat_project(seat)
    else:
        project, member = found[1], found[2]
        if not member.local:
            raise Refused("%s lives on %s: move it from there" % (member.alias or member.short, member.machine))
        seat, session = member.seat, member.session
    thread = s._canonical_thread_id(session, seat, member)
    if not session or not thread:
        raise Refused("%s has no conversation that could move" % name)
    row = member or (s.member_row(project, session) if project is not None else None)
    return {"session": session, "thread": thread, "alias": (row.alias if row else "") or session[:8],
            "project": project.id if project is not None else ""}


def machines():
    """(this machine {machine, ref}, {name: ref} of the others in the org)."""
    s = S()
    me = s.sibling_module("sminos_rl10").cutover() or {}
    if not me.get("ref"):
        raise Refused("this machine is not enrolled in an org, so no other machine knows its sessions")
    try:
        org = s.org_strictly()
    except s.PositionsUnread as e:
        raise Refused("the org's list of machines could not be read (%s)" % e)
    others = {m["name"]: m["ref"] for m in (org or {}).get("machines") or ()
              if isinstance(m, dict) and isinstance(m.get("name"), str) and m.get("ref") and not m.get("retired")
              and m["ref"] != me["ref"]}
    return {"machine": s.host_name(), "ref": me["ref"]}, others


def asker():
    """Who hears how it went: the calling session, or None for a person at a shell."""
    s = S()
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not s.UUID_RE.fullmatch(session):
        return None
    home = s.member_project_now(session)
    return {"session": session, "project": home.id if home is not None else ""}


# ------------------------------------------------------------ move


def cmd_move(a):
    if a.thread is None or not a.to:
        S().die("usage: sminos move <thread> --to <machine> [--check] [--limit 10m] [--ssh <host>] "
                "[--ssh-back <host>] [--with <folder>] [--without <folder>] [--wait] [--json]")
    try:
        sys.exit(move(a))
    except (Refused, L.NoRoute, L.NoFar, L.Broken) as e:
        if a.json:
            print(json.dumps({"refused": str(e)}))
        S().die("move: %s" % e, 1)


def move(a):
    limit = seconds(a.limit)
    who = subject(a.thread)
    me, others = machines()
    to = next((n for n in others if n.lower() == a.to.lower()), None)
    if to is None:
        raise Refused("%s is this machine" % a.to if a.to.lower() == me["machine"].lower() else
                      "no machine of the org is named %r%s" % (a.to, " (there is %s)" % ", ".join(sorted(others)) if others else ""))
    under_way = J.active_for(who["session"])
    if under_way is not None and not a.check:
        raise Refused("%s is being moved already (%s: %s)" % (who["alias"], under_way["op"], SAID[under_way["state"]]))

    def say(line):
        if not a.json and sys.stderr.isatty():
            print("  " + line, file=sys.stderr, flush=True)
    with patience(a.json, "%s is asked over ssh" % to):
        link = reached(others[to], to, a.ssh)
    with patience(a.json, "%s looks for its own way to this machine by ssh" % to):
        back = L.back(link, me["ref"], me["machine"], a.ssh_back or "")
    if a.ssh_back and back != a.ssh_back:
        raise Refused("%s does not reach this machine as %r" % (to, a.ssh_back))
    parts = W.load_parts()
    folders = {"with": [os.path.abspath(p) for p in a.include], "without": [os.path.abspath(p) for p in a.exclude]}
    looks = []

    def looked_at():
        left = looks[0].under_way() if looks else []
        return "both machines are looked at" + (", still %s" % ", ".join(left) if 0 < len(left) < 4 else "")
    with patience(a.json, looked_at):
        report = parts.check.run(who["session"], to, link, parts, say, folders=folders, back=back, began=looks.append)
    if a.check or report["refusals"]:
        print(json.dumps({**report, "back": back}) if a.json else parts.check.words(report))
        return 1 if report["refusals"] else 0
    op = os.urandom(8).hex()
    J.create(op, J.SOURCE, **who, limit=limit, asker=asker(), self=me, folders=folders, announced=report["cargo"].get("left_paths", []),
             peer={"machine": to, "ref": others[to], "ssh": link.host, "back": back}, differs=report["differs"])
    J.put(J.files(op, "check.json"), report, durable=False)
    begin(op)
    if a.json and not a.wait:
        print(json.dumps({"op": op, "session": who["session"], "to": to}))
    elif not a.json:
        print(parts.check.words(report))
        print("\nIt is on its way (move %s). It works on while its files are copied, then stands still for the last of "
              "them; a command that runs at that moment is waited for first, up to %s, and ended then. `sminos moves` says "
              "how far it is, `sminos moves cancel %s` calls it off." % (op, span(limit), op), flush=True)
    return wait(op, a.json) if a.wait else 0


@contextlib.contextmanager
def patience(quiet, what):
    """Said while something before the move takes long, by a machine short of memory: it may take minutes, and who waits
    must not take it for a move that hangs. `what`: a text, or what gives it as it is by then."""
    over, began = threading.Event(), time.monotonic()

    def say():
        while not over.wait(SILENCE):
            print("  %s: %s so far. A busy machine can take minutes; nothing has been moved yet." % (
                what() if callable(what) else what, span(time.monotonic() - began)), file=sys.stderr, flush=True)
    if not quiet:
        threading.Thread(target=say, daemon=True).start()
    try:
        yield
    finally:
        over.set()


def reached(ref, name, given):
    try:
        return L.reach(ref, [given or "", name])[0]
    except L.NoRoute as e:
        raise Refused("%s is not reached by ssh from here (%s). Nothing was begun: a busy machine may answer when it is asked again, and "
                      "`--ssh <host>` says which ssh host it is where that is another name" % (name, e))


def begin(op):
    """The daemon's worker has it, or the move never was."""
    J.nudge()
    until = time.monotonic() + BEGIN_WAIT
    while time.monotonic() < until:
        if (J.read(op) or {}).get("begun"):
            return
        time.sleep(0.1)
    fd = J.lock(op)
    if fd is None:
        return   # it came at the last moment
    try:
        if (J.read(op) or {}).get("begun"):
            return
        J.forget(op)
    finally:
        os.close(fd)
    raise Refused("the sminos daemon of this machine did not take the move up, so nothing was moved: is it running? "
                  "(`sminos daemon status`)")


def span(seconds):
    return "%d s" % seconds if seconds < 100 else "%d min" % round(seconds / 60)


def waits(rec):
    """What a move waits for, a sentence each: the calls that still run in a session that comes to rest, or what else keeps
    it from there, and the other machine's answer."""
    if rec["side"] != J.SOURCE or J.final(rec):
        return []
    lost = (J.get(J.files(rec["op"], "lost.json")) or {}).get("since")
    if lost:
        return calls(rec) + ["waits for %s, which was lost %s ago: it is tried again and again, and what was copied stays%s" % (
            rec["peer"]["machine"], span(max(0, time.time() - lost)),
            ". The session works on" if rec["state"] == "copying" else "")]
    since = (J.get(J.files(rec["op"], "asked.json")) or {}).get("since")
    silent = ["waits for %s to answer, asked %s ago: a busy machine can take over a minute%s" % (
        rec["peer"]["machine"], span(max(0, time.time() - since)),
        "" if rec["state"] in ("checking", "copying", "committed") else ", and the session stands still meanwhile")] if since else []
    return calls(rec) + carried(rec) + silent


def carried(rec):
    got = J.get(J.files(rec["op"], "carried.json")) if rec["state"] in ("copying", "stopped") else None
    if not got or got["seconds"] < SILENCE or got["at"] < rec["at"].get(rec["state"], 0):
        return []
    cargo = (J.get(J.files(rec["op"], "check.json")) or {}).get("cargo") or {}
    return ["is on its way, %s in %s%s" % (size(got["read"]), span(got["seconds"]), ": the check counted %s in all" % size(cargo["bytes"])
                                           if cargo.get("bytes") else "")]


def size(n):
    return "%.1f GB" % (n / 1e9) if n >= 1e9 else "%d MB" % (n / 1e6)


STATES = {"request": "the model's answer to %s", "compacting": "%s to have its conversation summarised",
          "writing": "the last words of %s to be on disk"}


def calls(rec):
    if rec["state"] not in ("resting", "stopping"):
        return []
    got = J.get(J.files(rec["op"], "waits.json")) or {}
    until = time.strftime(", and is ended at %H:%M:%S if it still runs", time.localtime(got["limit_at"] / 1000)) if got.get("limit_at") else ""
    whose = lambda w: "its agent \u201c%s\u201d" % (w.get("description") or w["loop"]) if w["loop"] != "main" else "its main agent"  # noqa: E731
    return ["waits for " + STATES.get(w["state"], "%s to end its step") % whose(w) if w.get("state") else "waits for %s of %s%s%s" % (
        "`%s`" % " ".join((w.get("what") or w.get("tool") or "a call").split())[:80], whose(w),
        ", which began %s ago" % span(max(0, time.time() - w["since"] / 1000)) if w.get("since") else "", until)
        for w in got.get("for") or ()]


def wait(op, quiet):
    last, held, again = "", [], time.monotonic() + 60   # what it waits for still is said once a minute
    while True:
        rec = J.read(op)
        if rec is None:
            return 1
        if rec["state"] != last and not quiet:
            print("%s  %s" % (time.strftime("%H:%M:%S"), SAID[rec["state"]]), flush=True)
        last, was, held = rec["state"], held, [] if quiet else waits(rec)
        for text in held:
            if text.split(",")[0] not in {x.split(",")[0] for x in was} or time.monotonic() > again:
                print("          it %s" % text, flush=True)
        if not held or time.monotonic() > again:
            again = time.monotonic() + 60
        if J.final(rec):
            if quiet:
                print(json.dumps(shown(rec)))
            elif rec["undo"]:
                print(rec["undo"]["why"])
            elif changes := W.stayed(rec):
                print("\n".join(changes))
            return 1 if rec["undo"] else 0
        time.sleep(1)


# ------------------------------------------------------------ moves


def shown(rec):
    """A move as `moves --json` gives it."""
    mine, other = (rec.get("self") or {}).get("machine") or S().host_name(), rec["peer"]["machine"]
    out = rec["side"] == J.SOURCE
    return {"op": rec["op"], "session": rec["session"], "alias": rec.get("alias"), "from": mine if out else other,
            "to": other if out else mine, "side": rec["side"], "state": rec["state"], "at": rec["at"],
            "why": (rec["undo"] or {}).get("why") if rec["undo"] else rec.get("failure"),
            "owes": sorted(k for k, v in (rec.get("owed") or {}).items() if v), "problems": rec["problems"],
            "kept": (rec.get("cargo") or {}).get("kept") or rec.get("kept") or [], "waits": waits(rec),
            "dropped": rec.get("dropped", []) if not rec["undo"] else [],
            "brought": rec.get("brought", []) if not rec["undo"] else []}


def cmd_moves(a):
    try:
        if a.moves_op == "cancel":
            print(cancel(a.op))
        elif a.moves_op == "clean":
            print(clean(a.op))
        else:
            rows = [shown(r) for r in J.records(lambda op, e: print("sminos: move %s: %s" % (op, e), file=sys.stderr))]
            if a.json:
                print(json.dumps(rows))
            else:
                print("\n".join(line(r) for r in rows) or "no session has been moved from or to this machine")
    except Refused as e:
        S().die("moves: %s" % e, 1)


def line(r):
    since = time.strftime("%Y-%m-%d %H:%M", time.localtime(max(r["at"].values())))
    text = "%s  %s  %s → %s  %s since %s" % (r["op"], r["alias"] or r["session"][:8], r["from"], r["to"],
                                             SAID[r["state"]], since)
    if r["why"]:
        text += "\n    " + r["why"]
    elif r["problems"] and (r["owes"] or r["state"] not in J.FINAL[r["side"]]):
        text += "\n    " + r["problems"][-1]
    return "\n    it ".join([text, *r["waits"]])


def cancel(op):
    rec = J.read(op or "")
    if rec is None or rec["side"] != J.SOURCE:
        raise Refused("no session is leaving this machine by a move %s" % (op or "(none named)"))
    if rec["undo"] or rec["state"] in ("committed", "done"):
        raise Refused("it is %s already" % ("undone" if rec["undo"] else "decided: %s lives on %s, and moves back with "
                                            "`sminos move` from there" % (rec["alias"], rec["peer"]["machine"])))
    J.say_word(op, "cancel")
    J.nudge()
    return "called off: %s goes on here, unless it had just been handed over (`sminos moves` says)" % rec["alias"]


def clean(op):
    """What a move keeps here, removed by a person's word: A's copy of a session that lives elsewhere (D8), or what it put
    aside of somebody's as it placed or took back its files, which outlives its journal."""
    rec = J.read(op or "")
    if rec is None or J.final(rec) and rec["state"] != "done":
        if not os.path.isdir(os.path.join(J.folder(), "kept", op)):
            raise Refused("nothing is kept here of a move %s" % op)
        W.load_parts().cargo.clean(op, kept=True)
        return "what the move %s had put aside here is gone" % op
    if rec["state"] != "done":
        raise Refused("the move of %s is not over (%s)" % (rec["alias"], SAID[rec["state"]]))
    age = time.time() - rec["at"]["committed"]
    if age < KEEP_DAYS * 86400:
        raise Refused("the copy of %s is kept here for %d days after its move, until %s" % (
            rec["alias"], KEEP_DAYS, time.strftime("%Y-%m-%d %H:%M", time.localtime(rec["at"]["committed"] + KEEP_DAYS * 86400))))
    if J.owes(rec):
        raise Refused("the move of %s is not settled with the hub yet: its copy stays" % rec["alias"])
    fd = J.lock(op)
    if fd is None:
        raise Refused("a worker is at that move: try again in a moment")
    try:
        with J.admission(rec["session"]):   # a move that brings it back lays it down on the very files that are removed here
            parts = W.load_parts()
            mark = parts.home.marked(rec["session"])
            if (mark.get("state"), mark.get("op")) != ("away", op):
                raise Refused("%s is here again, or has moved since: what lies here is no copy that this move left" % rec["alias"])
            got = parts.cargo.clean(op, kept=True) or {}
            J.forget(op)
    finally:
        os.close(fd)
    stays = ["%s %s" % tuple(x) for x in got.get("stays") or ()]
    return "the copy of %s is gone%s" % (rec["alias"], "; left where it is: " + "; ".join(stays) if stays else "")


def account(rec):
    """What the notice calls the whole account of the move: a text of everything that did not come or differs."""
    with contextlib.suppress(Refused, KeyError, TypeError):
        report = J.get(J.files(rec["op"], "check.json"))
        if "dropped" in rec:
            # The size estimate and the lists beside it described a selection that may have changed.
            report["cargo"].update(items=[], bytes=0, left=[])
        return "# %s, moved from %s to %s\n\n%s\n" % (
            rec["alias"], rec["self"]["machine"], rec["peer"]["machine"],
            "\n".join([W.load_parts().check.words(report), *W.stayed(rec, complete=True)]))
    return ""


# ------------------------------------------------------------ telling


def tell(rec, kind, text):
    """Tell who asked for the move (the module docstring): True once it is told, or lies where it will be; False to be
    asked again. kind: done | undone | attention | hub | stuck; each is told once a move."""
    who = rec.get("asker")
    if who and who["session"] == rec["session"] and (kind == "done" or kind == "undone" and "opened" in rec["did"]):
        return True   # its own notice said it
    note = J.files(rec["op"], "told-%s.json" % kind)
    held = J.get(note) or {}
    if held.get("done"):
        return True
    if who and not (who["session"] == rec["session"] and kind != "undone"):
        try:
            if to_session(rec, kind, text, who, note, held):
                return True
        except (Exception, SystemExit) as e:  # noqa: BLE001 — the person's board instead
            print("telling session %s: %r" % (who["session"][:8], e), file=sys.stderr, flush=True)
    if kind == "done":
        return True   # nobody waits for good news on the board
    s = S()
    title = {"undone": "%s was not moved", "attention": "%s moved, with something to know",
             "hub": "%s moved, and other machines do not show it yet", "stuck": "%s does not run since its move"}[kind] % rec["alias"][:60]
    try:
        tid = s.sibling_module("sminos_tasks").assign_for(rec["session"], "needed", title, text,
                                                            key="%s:%s" % (rec["op"], kind))
    except (Exception, SystemExit) as e:  # noqa: BLE001 — the board full, or its lock not had
        print("the board: %r" % e, file=sys.stderr, flush=True)
        return False
    J.put(note, {"done": True, "task": tid})
    return True


def to_session(rec, kind, text, who, note, held):
    """A message to the asking session in its project's log, as the outcome of a SpawnThread reaches its caller."""
    s = S()
    T = s.sibling_module("sminos_agent_threads")
    like = {"id": "%s-%s" % (rec["op"], kind), "session": who["session"], "project": who["project"],
            "tell_logs": held.get("logs") or []}
    sessions = set()
    dest, member = T.conversation_now(like, sessions)
    if dest is None:
        return False
    sessions |= {member.session, *member.former}
    event = None
    if like["tell_logs"]:   # one was on its way to the log: perhaps it is there
        event = next((e for _, e in T.told_in_log_strict(like, T.outcome_logs(like, dest), sessions)), None)
    if event is None:
        J.put(note, {"logs": sorted({*like["tell_logs"], dest.id})})
        to = {"session": member.session, "alias": member.alias}
        fields = {"from": member.alias, "to": [to], "text": "sminos: %s [sminos: move %s]" % (text, rec["op"]),
                  T.SPAWN_MARK: like["id"]}
        s.note_transcripts([member.session])
        event = s.addressed_append(dest, member.session, [to], "say", fields, "the outcome of a move")
        with contextlib.suppress(Exception):
            T.deliver_outcome(dest, member, event)   # now; the daemon does it otherwise
    J.put(note, {"done": True})
    return True


# ------------------------------------------------------------ private


def cmd_far(a):
    import sminos_move_far
    sminos_move_far.main([a.verb, *a.args])
