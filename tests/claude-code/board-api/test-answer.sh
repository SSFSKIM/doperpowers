#!/usr/bin/env bash
# test-answer.sh — board-answer.sh under the API binding: the dual-principal
# answer + the inline relay, against a real socket and a real registry.
#
# What this pins:
#   PARK NAMED   the answer always carries `correlationId`, read from a
#                complete paged walk of GET /queue/decisions (the envelope
#                surface, limit=200). Unnamed, the server answers whichever
#                question happens to be standing when the request lands — so a
#                delayed answer would be recorded against a question nobody
#                wrote it for. The lookup is species-scoped and ticket-scoped:
#                an `sdk-decision` park on the same ticket, and a `board` park
#                on a different one, are both decoys in the fixture.
#   RE-WALK ONCE walk absence is report-grade: a park COMMITTING while the
#                walk ran can land behind an already-passed cursor, invisible
#                to that walk. A first walk that serves no name is retried
#                EXACTLY once — a second walk, started after the first
#                finished, must serve any park committed before it began — and
#                only a still-empty second walk grounds the refusal. A walk
#                that serves the park is never retried.
#   TWO TOKENS   the answer leg speaks HUMAN (park-answer admits no other
#                principal), the ack leg speaks AUTOMATION (`ack-answer` admits
#                no human). One script, two principals — the one scripted
#                exception to fixed-token-per-script, so it is asserted on the
#                wire rather than assumed.
#   SERVER OWNS THE RETURN STATE  `returnedTo` is what prints. gh mode derives
#                the return state from the pre-park meta / the bound worker's
#                role; API mode never does — the server reads the bound run's
#                lane, which is why the gh half's role fallback has no API twin.
#   INLINE RELAY the human's answer wakes the worker NOW rather than next tick,
#                through the sweep's own relay pass (not a second copy of it).
#   REFUSALS     `--posted` is gh-mode-only here (an API park-answer IS the
#                record); an unbound park's `409 no-return-mapping` reaches the
#                human verbatim, and `--to` is the flag that answers it; a
#                `{"superseded": true}` answer dies and relays NOTHING.
. "$(dirname "$0")/helpers.sh"

free_port() { python3 -c 'import socket
s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()'; }
wait_for_port() {  # poll rather than sleep — a fixed nap is a flake
  local tries=200
  while [ "$tries" -gt 0 ]; do
    if python3 -c "import socket, sys
sys.exit(0 if socket.socket().connect_ex(('127.0.0.1', $1)) == 0 else 1)"; then return 0; fi
    tries=$((tries - 1)); sleep 0.05
  done
  return 1
}
# The inline relay drains a feed; a drain that failed to break would HANG the
# suite rather than fail it. Bound the invocation instead.
bounded() { python3 -c 'import subprocess, sys
try:
    sys.exit(subprocess.call(sys.argv[1:], timeout=60))
except subprocess.TimeoutExpired:
    print("TIMEOUT"); sys.exit(124)' "$@"; }

TDIR="$(mktemp -d)"
CREDS="$TDIR/creds.env"; printf 'BOARD_AUTOMATION_TOKEN=a\nBOARD_HUMAN_TOKEN=h\n' > "$CREDS"

# ---- the wire ---------------------------------------------------------------
# The decisions queue carries four parks. Only ONE of them is the standing
# `board` question on #12; a species-blind or ticket-blind lookup picks a decoy
# and the assertions below catch it.
PORT="$(free_port)"
FIX="$TDIR/fixtures.json"; : > "$FIX.log"
cat > "$FIX" <<'JSON'
[
 {"method":"GET","path":"/queue/decisions?limit=200","status":200,
  "body":{"items":[{"correlation_id":"evt-301","ticket_id":99,"species":"board",
                    "state":"needs-human","raised_at":"2026-08-09T01:00:00Z"},
                   {"correlation_id":"sdk-777","ticket_id":12,"species":"sdk-decision",
                    "state":"needs-human","raised_at":"2026-08-09T02:00:00Z"},
                   {"correlation_id":"evt-101","ticket_id":12,"species":"board",
                    "state":"needs-human","raised_at":"2026-08-09T03:00:00Z"},
                   {"correlation_id":"evt-201","ticket_id":13,"species":"board",
                    "state":"needs-human","raised_at":"2026-08-09T04:00:00Z"},
                   {"correlation_id":"evt-401","ticket_id":14,"species":"board",
                    "state":"needs-human","raised_at":"2026-08-09T05:00:00Z"},
                   {"correlation_id":"sdk-888","ticket_id":15,"species":"sdk-decision",
                    "state":"needs-human","raised_at":"2026-08-09T06:00:00Z"},
                   {"correlation_id":"evt-501","ticket_id":16,"species":"board",
                    "state":"needs-human","raised_at":"2026-08-09T07:00:00Z"}],
          "next":null,"as_of":118}},
 {"method":"POST","path":"/tickets/16/park-answer","status":200,
  "body":{"answered":true,"returnedTo":"in-progress","answerEventId":161}},
 {"method":"POST","path":"/tickets/12/park-answer","status":200,
  "body":{"answered":true,"returnedTo":"in-progress","answerEventId":118}},
 {"method":"POST","path":"/tickets/13/park-answer","status":409,"once":true,
  "body":{"error":{"code":"no-return-mapping",
                   "message":"unbound park: name the human's disposition"}}},
 {"method":"POST","path":"/tickets/13/park-answer","status":200,
  "body":{"answered":true,"returnedTo":"ready-for-implementer","answerEventId":131}},
 {"method":"POST","path":"/tickets/14/park-answer","status":200,
  "body":{"superseded":true}},
 {"method":"GET","path":"/answers/unrelayed","status":200,"once":true,
  "body":[{"answerEventId":118,"ticketId":12,"correlationId":"evt-101",
           "replies":["ship it"]}]},
 {"method":"GET","path":"/answers/unrelayed","status":200,"body":[]},
 {"method":"POST","path":"/answers/118/ack","status":200,"body":{"acked":true}}
]
JSON
python3 "$TESTS_DIR/mock-server.py" "$FIX" "$PORT" & MOCK=$!
MOCK2=""   # the hide-a-row drill's own world, started (and reaped) below
trap 'kill $MOCK ${MOCK2:-} 2>/dev/null' EXIT
wait_for_port "$PORT" || { echo "FAIL mock server never listened on $PORT"; exit 1; }

r="$(mkrepo)"; mkdir -p "$r/.doperpowers"
printf '{"binding":"api","url":"http://127.0.0.1:%s","repo":"testrepo"}' "$PORT" > "$r/.doperpowers/board.json"

# A `gh` stub earlier on PATH than any real gh: the API path must never reach
# it. It records to a FILE — a stub that only echoed would be invisible.
STUB="$TDIR/stub"; mkdir -p "$STUB"; MARKER="$TDIR/gh-invoked"; : > "$MARKER"
cat > "$STUB/gh" <<'EOF'
#!/usr/bin/env bash
echo GH-CALLED >> "$GH_STUB_MARKER"
exit 1
EOF
chmod +x "$STUB/gh"

# ---- the registry: #12 is bound to a live, parked worker --------------------
DH="$TDIR/registry"; mkdir -p "$DH"
DS="$TDIR/sminos-stub"; mkdir -p "$DS"
# HOME is pinned: the relay's transcript derivation reads $HOME/.claude/projects,
# and a fall-through would search the operator's real sessions.
TESTHOME="$TDIR/home"; PROJ="$TESTHOME/.claude/projects/-tmp-consumer"
mkdir -p "$PROJ"
TX="$PROJ/u-9-cur.jsonl"; : > "$TX"
cat > "$DH/u-9.json" <<'META'
{"uuid":"u-9","current":"u-9-cur","status":"idle","run_id":43,"fence":1,
 "lane":"implementer","bind_confirmed":true,"ticket":"12","run_bearer":"tok-w9"}
META
chmod 600 "$DH/u-9.json"

# ONE stub executable whose first argument selects the verb. `noop` is what
# `sminos sync` answers for an already-terminal (idle) record — it means the
# session is still there.
cat > "$DS/sminos" <<EOF
#!/usr/bin/env bash
verb="\${1:-}"; shift || true
case "\$verb" in
migrate) exit 0 ;;
sync)    echo noop ;;
meta)    exit 0 ;;
resume|send)
  w=""; if [ "\${1:-}" = "--wait" ]; then w=" --wait"; shift; fi
  printf '%s%s\n' "\$verb" "\$w" >> "$TDIR/relay-verbs"
  printf '%s\n' "\$2" >> "$TX"   # delivery IS the transcript write
  ;;
*) echo "stub sminos: unexpected verb '\$verb'" >&2; exit 2 ;;
esac
EOF
chmod +x "$DS/sminos"

ANS() {  # ANS <args...> — one board-answer.sh run against this fixture world
  ( cd "$r" || exit 1
    export PATH="$STUB:$PATH" GH_STUB_MARKER="$MARKER" HOME="$TESTHOME" \
      DAEMON_HOME="$DH" SMINOS_CLI="$DS/sminos" BOARD_CREDENTIALS_FILE="$CREDS"
    bounded "$SCRIPTS/board-answer.sh" "$@" )
}

# =========================================================================
# The bound park: answer, then relay, in one blocking call.
# =========================================================================
OUT="$TDIR/answer.out"
rc=0; ANS 12 "ship it" > "$OUT" 2>&1 || rc=$?
show_rc() { echo "rc=$rc"; }

t  "the server's disposition is what prints" "answered #12 → in-progress" cat "$OUT"
t  "and the call succeeds"                   "rc=0"                       show_rc
nt "the answer never hangs"                  "TIMEOUT"                    cat "$OUT"

# The park is NAMED. (The mock logs the request body as a JSON string, so the
# needle is the escaped form — an unescaped one would pass against nothing.)
t  "the standing park's correlationId is sent" '\"correlationId\": \"evt-101\"' cat "$FIX.log"
nt "a same-ticket sdk-decision park is not it" "sdk-777"                     cat "$FIX.log"
nt "another ticket's board park is not it"     "evt-301"                     cat "$FIX.log"
t  "the answer rides as a one-element replies list" '\"replies\": [\"ship it\"]' cat "$FIX.log"
# A bound park's return state is the server's; naming `to` would be a
# disagreement (409 answer-target-not-allowed), so the client sends none.
nt "no disposition is smuggled onto a bound park" '\"to\":'                   cat "$FIX.log"

# Two principals, one script — asserted per leg.
answer_leg() { grep park-answer "$FIX.log"; }
ack_leg()    { grep '/answers/118/ack' "$FIX.log"; }
queue_leg()  { grep 'queue/decisions' "$FIX.log"; }
# Delimited, because `t` matches a SUBSTRING: bare `qreads=1` is also satisfied
# by a count of 12, and both count assertions here exist to catch a walk the
# client should not (or should) have run.
qreads() { echo "qreads=[$(grep -c 'queue/decisions' "$FIX.log" || true)]"; }
t  "the answer leg speaks human"      '"auth": "Bearer h"' answer_leg
nt "and never automation"             '"auth": "Bearer a"' answer_leg
t  "the queue read speaks human too"  '"auth": "Bearer h"' queue_leg
# The decisions walk is a LIST read: its server-side default is every repo the
# service holds, so an unnarrowed one would look for this ticket's park among
# a neighbouring repo's standing questions. The wake queue narrows always —
# only the two browse verbs offer the --all-repos widening.
t  "and narrows to the bound repo"    '"path": "/queue/decisions?limit=200&repo=testrepo"' queue_leg
# The relay's own feed reads the same way.
t  "the unrelayed feed narrows too"   '"path": "/answers/unrelayed?repo=testrepo"' cat "$FIX.log"
t  "the ack leg speaks automation"    '"auth": "Bearer a"' ack_leg
nt "and never the human token"        '"auth": "Bearer h"' ack_leg
# The re-walk-once rule's other half: a walk that SERVED the park is never
# retried — one queue read, not two, sits in this drill's log.
t  "one walk suffices when it serves the park" "qreads=[1]" qreads

# The relay ran INLINE — the worker is awake before this command returned.
# A parked owner is a LIVE, IDLE seat: a resume on it has no turn to stop and
# the harness starts a copy that delivers nothing, so the relay wakes it.
t  "the parked owner is sent the answer, and waited on" "send --wait"         cat "$TDIR/relay-verbs"
nt "never resumed"                        "resume"                   cat "$TDIR/relay-verbs"
t "the sentinel reached the bound worker" "[board-relay answer:118]" cat "$TX"
t "with the answer verbatim"              "ship it"                  cat "$TX"
t "and the protocol instruction"          "Re-state your gate verdict" cat "$TX"
t "the answer is acked after delivery"    '"path": "/answers/118/ack"' cat "$FIX.log"
nt "the API path never invokes gh"        "GH-CALLED"                cat "$MARKER"

# =========================================================================
# --posted: gh-mode-only. An API park-answer IS the record, so there is no
# "already commented by hand" to point at.
# =========================================================================
: > "$FIX.log"
t  "--posted is refused in API mode" "gh-mode-only"  ANS 12 --posted
nt "and never touches the wire"      '"method"'      cat "$FIX.log"
t  "--posted with answers is refused too" "--posted takes no answers text" \
   ANS 12 "ship it" --posted

# =========================================================================
# The unbound park: the server's 409 is the honest surface, and --to answers it.
# =========================================================================
: > "$FIX.log"
OUT13U="$TDIR/answer13-unbound.out"
ANS 13 "go with B" > "$OUT13U" 2>&1 || true
t  "an unbound park surfaces the server's code verbatim" "no-return-mapping" cat "$OUT13U"
t  "with the server's own guidance"   "name the human's disposition"         cat "$OUT13U"
nt "and a refused answer relays nothing" "/answers/unrelayed"                cat "$FIX.log"

: > "$FIX.log"
OUT13="$TDIR/answer13.out"
ANS 13 "go with B" --to ready-for-implementer > "$OUT13" 2>&1 || true
t "--to rides as the disposition"          '\"to\": \"ready-for-implementer\"' cat "$FIX.log"
t "a disposition answer still names its park" '\"correlationId\": \"evt-201\"'  cat "$FIX.log"
t "and the server's returnedTo is what prints" "answered #13 → ready-for-implementer" cat "$OUT13"

# =========================================================================
# Superseded: the standing question changed under the human. Nothing moved on
# the board, so nothing may be relayed either.
# =========================================================================
: > "$FIX.log"
OUT14="$TDIR/answer14.out"
rc14=0; ANS 14 "late answer" > "$OUT14" 2>&1 || rc14=$?
show_rc14() { echo "rc14=$rc14"; }
t  "a superseded answer dies"            "answer superseded"   cat "$OUT14"
t  "naming the queue as the way back"    "re-read the queue"   cat "$OUT14"
t  "and exits nonzero"                   "rc14=1"              show_rc14
nt "a superseded answer relays nothing"  "/answers/unrelayed"  cat "$FIX.log"

# =========================================================================
# Decoy-only queue: #15 carries a park, but not a `board` one — there is no
# name to send. An unnamed answer is the one thing this leg may never do (the
# server would bind it to whatever question is standing when it lands), so the
# refusal is CLIENT-SIDE: nothing goes on the wire past the queue reads — and
# READS is plural: walk absence is report-grade, so the refusal stands only on
# a second walk (the re-walk-once rule; the fixture serves both). Exactly two,
# though — a retry loop that never gave up would sit here rereading forever.
# =========================================================================
: > "$FIX.log"
OUT15="$TDIR/answer15.out"
rc15=0; ANS 15 "answer to a question nobody is asking" > "$OUT15" 2>&1 || rc15=$?
show_rc15() { echo "rc15=$rc15"; }
t  "no standing board park is refused" "no standing board park" cat "$OUT15"
t  "pointing at the decisions queue"   "GET /queue/decisions"    cat "$OUT15"
t  "and exits nonzero"                 "rc15=1"                  show_rc15
t  "the refusal stands on a second walk, and only one" "qreads=[2]" qreads
t  "after reading the queue as the human" '"auth": "Bearer h"'   cat "$FIX.log"
nt "no unnamed answer reaches the wire"   "park-answer"          cat "$FIX.log"
nt "and nothing is relayed"               "/answers/unrelayed"   cat "$FIX.log"

# =========================================================================
# A HELD TICK LOCK IS NOT A DELIVERY. The sweep exits 0 when another tick holds
# its lock — correct for the sweep, and read as success here it told the human
# their answer had been relayed when the inline wake never ran at all. The
# answer IS on the board either way; what changes is what this command claims.
# =========================================================================
# The sweep's tick lock is keyed by BINDING, so a drill that plants one has to
# name the same digest _sweep_api.sh computes: sha256("api:<url>|<repo>")[:16],
# url normalized the way the client's api_url() normalizes it. The same key
# names every per-board store under the registry root (_board_api.store_dir),
# and this is the independent mirror of it.
lock_key() {  # lock_key <repo-key>
  T_URL="http://127.0.0.1:$PORT" T_REPO="$1" python3 -c '
import hashlib, os
print(hashlib.sha256(("api:%s|%s" % (os.environ["T_URL"].rstrip("/"),
                                     os.environ["T_REPO"]))
                     .encode()).hexdigest()[:16])'
}
: > "$FIX.log"
mkdir "$DH/.sweep-api.$(lock_key testrepo).lock"
OUTLOCK="$TDIR/answer-lockheld.out"
ANS 16 "under a held lock" > "$OUTLOCK" 2>&1 || true
t  "a held sweep lock is surfaced, not swallowed" "the inline wake did not run" cat "$OUTLOCK"
t  "and the answer is still reported as recorded" "recorded on the board"       cat "$OUTLOCK"
nt "no delivery is claimed"                       "delivered to"                cat "$OUTLOCK"
rmdir "$DH/.sweep-api.$(lock_key testrepo).lock"

# =========================================================================
# The hide-a-row drill (spec § Testing): a park that COMMITTED while the first
# walk ran can land behind an already-passed cursor — invisible to that walk,
# served by the next. Its OWN fixture world (the mock consumes `once` entries
# globally, so these two queue pages inside the shared world would be eaten by
# earlier drills): the first walk's page has no #12 park, the second's does.
# The retry serves it, the POST names it, and the human never saw a refusal.
# =========================================================================
PORT2="$(free_port)"
FIX2="$TDIR/fixtures-hidden.json"; : > "$FIX2.log"
cat > "$FIX2" <<'JSON'
[
 {"method":"GET","path":"/queue/decisions?limit=200","status":200,"once":true,
  "body":{"items":[{"ticket_id":99,"correlation_id":"cid-other","species":"board",
                    "state":"parked"}],
          "next":null,"as_of":10}},
 {"method":"GET","path":"/queue/decisions?limit=200","status":200,"once":true,
  "body":{"items":[{"ticket_id":99,"correlation_id":"cid-other","species":"board",
                    "state":"parked"},
                   {"ticket_id":12,"correlation_id":"cid-12","species":"board",
                    "state":"parked"}],
          "next":null,"as_of":11}},
 {"method":"POST","path":"/tickets/12/park-answer","status":200,"once":true,
  "body":{"ok":true,"returnedTo":"in-progress"}},
 {"method":"GET","path":"/answers/unrelayed","status":200,"body":[]}
]
JSON
python3 "$TESTS_DIR/mock-server.py" "$FIX2" "$PORT2" & MOCK2=$!
wait_for_port "$PORT2" || { echo "FAIL mock server never listened on $PORT2"; exit 1; }
r2="$(mkrepo)"; mkdir -p "$r2/.doperpowers"
printf '{"binding":"api","url":"http://127.0.0.1:%s","repo":"testrepo"}' "$PORT2" > "$r2/.doperpowers/board.json"
ANS2() {  # ANS2 <args...> — one board-answer.sh run against the hidden world
  ( cd "$r2" || exit 1
    export PATH="$STUB:$PATH" GH_STUB_MARKER="$MARKER" HOME="$TESTHOME" \
      DAEMON_HOME="$DH" SMINOS_CLI="$DS/sminos" BOARD_CREDENTIALS_FILE="$CREDS"
    bounded "$SCRIPTS/board-answer.sh" "$@" )
}
OUTHID="$TDIR/answer-hidden.out"
rchid=0; ANS2 12 "the answer" > "$OUTHID" 2>&1 || rchid=$?
show_rchid() { echo "rchid=[$rchid]"; }
t  "a park the first walk hid is served by the retry" "answered #12 → in-progress" cat "$OUTHID"
t  "and the call succeeds"                            "rchid=[0]" show_rchid
# The wire order, off the log: exactly two queue walks, both BEFORE the POST.
# The sequence is exhaustive over those two request classes, so a third walk,
# a missing retry, or a POST that raced the walks all break the needle.
qp_seq() { python3 - "$FIX2.log" <<'PY'
import json, sys
seq = ""
for line in open(sys.argv[1]):
    r = json.loads(line)
    if r["method"] == "GET" and r["path"].startswith("/queue/decisions"):
        seq += "Q"
    elif r["path"].endswith("/park-answer"):
        seq += "P"
print("seq=[%s]" % seq)
PY
}
t  "exactly two queue walks ran, both before the POST" "seq=[QQP]" qp_seq
t  "and the answer names the park the retry served" '\"correlationId\": \"cid-12\"' cat "$FIX2.log"

# =========================================================================
# A PARK ANSWERED BACK INTO THE REVIEW LANE. A seat whose ticket is under
# review holds no lane slot, and the mark the local cap reads for that lives
# on the seat record. On this binding the server's `returnedTo` is the only
# thing that knows the return state, so the restore rides it — and it has to
# land before the wake, since a mark written after the resume reaches a lane
# check that has already run. Its own fixture world (the shared one's `once`
# rows are consumed by the drills above).
# =========================================================================
PORT3="$(free_port)"
FIX3="$TDIR/fixtures-review.json"; : > "$FIX3.log"
cat > "$FIX3" <<'JSON'
[
 {"method":"GET","path":"/queue/decisions?limit=200","status":200,
  "body":{"items":[{"ticket_id":21,"correlation_id":"cid-21","species":"board",
                    "state":"needs-human"}],"next":null,"as_of":20}},
 {"method":"POST","path":"/tickets/21/park-answer","status":200,
  "body":{"answered":true,"returnedTo":"in-review","answerEventId":211}},
 {"method":"GET","path":"/answers/unrelayed","status":200,"once":true,
  "body":[{"answerEventId":211,"ticketId":21,"correlationId":"cid-21",
           "replies":["the finding stands"]}]},
 {"method":"GET","path":"/answers/unrelayed","status":200,"body":[]},
 {"method":"POST","path":"/answers/211/ack","status":200,"body":{"acked":true}}
]
JSON
python3 "$TESTS_DIR/mock-server.py" "$FIX3" "$PORT3" & MOCK3=$!
trap 'kill $MOCK ${MOCK2:-} ${MOCK3:-} 2>/dev/null' EXIT
wait_for_port "$PORT3" || { echo "FAIL mock server never listened on $PORT3"; exit 1; }
r3="$(mkrepo)"; mkdir -p "$r3/.doperpowers"
printf '{"binding":"api","url":"http://127.0.0.1:%s","repo":"testrepo"}' "$PORT3" > "$r3/.doperpowers/board.json"
DH3="$TDIR/registry-review"; mkdir -p "$DH3"
TX3="$PROJ/u-21-cur.jsonl"; : > "$TX3"
# Parked out of the review: the mark the park left behind is what the answer
# has to restore. No `updated` field — a helper that rewrote one would be
# inventing last-turn activity the relay pass reads as real.
cat > "$DH3/u-21.json" <<'META'
{"uuid":"u-21","current":"u-21-cur","status":"idle","run_id":77,"fence":1,
 "lane":"implementer","bind_confirmed":true,"ticket":"21","run_bearer":"tok-w21",
 "phase":"review-parked"}
META
chmod 600 "$DH3/u-21.json"
DS3="$TDIR/sminos-stub-review"; mkdir -p "$DS3"
cat > "$DS3/sminos" <<EOF
#!/usr/bin/env bash
verb="\${1:-}"; shift || true
case "\$verb" in
migrate) exit 0 ;;
sync)    echo noop ;;
meta)    exit 0 ;;
resume|send)
  if [ "\${1:-}" = "--wait" ]; then shift; fi
  python3 -c "import json;print('phase=[%s]' % (json.load(open('$DH3/u-21.json')).get('phase') or '<absent>'))" \
    > "$TDIR/phase-at-delivery"
  printf '%s\n' "\$2" >> "$TX3"
  ;;
*) echo "stub sminos: unexpected verb '\$verb'" >&2; exit 2 ;;
esac
EOF
chmod +x "$DS3/sminos"
ANS3() {  # ANS3 <args...> — one board-answer.sh run against the review world
  ( cd "$r3" || exit 1
    export PATH="$STUB:$PATH" GH_STUB_MARKER="$MARKER" HOME="$TESTHOME" \
      DAEMON_HOME="$DH3" SMINOS_CLI="$DS3/sminos" BOARD_CREDENTIALS_FILE="$CREDS"
    bounded "$SCRIPTS/board-answer.sh" "$@" )
}
OUTREV="$TDIR/answer-review.out"
ANS3 21 "the finding stands" > "$OUTREV" 2>&1 || true
phase21()  { python3 -c "import json;print('phase=[%s]' % (json.load(open('$DH3/u-21.json')).get('phase') or '<absent>'))"; }
upd21()    { python3 -c "import json;print('updated=[%s]' % (json.load(open('$DH3/u-21.json')).get('updated') or '<absent>'))"; }
t  "the server's return into the review lane is what prints" "answered #21 → in-review" cat "$OUTREV"
t  "the bound seat carries the review mark again"  "phase=[review]"   phase21
t  "and it was there before the worker was woken"  "phase=[review]"   cat "$TDIR/phase-at-delivery"
t  "the mark invents no last-turn activity"        "updated=[<absent>]" upd21
t  "the answer still reached the worker"           "the finding stands" cat "$TX3"

# =========================================================================
# gh mode is untouched: --to has no gh half, and says so instead of being
# silently dropped onto a path that derives its return state from the meta.
# =========================================================================
ghrepo="$(mkrepo)"; with_origin "$ghrepo" o/r
gh_mode() { ( cd "$ghrepo" && PATH="$STUB:$PATH" GH_STUB_MARKER="$MARKER" \
                BOARD_REPO=o/r HOME="$TESTHOME" DAEMON_HOME="$DH" \
                "$SCRIPTS/board-answer.sh" "$@" ); }
t "--to is refused in gh mode" "api-binding-only" gh_mode 12 "answer" --to deferred
t "a mistyped option dies rather than becoming the answer" "unknown option: --postd" \
  gh_mode 12 --postd

finish
