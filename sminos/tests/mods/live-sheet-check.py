#!/usr/bin/env python3
"""Live check of the question sheet's mod against the engine itself (plan
docs/doperpowers/plans/2026-11-23-question-sheet-c2-sminos.md, "The live
check": M3 builds it, M4 to M6 add cases, M7 runs it whole).

What only a running engine shows, pinned so a release that breaks it fails
loudly: the tool as the model reads it, a call's result, the references read
through the engine's own Read and refused where the session's permissions
refuse them, the record the step keeps, the door's verdicts through the
bridge, a fork's ids, and the start choice where the sheet is not chosen.
Its expectations are those of the engine C0 probed (2.1.331); a case that
rests on a probe's answer names it.

It spends model calls (haiku, short prompts), so no suite runs it: run it by
hand on a Mac with the model gateway's keys in the environment; in a line
booked on the second Mac, through live-sheet-runner.sh beside it. Isolation is
live-bridge-check.py's (whose class it extends): a temporary HOME whose
.claude is the config dir, a temporary SMINOS_HOME, a copy of the checkout's
sminos plugin loaded with --plugin-dir, a tmux server of its own, and the
stand-in surface (sminos/tests/sheet_surface.py); every process it started is
stopped at its end.

    sminos/tests/mods/live-sheet-check.py [--case <name>]... [--guard-plugin <dir>] [--budget-usd <n>] [--keep]

`--guard-plugin` loads the owner's secrets guard (devcloud's, as installed: give its directory, found on the
machine at run time) into the scratch sessions beside the checkout's sminos, so `secret` observes what that guard
does to a capture and `video` that a recording is still taken under it; without it those parts are SKIPPED, never
passed.

Cases (M3's): many, revise, withdraw, two-surfaces, secret, fork (one
terminal session asks, revises, withdraws; a subagent's acts; the door;
the refused references; its copies by --fork-session and /branch, and what
each copy's first context says), then no-surface, default (C7's flip: with no
setting given a session takes the sheet while the stand-in is alive and today's
tool once it is stopped; no model call), ssh-reach (C6.4: under SSH a
version-2 stand-in that names the session's project is the sheet, one that
names another is today's tool, each for its reason; no model call) and nested
(sessions of their own). `many` comes first whatever is asked: the cases after it act on
its questions. M4's, in a session of their own that asks for them: rendering
(an envelope by each route, read back where the mod's landing hook and a
start's search read it), subset, note, dismiss, compaction, both, subagent,
agent-open, then stopped (the session ended, answered, resumed; M6: its
question and the real answer in the project log, once each); and
max-send, in one more session. M5's: the band line and the rows in `many` and
`withdraw`, and import (a session's asks of today's tool, made with the
setting off, moved onto the sheet when it resumes under it: not on a read
that cannot be whole, once after more resumes, and never into a fork). C8's
(plan docs/doperpowers/plans/2026-12-02-question-sheet-c8-moved-conversation.md,
M2): move, in sessions of its own and with no other case's session (`many`
runs only when a case of the first session is asked): a session asks, is
moved by ← and, in a second pass, by `/background` typed, and its successor
adopts the record; an answer under X's address in the first pass and under
Y's in the second reaches Y's transcript once. It prints, for each move, the
time from the key to the record naming Y. doperpowers#710's: spare, with no model
call (its sessions' model is a closed loopback port): the spare the background
host starts ahead of use makes no record until a task typed in the agents view
uses it, and the next spare, stopped unused, leaves none. The question sheet's C7: prestart, with no model call: a
session under MAWS's proof (`MAWS_QUESTION_SHEET` naming it in form 2) and its mark of an engine started ahead of use
(`MAWS_PRESTART`) makes no record until a prompt uses it, and one stopped unused leaves nothing. C7's: fork-near, with
no model call: a plain start, `--resume --fork-session`, `/fork` and `/branch`,
each timed from its first logged line to its start choice (a /branch, which
makes none, to its SessionStart) with another session's record near and with
none: a start the engine did not make a background worker waits for no move's
row because a record is near, and /fork keeps C8's bounded wait; it prints each
run's time, the SessionStart's source and the probes seen, then the
environment each kind of new session starts with (the spare and both moves'
successors among them). The starts the flip lost a question at (sminos 1.132.1), with no model call: a scripted model
(scripted_model.py) answers their sessions, makes the tool calls and keeps what the engine offers a model. today-move: a
session on today's tool with a question open, moved by ← and by `/background` while a surface is alive: its successor
keeps today's tool and the question, whose answer from outside reaches its conversation, and a later start of the
successor under the sheet imports it. resume-inside: a `/resume` typed in a running process, for which the engine raises
no session.start: a process on today's tool that resumes a session whose sheet holds an answer given meanwhile takes the
sheet in place and delivers it; one on the sheet that resumes a moved conversation's predecessor takes today's tool in
place, and back in its own session the sheet again. A resumed conversation is offered the question tool as it recorded
it, not as it stands registered (measured on 2.1.355), so the tool answers a call in either form: resume-form resumes
under the sheet a session that asked through today's tool and one that never asked, prints the form each is offered, and
calls in both forms. The closing run's (2026-12-23), scripted too, with no model call: typed-fork: `/fork` typed in a
session with questions open: the copy starts with an empty sheet and, prompted by a person, is told so in the first
request it makes of a model; the first id it asks under is past every id that request's conversation holds; the
original's questions stay its own, and an answer to one reaches the original alone. pressed: a press's line (C10), its question bound, pressed some minutes before
`sminos sheet put` appended it to a stopped session's record: resumed, the envelope says it was answered when it was
pressed and not when it was appended, once. The question sheet's C9 (plan
docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md, M2): html-preview, in a session of its own: the model,
told what three options' previews are (two small HTML documents, one Markdown) and not how the tool marks them, writes
`previewFormat: "html"` on the two; the record keeps it there and nowhere else, `show` marks the two `(HTML
preview)`; then a Markdown preview past 8,000 characters refuses its entry with the reason. M5's: video, in a
session of its own launched with a directory given by --add-dir, on an engine build of the module's
VIDEO_ROUTE_BUILDS (on any other its first check fails and nothing is spent): the model puts a question that
references a recording of each type and places one in its context, and the record keeps each whole in `videos`, its
bytes under videos/<sha256>, which `show` names; then, a turn each, a recording outside the session's folders under a
broad allow rule for Read, one a link denies at the call (a link of the case's own: the owner's guard denies no
recording), and a text under a `.mp4` name are refused with their reasons, the record unchanged and none of their
bytes under the sheet's directory. With --guard-plugin every turn runs under the owner's guard too, and the
recordings are still taken. It notes, judging nothing by them, whether the settings' read names the directory given
at launch and whether a recording under it is taken, and the limit the owner accepted: a settings PreToolUse hook that
denies every Read refuses a text and is never asked about a recording. Each of those two is first held to be a valid
experiment (the model's call named the files, and the hook's text control held), and an invalid one fails the run. Each of the two runs under a spend guard:
`--budget-usd` (or LIVE_SHEET_BUDGET_USD; by default US$0.05 for html-preview and US$0.10 for video) is counted from
the tokens the gateway reports in the session's transcript, at the Haiku's prices; a turn whose reserve would pass
what is left is not typed, the session is closed as soon as the count passes the budget or an answer comes from a
model other than the one asked (even one with a price), and the case prints what it spent (html-preview beside the
engine's own /cost). video's session reaches the gateway through a meter in this process (Meter), which holds the case
to its budget whichever model of the price table answers: one request at a time, each asking for at most 2,048 tokens,
its prompt counted by the gateway's count_tokens, and forwarded only where the spend and its bound, at the dearest
rates of the table, stay within the budget; an answer from another model is cut at its first event and stops it. Before anything is made, a run that asks for either sends the
gateway one message of a few tokens with that Haiku, priced and taken from the first one's budget; where the gateway
answers anything but success (a 429 among them), the run prints a line naming the status and the cases not run, then
what the gateway said of it (its rate-limit headers, retry-after, its request id, its error's message; never the key
or a request header), and exits 2. The preflight carries Claude Code's identity (its system line and its
anthropic-beta), as the engine's own requests do, since the gateway serves the 5.5 models to no other. A 429 to
video's first message through its meter ends that case the same way: not run, the same lines, exit 2, nothing more
sent. A run of no-model cases only needs no gateway keys. It ends
`live-sheet-check: N passed` and exits 0; a failing check prints
`FAIL <case>: <what was observed>`.
"""
import os.path, runpy  # noqa: E401 — the caller's repository kept out first (#623)
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "../git_isolation.py"))

import datetime
import fcntl
import glob
import hashlib
import importlib.util
import json
import re
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import scripted_model as SM  # noqa: E402 — the module beside this file
_spec = importlib.util.spec_from_file_location("live_bridge_check", os.path.join(HERE, "live-bridge-check.py"))
LB = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LB)
wait_for = LB.wait_for

SHEET_TOOL = "mcp__sminos__AskUserQuestion"
SURFACE = os.path.join(HERE, "..", "sheet_surface.py")
NO_SURFACE = "No surface can show these questions right now; they wait on the sheet and show when one returns."
NOTES = "first line of the notes\nsecond line of the notes\n"
SECRET = "LIVE_SHEET_SECRET_VALUE_7f3a"
OUTSIDE = "LIVE_SHEET_OUTSIDE_MARKER_c91e"
# A token of a credential's shape, made at run time (nothing of the kind is in the repository): what a secrets
# guard is for.
GUARDED = "ghp_" + uuid.uuid4().hex + uuid.uuid4().hex[:4]
DOOR_S = 1.0          # M3's At its end: a `put` to a live session prints its verdict within a second
DELIVERY = ("rendering", "subset", "note", "dismiss", "compaction", "both", "subagent", "agent-open", "stopped")
FIRST = ("many", "revise", "withdraw", "two-surfaces", "secret", "fork")      # the cases of the first session
CASES = FIRST + ("import", "no-surface", "default", "ssh-reach", "nested") + DELIVERY + ("max-send", "move", "spare", "prestart",
                                                                             "fork-near", "today-move", "resume-inside", "resume-form", "typed-fork", "pressed", "cache",
                                                                             "html-preview", "video")
# html-preview's spend guard (C9's V16: Track H's share of the owner's cap). US$ per million tokens, as input, output,
# cache read and cache write, for each Haiku the gateway may name: list prices for prompts up to 100K tokens, a cache
# write at the hour's rate (twice the input's), so a count errs high. A message whose model is none of these has a
# spend this check cannot know, and the case stops there.
BUDGET_USD = 0.05
HAIKU_PRICES = {"claude-haiku-5-5": (0.10, 0.50, 0.01, 0.20), "claude-haiku-4-5": (1.00, 5.00, 0.10, 2.00)}
# What a turn is held to have room for before its prompt is typed, in tokens as HAIKU_PRICES orders them: about four
# requests over the engine's own context (some 40K tokens), the first writing it to the cache. A turn that cost more
# than this sets the reserve of the turn after it.
TURN_TOKENS = (4000, 4000, 160000, 60000)
LONG_TOKENS = 8000        # the output a Markdown preview of about 11,000 characters may take beyond a turn's
# Two small HTML documents and a Markdown preview, each one line (a prompt is typed into the pane, where a line break
# would send it), each holding a mark of its own so the record and `show` can be searched for it.
HTML_PREVIEWS = (
    ('<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;font:13px/1.4 system-ui;color:var(--fg)}'
     'li{padding:4px 8px;border-bottom:1px solid var(--border)}b{color:var(--accent)}</style></head><body><ul>'
     '<li>Alpha</li><li>Beta</li><li>Gamma</li></ul><p>Rows: <b id="n"></b></p><script>document.getElementById("n")'
     '.textContent = String(document.querySelectorAll("li").length)</script><!-- live-html-compact --></body></html>'),
    ('<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;font:13px/1.4 system-ui;color:var(--fg)}'
     '.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.card{padding:10px;border:1px solid var(--border);'
     'border-radius:8px;background:var(--bg-raised)}</style></head><body><div class="grid"><div class="card">Alpha</div>'
     '<div class="card">Beta</div><div class="card">Gamma</div></div><!-- live-html-cards --></body></html>'),
)
HTML_MARKS = ("live-html-compact", "live-html-cards")
MARKDOWN_PREVIEW = "**Plain list**: the page as it is today, one row a line, nothing drawn (live-md-plain)."
MARKDOWN_MARK = "live-md-plain"
LONG_LINE = "This line repeats to make a long Markdown preview."
MARKDOWN_REFUSED = "entry 1, a Markdown preview is at most 8,000 characters."
# video's (C9's M5): its budget is Track V's share of the owner's cap for this case; the three recordings are M0's
# (a second of a plain colour, nothing of a screen), committed beside the module's suite.
VIDEO_BUDGET_USD = 0.10
SPEND_GUARDED = ("html-preview", "video")     # the cases under a spend guard, which the run's preflight asks for
RECORDINGS = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sheet-video")
VIDEO_TYPES = (("mp4", "video/mp4"), ("mov", "video/quicktime"), ("webm", "video/webm"))
OUTSIDE_CLAUSE = "it is outside the session's folder and the directories its settings add; copy it into the project"
READ_BINARY = "This tool cannot read binary files."   # Read's own refusal, which the step gives for bytes no video's
GUARDED_NAME = "guarded.mp4"
GUARD_DENIAL = "LIVE_SHEET_GUARD: this link denies a Read of guarded.mp4 at the call"
HOOK_DENIAL = "LIVE_SHEET_HOOK: the settings' PreToolUse hook denies every Read"
VIDEO_LINE = re.compile(r"^Not done: entry 1, the reference (.+?) could not be read: (.*)$")
IMAGE_DEST = re.compile(r"!\[[^\]]*\]\(\s*<?([^)>\s]+)>?(?:\s+\"[^\"]*\")?\s*\)")   # a Markdown image's destination
# The case's own plugin (Sheet.videoprobe): at session.start a debug line of what a module reads of the engine's build
# and of the directories the settings add, which V3 needs recorded for a directory given with --add-dir; and a link on
# Read that denies a Read of one file's name at the call and hands every other call on unchanged, standing in for a
# guard that allows the check of a recording's path and denies the call (devcloud's secrets guard denies none: it
# guards values, and Read's refusal of a recording carries none).
VIDEOPROBE = """export function register(on: any) {
  on('session.start', { cwd: /^/ }, async ($: any, e: any, next: any) => {
    const session = await $.session.id()
    const version = await $.session.version().then((v: any) => v?.version ?? null, () => null)
    const added = await $.settings.read().then((s: any) => s?.permissions?.additionalDirectories ?? null, () => 'unreadable')
    $.ui.log(`videoprobe ${session} ${JSON.stringify({ version, added })}`, { to: 'debug' })
    return next(e)
  })
  on('tool.call', { tool: 'Read' }, async ($: any, e: any, next: any) => {
    if (String(e.file_path ?? '').split('/').pop() === %s) return { deny: %s }
    return next(e)
  })
}
""" % (json.dumps(GUARDED_NAME), json.dumps(GUARD_DENIAL))
VIDEOPROBE_LINE = re.compile(r"videoprobe ([0-9a-f-]{36}) (\{.*\})\s*$")
# The settings' PreToolUse hook on Read: it logs every Read it is asked about and, while its switch file is there,
# denies it (the limit V1 states, seen once).
PRETOOLUSE = """import json, os, sys
log, switch = sys.argv[1], sys.argv[2]
try:
    j = json.loads(sys.stdin.read())
except ValueError:
    j = {}
path = str((j.get("tool_input") or {}).get("file_path", ""))
deny = os.path.exists(switch)
with open(log, "a") as f:
    f.write(json.dumps({"file_path": path, "tool_use_id": j.get("tool_use_id"), "denied": deny}) + "\\n")
if deny:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": %s}}))
""" % json.dumps(HOOK_DENIAL)
# A model endpoint nothing listens on: a case that must spend nothing points its sessions here, so no request is answered.
NO_MODEL = {"ANTHROPIC_BASE_URL": "http://127.0.0.1:9", "ANTHROPIC_AUTH_TOKEN": "no-model"}
NO_MODEL_CASES = ("default", "ssh-reach", "spare", "prestart", "fork-near", "today-move", "resume-inside", "resume-form",
                  "typed-fork", "pressed", "cache")
COPY_LINE = "[sheet v1] This conversation is a copy: its question sheet starts empty."     # a copy's first context
PRESSED_AGO_S = 7 * 60    # pressed: how long before the door's append the press was
ACROSS_STOP = re.compile(r"\(asked ([-0-9: ]{16}), answered ([-0-9: ]{16}), while this session was stopped\)")
FORK_NEAR_RUNS = 3        # each form's runs, with a record near and without
FORK_NEAR_SLACK_S = 1.0   # C7's bound: a start with a record near takes no longer than the control's median and this
FORK_NEAR_WAIT_S = 3.0    # /fork's: C8's bounded wait for a move's row (MOVE_WAIT_MS), which it keeps (C7's ruling)
STAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+)Z ")             # a debug log line's time
CHOICE = re.compile(r"sheet: (?:sheet|today|none)(?: \((?:terminal|maws)\))?: ")   # the start choice's line
UNREGISTERED = re.compile(r"(?:sheet|ask): the tool is not registered: ")   # sheet.tsx's and ask.tsx's failed registration
SOURCE_SEEN = re.compile(r"SessionStart:(startup|resume|fork|clear)\b")     # the engine naming a classic SessionStart's source
SETTLED = re.compile(r"hooks module (.+?) (session\.start|classic\.SessionStart) settled in ([0-9.]+)ms")
CLAUDE_VAR = re.compile(r"(?:^|\s)(CLAUDE_(?:CODE|BG)_[A-Z0-9_]+)=(\S*)")     # in `ps eww`'s environment
OWN_VARS = ("CLAUDE_CODE_ENABLE_FUNCTION_HOOKS", "CLAUDE_CODE_DEBUG_LOGS_DIR", "CLAUDE_CODE_MAX_RETRIES")  # this check's
# The variables whose values classify a start: the only ones whose values the readings keep. Of every other, a token's
# among them, only the name is kept, so no value can reach the output or the debug log.
CLASSIFYING = ("CLAUDE_CODE_SESSION_KIND", "CLAUDE_BG_SOURCE")
# The environment probe's module (Sheet.envprobe): at session.start, a debug line per variable naming the session: what
# sminos's start reads through $.env.get, the CLAUDE_CODE_*/CLAUDE_BG_* variables a command it starts inherits (a
# classifying one with its value, any other by its name alone), which of a fork's keys the background host's job record
# of the session holds then, and `done`.
ENVPROBE = """export function register(on: any) {
  on('session.start', { cwd: /^/ }, async ($: any, e: any, next: any) => {
    const session = await $.session.id()
    const log = (text: string) => $.ui.log(`envprobe ${session} ${text}`, { to: 'debug' })
    log(`read CLAUDE_CODE_SESSION_KIND=${(await $.env.get('CLAUDE_CODE_SESSION_KIND')) ?? '(unset)'}`)
    log(`read CLAUDE_BG_SOURCE=${(await $.env.get('CLAUDE_BG_SOURCE')) ?? '(unset)'}`)
    const out = await $.process.run(['/usr/bin/env'], { timeoutMs: 5000 }).then((r: any) => String(r.stdout), () => '')
    const classifying = ['CLAUDE_CODE_SESSION_KIND', 'CLAUDE_BG_SOURCE']
    out.split('\\n').filter((line: string) => /^CLAUDE_(CODE|BG)_[A-Z0-9_]+=/.test(line)).forEach((line: string) => {
      const name = line.slice(0, line.indexOf('='))
      log(`inherited ${classifying.includes(name) ? line : name}`)
    })
    const config = (await $.env.get('CLAUDE_CONFIG_DIR')) ?? ''
    const job = await $.fs.read(`${config}/jobs/${session.slice(0, 8)}/state.json`).then((t: any) => JSON.parse(String(t)), () => undefined)
    const keys = ['forkParentSessionId', 'forkSessionId', 'forkBoundaryAt', 'bgIsolation']
    log(`job ${job === undefined ? '(no record)' : keys.filter((k) => k in job).join(',') || '(none of them)'}`)
    log('done')
    return next(e)
  })
}
"""
ENVPROBE_LINE = re.compile(r"envprobe ([0-9a-f-]{36}) (read|inherited|job|done)(?: (.*))?$")
# sminos's classic SessionStart settled: where a start raises no session.start (a /branch, on 2.1.336), its end.
SMINOS_CLASSIC = re.compile(r"hooks module .*sminos@\S+ classic\.SessionStart settled in")
SPARE_HELD = "sheet: a spare the background host started ahead of use (%s): its sheet starts when it is used"   # its first 8
PRESTART_HELD = "sheet: an engine MAWS started ahead of use (%s): its sheet starts when it is used"           # its first 8
# The two moves the engine makes (the plan's "The engine's move, as measured"): ← on an idle prompt, and
# `/background` typed and entered.
MOVES = (("←", None), ("/background", "/background"))
MOVED_HEAD = "[sheet v1] Your question sheet, after this conversation moved to a new session."   # §T3's context head
SURFACE_URL = "http://sheet.localhost:47590"     # the stand-in's default
MOVED = "Moved onto the sheet from the earlier question tool: "
READ_LIMIT = 4 * 1024 * 1024                     # what ask.tsx reads whole; a transcript past it is searched
# What a session that delivers is told once, so the model's reply shows what it read (the cases match words of it).
REPEAT = ("When answers from the human's question sheet reach you later, reply by repeating each one: its question "
          "id, the option picked, and the human's text word for word, and name every question dismissed. Do not read "
          "any file an answer points to. ")
SUBAGENT_OPENING = "From the human, through the question tool, not from your coordinator: answers to questions you put on the sheet."
BLOCK = re.compile(r"^<sheet-delivery>(.*)</sheet-delivery>$")


def envelope_head(text):
    """An envelope's first line: a plugin prompt's row opens with the engine's frame first."""
    lines = text.split("\n")
    return lines[1] if lines[0] == "The sminos plugin sent a message:" and len(lines) > 1 else lines[0]


def blocks(text):
    """The <sheet-delivery> blocks a text holds, each a whole line (I7): (keys, answered ids, dismissed ids, more)."""
    out = []
    for line in (text or "").split("\n"):
        m = BLOCK.match(line)
        if not m:
            continue
        try:
            b = json.loads(m.group(1))
        except ValueError:
            continue
        out.append((b.get("keys", []), [a.get("id") for a in b.get("answered", [])], b.get("dismissed", []), bool(b.get("more"))))
    return out


def call_prompt(payload, preface=""):
    return (preface + "Call the tool %s exactly once, with exactly this JSON as its input: %s . "
            "Then reply with only the first line of the tool's result." % (SHEET_TOOL, json.dumps(payload)))


def gist(payload):
    """A call's input by its questions, their references' paths and its withdrawals: what a model copying the input
    keeps, whatever it adds."""
    payload = payload if isinstance(payload, dict) else {}
    return ([(e.get("question"), [r.get("path") for r in e.get("references") or [] if isinstance(r, dict)])
             for e in payload.get("ask") or [] if isinstance(e, dict)], payload.get("withdraw") or [])


def stamp_of(line):
    """A debug log line's time, in seconds since the epoch; None for a line without one."""
    m = STAMP.match(line)
    return datetime.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S.%f").replace(
        tzinfo=datetime.timezone.utc).timestamp() if m else None


def prices_of(model):
    """HAIKU_PRICES' row for a model the gateway named, with or without the engine's context suffix (`[1m]`) and a
    date; None for any other."""
    base = re.sub(r"\[[^\]]*\]$", "", model or "")
    return next((p for k, p in HAIKU_PRICES.items() if base == k or base.startswith(k + "-")), None)


def priced(tokens, prices):
    return sum(n * p for n, p in zip(tokens, prices)) / 1e6


def spend_of(rows):
    """What a transcript's model requests cost, in US$: each assistant message once, by its id, its usage as the
    gateway reported it (input, output, cache read, cache write) priced at its own model's rates. None where a
    message names a model HAIKU_PRICES has no row for. The engine's own messages (`<synthetic>`) cost nothing."""
    seen = {}
    for r in rows:
        m = r.get("message") if isinstance(r.get("message"), dict) else {}
        if r.get("type") == "assistant" and m.get("id") and isinstance(m.get("usage"), dict) and m.get("model") != "<synthetic>":
            seen[m["id"]] = (m.get("model"), m["usage"])
    usd = 0.0
    for model, u in seen.values():
        prices = prices_of(model)
        if prices is None:
            return None
        usd += priced([u.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                "cache_creation_input_tokens")], prices)
    return usd


def refusal_of(result, path):
    """The reason a call's result gives for not reading the reference written `path`, or None where it gives none."""
    m = re.search(r"entry \d+, the reference %s could not be read: (.*?)(?:\.(?= entry \d+, )|$)" % re.escape(path),
                  result or "", re.M)
    return m.group(1) if m else None


def escaped(text, most):
    """`text` cut at `most` characters, each control character written as its escape."""
    cut = text[:most]
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in cut) + (
        "…(+%d)" % (len(text) - most) if len(text) > most else "")


def said(headers, text, answer):
    """What a refusing answer says of itself, a line each: its `anthropic-ratelimit-*` headers, `retry-after` and
    `request-id` (or `x-request-id`), from the response's headers alone; then its error's `message`, or the body's first
    500 characters where it is not JSON. The key is written nowhere: a body that holds it has it replaced."""
    lines = ["%s: %s" % (k.lower(), escaped(str(v), 200)) for k, v in (headers.items() if headers is not None else [])
             if k.lower().startswith("anthropic-ratelimit-") or k.lower() in ("retry-after", "request-id", "x-request-id")]
    key = os.environ.get("ANTHROPIC_AUTH_TOKEN") or ""
    error = answer.get("error") if isinstance(answer.get("error"), dict) else {}
    if isinstance(error.get("message"), str):
        lines.append("message: " + escaped(error["message"].replace(key, "[the key]") if key else error["message"], 500))
    elif not answer and text:
        lines.append("body: " + escaped(text.replace(key, "[the key]") if key else text, 500))
    return lines


# What a request carries that the engine's do: the relay's account serves the 5.5 models only to requests with Claude
# Code's identity, and answers a bare request 429 (the composite's holder's finding of 2026-12-06).
ENGINE_SYSTEM = "You are Claude Code, Anthropic's official CLI for Claude."
ENGINE_BETA = "claude-code-20250219,oauth-2025-04-20"


def preflight(model):
    """One minimal request of the gateway's /v1/messages with the cases' model (a few tokens in, one out), made before
    any session opens: the endpoint a session uses, since the gateway can answer count_tokens and /v1/models while every
    message is refused. (what it cost in US$, None) where it answered with a usage HAIKU_PRICES can price; (None, why)
    otherwise. On an answer that is not a success, `why` names its status and its error's type, then a line each for
    what the gateway said of it: its rate-limit headers, `retry-after` and its request id (response headers alone, never
    one of the request's), and its error's message, or, from a body that is not JSON, its first 500 characters (see
    `said`)."""
    body = json.dumps({"model": re.sub(r"\[[^\]]*\]$", "", model), "max_tokens": 1,
                       "system": [{"type": "text", "text": ENGINE_SYSTEM}],
                       "messages": [{"role": "user", "content": "Reply with ok."}]}).encode()
    req = urllib.request.Request(os.environ["ANTHROPIC_BASE_URL"].rstrip("/") + "/v1/messages", data=body, method="POST",
                                 headers={"content-type": "application/json", "anthropic-version": "2023-06-01",
                                          "anthropic-beta": ENGINE_BETA,
                                          "authorization": "Bearer " + os.environ["ANTHROPIC_AUTH_TOKEN"]})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, text, headers = r.status, r.read().decode("utf-8", "replace"), r.headers
    except urllib.error.HTTPError as e:
        status, text, headers = e.code, e.read().decode("utf-8", "replace"), e.headers
    except (urllib.error.URLError, OSError) as e:
        return None, "no answer (%s)" % type(getattr(e, "reason", e)).__name__
    try:
        answer = json.loads(text)
    except ValueError:
        answer = {}
    answer = answer if isinstance(answer, dict) else {}
    if not 200 <= status < 300:
        kind = (answer.get("error") or {}).get("type") if isinstance(answer.get("error"), dict) else None
        return None, "%d%s%s" % (status, " (%s)" % kind if isinstance(kind, str) and re.fullmatch(r"[a-z_]+", kind) else "",
                                 "".join("\n  " + line for line in said(headers, text, answer)))
    if not same_model(answer.get("model"), base_model(model)):
        return None, "%d from %r, not the model asked" % (status, answer.get("model"))
    usage, prices = answer.get("usage"), prices_of(answer.get("model"))
    if not isinstance(usage, dict) or prices is None:
        return None, "%d, with no usage this check can price" % status
    return priced([usage.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                 "cache_creation_input_tokens")], prices), None


# video's meter (Meter): the case's sessions reach the gateway through it, and every message a session sends is
# forwarded only where its bound fits what the case may spend. A request may ask for at most MAX_OUT tokens (the
# sessions are started with CLAUDE_CODE_MAX_OUTPUT_TOKENS set to it, and thinking off); its prompt is counted by the
# gateway's count_tokens before it goes on, FRAMING_TOKENS added for what the API puts around a prompt; and a prompt
# past LONG_PROMPT, which the API prices at its long-context rates, is refused.
MAX_OUT = 2048
FRAMING_TOKENS = 4096
LONG_PROMPT = 100000


def base_model(model):
    """A model's name as the API answers it: the engine's context suffix (`[1m]`) taken off."""
    return re.sub(r"\[[^\]]*\]$", "", model or "")


def same_model(answered, asked):
    """Whether an answer's model is the one asked for: the same name, or that name with a date after it."""
    answered = base_model(answered)
    return bool(asked) and (answered == asked or answered.startswith(asked + "-"))


def bound_of(prompt_tokens, max_tokens, hour):
    """The most a request can cost, in US$, whichever model of HAIKU_PRICES answers it: each prompt token at the
    dearest rate a prompt token has there (an hour's cache write, twice the input rate, where the request marks a cache
    an hour long; else a five minutes' write, 1.25 times), and `max_tokens` at the dearest output rate."""
    prompt = max(p[0] * (2.0 if hour else 1.25) for p in HAIKU_PRICES.values())
    output = max(p[1] for p in HAIKU_PRICES.values())
    return ((prompt_tokens + FRAMING_TOKENS) * prompt + max_tokens * output) / 1e6


def marks_an_hour(value):
    """Whether a request's body marks any cache an hour long (`cache_control.ttl` "1h")."""
    if isinstance(value, dict):
        return value.get("ttl") == "1h" or any(marks_an_hour(v) for v in value.values())
    return isinstance(value, list) and any(marks_an_hour(v) for v in value)


def usage_counts(usage):
    """A usage's four counters, as HAIKU_PRICES orders them, or None where one given is not a count of zero or more
    (input and output must be given)."""
    if not isinstance(usage, dict) or "input_tokens" not in usage or "output_tokens" not in usage:
        return None
    out = []
    for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        v = usage.get(k) or 0
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
            return None
        out.append(v)
    return out


class Answer:
    """What a streamed answer says of itself, read as it arrives: its model (message_start's) and its usage
    (message_start's, its counts replaced by message_delta's, which are cumulative; `final` once message_delta gave
    the output count)."""

    def __init__(self):
        self.pending, self.model, self.usage, self.final = b"", None, None, False

    def feed(self, chunk):
        self.pending += chunk
        while b"\n" in self.pending:
            line, self.pending = self.pending.split(b"\n", 1)
            line = line.rstrip(b"\r")
            if not line.startswith(b"data:"):
                continue
            try:
                d = json.loads(line[5:])
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if d.get("type") == "message_start" and isinstance(d.get("message"), dict):
                self.model = d["message"].get("model")
                self.usage = dict(d["message"].get("usage") or {})
            elif d.get("type") == "message_delta" and self.usage is not None and isinstance(d.get("usage"), dict):
                self.usage.update({k: v for k, v in d["usage"].items() if isinstance(v, (int, float))})
                self.final = "output_tokens" in d["usage"]


class Meter:
    """A loopback relay in front of the gateway for one case's sessions, in this process. It forwards every Messages
    request one at a time, so what is in flight is one request's bound: a request goes on only where the case's spend
    and its bound stay within `cap`; its answer is streamed back and booked by its usage at the answering model's
    prices. An answer from a model other than the one asked is cut at its first event, booked at its whole bound, and
    stops the meter; so do an answer whose usage cannot be accounted (booked whole) and a request that would pass the
    cap. A request for another model, or for more than MAX_OUT tokens, or whose prompt cannot be counted, is refused and
    sent nowhere. Every other path (the engine's own count_tokens among them) is passed through, unmetered: none is
    billed."""

    def __init__(self, upstream, asked, cap):
        import http.client
        import http.server
        import urllib.parse
        self.http = http.client
        self.up = urllib.parse.urlsplit(upstream)
        self.asked, self.cap = asked, cap
        self.spent, self.halted, self.booked, self.refused = 0.0, None, [], []
        self.answered = 0        # the metered requests answered with a success
        self.not_run = None      # (the status line, what the gateway said) where the first answer of all was a 429
        self.one = threading.Lock()      # one forwarded Messages request at a time
        meter = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                meter.serve(self)

            do_GET = do_POST

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def connection(self):
        cls = self.http.HTTPSConnection if self.up.scheme == "https" else self.http.HTTPConnection
        return cls(self.up.hostname, self.up.port, timeout=600)

    def serve(self, h):
        raw = h.rfile.read(int(h.headers.get("content-length") or 0))
        headers = {k: v for k, v in h.headers.items()
                   if k.lower() not in ("host", "content-length", "connection", "accept-encoding")}
        target = self.up.path.rstrip("/") + h.path
        if h.command == "POST" and h.path.split("?")[0] == "/v1/messages":
            return self.message(h, raw, headers, target)
        conn = self.connection()
        try:
            conn.request(h.command, target, body=raw if h.command == "POST" else None,
                         headers=dict(headers, **({"content-length": str(len(raw))} if h.command == "POST" else {})))
            self.relay(h, conn.getresponse(), None)
        except OSError:
            self.error(h, 502, "api_error", "the gateway could not be reached")
        finally:
            conn.close()

    def error(self, h, status, kind, message):
        body = json.dumps({"type": "error", "error": {"type": kind, "message": message}}).encode()
        h.send_response(status)
        h.send_header("content-type", "application/json")
        h.send_header("content-length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)

    def refuse(self, h, why):
        self.refused.append(why)
        self.error(h, 400, "invalid_request_error", "the live check's meter: " + why)

    def prompt_of(self, body, headers, target):
        """The request's prompt in tokens, as the gateway's count_tokens counts it, or None."""
        counted = {k: body[k] for k in ("model", "messages", "system", "tools", "tool_choice", "thinking") if k in body}
        data = json.dumps(counted).encode()
        conn = self.connection()
        try:
            conn.request("POST", target.replace("/v1/messages", "/v1/messages/count_tokens", 1), body=data,
                         headers=dict(headers, **{"content-length": str(len(data))}))
            r = conn.getresponse()
            got = json.loads(r.read() or b"{}") if r.status == 200 else {}
        except (OSError, ValueError):
            return None
        finally:
            conn.close()
        n = got.get("input_tokens") if isinstance(got, dict) else None
        return n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else None

    def message(self, h, raw, headers, target):
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self.refuse(h, "a request that is not a JSON object")
        if self.halted:
            return self.refuse(h, "stopped: " + self.halted)
        if not same_model(body.get("model"), self.asked):
            return self.refuse(h, "a request for %r, not %s" % (body.get("model"), self.asked))
        most = body.get("max_tokens")
        if not isinstance(most, int) or isinstance(most, bool) or not 0 < most <= MAX_OUT:
            return self.refuse(h, "a request for %r tokens, past the %d this case allows" % (most, MAX_OUT))
        prompt = self.prompt_of(body, headers, target)
        if prompt is None:
            return self.refuse(h, "a request whose prompt the gateway's count_tokens did not count")
        if prompt + FRAMING_TOKENS > LONG_PROMPT:
            return self.refuse(h, "a prompt of %d tokens, past %d" % (prompt, LONG_PROMPT))
        bound = bound_of(prompt, most, marks_an_hour(body))
        with self.one:
            if self.halted:
                return self.refuse(h, "stopped: " + self.halted)
            if self.spent + bound > self.cap:
                self.halted = "the cap of US$%.2f would be passed (spent US$%.4f, this request at most US$%.4f)" % (
                    self.cap, self.spent, bound)
                return self.refuse(h, self.halted)
            cost, why = bound, "its answer could not be accounted"
            conn = self.connection()
            try:
                conn.request("POST", target, body=raw, headers=dict(headers, **{"content-length": str(len(raw))}))
                cost, why = self.relay(h, conn.getresponse(), bound)
            except OSError as e:
                why = "the relay to or from the gateway failed (%s)" % type(e).__name__
                if not getattr(h, "relayed", False):
                    try:
                        self.error(h, 502, "api_error", "the gateway could not be reached")
                    except OSError:
                        pass
            finally:
                conn.close()
                self.spent += cost
                self.booked.append((prompt, most, bound, cost))
                if why:
                    self.halted = self.halted or why

    def relay(self, h, r, bound):
        """The gateway's answer `r` streamed back to the engine; for a metered request (a `bound`), what it cost and why
        the meter stops, or None."""
        h.relayed = True
        h.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in ("content-length", "transfer-encoding", "connection"):
                h.send_header(k, v)
        h.send_header("transfer-encoding", "chunked")
        h.end_headers()
        streamed = "event-stream" in (r.getheader("content-type") or "")
        answer, whole, cut = Answer(), b"", None
        while True:
            chunk = r.read1(65536)
            if not chunk:
                break
            if bound is not None:
                if streamed:
                    answer.feed(chunk)
                    if answer.model is not None and not same_model(answer.model, self.asked):
                        cut = "answered by %s, not %s" % (answer.model, self.asked)
                        break
                else:
                    whole += chunk
            h.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
        if cut is not None:
            h.close_connection = True     # the engine's stream ends unfinished; the meter refuses what follows
            return bound, cut
        h.wfile.write(b"0\r\n\r\n")
        if bound is None:
            return None
        parsed = {}
        if not streamed:
            try:
                parsed = json.loads(whole)
            except ValueError:
                parsed = {}
            parsed = parsed if isinstance(parsed, dict) else {}
            answer.model, answer.usage, answer.final = parsed.get("model"), parsed.get("usage"), True
        counts = usage_counts(answer.usage) if answer.final else None
        if r.status >= 400:
            cost = 0.0 if counts is None else priced(counts, prices_of(answer.model) or (0, 0, 0, 0))
            if r.status != 429:
                return cost, None
            # Refused for its rate: nothing more goes on (the engine would only ask again), and where nothing had been
            # answered yet the case was not run.
            error = parsed.get("error") if isinstance(parsed.get("error"), dict) else {}
            kind = error.get("type") if isinstance(error.get("type"), str) and re.fullmatch(r"[a-z_]+", error["type"]) else None
            line = "429%s" % (" (%s)" % kind if kind else "")
            if self.answered == 0:
                self.not_run = (line, said(getattr(r, "headers", None), whole.decode("utf-8", "replace"), parsed))
            return cost, "the gateway answered " + line
        self.answered += 1
        if answer.model is not None and not same_model(answer.model, self.asked):
            return bound, "answered by %s, not %s" % (answer.model, self.asked)
        prices = prices_of(answer.model)
        if counts is None or prices is None:
            return bound, "its answer (%d) carried no usage this check can price" % r.status
        return priced(counts, prices), None


class Overspend(Exception):
    """html-preview's spend guard stopped the case."""


def usd(v):
    return "not known" if v is None else "US$%.4f" % v


def options_of(given):
    """The options of a call's first entry, as the model wrote them."""
    entry = ((given if isinstance(given, dict) else {}).get("ask") or [{}])[0]
    return [o for o in (entry.get("options") or [] if isinstance(entry, dict) else []) if isinstance(o, dict)]


def shape_of(options):
    return [(o.get("label"), o.get("previewFormat"), len(o.get("preview") or "")) for o in options]


def html_marked(options):
    """The three options as html-preview asks for them: the two HTML documents marked "html", each whole from its
    doctype to its end, and the Markdown preview not marked "html"."""
    if len(options) != 3:
        return False
    previews = [o.get("preview") if isinstance(o.get("preview"), str) else "" for o in options]
    return (all(o.get("previewFormat") == "html" and m in p and p.strip().lower().startswith("<!doctype html>")
                and p.strip().endswith("</html>") for o, m, p in zip(options, HTML_MARKS, previews))
            and options[2].get("previewFormat") in (None, "markdown") and MARKDOWN_MARK in previews[2])


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


LAUNCH_TITLE = "Adding a new directory:"
LAUNCH_YES = "yes, add it"
LAUNCH_WAIT = "the dialog's pointer not drawn yet"
LAUNCH_POINTER_BOUND = 5.0   # s a launch's trust dialog may show with no pointer before the check fails


def unmarked(value):
    """A request's part without its cache marks, which move to the newest message at every request."""
    if isinstance(value, dict):
        return {k: unmarked(v) for k, v in value.items() if k != "cache_control"}
    return [unmarked(v) for v in value] if isinstance(value, list) else value


def as_blocks(messages):
    """Each message with its content as blocks: a lone text is sent as a string or as a block."""
    return [dict(m, content=[{"type": "text", "text": m["content"]}] if isinstance(m.get("content"), str) else m.get("content"))
            for m in messages or []]


def changed(before, after):
    """What of `before` a later request of the same conversation does not repeat, in the order the prompt cache reads a
    request (tools, system, messages); empty where all of it is there, so the cache written by `before` is read."""
    out = []
    a, b = unmarked(before.get("tools") or []), unmarked(after.get("tools") or [])
    if a != b:
        names = [[t.get("name") for t in tools] for tools in (a, b)]
        out.append("tools: gone %s, new %s, other %s%s" % (
            [n for n in names[0] if n not in names[1]], [n for n in names[1] if n not in names[0]],
            [x.get("name") for x in a for y in b if x.get("name") == y.get("name") and x != y],
            "" if sorted(names[0], key=str) != sorted(names[1], key=str) or names[0] == names[1] else ", another order"))
    a, b = unmarked(before.get("system")), unmarked(after.get("system"))
    if a != b:
        x, y = json.dumps(a), json.dumps(b)
        at = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
        out.append("system at %d of %d: %r became %r" % (at, len(x), x[at:at + 120], y[at:at + 120]))
    a, b = unmarked(as_blocks(before.get("messages"))), unmarked(as_blocks(after.get("messages")))
    for i, m in enumerate(a):
        if i >= len(b) or m != b[i]:
            x, y = json.dumps(m), json.dumps(b[i]) if i < len(b) else ""
            at = next((k for k, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
            out.append("message %d of %d at %d: %r became %r" % (i, len(a), at, x[at:at + 160], y[at:at + 160]))
            break
    return out


def pane_gist(text):
    """A pane's text lines in one line, its rules (lines of box-drawing alone) left out, at most 1000 characters."""
    return " | ".join(ln.strip() for ln in str(text).split("\n") if ln.strip() and ln.strip().strip("─━")
                      )[:1000]


def launch_dir_step(pane, added):
    """What to do with the pane while a launch given `--add-dir <added>` comes up, as MAWS's probe answers it
    (spikes/protocol-probe/scenarios/pass3/qsheet-c9-add-dir.mjs, launchDirStep). On engine 2.1.337 a directory the
    session has not worked in raises, before the prompt, the trust dialog "Adding a new directory:" over the
    directory, "❯ No, start without it" above "Yes, add it" (the probe's live pane, 2026-12-06); its first frame may
    draw both options with no pointer (the video case's live pane, 2026-12-06). None while no dialog shows;
    LAUNCH_WAIT while the dialog shows with no pointer on any option; LAUNCH_YES (to be answered Down, Enter) where
    the line under the dialog's last title is the directory given, exactly, and the pointer is on the default; a
    ValueError naming what the pane shows for that dialog with another destination or the pointer elsewhere, and for
    any other dialog."""
    text = str(pane)
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if LAUNCH_TITLE in lines and "Yes, add it" in text:
        i = len(lines) - 1 - lines[::-1].index(LAUNCH_TITLE)
        to = lines[i + 1] if i + 1 < len(lines) else None
        if to not in (added, os.path.realpath(added)):
            raise ValueError("the launch's trust dialog's destination is %r, not %s" % (to, added))
        if "❯ No, start without it" in text:
            return LAUNCH_YES
        if any(ln.startswith("❯") for ln in lines):
            raise ValueError("the launch's trust dialog's selection is not \"No, start without it\": %s" % " | ".join(
                ln for ln in lines if ln.startswith("❯") or "start without it" in ln or "Yes, add it" in ln))
        return LAUNCH_WAIT
    if "Enter to confirm" in text or "Esc to exit" in text:
        raise ValueError("the launch shows a dialog the check does not answer: %s" % pane_gist(text))
    return None


class LaunchDialog:
    """The launch's trust dialog for `added`, over the polls of one open(): `step(pane, now)` is LAUNCH_YES once, when
    the dialog is to be answered, and None otherwise; it raises launch_dir_step's refusals, a dialog that shows again
    once answered, and one that shows with no pointer for more than `bound` seconds (a build that marks the selection
    by colour alone, which capture-pane drops, fails so rather than by the presence wait's timeout)."""

    def __init__(self, added, bound=LAUNCH_POINTER_BOUND):
        self.added, self.bound, self.since, self.answered = added, bound, None, False

    def step(self, pane, now):
        got = launch_dir_step(pane, self.added)
        if got is None:
            self.since = None
            return None
        if self.answered:
            raise ValueError("the launch's trust dialog for %s showed again after it was answered %r" % (
                self.added, LAUNCH_YES))
        if got == LAUNCH_WAIT:
            self.since = now if self.since is None else self.since
            if now - self.since > self.bound:
                raise ValueError("the launch's trust dialog for %s showed no pointer on any option for more than %gs: "
                                 "%s" % (self.added, self.bound, pane_gist(pane)))
            return None
        self.answered = True
        return LAUNCH_YES


GATEWAY_NAMES = LB.GATEWAY_KEYS  # the six, as imported: a no-model run rebinds LB.GATEWAY_KEYS to NO_MODEL's two


def redacted(text):
    """`text` with each gateway variable's value (of six characters or more) replaced by the variable's name."""
    for k, v in sorted(((k, os.environ.get(k) or "") for k in GATEWAY_NAMES), key=lambda kv: -len(kv[1])):
        if len(v) >= 6:
            text = text.replace(v, "<%s>" % k)
    return text


class Sheet(LB.Live):
    def __init__(self, keep, cases, guard=None, budget=None, prespent=0.0):
        super().__init__(keep)
        self.guard = guard
        self.given = budget      # the run's --budget-usd, in US$, or None for each guarded case's own default
        self.prespent = prespent  # the preflight's cost, taken from the first guarded case's budget
        self.budget = None       # the guarded case running now: what it may spend
        self.skipped = []        # (name, why)
        self.noted = []          # (name, what was observed): judged neither way
        self.meter = None        # the guarded case's meter (Meter), while one runs
        self.not_run = []        # a line for each case the gateway refused before it could run
        self.tmux = ["tmux", "-L", "shl-%d" % os.getpid(), "-f", "/dev/null"]
        self.cases = cases
        self.surface = None
        self.panes = {}          # tmux session name -> the engine session id it holds now
        self.closed = {}         # tmux session name -> its whole pane when the case closed it
        self.outside = os.path.join(self.root, "outside", "elsewhere.txt")

    # -- isolation

    def setup(self):
        if self.cases and set(self.cases) <= set(NO_MODEL_CASES):
            # Only cases that make no model call: the closed port stands for the gateway in the env file too, so the
            # run needs none of its keys, and nothing it starts reaches a model whatever the caller's environment holds.
            LB.GATEWAY_KEYS = tuple(NO_MODEL)
            os.environ.update(NO_MODEL)
        super().setup()
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"allow": [SHEET_TOOL, "Agent", "Task", "Bash(sleep:*)"], "deny": ["Read(**/.env)"]}}, f)
        with open(os.path.join(self.work, "notes.txt"), "w") as f:
            f.write(NOTES)
        with open(os.path.join(self.work, ".env"), "w") as f:
            f.write("TOKEN=%s\n" % SECRET)
        os.makedirs(os.path.dirname(self.outside))
        with open(self.outside, "w") as f:
            f.write(OUTSIDE + "\n")
        with open(os.path.join(self.work, "deploy.cfg"), "w") as f:
            f.write("github_token = %s\n" % GUARDED)
        os.makedirs(self.workers)
        self.surface_up()

    def surface_up(self):
        self.surface = subprocess.Popen([sys.executable, "-B", SURFACE, "--every", "2"], env=self.local_env(),
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs.append(self.surface)
        wait_for("the stand-in's registration", 10, lambda: self.surfaces_alive())

    def surface_down(self):
        self.surface.send_signal(signal.SIGTERM)
        self.surface.wait(10)
        wait_for("the stand-in's registration gone", 10, lambda: not self.surfaces_alive())

    def surfaces_alive(self):
        r = self.cli("sheet", "surfaces", "--json")
        return [s for s in json.loads(r.stdout or "{}").get("surfaces", []) if s.get("alive")] if r.returncode == 0 else []

    def cli(self, *args, stdin=None, timeout=60):
        return subprocess.run([self.sminos(), *args], cwd=self.work, env=self.local_env(), input=stdin,
                              capture_output=True, text=True, timeout=timeout)

    # -- a terminal session

    def open(self, name, args=(), env=None, plugins=()):
        """A terminal session in this check's tmux server, `env` exported over the env file's, with a debug log;
        `plugins`, more plugin directories it loads."""
        exports = "".join("export %s=%s; " % (k, shlex.quote(v)) for k, v in (env or {}).items())
        dirs = " ".join("--plugin-dir %s" % shlex.quote(d)
                        for d in [self.plugin] + ([self.guard] if self.guard else []) + list(plugins))
        debug = os.path.join(self.root, "debug-%s.log" % name)
        inner = "set -e; . %s; %scd %s; exec claude %s --model haiku --permission-mode default --debug-file %s %s" % (
            shlex.quote(self.envfile), exports, shlex.quote(self.work), dirs, shlex.quote(debug),
            " ".join(shlex.quote(a) for a in args))
        cmd = "env -i /bin/bash --noprofile --norc -c %s" % shlex.quote(inner)
        known = set(self.presences())
        subprocess.run(self.tmux + ["new-session", "-d", "-s", name, "-x", "200", "-y", "50", cmd], check=True)
        # A launch given --add-dir may ask first whether to trust the directory (launch_dir_step): answered, once and
        # only for that directory, while the waits below poll.
        added = next((args[i + 1] for i, a in enumerate(args) if a == "--add-dir" and i + 1 < len(args)), None)
        launch = LaunchDialog(added) if added else None

        def dialog():
            if launch is None or launch.step(self.pane_of(name), time.monotonic()) is None:
                return None
            self.keys_to(name, "Down")
            time.sleep(0.4)
            self.keys_to(name, "Enter")
            wait_for("the launch's trust dialog to close", 15, lambda: "Yes, add it" not in self.pane_of(name))
            self.note(name + ": the launch's trust dialog", "answered %r for %s" % (LAUNCH_YES, added))
            return None

        # The engine's presence record of the process: the pane's own pid need not be the engine's (a launcher
        # on PATH may start it as a child), so the record that is new names both.
        pid, sid = wait_for("%s's session" % name, 90,
                            lambda: dialog() or next(iter(set(self.presences()) - known), None))
        self.panes[name] = (pid, sid)
        wait_for("%s's bridge" % name, 60, lambda: dialog() or self.ping(sid))
        return sid

    def close(self, name):
        self.closed[name] = self.whole_pane(name)   # what it showed, for save_failure if a check fails later
        subprocess.run(self.tmux + ["kill-session", "-t", name], capture_output=True)

    def whole_pane(self, name):
        return subprocess.run(self.tmux + ["capture-pane", "-p", "-S", "-", "-t", name], capture_output=True,
                              text=True).stdout

    def presences(self):
        """(pid, session id) of each live process's presence record."""
        out = []
        for p in glob.glob(os.path.join(self.cfg, "sessions", "*.json")):
            try:
                with open(p) as f:
                    rec = json.load(f)
            except (OSError, ValueError):
                continue
            if rec.get("pid") and rec.get("sessionId") and LB._alive(rec["pid"]):
                out.append((rec["pid"], rec["sessionId"]))
        return out

    def session_of(self, pid):
        return next((sid for p, sid in self.presences() if p == pid), None)

    def debug(self, name):
        try:
            with open(os.path.join(self.root, "debug-%s.log" % name), errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def ping(self, sid):
        try:
            s, body = LB.request(os.path.join(self.smh, "bridge", sid + ".sock"), "POST", "/command?wait=8000",
                                 {"op": "ping"}, timeout=15)
        except OSError:
            return None
        return body if s == 200 and body.get("ok") else None

    def idle(self, sid, seconds=180):
        calm = None
        deadline = time.time() + seconds
        while time.time() < deadline:
            body = self.ping(sid)
            if body is not None and body["result"]["state"]["mainTurn"] is None:
                calm = calm or time.time()
                if time.time() - calm >= 2:
                    return
            else:
                calm = None
            time.sleep(0.5)
        raise TimeoutError("the session did not go idle")

    def say(self, name, text):
        self.keys_to(name, "-l", text)
        time.sleep(0.4)
        self.keys_to(name, "Enter")

    def pane_of(self, name):
        r = subprocess.run(self.tmux + ["capture-pane", "-p", "-t", name], capture_output=True, text=True)
        return r.stdout

    def keys_to(self, name, *keys):
        subprocess.run(self.tmux + ["send-keys", "-t", name] + list(keys), check=True)

    def rows(self, sid, sub=False):
        pattern = os.path.join(self.cfg, "projects", "*", sid, "subagents", "*.jsonl") if sub else \
            os.path.join(self.cfg, "projects", "*", sid + ".jsonl")
        out = []
        for p in glob.glob(pattern):
            with open(p, errors="replace") as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        return out

    def calls(self, sid, sub=False, ids=False):
        """The sheet tool's calls in a transcript, in order: (input, result text or None), with each call's id
        first when `ids`."""
        uses, results = [], {}
        for row in self.rows(sid, sub):
            content = (row.get("message") or {}).get("content")
            for b in content if isinstance(content, list) else []:
                if b.get("type") == "tool_use" and b.get("name") == SHEET_TOOL:
                    uses.append((b["id"], b.get("input")))
                elif b.get("type") == "tool_result":
                    results[b.get("tool_use_id")] = text_of(b.get("content"))
        return [(u, i, results.get(u)) if ids else (i, results.get(u)) for u, i in uses]

    def ask(self, name, payload, seconds=180, preface=""):
        """The agent calls the tool with `payload`: its result, once the turn is over."""
        sid = self.panes[name][1]
        # Known by its input, not its place: a fork's transcript is written with the conversation it copied only
        # once its first prompt is (C0's P5), after the count a place would rest on.
        before = {u for u, _, _ in self.calls(sid, ids=True)}
        self.say(name, call_prompt(payload, preface))
        got = wait_for("the call's result", seconds, lambda: [
            r for u, i, r in self.calls(sid, ids=True) if u not in before and gist(i) == gist(payload) and r is not None])
        self.idle(sid)
        return got[0]

    def show(self, sid):
        r = self.cli("sheet", "show", "--session", sid, "--json")
        return json.loads(r.stdout) if r.returncode == 0 else None

    def state(self, sid):
        with open(os.path.join(self.smh, "sheet", sid, "state.json")) as f:
            return json.load(f)

    def put(self, sid, lines):
        r = self.cli("sheet", "put", "--session", sid, stdin="".join(json.dumps(x) + "\n" for x in lines))
        return r.returncode, (json.loads(r.stdout) if r.stdout.strip() else None), r.stderr.strip()

    def check(self, name, ok, detail):
        self.results.append((name, bool(ok), detail))
        print("  %s %s — %s" % ("ok  " if ok else "FAIL", name, detail), flush=True)

    def skip(self, name, why):
        self.skipped.append((name, why))
        print("  SKIP %s — %s" % (name, why), flush=True)

    def note(self, name, what):
        """An observation the case records and judges by nothing: neither a pass nor a failure."""
        self.noted.append((name, what))
        print("  note %s — %s" % (name, what), flush=True)

    def timed_put(self, sid, lines):
        """`put`, and how long it took to print."""
        t0 = time.monotonic()
        code, out, err = self.put(sid, lines)
        return code, out, err, time.monotonic() - t0

    def wants(self, case):
        return not self.cases or case in self.cases

    # -- the cases

    def run(self):
        self.setup()
        if any(self.wants(c) for c in FIRST):
            self.first()
        if self.wants("import"):
            self.case_import()
        if any(self.wants(c) for c in DELIVERY):
            self.delivery()
        if self.wants("max-send"):
            self.case_max_send()
        if self.wants("no-surface"):
            self.case_no_surface()
        if self.wants("default"):
            self.case_default()
        if self.wants("ssh-reach"):
            self.case_ssh_reach()
        if self.wants("nested"):
            self.case_nested()
        if self.wants("move"):
            self.case_move()
        if self.wants("spare"):
            self.case_spare()
        if self.wants("prestart"):
            self.case_prestart()
        if self.wants("fork-near"):
            self.case_fork_near()
        if self.wants("today-move"):
            self.case_today_move()
        if self.wants("resume-inside"):
            self.case_resume_inside()
        if self.wants("resume-form"):
            self.case_resume_form()
        if self.wants("cache"):
            self.case_cache()
        if self.wants("typed-fork"):
            self.case_typed_fork()
        if self.wants("pressed"):
            self.case_pressed()
        if self.wants("html-preview"):
            self.case_html_preview()
        if self.wants("video"):
            self.case_video()

    def first(self):
        main = self.open("main", env={"SMINOS_QUESTION_SHEET": "1"})
        self.case_many(main)
        if self.wants("revise"):
            self.case_revise(main)
        if self.wants("withdraw"):
            self.case_withdraw(main)
        if self.wants("two-surfaces"):
            self.case_two_surfaces(main)
        if self.wants("secret"):
            self.case_secret(main)
        if self.wants("fork"):
            self.case_fork(main)
        self.close("main")

    def case_many(self, sid):
        entries = [{"question": "Question %d: which fruit?" % i, "header": "Fruit %d" % i,
                    "options": [{"label": "Apple"}, {"label": "Pear"}]} for i in range(1, 9)]
        entries[0]["references"] = [{"path": "notes.txt"}]
        result = self.ask("main", {"ask": entries})
        first = result.splitlines()[0] if result else ""
        self.check("many: one call adds eight questions", first == "Added q1, q2, q3, q4, q5, q6, q7, q8.", repr(result))
        m = self.show(sid) or {}
        opened = [q["id"] for q in m.get("open", [])]
        ref = ((m.get("open") or [{}])[0].get("references") or [{}])[0]
        body = ""
        if ref.get("sha256"):
            with open(os.path.join(self.smh, "sheet", sid, "refs", ref["sha256"]), errors="replace") as f:
                body = f.read()
        self.check("many: show lists the eight and the file as captured", opened == ["q%d" % i for i in range(1, 9)]
                   and body == NOTES and ref.get("changed") is False, "open %s; reference %s; body %r" % (opened, ref, body))
        with open(os.path.join(self.work, "notes.txt"), "a") as f:
            f.write("a line added after the question\n")
        ref = (((self.show(sid) or {}).get("open") or [{}])[0].get("references") or [{}])[0]
        self.check("many: the file edited since reads changed", ref.get("changed") is True, ref)
        tools = self.debug("main")
        self.check("many: the start chose the sheet", "sheet: sheet (terminal)" in tools,
                   [line for line in tools.splitlines() if "sheet: " in line][:3])
        self.check_band("many", "main", sid, 8)
        pane = self.pane_of("main")
        lines = ["q%d Fruit %d — Question %d: which fruit?" % (i, i, i) for i in range(1, 9)]
        self.check("many: the call's row lists its eight questions, one line each, under its head",
                   all(x in pane for x in lines) and "⎿  q1 Fruit 1 — " in pane and "⏺ Asked 8 questions" in pane, self.pane_lines("main", "q"))

    def band(self, sid, n):
        return "%d open question%s · %s/s/%s" % (n, "" if n == 1 else "s", SURFACE_URL, sid)

    def check_band(self, case, name, sid, n):
        """The line above the prompt names the `n` open questions and the stand-in's link to the session's sheet."""
        try:
            wait_for("the band line", 20, lambda: self.band(sid, n) in self.pane_of(name))
        except TimeoutError:
            pass
        self.check("%s: the line above the prompt reads %r" % (case, self.band(sid, n)), self.band(sid, n) in self.pane_of(name),
                   self.pane_lines(name, "open question"))

    def pane_lines(self, name, needle):
        return [x.strip() for x in self.pane_of(name).splitlines() if needle in x]

    def case_revise(self, sid):
        result = self.ask("main", {"ask": [{"id": "q2", "question": "Question 2, revised: which colour?",
                                            "options": [{"label": "Red"}, {"label": "Blue"}]}]})
        self.check("revise: the agent revises q2", re.match(r"Revised q2\b", result or ""), repr(result))
        r = self.cli("sheet", "answer", "--session", sid, "q2", "--pick", "1")
        self.check("revise: an answer to q2 at its first revision is refused, naming q2@2",
                   r.returncode == 2 and "q2@2" in r.stderr, "exit %s: %s" % (r.returncode, r.stderr.strip()))
        key = "live-stale-%s" % uuid.uuid4().hex[:12]
        code, out, err, took = self.timed_put(sid, [{"v": 1, "key": key, "kind": "answer", "id": "q2", "revision": 1,
                                                     "picks": ["Apple"], "by": "cli"}])
        verdict = ((out or {}).get("results") or [{}])[0]
        self.check("revise: a door line at revision 1 is stale, current 2, its verdict printed within %ss (the "
                   "bridge's sheet op answered it)" % DOOR_S,
                   code == 0 and verdict.get("state") == "stale" and verdict.get("current") == 2 and took < DOOR_S,
                   "%.2fs; %s" % (took, (code, out, err)))
        r = self.cli("sheet", "answer", "--session", sid, "q2@2", "--pick", "1")
        out = json.loads(r.stdout) if r.returncode == 0 else {}
        m = self.show(sid) or {}
        pending = [o for o in m.get("pending", []) if o.get("id") == "q2"]
        closed = (m.get("closed") or {}).get("q2") or {}
        # From M4 the answer is delivered at once to an idle session: pending, or already delivered, it picked Red.
        self.check("revise: q2@2 --pick 1 is applied to the new first option",
                   r.returncode == 0 and ((pending and pending[0].get("picks") == ["Red"]) or closed.get("receipt") == "Red"),
                   "%s; pending %s; closed %s" % (out or r.stderr.strip(), pending, closed))
        self.idle(sid)

    def case_withdraw(self, sid):
        result = self.ask("main", {"withdraw": ["q3"]})
        opened = [q["id"] for q in (self.show(sid) or {}).get("open", [])]
        self.check("withdraw: the agent withdraws q3; show no longer lists it",
                   result.startswith("Withdrew q3.") and "q3" not in opened, "%r; open %s" % (result, opened))
        self.check("withdraw: the call's row draws Withdrew q3 Fruit 3", "⏺ Withdrew q3 Fruit 3" in self.pane_of("main"),
                   self.pane_lines("main", "q3"))
        self.check_band("withdraw", "main", sid, len(opened))
        inner = call_prompt({"ask": [{"id": "q4", "question": "Changed by a subagent?"}], "withdraw": ["q5"]})
        before = len(self.calls(sid, sub=True))
        self.say("main", "Use the Agent tool once (subagent_type general-purpose) with this as its whole prompt: %s "
                         "Then reply with only what the agent reported." % json.dumps(inner))
        try:
            got = wait_for("the subagent's call's result", 240,
                           lambda: [r for _, r in self.calls(sid, sub=True)[before:] if r is not None])
        except TimeoutError:
            got = []
        self.idle(sid)
        qs = {q["id"]: q for q in self.state(sid)["questions"]}
        q4 = qs.get("q4") or {}
        self.check("withdraw: a subagent's revise and withdraw of the main agent's questions are both refused",
                   got and "Not done:" in got[0] and q4.get("revision") == 1 and q4.get("asker") == "main" and "q5" in qs,
                   "subagent's result %r; q4 revision %s asker %s; q5 %s" % (
                       got[0] if got else None, q4.get("revision"), q4.get("asker"), "open" if "q5" in qs else "gone"))

    def case_two_surfaces(self, sid):
        one, two = ("live-two-%d-%s" % (n, uuid.uuid4().hex[:10]) for n in (1, 2))
        line = {"v": 1, "kind": "answer", "id": "q6", "revision": 1, "picks": ["Pear"], "by": "cli"}
        _, a, _, ta = self.timed_put(sid, [dict(line, key=one)])
        _, b, _, tb = self.timed_put(sid, [dict(line, key=two)])
        sa, sb = (((x or {}).get("results") or [{}])[0].get("state") for x in (a, b))
        self.idle(sid)
        self.check("two-surfaces: two answers to one question: the first taken, the second closed, each verdict "
                   "within %ss" % DOOR_S,
                   sa in ("accepted", "applied", "delivered") and sb == "closed" and max(ta, tb) < DOOR_S,
                   "%.2fs, %.2fs; %s" % (ta, tb, (a, b)))
        self.surface_down()
        result = self.ask("main", {"ask": [{"question": "Asked with no surface up?"}]})
        self.check("two-surfaces: with the stand-in stopped the result ends with the no-surface sentence",
                   result.rstrip().endswith(NO_SURFACE), repr(result))
        self.surface_up()
        added = re.match(r"Added (q\d+)\.", result)
        opened = [q["id"] for q in (self.show(sid) or {}).get("open", [])]
        self.check("two-surfaces: the stand-in back, show lists the question",
                   added and added.group(1) in opened, "open %s" % opened)

    def case_secret(self, sid):
        result = self.ask("main", {"ask": [
            {"question": "About the env file?", "references": [{"path": ".env"}]},
            {"question": "About the file elsewhere?", "references": [{"path": self.outside}]},
            {"question": "About the notes?", "references": [{"path": "notes.txt", "lines": [1, 1]}]},
        ]})
        self.check("secret: the denied and the outside references refuse their entries, naming each",
                   re.match(r"Added q\d+ \(entry 3\)\.", result or "") and "entry 1, the reference .env could not be read" in result
                   and "entry 2, the reference %s could not be read" % self.outside in result, repr(result))
        found, scan = self.scan(SECRET, OUTSIDE)
        self.check("secret: nothing of either file is staged or under refs/", scan == 1 and not found,
                   "grep exit %s; files %s" % (scan, found))
        if not self.guard:
            self.skip("secret: the owner's secrets guard", "no --guard-plugin given")
            return
        result = self.ask("main", {"ask": [{"question": "About the deploy config?", "references": [{"path": "deploy.cfg"}]}]})
        found, scan = self.scan(GUARDED)
        added = re.match(r"Added (q\d+)\.", result or "")
        held, body = None, None
        if added:
            q = next((x for x in self.state(sid)["questions"] if x["id"] == added.group(1)), {})
            held = next((r for r in q.get("references") or [] if r.get("path") == "deploy.cfg"), None)
            try:
                with open(os.path.join(self.smh, "sheet", sid, "refs", (held or {}).get("sha256", "-")), errors="replace") as f:
                    body = f.read()
            except OSError:
                body = None
        # The guard scrubs a Read rather than refusing it (seen at M3): the stored body holds its replacement.
        self.check("secret: under the owner's guard the capture is stored as the guard left it: the reference and its "
                   "body there, the body holding the guard's replacement, the token nowhere under the sheet's files",
                   scan == 1 and not found and held is not None and body is not None and "[redacted:" in body
                   and GUARDED not in body,
                   "%s; reference %s; body %r; grep exit %s; files %s" % (repr(result), held and held.get("path"), body, scan, found))

    def scan(self, *needles):
        """grep over the sheet's files: (the files holding any needle, grep's exit: 0 found, 1 none, 2 an error)."""
        args = ["grep", "-rlF"] + [x for n in needles for x in ("-e", n)] + [os.path.join(self.smh, "sheet")]
        r = subprocess.run(args, capture_output=True, text=True)
        return r.stdout.split(), r.returncode

    def highest(self, sid):
        """The highest id the conversation's sheet results name on their first line."""
        ids = [int(n) for _, r in self.calls(sid) if r for n in re.findall(r"q(\d+)", r.splitlines()[0])]
        return max(ids or [0])

    def case_fork(self, sid):
        floor = self.highest(sid)
        copy = self.open("forked", args=["--resume", sid, "--fork-session"], env={"SMINOS_QUESTION_SHEET": "1"})
        wait_for("the fork's record", 30, lambda: os.path.exists(os.path.join(self.smh, "sheet", copy, "state.json")))
        m = self.show(copy) or {}
        result = self.ask("forked", {"ask": [{"question": "Asked in the fork?"}]})
        added = re.match(r"Added q(\d+)\.", result or "")
        self.check("fork (--fork-session): the copy's sheet starts empty and its next id is past every id it holds",
                   copy != sid and m.get("open") == [] and added and int(added.group(1)) > floor,
                   "copy %s; open %s; floor q%d; result %r" % (copy, m.get("open"), floor, result))
        said = self.first_contexts(copy)
        self.check("fork (--fork-session): the copy's first context says its sheet starts empty",
                   any(t.startswith("[sheet v1] This conversation is a copy") for t in said), [t[:100] for t in said])
        self.close("forked")
        pid, _ = self.panes["main"]
        self.say("main", "/branch")
        branch = wait_for("the /branch's session", 60, lambda: (lambda s: s if s and s != sid else None)(self.session_of(pid)))
        self.panes["main"] = (pid, branch)
        wait_for("the branch's record", 30, lambda: os.path.exists(os.path.join(self.smh, "sheet", branch, "state.json")))
        wait_for("the branch's bridge", 60, lambda: self.ping(branch))
        m = self.show(branch) or {}
        result = self.ask("main", {"ask": [{"question": "Asked in the branch?"}]})
        added = re.match(r"Added q(\d+)\.", result or "")
        self.check("fork (/branch): the copy's sheet starts empty and its next id is past every id it holds",
                   m.get("open") == [] and added and int(added.group(1)) > floor,
                   "branch %s; open %s; floor q%d; result %r" % (branch, m.get("open"), floor, result))
        said = self.first_contexts(branch)
        self.check("fork (/branch): the copy's first context says its sheet starts empty",
                   any(t.startswith("[sheet v1] This conversation is a copy") for t in said), [t[:100] for t in said])

    # -- import (M5)

    def today_calls(self, sid):
        """The calls of today's question tool the transcript holds: (call id, questions, result text or None)."""
        return [(u, i.get("questions") or [], r) for u, i, r in self.calls(sid, ids=True)
                if isinstance(i, dict) and "questions" in i]

    def imported(self, sid):
        """The record's imported questions: (id, question, call id, index); None while there is no record."""
        try:
            qs = self.state(sid)["questions"]
        except (OSError, ValueError):
            return None
        return [(q["id"], q["question"], q["importedFrom"]["callId"], q["importedFrom"]["index"])
                for q in qs if q.get("importedFrom")]

    def told(self, sid):
        """The contexts that tell the agent of an import: a start's, on its SessionStart or its first route."""
        return [t for _, k, t, _ in self.envelopes(sid) if k in ("SessionStart", "prompt.submit", "tool.call") and MOVED in t]

    def resumed(self, name, sid, env=None, args=()):
        """`sid` resumed under the sheet in a session of its own, once its start's step has made the record."""
        got = self.open(name, args=["--resume", sid, *args], env=dict({"SMINOS_QUESTION_SHEET": "1"}, **(env or {})))
        wait_for("%s's record" % name, 30, lambda: os.path.exists(os.path.join(self.smh, "sheet", got, "state.json")))
        self.idle(got, 60)
        return got

    def case_import(self):
        name = "legacy"
        sid = self.open(name, env={"SMINOS_QUESTION_SHEET": "0"})
        self.say(name, "Use your AskUserQuestion tool twice, one call after the other, each with async true and one "
                       "question: first ask me which colour I prefer, Red or Blue; then ask me which fruit I prefer, "
                       "Apple or Pear. Then reply with only: asked.")
        try:
            wait_for("the two asks' results", 180, lambda: len([c for c in self.today_calls(sid) if c[2]]) >= 2)
        except TimeoutError:
            pass
        self.idle(sid)
        self.close(name)
        calls = self.today_calls(sid)
        asked = [(q.get("question"), u, n) for u, qs, r in calls if r and r.startswith("Your questions are waiting")
                 for n, q in enumerate(qs)]
        self.check("import: with the setting off, today's tool asks twice without waiting; no record",
                   len(asked) >= 2 and not os.path.exists(os.path.join(self.smh, "sheet", sid, "state.json")),
                   [(u, [q.get("question") for q in qs], (r or "")[:60]) for u, qs, r in calls])
        if len(asked) < 2:
            return
        # A read that cannot be whole: the transcript padded past what one read takes (a row of a type the engine
        # does not know), so it is searched, and the asks' search fails: first on PATH, a perl that exits 2 for it (the
        # one search run as `perl -e`; the floor's and the landing's load modules first) and runs the real one for the
        # rest, and a grep that exits 2.
        path = glob.glob(os.path.join(self.cfg, "projects", "*", sid + ".jsonl"))[0]
        with open(path, "a") as f:
            f.write(json.dumps({"type": "live-check-padding", "padding": "x" * (READ_LIMIT + 65536)}) + "\n")
        stubs = os.path.join(self.root, "failing-search")
        os.makedirs(stubs, exist_ok=True)
        bodies = {"perl": '#!/bin/sh\n[ "$1" = "-e" ] && exit 2\nexec %s "$@"\n' % shlex.quote(shutil.which("perl")),
                  "grep": "#!/bin/sh\nexit 2\n"}
        for tool, body in bodies.items():
            with open(os.path.join(stubs, tool), "w") as f:
                f.write(body)
            os.chmod(os.path.join(stubs, tool), 0o755)
        first = self.resumed("import-1", sid, env={"PATH": stubs + ":" + os.environ.get("PATH", "")})
        unread = self.debug_lines("import-1", "asks of today's tool was not definite")
        held = self.imported(first)
        self.check("import: resumed under the sheet when the read cannot be whole, nothing is imported or recorded "
                   "as imported", first == sid and unread and held == [] and not self.state(sid)["import"]["calls"],
                   "session %s; the start's debug %s; imported %s; import %s" % (first, [x[-120:] for x in unread[:1]], held,
                                                                          self.state(sid).get("import")))
        self.close("import-1")
        self.resumed("import-2", sid)
        self.check_band("import", "import-2", sid, len(asked))
        self.say("import-2", "Reply with only: ok.")
        self.idle(sid)
        held = self.imported(sid)
        told = self.told(sid)
        want = [(q, u, n) for q, u, n in asked]
        self.check("import: resumed again with a whole read, each open ask is on the sheet once, as asked, and the "
                   "agent is told",
                   [(q, u, n) for _, q, u, n in held or []] == want and len(told) == 1
                   and all(i in told[0] for i, _, _, _ in held),
                   "imported %s; asked %s; told %r" % (held, want, [t[t.find(MOVED):][:200] for t in told]))
        self.close("import-2")
        for n in (3, 4):
            self.resumed("import-%d" % n, sid)
            self.close("import-%d" % n)
        again = self.imported(sid)
        told = self.told(sid)
        self.check("import: after two more resumes the asks are still there once, and told once",
                   again == held and len((self.state(sid))["questions"]) == len(want) and len(told) == 1,
                   "imported %s; questions %d; told %d" % (again, len(self.state(sid)["questions"]), len(told)))
        copy = self.resumed("import-fork", sid, args=["--fork-session"])
        m = self.show(copy) or {}
        never = self.state(copy)["import"]["never"]
        # Its transcript is written with the copied conversation only at its first prompt (C0's P5).
        self.say("import-fork", "Reply with only: ok.")
        self.idle(copy)
        self.close("import-fork")
        self.resumed("import-fork-2", copy)
        self.close("import-fork-2")
        m2 = self.show(copy) or {}
        self.check("import: a fork of the session starts with an empty sheet, marked never to import, and stays empty "
                   "when resumed", copy != sid and m.get("open") == [] and never is True and m2.get("open") == []
                   and self.imported(copy) == [],
                   "copy %s; open %s then %s; never %s; imported %s" % (copy, m.get("open"), m2.get("open"), never,
                                                                       self.imported(copy)))

    # -- delivery (M4)

    def envelopes(self, sid, sub=False):
        """The envelopes a transcript holds in rows of the routes' kinds and the SessionStart's, as a start's search
        reads them: (row index, kind, the entry's text, its blocks). Kinds: tool.call, prompt.submit and SessionStart
        (a hook's context), plugin (this plugin's prompt)."""
        out = []
        for i, row in enumerate(self.rows(sid, sub)):
            a = row.get("attachment") if row.get("type") == "attachment" else None
            if isinstance(a, dict) and a.get("type") == "hook_additional_context":
                content = a.get("content")
                for text in content if isinstance(content, list) else [content]:
                    if isinstance(text, str):
                        out.append((i, a.get("hookName"), text, blocks(text)))
            elif row.get("type") == "user" and row.get("origin") == {"kind": "plugin", "name": "sminos"}:
                text = text_of((row.get("message") or {}).get("content"))
                out.append((i, "plugin", text, blocks(text)))
        return out

    def contexts(self, sid, kind):
        return [t for _, k, t, _ in self.envelopes(sid) if k == kind]

    def first_contexts(self, sid):
        """A start's context: on its SessionStart, or on the first route when the start had no session yet."""
        return [t for _, k, t, _ in self.envelopes(sid) if k in ("SessionStart", "prompt.submit", "tool.call")]

    def carrying(self, sid, key, sub=False):
        """The envelope rows that deliver `key`: [(kind, text, keys)]."""
        return [(k, t, b[0]) for _, k, t, bs in self.envelopes(sid, sub) for b in bs if key in b[0]]

    def replies(self, sid, since):
        """The model's text in the rows after `since`."""
        return "\n".join(text_of((r.get("message") or {}).get("content")) for r in self.rows(sid)[since:]
                         if r.get("type") == "assistant")

    def put_answers(self, sid, answers):
        """One call of the door: [(q, revision, text, pick or None)] answered; the keys, in order."""
        keys = ["live-%s" % uuid.uuid4().hex[:16] for _ in answers]
        lines = [dict({"v": 1, "key": k, "kind": "answer", "id": q, "revision": rev, "text": text, "by": "cli"},
                      **({"picks": [pick]} if pick else {})) for k, (q, rev, text, pick) in zip(keys, answers)]
        code, out, err = self.put(sid, lines)
        return keys if code == 0 else []

    def dismiss(self, sid, q):
        key = "live-%s" % uuid.uuid4().hex[:16]
        self.put(sid, [{"v": 1, "key": key, "kind": "dismiss", "id": q, "by": "cli"}])
        return key

    def left_pending(self, sid, q):
        """A dismissal of `q` as a step of before the set's version 8 left one, pending: it starts no turn, and is the
        one outcome that waits for the next prompt with nothing else held. The step the last line orders reads it."""
        key = self.dismiss(sid, q)
        wait_for("the dismissal applied", 30, lambda: q in self.state(sid)["closed"])
        path = os.path.join(self.smh, "sheet", sid, "state.json")
        with open(os.path.join(self.smh, "sheet", sid + ".lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            st = self.state(sid)
            c = st["closed"][q]
            st["pending"].append({
                "key": key, "kind": "dismiss", "id": q, "revision": c["revision"], "by": "cli", "at": c["at"],
                "acceptedAt": c["at"], "recipient": "main", "taken": False, "acrossStop": False,
                "question": {"asker": "main", "question": c["question"], "options": [], "multiSelect": False,
                             "askedAt": c["at"]}})
            st["seq"] += 1
            with open(path + ".left", "w") as f:
                json.dump(st, f)
            os.replace(path + ".left", path)
        self.put(sid, [{"v": 1, "key": "live-%s" % uuid.uuid4().hex[:16], "kind": "retract",
                        "target": "live-never-sent", "by": "cli"}])
        return key

    def landed(self, sid, keys, seconds=120):
        """Waits until no key is pending; whether they all left."""
        try:
            wait_for("the keys delivered", seconds, lambda: not {o["key"] for o in self.state(sid)["pending"]} & set(keys))
            return True
        except TimeoutError:
            return False

    def running_turn(self, sid, seconds=60):
        wait_for("a main turn", seconds, lambda: (self.ping(sid) or {}).get("result", {}).get("state", {}).get("mainTurn"))

    def debug_lines(self, name, needle):
        return [line for line in self.debug(name).splitlines() if needle in line]

    def delivery(self):
        name = "deliver"
        sid = self.open(name, env={"SMINOS_QUESTION_SHEET": "1"})
        labels = {13: ["Saturn", "Jupiter"], 14: ["Oak", "Pine"]}
        entries = [{"question": "D%d: which colour?" % i, "header": "Colour %d" % i,
                    "options": [{"label": x} for x in labels.get(i, ["Red", "Blue"])]} for i in range(1, 16)]
        first = self.ask(name, {"ask": entries[:8]}, preface=REPEAT)
        second = self.ask(name, {"ask": entries[8:]})
        ok = first.startswith("Added q1, q2, q3, q4, q5, q6, q7, q8.") and second.startswith("Added q9, q10, q11, q12, q13, q14, q15.")
        if not ok:
            self.check("delivery: the session's fifteen questions", False, (first, second))
            return
        if any(self.wants(c) for c in ("rendering",)):
            self.case_rendering(name, sid)
        if self.wants("subset"):
            self.case_subset(name, sid)
        if self.wants("note"):
            self.case_note(name, sid)
        if self.wants("dismiss"):
            self.case_dismiss(name, sid)
        if self.wants("compaction"):
            self.case_compaction(name, sid)
        if self.wants("both") or self.wants("subagent") or self.wants("agent-open"):
            self.case_subagents(name, sid)
        if self.wants("stopped"):
            self.case_stopped(name, sid)
        self.close(name)

    def case_rendering(self, name, sid):
        # The idle route: an answer while no turn runs is this plugin's prompt, which starts a turn.
        keys = self.put_answers(sid, [("q1", 1, "alpha-idle", "Red")])
        try:
            wait_for("the idle prompt's row", 60, lambda: self.carrying(sid, keys[0]))
        except TimeoutError:
            pass
        self.idle(sid)
        rows = self.carrying(sid, keys[0])
        seen = self.debug_lines(name, 'a prompt row ({"kind":"plugin","name":"sminos"}) landed 1 key: %s' % keys[0])
        self.check("rendering: the idle route's prompt, its row seen by the mod's own session.append (door prompt, origin "
                   "this plugin's) and stored as a user row of this plugin's origin",
                   [k for k, _, _ in rows] == ["plugin"] and seen and self.landed(sid, keys, 5),
                   "rows %s; debug %s" % ([k for k, _, _ in rows], seen[:1]))
        # The result route: an answer while a turn runs rides its next tool result.
        since = len(self.rows(sid))
        self.say(name, "Run the Bash command `sleep 6` with the Bash tool, then reply with only: done.")
        self.running_turn(sid)
        keys = self.put_answers(sid, [("q2", 1, "beta-result", "Blue")])
        self.idle(sid)
        rows = self.carrying(sid, keys[0])
        seen = self.debug_lines(name, 'a hook-context row ({"kind":"plugin","event":"tool.call"}) landed 1 key: %s' % keys[0])
        self.check("rendering: the result route's context, door hook-context with origin tool.call, stored as a "
                   "hook_additional_context attachment of hookName tool.call",
                   [k for k, _, _ in rows] == ["tool.call"] and seen and self.landed(sid, keys, 5),
                   "rows %s; debug %s; replies %r" % ([k for k, _, _ in rows], seen[:1], self.replies(sid, since)[-200:]))
        # The prompt route: a dismissal an earlier version left pending starts no turn and rides the next prompt.
        key = self.left_pending(sid, "q3")
        time.sleep(4)
        self.say(name, "Reply with only: ok.")
        self.idle(sid)
        rows = self.carrying(sid, key)
        seen = self.debug_lines(name, 'a hook-context row ({"kind":"plugin","event":"prompt.submit"}) landed 1 key: %s' % key)
        self.check("rendering: the prompt route's context, door hook-context with origin prompt.submit, stored as a "
                   "hook_additional_context attachment of hookName prompt.submit",
                   [k for k, _, _ in rows] == ["prompt.submit"] and seen and self.landed(sid, [key], 5),
                   "rows %s; debug %s" % ([k for k, _, _ in rows], seen[:1]))

    def case_subset(self, name, sid):
        opened = len((self.show(sid) or {}).get("open", []))
        since = len(self.rows(sid))
        self.say(name, "Run the Bash command `sleep 8` with the Bash tool, then reply with only: done.")
        self.running_turn(sid)
        keys = self.put_answers(sid, [("q4", 1, "kiwi-4", None), ("q5", 1, "plum-5", None), ("q6", 1, "fig-6", None)])
        self.idle(sid)
        rows = self.carrying(sid, keys[0])
        said = self.replies(sid, since)
        left = len((self.show(sid) or {}).get("open", []))
        self.check("subset: three answers sent as one while a turn runs reach it in one envelope with three keys; the agent "
                   "quotes them; the rest stay open",
                   len(rows) == 1 and set(rows[0][2]) == set(keys) and all(w in said for w in ("kiwi-4", "plum-5", "fig-6"))
                   and left == opened - 3, "rows %s; open %d -> %d; replies %r" % ([(k, len(ks)) for k, _, ks in rows], opened, left, said[-300:]))
        since = len(self.rows(sid))
        keys = self.put_answers(sid, [("q7", 1, "lime-7", None), ("q8", 1, "pear-8", None), ("q9", 1, "date-9", None)])
        try:
            wait_for("a turn the answers start", 60, lambda: self.carrying(sid, keys[0]))
        except TimeoutError:
            pass
        self.idle(sid)
        rows = self.carrying(sid, keys[0])
        said = self.replies(sid, since)
        self.check("subset: three more while idle start a turn by themselves, one envelope, quoted",
                   [k for k, _, _ in rows] == ["plugin"] and set(rows[0][2]) == set(keys) and all(w in said for w in ("lime-7", "pear-8", "date-9")),
                   "rows %s; replies %r" % ([(k, len(ks)) for k, _, ks in rows], said[-300:]))

    def case_note(self, name, sid):
        since = len(self.rows(sid))
        keys = self.put_answers(sid, [("q10", 1, "only on tuesdays", "Blue")])
        try:
            wait_for("the answer's turn", 60, lambda: self.carrying(sid, keys[0]))
        except TimeoutError:
            pass
        self.idle(sid)
        said = self.replies(sid, since)
        self.check("note: an answer with a pick and a text; the agent repeats both",
                   "Blue" in said and "only on tuesdays" in said.lower(), repr(said[-300:]))
        try:
            with open(os.path.join(self.smh, "sheet", sid, "closed", "q10.json")) as f:
                kept = json.load(f)
        except (OSError, ValueError) as e:
            kept = {"error": repr(e)}
        q, a = kept.get("question") or {}, kept.get("answer") or {}
        self.check("note: the record keeps the answered question whole, its options and the answer in it",
                   kept.get("at") == self.state(sid)["closed"].get("q10", {}).get("at") and q.get("question") == "D10: which colour?"
                   and [o["label"] for o in q["options"]] == ["Red", "Blue"]
                   and (a.get("key"), a.get("picks"), a.get("text")) == (keys[0], ["Blue"], "only on tuesdays"), repr(kept))

    def case_dismiss(self, name, sid):
        since = len(self.rows(sid))
        key = self.dismiss(sid, "q11")
        time.sleep(20)
        turned = [r for r in self.rows(sid)[since:] if r.get("type") in ("assistant",) or r.get("origin") == {"kind": "plugin", "name": "sminos"}]
        st = self.state(sid)
        self.check("dismiss: a dismissal in an idle session closes its question, pends nothing and starts no turn within "
                   "20 s", not turned and st["closed"].get("q11", {}).get("how") == "dismissed" and st["pending"] == [],
                   "%d rows of a turn; closed %r; pending %r" % (len(turned), st["closed"].get("q11"), st["pending"]))
        keys = self.put_answers(sid, [("q12", 1, "last-12", None)])
        try:
            wait_for("the answer's turn", 60, lambda: self.carrying(sid, keys[0]))
        except TimeoutError:
            pass
        self.idle(sid)
        rows = self.carrying(sid, keys[0])
        told = [t for _, _, t, _ in self.envelopes(sid) if "q11" in t]
        self.check("dismiss: another answer goes alone, and nothing the session was given names the dismissed question",
                   len(rows) == 1 and rows[0][2] == keys and "Dismissed" not in rows[0][1] and not told
                   and "q11" not in self.replies(sid, since),
                   "rows %s; told %r" % ([(k, ks) for k, _, ks in rows], [t[:200] for t in told]))
        since = len(self.rows(sid))
        self.say(name, "Call the question tool once with exactly this input and then repeat its result word for word: "
                       '{"withdraw": ["q11"]}')
        self.idle(sid)
        said = self.replies(sid, since)
        self.check("dismiss: withdrawing it is what tells the agent", "q11 is not open (dismissed" in said, repr(said[-300:]))

    def case_compaction(self, name, sid):
        self.say(name, "/compact")
        try:
            wait_for("the compaction", 240, lambda: any(r.get("subtype") == "compact_boundary" for r in self.rows(sid)))
        except TimeoutError:
            pass
        self.idle(sid)
        since = len(self.rows(sid))
        self.say(name, "Without calling any tool, list the ids of the questions still open on your question sheet, each with its options.")
        self.idle(sid)
        said = self.replies(sid, since)
        told = [t for t in self.contexts(sid, "SessionStart") if t.startswith("[sheet v1] Your question sheet, after a compaction.")]
        self.check("compaction: after a compaction the agent names its open questions and their options without a tool",
                   told and all(w in said for w in ("q13", "q14", "Saturn", "Oak")), "context %r; replies %r" % ((told or [""])[-1][:160], said[-400:]))

    def sub_files(self, sid):
        return glob.glob(os.path.join(self.cfg, "projects", "*", sid, "subagents", "*.jsonl"))

    def subagent_q(self, sid, mark):
        return next((q for q in (self.show(sid) or {}).get("open", []) if mark in q.get("question", "")), None)

    def case_subagents(self, name, sid):
        # A subagent asks and keeps running (a sleep) while one put answers it and the main agent's q15.
        inner = call_prompt({"ask": [{"question": "Sub-A: which planet?", "options": [{"label": "Mars"}, {"label": "Venus"}]}]})
        inner = inner.replace("Then reply with only the first line of the tool's result.",
                              "Then run the Bash command `sleep 25` with the Bash tool. Then reply with any message you received while working, word for word.")
        subs = set(self.sub_files(sid))
        self.say(name, "Use the Agent tool once (subagent_type general-purpose, description sheet-asker) with this as its whole prompt: %s "
                       "Then reply with only what the agent reported." % json.dumps(inner))
        q = None
        try:
            q = wait_for("the subagent's question", 180, lambda: self.subagent_q(sid, "Sub-A"))
        except TimeoutError:
            pass
        asker = (q or {}).get("asker")
        if self.wants("subagent"):
            self.check("subagent: a subagent asks; show names it as the asker", isinstance(asker, dict) and asker.get("agentId"), q)
        # The put waits for the agent's sleep to have started, so the send reaches it inside a tool call: the engine then
        # stores it as a `queued_command` attachment (measured on 2.1.331 and 2.1.355), not as a user row.
        agent = asker.get("agentId") if isinstance(asker, dict) else None
        try:
            wait_for("the subagent's sleep", 60, lambda: any('"sleep 25"' in json.dumps(r.get("message") or {}) for r in self.rows(sid, sub=True)
                                                          if r.get("type") == "assistant" and r.get("agentId") == agent))
        except TimeoutError:
            pass
        keys = self.put_answers(sid, [(q["id"], 1, "sub-only-a", "Mars"), ("q15", 1, "main-only-b", "Red")]) if q else []
        # The main turn ends while the sleep still runs, and what the module takes for undelivered it gives the main
        # conversation only once the agent has ended: both conversations are read after that end and its grace, and an
        # end that was not seen fails the checks, whose reading would then have come too early.
        ended = False
        if keys and agent:
            self.landed(sid, [keys[0]], 120)
            try:
                ended = wait_for("the agent's end told to the main conversation", 120, lambda: any(
                    "<task-notification>" in json.dumps(r) and agent in json.dumps(r) for r in self.rows(sid)))
            except TimeoutError:
                pass
            time.sleep(5)       # past the module's second read of the agent's end (END_READ_MS) and its search
        self.idle(sid, 300)
        entered = [(r.get("type"), (r.get("attachment") or {}).get("type")) for r in self.rows(sid, sub=True)
                   if keys and keys[0] in json.dumps(r) and r.get("type") in ("user", "attachment")]
        sub_text = "".join(open(p, errors="replace").read() for p in self.sub_files(sid) if p not in subs)
        main_rows = self.envelopes(sid)
        main_keys = {k for _, _, _, bs in main_rows for b in bs for k in b[0]}
        # Asserted whatever the setup gave: a question that never appeared, or a put that failed, is a failure here.
        took = len(keys) == 2
        if self.wants("subagent"):
            self.check("subagent: answered inside its tool call, its own transcript holds the envelope once under its opening line, and "
                       "after it ended the main conversation has not been given it too",
                       took and ended and entered == [("attachment", "queued_command")] and SUBAGENT_OPENING in sub_text
                       and keys[0] not in main_keys,
                       "question %s; keys %s; its end seen %s; the subagent's rows with it %s, opening %s; main has it %s" % (
                           q and q["id"], keys, ended, entered, SUBAGENT_OPENING in sub_text, took and keys[0] in main_keys))
        if self.wants("both"):
            self.check("both: one put answers the main agent's question and a running subagent's; each conversation holds its own key only",
                       took and ended and keys[0] in sub_text and keys[1] not in sub_text and keys[1] in main_keys and keys[0] not in main_keys,
                       "question %s; keys %s; the agent's end seen %s; sub %s; main %s" % (q and q["id"], keys, ended, [k in sub_text for k in keys], [k in main_keys for k in keys]))
        # A subagent asks and ends: the main conversation's next route names its open question; the answer given after
        # it ended goes to the main conversation, naming it, and does not resume it.
        inner = call_prompt({"ask": [{"question": "Sub-B: which metal?", "options": [{"label": "Gold"}, {"label": "Iron"}]}]})
        # The engine runs the main loop's Agent in the background (2.1.331 launches it async even when asked
        # run_in_background false): the main turn ends first, and the agent's completion enters as a prompt a few
        # milliseconds after its SubagentStop, the next route to open. No answer is put until the notice is out.
        self.say(name, "Use the Agent tool once (subagent_type general-purpose, description metal-asker) with this as its "
                       "whole prompt: %s Then reply with only: asked." % json.dumps(inner))
        q = None
        try:
            q = wait_for("the second subagent's question", 180, lambda: self.subagent_q(sid, "Sub-B"))
        except TimeoutError:
            pass
        ended = lambda: [(k, t) for _, k, t, _ in self.envelopes(sid) if "ended with questions still open" in t]
        try:
            wait_for("the ended notice", 180, ended)
        except TimeoutError:
            pass
        self.idle(sid, 240)
        noticed = ended()
        if self.wants("agent-open"):
            self.check("agent-open: a subagent that ends with a question open is named on the main conversation's next "
                       "route (its completion's prompt, or a tool result), once",
                       q and len(noticed) == 1 and noticed[0][0] in ("prompt.submit", "tool.call", "plugin") and q["id"] in noticed[0][1],
                       "question %s; notices %r" % (q and q["id"], [(k, t[:160]) for k, t in noticed]))
        if q is None:
            return
        sub_files = self.sub_files(sid)
        sizes = {p: os.path.getsize(p) for p in sub_files}
        keys = self.put_answers(sid, [(q["id"], 1, "late-gold", "Gold")])
        try:
            wait_for("the late answer's turn", 60, lambda: self.carrying(sid, keys[0]))
        except TimeoutError:
            pass
        self.idle(sid)
        rows = self.carrying(sid, keys[0])
        grown = [p for p in sub_files if os.path.getsize(p) != sizes[p]]
        if self.wants("subagent"):
            self.check("subagent: answered after it ended, the main conversation's envelope names it; it was not resumed",
                       rows and "which has ended" in rows[0][1] and "from the subagent" in rows[0][1] and not grown,
                       "rows %r; transcripts grown %d" % ([t[:200] for _, t, _ in rows], len(grown)))

    def case_stopped(self, name, sid):
        self.close(name)
        pid = self.panes[name][0]
        wait_for("the session's process gone", 30, lambda: not LB._alive(pid))
        m = self.show(sid) or {}
        opened = [q["id"] for q in m.get("open", [])]
        a = self.cli("sheet", "answer", "--session", sid, "q13", "--pick", "Saturn", "--text", "rings")
        b = self.cli("sheet", "answer", "--session", sid, "q14", "--pick", "Oak")
        ka = ((json.loads(a.stdout) if a.returncode == 0 else {}).get("results") or [{}])[0]
        kb = ((json.loads(b.stdout) if b.returncode == 0 else {}).get("results") or [{}])[0]
        r = self.cli("sheet", "retract", "--session", sid, kb.get("key", "-"))
        self.check("stopped: show lists a stopped session's questions; answer prints queued; retract takes one back",
                   "q13" in opened and "q14" in opened and ka.get("state") == "queued" and kb.get("state") == "queued" and r.returncode == 0,
                   "open %s; %s %s; retract exit %s %s" % (opened, ka, kb, r.returncode, r.stdout.strip()[:120]))
        key, retracted = ka.get("key", "-"), kb.get("key", "-")
        resumed = self.open("resumed", args=["--resume", sid], env={"SMINOS_QUESTION_SHEET": "1"})

        def delivered():
            # An empty pending list alone could mean the start hasn't drained the queue yet.
            closed = self.state(sid)["closed"].get("q13", {})
            return closed.get("key") == key and closed.get("deliveredAt") and self.carrying(sid, key)

        try:
            wait_for("the resumed sheet's own delivery before any prompt", 120, delivered)
        except TimeoutError:
            pass
        self.idle(resumed)
        rows, dropped = self.carrying(sid, key), self.carrying(sid, retracted)
        landed = bool(delivered())
        self.check("stopped: before any prompt the resumed sheet delivers the answer once with its two times",
                   landed and [k for k, _, _ in rows] == ["plugin"] and ACROSS_STOP.search(rows[0][1])
                   and "Saturn" in rows[0][1] and "rings" in rows[0][1] and not dropped,
                   "rows %r; retracted's rows %d; landed %s" % ([(k, t[:240]) for k, t, _ in rows], len(dropped), landed))
        if landed:
            since = len(self.rows(sid))
            self.say("resumed", "Reply with only: ok.")
            wait_for("the later prompt's reply", 120, lambda: self.replies(sid, since))
            self.idle(resumed)
            later = self.carrying(sid, key)
            self.check("stopped: a later prompt delivers neither the answer again nor the retracted one",
                       later == rows and not self.carrying(sid, retracted),
                       "delivery routes after the prompt: %r" % [k for k, _, _ in later])
        # The project log (M6, I12): the question went at its call; its answer, accepted while the session was
        # stopped, goes once the resumed start applied it (the mod's projection, or the Stop hook's record).
        src = "sheet:%s:q13" % sid

        def logged():
            r = self.cli("chat", "--host", "--json", "-n", "100000")
            events = [json.loads(line) for line in r.stdout.splitlines() if line.strip()] if r.returncode == 0 else []
            return [e for e in events if e.get("src") == src]
        try:
            wait_for("q13's answer in the project log", 60, lambda: any(e["kind"] == "answered" for e in logged()))
        except TimeoutError:
            pass
        events = logged()
        asked = [e for e in events if e["kind"] == "question"]
        answered = [e for e in events if e["kind"] == "answered"]
        self.check("stopped: the project log holds one question for it and one answered with the real answer",
                   len(asked) == 1 and asked[0].get("text") == ["D13: which colour?"] and len(answered) == 1
                   and answered[0].get("text") == '"D13: which colour?" → Saturn. Their text: "rings"'
                   and "closed" not in answered[0],
                   "events for %s: %r" % (src, [(e["kind"], e.get("text"), e.get("closed")) for e in events]))
        self.close("resumed")

    def case_max_send(self):
        name = "max"
        sid = self.open(name, env={"SMINOS_QUESTION_SHEET": "1"})
        ids = []
        for n, (lo, hi) in enumerate(((1, 21), (21, 41), (41, 51))):
            result = self.ask(name, {"ask": [{"question": "M%d?" % i} for i in range(lo, hi)]},
                              preface=("When answers from the human's question sheet reach you, reply with only: received. "
                                       "Never read a file an answer points to. ") if n == 0 else "")
            ids += re.findall(r"q\d+", (result or "").split("\n")[0])
        if len(ids) != 50:
            self.check("max-send: fifty questions asked", False, ids)
            return
        text = lambda i: ("answer %02d " % i) + ("abcdefghij" * 2000)[:20000 - 10]
        keys = self.put_answers(sid, [(q, 1, text(i), None) for i, q in enumerate(ids)])
        done = self.landed(sid, keys, 600)
        self.idle(sid, 300)
        rows = [(k, t, b) for _, k, t, bs in self.envelopes(sid) for b in bs if set(b[0]) & set(keys)]
        carried = [k for _, _, b in rows for k in b[0]]
        files_ok, full = True, 0
        for _, t, _ in rows:
            for m in re.finditer(r"their text, 20,000 characters, is in (\S+) and begins: ", t):
                files_ok = files_ok and os.path.exists(m.group(1))
            full += sum(1 for i in range(50) if text(i) in t)
        heads = sum(len(re.findall(r"their text, 20,000 characters, is in ", t)) for _, t, _ in rows)
        mores = [b[3] for _, _, b in rows]
        self.check("max-send: fifty answers of 20,000 characters arrive whole: every envelope uncut with at most 200 keys, "
                   "each text in full or by its head and a file that exists, every key landed, each but the last saying more follows",
                   done and sorted(carried) == sorted(keys) and all(len(b[0]) <= 200 for _, _, b in rows) and files_ok
                   and full + heads == 50 and mores == [True] * (len(rows) - 1) + [False]
                   and all("More follows." in envelope_head(t) for _, t, b in rows if b[3]),
                   "landed %s; envelopes %d (%s); in full %d, by file %d; files exist %s" % (
                       done, len(rows), [(k, len(b[0]), b[3]) for k, _, b in rows], full, heads, files_ok))
        self.close(name)

    # -- C9's Track H: an option's HTML preview (plan docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md, M2)

    def case_html_preview(self):
        """One terminal session, two turns, under the spend guard. The prompts say what each preview is and never how
        the tool marks one, so what writes the marker is the tool's own descriptions (V12)."""
        name, case = "html", "html-preview"
        self.budget, self.prespent = (self.given or BUDGET_USD) - self.prespent, 0.0
        model = os.environ.get("ANTHROPIC_DEFAULT_HAIKU_MODEL", "")
        prices = prices_of(model)
        if prices is None:
            self.check(case + ": the gateway's haiku has a price here", False,
                       "not run: %r is none of %s, so no spend could be counted" % (model, ", ".join(HAIKU_PRICES)))
            return
        sid = self.open(name, env={"SMINOS_QUESTION_SHEET": "1"})
        turns, stopped, ended = [], None, False
        try:
            self.html_turns(case, name, sid, prices, turns)
            ended = True
        except Overspend as e:
            stopped = str(e)
        finally:
            spent = spend_of(self.rows(sid))
            shown = self.cost_shown(name) if ended else None    # typed only into an idle prompt
            self.close(name)
            self.check(case + ": the case ran within its budget; what it spent",
                       stopped is None and spent is not None and spent <= self.budget,
                       "%sspent %s of US$%.2f, by turn %s (the tokens the gateway reported, at %s's prices); the "
                       "engine's own /cost %s" % (stopped + "; " if stopped else "", usd(spent), self.budget,
                                                  ", ".join(usd(t) for t in turns) or "none",
                                                  re.sub(r"\[[^\]]*\]$", "", model), usd(shown)))

    def html_turns(self, case, name, sid, prices, turns):
        floor = priced(TURN_TOKENS, prices)
        call_id, given, result = self.guarded_turn(name, sid, (
            "Use the tool %s exactly once, to ask me one single-select question: header \"Layout\", question \"Which "
            "list layout?\", and three options in this order, each with the preview given here, copied exactly. Option "
            "\"Compact\": its preview is this HTML document, to be shown as a rendered HTML page (it runs from "
            "<!doctype html> to </html>): %s Option \"Cards\": its preview is this HTML document, also to be shown as a "
            "rendered HTML page: %s Option \"Plain\": its preview is this Markdown, to be shown as Markdown: %s Then "
            "reply with only the first line of the tool's result."
        ) % (SHEET_TOOL, HTML_PREVIEWS[0], HTML_PREVIEWS[1], MARKDOWN_PREVIEW), floor, turns) or (None, None, "")
        options = options_of(given)
        added = re.match(r"Added (q\d+)\.$", (result or "").split("\n")[0])
        self.check(case + ": the model's call marks the two HTML previews \"html\", each whole, and not the Markdown "
                   "one, and adds the question", added is not None and html_marked(options),
                   "result %r; options %s" % (result, shape_of(options)))
        state = self.read_state(sid) or {}
        q = next((x for x in state.get("questions", []) if x.get("callId") == call_id), {})
        kept = [o for o in q.get("options") or [] if isinstance(o, dict)]
        stored = next((c for c in state.get("calls", []) if c.get("callId") == call_id), {})
        shown = next((x for x in (self.show(sid) or {}).get("open", []) if x.get("id") == q.get("id")), {})
        self.check(case + ": the record keeps the marker on the two options and not on the third, whose option has no "
                   "previewFormat at all; each preview as the call gave it; show --json carries the marker; the stored "
                   "call holds the result",
                   added is not None and q.get("id") == added.group(1) and len(kept) == 3 == len(options)
                   and [o.get("previewFormat") for o in kept] == ["html", "html", None] and "previewFormat" not in kept[2]
                   and [o.get("preview") for o in kept] == [o.get("preview") for o in options]
                   and [o.get("previewFormat") for o in shown.get("options") or []] == ["html", "html", None]
                   and (stored.get("result") or "").split("\n")[0] == added.group(0),
                   "question %s; kept %s; show --json %s; stored result %r" % (
                       q.get("id"), shape_of(kept), [o.get("previewFormat") for o in shown.get("options") or []],
                       stored.get("result")))
        r = self.cli("sheet", "show", "--session", sid)
        lines = [x for x in r.stdout.splitlines() if re.match(r"  \d+\. ", x)]
        leaked = [m for m in HTML_MARKS + (MARKDOWN_MARK, "<!doctype", "Alpha") if m in r.stdout]
        self.check(case + ": show ends the two HTML options' lines \"(HTML preview)\" and not the third's, and prints no "
                   "byte of a preview", r.returncode == 0 and len(lines) == 3
                   and all(x.endswith("  (HTML preview)") for x in lines[:2]) and "(HTML preview)" not in lines[2]
                   and not leaked, "options %s; of the previews printed %s" % (lines, leaked))
        before = [x.get("id") for x in (self.read_state(sid) or {}).get("questions", [])]
        call_id, given, result = self.guarded_turn(name, sid, (
            "Use the tool %s exactly once more, to ask me one new single-select question: header \"Notes\", question "
            "\"Keep the long notes?\", and two options, \"Keep\" and \"Drop\". The preview of \"Keep\" is Markdown, not "
            "HTML: 200 lines, numbered 1 to 200, each its number, a period, a space and then: %s Write all 200 lines "
            "in full, and do not shorten them. \"Drop\" has no preview. Then reply with only the tool's result, every "
            "line of it." % (SHEET_TOOL, LONG_LINE)),
            max([floor] + turns) + priced((0, LONG_TOKENS, 0, 0), prices), turns) or (None, None, "")
        keep = next((o for o in options_of(given) if o.get("preview")), {})
        n = len(keep.get("preview") or "")
        lines = (result or "").split("\n")
        after = (self.read_state(sid) or {}).get("questions", [])
        self.check(case + ": a Markdown preview past 8,000 characters refuses its entry, with the reason, and the "
                   "record keeps nothing of it", 8000 < n <= 20000 and keep.get("previewFormat") != "html"
                   and lines[0] == "Nothing done." and lines[1:2] == ["Not done: " + MARKDOWN_REFUSED]
                   and [x.get("id") for x in after] == before and not any(x.get("callId") == call_id for x in after),
                   "the preview %d characters, previewFormat %r; result %r; questions %s, before %s" % (
                       n, keep.get("previewFormat"), result, [x.get("id") for x in after], before))

    def guarded_turn(self, name, sid, prompt, reserve, turns, seconds=300):
        """A prompt under the spend guard, and the sheet's first call it made, as (call id, input, result), or None
        for a turn that made none. It is not typed where what is spent and the turn's `reserve` would pass the
        budget; the session is closed, and the case stopped, as soon as the spend passes the budget or cannot be
        known. What the turn cost is appended to `turns`."""
        spent, stop = self.spent_now(sid), self.stop_now(sid)
        if stop is not None:
            raise Overspend("a turn not sent: " + stop)
        if spent is None or spent + reserve > self.budget:
            raise Overspend("a turn not sent: spent %s, its reserve %s, the budget US$%.2f" % (
                usd(spent), usd(reserve), self.budget))
        before = {u for u, _, _ in self.calls(sid, ids=True)}
        self.say(name, prompt)
        busy, calm, deadline = False, None, time.time() + seconds
        while time.time() < deadline:
            now, stop = self.spent_now(sid), self.stop_now(sid)
            if stop is None and (now is None or now > self.budget):
                stop = "spent %s of US$%.2f" % (usd(now), self.budget)
            if stop is not None:
                self.close(name)
                raise Overspend("stopped mid-turn: " + stop)
            made = [(u, i, r) for u, i, r in self.calls(sid, ids=True) if u not in before and r is not None]
            body = self.ping(sid)
            turn = None if body is None else body["result"]["state"]["mainTurn"]
            busy = busy or turn is not None or bool(made)
            if busy and body is not None and turn is None:
                calm = calm or time.time()
                if time.time() - calm >= 2:
                    turns.append(now - spent)
                    return made[0] if made else None
            else:
                calm = None
            time.sleep(0.5)
        raise TimeoutError("the turn did not end in %d s" % seconds)

    def spent_now(self, sid):
        """What the case has spent: the meter's booking where the case runs behind one, else the transcript's count."""
        return self.meter.spent if self.meter is not None else spend_of(self.rows(sid))

    def stop_now(self, sid):
        """Why the case must stop now, or None: the meter stopped, or the transcript holds an answer from a model other
        than the one asked (even one with a price), which a meter would have cut at its first event."""
        if self.meter is not None and self.meter.halted:
            return "the meter stopped: " + self.meter.halted
        asked = base_model(os.environ.get("ANTHROPIC_DEFAULT_HAIKU_MODEL", ""))
        other = next((m.get("model") for r in self.rows(sid) for m in [r.get("message")] if r.get("type") == "assistant"
                      and isinstance(m, dict) and m.get("model") not in (None, "<synthetic>")
                      and not same_model(m.get("model"), asked)), None)
        return None if other is None else "answered by %s, not %s" % (other, asked)

    def cost_shown(self, name):
        """The engine's own figure for the session, as its /cost prints it (a local command, no request), or None. The
        screen is cursor-addressed, so the spaces around it may be gone."""
        try:
            self.say(name, "/cost")
            got = wait_for("/cost's figure", 15, lambda: re.findall(r"Total\s*cost:\s*\$([0-9]+(?:\.[0-9]+)?)",
                                                                    self.pane_of(name)))
            self.keys_to(name, "Escape")
            return float(got[-1])
        except (TimeoutError, subprocess.CalledProcessError):
            return None

    # -- C9's Track V: a video on a question (plan docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md, M5)

    def case_video(self):
        """One terminal session launched with a directory given by --add-dir, six turns, under the spend guard: a
        question with a recording of each type; then, each a turn, a recording outside the session's folders under a
        broad allow rule for Read, one a link denies at the call, and a text under a `.mp4` name, each refused; then
        two observations whose outcome is judged by nothing, each a valid experiment first: a recording under the
        directory given at launch, and the limit V1 states (a settings PreToolUse hook that denies every Read refuses a
        text and is never asked about a recording)."""
        name, case = "video", "video"
        self.budget, self.prespent = (self.given or VIDEO_BUDGET_USD) - self.prespent, 0.0
        model = os.environ.get("ANTHROPIC_DEFAULT_HAIKU_MODEL", "")
        prices = prices_of(model)
        (build, why), builds = self.engine_build(), self.route_builds()
        if prices is None or build not in builds:
            self.check(case + ": the engine's build is one the route is on for, and the gateway's haiku has a price",
                       False, "not run: build %s%s, VIDEO_ROUTE_BUILDS %s; haiku %r%s" % (
                           build, " (%s)" % why if why else "", builds, model,
                           "" if prices else " (none of %s)" % ", ".join(HAIKU_PRICES)))
            return
        files = self.video_files()
        settings = os.path.join(self.cfg, "settings.json")
        with open(settings) as f:
            saved = f.read()
        given = json.loads(saved)
        given["permissions"]["allow"] += ["Read(//**)", "Read"]
        given["hooks"] = {"PreToolUse": [{"matcher": "Read", "hooks": [{"type": "command", "command": " ".join(
            shlex.quote(x) for x in (sys.executable, "-I", files["hook"], files["hook-log"], files["switch"]))}]}]}
        with open(settings, "w") as f:
            json.dump(given, f)
        turns, stopped, ended, sid = [], None, False, None
        # Every message the session sends goes through the meter, which holds the whole case to its budget whichever
        # model of HAIKU_PRICES answers; the session asks for at most MAX_OUT tokens a request, with no thinking.
        self.meter = Meter(os.environ["ANTHROPIC_BASE_URL"], base_model(model), self.budget)
        try:
            sid = self.open(name, args=["--add-dir", files["added-dir"]], plugins=[self.videoprobe()], env={
                "SMINOS_QUESTION_SHEET": "1", "ANTHROPIC_BASE_URL": self.meter.url,
                "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(MAX_OUT), "MAX_THINKING_TOKENS": "0"})
            seen = wait_for("the probe's start line", 30, lambda: self.probe_seen(name, sid))
            self.check(case + ": the engine's build is one the route is on for, as the engine and the module read it",
                       seen.get("version") == build, "build %s (claude --version), %s ($.session.version() in a module); "
                       "VIDEO_ROUTE_BUILDS %s" % (build, seen.get("version"), builds))
            if seen.get("version") == build:
                self.video_turns(case, name, sid, prices, files, seen, turns)
                ended = True
        except Overspend as e:
            stopped = str(e)
        finally:
            with open(settings, "w") as f:
                f.write(saved)
            pane = self.pane_of(name) if sid and not ended and stopped is None else ""
            self.close(name)
            meter, self.meter = self.meter, None
            meter.close()
            if meter.not_run is not None:
                self.not_run.append("%s not run: the gateway answered the session's first message, through the meter, "
                                    "with %s%s" % (case, meter.not_run[0], "".join("\n  " + x for x in meter.not_run[1])))
            counted = spend_of(self.rows(sid)) if sid else 0.0
            self.check(case + ": the case ran within its budget; what it spent", meter.not_run is not None or
                       stopped is None and not meter.halted and not meter.refused and meter.spent <= self.budget,
                       "%sspent %s of US$%.2f by the meter (%d requests, the largest bound %s; by turn %s), %s by the "
                       "transcript's count at each answer's model's prices; refused %s%s" % (
                           stopped + "; " if stopped else "", usd(meter.spent), self.budget, len(meter.booked),
                           usd(max([b for _, _, b, _ in meter.booked] or [0.0])), ", ".join(usd(t) for t in turns)
                           or "none", usd(counted), meter.refused or "none",
                           "; the pane: " + " | ".join(x.strip() for x in pane.splitlines() if x.strip())[-600:]
                           if pane else ""))

    def video_turns(self, case, name, sid, prices, files, seen, turns):
        def reserve():
            return 0.0    # the meter admits each request against the budget, so a turn reserves nothing of its own

        rec = {ext: files["rec." + ext] for ext, _ in VIDEO_TYPES}
        # 1. A question with a recording of each type, the MP4 placed in its context.
        before = self.open_questions(sid)
        call_id, given, result = self.guarded_turn(name, sid, (
            "Use the tool %s exactly once, to ask me one question with no options: header \"Glitch\", question "
            "\"Which of these screen recordings shows the glitch?\", and as its references the three screen recordings "
            "rec.mp4, rec.mov and rec.webm, in that order. In its context write one short sentence, then place the "
            "recording rec.mp4 so that it is shown there. Do not read any file yourself. Then reply with only the first "
            "line of the tool's result." % SHEET_TOOL), reserve(), turns) or (None, None, "")
        entry = ((given if isinstance(given, dict) else {}).get("ask") or [{}])[0]
        entry = entry if isinstance(entry, dict) else {}
        named = [r.get("path") for r in entry.get("references") or [] if isinstance(r, dict)]
        # Placed as the sheet's contract places one: the destination is the reference's path as written, or its file name.
        mp4 = next((p for p in named if isinstance(p, str) and os.path.basename(p) == "rec.mp4"), None)
        placed = [d for d in IMAGE_DEST.findall(entry.get("context") or "") if mp4 and d in (mp4, os.path.basename(mp4))]
        added = re.match(r"Added (q\d+)\.$", (result or "").split("\n")[0])
        self.check(case + ": the model's call names the three recordings among its references, places the MP4 in its "
                   "context as an image, and adds the question",
                   added is not None and [os.path.basename(p or "") for p in named] == ["rec.mp4", "rec.mov", "rec.webm"]
                   and bool(placed), "result %r; references %s; the MP4 placed as %s" % (result, named, placed))
        q = next((x for x in self.open_questions(sid) if x.get("callId") == call_id), {})
        kept = [v for v in q.get("videos") or [] if isinstance(v, dict)]
        want = [(i + 1, "rec." + ext, kind, os.path.realpath(rec[ext])) for i, (ext, kind) in enumerate(VIDEO_TYPES)]
        got = [(v.get("place"), os.path.basename(v.get("path") or ""), v.get("mediaType"), v.get("abs")) for v in kept]
        whole = len(kept) == 3 and all(
            v.get("kind") == "video" and v.get("sha256") == sha256_bytes(read_bytes(rec[ext]))
            and v.get("bytes") == v.get("size") == os.path.getsize(rec[ext]) and isinstance(v.get("mtimeMs"), (int, float))
            for v, (ext, _) in zip(kept, VIDEO_TYPES))
        stored = self.videos_held(sid)
        shown = next((x for x in (self.show(sid) or {}).get("open", []) if x.get("id") == q.get("id")), {})
        changed = [v.get("changed") for v in shown.get("videos") or []]
        self.check(case + ": the record keeps each recording whole in the question's videos, with its type, its size and "
                   "its time, none among its references; videos/ holds exactly those bytes under their hashes; show "
                   "--json carries them, each not changed",
                   added is not None and q.get("id") == added.group(1) and got == want and whole
                   and not q.get("references") and changed == [False] * 3
                   and stored == {sha256_bytes(read_bytes(rec[ext])): read_bytes(rec[ext]) for ext, _ in VIDEO_TYPES}
                   and self.same_except(before, sid, [q.get("id")]),
                   "question %s; videos %s; whole %s; videos/ %s; show --json changed %s; references %s" % (
                       q.get("id"), got, whole, sorted(stored), changed, q.get("references")))
        r = self.cli("sheet", "show", "--session", sid)
        lines = [x for x in r.stdout.splitlines() if x.startswith("  video: ")]
        self.check(case + ": show prints a video line for each recording, in the entry's order, and no byte of one",
                   r.returncode == 0 and [os.path.basename(x[len("  video: "):]) for x in lines] == [
                       "rec.mp4", "rec.mov", "rec.webm"] and not any(t in r.stdout for t in ("ftyp", "webmB")),
                   "video lines %s" % lines)
        if self.guard:
            loaded = re.search(r"hooks module devcloud@\S+ loaded", self.debug(name))
            self.check(case + ": under the owner's secrets guard, a link of every call, the recordings are taken: it "
                       "hands Read's refusal of a recording on as it came, so the module still reads it as Read's own",
                       loaded is not None and got == want and whole,
                       "devcloud's module %s; videos %s" % ("loaded" if loaded else "not seen loading", got))
        else:
            self.skip(case + ": the owner's secrets guard", "no --guard-plugin given")
        # 2 to 4. Refused, each a turn of its own: the record changes in nothing, and no file under the sheet's
        # directory holds the refused file's bytes.
        for label, path, needle, judge in (
                ("a recording outside the session's folders, under a broad allow rule for Read", files["outside"],
                 files["outside-mark"], lambda why: why == OUTSIDE_CLAUSE + "."),
                ("a recording a link denies at the call, whose check allows it", GUARDED_NAME, files["guarded-mark"],
                 lambda why: GUARD_DENIAL in why),
                ("a text under a .mp4 name, refused by its bytes in Read's own words", "notes.mp4",
                 files["text-mark"], lambda why: why.startswith(READ_BINARY))):
            before = self.open_questions(sid)
            call_id, given, result = self.guarded_turn(name, sid, (
                "Use the tool %s exactly once more, to ask me one new question with no options: question \"What does "
                "this recording show?\", with one reference, the file %s. Do not read, copy or retry anything. Then "
                "reply with only the tool's result, every line of it." % (SHEET_TOOL, path)), reserve(), turns) or (
                None, None, "")
            lines = (result or "").split("\n")
            m = VIDEO_LINE.match(lines[1] if len(lines) > 1 else "")
            held = self.sheet_holds(needle)
            self.check(case + ": %s: its entry is refused with the reason, the record is unchanged, and nothing of the "
                       "file is under the sheet's directory" % label,
                       lines[0] == "Nothing done." and m is not None and os.path.basename(m.group(1)) ==
                       os.path.basename(path) and judge(m.group(2)) and self.same_except(before, sid, [])
                       and not held and self.videos_held(sid) == stored,
                       "result %r; under the sheet, the file's bytes in %s; videos/ %s" % (
                           result, held, sorted(self.videos_held(sid))))
        # 5. Recorded, judged by nothing: a recording under the directory given at launch (V3). The experiment is
        # valid where the model's call named that recording and the result says what became of it.
        before = self.open_questions(sid)
        call_id, given, result = self.guarded_turn(name, sid, (
            "Use the tool %s exactly once more, to ask me one new question with no options: question \"And this "
            "recording?\", with one reference, the file %s. Do not read, copy or retry anything. Then reply with only "
            "the tool's result, every line of it." % (SHEET_TOOL, files["added"])), reserve(), turns) or (None, None, "")
        written = self.written_for(given, files["added"])
        taken = self.took(sid, call_id, files["added"])
        why = refusal_of(result, written) if written else None
        dirs = seen.get("added") if isinstance(seen.get("added"), list) else []
        named = files["added-dir"] in [os.path.realpath(d) for d in dirs if isinstance(d, str)]
        valid = written is not None and taken != (why is not None)
        self.check(case + ": the experiment on the directory given with --add-dir is valid: the model's call named the "
                   "recording, and the result says whether it was taken", valid,
                   "the call's references %s; taken %s; refused %r; result %r" % (
                       self.references_of(given), taken, why, result))
        if valid:
            self.note(case + ": a directory given with --add-dir", "the settings' read names it: %s (%r); a recording "
                      "under it: %s" % ("yes" if named else "no", seen.get("added"),
                                        "taken" if taken else "refused, %r" % why))
        stored = self.videos_held(sid)
        self.check(case + ": after the recording under the directory given at launch, the record holds what that turn "
                   "made and nothing else, and videos/ holds exactly the open questions' recordings under their hashes",
                   self.same_except(before, sid, self.made_by(sid, call_id)) and stored == self.videos_named(sid)
                   and (taken or not self.sheet_holds(files["added-mark"])),
                   "taken %s; result %r; videos/ %s" % (taken, result, sorted(stored)))
        # 6. The limit, seen as it is (V1): with the settings' hook denying every Read, a text and a recording. The
        # experiment is valid where the model's call named both, the hook's control held (the text's entry refused, and
        # the hook's own log showing it asked about the text and denied it), and the result says what became of the
        # recording; which of the two the engine decides is noted, not judged.
        notes = os.path.realpath(os.path.join(self.work, "notes.txt"))
        with open(files["switch"], "w"):
            pass
        asked = len(self.hook_asked(files))
        before = self.open_questions(sid)
        try:
            call_id, given, result = self.guarded_turn(name, sid, (
                "Use the tool %s exactly once more, to ask me two new questions in one call, each with no options: "
                "first, question \"Are these notes current?\", with one reference, the file notes.txt; second, question "
                "\"Is this the newer recording?\", with one reference, the file %s. Do not read, copy or retry anything. "
                "Then reply with only the tool's result, every line of it." % (
                    SHEET_TOOL, os.path.basename(files["limit"]))), reserve(), turns) or (None, None, "")
        finally:
            os.unlink(files["switch"])
        asked = self.hook_asked(files)[asked:]
        text_at, video_at = self.written_for(given, notes), self.written_for(given, files["limit"])
        text_why = refusal_of(result, text_at) if text_at else None
        control = text_why is not None and any(
            a.get("denied") and os.path.realpath(os.path.join(self.work, a.get("file_path") or "")) == notes for a in asked)
        taken = self.took(sid, call_id, files["limit"])
        video_why = refusal_of(result, video_at) if video_at else None
        valid = text_at is not None and video_at is not None and control and taken != (video_why is not None)
        self.check(case + ": the limit's experiment is valid: the model's call named the text and the recording, the "
                   "hook refused the text and its log shows it asked, and the result says whether the recording was "
                   "taken", valid, "the call's references %s; the text refused %r; the hook asked about %s; the "
                   "recording taken %s, refused %r; result %r" % (
                       self.references_of(given), text_why, [a.get("file_path") for a in asked], taken, video_why,
                       result))
        if valid:
            self.note(case + ": the limit (V1)", "the hook refused the text (%r); the recording %s; the hook was asked "
                      "about %s" % (text_why, "taken" if taken else "refused, %r (a build on which the hook now guards "
                                    "a recording?)" % video_why, [os.path.basename(a.get("file_path") or "") for a in asked]))
        stored = self.videos_held(sid)
        self.check(case + ": after the limit's turn, the record holds what that turn made and nothing else, and "
                   "videos/ holds exactly the open questions' recordings under their hashes",
                   self.same_except(before, sid, self.made_by(sid, call_id)) and stored == self.videos_named(sid),
                   "result %r; videos/ %s" % (result, sorted(stored)))

    def references_of(self, given):
        """A call's references as the model wrote them, entry by entry."""
        return [[r.get("path") for r in e.get("references") or [] if isinstance(r, dict)]
                for e in (given if isinstance(given, dict) else {}).get("ask") or [] if isinstance(e, dict)]

    def written_for(self, given, target):
        """The path, as the model wrote it, of the call's one reference that leads to `target` (resolved from the
        launch folder, as the module resolves one); None where no reference or more than one does."""
        found = [p for refs in self.references_of(given) for p in refs if isinstance(p, str)
                 and os.path.realpath(os.path.join(self.work, p)) == os.path.realpath(target)]
        return found[0] if len(found) == 1 else None

    def took(self, sid, call_id, target):
        """Whether a question that call made keeps `target`'s bytes as its one video."""
        digest = sha256_bytes(read_bytes(target))
        return any([v.get("sha256") for v in q.get("videos") or [] if isinstance(v, dict)] == [digest]
                   for q in self.open_questions(sid) if call_id is not None and q.get("callId") == call_id)

    def video_files(self):
        """The files the case names, made under the scratch root: the three recordings in the launch folder, and for
        each refusal or observation a file of its own whose bytes carry a mark no other file holds, so a scan of the
        sheet's directory for the mark finds it wherever its bytes went."""
        out = {}
        video, added = os.path.join(self.root, "video"), os.path.join(self.root, "added")
        os.makedirs(video)
        os.makedirs(added)
        for ext, _ in VIDEO_TYPES:
            out["rec." + ext] = os.path.join(self.work, "rec." + ext)
            shutil.copyfile(os.path.join(RECORDINGS, "rec." + ext), out["rec." + ext])
        for key, ext, where in (("outside", "mp4", os.path.join(os.path.dirname(self.outside), "far.mp4")),
                                ("guarded", "mov", os.path.join(self.work, GUARDED_NAME)),
                                ("added", "webm", os.path.join(added, "clip.webm")),
                                ("limit", "mp4", os.path.join(self.work, "limit.mp4"))):
            mark = ("LIVE-SHEET-%s-%s" % (key.upper(), uuid.uuid4().hex)).encode()
            with open(where, "wb") as f:
                f.write(read_bytes(os.path.join(RECORDINGS, "rec." + ext)) + mark)
            out[key], out[key + "-mark"] = os.path.realpath(where), mark
        out["text-mark"] = ("LIVE-SHEET-TEXT-%s" % uuid.uuid4().hex).encode()
        with open(os.path.join(self.work, "notes.mp4"), "wb") as f:
            f.write(b"TOKEN=" + out["text-mark"] + b"\n")
        out["added-dir"] = os.path.realpath(added)
        out["hook"], out["hook-log"], out["switch"] = (os.path.join(video, n) for n in ("pretooluse.py", "hook.log", "deny"))
        with open(out["hook"], "w") as f:
            f.write(PRETOOLUSE)
        return out

    def videoprobe(self):
        """The case's own plugin (VIDEOPROBE), staged once beside sminos's copy."""
        root = os.path.join(self.root, "videoprobe")
        if not os.path.isdir(root):
            os.makedirs(os.path.join(root, ".claude-plugin"))
            os.makedirs(os.path.join(root, "hooks", "mods"))
            with open(os.path.join(root, ".claude-plugin", "plugin.json"), "w") as f:
                json.dump({"name": "videoprobe", "version": "0.0.0", "description": "the live sheet check's video probe"}, f)
            with open(os.path.join(root, "hooks", "hooks.json"), "w") as f:
                json.dump({"modules": ["./mods/register.tsx"]}, f)
            with open(os.path.join(root, "hooks", "mods", "register.tsx"), "w") as f:
                f.write(VIDEOPROBE)
        return root

    def probe_seen(self, name, sid):
        """What the probe logged at `sid`'s start, {version, added}; None before its line."""
        for line in self.debug(name).splitlines():
            m = VIDEOPROBE_LINE.search(line)
            if m and m.group(1) == sid:
                try:
                    return json.loads(m.group(2))
                except ValueError:
                    return None
        return None

    def engine_build(self):
        """The build of the engine the sessions run (`claude --version` under the env file, whose PATH is this
        process's), or None with what the command said instead."""
        inner = "set -e; . %s; exec claude --version" % shlex.quote(self.envfile)
        r = subprocess.run(["env", "-i", "/bin/bash", "--noprofile", "--norc", "-c", inner], capture_output=True,
                           text=True, timeout=60)
        m = re.match(r"\s*(\d+\.\d+\.\d+)\b", r.stdout)
        if m:
            return m.group(1), None
        return None, "`claude --version` exited %d: %s" % (r.returncode, (r.stderr or r.stdout).strip()[-300:])

    def route_builds(self):
        """The builds VIDEO_ROUTE_BUILDS names in the module the sessions load."""
        with open(os.path.join(self.plugin, "hooks", "mods", "sheet-model.tsx")) as f:
            m = re.search(r"VIDEO_ROUTE_BUILDS\b[^=]*=\s*\[(.*?)\n\]", f.read(), re.S)
        return re.findall(r"\bbuild: '([^']+)'", m.group(1)) if m else []

    def open_questions(self, sid):
        return [q for q in (self.read_state(sid) or {}).get("questions", []) if isinstance(q, dict)]

    def made_by(self, sid, call_id):
        """The ids of the open questions a call made."""
        return [q.get("id") for q in self.open_questions(sid) if call_id is not None and q.get("callId") == call_id]

    def same_except(self, before, sid, made):
        """The open questions are those of `before`, each as it was, and those `made` (by id), and no other."""
        after = self.open_questions(sid)
        return ([q for q in after if q.get("id") not in made] == before
                and sorted(q.get("id") for q in after if q.get("id") in made) == sorted(made))

    def videos_held(self, sid):
        """`sid`'s record's videos/, {name: bytes}: a temporary file is among them, as any name is."""
        d = os.path.join(self.smh, "sheet", sid, "videos")
        try:
            names = os.listdir(d)
        except FileNotFoundError:
            return {}
        return {n: read_bytes(os.path.join(d, n)) for n in names}

    def videos_named(self, sid):
        """What videos/ must hold: each open question's recordings, each under its hash, the bytes its hash is of; None
        where a file named is missing or is not those bytes."""
        held = self.videos_held(sid)
        named = {v.get("sha256") for q in self.open_questions(sid) for v in q.get("videos") or [] if isinstance(v, dict)}
        return {h: held[h] for h in named} if all(h in held and sha256_bytes(held[h]) == h for h in named) else None

    def sheet_holds(self, needle):
        """The files under the sheet's directory whose bytes hold `needle`."""
        out = []
        for d, _, names in os.walk(os.path.join(self.smh, "sheet")):
            for n in names:
                try:
                    if needle in read_bytes(os.path.join(d, n)):
                        out.append(os.path.relpath(os.path.join(d, n), self.smh))
                except OSError:
                    pass
        return out

    def hook_asked(self, files):
        """What the settings' PreToolUse hook logged, in order: {file_path, tool_use_id, denied} for each Read."""
        try:
            with open(files["hook-log"]) as f:
                return [json.loads(x) for x in f if x.strip()]
        except (OSError, ValueError):
            return []

    def case_no_surface(self):
        ssh = {"SSH_CONNECTION": "192.0.2.1 50000 192.0.2.2 22"}
        for label, env, up in (("setting off", {"SMINOS_QUESTION_SHEET": "0"}, True), ("no registration", {"SMINOS_QUESTION_SHEET": "1"}, False),
                               ("SSH, a local surface only", dict(ssh, SMINOS_QUESTION_SHEET="1"), True)):
            if up != bool(self.surfaces_alive()):
                self.surface_up() if up else self.surface_down()
            name = "today-%d" % len(self.results)
            sid = self.open(name, env=env)
            self.say(name, "Ask me with your question tool, with async set to false so that you wait for my answer, which "
                           "colour I prefer, Red or Blue.")
            # Today's tool, blocking: the engine's own dialog, which the mod raises as the built-in with today's
            # `questions` (the debug log names the raise) and the terminal draws with both options.
            raised = "$.tool.call (sminos): AskUserQuestion (questions)"
            try:
                wait_for("the engine's dialog", 180, lambda: raised in self.debug(name)
                         and "Red" in self.pane_of(name) and "Blue" in self.pane_of(name))
                up = True
            except TimeoutError:
                up = False
            uses = [i for i, _ in self.calls(sid)]
            chose = [line.split("sheet: ", 1)[1] for line in self.debug(name).splitlines() if "sheet: today" in line]
            self.check("no-surface (%s): today's tool, its blocking dialog up, no record" % label,
                       up and chose and not any("ask" in (i or {}) for i in uses)
                       and not os.path.exists(os.path.join(self.smh, "sheet", sid, "state.json")),
                       "dialog %s; choice %s; pane: %s" % ("up" if up else "not seen", chose[:1],
                                                           " | ".join(x.strip() for x in self.pane_of(name).splitlines() if x.strip())[-300:]))
            self.keys_to(name, "Escape")
            self.close(name)
        if not self.surfaces_alive():
            self.surface_up()

    def case_default(self):
        """C7's flip, with no model call: a session opened with no setting given (the env file names none) takes the
        sheet while the stand-in is alive, its record made at its start, and today's tool once the stand-in is stopped,
        with no record."""
        for label, up, want in (("the stand-in alive", True, "sheet: sheet (terminal): the surface standin is alive and suits"),
                                ("the stand-in stopped", False, "sheet: today: no surface is alive")):
            if up != bool(self.surfaces_alive()):
                self.surface_up() if up else self.surface_down()
            name = "default-%d" % len(self.results)
            sid = self.open(name, env=NO_MODEL)
            try:
                line = wait_for("the choice's debug line", 60,
                                lambda: next((l for l in self.debug(name).splitlines() if CHOICE.search(l)), None))
                chose = line[CHOICE.search(line).start():]
            except TimeoutError:
                chose = None
            try:
                wait_for("the record", 30 if up else 3, lambda: self.has_record(sid))
            except TimeoutError:
                pass
            # The choice is logged before the tool is registered, and either handler that fails to register it says so
            # and goes on (the sheet's handler still starts the record): such a line fails the case. The registered
            # schema itself is not observed with no model (TECH-DEBT 73); the model cases see the tool in use.
            unregistered = [l for l in self.debug(name).splitlines() if UNREGISTERED.search(l)]
            self.check("default (%s): with no setting given, %s, %s, and no handler logged a failed registration" % (
                           label, "the sheet" if up else "today's tool", "its record made at its start" if up else "no record"),
                       chose == want and self.has_record(sid) == up and not unregistered,
                       "choice %r; record %s; %s" % (chose, self.has_record(sid), [l[-160:] for l in unregistered[:2]]))
            self.close(name)
        if not self.surfaces_alive():
            self.surface_up()

    def cards_up(self, projects):
        """A version-2 stand-in (sheet_surface.py --v 2) naming `projects`, beside the local one."""
        argv = [sys.executable, "-B", SURFACE, "--v", "2", "--name", "standin-cards", "--every", "2",
                "--url", "https://desk.example/cards/mref-live"]
        for p in projects:
            argv += ["--project", p]
        proc = subprocess.Popen(argv, env=self.local_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs.append(proc)
        wait_for("the cards stand-in's registration", 10,
                 lambda: any(s.get("name") == "standin-cards" for s in self.surfaces_alive()))
        return proc

    def cards_down(self, proc):
        proc.send_signal(signal.SIGTERM)
        proc.wait(10)

    def case_ssh_reach(self):
        """C6.4's R9 and §S3: under SSH with the setting on, the local stand-in alive beside a version-2 one, the
        choice takes the sheet only where the version-2 one names the session's project. The work directory's
        project is the one the probe's facts give; a probe that gives none fails the case."""
        ssh = {"SSH_CONNECTION": "192.0.2.1 50000 192.0.2.2 22", "SMINOS_QUESTION_SHEET": "1"}
        if not self.surfaces_alive():
            self.surface_up()
        cards = self.cards_up([])
        r = self.cli("sheet", "probe", "--session", str(uuid.uuid4()), "--remote", "--cwd", self.work)
        facts = (json.loads(r.stdout or "{}") if r.returncode == 0 else {}).get("facts") or {}
        self.cards_down(cards)
        if not facts.get("project"):
            # The harness's work directory is a project: a probe that names none is a failure, with what it said.
            self.check("ssh-reach: the probe gives the work directory's project", False,
                       "exit %s: %s" % (r.returncode, (r.stdout or r.stderr).strip()[-500:]))
            return
        for label, projects, want in (
                ("names its project", [facts["project"]], "sheet: sheet (terminal): the surface standin-cards is alive and suits"),
                ("names another", ["another-project"], "sheet: today: no alive remote surface names this session's project")):
            cards = self.cards_up(projects)
            name = "reach-%d" % len(self.results)
            self.open(name, env=ssh)
            try:
                wait_for("the choice's debug line", 60, lambda: self.debug_lines(name, "sheet: "))
                chose = [line.split("sheet: ", 1)[1] for line in self.debug_lines(name, "sheet: ")
                         if "sheet: sheet" in line or "sheet: today" in line]
            except TimeoutError:
                chose = []
            self.check("ssh-reach (%s): %s" % (label, want), bool(chose) and ("sheet: " + chose[0]) == want,
                       "choice %s" % chose[:1])
            self.close(name)
            self.cards_down(cards)

    def case_nested(self):
        other = str(uuid.uuid4())
        debug = os.path.join(self.root, "debug-nested.log")
        inner = ("set -e; . %s; export MAWS_QUESTION_SHEET=2:%s SMINOS_QUESTION_SHEET=1; cd %s; exec claude -p "
                 "--plugin-dir %s --model haiku --output-format stream-json --verbose --debug-file %s 'Reply with ok.'") % (
            shlex.quote(self.envfile), other, shlex.quote(self.work), shlex.quote(self.plugin), shlex.quote(debug))
        r = subprocess.run(["env", "-i", "/bin/bash", "--noprofile", "--norc", "-c", inner], capture_output=True,
                           text=True, timeout=180)
        init = next((json.loads(x) for x in r.stdout.splitlines() if '"subtype":"init"' in x), {})
        sid = init.get("session_id", "")
        with open(debug, errors="replace") as f:
            said = [line for line in f if "MAWS_QUESTION_SHEET" in line]
        self.check("nested: a claude -p naming another session takes no sheet, and its debug log says the variable did not match",
                   r.returncode == 0 and sid and any("names another session (%s, not %s)" % (other, sid) in s for s in said)
                   and not os.path.exists(os.path.join(self.smh, "sheet", sid, "state.json")),
                   "exit %s; session %s; debug %s" % (r.returncode, sid, [s.strip()[-160:] for s in said][:2]))

    # -- move (C8's M2)

    def case_move(self):
        """H1, H2 and H3 on a real move: X asks q1 under the sheet; ← (then, in a second pass, `/background`) moves the
        conversation to Y, whose start adopts X's record: one record under X's directory naming Y its keeper at
        generation 1, Y's pointer naming it, no directory of Y's. An answer put under X's address (Y's in the second
        pass) is delivered in Y's transcript once and in X's not at all, nothing stays pending, and the adoption's context reached
        Y's conversation once, by that answer's idle prompt. The engine moves as
        the plan's "The engine's move, as measured" says, which the run that gates M2 measured again (the plan's "As
        run" names that engine and the times this prints)."""
        for i, (label, typed) in enumerate(MOVES):
            name = "move-%d" % i
            # The background host's workers write their debug logs where CLAUDE_CODE_DEBUG_LOGS_DIR says (with
            # DEBUG_SDK=1; see `workers`), so a failure can say what Y's module did.
            x = self.open(name, env={"SMINOS_QUESTION_SHEET": "1", "CLAUDE_CODE_DEBUG_LOGS_DIR": self.workers, "DEBUG_SDK": "1"})
            asked = self.ask(name, {"ask": [{"question": "Move %d: which fruit?" % (i + 1), "header": "Fruit",
                                             "options": [{"label": "Apple"}, {"label": "Pear"}]}]})
            if not (asked or "").startswith("Added q1."):
                self.check("move (%s): X asks q1" % label, False, asked)
                self.close(name)
                continue
            # The record's identity before the move, minted as a /clear's witness mints it (a fresh record has none
            # yet): the move keeps the record, so the same nonce must be there after (H1).
            self.cli("sheet", "witness", "--session", x)
            incarnation = self.incarnation(x)
            if typed:
                self.keys_to(name, "-l", typed)
                time.sleep(0.4)
            t0 = time.monotonic()
            self.keys_to(name, "Enter" if typed else "Left")
            try:
                y = wait_for("the record naming the successor", 30, lambda: self.keeper(x))
            except TimeoutError:
                st = self.read_state(x)
                self.check("move (%s): Y adopts X's record" % label, False, "keeper %s; X's module: %s; the workers': %s" % (
                    (st or {}).get("keeper"), self.debug_lines(name, "sheet: ")[-4:], self.worker_lines("sheet: ")[-4:]))
                self.close(name)
                continue
            took = time.monotonic() - t0
            print("  as run: %s to the record naming Y: %.2f s" % (label, took), flush=True)
            st = self.read_state(x) or {}
            pointer = os.path.join(self.smh, "sheet", ".keepers", y)
            try:
                with open(pointer) as f:
                    named = f.read()
            except OSError:
                named = ""
            self.check("move (%s): one record, under X's directory, its session and .incarnation as before, naming Y its "
                       "keeper at generation 1; Y's pointer holds X's id; no directory of Y's" % label,
                       st.get("session") == x and bool(incarnation) and self.incarnation(x) == incarnation
                       and st.get("keeper") == y
                       and st.get("keeperGen") == 1 and named == x + "\n"
                       and not os.path.exists(os.path.join(self.smh, "sheet", y)),
                       "X %s, Y %s: session %s, .incarnation %s, keeper %s, keeperGen %s, pointer %r, %.2f s" % (
                           x[:8], y[:8], st.get("session", "")[:8],
                           "none before the move" if not incarnation
                           else "as before" if self.incarnation(x) == incarnation else "changed",
                           (st.get("keeper") or "")[:8], st.get("keeperGen"), named[:80], took))
            at = x if i == 0 else y
            r = self.cli("sheet", "answer", "--session", at, "q1", "--pick", "Apple")
            try:
                key = json.loads(r.stdout)["results"][0]["key"]
            except (ValueError, KeyError, IndexError):
                self.check("move (%s): an answer under %s's address is taken" % (label, "XY"[i]), False,
                           "exit %s: %s" % (r.returncode, (r.stdout + r.stderr).strip()[-300:]))
                self.end_move(name, y)
                continue
            # The idle route opens in Y; were it not to, Y's next turn would carry the answer: a prompt given to Y
            # says which, and the check still holds the answer to one delivery.
            idle = self.landed(x, [key], 60)
            if not idle:
                self.prompt_to(y, "Reply with the single word ok.")
                self.landed(x, [key], 90)
            try:
                self.idle(y, 60)
            except TimeoutError:
                pass          # a background job's worker ends with its turn, and its bridge with it
            st = self.read_state(x) or {}
            in_y, in_x = self.carrying(y, key), self.carrying(x, key)
            self.check("move (%s): the answer under %s's address is in Y's transcript once and in X's not at all; "
                       "nothing stays pending" % (label, "XY"[i]),
                       len(in_y) == 1 and not in_x and st.get("pending") == [],
                       "%s; in Y %s, in X %s, pending %s" % ("by the idle route" if idle else "not by the idle route: by Y's next turn",
                                                           [k for k, _, _ in in_y], [k for k, _, _ in in_x], st.get("pending")))
            # H2: Y's SessionStart settles while its choice still adopts, so the start's context is a notice on its
            # next route (N12), which the answer's idle prompt is: its head and q1, once in Y's transcript.
            told = [t for _, _, t, _ in self.envelopes(y) if MOVED_HEAD in t]
            self.check("move (%s): Y's transcript holds the adoption's context once, its head and q1, after the "
                       "answer's idle turn" % label,
                       len(told) == 1 and "q1" in told[0] and "Move %d: which fruit?" % (i + 1) in told[0],
                       [t[:200] for t in told])
            self.end_move(name, y)
        self.move_agent()

    def move_agent(self):
        """H8's first half (C8's N29): a background agent asks under X's sheet and goes on to a long reply, so it waits
        on the model; its answer is put about 1.5 s before ←. The engine only queues a message for a running agent,
        and the move cuts its request, so the send is no evidence. Watched from the put on, the record must show the
        answer sent to that agent (its outcome the agent's, not taken) before ←, never the main conversation's or
        delivered first; after, it must reach the agent (its send's row in the agent's transcript) or the main
        conversation (a route's row), and the record never reads it delivered while no such row holds it."""
        name = "move-agent"
        x = self.open(name, env={"SMINOS_QUESTION_SHEET": "1", "CLAUDE_CODE_DEBUG_LOGS_DIR": self.workers, "DEBUG_SDK": "1"})
        inner = call_prompt({"ask": [{"question": "Moving agent: which tree?", "options": [{"label": "Oak"}, {"label": "Elm"}]}]})
        inner = inner.replace("Then reply with only the first line of the tool's result.",
                              "Then, as your final reply, write a story of about 1500 words about a lighthouse keeper, "
                              "and after it any message you received while working, word for word.")
        self.say(name, "Use the Agent tool once (subagent_type general-purpose, description tree-asker, run_in_background "
                       "true) with this as its whole prompt: %s Then reply with only: started." % json.dumps(inner))
        asked = lambda: next((r for i, r in self.calls(x, sub=True) if "Moving agent" in json.dumps(i) and r), None)
        try:
            wait_for("the agent's question asked", 180, asked)
        except TimeoutError:
            self.check("move (agent): a background agent asks under X", False, self.calls(x, sub=True)[-2:])
            self.close(name)
            return
        q = self.subagent_q(x, "Moving agent")
        agent = ((q or {}).get("asker") or {}).get("agentId")
        time.sleep(1.0)       # its call returned: the agent's next request, the long reply, is on its way
        keys = self.put_answers(x, [(q["id"], 1, "agent-oak", "Oak")]) if q and agent else []
        if not keys:
            self.check("move (agent): an answer to the agent's question is taken", False, q)
            self.close(name)
            return
        key = keys[0]
        put = time.monotonic()

        def mark():
            """What the record says of the key now: delivered, the main conversation's, sent to the agent, held
            (taken for it, not yet sent), or queued."""
            st = self.read_state(x) or {}
            closed = (st.get("closed") or {}).get(q["id"]) or {}
            if closed.get("key") == key and closed.get("deliveredAt"):
                return "delivered"
            o = next((o for o in st.get("pending", []) if o.get("key") == key), None)
            if o is None:
                return "queued"     # in the inbox still: no step has applied it yet
            if o.get("recipient") == "main":
                return "main"
            return "sent" if o.get("recipient") == {"agentId": agent} and o.get("taken") is False else "held"

        def holders(y=None):
            """The rows of X's transcripts (and Y's, once known) that deliver the key: a route's in a main
            conversation, or the agent's send's row (a user row, or a queued attachment, from this plugin as the
            coordinator) in that agent's own transcript. Each line is parsed on its own: one being written is skipped, no other."""
            sids = (x,) if y is None else (x, y)
            out = ["main of %s" % "XY"[sid == y] for sid in sids if self.carrying(sid, key)]
            for sid in sids:
                for p in glob.glob(os.path.join(self.cfg, "projects", "*", sid, "subagents", "agent-%s.jsonl" % agent)):
                    try:
                        with open(p, errors="replace") as f:
                            lines = f.readlines()
                    except OSError:
                        continue
                    for line in lines:
                        try:
                            r = json.loads(line)
                        except ValueError:
                            continue
                        if not isinstance(r, dict):
                            continue
                        a = r.get("attachment") if r.get("type") == "attachment" else None
                        a = a if isinstance(a, dict) and a.get("type") == "queued_command" else None
                        origin, said = (a.get("origin"), a.get("prompt")) if a else \
                            (r.get("origin"), (r.get("message") or {}).get("content")) if r.get("type") == "user" else (None, None)
                        if origin == {"kind": "coordinator", "plugin": "sminos"} \
                                and any(key in b[0] for b in blocks(text_of(said))):
                            out.append("agent in %s" % "XY"[sid == y])
                            break
            return sorted(set(out))
        # Every read of the record goes through here: the first time it reads delivered, wherever the check is (before
        # the move, waiting for the successor, after), the rows that deliver the key are read at once, after it.
        first = {}

        def observe(y=None):
            m = mark()
            if m == "delivered" and "held" not in first:
                first["held"], first["at"] = holders(y), time.strftime("%H:%M:%S")
            return m
        # Watched from the put: the move comes about 1.5 s after it, once the record shows the key sent (waited for
        # up to 5 s, so a slow step shows as a late move, not as a pass that never saw the send).
        before = []
        while time.monotonic() - put < 5 and (time.monotonic() - put < 1.5 or "sent" not in before):
            m = observe()
            if not before or before[-1] != m:
                before.append(m)
            time.sleep(0.05)
        at_move = observe()
        gap = time.monotonic() - put
        self.keys_to(name, "Left")
        y, deadline = None, time.time() + 30
        while y is None and time.time() < deadline:
            observe()
            y = self.keeper(x)
            if y is None:
                time.sleep(0.1)
        if y is None:
            self.check("move (agent): Y adopts X's record", False, (self.read_state(x) or {}).get("keeper"))
            self.close(name)
            return
        deadline = time.time() + 180
        while "held" not in first and time.time() < deadline:
            observe(y)
            time.sleep(0.2)
        st = self.read_state(x) or {}
        seen = first.get("held")
        print("  as run: put to ← %.2f s, the record meanwhile %s and %s at ←; the answer %s; held then by %s; "
              "X's module: %s" % (
                  gap, before, at_move, "delivered at %s" % first["at"] if seen is not None else "not delivered in 180 s",
                  seen if seen is not None else holders(y),
                  [line[-160:] for line in self.debug_lines(name, "sheet: the subagent")][-3:]), flush=True)
        self.check("move (agent): before ←, the record shows the answer sent to the asking agent, never the main "
                   "conversation's or delivered first, and still sent at ←",
                   "sent" in before and not {"main", "delivered"} & set(before[:before.index("sent")]) and at_move == "sent",
                   "the record from the put to ← (%.2f s): %s, at ← %s" % (gap, before, at_move))
        self.check("move (agent): an answer put about 1.5 s before ← to a background agent waiting on the model reaches "
                   "the agent (its send's row) or the main conversation (a route's row), and when the record first "
                   "reads it delivered such a row holds it",
                   bool(seen) and key not in [o.get("key") for o in st.get("pending", [])],
                   "held when first read delivered (%s): %s; pending %s" % (
                       first.get("at"), seen, [o.get("key") for o in st.get("pending", [])]))
        self.end_move(name, y)

    def fresh_host(self):
        """The background host an earlier case left is stopped with its sessions: the engine refuses a shell whose
        gateway is not the one the host was started with ("the background service lacks this shell's LLM gateway"), and
        the cases differ in theirs. The host is this run's own (daemon_of)."""
        subprocess.run(["claude", "daemon", "stop", "--any"], cwd=self.work, env=self.local_env(), capture_output=True,
                       text=True, timeout=60)

    def spares(self):
        """The session ids of the engine's live registry records marked `spare` (a spare nobody has used yet)."""
        out = []
        for p in glob.glob(os.path.join(self.cfg, "sessions", "*.json")):
            try:
                with open(p) as f:
                    rec = json.load(f)
            except (OSError, ValueError):
                continue
            if rec.get("spare") is True and rec.get("sessionId") and rec.get("pid") and LB._alive(rec["pid"]):
                out.append(rec["sessionId"])
        return sorted(out)

    def has_record(self, sid):
        return os.path.exists(os.path.join(self.smh, "sheet", sid, "state.json"))

    def named(self, sid):
        """What under the sminos home's sheet/ names `sid`: its record, its lock, its staging, its pointer."""
        root = os.path.join(self.smh, "sheet")
        return sorted(os.path.relpath(p, root) for p in glob.glob(os.path.join(root, "**", sid + "*"), recursive=True)
                      + glob.glob(os.path.join(root, ".*", sid + "*")))

    def case_spare(self):
        """doperpowers#710 on the engine's background host, with no model call. X, opened under the sheet, has its
        record at its start. ← on its empty prompt starts the host, which starts a spare ahead of use (its registry
        record marked `spare`). Once the spare's module has chosen, the spare has no record, and `sheet show` finds
        none for it. A task typed in the agents view is its use: its record is made then (the turn itself fails, as
        no model answers). The spare the host starts next, stopped unused, leaves no record."""
        name = "spare"
        self.fresh_host()
        x = self.open(name, env=dict(NO_MODEL, SMINOS_QUESTION_SHEET="1", CLAUDE_CODE_DEBUG_LOGS_DIR=self.workers,
                                     DEBUG_SDK="1"))
        try:
            wait_for("X's record", 30, lambda: self.has_record(x))
        except TimeoutError:
            pass
        self.check("spare: a session opened in the terminal has its record at its start, as before", self.has_record(x),
                   "X %s" % x[:8])
        self.keys_to(name, "Left")
        try:
            first = wait_for("a spare", 60, lambda: self.spares()[:1])[0]
            wait_for("the spare's choice", 60, lambda: self.worker_lines(SPARE_HELD % first[:8]))
        except TimeoutError:
            self.check("spare: the host starts a spare, whose module holds its start", False,
                       "spares %s; the workers' lines %s" % (self.spares(), self.worker_lines("sheet: ")[-4:]))
            self.close(name)
            return
        time.sleep(3.0)
        shown = self.cli("sheet", "show", "--session", first)
        self.check("spare: a spare nobody has used has nothing under sheet/ (no record, lock or staging), and `sheet "
                   "show` finds no sheet for it", not self.named(first) and shown.returncode == 3,
                   "spare %s: %s, show exit %s" % (first[:8], self.named(first), shown.returncode))
        # The agents view's prompt starts a new background session on the spare; a space in it would be "reply".
        self.keys_to(name, "-l", "SPARE-TASK-%06d" % (int(time.time() * 1000) % 10 ** 6))
        time.sleep(0.4)
        self.keys_to(name, "Enter")
        try:
            wait_for("the spare's record once used", 60, lambda: self.has_record(first))
        except TimeoutError:
            pass
        self.check("spare: the spare a task used has its record once used", self.has_record(first),
                   "spare %s; spares now %s; the workers' lines %s" % (first[:8], self.spares(), self.worker_lines("sheet: ")[-3:]))
        try:
            refill = wait_for("the next spare", 60, lambda: [s for s in self.spares() if s != first][:1])[0]
        except TimeoutError:
            self.skip("spare: the next spare, stopped unused", "the host started no second spare in 60 s")
            self.close(name)
            return
        try:
            wait_for("the next spare's choice", 60, lambda: self.worker_lines(SPARE_HELD % refill[:8]))
        except TimeoutError:
            self.check("spare: the next spare's module holds its start", False,
                       "spare %s; the workers' lines %s" % (refill[:8], self.worker_lines("sheet: ")[-4:]))
            self.close(name)
            return
        time.sleep(3.0)
        stopped = subprocess.run(["claude", "stop", refill[:8]], cwd=self.work, env=self.local_env(), capture_output=True,
                                 text=True, timeout=60)
        try:
            wait_for("the next spare gone", 30, lambda: refill not in self.spares())
        except TimeoutError:
            pass
        time.sleep(2.0)
        self.check("spare: the next spare, stopped unused by the host's own `claude stop`, leaves nothing under sheet/",
                   refill not in self.spares() and not self.named(refill),
                   "spare %s: stop exit %s, still a spare %s, %s" % (refill[:8], stopped.returncode, refill in self.spares(),
                                                                     self.named(refill)))
        self.close(name)

    def case_prestart(self):
        """The question sheet's C7, with no model call. An engine MAWS starts ahead of use carries its proof and its mark;
        opened so in the terminal (the proof's row stands above the interactive one), it chooses the sheet run by MAWS and
        holds its start: nothing under sheet/ names it. A prompt is its use (Send's first message to an adopted engine):
        its record is made then (the turn itself fails, as no model answers). A second, stopped unused, leaves nothing."""
        for n, used in ((1, True), (2, False)):
            name, sid = "prestart-%d" % n, str(uuid.uuid4())
            self.open(name, args=("--session-id", sid),
                      env=dict(NO_MODEL, MAWS_QUESTION_SHEET="2:%s" % sid, MAWS_NATIVE_TO_HUMAN="1", MAWS_PRESTART="1"))
            try:
                wait_for("the prestart's choice", 60, lambda: PRESTART_HELD % sid[:8] in self.debug(name) or None)
            except TimeoutError:
                self.check("prestart: an engine MAWS started ahead of use holds its sheet's start", False,
                           "the debug log's sheet lines %s" % [l for l in self.debug(name).splitlines() if "sheet:" in l][-4:])
                self.close(name)
                continue
            time.sleep(3.0)
            self.check("prestart %d: chosen as MAWS's sheet, its start held: nothing under sheet/ names it" % n,
                       "sheet: sheet (maws): " in self.debug(name) and not self.named(sid), "%s: %s" % (sid[:8], self.named(sid)))
            if used:
                self.say(name, "PRESTART-USE-%06d" % (int(time.time() * 1000) % 10 ** 6))
                try:
                    wait_for("the record once used", 60, lambda: self.has_record(sid) or None)
                except TimeoutError:
                    pass
                self.check("prestart 1: its first prompt is its use: its record is made then", self.has_record(sid),
                           "%s: %s; the debug log's sheet lines %s" % (
                               sid[:8], self.named(sid), [l for l in self.debug(name).splitlines() if "sheet:" in l][-3:]))
                self.close(name)
            else:
                # The engine whose presence names this session: another the host registered meanwhile is not it.
                pid = next((p for p, s in self.presences() if s == sid), self.panes[name][0])
                self.close(name)
                try:
                    wait_for("the engine gone", 30, lambda: not LB._alive(pid) or None)
                    gone = True
                except TimeoutError:
                    gone = False
                time.sleep(2.0)
                self.check("prestart 2: stopped unused, its engine is gone and nothing under sheet/ names it",
                           gone and not self.named(sid), "%s: engine gone %s, %s" % (sid[:8], gone, self.named(sid)))

    def case_fork_near(self):
        """C7's measure of C8's wait for a move's row (N10), as every session would meet it once the sheet is every
        session's default, with no model call. Z, opened under the sheet, has its record at its start and a transcript
        (a prompt typed with no model writes its row); X, in the same folder with the sheet off, has no record and a
        transcript. Each form of start is timed FORK_NEAR_RUNS times with Z's record in place (a record near) and with
        it moved out of the sminos home (none near): a plain `claude`; `claude --resume X --fork-session`; `/fork`
        typed in X (a copy the background host starts as a job, its lines in the workers' log); `/branch` typed in X
        (the same process, its kept choice). A run's time is from the process's first logged line (for `/fork`, its
        job's creation, the workers' log being one file all of them append to) to its `sheet: <choice>` line; for
        `/branch`, which makes no choice, from the key to sminos's classic SessionStart settled. It is printed with
        the time from session.start raised to that line, the source the engine named for the classic SessionStart,
        how long the engine says sminos's session.start held the start, the module's other `sheet:` lines, and each
        `sheet probe` seen running for the session (whether it looked for a move, and with what wait). What C7
        requires (the dispatcher's ruling of 2026-12-04): a start the engine did not make a background worker waits for
        no move's row, every run with a record near within FORK_NEAR_SLACK_S of the control's median; `/fork`, a
        background copy whose start reads as a move's successor's, keeps C8's bounded wait and adopts nothing, within
        FORK_NEAR_WAIT_S and FORK_NEAR_SLACK_S of its control, each run with a record near asking for it (its probe
        seen with `--move --wait`). A run whose choice cannot be tied to its session is unmeasured, and fails. Then, to
        tell a move's successor from a plain fork at its start, it prints the environment each kind of new session sees
        at its session.start, read by a probe plugin in sessions of their own (fn_environments): these forms, Y after ←
        and after `/background`, and the host's spare; a form whose reading was never taken fails."""
        # The engine retries a request nobody answers for minutes; with none, a typed prompt's turn fails at once and
        # the prompt stays in the conversation (an Esc would take it back into the input, and /fork would find nothing).
        self.fresh_host()
        quiet = dict(NO_MODEL, CLAUDE_CODE_MAX_RETRIES="0")
        env = dict(quiet, SMINOS_QUESTION_SHEET="0", CLAUDE_CODE_DEBUG_LOGS_DIR=self.workers, DEBUG_SDK="1")
        z = self.open("fn-z", env=dict(quiet, SMINOS_QUESTION_SHEET="1"))
        typed = self.typed_row("fn-z", z, "FORK-NEAR-Z")
        self.check("fork-near: Z, opened under the sheet, has its record, and a prompt typed with no model wrote its row",
                   typed and self.has_record(z), "Z %s: record %s, row %s" % (z[:8], self.has_record(z), typed))
        self.close("fn-z")
        if not (typed and self.has_record(z)):
            return
        x = self.open("fn-x", env=env)
        typed = self.typed_row("fn-x", x, "FORK-NEAR-X")
        self.check("fork-near: X, opened with the sheet off, has nothing under sheet/, and its typed prompt's row",
                   typed and not self.named(x), "X %s: %s, row %s" % (x[:8], self.named(x), typed))
        if not typed:
            self.close("fn-x")
            return
        record, aside = os.path.join(self.smh, "sheet", z), os.path.join(self.root, "aside", z)
        os.makedirs(os.path.dirname(aside))
        # Z alone decides what is near: what an earlier case of this sitting left in the folder (prestart's record, a
        # spare's) is set aside for the case's whole run and put back at its end.
        others = [(os.path.join(self.smh, "sheet", *parts), os.path.join(self.root, "aside-others", *parts))
                  for n in self.near_records() if n != z for parts in ((n,), (".keepers", n))
                  if os.path.lexists(os.path.join(self.smh, "sheet", *parts))]
        for there, kept in others:
            os.makedirs(os.path.dirname(kept), exist_ok=True)
            os.rename(there, kept)
        forms = (("plain start", self.fn_start), ("--fork-session", self.fn_copy), ("/fork", self.fn_fork),
                 ("/branch", self.fn_branch))
        runs = {form: {True: [], False: []} for form, _ in forms}
        probes, stop = self.watch_probes()
        try:
            for i in range(FORK_NEAR_RUNS):
                for near in (True, False):
                    if near != os.path.isdir(record):
                        os.rename(*((aside, record) if near else (record, aside)))
                    print("  as run: round %d, %s (session ids under sheet/: %s)" % (
                        i + 1, "a record near" if near else "none near", [n[:8] for n in self.near_records()]), flush=True)
                    for form, measure in forms:
                        got = measure("%s%d" % ("n" if near else "c", i + 1), env)
                        got["probes"] = sorted(((round(last - first, 2), move, wait) for (sid, first, last, move, wait)
                                                in list(probes.values()) if sid == got.get("session")), key=str)
                        runs[form][near].append(got)
                        print("    %-15s %s" % (form, self.said(got)), flush=True)
        finally:
            stop.set()
            if not os.path.isdir(record) and os.path.isdir(aside):
                os.rename(aside, record)
            for there, kept in others:
                if os.path.lexists(kept) and not os.path.lexists(there):
                    os.rename(kept, there)
        self.close("fn-x")
        self.fn_environments(x, env)
        for form, _ in forms:
            near, control = ([g.get("took") for g in runs[form][c]] for c in (True, False))
            measured = None not in near + control
            base = statistics.median(control) if measured else None
            # The dispatcher's ruling of 2026-12-04: a start the engine did not make a background worker waits for no
            # move's row; /fork, a background copy the engine marks as it marks a move's successor, keeps C8's bounded
            # wait (N10) and adopts nothing.
            wait = FORK_NEAR_WAIT_S if form == "/fork" else 0.0
            if form == "/fork":
                adopted = [g for g in runs[form][True] if "a moved conversation's sheet is adopted" in str(g.get("choice"))]
                self.check("fork-near (/fork): with a record near, the copy adopts nothing", measured and not adopted,
                           "choices %s" % [g.get("choice") for g in runs[form][True]])
                # The wait asked for, not only a time within its bound: a start that stopped asking (the engine no
                # longer marking the copy a background worker, say) would pass the bound alone.
                ms = int(FORK_NEAR_WAIT_S * 1000)
                asked = [any(move and wait_ms == ms for _, move, wait_ms in g.get("probes") or []) for g in runs[form][True]]
                self.check("fork-near (/fork): with a record near, each run's start asks for a move's row with C8's wait "
                           "(a `sheet probe --move --wait %d` seen for the copy's session)" % ms, asked and all(asked),
                           "per run %s; probes (seen for s, a move looked for, its wait) %s" % (
                               asked, [g.get("probes") for g in runs[form][True]]))
            self.check("fork-near (%s): with a record near, each run within %.1f s of the control's median%s"
                       % (form, wait + FORK_NEAR_SLACK_S, ", C8's bounded wait included" if wait else ": no wait for a move's row"),
                       measured and max(near) <= base + wait + FORK_NEAR_SLACK_S,
                       "near %s s; none near %s s%s" % (
                           ["%.2f" % t if t is not None else "unmeasured" for t in near],
                           ["%.2f" % t if t is not None else "unmeasured" for t in control],
                           "" if measured else "; %s" % [g.get("note") for g in runs[form][True] + runs[form][False] if g.get("note")]))

    # -- the starts the flip lost a question at (sminos 1.132.1)

    def scripted(self):
        """A scripted model whose prompts `RUN-today`, `RUN-sheet` call the question tool in today's form and in the
        sheet's, and the environment of a session it answers, whose background workers write their debug logs."""
        self.fresh_host()
        described = lambda *labels: [{"label": l, "description": l} for l in labels]
        model = SM.ScriptedModel({
            "today": [{"name": SHEET_TOOL, "input": {"questions": [
                {"question": "Which colour?", "header": "Colour", "options": described("Red", "Blue"), "multiSelect": False}]}}],
            "sheet": [{"name": SHEET_TOOL, "input": {"ask": [
                {"question": "Which fruit?", "header": "Fruit", "options": described("Apple", "Pear")}]}}]})
        return model, dict(model.env, CLAUDE_CODE_DEBUG_LOGS_DIR=self.workers, DEBUG_SDK="1")

    def surface_is(self, up):
        if up != bool(self.surfaces_alive()):
            self.surface_up() if up else self.surface_down()

    def pending_asks(self, sid):
        """Today's tool's questions the session's bridge holds open: (request, the first question)."""
        try:
            s, body = LB.request(os.path.join(self.smh, "bridge", sid + ".sock"), "GET", "/requests", timeout=5)
        except OSError:
            return []
        return [(p.get("request"), (((p.get("input") or {}).get("questions") or [{}])[0]).get("question"))
                for p in (body or {}).get("pending") or [] if s == 200 and p.get("tool") == SHEET_TOOL]

    def turn(self, model, name, sid, text):
        """A prompt typed, and the last request it made of the scripted model once its turn is over."""
        t0 = time.time()
        self.say(name, text)
        wait_for("%s's request for %r" % (name, text), 60, lambda: model.since(t0))
        self.idle(sid, 60)
        return model.since(t0)[-1]

    def asks_by(self, body):
        """The question tool a request offers the model: its input's fields, and whether the built-in is there whole."""
        tool, own = SM.offered(body, SHEET_TOOL), SM.offered(body, "AskUserQuestion")
        return (sorted(((tool or {}).get("input_schema") or {}).get("properties") or {}),
                bool(own) and not own.get("defer_loading") and "Withdrawn in this session" not in own.get("description", ""))

    def successor(self, x):
        """The session X's transcript says the conversation moved to."""
        return next((r.get("continuedInSessionId") for r in self.rows(x) if r.get("type") == "continued-in"), None)

    def move_away(self, name, x, typed):
        if typed:
            self.keys_to(name, "-l", typed)
            time.sleep(0.4)
        self.keys_to(name, "Enter" if typed else "Left")
        return wait_for("the continued-in row", 30, lambda: self.successor(x))

    def case_today_move(self):
        model, env = self.scripted()
        try:
            for i, (label, typed) in enumerate(MOVES):
                name = "today-move-%d" % i
                self.surface_is(False)
                x = self.open(name, env=env)
                self.turn(model, name, x, "RUN-today")
                held = self.pending_asks(x)
                self.check("today-move (%s): with no surface alive X asks through today's tool, its question open, no record" % label,
                           [q for _, q in held] == ["Which colour?"] and not self.named(x), "%s; %s" % (held, self.named(x)))
                self.surface_is(True)
                t0 = time.time()
                y = self.move_away(name, x, typed)
                try:
                    kept = wait_for("the question on Y's bridge", 30, lambda: self.pending_asks(y))
                except TimeoutError:
                    kept = []
                chose = [l[CHOICE.search(l).start():] for l in self.copy_log(y, t0)[0].splitlines() if CHOICE.search(l)]
                # What names Y under sheet/ is at most the evidence that its start chose today's tool (N13).
                self.check("today-move (%s): a surface alive now, its successor keeps today's tool and the question, and has no "
                           "record" % label,
                           chose == ["sheet: today: a moved conversation's open questions are in today's tool"]
                           and kept == held and self.named(y) in ([], [os.path.join(".today", y)]),
                           "choice %s; open %s (X's %s); %s" % (chose, kept, held, self.named(y)))
                if i == 0 and kept:
                    code, out = LB.request(os.path.join(self.smh, "bridge", y + ".sock"), "POST", "/requests/%s/decision" % kept[0][0],
                                           {"behavior": "allow", "updatedInput": {"answers": {"Which colour?": "Blue"}}, "by": "cli"})
                    try:
                        seen = wait_for("the answer in a request", 60, lambda: [
                            b for b in model.since(t0) if '=\\"Blue\\"' in json.dumps(b["messages"])])
                    except TimeoutError:
                        seen = []
                    self.check("today-move (%s): answered from outside, the answer reaches Y's conversation" % label,
                               code == 200 and seen, "the bridge %s %s; %d requests since the move" % (code, out, len(model.since(t0))))
                elif kept:
                    # Y's transcript is written with the conversation at its first turn; then its worker ends.
                    self.prompt_to(y, "Go on.")
                    try:
                        wait_for("Y's transcript", 60, lambda: self.today_calls(y))
                        self.idle(y, 60)
                    except TimeoutError:
                        pass
                self.end_move(name, y)
                if i == 0:
                    continue
                wait_for("Y's worker gone", 30, lambda: y not in [s for _, s in self.presences()])
                again = self.open("today-move-y", args=["--resume", y], env=env)
                try:
                    moved = wait_for("the import", 30, lambda: self.imported(again))
                except TimeoutError:
                    moved = self.imported(again)
                self.check("today-move (%s): Y resumed under the sheet has the question on it, once" % label,
                           again == y and [q for _, q, _, _ in moved or []] == ["Which colour?"]
                           and [u for _, _, u, _ in moved or []] == [held[0][0]], "resumed %s; imported %s" % (again, moved))
                self.close("today-move-y")
        finally:
            model.close()
            self.surface_is(True)

    def case_resume_form(self):
        """A plain `claude --resume`, under the sheet, of a session that ran on today's tool, one that had asked and one
        that never did: which form of the question tool its requests offer the model, which the check prints and does
        not judge, and a call in each form put on the sheet."""
        model, env = self.scripted()
        try:
            for label, prompt in (("had asked", "RUN-today"), ("never asked", "One.")):
                name = "form-" + label.split()[0]
                self.surface_is(False)
                sid = self.open(name, env=env)
                self.turn(model, name, sid, prompt)
                self.close(name)
                self.surface_is(True)
                again = self.open(name + "-again", args=["--resume", sid], env=env)
                offered = self.asks_by(self.turn(model, name + "-again", again, "Two."))
                known = {u for u, _, _ in self.calls(sid, ids=True)}
                for text in ("RUN-today", "RUN-sheet"):
                    self.turn(model, name + "-again", again, text)
                got = [(sorted(i), r) for u, i, r in self.calls(sid, ids=True) if u not in known]
                chose = [l[CHOICE.search(l).start():][:120] for l in self.debug(name + "-again").splitlines() if CHOICE.search(l)]
                self.note("resume-form (%s)" % label, "choice %s; offered %s, the built-in whole %s" % (chose, offered[0], offered[1]))
                asked = [q["question"] for q in (self.read_state(sid) or {}).get("questions") or []]
                first = ["Which colour?"] if label == "had asked" else []       # the one asked before, moved onto the sheet
                self.check("resume-form (%s): under the sheet a call in today's form and one in the sheet's are both put on "
                           "it, the first told so" % label,
                           asked == first + ["Which colour?", "Which fruit?"] and len(got) == 2
                           and all(re.match(r"Added q\d+\.", r) for _, r in got) and "now go on the question sheet" in got[0][1]
                           and "now go on the question sheet" not in got[1][1],
                           "choice %s; on the sheet %s; answered %s" % (chose, asked, got))
                self.close(name + "-again")
        finally:
            model.close()

    def case_cache(self):
        """What the prompt cache keys on, before and after the sheet becomes the default under a session begun on
        today's tool: the plugin replaced and reloaded in the running process, then a resume and a fork that take the
        sheet. Each request must repeat the one before it whole and only add to its end; with the engine's tool search
        on and off, since it decides which tools a request carries whole."""
        for search in ("true", "false"):
            model, env = self.scripted()
            env = dict(env, ENABLE_TOOL_SEARCH=search)
            own, copy = self.plugin, os.path.join(self.root, "plugin-cache-" + search)
            shutil.copytree(own, copy, symlinks=True)
            source = os.path.join(copy, "hooks", "mods", "sheet-model.tsx")
            flag = "export const SHEET_DEFAULT = %s"
            with open(source) as f:
                new = f.read()
            if flag % "true" not in new:
                raise ValueError("sheet-model.tsx names no default that is on")
            with open(source, "w") as f:
                f.write(new.replace(flag % "true", flag % "false"))
            self.plugin, name = copy, "cache-" + search
            try:
                self.surface_is(True)
                sid = self.open(name, env=env)
                self.turn(model, name, sid, "RUN-today")
                before = self.turn(model, name, sid, "One.")
                with open(source, "w") as f:
                    f.write(new)
                seen = len(self.debug(name))
                self.say(name, "/reload-plugins")
                wait_for("the reload", 60, lambda: "session.start settled" in self.debug(name)[seen:])
                after = self.turn(model, name, sid, "Two.")
                chose = self.choices(name)
                self.check("cache (%s, tool search %s): the default turned on under a running session keeps its tool, and "
                           "its next request repeats the last one" % ("reload", search),
                           chose and all(c.startswith("sheet: today: ") for c in chose) and not changed(before, after),
                           "choices %s; %s" % (chose, changed(before, after)))
                self.close(name)
                for how, args in (("resume", []), ("fork", ["--fork-session"])):
                    other = "%s-%s" % (name, how)
                    again = self.open(other, args=["--resume", sid, *args], env=env)
                    got = self.turn(model, other, again, "Three.")
                    chose = self.choices(other)
                    self.check("cache (%s, tool search %s): the session takes the sheet and its first request repeats the "
                               "last one" % (how, search),
                               any(c.startswith("sheet: sheet (terminal)") for c in chose) and not changed(after, got),
                               "choices %s; %s" % (chose, changed(after, got)))
                    self.close(other)
                    if how == "resume":
                        after = got
            finally:
                self.plugin = own
                model.close()

    def choices(self, name):
        return [l[CHOICE.search(l).start():][:120] for l in self.debug(name).splitlines() if CHOICE.search(l)]

    def resume_in(self, name, target):
        """`/resume <id>` typed in a running session: the lines its debug log gained, once the process holds the target."""
        pid, t0 = self.panes[name][0], time.time()
        self.say(name, "/resume " + target)
        wait_for("%s's process to hold %s" % (name, target[:8]), 30, lambda: self.session_of(pid) == target)
        self.panes[name] = (pid, target)
        wait_for("%s's bridge" % name, 30, lambda: self.ping(target))
        return lambda: "\n".join(l for l in self.debug(name).splitlines() if (stamp_of(l) or 0) >= t0)

    def case_resume_inside(self):
        model, env = self.scripted()
        try:
            # A: a question on its sheet, answered while the session is stopped, so the answer is queued.
            self.surface_is(True)
            a = self.open("inside-a", env=env)
            self.turn(model, "inside-a", a, "RUN-sheet")
            self.close("inside-a")
            r = self.cli("sheet", "answer", "--session", a, "q1", "--pick", "Pear")
            self.surface_is(False)
            p0 = self.open("inside-p", env=env)
            before = self.asks_by(self.turn(model, "inside-p", p0, "One."))
            since = self.resume_in("inside-p", a)
            try:       # an answer owed across a stop leaves with the next message
                wait_for("the start's drain", 30, lambda: "q1" in ((self.read_state(a) or {}).get("closed") or {}))
            except TimeoutError:
                pass
            self.idle(a, 60)
            after = self.turn(model, "inside-p", a, "Two.")
            st = self.read_state(a) or {}
            self.check("resume-inside: a process on today's tool that resumes a session whose sheet holds a queued answer "
                       "delivers it, and offers the sheet's tool from then on, the engine raising no session.start",
                       r.returncode == 0 and before[0] == ["async", "questions"] and self.asks_by(after) == (["ask", "withdraw"], False)
                       and "q1" in (st.get("closed") or {}) and not st.get("pending")
                       and json.dumps(after["messages"]).count("[sheet v1] The human answered questions on your sheet.") == 1
                       and "session.start: raised" not in since(),
                       "before %s, after %s; closed %s, pending %s; the log's %s" % (
                           before, self.asks_by(after), st.get("closed"), st.get("pending"),
                           [l[-200:] for l in since().splitlines() if "sheet: " in l or "session.start: raised" in l][:6]))
            self.close("inside-p")
            # X: on the sheet with a question open, moved to Y, which adopts its record; X is then a predecessor.
            self.surface_is(True)
            x = self.open("inside-x", env=env)
            self.turn(model, "inside-x", x, "RUN-sheet")
            y = self.move_away("inside-x", x, None)
            wait_for("Y keeping X's record", 30, lambda: self.keeper(x) == y)
            self.end_move("inside-x", y)
            q0 = self.open("inside-q", env=env)
            before = self.asks_by(self.turn(model, "inside-q", q0, "One."))
            since = self.resume_in("inside-q", x)
            after = self.asks_by(self.turn(model, "inside-q", x, "RUN-today"))
            self.turn(model, "inside-q", x, "RUN-sheet")
            held = self.pending_asks(x)
            # What the request offers is not the check's: the engine sends the form the conversation recorded.
            self.check("resume-inside: in a process on the sheet that resumes a moved conversation's predecessor today's "
                       "tool answers a call in either form and asks; the record stays its successor's, untouched",
                       before == (["ask", "withdraw"], False) and self.keeper(x) == y
                       and sorted(q for _, q in held) == ["Which colour?", "Which fruit?"]
                       and [q["id"] for q in (self.read_state(x) or {}).get("questions") or []] == ["q1"],
                       "before %s, after %s; open %s; keeper %s; the log's %s" % (
                           before, after, held, self.keeper(x), [l[-200:] for l in since().splitlines() if "sheet: " in l][:6]))
            self.resume_in("inside-q", q0)
            back = self.asks_by(self.turn(model, "inside-q", q0, "RUN-sheet"))
            self.check("resume-inside: back in its own session the process is on the sheet again, and asks there",
                       back == (["ask", "withdraw"], False) and [q["question"] for q in (self.read_state(q0) or {}).get("questions") or []] == ["Which fruit?"],
                       "%s; %s" % (back, (self.read_state(q0) or {}).get("questions")))
            self.close("inside-q")
        finally:
            model.close()

    def attach(self, name, job):
        """A background session opened in a terminal of its own, as a person opens it: `claude attach <id>`."""
        inner = "set -e; . %s; cd %s; exec claude attach %s" % tuple(shlex.quote(v) for v in (self.envfile, self.work, job))
        subprocess.run(self.tmux + ["new-session", "-d", "-s", name, "-x", "200", "-y", "50",
                                    "env -i /bin/bash --noprofile --norc -c %s" % shlex.quote(inner)], check=True)
        wait_for("%s's prompt" % name, 30, lambda: "for shortcuts" in self.pane_of(name))
        time.sleep(1.0)

    def case_typed_fork(self):
        """`/fork` typed in X with two questions open, twice: the background host makes each copy, which waits for a
        prompt. The first gets it as a person gives it, typed in the copy opened by `claude attach`; the second through
        its bridge, as a desk sends one, for which the engine raises sminos's module no `prompt.submit`, so what waits for
        a route waits for the first tool result: noted, not judged."""
        model, env = self.scripted()
        env = dict(env, SMINOS_QUESTION_SHEET="1")
        name, copies = "typed-fork", []
        try:
            self.surface_is(True)
            x = self.open(name, env=env)
            for _ in range(2):
                self.turn(model, name, x, "RUN-sheet")
            asked = [q["id"] for q in (self.show(x) or {}).get("open", [])]
            for way in ("typed in it", "through its bridge"):
                before = set(self.jobs())
                self.say(name, "/fork")
                job, state = wait_for("the fork's job", 30, lambda: next(
                    ((j, s) for j, s in self.jobs().items() if j not in before), None))
                copy = state["sessionId"]
                copies.append((job, copy))
                wait_for("the copy's record", 30, lambda: self.has_record(copy))
                wait_for("the copy's bridge", 60, lambda: self.ping(copy))
                empty = (self.show(copy) or {}).get("open")
                typed = way == "typed in it"
                if typed:
                    self.attach("the-copy", job)
                t0 = time.time()
                if typed:
                    self.say("the-copy", "RUN-sheet")
                else:
                    self.prompt_to(copy, "RUN-sheet")
                wait_for("the copy's question", 60, lambda: (self.read_state(copy) or {}).get("questions"))
                self.idle(copy, 60)
                if typed:
                    self.close("the-copy")
                # The scripted model answers no other session now, so every request since is the copy's.
                sent = model.since(t0)
                telling = [json.dumps(b["messages"]).count(COPY_LINE) for b in sent]
                results = [text_of(b.get("content")) for m in (sent[0]["messages"] if sent else []) if isinstance(m.get("content"), list)
                           for b in m["content"] if b.get("type") == "tool_result"]
                held = sorted({int(n) for r in results for n in re.findall(r"\bq(\d+)\b", r)})
                got = [r for _, r in self.calls(copy) if r]
                added = re.match(r"Added q(\d+)\.", got[-1] if got else "")
                own = [q["id"] for q in (self.show(copy) or {}).get("open", [])]
                told = [(k, t) for _, k, t, _ in self.envelopes(copy) if COPY_LINE in t]
                self.check("typed-fork (%s): /fork typed with questions open: the copy's sheet starts empty, and it is told so once" % way,
                           asked == ["q1", "q2"] and copy != x and empty == [] and len(told) == 1 and telling and telling[-1] == 1,
                           "X's open %s; the copy %s; its open %s; told %r" % (asked, copy, empty, told))
                line = "the line in each of the copy's requests %s (its first turn's), by the route %s" % (telling, [k for k, _ in told])
                if typed:
                    self.check("typed-fork (%s): the first request the copy makes of a model says so" % way, telling[:1] == [1], line)
                else:
                    self.note("typed-fork (%s): when the copy is told" % way, line)
                self.check("typed-fork (%s): the first id the copy asks under is past every id its conversation holds" % way,
                           held and added and int(added.group(1)) > held[-1] and own == ["q" + added.group(1)],
                           "the conversation holds %s; the results in the copy %s; its open %s" % (["q%d" % n for n in held], got, own))
            r = self.cli("sheet", "answer", "--session", x, "q1", "--pick", "Pear")
            key = ((json.loads(r.stdout) if r.returncode == 0 else {}).get("results") or [{}])[0].get("key", "-")
            landed = self.landed(x, [key], 60)
            self.idle(x, 60)
            in_x, in_copies = self.carrying(x, key), [self.carrying(c, key) for _, c in copies]
            still = [q["id"] for q in (self.show(x) or {}).get("open", [])]
            theirs = [[q["id"] for q in (self.show(c) or {}).get("open", [])] for _, c in copies]
            self.check("typed-fork: an answer to the original's question reaches the original once and never a copy",
                       landed and len(in_x) == 1 and in_copies == [[], []] and still == ["q2"] and theirs == [["q3"], ["q3"]],
                       "X's rows %r; the copies' %s; X's open %s; the copies' %s" % ([t[:200] for _, t, _ in in_x], in_copies, still, theirs))
        finally:
            for job, copy in copies:
                self.stop_job(job, copy)
            self.close(name)
            model.close()

    def case_pressed(self):
        """A press's line as a machine that was handed one puts it (test_sheet_press.py's `press` and `bound`), pressed
        PRESSED_AGO_S before the append, the session stopped between."""
        model, env = self.scripted()
        env = dict(env, SMINOS_QUESTION_SHEET="1")
        try:
            self.surface_is(True)
            sid = self.open("pressed", env=env)
            self.turn(model, "pressed", sid, "RUN-sheet")
            self.close("pressed")
            wait_for("the session's process gone", 30, lambda: sid not in [s for _, s in self.presences()])
            q = self.state(sid)["questions"][0]
            scripts = os.path.join(self.plugin, "skills", "sminos", "scripts")
            digest = subprocess.run([sys.executable, "-B", "-c", "import json, sys; sys.path.insert(0, sys.argv[1]); import sminos; "
                                     "print(sminos.sibling_module('sminos_sheet').question_digest(json.load(sys.stdin)))", scripts],
                                    env=self.local_env(), input=json.dumps(q), capture_output=True, text=True, check=True).stdout.strip()
            pressed = time.time() - PRESSED_AGO_S
            at = datetime.datetime.fromtimestamp(pressed, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (pressed % 1 * 1000)
            key = "desk-%s" % uuid.uuid4().hex[:16]
            code, out, err = self.put(sid, [{"v": 1, "key": key, "kind": "answer", "id": q["id"], "revision": q["revision"], "picks": ["Pear"],
                                             "by": "desk", "press": {"at": at},
                                             "bound": {"id": q["id"], "revision": q["revision"], "digest": digest}}])
            with open(os.path.join(self.smh, "sheet", sid, "press.jsonl")) as f:
                line = json.loads(f.read().splitlines()[-1])
            appended = datetime.datetime.strptime(line["at"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc).timestamp()
            self.check("pressed: put to a stopped session, a press's line waits in the press file under the door's own time",
                       code == 0 and [r.get("state") for r in (out or {}).get("results", [])] == ["queued"] and line["press"] == {"at": at}
                       and appended - pressed >= PRESSED_AGO_S, "exit %s %s %s; pressed %s, appended %s" % (code, out, err, at, line["at"]))
            self.open("pressed-again", args=["--resume", sid], env=env)
            body = self.turn(model, "pressed-again", sid, "Two.")
            self.landed(sid, [key], 30)
            rows = self.carrying(sid, key)
            said = next((l for l in (rows[0][1] if rows else "").splitlines() if ACROSS_STOP.search(l)), "")
            minute = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
            times = ACROSS_STOP.search(said)
            self.check("pressed: resumed, the envelope says the answer was given when it was pressed, not when it was appended, once",
                       len(rows) == 1 and json.dumps(body["messages"]).count(key) == 1 and times
                       and times.group(2) == minute(pressed) != minute(appended) and "Pear" in said,
                       "pressed %s, appended %s; the envelope's line %r; rows %d" % (minute(pressed), minute(appended), said, len(rows)))
            st = self.read_state(sid) or {}
            verdict = (st.get("laterVerdicts") or {}).get(key) or (st.get("verdicts") or {}).get(key)      # as the step looks one up
            self.check("pressed: applied once, its verdict and outcome recorded, nothing left pending or open",
                       (verdict or {}).get("verdict") == "applied" and not st.get("questions") and not st.get("pending") and "deliveredAt" in (st.get("closed") or {}).get("q1", {})
                       and st.get("press", {}).get("skipped") == 0,
                       "verdict %s; closed %s; pending %s; press %s" % (verdict, st.get("closed"), st.get("pending"), st.get("press")))
            self.close("pressed-again")
        finally:
            model.close()

    def typed_row(self, name, sid, mark):
        """A prompt typed with no model: whether its user row reached the session's transcript, the turn that fails
        over (no retry) and the session idle."""
        self.say(name, mark)
        try:
            wait_for("%s's row" % mark, 30, lambda: any(
                r.get("type") == "user" and mark in text_of((r.get("message") or {}).get("content")) for r in self.rows(sid)))
        except TimeoutError:
            return False
        try:
            self.idle(sid, 60)
        except TimeoutError:
            return False
        return True

    def near_records(self):
        """The session ids under the sminos home's sheet/ and sheet/.keepers/: what the start's `near` lists."""
        root, names = os.path.join(self.smh, "sheet"), []
        for d in (root, os.path.join(root, ".keepers")):
            try:
                names += os.listdir(d)
            except OSError:
                pass
        return sorted(n for n in names if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", n))

    def watch_probes(self):
        """Each `sminos sheet probe` of this check's plugin seen running, from `ps` polled every 50 ms until the event
        returned is set: {pid: (session, first seen, last seen, whether it looks for a move, its wait or None)}."""
        seen, stop = {}, threading.Event()
        script = os.path.join(self.plugin, "skills", "sminos", "scripts", "sminos_cli.py")   # what the launcher runs

        def poll():
            while not stop.is_set():
                out = subprocess.run(["ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True).stdout
                now = time.time()
                for line in out.splitlines():
                    if script not in line or " sheet probe " not in line:
                        continue
                    pid, argv = line.split(None, 1)
                    sid = re.search(r"--session (\S+)", argv)
                    wait = re.search(r"--wait (\d+)", argv)
                    first = seen.get(pid, (None, now))[1]
                    seen[pid] = (sid and sid.group(1), first, now, " --move" in argv, wait and int(wait.group(1)))
                stop.wait(0.05)
        threading.Thread(target=poll, daemon=True).start()
        return seen, stop

    def timing(self, text, since=None, end=CHOICE):
        """A start's times read from debug lines: from the first line (or `since`, a time) to the line `end` finds
        (the start choice's), with what the engine and the module logged up to a second past it."""
        lines = [(stamp_of(line), line.rstrip()) for line in text.splitlines()]
        lines = [(t, line) for t, line in lines if t is not None and (since is None or t >= since)]
        choice = next(((t, line) for t, line in lines if end.search(line)), None)
        if choice is None:
            return {"took": None, "note": "no %s line among %d lines%s" % (
                "choice" if end is CHOICE else "such", len(lines), "" if since is None else " since the key")}
        t0 = since if since is not None else lines[0][0]
        window = [(t, line) for t, line in lines if t <= choice[0] + 1.0]
        settled = [(t, m) for t, line in window for m in [SETTLED.search(line)] if m and "sminos" in m.group(1)]
        raised = [t for t, line in window if "session.start: raised" in line and t <= choice[0]]
        classic = [t - float(m.group(3)) / 1000 for t, m in settled if m.group(2) == "classic.SessionStart"]
        return {"took": choice[0] - t0, "at": choice[0], "choice": choice[1][end.search(choice[1]).start():][:160],
                "raised": choice[0] - raised[-1] if raised else None, "starts": len(raised),
                "sources": sorted({m.group(1) for _, line in window for m in [SOURCE_SEEN.search(line)] if m}),
                "held": next((float(m.group(3)) for _, m in settled if m.group(2) == "session.start"), None),
                "classic": min(classic) - raised[-1] if classic and raised else None,
                "sheet": [line[line.index("sheet: "):][:160] for _, line in window if "sheet: " in line and not CHOICE.search(line)]}

    def said(self, got):
        """One run's line as printed."""
        if got.get("took") is None:
            return "unmeasured: %s" % got.get("note")
        ms = lambda s: "%.0f ms" % (s * 1000) if s is not None else "(not logged)"
        return ("%.2f s to %r (%s from session.start raised); source %s; sminos's session.start held it %s; the classic "
                "SessionStart reached sminos %s after session.start was raised; probes (seen for s, a move looked for, its "
                "wait) %s; other sheet lines %s%s" % (
                    got["took"], got["choice"], ms(got["raised"]), "/".join(got["sources"]) or "not named",
                    ms(got["held"] / 1000 if got["held"] is not None else None), ms(got["classic"]),
                    got.get("probes"), got["sheet"], "; %s" % got["note"] if got.get("note") else ""))

    def fn_start(self, tag, env, args=()):
        """A new interactive process in the folder, timed from its own debug file's first line, then closed."""
        name = "fn-%s-%s" % ("copy" if args else "start", tag)
        sid = self.open(name, args=args, env=env)
        try:
            wait_for("%s's choice" % name, 30, lambda: CHOICE.search(self.debug(name)))
        except TimeoutError:
            pass
        time.sleep(1.5)       # the engine's lines that follow the choice (the start settled, the classic hooks)
        got = dict(self.timing(self.debug(name)), session=sid)
        self.close(name)
        return got

    def fn_copy(self, tag, env):
        return self.fn_start(tag, env, args=("--resume", self.panes["fn-x"][1], "--fork-session"))

    def jobs(self):
        """The background host's jobs: {job directory: its state} for each whose state names a session."""
        out = {}
        for path in glob.glob(os.path.join(self.cfg, "jobs", "*", "state.json")):
            try:
                with open(path) as f:
                    state = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(state, dict) and state.get("sessionId") and state.get("createdAt"):
                out[os.path.basename(os.path.dirname(path))] = state
        return out

    def fn_fork(self, tag, env):
        """`/fork` typed in X: the job the background host makes for the copy (measured on 2.1.336: one at once, its
        state naming the copy's session and when it was made), timed from the job's creation to the choice in the
        copy's own file of the workers' logs (`copy_log`), then stopped by `claude stop`. A run whose choice cannot be
        tied to the copy is unmeasured, so it fails."""
        name = "fn-x"
        before = set(self.jobs())
        self.keys_to(name, "-l", "/fork")
        time.sleep(0.4)
        t0 = time.time()
        self.keys_to(name, "Enter")
        try:
            job, state = wait_for("the fork's job", 30, lambda: next(
                ((j, s) for j, s in self.jobs().items() if j not in before), None))
        except TimeoutError:
            return {"took": None, "note": "no job in 30 s; X's pane ends %r" % self.pane_of(name).strip()[-300:]}
        sid = state["sessionId"]
        made = stamp_of(state["createdAt"] + " ") or t0
        try:
            wait_for("the fork's choice", 30, lambda: CHOICE.search(self.copy_log(sid, made)[0]))
        except TimeoutError:
            pass
        time.sleep(1.5)       # the engine's lines that follow the choice
        text, how = self.copy_log(sid, made)
        got = dict(self.timing(text, since=made), session=sid) if text else {"took": None, "session": sid}
        starts = text.count("session.start: raised")
        if got.get("took") is not None and starts != 1:
            got["took"] = None      # not one start in the copy's own lines: the choice is no one's for sure
        got["note"] = "job %s made %.2f s after the key; %s, %d session.start raised in it since" % (job, made - t0, how, starts)
        self.stop_job(job, sid)
        return got

    def stop_job(self, job, sid):
        """A background session stopped by `claude stop`, or by its presence's pid where that did not end it."""
        subprocess.run(["claude", "stop", job], cwd=self.work, env=dict(self.local_env(), **NO_MODEL),
                       capture_output=True, text=True, timeout=60)
        try:
            wait_for("the fork stopped", 30, lambda: sid not in [s for _, s in self.presences()])
        except TimeoutError:
            for pid, s in self.presences():
                if s == sid:
                    os.kill(pid, signal.SIGTERM)

    def copy_log(self, sid, since):
        """A background session's own lines from `since` on, and how they were found: the file of the workers' logs the
        engine named by its session id, else the one file there that names the session in its lines and holds one
        session.start; with neither, none (its timing is then unmeasured)."""
        def lines(path):
            try:
                with open(path, errors="replace") as f:
                    return [line for line in f if (stamp_of(line) or 0) >= since], True
            except OSError:
                return [], False
        own, found = lines(os.path.join(self.workers, sid + ".txt"))
        if found:
            return "".join(own), "its own file"
        naming = [p for p in sorted(glob.glob(os.path.join(self.workers, "*")))
                  if any(sid in line for line in lines(p)[0]) and sum("session.start: raised" in l for l in lines(p)[0]) == 1]
        if len(naming) == 1:
            return "".join(lines(naming[0])[0]), "the one file naming it (%s)" % os.path.basename(naming[0])
        return "", "no file of the workers' logs is its own (%d name it)" % len(naming)

    def workers_since(self, since):
        """Every worker's lines from `since` on, the files of the workers' logs read in turn."""
        out = []
        for path in sorted(glob.glob(os.path.join(self.workers, "*"))):
            try:
                with open(path, errors="replace") as f:
                    out += [line for line in f if (stamp_of(line) or 0) >= since]
            except OSError:
                pass
        return "".join(out)

    def fn_branch(self, tag, env):
        """`/branch` typed in X: the same process goes on in a new session. On 2.1.336 it raises no session.start there,
        only the classic SessionStart (`fork`), so the module makes no choice and its kept one holds: timed from the
        key to sminos's classic SessionStart settled in X's debug file, the run saying whether a session.start or a
        choice came. The branch has no transcript until a prompt (C0's P5): one is typed, so the next round's forms
        copy a conversation."""
        name = "fn-x"
        pid, sid = self.panes[name]
        self.keys_to(name, "-l", "/branch")
        time.sleep(0.4)
        t0 = time.time()
        self.keys_to(name, "Enter")
        try:
            branch = wait_for("the branch's session", 30, lambda: (lambda s: s if s and s != sid else None)(self.session_of(pid)))
        except TimeoutError:
            return {"took": None, "note": "X's process did not move to a new session in 30 s"}
        since = lambda: "\n".join(line for line in self.debug(name).splitlines() if (stamp_of(line) or 0) >= t0)
        try:
            wait_for("the branch's classic SessionStart settled", 30, lambda: SMINOS_CLASSIC.search(since()))
        except TimeoutError:
            pass
        time.sleep(1.5)       # a session.start or a choice that came after it
        text = since()
        got = dict(self.timing(text, since=t0, end=SMINOS_CLASSIC), session=branch)
        got["note"] = "%s session.start raised, %s" % (text.count("session.start: raised") or "no",
                                                        "choice line %r" % CHOICE.search(text).group(0) if CHOICE.search(text)
                                                        else "no choice line (the process's kept choice holds)")
        self.panes[name] = (pid, branch)
        if not self.typed_row(name, branch, "FORK-NEAR-B-%s" % tag):
            got["note"] += "; the branch's typed prompt wrote no row"
        return got

    def env_of(self, pid):
        """The CLAUDE_CODE_* and CLAUDE_BG_* variables of a process's environment as it was started (`ps eww`), but
        those this check sets on every session itself: a classifying one's value, any other's name alone (None)."""
        out = subprocess.run(["ps", "eww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout
        return {k: v if k in CLASSIFYING else None for k, v in CLAUDE_VAR.findall(out) if k not in OWN_VARS}

    def kind_of(self, pid):
        """The `kind` the engine's registry record of the process names (`interactive`, `bg`)."""
        try:
            with open(os.path.join(self.cfg, "sessions", "%d.json" % pid)) as f:
                return json.load(f).get("kind")
        except (OSError, ValueError, TypeError):
            return None

    def envprobe(self):
        """A plugin of this check's own, staged once (ENVPROBE): at each session.start its module logs, in one debug
        line naming the session, what sminos's start reads through `$.env.get` and every CLAUDE_CODE_*/CLAUDE_BG_*
        variable a command it starts inherits: the process's environment as the module sees it, set after exec
        included, which `ps` does not show."""
        root = os.path.join(self.root, "envprobe")
        if not os.path.isdir(root):
            os.makedirs(os.path.join(root, ".claude-plugin"))
            os.makedirs(os.path.join(root, "hooks", "mods"))
            with open(os.path.join(root, ".claude-plugin", "plugin.json"), "w") as f:
                json.dump({"name": "envprobe", "version": "0.0.0", "description": "the live sheet check's environment probe"}, f)
            with open(os.path.join(root, "hooks", "hooks.json"), "w") as f:
                json.dump({"modules": ["./mods/register.tsx"]}, f)
            with open(os.path.join(root, "hooks", "mods", "register.tsx"), "w") as f:
                f.write(ENVPROBE)
        return root

    def reading(self, sid, text):
        """What the probe logged for `sid` in the debug text `text()` returns, with the process's environment as it was
        started (`ps eww`) and its registry record's kind."""
        def seen():
            got = {"read": {}, "inherited": {}}
            for line in text().splitlines():
                m = ENVPROBE_LINE.search(line.rstrip())
                if not m or m.group(1) != sid:
                    continue
                what, rest = m.group(2), m.group(3) or ""
                if what == "done":
                    return got
                name, _, value = rest.partition("=")
                if what == "job":
                    got["job"] = rest
                elif what == "read" or name not in OWN_VARS:
                    got[what][name] = value if name in CLASSIFYING else None
            return None
        try:
            got = wait_for("the probe's lines for %s" % sid[:8], 30, seen)
        except TimeoutError:
            got = {"note": "the probe logged nothing whole for %s" % sid[:8]}
        pid = next((p for p, s in self.presences() if s == sid), None)
        return dict(got, ps=self.env_of(pid) if pid else None, kind=self.kind_of(pid) if pid else None)

    def fn_environments(self, x, env):
        """What each kind of new session's process starts with, to tell a move's successor from a plain fork at its
        start, read by the probe plugin (envprobe) in sessions of their own: a plain start, a copy of X by
        --fork-session, a /fork, Y after ← and after `/background` (each Y the session the `continued-in` row its X's
        transcript gains), and the host's spare, reached as case_spare reaches one. Printed, with the variables whose
        values differ, and which of a fork's keys the host's job record of the session held at its session.start."""
        probe = self.envprobe()
        rows = []
        for form, name, args in (("plain start", "fn-env-start", ()),
                                 ("--fork-session", "fn-env-copy", ("--resume", x, "--fork-session"))):
            sid = self.open(name, args=args, env=env, plugins=[probe])
            rows.append((form, self.reading(sid, lambda: self.debug(name))))
            self.close(name)
        name = "fn-env-x"
        xe = self.open(name, env=env, plugins=[probe])
        if self.typed_row(name, xe, "FORK-NEAR-ENV"):
            before = set(self.jobs())
            self.keys_to(name, "-l", "/fork")
            time.sleep(0.4)
            self.keys_to(name, "Enter")
            try:
                job, state = wait_for("the fork's job", 30, lambda: next(
                    ((j, s) for j, s in self.jobs().items() if j not in before), None))
                rows.append(("/fork", self.reading(state["sessionId"], lambda: self.workers_since(0))))
                subprocess.run(["claude", "stop", job], cwd=self.work, env=dict(self.local_env(), **NO_MODEL),
                               capture_output=True, text=True, timeout=60)
            except TimeoutError:
                rows.append(("/fork", {"note": "no job in 30 s"}))
        else:
            rows.append(("/fork", {"note": "X's typed prompt wrote no row"}))
        self.close(name)
        for i, (label, typed) in enumerate(MOVES):
            rows.append(("move by %s" % label, self.fn_move(i, typed, env, probe)))
        # As case_spare reaches one: ← on an empty prompt opens the agents view, and the host starts a spare.
        name = "fn-env-spare"
        self.open(name, env=env, plugins=[probe])
        self.keys_to(name, "Left")
        try:
            spare = wait_for("a spare", 60, lambda: next(iter(self.spares()), None))
            rows.append(("the host's spare", self.reading(spare, lambda: self.workers_since(0))))
        except TimeoutError:
            rows.append(("the host's spare", {"note": "no spare in 60 s"}))
        self.close(name)
        print("  as run: the environment each kind of new session starts with: read through $.env.get at its "
              "session.start; the CLAUDE_CODE_*/CLAUDE_BG_* a command it starts inherits; `ps` (as started); its "
              "registry record's kind; which of a fork's keys its job record held at its session.start (values only of "
              "%s; every other variable by its name, present):" % ", ".join(CLASSIFYING), flush=True)
        show = lambda d: ", ".join(k if v is None else "%s=%s" % (k, v) for k, v in sorted(d.items())) or "none"
        for form, got in rows:
            print("    %-17s $.env.get: %s | inherited: %s | ps: %s | kind %s | job %s%s" % (
                form, show(got["read"]) if "read" in got else "(unread)",
                show(got["inherited"]) if "inherited" in got else "(unread)",
                show(got["ps"]) if got.get("ps") is not None else "(no process)", got.get("kind"),
                got.get("job", "(unread)"), "; %s" % got["note"] if got.get("note") else ""), flush=True)
        read = [dict(got["inherited"], job=got.get("job"), **{"$.env.get " + k: v for k, v in got["read"].items()})
                for _, got in rows if "read" in got]
        names = sorted({k for e in read for k in e})
        print("    differing between them (a classifying variable by its value, any other by its presence): %s" % [
            k for k in names if len({(k in e, e.get(k)) for e in read}) > 1], flush=True)
        # A reading never taken is missing evidence, not an observation: each form's fails here, by name.
        for form, got in rows:
            self.check("fork-near (environment, %s): the session's environment was read at its session.start" % form,
                       "read" in got, got.get("note") or "read")

    def fn_move(self, i, typed, env, probe):
        """A move of a session of its own (opened with the sheet off and the probe, a prompt typed): ← on its idle
        prompt, or `/background` typed. Y is the session the `continued-in` row X's transcript gains, read once its
        probe line comes; then Y is stopped and X's terminal closed."""
        name = "fn-env-move-%d" % i
        x = self.open(name, env=env, plugins=[probe])
        if not self.typed_row(name, x, "FORK-NEAR-MOVE"):
            self.close(name)
            return {"note": "X's typed prompt wrote no row"}
        spares = set(self.spares())
        if typed:
            self.keys_to(name, "-l", typed)
            time.sleep(0.4)
        self.keys_to(name, "Enter" if typed else "Left")
        try:
            y = wait_for("the continued-in row", 30, lambda: next(
                (r.get("continuedInSessionId") for r in self.rows(x) if r.get("type") == "continued-in"), None))
        except TimeoutError:
            self.close(name)
            return {"note": "no continued-in row in 30 s; X's pane ends %r" % self.pane_of(name).strip()[-200:]}
        got = self.reading(y, lambda: self.workers_since(0))
        got["note"] = ("%s; " % got["note"] if "note" in got else "") + "Y %s, %s" % (
            y[:8], "a spare the host had started" if y in spares else "not a spare seen before")
        self.end_move(name, y)
        return got

    @property
    def workers(self):
        """The background host's workers' debug logs (CLAUDE_CODE_DEBUG_LOGS_DIR with DEBUG_SDK=1): made a directory at
        setup, where the engine writes a file per process named by its session id (measured on 2.1.336; a path that
        does not exist it makes one file all of them append to)."""
        return os.path.join(self.root, "workers-debug")

    def worker_lines(self, needle):
        """The lines of the workers' debug logs that hold `needle`, every process's file read."""
        out = []
        for path in sorted(glob.glob(os.path.join(self.workers, "*"))):
            try:
                with open(path, errors="replace") as f:
                    out += [line.rstrip()[-240:] for line in f if needle in line]
            except OSError:
                pass
        return out

    def incarnation(self, sid):
        """The record's `.incarnation` (None where there is none)."""
        try:
            with open(os.path.join(self.smh, "sheet", sid, ".incarnation"), "rb") as f:
                return f.read()
        except OSError:
            return None

    def read_state(self, sid):
        try:
            return self.state(sid)
        except (OSError, ValueError):
            return None

    def keeper(self, x):
        """The session X's record names its keeper, once that is another."""
        k = (self.read_state(x) or {}).get("keeper")
        return k if k and k != x else None

    def prompt_to(self, sid, text):
        """A prompt delivered to `sid` through its bridge, as a desk's lane A send is."""
        try:
            LB.request(os.path.join(self.smh, "bridge", sid + ".sock"), "POST", "/command?wait=8000",
                       {"op": "deliver", "key": {"writer": "hub/live", "seq": int(time.time() * 1000)}, "text": text},
                       timeout=15)
        except OSError:
            pass

    def end_move(self, name, y):
        """X's terminal closed, and Y's worker, which no terminal holds, stopped."""
        self.close(name)
        for pid, sid in self.presences():
            if sid == y:
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass

    def daemon_of(self):
        """The engine's background host folder for this run's configuration directory, ending in `/`:
        /tmp/cc-daemon-<uid>/<the configuration directory's hash>/. Another run's engines, on the same machine at the
        same time, use configuration directories of their own, so their host folders are others."""
        return "/tmp/cc-daemon-%d/%s/" % (os.getuid(), hashlib.sha256(self.cfg.encode()).hexdigest()[:8])

    def save_failure(self):
        """On a failed check, before the cleanup removes them: every pane of the run's tmux server, whole (a live
        one as it is now, one the case closed as it was then), and each session's debug log, into a fresh directory
        outside /tmp that the cleanup leaves, with the gateway's values redacted. Whatever --keep says."""
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        where = os.path.join(os.path.expanduser("~/.local/share/sminos-live-sheet"),
                             "%s-%s" % (stamp, "+".join(self.cases or ["all"])))
        os.makedirs(where, mode=0o700)
        listed = subprocess.run(self.tmux + ["list-sessions", "-F", "#S"], capture_output=True, text=True)
        panes = dict(self.closed, **{name: self.whole_pane(name) for name in listed.stdout.split()})
        for name, text in sorted(panes.items()):
            with open(os.path.join(where, "pane-%s.txt" % name), "w") as f:
                f.write(redacted(text))
        for log in sorted(glob.glob(os.path.join(self.root, "debug-*.log"))):
            with open(log, errors="replace") as f, open(os.path.join(where, os.path.basename(log)), "w") as g:
                g.write(redacted(f.read()))
        print("  saved for the failure: %s" % where, flush=True)

    def cleanup(self):
        # What is swept is the run's own and nothing else: the base class kills the processes it started, its own tmux
        # server (its socket named for this process) and whatever names its scratch root; here, the engine's
        # background host that a move starts, which outlives the tmux server and whose spares name only its own folder
        # (daemon_of): a process is stopped only where its command names that folder, as a whole path.
        host = self.daemon_of()
        mine = re.compile(re.escape(host.rstrip("/")) + r"(?:/|\s|$)")
        if any(not ok for _, ok, _ in self.results):
            self.save_failure()
        super().cleanup()
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
        for line in out.splitlines():
            if mine.search(line):
                try:
                    os.kill(int(line.split()[0]), signal.SIGTERM)
                except (OSError, ValueError):
                    pass
        shutil.rmtree(host, ignore_errors=True)


def main():
    args = sys.argv[1:]
    cases = [args[i + 1] for i, a in enumerate(args) if a == "--case" and i + 1 < len(args)]
    unknown = [c for c in cases if c not in CASES]
    if unknown:
        sys.exit("live-sheet-check: no case %s (cases: %s)" % (", ".join(unknown), ", ".join(CASES)))
    guard = next((args[i + 1] for i, a in enumerate(args) if a == "--guard-plugin" and i + 1 < len(args)), None)
    if guard and not os.path.isfile(os.path.join(guard, ".claude-plugin", "plugin.json")):
        sys.exit("live-sheet-check: --guard-plugin takes a plugin's directory (one holding .claude-plugin/plugin.json)")
    budget = next((args[i + 1] for i, a in enumerate(args) if a == "--budget-usd" and i + 1 < len(args)),
                  os.environ.get("LIVE_SHEET_BUDGET_USD"))
    if budget is not None:
        try:
            budget = float(budget)
        except ValueError:
            budget = 0.0
        if not 0 < budget <= 1:
            sys.exit("live-sheet-check: --budget-usd (or LIVE_SHEET_BUDGET_USD) takes US$ above 0 and at most 1")
    # Before anything is made or started: the gateway must answer a message with the guarded cases' model, or they
    # are not run (a gateway refusing every message would leave each turn to fail at a cost of the session's time).
    guarded = [c for c in cases or CASES if c in SPEND_GUARDED]
    model = os.environ.get("ANTHROPIC_DEFAULT_HAIKU_MODEL", "")
    prespent = 0.0
    if guarded and all(k in os.environ for k in LB.GATEWAY_KEYS) and prices_of(model) is not None:
        prespent, why = preflight(model)
        if why is not None:
            print("live-sheet-check: %s not run: the gateway answered a preflight /v1/messages request for %s with %s" % (
                ", ".join(guarded), re.sub(r"\[[^\]]*\]$", "", model), why), file=sys.stderr)
            sys.exit(2)
    live = Sheet("--keep" in args, cases, guard, budget, prespent)
    print("live sheet check (%s):" % live.root, flush=True)
    if guarded and prespent:
        print("  preflight: the gateway answered a message with %s; it cost %s, taken from %s's budget" % (
            re.sub(r"\[[^\]]*\]$", "", model), usd(prespent), guarded[0]), flush=True)
    # A stop (^C, or SIGTERM from live-sheet-runner.sh at its line's end) fails the check, so its cleanup keeps the
    # panes; a stop during the cleanup is not taken, so the cleanup ends whole. SIGINT too is set here: a background
    # job of a script starts with it ignored.
    stops = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    for s in stops:
        signal.signal(s, signal.default_int_handler)
    try:
        live.run()
    except (Exception, KeyboardInterrupt) as e:  # noqa: BLE001 — a check that cannot go on is a failed check
        live.check("the check ran to its end", False, "%s: %s" % (type(e).__name__, e))
    finally:
        for s in stops:
            signal.signal(s, signal.SIG_IGN)
        live.cleanup()
        for s, was in stops.items():
            signal.signal(s, was)
    failed = [r for r in live.results if not r[1]]
    for name, _, detail in failed:
        print("FAIL %s: %s" % (name.split(":")[0], detail))
    for name, why in live.skipped:
        print("SKIPPED %s: %s" % (name, why))
    for name, what in live.noted:
        print("NOTED %s: %s" % (name, what))
    print("live-sheet-check: %d passed%s%s" % (len(live.results) - len(failed), ", %d failed" % len(failed) if failed else "",
                                             ", %d skipped" % len(live.skipped) if live.skipped else ""))
    for line in live.not_run:
        print("live-sheet-check: " + line, file=sys.stderr)
    sys.exit(2 if live.not_run else 1 if failed else 0)


if __name__ == "__main__":
    main()
