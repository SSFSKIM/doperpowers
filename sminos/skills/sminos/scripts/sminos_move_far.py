#!/usr/bin/env python3
"""sminos_move_far — what a machine answers the other end of a move over ssh
(`$SMINOS_HOME/moves/far <verb>`, sminos_move_link). A JSON object comes on
standard input and one goes out; a refusal is `{"refused": <sentence>}`.

A verb here answers, or leaves a word in the move's folder and asks the
daemon to look: the shell ssh opened starts no session and carries no move.
Each can be repeated, since a caller whose connection broke cannot know
whether it ran. sminos.py is imported only where an answer needs it.

At B: `hello` (who this is), `facts` (the check's), `back` (which name
reaches the other end from here), `open` (the journal of a move that begins),
`put` (a folder of the move: sminos_move_link.send), `carry` (what a program keeps for the session: sminos_move_carriers), `place`, `status`,
`committed`, `undone`, `let-up` (the hub refused the change of home). At A:
`ask` (what was decided), `changed <op>` (the files that changed here since the
last pass read them, one a line, for a stand-in's last words). `cargo` hands
both streams to the copying part.
"""
import contextlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos_move_carriers as K  # noqa: E402
import sminos_move_journal as J  # noqa: E402
import sminos_move_link as L  # noqa: E402
import sminos_move_worker as W  # noqa: E402
from sminos_move_process import Refused  # noqa: E402


def hello(_req):
    return {"v": J.MOVE_V, **W.load_parts().check.there({"only": ["identity", "move_v", "sminos", "daemon"]})}


def facts(req):
    return W.load_parts().check.there(req)


def back(req):
    return L.reached_back(str(req.get("ref") or ""), [c for c in req.get("candidates") or () if isinstance(c, str)])


def open_(req):
    if req.get("v") != J.MOVE_V:
        raise Refused("the two machines run different versions of sminos's move (%s and %s): update the older one"
                      % (req.get("v"), J.MOVE_V))
    op, session = req["op"], req["session"]
    rec = J.read(op)
    if rec is None:
        # No worker is due before the cargo has come: `place` calls for one, and a move that never gets there is asked after.
        rec = J.create(op, J.DESTINATION, session=session, thread=req.get("thread"), alias=req.get("alias"),
                       project=req.get("project"), peer=req["peer"], wait_until=time.time() + W.TIMES["ask"])
    if rec["session"] != session or rec["undo"] or J.final(rec):
        raise Refused("move %s is over here (%s)" % (op, rec["state"]))
    return {"state": rec["state"]}


def place(req):
    with K.at_it(req["op"], W.TIMES["carry"]):
        J.say_word(req["op"], "place", {k: req.get(k) for k in ("plan", "launch", "options", "last", "tasks", "account")})
    J.nudge()
    return status(req)


def status(req):
    """How far it is here. `ready` and `live` are what A acts on: the state's directory entry is synced before either is told."""
    op = req["op"]
    rec = J.read(op)
    if rec is None:
        return {"state": None}
    if rec["state"] != "receiving":
        J.sync_dir(J.folder())
    proof = None
    with contextlib.suppress(Refused):
        proof = J.get(J.files(op, "proof.json"))
    cargo = rec.get("cargo") or {}
    return {"state": rec["state"], "failure": rec.get("failure"), "parked": bool(rec.get("parked")),
            "proof": proof, "age": time.time() - proof["at"] if proof else None, "heard": J.decision(op),
            "revival": rec.get("revival"), "kept": cargo.get("kept") or [],
            "changed": [] if cargo.get("equal", True) else cargo["differs"], "problems": rec["problems"]}


def decided(name):
    def verb(req):
        op = req["op"]
        if J.read(op) is None:
            if name == "undone":
                return {"state": None}   # it never opened here: nothing to take back
            raise Refused("no move %s is known here" % op)
        J.say_word(op, name)
        J.nudge()
        return {"state": J.read(op)["state"]}
    return verb


def let_up(req):
    rec = J.read(req["op"])
    if rec is not None and rec["side"] == J.DESTINATION:
        W.load_parts().home.let_up(rec["session"], rec["op"])
    return {}


def ask(req):
    """What was decided here at A. The state's directory entry is synced before it is told: B acts on it."""
    rec = J.read(req["op"])
    if rec is None or rec["side"] != J.SOURCE:
        return {"decision": "", "known": False}
    J.sync_dir(J.folder())
    return {"decision": "undone" if rec["undo"] else "committed" if rec["state"] in ("committed", "done") else "",
            "known": True}


VERBS = {"hello": hello, "facts": facts, "back": back, "open": open_, "place": place, "status": status,
         "committed": decided("committed"), "undone": decided("undone"), "let-up": let_up, "ask": ask}


def main(argv):
    os.umask(0o077)
    verb = argv[0] if argv else ""
    if verb == "cargo":
        return W.load_parts().cargo.far(argv[1:])
    if verb == "changed" and len(argv) == 2:
        return print("\n".join(W.load_parts().cargo.changed_since(argv[1])))
    try:
        if verb == "put" and len(argv) == 5:
            L.take_in(argv[1], argv[2], int(argv[3]), argv[4], sys.stdin.buffer)
            return L.answer({})
        if verb == "carry" and len(argv) == 4:
            return L.answer(K.take(argv[1], argv[2], float(argv[3]), sys.stdin.buffer))
        if verb not in VERBS:
            raise Refused("this sminos knows no move verb %r" % verb)
        req = json.loads(sys.stdin.buffer.read() or b"{}")
        got = VERBS[verb](req if isinstance(req, dict) else {})
    except (Exception, SystemExit) as e:  # noqa: BLE001 — the other end reads a sentence, whatever broke
        if isinstance(e, J.Fault):
            raise
        got = {"refused": W.words_of(e)}
    L.answer(got)


if __name__ == "__main__":
    main(sys.argv[1:])
