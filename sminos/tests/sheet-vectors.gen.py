#!/usr/bin/env python3
"""Writes sminos/tests/sheet-vectors/: the step's vectors for what the published set (sminos/types/sheet/) does not
carry: `call`, `settle`, `landed`, `reroute`, `sent`, the acknowledgement, the `agents` rule, a `start` beyond the two
the fixtures hold, and the context a start composes (plan docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md,
M2; "The state machine", I5, I6, I10). Each `after` and each answer is written here by hand from the plan's tables,
never computed by the step; the parts are the contract generator's own (sheet-contract.gen.py), read with runpy.

    python3 -B sheet-vectors.gen.py             # writes the vectors in place
    python3 -B sheet-vectors.gen.py --check     # the committed vectors are this generator's, byte for byte

A vector is one JSON file, `<name>.json`: {name, covers, session, now, tz, event, before, after, answer,
transcripts?}. `before` and `after` are a $SMINOS_HOME, {path: content}: an object is a JSON document (written as the
set writes one), a string a text file written as given (a JSON file holding a lone surrogate's escape is one),
{"$base64": "..."} bytes. `answer` is what the step answers: {ok, code, ...} for a refusal (each member it names
compared, `error` never), {ok, effects} for a step that ran, {ok, fallback} for a fallback. `transcripts` holds the
engine's transcripts a move rests on, {session: text}, which a replay writes as `<session>.jsonl` in one project
directory of the engine's; `{PROJECTS}` in the event or the answer stands for that directory. A replay ignores the
lock files, which the step makes.

The moved conversation (MAWS's C8, §T3): the roles and the transitions table in sminos_sheet_step's docstring has one
vector for each of its cells, `cell-<event>-<column>`, and the vectors after them pin the rest.
"""

import base64
import json
import os
import runpy
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
OUT = os.path.join(HERE, "sheet-vectors")
G = runpy.run_path(os.path.join(HERE, "sheet-contract.gen.py"))
record, question, opt, L, inbox, offset = G["record"], G["question"], G["opt"], G["L"], G["inbox"], G["offset"]
answer_out, dismiss_out, V = G["answer_out"], G["dismiss_out"], G["V"]
closed_answered, closed_other = G["closed_answered"], G["closed_other"]
owed_question, owed_answered, owed_closed = G["owed_question"], G["owed_answered"], G["owed_closed"]
q_auth, q_ship, q_empty, sha, PNG = G["q_auth"], G["q_ship"], G["q_empty"], G["sha"], G["PNG"]
AUTH, AUTH_OPTS, SHIP, YES_NO, REVIEWER = G["AUTH"], G["AUTH_OPTS"], G["SHIP"], G["YES_NO"], G["REVIEWER"]
CACHE = G["CACHE"]
EXPLORER = {"agentId": "a7c0ffee", "name": "explorer"}
NOW = "2026-11-24T10:00:00.000Z"
NO_SURFACE = "No surface can show these questions right now; they wait on the sheet and show when one returns."
# Alive (pid 1 runs, the heartbeat 5 s old), and it reads keepers (its marker names its pid): no move waits on it.
SURFACE = {"sheet/surfaces/standin.json": {"v": 1, "name": "standin", "pid": 1, "url": "http://sheet.localhost:47590",
                                            "reach": "local", "heartbeatAt": "2026-11-24T09:59:55.000Z"},
           "sheet/surfaces/standin.keepers": "1\n"}
VECTORS = {}


def session(n):
    """A vector's session id: twelve hex digits in the last field whatever `n` (from 100, a `c` marks the hundred)."""
    return "5eed0000-0000-4000-8000-0000000001%02d" % n if n < 100 else \
        "5eed0000-0000-4000-8000-000000000c%02d" % (n - 100)


def rec(sess, state, lines=(), extra=None):
    """A record's files under sheet/<session>/."""
    out = {"sheet/%s/state.json" % sess: state, "sheet/%s/inbox.jsonl" % sess: inbox(lines)}
    for p, c in (extra or {}).items():
        out["sheet/%s/%s" % (sess, p)] = c
    return out


def staged(sess, call_id, files):
    return {"sheet/.staging/%s/%s/%s" % (sess, call_id, p): c for p, c in files.items()}


def ev(name, **f):
    e = {"event": name, "runner": "terminal", "remote": False, "acked": []}
    e.update(f)
    return e


def fx(applied=(), skipped=0, verdicts=None, owed=0, **f):
    out = {"applied": list(applied), "skipped": skipped, "verdicts": dict(verdicts or {}), "owed": owed}
    out.update(f)
    return out


def vector(name, covers, n, event, before, after, answer, now=NOW, surface=True, sess=None, transcripts=None):
    """One vector. `after` gains what the step's closings leave in each record, `closed/<id>.json` (version 7), by
    the contract generator's rule (`closings`)."""
    sess = sess or session(n)
    s = dict(SURFACE) if surface is True else dict(surface or {})
    for path, state in list(after.items()):
        if path.endswith("/state.json"):
            kept = G["closings"](before.get(path), state)
            after = {**after, **{path[:-len("state.json")] + "closed/%s.json" % i: doc for i, doc in kept.items()}}
    VECTORS[name] = {"name": name, "covers": covers, "session": sess, "now": now, "tz": "UTC", "event": event,
                     "before": dict(before, **s), "after": dict(after, **s), "answer": answer}
    if transcripts:
        VECTORS[name]["transcripts"] = transcripts


NOW_MS = 1795514400000  # NOW in epoch milliseconds: a first start's count, which the clock floors


def receipt(sess, nonce=None, empty=None, imported=(), adopted=None, started=NOW_MS):
    """What a start leaves in the staging: its count of starts, the record's first here (a clear's witness reads it),
    and `fence`, which every start of a step that fences writes (C8, N8); `set`, the published set its step knew
    (C10, §W1); for a start with a nonce, that nonce and what the record cannot give again, for its own retry; for a
    start that adopted, what it adopted (§T3)."""
    r = {"started": started, "fence": 1, "set": G["VERSION"]}
    if nonce is not None:
        r.update(nonce=nonce, empty=empty, imported=list(imported))
    if adopted is not None:
        r["adopted"] = adopted
    return {"sheet/.staging/%s/.start-receipt.json" % sess: r}


def started(before=(), empty=None, imported=()):
    return {"empty": empty, "before": list(before), "beforeCount": len(before), "imported": list(imported)}


def entry(q, **f):
    return dict({"question": q}, **f)


def asked(id_, q, call, options=(), header=None, asker="main", revision=1, refs=(), multi=False, context=None):
    """A question a call put on the sheet at NOW."""
    return question(id_, q, NOW, call, options, header, revision=revision, asker=asker, multi=multi,
                    context=context, refs=refs)


# ------------------------------------------------------------------ call: add, with references captured

S = session(1)
q1 = q_auth(1)
AUTH_LINES = "export const a = 40;\nexport const b = 41;\nexport const c = 42;\n"
E1 = entry(SHIP, header="Migration", options=[{"label": "Yes", "recommended": True}, {"label": "No"}])
E2 = entry("Is the session check in these lines the one to keep?", header="Session check",
           context="The two checks disagree on expiry.",
           references=[{"path": "src/auth.ts", "lines": [40, 42]}, {"path": "docs/login.png"}])
CALL = {"asker": "main", "entries": [
    {"file": "entry-1.json", "captures": []},
    {"file": "entry-2.json", "captures": [
        {"ok": True, "abs": "/work/proj/src/auth.ts", "kind": "text", "file": "ref-2-1", "startLine": 40,
         "numLines": 3, "totalLines": 212, "size": 6120, "mtimeMs": 1763888400000},
        {"ok": True, "abs": "/work/proj/docs/login.png", "kind": "image", "file": "ref-2-2", "mediaType": "image/png",
         "size": len(PNG), "mtimeMs": 1763887000000}]}], "withdraw": []}
STAGE = staged(S, "toolu_v01", {"call.json": CALL, "entry-1.json": E1, "entry-2.json": E2, "ref-2-1": AUTH_LINES,
                                "ref-2-2": base64.b64encode(PNG).decode()})
P = {"q1": G["PROJECT"]}
nq2 = asked("q2", SHIP, "toolu_v01", [{"label": "Yes", "recommended": True}, {"label": "No"}], "Migration")
nq3 = asked("q3", E2["question"], "toolu_v01", header="Session check", context=E2["context"], refs=[
    {"path": "src/auth.ts", "lines": [40, 42], "abs": "/work/proj/src/auth.ts", "sha256": sha(AUTH_LINES),
     "bytes": len(AUTH_LINES.encode()), "kind": "text", "startLine": 40, "numLines": 3, "totalLines": 212,
     "size": 6120, "mtimeMs": 1763888400000},
    {"path": "docs/login.png", "abs": "/work/proj/docs/login.png", "sha256": sha(PNG), "bytes": len(PNG),
     "kind": "image", "mediaType": "image/png", "size": len(PNG), "mtimeMs": 1763887000000}])
vector("call-add", "a call adds two entries, staged with their captures: ids from nextId, each reference's body "
       "under refs/ by its hash, the log owed a question for each, the result in calls; the staging stays until "
       "acknowledged", 1, ev("call", call={"callId": "toolu_v01"}),
       {**rec(S, record(S, 3, 2, 0, [q1], projects=P)), **STAGE},
       {**rec(S, record(S, 4, 4, 0, [q1, nq2, nq3], log_next=4, projects=P,
                        owed=[owed_question(2, S, nq2), owed_question(3, S, nq3)],
                        calls=[{"callId": "toolu_v01", "result": "Added q2, q3."}]),
              extra={"refs/" + sha(AUTH_LINES): AUTH_LINES, "refs/" + sha(PNG): {"$base64": base64.b64encode(PNG)
                                                                                   .decode()}}), **STAGE},
       {"ok": True, "effects": fx(result="Added q2, q3.", owed=2)})

# call, its id already in calls: the recorded result again, nothing changed
S = session(2)
qa = q_auth(1)
qb = asked("q2", SHIP, "toolu_v02", YES_NO, "Migration")
before = {**rec(S, record(S, 5, 3, 0, [qa, qb], calls=[{"callId": "toolu_v02", "result": "Added q2."}])),
          **staged(S, "toolu_v02", {"call.json": {"asker": "main", "entries": [{"file": "entry-1.json",
                                                                                 "captures": []}]},
                                    "entry-1.json": entry(SHIP, header="Migration", options=YES_NO)})}
vector("call-again", "a call whose id is in calls (its answer was lost): nothing applied again, the recorded result",
       2, ev("call", call={"callId": "toolu_v02"}), before, before,
       {"ok": True, "effects": fx(result="Added q2.")})

# call, its staging gone and its id not in calls
S = session(3)
before = rec(S, record(S, 5, 2, 0, [q_auth(1)]))
vector("call-gone", "a call whose staging is gone (acknowledged, or cleared by a start): gone, nothing changed", 3,
       ev("call", call={"callId": "toolu_v03"}), before, before, {"ok": False, "code": "gone"})

# call: revise, an imported question's mark going with its old content
S = session(4)
qi = question("q2", "Which rollout gate?", "2026-11-22T18:00:00.000Z", "toolu_01Legacy",
              [opt("Every gate"), opt("No gate")], "Gate", imported={"callId": "toolu_01Legacy", "index": 0})
R1 = entry(AUTH, header="Auth method", options=[{"label": "OAuth"}, {"label": "Passkeys"}], id="q1")
R2 = entry("Which rollout gate, now that the beta is over?", options=[{"label": "Every gate"}, {"label": "None"}],
           id="q2")
STAGE = staged(S, "toolu_v04", {"call.json": {"asker": "main", "entries": [
    {"file": "entry-1.json", "captures": []}, {"file": "entry-2.json", "captures": []}]},
    "entry-1.json": R1, "entry-2.json": R2})
r1 = asked("q1", AUTH, "toolu_v04", [{"label": "OAuth"}, {"label": "Passkeys"}], "Auth method", revision=2)
r2 = asked("q2", R2["question"], "toolu_v04", [{"label": "Every gate"}, {"label": "None"}], revision=2)
vector("call-revise", "a call revises two of its own questions: each replaced by its entry at revision + 1, its place "
       "kept, askedAt and callId the call's; an imported question revised is no longer marked imported; a revise "
       "owes the log nothing", 4, ev("call", call={"callId": "toolu_v04"}),
       {**rec(S, record(S, 2, 3, 0, [q_auth(1), qi])), **STAGE},
       {**rec(S, record(S, 3, 3, 0, [r1, r2], calls=[{"callId": "toolu_v04",
                                                       "result": "Revised q1 (revision 2), q2 (revision 2)."}])),
        **STAGE},
       {"ok": True, "effects": fx(result="Revised q1 (revision 2), q2 (revision 2).")})

# call, inline, partly refused: each entry stands alone, and every id carries its entry's place
S = session(5)
qa, qs = q_auth(1), q_ship(2)
qr = q_empty(3, asker=REVIEWER)
k2 = L("page-0502a001", "answer", "page", "2026-11-23T14:04:00.000Z", id="q2", revision=1, picks=["Yes"])
cl = {"q2": closed_answered(qs, k2, "2026-11-23T14:05:00.000Z")}
vs = {k2["key"]: V("applied", "answer", "2026-11-23T14:05:00.000Z", id="q2")}
CALL = {"callId": "toolu_v05", "asker": "main", "entries": [
    entry("Which log level in production?"),
    entry(SHIP, id="q2", options=YES_NO),
    entry(G["EMPTY_Q"], id="q3"),
    {"refused": "the reference src/x.ts could not be read: permission denied"},
    entry("Keep the export?", options=[{"label": "Yes"}, {"label": "Yes"}]),
    entry(AUTH, id="q1", header="Auth method", options=[{"label": "OAuth"}, {"label": "Passkeys"}])],
    "withdraw": ["q9"]}
RES = ("Added q4 (entry 1). Revised q1 (entry 6, revision 2).\nNot done: entry 2, q2 is not open (answered at 14:05). "
       "entry 3, q3 was asked by the subagent reviewer; only its asker revises it. entry 4, the reference src/x.ts "
       "could not be read: permission denied. entry 5, two options share the label \"Yes\". q9 is not open (never "
       "asked).")
n4 = asked("q4", "Which log level in production?", "toolu_v05")
n1 = asked("q1", AUTH, "toolu_v05", [{"label": "OAuth"}, {"label": "Passkeys"}], "Auth method", revision=2)
vector("call-refusals", "a call given inline (as a shell gives one), partly refused: an id not open, another asker's "
       "question, an entry the mod refused, two options with one label, a withdrawal of an id never asked; the "
       "rest applied; every added and revised id with its entry's place; the clauses in order", 5,
       ev("call", call=CALL),
       rec(S, record(S, 6, 4, 0, [qa, qr], closed=cl, verdicts=vs, log_next=5)),
       rec(S, record(S, 7, 5, 0, [n1, qr, n4], closed=cl, verdicts=vs, log_next=6,
                     projects={"q%d" % i: G["PROJECT"] for i in range(1, 4)},
                     owed=[owed_question(5, S, n4)], calls=[{"callId": "toolu_v05", "result": RES}])),
       {"ok": True, "effects": fx(result=RES, owed=1)})

# call: an entry's own rules (U14), which the step holds as the mod does
S = session(6)
SURR = '{"question": "Half an emoji: \\ud83d, then the rest?"}\n'
STAGE = staged(S, "toolu_v06", {
    "call.json": {"asker": "main", "entries": [
        {"file": "entry-1.json", "captures": []}, {"file": "entry-2.json", "captures": []},
        {"file": "entry-3.json", "captures": [{"ok": True, "abs": "/work/proj/a.ts", "kind": "text",
                                               "file": "ref-3-1", "startLine": 9, "numLines": 1, "totalLines": 20,
                                               "size": 400, "mtimeMs": 1763888400000}]},
        {"file": "entry-4.json", "captures": []}, {"file": "entry-5.json", "captures": []}]},
    "entry-1.json": entry("Which screens?", multiSelect=True,
                          options=[{"label": "Home", "preview": "## Home"}, {"label": "Settings"}]),
    "entry-2.json": entry("Anything else?", multiSelect=True),
    "entry-3.json": entry("Is this line right?", references=[{"path": "a.ts", "lines": [9, 2]}]),
    "ref-3-1": "export const x = 9;\n",
    "entry-4.json": SURR,
    "entry-5.json": entry(CACHE, options=[{"label": "Yes"}, {"label": "No"}])})
RES = ("Added q2 (entry 5).\nNot done: entry 1, an option's preview needs a single-select question. entry 2, "
       "multiSelect needs options. entry 3, lines must be [a, b] with 1 <= a <= b. entry 4, a string holds a lone "
       "UTF-16 surrogate.")
n2 = asked("q2", CACHE, "toolu_v06", [{"label": "Yes"}, {"label": "No"}])
vector("call-entry-rules", "U14: a preview on a multi-select question, multiSelect without options, a line range out "
       "of order and a lone UTF-16 surrogate each refuse their entry alone; nothing of a refused entry's capture is "
       "kept under refs/", 6, ev("call", call={"callId": "toolu_v06"}),
       {**rec(S, record(S, 2, 2, 0, [q_auth(1)])), **STAGE},
       {**rec(S, record(S, 3, 3, 0, [q_auth(1), n2], log_next=3, projects={"q1": G["PROJECT"]},
                        owed=[owed_question(2, S, n2)], calls=[{"callId": "toolu_v06", "result": RES}])), **STAGE},
       {"ok": True, "effects": fx(result=RES, owed=1)})

# call by a subagent: its own questions only
S = session(7)
qm, qx = q_auth(1), q_ship(2, asker=EXPLORER)
STAGE = staged(S, "toolu_v07", {"call.json": {
    "asker": EXPLORER, "entries": [{"file": "entry-1.json", "captures": []}, {"file": "entry-2.json", "captures": []}],
    "withdraw": ["q1", "q2"]},
    "entry-1.json": entry(CACHE, header="Cache key", options=[{"label": "Yes"}, {"label": "No"}]),
    "entry-2.json": entry(AUTH, id="q1", options=[{"label": "OAuth"}])})
RES = ("Added q3 (entry 1). Withdrew q2.\nNot done: entry 2, q1 was asked by the main conversation; only its asker "
       "revises it. q1 was asked by the main conversation; only its asker or the main conversation withdraws it.")
n3 = asked("q3", CACHE, "toolu_v07", [{"label": "Yes"}, {"label": "No"}], "Cache key", asker=EXPLORER)
vector("call-subagent", "a subagent calls: its question added with it as asker; the main conversation's question it "
       "may neither revise nor withdraw; its own it withdraws", 7, ev("call", call={"callId": "toolu_v07"}),
       {**rec(S, record(S, 4, 3, 0, [qm, qx])), **STAGE},
       {**rec(S, record(S, 5, 4, 0, [qm, n3], closed={"q2": closed_other(qx, "withdrawn", NOW)}, log_next=5,
                        projects={"q1": G["PROJECT"], "q2": G["PROJECT"]},
                        owed=[owed_question(3, S, n3), owed_closed(4, S, qx, "withdrawn")],
                        calls=[{"callId": "toolu_v07", "result": RES}])), **STAGE},
       {"ok": True, "effects": fx(result=RES, owed=2)})

# call: the main conversation withdraws a subagent's question, staged as call.json alone
S = session(8)
qm, qx = q_auth(1), q_ship(2, asker=REVIEWER)
STAGE = staged(S, "toolu_v08", {"call.json": {"asker": "main", "entries": [], "withdraw": ["q2"]}})
vector("call-withdraw-only", "a call that only withdraws, staged as call.json alone: the main conversation withdraws "
       "a subagent's question; a withdrawal makes no pending outcome (U5) and owes the log its closing", 8,
       ev("call", call={"callId": "toolu_v08"}),
       {**rec(S, record(S, 2, 3, 0, [qm, qx])), **STAGE},
       {**rec(S, record(S, 3, 3, 0, [qm], closed={"q2": closed_other(qx, "withdrawn", NOW)}, log_next=4,
                        owed=[owed_closed(3, S, qx, "withdrawn")],
                        calls=[{"callId": "toolu_v08", "result": "Withdrew q2."}])), **STAGE},
       {"ok": True, "effects": fx(result="Withdrew q2.", owed=1)})

# call: every entry refused by the mod, staged as call.json alone
S = session(9)
STAGE = staged(S, "toolu_v09", {"call.json": {"asker": "main", "entries": [
    {"refused": "the reference .env could not be read: denied by a rule in the settings"}]}})
RES = "Nothing done.\nNot done: entry 1, the reference .env could not be read: denied by a rule in the settings."
vector("call-all-refused", "a call every entry of which the mod refused, staged as call.json alone: Nothing done., "
       "its clause, the result kept in calls (U4)", 9, ev("call", call={"callId": "toolu_v09"}),
       {**rec(S, record(S, 2, 2, 0, [q_auth(1)])), **STAGE},
       {**rec(S, record(S, 3, 2, 0, [q_auth(1)], calls=[{"callId": "toolu_v09", "result": RES}])), **STAGE},
       {"ok": True, "effects": fx(result=RES)})

# call: the floor, on a record that has assigned no id
S = session(10)
CALL = {"callId": "toolu_v10", "floor": 11, "asker": "main", "entries": [entry(SHIP, options=YES_NO)]}
n12 = asked("q12", SHIP, "toolu_v10", YES_NO)
vector("call-floor", "a call carrying the conversation's floor to a record that has assigned no id: nextId first "
       "raised to floor + 1, so the new question is q12", 10, ev("call", call=CALL),
       rec(S, record(S, 1, 1, 0)),
       rec(S, record(S, 2, 13, 0, [n12], log_next=2, projects={}, owed=[owed_question(1, S, n12)],
                     calls=[{"callId": "toolu_v10", "result": "Added q12."}])),
       {"ok": True, "effects": fx(result="Added q12.", owed=1)})

# call: the drain first, so a revise never overtakes an answer already in the inbox
S = session(11)
qa = q_auth(1)
a = L("page-1101a001", "answer", "page", "2026-11-24T09:59:00.000Z", id="q1", revision=1, picks=["OAuth"])
STAGE = staged(S, "toolu_v11", {"call.json": {"asker": "main", "entries": [{"file": "entry-1.json",
                                                                             "captures": []}]},
                                "entry-1.json": entry(AUTH, id="q1", options=[{"label": "Passkeys"}])})
RES = "Nothing done.\nNot done: entry 1, q1 is not open (answered at 10:00)."
out = answer_out(a, qa, NOW)
vector("call-drains-first", "a call drains before it applies its entries: the queued answer is applied, and the "
       "revise that follows finds its question answered", 11, ev("call", call={"callId": "toolu_v11"}),
       {**rec(S, record(S, 2, 2, 0, [qa]), [a]), **STAGE},
       {**rec(S, record(S, 3, 2, offset(a), [], [out], {"q1": closed_answered(qa, a, NOW)},
                        {a["key"]: V("applied", "answer", NOW, id="q1")}, 3, [owed_answered(2, S, qa, a)],
                        calls=[{"callId": "toolu_v11", "result": RES}]), [a]), **STAGE},
       {"ok": True, "effects": fx([a["key"]], result=RES, owed=1)})

# call with no surface alive: the result's last line
S = session(12)
CALL = {"callId": "toolu_v12", "asker": "main", "entries": [entry(SHIP, options=YES_NO)]}
n2 = asked("q2", SHIP, "toolu_v12", YES_NO)
vector("call-no-surface", "a call where no surface is alive: the result ends with the sentence that says so (I6)", 12,
       ev("call", call=CALL), rec(S, record(S, 2, 2, 0, [q_auth(1)])),
       rec(S, record(S, 3, 3, 0, [q_auth(1), n2], log_next=3, projects={"q1": G["PROJECT"]},
                     owed=[owed_question(2, S, n2)], calls=[{"callId": "toolu_v12",
                                                             "result": "Added q2.\n" + NO_SURFACE}])),
       {"ok": True, "effects": fx(result="Added q2.\n" + NO_SURFACE, owed=1)}, surface=False)

# the same call in a MAWS-run session: the app shows its sheet, so no sentence (C7, the composite's §7)
S = session(122)
CALL = {"callId": "toolu_v122", "asker": "main", "entries": [entry(SHIP, options=YES_NO)]}
n2 = asked("q2", SHIP, "toolu_v122", YES_NO)
vector("call-no-surface-maws", "a call in a MAWS-run session where no surface is alive: the app that runs it shows the "
       "sheet, so the result has no sentence saying no surface can (C7)", 122,
       ev("call", call=CALL, runner="maws"), rec(S, record(S, 2, 2, 0, [q_auth(1)])),
       rec(S, record(S, 3, 3, 0, [q_auth(1), n2], log_next=3, projects={"q1": G["PROJECT"]},
                     owed=[owed_question(2, S, n2)], calls=[{"callId": "toolu_v122", "result": "Added q2."}])),
       {"ok": True, "effects": fx(result="Added q2.", owed=1)}, surface=False)

# ------------------------------------------------------------------ settle

S = session(13)
before = rec(S, record(S, 4, 3, 0, [q_auth(1), q_ship(2)], calls=[{"callId": "toolu_s01", "result": "Added q2."}]))
vector("settle-recorded", "settle of a call that committed (its answer lost): the recorded result, nothing changed",
       13, ev("settle", call={"callId": "toolu_s01"}), before, before, {"ok": True, "effects": fx(result="Added q2.")})

S = session(14)
STAGE = staged(S, "toolu_s02", {"call.json": {"asker": "main", "entries": [{"file": "entry-1.json",
                                                                             "captures": []}]},
                                "entry-1.json": entry(SHIP, options=YES_NO)})
vector("settle-forecloses", "settle of a call with no outcome: the id joins calls as foreclosed, so its step, should "
       "it run late, commits nothing; the staging stays until acknowledged", 14,
       ev("settle", call={"callId": "toolu_s02"}),
       {**rec(S, record(S, 4, 2, 0, [q_auth(1)])), **STAGE},
       {**rec(S, record(S, 5, 2, 0, [q_auth(1)], calls=[{"callId": "toolu_s02", "foreclosed": True}])), **STAGE},
       {"ok": True, "effects": fx(foreclosed=True)})

S = session(15)
STAGE = staged(S, "toolu_s03", {"call.json": {"asker": "main", "entries": [{"file": "entry-1.json",
                                                                             "captures": []}]},
                                "entry-1.json": entry(SHIP, options=YES_NO)})
before = {**rec(S, record(S, 5, 2, 0, [q_auth(1)], calls=[{"callId": "toolu_s03", "foreclosed": True}])), **STAGE}
vector("call-after-settle", "the call's own step running after settle foreclosed it: it commits nothing and answers "
       "foreclosed", 15, ev("call", call={"callId": "toolu_s03"}), before, before,
       {"ok": True, "effects": fx(foreclosed=True)})

# ------------------------------------------------------------------ landed, reroute, the acknowledgement, agents

S = session(16)
T1 = "2026-11-24T09:50:00.000Z"
qa, qs = q_auth(1), q_ship(2)
ka = L("page-1601a001", "answer", "page", "2026-11-24T09:49:00.000Z", id="q1", revision=1, picks=["OAuth"])
ks = L("page-1601a002", "answer", "page", "2026-11-24T09:49:30.000Z", id="q2", revision=1, picks=["No"])
oa, os_ = answer_out(ka, qa, T1), answer_out(ks, qs, T1)
cl = {"q1": closed_answered(qa, ka, T1), "q2": closed_answered(qs, ks, T1)}
vs = {ka["key"]: V("applied", "answer", T1, id="q1"), ks["key"]: V("applied", "answer", T1, id="q2")}
vector("landed", "landed: a key pending leaves pending and its question has deliveredAt; a key that is not pending "
       "is left alone", 16, ev("landed", keys=[ka["key"], "page-16010bad"]),
       rec(S, record(S, 6, 3, offset(ka, ks), [], [oa, os_], cl, vs, 5), [ka, ks]),
       rec(S, record(S, 7, 3, offset(ka, ks), [], [os_], dict(cl, q1=dict(cl["q1"], deliveredAt=NOW)), vs, 5),
           [ka, ks]),
       {"ok": True, "effects": fx(verdicts={ka["key"]: vs[ka["key"]]})})

S = session(17)
qr = q_ship(1, asker=REVIEWER)
kr = L("page-1701a001", "answer", "page", "2026-11-24T09:49:00.000Z", id="q1", revision=1, picks=["Yes"])
o_taken = answer_out(kr, qr, T1, recipient={"agentId": "a1b2c3"}, taken=True)
cl = {"q1": closed_answered(qr, kr, T1)}
vs = {kr["key"]: V("applied", "answer", T1, id="q1")}
vector("reroute", "reroute: an outcome a subagent's send did not take goes to the main conversation", 17,
       ev("reroute", keys=[kr["key"]]),
       rec(S, record(S, 3, 2, offset(kr), [], [o_taken], cl, vs, 3), [kr]),
       rec(S, record(S, 4, 2, offset(kr), [], [dict(o_taken, recipient="main", taken=False)], cl, vs, 3), [kr]),
       {"ok": True, "effects": fx(verdicts={kr["key"]: vs[kr["key"]]})})

S = session(18)
A1 = staged(S, "toolu_a1", {"call.json": {"asker": "main", "entries": [], "withdraw": ["q9"]}})
A2 = staged(S, "toolu_a2", {"call.json": {"asker": "main", "entries": [], "withdraw": ["q8"]}})
calls = [{"callId": "toolu_a1", "result": "Nothing done.\nNot done: q9 is not open (never asked)."},
         {"callId": "toolu_a2", "foreclosed": True}]
vector("acked", "a step's acknowledgement: each acknowledged call leaves calls and its staging is deleted; another "
       "call's stays", 18, ev("drain", acked=["toolu_a1"]),
       {**rec(S, record(S, 7, 2, 0, [q_auth(1)], calls=calls)), **A1, **A2},
       {**rec(S, record(S, 8, 2, 0, [q_auth(1)], calls=calls[1:])), **A2},
       {"ok": True, "effects": fx()})

S = session(19)
vector("agents-ended", "the agents every step carries: a pending outcome whose subagent is no longer running goes to "
       "the main conversation", 19, ev("drain", agents={"running": ["a7c0ffee"], "direct": True}),
       rec(S, record(S, 3, 2, offset(kr), [], [o_taken], cl, vs, 3), [kr]),
       rec(S, record(S, 4, 2, offset(kr), [], [dict(o_taken, recipient="main", taken=False)], cl, vs, 3), [kr]),
       {"ok": True, "effects": fx()})

S = session(28)
o_sent = dict(o_taken, taken=False)
vector("sent", "sent (N29): an outcome the engine took for its subagent's queue is marked sent, its recipient kept and "
       "`taken` false, and stays pending, in no envelope; a key that is not a taken subagent's is left alone", 28,
       ev("sent", keys=[kr["key"], "page-28010bad"]),
       rec(S, record(S, 3, 2, offset(kr), [], [o_taken], cl, vs, 3), [kr]),
       rec(S, record(S, 4, 2, offset(kr), [], [o_sent], cl, vs, 3), [kr]),
       {"ok": True, "effects": fx(verdicts={kr["key"]: vs[kr["key"]]})})

S = session(29)
vector("sent-agents-running", "a sent outcome while its subagent runs: the `agents` rule keeps it the subagent's", 29,
       ev("drain", agents={"running": ["a1b2c3"], "direct": True}),
       rec(S, record(S, 3, 2, offset(kr), [], [o_sent], cl, vs, 3), [kr]),
       # Nothing to change: the drain writes nothing, its seq stays.
       rec(S, record(S, 3, 2, offset(kr), [], [o_sent], cl, vs, 3), [kr]),
       {"ok": True, "effects": fx()})

S = session(20)
q1r, q2x = q_auth(1, asker=REVIEWER), q_ship(2, asker=EXPLORER)
a1 = L("page-2001a001", "answer", "page", "2026-11-24T09:59:00.000Z", id="q1", revision=1, picks=["OAuth"])
a2 = L("page-2001a002", "answer", "page", "2026-11-24T09:59:01.000Z", id="q2", revision=1, picks=["No"])
outs = [answer_out(a1, q1r, NOW, recipient={"agentId": "a1b2c3"}, taken=True), answer_out(a2, q2x, NOW)]
vs = {a1["key"]: V("applied", "answer", NOW, id="q1"), a2["key"]: V("applied", "answer", NOW, id="q2")}
cl = {"q1": closed_answered(q1r, a1, NOW), "q2": closed_answered(q2x, a2, NOW)}
vector("recipient-running", "an answer's recipient: the subagent that asked when it is running and reachable "
       "directly (taken); the main conversation for one not running", 20,
       ev("drain", agents={"running": ["a1b2c3"], "direct": True}, keys=[a1["key"], a2["key"]]),
       rec(S, record(S, 2, 3, 0, [q1r, q2x]), [a1, a2]),
       rec(S, record(S, 3, 3, offset(a1, a2), [], outs, cl, vs, 5,
                     [owed_answered(3, S, q1r, a1), owed_answered(4, S, q2x, a2)]), [a1, a2]),
       {"ok": True, "effects": fx([a1["key"], a2["key"]], verdicts=vs, owed=2)})

S = session(21)
outs = [answer_out(a1, q1r, NOW), answer_out(a2, q2x, NOW)]
vector("recipient-indirect", "an answer's recipient when a subagent cannot be reached directly: the main "
       "conversation, the asker running or not", 21,
       ev("drain", agents={"running": ["a1b2c3", "a7c0ffee"], "direct": False}),
       rec(S, record(S, 2, 3, 0, [q1r, q2x]), [a1, a2]),
       rec(S, record(S, 3, 3, offset(a1, a2), [], outs, cl, vs, 5,
                     [owed_answered(3, S, q1r, a1), owed_answered(4, S, q2x, a2)]), [a1, a2]),
       {"ok": True, "effects": fx([a1["key"], a2["key"]], owed=2)})

# ------------------------------------------------------------------ start

S = session(22)
qa, qr, qe = q_auth(1), q_ship(2, asker=REVIEWER), q_empty(3)
ka = L("page-2201a001", "answer", "page", "2026-11-24T09:40:00.000Z", id="q1", revision=1, picks=["OAuth"])
kr = L("page-2201a002", "answer", "page", "2026-11-24T09:41:00.000Z", id="q2", revision=1, picks=["Yes"])
T1 = "2026-11-24T09:42:00.000Z"
oa, orr = answer_out(ka, qa, T1), answer_out(kr, qr, T1, recipient={"agentId": "a1b2c3"}, taken=True)
cl = {"q1": closed_answered(qa, ka, T1), "q2": closed_answered(qr, kr, T1)}
vs = {ka["key"]: V("applied", "answer", T1, id="q1"), kr["key"]: V("applied", "answer", T1, id="q2")}
STAGE = {**staged(S, "toolu_x1", {"call.json": {"asker": "main", "entries": [], "withdraw": ["q7"]}}),
         **staged(S, "start-0001", {"ask-1.json": {"callId": "toolu_q", "askedAt": T1, "questions": []}})}
CONTEXT = "\n".join([
    "[sheet v1] Your question sheet, after a resume.",
    'Open: q3 (revision 1) "Empty state" — "What should the empty state say?" No options: answered in text.',
    'Answered, the answer not yet delivered to you: q1 (revision 1) "Auth method" — "Which auth method should the '
    'login use?" Options: 1. OAuth; 2. Passkeys; 3. Magic link.',
    'Answered, the answer not yet delivered to you: q2 (revision 1), asked by the subagent reviewer (a1b2c3) '
    '"Migration" — "Ship the migration today?" Options: 1. Yes; 2. No.',
    "New ids continue from q4."])
vector("start-existing", "a start on a record that exists: calls forgotten and every call's staging, and an earlier "
       "start's, made unavailable; every pending outcome owed across a stop and the main conversation's; the "
       "context names what is open and what is owed; what it found kept under its nonce for its retry",
       22, ev("start", agents={"running": ["a1b2c3"], "direct": True},
              start={"source": "resume", "nonce": "0002", "today": {"definite": False, "asks": []}}),
       {**rec(S, record(S, 9, 4, offset(ka, kr), [qe], [oa, orr], cl, vs, 6,
                        calls=[{"callId": "toolu_x1", "result": "Nothing done.\nNot done: q7 is not open (never "
                                                                "asked)."}]), [ka, kr]), **STAGE},
       {**rec(S, record(S, 10, 4, offset(ka, kr), [qe], [dict(oa, acrossStop=True),
                                                         dict(orr, recipient="main", taken=False, acrossStop=True)],
                        cl, vs, 6), [ka, kr]),
        **receipt(S, "0002")},
       {"ok": True, "effects": fx(start=started([ka["key"], kr["key"]]), context=CONTEXT)})

S = session(23)
ASK = {"callId": "toolu_f1", "askedAt": "2026-11-24T09:00:00.000Z",
       "questions": [{"question": SHIP, "header": "Migration", "options": [opt("Yes", "Now."), opt("No", "Later.")],
                      "multiSelect": False}]}
FORK = ("[sheet v1] This conversation is a copy: its question sheet starts empty. Questions asked before the copy "
        "belong to the conversation it was copied from, and their answers will not come here; ask again what you "
        "still need. New ids start at q12.")
vector("start-fork", "a fork's first start: a new record taking the floor and import.never, so today's asks the event "
       "carries are not imported, now or later; the context says the sheet starts empty and where ids start; its own "
       "staged asks kept for its retry", 23,
       ev("start", start={"source": "fork", "floor": 11, "nonce": "0001", "today": {"definite": True,
                                                                   "asks": [{"file": "start-0001/ask-1.json"}]}}),
       staged(S, "start-0001", {"ask-1.json": ASK}),
       {**rec(S, record(S, 1, 12, 0, log_next=1, projects={}, never=True)), **staged(S, "start-0001", {"ask-1.json": ASK}),
        **receipt(S, "0001", "fork")},
       {"ok": True, "effects": fx(start=started(empty="fork"), context=FORK)})

S = session(24)
LOST = ("[sheet v1] The question sheet's record was not found, so the sheet starts empty; questions asked earlier "
        "are no longer open. New ids start at q8.")
vector("start-lost", "a resume whose conversation holds the sheet's ids (a floor) and whose record is gone: a new "
       "record from the floor, and the context says so", 24,
       ev("start", start={"source": "resume", "floor": 7, "nonce": "0001", "today": {"definite": True, "asks": []}}),
       {}, {**rec(S, record(S, 1, 8, 0, log_next=1, projects={})), **receipt(S, "0001", "lost")},
       {"ok": True, "effects": fx(start=started(empty="lost"), context=LOST)})

S = session(25)
qi = question("q1", "Which rollout gate?", "2026-11-22T18:00:00.000Z", "toolu_A", [opt("Every gate"), opt("No gate")],
              "Gate", imported={"callId": "toolu_A", "index": 0})
ASK_A = {"callId": "toolu_A", "askedAt": "2026-11-22T18:00:00.000Z",
         "questions": [{"question": "Which rollout gate?", "header": "Gate",
                        "options": [opt("Every gate"), opt("No gate")], "multiSelect": False}]}
ASK_B = ('{"callId": "toolu_B", "askedAt": "2026-11-23T08:00:00.000Z", "questions": ['
         '{"question": "Which screens get the new layout?", "header": "Screens \\udc00", "options": '
         '[{"label": "Home", "description": "The landing screen.", "preview": "## Home"}, {"label": "Settings"}], '
         '"multiSelect": true}, {"question": "Anything to add?", "options": []}]}\n')
qb1 = question("q2", "Which screens get the new layout?", "2026-11-23T08:00:00.000Z", "toolu_B",
               [opt("Home", "The landing screen.", preview="## Home"), opt("Settings")], "Screens �", multi=True,
               imported={"callId": "toolu_B", "index": 0})
qb2 = question("q3", "Anything to add?", "2026-11-23T08:00:00.000Z", "toolu_B",
               imported={"callId": "toolu_B", "index": 1})
CONTEXT = "\n".join([
    "[sheet v1] Your question sheet, after a resume.",
    'Open: q1 (revision 1) "Gate" — "Which rollout gate?" Options: 1. Every gate; 2. No gate.',
    'Open: q2 (revision 1) "Screens �" — "Which screens get the new layout?" Options: 1. Home; 2. Settings.',
    'Open: q3 (revision 1) — "Anything to add?" No options: answered in text.',
    'Moved onto the sheet from the earlier question tool: q2 "Which screens get the new layout?" (call toolu_B, '
    'question 1), q3 "Anything to add?" (call toolu_B, question 2).',
    "New ids continue from q4."])
vector("start-import", "a start's import of today's asks, read definitely: an ask already imported is not imported "
       "again; a new one becomes one question for each of its questions, kept as asked (a preview on a multi-select "
       "question), a lone surrogate written as U+FFFD; the log owed a question for each; the context tells it", 25,
       ev("start", start={"source": "resume", "nonce": "0002", "today": {"definite": True, "asks": [
           {"file": "start-0002/ask-1.json"}, {"file": "start-0002/ask-2.json"}]}}),
       {**rec(S, record(S, 3, 2, 0, [qi], log_next=2, imports={"toolu_A": ["q1"]})),
        **staged(S, "start-0002", {"ask-1.json": ASK_A, "ask-2.json": ASK_B})},
       {**rec(S, record(S, 4, 4, 0, [qi, qb1, qb2], log_next=4, projects={"q1": G["PROJECT"]},
                        owed=[owed_question(2, S, qb1), owed_question(3, S, qb2)],
                        imports={"toolu_A": ["q1"], "toolu_B": ["q2", "q3"]})),
        **staged(S, "start-0002", {"ask-1.json": ASK_A, "ask-2.json": ASK_B}),
        **receipt(S, "0002", imported=[{"callId": "toolu_B", "ids": ["q2", "q3"]}])},
       {"ok": True, "effects": fx(start=started(imported=[{"callId": "toolu_B", "ids": ["q2", "q3"]}]),
                                  context=CONTEXT, owed=2)})

S = session(26)
vector("start-indefinite", "a start whose read of today's asks was not definite: nothing imported and nothing "
       "recorded, so the next start reads again; the floor raises a record that has assigned no id; a start with no "
       "nonce (a shell's) is always new: its receipt keeps only the count of starts", 26,
       ev("start", start={"source": "resume", "floor": 5, "today": {"definite": False, "asks": [ASK_A]}}),
       rec(S, record(S, 1, 1, 0, log_next=1, projects={})),
       {**rec(S, record(S, 2, 6, 0, log_next=1, projects={})), **receipt(S)},
       {"ok": True, "effects": fx(start=started(), context="")})

# ------------------------------------------------------------------ a compaction's context; no record

S = session(27)
qa = q_auth(1, revision=2)
qx = question("q2", "Which cache?", "2026-11-23T09:05:00.000Z", "toolu_01Cach", [], asker=EXPLORER)
CONTEXT = "\n".join([
    "[sheet v1] Your question sheet, after a compaction.",
    'Open: q1 (revision 2) "Auth method" — "Which auth method should the login use?" Options: 1. OAuth; 2. Passkeys; '
    '3. Magic link.',
    'Open: q2 (revision 1), asked by the subagent explorer (a7c0ffee) — "Which cache?" No options: answered in text.',
    "New ids continue from q3."])
before = rec(S, record(S, 4, 3, 0, [qa, qx]))
vector("drain-context", "a drain after a compaction composes I10's context: each open question with its revision, "
       "asker, header, text and labels in order, and where ids continue", 27, ev("drain", context="compact"),
       before, before, {"ok": True, "effects": fx(context=CONTEXT)})

vector("no-record", "any event but start on a session with no record answers no-record and makes none", 28,
       ev("drain"), {}, {}, {"ok": False, "code": "no-record"})


# ------------------------------------------------------------------ a moved conversation (MAWS's C8, §T3)
#
# X keeps or stores a record, Y is a session X's transcript's last continued-in row names, Z is Y's own successor, W a
# record's storage session where X is the stepping session. A transcript's text is what the engine writes: a turn,
# then the row (answer 1 of the continued session's rig: {type, timestamp, sessionId, continuedInSessionId}).


def moved_session(hop, n):
    return "5eed0000-0000-4000-8000-000000000%d%02d" % (6 + hop, n) if n < 100 else \
        "5eed0000-0000-4000-8000-00000000%dc%02d" % (6 + hop, n - 100)


ROW_AT = "2026-11-24T09:58:00.000Z"
READ_AT = "2026-11-24T09:59:00.000Z"


def transcript(sess, to=None):
    """A transcript's text: one turn of the session's, then, with `to`, the row that names its successor."""
    rows = [{"type": "user", "message": {"role": "user", "content": "go on"}, "uuid": "u-" + sess[-4:],
             "sessionId": sess}]
    if to is not None:
        rows.append({"type": "continued-in", "timestamp": ROW_AT, "sessionId": sess, "continuedInSessionId": to})
    return "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)


def row_at(sess):
    """The byte offset of the row's line in transcript(sess, ...)."""
    return len(transcript(sess).encode())


def pointer(keeper, storage):
    return {"sheet/.keepers/%s" % keeper: storage + "\n"}


def kept_by(keeper, gen=1, former=None, fell=None):
    out = {}
    if keeper is not None:
        out.update(keeper=keeper, keeperGen=gen)
    if former:
        out["formerKeepers"] = list(former)
    if fell is not None:
        out["fallback"] = fell
    return out


def fell_to(successor, why="today", at="2026-11-24T09:50:00.000Z"):
    return {"successor": successor, "at": at, "why": why}


def not_keeper(keeper, gen=1):
    return {"ok": False, "code": "not-keeper", "keeper": keeper, "keeperGen": gen}


def fell_back(successor):
    return {"ok": False, "code": "fell-back", "successor": successor}


def stale(rec_, gen):
    return {"ok": False, "code": "stale", "record": rec_, "keeperGen": gen}


CELL_CALL = {"callId": "toolu_cell", "asker": "main", "entries": [], "withdraw": []}
CELL_EVENTS = {
    "start": ev("start", start={"source": "resume"}),
    "start-move": ev("start", start={"source": "fork", "move": True}),
    "drain": ev("drain"),
    "call": ev("call", call=CELL_CALL),
    "settle": ev("settle", call={"callId": "toolu_cell"}),
    "landed": ev("landed", keys=[]),
    "reroute": ev("reroute", keys=[]),
    "cleared": ev("cleared", keys=[]),
    "fallback": ev("fallback", readAt=READ_AT, searched=[], landed=[]),
    "sent": ev("sent", keys=[]),
}
COVERS = {
    "keeper-unmoved": "S keeps a record no move touched (its own)",
    "keeper-kept": "S keeps another session's record, by its pointer",
    "keeper-fell-back": "S is the session a record that fell back names its keeper (here its storage session)",
    "predecessor-kept": "S is the storage session of a record another keeps",
    "predecessor-fell-back": "S is the storage session of a record another kept before it fell back",
    "none": "S has no record and no pointer",
}


def cell(event, column, n, answer, before, after, sess, transcripts=None, why=""):
    vector("cell-%s-%s" % (event, column), "the table's cell (%s, %s): %s%s" % (
        event, column, COVERS[column], "; " + why if why else ""), n, CELL_EVENTS[event], before, after, answer,
        sess=sess, transcripts=transcripts)


n = 40
for event in CELL_EVENTS:
    X, Y, Z, W = session(n), moved_session(1, n), moved_session(2, n), moved_session(3, n)
    unmoved = rec(X, record(X, 3, 1, 0))
    kept = {**rec(X, record(X, 4, 1, 0, keeper=kept_by(Y))), **pointer(Y, X)}
    fellback = rec(X, record(X, 5, 1, 0, keeper=kept_by(None, fell=fell_to(Y))))
    fell_after = {**rec(X, record(X, 6, 1, 0, keeper=kept_by(Y, fell=fell_to(Z, "asked")))), **pointer(Y, X)}
    ok = {"ok": True, "effects": fx()}
    moved_from_x = {X: transcript(X, Y)}

    # keeper · unmoved: S is X, with its own record
    if event == "start":
        cell(event, "keeper-unmoved", n, {"ok": True, "effects": fx(start=started(), context="")}, unmoved,
             {**unmoved, **receipt(X)}, X, why="a start, its receipt fenced")
    elif event == "start-move":
        W_rec = rec(W, record(W, 3, 1, 0))
        after = {**rec(W, record(W, 4, 1, 0, keeper=kept_by(X))), **pointer(X, W),
                 **receipt(X, adopted={"record": W, "from": W, "keeperGen": 1})}
        cell(event, "keeper-unmoved", n,
             {"ok": True, "effects": fx(start=dict(started(), adopted={"record": W, "from": W, "keeperGen": 1}),
                                        context="")},
             {**unmoved, **W_rec}, after, X, {W: transcript(W, X)},
             "W's transcript's last row names X and X's own record is empty: X adopts W's record, and its own "
             "record and staging go")
    elif event == "fallback":
        qx = asked("q1", SHIP, "toolu_own", YES_NO, "Migration")
        own = rec(X, record(X, 4, 2, 0, [qx], projects={"q1": G["PROJECT"]}))
        W_rec = rec(W, record(W, 3, 1, 0))
        cell(event, "keeper-unmoved", n,
             {"ok": True, "fallback": {"record": W, "why": "asked", "withdrew": [], "notDelivered": []}},
             {**own, **W_rec}, {**own, **rec(W, record(W, 4, 1, 0, keeper=kept_by(None, fell=fell_to(X, "asked", NOW))))},
             X, {W: transcript(W, X)}, "W's transcript's last row names X, whose own record holds a question it "
             "asked: W's record falls back to X")
    else:
        after = unmoved
        answer = ok
        if event == "call":
            after = rec(X, record(X, 4, 1, 0, calls=[{"callId": "toolu_cell", "result": "Nothing done."}]))
            answer = {"ok": True, "effects": fx(result="Nothing done.")}
        elif event == "settle":
            after = rec(X, record(X, 4, 1, 0, calls=[{"callId": "toolu_cell", "foreclosed": True}]))
            answer = {"ok": True, "effects": fx(foreclosed=True)}
        cell(event, "keeper-unmoved", n, answer, unmoved, after, X, why="as before C8")
    n += 1

    # keeper · kept: S is Y, keeping X's record by its pointer
    X, Y = session(n), moved_session(1, n)
    kept = {**rec(X, record(X, 4, 1, 0, keeper=kept_by(Y))), **pointer(Y, X)}
    if event in ("start", "start-move"):
        cell(event, "keeper-kept", n, {"ok": True, "effects": fx(start=started(), context="")}, kept,
             {**kept, **receipt(Y)}, Y, {X: transcript(X, Y)},
             "a start of the keeper" + (": X's row names Y, whose record it already is, so nothing is adopted again"
                                        if event == "start-move" else ""))
    elif event == "fallback":
        cell(event, "keeper-kept", n, {"ok": False, "code": "kept"}, kept, kept, Y, {X: transcript(X, Y)},
             "Y keeps the record X's row names it the successor of")
    else:
        after, answer = kept, ok
        if event == "call":
            after = {**rec(X, record(X, 5, 1, 0, calls=[{"callId": "toolu_cell", "result": "Nothing done."}],
                                     keeper=kept_by(Y))), **pointer(Y, X)}
            answer = {"ok": True, "effects": fx(result="Nothing done.")}
        elif event == "settle":
            after = {**rec(X, record(X, 5, 1, 0, calls=[{"callId": "toolu_cell", "foreclosed": True}],
                                     keeper=kept_by(Y))), **pointer(Y, X)}
            answer = {"ok": True, "effects": fx(foreclosed=True)}
        cell(event, "keeper-kept", n, answer, kept, after, Y, why="the keeper's step on the record it keeps")
    n += 1

    # keeper · fell back: S is X, whose record fell back to Y
    X, Y = session(n), moved_session(1, n)
    fellback = rec(X, record(X, 5, 1, 0, keeper=kept_by(None, fell=fell_to(Y))))
    if event == "fallback":
        cell(event, "keeper-fell-back", n, {"ok": False, "code": "no-move"}, fellback, fellback, X,
             why="no record's keeper names X")
    else:
        cell(event, "keeper-fell-back", n, fell_back(Y), fellback, fellback, X, why="refused, nothing written")
    n += 1

    # predecessor · kept: S is X, its record kept by Y
    X, Y = session(n), moved_session(1, n)
    kept = {**rec(X, record(X, 4, 1, 0, keeper=kept_by(Y))), **pointer(Y, X)}
    if event == "fallback":
        cell(event, "predecessor-kept", n, {"ok": False, "code": "no-move"}, kept, kept, X, {X: transcript(X, Y)},
             "no record's keeper names X")
    else:
        cell(event, "predecessor-kept", n, not_keeper(Y), kept, kept, X, {X: transcript(X, Y)},
             "refused, nothing written")
    n += 1

    # predecessor · fell back: S is X, its record kept by Y, then fallen back to Z
    X, Y, Z = session(n), moved_session(1, n), moved_session(2, n)
    fell_after = {**rec(X, record(X, 6, 1, 0, keeper=kept_by(Y, fell=fell_to(Z, "asked")))), **pointer(Y, X)}
    if event == "fallback":
        cell(event, "predecessor-fell-back", n, {"ok": False, "code": "no-move"}, fell_after, fell_after, X,
             why="no record's keeper names X")
    else:
        cell(event, "predecessor-fell-back", n, not_keeper(Y), fell_after, fell_after, X,
             why="refused not-keeper before fell-back, nothing written")
    n += 1

    # none: S is Y, with no record and no pointer
    Y, W = moved_session(1, n), moved_session(3, n)
    if event == "start":
        cell(event, "none", n, {"ok": True, "effects": fx(start=started(), context="")}, {},
             {**rec(Y, record(Y, 1, 1, 0, log_next=1, projects={})), **receipt(Y)}, Y, why="a new record")
    elif event == "start-move":
        W_rec = rec(W, record(W, 3, 1, 0))
        cell(event, "none", n,
             {"ok": True, "effects": fx(start=dict(started(), adopted={"record": W, "from": W, "keeperGen": 1}),
                                        context="")},
             W_rec, {**rec(W, record(W, 4, 1, 0, keeper=kept_by(Y))), **pointer(Y, W),
                     **receipt(Y, adopted={"record": W, "from": W, "keeperGen": 1})},
             Y, {W: transcript(W, Y)}, "W's transcript's last row names Y: Y adopts W's record and makes none")
    elif event == "fallback":
        W_rec = rec(W, record(W, 3, 1, 0))
        cell(event, "none", n, {"ok": False, "code": "not-due"}, W_rec, W_rec, Y, {W: transcript(W, Y)},
             "W's transcript's last row names Y, which holds nothing of its own: adoption is due, not the fallback")
    else:
        cell(event, "none", n, {"ok": False, "code": "no-record"}, {}, {}, Y, why="only a start makes a record")
    n += 1

# ------------------------------------------------------------------ the fence's third refusal; a held outcome

X, Y = session(100), moved_session(1, 100)
before = rec(X, record(X, 3, 1, 0))
vector("stale-record", "a keeper's event that names another record than the one it keeps: stale, naming the record "
       "and its generation, nothing changed", 100, ev("drain", record=Y, keeperGen=0), before, before,
       stale(X, 0), sess=X)
X, Y = session(101), moved_session(1, 101)
before = {**rec(X, record(X, 4, 1, 0, keeper=kept_by(Y))), **pointer(Y, X)}
vector("stale-generation", "a keeper's event that names the generation before its record's: stale", 101,
       ev("landed", keys=[], record=X, keeperGen=0), before, before, stale(X, 1), sess=Y)
vector("fenced-current", "a keeper's event that names its record and generation: a step as any", 101,
       ev("drain", record=X, keeperGen=1), before, before, {"ok": True, "effects": fx()}, sess=Y)

X, Y = session(102), moved_session(1, 102)
q2 = q_ship(2)
k2 = L("page-0102a002", "answer", "page", "2026-11-24T09:40:00.000Z", id="q2", revision=1, picks=["Yes"])
T1 = "2026-11-24T09:41:00.000Z"
o2 = dict(answer_out(k2, q2, T1, across=True), seam=1)
before = {**rec(X, record(X, 6, 3, offset(k2), [q_auth(1)], [o2], {"q2": closed_answered(q2, k2, T1)},
                          {k2["key"]: V("applied", "answer", T1, id="q2")}, keeper=kept_by(Y)), [k2]),
          **pointer(Y, X)}
vector("seam-told", "while the record holds an outcome held since the current generation's keeper change, every step "
       "says where the evidence is: the keeper before's transcript and the offset of the row that names the keeper "
       "(its keys, at most 200, and their count); the outcome is in no ready envelope", 102,
       ev("drain", record=X, keeperGen=1), before, before,
       {"ok": True, "effects": fx(seam={"transcript": "{PROJECTS}/%s.jsonl" % X, "end": row_at(X), "keys": [k2["key"]],
                                        "count": 1})}, sess=Y, transcripts={X: transcript(X, Y)})

# ------------------------------------------------------------------ adoption, again and held back

X, Y = session(103), moved_session(1, 103)
q4 = question("q4", CACHE, "2026-11-24T09:50:00.000Z", "toolu_01Cach0103", YES_NO, "Cache key", asker=REVIEWER)
k4 = L("page-0103a004", "answer", "page", "2026-11-24T09:55:00.000Z", id="q4", revision=1, picks=["Yes"])
T2 = "2026-11-24T09:56:00.000Z"
o4 = answer_out(k4, q4, T2, recipient={"agentId": "a1b2c3"}, taken=True)
ADOPTED = {"record": X, "from": X, "keeperGen": 1}
before = {**rec(X, record(X, 7, 5, offset(k4), [], [o4], {"q4": closed_answered(q4, k4, T2)},
                          {k4["key"]: V("applied", "answer", T2, id="q4")}, keeper=kept_by(Y)), [k4]),
          **pointer(Y, X), **receipt(Y, "n0001", adopted=ADOPTED, started=NOW_MS - 60000)}
vector("adopt-again", "the adopting start ordered again under its nonce (its answer was lost), after a subagent's answer "
       "was accepted in between: it answers the adoption again and does nothing a start does (the answer stays its "
       "subagent's, the receipt as it was)", 103,
       ev("start", agents={"running": ["a1b2c3"], "direct": True}, start={"source": "fork", "move": True,
                                                                         "nonce": "n0001"}),
       before, before,
       {"ok": True, "effects": fx(start=dict(started([k4["key"]]), adopted=ADOPTED), context="")}, sess=Y,
       transcripts={X: transcript(X, Y)})

X, Y = session(104), moved_session(1, 104)
before = rec(X, record(X, 3, 2, 0, [q_auth(1)]))
FORK_LINE = ("[sheet v1] This conversation is a copy: its question sheet starts empty. Questions asked before the copy "
             "belong to the conversation it was copied from, and their answers will not come here; ask again what you "
             "still need.")
UNMARKED = {"sheet/surfaces/standin.json": SURFACE["sheet/surfaces/standin.json"]}
vector("adopt-waits-for-a-surface", "a start that asks for a move while a surface that does not read keepers is alive "
       "(its registration has no marker): nothing is adopted, and the start goes on as a fork's", 104,
       ev("start", start={"source": "fork", "move": True}), before,
       {**before, **rec(Y, record(Y, 1, 1, 0, log_next=1, projects={}, never=True)), **receipt(Y, None, "fork")},
       {"ok": True, "effects": fx(start=started(empty="fork"), context=FORK_LINE)}, sess=Y, surface=UNMARKED,
       transcripts={X: transcript(X, Y)})
vector("fallback-waits-for-a-surface", "the fallback, due, while a surface that does not read keepers is alive: waits, "
       "naming it, and nothing written", 104,
       ev("fallback", readAt=READ_AT, searched=[], landed=[]),
       {**before, **rec(Y, record(Y, 2, 2, 0, [asked("q1", SHIP, "toolu_own", YES_NO, "Migration")],
                                  projects={"q1": G["PROJECT"]}))},
       {**before, **rec(Y, record(Y, 2, 2, 0, [asked("q1", SHIP, "toolu_own", YES_NO, "Migration")],
                                  projects={"q1": G["PROJECT"]}))},
       {"ok": False, "code": "waits", "why": "the surface standin does not read keepers"}, sess=Y, surface=UNMARKED,
       transcripts={X: transcript(X, Y)})

# ------------------------------------------------------------------ the fallback: covered, and again

X, Y = session(105), moved_session(1, 105)
q2 = q_ship(2)
k2 = L("page-0105a002", "answer", "page", "2026-11-24T09:40:00.000Z", id="q2", revision=1, picks=["Yes"])
T1 = "2026-11-24T09:41:00.000Z"
o2 = answer_out(k2, q2, T1)
own_y = rec(Y, record(Y, 2, 2, 0, [asked("q1", SHIP, "toolu_own", YES_NO, "Migration")],
                      projects={"q1": G["PROJECT"]}))
before = {**rec(X, record(X, 6, 3, offset(k2), [q_auth(1)], [o2], {"q2": closed_answered(q2, k2, T1)},
                          {k2["key"]: V("applied", "answer", T1, id="q2")}), [k2]), **own_y}
vector("fallback-not-covered", "the fallback whose searched keys leave out one accepted before readAt: refused "
       "not-covered, nothing written (no old key is marked unsearched)", 105,
       ev("fallback", readAt=READ_AT, searched=[], landed=[]), before, before,
       {"ok": False, "code": "not-covered"}, sess=Y, transcripts={X: transcript(X, Y)})

X, Y = session(106), moved_session(1, 106)
q2 = q_ship(2)
k2 = L("page-0106a002", "answer", "page", "2026-11-24T09:40:00.000Z", id="q2", revision=1, picks=["Yes"])
T1, T3 = "2026-11-24T09:41:00.000Z", "2026-11-24T09:59:30.000Z"
o2 = dict(answer_out(k2, q2, T1), notDelivered={"at": T3, "successor": Y})
cl = {"q1": dict(closed_other(q_auth(1), "withdrawn", T3), reason="moved"), "q2": closed_answered(q2, k2, T1)}
own_y = rec(Y, record(Y, 2, 2, 0, [asked("q1", SHIP, "toolu_own", YES_NO, "Migration")],
                      projects={"q1": G["PROJECT"]}))
before = {**rec(X, record(X, 7, 3, offset(k2), [], [o2], cl, {k2["key"]: V("applied", "answer", T1, id="q2")},
                          keeper=kept_by(None, fell=fell_to(Y, "asked", T3))), [k2]), **own_y}
vector("fallback-again", "the fallback ordered again (its answer lost) on the record that fell back to Y: the same "
       "answer, read from the record, nothing written", 106,
       ev("fallback", readAt=READ_AT, searched=[k2["key"]], landed=[]), before, before,
       {"ok": True, "fallback": {"record": X, "why": "asked", "withdrew": ["q1"], "notDelivered": [k2["key"]]}},
       sess=Y, transcripts={X: transcript(X, Y)})
vector("cell-start-move-none-no-row", "a start that asks for a move where no record's keeper names it (a /fork, a "
       "copy): a start as any, a new record", 107, ev("start", start={"source": "fork", "move": True}),
       {**rec(session(107), record(session(107), 3, 2, 0, [q_auth(1)]))},
       {**rec(session(107), record(session(107), 3, 2, 0, [q_auth(1)])),
        **rec(moved_session(1, 107), record(moved_session(1, 107), 1, 1, 0, log_next=1, projects={}, never=True)),
        **receipt(moved_session(1, 107), None, "fork")},
       {"ok": True, "effects": fx(start=started(empty="fork"), context=FORK_LINE)}, sess=moved_session(1, 107),
       transcripts={session(107): transcript(session(107))})


# ------------------------------------------------------------------ a press (C10; §W4's rows)
#
# A press's line waits in the record's press.jsonl. The drain reads the inbox's unread lines, then the press file's, as
# one sequence; each row a press's line adds to §4.2's table (sminos_sheet_step's docstring) has a vector here, beside
# the ten published fixtures.

P, bound_of, question_digest, cursor = G["P"], G["bound_of"], G["question_digest"], G["cursor"]
PRESSED = "2026-11-24T08:00:00.000Z"


def prec(sess, state, lines=(), plines=(), extra=None):
    """A record's files with its press file."""
    return rec(sess, state, lines, dict({"press.jsonl": inbox(plines)}, **(extra or {})))


# the sequence: a line of today's and a press's answer to one question, unread together; the inbox's first
S = session(110)
q1, q2 = q_auth(1), q_ship(2)
a = L("page-c110a001", "answer", "page", "2026-11-24T09:58:00.000Z", id="q1", revision=1, picks=["Passkeys"])
pa = P("desk-c110a002", "answer", "desk", "2026-11-24T09:59:00.000Z", PRESSED, bound_of(q1), id="q1", revision=1,
       picks=["OAuth"])
pd = P("desk-c110d003", "dismiss", "desk", "2026-11-24T09:59:00.000Z", PRESSED, bound_of(q2), id="q2")
vs = {a["key"]: V("applied", "answer", NOW, id="q1"), pa["key"]: V("closed", "answer", NOW, id="q1", how="answered"),
      pd["key"]: V("applied", "dismiss", NOW, id="q2")}
outs = [answer_out(a, q1, NOW), dict(dismiss_out(pd, q2, NOW), press=pd["press"])]
vector("press-sequence", "§W4's sequence: the inbox's unread lines, then the press file's; a line of today's and a "
       "press's answer to one question: the act made at the Mac is applied, the press's reads closed; a press's "
       "dismissal of another question applied, its outcome keeping `press`", 110,
       ev("drain", keys=list(vs)),
       prec(S, record(S, 4, 3, 0, [q1, q2]), [a], [pa, pd]),
       prec(S, record(S, 5, 3, offset(a), [], outs,
                      {"q1": closed_answered(q1, a, NOW), "q2": closed_other(q2, "dismissed", NOW, pd["key"])}, vs, 5,
                      [owed_answered(3, S, q1, a), owed_closed(4, S, q2, "dismissed")], press=cursor(pa, pd)),
            [a], [pa, pd]),
       {"ok": True, "effects": fx([a["key"], pd["key"]], verdicts=vs, owed=2)})

# a retract in either file cancels its target in the other
S = session(111)
a2 = L("page-c111a001", "answer", "page", "2026-11-24T09:58:00.000Z", id="q2", revision=1, picks=["Yes"])
p1 = P("desk-c111a002", "answer", "desk", "2026-11-24T09:59:00.000Z", PRESSED, bound_of(q1), id="q1", revision=1,
       picks=["OAuth"])
r1 = L("page-c111r003", "retract", "page", "2026-11-24T09:58:10.000Z", target=p1["key"])
r2 = P("desk-c111r004", "retract", "desk", "2026-11-24T09:59:00.000Z", PRESSED, target=a2["key"])
vs = {p1["key"]: V("retracted", "answer", NOW, id="q1"), r1["key"]: V("retracted", "retract", NOW, target=p1["key"]),
      a2["key"]: V("retracted", "answer", NOW, id="q2"), r2["key"]: V("retracted", "retract", NOW, target=a2["key"])}
vector("press-retract-across", "retracts before anything is applied, over the whole sequence: a retract of today's "
       "names a press's answer that follows it in the press file, and a press's retract names an answer of today's in "
       "the inbox; each target retracted, nothing applied", 111, ev("drain", keys=list(vs)),
       prec(S, record(S, 3, 3, 0, [q1, q2]), [a2, r1], [p1, r2]),
       prec(S, record(S, 4, 3, offset(a2, r1), [q1, q2], verdicts=vs, press=cursor(p1, r2)), [a2, r1], [p1, r2]),
       {"ok": True, "effects": fx(verdicts=vs)})

# a key both maps hold, and a retract of today's naming a key laterVerdicts holds
S = session(112)
q1r2 = question("q1", AUTH, "2026-11-24T09:30:00.000Z", "toolu_01Auth0112", AUTH_OPTS, "Auth method", revision=2)
K = "desk-c112d001"
T0 = "2026-11-24T09:40:00.000Z"
kd = P(K, "dismiss", "desk", "2026-11-24T09:39:00.000Z", PRESSED, bound_of(q_auth(1)), id="q1")
r_old = L("page-c112r002", "retract", "page", "2026-11-24T09:45:00.000Z", target=K)
r_new = L("page-c112r003", "retract", "page", "2026-11-24T09:59:00.000Z", target=K)
stale_d = V("stale", "dismiss", T0, id="q1", current=2)
earlier = {K: V("retracted", "unseen", "2026-11-24T09:46:00.000Z", by=r_old["key"]),
           r_old["key"]: V("retracted", "retract", "2026-11-24T09:46:00.000Z", target=K)}
vr = V("too-late", "retract", NOW, target=K)
vector("press-later-first", "a key laterVerdicts holds, and verdicts too (an earlier step met a retract of today's "
       "naming it): its verdict is laterVerdicts', and a retract of today's naming it now reads too-late", 112,
       ev("drain", keys=[K, r_new["key"]]),
       prec(S, record(S, 6, 2, offset(r_old), [q1r2], verdicts=earlier, press=cursor(kd), later={K: stale_d}),
            [r_old, r_new], [kd]),
       prec(S, record(S, 7, 2, offset(r_old, r_new), [q1r2], verdicts=dict(earlier, **{r_new["key"]: vr}),
                      press=cursor(kd), later={K: stale_d}), [r_old, r_new], [kd]),
       {"ok": True, "effects": fx(verdicts={K: stale_d, r_new["key"]: vr})})

# 5c: the bound holds and a pick is no label, or two picks on a single-select question
S = session(113)
x1 = P("desk-c113a001", "answer", "desk", "2026-11-24T09:59:00.000Z", PRESSED, bound_of(q1), id="q1", revision=1,
       picks=["Maybe"])
x2 = P("desk-c113a002", "answer", "desk", "2026-11-24T09:59:00.000Z", PRESSED, bound_of(q1), id="q1", revision=1,
       picks=["OAuth", "Passkeys"])
vector("press-pick-not-label", "§W4 5c: a press's answer whose bound holds and whose pick is no label of the "
       "question, and one with two picks on a single-select question: not valid, skipped and counted, no verdict",
       113, ev("drain", keys=[x1["key"], x2["key"]]),
       prec(S, record(S, 2, 2, 0, [q1]), [], [x1, x2]),
       prec(S, record(S, 3, 2, 0, [q1], press=cursor(x1, x2, skipped=2)), [], [x1, x2]),
       {"ok": True, "effects": fx(skipped=2)})

# a press's Send of three lines: one batch, applied whole
S = session(114)
q3 = G["q_empty"](3)
BT = "desk-c114b000"
s1 = P("desk-c114a001", "answer", "desk", "2026-11-24T09:59:00.000Z", PRESSED, bound_of(q1), id="q1", revision=1,
       picks=["OAuth"], batch=BT)
s2 = P("desk-c114d002", "dismiss", "desk", "2026-11-24T09:59:00.000Z", PRESSED, bound_of(q2), id="q2", batch=BT)
s3 = P("desk-c114a003", "answer", "desk", "2026-11-24T09:59:00.000Z", PRESSED, bound_of(q3), id="q3", revision=1,
       text="Nothing waiting for you.", batch=BT)
vs = {s1["key"]: V("applied", "answer", NOW, id="q1"), s2["key"]: V("applied", "dismiss", NOW, id="q2"),
      s3["key"]: V("applied", "answer", NOW, id="q3")}
outs = [dict(answer_out(s1, q1, NOW), press=s1["press"]), dict(dismiss_out(s2, q2, NOW), press=s2["press"]),
        dict(answer_out(s3, q3, NOW), press=s3["press"])]
vector("press-batch", "a press's Send of three lines, one batch: applied whole, each outcome with the batch and "
       "`press`", 114, ev("drain", keys=list(vs)),
       prec(S, record(S, 4, 4, 0, [q1, q2, q3]), [], [s1, s2, s3]),
       prec(S, record(S, 5, 4, 0, [], outs, {"q1": closed_answered(q1, s1, NOW),
                                             "q2": closed_other(q2, "dismissed", NOW, s2["key"]),
                                             "q3": closed_answered(q3, s3, NOW)}, vs, 7,
                      [owed_answered(4, S, q1, s1), owed_closed(5, S, q2, "dismissed"), owed_answered(6, S, q3, s3)],
                      press=cursor(s1, s2, s3)), [], [s1, s2, s3]),
       {"ok": True, "effects": fx(list(vs), verdicts=vs, owed=3)})

# the press file's cursor: shorter than its offset; an unfinished write at its end; a state made beside bytes
S = session(115)
y1 = P("desk-c115d001", "dismiss", "desk", "2026-11-24T09:59:00.000Z", PRESSED, bound_of(q1), id="q1")
vector("press-cursor-short", "a press file shorter than its committed offset (an unclean stop kept its last appends "
       "from the disk, every one of them applied): read from its end, nothing applied again", 115, ev("drain"),
       prec(S, record(S, 3, 2, 0, [q1], press={"offset": 4096, "skipped": 0}), [], [y1]),
       prec(S, record(S, 4, 2, 0, [q1], press={"offset": offset(y1), "skipped": 0}), [], [y1]),
       {"ok": True, "effects": fx()})
S = session(116)
torn = '{"v":1,"key":"desk-c116d009","kind":"dis'
vector("press-cursor-torn", "an unfinished write at the press file's end: the drain stops at the last newline", 116,
       ev("drain", keys=[y1["key"]]),
       prec(S, record(S, 3, 2, 0, [q1]), [], [y1, torn]),
       prec(S, record(S, 4, 2, 0, [], [dict(dismiss_out(y1, q1, NOW), press=y1["press"])],
                      {"q1": closed_other(q1, "dismissed", NOW, y1["key"])},
                      {y1["key"]: V("applied", "dismiss", NOW, id="q1")}, 3, [owed_closed(2, S, q1, "dismissed")],
                      press=cursor(y1)), [], [y1, torn]),
       {"ok": True, "effects": fx([y1["key"]], verdicts={y1["key"]: V("applied", "dismiss", NOW, id="q1")}, owed=1)})
S = session(117)
vector("press-new-state-beside-bytes", "a start that makes a record where a press file already holds bytes (what an "
       "earlier record left): the cursor starts at the file's size, and none of it is this record's", 117,
       ev("start", start={"source": "startup"}),
       {"sheet/%s/press.jsonl" % S: inbox([y1])},
       {**rec(S, record(S, 1, 1, 0, log_next=1, projects={}, press={"offset": offset(y1), "skipped": 0})),
        "sheet/%s/press.jsonl" % S: inbox([y1]), **receipt(S)},
       {"ok": True, "effects": fx(start=started(), context="")})

# a question that has no digest: no bound meets it
S = session(118)
huge = question("q1", AUTH, "2026-11-24T09:01:00.000Z", "toolu_01Auth0118", AUTH_OPTS, "Auth method",
                revision=9007199254740992)
z = P("desk-c118d001", "dismiss", "desk", "2026-11-24T09:59:00.000Z", PRESSED,
      {"id": "q1", "revision": 9007199254740992, "digest": "0" * 64}, id="q1")
assert question_digest(huge) is None
vz = V("stale", "dismiss", NOW, id="q1", current=9007199254740992)
vector("press-no-digest", "a bound against a question that has no digest (a revision past 2^53 - 1): no bound meets "
       "it, stale", 118, ev("drain", keys=[z["key"]]),
       prec(S, record(S, 2, 2, 0, [huge]), [], [z]),
       prec(S, record(S, 3, 2, 0, [huge], press=cursor(z), later={z["key"]: vz}), [], [z]),
       {"ok": True, "effects": fx(verdicts={z["key"]: vz})})

# a move (row 11): an adopting start drains a press's line that waits in the record it adopts
Y, W = moved_session(1, 119), moved_session(3, 119)
q1w = G["question"]("q1", AUTH, "2026-11-24T09:01:00.000Z", "toolu_01Auth0119", AUTH_OPTS, "Auth method")
w1 = P("desk-c119a001", "answer", "desk", "2026-11-24T09:58:00.000Z", PRESSED, bound_of(q1w), id="q1", revision=1,
       picks=["OAuth"])
ADOPTED = {"record": W, "from": W, "keeperGen": 1}
vector("press-adopted", "a start that adopts W's record, where a press's answer waits in its press file: the keeper "
       "change first, then the drain, so the outcome is the main conversation's, owed across the stop and not held",
       119, ev("start", start={"source": "fork", "move": True}),
       prec(W, record(W, 3, 2, 0, [q1w]), [], [w1]),
       {**prec(W, record(W, 4, 2, 0, [], [dict(answer_out(w1, q1w, NOW, across=True), press=w1["press"])],
                         {"q1": closed_answered(q1w, w1, NOW)}, {w1["key"]: V("applied", "answer", NOW, id="q1")}, 3,
                         [owed_answered(2, W, q1w, w1)], keeper=kept_by(Y), press=cursor(w1)), [], [w1]),
        **pointer(Y, W), **receipt(Y, adopted=ADOPTED)},
       {"ok": True, "effects": fx([w1["key"]], owed=1, start=dict(started(), adopted=ADOPTED), context="\n".join([
           "[sheet v1] Your question sheet, after this conversation moved to a new session.",
           'Answered, the answer not yet delivered to you: q1 (revision 1) "Auth method" — "Which auth method should '
           'the login use?" Options: 1. OAuth; 2. Passkeys; 3. Magic link.',
           "New ids continue from q2."]))},
       sess=Y, transcripts={W: transcript(W, Y)})

# an adopter whose own record holds a press file with a byte in it adopts nothing (J14)
Y, W = moved_session(1, 120), moved_session(3, 120)
own = {**rec(Y, record(Y, 1, 1, 0, log_next=1, projects={})), "sheet/%s/press.jsonl" % Y: "x"}
vector("press-adopter-held", "an adopter whose own record, holding nothing, holds a press file with a byte in it: "
       "nothing is adopted and nothing detached; the start goes on as any on its own record", 120,
       ev("start", start={"source": "fork", "move": True}),
       {**own, **rec(W, record(W, 3, 2, 0, [q1w]))},
       {**own, **rec(W, record(W, 3, 2, 0, [q1w])), **receipt(Y)},
       {"ok": True, "effects": fx(start=started(), context="")}, sess=Y, transcripts={W: transcript(W, Y)})

# the fallback's drain applies a press's line and marks it not delivered
X, W = session(121), moved_session(3, 121)
qx = asked("q1", SHIP, "toolu_own", YES_NO, "Migration")
own = rec(X, record(X, 4, 2, 0, [qx], projects={"q1": G["PROJECT"]}))
f1 = P("desk-c121a001", "answer", "desk", "2026-11-24T09:58:00.000Z", PRESSED, bound_of(q1w), id="q1", revision=1,
       picks=["Passkeys"])
fo = dict(answer_out(f1, q1w, NOW), press=f1["press"], notDelivered={"at": NOW, "successor": X})
vector("press-fallback", "the fallback of W's record to X, which asked on its own: its drain applies the press's "
       "answer waiting there, and the outcome is marked not delivered", 121,
       ev("fallback", readAt=READ_AT, searched=[], landed=[]),
       {**own, **prec(W, record(W, 3, 2, 0, [q1w]), [], [f1])},
       {**own, **prec(W, record(W, 4, 2, 0, [], [fo], {"q1": closed_answered(q1w, f1, NOW)},
                                {f1["key"]: V("applied", "answer", NOW, id="q1")}, 3, [owed_answered(2, W, q1w, f1)],
                                keeper=kept_by(None, fell=fell_to(X, "asked", NOW)), press=cursor(f1)), [], [f1])},
       {"ok": True, "fallback": {"record": W, "why": "asked", "withdrew": [], "notDelivered": [f1["key"]]}},
       sess=X, transcripts={W: transcript(W, X)})


# ------------------------------------------------------------------ an option's previewFormat (version 5; C9's Track H)

# call: the marker kept only as "html", taken as "markdown" and not kept, refused without a preview; a marked preview
# on a multi-select question refused as any preview there (V9, §S4)
S = session(122)
CARD = {"label": "Card", "preview": "<!doctype html><p>A card.</p>", "previewFormat": "html"}
PLAIN = {"label": "Text", "preview": "**Nothing here yet.**"}
STAGE = staged(S, "toolu_v122", {
    "call.json": {"asker": "main", "entries": [{"file": "entry-%d.json" % n, "captures": []} for n in range(1, 5)]},
    "entry-1.json": entry(G["EMPTY_Q"], options=[CARD, dict(PLAIN, previewFormat="markdown")]),
    "entry-2.json": entry("Which card?", options=[{"label": "A", "previewFormat": "html"}, {"label": "B"}]),
    "entry-3.json": entry("Which text?", options=[{"label": "A", "previewFormat": "markdown"}]),
    "entry-4.json": entry("Which screens?", multiSelect=True, options=[CARD, {"label": "Settings"}])})
RES = ("Added q2 (entry 1).\nNot done: entry 2, an option's previewFormat needs a preview. entry 3, an option's "
       "previewFormat needs a preview. entry 4, an option's preview needs a single-select question.")
n2 = asked("q2", G["EMPTY_Q"], "toolu_v122", [CARD, PLAIN])
vector("call-preview-format", "an option's previewFormat (version 5): \"html\" with a preview kept, \"markdown\" "
       "taken and not kept, either with no preview refusing its entry alone, a marked preview on a multi-select "
       "question refused as any preview there", 122, ev("call", call={"callId": "toolu_v122"}),
       {**rec(S, record(S, 2, 2, 0, [q_auth(1)])), **STAGE},
       {**rec(S, record(S, 3, 3, 0, [q_auth(1), n2], log_next=3, projects={"q1": G["PROJECT"]},
                        owed=[owed_question(2, S, n2)], calls=[{"callId": "toolu_v122", "result": RES}])), **STAGE},
       {"ok": True, "effects": fx(result=RES, owed=1)})


# ------------------------------------------------------------------ a video on a question (version 6; C9's Track V)

def b64(data):
    return {"$base64": base64.b64encode(data).decode()}


MP4, MOV, WEBM = G["MP4"], G["MOV"], G["WEBM"]

# call, inline: an entry naming a text and a file Read refused as an .mp4 whose bytes are an env line is refused whole,
# with Read's own words, and nothing of either file is kept; the call's other entry applies (V2, §S2)
S = session(123)
ENV = b"API_TOKEN=not-a-real-token\n"
ENV_ENTRY = entry("Is this the config the login reads?", references=[{"path": "src/env.ts"},
                                                                    {"path": "config/.env.mp4"}])
CAPS = [{"ok": True, "abs": "/work/proj/src/env.ts", "kind": "text", "content": "export const env = 1;\n",
         "startLine": 1, "numLines": 1, "totalLines": 1, "size": 22, "mtimeMs": 1763888400000},
        {"ok": True, "kind": "video", "abs": "/work/proj/config/.env.mp4", "base64": base64.b64encode(ENV).decode(),
         "size": len(ENV), "mtimeMs": 1763888400000, "readRefusal": G["read_refusal"]("mp4")}]
CALL = {"callId": "toolu_v123", "asker": "main", "entries": [
    {"entry": ENV_ENTRY, "captures": CAPS}, entry(SHIP, header="Migration", options=YES_NO)]}
RES = ("Added q2 (entry 2).\nNot done: entry 1, the reference config/.env.mp4 could not be read: %s."
       % G["read_refusal"]("mp4"))
n2 = asked("q2", SHIP, "toolu_v123", YES_NO, "Migration")
vector("call-video-not-a-video", "a call given inline whose first entry names a text and a file Read refused by its "
       "name as an .mp4, whose bytes are an env line: the step judges the bytes, refuses the entry whole in Read's own "
       "words, and keeps nothing of either file (no refs/, no videos/); the call's other entry applies (version 6)",
       123, ev("call", call=CALL), rec(S, record(S, 2, 2, 0, [q_auth(1)])),
       rec(S, record(S, 3, 3, 0, [q_auth(1), n2], log_next=3, projects={"q1": G["PROJECT"]},
                     owed=[owed_question(2, S, n2)], calls=[{"callId": "toolu_v123", "result": RES}])),
       {"ok": True, "effects": fx(result=RES, owed=1)})

# call, inline, its id already in calls: answered from the record before anything of it is read, so a video capture
# that is not even base64 opens nothing and copies nothing (§S2)
S = session(124)
qa = q_auth(1)
qb = asked("q2", SHIP, "toolu_v124", YES_NO, "Migration")
before = rec(S, record(S, 5, 3, 0, [qa, qb], calls=[{"callId": "toolu_v124", "result": "Added q2."}]))
CALL = {"callId": "toolu_v124", "asker": "main", "entries": [
    {"entry": entry(SHIP, header="Migration", options=YES_NO, references=[{"path": "recordings/ship.mp4"}]),
     "captures": [{"ok": True, "kind": "video", "abs": "/work/proj/recordings/ship.mp4", "base64": "not base64 at all",
                   "size": 17, "mtimeMs": 1763888400000, "readRefusal": G["read_refusal"]("mp4")}]}]}
vector("call-video-recorded", "a call given inline whose id is in calls (its answer was lost): the recorded result "
       "again, asked before anything of the call is read, so a video capture whose bytes are not even base64 is "
       "never opened, nothing is copied and nothing changes (version 6)", 124, ev("call", call=CALL), before, before,
       {"ok": True, "effects": fx(result="Added q2.")})

# drain that changes nothing, on a record whose videos/ holds the open question's recording, an orphan (a file a
# rollback's step left) and a temporary file of a copy that died: the step removes the two, though it replaces nothing
# (V8)
S = session(125)
qv = asked("q1", "Is the empty state in this recording right?", "toolu_v125", YES_NO, "Empty state")
qv["videos"] = [G["video_ref"](1, "recordings/empty.mp4", "mp4", 1763888400000)]
STATE = record(S, 2, 2, 0, [qv])
vector("drain-reclaims-videos", "a drain that changes nothing (nothing replaced, seq kept) on a record whose videos/ "
       "holds the open question's recording, an orphan no open question names and a .tmp- file of a copy that died: "
       "the orphan and the temporary file are gone, the named recording kept (version 6, V8)", 125, ev("drain"),
       rec(S, STATE, extra={"videos/" + sha(MP4): b64(MP4), "videos/" + sha(MOV): b64(MOV),
                            "videos/.tmp-0f0f0f0f0f0f0f0f": b64(WEBM[:20])}),
       rec(S, STATE, extra={"videos/" + sha(MP4): b64(MP4)}),
       {"ok": True, "effects": fx()})

# ------------------------------------------------------------------ writing


def text():
    return {name + ".json": json.dumps(v, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
            for name, v in sorted(VECTORS.items())}


def main(argv):
    files = text()
    line = "sheet-vectors: %d vectors" % len(files)
    if "--check" in argv:
        have = {}
        if os.path.isdir(OUT):
            for n in os.listdir(OUT):
                with open(os.path.join(OUT, n), encoding="utf-8") as f:
                    have[n] = f.read()
        wrong = sorted(n for n in set(have) | set(files) if have.get(n) != files.get(n))
        print(line)
        for n in wrong:
            print("  differs: %s" % n, file=sys.stderr)
        return 1 if wrong else 0
    os.makedirs(OUT, exist_ok=True)
    for n in os.listdir(OUT):
        os.unlink(os.path.join(OUT, n))
    for n, data in files.items():
        with open(os.path.join(OUT, n), "w", encoding="utf-8") as f:
            f.write(data)
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
