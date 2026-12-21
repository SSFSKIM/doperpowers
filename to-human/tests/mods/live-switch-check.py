#!/usr/bin/env python3
"""Exercise the fullscreen mode button across long folded runs without model calls.

Reuses live-reload-check's isolated tmux server, home and unreachable gateway.
The kit has no terminal layout: only a real switch shows the report filling in
one message at a time. Count distinct partial reports rather than budgeting
milliseconds on the machine running the check.
"""
import argparse
import json
import re
import runpy
import shutil
import subprocess
import time
import uuid
from pathlib import Path

RELOAD = runpy.run_path(str(Path(__file__).with_name("live-reload-check.py")))
REPO = Path(RELOAD["REPO"])


def history(live, path):
    parent = None

    def row(role, content, **fields):
        nonlocal parent
        message = dict(role=role, content=content)
        if role == "assistant":
            message.update(id="msg_" + str(uuid.uuid4()), model="claude-sonnet-4-6", type="message",
                           stop_reason="end_turn", stop_sequence=None, usage=dict(input_tokens=20, output_tokens=10))
        data = dict(**fields, parentUuid=parent, isSidechain=False, cwd=live.work, sessionId=live.session,
                    userType="external", version="2.1.353", type=role, message=message,
                    uuid=str(uuid.uuid4()), timestamp="2026-12-20T10:00:00.000Z")
        parent = data["uuid"]
        out.write(json.dumps(data, separators=(",", ":")) + "\n")

    with path.open("w") as out:
        for turn in range(30, 40):
            row("user", f"Prompt {turn}")
            for i in range(40):
                if live.args.mixed and i % 4 != 3:
                    call = "toolu_" + str(uuid.uuid4())
                    tool = "Bash" if i % 4 else "MessageAgent"
                    args = dict(command="echo ok") if tool == "Bash" else dict(to="@peer", message=f"Peer note {turn}.{i}.")
                    row("assistant", [dict(type="tool_use", id=call, name=tool, input=args)])
                    row("user", [dict(type="tool_result", tool_use_id=call, content="ok", is_error=False)])
                else:
                    row("assistant", [dict(type="text", text=f"scratch-{turn}-{i} Working notes.")])
            call = "toolu_" + str(uuid.uuid4())
            row("assistant", [dict(type="tool_use", id=call, name="mcp__to-human__message",
                                   input=dict(text=f"Finished {turn}. **No issues** to report.", final=True))])
            row("user", [dict(type="tool_result", tool_use_id=call, content="sent", is_error=False)])
            row("assistant", [dict(type="text", text="Message sent to the human.")], answeredWithoutRequest=True)


def click(live, label):
    y, line = next((y, line) for y, line in enumerate(live.pane().splitlines(), 1) if label in line)
    x = line.index(label) + 4
    live.keys("-H", *(f"{b:02x}" for b in f"\033[<0;{x};{y}M\033[<0;{x};{y}m".encode()))


def settle(live, label, seconds=20, ready=lambda frame: True):
    start = last = time.monotonic()
    frames = []
    while time.monotonic() - start < seconds:
        pane = live.pane()
        frame = (re.findall(r"Finished (\d+)", pane), re.findall(r"scratch-([0-9-]+)", pane),
                 pane.count("working record"), label in pane)
        if not frames or frame != frames[-1]:
            frames.append(frame)
            last = time.monotonic()
        if frame[-1] and ready(frame) and time.monotonic() - last > 0.6:
            print(label, round(1000 * (last - start)), "ms", [(len(m), len(s), w) for m, s, w, _ in frames])
            return frames
        time.sleep(.01)
    raise RuntimeError("Did not settle:\n" + live.pane())


def resume(live):
    path = Path(live.root, "synthetic.jsonl")
    history(live, path)
    live.args.transcript = path
    live.setup()
    style = Path(live.root, "doperpowers")
    (style / ".claude-plugin").mkdir(parents=True)
    (style / ".claude-plugin/plugin.json").write_text(json.dumps(dict(name="doperpowers", version="1.0.0", description="style")))
    shutil.copytree(REPO / "output-styles", style / "output-styles")
    live.dirs.append(str(style))
    Path(live.cfg, "settings.json").write_text(json.dumps(dict(
        outputStyle="doperpowers:to-human", tui="fullscreen", env=dict(TO_HUMAN_FOLD_SUMMARIES="off"),
        prependPlugins=["to-human", "sminos"])))
    live.start()
    RELOAD["wait_for"]("the report", 90, lambda: "working record" in live.pane() and "Finished 39" in live.pane())

    # At startup, resume regroups message calls after the tool registers.
    # A click while that redraw is in flight can still address the old button.
    def idle():
        start = Path(live.log).stat().st_size
        time.sleep(2)
        with open(live.log, "rb") as log:
            log.seek(start)
            return log.read().count(b" ui.render settled") < 5

    RELOAD["wait_for"]("the resume redraws", 60, idle)
    return settle(live, "full transcript", ready=lambda f: len(f[0]) >= 5 and not f[1] and f[2] >= 5)[-1]


def check_switch(live):
    initial = resume(live)
    partial = []
    for _ in range(3):
        click(live, "full transcript")
        full = settle(live, "report only")[-1]
        assert full[0] == ["39"] and full[1][-1:] == ["39-39"] and not full[2], live.pane()
        click(live, "report only")
        frames = settle(live, "full transcript", ready=lambda f: f == initial)
        assert frames[-1] == initial, live.pane()
        partial.append(len({tuple(m) for m, s, _, _ in frames if not s and m != initial[0]}))
    assert sorted(partial)[1] <= 2, f"report refills a message at a time: {partial}"


def check_mixed(live):
    live.args.mixed = True
    check_switch(live)


def check_anchor(live):
    resume(live)
    # A reader away from the bottom stays at the newest message they saw.
    live.keys("PageUp")
    earlier = settle(live, "full transcript")[-1][0][-1]
    assert earlier != "39", live.pane()
    click(live, "full transcript")
    assert earlier in settle(live, "report only")[-1][0], live.pane()
    click(live, "report only")
    assert earlier in settle(live, "full transcript")[-1][0], live.pane()


def check_inside(live):
    resume(live)
    click(live, "full transcript")
    settle(live, "report only")
    for _ in range(12):
        live.keys("PageUp")
        frame = settle(live, "report only")[-1]
        if not frame[0] and frame[1] and frame[1][-1].startswith("37-"):
            break
    assert not frame[0] and frame[1][-1].startswith("37-"), frame
    click(live, "report only")
    report = settle(live, "full transcript")[-1]
    assert len(report[0]) >= 4 and "37" in report[0], report


def check_resize(live):
    resume(live)
    # Older work must remain reachable, both by expanding the window and by
    # scrolling. A screen-sized gap at a run boundary would skip note 38-39.
    click(live, "full transcript")
    settle(live, "report only")
    subprocess.run(live.tmux + ["resize-window", "-t", "t", "-y", "135"], check=True)
    tall = settle(live, "report only", ready=lambda f: len(f[1]) >= 55)[-1]
    assert len(tall[1]) >= 55 and tall[1][-55:] == [f"38-{i}" for i in range(25, 40)] + [f"39-{i}" for i in range(40)], tall


def check_scroll(live):
    resume(live)
    click(live, "full transcript")
    settle(live, "report only")
    notes = set()
    for _ in range(4):
        live.keys("PageUp")
        notes.update(settle(live, "report only")[-1][1])
    assert {"38-39", *(f"39-{i}" for i in range(30))} <= notes, sorted(notes)


def check_export(live):
    resume(live)
    click(live, "full transcript")
    settle(live, "report only")
    # Export reuses mounted answers. Check it before any scroll, and that
    # the terminal followed that new output without a jump to bottom.
    live.keys("-l", "/export history.txt")
    RELOAD["wait_for"]("the command", 5, lambda: "/export history.txt" in live.pane())
    live.keys("Enter")
    RELOAD["wait_for"]("export confirmation", 30, lambda: "Conversation exported" in live.pane())
    exported = Path(live.work, "history.txt").read_text()
    assert re.findall(r"scratch-([0-9-]+)", exported) == [f"{t}-{i}" for t in range(30, 40) for i in range(40)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--to-human", default=str(REPO / "to-human"))
    parser.add_argument("--keep", action="store_true")
    checks = [check_switch, check_mixed, check_anchor, check_inside, check_resize, check_scroll, check_export]
    parser.add_argument("case", nargs="?", choices=[fn.__name__[6:] for fn in checks])
    args = parser.parse_args()
    for check in checks:
        if args.case and check.__name__ != "check_" + args.case:
            continue
        args.mixed = False
        session = RELOAD["Live"](args)
        try:
            check(session)
            print("PASS", check.__name__)
        finally:
            session.cleanup()
