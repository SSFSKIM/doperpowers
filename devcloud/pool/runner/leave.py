"""A machine that goes away: because the coordinator asks (`leave` in what `wait` answers), or by itself when no coordinator has
answered for long.

A yes to the coordinator is a promise not to start anything, so it is on the disk (`store/leaving.json`) before it is said, and
this runner or the next refuses every grant until a `wait` without `leave`, or the next boot, ends it."""

import subprocess
import sys
import threading
import time
import traceback

from .. import wire
from . import machine, outputs, record
from .workspace import Stopped, below

DELIVER_S = 120        # how long the coordinator may take to get what it lacks before the answer is no
FAILING_S = 120        # and an output may fail to arrive
LARGE = 256 << 20      # an output beyond this stays on a disk that stays: sending it costs time and the cloud's price for traffic
SENT_S = 300           # how long the coordinator may take to bring a sent output to its disk
NAMED_S = 86400        # an output past its days that a waiting job names is sent to be kept this long
OUTSIDE = 0.5          # processors in use by what is not the pool's: somebody's work, connected or not
GOING_DOWN_S = 300     # how long a machine told to switch off may take before that counts as failed
POWER_OFF = "sudo -n systemctl poweroff"


def say(text):
    print(text, file=sys.stderr, flush=True)


class No(Exception):
    """Why the machine stays."""


class Leaving:
    def __init__(self, runner):
        self.runner, self.lock = runner, runner.lock
        self.file = runner.store / "leaving.json"
        self.yes = record.read(self.file)       # {"change", "how", "kept_until", "generation", "boot"}
        if self.yes and self.yes["boot"] != machine.boot_id():
            self.stay()
        self.asked = None                       # {"change", "how"} as last heard; whoever works on it looks whether it still is
        self.answer = None                      # what the reports say to it
        self.called = threading.Event()         # `asked` waits for its answer
        self.heard_at = time.monotonic()        # the last answer of a coordinator, or this start
        self.going = False                      # the machine is switching itself off
        self.stays = ""

    def refusal(self):
        """Why no grant is taken, or None."""
        if self.going:
            return "the machine is switching itself off: no coordinator had answered it for long"
        return "the machine is leaving, as the coordinator asked" if self.yes else None

    def stay(self):
        if self.yes:
            self.file.unlink(missing_ok=True)
            wire.sync_dir(self.file.parent)
            self.yes = None

    def hear(self, leave):
        """What `wait` says of it, before the grants of the same answer are taken."""
        with self.lock:
            asked = {"change": leave.get("change"), "how": leave.get("how")} if leave else None
            if asked != self.asked:
                self.asked, self.answer = asked, None
                if self.yes and asked == {k: self.yes[k] for k in asked or ()} and self.yes["generation"] == self.runner.generation:
                    self.answer = self.said()       # by the runner before this one
                elif asked:
                    self.called.set()
                self.runner.news.set()
            if not asked:
                self.stay()

    def anew(self):
        """Another generation of the coordinator: what the one before was told and given does not count. Grants stay refused
        until it has said that the machine is not to go."""
        self.asked = self.answer = None

    def said(self):
        return {"change": self.yes["change"], "ok": True, "kept_until": self.yes["kept_until"]}

    # --- the answer ------------------------------------------------------------------------

    def attend(self):
        """Finds the answer to what is asked. It may take as long as sending gigabytes does."""
        self.called.wait()
        with self.lock:
            asked = self.asked
            if not asked or self.answer:
                self.called.clear()
                return
        try:
            self.make_ready(asked)
        except Stopped:
            pass
        except Exception as error:
            if not isinstance(error, No):
                say(traceback.format_exc())
            with self.lock:
                if self.asked is asked:
                    self.stay()
                    self.answer = {"change": asked["change"], "ok": False, "why": str(error) or repr(error)}
                    self.runner.news.set()

    def make_ready(self, asked):
        """Commits the yes once nothing speaks against it."""
        lacking_since, left = None, {}
        if asked["how"] == "stop":        # or the next boot finds files that may not be whole, and empties the workspace
            for w in list(self.runner.spaces.all.values()):
                if w.holder is None and w.state.get("unsynced") == machine.boot_id() and w.state["job"] is not None:
                    w.settle(w.state["job"], w.state["attempt"])
        while True:
            people = machine.people()
            with self.lock:
                self.still(asked)
                why = self.in_use(people)
                if why:
                    raise No(why)
                lacking = self.lacking()
                owed = [x for x in self.owed() if (x[0].key, x[1]) not in left]
                if not lacking and not owed:
                    yes = {**asked, "kept_until": max(left.values(), default=None), "generation": self.runner.generation,
                           "boot": machine.boot_id()}
                    wire.write_durably(self.file, yes)
                    self.yes = yes
                    self.answer = self.said()
                    self.runner.news.set()
                    return
            if lacking:
                lacking_since = lacking_since or time.monotonic()
                if time.monotonic() - lacking_since > DELIVER_S:
                    raise No(f"the coordinator does not have everything yet of {', '.join(lacking[:5])}")
                time.sleep(0.3)
                continue
            a, path, until = owed[0]
            why = self.send(a, path, until, lambda: self.still(asked), LARGE if asked["how"] == "stop" else None)
            if why and asked["how"] != "stop":
                raise No(f"the output {path} of job {a.job} could not be sent away: {why}")
            if why:
                say(f"{a.key}: {path} stays here: {why}")
                left[a.key, path] = until

    def still(self, asked):
        if self.asked is not asked:
            raise Stopped()

    def in_use(self, people):
        for a in self.runner.attempts.values():
            if a.active:
                return f"job {a.job} is {a.state} here"
        return f"somebody is connected to the machine ({people})" if people else None

    def lacking(self):
        """The attempts of which the coordinator there is now lacks something, or waits for an output to be kept."""
        return [a.key for a in self.runner.attempts.values()
                if not a.active and (not a.acked or a.told != a.version or a.state == "ended" and self.runner.wanted(a))]

    # --- outputs that outlive the machine ---------------------------------------------------------

    def owed(self):
        """[(attempt, path, until when it is kept)] of the outputs that would be lost with the machine."""
        found, now = [], time.time()
        for a in self.runner.attempts.values():
            if a.state != "ended" or not a.outputs:
                continue
            until = int(a.end["ended"] or 0) + wire.KEEP_OUTPUT_S
            if a.key in self.runner.keeping:
                until = max(until, int(now) + NAMED_S)
            if until > now:
                found += [(a, path, until) for path in dict.fromkeys(map(below, a.outputs)) if path and path not in self.sent(a)]
        return found

    def sent(self, a):
        return a.sent["paths"] if a.sent and a.sent["generation"] == self.runner.generation else []

    def send_off(self, a):
        """Brings an ended attempt's outputs to the coordinator's disk while the machine stays: None, or why not."""
        until = int(a.end["ended"] or 0) + wire.KEEP_OUTPUT_S
        for path in dict.fromkeys(map(below, a.outputs)):
            if path and path not in self.sent(a) and (why := self.send(a, path, until, lambda: None)):
                return why
        return None

    def send(self, a, path, until, still, most=None):
        """Brings an output to the coordinator's disk, unless it has more than `most` bytes: None, or why not. `still` raises
        when nobody wants it any more."""
        while not a.sending.acquire(timeout=1):
            still()
        try:
            return None if path in self.sent(a) else self.sent_away(a, path, until, still, most)
        finally:
            a.sending.release()

    def sent_away(self, a, path, until, still, most):
        r, generation, failing = self.runner, self.runner.generation, None
        while at := outputs.held(r.attempts_at, a.key, path):       # one that is not is no loss: nobody could have it from here
            if not at.is_file() and not at.is_dir():                # nor a pipe or a socket, which would never end
                break
            try:
                tar, mode, length, pieces = outputs.packed(at)
                if a.extents.get(path) not in (None, outputs.extent(at)):       # looked at after the archive's length was taken from it
                    return "not all of it is there any more"
                if most and length > most:
                    return "it is large, and the machine's disk stays"
                wire.request(r.config["coordinator"], r.config["token"], "POST",
                             f"/v1/runner/output?job={a.job}&attempt={a.attempt}&path={outputs.quoted(path)}&mode={mode}&tar={int(tar)}"
                             f"&until={until}", self.while_asked(still, pieces), timeout=SENT_S, headers={"Content-Length": str(length)})
                break
            except wire.WireError as error:
                if error.status < 500 or error.status == 507:
                    return str(error)
                why = str(error)
            except wire.Unreachable as error:
                why = str(error)
            except (OSError, outputs.Unread) as error:
                return f"it cannot be read: {error}"
            failing = failing or time.monotonic()
            if time.monotonic() - failing > FAILING_S:
                return why
            time.sleep(1)
            still()
        with self.lock:
            sent = {"generation": generation, "paths": [*self.sent(a), path]}
            wire.write_durably(a.at / "sent.json", sent)
            a.sent = sent
        return None

    @staticmethod
    def while_asked(still, pieces):
        for piece in pieces:
            still()
            yield piece

    # --- without a coordinator ----------------------------------------------------------------------

    def alone(self):
        """Switches the machine off when no coordinator has answered for `self_stop` seconds and nothing here needs it on.
        Its disk stays, so outputs are no reason against it; an end nobody has heard of is. The time is counted from this
        runner's start at the earliest, never from what one before had noted: that may be long ago."""
        limit = float(self.runner.config["self_stop"])
        time.sleep(min(wire.REPORT_S, limit / 4))
        if time.monotonic() - self.heard_at < limit:
            return
        people, load = machine.people(), self.runner.now
        with self.lock:
            untold = [a.key for a in self.runner.attempts.values() if a.state == "ended" and not a.acked]
            why = self.in_use(people) or untold and f"nobody has heard yet how {', '.join(untold[:5])} ended"
            if not why and load["busy_cores"] > self.runner.config.get("outside_cores", OUTSIDE):       # no job runs here
                why = "something outside the pool works here"
            if not why and time.monotonic() - self.heard_at < limit:
                return
            self.going = not why
        if why:
            if why != self.stays:
                say(f"no coordinator for {limit:.0f} s; the machine stays on: {why}")
            self.stays = why
            return
        say(f"no coordinator for {limit:.0f} s: the machine switches itself off")
        try:
            ran = subprocess.run(["bash", "-c", self.runner.config.get("power_off") or POWER_OFF], stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True, timeout=60)
            if ran.returncode:
                say(f"it cannot: {(ran.stdout + ran.stderr).strip()[:300]}")
            else:
                time.sleep(GOING_DOWN_S)
        except (OSError, subprocess.TimeoutExpired) as error:
            say(f"it cannot: {error}")
        self.going = False
        time.sleep(min(60, limit))
