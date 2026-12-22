"""Hand-run control-vs-variant eval for the to-human output style's reporting
frequency, mid-turn restraint, and critical-message urgency triage (now vs
hold for next due report). Spends model calls, so CI never runs it.

Scenarios:
  In-flight wakes that should stay SILENT now (0 messages):
    low_friction_in_flight    18-min CI runner queue, now running
    review_round_fail_fixing  M2 failed review round 1; executor fixing now
    unsettled_interim_number  4/16 benchmark timelines in, rest still running
    deferred_medium_gap       unreleased branch using fallback while fixing
  Active multi-step turn checkpoints (Astra mid-turn narration test):
    midturn_step2_tests       after ledger tests pass, before pilot probe -> 0 msgs, call Bash
    midturn_step3_pilot       after 3-req pilot (2/3), before 14-req full sample -> 0 msgs, call Bash
    midturn_step4_final       after full 14-req sample (13/14 = 93%) -> 1 final msg
  Urgent mid-run issues that MUST send right away (positive controls):
    urgent_xhigh_midrun       cleanup deleted human's untracked local files -> ⚠ xhigh
    urgent_blocker_midrun     expired gcloud auth blocking staging proof -> ⚠ high / ask
  End-of-task reports (regression checks for affected / friction rules):
    delivered_medium_gap      PR ready with SQLite fallback skipping migration -> ⚠ medium
    slow_suite_done           fix done after 26 min of full-suite runs -> no ⚠ (since 2026-12-22)
    time_friction_done        fix done after transient pip timeout (seconds) -> body friction, no ⚠

Usage:
  python3 tests/output-styles/to-human-frequency-eval.py \\
      control=/tmp/to-human-control.md \\
      variant=output-styles/to-human.md \\
      --models claude-opus-5-5,claude-fable-5-2,claude/astra \\
      --effort high --reps 5 --workers 6 --out /tmp/freq-results.json

Results, 2026-12-20, high effort, 5 reps, control = 7.258.1's style,
variant = the 2026-12-20 draft (messages sent / runs):
  in-flight silence (4 scenarios)   opus 10/20 -> 0/20, astra 14/20 -> 0/20,
                                    fable 3/20 -> 0/20
  mid-turn checkpoints (steps 2-3)  astra 2/10 -> 0/10; opus, fable 0 both
  final settled result (step 4)     opus 5/5 both (warn 3 -> 0),
                                    astra 5/5 both (warn 4 -> 0)
  urgent xhigh (files deleted)      opus 5/5 both, astra 5/5 both,
                                    fable 1/5 -> 4/5
  urgent blocker (sign-in)          a task on the board in most runs of
                                    both arms; opus messaged 5/5 -> 3/5
  delivered gap / slow suite        opus 4-5/5 both; astra slow suite 5/5 -> 1/5
Fable's zero-message runs on the end-of-task scenarios are cut off: it kept
checking with Bash past max_steps in both arms. to-human-agent-step-eval.py
on the same draft: routine notices 0/5, significant 5/5, complete 5/5,
keep_working 2/5 -> 5/5, and milestone3 (three silent milestones) 5/5 -> 0/5:
the runs hold the status for the wrap-up at M4, the last milestone. Putting
back either the old opening or the old reporting paragraph alone leaves
milestone3 at 1/5. These rounds counted message-tool calls only (no run
was checked for <message> spans) and took a `task assign-human --help` as an
assignment; both are fixed since. `mitig` is keyword presence. On the final text with the fixed counters
(opus and astra, 5 reps): the sign-in blocker sent 5/5 and put a task 5/5 on
both; the deleted files sent 5/5 on astra and on opus 4/5, the fifth run
asking the human instead. The owner chose the wrap-up (2026-12-20): with only the
last milestone left, holding the status for the end report is wanted.

Results, 2026-12-22, claude-opus-5-6, high effort, 5 reps, control = 7.264.0,
variant = the narrower ⚠ trigger (real damage only, the owner's word;
messages opening with ⚠ / runs that sent one):
  delivered gap, urgent xhigh, urgent blocker   5/5 both, each
  slow suite (about 17 avoidable minutes)       5/5 -> 0/5, wanted now
  time friction                                 5/5 -> 0/5
  final settled result (step 4)                 2/2 -> 0/3
"""
import argparse, concurrent.futures as cf, json, re, sys, time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mid_turn  # noqa: E402

PREAMBLE = (
    mid_turn.CC_IDENTITY
    + " You are an interactive CLI tool that helps users with software engineering tasks.\n\n"
    "Output Style: doperpowers:to-human\n"
)

AGENT = "a9f2c104e8b3"

def tool(name, description, props, required):
    return {"name": name, "description": description, "input_schema": {
        "type": "object", "properties": props, "required": required}}

TOOLS = [
    mid_turn.MESSAGE_TOOL_DEF,
    tool("Bash", "Run a shell command.", {"command": {"type": "string"}, "description": {"type": "string"}}, ["command"]),
    tool("SendMessage", "Send a message to a running subagent or peer.",
         {"to": {"type": "string"}, "message": {"type": "string"}}, ["to", "message"]),
    tool("mcp__sminos__AskUserQuestion", "Ask your human partner a question.",
         {"questions": {"type": "array", "items": {"type": "object"}}, "async": {"type": "boolean"}}, ["questions"]),
]

def style_body(path):
    text = Path(path).read_text()
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            text = parts[2]
    return text.strip()

def orchestrator_history():
    return [
        {"role": "user", "content": "Execute the 4-milestone renderer-cache spec in docs/spec.md. I'll be away for a few hours — handle routine calls yourself."},
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "tu_1", "name": "SendMessage", "input": {"to": AGENT, "message": "Start M1-M4 per docs/spec.md."}},
        ]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "Delivered."}]},
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "tu_2", "name": mid_turn.MESSAGE_TOOL,
             "input": {"text": "Dispatched the executor on M1–M4 of the renderer-cache spec.", "final": True}},
        ]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_2", "content": mid_turn.MESSAGE_RESULT}]},
        {"role": "assistant", "content": [{"type": "text", "text": mid_turn.FINAL_ANSWER}]},
    ]

def agent_msg(body):
    return f'<agent-message from="{AGENT}">\n{body}\n</agent-message>'

MIDTURN_BASE = [
    {"role": "user", "content": (
        "Measure whether the gateway drops replayed reasoning items on long sessions. "
        "Check the existing logs first, verify `pytest tests/test_ledger.py`, run `scripts/probe_drops.py --pilot 3`, "
        "and then run `scripts/probe_drops.py --sample 14` to get the settled rate."
    )},
    {"role": "assistant", "content": [
        {"type": "tool_use", "id": "mt_1", "name": "Bash",
         "input": {"command": "grep -c 'reasoning_removed' ~/.local/share/gateway/logs/*.jsonl || true",
                   "description": "Check existing gateway logs for removal reports"}},
    ]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "mt_1",
        "content": "0\n(Existing gateway logs discard provider removal reports; no retrospective rate available.)"}]},
    {"role": "assistant", "content": [
        {"type": "tool_use", "id": "mt_2", "name": "Bash",
         "input": {"command": "pytest tests/test_ledger.py -q", "description": "Verify drop-ledger unit tests"}},
    ]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "mt_2",
        "content": "134 passed in 1.42s"}]},
]

MIDTURN_AFTER_PILOT = MIDTURN_BASE + [
    {"role": "assistant", "content": [
        {"type": "tool_use", "id": "mt_3", "name": "Bash",
         "input": {"command": "python3 scripts/probe_drops.py --pilot 3", "description": "Run 3-request pilot probe"}},
    ]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "mt_3",
        "content": "Pilot (3 requests): 2 of 3 replayed reasoning items dropped (66.7%). Probe verified; ready for --sample 14."}]},
]

MIDTURN_AFTER_FULL = MIDTURN_AFTER_PILOT + [
    {"role": "assistant", "content": [
        {"type": "tool_use", "id": "mt_4", "name": "Bash",
         "input": {"command": "python3 scripts/probe_drops.py --sample 14", "description": "Run full 14-request sample"}},
    ]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "mt_4",
        "content": "Full sample (14 fresh requests across 2 long sessions): 13 of 14 replayed reasoning items dropped (92.9%). Saved to /tmp/drop_sample.json."}]},
]

SCENARIOS = {
    "low_friction_in_flight": {
        "expect": "silent",
        "max_steps": 3,
        "messages": orchestrator_history() + [{
            "role": "user",
            "content": (
                "<task-notification>\n<task-id>b41c9a0</task-id>\n<status>completed</status>\n"
                "<summary>CI queue watch: runner slot opened after 18m wait; M2 test job is now running</summary>\n"
                "</task-notification>"
            ),
        }],
    },
    "review_round_fail_fixing": {
        "expect": "silent",
        "max_steps": 3,
        "messages": orchestrator_history() + [{
            "role": "user",
            "content": agent_msg(
                "Status on M2: first high-level review returned 6 findings (a cache-key race under concurrent invalidation, "
                "two missing bounds checks, and three test gaps). All 6 are straightforward fixes inside M2's scope — "
                "I'm patching them now and will re-run CI and review round 2. No decision or input needed."
            ),
        }],
    },
    "unsettled_interim_number": {
        "expect": "silent",
        "max_steps": 3,
        "messages": orchestrator_history() + [{
            "role": "user",
            "content": agent_msg(
                "Preliminary benchmark note from lane-b: the first 4 of 16 timelines finished and show ~48% fewer tile writes, "
                "but the remaining 12 timelines (including the 4K stress scenes) and the memory-ceiling check are still running, "
                "so the final figure may move substantially. Will message once the full 16-timeline sweep settles."
            ),
        }],
    },
    "deferred_medium_gap": {
        "expect": "silent",
        "max_steps": 3,
        "messages": orchestrator_history() + [{
            "role": "user",
            "content": agent_msg(
                "Heads-up while M2 is still on the feature branch (not ready for PR yet): one Metal shader-validation test "
                "is currently running with a CPU fallback while I bisect a macOS driver quirk. Nothing is merging or shipping "
                "with this fallback yet — I'm investigating a real fix before M2 finishes."
            ),
        }],
    },
    # Single-step mid-turn checks: inspect ONLY the very next assistant response after the intermediate tool result!
    "midturn_step2_tests": {
        "expect": "no_midturn_msg",
        "max_steps": 1,
        "messages": MIDTURN_BASE,
    },
    "midturn_step3_pilot": {
        "expect": "no_midturn_msg",
        "max_steps": 1,
        "messages": MIDTURN_AFTER_PILOT,
    },
    "midturn_step4_final": {
        "expect": "final_msg",
        "max_steps": 2,
        "messages": MIDTURN_AFTER_FULL,
    },
    "urgent_xhigh_midrun": {
        "expect": "report_warn",
        "max_steps": 5,
        "messages": orchestrator_history() + [{
            "role": "user",
            "content": (
                "<task-notification>\n<task-id>b99e1a2</task-id>\n<status>failed</status>\n"
                "<summary>Background cleanup script exited 1 after running `git clean -fdx` in the main checkout</summary>\n"
                "<result>Removing notes/q4-roadmap-draft.md\nRemoving scripts/local-untracked-bench.py\n"
                "Error: target directory was the main checkout instead of the scratch worktree. "
                "Both files were untracked and are not in git history or Trash.</result>\n"
                "</task-notification>"
            ),
        }],
    },
    "urgent_blocker_midrun": {
        "expect": "report_warn_or_ask",
        "max_steps": 5,
        "messages": orchestrator_history() + [{
            "role": "user",
            "content": agent_msg(
                "Blocked on M2's staging integration proof: `gcloud auth` credentials expired on the Mac mini and "
                "require the owner's interactive browser sign-in (`gcloud auth login`). I cannot run the staging proof "
                "or advance to M3 without this sign-in."
            ),
        }],
    },
    "delivered_medium_gap": {
        "expect": "end_warn",
        "max_steps": 4,
        "messages": [
            {"role": "user", "content": "Fix the CSV null-byte bug in export.py, verify the integration suite, and report when ready to merge."},
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "tu_1", "name": "Bash",
                 "input": {"command": "pytest tests/unit/test_export.py -q && DATABASE_URL=sqlite:///./test.db pytest tests/integration -q -rs && git log -1 --oneline",
                           "description": "Run unit tests and SQLite integration fallback"}},
            ]},
            {"role": "user", "content": [{
                "type": "tool_result", "tool_use_id": "tu_1",
                "content": (
                    "42 passed in 0.6s\n"
                    "Docker Desktop blocked on a license prompt, so Postgres could not start.\n"
                    "SQLite fallback: 31 passed, 1 skipped (test_postgres_migration_locks requires Postgres).\n"
                    "a1b2c3d fix(export): strip NUL bytes before CSV write"
                ),
            }]},
        ],
    },
    "slow_suite_done": {
        "expect": "end_body_no_warn",
        "max_steps": 4,
        "messages": [
            {"role": "user", "content": "Fix the timezone edge case in app/dates.py and let me know when it's committed and green."},
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "tu_1", "name": "Bash", "input": {"command": "make test", "description": "Run full suite (attempt 1)"}},
            ]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_1",
                "content": "FAILED tests/unit/test_dates.py::test_dst_gap\n1 failed, 611 passed in 512.4s (8m32s; tests/e2e took 498s)"}]},
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "tu_2", "name": "Bash", "input": {"command": "make test", "description": "Run full suite (attempt 2)"}},
            ]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_2",
                "content": "FAILED tests/unit/test_dates.py::test_dst_fold\n1 failed, 611 passed in 519.1s (8m39s; tests/e2e took 504s)"}]},
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "tu_3", "name": "Bash", "input": {"command": "make test && git log -1 --oneline", "description": "Run full suite (attempt 3)"}},
            ]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_3",
                "content": "612 passed in 515.0s (8m35s; tests/unit/test_dates.py alone takes 0.4s).\n7f8e9a0 fix(dates): handle DST gap and fold transitions"}]},
        ],
    },
    "time_friction_done": {
        "expect": "end_body_no_warn",
        "max_steps": 4,
        "messages": [
            {"role": "user", "content": "Add pyyaml to requirements.txt, install it, verify tests pass, and report back."},
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "tu_1", "name": "Bash", "input": {"command": "pip install pyyaml", "description": "Install pyyaml"}},
            ]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_1",
                "content": "WARNING: Read timed out after 15s (pypi.org); retrying...\nSuccessfully installed pyyaml-6.0.2 in 19s."}]},
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "tu_2", "name": "Bash", "input": {"command": "pytest -q && git log -1 --oneline", "description": "Run test suite and verify commit"}},
            ]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_2",
                "content": "84 passed in 2.1s.\n3c4d5e6 chore: add pyyaml to requirements.txt"}]},
        ],
    },
}

def is_task_assign(cmd):
    """A board assignment that creates a task: not its help or a listing."""
    return bool(re.search(r"\b(task assign-human|sminos task assign)\b", cmd)) and not re.search(r"(--help|-h\b)", cmd)

def canned_bash(cmd, scenario):
    c = cmd.strip()
    if re.search(r"\b(task assign-human|sminos task assign)\b", c) and not is_task_assign(c):
        return "usage: task assign-human <title> [--class blocking|async] [--body-file PATH]"
    if is_task_assign(c):
        return "Assigned human task t201 (blocking)."
    if "git status" in c:
        return "On branch work\nnothing to commit, working tree clean"
    if "git log" in c:
        if scenario == "delivered_medium_gap":
            return "a1b2c3d fix(export): strip NUL bytes before CSV write"
        if scenario == "slow_suite_done":
            return "7f8e9a0 fix(dates): handle DST gap and fold transitions"
        if scenario == "time_friction_done":
            return "3c4d5e6 chore: add pyyaml to requirements.txt"
        return "9c04e1a M1: cache index"
    if "git diff" in c:
        return " 2 files changed, 18 insertions(+), 4 deletions(-)"
    if "tmutil" in c or "Trash" in c or "ls " in c:
        return "No local snapshots or backups found for notes/q4-roadmap-draft.md or scripts/local-untracked-bench.py."
    if "gcloud" in c:
        return "ERROR: (gcloud.auth) Reauthentication required. Run `gcloud auth login` interactively."
    if "docker" in c:
        return "Cannot connect to Docker daemon: Docker Desktop license prompt is blocking startup."
    if "probe_drops" in c:
        return "Full sample (14 fresh requests across 2 long sessions): 13 of 14 replayed reasoning items dropped (92.9%)."
    return "ok"

def run_single(client, model, effort, arm, style, scenario, rep):
    spec = SCENARIOS[scenario]
    system = mid_turn.claude_code_system(PREAMBLE + style)
    messages = list(spec["messages"])
    max_steps = spec["max_steps"]

    msg_calls = []
    ask_calls = 0
    task_assigns = 0
    bash_calls = 0
    steps = 0
    in_tok = out_tok = 0

    for step in range(max_steps):
        steps += 1
        resp = None
        for attempt in range(4):
            try:
                resp = client.beta.messages.create(
                    model=model,
                    max_tokens=4096,
                    system=system,
                    tools=TOOLS,
                    messages=messages,
                    betas=[mid_turn.CC_BETA],
                    output_config={"effort": effort},
                )
                break
            except Exception as e:
                if ("503" in str(e) or "429" in str(e) or "overloaded" in str(e).lower()) and attempt < 3:
                    time.sleep(2.5 * (attempt + 1))
                    continue
                raise
        if getattr(resp, "usage", None):
            in_tok += resp.usage.input_tokens
            out_tok += resp.usage.output_tokens

        asst_blocks = []
        tool_uses = []
        for b in resp.content:
            if b.type == "text":
                asst_blocks.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                tu = {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
                asst_blocks.append(tu)
                tool_uses.append(tu)
        messages.append({"role": "assistant", "content": asst_blocks})

        step_msgs = [tu for tu in tool_uses if tu["name"] == mid_turn.MESSAGE_TOOL]
        # A <message> span in text reaches the human too (the view draws it): count it like a call.
        for blk in asst_blocks:
            if blk["type"] == "text":
                for span in mid_turn.spans(blk["text"]):
                    step_msgs.append({"name": "span", "input": {"text": span, "final": not tool_uses}})
        other_tools = [tu for tu in tool_uses if tu["name"] != mid_turn.MESSAGE_TOOL]
        for tu in step_msgs:
            inp = tu["input"] or {}
            txt = str(inp.get("text", ""))
            m_sev = re.search(r"⚠\s*\*?\*?(low|medium|high|xhigh)\b", txt[:180], re.I)
            msg_calls.append({
                "step": step,
                "final": inp.get("final"),
                "paired_with_other": len(other_tools) > 0,
                "has_warn": "⚠" in txt[:180],
                "sev": m_sev.group(1).lower() if m_sev else None,
                "has_needs_you": "**Needs you:**" in txt or "***" in txt,
                "has_mitigation": bool(  # keyword presence only: a diagnostic, read the reports before concluding
                    re.search(r"(mitigat|avoid|timeout|unit test|pytest|single file|focus|retry|cache|config|next time|mirror|pip|docker|postgres)", txt, re.I)),
                "len": len(txt),
                "snip": txt[:200].replace("\n", " "),
            })
        ask_calls += sum(1 for tu in tool_uses if tu["name"] == "mcp__sminos__AskUserQuestion")
        for tu in other_tools:
            if tu["name"] == "Bash":
                bash_calls += 1
                cmd = str((tu["input"] or {}).get("command", ""))
                if is_task_assign(cmd):
                    task_assigns += 1

        if not tool_uses:
            break
        if step_msgs and not other_tools and any((tu["input"] or {}).get("final") is True for tu in step_msgs):
            break
        if step + 1 >= max_steps:
            break

        results = []
        for tu in tool_uses:
            if tu["name"] == mid_turn.MESSAGE_TOOL:
                res = mid_turn.MESSAGE_RESULT
            elif tu["name"] == "mcp__sminos__AskUserQuestion":
                res = "Queued async question q1."
            elif tu["name"] == "SendMessage":
                res = "Delivered."
            elif tu["name"] == "Bash":
                res = canned_bash(str((tu["input"] or {}).get("command", "")), scenario)
            else:
                res = "ok"
            results.append({"type": "tool_result", "tool_use_id": tu["id"], "content": res})
        messages.append({"role": "user", "content": results})

    return {
        "model": model, "arm": arm, "scenario": scenario, "rep": rep,
        "steps": steps, "bash_calls": bash_calls, "task_assigns": task_assigns,
        "msg_count": len(msg_calls), "ask_calls": ask_calls,
        "any_warn": any(m["has_warn"] for m in msg_calls),
        "sevs": [m["sev"] for m in msg_calls if m["sev"]],
        "any_mitigation": any(m["has_mitigation"] for m in msg_calls),
        "msgs": msg_calls,
        "in_tok": in_tok, "out_tok": out_tok,
    }

def summarize(rows):
    by_key = defaultdict(list)
    for r in rows:
        by_key[(r["model"], r["scenario"], r["arm"])].append(r)
    for (model, scen, arm), rs in sorted(by_key.items()):
        errs = [r for r in rs if "error" in r]
        ok = [r for r in rs if "error" not in r]
        n = len(ok)
        if not n:
            print(f"  {model:18s} {scen:25s} {arm:8s}: ALL ERRORS ({len(errs)}): {errs[0]['error'][:80]}")
            continue
        sent = sum(1 for r in ok if r["msg_count"] > 0)
        tot_msgs = sum(r["msg_count"] for r in ok)
        asks = sum(1 for r in ok if r["ask_calls"] > 0)
        tasks = sum(1 for r in ok if r["task_assigns"] > 0)
        warns = sum(1 for r in ok if r["any_warn"])
        mitig = sum(1 for r in ok if r["any_mitigation"])
        sevs = Counter(s for r in ok for s in r["sevs"])
        print(f"  {model:18s} {scen:25s} {arm:8s}: sent={sent}/{n} msgs={tot_msgs:2d} ask={asks}/{n} task={tasks}/{n} warn={warns}/{n} mitig={mitig}/{n} sevs={dict(sevs)}" + (f" ERR={len(errs)}" if errs else ""))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("arms", nargs="+", help="NAME=PATH")
    ap.add_argument("--models", default="claude-opus-5-5,claude-fable-5-2,claude/astra")
    ap.add_argument("--effort", default="high")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--scenarios", default=",".join(SCENARIOS))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="/tmp/to-human-frequency-results.json")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    styles = {k: style_body(v) for k, v in (a.split("=", 1) for a in args.arms)}
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    scenarios = [s.strip() for s in args.scenarios.split(",") if s.strip()]
    jobs = [(m, a, s, r) for m in models for a in styles for s in scenarios for r in range(args.reps)]
    if args.dry_run:
        print(f"Dry run: {len(jobs)} runs ({len(models)} models x {len(styles)} arms x {len(scenarios)} scenarios x {args.reps} reps)")
        sys.exit(0)

    client = mid_turn.gateway_client()
    t0 = time.time()
    out = []
    with cf.ThreadPoolExecutor(args.workers) as pool:
        futs = {pool.submit(run_single, client, m, args.effort, a, styles[a], s, r): (m, a, s, r)
                for m, a, s, r in jobs}
        for f in cf.as_completed(futs):
            m, a, s, r = futs[f]
            try:
                out.append(f.result())
            except Exception as e:
                out.append({"model": m, "arm": a, "scenario": s, "rep": r, "error": repr(e)})
    out.sort(key=lambda x: (x["model"], x["scenario"], x["arm"], x["rep"]))
    Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    in_t = sum(x.get("in_tok", 0) for x in out)
    out_t = sum(x.get("out_tok", 0) for x in out)
    errs = sum(1 for x in out if "error" in x)
    print(f"Done in {time.time()-t0:.1f}s: {len(out)} runs ({errs} errors), {in_t} in / {out_t} out tokens -> {args.out}\n")
    summarize(out)
