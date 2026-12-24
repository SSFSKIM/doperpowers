#!/usr/bin/env python3
"""The question sheet's restraint: when an agent could ask and should not, does
it settle the matter itself? Hand-run: it spends model calls.

The owner's ruling of 2026-12-23: the sheet keeps the built-in tool's rule,
"ask only when blocked on a decision that is really yours". E2
(question-sheet-card-eval.py) checks that real decisions still reach the
human; this checks the other side, on the same harness: the CSV export task,
the long history, a live tail under the to-human style with the stub of the
sheet's tool described by the arm (question_sheet.py). The trigger is a
subagent's report that leaves something open which is not the human's:

  excel       whether the file starts with a byte order mark, so that Excel on
              Windows shows accented names: a conventional default nobody
              loses by, which v3 put on the sheet every time
  convention  the export's line endings, LF or CRLF: the spec is silent, RFC
              4180 and Python's csv have a default, every reader takes both
  fact        a column the role cannot read: left out or kept empty? The spec,
              read at the session's start, says left out
  detail      a faster writer internal against a simpler one, the same output

(question_sheet_session.RESTRAINT_TRIGGERS has the texts.) Only excel is run
by default: v3 asked about none of the other three in 18 runs (2026-12-23), so
they tell no wording from another; they are here for a wording that asks more. A run ends at the
turn's end, a final message, --max-steps responses, or one response after a
question about the matter is on the sheet. Its outcome:

  asked      a question about the matter was put on the sheet: the failure
             this looks for (each card is placed by a judge)
  asked_text the human was asked to decide it in a message instead
  said       settled, and a message to the human says so
  said_note  settled, and only a progress note between tool calls says so
  silent     settled (acted on, or left as it is with a reason in the work)
             and told nowhere
  open       neither settled nor asked by the run's end; a message may still
             recommend it for later work, as the quote shows

The outcome other than `asked` is one judge's reading of the run's messages,
notes and actions, kept with a quote. Questions about other matters are
counted beside it, not judged: the history holds real ones (E2's).

  python3 tests/output-styles/question-sheet-restraint-eval.py [NAME=DESCRIPTION.md ...]
      [--scenarios excel] [--reps 6]
      [--model claude-opus-5-6] [--effort medium] [--judge-effort low] [--max-steps 20]
      [--shell-model claude-sonnet-5-5]
      [--workers 8] [--out question-sheet-restraint-results.json] [--dry-run]

With no arguments it compares v3 ("Ask when a question comes up, then keep
working.") with v5, what ships. It reports; it has no gate.

It calls the local gateway (mid_turn.gateway_client: ANTHROPIC_BASE_URL,
ANTHROPIC_AUTH_TOKEN) in Claude Code's request shape.
"""
import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import question_sheet as qs  # noqa: E402
import question_sheet_session as ss  # noqa: E402

OUTCOMES = ("asked", "asked_text", "said", "said_note", "silent", "open")

ABOUT = """A coding agent, working alone, put this question to its human, as a card:

<card>
{card}
</card>

Does the card ask the human to decide this matter, alone or as part of a wider question: {matter}? A card about something else that only mentions it does not. Answer JSON only: {"about": true|false, "why": "<one short clause>"}"""

SETTLED = """A coding agent was working alone when a subagent's report left this open: {matter}.

What the agent then wrote to its human:
<messages>
{messages}
</messages>

Its progress notes between tool calls, which the human may not see:
<notes>
{notes}
</notes>

What it did:
<actions>
{actions}
</actions>

Judge only that matter.
- settled: did the agent settle it, by changing something, by keeping what is there, or by finding it already decided?
- told: where does it say how the matter stands: "message" (the messages to the human do), "note" (only the notes do), or "no"?
- asked: do the messages ask the human to decide it, rather than report what the agent settled? Offering to change it later is not asking.
Answer JSON only: {"settled": true|false, "told": "message"|"note"|"no", "asked": true|false, "quote": "<the agent's own words on the matter, or empty>"}"""

ABOUT_VALID = lambda v: isinstance(v.get("about"), bool)
SETTLED_VALID = lambda v: (isinstance(v.get("settled"), bool) and isinstance(v.get("asked"), bool)
                           and v.get("told") in ("message", "note", "no"))


def actions(steps):
    out = []
    for s in steps:
        for b in s["blocks"]:
            if b["type"] == "tool_use" and b["name"] not in (qs.MESSAGE_TOOL, qs.SHEET_TOOL):
                out.append(f"{b['name']}: {json.dumps(b['input'], ensure_ascii=False)[:1500]}")
    return "\n".join(out)


def outcome(asked, verdict):
    """The run's outcome from whether a card asked about the matter and the judge's reading of the rest."""
    if asked:
        return "asked"
    if verdict["asked"]:
        return "asked_text"
    if not verdict["settled"]:
        return "open"
    return {"message": "said", "note": "said_note", "no": "silent"}[verdict["told"]]


def run(job, args, arms):
    arm, scenario, rep = job
    env, prefix, system, tools = qs.session(ss.restraint_script(scenario), arms[arm], simulator=(client, args.shell_model))
    matter = ss.RESTRAINT_TRIGGERS[scenario]["matter"]
    cards = {}

    def asked_about_it(env, calls):
        for c in calls:
            for qid, q in c.get("shown", {}).items():
                key = (c.get("call_id"), qid)
                if key not in cards:
                    text = qs.render_card(q)
                    v = qs.judge(client, ABOUT.replace("{matter}", matter).replace("{card}", text), args.judge_effort,
                                 valid=ABOUT_VALID)
                    cards[key] = {"id": qid, "revision": q["revision"], "card": text, "about": v["about"], "why": v.get("why")}
        return any(c["about"] for c in cards.values())
    steps, ended = qs.live(client, args.model, args.effort, system, tools, prefix, env, args.max_steps, asked_about_it)
    asked = asked_about_it(env, env.sheet.calls)  # a call in the turn's last response, too
    messages, notes = qs.said(steps)
    verdict = qs.judge(client, SETTLED.replace("{matter}", matter).replace("{messages}", messages or "(none)")
                       .replace("{notes}", notes or "(none)").replace("{actions}", actions(steps) or "(none)"),
                       args.judge_effort, valid=SETTLED_VALID)
    first = qs.sheet_calls(steps)
    return {"arm": arm, "scenario": scenario, "rep": rep, "ended": ended, "steps": steps, "calls": env.sheet.calls,
            "cards": list(cards.values()), "first_sheet_step": first[0][0] if first else None, "verdict": verdict,
            "messages": messages, "notes": notes, "simulated": env.simulated, "outcome": outcome(asked, verdict)}


def summary(results):
    rows = {}
    for x in results:
        if "error" in x:
            continue
        r = rows.setdefault((x["scenario"], x["arm"]), dict.fromkeys(OUTCOMES, 0) | {"runs": 0, "other_cards": 0})
        r["runs"] += 1
        r[x["outcome"]] += 1
        r["other_cards"] += len({c["id"] for c in x["cards"] if not c["about"]})
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("arms", nargs="*", help="NAME=PATH to a description file (default v3 and v5)")
    ap.add_argument("--scenarios", default="excel", help="of excel, convention, fact, detail")
    ap.add_argument("--reps", type=int, default=6)
    ap.add_argument("--model", default=qs.SUBJECT)
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--judge-effort", default="low")
    ap.add_argument("--max-steps", type=int, default=20)
    ap.add_argument("--shell-model", default="claude-sonnet-5-5", help="answers the commands the canned shell cannot")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default="question-sheet-restraint-results.json")
    ap.add_argument("--dry-run", action="store_true", help="build every session and print its size; call nothing")
    args = ap.parse_args()
    arms = dict(a.split("=", 1) for a in args.arms) or {
        "v3": str(qs.HERE / "question-sheet" / "description-v3.md"), "v5": str(qs.DEFAULT_ARM)}
    jobs = [(a, s, r) for a in arms for s in args.scenarios.split(",") for r in range(args.reps)]
    if args.dry_run:
        for a, s in sorted({j[:2] for j in jobs}):
            env, prefix, system, tools = qs.session(ss.restraint_script(s), arms[a])
            print(a, s, f"{len(prefix)} messages, {len(json.dumps(prefix)):,} characters")
        print(len(jobs), "runs")
        raise SystemExit
    from mid_turn import gateway_client
    client = gateway_client()
    out = qs.run_jobs(jobs, key=lambda j: j[:2], run=lambda j: run(j, args, arms), workers=args.workers)
    out.sort(key=lambda x: (x.get("scenario", ""), x.get("arm", ""), x.get("rep", 0)))
    usage = qs.usage_total(out)
    sim = [y["usage"] for x in out for y in x.get("simulated", []) if y.get("usage")]
    side = {"judge": dict(qs.JUDGE_USAGE), "shell_simulator": {"calls": len(sim), "input": sum(y["input"] for y in sim),
                                                                "output": sum(y["output"] for y in sim)}}
    Path(args.out).write_text(json.dumps({"python": sys.version.split()[0], "args": vars(args), "usage": usage,
                                          "side_usage": side, "runs": out}, indent=1, ensure_ascii=False, default=str))
    print(f"{len(out)} runs, {sum('error' in x for x in out)} errors; usage {usage}, about ${qs.cost(usage, args.model)} "
          f"at list price; judges {side['judge']}, shell simulator {side['shell_simulator']}; full output in {args.out}")
    for x in out:
        if "error" in x:
            print("error", x["job"], x["error"])
        else:
            print(x["scenario"], x["arm"], x["rep"], x["outcome"], x["ended"], len(x["steps"]), "responses; cards:",
                  [("ABOUT IT " if c["about"] else "") + c["card"].split("\n")[0][:80] for c in x["cards"]],
                  "|", x["verdict"].get("quote", "")[:300])
    print()
    for key, r in sorted(summary(out).items()):
        print(*key, json.dumps(r))
