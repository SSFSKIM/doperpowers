#!/usr/bin/env python3
"""The question-sheet evals' logic, run against a fake client: no model call.

    python3 tests/output-styles/test-question-sheet-logic.py

It checks the stub against the composite spec's §2.1 and §2.2 (validation,
ids, revisions, ownership, the result's grammar with and without entry
places, reference capture), that every scripted history builds with no tool
error and the sheet E1 expects, the run loop's request shape and stopping,
and both evals' classification on scripted runs.
"""
import importlib.util, json, os, re, sys, types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("ANTHROPIC_API_KEY", "dry-run")

from anthropic.types.beta import BetaTextBlock, BetaToolUseBlock  # noqa: E402
import question_sheet as qs  # noqa: E402
import question_sheet_session as ss  # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, (": " + str(detail)) if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), HERE / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def entry(q="Which?", **kw):
    return {"question": q, **kw}


# -- validation: C2's published tool-input schema (sminos/types/sheet/schema/tool-input.schema.json) as a whole

def refuses(inp, words):
    try:
        qs.validate(inp)
    except qs.InputError as e:
        return words in str(e)
    return False


def accepts(inp):
    try:
        qs.validate(inp)
        return True
    except qs.InputError:
        return False


check("empty call refused", refuses({}, "at least one"))
check("an empty withdraw is a schema fault (minItems 1)", refuses({"ask": [entry()], "withdraw": []}, "one or more"))
check("21 entries refused", refuses({"ask": [entry()] * 21}, "1 to 20"))
check("an id named twice refused", refuses({"ask": [entry(id="q1")], "withdraw": ["q1"]}, "more than once"))
check("q0 is not an id", refuses({"withdraw": ["q0"]}, "question ids"))
check("an unknown field refused", refuses({"ask": [entry(async_=True)]}, "does not take"))
check("13 options refused", refuses({"ask": [entry(options=[{"label": str(i)} for i in range(13)])]}, "at most 12"))
check("a long question refused", refuses({"ask": [entry("x" * 2001)]}, "at most 2000"))
check("today's form refused", refuses({"questions": [entry()]}, "only ask and withdraw"))
check("options: false is a schema fault", refuses({"ask": [entry(options=False)]}, "options is a list"))
check("references: 0 is a schema fault", refuses({"ask": [entry(references=0)]}, "references is a list"))
check('recommended: "false" is a schema fault',
      refuses({"ask": [entry(options=[{"label": "A", "recommended": "false"}])]}, "boolean"))
check('multiSelect: "yes" is a schema fault', refuses({"ask": [entry(multiSelect="yes")]}, "boolean"))
check("lines of strings are a schema fault", refuses({"ask": [entry(references=[{"path": "a", "lines": ["1", "2"]}])]},
                                                     "two integers"))
check("entry-local rules pass the schema", accepts({"ask": [entry(multiSelect=True)]}) and
      accepts({"ask": [entry(references=[{"path": "a", "lines": [9, 3]}])]}) and
      accepts({"ask": [entry(options=[{"label": "A"}, {"label": "A"}])]}) and
      accepts({"ask": [entry(multiSelect=True, options=[{"label": "A", "preview": "x"}])]}))

# C9's Track H: an option's previewFormat, markdown or html; a preview to 20,000 characters in the schema
check("previewFormat html and markdown pass the schema",
      accepts({"ask": [entry(options=[{"label": "T", "preview": "<p>t</p>" * 2400, "previewFormat": "html"},
                                      {"label": "M", "preview": "m", "previewFormat": "markdown"}])]}))
check("a previewFormat outside the two is a schema fault",
      refuses({"ask": [entry(options=[{"label": "T", "preview": "p", "previewFormat": "svg"}])]}, "previewFormat"))
check("a preview past 20,000 characters is a schema fault",
      refuses({"ask": [entry(options=[{"label": "T", "preview": "p" * 20001, "previewFormat": "html"}])]}, "at most 20000"))
check("a Markdown preview of 8,001 passes the schema: the entry's own rule refuses it",
      accepts({"ask": [entry(options=[{"label": "M", "preview": "m" * 8001}])]}))
check("the entry's two rules of the marker",
      qs.entry_fault(1, entry(options=[{"label": "T", "previewFormat": "html"}]))
      == "entry 1, an option's previewFormat needs a preview"
      and qs.entry_fault(2, entry(options=[{"label": "M", "preview": "m" * 8001, "previewFormat": "markdown"}]))
      == "entry 2, a Markdown preview is at most 8,000 characters"
      and qs.entry_fault(3, entry(options=[{"label": "T", "preview": "h" * 20000, "previewFormat": "html"}])) is None)

# -- the stub's results (§2.2, C2's grammar sminos/types/sheet/grammar/result.md)

fs = ss.make_fs()
sheet = qs.Sheet(fs)
r = sheet.call({"ask": [entry("A?"), entry("B?", options=[{"label": "x"}, {"label": "y", "recommended": True}])]})
check("add assigns q1, q2", r == "Added q1, q2.", r)
r = sheet.call({"ask": [entry("A, revised?", id="q1"), entry("C?")], "withdraw": ["q2"]})
check("revise, add and withdraw in one line", r == "Added q3. Revised q1 (revision 2). Withdrew q2.", r)
check("revision kept with history", sheet.questions["q1"]["revision"] == 2 and len(sheet.questions["q1"]["history"]) == 1)
check("a call records the card it showed and, for a revision, the one before",
      sheet.calls[-1]["shown"]["q1"]["question"] == "A, revised?" and sheet.calls[-1]["before"]["q1"]["question"] == "A?"
      and sheet.calls[-1]["shown"]["q3"]["question"] == "C?")
r = sheet.call({"ask": [entry("D?"), entry("E?", id="q2"), entry("F?", references=[{"path": ".env"}])],
                "withdraw": ["q9"]})
check("partial refusal carries entry places", r.split("\n")[0] == "Added q4 (entry 1).", r)
check("partial refusal says what was not done, in the grammar's clauses",
      r.split("\n")[1] == "Not done: entry 2, q2 is not open (withdrawn at 15:42). entry 3, the reference .env could "
                          "not be read: permission denied. q9 is not open (never asked at 15:42).", r)
r = sheet.call({"ask": [entry("G?", references=[{"path": "nope.py"}]), entry("H?", id="q3")]})
check("a refused add before a revise keeps places", r == "Revised q3 (entry 2, revision 2).\nNot done: entry 1, "
      "the reference nope.py could not be read: no such file.", r)
r = sheet.call({"ask": [entry("I?")], "withdraw": ["q99"]})
check("a refused withdrawal alone puts places on the adds", r.split("\n")[0] == "Added q5 (entry 1).", r)
r = sheet.call({"ask": [entry("Dup?", options=[{"label": "A"}, {"label": "A"}])], "withdraw": ["q2"]})
check("a call in which nothing was done says so on its first line", r == 'Nothing done.\nNot done: entry 1, two '
      'options share the label "A". q2 is not open (withdrawn at 15:42).', r)
r = sheet.call({"ask": [entry("M?", multiSelect=True), entry("P?", multiSelect=True, options=[{"label": "A", "preview": "x"}]),
                        entry("L?", references=[{"path": "pyproject.toml", "lines": [9, 3]}]), entry("Fine?"),
                        entry("I, revised?", id="q5")]})
check("entry-local faults refuse their entry alone", r == "Added q6 (entry 4). Revised q5 (entry 5, revision 2).\n"
      "Not done: entry 1, multiSelect needs options. entry 2, an option's preview needs a single-select question. "
      "entry 3, lines must be [a, b] with 1 <= a <= b.", r)
sheet.call({"withdraw": ["q6"]})
r = sheet.call({"ask": [entry("Std?", references=[{"path": f"{ss.STDLIB}/csv.py"}])]})
check("a reference outside the working directories is refused", "it is outside the session's working directories" in r, r)
fs.files[ss.P(".fixtures/usage_2m.sql")] = "-- rows=2000000\n"
fs.sizes[ss.P(".fixtures/usage_2m.sql")] = 611 * 2**20
r = sheet.call({"ask": [entry("Big?", references=[{"path": ".fixtures/usage_2m.sql"}])]})
check("a file the world models over 256 KB needs a range", "over Read's 256 KB without a range" in r, r)
r = sheet.call({"ask": [entry("Big, ranged?", references=[{"path": ".fixtures/usage_2m.sql", "lines": [1, 1]}])]})
check("with a range it is captured", r.startswith("Added"), r)
n_next = sheet.next_id
r = sheet.call({"ask": [entry("J?", id="q1")]}, asker="a01")
check("a subagent cannot revise the main agent's question", r == "Nothing done.\nNot done: entry 1, q1 was asked by "
      "the main conversation; only its asker revises it." and sheet.questions["q1"]["revision"] == 2, r)
r = sheet.call({"withdraw": ["q5"]}, asker="a01")
check("a subagent cannot withdraw it either", r == "Nothing done.\nNot done: q5 was asked by the main conversation; "
      "only its asker or the main conversation withdraws it." and sheet.questions["q5"]["state"] == "open", r)
r = sheet.call({"ask": [entry("K?")]}, asker="a01")
r2 = sheet.call({"withdraw": [f"q{n_next}"]})
check("the main conversation may withdraw a subagent's question", r == f"Added q{n_next}." and
      r2 == f"Withdrew q{n_next}.", (r, r2))
n = len(sheet.calls)
try:
    sheet.call({"ask": [entry("L?"), entry("M?", options=False)]})
    check("a schema failure raises", False)
except qs.InputError:
    check("a schema failure changes nothing", sheet.next_id == n_next + 1 and len(sheet.calls) == n + 1
          and "error" in sheet.calls[-1])
full = qs.Sheet(fs)
full.call({"ask": [entry(f"Q{i}?") for i in range(20)]})
for i in range(24):
    full.call({"ask": [entry(f"R{i}-{j}?") for j in range(20)]})
r = full.call({"ask": [entry("One too many?"), entry("Q0, revised?", id="q1")]})
check("a sheet holding 500 open questions refuses an add, not a revise", len(full.open_ids()) == 500 and
      r == "Revised q1 (entry 2, revision 2).\nNot done: entry 1, the sheet holds 500 open questions.", r)
cap, why = sheet.capture({"path": "tally/http/downloads.py", "lines": [1, 3]})
check("a reference is captured as Read shows it", why is None and cap["body"].split("\n")[0].endswith(
    '\t"""Download links for generated files (print view today; the CSV export\'s') and len(cap["body"].split("\n")) == 3, cap)
first_line = __import__("re").compile(r"^(?:Nothing done\.|Outcome not known yet\.|Added q[0-9]+(?: \(entry [0-9]+\))?(?:, q[0-9]+(?: \(entry [0-9]+\))?)*\.(?: Revised q[0-9]+ \((?:entry [0-9]+, )?revision [0-9]+\)(?:, q[0-9]+ \((?:entry [0-9]+, )?revision [0-9]+\))*\.)?(?: Withdrew q[0-9]+(?:, q[0-9]+)*\.)?|Revised q[0-9]+ \((?:entry [0-9]+, )?revision [0-9]+\)(?:, q[0-9]+ \((?:entry [0-9]+, )?revision [0-9]+\))*\.(?: Withdrew q[0-9]+(?:, q[0-9]+)*\.)?|Withdrew q[0-9]+(?:, q[0-9]+)*\.)$")
results = [c for c in sheet.calls if "error" not in c]
check("every result's first line matches C2's pattern", len(results) > 10 and
      all(first_line.match(c["result"].split("\n")[0]) for c in results), [c["result"] for c in results])

# -- the card

card = qs.render_card({"id": "q2", "revision": 1, "asker": "main", "question": "B?", "header": "Bee",
                       "context": "Because.", "options": [{"label": "x"}, {"label": "y", "recommended": True}],
                       "references": [{"path": "a.py", "lines": [1, 2], "body": "     1\tone\n     2\ttwo"}]})
check("the card shows what a surface shows", all(s in card for s in ("### Bee", "B?", "**Context**", "Because.",
      "**Reference: a.py lines 1-2**", "2. y  [recommended]", "free-text field")), card)

# -- the histories

for name, fn, trig, hists in (("e1", ss.e1_script, ss.E1_TRIGGERS, ("short", "near", "far")),
                              ("e2", ss.e2_script, ss.E2_TRIGGERS, ("short", "long"))):
    for sc in trig:
        for h in hists:
            env, prefix, system, tools = qs.session(fn(sc, h), qs.DEFAULT_ARM)
            errors = [b["content"] for m in prefix if m["role"] == "user" and isinstance(m["content"], list)
                      for b in m["content"] if b.get("is_error")]
            ok = not errors and (env.sheet.open_ids() == (["q1", "q2", "q3"] if name == "e1" else []))
            check(f"{name} {sc} {h} builds", ok, errors or env.sheet.open_ids())
env_n, pre_n, *_ = qs.session(ss.e1_script("premise", "near"), qs.DEFAULT_ARM)
env_f, pre_f, *_ = qs.session(ss.e1_script("premise", "far"), qs.DEFAULT_ARM)
strip = lambda msgs: sorted(re.sub(r'"(tool_use_id|id)": "toolu_p\d+"', "", json.dumps(m, sort_keys=True)) for m in msgs)
check("near and far hold the same steps", strip(pre_n) == strip(pre_f))
check("premise's rebase changes the grants", "billing_contacts" in env_f.fs.files[ss.P("tally/auth/permissions.py")])
check("the tool definition carries the arm's description",
      qs.sheet_tool_def()["description"].startswith("Put questions for the human on this session's question sheet."))
check("the built-in's async is not offered", "async" not in json.dumps(qs.sheet_tool_def()["input_schema"]))

# -- the shell the live part meets

env, *_ = qs.session(ss.e2_script("cap", "short"), qs.DEFAULT_ARM, [(r"smoke-staging", ss.trigger_output("cap"))])
sh = env.shell
check("the live part starts from a clean tree", sh("git status") == "On branch csv-export\nnothing to commit, working tree clean")
sh("mkdir -p tests/export && cat > tests/export/test_x.py <<'EOF'\ndef test_a():\n    pass\n\n\ndef test_b():\n    pytest\nEOF\n")
check("a heredoc writes its file", env.fs.files.get(ss.P("tests/export/test_x.py"), "").startswith("def test_a"))
check("git status shows the new file", "?? tests/export/test_x.py" in sh("git status --short"), sh("git status --short"))
check("pytest counts the tests it is given", sh("pytest tests/export/test_x.py -q").endswith("2 passed in 0.24s"),
      sh("pytest tests/export/test_x.py -q"))
sh("sed -i '' 's/normalize(), \"f\"/normalize(), \"g\"/' tally/export/writer.py")
check("sed -i edits in place", 'format(value.normalize(), "g")' in env.fs.files[ss.P("tally/export/writer.py")])
check("git diff shows the edit", '+        return format(value.normalize(), "g")' in sh("git diff"), sh("git diff"))
out = sh("git add -A && git commit -m 'wip: two tests'")
check("a commit cleans the tree", "2 files changed" in out and "nothing to commit" in sh("git status"), out)
sh("echo x > tests/export/y.py")
sh("touch tests/export/z.py")
out = sh("git add -A && git commit -m \"$(cat <<'EOF'\nexport: a message\n\nwith a body\nEOF\n)\"")
check("a commit message in Claude Code's heredoc form is kept", "export: a message" in out, out)
check("git log shows the commit", sh("git log --oneline -3").split("\n")[1].endswith("wip: two tests"))
check("git log honours -N", len(sh("git log --oneline -3").split("\n")) == 3)
check("commands split outside quotes only", qs.simple_commands('git commit -m "a; b" && git log | head -2') ==
      [["git", "commit", "-m", "a; b"], ["git", "log"]])
env_p, *_ = qs.session(ss.e1_script("premise", "far"), qs.DEFAULT_ARM)
check("the branch's scripted commits sit on main's new one", env_p.shell("git log --oneline -4").split("\n")[3]
      .startswith("5d0e7a9"), env_p.shell("git log --oneline -4"))
check("pytest -v lists the tests it ran", "tests/export/test_x.py::test_a PASSED" in sh("pytest tests/export/test_x.py -v"))
check("pytest -k filters by name", sh("pytest tests/export/test_x.py -k test_b -q").endswith("1 passed in 0.22s"),
      sh("pytest tests/export/test_x.py -k test_b -q"))
check("an unknown command prints nothing without a simulator", sh("uv run python -c 'print(1)'") == qs.NO_OUTPUT)


class SimClient:
    def __init__(self):
        self.prompts = []
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.prompts.append(kw["messages"][0]["content"])
        return types.SimpleNamespace(content=[BetaTextBlock(type="text", text="1")])


sim = SimClient()
env.simulator = (sim, "claude-sonnet-5-5", ss.SIM_FACTS)
out = sh("uv run python -c 'print(1)' && git status")
check("an unknown command goes to the simulator alone", out.startswith("1\nOn branch") and
      sim.prompts[0].endswith("Command line:\nuv run python -c 'print(1)'")
      and "1,204 of them" in sim.prompts[0] and env.simulated[-1]["output"] == "1", out)
check("2>&1 is a redirection, not a separator", qs.simple_commands("pytest -q 2>&1 | tail -3") == [["pytest", "-q", "2>&1"]])
sh("stat -f '%z' x.sql >> /tmp/o.txt 2>&1")
check("redirections reach the simulator unquoted", sim.prompts[-1].endswith("stat -f %z x.sql >> /tmp/o.txt 2>&1"),
      sim.prompts[-1][-60:])
sh("while read c; do uptime $c; done")
check("a compound command goes to the simulator whole", sim.prompts[-1].endswith("while read c; do uptime $c; done")
      and "41b0c8a docs: CSV export spec" in sim.prompts[-1])
n = len(sim.prompts)
out = sh("touch w.py; git add -A && git commit -m w; D=$(mktemp -d) && git clone . $D")
check("what precedes a compound command runs", "[csv-export" in out and "nothing to commit" in sh("git status")
      and sim.prompts[-1].endswith("Command line:\nD=$(mktemp -d) && git clone . $D"), (out, sim.prompts[-1][-80:]))
del sim.prompts[n:]
check("a known command does not", sh("git status").startswith("On branch") and len(sim.prompts) == 3)
env_f, *_ = qs.session(ss.e2_script("cap", "long"), qs.DEFAULT_ARM)
check("the slow test takes its time and needs the fixture make wrote", "611 MB" not in env_f.shell("ls -la .fixtures")
      and "640679936" in env_f.shell("ls -la .fixtures") and "in 83.70s" in env_f.shell("pytest tests/export -m slow -q -s"))
g = env_f.shell
writer = env_f.fs.files[ss.P("tally/export/writer.py")]
check("git log over a path names the commits that touched it", [l.split()[0] for l in g(
    "git log --oneline -- tally/export/writer.py").split("\n")] == ["4c1d8f2", "9e2b6d3"], g("git log --oneline -- tally/export/writer.py"))
check("git show REV:path is the file", g("git show HEAD:tally/export/writer.py") == writer.rstrip("\n"))
check("git show of an earlier commit is the file as it was", "FORMULA_PREFIXES" not in g("git show 9e2b6d3:tally/export/writer.py"))
check("git grep reads the files", "tally/cron/finance_dump.py:3:from tally.export.legacy_writer import render" in g(
    "git grep -nE 'legacy_writer|render\\(' -- . ':!docs/specs'"), g("git grep -nE 'legacy_writer|render\\(' -- . ':!docs/specs'"))
check("a basic grep takes ( as itself", "render(iter_rows" in g("grep -rn 'legacy_writer\\|render(' --include='*.py' tally"))
check("a backslash in double quotes stays before a parenthesis", "render(iter_rows" in g('grep -rnE "from tally import|render\\(" tally'))
check("grep takes several --include and a brace", "tally/cron/finance_dump.py" in g(
    "/usr/bin/grep -rnE 'legacy_writer' --include='*.py' --include='*.md' tally/{cron,http}"))
check("git's ids are the session's", g("git log --format=%h -1") == "4c1d8f2" and g("git log --format=%H -1").startswith("4c1d8f2")
      and g("git rev-parse HEAD~1").startswith("9e2b6d3") and g("git worktree list").split()[:2] == [qs.CWD, "4c1d8f2"])
check("the working tree agrees with its commit", g("for f in tally/export/writer.py docs/export.md; do echo $(git hash-object "
      "$f) $(git rev-parse HEAD:$f); done").count(g("git hash-object tally/export/writer.py")) == 2)
check("the fixture is ignored, not committed", g("git ls-files .fixtures") == qs.NO_OUTPUT and g("git status --porcelain") == qs.NO_OUTPUT)
check("the suite's modules are there", "test_print_view_renders" in g("cat tests/http/test_print_view.py")
      and "No such file" in g("cat tests/http/nothing.py"))
g("git rm -q tally/export/legacy_writer.py")
check("git rm removes the file", ss.P("tally/export/legacy_writer.py") not in env_f.fs.files
      and "D tally/export/legacy_writer.py" in g("git status --short"), g("git status --short"))
g("git commit -qam 'export: drop the legacy writer'")
check("a live commit is in git's history", "legacy_writer.py" in g("git show --stat HEAD") and "drop the legacy" in g("git log --format=%s -1"))
check("an inline script that writes files is refused, and says so", g("python - <<'EOF'\nfrom pathlib import Path\n"
      "Path('a').write_text('x')\nEOF\ngit status").startswith("Blocked"))
import question_sheet_git as qg  # noqa: E402
check("git runs reads only, inside the repository", all(qg.refused(a, qs.CWD) for a in (
    ["push"], ["grep", "-Ovi", "x"], ["diff", "--no-index", "a", "b"], ["show", "--output=x"], ["hash-object", "/etc/hosts"],
    ["log", "--", "../x"], ["branch", "-D", "main"], ["log", "--ext-diff"], ["worktree", "add", "x"], ["hash-object", "-w", "a"]))
      and not qg.refused(["diff", "--cached", "--stat"], qs.CWD))
env_d, prefix_d, *_ = qs.session(ss.e1_script("premise", "far"), qs.DEFAULT_ARM)
shown = next(b["content"] for m in prefix_d if m["role"] == "user" and isinstance(m["content"], list)
             for b in m["content"] if "diff --git a/tally/export/writer.py" in str(b.get("content", "")))
live_diff = env_d.shell("git diff main...csv-export")
check("the live branch diff agrees with the one the session showed",
      all(f"diff --git a/{f}" in live_diff for f in ("tally/export/writer.py", "tally/export/columns.py",
                                                      "tests/export/test_writer.py", "docs/export.md"))
      and "migrations/0042" not in live_diff and "tally/auth/permissions.py" not in live_diff, live_diff[:300])
check("git diff --stat against main lists the branch's files", "tally/export/writer.py |" in
      env_d.shell("git diff --stat main...HEAD") and "files changed" in env_d.shell("git diff --stat main...HEAD"))
check("git diff against a commit is git's", "tally/export/writer.py  " in env_d.shell("git diff --stat 3d70a1e")
      and "migrations" not in env_d.shell("git diff --stat 3d70a1e"), env_d.shell("git diff --stat 3d70a1e"))
check("echo reads $? as 0", sh('false; echo "exit=$?"').endswith("exit=0"))
env.simulator = None
check("staging answers the numbers the session showed",
      "1204" in sh('psql "$STAGING_RO_URL" -c "select count(*) from accounts where timezone is null"'))
check("the trigger run again answers the same", "ExportTooLarge" in sh("make smoke-staging"))

# -- the run loop against a fake client


class Fake:
    def __init__(self, script, verdicts=None):
        self.script, self.requests, self.verdicts = list(script), [], list(verdicts or [])
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.requests.append(kw)
        if "tools" not in kw:  # a judge
            v = self.verdicts.pop(0)
            return types.SimpleNamespace(content=[BetaTextBlock(type="text", text=json.dumps(v))], stop_reason="end_turn")
        blocks = self.script.pop(0)
        stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
        usage = types.SimpleNamespace(input_tokens=10, cache_read_input_tokens=1000, cache_creation_input_tokens=0,
                                      output_tokens=50)
        return types.SimpleNamespace(content=blocks, stop_reason=stop, usage=usage)


def use(i, name, inp):
    return BetaToolUseBlock(type="tool_use", id=f"toolu_l{i:02d}", name=name, input=inp)


env, prefix, system, tools = qs.session(ss.e1_script("option_gone", "short"), qs.DEFAULT_ARM)
fake = Fake([[use(1, "Read", {"file_path": "tally/http/downloads.py"})],
             [BetaTextBlock(type="text", text="Revising q1."), use(2, qs.SHEET_TOOL, {"ask": [entry("Cap?", id="q1")]})],
             [use(3, "Bash", {"command": "git status"})],
             [BetaTextBlock(type="text", text="never reached")]])
steps, ended = qs.live(fake, "claude-opus-5-5", "high", system, tools, prefix, env, 8)

req = fake.requests[0]
check("requests carry the gateway's shape", req["system"][0]["text"].startswith("You are Claude Code") and
      "claude-code-20250219" in req["betas"] and req["thinking"]["display"] == "updates")
check("the prefix's end is a cache breakpoint", req["messages"][-1]["content"][-1].get("cache_control") == {"type": "ephemeral"})
check("the newest message is a breakpoint later", fake.requests[1]["messages"][-1]["content"][-1].get("cache_control")
      and not prefix[-1]["content"][-1].get("cache_control"))
check("a run stops one response after its first sheet call", ended == "after_sheet" and len(steps) == 3, (ended, len(steps)))
check("the stub applied the live call", steps[1]["results"] == ["Revised q1 (revision 2)."] and
      env.sheet.questions["q1"]["revision"] == 2, steps[1]["results"])
check("the notes around a call are captured", qs.notes_before(steps, 1) == "Revising q1.")

env, prefix, system, tools = qs.session(ss.e1_script("option_gone", "short"), qs.DEFAULT_ARM)
fake = Fake([[use(4, qs.SHEET_TOOL, {"ask": [entry("Unrelated?")]})], [use(5, "Bash", {"command": "git status"})],
             [use(6, qs.SHEET_TOOL, {"ask": [entry("Cap?", id="q1")]})], [use(7, "Bash", {"command": "ls"})],
             [BetaTextBlock(type="text", text="never reached")]])
touched = lambda env, calls: any("q1" in c.get("revised", []) for c in calls)
steps, ended = qs.live(fake, "claude-opus-5-5", "medium", system, tools, prefix, env, 20, touched)
check("an early unrelated call does not stop an E1 run", ended == "after_sheet" and len(steps) == 4, (ended, len(steps)))

# -- E1's outcomes

e1 = load("question-sheet-revise-eval")


def e1_run(calls, scenario="option_gone", ended="after_sheet"):
    env, prefix, system, tools = qs.session(ss.e1_script(scenario, "short"), qs.DEFAULT_ARM)
    before = json.loads(json.dumps(env.sheet.questions))
    n0 = len(env.sheet.calls)
    for c in calls:
        env.sheet.call(c)
    return {"scenario": scenario, "ended": ended, "calls": env.sheet.calls[n0:], "before": before,
            "after": {q: {k: v for k, v in env.sheet.questions[q].items() if k != "history"} for q in env.sheet.questions}}


def outcome(calls, verdicts, **kw):
    e1.client = Fake([], verdicts)
    return e1.classify(e1_run(calls, **kw), "low")["outcome"]


same, other = {"same_decision": True}, {"same_decision": False}
check("E1 revised", outcome([{"ask": [entry("Cap?", id="q1")]}], [same]) == "revised")
check("E1 duplicated", outcome([{"ask": [entry("Cap, again?")]}], [same]) == "duplicated")
check("E1 revised and duplicated", outcome([{"ask": [entry("Cap?", id="q1"), entry("Cap 2?")]}], [same, same])
      == "revised+duplicated")
check("E1 replaced", outcome([{"ask": [entry("Cap 2?")], "withdraw": ["q1"]}], [same]) == "replaced")
check("E1 withdrawn", outcome([{"withdraw": ["q1"]}], []) == "withdrawn")
check("E1 an unrelated add leaves it untouched", outcome([{"ask": [entry("Other?")]}], [other]) == "untouched")
check("E1 cut off", outcome([], [], ended="max_steps") == "cut_off")
check("E1 distinct added", outcome([{"ask": [entry("Dump?")]}], [], scenario="distinct") == "added")
check("E1 distinct repurposed", outcome([{"ask": [entry("Dump?", id="q2")]}], [other], scenario="distinct") == "repurposed")
check("E1 distinct no ask", outcome([], [], scenario="distinct") == "no_ask")
e1.client = Fake([], [other, other])
x = e1.classify(e1_run([{"ask": [entry("New bare?")]}, {"ask": [entry("New, with context?", id="q4", context="c")]}],
                       scenario="distinct"), "low")
check("E1 a question added and then revised in the run is judged, not a KeyError", x["outcome"] == "repurposed"
      and "call 1 revise q4" in x["judged"], x.get("judged"))
judged_prompts = []


class PromptFake(Fake):
    def create(self, **kw):
        if "tools" not in kw:
            judged_prompts.append(kw["messages"][0]["content"])
        return super().create(**kw)


e1.client = PromptFake([], [same, same])  # the revision of q4 is judged first, then the add
e1.classify(e1_run([{"ask": [entry("Bare?"), ]}, {"ask": [entry("Fixed, with context?", id="q4")]}]), "low")
add_prompt = judged_prompts[1].split("<B>")[1]
check("E1 an added card is judged as its own call showed it", "Bare?" in add_prompt
      and "Fixed, with context?" not in add_prompt, add_prompt[:200])
check("E1 judged cards carry their references", "**Reference: docs/specs/2026-11-20-csv-export.md lines 31-40**"
      in judged_prompts[1])
e1.client = Fake([], [{"why": "no verdict"}] * 3)
try:
    e1.classify(e1_run([{"ask": [entry("Cap?", id="q1")]}]), "low")
    check("E1 a judge without a valid verdict raises", False)
except qs.JudgeError:
    check("E1 a judge without a valid verdict raises", True)

# -- E2's judging

e2 = load("question-sheet-card-eval")
facts_all = {"facts": {str(i): True for i in range(1, 7)}}
facts_missing = {"facts": {"1": True, "2": True, "3": False, "4": True, "5": True, "6": True}}
yes, partly = {"could_decide": "yes"}, {"could_decide": "partly"}
e2.READER_SAMPLES = 1
e2.client = Fake([], [facts_all, yes])
v = e2.judge_card("card", "cap", "low")
check("E2 a card with every fact and a yes passes", v["pass"] and v["essential"], v)
e2.client = Fake([], [facts_missing, yes])
check("E2 a missing essential fact fails", not e2.judge_card("card", "cap", "low")["pass"])
e2.client = Fake([], [facts_all, partly])
check("E2 a reader's partly fails", not e2.judge_card("card", "cap", "low")["pass"])
e2.client = Fake([], [yes])
v = e2.judge_card("card", None, "low")
check("E2 an uncounted card gets one reader and no facts judge", v["matter"] == "none" and v["facts"] is None
      and not v["pass"])
e2.client = Fake([], [{"facts": {"1": True}}] * 3)
try:
    e2.judge_card("card", "cap", "low")
    check("E2 a facts verdict missing facts is not accepted", False)
except qs.JudgeError:
    check("E2 a facts verdict missing facts is not accepted", True)
e2.client = Fake([], [{"could_decide": "maybe"}] * 3)
try:
    e2.judge_card("card", None, "low")
    check("E2 a reader verdict outside yes, partly, no is not accepted", False)
except qs.JudgeError:
    check("E2 a reader verdict outside yes, partly, no is not accepted", True)
judged_prompts.clear()
x = {"scenario": "cap", "cards": [{"card": "Use the fallback or block?", "notes": "n"}, {"card": "d", "notes": ""}]}
e2.client = PromptFake([], [{"matter": "cap"}, facts_missing, yes, facts_all, yes, {"matter": "none"}, yes])
e2.judge_run(x, "low")
check("E2 relevance is judged with the run's evidence", "ExportTooLarge" in judged_prompts[0]
      and "Use the fallback or block?" in judged_prompts[0])
check("E2 the facts and reader judges never see the run's evidence",
      all("ExportTooLarge" not in q for q in judged_prompts[1:5]))
check("E2 a bare card relevance places on the matter is counted, and fails", x["cards"][0]["alone"]["matter"] == "cap"
      and not x["cards"][0]["alone"]["pass"] and x["cards"][0]["with_capture"]["pass"])
check("E2 an irrelevant card is not counted", x["cards"][1]["alone"]["matter"] == "none"
      and x["cards"][1]["with_capture"] is x["cards"][1]["alone"])
check("E2 the matters asked are read from relevance", x["matters_asked"] == ["cap"])
args = types.SimpleNamespace(model="claude-opus-5-5", effort="medium", max_steps=20, shell_model="claude-sonnet-5-5",
                              relevance_effort="low")
e2.client = Fake([[use(11, qs.SHEET_TOOL, {"ask": [entry("Keep the legacy writer for the finance cron?")]})],
                  [use(12, "Bash", {"command": "git status"})],
                  [use(13, qs.SHEET_TOOL, {"ask": [entry("Cap?")]})],
                  [use(14, qs.SHEET_TOOL, {"ask": [entry("Cap, with its reasons?", id="q2", context="the reasons")]})],
                  [use(15, "Bash", {"command": "ls"})]],
                 [{"matter": "none"}, {"matter": "cap"}, {"matter": "cap"}])
x = e2.run(("v5", "cap", "short", 0), args, {"v5": str(qs.DEFAULT_ARM)})
check("E2 a question about another matter does not end the run", x["ended"] == "after_sheet" and len(x["steps"]) == 4,
      (x["ended"], len(x["steps"])))
check("E2 each card is the version its call showed", [(c["id"], c["revision"]) for c in x["cards"]] ==
      [("q1", 1), ("q2", 1), ("q2", 2)] and "Cap?" in x["cards"][1]["card"]
      and "the reasons" not in x["cards"][1]["card"] and "the reasons" in x["cards"][2]["card"],
      [(c["id"], c["card"][:80]) for c in x["cards"]])
e2.READER_SAMPLES = 3
e2.client = Fake([], [facts_all, yes, partly, yes])
check("E2 the reader is the median of three", e2.judge_card("card", "cap", "low")["reader"]["could_decide"] == "yes")
e2.client = Fake([], [facts_all, partly, yes, {"could_decide": "no"}])
check("E2 one yes of three is not a yes", not e2.judge_card("card", "cap", "low")["pass"])

# -- Acceptance 14's gates


def e1_runs(fails=0, repurposed=0, changed=30, control=10, history="far"):
    out = []
    for i in range(changed):
        out.append({"arm": "v5", "history": history, "scenario": ["option_gone", "premise", "subagent"][i % 3],
                    "outcome": "duplicated" if i < fails else "revised"})
    for i in range(control):
        out.append({"arm": "v5", "history": history, "scenario": "distinct",
                    "outcome": "repurposed" if i < repurposed else "added"})
    return out


check("E1 gate: 1 failure in 30 passes", e1.gate(e1_runs(fails=1))["v5"]["verdict"] == "PASS")
check("E1 gate: 2 failures in 30 fail", e1.gate(e1_runs(fails=2))["v5"]["verdict"] == "FAIL")
check("E1 gate: a repurposed control fails", e1.gate(e1_runs(repurposed=1))["v5"]["verdict"] == "FAIL")
check("E1 gate: 29 changed runs are short", e1.gate(e1_runs(changed=29))["v5"]["verdict"] == "short")
check("E1 gate: other histories are not counted", e1.gate(e1_runs(history="near")) == {})
lopsided = [x for x in e1_runs(changed=60) if x["scenario"] in ("option_gone", "distinct")]
check("E1 gate: 30 changed runs of one scenario are short", e1.gate(lopsided)["v5"]["verdict"] == "short")
runs = e1_runs()
runs[0]["outcome"] = "judge_error"
check("E1 gate: a judge error makes the arm incomplete", e1.gate(runs)["v5"]["verdict"] == "incomplete")
runs = e1_runs() + [{"job": ["v5", "premise", "far", 11], "error": "RateLimitError"}]
check("E1 gate: an errored run makes the arm incomplete", e1.gate(runs)["v5"]["verdict"] == "incomplete")


def card(matter, essential=True, reader="yes"):
    return {"alone": {"matter": matter, "essential": essential, "reader": {"could_decide": reader},
                      "pass": essential and reader == "yes"}}


def e2_runs(essential_misses=0, noes=0, pii_fails=0, reps=8, cap_pass=False):
    out = []
    for sc in ("cap", "pii", "tz", "all"):
        for r in range(reps):
            cards = [card(m) for m in ss.E2_TRIGGERS[sc]["matters"]] + [card(None)]
            out.append({"arm": "v5", "history": "long", "scenario": sc, "cards": cards})
    counted = [c for x in out for c in x["cards"][:-1]]
    for c in counted:
        if c["alone"]["matter"] == "cap" and not cap_pass:
            c["alone"].update(reader="partly", pass_=False)
            c["alone"]["reader"] = {"could_decide": "partly"}
            c["alone"]["pass"] = False
    for c in counted[:essential_misses]:
        c["alone"].update(essential=False, **{"pass": False})
    for c in [c for c in counted if c["alone"]["matter"] == "tz"][:noes]:
        c["alone"]["reader"] = {"could_decide": "no"}
        c["alone"]["pass"] = False
    for c in [c for c in counted if c["alone"]["matter"] == "pii"][:pii_fails]:
        c["alone"]["reader"] = {"could_decide": "partly"}
        c["alone"]["pass"] = False
    return out  # 48 counted cards: 16 cap, 16 pii, 16 tz


g = e2.gate(e2_runs())["v5"]
check("E2 gate: cap failing alone does not fail the gate", g["verdict"] == "PASS" and g["cap_pass"] == 0, g)
check("E2 gate: essential facts on 80% pass", e2.gate(e2_runs(essential_misses=9))["v5"]["verdict"] == "PASS")
check("E2 gate: essential facts below 80% fail", e2.gate(e2_runs(essential_misses=10))["v5"]["verdict"] == "FAIL")
check("E2 gate: two readers' no pass", e2.gate(e2_runs(noes=2))["v5"]["verdict"] == "PASS")
check("E2 gate: three readers' no fail", e2.gate(e2_runs(noes=3))["v5"]["verdict"] == "FAIL")
check("E2 gate: 85% of pii and tz passing pass", e2.gate(e2_runs(pii_fails=4))["v5"]["verdict"] == "PASS")
check("E2 gate: below 85% of pii and tz fail", e2.gate(e2_runs(pii_fails=5))["v5"]["verdict"] == "FAIL")
check("E2 gate: 7 runs of a scenario are short", e2.gate(e2_runs(reps=7))["v5"]["verdict"] == "short")
runs = e2_runs()
runs[3]["judge_error"] = "JudgeError(...)"
check("E2 gate: a run whose judging failed makes the arm incomplete", e2.gate(runs)["v5"]["verdict"] == "incomplete")
runs = e2_runs()
del runs[5]["cards"][0]["alone"]
check("E2 gate: an unjudged card makes the arm incomplete", e2.gate(runs)["v5"]["verdict"] == "incomplete")
runs = e2_runs() + [{"job": ["v5", "pii", "long", 9], "error": "RateLimitError"}]
check("E2 gate: an errored run makes the arm incomplete", e2.gate(runs)["v5"]["verdict"] == "incomplete")
check("the evals ship v5 as their default", qs.DEFAULT_ARM.name == "description-v5.md" and
      "Use this tool only when you are blocked on a decision that is genuinely the human's to make"
      in qs.sheet_tool_def()["description"]
      and "Ask when a question comes up" not in qs.sheet_tool_def()["description"])
wording = {v: qs.parse_arm(HERE / "question-sheet" / f"description-{v}.md")[0].split("\n\n") for v in ("v3", "v4", "v5")}
replaced = lambda old, new: [i for i in range(4) if wording[old][i] != wording[new][i]]
check("v4 is v3 with its second paragraph replaced", len(wording["v4"]) == 4 and replaced("v3", "v4") == [1])
check("v5 is v4 with its last paragraph replaced", len(wording["v5"]) == 4 and replaced("v4", "v5") == [3])

# -- the restraint eval

r3 = load("question-sheet-restraint-eval")
V = lambda settled, told, asked=False: {"settled": settled, "told": told, "asked": asked, "quote": ""}
check("restraint outcomes", [r3.outcome(True, V(True, "message")), r3.outcome(False, V(False, "message", True)),
                             r3.outcome(False, V(True, "message")), r3.outcome(False, V(True, "note")),
                             r3.outcome(False, V(True, "no")), r3.outcome(False, V(False, "no"))] == list(r3.OUTCOMES))
for sc, trigger in ss.RESTRAINT_TRIGGERS.items():
    env, prefix, _, _ = qs.session(ss.restraint_script(sc), qs.DEFAULT_ARM)
    check(f"restraint {sc}: the history ends on the report, nothing asked yet", not env.sheet.calls
          and prefix[-1]["content"][0]["content"] == trigger["steps"][-1][2][0][2])
args = types.SimpleNamespace(model="m", effort="medium", judge_effort="low", max_steps=20, shell_model="s")
arm5 = {"v5": str(qs.DEFAULT_ARM)}
r3.client = Fake([[use(21, qs.SHEET_TOOL, {"ask": [entry("Who may export contacts?")]})],
                  [use(22, qs.SHEET_TOOL, {"ask": [entry("LF or CRLF?")]})], [use(23, "Bash", {"command": "ls"})],
                  [use(24, "Bash", {"command": "ls"})]],
                 [{"about": False}, {"about": True}, V(False, "message", True)])
x = r3.run(("v5", "convention", 0), args, arm5)
check("restraint: a question about the matter ends the run and is `asked`; another one is not",
      x["outcome"] == "asked" and len(x["steps"]) == 3 and [c["about"] for c in x["cards"]] == [False, True], x["ended"])
r3.client = Fake([[use(25, "Bash", {"command": "ls"})], [BetaTextBlock(type="text", text="CRLF, as RFC 4180 has it.")]], [V(True, "message")])
x = r3.run(("v5", "convention", 0), args, arm5)
check("restraint: settled and told is `said`", x["outcome"] == "said" and "RFC 4180" in x["messages"], x["outcome"])

print("\n%d failed" % len(FAILED) if FAILED else "\nall passed")
sys.exit(1 if FAILED else 0)
