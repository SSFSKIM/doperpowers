"""The parts of a session's move as test_move_worker's model has them (in place of sminos_move_parts, by
SMINOS_MOVE_PARTS): a small world in one file, `$MODEL_WORLD/world.json`, that both machines' processes change under
one lock. The machine is the name of SMINOS_HOME, `a` or `b`.

What the world knows of each machine: its process of the session (gated, open or neither), the conversation on its
disk (the numbers of the messages read), what sminos holds of the session there and how far it settled, the hold and
the fence. `events` has every moment one of them changed, `told` what the asker heard. `scenario` is what goes wrong.
"""
import contextlib
import fcntl
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "skills", "sminos", "scripts"))
import sminos_move_journal as J  # noqa: E402
import sminos_move_link as L  # noqa: E402
from sminos_move_journal import Refused  # noqa: E402

OPTIONS = {"model": "opus", "effort": "high", "permission_mode": "auto"}


def me():
    return os.path.basename(os.environ["SMINOS_HOME"])


def root():
    return os.environ["MODEL_WORLD"]


@contextlib.contextmanager
def world(write=True):
    with open(os.path.join(root(), "world.lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        p = os.path.join(root(), "world.json")
        with open(p) as g:
            w = json.load(g)
        try:
            yield w
        finally:   # what a step that failed had come to stays, as on a disk
            if write:
                with open(p + ".new", "w") as g:
                    json.dump(w, g)
                os.replace(p + ".new", p)


def new(scenario):
    machine = {"proc": None, "disk": None, "fence": None, "records": False, "settled": 0, "mail": False, "hold": None,
               "held": None, "plan": None, "kept": None}
    w = {"a": {**machine, "proc": {"pid": 1, "start": "", "gated": False, "open": True}, "disk": [], "records": True, "mail": True},
         "b": dict(machine), "cargo": None, "bundles": {}, "sent": 0, "away": False, "events": [[0, "a", "open"]],
         "told": [], "scenario": scenario, "ids": 1, "looks": 0, "calls": {}}
    with open(os.path.join(root(), "world.json"), "w") as f:
        json.dump(w, f)


def event(w, m, what):
    w["events"].append([time.time(), m, what])


def tick(w):
    """The world goes on by one step: a message is written, and whoever may deliver does."""
    w["sent"] += 1
    for m in "ab":
        x = w[m]
        if x["proc"] and x["proc"]["open"] and x["records"] and x["mail"] and x["held"] is None:
            while x["settled"] < w["sent"]:
                x["settled"] += 1
                x["disk"].append(x["settled"])


def link_up():
    if os.path.exists(os.path.join(root(), "cut")):
        raise L.NoRoute("the link is cut")


def goes_wrong(w, what):
    """Whether the scenario has this fail now: `true` each time, a number so many times."""
    left = w["scenario"].get(what)
    if left is True:
        return True
    if left:
        w["scenario"][what] = left - 1
        return True
    return False


class check:
    @staticmethod
    def there(req):
        return {"machine": me(), "ref": "ref-" + me()}

    @staticmethod
    def again(session, op, link, parts):
        with world() as w:
            return [{"code": "x", "text": "the check says no"}] if goes_wrong(w, "check") else []


class cargo:
    @staticmethod
    def copy(session, op, link, cancelled, folders):
        link_up()
        with world() as w:
            w["cargo"] = {"disk": list(w["a"]["disk"]), "whole": False}
        if cancelled():
            raise Refused("stopped in the middle of a pass")
        return {"bytes": 1, "seconds": 0}

    @staticmethod
    def settle(op, remote):
        assert remote["name"] and remote["host"], remote

    @staticmethod
    def changed_since(op):
        return []

    @staticmethod
    def fresh(session, op):
        with world() as w:
            x = w[me()]
            if x["proc"]:
                raise Refused("a process of the session runs on what would be replaced")
            if x["kept"] is None:
                x["kept"] = list(x["disk"])
            x["disk"] = list(x["kept"])

    @staticmethod
    def fence(session, op):
        with world() as w:
            if w["a"]["proc"]:
                raise Refused("the fence went up around a process that runs")
            if w["a"]["fence"] is None:
                w["a"]["fence"], w["a"]["disk"] = w["a"]["disk"], None
        return {"main": "/fenced", "agents": []}

    @staticmethod
    def unfence(session, op):
        with world() as w:
            if w["a"]["fence"] is not None:
                w["a"]["disk"], w["a"]["fence"] = w["a"]["fence"], None

    @staticmethod
    def final(session, op, link, cancelled, leave=()):
        link_up()
        with world() as w:
            w["cargo"] = {"disk": list(w["a"]["fence"]), "whole": True}

    @staticmethod
    def place(op):
        with world() as w:
            if goes_wrong(w, "disk_full"):
                raise OSError(28, "No space left on device")
            if not w["cargo"]["whole"]:
                raise Refused("the cargo is not whole")
            w["b"]["disk"] = list(w["cargo"]["disk"])

    @staticmethod
    def verify(op):
        with world() as w:
            return {"equal": False, "differs": ["one"]} if goes_wrong(w, "differs") else {"equal": True, "differs": []}

    @staticmethod
    def take_back(op):
        with world() as w:
            if w["b"]["proc"]:
                raise Refused("a process of the session still runs here")
            w["b"]["disk"] = w["b"]["kept"] = None


class home:
    @staticmethod
    def hold(session, op, to):
        with world() as w:
            w["a"]["held"] = op

    @staticmethod
    def release(session, op):
        with world() as w:
            if w["away"]:
                raise Refused("the session lives elsewhere")
            w["a"]["held"] = None

    @staticmethod
    def export(session, op, transcripts):
        with world() as w:
            os.makedirs(J.files(op, "home"), exist_ok=True)
            J.put(J.files(op, "home", "bundle.json"), {"settled": len(w["a"]["fence"])}, durable=False)

    @staticmethod
    def retake(session, op):
        with world() as w:
            w["a"]["records"] = True
            w["a"]["settled"] = len(w["a"]["disk"])

    @staticmethod
    def transfer(session, op):
        with world() as w:
            w["away"], w["a"]["records"] = True, False

    @staticmethod
    def transferred(session, op):
        with world() as w:
            return {"state": "refused", "why": "no"} if goes_wrong(w, "hub_refuses") else {"state": "taken"}

    @staticmethod
    def let_up(session, op):
        pass

    @staticmethod
    def install(session, op):
        with world() as w:
            w["b"]["records"] = True
            w["b"]["settled"] = J.get(J.files(op, "home", "bundle.json"))["settled"]

    @staticmethod
    def uninstall(session, op):
        with world() as w:
            w["b"]["records"], w["b"]["settled"] = False, 0

    @staticmethod
    def arrived(session, op, mail=True):
        with world() as w:
            if J.decision(op) != "committed":
                raise Refused("nobody said that the session lives here now")
            w["b"]["mail"] = w["b"]["mail"] or mail

    @staticmethod
    def moved_seen(session, op):
        with world() as w:
            return {"seen": w["away"] and not w["scenario"].get("log_lags")}


class rest:
    @staticmethod
    def longest(session):
        return 0

    @staticmethod
    def options(session):
        return OPTIONS

    @staticmethod
    def hold(session, op, to, limit_s, ttl_s):
        with world() as w:
            if not w["a"]["proc"]:
                raise Refused("no process to hold")
            w["a"]["hold"] = {"op": op, "until": time.time() + ttl_s}

    @staticmethod
    def state(session, op):
        with world() as w:
            w["looks"] += 1
            hold = w["a"]["hold"]
            if goes_wrong(w, "unread"):
                return {"cannot": "a message was not read"}
            if hold and w["scenario"].get("unwritten"):   # held, and its last row not on the disk until it goes on
                hold["late"] = True
                return {"at_rest": False, "waits_for": [{"id": "main", "state": "writing"}]}
            if w["scenario"].get("until_cancelled") and J.word(op, "cancel") is None:   # however slow the verb's process is
                return {"at_rest": False}
            return {"at_rest": bool(hold) and hold["until"] > time.time() and w["looks"] > 1, "commands": [{"task": "one"}]}

    @staticmethod
    def release(session, op):
        with world() as w:
            if not w["a"]["proc"]:
                raise Refused("no process to let go")
            if (w["a"]["hold"] or {}).get("late"):
                w["scenario"]["unwritten"] -= 1
            w["a"]["hold"] = None

    @staticmethod
    def stop(session, op):
        with world() as w:
            a = w["a"]
            if w.get("stopped"):
                return w["stopped"]
            if goes_wrong(w, "stop") or not a["proc"]:
                raise Refused("the session would not stop")
            if not a["hold"] or a["hold"]["until"] < time.time():
                raise Refused("the session went on again")
            a["proc"] = a["hold"] = None
            event(w, "a", "closed")
            w["stopped"] = {"last": len(a["disk"]), "rest": {"loops": ["main"], "commands": [{"task": "one"}]}}
            return w["stopped"]

    @staticmethod
    def thaw(session, op):
        with world() as w:
            return "running" if w["a"]["proc"] else "gone"


class gate:
    @staticmethod
    def write(session, op, plan):
        assert plan["rest"]["loops"] and plan["at"] and bool(plan["undone"]) == (me() == "a"), plan
        assert me() == "a" or plan["reach"] and plan["changed"]["one"] and plan["files"] and os.path.exists(plan["list"]), plan
        with world() as w:
            if w[me()]["plan"] != "opened " + op:
                w[me()]["plan"] = op

    @staticmethod
    def age(session):
        pass

    @staticmethod
    def proof(session, op):
        with world() as w:
            x = w[me()]
            if not x["proc"]:
                return {}
            last = -1 if goes_wrong(w, "bad_proof") else len(x["disk"])
            return {"session": session, "holds": x["proc"]["gated"], "open": x["proc"]["open"], "last": last,
                    "options": OPTIONS}

    @staticmethod
    def open(session, op):
        with world() as w:
            p = w[me()]["proc"]
            if not p:
                raise Refused("no process to open")
            if me() == "b" and J.decision(op) != "committed":
                raise Refused("opened without A's word")
            w[me()]["plan"] = "opened " + op
            if not p["open"]:
                p["gated"], p["open"] = False, True
                event(w, me(), "open")
            if goes_wrong(w, "dies"):
                w[me()]["mail"] = True
                tick(w)
                w[me()]["proc"] = None
                event(w, me(), "closed")

    @staticmethod
    def revival(session, op):
        return {"tree": True, "done": True, "agents": []}

    @staticmethod
    def clear(session, op):
        with world() as w:
            w[me()]["plan"] = None


def op_here():
    return J.ops()[0]


class Hold:
    def __init__(self, f):
        self.f = f

    def release(self):
        self.f.close()


class engine:
    @staticmethod
    def running(session):
        with world(False) as w:
            return w[me()]["proc"]

    @staticmethod
    def launch(session):
        return {"cwd": "/", "settings": "", "wakeup": "soon"}

    @staticmethod
    def hold_wake(thread, session):
        f = open(os.path.join(os.environ["SMINOS_HOME"], thread + ".resume.lock"), "a")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            raise Refused("the wake lock is taken")
        return Hold(f)

    @staticmethod
    def prepare(session, options, wakeup):
        assert options == (OPTIONS if me() == "b" else None), options
        assert wakeup == (None if J.read(op_here()).get("opening") else "soon"), wakeup

    @staticmethod
    def start(session, cwd, settings):
        with world() as w:
            x = w[me()]
            if x["proc"] or x["disk"] is None or not x["records"]:
                raise Refused("the engine cannot start it")
            if me() == "b" and goes_wrong(w, "start"):
                raise Refused("the engine failed")
            if me() == "b" and goes_wrong(w, "copy"):
                return {"session": "another", "short": "another"}
            w["ids"] += 1
            gated = bool(x["plan"]) and not (me() == "b" and goes_wrong(w, "no_plugin"))
            x["proc"] = {"pid": w["ids"], "start": "", "gated": gated and x["plan"] != "opened " + op_here(),
                         "open": x["plan"] == "opened " + op_here()}
            event(w, me(), "open" if x["proc"]["open"] else "up")
        return {"session": session, "short": session[:8]}

    @staticmethod
    def end(session):
        with world() as w:
            p = w[me()]["proc"]
            if p and p["open"]:
                event(w, me(), "closed")
            w[me()]["proc"] = None


def account(rec):
    return "what did not come"


def tell(rec, kind, text):
    with world() as w:
        if [rec["op"], kind] not in [t[:2] for t in w["told"]]:   # the log knows a telling by its move and kind
            w["told"].append([rec["op"], kind, text])
    return True


def _run(link, verb, args, stdin, timeout, real=L.Link._run):
    """A far verb in a fork of this process at the other home, in place of ssh, a shell and a new Python."""
    if not os.environ.get("MODEL_FORKS"):
        return real(link, verb, args, stdin, timeout)
    import sminos_move_far
    with contextlib.suppress(OSError):
        with open(os.path.join(root(), "cut-at")) as f, open(J.path(J.ops()[0]) if J.ops() else os.devnull) as g:
            if f.read() in g.read():
                open(os.path.join(root(), "cut"), "w").close()
    link_up()
    r, w = os.pipe()
    pid = os.fork()
    if not pid:
        try:
            os.environ["SMINOS_HOME"] = os.path.join(root(), link.host)
            os.dup2(stdin.fileno() if stdin is not None else os.open(os.devnull, os.O_RDONLY), 0)
            os.dup2(w, 1)
            sys.stdout = open(1, "w", closefd=False)
            sys.stdin = open(0, closefd=False)
            sminos_move_far.main([verb, *args])
            os._exit(0)
        finally:
            os._exit(1)
    os.close(w)
    with open(r, "rb") as f:
        said = f.read().decode()
    os.waitpid(pid, 0)
    link_up()
    got = json.loads(said[len(L.MARK):]) if said.startswith(L.MARK) else None
    if got is None:
        raise L.Broken("%s gave no answer to %s" % (link.host, verb))
    if "refused" in got:
        raise Refused(got["refused"])
    return got


L.Link._run = _run
