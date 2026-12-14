#!/usr/bin/env python3
"""sminos_listing — the listing tool's one call (the sminos agent tools spec,
docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md, B7).

`sminos listing -` reads the tool's input, one JSON object, on stdin, and
prints what the model reads. It is a session's call (CLAUDE_CODE_SESSION_ID
names it whole, as the mod sets it) and reads only: it runs the verbs the
tool stands for, under `sminos.LISTING`, so every row opens with the
address SendMessage's `to` takes for it (B2) and no `@` in a row is a
machine's. One view a call, picked by what the input names:

- `question`: `find` (one small-model call);
- `who`: `who <address>`;
- `view: "machines"`: where a thread can start from this session, told apart
  from the rest of the org's directory (sminos_agent_threads.hosts_view);
- `view: "subagents"`, or `subagents_of`, `done`: `list --subagents` alone;
- otherwise (`view: "sessions"`): `list` with the filters, then the caller's
  own subagents (`list --subagents`), so one call shows both.

The keys (INPUT_KEYS) are the mod's schema (sminos/hooks/mods/list.tsx's
LIST_SCHEMA); an unknown key, a wrong type, or two views at once is refused
(exit 2) with the reason, before anything is read.
"""

import contextlib
import io
import json
import os
import sys

import sminos

VIEWS = ("sessions", "subagents", "machines")
INPUT_KEYS = {"view": str, "projects": list, "org": bool, "machines": list, "here": bool, "channels": list,
              "states": list, "words": list, "all": bool, "subagents_of": str, "done": int, "depth": int,
              "question": str, "who": str}


def refuse(why):
    print("sminos listing: %s" % why, file=sys.stderr)
    sys.exit(sminos.EXIT_USAGE)


def read_input(text):
    """The tool's input, checked: {key: value} with every value of its type (lists of strings), or refuse."""
    try:
        got = json.loads(text) if text.strip() else {}
    except ValueError as e:
        refuse("the input is no JSON object (%s)" % e)
    if not isinstance(got, dict):
        refuse("the input is no JSON object")
    for k, v in got.items():
        want = INPUT_KEYS.get(k)
        if want is None:
            refuse("%s is no input of the listing tool (it takes: %s)" % (k, ", ".join(INPUT_KEYS)))
        if v is None:
            continue
        if want is int and (isinstance(v, bool) or not isinstance(v, int)) or want is not int and not isinstance(v, want):
            refuse("%s is a %s" % (k, {str: "string", list: "list of strings", bool: "boolean", int: "number"}[want]))
        if want is list and not all(isinstance(x, str) and x.strip() for x in v):
            refuse("%s is a list of non-empty strings" % k)
    got = {k: v for k, v in got.items() if v not in (None, "", [], False)}
    if got.get("view", "sessions") not in VIEWS:
        refuse("view is one of %s" % ", ".join(VIEWS))
    return got


def pick(got):
    """The one view the input names (the module's header), or refuse naming the clash."""
    named = [k for k in ("question", "who") if k in got]
    view = got.get("view")
    if "subagents_of" in got or "done" in got:
        if view not in (None, "sessions", "subagents"):
            named.append("subagents_of or done")
        view = "subagents"
    if view not in (None, "sessions"):
        named.append("view %s" % view)
    if len(named) > 1:
        refuse("one view a call: %s name different ones" % " and ".join(named))
    return named[0].split(" ")[-1] if named else "sessions"


def list_argv(got):
    """`list`'s argv for the sessions view's filters. Words alone widen to every project known here, as any filter
    does; they go after --org so the first is never read as a project's name."""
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
    """One verb of the CLI run in this process, its parse and its exits as from the command line."""
    a = sminos.build_parser().parse_args(argv)
    a.fn(a)


def hosts_text():
    rows, notes = sminos.sibling_module("sminos_agent_threads").hosts_view(os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
    out = ['Where a thread can start from this session (the Agent tool, subagent_type "sminos:thread[@<machine>]"):']
    width = max(len(r["machine"]) for r in rows)
    out += ["  %s  %s" % (r["machine"].ljust(width), r["how"]) for r in rows if r["start"]]
    rest = [r for r in rows if not r["start"]]
    if rest:
        out.append("The rest of the org's directory (no thread starts there from here):")
        out += ["  %s  %s" % (r["machine"].ljust(width), r["why"]) for r in rest]
    return out + ["note: " + n for n in notes]


def cmd_listing(a):
    """`listing -` (the module's header)."""
    if not sminos.UUID_RE.fullmatch(os.environ.get("CLAUDE_CODE_SESSION_ID", "")):
        refuse("the listing tool is a session's: name it by its whole id (CLAUDE_CODE_SESSION_ID)")
    if a.input != "-":
        refuse("the input comes on stdin: sminos listing -")
    got = read_input(sys.stdin.read())
    view = pick(got)
    sminos.LISTING = True
    try:
        answer(view, got)
    finally:
        sminos.LISTING = False
        del sminos._ADDRESS_HOME[:]


def answer(view, got):
    if view == "question":
        run(["find"] + (["--all"] if got.get("all") else []) + ["--", got["question"]])
    elif view == "who":
        if not got["who"].startswith("@"):
            refuse("who takes an address, as SendMessage's to spells it: @<alias>, @<short>, @<project>/<alias>")
        run(["who", got["who"]])
    elif view == "machines":
        print("\n".join(hosts_text()))
    elif view == "subagents":
        run(subagents_argv(got, got.get("subagents_of", "")))
    else:
        run(list_argv(got))
        sys.stdout.flush()
        print()
        # The caller's own subagents after the sessions: a view that cannot be read says why and ends nothing.
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                run(subagents_argv({k: v for k, v in got.items() if k in ("depth", "all")}))
        except SystemExit as e:
            if e.code not in (0, None):
                print("your subagents could not be listed: %s" % (err.getvalue().strip() or "exit %s" % e.code))
