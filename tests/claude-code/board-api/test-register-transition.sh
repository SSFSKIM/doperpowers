#!/usr/bin/env bash
# test-register-transition.sh — the two write verbs' API branches, plus the
# verbs that still have no API-mode counterpart. Each verb leaves this file's
# refusal loop as its api branch lands (board-edge.sh → test-edge-verbs.sh).
#
# Every assertion rides a real socket against the fixture mock: the verb
# assembles the request, the mock records what arrived and answers a
# contract-shaped response, and the test reads back either what the verb
# printed or what the request log says went on the wire.
. "$(dirname "$0")/helpers.sh"

# A free port, not a fixed one: this file must survive running beside anything
# else on the machine (same reason as test-client-core.sh / test-comment.sh).
PORT="$(python3 -c 'import socket
s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')"

FIX="$(mktemp)"; : > "$FIX.log"
# Error bodies carry the NESTED envelope the service actually writes:
# {"error": {"code": ..., "message": ...}} (API.md §1).
# The mock matches a fixture path as a PREFIX, so `/tickets` also answers
# `/tickets/9/transition` — the transition route needs a standing fixture of
# its own after the `once` one, or a later transition eats a register fixture
# and every downstream response shifts by one.
# The `once` entries for one path are a QUEUE: the Nth registration in this
# file consumes the Nth unused /tickets fixture, so fixture order and the order
# of the register calls below must stay in lockstep.
# There is NO bare `GET /tickets` fixture: the --plan gate reads its ticket by
# id, so a whole-board read from this file would find no fixture, take the
# mock's plain 404 and fail — which is the discrimination.
cat > "$FIX" <<'JSON'
[
 {"method":"GET","path":"/tickets/8","status":200,
  "body":{"id":8,"state":"in-design","priority":"P1","title":"a design pass",
          "owner_run":null,"plan":null,"pr_url":null}},
 {"method":"GET","path":"/tickets/9","status":200,
  "body":{"id":9,"state":"in-review","priority":"P1","title":"under review",
          "owner_run":null,"plan":null,"pr_url":null}},
 {"method":"GET","path":"/tickets/12","status":200,
  "body":{"id":12,"state":"in-review","priority":"P1","title":"under review, branch recorded",
          "owner_run":null,"plan":null,"pr_url":null,"branch":"tick/recorded"}},
 {"method":"GET","path":"/tickets/13","status":200,
  "body":{"id":13,"state":"in-review","priority":"P1","title":"re-pin, verifiable",
          "owner_run":null,"plan":null,"pr_url":"https://github.com/o/r/pull/7",
          "branch":"tick/live"}},
 {"method":"GET","path":"/tickets/77","status":404,
  "body":{"error":{"code":"not-found","message":"no such ticket: 77"}}},
 {"method":"GET","path":"/tickets?limit=1","status":200,
  "body":{"items":[{"id":8,"state":"in-design","priority":"P1","title":"a design pass",
                    "owner_run":null,"plan":null,"pr_url":null}],
          "next":null,"as_of":118}},
 {"method":"POST","path":"/tickets/8/transition","status":200,
  "body":{"ok":true,"to":"in-progress"}},
 {"method":"POST","path":"/tickets/13/transition","status":200,
  "body":{"ok":true,"to":"in-review"}},
 {"method":"POST","path":"/tickets/9/transition","status":200,
  "body":{"ok":true,"to":"needs-human","converged":true},"once":true},
 {"method":"POST","path":"/tickets/9/transition","status":200,"body":{"ok":true,"to":"done"}},
 {"method":"POST","path":"/tickets","status":200,"body":{"id":31,"state":"needs-human"},"once":true},
 {"method":"POST","path":"/tickets","status":200,"body":{"id":35,"state":"needs-human"},"once":true},
 {"method":"POST","path":"/tickets","status":500,
  "body":{"error":{"code":"internal","message":"upstream exploded"}},"once":true},
 {"method":"POST","path":"/tickets","status":409,
  "body":{"error":{"code":"illegal-birth","message":"spike may not be born ready-for-architect"}},"once":true},
 {"method":"POST","path":"/tickets","status":200,"body":{"id":32,"state":"needs-human"},"once":true},
 {"method":"POST","path":"/tickets","status":200,"body":{"id":33,"state":"ready-for-implementer"},"once":true},
 {"method":"POST","path":"/tickets","status":200,"body":{"id":34,"state":"ready-for-implementer"},"once":true},
 {"method":"POST","path":"/tickets","status":200,"body":{"id":30,"state":"ready-for-implementer"}}
]
JSON
python3 "$TESTS_DIR/mock-server.py" "$FIX" "$PORT" & MOCK=$!
trap 'kill $MOCK 2>/dev/null' EXIT

wait_for_port() {  # poll rather than sleep — a fixed nap is a flake
  local tries=200
  while [ "$tries" -gt 0 ]; do
    if python3 -c "import socket, sys
sys.exit(0 if socket.socket().connect_ex(('127.0.0.1', $1)) == 0 else 1)"; then
      return 0
    fi
    tries=$((tries - 1))
    sleep 0.05
  done
  return 1
}
wait_for_port "$PORT" || { echo "FAIL mock server never listened on $PORT"; exit 1; }

CREDS="$(mktemp)"; printf 'BOARD_AUTOMATION_TOKEN=a\nBOARD_HUMAN_TOKEN=h\n' > "$CREDS"
r="$(mkrepo)"; mkdir -p "$r/.doperpowers"
printf '{"binding":"api","url":"http://127.0.0.1:%s","repo":"testrepo"}' "$PORT" > "$r/.doperpowers/board.json"
V() { ( cd "$r" && BOARD_CREDENTIALS_FILE="$CREDS" BOARD_RUN_TOKEN=rt "$SCRIPTS/$1" "${@:2}" ); }
# The log-reading asserts run their verb inside `bash -c`, which is a fresh
# shell: without these the callee would be an undefined command and every such
# assert would "fail" for the wrong reason.
export r CREDS SCRIPTS
export -f V

# The register payload as the verb actually serialized it, unwrapped out of the
# log line's JSON string escaping. `"path": "/tickets",` and not just /tickets:
# the transition route is /tickets/<n>/transition, which a looser match picks up.
last_register_body() {
  grep '"path": "/tickets",' "$FIX.log" | tail -1 |
    python3 -c 'import json, sys; print(json.loads(sys.stdin.read())["body"])'
}
last_transition_body() {
  grep '/transition"' "$FIX.log" | tail -1 |
    python3 -c 'import json, sys; print(json.loads(sys.stdin.read())["body"])'
}

# THE SERVER'S ANSWER IS WHAT MARKS THE SEAT. This transition asks for
# in-review and the board converges it to a park, so the seat bound to #9 comes
# out of it marked `review-parked`: a client marking from the edge it REQUESTED
# would write `review` and leave the owner off its lane in a park nobody is
# reviewing in.
cat > "$DAEMON_HOME/seat-9.json" <<'META'
{"uuid":"seat-9","status":"idle","ticket":"9","lane":"implementer","phase":"review"}
META
phase9() { python3 -c "import json
print('phase=[%s]' % (json.load(open('$DAEMON_HOME/seat-9.json')).get('phase') or '<absent>'))"; }
t "transition prints SERVER to, not requested" "→ needs-human (converged)" \
  V board-transition.sh 9 in-review "note here"
t "...and the seat is marked from that answer, not the requested edge" \
  "phase=[review-parked]" phase9
# A BIRTH NAMES ITS REPO; A MOVE DOES NOT (the register half is asserted below,
# once one has been posted). An id-targeted route needs no repo name: the ticket
# already has one, and a second opinion about it could only ever contradict the
# row.
nt "a transition names no repo — the ticket already has one" \
  '"repo"' last_transition_body
t "fence rides env" '\"fence\": 3' \
  bash -c "cd '$r' && BOARD_CREDENTIALS_FILE='$CREDS' BOARD_RUN_TOKEN=rt BOARD_RUN_FENCE=3 \
    '$SCRIPTS/board-transition.sh' 9 done 2>/dev/null; cat '$FIX.log'"

# A park question now rides the server's real `note` field (arkho#7 R2), so it
# reaches A1 as the park's standing question rather than as prose at the head of
# the statement of work.
t "park birth sends the note as its own field" '\"note\": \"which color?' \
  bash -c "V board-register.sh 'pick color' enhancement P2 --state needs-human --note 'which color?' >/dev/null; cat '$FIX.log'"
# Whole-body pin, leading brace to trailing brace: a substring match on one key
# survives a payload that dropped the birth, renamed a key, or bolted an extra
# one on. This is the park-birth request from the assert above — and the ABSENCE
# of a "body" key is half the assertion: the note must not be prepended too.
t "park birth body pins birth + note field, body absent" \
  '{"title": "pick color", "category": "work", "priority": "P2", "birth": "needs-human", "note": "which color?", "repo": "testrepo"}' \
  last_register_body
# A BIRTH NAMES ITS REPO. The service serves several repositories from one
# ticket namespace, and an unscoped credential that names none on POST /tickets
# lands the ticket in the service's FOUNDING repo — which is how a register run
# from a neighbouring checkout filed into this one. Stated on its own as well
# as inside the whole-body pins: this is the key the change exists for.
t "the register body names the repo the binding speaks for" \
  '"repo": "testrepo"' last_register_body

EMPTY_BODY="$(mktemp)"   # a regular empty file, not /dev/null: the body-file
                         # guard is `[ -f ]`, which a character device fails
SPEC="$(mktemp)"; printf 'the spec' > "$SPEC"   # a real statement of work: a
                         # BODYLESS registration is no longer dispatchable (see
                         # the pre-spec rung at the end of this file), so every
                         # assertion about something else carries one

# A park birth may carry BOTH: the question AND the statement of work. They are
# separate payload fields — the note must not be folded into the body head (the
# non-park transport), and the body must not swallow the question. Pinned whole,
# so a regression that merges the two shows up as a key that vanished.
V board-register.sh "parked with a spec" enhancement P2 --state needs-human \
  --note 'q?' --body-file "$SPEC" >/dev/null
t "a park birth carries note and body as separate fields" \
  '{"title": "parked with a spec", "category": "work", "priority": "P2", "birth": "needs-human", "note": "q?", "body": "the spec", "repo": "testrepo"}' \
  last_register_body

# The arkho#7 pointer is a claim about CANON — "this birth is illegal here" —
# and it may only ride the server saying exactly that. An outage on the same
# command (500, auth reject, connection refused) is the identical local shape:
# a SystemExit out of the client. Blaming canon divergence for a down service
# sends the reader to the wrong ticket.
OUTAGE_OUT="$(mktemp)"
V board-register.sh "probe 500" spike P2 --state ready-for-architect --body-file "$EMPTY_BODY" \
  > "$OUTAGE_OUT" 2>&1 || true
nt "a 500 on a spike birth does not blame arkho#7" "arkho/issues/7" cat "$OUTAGE_OUT"
t "a 500 on a spike birth still surfaces the failure" "internal" cat "$OUTAGE_OUT"
# ...and the same run pins the spike category pass-through whole: a typo in
# CATEGORY_MAP or a renamed birth key drops the lane silently otherwise.
t "spike category + explicit birth ride the payload whole" \
  '{"title": "probe 500", "category": "spike", "priority": "P2", "birth": "ready-for-architect", "repo": "testrepo"}' \
  last_register_body

# One refused birth, two things to check — and the 409 fixture is consumed on
# first use, so the run is captured once and both asserts read the capture.
SPIKE_OUT="$(mktemp)"; SPIKE_RC=0
V board-register.sh "probe x" spike P2 --state ready-for-architect --body-file "$EMPTY_BODY" \
  > "$SPIKE_OUT" 2>&1 || SPIKE_RC=$?
t "spike->architect surfaces the 409 code" "illegal-birth" cat "$SPIKE_OUT"
# R2 shipped, so a design-first spike is no longer a known canon divergence:
# whatever the server refuses is refused on its own terms, with no client-side
# pointer editorializing about which ticket the reader should go read.
nt "no arkho#7 divergence note anymore — R2 shipped" "arkho/issues/7" cat "$SPIKE_OUT"
t "a refused birth exits nonzero" "rc=1" echo "rc=$SPIKE_RC"

# An IMPLICIT birth is the case the requested-state gate cannot see. Here the
# SERVER inverts an env-issue to needs-human (E2), so this IS a park birth by
# outcome — and gh mode makes the note MANDATORY for exactly this command. The
# shell default `ready-for-implementer` is in no park tuple, so gating on the
# requested state discarded mandatory human input. Pinned whole-body: the note
# must ride the `note` field (no "birth" key — the inversion is the server's),
# and `env-issue` must survive the map.
V board-register.sh "disk is full" env-issue P1 --note "need ops to grow the volume" >/dev/null
t "implicit env-issue birth carries the note as the note field" \
  '{"title": "disk is full", "category": "env-issue", "priority": "P1", "note": "need ops to grow the volume", "repo": "testrepo"}' \
  last_register_body

# A non-park note is not a park question, and the server refuses a `note`
# field on a non-park OUTCOME — but the argument must not be silently lost
# either (it was, before this pass). It rides the body head, exactly as the
# implicit path always did. Whole-body pin: the note is the body's opening
# paragraph and there is no `note` key.
V board-register.sh "wire it up" enhancement P2 --state ready-for-implementer --note "fyi only" \
  --body-file "$SPEC" >/dev/null
t "explicit non-park birth prepends the note to the body head" \
  '{"title": "wire it up", "category": "work", "priority": "P2", "birth": "ready-for-implementer", "body": "fyi only\n\nthe spec", "repo": "testrepo"}' \
  last_register_body

# Edge keys are wire contract, and a camelCase slip drops an edge in silence —
# the server would accept the payload and just not draw the relation. Pinned
# whole, with both accepted ref spellings (`7` and `#8`) and a comma list.
V board-register.sh "edged one" enhancement P3 --parent 7 --spawned-by '#8' --blocked-by '9,#10' \
  --body-file "$SPEC" >/dev/null
t "edges ride as parent / spawnedBy / blockedBy integers" \
  '{"title": "edged one", "category": "work", "priority": "P3", "body": "the spec", "parent": 7, "spawnedBy": 8, "blockedBy": [9, 10], "repo": "testrepo"}' \
  last_register_body

# A junk ref is a caller mistake, not a server matter: it must die with the gh
# path's message rather than an uncaught ValueError traceback.
t "a non-numeric parent dies like the gh path" "not an issue number: abc" \
  V board-register.sh "bad ref" enhancement P2 --parent abc
nt "a non-numeric parent raises no traceback" "Traceback" \
  V board-register.sh "bad ref" enhancement P2 --blocked-by 4,xyz
# ...and the same caller mistake on the transition verb, whose plain path
# (no --plan) reached A.transition's int() as a raw ValueError traceback
# while the --plan gate validated the very same argv through A.ref.
t "a non-numeric transition ref dies like the gh path" "not an issue number: abc" \
  V board-transition.sh abc in-progress
nt "a non-numeric transition ref raises no traceback" "Traceback" \
  V board-transition.sh abc in-progress

t "category maps bug->work" '\"category\": \"work\"' \
  bash -c "V board-register.sh 'a bug' bug P1 --body-file '$SPEC' >/dev/null; cat '$FIX.log'"
# ...and the map assert above passes on ANY earlier enhancement→work request in
# the log, so the bug birth is pinned whole too — including that an implicit
# birth state stays server-side (no "birth" key).
t "bug birth body pins the mapped category and omits birth" \
  '{"title": "a bug", "category": "work", "priority": "P1", "body": "the spec", "repo": "testrepo"}' \
  last_register_body

t "register prints id + url" "30 http://127.0.0.1:$PORT/tickets/30" \
  V board-register.sh "plain one" enhancement P2 --body-file "$SPEC"
# board-migrate-gh.sh is now the only verb with no API-mode counterpart —
# priority and relate got theirs (see test-edge-verbs.sh). It must still refuse
# rather than write through a gh path an api-bound repo does not have. (The
# guard used to point at arkho#7; that issue shipped and closed, so the message
# now says to file a fresh server-side ticket when the need is real.)
t "board-migrate-gh.sh fails loud on the missing route" "no API-mode counterpart" \
  V board-migrate-gh.sh 1 --block 2

# The binding constraint, asserted rather than assumed: in API mode gh is never
# invoked — with a stub on PATH that would announce itself if it were.
gdir="$(mktemp -d)"; printf '#!/bin/sh\necho GH-CALLED "$@"\n' > "$gdir/gh"; chmod +x "$gdir/gh"
nt "api register never invokes gh" "GH-CALLED" \
  bash -c "cd '$r' && PATH='$gdir:$PATH' BOARD_CREDENTIALS_FILE='$CREDS' BOARD_RUN_TOKEN=rt \
    '$SCRIPTS/board-register.sh' 'no gh here' enhancement P2 --body-file '$SPEC'"
nt "api transition never invokes gh" "GH-CALLED" \
  bash -c "cd '$r' && PATH='$gdir:$PATH' BOARD_CREDENTIALS_FILE='$CREDS' BOARD_RUN_TOKEN=rt \
    '$SCRIPTS/board-transition.sh' 9 done 'a note'"

# =========================================================================
# A BODYLESS TICKET IS NEVER DISPATCHABLE. gh mode seeds a pre-spec skeleton
# when no --body-file is given, then refuses an EXPLICIT birth into a lane state
# and demotes the DEFAULT one to needs-info. A1 stores an empty body and
# defaults to ready-for-implementer, so the same call produced a dispatchable
# ticket with no statement of work — a claim would hand a worker an empty
# assignment. The ruling is mirrored; the skeleton is not (A1's body IS the
# assignment and this client has no body-edit route).
# =========================================================================
V board-register.sh "no spec here" enhancement P2 >/dev/null
t "a bodyless default birth is demoted out of the Executor queue" \
  '"birth": "needs-info"' last_register_body
t "and says what to do about it" "re-register with --body-file" last_register_body
# The demotion lands on needs-info — a park by outcome — so its auto-note is the
# park's standing question and rides the `note` field, not a body it does not
# have. Same registration as the two asserts above, read through the same
# payload pin: scoped to this exact request rather than to anything in the log.
t "bodyless demotion sends its auto-note as the note field" \
  '"note": "registered with no body' last_register_body
t "a bodyless EXPLICIT lane birth is refused" \
  "cannot be born into a dispatchable lane state" \
  V board-register.sh "no spec, named lane" enhancement P2 --state ready-for-implementer
# An explicitly EMPTY --body-file is the registrar saying so, exactly as in gh
# mode — the rule keys on "no body-file was given", not on an empty string.
nt "an explicitly empty body-file is still the registrar's call" \
  "cannot be born into a dispatchable lane state" \
  V board-register.sh "empty on purpose" enhancement P2 --state ready-for-implementer \
    --body-file "$EMPTY_BODY"

# A PARK IS A QUESTION. A1 falls back to the TITLE as the decision question when
# the body is empty, so a note-less park birth produced a standing question that
# was a ticket name; gh mode requires the note for exactly this reason.
t "a park birth with no note and no body is refused" \
  "--note is required for state needs-human" \
  V board-register.sh "silent park" enhancement P2 --state needs-human

# A1 requires repairPath for an env-issue explicitly born into an agent lane,
# and the CLI had no way to send it — so every documented invocation of that
# birth was rejected.
V board-register.sh "flaky runner" env-issue P1 --state ready-for-implementer \
  --repair-path "re-register the self-hosted runner" --body-file "$SPEC" >/dev/null
t "an env-issue agent-lane birth carries its repair path" \
  '"repairPath": "re-register the self-hosted runner"' last_register_body
t "and --repair-path is refused in gh mode" "api-binding-only" \
  bash -c "cd '$(r="$(mkrepo)"; with_origin "$r" o/r; echo "$r")' && BOARD_REPO=o/r '$SCRIPTS/board-register.sh' t enhancement P2 --repair-path x"

# =========================================================================
# A PLAN PIN IS A GATE, NOT A FIELD. It authorizes gate-free PLAN-EXECUTION,
# and A1 stores whatever primitive arrives on whatever legal edge — so the
# client is the only fence there is on this side. gh mode's checks, mirrored.
# =========================================================================
PIN_OUT="$(mktemp)"
V board-transition.sh 9 ready-for-implementer "n" --plan "docs/p.md@$(printf 'a%.0s' $(seq 40))" \
  > "$PIN_OUT" 2>&1 || true
t "a plan pin off a pin-minting edge is refused" \
  "rides the pin-minting edges only" cat "$PIN_OUT"
nt "and never reaches the wire" '\"plan\": \"docs/p.md@aaa' cat "$FIX.log"
# THE BUILD EDGE REACHES THE BOARD. The service's state table carries the
# Architect's in-design → in-progress edge now, so the client's own refusal of
# it — which existed only to name an exit ahead of a generic 409 — is gone, and
# the request goes on the wire like any other.
: > "$FIX.log"
V board-transition.sh 8 in-progress "direct: pre-spec suffices as the plan" \
  --branch tick/build --plan pre-spec > "$PIN_OUT" 2>&1 || true
t "the build edge reaches the API board" '"path": "/tickets/8/transition"' cat "$FIX.log"
t "...and the client reports the state the server wrote" "#8: → in-progress" cat "$PIN_OUT"
# A real pin on that edge is held to the PIN's own gates — the edge refusal
# used to hide them.
V board-transition.sh 8 in-progress "plan-execution: docs/p.md@$(printf 'a%.0s' $(seq 40))" \
  --branch tick/build --plan "docs/p.md@$(printf 'a%.0s' $(seq 40))" > "$PIN_OUT" 2>&1 || true
t "...and a real pin on it still verifies before the wire" \
  "names no commit in this checkout" cat "$PIN_OUT"
# THE REVIEW FOLD's two edges mint pins here as they do under gh: the owner's
# rebuild out of in-review, and its same-state re-pin. Both stop at the pin's
# own gates, which is the discrimination — an edge refusal would come first.
V board-transition.sh 9 in-review "re-pin: the delta" \
  --plan "docs/p.md@$(printf 'a%.0s' $(seq 40))" > "$PIN_OUT" 2>&1 || true
nt "the re-pin edge is admitted by the pin gate" "rides the pin-minting edges only" cat "$PIN_OUT"
t "...and a re-pin with no branch anywhere is still refused" \
  "needs a branch the sha is reachable from" cat "$PIN_OUT"
V board-transition.sh 9 in-progress "rebuild: the design gap, repaired" --branch nope \
  --plan "docs/p.md@$(printf 'a%.0s' $(seq 40))" > "$PIN_OUT" 2>&1 || true
nt "the rebuild edge is admitted too" "rides the pin-minting edges only" cat "$PIN_OUT"
t "...and stops at the same unverifiable-branch check" \
  "names no commit in this checkout" cat "$PIN_OUT"
# `pre-spec` names the ticket BODY as the plan, a ruling of the design pass;
# a rebuild and a re-pin repair a pinned DOCUMENT, so neither may carry it.
: > "$FIX.log"
V board-transition.sh 9 in-review "re-pin: the body will do" --plan pre-spec \
  > "$PIN_OUT" 2>&1 || true
t "a re-pin may not carry the pre-spec sentinel" \
  "needs a real <path>@<full-40-hex-sha> pin" cat "$PIN_OUT"
nt "...and that refusal never reached the wire" '"path": "/tickets/9/transition"' cat "$FIX.log"
V board-transition.sh 9 in-progress "rebuild: the body will do" --branch tick/build \
  --plan pre-spec > "$PIN_OUT" 2>&1 || true
t "and neither may a rebuild" "needs a real <path>@<full-40-hex-sha> pin" cat "$PIN_OUT"

# The re-pin re-supplies nothing, so a board row that records a branch is the
# fallback --branch would have been — the refusal names the recorded one.
V board-transition.sh 12 in-review "re-pin: the delta" \
  --plan "docs/p.md@$(printf 'a%.0s' $(seq 40))" > "$PIN_OUT" 2>&1 || true
t "a re-pin falls back to the branch the board records" \
  "branch tick/recorded names no commit in this checkout" cat "$PIN_OUT"
# ...and with a pin this checkout can actually verify, the re-pin goes on the
# wire carrying the repaired revision and NOTHING ELSE: neither --branch nor
# --pr was given, so neither may appear in the request — those are the values
# the board already holds and the self-edge exists not to re-supply.
git -C "$r" checkout -q -b tick/live
mkdir -p "$r/docs" && printf 'the repaired plan\n' > "$r/docs/p.md"
git -C "$r" add docs/p.md
git -C "$r" -c user.email=t@t -c user.name=t commit -q -m "the repaired plan"
LIVE_SHA="$(git -C "$r" rev-parse HEAD)"
: > "$FIX.log"
V board-transition.sh 13 in-review "re-pin: acceptance 4 re-cut" \
  --plan "docs/p.md@$LIVE_SHA" > "$PIN_OUT" 2>&1 || true
t "a verifiable re-pin reaches the board" '"path": "/tickets/13/transition"' cat "$FIX.log"
t "...and the client reports the state the server wrote" "#13: → in-review" cat "$PIN_OUT"
t "...carrying the repaired revision" "docs/p.md@$LIVE_SHA" cat "$FIX.log"
nt "...and no branch the caller never gave" '\"branch\"' cat "$FIX.log"
nt "...and no pr it never gave either" '\"pr\"' cat "$FIX.log"

V board-transition.sh 8 ready-for-implementer "n" --plan "docs/p.md@deadbeef" \
  > "$PIN_OUT" 2>&1 || true
t "a short-sha pin is refused as mutable" "immutable pin" cat "$PIN_OUT"
V board-transition.sh 8 ready-for-implementer "n" --plan "docs/p.md@$(printf 'a%.0s' $(seq 40))" \
  > "$PIN_OUT" 2>&1 || true
t "a pin with no branch is refused" "needs a branch the sha is reachable from" cat "$PIN_OUT"
V board-transition.sh 8 ready-for-implementer "n" --branch nope \
  --plan "docs/p.md@$(printf 'a%.0s' $(seq 40))" > "$PIN_OUT" 2>&1 || true
t "an unverifiable branch fails CLOSED" "names no commit in this checkout" cat "$PIN_OUT"

# THE GATE'S EVIDENCE. The edge check reads the ticket BY ID, so a board that
# does not carry it answers 404 — absence stated by the server rather than a
# ticket missing from whichever page a whole-board read happened to return. The
# client proves the paged surface once before believing that 404 (a rolled-back
# server answers the same `not-found` for an unknown route).
: > "$FIX.log"
V board-transition.sh 77 ready-for-implementer "n" --branch nope \
  --plan "docs/p.md@$(printf 'a%.0s' $(seq 40))" > "$PIN_OUT" 2>&1 || true
t "a pin on a ticket the board does not carry is refused" \
  "#77 does not exist on this board" cat "$PIN_OUT"
t "and the gate probed the paged surface before trusting the 404" \
  '"path": "/tickets?limit=1&repo=testrepo"' cat "$FIX.log"
nt "and no transition was attempted on it" '"path": "/tickets/77/transition"' cat "$FIX.log"
# THE GATE READS AS THE HUMAN. Every other board read this client makes speaks
# as the fleet's automation principal; this one stays with whoever is
# transitioning, so a human running the verb reads with the human token. The
# invocations above all carry BOARD_RUN_TOKEN (a run's bearer wins for every
# principal, as it does everywhere), which is exactly why this one does not.
: > "$FIX.log"
( cd "$r" && BOARD_CREDENTIALS_FILE="$CREDS" "$SCRIPTS/board-transition.sh" 8 \
    ready-for-implementer "n" --plan "docs/p.md@$(printf 'a%.0s' $(seq 40))" ) >/dev/null 2>&1 || true
t "the plan gate reads as the human, not as the fleet" '"auth": "Bearer h"' cat "$FIX.log"

# The live-binding fence (dp#63) holds in the API binding too, and board keys
# compare NORMALIZED (_board_api.url() strips a trailing slash): a meta whose
# stamp carries the slashed spelling still names THIS board, and a non-owner
# transition is refused before anything reaches the wire.
python3 - "$DAEMON_HOME" "api:http://127.0.0.1:$PORT/" <<'PY'
import json, os, sys
json.dump({"uuid": "fence-live-9", "current": "fence-live-9", "ticket": "9",
           "status": "working", "board": sys.argv[2]},
          open(os.path.join(sys.argv[1], "fence-live-9.json"), "w"))
PY
: > "$FIX.log"
rc 1 "api fence: a non-owner transition on a live-bound ticket is refused" \
  bash -c "cd '$r' && CLAUDE_CODE_SESSION_ID=someone-else BOARD_CREDENTIALS_FILE='$CREDS' \
    '$SCRIPTS/board-transition.sh' 9 done 'a note'"
nt "and the refusal never reached the wire" '"path": "/tickets/9/transition"' cat "$FIX.log"
t "the owner's own session passes the fence" "#9:" \
  bash -c "cd '$r' && CLAUDE_CODE_SESSION_ID=fence-live-9 BOARD_CREDENTIALS_FILE='$CREDS' \
    BOARD_RUN_TOKEN=rt '$SCRIPTS/board-transition.sh' 9 done 'a note'"
rm -f "$DAEMON_HOME/fence-live-9.json"

# ...AND THE REPO IS PART OF THAT IDENTITY. One service serves several repos out
# of one ticket namespace, so two repos' metas carry the SAME board key and only
# the repo stamp separates them. A neighbour's live worker on ITS #9 was
# refusing legitimate transitions of OUR #9 — a fence firing for a board this
# checkout cannot even see, with a FIX line naming a daemon that is not ours.
python3 - "$DAEMON_HOME" "api:http://127.0.0.1:$PORT" <<'PYF'
import json, os, sys
json.dump({"uuid": "fence-foreign-9", "current": "fence-foreign-9", "ticket": "9",
           "status": "working", "board": sys.argv[2], "board_repo": "otherrepo"},
          open(os.path.join(sys.argv[1], "fence-foreign-9.json"), "w"))
PYF
t "api fence: a neighbour repo's live worker does not fence our ticket" "#9:" \
  bash -c "cd '$r' && CLAUDE_CODE_SESSION_ID=someone-else BOARD_CREDENTIALS_FILE='$CREDS' \
    BOARD_RUN_TOKEN=rt '$SCRIPTS/board-transition.sh' 9 done 'a note'"
rm -f "$DAEMON_HOME/fence-foreign-9.json"

# The other direction, which is the half a filter can silently break: a meta
# stamped for THIS repo still fences. Without it the drill above would pass on
# a fence that had stopped working altogether.
python3 - "$DAEMON_HOME" "api:http://127.0.0.1:$PORT" <<'PYO'
import json, os, sys
json.dump({"uuid": "fence-own-9", "current": "fence-own-9", "ticket": "9",
           "status": "working", "board": sys.argv[2], "board_repo": "testrepo"},
          open(os.path.join(sys.argv[1], "fence-own-9.json"), "w"))
PYO
rc 1 "api fence: a STAMPED-OWN live worker still fences" \
  bash -c "cd '$r' && CLAUDE_CODE_SESSION_ID=someone-else BOARD_CREDENTIALS_FILE='$CREDS' \
    '$SCRIPTS/board-transition.sh' 9 done 'a note'"
rm -f "$DAEMON_HOME/fence-own-9.json"

# ...AND THE RUN IS AN IDENTITY, NOT ONLY THE SESSION. Ownership used to be
# identity-by-session alone, so the caller the record itself names — a worker
# driving the protocol from a second shell, and every integration drill —
# was refused on its own ticket. Since the run bearer became the client's
# principal, a caller holding run N's bearer IS run N wherever it runs, and
# the server derives the actor from it; the fence agrees by matching the
# record's run_id against the run THIS process speaks as.
plant_run_fence() {  # a live mid-turn record on #9, owned by run 41
  python3 - "$DAEMON_HOME" "api:http://127.0.0.1:$PORT" <<'PYR'
import json, os, sys
json.dump({"uuid": "fence-run-9", "current": "fence-run-9", "ticket": "9",
           "status": "working", "board": sys.argv[2], "board_repo": "testrepo",
           "run_id": 41, "bind_confirmed": True},
          open(os.path.join(sys.argv[1], "fence-run-9.json"), "w"))
PYR
}
plant_run_fence
: > "$FIX.log"
t "api fence: the record's own run passes from a foreign session" "#9:" \
  bash -c "cd '$r' && CLAUDE_CODE_SESSION_ID=someone-else BOARD_CREDENTIALS_FILE='$CREDS' \
    BOARD_RUN_TOKEN=rt BOARD_RUN_ID=41 '$SCRIPTS/board-transition.sh' 9 done 'a note'"
t "and that transition reached the wire" '"path": "/tickets/9/transition"' cat "$FIX.log"

# A DIFFERENT run is a different principal — a predecessor's stale record, a
# successor mid-handover — and stays fenced. This is the half the widening
# could silently take away.
: > "$FIX.log"
OTHERRUN_OUT="$(mktemp)"; OTHERRUN_RC=0
bash -c "cd '$r' && CLAUDE_CODE_SESSION_ID=someone-else BOARD_CREDENTIALS_FILE='$CREDS' \
  BOARD_RUN_TOKEN=rt BOARD_RUN_ID=42 '$SCRIPTS/board-transition.sh' 9 done 'a note'" \
  > "$OTHERRUN_OUT" 2>&1 || OTHERRUN_RC=$?
t "api fence: another run on the same ticket is still refused" \
  "#9 is mid-turn under live worker" cat "$OTHERRUN_OUT"
t "and that refusal exits nonzero" "rc=1" echo "rc=$OTHERRUN_RC"
nt "and it never reached the wire" '"path": "/tickets/9/transition"' cat "$FIX.log"

# A caller holding no run context at all is a human shell, and it is fenced
# exactly as before: the widening is identity, not an opening.
: > "$FIX.log"
rc 1 "api fence: no run context is still refused" \
  bash -c "cd '$r' && CLAUDE_CODE_SESSION_ID=someone-else BOARD_CREDENTIALS_FILE='$CREDS' \
    '$SCRIPTS/board-transition.sh' 9 done 'a note'"
nt "and that one never reached the wire either" '"path": "/tickets/9/transition"' cat "$FIX.log"

# THE PRODUCTION WORKER'S OWN PATH: no BOARD_RUN_* in env at all — `claude --bg`
# drops the spawn prefix — so the run comes off this session's seat record.
# Here the seat is not the record holding the ticket (a resume of run 41 into a
# fresh session leaves the predecessor's meta on #9), so the session match
# cannot carry it: the run id is the only thing that says these are one owner.
RESUMER="resumer-0000-4000-8000-00000000000b"
python3 - "$DAEMON_HOME" "api:http://127.0.0.1:$PORT" "$RESUMER" <<'PYS'
import json, os, sys
json.dump({"uuid": "seat-resumer", "current": sys.argv[3], "status": "working",
           "board": sys.argv[2], "board_repo": "testrepo", "run_id": 41,
           "fence": 3, "run_bearer": "seat-rt", "bind_confirmed": True},
          open(os.path.join(sys.argv[1], "seat-resumer.json"), "w"))
PYS
: > "$FIX.log"
t "api fence: the run self-located from this session's seat record passes" "#9:" \
  bash -c "cd '$r' && CLAUDE_CODE_SESSION_ID='$RESUMER' BOARD_CREDENTIALS_FILE='$CREDS' \
    '$SCRIPTS/board-transition.sh' 9 done 'a note'"
t "and it spoke as that run on the wire" '"auth": "Bearer seat-rt"' cat "$FIX.log"
rm -f "$DAEMON_HOME/fence-run-9.json" "$DAEMON_HOME/seat-resumer.json"

finish
