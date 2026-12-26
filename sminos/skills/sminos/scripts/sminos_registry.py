#!/usr/bin/env python3
"""sminos_registry — read-only CLI door backing the `AgentRegistry` mod tool
(`sminos registry -`).

Design: docs/doperpowers/specs/2026-12-18-sminos-mod-tools-design.md (C5).

Reads one JSON object on stdin (`{ scope?, host?, include?, filter? }`) and
prints the model-facing registry view under `sminos.LISTING = True` so every
thread opens with its unambiguous `@address` (`on <machine>`) and every
subagent ends with its `@<log>/<uuid>.<agentId>` address (ready for
`MessageAgent` `to`).

Scopes:
- omitted: caller's project + active channels + own subagents (or all projects
  when narrowed by `host` or `filter`).
- `"org"`: every project in the org.
- `"channels"`: declared channels with leads and member addresses.
- `"subagents"`: caller's own subagents (`list --subagents`); with `filter`,
  every one whose id, name, type, model or task holds each word, whatever its state.
- `"self"`: this session's identity, `@address`, project, machine, channels,
  and commit attribution line.
- `"@<tag>"`: inspect one thread (`who` status/summary/reachability) plus its
  subagents when it runs on this machine (with `filter`, those it matches); a
  subagent's own address (`@<log>/<uuid>.<agentId>`), the thread it belongs to
  and that subagent. A tag that reaches no thread and names a channel or a
  project (`@<channel>`, as ListEnv prints it) is that one's listing.
- `"<project-or-channel>"` (string or list): filter to named project(s) or
  declared channel(s) by name or id (refuses mixing projects with channels).
"""

import contextlib
import io
import json
import os
import sys

import sminos

INPUT_KEYS = ("scope", "host", "include", "filter")
INCLUDES = ("stopped", "all")
SPECIAL_SCOPES = ("org", "channels", "subagents", "self")


def refuse(why):
    print("sminos registry: %s" % why, file=sys.stderr)
    sys.exit(sminos.EXIT_USAGE)


def _string_list(key, value):
    if isinstance(value, str):
        s = value.strip()
        if not s:
            refuse("%s must be a non-empty string or list of non-empty strings" % key)
        return [s]
    if isinstance(value, list) and value and all(isinstance(x, str) and x.strip() for x in value):
        return [x.strip() for x in value]
    refuse("%s must be a non-empty string or list of non-empty strings" % key)


def _parse_hosts(values):
    here = False
    machines = []
    for raw in values:
        parts = [p.strip() for p in raw.split(",")]
        if not parts or any(not p for p in parts):
            refuse("host cannot contain empty comma-separated items")
        for p in parts:
            if p.lower() == "local":
                here = True
            elif p not in machines:
                machines.append(p)
    return here, machines


def read_input(text):
    try:
        got = json.loads(text) if text.strip() else {}
    except ValueError as e:
        refuse("the input is not a JSON object (%s)" % e)
    if not isinstance(got, dict):
        refuse("the input is not a JSON object")
    out = {}
    for k, v in got.items():
        if k not in INPUT_KEYS:
            refuse("%s is not an input of AgentRegistry (accepted: %s)" % (k, ", ".join(INPUT_KEYS)))
        if v is None:
            refuse("%s must not be null" % k)
        if k == "scope":
            out["scope"] = _string_list("scope", v)
        elif k == "host":
            out["here"], out["machines"] = _parse_hosts(_string_list("host", v))
        elif k == "include":
            if not isinstance(v, str) or v not in INCLUDES:
                refuse("include must be one of: %s" % ", ".join(INCLUDES))
            out["include"] = v
        elif k == "filter":
            if not isinstance(v, str) or not v.strip():
                refuse("filter must be a non-empty string")
            out["words"] = v.strip().split()
    return out


def pick(got):
    """Select the view kind for `got`, refusing conflicting parameter combinations."""
    scopes = got.get("scope", [])
    has_host = bool(got.get("here") or got.get("machines"))
    has_filter = bool(got.get("words"))
    include = got.get("include", "")

    if len(scopes) > 1:
        for item in scopes:
            if item.lower() in SPECIAL_SCOPES or item.startswith("@"):
                refuse("scope %r must be passed alone, not combined with other scopes" % item)
        return "named"

    if len(scopes) == 1:
        item = scopes[0]
        low = item.lower()
        if low == "self":
            if has_host or has_filter or include:
                refuse('scope "self" cannot be combined with host, include, or filter')
            return "self"
        if low == "channels":
            if has_host or has_filter:
                refuse('scope "channels" cannot be combined with host or filter')
            if include == "stopped":
                refuse('include "stopped" only applies to threads; use "all" to include retired channels')
            return "channels"
        if low == "subagents":
            if has_host:
                refuse('scope "subagents" cannot be combined with host')
            if include == "stopped":
                refuse('include "stopped" only applies to threads; use "all" to include all finished subagents')
            return "subagents"
        if item.startswith("@"):
            if has_host:
                refuse("thread inspection (%s) cannot be combined with host" % item)
            if include == "stopped":
                refuse('include "stopped" only applies to thread listings; use "all" to include all finished subagents')
            return "thread"
        if low == "org":
            return "org"
        return "named"

    if has_host or has_filter:
        return "threads"
    return "all"


def list_argv(got, project_ids=(), channel_ids=(), is_org=False):
    argv = ["list"]
    words = got.get("words", [])
    if project_ids:
        argv += ["--project", ",".join(project_ids)]
    elif is_org or words:
        argv.append("--org")
    if got.get("here"):
        argv.append("--here")
    if got.get("machines"):
        argv += ["--machine", ",".join(got["machines"])]
    for cid in channel_ids:
        argv += ["--channel", cid]
    include = got.get("include", "")
    if include == "stopped":
        argv.append("--stopped")
    elif include == "all":
        argv.append("--all")
    if words:
        argv += ["--"] + words
    return argv


def subagents_argv(include_all=False, member=""):
    argv = ["list", "--subagents"] + ([member] if member else [])
    if include_all:
        argv.append("--all")
    return argv


def run_listing(argv, words):
    """A listing narrowed by `words`; where no row holds every one of several, the rows that hold any: a model
    names two or three threads in one filter."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        listed = run(argv)
    text = out.getvalue()
    if len(words) > 1 and listed.matched == 0:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            listed = run(argv, any_word=True)
        if listed.matched:
            text = "(no member matches every word of \"%s\"; these match one or more)\n%s" % (
                " ".join(words), out.getvalue())
    sys.stdout.write(text)


def run(argv, words=(), footer=True, any_word=False):
    if not sminos._PARSER:
        sminos._PARSER.append(sminos.build_parser())
    a = sminos._PARSER[0].parse_args(argv)
    if words:
        a.words = list(words)
    a.any_word = any_word
    a.footer = footer   # False: the subagent view follows, opening with the self line list would end with
    a.fn(a)
    return a


def channel_name(cid):
    channel = sminos.known_project(cid)
    return channel.name if channel else cid


def active_channels(sid):
    return [channel_name(cid) for cid in sminos.channels_module().channels_of(sid)]


def print_self(sid):
    named = sminos.address_of(sid, os.getcwd())
    host = sminos.host_name()
    commit_line = sminos.session_address(sid, os.getcwd())
    chans = active_channels(sid)
    if named is not None:
        alias, proj = named
        m = sminos.member_row(proj, sid)
        addr = sminos.row_address(m, proj) if m is not None else ""
        if not addr:
            brief = "@%s/%s" % (proj.id, sid[:8])
            addr = brief if sminos.addresses_session(brief, sid) else "@%s/%s" % (proj.id, sid)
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
            lead_s = "  lead=%s" % sminos.row_address(lm, lp)
        print("%s%s  [%s]  %d/%d live%s" % (tag, retired, ch.id, len(live), len(rows), lead_s))
        if rows:
            members_s = ", ".join("%s (%s)" % (sminos.row_address(m, p), m.state) for p, m in rows)
            print("  members: %s" % members_s)
        else:
            print("  members: (none)")


def _print_subagents_quiet(include_all=False, member="", words=()):
    sys.stdout.flush()
    print()
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            run(subagents_argv(include_all=include_all, member=member), words=words)
    except SystemExit:
        msg = err.getvalue().strip()
        if msg:
            print("(subagents unavailable: %s)" % msg.splitlines()[-1])


def named_by(target):
    """The scope `target` (`@<name>`) names as a channel or a project known here, or ""."""
    name = target[1:].strip('"')
    if not name or "/" in name:
        return ""
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            sminos.resolve_scope_names([name])
    except SystemExit:
        return ""
    return name


def inspect_thread(target, include_all=False, words=()):
    tags = sminos.parse_to_tags([target])
    if len(tags) != 1:
        refuse("scope %r must name one thread tag (e.g. @alias, @project/alias, @channel/alias, or @short)" % target)
    t = tags[0]
    agent = t.get("agent")
    left_channel = ""
    ch = sminos.registered_channel(t["project"]) if t["project"] else None
    if agent:
        # By the exact session, as a message to it goes: a session that replaced it never had this subagent.
        if ch is not None:
            p, m = sminos.channels_module().agent_entry(ch, t["session"])[1]
        else:
            p, m = sminos.agent_member(sminos.project_tiers(t["project"]) if t["project"] else sminos.org_scope(),
                                       t["session"])
    elif ch is not None:
        status, p, m = sminos.channels_module().reach_in(ch, t["name"], t["short"], at="@")
        if status == "out":
            if p is None or m is None:
                sminos.die("%s left channel %s and is no longer reachable here" % (target, ch.name), sminos.EXIT_UNKNOWN)
            left_channel = ch.name
    elif t["project"] and sminos.is_channel_id(t["project"]):
        sminos.die("no channel '%s' is known on this machine" % t["project"], sminos.EXIT_UNKNOWN)
    else:
        p, m = sminos.resolve_tag(sminos.caller_scope(), t)
    print("%s:" % target)
    if left_channel:
        print("  (left channel %s)" % left_channel)
    print("\n".join(sminos.session_lines(p, m)))
    if not m.session:
        return
    if not m.local:
        print("(runs on %s; subagents can only be listed on that machine)" % (m.machine or "another machine"))
        return
    _print_subagents_quiet(include_all=include_all or bool(agent), member=m.session,
                           words=((agent,) if agent else ()) + tuple(words))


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
        with sminos.no_reconcile():
            answer(view, got, sid)
    finally:
        sminos.LISTING = False
        del sminos._ADDRESS_HOME[:]


def answer(view, got, sid):
    include_all = got.get("include") == "all"
    if view == "self":
        print_self(sid)
    elif view == "channels":
        print_channels(include_retired=include_all)
    elif view == "subagents":
        run(subagents_argv(include_all=include_all), words=got.get("words", ()))
    elif view == "thread":
        target, said = got["scope"][0], io.StringIO()
        try:
            with contextlib.redirect_stderr(said):
                inspect_thread(target, include_all=include_all, words=got.get("words", ()))
        except SystemExit as ex:
            # A thread's name is read first; what reaches none may be a channel or a project written as an address.
            name = "" if isinstance(ex, sminos.Ambiguous) else named_by(target)
            if not name:
                sys.stderr.write(said.getvalue())
                raise
            answer("named", dict(got, scope=[name]), sid)
            return
        sys.stderr.write(said.getvalue())
    elif view == "org":
        run_listing(list_argv(got, is_org=True), got.get("words", ()))
    elif view == "named":
        projects, channels = sminos.resolve_scope_names(got["scope"])
        run_listing(list_argv(got, project_ids=[p.id for p in projects], channel_ids=[c.id for c in channels]),
                    got.get("words", ()))
    elif view == "threads":
        run_listing(list_argv(got), got.get("words", ()))
    else:
        run(list_argv(got), footer=False)
        _print_subagents_quiet(include_all=include_all)
