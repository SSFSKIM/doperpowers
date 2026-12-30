#!/usr/bin/env python3
"""The rig of a session's home (test_home.py, test_home_paths.py): two machines as two homes in one process, one
repository with a hub, one session's engine stood in for, and the logs carried between them by a stand-in that refuses
what the hub refuses."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import json
import os
import shutil
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from test_threads_stopped import Rig  # noqa: E402
from test_threads import sminos as S, threads  # noqa: E402
import sminos_home as H  # noqa: E402

HUB = {"url": "http://127.0.0.1:9", "org": "org-1"}
DESK = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1c"     # a channel (version 8)

OP = "op-1"


def body(frame):
    """A frame as the engine keeps it of the envelope it was sent in."""
    return frame.partition("\n")[2].rpartition("\n")[0]


class Two(Rig):
    """Machines `ma` (the rig's own) and `mb`, one repository at one path, each with its own homes."""

    def setUp(self):
        super().setUp()
        self.env = {"ma": (os.environ["HOME"], os.environ["SMINOS_HOME"]),
                    "mb": (os.path.join(self.home, "hb"), os.path.join(self.home, "sb"))}
        os.makedirs(os.path.join(self.env["mb"][0], ".claude", "sessions"))
        os.makedirs(self.env["mb"][1])
        self.logs = {}
        self.addCleanup(os.environ.pop, "DAEMON_HOST", None)
        for name in ("mb", "ma"):
            self.at(name)
            self.p = self.project_of(self.root)
            path = os.path.join(self.p.home, "project.json")
            with open(path) as f:
                info = json.load(f)
            S.write_json(path, {**info, "hub": HUB})
            S.forget_caches()
            self.p = self.logs[name] = S.known_project(self.p.id)
        self.hub = {}        # (project, writer) → [its events, or a tombstone], as the hub holds them
        self.bound = {}      # session → (the machine it is bound to, home)

    def at(self, name):
        os.environ["HOME"], os.environ["SMINOS_HOME"] = self.env[name]
        os.environ["DAEMON_HOST"] = name
        self.here, self.p = name, self.logs.get(name, self.p)
        S.forget_caches()
        S._TINDEX.at = None
        S._TINDEXES.clear()

    @contextlib.contextmanager
    def on(self, name):
        was = self.here
        self.at(name)
        try:
            yield
        finally:
            self.at(was)

    # the hub's stand-in

    def channel(self, cid=DESK, name="desk"):
        """A channel known on both machines."""
        for m in self.env:
            with self.on(m):
                S.register_if_absent(S.make_project(cid, name, "", "", HUB))
        S.forget_caches()

    def known(self):
        S.forget_caches()
        return [p for p in map(S.known_project, H._logs_here()) if p is not None]

    def up(self, name, most=None):
        """The machine's own events the hub lacks, `most` of a writer at a time, by the hub's rule: a `joined`,
        `state` or `retired` of a session bound to another machine is withheld, a `moved` from the one it is bound to
        binds it. What it answers is kept as the uplink keeps a `have`."""
        with self.on(name):
            for p in self.known():
                have, withheld = {}, {}
                for path in S._store_paths(p, "log"):
                    events = S._log_file_events(path)
                    if not events or not events[0]["writer"].startswith(name + "/"):
                        continue
                    w = events[0]["writer"]
                    sid = S.writer_session(w)
                    held = self.hub.setdefault((p.id, w), [])
                    waits = H.held_from(p, sid) if sid else None
                    for e in events[len(held):][:most]:
                        if waits is not None and e["seq"] > waits.get(w, 0):
                            break
                        held.append(e if self.takes(name, sid, e) else dict(e, kind="void"))
                    if held:
                        have[w] = len(held)
                        withheld[w] = [e["seq"] for e in held if e["kind"] == "void"]
                S.write_json(os.path.join(p.home, S.UPLINK_STATE),
                             {"archive_have": {"have": have, "withheld": {w: x for w, x in withheld.items() if x}},
                              "withheld": {w: x for w, x in withheld.items() if x}})

    def takes(self, name, sid, e):
        home = threads.home_of(e)
        if e["kind"] == "moved":
            at, n = self.bound.get(sid, (name, 0))
            if at != name or home <= n:
                return False
            self.bound[sid] = (e["to"]["machine"], home)
        elif e["kind"] in ("joined", "state", "retired") and sid:
            return self.bound.setdefault(sid, (name, 0))[0] == name
        return True

    def down(self, name, most=None):
        """The other machines' events the hub holds, written into the machine's logs, `most` of a writer at a time."""
        with self.on(name):
            known = {p.id: p for p in self.known()}
            for (pid, w), held in self.hub.items():
                if w.startswith(name + "/") or pid not in known:
                    continue
                path = S.writer_path(known[pid], w)
                have = len(S._log_file_events(path))
                with open(path, "a") as f:
                    for e in held[have:][:most]:
                        f.write(json.dumps(dict(e, verified={"signer": {
                            "kind": "machine", "ref": "ref-" + w.partition("/")[0], "keyId": "k"}})) + "\n")
            for sid, m in H.awaiting():   # as the uplink does (Link.hear_moves)
                if H.heard(S.known_project(m["project"]), sid, m["awaits"]):
                    H.moved_seen(sid, m["op"])

    def sync(self):
        for name in self.env:
            self.up(name)
        for name in self.env:
            self.down(name)
        S.forget_caches()

    # a session, as its engine would show it

    def restarted(self, kind="interactive"):
        """Another process of the session, its inbox empty and nothing of it read."""
        if self.sid in self.inboxes:
            os.unlink(self.inboxes.pop(self.sid))
        self.taken[self.sid] = 0
        _, self.proc = self.live(sid=self.sid, inbox=True, kind=kind)

    def stops(self):
        self.end(self.proc)
        os.unlink(self.inboxes.pop(self.sid))   # what waited in it unread is gone with the process

    def got(self):
        """The messages its process holds, by their text, in order."""
        return [m for t in self.inbox(self.sid) for m in t.split("\n") if m[:2] in ("m-", "f-")]

    def read(self, sid, n=None):
        """The session reads the next `n` messages in its inbox: they become rows of its transcript."""
        got = self.inbox(sid)
        at = self.taken.get(sid, 0)
        with open(S.transcript_now(sid), "a") as f:
            for text in got[at:] if n is None else got[at:at + n]:
                f.write(json.dumps({"type": "attachment", "sessionId": sid, "attachment": {
                    "type": "queued_command", "prompt": "envelope", "origin": {"kind": "peer", "body": body(text)}}})
                        + "\n")
                at += 1
        self.taken[sid] = at

    taken = {}

    def say_to(self, sid, text, writer=None, **fields):
        w = writer or S.writer_id(self.sender)
        fields.setdefault("to", [{"session": sid, "alias": "alpha"}])
        return S.log_append(self.p, w, "say", **{"from": "peer", "text": text, **fields})

    def begin(self):
        self.taken = {}
        self.sender = str(uuid.uuid4())
        self.sid, self.proc = self.opened(inbox=True)
        self.tid = threads.stamp(self.sid)

    def carry(self, op=OP, src="ma", dst="mb"):
        a, b = (os.path.join(self.env[m][1], "moves", op, "home") for m in (src, dst))
        if os.path.isdir(b):
            return
        shutil.copytree(a, b)
        t = os.path.join(".claude", "projects", "p-work", self.sid + ".jsonl")
        os.makedirs(os.path.dirname(os.path.join(self.env[dst][0], t)), exist_ok=True)
        shutil.copy2(os.path.join(self.env[src][0], t), os.path.join(self.env[dst][0], t))

    def heard(self):
        """What the session's conversation holds, by the bodies of its frames, in order."""
        out = []
        with open(S.transcript_now(self.sid)) as f:
            for line in f:
                text = S._delivered_text(json.loads(line))
                out += [m for m in text.split("\n") if m[:2] in ("m-", "f-")]
        return out

    def move(self, op=OP, src="ma", dst="mb"):
        """The whole way, step by step, the session's process stopped here and started there."""
        self.at(src)
        H.hold(self.sid, op, {"machine": dst, "ref": "ref-" + dst})
        self.end(self.proc)
        H.export(self.sid, op)
        self.carry(op, src, dst)
        self.at(dst)
        H.install(self.sid, op)
        self.restarted("bg")
        self.at(src)
        H.transfer(self.sid, op)
        self.at(dst)
        H.arrived(self.sid, op, mail=False)
        H.arrived(self.sid, op)
