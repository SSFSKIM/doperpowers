"""A Link on the projection, for the tests that drive one in this process
(docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md, M4 and M9).

The uplink reads this machine's sessions and members from a feed and
reconciles nothing. With no `daemon run` in a test home, `sminos_feed.connect`
gives it the uplink's own read-only projection (standalone: `Local`), whose
waiter follows the test's writes as the real uplink's does. The polling
uplink's whole read at each call (a reconciling view of every project) is gone,
so what a test used to get from it comes from here:

- `link(cred, logs)`: a Link on its own standalone feed, its words index that
  projection's logs (as `run_rl10` sets it up); `rows_of(project)`, one
  project's rows and the live records as such a feed reads them, for a plane
  fed by hand;
- `caught_up(link)`: every write made before the call read by its projection
  (a barrier on its waiter), so a pass after it sees the files as they are;
- `members(link)`: what `daemon run` would have reconciled reconciled (it is
  the reconciler, E1), the projection caught up, every project's rows read
  again and the member frames published; the projects known here;
- `whole_pass(link)`: the same, then one react over everything (its backstop),
  as the uplink runs one after a baseline or a welcome.

Every helper runs on the caller's thread, which is the link's main thread.
"""

import os
import sys
import threading
import time
import uuid
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                                "skills", "sminos", "scripts"))
import sminos  # noqa: E402
import sminos_feed as feed_mod  # noqa: E402
import sminos_uplink as uplink  # noqa: E402


def feed():
    """A standalone feed (no provider answers in a test home), its first baseline taken."""
    f = feed_mod.Feed()
    feed_mod.connect(f, wait=0)
    assert f.mode == "standalone", f.mode
    return f


def rows_of(project):
    """(The project's rows object as a standalone feed reads its files now (sminos_feed: `members`, `here`, `left`,
    `at`) or None, the feed's `live`): what a plane is fed of it (Plane.feed_rows, Plane.live)."""
    f = feed()
    try:
        return f.rows.get(project.id), dict(f.live)
    finally:
        f.close()


def link(cred, logs=None, transport=None, **kw):
    """A Link on a feed of its own; `close` it (it closes its feed too)."""
    f = feed()
    got = uplink.Link(cred, {} if logs is None else logs, transport=transport or mock.Mock(number=1), feed=f,
                      words_index=f.source.p.logs, **kw)
    closing = got.close

    def close():
        try:
            closing()
        finally:
            f.close()
    got.close = close
    return got


def caught_up(link_, timeout=30.0):
    """Every hint the kernel held at this call read and routed by the link's projection (Projection.barrier); a
    standalone feed's, given the feed."""
    p = getattr(link_, "feed", link_).source.p
    token, seen = uuid.uuid4().hex, threading.Event()
    owner = p.owner

    def told(item):
        if isinstance(item, tuple) and item[:2] == ("barrier", token):
            seen.set()
        owner(item)
    p.owner = told
    try:
        p.barrier(token)
        if not seen.wait(timeout):
            raise AssertionError("the link's projection did not answer a barrier in %g s" % timeout)
    finally:
        p.owner = owner


def reconciled():
    """Every project known here reconciled once, as `daemon run` reconciles it (a session joined, or left)."""
    sminos.forget_caches()
    for p in sminos.known_logs():
        if not sminos.is_channel_id(p.id):
            sminos.reconcile(p)
    sminos.forget_caches()


def fed(link_, reconcile=True):
    """The link's plane as the files give it now: `daemon run`'s reconciliation first (unless not wanted), its
    projection caught up and every project's rows computed again, taken into the plane."""
    if reconcile:
        reconciled()
    caught_up(link_)
    link_.feed.source.backstop()
    link_.take_feed()
    link_.fed_rows(None)


def members(link_, reconcile=True):
    """The member frames of every project known here published (fed first); those projects ({id: project})."""
    fed(link_, reconcile)
    sminos.forget_caches()
    link_.member_known = {p.id: p for p in sminos.known_logs()}
    link_.publish_members(time.monotonic())
    return link_.member_known


def whole_pass(link_, reconcile=True):
    """One react over everything, as after a baseline or at the backstop (fed first)."""
    fed(link_, reconcile)
    link_.next_backstop = 0.0
    link_.react()
