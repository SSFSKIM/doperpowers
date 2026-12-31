"""`devcloud run`: the worktree as it is becomes a job, its output is followed, and its status is the command's.
`logs --follow` comes back to the same stream."""

import json
import math
import os
import re
import shlex
import signal
import sys
import time

from .common import (LEFT, NO_STATUS, REFUSED, UNREACHABLE, ClientError, Left, clock, number, pending, seconds, session,
                     settings, size, span)
from .repository import Reading, Repository

SUBMIT_S = 120      # how long an unanswered submission is repeated before it is left to who asked
FOLLOW_S = 900      # and a stream, awake: the clock this is taken from stands still while a Mac sleeps
WAIT_S = 25         # how long the coordinator may hold a request for output
REASON_S = 600      # a wait whose reason stays the same is told again after this
SOON_S = 20         # a start after a preparation this short is not told
REST_S = 30         # how long the end of the output may trail the end of the job
JOINED = 1 << 20    # a pack up to this size goes out in one piece with its submission
OVER = ("finished", "cancelled", "lost")


def say(text):
    print(text, file=sys.stderr, flush=True)


SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def interruptible():
    """From here a Ctrl-C, a SIGTERM or a closed terminal is Left, raised where the client is."""
    for name in SIGNALS:
        if signal.getsignal(name) is not signal.SIG_IGN:        # nohup's wish stands
            signal.signal(name, _stop)


def _stop(signum, frame):
    for name in SIGNALS:
        signal.signal(name, signal.SIG_IGN)     # a second one must not cut off what is said about the first
    sys.unraisablehook = _swallowed
    raise Left()


def _swallowed(ignored):
    """Python drops what is raised while it clears an object away. A Left that met this is raised again, a moment later; whatever
    else an object half made where the signal struck may say is no news."""
    if isinstance(ignored.exc_value, Left):
        signal.signal(signal.SIGALRM, _raise_left)
        signal.setitimer(signal.ITIMER_REAL, .01)


def _raise_left(signum, frame):
    raise Left()


def _note(signum, frame):
    Later.came = True


class Later:
    """Between the coordinator's yes and the first look at the job, a signal waits: what is said then names the job."""
    came = False

    @staticmethod
    def hold():
        for name in SIGNALS:
            if signal.getsignal(name) is _stop:
                signal.signal(name, _note)

    @staticmethod
    def release():
        for name in SIGNALS:
            if signal.getsignal(name) is _note:
                signal.signal(name, _stop)
        if Later.came:
            _stop(None, None)


# --- what is asked ---------------------------------------------------------------------------------------------------

def inside(path):
    """Whether `path` stays below the checkout."""
    clean = os.path.normpath(path) if path else ".."
    return not os.path.isabs(clean) and clean != "." and clean.split(os.sep)[0] != ".."


def named_job(text):
    """`412` or `412:build/bin` as (412, path or None)."""
    job, colon, path = text.partition(":")
    if not job.isdigit() or colon and not inside(path):
        raise ClientError(REFUSED, f"{text!r} names no job's output: write it as <job>:<path below the checkout>, "
                                   "such as 412:build/bin")
    return int(job), os.path.normpath(path) if colon else None


def environment(given):
    env = {}
    for text in given:
        name, sign, value = text.partition("=")
        if not re.fullmatch(r"[A-Za-z_]\w*", name) or not sign and name not in os.environ:
            raise ClientError(REFUSED, f"--env {name}: write NAME=value, or the NAME of a variable that is set here")
        env[name] = value if sign else os.environ[name]
    return env


def shell_line(command):
    """One argument is a shell line as it stands, several are words."""
    return command[0] if len(command) == 1 else shlex.join(command)


def request(args, command):
    """What the arguments alone say of the submission, checked before the worktree is looked at."""
    for path in args.out:
        if not inside(path):
            raise ClientError(REFUSED, f"--out {path}: name a file or directory below the checkout, such as build/report")
    for path in args.only:
        if not inside(path):
            raise ClientError(REFUSED, f"--only {path}: name a file or directory below the checkout, from its root")
    if args.only and args.within is not None:
        raise ClientError(REFUSED, "--in runs in the tree that job left, so there is nothing to send --only of")
    return {"command": shell_line(command), "name": args.name or "", "by": session(),
            "needs": {"cores": args.cores, "gb": args.gb, "gpu": args.gpu or args.risky or args.gpu_gb is not None,
                      "gpu_gb": args.gpu_gb, "alone": args.alone, "risky": args.risky, "os": args.os},
            "limit_s": seconds(args.limit) if args.limit else None, "background": args.background, "once": args.once,
            "on": args.on, "after": [dict(zip(("job", "path"), named_job(text))) for text in args.after],
            "in": args.within, "out": [os.path.normpath(path) for path in args.out], "env": environment(args.env)}


def submission(args, asked, repo, snap):
    project = args.project or repo.project
    if not project:
        raise ClientError(REFUSED, "this repository's origin names no owner/repo for its project. Name it: --project owner/repo")
    return {"key": args.key or os.urandom(16).hex(), "project": project, "worktree": repo.worktree, "commit": snap.commit,
            "base": snap.base, "dirty": snap.dirty, "cwd": repo.cwd, **asked}


# --- handing it over -------------------------------------------------------------------------------------------------

class Handover:
    """One submission until it has an id: repeated under its key, and kept for a later command when no answer comes."""

    def __init__(self, link, asked, snap):
        self.link, self.asked, self.snap = link, asked, snap
        self.sent = False       # whether the coordinator may have it

    def job(self):
        """The Job, once the coordinator holds it on its disk."""
        from .. import wire
        from .snapshot import weight
        key, url = self.asked["key"], self.link.url
        head = json.dumps(self.asked).encode() + b"\n"
        held = self.snap.store.held(url) or None    # None asks first: a whole history is not sent on a guess
        missed, until, pause = 0, None, 0.5
        while True:
            with self.snap.pack(held) as pack:
                size, heavy = weight(pack)
                if heavy:
                    say(heavy)
                self.sent = True
                try:
                    data = self.link.ask("POST", "/v1/jobs", head + pack.read() if size <= JOINED else head,
                                         more=pack if size > JOINED else None, timeout=30 + size / 50_000)[1]
                    job = json.loads(data)
                    Later.hold()
                    self._settled(url, key)
                    return job
                except wire.WireError as error:
                    if error.code == "need-source" and missed < 2:
                        missed, held = missed + (held is not None), list(error.body.get("have") or [])
                        if missed < 2:
                            continue
                    if error.status < 500:
                        raise self.no(error) from None
                    problem = f"{error.status}: {error}"
                except wire.Unreachable as error:
                    problem = str(error)
                except ValueError:
                    problem = "an answer that is not the pool's"
            if until is None:
                until = time.monotonic() + SUBMIT_S
                say(f"no answer from the coordinator ({problem}); repeating it for {span(SUBMIT_S)}, key {key}")
            if time.monotonic() + pause > until:
                raise ClientError(UNREACHABLE, f"no answer from the coordinator ({problem}), so whether the job exists is "
                                               f"not known. {self.keep()}")
            if size > JOINED:       # it may all be there: ask before it is sent again
                held = None
            time.sleep(pause)
            pause = min(5, pause * 2)

    def _settled(self, url, key):
        """What makes the next one cheaper. The job exists by now: a full disk must not keep its number from who asked, who
        would then make a second one."""
        try:
            self.snap.store.remember(url, [c for c in (self.snap.commit, self.snap.base) if c] + self.snap.known)
            pending(key).unlink(missing_ok=True)
        except OSError:
            pass

    def no(self, error):
        from .link import refusal
        if error.code == "need-source":
            return ClientError(REFUSED, "the coordinator still misses part of the source after it was sent. Run it again; if "
                                        "that doesn't help, `git fsck` here or the coordinator's log tells what is wrong")
        if error.code == "key-reused":
            job = error.body.get("id")
            return ClientError(REFUSED, f"the key {self.asked['key']} belongs to {f'job {job}' if job else 'another job'}, "
                                        "which asked for something else. Leave --key out for a new job"
                                        + (f", or follow that one: devcloud logs -f {job}" if job else ""))
        return refusal(error)

    def keep(self):
        """The submission on disk, so that this one can be sent again though the worktree goes on; returns how."""
        key = self.asked["key"]
        try:
            path = pending(key)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            aside = path.with_name(f"{path.name}.{os.getpid()}")
            try:
                with open(aside, "w", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
                    json.dump({"submission": self.asked, "repository": self.snap.repo.record()}, f)
                os.replace(aside, path)
            finally:
                aside.unlink(missing_ok=True)
        except OSError as error:
            return f"It can't be kept for later ({error.strerror}). To learn it, run the same command with --key {key}"
        return f"To learn it, or to submit what the worktree was then: devcloud run --key {key}"


def _kept(args, command):
    """The submission an earlier command left under `--key`, or None."""
    if not args.key:
        return None
    if not re.fullmatch(r"[0-9a-f]{32}", args.key):
        raise ClientError(REFUSED, "--key takes 32 hexadecimal digits: the key an earlier run printed, or 128 random bits")
    try:
        record = json.loads(pending(args.key).read_text())
    except FileNotFoundError:
        if command:
            return None
        raise ClientError(REFUSED, f"no submission is kept under the key {args.key}. Give the command too: "
                                   "devcloud run … -- <command>") from None
    if command and record["submission"]["command"] != shell_line(command):
        raise ClientError(REFUSED, f"the submission kept under this key runs {record['submission']['command']!r}. Leave the "
                                   "command out to send that one, or --key for a new job")
    return record


def submitted(args, command):
    """(the open link, the job), the id alone where the coordinator answers no more."""
    interruptible()
    try:
        kept = _kept(args, command)
        if not kept and not command:
            raise ClientError(REFUSED, "no command. Write it after --, as one shell line in quotes: "
                                       "devcloud run --cores 8 --gb 16 -- 'make && make test'")
        asked, where = kept["submission"] if kept else request(args, command), settings()
        args.within = asked["in"]
        reading = None if kept else Reading()
        from .link import Link          # and what else is only loaded once git is at work
        link = Link(*where)
        link.open()
        return link, _again(link, kept) if kept else _submit(link, args, asked, reading)
    except Left:
        raise ClientError(REFUSED, "stopped before anything was submitted") from None


def run(args, command):
    link, job = submitted(args, command)
    with link:
        if "state" not in job:      # an answer with the id alone
            job = link.call("GET", f"/v1/jobs/{job['id']}")
        if args.within is not None:
            say(f"in the tree of job {args.within} as that job left it: edits made here since are not in it")
        if args.detach:
            print(json.dumps(job) if args.json else job["id"], flush=True)
            say(standing(job))
            return 0
        return follow(link, job["id"], job)


def _submit(link, args, asked, reading):
    from . import snapshot
    repo, only = reading.done(), [os.path.normpath(path) for path in args.only]
    if only and repo.cwd and not any(repo.cwd == path or repo.cwd.startswith(path + "/") for path in only):
        raise ClientError(REFUSED, f"the command would start in {repo.cwd}, which --only leaves out")
    with snapshot.Store(repo.common) as store:
        # In another job's workspace the files are what that job left, so there is nothing to send.
        snap = snapshot.take(repo, store, only) if args.within is None else snapshot.Snapshot(repo, store, None, None, False)
        return _hand(Handover(link, submission(args, asked, repo, snap), snap))


def _again(link, kept):
    """What an earlier command could not hand over, as it was then."""
    from . import snapshot
    asked, repo = kept["submission"], Repository.again(kept["repository"])
    with snapshot.Store(repo.common) as store:
        return _hand(Handover(link, asked, snapshot.Snapshot(repo, store, asked["commit"], asked["base"], asked["dirty"])))


def _hand(handover):
    try:
        return handover.job()
    except Left:
        if not handover.sent:
            raise
        raise ClientError(LEFT, "stopped before the coordinator answered, so whether the job exists is not known. "
                                + handover.keep()) from None


# --- following it ----------------------------------------------------------------------------------------------------

def why(reason, now=None):
    """A Reason in words, with its time where the coordinator has one and its sentence hasn't."""
    if not reason:
        return "the coordinator has not said why yet"
    text = (reason.get("text") or reason.get("kind") or "").rstrip(". ")
    until, now = reason.get("until"), now or time.time()
    if not until or clock(until, now).split()[-1] in text:
        return text
    return f"{text}, until about {clock(until, now)} (in {span(until - now)})" if until > now else \
        f"{text}, longer than expected"


def standing(job):
    """Where a job is, or why it waits."""
    state, name, machine = job["state"], f"job {job['id']}", job.get("machine")
    if state == "queued":
        start = (job.get("estimate") or {}).get("start")
        late = f"; starts about {clock(start)}" if start and start > time.time() + 60 else ""
        return f"{name} waits: {why(job.get('reason'))}{late}"
    if state in OVER:
        return f"{name}: {outcome(job)}"
    if job.get("unknown") or state == "unknown":      # a stream says it by the state alone
        return f"{name} is on {machine}, which has not been heard from; what it did is known when {machine} is back"
    if stands(job):
        return f"{name} on {machine} {job['doing']}. It goes on from there by itself"
    if state == "granted" and (job.get("doing") or "").startswith("waits in the line"):
        return f"{name} {job['doing']}"
    return f"{name} goes to {machine}" if state == "granted" else f"{name} runs on {machine}"


def stands(job):
    """Whether its machine's owner needs the processors just now, so that nothing of it runs."""
    return job["state"] == "running" and (job.get("doing") or "").startswith("stands still")


class Follow:
    """The stream of one job's output from a byte on, and what is said beside it."""

    def __init__(self, link, job, at=0, out=None):
        self.link, self.job, self.at = link, job, at
        self.out = out or sys.stdout.buffer
        self.state = self.machine = self.end = None
        self.told = None                # what was last said of the job's standing, and when

    def tell(self, job):
        """The job's standing on stderr when it is news: the state, the machine, or what holds it up."""
        state, reason, now = job["state"], job.get("reason") or {}, time.monotonic()
        if state in OVER or state != "queued" and not job.get("machine"):
            return
        news = (state, job.get("machine"), [reason.get(name) for name in ("kind", "machine", "holders")]
                if state == "queued" else (stands(job) or "waits in the line" in (job.get("doing") or "")) and job["doing"])
        if self.told and state == "running" and not stands(job) and self.told[0][:2] == ("granted", job["machine"]) and now - self.told[1] < SOON_S:
            return              # it went there a moment ago: that it runs is what was to be expected
        if not self.told or self.told[0] != news or state == "queued" and now - self.told[1] > REASON_S:
            self.told = news, now
            say(standing(job))

    def once(self, wait):
        """One request's worth: whether the job is over and all of its output here."""
        state = f"&state={self.state}" if self.state else ""
        headers, data = self.link.ask("GET", f"/v1/jobs/{self.job}/log?from={self.at}&wait={wait}{state}", timeout=wait + 15)
        if data:
            self.out.write(data)
            self.out.flush()
        self.at = int(headers.get("X-Next") or self.at + len(data))
        self.state = headers.get("X-State") or self.state
        self.machine = headers.get("X-Machine") or self.machine
        self.tell({"id": self.job, "state": self.state, "machine": headers.get("X-Machine"), "doing": json.loads(headers.get("X-Doing") or "null"),
                   "reason": json.loads(headers.get("X-Reason") or "null")})
        if self.state not in OVER:
            return False
        self.end = json.loads(headers.get("X-End") or "null") or {}
        whole = self.end.get("log_bytes")
        return not data if whole is None else self.at >= whole

    def whole(self, enough=lambda: False):
        """Every byte until the job is over, or until it is `enough`, whatever the connection does meanwhile."""
        from .. import wire
        over = lost = None
        pause, told = 0.5, False
        while True:
            at = self.at
            try:
                if self.once(0 if over else WAIT_S) or enough():
                    return
                if told:
                    say("the coordinator answers again")
                lost, pause, told = None, 0.5, False
                if self.end is not None:            # over, its last output still on the way from the machine
                    if over is None or self.at > at:        # it comes in pieces: only a standstill is waited out
                        over = time.monotonic()
                        continue
                    if time.monotonic() - over > REST_S:
                        say("the last bytes of the output have not arrived; look later with: "
                            f"devcloud logs --from {self.at} {self.job}")
                        return
                    time.sleep(1)
                continue
            except wire.WireError as error:
                if error.status < 500:
                    from .link import refusal
                    raise refusal(error) from None
                problem = f"{error.status}: {error}"
            except wire.Unreachable as error:
                problem = str(error)
            now = time.monotonic()
            lost = lost or now
            if now - lost > FOLLOW_S:
                raise ClientError(UNREACHABLE, f"the coordinator has not answered for {span(FOLLOW_S)} ({problem}). Job "
                                               f"{self.job} does not depend on that. {back(self.job, self.at)}")
            if now - lost > 5 and not told:
                told = True
                say(f"no answer from the coordinator ({problem}); the job goes on, and its output here once it is back")
            time.sleep(pause)
            pause = min(5, pause * 2)


def back(job, at=0):
    skip = f"--from {at} " if at else ""
    return f"To come back: devcloud logs -f {skip}{job}. To end it: devcloud cancel {job}"


def follow(link, job_id, job=None, at=0):
    """Streams job `job_id` to stdout and returns the status to exit with."""
    stream = Follow(link, job_id, at)
    try:
        Later.release()
        if job:
            stream.state = job["state"]
            stream.tell(job)
        stream.whole()
        return ended(link, job_id, stream)
    except BrokenPipeError:     # `… | head`: nobody reads on, and Python must not try once more at its exit
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        say(f"the output was closed; job {job_id} goes on. {back(job_id, stream.at)}")
        return LEFT
    except Left:
        say(f"job {job_id} goes on. {back(job_id, stream.at)}")
        return LEFT


# --- its end ---------------------------------------------------------------------------------------------------------

def ended(link, job_id, stream):
    """Says how the job ended, what it used beside what it asked and where the time went; returns the exit status."""
    try:
        job = link.call("GET", f"/v1/jobs/{job_id}", timeout=10)
    except ClientError:         # its end is known, its account isn't
        job = {"id": job_id, "state": stream.state, "end": stream.end}
    say(account(job))
    return status(job)


def status(job):
    end = job.get("end") or {}
    if job["state"] != "finished" or end.get("why") != "exit":
        return NO_STATUS
    if end.get("exit") is not None:
        return end["exit"]
    return 128 + end["signal"] if end.get("signal") else NO_STATUS


def outcome(job):
    """How it ended, and for an end that isn't the command's own what to do about it."""
    end, needs = job.get("end") or {}, job.get("needs") or {}
    kind = end.get("why")
    if job["state"] == "cancelled" or kind == "cancelled":
        return "cancelled"
    if kind == "memory":
        gb, card = needs.get("gb"), needs.get("gpu_gb")
        if card and (end.get("gpu_gb") or 0) > card and (end.get("peak_gb") or 0) < (gb or 0):
            return f"ended for taking more than its {number(card)} GB of the card's memory when the card ran short; run it again with " \
                   f"--gpu-gb {math.ceil(end['gpu_gb'] * 1.25)}"
        return f"ended for taking more than its {number(gb)} GB; run it again with --gb {math.ceil(max((gb or 8) * 1.5, (end.get('peak_gb') or 0) * 1.25))}"
    if kind == "machine-memory":
        return f"ended because its machine had no memory left, though it stayed within its own {number(needs.get('gb'))} GB: others " \
               "there took it. Run it again"
    if kind == "disk":
        return f"ended with {number(end.get('disk_gb'))} GB of files when its machine's disk was all but full: have it delete what it no longer needs, " \
               "such as a second build or an archive, and run it again"
    if kind == "still":
        return "ended because its machine's owner needed the processors for long"
    if kind == "disk-room":
        return "ended because its machine's disk was all but full"
    if kind == "limit":
        return f"ended at its limit of {span(job.get('limit_s') or 0)}; run it again with a longer --limit"
    if kind == "room":
        return "ended because its machine had no more memory to give"
    if kind == "gpu-fault":
        return "ended by a fault on its GPU that its own work caused: a hang or a bad access, which a second run is likely to repeat"
    if job["state"] == "lost" and (job.get("why") or "").startswith("Not started: "):
        return f"did not start: {job['why'].removeprefix('Not started: ').rstrip('. ')}"
    if job["state"] == "lost" and not job.get("began"):
        # Not "did not run": a machine can start a command and be lost before it says so.
        return f"lost, not known to have run: {(job.get('why') or 'the coordinator has not said why').rstrip('. ')}. " \
               "Run it again if a second run is safe"
    if job["state"] == "lost" or kind == "interrupted":
        return f"lost: {(job.get('why') or 'its machine restarted while it ran').rstrip('. ')}. Run it again if that is safe"
    if end.get("exit") is not None:
        return f"exit {end['exit']}"
    return f"killed by signal {end['signal']}" if end.get("signal") else "over, its status not known"


def account(job):
    """The one line at the end."""
    end, needs = job.get("end") or {}, job.get("needs") or {}
    parts = [f"job {job['id']}" + (f" on {job['machine']}" if job.get("machine") else "") + f": {outcome(job)}"]
    began, over = end.get("began") or job.get("began"), end.get("ended") or job.get("ended")
    ran = over - began if began and over else None
    used = []
    if end.get("cpu_s") is not None and ran is not None:
        used.append(f"{number(round(end['cpu_s'] / max(ran, 0.1), 1))} of {number(needs.get('cores'))} cores")
    if end.get("peak_gb") is not None:
        used.append(f"{number(round(end['peak_gb'], 1))} of {number(needs.get('gb'))} GB" if end["peak_gb"] >= 1 else
                    f"{round(end['peak_gb'] * 1000)} MB of {number(needs.get('gb'))} GB")
    if end.get("gpu_gb") and needs.get("gpu"):
        used.append(f"{number(round(end['gpu_gb'], 1))} of {number(needs.get('gpu_gb'))} GPU GB")
    if used:
        parts.append("used " + ", ".join(used) + advice(job, end, ran))
    if end.get("gpu_short") and end.get("why") == "exit":
        parts.append("for a time others on the card left it less than its --gpu-gb: if it got no memory there, run it again")
    off = end.get("gpu_off_s") or 0
    if ran and off >= 120 and off >= ran / 4:
        whole = bool(needs.get("alone"))
        parts.append(f"nothing of it was on the card for {span(off)} of its {span(ran)}, which kept {'the whole machine' if whole else 'it'} from others: "
                     f"do what {'is not timed' if whole else 'needs none'}, such as a build, in a job of its own without {'--alone' if whole else '--gpu'}, "
                     "and bring the result with --after")
    left = job.get("outputs_gb") or {}
    if (gb := sum(left.values())) >= 1:
        most = max(left, key=left.get)
        parts.append(f"its outputs have {number(round(gb, 1))} GB{f', {most} most of them' if len(left) > 1 else ''}: a GB that goes to another machine costs up to "
                     "$0.12, so name in --after only the files that are read there, and leave debug symbols and object files out of --out")
    times = []
    stood = max(0, job["turn"] - job["granted"]) if job.get("turn") and job.get("granted") else 0
    if job.get("submitted") and job.get("granted"):
        times.append(f"waited {span(job['granted'] - job['submitted'] + stood)}{' in the line of ' + job['machine'] if stood else ''}")
    if job.get("granted") and began:
        tree = job.get("workspace") or {}
        kind = "" if not tree else " a new checkout" if tree.get("fresh") else (
            f" job {tree['from']}'s checkout as it was" if job.get("in") is not None else
            f" the checkout job {tree['from']} used, its ignored files (a build tree) kept,") if tree.get("from") \
            else " a used checkout, its ignored files (a build tree) kept,"
        copied = f"{'' if kind.endswith(',') else ','} {size(tree['copied_gb'] * 1e9)} copied from other machines," if tree.get("copied_gb", 0) >= .1 else ""
        times.append(f"prepared{kind}{copied} in {span(max(0, began - job['granted'] - stood))}")
    if ran is not None:
        times.append(f"ran {span(ran)}")
    if times:
        parts.append(", ".join(times))
    return "; ".join(parts)


def advice(job, end, ran):
    """What would have done, for a figure that was given and is more than twice that: it keeps others waiting."""
    asked, better = job.get("asked") or {}, []
    if end.get("why") != "exit":
        return ""
    if asked.get("cores") and end.get("cpu_s") is not None and ran and ran > 20 and \
            (enough := int(end["cpu_s"] / ran * 1.25) + 1) * 2 <= asked["cores"]:
        better.append(f"--cores {enough}")
    if asked.get("gb") and (end.get("peak_gb") or 0) > asked["gb"]:
        return f" (more than its claim, which ends a job where the machine has none to spare: --gb {math.ceil(end['peak_gb'] * 1.25)} next time)"
    if asked.get("gb") and end.get("peak_gb") and (enough := int(end["peak_gb"] * 1.25) + 1) * 2 <= asked["gb"]:
        better.append(f"--gb {enough}")
    return f" ({' '.join(better)} would do)" if better else ""
