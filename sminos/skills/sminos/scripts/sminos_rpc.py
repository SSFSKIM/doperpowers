#!/usr/bin/env python3
"""sminos_rpc — the RPCs a member's device sends this machine through its
endpoint (DC7 M3 of the desk: DX6's shapes and the machine's policy, §5's
paths, §6's boundary; RL10, O12 M5).

An RPC arrives as RL10's `rpc` frame and leaves as `rpc-result`, republished
after every connect until the endpoint's `rpc-ack`. The daemon is the
execution boundary: an RPC runs only once every check below holds, in this
order, and the first that fails is its answer, as DX6's error code:

1. the project it names (`bad-shape` when it names none); then its
   operation id (RL4, the remote layer's Decision Log 18): an
   `opId` is 16-128 characters of base64url's alphabet (`bad-op-id`), and
   carries `opCreated`, the app's time when it chose the id, kept across
   reseals, no later than `created` by more than FRESH_S (`bad-op-created`);
2. where it runs: `machine` is this machine's enrolled name
   (`wrong-machine`), `project` a hub project of this machine in its org
   (`unknown-project`), the session one that joined that project from this
   machine, ended or not (`no-session`);
3. the ledger, keyed by the op: the `opId`, else the nonce (an RPC without
   one, as DX6 defined it). An op it knows is answered from it and never run
   again; one it holds a tombstone for is refused `tombstoned`; one whose
   `opCreated` (a nonce-keyed RPC's `created`) is older than OP_HORIZON is
   refused `expired`, since the ledger's day may have dropped it;
4. freshness: `created` within 60 s of this machine's clock, either way
   (`stale`), so the ledger's day covers every nonce that could still pass;
   daemon.log says when it was created, when the stream's reader took it,
   and its age, so a hold on the way can be told from a late send;
5. the machine's policy (sminos_policy): read-only refuses every RPC
   (`read-only`); a spawn runs only in a known checkout of the project
   (`unknown-checkout`), under a permission mode no looser than the ceiling
   (`above-ceiling`; no mode asked is the ceiling, passed explicitly);
6. the args' shape (`bad-shape`): nothing reaches a command line that could
   be read as a flag;
7. for an answer or a decision, the digest (DX1's `{session, request, tool,
   input_sha256}`) against the request still pending in the session, as its
   bridge reports it (`digest-mismatch`, `not-pending`), the raise named by
   `appearance`, when the args carry one, the one pending now
   (`digest-mismatch`; the child checks it again as it decides), a scoped allow's
   rule resolved from that request's own suggestions (`not-pending` when they
   changed, `bad-shape` for one it may not take), and the decision fitting
   that request by the bridge's own rule (`bad-shape`);
8. the session's kind against §5's table (`unsupported`), and an interrupt
   that names its turn against the bridge's `interrupt.turn` control: a mod
   without it would pass the name over and abort whichever turn runs;
9. for a stop-agent or a tell, the agent: one the session's subagent tree
   holds as running, by its id, else by the name of exactly one running
   agent (`unknown-agent`; `ambiguous-agent` for a shared name), as the
   bridge's child keeps the tree from the engine's list (GET /agents) and
   the plane is fed it. The id it resolved goes to the bridge, which acts on
   that agent alone.

A refusal from 1 or 2 precedes the ledger and is not kept in it: it goes up
while its project is open on the stream (an `unknown-project` never is, and
is only said in daemon.log); so do 3's `tombstoned` and `expired`, which
leave the ledger as it is. From 4 on, an op has one answer, kept. The hub
knows an RPC by its nonce: `rpc-result` and `rpc-ack` carry the nonce, which
an op's entry keeps (`nonce`, the latest copy's), and a copy asking again for
an answered op has the answer sent again under its own nonce; a copy of an op
still held by a worker or claimed runs nothing, and the op's answer, once it
exists, goes up under the latest copy's nonce (the worker's `flight` record
carries it until the claim does).

At most once (DX6, RL4): `daemon/rpcs.json` claims the op before the RPC has
any effect and records the outcome before the result goes up; entries are
kept a day (KEPT_S), and an op's id expires an hour before that
(OP_HORIZON), so a resealed copy of an op the ledger dropped is refused, never
run again. Each keeps the RPC's `created` and the time its outcome was kept
(`done_at`) beside its claim's `at`, so one RPC's click, claim and end read
off its entry. An outcome whose write fails is held here, never sent, and
written again until it is kept. The ledger has a name of its own (Ledger),
told to the endpoint in the hello and with every `query` and `tombstone`
answer: `not-received` means the op never came only from the ledger that
would have claimed it, not from one made since. An op left claimed (the uplink stopped
between the two writes) is reconciled from the action's own trace — a
spawned seat carries the op on its record (`rpc_nonce`); a steer carries
it to the bridge, whose child keeps the mod's answer under it (DX5's kept
file, `rpcs`), since a row's text alone cannot tell this steer from the same
words sent another way, an observer's refusal reading `lane-b` there as it
does live — for as long as that trace may still appear, then answered
`failed` `interrupted`.

What became of an op is asked of the ledger (RL4's `query`, carried over
RL10): `done` or `refused` with its outcome, `in-progress`
(claimed, or held by a worker), `expired`, `not-received`, or `unavailable`
while the ledger cannot be read. An app told `not-received` tombstones the
op (`tombstone`), so a late copy is refused; claiming and tombstoning are one
transition, under one lock with `flight`, so an op held by a worker or
claimed is never tombstoned and a tombstoned one never runs. `sminos
rpc-query` prints the ledger file's view of an op, without `flight` and
without what a session said of a send since.

What an outcome's code says of the act: `unconfirmed`, that it may have run
and nobody here can say (a command or a decision its bridge took and did not
answer, a spawn whose launch went unanswered, an execution that broke past its
claim; MAWS shows it as unknown, never as a failure to try again), and
`interrupted` the same of one the daemon stopped in; `peer.*` keep `unknown`
for it. Every other code says the act did not happen. `turn-ended` is an
interrupt that named its turn (`turn`) and found another running, or none.

Execution (§5) goes through the session's bridge (DC2's DX5): steer,
interrupt, model, compact, and a slash command (`command`, the desk
control surface's DX6) as commands; an answer or a decision as the
request's decision, by the member. Spawn runs `sminos spawn`, which records
`joined` as it always does.

Resume, Retire and Stop run outside the bridge's launch fence, so they are
refused `unsupported` (below).

A compaction's outcome reaches browsers as DX4 `compact`, carrying the RPC's
nonce, from the bridge's `compact` events for the command this daemon issued
(read by the requests' readers, sminos_requests). The command's id is kept on
the RPC's ledger entry until its compaction ends, so one held for its turn's
end that runs after a restart still carries the nonce. The messages are owed
as a settlement is (sminos_owed): until their frame is written, kept in
`daemon/rpcs-owed.json` across restarts.

A desk command's outcome reaches browsers the same way, as DX4 `op` (the desk
control surface, §3): the bridge answers the command `queued` at once, and
its run's `run` events — each carrying the RPC's nonce, which the bridge's
child keeps until the run's end — become `op` messages, owed as compactions
are. The command's name and arguments are kept on the claim before it goes
(`op_name`, `op_args`, and for a reload the child that takes it,
`op_child`), and its id once the bridge answered (`op_id`), until the end;
a claim the daemon stopped between the two is reconciled from the child's
kept answer, and its id kept then. So an end the stream did not bring (it
came while the daemon was stopped, or between two of its readers) is read
from the child's kept file, where the end is kept beside the command's
answer. A `/reload-plugins` ends by returned text if its module survives,
otherwise when another child answers (`effect`); neither within
RELOAD_WAIT_S is a timeout. The first end wins, including for `sminos
command`, which carries no nonce and is tracked by its start.

One subagent stopped or told (`stop-agent`, `tell`; the desk control
surface's MW4) answers when the bridge has: TaskStop and the engine's send
answer at once, so the result is the outcome and no `op` follows; the
agent's end reaches browsers in the subagent tree. Each carries its nonce to
the bridge, whose child keeps the answer under it, so a claim the daemon
stopped between the two is reconciled from that answer, as a steer's is.

An upload (`media`, the desk control surface's MW5) is saved by this daemon
under the session's live working directory, read from its bridge, without
following a link (sminos_media), and handed to the bridge, which reads each
file into the conversation by a Read of its own; it is answered `queued` only
once the bridge holds it, and its attachments' states follow as `op`, the
upload being the op. Its root and files are kept on the claim before
anything is written, so a restart answers it from the child's kept answer.

The frames come over the endpoint's socket with no code: the endpoint
authorized the action. Its RPC carries who sent it — `member`, `device`, the operation's
`fingerprint`, its `context` and, for a spawn, its `proof` — which the
ledger entry keeps beside a `target` derived here from the checked RPC,
never read from the frame (`{kind: machine}` for a spawn, else the
session). `rpc-result` carries the `opId` beside the nonce, a loose
refusal's too; `rpc-ack {opId, nonce}` settles by the nonce, and by the
`opId` when the ledger holds no op under that nonce.

A remote action is bound to its sender and fenced to its launch (O12
M7). Its binding (`member`, `device`, `fingerprint`, `target`) and latest
nonce are its in-flight record from dispatch on, under the op lock, and the
claim or the refusal its worker keeps is built from that record; a copy of
a known or in-flight op naming another member or fingerprint is another
operation, refused `op-conflict` loose under its own nonce, revealing
nothing; `query` and `tombstone` answer the binding. An RPC on a session
carries `context {lane: 'A', session, launch}` (`bad-shape` without it, at
check 6); every bridge command and decision it makes carries that launch,
which the bridge's child refuses (`launch`) when its own differs,
immediately before the mod would act; it never runs on a path around the
bridge (`context`), and `resume`, `retire` and `stop`, outside the bridge's
fence, are `unsupported`. A spawn's `proof` reaches the new session's
record as its `ownersProof` (SMINOS_DESK_PROOF).

The record RPCs (MAWS O8 M6b, M5b) are offered behind the
hello's `record` capability: `record.access {session, access}`,
`record.shares {session, member, grade | null}` and `record.owners
{session, add: true, member}`, the signed act as `proof`, which the ledger
keeps. They carry no context (a record changes whatever launch runs the
session, as a spawn's machine does), pass checks 1-6 as every RL10 RPC
(read-only refuses them, narrowing included; `bad-shape` for an access,
grade or member that does not fit, and for a `proof` that is not this op's
whole act — MAWS's isAction, field by field and its formats, step-up
required, no session or context, for this machine's org and ref from
identity.json (none: refused), the RPC's opId, opCreated, device and name,
naming its session (or a lane B appSessionId, which sminos cannot place)
and exactly its change (record_proof): the record keeps an owners act as
that owner's proof, which every attestation of the session carries), and
run as the operator through the
CLI's own setters (record_change: sminos_visibility.set_visibility,
add_owner), since the endpoint verified the act's step-up by an owner.
`done {changed, policyRev}`; `no-session` for no readable record;
`unsupported` for a change an endpoint without `access` cannot carry. One
the daemon stopped mid-run is `interrupted`.

`send` (MAWS O9 §E) is a person's message into the session, as the bridge's `deliver` in either
turn state, keyed `{writer: SEND_WRITER, seq}` — a writer no log has, so
the delivery's mark and the log's never meet. Its text is non-blank, at
most SEND_TEXT_MAX characters, and no slash command (its first
non-whitespace character is not `/`, as the endpoint grades one), and is
never logged. Sends to one session go in the order their frames arrived:
the seq is reserved in `dispatch`, kept in `daemon/sends.json` before the
worker starts (Sends, which drops a session gone from it), and kept on the claim (`send_seq`), so a copy of the
op is answered from the ledger and never takes another; the post waits its
turn behind every lower seq of the session, one `deliver` in flight, since
the bridge drops a key at or below its mark. It answers `{entered, uuid}`
from the stream subscribed before the post, `refused-delivery` with the
bridge's reason, or, after SEND_WAIT_S without either, `{submitted: true}`;
a `duplicate` to its fresh key fails `duplicate`. A claim left by a stop is
answered from the child's kept answer, as a steer's is. A send answered
`{submitted: true}` is asked of again (`query`; `sends-entered` in the hello
says so): the child keeps the bridge's later word on its key, so the query's
outcome is `{entered, uuid}` or the refusal once there is one, and one that
had entered and no longer is in answers `unconfirmed` (send_since): it may
have been read and acted on. The ledger's own entry stays as it was
answered, and no second `rpc-result` goes up.

`send.waking` (MAWS RW10 G8) names the engine session, not a launch. It
claims before starting anything and starts with no words. The endpoint
judges the right again against the resulting launch before the ordinary
`send` hand-over. A claim lacking that second mark after a restart proves
the words never went; a marked one has a send's trace. Neither runs again.

Checks 1-6 and the ledger's lookup run on the uplink's main thread, which
alone may call sminos (its caches are module globals); the digest, the kind,
the claim, and the execution run on a worker of their own, since a bridge
command waits seconds and a spawn much longer. What a worker finishes is
queued, and the main thread posts it.
"""

import calendar
import collections
import contextlib
import hashlib
import http.client
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402
import sminos_audience as audience  # noqa: E402
import sminos_bridge as bridge  # noqa: E402
import sminos_codes as codes  # noqa: E402
import sminos_control as control  # noqa: E402
import sminos_media as media  # noqa: E402
import sminos_owed as owed  # noqa: E402
import sminos_policy as policy  # noqa: E402
import sminos_requests as requests  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402
import sminos_visibility as visibility  # noqa: E402

LEDGER_FILE = "rpcs.json"
OWED_FILE = "rpcs-owed.json"  # daemon/: the compaction and op messages not yet the hub's (sminos_owed)
FRESH_S = 60              # an RPC older (or younger) than this by the machine's clock is stale
KEPT_S = 86400            # the ledger keeps an entry a day
OP_HORIZON = KEPT_S - 3600   # an op whose opCreated is older is refused `expired`: pruning never reopens an id
LOOSE_S = 600             # a refusal kept out of the ledger waits this long for its project to open
LANE_B = bridge.LANE_B    # a MAWS lane B session's refusal: its controller is MAWS (O12 M3)
LAUNCH = bridge.LAUNCH    # a remote RPC sealed for another launch of its session (O12 M7)
UNCONFIRMED = bridge.UNCONFIRMED   # it may have run, and nobody here can say
TURN_ENDED = "turn-ended"          # an interrupt whose turn is not the one running: nothing was aborted
INTERRUPT_TURN = bridge.INTERRUPT_TURN   # the bridge's control (capabilities): its mod checks an interrupt's `turn`
ID_MAX = 128                       # a turn's id, a raise's `appearance`: characters
LEDGER_NAME = "ledger"             # the ledger file's key for its own name, which no op is (OP_ID_RE: 16 or more)
PROOF_ENV = sminos.DESK_PROOF_ENV   # a desk spawn's proof, handed to its verb (O12 M7)
STEER_TRACE_S = 30        # a claimed steer's answer is looked for this long after its claim
SPAWN_TRACE_S = 420       # a claimed spawn's seat: `claude --bg` may take 300 s, its uuid poll more
COMPACT_HELD_S = 60       # a `compact` event waits at most this long for its command's result to name it
RELOAD_WAIT_S = 60        # a `/reload-plugins` is done once its bridge answers from another child within this
OPS_ENDED_KEPT = 1000     # nonces of ops whose end went up, kept so another copy of that end is passed by
NAME_MAX = 128            # DX6 `command`: a name as $.command.list() spells it
ARGS_MAX = 4096           # and its arguments' text
PROMPT_MAX = 8192         # DX6 `btw`: a side question's text
INSTRUCTIONS_MAX = 4096   # DX6 `compact`: its instructions' text
AGENT_MAX = 128           # DX6 `stop-agent`, `tell`: an agent's id or name (a name may hold a space)
SCOPE_DESTINATIONS = ("session", "localSettings")   # DX6 `decide.scope` (§11): nothing saved, or the checkout's own
SCOPED_TYPES = ("addRules", "addDirectories")        # the suggestions a scoped allow takes (MW3)
SHA256_RE = re.compile(r"[0-9a-f]{64}")
OP_ID_RE = re.compile(r"[A-Za-z0-9_-]{16,128}")   # an opId: a file name and an alias seed (MW5's mod takes 1-128)
PEER_REF_RE = re.compile(r"[A-Za-z0-9_-]{8,128}")
PEER_RPCS = ("peer.spawn", "peer.stop")
WAKING = "send.waking"    # local endpoint only; not published to the hub’s desk
REMOTE_KEPT = ("member", "device", "peer", "fingerprint", "context", "proof")   # an RL10 RPC's fields its entry keeps
BINDING = ("member", "device", "peer", "fingerprint", "target")   # who sent an RL10 op and what it acts on (O12 M7)
CONFLICTING = ("member", "peer", "fingerprint")   # a copy differing from its op in one of these is another operation
UNFENCED = ("resume", "retire", "stop")   # run outside the bridge's launch fence: refused a remote context (O10 §G)
RELOAD = "reload-plugins"
OP_FIELDS = ("op_id", "op_name", "op_args", "op_child")   # what a claim keeps of a command until its run's end
RECONCILE_EVERY = 1.0     # how often claims left by a stop are looked at again
RECOVER_AFTER = 0.5       # s: an end its bridge kept is left to the bridge's stream this long (recover_ops)
SPAWNER_WAIT_S = 15.0
SPAWN_TIMEOUT = 600
VERB_TIMEOUT = 120
SNAPSHOT_TIMEOUT = 8      # the bridge holds its stream up to 5 s until the mod's first resync
DECISION_TIMEOUT = 15     # an async question's answer is relayed to the mod, which waits 5 s
SPAWN_TASK = "Begin with your brief."
RECORD = ("record.access", "record.shares", "record.owners")   # a session's reach and owners (MAWS O8 M6b, M5b)
RL10_RPC_NAMES = ("steer", "interrupt", "answer", "decide", "model", "compact", "spawn", "retire", "resume", "stop",
                  "command", "btw", "stop-agent", "tell", "media", "send", "dismiss") + RECORD
SEND_TEXT_MAX = 65536     # O9 §E `send`: a person's message, in characters (MAWS bounds a typed prompt at 65,536)
SEND_WAIT_S = 10          # how long a send waits for its key's `delivered` outcome before it answers `submitted`
SEND_WRITER = bridge.SEND_WRITER   # a send's delivery key, whose fate the bridge's child keeps
SENDS_FILE = "sends.json"  # daemon/: the last seq reserved per session under SEND_WRITER
SENDS_PRUNE_S = 3600      # how often, at most, a reserve drops the sends.json entries of sessions gone
SLASH_RE = re.compile(r"[\s\ufeff]*/")   # a slash command, read behind leading whitespace as the endpoint grades it
TASK_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")   # DX6 `stop`'s taskId, as the engine spells task ids
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
OP_OF = {"run": "command", "btw": "btw", "media": "media"}  # a bridge's event → the DX4 `op` it reports
EVENT_OF = {op: event for event, op in OP_OF.items()}  # an op (the RPC that issued it) → the bridge's event of it
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,199}")
WORKTREE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
CREATED_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(\.[0-9]{1,9})?Z")
SEAT_RE = re.compile(r"\[[0-9a-f]+ / ([0-9a-f-]{36})\]")
IDLE = "no turn is running"   # the mod's steer refusal (DX5): "no turn is running to steer: send it instead"
# How the mod's refusals before its call into the engine, or the engine's refusal by a hook, begin (vouched).
UNTRIED = (IDLE, "unknown op: ", "the row was refused: ", "TaskStop was refused: ")
# A verb runs on the daemon's own Python, as its derivation and its uplink do:
# the launcher would take the first python3 on the service's PATH, which the
# install did not pin (sminos_daemon.interpreter).
SMINOS_CLI = [sys.executable, os.path.join(os.path.dirname(os.path.realpath(__file__)), "sminos.py")]
SMINOS_PEER_CLI = [sys.executable, "-B", os.path.join(os.path.dirname(os.path.realpath(__file__)), "sminos_peer.py")]


def log(line):
    sminos.daemon_log("rpc: " + line)


def done(result):
    return {"state": "done", "result": result}


def failed(code, message, **fields):
    """DX6's failed outcome; `fields` are RpcError's `winner`, `by`,
    `terminalOnly`, each only when given."""
    return {"state": "failed", "error": {"code": code, "message": message,
                                         **{k: v for k, v in fields.items() if v is not None}}}


class Refused(Exception):
    """An RPC answered `failed` with one of DX6's codes."""

    def __init__(self, code, message, **fields):
        super().__init__(message)
        self.outcome = failed(code, message, **fields)


def who_won(body):
    """RpcError's `winner`, `by`, `terminalOnly` from the fields a bridge's
    refusal carries (DX5's 409s; a request's `settled`), never from its
    text."""
    s = body.get("settled") if isinstance(body.get("settled"), dict) else {}
    out = {"winner": body.get("winner", s.get("winner")), "by": body.get("by", s.get("by"))}
    out = {k: v for k, v in out.items() if isinstance(v, str) and v}
    if body.get("terminalOnly") is True:
        out["terminalOnly"] = True
    return out


def created_at(text):
    """Epoch seconds of an ISO 8601 UTC time (`…Z`), or None."""
    m = CREATED_RE.fullmatch(text) if isinstance(text, str) else None
    if not m:
        return None
    try:
        whole = calendar.timegm(tuple(int(g) for g in m.groups()[:6]) + (0, 0, 0))
    except (ValueError, OverflowError):
        return None
    return whole + float(m.group(7) or 0)


def created_of(rpc):
    """{"created": epoch s} of the RPC's own `created`, for its ledger
    entry; {} when it does not parse."""
    at = created_at(rpc.get("created"))
    return {} if at is None else {"created": at}


def stamp(epoch):
    """An epoch time as the hub writes `created` (UTC, milliseconds)."""
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".%03dZ" % int(epoch % 1 * 1000)


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def alias_for(op):
    """A spawned seat's alias: where it came from, and its op's, so a
    second launch under one op could only collide with the first."""
    return "web-" + sha256(op)[:6]


def peer_of(rpc):
    """Calling peer machine ref for a peer-machine RPC, else None."""
    peer = rpc.get("peer") if isinstance(rpc, dict) else None
    return peer if isinstance(peer, str) and PEER_REF_RE.fullmatch(peer) else None


def scope_op(op_id, peer=None):
    """Composite ledger key: `peer:<ref>:<opId>` for peer RPCs, bare `opId` for device RPCs (Spec C3)."""
    return "peer:%s:%s" % (peer, op_id) if peer else op_id


def loose_key(nonce, peer=None):
    """Disjoint key for loose refusals and sent_here: bare nonce for device RPCs (which never hold `:`),
    `peer:<ref>:<nonce>` for peer-machine RPCs."""
    return "peer:%s:%s" % (peer, nonce) if peer else nonce


def raw_op_id(key, entry=None):
    """Recover the un-prefixed wire `opId` from a ledger key and entry."""
    if isinstance(entry, dict) and isinstance(entry.get("opId"), str):
        return entry["opId"]
    if isinstance(key, str) and key.startswith("peer:"):
        parts = key.split(":", 2)
        if len(parts) == 3:
            return parts[2]
    return key


def op_of(rpc):
    """The RPC's operation id, the ledger's key (RL4 + Phase 3 composite peer scope):
    `peer:<ref>:<opId>` for peer-machine RPCs, else `opId` or `nonce`."""
    raw = rpc.get("opId") or rpc["nonce"]
    peer = peer_of(rpc)
    return scope_op(raw, peer) if (peer and rpc.get("opId")) else raw


def op_refusal(rpc):
    """Check 1's second half, the operation id (the remote layer's Decision
    Log 18): (code, message) when the RPC's `opId` cannot key the ledger, or
    None. Peer RPCs (`PEER_RPCS`) require a valid `peer` ref and `opId`."""
    name = rpc.get("rpc")
    op = rpc.get("opId")
    if name in PEER_RPCS:
        if peer_of(rpc) is None:
            return "bad-shape", "a peer RPC requires a valid calling peer ref"
        if not (isinstance(op, str) and OP_ID_RE.fullmatch(op)):
            return "bad-op-id", "peer RPC opId is 16-128 characters of A-Z, a-z, 0-9, _ and -"
    elif op is None:
        return None
    if not (isinstance(op, str) and OP_ID_RE.fullmatch(op)):
        return "bad-op-id", "opId is 16-128 characters of A-Z, a-z, 0-9, _ and -"
    born, created = created_at(rpc.get("opCreated")), created_at(rpc.get("created"))
    if born is None:
        return "bad-op-created", "an RPC with an opId carries opCreated, when the id was chosen (ISO 8601, UTC)"
    if created is not None and born - created > FRESH_S:
        return "bad-op-created", "opCreated %s is more than %d s after created %s" % (
            rpc["opCreated"], FRESH_S, rpc["created"])
    return None


def op_created_of(rpc):
    """When the RPC's op was chosen, in epoch seconds, or None: its
    `opCreated`, or, for an RPC keyed by its nonce, its `created`."""
    return created_at(rpc.get("opCreated") if rpc.get("opId") is not None else rpc.get("created"))


def target_of(rpc):
    """What a checked RPC acts on (RL10's binding, O12 M5): the machine for a
    spawn, else the session its args name."""
    if rpc["rpc"] in ("spawn", "peer.spawn"):
        return {"kind": "machine"}
    return {"kind": "session", "session": rpc["args"].get("session")}


def entry_of(rpc, at):
    """A new ledger entry's own fields: the RPC's project, name and session,
    its `created`, its claim's or refusal's `at`; for an op keyed by its
    `opId`, the nonce the endpoint knows it by and `op_created`; and who
    sent it and what it acts on (REMOTE_KEPT, `target`)."""
    e = {"project": rpc["project"], "rpc": rpc["rpc"], "session": rpc["args"].get("session"), **created_of(rpc),
         "at": at}
    if rpc.get("opId") is not None:
        e.update(nonce=rpc["nonce"], op_created=op_created_of(rpc), opId=rpc["opId"])
    if rpc["rpc"] == "peer.stop":
        args = rpc["args"]
        e.update(thread=args.get("thread"), mode=args.get("mode"), purge=args.get("purge", False))
    e.update({k: rpc[k] for k in REMOTE_KEPT if k in rpc}, target=rpc["target"])
    return e


def binding_of(record):
    """The binding an op's ledger entry or in-flight record holds (BINDING:
    who sent it and what it acts on, an RL10 op's), or {}: an op kept
    before the cutover, a tombstone's, and an entry an older daemon wrote
    hold none."""
    return {k: record[k] for k in BINDING if k in record} if record else {}


def context_refusal(rpc):
    """Why a remote RPC's context cannot fence it (RL4: an action on a
    session carries `{lane: 'A', session: args.session, launch}`), or None.
    A spawn acts on the machine and carries none; nor does a record act,
    which changes the session's record whatever launch runs it (RECORD)."""
    if rpc["rpc"] == WAKING:
        if "context" in rpc or not all(is_text(rpc.get(k)) for k in ("opId", "member", "device", "fingerprint")):
            return "a waking send names its owner and operation, not a launch"
        return None
    if rpc["rpc"] == "spawn" or rpc["rpc"] in RECORD or rpc["rpc"] in PEER_RPCS:
        return None
    c = rpc.get("context")
    if not isinstance(c, dict):
        return "an action on a session carries its context {lane, session, launch}"
    if c.get("lane") != "A":
        return "the context's lane is A: a lane B session's actions are its engine host's"
    if c.get("session") != rpc["args"].get("session"):
        return "the context names another session than the action's"
    if not (isinstance(c.get("launch"), str) and c["launch"]):
        return "the context names no launch of the session"
    return None


def ledger_view(entry, flying, op_created, now):
    """RL4's `query` answer from an op's ledger entry (None: none) and whether
    a worker holds it: `expired` past OP_HORIZON by `op_created` (else the
    entry's own), whatever the ledger holds; `in-progress` while held or
    claimed; `refused` or `done` with the outcome kept (refused: at
    admission, before any claim); else `not-received`, a tombstone's too.
    The caller answers `unavailable` while the ledger cannot be read, and
    adds the op's binding (binding_of)."""
    if op_created is None and entry is not None:
        op_created = entry.get("op_created", entry.get("created"))
    if isinstance(op_created, (int, float)) and not isinstance(op_created, bool) and now - op_created > OP_HORIZON:
        return {"state": "expired"}
    if flying or (entry is not None and not entry.get("tombstone") and "outcome" not in entry):
        return {"state": "in-progress"}
    if entry is None or entry.get("tombstone"):
        return {"state": "not-received"}
    return {"state": "refused" if entry.get("refused") else "done", "outcome": entry["outcome"]}


# ------------------------------------------------------------- the ledger


def read_whole(path):
    """(The ledger file's name, None for one an older daemon wrote or none;
    its entries, {} when there is none, with a record that is no entry as
    None.) Raises OSError or ValueError when it exists and cannot be read."""
    try:
        with open(path) as f:
            d = json.load(f)
    except FileNotFoundError:
        return None, {}
    if not isinstance(d, dict):
        raise ValueError("not an object")
    name = d.get(LEDGER_NAME)
    return (name if codes.b64url_bytes(name, codes.NONCE_BYTES) is not None else None,
            {n: e if isinstance(e, dict) else None for n, e in d.items() if n != LEDGER_NAME})


def read_ledger(path):
    """The ledger file's entries alone (read_whole)."""
    return {n: e for n, e in read_whole(path)[1].items() if e is not None}


def is_dated(e):
    """Whether an entry carries a time it can be kept or expired by."""
    at = e.get("at")
    return isinstance(at, (int, float)) and at == at   # json reads NaN


def unvouched(e):
    """A nameless ledger's entry as its first name may stand for it. The
    older daemon that wrote it kept what ran out of time as `failed`, and a
    send whose append broke as `refused-delivery`, which under a name say that
    nothing ran: `unconfirmed`, unless the outcome
    was a refusal at admission, or a peer's op, whose `unknown` that daemon
    told apart."""
    o = e.get("outcome")
    error = o.get("error") if isinstance(o, dict) else None
    if e.get("refused") or e.get("rpc") in PEER_RPCS or not isinstance(error, dict) or error.get("code") not in ("failed", "refused-delivery"):
        return e
    return {**e, "outcome": {**o, "error": {**error, "code": UNCONFIRMED}}}


class Ledger:
    """`daemon/rpcs.json`: op → {project, rpc, session, created?, at,
    nonce?, op_created?, compact_id?, outcome?, refused?, done_at?,
    acked?} | {tombstone, at, op_created?}. The op is the RPC's
    `opId`, else its nonce (op_of); `nonce` and `op_created` are an opId's
    (the nonce the hub knows its latest copy by, and when the app chose the
    id). `created` is the RPC's own (epoch s, when it parses), `at` its claim,
    `done_at` when its outcome was kept, `refused` an outcome kept at
    admission, before any claim: nothing ran. An entry without `outcome` is a
    claim, unless it is a tombstone: an op the app was told was not received,
    which never runs. Written whole at every change, under a lock (the main
    thread and the workers write); entries older than KEPT_S go at every
    write. A change whose write fails is not kept in memory either: what is
    here is what the file holds.

    A ledger that exists and cannot be read could hold claims and answered
    nonces: it is never replaced (`broken` says why), and `readable` tries it
    again, so the RPCs wait for it rather than run a nonce twice.

    Its own name (LEDGER_NAME, 16 random bytes base64url, beside the entries)
    is made and written with the file, so a file made anew, whose empty
    entries say nothing of what an earlier one held, is another ledger to the
    endpoint that asked the first. An older daemon passes it over and writes
    the file without it: a later one names what it finds, having no proof
    that nothing was lost between (`unvouched` is what it makes of the
    entries), and one that holds a record load cannot keep, other than one
    past its day, takes a new name for what it lost. `name` is None until it
    is on disk, and for a ledger that cannot be read; every write is durable, since an op the
    named ledger does not hold is told as one that never came."""

    def __init__(self, clock):
        self.clock = clock
        self.name = None
        self.minted = None   # a name made and not yet on disk: tried again, never another
        self.said = None     # the name the connected endpoint was last told (sminos_uplink)
        self.path = os.path.join(sminos.root(), "daemon", LEDGER_FILE)
        self.lock = threading.Lock()
        self.broken = None
        self.entries = {}
        self.load()

    def load(self):
        try:
            name, d = read_whole(self.path)
        except (OSError, ValueError) as e:
            if self.broken is None:
                log("the ledger %s cannot be read (%s): no RPC runs until it can" % (self.path, e))
            self.broken = str(e) or type(e).__name__
            return
        if self.broken is not None:
            log("the ledger %s can be read again" % self.path)
        self.broken = None
        self.entries = {n: e for n, e in d.items() if e is not None and is_dated(e)}
        if len(self.entries) < len(d):
            log("the ledger %s held %d records that cannot be read: what is left takes a new name" % (
                self.path, len(d) - len(self.entries)))
        self.name = name if len(self.entries) == len(d) else None
        if name is None:
            self.entries = {n: unvouched(e) for n, e in self.entries.items()}
        self.christen()

    def christen(self):
        """The ledger named on disk if it has no name yet. The caller holds
        the lock (or is __init__)."""
        if self.name is None:
            unsaid = self.minted is None
            try:
                self.save()
            except OSError as e:
                if unsaid:
                    log("the ledger %s cannot be written (%s): it has no name to tell until it can" % (self.path, e))

    def readable(self):
        """Whether the ledger is known: a broken one is read again first, and
        one without a name given it."""
        with self.lock:
            if self.broken is not None:
                self.load()
            else:
                self.christen()
            return self.broken is None

    def save(self):
        """Raises OSError when the ledger could not be written, or must not
        be: a ledger that could not be read is never replaced."""
        if self.broken is not None:
            raise OSError("the ledger %s cannot be read (%s): it is not replaced" % (self.path, self.broken))
        cutoff = self.clock() - KEPT_S
        before = self.entries
        self.entries = {n: e for n, e in before.items()
                        if is_dated(e) and e["at"] >= cutoff}
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        name = self.name or self.minted
        if name is None:
            name = self.minted = codes.b64url(os.urandom(codes.NONCE_BYTES))
        sminos.write_json(self.path, {LEDGER_NAME: name, **self.entries}, durable=True)
        self.name = name
        for op in before.keys() - self.entries.keys():
            if before[op].get("rpc") in PEER_RPCS:
                with contextlib.suppress(OSError):
                    os.unlink(sminos.sibling_module("sminos_peer").phase_path(op))

    def get(self, op):
        with self.lock:
            e = self.entries.get(op)
            return dict(e) if e is not None else None

    def put(self, op, entry):
        """Raises OSError when the entry could not be written."""
        with self.lock:
            self.change(op, entry)

    def claim(self, op, entry):
        """The op claimed before anything runs: True once written; False,
        writing nothing, when the ledger holds it already (a tombstone, a
        claim, an outcome). Raises OSError when it could not be written."""
        with self.lock:
            if op in self.entries:
                return False
            self.change(op, entry)
            return True

    def change(self, op, entry):
        """The op's entry replaced and written, or, when the write fails,
        left as it was (OSError raised). The caller holds the lock."""
        before = self.entries.get(op)
        self.entries[op] = entry
        try:
            self.save()
        except OSError:
            if before is None:
                self.entries.pop(op, None)
            else:
                self.entries[op] = before
            raise

    def answer(self, op, outcome):
        """The outcome kept. Raises OSError when it could not be written:
        the claim stays as it was, so nothing can send the outcome, which the
        caller holds to write again (a restart reconciles the claim)."""
        with self.lock:
            e = self.entries.get(op)
            now = self.clock()
            self.change(op, {**(e if e is not None else {"at": now}), "outcome": outcome, "done_at": now,
                                "acked": False})

    def acked(self, op, value=True, nonce=None):
        """The op's result taken by the hub (or, `value` False, owed again);
        with `nonce`, owed under that copy's nonce (an opId's entry keeps the
        latest): a claim's too, whose outcome goes up under it once it
        exists (ticket 11a)."""
        with self.lock:
            e = self.entries.get(op)
            if e is None:
                return
            renamed = nonce is not None and "nonce" in e and e["nonce"] != nonce
            answered = "outcome" in e
            if not renamed and (not answered or e.get("acked") is value):
                return
            if answered:
                e["acked"] = value
            if renamed:
                e["nonce"] = nonce
            try:
                self.save()
            except OSError as err:
                log("the ledger could not be written (%s): %s is sent again after the next connect" % (err, op))

    def op_of_nonce(self, nonce):
        """The op whose result the hub knows by `nonce`, or None."""
        with self.lock:
            return next((op for op, e in self.entries.items() if not e.get("peer") and e.get("nonce", op) == nonce), None)

    def items(self):
        with self.lock:
            return [(n, dict(e)) for n, e in self.entries.items()]


class Sends:
    """The delivery keys of `send` (O9 §E): `{writer: SEND_WRITER, seq}`, one
    seq a send, per session, in the order the sends' frames arrived. The
    bridge drops a key at or below the last it took under that writer (its
    mark, which its child keeps on disk across the session's launches), so
    the seqs only grow, and each is posted only once every lower seq
    reserved for its session has finished.

    `daemon/sends.json`, `{version: 2, floor, seq: {session: last seq
    reserved}}` (0600, replaced whole), is written before a seq is handed
    out, so a
    restart goes on past every seq handed out before it, never reusing one,
    and a seq reserved but never posted is a gap the mark passes over. A
    seq is also above the mark the session's bridge kept, so a file lost
    with the daemon's state does not put a send below it. A file that
    exists and cannot be read is never replaced: every send is refused
    until it can be.

    An entry goes once its session is gone: not running, no bridge socket,
    none of its seqs in flight. A reserve drops such entries, at most once
    every SENDS_PRUNE_S, in the write it makes anyway, so the file stays the
    size of the sessions that matter. What it held is kept as `floor`, the
    highest seq ever dropped, and a session with no entry starts above it:
    the bridge's mark alone is no floor, since the daemon sweeps a kept
    file a day idle and a child's failed save leaves it behind the mod's.
    Version 1's file (no floor, nothing dropped) is read as floor 0; a
    daemon from before the floor refuses version 2's rather than reuse a
    key below it."""

    def __init__(self, clock=time.time):
        self.path = os.path.join(sminos.root(), "daemon", SENDS_FILE)
        self.cv = threading.Condition()
        self.clock = clock
        self.last = None     # {session: seq} as the file holds it; None until it is read
        self.floor = 0       # the highest seq a dropped entry held: a session with no entry starts above it
        self.waiting = {}    # session → the seqs reserved whose worker has not finished
        self.pruned = None   # when a reserve last pruned (clock), None before the first

    def read(self):
        """The file's (seqs, floor). Raises OSError or ValueError when it
        exists and cannot be read as version 2's or 1's."""
        try:
            with open(self.path) as f:
                d = json.load(f)
        except FileNotFoundError:
            return {}, 0
        if not (isinstance(d, dict) and isinstance(d.get("seq"), dict)
                and (d.get("version") == 1 or (d.get("version") == 2 and type(d.get("floor")) is int))):
            raise ValueError("not version 2's {version, floor, seq} nor version 1's {version, seq}")
        return {str(sid): n for sid, n in d["seq"].items() if type(n) is int}, d.get("floor", 0)

    def reserve(self, sid):
        """The session's next seq, kept on disk and queued before it is
        returned. Raises OSError or ValueError when it cannot be kept."""
        with self.cv:
            if self.last is None:
                self.last, self.floor = self.read()
            mark = bridge.load_kept(sid)["delivered"].get(SEND_WRITER, 0)
            seq = max(self.last.get(sid, self.floor), mark) + 1
            kept = self.pruned_of(self.last, sid)
            floor = max([self.floor] + [n for s, n in self.last.items() if s not in kept])
            last = {**kept, sid: seq}
            os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
            sminos.write_json(self.path, {"version": 2, "floor": floor, "seq": last})
            self.last, self.floor = last, floor
            self.waiting.setdefault(sid, set()).add(seq)
            return seq

    def pruned_of(self, last, sid):
        """`last` without the sessions gone (Sends), when an interval has
        passed since the last prune; `sid`, reserved now, stays. Under the
        lock, on the uplink's main thread (it calls sminos)."""
        t = self.clock()
        if self.pruned is not None and t - self.pruned < SENDS_PRUNE_S:
            return last
        self.pruned = t
        return {s: n for s, n in last.items()
                if s == sid or s in self.waiting or os.path.exists(bridge.endpoint(s))
                or sminos.session_running(s) is not None}

    @contextlib.contextmanager
    def turn(self, sid, seq):
        """Held while the send of `seq` posts: entered once every lower seq
        reserved for the session has finished, left by finishing it."""
        with self.cv:
            while min(self.waiting.get(sid) or {seq}) < seq:
                self.cv.wait()
        try:
            yield
        finally:
            self.release(sid, seq)

    def release(self, sid, seq):
        """The send of `seq` finished, or never to post: the next may go.
        Once more for the same seq changes nothing."""
        with self.cv:
            left = self.waiting.get(sid)
            if left is not None:
                left.discard(seq)
                if not left:
                    del self.waiting[sid]
            self.cv.notify_all()


# ------------------------------------------------------------- the RPCs


class Rpcs:
    """The RPCs this machine was sent, and their results owed to the hub.
    Kept across streams by the uplink; `wake` is the current stream's."""

    def __init__(self, machine, wake=lambda: None, clock=time.time, ledger=None):
        self.machine = machine
        self.wake = wake
        self.clock = clock
        self.ledger = ledger if ledger is not None else Ledger(clock)
        self.sends = Sends(clock)  # each session's send seqs: reserved on receipt, posted in their order
        self.loose = {}           # (peer, nonce) → (project id, outcome, at, opId, peer): refusals the ledger does not keep
        self.flight = {}          # op → {nonce}: ops a worker holds, each with the latest nonce a copy of it came
        #                           with, which its claim or refusal is kept under (ticket 11a)
        self.op_lock = threading.Lock()   # `flight` and the ledger's admission, claim and tombstone, as one transition
        self.finished = queue.Queue()  # what workers finished, for the main thread
        self.sent_here = set()    # (peer, nonce) results sent on this stream
        self.compact_ids = {}     # a bridge's compact command id → (project id, session, nonce, at)
        self.compact_held = []    # [(project id, session, event, at)]: events whose command is not named yet
        self.compact_flight = {}  # op → session: compact RPCs whose command's id is not known yet
        self.model_locks = {}     # session → the lock its model and effort are read and changed under
        self.locks_lock = threading.Lock()
        self.op_ids = {}          # a bridge's command id → the op this daemon issued ({project, session, nonce, at,
        #                           name, args, child}), until its end
        self.ops_ended = collections.OrderedDict()   # (session, id) → None: ended ops, including CLI runs without a nonce
        self.flying = {}          # id(frame) → frame: compact and op messages on the lane, not yet written
        self.kept = owed.Kept(OWED_FILE, log)
        self.messages = [f for f in self.kept.load() if is_owed(f)]   # DX4 compact and op messages owed, as frames
        self.unwritten = {}       # op → its outcome, whose ledger write failed: never sent until it is kept
        self.next_reconcile = 0.0
        self.restore_compacts()
        self.restore_ops()
        self.reconcile()

    def rename(self, machine):
        """The machine renamed (RL10's welcome), this controller kept: its
        workers, `flight` and the ledger stay one owner's, so an op held
        across the rename runs once. RPCs are checked against the new name,
        and the messages owed go under it."""
        if machine == self.machine:
            return
        self.machine = machine
        for f in self.messages:
            f["message"]["machine"] = machine
        self.kept.save(self.messages)

    # ---------------------------------------------------- frames down

    def receive(self, rpc, here, received=None):
        """An `rpc` frame's RPC, on the main thread: checks 1-6, then a
        worker for the rest. `here` is what the uplink knows of this machine
        (project, has_session, record, checkouts); `received`, when the
        stream's reader took the frame (epoch s; now when not given)."""
        if not isinstance(rpc, dict):
            log("an rpc frame without an RPC: passed by")
            return
        pid, name = rpc.get("project"), rpc.get("rpc")
        if name == "peer.spawn" and "project" not in rpc:
            pid = ""
            rpc = {**rpc, "project": pid}
        if not isinstance(pid, str):
            if name == "peer.stop":
                return self.refuse_loose({**rpc, "project": ""}, "bad-shape", "peer.stop requires a project")
            return self.refuse_loose(rpc, "bad-shape", "the RPC names no project")
        why = op_refusal(rpc)
        if why is not None:
            return self.refuse_loose(rpc, *why)
        op = op_of(rpc)
        # A copy from here on: what the checks normalize is not the RPC as it came.
        args = dict(rpc["args"]) if isinstance(rpc.get("args"), dict) else {}
        rpc = {**rpc, "args": args}
        if name not in RL10_RPC_NAMES and name not in PEER_RPCS and name != WAKING:
            return self.refuse_loose(rpc, "unsupported", "no RPC %r on this machine" % (name,))
        if rpc.get("machine") != self.machine:
            return self.refuse_loose(rpc, "wrong-machine", "this is %s, not %s" % (self.machine, rpc.get("machine")))
        if name in PEER_RPCS:
            project = None
        else:
            project = here.project(pid)
            if project is None:
                return self.refuse_loose(rpc, "unknown-project",
                                         "%s is no hub project of this machine in its org" % pid)
            sid = args.get("session")
            if name != "spawn" and not (isinstance(sid, str) and sminos.UUID_RE.fullmatch(sid)
                                        and here.has_session(project, sid)):
                return self.refuse_loose(rpc, "no-session", "no session %s of %s on this machine" % (sid, project.name))
        rpc["target"] = target_of(rpc)   # derived from the RPC as checked, whatever the frame said
        with self.op_lock:   # nothing tombstones the op between the ledger's look and `flight`
            self.dispatch(rpc, op, project, args, here, received)

    def dispatch(self, rpc, op, project, args, here, received):
        """Checks 3-6, under the op lock, then the op's worker for the rest."""
        nonce, name, sid = rpc["nonce"], rpc["rpc"], args.get("session")
        if not self.ledger.readable():
            return self.refuse_loose(rpc, "failed", "this machine's RPC ledger cannot be read (%s): no RPC runs "
                                     "until it can, so none runs twice" % self.ledger.broken)
        known = self.ledger.get(op)
        if known is not None and known.get("tombstone"):
            return self.refuse_loose(rpc, "tombstoned", "%s was answered not-received and given up: it never runs" % op)
        if known is not None or op in self.flight:
            # Forwarded again (the hub lost it) or resealed: it never runs
            # again, and its one result goes up under this copy's nonce, the
            # one the hub waits for — at once when the ledger holds it, else
            # once it exists (in flight, or a claim being reconciled). A
            # copy is the op's only when it binds as the op does: one from
            # another member, or of another operation, is refused
            # `op-conflict`, under its own nonce, and changes nothing.
            stored = self.flight.get(op) or known
            if any(k in stored and rpc.get(k) != stored[k] for k in CONFLICTING):
                return self.refuse_loose(rpc, "op-conflict", "%s is another operation's id: this copy is not "
                                         "that operation, or not its sender's" % op)
            if op in self.flight:
                self.flight[op]["nonce"] = nonce   # what the worker's claim, or its refusal, is kept under
            if known is not None:
                self.sent_here.discard(loose_key(known.get("nonce", op), peer_of(rpc)))
                self.sent_here.discard(loose_key(nonce, peer_of(rpc)))
                self.ledger.acked(op, False, nonce)
            return
        born = op_created_of(rpc)
        if born is not None and self.clock() - born > OP_HORIZON:
            return self.refuse_loose(rpc, "expired", "%s was created %s, more than %d s ago: the ledger may no longer "
                                     "hold it, so it never runs" % (op, stamp(born), OP_HORIZON))
        try:
            self.admit(rpc, project, args, here, self.clock() if received is None else received)
        except Refused as r:
            self.keep(rpc, r.outcome)
            return
        record = here.record(sid) if sid and name not in PEER_RPCS else None
        facts = {"running": record is not None, "checkout": args.get("checkout")}
        # The in-flight record (O12 M7): the latest nonce and the binding,
        # held from here on, so a copy arriving while the worker is still
        # inside `plan` is checked against it, and the claim or the refusal
        # the worker keeps is built from it.
        if name == WAKING:
            facts["can_send"] = here.can_send
        if name in ("send", WAKING):
            # Its place among the session's sends, in the order the frames
            # arrived, kept on disk before any worker runs (O9 §E).
            try:
                facts["seq"] = self.sends.reserve(sid)
            except (OSError, ValueError) as e:
                self.keep(rpc, failed("failed", "this machine's sends (%s) cannot be kept (%s): no send runs until "
                                                "they can, so no delivery key is used twice"
                                      % (self.sends.path, str(e) or type(e).__name__)))
                return
        self.flight[op] = {"nonce": nonce, **binding_of(rpc)}
        if name == "compact":
            self.compact_flight[op] = sid
        try:
            threading.Thread(target=self.run, args=(rpc, facts), name="rpc-" + name, daemon=True).start()
        except RuntimeError:
            # No worker: its seq leaves the session's queue, or the sends behind it would wait for it.
            self.flight.pop(op, None)
            self.compact_flight.pop(op, None)
            if "seq" in facts:
                self.sends.release(sid, facts["seq"])
            raise

    def admit(self, rpc, project, args, here, received):
        """Checks 4-6: freshness, the policy, the args' shape. Refused, or
        nothing; a spawn's `permission_mode` is set to what it runs under."""
        at, now = created_at(rpc.get("created")), self.clock()
        if at is None or abs(now - at) > FRESH_S:
            raise Refused("stale", "created %s, received %s, %s old when checked: more than %d s from this "
                          "machine's clock" % (rpc.get("created"), stamp(received),
                                               "%.3f s" % (now - at) if at is not None else "of no known age",
                                               FRESH_S))
        p = policy.load()
        if p.get("invalid") and rpc["rpc"] == "peer.spawn":
            raise Refused("above-ceiling", "cannot determine the peer permission ceiling from the policy")
        if p["read_only"]:
            raise Refused("read-only", "this machine is read-only: it runs no RPC")
        name = rpc["rpc"]
        if name in PEER_RPCS:
            if not p.get("allow_peer_rpc", True):
                raise Refused("peer-rpc-disabled", "peer-machine RPCs are disabled by policy on this machine")
            admit_peer(name, args, rpc["project"], p)
            return
        if name == "spawn":
            admit_spawn(args, p["ceiling"], here.checkouts(project))
        shape(name, args, rpc.get("member"))
        if name in RECORD:
            record_proof(rpc)
        why = context_refusal(rpc)
        if why is not None:
            raise Refused("bad-shape", "%s: %s" % (name, why))
        if name == "command" and args["name"] == "cd":
            # Resolve no relative path against the daemon's cwd (nor a stale
            # joined cwd): only a literal absolute checkout is unambiguous.
            target = (args.get("args") or "").strip()  # shape admits absent/null optional args
            reason = "cd needs the absolute path of a known checkout of this project"
            if not os.path.isabs(target) or sminos.read_refused(target):   # no checkout here vouches for it
                raise Refused("unknown-checkout", reason)
            try:
                target = os.path.realpath(target)
                known = {os.path.realpath(c["path"]) for c in here.checkouts(project)}
            except (ValueError, UnicodeError, OSError) as error:
                raise Refused("unknown-checkout", reason) from error
            if target not in known:
                raise Refused("unknown-checkout", reason)
            args["args"] = target

    def refuse_loose(self, rpc, code, message):
        """A refusal before the ledger: up while its project is open (or immediately
        for a peer RPC), else said only here."""
        nonce, pid, op, peer = rpc.get("nonce"), rpc.get("project"), rpc.get("opId"), peer_of(rpc)
        log("%s %s refused %s: %s" % (rpc.get("rpc"), nonce, code, message))
        nonce_ok = codes.b64url_bytes(nonce, codes.NONCE_BYTES) is not None or (
            peer is not None and isinstance(nonce, str) and bool(OP_ID_RE.fullmatch(nonce)))
        if not nonce_ok or not isinstance(pid, str):
            return
        self.loose[loose_key(nonce, peer)] = (pid, failed(code, message), self.clock(), op if isinstance(op, str) else None, peer)

    def keep(self, rpc, outcome):
        """A refusal at admission, from freshness on: the op's one answer,
        `refused` (from a worker too, before its claim: what it cannot keep
        reaches `loose` through the main thread), under the latest nonce a
        copy of it came with. The caller holds the op lock."""
        rpc = self.latest(rpc)
        now = self.clock()
        e = {**entry_of(rpc, now), "outcome": outcome, "refused": True, "done_at": now, "acked": False}
        try:
            self.ledger.put(op_of(rpc), e)
        except OSError as err:
            log("the ledger could not be written (%s): %s answered without it" % (err, rpc["nonce"]))
            self.finished.put(("loose", (rpc["nonce"], rpc["project"], outcome, rpc.get("opId"), peer_of(rpc))))
        if outcome["state"] == "failed":
            log("%s %s refused %s: %s" % (rpc["rpc"], rpc["nonce"], outcome["error"]["code"],
                                          outcome["error"]["message"]))

    def latest(self, rpc):
        """The RPC as its in-flight record holds it while a worker does: the
        latest nonce a copy of its op came with (ticket 11a), and its binding
        (O12 M7). The caller holds the op lock."""
        held = self.flight.get(op_of(rpc))
        return {**rpc, **held} if held is not None else rpc

    def ack(self, frame):
        """Only a matching peer, operation and current nonce may take a peer result."""
        nonce, peer, raw = frame.get("nonce"), peer_of(frame), frame.get("opId")
        if not isinstance(nonce, str) or ("peer" in frame and not peer):
            return
        key = loose_key(nonce, peer)
        if key in self.loose:
            if not peer or self.loose[key][3] == raw:
                del self.loose[key]
            return
        if peer:
            if not isinstance(raw, str) or not OP_ID_RE.fullmatch(raw):
                return
            op = scope_op(raw, peer)
            entry = self.ledger.get(op)
            if not entry or entry.get("nonce") != nonce or peer_of(entry) != peer:
                return
        else:
            op = self.ledger.op_of_nonce(nonce)
            if op is None and isinstance(raw, str) and OP_ID_RE.fullmatch(raw):
                op = raw if self.ledger.get(raw) else None
        if op is not None:
            self.ledger.acked(op)

    # ---------------------------------------------------- RL4's query and tombstone

    def query(self, op, op_created=None, peer=None):
        """What became of an op (RL4's `query`; `peer` scopes to `peer:<ref>:<opId>`):
        of a send its session took, the session's last word on it (send_since)."""
        key = scope_op(op, peer)
        with self.op_lock:
            if not self.ledger.readable():
                return {"state": "unavailable"}
            e = self.ledger.get(key)
            view = {**ledger_view(e, key in self.flight, op_created, self.clock()), **self.bound(key, e)}
        return send_since(key, e, view)

    def bound(self, op, entry):
        """The op's binding (O12 M7), which `query` and `tombstone` answer so
        the endpoint can authorize the asker against it: its entry's, else
        its in-flight record's before the claim; {} when neither holds one.
        The caller holds the op lock."""
        return binding_of(entry) or binding_of(self.flight.get(op))

    def named(self, answer):
        """A device's `query` or `tombstone` answer with the ledger it was read
        from or written in: none for one that could not be. A name, once
        known, is the ledger's for this process's life, so it is still the
        answer's."""
        name = self.ledger.name
        return answer if name is None or answer.get("state") == "unavailable" else {**answer, "ledger": name}

    def tombstone(self, op, op_created=None, peer=None):
        """RL4's `not-received` tombstone (`peer` scopes to `peer:<ref>:<opId>`)."""
        key = scope_op(op, peer)
        success = {"ok": True, "state": "tombstoned"} if peer else {"ok": True}
        with self.op_lock:
            if not self.ledger.readable():
                return {"ok": False, "state": "unavailable"}
            e = self.ledger.get(key)
            view = ledger_view(e, key in self.flight, op_created, self.clock())
            if view["state"] != "not-received":
                out = {"ok": False, "state": view["state"], **self.bound(key, e)}
                if peer and "outcome" in view:
                    out["outcome"] = view["outcome"]
                return out
            if e is not None:
                return success
            stone = {"tombstone": True, "at": self.clock(),
                     **({"op_created": op_created} if op_created is not None else {}),
                     **({"peer": peer, "opId": op} if peer else {})}
            try:
                self.ledger.claim(key, stone)
            except OSError as err:
                log("%s could not be tombstoned (%s)" % (key, err))
                return {"ok": False, "state": "unavailable"}
        log("%s tombstoned: a copy that arrives later is refused" % key)
        return success

    # ---------------------------------------------------- a worker

    def run(self, rpc, facts):
        """Checks 7-8, the claim, the execution, the outcome kept: off the
        main thread, calling nothing of sminos's cached state."""
        op = op_of(rpc)
        try:
            try:
                act = self.plan(rpc, facts)
            except Refused as r:
                refused = r.outcome
            except Exception as e:  # noqa: BLE001 — a check that broke is a refusal, said: nothing ran
                refused = failed("failed", "%s: %s (nothing ran)" % (type(e).__name__, e))
            else:
                refused = None
            if refused is not None:
                with self.op_lock:
                    self.keep(rpc, refused)
                return
            try:
                with self.op_lock:   # under the nonce a reseal left in flight; a later one finds the claim
                    current = self.latest(rpc)
                    entry = entry_of(current, self.clock())
                    if "seq" in facts:
                        entry["send_seq"] = facts["seq"]   # its delivery key, chosen before the claim
                    claimed = self.ledger.claim(op, entry)
            except OSError as e:
                self.finished.put(("loose", (current["nonce"], rpc["project"],
                                             failed("failed", "the ledger could not be written: %s" % e),
                                             rpc.get("opId"), peer_of(rpc))))
                return
            if not claimed:   # the ledger's answer for the op stands; nothing here may change it
                log("%s %s: the ledger holds it already, so it does not run" % (rpc["rpc"], op))
                return
            try:
                outcome = act()
            except Refused as r:
                outcome = r.outcome
            except Exception as e:  # noqa: BLE001 — an execution that broke, which may have begun
                outcome = failed("unknown" if rpc["rpc"] in PEER_RPCS else UNCONFIRMED,
                                 "%s: %s (it may have run)" % (type(e).__name__, e))
            self.record(op, outcome)
            if outcome["state"] == "failed":
                log("%s %s failed %s: %s" % (rpc["rpc"], op, outcome["error"]["code"], outcome["error"]["message"]))
        finally:
            if "seq" in facts:
                self.sends.release(rpc["args"]["session"], facts["seq"])
            self.finished.put(("done", op))
            self.wake()

    def record(self, op, outcome):
        """A worker's outcome, kept in the ledger before anything may send
        it. One whose write fails is handed to the main thread, which writes
        it again until it is kept (reconcile); until then it is sent nowhere."""
        try:
            self.ledger.answer(op, outcome)
        except OSError as err:
            log("the outcome of %s could not be kept in %s (%s): it is sent once it is kept"
                % (op, self.ledger.path, err))
            self.finished.put(("unwritten", (op, outcome)))

    def plan(self, rpc, facts):
        """The action an RPC runs once claimed, or Refused (checks 7-8). A
        remote RPC (RL10, O12 M7) is fenced to the launch its context names:
        every bridge command and decision carries that launch, which the
        bridge's child checks immediately before the mod acts; nothing it
        asks runs on a path around the bridge (`context`), and what runs
        outside the bridge's fence (UNFENCED) is not offered (`unsupported`)."""
        name, args, op = rpc["rpc"], rpc["args"], op_of(rpc)
        if name == "spawn":
            if "proof" not in rpc:
                log("spawn %s carries no proof: the session's ownersProof is []" % op)
            return lambda: spawn(args, op, facts["checkout"], rpc["member"], rpc.get("proof"))
        if name == "peer.spawn":
            payload = {"op": op, "project": rpc["project"], "args": args}
            # This is the worker, not the uplink pump. Isolate the log reader too:
            # the pump owns the process-wide member and project caches.
            run_peer_exec("--check-spawn", dict(payload, wait=SPAWNER_WAIT_S), SPAWNER_WAIT_S + 5)
            return lambda: self.exec_peer_spawn(op, args, rpc["project"])
        if name == "peer.stop":
            return lambda: self.exec_peer_stop(op, args, rpc["project"])
        sid = args["session"]
        if name in RECORD:
            return lambda: record_change(name, sid, args, rpc.get("proof"))
        if name == WAKING:
            return lambda: self.send_waking(rpc, facts)
        launch = rpc["context"]["launch"]
        if name in UNFENCED:
            raise Refused("unsupported", "%s is not offered to a remote caller: it runs outside the bridge's launch "
                                         "fence" % name)
        path = bridge.endpoint(sid)
        status = bridge.probe(path)
        if not (status is not None and status.get("session") == sid):
            # Its supervisor's reply or the inbox would run it unfenced.
            raise Refused("context", "the session has no bridge to fence it: nothing here can hold it to the launch "
                                     "it was sealed for")
        if name == "answer":
            decision = {"behavior": "allow", "updatedInput": {"answers": args["answers"]}, "by": rpc["member"]}
        elif name == "dismiss":
            controls = (status.get("capabilities") or {}).get("controls") or {}
            if (controls.get("decide.dismiss") or {}).get("available") is not True:
                raise Refused("unsupported", "the session's bridge cannot dismiss a question")
            decision = {"behavior": "dismiss", "by": rpc["member"]}
        elif name == "decide":
            decision = {"behavior": args["decision"], "by": rpc["member"]}
            if "message" in args:
                decision["message"] = args["message"]
        if name in ("answer", "decide", "dismiss"):
            check_digest(path, sid, args["digest"], decision, args.get("scope") if name == "decide" else None,
                         args.get("appearance"))
            if "appearance" in args:
                decision["appearance"] = args["appearance"]
        if not facts["running"]:
            raise Refused("unsupported", "the session is not running: only Resume brings it back")
        if name == "send":
            return lambda: send(path, sid, args["text"], op, facts["seq"], launch,
                                self.sends.turn(sid, facts["seq"]))
        if name == "steer":
            return lambda: steer(path, args["text"], op, launch)
        if name == "interrupt":
            controls = (status.get("capabilities") or {}).get("controls") or {}
            if "turn" in args and (controls.get(INTERRUPT_TURN) or {}).get("available") is not True:
                raise Refused("unsupported", "the session's bridge does not hold an interrupt to its turn: this one "
                                             "would stop whichever runs")
            return lambda: interrupt(path, launch, args.get("turn"))
        if name == "model":
            return lambda: model(path, sid, args, self.lock_of(self.model_locks, sid), launch)
        if name == "compact":
            return lambda: self.compact(path, rpc, sid, launch)
        if name == "command":
            return lambda: self.desk_command(path, rpc, sid, status, launch)
        if name == "btw":
            return lambda: self.side_question(path, rpc, sid, launch)
        if name == "media":
            return lambda: self.media(path, rpc, sid, launch)
        if name in ("answer", "decide", "dismiss"):
            return lambda: decide(path, args["digest"]["request"], {**decision, **fence(launch)})
        if name in ("stop-agent", "tell"):
            agent = resolve_agent(path, args["agentId"])
            if name == "stop-agent":
                return lambda: stop_agent(path, args["agentId"], agent, op, launch)
            return lambda: tell(path, args["agentId"], agent, args["text"], op, launch)
        raise Refused("unsupported", "%s is not run on this machine" % name)

    def note(self, op, fields):
        """The action's own evidence added to its claim before the effect it
        names (a command's id, a compaction's), so a restart can tell its
        trace from anything else. Raises OSError when it could not
        be kept."""
        with self.ledger.lock:
            e = self.ledger.entries.get(op)
            if e is None or "outcome" in e:
                return
            self.ledger.change(op, {**e, **fields})

    def send_waking(self, rpc, facts):
        """After the claim, in this session's send order. Nothing but the
        last bridge command gets the words; no log or retry queue does."""
        op, args, seq = op_of(rpc), rpc["args"], facts["seq"]
        sid = args["session"]
        with contextlib.ExitStack() as turn:
            turn.enter_context(self.sends.turn(sid, seq))
            answer = start_terminal(rpc["project"], sid, args.get("resume", False))
            if answer.get("step") == "undelivered":
                return done(answer)
            launch = answer["launch"]
            if not facts["can_send"](rpc, launch):
                raise Refused("grade", "not allowed to send")
            try:
                self.note(op, {"posting": launch})
            except OSError:
                return done({"step": "undelivered", "why": "busy"})
            # send releases the turn after posting, before it waits for entry.
            return send(bridge.endpoint(sid), sid, args["text"], op, seq, launch, turn.pop_all())

    def exec_peer_spawn(self, op, args, project):
        return run_peer_exec("--exec-spawn", {"op": op, "project": project, "args": args}, SPAWN_TIMEOUT)

    def exec_peer_stop(self, op, args, project):
        return run_peer_exec("--exec-stop", {"op": op, "project": project, "args": args}, VERB_TIMEOUT)

    def lock_of(self, locks, sid):
        """The session's lock in `locks` (one RPC kind's)."""
        with self.locks_lock:
            return locks.setdefault(sid, threading.Lock())

    def compact(self, path, rpc, sid, launch=None):
        instructions = rpc["args"].get("instructions")
        result, cid = command(path, {"op": "compact", **({"instructions": instructions} if instructions else {}),
                                     **fence(launch)})
        if not result["ok"]:
            raise Refused("failed", refusal(result))
        if cid:
            # Kept on the claim as well: a compaction held for its turn's end
            # may run after a restart, and still carries this nonce.
            try:
                self.note(op_of(rpc), {"compact_id": cid})
            except OSError as e:
                log("compact %s: its command %s could not be kept in the ledger (%s): a restart before it "
                    "ends relays it unnamed" % (op_of(rpc), cid, e))
            self.finished.put(("compact", (cid, rpc["project"], sid, op_of(rpc))))
        r = result.get("result") or {}
        return done({"at": "turn-end" if r.get("queued") else "now"})

    def desk_command(self, path, rpc, sid, status, launch=None):
        """A slash command run in the session by its bridge (DX5 `command`),
        which routes it and answers at once; its run's outcome follows on the
        stream (`ops`). The bridge's refusal is the RPC's failure, its code
        the message's first word. Its id is kept on the claim until its end;
        a `/reload-plugins` also keeps the child that answered before it, by
        whose replacement it is done (`effects`)."""
        args, op = rpc["args"], op_of(rpc)
        name, text = args["name"], args.get("args") or ""
        child = None
        if name == RELOAD:
            try:
                child = [os.stat(path).st_ino, status.get("pid")]
            except OSError:
                pass
        try:
            # Before it goes: a restart that finds the claim answered by the
            # child knows what ran, and which child a reload replaces.
            self.note(op, {"op_name": name, "op_args": text, **({"op_child": child} if child else {})})
        except OSError as e:
            log("command %s: what it runs could not be kept in the ledger (%s)" % (op, e))
        out, cid = command(path, {"op": "command", "name": name, "args": text, "rpc": op, "from": "desk",
                                  **fence(launch)})
        outcome = commanded(out)
        if outcome["state"] != "done":
            self.forget(op, ("op_name", "op_args", "op_child"), "command")   # nothing ran: nothing follows
            return outcome
        oid = outcome["result"]["id"] or cid
        try:
            self.note(op, {"op_id": oid})
        except OSError as e:
            log("command %s: its id %s could not be kept in the ledger (%s): an end a restart misses is not "
                "sent" % (op, oid, e))
        self.finished.put(("op", (oid, rpc["project"], sid, op, name, text, child, "command")))
        return done({**outcome["result"], "id": oid})

    def side_question(self, path, rpc, sid, launch=None):
        """A side question asked of the session's bridge (DX5 `btw`), which
        answers `started` at once; its answer follows on the stream (`ops`),
        as a desk command's run does. The bridge's refusal is the RPC's
        failure, its code the message's first word. Its id is kept on the
        claim until its end."""
        op = op_of(rpc)
        out, cid = command(path, {"op": "btw", "prompt": rpc["args"]["prompt"], "rpc": op, **fence(launch)})
        outcome = started(out)
        if outcome["state"] != "done":
            return outcome
        oid = outcome["result"]["id"] or cid
        try:
            self.note(op, {"op_id": oid})
        except OSError as e:
            log("btw %s: its id %s could not be kept in the ledger (%s): an end a restart misses is not sent"
                % (op, oid, e))
        self.finished.put(("op", (oid, rpc["project"], sid, op, None, "", None, "btw")))
        return done({"started": True, "id": oid})

    def media(self, path, rpc, sid, launch=None):
        """An upload (DX6 `media`, the desk control surface's MW5): saved under
        the session's live working directory, read from its bridge now
        (`/cd` moves it), without following a link (sminos_media), then handed
        to the bridge, which reads each file into the conversation by a Read
        of its own. Answered `queued` only once the bridge holds the upload
        (a duplicate is held); a refusal removes the files saved for it. The
        upload is the op, which a reseal keeps (its nonce it does not), and
        names the files: its root and files are kept on the claim before
        anything is written, so a restart answers from the child's kept
        answer, and its states follow on the stream as `op` (`ops`)."""
        args, op = rpc["args"], op_of(rpc)
        # The read is fenced too: an upload sealed for another launch saves nothing. A silence here is a plain
        # failure: it asked where the session works, and nothing of the upload has begun.
        try:
            out, _ = command(path, {"op": "read", "what": "status", **fence(launch)})
        except Refused as e:
            if e.outcome["error"]["code"] == UNCONFIRMED:
                raise Refused("failed", "the session did not say where it works: nothing was saved")
            raise
        cwd = (out.get("result") or {}).get("cwd") if out.get("ok") else None
        if not (isinstance(cwd, str) and os.path.isabs(cwd)):
            raise Refused("failed", "the session did not say where it works: %s" % (out.get("error") or cwd))
        if sminos.read_refused(cwd):
            raise Refused("failed", "the session works in %s, a folder macOS asks the person about before this "
                          "machine's daemon reads it: nothing was saved" % sminos.protected_folder(cwd))
        base = os.path.realpath(cwd)
        root = media.root_of(base, sid)
        names = [media.file_name(op, n, a["mediaType"]) for n, a in enumerate(args["attachments"])]
        kept = {"media_root": root, "media_paths": names}
        try:
            self.note(op, kept)
        except OSError as e:
            raise Refused("failed", "the upload could not be kept in the ledger (%s): nothing was saved" % e)
        try:
            media.save(base, sid, op, args["attachments"])   # rolls back what it made its own
        except (media.Unsafe, OSError) as e:
            raise Refused("failed", "the upload was not saved: %s" % e)
        try:
            media.exclude(base)
        except (media.Unsafe, OSError, subprocess.SubprocessError) as e:
            log("media %s: %s was not excluded from git (%s)" % (op, root, e))
        files = [{"n": n, "path": os.path.join(root, name), "name": a["name"], "mediaType": a["mediaType"]}
                 for n, (name, a) in enumerate(zip(names, args["attachments"]))]
        try:
            out, _ = command(path, {"op": "media", "upload": op, "root": root, "files": files, "rpc": op,
                                    **fence(launch)})
            outcome = media_held(out, kept)
        except Refused as e:
            outcome = e.outcome
        if outcome["state"] != "done":
            # Refused, or never asked: nothing holds the files. One that may hold them keeps them.
            if outcome["error"]["code"] != UNCONFIRMED:
                media.remove(root, names)
            return outcome
        try:
            self.note(op, {"op_id": op})
        except OSError as e:
            log("media %s: its upload could not be kept in the ledger (%s): an end a restart misses is not sent"
                % (op, e))
        self.finished.put(("op", (op, rpc["project"], sid, op, None, "", None, "media")))
        return outcome

    # ---------------------------------------------------- frames up

    def take(self):
        while True:
            try:
                kind, data = self.finished.get_nowait()
            except queue.Empty:
                return
            if kind == "done":
                with self.op_lock:
                    self.flight.pop(data, None)
                self.compact_flight.pop(data, None)
            elif kind == "loose":
                if len(data) == 5:
                    nonce, pid, outcome, op, peer = data
                else:
                    nonce, pid, outcome, op = data
                    peer = None
                self.loose[loose_key(nonce, peer)] = (pid, outcome, self.clock(), op, peer)
            elif kind == "unwritten":
                nonce, outcome = data
                self.unwritten[nonce] = outcome
            elif kind == "compact":
                cid, pid, sid, nonce = data
                self.compact_ids[cid] = (pid, sid, nonce, self.clock())
            elif kind == "op":
                oid, pid, sid, nonce, name, text, child, op = data
                if (sid, oid) in self.ops_ended:
                    # Its end came before this word of its answer: kept on, a restart would send that end again.
                    self.forget(nonce, OP_FIELDS, op)
                    continue
                self.op_ids[oid] = {"project": pid, "session": sid, "nonce": nonce, "at": self.clock(), "name": name,
                                    "args": text, "child": child, "op": op, "streamed": True}

    def compacted(self, items):
        """The bridges' `compact` events (session, project id, event): every
        compaction of a bridged session becomes DX4 `compact` (composite
        21c32db7), carrying the nonce of the DX6 `compact` that asked for it,
        or null for one nobody here asked for. An event no command is known
        to have issued waits while a compact RPC of its session is still
        waiting for its command's id, since the bridge may say the compaction
        started before it answers the command (at most COMPACT_HELD_S)."""
        self.take()
        now = self.clock()
        pending = self.compact_held + [(pid, sid, e, now) for sid, pid, e in items if isinstance(e, dict) and pid]
        self.compact_held = []
        asking = set(self.compact_flight.values())
        for pid, sid, e, at in pending:
            cid = e.get("id")
            named = self.compact_ids.get(cid)
            if named is None and sid in asking and now - at < COMPACT_HELD_S:
                self.compact_held.append((pid, sid, e, at))
                continue
            body = {"rpc": named[2] if named else None, "phase": e.get("phase")}
            for k in ("tokensBefore", "tokensAfter", "skip", "error"):
                if k in e:
                    body[k] = e[k]
            self.owe(named[0] if named else pid, named[1] if named else sid, "compact", body)
            if e.get("phase") == "end" and self.compact_ids.pop(cid, None) is not None:
                self.forget_compact(named[2])
        self.compact_ids = {c: v for c, v in self.compact_ids.items() if now - v[3] < KEPT_S}

    def restore_compacts(self):
        """The compact commands this daemon issued whose compaction has not
        ended, as their claims keep them (`compact_id`): what a restart
        relays under their op."""
        for op, e in self.ledger.items():
            cid = e.get("compact_id")
            if isinstance(cid, str) and cid and isinstance(e.get("at"), (int, float)):
                self.compact_ids[cid] = (e.get("project"), e.get("session"), op, e["at"])

    def forget_compact(self, op):
        """A compaction ended: its command is no longer kept on the claim."""
        self.forget(op, ("compact_id",), "compact")

    def forget(self, op, fields, what):
        """`fields` of a claim no longer kept: what they named has ended."""
        with self.ledger.lock:
            e = self.ledger.entries.get(op)
            if e is None or not any(f in e for f in fields):
                return
            for f in fields:
                e.pop(f, None)
            try:
                self.ledger.save()
            except OSError as err:
                log("the ledger could not be written (%s): %s %s's command is kept until the entry goes"
                    % (err, what, op))

    def owe(self, pid, sid, kind, body):
        """A DX4 session-wide message, owed until the hub takes it."""
        self.messages.append({"t": "session", "message": {
            "project": pid, "machine": self.machine, "session": sid, "kind": kind, "sub": None, "n": None,
            "body": body}})
        self.kept.save(self.messages)

    def ops(self, items):
        """The bridges' `run` and `btw` events (session, project id, event):
        each run of a desk command, and each side question, becomes DX4 `op`
        (the desk control surface, §3), carrying the nonce of the DX6
        `command` or `btw` that asked for it — the event's own (the bridge's
        child names it), else the one this daemon kept for it — or null for
        a command nobody here asked for; a side question nobody here asked
        for does not go up (op_event)."""
        self.take()
        for sid, pid, e in items:
            if isinstance(e, dict) and pid and e.get("type") in OP_OF:
                self.op_event(sid, pid, e)

    def op_event(self, sid, pid, e, ended_by=None):
        oid = e.get("id")
        key = (sid, oid)
        if key in self.ops_ended:
            return   # an end already won: neither a late end nor a replayed start re-arms it
        held = self.op_ids.get(oid)
        nonce = e.get("rpc") if isinstance(e.get("rpc"), str) else held["nonce"] if held else None
        if nonce is None and e.get("type") == "btw":
            # A side question no desk RPC asked (derive's, MAWS's own local
            # lane A, which follows it on its own subscription): the desk
            # passes over an op with no nonce and the hub keeps no `btw` op,
            # so it does not go up, and its question and answer stay here.
            return
        child = e.get("child") if isinstance(e.get("child"), list) else None
        if e.get("phase") == "start" and e.get("name") == RELOAD and isinstance(oid, str):
            # A reload can be finished by its effect, whoever sent it (`sminos
            # command` sends no nonce): tracked from its start, which names
            # the child it replaces.
            if held is None:
                held = self.op_ids[oid] = {"project": pid, "session": sid, "nonce": nonce, "at": self.clock(),
                                           "name": RELOAD, "args": e.get("args") or "", "child": child, "op": "command"}
            elif held["child"] is None:
                held["child"] = child
        body = {"rpc": nonce, "op": OP_OF[e["type"]], **{k: v for k, v in e.items() if k not in ("type", "rpc", "n")}}
        self.owe(held["project"] if held else pid, held["session"] if held else sid, "op", body)
        if e.get("phase") == "end":
            if self.op_ids.pop(oid, None) is not None:
                self.forget(nonce, OP_FIELDS, OP_OF[e["type"]])
            self.ops_ended[key] = None
            while len(self.ops_ended) > OPS_ENDED_KEPT:
                self.ops_ended.popitem(last=False)
            if e.get("name") == RELOAD:
                how = ended_by or (e.get("readback") or {}).get("how", "none")
                log("reload-plugins end id=%s session=%s how=%s ok=%s" %
                    (oid, sid, how, (e.get("settled") or {}).get("ok")))

    def evidence(self):
        """The sessions with a `/reload-plugins` op this daemon finishes by its effect (effects): their bridges
        are probed every BRIDGE_RECHECK (Bridges.due), the pushed status line notwithstanding, so a probe begun
        after the op was first looked at comes."""
        return {op["session"] for op in list(self.op_ids.values()) if op.get("name") == RELOAD}

    def effects(self, answering):
        """The ops this daemon finishes itself, by their effect: a
        `/reload-plugins` reloads the bridge mod, whose successor says nothing
        of the run (§2), so it is done once `answering(session)` — the child
        the plane's probe last found answering, (socket inode, pid), that
        probe's number, and how many have begun — is another than the one that
        took it; failed when none has by RELOAD_WAIT_S after its claim. Only a
        probe begun after the op was first looked at here counts: the plane
        may still hold a child that was replaced before the reload was sent."""
        now = self.clock()
        for oid, op in list(self.op_ids.items()):
            if op["name"] != RELOAD:
                continue
            child, probe, begun = answering(op["session"])
            if "probes" not in op:
                op["probes"] = begun   # the probes begun when it was first looked at: none of them counts
            if child is not None and probe > op["probes"] and op["child"] is not None \
                    and list(child) != list(op["child"]):
                end = {"settled": {"ok": True}, "readback": {"how": "effect"}}
            elif now - op["at"] >= RELOAD_WAIT_S:
                end = {"settled": {"ok": False, "error": "the session's bridge did not answer from a reloaded "
                                                         "module within %d s" % RELOAD_WAIT_S},
                       "readback": {"how": "none"}}
            else:
                continue
            self.op_event(op["session"], op["project"], {"type": "run", "phase": "end", "id": oid, "rpc": op["nonce"],
                                                         "name": op["name"], "args": op["args"], **end,
                                                         "t": int(now * 1000)},
                          ended_by="effect" if end["settled"]["ok"] else "timeout")

    def recover_ops(self):
        """The ends of ops this daemon issued that no stream brought (they
        came while it was stopped, or between two of a bridge's readers),
        read from the bridge's kept file, where its child keeps a run's end
        beside the command's answer — a reload's too, when the module that
        took it survived or the engine refused it. A replaced module leaves no
        end, so its reload is finished by its effect (`effects`). An op this
        daemon saw answered (`streamed`) has its end on the bridge's stream
        too, behind its start, and the file can be read before the stream's
        reader gets there: sent from the file at once, the end would shut the
        start out (ops_ended). So its end, taken now, waits RECOVER_AFTER for
        the stream. A reload's does not: its effect or its bound could end it
        meanwhile, with less than the bridge said."""
        now = self.clock()
        self.ends_waiting = False
        for oid, op in list(self.op_ids.items()):
            if not op["session"] or op["nonce"] is None:
                continue
            seen, end = op.get("kept") or (
                now, ((bridge.load_kept(op["session"]).get("rpcs") or {}).get(op["nonce"]) or {}).get("end"))
            if isinstance(end, dict) and end.get("id") == oid and end.get("phase") == "end":
                if op.get("streamed") and op["name"] != RELOAD and now - seen < RECOVER_AFTER:
                    op["kept"] = seen, end
                    self.ends_waiting = True   # looked at again next_reconcile (next_due)
                    continue
                self.op_event(op["session"], op["project"], {**end, "type": EVENT_OF[op["op"]], "rpc": op["nonce"]})
        for oid in [o for o, op in self.op_ids.items() if now - op["at"] >= KEPT_S]:
            del self.op_ids[oid]

    def rearm(self, op):
        """A command or side question claim about to be reconciled `done`
        from the child's kept answer (the daemon stopped after the bridge
        answered it and before its id was kept): its id kept on the claim
        first, while the claim is still open, so that a stop before its
        outcome is written leaves a claim the next restart reconciles again;
        then its outcome followed as one this daemon saw answered — its end, if the child
        kept it meanwhile, sent at once (recover_ops). False when the id
        could not be kept: the claim stays open, reconciled again."""
        with self.ledger.lock:
            e = self.ledger.entries.get(op)
            if e is None or not e.get("session"):
                return True
            answered = (bridge.load_kept(e["session"]).get("rpcs") or {}).get(op) or {}
            oid = (answered.get("result") or {}).get("upload" if e.get("rpc") == "media" else "id")
            if not isinstance(oid, str) or not oid:
                return True
            end = answered["end"] if isinstance(answered.get("end"), dict) else {}
            e = {**e, "op_id": oid, "op_name": e.get("op_name") or end.get("name"),
                 "op_args": e["op_args"] if "op_args" in e else end.get("args") or ""}
            try:
                self.ledger.change(op, e)
            except OSError as err:
                log("command %s, claimed before a stop: its id %s could not be kept (%s): it is reconciled again"
                    % (op, oid, err))
                return False
        child = e.get("op_child")
        self.op_ids[oid] = {"project": e.get("project"), "session": e["session"], "nonce": op, "at": e["at"],
                            "name": e["op_name"], "args": e["op_args"], "child": child if isinstance(child, list) else None,
                            "op": e["rpc"]}
        return True

    def restore_ops(self):
        """The commands this daemon issued whose end has not gone up, as
        their claims keep them (`op_id`): what a restart relays under their
        op, and finishes by effect."""
        for op, e in self.ledger.items():
            oid = e.get("op_id")
            if isinstance(oid, str) and oid and isinstance(e.get("at"), (int, float)):
                child = e.get("op_child")
                self.op_ids[oid] = {"project": e.get("project"), "session": e.get("session"), "nonce": op,
                                    "at": e["at"], "name": e.get("op_name"), "args": e.get("op_args") or "",
                                    "child": child if isinstance(child, list) else None,
                                    "op": e.get("rpc") if e.get("rpc") in EVENT_OF else "command"}

    def reconcile(self):
        """Outcomes whose ledger write failed, written again; then claims no
        worker holds: answered from their trace, or `interrupted` once no
        trace can come any more (main thread: it reads the seats and the
        bridges' kept files); a command so answered has its id kept before
        its outcome and is followed to its end (rearm, recover_ops)."""
        now = self.clock()
        self.next_reconcile = now + RECONCILE_EVERY
        self.claims_waiting = 0
        self.ledger.readable()   # one that could not be read or named is tried again
        for op, outcome in list(self.unwritten.items()):
            try:
                self.ledger.answer(op, outcome)
            except OSError:
                continue
            del self.unwritten[op]
            log("the outcome of %s is kept now: it is sent" % op)
        for op, e in self.ledger.items():
            if "outcome" in e or e.get("tombstone") or op in self.flight or op in self.unwritten:
                continue
            outcome, window = trace(op, e)
            if outcome is None and window and now - e.get("at", 0) < window:
                self.claims_waiting += 1   # looked at again next_reconcile (next_due)
                continue
            if outcome is None:
                outcome = failed("interrupted", "the daemon stopped while it ran: it is not run again")
            if e.get("rpc") == "media" and outcome["state"] == "failed" and isinstance(e.get("media_root"), str) and \
                    ((bridge.load_kept(e["session"]).get("rpcs") or {}).get(op) or {}).get("ok") is False:
                media.remove(e["media_root"], e["media_paths"])   # the bridge refused it: its files go
            if e.get("rpc") in EVENT_OF and outcome["state"] == "done" and not self.rearm(op):
                continue
            try:
                self.ledger.answer(op, outcome)
            except OSError as err:
                log("%s %s, claimed before a stop, reconciled %s, could not be kept (%s): it is sent once it is"
                    % (e.get("rpc"), op, outcome["state"], err))
                self.unwritten[op] = outcome
                continue
            log("%s %s, claimed before a stop, reconciled: %s" % (e.get("rpc"), op, outcome["state"]))
        self.recover_ops()

    def next_due(self):
        """When (this clock) the uplink on the projection looks at the RPCs
        again with nothing else asking: while a claim waits for its trace, an
        outcome waits to be kept, or a reload waits for its effect, the next
        reconciliation, as while an end a bridge kept is left to its stream;
        None when nothing waits (results, workers and the
        bridges' events wake it as they come; an op's end a bridge kept is a
        `bridge-kept` fact, which asks for a reconciliation: reconcile_soon)."""
        if getattr(self, "claims_waiting", 1) or self.unwritten or getattr(self, "ends_waiting", False) \
                or any(op.get("name") == RELOAD for op in self.op_ids.values()):
            return self.next_reconcile
        return None

    def reconcile_soon(self):
        """At the next look (due), not at the next interval."""
        self.next_reconcile = 0.0

    def results(self, pids, again):
        """`rpc-result` frames of these projects (and any peer-machine RPC) not yet
        acknowledged; with `again`, also those already sent on this stream."""
        out = []
        for op, e in self.ledger.items():
            nonce = e.get("nonce", op)
            peer = peer_of(e)
            if "outcome" in e and not e.get("acked") and (peer is not None or e.get("project") in pids) \
                    and (again or loose_key(nonce, peer) not in self.sent_here):
                wire_op = raw_op_id(op, e) if "nonce" in e else None
                out.append(self.result_frame(e["project"], wire_op, nonce, e["outcome"], peer=peer))
        now = self.clock()
        for key, entry in list(self.loose.items()):
            pid, outcome, at, op, peer = entry
            nonce = key.rsplit(":", 1)[1] if peer is not None else key
            if now - at > LOOSE_S:
                del self.loose[key]
            elif (peer is not None or pid in pids) and (again or key not in self.sent_here):
                out.append(self.result_frame(pid, op, nonce, outcome, peer=peer))
        return out

    def result_frame(self, pid, op, nonce, outcome, peer=None):
        """RL10's `rpc-result`, carrying the `opId` (and `peer` for peer RPCs) beside the nonce."""
        frame = {"t": "rpc-result", "project": pid, "opId": op, "nonce": nonce, "outcome": outcome}
        if peer is not None:
            frame["peer"] = peer
        return frame

    def due(self, opened):
        """What goes up now for the projects open on the stream: new
        results, then DX4 compact and op messages. Not taken until
        `sending`."""
        self.take()
        if self.clock() >= self.next_reconcile:
            self.reconcile()
        owed_now = [f for f in self.messages if f["message"]["project"] in opened and id(f) not in self.flying]
        return self.results(set(opened), False) + owed_now

    def opening(self, pid):
        """What follows a project's `hello` on a new stream: every result of
        it the endpoint has not acknowledged."""
        self.take()
        return self.results({pid}, True)

    def sending(self, frames):
        """`frames` were queued on a lane. A result is taken as sent on this
        stream now (every connect sends it again until `rpc-ack`, and so does
        every re-open); a compact or op message, which nothing rebuilds, is in
        flight until `delivered` or the next stream's `reset`."""
        for f in frames:
            if f.get("t") == "rpc-result":
                self.sent_here.add(loose_key(f["nonce"], peer_of(f)))
            else:
                self.flying[id(f)] = f

    def delivered(self, frames):
        """The frame carrying `frames` was written: a compact or op message
        it took leaves `messages`."""
        took = {id(f) for f in frames if f.get("t") != "rpc-result" and self.flying.pop(id(f), None) is not None}
        if took:
            self.messages = [f for f in self.messages if id(f) not in took]
            self.kept.save(self.messages)

    def reset(self):
        """A new stream: nothing is taken as sent on it yet, and what was in
        flight on the last one is owed as it stands."""
        self.sent_here.clear()
        self.flying.clear()


def is_owed(frame):
    """Whether a kept item is a DX4 compact or op message as `owe` makes it."""
    m = frame.get("message") if isinstance(frame, dict) else None
    return isinstance(m, dict) and frame.get("t") == "session" and m.get("kind") in ("compact", "op") \
        and isinstance(m.get("project"), str) and isinstance(m.get("body"), dict)


# ------------------------------------------------------------- checks


def admit_peer(name, args, project, p):
    """Admission checks for `peer.spawn` and `peer.stop` before a worker claims the op."""
    if not isinstance(args, dict):
        raise Refused("bad-shape", "%s args must be an object" % name)
    if name == "peer.spawn":
        task = args.get("task")
        if not isinstance(task, str) or not task.strip():
            raise Refused("bad-shape", "peer.spawn requires non-empty task")
        if any(k in args and not isinstance(args[k], str) for k in
               ("alias", "cwd", "remote", "origin", "model", "agent", "effort", "brief", "worktree")):
            raise Refused("bad-shape", "peer.spawn optional text fields must be strings")
        if len(task.encode("utf-8", "surrogatepass")) > 256 * 1024:
            raise Refused("bad-shape", "peer.spawn task exceeds 256 KiB")
        why = policy.admit_peer_mode(args.get("permission_mode"), p)
        if why:
            raise Refused(*why)
        args["permission_mode"] = args.get("permission_mode") or "auto"
        return
    if name == "peer.stop":
        if not project.strip() or args.get("project", project) != project or not (
                isinstance(args.get("thread"), str) and args["thread"].strip()):
            raise Refused("bad-shape", "peer.stop needs an authenticated project and a pinned thread")
        mode = args.get("mode")
        for key, allowed in (("force", "halt"), ("purge", "retire")):
            if key in args and (not isinstance(args[key], bool) or (args[key] and mode != allowed)):
                raise Refused("bad-shape", "%s is a boolean for %s only" % (key, allowed))
        sid = args.get("session")
        if mode not in ("halt", "retire"):
            raise Refused("bad-shape", "peer.stop mode must be halt or retire")
        if not (isinstance(sid, str) and sminos.UUID_RE.fullmatch(sid)):
            raise Refused("bad-shape", "peer.stop requires a session UUID")
        return
    raise Refused("unsupported", "unsupported peer RPC %r" % (name,))


def start_terminal(project, sid, resume):
    """Isolate a wake's engine and project reads from the uplink's caches.
    A timeout or a lost answer is safe: that process can't deliver."""
    try:
        run = subprocess.run([sys.executable, "-B", os.path.join(sminos.SCRIPT_DIR, "sminos_press.py"),
                              project, sid, "resume" if resume else "send"], capture_output=True, text=True,
                             timeout=SPAWN_TIMEOUT, env=sminos.sibling_module("sminos_peer").clean_exec_env())
        answer = json.loads(last_line(run.stdout))
        if run.returncode == 0 and isinstance(answer, dict) and (
                is_text(answer.get("launch")) or answer.get("step") == "undelivered"):
            return answer
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {"step": "undelivered", "why": "start-failed", "said": "the session starter did not answer"}


def run_peer_exec(flag, payload, timeout):
    """Run an isolated peer preflight or executor with its JSON payload on stdin."""
    peer_mod = sminos.sibling_module("sminos_peer")
    try:
        r = subprocess.run(
            SMINOS_PEER_CLI + [flag],
            input=json.dumps(payload, separators=(",", ":"), ensure_ascii=False),
            capture_output=True, text=True, timeout=timeout, env=peer_mod.clean_exec_env(),
        )
    except subprocess.TimeoutExpired:
        raise Refused("timeout" if flag == "--check-spawn" else "unknown",
                      "peer executor %s timed out after %ds" % (flag, timeout))
    except OSError as e:
        raise Refused("failed", "could not launch peer executor %s: %s" % (flag, e))
    line = last_line(r.stdout)
    try:
        parsed = json.loads(line) if line else None
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        if parsed.get("ok") is True:
            return done(parsed.get("result") or {})
        raise Refused(str(parsed.get("code") or "failed"), str(parsed.get("message") or "peer executor refused"),
                      uncertain=parsed.get("uncertain"))
    raise Refused("failed" if flag == "--check-spawn" else "unknown",
                  last_line(r.stderr) or "peer executor %s exited %d" % (flag, r.returncode))


def peer_spawned(op, e):
    """Mutable seat.current is never evidence of the originally launched session or placement."""
    phase = sminos.sibling_module("sminos_peer").read_phase(op, "peer.spawn")
    result = phase.get("result")
    if (phase.get("phase") == "completed" and isinstance(result, dict) and phase.get("session")
            and phase["session"] == result.get("session")):
        return done(result)
    return None


def peer_stopped(op, e):
    phase = sminos.sibling_module("sminos_peer").read_phase(op, "peer.stop")
    if not phase or any(k not in e or phase.get(k) != e[k] for k in ("project", "session", "thread", "mode", "purge")):
        return None
    sid, tid, mode = e["session"], e["thread"], e["mode"]
    completed = phase.get("phase") == "completed" and isinstance(phase.get("result"), dict)
    if mode == "retire":
        if completed:
            result = phase["result"]
            return done(result) if result.get("purged") is e["purge"] else None
        if phase.get("phase") != "stopping" or e["purge"]:
            return None
        if sminos.process_holds(sid) != (False, True):
            return None
        seats, unread = sminos.seats_strictly()
        if unread:
            return None
        seat = next((s for s in seats if s["current"] == sid and s["seat_id"] == tid), None)
        if seat is None or sminos._canonical_thread_id(sid, seat=seat) != tid:
            return None
        proj = sminos.seat_project(seat, fresh=True)
        if proj is None or proj.id != e["project"]:
            return None
        threads = sminos.threads_module()
        rec = threads.get(tid)
        if seat.get("status") != "retired" and not (rec and rec["current"] == sid and threads.record_ended(rec)):
            return None
        enrolled = sminos.enrollment()
        return done({"mode": mode, "thread": tid, "session": sid, "alias": seat["alias"], "purged": False,
                     "machine": enrolled["machine"] if enrolled else sminos.host_name()})
    if mode != "halt":
        return None
    if phase.get("phase") not in ("stopping", "completed"):
        return None
    seats, unread = sminos.seats_strictly()
    if unread:
        return None
    seat = next((s for s in seats if s["current"] == sid and s["seat_id"] == tid), None)
    if seat is None or sminos._canonical_thread_id(sid, seat=seat) != tid:
        return None
    proj = sminos.seat_project(seat, fresh=True)
    if proj is None or proj.id != e["project"]:
        return None
    if sminos.process_holds(sid) != (False, True) or sminos.state(seat) not in ("stopped", "gone"):
        return None
    fresh_t = sminos.threads_module().get(tid)
    if fresh_t is not None and sminos.wake_module().starting(fresh_t, sid) is not None:
        return None
    if completed:
        result = phase["result"]
        if result.get("purged") is e["purge"]:
            return done(result)
        return None
    # The process could have stopped for another reason. Without a
    # matching pause marker the cut remains unconfirmed.
    waking = sminos.threads_module().waking(fresh_t, sid)
    if "halt" not in waking or waking["halt"] != sminos.wake_module().job_stamp(sid):
        return None
    enrolled = sminos.enrollment()
    return done({"mode": mode, "thread": tid, "session": sid, "alias": seat["alias"], "purged": False,
                 "machine": enrolled["machine"] if enrolled else sminos.host_name()})


def admit_spawn(args, ceiling, checkouts):
    """A spawn's policy (§6): into a known checkout of the project on this
    machine, under a mode no looser than the ceiling; the mode it runs
    under, written into `args` (absent: the ceiling)."""
    checkout = args.get("checkout")
    # Compared in the canonical form (the real path, NFC), the form a
    # declared location's path is in; the spawn runs in the checkout as
    # known here, never the asker's spelling of it.
    known = {sminos.canonical(c["path"]): os.path.realpath(c["path"]) for c in checkouts}
    at = known.get(sminos.canonical(checkout)) if isinstance(checkout, str) and checkout \
        and not sminos.read_refused(checkout) else None
    if at is None:
        raise Refused("unknown-checkout", "%s is not a checkout of the project on this machine" % (checkout,))
    args["checkout"] = at
    mode = args.get("permission_mode", ceiling)
    modes = policy.MODES
    if ceiling not in modes:
        raise Refused("above-ceiling", "the ceiling %r is no permission mode this machine knows" % (ceiling,))
    if mode not in modes or modes.index(mode) > modes.index(ceiling):
        raise Refused("above-ceiling", "%r is looser than this machine's ceiling, %s" % (mode, ceiling))
    args["permission_mode"] = mode


def is_text(v):
    return isinstance(v, str) and v.strip() != ""


def is_agent(ref):
    return is_text(ref) and len(ref) <= AGENT_MAX and not CONTROL_RE.search(ref)


def is_id(v):
    return isinstance(v, str) and 0 < len(v) <= ID_MAX


def is_digest(d):
    return isinstance(d, dict) and all(isinstance(d.get(k), str) and d[k] for k in
                                       ("session", "request", "tool", "input_sha256"))


def shape(name, args, member):
    """Check 6: the args' shape, as DX6 has them (and, for a decision, the
    member it is made by)."""
    def need(ok, what):
        if not ok:
            raise Refused("bad-shape", "%s: %s" % (name, what))

    if name == "steer":
        need(is_text(args.get("text")), "text is the steer's text")
    elif name in ("send", WAKING):
        if name == WAKING:
            need(set(args) <= {"session", "text", "resume"} and type(args.get("resume", False)) is bool,
                 "a waking send takes only the session, text and a resume flag")
        t = args.get("text")
        need(is_text(t), "text is the message's text")
        need(len(t) <= SEND_TEXT_MAX, "text is at most %d characters" % SEND_TEXT_MAX)
        need(not SLASH_RE.match(t), "text starting with / is a slash command: it goes as a command, not a send")
    elif name in ("answer", "decide", "dismiss"):
        need(isinstance(member, str) and codes.MEMBER_RE.fullmatch(member), "the member is a member's id")
        need(is_digest(args.get("digest")), "digest is {session, request, tool, input_sha256}")
        need(args["digest"]["session"] == args["session"], "the digest names another session")
        need("appearance" not in args or is_id(args["appearance"]), "appearance is the id the request was raised with")
        if name == "answer":
            a = args.get("answers")
            need(isinstance(a, dict) and a and all(isinstance(k, str) and isinstance(v, str) for k, v in a.items()),
                 "answers maps each question to its answer")
        elif name == "dismiss":
            need(set(args) == {"session", "digest", "appearance"},
                 "a dismissal names only the session, the question and its appearance")
        else:
            need(args.get("decision") in ("allow", "deny"), "decision is allow or deny")
            need(isinstance(args.get("message", ""), str), "message is text")
            if "scope" in args:
                sc = args["scope"]
                need(args["decision"] == "allow", "a scope goes with an allow")
                need(isinstance(sc, dict) and type(sc.get("suggestion")) is int and sc["suggestion"] >= 0,
                     "scope.suggestion is the index of one of the request's suggestions")
                need(isinstance(sc.get("sha256"), str) and SHA256_RE.fullmatch(sc["sha256"]),
                     "scope.sha256 is the lowercase hex SHA-256 of that suggestion's canonical JSON")
                need(sc.get("destination") in SCOPE_DESTINATIONS,
                     "scope.destination is session or localSettings: the terminal changes any other settings")
    elif name == "interrupt":
        need("turn" not in args or is_id(args["turn"]), "turn is the id of the turn to stop")
    elif name == "model":
        m, e = args.get("model"), args.get("effort")
        need(m is not None or e is not None, "a model, an effort, or both")
        need(m is None or (isinstance(m, str) and MODEL_RE.fullmatch(m)), "model is an id, an alias, or default")
        need(e is None or e in control.EFFORTS, "effort is one of %s" % ", ".join(control.EFFORTS))
    elif name == "stop":
        need(isinstance(args.get("taskId"), str) and TASK_RE.fullmatch(args["taskId"]),
             "taskId is a background task's id")
    elif name in ("stop-agent", "tell"):
        need(is_agent(args.get("agentId")), "agentId is an agent's id or name: 1-%d characters, not blank, none a "
                                            "control" % AGENT_MAX)
        if name == "tell":
            need(is_text(args.get("text")), "text is the message's text")
    elif name == "command":
        n, a = args.get("name"), args.get("args")
        need(isinstance(n, str) and 1 <= len(n) <= NAME_MAX and not CONTROL_RE.search(n),
             "name is a command's name as the session lists it (1-%d characters, none a control)" % NAME_MAX)
        need(a is None or (isinstance(a, str) and len(a) <= ARGS_MAX),
             "args is text of at most %d characters" % ARGS_MAX)
    elif name == "btw":
        p = args.get("prompt")
        need(is_text(p) and len(p) <= PROMPT_MAX, "prompt is the question's text, at most %d characters" % PROMPT_MAX)
    elif name == "media":
        need("text" not in args, "the words go as a Send, not with the upload")
        need(args.get("delivery") == "queued-turn", "delivery is queued-turn")
        why = media.why_not(args.get("attachments"))
        need(why is None, why)
    elif name == "compact":
        i = args.get("instructions")
        need(i is None or (isinstance(i, str) and len(i) <= INSTRUCTIONS_MAX),
             "instructions is text of at most %d characters" % INSTRUCTIONS_MAX)
    elif name == "record.access":
        need(args.get("access") in audience.ACCESS, "access is one of %s" % ", ".join(audience.ACCESS))
    elif name == "record.shares":
        need(isinstance(args.get("member"), str) and visibility.MEMBER_RE.fullmatch(args["member"]),
             "member is a member's id")
        need("grade" in args and (args["grade"] is None or args["grade"] in audience.GRADES),
             "grade is one of %s, or null to remove the share" % ", ".join(audience.GRADES))
    elif name == "record.owners":
        need(args.get("add") is True, "add is true: an owner is only added")
        need(isinstance(args.get("member"), str) and visibility.MEMBER_RE.fullmatch(args["member"]),
             "member is a member's id")
    elif name == "spawn":
        need(is_text(args.get("brief")), "brief is the session's brief")
        wt, m, e = args.get("worktree"), args.get("model"), args.get("effort")
        need(wt is None or (isinstance(wt, str) and WORKTREE_RE.fullmatch(wt)), "worktree is a name")
        need(m is None or (isinstance(m, str) and MODEL_RE.fullmatch(m)), "model is a model id or alias")
        need(e is None or e in control.EFFORTS, "effort is one of %s" % ", ".join(control.EFFORTS))


ACT_KEYS = frozenset(("v", "org", "machine", "device", "opId", "opCreated", "action", "args", "nonce", "created",
                      "stepUp"))   # a record act's, all required: MAWS's isAction, step-up, no session or context
ASSERTION_KEYS = frozenset(("credentialId", "authenticatorData", "clientDataJSON", "signature"))
ACT_TARGETS = ("session", "appSessionId")   # a record act's target: a lane A engine session, a lane B app session
SIGNATURE_BYTES = 64      # a step-up signature, P1363 r||s (MAWS org-protocol keys.ts)
ACT_FRESH_MS = 60_000     # action.ts's FRESH_MS: how far opCreated may follow created


def act_text(v, most=512):
    """action.ts's isText: a non-empty string of at most `most` UTF-16 code
    units (JavaScript's length)."""
    return isinstance(v, str) and v != "" and len(v.encode("utf-16-le", "surrogatepass")) // 2 <= most


def iso_ms(ts):
    """Epoch milliseconds of `ts` when it is an ISO-8601 milliseconds time as
    MAWS's isIsoMillis reads it (sminos_codes.is_iso_millis), else None."""
    if not codes.is_iso_millis(ts):
        return None
    try:
        whole = calendar.timegm(tuple(int(g) for g in codes.ISO_MILLIS_RE.fullmatch(ts).groups()) + (0, 0, 0))
    except (ValueError, OverflowError):
        return None
    return whole * 1000 + int(ts[20:23])


def is_b64(v):
    """action.ts's isB64: the canonical base64url spelling of some bytes, not empty."""
    return isinstance(v, str) and v != "" and codes.b64url_decode(v) is not None


def proof_refusal(rpc, ident):
    """Why a record RPC's `proof` is not the act it carries out (record_proof),
    or None. `ident` is this machine's identity (sminos_rl10.cutover)."""
    proof, name = rpc.get("proof"), rpc["rpc"]
    if not (isinstance(proof, dict) and set(proof) - {"webauthn"} == ACT_KEYS):
        return "has exactly an act's fields, stepUp among them, and no session, context or requestDigest"
    try:
        codes.canonical(proof)
    except (codes.NotCanonical, RecursionError, ValueError):
        return "is canonical JSON"
    if not (type(proof["v"]) is int and proof["v"] == 1):
        return "is of version 1"
    if not (act_text(proof["org"]) and act_text(proof["device"]) and act_text(proof["action"], 128)):
        return "has an org, a device and an action within action.ts's bounds"
    if not (isinstance(proof["opId"], str) and OP_ID_RE.fullmatch(proof["opId"])):
        return "has an opId (16-128 characters of A-Z, a-z, 0-9, _ and -): a record RPC is keyed by its op"
    if codes.b64url_bytes(proof["nonce"], codes.NONCE_BYTES) is None:
        return "has a nonce of %d bytes, base64url" % codes.NONCE_BYTES
    if codes.b64url_bytes(proof["stepUp"], SIGNATURE_BYTES) is None:
        return "has a step-up signature of %d bytes, base64url" % SIGNATURE_BYTES
    created, born = iso_ms(proof["created"]), iso_ms(proof["opCreated"])
    if created is None or born is None or born > created + ACT_FRESH_MS:
        return "has created and opCreated in ISO-8601 milliseconds, opCreated no later than created + 60 s"
    w = proof.get("webauthn", {})
    if "webauthn" in proof and not (isinstance(w, dict) and set(w) == ASSERTION_KEYS and all(map(is_b64, w.values()))):
        return "has a whole WebAuthn assertion when it has one"
    if ident is None:
        return "is this machine's act, and this machine has no identity (identity.json)"
    if proof["org"] != ident["org"] or proof["machine"] != ident.get("ref"):
        return "is for this machine (its org and ref)"
    if any(proof[k] != rpc.get(k) for k in ("opId", "opCreated", "device")):
        return "is this op's (its opId, opCreated and device)"
    if proof["action"] != name:
        return "is a %s act" % name
    args = proof["args"]
    targets = [k for k in ACT_TARGETS if k in args] if isinstance(args, dict) else []
    if len(targets) != 1:
        return "names one target, session or appSessionId"
    target = args[targets[0]]
    if not (target == rpc["args"].get("session") if targets[0] == "session" else isinstance(target, str) and target):
        return "is for this session"
    try:
        same = codes.canonical({k: v for k, v in args.items() if k != targets[0]}) \
            == codes.canonical({k: v for k, v in rpc["args"].items() if k != "session"})
    except (codes.NotCanonical, RecursionError, ValueError):
        same = False
    if not same:
        return "makes this change"
    return None


def record_proof(rpc):
    """Check 6 for every record RPC: its `proof` is the act this op carries
    out, whole (§Q of MAWS's O8 plan: the act verbatim), checked before
    anything is written. The record keeps an owners act for good as the
    added owner's proof (RL9), and the endpoint refuses every attestation
    whose ownersProof holds an act its isAction refuses (MAWS org-protocol's
    action.ts), so the act is held to isAction field by field: exactly
    ACT_KEYS, `webauthn` beside them if any (its four parts canonical
    base64url); canonical JSON; `v` 1; `org`, `device` (512) and `action`
    (128) within isText's bounds in UTF-16 units; `opId` one OP_ID_RE takes
    (so a record RPC without one, which op_refusal admits as a legacy
    nonce-keyed RPC, is refused: no act lacks it); `nonce` 16 bytes and
    `stepUp` 64, canonical base64url; `created` and `opCreated` ISO-8601
    milliseconds (isIsoMillis), opCreated no later than created + 60 s.
    Then it is this op's on this machine: `org` and `machine` this machine's
    org and ref (identity.json: record RPCs arrive only on a cut-over
    machine, and with none no act is this machine's); `opId`, `opCreated` and
    `device` the RPC's; `action` the RPC's name; `args` naming one target,
    `session` equal to the RPC's `args.session`, or `appSessionId` (lane B),
    any non-empty string, since the endpoint placed it on this session
    through its members join, which sminos cannot check (not every lane B
    session here has a `launched/` file); and, past the target, exactly the
    RPC's args less `session` (`{access}`, `{member, grade}`, `{add,
    member}`), compared as canonical JSON, so `true` is never `1`.
    `bad-shape` otherwise. The signature is the endpoint's to verify, not
    checked here."""
    why = proof_refusal(rpc, rl10.cutover())
    if why is not None:
        raise Refused("bad-shape", "%s: proof %s" % (rpc["rpc"], why))


def record_change(name, sid, args, proof):
    """A record RPC's execution (MAWS O8 M6b, M5b): the session's access, a
    share, or an owner added, on its record here, through the setters the
    CLI's verbs use (sminos_visibility), as the operator: the endpoint
    verified the act's step-up by an owner, which is what admits a widening.
    `done {changed, policyRev}`; `no-session` for no readable record,
    `unsupported` for a change this machine's endpoint cannot carry."""
    try:
        if name == "record.access":
            out = visibility.set_visibility(sid, access=args["access"], operator=True)
        elif name == "record.shares":
            out = visibility.set_visibility(sid, share=(args["member"], args["grade"]), operator=True)
        else:
            out = visibility.add_owner(sid, args["member"], proof)
    except visibility.Refused as e:
        raise Refused(e.code, str(e)) from e
    except ValueError as e:
        raise Refused("bad-shape", "%s: %s" % (name, e)) from e
    return done({"changed": out["changed"], "policyRev": audience.policy_of(out["record"])[2]})


RAISED_AGAIN = "the request was raised again since it was shown"


def check_digest(path, sid, digest, decision, scope=None, appearance=None):
    """Check 7: the request as the browser drew it is the one still
    pending in the session, as its bridge reports it, and the decision fits
    it by the bridge's own rule (composite dd908dfa). A request asked again is
    the same call under the same id: `appearance`, when the browser names the
    raise it drew, tells them apart. An async question is
    answered or dismissed, never denied; a permission is allowed or denied, never
    answered; a question's allow carries answers keyed by its questions. A
    scoped allow's rule is resolved from that request (scoped_rule) into the
    decision. The bridge's 400 stays behind it, after the claim."""
    rid = digest["request"]
    try:
        status, body = bridge.request(path, "GET", "/requests/" + urllib.parse.quote(rid, safe=""))
    except (OSError, http.client.HTTPException) as e:
        # An HTTPException: the bridge went away mid-answer (IncompleteRead).
        raise Refused("not-pending", "the session's bridge did not answer for %s: %s" % (rid, unanswered(e)))
    if status == 410:
        s = (body or {}).get("settled") or {}
        raise Refused("not-pending", "already settled: %s by %s" % (s.get("outcome"), s.get("by")),
                      **who_won(body if isinstance(body, dict) else {}))
    if status != 200 or not isinstance(body, dict):
        raise Refused("not-pending", "no request %s is pending in the session" % rid)
    # What a viewer can have drawn: the input the request's raise carried
    # (requests.shown_input: cut past the lanes' bound, #149), or the input
    # whole, as the bridge holds it and as it went up while within the bound.
    tool_input = body.get("input")
    drawn = set()
    for shown in (tool_input, requests.shown_input(body)[0] if isinstance(tool_input, dict) else tool_input):
        try:
            drawn.add(codes.input_sha256(shown))
        except codes.NotCanonical:
            pass
    if (body.get("session"), body.get("request"), body.get("tool")) != (sid, rid, digest["tool"]) \
            or digest["input_sha256"] not in drawn:
        raise Refused("digest-mismatch", "the request pending is not the one shown")
    if appearance is not None and body.get("appearance") != appearance:
        raise Refused("digest-mismatch", RAISED_AGAIN)
    if scope is not None:
        if bridge.is_question(body):
            raise Refused("bad-shape", "decide: a question is answered; a scope goes with a permission's allow")
        decision["updatedPermissions"] = [scoped_rule(body.get("suggestions"), scope)]
    why = bridge._check_decision(body, decision)
    if why:
        raise Refused("bad-shape", why)


def scoped_rule(suggestions, scope):
    """A scoped allow's one rule (§7, §11, MW3): the suggestion at the
    scope's index in the list the bridge holds now, never one the browser
    sent, under the scope's destination. The browser's hash is of the
    suggestion as it drew it: a list that changed under the card (another
    suggestion there, or none) is `digest-mismatch`. Only a rule or a directory
    the engine suggested is taken, and `localSettings` only where the
    suggestion itself names it; `session` may replace any destination."""
    i = scope["suggestion"]
    s = suggestions[i] if isinstance(suggestions, list) and i < len(suggestions) else None
    try:
        held = codes.input_sha256(s) if isinstance(s, dict) else None  # the canonical JSON's SHA-256
    except (codes.NotCanonical, RecursionError):
        held = None
    if held is None or held != scope["sha256"]:
        raise Refused("digest-mismatch", "the suggestions changed: the request no longer offers the one shown")
    if s.get("type") not in SCOPED_TYPES:
        raise Refused("bad-shape", "decide: a scope takes a rule or a directory the engine suggested "
                                   "(addRules, addDirectories), not %s" % s.get("type"))
    if scope["destination"] == "localSettings" and s.get("destination") != "localSettings":
        raise Refused("bad-shape", "decide: localSettings only where the engine suggested it; this suggestion is "
                                   "for %s" % s.get("destination"))
    return dict(s, destination=scope["destination"])


# ------------------------------------------------------------- execution


def unanswered(e):
    """A failed bridge call, said with its kind: an IncompleteRead's text
    alone reads as a byte count."""
    return "%s: %s" % (type(e).__name__, e)


def fence(launch):
    """A bridge command's or decision's `launch` (O12 M7): the launch of the
    session a remote RPC was sealed for, which the bridge's child checks
    against its own before the mod acts; nothing for a local caller's."""
    return {"launch": launch} if launch is not None else {}


def command(path, body):
    """A command on the session's bridge, waiting for the mod's answer:
    ({ok, result?, error?}, the command's id). Refused `failed` when it
    certainly did not reach the mod (no bridge listens, the child refused it
    or has lost its mod), `unconfirmed` when it may have run (it went and no
    answer came, or the mod's own call broke); refused `lane-b`
    when the bridge only observes (a MAWS lane B session, O12 M3); refused
    `launch` when the child runs another launch of the session than the one
    the command was sealed for (O12 M7), nothing posted to the mod."""
    try:
        r = control.post_command(path, body)
    except control.Unanswered as e:
        raise Refused(UNCONFIRMED, "the bridge took it and gave no answer (%s): it may have run" % e)
    if r is None:
        raise Refused("failed", "the session's bridge went away before the command reached it")
    status, out = r
    out = out if isinstance(out, dict) else {}
    if status == 504:
        raise Refused(UNCONFIRMED, "the session did not answer within %d s: it may still run it" % (
            control.COMMAND_WAIT_MS // 1000))
    if status == 409 and out.get("code") == LAUNCH:
        raise Refused(LAUNCH, refusal(out))
    if status != 200 or not isinstance(out.get("ok"), bool):
        raise Refused(broke(status), "the bridge answered %d: %s" % (status, out.get("error")))
    if out["ok"] is False and out.get("code") in (LANE_B, UNCONFIRMED):
        raise Refused(out["code"], refusal(out))
    return out, out.get("id")


def broke(status):
    """The code of a child's answer that is no outcome: `failed` when it says
    the child gave the mod nothing (a request it refused, 4xx; a mod that is
    gone, 503), else nobody knows."""
    return "failed" if status == 503 or 400 <= status < 500 else UNCONFIRMED


def refusal(out):
    """The mod's reason for refusing a command, as the RPC's message: a
    refusal is the session's answer (a turn state it cannot know yet after a
    reload, a model it cannot map), never a success."""
    return str(out.get("error") or "the session refused it")


def vouched(out):
    """The mod's answer to a command that acts (a steer, a tell, a
    stop-agent), a failure of a mod that does not tell a call that broke once
    made from one refused (no `coded`: the child's word, live and in what it
    kept) read as `unconfirmed`. A failure with a code of its own, or of the
    mod's checks before it acts (UNTRIED), stays the refusal it is."""
    if out.get("ok") or out.get("code") is not None or out.get("coded") is True \
            or str(out.get("error") or "").startswith(UNTRIED):
        return out
    return {**out, "code": UNCONFIRMED}


def steer(path, text, op, launch=None):
    """The steer as a bridge command carrying the RPC's op, under which the
    bridge's child keeps the mod's answer: the trace a restart finds it by."""
    out, _ = command(path, {"op": "steer", "text": text, "rpc": op, **fence(launch)})
    return steered(out)


def steered(out):
    """A steer's outcome from the mod's answer to its command."""
    if out.get("ok"):
        return done({"row": (out.get("result") or {}).get("row")})
    out = vouched(out)
    if out.get("code") in (LANE_B, UNCONFIRMED):
        return refused_op(out)
    if IDLE in str(out.get("error") or ""):
        return failed("idle", "no turn is running to steer: send it instead")
    return failed("failed", refusal(out))


def send(path, sid, text, op, seq, launch, turn):
    """A person's message into the session (O9 §E): the bridge's `deliver`
    under the key `{writer: SEND_WRITER, seq}`, posted in its turn among the
    session's sends (`turn`), carrying the op, under which the child keeps
    the answer (the trace a restart reads), and the launch it was sealed
    for. The stream is subscribed before the post, so the key's `delivered`
    outcome cannot pass unseen: `{entered, uuid}`, or failed
    `refused-delivery` with the bridge's reason, waited for SEND_WAIT_S;
    past that, `{submitted: true}`. The text is never logged."""
    key = {"writer": SEND_WRITER, "seq": seq}
    stream = DeliveryStream(path)
    try:
        with turn:
            out, _ = command(path, {"op": "deliver", "key": key, "text": text, "rpc": op, **fence(launch)})
        taken = delivery_taken(out, seq)
        if taken is not None:
            return taken
        e = stream.outcome(seq, time.monotonic() + SEND_WAIT_S)
    finally:
        stream.close()
    if e is not None and e.get("outcome") == "entered":
        return done({"entered": True, "uuid": e.get("uuid")})
    if e is not None:
        return delivery_refused(e, out)
    return delivery_answered(out, sid, seq)


def delivery_refused(e, out):
    """A send the session reported refused: it did not enter, unless the
    mod's own call broke (`unconfirmed`), when its row may be in. A mod that
    does not say which (`out`, its answer to the deliver, is not `coded`) may
    mean either by a refusal without a code."""
    code = e.get("code") if e.get("code") is not None or out.get("coded") is True else UNCONFIRMED
    return failed(UNCONFIRMED if code == UNCONFIRMED else "refused-delivery",
                  str(e.get("reason") or "the session did not take it"))


def delivery_taken(out, seq):
    """The bridge's answer to a send's `deliver` when it ends the send: its
    refusal, or a `duplicate`, which for a key never posted before means
    the bridge's mark is past it and nothing entered; None once it took
    the key (`submitted`)."""
    if not out.get("ok"):
        return refused_op(out)
    r = out.get("result") or {}
    if r.get("duplicate") is True:
        return failed("duplicate", "the session's bridge had already taken a delivery at or past %s:%d: this send "
                                   "did not enter" % (SEND_WRITER, seq))
    if r.get("submitted") is not True:
        return failed(UNCONFIRMED, "the session's bridge did not say it took the send")
    return None


def delivery_answered(out, sid, seq):
    """A send's outcome without its stream (past SEND_WAIT_S, or read back
    after a stop from the answer the child kept): as the bridge answered
    the `deliver`, else the fate the child kept for its key, else
    `{submitted: true}`."""
    taken = delivery_taken(out, seq)
    if taken is not None:
        return taken
    return delivery_fate(out, bridge.load_kept(sid), seq) or done({"submitted": True})


def delivery_fate(out, kept, seq):
    """The bridge's last word on a send's key, as its child keeps it
    (bridge.load_kept): refused, or entered; None where it kept none."""
    key = {"writer": SEND_WRITER, "seq": seq}
    for r in kept.get("refused") or []:
        if r["key"] == key:
            return delivery_refused(r, out)
    for r in kept.get("entered") or []:
        if r["key"] == key:
            return done({"entered": True, "uuid": r["uuid"]})
    return None


def send_since(op, e, view):
    """A query's answer (`view`) of the ledger's entry `e`, with a send its
    session took answered by the session's last word on it: one left
    `submitted`, and one that had entered, whose row an Esc may have rewound
    past (bridge._refused). As it was where the child kept nothing of it, or
    is an older one, which keeps none that entered."""
    if (view.get("outcome") or {}).get("state") != "done" or e.get("rpc") not in ("send", WAKING) \
            or (e.get("rpc") == WAKING and not e.get("posting")) \
            or type(e.get("send_seq")) is not int:
        return view
    kept = bridge.load_kept(e["session"])
    fate = delivery_fate((kept.get("rpcs") or {}).get(op) or {}, kept, e["send_seq"])
    return view if fate is None else {**view, "outcome": fate}


class DeliveryStream:
    """The bridge's stream, read for one send's `delivered` outcome. A
    stream that cannot be had, or ends (a module reload, a gap), is
    subscribed again until the deadline; an outcome that came between two
    subscriptions is then not seen, and the send answers without it."""

    def __init__(self, path):
        self.path = path
        self.sock = self.r = None
        self.open()

    def open(self, timeout=SNAPSHOT_TIMEOUT):
        self.close()
        c = bridge._UnixConnection(self.path, timeout)
        try:
            c.request("GET", "/events")
            sock = c.sock   # a close-delimited stream: the connection lets go of it once the response begins
            r = c.getresponse()
            if r.status != 200:
                raise OSError("the bridge answered %d" % r.status)
            snap = json.loads(r.readline())
            if not isinstance(snap, dict) or snap.get("type") != "snapshot":
                raise ValueError("the bridge's stream began without a snapshot")
        except (OSError, http.client.HTTPException, ValueError):
            c.close()
            return
        self.sock, self.r = sock, r

    def outcome(self, seq, deadline):
        """The `delivered` event naming the send's key, `entered` or
        `refused`, by `deadline` (monotonic s), or None."""
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            if self.r is None:
                time.sleep(min(left, 0.25))
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                self.open(left)   # the snapshot is read within what the send has left
                continue
            try:
                self.sock.settimeout(left)
                line = self.r.readline()
            except (OSError, http.client.HTTPException):
                line = b""   # timed out at the deadline, or the stream broke
            if not line:
                self.close()
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get("type") == "delivered" and e.get("outcome") in ("entered", "refused") \
                    and e.get("key") == {"writer": SEND_WRITER, "seq": seq}:
                return e

    def close(self):
        if self.r is not None:
            self.r.close()
            self.sock.close()
        self.sock = self.r = None


def refused_op(out):
    """An op the bridge refused, as the RPC's failure: an observer's refusal
    is `lane-b`, and a call of its mod's that broke `unconfirmed`, as
    `command()` answers them live, so a kept answer read back after a restart
    (`trace`, `reconcile`) reads the same (ticket 11b); any other code is the
    message's first word, its reason after."""
    code = out.get("code")
    if code in (LANE_B, UNCONFIRMED):
        return failed(code, refusal(out))
    return failed("failed", "%s: %s" % (code, refusal(out)) if isinstance(code, str) and code else refusal(out))


def commanded(out):
    """A desk command's outcome from the bridge's answer to it (DX6): queued,
    or the bridge's refusal."""
    if out.get("ok"):
        r = out.get("result") or {}
        return done({"queued": r.get("queued") is True, "route": r.get("route"), "id": r.get("id")})
    return refused_op(out)


def started(out):
    """A side question's outcome from the bridge's answer to it (DX6 `btw`):
    started, or the bridge's refusal (`nothing-to-fork`)."""
    if out.get("ok"):
        return done({"started": True, "id": (out.get("result") or {}).get("id")})
    return refused_op(out)


def interrupt(path, launch=None, turn=None):
    """The interrupt as a bridge command saying it came from the desk, which
    the record the mod leaves the model names; `turn`, the turn the person
    was shown, which the mod compares with its own directly before the abort
    (`turn-ended`: nothing was aborted). Any other refusal is the engine's of
    the abort itself: nothing was aborted either."""
    out, _ = command(path, {"op": "interrupt", "from": "desk", **({"turn": turn} if turn is not None else {}),
                            **fence(launch)})
    if not out.get("ok"):
        raise Refused(TURN_ENDED if out.get("code") == TURN_ENDED else "failed", refusal(out))
    r = out.get("result") or {}
    return done({"turnId": r.get("turnId"), "stopped": list(r.get("stopped") or []),
                 "running": list(r.get("running") or [])})


def resolve_agent(path, ref):
    """The id of the running agent `ref` names in the session's subagent tree,
    as its bridge's child keeps it (GET /agents): an id the tree holds first,
    else the name of exactly one running agent. Refused `unknown-agent` when
    none runs by it, `ambiguous-agent` when two running agents share the name."""
    try:
        code, body = bridge.request(path, "GET", "/agents", timeout=3)
    except (OSError, http.client.HTTPException) as e:
        raise Refused("failed", "the session's bridge did not say which agents run (%s): nothing ran" % unanswered(e))
    if code != 200 or not isinstance(body, dict) or not isinstance(body.get("agents"), list):
        raise Refused("failed", "the session's bridge did not say which agents run (HTTP %s): nothing ran" % code)
    agents = [a for a in body["agents"] if isinstance(a, dict) and isinstance(a.get("agentId"), str)]
    by_id = next((a for a in agents if a["agentId"] == ref), None)
    if by_id is not None:
        if by_id.get("running") is True:
            return ref
        raise Refused("unknown-agent", "agent %s is not running" % ref)
    named = [a["agentId"] for a in agents if a.get("running") is True and a.get("name") == ref]
    if len(named) > 1:
        raise Refused("ambiguous-agent", "%d running agents are named %s (%s): name one by its id"
                      % (len(named), ref, ", ".join(named)))
    if not named:
        raise Refused("unknown-agent", "the session's subagent tree holds no running agent by the id or name %s" % ref)
    return named[0]


def stop_agent(path, ref, agent, op, launch=None):
    """One subagent stopped through the session's bridge, which stops the
    agent the tree resolved `ref` to (`agent`, refused if it no longer runs),
    runs TaskStop and leaves the parent its note (DX5 `stop-agent`),
    carrying the RPC's op, under which the bridge's child keeps the
    answer. The agent's end reaches browsers in the subagent tree."""
    out, _ = command(path, {"op": "stop-agent", "agentId": ref, "resolvedAgentId": agent, "from": "desk", "rpc": op,
                            **fence(launch)})
    return agent_stopped(out)


def agent_stopped(out):
    """A stop-agent's outcome from the bridge's answer (DX6): the spelling
    asked, the id a name resolved to, and why the parent's note was not
    kept if it was not; or the bridge's refusal."""
    if not out.get("ok"):
        return refused_op(vouched(out))
    r = out.get("result") or {}
    extra = {k: r[k] for k in ("resolvedAgentId", "noteError") if isinstance(r.get(k), str) and r[k]}
    return done({"agentId": r.get("agentId"), "accepted": True, **extra})


def tell(path, ref, agent, text, op, launch=None):
    """A message to one subagent through the session's bridge, which sends
    it with the engine's own delivery to the agent the tree resolved `ref`
    to (DX5 `tell`), carrying the RPC's op."""
    out, _ = command(path, {"op": "tell", "agentId": ref, "resolvedAgentId": agent, "text": text, "rpc": op,
                            **fence(launch)})
    return told(out)


def told(out):
    """A tell's outcome from the bridge's answer (DX6): sent, once the
    message is in the agent's queue; or the bridge's refusal."""
    return done({"sent": True}) if out.get("ok") else refused_op(vouched(out))


def media_held(out, claim):
    """An upload's outcome from the bridge's answer (DX6 `media`): queued once
    the bridge holds it (one it already held counts), its root and files as
    the claim keeps them; or the bridge's refusal."""
    if not out.get("ok"):
        return refused_op(out)
    r = out.get("result") or {}
    if not (r.get("queued") is True or r.get("duplicate") is True) or not isinstance(claim.get("media_root"), str):
        return failed(UNCONFIRMED, "the bridge did not say it holds the upload")
    return done({"queued": True, "upload": r.get("upload"), "intake": "native-read", "root": claim["media_root"],
                 "paths": list(claim.get("media_paths") or [])})


def bridge_snapshot(path):
    """The first line of the bridge's DX5 stream: its snapshot, which
    carries the child's in-memory `override` as the mod last said it.
    Raises OSError (or ValueError) when it cannot be had."""
    c = bridge._UnixConnection(path, SNAPSHOT_TIMEOUT)
    try:
        c.request("GET", "/events")
        r = c.getresponse()
        if r.status != 200:
            raise OSError("the bridge answered %d" % r.status)
        snap = json.loads(r.readline())
        if not isinstance(snap, dict) or snap.get("type") != "snapshot":
            raise ValueError("the bridge's stream began without a snapshot")
        return snap
    finally:
        c.close()


def model(path, sid, args, lock, launch=None):
    """The mod replaces model and effort together, so a change naming one
    keeps the other as the session's bridge holds it now: read live from
    the child (its snapshot's `override`, what every writer's `model` event
    left, the owner's `sminos model` included), never from its kept file,
    whose write can fail (DX5). The read and the command are one step per
    session, so two partial changes at once take turns. A live read that
    fails refuses the change; a change naming both reads nothing."""
    with lock:
        body = {"op": "model", "model": args.get("model"), "effort": args.get("effort"), **fence(launch)}
        if "model" not in args or "effort" not in args:
            try:
                live = bridge_snapshot(path).get("override") or {}
            except (OSError, ValueError, http.client.HTTPException) as e:
                raise Refused("failed", "the model and effort in force could not be read from the session's "
                                        "bridge (%s): name both, or try again" % e)
            for k in ("model", "effort"):
                if k not in args:
                    body[k] = live.get(k)
        out, _ = command(path, body)
        if not out.get("ok"):
            raise Refused("failed", refusal(out))
        r = out.get("result") or {}
        return done({"model": r.get("model"), "effort": r.get("effort")})


def decide(path, rid, body):
    """A pending request's decision, by the member (DX5's decision route):
    taken; `not-pending` with the bridge's reason (another side won, the
    terminal answered, a background window closed); `digest-mismatch` when
    the raise it names is not the one pending; `unconfirmed` when the bridge
    was asked and did not say."""
    try:
        status, out = bridge.request(path, "POST", "/requests/%s/decision" % urllib.parse.quote(rid, safe=""), body,
                                     timeout=DECISION_TIMEOUT)
    except bridge.Unreached as e:
        raise Refused("failed", "the session's bridge went away before the decision reached it: %s" % e)
    except (OSError, http.client.HTTPException) as e:
        raise Refused(UNCONFIRMED, "the session's bridge gave no answer (%s): it may have taken it" % unanswered(e))
    out = out if isinstance(out, dict) else {}
    if status == 200:
        return done({})
    if status == 409 and out.get("code") == LANE_B:
        raise Refused(LANE_B, str(out.get("error") or "MAWS controls this session"))
    if status == 409 and out.get("code") == LAUNCH:
        raise Refused(LAUNCH, str(out.get("error") or "sealed for another launch of the session"))
    if status == 409 and out.get("code") == bridge.APPEARANCE:
        raise Refused("digest-mismatch", str(out.get("error") or RAISED_AGAIN))
    if status == 400:
        raise Refused("bad-shape", str(out.get("error")))
    if status in (404, 409, 410):
        s = out.get("settled") if isinstance(out.get("settled"), dict) else None
        raise Refused("not-pending", "already settled: %s by %s" % (s.get("outcome"), s.get("by")) if s
                      else str(out.get("error") or "not pending"), **(who_won(out) if status != 404 else {}))
    raise Refused(broke(status), "the bridge answered %d: %s" % (status, out.get("error")))


def verb_env(member=None, proof=None):
    """The daemon's environment for a `sminos` verb, as the operator's: never
    a session's (a CLAUDE_CODE_SESSION_ID would make the verb a member's).
    With `member`, the verb's lifecycle events name the desk member it acts
    for as `by` (composite 21c32db7); with `proof`, a desk spawn's signed
    action (RL10), its canonical JSON goes to the verb as SMINOS_DESK_PROOF,
    which the new session's record keeps as its ownersProof (O12 M7)."""
    env = dict(os.environ)
    env.pop("CLAUDE_CODE_SESSION_ID", None)
    env.pop(sminos.DESK_MEMBER_ENV, None)
    env.pop(PROOF_ENV, None)
    if member:
        env[sminos.DESK_MEMBER_ENV] = member
    if proof is not None:
        env[PROOF_ENV] = json.dumps(proof, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return env


def run_verb(argv, cwd, timeout, member=None, proof=None):
    """(exit code, stdout, stderr) of a `sminos` verb, run in `cwd` unless
    this process may not look there (sminos.read_refused): a verb started
    inside a protected folder would read it on this process's behalf, so it
    runs in $SMINOS_HOME instead. One that ran out of its time may have done
    its work: `unconfirmed`."""
    if cwd and sminos.read_refused(cwd):
        cwd = sminos.root()
    try:
        p = subprocess.run(SMINOS_CLI + argv, cwd=cwd, env=verb_env(member, proof), stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Refused(UNCONFIRMED, "sminos %s did not finish within %d s" % (argv[0], timeout))
    except OSError as e:
        raise Refused("failed", "sminos %s could not be started: %s" % (argv[0], e))
    return p.returncode, p.stdout, p.stderr


def last_line(text):
    lines = [x for x in (text or "").strip().splitlines() if x.strip()]
    return lines[-1] if lines else ""


def spawn(args, op, checkout, member, proof=None):
    """`sminos spawn` into the checkout, the RPC's op stamped on the seat's
    record from its first write (`rpc_nonce`), the brief as its in-charge
    line; a remote spawn's `proof` handed to the verb (verb_env). However the
    verb ended, a seat with the op is what it did; with none, a launch that
    began and was not refused (EXIT_UNCONFIRMED, a verb killed or out of
    time, an end naming no session) is `unconfirmed`."""
    alias = alias_for(op)
    argv = ["spawn", "--cwd=" + checkout, "--brief=" + args["brief"], "--permission-mode=" + args["permission_mode"],
            "--stamp=rpc_nonce=" + op]
    for flag in ("worktree", "model", "effort"):
        if args.get(flag):
            argv.append("--%s=%s" % (flag, args[flag]))
    try:
        rc, out, err = run_verb(argv + ["--", alias, SPAWN_TASK], checkout, SPAWN_TIMEOUT, member, proof)
    except Refused as e:
        found = spawned(op) if e.outcome["error"]["code"] == UNCONFIRMED else None
        if found is None:
            raise
        return found
    found = spawned(op)
    if found is not None:
        return found
    m = SEAT_RE.search(out) if rc == 0 else None
    if m and sminos.UUID_RE.fullmatch(m.group(1)):
        return done({"session": m.group(1), "alias": alias})
    if rc == 0:
        raise Refused(UNCONFIRMED, "sminos spawn named no session: %s" % last_line(out))
    raise Refused(UNCONFIRMED if rc < 0 or rc == sminos.EXIT_UNCONFIRMED else "failed",
                  last_line(err) or "sminos spawn exited %d" % rc)


def spawned(op):
    """The outcome a seat stamped with this op stands for, or None when
    there is none yet: no seat, or a provisional one still waiting for the
    harness to name its session (spawn_fresh polls for the uuid after the
    launch). A launch spawn_fresh gave up on (`status` error) began a job
    whose session it could not name: `unconfirmed`. Seat records are read
    from their files, no cache."""
    for s in sminos.seats():
        if s.get("rpc_nonce") == op:
            if s["current"] and sminos.UUID_RE.fullmatch(s["current"]):
                return done({"session": s["current"], "alias": s["alias"]})
            if s["status"] == "error":
                return failed(UNCONFIRMED, "the spawn's session was not named in time (seat %s)" % s["seat_id"])
            return None
    return None


# ------------------------------------------------------------- traces


# The RPCs whose answer the bridge's child keeps under the op, each with how that answer reads as the outcome.
KEPT_READERS = {"steer": steered, "command": commanded, "btw": started, "stop-agent": agent_stopped, "tell": told}


def trace(op, e):
    """(the outcome a claim's trace shows, or None; how long after its claim
    a trace may still appear)."""
    if e.get("rpc") == "spawn":
        return spawned(op), SPAWN_TRACE_S
    if e.get("rpc") == "peer.spawn":
        return peer_spawned(op, e), SPAWN_TRACE_S
    if e.get("rpc") == "peer.stop":
        return peer_stopped(op, e), STEER_TRACE_S
    if e.get("rpc") == "media" and e.get("session"):
        answered = (bridge.load_kept(e["session"]).get("rpcs") or {}).get(op)
        return (media_held(answered, e) if isinstance(answered, dict) else None), STEER_TRACE_S
    if e.get("rpc") == WAKING and not e.get("posting"):
        return done({"step": "undelivered", "why": "busy"}), 0
    if e.get("rpc") in ("send", WAKING) and e.get("session"):
        answered = (bridge.load_kept(e["session"]).get("rpcs") or {}).get(op)
        seq = e.get("send_seq")
        outcome = delivery_answered(answered, e["session"], seq) if isinstance(answered, dict) and type(seq) is int \
            else None
        return outcome, STEER_TRACE_S
    if e.get("rpc") in KEPT_READERS and e.get("session"):
        answered = (bridge.load_kept(e["session"]).get("rpcs") or {}).get(op)
        read = KEPT_READERS[e["rpc"]]
        outcome = read(answered) if isinstance(answered, dict) else None
        return outcome, STEER_TRACE_S
    return None, 0


# ------------------------------------------------------------- the CLI


def cmd_rpc_query(a):
    """`sminos rpc-query [--created T] -- <op>`: the ledger file's view of an op,
    for diagnosis, as JSON (ledger_view, its entry beside it). It reads the
    file alone: `flight` is the daemon's, so an op a worker holds before its
    claim is written reads `not-received` here where the daemon's `query`
    answers `in-progress`, and the output says so. It never tombstones.
    Exits 1 when the ledger cannot be read (`unavailable`)."""
    born = None
    if a.created is not None:
        born = created_at(a.created)
        if born is None:
            sminos.die("--created is the op's opCreated, an ISO 8601 UTC time (2026-10-27T09:00:00.000Z)")
    path = os.path.join(sminos.root(), "daemon", LEDGER_FILE)
    note = ("read from %s alone, without the daemon's in-flight set: an op a worker holds before its claim is "
            "written reads not-received here, and in-progress to the daemon" % path)
    try:
        entry = read_ledger(path).get(a.op)
    except (OSError, ValueError) as e:
        print(json.dumps({"op": a.op, "state": "unavailable", "error": str(e) or type(e).__name__, "note": note},
                         indent=2))
        sys.exit(1)
    view = ledger_view(entry, False, born, time.time())
    print(json.dumps({"op": a.op, **view, **({"entry": entry} if entry is not None else {}), "note": note}, indent=2))
