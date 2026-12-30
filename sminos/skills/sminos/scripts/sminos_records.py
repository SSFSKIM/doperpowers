#!/usr/bin/env python3
"""sminos_records — each session's machine-held record (O12 M1; the remote
layer's RL6): who owns the session, how it started, and what inference it
runs on.

`$SMINOS_HOME/session-records/<session>.json`, mode 0600, written whole and
atomically (sminos._write_record) under one lock for every change here:

    {session, source, origin, remoteSpawner?, owners, ownersProof,
     principal, inference, controller?, released?, access?, shares?,
     policyRev?, created, former}

- The provenance (`origin`, `owners`, `ownersProof`, `principal`,
  `inference`, `created`, `former`) rests on one kind of evidence, its
  `basis`, strongest first: `launch` (a pending launch claimed, or a desk or
  operator spawn), `lineage` (a predecessor's record, or the latest `joined`
  along the session's lineage that publishes), `hook` (the session's own
  environment, read by its hook or its bridge child, which speaks only for
  a session no launch and no lineage speaks for), `default` (nothing but
  the machine's defaults). `source` is the basis when the evidence is final
  and `default` when it is provisional: the defaults, or a launch or a
  continuation that copied a provisional record. A record is replaced, its
  `controller`, its policy and the owners an act added kept, only by
  strictly stronger evidence (strength: the basis's rank, then final over
  provisional), so it moves up at most a few times and never back.
- An owner an owner's act added (add_owner: a member of `owners` whose
  `record.owners` act adding it is in `ownersProof`) is the session's
  current state, as the policy is, not its evidence's: a record replaced by
  stronger evidence takes the provenance's owners and ownersProof, then each
  such member not already among them (added_by_acts) and, when there is
  one, every proof of the old record not already in its proof, in the old
  order: an add verifies only when its signer is the machine's owner or
  proven by an earlier proof (MAWS org-protocol's attest.ts), so the chain
  behind it is kept, though the members it proves are not made owners
  again. So an owner gained while the record was provisional or weaker is
  never lost to the evidence that replaces it. The `@machine` token stays
  the evidence's, and with no such owner the proof is the evidence's alone.
- `remoteSpawner {session, machine}`: a spawner on another machine, as
  the request of a spawn another machine asked for named it
  (sminos.spawn_provenance), or as a `joined` of the lineage published it
  (from_joined). Beside `origin` and never as its `spawnerSession`: a
  copy of sminos before it reads the origin alone, and would publish a
  spawner there taking an audience it was never told as the whole org's;
  this copy maps it into the published origin (spawn_origin,
  sminos.published_spawn). A spawner of this machine stays the origin's
  `spawnerSession`. It goes wherever the origin goes: a claim, a
  continuation (inherited).
- `controller {lane, since}` is current state, not provenance: set at each
  launch by the bridge's lane verdict (set_controller) and never copied.
  So is `released {at, id}`, the mark of a lane B session MAWS released to save
  memory (set_released, sminos_release), kept when a record is replaced.
- The policy (O18 D10): `access` (ACCESS, absent: listed), `shares`
  ([{member, grade}], GRADES) and `policyRev` (absent: 0), read with those
  defaults by sminos_audience.policy_of. It is the session's, not its
  evidence's: a record replaced by stronger evidence keeps its own, taking
  the provenance's only when it carries none (_record); a continuation's
  provenance carries its predecessor's (inherited), and a sminos spawn its
  spawner's access and shares (sminos.spawn_provenance), so a background
  copy, a resume or a seat never widens reach. It changes only through
  set_policy, which bumps policyRev (as add_owner does). A record whose
  policy fields do not read as these is no record (read gives None:
  unreadable, fail closed).
- `@machine`, as an owner or a principal, stands for this machine's owners;
  the endpoint resolves it against the org state, and it never leaves the
  machine. As an owner it may stand once, first, beside the member ids an
  owner's `manage` act added (add_owner; the remote layer's §5.8: the token
  follows the machine's owners, the added member is proven by its act in
  `ownersProof`). Nothing here leaves the machine but `origin`, and `owners`
  as member ids, on a final record's `joined` (sminos.published_provenance:
  a list holding the token publishes the endpoint's resolution of it, or
  none).
- No secret is ever in a record: a route names a file (the merged launch
  settings a seat ran with) or a gateway's scheme, host and port.

A spawn fixes its child's provenance before the child exists: it writes
`pending/<launch>.json` and launches with `SMINOS_LAUNCH=<launch>` in the
merged settings' `env`. The child's first SessionStart, a startup, binds the
launch to its session id with no lock (bind: `pending/<launch>.session`,
created whole by a link), and the claim (one rename to `<session>.json`) is
honoured for the bound session alone, whoever makes it: its hooks, until one
succeeds, or its spawner. A pending launch, or a binding, older than a day
is swept by the daemon (sweep_pending).

MAWS's engine host launches a session it spawned for a remote member with
`MAWS_LAUNCHED_BY` beside its member mark (O12 M11): the spawner, and a
proof file holding the sealed spawn action. The hook honours it for a
marked session alone (hook_provenance), and only for the first session of
its `appSessionId` (bind_launched: `launched/<sha256 of it>.jsonl`, created
whole by a link, later sessions appended under its lock); a later one is a
continuation of the latest before it.
"""
import contextlib
import fcntl
import functools
import glob
import hashlib
import heapq
import json
import os
import re
import stat
import sys
import time
import urllib.parse
import uuid

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import sminos  # noqa: E402
import sminos_audience  # noqa: E402
import sminos_marker as marker  # noqa: E402

LAUNCH_ENV = "SMINOS_LAUNCH"
LAUNCH_RE = re.compile(r"[0-9a-f]{32}")
MACHINE = "@machine"
SOURCES = ("launch", "hook", "lineage", "default")
RANK = {"default": 0, "hook": 1, "lineage": 2, "launch": 3}   # a basis's strength
LANES = ("A", "B")
PROVENANCE = ("origin", "owners", "ownersProof", "principal", "inference")
POLICY = ("access", "shares", "policyRev")
PENDING_KEPT_S = 86400
LAUNCHED_ENV = "MAWS_LAUNCHED_BY"
LAUNCHED_KEYS = ("appSessionId", "member", "device", "opId", "proofFile")
PROOF_MAX = 5 * 1024 * 1024   # the sealed action carries a brief up to the channel's 4 MiB


def records_dir():
    return os.path.join(sminos.root(), "session-records")


def record_path(sid, where=None):
    """`where`: records_dir() as the caller just took it, for many at once."""
    return os.path.join(where or records_dir(), sid + ".json")


def pending_path(launch):
    return os.path.join(records_dir(), "pending", launch + ".json")


class NoRecord(LookupError):
    """A policy change for a session with no record, or one that cannot be read."""


def _valid(rec):
    if not (isinstance(rec, dict) and isinstance(rec.get("owners"), list) and rec["owners"]
            and isinstance(rec.get("origin"), dict) and rec.get("source") in SOURCES):
        return False
    try:
        policy_carried(rec)
    except ValueError:
        return False
    return True


def checked_policy(access, shares):
    """(access, shares) when they are a record's: `access` one of ACCESS,
    `shares` a list of {member, grade}, one per member, grade one of GRADES;
    the shares as written, sorted by member. Otherwise ValueError."""
    if access not in sminos_audience.ACCESS:
        raise ValueError("access is one of %s: %r" % ("|".join(sminos_audience.ACCESS), access))
    if not isinstance(shares, list):
        raise ValueError("shares must be a list: %r" % (shares,))
    out = {}
    for s in shares:
        if not (isinstance(s, dict) and isinstance(s.get("member"), str) and s["member"]
                and s.get("grade") in sminos_audience.GRADES):
            raise ValueError("a share is {member, grade: %s}: %r" % ("|".join(sminos_audience.GRADES), s))
        if s["member"] in out:
            raise ValueError("two shares for %s" % s["member"])
        out[s["member"]] = {"member": s["member"], "grade": s["grade"]}
    return access, [out[m] for m in sorted(out)]


def policy_carried(src):
    """The policy fields (POLICY) a record or a provenance carries, as a
    dict of those present ({} for none); ValueError for one that does not
    read as a record's (checked_policy; policyRev an int >= 0)."""
    got = {k: src[k] for k in POLICY if k in src}
    if "access" in got:
        checked_policy(got["access"], [])
    if "shares" in got:
        got["shares"] = checked_policy(sminos_audience.DEFAULT_ACCESS, got["shares"])[1]
    if "policyRev" in got and not (type(got["policyRev"]) is int and got["policyRev"] >= 0):
        raise ValueError("policyRev must be an int >= 0: %r" % (got["policyRev"],))
    return got


def read(sid):
    """The session's record, or None when it has none (or an unreadable one).
    Records are written whole, by rename, so a stat tells one unchanged
    (sminos.json_at): the daemon's tick asks for every member's."""
    if not sminos.UUID_RE.fullmatch(str(sid or "")):
        return None
    try:
        rec = sminos.json_at(record_path(sid))
    except (OSError, ValueError):
        return None
    return rec if _valid(rec) else None


def read_strictly(sid):
    """read, from disk now and strictly (FV3's K10): the record, or None only where the session has no record file;
    sminos.PositionsUnread for one that is there and does not read as a record. read gives None for both, and
    lane_of(None) is A: a keyed act that would leave a lane B session alone reads its lane from this."""
    if not sminos.UUID_RE.fullmatch(str(sid or "")):
        return None
    path = record_path(sid)
    try:
        with open(path, "rb") as f:
            rec = json.loads(f.read().decode("utf-8"))
    except FileNotFoundError:
        if os.path.lexists(path):   # a dangling link: there, and not read
            raise sminos.PositionsUnread("session %s's record cannot be read" % sid[:8])
        return None
    except (OSError, ValueError) as e:
        raise sminos.PositionsUnread("session %s's record cannot be read: %s" % (sid[:8], e))
    if not _valid(rec):
        raise sminos.PositionsUnread("session %s's record is no record" % sid[:8])
    return rec


def unreadable(sid):
    """Whether the session has a record file that cannot be read as a
    record (read gives None): it is never written over, and never skipped
    along a lineage, since it may hold owners changed since."""
    return bool(sminos.UUID_RE.fullmatch(str(sid or ""))) and os.path.lexists(record_path(sid)) \
        and read(sid) is None


def is_final(rec):
    return bool(rec) and rec.get("source") != "default"


def basis(rec):
    """The evidence a record or a provenance rests on (RANK)."""
    b = rec.get("basis")
    return b if b in RANK else (rec.get("source") if rec.get("source") in RANK else "default")


def strength(rec):
    return RANK[basis(rec)], is_final(rec)


def stronger(prov, have):
    """Whether `prov` may replace the record `have`: strictly stronger
    evidence only, so equal evidence read twice never flips a record."""
    return have is None or strength(prov) > strength(have)


@contextlib.contextmanager
def _locked(deadline=None):
    """Every change to the records, one at a time across processes; with a
    deadline (the record hook's), waited for only until then (LockBusy)."""
    os.makedirs(records_dir(), mode=0o700, exist_ok=True)
    with open(os.path.join(records_dir(), ".lock"), "a") as lf:
        sminos.flock_until(lf, deadline)
        try:
            yield
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def checked_owners(owners):
    """`owners` when it is a record's: a non-empty list of strings, `@machine`
    at most once and only first (the members an owner added stand beside
    it); otherwise ValueError."""
    if not (isinstance(owners, list) and owners and all(isinstance(o, str) and o for o in owners)):
        raise ValueError("owners must be a non-empty list of strings: %r" % (owners,))
    if MACHINE in owners[1:]:
        raise ValueError("owners holds %s other than once, first: %r" % (MACHINE, owners))
    return owners


def added_by_acts(rec):
    """The owners of `rec` an owner's act added, in its order: each a member
    of its `owners` whose `record.owners` act adding it is in its
    `ownersProof`."""
    owners = rec.get("owners") if isinstance(rec.get("owners"), list) else []
    proofs = rec.get("ownersProof") if isinstance(rec.get("ownersProof"), list) else []
    added = {p["args"].get("member") for p in proofs if isinstance(p, dict) and p.get("action") == "record.owners"
             and isinstance(p.get("args"), dict) and isinstance(p["args"].get("member"), str)}
    return [o for o in owners if o in added and o != MACHINE]


def _record(sid, prov, created=None, have=None):
    """A record of `prov`, replacing `have` (the session's record, or None):
    its `controller` kept, its policy kept whole when it carries one, else
    the provenance's (a continuation's or a spawn's), and the owners an act
    added kept beside the provenance's (added_by_acts), with every proof of
    `have` after the provenance's, the chain behind their acts."""
    checked_owners(prov.get("owners"))
    rec = {"session": sid, "source": prov.get("source") or "default", "basis": basis(prov)}
    for k in PROVENANCE:
        rec[k] = prov[k]
    rec.update(remote_spawner(prov))
    members = added_by_acts(have or {})
    if members:
        rec["owners"] = checked_owners(list(rec["owners"]) + [m for m in members if m not in rec["owners"]])
        proof = list(rec["ownersProof"]) if isinstance(rec["ownersProof"], list) else []
        for p in have["ownersProof"]:
            if p not in proof:
                proof.append(p)
        rec["ownersProof"] = proof
    controller = (have or {}).get("controller")
    if controller:
        rec["controller"] = controller
    if (have or {}).get("released"):
        rec["released"] = have["released"]   # current state, as the controller is (sminos_release)
    rec.update(policy_carried(have or {}) or policy_carried(prov))
    rec["created"] = created or prov.get("created") or sminos.now()
    rec["former"] = list(prov.get("former") or [])
    return rec


def _write(sid, rec):
    """The one write of a session's record, under the records' lock. OSError, nothing written, once the session's
    move has taken the record, or for a session that lives elsewhere (sminos.frozen): what is written here then is
    nobody's."""
    if sminos.frozen(sid):
        raise OSError("the record of session %s is not written: %s" % (sid[:8], sminos.moving_words(sid)))
    sminos._write_record(record_path(sid), rec)


def establish(sid, prov, deadline=None):
    """(record, changed): the session's record, written from `prov` (a
    provenance: PROVENANCE's fields, `source`, `basis`, maybe `former`) when
    it has none or `prov` is stronger evidence than its own (stronger);
    otherwise the record it has, unchanged; (None, False) when its record
    file exists but cannot be read (unreadable), which is never replaced."""
    with _locked(deadline):
        have = read(sid)
        if have is None and os.path.lexists(record_path(sid)):
            return None, False
        if not stronger(prov, have):
            return have, False
        rec = _record(sid, prov, have=have)
        _write(sid, rec)
        return rec, True


def lane_of(rec):
    """Whether a session is lane A or B by its record (`rec`, None for
    none): B when its controller says so, or when no controller is set yet
    and the engine host launched it (origin `maws`), else A. The one rule:
    RL10's `member` frame states it (sminos_uplink.member_frame), and a
    session is a thread exactly when it is lane A (sminos_threads.ensure)."""
    rec = rec or {}
    origin = rec.get("origin") if isinstance(rec.get("origin"), dict) else {}
    controller = rec.get("controller") if isinstance(rec.get("controller"), dict) else None
    return "B" if (controller or {}).get("lane") == "B" or (controller is None and origin.get("kind") == "maws") \
        else "A"


def set_controller(sid, lane, since=None):
    """The session's current controller, `{lane, since}`, on its existing
    record, its provenance untouched (the bridge's lane verdict, O12 M3).
    False when the session has no record yet."""
    if lane not in LANES:
        raise ValueError("lane is A or B: %r" % (lane,))
    with _locked():
        rec = read(sid)
        if rec is None or sminos.frozen(sid):
            return False
        rec["controller"] = {"lane": lane, "since": since or sminos.now()}
        _write(sid, rec)
        return True


def released(rec):
    """The release mark on a session's record (`released {at, id}`, written by
    `sminos release`: MAWS stopped its process to save memory and will run
    it again; sminos_release), or None. Only a lane B record's counts: a
    session reopened as lane A (a terminal's `--resume`) is no MAWS
    release, whatever mark it still carries."""
    mark = (rec or {}).get("released")
    return mark if isinstance(mark, dict) and isinstance(mark.get("at"), str) and lane_of(rec) == "B" else None


def set_released(sid, release, at=None, deadline=None, expect=None):
    """The release mark set (`release`, at `at`, by default now) or taken
    off the session's existing record, its provenance untouched; the record
    as written, or None when the session has no record (or one that cannot
    be read). Taking off a mark that is not there writes nothing, nor one
    that is not `expect` when it is given (a release made since stands)."""
    with _locked(deadline):
        rec = read(sid)
        if rec is None:
            return None
        if release:
            rec["released"] = {"at": at or sminos.now(), "id": uuid.uuid4().hex}   # `id`: each release its own
        elif "released" in rec and (expect is None or rec["released"] == expect):
            del rec["released"]
        else:
            return rec
        _write(sid, rec)
        return rec


def set_policy(sid, mutate, deadline=None):
    """(record, changed): the session's policy changed under the records'
    lock, the one write of it (O18 D10; set_visibility's). `mutate(access,
    shares)` is given the record's (sminos_audience.policy_of, the shares a
    fresh list) and returns the new (access, shares) (checked_policy); a
    change bumps policyRev and writes the record whole, everything else in
    it as read; no change writes nothing. NoRecord when the session has no
    record or its record file cannot be read: a policy is never set on
    nothing, nor over owners a record may hold."""
    with _locked(deadline):
        rec = read(sid)
        if rec is None:
            raise NoRecord("session %s has %s" % (str(sid)[:8], "a record that cannot be read"
                                                   if unreadable(sid) else "no record"))
        access, shares, rev = sminos_audience.policy_of(rec)
        new = checked_policy(*mutate(access, [dict(s) for s in shares]))
        if new == checked_policy(access, shares):
            return rec, False
        rec["access"], rec["shares"], rec["policyRev"] = new[0], new[1], rev + 1
        _write(sid, rec)
        return rec, True


def add_owner(sid, member, proof, deadline=None):
    """(record, changed): `member` added to the session's owners under the
    records' lock, its act (`proof`, verbatim) appended to `ownersProof`,
    policyRev bumped (an owner change moves a private session's audience,
    owners and shares, and every owner change republishes its `joined`); the
    record written whole, everything else as read. A member already an owner
    changes nothing and writes nothing. NoRecord as set_policy's."""
    with _locked(deadline):
        rec = read(sid)
        if rec is None:
            raise NoRecord("session %s has %s" % (str(sid)[:8], "a record that cannot be read"
                                                   if unreadable(sid) else "no record"))
        if member in rec["owners"]:
            return rec, False
        rec["owners"] = checked_owners(list(rec["owners"]) + [member])
        rec["ownersProof"] = (list(rec["ownersProof"]) if isinstance(rec.get("ownersProof"), list) else []) + [proof]
        rec["policyRev"] = sminos_audience.policy_of(rec)[2] + 1
        _write(sid, rec)
        return rec, True


def new_launch():
    return uuid.uuid4().hex


def binding_path(launch):
    return os.path.join(records_dir(), "pending", launch + ".session")


def bound_to(launch):
    """The session a launch is bound to, or "" for none (or one unreadable)."""
    if not LAUNCH_RE.fullmatch(str(launch or "")):
        return ""
    try:
        with open(binding_path(launch)) as f:
            sid = f.read().strip()
    except OSError:
        return ""
    return sid if sminos.UUID_RE.fullmatch(sid) else ""


def bind(launch, sid):
    """Binds a launch to the first session that asks: the seat's own
    SessionStart (before any tool of it runs), else its spawner once the
    harness names it. A file created whole by one link, no lock taken, so
    a claim that cannot have the records' lock still leaves the launch
    bound, and a session a seat's Bash starts later finds it bound to
    another. Returns the session it is bound to ("" when it cannot say)."""
    if not (LAUNCH_RE.fullmatch(str(launch or "")) and sminos.UUID_RE.fullmatch(str(sid or ""))):
        return ""
    path = binding_path(launch)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = "%s.%d.%s.tmp" % (path, os.getpid(), uuid.uuid4().hex[:8])
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(sid + "\n")
        try:
            os.link(tmp, path)
        except FileExistsError:
            pass
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return bound_to(launch)


def write_pending(launch, prov, joins=""):
    """A launch's provenance, waiting for its session to claim it. `joins`:
    the project its session is placed in, whatever its folder says (a
    scratch folder's, spawned from another machine), which the claim writes
    as its join override."""
    if not LAUNCH_RE.fullmatch(launch):
        raise ValueError("bad launch id: %r" % (launch,))
    checked_owners(prov.get("owners"))
    policy_carried(prov)
    os.makedirs(os.path.dirname(pending_path(launch)), mode=0o700, exist_ok=True)
    sminos._write_record(pending_path(launch), {**prov, "created": prov.get("created") or sminos.now(),
                                                    **({"joins": joins} if joins else {})})


def drop_pending(launch):
    for path in (pending_path(launch), binding_path(launch)):
        try:
            os.unlink(path)
        except OSError:
            pass


def claim(launch, sid, deadline=None):
    """The session's record from a pending launch: honoured only for the
    session the launch is bound to (bind), by one rename, and never over a
    record a launch already established. The claimed record, or None."""
    if not (LAUNCH_RE.fullmatch(str(launch or "")) and sminos.UUID_RE.fullmatch(str(sid or ""))):
        return None
    if bound_to(launch) != sid:
        return None
    with _locked(deadline):
        have = read(sid)
        if have is not None and basis(have) == "launch":
            return None
        try:
            with open(pending_path(launch)) as f:
                joins = json.load(f).get("joins")
        except (OSError, ValueError, AttributeError):
            joins = None
        if isinstance(joins, str) and sminos.valid_name(joins):
            sminos.write_override(sid, joins)   # before the claim: no hook of its own resolves its project without it
        try:
            os.replace(pending_path(launch), record_path(sid))
        except FileNotFoundError:
            return None
        try:
            with open(record_path(sid)) as f:
                prov = json.load(f)
        except (OSError, ValueError):
            prov = None
        try:
            if not (isinstance(prov, dict) and all(k in prov for k in PROVENANCE)):
                raise ValueError("not a provenance")
            checked_owners(prov["owners"])
            policy_carried(prov)
        except ValueError:
            # Not a provenance this code wrote: the claim stands, its content does not. Its policy is unknown too
            # (its spawner may have been private): the narrowest, as for a spawner whose record cannot be read.
            prov = {**default_provenance(), "access": "private", "shares": []}
        rec = _record(sid, {**prov, "basis": "launch"}, have=have)
        _write(sid, rec)
        return rec


def sweep_pending(now=None):
    """Removes the pending launches no session claimed within
    PENDING_KEPT_S, and their bindings (those of claimed launches too);
    returns the ids of the launches removed."""
    now = time.time() if now is None else now
    d = os.path.dirname(pending_path("0" * 32))
    try:
        names = os.listdir(d)
    except OSError:
        return []
    gone = []
    for name in sorted(names):
        launch, ext = os.path.splitext(name)
        if ext not in (".json", ".session") or not LAUNCH_RE.fullmatch(launch):
            continue
        try:
            if now - os.stat(os.path.join(d, name)).st_mtime < PENDING_KEPT_S:
                continue
            os.unlink(os.path.join(d, name))
        except OSError:
            continue
        if ext == ".json":
            gone.append(launch)
    return gone


# ------------------------------------------------------------ provenance


def slot(env=None):
    """The config-dir slot an environment runs on: CLAUDE_CONFIG_DIR, else
    the default `~/.claude`."""
    return {"kind": "slot", "configDir": sminos.config_dir(env)}


def base_url_ref(url):
    """`base-url:<scheme>://<host>[:<port>]` for a gateway's base URL (no
    credentials, path or query), or None for one that names no host."""
    try:
        p = urllib.parse.urlsplit(str(url or "").strip())
        host, port = p.hostname, p.port
    except ValueError:
        return None
    if not (p.scheme and host):
        return None
    host = "[%s]" % host if ":" in host else host
    return "base-url:%s://%s%s" % (p.scheme.lower(), host, ":%d" % port if port else "")


def session_inference(env=None):
    """The inference a session's own environment shows: the gateway its
    ANTHROPIC_BASE_URL names (as MAWS's gateway launches set it), else its slot."""
    env = os.environ if env is None else env
    ref = base_url_ref(env.get("ANTHROPIC_BASE_URL")) if env.get("ANTHROPIC_BASE_URL") else None
    return {"kind": "route", "settingsRef": ref} if ref else slot(env)


def default_provenance(source="default"):
    """The machine's defaults: its owners, a terminal origin, the default
    slot; final and resting on `source` when it is not `default`."""
    return {"origin": {"kind": "terminal"}, "owners": [MACHINE], "ownersProof": [], "principal": MACHINE,
            "inference": slot({}), "source": source, "basis": source}


def hook_provenance(marked, env=None, session=""):
    """A session nobody launched through sminos, from its own environment:
    MAWS's when its host marked it (sminos.member_mark), else a terminal's.
    A marked session whose MAWS_LAUNCHED_BY parses (launched_by) is its
    spawner's, with the proof file's action as its ownersProof when the file
    bears the spawn out (launched_proof)."""
    env = os.environ if env is None else env
    prov = {**default_provenance("hook"), "origin": {"kind": "maws" if marked else "terminal"},
            "inference": session_inference(env)}
    launched = launched_by(env) if marked else None
    if launched is None:
        return prov
    member = launched["member"]
    return {**prov, "owners": [member], "principal": member, "origin": {"kind": "maws", "requester": member},
            "ownersProof": launched_proof(launched, session)}


def launched_by(env=None):
    """MAWS_LAUNCHED_BY as a dict of its five non-empty strings
    (LAUNCHED_KEYS), or None when it is unset or does not parse so."""
    env = os.environ if env is None else env
    try:
        v = json.loads(env.get(LAUNCHED_ENV) or "")
    except ValueError:
        return None
    if not (isinstance(v, dict) and all(isinstance(v.get(k), str) and v[k] for k in LAUNCHED_KEYS)) \
            or v["member"] == MACHINE:
        return None
    return {k: v[k] for k in LAUNCHED_KEYS}


def launched_proof(launched, session=""):
    """[the sealed spawn action] when the proof file is a regular file of at
    most PROOF_MAX bytes holding the envelope {member, device, opId, action}
    whose member, device and opId are the variable's, and whose action names
    the same device and opId (it carries no member: the endpoint's binding
    is). Otherwise [], said in daemon.log without the file's content. The
    proof attests; the owners follow the variable either way, which the
    engine host set once the endpoint authorized the spawn."""
    why, data = None, b""
    try:
        fd = os.open(launched["proofFile"], os.O_RDONLY | os.O_NONBLOCK)
    except OSError as e:
        why = "cannot be opened (%s)" % (e.strerror or type(e).__name__)
    else:
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                why = "is not a regular file"
            elif st.st_size > PROOF_MAX:
                why = "is larger than %d bytes" % PROOF_MAX
            else:
                while len(data) <= PROOF_MAX and (chunk := os.read(fd, PROOF_MAX + 1 - len(data))):
                    data += chunk
                why = "is larger than %d bytes" % PROOF_MAX if len(data) > PROOF_MAX else None
        except OSError as e:
            why = "cannot be read (%s)" % (e.strerror or type(e).__name__)
        finally:
            os.close(fd)
        if why is None:
            try:
                env = json.loads(data)
            except ValueError:
                env = None
            action = env.get("action") if isinstance(env, dict) else None
            if not isinstance(env, dict):
                why = "does not parse as a JSON object"
            elif any(env.get(k) != launched[k] for k in ("member", "device", "opId")):
                why = "names another member, device or opId than %s" % LAUNCHED_ENV
            elif not isinstance(action, dict):
                why = "holds no action object"
            elif any(action.get(k) != launched[k] for k in ("device", "opId")):
                why = "holds an action for another device or opId"
            else:
                return [action]
    try:
        sminos.daemon_log("record: session %s: the spawner's proof %s: its ownersProof is []"
                          % (str(session)[:8] or "?", why))
    except OSError:
        pass
    return []


def launched_path(app):
    """The sessions bound to a MAWS appSessionId, one JSON line each in the
    order they claimed it; named by its hash, since MAWS's id is any
    non-empty string."""
    return os.path.join(records_dir(), "launched", hashlib.sha256(app.encode("utf-8")).hexdigest() + ".jsonl")


def _launched_sessions(text):
    out = []
    for line in text.splitlines():
        try:
            sid = json.loads(line).get("session")
        except (ValueError, AttributeError):
            continue   # a line torn by a crash
        if isinstance(sid, str) and sminos.UUID_RE.fullmatch(sid) and sid not in out:
            out.append(sid)
    return out


def bind_launched(app, sid, deadline=None):
    """The sessions bound to `app` before `sid`, newest first, binding `sid`
    when it is not yet: [] for its first session, which takes the variable.
    The first binding is a file created whole by one link (bind's rule), so
    of two claimants exactly one is first; a later session is appended under
    the file's lock (waited for until `deadline`, else LockBusy)."""
    path = launched_path(app)
    line = json.dumps({"appSessionId": app, "session": sid, "at": sminos.now()}) + "\n"
    try:
        with open(path) as f:
            have = _launched_sessions(f.read())
    except FileNotFoundError:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        tmp = "%s.%d.%s.tmp" % (path, os.getpid(), uuid.uuid4().hex[:8])
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "w") as f:
                f.write(line)
            try:
                os.link(tmp, path)
                return []
            except FileExistsError:
                pass
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        have = []
    if sid in have:
        return list(reversed(have[:have.index(sid)]))
    with open(path, "a+") as f:
        sminos.flock_until(f, deadline)
        try:
            f.seek(0)
            text = f.read()
            have = _launched_sessions(text)
            if sid in have:
                return list(reversed(have[:have.index(sid)]))
            f.write(line if not text or text.endswith("\n") else "\n" + line)
            f.flush()
            return list(reversed(have))
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def remote_spawner(src):
    """{remoteSpawner} of a record or a provenance that holds a whole one
    ({session, machine}); {} otherwise."""
    pair = src.get("remoteSpawner")
    if isinstance(pair, dict) and sminos.UUID_RE.fullmatch(str(pair.get("session") or "")) \
            and isinstance(pair.get("machine"), str) and pair["machine"]:
        return {"remoteSpawner": {"session": pair["session"], "machine": pair["machine"]}}
    return {}


def spawn_origin(rec):
    """(origin, the spawner's machine or ""): a record's origin with its
    spawner as the record holds it, a spawner on another machine
    (remoteSpawner) as the origin's `spawnerSession` beside its machine:
    the one it lives on now, for one that was moved from or to here."""
    origin = dict(rec["origin"]) if isinstance((rec or {}).get("origin"), dict) else {}
    pair = remote_spawner(rec or {}).get("remoteSpawner")
    if pair is None:
        spawner, machine = origin.get("spawnerSession"), ""
        if not isinstance(spawner, str):
            return origin, ""
    else:
        spawner, machine = pair["session"], pair["machine"]
        origin["spawnerSession"] = spawner
    lives = sminos.home_module().machine_of(spawner)
    return origin, machine if lives is None else lives


def spawner_moved(rec, here):
    """A record brought from the machine `here` names, made this machine's: its spawner in the form that says the same
    from here (`remoteSpawner`, or the origin's own for one of this machine). A copy."""
    origin, machine = spawn_origin(rec)
    spawner = origin.pop("spawnerSession", None)
    if not isinstance(spawner, str):
        return rec
    machine = machine or here
    out = {k: v for k, v in rec.items() if k != "remoteSpawner"}
    if sminos.is_self(machine):
        return {**out, "origin": {**origin, "spawnerSession": spawner}}
    return {**out, "origin": origin, "remoteSpawner": {"session": spawner, "machine": machine}}


def spawner_went(session):
    """Every record here that names the session as its spawner written again as it is: each of its children is looked
    at afresh, and publishes the machine it lives on now (spawn_origin)."""
    name = json.dumps(session).encode()
    with _locked(time.time() + 5.0):
        for path in glob.glob(os.path.join(glob.escape(records_dir()), "*.json")):
            sid = os.path.basename(path)[:-5]
            try:
                with open(path, "rb") as f:
                    if name not in f.read():
                        continue
                rec = read(sid)
                if rec is not None and spawn_origin(rec)[0].get("spawnerSession") == session \
                        and not sminos.frozen(sid):
                    _write(sid, rec)
            except OSError as e:
                sminos.daemon_log("move: the record of %s, which %s started, was not looked at again: %s"
                                  % (sid[:8], session[:8], e))


def inherited(rec, former):
    """A continuation's provenance: its predecessor's record, provisional
    when that one is, its policy included, with the sessions it continues
    (`former`, newest first)."""
    return {**{k: rec[k] for k in PROVENANCE}, **remote_spawner(rec), **policy_carried(rec),
            "source": "lineage" if is_final(rec) else "default",
            "basis": "lineage", "former": list(dict.fromkeys(list(former) + list(rec.get("former") or [])))}


def from_joined(event, former=()):
    """A provenance from a `joined` that publishes: its owners and
    origin; the principal its requester's for a desk spawn, else the
    machine's; the default slot (the log carries no inference). The log
    carries no policy either, so it is read from where the `joined` sits
    (O18 D6): under an audience stream its session was private, and a
    continuation known only from it is private with no shares, its shares
    unknown — the narrowest, for its owner to widen; under the plain
    writer, the listed default."""
    origin = event["origin"] if isinstance(event.get("origin"), dict) else {"kind": "terminal"}
    requester = origin.get("requester") if origin.get("kind") == "maws" else None
    spawner, machine, remote = origin.get("spawnerSession"), event.get("by_machine"), {}
    if isinstance(spawner, str):
        if not (isinstance(machine, str) and machine):
            # Another machine's joined naming no machine: its spawner is that machine's.
            named = event.get("machine")
            mine = not (isinstance(named, str) and named) \
                or sminos.is_self(named, sminos.writer_session(str(event.get("writer") or "")))
            machine = "" if mine else named
        if machine and not sminos.is_self(machine, spawner):
            # Another machine's spawner: kept where a copy before S1 does not read it (remoteSpawner).
            origin = {k: v for k, v in origin.items() if k != "spawnerSession"}
            remote = {"remoteSpawner": {"session": spawner, "machine": machine}}
    return {**default_provenance("lineage"), "origin": origin, "owners": list(event["owners"]), **remote,
            "principal": requester if isinstance(requester, str) and requester else MACHINE,
            **({"access": "private", "shares": []} if sminos.is_stream(event.get("writer")) else {}),
            "former": list(former)}


# ------------------------------------------------------------- whose a session is, asked after it ended


def ownership(sid):
    """What is held here of whose the session is, as the endpoint asks it
    (RL10's `ownership?`), above all for one that has ended, which no member
    frame names. Read from disk now, and only read: no record is made,
    renewed or repaired. It states and never judges: whom `@machine` stands
    for, and who may read what the session left, is the endpoint's.

    {standing, reason?, record, lane?, owners?, named, machines, bound?}

    - `standing`: `running` (a process holds it), `member` (one with no
      process, or the current session of a thread that hasn't ended, or one
      MAWS released), `ended` (its latest membership is a retirement, whose
      `reason` is beside it), `never` (no membership of it is held here),
      `elsewhere` (its home is another machine, or it is on its way), or
      `unknown`: a file that could change the answer does not read.
    - `record`: `final`, `provisional`, `none` or `unread`; with one of the
      first two its `lane` and its `owners` as they stand, the token
      included. A provisional record rests on no evidence, and that a
      session was started for someone else may be what was missing: its
      `@machine` is a default, not a finding.
    - `named`: every member that anything held here names as an owner of the
      session or as who asked for it: its record, its `joined` events, the
      owners the endpoint last resolved. Where the session's own record
      names nobody, the same of its thread's other sessions, which it may
      have continued. The machine's own owners can be among them, as the
      endpoint once resolved the token.
    - `machines`: the other machines a session of which asked for it, or
      under whose name it wrote.
    - `bound`: true where its record names nobody and it, or another session
      of its thread, was bound to a launch: MAWS's for a remote member, or
      one still pending here."""
    return ownerships([sid])[sid]


def ownerships(sessions):
    """The same statements in one read. Share only the expensive walks, never
    a judgement or a previous ask. A torn writer affects the sessions whose
    evidence depends on that file, not every session in the group."""
    before = {sid: _home_of(sid) for sid in sessions}
    unread = []
    try:
        threads = sminos.threads_module().threads_of_strictly(sessions)
    except sminos.PositionsUnread as e:
        threads = {}
        unread.append(str(e))
    read = _OwnershipRead(unread)
    states = sminos.absences_now(before) if len(before) > 1 else {}
    return {sid: _ownership(sid, home, threads.get(sid), read, list(unread), states.get(sid))
            for sid, home in before.items()}


class _OwnershipRead:
    """One ask only. Continuations may each need every writer of their
    thread: share the reads, including which of them failed."""

    def __init__(self, unread):
        self.identity = _identity(unread)
        self.files = _membership_files(unread)
        self.bindings = functools.cache(_bindings)
        self.record = functools.cache(_own_record)
        self.lines = functools.cache(_membership_lines)
        try:
            self.audiences = sminos_audience._read_audiences()
        except sminos_audience.StreamUnknown as e:
            unread.append(str(e))
            self.audiences = {}


def _ownership(sid, before, thread, read, unread, absence):
    out = {}
    rec, kind = read.record(sid)
    if rec is not None:
        out.update(lane=lane_of(rec), owners=list(rec["owners"]))
    threads = sminos.threads_module()
    named, machines = _names(rec)
    whose = {sid}
    if not any(m != MACHINE for m in named if isinstance(m, str)):
        whose.update(s for s in (thread or {}).get("sessions") or [] if sminos.UUID_RE.fullmatch(str(s)))
        bound, failed = read.bindings()
        unread.extend(failed)
        if not whose.isdisjoint(bound):
            out["bound"] = True
    for other in whose - {sid}:
        earlier, status = read.record(other)
        if status == "unread":
            unread.append(other)
        names, asked = _names(earlier)
        named += names
        machines += asked
    for s in whose:
        named += (sminos_audience.entry_of(s, read.audiences) or {}).get("owners") or []
    (me, former), lasts = read.identity, {}
    for pid, session, host, events in _memberships(whose, read, unread):
        # A name this machine had is still its own for the sessions it held under it, and may be another's since.
        if session not in former.get(host, ()):
            machines.append(host)
        for e in events:
            if e["kind"] == "joined":
                named += e["owners"] if isinstance(e.get("owners"), list) else []
                named.append((e["origin"] if isinstance(e.get("origin"), dict) else {}).get("requester"))
                machines.append(e.get("by_machine"))
        if session == sid:
            lasts.setdefault(pid, []).append(events)
    lasts = {pid: threads.in_effect(list(heapq.merge(*files, key=lambda e: e["ts"]))) for pid, files in lasts.items()}
    if absence is None:
        absence = sminos.absence_now(sid)
    # The home is read around the rest: a move takes and puts back the record and the log between its markers.
    homes = {before, _home_of(sid)}
    # The number of its home before the clock, and a `joined` before a retirement of the same moment.
    latest = max(filter(None, lasts.values()), default=None,
                 key=lambda e: (threads.home_of(e), str(e.get("ts") or ""), e["kind"] == "joined"))
    into = lasts.get(latest.get("project")) if latest is not None and latest.get("reason") == "moved" else None
    held = thread is not None and thread["current"] == sid and not threads.record_ended(thread)
    if "elsewhere" in homes or (latest is not None and latest["kind"] == "moved"):
        standing = "elsewhere"
    elif absence == "running":
        standing = "running"
    elif "unknown" in homes or unread or absence == "uncertain":
        standing = "unknown"
    elif held or released(rec) is not None:
        standing = "member"
    elif latest is None:
        standing = "never"
    elif "joined" in (latest["kind"], (into or latest)["kind"]):
        standing = "member"
    else:
        standing = "ended"
        out["reason"] = str(latest.get("reason") or "")
    texts = lambda found: sorted({x for x in found if isinstance(x, str) and x})   # noqa: E731
    return {"standing": standing, "record": kind, **out, "named": [m for m in texts(named) if m != MACHINE],
            "machines": [m for m in texts(machines) if m != me]}


def _own_record(sid):
    """The record and its standing; another session's counts as unread."""
    try:
        rec = read_strictly(sid)
    except sminos.PositionsUnread:
        return None, "unread"
    if rec is None:
        return None, "none"
    if rec.get("session") != sid or not all(isinstance(o, str) and o for o in rec["owners"]):
        return None, "unread"
    return rec, "final" if is_final(rec) else "provisional"


def _names(rec):
    """([whom a record names], [the machine whose session asked for it])."""
    if rec is None:
        return [], []
    return ([*rec["owners"], rec.get("principal"), rec["origin"].get("requester")],
            [(remote_spawner(rec).get("remoteSpawner") or {}).get("machine")])


def _identity(unread):
    """machine_identity_now, a file of it that is there and does not read added to `unread`."""
    rl10 = sminos.sibling_module("sminos_rl10")
    if rl10.cut_over() and rl10.cutover() is None:
        unread.append(rl10.IDENTITY_FILE)
    return sminos.machine_identity_now()


def _listing(path, unread):
    """The names in a directory now, none where it isn't there."""
    try:
        return os.listdir(path)
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError:
        unread.append(path)
        return []


# A bound id may be the only intact part of a torn file. Match at every
# position, including adjacent and overlapping ids, like the single-id substring check.
_BOUND_ID = re.compile(r"(?=(%s))" % sminos.UUID_RE.pattern[1:-1])


def _bindings():
    """Session ids bound to a launch MAWS made for a
    remote member (bind_launched), or to one of this sminos not claimed yet
    (bind). By the text: a file torn elsewhere still says so of them."""
    found, unread = set(), []
    for kind, ext in (("launched", ".jsonl"), ("pending", ".session")):
        where = os.path.join(records_dir(), kind)
        names = _listing(where, unread)
        for name in names:
            if not name.endswith(ext) or (kind == "pending" and name[:-len(ext)] + ".json" not in names):
                continue
            try:
                with open(os.path.join(where, name), encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except FileNotFoundError:
                continue   # claimed or swept as they were read
            except OSError:
                unread.append(name)
                continue
            found.update(match[1] for match in _BOUND_ID.finditer(text))
    return found, unread


def _membership_files(unread):
    """(project id, machine name, path) by session for the writer files
    in any project's log here, its
    audience streams' too, read from disk now. Found by the files' names and
    by nothing that would have to be whole first: not a registration, a
    catalog of streams, or the names this machine had."""
    files = {}
    for pid in sminos._project_dirs(unread):
        if sminos.is_channel_id(pid):
            continue
        where = os.path.join(sminos.projects_root(), pid, "log")
        for name in _listing(where, unread):
            if not name.endswith(".jsonl"):
                continue
            for sid in {m[1] for m in _BOUND_ID.finditer(name)}:
                host, found, rest = name.partition("." + sid)
                if found and rest.startswith((".", "~")):
                    files.setdefault(sid, []).append((pid, host, os.path.join(where, name)))
    return files


def _memberships(sids, read, unread):
    # Files for one writer keep directory order. A thread's other writers
    # only contribute names; their order never chooses a membership.
    for sid in sids:
        for pid, host, path in read.files.get(sid, ()):
            events, failed = read.lines(path)
            if failed:
                unread.append(path)
            yield pid, sid, host, events


def _membership_lines(path):
    """The membership events of a writer file in order, and whether any
    part was unreadable (a torn line could hide one). A line that names none
    is not parsed: a session's log is mostly its messages."""
    out, failed = [], False
    try:
        with open(path, "rb") as f:
            for line in f:
                text = line.strip()
                if text and not text.endswith(b"}"):
                    failed = True
                elif b'"joined"' in text or b'"retired"' in text or b'"moved"' in text:
                    e = sminos.parse_event(text.decode("utf-8", "replace"))
                    if not e or (e.get("reason") == "moved" and not isinstance(e.get("project"), str)):
                        failed = True
                    elif e["kind"] in ("joined", "retired", "moved"):
                        out.append(e)
    except OSError:
        failed = True
    return out, failed


def _home_of(sid):
    """"elsewhere", "unknown" or "" (here), as the session's marker says."""
    state = marker.moving(sid)
    return state if state in ("", "unknown") else "elsewhere"
