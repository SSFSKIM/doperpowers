#!/usr/bin/env python3
"""sminos_registry — read-only CLI door backing the `AgentRegistry` mod tool
(`sminos registry -`).

Design: docs/doperpowers/specs/2026-12-18-sminos-mod-tools-design.md (C4).

Reads one JSON object on stdin and prints the model-facing registry view under
`sminos.LISTING = True` so every thread opens with its unambiguous `@address`
(`on <machine>`) and every subagent ends with its `@<log>/<uuid>.<agentId>`
address (ready for `Message` `to`).

Views:
- `who`: `"self"` (this session's identity, `@address`, project, machine, active
  channels), `"@<tag>"`, or `"<commit|PR>"` (`sminos who`).
- `view: "channels"`: declared channels with rosters, leads, and member addresses.
- `view: "subagents"` (or `subagents_of`, `done`, `depth`): `list --subagents`.
- `view: "threads"`: `list` with filters only.
- `view: "all"` (default): `list` with filters followed by caller's own subagents.
"""

import contextlib
import io
import json
import os
import sys

import sminos

VIEWS = ("all", "threads", "subagents", "channels")
INPUT_KEYS = {
    "view": str,
    "projects": list,
    "org": bool,
    "machines": list,
    "here": bool,
    "channels": list,
    "states": list,
    "words": list,
    "all": bool,
    "subagents_of": str,
    "done": int,
    "depth": int,
    "who": str,
}
THREAD_FILTERS = ("projects", "org", "machines", "here", "channels", "states", "words")
SUBAGENT_FILTERS = ("subagents_of", "done", "depth")


def refuse(why):
    print("sminos registry: %s" % why, file=sys.stderr)
    sys.exit(sminos.EXIT_USAGE)


def read_input(text):
    try:
        got = json.loads(text) if text.strip() else {}
    except ValueError as e:
        refuse("the input is not a JSON object (%s)" % e)
    if not isinstance(got, dict):
        refuse("the input is not a JSON object")
    for k, v in got.items():
        want = INPUT_KEYS.get(k)
        if want is None:
            refuse("%s is not an input of AgentRegistry (accepted: %s)" % (k, ", ".join(INPUT_KEYS)))
        if v is None:
            continue
        if want is int and (isinstance(v, bool) or not isinstance(v, int)) or want is not int and not isinstance(v, want):
            refuse("%s must be a %s" % (k, {str: "string", list: "list of strings", bool: "boolean", int: "integer"}[want]))
        if want is list and not all(isinstance(x, str) and x.strip() for x in v):
            refuse("%s must be a list of non-empty strings" % k)
    got = {k: v for k, v in got.items() if v not in (None, "", [], False)}
    if got.get("view", "all") not in VIEWS:
        refuse("view must be one of: %s" % ", ".join(VIEWS))
    for k in ("done", "depth"):
        if k in got and got[k] < 0:
            refuse("%s must be >= 0" % k)
    return got


def pick(got):
    """Select the single view named by `got`, or refuse on conflicting parameters."""
    view = got.get("view")
    has_who = "who" in got
    has_sub = any(k in got for k in SUBAGENT_FILTERS)
    has_thr = any(k in got for k in THREAD_FILTERS)

    if has_who:
        if view is not None or has_sub or has_thr or got.get("all"):
            refuse("who cannot be combined with view or filter parameters")
        return "who"
    if view == "channels":
        if has_sub or has_thr:
            refuse("view \"channels\" only accepts optional all: true")
        return "channels"
    if view == "threads":
        if has_sub:
            refuse("view \"threads\" cannot be combined with subagents_of, done, or depth")
        return "threads"
    if view == "subagents" or has_sub:
        if has_thr:
            refuse("subagent views cannot be combined with thread filters (%s)"
                   % ", ".join(k for k in THREAD_FILTERS if k in got))
        return "subagents"
    return "all"


def list_argv(got):
    argv = ["list"]
    if got.get("projects"):
        argv += ["--project", ",".join(got["projects"])]
    elif got.get("org") or got.get("words"):
        argv.append("--org")
    if got.get("here"):
        argv.append("--here")
    for flag, key in (("--machine", "machines"), ("--state", "states")):
        if got.get(key):
            argv += [flag, ",".join(got[key])]
    for c in got.get("channels", []):
        argv += ["--channel", c]
    if got.get("all"):
        argv.append("--all")
    return argv + ["--"] + got.get("words", [])


def subagents_argv(got, member=""):
    argv = ["list", "--subagents"] + ([member] if member else [])
    for flag, key in (("--done", "done"), ("--depth", "depth")):
        if key in got:
            argv += [flag, str(got[key])]
    return argv + (["--all"] if got.get("all") else [])


def run(argv):
    a = sminos.build_parser().parse_args(argv)
    a.fn(a)


def print_self(sid):
    named = sminos.address_of(sid, os.getcwd())
    host = sminos.host_name()
    commit_line = sminos.session_address(sid, os.getcwd())
    chans = []
    try:
        chans = [c.name for c in sminos.channels_module().channels_of(sid)]
    except Exception:
        chans = []
    if named is not None:
        alias, proj = named
        addr = "@%s/%s" % (proj.name, alias or sid[:8])
        print("self: %s  %s  [%s]" % (alias or sid[:8], addr, sid[:8]))
        print("  session:  %s" % sid)
        print("  project:  %s (%s)" % (proj.name, proj.id))
    else:
        print("self: %s  (not a member of a sminos project)" % sid[:8])
        print("  session:  %s" % sid)
    print("  machine:  %s" % host)
    if chans:
        print("  channels: %s" % ", ".join("@" + c for c in chans))
    if commit_line:
        print("  commit:   %s" % commit_line)


def print_channels(include_retired=False):
    ch_mod = sminos.channels_module()
    known = sorted(sminos.known_channels(), key=lambda p: (p.name.lower(), p.id))
    shown = [ch for ch in known if include_retired or not sminos.org_retired(ch.id)]
    if not shown:
        print("no channels")
        return
    for ch in shown:
        rows = ch_mod.roster(ch)
        leader = ch_mod.lead_of(ch, rows)
        live = [(p, m) for p, m in rows if m.state in sminos.FILLED]
        tag = "@%s" % ch.name
        retired = " (retired)" if sminos.org_retired(ch.id) else ""
        lead_s = ""
        if leader is not None:
            lp, lm = leader
            lead_s = "  lead=%s" % sminos.row_address(lp, lm)
        print("%s%s  [%s]  %d/%d live%s" % (tag, retired, ch.id, len(live), len(rows), lead_s))
        if rows:
            members_s = ", ".join("%s (%s)" % (sminos.row_address(p, m), m.state) for p, m in rows)
            print("  members: %s" % members_s)
        else:
            print("  members: (none)")


def cmd_registry(a):
    """`sminos registry -` (the module's header)."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not sminos.UUID_RE.fullmatch(sid):
        refuse("AgentRegistry requires a valid session (CLAUDE_CODE_SESSION_ID)")
    if a.input != "-":
        refuse("input must be read from stdin: sminos registry -")
    got = read_input(sys.stdin.read())
    view = pick(got)
    sminos.LISTING = True
    try:
        answer(view, got, sid)
    finally:
        sminos.LISTING = False
        del sminos._ADDRESS_HOME[:]


def answer(view, got, sid):
    if view == "who":
        target = got["who"].strip()
        if target.lower() == "self":
            print_self(sid)
            return
        run(["who", target])
    elif view == "channels":
        print_channels(include_retired=bool(got.get("all")))
    elif view == "subagents":
        run(subagents_argv(got, got.get("subagents_of", "")))
    elif view == "threads":
        run(list_argv(got))
    else:
        run(list_argv(got))
        sys.stdout.flush()
        print()
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                run(subagents_argv({}))
        except SystemExit:
            msg = err.getvalue().strip()
            if msg:
                print("(subagents unavailable: %s)" % msg.splitlines()[-1])
