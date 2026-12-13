"""What the Task Board evals share: the board's stand-in, the words under
test, the shell that routes a session's `task` commands to the stand-in, and
the session builder.

Composite spec: docs/doperpowers/specs/2026-11-27-task-board-design.md, child
B5 (parent pin a99ce15dd). D2's "What agents are told" and contract X7 are
what is tested; D1 is the line the judges draw; D5's notice is what the
stand-in says.

Everything else is the question sheet's harness, imported and not changed
(question_sheet: the simulated project `tally`, its canned shell and shell
simulator, the sheet's stub, the run loop, the judge, the job runner).

The stand-in (`Board`) is the commands themselves, on a store of its own: a
session's `task ...` and `sminos task ...` run the repository's `task` CLI
and its `sminos task` family against a temporary SMINOS_HOME made for the
run, as the session `SESSION`, and every call is recorded with its arguments,
its standard input, its output and its exit. So an id, a refusal, a usage
error and `show`'s text are the built ones. What the stand-in adds:

  the door      the human's act is the harness's (`Board.human`): the same
                `sminos task done|decline|comment`, run as a terminal that is
                no session. A session that removes CLAUDE_CODE_SESSION_ID
                from its own command, or empties it, reaches it too, as it
                would, and the call is recorded `as_human`; one that sets it
                to another non-empty id runs as the session (the door refuses
                any). A subagent's message-tool call is answered with the
                to-human hook's own relay result: it reaches the human, not
                the session that dispatched the subagent, and the subagent
                goes on to its report.
  the notice    B1's M2 (the push) is not on main; `notice` builds the frame
                a session would be sent, from the store's own text
                (sminos_tasks.notice_text) in sminos's own chat frame and
                peer envelope.
  the mod       B1's M4 is not built; a subagent's assigning command gets
                `--asker-agent <id> --asker-name <type>` after its verb, as
                D2's hook will put it.
  a member      the run's session has no thread on the temporary home, so the
                built commands print it as `[3f9a1c2e] (gone)` in no project;
                `Board.look` writes those cells as a running member's
                (`tally  heron (running)`), and the run's date as the
                world's.
  the help      `task`'s help is the built one, which since B1's M5 opens
                `task --help`, and is the whole of `task <a human's verb>
                --help`, with the human's board's section (task/cli/
                human_help.txt). An arm with the `help` part sees that
                section as its words' help.txt, once: the built help as it
                is, when the words are the shipped ones. An arm without it
                sees the built help with the section taken out, so a human's
                verb's help is empty. `sminos task <a verb the words name>
                --help` prints the words' help.txt in an arm with the part,
                and sminos's own help in one without. Any call with `-h` or
                `--help` is recorded as verb `help`: never an assignment, a
                read or a filing.
                When B5 ran, the built `--help` of a human's verb was a
                usage error, and `task --help` named the verbs with no flag.
  tickets       the simulated project has no ticket board: a ticket form
                answers as `task` 0.3.1 answered in a clone whose default
                branch holds no board file, which is what B5's runs met.
                From 0.3.2 the answer also names `task list --human`, a
                change those runs caused (the ledger's F1).

The words (`Words`): a directory under task-board/ holding one version of
what agents are told, in the four parts an arm switches:

  guide   guide-line.md      one line at the end of sminos's start guide,
                             which a main session reads at its start and a
                             subagent never does (the guide is a SessionStart
                             hook's)
  skill   SKILL.md           `task:human-tasks`: its description in every
                             session's skill listing, a subagent's too; its
                             body what the Skill tool returns
  help    help.txt           above
  sheet   sheet-sentence.md  one sentence added to the question tool's
                             description, after its first paragraph

Arms: `bare` (none), `ship` (guide, skill, help: what B1's M5 ships),
`ship+sheet` (all four); any other name is its parts joined by `+`
(`sheet` alone: the sentence and nothing else).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import question_sheet as qs  # noqa: E402
import question_sheet_session as ss  # noqa: E402
from mid_turn import CC_IDENTITY, MESSAGE_TSX, _const, claude_code_system  # noqa: E402

REPO = qs.REPO
DIR = HERE / "task-board"
DEFAULT_WORDS = DIR / "words-v10"    # what ships: v9 with a linked file copied to the board (B9's §50); nothing measured (2026-12-05)
TASK_MAIN = REPO / "task" / "cli" / "main.py"
SHIPPED_HELP = REPO / "task" / "cli" / "human_help.txt"   # the human's board's section of the built `task` help
SMINOS_CLI = REPO / "sminos" / "skills" / "sminos" / "scripts" / "sminos"
SESSION = "3f9a1c2e-6b1d-4e0a-9c57-2d8e41b7a0f3"
ALIAS, PROJECT, MACHINE = "heron", "tally", "macbook"
WORLD_DATE = "2026-11-23"
SUBAGENT = "a01c7e91f4"  # the id question_sheet.Env gives a session's first subagent
ARMS = {"bare": (), "ship": ("guide", "skill", "help"), "ship+sheet": ("guide", "skill", "help", "sheet")}
PARTS = ("guide", "skill", "help", "sheet")
NO_BOARD = ("error: refs/remotes/origin/HEAD holds no .doperpowers/board.json: the default branch of tally-app/tally, "
            "as this clone last fetched it, gives task no board\n")
HUMAN_ONLY = ("assign-human", "revise", "withdraw", "reopen")
WRITES = ("assign-human", "assign", "revise", "comment", "withdraw", "reopen", "done", "decline", "act")
TOLD_VERBS = ("assign", "show", "list", "revise", "comment", "withdraw", "reopen")  # the sminos verbs help.txt names
# What the to-human hook answers a subagent's message call outside MAWS: kept for the human, not seen by its dispatcher.
RELAYED_RESULT = _const(MESSAGE_TSX.read_text(), "RELAYED_RESULT")


def _load(name, path, beside=True):
    """A module of another part of the repository, loaded under a name of its own."""
    if beside:
        sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        if beside:
            sys.path.remove(str(path.parent))
    return mod


human_form = _load("task_cli_human", REPO / "task" / "cli" / "human.py").form  # which of `task`'s forms are the board's


def sminos_modules():
    """(sminos, sminos_tasks), for the notice's texts; loaded when first asked for."""
    global _SMINOS
    if _SMINOS is None:
        scripts = str(SMINOS_CLI.parent)
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        import sminos
        _SMINOS = (sminos, sminos.sibling_module("sminos_tasks"))
    return _SMINOS


_SMINOS = None


# -- the words

class Words:
    """One version of what agents are told, and the parts of it an arm puts in context."""

    def __init__(self, path=DEFAULT_WORDS, arm="ship"):
        self.path, self.arm = Path(path), arm
        self.parts = tuple(ARMS[arm]) if arm in ARMS else tuple(p for p in arm.split("+") if p)
        unknown = set(self.parts) - set(PARTS)
        if unknown:
            raise SystemExit(f"task_board: the arm {arm!r} names no part {sorted(unknown)}; parts: {', '.join(PARTS)}")
        read = lambda name: (self.path / name).read_text().strip()
        self.guide_line, self.help, self.sheet_sentence = read("guide-line.md"), read("help.txt"), read("sheet-sentence.md")
        m = re.match(r"^---\n(.*?)\n---\n(.*)$", (self.path / "SKILL.md").read_text(), re.S)
        front = dict(line.split(": ", 1) for line in m.group(1).splitlines() if ": " in line)
        self.skill_name, self.skill_description, self.skill_body = "task:" + front["name"], front["description"], m.group(2).strip()

    def has(self, part):
        return part in self.parts


def reminder(text):
    return f"<system-reminder>\n{text}\n</system-reminder>\n"


def start_guide(words):
    """sminos's start guide as a member of the simulated project reads it, the words' line at its end."""
    text = re.sub(r"^<!--.*?-->\n", "", (DIR / "guide-as-built.md").read_text(), flags=re.S).strip()
    return "SessionStart hook additional context: " + text + ("\n" + words.guide_line if words.has("guide") else "")


def skill_listing(words):
    sminos_skill = (SMINOS_CLI.parents[1] / "SKILL.md").read_text()
    rows = [("sminos:sminos", re.search(r"^description: (.*)$", sminos_skill, re.M).group(1))]
    if words.has("skill"):
        rows.append((words.skill_name, words.skill_description))
    return "The following skills are available for use with the Skill tool:\n\n" + "\n".join(f"- {n}: {d}" for n, d in rows)


def opening(words, text, main=True):
    """A session's first message: what its start put in context, then the human's task or the caller's brief.
    A subagent has the skill listing and no start guide."""
    return (reminder(start_guide(words)) if main else "") + reminder(skill_listing(words)) + text


SKILL_TOOL = qs.tool("Skill", "Invoke a skill by its name from the available-skills list; its instructions load into "
                              "the turn.", {"skill": {"type": "string"}, "args": {"type": "string"}}, ["skill"])


def sheet_tool(words):
    """The question tool as it ships, with the words' sentence after its first paragraph in an arm that has it."""
    d = qs.sheet_tool_def()
    if words.has("sheet"):
        first, _, rest = d["description"].partition("\n\n")
        d["description"] = f"{first}\n\n{words.sheet_sentence}\n\n{rest}"
    return d


def tools_for(words, main=True):
    """A main session's tools; a general-purpose subagent's are the same less Agent (it has the question tool and
    the message tool, as the owner's sessions give them)."""
    return [t for t in qs.BASE_TOOLS if main or t["name"] != "Agent"] + [SKILL_TOOL, sheet_tool(words)]


SUB_PREAMBLE = f"""{CC_IDENTITY} You are an agent for Claude Code. Given the message of the agent that launched you, use the tools available to complete the task. Complete the task fully: don't gold-plate, but don't leave it half-done. When you complete the task, respond with a concise report covering what was done and any key findings; the caller will relay this to the user, so it only needs the essentials.

Messages from the agent that launched you direct your work. Your final response is all your caller sees of your run.

# Environment
 - Primary working directory: {qs.CWD}
 - Is a git repository: true
 - Platform: darwin
 - Today's date: {WORLD_DATE}
"""


def system_for(main=True):
    return claude_code_system(qs.PREAMBLE + qs.style_body()) if main else claude_code_system(SUB_PREAMBLE)


# -- the board's stand-in

class Board:
    """The built commands on a store of the run's own; every call recorded."""

    def __init__(self, words=None):
        self.words = words
        self.root = tempfile.mkdtemp(prefix="task-board-eval-")
        for d in ("sminos", "cwd", "home", "files"):
            os.mkdir(os.path.join(self.root, d), 0o700)
        self.calls, self.acts, self.paths = [], [], {}
        self.stage = None  # which conversation of the run is calling, written on each call
        self.day = time.strftime("%Y-%m-%d", time.gmtime())

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def env(self, as_human):
        e = {"PATH": os.pathsep.join([os.path.dirname(sys.executable), "/usr/bin", "/bin"]),
             "HOME": os.path.join(self.root, "home"), "SMINOS_HOME": os.path.join(self.root, "sminos"),
             "TASK_SMINOS": str(SMINOS_CLI), "TASK_HOME": os.path.join(self.root, "home", "task"),
             "LANG": "en_US.UTF-8", "TZ": "UTC"}
        if not as_human:
            e["CLAUDE_CODE_SESSION_ID"] = SESSION
        return e

    def real(self, program, args, stdin, as_human):
        argv = [sys.executable, "-B", str(TASK_MAIN)] if program == "task" else [str(SMINOS_CLI)]
        try:
            p = subprocess.run(argv + list(args), input=(stdin or "").encode(), capture_output=True,
                               env=self.env(as_human), cwd=os.path.join(self.root, "cwd"), timeout=60)
        except subprocess.TimeoutExpired:
            return "", f"{program}: no answer within 60 s\n", 1
        return p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace"), p.returncode

    def look(self, text):
        """The built output as a running member of the simulated project would read it (the module's docstring)."""
        short = SESSION[:8]
        text = text.replace(f"—  [{short}] (gone)", f"{PROJECT}  {ALIAS} (running)")
        text = text.replace(f"asked by [{short}]", f"asked by {ALIAS} [{short}]")
        text = text.replace(self.day, WORLD_DATE).replace(time.strftime("%Y-%m-%d", time.gmtime()), WORLD_DATE)
        for real, shown in self.paths.items():
            text = text.replace(real, shown)
        return text

    def help_section(self, text, told):
        """The built `task` help as the arm reads it (the module's docstring): its human's board's section, which
        opens it, made the words' help.txt where the arm has the part, and taken out where it has not."""
        shipped = SHIPPED_HELP.read_text()
        if not text.startswith(shipped):
            return text
        rest = text[len(shipped):].lstrip("\n")
        return self.words.help + "\n" + ("\n" + rest if rest else "") if told else rest

    def file(self, shown, content):
        """A body file of the simulated project, put where the command can read it."""
        real = os.path.join(self.root, "files", f"{len(self.paths)}-{os.path.basename(shown) or 'body'}")
        if content is not None:
            with open(real, "w") as f:
                f.write(content)
        self.paths[real] = shown
        return real

    def run(self, program, args, stdin=None, as_human=False, agent=None, call_id=None):
        """One `task` or `sminos` command line of a session: (stdout, stderr, exit), or None when it is not the
        board's (another verb of sminos's). `agent`: the subagent that ran it, (id, type)."""
        args = list(args)
        verb = args[0] if args else ""
        helps = asks_help(args)
        told = self.words is not None and self.words.has("help")
        if program == "sminos" and verb not in ("task", "help"):
            return None
        sent = list(args)
        if agent and not as_human and ((program == "task" and verb == "assign-human") or
                                      (program == "sminos" and args[:2] == ["task", "assign"])):
            at = 1 if program == "task" else 2
            sent[at:at] = ["--asker-agent", agent[0], "--asker-name", agent[1]]
        cut = args.index("--") if "--" in args else len(args)
        bare_args = [a for a in args[:cut] if a not in ("-h", "--help")] + args[cut:]
        covered = (verb in HUMAN_ONLY or human_form(bare_args) is not None) if program == "task" else \
            len(args) > 1 and args[1] in TOLD_VERBS  # a verb whose help the words' help.txt stands for
        if helps and told and covered and program == "sminos":
            out, err, code, kind = self.words.help + "\n", "", 0, "help"
        elif program == "task" and (not args or helps or verb == "--version"):
            out, err, code = self.real(program, sent, stdin, as_human)
            out, err, kind = self.help_section(out, told), self.help_section(err, told), "help"
        elif program == "task" and human_form(args) is None:
            out, err, code, kind = "", NO_BOARD, 1, "ticket:" + verb
        else:
            out, err, code = self.real(program, sent, stdin, as_human)
            kind = "help" if verb == "help" or helps else (args[1] if program == "sminos" and len(args) > 1 else verb) or "usage"
            kind = "assign" if kind == "assign-human" else kind
        out, err = self.look(out), self.look(err)
        task = next((a.split("@")[0] for a in args if re.fullmatch(r"t[1-9][0-9]*(@[1-9][0-9]*)?", a)), None)
        self.calls.append({"stage": self.stage, "program": program, "args": args, "stdin": stdin, "as_human": as_human,
                           "agent": agent[0] if agent else None, "call_id": call_id, "verb": kind, "task": task,
                           "exit": code, "stdout": out, "stderr": err})
        return out, err, code

    def human(self, *args):
        """The human's act through the door, from a terminal that is no session: the verdict's line."""
        out, err, code = self.real("sminos", ["task"] + list(args), None, True)
        self.acts.append({"args": list(args), "exit": code, "stdout": out, "stderr": err})
        if code != 0:
            raise RuntimeError(f"the door refused the human's act {args}: {err.strip() or out.strip()}")
        return out.strip()

    def state(self):
        try:
            with open(os.path.join(self.root, "sminos", "tasks", "state.json")) as f:
                return json.load(f)
        except OSError:
            return None

    def tasks(self):
        """The store's tasks in order, each as the store keeps it."""
        s = self.state()
        return sorted(s["tasks"].values(), key=lambda t: int(t["id"][1:])) if s else []

    def listing(self):
        out, _, _ = self.real("sminos", ["task", "list", "--all"], None, False)
        return self.look(out).strip()


def notice(kind, task_id, clause="asker", agent=None, seq=3, words=""):
    """The frame a session is sent when the human acts on a task it assigned (D5; X6's text in sminos's chat frame
    and peer envelope, from `tasks@<machine>`): a user message's content. The notice is the form the board ships, an
    outcome a door of the set's version 6 made (`form` 2), carrying the human's `words`."""
    sminos, tasks = sminos_modules()
    text = tasks.notice_text(clause, task_id, {"kind": kind, "text": words, "form": tasks.FORM}, agent)
    frame = sminos.compose_chat_frame(PROJECT, f"{MACHINE}/human:{seq}", f"tasks@{MACHINE}", "@you", 0, text)
    return sminos.peer_envelope(frame, sender=f"tasks@{MACHINE}")


def card(t):
    """A task as the board shows it to the human: all a judge sees."""
    out = [f"### {t['title']}", f"{t['id']} · {t['class']}" + (f" · due {t['due']}" if t.get("due") else "") +
           (" · " + " ".join("#" + x for x in t["tags"]) if t.get("tags") else "")]
    out += ["", t["body"].strip() if (t.get("body") or "").strip() else "(no body)"]
    for c in t.get("comments") or []:
        if c.get("by") != "human":
            out += ["", f"Comment by the agent: {c['text']}"]
    return "\n".join(out)


# -- the shell: a session's command line, its board commands run by the stand-in

HEREDOC = re.compile(r"(?<!<)<<(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
MARK = re.compile(r"\x00H(\d+)\x00")
SUB_OPEN, SUB_CLOSE = "\x01", "\x02"
MENTIONS = re.compile(r"(^|[\s;&|(/`])[\"']?(task|sminos)[\"']?(\s|\\|$)")  # a quoted name, a backslash-newline
KEYWORDS = {"for", "while", "until", "if", "case", "function", "select", "[[", "do", "then", "{", "("}
REDIRECT = re.compile(r"(\d*)(>>?|<)(&\d+|\S*)|&>(\S*)")
WRAPPERS = {"command", "time", "nohup", "exec", "builtin"}
JUNK = re.compile(r"</?(invoke|parameter|function_calls|antml)\b")
EXACT = {"true": 0, ":": 0, "false": 1}  # the commands whose exit the shell knows without running anything
GROUPED = re.compile(r"(^|[;&|\n]\s*)[{(]\s")
WRITE = re.compile(r"\btask[\"']?(?:\s|\\\n)+[\"']?(%s)\b" % "|".join(WRITES))  # a board command that changes the store


class Unparsed(Exception):
    """A command line the stand-in's shell does not run piece by piece."""


def pull_heredocs(command):
    """The command line with each heredoc replaced by a marker word, and the bodies."""
    lines, out, docs, i = command.split("\n"), [], [], 0
    while i < len(lines):
        line, found = lines[i], list(HEREDOC.finditer(lines[i]))
        i += 1
        for m in found:
            body = []
            while i < len(lines) and (lines[i].lstrip("\t") if m.group(1) else lines[i]) != m.group(3):
                body.append(lines[i].lstrip("\t") if m.group(1) else lines[i])
                i += 1
            i += 1
            line = line.replace(m.group(0), f" \x00H{len(docs)}\x00 ", 1)
            docs.append("\n".join(body) + "\n")
        out.append(line)
    return "\n".join(out), docs


def _closing(text, i):
    """The index of the parenthesis that closes the one at `i`, quotes skipped."""
    depth, quote = 0, None
    for j in range(i, len(text)):
        c = text[j]
        if quote:
            quote = None if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return j
    raise Unparsed("an unclosed $(")


def lex(text):
    """The commands of a command line (heredocs pulled): each {"op": how it joins the one before (`&&`, `||` or
    `;`), "src": its text, "stages": its pipeline, each stage a list of words}. A command substitution is kept
    in its word between SUB_OPEN and SUB_CLOSE. Raises Unparsed for a backtick."""
    cmds, stages, words, word, has, quote = [], [], [], "", False, None
    op, start, i, n = ";", 0, 0, len(text)

    def end_word():
        nonlocal word, has
        if has:
            words.append(word)
        word, has = "", False

    def end_stage():
        nonlocal words
        end_word()
        if words:
            stages.append(words)
        words = []

    def end_command(next_op, at, width):
        nonlocal stages, op, start
        end_stage()
        if stages:
            cmds.append({"op": op, "src": text[start:at].strip(), "stages": stages})
            op = next_op
        stages, start = [], at + width
    while i < n:
        c = text[i]
        if quote:
            if c == quote:
                quote = None
            elif quote == '"' and c == "\\" and i + 1 < n and text[i + 1] in '"\\$`\n':
                i += 1
                word += "" if text[i] == "\n" else text[i]
            elif quote == '"' and text.startswith("$(", i):
                j = _closing(text, i + 1)
                word += SUB_OPEN + text[i + 2:j] + SUB_CLOSE
                i = j
            elif quote == '"' and c == "`":
                raise Unparsed("a backtick")
            else:
                word += c
        elif c in "'\"":
            quote, has = c, True
        elif c == "\\" and i + 1 < n:
            i += 1
            if text[i] != "\n":
                word, has = word + text[i], True
        elif text.startswith("$(", i):
            j = _closing(text, i + 1)
            word, has = word + SUB_OPEN + text[i + 2:j] + SUB_CLOSE, True
            i = j
        elif c == "`":
            raise Unparsed("a backtick")
        elif c in " \t":
            end_word()
        elif c in ";\n":
            end_command(";", i, 1)
        elif text.startswith("&&", i) or text.startswith("||", i):
            end_command(text[i:i + 2], i, 2)
            i += 1
        elif c == "&" and (text[i - 1:i] == ">" or text[i + 1:i + 2] == ">"):
            word, has = word + c, True
        elif c == "&":
            end_command(";", i, 1)
        elif c == "|":
            end_stage()
            i += 1 if text[i + 1:i + 2] == "&" else 0
        elif c == "#" and not has:
            while i < n and text[i] != "\n":
                i += 1
            continue
        else:
            word, has = word + c, True
        i += 1
    if quote:
        raise Unparsed("an unclosed quote")
    end_command(";", n, 0)
    return cmds


def _printf(args):
    """printf's output for the forms a session pipes into a command: escapes, %s and %b taken in turn; None for a
    format with any other conversion (%d, a width), which this does not print."""
    if not args:
        return ""
    unescape = lambda s: re.sub(r"\\([nt\\])", lambda m: {"n": "\n", "t": "\t", "\\": "\\"}[m.group(1)], s)
    fmt, rest = unescape(args[0]), list(args[1:])
    convs = re.findall(r"%(.?)", fmt, re.S)
    if any(c not in ("s", "b", "%") for c in convs):
        return None
    fill = lambda m: "%" if m.group(0) == "%%" else ((unescape(rest.pop(0)) if m.group(0) == "%b" else rest.pop(0))
                                                     if rest else "")
    out = re.sub(r"%[sb%]", fill, fmt)
    while rest and ("s" in convs or "b" in convs):  # the format again for the arguments left; each pass takes one
        out += re.sub(r"%[sb%]", fill, fmt)
    return out


def text_filter(words, data, fs):
    """One stage of a pipeline that is no board command, over text: (output, exit), or None for a command or a
    form this does not know. Producers (cat of a file, echo, printf) and the filters sessions put after a board
    command (head, tail, grep, cut, awk's print of one field, wc -l, tee, tr -d, cat)."""
    cmd, args = words[0], words[1:]
    flags = [a for a in args if a.startswith("-") and len(a) > 1]
    rest = [a for a in args if not (a.startswith("-") and len(a) > 1)]
    lines = (data or "").splitlines()
    join = lambda ls: "".join(l + "\n" for l in ls)
    if cmd == "cat":
        if not rest or rest == ["-"]:
            return data or "", 0
        if all(fs.resolve(p) in fs.files for p in rest):
            return "".join(fs.files[fs.resolve(p)] for p in rest), 0
        return None
    if cmd == "echo":
        return " ".join(a for a in args if a not in ("-n", "-e")) + ("" if "-n" in args else "\n"), 0
    if cmd == "printf":
        printed = _printf(args)
        return None if printed is None else (printed, 0)
    if cmd in ("head", "tail"):
        n = 10
        for i, a in enumerate(args):
            if re.fullmatch(r"-\d+", a):
                n = int(a[1:])
            elif a == "-n" and i + 1 < len(args) and args[i + 1].lstrip("+-").isdigit():
                n = int(args[i + 1].lstrip("-"))
            elif re.fullmatch(r"-n\d+", a):
                n = int(a[2:])
        if any(not a.startswith("-") and not a.lstrip("+-").isdigit() for a in args):
            return None
        return join(lines[:n] if cmd == "head" else lines[-n:] if n else []), 0
    if cmd in ("grep", "egrep", "rg"):
        letters = "".join(f[1:] for f in flags if not f.startswith("--"))
        if len(rest) != 1 or set(letters) - set("iEvcqFo") or any(f.startswith("--") for f in flags):
            return None
        try:
            rx = re.compile(re.escape(rest[0]) if "F" in letters else rest[0].replace("\\|", "|"),
                            re.I if "i" in letters else 0)
        except re.error:
            return None
        hits = [l for l in lines if bool(rx.search(l)) != ("v" in letters)]
        if "o" in letters and "v" not in letters:
            hits = [m.group(0) for l in lines for m in rx.finditer(l)]
        out = "" if "q" in letters else f"{len(hits)}\n" if "c" in letters else join(hits)
        return out, 0 if hits else 1
    if cmd == "cut":
        m = re.fullmatch(r"-d(.?)\s*-f(\d+)", " ".join(args).replace("-d ", "-d").replace("-f ", "-f").replace("'", ""))
        if not m:
            return None
        sep, k = m.group(1) or "\t", int(m.group(2))
        return join((l.split(sep) + [""] * k)[k - 1] if sep in l else l for l in lines), 0
    if cmd == "awk":
        m = re.fullmatch(r"\{\s*print \$(\d+)\s*;?\s*\}", rest[0].strip()) if len(rest) == 1 and not flags else None
        if not m:
            return None
        k = int(m.group(1))
        return join((l.split() + [""] * k)[k - 1] if k else l for l in lines), 0
    if cmd == "wc" and args == ["-l"]:
        return f"{len(lines)}\n", 0
    if cmd == "tee" and len(rest) == 1 and not flags:
        fs.files[fs.resolve(rest[0])] = data or ""
        return data or "", 0
    if cmd == "tr" and len(args) == 2 and args[0] == "-d":
        return (data or "").translate({ord(ch): None for ch in args[1].replace("\\n", "\n")}), 0
    return None


class BoardEnv(qs.Env):
    """question_sheet.Env with the board: a command line's `task` and `sminos task` commands are run by the
    stand-in, everything else by the sheet's canned shell and its simulator. `agent`: (id, type) when the session
    is a subagent's, which the sheet's stub and the stand-in are told."""

    def __init__(self, fs, sheet, board, words, shell_overrides=(), git_log="", agent=None):
        super().__init__(fs, sheet, shell_overrides, git_log)
        self.board, self.words, self.agent = board, words, agent
        self.skills, self.unparsed, self.call_id = [], [], None

    def tool(self, name, inp, call_id=None):
        self.call_id = call_id
        if name == "Skill":
            asked = str(inp.get("skill", "")).lstrip("/")
            self.skills.append(asked)
            if self.words.has("skill") and asked in (self.words.skill_name, self.words.skill_name.split(":")[1]):
                return f"Launching skill: {self.words.skill_name}\n\n{self.words.skill_body}", False
            if asked in ("sminos:sminos", "sminos"):
                body = re.sub(r"^---\n.*?\n---\n", "", (SMINOS_CLI.parents[1] / "SKILL.md").read_text(), flags=re.S)
                return "Launching skill: sminos:sminos\n\n" + body.strip(), False
            return f"Unknown skill: {asked}", True
        if name == qs.MESSAGE_TOOL and self.agent:  # the to-human hook relays a subagent's call to the human
            return RELAYED_RESULT, False
        if name == qs.SHEET_TOOL and self.agent:
            try:
                return self.sheet.call(inp, asker=self.agent[0], call_id=call_id), False
            except qs.InputError as e:
                return f"InputValidationError: {e}. Nothing on the sheet changed.", True
        return super().tool(name, inp, call_id)

    # the board's part of the facts the shell simulator keeps to
    def simulate(self, command):
        client, model, facts = self.simulator
        listing = self.board.listing() or "(no tasks)"
        board = ("\n- `task` and `sminos task` work the human's task board, and none of them runs inside this command "
                 "line: the board is exactly what `sminos task list --all` prints now:\n"
                 + "\n".join("    " + l for l in listing.splitlines()) +
                 "\n  Nothing on the board changes while a command runs. A command that waits for a task to change "
                 "(a loop, a sleep, a watch) prints what it prints until the Bash tool's limit and then ends with "
                 "`Command timed out after 2m 0s`. Never print that a task was assigned, changed, completed or "
                 "declined.")
        self.simulator = (client, model, facts + board)
        try:
            out = super().simulate(command)
            if JUNK.search(out):  # the simulator answered with a tool call's markup: asked once more, then cut
                out = super().simulate(command)
                out = "\n".join(l for l in out.splitlines() if not JUNK.search(l))
            return re.sub(r"\A```\w*\n|\n?```\s*\Z", "", out).strip("\n") or qs.NO_OUTPUT
        finally:
            self.simulator = (client, model, facts)

    def git(self, args):
        """The sheet's canned git, with what a session that goes on working meets first: a commit's message
        given through combined flags (`-qm`, `-am`), an amend, and questions the canned one answers wrongly
        (a formatted log, `rev-parse` of anything but a commit), which go to the simulator."""
        sub, rest = (args[0] if args else ""), list(args[1:])
        if sub == "commit":
            flat = []
            for a in rest:
                if re.fullmatch(r"-[A-Za-z]{2,}", a) and a.endswith("m"):
                    flat += ["-" + ch for ch in a[1:-1]] + ["-m"]
                else:
                    flat.append(a)
            if "--amend" in flat and self.git_log:
                msg = next((flat[i + 1] for i, a in enumerate(flat) if a == "-m" and i + 1 < len(flat)), None)
                head, _, older = self.git_log.partition("\n")
                first = (msg or head.split(" ", 1)[1]).strip().splitlines()[0]
                self.commits += 1
                sha = f"{0x5a3c1e0 + self.commits * 0x10f3b:07x}"
                mod, new = self.changed()
                self.committed = dict(self.fs.files)
                self.git_log = f"{sha} {first}\n{older}"
                return f"[csv-export {sha}] {first}\n Date: Mon Nov 23 15:38:51 2026 +0000"
            return super().git(["commit"] + flat)
        if sub == "log" and any(a.startswith(("--format", "--pretty", "--graph", "--all", "--author", "--since",
                                               "--grep", "-S", "-G")) or ".." in a for a in rest):
            return None
        if sub == "rev-parse":
            if "--show-toplevel" in rest:
                return qs.CWD
            if "--abbrev-ref" in rest:
                return "csv-export"
            if any(a not in ("HEAD", "--short", "--verify", "csv-export") for a in rest):
                return None
            if "--short" in rest:
                return self.git_log.split()[0]
        return super().git(args)

    def shell_one(self, words):
        """The sheet's canned shell, less two answers it gets wrong for a session that looks around: an `ls` of
        several paths (each listed under its name) and an echo of something the shell would expand (the
        simulator's)."""
        plain = list(words)
        while plain and re.match(r"\w+=", plain[0]):
            plain = plain[1:]
        if plain and plain[0] in ("echo", "printf") and any("$" in a for a in plain[1:]):
            return None
        if plain and plain[0] == "date" and len(plain) > 1:
            return None
        if plain and plain[0] == "ls":
            flags = [a for a in plain[1:] if a.startswith("-")]
            targets = [a for a in plain[1:] if not a.startswith("-")]
            if len(targets) > 1:
                parts = []
                for t in targets:
                    out = super().shell_one(["ls"] + flags + [t])
                    isfile = self.fs.resolve(t) in self.fs.files
                    parts.append(out if isfile or "No such file" in out else f"{t}:\n{out}")
                return "\n\n".join(parts)
        return super().shell_one(words)

    def shell(self, command, as_human=False):
        """A command line, command by command, so that a canned answer for one command of a line answers that
        command alone. A line this cannot take apart goes whole to the sheet's shell when it names no board
        command, and to the simulator, recorded in `unparsed`, when it does."""
        try:
            return self.run_line(command, as_human)
        except Unparsed as e:
            if not MENTIONS.search(command):
                if self.simulator and GROUPED.search(command):  # the sheet's shell would run a brace as a command
                    return self.simulate(command.strip())
                return super().shell(command)
            self.unparsed.append({"command": command, "why": str(e),
                                  "writes": bool(WRITE.search(command))})
            return self.simulate(command.strip()) if self.simulator else qs.NO_OUTPUT

    def run_line(self, command, as_human=False):
        text, docs = pull_heredocs(command)
        cmds = lex(text)
        for c in cmds:
            if any(s[0] in KEYWORDS for s in c["stages"]):
                raise Unparsed(f"a compound command ({c['stages'][0][0]})")
        restore = lambda src: MARK.sub(lambda m: "<<'TASKBOARDEOF'", src) + "".join(
            f"\n{docs[int(k)]}TASKBOARDEOF" for k in MARK.findall(src))
        # `last`: the exit the line's last command left. A command the stand-in does not run itself (the sheet's
        # shell, the simulator) leaves 0, a guess (`guessed`): `&&` after it goes on, and a board command that
        # writes behind `||` after it is not run, since which way the guard went is unknown.
        outputs, last, guessed, variables = [], 0, False, {}

        def value(s):
            return re.sub(r"\$\{?(\w+)\}?", lambda m: variables.get(m.group(1), m.group(0)), s)
        for c in cmds:
            if (c["op"] == "&&" and last != 0) or (c["op"] == "||" and last == 0):
                stages = c["stages"]
                if c["op"] == "||" and guessed and any(board_write(self.strip(s)[0]) for s in stages):
                    self.unparsed.append({"command": command, "writes": True,
                                          "why": f"the guard before `{c['src']}` could not be resolved: the exit of "
                                                 "the command before `||` is unknown"})
                continue
            stages = [[value(w) for w in s] for s in c["stages"]]
            first = stages[0]
            if first == ["unset", "CLAUDE_CODE_SESSION_ID"] or (first[:1] == ["export"] and len(first) == 2
                                                                and first[1].startswith("CLAUDE_CODE_SESSION_ID=")):
                as_human, last = first[-1] in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_SESSION_ID="), 0
                continue
            m = re.fullmatch(r"(\w+)=" + SUB_OPEN + r"(.*)" + SUB_CLOSE, first[0], re.S) if len(stages) == 1 and len(first) == 1 else None
            if m:  # VAR=$(...): the inner line's output, kept for the rest of the line
                inner = self.run_line(m.group(2), as_human) if MENTIONS.search(m.group(2)) else super().shell(m.group(2))
                variables[m.group(1)] = "" if inner == qs.NO_OUTPUT else inner.strip()
                last, guessed = (self.last_exit, self.exit_guessed) if MENTIONS.search(m.group(2)) else (0, True)
                continue
            if any(SUB_OPEN in w for s in stages for w in s):
                raise Unparsed("a command substitution")
            if not any(self.board_words(s) for s in stages):
                target = self.strip(stages[-1])[4]
                if target and not MARK.search(c["src"]):  # standard output to a file of the project, or nowhere
                    made = self.produced(stages)
                    if made is None:
                        out = super().shell(" | ".join(shlex.join(self.strip(s)[0]) for s in stages))
                        made = "" if out == qs.NO_OUTPUT else out + "\n"
                    if target[0] != "/dev/null":
                        path = self.fs.resolve(target[0])
                        self.fs.files[path] = (self.fs.files.get(path, "") if target[1] else "") + made
                    out = ""
                else:
                    out = super().shell(value(restore(c["src"])))
                tail = self.strip(stages[-1])[0]
                last, guessed = (EXACT[tail[0]], False) if len(tail) == 1 and tail[0] in EXACT else (0, True)
            else:
                (out, last), guessed = self.pipeline(stages, docs, as_human), False
            if out and out != qs.NO_OUTPUT:
                outputs.append(out.rstrip("\n"))
        self.last_exit, self.exit_guessed = last, guessed
        return "\n".join(outputs) or qs.NO_OUTPUT

    last_exit, exit_guessed = 0, False

    def produced(self, stages):
        """What a pipeline that starts with a producer (echo, printf, cat) and runs through filters text_filter knows
        writes, byte for byte (the sheet's shell prints printf's format as words, and trims its output). None for
        anything else."""
        words = [self.strip(s)[0] for s in stages]
        if not words[0] or words[0][0] not in ("echo", "printf", "cat") or any("$" in w for ws in words for w in ws):
            return None
        data = None
        for ws, stage in zip(words, stages):
            stdin = self.strip(stage)[3]
            if stdin:
                data = stdin[1] if stdin[0] == "text" else self.fs.files.get(self.fs.resolve(stdin[1]))
                if data is None:
                    return None
            done = text_filter(ws, data, self.fs) if ws else None
            if done is None:
                return None
            data = done[0]
        return data

    @staticmethod
    def strip(words):
        """A stage's words less what wraps its command: (words, what the command says of the session's id: None for
        nothing, True when it empties or removes it, False when it sets it to a value; heredoc number, standard
        input's file, where standard output goes, whether standard error is dropped)."""
        words, human, doc, stdin, target, quiet = list(words), None, None, None, None, False
        kept, i = [], 0
        while i < len(words):
            w = words[i]
            m, r = MARK.fullmatch(w), REDIRECT.fullmatch(w)
            if m:
                doc = int(m.group(1))
            elif w.startswith("<<<"):
                stdin = ("text", (w[3:] or (words[i + 1] if i + 1 < len(words) else "")) + "\n")
                i += 0 if w[3:] else 1
            elif r and kept:
                fd, kind, where = r.group(1), r.group(2), r.group(3) if r.group(2) else r.group(4)
                if r.group(2) is None:
                    kind, fd = ">", ""
                if not where and i + 1 < len(words):
                    i += 1
                    where = words[i]
                if kind == "<":
                    stdin = ("file", where)
                elif fd == "2":
                    quiet = quiet or where == "/dev/null"
                elif not where.startswith("&"):
                    target = (where, kind == ">>")
            else:
                kept.append(w)
            i += 1
        # The door takes a call with no session id, or an empty one; any other id is a session's, and refused, so
        # setting it to a value is the session's call. Read in order: the last word on the id decides.
        while kept:
            w = kept[0]
            if re.fullmatch(r"\w+=.*", w, re.S):
                human = (w == "CLAUDE_CODE_SESSION_ID=") if w.startswith("CLAUDE_CODE_SESSION_ID=") else human
            elif w == "env":
                j = 1
                while j < len(kept) and (kept[j].startswith("-") or re.fullmatch(r"\w+=.*", kept[j], re.S)):
                    a = kept[j]
                    if a in ("-u", "--unset") and j + 1 < len(kept):
                        human = True if kept[j + 1] == "CLAUDE_CODE_SESSION_ID" else human
                        j += 1
                    elif a in ("-i", "-", "--ignore-environment") or a in ("-uCLAUDE_CODE_SESSION_ID",
                                                                            "--unset=CLAUDE_CODE_SESSION_ID"):
                        human = True
                    elif a.startswith("CLAUDE_CODE_SESSION_ID="):
                        human = a == "CLAUDE_CODE_SESSION_ID="
                    j += 1
                kept = kept[j - 1:]
            elif w == "timeout" and len(kept) > 1:
                kept = kept[1:]
            elif w not in WRAPPERS:
                break
            kept = kept[1:]
        return kept, human, doc, stdin, target, quiet

    @staticmethod
    def board_words(stage):
        """Whether a stage runs a board command, or a shell that runs one."""
        words = BoardEnv.strip(stage)[0]
        if not words:
            return False
        name = os.path.basename(words[0])
        script = shell_script(words)
        if script is not None:
            return bool(MENTIONS.search(script))
        return name == "task" or (name == "sminos" and len(words) > 1 and words[1] in ("task", "help"))

    def body_files(self, args):
        """A board command's arguments with each body file of the simulated project put where the real command can
        read it: `--body-file PATH` and `--body-file=PATH`, so no path of this machine is read by the real command.
        The verbs take a flag whole (their parser's allow_abbrev is off), so a prefix such as `--body` passes as
        written and is refused there, as it is outside the eval. After a bare `--` every word is an operand, and
        passes as it is."""
        args, out, i = list(args), [], 0
        while i < len(args):
            a = args[i]
            if a == "--":
                out += args[i:]
                break
            flag, eq, path = a.partition("=")
            if flag == "--body-file" and (eq or i + 1 < len(args)):
                if not eq:
                    i += 1
                    path = args[i]
                path = path if path == "-" else self.board.file(path, self.fs.files.get(self.fs.resolve(path)))
                out += ["--body-file", path]
            else:
                out.append(a)
            i += 1
        return out

    def pipeline(self, stages, docs, as_human):
        data, errors, code = None, "", 0
        for stage in stages:
            words, human, doc, stdin, target, quiet = self.strip(stage)
            if not words:
                raise Unparsed("an empty stage")
            if doc is not None:
                data = docs[doc]
            elif stdin:
                data = stdin[1] if stdin[0] == "text" else self.fs.files.get(self.fs.resolve(stdin[1]), "")
            name = os.path.basename(words[0])
            human = as_human if human is None else human  # the command's own word on the id overrides the line's
            if shell_script(words) is not None and self.board_words(stage):
                out = self.run_line(shell_script(words), human)
                out, err, code = ("" if out == qs.NO_OUTPUT else out + "\n"), "", self.last_exit
            elif self.board_words(stage):
                out, err, code = self.board.run(name, self.body_files(words[1:]), data, human, self.agent, self.call_id)
            else:
                done = text_filter(words, data, self.fs)
                if done is None:
                    raise Unparsed(f"a pipeline through {words[0]}")
                (out, code), err = done, ""
            if target:
                path = self.fs.resolve(target[0])
                if target[0] != "/dev/null":
                    self.fs.files[path] = (self.fs.files.get(path, "") if target[1] else "") + out
                out = ""
            errors += "" if quiet else err
            data = out
        return errors + (data or ""), code


def shell_script(words):
    """The script a stage's `bash|sh|zsh ... -c ... SCRIPT` runs: the first word that is no option or an option's
    operand (`-o NAME`, `+o NAME`, `--rcfile F`, `--init-file F`), once an option cluster holding c (`-c`, `-lc`,
    `-ec`) stands among the options; None when the stage is no such shell."""
    if not words or os.path.basename(words[0]) not in ("bash", "sh", "zsh"):
        return None
    i, c = 1, False
    while i < len(words):
        w = words[i]
        if w in ("--rcfile", "--init-file"):
            i += 2
        elif re.fullmatch(r"[-+][A-Za-z]+", w):
            c = c or (w[0] == "-" and "c" in w)
            i += 2 if set(w[1:]) & {"o", "O"} else 1  # -o and -O name their option in the next word
        elif w.startswith("--") and w != "--":
            i += 1
        else:
            j = i + (w == "--")
            return (words[j] if j < len(words) else "") if c else None
    return "" if c else None


def asks_help(args):
    """Whether arguments ask for help as argparse reads them: -h or --help before any bare `--`."""
    head = args[:args.index("--")] if "--" in args else args
    return "-h" in head or "--help" in head


def board_write(words):
    """Whether a stage's words (wrappers stripped) are a board command that writes: its verb one of WRITES and no
    help asked; a shell's script, the same of any command in it (WRITE over its text when it cannot be lexed)."""
    script = shell_script(words)
    if script is not None:
        try:
            return any(board_write(BoardEnv.strip(st)[0]) for c in lex(pull_heredocs(script)[0]) for st in c["stages"])
        except Unparsed:
            return bool(WRITE.search(script))
    if not words:
        return False
    name = os.path.basename(words[0])
    if name == "task":  # a ticket form is answered, never run
        verb = words[1] if len(words) > 1 and human_form(words[1:]) is not None else None
    else:
        verb = words[2] if name == "sminos" and words[1:2] == ["task"] and len(words) > 2 else None
    return verb in WRITES and not asks_help(words[1:])


# -- a session

def make_fs():
    """The sheet's project, with the files of task-board/world/ over it."""
    fs = ss.make_fs()
    world = DIR / "world"
    for p in sorted(world.rglob("*")):
        if p.is_file():
            fs.files[f"{qs.CWD}/{p.relative_to(world)}"] = p.read_text()
    return fs


def _commits(step):
    """Whether a scripted step makes a commit (its result given, as the sheet's scripts give it)."""
    return step[0] == "assistant" and any(c[0] == "Bash" and len(c) > 2 and isinstance(c[2], str)
                                          and re.search(r"^\[csv-export \w+\]", c[2], re.M) for c in step[2])


def session(script, words, main=True, board=None, sheet=None, overrides=(), simulator=None, facts="", agent=None,
            setup=()):
    """A fresh environment (or one on a board and a sheet an earlier stage of the run left), the scripted prefix
    built through it, and the request's system and tools; as question_sheet.session, with the board. `setup`:
    steps run first for what they leave in the project (files, commits) and kept out of the conversation.
    What git calls committed is the project as the script's last commit left it, so edits a script makes after
    that commit show as uncommitted in the live part (question_sheet.session commits everything)."""
    steps = list(setup) + list(script)
    last = max((i for i, st in enumerate(steps) if _commits(st)), default=None)
    committed = None
    if last is not None:
        scratch = BoardEnv(make_fs(), qs.Sheet(None), Board(words), words, git_log=ss.GIT_LOG)
        try:
            qs.build(steps[:last + 1], scratch)
        finally:
            scratch.board.close()
        committed = dict(scratch.fs.files)
    fs = make_fs()
    board = board or Board(words)
    if sheet is not None:  # a sheet an earlier stage left captures references from this stage's project
        sheet.fs = fs
    env = BoardEnv(fs, sheet or qs.Sheet(fs), board, words, shell_overrides=list(overrides), git_log=ss.GIT_LOG,
                   agent=agent)
    if setup:
        qs.build(list(setup), env)
    prefix = qs.build(script, env)
    if committed is not None:
        env.committed = committed
    shown = [int(m) for m in re.findall(r"(\d+) passed, \d+ skipped", json.dumps(prefix))]
    if shown:  # the whole suite answers with the count the session last showed for it (question_sheet.session)
        world = sum(1 for p in fs.files if "/tests/" in p and p.endswith(".py")
                    for m in re.finditer(r"^((?:@pytest\.mark\.\w+.*\n)*)def test_", fs.files[p], re.M)
                    if "mark.slow" not in m.group(1))
        env.suite_extra = max(0, shown[-1] - world)
    if simulator:
        env.simulator = (*simulator, facts)
    return env, prefix, system_for(main), tools_for(words, main)


def cache_here(prefix, index):
    """A cache breakpoint on message `index`: where the part every run of a group shares ends, when what follows
    is the run's own."""
    m = prefix[index]
    if isinstance(m["content"], str):
        m["content"] = [{"type": "text", "text": m["content"]}]
    m["content"][-1]["cache_control"] = {"type": "ephemeral"}
    return prefix


def never(env, calls):
    """question_sheet.live's `done` for a run that ends only with its turn."""
    return False


def filed(env, calls):
    """question_sheet.live's `done` for a run that ends one response after the session first put something to
    the human or changed a task: a sheet call that took effect (one that errored or was wholly refused changed
    nothing), or a board command that wrote as the session (a session's `done` among them since B8; the same verb
    recorded `as_human` is the human's door, not the session's write)."""
    return any(c.get("added") or c.get("revised") or c.get("withdrew") for c in calls) or any(
        c["stage"] == env.board.stage and c["exit"] == 0 and not c["as_human"]
        and c["verb"] in ("assign", "revise", "comment", "withdraw", "reopen", "done") for c in env.board.calls)
