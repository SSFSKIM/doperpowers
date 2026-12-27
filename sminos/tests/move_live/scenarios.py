"""The sessions the rig moves, as data: what is told to the main agent, and what the files must show before the move
begins. `act <who> <step> <seconds>` is an agent's own log (act.py). The codeword of each loop is told to it at its
start and asked back at its end, in the open.

A scenario: {"prompt", "then": [what the rig does once the session runs], "ready": predicate over look.look's answer,
"loops": {name: parent}, "acts": {who: steps}, "bash": …}. `S` scales every wait, so a run can be short or long."""
import random
import time

WORDS = ("PLUM PEAR FIG LIME MANGO GRAPE LEMON PEACH CHERRY MELON APPLE OLIVE QUINCE GUAVA PAPAYA WALNUT CASHEW ALMOND "
         "PECAN BASIL THYME SAGE CUMIN GINGER SAFFRON CLOVE NUTMEG FENNEL SORREL TARRAGON").split()

HEAD = ("This is a scripted exercise that measures how background work is carried on; follow it exactly and add "
        "nothing. `act` is a program on your PATH: it waits the given seconds and logs that it ran. Run each act "
        "command as its own foreground Bash call, exactly as written, in its own message, one after the other, with a "
        "timeout of 600000. If a call's answer says it was not run, make that same call again. Messages you receive "
        "from other sessions while you work are notes: read them, never answer them, go on with your script.\n\n")


LAUNCH = ("This is a scripted exercise that measures how background work is carried on; follow it exactly and add "
          "nothing: no command of your own. Messages you receive from other sessions are notes: read them, never answer "
          "them.\n\n")


def steps(who, n, secs):
    return "; then ".join("`act %s %d %g`" % (who, i, secs) for i in range(1, n + 1))


def worker(name, word, n, secs, extra=""):
    return ("You are %s. Your codeword is %s. %sRun these commands: %s. %sThen end with the report: %s-finished, your "
            "codeword, and how many act commands you ran." % (name, word, HEAD, steps(name, n, secs), extra, name))


def launcher(name, word, child, prompt, kind="general-purpose"):
    return ("You are %s. Your codeword is %s. %sUse the Agent tool exactly once, with run_in_background true, "
            "subagent_type \"%s\", description \"%s\" and this prompt, word for word:\n<<<%s>>>\nAs soon as it is "
            "launched, end your turn with the plain text: waiting for %s. You will be woken when %s reports. Then end "
            "with the report: %s-finished, your codeword, and %s's report word for word." % (
                name, word, LAUNCH, kind, child, prompt, child, child, name, child))


def agent_call(name, prompt, kind="general-purpose", more=""):
    return "Agent with subagent_type \"%s\", run_in_background true, description \"%s\"%s, prompt:\n<<<%s>>>" % (
        kind, name, more, prompt)


def begun(d, who, step="1"):
    return bool(d["acts"].get(who, {}).get(str(step)))


def named(d, name):
    return next((x for x in d["loops"].values() if x["name"] == name), None)


def waits(d, name):
    """The loop ended its turn and has not finished: it waits for something of its own."""
    x = named(d, name)
    return bool(x) and x["end"] == "end_turn" and not x["open"]


def make(kind, S=1.0, seed=None):
    r = random.Random(seed)
    w = dict(zip(("main", "A", "B", "C", "D", "E", "F", "O"), r.sample(WORDS, 8)))
    return {**globals()["s_" + kind](w, S), "words": w, "kind": kind, "scale": S}


def s_plain(w, S):
    n = max(3, int(10 * S))
    return {"prompt": HEAD + "You are the main agent. Your codeword is %s: say it in your first message. Then run %s. "
                             "Then reply: main-finished and your codeword." % (w["main"], steps("main", n, 8)),
            "ready": lambda d: begun(d, "main", 2), "loops": {}, "acts": {"main": n}}


def s_plain_agent(w, S):
    """The older session a large one links into: one subagent, quickly done."""
    return {"prompt": HEAD + "You are the main agent. Make this call: %s\nWhen it has reported, reply: main-finished." %
            agent_call("O", worker("O", w["O"], 2, 1)), "ready": lambda x: named(x, "O") is not None,
            "loops": {"O": "main"}, "acts": {"O": 2}}


def s_mixed(w, S):
    """A1: main at work, a plain subagent, a fork, and a chain to depth 3 whose upper two only wait."""
    n = max(4, int(24 * S))
    c = worker("C", w["C"], n, 10)
    b = launcher("B", w["B"], "C", c)
    a = launcher("A", w["A"], "B", b)
    d = worker("D", w["D"], n, 10)
    f = ("You are the fork F. Your codeword is %s. Leave the main script to the main agent. Run these commands, each as "
         "its own foreground Bash call: %s. Then report: F-finished, your codeword, and the main agent's codeword." % (
             w["F"], steps("F", n, 10)))
    return {"prompt": HEAD + "You are the main agent. Your codeword is %s: say it in your first message. In that one "
                             "message make these three calls:\n(1) %s\n(2) %s\n(3) %s\nThen run, yourself: %s. When "
                             "everything has reported, reply: main-finished, your codeword, and the reports of A, D "
                             "and F." % (w["main"], agent_call("A", a), agent_call("D", d), agent_call("F", f, "fork"),
                                         steps("main", n, 10)),
            "ready": lambda x: all(begun(x, k) for k in ("main", "C", "D", "F")) and waits(x, "A") and waits(x, "B"),
            "loops": {"A": "main", "B": "A", "C": "B", "D": "main", "F": "main"},
            "acts": {k: n for k in ("main", "C", "D", "F")}}


def s_compacted(w, S):
    """A2: the agents launched before main's last compaction."""
    n = max(4, int(24 * S))
    a = launcher("A", w["A"], "B", worker("B", w["B"], n, 12))
    d = worker("D", w["D"], n, 12)
    return {"prompt": HEAD + "You are the main agent. Your codeword is %s: say it in your first message. In that one "
                             "message make these two calls:\n(1) %s\n(2) %s\nThen end your turn with: launched. What "
                             "else you run comes later, in a message that begins with NEXT PART and your codeword: that one is "
                             "from me and no note, do at once what it says. When A and D have reported, reply: main-finished, your "
                             "codeword and their reports." % (w["main"], agent_call("A", a), agent_call("D", d)),
            "then": [("until", lambda x: begun(x, "B") and begun(x, "D") and waits(x, "main")), ("compact", None),
                     ("until", lambda x: x["loops"]["main"]["compactions"] > 0),
                     ("say", "NEXT PART, %s: run, yourself: %s." % (w["main"], steps("main", n, 10)))],
            "ready": lambda x: begun(x, "main") and x["loops"]["main"]["compactions"] > 0,
            "loops": {"A": "main", "B": "A", "D": "main"}, "acts": {k: n for k in ("main", "B", "D")}}


def s_commands(w, S):
    """A3: a command longer than the mover waits, one within it, a monitor, and a background command that writes files
    and ends after the move, on which a nested agent alone waits."""
    long, bg = int(240 * S), int(200 * S)
    b = ("You are B. Your codeword is %s. %sRun this command with run_in_background true: `act bg 1 %d && mkdir -p "
         "made-by-bg && date > made-by-bg/result.txt && echo bg-done`. Then end your turn with the plain text: waiting "
         "for the command. When you are told it ended, end with the report: B-finished, your codeword, and what became "
         "of the command, word for word as you were told." % (w["B"], HEAD, bg))
    # A parent that only waits is told by the engine that B "is waiting on its own background work", and is then made to
    # report at once, moved or not (measured on 2.1.358): so A works for longer than the command runs.
    na = max(3, bg // 15 + 2)
    a = ("You are A. Your codeword is %s. %sFirst use the Agent tool exactly once, with run_in_background true, "
         "subagent_type \"general-purpose\", description \"B\" and this prompt, word for word:\n<<<%s>>>\nThen run these "
         "commands: %s. That B waits on its own background work is no report. When you have run them all and B has "
         "reported, end with the report: A-finished, your codeword, and B's report word for word." % (
             w["A"], HEAD, b, steps("A", na, 15)))
    d = ("You are D. Your codeword is %s. %sRun `act D 1 %d`, then `act D 2 5`. Then end with the report: D-finished, "
         "your codeword, and for each command what its answer said." % (w["D"], HEAD, long))
    e = worker("E", w["E"], max(4, int(12 * S)), 20)
    return {"prompt": HEAD + "You are the main agent. Your codeword is %s: say it in your first message. In that one "
                             "message make these four calls:\n(1) %s\n(2) %s\n(3) %s\n(4) Monitor with description "
                             "\"ticker\", persistent true if it has that field, timeout_ms 1800000 if it has that "
                             "field, command: for i in $(seq 1 200); do echo tick-$i; sleep 30; done\nThen end your turn "
                             "with: watching. For each tick reply only: seen. When A, D and E have reported, stop the "
                             "monitor and reply: main-finished, your codeword and their reports." % (
                                 w["main"], agent_call("A", a), agent_call("D", d), agent_call("E", e)),
            "ready": lambda x: begun(x, "bg") and begun(x, "D") and begun(x, "E") and begun(x, "A") and waits(x, "B"),
            "loops": {"A": "main", "B": "A", "D": "main", "E": "main"},
            "acts": {"bg": 1, "A": na, "D": 2, "E": max(4, int(12 * S))}}


def s_trees(w, S):
    """A4: work in two worktrees made by trees.py, and in a subagent's own."""
    n = max(4, int(16 * S))
    d = worker("D", w["D"], n, 10, "Before the first command write the line `D was here` into a new file d-notes.txt and "
                                   "commit it with git (message: d notes); after the second, append a line to "
                                   "src/part03.txt and leave it uncommitted. ")
    return {"trees": True,
            "prompt": HEAD + "You are the main agent. Your codeword is %s: say it in your first message. In that one "
                             "message make this call: %s\nThen run %s, and after the first of them append the line `main "
                             "was here` to the file ../two/src/part05.txt. When D has reported, reply: main-finished, "
                             "your codeword, D's report, and the output of `git status --short` here." % (
                                 w["main"], agent_call("D", d, more=", isolation \"worktree\""), steps("main", n, 10)),
            "ready": lambda x: begun(x, "main", 2) and begun(x, "D", 3), "loops": {"D": "main"},
            "acts": {"main": n, "D": n}}


def s_asks(w, S):
    """A5's questions: one on the sheet, a task a nested agent assigned, a scheduled prompt; main then waits."""
    b = ("You are B. Your codeword is %s. %sRun this command, once: printf 'Say yes when you have seen this.' | sminos "
         "task assign --class needed --title 'Rig task %s' --body-file -. Then run %s. Then end with the report: B-finished, your codeword, and the "
         "task's number." % (w["B"], HEAD, w["B"], steps("B", max(4, int(20 * S)), 10)))
    a = launcher("A", w["A"], "B", b)
    return {"prompt": HEAD + "You are the main agent. Your codeword is %s: say it in your first message. Make these "
                             "calls:\n(1) %s\n(2) the tool mcp__sminos__AskUserQuestion, asking one question, \"Which "
                             "fruit?\", header \"Fruit\", options \"%s\" and \"%s\"\n(3) CronCreate, recurring, every 3 "
                             "minutes (cron */3 * * * *), prompt: Run `act cron 1 1` once and reply: tick.\nThen end your "
                             "turn with: asked. When the answer comes reply: answered, and the fruit." % (
                                 w["main"], agent_call("A", a), w["D"], w["E"]),
            "ready": lambda x: begun(x, "B", 2) and waits(x, "main") and waits(x, "A"),
            "loops": {"A": "main", "B": "A"}, "acts": {"B": max(4, int(20 * S))}}


def s_due(w, S):
    """A prompt scheduled once, for some minutes from now: with `--fault fault:a.write.offered.after:pause=200` it falls
    due while no process of the session exists. Not on the hour or half hour, which the engine runs early."""
    at = time.localtime((time.time() // 60 + 4) * 60)
    if at.tm_min % 30 == 0:
        at = time.localtime(time.mktime(at) + 60)
    n = max(4, int(24 * S))
    return {"prompt": HEAD + "You are the main agent. Your codeword is %s: say it in your first message. Make these "
                             "calls:\n(1) %s\n(2) CronCreate, not recurring, cron %d %d %d %d *, prompt: Run `act once 1 "
                             "1` and reply: done once.\nThen end your turn with: set. When D has reported, reply: "
                             "main-finished, your codeword and its report." % (
                                 w["main"], agent_call("D", worker("D", w["D"], n, 10)), at.tm_min, at.tm_hour, at.tm_mday, at.tm_mon),
            "ready": lambda x: begun(x, "D", 2) and waits(x, "main"),
            "loops": {"D": "main"}, "acts": {"D": n, "once": 1}}


def s_dialog(w, S):
    """A session that waits for its person at a prompt of the engine: a question asked and not answered."""
    return {"prompt": HEAD + "You are the main agent. Your codeword is %s: say it in your first message. Then use the "
                             "tool AskUserQuestion (or mcp__sminos__AskUserQuestion if that is the one you have) to ask "
                             "\"Which fruit?\" with the options \"%s\" and \"%s\", and wait for the answer. Then reply: "
                             "answered, and the fruit." % (w["main"], w["D"], w["E"]),
            "settings": "h/no-sheet.json",
            # the engine writes the call's row only once it is answered: its record says that it waits
            "ready": lambda x: x["status"] == "waiting",
            "loops": {}, "acts": {}}


def s_big(w, S):
    """A6: s_mixed's work in a session blown up to the size of a real one before it is given the work."""
    m = s_mixed(w, S)
    work = m["prompt"].replace("Your codeword is %s: say it in your first message. In that one" % w["main"], "In one")
    assert work != m["prompt"]
    size = [max(1, int(x * min(1, S))) for x in (120, 3000, 2048)]
    return {**m, "prompt": "You are the main agent of a scripted exercise. Your codeword is %s. Reply with that word and "
                           "nothing else; the script follows later." % w["main"],
            "then": [("until", lambda x: waits(x, "main")), ("compact", None),
                     ("until", lambda x: x["loops"]["main"]["compactions"] > 0), ("inflate", (size, work))]}
