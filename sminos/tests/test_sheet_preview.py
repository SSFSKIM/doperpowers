#!/usr/bin/env python3
"""An option's HTML preview (C9's Track H; docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md, M1's Proves):
what the published fixtures and the step's vectors do not already hold.

- The marker through the real step: "html" with a preview kept, "markdown" taken and not kept, either with no preview
  refusing its entry alone, a preview marked html of 20,000 characters kept whole, a marked option on a multi-select
  question refused as any preview there; a value outside the two is no entry of the tool (the module denies the call
  first, sheet-model.test.ts).
- `show`: an option whose preview is HTML ends `(HTML preview)`, after `(recommended)` where it has both; `--json`
  carries the marker as stored; the human print holds no byte of any preview.
- What the model is told (V13): html-preview's question asked and answered through the real step, with its markers and
  without them: the same resume context and the same envelope, which is the published example's.
- §S8's rows that name the earlier copy (sminos 1.91.0 at 3cc2887b5, extracted by `git archive` and run through its own
  launcher, on a scratch home this test made with this version), each on a copy of `mixed`: rows 3, 4 and 5; and row 7
  through this version's door. Row 6 is the earlier module's, run by tests/mods/test-sheet-step.sh; row 8 is every
  fixture of version 4, unchanged (test_sheet_contract.py), replayed byte for byte by this step (test_sheet_step.py).

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test (test_threads.Machine).
Run: python3 -B sminos/tests/test_sheet_preview.py   (ends `test_sheet_preview: N passed`)
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import atexit
import copy
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

import test_sheet_press as press_t  # noqa: E402 — the module, so none of its cases runs here

sheet = press_t.sheet
step_module = press_t.step_module
command = press_t.command
CLI = press_t.CLI
SET = press_t.SET
UTC = datetime.timezone.utc
PIN = "3cc2887b53ded4806265e6f63e4df80aab328078"   # sminos 1.91.0: the step, module and reader before this track
LAYOUT = "Which layout should the settings page take?"


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def unmarked(doc):
    """A record or a model with every option's `previewFormat` taken out: the same questions without the marker."""
    doc = copy.deepcopy(doc)
    for where in ("questions", "open"):
        for q in doc.get(where) or []:
            q["options"] = [{k: v for k, v in o.items() if k != "previewFormat"} for o in q["options"]]
    return doc


def marks(doc):
    return sum(o.get("previewFormat") == "html" for where in ("questions", "open") for q in doc.get(where) or []
               for o in q["options"])


def stored_entry():
    """html-preview's stored call's entry (grammar/result.examples.json), as the agent wrote it."""
    for c in load(os.path.join(SET, "grammar", "result.examples.json")):
        for e in c["input"].get("ask") or []:
            if e["question"] == LAYOUT:
                return e
    raise AssertionError("no stored call of html-preview")


_EARLIER = []


def earlier_copy():
    """The earlier copy's launcher: sminos at PIN, extracted by `git archive` as test-older-cli.sh's `pinned` does,
    fetched from origin by its id where the clone lacks it (the gates check out one commit, shallow)."""
    if _EARLIER:
        return _EARLIER[0]
    top = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                         check=True).stdout.strip()
    if subprocess.run(["git", "-C", top, "cat-file", "-e", PIN + "^{commit}"], capture_output=True).returncode:
        subprocess.run(["git", "-C", top, "fetch", "-q", "--depth=1", "origin", PIN], check=True)
    dest = tempfile.mkdtemp(prefix="earlier.")
    atexit.register(shutil.rmtree, dest, True)
    archive = subprocess.run(["git", "-C", top, "archive", PIN, "sminos"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", dest], input=archive, check=True)
    version = load(os.path.join(dest, "sminos", ".claude-plugin", "plugin.json"))["version"]
    if version != "1.91.0":
        raise AssertionError("%s is sminos %s, not 1.91.0" % (PIN[:9], version))
    _EARLIER.append(os.path.join(dest, "sminos", "skills", "sminos", "scripts", "sminos"))
    return _EARLIER[0]


class Preview(press_t.Press):
    def placed(self, case, side):
        """A scratch SMINOS_HOME holding a fixture's side, set as the process's: the fixture's session."""
        old = os.environ["SMINOS_HOME"]
        self.addCleanup(os.environ.__setitem__, "SMINOS_HOME", old)
        h = tempfile.mkdtemp(prefix="pv.", dir=os.path.dirname(old))
        shutil.copytree(os.path.join(SET, "fixtures", case, side), h, dirs_exist_ok=True)
        os.environ["SMINOS_HOME"] = h
        self.forget()
        return load(os.path.join(SET, "fixtures", case, "case.json"))["session"]

    def run_(self, cli, *argv, stdin="", code=0):
        got, out, err = command(*argv, stdin=stdin, cli=cli)
        self.forget()   # another process wrote the record: nothing cached here holds
        self.assertEqual(got, code, "%s copy, %s: %s" % ("this" if cli == CLI else "the earlier", " ".join(argv[:2]),
                                                         err))
        return out

    def stepped(self, cli, sid, event):
        out = json.loads(self.run_(cli, "sheet", "step", "--session", sid, stdin=json.dumps(event)))
        self.assertTrue(out["ok"], out)
        return out


# ------------------------------------------------------------------ the marker through the step (V9, §S4)


class TheMarker(Preview):
    def test_kept_only_as_html_and_refused_without_a_preview(self):
        sid = str(uuid.uuid4())
        self.start(sid)
        big = "<!doctype html>" + "x" * (20000 - len("<!doctype html>"))
        out = self.ask(sid, "toolu_mark0001", [
            {"question": "Which empty state?", "options": [
                {"label": "Card", "preview": "<p>A card.</p>", "previewFormat": "html", "recommended": True},
                {"label": "Text", "preview": "**Nothing yet.**", "previewFormat": "markdown"}]},
            {"question": "Which card?", "options": [{"label": "A", "previewFormat": "html"}, {"label": "B"}]},
            {"question": "Which text?", "options": [{"label": "A", "previewFormat": "markdown"}]},
            {"question": "Which screens?", "multiSelect": True, "options": [
                {"label": "A", "preview": "<p>A.</p>", "previewFormat": "html"}, {"label": "B"}]},
            {"question": "Which mockup?", "options": [{"label": "Big", "preview": big, "previewFormat": "html"}]}])
        self.assertEqual(out["effects"]["result"].split("\n")[:2], [
            "Added q1 (entry 1), q2 (entry 5).",
            "Not done: entry 2, an option's previewFormat needs a preview. entry 3, an option's previewFormat needs a "
            "preview. entry 4, an option's preview needs a single-select question."])
        q1, q2 = self.state(sid)["questions"]
        self.assertEqual(q1["options"], [
            {"label": "Card", "preview": "<p>A card.</p>", "previewFormat": "html", "recommended": True},
            {"label": "Text", "preview": "**Nothing yet.**"}], "html kept; markdown taken and not kept")
        self.assertEqual(q2["options"], [{"label": "Big", "preview": big, "previewFormat": "html"}])
        self.assertEqual(len(q2["options"][0]["preview"]), 20000, "kept whole")

    def test_a_value_outside_the_two_is_no_entry_of_the_tool(self):
        """What the module denies whole (a value outside the schema's enumeration) the step does not take either: the
        event is refused and nothing changes."""
        sid = str(uuid.uuid4())
        self.start(sid)
        before = self.state(sid)
        for value in ("svg", "HTML", True, None):
            with self.subTest(value=value):
                option = {"label": "A", "preview": "<p>A.</p>", "previewFormat": value}
                entry = {"question": "Which?", "options": [option]}
                call = {"callId": "toolu_mark%s" % str(value)[:4], "asker": "main", "entries": [entry]}
                out = sheet.run_step(sid, json.dumps({"event": "call", "runner": "terminal", "call": call}).encode())
                self.assertEqual((out["ok"], out.get("code")), (False, "bad-event"), out)
                self.assertEqual(self.state(sid), before)


# ------------------------------------------------------------------ show (V11, §S6)


class TheShow(Preview):
    def test_the_mark_after_recommended_and_no_byte_of_a_preview(self):
        sid = self.placed("mixed", "before")
        out = self.run_(CLI, "sheet", "show", "--session", sid)
        lines = out.split("\n")
        self.assertIn("  1. Sidebar  (recommended)  (HTML preview)", lines)
        self.assertIn("  2. Tabs  (HTML preview)", lines)
        self.assertIn("  3. One page", lines, "a Markdown preview, a block of HTML in it, is not marked")
        self.assertIn("  1. Yes  (recommended)", lines, "the question with neither, as before")
        self.assertEqual(out.count("(HTML preview)"), 2)
        for o in load(os.path.join(SET, "fixtures", "mixed", "before", "sheet", sid, "state.json"))["questions"][0][
                "options"]:
            for line in o["preview"].split("\n"):
                if len(line.strip()) > 3:
                    self.assertNotIn(line.strip(), out, "no byte of a preview")
        self.assertNotIn("<", out)
        shown = json.loads(self.run_(CLI, "sheet", "show", "--session", sid, "--json"))
        self.assertEqual([o.get("previewFormat") for o in shown["open"][0]["options"]], ["html", "html", None])


# ------------------------------------------------------------------ what the model is told (V13)


class TheModelIsToldNothingNew(Preview):
    """html-preview's question asked and answered through the real step twice, on two homes alike in all else: once
    as the agent wrote it, once with every `previewFormat` taken out. What the model is told of it, a resume's
    context and the answer's envelope, is the same both times, and the envelope is the published example's."""

    NOW = "2026-11-23T10:00:00.000Z"
    SID = "5eed0000-0000-4000-8000-0000000000e9"

    def told(self, marked):
        old = os.environ["SMINOS_HOME"]
        self.addCleanup(os.environ.__setitem__, "SMINOS_HOME", old)
        os.environ["SMINOS_HOME"] = tempfile.mkdtemp(prefix="told.", dir=os.path.dirname(old))
        self.forget()
        entry = copy.deepcopy(stored_entry())
        if not marked:
            entry["options"] = [{k: v for k, v in o.items() if k != "previewFormat"} for o in entry["options"]]

        def step(event):
            out = sheet.run_step(self.SID, json.dumps(dict(event, runner="terminal")).encode(), now=self.NOW, tz=UTC)
            self.assertTrue(out["ok"], out)
            return out
        step({"event": "start", "start": {"source": "startup"}})
        step({"event": "call", "call": {"callId": "toolu_01Html00e9", "asker": "main", "entries": [entry]}})
        self.assertEqual(marks(self.state(self.SID)), 2 if marked else 0)
        resumed = step({"event": "start", "remote": False, "agents": {"running": [], "direct": True}, "acked": [],
                        "start": {"source": "resume", "today": {"definite": True, "asks": []}}})["effects"]
        line = {"v": 1, "key": "page-e900a001", "kind": "answer", "id": "q1", "revision": 1, "picks": ["Sidebar"],
                "by": "page", "at": "2026-11-23T09:59:00.000Z"}
        sheet.put(self.SID, (json.dumps(line) + "\n").encode(), wait=False)
        step({"event": "drain", "keys": [line["key"]]})
        st = self.state(self.SID)
        self.assertEqual(st["verdicts"][line["key"]]["verdict"], "applied")
        envelope = step_module.envelope(st, "main", sheet.record_dir(self.SID), UTC, running=(), answers_first=False)
        return resumed, envelope, unmarked(st)

    def test_the_context_and_the_envelope_name_no_preview(self):
        marked, plain = self.told(True), self.told(False)
        self.assertIn("1. Sidebar; 2. Tabs; 3. One page", marked[0]["context"])
        self.assertEqual(marked[0], plain[0], "a resume's effects, its context among them")
        self.assertIsNotNone(marked[1])
        self.assertEqual(marked[1], plain[1], "the answer's envelope")
        with open(os.path.join(SET, "examples", "html-preview", "envelope.txt"), encoding="utf-8") as f:
            self.assertEqual(marked[1]["text"], f.read(), "the published example's envelope")
        self.assertEqual(marked[2], plain[2], "the same record but for the marker")


# ------------------------------------------------------------------ the earlier copy beside this version (§S8)


def today(key, kind, **f):
    """A line in the shape MAWS writes today: its members, by `maws`, with its time."""
    return dict({"v": 1, "key": key, "kind": kind}, **f, by="maws", at="2026-11-23T10:05:00.000Z")


class TheEarlierCopy(Preview):
    """§S8's rows on `mixed` that name the earlier copy: sminos 1.91.0, run as a process through its own launcher; no
    function of it is imported."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.OLD = earlier_copy()

    def emptied(self, sid):
        """The record with its queued answer taken out, so both questions are open to what a row does."""
        with open(os.path.join(sheet.record_dir(sid), "inbox.jsonl"), "wb"):
            pass

    def test_row_3_its_show_prints_the_stored_questions_whole_and_names_no_preview(self):
        """On `mixed`, and on html-preview's sides too: each new fixture's earlier model is what it computes."""
        for case, side in (("mixed", "before"), ("mixed", "after"), ("html-preview", "before"),
                           ("html-preview", "after")):
            with self.subTest(case=case, side=side):
                sid = self.placed(case, side)
                shown = json.loads(self.run_(self.OLD, "sheet", "show", "--session", sid, "--json"))
                self.assertEqual(shown, load(os.path.join(SET, "fixtures", case, "earlier.%s.json" % side)))
                self.assertEqual(marks(shown), 0 if (case, side) == ("html-preview", "before") else 2,
                                 "previewFormat among them")
                out = self.run_(self.OLD, "sheet", "show", "--session", sid)
                if marks(shown):
                    self.assertIn("  1. Sidebar  (recommended)", out.split("\n"))
                self.assertNotIn("HTML", out)
                self.assertNotIn("<", out)

    def test_row_4_its_step_answers_the_question_with_neither(self):
        sid = self.placed("mixed", "before")
        q1 = self.state(sid)["questions"][0]
        event = load(os.path.join(SET, "fixtures", "mixed", "case.json"))["event"]
        key = event["keys"][0]
        self.stepped(self.OLD, sid, event)
        st = self.state(sid)
        self.assertEqual(st["verdicts"][key]["verdict"], "applied")
        self.assertEqual([(o["key"], o["id"], o["kind"]) for o in st["pending"]], [(key, "q2", "answer")])
        self.assertEqual(json.dumps(st["questions"], sort_keys=True), json.dumps([q1], sort_keys=True),
                         "the marked question byte for byte what it was")

    def test_row_5_its_revise_drops_the_marker_and_the_question_is_answered(self):
        sid = self.placed("mixed", "before")
        self.emptied(sid)
        q2 = self.state(sid)["questions"][1]
        # The revise the earlier module takes (its half is tests/mods/test-sheet-step.sh's, the same revision): no
        # marker, and the Sidebar's 9,222-character preview dropped, over that module's 8,000 cap; the record it
        # revises keeps it.
        self.assertGreater(len(self.state(sid)["questions"][0]["options"][0]["preview"]), 8000)
        entry = dict(stored_entry(), id="q1")
        entry["options"] = [{k: v for k, v in o.items() if k != "previewFormat" and not (i == 0 and k == "preview")}
                            for i, o in enumerate(entry["options"])]
        self.assertTrue(all(len(o.get("preview", "")) <= 8000 for o in entry["options"]))
        out = self.stepped(self.OLD, sid, {"event": "call", "runner": "terminal", "remote": False, "acked": [],
                                           "call": {"callId": "toolu_row50001", "asker": "main", "entries": [entry],
                                                    "withdraw": []}})
        self.assertTrue(out["effects"]["result"].startswith("Revised q1 (revision 2)."), out)
        q1, again = self.state(sid)["questions"]
        self.assertEqual((q1["revision"], marks({"questions": [q1]})), (2, 0), "the marker is gone")
        self.assertEqual(q1["options"], entry["options"])
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(q2, sort_keys=True), "the other, as it was")
        shown = self.run_(CLI, "sheet", "show", "--session", sid)
        self.assertIn("q1@2", shown.split("\n")[0])
        self.assertNotIn("(HTML preview)", shown)
        self.assertEqual(json.loads(self.run_(CLI, "sheet", "put", "--session", sid, "--no-wait", stdin=json.dumps(
            today("maws-row50002", "answer", id="q1", revision=2, picks=["Tabs"])) + "\n"))["results"][0]["state"],
            "queued")
        self.stepped(CLI, sid, {"event": "drain", "runner": "terminal", "keys": ["maws-row50002"]})
        self.assertEqual(self.state(sid)["verdicts"]["maws-row50002"]["verdict"], "applied", "answered as any")

    def test_row_7_a_put_in_mawss_shape_for_each_question(self):
        sid = self.placed("mixed", "before")
        self.emptied(sid)
        lines = [today("maws-row70001", "answer", id="q1", revision=1, picks=["Tabs"]),
                 today("maws-row70002", "answer", id="q2", revision=1, picks=["No"])]
        out = json.loads(self.run_(CLI, "sheet", "put", "--session", sid, "--keeper", sid, "--keeper-gen", "0",
                                   "--no-wait", stdin="".join(json.dumps(x) + "\n" for x in lines)))
        self.assertEqual([r["state"] for r in out["results"]], ["queued", "queued"])
        self.stepped(CLI, sid, {"event": "drain", "runner": "terminal", "keys": [x["key"] for x in lines]})
        st = self.state(sid)
        self.assertEqual([st["verdicts"][x["key"]]["verdict"] for x in lines], ["applied", "applied"])
        self.assertEqual((st["questions"], sorted(o["id"] for o in st["pending"])), ([], ["q1", "q2"]))


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    ok = result.wasSuccessful()
    print("test_sheet_preview: %d %s" % (result.testsRun - len(result.failures) - len(result.errors) - len(
        result.skipped), "passed" if ok else "passed, %d failed" % (len(result.failures) + len(result.errors))))
    sys.exit(0 if ok else 1)
