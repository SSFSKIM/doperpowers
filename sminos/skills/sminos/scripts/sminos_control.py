"""The control verbs and a delivery's last hop (DC2 M2, contract DX5).

`sminos steer|interrupt|stop|model|compact|read|command <member>` act on a
session through its bridge: a command on the session's endpoint
(sminos_bridge), answered by the bridge mod. A session with no bridge falls
back as the desk's design (§5) has it: a steer to a --bg job goes through the
engine supervisor's `reply`, to a terminal session as a cross-session frame on
its inbox; the others need the bridge and are refused, saying so. `read` and
`command` are the desk's ops (the desk control surface, DX5) from a shell, so
they can be driven without the hub.

`push_live` is a delivery's last hop to a live session, for the log's
delivery and `send` alike. A peer's event (any but the owner's, S.owner_event)
is the inbox frame: the engine delivers it as a message from another Claude
session, never as its user's words. The owner's goes through the bridge,
which submits the text as the human's words, keyed by the log event and its
project (a key it has already submitted is dropped); else, to a --bg job, the
supervisor's `reply` (human-origin input); else the inbox frame. Each path
carries the same frame text, so the model reads the same addressing. A
session the human stopped (Esc) refuses the bridge's prompt; its bridge then
puts the owner's event in as a row and wakes the session through its inbox
with a frame of its own, so the owner's words never go as a peer message.
"""

import contextlib
import hashlib
import http.client
import json
import os
import queue
import re
import socket
import threading
import time

import sminos as S
import sminos_bridge as B

COMMAND_WAIT_MS = 10000     # the mod answers these at once; this bounds a session gone quiet
COMPACT_WAIT_S = 300        # an idle compaction runs about 20 s; its outcome is waited for this long
RAN_WAIT_S = 300            # a command queued behind a turn runs when it ends; its outcome is waited for this long
SETTLE_WAIT_S = 30          # a decision taken is settled within seconds (a background window's at its deadline)
FIRST_WAIT_S = 8            # a subscription's snapshot: the child holds it up to 5 s for the mod's first resync
SUPERVISOR_TIMEOUT = 5      # the engine's own control client waits 5 s
SHORT_RE = re.compile(r"^[a-f0-9]{8}$")
KEY_RE = re.compile(r"^[0-9a-f]{32}$")
EFFORTS = ("low", "medium", "high", "xhigh", "max")


class Unanswered(Exception):
    """A command reached the endpoint and no answer came back: it may have
    reached the mod."""


# ------------------------------------------------------------------ the bridge


def post_command(path, body, wait_ms=COMMAND_WAIT_MS):
    """One command on a session's endpoint, waiting for the mod's answer:
    (status, body). None when no bridge listens there (a stale socket file is
    removed). Unanswered when the request went and no answer came."""
    c = B._UnixConnection(path, timeout=wait_ms / 1000.0 + 5)
    try:
        try:
            c.connect()
        except OSError:
            B.remove_stale(path)
            return None
        try:
            c.request("POST", "/command?wait=%d" % wait_ms, body=json.dumps(body).encode(),
                      headers={"content-type": "application/json"})
            r = c.getresponse()
            text = r.read().decode()
        except (OSError, http.client.HTTPException) as e:
            raise Unanswered(str(e) or type(e).__name__)
        try:
            return r.status, (json.loads(text) if text else None)
        except ValueError:
            return r.status, None
    finally:
        c.close()


MOVE_AGAIN = 5.0   # s after which what a session at rest for its move did not take is offered again


def _held_by_move(session, out):
    """S.PushHeld where a bridge took nothing because its session stands still for a move, or its agents are being
    brought back after one (the mod's `moving`): owed as it was, by this route, and offered again soon. No other
    route: it would reach the same session, or main for a subagent that is about to be there."""
    if isinstance(out, dict) and not out.get("ok") and out.get("code") == "moving":
        S.due_at(time.time() + MOVE_AGAIN, "what session %s is owed after its move" % session[:8])
        raise S.PushHeld("session %s takes nothing in yet: %s" % (session[:8], out.get("error")), hold="move")


def deliver(session, project, event, text, thread=None, fallback=True):
    """The bridge's submission of a log event of the project `project` (its
    id): True once submitted (or found already submitted), None when the
    session has no bridge, False when the bridge refused it (nothing was
    submitted). Raises SendFailed("after") when the bridge took it and gave no
    answer: it may have been submitted. The key names the project, since
    every project numbers a writer's events on its own. A duplicate is taken
    as delivered, since it was submitted before, but said: were it not, the
    event would be lost with no other trace. In a channel's log (`thread`,
    CH2's M3) the key's scope is the channel and the thread it is owed to,
    `<channel id>#<thread id>` in its `project`: the channel numbers a
    writer's events once for every thread, and a session may serve one
    thread, then another. A bridge takes `project` as an opaque scope (its
    mark `<project>/<writer>`, its refusals' key, the child's kept marks),
    so every bridge a running session has loaded keeps the threads apart
    (`#` is in no project's or channel's id). `fallback`: whether a refused
    text goes on as an inbox frame, as the warning says (a reply's does not)."""
    scope = project if thread is None else "%s#%s" % (project, thread)
    body = {"op": "deliver", "key": {"project": scope, "writer": S.position(event), "seq": event["seq"]}, "text": text}
    try:
        r = post_command(B.endpoint(session), body)
    except Unanswered as e:
        raise S.SendFailed("after", "the bridge gave no answer: %s" % e)
    if r is None:
        return None
    status, out = r
    if status == 200 and isinstance(out, dict) and out.get("ok"):
        if (out.get("result") or {}).get("duplicate"):
            line = "the bridge of session %s took %s as already delivered" % (session, S.event_ref(event))
            S.warn(line)
            S.daemon_log(line)
        return True
    if status == 504:
        raise S.SendFailed("after", "the bridge's session did not answer")
    _held_by_move(session, out)
    error = out.get("error") if isinstance(out, dict) else None
    S.warn("the bridge of session %s refused a delivery (%s); %s" % (
        session[:8], error or status, "it goes as an inbox frame" if fallback else "nothing else carries it"))
    return False


# ------------------------------------------------------------------ the engine supervisor


def supervisor_socket(cfg):
    """The engine supervisor's control socket for the config dir `cfg` (a
    session's: sminos.session_config_dir): /tmp/cc-daemon-<uid>/<sha256 of
    the config dir's absolute path, first 8>/control.sock."""
    return os.path.join("/tmp", "cc-daemon-%d" % os.getuid(),
                        hashlib.sha256(os.path.abspath(cfg).encode()).hexdigest()[:8], "control.sock")


def supervisor_key(cfg):
    try:
        with open(os.path.join(cfg, "daemon", "control.key")) as f:
            key = f.read().strip()
    except OSError:
        return ""
    return key if KEY_RE.fullmatch(key) else ""


def bg_job(peer):
    """The --bg job a live session runs as (its 8-hex short), or ""."""
    short = str((peer or {}).get("jobId") or "")
    return short if (peer or {}).get("kind") == "bg" and SHORT_RE.fullmatch(short) else ""


def supervisor_reply(short, text, session=""):
    """The supervisor's `reply` to a --bg job: queued input of human origin,
    read at the job's next step, through the supervisor of the config dir
    the job's session runs under. `nextTurn` keeps it from answering a question
    dialog that happens to be open. True when the supervisor took it, else
    why not (nothing reached the job). Raises SendFailed("after") when the
    request went and no answer came."""
    cfg = S.session_config_dir(session)
    key = supervisor_key(cfg)
    if not key:
        return "no supervisor control key"
    req = {"proto": 1, "op": "reply", "short": short, "text": text, "auth": key, "nextTurn": True}
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(SUPERVISOR_TIMEOUT)
    try:
        try:
            s.connect(supervisor_socket(cfg))
            s.sendall((json.dumps(req) + "\n").encode())
        except OSError as e:
            return "no supervisor took it (%s)" % e
        data = b""
        try:
            while not data.endswith(b"\n"):
                piece = s.recv(65536)
                if not piece:
                    break
                data += piece
        except OSError as e:
            raise S.SendFailed("after", "the supervisor gave no answer (%s)" % e)
    finally:
        s.close()
    try:
        answer = json.loads(data.decode())
    except ValueError:
        raise S.SendFailed("after", "the supervisor's answer was not JSON")
    if isinstance(answer, dict) and answer.get("ok"):
        return True
    answer = answer if isinstance(answer, dict) else {}
    return "%s: %s" % (answer.get("code"), answer.get("error"))


# ------------------------------------------------------------------ delivery


def push_live(peer, session, text, event=None, project=None, words=None, marker=None, carried=None, thread=None):
    """A delivery's last hop to a live session, `event` the last log event the
    text carries (None for a frame no log holds; every event of one push is
    one writer's, so one side's) and `project` the project whose log holds it
    (its id alone suffices for routes without a peer-tell fence).
    Only a person's words take the owner's bridge route or the supervisor,
    the human's channels; a peer's is the inbox frame, named by its sender
    and closed by how to answer it (S.reply_line). What is a person's words
    is `words`, the endpoint's verdict (O12 M6: True its words, False a
    peer's); without one, the writer decides (S.owner_event) — on a machine
    not cut over, or for a frame no log holds. On a cut-over machine nothing
    decides a person's words but the verdict: a log-backed `human` event
    with none raises SendFailed("before"), nothing pushed. Raises SendFailed
    as send_frame does: "before" when nothing reached the session, "after"
    when it may have.

    A log-backed delivery is a handoff to the session's process, whose
    delivery mode decides it (O12 M4b, sminos_holder_deliveries): `legacy`
    (or no record, which records `legacy` first) takes it as above; a
    `gate` process takes it only with its receipt's `marker` (the line
    naming the receipt and attempt its caller prepared under the session's
    delivery lock, S.holder_carry), which goes straight to the inbox as the
    text's first line — a lane B observer's bridge refuses every `deliver` (M3), and the
    verdict was applied when the receipt was prepared — and anything else
    raises SendFailed("before"), nothing handed off. (A peer record naming
    no pid names no process to hold a mode; every live one names one.)

    Message reach (P5 O18 D8): on a machine whose endpoint decides it, each
    log event the text carries (`carried`, every event of a batch; `[event]`
    by default) that goes as a peer frame must be one the uplink holds the
    endpoint's `deliver` for (S.ReachGate), else S.ReachHeld — a
    SendFailed("before") — is raised before anything is handed over.

    Then the peer is bound to its recipient (S.bound_peer: the session, the
    pid and the socket read afresh together, and the process the caller
    looked at), and every route below goes through that peer, bound again
    before each route that follows a declined bridge (the supervisor, the
    inbox frame);
    S.PushHeld when the session is held or another process runs it,
    SendFailed("before") when none does. `thread`: a channel's event's
    thread, for the bridge's key (deliver).

    A reply's event (S.reply_event, the words door's: H6's G13) goes by three
    routes and no other, each hand-over of its text marked first by the one
    delivery under way (S.hand_over, which raises SendFailed("before") for a
    push no delivery marks): under a receipt; `words` through the bridge
    alone, a decline or no bridge raising SendFailed("before"); `peer` as the
    inbox frame. With no verdict, on any machine, nothing is pushed."""
    S.reach_hold(getattr(project, "id", project), session, [event] if carried is None else carried, words)
    peer = S.bound_peer(peer, session)
    # The first push after a wake carries sminos's line (T2's §2, §4), put in before a route is chosen as the text's
    # last paragraph, one empty line after its last frame: a frame's header stays the text's first line (a receipt's
    # marker before it), and on the inbox the reply line alone follows the line. Removed once this push was made,
    # only while it is still that wake's.
    # A reply's event (S.reply_event) closes with the note of when it was written (S.reply_note), the same paragraph
    # on every route and on a receipt's pointer: alone, or after the wake's line in that line's own paragraph.
    line = S.wake_line_for(peer, session)
    said = S.wake_module().line_text(line[1]) if line is not None else None
    if event is not None and S.reply_event(event):
        said = S.reply_note(event, said)
    if said is not None and event is not None and S.reply_event(event):
        text = "%s\n\n%s" % (text, said)   # the owner's text left as given (G10)
    elif said is not None:
        text = "%s\n\n%s" % (text.rstrip("\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"), said)
    uncertain = None
    try:
        _routes(peer, session, text, event, project, words, marker, **({} if thread is None else {"thread": thread}),
                **({} if carried is None else {"carried": carried}))
    except S.SendFailed as err:
        if err.phase != "after":
            raise
        uncertain = err
    # A receipt is proved only by its admission. Plain pushes, including
    # a whole batch, leave one note before any position can be settled.
    if event is not None and not S.reply_event(event) and not S.agent_of(event, session):
        if marker is None and isinstance(project, S.Project):
            S.sibling_module("sminos_handoff").note(project, session, carried or [event], uncertain is not None)
        if S.moving_to(session):
            if marker is None and isinstance(project, S.Project):
                first = (carried or [event])[0]
                S.delivered_handoff_clear(project, thread or session, S.position(first), first["seq"])   # the move's to tell
            raise S.PushHeld("session %s went on in a background job during delivery" % session[:8])
    if uncertain is not None:
        raise uncertain
    if line is not None:
        S.wake_line_pushed(line[0], session, line[1])


def _routes(peer, session, text, event, project, words, marker, thread=None, carried=None):
    """push_live's routes, the peer bound: a receipt's marker to the inbox;
    a person's words through the bridge, then the supervisor; else the inbox
    frame. A machine's notice (S.notice_of) is nobody's words: the inbox
    frame (or the queue of the subagent it names) from its S.notice_sender, whatever the verdict (X8), so that a
    verdict of `words`, which the VM's own endpoint gives for the VM's own
    line, never puts it before a session as its human's prompt. A reply's
    event goes by G13's routes alone (push_live's last paragraph)."""
    log_project = project if isinstance(project, S.Project) else None
    if log_project is not None:
        project = log_project.id
    reply = event is not None and S.reply_event(event)
    if marker is not None:
        if reply:
            S.hand_over(project, session, event, "receipt", "wake" if marker.endswith(" wake]") else "full")
            # The mark's syncs can take long enough for a `/clear` to move the same pid and socket to another
            # session: the recipient is bound again between the mark and the write.
            peer = S.bound_peer(peer, session)
        text = "%s\n%s" % (marker, text)
    else:
        if reply and words is None:
            raise S.SendFailed("before", "%s is a reply: only the endpoint's word delivers it" % S.event_ref(event))
        if words is None and event is not None and event.get("kind") == "human" \
                and S.sibling_module("sminos_rl10").cut_over():
            raise S.SendFailed("before", "%s is a person's words on a machine cut over to its endpoint: only its "
                               "verdict delivers them" % S.event_ref(event))
        if event is not None and peer.get("pid") is not None:
            mode = S.holder_module().handoff(peer.get("pid"), session)
            if mode != "legacy":
                raise S.SendFailed("before", "session %s's process takes %s only with a receipt (%s)" % (
                    session[:8], S.event_ref(event), mode))
        if reply:
            S.hand_over(project, session, event, "bridge" if words else "inbox")
            if words:
                if deliver(session, project, event, text, fallback=False):
                    return
                raise S.SendFailed("before", "session %s's bridge did not take %s, and a reply goes as the "
                                   "owner's by the bridge alone" % (session[:8], S.event_ref(event)))
            peer = S.bound_peer(peer, session)   # bound again past the mark's syncs, as under a receipt
        notice = event is not None and S.notice_of(event)
        owner = not reply and not notice and (words if words is not None else event is not None
                                              and S.owner_event(event))
        if owner and deliver(session, project, event, text, **({} if thread is None else {"thread": thread})):
            return
        # The bridge declined, which can take seconds: each route after it is bound again, so a `/clear` meanwhile
        # (the same pid, job and socket, another session) is no route for this session's text.
        if owner:
            peer = S.bound_peer(peer, session)
        if owner and bg_job(peer):
            took = supervisor_reply(bg_job(peer), text, session)
            if took is True:
                return
            peer = S.bound_peer(peer, session)
    sender = "" if event is None else S.notice_sender(event) if S.notice_of(event) else \
        S.reply_sender(event, words) if reply else str(event.get("via") or event.get("from") or "")
    # from_project arrives in synced events and lands in a shell argument: only an id-shaped one is used
    origin = event.get("from_project") if event is not None else None
    origin = origin if isinstance(origin, str) and S.valid_name(origin) else None
    from_agent = S.from_agent_of(event) if event is not None and not reply and not S.notice_of(event) else ""
    writer = S.writer_session(event["writer"]) if event is not None else ""
    # A SpawnThread outcome event (SPAWN_MARK) is the session's own, told to its own loop: nobody to reply to.
    told = event is not None and bool(event.get(S.SPAWN_MARK))
    member_reply = origin is None and event is not None and S.is_channel_id(project)
    agent = "" if event is None or reply else S.agent_of(event, session)
    notice = bool(agent) and bool(S.notice_of(event))   # one names a subagent alone: the Task Board's, of an asker
    #                                                     that lives here since a move (sminos.board_notice_event)
    if agent and marker is None and (notice or not (words if words is not None else S.owner_event(event))):
        # A peer's message for a subagent of this session (Phase 2 C3): into that subagent's queue through
        # the bridge's `peer-tell` with durable pre-handoff crash fence; definite non-delivery clears the
        # fence and falls back to the main loop, labelled.
        reply_log = project if member_reply else origin or project
        if told or notice:
            into = S.agent_body(text, agent)
        elif writer == session and not from_agent:
            into = "%s\n%s" % (S.agent_body(text, agent), S.OWN_MAIN_REPLY)
        else:
            into = "%s\n%s" % (S.agent_body(text, agent), S.subagent_reply_line(writer, str(reply_log or ""), from_agent))
        took = deliver_agent(session, agent, into, project=log_project, event=event, thread=thread)
        if took is True:
            S.agent_path(event, session, "")
            return
        S.agent_path(event, session, took)
        peer = S.bound_peer(peer, session)
    # Held back while the session reads nothing (its PushHeld), else noted until it is seen to arrive. A receipt's
    # delivery is settled by its own admission.
    handover = S.sibling_module("sminos_arrival").Handover(
        session, peer, project, [] if marker is not None or event is None else carried or [event], text, thread, sender,
        home=log_project)
    if member_reply:
        # A channel's message from a member (CH2's M3): answered in the channel, to the sender's thread, whatever
        # session it holds by then; a subagent's message is answered into that subagent (writer UUID + from_agent).
        ev_thread = event.get("thread")
        ev_thread = ev_thread if isinstance(ev_thread, str) and S.UUID_RE.fullmatch(ev_thread) else ""
        with handover as h:
            h.ack = S.send_frame(S.socket_path_of(h.bound(peer)), text, sender, writer if from_agent else ev_thread,
                                 project, from_agent)
        return
    origin = origin or project
    with handover as h:
        h.ack = S.send_frame(S.socket_path_of(h.bound(peer)), text, sender, "" if told else writer,
                             str(origin or "") if event is not None else "", from_agent)


AGENT_WAIT_MS = 30000   # an engine on a loaded machine often takes the message later than COMMAND_WAIT_MS
AGENT_REFUSED = ("refused", "bad-request", B.LANE_B, B.LAUNCH)


def agent_refusal(status, out):
    """Why a bridge's answer to `peer-tell` proves the message was not handed to the engine, or None when uncertain."""
    out = out if isinstance(out, dict) else {}
    error = out.get("error") if isinstance(out.get("error"), str) else ""
    if status in (200, 409) and not out.get("ok") and out.get("code") in AGENT_REFUSED:
        return error or out["code"]
    if status == 200 and out.get("ok") is False and "code" not in out and error.startswith("unknown op"):
        return error
    if status in (400, 404):
        return error or "status %d" % status
    return None


def _noted_agent(project, session, event):
    try:
        S.sibling_module("sminos_handoff").note_agent(project, session, event)
    except OSError as e:
        S.daemon_log("delivery: that %s went to a subagent of %s could not be noted (%s)" % (
            S.event_ref(event), session[:8], e))


def deliver_agent(session, agent, text, project=None, event=None, thread=None):
    """Post peer-tell only after fencing the event in the locked log.
    True on delivery, a reason to fall back on definite non-delivery,
    SendFailed('before') if unfenceable, 'after' on an ambiguous answer.
    An unreadable or existing fence defers the pass without counting a failure."""
    if project is None or event is None or not isinstance(event.get("writer"), str) or type(event.get("seq")) is not int:
        raise S.SendFailed("before", "cannot fence delivery to subagent %s without a project and log event" % agent)
    sock = B.endpoint(session)
    if not os.path.exists(sock):
        return "the session has no bridge (its sminos mod is not loaded)"
    bound = S.SAY_TO["bound"]   # a say this process runs that has a moment to answer by
    with bound.handing(project, session, agent) if bound is not None else contextlib.nullcontext():
        return _hand_over(sock, project, thread or session, event, session, agent, text)


def _hand_over(sock, project, rec_key, event, session, agent, text):
    """deliver_agent's fence, post and answer."""
    writer, seq, at = event["writer"], event["seq"], S.position(event)   # `at`: its place in the record here
    dkey = "%s:%s:%d:%s:%s" % (project.id, writer, seq, session, agent)
    try:
        S.delivered_handoff(project, rec_key, at, seq, "sent?")
    except (S.PositionsUnread, S.DeliveryUnreadable):
        raise
    except (OSError, ValueError) as e:
        raise S.SendFailed("before", "could not persist pre-handoff fence for subagent %s: %s" % (agent, e))
    body = {"op": "peer-tell", "session": session, "agentId": agent, "text": text, "key": dkey}
    try:
        r = post_command(sock, body, AGENT_WAIT_MS)
    except Unanswered as e:
        _noted_agent(project, session, event)
        raise S.SendFailed("after", "the bridge gave no answer about subagent %s: %s" % (agent, e))
    if r is None:
        reason = "the session has no bridge (its sminos mod is not loaded)"
    else:
        status, out = r
        if status == 200 and isinstance(out, dict) and out.get("ok"):
            _noted_agent(project, session, event)
            S.delivered_pushed(project, rec_key, at, seq, "sent")
            return True
        why = agent_refusal(status, out)
        if why is None and isinstance(out, dict) and out.get("code") == "moving" and not out.get("ok"):
            _unfence(project, rec_key, at, seq, agent)
            _held_by_move(session, out)
        if why is None:
            _noted_agent(project, session, event)
            raise S.SendFailed("after", "the bridge's answer about subagent %s says nothing of whether it was sent "
                               "(status %d%s)" % (agent, status, ": %s" % out["error"] if isinstance(out, dict)
                                                  and isinstance(out.get("error"), str) else ""))
        reason = "its bridge refused it: %s" % why
    _unfence(project, rec_key, at, seq, agent)
    return reason


def _unfence(project, rec_key, at, seq, agent):
    try:
        S.delivered_handoff_clear(project, rec_key, at, seq)
    except (S.PositionsUnread, S.DeliveryUnreadable):
        raise
    except (OSError, ValueError) as e:
        raise S.SendFailed("before", "could not clear pre-handoff fence after refusal for subagent %s: %s" % (agent, e))


# ------------------------------------------------------------------ the verbs


def no_bridge(member, verb):
    S.die("%s has no bridge on this machine: %s needs one (the session runs without the bridge mod)" % (
        member, verb), S.EXIT_UNKNOWN)


def bridged(member, verb, body, wait_ms=COMMAND_WAIT_MS):
    """(session, the mod's result) for a command on the member's bridge;
    result None when it has none. A refusal or a silence exits 1, saying why."""
    session = B.watch_session(member)
    try:
        r = post_command(B.endpoint(session), body, wait_ms)
    except Unanswered as e:
        S.die("%s: %s's bridge gave no answer (%s)" % (verb, member, e), 1)
    if r is None:
        return session, None
    status, out = r
    out = out if isinstance(out, dict) else {}
    if status == 504:
        S.die("%s: %s did not answer within %d s" % (verb, member, wait_ms // 1000), 1)
    if status != 200:
        S.die("%s: %s's bridge answered %d: %s" % (verb, member, status, out.get("error")), 1)
    if not out.get("ok"):
        code = " (%s)" % out["code"] if out.get("code") else ""
        S.die("%s: %s refused%s: %s" % (verb, member, code, out.get("error")), 1)
    return session, dict(out.get("result") or {}, id=out.get("id"))


def cmd_steer(a):
    session, result = bridged(a.member, "steer", {"op": "steer", "text": a.text})
    if result is not None:
        print("steered %s: its next model request reads it (row %s)" % (a.member, result.get("row")))
        return
    peer = S.peer_for_session(session)
    if peer is None:
        S.die("%s is not live: a steer reaches a running session" % a.member, S.EXIT_UNKNOWN)
    short = bg_job(peer)
    try:
        if short:
            took = supervisor_reply(short, a.text, session)
            if took is True:
                print("steered %s through the engine supervisor (no bridge): read at its next step" % a.member)
                return
            S.warn("the supervisor did not take the steer (%s); it goes as a cross-session frame" % took)
        # The first line the bridge's steer row carries too (hooks/mods/bridge.tsx, STEER_LINE); the owner's words
        # as every frame carries a sender's (S.sender_text).
        S.send_frame(S.socket_path_of(peer), "[sminos steer from human]\n%s" % S.sender_text(a.text), "human")
    except S.SendFailed as e:
        if e.phase == "after":
            S.die("the steer to %s is UNCERTAIN (%s); do not blindly repeat it" % (a.member, e), 1)
        S.die("%s went away mid-steer (%s)" % (a.member, e), S.EXIT_UNKNOWN)
    print("steered %s as a cross-session frame (no bridge): read at its next tool round" % a.member)


def cmd_interrupt(a):
    _, result = bridged(a.member, "interrupt", {"op": "interrupt"})
    if result is None:
        no_bridge(a.member, "interrupt")
    if not result.get("turnId"):
        print("%s is idle: nothing to interrupt" % a.member)
        return
    stopped = result.get("stopped") or []
    running = result.get("running") or []
    print("interrupted %s: turn %s stopped%s" % (
        a.member, str(result["turnId"])[:8],
        "; background task%s %s stopped" % ("s" if len(stopped) > 1 else "", ", ".join(stopped)) if stopped else ""))
    if running:
        S.die("interrupt of %s is incomplete: background task%s %s still running (TaskStop failed)" % (
            a.member, "s" if len(running) > 1 else "", ", ".join(running)), 1)


def cmd_stop(a):
    """A background shell or monitor of the member's stopped with TaskStop,
    the main loop's or a subagent's."""
    _, result = bridged(a.member, "stop", {"op": "stop", "taskId": a.task})
    if result is None:
        no_bridge(a.member, "stop")
    print("stopped %s's background task %s" % (a.member, result.get("taskId") or a.task))


def cmd_model(a):
    model = None if a.model == "default" else a.model
    _, result = bridged(a.member, "model", {"op": "model", "model": model, "effort": a.effort})
    if result is None:
        no_bridge(a.member, "model")
    if result.get("model") is None and result.get("effort") is None:
        print("%s is back on its own model and effort" % a.member)
        return
    print("%s now runs on %s at %s effort (this session only)" % (
        a.member, result.get("model") or "its own model", result.get("effort") or "its own"))


def streamed(member, verb):
    """The member's stream, its snapshot read: a command whose outcome
    follows on the stream subscribes before it goes."""
    session = B.watch_session(member)
    path = B.endpoint(session)
    if B.probe(path) is None:
        B.remove_stale(path)
        no_bridge(member, verb)
    events = follow_stream(path)
    try:
        first = events.get(timeout=FIRST_WAIT_S)
    except queue.Empty:
        first = None
    if not first or first.get("type") != "snapshot":
        S.die("%s: %s's bridge did not stream" % (verb, member), 1)
    return events


def cmd_read(a):
    """One of the session's reads (DX5 `read`), as the mod answers it: JSON.
    `--breakdown full` asks `usage` for the exact count (the token-count
    API), the summary otherwise."""
    args = {"breakdown": a.breakdown} if getattr(a, "breakdown", None) else None
    _, result = bridged(a.member, "read", {"op": "read", "what": a.what, **({"args": args} if args else {})})
    if result is None:
        no_bridge(a.member, "read")
    result.pop("id", None)   # the command's, which bridged adds: no field of the read's
    print(json.dumps(result, indent=2, ensure_ascii=False))


CONFIRMED = {"row": "by its row", "text": "by its text", "effect": "by its effect"}


def cmd_command(a):
    """A slash command run in the session as the desk runs one (DX5
    `command`): the bridge routes it and answers at once, and this follows
    its run to its end on the stream subscribed before it went, printing the
    line read back. A `/reload-plugins` reloads the bridge mod itself, whose
    successor says nothing of it: queued is all this prints."""
    events = streamed(a.member, "command")
    _, result = bridged(a.member, "command", {"op": "command", "name": a.name, "args": " ".join(a.args),
                                              "from": "cli"})
    if result is None:
        no_bridge(a.member, "command")
    print("queued (%s) id=%s" % (result.get("route"), result.get("id")), flush=True)
    if a.name == "reload-plugins":
        return
    deadline = time.monotonic() + RAN_WAIT_S
    while True:
        try:
            e = events.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            S.die("command: /%s did not run within %d s (it may still)" % (a.name, RAN_WAIT_S), 1)
        if e is None:
            S.die("command: %s's bridge ended before /%s ran" % (a.member, a.name), 1)
        if e.get("type") == "run" and e.get("phase") == "end" and e.get("id") == result.get("id"):
            break
    settled, readback = e.get("settled") or {}, e.get("readback") or {}
    if not settled.get("ok"):
        S.die("command: /%s failed: %s" % (a.name, settled.get("error")), 1)
    if readback.get("how") in CONFIRMED:
        print("ran: %s (confirmed %s)" % (readback.get("text") or "", CONFIRMED[readback["how"]]))
    else:
        print("ran, unconfirmed: no line of it was read back")


def cmd_compact(a):
    """Asked during a turn, the compaction runs when the turn ends; asked
    idle, it runs at once and this waits for its outcome, on the stream
    subscribed before the command went."""
    events = streamed(a.member, "compact")
    body = {"op": "compact"}
    if a.instructions:
        body["instructions"] = a.instructions
    _, result = bridged(a.member, "compact", body)
    if result is None:
        no_bridge(a.member, "compact")
    if result.get("queued"):
        print("compaction of %s queued: it runs when the running turn ends" % a.member)
        return
    deadline = time.monotonic() + COMPACT_WAIT_S
    while True:
        try:
            e = events.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            S.die("compact: no outcome from %s within %d s (it may still be compacting)" % (a.member, COMPACT_WAIT_S), 1)
        if e is None:
            S.die("compact: %s's bridge ended before the compaction did" % a.member, 1)
        if e.get("type") == "compact" and e.get("phase") == "end" and e.get("id") == result.get("id"):
            break
    if e.get("error"):
        S.die("compact: %s: %s" % (a.member, e["error"]), 1)
    if e.get("skip"):
        print("%s was not compacted: %s" % (a.member, e["skip"]))
        return
    counts = ""
    if e.get("tokensBefore") is not None and e.get("tokensAfter") is not None:
        counts = ": %s → %s tokens" % (format(e["tokensBefore"], ","), format(e["tokensAfter"], ","))
    print("compacted %s%s" % (a.member, counts))


# ------------------------------------------------------------------ requests from outside


class Stream(queue.Queue):
    """follow_stream's queue of events. `close()` ends the subscription: its
    socket is shut, so its thread stops reading and ends (`done`), and
    nothing more is queued. It only lets go of the stream; the session, and
    any op the stream was following, go on."""

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._sock = None
        self.closed = False
        self.done = threading.Event()

    @staticmethod
    def _shut(sock):
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def opened(self, conn):
        """The subscription's connection, as it connects: its socket is kept,
        since the connection lets go of it once the response is read (the
        child answers `Connection: close`); one closed already is shut at once."""
        with self._lock:
            self._sock = conn.sock
            closed = self.closed
        if closed and conn.sock is not None:
            self._shut(conn.sock)

    def close(self):
        with self._lock:
            self.closed = True
            sock = self._sock
        if sock is not None:
            self._shut(sock)


def follow_stream(path):
    """The endpoint's stream on a thread: a queue of its events (the
    snapshot first), then None at its end. A stream the child ended because
    the mod resent its state is followed on at once: the fresh snapshot comes
    next in the queue, so a settlement that happened in between is read from
    its `settled`. A child not ready yet (503: the mod's first resync has
    not reached it) is asked again until the first snapshot's window
    (FIRST_WAIT_S) runs out. A caller that keeps running after it has what
    it waited for closes the queue (Stream.close), so no thread, socket or
    growing queue outlives its use."""
    events = Stream()
    first_by = time.monotonic() + FIRST_WAIT_S

    def follow():
        try:
            run()
        finally:
            events.done.set()

    def run():
        pid = None
        while not events.closed:
            try:
                for e in B.subscribe(path, events.opened):
                    if events.closed:
                        break
                    if e.get("type") == "snapshot":
                        if pid is not None and e.get("pid") != pid:
                            break   # another child: what this one followed is gone
                        pid = e.get("pid")
                    events.put(e)
            except B.NotReady:
                if pid is None and time.monotonic() < first_by:
                    time.sleep(0.1)
                    continue
                break
            except (OSError, http.client.HTTPException, ValueError):
                break
            if events.closed:
                break
            status = B.probe(path)
            if pid is None or status is None or status.get("pid") != pid:
                break
        events.put(None)

    threading.Thread(target=follow, daemon=True).start()
    return events


def find_request(member, verb, want):
    """(path, the stream, the pending request `want` names): by its id or a
    unique prefix of it, read from a snapshot subscribed before the decision
    goes. Exits 1 when no pending request matches (saying so when it is
    already settled), 4 when the member has no bridge."""
    session = B.watch_session(member)
    path = B.endpoint(session)
    if B.probe(path) is None:
        B.remove_stale(path)
        no_bridge(member, verb)
    events = follow_stream(path)
    try:
        snap = events.get(timeout=FIRST_WAIT_S)
    except queue.Empty:
        snap = None
    if not snap or snap.get("type") != "snapshot":
        S.die("%s: %s's bridge did not stream" % (verb, member), 1)

    def named(items):
        exact = [r for r in items if r.get("request") == want]
        return exact or [r for r in items if str(r.get("request", "")).startswith(want)]

    hits = named(snap.get("pending") or [])
    if len(hits) > 1:
        S.die("%s: '%s' names %d pending requests of %s: %s" % (
            verb, want, len(hits), member, ", ".join(r["request"] for r in hits)), 1)
    if hits:
        return path, events, hits[0]
    done = named(snap.get("settled") or [])
    if done:
        s = done[-1]
        S.die("%s: request %s of %s is already settled: %s (%s)" % (
            verb, s["request"], member, s.get("outcome"), s.get("by")), 1)
    S.die("%s: %s has no pending request '%s'" % (verb, member, want), 1)


def settle_decision(member, verb, path, events, raised, body):
    """Posts the decision, then waits for the request's settlement on the
    stream subscribed before it went: exit 0 when the engine used this
    answer, 1 when it used another side's or the decision was refused."""
    rid = raised["request"]
    try:
        status, out = B.request(path, "POST", "/requests/%s/decision" % rid, body)
    except (OSError, http.client.HTTPException) as e:
        S.die("%s: %s's bridge gave no answer (%s)" % (verb, member, e), 1)
    out = out if isinstance(out, dict) else {}
    if status == 400:
        S.die("%s: %s" % (verb, out.get("error")), 2)
    if status == 409 and isinstance(out.get("settled"), dict):
        s = out["settled"]
        S.die("%s: request %s is already settled: %s (%s)" % (verb, rid, s.get("outcome"), s.get("by")), 1)
    if status != 200:
        code = " refused (%s)" % out["code"] if isinstance(out.get("code"), str) and out["code"] else ""
        S.die("%s: request %s%s: %s" % (verb, rid, code, out.get("error") or "the bridge answered %d" % status), 1)
    deadline = time.monotonic() + SETTLE_WAIT_S
    while True:
        try:
            e = events.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            S.die("%s: request %s took the decision; no settlement came within %d s" % (verb, rid, SETTLE_WAIT_S), 1)
        if e is None:
            S.die("%s: %s's bridge ended before request %s settled" % (verb, member, rid), 1)
        if e.get("type") == "snapshot":
            e = next((x for x in e.get("settled") or [] if x.get("request") == rid), None)
            if e is not None:
                break
            continue
        if e.get("type") == "settled" and e.get("request") == rid:
            break
    if e.get("by") != body["by"]:
        S.die("%s: request %s settled with the %s's answer: %s (%s)" % (
            verb, rid, e.get("winner"), e.get("outcome"), e.get("by")), 1)
    print("%s: request %s settled from here: %s" % (member, rid, e.get("outcome")))


def resolve_answer(question, text):
    """An answer as the dialog records it: an option's label (named by its
    number, or its label in any case), a multi-select's labels joined with
    ", ", else the text as typed."""
    labels = [str(o.get("label")) for o in question.get("options") or [] if isinstance(o, dict)]

    def option(t):
        t = t.strip()
        if t.isdigit() and 1 <= int(t) <= len(labels):
            return labels[int(t) - 1]
        return next((label for label in labels if label.lower() == t.lower()), None)

    if question.get("multiSelect"):
        picked = [option(p) for p in text.split(",")]
        return ", ".join(picked) if picked and all(picked) else text
    return option(text) or text


def cmd_decide(a):
    path, events, raised = find_request(a.member, "decide", a.request)
    body = {"behavior": a.behavior, "by": "cli"}
    if a.message:
        body["message"] = a.message
    settle_decision(a.member, "decide", path, events, raised, body)


def cmd_answer(a):
    path, events, raised = find_request(a.member, "answer", a.request)
    questions = [q for q in ((raised.get("input") or {}).get("questions") or []) if isinstance(q, dict)]
    if not B.is_question(raised) or not questions:
        S.die("answer: request %s asks no question (%s): decide it with allow or deny" % (
            raised["request"], raised.get("tool")), 2)
    if len(a.answers) != len(questions):
        S.die("answer: request %s asks %d question%s; give one answer each, in order: %s" % (
            raised["request"], len(questions), "" if len(questions) == 1 else "s",
            " | ".join(str(q.get("question", "?")) for q in questions)), 2)
    answers = {q["question"]: resolve_answer(q, t) for q, t in zip(questions, a.answers)}
    body = {"behavior": "allow", "updatedInput": {"answers": answers}, "by": "cli"}
    settle_decision(a.member, "answer", path, events, raised, body)
