#!/usr/bin/env python3
"""sminos_peer — machine-to-machine peer RPC client & target executors (Phase 3).

Replaces the retired SSH-based `sminos_on.py` (`devcloud vm ssh` + `--asked-from`).
Every remote `spawn`, `halt`, and `retire` runs through the local `mawsd` endpoint's
short-lived RL10 `peer-hello` door over a mutually authenticated, end-to-end encrypted
`smns-rl2-peer-v1` channel through the blind hub relay, with at-most-once execution
and atomic `peer-query` + `peer-tombstone` crash/disconnect recovery.
"""

import contextlib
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

CHECKOUTS = "~/Developer/GitHub"
NEW = "new"
NEW_REMOVED = ("spawn --on new was removed: sminos spawn no longer creates VMs. Create and enroll a host "
               "with `devcloud vm up --enroll`, then spawn onto it with `sminos spawn --on <vm>`")

WAITED_ON = ("spawner-unknown", "welcome-unknown")
EXIT_LATER = 75
WAIT_SYNC_S = float(os.environ.get("SMINOS_PEER_WAIT_S", "45"))
WAIT_POLL_S = float(os.environ.get("SMINOS_PEER_POLL_S", "2"))
RPC_TIMEOUT_S = float(os.environ.get("SMINOS_PEER_TIMEOUT_S", "120"))
QUERY_TIMEOUT_S = float(os.environ.get("SMINOS_PEER_QUERY_TIMEOUT_S", "15"))
RECOVER_IN_PROGRESS_S = float(os.environ.get("SMINOS_PEER_RECOVER_S", "20"))
FRAME_LIMIT = rl10.FRAME_LIMIT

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

HEAD_RE = re.compile(r"[0-9a-f]{40}")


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
        return UNREAD % "it has no record yet: its own hook writes one when a turn ends, and sminos list does"
    peer = sminos.running_now(session)
    if peer is None:
        return UNREAD % GONE
    if not sminos.provenance_settled(rec, peer):
        if records.basis(rec) == "hook" and records.is_final(rec):
            return UNREAD % ("its record is not settled: it is a background job's, which may still take the reach "
                             "of a session it continues; sminos list records a hand-off, and a job that continues "
                             "none spawns from another session")
        return UNREAD % ("its record is not settled: it rests on this machine's defaults alone until its own hook, "
                         "at the end of a turn, or sminos list gives it more")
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
        if home is not None:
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


def _wire_lines(frame):
    """Serialize frame to newline-terminated JSON lines, splitting via DX2 `part` if > FRAME_LIMIT."""
    raw = json.dumps(frame, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(raw) <= FRAME_LIMIT:
        return [raw + b"\n"]
    part_id = secrets.token_hex(8)
    chunk = FRAME_LIMIT // 2
    parts = [raw[i:i + chunk] for i in range(0, len(raw), chunk)]
    out = []
    for idx, piece in enumerate(parts):
        f = {"t": "part", "id": part_id, "i": idx, "n": len(parts), "d": piece.decode("utf-8", "surrogateescape")}
        out.append((json.dumps(f, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8"))
    return out


class PeerDoorClient:
    """Short-lived Unix-socket client for mawsd's RL10 `peer-hello` door."""

    def __init__(self, timeout=RPC_TIMEOUT_S):
        self.timeout = timeout
        self.sock = None
        self.buf = b""
        self.welcome = None

    def __enter__(self):
        info = rl10.find()
        if not info:
            raise PeerDoorError("no-endpoint", "local mawsd endpoint is not serving RL10 (rl10.json absent)")
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(min(self.timeout, 10.0))
        try:
            sock.connect(info["socket"])
        except OSError as e:
            sock.close()
            raise PeerDoorError("no-endpoint", "cannot connect to local mawsd RL10 socket: %s" % e)
        self.sock = sock
        self._send({"t": "peer-hello", "protocol": dict(rl10.PROTOCOL), "token": info["token"]})
        w = self._recv(10.0)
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
        try:
            for line in _wire_lines(frame):
                self.sock.sendall(line)
        except OSError as e:
            raise PeerDoorError("door-closed", "RL10 peer door write failed: %s" % e, ambiguous=True)

    def _recv(self, timeout):
        self.sock.settimeout(timeout)
        parts = {}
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
                    pid = frame.get("id")
                    idx, total, data = frame.get("i"), frame.get("n"), frame.get("d")
                    if isinstance(pid, str) and isinstance(idx, int) and isinstance(total, int) and isinstance(data, str):
                        bucket = parts.setdefault(pid, {})
                        bucket[idx] = data
                        if len(bucket) == total:
                            full = "".join(bucket[i] for i in range(total))
                            parts.pop(pid, None)
                            try:
                                return json.loads(full)
                            except ValueError:
                                continue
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
    """Best-effort ref lookup from daemon/org.json so caller can pin targetRef even before first reply."""
    try:
        org = sminos.json_at(sminos.org_path())
    except (OSError, ValueError):
        return ""
    if not isinstance(org, dict) or not isinstance(org.get("machines"), list):
        return ""
    low = target_name.lower()
    for m in org["machines"]:
        if not isinstance(m, dict):
            continue
        if m.get("ref") == target_name:
            return m["ref"]
        if str(m.get("name") or "").lower() == low and isinstance(m.get("ref"), str) and m["ref"]:
            return m["ref"]
    return ""


def recover_peer_op(target_ref, op_id, op_created, timeout=QUERY_TIMEOUT_S):
    """Recovery after an ambiguous mid-flight failure for pinned `(target_ref, op_id, op_created)` (Spec C4).

    Returns:
      ("done", outcome)
      ("refused", code, message)
      ("not-executed", reason)  — ONLY after atomic `peer-tombstone` succeeded (`ok: True`)
      ("unknown", reason)       — whenever status cannot be proven terminal
    """
    if not target_ref:
        return ("unknown", "no pinned targetRef available for recovery")
    deadline = time.monotonic() + RECOVER_IN_PROGRESS_S
    while True:
        try:
            with PeerDoorClient(timeout=timeout) as door:
                q = door.request({
                    "t": "peer-query",
                    "targetRef": target_ref,
                    "opId": op_id,
                    "opCreated": op_created,
                    "timeoutMs": int(timeout * 1000),
                }, timeout=timeout)
        except PeerDoorError as e:
            return ("unknown", "peer-query failed (%s): %s" % (e.code, e.message))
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
            return ("unknown", "peer-query returned refused without durable outcome (%r)" % (q,))
        if st == "in-progress":
            if time.monotonic() >= deadline:
                return ("unknown", "operation %s is still in-progress on %s" % (op_id, target_ref))
            time.sleep(1.5)
            continue
        if st == "not-received":
            # Atomic tombstone required before treating the op as definitely unexecuted (Spec C4)!
            try:
                with PeerDoorClient(timeout=timeout) as door:
                    t = door.request({
                        "t": "peer-tombstone",
                        "targetRef": target_ref,
                        "opId": op_id,
                        "opCreated": op_created,
                        "timeoutMs": int(timeout * 1000),
                    }, timeout=timeout)
            except PeerDoorError as e:
                return ("unknown", "peer-tombstone failed (%s): %s" % (e.code, e.message))
            if t.get("t") in ("peer-result", "peer-tombstoned") and (t.get("ok") is True or t.get("state") == "tombstoned"):
                return ("not-executed", "op %s confirmed not-received and tombstoned on %s" % (op_id, target_ref))
            if t.get("t") in ("peer-result", "peer-tombstoned") and t.get("state") in ("done", "failed") and isinstance(t.get("outcome"), dict):
                return ("done", t.get("outcome"))
            if t.get("t") in ("peer-result", "peer-tombstoned") and t.get("state") == "refused" and isinstance(t.get("outcome"), dict):
                err = t["outcome"].get("error") or {}
                return ("refused", t.get("code") or err.get("code") or "refused",
                        t.get("message") or err.get("message") or "refused by target")
            if t.get("t") in ("peer-result", "peer-tombstoned") and t.get("state") == "in-progress" and time.monotonic() < deadline:
                time.sleep(1.5)
                continue
            return ("unknown", "peer-tombstone did not confirm absence (%r)" % (t,))
        return ("unknown", "peer-query returned state %r" % (st,))


def _extract_outcome(outcome):
    """Unpack sminos_rpc's {state: 'done', result: ...} or {state: 'failed', error: {code, message}}."""
    if not isinstance(outcome, dict):
        return False, "failed", "malformed outcome from target"
    if outcome.get("state") == "done":
        return True, "", outcome.get("result") or {}
    err = outcome.get("error") or {}
    return False, str(err.get("code") or "failed"), str(err.get("message") or "remote operation failed")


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


def _build_spawner_by(session, enrolled):
    """Build the `by` dict for the calling session, or None when called from outside a session."""
    if not (isinstance(session, str) and sminos.UUID_RE.fullmatch(session)):
        return None
    seat = sminos.caller_seat()
    proj = sminos.caller_project(seat)
    if proj is None:
        return None
    alias = (seat or {}).get("alias") or ""
    if not alias:
        m = next((x for x in sminos.members(proj) if x.session == session), None)
        alias = m.alias if m is not None else session[:8]
    return {
        "session": session,
        "alias": alias,
        "short": session[:8],
        "project": proj.id,
        "project_name": proj.name,
        "machine": enrolled["machine"],
    }


def _infer_remote_cwd(local_cwd):
    """Infer target checkout path + origin remote_key from caller's local cwd."""
    local_cwd = os.path.abspath(local_cwd or os.getcwd())
    if sminos.common_git_dir(local_cwd):
        top_rc, top = git(local_cwd, "rev-parse", "--show-toplevel")
        repo_dir = top if top_rc == 0 and top else local_cwd
        repo_name = os.path.basename(repo_dir.rstrip(os.sep))
        orig = sminos.remote_key(origin_url(local_cwd))
        if repo_name:
            return "%s/%s" % (CHECKOUTS, repo_name), orig or None
    return "%s/%s" % (CHECKOUTS, os.path.basename(local_cwd.rstrip(os.sep))), None


def spawn_on(a, track=None, thread=None):
    """Start a persistent thread on another enrolled machine over confidential peer RL2 RPC."""
    track = track if track is not None else {}
    target = str(a.on or "").strip()
    if target == NEW:
        track["said"] = NEW_REMOVED
        sminos.die(NEW_REMOVED, sminos.EXIT_USAGE)
    if not target:
        track["said"] = "spawn --on requires a target machine name"
        sminos.die(track["said"], sminos.EXIT_USAGE)

    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    refused = route_refusal(session)
    if refused:
        track["said"] = refused
        sminos.die(refused, 1)

    enrolled = sminos.enrollment()
    if target.lower() == enrolled["machine"].lower() or sminos.is_self(target):
        msg = "spawn --on: %s is this machine — omit --on to spawn locally" % target
        track["said"] = msg
        sminos.die(msg, sminos.EXIT_USAGE)

    task = a.task
    if task == "-":
        task = sys.stdin.read()
    if not isinstance(task, str) or not task.strip():
        track["said"] = "spawn: no task text"
        sminos.die(track["said"], sminos.EXIT_USAGE)

    # Resolve requested channels on caller side so target receives canonical [{id, name}]
    channels_arg = []
    wanted_chans = a.channel if getattr(a, "channel", None) else getattr(a, "implicit_channel", None)
    if wanted_chans and not getattr(a, "no_channel", False):
        channels_arg = sminos.channels_module().for_spawn(wanted_chans, here=False)

    explicit_cwd = str(getattr(a, "cwd", "") or "").strip()
    if explicit_cwd:
        remote_cwd, origin = explicit_cwd, None
    else:
        remote_cwd, origin = _infer_remote_cwd(os.getcwd())

    by = _build_spawner_by(session, enrolled)
    thread_meta = None
    if isinstance(thread, dict):
        thread_meta = {k: v for k, v in thread.items() if k in ("report_to", "by_agent") and isinstance(v, str)}
        if not thread_meta:
            thread_meta = None

    args = {
        "alias": str(a.alias or ""),
        "task": task,
        "cwd": remote_cwd,
        "origin": origin,
        "worktree": str(getattr(a, "worktree", "") or ""),
        "brief": str(getattr(a, "brief", "") or ""),
        "model": str(getattr(a, "model", "") or ""),
        "effort": str(getattr(a, "effort", "") or ""),
        "permission_mode": str(getattr(a, "permission_mode", "") or "auto"),
        "channels": channels_arg,
        "no_channel": bool(getattr(a, "no_channel", False)),
        "agent": str(getattr(a, "agent", "") or ""),
        "by": by,
        "thread": thread_meta,
        "org": enrolled["org"],
    }

    pinned_target = resolve_target_ref_hint(target) or target
    track["reaching"] = target
    wait_deadline = time.monotonic() + WAIT_SYNC_S

    while True:
        # Pin fresh opId + opCreated BEFORE first send (Spec C4)
        op_id = "peer-" + secrets.token_hex(16)
        op_created = sminos.now(ms=True)
        track["op_id"] = op_id
        track["op_created"] = op_created
        track["target_ref"] = pinned_target

        sent = False
        reply = None
        err = None
        try:
            with PeerDoorClient(timeout=RPC_TIMEOUT_S) as door:
                sent = True
                req_frame = {
                    "t": "peer-rpc",
                    "target": pinned_target,
                    "opId": op_id,
                    "opCreated": op_created,
                    "rpc": "peer.spawn",
                    "args": args,
                    "timeoutMs": int(RPC_TIMEOUT_S * 1000),
                }
                if not remote_cwd and home is not None and home.id:
                    req_frame["project"] = home.id
                if sminos.UUID_RE.fullmatch(session):
                    req_frame["caller"] = {"session": session}
                reply = door.request(req_frame, timeout=RPC_TIMEOUT_S)
        except PeerDoorError as e:
            err = e

        if isinstance(reply, dict) and isinstance(reply.get("targetRef"), str) and reply["targetRef"]:
            pinned_target = reply["targetRef"]
            track["target_ref"] = pinned_target

        # Handle ambiguous transport error after send via peer-query + atomic peer-tombstone
        ambiguous = (err is not None and (err.ambiguous or err.code in AMBIGUOUS_CODES)) or (
            isinstance(reply, dict) and (
                (reply.get("t") == "peer-result" and reply.get("state") == "unknown")
                or (reply.get("t") == "peer-error" and reply.get("code") in AMBIGUOUS_CODES)
            )
        )
        if sent and ambiguous:
            rec_kind, rec_a, *rec_rest = recover_peer_op(pinned_target, op_id, op_created)
            if rec_kind == "done":
                reply = {"t": "peer-result", "targetRef": pinned_target, "opId": op_id, "outcome": rec_a}
                err = None
            elif rec_kind == "refused":
                reply = {"t": "peer-result", "targetRef": pinned_target, "opId": op_id,
                         "refused": True, "code": rec_a, "message": rec_rest[0] if rec_rest else rec_a}
                err = None
            elif rec_kind == "not-executed":
                msg = "spawn --on %s: connection dropped before %s received the request (confirmed not started via tombstone)" % (target, target)
                track["said"] = msg
                sminos.die(msg, 1)
            else:
                msg = ("spawn --on %s: connection lost while spawning and recovery could not confirm whether a "
                       "thread started (%s). Do not spawn again blindly — inspect with AgentRegistry({ scope: \"org\" })"
                       % (target, rec_a))
                track["said"] = msg
                track["unknown"] = True
                sminos.die(msg, 1)

        if err is not None:
            msg = "spawn --on %s: %s" % (target, _peer_error_words(target, err.code, err.message))
            track["said"] = msg
            sminos.die(msg, 1)

        if reply.get("t") == "peer-error":
            code = str(reply.get("code") or "peer-failed")
            msg = "spawn --on %s: %s" % (target, _peer_error_words(target, code, str(reply.get("message") or "")))
            track["said"] = msg
            sminos.die(msg, 1)

        if reply.get("refused") is True or reply.get("state") in ("refused", "unavailable") or (
                reply.get("state") == "failed" and not isinstance(reply.get("outcome"), dict)):
            out_err = (reply.get("outcome") or {}).get("error") if isinstance(reply.get("outcome"), dict) else {}
            code = str(reply.get("code") or (out_err or {}).get("code") or reply.get("state") or "refused")
            message = str(reply.get("message") or (out_err or {}).get("message") or code)
            if code in WAITED_ON and time.monotonic() < wait_deadline:
                time.sleep(WAIT_POLL_S)
                continue
            track["said"] = "spawn --on %s: %s" % (target, _peer_error_words(target, code, message))
            sminos.die(track["said"], EXIT_LATER if code in WAITED_ON else 1)

        ok, code, payload = _extract_outcome(reply.get("outcome"))
        if ok:
            track["spawned"] = payload
            proj = payload.get("project") or {}
            short = payload.get("short") or str(payload.get("session") or "")[:8]
            alias = payload.get("alias") or a.alias
            machine = payload.get("machine") or target
            pid = proj.get("id") or ""
            print("seat spawned on %s: %s/%s  [%s / %s]" % (machine, proj.get("name") or pid, alias, short, payload.get("session") or ""), flush=True)
            return payload

        if code in WAITED_ON and time.monotonic() < wait_deadline:
            time.sleep(WAIT_POLL_S)
            continue
        track["said"] = "spawn --on %s: %s" % (target, _peer_error_words(target, code, payload))
        sminos.die(track["said"], EXIT_LATER if code in WAITED_ON else 1)


# ------------------------------------------------------------------ initiator: remote halt / retire


def stop_remote(target_machine, mode, session, thread_id="", project="", force=False, purge=False, caller_session=""):
    """Stop (`halt`) or end (`retire`) a remote thread over confidential peer RL2 RPC (`peer.stop`)."""
    enrolled = sminos.enrollment()
    if enrolled is None:
        sminos.die("%s: this machine is not enrolled in an org" % mode, 1)
    if not rl10.find():
        sminos.die("%s: local mawsd endpoint is not serving RL10 (rl10.json absent)" % mode, 1)

    pinned_target = resolve_target_ref_hint(target_machine) or target_machine
    op_id = "peer-" + secrets.token_hex(16)
    op_created = sminos.now(ms=True)
    args = {
        "mode": mode,
        "session": session,
        "thread": thread_id,
        "project": project,
        "force": bool(force),
        "purge": bool(purge),
    }

    sent = False
    reply = None
    err = None
    try:
        with PeerDoorClient(timeout=RPC_TIMEOUT_S) as door:
            sent = True
            req_frame = {
                "t": "peer-rpc",
                "target": pinned_target,
                "opId": op_id,
                "opCreated": op_created,
                "rpc": "peer.stop",
                "project": project,
                "args": args,
                "timeoutMs": int(RPC_TIMEOUT_S * 1000),
            }
            if sminos.UUID_RE.fullmatch(caller_session):
                req_frame["caller"] = {"session": caller_session}
            reply = door.request(req_frame, timeout=RPC_TIMEOUT_S)
    except PeerDoorError as e:
        err = e

    if isinstance(reply, dict) and isinstance(reply.get("targetRef"), str) and reply["targetRef"]:
        pinned_target = reply["targetRef"]

    ambiguous = (err is not None and (err.ambiguous or err.code in AMBIGUOUS_CODES)) or (
        isinstance(reply, dict) and (
            (reply.get("t") == "peer-result" and reply.get("state") == "unknown")
            or (reply.get("t") == "peer-error" and reply.get("code") in AMBIGUOUS_CODES)
        )
    )
    if sent and ambiguous:
        rec_kind, rec_a, *rec_rest = recover_peer_op(pinned_target, op_id, op_created)
        if rec_kind == "done":
            reply = {"t": "peer-result", "targetRef": pinned_target, "opId": op_id, "outcome": rec_a}
            err = None
        elif rec_kind == "refused":
            sminos.die("%s on %s: %s" % (mode, target_machine, rec_rest[0] if rec_rest else rec_a), 1)
        elif rec_kind == "not-executed":
            sminos.die("%s on %s: connection dropped before target received it (confirmed unexecuted via tombstone)" % (mode, target_machine), 1)
        else:
            sminos.die("%s on %s: connection lost and recovery could not confirm outcome (%s)" % (mode, target_machine, rec_a), 1)

    if err is not None:
        sminos.die("%s on %s: %s" % (mode, target_machine, _peer_error_words(target_machine, err.code, err.message)), 1)
    if reply.get("t") == "peer-error":
        code = str(reply.get("code") or "peer-failed")
        sminos.die("%s on %s: %s" % (mode, target_machine, _peer_error_words(target_machine, code, str(reply.get("message") or ""))), 1)
    if reply.get("refused") is True or reply.get("state") in ("refused", "unavailable") or (
            reply.get("state") == "failed" and not isinstance(reply.get("outcome"), dict)):
        out_err = (reply.get("outcome") or {}).get("error") if isinstance(reply.get("outcome"), dict) else {}
        code = str(reply.get("code") or (out_err or {}).get("code") or reply.get("state") or "refused")
        message = str(reply.get("message") or (out_err or {}).get("message") or code)
        sminos.die("%s on %s: %s" % (mode, target_machine, _peer_error_words(target_machine, code, message)), 1)

    ok, code, payload = _extract_outcome(reply.get("outcome"))
    if not ok:
        sminos.die("%s on %s: %s" % (mode, target_machine, _peer_error_words(target_machine, code, payload)), 1)
    verb = "purged" if purge else ("retired" if mode == "retire" else "halted")
    alias = payload.get("alias") or session[:8]
    print("remote thread %s on %s: %s (%s)" % (verb, payload.get("machine") or target_machine, alias, session[:8]), flush=True)
    return payload


# ------------------------------------------------------------------ target-side admission checks


class PeerRefusal(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _resolve_peer_cwd(raw_cwd, origin):
    """Resolve and validate target `cwd` against `sminos_policy.peer_checkouts()` (Spec C3)."""
    allowed = policy.peer_checkouts()
    allowed_reals = {item["real"]: item["path"] for item in allowed}
    if raw_cwd:
        expanded = expand_home(raw_cwd)
        if not os.path.isabs(expanded):
            raise PeerRefusal("unknown-checkout", "spawn: cwd must be absolute or under ~: %s" % raw_cwd)
        if sminos.read_refused(expanded) or not os.path.isdir(expanded):
            raise PeerRefusal("unknown-checkout", "spawn: checkout directory not found or unreadable on target: %s" % raw_cwd)
        real = os.path.realpath(expanded)
        if real not in allowed_reals:
            # Also permit any subdirectory inside an allowed checkout root (still guarded by read_refused + realpath)
            inside = any(real.startswith(base + os.sep) for base in allowed_reals)
            if not inside:
                raise PeerRefusal("unknown-checkout",
                                  "spawn: %s is not a known project checkout or repo under ~/Developer/GitHub on this machine" % raw_cwd)
        return expanded
    # No explicit cwd: find by origin among peer_checkouts
    if origin:
        for item in allowed:
            if sminos.common_git_dir(item["path"]) and sminos.remote_key(origin_url(item["path"])) == origin:
                return item["path"]
    raise PeerRefusal("unknown-checkout", "spawn: no matching checkout found on this machine; pass explicit cwd")


def hold_to_origin(origin, cwd):
    if not origin:
        return
    if not sminos.common_git_dir(cwd):
        what = "no checkout"
    else:
        key = sminos.remote_key(origin_url(cwd))
        what = "a checkout of %s" % key if key else "a checkout with no origin"
        if key == origin:
            return
    raise PeerRefusal("other-repository",
                      "spawn: %s is %s, expected checkout of %s; pass explicit cwd" % (cwd, what, origin))


def hold_to_org(org, cwd):
    project = sminos.seat_project({"cwd": cwd, "group": sminos.derive_group(cwd)})
    why = sminos.not_carried(project, org) if project is not None else ""
    if why:
        raise PeerRefusal("other",
                          "spawn: %s is in project %s, which this machine's enrollment does not carry (%s)"
                          % (cwd, project.name, why))


def hold_to_spawner(by, channels, org, cwd, alias):
    if not isinstance(by, dict) or "session" not in by:
        return
    project = sminos.seat_project({"cwd": cwd, "group": sminos.derive_group(cwd)})
    short = by["short"]
    qualified = bool(channels)
    tag = spawner_tag(by, qualified)
    what = "address" if qualified else "short"

    def shadowed(whom, advice=""):
        raise PeerRefusal("spawner-shadowed",
                          "spawn: the spawner's %s, %s, names %s on this machine, so the child's reply to %s "
                          "would reach it instead: nothing was spawned%s" % (what, tag, whom, by["alias"], advice))

    if alias == short and (not qualified or project is not None and project.id == by["project"]):
        shadowed("the session asked for itself (its alias %s)" % alias, ". Name the session otherwise")
    if project is not None:
        sminos.project_path(project, "log")
    said = io.StringIO()
    try:
        with contextlib.redirect_stderr(said):
            p, m = sminos._resolve_tag(project, sminos.leading_tags(tag)[0])
    except SystemExit:
        _diag, words = said_last(said.getvalue())
        if words.startswith("ambiguous"):
            shadowed("more than one member (%s)" % words)
        raise PeerRefusal("spawner-unknown",
                          "spawn: this machine has not read the spawner, %s (%s), from the project's log yet"
                          % (by["alias"], tag))
    if not (m.session == by["session"] and p.id == by["project"]):
        shadowed("%s (@%s, in %s)" % (m.alias, m.short, p.name))
    why = sminos.not_carried(p, org)
    if why:
        raise PeerRefusal("other",
                          "spawn: the spawner's %s, %s, reaches %s in project %s, which this machine's enrollment "
                          "does not carry (%s)" % (what, tag, m.alias, p.name, why))


def hold_to_channels(asked, org):
    if not asked:
        return
    kept = sminos.audience_module().kept_capability("channels")
    if kept is None:
        raise PeerRefusal("welcome-unknown", "spawn: this machine has kept no welcome of its endpoint yet")
    if kept is False:
        raise PeerRefusal("other", "spawn: this machine's endpoint serves no channels")
    for c in asked:
        known = sminos.known_project(c["id"])
        if known is None and sminos.org_retired(c["id"]):
            raise PeerRefusal("other", "spawn: the org's directory has retired channel %s (%s)" % (c["name"], c["id"]))
        why = sminos.not_carried(known, org) if known is not None else ""
        if why and why != sminos.LEFT_HERE:
            raise PeerRefusal("other", "spawn: this machine's enrollment does not carry channel %s (%s): %s"
                              % (known.name, c["id"], why))


# ------------------------------------------------------------------ target-side isolated executors


def _exec_spawn(payload):
    op = payload["op"]
    args = payload["args"]
    enrolled = sminos.enrollment()
    if enrolled is None:
        return {"ok": False, "code": "not-enrolled", "message": "this machine is not enrolled in an org"}
    org = str(args.get("org") or enrolled["org"])
    if org != enrolled["org"]:
        return {"ok": False, "code": "other-org", "message": "target belongs to org %s, not %s" % (enrolled["org"], org)}
    p = policy.load()
    if p["read_only"]:
        return {"ok": False, "code": "read-only", "message": "this machine is read-only"}
    if not p.get("allow_peer_rpc", True):
        return {"ok": False, "code": "peer-rpc-disabled", "message": "peer-rpc is disabled on this machine"}
    mode = str(args.get("permission_mode") or "auto")
    if mode not in policy.MODES or policy.MODES.index(mode) > policy.MODES.index(p["ceiling"]):
        return {"ok": False, "code": "ceiling", "message": "permission_mode %s exceeds ceiling %s" % (mode, p["ceiling"])}

    try:
        cwd = _resolve_peer_cwd(str(args.get("cwd") or ""), args.get("origin"))
        hold_to_origin(args.get("origin"), cwd)
        hold_to_org(org, cwd)
        alias = str(args.get("alias") or "") or sminos.auto_alias(args.get("brief") or "", group=sminos.derive_group(cwd), cwd=cwd)
        channels = args.get("channels") or []
        by = args.get("by")
        hold_to_spawner(by, channels, org, cwd, alias)
        hold_to_channels(channels, org)
    except PeerRefusal as r:
        return {"ok": False, "code": r.code, "message": r.message}

    req = {
        "v": 2,
        "org": org,
        "origin": args.get("origin"),
        "by": by,
        "channels": channels,
        "thread": args.get("thread"),
    }
    a = types.SimpleNamespace(
        alias=alias,
        task=str(args.get("task") or ""),
        cwd=cwd,
        worktree=str(args.get("worktree") or ""),
        brief=str(args.get("brief") or ""),
        model=str(args.get("model") or ""),
        effort=str(args.get("effort") or "") or None,
        settings=None,
        stamp=["rpc_nonce=" + op],
        permission_mode=mode,
        channel=None,
        no_channel=bool(args.get("no_channel", False)),
        agent=str(args.get("agent") or "") or None,
    )
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            res = sminos.spawn_here(a, asked=req, thread=req.get("thread"))
    except SystemExit as exc:
        _diag, words = said_last(err.getvalue())
        return {"ok": False, "code": "failed", "message": words or ("sminos spawn exited %s" % exc.code)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "code": "failed", "message": "%s: %s" % (type(exc).__name__, exc)}

    proj = res.get("project")
    out = {
        "session": res["session"],
        "short": res["short"],
        "seat": res["seat"],
        "alias": res["alias"],
        "status": res["status"],
        "cwd": res["cwd"],
        "machine": enrolled["machine"],
        "project": {"id": proj.id, "name": proj.name} if proj is not None else {"id": "", "name": ""},
        "channels": res.get("channels"),
        "not_carried": res.get("carriage"),
    }
    return {"ok": True, "result": out}


def _find_pinned_stop_target(project_id, thread_id, session_id):
    """Locate local `(seat, project, member, canonical_tid)` matching pinned `(project_id, thread_id, session_id)`."""
    seat = next((s for s in sminos.seats() if s["current"] == session_id or (thread_id and s["seat_id"] == thread_id)), None)
    if seat is not None:
        if seat["current"] != session_id:
            return None, "changed", "thread %s moved from %s to %s before stop arrived" % (
                seat["seat_id"][:8], session_id[:8], (seat["current"] or "")[:8])
        if thread_id and sminos._canonical_thread_id(session_id, seat=seat) not in (thread_id, seat["seat_id"]):
            return None, "changed", "session %s no longer belongs to thread %s" % (session_id[:8], thread_id[:8])
        proj = sminos.seat_project(seat)
        if project_id and proj is not None and proj.id != project_id:
            return None, "changed", "thread belongs to project %s, not %s" % (proj.id, project_id)
        return ("seat", seat, proj, None, sminos._canonical_thread_id(session_id, seat=seat) or seat["seat_id"]), None, None

    # Non-seat local member (only valid for retire, never halt)
    proj = sminos.known_project(project_id) if project_id else sminos.member_project_now(session_id)
    if proj is not None:
        m = next((x for x in sminos.members(proj) if x.local and x.session == session_id), None)
        if m is not None:
            tid = sminos._canonical_thread_id(session_id, member=m)
            if thread_id and tid and tid != thread_id:
                return None, "changed", "session %s no longer belongs to thread %s" % (session_id[:8], thread_id[:8])
            return ("member", None, proj, m, tid or thread_id), None, None
    return None, "no-session", "no local thread matching session %s" % session_id[:8]


def _exec_stop(payload):
    args = payload["args"]
    enrolled = sminos.enrollment()
    machine = enrolled["machine"] if enrolled else sminos.host_name()
    p = policy.load()
    if p["read_only"]:
        return {"ok": False, "code": "read-only", "message": "this machine is read-only"}
    if not p.get("allow_peer_rpc", True):
        return {"ok": False, "code": "peer-rpc-disabled", "message": "peer-rpc is disabled on this machine"}

    mode = args.get("mode")
    sid = str(args.get("session") or "")
    tid = str(args.get("thread") or "")
    pid = str(args.get("project") or "")
    force = bool(args.get("force", False))
    purge = bool(args.get("purge", False))
    if mode not in ("halt", "retire") or not sminos.UUID_RE.fullmatch(sid):
        return {"ok": False, "code": "bad-shape", "message": "peer.stop requires mode (halt|retire) and session UUID"}

    found, err_code, err_msg = _find_pinned_stop_target(pid, tid, sid)
    if found is None:
        return {"ok": False, "code": err_code, "message": err_msg}
    kind, seat, proj, member, canonical_tid = found

    if mode == "halt":
        if kind != "seat" or seat is None or sminos.opened_by_human(sid):
            return {"ok": False, "code": "not-seat",
                    "message": "halt stops a background thread spawned by sminos; %s is not one" % sid[:8]}
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                sminos._halt_pinned(seat, sid, force=force, expected_thread=canonical_tid)
        except SystemExit as exc:
            _diag, words = said_last(err.getvalue())
            code = "not-wakeable" if "cannot be woken" in words else ("changed" if "changed before" in words else "failed")
            return {"ok": False, "code": code, "message": words or ("halt exited %s" % exc.code)}
        return {"ok": True, "result": {"mode": "halt", "session": sid, "thread": canonical_tid,
                                       "alias": seat["alias"], "machine": machine, "purged": False}}

    # mode == "retire"
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            target_tuple = ("seat", seat, sid) if kind == "seat" else ("member", proj, member)
            sminos.release_refused(target_tuple, sid)
            how = sminos.OwnerAsk(sid, "purge" if purge else "retire", owner_unknown=False)
            if kind == "seat":
                ended = sminos._retire_one(seat, purge, sid, how, thread_id=canonical_tid)
                alias = seat["alias"]
            else:
                ended = sminos.retire_member(proj, member, purge, how=how, thread_id=canonical_tid)
                alias = member.alias
            sminos.board_after_end(ended, "purged" if purge else "retired")
    except SystemExit as exc:
        _diag, words = said_last(err.getvalue())
        code = "changed" if "changed before" in words else "failed"
        return {"ok": False, "code": code, "message": words or ("retire exited %s" % exc.code)}
    return {"ok": True, "result": {"mode": "retire", "session": sid, "thread": canonical_tid,
                                   "alias": alias, "machine": machine, "purged": purge}}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--exec-spawn"]:
        payload = json.loads(sys.stdin.read())
        print(json.dumps(_exec_spawn(payload), separators=(",", ":"), ensure_ascii=False), flush=True)
        return 0
    if argv == ["--exec-stop"]:
        payload = json.loads(sys.stdin.read())
        print(json.dumps(_exec_stop(payload), separators=(",", ":"), ensure_ascii=False), flush=True)
        return 0
    sys.stderr.write("usage: sminos_peer.py --exec-spawn | --exec-stop\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
