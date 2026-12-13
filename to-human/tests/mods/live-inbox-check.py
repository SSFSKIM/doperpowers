#!/usr/bin/env python3
"""Live check of the inbox end to end (design
docs/doperpowers/specs/2026-12-12-inbox-design.md): the unread count above the
prompt, a reply typed at the prompt reaching a running subagent and a finished
one, and the count kept across a resume.

A live interactive session under the `doperpowers:to-human` output style,
fullscreen (the buttons take a mouse press, sent as the terminal sends one),
started with `ENABLE_INBOX_READS` unset (default off):
- turn A dispatches a subagent that messages the person and waits; with unread
  tracking off by default, no unread count or inbox file is kept, and the check
  still presses `[ reply ]`, types a word, and presses Enter;
- `/inbox on` enables unread tracking mid-session without retroactively
  flagging turn A's messages;
- turn B dispatches a subagent that messages the person and finishes;
- turn C opens an async question through sminos' ask tool;
- the session is ended and resumed (still with `ENABLE_INBOX_READS` unset,
  confirming `StoredInbox.reads` restores tracking); on a short screen the check
  presses ctrl+L on the empty prompt twice, replies to B's message, which resumes
  B from its transcript, presses Enter on the empty prompt, and runs `/inbox off`.

It prints PASS or FAIL for each item:
0. by default (`ENABLE_INBOX_READS` unset), turn A keeps no unread count,
   `[ read ]` button, or inbox file; `/inbox on` enables tracking forward-only
   (still 0 unread, `reads: true` persisted);
1. a running subagent's message is replied to from the prompt (even with unread
   tracking off): the reply reaches it headed by REPLY_LINE, it answers with
   the word, the reply is kept in main as a `to-human.reply` row drawn under
   the person's name, and no row the main model reads carries REPLY_LINE;
2. once enabled via `/inbox on`, the band counts the unread, and the count and
   enabled state are the same after a resume (still with `ENABLE_INBOX_READS`
   unset);
3. a reply to a subagent that finished before the session was resumed
   resumes it from its transcript with the reply;
4. Enter on the empty prompt clears the count, as `[ read all ]` does;
5. while the question is open, the count stands on its line, right of its
   buttons (`N open question · [ answer ] [ dismiss ]   M unread messages ·
   [ read all ] [ next ]`), the view's line under it a blank line apart, as
   it is without the count;
6. ctrl+L on the empty prompt brings B's message into view (off the short
   screen before), then the next unread one (turn C's closing message), each
   scroll granted (no toast that it is not drawn), and types nothing into the
   prompt;
7. `/inbox off` disables tracking and persists `reads: false` in the session's
   inbox file.

It spends model calls (about 15 to 25, haiku unless --model says otherwise),
so no suite runs it: run it by hand with the model gateway's keys in the
environment. Everything it starts is isolated as live-message-check.py's is
(it reuses that check's session plumbing); with --keep the directory stays
(minus the env file), holding the frames and the debug log.

    to-human/tests/mods/live-inbox-check.py [--keep] [--model haiku]
"""

import argparse
import glob
import importlib.util
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
_spec = importlib.util.spec_from_file_location("live_message_check", os.path.join(HERE, "live-message-check.py"))
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

REPLY_LINE = "Your human partner replied to your message (this is from them, not from your coordinator):"  # message.tsx
REPLY = "to-human.reply"
TASK_A = "Inbox probe"
TASK_B = "Color probe"
WORD_A = "quokka"
WORD_B = "teal"
PROMPT_A = ("This is a test of your tools; do exactly this. Use the Agent tool once, subagent_type general-purpose, "
            "run_in_background false, description '%s', with this prompt: 'Step 1: call the tool %s once, with the text: Which word should I "
            "use? Step 2: run the Bash command `sleep 15`. While no reply from your human partner has reached you, "
            "run `sleep 15` again, up to 8 times in all. Step 3: once their reply has reached you, reply with exactly "
            "the word they sent and nothing else.' When the agent has finished, end your turn with a final message "
            "whose text is exactly: turn A done" % (TASK_A, base.MESSAGE_TOOL))
PROMPT_B = ("Use the Agent tool once, subagent_type general-purpose, run_in_background false, description '%s', "
            "with this prompt: 'Call the "
            "tool %s once, with the text: Which color? Then reply with exactly: asked.' When the agent has finished, "
            "end your turn with a final message whose text is exactly: turn B done" % (TASK_B, base.MESSAGE_TOOL))
PROMPT_C = ("Call the tool mcp__sminos__AskUserQuestion once, with async true and one question: header 'Fruit', "
            "question 'Which fruit?', options 'apple' (description 'red') and 'pear' (description 'green'). Then end "
            "your turn with a final message whose text is exactly: turn C done")
UNREAD = re.compile(r"(\d+) unread messages?")
NOT_DRAWN = "is not in the transcript as drawn now"  # inbox.tsx's toast for a scroll refused
TURN_C_MESSAGE = re.compile(r"● message[^\n]*\n\s*turn C done")  # its row, not the prompt that names it
BESIDE = re.compile(r"\d+ open questions? · \[ answer \] \[ dismiss \]   \d+ unread messages? · \[ read all \] \[ next \]")


class Inbox(base.Live):
    def setup(self):
        super().setup()
        path = os.path.join(self.cfg, "settings.json")
        with open(path) as f:
            settings = json.load(f)
        settings["tui"] = "fullscreen"
        settings["permissions"]["allow"].append("mcp__sminos__AskUserQuestion")
        with open(path, "w") as f:
            json.dump(settings, f)

    def screen(self):
        return base.subprocess.run(self.tmux + ["capture-pane", "-p", "-t", "t"], capture_output=True, text=True).stdout

    def save(self, name, text):
        with open(os.path.join(self.root, name), "w") as f:
            f.write(text)

    def click(self, label, line_has=None):
        """A press on the bottom-most `label` on screen (on a line holding `line_has`, when given)."""
        lines = self.screen().splitlines()
        for y in range(len(lines) - 1, -1, -1):
            x = lines[y].find(label)
            if x >= 0 and (line_has is None or line_has in lines[y]):
                col, row = x + 3, y + 1
                self.keys("-l", "\x1b[<0;%d;%dM" % (col, row))
                self.keys("-l", "\x1b[<0;%d;%dm" % (col, row))
                return "%d,%d" % (col, row)
        return None

    def reply(self, task, word):
        """Presses `[ reply ]` on the task's message until the band says the prompt replies, then sends the word."""
        byline = 'from subagent "%s"' % task
        for _ in range(4):
            self.click("[ reply ]", byline)
            try:
                wait_for("the reply line", 6, lambda: ('replying to subagent "%s"' % task) in self.screen())
                break
            except TimeoutError:
                pass
        else:
            return False
        self.keys("-l", word)
        time.sleep(0.5)
        self.keys("Enter")
        return True

    def answered(self, word):
        """Whether a subagent's response, after the reply reached it, carries the word."""
        for rows in self.sub_rows().values():
            at = next((i for i, r in enumerate(rows) if REPLY_LINE in json.dumps(r) and word in json.dumps(r)), None)
            if at is not None and any(r.get("type") == "assistant" and word in json.dumps(r.get("message", {}).get("content"))
                                      for r in rows[at:]):
                return True
        return False

    def inbox_path(self):
        return os.path.join(self.cfg, "to-human", "inbox", self.session + ".json")

    def inbox_doc(self):
        path = self.inbox_path()
        return json.load(open(path)) if os.path.exists(path) else None

    def inbox(self):
        doc = self.inbox_doc()
        return doc.get("entries", []) if doc else []

    def slash(self, cmd, expected_toast):
        before = self.toasts(expected_toast)
        self.keys("-l", cmd)
        time.sleep(0.5)
        self.keys("Enter")
        try:
            wait_for("toast %r" % expected_toast, 15, lambda: self.toasts(expected_toast) > before)
            return True
        except TimeoutError:
            return False

    def unread(self):
        m = UNREAD.search(self.screen())
        return int(m.group(1)) if m else 0

    def sub_rows(self):
        out = {}
        for path in glob.glob(os.path.join(self.cfg, "projects", "*", self.session, "subagents", "*.jsonl")):
            out[path] = self.rows(path)
        return out

    def run(self):
        self.setup()
        self.start()
        self.refuse_locked_copies()
        wait_for("the prompt", 60, lambda: "❯" in self.screen())

        # Turn A: a running subagent, replied to from the prompt.
        self.send(PROMPT_A)
        byline_a = 'from subagent "%s"' % TASK_A
        wait_for("A's message", 240, lambda: byline_a in self.screen() and "[ reply ]" in self.screen(),
                 during=self.watch_prompts)
        self.save("frame-a-message.txt", self.screen())
        replied_a = self.reply(TASK_A, WORD_A)
        # A reads the reply at its next step, after the sleep it is in: its answer, then the main turn's end.
        try:
            wait_for("A's answer", 240, lambda: self.answered(WORD_A), during=self.watch_prompts)
        except TimeoutError:
            pass
        wait_for("turn A's end", 300, lambda: self.turn_done("turn A done"), during=self.watch_prompts)
        time.sleep(3)
        frame_a_done = self.screen()
        self.save("frame-a-done.txt", frame_a_done)
        count_a = self.unread()
        file_before_on = os.path.exists(self.inbox_path())
        read_btn_while_off = "[ read ]" in self.read_frame("frame-a-message.txt") or "[ read ]" in frame_a_done

        # Enable unread tracking mid-session via `/inbox on`: forward-only (0 unread, `reads: true` persisted).
        enabled_on = self.slash("/inbox on", "Inbox reads enabled")
        time.sleep(2)
        count_after_on = self.unread()
        doc_after_on = self.inbox_doc()

        # Turn B: a subagent that messages and finishes.
        self.send(PROMPT_B)
        wait_for("turn B's end", 300, lambda: self.turn_done("turn B done"), during=self.watch_prompts)
        time.sleep(3)
        frame_b = self.screen()
        self.save("frame-b-done.txt", frame_b)
        count_b = self.unread()

        # Turn C: an async question, its line in the band beside the count.
        self.send(PROMPT_C)
        wait_for("turn C's end", 300, lambda: self.turn_done("turn C done"), during=self.watch_prompts)
        try:
            wait_for("the question's line", 20, lambda: BESIDE.search(self.screen()))
        except TimeoutError:
            pass
        frame_c = self.screen()
        self.save("frame-c-asked.txt", frame_c)
        # Prompt C read turn B's closing message: the count the resume should keep.
        count_c = self.unread()
        self.stop()

        # Resumed: the count again, then a reply to B, which has finished.
        self.start(resume=True)
        byline_b = 'from subagent "%s"' % TASK_B
        try:
            wait_for("the resumed band", 60, lambda: byline_b in self.screen() and UNREAD.search(self.screen()))
        except TimeoutError:
            pass
        time.sleep(3)
        frame_resumed = self.screen()
        self.save("frame-resumed.txt", frame_resumed)
        count_resumed = self.unread()

        # ctrl+L on the empty prompt, on a screen too short for the whole report: B's message comes into view, then the next unread.
        base.subprocess.run(self.tmux + ["resize-window", "-t", "t", "-y", "24"], capture_output=True)
        time.sleep(2)
        seen_before = byline_b in self.screen()
        toasts_before = self.toasts(NOT_DRAWN)
        self.keys("C-l")
        time.sleep(2)
        first_next = self.screen()
        self.save("frame-next-1.txt", first_next)
        self.keys("C-l")
        time.sleep(2)
        second_next = self.screen()
        self.save("frame-next-2.txt", second_next)
        refused = self.toasts(NOT_DRAWN) - toasts_before
        # The prompt's own line: the last that opens with the prompt's mark (the transcript's prompts open with it too).
        typed = [line for line in second_next.splitlines() if line.startswith("❯")][-1:]
        typed = [line for line in typed if line.strip() != "❯"]
        base.subprocess.run(self.tmux + ["resize-window", "-t", "t", "-y", "60"], capture_output=True)
        time.sleep(2)
        b_before = {path: len(rows) for path, rows in self.sub_rows().items()}
        replied_b = self.reply(TASK_B, WORD_B)
        resumed_b = None
        try:
            resumed_b = wait_for("B resumed with the reply", 180, lambda: next(
                (path for path, rows in self.sub_rows().items()
                 if any(REPLY_LINE in json.dumps(r) and WORD_B in json.dumps(r) for r in rows[b_before.get(path, 0):])
                 and any(r.get("type") == "assistant" for r in rows[b_before.get(path, 0):])), None))
        except TimeoutError:
            pass
        time.sleep(8)
        entries = self.inbox()
        self.save("frame-b-replied.txt", self.screen())
        count_before_chord = self.unread()
        self.keys("Enter")
        time.sleep(2)
        count_read_all = self.unread()
        self.save("frame-read-all.txt", self.screen())
        disabled_off = self.slash("/inbox off", "Inbox reads disabled")
        time.sleep(2)
        doc_after_off = self.inbox_doc()
        rows = self.rows()
        subs = self.sub_rows()
        self.stop()

        # 0. Default off (`ENABLE_INBOX_READS` unset) + `/inbox on` forward-only.
        self.check("0 default off writes no inbox file or unread UI; /inbox on enables forward-only",
                   count_a == 0 and not file_before_on and not read_btn_while_off
                   and enabled_on and count_after_on == 0
                   and isinstance(doc_after_on, dict) and doc_after_on.get("reads") is True,
                   "count_a %d; file_before_on %s; read_btn_while_off %s; enabled_on %s; count_after_on %d; doc_after_on %s" % (
                       count_a, file_before_on, read_btn_while_off, enabled_on, count_after_on, doc_after_on))

        # 1. A's reply: delivered headed, answered, kept in main and drawn, unseen by the main model.
        a_rows = next((rs for rs in subs.values() if any("Which word" in json.dumps(r) for r in rs)), [])
        got = [r.get("type") for r in a_rows if REPLY_LINE in json.dumps(r) and WORD_A in json.dumps(r)]
        answered = self.answered(WORD_A)
        kept = [r for r in rows if r.get("type") == "system" and (r.get("pluginRow") or {}).get("name") == REPLY]
        kept_a = [r for r in kept if WORD_A in json.dumps(r)]
        drawn = "↳ you" in self.read_frame("frame-a-done.txt") and ('replied to subagent "%s"' % TASK_A) in self.read_frame("frame-a-done.txt")
        seen = [r.get("type") for r in rows if r.get("type") in ("user", "assistant", "api-request-blob")
                and REPLY_LINE in json.dumps(r)]
        self.check("1 a running subagent is replied to from the prompt, the main model none the wiser",
                   replied_a and bool(got) and answered and len(kept_a) == 1 and drawn and not seen,
                   "pressed %s; rows in A carrying the reply %s; A answered with it %s; kept in main %d; drawn %s; "
                   "main rows carrying the reply line %s" % (replied_a, got or "none", answered, len(kept_a), drawn,
                                                             seen or "none"))

        # 2. The count, before and after the resume.
        self.check("2 the band counts the unread, the same after a resume",
                   count_b >= 2 and count_c >= 2 and count_resumed == count_c,
                   "after turn B %d, after turn C %d, resumed %d" % (count_b, count_c, count_resumed))

        # 3. B, finished before the resume, resumed with the reply.
        kept_b = [r for r in kept if WORD_B in json.dumps(r)]
        # B's first message, the one replied to (resumed, B may message again: a new unread entry).
        replied_to = [e for e in entries if e.get("kind") == "subagent" and e.get("task") == TASK_B][:1]
        marked = len(replied_to) == 1 and replied_to[0].get("read") is True and replied_to[0].get("replied") is True
        self.check("3 a reply resumes a subagent that finished before the session was resumed",
                   replied_b and resumed_b is not None and len(kept_b) == 1 and marked,
                   "pressed %s; resumed in %s; kept in main %d; its message in the inbox %s" % (
                       replied_b, resumed_b and os.path.basename(resumed_b), len(kept_b), replied_to))

        # 4. Read all.
        self.check("4 Enter on the empty prompt clears the count", count_before_chord >= 1 and count_read_all == 0,
                   "unread before it %d, after it %d" % (count_before_chord, count_read_all))

        # 5. The count on the question's line, the view's line under it, a blank line apart.
        lines = frame_c.splitlines()
        at = next((i for i, line in enumerate(lines) if BESIDE.search(line)), None)
        gap = lines[at + 1] if at is not None and at + 1 < len(lines) else "missing"
        under = lines[at + 2] if at is not None and at + 2 < len(lines) else ""
        self.check("5 the count stands on the open question's line, right of its buttons",
                   at is not None and gap.strip() == "" and "to-human view" in under,
                   "the line %r; under it %r" % (lines[at].strip() if at is not None else
                                                  next((l.strip() for l in lines if "open question" in l), None), under.strip()))

        # 6. ctrl+L on the empty prompt.
        self.check("6 ctrl+L on the empty prompt brings each unread message into view, granted, typing nothing",
                   not seen_before and byline_b in first_next and not TURN_C_MESSAGE.search(first_next)
                   and bool(TURN_C_MESSAGE.search(second_next))
                   and refused == 0 and not typed,
                   "B's message on the short screen before %s, after the first press %s; turn C's message after "
                   "the first %s, after the second %s; scrolls refused %d; typed into the prompt %s" % (
                       seen_before, byline_b in first_next, bool(TURN_C_MESSAGE.search(first_next)),
                       bool(TURN_C_MESSAGE.search(second_next)), refused, typed or "nothing"))

        # 7. `/inbox off` persists `reads: false`.
        self.check("7 /inbox off disables tracking and persists reads: false",
                   disabled_off and isinstance(doc_after_off, dict) and doc_after_off.get("reads") is False,
                   "disabled_off %s; doc_after_off %s" % (disabled_off, doc_after_off))
        return all(ok for _, ok in self.results)

    def toasts(self, text):
        """How many of the plugin's toasts so far carry `text`, in the debug log."""
        try:
            with open(self.debug) as f:
                return sum(1 for line in f if "$.ui.toast (to-human)" in line and text in line)
        except FileNotFoundError:
            return 0

    def read_frame(self, name):
        path = os.path.join(self.root, name)
        return open(path).read() if os.path.exists(path) else ""


wait_for = base.wait_for


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--model", default="haiku")
    parser.add_argument("--permission-mode", default="default")
    args = parser.parse_args()
    live = Inbox(args.keep, args.model, args.permission_mode)
    try:
        ok = live.run()
    finally:
        live.cleanup()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
