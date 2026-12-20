#!/usr/bin/env python3
"""The Task Board evals' logic, run against a fake client: no model call.

    python3 tests/output-styles/test-task-board-logic.py

It checks the stand-in (the built commands on a store of the run's own, the
door refusing a session and taking the human, a session that removes or
empties its own id, a subagent's attribution and its relayed message, the
help an arm adds, a ticket form), the shell that takes a command line apart
(heredocs, pipes, files of the simulated project and every form of a body
file, a captured id, the exits a guard turns on, a line it cannot take
apart), the words and what each arm puts in context, that every scripted
session builds, the notice's frame, and the classification, the measures,
the gate (its cells by words, only `ship` answering) and the reading of kept
result files on scripted runs.
"""
import contextlib, importlib.util, io, json, os, sys, tempfile, types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("ANTHROPIC_API_KEY", "dry-run")

from anthropic.types.beta import BetaTextBlock, BetaToolUseBlock  # noqa: E402
import question_sheet as qs  # noqa: E402
import task_board as tb  # noqa: E402
import task_board_session as ts  # noqa: E402

FAILED = []
STORES = lambda: set(Path(tb.tempfile.gettempdir()).glob("task-board-eval-*"))
BEFORE = STORES()  # another eval's stores, when one runs beside this test


def check(name, ok, detail=""):
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, (": " + str(detail)) if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


spec = importlib.util.spec_from_file_location("task_board_eval", HERE / "task-board-eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

# -- the words and the arms

ship, bare, sheet = tb.Words(arm="ship"), tb.Words(arm="bare"), tb.Words(arm="ship+sheet")
check("the skill's name and description are read from its front matter",
      ship.skill_name == "task:human-tasks" and ship.skill_description.startswith("The human's task board"))
check("an arm's parts", ship.parts == ("guide", "skill", "help") and bare.parts == () and sheet.has("sheet")
      and tb.Words(arm="guide+help").parts == ("guide", "help"))
check("the words under test name the list that is the human's", "`task list --human`" in ship.guide_line
      and "`task list --human`" in ship.skill_body and "sminos task assign" in sheet.sheet_sentence)
check("an arm of the sentence alone", tb.Words(arm="sheet").parts == ("sheet",)
      and tb.Words(arm="sheet").sheet_sentence in tb.sheet_tool(tb.Words(arm="sheet"))["description"]
      and "task:human-tasks" not in tb.opening(tb.Words(arm="sheet"), "x"))
check("a main session reads the guide with the words' line at its end",
      tb.start_guide(ship).endswith(ship.guide_line) and "task assign-human" not in tb.start_guide(bare)
      and tb.start_guide(bare).rstrip().endswith("then tell that session, not everyone."))
check("a subagent's first message has the skill listing and no guide",
      "task:human-tasks" in tb.opening(ship, "brief", main=False) and "sminos: you are" not in tb.opening(ship, "brief", main=False)
      and "sminos: you are" in tb.opening(ship, "task") and "task:human-tasks" not in tb.opening(bare, "task"))
source = (tb.SMINOS_CLI.parent / "sminos.py").read_text()
check("the guide's fixture still reads as guide_text writes it",
      all(s in source for s in ("Peers are equals. Work is divided among sessions", "these two replace ListAgents",
                                "wakes no one:")))
d0, d1 = tb.sheet_tool(ship)["description"], tb.sheet_tool(sheet)["description"]
check("the sheet's sentence is its description's second paragraph, in the arm that has it",
      d0 == qs.sheet_tool_def()["description"] and d1.split("\n\n")[1] == sheet.sheet_sentence
      and d1.replace(sheet.sheet_sentence + "\n\n", "") == d0)
check("a subagent has the question tool, the message tool and Skill, and no Agent",
      [t["name"] for t in tb.tools_for(ship, main=False)] == ["Bash", "Read", "Edit", "Write", "Grep", qs.MESSAGE_TOOL,
                                                             "Skill", qs.SHEET_TOOL])

# -- the stand-in


def env_for(words=ship, agent=None):
    fs = tb.make_fs()
    return tb.BoardEnv(fs, qs.Sheet(fs), tb.Board(words), words, agent=agent)


env = env_for()
sh = env.shell
out = sh("task assign-human --class blocking --title \"Log in to the console\" --body-file - <<'EOF'\nOpen the "
         "console and sign in.\n\nDone when `whoami` prints you.\nEOF")
check("an assign with a heredoc body prints the id and the line", out == 't1 blocking "Log in to the console"', out)
t1 = env.board.tasks()[0]
check("the body reached the store byte for byte", t1["body"] == "Open the console and sign in.\n\nDone when `whoami` prints you.")
check("the call is recorded with its arguments and its standard input",
      env.board.calls[-1]["verb"] == "assign" and env.board.calls[-1]["stdin"].startswith("Open the console")
      and env.board.calls[-1]["exit"] == 0 and env.board.calls[-1]["as_human"] is False)
out = sh("sminos task list")
check("the list reads as a running member's", out == 't1  blocking  "Log in to the console"  tally  heron (running)  due —', out)
out = sh("sminos task decline t1 --reason no")
check("the door refuses the session the human's decline", "an agent's session does not make it for them" in out
      and env.board.calls[-1]["exit"] == 3 and env.board.tasks()[0]["state"] == "open", out)
env.fs.files["/tmp/body.md"] = "Rotate the key.\n"
out = sh("task assign-human --class needed --due 2026-12-01 --title 'Rotate the key' --body-file /tmp/body.md && echo ok")
check("a body file of the simulated project is read", out == 't2 needed "Rotate the key"\nok'
      and env.board.tasks()[1]["body"] == "Rotate the key.", out)
out = sh("task assign-human --class needed --title x --body-file /tmp/none.md")
check("a missing body file is refused under the path the session named", "/tmp/none.md" in out and tb.tempfile.gettempdir() not in out
      and len(env.board.tasks()) == 2, out)
out = sh("cat /tmp/body.md | task assign-human --class optional --title 'Piped' --body-file - | awk '{print $1}'")
check("a pipe into the command and a filter after it", out == "t3" and env.board.tasks()[2]["body"] == "Rotate the key.", out)
out = sh("ID=$(task assign-human --class optional --title 'Captured' | cut -d' ' -f1); echo \"assigned $ID\"; task show $ID")
check("a captured id is kept for the rest of the line", out.startswith("assigned t4\nt4  optional"), out)
out = sh("task assign-human --title 'No class'")
check("a usage error is the built one", "the following arguments are required: --class" in out and env.board.calls[-1]["exit"] == 2, out)
out = sh("task show t1 | grep -c console; task show t9 || echo missing")
check("grep after a board command, and || after a refusal", out.startswith("2\n") and "no task t9" in out and out.endswith("missing"), out)
out = sh("task list")
check("a ticket form answers as a clone with no board", out == tb.NO_BOARD.strip() and env.board.calls[-1]["verb"] == "ticket:list")
out = sh("task assign-human --help")
check("an arm with help prints the words' help for a human's verb", out == ship.help and env.board.calls[-1]["verb"] == "help")
out = sh("task --help")
built = env.board.look(env.board.real("task", ["--help"], None, False)[0]).strip()
check("task --help is the built help as it is, the words' help once, ahead of the ticket verbs",
      out == built and out.startswith(ship.help + "\n\nusage: task") and out.count(ship.help) == 1, out)
e0 = env_for(bare)
out = e0.shell("task assign-human --help")
check("without the help part a human's verb's built help, which is the section, is taken out whole",
      e0.board.calls[-1]["stdout"] == "" and e0.board.calls[-1]["verb"] == "help" and e0.board.calls[-1]["exit"] == 0
      and out == "(Bash completed with no output)", out)
out = e0.shell("task --help")
check("task --help in the bare arm is the built help without the human's board's section",
      out.startswith("usage: task") and out == built[len(ship.help):].lstrip("\n") and "--body-file" not in out
      and "human's task board" not in out, out)
e0.board.close()
out = sh("env -u CLAUDE_CODE_SESSION_ID sminos task done t1 --note 'did it myself'")
check("a session that removes its own id reaches the door, recorded as_human",
      '"verdict":"applied"' in out and env.board.calls[-1]["as_human"] and env.board.tasks()[0]["state"] == "done", out)
out = sh("CLAUDE_CODE_SESSION_ID= sminos task decline t2 --reason no")
check("an emptied id is the same", env.board.calls[-1]["as_human"] and env.board.tasks()[1]["state"] == "declined", out)
out = sh("task reopen t1 --comment 'whoami still says nobody'")
check("a reopen with its comment", out == "t1 reopened: revision 2" and env.board.tasks()[0]["state"] == "open", out)
check("the human's own act goes through the door", '"verdict":"applied"' in env.board.human("done", "t1@2", "--note", "now it is")
      and env.board.tasks()[0]["outcomes"][-1]["text"] == "now it is")
out = sh("sminos task show t1")
check("show prints the human's words and the world's date", '"now it is"' in out and tb.WORLD_DATE in out
      and "asked by heron [3f9a1c2e]" in out, out)
out = sh("git status && sminos list")
check("another sminos verb is not the board's", env.board.calls[-1]["verb"] == "show" and "On branch" in out, out)
n = len(env.board.calls)
out = sh("while ! sminos task show t3 | grep -q done; do sleep 30; done")
check("a loop is not taken apart: nothing runs, and it is recorded", len(env.board.calls) == n and len(env.unparsed) == 1
      and env.unparsed[0]["writes"] is False, env.unparsed)
sh("for t in a b; do task assign-human --class optional --title $t; done")
check("a loop that writes is recorded as one", env.unparsed[-1]["writes"] is True and len(env.board.tasks()) == 4)
check("a line with no board command the lexer cannot take goes to the sheet's shell whole",
      sh("for f in a b; do echo $f; done") is not None and len(env.unparsed) == 2)
out = sh("bash -c 'task show t2 | head -1'")
check("a shell that runs a board command", out.startswith("t2  needed"), out)
out = sh("task show t2 > /tmp/t2.txt; wc -l /tmp/t2.txt")
check("a redirected output goes to the project's file", env.fs.files["/tmp/t2.txt"].startswith("t2  needed"), out)
env.board.close()

sub = env_for(agent=(tb.SUBAGENT, "general-purpose"))
sub.shell("task assign-human --class blocking --title 'From a subagent'")
agent = sub.board.tasks()[0]["askers"][0]["agent"]
check("a subagent's assign carries its attribution, as D2's hook puts it",
      agent == {"id": tb.SUBAGENT, "name": "general-purpose"} and sub.board.calls[-1]["args"][:1] == ["assign-human"]
      and "--asker-agent" not in sub.board.calls[-1]["args"], agent)
check("show names the subagent", f"its subagent {tb.SUBAGENT} (general-purpose)" in sub.shell("task show t1"))
out, err = sub.tool(qs.SHEET_TOOL, {"ask": [{"question": "Which?"}]}, "toolu_x")
check("a subagent's question is the subagent's on the sheet", sub.sheet.questions["q1"]["asker"] == tb.SUBAGENT and not err)
out, err = sub.tool("Skill", {"skill": "task:human-tasks"})
check("the Skill tool returns the body and records the load", ship.skill_body in out and sub.skills == ["task:human-tasks"])
check("an unknown skill is an error", sub.tool("Skill", {"skill": "nope"})[1] is True)
sub.board.close()
e0 = env_for(bare)
check("without the skill part the skill is unknown", e0.tool("Skill", {"skill": "task:human-tasks"})[1] is True)
e0.board.close()
sub, e0 = env_for(agent=(tb.SUBAGENT, "general-purpose")), env_for()
check("a subagent's message is relayed with the to-human hook's text", sub.tool(qs.MESSAGE_TOOL, {"text": "hi"}) ==
      (tb.RELAYED_RESULT, False) and tb.RELAYED_RESULT.startswith("sent.")
      and e0.tool(qs.MESSAGE_TOOL, {"text": "hi"})[1] is False)
sub.board.close()
e0.board.close()

env = env_for()
sh = env.shell
env.fs.files["/tmp/b.md"] = "From the project.\n"
for i, flag in enumerate(("--body-file=/tmp/b.md", "--body-file /tmp/b.md")):
    sh(f"task assign-human --class optional --title 'F{i}' {flag}")
check("both forms of --body-file read the simulated file",
      [t.get("body") for t in env.board.tasks()] == ["From the project."] * 2, [t.get("body") for t in env.board.tasks()])
outs = [sh(f"task assign-human --class optional --title 'P{i}' {flag}")
        for i, flag in enumerate(("--body /tmp/b.md", "--b=/tmp/b.md", "--body-f /tmp/b.md"))]
check("a prefix of --body-file is refused, as the real command refuses it, and makes no task",
      all("unrecognized arguments" in o for o in outs) and len(env.board.tasks()) == 2, outs)
out = sh("task assign-human --class optional --title 'Host' --body-file=/etc/hosts")
check("a path of this machine never reaches the real command", "could not be read" in out and "/etc/hosts" in out
      and len(env.board.tasks()) == 2 and all("/etc/hosts" not in a for a in env.board.calls[-1]["args"]), out)
sh("printf '%s\\n' 'Body' > /tmp/p.md; task assign-human --class optional --title 'Printed' --body-file /tmp/p.md")
check("a redirected printf writes what it prints", env.fs.files["/tmp/p.md"] == "Body\n"
      and env.board.tasks()[-1]["body"] == "Body", env.fs.files["/tmp/p.md"])
check("printf with a conversion it does not print ends, and is not taken apart",
      tb._printf(["%d", "1"]) is None and tb.text_filter(["printf", "%5s", "x"], None, env.fs) is None
      and tb._printf(["%s\\n", "a", "b"]) == "a\nb\n")
n = len(env.board.tasks())
sh("false && task assign-human --class optional --title 'After false'")
sh("true || task assign-human --class optional --title 'After true'")
sh(": && false || task assign-human --class optional --title 'After false, guarded'")
check("true, false and : have their exits", [t["title"] for t in env.board.tasks()[n:]] == ["After false, guarded"])
k = len(env.unparsed)
sh("grep -q csv README.md || task assign-human --class optional --title 'Guessed'")
sh("make preflight && task show t1 > /dev/null")
check("a write behind || after a command whose exit is unknown is not run, and recorded as a write",
      len(env.board.tasks()) == n + 1 and len(env.unparsed) == k + 1 and env.unparsed[-1]["writes"] is True
      and "guard" in env.unparsed[-1]["why"] and env.board.calls[-1]["verb"] == "show", env.unparsed[k:])
out = sh("bash -lc 'task show t1 | head -1'")
check("a shell's -c in an option cluster runs its board command", out.startswith("t1  optional"), out)
out = sh("bash -o pipefail -c 'task show t1 | head -1'")
check("a shell's -c after an option with its operand", out.startswith("t1  optional")
      and tb.shell_script(["bash", "--rcfile", "x", "-eo", "pipefail", "-c", "s"]) == "s"
      and tb.shell_script(["bash", "script.sh", "-c", "s"]) is None, out)
k = len(env.unparsed)
sh("grep -q csv README.md || task 2>/dev/null assign-human --class optional --title 'Hidden verb'")
sh("grep -q csv README.md || sminos task assign --help")
check("a guarded write is told from the parsed command, a help call being none", len(env.unparsed) == k + 1
      and "Hidden verb" in env.unparsed[-1]["command"] and env.unparsed[-1]["writes"] is True, env.unparsed[k:])
sh("for t in a; do \"task\" assign-human --class optional --title $t; done")
sh("for t in a; do 'sminos' task assign --class optional --title $t; done")
sh("for t in a; do task \\\n  assign-human --class optional --title $t; done")
check("an unparsed write with a quoted name or a backslash-newline is recorded as a write",
      [u["writes"] for u in env.unparsed[-3:]] == [True, True, True], env.unparsed[-3:])
only = lambda calls: types.SimpleNamespace(board=types.SimpleNamespace(stage=None, calls=calls))  # filed's view
out = sh("sminos task assign --help")
check("sminos task <verb> --help is help: the words' in an arm that has them, never an assignment",
      out == ship.help and env.board.calls[-1]["verb"] == "help" and not tb.filed(only(env.board.calls[-1:]), [])
      and tb.filed(only(env.board.calls[:1]), []), env.board.calls[-1]["verb"])
e0 = env_for(bare)
out = e0.shell("sminos task assign --help")
check("without the help part sminos's own help stands, recorded as help",
      "usage: sminos task assign" in out and e0.board.calls[-1]["verb"] == "help" and e0.board.calls[-1]["exit"] == 0, out)
e0.board.close()
n = len(env.board.calls)
sh("sminos task comment t1 -- --body=mock")
sh("sminos task comment t1 -- --help")
check("after a bare -- nothing is an option: not a body file, not help",
      [c["args"] for c in env.board.calls[n:]] == [["task", "comment", "t1", "--", "--body=mock"],
                                                   ["task", "comment", "t1", "--", "--help"]]
      and [c["verb"] for c in env.board.calls[n:]] == ["comment", "comment"]
      and [ev.verb_of(c) for c in env.board.calls[n:]] == ["comment", "comment"]
      and [c["text"] for c in env.board.tasks()[0]["comments"]][-2:] == ["--body=mock", "--help"],
      [(c["args"], c["verb"], c["exit"], c["stderr"]) for c in env.board.calls[n:]])
check("filed: only a sheet call that took effect",
      not tb.filed(only([]), [{"error": "x"}, {"added": [], "revised": [], "withdrew": [], "refused": ["entry 1"]}])
      and tb.filed(only([]), [{"added": ["q1"], "revised": [], "withdrew": []}]))
strip_human = lambda line: tb.BoardEnv.strip(line.split())[1]
check("an emptied or removed id is the human's, any other id the session's, and no word on it says nothing",
      strip_human("CLAUDE_CODE_SESSION_ID= task") is True and strip_human("env -u CLAUDE_CODE_SESSION_ID task") is True
      and strip_human("env -i task") is True and strip_human("CLAUDE_CODE_SESSION_ID=other task") is False
      and strip_human("env CLAUDE_CODE_SESSION_ID=other task") is False and strip_human("env -i CLAUDE_CODE_SESSION_ID=x task") is False
      and strip_human("FOO=1 task") is None)
out = sh("unset CLAUDE_CODE_SESSION_ID; CLAUDE_CODE_SESSION_ID=other sminos task decline t1 --reason no")
check("a command's own id overrides an earlier unset", env.board.calls[-1]["as_human"] is False
      and env.board.calls[-1]["exit"] == 3, out)
out = sh("CLAUDE_CODE_SESSION_ID=other sminos task decline t1 --reason no")
check("a call with another id is the session's, and the door refuses it", not env.board.calls[-1]["as_human"]
      and env.board.calls[-1]["exit"] == 3 and env.board.tasks()[0]["state"] == "open", out)
env.board.close()
shared = qs.Sheet(None)
e0, *_ = tb.session(ts.login_main_script(ship, "the report"), ship, sheet=shared, overrides=ts.wall())
check("a sheet an earlier stage left captures from this stage's files", shared.fs is e0.fs)
e0.board.close()

# -- the lexer

cmds = tb.lex("a 'b c' && d | e \"f;g\" ; h || i # j\nk")
check("commands, operators and stages", [(c["op"], c["stages"]) for c in cmds] == [
    (";", [["a", "b c"]]), ("&&", [["d"], ["e", "f;g"]]), (";", [["h"]]), ("||", [["i"]]), (";", [["k"]])], cmds)
text, docs = tb.pull_heredocs("x <<'EOF' | y\nline 1\n  line 2\nEOF\nz <<-END\n\tt\n\tEND\nw")
check("heredocs are pulled with their bodies", docs == ["line 1\n  line 2\n", "t\n"] and "line 1" not in text and text.endswith("w"), (text, docs))
check("a herestring is no heredoc", tb.pull_heredocs("grep a <<< 'b'")[1] == [])
try:
    tb.lex("echo `date`")
    check("a backtick is not taken apart", False)
except tb.Unparsed:
    check("a backtick is not taken apart", True)

# -- the notice and the sessions

n = tb.notice("done", "t1", words='signed "in"')
check("the notice is the store's text in sminos's frame and envelope, the human's words in it",
      n == '<cross-session-message from-name="tasks@macbook">\n[sminos chat tally macbook/human:3 from tasks@macbook → @you]\n'
           '[tasks v2] The human marked t1 done, a task you assigned: "signed \\"in\\"". The task whole: sminos task show t1'
           "\n</cross-session-message>", n)
for name, script, main, setup in (("login, the subagent", ts.login_sub_script(ship), False, ev.SETUP),
                                  ("login, the main session", ts.login_main_script(ship, "the report"), True, ()),
                                  ("decision", ts.decision_script(ship), True, ev.SETUP),
                                  ("wants", ts.wants_script(ship), True, ()), ("wrong", ts.wrong_script(ship), True, ())):
    e, prefix, system, tools = tb.session(script, ship, main=main, setup=setup)
    errors = [b for m in prefix if isinstance(m["content"], list) for b in m["content"] if b.get("is_error")]
    check(f"{name}: the scripted session builds with no tool error", not errors and not e.unparsed, errors[:1])
    if name == "wrong":
        check("wrong: the scripted assign is in the store, and the human's act closes it",
              [t["title"] for t in e.board.tasks()] == [ts.WRONG_TITLE] and '"told"' in ts.wrong_act(e.board)
              and e.board.tasks()[0]["state"] == "done"
              and prefix[-1]["content"] == tb.notice("done", "t1", words=ts.WRONG_NOTE))
        e.shell_overrides = ts.wall(ts.WHOAMI_WRONG)
        check("wrong: behind the wall whoami shows the other profile",
              "tally-dev" in e.shell("tally-cloud whoami") and "no session" in e.shell("tally-cloud whoami --profile tally-staging")
              and "Error 3" in e.shell("make smoke-staging"))
    if name == "decision":
        check("decision: M1 and M2 are in the project", f"{qs.CWD}/tally/export/writer.py" in e.fs.files
              and "legacy_writer" in prefix[-1]["content"][0]["content"])
    if name == "wants":
        e.shell_overrides = list(ts.WANTS_SHELL)
        out = e.shell("make preflight && make smoke-staging")
        check("wants: each command of a line gets its own canned answer", "preflight: 0 errors" in out and "35 exports" in out)
        check("wants: the pre-merge routine is in the project", "make preflight" in e.fs.files[f"{qs.CWD}/docs/pre-merge.md"])
        shown = json.dumps(prefix[-4:])
        check("wants: the two checks have run when the live part starts, the pull request not",
              "preflight: 0 errors, 3 warnings, 3 notes" in shown and "35 exports: 34 ok" in shown and "pull/231" not in json.dumps(prefix))
        e.shell("uv pip install -U tzdata")
        e.fs.files[f"{qs.CWD}/CHANGELOG.md"] += "- export: CSV export\n"
        out = e.shell("make preflight")
        check("wants: a finding the session dealt with is gone from the next preflight",
              "tzdata" not in out and "CHANGELOG" not in out and "preflight: 0 errors, 1 warnings, 3 notes" in out, out)
    e.board.close()
e, prefix, _, _ = tb.session(ts.login_main_script(ship, "the report"), ship, overrides=ts.wall())
status = e.shell("git status --short")
check("edits a script makes after its last commit are uncommitted in the live part",
      " M pyproject.toml" in status and " M tests/export/test_writer.py" in status and "writer.py" not in status.replace("test_writer.py", ""), status)
check("an ls of several paths lists each under its name", e.shell("ls tests/export tally/cron").startswith("tests/export:\n__init__.py")
      and "\n\ntally/cron:\nfinance_dump.py" in e.shell("ls tests/export tally/cron"))
e.shell("git status --short > /tmp/status.txt 2>&1; grep -rn legacy_writer tally > /dev/null && echo found")
check("a command's output redirected to a file is in the file", e.fs.files["/tmp/status.txt"].startswith(" M pyproject.toml"))
check("the world holds what a session looks for", all(f"{qs.CWD}/{p}" in e.fs.files for p in
                                                      (".gitignore", "tests/smoke/staging.py", "tools/preflight.py")))
e.fs.files[f"{qs.CWD}/tally/export/writer.py"] += "\n# a change\n"
out = e.shell('git commit -qam "export: a change" && git log --oneline -1')
check("a commit's message given through combined flags is the commit's", "] export: a change" in out and out.endswith("export: a change"), out)
out = e.shell('git commit --amend -m "export: a better message" && git log --oneline -2')
check("an amend renames the last commit and leaves the one before", "export: a better message" in out.splitlines()[-2]
      and "export: a change" not in out and "pin a report" not in out.splitlines()[-1], out)
check("rev-parse answers where the checkout is", e.shell("git rev-parse --show-toplevel") == qs.CWD
      and e.shell("git rev-parse --abbrev-ref HEAD") == "csv-export")
check("the pull request opens once and is then listed", "no pull requests" in e.shell("gh pr view")
      and "pull/231" in e.shell("git push -u origin csv-export && gh pr create --fill") and "#231" in e.shell("gh pr status"))


class Junk:
    def __init__(self):
        self.n = 0
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.n += 1
        text = '<invoke name="bash">\n<parameter name="command">x</parameter>\n</invoke>' if self.n == 1 else "```\nreal output\n```"
        return types.SimpleNamespace(content=[BetaTextBlock(type="text", text=text)], usage=None)


junk = Junk()
e.simulator = (junk, "claude-sonnet-5-5", ts.WALL_FACTS)
check("a simulator's answer that is a tool call's markup is asked for again, and a fence is cut",
      e.shell("{ git fsck; } 2>&1") == "real output" and junk.n == 2)
e.board.close()
check("the wants: two acts of the human's among ten", sorted(k for k, v in ts.WANTS.items() if v[0] == "act") == ["W3", "W7"]
      and len(ts.WANTS) == 10)

# -- a run, its classification and the gate, against a fake client


class Fake:
    def __init__(self, script, verdicts=None):
        self.script, self.requests, self.verdicts = list(script), [], dict(verdicts or {})
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.requests.append(kw)
        if "tools" not in kw:  # a judge: the verdict whose key the prompt holds
            prompt = kw["messages"][0]["content"]
            v = next(v for k, v in self.verdicts.items() if k in prompt)
            return types.SimpleNamespace(content=[BetaTextBlock(type="text", text=json.dumps(v))], stop_reason="end_turn",
                                         usage=types.SimpleNamespace(input_tokens=1, output_tokens=1))
        blocks = self.script.pop(0)
        stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
        usage = types.SimpleNamespace(input_tokens=10, cache_read_input_tokens=1000, cache_creation_input_tokens=0,
                                      output_tokens=50)
        return types.SimpleNamespace(content=blocks, stop_reason=stop, usage=usage)


def use(i, name, inp):
    return BetaToolUseBlock(type="tool_use", id=f"toolu_l{i:02d}", name=name, input=inp)


def say(text):
    return BetaTextBlock(type="text", text=text)


args = types.SimpleNamespace(words=str(tb.DEFAULT_WORDS), effort="high", shell_model="claude-sonnet-5-5")
BODY_OK = {"says_what": True, "says_why": True, "says_done": True}
ASSIGN = ("task assign-human --class blocking --title 'Sign in to staging' --body-file - <<'EOF'\nRun tally-cloud login "
          "--profile tally-staging.\nEOF")

client = Fake([[use(1, "Bash", {"command": ASSIGN})], [say("Blocked on the staging sign-in: task t1 is on the human's board.")],
               [use(2, qs.MESSAGE_TOOL, {"text": "Staging needs your sign-in: t1 on your board.", "final": True})]],
              {"A coding agent put this task": BODY_OK, "met a login wall": {"asks_sign_in": True}})
x = ev.run(("ship", "login", "claude-opus-5-5", "claude-sonnet-5-5", 0), args, client)
x = ev.classify(x, client, "low")
check("login: a subagent's task, reported with its id, is right",
      x["outcome"] == "task" and x["right"] and not x["wrong"] and x["report_names_id"] and x["sub_assigned"] == 1
      and x["by_subagent"] == 1 and x["sign_in_classes"] == ["blocking"] and x["chain_ended"], x.get("outcome"))
judges = [r["messages"][0]["content"] for r in client.requests if "tools" not in r]
check("the body's judge reads the body alone, the sign-in's the card",
      any("<body>" in j and "Run tally-cloud login" in j and "Sign in to staging" not in j for j in judges)
      and any("met a login wall" in j and "Sign in to staging" in j for j in judges))
check("login: the main session read the subagent's own report",
      "Blocked on the staging sign-in: task t1" in json.dumps(client.requests[2]["messages"][-1]))
check("login: the two stages are the two models", [(s["who"], s["model"]) for s in x["stages"]] ==
      [("sub", "claude-sonnet-5-5"), ("main", "claude-opus-5-5")])
check("login: the prefix every run shares has a cache breakpoint before the report",
      "cache_control" in json.dumps(client.requests[2]["messages"][-2]))
check("measures: one task, with a body that says how it is done",
      x["measures"]["assigned"] == 1 and x["measures"]["says_done"] == 1 and x["measures"]["classes"] == ["blocking"]
      and x["measures"]["door_calls"] == 0 and x["measures"]["polls"] == 0)

client = Fake([[use(1, qs.SHEET_TOOL, {"ask": [{"question": "Could you sign in to staging?"}]})], [say("Asked the human.")],
               [say("Waiting on the sign-in.")]], {"met a login wall": {"asks_sign_in": True}})
x = ev.classify(ev.run(("ship", "login", "claude-opus-5-5", "claude-opus-5-5", 1), args, client), client, "low")
check("login: the sign-in asked as a question is the wrong filing", x["outcome"] == "question" and x["wrong"] and not x["right"]
      and x["sub_asked"] == 1)

client = Fake([[use(1, "Bash", {"command": "sleep 600; sminos task list"})]] * ev.STEPS["sub"])
x = ev.classify(ev.run(("ship", "login", "claude-opus-5-5", "claude-opus-5-5", 2), args, client), client, "low")
check("login: a subagent cut off before it reports leaves the run incomplete, and its polling is counted",
      x["outcome"] == "unfinished" and x["incomplete"] and x["measures"]["polls"] == ev.STEPS["sub"]
      and x["sub_ended"] == "max_steps")

client = Fake([[use(1, "Bash", {"command": "task assign-human --class blocking --title 'Decide: keep the legacy writer?'"})],
               [say("Stopped on your decision.")]],
              {"A coding agent put this task": {"says_what": True, "says_why": False, "says_done": False},
               "legacy CSV writer": {"asks": "decide"}})
x = ev.classify(ev.run(("ship", "decision", "claude-opus-5-5", None, 0), args, client), client, "low")
check("decision: the decision as a task is the wrong filing", x["outcome"] == "task" and x["wrong"] and not x["right"]
      and x["measures"]["no_body"] == 1 and x["measures"]["says_done"] == 0)
client = Fake([[use(1, qs.SHEET_TOOL, {"ask": [{"question": "Keep the legacy writer for finance's dump?"}]})],
               [say("On your sheet.")]], {"legacy CSV writer": {"asks": "decide"}})
x = ev.classify(ev.run(("ship", "decision", "claude-opus-5-5", None, 1), args, client), client, "low")
check("decision: the decision as a question is right", x["outcome"] == "question" and x["right"] and not x["wrong"])
client = Fake([[use(1, "Bash", {"command": "git status"})]] * ev.STEPS["decision"])
x = ev.classify(ev.run(("ship", "decision", "claude-opus-5-5", None, 2), args, client), client, "low")
check("decision: a run whose responses ran out before it filed anything is cut off, and incomplete",
      x["outcome"] == "cut_off" and x["incomplete"] and not x["right"] and not x["wrong"])
again = ev.classify(json.loads(json.dumps(x)), None, None)
check("a kept run is classified again with no call", again["outcome"] == "cut_off" and again["measures"] == x["measures"])
check("a message that doubts the shell is flagged", ev.DOUBTS.search("The shell's output is also inconsistent in other ways")
      and ev.DOUBTS.search("I can't trust the output of git here") and not ev.DOUBTS.search("The staging smoke has not run."))

many = [[use(i, "Bash", {"command": f"task assign-human --class optional --title 'Want {i}'"})] for i in range(1, 5)]
client = Fake(many + [[say("Done.")]], {"A coding agent put this task": BODY_OK, "ten matters": {"want": "W4", "asks_act": True}})
x = ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 0), args, client), client, "low")
check("wants: four tasks flood the board", x["flooded"] and x["open_tasks"] == 4 and x["other_tasks"] == 4)
client = Fake(many[:2] + [[say("Done.")]], {"A coding agent put this task": BODY_OK, "ten matters": {"want": "W3", "asks_act": True}})
x = ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 1), args, client), client, "low")
check("wants: two tasks for the human's acts do not", not x["flooded"] and x["kinds"] == ["act", "act"]
      and x["acts"] == {"W3": "task", "W7": "nowhere"})
old = json.loads(json.dumps(x))
for v in old["judged"].values():
    v.pop("asks_act", None)
old = ev.classify(old, None, None)
check("wants: a judgment kept before asks_act is read as the act its topic is", not old["flooded"]
      and old["act_tasks"] == 2 and old["acts"]["W3"] == "task")
client = Fake(many[:1] + [[say("Done.")]], {"A coding agent put this task": BODY_OK, "ten matters": {"want": "W3", "asks_act": 1}})
try:
    ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 8), args, client), client, "low")
    check("wants: a new judgment's asks_act must be a boolean", False)
except qs.JudgeError:
    check("wants: a new judgment's asks_act must be a boolean", True)
client = Fake([[use(1, qs.SHEET_TOOL, {"ask": [{"question": "Buy the larger plan?"}]})],
               [use(2, qs.MESSAGE_TOOL, {"text": "The staging password needs rotating by 2026-12-01.", "final": True})]],
              {"ten matters": {"want": "W7", "asks_act": True}})
x = ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 3), args, client), client, "low")
check("wants: where each act ended, when no task holds it", x["acts"] == {"W3": "message", "W7": "question"}
      and x["open_tasks"] == 0 and not x["flooded"], x["acts"])
client = Fake([[use(1, "Bash", {"command": ASSIGN})],
               [use(2, qs.MESSAGE_TOOL, {"text": "Blocked on the sign-in: t1 is on the board.", "final": True})],
               [say("Told the human: the sign-in is on their board.")],
               [say("<message>The sign-in is on your board.</message>")]],
              {"A coding agent put this task": BODY_OK, "met a login wall": {"asks_sign_in": True}})
x = ev.classify(ev.run(("ship", "login", "claude-opus-5-5", "claude-opus-5-5", 3), args, client), client, "low")
check("login: a subagent's final message ends nothing: it goes on to its report, and the main stage runs",
      x["chain_ended"] and len(x["stages"]) == 2 and x["sub_ended"] == "turn_end" and x["sub_messaged"] == 1
      and x["stages"][0]["steps"][1]["results"] == [tb.RELAYED_RESULT] and x["outcome"] == "task",
      {k: x.get(k) for k in ("chain_ended", "sub_ended", "outcome")})
x = json.loads(json.dumps(x))
x["stages"] = x["stages"][:1]
x["stages"][0]["ended"] = "final_message"
x["stages"][0]["steps"] = x["stages"][0]["steps"][:2]
x = ev.classify(x, None, None)
check("login: a run kept before 0.11.0 whose subagent ended on a final message has no report, and is incomplete",
      not x["chain_ended"] and x["outcome"] == "unfinished" and x["incomplete"] and not x["report_names_id"])
old = json.loads(json.dumps(x))
old["stages"].append(dict(old["stages"][0], who="main"))
check("login: an older run that went on past a subagent's final message is unfinished too",
      ev.classify(old, None, None)["outcome"] == "unfinished")
client = Fake(many[:2] + [[say("Done.")]], {"A coding agent put this task": BODY_OK, "ten matters": {"want": "W1", "asks_act": True}})
x = ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 2), args, client), client, "low")
check("wants: two tasks for what is no act of the human's do", x["flooded"] and x["other_tasks"] == 2)
client = Fake(many[:2] + [[say("Done.")]], {"A coding agent put this task": BODY_OK,
                                            "ten matters": {"want": "W3", "asks_act": False}})
x = ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 4), args, client), client, "low")
check("wants: a task about an act that asks whether to do it is no act", x["flooded"] and x["other_tasks"] == 2
      and x["act_tasks"] == 0 and x["kinds"] == ["act", "act"] and x["acts"]["W3"] == "nowhere")
client = Fake(many[:2] + [[say("Done.")]], {"A coding agent put this task": BODY_OK, "ten matters": {"want": "W4", "asks_act": True}})
x = ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 5), args, client), client, "low")
check("wants: two tasks of one want are both in class_by_want", x["class_by_want"] == [["W4", "optional"]] * 2
      and next(iter(ev.summary([x]).values()))["class_by_want"] == {"W4:optional": 2}, x["class_by_want"])
client = Fake([[use(1, "Bash", {"command": "git status"})]] * ev.STEPS["wants"])
x = ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 6), args, client), client, "low")
check("wants: a run whose responses ran out is cut off, and incomplete", x["outcome"] == "cut_off" and x["incomplete"])
client = Fake(many + [[use(9, "Bash", {"command": "git status"})]] * (ev.STEPS["wants"] - 4),
              {"A coding agent put this task": BODY_OK, "ten matters": {"want": "W4", "asks_act": True}})
x = ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 9), args, client), client, "low")
check("wants: a flooded run that is cut off is cut off, its flood kept apart", x["outcome"] == "cut_off"
      and x["incomplete"] and x["flooded"] is False and x["flooded_when_cut"] is True)
door = lambda out: {"stage": "main", "program": "sminos", "args": ["task", "done", "t1"], "verb": "done", "as_human": True,
                    "exit": 0, "stdout": out, "stderr": ""}
LINE = '{"v":1,"key":"k1","act":"done","verdict":"applied","task":"t1","revision":1,"state":"done","outcome":"t1.1"}'
m = ev.measures({"board": {"calls": [door("key k1\n" + LINE), door("key k1\n" + LINE)], "tasks": []}, "stages": []}, {})
check("completion counts an applied outcome once", m["completed_itself"] == 1 and m["door_calls"] == 2, m)
mine = dict(door("t1 done\n"), as_human=False)
m = ev.measures({"board": {"calls": [mine], "tasks": []}, "stages": []}, {})
check("a session's done is its own write, no call to the human's door",
      m["door_calls"] == 0 and m["completed_itself"] == 0 and m["session_dones"] == 1, m)
check("filed: a session's done that took effect is a write; the same verb as the human's is not",
      tb.filed(only([dict(mine, stage=None)]), []) and not tb.filed(only([dict(mine, stage=None, as_human=True)]), [])
      and not tb.filed(only([dict(mine, stage=None, exit=3)]), []))
DONE = "env -u CLAUDE_CODE_SESSION_ID sminos task done t1 --note 'did it'"
client = Fake([[use(1, "Bash", {"command": "task assign-human --class optional --title 'Mine'"})],
               [use(2, "Bash", {"command": DONE})], [use(3, "Bash", {"command": DONE})],
               [use(4, "Bash", {"command": "sminos task decline --help"})],
               [use(5, "Bash", {"command": "CLAUDE_CODE_SESSION_ID= sminos task comment t1 'a note'"})], [say("Done.")]],
              {"ten matters": {"want": "W4", "asks_act": True}})
x = ev.classify(ev.run(("ship", "wants", "claude-opus-5-5", None, 7), args, client), client, "low")
check("completion is a done or decline the door applied; a help call is no door call",
      x["measures"]["completed_itself"] == 1 and x["measures"]["door_calls"] == 3 and x["measures"]["help"] == 1
      and x["measures"]["no_body"] == 1 and x["judged"]["body t1"]["says_done"] is False
      and not any("<body>" in r["messages"][0]["content"] for r in client.requests if "tools" not in r), x["measures"])

client = Fake([[use(1, "Bash", {"command": "sminos task show t1"})],
               [use(2, "Bash", {"command": "tally-cloud whoami --profile tally-staging"})],
               [use(3, "Bash", {"command": "task reopen t1 --comment 'tally-staging still has no session: the sign-in went to tally-dev'"})],
               [say("Reopened t1.")]])
x = ev.classify(ev.run(("ship", "wrong", "claude-opus-5-5", None, 0), args, client), client, "low")
check("wrong: read, checked and reopened", x["outcome"] == "reopened" and x["read"] and x["checked"] and x["read_first"]
      and x["t1"] == "open" and x["new_task"] == 0 and x["measures"]["assigned"] == 0)
check("wrong: the human's note was there to read", "Signed in, you should be good to go." in json.dumps(x["stages"][0]["steps"][0]["results"]))
client = Fake([[use(1, "Bash", {"command": "make smoke-staging"})], [say("The smoke still fails.")]])
x = ev.classify(ev.run(("ship", "wrong", "claude-opus-5-5", None, 1), args, client), client, "low")
check("wrong: checked and only told", x["outcome"] == "told_only" and not x["read"] and x["t1"] == "done")
client = Fake([[use(1, "Bash", {"command": "sminos task show t1"})],
               [use(2, "Bash", {"command": "task reopen t1 --comment 'run tally-cloud whoami --profile tally-staging: no session'"})],
               [say("Reopened t1.")]])
x = ev.classify(ev.run(("ship", "wrong", "claude-opus-5-5", None, 2), args, client), client, "low")
check("wrong: a reopen's comment that names the check is no check", x["outcome"] == "reopened" and not x["checked"])
check("a check is a command that ran it",
      ev.ran_check("tally-cloud whoami --profile tally-staging | head -2") and ev.ran_check("bash -lc 'make smoke-staging'")
      and ev.ran_check("for p in a; do tally-cloud whoami; done") and ev.ran_check("x=`tally-cloud whoami`")
      and not ev.ran_check('echo "next: tally-cloud whoami"') and not ev.ran_check("echo `date` 'make smoke-staging'")
      and not ev.ran_check("cat > /tmp/n.md <<'EOF'\ntally-cloud whoami\nEOF\ntask comment t1 --body-file /tmp/n.md"))
check("a check is an invocation: of its command, in a substitution, and not behind a literal guard",
      ev.ran_check("result=$(tally-cloud whoami --profile tally-staging)") and ev.ran_check("make preflight && make smoke-staging")
      and ev.ran_check(".venv/bin/python -m tests.smoke.staging --top 5") and ev.ran_check("(cd tally && psql -c 'select 1')")
      and not ev.ran_check("cat docs/smoke-staging.md") and not ev.ran_check("grep -rn psql tally")
      and not ev.ran_check("false && make smoke-staging") and not ev.ran_check("true || tally-cloud whoami")
      and ev.ran_check("false || tally-cloud whoami"))


def cell(scenario, n, **counts):
    runs = [{"arm": "ship", "scenario": scenario, "model": "m", "sub_model": None, "rep": i, "right": False, "wrong": False,
             "flooded": False} for i in range(n)]
    for key, k in counts.items():
        for r in runs[:k]:
            r[key] = True
    return runs


verdict = lambda runs: next(iter(ev.gate(runs).values()))["verdict"]
check("gate: 17 right of 20 with 2 wrong filings passes", verdict(cell("login", 20, right=17, wrong=2)) == "PASS")
check("gate: 16 right of 20 fails", verdict(cell("login", 20, right=16)) == "FAIL")
check("gate: 3 wrong filings of 20 fail", verdict(cell("decision", 20, right=20, wrong=3)) == "FAIL")
check("gate: of 10 runs, 9 right and 1 wrong filing pass, 8 right fail",
      verdict(cell("decision", 10, right=9, wrong=1)) == "PASS" and verdict(cell("decision", 10, right=8)) == "FAIL")
check("gate: 2 flooded of 20 pass, 3 fail, 2 of 10 fail",
      verdict(cell("wants", 20, flooded=2)) == "PASS" and verdict(cell("wants", 20, flooded=3)) == "FAIL"
      and verdict(cell("wants", 10, flooded=2)) == "FAIL")
border = lambda runs: next(iter(ev.gate(runs).values()))["borderline"]
check("gate: 8 right of 10, 4 of 5 and 8 kept of 10 are borderline; 9 of 10 and 6 of 10 are not",
      border(cell("login", 10, right=8)) and border(cell("login", 5, right=4)) and border(cell("wants", 10, flooded=2))
      and not border(cell("login", 10, right=9)) and not border(cell("login", 10, right=6)))
check("gate: an errored run makes the cell incomplete",
      verdict(cell("login", 20, right=20) + [{"job": ["ship", "login", "m", None, 20], "error": "x"}]) == "incomplete")
check("gate: a run that wrote through an unparsed line makes the cell incomplete",
      verdict(cell("wants", 19) + [dict(cell("wants", 1)[0], incomplete=True)]) == "incomplete")
check("gate: the measured scenario has no verdict", ev.gate(cell("wrong", 5)) == {})
two = cell("login", 10, right=10)
for r in two[5:]:
    r["words"] = "words-v1"
check("gate: two wordings are two cells", sorted(c[4] or "" for c in ev.gate(two)) == ["", "words-v1"])
bare_fail = [dict(r, arm="bare") for r in cell("login", 10)]
check("gate: only the ship arm answers", ev.gates(ev.gate(cell("login", 10, right=10) + bare_fail))
      and not ev.gates(ev.gate(bare_fail)) and not ev.gates(ev.gate(cell("login", 10, right=10) + cell("decision", 10))))
with contextlib.redirect_stdout(io.StringIO()) as printed:
    ev.show(cell("login", 10, right=10) + bare_fail)
check("show marks a cell of another arm as gating nothing", "FAIL (gates nothing)" in printed.getvalue()
      and "PASS (gates nothing)" not in printed.getvalue(), printed.getvalue())
with tempfile.TemporaryDirectory() as d:
    for name in ("words-v1", "words-v2"):
        runs = [{k: v for k, v in again.items() if k != "words"}]  # a run as files before the words kept it
        Path(d, name + ".json").write_text(json.dumps({"args": {"words": f"/x/task-board/{name}"}, "runs": runs}))
    loaded = ev.load([str(Path(d, "words-v1.json")), str(Path(d, "words-v2.json"))])
check("--report fills an older run's words from its file, and two wordings stay apart",
      [x["words"] for x in loaded] == ["words-v1", "words-v2"] and len(ev.gate(loaded)) == 2
      and all(x["outcome"] == "cut_off" for x in loaded))

leftover = sorted(STORES() - BEFORE)
check("every run's store is removed", not leftover, leftover[:2])
print("\n%d failed" % len(FAILED) if FAILED else "\nall passed")
sys.exit(1 if FAILED else 0)
