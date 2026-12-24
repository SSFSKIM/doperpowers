# sminos: derive a session's in-charge line after each compaction

A session's **in-charge line** is one line in its project's sminos log saying what that session is responsible for. sminos shows it beside the session in every `sminos list`. For a session whose name the engine generated, a **charge name** proposed with the line becomes the session's name (`docs/doperpowers/specs/2026-10-20-sminos-charge-names-design.md`). **Derive** (`sminos derive`, in `sminos/skills/sminos/scripts/sminos.py`) writes a line without the session's involvement: a fork of the session is asked the question, and the answer is recorded with `source: derived`. Today the sminos daemon runs `derive --all` every five minutes. A session gets its first line soon after its model's tenth tool call, and after that a refresh at most every six hours, and only if its transcript was written since its last line.

After this change, a session's line, and its name where sminos may name it, is also refreshed **as soon as each compaction of its conversation ends**. A compaction marks a long stretch of work. Someone running `sminos list` after a long session compacts sees a line that reflects what the session has been doing since, not what it was doing at its tenth tool call or up to six hours ago. The six-hour path stays as the fallback for sessions that run long without compacting: in a 1M-token window a session can work for half a day under 300k tokens and never be offered a compaction. A line derived after a compaction restarts the six-hour clock through the existing age rule, so the two paths never double up.

The human chose this on 2026-11-08: first the compaction trigger with the six-hour fallback (over compaction alone), then the trigger placed after the compaction, through a hook.

## Progress

- [x] (2026-11-08) M1 built: `derive --compacted`, `hooks/smns-derive.sh`, docs, sminos 1.41.0; the sminos core suite passes (2241 assertions).
- [x] (2026-11-08) Whole-branch review (medium rung): one finding (the detachment test passed a waiting hook), fixed in 970ded41; `ci-gate` green.
- [ ] Merge.

## Design

### 1. The trigger: a `SessionStart` hook with the `compact` source

(Since 2026-12-24 the trigger is `PostCompact`, and the derive asks about the compaction's summary instead of forking the session: §7.)

The engine runs a plugin's `SessionStart` hooks after a compaction with `source: "compact"`; the payload carries the session's `session_id`, the same id as before the compaction. A new shell hook, `sminos/hooks/smns-derive.sh`, is registered in `sminos/hooks/hooks.json` under `SessionStart` with the matcher `compact`. It reads the session id from the payload, starts `sminos derive <session-id> --compacted` detached in the background, and exits 0 at once. The session never waits on it, and it prints nothing: a `SessionStart` hook's stdout would reach the model as context. Like `smns-record.sh`, it does nothing when `SMNS_INTERNAL` is set, which marks an internal fork that sminos started.

(Since 2026-11-30 `derive_line` asks only through the headless fork, on Haiku: the session manager design's §`derive` on `btw` says why. What follows describes the design as built.)

The derive asks as derive always asks (`derive_line`). Through the session's bridge where one runs, the bridge's `btw`: a tool-less completion over the main thread's last request, read from its cache. Otherwise a headless fork, `claude -p --resume <session> --fork-session`, which now resumes the compacted conversation and so reads little. Right after a compaction, the main thread's last request is often still the one sent before it, so the `btw` answer may come from the whole conversation rather than the summary. The design does not depend on that: the summary is written as a note a reset session resumes from (doperpowers' `hooks/compact-instructions.md`), and the question asks for the session's standing responsibility, not its latest step, which such a note carries.

Running `sminos derive` from the session's own environment is an existing path, since a session's Bash tool runs `sminos derive <member>` in the same environment. One consequence helps: `derive_refusal`'s `foreign_config` check compares the session's config dir with the deriving process's, and the hook's process runs under the session's own.

*Alternative: a mod that forks the session in-process before the compaction* (`session.compact`, `$.model.fork`, then `next(e)`). It would answer from the full conversation for certain, but it needed two new CLI verbs to split derive around the fork, a new mod, and a live measurement of an engine fact (whether a fork started before `next(e)` keeps the pre-compaction prefix). That buys little over a summary written to carry exactly what the question asks. This design's first version took this route; the human questioned whether before-compaction was needed, and it lost on simplicity. *Alternative: the daemon finds compactions itself*, by looking for a `compact_boundary` row newer than the last line in each transcript. No hook needed, but the line would come up to five minutes late, and the daemon would re-read the tails of large transcripts every five minutes. The daemon's quiet-tick work (`sminos/skills/sminos/scripts/CLAUDE.md`) exists to remove exactly that kind of re-reading.

### 2. What `--compacted` changes in derive

`sminos derive <member> --compacted` derives one member. It differs from a plain `derive <member>` only in the two pacing rules of `derive_refusal`, which it waives:

| Rule in `derive_refusal` | With `--compacted` | Why |
|---|---|---|
| a derived line within the last six hours (`derived … ago`) | waived | a compaction is the evidence that much has happened since |
| the transcript not written since the last line (`no activity since its last line`) | waived | a compaction writes the transcript, so this never holds anyway; waived so the flag's meaning does not depend on the ordering |
| line `set` | waived since 2026-11-18 (§4) | a set line was never refreshed by anything: lines set weeks earlier stood in `list` |
| no session; not local; another config dir; no transcript here | kept | they say the session cannot or must not be derived, whatever the trigger |
| fewer than ten tool calls by its model | kept | the first-line threshold; a session that compacts before ten tool calls (a `/compact` early on) has too little to say |
| `launch_refused` (macOS protected folders, in `derive_member`) | kept | it guards against a system dialog, not a pacing choice |

Naming, recording, the pending name and `name.tsx`'s application of it are unchanged: a compaction derive goes through `derive_member` like any other. A failed fork stamps `derive-failed` as it does today. That holds only the daemon's `--all` off for an hour, never a derive that names its member. `--compacted` with `--all` is a usage error: the flag speaks for one session's compaction.

### 3. The six-hour path stays, unchanged

The daemon's `derive --all` keeps its five-minute run, its first-line rule, its six-hour spacing and its two-refresh cap. A line derived after a compaction is an `in-charge` event with `source: derived` like any other, so the age rule reads it and the daemon leaves the session alone for six hours from it. If a daemon derive and a compaction derive happen to run together, both record and the later line stands, which is harmless.

### 4. Amendment, 2026-11-18: a compaction refreshes set lines and clears the status

The human observed in-charge lines a week or more stale in `sminos list`. The org-wide count that day: of the live members with a line older than six hours, every one but two held a *set* line (`sminos charge`, or a spawn's brief), which `derive_refusal` refused whatever the trigger, and `charge_of` ranked a set line above every derived one, so nothing replaced it; the linux171 seat showed its 20-day-old set line and a 20-day-old `now:` status. The six-hour path for derived lines was working.

- `--compacted` also waives `its line is set`, and `charge_of` takes the later of the latest set and latest derived lines (by ts), so the line a compaction derives wins until the member sets another. The daemon's `derive --all` still leaves a set line alone; once a derived line wins, the six-hour path refreshes it as any other.
- `--compacted` clears the member's `now:` status (`clear_status`: an empty `status` event, the seat's local `now` with it) when it has one, whether or not the derive runs: nothing else ever refreshed it. A status set just before the compaction is cleared too; the session sets it again.
- A member whose fork `launch_refused` skips under `--all` is stamped `derive-failed`, held off an hour as a failed fork is: its side question, asked first, could fail every five minutes (personal-notes-curation, in `$HOME`, whose bridge had nothing to fork after a `/clear`).

Not taken at first: counting compactions (every third) instead of the six-hour spacing. The compaction derive asks through the session's warm cache (`btw`, about 7k tokens read and 460 written in the logs) and already runs at each compaction; the six-hour path is the backstop for a session that never compacts.

### 5. Amendment, 2026-11-18: every third compaction

Replaced on 2026-11-23 by §2 of `docs/doperpowers/specs/2026-11-23-sminos-session-search-design.md`: every compaction derives again, with the session's summary, and nothing is counted.

The human chose, having heard the cost argument above, to derive at every third compaction since the member's last derived line rather than at each. `compaction_due` counts each `--compacted` run in `$SMINOS_HOME/compactions/<session>` (swept by `derive --all` after 30 days) and lets the derive through at the third (`DERIVE_COMPACTIONS`, overridden by `SMINOS_DERIVE_COMPACTIONS`); any recorded derived line, the daemon's six-hour refresh included, removes the count. A count that cannot be kept derives, as every compaction did before. The status line is still cleared at every compaction: that costs no fork, and a status from before a compaction is stale whether or not the line is re-derived. A set line now stands until the third compaction after it (the count runs from the last derived line, so it may be sooner).

### 6. Amendment, 2026-11-18: the line is derived, never written by the session

The human ruled that the background derive is the in-charge line's default: a session is no longer taught to write its own line (the guide's verb list, the skill and the spawn preamble drop `sminos charge`), since the derive's side question is the session itself answering from its own context, asked on a schedule instead of when the session remembers. A set line — a spawn's `--brief`, which gives a seat a line before its tenth tool call, or an operator's `sminos charge` from a terminal — is a placeholder: `derive_refusal` no longer refuses a member for a set line, so the daemon's first-line derive or six-hour refresh, or a due compaction, replaces it, and `charge_of` shows the later of the two. The §4 rule that a daemon derive yields to a line set while its fork answered is withdrawn with it.

### 7. Amendment, 2026-12-24: `PostCompact`, and the summary instead of a fork

Over the last 3,000 lines of the owner's MacBook `daemon.log`, 440 of the hook's derives read 118.1M uncached tokens, about 79% of all that derive read, at a median of 289k. Two facts of the engine (measured live on 2.1.357) break §1:

- **A subagent's compaction runs the hook too**, its payload giving the main session's `session_id`. Each one derived the main session, which had not compacted, and cleared its `now:` status (54 such derives and 13.1M tokens for one session). The payload's `agent_id`, present only inside a subagent, tells the two apart.
- **The compaction is not in the transcript yet when the hook runs.** `SessionStart` (`compact`) and `PostCompact` both fire before the engine writes the boundary and the summary, 70 to 350 ms after its hooks have ended, for `/compact` and for `$.session.compact()`. So the fork resumed the whole conversation, never the compacted one §1 counted on: 430,305 tokens for a session compacted to 12,710.

What changed:

- `smns-derive.sh` hangs on `PostCompact`, whose payload carries the summary itself (`compact_summary`). It leaves the payload whole in a private file, under `$SMINOS_HOME/derive-payloads/`, and starts `sminos derive --compacted-payload <file>` detached. The verb reads and removes the file, parses it (the hook matches nothing in it: a summary quotes its conversation, these keys included), and does nothing for a subagent's.
- The derive asks about the summary in one fresh call (`sminos_fork.headless_ask`: Haiku, no tools, uncached, safe mode, in `$SMINOS_HOME`), the summary first and the same questions after it. For the session above the call read 13,293 tokens. It keeps the session's own route, as the fork does: the summary goes where the conversation already goes. A session whose directory `launch_refused` holds is derived too, since nothing starts there. Every other rule of §2 stands, and a call that stalls counts toward the forks' pause.
- A payload with no summary falls back to the fork, which then reads what §1's did.
- A session with no seat is looked for first in its own project, as `sminos record` resolves it, rather than in every project's log (over 120 s across that Mac's 153 projects).

`derive <member> --compacted` by hand is unchanged: it forks, and by then the transcript holds the compaction. *Alternative: wait in the detached derive until the transcript holds the boundary, then fork as before.* It fixes the second fact alone, by polling for a write whose timing the engine does not promise, and a fork of a compacted session still carries the attachments `--resume` adds (about 25k tokens).

## Acceptance

Items 1 and 6 are the hook as first built; since §7, its payload is `PostCompact`'s and a derive from it makes one fresh call.

1. A compaction's `SessionStart` hook payload, given to `sminos/hooks/smns-derive.sh`, starts `sminos derive <session-id> --compacted` and returns at once with no output. In the suite: the hook exits 0 within a second, prints nothing, and the stub fork's call log shows the derive's fork for that session.
2. `sminos derive <member> --compacted` derives a member whose line is minutes old, and records a new `derived` line; a plain `sminos derive <member>` right after refuses with `not derived — derived … ago`.
3. `--compacted` still refuses a member whose model has made fewer than ten tool calls. Since §4 it derives over a set line, the derived line wins in `list` until the member sets another, and it clears the member's `now:` status.
4. For a session sminos may name, the compaction derive proposes a charge name and leaves the pending file, as a daemon derive does.
5. `sminos derive --all --compacted` exits 2 with the usage line.
6. With `SMNS_INTERNAL` set, the hook starts nothing.
7. The suites pass: `sminos/tests/run-sminos-tests.sh` and `ci-gate` on the branch is green.

## Execution

**Binding.** The sminos plugin only: nothing in doperpowers' own `hooks/` changes. The CLI stays `sminos.py` plus its siblings, standard library only. Verify commits with `ci-gate` from the worktree, not by running the gates locally; one focused run of the sminos suite while iterating is fine.

### M1 — a compaction derives the session's line

**At its end:** every compaction of a session in a sminos project starts a derive of that session (§1), which waives the pacing rules alone (§2).

**Touches:** `sminos/hooks/smns-derive.sh` (new), `sminos/hooks/hooks.json` (the `SessionStart` entry with matcher `compact`, and its description), `sminos/skills/sminos/scripts/sminos.py` (`derive_refusal` takes the waiver; `cmd_derive` and the `derive` parser take `--compacted`), `sminos/tests/run-sminos-tests.sh`, `sminos/hooks/CLAUDE.md` (the shell hooks' list), `sminos/skills/sminos/scripts/CLAUDE.md` only if it states derive's cadence, `docs/doperpowers/specs/2026-10-13-smns-project-log-design.md` §5 (one sentence: a compaction also starts a derive, pointing here), `docs/whats-inside.md` if its sminos row names the hooks, and the version through `scripts/bump-version.sh --plugin sminos` (minor), in the same commit as the change.

**Decisions:** the hook reads the session id the way `smns-record.sh` does and starts the CLI only for a value that `fullmatch`es a UUID. The child is started with stdin from `/dev/null` and stdout and stderr appended to `$SMINOS_HOME/daemon.log` (`/dev/null` when the sminos home does not exist), under `nohup`, so neither the hook runner's pipes nor its exit hold or end it. That is where the daemon's own `derive --all` writes, and it matters: a failed fork's reason is said only on stderr, while the `derive-failed` stamp is an empty file. The hook does no project pre-check of its own: `derive` with a session id no member holds exits 4, which costs one Python start per compaction.

**Does not touch:** the daemon, `derive --all`'s order, cap and hold, `name.tsx`, `sminos_fork.py`.

**Proves:** acceptance 1–6 in `run-sminos-tests.sh`, beside the existing derive tests (the stub fork and `hp_peer` fixtures). The hook test waits for the backgrounded derive's fork to appear in the call log, bounded, rather than sleeping.

## Concrete Steps

From the worktree root:

    sminos/tests/run-sminos-tests.sh     # expect the new derive and hook cases PASS, no FAIL
    scripts/bump-version.sh --plugin sminos --since origin/main   # expect the bump to be accepted
    ci-gate                              # expect GREEN <run-url>

By hand, against a session `S` (a full session id) in a sminos project with a recent derived line:

    sminos derive S
    <alias>: not derived — derived 3m ago
    sminos derive S --compacted
    <alias>: <the session's line>

## Surprises & Discoveries

(none yet)

## Decision Log

- Decision: verification. The spec is one milestone, technical and small: one independent spec review by `doperpowers:adversarial-reviewer`, run alongside execution, and the branch reviewed through `doperpowers:review-code` at the medium rung (`doperpowers:reviewer-medium`).
  Rationale: the change reuses derive whole and adds one waiver and one hook; the risks (a hook that holds a compaction or prints into context, a waiver wider than the two pacing rules) are pinned by tests.
  Date/Author: 2026-11-08, derive-refresh-cadence session.
- Decision: the trigger moved from before the compaction (an in-process fork from a `session.compact` mod) to after it (a `SessionStart` `compact` hook running `derive --compacted`).
  Rationale: the human asked whether after the compaction would do; it does (§1), at a fraction of the parts. The before-compaction design is the first alternative in §1.
  Date/Author: 2026-11-08, derive-refresh-cadence session, at the human's prompt.

- Decision: the hook appends the derive's output to daemon.log instead of discarding it.
  Rationale: the spec review found that a failed fork's reason exists only on derive's stderr (`derive_member`), the `derive-failed` stamp being an empty file; the daemon keeps it only because `derive_duty` sends its child's output to daemon.log. Rejected: a new failure record of derive's own, which would duplicate what the daemon's log already holds for `--all`.
  Date/Author: 2026-11-08, derive-refresh-cadence session.

## Outcomes & Retrospective

Achieved: a compaction now starts a derive of the session at once (`sminos/hooks/smns-derive.sh`, `derive --compacted`), so a long session's line and charge name follow its work instead of waiting up to six hours; the six-hour path is untouched as the fallback. Shipped as sminos 1.41.0; `ci-gate` green on 017d1252 (run 42552696842), the core suite at 2242 assertions.

Not verified: no live engine session was compacted with the plugin loaded. The suite drives the hook with a `SessionStart` payload of the documented shape; that the engine fires `SessionStart` with `source: compact` for the session is an existing fact the plugin already relies on (`smns-guide.sh`'s matcher), not one this change measured.

Lessons: the design shrank twice by asking what the purpose needed. An in-process fork before compaction became a hook after it once the question ("what is this session responsible for") was seen to survive the summary. Both reviews caught observability and test strength, not logic: a detached child's stderr is the only place a reason lives unless it is sent somewhere, and a timing test needs a slow stub to tell waiting from not waiting.
