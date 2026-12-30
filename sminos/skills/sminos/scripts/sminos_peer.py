#!/usr/bin/env python3
"""sminos_peer — machine-to-machine peer RPC client & target executors (Phase 3).

Replaces the retired SSH-based `sminos_on.py` (`devcloud vm ssh` + `--asked-from`).
Every remote `spawn`, `halt`, and `retire` runs through the local `mawsd` endpoint's
short-lived RL10 `peer-hello` door over a mutually authenticated, end-to-end encrypted
`smns-rl2-peer-v1` channel through the blind hub relay, with at-most-once execution
and atomic `peer-query` + `peer-tombstone` crash/disconnect recovery.
"""

import contextlib
import hashlib
import io
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import types

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402
import sminos_policy as policy  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402

STOP_RPC_TIMEOUT_S = 60.0
NEW = "new"
NEW_REMOVED = ("spawn --on new was removed: sminos spawn no longer creates VMs. Create and enroll a host "
               "with `devcloud vm up --enroll`, then spawn onto it with `sminos spawn --on <vm>`")

WAITED_ON = ("spawner-unknown", "welcome-unknown")
EXIT_LATER = 75
RPC_TIMEOUT_S = float(os.environ.get("SMINOS_PEER_TIMEOUT_S", "120"))
QUERY_TIMEOUT_S = float(os.environ.get("SMINOS_PEER_QUERY_TIMEOUT_S", "15"))
RECOVER_IN_PROGRESS_S = float(os.environ.get("SMINOS_PEER_RECOVER_S", "20"))
FRAME_LIMIT = rl10.FRAME_LIMIT
DOOR_OPEN_S = 20.0          # past this no further try at opening the door is begun (PeerDoorClient.__enter__)
DOOR_PAUSES_S = (0.5, 2.0)  # what is waited before the second and the third try

AMBIGUOUS_CODES = frozenset({
    "timeout", "hub-closed", "hub-error", "hub-timeout", "hub-unreachable",
    "channel-closed", "endpoint-gone", "closed", "peer-failed", "door-closed",
})

UNREAD = ("spawn --on: this session's reach could not be read (%s), and a session is opened on another machine only "
          "from one whose reach is known to be this machine's default: nothing was spawned")
GONE = "its record is not settled: no running process of it is found on this machine"
NOT_DEFAULT = ("spawn --on: this session's reach is not this machine's default (%s), and a session opened on another "
               "machine takes that machine's default, which could be wider: nothing was spawned. Spawn it here, or "
               "from a session whose reach is the default")

PEER_REF_RE = re.compile(r"[A-Za-z0-9_-]{16,64}")


# ------------------------------------------------------------------ shared helpers


def said_last(text):
    """(what came before, the last message) of what sminos wrote on standard error:
    each message opens `sminos: ` at a line's start, and die's is the last."""
    at = text.rfind("\nsminos: ") + 1
    last = text[at:]
    return text[:at], (last[len("sminos: "):] if last.startswith("sminos: ") else last).strip()


def child_env():
    """This process's environment, with sminos's interpreter directory first on PATH."""
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
    return env


def clean_exec_env():
    """Child env for target-side peer.spawn / peer.stop executors: strips any parent session markers."""
    env = child_env()
    for k in ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
        env.pop(k, None)
    return env


def expand_home(path):
    """Expand `~` / `~/...` against `sminos.home_dir()`."""
    if path == "~":
        return sminos.home_dir()
    if path.startswith("~/"):
        return os.path.join(sminos.home_dir(), path[2:])
    return path


def git(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=10)
        return r.returncode, (r.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def origin_url(cwd):
    code, out = git(cwd, "config", "--get", "remote.origin.url")
    return out if code == 0 else ""


def spawner_tag(by, qualified):
    """The tag the new thread is given for its spawner: `@<short>`, or `@<project>/<short>` when placed in channels."""
    return "@%s/%s" % (by["project"], by["short"]) if qualified else "@" + by["short"]


def reach_refusal(session):
    """Why remote spawn is refused for `session`'s reach; "" when it is this machine's default."""
    records = sminos.records_module()
    if records.unreadable(session):
        return UNREAD % "its record cannot be read"
    rec = records.read(session)
    if rec is None:
        return UNREAD % ("it has no record yet: its own hook writes one when a turn ends, and this machine's daemon "
                         "once the session has joined")
    peer = sminos.running_now(session)
    if peer is None:
        return UNREAD % GONE
    if not sminos.provenance_settled(rec, peer):
        if records.basis(rec) == "hook" and records.is_final(rec):
            return UNREAD % ("its record is not settled: it is a background job's, which may still take the reach "
                             "of a session it continues; this machine's daemon records a hand-off, and a job that continues "
                             "none spawns from another session")
        return UNREAD % ("its record is not settled: it rests on this machine's defaults alone until its own hook, "
                         "at the end of a turn, or this machine's daemon gives it more")
    audience = sminos.audience_module()
    access, shares, _ = audience.policy_of(rec)
    if access != audience.DEFAULT_ACCESS:
        return NOT_DEFAULT % ("its access is %s" % access)
    if shares:
        return NOT_DEFAULT % "it has shares"
    return ""


def route_refusal(session):
    """Read-only preflight: why this machine or `session` cannot open a thread on another host over peer RPC.
    Returns "" when eligible."""
    enrolled = sminos.enrollment()
    if enrolled is None:
        return ("spawn --on: this machine is not enrolled in the org, so a session on another machine could "
                "tell this one nothing and would not be listed here: nothing was spawned")
    if not rl10.find():
        return "spawn --on: this machine's mawsd endpoint is not serving RL10 (rl10.json missing): nothing was spawned"
    if isinstance(session, str) and sminos.UUID_RE.fullmatch(session):
        why = reach_refusal(session)
        if why:
            return why
        home = sminos.caller_project(sminos.caller_seat())
        if home is None:
            return "spawn --on: no caller project; the child could not reply"
        nc = sminos.not_carried(home, enrolled["org"])
        if nc:
            return ("spawn --on: this session's project %s is not carried by this machine's enrollment (%s), "
                    "so a remote thread could not reply back to you: nothing was spawned" % (home.name, nc))
    return ""


def local_org_fresh():
    """Returns (org_dict_or_none, staleness_reason_or_empty) for ListEnv's live hub presence check (Spec C1).
    Requires daemon running + rl10.json present + daemon/org.json readable + hub_connected is True."""
    if not sminos.sibling_module("sminos_agent_threads").daemon_runs():
        return None, "sminos daemon is not running — live hub presence is unavailable"
    if not rl10.find():
        return None, "mawsd endpoint is not running or not serving RL10 (rl10.json absent) — live hub presence is unavailable"
    try:
        org = sminos.json_at(sminos.org_path())
    except (OSError, ValueError):
        return None, "daemon/org.json is not available yet — waiting for hub presence"
    if not isinstance(org, dict) or not isinstance(org.get("machines"), list):
        return None, "daemon/org.json has no machine directory yet"
    if "hub_connected" not in org:
        # An endpoint older than peer presence (MAWS#1180) sends its org frame without the field, connected or not.
        return None, "this machine's mawsd endpoint does not report hub presence (it predates peer relay: update mawsd)"
    if org.get("hub_connected") is not True:
        return None, "local endpoint is disconnected from the hub — remote machine presence is stale/unavailable"
    return org, ""


# ------------------------------------------------------------------ RL10 peer-hello door client


class PeerDoorError(Exception):
    def __init__(self, code, message, ambiguous=False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.ambiguous = ambiguous


def _wire_lines(frame, limit=FRAME_LIMIT):
    """Serialize frame to newline-terminated JSON lines via DX2 `part` (`index`, `count`, `data`)."""
    uplink = sminos.sibling_module("sminos_uplink")
    return [(line + "\n").encode("utf-8") for line in uplink.to_wire(frame, limit=limit)]


class PeerDoorClient:
    """Short-lived Unix-socket client for mawsd's RL10 `peer-hello` door.

    Opening it sends no operation, so a failed opening is tried again: the
    endpoint restarts, holds a bounded number of these connections, and
    closes one that has sent no hello within 10 s (HELLO_MS in MAWS's
    rl10/server.ts), which a loaded machine can take between two lines."""

    def __init__(self, timeout=RPC_TIMEOUT_S):
        self.timeout = timeout
        self.sock = None
        self.buf = b""
        self.welcome = None

    def __enter__(self):
        began, tried = time.monotonic(), False
        for pause in DOOR_PAUSES_S + (None,):
            try:
                info = rl10.find()   # read again each try: a restarted endpoint has another token
                if not info:
                    raise PeerDoorError("no-endpoint", "local mawsd endpoint is not serving RL10 (rl10.json absent)")
                return self._open(info)
            except PeerDoorError as e:
                # No endpoint at the first look is a machine without one; after a failed opening, one restarting.
                if (e.code == "no-endpoint" and not tried) or pause is None \
                        or time.monotonic() - began + pause > DOOR_OPEN_S:
                    raise PeerDoorError(e.code, "this machine's mawsd endpoint did not take the connection: %s" % e.message)
            tried = True
            time.sleep(pause)

    def _open(self, info):
        # Made before connecting: the endpoint's 10 s for the hello run from the connect, and the first use of the wire
        # codec imports sminos_uplink, which on a loaded machine has taken longer than that alone.
        hello = _wire_lines({"t": "peer-hello", "protocol": dict(rl10.PROTOCOL), "token": info["token"]})
        self.buf = b""
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(min(self.timeout, 10.0))
        try:
            sock.connect(info["socket"])
        except OSError as e:
            sock.close()
            raise PeerDoorError("no-endpoint", "cannot connect to local mawsd RL10 socket: %s" % e)
        self.sock = sock
        try:
            self._send_lines(hello)
            w = self._recv(10.0)
        except PeerDoorError:
            self.close()
            raise
        if not isinstance(w, dict) or w.get("t") != "peer-welcome":
            self.close()
            raise PeerDoorError("door-closed", "local mawsd refused peer-hello (needs mawsd upgrade or bad token)")
        self.welcome = w
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def _send(self, frame):
        self._send_lines(_wire_lines(frame))

    def _send_lines(self, lines):
        try:
            for line in lines:
                self.sock.sendall(line)
        except OSError as e:
            raise PeerDoorError("door-closed", "RL10 peer door write failed: %s" % e, ambiguous=True)

    def _recv(self, timeout):
        self.sock.settimeout(timeout)
        parts = sminos.sibling_module("sminos_uplink").Parts()
        deadline = time.monotonic() + timeout
        while True:
            nl = self.buf.find(b"\n")
            if nl >= 0:
                line = self.buf[:nl]
                self.buf = self.buf[nl + 1:]
                if not line:
                    continue
                try:
                    frame = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    continue
                if isinstance(frame, dict) and frame.get("t") == "part":
                    try:
                        joined = parts.add(frame)
                    except ValueError:
                        continue
                    if joined is not None:
                        return joined
                    continue
                return frame
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise PeerDoorError("timeout", "timed out waiting for RL10 peer door reply", ambiguous=True)
            self.sock.settimeout(rem)
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                raise PeerDoorError("timeout", "timed out waiting for RL10 peer door reply", ambiguous=True)
            except OSError as e:
                raise PeerDoorError("door-closed", "RL10 peer door closed: %s" % e, ambiguous=True)
            if not chunk:
                raise PeerDoorError("door-closed", "RL10 peer door closed unexpectedly", ambiguous=True)
            self.buf += chunk

    def request(self, frame, timeout=None):
        req_id = "req-" + secrets.token_hex(6)
        wait = self.timeout if timeout is None else timeout
        self._send({"id": req_id, **frame})
        reply = self._recv(wait + 5.0)
        if not isinstance(reply, dict):
            raise PeerDoorError("protocol", "invalid reply from RL10 peer door", ambiguous=True)
        return reply


def resolve_target_ref_hint(target_name):
    """Pin a unique live directory identity; never use the machine name as an operation key."""
    try:
        org = sminos.org_strictly()
    except sminos.PositionsUnread:
        return ""
    if not org or org.get("hub_connected") is not True:
        return ""
    matches = [m for m in org["machines"] if isinstance(m, dict) and not m.get("retired")
               and (m.get("ref") == target_name or str(m.get("name") or "").lower() == target_name.lower())]
    ref = matches[0].get("ref") if len(matches) == 1 else None
    return ref if isinstance(ref, str) and PEER_REF_RE.fullmatch(ref) else ""


def recover_peer_op(target_ref, op_id, op_created, timeout=QUERY_TIMEOUT_S, *, source_ref=None, caller="", wait=True):
    """Recovery after an ambiguous mid-flight failure for pinned `(target_ref, op_id, op_created)` (Spec C4).

    Returns:
      ("done", outcome)
      ("refused", code, message)
      ("unknown", reason)       — whenever status cannot be proven terminal
    """
    if not isinstance(target_ref, str) or not PEER_REF_RE.fullmatch(target_ref):
        return ("unknown", "no pinned targetRef available for recovery")

    def ask(kind):
        with PeerDoorClient(timeout=timeout) as door:
            # A different sender would be asking an empty ledger (peer:<sender>:<opId>).
            if source_ref and door.welcome.get("ref") != source_ref:
                raise PeerDoorError("changed", "the sending machine changed")
            # Older doors ignore caller on recovery, even though they honor it on peer-rpc.
            # Each ask opens a new door: mawsd may restart between query and tombstone.
            caps = door.welcome.get("capabilities")
            if caller and not (isinstance(caps, list) and "peer-caller" in caps):
                raise PeerDoorError("unsupported", "update this machine's mawsd to check the calling session")
            return door.request({"t": kind, "targetRef": target_ref, "opId": op_id, "opCreated": op_created,
                                 **({"caller": {"session": caller}} if caller else {}),
                                 "timeoutMs": int(timeout * 1000)}, timeout=timeout)

    deadline = time.monotonic() + (RECOVER_IN_PROGRESS_S if wait else 0)
    while True:
        try:
            q = ask("peer-query")
        except PeerDoorError as e:
            return ("unknown", "peer-query failed (%s): %s" % (e.code, e.message))
        if q.get("opId") != op_id or q.get("targetRef") != target_ref:
            return ("unknown", "peer-query replied for another operation")
        if q.get("t") == "peer-error":
            return ("unknown", "peer-query error (%s): %s" % (q.get("code"), q.get("message")))
        if q.get("t") not in ("peer-result", "peer-queried"):
            return ("unknown", "unexpected peer-query reply: %r" % (q.get("t"),))
        st = q.get("state")
        if st in ("done", "failed") and isinstance(q.get("outcome"), dict):
            return ("done", q.get("outcome"))
        if st == "refused":
            out = q.get("outcome")
            if isinstance(out, dict):
                err = out.get("error") or {}
                return ("refused", q.get("code") or err.get("code") or "refused",
                        q.get("message") or err.get("message") or "refused by target")
            return ("unknown", "peer-query returned refused without a durable outcome")
        if st == "in-progress":
            if time.monotonic() >= deadline:
                return ("unknown", "operation %s is still in-progress on %s" % (op_id, target_ref))
            time.sleep(1.5)
            continue
        if st == "not-received":
            # Fence a late arrival, but peer replies name the machine, not its ledger.
            # A replacement ledger cannot disprove execution under the very same ref.
            try:
                t = ask("peer-tombstone")
            except PeerDoorError as e:
                return ("unknown", "peer-tombstone failed (%s): %s" % (e.code, e.message))
            if t.get("opId") != op_id or t.get("targetRef") != target_ref:
                return ("unknown", "peer-tombstone replied for another operation")
            if t.get("t") not in ("peer-result", "peer-tombstoned"):
                return ("unknown", "unexpected peer-tombstone reply")
            if t.get("ok") is True and t.get("state") in ("tombstoned", None):
                return ("unknown", "a late copy is blocked, but an earlier result may have been lost")
            if t.get("state") in ("done", "failed") and isinstance(t.get("outcome"), dict):
                return ("done", t.get("outcome"))
            if t.get("state") == "refused" and isinstance(t.get("outcome"), dict):
                err = t["outcome"].get("error") or {}
                return ("refused", t.get("code") or err.get("code") or "refused",
                        t.get("message") or err.get("message") or "refused by target")
            if t.get("state") == "in-progress" and time.monotonic() < deadline:
                time.sleep(1.5)
                continue
            return ("unknown", "peer-tombstone did not confirm absence")
        return ("unknown", "peer-query returned state %r" % (st,))


def _extract_outcome(outcome):
    """Unpack sminos_rpc's {state: 'done', result: ...} or {state: 'failed', error: {code, message}}."""
    if outcome.get("state") == "done" and isinstance(outcome.get("result"), dict):
        return True, "", outcome["result"]
    err = outcome.get("error")
    if outcome.get("state") not in ("failed", "refused") or not isinstance(err, dict) or not err.get("code"):
        return False, "unknown", "malformed outcome from target"
    code = "unknown" if err.get("uncertain") or err["code"] == "unconfirmed" else str(err["code"])
    return False, code, str(err.get("message") or "remote operation failed")


def _peer_error_words(target, code, message):
    hints = {
        "target-offline": "%s is offline (check ListEnv)" % target,
        "peer-rpc-disabled": "%s has peer-rpc disabled (`sminos daemon policy --peer-rpc on` or `mawsd endpoint policy --peer-rpc on`)" % target,
        "read-only": "%s is in read-only mode" % target,
        "not-owner-subset": "not authorized to peer-RPC %s (owner-subset check failed)" % target,
        "sminos-no-peer-rpc": "%s's sminos daemon is not connected or needs upgrade for peer-rpc" % target,
        "hub-no-peers": "hub does not support peer relay yet (upgrade desk-hub)",
        "hub-disconnected": "local endpoint is disconnected from the hub",
        "unknown-machine": "unknown target machine '%s' in org directory" % target,
        "wrong-machine": "cannot peer-RPC this machine itself (omit host for local spawn/stop)",
        "ceiling": message,
    }
    return hints.get(code, "%s (%s)" % (message or code, code))


# ------------------------------------------------------------------ initiator: remote spawn


def _target_ref(target, expected=None):
    ref = resolve_target_ref_hint(target)
    if not ref or (expected is not None and expected != ref):
        sminos.die("no current machine ref for %s in the org directory; check ListEnv" % target, 1)
    return ref


def sending_ref():
    ref = (rl10.cutover() or {}).get("ref")
    if not isinstance(ref, str) or not PEER_REF_RE.fullmatch(ref):
        sminos.die("no current machine ref for this machine: nothing was sent", 1)
    return ref


def unknown_words(op_id, target_ref, message):
    # MAWS recognizes a lost StopThread answer by "outcome unknown for".
    return ("outcome unknown for opId %s on targetRef %s: %s. Ask about this operation with `sminos peer-result %s`"
            % (op_id, target_ref, message, op_id))


def recover_result(identity, session, *, wait=True):
    kind, value, *rest = recover_peer_op(**identity, caller=session, wait=wait)
    if kind == "done":
        return _extract_outcome(value)
    if kind == "refused":
        return False, value, rest[0]
    return False, kind, value


def _dispatch(name, args, project, session, identity, timeout):
    """One operation, one send. Only a query and an atomic fence may follow a lost reply."""
    op_id, target_ref = identity["op_id"], identity["target_ref"]
    frame = {"t": "peer-rpc", "target": target_ref, "targetRef": target_ref, "opId": op_id, "opCreated": identity["op_created"],
             "rpc": name, "args": args, "timeoutMs": int(timeout * 1000)}
    if project:
        frame["project"] = project
    if session and sminos.UUID_RE.fullmatch(session):
        frame["caller"] = {"session": session}
    sent = False
    try:
        with PeerDoorClient(timeout=timeout) as door:
            if identity.get("source_ref") and door.welcome.get("ref") != identity["source_ref"]:
                return False, "changed", "nothing was sent: the sending machine changed"
            sent = True
            reply = door.request(frame, timeout=timeout)
    except PeerDoorError as e:
        if not sent:
            return False, e.code, "nothing was sent: %s" % e.message
        reply = {"state": "unknown"}
    if (reply.get("state") == "unknown" or reply.get("code") in AMBIGUOUS_CODES
            or reply.get("targetRef") != target_ref or reply.get("opId") != op_id):
        return recover_result(identity, session)
    if isinstance(reply.get("outcome"), dict):
        return _extract_outcome(reply["outcome"])
    code = reply.get("code") or reply.get("state") or "unknown"
    if reply.get("t") != "peer-error" and reply.get("state") not in ("refused", "unavailable", "failed"):
        code = "unknown"
    return False, code, reply.get("message") or code


def spawn_on(a, track=None, thread=None, *, op_id=None, op_created=None, target_ref=None, on_dispatch=None):
    """Start a persistent thread on another enrolled machine over peer RL2 RPC."""
    track = track if track is not None else {}
    target = str(a.on or "").strip()
    if target == NEW:
        sminos.die(NEW_REMOVED, sminos.EXIT_USAGE)
    if not target or getattr(a, "settings", None) or getattr(a, "stamp", None):
        sminos.die("spawn --on requires a target machine and does not support --settings or --stamp", sminos.EXIT_USAGE)
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    refused = route_refusal(session)
    if refused:
        sminos.die(refused, 1)
    enrolled = sminos.enrollment()
    if target.lower() == enrolled["machine"].lower() or sminos.is_self(target):
        sminos.die("spawn --on: %s is this machine — omit --on to spawn locally" % target, sminos.EXIT_USAGE)
    task = sys.stdin.read() if a.task == "-" else a.task
    if not isinstance(task, str) or not task.strip():
        sminos.die("spawn: no task text", sminos.EXIT_USAGE)

    args = {"task": task}
    for key in ("alias", "cwd", "worktree", "brief", "model", "effort", "permission_mode", "agent"):
        if getattr(a, key, None):
            args[key] = getattr(a, key)
    wanted = getattr(a, "channel", None) or getattr(a, "implicit_channel", None)
    if getattr(a, "no_channel", False):
        args["no_channel"] = True
    elif wanted:
        args["channels"] = [c["id"] for c in sminos.channels_module().for_spawn(wanted, here=False)]

    home = sminos.caller_project(sminos.caller_seat())
    if session:
        caller = next((m for m in sminos.members(home) if m.session == session and m.local), None) if home else None
        if not caller or sminos.not_carried(home, enrolled["org"]):
            sminos.die("spawn --on: no local caller membership in a carried project; the child could not reply", 1)
        report = thread or {}
        args["by"] = {"session": session, "alias": caller.alias or session[:8], "short": session[:8],
                      "project": home.id, "project_name": home.name, "machine": enrolled["machine"],
                      "report_to": report.get("report_to") or "@%s/%s" % (home.id, session[:8])}
        if report.get("by_agent"):
            args["by"]["by_agent"] = report["by_agent"]
    project = ""
    if "cwd" not in args:
        if home is None:
            sminos.die("spawn --on: no project to select a checkout; pass --cwd", 1)
        project = home.id
        cwd = home.root or os.getcwd()
        if not sminos.git_refused(cwd):
            remote = sminos.remote_key(origin_url(cwd))
            if remote:
                args["remote"] = remote

    identity = {"op_id": op_id or "peer-" + secrets.token_hex(16), "op_created": op_created or sminos.now(ms=True),
                "target_ref": _target_ref(target, target_ref), "source_ref": sending_ref()}
    track.update(identity)
    if on_dispatch:
        on_dispatch(identity)
    track["reaching"] = target
    requests = sminos.sibling_module("sminos_agent_threads")
    call = ("peer.spawn", args, project, session, identity, RPC_TIMEOUT_S)
    ok, code, payload = requests.checked_answer({}, _dispatch(*call)) if on_dispatch else requests.direct_peer(*call)
    if not ok:
        if code in ("unknown", "interrupted"):
            track["unknown"] = True
            payload = unknown_words(identity["op_id"], identity["target_ref"], payload)
        track["said"] = "spawn --on %s: %s" % (target, _peer_error_words(target, code, payload))
        sminos.die(track["said"], EXIT_LATER if code in WAITED_ON else 1)
    track["spawned"] = payload
    proj = payload["project"]
    machine = payload["machine"]
    print("seat spawned on %s: %s/%s  [%s / %s]" % (machine, proj.get("name") or proj["id"],
          payload["alias"], payload["short"], payload["session"]), flush=True)
    notes = []
    placed = sminos.sibling_module("sminos_agent_threads").placement_summary(payload.get("channels"), notes)
    if placed:
        print("  channels: %s" % ", ".join("@" + n for n in placed), flush=True)
    for note in notes:
        print("sminos: %s" % note, file=sys.stderr)
    why = payload.get("not_carried")
    if why is not None and why != sminos.channels_module().CARRIAGE_UNREAD:
        detail = " (%s)" % why if why in sminos.NOT_CARRIED_WORDS else ""
        print("sminos: warning: %s filed it in %s, which %s's enrollment does not carry%s"
              % (machine, proj.get("name") or proj["id"], machine, detail), file=sys.stderr)
    return payload


def stop_remote(target_machine, mode, session, thread_id="", project="", force=False, purge=False, caller_session=""):
    if sminos.enrollment() is None:
        sminos.die("%s: this machine is not enrolled in an org" % mode, 1)
    if not project or not thread_id or not sminos.UUID_RE.fullmatch(session):
        sminos.die("%s: a remote stop needs a pinned project, thread and session" % mode, 1)
    target_ref = _target_ref(target_machine)
    identity = {"op_id": "peer-" + secrets.token_hex(16), "op_created": sminos.now(ms=True),
                "target_ref": target_ref, "source_ref": sending_ref()}
    args = {"mode": mode, "session": session, "thread": thread_id}
    if force:
        args["force"] = True
    if purge:
        args["purge"] = True
    requests = sminos.sibling_module("sminos_agent_threads")
    ok, code, payload = requests.direct_peer("peer.stop", args, project, caller_session, identity, STOP_RPC_TIMEOUT_S)
    if not ok:
        if code in ("unknown", "interrupted"):
            payload = unknown_words(identity["op_id"], target_ref, payload)
        sminos.die("%s on %s: %s" % (mode, target_machine, _peer_error_words(target_machine, code, payload)), 1)
    verb = "purged" if purge else ("retired" if mode == "retire" else "halted")
    print("remote thread %s on %s: %s (%s)" % (verb, payload.get("machine") or target_machine,
          payload.get("alias") or session[:8], session[:8]), flush=True)
    return payload


# ------------------------------------------------------------------ target-side admission checks


class PeerRefusal(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def phase_path(op):
    key = hashlib.sha256(op.encode("utf-8")).hexdigest()
    return os.path.join(sminos.root(), "daemon", "peer-phases", key + ".json")


def write_phase(op, rpc, phase, **fields):
    path = phase_path(op)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    sminos.write_json(path, dict(fields, op=op, rpc=rpc, phase=phase, at=time.time()), durable=True)


def read_phase(op, rpc):
    try:
        d = sminos.json_at(phase_path(op))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) and d.get("op") == op and d.get("rpc") == rpc else {}


def _directory():
    try:
        org = sminos.org_strictly()
    except sminos.PositionsUnread:
        org = None
    return {p["id"]: p for p in (org or {}).get("projects", []) if isinstance(p, dict)
            and isinstance(p.get("id"), str) and not p.get("retired")}


def _callers_project(by, org, directory):
    """The hub project the calling session is in, as the request names it
    (hold_to_spawner proves it before anything is claimed), or None."""
    pid = by.get("project") if isinstance(by, dict) else None
    project = sminos.known_project(pid) if isinstance(pid, str) and not sminos.is_channel_id(pid) else None
    entry = directory.get(pid) if project is not None else None
    return project if entry and entry.get("kind") == "hub" and not sminos.not_carried(project, org) else None


def _scratch_project(real, raw, caller):
    """The project a session in a folder of no project is placed in: its
    caller's. Refused, naming the folder, where there is none to place it in
    or the folder is no scratch folder."""
    trust = sminos.sibling_module("sminos_trust")
    if trust.holds(real, os.path.realpath(sminos.home_dir())):
        why = "it is the home folder"
    elif caller is None:
        why = "it is in no project (no .smns and no project's git remote decides it), and the calling session is in " \
              "none of the org's projects either, so the thread would belong to none"
    else:
        held = trust.held_project(real, whole=False)   # trust itself asks the whole
        if held is None:
            return caller
        why = "it is in no project, and it holds the checkout of one (%s)" % held.name
    raise PeerRefusal("unknown-project", "spawn: %s on this machine cannot take the session: %s" % (raw, why))


def _resolve_spawn_cwd(raw, project_id, remote, org, by=None):
    """(the directory a peer's spawn runs in, the project it is placed in or
    None for the directory's own). An explicit `raw` is a known checkout of
    any hub project, any folder of the caller's own project, or a folder of
    no project, whose session is placed in the caller's."""
    directory = _directory()
    real, caller = None, _callers_project(by, org, directory)
    if raw:
        path = expand_home(raw)
        why = policy.unsafe_peer_path(path)
        if not why and policy.under_any(os.path.realpath(path), policy.plugin_installs()):
            why = "Claude Code installs plugins there"
        if why:
            raise PeerRefusal("unknown-checkout", "spawn: %s on this machine cannot take a session: %s" % (raw, why))
        real = os.path.realpath(path)
        found = sminos.decision(real, fresh=True)
        if found.by == "machine":
            return real, _scratch_project(real, raw, caller)
        hint = sminos.resolve_project(real, fresh=True)
        project_id = hint.id if hint and not sminos.guessed(hint) else ""
    # Never let an unregistered explicit cwd supply Project.root to known_checkouts():
    # always enumerate from the machine's own registered project or a rootless org entry.
    project = sminos.known_project(project_id) if project_id else None
    entry = directory.get(project_id)
    if not entry or entry.get("kind") != "hub" or sminos.is_channel_id(project_id) or not sminos.valid_name(project_id):
        if real:
            names = "%s (%s)" % (hint.name, project_id) if project_id else "none this machine can tell"
            said = " by its git remote" if found.by == "remote" else " by the .smns in %s" % found.at \
                if found.by == "smns" else ""
            raise PeerRefusal("unknown-project", "spawn: %s on this machine belongs to the project %s%s, which is not an "
                              "active project of the org %s" % (raw, names, said, org))
        raise PeerRefusal("unknown-project", "spawn: no active hub project %s on this machine" % project_id)
    if project is None:
        # A fresh checkout need not have a project.json yet. The candidate must
        # still independently resolve to this hub project.
        project = sminos.make_project(project_id, entry.get("name") or project_id, "", "", {"org": org})
    choices = []
    for item in policy.peer_checkouts_for(project):
        candidate = item["real"]
        if real and candidate != real:
            continue
        if not real and remote and sminos.remote_key(origin_url(candidate)) != remote:
            continue
        choices.append(candidate)
    if len(choices) > 1 and project.root:
        preferred = os.path.realpath(project.root)
        if preferred in choices:
            choices = [preferred]
    if len(choices) > 1:
        raise PeerRefusal("ambiguous-checkout", "spawn: specify --cwd; several checkouts match: %s" % ", ".join(choices))
    if not choices and real:
        if caller is None or caller.id != project_id:
            raise PeerRefusal("unknown-checkout", "spawn: %s on this machine belongs to %s but is no checkout of it this "
                              "machine knows (a registered one, or a folder directly in %s), and the calling session is "
                              "in %s: a new folder can take a session only from its own project's"
                              % (raw, project.name, policy.peer_base(), caller.name if caller else "no project it named"))
        choices = [real]
    if not choices:
        raise PeerRefusal("unknown-checkout", "spawn: %s (%s) has no checkout on this machine that matches the caller's: "
                          "pass --cwd (a folder there; one in no project does)" % (project.name, project_id))
    cwd = choices[0]
    resolved = sminos.resolve_project(cwd, fresh=True)
    if resolved is None or resolved.id != project_id or sminos.not_carried(resolved, org):
        raise PeerRefusal("unknown-project", "spawn: %s on this machine is of a project it does not carry: %s"
                          % (cwd, sminos.not_carried(project, org) or "it resolves to another now"))
    return cwd, None


def hold_to_spawner(by, channels, org, cwd, alias, placed=None):
    """Validate the address the child will actually use, including the subagent suffix."""
    if by is None:
        return
    if not isinstance(by, dict) or not all(isinstance(by.get(k), str) and by[k] for k in ("session", "project")) \
            or not sminos.UUID_RE.fullmatch(by["session"]) or not sminos.valid_name(by["project"]):
        raise PeerRefusal("bad-shape", "spawn: invalid spawner identity")
    sid, pid = by["session"], by["project"]
    short, prefix = sid[:8], "@%s/" % pid
    report = by.get("report_to", prefix + short)
    agent = by.get("by_agent")
    if agent is not None:
        valid = isinstance(agent, str) and agent == report and agent.startswith(prefix + sid + ".") \
            and sminos.SUBAGENT_ADDR_RE.fullmatch(agent[len(prefix):])
    else:
        valid = report in (prefix + short, "@" + short)
    if not valid or by.get("short", short) != short:
        raise PeerRefusal("spawner-shadowed", "spawn: reply address does not match the calling session")
    project = placed or sminos.resolve_project(cwd)
    tag = report
    if not agent and alias == short and (tag == "@" + short or project.id == pid):
        raise PeerRefusal("spawner-shadowed", "spawn: the requested alias would shadow the spawner")
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            if agent:
                p, m = sminos.agent_member([p for p in sminos.project_tiers(pid) if not sminos.org_retired(p.id)], sid)
            else:
                p, m = sminos._resolve_tag(project, sminos.leading_tags(tag)[0])
    except SystemExit:
        words = said_last(err.getvalue())[1]
        code = "spawner-shadowed" if "ambiguous" in words else "spawner-unknown"
        raise PeerRefusal(code, "spawn: cannot resolve spawner %s: %s" % (tag, words))
    if m.session != sid or p.id != pid:
        raise PeerRefusal("spawner-shadowed", "spawn: %s reaches another session" % tag)
    if sminos.not_carried(p, org):
        raise PeerRefusal("spawner-unknown", "spawn: spawner project is not carried")
    by.update(short=short, report_to=report, project_name=p.name, alias=m.alias or short, machine=m.machine)


def hold_to_channels(asked, org):
    if not isinstance(asked, list):
        raise PeerRefusal("unknown-channel", "spawn: channels must be a list of IDs")
    if not asked:
        return []
    directory = _directory()
    channels = []
    for cid in asked:
        entry = directory.get(cid) if isinstance(cid, str) else None
        if not entry or entry.get("kind") != "hub" or not sminos.is_channel_id(cid) or not entry.get("name"):
            raise PeerRefusal("unknown-channel", "spawn: no active channel %s" % cid)
        known = sminos.known_project(cid)
        if known and sminos.not_carried(known, org) not in ("", sminos.LEFT_HERE):
            raise PeerRefusal("unknown-channel", "spawn: this enrollment does not carry channel %s" % cid)
        channels.append({"id": cid, "name": entry["name"]})
    kept = sminos.audience_module().kept_capability("channels")
    if kept is not True:
        raise PeerRefusal("welcome-unknown" if kept is None else "unsupported", "spawn: channel placement unavailable")
    return channels


def _exec_spawn(payload, check=False):
    op, args = payload["op"], payload["args"]
    enrolled = sminos.enrollment()
    if enrolled is None:
        return {"ok": False, "code": "not-enrolled", "message": "this machine is not enrolled in an org"}
    org = enrolled["org"]
    p = policy.load()
    if p["read_only"] and not p.get("invalid"):
        return {"ok": False, "code": "read-only", "message": "this machine is read-only"}
    why = policy.admit_peer_mode(args.get("permission_mode"), p)
    if why:
        return {"ok": False, "code": why[0], "message": why[1]}
    if not p.get("allow_peer_rpc", True):
        return {"ok": False, "code": "peer-rpc-disabled", "message": "peer-rpc is disabled on this machine"}
    try:
        raw_channels = args.get("channels")
        raw_channel = args.get("channel")
        if raw_channels is not None and raw_channel is not None:
            norm_ch = [raw_channel] if isinstance(raw_channel, str) else raw_channel
            if raw_channels != norm_ch:
                raise PeerRefusal("bad-shape", "spawn: conflicting channel and channels fields")
            asked_channels = raw_channels
        elif raw_channels is not None:
            asked_channels = raw_channels
        elif raw_channel is not None:
            asked_channels = [raw_channel] if isinstance(raw_channel, str) else raw_channel
        else:
            asked_channels = []
        channels = hold_to_channels(asked_channels, org)
        cwd, placed = _resolve_spawn_cwd(args.get("cwd"), payload.get("project"),
                                         args.get("remote") or args.get("origin"), org, args.get("by"))
        alias = args.get("alias") or sminos.auto_alias(args.get("brief") or "", group=sminos.derive_group(cwd), cwd=cwd)
        by = args.get("by")
        if isinstance(by, dict) and isinstance(args.get("thread"), dict):
            for key in ("report_to", "by_agent"):
                if args["thread"].get(key):
                    by.setdefault(key, args["thread"][key])
        deadline = time.monotonic() + (payload.get("wait", 0) if check else 0)
        while True:
            try:
                hold_to_spawner(by, channels, org, cwd, alias, placed)
                break
            except PeerRefusal as r:
                remaining = deadline - time.monotonic()
                if r.code != "spawner-unknown" or remaining <= 0:
                    raise
                time.sleep(min(.25, remaining))
                sminos.forget_caches()
    except PeerRefusal as r:
        return {"ok": False, "code": r.code, "message": r.message}
    if check:
        return {"ok": True}
    a = types.SimpleNamespace(alias=alias, task=args["task"], cwd=cwd, worktree=args.get("worktree"),
                              brief=args.get("brief"), model=args.get("model"), effort=args.get("effort"),
                              settings=None, stamp=["spawn_op=" + op], permission_mode=args.get("permission_mode") or "auto",
                              channel=None, no_channel=bool(args.get("no_channel")), agent=args.get("agent"))
    requested = [c["id"] for c in channels]

    def launched(sid, seat):
        write_phase(op, "peer.spawn", "launched", session=sid, seat=seat, channels_requested=requested)

    asked = {"nonce": op, "org": org, "by": by, "channels": channels, "on_launch": launched,
             "project": placed}
    err = io.StringIO()
    try:
        write_phase(op, "peer.spawn", "launching", channels_requested=requested)
        with contextlib.redirect_stderr(err):
            res = sminos.spawn_here(a, asked=asked, thread=by)
        carriage = res.get("carriage") or {}
        proj = carriage.get("project") or res["project"]
        out = {k: res[k] for k in ("session", "short", "seat", "alias", "status", "cwd", "channels")}
        out.update(machine=enrolled["machine"], project={"id": proj.id, "name": proj.name})
        why = carriage.get("not_carried") if carriage else sminos.not_carried(proj, org)
        if why:
            out["not_carried"] = why
        write_phase(op, "peer.spawn", "completed", session=res["session"], seat=res["seat"],
                    channels_requested=requested, result=out)
        return {"ok": True, "result": out}
    except (SystemExit, Exception) as exc:
        words = said_last(err.getvalue())[1] or "%s: %s" % (type(exc).__name__, exc)
        if asked.get("launched") or asked.get("unanswered"):
            return {"ok": False, "code": "unknown", "uncertain": True, "message": words}
        return {"ok": False, "code": "failed", "message": words}


def _find_pinned_stop_target(project_id, thread_id, session_id, seat=None):
    if not all(isinstance(x, str) and x.strip() for x in (project_id, thread_id, session_id)) \
            or not sminos.UUID_RE.fullmatch(session_id):
        raise PeerRefusal("bad-shape", "peer.stop requires project, thread and session UUID")
    if seat is None:
        seats, unread = sminos.seats_strictly()
        if unread:
            raise PeerRefusal("changed", "cannot verify the local seat records")
        seat = next((s for s in seats if s["current"] == session_id), None)
        if seat is None:
            if any(s["seat_id"] == thread_id for s in seats):
                raise PeerRefusal("changed", "the thread no longer holds that session")
            raise PeerRefusal("not-seat", "remote stop requires a spawned seat")
    if seat["current"] != session_id:
        raise PeerRefusal("changed", "the session changed before stop")
    proj = sminos.seat_project(seat, fresh=True)
    if proj is None or proj.id != project_id:
        raise PeerRefusal("changed", "the seat is no longer in the requested project")
    try:
        record = sminos.threads_module().thread_of_strictly(session_id)
    except sminos.PositionsUnread as e:
        raise PeerRefusal("changed", "cannot verify the canonical thread: %s" % e) from e
    running = sminos.running_now(session_id) or {}
    joined = (sminos.view_of(proj, titles=False).info.get(session_id) or {}).get("joined") or {}
    if (record is None or record.get("opened") != "spawned" or seat.get("opened", "spawned") != "spawned"
            or running.get("kind") in ("interactive", "human") or running.get("opened") == "human"
            or joined.get("session_kind") in ("interactive", "human") or joined.get("opened", "spawned") != "spawned"
            or (joined.get("thread") and joined["thread"] != joined.get("seat"))):
        raise PeerRefusal("not-seat", "remote stop requires a spawned, non-interactive seat")
    if (sminos._canonical_thread_id(session_id, seat=seat) != thread_id or seat["seat_id"] != thread_id
            or record["thread"] != thread_id or record["current"] != session_id):
        raise PeerRefusal("changed", "the canonical thread changed before stop")
    return seat


def _exec_stop(payload):
    args, op = payload["args"], payload["op"]
    p = policy.load()
    if p["read_only"] or not p.get("allow_peer_rpc", True):
        return {"ok": False, "code": "read-only" if p["read_only"] else "peer-rpc-disabled",
                "message": "this machine does not allow peer stop"}
    mode, sid, tid = args.get("mode"), args.get("session"), args.get("thread")
    pid = payload.get("project")
    purge = args.get("purge", False)
    if (mode not in ("halt", "retire") or args.get("project", pid) != pid
            or type(purge) is not bool or type(args.get("force", False)) is not bool
            or (mode == "halt" and purge) or (mode == "retire" and args.get("force"))):
        return {"ok": False, "code": "bad-shape", "message": "invalid peer.stop mode or project"}
    pins = dict(project=pid, thread=tid, session=sid, mode=mode, purge=purge)
    err = io.StringIO()

    def recheck(fresh):
        sminos.forget_caches()
        _find_pinned_stop_target(pid, tid, sid, fresh)

    try:
        seat = _find_pinned_stop_target(pid, tid, sid)
        write_phase(op, "peer.stop", "stopping", **pins)
        with contextlib.redirect_stderr(err):
            if mode == "halt":
                locks, fresh = sminos.locked_fresh(seat, "halt", sid)
                try:
                    recheck(fresh)
                    paused = sminos._halt_pinned(fresh, sid, force=args.get("force", False), expected_thread=tid,
                                                 guard=recheck)
                    if paused is False or sminos.process_holds(sid) != (False, True):
                        raise PeerRefusal("unknown", "could not confirm the session stopped")
                finally:
                    sminos.unlock(locks)
            else:
                sminos.release_refused(("seat", seat, sid), sid)
                how = sminos.OwnerAsk(sid, "purge" if purge else "retire", owner_unknown=False)
                ended = sminos._retire_one(seat, purge, sid, how, thread_id=tid, guard=recheck)
                if ended != tid:
                    raise PeerRefusal("unknown", "could not confirm the thread ended")
                if sminos.process_holds(sid) != (False, True):
                    return {"ok": False, "code": "unknown", "uncertain": True,
                            "message": "thread ended but could not confirm the session process stopped"}
        result = {"mode": mode, "session": sid, "thread": tid, "alias": seat["alias"],
                  "machine": sminos.enrollment()["machine"], "purged": purge}
        write_phase(op, "peer.stop", "completed", result=result, **pins)
        if mode == "retire":
            sminos.board_after_end(ended, "purged" if purge else "retired")
        return {"ok": True, "result": result}
    except PeerRefusal as r:
        out = {"ok": False, "code": r.code, "message": r.message}
        if r.code == "unknown":
            out["uncertain"] = True
        return out
    except SystemExit as exc:
        words = said_last(err.getvalue())[1] or "stop exited %s" % exc.code
        code = "changed" if "changed" in words or "left seat" in words else "failed"
        if "could not wake" in words:
            code = "not-wakeable"
        return {"ok": False, "code": code, "message": words}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (["--exec-spawn"], ["--check-spawn"]):
        payload = json.loads(sys.stdin.read())
        print(json.dumps(_exec_spawn(payload, check=argv[0] == "--check-spawn"), separators=(",", ":"), ensure_ascii=False), flush=True)
        return 0
    if argv == ["--exec-stop"]:
        payload = json.loads(sys.stdin.read())
        print(json.dumps(_exec_stop(payload), separators=(",", ":"), ensure_ascii=False), flush=True)
        return 0
    sys.stderr.write("usage: sminos_peer.py --check-spawn | --exec-spawn | --exec-stop\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
